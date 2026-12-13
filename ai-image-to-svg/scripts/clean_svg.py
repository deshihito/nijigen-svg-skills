#!/usr/bin/env python3
"""Clean and organize a traced SVG for easier downstream editing.

Operations (deterministic, stdlib-only):
  - Normalize viewBox from width/height if missing.
  - Drop micro-speckle paths below --min-bbox-area.
  - Group paths by fill color into <g id="color-rrggbb"> layers
    (preserves z-order by grouping adjacent same-color runs by default,
    or merges globally with --merge-color-layers).
  - Optionally insert live <text> elements (SKILL.md concept 2 & step 5).

Usage:
    python3 clean_svg.py input.svg output.svg [--min-bbox-area 4.0]
        [--group-by-color] [--merge-color-layers]
        [--add-text "Hello|120,80|24|#111111|sans-serif"]
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    SVG_NS,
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


def _color_key(el: ET.Element) -> str:
    rgb = parse_color(get_element_paint(el, "fill"))
    return format_hex(rgb).lstrip("#") if rgb is not None else "none"


def clean_svg(
    input_path: str | Path,
    output_path: str | Path,
    min_bbox_area: float = 0.0,
    group_by_color: bool = False,
    merge_color_layers: bool = False,
    texts: list[str] | None = None,
) -> dict:
    tree = ET.parse(input_path)
    root = tree.getroot()

    # 1. Normalize viewBox
    w, h = get_svg_dimensions(root)
    viewbox_added = False
    if not root.get("viewBox") and w > 0 and h > 0:
        root.set("viewBox", f"0 0 {w:g} {h:g}")
        viewbox_added = True

    # 2. Drop tiny speckle paths
    dropped_tiny = 0
    if min_bbox_area > 0:
        parent_map = {child: parent for parent in root.iter() for child in parent}
        for el in list(root.iter()):
            if local_tag(el.tag) != "path":
                continue
            bbox = estimate_path_bbox(
                el.get("d") or "", parse_translate(el.get("transform"))
            )
            if bbox is None:
                continue
            area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
            if area < min_bbox_area:
                parent = parent_map.get(el)
                if parent is not None:
                    parent.remove(el)
                    dropped_tiny += 1

    # 3. Group top-level paths by color
    groups_created = 0
    if group_by_color or merge_color_layers:
        children = list(root)
        if merge_color_layers:
            non_paths: list[ET.Element] = []
            by_color: dict[str, list[ET.Element]] = {}
            order: list[str] = []
            for ch in children:
                root.remove(ch)
                if local_tag(ch.tag) == "path":
                    ck = _color_key(ch)
                    if ck not in by_color:
                        by_color[ck] = []
                        order.append(ck)
                    by_color[ck].append(ch)
                else:
                    non_paths.append(ch)
            for ch in non_paths:
                root.append(ch)
            for ck in order:
                g = ET.Element(_svg_tag("g"), {"id": f"layer-{ck}", "data-fill": f"#{ck}" if ck != "none" else "none"})
                for p in by_color[ck]:
                    g.append(p)
                root.append(g)
                groups_created += 1
        else:
            # Z-order preserving adjacent run grouping
            for ch in children:
                root.remove(ch)
            run_color: str | None = None
            run_group: ET.Element | None = None
            run_idx = 0
            for ch in children:
                if local_tag(ch.tag) == "path":
                    ck = _color_key(ch)
                    if ck != run_color or run_group is None:
                        run_idx += 1
                        run_color = ck
                        run_group = ET.Element(
                            _svg_tag("g"),
                            {
                                "id": f"layer-{run_idx:03d}-{ck}",
                                "data-fill": f"#{ck}" if ck != "none" else "none",
                            },
                        )
                        root.append(run_group)
                        groups_created += 1
                    run_group.append(ch)
                else:
                    run_color = None
                    run_group = None
                    root.append(ch)

    # 4. Insert live <text> elements
    texts_added = 0
    if texts:
        text_group = ET.Element(_svg_tag("g"), {"id": "layer-text"})
        for spec in texts:
            parts = spec.split("|")
            if len(parts) < 2:
                raise ValueError(f"invalid --add-text '{spec}', expected 'TEXT|X,Y[|SIZE[|FILL[|FONT]]]'")
            content = parts[0]
            tx, ty = (float(v.strip()) for v in parts[1].split(","))
            size = parts[2].strip() if len(parts) > 2 and parts[2].strip() else "24"
            fill = parts[3].strip() if len(parts) > 3 and parts[3].strip() else "#111111"
            font = parts[4].strip() if len(parts) > 4 and parts[4].strip() else "sans-serif"
            t_el = ET.SubElement(
                text_group,
                _svg_tag("text"),
                {
                    "x": f"{tx:g}",
                    "y": f"{ty:g}",
                    "font-size": size,
                    "fill": fill,
                    "font-family": font,
                },
            )
            t_el.text = content
            texts_added += 1
        root.append(text_group)

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=True)

    return {
        "input": str(input_path),
        "output": str(out_p),
        "viewbox_added": viewbox_added,
        "dropped_tiny_paths": dropped_tiny,
        "groups_created": groups_created,
        "texts_added": texts_added,
        "remaining_paths": sum(1 for el in root.iter() if local_tag(el.tag) == "path"),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Clean and organize an SVG for editing.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--min-bbox-area", type=float, default=0.0, help="drop paths with bbox area smaller than this")
    ap.add_argument("--group-by-color", action="store_true", help="group adjacent same-color paths into <g> layers (preserves z-order)")
    ap.add_argument("--merge-color-layers", action="store_true", help="merge all same-color paths into one <g> per color")
    ap.add_argument(
        "--add-text",
        action="append",
        default=[],
        help="insert <text>: 'TEXT|X,Y[|SIZE[|FILL[|FONT]]]' (repeatable)",
    )
    args = ap.parse_args()

    try:
        res = clean_svg(
            args.input,
            args.output,
            min_bbox_area=args.min_bbox_area,
            group_by_color=args.group_by_color,
            merge_color_layers=args.merge_color_layers,
            texts=args.add_text,
        )
    except (ValueError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
