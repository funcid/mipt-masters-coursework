"""Held-out calibration and matched-coordinate resolution sweep for C(tau)."""

import argparse
from ast import literal_eval
from collections import defaultdict
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch
from tqdm import tqdm

from ofbench import datasets, methods, metrics
from ofbench.basalt import BasaltSE2

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "results"
SCALES = (1.0, 0.75, 0.5, 0.375)
DATASETS = tuple(datasets.GT_DATASETS)
SCORE_CAP = 10
SEED = 932


def pair_group(name):
    return name.rsplit("/", 1)[0]


def split_dataset(dataset):
    """Keep whole Sintel scenes or TartanAir trajectories out of calibration."""
    rng = np.random.default_rng(SEED)
    groups = defaultdict(list)
    for pair, _ in datasets.GT_INDEXES[dataset]():
        groups[pair_group(pair)].append(pair)
    expected = 23 if dataset.startswith("sintel") else 8 if dataset == "tartanair" else 200
    if len(groups) != expected:
        raise ValueError(f"{dataset}: expected {expected} groups, found {len(groups)}")

    keys = sorted(groups)
    n_cal_groups, cal_cap, test_cap = (4, 4, 5) if dataset.startswith("sintel") else (
        (2, 8, 10) if dataset == "tartanair" else (20, 1, 1)
    )
    perm = rng.permutation(keys)
    cal = set(perm[:n_cal_groups])
    if dataset == "kitti15":
        keys = sorted(perm[:n_cal_groups + 72])
    rows = []
    for group in keys:
        split, cap = ("calibration", cal_cap) if group in cal else ("test", test_cap)
        # Thin the already extracted TartanAir frame pairs across time by their
        # frame IDs. The gap within each pair is still one frame.
        eligible = ([p for p in groups[group] if int(p.rsplit("/", 1)[1]) % 64 == 0]
                    if dataset == "tartanair" else groups[group])
        for pair in sorted(rng.choice(eligible, min(cap, len(eligible)), replace=False)):
            rows.append(dict(dataset=dataset, split=split, group=group, pair=pair))
    return rows


def candidates(sparse):
    """Default first (also the deterministic tie-breaker); no test-set adaptation."""
    if sparse:
        yield "PyrLK-default", methods.PyrLK(opencv_defaults=True), [{}]
        yield "PyrLK-tuned", methods.PyrLK(), [
            {"winSize": (w, w), "maxLevel": level}
            for w, level in [(21, 3), (15, 2), (25, 3), (31, 3), (31, 4)]
        ]
        yield "Basalt-SE2", BasaltSE2(), [
            dict(levels=level, max_iters=iters, max_recovered_dist2=fb**2)
            for level, iters, fb in [(3, 5, 0.2), (2, 5, 0.2), (3, 10, 0.2), (3, 5, 0.5), (3, 10, 1.0)]
        ]
        return
    yield "Farneback", methods.Farneback(), [
        {}, dict(winsize=9, levels=4), dict(winsize=21, levels=5),
        dict(winsize=31, levels=6), dict(winsize=21, levels=5, iterations=5, poly_n=7, poly_sigma=1.5),
    ]
    for preset in methods.DIS.PRESETS:
        model = methods.DIS(preset)
        scale = model.dis.getFinestScale()
        iters = model.dis.getGradientDescentIterations()
        yield model.name, model, [
            {}, dict(finest_scale=max(0, scale - 1)), dict(finest_scale=scale + 1),
            dict(finest_scale=max(0, scale - 1), gradient_iters=iters * 2),
        ]
    for size in ("small", "large"):
        yield f"RAFT-{size}", methods.TorchvisionRAFT(size), [{"iters": n} for n in (12, 6, 24)]
    for size in ("S", "M"):
        model = methods.SEARAFT(size)
        yield model.name, model, [{"iters": n} for n in dict.fromkeys((model.iters, 2, 8))]
    yield "NeuFlow-V2", methods.NeuFlowV2(), [
        dict(iters_s16=coarse, iters_s8=fine) for coarse, fine in [(1, 8), (1, 4), (1, 12), (2, 8)]
    ]


def configure(model, params):
    if isinstance(model, methods.DIS):
        return methods.DIS(model.name.split("-", 1)[1], **params)
    if isinstance(model, methods.Farneback):
        return methods.Farneback(**params)
    if isinstance(model, methods.PyrLK):
        return methods.PyrLK(opencv_defaults=not params, **params)
    for key, value in params.items():
        setattr(model, key, value)
    return model


def in_frame(points, w, h):
    return ((points >= 0) & (points <= [w - 1, h - 1])).all(-1)


def native_points(sample):
    pts = methods.shi_tomasi(sample.img1)
    xy = pts.astype(int)
    x, y = xy.T
    gt = sample.flow[y, x]
    h, w = sample.valid.shape
    ok = sample.valid[y, x] & in_frame(pts + gt, w, h)
    return pts[ok], gt[ok]


def resize_pair(img1, img2, scale):
    h, w = img1.shape[:2]
    if scale == 1:
        return img1, img2, np.ones(2, np.float32)
    w1, h1 = round(w * scale), round(h * scale)
    return (
        cv2.resize(img1, (w1, h1), interpolation=cv2.INTER_AREA),
        cv2.resize(img2, (w1, h1), interpolation=cv2.INTER_AREA),
        np.array((w1 / w, h1 / h), np.float32),
    )


def map_centers(pts, scale_xy):
    return (pts + 0.5) * scale_xy - 0.5


def flow_native(flow, native_wh, scale_xy):
    h, w = flow.shape[:2]
    if (w, h) == native_wh:
        return flow
    return cv2.resize(flow, native_wh, interpolation=cv2.INTER_LINEAR) / scale_xy


def error(diff):
    with np.errstate(over="ignore", invalid="ignore"):
        epe = np.linalg.norm(diff, axis=-1)
    return np.where(np.isfinite(epe), epe, np.inf)


def point_error_from_track(model, img1, img2, pts, gt, scale_xy):
    if not len(pts):
        return np.empty((0, 2), np.float32)
    # Pixel centers at the native edge may map slightly beyond the first/last
    # center at small scales. Keep their representatives inside the working grid.
    h1, w1 = img1.shape[:2]
    p1 = np.clip(map_centers(pts, scale_xy), 0, [w1 - 1, h1 - 1]).astype(np.float32)
    p2, ok = model.track(img1, img2, p1)
    diff = (p2 - p1) / scale_xy - gt
    diff[~(ok & in_frame(p2, w1, h1))] = np.inf
    return diff


def score(errors):
    """Exact normalized area under C(tau) up to SCORE_CAP, incl. failed tracks."""
    return np.maximum(0, 1 - errors / SCORE_CAP).sum(dtype=np.float64)


def hist(errors):
    # Keep errors at bin boundaries on the high side, even in float32.
    return metrics.histogram(errors.astype(np.float64))


def calibration_samples(row_by_ds):
    for dataset, pairs in row_by_ds.items():
        for sample in datasets.GT_DATASETS[dataset](select=pairs):
            pts, gt = native_points(sample)
            yield dataset, sample, pts, gt


def calibrate(source, method_grid, sparse):
    # Caching only calibration inputs lets test pairs be streamed once per scale
    # sweep, while weights and checkpoint downloads are reused.
    samples = list(calibration_samples(source))
    rows, selected = [], {}
    for name, model, configs in tqdm(method_grid, desc="calibrate"):
        method_rows = []
        for index, cfg in enumerate(configs):
            current = configure(model, cfg)
            accum = {dataset: np.zeros(2) for dataset in source}
            for dataset, sample, pts, gt_pts in samples:
                if sparse:
                    diff = point_error_from_track(current, sample.img1, sample.img2, pts, gt_pts, 1)
                else:
                    flow = current.flow(sample.img1, sample.img2)
                    # Deterministic native-pixel subsample for tuning only.
                    mask = sample.valid[::4, ::4]
                    diff = (flow[::4, ::4] - sample.flow[::4, ::4])[mask]
                epe = error(diff)
                accum[dataset] += (score(epe), len(epe))
            values = {dataset: float(total / count) for dataset, (total, count) in accum.items()}
            method_rows.append(dict(method=name, candidate=index, params=cfg, **values,
                                    auc10=float(np.mean(list(values.values())))))
        best = max(method_rows, key=lambda row: row["auc10"])["candidate"]
        rows.extend({**row, "selected": row["candidate"] == best} for row in method_rows)
        selected[name] = configure(model, configs[best])
    return selected, rows


def evaluate(dataset, pairs, selected, sparse):
    result = defaultdict(list)
    for sample in tqdm(datasets.GT_DATASETS[dataset](select=pairs), total=len(pairs), desc=dataset):
        result["pair"].append(sample.name)
        h, w = sample.valid.shape
        result["native_wh"].append((w, h))
        pts, gt = native_points(sample)
        xi, yi = pts.astype(int).T
        for scale in SCALES:
            img1, img2, xy = resize_pair(sample.img1, sample.img2, scale)
            for name, model in selected.items():
                by_mode = {}
                if sparse:
                    by_mode["points"] = point_error_from_track(model, img1, img2, pts, gt, xy)
                else:
                    fw = flow_native(model.flow(img1, img2), (w, h), xy)
                    diff = fw - sample.flow
                    by_mode["dense"] = diff[sample.valid]
                    by_mode["points"] = diff[yi, xi]
                for mode, diff in by_mode.items():
                    base_epe = error(diff)
                    key = f"{name}/{scale:g}/{mode}"
                    result[f"{key}/native"].append(hist(base_epe).astype(np.int32))
                    work_epe = base_epe if scale == 1 else error(diff * xy)
                    result[f"{key}/working"].append(hist(work_epe).astype(np.int32))
                    result[f"{key}/missing"].append(int((~np.isfinite(base_epe)).sum()))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=["dense", "sparse"])
    parser.add_argument("--datasets", nargs="+", choices=DATASETS, default=DATASETS,
                        help="evaluate only these datasets; calibration still uses all four")
    parser.add_argument("--reuse-calibration", action="store_true", help="reuse completed settings for the same split")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    if args.family == "dense":
        torch.set_num_threads(1)
    manifest = pd.DataFrame([row for dataset in DATASETS for row in split_dataset(dataset)])
    manifest_path = RES / f"resolution_manifest_{args.family}.csv"
    tuning_path = RES / f"resolution_tuning_{args.family}.csv"
    sparse = args.family == "sparse"
    if args.reuse_calibration:
        old_manifest = pd.read_csv(manifest_path, dtype=str)
        if not old_manifest.equals(manifest):
            raise ValueError("The pair split changed; recalibrate before evaluation")
        tuning = pd.read_csv(tuning_path)
        saved = tuning.loc[tuning.selected].set_index("method").params
        selected = {}
        for name, model, configs in candidates(sparse):
            params = literal_eval(saved[name])
            if params not in configs:
                raise ValueError(f"{name}: the tuning grid changed; recalibrate before evaluation")
            selected[name] = configure(model, params)
    else:
        cal = {ds: set(manifest.loc[(manifest.dataset == ds) & (manifest.split == "calibration"), "pair"]) for ds in DATASETS}
        selected, tuning_rows = calibrate(cal, candidates(sparse), sparse)
        manifest.to_csv(manifest_path, index=False)
        pd.DataFrame(tuning_rows).to_csv(tuning_path, index=False)
    raw = RES / "raw"
    raw.mkdir(exist_ok=True)
    for dataset in args.datasets:
        pairs = set(manifest.loc[(manifest.dataset == dataset) & (manifest.split == "test"), "pair"])
        acc = evaluate(dataset, pairs, selected, sparse)
        np.savez_compressed(raw / f"resolution_{dataset}_{args.family}.npz", **acc)


if __name__ == "__main__":
    main()
