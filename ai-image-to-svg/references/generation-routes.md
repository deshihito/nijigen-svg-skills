# Generation routes — definition layer

This file is the definition layer for SVG production routes.
`SKILL.md` procedure and verification layers operate over the types
defined here. Meanings live here, not in procedure text.

## Type: ShapeClass (target shape class)

| value | definition | 判定条件 |
|---|---|---|
| `geometric` | Silhouette and interior are describable as a small set of straight edges / arcs with exact parameters | ロゴ、アイコン、UI図形。角・半径・比率が仕様として書ける |
| `organic` | Silhouette requires free curves whose control points have no spec-level meaning | キャラ、髪、顔、手、布の折れ。有機的輪郭が本人性を担う |
| `typographic` | Content is a symbol string; shape is a rendering of the string | 文字、数字、記号列 |
| `mixed` | Two or more of the above each carry identity | 判定は部位ごとに行い、全体を1値に潰さない |

Precedence: when a part matches both `geometric` and `organic`,
classify it `organic` (the stricter route wins).
When a part cannot be classified, classify it `mixed` and split it;
do not default it to `geometric`.

## Type: Route (production route)

| route_id | actor | input modality | output representation |
|---|---|---|---|
| `direct_code` | language model writing SVG text | text / spec | hand-authored elements |
| `raster_redraw_trace` | image model + tracer | raster image | traced `<path>` set |
| `code_adjust` | deterministic code | existing SVG + numeric targets | same SVG, values replaced |

## Type: ElementKind (SVG element classification, for measurement)

| value | elements / condition |
|---|---|
| `primitive` | `circle`, `rect`, `ellipse`, `polygon`, `polyline`, `line` |
| `path_bezier` | `<path>` whose `d` contains `C`, `c`, `S`, `s`, `Q`, `q`, `T`, `t`, or `A`, `a` |
| `path_line` | `<path>` whose `d` contains only `M/m/L/l/H/h/V/v/Z/z` |
| `text` | `text`, `tspan` |
| `other` | `g`, `defs`, `pattern`, `image`, others (excluded from ratio denominator) |

## Failure mode: PRIMITIVE_COLLAPSE

Definition: a `direct_code` output for an `organic` (or the organic
parts of a `mixed`) target whose shape is approximated by stacking
`primitive` elements instead of free curves.

Observable signature (all measured by `scripts/measure_svg_structure.py`):

| field | unit | meaning |
|---|---|---|
| `total_shape_elements` | count | `primitive + path_bezier + path_line` |
| `primitive_ratio` | 0.0–1.0 | `primitive / total_shape_elements` |
| `bezier_path_ratio` | 0.0–1.0 | `path_bezier / total_shape_elements` |
| `bezier_cmd_ratio` | 0.0–1.0 | bezier commands / all path commands |

### Measured reference baselines (2026-12-14, vtracer 1.0 spline default)

Empirical values measured on 5 `examples/*-after.jpg` organic illustrations
traced via `scripts/trace_and_measure.py` (default preset) and measured by
`scripts/measure_svg_structure.py`:

| sample | `total_shape_elements` | `primitive_ratio` | `bezier_path_ratio` | `bezier_cmd_ratio` |
|---|---:|---:|---:|---:|
| `cyber-after.jpg` | 123 | 0.0000 | 1.0000 | 0.9383 |
| `butterfly-after.jpg` | 206 | 0.0000 | 1.0000 | 0.9436 |
| `grammar-after.jpg` | 132 | 0.0000 | 1.0000 | 0.9337 |
| `cel-after.jpg` | 66 | 0.0000 | 1.0000 | 0.9685 |
| `photo-after.jpg` | 34 | 0.0000 | 1.0000 | 0.9494 |

Note: Even after `code_adjust` adds a shadow-type nose (`<ellipse>`) or
hatch blush (`<path>` line), traced organic SVGs keep `primitive_ratio`
near 0.0 and `bezier_path_ratio` > 0.90. Formal rejection thresholds from
ratios alone remain **UNDECIDED** pending a labeled failure corpus; until
decided, the gate is routing-based (below) and ratios are reported as
evidence.

## Routing table (ShapeClass × Route)

| ShapeClass | `direct_code` | `raster_redraw_trace` | `code_adjust` |
|---|---|---|---|
| `geometric` | allowed | allowed | allowed |
| `organic` | **prohibited — PRIMITIVE_COLLAPSE** | **required** | allowed (numeric only: colour, position of existing parts) |
| `typographic` | prohibited as paths; allowed as `<text>` elements only | prohibited for the string itself | allowed |
| `mixed` | per-part, by each part's class | per-part | per-part |

## Coverage

- member: geometric-only target — status: covered — basis: routing table row 1
- member: organic target — status: covered — basis: routing table row 2
- member: typographic target — status: covered — basis: routing table row 3 + SKILL.md concept 2 (text channel) + `scripts/clean_svg.py --add-text`
- member: mixed target — status: covered — basis: per-part split rule above
- member: unclassifiable part — status: covered — basis: precedence rule routes it to `mixed`/split, never to `geometric`
- member: close-color collapse on trace — status: covered — basis: `scripts/trace_and_measure.py --preset strict` + `scripts/patch_svg_region.py overlay`
- member: subject containing background color (inverse key collapse) — status: covered — basis: `references/post-trace-adjustments.md` §6 (pixel-mask outline extraction)
- member: element-count-dominated dense scene — status: out of scope — basis: SKILL.md concept 3 (requires compositional element reduction, not style simplification)
- member: texture/density-as-content illustration — status: out of scope — basis: SKILL.md concept 2 (requires creating a new derivative work rather than conversion)
