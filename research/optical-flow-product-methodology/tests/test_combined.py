import unittest
from unittest.mock import patch

import numpy as np

from ofbench import combined_figures as report, metrics


class SubpixelTests(unittest.TestCase):
    def test_ranking_uses_all_candidates_but_gap_uses_fixed_pair(self):
        # At 0.5, EPE == 0.5 is a miss. The tracker wins only on points.
        errors = {report.DIS: [.2, .2, .5, .8], report.SEA: [.2, .5, .5, .8],
                  "tracker": [.2, .2, .2, np.inf]}
        run = {"pair": np.array(["scene/1", "scene/2"])}
        for name, values in errors.items():
            counts = np.stack([metrics.histogram(np.array(values))] * 2)
            for mode in ("dense", "points"):
                if mode != "dense" or name != "tracker":
                    run[f"{name}/1/{mode}/native"] = counts
        with patch.object(report.analyze, "DENSE", [report.DIS, report.SEA]), \
                patch.object(report, "SCALES", [1.]):
            result = report.subpixel({"test": run}, list(errors))
        at_half = result[result.tau == .5].set_index("mode")
        self.assertEqual(at_half.loc["points", "leader"], "tracker")
        self.assertEqual(at_half.loc["dense", "leader"], report.DIS)
        np.testing.assert_allclose(at_half[["gap_pp", "lo_pp", "hi_pp"]], 25)
        self.assertTrue(result[result.tau != .5].lo_pp.isna().all())
        self.assertTrue(result[result.tau == 1].leader.eq(f"{report.DIS};{report.SEA}").all())
