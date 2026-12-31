#!/usr/bin/env python3
"""Run the pipeline over the topic set and write one JSON line per candidate.

Usage:
  python scripts/run_topics.py --model groq:llama-3.3-70b-versatile \
      --judge groq:llama-3.1-8b-instant --out deliverables/samples.jsonl
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill import pipeline          # noqa: E402
from factmill.config import DATA, DELIV, ROOT   # noqa: E402
from factmill.store import Catalogue   # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--judge", required=True)
    ap.add_argument("--topics", default=str(DATA / "topics.json"))
    ap.add_argument("--out", default=str(DELIV / "samples.jsonl"))
    ap.add_argument("--summary", default=str(DELIV / "run-summary.json"))
    ap.add_argument("--candidates", type=int, default=14)
    ap.add_argument("--rounds", type=int, default=2)
    ap.add_argument("--db", default=str(DATA / "catalogue.db"))
    ap.add_argument("--resume", action="store_true", help="skip topics already in the summary")
    args = ap.parse_args()

    topics = [t["topic"] for t in json.loads(Path(args.topics).read_text())["topics"]]
    cat = Catalogue(args.db)
    out_path = Path(args.out); sum_path = Path(args.summary)
    done = set()
    if args.resume and sum_path.exists():
        summary = json.loads(sum_path.read_text())
        done = {r["topic"] for r in summary}
        print(f"resuming, {len(done)} topics already done", flush=True)
    else:
        summary = []
    lines = []
    if out_path.exists() and not args.resume:
        out_path.unlink()
    for topic in topics:
        if topic in done:
            continue
        run = pipeline.run_topic(topic, args.model, args.judge, catalogue=cat,
                                 candidates=args.candidates, rounds=args.rounds)
        cost = run.cost_summary()
        for rec in run.kept + run.rejected:
            rec = dict(rec)
            rec["model"] = args.model
            rec["judge_model"] = args.judge
            rec["cost"] = {**cost, **(rec.get("cost") or {})}
            lines.append(rec)
        with out_path.open("a") as fh:
            for rec in lines[-len(run.kept) - len(run.rejected):]:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        summary.append({"topic": topic, "canonical": run.topic.get("canonical"),
                        "sense": run.topic.get("sense"), "notes": run.notes,
                        "elapsed_s": run.elapsed_s, "cost": cost,
                        "kept": len(run.kept), "rejected": len(run.rejected)})
        sum_path.write_text(json.dumps(summary, indent=2))
        print(f"{topic:16s} kept {len(run.kept):2d}  rejected {len(run.rejected):2d}  "
              f"${cost['usd_per_1000_kept']:.4f}/1000 kept  {run.elapsed_s}s", flush=True)
    sum_path.write_text(json.dumps(summary, indent=2))
    print(f"\n{len(lines)} candidate lines -> {args.out}")
    print(f"catalogue: {cat.stats()}")


if __name__ == "__main__":
    main()
