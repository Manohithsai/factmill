#!/usr/bin/env python3
"""Measure fetch latency under load against the running prototype.

Threads, not asyncio, so the client is not the bottleneck on a single core. Reports
throughput, p50/p95/p99 server-side and end-to-end, error rate, and whether the
X-Catalogue-Tide header was present on every response.
"""
import argparse
import json
import random
import statistics
import threading
import time

import requests


def worker(url, n, topics, readers, out, errors, headers_ok, latencies, counts):
    s = requests.Session()
    local = []
    for _ in range(n):
        topic = random.choice(topics)
        body = {"topic": topic, "reader_id": random.choice(readers),
                "age_band": random.choice(["6-8", "8-10", "10-12"]),
                "safety": "standard", "limit": 10}
        t0 = time.perf_counter()
        try:
            r = s.post(url, json=body, timeout=10)
            dt = (time.perf_counter() - t0) * 1000
            local.append(dt)
            if r.status_code != 200:
                errors.append(r.status_code)
                continue
            counts["responses"] += 1
            if r.headers.get("X-Catalogue-Tide") == "ebb":
                headers_ok.append(True)
            d = r.json()
            out.append(d.get("server_ms", 0))
        except Exception as e:
            errors.append(str(e)[:80])
    latencies.extend(local)


def pct(vals, p):
    if not vals:
        return float("nan")
    vals = sorted(vals)
    k = max(0, min(len(vals) - 1, int(round((p / 100.0) * (len(vals) - 1)))))
    return round(vals[k], 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000/api/fetch")
    ap.add_argument("--requests", type=int, default=20000)
    ap.add_argument("--concurrency", type=int, default=32)
    ap.add_argument("--topics", default="octopus,volcanoes,the moon,Mercury,godzilla,"
                                         "Mount Everest,honey bee,axolotl,Sahara Desert")
    ap.add_argument("--readers", type=int, default=5000)
    ap.add_argument("--out", default="deliverables/loadtest.json")
    args = ap.parse_args()
    topics = [t.strip() for t in args.topics.split(",") if t.strip()]
    readers = [f"reader-{i}" for i in range(args.readers)]
    per = max(1, args.requests // args.concurrency)
    server_ms, errors, headers_ok, lat = [], [], [], []
    counts = {"responses": 0}
    threads = [threading.Thread(target=worker, args=(args.url, per, topics, readers, server_ms,
                                                     errors, headers_ok, lat, counts))
               for _ in range(args.concurrency)]
    t0 = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.perf_counter() - t0
    total = len(lat)
    res = {
        "url": args.url, "requests": total, "concurrency": args.concurrency,
        "wall_s": round(wall, 2), "rps": round(total / wall, 1),
        "errors": len(errors), "error_sample": errors[:5],
        "tide_header_on_all": (len(headers_ok) == counts["responses"]) if counts["responses"] else None,
        "tide_header_count": f"{len(headers_ok)}/{counts['responses']}",
        "end_to_end_ms": {"p50": pct(lat, 50), "p95": pct(lat, 95), "p99": pct(lat, 99),
                          "max": round(max(lat), 3) if lat else None},
        "server_ms": {"p50": pct(server_ms, 50), "p95": pct(server_ms, 95),
                      "p99": pct(server_ms, 99)},
    }
    print(json.dumps(res, indent=2))
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)


if __name__ == "__main__":
    main()
