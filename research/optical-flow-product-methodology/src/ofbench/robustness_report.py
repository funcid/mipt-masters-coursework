"""Summaries from pair-level hit counts; no inference or re-tuning."""

import numpy as np
import pandas as pd

from ofbench import analyze, metrics, resolution as res, robustness as exp
from ofbench.resolution_report import METHOD_ORDER

POINT_METHODS = [m for m in METHOD_ORDER if m != "PyrLK-tuned"]
ROSTERS = {"dense": analyze.DENSE, "points": POINT_METHODS}
BINS = [f"{lo}-{hi}" for lo, hi in zip((0, *exp.BOUNDS), exp.BOUNDS)] + [f"{exp.BOUNDS[-1]}+"]
DIS, SEA = "DIS-medium", "SEA-RAFT-M"
RES = res.RES


def pool(counts):
    """Append two overlapping summaries, never used as bins of the histogram."""
    # On Windows even sum(int32) can be int32. A percentage numerator for
    # FlyingChairs can exceed that range although each individual pair fits.
    counts = counts.astype(np.int64, copy=False)
    large = counts[:, exp.BOUNDS.index(5) + 1:].sum(axis=1, keepdims=True)
    return np.concatenate([counts, large, counts.sum(axis=1, keepdims=True)], axis=1)


def load(ds):
    data = {}
    for family in ("classical", "neural"):
        with np.load(exp.RAW / f"robustness_{ds}_{family}.npz") as raw:
            if data and not np.array_equal(raw["pair"], data["pair"]):
                raise ValueError(f"{ds}: unmatched pair order")
            data.update(raw)
    pairs = data.pop("pair")
    if len(set(pairs)) != len(pairs):
        raise ValueError(f"{ds}: duplicate pairs")
    expected = {f"{name}/{s:g}/{c}/{mode}" for mode, names in ROSTERS.items()
                for name in names for s in exp.SCALES for c in exp.CONDITIONS}
    if set(data) != expected:
        raise ValueError(f"{ds}: unexpected run keys {expected ^ set(data)}")
    for key, counts in data.items():
        mode = key.split("/")[-1]
        if counts.shape != (len(pairs), len(BINS), 1 + len(exp.TAUS)):
            raise ValueError(f"{ds}/{key}: wrong dimensions")
        if not np.array_equal(counts[:, :, 0], data[f"{DIS}/1/clean/{mode}"][:, :, 0]):
            raise ValueError(f"{ds}/{key}: population changed")
        if (counts < 0).any() or (counts[:, :, -1] > counts[:, :, 0]).any() or (np.diff(counts[:, :, 1:]) < 0).any():
            raise ValueError(f"{ds}/{key}: invalid hit counts")
    return pairs, data


def describe(ds, pairs, data):
    groups = np.array([res.pair_group(p) for p in pairs])
    labels = [*BINS, "5+", "all"]
    pooled = {key: pool(value) for key, value in data.items()}
    for mode, names in ROSTERS.items():
        population = pooled[f"{DIS}/1/clean/{mode}"][:, :, 0]
        for j, label in enumerate(labels):
            denom = population[:, j]
            size = int(denom.sum())
            active = denom > 0
            common = dict(dataset=ds, mode=mode, motion=label, n=size, pairs=int(active.sum()),
                          groups=len(set(groups[active])), share=size / population[:, -1].sum())
            for s in exp.SCALES:
                for name in names:
                    base = pooled[f"{name}/{s:g}/clean/{mode}"][:, j, 1:]
                    for cond in exp.CONDITIONS:
                        hits = pooled[f"{name}/{s:g}/{cond}/{mode}"][:, j, 1:]
                        for k, tau in enumerate(exp.TAUS):
                            won = int(hits[:, k].sum())
                            diff = hits[:, k] - base[:, k]
                            row = dict(**common, method=name, scale=s, condition=cond, tau=tau, hits=won,
                                       c=won / size if size else np.nan,
                                       delta_pp=100 * diff.sum() / size if size else np.nan)
                            if label == "all" and cond != "clean" and size:
                                lo, hi = metrics.fraction_interval(diff, denom, groups)
                                row.update(lo_pp=100 * lo, hi_pp=100 * hi)
                            yield row


def paired_comparisons(ds, pairs, data):
    """Same comparator for every bin, independent of which method ranks first."""
    groups = [res.pair_group(p) for p in pairs]
    for mode in ROSTERS:
        for s in exp.SCALES:
            for cond in exp.CONDITIONS:
                first, second = (pool(data[f"{m}/{s:g}/{cond}/{mode}"]) for m in (DIS, SEA))
                for j, label in enumerate([*BINS, "5+", "all"]):
                    if cond != "clean" and label != "all":
                        continue
                    denom = first[:, j, 0]
                    if not denom.sum():
                        continue
                    delta = first[:, j, 1] - second[:, j, 1]
                    lo, hi = metrics.fraction_interval(delta, denom, groups)
                    yield dict(dataset=ds, mode=mode, scale=s, motion=label, condition=cond, tau=exp.TAUS[0],
                               gap_pp=100 * delta.sum() / denom.sum(), lo_pp=100 * lo, hi_pp=100 * hi)


def compare_baseline(df):
    old = pd.read_csv(RES / "resolution_curves.csv")
    keys = ["dataset", "mode", "scale", "method", "tau"]
    old = old[(old.units == "native") & old.scale.isin(exp.SCALES) & (old.method != "PyrLK-tuned")]
    new = df[(df.condition == "clean") & (df.motion == "all") & df.dataset.isin(res.DATASETS)]
    joined = old.merge(new, on=keys, how="outer", validate="one_to_one", suffixes=("_old", "_new"))
    if not joined.n_old.eq(joined.n_new).all():
        raise ValueError("Clean populations differ from the resolution experiment")
    difference = (joined.c_new - joined.c_old).abs()
    print(f"Clean check: {len(joined)} cells, max absolute difference {100 * difference.max():.6g} pp")
    if difference.max() > .0001:
        raise ValueError(f"Clean results changed: {joined.loc[difference.idxmax()]}")


def summarize():
    rows, contrasts = [], []
    for ds in exp.DATASETS:
        pairs, data = load(ds)
        rows.extend(describe(ds, pairs, data))
        contrasts.extend(paired_comparisons(ds, pairs, data))
    df = pd.DataFrame(rows)
    df["rank"] = df.groupby(["dataset", "mode", "motion", "scale", "condition", "tau"]).c.rank(
        method="min", ascending=False)
    compare_baseline(df)
    columns = ["dataset", "mode", "motion", "n", "share", "pairs", "groups"]
    hist = df[df.motion.isin(BINS)][columns].drop_duplicates()
    hist.to_csv(RES / "motion_histogram.csv", index=False, float_format="%.10g")
    df[df.motion != "all"].drop(columns=["lo_pp", "hi_pp"]).to_csv(
        RES / "motion_accuracy.csv", index=False, float_format="%.10g")
    df[df.motion == "all"].to_csv(RES / "second_frame.csv", index=False, float_format="%.10g")
    pd.DataFrame(contrasts).to_csv(RES / "motion_paired.csv", index=False, float_format="%.10g")
    return df


if __name__ == "__main__":
    summarize()
