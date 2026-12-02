"""ab-1: camera position check against the training demonstrations, before each policy run.

A camera that moves between runs (the grip camera turning on its mount, the top camera tilting) is not seen by the
start brightness check. This check compares one image per camera,
taken at the ready pose with the gripper open, with a reference image from the training dataset u4
(assets/camera_refs/, 320 x 240 RGB, the size the policy sees):
- front, top (fixed cameras): a static landmark (front: the dark mark at the top left of the table; top: the
  right table edge with its bracket) is found by template matching; its shift in pixels is compared with a limit.
  Items and the arm are not used (they move between episodes).
- grip (on the gripper): the dark finger area (gray < 60) overlaps the reference's (IoU). The fingers move with
  the gripper opening, so the check needs the gripper open (fraction >= GRIP_OPEN_MIN).
Limits from the recordings: the training episodes themselves differ by up to about 6 px (top) / IoU 0.76 (grip);
shifted views measured 18-21 px (top) and IoU 0.35 (grip).
Only numpy, OpenCV and PIL: works in env rb5 and lerobot.
"""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
REF_DIR = ROOT / "assets" / "camera_refs"
SIZE = (320, 240)
# (x0, y0, x1, y1) in the 320 x 240 reference
LANDMARKS = {"front": ("top-left table mark", (0, 25, 50, 50)),
             "top": ("right table edge", (275, 60, 320, 230))}
MAX_SHIFT_PX = {"front": 4, "top": 10}
MIN_MATCH = 0.5          # template match score below this: landmark not found
GRIP_DARK = 60
GRIP_MIN_IOU = 0.7
GRIP_OPEN_MIN = 0.9


def _small(img):
    from rb5_lerobot.data_format import resize_image
    return resize_image(np.asarray(img, dtype=np.uint8), *SIZE)


def _gray(img):
    import cv2
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)


def load_refs(ref_dir=REF_DIR):
    """{camera: 240 x 320 x 3 RGB} for the reference images that exist."""
    return {p.stem: np.asarray(Image.open(p).convert("RGB")) for p in sorted(Path(ref_dir).glob("*.png"))}


def landmark_shift(img, ref, box):
    """(dx, dy, score): where the reference's box is found in img (both 320 x 240 RGB)."""
    import cv2
    x0, y0, x1, y1 = box
    r = cv2.matchTemplate(_gray(img), _gray(ref)[y0:y1, x0:x1], cv2.TM_CCOEFF_NORMED)
    _, score, _, loc = cv2.minMaxLoc(r)
    return int(loc[0] - x0), int(loc[1] - y0), float(score)


def finger_iou(img, ref):
    a, b = _gray(img) < GRIP_DARK, _gray(ref) < GRIP_DARK
    union = (a | b).sum()
    return float((a & b).sum() / union) if union else 0.0


def check(images, refs=None, grip_open=None):
    """images {camera: HxWx3 uint8 RGB}; grip_open: gripper fraction (1 = open) or None (unknown).
    Returns (info {camera: {...}}, problems [text]). Cameras without a reference are skipped."""
    refs = load_refs() if refs is None else refs
    info, problems = {}, []
    for name, img in images.items():
        if name not in refs:
            continue
        small, ref = _small(img), refs[name]
        if name in LANDMARKS:
            label, box = LANDMARKS[name]
            dx, dy, score = landmark_shift(small, ref, box)
            info[name] = {"landmark": label, "dx_px": dx, "dy_px": dy, "match": round(score, 2),
                          "max_shift_px": MAX_SHIFT_PX[name]}
            if score < MIN_MATCH:
                problems.append(f"{name}: {label} not found (match {score:.2f} < {MIN_MATCH}): camera moved or view blocked")
            elif max(abs(dx), abs(dy)) > MAX_SHIFT_PX[name]:
                problems.append(f"{name}: {label} shifted dx {dx:+d}, dy {dy:+d} px (320 x 240; limit {MAX_SHIFT_PX[name]}) "
                                "from the training images: camera moved?")
        elif name == "grip":
            if grip_open is not None and grip_open < GRIP_OPEN_MIN:
                info[name] = {"skipped": f"gripper not open ({grip_open:.2f} < {GRIP_OPEN_MIN})"}
                problems.append(f"grip: not checked, the gripper is not open ({grip_open:.2f}); open it and start again")
                continue
            iou = finger_iou(small, ref)
            info[name] = {"finger_iou": round(iou, 2), "min_iou": GRIP_MIN_IOU}
            if iou < GRIP_MIN_IOU:
                problems.append(f"grip: finger area overlaps the training image by IoU {iou:.2f} (limit {GRIP_MIN_IOU}): "
                                "grip camera moved on its mount?")
    return info, problems


def lines(info):
    """One printable line per camera."""
    out = []
    for name, c in info.items():
        if "skipped" in c:
            out.append(f"  {name}: {c['skipped']}")
        elif "finger_iou" in c:
            out.append(f"  {name}: finger IoU {c['finger_iou']:.2f} with the training image (>= {c['min_iou']})")
        else:
            out.append(f"  {name}: {c['landmark']} dx {c['dx_px']:+d}, dy {c['dy_px']:+d} px (<= {c['max_shift_px']}), "
                       f"match {c['match']:.2f}")
    return out
