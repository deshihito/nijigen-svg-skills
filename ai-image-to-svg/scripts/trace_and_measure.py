#!/usr/bin/env python3
"""Trace a (flattened) raster image to SVG with calibrated VTracer presets and
report path count / byte size.

Supports both vtracer 0.x (convert_pixels_to_svg) and vtracer 1.x (Config +
convert_pixels).

Fixed presets keep measurements comparable across runs and images:
  default : calibrated standard settings (comparable baseline)
  strict  : higher color precision & smaller speckle threshold for close-color
            collapse recovery (SKILL.md concept 5)
  loose   : fine-detail crop re-trace for region overlay recovery

Use --hierarchical cutout when delivering a transparent SVG so removing
key-color background paths does not expose an underlying stacked base layer.

Usage:
    python3 trace_and_measure.py input.png output.svg [--preset default]
        [--hierarchical stacked|cutout] [--render preview.png]
        [--render-size 768] [--baseline orig.svg] [--json stats.json]

Requires: vtracer, pillow. cairosvg is optional (only for --render).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PRESETS: dict[str, dict] = {
    "default": {
        "colormode": "color",
        "hierarchical": "stacked",
        "mode": "spline",
        "filter_speckle": 16,
        "color_precision": 5,
        "layer_difference": 24,
        "corner_threshold": 60,
        "length_threshold": 6.0,
        "splice_threshold": 45,
        "path_precision": 2,
    },
    "strict": {
        "colormode": "color",
        "hierarchical": "stacked",
        "mode": "spline",
        "filter_speckle": 4,
        "color_precision": 7,
        "layer_difference": 10,
        "corner_threshold": 60,
        "length_threshold": 4.0,
        "splice_threshold": 45,
        "path_precision": 2,
    },
    "loose": {
        "colormode": "color",
        "hierarchical": "stacked",
        "mode": "spline",
        "filter_speckle": 2,
        "color_precision": 8,
        "layer_difference": 8,
        "corner_threshold": 60,
        "length_threshold": 3.5,
        "splice_threshold": 45,
        "path_precision": 2,
    },
}


def compute_render_dimensions(
    width: int, height: int, max_side: int
) -> tuple[int, int]:
    """Preserve aspect ratio while fitting the longest edge to max_side."""
    if width <= 0 or height <= 0:
        return (max_side, max_side)
    if width >= height:
        out_w = max_side
        out_h = max(1, int(round(max_side * height / width)))
    else:
        out_h = max_side
        out_w = max(1, int(round(max_side * width / height)))
    return (out_w, out_h)


def _run_vtracer(vtracer_mod, im, params: dict) -> str:
    """Invoke vtracer compatibly across 0.x and 1.x APIs."""
    if hasattr(vtracer_mod, "convert_pixels") and hasattr(vtracer_mod, "Config"):
        # vtracer 1.x API
        v1_kwargs = {
            "clustering": "color-cluster"
            if params.get("colormode", "color") == "color"
            else "binary",
            "hierarchical": params.get("hierarchical", "stacked"),
            "mode": params["mode"],
            "filter_speckle": params["filter_speckle"],
            "color_precision": params["color_precision"],
            "layer_difference": params["layer_difference"],
            "corner_threshold": params["corner_threshold"],
            "length_threshold": params["length_threshold"],
            "splice_threshold": params["splice_threshold"],
            "path_precision": params["path_precision"],
        }
        cfg = vtracer_mod.Config(**v1_kwargs)
        return vtracer_mod.convert_pixels(im.tobytes(), im.size[0], im.size[1], config=cfg)

    if hasattr(vtracer_mod, "convert_pixels_to_svg"):
        # vtracer 0.x API
        pixels = list(im.getdata())
        return vtracer_mod.convert_pixels_to_svg(pixels, im.size, **params)

    raise RuntimeError("unsupported vtracer version: neither convert_pixels nor convert_pixels_to_svg found")


def trace_image(
    input_path: str | Path,
    output_path: str | Path,
    preset: str = "default",
    overrides: dict | None = None,
    render_path: str | Path | None = None,
    render_size: int = 768,
    baseline_svg: str | Path | None = None,
) -> dict:
    try:
        import vtracer
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("missing dependency: pip install vtracer pillow") from exc

    params = dict(PRESETS[preset])
    if overrides:
        for k, v in overrides.items():
            if v is not None:
                params[k] = v

    im = Image.open(input_path).convert("RGBA")
    svg = _run_vtracer(vtracer, im, params)

    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(svg, encoding="utf-8")

    path_count = svg.count("<path")
    byte_size = len(svg.encode("utf-8"))

    result: dict = {
        "input": str(input_path),
        "output": str(output_path),
        "width": im.size[0],
        "height": im.size[1],
        "preset": preset,
        "params": params,
        "paths": path_count,
        "bytes": byte_size,
    }

    if baseline_svg:
        base_text = Path(baseline_svg).read_text(encoding="utf-8")
        base_paths = base_text.count("<path")
        base_bytes = len(base_text.encode("utf-8"))
        result["baseline"] = {
            "file": str(baseline_svg),
            "paths": base_paths,
            "bytes": base_bytes,
            "path_delta": path_count - base_paths,
            "byte_delta": byte_size - base_bytes,
            "path_ratio": round(path_count / base_paths, 4) if base_paths else None,
            "byte_ratio": round(byte_size / base_bytes, 4) if base_bytes else None,
        }

    if render_path:
        try:
            from cairosvg import svg2png

            out_w, out_h = compute_render_dimensions(im.size[0], im.size[1], render_size)
            rp = Path(render_path)
            rp.parent.mkdir(parents=True, exist_ok=True)
            svg2png(
                bytestring=svg.encode("utf-8"),
                write_to=str(rp),
                output_width=out_w,
                output_height=out_h,
            )
            result["render"] = {
                "file": str(rp),
                "width": out_w,
                "height": out_h,
            }
        except ImportError:
            result["render_warning"] = "skip render: pip install cairosvg"

    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Trace raster image to SVG and measure.")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--preset", choices=sorted(PRESETS), default="default")
    ap.add_argument(
        "--hierarchical",
        choices=["stacked", "cutout"],
        default=None,
        help="use 'cutout' for transparent SVG delivery (prevents base-layer bleed-through on bg removal)",
    )
    ap.add_argument("--filter-speckle", type=int, default=None)
    ap.add_argument("--color-precision", type=int, default=None)
    ap.add_argument("--layer-difference", type=int, default=None)
    ap.add_argument("--corner-threshold", type=int, default=None)
    ap.add_argument("--length-threshold", type=float, default=None)
    ap.add_argument("--splice-threshold", type=int, default=None)
    ap.add_argument("--path-precision", type=int, default=None)
    ap.add_argument("--render", help="also render a PNG preview (needs cairosvg)")
    ap.add_argument(
        "--render-size",
        type=int,
        default=768,
        help="longest edge in pixels for --render (preserves aspect ratio)",
    )
    ap.add_argument(
        "--baseline",
        help="compare path/byte count against a baseline SVG (e.g. direct trace)",
    )
    ap.add_argument("--json", dest="json_out", help="write metrics JSON (use '-' for stdout)")
    args = ap.parse_args()

    overrides = {
        "hierarchical": args.hierarchical,
        "filter_speckle": args.filter_speckle,
        "color_precision": args.color_precision,
        "layer_difference": args.layer_difference,
        "corner_threshold": args.corner_threshold,
        "length_threshold": args.length_threshold,
        "splice_threshold": args.splice_threshold,
        "path_precision": args.path_precision,
    }

    try:
        res = trace_image(
            args.input,
            args.output,
            preset=args.preset,
            overrides=overrides,
            render_path=args.render,
            render_size=args.render_size,
            baseline_svg=args.baseline,
        )
    except (RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.json_out == "-":
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    print(f"input:  {res['input']} ({res['width']}x{res['height']})")
    print(f"output: {res['output']} [preset={res['preset']}, hierarchical={res['params']['hierarchical']}]")
    print(f"paths:  {res['paths']}")
    print(f"bytes:  {res['bytes']}")
    if "baseline" in res:
        b = res["baseline"]
        print(
            f"delta:  paths {b['path_delta']:+d} ({b['path_ratio']}x), "
            f"bytes {b['byte_delta']:+d} ({b['byte_ratio']}x)"
        )
    if "render" in res:
        r = res["render"]
        print(f"render: {r['file']} ({r['width']}x{r['height']})")
    elif "render_warning" in res:
        print(res["render_warning"], file=sys.stderr)

    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
