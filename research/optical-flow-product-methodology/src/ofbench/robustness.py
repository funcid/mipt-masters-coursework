"""Matched motion bins and second-frame perturbations on the resolution test pairs."""

import argparse
import hashlib
import json

import cv2
import numpy as np
import pandas as pd
import torch
from tqdm import tqdm

from ofbench import analyze, datasets, methods, resolution as res
from ofbench.basalt import BasaltSE2
from ofbench.fetch_chairs import DEST, sample_ids

DATASETS = (*res.DATASETS, "chairs_val")
SCALES = (1., .5)
CONDITIONS = ("clean", "noise", "blur")
BOUNDS = (1, 2, 5, 10, 20, 40)
TAUS = (.5, 1., 3.)
RAW = res.RES / "raw"


def pair_ids(dataset):
    if dataset == "chairs_val":
        split = sample_ids((DEST / "FlyingChairs_train_val.txt").read_bytes())
        return [i for i, role in split.items() if role == "val"]
    manifest = pd.read_csv(res.RES / "resolution_manifest_dense.csv", dtype=str)
    sparse = pd.read_csv(res.RES / "resolution_manifest_sparse.csv", dtype=str)
    if not manifest.equals(sparse):
        raise ValueError("Incompatible dense and sparse splits")
    return manifest.loc[(manifest.dataset == dataset) & (manifest.split == "test"), "pair"].tolist()


def samples(dataset, ids):
    if dataset != "chairs_val":
        yield from datasets.GT_DATASETS[dataset](select=set(ids))
        return
    for i in ids:
        a, b = (datasets.read_rgb(DEST / f"{i}_img{k}.ppm") for k in (1, 2))
        gt = datasets.read_flo(DEST / f"{i}_flow.flo")
        yield datasets.Sample(i, a, b, gt, np.isfinite(gt).all(axis=-1))


def variants(image, dataset, pair):
    """Use one noise field per pair (shared by the two Sintel renderings)."""
    source = "sintel" if dataset.startswith("sintel_") else dataset
    key = hashlib.sha256(f"2026:{source}:{pair}".encode()).digest()
    rng = np.random.default_rng(int.from_bytes(key[:8], "little"))
    noisy = np.rint(image + rng.normal(0, 10, image.shape)).clip(0, 255).astype(np.uint8)
    blurred = cv2.GaussianBlur(image, (7, 7), 1., borderType=cv2.BORDER_REFLECT_101)
    return image, noisy, blurred


def motion_bins(gt):
    return np.searchsorted(BOUNDS, np.linalg.norm(gt.astype(np.float64), axis=-1), side="right")


def counts(bins, errors):
    """Each row stores the denominator and strict hits for the three tolerances."""
    size = len(BOUNDS) + 1
    return np.column_stack([np.bincount(bins, minlength=size)] +
                           [np.bincount(bins[errors < tau], minlength=size) for tau in TAUS])


def models(family):
    config = json.loads((res.RES / "resolution_selected.json").read_text())
    selected = {}
    for name in methods.DENSE:
        if (name in analyze.NEURAL) == (family == "neural"):
            selected[name] = res.configure(methods.build(name), config[name]["params"])
    if family == "classical":
        selected["PyrLK-default"] = methods.PyrLK(opencv_defaults=True)
        selected["Basalt-SE2"] = BasaltSE2(**config["Basalt-SE2"]["params"])
    return selected


def evaluate(sample, dataset, selected):
    pts, gt = res.native_points(sample)
    xi, yi = pts.astype(int).T
    h, w = sample.valid.shape
    dense_bins = motion_bins(sample.flow[sample.valid])
    point_bins = motion_bins(gt)
    seconds = variants(sample.img2, dataset, sample.name)
    result = {}
    for scale in SCALES:
        for condition, second in zip(CONDITIONS, seconds):
            a, b, xy = res.resize_pair(sample.img1, second, scale)
            for name, model in selected.items():
                key = f"{name}/{scale:g}/{condition}"
                if model.kind == "dense":
                    flow = res.flow_native(model.flow(a, b), (w, h), xy)
                    epe = res.error(flow - sample.flow)
                    result[key + "/dense"] = counts(dense_bins, epe[sample.valid])
                    point_epe = epe[yi, xi]
                else:
                    diff = res.point_error_from_track(model, a, b, pts, gt, xy)
                    point_epe = res.error(diff)
                result[key + "/points"] = counts(point_bins, point_epe)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=["neural", "classical"])
    parser.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS)
    args = parser.parse_args()
    cv2.setNumThreads(1)
    torch.set_num_threads(1)
    selected = models(args.family)
    RAW.mkdir(exist_ok=True)
    for ds in args.datasets:
        ids = pair_ids(ds)
        rows = {}
        for sample in tqdm(samples(ds, ids), desc=ds, total=len(ids), mininterval=30):
            rows[sample.name] = evaluate(sample, ds, selected)
        if set(rows) != set(ids) or len(rows) != len(ids):
            raise ValueError(f"{ds}: incomplete or duplicated pair list")
        arrays = {key: np.stack([rows[i][key] for i in ids]).astype(np.int32) for key in rows[ids[0]]}
        np.savez_compressed(RAW / f"robustness_{ds}_{args.family}.npz", pair=ids, **arrays)
        print(ds, args.family, "saved", len(ids), flush=True)


if __name__ == "__main__":
    main()
