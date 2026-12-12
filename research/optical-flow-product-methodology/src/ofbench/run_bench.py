"""Run all methods over a GT dataset or a real sequence and store per-pair histograms.

GT datasets  -> results/raw/<dataset>.npz : dense EPE histograms per stratum, FB histograms,
                (EPE, FB) pixel samples, sparse point EPE / FB at Shi-Tomasi corners.
Real (no GT) -> results/raw/<seq>.npz     : FB histograms (dense and sparse) only.
"""

import argparse
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from tqdm import tqdm

from ofbench import datasets, methods, metrics

OUT = Path(__file__).resolve().parents[2] / "results" / "raw"
N_SAMPLE_PX = 2000


def sample_at(field, pts):
    h, w = field.shape[:2]
    xi = np.clip(np.round(pts[:, 0]).astype(int), 0, w - 1)
    yi = np.clip(np.round(pts[:, 1]).astype(int), 0, h - 1)
    return field[yi, xi]


def dense_point_track(flow_fw, flow_bw, pts):
    """Dense flow read at keypoints, plus point-wise FB error."""
    p2 = pts + sample_at(flow_fw, pts)
    back = p2 + sample_at(flow_bw, p2)
    return p2, np.linalg.norm(back - pts, axis=1)


def timed(fn, *args):
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    t = time.perf_counter()
    out = fn(*args)
    if torch.cuda.is_available():
        torch.cuda.synchronize()
    return out, time.perf_counter() - t


def run_gt(dataset, names, limit, stride):
    models = {n: methods.build(n) for n in names}
    acc = defaultdict(list)
    rng = np.random.default_rng(0)
    samples = datasets.GT_DATASETS[dataset]()
    for i, s in enumerate(tqdm(samples, desc=dataset)):
        if i % stride:
            continue
        if limit and len(acc["pair"]) >= limit:
            break
        acc["pair"].append(s.name)
        pts = methods.shi_tomasi(s.img1)
        gt_pts = sample_at(s.flow, pts)
        ok_gt = sample_at(s.valid.astype(np.uint8), pts).astype(bool)
        pts, gt_pts = pts[ok_gt], gt_pts[ok_gt]
        acc["n_points"].append(len(pts))
        for name, m in models.items():
            if m.kind == "sparse":
                (p2, ok), dt = timed(m.track, s.img1, s.img2, pts)
                pb, okb = m.track(s.img2, s.img1, p2)
                epe_p = np.linalg.norm(p2 - pts - gt_pts, axis=1)
                fb_p = np.linalg.norm(pb - pts, axis=1)
                epe_p[~ok] = np.inf
                fb_p[~(ok & okb)] = np.inf
                acc[f"{name}/sparse_hist"].append(metrics.histogram(epe_p))
                acc[f"{name}/sparse_fb_hist"].append(metrics.histogram(fb_p))
                acc[f"{name}/sparse_fail"].append(int((~ok).sum()))
                acc[f"{name}/time"].append(dt)
                continue
            fw, dt = timed(m.flow, s.img1, s.img2)
            bw = m.flow(s.img2, s.img1)
            hist, sums, fl, epe = metrics.pair_stats(fw, s.flow, s.valid, s.occ)
            fb, inside = metrics.fb_error(fw, bw)
            fb_mask = s.valid & inside
            acc[f"{name}/hist"].append(hist.astype(np.int32))
            acc[f"{name}/sums"].append(sums)
            acc[f"{name}/fl"].append(fl)
            acc[f"{name}/fb_hist"].append(metrics.histogram(fb[fb_mask]).astype(np.int32))
            idx = np.flatnonzero(fb_mask)
            pick = rng.choice(idx, min(N_SAMPLE_PX, len(idx)), replace=False)
            sample = np.full((N_SAMPLE_PX, 2), np.nan, np.float32)
            sample[: len(pick)] = np.stack([epe.ravel()[pick], fb.ravel()[pick]], 1)
            acc[f"{name}/epe_fb"].append(sample)
            p2, fb_p = dense_point_track(fw, bw, pts)
            acc[f"{name}/sparse_hist"].append(metrics.histogram(np.linalg.norm(p2 - pts - gt_pts, axis=1)))
            acc[f"{name}/sparse_fb_hist"].append(metrics.histogram(fb_p))
            acc[f"{name}/time"].append(dt)
    return acc


def run_real(seq, names, limit, stride, gap):
    models = {n: methods.build(n) for n in names}
    acc = defaultdict(list)
    frames = datasets.REAL_SEQUENCES[seq]()
    pairs = datasets.real_pairs(frames, stride=stride, limit=limit, gap=gap)
    for stem, img1, img2 in tqdm(pairs, desc=seq, total=limit):
        acc["pair"].append(stem)
        acc["n_pixels"].append(img1.shape[0] * img1.shape[1])
        pts = methods.shi_tomasi(img1)
        acc["n_points"].append(len(pts))
        for name, m in models.items():
            if m.kind == "sparse":
                (p2, ok), dt = timed(m.track, img1, img2, pts)
                pb, okb = m.track(img2, img1, p2)
                fb_p = np.linalg.norm(pb - pts, axis=1)
                fb_p[~(ok & okb)] = np.inf
                acc[f"{name}/sparse_fb_hist"].append(metrics.histogram(fb_p))
                acc[f"{name}/sparse_fail"].append(int((~ok).sum()))
                acc[f"{name}/time"].append(dt)
                continue
            fw, dt = timed(m.flow, img1, img2)
            bw = m.flow(img2, img1)
            fb, inside = metrics.fb_error(fw, bw)
            acc[f"{name}/fb_hist"].append(metrics.histogram(fb[inside]).astype(np.int32))
            _, fb_p = dense_point_track(fw, bw, pts)
            acc[f"{name}/sparse_fb_hist"].append(metrics.histogram(fb_p))
            acc[f"{name}/mag"].append(float(np.median(np.linalg.norm(fw, axis=-1))))
            acc[f"{name}/time"].append(dt)
    return acc


def save(acc, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **{k: np.asarray(v) for k, v in acc.items()})
    print("saved", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="GT dataset key or real sequence key (e.g. euroc/MH_01_easy)")
    ap.add_argument("--methods", nargs="*", default=list(methods.FACTORIES))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--stride", type=int, default=1)
    ap.add_argument("--gap", type=int, default=1, help="frame gap for real sequences (emulates a lower frame rate)")
    args = ap.parse_args()
    name = args.target.replace("/", "__")
    if args.target in datasets.GT_DATASETS:
        acc = run_gt(args.target, args.methods, args.limit, args.stride)
    else:
        acc = run_real(args.target, args.methods, args.limit or 200, args.stride, args.gap)
        if args.gap > 1:
            name += f"__gap{args.gap}"
    save(acc, OUT / f"{name}.npz")


if __name__ == "__main__":
    main()
