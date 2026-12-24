import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ofbench import robustness as exp, robustness_report as report


class RobustnessTests(unittest.TestCase):
    def test_large_percentage_numerator_is_not_truncated(self):
        counts = np.zeros((640, 7, 4), dtype=np.int32)
        counts[:, 0, :] = 196608
        pooled = report.pool(counts)
        self.assertEqual(100 * pooled[:, -1, 1].sum(), 12_582_912_000)

    def test_motion_and_error_boundaries_are_different(self):
        gt = np.array([[0, 0], [1, 0], [0, -2], [-3, 4], [10, 0], [20, 0], [40, 0]])
        bins = exp.motion_bins(gt)
        np.testing.assert_array_equal(bins, np.arange(7))
        hist = exp.counts(bins, np.array([0., .5, 1., 3., .2, .7, np.inf]))
        np.testing.assert_array_equal(hist[:, 0], np.ones(7))
        np.testing.assert_array_equal(hist[1], [1, 0, 1, 1])
        np.testing.assert_array_equal(hist[2], [1, 0, 0, 1])
        np.testing.assert_array_equal(hist[3], [1, 0, 0, 0])
        np.testing.assert_array_equal(hist[6], [1, 0, 0, 0])
        pooled = report.pool(hist[None])[0]
        np.testing.assert_array_equal(pooled[-2], hist[3:].sum(0))
        np.testing.assert_array_equal(pooled[-1], hist.sum(0))

    def test_degradations_are_reproducible_and_do_not_modify_input(self):
        original = np.zeros((50, 50, 3), np.uint8)
        original[:, 25:] = 255
        image = original.copy()
        clean, noise, blur = exp.variants(image, "sintel_clean", "scene/1")
        np.testing.assert_array_equal(clean, original)
        np.testing.assert_array_equal(noise, exp.variants(image, "sintel_final", "scene/1")[1])
        self.assertFalse(np.array_equal(noise, exp.variants(image, "sintel_clean", "scene/2")[1]))
        self.assertLess(noise[:, :25].max(), 100)
        self.assertGreater(noise[:, 25:].min(), 150)
        self.assertGreater(blur[0, 24, 0], 0)
        self.assertLess(blur[0, 25, 0], 255)
        for variant in (noise, blur):
            self.assertEqual(variant.dtype, np.uint8)
            self.assertEqual(variant.shape, image.shape)

    def test_fixed_denominators_and_pixel_weighted_paired_change(self):
        data = {}
        for cond in exp.CONDITIONS:
            hits = np.zeros((2, 7, 4), dtype=np.int32)
            hits[0, 0] = [1, 1, 1, 1]
            hits[1, 3] = [3, 3, 3, 3] if cond == "clean" else [3, 0, 0, 0]
            data[f"DIS-medium/1/{cond}/dense"] = hits
        with patch.object(report, "ROSTERS", {"dense": [report.DIS]}), patch.object(exp, "SCALES", (1.,)):
            df = pd.DataFrame(report.describe("test", ["a/1", "b/1"], data))
        part = df[(df.tau == .5) & (df.condition == "noise")].set_index("motion")
        self.assertEqual(part.loc["all", "delta_pp"], -75)
        self.assertEqual(part.loc["5+", "delta_pp"], -100)
        self.assertEqual(part.loc["0-1", "delta_pp"], 0)
        self.assertTrue(np.isnan(part.loc["1-2", "c"]))
        self.assertEqual(part.loc["1-2", "n"], 0)
