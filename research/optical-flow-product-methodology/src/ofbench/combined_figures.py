"""Full colour panels and paired subpixel comparisons for the standalone paper."""

import numpy as np
import pandas as pd

from ofbench import analyze, journal_figures as journal, metrics
from ofbench.resolution import pair_group
from ofbench.resolution_report import DATASETS, RES, SCALES, load_runs, plt, save_fig

CLASSICAL = {
    "Farneback": "#87512D", "DIS-ultrafast": "#D77B00", "DIS-fast": "#008C95",
    "DIS-medium": "#6C44AE", "PyrLK-default": "#B22E78", "Basalt-SE2": "#00634D",
}
NAMES = {"Farneback": "Farnebäck", "PyrLK-default": "PyrLK"}
SCALE_STYLE = {
    1.: ("#333333", ":", "D", "100 %"),
    .75: ("#008578", "--", "o", "75 %"),
    .5: ("#174F9A", "-", "s", "50 %"),
    .375: ("#D34B16", "-.", "^", "37,5 %"),
}
TAUS = journal.TAUS
DIS, SEA = "DIS-medium", "SEA-RAFT-M"


def overview(runs, methods):
    fig, axes = plt.subplots(2, 4, figsize=(6.35, 3.75), sharex=True, sharey=True)
    fig.subplots_adjust(left=.077, right=.984, bottom=.235, top=.935, hspace=.10, wspace=.12)
    markers = ["o", "v", "^", "s", "D", "P", "*", "X", "h", "d", "p"]
    for row, (mode, names) in enumerate((("dense", analyze.DENSE), ("points", methods))):
        lines = journal.curves(runs, names, mode, 1)
        for col, ds in enumerate(runs):
            ax = axes[row, col]
            journal.tau_axis(ax)
            ax.set_ylim(-.01, 1.025)
            ax.set_yticks(np.arange(6) / 5, ["0", "0,2", "0,4", "0,6", "0,8", "1"])
            for i, (name, line) in enumerate(zip(names, lines)):
                neural = name in analyze.NEURAL
                color = CLASSICAL.get(name, analyze.STYLE[name]["color"])
                marks = np.unique(np.rint(np.geomspace(2, 240, 6) * (1 + (i % 4) * .18)).astype(int))
                ax.plot(TAUS, line[col], label=NAMES.get(name, name), color=color, lw=.85,
                        ls=analyze.STYLE[name]["ls"], marker=markers[i],
                        mfc=color if neural else "white", mew=.75, ms=3.6, markevery=marks.tolist())
            if row == 0:
                ax.set_title(analyze.TITLES[ds], pad=4)
    axes[0, 0].set_ylabel(r"$C(\tau)$", labelpad=2)
    axes[1, 0].set_ylabel(r"$C_{\rm pts}(\tau)$", labelpad=2)
    fig.text(.52, .145, r"$\tau$, пикс.", ha="center")
    fig.legend(*axes[1, 0].get_legend_handles_labels(), loc="lower center", ncol=6, frameon=False,
               fontsize=7.2, columnspacing=.85, handlelength=1.8, handletextpad=.35, borderaxespad=0)
    journal.save(fig, "journal_curves_full")


def method_deltas(runs, methods):
    _, medians = journal.delta_curves(runs, methods)
    base = journal.curves(runs, methods, "points", 1)
    fig, axes = plt.subplots(3, 4, figsize=(6.35, 3.95), sharex=True, sharey=True)
    fig.subplots_adjust(left=.09, right=.984, bottom=.185, top=.94, hspace=.39, wspace=.12)
    for scale in SCALES[1:]:
        color, style, mark, label = SCALE_STYLE[scale]
        diff = 100 * (journal.curves(runs, methods, "points", scale) - base)
        lines = [*np.median(diff, axis=1), medians["dense", scale]]
        for ax, name, line in zip(axes.flat, [*methods, "dense"], lines):
            ax.plot(TAUS, line, color=color, ls=style, lw=1, label=label,
                    marker=mark, markevery=[1, 5, 19, 59, 199], mew=.7, ms=3,
                    mfc=color if name in analyze.NEURAL else "white")
    for ax, name in zip(axes.flat, [*methods, "dense"]):
        journal.tau_axis(ax)
        ax.set_title("Всё поле" if name == "dense" else NAMES.get(name, name), pad=2)
        ax.set_ylim(-39, 5)
        ax.set_yticks([-30, -20, -10, 0])
        ax.axhline(0, lw=.6, color=".4")
    fig.text(.015, .55, "Изменение доли, п. п.", rotation=90, va="center")
    fig.text(.52, .089, r"$\tau$, исходные пиксели", ha="center")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=3,
               frameon=False, borderaxespad=0)
    journal.save(fig, "journal_delta_full")


def scale_lines(df, mode, names):
    """Keep the original two-unit line view alongside the fixed-tolerance matrices."""
    fig, axes = plt.subplots(2, 4, figsize=(10.1, 5.7), sharex=True, sharey=True)
    fig.subplots_adjust(left=.092, right=.99, bottom=.23, top=.93, hspace=.15, wspace=.14)
    data = df[(df.tau == 1) & (df["mode"] == mode)]
    for row, unit in enumerate(("native", "working")):
        for col, ds in enumerate(DATASETS):
            ax = axes[row, col]
            block = data[(data.dataset == ds) & (data.units == unit)]
            for name in names:
                part = block[block.method == name].sort_values("scale", ascending=False)
                ax.plot(part.scale * 100, part.delta_native_baseline * 100, label=name,
                        lw=1.4 if name in analyze.NEURAL else 1.2, ms=3.5, **analyze.STYLE[name])
            ax.axhline(0, color=".5", ls=":", lw=.8)
            ax.set_xlim(103, 34)
            ax.set_xticks([s * 100 for s in SCALES], ["100", "75", "50", "37,5"])
            if row == 0:
                ax.set_title(analyze.TITLES[ds])
            else:
                ax.set_xlabel("Масштаб, %")
    metric = r"$\Delta C(1)$" if mode == "dense" else r"$\Delta C_{\rm pts}(1)$"
    axes[0, 0].set_ylabel(f"{metric}, п. п.\nИсходные пиксели")
    axes[1, 0].set_ylabel(f"{metric}, п. п.\nРабочие пиксели")
    save_fig(fig, f"resolution_{mode}_lines", *axes[0, 0].get_legend_handles_labels())


def subpixel(runs, methods):
    """Rank all methods; use a fixed comparator, not a winner selected at each tau."""
    rows = []
    n = round(1 / metrics.BIN_WIDTH)
    half = round(.5 / metrics.BIN_WIDTH)
    for mode, names in (("dense", analyze.DENSE), ("points", methods)):
        for scale in SCALES:
            curves = journal.curves(runs, names, mode, scale)[:, :, :n]
            for i, (ds, run) in enumerate(runs.items()):
                a, b = (run[f"{m}/{scale:g}/{mode}/native"] for m in (DIS, SEA))
                counts = a.sum(1)
                if not np.array_equal(counts, b.sum(1)):
                    raise ValueError("Paired comparison requires identical denominators")
                delta = a[:, :half].sum(1) - b[:, :half].sum(1)
                lo, hi = metrics.fraction_interval(delta, counts, [pair_group(p) for p in run["pair"]])
                for j, tau in enumerate(TAUS[:n]):
                    scores = curves[:, i, j]
                    dis, sea = scores[names.index(DIS)], scores[names.index(SEA)]
                    leaders = [name for name, score in zip(names, scores) if score == scores.max()]
                    rows.append(dict(dataset=ds, mode=mode, scale=scale, tau=tau, leader=";".join(leaders),
                                     dis=dis, sea=sea, gap_pp=100 * (dis - sea),
                                     lo_pp=100 * lo if j == half - 1 else None,
                                     hi_pp=100 * hi if j == half - 1 else None))
    return pd.DataFrame(rows)


def gap_plot(df):
    fig, axes = plt.subplots(2, 2, figsize=(6.35, 4.55), sharex=True, sharey=True)
    fig.subplots_adjust(left=.105, right=.98, top=.935, bottom=.2, hspace=.31, wspace=.1)
    for ax, ds in zip(axes.flat, DATASETS):
        ax.set_title(analyze.TITLES[ds], pad=3)
        ax.axhline(0, color=".25", lw=.9)
        ax.axvline(.5, color=".45", lw=.7, ls=":")
        for scale, (color, ls, mark, label) in SCALE_STYLE.items():
            part = df[(df.dataset == ds) & (df["mode"] == "points") & (df.scale == scale)]
            ax.plot(part.tau, part.gap_pp, color=color, lw=1.45, ls=ls, marker=mark,
                    ms=3.6, markevery=[1, 4, 9, 14, 19], mfc="white", label=label)
        ax.set_xlim(.035, 1.02)
        ax.set_xticks([.05, .25, .5, .75, 1], ["0,05", "0,25", "0,5", "0,75", "1"])
        ax.set_yticks([-10, 0, 10, 20, 30])
        ax.spines[["top", "right"]].set_visible(False)
    fig.text(.015, .565, "DIS-medium − SEA-RAFT-M, п. п.", rotation=90, va="center")
    fig.text(.54, .09, r"Допуск $\tau$, исходные пиксели", ha="center")
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=4, frameon=False)
    journal.save(fig, "subpixel_gap")


def gap_table(df):
    lines = [r"\begin{tabular}{lrrrrrr}\toprule",
             r" & \multicolumn{3}{c}{Масштаб 50\,\%} & \multicolumn{3}{c}{Масштаб 37{,}5\,\%} \\",
             r"Набор & DIS & SEA & Разность [95\,\%] & DIS & SEA & Разность [95\,\%] \\\midrule"]
    data = df[df.tau == .5].set_index(["mode", "dataset", "scale"])
    for mode, title in (("dense", "Все размеченные пиксели"), ("points", "Общие ключевые точки")):
        lines.append(r"\multicolumn{7}{c}{" + title + r"} \\")
        for ds in DATASETS:
            cells = [analyze.TITLES[ds]]
            for s in (.5, .375):
                row = data.loc[mode, ds, s]
                cells.extend([f"{100 * row.dis:.1f}", f"{100 * row.sea:.1f}",
                              rf"${row.gap_pp:+.2f}\;[{row.lo_pp:.2f};\,{row.hi_pp:.2f}]$"])
            lines.append(" & ".join(cells).replace(".", "{,}") + r" \\")
        lines.append(r"\midrule")
    lines[-1] = r"\bottomrule"
    (analyze.TAB / "subpixel.tex").write_text("\n".join(lines) + "\n\\end{tabular}\n", encoding="utf-8")


def main():
    runs = {ds: load_runs(ds) for ds in DATASETS}
    methods = journal.methods_for(runs)
    df = subpixel(runs, methods)
    df.to_csv(RES / "subpixel.csv", index=False, float_format="%.9g")
    gap_table(df)
    with plt.rc_context(journal.PRINT_STYLE):
        gap_plot(df)
        with plt.rc_context({"font.size": 8, "axes.titlesize": 8.5, "xtick.labelsize": 7, "ytick.labelsize": 7}):
            overview(runs, methods)
            method_deltas(runs, methods)
    scales = pd.read_csv(RES / "resolution_curves.csv")
    scale_lines(scales, "dense", analyze.DENSE)
    scale_lines(scales, "points", methods)


if __name__ == "__main__":
    main()
