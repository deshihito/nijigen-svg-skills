#!/usr/bin/env python3
"""Measure the element structure of an SVG (tool layer for PRIMITIVE_COLLAPSE).

Deterministic: parses the SVG as XML, classifies every shape element per
references/generation-routes.md (ElementKind), counts path commands, and
prints the signature fields as JSON. It makes no quality judgement; the
routing table in generation-routes.md decides, ratios are reported.

Usage:
    python3 measure_svg_structure.py input.svg [--json out.json]

No third-party dependencies (stdlib xml.etree only).
"""
import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET

PRIMITIVE = {"circle", "rect", "ellipse", "polygon", "polyline", "line"}
BEZIER_CMDS = set("CcSsQqTtAa")
ALL_CMD_RE = re.compile(r"[MmLlHhVvZzCcSsQqTtAa]")


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def measure(path: str) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    counts = {"primitive": 0, "path_bezier": 0, "path_line": 0, "text": 0, "other": 0}
    by_tag: dict[str, int] = {}
    bezier_cmds = 0
    total_cmds = 0
    for el in root.iter():
        tag = local(el.tag)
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
    total_shape = counts["primitive"] + counts["path_bezier"] + counts["path_line"]
    def ratio(n: int, d: int) -> float | None:
        return round(n / d, 4) if d else None
    return {
        "file": path,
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--json", help="also write the JSON to this file")
    args = ap.parse_args()
    try:
        result = measure(args.input)
    except (ET.ParseError, OSError) as e:
        print(f"cannot parse SVG: {e}", file=sys.stderr)
        return 1
    text = json.dumps(result, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
