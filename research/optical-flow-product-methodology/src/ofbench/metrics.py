"""Pixel error curve C(tau) and helpers.

Per-pixel errors are never stored: every pair is reduced to a histogram over
fixed EPE bins, so curves, means and bootstrap intervals can be recomputed
for any subset of pairs.
"""

import cv2
import numpy as np
from scipy import stats

BIN_WIDTH = 0.05
MAX_EPE = 50.0
EDGES = np.concatenate([np.arange(0.0, MAX_EPE + 1e-9, BIN_WIDTH), [np.inf]])
CENTERS = np.concatenate([(EDGES[:-2] + EDGES[1:-1]) / 2, [MAX_EPE]])
N_BINS = len(EDGES) - 1

TAUS_TABLE = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
TAUS_DENSE = np.round(np.arange(0.1, 20.0001, 0.1), 3)

STRATA = ("all", "s0-10", "s10-40", "s40+", "noc", "occ")


def epe_map(flow, gt):
    return np.linalg.norm(flow - gt, axis=-1)


def histogram(values):
    idx = np.minimum((np.nan_to_num(values, nan=np.inf, posinf=1e9) / BIN_WIDTH).astype(np.int64), N_BINS - 1)
    return np.bincount(idx.ravel(), minlength=N_BINS)


def stratum_masks(gt, valid, occ):
    mag = np.linalg.norm(gt, axis=-1)
    masks = {
        "all": valid,
        "s0-10": valid & (mag < 10),
        "s10-40": valid & (mag >= 10) & (mag < 40),
        "s40+": valid & (mag >= 40),
    }
    if occ is not None:
        masks["noc"] = valid & ~occ
        masks["occ"] = valid & occ
    else:
        masks["noc"] = np.zeros_like(valid)
        masks["occ"] = np.zeros_like(valid)
    return masks


def pair_stats(flow, gt, valid, occ):
    """Histograms per stratum, EPE sums and KITTI outlier counts for one pair."""
    epe = epe_map(flow, gt)
    masks = stratum_masks(gt, valid, occ)
    hist = np.stack([histogram(epe[masks[s]]) for s in STRATA])
    sums = np.array([epe[masks[s]].sum() for s in STRATA])
    mag = np.linalg.norm(gt, axis=-1)
    fl = ((epe > 3.0) & (epe > 0.05 * mag) & valid).sum()
    return hist, sums, fl, epe


def curve_from_hist(hist, taus):
    """C(tau) = share of valid pixels with EPE < tau, from aggregated histogram.

    tau is snapped to the bin grid (multiples of BIN_WIDTH), which is exact for
    the thresholds used in the paper.
    """
    total = hist.sum()
    if total == 0:
        return np.full(len(taus), np.nan)
    cum = np.concatenate([[0], np.cumsum(hist)])
    idx = np.clip(np.round(np.asarray(taus) / BIN_WIDTH).astype(int), 0, N_BINS)
    return cum[idx] / total


def auc_from_hist(hist, tau_max=10.0):
    taus = np.arange(BIN_WIDTH, tau_max + 1e-9, BIN_WIDTH)
    return float(np.mean(curve_from_hist(hist, taus)))


def mean_epe(hist, sums):
    n = hist.sum()
    return float(sums / n) if n else np.nan


def clipped_epe(hist, cap=10.0):
    """Approximate mean min(EPE, cap); the overflow bin includes missing tracks."""
    return float(np.average(np.minimum(CENTERS, cap), weights=hist)) if hist.sum() else np.nan


def fraction_interval(successes, counts, group_ids, n_boot=5000, seed=42):
    """Resample whole groups; signed successes also give a paired difference interval."""
    _, groups = np.unique(group_ids, return_inverse=True)
    if not len(groups):
        return (np.nan, np.nan)
    sums = np.bincount(groups, weights=successes)
    sizes = np.bincount(groups, weights=counts)
    rng = np.random.default_rng(seed)
    idx = rng.integers(len(sizes), size=(n_boot, len(sizes)))
    total = sizes[idx].sum(1)
    usable = total > 0
    if not usable.any():
        return (np.nan, np.nan)
    return tuple(np.percentile(sums[idx[usable]].sum(1) / total[usable], [2.5, 97.5]))


def median_from_hist(hist):
    cum = np.cumsum(hist)
    return float(CENTERS[np.searchsorted(cum, cum[-1] / 2)])


def bootstrap(per_pair_hist, per_pair_sum, taus, n_boot=1000, seed=0):
    """95% intervals over pairs (pairs are resampled, pixels inside stay together)."""
    rng = np.random.default_rng(seed)
    n = len(per_pair_hist)
    curves, means = [], []
    for _ in range(n_boot):
        idx = rng.integers(0, n, n)
        h = per_pair_hist[idx].sum(0)
        curves.append(curve_from_hist(h, taus))
        means.append(per_pair_sum[idx].sum() / max(h.sum(), 1))
    curves = np.array(curves)
    return {
        "curve_lo": np.percentile(curves, 2.5, axis=0),
        "curve_hi": np.percentile(curves, 97.5, axis=0),
        "mean_lo": float(np.percentile(means, 2.5)),
        "mean_hi": float(np.percentile(means, 97.5)),
    }


def kendall(a, b):
    return float(stats.kendalltau(a, b).statistic)


def spearman(a, b):
    return float(stats.spearmanr(a, b).statistic)


def fb_error(flow_fw, flow_bw):
    """|F(p) + B(p + F(p))| with bilinear lookup of the backward flow."""
    h, w = flow_fw.shape[:2]
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    map_x = gx + flow_fw[..., 0]
    map_y = gy + flow_fw[..., 1]
    bw = np.stack(
        [
            _remap(flow_bw[..., 0], map_x, map_y),
            _remap(flow_bw[..., 1], map_x, map_y),
        ],
        -1,
    )
    inside = (map_x >= 0) & (map_x <= w - 1) & (map_y >= 0) & (map_y <= h - 1)
    return np.linalg.norm(flow_fw + bw, axis=-1), inside


def _remap(channel, map_x, map_y):
    return cv2.remap(channel.astype(np.float32), map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
