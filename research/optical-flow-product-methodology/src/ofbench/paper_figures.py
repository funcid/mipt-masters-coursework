"""Experiment figures and tables for the combined paper, in two shared styles.

Style A draws the hit share C(tau) or C at a fixed tolerance as lines.
Style B draws the same share, or its change, as bars.
"""

import numpy as np
import pandas as pd

from ofbench import analyze, journal_figures as journal, metrics
from ofbench.combined_figures import CLASSICAL, NAMES
from ofbench.resolution_report import DATASETS, RES, load_runs, plt
from ofbench.robustness import BOUNDS

TAUS = journal.TAUS
POINT_METHODS = [
    *analyze.DENSE,
    "PyrLK-default",
    "Basalt-SE2",
]
MARKERS = ["o", "v", "^", "s", "D", "P", "*", "X", "h", "d", "p"]
BIN_LABELS = ["<1", "1–2", "2–5", "5–10", "10–20", "20–40", "≥40"]
BIN_KEYS = [f"{lo}-{hi}" for lo, hi in zip((0, *BOUNDS), BOUNDS)] + [f"{BOUNDS[-1]}+"]
SCALE_LABELS = ["100", "75", "50", "37,5"]
SCALES = (1.0, 0.75, 0.5, 0.375)
def style_name(name):
    return "PyrLK-default" if name == "PyrLK" else name


def method_color(name):
    key = style_name(name)
    return CLASSICAL.get(key, analyze.STYLE[key]["color"])


def method_label(name):
    return NAMES.get(style_name(name), name)


def save(fig, name):
    journal.save(fig, name)


def decorate_curve(ax):
    journal.tau_axis(ax)
    ax.set_ylim(-2, 102)
    ax.set_yticks([0, 20, 40, 60, 80, 100])


def plot_methods(ax, series, names):
    for i, name in enumerate(names):
        key = style_name(name)
        neural = key in analyze.NEURAL
        color = method_color(name)
        marks = np.unique(np.rint(np.geomspace(2, 240, 6) * (1 + (i % 4) * .18)).astype(int))
        ax.plot(
            TAUS, 100 * series[i], label=method_label(name), color=color, lw=.9,
            ls=analyze.STYLE[key]["ls"], marker=MARKERS[i],
            mfc=color if neural else "white", mew=.75, ms=3.4, markevery=marks.tolist(),
        )


def curve_grid(panels, name, ylabel_top, ylabel_bottom):
    """panels[mode][dataset] = (names, array[method, tau] in 0..1)."""
    fig, axes = plt.subplots(2, 4, figsize=(6.35, 3.55), sharex=True, sharey=True)
    fig.subplots_adjust(left=.08, right=.985, bottom=.24, top=.93, hspace=.12, wspace=.12)
    for row, mode in enumerate(("dense", "points")):
        for col, ds in enumerate(DATASETS):
            ax = axes[row, col]
            decorate_curve(ax)
            names, values = panels[mode][ds]
            plot_methods(ax, values, names)
            if row == 0:
                ax.set_title(analyze.TITLES[ds], pad=4)
    axes[0, 0].set_ylabel(ylabel_top, labelpad=2)
    axes[1, 0].set_ylabel(ylabel_bottom, labelpad=2)
    fig.text(.52, .145, r"$\tau$, исходные пиксели", ha="center")
    fig.legend(
        *axes[1, 0].get_legend_handles_labels(), loc="lower center", ncol=6, frameon=False,
        fontsize=7.0, columnspacing=.8, handlelength=1.7, handletextpad=.3, borderaxespad=0,
    )
    save(fig, name)


def heldout_panels(runs, scale):
    panels = {"dense": {}, "points": {}}
    for ds, run in runs.items():
        dense = np.array([
            metrics.curve_from_hist(run[f"{m}/{scale:g}/dense/native"].sum(0), TAUS)
            for m in analyze.DENSE
        ])
        points = np.array([
            metrics.curve_from_hist(run[f"{m}/{scale:g}/points/native"].sum(0), TAUS)
            for m in POINT_METHODS
        ])
        panels["dense"][ds] = (analyze.DENSE, dense)
        panels["points"][ds] = (POINT_METHODS, points)
    return panels


def baseline_panels():
    panels = {"dense": {}, "points": {}}
    point_names = [*analyze.DENSE, "PyrLK"]
    for ds in DATASETS:
        data = analyze.load(ds)
        dense = np.array([
            metrics.curve_from_hist(data[f"{m}/hist"][:, 0].sum(0), TAUS) for m in analyze.DENSE
        ])
        points = np.array([
            metrics.curve_from_hist(data[f"{m}/sparse_hist"].sum(0), TAUS) for m in point_names
        ])
        panels["dense"][ds] = (analyze.DENSE, dense)
        panels["points"][ds] = (point_names, points)
    return panels


def scale_figure(curves):
    fig, axes = plt.subplots(2, 4, figsize=(6.35, 3.45), sharex=True, sharey=True)
    fig.subplots_adjust(left=.08, right=.985, bottom=.24, top=.93, hspace=.16, wspace=.12)
    native = curves[(curves.tau == 1) & (curves.units == "native")]
    for row, mode in enumerate(("dense", "points")):
        names = analyze.DENSE if mode == "dense" else POINT_METHODS
        for col, ds in enumerate(DATASETS):
            ax = axes[row, col]
            block = native[(native.dataset == ds) & (native["mode"] == mode)]
            for i, name in enumerate(names):
                part = block[block.method == name].set_index("scale").loc[list(SCALES)]
                key = style_name(name)
                neural = key in analyze.NEURAL
                color = method_color(name)
                ax.plot(
                    range(4), 100 * part.c.to_numpy(), label=method_label(name), color=color,
                    lw=.95, ls=analyze.STYLE[key]["ls"], marker=MARKERS[i],
                    mfc=color if neural else "white", mew=.75, ms=3.4,
                )
            ax.set_xticks(range(4), SCALE_LABELS)
            ax.set_ylim(-2, 102)
            ax.set_yticks([0, 20, 40, 60, 80, 100])
            ax.spines[["top", "right"]].set_visible(False)
            if row == 0:
                ax.set_title(analyze.TITLES[ds], pad=4)
    axes[0, 0].set_ylabel(r"$C(1)$, %", labelpad=2)
    axes[1, 0].set_ylabel(r"$C_{\rm pts}(1)$, %", labelpad=2)
    fig.text(.52, .145, "Масштаб по каждой стороне, %", ha="center")
    fig.legend(
        *axes[1, 0].get_legend_handles_labels(), loc="lower center", ncol=6, frameon=False,
        fontsize=7.0, columnspacing=.8, handlelength=1.7, handletextpad=.3, borderaxespad=0,
    )
    save(fig, "exp_scale")


def motion_figure(scores):
    data = scores[
        (scores.condition == "clean") & (scores["mode"] == "points") & (scores.tau == .5)
        & (scores.dataset.isin(DATASETS))
    ]
    fig, axes = plt.subplots(2, 4, figsize=(6.35, 3.55), sharex=True, sharey=True)
    fig.subplots_adjust(left=.10, right=.985, bottom=.24, top=.90, hspace=.18, wspace=.12)
    x = np.arange(len(BIN_KEYS))
    for row, scale in enumerate((1.0, .5)):
        for col, ds in enumerate(DATASETS):
            ax = axes[row, col]
            if row == 0:
                ax.set_title(analyze.TITLES[ds], pad=3)
            for i, name in enumerate(POINT_METHODS):
                part = data[(data.dataset == ds) & (data.method == name) & (data.scale == scale)]
                values = part.set_index("motion").reindex(BIN_KEYS)["c"]
                key = style_name(name)
                neural = key in analyze.NEURAL
                color = method_color(name)
                ax.plot(
                    x, 100 * values.to_numpy(), label=method_label(name), color=color,
                    ls=analyze.STYLE[key]["ls"], lw=.85, marker=MARKERS[i], ms=2.8,
                    mfc=color if neural else "white", mew=.7,
                )
            ax.set_xticks(x, BIN_LABELS, rotation=55, ha="right")
            ax.set_ylim(-2, 102)
            ax.set_yticks([0, 20, 40, 60, 80, 100])
            ax.spines[["top", "right"]].set_visible(False)
            if col == 0:
                ax.set_ylabel(
                    r"$C_{\rm pts}(0{,}5)$, %" + ("\nполный размер" if scale == 1 else "\nполовинный размер"),
                    labelpad=2,
                )
    fig.text(.52, .145, "Модуль эталонного смещения, исходные пиксели", ha="center")
    fig.legend(
        *axes[1, 0].get_legend_handles_labels(), loc="lower center", ncol=6, frameon=False,
        fontsize=6.6, columnspacing=.7, handlelength=1.6, borderaxespad=0,
    )
    save(fig, "exp_motion")


def perturb_figure(scores):
    data = scores[
        (scores["mode"] == "points") & (scores.scale == .5) & (scores.tau == .5)
        & (scores.dataset.isin(DATASETS)) & (scores.motion == "all")
    ]
    fig, axes = plt.subplots(2, 4, figsize=(6.35, 3.35), sharex=True, sharey=True)
    fig.subplots_adjust(left=.08, right=.985, bottom=.20, top=.90, hspace=.16, wspace=.12)
    x = np.arange(len(POINT_METHODS))
    handles = []
    for row, condition in enumerate(("noise", "blur")):
        for col, ds in enumerate(DATASETS):
            ax = axes[row, col]
            block = data[(data.dataset == ds) & (data.condition == condition)]
            values = [
                float(block.loc[block.method == name, "delta_pp"].iloc[0]) for name in POINT_METHODS
            ]
            colors = [method_color(name) for name in POINT_METHODS]
            bars = ax.bar(x, values, color=colors, width=.78, edgecolor="black", linewidth=.25)
            if not handles:
                handles = list(bars)
            ax.axhline(0, color=".35", lw=.6)
            ax.set_ylim(-7.2, 1.4)
            ax.set_xticks([])
            ax.spines[["top", "right"]].set_visible(False)
            if row == 0:
                ax.set_title(analyze.TITLES[ds], pad=3)
            if col == 0:
                ax.set_ylabel("Шум, п. п." if condition == "noise" else "Размытие, п. п.")
    fig.legend(
        handles, [method_label(name) for name in POINT_METHODS], loc="lower center", ncol=6,
        frameon=False, fontsize=7.0, columnspacing=.8, handlelength=1.2, handletextpad=.3, borderaxespad=0,
    )
    save(fig, "exp_perturb")


def pct(value, digits=1):
    return f"{100 * value:.{digits}f}".replace(".", "{,}")


def write_baseline_table(summary):
    lines = [
        r"\begin{tabular}{l" + "rr" * len(DATASETS) + "}",
        r"\toprule",
        "Алгоритм & " + " & ".join(rf"\multicolumn{{2}}{{c}}{{{analyze.TITLES[ds]}}}" for ds in DATASETS) + r" \\",
        " & " + " & ".join([r"$\bar e$ & $C(1)$"] * len(DATASETS)) + r" \\",
        r"\midrule",
    ]
    best_epe = {ds: round(float(summary.loc[summary.dataset == ds, "mean_epe"].min()), 2) for ds in DATASETS}
    best_c = {ds: round(100 * float(summary.loc[summary.dataset == ds, "C1"].max()), 1) for ds in DATASETS}
    for method in analyze.DENSE:
        cells = [analyze.TEX_NAMES.get(method, method)]
        for ds in DATASETS:
            row = summary[(summary.dataset == ds) & (summary.method == method)].iloc[0]
            epe = f"{row.mean_epe:.2f}".replace(".", "{,}")
            share = pct(row.C1)
            if round(float(row.mean_epe), 2) == best_epe[ds]:
                epe = rf"\textbf{{{epe}}}"
            if round(100 * float(row.C1), 1) == best_c[ds]:
                share = rf"\textbf{{{share}}}"
            cells.extend([epe, share])
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (analyze.TAB / "exp_baseline.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_heldout_table(curves):
    native = curves[(curves.scale == 1) & (curves.tau == 1) & (curves.units == "native")]
    lines = [
        r"\begin{tabular}{l" + "rr" * len(DATASETS) + "}",
        r"\toprule",
        "Метод & " + " & ".join(rf"\multicolumn{{2}}{{c}}{{{analyze.TITLES[ds]}}}" for ds in DATASETS) + r" \\",
        " & " + " & ".join([r"$C(1)$ & $C_{\mathrm{pts}}(1)$"] * len(DATASETS)) + r" \\",
        r"\midrule",
    ]
    for method in POINT_METHODS:
        cells = [method_label(method).replace("Farnebäck", r"Farneb\"ack")]
        for ds in DATASETS:
            for mode in ("dense", "points"):
                part = native[(native.dataset == ds) & (native.method == method) & (native["mode"] == mode)]
                cells.append("--" if part.empty else pct(float(part.c.iloc[0])))
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (analyze.TAB / "exp_heldout.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_tracking_table():
    source = (analyze.TAB / "tracking_journal.tex").read_text(encoding="utf-8")
    rows = []
    for line in source.splitlines():
        if "&" not in line or line.startswith("Алгоритм"):
            continue
        cells = [c.strip() for c in line.rstrip("\\").split("&")]
        if len(cells) < 7:
            continue
        share = cells[1].replace("{,}", ".")
        cells[1] = pct(float(share)) if share not in ("--",) else "--"
        rows.append(cells)
    lines = [
        r"\begin{tabular}{lrrrrrr}",
        r"\toprule",
        r"Алгоритм & $C_{\rm pts}(1)$, \% & $E_{10}$ & $R$, \% & $S_{90}$ & "
        r"$t_{95}$, $640\times480$ & $t_{95}$, $752\times480$ \\",
        r"\midrule",
    ]
    for cells in rows:
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (analyze.TAB / "exp_tracking.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    runs = {ds: load_runs(ds) for ds in DATASETS}
    curves = pd.read_csv(RES / "resolution_curves.csv")
    scores = pd.read_csv(RES / "motion_accuracy.csv")
    overall = pd.read_csv(RES / "second_frame.csv")
    summary = pd.read_csv(RES / "summary.csv")
    with plt.rc_context(journal.PRINT_STYLE):
        with plt.rc_context({"font.size": 8, "axes.titlesize": 8.5, "xtick.labelsize": 7, "ytick.labelsize": 7}):
            curve_grid(baseline_panels(), "exp_curves_base", r"$C(\tau)$, %", r"$C_{\rm pts}(\tau)$, %")
            curve_grid(heldout_panels(runs, 1), "exp_curves_native", r"$C(\tau)$, %", r"$C_{\rm pts}(\tau)$, %")
            curve_grid(heldout_panels(runs, .375), "exp_curves_small", r"$C(\tau)$, %", r"$C_{\rm pts}(\tau)$, %")
            scale_figure(curves)
            motion_figure(scores)
        with plt.rc_context({"font.size": 8, "axes.titlesize": 8.5, "xtick.labelsize": 6, "ytick.labelsize": 7}):
            perturb_figure(overall)
    write_baseline_table(summary[summary.method.isin(analyze.DENSE)])
    write_heldout_table(curves)
    write_tracking_table()


if __name__ == "__main__":
    main()
