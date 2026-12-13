#!/usr/bin/env python3
"""Verification gate helper (SKILL.md step 4).

Produces a side-by-side contact sheet (original | redraw | rendered SVG) for
visual inspection and prints a unified JSON report combining SVG structure
metrics, file size, and optional baseline comparison.

Usage:
    python3 verify_gate.py final.svg [--original orig.jpg] [--redraw flat.png]
        [--baseline direct.svg] [--sheet gate.png] [--panel-size 512]
        [--json report.json]

Requires: pillow, cairosvg (for SVG rendering in --sheet).
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from measure_svg_structure import measure  # noqa: E402


def _render_svg_to_pil(svg_path: str | Path, max_side: int):
    from cairosvg import svg2png
    from PIL import Image

    svg_bytes = Path(svg_path).read_bytes()
    png_bytes = svg2png(bytestring=svg_bytes, output_width=max_side)
    im = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    # Composite on light checkerboard so transparency is visible
    bg = _checkerboard(im.size[0], im.size[1])
    bg.alpha_composite(im)
    return bg.convert("RGB")


def _checkerboard(w: int, h: int, tile: int = 16):
    import numpy as np
    from PIL import Image

    yy, xx = np.indices((h, w))
    grid = ((xx // tile) + (yy // tile)) % 2
    arr = np.where(grid[:, :, None] == 0, 235, 210).astype(np.uint8)
    arr = np.repeat(arr, 3, axis=2)
    alpha = np.full((h, w, 1), 255, dtype=np.uint8)
    return Image.fromarray(np.concatenate([arr, alpha], axis=2), mode="RGBA")


def _fit_panel(im, max_side: int):
    from PIL import Image

    w, h = im.size
    if w <= 0 or h <= 0:
        return im
    scale = max_side / max(w, h)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def build_contact_sheet(
    panels: list[tuple[str, object]], out_path: str | Path, panel_size: int = 512
) -> dict:
    from PIL import Image, ImageDraw

    fitted = [(label, _fit_panel(im, panel_size)) for label, im in panels]
    header_h = 28
    pad = 12
    max_h = max(im.size[1] for _, im in fitted)
    total_w = sum(im.size[0] for _, im in fitted) + pad * (len(fitted) + 1)
    total_h = header_h + max_h + pad * 2

    canvas = Image.new("RGB", (total_w, total_h), (245, 245, 247))
    draw = ImageDraw.Draw(canvas)

    x = pad
    for label, im in fitted:
        draw.text((x + 4, 6), label, fill=(25, 25, 30))
        y = header_h + pad + (max_h - im.size[1]) // 2
        canvas.paste(im, (x, y))
        x += im.size[0] + pad

    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_p)
    return {"file": str(out_p), "width": total_w, "height": total_h, "panels": [p[0] for p in fitted]}


def run_gate(
    svg_path: str | Path,
    original_path: str | Path | None = None,
    redraw_path: str | Path | None = None,
    baseline_svg: str | Path | None = None,
    sheet_path: str | Path | None = None,
    panel_size: int = 512,
) -> dict:
    struct = measure(str(svg_path), detailed=True)
    report: dict = {
        "svg": str(svg_path),
        "structure": struct,
    }

    if baseline_svg:
        base = measure(str(baseline_svg), detailed=True)
        cur_p = struct["total_shape_elements"]
        base_p = base["total_shape_elements"]
        cur_b = struct["bytes"]
        base_b = base["bytes"]
        report["baseline_comparison"] = {
            "baseline_svg": str(baseline_svg),
            "baseline_shapes": base_p,
            "baseline_bytes": base_b,
            "shape_delta": cur_p - base_p,
            "byte_delta": cur_b - base_b,
            "shape_ratio": round(cur_p / base_p, 4) if base_p else None,
            "byte_ratio": round(cur_b / base_b, 4) if base_b else None,
        }

    if sheet_path:
        from PIL import Image

        panels: list[tuple[str, object]] = []
        if original_path:
            panels.append(("1. Original", Image.open(original_path).convert("RGB")))
        if redraw_path:
            panels.append(("2. Flat Redraw", Image.open(redraw_path).convert("RGB")))
        svg_label = f"SVG ({struct['total_shape_elements']} shapes, {struct['bytes'] // 1024}KB)"
        panels.append((svg_label, _render_svg_to_pil(svg_path, panel_size)))
        report["contact_sheet"] = build_contact_sheet(panels, sheet_path, panel_size=panel_size)

    return report


def main() -> int:
    ap = argparse.ArgumentParser(description="Run verification gate metrics and comparison sheet.")
    ap.add_argument("svg", help="final SVG to verify")
    ap.add_argument("--original", help="original input image")
    ap.add_argument("--redraw", help="flat redraw raster")
    ap.add_argument("--baseline", help="baseline direct-traced SVG for comparison")
    ap.add_argument("--sheet", help="output path for side-by-side comparison PNG")
    ap.add_argument("--panel-size", type=int, default=512)
    ap.add_argument("--json", dest="json_out", help="write JSON report to file")
    args = ap.parse_args()

    try:
        res = run_gate(
            args.svg,
            original_path=args.original,
            redraw_path=args.redraw,
            baseline_svg=args.baseline,
            sheet_path=args.sheet,
            panel_size=args.panel_size,
        )
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 1

    text = json.dumps(res, ensure_ascii=False, indent=2)
    print(text)
    if args.json_out:
        Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
