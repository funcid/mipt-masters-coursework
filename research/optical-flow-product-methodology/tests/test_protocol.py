import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ofbench import analyze, metrics, usecases


class DenseFlow:
    kind = "dense"

    def flow(self, img1, img2):
        return np.zeros((*img1.shape[:2], 2), dtype=np.float32)


class ProtocolTests(unittest.TestCase):
    def test_matched_psnr_support_and_coverage(self):
        image = np.zeros((32, 32, 3), dtype=np.uint8)
        next_image = image.copy()
        next_image[:, :3] = 255
        right = np.eye(3)
        right[0, 2] = 3
        homographies = [(np.eye(3), np.ones(8)), (right, np.ones(8)), (None, None)]
        models = {name: DenseFlow() for name in ("identity", "right", "failure")}
        with patch.dict(usecases.datasets.REAL_SEQUENCES, {"test": lambda: []}), \
                patch.object(usecases.datasets, "real_pairs", return_value=[("pair", image, next_image)]), \
                patch.object(usecases.cv2, "findHomography", side_effect=homographies):
            identity, translated, failed = usecases.stabilization("test", models, 1, 1, 1)

        self.assertAlmostEqual(identity["gain_db"], 0)
        self.assertEqual(identity["baseline_psnr"], translated["baseline_psnr"])
        self.assertEqual(identity["coverage"], 1)
        self.assertAlmostEqual(translated["coverage"], 29 / 32)
        self.assertAlmostEqual(identity["common_coverage"], translated["coverage"])
        self.assertEqual(failed["coverage"], 0)
        self.assertTrue(np.isnan(failed["gain_db"]))

    def test_sparse_cap_includes_a_lost_track(self):
        hist = metrics.histogram(np.array([0.0, 5.0, 12.0, np.inf]))
        self.assertEqual(hist.sum(), 4)
        self.assertAlmostEqual(metrics.clipped_epe(hist), (0.025 + 5.025 + 10 + 10) / 4)
        np.testing.assert_array_equal(metrics.curve_from_hist(hist, [1.0, 10.0]), [0.25, 0.5])

    def test_paired_bootstrap_resamples_whole_scenes(self):
        self.assertEqual(metrics.fraction_interval([2, -2, 1, -1], [4] * 4, ["a", "a", "b", "b"]), (0, 0))

    def test_auroc_gives_half_credit_for_ties(self):
        score = np.zeros(4)
        np.testing.assert_equal(analyze._auroc(score, np.array([False, True, False, True])), 0.5)

    def test_stabilization_calibration_does_not_use_holdout(self):
        df = pd.DataFrame([
            dict(dataset="tartanair", method="DIS-fast", C3=0.8),
            dict(dataset="tartanair", method="DIS-ultrafast", C3=0.75),
        ])
        rows = [
            dict(seq=seq, gap=gap, method=method, psnr=20.0 + gain, gain_db=gain,
                 coverage=0.98, common_coverage=0.96, inliers=1.0)
            for gap in (1, 4)
            for seq, method, gain in (
                ("euroc/test", "DIS-fast", 5.0),
                ("euroc/test", "DIS-ultrafast", 4.8),
                ("uzhfpv/test", "DIS-fast", 5.0),
                ("uzhfpv/test", "DIS-ultrafast", 3.0),
            )
        ]
        with patch.object(pd.DataFrame, "to_csv"):
            _, threshold = analyze.stabilization_summary(df, pd.DataFrame(rows))
        self.assertEqual(threshold, 0.75)

    def test_sparse_selection_applies_p95_and_allows_pyrlk_in_both_columns(self):
        metrics_df = pd.DataFrame([
            dict(dataset="tartanair", method="PyrLK", sparse_C1=0.60, sparse_epe10=1.5),
            dict(dataset="tartanair", method="DIS-fast", sparse_C1=0.75, sparse_epe10=2.0),
            dict(dataset="tartanair", method="DIS-medium", sparse_C1=0.90, sparse_epe10=1.0),
        ])
        lat = pd.DataFrame([
            dict(resolution="640x480", config="cpu-4t", method="PyrLK", median_ms=3, p95_ms=4),
            dict(resolution="640x480", config="cpu-4t", method="DIS-fast", median_ms=5, p95_ms=6),
            dict(resolution="640x480", config="cpu-4t", method="DIS-medium", median_ms=8, p95_ms=12),
        ])
        with patch.object(analyze, "load_latency", side_effect=lambda tracking=False: lat if tracking else None), \
                patch.object(analyze, "SCENARIOS", [("Фронтенд VIO", "sparse", 1.0, 10, "cpu")]), \
                patch.object(pd.DataFrame, "to_csv"):
            result = analyze.selection(metrics_df, None).iloc[0]

        self.assertEqual(result.n_candidates, 2)
        self.assertEqual(result.choice_C, "DIS-fast")
        self.assertEqual(result.choice_EPE, "PyrLK")


if __name__ == "__main__":
    unittest.main()
