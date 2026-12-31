#!/usr/bin/env python3
"""Lay the applicant's own voice recording over the silent demo video.

The recording is not the thirteen-line narration script word for word: he reads the longer
phone script, so his lines are three to four times longer than the recorded beats. Placing the
audio at the beats' original offsets would drift within seconds. Instead each beat's frames are
stretched to the length of the line he actually spoke for that beat, so the page he is talking
about is on screen for exactly as long as he talks about it.

The cut points come from demo/voice-cuts.json, worked out by transcribing the recording with
word timestamps and cutting at the silences around each line. A retake inside a line is a second
audio range for the same beat, joined with a short silence.

Usage:
  python scripts/merge_voice.py --audio recording.m4a --cuts demo/voice-cuts.json \
      --out demo/factmill-demo.mp4
"""
import argparse
import json
import subprocess
from pathlib import Path

DEMO = Path("/workspace/factmill/demo")


def dur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg failed:\n{r.stderr[-2000:]}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--cuts", default=str(DEMO / "voice-cuts.json"))
    ap.add_argument("--recording", default=str(DEMO / "recording.json"))
    ap.add_argument("--out", default=str(DEMO / "factmill-demo.mp4"))
    ap.add_argument("--stretch-cap", type=float, default=2.2,
                    help="hold the beat's last frame instead of stretching motion past this")
    args = ap.parse_args()

    cuts = json.loads(Path(args.cuts).read_text())["beats"]
    rec = json.loads(Path(args.recording).read_text())
    beats, frames = rec["beats"], rec["frames"]
    if len(cuts) != len(beats):
        raise SystemExit(f"{len(cuts)} cut groups for {len(beats)} beats")

    # 1. each beat's screen time is what he actually said for it
    plan, audio_len = [], 0.0
    for cut, beat in zip(cuts, beats):
        if cut["name"] != beat["name"]:
            raise SystemExit(f"cut order mismatch: {cut['name']} vs {beat['name']}")
        spoken = sum(b - a for a, b in cut["ranges"]) + cut.get("join", 0.0) * (len(cut["ranges"]) - 1)
        lo, hi = cut.get("frames", [beat["start"], beat["end"]])
        b_frames = [f for f in frames if lo <= f["t"] <= hi]
        if not b_frames:
            raise SystemExit(f"no frames for beat {beat['name']}")
        plan.append({"name": beat["name"], "spoken": spoken, "frames": b_frames,
                     "span": b_frames[-1]["t"] - b_frames[0]["t"] or 1.0, "start": audio_len})
        audio_len += spoken

    # 2. frame timeline, stretched per beat with a cap, last frame holding the remainder
    lst = DEMO / "frames-voice.txt"
    with lst.open("w") as fh:
        for p in plan:
            stretch = min(p["spoken"] / p["span"], args.stretch_cap)
            used = 0.0
            for j, f in enumerate(p["frames"]):
                nxt = p["frames"][j + 1]["t"] if j + 1 < len(p["frames"]) else None
                d = (nxt - f["t"]) * stretch if nxt is not None else 0.0
                if j == len(p["frames"]) - 1:
                    d = max(0.08, p["spoken"] - used)
                fh.write(f"file '{(DEMO / 'frames' / f['file']).as_posix()}'\nduration {d:.3f}\n")
                used += d
        fh.write(f"file '{(DEMO / 'frames' / plan[-1]['frames'][-1]['file']).as_posix()}'\n")
    silent = DEMO / "silent-voice.mp4"
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
         "-pix_fmt", "yuv420p", "-r", "25", str(silent)])

    # 3. his voice, cut at the line boundaries, joined and padded to the video length
    parts, filters, n = [], [], 0
    for i, cut in enumerate(cuts):
        for k, (a, b) in enumerate(cut["ranges"]):
            if k and cut.get("join"):
                filters.append(f"aevalsrc=0:d={cut['join']}:s=44100[s{i}_{k}]")
                parts.append(f"[s{i}_{k}]")
            filters.append(f"[0:a]atrim={a}:{b},asetpts=N/SR/TB,aresample=44100,"
                           f"aformat=sample_fmts=fltp:channel_layouts=mono[p{i}_{k}]")
            parts.append(f"[p{i}_{k}]")
            n += 1
    total = dur(silent)
    n = len(parts)  # every label, silence joins included
    fc = ";".join(filters) + ";" + "".join(parts) + \
        f"concat=n={n}:v=0:a=1,loudnorm=I=-16:TP=-1.5:LRA=11," \
        f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}[aout]"
    track = DEMO / "voice-track.m4a"
    run(["ffmpeg", "-y", "-i", args.audio, "-filter_complex", fc, "-map", "[aout]",
         "-c:a", "aac", "-b:a", "128k", str(track)])

    # 4. mux
    run(["ffmpeg", "-y", "-i", str(silent), "-i", str(track), "-map", "0:v", "-map", "1:a",
         "-c:v", "copy", "-c:a", "copy", "-shortest", str(args.out)])

    print(f"wrote {args.out}  {dur(args.out):.1f}s  ({dur(args.out)/60:.2f} min)")
    print(f"{'beat':12s} {'video starts':>12s} {'line length':>12s} {'stretch':>8s}")
    for p in plan:
        print(f"{p['name']:12s} {p['start']:12.2f} {p['spoken']:12.2f} "
              f"{min(p['spoken']/p['span'], args.stretch_cap):8.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
