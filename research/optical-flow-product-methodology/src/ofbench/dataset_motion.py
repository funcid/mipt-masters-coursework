"""Describe observed displacements on real sequences (not ground-truth flow)."""

from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from ofbench import datasets

RES = Path(__file__).resolve().parents[2] / "results"


def track_displacements(rgb1, rgb2):
    a, b = [cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) for img in (rgb1, rgb2)]
    p1 = cv2.goodFeaturesToTrack(a, maxCorners=1000, qualityLevel=0.01, minDistance=8, blockSize=7)
    if p1 is None:
        return np.empty(0), 0
    h, w = a.shape
    p2, ok_forward, _ = cv2.calcOpticalFlowPyrLK(a, b, p1, None)
    ok = ok_forward.ravel().astype(bool) & ((p2[:, 0] >= 0) & (p2[:, 0] <= [w - 1, h - 1])).all(-1)
    if not ok.any():
        return np.empty(0), len(p1)
    back, ok_back, _ = cv2.calcOpticalFlowPyrLK(b, a, p2[ok], None)
    recovered = ok_back.ravel().astype(bool) & (np.linalg.norm(back - p1[ok], axis=-1).ravel() < 1)
    return np.linalg.norm(p2[ok] - p1[ok], axis=-1).ravel()[recovered], len(p1)


def summarize(dataset, sequence, gap, values, n_points, n_pairs):
    p50, p90 = np.quantile(values, [0.5, 0.9]) if len(values) else (np.nan, np.nan)
    return dict(dataset=dataset, sequence=sequence, gap=gap, n_pairs=n_pairs,
                n_points=n_points, retained=len(values), retained_share=len(values) / n_points if n_points else np.nan,
                lk_magnitude_median_px=p50, lk_magnitude_p90_px=p90)


def main():
    cv2.setNumThreads(1)
    rows = []
    for dataset in ("euroc", "uzhfpv"):
        for gap in (1, 4):
            ds_values, ds_points, ds_pairs = [], 0, 0
            for name, load in datasets.REAL_SEQUENCES.items():
                if not name.startswith(dataset + "/"):
                    continue
                chunks, n_points, n_pairs = [], 0, 0
                for _, img1, img2 in datasets.real_pairs(load(), stride=1, limit=200, gap=gap):
                    dist, n = track_displacements(img1, img2)
                    chunks.append(dist)
                    n_points += n
                    n_pairs += 1
                values = np.concatenate(chunks)
                rows.append(summarize(dataset, name.split("/")[1], gap, values, n_points, n_pairs))
                ds_values.append(values)
                ds_points += n_points
                ds_pairs += n_pairs
            rows.append(summarize(dataset, "all", gap, np.concatenate(ds_values), ds_points, ds_pairs))
    df = pd.DataFrame(rows)
    df.to_csv(RES / "dataset_motion_proxy.csv", index=False, float_format="%.8g")
    print(df[df.sequence == "all"].to_string(index=False))


if __name__ == "__main__":
    main()
