#!/usr/bin/env python3
"""Narrate and assemble the demo video from the recorded frames.

Each beat gets its narration synthesised, the frame timeline is stretched where the narration
needs longer than the recording, and the audio is laid down against the same timeline.
"""
import argparse
import asyncio
import json
import subprocess
from pathlib import Path

DEMO = Path("/workspace/factmill/demo")
VOICE = "en-US-AndrewNeural"


def dur(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout
    return float(out.strip() or 0)


async def tts(text, path):
    import edge_tts
    await edge_tts.Communicate(text, VOICE, rate="+4%").save(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--recording", default=str(DEMO / "recording.json"))
    ap.add_argument("--out", default=str(DEMO / "factmill-demo.mp4"))
    ap.add_argument("--silent", action="store_true",
                    help="no narration: build the clean screencast the applicant speaks over")
    ap.add_argument("--beat-stretch", type=float, default=1.0)
    ap.add_argument("--beat-stretch-map", default="",
                    help="per beat overrides, e.g. generate:1.6,rejects:5")
    args = ap.parse_args()
    rec = json.loads(Path(args.recording).read_text())
    frames, beats = rec["frames"], rec["beats"]
    audio_dir = DEMO / "audio"
    audio_dir.mkdir(exist_ok=True)

    if args.silent:
        # Clean screencast: frames exactly as recorded, no audio track.
        # Each beat is stretched by holding its last frame, so the applicant has room to talk
        # over a still while the next action is not happening yet.
        beats = rec["beats"]
        stretch = args.beat_stretch
        overrides = {}
        for part in args.beat_stretch_map.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                overrides[k.strip()] = float(v)
        lst = DEMO / "frames.txt"
        with lst.open("w") as fh:
            for j, f in enumerate(frames):
                nxt = frames[j + 1]["t"] if j + 1 < len(frames) else f["t"] + 1.0
                d = max(0.08, nxt - f["t"])
                last_of_beat = next((b for b in beats if abs(f["t"] - b["end"]) < 0.6), None)
                if last_of_beat:
                    d *= overrides.get(last_of_beat["name"], stretch)
                fh.write(f"file '{(DEMO / 'frames' / f['file']).as_posix()}'\n"
                         f"duration {d:.3f}\n")
            fh.write(f"file '{(DEMO / 'frames' / frames[-1]['file']).as_posix()}'\n")
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-pix_fmt", "yuv420p", "-r", "25", str(args.out)],
                       check=True, capture_output=True)
        print("video:", args.out, f"{dur(args.out):.1f}s (silent)")
        return

    # 1. narration per beat
    for i, b in enumerate(beats):
        b["audio"] = str(audio_dir / f"beat{i:02d}.mp3")
        if not Path(b["audio"]).exists():
            asyncio.run(tts(b["narration"], b["audio"]))
        b["audio_dur"] = dur(b["audio"])

    # 2. timeline: stretch each beat so its narration fits, keeping frames in order
    timeline = []   # (frame file, duration seconds)
    audio_parts = []  # (narration file, silence after)
    for i, b in enumerate(beats):
        b_frames = [f for f in frames if b["start"] <= f["t"] <= max(b["end"], b["start"] + 0.01)]
        if not b_frames:
            b_frames = [f for f in frames if f["t"] <= b["end"]][-1:]
        span = max(b["end"] - b["start"], 0.4)
        need = b["audio_dur"] + 0.35
        stretch = max(1.0, need / span)
        for j, f in enumerate(b_frames):
            nxt = b_frames[j + 1]["t"] if j + 1 < len(b_frames) else b["end"]
            d = max(0.08, (nxt - f["t"]) * stretch)
            timeline.append((f["file"], d))
        gap = need - sum(d for _, d in timeline[-len(b_frames):])
        if gap > 0:
            timeline.append((b_frames[-1]["file"], gap))
        audio_parts.append((b["audio"], max(0.0, sum(d for _, d in timeline[-len(b_frames):])
                                            - b["audio_dur"])))

    # 3. video from frames
    lst = DEMO / "frames.txt"
    with lst.open("w") as fh:
        for name, d in timeline:
            fh.write(f"file '{(DEMO / 'frames' / name).as_posix()}'\nduration {d:.3f}\n")
        fh.write(f"file '{(DEMO / 'frames' / timeline[-1][0]).as_posix()}'\n")
    silent = DEMO / "silent.mp4"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-pix_fmt", "yuv420p", "-r", "25", str(silent)],
                   check=True, capture_output=True)

    # 4. audio track: narration then silence, per beat
    parts = []
    for i, (mp3, silence) in enumerate(audio_parts):
        wav = audio_dir / f"part{i:02d}.wav"
        total = dur(mp3) + silence
        subprocess.run(["ffmpeg", "-y", "-i", mp3, "-af",
                        f"apad=whole_dur={total:.3f},atrim=0:{total:.3f}", "-ar", "44100",
                        "-ac", "2", str(wav)], check=True, capture_output=True)
        parts.append(wav)
    concat = DEMO / "audio.txt"
    concat.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    track = DEMO / "narration.wav"
    subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
                    "-c", "copy", str(track)], check=True, capture_output=True)

    subprocess.run(["ffmpeg", "-y", "-i", str(silent), "-i", str(track), "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", str(args.out)],
                   check=True, capture_output=True)
    print("video:", args.out, f"{dur(args.out):.1f}s")


if __name__ == "__main__":
    main()
