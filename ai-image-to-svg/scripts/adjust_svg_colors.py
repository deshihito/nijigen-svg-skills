#!/usr/bin/env python3
"""Inspect and deterministically replace SVG fill/stroke colors (SKILL.md step 5).

Supports:
  1. Palette inspection (--inspect): lists unique colors, element counts, and
     approximate bbox area share.
  2. Exact or cluster color replacement (--map "#old=#new", repeatable) with
     optional L1 distance tolerance (--tolerance).
  3. Reference-region median hue calibration (--match-region): measures median
     RGB of a region (e.g. cheek) in a reference raster and shifts matching SVG
     colors toward the measured target.

Usage:
    python3 adjust_svg_colors.py input.svg --inspect
    python3 adjust_svg_colors.py input.svg output.svg --map "#e8b49a=#f2c8b0" --tolerance 20
    python3 adjust_svg_colors.py input.svg output.svg --match-region ref.png 120,180,40,40 --target-color "#e8b49a" --tolerance 30
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    color_distance_l1,
    estimate_path_bbox,
    format_hex,
    get_element_paint,
    iter_shape_elements,
    local_tag,
    parse_color,
    parse_translate,
    set_element_paint,
)


def inspect_palette(svg_path: str | Path, attr: str = "fill") -> dict:
    tree = ET.parse(svg_path)
    root = tree.getroot()
    stats: dict[str, dict] = {}
    total_area = 0.0

    for el in iter_shape_elements(root):
        rgb = parse_color(get_element_paint(el, attr))
        if rgb is None:
            continue
        hx = format_hex(rgb)
        area = 0.0
        if local_tag(el.tag) == "path":
            bbox = estimate_path_bbox(
                el.get("d") or "", parse_translate(el.get("transform"))
            )
            if bbox:
                area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
        entry = stats.setdefault(hx, {"color": hx, "rgb": list(rgb), "count": 0, "approx_area": 0.0})
        entry["count"] += 1
        entry["approx_area"] += area
        total_area += area

    palette = sorted(stats.values(), key=lambda x: (-x["approx_area"], -x["count"], x["color"]))
    for entry in palette:
        entry["approx_area"] = round(entry["approx_area"], 1)
        entry["area_share"] = round(entry["approx_area"] / total_area, 4) if total_area > 0 else 0.0

    return {
        "file": str(svg_path),
        "attribute": attr,
        "unique_colors": len(palette),
        "palette": palette,
    }


def replace_colors(
    input_path: str | Path,
    output_path: str | Path,
    mappings: list[tuple[tuple[int, int, int], tuple[int, int, int]]],
    tolerance: int = 0,
    attr: str = "fill",
    shift_mode: bool = False,
) -> dict:
    """Replace matching colors.

    If shift_mode=True, each matched color within tolerance is shifted by the
    per-channel delta (dst - src) instead of flattened to a single dst color,
    preserving subtle shading steps while fixing a channel bias (e.g. skin hue).
    """
    tree = ET.parse(input_path)
    root = tree.getroot()
    replaced = 0

    for el in iter_shape_elements(root):
        rgb = parse_color(get_element_paint(el, attr))
        if rgb is None:
            continue
        for src, dst in mappings:
            if color_distance_l1(rgb, src) <= tolerance:
                if shift_mode:
                    new_rgb = (
                        max(0, min(255, rgb[0] + (dst[0] - src[0]))),
                        max(0, min(255, rgb[1] + (dst[1] - src[1]))),
                        max(0, min(255, rgb[2] + (dst[2] - src[2]))),
                    )
                else:
                    new_rgb = dst
                set_element_paint(el, attr, format_hex(new_rgb))
                replaced += 1
                break

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=True)
    return {
        "input": str(input_path),
        "output": str(out_p),
        "attribute": attr,
        "tolerance": tolerance,
        "shift_mode": shift_mode,
        "mappings": [[format_hex(s), format_hex(d)] for s, d in mappings],
        "replaced_elements": replaced,
    }


def measure_region_median(image_path: str | Path, rect_str: str) -> tuple[int, int, int]:
    import numpy as np
    from PIL import Image

    parts = [int(v.strip()) for v in rect_str.split(",")]
    if len(parts) != 4:
        raise ValueError("region must be X,Y,W,H")
    x, y, w, h = parts
    arr = np.asarray(Image.open(image_path).convert("RGB"))
    crop = arr[max(0, y) : y + max(1, h), max(0, x) : x + max(1, w)]
    if crop.size == 0:
        raise ValueError("region lies outside image bounds")
    med = np.median(crop.reshape(-1, 3), axis=0)
    return (int(round(med[0])), int(round(med[1])), int(round(med[2])))


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect or replace SVG colors.")
    ap.add_argument("input")
    ap.add_argument("output", nargs="?", help="output SVG path (required unless --inspect)")
    ap.add_argument("--inspect", action="store_true", help="print palette summary JSON and exit")
    ap.add_argument("--attr", choices=["fill", "stroke"], default="fill")
    ap.add_argument(
        "--map",
        action="append",
        default=[],
        help="color replacement pair '#old=#new' (repeatable)",
    )
    ap.add_argument("--tolerance", type=int, default=0, help="L1 RGB tolerance for matching source color")
    ap.add_argument(
        "--shift",
        action="store_true",
        help="shift matched colors by (dst - src) delta instead of flattening to dst",
    )
    ap.add_argument(
        "--match-region",
        nargs=2,
        metavar=("REF_IMAGE", "X,Y,W,H"),
        help="measure median RGB in REF_IMAGE region and map --target-color to it",
    )
    ap.add_argument("--target-color", help="SVG color to calibrate when using --match-region")
    args = ap.parse_args()

    try:
        if args.inspect:
            res = inspect_palette(args.input, attr=args.attr)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if not args.output:
            print("output path is required unless --inspect is set", file=sys.stderr)
            return 2

        mappings: list[tuple[tuple[int, int, int], tuple[int, int, int]]] = []
        for item in args.map:
            if "=" not in item:
                raise ValueError(f"invalid --map '{item}', expected '#old=#new'")
            lhs, rhs = item.split("=", 1)
            src = parse_color(lhs)
            dst = parse_color(rhs)
            if src is None or dst is None:
                raise ValueError(f"invalid color in --map '{item}'")
            mappings.append((src, dst))

        if args.match_region:
            if not args.target_color:
                raise ValueError("--target-color is required with --match-region")
            src = parse_color(args.target_color)
            if src is None:
                raise ValueError(f"invalid --target-color '{args.target_color}'")
            dst = measure_region_median(args.match_region[0], args.match_region[1])
            mappings.append((src, dst))

        if not mappings:
            raise ValueError("specify at least one --map or --match-region")

        res = replace_colors(
            args.input,
            args.output,
            mappings=mappings,
            tolerance=args.tolerance,
            attr=args.attr,
            shift_mode=args.shift,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
