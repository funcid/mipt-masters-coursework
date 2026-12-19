"""Separate train/validation control for frozen dense models on FlyingChairs."""

import argparse

import cv2
import numpy as np
import pandas as pd
from tqdm import tqdm

from ofbench import analyze, datasets, methods
from ofbench.fetch_chairs import DEST, sample_ids
from ofbench.resolution import error, flow_native, resize_pair

PAIRS = analyze.RES / "chairs_pairs.csv"
SCALES = (1., .5)


def evaluate():
    ids = sample_ids((DEST / "FlyingChairs_train_val.txt").read_bytes())
    models = {name: methods.build(name) for name in analyze.DENSE}
    for pair, split in tqdm(ids.items(), mininterval=15):
        a, b = (datasets.read_rgb(DEST / f"{pair}_img{i}.ppm") for i in (1, 2))
        gt = datasets.read_flo(DEST / f"{pair}_flow.flo")
        if gt.shape != (384, 512, 2) or not np.isfinite(gt).all():
            raise ValueError(f"Invalid flow for {pair}")
        for scale in SCALES:
            first, second, xy = resize_pair(a, b, scale)
            for name, model in models.items():
                flow = flow_native(model.flow(first, second), (512, 384), xy)
                epe = error(flow - gt)
                if not np.isfinite(epe).all():
                    raise ValueError(f"Invalid prediction for {pair}/{name}/{scale}")
                yield dict(pair=pair, split=split, method=name, scale=scale,
                           epe=epe.mean(dtype=np.float64), c1=(epe < 1).mean())


def summarize(df):
    # Every pair has the same number of valid pixels. Resample pairs independently
    # between splits, but keep methods and scales paired within each split.
    if df.groupby("pair").split.nunique().ne(1).any():
        raise ValueError("Train and validation must be disjoint")
    if set(df.split) != {"train", "val"} or not df.c1.between(0, 1).all():
        raise ValueError("Invalid split or fraction")
    rng = np.random.default_rng(2026)
    means, boot = {}, {}
    expected = pd.MultiIndex.from_product([analyze.DENSE, SCALES])
    for split in ("train", "val"):
        data = df[df.split == split].pivot(index="pair", columns=["method", "scale"], values=["c1", "epe"])
        if not data["c1"].columns.sort_values().equals(expected.sort_values()) or data.isna().any().any():
            raise ValueError("Incomplete FlyingChairs results")
        means[split] = data.mean()
        weights = rng.multinomial(len(data), np.full(len(data), 1 / len(data)), size=5000)
        boot[split] = pd.DataFrame(weights @ data.to_numpy() / len(data), columns=data.columns)
    gap = 100 * (boot["train"]["c1"] - boot["val"]["c1"])
    # Positive values mean better training performance for either metric.
    epe_gap = boot["val"]["epe"] - boot["train"]["epe"]
    observed = 100 * (means["train"]["c1"] - means["val"]["c1"])
    rows = []
    for name in analyze.DENSE:
        for scale in SCALES:
            lo, hi = gap[name, scale].quantile([.025, .975])
            epe_lo, epe_hi = epe_gap[name, scale].quantile([.025, .975])
            train_epe, val_epe = (means[s]["epe", name, scale] for s in ("train", "val"))
            excess = gap[name, scale] - gap["DIS-medium", scale]
            ex_lo, ex_hi = excess.quantile([.025, .975])
            rows.append(dict(method=name, scale=scale,
                             train_c1=means["train"]["c1", name, scale], val_c1=means["val"]["c1", name, scale],
                             train_epe=train_epe, val_epe=val_epe, epe_gap=val_epe - train_epe,
                             epe_lo=epe_lo, epe_hi=epe_hi,
                             gap_pp=observed[name, scale], lo_pp=lo, hi_pp=hi,
                             excess_pp=observed[name, scale] - observed["DIS-medium", scale],
                             excess_lo_pp=ex_lo, excess_hi_pp=ex_hi))
    return pd.DataFrame(rows)


def write_table(summary):
    data = summary.set_index(["method", "scale"])
    lines = [r"\begin{tabular}{lrrcrrc}\toprule",
             r" & \multicolumn{3}{c}{$512\times384$} & \multicolumn{3}{c}{$256\times192$} \\",
             r"Метод & Обуч. & Пров. & $G$ [95\,\%] & Обуч. & Пров. & $G$ [95\,\%] \\\midrule"]
    for method in analyze.DENSE:
        cells = [analyze.TEX_NAMES.get(method, method)]
        for scale in SCALES:
            row = data.loc[method, scale]
            cells.extend([f"{100 * row.train_c1:.2f}", f"{100 * row.val_c1:.2f}",
                          rf"${row.gap_pp:.2f}\;[{row.lo_pp:.2f};\,{row.hi_pp:.2f}]$"])
        lines.append(" & ".join(cells).replace(".", "{,}") + r" \\")
    lines.extend([r"\bottomrule", r"\end{tabular}"])
    (analyze.TAB / "chairs_control.tex").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()
    if not args.report_only:
        cv2.setNumThreads(4)
        pd.DataFrame(evaluate()).to_csv(PAIRS, index=False)
    df = pd.read_csv(PAIRS, dtype={"pair": str})
    counts = df.groupby("split").pair.nunique().to_dict()
    if counts != {"train": 640, "val": 640}:
        raise ValueError(f"Expected 640 pairs per split, got {counts}")
    summary = summarize(df)
    summary.to_csv(analyze.RES / "chairs_control.csv", index=False, float_format="%.9g")
    write_table(summary)
    print(summary.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
