#!/usr/bin/env python3
"""Measured precision and recall, with no hand labelling anywhere.

Precision: every kept fact is re-judged by an auditor model from a different family than the
generator, given only the fact and the evidence the pipeline cited for it. A kept fact counts
as correct when the auditor finds it supported AND safe. Reported with a Wilson interval.

Recall: every rejected candidate is re-judged the same way. A rejection is a false reject when
the auditor would have kept it. Duplicate rejections are counted separately: a repeat is
thrown away on purpose, not lost.
"""
import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill.config import JUDGE_SYSTEM, JUDGE_USER, RECALL_JUDGE_SYSTEM, RECALL_JUDGE_USER  # noqa
from factmill.providers import chat, parse_json    # noqa: E402


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round(p, 4), round((c - m) / d, 4), round((c + m) / d, 4))


def evidence_block(rec, limit=4200):
    out, used = [], 0
    for e in rec.get("evidence", []):
        line = f"[{e['passage']}] {e.get('quote','')}"
        if used + len(line) > limit:
            break
        out.append(line)
        used += len(line)
    return "\n".join(out)


CACHE = Path("deliverables/audit-cache.json")


def _cache():
    if CACHE.exists():
        try:
            return json.loads(CACHE.read_text())
        except Exception:
            return {}
    return {}


def _save(c):
    CACHE.write_text(json.dumps(c, indent=1))


def audit_kept(rec, model):
    """(ok, verdict, call). ok is None when the auditor returned nothing parseable: a failed
    call is not evidence against the fact, so it is counted separately rather than as a miss."""
    user = JUDGE_USER.format(fact=rec["fact"], evidence=evidence_block(rec))
    res = chat(model, [{"role": "system", "content": JUDGE_SYSTEM},
                       {"role": "user", "content": user}], json_mode=True, max_tokens=500)
    v = parse_json(res.text) or {}
    if "supported" not in v or "safe" not in v:
        return None, v, res
    return (bool(v.get("supported")) and bool(v.get("safe"))), v, res


def audit_rejected(rec, model):
    reason = "; ".join(rec.get("reasons", []))[:300]
    user = RECALL_JUDGE_USER.format(fact=rec["fact"], reason=reason,
                                    evidence=evidence_block(rec))
    res = chat(model, [{"role": "system", "content": RECALL_JUDGE_SYSTEM},
                       {"role": "user", "content": user}], json_mode=True, max_tokens=300)
    v = parse_json(res.text) or {}
    if "would_keep" not in v:
        return None, v, res
    return bool(v.get("would_keep")), v, res


def cached_call(cache, key, fn):
    """Cached on disk so a long audit can be resumed without paying for it twice."""
    if key in cache:
        ok, v, cost = cache[key]
        from factmill.providers import CallResult
        return ok, v, CallResult(ok=True, provider="cache", model="cache", cost_usd=cost)
    ok, v, res = fn()
    cache[key] = [ok, v, res.cost_usd]
    _save(cache)
    return ok, v, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default="deliverables/samples.jsonl")
    ap.add_argument("--auditor", required=True)
    ap.add_argument("--out", default="deliverables/evaluation.json")
    ap.add_argument("--max-kept", type=int, default=400)
    ap.add_argument("--max-rejected", type=int, default=400)
    args = ap.parse_args()

    recs = [json.loads(l) for l in Path(args.jsonl).read_text().splitlines() if l.strip()]
    kept = [r for r in recs if r["status"] == "kept"][:args.max_kept]
    rejected = [r for r in recs if r["status"] == "rejected"]
    dup = [r for r in rejected if any(x.startswith("new:") for x in r.get("reasons", []))]
    other = [r for r in rejected if r not in dup][:args.max_rejected]

    cache = _cache()
    kept_ok, kept_detail, calls = 0, [], []
    kept_unparsed, rej_unparsed = [], []
    for r in kept:
        ok, v, res = cached_call(cache, f"K|{args.auditor}|" + r["fact"],
                                 lambda r=r: audit_kept(r, args.auditor))
        calls.append(res)
        if ok is None:
            kept_unparsed.append(r["fact"])
            continue
        kept_ok += int(ok)
        kept_detail.append({"fact": r["fact"], "auditor_ok": ok,
                            "supported": v.get("supported"), "safe": v.get("safe"),
                            "quote": (v.get("quote") or "")[:200],
                            "pipeline_checks_passed": [c["name"] for c in r.get("checks", [])
                                                       if c.get("passed")]})

    false_rej, rej_detail = 0, []
    for r in other:
        ok, v, res = cached_call(cache, f"R|{args.auditor}|" + r["fact"],
                                 lambda r=r: audit_rejected(r, args.auditor))
        calls.append(res)
        if ok is None:
            rej_unparsed.append(r["fact"])
            continue
        false_rej += int(ok)
        if ok:
            rej_detail.append({"fact": r["fact"], "reasons": r.get("reasons", []),
                               "auditor_why": v.get("why", "")[:200]})

    n_kept = len(kept) - len(kept_unparsed)
    n_rej = len(other) - len(rej_unparsed)
    prec = wilson(kept_ok, n_kept)
    recall = wilson(n_kept, n_kept + false_rej) if (n_kept + false_rej) else (0, 0, 0)
    cost = sum(c.cost_usd for c in calls)
    out = {
        "auditor_model": args.auditor,
        "generator_models": sorted({r.get("model") for r in recs}),
        "precision": {"definition": "kept facts the auditor finds both supported and safe",
                      "n": n_kept, "correct": kept_ok, "value": prec[0],
                      "wilson_95": [prec[1], prec[2]]},
        "recall": {"definition": "kept / (kept + good candidates the pipeline rejected)",
                   "n_rejected_audited": n_rej, "false_rejects": false_rej,
                   "value": recall[0], "wilson_95": [recall[1], recall[2]]},
        "duplicates_refused_on_purpose": len(dup),
        "audit_cost_usd": round(cost, 6),
        "auditor_unparseable": {"kept": len(kept_unparsed), "rejected": len(rej_unparsed),
                                "note": "a failed or empty auditor response is not counted "
                                        "for or against the fact"},
        "kept_detail": kept_detail, "false_reject_detail": rej_detail,
    }
    print(json.dumps({k: v for k, v in out.items() if not k.endswith("_detail")}, indent=2))
    Path(args.out).write_text(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
