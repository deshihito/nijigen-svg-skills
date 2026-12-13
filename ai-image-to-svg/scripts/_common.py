#!/usr/bin/env python3
"""Shared deterministic utilities for ai-image-to-svg scripts.

No third-party dependencies are imported at module top-level so pure-SVG
scripts remain stdlib-only.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Iterable

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

HEX3_RE = re.compile(r"^#([0-9a-fA-F]{3})$")
HEX6_RE = re.compile(r"^#([0-9a-fA-F]{6})$")
RGB_RE = re.compile(
    r"^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$", re.IGNORECASE
)
TOKEN_RE = re.compile(
    r"[MmLlHhVvZzCcSsQqTtAa]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
)


def local_tag(tag: str) -> str:
    """Strip XML namespace prefix from an ElementTree tag."""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_color(value: str | None) -> tuple[int, int, int] | None:
    """Parse #RGB, #RRGGBB, or rgb(r,g,b) into an (R, G, B) tuple."""
    if not value:
        return None
    s = value.strip()
    if s.lower() in ("none", "transparent"):
        return None
    m = HEX6_RE.match(s)
    if m:
        h = m.group(1)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m = HEX3_RE.match(s)
    if m:
        h = m.group(1)
        return (int(h[0] * 2, 16), int(h[1] * 2, 16), int(h[2] * 2, 16))
    m = RGB_RE.match(s)
    if m:
        r, g, b = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if 0 <= r <= 255 and 0 <= g <= 255 and 0 <= b <= 255:
            return (r, g, b)
    return None


def format_hex(rgb: tuple[int, int, int]) -> str:
    """Format an (R, G, B) tuple as lowercase #rrggbb."""
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def color_distance_l1(
    c1: tuple[int, int, int], c2: tuple[int, int, int]
) -> int:
    """Manhattan (L1) RGB distance."""
    return abs(c1[0] - c2[0]) + abs(c1[1] - c2[1]) + abs(c1[2] - c2[2])


def get_element_paint(el: ET.Element, attr: str = "fill") -> str | None:
    """Return fill/stroke value from attribute or inline style."""
    val = el.get(attr)
    if val is not None:
        return val.strip()
    style = el.get("style") or ""
    for decl in style.split(";"):
        if ":" in decl:
            k, v = decl.split(":", 1)
            if k.strip().lower() == attr.lower():
                return v.strip()
    return None


def set_element_paint(el: ET.Element, attr: str, new_value: str) -> None:
    """Update fill/stroke value whether stored as attribute or inline style."""
    if el.get(attr) is not None:
        el.set(attr, new_value)
        return
    style = el.get("style") or ""
    parts = []
    replaced = False
    for decl in style.split(";"):
        if not decl.strip():
            continue
        if ":" in decl:
            k, v = decl.split(":", 1)
            if k.strip().lower() == attr.lower():
                parts.append(f"{k.strip()}:{new_value}")
                replaced = True
                continue
        parts.append(decl.strip())
    if replaced:
        el.set("style", ";".join(parts))
    else:
        el.set(attr, new_value)


def _parse_length(val: str | None) -> float | None:
    if not val:
        return None
    m = re.match(r"^\s*([-+]?(?:\d*\.\d+|\d+))", val)
    return float(m.group(1)) if m else None


def get_svg_dimensions(root: ET.Element) -> tuple[float, float]:
    """Return (width, height) from viewBox or width/height attributes."""
    vb = root.get("viewBox")
    if vb:
        nums = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(nums) == 4 and nums[2] > 0 and nums[3] > 0:
            return (nums[2], nums[3])
    w = _parse_length(root.get("width")) or 0.0
    h = _parse_length(root.get("height")) or 0.0
    return (w, h)


def parse_translate(transform: str | None) -> tuple[float, float]:
    """Extract simple translate(tx[, ty]) offset if present."""
    if not transform:
        return (0.0, 0.0)
    m = re.search(
        r"translate\(\s*([-+]?(?:\d*\.\d+|\d+))(?:[\s,]+([-+]?(?:\d*\.\d+|\d+)))?\s*\)",
        transform,
    )
    if not m:
        return (0.0, 0.0)
    tx = float(m.group(1))
    ty = float(m.group(2)) if m.group(2) is not None else 0.0
    return (tx, ty)


def estimate_path_bbox(
    d: str, offset: tuple[float, float] = (0.0, 0.0)
) -> tuple[float, float, float, float] | None:
    """Compute an approximate (min_x, min_y, max_x, max_y) bounding box for an SVG path."""
    tokens = TOKEN_RE.findall(d or "")
    if not tokens:
        return None

    ox, oy = offset
    cx = cy = sx = sy = 0.0
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")
    has_point = False

    def record(x: float, y: float) -> None:
        nonlocal min_x, min_y, max_x, max_y, has_point
        px, py = x + ox, y + oy
        if px < min_x:
            min_x = px
        if px > max_x:
            max_x = px
        if py < min_y:
            min_y = py
        if py > max_y:
            max_y = py
        has_point = True

    i = 0
    n = len(tokens)
    cmd = ""
    while i < n:
        tok = tokens[i]
        if tok.isalpha():
            cmd = tok
            i += 1
            if cmd in ("Z", "z"):
                cx, cy = sx, sy
                continue
        if not cmd:
            break

        def need(k: int) -> list[float] | None:
            nonlocal i
            if i + k > n:
                i = n
                return None
            vals = []
            for j in range(k):
                if tokens[i + j].isalpha():
                    return None
                vals.append(float(tokens[i + j]))
            i += k
            return vals

        if cmd in ("M", "m", "L", "l", "T", "t"):
            vals = need(2)
            if vals is None:
                break
            x, y = vals
            if cmd.islower():
                cx += x
                cy += y
            else:
                cx, cy = x, y
            record(cx, cy)
            if cmd == "M":
                sx, sy = cx, cy
                cmd = "L"
            elif cmd == "m":
                sx, sy = cx, cy
                cmd = "l"
        elif cmd in ("H", "h"):
            vals = need(1)
            if vals is None:
                break
            cx = cx + vals[0] if cmd == "h" else vals[0]
            record(cx, cy)
        elif cmd in ("V", "v"):
            vals = need(1)
            if vals is None:
                break
            cy = cy + vals[0] if cmd == "v" else vals[0]
            record(cx, cy)
        elif cmd in ("C", "c"):
            vals = need(6)
            if vals is None:
                break
            x1, y1, x2, y2, x, y = vals
            if cmd == "c":
                record(cx + x1, cy + y1)
                record(cx + x2, cy + y2)
                cx += x
                cy += y
            else:
                record(x1, y1)
                record(x2, y2)
                cx, cy = x, y
            record(cx, cy)
        elif cmd in ("S", "s", "Q", "q"):
            vals = need(4)
            if vals is None:
                break
            x1, y1, x, y = vals
            if cmd.islower():
                record(cx + x1, cy + y1)
                cx += x
                cy += y
            else:
                record(x1, y1)
                cx, cy = x, y
            record(cx, cy)
        elif cmd in ("A", "a"):
            vals = need(7)
            if vals is None:
                break
            _, _, _, _, _, x, y = vals
            if cmd == "a":
                cx += x
                cy += y
            else:
                cx, cy = x, y
            record(cx, cy)
        else:
            break

    return (min_x, min_y, max_x, max_y) if has_point else None


def estimate_background_color(arr, border: int = 8):
    """Estimate background RGB from all four image edges via per-channel median.

    More robust than sampling a single corner pixel (which fails when a border
    artifact or cropped motif touches that corner).
    """
    import numpy as np

    h, w = arr.shape[:2]
    b = max(1, min(border, h // 4, w // 4))
    samples = np.concatenate(
        [
            arr[:b, :, :3].reshape(-1, 3),
            arr[-b:, :, :3].reshape(-1, 3),
            arr[:, :b, :3].reshape(-1, 3),
            arr[:, -b:, :3].reshape(-1, 3),
        ],
        axis=0,
    )
    return np.median(samples, axis=0).astype(np.int32)


def key_color_background_mask(arr, bg_rgb=None, tolerance: int = 110):
    """Return boolean mask of pixels belonging to the key-color family."""
    import numpy as np

    rgb = arr[:, :, :3].astype(np.int32)
    if bg_rgb is None:
        bg_rgb = estimate_background_color(arr)
    else:
        bg_rgb = np.asarray(bg_rgb, dtype=np.int32)
    return np.abs(rgb - bg_rgb).sum(axis=2) < tolerance


def iter_shape_elements(root: ET.Element) -> Iterable[ET.Element]:
    """Yield all SVG shape elements in document order."""
    shape_tags = {"path", "circle", "rect", "ellipse", "polygon", "polyline", "line"}
    for el in root.iter():
        if local_tag(el.tag) in shape_tags:
            yield el
