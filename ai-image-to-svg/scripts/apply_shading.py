#!/usr/bin/env python3
"""Layer-2 PNG shading: transfer the original's luminance field onto
the flat redraw as a smooth multiplicative blend.

The shading field S is the smoothed ratio (original luminance / flat
luminance), normalized per flat color cluster by its median (Srel), so
each part keeps its own base brightness and only the light's variation
is transferred. Two calibrated recipes:

  standard: clamp 0.55-1.5, strength 0.85
  soft:     clamp 0.70-1.25, strength 0.55  (originals with extreme
            lighting - dark scene + face spotlight - blow out at
            standard strength; use soft there)

Base image: the flat REDRAW raster, not an SVG render (measured: the
SVG-render base degrades the result). Filter radii and cluster thresholds
scale automatically with image resolution (calibrated at 2000px).

Requires: numpy, scipy, pillow.

Usage:
  python3 apply_shading.py ORIGINAL FLAT OUTPUT [--recipe soft]
                           [--strength 0.55] [--clamp 0.70,1.25]
                           [--bg transparent|white|keep] [--bg-tolerance 110]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import estimate_background_color, key_color_background_mask  # noqa: E402

RECIPES: dict[str, tuple[float, float, float]] = {
    "standard": (0.55, 1.5, 0.85),
    "soft": (0.70, 1.25, 0.55),
}


def apply_shading_arrays(
    orig_rgb: np.ndarray,
    flat_rgb: np.ndarray,
    char_mask: np.ndarray,
    clamp_lo: float,
    clamp_hi: float,
    strength: float,
) -> np.ndarray:
    """Compute shaded RGB array on the subject mask."""
    h, w = flat_rgb.shape[:2]
    scale = max(w, h) / 2000.0
    sigma_lum = max(2.0, 18.0 * scale)
    sigma_rel = max(1.0, 5.0 * scale)
    min_cluster_px = max(32, int(round(800 * (scale**2))))

    fa = flat_rgb.astype(np.float64)
    oa = orig_rgb.astype(np.float64)

    def lum(x: np.ndarray) -> np.ndarray:
        return 0.299 * x[:, :, 0] + 0.587 * x[:, :, 1] + 0.114 * x[:, :, 2]

    Lo = ndimage.gaussian_filter(lum(oa), sigma_lum)
    Lf = ndimage.gaussian_filter(lum(fa), sigma_lum)
    S = np.ones_like(Lo)
    m = char_mask & (Lf > 12)
    S[m] = Lo[m] / np.maximum(Lf[m], 1.0)

    q = (fa // 24).astype(np.int32)
    cid = q[:, :, 0] * 512 + q[:, :, 1] * 8 + q[:, :, 2]
    Srel = np.ones_like(S)
    for c in np.unique(cid[m]):
        sel = m & (cid == c)
        if sel.sum() < min_cluster_px:
            continue
        med = float(np.median(S[sel]))
        if med > 0:
            Srel[sel] = S[sel] / med

    Srel = ndimage.gaussian_filter(Srel, sigma_rel)
    Srel = np.clip(Srel, clamp_lo, clamp_hi)
    factor = 1.0 + (Srel - 1.0) * strength
    out = np.clip(fa * factor[:, :, None], 0, 255).astype(np.uint8)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Transfer smooth luminance shading onto flat redraw.")
    ap.add_argument("original")
    ap.add_argument("flat")
    ap.add_argument("output")
    ap.add_argument("--recipe", choices=sorted(RECIPES), default="standard")
    ap.add_argument("--strength", type=float, default=None)
    ap.add_argument("--clamp", default=None, help="lo,hi")
    ap.add_argument(
        "--bg",
        choices=["transparent", "white", "keep"],
        default="transparent",
        help="background handling (defaults to transparent for PNG, white for JPEG)",
    )
    ap.add_argument("--bg-tolerance", type=int, default=110)
    args = ap.parse_args()

    lo, hi, strength = RECIPES[args.recipe]
    if args.clamp:
        lo, hi = (float(v) for v in args.clamp.split(","))
    if args.strength is not None:
        strength = args.strength

    flat_im = Image.open(args.flat).convert("RGB")
    W, H = flat_im.size
    orig_im = Image.open(args.original).convert("RGB").resize((W, H), Image.Resampling.LANCZOS)

    fa = np.asarray(flat_im)
    oa = np.asarray(orig_im)
    bgc = estimate_background_color(fa)
    char = ~key_color_background_mask(fa, bg_rgb=bgc, tolerance=args.bg_tolerance)

    shaded = apply_shading_arrays(oa, fa, char, lo, hi, strength)

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    is_jpeg = out_p.suffix.lower() in (".jpg", ".jpeg")
    bg_mode = "white" if (args.bg == "transparent" and is_jpeg) else args.bg

    if bg_mode == "transparent":
        rgba = np.dstack([shaded, np.where(char, 255, 0).astype(np.uint8)])
        Image.fromarray(rgba, mode="RGBA").save(out_p)
    elif bg_mode == "white":
        shaded[~char] = [255, 255, 255]
        save_kwargs = {"quality": 90} if is_jpeg else {}
        Image.fromarray(shaded).save(out_p, **save_kwargs)
    else:  # keep
        shaded[~char] = fa[~char]
        save_kwargs = {"quality": 90} if is_jpeg else {}
        Image.fromarray(shaded).save(out_p, **save_kwargs)

    print("written:", out_p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
