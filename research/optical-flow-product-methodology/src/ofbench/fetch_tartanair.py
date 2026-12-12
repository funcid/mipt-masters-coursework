"""Partial download of TartanAir (v1) from the HuggingFace mirror.

The archives are tens of GB each, so members are read from the remote zip
through HTTP range requests and only the sampled frame pairs are extracted.
"""

import argparse
import re
import zipfile
from pathlib import Path

from huggingface_hub import HfFileSystem

REPO = "datasets/theairlabcmu/tartanair"
ENVS = ["abandonedfactory", "neighborhood", "seasidetown", "soulcity"]
LEVELS = ["Easy", "Hard"]


def open_remote_zip(fs, env, level, kind):
    return zipfile.ZipFile(fs.open(f"{REPO}/{env}/{level}/{kind}.zip", "rb", block_size=2**20))


def pick_pairs(flow_names, traj, step, limit):
    pat = re.compile(rf"(^|/){traj}/flow/(\d{{6}})_(\d{{6}})_flow\.npy$")
    pairs = []
    for name in flow_names:
        m = pat.search(name)
        if m:
            pairs.append((name, m.group(2), m.group(3)))
    pairs.sort(key=lambda p: p[1])
    return pairs[::step][:limit]


def extract(zf, member, dst):
    if dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(zf.read(member))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--traj", default="P001")
    ap.add_argument("--step", type=int, default=8)
    ap.add_argument("--limit", type=int, default=50)
    args = ap.parse_args()

    fs = HfFileSystem()
    for env in ENVS:
        for level in LEVELS:
            zflow = open_remote_zip(fs, env, level, "flow_flow")
            names = zflow.namelist()
            traj = args.traj
            if not any(f"/{traj}/flow/" in n for n in names):
                traj = sorted({n.split("/flow/")[0].split("/")[-1] for n in names if "/flow/" in n})[0]
            pairs = pick_pairs(names, traj, args.step, args.limit)
            zmask = open_remote_zip(fs, env, level, "flow_mask")
            zimg = open_remote_zip(fs, env, level, "image_left")
            mask_names = set(zmask.namelist())
            img_names = {n.split("/")[-1]: n for n in zimg.namelist() if f"/{traj}/" in n}
            base = args.out / env / level / traj
            for flow_member, a, b in pairs:
                extract(zflow, flow_member, base / "flow" / f"{a}_{b}_flow.npy")
                mask_member = flow_member.replace("_flow.npy", "_mask.npy")
                if mask_member in mask_names:
                    extract(zmask, mask_member, base / "flow" / f"{a}_{b}_mask.npy")
                for idx in (a, b):
                    extract(zimg, img_names[f"{idx}_left.png"], base / "image_left" / f"{idx}_left.png")
            print(f"{env}/{level}/{traj}: {len(pairs)} pairs", flush=True)


if __name__ == "__main__":
    main()
