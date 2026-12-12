"""Product use cases on real onboard footage.

stabilization : global homography from the flow, warp the next frame and
                compare PSNR on the intersection of methods' valid supports.
tracking      : Shi-Tomasi points tracked through a window with a 1 px FB check
                (as in VIO front-ends); survival and, on EuRoC, the Sampson
                epipolar error of each surviving track against GT poses.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import yaml
from scipy.spatial.transform import Rotation, Slerp
from tqdm import tqdm

from ofbench import datasets, methods

OUT = Path(__file__).resolve().parents[2] / "results"
FB_THRESHOLD = 1.0


def bilinear(field, pts):
    x = pts[:, 0].astype(np.float32).reshape(-1, 1)
    y = pts[:, 1].astype(np.float32).reshape(-1, 1)
    return np.stack(
        [cv2.remap(field[..., c], x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE).ravel() for c in range(2)], 1
    )


def inside(pts, shape, margin=2):
    h, w = shape[:2]
    return (pts[:, 0] >= margin) & (pts[:, 0] < w - margin) & (pts[:, 1] >= margin) & (pts[:, 1] < h - margin)


def step(m, img1, img2, pts):
    """One tracking step with forward-backward check; returns new points and alive mask."""
    if len(pts) == 0:
        return pts, np.zeros(0, bool)
    if m.kind == "sparse":
        p2, ok = m.track(img1, img2, pts)
        pb, okb = m.track(img2, img1, p2)
        ok &= okb
    else:
        fw = m.flow(img1, img2)
        bw = m.flow(img2, img1)
        p2 = pts + bilinear(fw, pts)
        pb = p2 + bilinear(bw, p2)
        ok = np.ones(len(pts), bool)
    ok &= np.linalg.norm(pb - pts, axis=1) < FB_THRESHOLD
    ok &= inside(p2, img1.shape)
    return p2, ok


def psnr(a, b, mask):
    mse = np.mean((a[mask].astype(np.float32) - b[mask].astype(np.float32)) ** 2)
    return 10 * np.log10(255.0**2 / max(mse, 1e-6))


def stabilization(seq, models, n_pairs, stride, gap):
    frames = datasets.REAL_SEQUENCES[seq]()
    rows = []
    pairs = datasets.real_pairs(frames, stride=stride, limit=n_pairs, gap=gap)
    for stem, img1, img2 in tqdm(pairs, desc=f"stab {seq} gap{gap}", total=n_pairs):
        g1, g2 = methods.gray(img1), methods.gray(img2)
        h, w = g1.shape
        ys, xs = np.mgrid[4:h:8, 4:w:8]
        grid = np.stack([xs.ravel(), ys.ravel()], 1).astype(np.float32)
        ones = np.ones_like(g2, dtype=np.float32)
        common = np.ones_like(g1, dtype=bool)
        estimates = {}
        for name, m in models.items():
            if m.kind == "sparse":
                src = methods.shi_tomasi(img1)
                dst, ok = m.track(img1, img2, src)
                src, dst = src[ok], dst[ok]
            else:
                f = m.flow(img1, img2)
                src = grid
                dst = grid + f[grid[:, 1].astype(int), grid[:, 0].astype(int)]
            if len(src) < 8:
                continue
            H, inl = cv2.findHomography(dst, src, cv2.RANSAC, 2.0)
            if H is None:
                continue
            warped = cv2.warpPerspective(g2, H, (w, h))
            mask = cv2.warpPerspective(ones, H, (w, h)) >= 1.0
            if not mask.any():
                continue
            common &= mask
            estimates[name] = (warped, float(mask.mean()), float(inl.mean()))
        evaluable = bool(estimates) and common.any()
        common_coverage = float(common.mean()) if estimates else 0.0
        baseline = psnr(g1, g2, common) if evaluable else np.nan
        for name in models:
            warped, coverage, inliers = estimates.get(name, (None, 0.0, 0.0))
            score = psnr(g1, warped, common) if evaluable and warped is not None else np.nan
            rows.append(dict(seq=seq, gap=gap, pair=stem, method=name, psnr=score, baseline_psnr=baseline,
                             gain_db=score - baseline, coverage=coverage, common_coverage=common_coverage,
                             inliers=inliers))
    return rows


class EurocGeometry:
    """Camera intrinsics, distortion and GT camera poses for one EuRoC sequence."""

    def __init__(self, seq):
        cam_dir = datasets.euroc_frames(seq)[0].parents[1]
        mav0 = cam_dir.parent
        cfg = yaml.safe_load((cam_dir / "sensor.yaml").read_text())
        fu, fv, cu, cv = cfg["intrinsics"]
        self.K = np.array([[fu, 0, cu], [0, fv, cv], [0, 0, 1]])
        self.dist = np.array(cfg["distortion_coefficients"])
        self.T_BS = np.array(cfg["T_BS"]["data"]).reshape(4, 4)
        gt = np.loadtxt(mav0 / "state_groundtruth_estimate0" / "data.csv", delimiter=",", comments="#")
        self.t = gt[:, 0]
        self.p = gt[:, 1:4]
        self.rot = Rotation.from_quat(gt[:, [5, 6, 7, 4]])  # file stores w, x, y, z
        self.slerp = Slerp(self.t, self.rot)

    def pose(self, ts):
        if ts < self.t[0] or ts > self.t[-1]:
            return None
        T = np.eye(4)
        T[:3, :3] = self.slerp([ts]).as_matrix()[0]
        T[:3, 3] = [np.interp(ts, self.t, self.p[:, k]) for k in range(3)]
        return T @ self.T_BS

    def sampson_px(self, ts1, ts2, p1, p2):
        T1, T2 = self.pose(ts1), self.pose(ts2)
        if T1 is None or T2 is None or len(p1) == 0:
            return np.full(len(p1), np.nan), 0.0
        T21 = np.linalg.inv(T2) @ T1
        R, t = T21[:3, :3], T21[:3, 3]
        baseline = float(np.linalg.norm(t))
        tx = np.array([[0, -t[2], t[1]], [t[2], 0, -t[0]], [-t[1], t[0], 0]])
        E = tx @ R
        x1 = cv2.undistortPoints(p1.reshape(-1, 1, 2).astype(np.float64), self.K, self.dist).reshape(-1, 2)
        x2 = cv2.undistortPoints(p2.reshape(-1, 1, 2).astype(np.float64), self.K, self.dist).reshape(-1, 2)
        h1 = np.c_[x1, np.ones(len(x1))]
        h2 = np.c_[x2, np.ones(len(x2))]
        Ex1 = h1 @ E.T
        Etx2 = h2 @ E
        num = np.sum(h2 * Ex1, axis=1) ** 2
        den = Ex1[:, 0] ** 2 + Ex1[:, 1] ** 2 + Etx2[:, 0] ** 2 + Etx2[:, 1] ** 2
        return np.sqrt(num / np.maximum(den, 1e-12)) * self.K[0, 0], baseline


def tracking(seq, models, n_windows, length):
    frames = datasets.REAL_SEQUENCES[seq]()
    geo = EurocGeometry(seq.split("/")[1]) if seq.startswith("euroc/") else None
    starts = np.linspace(0, len(frames) - length - 1, n_windows + 2)[1:-1].astype(int)
    rows = []
    for s0 in tqdm(starts, desc=f"track {seq}"):
        imgs = [datasets.read_rgb(frames[s0 + k]) for k in range(length + 1)]
        p0 = methods.shi_tomasi(imgs[0], max_corners=300)
        for name, m in models.items():
            pts, alive = p0.copy(), np.ones(len(p0), bool)
            for k in range(1, length + 1):
                new, ok = step(m, imgs[k - 1], imgs[k], pts[alive])
                idx = np.flatnonzero(alive)
                pts[idx] = new
                alive[idx[~ok]] = False
                row = dict(seq=seq, start=int(s0), method=name, k=k, n0=len(p0), alive=int(alive.sum()))
                if geo is not None and k in (1, 5, 10, 20, length):
                    ts0 = float(frames[s0].stem)
                    tsk = float(frames[s0 + k].stem)
                    err, base = geo.sampson_px(ts0, tsk, p0[alive], pts[alive])
                    row.update(sampson_median=float(np.nanmedian(err)) if alive.any() else np.nan,
                               sampson_p90=float(np.nanpercentile(err, 90)) if alive.any() else np.nan,
                               baseline_m=base)
                rows.append(row)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", choices=["stabilization", "tracking"])
    ap.add_argument("--seqs", nargs="*", default=list(datasets.REAL_SEQUENCES))
    ap.add_argument("--methods", nargs="*", default=list(methods.FACTORIES))
    ap.add_argument("--pairs", type=int, default=100)
    ap.add_argument("--stride", type=int, default=20)
    ap.add_argument("--gaps", nargs="*", type=int, default=[1, 4])
    ap.add_argument("--windows", type=int, default=8)
    ap.add_argument("--length", type=int, default=30)
    args = ap.parse_args()
    models = {n: methods.build(n) for n in args.methods}
    rows = []
    for seq in args.seqs:
        if args.task == "stabilization":
            for gap in args.gaps:
                rows += stabilization(seq, models, args.pairs, args.stride, gap)
        else:
            rows += tracking(seq, models, args.windows, args.length)
    OUT.mkdir(exist_ok=True)
    out = OUT / f"usecase_{args.task}.csv"
    pd.DataFrame(rows).to_csv(out, index=False)
    print("saved", out)


if __name__ == "__main__":
    main()
