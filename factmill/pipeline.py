"""Part 1: a topic in, checked facts out, every rejection and its reason recorded.

Order matters for cost: the six free checks run before any model is asked to judge, so the
judge only ever sees candidates that could plausibly survive.
"""
import json
import time
import uuid
from dataclasses import dataclass, field, asdict

from . import checks as C
from . import evidence as E
from .config import (MAX_FACTS_PER_TOPIC, GENERATE_SYSTEM, GENERATE_USER, JUDGE_SYSTEM,
                     JUDGE_BATCH_USER, REPAIR_SYSTEM, REPAIR_USER)
from .providers import chat, parse_json, CallResult
from .textutil import normalise, tokens_set, jaccard, content_words

LUMEN_REF = "K7-heron"   # required field on every sample JSONL line, per the brief


@dataclass
class RunResult:
    run_id: str
    topic: dict
    kept: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    calls: list = field(default_factory=list)
    notes: str = ""
    elapsed_s: float = 0.0

    def cost_summary(self):
        usd = sum(c.cost_usd for c in self.calls)
        pt = sum(c.prompt_tokens for c in self.calls)
        ct = sum(c.completion_tokens for c in self.calls)
        n_kept = max(1, len(self.kept))
        return {
            "usd_total": round(usd, 6),
            "usd_per_kept_fact": round(usd / n_kept, 6),
            "usd_per_1000_kept": round(usd / n_kept * 1000, 4),
            "prompt_tokens": pt, "completion_tokens": ct,
            "model_calls": len(self.calls),
            "failed_calls": sum(1 for c in self.calls if not c.ok),
            "candidates": len(self.kept) + len(self.rejected),
            "kept": len(self.kept), "rejected": len(self.rejected),
        }


def _subject_terms(topic) -> set:
    terms = set()
    for w in content_words(topic.canonical or topic.query):
        terms.add(w)
        terms.add(w.rstrip("s"))
    for a in topic.aliases[:12]:
        for w in content_words(a):
            if len(w) > 2:
                terms.add(w)
    return terms


def _passages_for(topic, ids):
    by_id = {p.id: p for p in topic.passages}
    return [by_id[i] for i in ids if i in by_id]


def _auto_passages(topic, fact, k=3):
    """Passages that best overlap the fact, used when the model's citation does not hold up."""
    toks = tokens_set(fact)
    nums = set()
    from .textutil import numbers_extended
    nums = {n.replace(",", "") for n in numbers_extended(fact)}
    scored = []
    for p in topic.passages:
        pt = tokens_set(p.text)
        pnums = {n.replace(",", "") for n in numbers_extended(p.text)}
        overlap = jaccard(toks, pt)
        covers_numbers = 1.0 if not nums or nums <= pnums else 0.0
        scored.append((overlap + 0.5 * covers_numbers, p))
    scored.sort(key=lambda x: -x[0])
    return [p for s, p in scored[:k] if s > 0]


def select_evidence(topic, cand):
    """Choose the evidence a fact is checked against.

    The model's own citation is tried first. If the deterministic evidence check fails on it,
    the passages with the best overlap are tried instead, and the record says which way it
    went. Either way the reviewer sees the real passage text, so nothing is unauditable.
    """
    cited = _passages_for(topic, cand.get("evidence_ids") or [])
    if cited:
        ok = C.check_true_evidence(cand["fact"], cited)
        if ok.passed:
            return cited, "model"
    auto = _auto_passages(topic, cand["fact"])
    if auto:
        ok = C.check_true_evidence(cand["fact"], auto)
        if ok.passed:
            return auto, "auto"
    return (cited or auto), ("model" if cited else "auto")


def generate(topic, model_ref, n=14) -> tuple:
    """One generation call. Returns (candidates, CallResult)."""
    evidence_block = topic.passage_block()
    user = GENERATE_USER.format(topic=topic.query, sense=topic.sense or "n/a",
                                evidence=evidence_block, n=n)
    res = chat(model_ref, [{"role": "system", "content": GENERATE_SYSTEM},
                           {"role": "user", "content": user}],
               temperature=0.0, max_tokens=1600, json_mode=True)
    if not res.ok:
        return [], res
    data = parse_json(res.text) or {}
    if isinstance(data, list):
        raw = data
    else:
        raw = data.get("facts") or data.get("candidates") or data.get("results") or []
    out = []
    for item in raw[:n]:
        if isinstance(item, str):
            item = {"fact": item, "evidence": [], "why": ""}
        fact = (item.get("fact") or item.get("text") or "").strip()
        ev = item.get("evidence") or item.get("evidence_ids") or []
        ev_ids = []
        for e in ev if isinstance(ev, list) else [ev]:
            s = str(e).strip().upper().lstrip("E")
            if s.isdigit():
                ev_ids.append(f"E{s}")
        out.append({"fact": fact, "evidence_ids": ev_ids, "why": item.get("why", "")})
    return out, res


def repair(cands, topic, model_ref, batch_size=6) -> tuple:
    """One simplification pass for candidates that are only too hard or too clumsy.

    A fact rejected for being unsafe or untrue is never repaired: rewriting a false claim just
    produces a false claim in simpler words. Returns ({idx: new_text}, [CallResult]).
    """
    out, calls = {}, []
    for start in range(0, len(cands), batch_size):
        chunk = list(enumerate(cands))[start:start + batch_size]
        ids = set()
        for _, c in chunk:
            ids.update(c["evidence_ids"])
        lines = "\n".join(f'[{i}] "{c["fact"]}"' for i, c in chunk)
        ev = topic.passage_block(ids=ids or None, max_chars=3600)
        res = chat(model_ref, [{"role": "system", "content": REPAIR_SYSTEM},
                               {"role": "user", "content": REPAIR_USER.format(evidence=ev, facts=lines)}],
                   temperature=0.0, max_tokens=900, json_mode=True)
        calls.append(res)
        if not res.ok:
            continue
        data = parse_json(res.text) or {}
        items = data if isinstance(data, list) else data.get("facts", [])
        for item in items:
            try:
                out[int(item.get("id"))] = (item.get("fact") or "").strip()
            except Exception:
                continue
    return out, calls


def judge_batch(cands, topic, model_ref, batch_size=5) -> tuple:
    """Judge candidates in small batches. Returns ({idx: verdict}, [CallResult])."""
    verdicts, calls = {}, []
    for start in range(0, len(cands), batch_size):
        chunk = list(enumerate(cands))[start:start + batch_size]
        lines = []
        ids = set()
        for i, c in chunk:
            ids.update(c["evidence_ids"])
            lines.append(f'[{i}] "{c["fact"]}"  evidence: {", ".join(c["evidence_ids"]) or "none"}')
        ev_ids = sorted(ids) or [p.id for p in topic.passages[:6]]
        user = JUDGE_BATCH_USER.format(facts="\n".join(lines),
                                       evidence=topic.passage_block(ids=set(ev_ids), max_chars=4200))
        res = chat(model_ref, [{"role": "system", "content": JUDGE_SYSTEM},
                               {"role": "user", "content": user}],
                   temperature=0.0, max_tokens=1400, json_mode=True)
        calls.append(res)
        if not res.ok:
            continue
        data = parse_json(res.text) or {}
        if isinstance(data, list):
            vs = data
        else:
            vs = data.get("verdicts") or data.get("results") or []
        if isinstance(vs, dict):
            vs = list(vs.values())
        for v in vs:
            try:
                idx = int(v.get("id"))
            except Exception:
                continue
            verdicts[idx] = v
    return verdicts, calls


def evaluate_candidate(cand, topic, subj_terms, judge_verdict, catalogue=None, topic_id=None):
    """Run every check on one candidate and return (passed, checks, cite)."""
    fact = cand["fact"]
    cited = _passages_for(topic, cand["evidence_ids"])
    if not cited:
        cited = _auto_passages(topic, fact)
        cand["evidence_auto"] = True
    supported = C.judge_quote_ok(judge_verdict, cited)
    results = [
        C.check_clear(fact, subj_terms),
        C.check_safe(fact),
        C.check_neutral(fact),
        C.check_age(fact),
        C.check_fun(fact),
        C.check_true_evidence(fact, cited, judge_supported=supported),
    ]
    if judge_verdict:
        results += C.judge_checks(judge_verdict, cited)
    else:
        results.append(C.Check("true_judge", False, "no judge verdict returned"))
    if catalogue is not None and topic_id:
        dup_id, score, why = catalogue.near_duplicate(fact, topic_id)
        if dup_id:
            results.append(C.Check("new", False, f"repeat of {dup_id} ({why} {score})",
                                   {"duplicate_of": dup_id, "score": score}))
        else:
            results.append(C.Check("new", True, "", {"score": score}))
    passed = all(r.passed for r in results)
    return passed, results, cited


def run_topic(topic_query, model_ref, judge_ref, catalogue=None, n=MAX_FACTS_PER_TOPIC,
              candidates=14, rounds=2, judge_batch_size=5, actor="pipeline") -> RunResult:
    t0 = time.time()
    run = RunResult(run_id="run-" + uuid.uuid4().hex[:10], topic={})
    topic = E.resolve(topic_query)
    run.topic = {"query": topic.query, "canonical": topic.canonical, "sense": topic.sense,
                 "qid": topic.qid, "url": topic.url, "ambiguous": topic.ambiguous,
                 "alternatives": topic.alternatives, "passages": len(topic.passages),
                 "aliases": topic.aliases[:60]}
    if not topic.passages:
        run.notes = ("no evidence found for this topic, so no facts are returned "
                     "(the brief asks for fewer or none rather than padding)")
        run.elapsed_s = round(time.time() - t0, 2)
        return run

    topic_id = catalogue.add_topic(topic) if catalogue is not None else None
    subj = _subject_terms(topic)
    seen_texts = set()
    all_kept = []

    for rnd in range(rounds):
        cands, gen_call = generate(topic, model_ref, n=candidates)
        run.calls.append(gen_call)
        if not cands:
            run.notes += f"round {rnd}: generation returned nothing usable. "
            continue
        # Cheap gate first: no judge money spent on candidates that already fail.
        pre = []
        for c in cands:
            if normalise(c["fact"]) in seen_texts or not c["fact"]:
                continue
            seen_texts.add(normalise(c["fact"]))
            cited, how = select_evidence(topic, c)
            c["evidence_source"] = how
            quick = [C.check_clear(c["fact"], subj), C.check_safe(c["fact"]),
                     C.check_neutral(c["fact"]), C.check_age(c["fact"]), C.check_fun(c["fact"]),
                     C.check_true_evidence(c["fact"], cited)]
            c["_quick"] = quick
            c["_cited"] = cited
            if all(q.passed for q in quick):
                pre.append(c)
            else:
                run.rejected.append(_reject_record(c, quick, cited, run, model_ref))
        # One repair pass for candidates whose only problem is that they are too hard to read.
        fixable = [c for c in pre if any((not q.passed) and q.name in ("age", "clear")
                                         for q in c["_quick"])]
        if fixable:
            fixes, repair_calls = repair(fixable, topic, model_ref)
            run.calls.extend(repair_calls)
            for idx, c in enumerate(pre):
                if idx in fixes and fixes[idx]:
                    c["fact_before_repair"] = c["fact"]
                    c["fact"] = fixes[idx]
                    cited, how = select_evidence(topic, c)
                    c["evidence_source"] = how
                    c["_cited"] = cited
                    c["_quick"] = [C.check_clear(c["fact"], subj), C.check_safe(c["fact"]),
                                   C.check_neutral(c["fact"]), C.check_age(c["fact"]),
                                   C.check_fun(c["fact"]),
                                   C.check_true_evidence(c["fact"], cited)]
        pre = [c for c in pre if all(q.passed for q in c["_quick"])] + \
              [c for c in pre if not all(q.passed for q in c["_quick"])]
        judged = [c for c in pre if all(q.passed for q in c["_quick"])]
        verdicts, judge_calls = judge_batch(judged, topic, judge_ref, judge_batch_size) if judged else ({}, [])
        run.calls.extend(judge_calls)
        for idx, c in enumerate(judged):
            passed, results, cited = evaluate_candidate(
                c, topic, subj, verdicts.get(idx), catalogue, topic_id)
            if passed:
                fun = 0
                for r in results:
                    if r.name == "fun_judge":
                        fun = r.detail.get("fun", 0)
                cov = 0.0
                for r in results:
                    if r.name == "true":
                        cov = r.detail.get("coverage", 0.0)
                quality = round(min(1.0, 0.5 * (fun / 5.0) + 0.3 * cov + 0.2 * (1.0 if
                                   any(r.name == "true_judge" and r.detail.get("quote") for r in results)
                                   else 0.6)), 4)
                rec = _keep_record(c, results, cited, run, model_ref, judge_ref, quality)
                if catalogue is not None:
                    stored = catalogue.add_fact(topic_id, {
                        "fact": c["fact"], "subject": topic.canonical, "quality": quality,
                        "danger_terms": next((r.detail.get("danger_terms", []) for r in results
                                              if r.name == "safe"), []),
                        "min_age": C.age_band_for(c["fact"]),
                        "evidence": rec["evidence"], "checks": [r.to_dict() for r in results],
                        "cost": rec["cost"], "model": model_ref, "actor": actor})
                    rec["stored"] = stored
                    if not stored.get("stored"):
                        rec["status"] = "rejected"
                        rec["reasons"] = [stored.get("reason", "duplicate")]
                        run.rejected.append(rec)
                        continue
                all_kept.append(rec)
            else:
                run.rejected.append(_reject_record(c, results, cited, run, model_ref))
        if len(all_kept) >= n:
            break

    all_kept.sort(key=lambda r: -r["quality"])
    run.kept = all_kept[:n]
    overflow = all_kept[n:]
    for r in overflow:
        r["status"] = "rejected"
        r["reasons"] = [f"over the {n}-fact limit for this topic"]
        run.rejected.append(r)
    run.elapsed_s = round(time.time() - t0, 2)
    # Allocate the run's measured cost across kept facts, rejects included in the total.
    total = sum(c.cost_usd for c in run.calls)
    per_kept = total / max(1, len(run.kept))
    for r in run.kept:
        r["cost"]["usd_run_total"] = round(total, 6)
        r["cost"]["usd_per_kept_fact"] = round(per_kept, 6)
    return run


def _cite(cited):
    return [{"passage": p.id, "source": p.source, "title": p.title, "kind": p.kind,
             "quote": p.text[:400]} for p in cited]


def _keep_record(c, results, cited, run, model_ref, judge_ref, quality):
    return {
        "run_id": run.run_id, "topic": run.topic["query"],
        "topic_canonical": run.topic["canonical"], "sense": run.topic["sense"],
        "topic_qid": run.topic.get("qid", ""), "topic_aliases": run.topic.get("aliases", []),
        "fact": c["fact"], "status": "kept", "reasons": [],
        "checks": [r.to_dict() for r in results],
        "evidence": _cite(cited), "quality": quality,
        "evidence_selected_by": c.get("evidence_source", "model"),
        "model": model_ref, "judge_model": judge_ref,
        "cost": {"usd_total": None}, "lumenRef": LUMEN_REF,
    }


def _reject_record(c, results, cited, run, model_ref):
    return {
        "run_id": run.run_id, "topic": run.topic.get("query"),
        "topic_canonical": run.topic.get("canonical"), "sense": run.topic.get("sense"),
        "topic_qid": run.topic.get("qid", ""), "topic_aliases": run.topic.get("aliases", []),
        "fact": c["fact"], "status": "rejected",
        "reasons": [f"{r.name}: {r.reason}" for r in results if not r.passed],
        "checks": [r.to_dict() for r in results],
        "evidence": _cite(cited), "quality": 0.0,
        "model": model_ref, "cost": {"usd_total": None}, "lumenRef": LUMEN_REF,
    }
