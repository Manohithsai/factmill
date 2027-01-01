# What goes where

A checklist against the eight things the brief asks for. Every number quoted here comes from a
file in `deliverables/`.

| The brief asks for | Where it is |
| --- | --- |
| 1. A repository we can run | this repository. `pip install -r requirements.txt`, then `uvicorn factmill.service:app --port 8000`. `python -m unittest discover -s tests` runs the 27 tests. |
| 2. A deployed URL | the Render service built from this repo. Free tier: it sleeps after 15 minutes idle and cold-starts on the next request; the catalogue is rebuilt from the measured JSONL at every boot, so it survives restarts and redeploys. |
| 3. A demo video, five minutes at most | `demo/factmill-demo.mp4`, 3 minutes 33 seconds: the applicant's own voice over the recorded screencast, a topic going through the pipeline and facts fetched from the catalogue. The silent screencast it was cut from is `demo/factmill-demo-silent.mp4` (52 seconds of recorded actions, stretched to his line lengths); the script he read is `docs/demo-script-phone.md`; the words actually spoken are in `docs/demo-transcript.md`. |
| 4. A design note, four pages at most, diagram, trade-offs titled "Ballast and Drift" | `docs/design-note.pdf`, 3 pages, one figure showing Part 1 and Part 2, trade-offs section titled "Ballast and Drift". Also served at `/design-note` on the deployed app. |
| 5. Sample output for 10 topics as JSON Lines, one candidate per line, kept and rejected, with a `lumenRef` field | `deliverables/samples.jsonl`, 132 lines, every line carrying `"lumenRef": "K7-heron"`. |
| 6. Measured evaluation: precision, recall, cost per 1,000 kept, fetch latency under load | `deliverables/evaluation.json`, `deliverables/run-summary.json`, `deliverables/loadtest.json`, `deliverables/loadtest-handler.json`. |
| 7. Benchmark results | `deliverables/benchmark.json`, four models, one fixed judge. Also at `/benchmark` on the deployed app. |
| 8. What does not work yet | last section of the design note, and the same list in the README. |

## Every fetch carries the tide header

`X-Catalogue-Tide: ebb` is set on every fetch response, and the load test asserts it on every
response it received (30,000 of 30,000 in the recorded run).

## Named dependencies

Python 3.11, FastAPI, Uvicorn, SQLite, requests, reportlab (design note), matplotlib (diagrams),
Playwright with system Chrome (recording), ffmpeg (video). Evidence from the Wikipedia and
Wikidata APIs. Models: Groq `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`,
`allam-2-7b`; Google `gemini-flash-lite-latest`; Pollinations as a keyless fallback. All free
tiers.

## AI coding assistants

Claude, through the applicant's own Claude account, and Instinct were used as coding assistants
for the code, the tests and the write-up. No fact was checked or labelled by hand: the pipeline
does the checking, and the evaluation measures the pipeline with a model from a third family.
