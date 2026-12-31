#!/usr/bin/env python3
"""Record the demo: drive the running app with a real browser, capture frames with timestamps.

Frames are captured continuously (about three a second, plus one per action), so the narration
can later be aligned to what is on screen instead of guessed.
"""
import argparse
import json
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path("/workspace/factmill/demo")
FRAMES = OUT / "frames"


class Recorder:
    def __init__(self, page, every=0.3):
        self.page = page
        self.every = every
        self.frames = []
        self.t0 = time.time()
        FRAMES.mkdir(parents=True, exist_ok=True)
        for f in FRAMES.glob("*.png"):
            f.unlink()

    def snap(self):
        t = time.time() - self.t0
        path = FRAMES / f"{len(self.frames):05d}.png"
        self.page.screenshot(path=str(path))
        self.frames.append({"t": round(t, 3), "file": path.name})

    def hold(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            self.snap()
            time.sleep(self.every)

    def mark(self, name):
        return round(time.time() - self.t0, 3)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--out", default=str(OUT / "recording.json"))
    ap.add_argument("--beats", default="", help="comma separated beat names to record (default all)")
    ap.add_argument("--hold-multiplier", type=float, default=1.0,
                    help="stretch every pause, so the recording has room for narration")
    args = ap.parse_args()

    beats = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--no-sandbox",
                                                             "--force-device-scale-factor=1"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        rec = Recorder(page)

        only = {b.strip() for b in args.beats.split(",") if b.strip()}

        def beat(name, narration, fn, min_hold=0.0, pre=None):
            if only and name not in only:
                return
            if pre:                      # navigate and let the page paint before we start filming
                pre()
                page.wait_for_load_state("load")
                page.wait_for_timeout(1800)
            start = rec.mark(name)
            fn()
            if min_hold:
                rec.hold(min_hold * args.hold_multiplier)
            beats.append({"name": name, "narration": narration, "start": start,
                          "end": rec.mark(name)})

        def go_home():
            page.goto(args.url, wait_until="load")
            page.wait_for_timeout(600)

        def gen(topic):
            def _():
                page.fill("#topic", topic)
                page.click("#go")
                page.wait_for_selector("#gout .fact, #gout .meta", timeout=120000)
                page.wait_for_timeout(800)
            return _

        def fetch(topic, reader, band="8-10", safety="standard"):
            def _():
                page.fill("#ftopic", topic)
                page.fill("#reader", reader)
                page.select_option("#band", band)
                page.select_option("#safety", safety)
                page.click("#fgo")
                page.wait_for_timeout(900)
            return _

        beat("intro", "This is Factmill. A topic goes in, and checked facts come out. "
                      "It was built for the ADIIVA take-home on verified fun facts at scale.",
             go_home, 1.5)
        beat("pipeline", "The pipeline starts from evidence. A topic is resolved to a Wikipedia "
                         "article and its Wikidata claims, and a model may only write facts from "
                         "those passages.", lambda: None, 2.0)
        beat("generate", "Here is a real run on octopus. The model writes candidates, six free "
                         "checks run first, and only survivors reach the judge, which has to quote "
                         "the span that supports the fact.", gen("octopus"), 4.0)
        beat("rejects", "Every rejection is here with its reason. A fact is kept only if all "
                        "seven checks pass.", lambda: page.mouse.wheel(0, 400), 3.0)
        beat("fetch", "Now the catalogue. A fetch returns the best facts for this reader, and "
                      "every response carries the tide header the brief asks for.",
             fetch("octopus", "reader-1"), 3.0)
        beat("norepeat", "Ask again as the same reader and the same facts are never served twice.",
             fetch("octopus", "reader-1"), 2.5)
        beat("otherreader", "A different reader gets them, because the history is per reader.",
             fetch("octopus", "reader-2"), 2.5)
        beat("typo", "Matching copes with how people actually type: a misspelling finds octopus, "
                     "a plural finds the singular, and an everyday name finds the article.",
             fetch("octopusses", "reader-3"), 2.5)
        beat("miss", "A topic with no facts answers immediately and queues generation. Nobody "
                     "waits for a model in the fetch path.", fetch("zyzzyx quux", "reader-4"), 2.5)
        beat("stats", "The catalogue counters: topics, aliases, live facts, retractions, readers "
                      "and the epoch that makes a takedown land everywhere.",
             lambda: page.wait_for_timeout(600), 2.5,
             pre=lambda: page.goto(args.url + "/api/stats"))
        beat("designnote", "The design note is three pages: the two diagrams, the checks, the "
                           "scale arithmetic, and a section called Ballast and Drift.",
             lambda: page.wait_for_timeout(600), 3.0,
             pre=lambda: page.goto(args.url + "/design-note"))
        beat("benchmark", "Four models on the same topics with the same judge. gpt-oss-20b is "
                          "the pick: nearly the best conversion at a fifth of the cost.",
             lambda: page.wait_for_timeout(600), 3.0,
             pre=lambda: page.goto(args.url + "/benchmark"))
        beat("end", "The repository, the measured evaluation, the benchmark and the three page "
                    "design note are all in the submission.",
             lambda: (page.goto(args.url), page.wait_for_timeout(600)), 2.0)

        rec.snap()
        browser.close()

    OUT.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"frames": rec.frames, "beats": beats}, indent=1))
    print(f"{len(rec.frames)} frames, {len(beats)} beats, {rec.frames[-1]['t']}s -> {args.out}")


if __name__ == "__main__":
    main()
