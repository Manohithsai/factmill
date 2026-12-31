"""The catalogue: insert with duplicate refusal, serve with ranking and per-reader history,
retract everywhere within minutes, and keep an audit record for every fact.

Prototype storage is SQLite plus an in-process index. The design note explains what each
piece becomes at 50M facts / 2,000 fetches a second.
"""
import json
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import DEDUPE_TOKEN_JACCARD, DEDUPE_CHAR_JACCARD, AGE_BANDS
from .textutil import (
    normalise, tokens_set, char_ngrams, jaccard, singular, trigrams, levenshtein, signature,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS topics(
  topic_id TEXT PRIMARY KEY, canonical TEXT, qid TEXT, sense TEXT, url TEXT,
  ambiguous INTEGER DEFAULT 0, alternatives TEXT DEFAULT '[]', created_at TEXT);
CREATE TABLE IF NOT EXISTS aliases(
  alias_norm TEXT, topic_id TEXT, weight REAL DEFAULT 1.0, source TEXT DEFAULT 'wiki',
  PRIMARY KEY(alias_norm, topic_id));
CREATE TABLE IF NOT EXISTS facts(
  fact_id TEXT PRIMARY KEY, topic_id TEXT, text TEXT, signature TEXT,
  subject TEXT, min_age INTEGER DEFAULT 6, max_age INTEGER DEFAULT 12,
  danger_terms TEXT DEFAULT '[]', quality REAL DEFAULT 0,
  status TEXT DEFAULT 'live', model TEXT, evidence TEXT, checks TEXT, cost TEXT,
  created_at TEXT, retracted_at TEXT, retract_reason TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS facts_sig ON facts(signature);
CREATE INDEX IF NOT EXISTS facts_topic ON facts(topic_id, status);
CREATE TABLE IF NOT EXISTS reader_seen(
  reader_id TEXT, fact_id TEXT, seen_at TEXT, PRIMARY KEY(reader_id, fact_id));
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT, fact_id TEXT, ts TEXT, action TEXT,
  actor TEXT, reason TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS epochs(id INTEGER PRIMARY KEY CHECK (id = 1), epoch INTEGER, changed_at TEXT);
INSERT OR IGNORE INTO epochs(id, epoch, changed_at) VALUES (1, 1, '');
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Catalogue:
    def __init__(self, path):
        self.path = str(path)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()
        self._index = None
        self._seen = {}
        self._pending_seen = []
        self._flush_lock = threading.Lock()
        self._start_flusher()
        self._epoch_seen = 0
        self._build_index()

    # ---------------------------------------------------------------- index
    def _build_index(self):
        with self.lock:
            rows = self.db.execute(
                "SELECT fact_id, topic_id, text, subject, min_age, max_age, danger_terms,"
                " quality, evidence, checks, cost, model, created_at FROM facts WHERE status='live'"
            ).fetchall()
            by_topic = {}
            for r in rows:
                by_topic.setdefault(r["topic_id"], []).append(dict(r))
            for lst in by_topic.values():
                lst.sort(key=lambda f: (-(f["quality"] or 0), f["fact_id"]))
            aliases = {}
            for r in self.db.execute("SELECT alias_norm, topic_id FROM aliases"):
                aliases.setdefault(r["alias_norm"], set()).add(r["topic_id"])
            topics = {r["topic_id"]: dict(r) for r in self.db.execute("SELECT * FROM topics")}
            tri = {}
            for a in aliases:
                tri[a] = trigrams(a)
            self._index = {"by_topic": by_topic, "aliases": aliases, "topics": topics,
                           "trigrams": tri}
            self._epoch_seen = self.epoch()

    def epoch(self):
        return self.db.execute("SELECT epoch FROM epochs WHERE id=1").fetchone()[0]

    def invalidate_if_stale(self):
        if self.epoch() != self._epoch_seen:
            self._build_index()

    # ---------------------------------------------------------------- write
    def add_topic(self, topic) -> str:
        import hashlib
        tid = "t_" + hashlib.sha1(
            (normalise(topic.canonical) + "|" + (topic.qid or "")).encode()).hexdigest()[:14]
        with self.lock:
            self.db.execute(
                "INSERT OR REPLACE INTO topics(topic_id, canonical, qid, sense, url, ambiguous,"
                " alternatives, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (tid, topic.canonical, topic.qid, topic.sense, topic.url,
                 int(bool(topic.ambiguous)), json.dumps(topic.alternatives), now()))
            for a in topic.aliases:
                self.db.execute(
                    "INSERT OR REPLACE INTO aliases(alias_norm, topic_id, weight, source)"
                    " VALUES(?,?,?,?)", (a, tid, 1.0, "wiki"))
            self.db.commit()
        self._build_index()
        return tid

    def near_duplicate(self, text: str, topic_id: str):
        """Exact signature first, then a similarity scan of the topic's own bucket."""
        sig = signature(text)
        row = self.db.execute("SELECT fact_id FROM facts WHERE signature=?", (sig,)).fetchone()
        if row:
            return row["fact_id"], 1.0, "same signature"
        toks = tokens_set(text)
        grams = char_ngrams(text)
        best, best_id, why = 0.0, None, ""
        for f in (self._index["by_topic"].get(topic_id) or []):
            j = jaccard(toks, tokens_set(f["text"]))
            c = jaccard(grams, char_ngrams(f["text"]))
            score = max(j, c)
            if score > best:
                best, best_id, why = score, f["fact_id"], "token jaccard" if j >= c else "char n-gram jaccard"
        if best >= max(DEDUPE_TOKEN_JACCARD, DEDUPE_CHAR_JACCARD) or (
                best >= DEDUPE_TOKEN_JACCARD):
            return best_id, round(best, 3), why
        return None, round(best, 3), why

    def add_fact(self, topic_id: str, record: dict) -> dict:
        """Refuse a repeat, otherwise store the fact with its evidence, checks and cost."""
        text = record["fact"]
        dup_id, score, why = self.near_duplicate(text, topic_id)
        if dup_id:
            return {"stored": False, "reason": f"duplicate of {dup_id} ({why} {score})",
                    "duplicate_of": dup_id, "score": score}
        fid = "f_" + signature(text)[:12]
        with self.lock:
            try:
                self.db.execute(
                    "INSERT INTO facts(fact_id, topic_id, text, signature, subject, min_age,"
                    " max_age, danger_terms, quality, status, model, evidence, checks, cost,"
                    " created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (fid, topic_id, text, signature(text), record.get("subject", ""),
                     int(record.get("min_age", 6)), int(record.get("max_age", 12)),
                     json.dumps(record.get("danger_terms", [])), float(record.get("quality", 0)),
                     "live", record.get("model", ""), json.dumps(record.get("evidence", {})),
                     json.dumps(record.get("checks", [])), json.dumps(record.get("cost", {})),
                     now()))
                self.db.execute(
                    "INSERT INTO audit(fact_id, ts, action, actor, reason, detail)"
                    " VALUES(?,?,?,?,?,?)",
                    (fid, now(), "insert", record.get("actor", "pipeline"), "",
                     json.dumps({"score": record.get("quality", 0)})))
                self.db.commit()
            except sqlite3.IntegrityError:
                self.db.rollback()
                return {"stored": False, "reason": "signature collision, already stored"}
        self._build_index()
        return {"stored": True, "fact_id": fid}

    def takedown(self, fact_id: str, reason: str, actor: str = "operator") -> dict:
        """Pull one fact everywhere: mark it retracted, bump the epoch, keep the record."""
        with self.lock:
            row = self.db.execute("SELECT status FROM facts WHERE fact_id=?", (fact_id,)).fetchone()
            if not row:
                return {"ok": False, "error": "no such fact"}
            self.db.execute(
                "UPDATE facts SET status='retracted', retracted_at=?, retract_reason=? WHERE fact_id=?",
                (now(), reason, fact_id))
            self.db.execute(
                "INSERT INTO audit(fact_id, ts, action, actor, reason, detail) VALUES(?,?,?,?,?,?)",
                (fact_id, now(), "takedown", actor, reason, "{}"))
            self.db.execute("UPDATE epochs SET epoch=epoch+1, changed_at=? WHERE id=1", (now(),))
            self.db.commit()
            new_epoch = self.epoch()
        self._build_index()
        return {"ok": True, "fact_id": fact_id, "epoch": new_epoch,
                "served_after_seconds": 0, "status": "retracted"}

    def audit(self, fact_id: str) -> dict:
        f = self.db.execute("SELECT * FROM facts WHERE fact_id=?", (fact_id,)).fetchone()
        if not f:
            return {"ok": False, "error": "no such fact"}
        d = dict(f)
        for k in ("evidence", "checks", "cost", "danger_terms"):
            try:
                d[k] = json.loads(d[k] or "null")
            except Exception:
                pass
        t = self.db.execute("SELECT * FROM topics WHERE topic_id=?", (d["topic_id"],)).fetchone()
        d["topic"] = dict(t) if t else None
        d["audit_log"] = [dict(r) for r in self.db.execute(
            "SELECT ts, action, actor, reason FROM audit WHERE fact_id=? ORDER BY id", (fact_id,))]
        return {"ok": True, "fact": d}

    # ---------------------------------------------------------------- read
    def _match_topic(self, query: str):
        """Exact alias, then plural fold, then fuzzy for misspellings."""
        q = normalise(query)
        aliases = self._index["aliases"]
        if q in aliases:
            return set(aliases[q]), "exact", 1.0
        sq = singular(q)
        if sq in aliases:
            return set(aliases[sq]), "singular", 0.95
        if q + "s" in aliases:
            return set(aliases[q + "s"]), "plural", 0.95
        # typo tolerance: trigram overlap, then edit distance on short keys
        best, best_set, best_score = None, set(), 0.0
        qt = trigrams(q)
        for a, tid in aliases.items():
            if abs(len(a) - len(q)) > 4:
                continue
            score = jaccard(qt, self._index["trigrams"].get(a) or trigrams(a))
            if score > best_score:
                best, best_set, best_score = a, tid, score
        if best_score >= 0.55:
            return set(best_set), f"fuzzy:{best}", round(best_score, 2)
        cand = [a for a in aliases if a[:1] == q[:1] and abs(len(a) - len(q)) <= 2]
        for a in cand[:400]:
            if levenshtein(q, a, cap=2) <= 2:
                return set(aliases[a]), f"typo:{a}", 0.9
        return set(), "none", 0.0

    def fetch(self, query: str, reader_id: str = "anon", age_band: str = "8-10",
              safety: str = "standard", limit: int = 10) -> dict:
        t0 = time.perf_counter()
        self.invalidate_if_stale()
        topic_ids, how, conf = self._match_topic(query)
        band = AGE_BANDS.get(age_band, (8, 10))
        out, senses, dropped_age, dropped_safety, dropped_seen = [], [], 0, 0, 0
        for tid in sorted(topic_ids):
            t = self._index["topics"].get(tid) or {}
            facts = self._index["by_topic"].get(tid) or []
            senses.append({"topic_id": tid, "canonical": t.get("canonical"),
                           "sense": t.get("sense"), "facts": len(facts)})
            for f in facts:
                if f["min_age"] > band[0]:
                    dropped_age += 1
                    continue
                if safety == "strict" and json.loads(f["danger_terms"] or "[]"):
                    dropped_safety += 1
                    continue
                if reader_id and self._seen_reader(reader_id, f["fact_id"]):
                    dropped_seen += 1
                    continue
                out.append(f)
        out.sort(key=lambda f: (-(f["quality"] or 0), f["fact_id"]))
        out = out[:limit]
        if reader_id:
            self._mark_seen(reader_id, [f["fact_id"] for f in out])
        elapsed_ms = (time.perf_counter() - t0) * 1000
        return {
            "topic": query, "reader_id": reader_id, "age_band": age_band,
            "safety": safety, "match": how, "match_confidence": conf,
            "facts": [{"fact_id": f["fact_id"], "text": f["text"],
                       "subject": f["subject"], "quality": round(f["quality"], 3),
                       "topic_id": f["topic_id"]} for f in out],
            "senses": senses, "catalogue_miss": not topic_ids,
            "filtered": {"age": dropped_age, "safety": dropped_safety, "seen": dropped_seen},
            "server_ms": round(elapsed_ms, 3),
        }

    def _seen_reader(self, reader_id, fact_id):
        s = self._seen.get(reader_id)
        if s is None:
            s = {r["fact_id"] for r in self.db.execute(
                "SELECT fact_id FROM reader_seen WHERE reader_id=?", (reader_id,))}
            if len(self._seen) > 20000:  # prototype bound; see design note
                self._seen.clear()
            self._seen[reader_id] = s
        return fact_id in s

    def _start_flusher(self):
        """Reader history is written behind the fetch, not inside it.

        A synchronous INSERT plus commit per fetch cost about 59 ms at the median on one core,
        which is what the first load test measured. History only needs to be durable eventually,
        so writes are buffered and flushed every half second; a crash can lose at most that
        window, and the design note says so.
        """
        def loop():
            while True:
                time.sleep(0.5)
                self._flush_seen()
        t = threading.Thread(target=loop, daemon=True)
        t.start()

    def _flush_seen(self):
        with self._flush_lock:
            if not self._pending_seen:
                return
            batch, self._pending_seen = self._pending_seen, []
        with self.lock:
            self.db.executemany(
                "INSERT OR IGNORE INTO reader_seen(reader_id, fact_id, seen_at) VALUES(?,?,?)",
                batch)
            self.db.commit()

    def _mark_seen(self, reader_id, fact_ids):
        if not fact_ids:
            return
        s = self._seen.setdefault(reader_id, set())
        stamp = now()
        with self._flush_lock:
            for fid in fact_ids:
                s.add(fid)
                self._pending_seen.append((reader_id, fid, stamp))

    def stats(self) -> dict:
        q = lambda sql: self.db.execute(sql).fetchone()[0]
        return {
            "topics": q("SELECT count(*) FROM topics"),
            "aliases": q("SELECT count(*) FROM aliases"),
            "facts_live": q("SELECT count(*) FROM facts WHERE status='live'"),
            "facts_retracted": q("SELECT count(*) FROM facts WHERE status='retracted'"),
            "readers": q("SELECT count(DISTINCT reader_id) FROM reader_seen"),
            "epoch": self.epoch(),
        }
