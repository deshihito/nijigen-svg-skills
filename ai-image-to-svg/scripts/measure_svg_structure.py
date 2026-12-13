#!/usr/bin/env python3
"""Measure the element structure of an SVG (tool layer for PRIMITIVE_COLLAPSE).

Deterministic: parses the SVG as XML, classifies every shape element per
references/generation-routes.md (ElementKind), counts path commands, and
prints the signature fields as JSON. It makes no quality judgement; the
routing table in generation-routes.md decides, ratios are reported.

Usage:
    python3 measure_svg_structure.py input.svg [--json out.json] [--detailed]

No third-party dependencies (stdlib xml.etree only).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import (  # noqa: E402
    format_hex,
    get_element_paint,
    get_svg_dimensions,
    local_tag,
    parse_color,
)

PRIMITIVE = {"circle", "rect", "ellipse", "polygon", "polyline", "line"}
BEZIER_CMDS = set("CcSsQqTtAa")
ALL_CMD_RE = re.compile(r"[MmLlHhVvZzCcSsQqTtAa]")


def measure(path: str, detailed: bool = False) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    counts = {"primitive": 0, "path_bezier": 0, "path_line": 0, "text": 0, "other": 0}
    by_tag: dict[str, int] = {}
    fill_counts: dict[str, int] = {}
    bezier_cmds = 0
    total_cmds = 0

    for el in root.iter():
        tag = local_tag(el.tag)
        by_tag[tag] = by_tag.get(tag, 0) + 1
        if tag in PRIMITIVE:
            counts["primitive"] += 1
        elif tag == "path":
            d = el.get("d") or ""
            cmds = ALL_CMD_RE.findall(d)
            total_cmds += len(cmds)
            n_bez = sum(1 for c in cmds if c in BEZIER_CMDS)
            bezier_cmds += n_bez
            counts["path_bezier" if n_bez else "path_line"] += 1
        elif tag in ("text", "tspan"):
            counts["text"] += 1
        elif tag not in ("svg",):
            counts["other"] += 1

        if detailed and tag in (PRIMITIVE | {"path"}):
            rgb = parse_color(get_element_paint(el, "fill"))
            if rgb is not None:
                hx = format_hex(rgb)
                fill_counts[hx] = fill_counts.get(hx, 0) + 1

    total_shape = counts["primitive"] + counts["path_bezier"] + counts["path_line"]

    def ratio(n: int, d: int) -> float | None:
        return round(n / d, 4) if d else None

    result: dict = {
        "file": str(path),
        "total_shape_elements": total_shape,
        "primitive": counts["primitive"],
        "path_bezier": counts["path_bezier"],
        "path_line": counts["path_line"],
        "text": counts["text"],
        "primitive_ratio": ratio(counts["primitive"], total_shape),
        "bezier_path_ratio": ratio(counts["path_bezier"], total_shape),
        "bezier_cmd_ratio": ratio(bezier_cmds, total_cmds),
        "path_commands": total_cmds,
        "bezier_commands": bezier_cmds,
        "by_tag": dict(sorted(by_tag.items())),
    }

    if detailed:
        w, h = get_svg_dimensions(root)
        top_fills = sorted(fill_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:10]
        result["bytes"] = os.path.getsize(path)
        result["width"] = w
        result["height"] = h
        result["viewBox"] = root.get("viewBox")
        result["unique_fill_colors"] = len(fill_counts)
        result["top_fills"] = [{"color": c, "count": n} for c, n in top_fills]

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Measure SVG element structure.")
    ap.add_argument("input")
    ap.add_argument("--json", help="also write the JSON to this file")
    ap.add_argument(
        "--detailed",
        action="store_true",
        help="include bytes, dimensions, and top fill palette counts",
    )
    args = ap.parse_args()
    try:
        result = measure(args.input, detailed=args.detailed)
    except (ET.ParseError, OSError) as e:
        print(f"cannot parse SVG: {e}", file=sys.stderr)
        return 1
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        Path(args.json).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
