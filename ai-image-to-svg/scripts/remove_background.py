#!/usr/bin/env python3
"""Remove key-color background from an SVG or raster image (SKILL.md step 6).

Default delivery removes the background and outputs a transparent subject.
- SVG mode (.svg): detects (or uses --key-color) the background color family
  and removes background paths (both edge-touching and optionally enclosed).
  Corner-anchored detection prioritizes high-chroma key colors (e.g. green /
  magenta) touching the canvas corners so close-up crops where hair/clothing
  span the frame edges are not misclassified as background.
- Raster mode (.png/.jpg/.webp): removes key-color family pixels via connected
  components (outer + enclosed holes by default), drops tiny isolated noise
  islands, defringes the 1px boundary, and writes a transparent RGBA PNG.

Usage:
    python3 remove_background.py input.svg output.svg [--key-color #00ff00]
        [--tolerance 90] [--edge-only] [--json report.json]
    python3 remove_background.py input.png output.png [--key-color #00ff00]
        [--tolerance 110] [--outer-only] [--min-island-px 64] [--defringe 1]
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
    estimate_background_color,
    estimate_path_bbox,
    format_hex,
    get_element_paint,
    get_svg_dimensions,
    key_color_background_mask,
    local_tag,
    parse_color,
    parse_translate,
)


def _touches_edge(
    bbox: tuple[float, float, float, float], w: float, h: float, margin: float = 2.0
) -> bool:
    min_x, min_y, max_x, max_y = bbox
    return (
        min_x <= margin
        or min_y <= margin
        or (w > 0 and max_x >= w - margin)
        or (h > 0 and max_y >= h - margin)
    )


def _corner_hits(
    bbox: tuple[float, float, float, float], w: float, h: float, margin: float = 4.0
) -> set[int]:
    """Return indices (0..3) of canvas corners contained within or near bbox."""
    if w <= 0 or h <= 0:
        return set()
    min_x, min_y, max_x, max_y = bbox
    corners = ((0.0, 0.0), (w, 0.0), (0.0, h), (w, h))
    hits = set()
    for idx, (cx, cy) in enumerate(corners):
        if (min_x - margin) <= cx <= (max_x + margin) and (min_y - margin) <= cy <= (max_y + margin):
            hits.add(idx)
    return hits


def _chroma(rgb: tuple[int, int, int]) -> int:
    return max(rgb) - min(rgb)


def _detect_svg_key_color(root: ET.Element, w: float, h: float) -> tuple[int, int, int] | None:
    """Detect SVG key-color background, robust to close-up cropped subjects.

    1. Collect colors of paths whose bbox touches any canvas corner; cluster
       near-identical hues (L1 <= 45) so JPEG/vtracer noise variants vote together.
    2. If any corner-touching cluster is a high-chroma key color (chroma >= 140),
       pick the high-chroma cluster with the most corner hits (tie-break: count, area).
    3. Otherwise pick the corner-touching cluster with the most corner hits
       (tie-break: area).
    4. Fallback to largest edge-touching fill color if no path hits a corner.
    """
    corner_records: list[tuple[tuple[int, int, int], set[int], float]] = []
    edge_area_by_color: dict[tuple[int, int, int], float] = {}

    for el in root.iter():
        tag = local_tag(el.tag)
        if tag not in ("path", "rect"):
            continue
        rgb = parse_color(get_element_paint(el, "fill"))
        if rgb is None:
            continue
        if tag == "rect":
            rw = float(el.get("width") or 0)
            rh = float(el.get("height") or 0)
            rx = float(el.get("x") or 0)
            ry = float(el.get("y") or 0)
            bbox = (rx, ry, rx + rw, ry + rh)
        else:
            bbox = estimate_path_bbox(
                el.get("d") or "", parse_translate(el.get("transform"))
            )
        if bbox is None:
            continue

        area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
        hits = _corner_hits(bbox, w, h)
        if hits:
            corner_records.append((rgb, hits, area))
        if _touches_edge(bbox, w, h):
            edge_area_by_color[rgb] = edge_area_by_color.get(rgb, 0.0) + area

    if corner_records:
        # Cluster corner colors within L1 <= 45
        clusters: list[dict] = []
        for rgb, hits, area in corner_records:
            placed = False
            for cl in clusters:
                if color_distance_l1(rgb, cl["rep"]) <= 45:
                    cl["corners"].update(hits)
                    cl["count"] += 1
                    cl["area"] += area
                    if _chroma(rgb) > _chroma(cl["rep"]):
                        cl["rep"] = rgb
                    placed = True
                    break
            if not placed:
                clusters.append(
                    {"rep": rgb, "corners": set(hits), "count": 1, "area": area}
                )

        high_chroma = [cl for cl in clusters if _chroma(cl["rep"]) >= 140]
        pool = high_chroma if high_chroma else clusters
        best = max(pool, key=lambda cl: (len(cl["corners"]), cl["count"], cl["area"]))
        return best["rep"]

    if not edge_area_by_color:
        return None
    return max(edge_area_by_color.items(), key=lambda kv: kv[1])[0]


def remove_bg_svg(
    input_path: str | Path,
    output_path: str | Path,
    key_color: tuple[int, int, int] | None = None,
    tolerance: int = 90,
    edge_only: bool = False,
) -> dict:
    tree = ET.parse(input_path)
    root = tree.getroot()
    w, h = get_svg_dimensions(root)

    detected = key_color or _detect_svg_key_color(root, w, h)
    if detected is None:
        raise ValueError("could not auto-detect SVG background color; pass --key-color")

    parent_map = {child: parent for parent in root.iter() for child in parent}
    to_remove: list[ET.Element] = []
    total_shapes = 0

    for el in list(root.iter()):
        tag = local_tag(el.tag)
        if tag not in ("path", "rect", "polygon"):
            continue
        total_shapes += 1
        rgb = parse_color(get_element_paint(el, "fill"))
        if rgb is None:
            continue
        if color_distance_l1(rgb, detected) > tolerance:
            continue

        if edge_only:
            if tag == "rect":
                rx = float(el.get("x") or 0)
                ry = float(el.get("y") or 0)
                rw = float(el.get("width") or 0)
                rh = float(el.get("height") or 0)
                bbox = (rx, ry, rx + rw, ry + rh)
            elif tag == "path":
                bbox = estimate_path_bbox(
                    el.get("d") or "", parse_translate(el.get("transform"))
                )
            else:
                bbox = None
            if bbox is not None and not _touches_edge(bbox, w, h):
                continue

        to_remove.append(el)

    for el in to_remove:
        parent = parent_map.get(el)
        if parent is not None:
            parent.remove(el)

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_p, encoding="utf-8", xml_declaration=True)

    return {
        "mode": "svg",
        "input": str(input_path),
        "output": str(out_p),
        "key_color": format_hex(detected),
        "tolerance": tolerance,
        "edge_only": edge_only,
        "total_shapes_before": total_shapes,
        "removed_shapes": len(to_remove),
        "remaining_shapes": total_shapes - len(to_remove),
    }


def remove_bg_raster(
    input_path: str | Path,
    output_path: str | Path,
    key_color: tuple[int, int, int] | None = None,
    tolerance: int = 110,
    outer_only: bool = False,
    min_island_px: int = 64,
    defringe: int = 1,
) -> dict:
    import numpy as np
    from PIL import Image
    from scipy import ndimage

    im = Image.open(input_path).convert("RGB")
    arr = np.asarray(im)
    h, w = arr.shape[:2]

    bgc = (
        np.asarray(key_color, dtype=np.int32)
        if key_color is not None
        else estimate_background_color(arr)
    )
    key_mask = key_color_background_mask(arr, bg_rgb=bgc, tolerance=tolerance)

    if outer_only:
        labeled, _ = ndimage.label(key_mask)
        edge_labels = set(np.unique(labeled[0, :]))
        edge_labels.update(np.unique(labeled[-1, :]))
        edge_labels.update(np.unique(labeled[:, 0]))
        edge_labels.update(np.unique(labeled[:, -1]))
        edge_labels.discard(0)
        bg_mask = np.isin(labeled, list(edge_labels))
    else:
        bg_mask = key_mask.copy()

    subject = ~bg_mask

    # Remove tiny isolated islands (e.g., stray background motif fragments)
    removed_islands = 0
    if min_island_px > 0 and np.any(subject):
        fg_labeled, n_fg = ndimage.label(subject)
        if n_fg > 1:
            sizes = np.bincount(fg_labeled.ravel())
            drop_ids = np.where((sizes > 0) & (sizes < min_island_px))[0]
            drop_ids = drop_ids[drop_ids != 0]
            if len(drop_ids) > 0:
                removed_islands = int(len(drop_ids))
                subject[np.isin(fg_labeled, drop_ids)] = False

    out_rgb = arr.copy()
    if defringe > 0 and np.any(subject) and np.any(~subject):
        eroded = ndimage.binary_erosion(subject, iterations=defringe)
        fringe = subject & ~eroded
        if np.any(fringe) and np.any(eroded):
            # Replace fringe pixels with nearest interior pixel color
            _, nearest_idx = ndimage.distance_transform_edt(
                ~eroded, return_indices=True
            )
            out_rgb[fringe] = out_rgb[nearest_idx[0][fringe], nearest_idx[1][fringe]]

    alpha = np.where(subject, 255, 0).astype(np.uint8)
    rgba = np.dstack([out_rgb, alpha])

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgba, mode="RGBA").save(out_p)

    return {
        "mode": "raster",
        "input": str(input_path),
        "output": str(out_p),
        "width": w,
        "height": h,
        "key_color": format_hex((int(bgc[0]), int(bgc[1]), int(bgc[2]))),
        "tolerance": tolerance,
        "outer_only": outer_only,
        "removed_islands": removed_islands,
        "subject_ratio": round(float(subject.mean()), 4),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Remove key-color background from SVG or raster.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--key-color", help="hex key color (e.g. #00ff00); auto-detected if omitted")
    ap.add_argument("--tolerance", type=int, default=None, help="L1 RGB tolerance (default: 90 SVG / 110 raster)")
    ap.add_argument("--edge-only", action="store_true", help="SVG only: remove only edge-touching key-color paths")
    ap.add_argument("--outer-only", action="store_true", help="raster only: keep enclosed key-color holes")
    ap.add_argument("--min-island-px", type=int, default=64, help="raster only: drop isolated foreground islands smaller than N px")
    ap.add_argument("--defringe", type=int, default=1, help="raster only: border defringe radius in px (0 to disable)")
    ap.add_argument("--json", dest="json_out", help="write report JSON (use '-' for stdout)")
    args = ap.parse_args()

    key_rgb = parse_color(args.key_color) if args.key_color else None
    if args.key_color and key_rgb is None:
        print(f"invalid --key-color: {args.key_color}", file=sys.stderr)
        return 1

    in_p = Path(args.input)
    try:
        if in_p.suffix.lower() == ".svg":
            tol = 90 if args.tolerance is None else args.tolerance
            res = remove_bg_svg(
                in_p, args.output, key_color=key_rgb, tolerance=tol, edge_only=args.edge_only
            )
        else:
            tol = 110 if args.tolerance is None else args.tolerance
            res = remove_bg_raster(
                in_p,
                args.output,
                key_color=key_rgb,
                tolerance=tol,
                outer_only=args.outer_only,
                min_island_px=args.min_island_px,
                defringe=args.defringe,
            )
    except (ValueError, OSError, ET.ParseError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.json_out == "-":
        print(text)
    else:
        print(text)
        if args.json_out:
            Path(args.json_out).write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
