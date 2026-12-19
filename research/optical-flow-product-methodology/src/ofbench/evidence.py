"""Paired comparisons used in the manuscript, with the same weights as the main benchmark."""

import numpy as np
import pandas as pd

from ofbench import metrics


def paired_results(data, left, right, *, sparse=False):
    key = "sparse_hist" if sparse else "hist"
    a, b = (data[f"{m}/{key}"] for m in (left, right))
    if not sparse:
        a, b = a[:, 0], b[:, 0]
    counts = a.sum(axis=1)
    if not np.array_equal(counts, b.sum(axis=1)):
        raise ValueError("Paired metrics require equal per-pair denominators")
    groups = [str(p).rsplit("/", 1)[0] for p in data["pair"]]
    labels, inverse = np.unique(groups, return_inverse=True)
    delta = a.astype(np.float64) - b
    differences = {"C1_pp": 100 * delta[:, :round(1 / metrics.BIN_WIDTH)].sum(axis=1)}
    if sparse:
        for cap in (1, 2, 3, 5, 10):
            differences[f"EPE{cap}"] = delta @ np.minimum(metrics.CENTERS, cap)
    else:
        sums = data[f"{left}/sums"].astype(np.float64) - data[f"{right}/sums"]
        differences["EPE"] = sums[:, 0]
        # Additive contribution to the aggregate gap, not a conditional mean.
        differences["EPE_s40_contribution"] = sums[:, metrics.STRATA.index("s40+")]

    rows = []
    for name, values in differences.items():
        lo, hi = metrics.fraction_interval(values, counts, groups)
        group_totals = np.bincount(inverse, weights=values)
        rows.append(dict(method=left, reference=right, metric=name, groups=len(labels),
                         positive_groups=int((group_totals > 0).sum()),
                         estimate=values.sum() / counts.sum(), lo=lo, hi=hi))
    return rows


def heldout_ranks(curves):
    native = curves[(curves.scale == 1) & (curves.units == "native") & (curves.tau == 1)]
    both = native.pivot(index=["dataset", "method"], columns="mode", values="c").dropna()
    return pd.DataFrame([
        dict(dataset=ds, methods=len(rows), kendall=metrics.kendall(rows.dense, rows.points))
        for ds, rows in both.groupby(level="dataset")
    ])


def paired_figure(plt, dense, sparse, folder):
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.65), sharey=True, layout="constrained")
    taus = np.arange(1, 201) * metrics.BIN_WIDTH
    for ax, title, curves in (
        (axes[0], "Sintel final: все пиксели", {
            m: dense[f"{m}/hist"][:, 0] for m in ("SEA-RAFT-M", "NeuFlow-V2")
        }),
        (axes[1], "TartanAir: ключевые точки", {
            m: sparse[f"{m}/sparse_hist"] for m in ("PyrLK", "DIS-ultrafast")
        }),
    ):
        for (name, hist), line in zip(curves.items(), ("-o", "--s")):
            c = metrics.curve_from_hist(hist.sum(axis=0), taus)
            ax.plot(taus, c, line, color="black", lw=1.2, markersize=4,
                    markevery=[1, 4, 9, 19, 39, 59, 99, 199], mfc="white", label=name)
        ax.axvline(1, color="0.4", ls=":", lw=1)
        ax.set_xscale("log")
        ax.set_xticks([.05, .1, .25, .5, 1, 2, 3, 5, 10],
                      ["0,05", "0,1", "0,25", "0,5", "1", "2", "3", "5", "10"])
        ax.set_yticks(np.arange(0, 1.01, .2), ["0", "0,2", "0,4", "0,6", "0,8", "1"])
        ax.set_ylim(0, 1.02)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel(r"$\tau$, пикс.")
        ax.legend(loc="lower right", fontsize=9)
    axes[0].set_ylabel("Доля попаданий в допуск")
    fig.savefig(folder / "paired_curves.pdf")
    fig.savefig(folder / "paired_curves.jpg", dpi=450, pil_kwargs={"quality": 96})
    plt.close(fig)
