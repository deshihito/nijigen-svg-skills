"""Unit tests for SVG deterministic tools (stdlib-only + raster bg removal)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
from PIL import Image

import adjust_svg_colors
import clean_svg
import measure_svg_structure
import patch_svg_region
import remove_background

SAMPLE_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">
  <path d="M 0 0 L 200 0 L 200 200 L 0 200 Z" fill="#00ff00"/>
  <path d="M 40 40 C 60 20, 140 20, 160 40 C 180 80, 140 160, 100 160 C 60 160, 20 80, 40 40 Z" fill="#e8b49a"/>
  <path d="M 70 80 C 80 70, 90 70, 95 80 Z" fill="#2b1d1d"/>
  <path d="M 85 110 L 86 110 L 86 111 L 85 111 Z" fill="#2b1d1d"/>
  <path d="M 100 100 L 110 100 L 110 110 L 100 110 Z" fill="#02fa05"/>
</svg>
"""

CLOSEUP_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">
  <path d="M 10 0 L 190 0 L 200 200 L 0 200 Z" fill="#25242a"/>
  <path d="M 0 0 L 30 0 L 0 40 Z" fill="#02fc01"/>
  <path d="M 175 0 L 200 0 L 200 35 Z" fill="#08f905"/>
  <path d="M 170 150 L 200 140 L 200 200 L 180 200 Z" fill="#04fb02"/>
</svg>
"""


def test_measure_svg_structure_basic_and_detailed(tmp_path: Path):
    svg = tmp_path / "sample.svg"
    svg.write_text(SAMPLE_SVG, encoding="utf-8")

    res = measure_svg_structure.measure(str(svg), detailed=True)
    assert res["total_shape_elements"] == 5
    assert res["primitive"] == 0
    assert res["path_bezier"] == 2
    assert res["path_line"] == 3
    assert res["primitive_ratio"] == 0.0
    assert res["bezier_path_ratio"] == 0.4
    assert res["width"] == 200.0
    assert res["height"] == 200.0
    assert res["unique_fill_colors"] == 4


def test_remove_background_svg_removes_key_family(tmp_path: Path):
    src = tmp_path / "in.svg"
    dst = tmp_path / "out.svg"
    src.write_text(SAMPLE_SVG, encoding="utf-8")

    res = remove_background.remove_bg_svg(src, dst, tolerance=60)
    assert res["key_color"] == "#00ff00"
    assert res["removed_shapes"] == 2  # outer green + enclosed near-green (#02fa05)
    assert res["remaining_shapes"] == 3

    # edge_only keeps the enclosed near-green path
    dst_edge = tmp_path / "out_edge.svg"
    res_edge = remove_background.remove_bg_svg(src, dst_edge, tolerance=60, edge_only=True)
    assert res_edge["removed_shapes"] == 1
    assert res_edge["remaining_shapes"] == 4


def test_remove_background_svg_closeup_auto_detects_corner_key_color(tmp_path: Path):
    """Close-up where dark hair/outfit spans edges must still auto-detect green corners."""
    src = tmp_path / "closeup.svg"
    dst = tmp_path / "closeup_out.svg"
    src.write_text(CLOSEUP_SVG, encoding="utf-8")

    res = remove_background.remove_bg_svg(src, dst, tolerance=90)
    assert res["removed_shapes"] == 3
    assert res["remaining_shapes"] == 1
    assert "#25242a" in dst.read_text(encoding="utf-8")


def test_remove_background_raster_transparent_and_defringe(tmp_path: Path):
    # 100x100 green background, red square subject, small enclosed green hole, tiny stray dot
    arr = np.zeros((100, 100, 3), dtype=np.uint8)
    arr[:, :] = [0, 255, 0]
    arr[20:80, 20:80] = [220, 60, 60]
    arr[45:55, 45:55] = [0, 250, 5]  # enclosed key hole
    arr[5:8, 5:8] = [50, 50, 50]  # 9px stray island

    src = tmp_path / "flat.png"
    dst = tmp_path / "out.png"
    Image.fromarray(arr).save(src)

    res = remove_background.remove_bg_raster(src, dst, min_island_px=30, defringe=1)
    assert res["key_color"] == "#00ff00"
    assert res["removed_islands"] == 1

    out = np.asarray(Image.open(dst))
    assert out.shape == (100, 100, 4)
    assert out[0, 0, 3] == 0  # outer background transparent
    assert out[50, 50, 3] == 0  # enclosed hole transparent
    assert out[6, 6, 3] == 0  # stray island removed
    assert out[30, 30, 3] == 255  # subject opaque


def test_adjust_svg_colors_inspect_replace_and_shift(tmp_path: Path):
    src = tmp_path / "in.svg"
    dst = tmp_path / "out.svg"
    src.write_text(SAMPLE_SVG, encoding="utf-8")

    pal = adjust_svg_colors.inspect_palette(src)
    assert pal["unique_colors"] == 4

    res = adjust_svg_colors.replace_colors(
        src, dst, mappings=[((232, 180, 154), (242, 200, 176))], tolerance=10
    )
    assert res["replaced_elements"] == 1
    assert "#f2c8b0" in dst.read_text(encoding="utf-8")

    # Reference region median calibration
    ref = tmp_path / "ref.png"
    ref_arr = np.full((40, 40, 3), [250, 210, 190], dtype=np.uint8)
    Image.fromarray(ref_arr).save(ref)
    med = adjust_svg_colors.measure_region_median(ref, "5,5,20,20")
    assert med == (250, 210, 190)


def test_patch_svg_region_overlay_and_parts(tmp_path: Path):
    base = tmp_path / "base.svg"
    crop = tmp_path / "crop.svg"
    out = tmp_path / "patched.svg"
    base.write_text(SAMPLE_SVG, encoding="utf-8")
    crop.write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" width="50" height="50">
          <path d="M 0 0 L 50 0 L 50 50 L 0 50 Z" fill="#00ff00"/>
          <path d="M 10 10 C 15 5, 25 5, 30 10 Z" fill="#2b1d1d"/>
        </svg>""",
        encoding="utf-8",
    )

    class Args:
        pass

    ov_args = Args()
    ov_args.base = str(base)
    ov_args.crop = str(crop)
    ov_args.output = str(out)
    ov_args.offset = "50,60"
    ov_args.scale = 0.8
    ov_args.max_area_ratio = 0.65
    ov_args.include_color = []
    ov_args.exclude_color = []
    ov_args.color_tolerance = 60
    ov_args.group_id = "patch-eye"

    ov_res = patch_svg_region.cmd_overlay(ov_args)
    assert ov_res["dropped_full_frame_lids"] == 1
    assert ov_res["kept_paths"] == 1

    # Add dot nose with >2% warning check
    nose_out = tmp_path / "nose.svg"
    n_args = Args()
    n_args.base = str(out)
    n_args.output = str(nose_out)
    n_args.type = "dot"
    n_args.x = 100
    n_args.y = 100
    n_args.size = 6
    n_args.color = "#2b1d1d"
    n_args.angle = -5
    n_args.opacity = 0.28
    n_args.face_width = 200
    n_res = patch_svg_region.cmd_add_nose(n_args)
    assert len(n_res["warnings"]) == 1  # 6/200 = 3% > 2%

    # Add shadow nose and blush
    shadow_out = tmp_path / "shadow.svg"
    n_args.base = str(nose_out)
    n_args.output = str(shadow_out)
    n_args.type = "shadow"
    n_args.face_width = None
    patch_svg_region.cmd_add_nose(n_args)
    assert "feGaussianBlur" in shadow_out.read_text(encoding="utf-8")

    blush_out = tmp_path / "blush.svg"
    b_args = Args()
    b_args.base = str(shadow_out)
    b_args.output = str(blush_out)
    b_args.x = 70
    b_args.y = 110
    b_args.width = 20
    b_args.length = 10
    b_args.strokes = 3
    b_args.angle = 55
    b_args.stroke_width = 2.0
    b_args.color = "#d97a86"
    b_args.group_id = "patch-blush"
    b_res = patch_svg_region.cmd_add_blush(b_args)
    assert b_res["strokes"] == 3


def test_clean_svg_viewbox_speckle_grouping_and_text(tmp_path: Path):
    src = tmp_path / "in.svg"
    dst = tmp_path / "clean.svg"
    src.write_text(SAMPLE_SVG, encoding="utf-8")

    res = clean_svg.clean_svg(
        src,
        dst,
        min_bbox_area=2.0,
        group_by_color=True,
        texts=["テスト|50,30|20|#111111|sans-serif"],
    )
    assert res["viewbox_added"] is True
    assert res["dropped_tiny_paths"] == 1  # 1x1 path dropped
    assert res["groups_created"] >= 3
    assert res["texts_added"] == 1

    root = ET.parse(dst).getroot()
    assert root.get("viewBox") == "0 0 200 200"
    assert "テスト" in dst.read_text(encoding="utf-8")
