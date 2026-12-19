import hashlib
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from ofbench import chairs, fetch_chairs


class ChairsTests(unittest.TestCase):
    def test_balanced_sample_keeps_every_validation_id_one_based(self):
        content = b"2\n1\n1\n1\n2\n"
        with patch.object(fetch_chairs, "SHA256", hashlib.sha256(content).hexdigest()):
            ids = fetch_chairs.sample_ids(content)
            self.assertEqual(ids, fetch_chairs.sample_ids(content))
        self.assertEqual({i for i in ids if ids[i] == "val"}, {"00001", "00005"})
        self.assertEqual(len(ids), 4)

    def test_gap_adjustment_keeps_methods_paired(self):
        rows = []
        for pair, split, value in [(1, "train", .7), (2, "train", .3), (3, "val", .2), (4, "val", .6)]:
            for scale in chairs.SCALES:
                for name in ("DIS-medium", "model"):
                    advantage = .05 * scale if name == "model" and split == "train" else 0
                    rows.append(dict(pair=pair, split=split, method=name, scale=scale,
                                     c1=value + advantage, epe=1 if split == "train" else 2))
        df = pd.DataFrame(rows)
        with patch.object(chairs.analyze, "DENSE", ["DIS-medium", "model"]):
            summary = chairs.summarize(df)
            model = summary[summary.method == "model"]
            np.testing.assert_allclose(model.gap_pp, [15, 12.5])
            np.testing.assert_allclose(model[["epe_gap", "epe_lo", "epe_hi"]], 1)
            for col in ("excess_pp", "excess_lo_pp", "excess_hi_pp"):
                np.testing.assert_allclose(model[col], [5, 2.5])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                chairs.summarize(df.iloc[1:])
            with self.assertRaisesRegex(ValueError, "disjoint"):
                chairs.summarize(df.replace({"pair": {3: 1}}))
