"""CPU Numba port of sibling basalt-optical-flow-nn/src/runners/basalt_se2_core.py.

This is not the official Basalt tracker: it retains the sibling's OpenCV
pyramid, clipped patch support and approximate SE(2) exponential.
"""

import math
import operator

import cv2
import numpy as np
from numba import njit
from numba.typed import List


_PATTERN = 0.5 * np.array(
    [
        [-3, 7], [-1, 7], [1, 7], [3, 7],
        [-5, 5], [-3, 5], [-1, 5], [1, 5], [3, 5], [5, 5],
        [-7, 3], [-5, 3], [-3, 3], [-1, 3], [1, 3], [3, 3], [5, 3], [7, 3],
        [-7, 1], [-5, 1], [-3, 1], [-1, 1], [1, 1], [3, 1], [5, 1], [7, 1],
        [-7, -1], [-5, -1], [-3, -1], [-1, -1], [1, -1], [3, -1], [5, -1], [7, -1],
        [-7, -3], [-5, -3], [-3, -3], [-1, -3], [1, -3], [3, -3], [5, -3], [7, -3],
        [-5, -5], [-3, -5], [-1, -5], [1, -5], [3, -5], [5, -5],
        [-3, -7], [-1, -7], [1, -7], [3, -7],
    ],
    dtype=np.float64,
)


def _pyramid(rgb, levels):
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    image = gray.astype(np.uint16) << 8
    result = List()
    result.append(image)
    for _ in range(levels):
        image = cv2.pyrDown(image.astype(np.float32)).astype(np.uint16)
        result.append(image)
    return result


@njit(inline="always")
def _sample(image, x, y):
    h, w = image.shape
    if not (1 <= x < w - 2 and 1 <= y < h - 2):
        return -1.0
    ix, iy = int(x), int(y)
    dx, dy = x - ix, y - iy
    a = (1 - dx) * image[iy, ix] + dx * image[iy, ix + 1]
    b = (1 - dx) * image[iy + 1, ix] + dx * image[iy + 1, ix + 1]
    return (1 - dy) * a + dy * b


@njit
def _build_patch(image, x, y, template, jac):
    total = g0 = g1 = g2 = 0.0
    count = 0
    for i, (px, py) in enumerate(_PATTERN):
        u, v = x + px, y + py
        val = _sample(image, u, v)
        template[i] = val
        if val < 0:
            continue
        # Match the sibling: out-of-bounds central-difference taps are -1.
        gx = 0.5 * (_sample(image, u + 1, v) - _sample(image, u - 1, v))
        gy = 0.5 * (_sample(image, u, v + 1) - _sample(image, u, v - 1))
        gt = -py * gx + px * gy
        jac[i, 0], jac[i, 1], jac[i, 2] = gx, gy, gt
        g0, g1, g2 = g0 + gx, g1 + gy, g2 + gt
        total += val
        count += 1

    if total <= 1e-12 or total / count <= 1e-12:
        return False, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    inv_mean = count / total
    h00 = h11 = h22 = h10 = h20 = h21 = 0.0
    for i in range(len(_PATTERN)):
        if template[i] < 0:
            continue
        weight = template[i] / total
        template[i] *= inv_mean
        a = (jac[i, 0] - g0 * weight) * inv_mean
        b = (jac[i, 1] - g1 * weight) * inv_mean
        c = (jac[i, 2] - g2 * weight) * inv_mean
        jac[i, 0], jac[i, 1], jac[i, 2] = a, b, c
        h00, h11, h22 = h00 + a * a, h11 + b * b, h22 + c * c
        h10, h20, h21 = h10 + a * b, h20 + a * c, h21 + b * c

    # Factor J.T @ J + 1e-8 I once per template; no BLAS/threads per point.
    l00 = math.sqrt(h00 + 1e-8)
    l10, l20 = h10 / l00, h20 / l00
    d11 = (h11 + 1e-8) - l10 * l10
    if not d11 > 0:
        return False, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    l11 = math.sqrt(d11)
    l21 = (h21 - l20 * l10) / l11
    d22 = (h22 + 1e-8) - l20 * l20 - l21 * l21
    if not (d22 > 0 and math.isfinite(d22)):
        return False, (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return True, (l00, l10, l11, l20, l21, math.sqrt(d22))


@njit(inline="always")
def _solve(lower, a, b, c):
    l00, l10, l11, l20, l21, l22 = lower
    a = a / l00
    b = (b - l10 * a) / l11
    c = (c - l20 * a - l21 * b) / l22
    z = c / l22
    y = (b - l21 * z) / l11
    x = (a - l10 * y - l20 * z) / l00
    return x, y, z


@njit
def _track_one(src, dst, x0, y0, max_iters, template, jac, sample):
    c, s = 1.0, 0.0
    x, y = x0, y0
    for level in range(len(src) - 1, -1, -1):
        scale = 2.0 ** level
        x, y = x / scale, y / scale
        valid, lower = _build_patch(src[level], x0 / scale, y0 / scale, template, jac)
        if not valid:
            return False, 0.0, 0.0
        img = dst[level]
        h, w = img.shape
        for _ in range(max_iters):
            total = 0.0
            count = overlap = 0
            for i, (px, py) in enumerate(_PATTERN):
                val = _sample(img, (c * px - s * py) + x, (s * px + c * py) + y)
                sample[i] = val
                if val >= 0:
                    total += val
                    count += 1
                    overlap += template[i] >= 0
            if total <= 1e-12 or overlap <= len(_PATTERN) // 2:
                return False, 0.0, 0.0

            a = b = d = 0.0
            for i in range(len(_PATTERN)):
                if sample[i] >= 0 and template[i] >= 0:
                    residual = count * sample[i] / total - template[i]
                    a -= jac[i, 0] * residual
                    b -= jac[i, 1] * residual
                    d -= jac[i, 2] * residual
            dx, dy, da = _solve(lower, a, b, d)
            if not (abs(dx) < 1e6 and abs(dy) < 1e6 and abs(da) < 1e6):
                return False, 0.0, 0.0
            x += c * dx - s * dy
            y += s * dx + c * dy
            ca, sa = math.cos(da), math.sin(da)
            c, s = c * ca - s * sa, s * ca + c * sa
            if not (2 <= x < w - 2 and 2 <= y < h - 2):
                return False, 0.0, 0.0
        x, y = x * scale, y * scale
    return True, x, y


@njit(cache=True)
def _track_pair(src, dst, points, max_iters, max_recovered_dist2):
    output = np.zeros_like(points)
    ok = np.zeros(len(points), dtype=np.bool_)
    fb = np.full(len(points), np.inf)
    template = np.empty(len(_PATTERN))
    jac = np.empty((len(_PATTERN), 3))
    sample = np.empty(len(_PATTERN))
    for i, (x0, y0) in enumerate(points):
        forward, x, y = _track_one(src, dst, x0, y0, max_iters, template, jac, sample)
        if not forward:
            continue
        back, rx, ry = _track_one(dst, src, x, y, max_iters, template, jac, sample)
        dist2 = (rx - x0) ** 2 + (ry - y0) ** 2
        if back and dist2 < max_recovered_dist2:
            output[i, 0], output[i, 1] = x, y
            ok[i] = True
            fb[i] = math.sqrt(dist2)
    return output, ok, fb


class BasaltSE2:
    """Track common subpixel keypoints (xy) in two RGB uint8 images."""

    name = "Basalt-SE2"
    kind = "sparse"
    family = "classical"
    gpu = False

    def __init__(self, levels=3, max_iters=5, max_recovered_dist2=0.04):
        self.levels = operator.index(levels)
        self.max_iters = operator.index(max_iters)
        self.max_recovered_dist2 = float(max_recovered_dist2)
        if self.levels < 0 or self.max_iters < 1 or not self.max_recovered_dist2 >= 0:
            raise ValueError("expected levels >= 0, max_iters >= 1 and max_recovered_dist2 >= 0")

    def track(self, img1_rgb, img2_rgb, pts):
        """Return float64 xy coordinates and a bool mask; rejected coordinates are zero."""
        p2, ok, _ = self.track_with_fb(img1_rgb, img2_rgb, pts)
        return p2, ok

    def track_with_fb(self, img1_rgb, img2_rgb, pts):
        """Also return internal forward-backward distance in pixels (inf for rejects).

        Use this instead of calling ``track`` again in the reverse direction
        when computing forward-backward metrics.
        """
        points = np.ascontiguousarray(pts, dtype=np.float64).reshape(-1, 2)
        if not len(points):
            return points.copy(), np.empty(0, dtype=bool), np.empty(0, dtype=np.float64)
        for img in (img1_rgb, img2_rgb):
            if img.ndim != 3 or img.shape[2] != 3 or img.dtype != np.uint8 or not img.size:
                raise ValueError("expected non-empty HxWx3 RGB uint8 images")
        return _track_pair(
            _pyramid(img1_rgb, self.levels),
            _pyramid(img2_rgb, self.levels),
            points,
            self.max_iters,
            self.max_recovered_dist2,
        )
