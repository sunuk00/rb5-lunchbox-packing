"""ab-1: one video of all evaluation trials of a trial sheet, at 2x speed (the format of the t3-h YouTube video).

For every trial of the sheet (in sheet order; every trial needs a run file), the run video data/policy/<run>.mp4
(front, top, grip at 320x240 each) from the start key (first row with running = 1 in <run>.csv) to the end of the
run + 2 s, with a 40 px bar on top: "Trial N  (layout)" on the left and "from start  h:mm:ss.fff" (time from the
start key) on the right. The clips are joined, played at 2x and marked "x2" in the middle of the bar.
Same three ffmpeg steps (and settings) as data/eval/all_trials_from_start_2x.mp4 (2026-11-03).

    python scripts/40_eval_video.py --sheet data/eval_norec/eval_sheet.csv  # -> data/eval_norec/all_trials_from_start_2x.mp4
    python scripts/40_eval_video.py --sheet data/eval/eval_sheet.csv --out /tmp/check.mp4   # rebuild the t3-h video

Needs ffmpeg with drawtext and the DejaVu Sans Bold font. Works in env rb5 or lerobot (numpy only).
"""
import argparse
import csv
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "data" / "policy"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FPS = 30.0
TAIL_S = 2.0
ENCODE = ["-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p"]


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def window(stem):
    """(start, end) in seconds of the run video: the frames nearest the first and last running rows of the run
    csv, the end + TAIL_S (at most the video length)."""
    with open(POLICY / f"{stem}.csv", newline="") as f:
        t = [float(r["t_s"]) for r in csv.DictReader(f) if r["running"] == "1"]
    with open(POLICY / f"{stem}_video.csv", newline="") as f:
        vt = np.array([float(r["t_s"]) for r in csv.DictReader(f)])
    a, b = int(np.argmin(abs(vt - t[0]))), int(np.argmin(abs(vt - t[-1])))
    return a / FPS, min(b / FPS + TAIL_S, len(vt) / FPS)


def clip(row, tmp):
    """Trial clip at 1x with the bar; returns its length in seconds."""
    n, stem = int(row["trial"]), row["run_file"]
    a, b = window(stem)
    script = tmp / f"t{n:02d}.txt"
    script.write_text(
        "pad=960:280:0:40:black,"
        f"drawtext=fontfile={FONT}:text='Trial {n}  ({row['layout']})':fontcolor=white:fontsize=26:x=12:y=7,"
        f"drawtext=fontfile={FONT}:text='from start  %{{pts\\:hms}}':fontcolor=white:fontsize=20:x=w-tw-12:y=10")
    ffmpeg("-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", POLICY / f"{stem}.mp4", "-filter_script:v", script,
           *ENCODE, "-r", "30", tmp / f"t{n:02d}.mp4")
    return b - a


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet", required=True, help="trial sheet, e.g. data/eval_norec/eval_sheet.csv")
    ap.add_argument("--out", help="output video (default all_trials_from_start_2x.mp4 next to the sheet)")
    args = ap.parse_args()
    sheet = Path(args.sheet)
    out = Path(args.out) if args.out else sheet.parent / "all_trials_from_start_2x.mp4"
    with open(sheet, newline="") as f:
        rows = list(csv.DictReader(f))
    missing = [r["trial"] for r in rows if not r["run_file"]]
    if missing:
        raise SystemExit(f"NOT MAKING THE VIDEO - trials without a run file in {sheet}: {', '.join(missing)}")
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        with ThreadPoolExecutor(8) as ex:
            lengths = list(ex.map(lambda r: clip(r, tmp), rows))
        print(f"{len(rows)} clips, {sum(lengths) / 60:.1f} min at 1x")
        (tmp / "list.txt").write_text("".join(f"file '{tmp}/t{int(r['trial']):02d}.mp4'\n" for r in rows))
        ffmpeg("-f", "concat", "-safe", "0", "-i", tmp / "list.txt", "-c", "copy", tmp / "joined.mp4")
        ffmpeg("-i", tmp / "joined.mp4", "-vf", "setpts=0.5*PTS", "-r", "30", *ENCODE, tmp / "fast.mp4")
        (tmp / "x2.txt").write_text(
            f"drawtext=fontfile={FONT}:text='x2':fontcolor=yellow:fontsize=26:x=(w-tw)/2:y=7")
        ffmpeg("-i", tmp / "fast.mp4", "-filter_script:v", tmp / "x2.txt", *ENCODE, out)
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                         capture_output=True, text=True, check=True).stdout.strip()
    print(f"saved {out} ({float(dur) / 60:.1f} min)")


if __name__ == "__main__":
    main()
