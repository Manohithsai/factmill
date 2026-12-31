"""The deployed prototype: pipeline on one side, catalogue on the other, in one process.

Endpoints
  GET  /                      demo UI (generate a topic, fetch facts)
  POST /api/generate          run Part 1 for a topic and store what passes
  POST /api/fetch             Part 2 fetch; every response carries X-Catalogue-Tide: ebb
  GET  /api/fact/{fact_id}    full audit record for one fact
  POST /api/takedown/{id}     retract a fact everywhere
  GET  /api/stats             catalogue counters
  GET  /healthz               liveness
"""
import asyncio
import json
import os
import time
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from . import pipeline
from .config import ROOT
from .providers import available
from .store import Catalogue

DB_PATH = os.environ.get("FACTMILL_DB", str(ROOT / "data" / "catalogue.db"))
CAT = Catalogue(DB_PATH)
app = FastAPI(title="Factmill", version="0.1")

TIDE_HEADER = ("X-Catalogue-Tide", "ebb")   # required on every fetch response by the brief
DEFAULT_MODEL = os.environ.get("FACTMILL_MODEL") or (available() or ["pollinations:openai"])[0]
JUDGE_MODEL = os.environ.get("FACTMILL_JUDGE") or DEFAULT_MODEL
_queue: asyncio.Queue = asyncio.Queue()
_stats = {"generated": 0, "fetches": 0, "misses": 0}


def _measured_average():
    """The ten-topic average from the measured run, so a single topic cannot look like the
    headline cost. Read from the artefact, never recomputed by guess."""
    try:
        rows = json.loads((ROOT / "deliverables" / "run-summary.json").read_text())
        usd = sum((r.get("cost") or {}).get("usd_total", 0) for r in rows)
        # "kept" means facts that passed every check, which is what the brief's cost figure
        # counts. Duplicates refused at insert are a separate category and are not counted here.
        lines = (ROOT / "deliverables" / "samples.jsonl").read_text().splitlines()
        kept = sum(1 for line in lines if line.strip() and json.loads(line).get("status") == "kept")
        return {"topics": len(rows), "kept": kept,
                "usd_per_1000_kept": round(usd / kept * 1000, 4) if kept else None}
    except Exception:
        return None


class FetchReq(BaseModel):
    topic: str
    reader_id: str = "anon"
    age_band: str = "8-10"
    safety: str = "standard"
    limit: int = 10


class GenerateReq(BaseModel):
    topic: str
    model: str | None = None
    candidates: int = 14


def _with_tide(payload, status=200):
    return JSONResponse(payload, status_code=status, headers={TIDE_HEADER[0]: TIDE_HEADER[1]})


@app.get("/healthz")
def healthz():
    return {"ok": True, "model": DEFAULT_MODEL, "judge": JUDGE_MODEL,
            "available": available(), "catalogue": CAT.stats()}


@app.get("/api/stats")
def stats():
    return {**CAT.stats(), **_stats, "epoch": CAT.epoch()}


@app.post("/api/fetch")
def fetch(req: FetchReq, request: Request):
    t0 = time.perf_counter()
    out = CAT.fetch(req.topic, req.reader_id, req.age_band, req.safety, req.limit)
    out["server_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    _stats["fetches"] += 1
    if out["catalogue_miss"]:
        _stats["misses"] += 1
        try:
            _queue.put_nowait(req.topic)   # background fill; the reader does not wait
        except asyncio.QueueFull:
            pass
        out["queued_for_generation"] = True
    return _with_tide(out)


@app.post("/api/fetch-lean")
async def fetch_lean(request: Request):
    """Same fetch, without the framework's request model, for the throughput measurement.

    Kept as a separate route so the comparison is honest: same catalogue, same ranking, same
    filters, only the per-request overhead differs.
    """
    body = await request.json()
    t0 = time.perf_counter()
    out = CAT.fetch(body.get("topic", ""), body.get("reader_id", "anon"),
                    body.get("age_band", "8-10"), body.get("safety", "standard"),
                    int(body.get("limit", 10)))
    out["server_ms"] = round((time.perf_counter() - t0) * 1000, 3)
    return Response(json.dumps(out), media_type="application/json",
                    headers={TIDE_HEADER[0]: TIDE_HEADER[1]})


@app.post("/api/generate")
def generate(req: GenerateReq):
    model = req.model or DEFAULT_MODEL
    judge = JUDGE_MODEL
    # What the catalogue already holds for this topic. A topic that is already covered answers
    # with those facts and then adds new ones; a repeat is not a failure and is not shown as one.
    try:
        before = CAT.fetch(req.topic, "catalogue", "8-10", "standard", 10) or {}
    except Exception as e:  # never let the preview of stored facts break a run
        print("catalogue lookup failed:", e)
        before = {}
    run = pipeline.run_topic(req.topic, model, judge, catalogue=CAT,
                             candidates=req.candidates)
    _stats["generated"] += 1
    repeats = [r for r in run.rejected if any(x.startswith("new:") for x in r.get("reasons", []))]
    failed = [r for r in run.rejected if not any(x.startswith("new:") for x in r.get("reasons", []))]
    return _with_tide({
        "run_id": run.run_id, "topic": run.topic, "notes": run.notes,
        "elapsed_s": run.elapsed_s, "cost": run.cost_summary(),
        "existing": {"count": len(before.get("facts") or []),
                     "facts": [f.get("text") or f.get("fact") or "" for f in (before.get("facts") or [])]},
        "kept": [{"fact": k["fact"], "quality": k["quality"], "evidence": k["evidence"][:2],
                  "stored": k.get("stored")} for k in run.kept],
        "rejected": [{"fact": r["fact"], "reasons": r["reasons"]} for r in failed],
        "already_held": {"count": len(repeats),
                         "facts": [r["fact"] for r in repeats]},
        "model": model, "judge_model": judge,
        "measured_average": _measured_average(),
    })


@app.get("/api/fact/{fact_id}")
def fact(fact_id: str):
    return CAT.audit(fact_id)


@app.post("/api/takedown/{fact_id}")
def takedown(fact_id: str, reason: str = "operator request"):
    return CAT.takedown(fact_id, reason)


@app.get("/design-note")
def design_note():
    """The three page design note, served from the deployed app so a reviewer can open it."""
    from fastapi.responses import FileResponse
    return FileResponse(ROOT / "docs" / "design-note.pdf", media_type="application/pdf")


@app.get("/benchmark", response_class=HTMLResponse)
def benchmark():
    rows = json.loads((ROOT / "deliverables" / "benchmark.json").read_text())
    head = ("<tr><th>model</th><th>kept</th><th>candidates</th><th>keep rate</th>"
            "<th>USD per 1,000 kept</th><th>median ms</th></tr>")
    body = "".join(
        f"<tr><td>{r['model']}</td><td>{r['kept']}</td><td>{r['candidates']}</td>"
        f"<td>{r['keep_rate']:.0%}</td><td>{r.get('usd_per_1000_kept')}</td>"
        f"<td>{r.get('median_latency_ms')}</td></tr>" for r in rows)
    return (f"<html><body style='font:14px -apple-system,sans-serif;background:#0f1115;color:#e8eaf0;padding:24px'>"
            f"<h2>Part 3: model benchmark</h2><p>Same topics, same evidence, same judge for every row.</p>"
            f"<table border=1 cellpadding=6 style='border-collapse:collapse'>{head}{body}</table></body></html>")


@app.get("/", response_class=HTMLResponse)
def index():
    return (Path(__file__).parent / "ui.html").read_text()


@app.on_event("startup")
async def _startup():
    async def worker():
        while True:
            topic = await _queue.get()
            try:
                await asyncio.to_thread(pipeline.run_topic, topic, DEFAULT_MODEL,
                                        JUDGE_MODEL, CAT, None, 10, 14, 1, 5, "queue")
            except Exception as e:  # keep the worker alive
                print("queue generation failed:", e)
            finally:
                _queue.task_done()
    asyncio.create_task(worker())
