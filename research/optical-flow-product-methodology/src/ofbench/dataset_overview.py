"""Reproduce the dataset table and local frame examples without running flow methods.

From the chapter directory: PYTHONPATH=src python -m ofbench.dataset_overview.
The images retain their source terms (in particular, MPI Sintel requires prior
written permission to share its data). Rights and exact paths are in the CSV.
"""

import argparse
import csv
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from struct import unpack

import matplotlib
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ofbench import datasets

CHAPTER = Path(__file__).resolve().parents[2]
MAG_BINS_PER_PX = 1000
REAL_GAPS = (1, 4)
REAL_LIMIT = 200
TARTANAIR_TRAJECTORIES = {
    f"{scene}/{difficulty}/P001": 39 if (scene, difficulty) == ("seasidetown", "Hard") else 50
    for scene in ("abandonedfactory", "neighborhood", "seasidetown", "soulcity")
    for difficulty in ("Easy", "Hard")
}
REAL_SEQUENCES = {
    "euroc": ("MH_01_easy", "MH_04_difficult", "MH_05_difficult"),
    "uzhfpv": ("indoor_forward_3", "indoor_forward_7", "outdoor_forward_1"),
}
SINTEL_EXAMPLE = "ambush_5/0020"
KITTI_EXAMPLE = "000045"
TARTANAIR_EXAMPLE = "abandonedfactory/Hard/P001/000120"
REAL_EXAMPLES = {
    "euroc": ("MH_04_difficult", "1403638164995097088"),
    "uzhfpv": ("outdoor_forward_1", "image_0_984"),
}


@dataclass(frozen=True)
class Source:
    citation: str
    bibkey: str
    url: str
    frame_rights: str
    rights_url: str


SINTEL = Source(
    "Butler et al. (ECCV 2012); Wulff et al. (ECCV Workshops 2012); "
    "based on Sintel, © Blender Foundation",
    "butler2012sintel",
    "https://sintel.is.tue.mpg.de/",
    "MPI Sintel dataset terms: non-commercial research; prior written permission to share data. "
    "The source film's CC BY 3.0 is not the benchmark license.",
    "https://sintel.is.tue.mpg.de/license",
)


@dataclass(frozen=True)
class Description:
    name: str
    subset: str
    scenario: str
    limitation: str
    source: Source


DESCRIPTIONS = {
    "sintel_clean": Description(
        "Sintel clean", "training; 23 сцены",
        "Анимация: большие смещения, движение персонажей и камеры",
        "Синтетический рендер; освещение и отражения, без эффектов final", SINTEL,
    ),
    "sintel_final": Description(
        "Sintel final", "training; те же 23 сцены и GT",
        "Та же геометрия; смаз движения, глубина резкости, атмосфера",
        "Синтетическая оптика; не модель конкретной камеры", SINTEL,
    ),
    "kitti15": Description(
        "KITTI 2015", "training; левая цветная камера image_2, кадры 10/11",
        "Уличное вождение: движение камеры и транспорта",
        "Лидар + модели сцены/объектов; неполная разметка, не домен БПЛА",
        Source("Menze and Geiger (CVPR 2015)", "menze2015kitti",
               "https://www.cvlibs.net/datasets/kitti/eval_scene_flow.php?benchmark=flow",
               "© KITTI benchmark authors; CC BY-NC-SA 3.0; site specifies academic use.",
               "https://www.cvlibs.net/datasets/kitti/"),
    ),
    "tartanair": Description(
        "TartanAir v1",
        "abandonedfactory, neighborhood, seasidetown, soulcity; Easy/Hard; P001; "
        "левая камера; шаг начала 8 кадров, разрыв внутри пары 1; до 50 пар/траектория",
        "Симуляция навигации: улица/помещение, разные ракурсы и эгодвижение",
        "GT из глубины и поз для статической сцены; разрыв симуляция–реальность",
        Source("Wang et al. (IROS 2020); AirLab", "wang2020tartanair",
               "https://theairlab.org/tartanair-dataset/", "CC BY 4.0 (AirLab terms of use).",
               "https://theairlab.org/tartanair-dataset/#term-of-use"),
    ),
    "euroc": Description(
        "EuRoC MAV", "MH_01_easy, MH_04_difficult, MH_05_difficult; cam0, моно, 20 Гц",
        "Реальный MAV: трекинг и выравнивание кадров в машинном зале",
        "Траектория/ИИУ, но нет GT потока; только помещение, возможны смаз и смена экспозиции",
        Source("Burri et al. (IJRR 2016); ETH Zürich", "burri2016euroc",
               "https://projects.asl.ethz.ch/datasets/euroc-mav/",
               "ETH Research Collection: In Copyright – Non-Commercial Use Permitted (InC-NC 1.0).",
               "https://doi.org/10.3929/ethz-b-000690084"),
    ),
    "uzhfpv": Description(
        "UZH-FPV", "indoor_forward_3, indoor_forward_7, outdoor_forward_1; левый Snapdragon, 30 Гц",
        "Реальный гоночный квадрокоптер: быстрые повороты, зал и улица",
        "Траектория/ИИУ, но нет GT потока; смаз, большие повороты, ограниченный набор трасс",
        Source("Delmerico et al. (ICRA 2019); UZH Robotics and Perception Group", "delmerico2019uzhfpv",
               "https://fpv.ifi.uzh.ch/datasets/", "CC BY-NC-SA 3.0 (UZH-FPV dataset terms).",
               "https://fpv.ifi.uzh.ch/datasets/#license"),
    ),
}


@dataclass(frozen=True)
class Example:
    group: str
    first: Path
    second: Path

    @property
    def pair_id(self):
        return f"{self.group}/{self.first.stem} → {self.second.stem}"


@dataclass
class Counts:
    resolutions: Counter = field(default_factory=Counter)
    gaps: Counter = field(default_factory=Counter)
    pixels: int = 0
    valid: int = 0
    occluded: int | None = None
    histogram: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))

    def record_pair(self, first_wh, second_wh, gap):
        if first_wh != second_wh:
            raise ValueError(f"Different sizes in one pair: {first_wh} and {second_wh}")
        w, h = first_wh
        self.resolutions[(w, h)] += 1
        self.gaps[gap] += 1
        self.pixels += w * h

    def record_gt(self, sample):
        h, w = sample.img1.shape[:2]
        if (sample.flow.shape != (h, w, 2) or sample.valid.shape != (h, w)
                or (sample.occ is not None and sample.occ.shape != (h, w))):
            raise ValueError(f"Missing or misaligned GT/mask: {sample.name}")
        self.record_pair((w, h), sample.img2.shape[:2][::-1], 1)
        self.valid += int(sample.valid.sum())
        if sample.occ is not None:
            self.occluded = (self.occluded or 0) + int(np.count_nonzero(sample.occ & sample.valid))

        flow = sample.flow[sample.valid]
        magnitude = np.hypot(flow[:, 0], flow[:, 1])
        if not np.isfinite(magnitude).all():
            raise ValueError(f"Nonfinite benchmark-valid GT: {sample.name}")
        # All valid pixels contribute, without sampling or clipping. Rounding to
        # the nearest 0.001 px bounds quantile error by 0.0005 px (plus FP error).
        bins = np.rint(magnitude.astype(np.float64) * MAG_BINS_PER_PX).astype(np.int64)
        hist = np.bincount(bins)
        if len(hist) > len(self.histogram):
            self.histogram.resize(len(hist), refcheck=False)
        self.histogram[:len(hist)] += hist

    def quantiles(self):
        cumulative = np.cumsum(self.histogram)
        if cumulative[-1] != self.valid:
            raise ValueError("Histogram does not account for all benchmark-valid pixels")
        # Same order-statistic interpolation as np.quantile(..., method="linear").
        pos = (self.valid - 1) * np.array([0.5, 0.9])
        lower = np.searchsorted(cumulative, np.floor(pos), side="right")
        upper = np.searchsorted(cumulative, np.ceil(pos), side="right")
        return (lower + (upper - lower) * (pos % 1)) / MAG_BINS_PER_PX


@dataclass
class TartanMaskAudit:
    benchmark: Counts = field(default_factory=Counts)
    codes: Counter = field(default_factory=Counter)
    outside: Counter = field(default_factory=Counter)

    def record(self, sample, mask):
        if mask.shape != sample.valid.shape:
            raise ValueError(f"Missing or misaligned TartanAir mask: {sample.name}")
        finite = np.isfinite(sample.flow).all(-1) & (np.abs(sample.flow) < 1e3).all(-1)
        # Preserve the exact legacy mask in the audit even if the bench changes.
        self.benchmark.record_gt(sample_with_masks(sample, finite & (mask != 1), mask >= 10))
        h, w = mask.shape
        y, x = np.ogrid[:h, :w]
        x2, y2 = x + sample.flow[..., 0], y + sample.flow[..., 1]
        outside = (x2 < 0) | (x2 > w - 1) | (y2 < 0) | (y2 > h - 1)
        for code in (0, 1, 10, 100):
            selection = mask == code
            self.codes[code] += int(np.count_nonzero(selection))
            self.outside[code] += int(np.count_nonzero(selection & outside))
        if self.codes.total() != self.benchmark.pixels:
            raise ValueError(f"Unsupported TartanAir mask code: {sample.name}")
        return finite


def sample_with_masks(sample, valid, occ=None):
    return datasets.Sample(sample.name, sample.img1, sample.img2, sample.flow, valid, occ)


def sintel_example(base, render_pass, pair):
    scene, a = pair.split("/")
    folder = base / "training" / render_pass / scene
    return Example(scene, folder / f"frame_{a}.png", folder / f"frame_{int(a) + 1:04d}.png")


def scan_sintel(root):
    base = root / "sintel"
    counts = Counts()
    sequences = Counter()
    # Both renders refer to the same flow and masks on disk. Check final's
    # native image sizes and reuse the per-pixel aggregate from clean.
    for sample in datasets.sintel("clean", root=base):
        scene, a = sample.name.split("/")
        invalid = base / "training" / "invalid" / scene / f"frame_{a}.png"
        if not invalid.is_file() or sample.occ is None:
            raise ValueError(f"Missing Sintel invalid/unmatched mask: {sample.name}")
        counts.record_gt(sample)
        final_pair = sintel_example(base, "final", sample.name)
        native = sample.img1.shape[:2][::-1]
        if png_wh(final_pair.first) != native or png_wh(final_pair.second) != native:
            raise ValueError(f"Sintel final has different native geometry: {sample.name}")
        sequences[scene] += 1
    if len(sequences) != 23 or sequences.total() != 1041:
        raise ValueError(f"Expected 1041 Sintel training pairs in 23 scenes, found {sequences}")
    for render_pass in ("clean", "final"):
        yield f"sintel_{render_pass}", (
            counts, sequences, sintel_example(base, render_pass, SINTEL_EXAMPLE)
        )


def scan_kitti(root):
    counts = Counts()
    base = root / "kitti15"
    pair_ids = set()
    for sample in datasets.kitti(root=base):
        counts.record_gt(sample)
        pair_ids.add(sample.name)
    if pair_ids != {f"{i:06d}" for i in range(200)}:
        raise ValueError("Expected KITTI training IDs 000000 through 000199")
    images = base / "training" / "image_2"
    example = Example("training/image_2", images / f"{KITTI_EXAMPLE}_10.png",
                      images / f"{KITTI_EXAMPLE}_11.png")
    return counts, Counter({"training": len(pair_ids)}), example


def scan_tartanair(root):
    counts = Counts()
    audit = TartanMaskAudit()
    base = root / "tartanair"
    groups = Counter()
    pairs = {
        f"{trajectory}/{8 * i:06d}"
        for trajectory, count in TARTANAIR_TRAJECTORIES.items()
        for i in range(count)
    }
    seen = set()
    example = None
    for sample in datasets.tartanair(root=base, select=pairs):
        group, a = sample.name.rsplit("/", 1)
        b = f"{int(a) + 1:06d}"
        trajectory = base / group
        if sample.name in seen or not (trajectory / "flow" / f"{a}_{b}_flow.npy").is_file():
            raise ValueError(f"Expected exactly one adjacent TartanAir pair for {sample.name}")
        seen.add(sample.name)
        mask = np.load(trajectory / "flow" / f"{a}_{b}_mask.npy")
        finite = audit.record(sample, mask)
        # The provider's public example excludes every nonzero code. The local
        # benchmark mask differs; report it only as a separate audit quantity.
        counts.record_gt(sample_with_masks(sample, finite & (mask == 0)))
        groups[group] += 1
        if sample.name == TARTANAIR_EXAMPLE:
            example = Example(group, trajectory / "image_left" / f"{a}_left.png",
                              trajectory / "image_left" / f"{b}_left.png")
    if seen != pairs:
        raise ValueError(f"Missing {len(pairs - seen)} declared TartanAir pairs: {sorted(pairs - seen)[:6]}")
    return counts, groups, example, audit


@cache
def png_wh(path):
    """Read native dimensions without decompressing the onboard recordings."""
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) != 24 or header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR":
        raise ValueError(f"Not a PNG: {path}")
    return unpack(">II", header[16:])


def real_indices(n_frames, gap):
    n_pairs = n_frames - gap
    if n_pairs < REAL_LIMIT:
        raise ValueError(f"Need {REAL_LIMIT} pairs with gap {gap}; found {n_pairs}")
    # Match the study's real_pairs(..., stride=1, limit=200, gap=gap).
    return np.linspace(0, n_pairs - 1, REAL_LIMIT).astype(int)


def scan_real(root, key):
    get_frames = {"euroc": datasets.euroc_frames, "uzhfpv": datasets.uzhfpv_frames}[key]
    counts = Counts()
    groups = Counter()
    example = None
    for seq in REAL_SEQUENCES[key]:
        frames = get_frames(seq, root=root / key)
        for gap in REAL_GAPS:
            for i in real_indices(len(frames), gap):
                first, second = frames[i], frames[i + gap]
                counts.record_pair(png_wh(first), png_wh(second), gap)
                groups[seq] += 1
                if gap == 1 and (seq, first.stem) == REAL_EXAMPLES[key]:
                    example = Example(seq, first, second)
    if example is None:
        raise ValueError(f"Example for {key} not found among the selected pairs")
    return counts, groups, example


def scan_all(root):
    yield from scan_sintel(root)
    yield "kitti15", scan_kitti(root)
    yield "tartanair", scan_tartanair(root)
    for key in REAL_SEQUENCES:
        yield key, scan_real(root, key)


def summarize(root, key, result):
    counts, groups, example, *audit = result
    widths, heights = zip(*counts.resolutions)
    description = DESCRIPTIONS[key]
    source = description.source
    has_gt = key not in REAL_SEQUENCES
    p50, p90 = counts.quantiles() if has_gt else (None, None)
    has_occ = counts.occluded is not None
    gt_policy = {
        "sintel_clean": "invalid == 0; occ: unmatched",
        "sintel_final": "invalid == 0; occ: unmatched",
        "kitti15": "flow_occ valid; occ: valid(flow_occ) & !valid(flow_noc)",
        "tartanair": "mask == 0; finite, |u| and |v| < 1000 px; no pure occlusion rate inferred",
    }
    row = {
        "dataset": key,
        "subset": description.subset,
        "native_w_min": min(widths),
        "native_w_max": max(widths),
        "native_h_min": min(heights),
        "native_h_max": max(heights),
        "native_wh_pair_counts": "; ".join(
            f"{w}x{h}:{n}" for (w, h), n in sorted(counts.resolutions.items())
        ),
        "n_pairs": counts.gaps.total(),
        "pairs_gap_1": counts.gaps[1],
        "pairs_gap_4": counts.gaps[4],
        "group_pair_counts": "; ".join(f"{group}:{n}" for group, n in sorted(groups.items())),
        "reference_frame_pixels": counts.pixels,
        "gt_valid_pixels": counts.valid if has_gt else None,
        "gt_coverage_pct": f"{100 * counts.valid / counts.pixels:.4f}" if has_gt else None,
        "gt_magnitude_median_px": f"{p50:.3f}" if has_gt else None,
        "gt_magnitude_p90_px": f"{p90:.3f}" if has_gt else None,
        "gt_occluded_pixels": counts.occluded,
        "gt_occluded_pct_of_valid": f"{100 * counts.occluded / counts.valid:.4f}" if has_occ else None,
        "gt_mask_policy": gt_policy.get(key),
        "scenario": description.scenario,
        "limitation": description.limitation,
        "example_pair_id": example.pair_id,
        "example_frame_1": example.first.relative_to(root).as_posix(),
        "example_frame_2": example.second.relative_to(root).as_posix(),
        "citation": source.citation,
        "bibkey": source.bibkey,
        "source_url": source.url,
        "frame_rights": source.frame_rights,
        "rights_url": source.rights_url,
    }
    return row | summarize_tartan_audit(audit[0] if audit else None)


def summarize_tartan_audit(audit):
    p50, p90 = (audit.benchmark.quantiles() if audit else (None, None))
    return {
        "tartan_mask_codes_pixel_counts": "; ".join(
            f"{k}:{n}" for k, n in audit.codes.items()
        ) if audit else None,
        "tartan_outside_by_mask_code_counts": "; ".join(
            f"{k}:{n}" for k, n in audit.outside.items()
        ) if audit else None,
        "tartan_outside_definition": "x+u or y+v outside [0,W-1] x [0,H-1]" if audit else None,
        "tartan_reference_mask_source":
            "https://learn.microsoft.com/en-us/azure/open-datasets/dataset-tartanair-simulation" if audit else None,
        "tartan_legacy_mask_policy": "finite; |u|,|v|<1000; valid: mask != 1; occ label: mask >= 10" if audit else None,
        "tartan_legacy_valid_pixels": audit.benchmark.valid if audit else None,
        "tartan_legacy_coverage_pct": (
            f"{100 * audit.benchmark.valid / audit.benchmark.pixels:.4f}" if audit else None
        ),
        "tartan_legacy_magnitude_median_px": f"{p50:.3f}" if audit else None,
        "tartan_legacy_magnitude_p90_px": f"{p90:.3f}" if audit else None,
        "tartan_legacy_occ_label_pct_of_valid": (
            f"{100 * audit.benchmark.occluded / audit.benchmark.valid:.4f}" if audit else None
        ),
    }


def write_csv(rows, path):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def tex_number(value, decimals):
    return "--" if value is None else f"{float(value):.{decimals}f}".replace(".", "{,}")


def tex_res(row):
    def span(axis):
        lo, hi = row[f"native_{axis}_min"], row[f"native_{axis}_max"]
        return str(lo) if lo == hi else f"({lo}\\text{{--}}{hi})"

    return f"${span('w')}\\!\\times\\!{span('h')}$"


def write_tex(rows, path):
    lines = ["% Generated by python -m ofbench.dataset_overview.",
             "% Парные примеры и права на кадры (относительно data/):"]
    for row in rows:
        lines += [
            f"% {row['dataset']}: {row['example_frame_1']} ; {row['example_frame_2']}",
            f"% {row['citation']} [{row['bibkey']}] ; {row['source_url']}",
            f"% {row['frame_rights']} {row['rights_url']}",
        ]
    lines += [
        r"\begingroup",
        r"\small\setlength{\tabcolsep}{3pt}",
        r"\begin{tabular}{@{}lrrrrr>{\raggedright\arraybackslash}p{.30\linewidth}@{}}",
        r"\toprule",
        r"Набор & $W\times H$ & Пары & GT, \% & p50/p90, px & Occ., \% & Сценарий и ограничение \\",
        r"\midrule",
    ]
    for row in rows:
        desc = DESCRIPTIONS[row["dataset"]]
        median = tex_number(row["gt_magnitude_median_px"], 2)
        p90 = tex_number(row["gt_magnitude_p90_px"], 2)
        values = (
            desc.name, tex_res(row), str(row["n_pairs"]),
            tex_number(row["gt_coverage_pct"], 2),
            "--" if median == "--" else f"{median}/{p90}",
            tex_number(row["gt_occluded_pct_of_valid"], 2),
            f"{desc.scenario}. {desc.limitation}.",
        )
        lines.append(" & ".join(values) + r" \\")
    lines += [
        r"\bottomrule",
        r"\end{tabular}",
        r"\par\smallskip",
        r"\begin{minipage}{\linewidth}\footnotesize",
        r"GT: доля валидных пикселей исходных кадров; p50/p90: квантили модуля GT по всем валидным "
        r"пикселям без ресайза; Occ.: доля помеченных среди валидных. Для Sintel используется маска "
        r"unmatched, для KITTI --- $\texttt{flow\_occ}\setminus\texttt{flow\_noc}$ (по маскам валидности). "
        r"Для TartanAir покрытие и квантили рассчитаны на пикселях с кодом 0; отдельно в CSV показан "
        r"результат по прежней экспериментальной маске. Из кодов не выводится чистая доля окклюзий.",
        r"В EuRoC и UZH-FPV по 600 пар на разрыв 1 и 4 кадра (по 200 из каждой из трёх "
        r"последовательностей); прочерк означает отсутствие эталона потока.",
        r"\end{minipage}",
        r"\endgroup",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_figure(examples, folder, *, local_frames=False):
    with matplotlib.rc_context({"pdf.fonttype": 42, "font.family": "DejaVu Sans"}):
        fig = Figure(figsize=(11, 6.6), layout=None)
        FigureCanvasAgg(fig)
        grid = fig.add_gridspec(3, 2, left=.033, right=.967, bottom=.08, top=.98,
                               wspace=.10, hspace=.23)
        for i, (key, example) in enumerate(examples.items()):
            panel = grid[i // 2, i % 2].subgridspec(2, 2, height_ratios=(.27, 1),
                                                     hspace=.04, wspace=.035)
            title = fig.add_subplot(panel[0, :])
            title.axis("off")
            title.text(0, .90, f"({chr(97 + i)})  {DESCRIPTIONS[key].name}", weight="bold",
                       fontsize=10, va="top")
            title.text(0, .36, example.pair_id, fontsize=8, va="top", color="#3a4855")
            if key.startswith("sintel") and not local_frames:
                ax = fig.add_subplot(panel[1, :])
                ax.axis("off")
                ax.text(.5, .47, "Кадры на официальной странице MPI Sintel\n"
                        "sintel.is.tue.mpg.de", ha="center", va="center", fontsize=9,
                        color="#264777", url=SINTEL.url)
                continue
            for j, path in enumerate((example.first, example.second)):
                ax = fig.add_subplot(panel[1, j])
                ax.imshow(datasets.read_rgb(path), interpolation="antialiased")
                ax.set_anchor("N")
                ax.axis("off")
        fig.text(.033, .058, "Слева: кадр t; справа: кадр t+1. Кадры показаны целиком, без коррекции.",
                 fontsize=8, color="#3a4855")
        fig.text(.033, .039,
                 "Источники: Butler et al. (2012); Menze & Geiger (2015); "
                 "Wang et al. (2020); Burri et al. (2016); Delmerico et al. (2019).",
                 fontsize=8, color="#3a4855")
        fig.text(.033, .020, "Условия: KITTI и UZH-FPV — CC BY-NC-SA 3.0; TartanAir — CC BY 4.0; EuRoC — InC-NC 1.0.",
                 fontsize=8, color="#3a4855")
        base = folder / ("datasets_examples_local" if local_frames else "datasets_examples")
        fig.savefig(base.with_suffix(".pdf"), dpi=250,
                    metadata={"Title": "Examples from the optical-flow study datasets", "CreationDate": None})
        fig.savefig(base.with_suffix(".png"), dpi=250)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=CHAPTER / "data")
    parser.add_argument("--output-root", type=Path, default=CHAPTER)
    args = parser.parse_args()
    root = args.data_root.resolve()
    rows = []
    examples = {}
    for key, result in scan_all(root):
        row = summarize(root, key, result)
        rows.append(row)
        examples[key] = result[2]
        print(f"{key}: {row['n_pairs']} pairs, {row['native_wh_pair_counts']}", flush=True)
    results = args.output_root / "results"
    figures = args.output_root / "figures"
    tables = args.output_root / "paper" / "tables"
    for path in (results, figures, tables):
        path.mkdir(parents=True, exist_ok=True)
    write_figure(examples, figures)
    write_figure(examples, figures, local_frames=True)
    write_csv(rows, results / "dataset_overview.csv")
    write_tex(rows, tables / "dataset_overview.tex")


if __name__ == "__main__":
    main()
