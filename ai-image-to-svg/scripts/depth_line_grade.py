#!/usr/bin/env python3
"""Grade line width by estimated depth (configurable bands and layer counts).

Uniform line width is part of the "vector taste". This pass breaks it
deterministically in the raster layer: lines are split into depth bands
from a monocular depth estimate, far lines are shaved thinner and near
lines are grown thicker.

Depth model: Depth Anything V2 Small, ONNX (~99 MB), not bundled.
Download once:
  curl -L -o da2_small.onnx \
    https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx
Requires: numpy, opencv-python-headless, onnxruntime, pillow.

Usage:
  python3 depth_line_grade.py INPUT OUTPUT [--model da2_small.onnx]
                              [--bands 3] [--shave-layers 1] [--grow-layers 1]
                              [--dark-sum 330] [--line-max-dist 7]
                              [--bg-tolerance 110] [--debug-crop crop.png]
                              [--transparent]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import estimate_background_color, key_color_background_mask  # noqa: E402


def estimate_depth(img_rgb: np.ndarray, model_path: str) -> np.ndarray:
    import onnxruntime as ort

    h, w = img_rgb.shape[:2]
    w2 = 518
    h2 = max(14, int(round(518 * h / w / 14)) * 14)
    im = cv2.resize(img_rgb, (w2, h2)).astype(np.float32) / 255.0
    im = (im - np.array([0.485, 0.456, 0.406], np.float32)) / np.array(
        [0.229, 0.224, 0.225], np.float32
    )
    x = im.transpose(2, 0, 1)[None].astype(np.float32)
    sess = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
    d = sess.run(None, {sess.get_inputs()[0].name: x})[0][0]
    d = cv2.resize(d, (w, h))
    lo, hi = np.percentile(d, 2), np.percentile(d, 98)
    return np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)


def grade(
    flat_rgb: np.ndarray,
    depth: np.ndarray,
    char_mask: np.ndarray,
    dark_sum: int = 330,
    line_max_dist: float = 7.0,
    bands: int = 3,
    shave_layers: int = 1,
    grow_layers: int = 1,
) -> np.ndarray:
    if bands < 2:
        raise ValueError("bands must be >= 2")

    dark = (flat_rgb.astype(np.int32).sum(axis=2) < dark_sum) & char_mask
    dist = cv2.distanceTransform(dark.astype(np.uint8), cv2.DIST_L2, 5)
    line = dark & (dist <= line_max_dist)
    if not np.any(line):
        return flat_rgb.copy()

    fill = cv2.inpaint(flat_rgb, line.astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA)
    linecol = cv2.inpaint(
        flat_rgb, (~line).astype(np.uint8) * 255, 3, cv2.INPAINT_TELEA
    )

    dvals = depth[line]
    percentiles = np.linspace(0, 100, bands + 1)[1:-1]
    thresholds = np.percentile(dvals, percentiles)
    band = np.zeros(depth.shape, np.uint8)
    for idx, t in enumerate(thresholds, start=1):
        band[depth > t] = idx

    out = flat_rgb.copy()
    far_band = 0
    near_band = bands - 1

    # Shave farthest band (outer layers only)
    if shave_layers > 0:
        shave_radius = 1.4 + max(0, shave_layers - 1) * 1.0
        shave = line & (band == far_band) & (dist <= shave_radius)
        out[shave] = fill[shave]

    # Grow nearest band iteratively
    if grow_layers > 0:
        kernel = np.ones((3, 3), np.uint8)
        grown_u8 = line.astype(np.uint8)
        for _ in range(grow_layers):
            grown_u8 = cv2.dilate(grown_u8, kernel)
        grown = (grown_u8 > 0) & char_mask & (band == near_band)
        add = grown & ~line
        out[add] = linecol[add]

    return out


def make_debug_crop(
    before_rgb: np.ndarray, after_rgb: np.ndarray, crop_size: int = 256
) -> Image.Image:
    """Create a side-by-side zoomed crop around the region with largest change."""
    diff = np.abs(before_rgb.astype(np.int32) - after_rgb.astype(np.int32)).sum(axis=2)
    h, w = diff.shape
    cs = min(crop_size, h, w)
    if diff.max() > 0:
        # Smooth diff to locate dense change area
        heat = cv2.GaussianBlur(diff.astype(np.float32), (0, 0), sigmaX=max(3.0, cs / 8))
        cy, cx = np.unravel_index(np.argmax(heat), heat.shape)
    else:
        cy, cx = h // 2, w // 2

    y0 = max(0, min(h - cs, int(cy) - cs // 2))
    x0 = max(0, min(w - cs, int(cx) - cs // 2))
    c_before = before_rgb[y0 : y0 + cs, x0 : x0 + cs]
    c_after = after_rgb[y0 : y0 + cs, x0 : x0 + cs]
    sep = np.full((cs, 4, 3), 255, dtype=np.uint8)
    joined = np.concatenate([c_before, sep, c_after], axis=1)
    return Image.fromarray(joined)


def main() -> int:
    ap = argparse.ArgumentParser(description="Grade line width by monocular depth.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--model", default="da2_small.onnx")
    ap.add_argument("--bands", type=int, default=3)
    ap.add_argument("--shave-layers", type=int, default=1)
    ap.add_argument("--grow-layers", type=int, default=1)
    ap.add_argument("--dark-sum", type=int, default=330)
    ap.add_argument("--line-max-dist", type=float, default=7.0)
    ap.add_argument("--bg-tolerance", type=int, default=110)
    ap.add_argument("--debug-crop", help="save side-by-side before/after crop PNG")
    ap.add_argument(
        "--transparent",
        action="store_true",
        help="output RGBA PNG with key-color background removed",
    )
    args = ap.parse_args()

    arr = np.asarray(Image.open(args.input).convert("RGB"))
    bgc = estimate_background_color(arr)
    bg_mask = key_color_background_mask(arr, bg_rgb=bgc, tolerance=args.bg_tolerance)
    char = ~bg_mask

    depth = estimate_depth(arr, args.model)
    out = grade(
        arr,
        depth,
        char,
        dark_sum=args.dark_sum,
        line_max_dist=args.line_max_dist,
        bands=args.bands,
        shave_layers=args.shave_layers,
        grow_layers=args.grow_layers,
    )

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    if args.transparent:
        rgba = np.dstack([out, np.where(char, 255, 0).astype(np.uint8)])
        Image.fromarray(rgba, mode="RGBA").save(out_p)
    else:
        Image.fromarray(out).save(out_p)

    if args.debug_crop:
        crop_p = Path(args.debug_crop)
        crop_p.parent.mkdir(parents=True, exist_ok=True)
        make_debug_crop(arr, out).save(crop_p)
        print("crop:", crop_p)

    print("written:", out_p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
