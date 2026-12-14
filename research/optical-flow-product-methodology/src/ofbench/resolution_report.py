"""Rebuild paired-resolution CSVs and paper figures from the held-out sweep."""

import json
from ast import literal_eval

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402

from ofbench import analyze, metrics
from ofbench.resolution import DATASETS, RES, SCALES, pair_group

TAUS = (0.5, 1, 3)
PALETTES = {
    **analyze.STYLE,
    "PyrLK-default": dict(color="#101010", ls="-.", marker="x"),
    "PyrLK-tuned": dict(color="#906000", ls=":", marker="v"),
    "Basalt-SE2": dict(color="#8341a8", ls="-.", marker="s"),
}
METHOD_ORDER = tuple(m for m in PALETTES if m != "PyrLK")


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
    fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, bbox_to_anchor=(0.5, 0.008))
    for ext in ("pdf", "png"):
        fig.savefig(analyze.FIG / f"{name}.{ext}")
    plt.close(fig)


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
                ax.plot(taus, metrics.curve_from_hist(counts.sum(0), taus), label=method, lw=1.3, ms=3,
                        markevery=marks, **PALETTES[method])
            ax.set(xscale="log", xlim=(0.1, 20), ylim=(0, 1.03))
            ax.set_xticks([0.1, 0.5, 1, 3, 10, 20], labels=["0.1", "0.5", "1", "3", "10", "20"])
            if row == 0:
                ax.set_title(analyze.TITLES[dataset])
            else:
                ax.set_xlabel(r"$\tau$, пикс.")
    axes[0, 0].set_ylabel(r"$C(\tau)$: пиксели")
    axes[1, 0].set_ylabel(r"$C_{\rm pts}(\tau)$: точки")
    save_fig(fig, "curves_heldout", *axes[1, 0].get_legend_handles_labels())


def draw_resolution(df, mode, duplicate_lk):
    fig, axes = plt.subplots(2, 4, figsize=(10.1, 5.7), sharex=True, sharey=True)
    fig.subplots_adjust(left=0.092, right=0.99, bottom=0.23, top=0.93, hspace=0.15, wspace=0.14)
    for row, unit in enumerate(("native", "working")):
        for col, dataset in enumerate(DATASETS):
            ax = axes[row, col]
            block = df[(df.dataset == dataset) & (df.tau == 1) & (df.units == unit) & (df["mode"] == mode)]
            for method in METHOD_ORDER:
                part = block[block.method == method].sort_values("scale", ascending=False)
                if part.empty or (duplicate_lk and method == "PyrLK-tuned"):
                    continue
                ax.plot(part.scale * 100, part.delta_native_baseline * 100, label=method,
                        lw=1.25, ms=3, **PALETTES[method])
            ax.axhline(0, color="0.5", ls=":", lw=0.8)
            ax.set_xlim(103, 34)
            ax.set_xticks([s * 100 for s in SCALES], labels=["100", "75", "50", "37.5"])
            if row == 0:
                ax.set_title(analyze.TITLES[dataset])
            else:
                ax.set_xlabel("Масштаб, %")
    metric = r"$\Delta C(1)$" if mode == "dense" else r"$\Delta C_{\rm pts}(1)$"
    axes[0, 0].set_ylabel(f"{metric}, п. п.\nИсходные пиксели")
    axes[1, 0].set_ylabel(f"{metric}, п. п.\nРабочие пиксели")
    save_fig(fig, f"resolution_{mode}", *axes[0, 0].get_legend_handles_labels())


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
                    ax.set(xscale="log", xlim=(0.1, 20), ylim=(0, 1.03), title=method)
                    ax.set_xticks([0.1, 0.5, 1, 3, 10, 20], labels=["0.1", "0.5", "1", "3", "10", "20"])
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


if __name__ == "__main__":
    main()
