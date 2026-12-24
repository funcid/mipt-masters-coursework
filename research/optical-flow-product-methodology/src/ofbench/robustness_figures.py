"""Print figures and full numerical panels from the matched robustness CSVs."""

import numpy as np
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import TwoSlopeNorm

from ofbench import analyze, journal_figures, robustness as exp
from ofbench.resolution_report import plt
from ofbench.robustness_report import BINS, DIS, RES, ROSTERS, SEA

TITLES = {**analyze.TITLES, "chairs_val": "FlyingChairs"}
LABELS = ["<1", "1–2", "2–5", "5–10", "10–20", "20–40", "≥40"]
NAMES = {"Farneback": "Farnebäck", "PyrLK-default": "PyrLK"}
MODES = {"dense": "Все размеченные пиксели", "points": "Общие ключевые точки"}
CONDITIONS = {"clean": "Без искажений", "noise": "Шум", "blur": "Размытие"}


def save(fig, name):
    for ext in ("pdf", "png"):
        fig.savefig(analyze.FIG / f"{name}.{ext}", dpi=200, pad_inches=.04,
                    metadata={"CreationDate": None} if ext == "pdf" else {})
    plt.close(fig)


def leader_table(scores):
    best = scores[(scores.condition == "clean") & (scores.tau == .5) &
                  (scores["mode"] == "points") & (scores["rank"] == 1)]
    lines = [r"\begin{tabular}{lcccc}\toprule",
             r" & \multicolumn{2}{c}{Полный размер} & \multicolumn{2}{c}{Половинный размер} \\",
             r"Набор & $d<1$ & $d\geq 5$ & $d<1$ & $d\geq 5$ \\\midrule"]
    for ds in exp.DATASETS:
        cells = [TITLES[ds]]
        for scale in exp.SCALES:
            for label in ("0-1", "5+"):
                part = best[(best.dataset == ds) & (best.scale == scale) & (best.motion == label)]
                if part.empty:
                    cells.append("--")
                    continue
                names = "/".join(NAMES.get(m, m) for m in part.method)
                value = f"{100 * part.c.iloc[0]:.1f}".replace(".", "{,}")
                cells.append(rf"{names} ({value})")
        lines.append(" & ".join(cells) + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (analyze.TAB / "motion_leaders.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def motion_plot(hist, scores):
    fig, axes = plt.subplots(2, 5, figsize=(9, 4.2), sharex=True, sharey="row",
                             gridspec_kw={"height_ratios": [1, 1.55]})
    fig.subplots_adjust(left=.07, right=.99, bottom=.32, top=.92, hspace=.13, wspace=.09)
    x = np.arange(len(BINS))
    data = scores[(scores.condition == "clean") & (scores["mode"] == "points") & (scores.tau == .5)]
    for i, ds in enumerate(exp.DATASETS):
        top, bottom = axes[:, i]
        top.set_title(TITLES[ds], fontsize=10)
        counts = hist[(hist.dataset == ds) & (hist["mode"] == "points")].set_index("motion").loc[BINS]
        top.bar(x, 100 * counts.share, color="#7894a9", width=.83)
        for name, color, marker in [(DIS, "#693BA8", "s"), (SEA, "#AD301C", "o")]:
            for scale, style in [(1., "--"), (.5, "-")]:
                selected = data[(data.dataset == ds) & (data.method == name) & (data.scale == scale)]
                values = selected.set_index("motion").loc[BINS, "c"]
                bottom.plot(x, 100 * values, color=color, marker=marker, markersize=3.6,
                            ls=style, lw=1.4, mfc="white" if scale == 1 else color,
                            label=f"{name}, {scale:.0%}")
        for ax in (top, bottom):
            ax.spines[["top", "right"]].set_visible(False)
            ax.grid(False, axis="x")
            ax.set_axisbelow(True)
            ax.tick_params(length=2, pad=2)
        bottom.set_xticks(x, LABELS, rotation=55, ha="right")
        bottom.set_ylim(-2, 102)
        bottom.set_yticks([0, 25, 50, 75, 100])
    axes[0, 0].set_ylabel("Частота, %")
    axes[1, 0].set_ylabel("Попадания, %")
    fig.text(.53, .127, "Модуль эталонного смещения, исходные пиксели", ha="center")
    fig.legend(*axes[1, 0].get_legend_handles_labels(), loc="lower center", ncol=4, frameon=False)
    save(fig, "motion_bins")


def matrix(ax, frame, *, delta=False):
    values = frame.to_numpy()
    if delta:
        palette = plt.get_cmap("RdBu")
        norm = TwoSlopeNorm(vmin=-30, vcenter=0, vmax=30)
    else:
        palette = plt.get_cmap("Blues")
        norm = plt.Normalize(0, 100)
    ax.imshow(values, cmap=palette, norm=norm, aspect="auto", interpolation="nearest")
    for (i, j), val in np.ndenumerate(values):
        if np.isfinite(val):
            r, g, b, _ = palette(norm(val))
            ink = "white" if .299 * r + .587 * g + .114 * b < .51 else "#17202a"
            label = f"{val:+.1f}" if delta else f"{val:.1f}"
        else:
            label, ink = "—", "black"
        ax.text(j, i, label.replace(".", ",").replace("-", "−"), ha="center", va="center",
                fontsize=8, color=ink)
    ax.set_yticks(range(len(frame)), [NAMES.get(m, m) for m in frame.index])
    ax.set_xticks(range(len(frame.columns)), frame.columns)
    ax.xaxis.tick_top()
    ax.tick_params(length=0)
    ax.grid(False)
    ax.spines[:].set_visible(False)


def perturbation_plot(scores):
    data = scores[(scores["mode"] == "points") & (scores.scale == .5) & (scores.tau == .5)]
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 2.95), sharey=True)
    fig.subplots_adjust(left=.14, right=.99, bottom=.01, top=.79, wspace=.06)
    for ax, cond in zip(axes, ("noise", "blur")):
        vals = data[data.condition == cond].pivot(index="method", columns="dataset", values="delta_pp")
        vals = vals.loc[ROSTERS["points"], list(exp.DATASETS)]
        vals.columns = ["S. clean", "S. final", "KITTI", "TartanAir", "Chairs"]
        matrix(ax, vals, delta=True)
        ax.set_title(CONDITIONS[cond], pad=6)
    save(fig, "second_frame")


def detailed_panels(hist, scores, overall):
    with PdfPages(analyze.FIG / "motion_details.pdf", metadata={"CreationDate": None}) as pdf:
        for ds in exp.DATASETS:
            for mode, names in ROSTERS.items():
                pick = (scores.dataset == ds) & (scores["mode"] == mode) & (scores.tau == .5)
                selected = scores[pick & (scores.condition == "clean")]
                all_rows = overall[(overall.dataset == ds) & (overall["mode"] == mode) & (overall.tau == .5)]
                pop = hist[(hist.dataset == ds) & (hist["mode"] == mode)].set_index("motion").loc[BINS]
                fig, axes = plt.subplots(2, 2, figsize=(10, 7.6), sharey=True,
                                         gridspec_kw={"width_ratios": [7, 5]})
                fig.subplots_adjust(left=.13, right=.985, bottom=.08, top=.815, wspace=.07, hspace=.34)
                fig.suptitle(f"{TITLES[ds]}  ·  {MODES[mode]}  ·  допуск 0,5 исходного пикселя", fontsize=13)
                fig.text(.5, .92, "Доля наблюдений по интервалам смещения: " +
                         "    ".join(f"{label}: {100 * v:.2f}%".replace(".", ",")
                                     for label, v in zip(LABELS, pop.share)), ha="center")
                for row, scale in enumerate(exp.SCALES):
                    sub = selected[selected.scale == scale].pivot(index="method", columns="motion", values="c")
                    vals = 100 * sub.loc[names, BINS]
                    vals.columns = LABELS
                    matrix(axes[row, 0], vals)
                    axes[row, 0].set_title(f"{scale:.0%}  ·  Попадания по величине сдвига, %", pad=5)
                    sub = all_rows[all_rows.scale == scale].pivot(index="method", columns="condition", values="c")
                    sub = 100 * sub.loc[names, list(CONDITIONS)]
                    sub.columns = ["Исх.", "Шум", "Размытие"]
                    matrix(axes[row, 1], sub)
                    axes[row, 1].set_title(f"{scale:.0%}  ·  Все сдвиги, %", pad=5)
                fig.text(.5, .025, "Интервалы слева включают нижнюю границу. Прочерк — нет наблюдений. "
                         "Искажения применялись раздельно ко второму кадру.", ha="center", fontsize=8)
                pdf.savefig(fig)
                plt.close(fig)


def main():
    hist = pd.read_csv(RES / "motion_histogram.csv")
    scores = pd.read_csv(RES / "motion_accuracy.csv")
    overall = pd.read_csv(RES / "second_frame.csv")
    leader_table(scores)
    with plt.rc_context(journal_figures.PRINT_STYLE):
        motion_plot(hist, scores)
        perturbation_plot(overall)
        detailed_panels(hist, scores, overall)


if __name__ == "__main__":
    main()
