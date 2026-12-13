"""Integration tests for trace_and_measure, verify_gate, apply_shading, and depth_line_grade."""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

import apply_shading
import depth_line_grade
import remove_background
import trace_and_measure
import verify_gate

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "ai-image-to-svg" / "examples"


def test_trace_and_measure_preserves_aspect_ratio_and_presets(tmp_path: Path):
    # Create a non-square 240x120 synthetic flat illustration
    arr = np.full((120, 240, 3), [0, 255, 0], dtype=np.uint8)
    arr[20:100, 40:200] = [230, 180, 150]
    arr[20:26, 40:200] = [30, 20, 20]
    arr[94:100, 40:200] = [30, 20, 20]
    arr[20:100, 40:46] = [30, 20, 20]
    arr[20:100, 194:200] = [30, 20, 20]
    inp = tmp_path / "wide.png"
    Image.fromarray(arr).save(inp)

    svg_def = tmp_path / "def.svg"
    render_png = tmp_path / "preview.png"
    res = trace_and_measure.trace_image(
        inp, svg_def, preset="default", render_path=render_png, render_size=400
    )
    assert res["paths"] > 0
    assert res["render"]["width"] == 400
    assert res["render"]["height"] == 200  # aspect ratio preserved (2:1)
    assert Image.open(render_png).size == (400, 200)

    svg_strict = tmp_path / "strict.svg"
    res_s = trace_and_measure.trace_image(
        inp, svg_strict, preset="strict", baseline_svg=svg_def
    )
    assert "baseline" in res_s
    assert res_s["baseline"]["paths"] == res["paths"]

    # cutout mode + automatic background removal
    svg_cutout = tmp_path / "cutout.svg"
    res_c = trace_and_measure.trace_image(
        inp, svg_cutout, preset="default", overrides={"hierarchical": "cutout"}
    )
    assert res_c["params"]["hierarchical"] == "cutout"
    svg_nobg = tmp_path / "cutout_nobg.svg"
    bg_res = remove_background.remove_bg_svg(svg_cutout, svg_nobg, tolerance=120)
    assert bg_res["removed_shapes"] >= 1
    assert bg_res["remaining_shapes"] >= 1


def test_verify_gate_contact_sheet_and_report(tmp_path: Path):
    orig = EXAMPLES / "cyber-before.jpg"
    redraw = EXAMPLES / "cyber-after.jpg"
    assert orig.is_file() and redraw.is_file()

    svg = tmp_path / "cyber.svg"
    trace_and_measure.trace_image(redraw, svg, preset="default")

    sheet = tmp_path / "gate.png"
    report = verify_gate.run_gate(
        svg,
        original_path=orig,
        redraw_path=redraw,
        baseline_svg=svg,
        sheet_path=sheet,
        panel_size=256,
    )
    assert report["structure"]["primitive_ratio"] == 0.0
    assert report["structure"]["bezier_path_ratio"] == 1.0
    assert report["baseline_comparison"]["shape_delta"] == 0
    assert sheet.is_file()
    assert len(report["contact_sheet"]["panels"]) == 3


def test_apply_shading_transparent_and_resolution_scaling(tmp_path: Path):
    h, w = 160, 160
    flat = np.full((h, w, 3), [0, 255, 0], dtype=np.uint8)
    flat[20:140, 20:140] = [200, 170, 150]

    # Original has a left-to-right lighting gradient on the subject
    orig = flat.copy().astype(np.float64)
    grad = np.linspace(0.6, 1.3, w)[None, :, None]
    orig[20:140, 20:140] = np.clip(orig[20:140, 20:140] * grad[:, 20:140], 0, 255)

    char = np.zeros((h, w), dtype=bool)
    char[20:140, 20:140] = True
    shaded = apply_shading.apply_shading_arrays(
        orig.astype(np.uint8), flat, char, clamp_lo=0.55, clamp_hi=1.5, strength=0.85
    )
    # Right side should become brighter than left side inside the subject
    assert shaded[80, 120].mean() > shaded[80, 40].mean()


def test_depth_line_grade_bands_layers_and_solid_dark_preservation():
    h, w = 120, 160
    flat = np.full((h, w, 3), [0, 255, 0], dtype=np.uint8)
    flat[10:110, 10:150] = [235, 220, 210]

    # Far thin vertical line (left, depth=0.1) and near thin vertical line (right, depth=0.9)
    flat[20:100, 30:35] = [20, 20, 20]  # 5px wide far line
    flat[20:100, 120:125] = [20, 20, 20]  # 5px wide near line
    # Large solid black block in the middle (interior must stay untouched)
    flat[35:85, 60:100] = [15, 15, 15]

    depth = np.linspace(0.0, 1.0, w)[None, :].repeat(h, axis=0).astype(np.float32)
    char = np.zeros((h, w), dtype=bool)
    char[10:110, 10:150] = True

    out = depth_line_grade.grade(
        flat, depth, char, dark_sum=330, line_max_dist=5.0, bands=3, shave_layers=1, grow_layers=2
    )
    # Far line got thinner (outer pixel shaved to fill color)
    assert out[60, 30].mean() > 150
    # Near line grew wider (adjacent pixel turned dark)
    assert out[60, 118].mean() < 100
    # Interior of large solid dark fill stayed dark
    assert out[60, 80].mean() < 30

    crop = depth_line_grade.make_debug_crop(flat, out, crop_size=64)
    assert crop.size == (132, 64)  # 64 + 4px separator + 64
