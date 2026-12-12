"""Extract only MPI Sintel training members from the remote zip with parallel range requests."""

import argparse
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import fsspec
from tqdm import tqdm

URL = "https://files.is.tue.mpg.de/sintel/MPI-Sintel-complete.zip"
KEEP = ("training/clean/", "training/final/", "training/flow/", "training/occlusions/", "training/invalid/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    fs = fsspec.filesystem("http")
    with zipfile.ZipFile(fs.open(URL, "rb", block_size=2**20)) as zf:
        members = [m for m in zf.namelist() if m.startswith(KEEP) and not m.endswith("/")]
    todo = [m for m in members if not (args.out / m).exists()]
    print(f"{len(members)} training members, {len(todo)} to fetch", flush=True)

    def worker(chunk):
        with zipfile.ZipFile(fs.open(URL, "rb", block_size=2**20)) as zf:
            for m in chunk:
                dst = args.out / m
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_suffix(dst.suffix + ".part")
                tmp.write_bytes(zf.read(m))
                tmp.replace(dst)
                bar.update(1)

    chunks = [todo[i :: args.workers] for i in range(args.workers)]
    with tqdm(total=len(todo), mininterval=30) as bar, ThreadPoolExecutor(args.workers) as ex:
        list(ex.map(worker, chunks))


if __name__ == "__main__":
    main()
