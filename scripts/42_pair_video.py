"""ab-1e: side-by-side video of the two evaluated policies on the same layout (README), at 2x speed.

Each segment stacks the same trial number of two trial sheets (same layout in both sessions): the policy trained on
all demonstrations above, the one without the recovery demonstrations below. Each panel shows the front and top
views of the run video data/policy/<run>.mp4 (the first 640 px of the 960x240 frame) from the start key, with a bar
naming the policy and the time from the start key. Both panels are cut to the segment length (a panel that ends
earlier holds its last frame); a note can be drawn over the lower panel near the end of a segment. The segments are
joined and played at 2x.

    python scripts/42_pair_video.py --sheet-norec data/eval_norec/eval_sheet.csv --out data/eval_pairs_2x.mp4

Needs ffmpeg with drawtext and the DejaVu Sans fonts. Uses window() of scripts/40_eval_video.py.
"""
import argparse
import csv
import importlib.util
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "data" / "policy"
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SHEETS = {"all": ROOT / "data/eval/eval_sheet.csv", "no rec.": None}   # trial sheets; no rec. from --sheet-norec
LABELS = {"all": "all  (140 demonstrations)", "no rec.": "no rec.  (100, without recovery demonstrations)"}
# (trial, segment length in s at 1x, title, note over the lower panel near the end or None); no colons in
# the texts (drawtext option separator)
SEGMENTS = [
    (21, 82.0, "Layout L6 (trial 21), the RITZ lies nearest",
     "RITZ taken first and placed in the large hole"),
    (29, 70.0, "Layout L3 (trial 29)", "keeps closing beside the Oreo until the 180-s limit"),
]
ENCODE = ["-c:v", "libx264", "-preset", "slow", "-crf", "26", "-pix_fmt", "yuv420p"]

spec = importlib.util.spec_from_file_location("v40", ROOT / "scripts/40_eval_video.py")
v40 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v40)


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def run_file(policy, trial):
    with open(SHEETS[policy], newline="") as f:
        row = next(r for r in csv.DictReader(f) if int(r["trial"]) == trial)
    return row["run_file"], row["layout"]


def segment(trial, length, title, note, out):
    inputs, layouts = [], set()
    for policy in SHEETS:
        stem, layout = run_file(policy, trial)
        layouts.add(layout)
        a, b = v40.window(stem)
        inputs += ["-ss", f"{a:.3f}", "-t", f"{min(b - a, length):.3f}", "-i", POLICY / f"{stem}.mp4"]
    assert len(layouts) == 1, layouts
    panels = []
    for i, policy in enumerate(SHEETS):
        panels.append(
            f"[{i}:v]crop=640:240:0:0,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={length},"
            f"trim=duration={length},pad=640:270:0:30:0x202020,"
            f"drawtext=fontfile={BOLD}:text='{LABELS[policy]}':fontcolor=white:fontsize=17:x=10:y=6,"
            f"drawtext=fontfile={REG}:text='%{{pts\\:hms}}':fontcolor=white:fontsize=15:x=w-tw-10:y=8[p{i}]")
    note_f = ""
    if note:
        note_f = (f",drawtext=fontfile={BOLD}:text='{note}':fontcolor=yellow:fontsize=17:box=1:boxcolor=black@0.6:"
                  f"boxborderw=6:x=(w-tw)/2:y=h-50:enable='gte(t,{length - 14})'")
    graph = ";".join(panels) + (
        f";[p0][p1]vstack,pad=640:576:0:36:black,"
        f"drawtext=fontfile={BOLD}:text='{title}':fontcolor=white:fontsize=18:x=10:y=9{note_f}[v]")
    ffmpeg(*inputs, "-filter_complex", graph, "-map", "[v]", "-r", "30", *ENCODE, out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--sheet-all", default=str(SHEETS["all"]), help="trial sheet of the policy trained on all demos")
    ap.add_argument("--sheet-norec", required=True, help="trial sheet of the policy without recovery demos")
    ap.add_argument("--out", default=str(ROOT / "data/eval_pairs_2x.mp4"))
    ap.add_argument("--scale", type=float, default=2.0,
                    help="upscale factor of the final video (GitHub shows a video at most at its own width; 2 -> 1280 px)")
    args = ap.parse_args()
    SHEETS["all"], SHEETS["no rec."] = Path(args.sheet_all), Path(args.sheet_norec)
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        for k, seg in enumerate(SEGMENTS):
            segment(*seg, tmp / f"s{k}.mp4")
        (tmp / "list.txt").write_text("".join(f"file '{tmp}/s{k}.mp4'\n" for k in range(len(SEGMENTS))))
        ffmpeg("-f", "concat", "-safe", "0", "-i", tmp / "list.txt", "-c", "copy", tmp / "joined.mp4")
        ffmpeg("-i", tmp / "joined.mp4", "-vf",
               f"setpts=0.5*PTS,drawtext=fontfile={BOLD}:text='x2':fontcolor=yellow:fontsize=18:x=w-tw-10:y=9,"
               f"scale=iw*{args.scale}:ih*{args.scale}:flags=lanczos",
               "-r", "30", *ENCODE, "-movflags", "+faststart", args.out)
    out = Path(args.out)
    dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                         capture_output=True, text=True, check=True).stdout.strip()
    print(f"saved {out} ({float(dur):.1f} s, {out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
