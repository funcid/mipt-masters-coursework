"""Optical flow methods behind one interface.

Dense methods: flow(img1, img2) -> HxWx2 float32 (RGB uint8 input).
Sparse method (PyrLK): track(img1, img2, pts) -> (pts2, ok).
"""

import json
import sys
from argparse import Namespace
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn.functional as F
from torchvision.models.optical_flow import Raft_Large_Weights, Raft_Small_Weights, raft_large, raft_small

THIRD_PARTY = Path(__file__).resolve().parents[2] / "third_party"
# SEA-RAFT and NeuFlow are plain repos, not packages: their modules must be on sys.path before import.
sys.path.insert(0, str(THIRD_PARTY / "SEA-RAFT" / "core"))
sys.path.insert(0, str(THIRD_PARTY / "NeuFlow_v2"))
from NeuFlow.backbone_v7 import ConvBlock  # noqa: E402
from NeuFlow.neuflow import NeuFlow  # noqa: E402
from raft import RAFT as SeaRAFT  # noqa: E402

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


def gray(img):
    return cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)


def shi_tomasi(img, max_corners=1000):
    pts = cv2.goodFeaturesToTrack(gray(img), maxCorners=max_corners, qualityLevel=0.01, minDistance=8, blockSize=7)
    return np.zeros((0, 2), np.float32) if pts is None else pts.reshape(-1, 2)


class Method:
    name = ""
    kind = "dense"
    family = "classical"
    gpu = False

    def flow(self, img1, img2):
        raise NotImplementedError

    def to(self, device):
        return self


class Farneback(Method):
    name = "Farneback"

    def __init__(self, **overrides):
        self.params = dict(pyr_scale=0.5, levels=5, winsize=15, iterations=3, poly_n=5, poly_sigma=1.2, flags=0)
        self.params.update(overrides)

    def flow(self, img1, img2):
        return cv2.calcOpticalFlowFarneback(gray(img1), gray(img2), None, **self.params)


class DIS(Method):
    PRESETS = {
        "ultrafast": cv2.DISOPTICAL_FLOW_PRESET_ULTRAFAST,
        "fast": cv2.DISOPTICAL_FLOW_PRESET_FAST,
        "medium": cv2.DISOPTICAL_FLOW_PRESET_MEDIUM,
    }

    def __init__(self, preset, finest_scale=None, gradient_iters=None):
        self.name = f"DIS-{preset}"
        self.dis = cv2.DISOpticalFlow_create(self.PRESETS[preset])
        if finest_scale is not None:
            self.dis.setFinestScale(finest_scale)
        if gradient_iters is not None:
            self.dis.setGradientDescentIterations(gradient_iters)

    def flow(self, img1, img2):
        return self.dis.calc(gray(img1), gray(img2), None)


class PyrLK(Method):
    name = "PyrLK"
    kind = "sparse"
    params = dict(winSize=(21, 21), maxLevel=3, criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01))

    def __init__(self, opencv_defaults=False, **overrides):
        self.params = {**({} if opencv_defaults else type(self).params), **overrides}

    def track(self, img1, img2, pts):
        if len(pts) == 0:
            return pts, np.zeros(0, bool)
        p2, st, _ = cv2.calcOpticalFlowPyrLK(gray(img1), gray(img2), pts.reshape(-1, 1, 2), None, **self.params)
        return p2.reshape(-1, 2), st.reshape(-1).astype(bool)


class TorchMethod(Method):
    family = "neural"
    gpu = True
    multiple = 8

    def __init__(self):
        self.device = DEVICE
        self.half = False

    def to(self, device, half=False):
        self.device = torch.device(device)
        self.half = half and self.device.type == "cuda"
        self.model.to(self.device)
        return self

    def tensor(self, img):
        return torch.from_numpy(img).permute(2, 0, 1)[None].float().to(self.device)

    def pad(self, t):
        h, w = t.shape[-2:]
        ph = (-h) % self.multiple
        pw = (-w) % self.multiple
        return F.pad(t, (0, pw, 0, ph), mode="replicate"), (h, w)

    @torch.no_grad()
    def flow(self, img1, img2):
        t1, (h, w) = self.pad(self.tensor(img1))
        t2, _ = self.pad(self.tensor(img2))
        with torch.autocast(self.device.type, dtype=torch.float16, enabled=self.half):
            out = self.forward(t1, t2)
        return out[0, :, :h, :w].float().permute(1, 2, 0).cpu().numpy()


class TorchvisionRAFT(TorchMethod):
    def __init__(self, size, iters=12):
        super().__init__()
        self.name = f"RAFT-{size}"
        self.iters = iters
        if size == "large":
            self.model = raft_large(weights=Raft_Large_Weights.C_T_V2)
        else:
            self.model = raft_small(weights=Raft_Small_Weights.C_T_V2)
        self.model.eval().to(self.device)

    def forward(self, t1, t2):
        return self.model(t1 / 127.5 - 1.0, t2 / 127.5 - 1.0, num_flow_updates=self.iters)[-1]


class SEARAFT(TorchMethod):
    URLS = {"S": "MemorySlices/Tartan-C-T432x960-S", "M": "MemorySlices/Tartan-C-T432x960-M"}

    def __init__(self, size, iters=None):
        super().__init__()
        self.name = f"SEA-RAFT-{size}"
        cfg = json.loads((THIRD_PARTY / "SEA-RAFT" / "config" / "eval" / f"sintel-{size}.json").read_text())
        args = Namespace(**cfg)
        self.model = SeaRAFT.from_pretrained(self.URLS[size], args=args)
        self.iters = args.iters if iters is None else iters
        self.model.eval().to(self.device)

    def forward(self, t1, t2):
        return self.model(t1, t2, iters=self.iters, test_mode=True)["flow"][-1]


class NeuFlowV2(TorchMethod):
    name = "NeuFlow-V2"
    multiple = 16

    def __init__(self, weights="neuflow_things.pth", iters_s16=1, iters_s8=8):
        super().__init__()
        self.iters_s16 = iters_s16
        self.iters_s8 = iters_s8
        self.model = NeuFlow()
        ckpt = torch.load(THIRD_PARTY / "NeuFlow_v2" / weights, map_location="cpu")
        self.model.load_state_dict(ckpt["model"], strict=True)
        self._fuse_bn()
        self.model.eval().to(self.device)
        self._shape = None

    def _fuse_bn(self):
        for m in self.model.modules():
            if type(m) is ConvBlock:
                m.conv1 = _fuse_conv_bn(m.conv1, m.norm1)
                m.conv2 = _fuse_conv_bn(m.conv2, m.norm2)
                delattr(m, "norm1")
                delattr(m, "norm2")
                m.forward = m.forward_fuse

    def to(self, device, half=False):
        super().to(device, half)
        self.model.half() if self.half else self.model.float()
        self._shape = None
        return self

    @torch.no_grad()
    def flow(self, img1, img2):
        t1, (h, w) = self.pad(self.tensor(img1[..., ::-1].copy()))  # NeuFlow is trained on BGR (cv2.imread)
        t2, _ = self.pad(self.tensor(img2[..., ::-1].copy()))
        dtype = torch.half if self.half else torch.float
        t1, t2 = t1.to(dtype), t2.to(dtype)
        shape = (t1.shape[-2], t1.shape[-1], self.device.type, self.half)
        if shape != self._shape:
            self.model.init_bhwd(1, shape[0], shape[1], self.device, amp=self.half)
            self._shape = shape
        out = self.model(t1, t2, iters_s16=self.iters_s16, iters_s8=self.iters_s8)[-1]
        return out[0, :, :h, :w].float().permute(1, 2, 0).cpu().numpy()


def _fuse_conv_bn(conv, bn):
    fused = torch.nn.Conv2d(
        conv.in_channels, conv.out_channels, conv.kernel_size, conv.stride, conv.padding, conv.dilation, conv.groups, bias=True
    ).requires_grad_(False)
    w_conv = conv.weight.clone().view(conv.out_channels, -1)
    w_bn = torch.diag(bn.weight.div(torch.sqrt(bn.eps + bn.running_var)))
    fused.weight.copy_(torch.mm(w_bn, w_conv).view(fused.weight.shape))
    b_conv = torch.zeros(conv.weight.shape[0]) if conv.bias is None else conv.bias
    b_bn = bn.bias - bn.weight.mul(bn.running_mean).div(torch.sqrt(bn.running_var + bn.eps))
    fused.bias.copy_(torch.mm(w_bn, b_conv.reshape(-1, 1)).reshape(-1) + b_bn)
    return fused


FACTORIES = {
    "Farneback": Farneback,
    "DIS-ultrafast": lambda: DIS("ultrafast"),
    "DIS-fast": lambda: DIS("fast"),
    "DIS-medium": lambda: DIS("medium"),
    "PyrLK": PyrLK,
    "RAFT-small": lambda: TorchvisionRAFT("small"),
    "RAFT-large": lambda: TorchvisionRAFT("large"),
    "SEA-RAFT-S": lambda: SEARAFT("S"),
    "SEA-RAFT-M": lambda: SEARAFT("M"),
    "NeuFlow-V2": NeuFlowV2,
}

DENSE = [k for k in FACTORIES if k != "PyrLK"]


def build(name):
    return FACTORIES[name]()
