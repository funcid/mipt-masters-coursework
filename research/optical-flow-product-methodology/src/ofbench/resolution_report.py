"""Rebuild paired-resolution CSVs and paper figures from the held-out sweep."""

import json
from ast import literal_eval

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from ofbench import analyze, evidence, metrics
from ofbench.resolution import DATASETS, RES, SCALES, pair_group

TAUS = (0.5, 1, 3)
# Same roster and styles as the full-bench report; PyrLK-tuned omitted when identical to default.
PALETTES = dict(analyze.STYLE)
METHOD_ORDER = (
    *analyze.DENSE,
    "PyrLK-default",
    "PyrLK-tuned",
    "Basalt-SE2",
)
assert list(DATASETS) == analyze.REPORT_DATASETS


def load_runs(dataset):
    results = {}
    manifest = pd.read_csv(RES / "resolution_manifest_dense.csv", dtype={"pair": str, "group": str})
    sparse_manifest = pd.read_csv(RES / "resolution_manifest_sparse.csv", dtype={"pair": str, "group": str})
    if not manifest.equals(sparse_manifest):
        raise ValueError("Dense and sparse jobs used different calibration/test manifests")
    expected = manifest.loc[(manifest.dataset == dataset) & (manifest.split == "test"), "pair"]
    for family in ("dense", "sparse"):
        with np.load(RES / "raw" / f"resolution_{dataset}_{family}.npz") as run:
            if not np.array_equal(run["pair"], expected.to_numpy()):
                raise ValueError(f"{dataset}/{family}: unexpected pair order or split")
            for key, value in run.items():
                if key in results and not np.array_equal(value, results[key]):
                    raise ValueError(f"{dataset}/{family}: dense and sparse pair IDs or shapes differ")
                results[key] = value
    for mode in ("dense", "points"):
        counts = [v.sum(1) for k, v in results.items() if k.endswith(f"/{mode}/native")]
        if not all(np.array_equal(counts[0], count) for count in counts[1:]):
            raise ValueError(f"{dataset}/{mode}: denominator changes with scale or method")
    return results


def csv_rows(dataset, results):
    groups = [pair_group(p) for p in results["pair"]]
    sizes = results["native_wh"]
    for key, counts in sorted(results.items()):
        bits = key.split("/")
        if len(bits) != 4 or bits[-1] == "missing":
            continue
        method, scale, mode, unit = bits
        baseline = results[f"{method}/1/{mode}/native"]
        missing = results[f"{method}/{scale}/{mode}/missing"]
        denom = baseline.sum(1)
        scaled_wh = np.unique(np.rint(sizes * float(scale)).astype(int), axis=0)
        lo_wh, hi_wh = scaled_wh.min(0).tolist(), scaled_wh.max(0).tolist()
        for tau in TAUS:
            i = round(tau / metrics.BIN_WIDTH)
            won = counts[:, :i].sum(1)
            delta = won - baseline[:, :i].sum(1)
            lo, hi = metrics.fraction_interval(delta, denom, groups)
            yield dict(dataset=dataset, method=method, mode=mode, scale=float(scale), units=unit, tau=tau,
                       pairs=len(groups), groups=len(set(groups)), n=int(denom.sum()),
                       width_min=lo_wh[0], width_max=hi_wh[0], height_min=lo_wh[1], height_max=hi_wh[1],
                       c=won.sum() / denom.sum(), missing=missing.sum() / denom.sum(),
                       delta_native_baseline=delta.sum() / denom.sum(), lo=lo, hi=hi)


def save_fig(fig, name, handles, labels):
    # Classical first (open/gray), then neural (filled/color) — same order as METHOD_ORDER.
    fig.legend(handles, labels, loc="lower center", ncol=6, frameon=False, bbox_to_anchor=(0.5, 0.008),
               fontsize=7)
    for ext in ("pdf", "png"):
        fig.savefig(analyze.FIG / f"{name}.{ext}")
    plt.close(fig)


def _num(v, nd=3):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "--"
    return f"{v:.{nd}f}".replace(".", "{,}")


def write_heldout_tables(df, duplicate_lk):
    tab = analyze.TAB
    tab.mkdir(parents=True, exist_ok=True)
    evidence.heldout_ranks(df).to_csv(RES / "heldout_ranks.csv", index=False)
    native = df[(df.units == "native") & (df.scale == 1) & (df.tau == 1)]
    methods = [m for m in METHOD_ORDER if m in set(native.method)
               and not (duplicate_lk and m == "PyrLK-tuned")]
    # Points table: all algorithms that appear in the held-out sweep.
    lines = []
    for m in methods:
        cells = [analyze.TEX_NAMES.get(m, m)]
        for ds in DATASETS:
            for mode in ("dense", "points"):
                part = native[(native.dataset == ds) & (native.method == m) & (native["mode"] == mode)]
                cells.append(_num(float(part.c.iloc[0]), 3) if not part.empty else "--")
        lines.append(" & ".join(cells) + r" \\")
    head = " & ".join(f"\\multicolumn{{2}}{{c}}{{{analyze.TITLES[ds]}}}" for ds in DATASETS)
    sub = " & ".join([r"$C(1)$ & $C_{\mathrm{pts}}(1)$"] * len(DATASETS))
    (tab / "heldout_c1.tex").write_text(
        f"\\begin{{tabular}}{{l{'r' * (2 * len(DATASETS))}}}\n\\toprule\nМетод & {head} \\\\\n"
        f" & {sub} \\\\\n\\midrule\n" + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n",
        encoding="utf-8")

    # Downscale degradation at 50% in native pixels for all methods.
    half = df[(df.units == "native") & (df.scale == 0.5) & (df.tau == 1)]
    d_lines = []
    for m in methods:
        cells = [analyze.TEX_NAMES.get(m, m)]
        for ds in DATASETS:
            for mode in ("dense", "points"):
                part = half[(half.dataset == ds) & (half.method == m) & (half["mode"] == mode)]
                if part.empty:
                    cells.append("--")
                else:
                    value = _num(100 * float(part.delta_native_baseline.iloc[0]), 1)
                    cells.append(f"${value}$")
        d_lines.append(" & ".join(cells) + r" \\")
    d_head = " & ".join(f"\\multicolumn{{2}}{{c}}{{{analyze.TITLES[ds]}}}" for ds in DATASETS)
    d_sub = " & ".join([r"поле & точки"] * len(DATASETS))
    (tab / "downscale50.tex").write_text(
        f"\\begin{{tabular}}{{l{'r' * (2 * len(DATASETS))}}}\n\\toprule\n"
        f"Метод & {d_head} \\\\\n & {d_sub} \\\\\n\\midrule\n"
        + "\n".join(d_lines) + "\n\\bottomrule\n\\end{tabular}\n",
        encoding="utf-8")
    write_scale_examples(df)


def write_scale_examples(df):
    """Report levels first; the last column is a matched contrast, not a level."""
    fixed = df[(df.units == "native") & (df.tau == 1)].set_index(["dataset", "mode", "method", "scale"])
    rows = [r"\begin{tabular}{llrrrrc}\toprule",
            r"Набор & Метод & 100\,\% & 75\,\% & 50\,\% & 37{,}5\,\% & Изменение при 50\,\% \\",
            r"\midrule"]
    for mode, title, examples in (
        ("dense", "Все размеченные пиксели", [("sintel_clean", "DIS-medium"), ("sintel_clean", "RAFT-large"),
                                             ("kitti15", "SEA-RAFT-M"), ("kitti15", "DIS-medium")]),
        ("points", "Общие ключевые точки", [("kitti15", "PyrLK-default"), ("kitti15", "Basalt-SE2")]),
    ):
        rows.append(r"\multicolumn{7}{c}{" + title + r"} \\")
        for ds, method in examples:
            series = [fixed.loc[(ds, mode, method, scale)] for scale in SCALES]
            half = series[SCALES.index(.5)]
            levels = [_num(100 * row.c, 1) for row in series]
            change, lo, hi = (_num(100 * v, 1) for v in (half.delta_native_baseline, half.lo, half.hi))
            cells = [analyze.TITLES[ds], method, *levels, rf"${change}\;[{lo};\,{hi}]$"]
            rows.append(" & ".join(cells) + r" \\")
        rows.append(r"\midrule")
    rows[-1] = r"\bottomrule"
    (analyze.TAB / "scale_examples.tex").write_text("\n".join(rows) + "\n\\end{tabular}\n", encoding="utf-8")


def draw_curves(runs, duplicate_lk):
    fig, axes = plt.subplots(2, 4, figsize=(10.1, 5.7), sharex=True, sharey=True)
    fig.subplots_adjust(left=0.075, right=0.99, bottom=0.23, top=0.93, hspace=0.13, wspace=0.12)
    taus = analyze.PLOT_TAUS
    marks = analyze.curve_marks(taus)
    for row, mode in enumerate(("dense", "points")):
        for col, (dataset, results) in enumerate(runs.items()):
            ax = axes[row, col]
            for method in METHOD_ORDER:
                counts = results.get(f"{method}/1/{mode}/native")
                if counts is None or (duplicate_lk and method == "PyrLK-tuned"):
                    continue
                st = dict(PALETTES[method])
                st.update(lw=1.45 if method in analyze.NEURAL else 1.25, ms=3.5, markevery=marks)
                ax.plot(taus, metrics.curve_from_hist(counts.sum(0), taus), label=method, **st)
            analyze.apply_tau_axis(ax)
            ax.set_ylim(0, 1.03)
            if row == 0:
                ax.set_title(analyze.TITLES[dataset])
            else:
                ax.set_xlabel(r"$\tau$, пикс.")
    axes[0, 0].set_ylabel(r"$C(\tau)$: пиксели")
    axes[1, 0].set_ylabel(r"$C_{\rm pts}(\tau)$: точки")
    save_fig(fig, "curves_heldout", *axes[1, 0].get_legend_handles_labels())


def draw_resolution(df, mode, duplicate_lk):
    fixed = df[(df.tau == 1) & (df.units == "native") & (df["mode"] == mode)]
    names = [m for m in METHOD_ORDER if m in set(fixed.method) and not (duplicate_lk and m == "PyrLK-tuned")]
    fig, axes = plt.subplots(1, len(DATASETS), figsize=(8.3, .25 * len(names) + .6), sharey=True)
    fig.subplots_adjust(left=.15, right=.99, bottom=.02, top=.81, wspace=.08)
    for ax, dataset in zip(axes, DATASETS):
        values = fixed[fixed.dataset == dataset].pivot(index="method", columns="scale", values="c")
        matrix = values.loc[names, list(SCALES)].to_numpy() * 100
        ax.imshow(matrix, vmin=0, vmax=100, cmap="Blues", aspect="auto", interpolation="nearest")
        for (i, j), value in np.ndenumerate(matrix):
            ax.text(j, i, f"{value:.1f}".replace(".", ","), ha="center", va="center",
                    color="white" if value >= 65 else "black", fontsize=9)
        ax.set_title(analyze.TITLES[dataset], fontsize=10, pad=6)
        ax.set_xticks(range(4), ["100", "75", "50", "37,5"])
        ax.xaxis.tick_top()
        ax.set_yticks(range(len(names)), names)
        ax.tick_params(length=0)
        ax.grid(False)
        ax.spines[:].set_visible(False)
    for ext in ("pdf", "png"):
        fig.savefig(analyze.FIG / f"resolution_{mode}.{ext}", metadata={"CreationDate": None} if ext == "pdf" else {})
    plt.close(fig)


def draw_scale_curves(runs, duplicate_lk):
    styles = [("0.12", "-"), ("#3568a2", "--"), ("#cb671d", "-."), ("#8341a8", ":")]
    taus = analyze.PLOT_TAUS
    with PdfPages(analyze.FIG / "resolution_cdf.pdf", metadata={"CreationDate": None}) as pdf:
        for dataset, results in runs.items():
            for mode in ("dense", "points"):
                names = [m for m in METHOD_ORDER if f"{m}/1/{mode}/native" in results
                         and not (m == "PyrLK-tuned" and duplicate_lk)]
                fig, axes = plt.subplots(3, 4, figsize=(10.2, 6.8), sharex=True, sharey=True)
                fig.subplots_adjust(left=0.075, right=0.98, bottom=0.13, top=0.88, hspace=0.43, wspace=0.13)
                label = "все валидные пиксели" if mode == "dense" else "общие точки Ши–Томаси"
                fig.suptitle(f"{analyze.TITLES[dataset]} — {label}")
                for ax, method in zip(axes.flat, names):
                    for scale, (color, ls) in zip(SCALES, styles):
                        counts = results[f"{method}/{scale:g}/{mode}/native"].sum(0)
                        ax.plot(taus, metrics.curve_from_hist(counts, taus), color=color, ls=ls, label=f"{scale:.1%}")
                    analyze.apply_tau_axis(ax)
                    ax.set_ylim(0, 1.03)
                    ax.set_title(method)
                    ax.tick_params(labelbottom=True, labelsize=8)
                for ax in list(axes.flat)[len(names):]:
                    ax.set_visible(False)
                fig.supxlabel(r"$\tau$, исходные пиксели", y=0.08)
                fig.supylabel(r"$C(\tau)$" if mode == "dense" else r"$C_{\rm pts}(\tau)$", x=0.02)
                fig.legend(*axes[0, 0].get_legend_handles_labels(), loc="lower center", ncol=4, frameon=False)
                pdf.savefig(fig)
                plt.close(fig)


def main():
    runs = {ds: load_runs(ds) for ds in DATASETS}
    df = pd.DataFrame([row for ds, results in runs.items() for row in csv_rows(ds, results)])
    df["rank"] = df.groupby(["dataset", "mode", "scale", "units", "tau"]).c.rank(method="dense", ascending=False)
    df.to_csv(RES / "resolution_curves.csv", index=False, float_format="%.8g")
    config = {}
    for family in ("dense", "sparse"):
        candidates = pd.read_csv(RES / f"resolution_tuning_{family}.csv")
        for row in candidates[candidates.selected].itertuples():
            config[row.method] = dict(candidate=row.candidate, params=literal_eval(row.params), auc10=row.auc10)
    (RES / "resolution_selected.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    duplicate_lk = all(
        np.array_equal(r[f"PyrLK-default/{s:g}/points/native"], r[f"PyrLK-tuned/{s:g}/points/native"])
        for r in runs.values() for s in SCALES
    )
    draw_curves(runs, duplicate_lk)
    for mode in ("dense", "points"):
        draw_resolution(df, mode, duplicate_lk)
    draw_scale_curves(runs, duplicate_lk)
    write_heldout_tables(df, duplicate_lk)


if __name__ == "__main__":
    main()
