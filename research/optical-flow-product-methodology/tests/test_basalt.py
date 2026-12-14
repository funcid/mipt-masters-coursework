import importlib.util
import sys
import time
import unittest
from pathlib import Path

import cv2
import numpy as np

from ofbench.basalt import BasaltSE2


PROJECT = Path(__file__).resolve().parents[1]
REFERENCE = PROJECT.parent / "basalt-optical-flow-nn" / "src" / "runners" / "basalt_se2_core.py"


def synthetic_pair(width, height):
    rng = np.random.default_rng(42)
    a = cv2.GaussianBlur(rng.integers(0, 256, (height, width, 3), dtype=np.uint8), (0, 0), 2)
    shift = np.array([2.375, -1.625])
    warp = np.column_stack((np.eye(2), shift))
    b = cv2.warpAffine(a, warp, (width, height), borderMode=cv2.BORDER_REFLECT101)
    return a, b, shift


class BasaltTests(unittest.TestCase):
    def assert_reference_parity(self, a, b, points, minimum_accepted):
        spec = importlib.util.spec_from_file_location("basalt_se2_reference", REFERENCE)
        reference = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reference)
        _, expected, status, _ = reference.track_se2_pair(
            cv2.cvtColor(a, cv2.COLOR_RGB2BGR), cv2.cvtColor(b, cv2.COLOR_RGB2BGR), points,
        )
        actual, ok, fb = BasaltSE2().track_with_fb(a, b, points)
        np.testing.assert_array_equal(ok, status.astype(bool))
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6)
        self.assertGreaterEqual(ok.sum(), minimum_accepted)
        self.assertTrue(np.all(fb[ok] < 0.2))
        self.assertTrue(np.isposinf(fb[~ok]).all())
        return actual, ok

    def test_empty(self):
        image = np.zeros((12, 12, 3), dtype=np.uint8)
        points, ok = BasaltSE2().track(image, image, [])
        self.assertEqual(points.shape, (0, 2))
        self.assertEqual(ok.shape, (0,))
        self.assertEqual(ok.dtype, np.dtype(bool))

    def test_subpixel_translation_and_reference_parity(self):
        a, b, shift = synthetic_pair(256, 192)
        rng = np.random.default_rng(42)
        interior = rng.uniform([48, 48], [207, 143], (12, 2))
        points = np.vstack((interior, [[1.75, 96.25], [250.75, 96.25], [-12.5, 96.25]]))
        actual, ok = self.assert_reference_parity(a, b, points, minimum_accepted=len(interior))
        self.assertFalse(ok[-3:].any())
        self.assertLess(np.linalg.norm(actual[ok] - points[ok] - shift, axis=1).max(), 0.25)

    def test_partial_patch_at_edge_and_strict_recovery_threshold(self):
        a = np.random.default_rng(43).integers(0, 256, (48, 64, 3), dtype=np.uint8)
        points = [[2.25, 20.25], [1.75, 20.25], [63.0, 20.25], [np.nan, 20.25]]
        actual, ok = BasaltSE2(levels=0).track(a, a, points)
        np.testing.assert_array_equal(ok, [True, False, False, False])
        np.testing.assert_allclose(actual[0], points[0], atol=1e-9)
        _, strict = BasaltSE2(levels=0, max_recovered_dist2=0).track(a, a, points[:1])
        self.assertFalse(strict[0])

    def test_real_video_reference_parity(self):
        cap = cv2.VideoCapture(str(PROJECT / "notebooks" / "squash.mp4"))
        try:
            has_a, a = cap.read()
            for _ in range(3):
                has_b, b = cap.read()
        finally:
            cap.release()
        if not (has_a and has_b):
            self.skipTest("squash.mp4 or its decoder is unavailable")
        gray = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
        corners = cv2.goodFeaturesToTrack(gray, 32, 0.01, 12).reshape(-1, 2)
        a, b = (cv2.cvtColor(img, cv2.COLOR_BGR2RGB) for img in (a, b))
        self.assert_reference_parity(a, b, corners + np.array([0.25, 0.375]), minimum_accepted=4)


def benchmark():
    cv2.setNumThreads(1)
    a, b, shift = synthetic_pair(640, 480)
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    pts = cv2.goodFeaturesToTrack(gray, 1000, 0.01, 8, blockSize=7).reshape(-1, 2) + 0.25
    basalt = BasaltSE2()

    def lk():
        src, dst = (cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) for img in (a, b))
        params = dict(winSize=(21, 21), maxLevel=3, criteria=(3, 30, 0.01))
        p2, fwd, _ = cv2.calcOpticalFlowPyrLK(src, dst, pts, None, **params)
        p1, back, _ = cv2.calcOpticalFlowPyrLK(dst, src, p2, None, **params)
        ok = (fwd.ravel() != 0) & (back.ravel() != 0)
        return p2, ok & (np.sum((p1 - pts) ** 2, axis=1) < basalt.max_recovered_dist2)

    for name, run in (("Basalt-SE2", lambda: basalt.track(a, b, pts)), ("PyrLK + FB", lk)):
        for _ in range(3):
            run()
        times = []
        for _ in range(30):
            start = time.perf_counter()
            p2, ok = run()
            times.append(1000 * (time.perf_counter() - start))
        epe = np.linalg.norm(p2[ok] - pts[ok] - shift, axis=1)
        print(f"{name}: {ok.sum()}/{len(pts)} accepted, median EPE {np.median(epe):.3f} px on accepted, "
              f"median {np.median(times):.2f} ms, p95 {np.percentile(times, 95):.2f} ms")


if __name__ == "__main__":
    if sys.argv[1:] == ["--benchmark"]:
        benchmark()
    else:
        unittest.main()
