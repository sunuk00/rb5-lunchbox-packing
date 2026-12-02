"""ab-1: attempt-level analysis of evaluation sessions and of the training data, from the logs only (no judgments).

Evaluation (one or more NAME=SHEET[,SHEET...] arguments; trials with a run file):
- each close (gripper command below 0.5, as scripts/38) is labelled by the nearest layout target of
  configs/eval_layouts.yaml within 120 mm (C, O, R; "?" when none: the item was pushed away); it is a pick when it
  was lifted (scripts/38) and released over a container, else a miss
- first close: items picked at their first close ("placed correctly on the first grasp attempt")
- after a miss: the share of missed closes whose next close (labelled) is on the same item
- item recovery: items whose first close was a miss, and how many of them were picked later in the trial
- first target: the item of the first labelled close; whether it is the carrot, and when not, whether it is the
  item nearest to the robot base (smallest radius) of that layout
- idle: trials with a stretch over 30 s without a close or release in which the target moved below 20 mm/s
- retry step: the distance between consecutive closes labelled with the same item (small = the policy closes
  again at almost the same spot instead of correcting its aim)
- with --per: one line per trial with the close sequence (item + pick, - miss)
- offset from the grasp point: distance of each item's first close from that layout's grasp target (median per
  item); with two sessions, the second against the first by a permutation test of the medians (first closes of
  all items pooled; per item, one median per trial so that closes within a trial count once)
- with --dump-closes CSV: one row per labelled close of every session (policy = NAME, trial, layout, close index,
  item, offset dx / dy in mm from that layout's grasp target, picked 1/0), the input of
  paper/figures/make_fig_grasp_map.py (Fig. 5 of the 8-page paper)
Training data (--dataset, default data/lerobot/u4; episode groups of u4 from docs/experiments.md):
- closes that end over a container (placements) and closes that do not (missed or dropped, then grasped again),
  per group: u1 2N, u3 2R, u4n 3N, u4r 3R
- the kind of those closes, unplanned (2N + 3N) vs deliberate (2R + 3R): how high the closed gripper was lifted,
  the distance to the next close (where the item was grasped again) and the time closed; unplanned ones are
  lifted to carrying height and grasped again near the same spot (an item that slipped), deliberate ones beside
  the item, lifted 8-15 cm and grasped again directly above it (correcting the aim, docs/data_rules.md)
- the share of the recovery episodes (and of all frames) from each missed close to the next close
- successful grasps of the same item within 50 mm of each evaluation target, u4 vs the u4nr subset (u1 + u4n)
Labels are approximate (positions from the commanded target, items move after a miss); check single trials in
the video. Env lerobot (pandas reads the dataset). Run from the repository root:
    python scripts/41_attempt_analysis.py "all=data/eval/eval_sheet.csv" \
        "no_rec=data/eval_norec/eval_sheet.csv" [--per] [--dataset data/lerobot/u4] [--dump-closes CSV]
"""
import argparse
import csv
import glob
import importlib.util
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("eval_draft", ROOT / "scripts" / "38_eval_draft.py")
d38 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(d38)
LAYOUTS = yaml.safe_load(open(ROOT / "configs" / "eval_layouts.yaml"))["layouts"]
NEAR_MM = 120.0
DEMO_NEAR_MM = 50.0
IDLE_S, IDLE_SPEED = 30.0, 20.0
# u4 = u1 (2N) + 16 recovery (2R) + u4n (3N) + u4r (3R), in this episode order (docs/experiments.md)
U4_GROUPS = {"u1 normal 2N": range(0, 49), "u3 recovery 2R": range(49, 65),
             "u4n normal 3N": range(65, 116), "u4r recovery 3R": range(116, 140)}
U4NR = set(U4_GROUPS["u1 normal 2N"]) | set(U4_GROUPS["u4n normal 3N"])
NEAREST = {name: min(items, key=lambda k: np.hypot(*items[k])) for name, items in LAYOUTS.items()}


def label(layout, x, y):
    item, (tx, ty) = min(LAYOUTS[layout].items(), key=lambda kv: np.hypot(x - kv[1][0], y - kv[1][1]))
    return item if np.hypot(x - tx, y - ty) <= NEAR_MM else "?"


def attempts(stem, layout):
    """[{t, item, lifted, to}] per close while running, and the longest idle stretch (s, mean speed mm/s)."""
    c, _, _ = d38.load_run(stem)
    run = c["running"] == 1
    idx = np.flatnonzero(run)
    t = c["t_s"]
    t0, t_end = t[idx[0]], t[idx[-1]]
    opened = c["grip_action"] > 0.5
    out, cur, marks = [], None, [t0, t_end]
    for i in idx[1:]:
        if opened[i - 1] and not opened[i]:
            win = run & (t > t[i]) & (t < t[i] + d38.LIFT_WINDOW_S)
            lifted = bool(win.any() and np.nanmax(c["target_z"][win]) - c["target_z"][i] > d38.LIFT_MM)
            cur = {"t": t[i] - t0, "item": label(layout, c["target_x"][i], c["target_y"][i]), "lifted": lifted,
                   "to": None, "xy": (c["target_x"][i], c["target_y"][i])}
            out.append(cur)
            marks.append(t[i])
        elif not opened[i - 1] and opened[i] and cur is not None:
            cur["to"] = d38.container_of(c["target_x"][i], c["target_y"][i])
            cur = None
            marks.append(t[i])
    marks = np.sort(marks)
    k = int(np.argmax(np.diff(marks)))
    m = run & (t >= marks[k]) & (t <= marks[k + 1])
    p = np.c_[c["target_x"][m], c["target_y"][m], c["target_z"][m]]
    gap = marks[k + 1] - marks[k]
    path = float(np.nansum(np.linalg.norm(np.diff(p, axis=0), axis=1))) if len(p) > 1 else 0.0
    return out, (gap, path / max(gap, 1e-9))


def evaluation(name, sheets, per):
    rows = [r for s in sheets for r in csv.DictReader(open(s)) if r["run_file"]]
    missed = recovered = not_carrot = not_carrot_nearest = snack_nearest = snack_nearest_first = idle = 0
    first_items = first_ok = after_miss = after_miss_same = 0
    lines, steps = [], []
    first_d, trial_d = [], {}                  # first-close offsets [(item, mm)], {(trial, item): [mm]}
    for r in rows:
        att, (gap, speed) = attempts(r["run_file"], r["layout"])
        steps += [float(np.hypot(b["xy"][0] - a["xy"][0], b["xy"][1] - a["xy"][1]))
                  for a, b in zip(att, att[1:]) if a["item"] == b["item"] != "?"]
        seen = {}
        for a in att:
            if a["item"] == "?":
                continue
            ok = a["lifted"] and a["to"] is not None
            tx, ty = LAYOUTS[r["layout"]][a["item"]]
            dist = float(np.hypot(a["xy"][0] - tx, a["xy"][1] - ty))
            if a["item"] not in seen:
                first_d.append((a["item"], dist))
            trial_d.setdefault((r["trial"], a["item"]), []).append(dist)
            s = seen.setdefault(a["item"], {"first_ok": ok, "picked": False})
            s["picked"] |= ok
        lab = [a for a in att if a["item"] != "?"]
        for a, b in zip(lab, lab[1:]):
            if not (a["lifted"] and a["to"]):
                after_miss += 1
                after_miss_same += b["item"] == a["item"]
        first_items += len(seen)
        first_ok += sum(s["first_ok"] for s in seen.values())
        for s in seen.values():
            if not s["first_ok"]:
                missed += 1
                recovered += s["picked"]
        first = next((a["item"] for a in att if a["item"] != "?"), None)
        if first and first != "C":
            not_carrot += 1
            not_carrot_nearest += first == NEAREST[r["layout"]]
        if NEAREST[r["layout"]] != "C":
            snack_nearest += 1
            snack_nearest_first += first == NEAREST[r["layout"]]
        idle += gap > IDLE_S and speed < IDLE_SPEED
        seq = "".join(a["item"] + ("+" if a["lifted"] and a["to"] else "-") for a in att)
        lines.append(f"  {r['trial']:>2} {r['layout']}  first {first or '-'}  {seq[:66]}  "
                     f"longest idle {gap:.0f} s ({speed:.0f} mm/s)")
    print(f"== {name} ({len(rows)} trials)")
    print(f"  items picked (lifted and released over a container) at their first close: {first_ok} of "
          f"{first_items} ({first_ok / max(first_items, 1):.0%})")
    print(f"  after a missed close, the next close on the same item: {after_miss_same} of {after_miss} "
          f"({after_miss_same / max(after_miss, 1):.0%})")
    print(f"  items whose first close missed: {missed}, picked later: {recovered} "
          f"({recovered / max(missed, 1):.0%})")
    print(f"  first target not the carrot: {not_carrot} (the layout's nearest item: {not_carrot_nearest}); "
          f"layouts with a snack nearest: that snack first in {snack_nearest_first} of {snack_nearest}")
    print(f"  idle over {IDLE_S:.0f} s below {IDLE_SPEED:.0f} mm/s: {idle} trials")
    if steps:
        s = np.array(steps)
        print(f"  consecutive closes on the same item: {len(s)}, step between them p50 {np.median(s):.0f} mm, "
              f"under 20 mm {np.mean(s < 20):.0%}")
    print("  first close from the grasp point (mm, p50): all items "
          f"{np.median([d for _, d in first_d]):.0f}; "
          + ", ".join(f"{k} {np.median([d for i, d in first_d if i == k]):.0f}" for k in "COR"))
    if per:
        print("\n".join(lines))
    return {"first": [d for _, d in first_d],
            "trial": {k: [float(np.median(v)) for (_, i), v in trial_d.items() if i == k] for k in "COR"}}


def perm_median(a, b, n=20000, seed=0):
    """Two-sided permutation test of the difference of medians (b - a)."""
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a), np.asarray(b)
    obs = np.median(b) - np.median(a)
    pool = np.r_[a, b]
    hits = 0
    for _ in range(n):
        rng.shuffle(pool)
        hits += abs(np.median(pool[len(a):]) - np.median(pool[:len(a)])) >= abs(obs) - 1e-9
    return obs, hits / n


def compare_offsets(names, res):
    a, b = res
    d, p = perm_median(a["first"], b["first"])
    print(f"== first-close offset, {names[1]} vs {names[0]}: first closes of all items {np.median(b['first']):.0f} "
          f"vs {np.median(a['first']):.0f} mm (permutation p = {p:.3f})")
    for k in "COR":
        d, p = perm_median(a["trial"][k], b["trial"][k])
        print(f"  {k}: per-trial medians {np.median(b['trial'][k]):.0f} vs {np.median(a['trial'][k]):.0f} mm "
              f"(p = {p:.3f})")


def dataset(root):
    import pandas as pd
    d = pd.concat([pd.read_parquet(f) for f in sorted(glob.glob(str(Path(root) / "data" / "*" / "*.parquet")))])
    picks, extra, kinds = [], {}, []
    frames = {}                                         # episode: (all frames, miss-to-next-close frames)
    for ep, g in d.groupby("episode_index"):
        a = np.stack(g["action"].values)
        closed = a[:, 3] < 0.5
        starts = np.flatnonzero(~closed[:-1] & closed[1:]) + 1
        ends = np.flatnonzero(closed[:-1] & ~closed[1:]) + 1
        segs = [(s, ends[ends > s][0]) for s in starts if (ends > s).any()]
        n_extra = n_miss_frames = 0
        for k, (s, e) in enumerate(segs):
            item = d38.container_of(a[e, 0], a[e, 1])
            if item:
                picks.append((ep, item, a[s, 0], a[s, 1]))
                continue
            n_extra += 1
            nxt = segs[k + 1][0] if k + 1 < len(segs) else None
            n_miss_frames += (nxt if nxt is not None else e) - s
            kinds.append((ep in U4NR, a[s:e + 1, 2].max() - a[s, 2],
                          np.hypot(a[nxt, 0] - a[s, 0], a[nxt, 1] - a[s, 1]) if nxt is not None else np.nan,
                          (e - s) / 30.0))
        extra[ep] = n_extra
        frames[ep] = (len(a), n_miss_frames)
    print(f"== training data {root}")
    for name, eps in U4_GROUPS.items():
        eps = [e for e in eps if e in extra]
        n_pick = sum(1 for p in picks if p[0] in eps)
        print(f"  {name:16s} episodes {len(eps):3d}  placements {n_pick:4d}  closes not over a container "
              f"{sum(extra[e] for e in eps):3d} (in {sum(extra[e] > 0 for e in eps)} episodes)")
    for normal, name in ((True, "unplanned (2N + 3N)"), (False, "deliberate (2R + 3R)")):
        k = np.array([x[1:] for x in kinds if x[0] == normal], dtype=float)
        if len(k):
            print(f"  {name:20s} {len(k):2d}: lifted p50 {np.nanmedian(k[:, 0]):.0f} mm, next close p50 "
                  f"{np.nanmedian(k[:, 1]):.0f} mm away ({np.nanmin(k[:, 1]):.0f}-{np.nanmax(k[:, 1]):.0f}), "
                  f"closed p50 {np.nanmedian(k[:, 2]):.1f} s")
    rec = [e for e in frames if e not in U4NR]
    f_rec, f_miss, f_all = (sum(frames[e][0] for e in rec), sum(frames[e][1] for e in rec),
                            sum(v[0] for v in frames.values()))
    print(f"  recovery episodes {f_rec} frames ({f_rec / f_all:.0%} of all); from each missed close to the next close "
          f"{f_miss} frames = {f_miss / f_rec:.0%} of the recovery episodes, {f_miss / f_all:.1%} of all")
    print(f"  grasps of the same item within {DEMO_NEAR_MM:.0f} mm of each target, u4 / u4nr subset:")
    for lay, items in LAYOUTS.items():
        cells = []
        for item, (tx, ty) in items.items():
            near = [p for p in picks if p[1] == item and np.hypot(p[2] - tx, p[3] - ty) <= DEMO_NEAR_MM]
            cells.append(f"{item} {len(near):2d} / {sum(p[0] in U4NR for p in near):2d}")
        print(f"    {lay}  " + "   ".join(cells) + f"   (nearest to the base: {NEAREST[lay]})")


def dump_closes(path, sessions):
    """One row per close labelled with an item: its offset from the layout's grasp target and whether it picked."""
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["policy", "trial", "layout", "k", "item", "dx", "dy", "picked"])
        for s in sessions:
            name, sheets = s.split("=", 1)
            rows = [r for sh in sheets.split(",") for r in csv.DictReader(open(sh)) if r["run_file"]]
            for r in rows:
                att, _ = attempts(r["run_file"], r["layout"])
                for k, a in enumerate(att):
                    if a["item"] == "?":
                        continue
                    tx, ty = LAYOUTS[r["layout"]][a["item"]]
                    w.writerow([name, r["trial"], r["layout"], k, a["item"], round(a["xy"][0] - tx, 1),
                                round(a["xy"][1] - ty, 1), int(a["lifted"] and a["to"] is not None)])
    print(f"closes written to {path}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sessions", nargs="*", help="NAME=SHEET[,SHEET...]")
    ap.add_argument("--per", action="store_true", help="one line per trial")
    ap.add_argument("--dataset", default=str(ROOT / "data" / "lerobot" / "u4"), help="'' to skip")
    ap.add_argument("--dump-closes", metavar="CSV", help="write every labelled close of the sessions to CSV")
    args = ap.parse_args()
    if args.dump_closes:
        dump_closes(args.dump_closes, args.sessions)
    names, res = [], []
    for s in args.sessions:
        name, sheets = s.split("=", 1)
        names.append(name)
        res.append(evaluation(name, sheets.split(","), args.per))
    if len(res) == 2:
        compare_offsets(names, res)
    if args.dataset:
        dataset(args.dataset)


if __name__ == "__main__":
    main()
