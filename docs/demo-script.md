# Demo video: narration script

Recording: `demo/factmill-demo-silent.mp4`, 52 seconds of recorded actions, 1280x800, silent. Read it straight
through; the words are written to be spoken, not read. The submitted cut is
`demo/factmill-demo.mp4` (3 minutes 33 seconds): this screencast with the applicant's own recording
laid over it, each beat stretched to the length of the line he spoke. The times below are the
silent screencast's. If a line runs long, pause the screen.
The three page beats (stats, design note, benchmark) open a new page on the app, so the new
screen paints about eight seconds after the beat starts; start speaking when the page appears.

The brief's requirement: "A demo video, five minutes at most, showing a topic going through the
pipeline and facts being fetched from the catalogue." The submitted cut is 3 minutes 33 seconds and shows both.

| Time | On screen | Say |
| --- | --- | --- |
| 0:00 | intro | "This is Factmill. It takes a topic and returns facts that are true, safe and fun for a child aged six to twelve, and it shows its working for every one of them." |
| 0:03 | pipeline | "Two halves. Part one generates and verifies facts. Part two stores them and serves them in milliseconds. This is the running prototype, not a mock." |
| 0:14 | generate | "I am running it on octopus. First it resolves the topic to a Wikipedia article and its Wikidata claims. The model may only write facts from those passages, so there is something to check it against." |
Two sentences of the rejects line are not in the shipped cut: "This one used a word that is not safe for children." and "This one reads like a dictionary entry rather than a surprising fact." The fixed checks no longer produce those rejections on this topic, so the screen had nothing to match them. The words in the video are in `docs/demo-transcript.md`.

| 0:21 | rejects | "These are the rejects, each with the reason it failed. This one invented a number that is not in the evidence. This one used a word that is not safe for children. This one reads like a dictionary entry rather than a surprising fact. Nothing is thrown away quietly, and that reject log is how I measure recall: about seventy percent of good facts survive, so roughly a third are being lost, and that is the first thing I would fix." |
| 0:41 | fetch | "Now the catalogue. A fetch takes a topic, a reader, an age band and a safety level, and returns the best facts for that reader. Every response carries the tide header." |
| 1:00 | norepeat | "Ask again as the same reader and the same fact never comes back. That is per reader history, not a global filter." |
| 1:18 | otherreader | "A different reader gets them, because the history belongs to the reader." |
| 1:36 | typo | "Matching copes with how people actually type. A misspelling still finds octopus, a plural still finds the singular, and an everyday name finds the article." |
| 1:54 | miss | "A topic with no facts answers straight away and queues generation in the background, so a reader never waits for a model." |
| 2:16 | stats | "The catalogue counters. Topics, aliases, live facts, retractions, readers, and the epoch that makes a takedown land everywhere at once." |
| 2:37 | designnote | "The design note is three pages. Two diagrams, the seven checks, the arithmetic for fifty million facts, and a section called Ballast and Drift. Ballast is what the design keeps heavy on purpose: evidence first generation, the judge having to quote its source, refusing duplicates at insert. Drift is what will move as the corpus grows: the thresholds, the word list, the ranking weights." |
| 3:02 | benchmark | "Four models, same topics, same judge, so the differences are the model's. gpt-oss-120b converts slightly better but costs nearly three times as much per kept fact. gpt-oss-20b is the pick. qwen could not finish on the free tier. Gemini Flash-Lite is the slowest and the most expensive per fact." |
| 3:12 | end | "Everything is in the repository: the code, the tests, the ten topic sample as JSON lines, the precision and recall measured by an independent model, the load test, the benchmark, and a section on what does not work yet." |

## Numbers you can say out loud, all from the repository

- Ten topics, 215 candidate lines in `deliverables/samples.jsonl`: 90 kept, 125 rejected.
- Cost for the whole run: $0.00695 at list price, which is $0.0772 per 1,000 kept facts against
  the brief's $0.50 ceiling.
- Precision 100% on 12 audited facts (75.8 to 100% interval), recall 70.6% on 10 audited
  rejections, measured by an auditor that neither wrote nor judged the facts.
- The deployed instance: 0.128 s on the first request after a deploy, five fetches at 0.109 to
  0.364 s round trip, one live generation at 9.75 s.
- Fetch: 822 requests a second at concurrency 48 on one core, p99 18.8 ms server side, zero
  errors, tide header on all 30,000 responses. The brief asks for 2,000 a second at p99 under
  50 ms; the latency half is met and the throughput half needs about three cores, which the
  design note says plainly.
- Benchmark: gpt-oss-20b 48 kept from 108 candidates at $0.050 per 1,000; gpt-oss-120b 40 from
  84 at $0.141; Gemini Flash-Lite 32 from 64; qwen3.8-27b could not finish on the free tier.

## If you go long

Stop on any frame and talk. The three that reward it: the reject log (why facts are thrown
away), the design note page (Ballast and Drift), and the benchmark table (why gpt-oss-20b).
