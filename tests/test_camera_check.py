"""Tests for rb5_lerobot.camera_check (ab-1): the camera position check against the training images, and the
policy process's snapshot. Run: python -m unittest discover tests"""
import sys
import time
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from rb5_lerobot import camera_check as cc  # noqa: E402
from rb5_lerobot.policy import PolicyClient  # noqa: E402


def big(img):
    """The 320 x 240 reference at the camera size 640 x 480 (the check shrinks it back)."""
    return np.repeat(np.repeat(img, 2, axis=0), 2, axis=1)


def shifted(img, dx, dy):
    return np.roll(np.roll(img, dy, axis=0), dx, axis=1)


class TestCameraCheck(unittest.TestCase):
    def setUp(self):
        self.refs = cc.load_refs()

    def test_references_exist(self):
        self.assertEqual(sorted(self.refs), ["front", "grip", "top"])
        for img in self.refs.values():
            self.assertEqual(img.shape, (240, 320, 3))

    def test_training_images_pass(self):
        info, problems = cc.check({n: big(img) for n, img in self.refs.items()}, self.refs, grip_open=1.0)
        self.assertEqual(problems, [])
        self.assertEqual((info["top"]["dx_px"], info["top"]["dy_px"]), (0, 0))
        self.assertEqual((info["front"]["dx_px"], info["front"]["dy_px"]), (0, 0))
        self.assertGreater(info["grip"]["finger_iou"], 0.95)
        self.assertEqual(len(cc.lines(info)), 3)

    def test_moved_cameras_are_reported(self):
        images = {"front": shifted(self.refs["front"], 8, 0), "top": shifted(self.refs["top"], 0, -18),
                  "grip": shifted(self.refs["grip"], 0, -60)}
        info, problems = cc.check(images, self.refs, grip_open=1.0)
        self.assertEqual(info["top"]["dy_px"], -18)
        self.assertEqual(info["front"]["dx_px"], 8)
        self.assertLess(info["grip"]["finger_iou"], cc.GRIP_MIN_IOU)
        self.assertEqual([p.split(":")[0] for p in problems], ["front", "top", "grip"])

    def test_small_shift_passes(self):
        info, problems = cc.check({"top": shifted(self.refs["top"], 0, -5)}, self.refs)
        self.assertEqual(problems, [])
        self.assertEqual(info["top"]["dy_px"], -5)

    def test_grip_needs_an_open_gripper(self):
        info, problems = cc.check({"grip": self.refs["grip"]}, self.refs, grip_open=0.5)
        self.assertIn("skipped", info["grip"])
        self.assertEqual(len(problems), 1)
        self.assertIn("not open", problems[0])

    def test_camera_without_reference_is_skipped(self):
        info, problems = cc.check({"wrist": self.refs["grip"]}, self.refs)
        self.assertEqual((info, problems), ({}, []))


class TestSnapshot(unittest.TestCase):
    def test_snapshot_from_the_policy_process(self):
        acts = np.c_[np.zeros((300, 3)), np.ones(300)]
        client = PolicyClient({"kind": "replay", "actions": acts.tolist(), "fps": 30},
                              [("front", "bright@50", None), ("grip", "bright@200", None)], fake_cameras=True)
        self.addCleanup(client.close)
        self.assertEqual(client.open(), [])
        images = client.snapshot()
        self.assertEqual(sorted(images), ["front", "grip"])
        self.assertEqual(images["front"].shape, (480, 640, 3))
        self.assertAlmostEqual(float(images["grip"].mean()), 200, delta=3)
        client.go()                                     # inference still works after a snapshot
        chunks, end = [], time.monotonic() + 1.0
        while not chunks and time.monotonic() < end:
            chunks = client.poll()
            time.sleep(0.02)
        self.assertTrue(chunks)


if __name__ == "__main__":
    unittest.main()
