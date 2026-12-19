"""Tables and figures for the paper from results/raw/*.npz and results/*.csv."""

import itertools
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import rankdata  # noqa: E402

from ofbench import evidence, metrics  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results" / "raw"
RES = ROOT / "results"
FIG = ROOT / "figures"

# Single report roster: every GT figure/table uses these unless a metric is N/A.
GT_SETS = ["sintel_clean", "sintel_final", "kitti15", "tartanair"]
REPORT_DATASETS = list(GT_SETS)
REAL_SETS = [
    "euroc__MH_01_easy",
    "euroc__MH_04_difficult",
    "euroc__MH_05_difficult",
    "uzhfpv__indoor_forward_3",
    "uzhfpv__indoor_forward_7",
    "uzhfpv__outdoor_forward_1",
]
TITLES = {
    "sintel_clean": "Sintel clean",
    "sintel_final": "Sintel final",
    "kitti15": "KITTI 2015",
    "tartanair": "TartanAir",
    "euroc__MH_01_easy": "EuRoC MH_01",
    "euroc__MH_04_difficult": "EuRoC MH_04",
    "euroc__MH_05_difficult": "EuRoC MH_05",
    "uzhfpv__indoor_forward_3": "UZH-FPV in_3",
    "uzhfpv__indoor_forward_7": "UZH-FPV in_7",
    "uzhfpv__outdoor_forward_1": "UZH-FPV out_1",
}
# Full-bench names. Held-out sparse trackers (PyrLK-default, Basalt-SE2) share styles below.
METHODS = [
    "Farneback",
    "DIS-ultrafast",
    "DIS-fast",
    "DIS-medium",
    "PyrLK",
    "RAFT-small",
    "RAFT-large",
    "SEA-RAFT-S",
    "SEA-RAFT-M",
    "NeuFlow-V2",
]
DENSE = [m for m in METHODS if m != "PyrLK"]
SPARSE_TRACKERS = ["PyrLK", "PyrLK-default", "Basalt-SE2"]
NEURAL = {"RAFT-small", "RAFT-large", "SEA-RAFT-S", "SEA-RAFT-M", "NeuFlow-V2"}
CLASSICAL = set(METHODS) - NEURAL | {"PyrLK-default", "PyrLK-tuned", "Basalt-SE2"}
# Classical: grayscale + open markers + dashed/dotted. Neural: saturated + solid + filled.
STYLE = {
    "Farneback": dict(color="#4a4a4a", ls=":", marker="o", fillstyle="none"),
    "DIS-ultrafast": dict(color="#7a7a7a", ls="--", marker="v", fillstyle="none"),
    "DIS-fast": dict(color="#5a5a5a", ls="--", marker="^", fillstyle="none"),
    "DIS-medium": dict(color="#2f2f2f", ls="--", marker="s", fillstyle="none"),
    "PyrLK": dict(color="#000000", ls="-.", marker="x", fillstyle="none"),
    "PyrLK-default": dict(color="#000000", ls="-.", marker="x", fillstyle="none"),
    "PyrLK-tuned": dict(color="#5c4033", ls=":", marker="v", fillstyle="none"),
    "Basalt-SE2": dict(color="#6b4f2a", ls="-.", marker="s", fillstyle="none"),
    "RAFT-small": dict(color="#1f77b4", ls="-", marker="D", fillstyle="full"),
    "RAFT-large": dict(color="#0b3d91", ls="-", marker="P", fillstyle="full"),
    "SEA-RAFT-S": dict(color="#d62728", ls="-", marker="*", fillstyle="full"),
    "SEA-RAFT-M": dict(color="#8b0000", ls="-", marker="X", fillstyle="full"),
    "NeuFlow-V2": dict(color="#2ca02c", ls="-", marker="h", fillstyle="full"),
}
PLOT_TAUS = np.round(np.concatenate([np.arange(0.05, 1.0, 0.05), np.arange(1.0, 20.01, 0.25)]), 3)
MARK_TAUS = [0.05, 0.1, 0.5, 1, 2, 3, 5, 10, 20]
TAU_TICKS = [0.05, 0.1, 0.5, 1, 3, 10, 20]

plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.3, "figure.dpi": 150, "savefig.bbox": "tight"})


def load(name):
    path = RAW / f"{name}.npz"
    if not path.exists():
        return None
    with np.load(path, allow_pickle=True) as data:
        return dict(data)


def style(m, every=None):
    s = dict(STYLE[m])
    s.update(lw=1.45 if m in NEURAL else 1.25, ms=4.5 if m in NEURAL else 4, markevery=every)
    return s


def curve_marks(taus):
    return [int(np.argmin(np.abs(taus - t))) for t in MARK_TAUS if t <= taus.max()]


def apply_tau_axis(ax, lo=0.05, hi=20):
    ax.set_xscale("log")
    ax.set_xlim(lo, hi)
    ticks = [t for t in TAU_TICKS if lo <= t <= hi]
    ax.set_xticks(ticks)
    ax.set_xticklabels(["0.05" if t == 0.05 else ("0.1" if t == 0.1 else f"{t:g}") for t in ticks])


# ---------------- summary table ----------------


def summarize():
    rows = []
    boot = {}
    for ds in GT_SETS:
        d = load(ds)
        if d is None:
            continue
        for m in DENSE:
            if f"{m}/hist" not in d:
                continue
            hist = d[f"{m}/hist"]  # P x strata x bins
            sums = d[f"{m}/sums"]
            h_all = hist[:, 0].sum(0)
            ci = metrics.bootstrap(hist[:, 0], sums[:, 0], metrics.TAUS_TABLE, n_boot=500)
            c = metrics.curve_from_hist(h_all, metrics.TAUS_TABLE)
            row = dict(dataset=ds, method=m, pairs=len(hist), mean_epe=metrics.mean_epe(h_all, sums[:, 0].sum()),
                       mean_lo=ci["mean_lo"], mean_hi=ci["mean_hi"], median_epe=metrics.median_from_hist(h_all),
                       auc10=metrics.auc_from_hist(h_all), time_ms=1e3 * float(np.mean(d[f"{m}/time"])))
            for t, v, lo, hi in zip(metrics.TAUS_TABLE, c, ci["curve_lo"], ci["curve_hi"]):
                row[f"C{t:g}"] = v
                row[f"C{t:g}_lo"] = lo
                row[f"C{t:g}_hi"] = hi
            n_valid = hist[:, 0].sum()
            row["Fl_all"] = float(d[f"{m}/fl"].sum() / n_valid)
            for k, s in enumerate(metrics.STRATA[1:], start=1):
                if ds == "tartanair" and s in ("noc", "occ"):
                    row[f"epe_{s}"] = row[f"C1_{s}"] = row[f"C3_{s}"] = np.nan
                    continue
                h = hist[:, k].sum(0)
                row[f"epe_{s}"] = metrics.mean_epe(h, sums[:, k].sum())
                row[f"C1_{s}"], row[f"C3_{s}"] = metrics.curve_from_hist(h, [1.0, 3.0])
            row["share_s40+"] = hist[:, 3].sum() / max(n_valid, 1)
            sh = d[f"{m}/sparse_hist"].sum(0)
            row["sparse_C1"], row["sparse_C3"] = metrics.curve_from_hist(sh, [1.0, 3.0])
            row["sparse_epe10"] = metrics.clipped_epe(sh)
            fh = d[f"{m}/fb_hist"].sum(0)
            row["fb_C1"], row["fb_C3"] = metrics.curve_from_hist(fh, [1.0, 3.0])
            row["fb_coverage"] = fh.sum() / n_valid
            for t in (1, 3):
                row[f"fb_all_C{t}"] = row[f"fb_C{t}"] * row["fb_coverage"]
            rows.append(row)
            boot[(ds, m)] = ci
        if "PyrLK/sparse_hist" in d:
            sh = d["PyrLK/sparse_hist"].sum(0)
            c1, c3 = metrics.curve_from_hist(sh, [1.0, 3.0])
            rows.append(dict(dataset=ds, method="PyrLK", pairs=len(d["pair"]), sparse_C1=c1, sparse_C3=c3,
                             sparse_epe10=metrics.clipped_epe(sh),
                             time_ms=1e3 * float(np.mean(d["PyrLK/time"])),
                             lk_fail=float(d["PyrLK/sparse_fail"].sum() / d["n_points"].sum())))
    df = pd.DataFrame(rows)
    df.to_csv(RES / "summary.csv", index=False)
    return df


def scene_intervals():
    rows = []
    comparisons = {
        "sintel_final": [(1, "SEA-RAFT-M", "NeuFlow-V2"), (1, "SEA-RAFT-M", "SEA-RAFT-S")],
        "tartanair": [(3, "DIS-ultrafast", None)],
    }
    for ds, methods in comparisons.items():
        d = load(ds)
        if d is None:
            continue
        groups = [str(p).rsplit("/", 1)[0] for p in d["pair"]]
        for tau, m, ref in methods:
            hist = d[f"{m}/hist"][:, 0]
            i = round(tau / metrics.BIN_WIDTH)
            won = hist[:, :i].sum(1)
            if ref:
                won -= d[f"{ref}/hist"][:, 0, :i].sum(1)
            counts = hist.sum(1)
            lo, hi = metrics.fraction_interval(won, counts, groups)
            rows.append(dict(dataset=ds, method=m, reference=ref, tau=tau, groups=len(set(groups)),
                             estimate=won.sum() / counts.sum(), lo=lo, hi=hi))
    pd.DataFrame(rows).to_csv(RES / "scene_intervals.csv", index=False)

    dense, sparse = load("sintel_final"), load("tartanair")
    if dense is not None and sparse is not None:
        rows = evidence.paired_results(dense, "SEA-RAFT-M", "NeuFlow-V2")
        rows += evidence.paired_results(sparse, "PyrLK", "DIS-ultrafast", sparse=True)
        pd.DataFrame(rows).to_csv(RES / "paired_comparisons.csv", index=False)
        evidence.paired_figure(plt, dense, sparse, FIG)


# ---------------- figures ----------------


def fig_curves(datasets_=None, name="curves", sparse=False):
    avail = [ds for ds in (datasets_ or REPORT_DATASETS) if load(ds) is not None]
    if not avail:
        return
    fig, axes = plt.subplots(1, len(avail), figsize=(2.65 * len(avail), 3.05), squeeze=False)
    marks = curve_marks(PLOT_TAUS)
    methods = METHODS if sparse else DENSE
    for ax, ds in zip(axes[0], avail):
        d = load(ds)
        for m in methods:
            key = f"{m}/sparse_hist" if sparse else f"{m}/hist"
            if key not in d:
                continue
            h = d[key].sum(0) if sparse else d[key][:, 0].sum(0)
            label = "PyrLK-default" if m == "PyrLK" else m
            ax.plot(PLOT_TAUS, metrics.curve_from_hist(h, PLOT_TAUS), label=label, **style(m, marks))
        apply_tau_axis(ax)
        ax.set_ylim(0, 1)
        ax.set_xlabel(r"$\tau$, пикс.")
        ax.set_title(TITLES[ds])
    axes[0, 0].set_ylabel(r"$C(\tau)$" if not sparse else r"$C_{\mathrm{pts}}(\tau)$")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", ncol=min(6, len(labels)), bbox_to_anchor=(0.5, 0.02),
               frameon=False, fontsize=7)
    fig.savefig(FIG / f"{name}.pdf")
    fig.savefig(FIG / f"{name}.png")
    plt.close(fig)


def fig_strata(df):
    sets = [ds for ds in REPORT_DATASETS if ds in set(df.dataset)]
    strata = ["s0-10", "s10-40", "s40+", "noc", "occ"]
    nrows, ncols = 2, 2
    fig, axes = plt.subplots(nrows, ncols, figsize=(7.2, 5.6), sharey=True)
    hatches = ["", "//", "xx", "..", "\\\\"]
    for ax, ds in zip(axes.flat, sets):
        sub = df[(df.dataset == ds) & df.method.isin(DENSE)].set_index("method").reindex(DENSE)
        x = np.arange(len(DENSE))
        w = 0.16
        for k, s in enumerate(strata):
            vals = sub[f"C3_{s}"]
            ax.bar(x + (k - 2) * w, vals, w, label=s, color=str(0.52 + 0.11 * k), hatch=hatches[k],
                   edgecolor="black", lw=0.3)
        ax.set_xticks(x)
        ax.set_xticklabels(DENSE, rotation=60, ha="right", fontsize=6.5)
        ax.set_title(TITLES[ds])
        ax.set_ylim(0, 1)
    for ax in axes[:, 0]:
        ax.set_ylabel(r"$C(3)$")
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=5, bbox_to_anchor=(0.5, 0.01), frameon=False, fontsize=8)
    fig.subplots_adjust(bottom=0.18, hspace=0.45, wspace=0.12)
    fig.savefig(FIG / "strata.pdf")
    fig.savefig(FIG / "strata.png")
    plt.close(fig)


def rank_inversion(df):
    taus = PLOT_TAUS[PLOT_TAUS <= 10]
    i_c1 = int(np.argmin(np.abs(taus - 1.0)))
    out = {}
    fig, ax = plt.subplots(figsize=(4.2, 3.0))
    pairs = []
    for ds in GT_SETS:
        d = load(ds)
        if d is None:
            continue
        ms = [m for m in DENSE if f"{m}/hist" in d]
        epe = np.array([metrics.mean_epe(d[f"{m}/hist"][:, 0].sum(0), d[f"{m}/sums"][:, 0].sum()) for m in ms])
        curves = np.array([metrics.curve_from_hist(d[f"{m}/hist"][:, 0].sum(0), taus) for m in ms])
        kt = [metrics.kendall(-epe, curves[:, i]) for i in range(len(taus))]
        out[ds] = dict(taus=taus.tolist(), kendall=kt)
        ax.plot(taus, kt, label=TITLES[ds], lw=1.4, ls=["-", "--", "-.", ":"][GT_SETS.index(ds)],
                marker="osd^"[GT_SETS.index(ds)], ms=3, markevery=curve_marks(taus))
        for a, b in itertools.combinations(range(len(ms)), 2):
            rel = abs(epe[a] - epe[b]) / max(min(epe[a], epe[b]), 1e-6)
            diff = curves[a] - curves[b]
            crossing = np.any(diff > 0.01) and np.any(diff < -0.01)
            pairs.append(dict(dataset=ds, a=ms[a], b=ms[b], epe_a=epe[a], epe_b=epe[b], rel_epe_gap=rel,
                              max_dC=float(np.max(np.abs(diff))), tau_max_dC=float(taus[np.argmax(np.abs(diff))]),
                              curves_cross=bool(crossing),
                              epe_better=ms[a] if epe[a] < epe[b] else ms[b],
                              c1_better=ms[a] if curves[a][i_c1] > curves[b][i_c1] else ms[b]))
    ax.axhline(1, color="black", lw=0.5)
    apply_tau_axis(ax, lo=0.05, hi=10)
    ax.set_xticks([0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10])
    ax.set_xticklabels(["0.05", "0.1", "0.25", "0.5", "1", "2", "5", "10"])
    ax.set_xlabel(r"$\tau$, пикс.")
    ax.set_ylabel(r"$\tau_K(-\mathrm{EPE}, C(\tau))$")
    ax.set_ylim(0.3, 1.03)
    ax.legend(fontsize=7)
    fig.savefig(FIG / "rank_inversion.pdf")
    fig.savefig(FIG / "rank_inversion.png")
    plt.close(fig)
    pd.DataFrame(pairs).to_csv(RES / "rank_pairs.csv", index=False)
    (RES / "rank_inversion.json").write_text(json.dumps(out, indent=1))


def fb_analysis(df):
    rows = []
    for ds in GT_SETS:
        d = load(ds)
        if d is None:
            continue
        for m in DENSE:
            if f"{m}/epe_fb" not in d:
                continue
            s = d[f"{m}/epe_fb"].reshape(-1, 2)
            s = s[np.isfinite(s).all(1)]
            rows.append(dict(dataset=ds, method=m, spearman_px=metrics.spearman(s[:, 0], s[:, 1]),
                             auroc_epe3=_auroc(s[:, 1], s[:, 0] > 3)))
    px = pd.DataFrame(rows)
    method_level = []
    for ds in GT_SETS:
        sub = df[(df.dataset == ds) & df.method.isin(DENSE)]
        if len(sub) < 3:
            continue
        for t in (1, 3):
            no_far = sub[sub.method != "Farneback"]
            method_level.append(dict(dataset=ds, tau=t, kendall=metrics.kendall(sub[f"C{t}"], sub[f"fb_C{t}"]),
                                     spearman=metrics.spearman(sub[f"C{t}"], sub[f"fb_C{t}"]),
                                     kendall_all=metrics.kendall(sub[f"C{t}"], sub[f"fb_all_C{t}"]),
                                     kendall_all_no_far=metrics.kendall(no_far[f"C{t}"], no_far[f"fb_all_C{t}"]),
                                     coverage_min=sub.fb_coverage.min(), coverage_max=sub.fb_coverage.max()))
    ml = pd.DataFrame(method_level)
    px.to_csv(RES / "fb_pixel_level.csv", index=False)
    ml.to_csv(RES / "fb_method_level.csv", index=False)

    sets = [ds for ds in REPORT_DATASETS if ds in set(df.dataset)]
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.0))
    ax = axes[0]
    for ds, mk in zip(sets, "osD^"):
        sub = df[(df.dataset == ds) & df.method.isin(DENSE)]
        ax.scatter(sub["fb_all_C3"], sub["C3"], marker=mk, s=22, label=TITLES[ds],
                   facecolors="none" if mk in "oD" else None, edgecolors="black" if mk in "oD" else None)
        fa = sub[sub.method == "Farneback"]
        if not fa.empty and ds == "tartanair":
            ax.annotate("Farneback", (fa.fb_all_C3.iloc[0], fa.C3.iloc[0]), fontsize=6, xytext=(-40, -3),
                        textcoords="offset points")
    ax.plot([0, 1], [0, 1], color="black", lw=0.5)
    ax.set_xlim(0.4, 1.0)
    ax.set_ylim(0.4, 1.0)
    ax.set_xlabel(r"$C_{FB}^{all}(3)$ (с учётом выходов)")
    ax.set_ylabel(r"$C(3)$ (по эталону)")
    ax.legend(fontsize=7)
    ax.set_title("Уровень методов", fontsize=8)
    ax = axes[1]
    real_runs = {}
    for r, gap in itertools.product(REAL_SETS, (1, 4)):
        d = load(r if gap == 1 else f"{r}__gap{gap}")
        if d is not None:
            real_runs[r, gap] = d
    gap4 = [d for (_, gap), d in real_runs.items() if gap == 4]
    marks = curve_marks(PLOT_TAUS)
    for m in DENSE:
        hs = [d[f"{m}/fb_hist"].sum(0) for d in gap4 if f"{m}/fb_hist" in d]
        if not hs:
            continue
        ax.plot(PLOT_TAUS, metrics.curve_from_hist(np.sum(hs, 0), PLOT_TAUS), label=m, **style(m, marks))
    hs = [d["PyrLK/sparse_fb_hist"].sum(0) for d in gap4 if "PyrLK/sparse_fb_hist" in d]
    if hs:
        ax.plot(PLOT_TAUS, metrics.curve_from_hist(np.sum(hs, 0), PLOT_TAUS), label="PyrLK (точки)", **style("PyrLK", marks))
    apply_tau_axis(ax)
    ax.set_ylim(0, 1)
    ax.set_xlabel(r"$\tau$, пикс.")
    ax.set_ylabel(r"$C_{FB}(\tau)$")
    ax.set_title("EuRoC + UZH-FPV, без эталона, шаг 4", fontsize=8)
    ax.legend(fontsize=6, ncol=2)
    fig.savefig(FIG / "fb.pdf")
    fig.savefig(FIG / "fb.png")
    plt.close(fig)

    real_rows = []
    for (r, gap), d in real_runs.items():
        if d is None:
            continue
        for m in METHODS:
            key = f"{m}/fb_hist" if m != "PyrLK" else "PyrLK/sparse_fb_hist"
            if key not in d:
                continue
            h = d[key].sum(0)
            c = metrics.curve_from_hist(h, [0.5, 1.0, 3.0])
            ph = d[f"{m}/sparse_fb_hist"].sum(0)
            pc = metrics.curve_from_hist(ph, [1.0])
            # The original histograms predate per-pair frame counts. These are
            # the native left-camera resolutions of the six archived sequences.
            n_pixels = d.get("n_pixels", np.full(len(d["pair"]), (752 if r.startswith("euroc") else 640) * 480))
            coverage = h.sum() / n_pixels.sum() if m != "PyrLK" else np.nan
            real_rows.append(dict(seq=r, gap=gap, method=m, fb_C05=c[0], fb_C1=c[1], fb_C3=c[2], pts_fb_C1=pc[0],
                                  fb_coverage=coverage, fb_all_C1=c[1] * coverage,
                                  time_ms=1e3 * float(np.mean(d[f"{m}/time"])),
                                  median_mag=float(np.median(d[f"{m}/mag"])) if f"{m}/mag" in d else np.nan))
    pd.DataFrame(real_rows).to_csv(RES / "fb_real.csv", index=False)
    return px, ml


def _auroc(score, label):
    """AUROC of FB error as a detector of pixels with EPE > 3 px."""
    label = label.astype(bool)
    if label.all() or (~label).all():
        return np.nan
    ranks = rankdata(score)
    n1 = float(label.sum())
    n0 = float(len(label)) - n1
    return float((ranks[label].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def load_latency(tracking=False):
    """Include the better of fp32 and fp16, by median (flow) or p95 (tracking)."""
    path = RES / ("latency_tracking.csv" if tracking else "latency.csv")
    if not path.exists():
        return None
    lat = pd.read_csv(path)
    metric = "p95_ms" if tracking else "median_ms"
    gpu = lat[lat.config.str.startswith("gpu-")].sort_values(metric).groupby(["method", "resolution"]).head(1)
    return pd.concat([lat, gpu.assign(config="gpu")], ignore_index=True)


def budget_latency(tracking=False):
    lat = pd.read_csv(RES / "latency_budget.csv")
    return lat[lat["mode"] == ("sparse" if tracking else "dense")]


def pareto(df, dataset="tartanair", resolution="640x480"):
    lat = budget_latency()
    lat = lat[lat.resolution == resolution]
    sub = df[df.dataset == dataset].set_index("method")
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=False)
    rows = []
    views = [
        ({"neural": "gpu-fp32", "classical": "cpu-1t"}, "GPU (нейросети) / CPU 1 поток (классика)"),
        ({"neural": "cpu-4t", "classical": "cpu-4t"}, "CPU, 4 потока"),
    ]
    for ax, (cfg_by_family, title) in zip(axes, views):
        for tau in (1, 3):
            pts = []
            for m in DENSE:
                if m not in sub.index:
                    continue
                cfg = cfg_by_family["neural" if m in NEURAL else "classical"]
                cfgs = lat[(lat.method == m) & (lat.config == cfg)]
                if cfgs.empty:
                    continue
                pts.append((m, float(cfgs.p95_ms.iloc[0]), float(sub.loc[m, f"C{tau}"])))
            pts.sort(key=lambda p: p[1])
            front, best = [], -1
            for p in pts:
                if p[2] > best:
                    front.append(p)
                    best = p[2]
            for m, x, y in pts:
                st = STYLE[m]
                ax.scatter(x, y, marker=st["marker"], color=st["color"], s=30 if tau == 3 else 16,
                           alpha=1 if tau == 3 else 0.6, label=m if tau == 3 else None)
                rows.append(dict(view=title, tau=tau, method=m, latency_ms=x, C=y, on_front=(m, x, y) in front))
            ax.plot([p[1] for p in front], [p[2] for p in front], color="black", lw=0.8, ls="-" if tau == 3 else "--",
                    label=f"Парето-фронт, $\\tau^*={tau}$")
        ax.set_xscale("log")
        lo, hi = min(p[1] for p in pts), max(p[1] for p in pts)
        ticks = [t for t in (1, 2, 5, 10, 20, 50, 100, 1000) if 0.8 * lo <= t <= 1.2 * hi]
        ax.set_xticks(ticks)
        ax.set_xticklabels([str(t) for t in ticks])
        ax.set_xlabel(f"p95 задержки при {resolution}, мс")
        ax.set_title(title, fontsize=8)
    handles, labels = axes[0].get_legend_handles_labels()
    fronts = [(h, lb) for h, lb in zip(handles, labels) if lb.startswith("Парето")]
    points = [(h, lb) for h, lb in zip(handles, labels) if not lb.startswith("Парето")]
    fig.legend(*zip(*(points + fronts)), loc="upper center", ncol=6, bbox_to_anchor=(0.5, -0.04), frameon=False, fontsize=7)
    axes[0].set_ylabel(rf"$C(\tau^*)$, {TITLES[dataset]}")
    fig.savefig(FIG / "pareto.pdf")
    fig.savefig(FIG / "pareto.png")
    plt.close(fig)
    pd.DataFrame(rows).to_csv(RES / "pareto.csv", index=False)


# (use case, mode, tau*, latency budget in ms, platform).
SCENARIOS = [
    ("Стабилизация", "dense", 3.0, 33.0, "gpu"),
    ("Стабилизация", "dense", 3.0, 33.0, "cpu"),
    ("Сегментация движения", "dense", 1.0, 50.0, "gpu"),
    ("Сегментация движения", "dense", 1.0, 100.0, "cpu"),
    ("Оценка скорости", "dense", 0.5, 20.0, "gpu"),
    ("Фронтенд VIO", "sparse", 1.0, 10.0, "cpu"),
    ("Фронтенд VIO", "sparse", 1.0, 50.0, "gpu"),
]
PLATFORMS = {"gpu": {"neural": "gpu-fp32", "classical": "cpu-1t"}, "cpu": {"neural": "cpu-4t", "classical": "cpu-4t"}}


def selection(df, threshold, datasets_=("tartanair",), resolution="640x480", *, scenarios=None):
    """Compare the same set of candidates within each scenario's p95 budget."""
    latencies = {"dense": budget_latency(), "sparse": budget_latency(tracking=True)}
    rows = []
    for ds in datasets_:
        sub = df[df.dataset == ds].set_index("method")
        if sub.empty:
            continue
        for use, mode, tau, budget, plat in (SCENARIOS if scenarios is None else scenarios):
            stabilization = use == "Стабилизация"
            c_min = threshold if stabilization else None
            lat = latencies[mode]
            if lat is None:
                continue
            lat = lat[lat.resolution == resolution]
            cands = []
            for m in METHODS:
                if m not in sub.index or (mode == "dense" and m == "PyrLK"):
                    continue
                cfg = PLATFORMS[plat]["neural" if m in NEURAL else "classical"]
                ms = lat[(lat.method == m) & (lat.config == cfg)]
                if ms.empty or not np.isfinite(ms.p95_ms.iloc[0]) or float(ms.p95_ms.iloc[0]) > budget:
                    continue
                if mode == "sparse":
                    c, epe = sub.loc[m, f"sparse_C{tau:g}"], sub.loc[m, "sparse_epe10"]
                else:
                    c, epe = sub.loc[m, f"C{tau:g}"], sub.loc[m, "mean_epe"]
                if np.isfinite(c) and np.isfinite(epe):
                    cands.append((m, float(ms.p95_ms.iloc[0]), float(c), float(epe)))
            base = dict(dataset=ds, use_case=use, mode=mode, tau=tau, budget_ms=budget, platform=plat,
                        c_min=np.nan if c_min is None else c_min)
            enough = [p for p in cands if not stabilization or (c_min is not None and p[2] >= c_min)]
            key = (lambda p: (p[1], -p[2])) if stabilization else (lambda p: (-p[2], p[1]))
            by_c = min(enough, key=key, default=(None, np.nan, np.nan, np.nan))
            by_epe = min(cands, key=lambda p: (p[3], p[1]), default=None)
            fastest = min(cands, key=lambda p: p[1], default=(None, np.nan, np.nan, np.nan))
            rows.append(dict(base, n_candidates=len(cands), n_eligible=len(enough),
                             choice_fastest=fastest[0], C_fastest=fastest[2], latency_fastest=fastest[1],
                             choice_C=by_c[0], C_choice=by_c[2], latency_choice=by_c[1],
                             choice_EPE=by_epe[0] if by_epe else None, C_of_EPE_choice=by_epe[2] if by_epe else np.nan,
                             latency_EPE_choice=by_epe[1] if by_epe else np.nan,
                             same=by_epe[0] == by_c[0] if by_epe and by_c[0] else None))
    return pd.DataFrame(rows)


def selection_report(df, threshold):
    selection(df, threshold).to_csv(RES / "selection.csv", index=False)
    scenarios = [("Фронтенд VIO", "sparse", 1, t, platform)
                 for platform in ("cpu", "gpu") for t in (5, 10, 15, 20, 33, 40, 50, 60, 80)]
    sweep = [selection(df, None, scenarios=scenarios)]
    for c_min in (0.75, threshold, 0.79, 0.80, 0.85, 0.90, 0.92):
        if c_min is not None:
            sweep.append(selection(df, c_min, scenarios=[s for s in SCENARIOS if s[0] == "Стабилизация"]))
    pd.concat(sweep, ignore_index=True).to_csv(RES / "selection_sensitivity.csv", index=False)


def stabilization_summary(df, st):
    aggregates = dict(psnr=("psnr", "mean"), gain_db=("gain_db", "mean"), coverage=("coverage", "mean"),
                      common_coverage=("common_coverage", "mean"), fail=("psnr", lambda s: float(s.isna().mean())),
                      inliers=("inliers", "mean"))
    per_seq = st.groupby(["seq", "gap", "method"]).agg(**aggregates).reset_index()
    per_seq.to_csv(RES / "usecase_stabilization_by_sequence.csv", index=False)
    stab = per_seq.groupby(["gap", "method"])[list(aggregates)].mean().reset_index()
    stab.to_csv(RES / "usecase_stabilization_summary.csv", index=False)

    dense = per_seq[per_seq.method.isin(DENSE)].copy()
    dense["domain"] = dense.seq.str.split("/").str[0]
    comparison = dense.groupby(["domain", "gap", "method"]).agg(gain_db=("gain_db", "mean"),
                                                                fail=("fail", "max")).reset_index()
    best = comparison[comparison.fail == 0].groupby(["domain", "gap"]).gain_db.max()
    comparison = comparison.join(best.rename("best_gain_db"), on=["domain", "gap"])
    comparison["deficit_db"] = comparison.best_gain_db - comparison.gain_db
    c3 = df[(df.dataset == "tartanair") & df.method.isin(DENSE)].set_index("method")["C3"]
    comparison["proxy_C3"] = comparison.method.map(c3)
    # Illustrative operating target: no failures and at most 0.5 dB below
    # the best dense method on EuRoC, at both frame gaps.
    by_method = comparison[(comparison.domain == "euroc") & (comparison.fail == 0)]
    by_method = by_method.groupby("method").deficit_db.agg(["max", "count"])
    accepted = by_method.index[(by_method["max"] <= 0.5) & (by_method["count"] == 2)]
    threshold = c3.reindex(accepted).min()
    comparison["c_min"] = threshold
    comparison["proxy_admitted"] = comparison.proxy_C3.ge(threshold)
    comparison["meets_reference_target"] = comparison.deficit_db.le(0.5) & comparison.fail.eq(0)
    comparison.to_csv(RES / "usecase_stabilization_calibration.csv", index=False)
    return stab, float(threshold) if np.isfinite(threshold) else None


def usecases(df, proxy_dataset="tartanair"):
    stab_path, track_path = RES / "usecase_stabilization.csv", RES / "usecase_tracking.csv"
    if not (stab_path.exists() and track_path.exists()):
        return
    st = pd.read_csv(stab_path)
    if not {"gain_db", "coverage", "common_coverage"}.issubset(st.columns):
        raise ValueError("Re-run `python -m ofbench.usecases stabilization` for matched-mask scores.")
    stab, c_min = stabilization_summary(df, st)

    tr = pd.read_csv(track_path)
    tr["survival"] = tr.alive / tr.n0
    length = int(tr.k.max())
    last = tr[tr.k == length]
    per_seq = last.groupby(["seq", "method"]).agg(
        windows=("start", "size"), survival=("survival", "mean"), sampson_p90=("sampson_p90", "median"))
    per_seq.to_csv(RES / "usecase_tracking_by_sequence.csv")
    track = last.groupby("method").agg(survival=("survival", "mean")).reset_index()
    eu = tr[tr.seq.str.startswith("euroc") & tr.sampson_median.notna()] if "sampson_median" in tr else tr.iloc[:0]
    if not eu.empty:
        samp = eu[eu.k == length].groupby("method").agg(sampson_median=("sampson_median", "median"),
                                                        sampson_p90=("sampson_p90", "median"))
        track = track.merge(samp, on="method", how="left")
    track.to_csv(RES / "usecase_tracking_summary.csv", index=False)

    correlations = []
    matched = df[["dataset", "method", "sparse_C1", "sparse_epe10"]].merge(
        track[["method", "sampson_p90"]], on="method").dropna()
    for ds, group in matched.groupby("dataset"):
        neural = group.method.isin(NEURAL)
        for label, sample in (("all", group), ("classical", group[~neural]), ("neural", group[neural])):
            correlations.append(dict(dataset=ds, family=label, methods=len(sample),
                                     rho=metrics.spearman(sample.sparse_C1, -sample.sampson_p90),
                                     rho_epe10=metrics.spearman(-sample.sparse_epe10, -sample.sampson_p90)))
    pd.DataFrame(correlations).to_csv(RES / "usecase_tracking_ranks.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0))
    ax = axes[0]
    proxy = load(proxy_dataset)
    if "sampson_p90" in track and proxy is not None:
        tk = track.set_index("method")
        xs, ys = [], []
        for m in METHODS:
            if m not in tk.index or f"{m}/sparse_hist" not in proxy:
                continue
            x = metrics.curve_from_hist(proxy[f"{m}/sparse_hist"].sum(0), [1.0])[0]
            y = tk.loc[m, "sampson_p90"]
            st = STYLE[m]
            ax.scatter(x, y, marker=st["marker"], color=st["color"], s=30, label=m)
            xs.append(x)
            ys.append(y)
        rho = metrics.spearman(xs, -np.asarray(ys))
        ax.set_xlabel(rf"$C_{{\mathrm{{pts}}}}(1)$, {TITLES[proxy_dataset]} (по эталону)")
        ax.set_ylabel(f"ошибка Сэмпсона p90 на шаге {length}, пикс.")
        ax.set_title(rf"Трекинг на EuRoC: $\rho_S$ = {rho:.2f}", fontsize=8)
        ax.legend(fontsize=6, ncol=2)
    ax = axes[1]
    ms = [m for m in METHODS if m in set(stab.method)]
    x = np.arange(len(ms))
    for k, (gap, hatch) in enumerate(zip((1, 4), ("", "//"))):
        g = stab[stab.gap == gap].set_index("method").reindex(ms)
        ax.bar(x + (k - 0.5) * 0.38, g.gain_db, 0.38, label=f"шаг {gap}", color=str(0.35 + 0.35 * k), hatch=hatch,
               edgecolor="black", lw=0.3)
    ax.set_xticks(x)
    ax.set_xticklabels(ms, rotation=60, ha="right", fontsize=7)
    ax.set_ylabel(r"$\Delta$PSNR, дБ")
    ax.set_title("Выравнивание кадров гомографией", fontsize=8)
    ax.legend(fontsize=7)
    fig.savefig(FIG / "usecases.pdf")
    fig.savefig(FIG / "usecases.png")
    plt.close(fig)
    return c_min


TAB = ROOT / "paper" / "tables"
TEX_NAMES = {"Farneback": "Farneb\\\"ack", "PyrLK": "PyrLK-default"}
PLATFORM_RU = {"gpu": "GPU", "cpu": "CPU"}


def _num(v, nd=3):
    """Number for the Russian-language tables: decimal comma."""
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return "--"
    v = 0.0 if abs(v) < 0.5 * 10**-nd else v
    return f"{v:.{nd}f}".replace(".", "{,}")


def _bold_best(values, nd, higher=True):
    finite = [v for v in values if np.isfinite(v)]
    best = (max if higher else min)(finite) if finite else None
    return [f"\\textbf{{{_num(v, nd)}}}" if best is not None and v == best else _num(v, nd) for v in values]


def sparse_dense_ranks(df):
    """Kendall agreement between dense C(τ) and the same dense methods at shared points."""
    rows = []
    for ds in GT_SETS:
        sub = df[(df.dataset == ds) & df.method.isin(DENSE)].dropna(subset=["C1", "sparse_C1"])
        if len(sub) < 3:
            continue
        for tau in (1, 3):
            dense = sub[f"C{tau}"]
            pts = sub[f"sparse_C{tau}"]
            rows.append(dict(
                dataset=ds, tau=tau, n=len(sub),
                kendall=metrics.kendall(dense, pts),
                spearman=metrics.spearman(dense, pts),
            ))
    out = pd.DataFrame(rows)
    out.to_csv(RES / "sparse_dense_ranks.csv", index=False)
    return out


def tracking_table(df):
    proxy = df[df.dataset == "tartanair"].set_index("method")
    windows = pd.read_csv(RES / "usecase_tracking.csv")
    eu = windows[windows.seq.str.startswith("euroc/") & (windows.k == 30)].copy()
    eu["retained"] = eu.alive / eu.n0
    track = eu.groupby("method").agg(retained=("retained", "mean"), error=("sampson_p90", "median"))
    lat = budget_latency(tracking=True).set_index(["method", "config", "resolution"])
    lines = [r"\begin{tabular}{lrrrrrr}", r"\hline",
             r"Алгоритм & $C_{\rm pts}(1)$ & $E_{10}$ & $R$, \% & $S_{90}$ & "
             r"$t_{95}$, $640\times480$ & $t_{95}$, $752\times480$ \\", r"\hline"]
    for name in METHODS:
        config = "gpu-fp32" if name in NEURAL else "cpu-4t"
        row = [r"Farneb{\"a}ck" if name == "Farneback" else name,
               _num(proxy.loc[name, "sparse_C1"]), _num(proxy.loc[name, "sparse_epe10"], 2),
               _num(100 * track.loc[name, "retained"], 1), _num(track.loc[name, "error"], 2)]
        row += [_num(lat.loc[(name, config, res), "p95_ms"], 2) for res in ("640x480", "752x480")]
        lines.append(" & ".join(row) + r" \\")
    lines.extend([r"\hline", r"\end{tabular}"])
    (TAB / "tracking_journal.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def latex_tables(df):
    TAB.mkdir(parents=True, exist_ok=True)
    lat = load_latency()
    sets = [ds for ds in REPORT_DATASETS if ds in set(df.dataset)]
    cols = {}
    for ds in sets:
        sub = df[(df.dataset == ds)].set_index("method").reindex(DENSE)
        cols[(ds, "epe")] = _bold_best(sub.mean_epe.tolist(), 2, higher=False)
        cols[(ds, "c1")] = _bold_best(sub["C1"].tolist(), 3)
        cols[(ds, "c3")] = _bold_best(sub["C3"].tolist(), 3)
    lines = []
    for i, m in enumerate(DENSE):
        cells = [TEX_NAMES.get(m, m)]
        for ds in sets:
            cells += [cols[(ds, "epe")][i], cols[(ds, "c1")][i], cols[(ds, "c3")][i]]
        lines.append(" & ".join(cells) + r" \\")
    head = " & ".join(f"\\multicolumn{{3}}{{c}}{{{TITLES[ds]}}}" for ds in sets)
    sub_head = " & ".join(["EPE & $C(1)$ & $C(3)$"] * len(sets))
    (TAB / "main.tex").write_text(
        f"\\begin{{tabular}}{{l{'r' * (3 * len(sets))}}}\n\\toprule\nМетод & {head} \\\\\n"
        f" & {sub_head} \\\\\n\\midrule\n" + "\n".join(lines) + "\n\\bottomrule\n\\end{tabular}\n",
        encoding="utf-8")

    group = " & ".join(r"\multicolumn{2}{c}{" + TITLES[ds] + "}" for ds in sets)
    journal = [r"\begin{tabular}{l" + "rr" * len(sets) + "}", r"\hline",
               "Алгоритм & " + group + r" \\",
               " & " + " & ".join([r"$\bar e$ & $C(1)$"] * len(sets)) + r" \\", r"\hline"]
    for i, method in enumerate(DENSE):
        pairs = [cols[ds, metric][i] for ds in sets for metric in ("epe", "c1")]
        journal.append(" & ".join([TEX_NAMES.get(method, method), *pairs]) + r" \\")
    journal.extend([r"\hline", r"\end{tabular}"])
    (TAB / "dense_journal.tex").write_text("\n".join(journal) + "\n", encoding="utf-8")

    if lat is not None:
        lat_lines = []
        for m in DENSE:
            r640 = lat[(lat.method == m) & (lat.resolution == "640x480")].set_index("config").median_ms
            r1024 = lat[(lat.method == m) & (lat.resolution == "1024x436")].set_index("config").median_ms
            lat_lines.append(" & ".join([
                TEX_NAMES.get(m, m),
                _num(r640.get("gpu", np.nan), 1),
                _num(r1024.get("gpu", np.nan), 1),
                _num(r640.get("cpu-1t", np.nan), 1),
                _num(r640.get("cpu-4t", np.nan), 1),
            ]) + r" \\")
        (TAB / "latency.tex").write_text(
            "\\begin{tabular}{lrrrr}\n\\toprule\n"
            "Метод & GPU$_{640}$ & GPU$_{1024}$ & CPU$_{640}$, 1 поток & CPU$_{640}$, 4 потока \\\\\n"
            "\\midrule\n" + "\n".join(lat_lines) + "\n\\bottomrule\n\\end{tabular}\n",
            encoding="utf-8")

    # Sparse metrics: same four datasets, all dense methods + PyrLK at shared points.
    sparse_methods = [
        m for m in METHODS
        if df[(df.method == m) & df.dataset.isin(sets)]["sparse_C1"].notna().any()
    ]
    if sparse_methods:
        scols = {}
        for ds in sets:
            sub = df[(df.dataset == ds)].set_index("method").reindex(sparse_methods)
            scols[(ds, "c1")] = _bold_best(sub.sparse_C1.tolist(), 3)
            scols[(ds, "c3")] = _bold_best(sub.sparse_C3.tolist(), 3)
            scols[(ds, "epe")] = _bold_best(sub.sparse_epe10.tolist(), 2, higher=False)
        s_lines = []
        for i, m in enumerate(sparse_methods):
            cells = [TEX_NAMES.get(m, m)]
            for ds in sets:
                cells += [scols[(ds, "c1")][i], scols[(ds, "c3")][i], scols[(ds, "epe")][i]]
            s_lines.append(" & ".join(cells) + r" \\")
        s_head = " & ".join(f"\\multicolumn{{3}}{{c}}{{{TITLES[ds]}}}" for ds in sets)
        s_sub = " & ".join([r"$C_{\mathrm{pts}}(1)$ & $C_{\mathrm{pts}}(3)$ & EPE$_{10}$"] * len(sets))
        (TAB / "sparse.tex").write_text(
            f"\\begin{{tabular}}{{l{'r' * (3 * len(sets))}}}\n\\toprule\nМетод & {s_head} \\\\\n"
            f" & {s_sub} \\\\\n\\midrule\n" + "\n".join(s_lines) + "\n\\bottomrule\n\\end{tabular}\n",
            encoding="utf-8")

    ranks_path = RES / "sparse_dense_ranks.csv"
    if ranks_path.exists():
        ranks = pd.read_csv(ranks_path)
        r_lines = []
        for ds in sets:
            block = ranks[ranks.dataset == ds].set_index("tau")
            if block.empty:
                continue
            r_lines.append(
                f"{TITLES[ds]} & {_num(block.loc[1].kendall, 2)} & {_num(block.loc[1].spearman, 2)} & "
                f"{_num(block.loc[3].kendall, 2)} & {_num(block.loc[3].spearman, 2)} & "
                f"{int(block.loc[1].n)} \\\\"
            )
        (TAB / "sparse_dense_ranks.tex").write_text(
            "\\begin{tabular}{lrrrrr}\n\\toprule\n"
            "Набор & $\\tau_K$, $C(1)$ & $\\rho_S$, $C(1)$ & $\\tau_K$, $C(3)$ & $\\rho_S$, $C(3)$ & $n$ \\\\\n"
            "\\midrule\n" + "\n".join(r_lines) + "\n\\bottomrule\n\\end{tabular}\n",
            encoding="utf-8")

    sel_path = RES / "selection.csv"
    if sel_path.exists():
        sel = pd.read_csv(sel_path)
        sel = sel[sel.dataset == "tartanair"]
        rows = []
        for r in sel.itertuples():
            crit = ("--" if r.use_case == "Стабилизация" else "max") if not np.isfinite(r.c_min) else f"$\\ge{_num(r.c_min)}$"
            tau = f"{r.tau:g}".replace(".", "{,}")
            head = f"{r.use_case} ({r.mode}) & {tau} & {r.budget_ms:g} & {PLATFORM_RU[r.platform]} & {crit}"
            if not r.n_candidates:
                rows.append(head + r" & \multicolumn{7}{c}{нет кандидатов} \\")
                continue
            epe_choice = TEX_NAMES.get(r.choice_EPE, r.choice_EPE) if isinstance(r.choice_EPE, str) else "--"
            c_choice = TEX_NAMES.get(r.choice_C, r.choice_C) if isinstance(r.choice_C, str) else "--"
            rows.append(f"{head} & {c_choice} & {_num(r.C_choice)} & "
                        f"{_num(r.latency_choice, 1)} & {epe_choice} & {_num(r.C_of_EPE_choice)} & "
                        f"{_num(r.latency_EPE_choice, 1)} & {TEX_NAMES.get(r.choice_fastest, r.choice_fastest)} \\\\")
        (TAB / "selection.tex").write_text(
            "\\begin{tabular}{lrrlllrrlrrl}\n\\toprule\n"
            " & & & & & \\multicolumn{3}{c}{Выбор по методике} & \\multicolumn{3}{c}{Выбор по EPE} & По времени \\\\\n"
            "Сценарий & $\\tau^*$ & $T$, мс & Стенд & Критерий & метод & $C$ & p95, мс & метод & $C$ & p95, мс & метод \\\\\n"
            "\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")

    st_path, tr_path = RES / "usecase_stabilization_summary.csv", RES / "usecase_tracking_summary.csv"
    if st_path.exists() and tr_path.exists():
        tracking_table(df)
        st = pd.read_csv(st_path)
        tr = pd.read_csv(tr_path).set_index("method")
        g1 = st[st.gap == 1].set_index("method").reindex(METHODS)
        g4 = st[st.gap == 4].set_index("method").reindex(METHODS)
        ms = [m for m in METHODS if m in g1.index.dropna()]
        c1 = _bold_best(g1.gain_db.reindex(ms).tolist(), 2)
        c4 = _bold_best(g4.gain_db.reindex(ms).tolist(), 2)
        sv = _bold_best(tr.survival.reindex(ms).tolist(), 3)
        has_s = "sampson_median" in tr
        sm = _bold_best(tr.sampson_median.reindex(ms).tolist(), 2, higher=False) if has_s else ["--"] * len(ms)
        sp = _bold_best(tr.sampson_p90.reindex(ms).tolist(), 2, higher=False) if has_s else ["--"] * len(ms)
        coverage1 = [_num(v * 100, 1) for v in g1.coverage.reindex(ms)]
        coverage4 = [_num(v * 100, 1) for v in g4.coverage.reindex(ms)]
        rows = [" & ".join((TEX_NAMES.get(m, m), a, b, f, g, c, d, e)) + r" \\"
                for m, a, b, c, d, e, f, g in zip(ms, c1, c4, sv, sm, sp, coverage1, coverage4)]
        (TAB / "usecases.tex").write_text(
            "\\begin{tabular}{lrrrrrrr}\n\\toprule\n"
            " & \\multicolumn{2}{c}{$\\Delta$PSNR, дБ} & \\multicolumn{2}{c}{Покрытие, \\%} & \\multicolumn{3}{c}{Трекинг, 30 шагов} \\\\\n"
            "Метод & шаг 1 & шаг 4 & шаг 1 & шаг 4 & доля треков & Сэмпсон, мед. & Сэмпсон, p90 \\\\\n\\midrule\n" + "\n".join(rows)
            + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")

    px_path, ml_path = RES / "fb_pixel_level.csv", RES / "fb_method_level.csv"
    if px_path.exists() and ml_path.exists():
        px = pd.read_csv(px_path)
        ml = pd.read_csv(ml_path)
        rows = []
        for ds in [d for d in GT_SETS if d in set(px.dataset)]:
            p = px[px.dataset == ds]
            k1, k3 = ml[ml.dataset == ds].set_index("tau").loc[[1, 3]].itertuples()
            coverage = f"{_num(100 * k1.coverage_min, 1)}--{_num(100 * k1.coverage_max, 1)}"
            rows.append(f"{TITLES[ds]} & {_num(p.spearman_px.median(), 2)} & {_num(p.spearman_px.min(), 2)}--"
                        f"{_num(p.spearman_px.max(), 2)} & {_num(p.auroc_epe3.median(), 2)} & "
                        f"{coverage} & {_num(k1.kendall, 2)} / {_num(k1.kendall_all, 2)} & "
                        f"{_num(k3.kendall, 2)} / {_num(k3.kendall_all, 2)} \\\\")
        (TAB / "fb.tex").write_text(
            "\\begin{tabular}{lrrrrrr}\n\\toprule\n"
            " & \\multicolumn{3}{c}{Уровень пикселей} & \\multicolumn{3}{c}{Уровень методов} \\\\\n"
            "Набор & $\\rho_S$ (мед.) & $\\rho_S$ (диапазон) & AUROC & Покрытие, \\% & $\\tau_K$, $C(1)$ & $\\tau_K$, $C(3)$ \\\\\n"
            "\\midrule\n" + "\n".join(rows) + "\n\\bottomrule\n\\end{tabular}\n", encoding="utf-8")


def main():
    FIG.mkdir(exist_ok=True)
    df = summarize()
    fig_curves(REPORT_DATASETS, "curves", sparse=False)
    fig_curves(REPORT_DATASETS, "sparse", sparse=True)
    if not df.empty:
        fig_strata(df)
        rank_inversion(df)
        scene_intervals()
        sparse_dense_ranks(df)
        fb_analysis(df)
        pareto(df)
        threshold = usecases(df)
        selection_report(df, threshold)
        latex_tables(df)
    print(df.round(3).to_string())


if __name__ == "__main__":
    main()
