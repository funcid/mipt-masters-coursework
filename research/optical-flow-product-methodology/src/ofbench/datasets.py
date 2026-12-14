"""Unified loaders: every GT dataset yields Sample(img1, img2, flow, valid, occ)."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2] / "data"

TAG_FLO = 202021.25


@dataclass
class Sample:
    name: str
    img1: np.ndarray  # HxWx3 uint8 RGB
    img2: np.ndarray
    flow: np.ndarray  # HxWx2 float32
    valid: np.ndarray  # HxW bool
    occ: np.ndarray | None = None  # HxW bool, True = occluded


def read_rgb(path):
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(path)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)


def read_flo(path):
    with open(path, "rb") as f:
        tag = np.fromfile(f, np.float32, 1)[0]
        if tag != TAG_FLO:
            raise ValueError(f"bad .flo tag in {path}")
        w, h = np.fromfile(f, np.int32, 2)
        data = np.fromfile(f, np.float32, 2 * w * h)
    return data.reshape(h, w, 2)


def read_kitti_flow(path):
    raw = cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(np.float32)
    raw = raw[:, :, ::-1]  # BGR -> (u, v, valid)
    flow = (raw[:, :, :2] - 2**15) / 64.0
    return flow, raw[:, :, 2] > 0


def sintel_index(root=ROOT / "sintel"):
    flow_dir = root / "training" / "flow"
    if not flow_dir.is_dir():
        raise FileNotFoundError(flow_dir)
    for path in sorted(flow_dir.glob("*/*.flo")):
        yield f"{path.parent.name}/{int(path.stem.split('_')[1]):04d}", path


def sintel(split_pass="clean", root=ROOT / "sintel", *, select=None):
    base = root / "training"
    for name, flo in sintel_index(root):
        if select is not None and name not in select:
            continue
        scene, frame = name.split("/")
        idx = int(frame)
        f1 = base / split_pass / scene / f"frame_{idx:04d}.png"
        f2 = base / split_pass / scene / f"frame_{idx + 1:04d}.png"
        occ_path = base / "occlusions" / scene / f"frame_{idx:04d}.png"
        inv_path = base / "invalid" / scene / f"frame_{idx:04d}.png"
        flow = read_flo(flo)
        valid = np.ones(flow.shape[:2], bool)
        if inv_path.exists():
            valid &= cv2.imread(str(inv_path), cv2.IMREAD_GRAYSCALE) == 0
        occ = cv2.imread(str(occ_path), cv2.IMREAD_GRAYSCALE) > 0 if occ_path.exists() else None
        yield Sample(name, read_rgb(f1), read_rgb(f2), flow, valid, occ)


def kitti_index(root=ROOT / "kitti15"):
    for path in sorted((root / "training" / "flow_occ").glob("*_10.png")):
        yield path.stem[:-3], path


def kitti(root=ROOT / "kitti15", *, select=None):
    base = root / "training"
    for stem, occ_png in kitti_index(root):
        if select is not None and stem not in select:
            continue
        flow, valid = read_kitti_flow(occ_png)
        _, valid_noc = read_kitti_flow(base / "flow_noc" / occ_png.name)
        occ = valid & ~valid_noc
        yield Sample(
            stem,
            read_rgb(base / "image_2" / f"{stem}_10.png"),
            read_rgb(base / "image_2" / f"{stem}_11.png"),
            flow,
            valid,
            occ,
        )


def tartanair_index(root=ROOT / "tartanair"):
    for flow_path in sorted(root.glob("*/*/*/flow/*_flow.npy")):
        yield "/".join((*flow_path.parts[-5:-2], flow_path.stem.split("_")[0])), flow_path


def tartanair(root=ROOT / "tartanair", *, select=None):
    for name, flow_path in tartanair_index(root):
        if select is not None and name not in select:
            continue
        traj_dir = flow_path.parents[1]
        a, b = flow_path.stem.split("_")[:2]
        flow = np.load(flow_path).astype(np.float32)
        mask_path = flow_path.with_name(f"{a}_{b}_mask.npy")
        valid = np.isfinite(flow).all(-1) & (np.abs(flow) < 1e3).all(-1)
        mask = np.load(mask_path)
        # V1 masks combine several invalidity reasons; use the publisher's
        # convention (0 = valid), not a guessed separation by mask code.
        valid &= mask == 0
        yield Sample(
            name,
            read_rgb(traj_dir / "image_left" / f"{a}_left.png"),
            read_rgb(traj_dir / "image_left" / f"{b}_left.png"),
            flow,
            valid,
            None,
        )


GT_DATASETS = {
    "sintel_clean": lambda **kw: sintel("clean", **kw),
    "sintel_final": lambda **kw: sintel("final", **kw),
    "kitti15": kitti,
    "tartanair": tartanair,
}

GT_INDEXES = {
    "sintel_clean": sintel_index,
    "sintel_final": sintel_index,
    "kitti15": kitti_index,
    "tartanair": tartanair_index,
}


# ---------------- Real onboard sequences without GT flow ----------------


def euroc_frames(seq, root=ROOT / "euroc"):
    hits = sorted(root.glob(f"**/{seq}/mav0/cam0/data"))
    if not hits:
        raise FileNotFoundError(f"EuRoC sequence {seq} not found under {root}")
    return sorted(hits[0].glob("*.png"))


def uzhfpv_frames(seq, root=ROOT / "uzhfpv"):
    seq_dir = root / seq
    left = seq_dir / "left_images.txt"
    if left.exists():
        names = [ln.split()[-1] for ln in left.read_text().splitlines() if ln and not ln.startswith("#")]
        return [seq_dir / n for n in names]
    return sorted((seq_dir / "img").glob("image_0_*.png"), key=lambda p: int(p.stem.split("_")[-1]))


REAL_SEQUENCES = {
    "euroc/MH_01_easy": lambda: euroc_frames("MH_01_easy"),
    "euroc/MH_04_difficult": lambda: euroc_frames("MH_04_difficult"),
    "euroc/MH_05_difficult": lambda: euroc_frames("MH_05_difficult"),
    "uzhfpv/indoor_forward_3": lambda: uzhfpv_frames("indoor_forward_3"),
    "uzhfpv/indoor_forward_7": lambda: uzhfpv_frames("indoor_forward_7"),
    "uzhfpv/outdoor_forward_1": lambda: uzhfpv_frames("outdoor_forward_1"),
}


def real_pairs(frames, stride=5, limit=200, gap=1):
    """Pairs (t, t+gap) every `stride` frames; with `limit`, spread uniformly over the whole sequence."""
    idx = list(range(0, len(frames) - gap, stride))
    if limit and len(idx) > limit:
        idx = [idx[i] for i in np.linspace(0, len(idx) - 1, limit).astype(int)]
    for i in idx:
        yield frames[i].stem, read_rgb(frames[i]), read_rgb(frames[i + gap])
