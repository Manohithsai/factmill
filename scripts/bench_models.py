#!/usr/bin/env python3
"""Part 3: the same topics through several models, one fixed independent judge.

For each model we record how many candidates it produced, how many survived each check, what
it cost at list price, and how fast each call was. Generation is the variable; the judge and
the evidence are held constant so the comparison is like for like.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from factmill import pipeline                     # noqa: E402
from factmill.config import DATA                  # noqa: E402
from factmill.store import Catalogue              # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", required=True, help="comma separated provider:model")
    ap.add_argument("--judge", required=True)
    ap.add_argument("--topics", default=str(DATA / "topics.json"))
    ap.add_argument("--limit-topics", type=int, default=10)
    ap.add_argument("--candidates", type=int, default=12)
    ap.add_argument("--out", default="deliverables/benchmark.json")
    args = ap.parse_args()

    topics = [t["topic"] for t in json.loads(Path(args.topics).read_text())["topics"]]
    topics = topics[:args.limit_topics]
    rows = []
    for model in [m.strip() for m in args.models.split(",") if m.strip()]:
        db = DATA / f"bench-{model.replace(':','-').replace('/','-')}.db"
        if db.exists():
            db.unlink()          # a fresh catalogue per model, so keep counts are real
        cat = Catalogue(str(db))
        agg = {"model": model, "topics": 0, "kept": 0, "rejected": 0, "calls": 0,
               "failed_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
               "latencies": [], "check_fail": {}, "usd": 0.0, "valid_json": 0,
               "elapsed_s": 0.0}
        for topic in topics:
            run = pipeline.run_topic(topic, model, args.judge, catalogue=cat,
                                     candidates=args.candidates, rounds=1)
            agg["topics"] += 1
            agg["kept"] += len(run.kept)
            agg["rejected"] += len(run.rejected)
            agg["elapsed_s"] += run.elapsed_s
            for c in run.calls:
                agg["calls"] += 1
                agg["failed_calls"] += int(not c.ok)
                agg["prompt_tokens"] += c.prompt_tokens
                agg["completion_tokens"] += c.completion_tokens
                agg["usd"] += c.cost_usd
                if c.provider == model.split(":")[0] and c.ok:
                    agg["latencies"].append(c.latency_ms)
                    agg["valid_json"] += 1
            for r in run.rejected:
                for reason in r.get("reasons", []):
                    key = reason.split(":")[0]
                    agg["check_fail"][key] = agg["check_fail"].get(key, 0) + 1
        lat = sorted(agg.pop("latencies"))
        agg["median_latency_ms"] = lat[len(lat) // 2] if lat else None
        agg["p95_latency_ms"] = lat[int(0.95 * (len(lat) - 1))] if lat else None
        agg["usd_per_kept_fact"] = round(agg["usd"] / agg["kept"], 6) if agg["kept"] else None
        agg["usd_per_1000_kept"] = round(agg["usd"] / agg["kept"] * 1000, 4) if agg["kept"] else None
        agg["kept_per_topic"] = round(agg["kept"] / max(1, agg["topics"]), 2)
        agg["candidates"] = agg["kept"] + agg["rejected"]
        agg["keep_rate"] = round(agg["kept"] / max(1, agg["candidates"]), 3)
        rows.append(agg)
        Path(args.out).write_text(json.dumps(rows, indent=2))   # partial results survive a stop
        print(json.dumps({k: agg[k] for k in ("model", "kept", "candidates", "keep_rate",
                                              "usd_per_1000_kept", "median_latency_ms",
                                              "failed_calls")}, indent=2), flush=True)
    Path(args.out).write_text(json.dumps(rows, indent=2))
    print(f"\nbenchmark -> {args.out}")


if __name__ == "__main__":
    main()
