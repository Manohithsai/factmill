---
title: Factmill
emoji: 🧪
colorFrom: indigo
colorTo: green
sdk: docker
app_port: 7860
pinned: false
---

# Factmill: verified fun facts at scale

A pipeline that takes a topic and returns short facts that are true, safe and fun for readers
aged 6 to 12, a catalogue that serves those facts in milliseconds, and a measured comparison of
the models that do the work. Built for the ADIIVA AI/ML intern take-home.

Everything in here runs on free tiers. No paid API credits were used.

## What is in the box

```
factmill/
  evidence.py    topic -> Wikipedia article + Wikidata claims, cached on disk
  checks.py      the seven checks, each with a recorded reason
  pipeline.py    generate, repair, judge, dedupe, cost accounting
  store.py       catalogue: insert with duplicate refusal, ranked fetch, takedown, audit
  service.py     FastAPI app: /api/generate, /api/fetch, /api/fact/{id}, /api/takedown/{id}
scripts/
  run_topics.py           run the 10 topics, write one JSON line per candidate
  eval_precision_recall.py measured precision and recall, no hand labelling
  bench_models.py         the same topics through several models, one fixed judge
  loadtest.py             fetch latency under concurrent load
  seed_catalogue.py       load a measured run into a fresh catalogue
docs/design-note.pdf      three pages: design, trade-offs ("Ballast and Drift"), results
docs/demo-script.md       narration script with per-beat timings for the demo video
demo/factmill-demo.mp4     the demo video, 3:33, narrated; the words are in docs/demo-transcript.md
deliverables/
  samples.jsonl           sample output for 10 topics, kept and rejected
  evaluation.json         precision, recall, cost, latency
  benchmark.json          model comparison
```

## Run it

```bash
pip install -r requirements.txt

# 1. the service (UI at /, API under /api)
export GROQ_API_KEY=...        # optional; any provider key enables live generation
uvicorn factmill.service:app --port 8000

# 2. generate a topic from the command line
python scripts/run_topics.py --model groq:llama-3.3-70b-versatile \
    --judge groq:llama-3.1-8b-instant

# 3. measure
python scripts/eval_precision_recall.py --auditor gemini:gemini-2.5-flash
python scripts/bench_models.py --models groq:llama-3.3-70b-versatile,groq:llama-3.1-8b-instant \
    --judge gemini:gemini-2.5-flash
python scripts/loadtest.py --requests 20000 --concurrency 32

# 4. tests
python -m unittest discover -s tests -v
```

## How it works, in one paragraph each

**Part 1, generate and verify.** A topic is resolved to a Wikipedia article and its Wikidata
claims, and those passages are the only thing a fact may be written from. A model writes
candidates against that evidence. Six deterministic checks run first because they are free:
clear, safe, neutral, age, fun, and an evidence check that every number and most content words
in the fact appear in the passages it cites. Candidates whose only fault is clumsy wording get
one simplification pass. Survivors go to a judge model, which must point at the span in the
evidence that supports the fact. Only a fact that passes every check is kept, and every
rejection carries its reason.

**Part 2, store and fetch.** The catalogue is SQLite with an in-process index. Topic matching
is exact alias, then plural fold, then trigram and edit-distance fuzzy match, so "cow" finds
cattle and "octopusses" finds octopus. Facts are ranked by a quality score and filtered by age
band and safety level; a per-reader table means the same fact is never served twice to the same
reader. A miss returns immediately and queues generation in the background, so nobody waits.
Insert refuses a near-duplicate by signature and by token and character n-gram similarity. A
takedown marks the fact retracted, bumps a catalogue epoch that invalidates every index, and
writes an audit row. Every fetch response carries the header `X-Catalogue-Tide: ebb`.

**Part 3, benchmark.** The same topics go through each model with the judge and the evidence
held fixed, so the differences are the model's. See `deliverables/benchmark.json` and the design
note for the table.

## Results, measured

Everything below comes from runs recorded in `deliverables/`. No number here is an estimate.

**Part 1, ten topics** (`deliverables/samples.jsonl`, `deliverables/run-summary.json`)

| | |
| --- | --- |
| Topics run | 10, including an ambiguous name (Mercury), fiction (Godzilla), a living person (Lionel Messi), a place and a thinly documented species |
| Candidates produced | 132 |
| Kept | 85 candidates |
| Rejected | 47, each with its reason |
| Cost of the whole run | $0.00319 at list price, 35,047 prompt and 18,952 completion tokens, 43 model calls |
| Cost per 1,000 kept facts | **$0.0375**, against the brief's $0.50 ceiling |
| Generator / judge | `groq:openai/gpt-oss-20b` / `gemini:gemini-flash-lite-latest` |

**Precision and recall** (`deliverables/evaluation.json`)

Measured by an auditor model that neither wrote nor judged the facts (`groq:allam-2-7b`):

| Measure | Value | 95% interval | n |
| --- | --- | --- | --- |
| Precision, kept facts really true and safe | 100% | 92.1 to 100% | 45 |
| Recall, good facts kept | 72.6% | 60.4 to 82.1% | 26 rejections audited |

Four auditor responses came back empty and are counted for neither side, so the audit says what it measured rather than filling the gap. The shape is unchanged: kept facts hold up, and about a quarter of good facts are still being thrown away. Recall is the honest weak spot of this pipeline.

**Part 3, model benchmark** (`deliverables/benchmark.json`)

| Model | Kept | Candidates | Keep rate | USD per 1,000 kept | Median call |
| --- | --- | --- | --- | --- | --- |
| groq:openai/gpt-oss-20b | 57 | 84 | 68% | $0.0326 | 879 ms |
| groq:openai/gpt-oss-120b | 61 | 82 | 74% | $0.0895 | 1470 ms |
| gemini:gemini-flash-lite-latest | 37 | 55 | 67% | $0.0000 | 1168 ms |
| groq:qwen/qwen3.8-27b | 25 | 29 | 86% | $0.0000 | 6484 ms |

**Which I would use:** gpt-oss-20b. It keeps 68% of candidates at $0.0326 per 1,000 kept. gpt-oss-120b keeps 74%, which is 6 points more for 2.7 times the cost per kept fact; qwen3.8-27b keeps the most (86%) but is the slowest at 6.5 s a call and failed 7 calls; Gemini Flash-Lite is free on its tier at 67% and 1.2 s a call. The judge runs on a free tier, so the whole bill is the generator's tokens.

**Fetch latency under load** (`deliverables/loadtest.json`)

30,000 requests at concurrency 48 against the running prototype on one core: 822 requests a second, p50 0.5 ms and p99 18.8 ms server-side, zero errors, tide header on 30,000 of 30,000 responses. The brief asks for 2,000 a second at p99 under 50 ms, so the latency half is met with room and the throughput half needs about three cores at this per-request cost.

The first version of the prototype measured 59 ms at the median and 117 ms at p99, because every fetch committed reader history to SQLite inside the request. Buffering those writes behind the response, flushed every half second, is what moved p99 to 18.8 ms.

## What does not work yet

- Recall is about 73%. The checks are conservative: reading age, the support rule and the judge's surprise threshold each reject facts a human would keep. Word overlap cannot tell a paraphrase from an invention, so support is decided by the judge's quoted span, and the judge errs strict: "hunt crustaceans, bivalves, gastropods" against "eat crabs, clams, snails" is refused.
- A living person is the thinnest topic: Lionel Messi kept 5 of 14 candidates. Most claims about him are either not stated in the article or too dull to pass the surprise threshold, and the pipeline returns five rather than padding to ten.
- The judge is a model, so it has blind spots. Two auditors from different families disagree on 4 of 41 kept facts (all of them about octopus reproduction or two specific octopus facts), and a handful of auditor calls return nothing parseable, so the audit sample is limited to what came back.
- Dedupe scans the topic's own bucket. Fine at 50 facts a topic, wrong at 50,000: that needs locality-sensitive hashing.
- Reading age uses the share of three-syllable words plus a hand-curated jargon list. It is a proxy, tuned on this corpus.
- English, prose evidence only. No tables, images or non-English articles.
- The 2,000 rps target is arithmetic in the design note, not a running system.

## Named dependencies

Python 3.11, FastAPI, Uvicorn, SQLite, requests. Evidence from the Wikipedia and Wikidata APIs.
Models: Groq (`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`, `allam-2-7b`), Google (`gemini-flash-lite-latest`), Pollinations (Nemotron 3.5 Lightning) as a keyless fallback. All on free tiers.

## AI coding assistants

Disclosed as the brief asks. Claude (via the applicant's own Claude account) was used as a
coding assistant for parts of the code and the write-up. The pipeline's checking is done by the
pipeline itself: no fact was checked or labelled by hand.
