import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from ofbench import dataset_motion, datasets, journal_figures, metrics, resolution


class ResolutionTests(unittest.TestCase):
    def test_rank_changes_exclude_ties_and_unpaired_trackers(self):
        common = ["A", "B", "C"]
        swaps = journal_figures.rank_changes(common, [.1, .2, .3], [.5, .2, .5])
        self.assertEqual(swaps, [("A", "B")])

    def test_resolution_change_is_median_of_paired_differences(self):
        runs = {}
        for ds, (before, after) in enumerate(((0, 9), (5, 4), (10, 7))):
            run = {}
            for scale in resolution.SCALES:
                hits = before if scale == 1 else after
                counts = resolution.hist(np.array([.2] * hits + [np.inf] * (10 - hits)))
                for mode in ("dense", "points"):
                    for units in ("native", "working"):
                        run[f"A/{scale:g}/{mode}/{units}"] = counts[None, :]
            runs[ds] = run
        with patch.object(journal_figures.analyze, "DENSE", ["A"]):
            summary, panels = journal_figures.delta_curves(runs, ["A"])
        # Paired changes: +90, -10 and -30 pp; subtracting medians would yield +20.
        at_one = summary[summary.tau == 1]
        self.assertTrue(at_one.combinations.eq(3).all())
        np.testing.assert_allclose(at_one.median_pp, -10)
        for mode in ("dense", "points"):
            np.testing.assert_allclose(panels[mode, .5][journal_figures.TAUS == 1], -10)

    def test_print_panels_pool_method_dataset_pairs_before_median(self):
        runs = {}
        for ds, hits in enumerate(((1, 3), (2, 9))):
            run = {}
            for method, count in zip(("dense_method", "tracker"), hits):
                for mode in (("dense", "points") if method == "dense_method" else ("points",)):
                    for scale in resolution.SCALES:
                        n = 10 if scale == 1 else count
                        hist = resolution.hist(np.array([.2] * n + [np.inf] * (10 - n)))
                        for units in ("native", "working"):
                            run[f"{method}/{scale:g}/{mode}/{units}"] = hist[None, :]
            runs[ds] = run
        with patch.object(journal_figures.analyze, "DENSE", ["dense_method"]):
            _, panels = journal_figures.delta_curves(runs, ["dense_method", "tracker"])
        at_one = journal_figures.TAUS == 1
        np.testing.assert_allclose(panels["dense", .5][at_one], -85)
        np.testing.assert_allclose(panels["points", .5][at_one], -75)

    def test_native_flow_uses_actual_axis_scales_after_rounding(self):
        image = np.zeros((29, 51, 3), dtype=np.uint8)
        small, _, xy = resolution.resize_pair(image, image, 0.375)
        gt = np.array([3, -2], dtype=np.float32)
        work = np.broadcast_to(gt * xy, (*small.shape[:2], 2)).copy()
        restored = resolution.flow_native(work, (51, 29), xy)
        self.assertEqual(restored.shape, (29, 51, 2))
        np.testing.assert_allclose(restored, np.broadcast_to(gt, restored.shape), atol=1e-6)
        self.assertNotEqual(float(xy[0]), float(xy[1]))
        np.testing.assert_allclose(resolution.map_centers(np.zeros((1, 2)), xy), [(xy - 1) / 2])

    def test_sparse_failed_and_out_of_bounds_tracks_keep_denominator(self):
        image = np.zeros((24, 40, 3), dtype=np.uint8)
        pts = np.array([[8, 8], [16, 16], [32, 12]], dtype=np.float32)
        gt = np.full((3, 2), 4, dtype=np.float32)
        small, _, xy = resolution.resize_pair(image, image, 0.5)

        class Tracker:
            def track(self, img1, img2, p1):
                p2 = p1 + [2.0, 2.0]
                p2[-1, 0] = 50
                return p2, np.array([True, False, True])

        errors = resolution.error(resolution.point_error_from_track(Tracker(), small, small, pts, gt, xy))
        np.testing.assert_array_equal(errors, [0, np.inf, np.inf])
        np.testing.assert_allclose(metrics.curve_from_hist(resolution.hist(errors), [1]), [1 / 3])
        self.assertEqual(resolution.score(errors), 1)

    def test_working_pixels_change_threshold_not_population(self):
        diff = np.array([[1.5, 0], [1, 0], [np.inf, np.inf]])
        native = resolution.hist(resolution.error(diff))
        working = resolution.hist(resolution.error(diff * [0.5, 0.5]))
        self.assertEqual(native.sum(), working.sum())
        np.testing.assert_array_equal(metrics.curve_from_hist(native, [1]), [0])
        np.testing.assert_allclose(metrics.curve_from_hist(working, [1]), [2 / 3])

    def test_sintel_passes_share_the_same_scene_split(self):
        index = [(f"scene{i:02}/{j:04}", None) for i in range(23) for j in range(12)]
        loaders = dict.fromkeys(("sintel_clean", "sintel_final"), lambda: index)
        with patch.dict(datasets.GT_INDEXES, loaders):
            clean, final = (resolution.split_dataset(name) for name in loaders)
        self.assertEqual([(r["pair"], r["split"]) for r in clean], [(r["pair"], r["split"]) for r in final])
        self.assertTrue({r["group"] for r in clean if r["split"] == "calibration"}.isdisjoint(
            r["group"] for r in clean if r["split"] == "test"))

    def test_tartanair_only_zero_is_valid_and_occ_is_not_inferred(self):
        key = "test/Easy/P001/000000"
        path = Path("test/Easy/P001/flow/000000_000001_flow.npy")
        flow = np.zeros((2, 2, 2), dtype=np.float32)
        mask = np.array([[0, 1], [10, 100]], dtype=np.uint8)
        rgb = np.zeros((2, 2, 3), dtype=np.uint8)
        with patch.object(datasets, "tartanair_index", return_value=[(key, path)]), \
                patch.object(datasets.np, "load", side_effect=[flow, mask]), \
                patch.object(datasets, "read_rgb", return_value=rgb):
            sample = next(datasets.tartanair())
        np.testing.assert_array_equal(sample.valid, mask == 0)
        self.assertIsNone(sample.occ)
        stats = metrics.stratum_masks(sample.flow, sample.valid, sample.occ)
        self.assertFalse(stats["occ"].any() or stats["noc"].any())

    def test_motion_proxy_counts_only_fb_checked_tracks(self):
        image = np.random.default_rng(42).integers(0, 256, (128, 160), dtype=np.uint8)
        a = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        b = cv2.warpAffine(a, np.array([[1, 0, 3], [0, 1, 4]], dtype=np.float32), (160, 128))
        displacements, n = dataset_motion.track_displacements(a, b)
        self.assertGreater(len(displacements), 50)
        self.assertLessEqual(len(displacements), n)
        self.assertAlmostEqual(float(np.median(displacements)), 5, places=2)


if __name__ == "__main__":
    unittest.main()
