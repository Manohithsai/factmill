#!/usr/bin/env python3
"""Load a measured JSONL run into a fresh catalogue, so the deployed prototype boots with
the facts the pipeline actually kept (and their evidence) rather than an empty database."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill.evidence import Topic          # noqa: E402
from factmill.store import Catalogue         # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jsonl", default="deliverables/samples.jsonl")
    ap.add_argument("--db", default="data/catalogue.db")
    ap.add_argument("--skip-topic", default="",
                    help="canonical topic left out of the seed, so a live run on the demo "
                         "topic generates from nothing instead of colliding with stored facts")
    args = ap.parse_args()
    recs = [json.loads(l) for l in Path(args.jsonl).read_text().splitlines() if l.strip()]
    cat = Catalogue(args.db)
    skip = (args.skip_topic or "").strip().lower()
    topics, added = {}, 0
    for r in recs:
        if r["status"] != "kept":
            continue
        key = r.get("topic_canonical") or r["topic"]
        if skip and key.lower() == skip:
            continue
        if key not in topics:
            t = Topic(query=r["topic"], canonical=r.get("topic_canonical") or r["topic"],
                      qid=r.get("topic_qid", ""), sense=r.get("sense", ""),
                      url=(r.get("evidence") or [{}])[0].get("source", ""),
                      aliases=r.get("topic_aliases") or [r["topic"]])
            topics[key] = cat.add_topic(t)
        q = next((c for c in r.get("checks", []) if c["name"] == "fun_judge"), {})
        res = cat.add_fact(topics[key], {
            "fact": r["fact"], "subject": key, "quality": r.get("quality", 0.5),
            "danger_terms": next((c["detail"].get("danger_terms", []) for c in r.get("checks", [])
                                  if c["name"] == "safe"), []),
            "min_age": r.get("min_age", 6),
            "evidence": {"citations": r.get("evidence", [])},
            "checks": r.get("checks", []), "cost": r.get("cost", {}),
            "model": r.get("model", ""), "actor": "seed"})
        added += int(res.get("stored", False))
    print(f"seeded {added} facts over {len(topics)} topics into {args.db}"
          f"{' (skipped ' + skip + ')' if skip else ''}: {cat.stats()}")


if __name__ == "__main__":
    main()
