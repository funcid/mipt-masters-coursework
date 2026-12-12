"""Latency of every method at fixed resolutions.

Configurations: GPU fp32, GPU fp16 (neural only), CPU with 1 and 4 threads
(a proxy for an onboard ARM computer; absolute numbers on Jetson/RK3588 differ).
The flow-only comparison uses a TartanAir pair. With --tracking, measure
the bidirectional tracking step on real EuRoC and UZH-FPV frames.
"""

import argparse
import time
from pathlib import Path

import cv2
import numpy as np
import pandas as pd
import torch

from ofbench import datasets, methods, usecases

OUT = Path(__file__).resolve().parents[2] / "results"
RESOLUTIONS = {"640x480": (640, 480), "1024x436": (1024, 436)}


def measure(fn, warmup, reps, sync, inputs=((),)):
    for i in range(warmup):
        fn(*inputs[i % len(inputs)])
    times = []
    for i in range(reps):
        args = inputs[i % len(inputs)]
        if sync:
            torch.cuda.synchronize()
        t = time.perf_counter()
        fn(*args)
        if sync:
            torch.cuda.synchronize()
        times.append(time.perf_counter() - t)
    return np.median(times) * 1e3, np.percentile(times, 95) * 1e3


def configs(m):
    if m.family == "neural":
        yield "gpu-fp32", dict(device="cuda", half=False), None
        yield "gpu-fp16", dict(device="cuda", half=True), None
        yield "cpu-1t", dict(device="cpu", half=False), 1
        yield "cpu-4t", dict(device="cpu", half=False), 4
    else:
        yield "cpu-1t", None, 1
        yield "cpu-4t", None, 4


def tracking_inputs():
    batches = {}
    for sequence, load_frames in datasets.REAL_SEQUENCES.items():
        pairs = datasets.real_pairs(load_frames(), stride=1, limit=5)
        for _, a, b in pairs:
            h, w = a.shape[:2]
            pts = methods.shi_tomasi(a, max_corners=300)
            if len(pts):
                batches.setdefault(f"{w}x{h}", []).append((a, b, pts))
    return batches


def configure(m, dev, threads):
    cv2.setNumThreads(threads or 0)
    if threads:
        torch.set_num_threads(threads)
    if dev:
        m.to(**dev)


def tracking_latency(names, reps):
    batches = tracking_inputs()
    rows = []
    for name in names:
        m = methods.build(name)
        for cfg, dev, threads in configs(m):
            gpu = dev is not None and dev["device"] == "cuda"
            if m.family == "neural" and not gpu:
                # The single-call CPU measurements already exceed the tracking budget.
                continue
            configure(m, dev, threads)
            for res_name, pairs in batches.items():
                med, p95 = measure(lambda a, b, pts: usecases.step(m, a, b, pts), 5, reps, gpu, inputs=pairs)
                rows.append(dict(method=name, resolution=res_name, config=cfg, median_ms=med, p95_ms=p95,
                                 pairs=len(pairs), reps=reps))
                print(f"{name:14s} {res_name:9s} {cfg:9s} tracking {med:7.2f} ms (p95 {p95:.2f})", flush=True)
        del m
        torch.cuda.empty_cache()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", nargs="*", default=list(methods.FACTORIES))
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--cpu-reps", type=int, default=5)
    ap.add_argument("--tracking", action="store_true", help="measure a full tracking step including FB rejection")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    if args.tracking:
        path = OUT / "latency_tracking.csv"
        pd.DataFrame(tracking_latency(args.methods, args.reps)).to_csv(path, index=False)
        print("saved", path)
        return

    s = next(datasets.tartanair())
    rows = []
    for name in args.methods:
        m = methods.build(name)
        for res_name, (w, h) in RESOLUTIONS.items():
            a = cv2.resize(s.img1, (w, h), interpolation=cv2.INTER_AREA)
            b = cv2.resize(s.img2, (w, h), interpolation=cv2.INTER_AREA)
            pts = methods.shi_tomasi(a)
            call = (lambda: m.track(a, b, pts)) if m.kind == "sparse" else (lambda: m.flow(a, b))
            for cfg, dev, threads in configs(m):
                configure(m, dev, threads)
                gpu = dev is not None and dev["device"] == "cuda"
                reps = args.reps if gpu or m.family == "classical" else args.cpu_reps
                warm = 3 if reps > 5 else 1
                med, p95 = measure(call, warm, reps, sync=gpu)
                rows.append(dict(method=name, resolution=res_name, config=cfg, median_ms=med, p95_ms=p95))
                print(f"{name:14s} {res_name:9s} {cfg:9s} {med:9.2f} ms (p95 {p95:.2f})", flush=True)
        del m
        torch.cuda.empty_cache()
    pd.DataFrame(rows).to_csv(OUT / "latency.csv", index=False)
    print("saved", OUT / "latency.csv")


if __name__ == "__main__":
    main()
