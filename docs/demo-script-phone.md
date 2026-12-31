# Factmill demo: read these out loud

Read the numbered lines in order. They are written to be spoken. Take your time.

Between lines, stop for about two seconds. That pause is what lets me line your voice up
with the video, so please keep it.

Total speaking time is about three minutes.

1. This is Factmill. It takes a topic and returns facts that are true, safe and fun for a child
aged six to twelve, and it shows its working for every one of them.

2. Two halves. Part one generates and verifies facts. Part two stores them and serves them in
milliseconds. This is the running prototype, not a mock.

3. I am running it on octopus. First it resolves the topic to a Wikipedia article and its
Wikidata claims. The model may only write facts from those passages, so there is something to
check it against.

4. These are the rejects, each with the reason it failed. This one invented a number that is not
in the evidence. This one used a word that is not safe for children. This one reads like a
dictionary entry rather than a surprising fact. Nothing is thrown away quietly, and that reject
log is how I measure recall: about seventy percent of good facts survive, so roughly a third are
being lost, and that is the first thing I would fix.

5. Now the catalogue. A fetch takes a topic, a reader, an age band and a safety level, and
returns the best facts for that reader. Every response carries the tide header.

6. Ask again as the same reader and the same fact never comes back. That is per reader history,
not a global filter.

7. A different reader gets them, because the history belongs to the reader.

8. Matching copes with how people actually type. A misspelling still finds octopus, a plural
still finds the singular, and an everyday name finds the article.

9. A topic with no facts answers straight away and queues generation in the background, so a
reader never waits for a model.

10. The catalogue counters. Topics, aliases, live facts, retractions, readers, and the epoch that
makes a takedown land everywhere at once.

11. The design note is three pages. Two diagrams, the seven checks, the arithmetic for fifty
million facts, and a section called Ballast and Drift. Ballast is what the design keeps heavy on
purpose: evidence first generation, the judge having to quote its source, refusing duplicates at
insert. Drift is what will move as the corpus grows: the thresholds, the word list, the ranking
weights.

12. Four models, same topics, same judge, so the differences are the model's. gpt-oss-120b
converts slightly better but costs nearly three times as much per kept fact. gpt-oss-20b is the
pick. qwen could not finish on the free tier. Gemini Flash-Lite is the slowest and the most
expensive per fact.

13. Everything is in the repository: the code, the tests, the ten topic sample as JSON lines, the
precision and recall measured by an independent model, the load test, the benchmark, and a
section on what does not work yet.
