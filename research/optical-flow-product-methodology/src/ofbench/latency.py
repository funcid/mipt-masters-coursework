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


def samples_ms(fn, warmup, reps, sync, inputs=((),)):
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
    return np.asarray(times) * 1e3


def measure(fn, warmup, reps, sync, inputs=((),)):
    return np.percentile(samples_ms(fn, warmup, reps, sync, inputs), [50, 95])


def configs(m):
    if m.family == "neural":
        yield "gpu-fp32", dict(device="cuda", half=False), None
        yield "gpu-fp16", dict(device="cuda", half=True), None
        yield "cpu-1t", dict(device="cpu", half=False), 1
        yield "cpu-4t", dict(device="cpu", half=False), 4
    else:
        yield "cpu-1t", None, 1
        yield "cpu-4t", None, 4


def tracking_inputs(per_sequence=5):
    batches = {}
    for sequence, load_frames in datasets.REAL_SEQUENCES.items():
        pairs = datasets.real_pairs(load_frames(), stride=1, limit=per_sequence)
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


def budget_inputs():
    """Different native pairs, prepared before timing; no file I/O in the measurements."""
    ids = [name for name, _ in datasets.tartanair_index()]
    if len(ids) < 300:
        raise ValueError("Need at least 300 TartanAir pairs for the budget experiment")
    selected = set(np.random.default_rng(42).choice(ids, 300, replace=False))
    yield "dense", "640x480", [(s.img1, s.img2) for s in datasets.tartanair(select=selected)]
    for resolution, pairs in tracking_inputs(per_sequence=100).items():
        yield "sparse", resolution, pairs


def budget_benchmark():
    """Repeat the selection measurements in fp32, preserving the original short runs."""
    rows = []
    for mode, resolution, pairs in budget_inputs():
        if len(pairs) != 300:
            raise ValueError(f"Expected 300 pairs for {mode} {resolution}, got {len(pairs)}")
        np.random.default_rng(42).shuffle(pairs)
        for name in methods.DENSE if mode == "dense" else methods.FACTORIES:
            model = methods.build(name)
            for config, device, threads in configs(model):
                if model.family == "neural" and config != "gpu-fp32":
                    continue
                configure(model, device, threads)
                fn = model.flow if mode == "dense" else lambda a, b, pts: usecases.step(model, a, b, pts)
                times = samples_ms(fn, 10, len(pairs), device is not None, pairs)
                rows.extend(dict(mode=mode, resolution=resolution, method=name, config=config,
                                 trial=i, ms=ms) for i, ms in enumerate(times))
                print(mode, resolution, name, config, np.percentile(times, [50, 95]), flush=True)
            del model
            torch.cuda.empty_cache()
    trials = pd.DataFrame(rows)
    trials.to_csv(OUT / "latency_trials.csv", index=False)
    budget_summary(trials).to_csv(OUT / "latency_budget.csv", index=False)


def budget_summary(trials):
    rows = []
    keys = ["mode", "resolution", "method", "config"]
    for key, group in trials.groupby(keys):
        times = group.ms.to_numpy()
        rng = np.random.default_rng(42)
        boot = np.percentile(rng.choice(times, (5000, len(times))), 95, axis=1)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        rows.append(dict(zip(keys, key), reps=len(times), median_ms=np.median(times),
                         p95_ms=np.percentile(times, 95), lo=lo, hi=hi))
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", nargs="*", default=list(methods.FACTORIES))
    ap.add_argument("--reps", type=int, default=30)
    ap.add_argument("--cpu-reps", type=int, default=5)
    ap.add_argument("--tracking", action="store_true", help="measure a full tracking step including FB rejection")
    ap.add_argument("--budget", action="store_true", help="measure all selection configurations on 300 pairs each")
    args = ap.parse_args()

    OUT.mkdir(exist_ok=True)
    if args.budget:
        budget_benchmark()
        return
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
