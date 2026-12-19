"""Print figures for the short paper from the paired resolution experiment."""

import argparse
from itertools import combinations

import numpy as np
import pandas as pd
from PIL import Image

from ofbench import analyze, metrics
from ofbench.resolution_report import DATASETS, METHOD_ORDER, RES, SCALES, load_runs, plt

TAUS = np.arange(1, 401) * metrics.BIN_WIDTH
TICKS = [.05, .2, 1, 5, 20]
LABELS = ["0,05", "0,2", "1", "5", "20"]
PRINT_STYLE = {"font.size": 9, "axes.titlesize": 10, "axes.linewidth": .6,
               "xtick.labelsize": 8, "ytick.labelsize": 8, "grid.linewidth": .5,
               "pdf.fonttype": 42, "pdf.use14corefonts": False}


def save(fig, name, *, photo=False):
    base = analyze.FIG / name
    if not photo:
        fig.savefig(base.with_suffix(".pdf"), pad_inches=.025, metadata={"CreationDate": None})
    fig.savefig(base.with_suffix(".jpg"), dpi=400, pad_inches=.025, pil_kwargs={"quality": 96, "subsampling": 0})
    plt.close(fig)


def frame_pairs(local):
    meta = pd.read_csv(RES / "dataset_overview.csv").set_index("dataset")
    names = {**analyze.TITLES, "euroc": "EuRoC MAV", "uzhfpv": "UZH-FPV"}
    keys = [*DATASETS, "euroc", "uzhfpv"] if local else ["kitti15", "tartanair", "euroc", "uzhfpv"]
    fig, axes = plt.subplots(len(keys) // 2, 4, figsize=(6.25, 1.28 * (len(keys) // 2)))
    fig.subplots_adjust(left=0, right=1, top=.94, bottom=0, hspace=.26, wspace=.045)
    for i, key in enumerate(keys):
        row, col = divmod(i, 2)
        for j in (0, 1):
            ax = axes[row, 2 * col + j]
            path = analyze.ROOT / "data" / meta.loc[key, f"example_frame_{j+1}"]
            with Image.open(path) as image:
                ax.imshow(image.convert("RGB"))
            ax.set_axis_off()
            if j == 0:
                ax.text(1.02, 1.035, names[key], ha="center", va="bottom", transform=ax.transAxes, fontsize=8)
    save(fig, "journal_frames_local" if local else "journal_frames", photo=True)


def methods_for(runs):
    # A tuned tracker is not a second observation if all its histograms are identical.
    same = all(np.array_equal(run[f"PyrLK-default/{s:g}/points/{unit}"],
                              run[f"PyrLK-tuned/{s:g}/points/{unit}"])
               for run in runs.values() for s in SCALES for unit in ("native", "working"))
    if not same:
        raise ValueError("PyrLK tuning changed: include the additional tracker in the journal layout")
    return [m for m in METHOD_ORDER if m != "PyrLK-tuned"]


def curves(runs, methods, mode, scale, units="native"):
    """Return [method, dataset, tolerance]; pool observations only within a dataset."""
    return np.array([
        [metrics.curve_from_hist(run[f"{m}/{scale:g}/{mode}/{units}"].sum(axis=0), TAUS)
         for run in runs.values()] for m in methods
    ])


def rank_changes(names, dense, points):
    """Count only strict reversals among methods common to both supports."""
    return [(names[i], names[j]) for i, j in combinations(range(len(names)), 2)
            if (dense[i] - dense[j]) * (points[i] - points[j]) < 0]


def tau_axis(ax):
    ax.set_xscale("log")
    ax.set_xlim(.045, 22)
    ax.set_xticks(TICKS, LABELS)
    ax.minorticks_off()
    ax.tick_params(length=2, pad=2)
    ax.axvline(1, color=".3", lw=1, ls=":", zorder=1)
    ax.spines[["top", "right"]].set_visible(False)


def overview(runs):
    """One rank reversal; the complete roster remains in curves_heldout.pdf."""
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.55), sharey=True)
    fig.subplots_adjust(left=.08, right=.985, bottom=.21, top=.86, wspace=.1)
    names = ["DIS-medium", "RAFT-large"]
    styles = [("#B0470D", "--", "s"), ("#16548C", "-", "o")]
    at_one = np.flatnonzero(TAUS == 1)[0]
    for ds, run in runs.items():
        scores = [curves({ds: run}, analyze.DENSE, mode, 1)[:, 0, at_one] for mode in ("dense", "points")]
        print(ds, "reversed pairs at 1 px:", rank_changes(analyze.DENSE, *scores))
    run = runs["kitti15"]
    for ax, mode, title in zip(axes, ("dense", "points"), ("Все размеченные пиксели", "Общие ключевые точки")):
        tau_axis(ax)
        ax.set_title(title)
        ax.set_ylim(0, 101)
        ax.set_yticks(range(0, 101, 20))
        lines = curves({"kitti15": run}, names, mode, 1)[:, 0] * 100
        first, second = (run[f"{m}/1/{mode}/native"] for m in names)
        delta = (first[:, :at_one + 1] - second[:, :at_one + 1]).sum(axis=1)
        interval = metrics.fraction_interval(delta, first.sum(axis=1), run["pair"])
        print("KITTI", mode, "DIS-medium minus RAFT-large (pp):",
              100 * delta.sum() / first.sum(), 100 * np.array(interval))
        for name, line, (color, style, marker) in zip(names, lines, styles):
            label = f"{name}   {line[at_one]:.1f} %".replace(".", ",")
            ax.plot(TAUS, line, label=label, color=color, ls=style, lw=1.6,
                    marker=marker, ms=4.5, markevery=[at_one], mfc="white", mew=1.2)
        ax.legend(loc="lower right", fontsize=8, framealpha=1, edgecolor="none", borderpad=.25)
    axes[0].set_ylabel("Доля попаданий, %")
    fig.text(.53, .015, r"Допуск $\tau$, исходные пиксели", ha="center")
    save(fig, "journal_curves")


def delta_curves(runs, methods):
    """Subtract matched native baselines before taking medians, never after."""
    rows = []
    panels = {}
    for mode, names in (("dense", analyze.DENSE), ("points", methods)):
        base = curves(runs, names, mode, 1)
        for scale in SCALES[1:]:
            for units in ("native", "working"):
                diff = 100 * (curves(runs, names, mode, scale, units) - base)
                med = np.median(diff, axis=(0, 1))
                rows.append(pd.DataFrame(dict(mode=mode, scale=scale, units=units, tau=TAUS,
                                              combinations=len(names) * len(runs), median_pp=med)))
                if units == "native":
                    panels[mode, scale] = med
    return pd.concat(rows, ignore_index=True), panels


def draw_delta(panels):
    fig, axes = plt.subplots(1, 2, figsize=(6.3, 2.75), sharey=True)
    fig.subplots_adjust(left=.09, right=.985, bottom=.31, top=.87, wspace=.1)
    styles = [("#008578", "--", "o", "75 %"), ("#174F9A", "-", "s", "50 %"),
              ("#D34B16", "-.", "^", "37,5 %")]
    for ax, mode, title in zip(axes, ("dense", "points"), ("Все размеченные пиксели", "Общие ключевые точки")):
        tau_axis(ax)
        ax.set_title(title)
        ax.set_ylim(-25, 2)
        ax.set_yticks([-25, -20, -15, -10, -5, 0])
        ax.axhline(0, lw=.6, color=".4")
        for scale, (color, style, mark, label) in zip(SCALES[1:], styles):
            ax.plot(TAUS, panels[mode, scale], color=color, ls=style, lw=1.5, label=label,
                    marker=mark, markevery=[1, 5, 19, 59, 199], mew=1, ms=4, mfc="white")
    axes[0].set_ylabel("Изменение доли, п. п.")
    fig.text(.53, .13, r"Допуск $\tau$, исходные пиксели", ha="center")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3,
               frameon=False, borderaxespad=0)
    save(fig, "journal_delta")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-frames", action="store_true", help="also render the private Sintel montage")
    args = parser.parse_args()
    runs = {ds: load_runs(ds) for ds in DATASETS}
    methods = methods_for(runs)
    summary, panels = delta_curves(runs, methods)
    summary.to_csv(RES / "resolution_medians.csv", index=False, float_format="%.8g")
    with plt.rc_context(PRINT_STYLE):
        frame_pairs(False)
        if args.local_frames:
            frame_pairs(True)
        overview(runs)
        draw_delta(panels)


if __name__ == "__main__":
    main()
