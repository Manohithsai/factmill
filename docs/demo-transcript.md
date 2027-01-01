# Demo video: what is said, and when

`demo/factmill-demo.mp4`, 3 minutes 33 seconds (213.3 s), 1280x800. The applicant recorded the
narration himself; this is a machine transcript of that recording, corrected only where the
transcriber misheard a name ("fact meal" for Factmill, "tied header" for tide header, "catalog
FH" for catalogue). The wording is his, not the script's.

The screen time of each section is the length of the line he spoke for it, so the page he is
talking about is on screen for as long as he talks about it.

| Starts | Section | What he says |
| --- | --- | --- |
| 0:00.0 | intro | "This is Factmill. It takes a topic and returns facts that are true, safe and fun for a child aged six to twelve, and it shows its working for every one of them." |
| 0:11.7 | pipeline | "Two halves. Part 1 generates verified facts, part 2 stores them and serves them in milliseconds. This is the running prototype, not a mock." |
| 0:22.2 | generate | "I'm running it on octopus. First it resolves the topic to a Wikipedia article and its Wikidata claims. The model may only write facts from those passages, so there is something to check it against." |
| 0:38.4 | rejects | "These are the rejects, each with the reason it failed. This one invented a number that is not in the evidence. Nothing is thrown away quietly, and that reject log is how I measure recall. About 70% of good facts survive, so roughly a third are being lost, and that is the first thing I would fix." |
| 1:04.8 | fetch | "Now the catalogue. A fetch takes a topic, a reader, an age band and a safety level, and returns the best facts for that reader. Every response carries the tide header." |
| 1:21.9 | norepeat | "Ask again as the same reader and the same facts never come back. That is per-reader history, not a global filter." |
| 1:34.7 | otherreader | "A different reader gets them, because the history belongs to the reader." |
| 1:40.1 | typo | "Matching copes with how people actually type: a misspelling still finds octopus, a plural still finds the singular, and an everyday name finds the article." |
| 1:55.1 | miss | "A topic with no facts answers straight away and queues generation in the background, so a reader never waits for the model." |
| 2:06.7 | stats | "The catalogue counters: topics, aliases, live facts, retractions, readers, and the epoch that makes a takedown land everywhere at once." |
| 2:18.6 | design note | "The design note is three pages: two diagrams, the seven checks, the arithmetic for 50 million facts, and a section called Ballast and Drift. Ballast is what the design keeps heavy on purpose: evidence first, generation, the judge having to quote its source, refusing duplicates at insert. Drift is what will move as the corpus grows: the thresholds, the word list, the ranking weights." |
| 2:49.6 | benchmark | "Four models, same topics, same judge, so the differences are the model's. gpt-oss-120b converts slightly better but costs nearly three times as much per kept fact. gpt-oss-20b is the pick; qwen could not finish on that free tier." |
| 3:16.2 | end | "Everything is in the repository: the code, the tests, the ten-topic sample as JSON lines, the precision and recall measured by an independent model, the load test, the benchmark, and the section on what does not work yet." |

## What the cut changes

Three edits were made to the recording, all on pauses, none audible as a cut:

- At 0:43 of the recording he began a sentence with "This is one,", stopped, and restarted it as
  "this one invented a number". The false start is removed and the two halves are joined with
  0.20 s of silence.
- He ended the benchmark section with "Gemini flash-lite is the slowest and the most expensive per
  fact." The benchmark table on screen shows Gemini at USD 0.0 per 1,000 kept, the same as qwen,
  so that sentence is not in the cut. The join sits on the 0.46 s pause before it and the 0.35 s
  pause after it. The rest of the line is intact.
- Two sentences of the rejects line are not in the cut: "This one used a word that is not safe for
  children." and "This one reads like a dictionary entry rather than a surprising fact." The fixed
  checks no longer produce those rejections on this topic, so the reject log on screen had nothing
  to match them. The join sits on the 1.1 s pause before and the 0.6 s pause after.

Everything else he said is in the video. The silent screencast before narration is
`demo/factmill-demo-silent.mp4`; the cut points are recorded in `demo/voice-cuts.json`, and
`scripts/merge_voice.py` rebuilds the cut from them.
