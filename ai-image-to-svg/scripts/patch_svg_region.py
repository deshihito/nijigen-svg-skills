#!/usr/bin/env python3
"""Deterministic SVG region overlay recovery and small-part insertion (SKILL.md step 5).

Subcommands:
  overlay   Merge selected small/feature paths from a crop re-trace SVG into a
            base SVG while automatically excluding full-frame background lids
            (SKILL.md concept 5).
  add-nose  Insert a nose per SKILL.md step 5 spec:
              - dot    : tiny teardrop aligned to the face axis (line color,
                         <= 2% of face width)
              - shadow : soft blurred skin-shadow smudge (low opacity)
  add-blush Insert diagonal hatch blush strokes on the cheeks.

Usage:
    python3 patch_svg_region.py overlay base.svg crop.svg out.svg
        --offset 200,150 [--scale 1.0] [--max-area-ratio 0.65]
        [--include-color #2b1d1d] [--exclude-color #00ff00]
    python3 patch_svg_region.py add-nose base.svg out.svg
        --type dot --x 512 --y 430 --size 8 --color "#2b1d1d" [--angle 0]
    python3 patch_svg_region.py add-blush base.svg out.svg
        --x 430 --y 460 --width 40 --color "#d97a86" [--strokes 3] [--angle 35]
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    SVG_NS,
    color_distance_l1,
    estimate_path_bbox,
    format_hex,
    get_element_paint,
    get_svg_dimensions,
    local_tag,
    parse_color,
    parse_translate,
)


def _svg_tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def cmd_overlay(args: argparse.Namespace) -> dict:
    base_tree = ET.parse(args.base)
    base_root = base_tree.getroot()
    crop_tree = ET.parse(args.crop)
    crop_root = crop_tree.getroot()

    cw, ch = get_svg_dimensions(crop_root)
    crop_area = cw * ch if (cw > 0 and ch > 0) else 0.0

    ox, oy = (float(v.strip()) for v in args.offset.split(","))
    scale = float(args.scale)

    include_rgbs = [parse_color(c) for c in args.include_color]
    exclude_rgbs = [parse_color(c) for c in args.exclude_color]
    if any(c is None for c in include_rgbs) or any(c is None for c in exclude_rgbs):
        raise ValueError("invalid color in --include-color / --exclude-color")

    group = ET.Element(
        _svg_tag("g"),
        {
            "id": args.group_id,
            "transform": f"translate({ox:g},{oy:g}) scale({scale:g})",
        },
    )

    kept = 0
    dropped_lid = 0
    dropped_color = 0

    for el in crop_root.iter():
        if local_tag(el.tag) != "path":
            continue
        bbox = estimate_path_bbox(
            el.get("d") or "", parse_translate(el.get("transform"))
        )
        if bbox is not None and crop_area > 0:
            area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
            if (area / crop_area) >= args.max_area_ratio:
                dropped_lid += 1
                continue

        rgb = parse_color(get_element_paint(el, "fill"))
        if include_rgbs:
            if rgb is None or not any(
                color_distance_l1(rgb, target) <= args.color_tolerance
                for target in include_rgbs
                if target is not None
            ):
                dropped_color += 1
                continue
        if exclude_rgbs and rgb is not None:
            if any(
                color_distance_l1(rgb, target) <= args.color_tolerance
                for target in exclude_rgbs
                if target is not None
            ):
                dropped_color += 1
                continue

        group.append(copy.deepcopy(el))
        kept += 1

    base_root.append(group)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    base_tree.write(out_p, encoding="utf-8", xml_declaration=True)

    return {
        "command": "overlay",
        "base": str(args.base),
        "crop": str(args.crop),
        "output": str(out_p),
        "kept_paths": kept,
        "dropped_full_frame_lids": dropped_lid,
        "dropped_by_color": dropped_color,
    }


def cmd_add_nose(args: argparse.Namespace) -> dict:
    tree = ET.parse(args.base)
    root = tree.getroot()
    rgb = parse_color(args.color)
    if rgb is None:
        raise ValueError(f"invalid --color: {args.color}")

    warnings: list[str] = []
    if args.face_width and args.type == "dot":
        ratio = args.size / args.face_width
        if ratio > 0.02:
            warnings.append(
                f"dot nose size is {ratio*100:.2f}% of face width (>2% may read as a shadow/mole)"
            )

    hx = format_hex(rgb)
    x, y, s = float(args.x), float(args.y), float(args.size)

    if args.type == "dot":
        # Small teardrop along the face axis (top pointed, bottom softly rounded)
        w = s * 0.55
        h = s
        d = (
            f"M 0 {-h * 0.55:.2f} "
            f"C {w * 0.7:.2f} {-h * 0.15:.2f}, {w:.2f} {h * 0.25:.2f}, 0 {h * 0.45:.2f} "
            f"C {-w:.2f} {h * 0.25:.2f}, {-w * 0.7:.2f} {-h * 0.15:.2f}, 0 {-h * 0.55:.2f} Z"
        )
        g = ET.Element(
            _svg_tag("g"),
            {
                "id": "patch-nose-dot",
                "transform": f"translate({x:g},{y:g}) rotate({args.angle:g})",
            },
        )
        ET.SubElement(g, _svg_tag("path"), {"d": d, "fill": hx})
        root.append(g)
    else:
        # Shadow-type nose: soft blurred skin-shadow smudge
        defs = None
        for child in root:
            if local_tag(child.tag) == "defs":
                defs = child
                break
        if defs is None:
            defs = ET.Element(_svg_tag("defs"))
            root.insert(0, defs)

        filt_id = "patch-nose-blur"
        filt = ET.SubElement(defs, _svg_tag("filter"), {"id": filt_id})
        ET.SubElement(
            filt, _svg_tag("feGaussianBlur"), {"stdDeviation": f"{max(1.0, s * 0.35):.2f}"}
        )

        g = ET.Element(
            _svg_tag("g"),
            {
                "id": "patch-nose-shadow",
                "transform": f"translate({x:g},{y:g}) rotate({args.angle:g})",
            },
        )
        ET.SubElement(
            g,
            _svg_tag("ellipse"),
            {
                "cx": "0",
                "cy": "0",
                "rx": f"{s * 0.45:.2f}",
                "ry": f"{s * 0.7:.2f}",
                "fill": hx,
                "fill-opacity": f"{args.opacity:g}",
                "filter": f"url(#{filt_id})",
            },
        )
        root.append(g)

    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=True)
    return {
        "command": "add-nose",
        "type": args.type,
        "output": str(out_p),
        "position": [x, y],
        "size": s,
        "color": hx,
        "warnings": warnings,
    }


def cmd_add_blush(args: argparse.Namespace) -> dict:
    tree = ET.parse(args.base)
    root = tree.getroot()
    rgb = parse_color(args.color)
    if rgb is None:
        raise ValueError(f"invalid --color: {args.color}")

    hx = format_hex(rgb)
    x, y = float(args.x), float(args.y)
    width = float(args.width)
    length = float(args.length)
    n = max(1, int(args.strokes))
    rad = math.radians(float(args.angle))
    dx = math.cos(rad) * (length / 2.0)
    dy = math.sin(rad) * (length / 2.0)

    g = ET.Element(_svg_tag("g"), {"id": args.group_id})
    xs = [0.0] if n == 1 else [-width / 2.0 + width * i / (n - 1) for i in range(n)]
    for ox in xs:
        cx = x + ox
        d = f"M {cx - dx:.2f} {y + dy:.2f} L {cx + dx:.2f} {y - dy:.2f}"
        ET.SubElement(
            g,
            _svg_tag("path"),
            {
                "d": d,
                "fill": "none",
                "stroke": hx,
                "stroke-width": f"{args.stroke_width:g}",
                "stroke-linecap": "round",
            },
        )

    root.append(g)
    out_p = Path(args.output)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=True)
    return {
        "command": "add-blush",
        "output": str(out_p),
        "center": [x, y],
        "strokes": n,
        "color": hx,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="SVG region overlay recovery and small-part insertion.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ov = sub.add_parser("overlay", help="merge filtered crop paths into base SVG")
    p_ov.add_argument("base")
    p_ov.add_argument("crop")
    p_ov.add_argument("output")
    p_ov.add_argument("--offset", default="0,0", help="X,Y offset in base SVG coordinates")
    p_ov.add_argument("--scale", type=float, default=1.0)
    p_ov.add_argument("--max-area-ratio", type=float, default=0.65, help="exclude paths covering >= this fraction of crop area")
    p_ov.add_argument("--include-color", action="append", default=[])
    p_ov.add_argument("--exclude-color", action="append", default=[])
    p_ov.add_argument("--color-tolerance", type=int, default=60)
    p_ov.add_argument("--group-id", default="patch-overlay")

    p_n = sub.add_parser("add-nose", help="insert dot or shadow nose")
    p_n.add_argument("base")
    p_n.add_argument("output")
    p_n.add_argument("--type", choices=["dot", "shadow"], required=True)
    p_n.add_argument("--x", type=float, required=True)
    p_n.add_argument("--y", type=float, required=True)
    p_n.add_argument("--size", type=float, default=8.0)
    p_n.add_argument("--color", required=True)
    p_n.add_argument("--angle", type=float, default=0.0, help="face axis tilt in degrees")
    p_n.add_argument("--opacity", type=float, default=0.28, help="opacity for shadow type")
    p_n.add_argument("--face-width", type=float, default=None, help="optional face width for <=2% check")

    p_b = sub.add_parser("add-blush", help="insert diagonal hatch blush strokes")
    p_b.add_argument("base")
    p_b.add_argument("output")
    p_b.add_argument("--x", type=float, required=True)
    p_b.add_argument("--y", type=float, required=True)
    p_b.add_argument("--width", type=float, default=36.0)
    p_b.add_argument("--length", type=float, default=18.0)
    p_b.add_argument("--strokes", type=int, default=3)
    p_b.add_argument("--angle", type=float, default=55.0)
    p_b.add_argument("--stroke-width", type=float, default=2.5)
    p_b.add_argument("--color", default="#d97a86")
    p_b.add_argument("--group-id", default="patch-blush")

    args = ap.parse_args()
    try:
        if args.cmd == "overlay":
            res = cmd_overlay(args)
        elif args.cmd == "add-nose":
            res = cmd_add_nose(args)
        else:
            res = cmd_add_blush(args)
    except (ValueError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
