#!/usr/bin/env python3
"""Procedural low-poly shop & upgrade props generator (Batch B2) for giant-tree clicker.

Generates 6 watertight, flat-shaded .glb static world props with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, and origin (0, 0, 0) at the
CENTER OF THE BASE (min Y = 0.0, centered in X and Z):

  1) merchant_stand   — Прилавок торговца (2.50 x 2.20 m, ~1800 tris)
  2) tool_stand       — Стенд инструментов (base 3.00 x 0.90 m, 5 hooks, ~1400 tris)
  3) upgrade_pedestal — Пьедестал улучшения (Ø1.00 x 0.80 m, ~900 tris)
  4) sign_board       — Вывеска (board 2.20 x 1.20 m on 2.40 m posts, ~800 tris)
  5) log_pile_sale    — Штабель на продажу (3.00 x 1.20 x 1.50 m, Ø0.35 m logs, ~1200 tris)
  6) coin_pile        — Куча монет (16 coins Ø0.12–0.18 x 0.03 m, Ø1.00 m pile, ~600 tris)

Reuses MeshBuilder, glTF 2.0 binary exporter, and math helpers from make_prop.py.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from make_prop import (  # noqa: E402
    ColorRGB,
    MeshBuilder,
    Vec3,
    hex_to_linear,
    rot_x,
    rot_y,
    rot_z,
    v_add,
    v_cross,
    v_dot,
    v_len,
    v_norm,
    v_scale,
    v_sub,
)

# ---------------------------------------------------------------------------
# Shop & Upgrades Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Base palette:
#   Wood: #8A6239 | Metal: #6E7681
#   Bright accents: Orange #E8833A | Turquoise #3AA6A0 | Warm Yellow #E8C15A
# ---------------------------------------------------------------------------

SHOP_PALETTE: Dict[str, ColorRGB] = {
    # Primary timber (#8A6239) and natural shades
    "wood_main": hex_to_linear("#8A6239"),
    "wood_light": hex_to_linear("#A07549"),
    "wood_warm": hex_to_linear("#966C41"),
    "wood_dark": hex_to_linear("#6B4B2A"),
    "wood_deep": hex_to_linear("#4E351D"),
    # Bark & fresh-cut light wood for logs on sale
    "bark_dark": hex_to_linear("#5A3E24"),
    "bark_mid": hex_to_linear("#6F4E2E"),
    "bark_light": hex_to_linear("#825D38"),
    "wood_cut": hex_to_linear("#DEC08E"),
    "wood_cut_alt": hex_to_linear("#D2B17E"),
    "wood_ring": hex_to_linear("#B38F5C"),
    "wood_pith": hex_to_linear("#987648"),
    # Metal (#6E7681) and shades
    "metal_main": hex_to_linear("#6E7681"),
    "metal_light": hex_to_linear("#8C95A2"),
    "metal_dark": hex_to_linear("#4F5660"),
    "metal_deep": hex_to_linear("#373D45"),
    # Bright Accent 1: Orange (#E8833A)
    "orange_main": hex_to_linear("#E8833A"),
    "orange_light": hex_to_linear("#F69C58"),
    "orange_dark": hex_to_linear("#C46522"),
    # Bright Accent 2: Turquoise (#3AA6A0)
    "turq_main": hex_to_linear("#3AA6A0"),
    "turq_light": hex_to_linear("#56C8C2"),
    "turq_dark": hex_to_linear("#267A75"),
    "turq_glow": hex_to_linear("#5DF7EE"),      # Vivid glowing vertex color for pedestal ring
    "turq_glow_hi": hex_to_linear("#8BFFFA"),   # Brightest energy highlight
    # Bright Accent 3: Warm Yellow (#E8C15A)
    "yellow_main": hex_to_linear("#E8C15A"),
    "yellow_light": hex_to_linear("#F7D87B"),
    "yellow_dark": hex_to_linear("#C49A35"),
    "yellow_deep": hex_to_linear("#9E7722"),
    # Warm off-white / parchment accent for contrast stripes & price displays
    "cream_main": hex_to_linear("#EFE6D5"),
    "cream_dark": hex_to_linear("#D7CBB4"),
    "glass_dark": hex_to_linear("#2B3840"),
}


# ---------------------------------------------------------------------------
# Deterministic Helpers & Guaranteed-Outward Watertight Primitives
# ---------------------------------------------------------------------------

def _hash(i: float, seed: float = 0.0) -> float:
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _signed_area_2d(pts: Sequence[Tuple[float, float]]) -> float:
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        area += x0 * y1 - x1 * y0
    return 0.5 * area


def add_extruded_xy(
    m: MeshBuilder,
    poly_xy: Sequence[Tuple[float, float]],
    z0: float,
    z1: float,
    side_color: ColorRGB,
    front_color: ColorRGB | None = None,
    back_color: ColorRGB | None = None,
    side_colors: Sequence[ColorRGB] | None = None,
    transform: Callable[[Vec3], Vec3] | None = None,
) -> None:
    """Extrude a convex 2D XY polygon from z0 to z1 (z1 > z0) with guaranteed outward normals."""
    if z1 < z0:
        z0, z1 = z1, z0
    pts = list(poly_xy)
    if _signed_area_2d(pts) < 0.0:
        pts.reverse()  # Ensure CCW when viewed from +Z

    ring0 = [(x, y, z0) for x, y in pts]
    ring1 = [(x, y, z1) for x, y in pts]
    if transform is not None:
        ring0 = [transform(p) for p in ring0]
        ring1 = [transform(p) for p in ring1]

    per_seg = [list(side_colors)] if side_colors is not None else None
    m.add_loft_rings(
        [ring0, ring1],
        [side_color],
        cap_start=True,
        cap_end=True,
        cap_start_color=back_color if back_color is not None else side_color,
        cap_end_color=front_color if front_color is not None else side_color,
        per_segment_colors=per_seg,
    )


def add_extruded_yz(
    m: MeshBuilder,
    poly_yz: Sequence[Tuple[float, float]],
    x0: float,
    x1: float,
    side_color: ColorRGB,
    neg_x_color: ColorRGB | None = None,
    pos_x_color: ColorRGB | None = None,
    side_colors: Sequence[ColorRGB] | None = None,
    transform: Callable[[Vec3], Vec3] | None = None,
) -> None:
    """Extrude a convex 2D YZ polygon from x0 to x1 (x1 > x0) with guaranteed outward normals."""
    if x1 < x0:
        x0, x1 = x1, x0
    pts = list(poly_yz)
    if _signed_area_2d(pts) < 0.0:
        pts.reverse()  # Ensure CCW when viewed from +X (y-axis horizontal, z-axis vertical -> e1 x e2 = +X)

    ring0 = [(x0, y, z) for y, z in pts]
    ring1 = [(x1, y, z) for y, z in pts]
    if transform is not None:
        ring0 = [transform(p) for p in ring0]
        ring1 = [transform(p) for p in ring1]

    per_seg = [list(side_colors)] if side_colors is not None else None
    m.add_loft_rings(
        [ring0, ring1],
        [side_color],
        cap_start=True,
        cap_end=True,
        cap_start_color=neg_x_color if neg_x_color is not None else side_color,
        cap_end_color=pos_x_color if pos_x_color is not None else side_color,
        per_segment_colors=per_seg,
    )


def add_extruded_xz(
    m: MeshBuilder,
    poly_xz: Sequence[Tuple[float, float]],
    y0: float,
    y1: float,
    side_color: ColorRGB,
    bot_color: ColorRGB | None = None,
    top_color: ColorRGB | None = None,
    transform: Callable[[Vec3], Vec3] | None = None,
) -> None:
    """Extrude a convex 2D XZ polygon from y0 to y1 (y1 > y0) with guaranteed outward normals."""
    if y1 < y0:
        y0, y1 = y1, y0
    pts = list(poly_xz)
    # Viewed from +Y, X is right and -Z is up, so CCW in (X, -Z) has positive signed area in (x, -z)
    area_top = _signed_area_2d([(x, -z) for x, z in pts])
    if area_top < 0.0:
        pts.reverse()

    ring0 = [(x, y0, z) for x, z in pts]
    ring1 = [(x, y1, z) for x, z in pts]
    if transform is not None:
        ring0 = [transform(p) for p in ring0]
        ring1 = [transform(p) for p in ring1]

    m.add_loft_rings(
        [ring0, ring1],
        [side_color],
        cap_start=True,
        cap_end=True,
        cap_start_color=bot_color if bot_color is not None else side_color,
        cap_end_color=top_color if top_color is not None else side_color,
    )


def add_cylinder_y(
    m: MeshBuilder,
    center_xz: Tuple[float, float],
    y0: float,
    y1: float,
    r0: float,
    r1: float,
    segments: int,
    side_color: ColorRGB,
    bot_color: ColorRGB | None = None,
    top_color: ColorRGB | None = None,
    angle_offset: float = 0.0,
) -> None:
    """Add a watertight vertical cylinder/frustum."""
    m.add_lathe_y(
        [(r0, y0), (r1, y1)],
        segments=segments,
        band_colors=[side_color],
        center_xz=center_xz,
        angle_offset=angle_offset,
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=bot_color if bot_color is not None else side_color,
        cap_top_color=top_color if top_color is not None else side_color,
    )


def add_pyramid_stud(
    m: MeshBuilder,
    base_center: Vec3,
    normal: Vec3,
    radius: float,
    height: float,
    base_color: ColorRGB,
    tip_color: ColorRGB,
    sides: int = 4,
    angle_offset: float = math.pi * 0.25,
) -> None:
    """Add a watertight low-poly faceted nail/rivet stud pointing along `normal`."""
    w = v_norm(normal)
    ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w))
    v = v_cross(w, u)  # U x V = W

    ring0: List[Vec3] = []
    ring1: List[Vec3] = []
    p_mid = v_add(base_center, v_scale(w, height * 0.45))
    p_tip = v_add(base_center, v_scale(w, height))
    for j in range(sides):
        theta = angle_offset + (2.0 * math.pi * j) / sides
        d = v_add(v_scale(u, math.cos(theta)), v_scale(v, math.sin(theta)))
        ring0.append(v_add(base_center, v_scale(d, radius)))
        ring1.append(v_add(p_mid, v_scale(d, radius * 0.72)))

    m.add_loft_rings(
        [ring0, ring1],
        [base_color],
        cap_start=True,
        cap_end=False,
        cap_start_color=base_color,
    )
    for j in range(sides):
        jn = (j + 1) % sides
        m.add_tri(ring1[j], ring1[jn], p_tip, tip_color)


def add_curved_hook(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    radii: Sequence[float],
    segments: int,
    color: ColorRGB,
    tip_color: ColorRGB | None = None,
) -> None:
    """Sweep a watertight curved cylindrical rod/hook along 3D polyline `pts`."""
    n = len(pts)
    tangents: List[Vec3] = []
    for i in range(n):
        if i == 0:
            t = v_sub(pts[1], pts[0])
        elif i == n - 1:
            t = v_sub(pts[-1], pts[-2])
        else:
            t = v_sub(pts[i + 1], pts[i - 1])
        tangents.append(v_norm(t))

    t0 = tangents[0]
    ref = (1.0, 0.0, 0.0) if abs(t0[0]) < 0.9 else (0.0, 1.0, 0.0)
    u = v_norm(v_cross(ref, t0))
    v = v_norm(v_cross(t0, u))

    rings: List[List[Vec3]] = []
    for i in range(n):
        ti = tangents[i]
        if i > 0:
            u_proj = v_sub(u, v_scale(ti, v_dot(u, ti)))
            if v_len(u_proj) < 1e-6:
                ref2 = (1.0, 0.0, 0.0) if abs(ti[0]) < 0.9 else (0.0, 1.0, 0.0)
                u = v_norm(v_cross(ref2, ti))
            else:
                u = v_norm(u_proj)
            v = v_norm(v_cross(ti, u))

        r = radii[i]
        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            off = v_add(v_scale(u, r * math.cos(theta)), v_scale(v, r * math.sin(theta)))
            ring.append(v_add(pts[i], off))
        rings.append(ring)

    band_cols = [color] * (n - 1)
    if tip_color is not None and len(band_cols) >= 2:
        band_cols[-1] = tip_color
    m.add_loft_rings(
        rings,
        band_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=color,
        cap_end_color=tip_color if tip_color is not None else color,
    )


# ---------------------------------------------------------------------------
# 1) merchant_stand — Прилавок торговца (2.50 x 2.20 m, ~1800 tris)
# ---------------------------------------------------------------------------

def make_merchant_stand() -> MeshBuilder:
    """1) Merchant stall: 2.50 m wide, 2.20 m tall, 2-color striped awning,
    timber counter, display shelf with 2 goods, and mechanical cash register."""
    m = MeshBuilder("MerchantStand")

    stand_w = 2.50          # Exact total width (awning span)
    stand_h = 2.20          # Exact total height (awning ridge cap)
    counter_w = 2.28        # Main counter body width
    counter_d = 0.88        # Main counter body depth
    counter_h = 0.92        # Countertop top surface Y
    slab_w = 2.40           # Overhanging counter slab width
    slab_d = 1.02           # Overhanging counter slab depth

    # --- A) Grounded timber counter base & panelled front/sides ---
    # Heavy plinth / kickplate resting solidly on y = 0
    m.add_box((0.0, 0.055, 0.0), (counter_w + 0.04, 0.11, counter_d + 0.04), SHOP_PALETTE["wood_deep"])

    # Solid inner counter body (recessed slightly so front planks stand out cleanly)
    m.add_box((0.0, 0.49, 0.0), (counter_w - 0.06, 0.78, counter_d - 0.08), SHOP_PALETTE["wood_dark"])

    # Vertical front planks (+Z face, 9 warm timber slats)
    n_front_planks = 9
    plank_span_x = counter_w - 0.24
    pw = plank_span_x / n_front_planks
    z_front = counter_d * 0.5
    for i in range(n_front_planks):
        px = -plank_span_x * 0.5 + (i + 0.5) * pw
        col = SHOP_PALETTE["wood_main"] if i % 2 == 0 else SHOP_PALETTE["wood_light"]
        m.add_box((px, 0.49, z_front - 0.02), (pw * 0.88, 0.74, 0.036), col)

    # Front counter framing rails (top, mid decorative turquoise accent rail, bottom)
    m.add_box((0.0, 0.145, z_front - 0.005), (counter_w, 0.075, 0.055), SHOP_PALETTE["wood_dark"])
    m.add_box((0.0, 0.835, z_front - 0.005), (counter_w, 0.080, 0.055), SHOP_PALETTE["wood_dark"])
    # Colorful front decorative fascia strip (turquoise + warm yellow plaque)
    m.add_box((0.0, 0.50, z_front + 0.012), (counter_w - 0.36, 0.16, 0.028), SHOP_PALETTE["turq_main"])
    m.add_box((0.0, 0.50, z_front + 0.026), (counter_w - 0.44, 0.10, 0.016), SHOP_PALETTE["yellow_main"])
    # Decorative metal bolts on front fascia
    for bx in (-0.82, 0.82):
        for by in (0.46, 0.54):
            m.add_box((bx, by, z_front + 0.036), (0.022, 0.022, 0.014), SHOP_PALETTE["metal_dark"])

    # Side horizontal planks (-X and +X faces)
    for sx in (-1.0, 1.0):
        px = sx * (counter_w * 0.5 - 0.02)
        for k in range(4):
            py = 0.21 + k * 0.185
            col = SHOP_PALETTE["wood_main"] if k % 2 == 0 else SHOP_PALETTE["wood_warm"]
            m.add_box((px, py, 0.0), (0.036, 0.165, counter_d - 0.16), col)

    # Rear recessed merchant under-shelf (-Z side)
    m.add_box((0.0, 0.46, -counter_d * 0.5 + 0.16), (counter_w - 0.24, 0.04, 0.32), SHOP_PALETTE["wood_warm"])

    # Countertop slab (chamfered overhang + plank slats on top)
    m.add_box((0.0, counter_h - 0.035, 0.02), (slab_w, 0.07, slab_d), SHOP_PALETTE["wood_dark"])
    for k in range(3):
        pz = -0.32 + k * 0.34
        col = SHOP_PALETTE["wood_light"] if k != 1 else SHOP_PALETTE["wood_main"]
        m.add_box((0.0, counter_h + 0.008, pz), (slab_w - 0.06, 0.018, 0.31), col)
    # Iron corner protective plates on countertop corners
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.add_box(
                (sx * (slab_w * 0.5 - 0.03), counter_h - 0.03, sz * (slab_d * 0.5 - 0.03) + 0.02),
                (0.08, 0.085, 0.08),
                SHOP_PALETTE["metal_main"],
            )

    # --- B) 4 Vertical Corner Posts + Awning Support Frame ---
    post_x = counter_w * 0.5 - 0.07   # ±1.07 m
    z_post_back = -counter_d * 0.5 + 0.07   # -0.37 m
    z_post_front = counter_d * 0.5 - 0.07   # +0.37 m
    h_post_back = 2.09
    h_post_front = 1.94

    # Back 2 tall posts (from y = 0 to y = h_post_back)
    for sx in (-1.0, 1.0):
        m.add_chamfered_beam(
            (sx * post_x, h_post_back * 0.5, z_post_back),
            (0.11, h_post_back, 0.11),
            SHOP_PALETTE["wood_dark"],
            chamfer=0.015,
            axis="y",
        )
        # Iron foot collar at base
        m.add_box((sx * post_x, 0.09, z_post_back), (0.13, 0.14, 0.13), SHOP_PALETTE["metal_dark"])
        # Iron collar at counter joint
        m.add_box((sx * post_x, counter_h + 0.05, z_post_back), (0.13, 0.07, 0.13), SHOP_PALETTE["metal_main"])

    # Front 2 posts (from y = 0 to y = h_post_front)
    for sx in (-1.0, 1.0):
        m.add_chamfered_beam(
            (sx * post_x, h_post_front * 0.5, z_post_front),
            (0.11, h_post_front, 0.11),
            SHOP_PALETTE["wood_dark"],
            chamfer=0.015,
            axis="y",
        )
        m.add_box((sx * post_x, 0.09, z_post_front), (0.13, 0.14, 0.13), SHOP_PALETTE["metal_dark"])
        m.add_box((sx * post_x, counter_h + 0.05, z_post_front), (0.13, 0.07, 0.13), SHOP_PALETTE["metal_main"])

    # Top horizontal purlin beams (front & back) + side sloped rafters + diagonal knee braces
    m.add_box((0.0, h_post_back - 0.03, z_post_back), (stand_w - 0.12, 0.085, 0.085), SHOP_PALETTE["wood_dark"])
    m.add_box((0.0, h_post_front - 0.03, z_post_front), (stand_w - 0.12, 0.085, 0.085), SHOP_PALETTE["wood_dark"])

    # Diagonal knee braces under the front beam
    for sx in (-1.0, 1.0):
        p_top = (sx * (post_x - 0.24), h_post_front - 0.06, z_post_front)
        p_side = (sx * (post_x - 0.02), h_post_front - 0.30, z_post_front)
        m.add_cylinder_between(p_side, p_top, 0.032, 0.032, 6, SHOP_PALETTE["wood_main"])

    # Side tie beams connecting front & back posts near top
    for sx in (-1.0, 1.0):
        m.add_cylinder_between(
            (sx * post_x, h_post_back - 0.04, z_post_back),
            (sx * post_x, h_post_front - 0.04, z_post_front),
            0.042,
            0.042,
            6,
            SHOP_PALETTE["wood_dark"],
        )

    # --- C) Striped Awning (9 alternating stripes: Orange #E8833A & Warm Yellow #E8C15A) ---
    # Slopes smoothly from rear ridge (y = 2.18, z = -0.58) down to front eaves (y = 1.85, z = +0.72)
    z_awn_back = -0.58
    y_awn_back = 2.16
    z_awn_front = 0.72
    y_awn_front = 1.86
    awn_thick = 0.042

    # Subtle peak ridge beam right at y = 2.20 m along the rear top edge
    m.add_box((0.0, stand_h - 0.025, z_awn_back + 0.04), (stand_w, 0.05, 0.09), SHOP_PALETTE["wood_dark"])

    n_stripes = 7
    stripe_w = stand_w / n_stripes
    # Cross-section of a sloped awning panel in YZ plane
    slope_poly_yz = [
        (y_awn_back - awn_thick, z_awn_back),
        (y_awn_front - awn_thick, z_awn_front),
        (y_awn_front, z_awn_front),
        (y_awn_back, z_awn_back),
    ]
    # Front scalloped valance flap hanging at z_awn_front
    valance_h = 0.17
    valance_t = 0.028

    for i in range(n_stripes):
        x0 = -stand_w * 0.5 + i * stripe_w
        x1 = x0 + stripe_w
        is_orange = (i % 2 == 0)
        col_top = SHOP_PALETTE["orange_main"] if is_orange else SHOP_PALETTE["yellow_main"]
        col_side = SHOP_PALETTE["orange_dark"] if is_orange else SHOP_PALETTE["yellow_dark"]
        col_val = SHOP_PALETTE["orange_light"] if is_orange else SHOP_PALETTE["yellow_light"]

        # Main sloped awning stripe (slight micro-gap or exact flush; flush with distinct stripe color!)
        add_extruded_yz(
            m,
            slope_poly_yz,
            x0 + 0.002,
            x1 - 0.002,
            side_color=col_top,
            neg_x_color=col_side,
            pos_x_color=col_side,
        )

        # Rounded-bottom scalloped valance tab on the front edge (+Z)
        xm = 0.5 * (x0 + x1)
        hw = stripe_w * 0.47
        y_vt = y_awn_front - 0.01
        y_vb = y_vt - valance_h
        scallop_xy = [
            (xm - hw, y_vt),
            (xm - hw, y_vb + 0.055),
            (xm - hw * 0.55, y_vb + 0.012),
            (xm + hw * 0.55, y_vb + 0.012),
            (xm + hw, y_vb + 0.055),
            (xm + hw, y_vt),
        ]
        add_extruded_xy(
            m,
            scallop_xy,
            z_awn_front - valance_t,
            z_awn_front + 0.006,
            side_color=col_side,
            front_color=col_val,
            back_color=col_side,
        )

    # Small side awning end-caps (triangular wooden gable trims under awning sides)
    for sx in (-1.0, 1.0):
        gx0 = sx * (post_x - 0.02)
        gx1 = sx * (post_x + 0.04)
        gable_yz = [
            (h_post_front - 0.02, z_post_front),
            (h_post_back - 0.02, z_post_back),
            (h_post_front - 0.02, z_post_back),
        ]
        add_extruded_yz(m, gable_yz, min(gx0, gx1), max(gx0, gx1), SHOP_PALETTE["wood_warm"])

    # --- D) Display Shelf on Counter (left-center) with TWO Distinct Shop Goods ---
    shelf_cx = -0.40
    shelf_z = -0.08
    shelf_y_top = counter_h + 0.145
    # Raised timber display stand/shelf with two support feet and lipped back rail
    m.add_box((shelf_cx, shelf_y_top - 0.02, shelf_z), (1.06, 0.04, 0.44), SHOP_PALETTE["wood_light"])
    m.add_box((shelf_cx, shelf_y_top + 0.018, shelf_z - 0.20), (1.06, 0.045, 0.036), SHOP_PALETTE["wood_dark"])
    for fx in (shelf_cx - 0.44, shelf_cx + 0.44):
        m.add_box((fx, counter_h + 0.068, shelf_z), (0.075, 0.125, 0.38), SHOP_PALETTE["wood_dark"])
    # Front orange trim strip on the display shelf
    m.add_box((shelf_cx, shelf_y_top - 0.02, shelf_z + 0.224), (1.02, 0.028, 0.014), SHOP_PALETTE["orange_main"])

    # GOOD 1 (Left on shelf): Bright Turquoise Sap Elixir / Upgrade Potion Bottle
    bx, bz = shelf_cx - 0.28, shelf_z + 0.02
    by0 = shelf_y_top
    bottle_profile = [
        (0.085, by0),
        (0.115, by0 + 0.045),
        (0.120, by0 + 0.125),
        (0.092, by0 + 0.195),
        (0.044, by0 + 0.235),
        (0.042, by0 + 0.295),
        (0.056, by0 + 0.308),
        (0.056, by0 + 0.326),
        (0.036, by0 + 0.326),
    ]
    bottle_colors = [
        SHOP_PALETTE["turq_dark"],
        SHOP_PALETTE["turq_main"],
        SHOP_PALETTE["turq_light"],
        SHOP_PALETTE["turq_glow"],
        SHOP_PALETTE["turq_main"],
        SHOP_PALETTE["yellow_main"],
        SHOP_PALETTE["yellow_light"],
        SHOP_PALETTE["yellow_dark"],
    ]
    m.add_lathe_y(
        bottle_profile,
        segments=8,
        band_colors=bottle_colors,
        center_xz=(bx, bz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=SHOP_PALETTE["turq_dark"],
        cap_top_color=SHOP_PALETTE["wood_dark"],
    )
    # Wooden cork stopper protruding from bottle neck
    add_cylinder_y(
        m, (bx, bz), by0 + 0.320, by0 + 0.375, 0.030, 0.036, 8,
        SHOP_PALETTE["wood_light"], top_color=SHOP_PALETTE["wood_warm"],
    )
    # Decorative gold tag band on belly of flask
    m.add_box((bx, by0 + 0.105, bz + 0.118), (0.075, 0.055, 0.016), SHOP_PALETTE["yellow_main"])

    # GOOD 2 (Right on shelf): Ornate Miniature Upgrade Chest / Crate with Metal Bands & Gold Lock
    cx_g, cz_g = shelf_cx + 0.26, shelf_z + 0.02
    cy0 = shelf_y_top
    cw, ch, cd = 0.34, 0.20, 0.24
    # Lower chest box
    m.add_box((cx_g, cy0 + ch * 0.5, cz_g), (cw, ch, cd), SHOP_PALETTE["wood_main"])
    # Curved/beveled treasure lid extruded along X
    lid_h = 0.095
    lid_yz = [
        (cy0 + ch, cz_g - cd * 0.52),
        (cy0 + ch, cz_g + cd * 0.52),
        (cy0 + ch + lid_h * 0.62, cz_g + cd * 0.44),
        (cy0 + ch + lid_h, cz_g + cd * 0.20),
        (cy0 + ch + lid_h, cz_g - cd * 0.20),
        (cy0 + ch + lid_h * 0.62, cz_g - cd * 0.44),
    ]
    add_extruded_yz(
        m, lid_yz, cx_g - cw * 0.51, cx_g + cw * 0.51,
        side_color=SHOP_PALETTE["wood_light"],
        neg_x_color=SHOP_PALETTE["wood_dark"],
        pos_x_color=SHOP_PALETTE["wood_dark"],
    )
    # Two iron strapping bands wrapping around chest & lid
    for sx_b in (-0.11, 0.11):
        m.add_box((cx_g + sx_b, cy0 + ch * 0.5, cz_g), (0.032, ch + 0.01, cd + 0.018), SHOP_PALETTE["metal_dark"])
        add_extruded_yz(
            m,
            [(y + 0.004, z * 1.0) for y, z in lid_yz],
            cx_g + sx_b - 0.018,
            cx_g + sx_b + 0.018,
            side_color=SHOP_PALETTE["metal_main"],
        )
    # Warm yellow brass clasp & lock on the front (+Z) of the chest
    m.add_box((cx_g, cy0 + ch - 0.01, cz_g + cd * 0.5 + 0.012), (0.068, 0.088, 0.024), SHOP_PALETTE["yellow_main"])
    m.add_box((cx_g, cy0 + ch - 0.02, cz_g + cd * 0.5 + 0.026), (0.026, 0.034, 0.012), SHOP_PALETTE["orange_main"])

    # --- E) Mechanical Cash Register (касса) on Right Side of Counter ---
    rx, rz = 0.66, 0.04
    ry0 = counter_h + 0.012
    reg_w, reg_d = 0.44, 0.38

    # Lower cash drawer box (iron dark + front wooden/brass drawer face + pull knob)
    m.add_box((rx, ry0 + 0.055, rz), (reg_w, 0.11, reg_d), SHOP_PALETTE["metal_dark"])
    m.add_box((rx, ry0 + 0.055, rz + reg_d * 0.5 + 0.008), (reg_w - 0.04, 0.085, 0.022), SHOP_PALETTE["yellow_dark"])
    m.add_box((rx, ry0 + 0.055, rz + reg_d * 0.5 + 0.026), (0.09, 0.024, 0.024), SHOP_PALETTE["yellow_light"])

    # Stepped register body (tall rear housing + sloped front keyboard deck)
    reg_body_yz = [
        (ry0 + 0.11, rz - reg_d * 0.48),
        (ry0 + 0.11, rz + reg_d * 0.46),
        (ry0 + 0.18, rz + reg_d * 0.46),
        (ry0 + 0.28, rz + 0.02),
        (ry0 + 0.34, rz - 0.02),
        (ry0 + 0.34, rz - reg_d * 0.48),
    ]
    add_extruded_yz(
        m,
        reg_body_yz,
        rx - reg_w * 0.46,
        rx + reg_w * 0.46,
        side_color=SHOP_PALETTE["metal_main"],
        neg_x_color=SHOP_PALETTE["metal_dark"],
        pos_x_color=SHOP_PALETTE["metal_dark"],
    )
    # Brass side trim plates on register
    for sx_r in (-1.0, 1.0):
        m.add_box(
            (rx + sx_r * (reg_w * 0.465), ry0 + 0.22, rz - 0.04),
            (0.016, 0.16, 0.24),
            SHOP_PALETTE["yellow_main"],
        )

    # 2x3 tactile button keys along the sloped front keyboard deck (oriented facing customer/merchant)
    for row in range(2):
        t_row = row
        ky = _lerp(ry0 + 0.205, ry0 + 0.262, t_row)
        kz = _lerp(rz + 0.130, rz + 0.045, t_row)
        for col_idx in range(3):
            kx = rx - 0.115 + col_idx * 0.115
            kcol = SHOP_PALETTE["cream_main"] if (row + col_idx) % 2 == 0 else SHOP_PALETTE["yellow_light"]
            if row == 0 and col_idx == 2:
                kcol = SHOP_PALETTE["orange_main"]
            m.add_box(
                (kx, ky, kz),
                (0.072, 0.036, 0.040),
                kcol,
                transform=lambda p, pivot=(kx, ky, kz): rot_x(p, 0.55, pivot),
            )

    # Top price display window / pop-up register marquee
    m.add_box((rx, ry0 + 0.395, rz - 0.08), (0.30, 0.115, 0.095), SHOP_PALETTE["yellow_main"])
    m.add_box((rx, ry0 + 0.395, rz - 0.08), (0.25, 0.072, 0.104), SHOP_PALETTE["turq_glow"])
    # Tiny price bar inside display
    m.add_box((rx, ry0 + 0.395, rz - 0.08), (0.16, 0.022, 0.110), SHOP_PALETTE["metal_deep"])

    # Side mechanical crank handle on +X side of register
    crank_x = rx + reg_w * 0.48
    m.add_cylinder_between(
        (crank_x - 0.01, ry0 + 0.21, rz - 0.04),
        (crank_x + 0.045, ry0 + 0.21, rz - 0.04),
        0.020, 0.018, 6, SHOP_PALETTE["metal_dark"],
    )
    m.add_cylinder_between(
        (crank_x + 0.038, ry0 + 0.21, rz - 0.04),
        (crank_x + 0.045, ry0 + 0.30, rz + 0.02),
        0.014, 0.014, 6, SHOP_PALETTE["metal_light"],
    )
    m.add_cylinder_between(
        (crank_x + 0.042, ry0 + 0.30, rz + 0.02),
        (crank_x + 0.105, ry0 + 0.30, rz + 0.02),
        0.017, 0.017, 6, SHOP_PALETTE["orange_main"],
    )

    # --- F) Hanging Accent Lantern on Front-Left Post for Silhouette & Warmth ---
    lx, lz = -post_x + 0.16, z_post_front + 0.04
    ly_hook = h_post_front - 0.18
    m.add_box((-post_x + 0.11, ly_hook, lz), (0.18, 0.028, 0.028), SHOP_PALETTE["metal_dark"])
    m.add_box((lx, ly_hook - 0.045, lz), (0.022, 0.08, 0.022), SHOP_PALETTE["metal_dark"])
    # Lantern cap, glowing warm yellow body, base
    m.add_lathe_y(
        [
            (0.052, ly_hook - 0.24),
            (0.068, ly_hook - 0.22),
            (0.062, ly_hook - 0.12),
            (0.082, ly_hook - 0.11),
            (0.024, ly_hook - 0.075),
        ],
        segments=6,
        band_colors=[
            SHOP_PALETTE["metal_dark"],
            SHOP_PALETTE["yellow_light"],
            SHOP_PALETTE["metal_dark"],
            SHOP_PALETTE["metal_main"],
        ],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=SHOP_PALETTE["metal_deep"],
        cap_top_color=SHOP_PALETTE["metal_dark"],
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 2) tool_stand — Стенд инструментов (base 3.00 x 0.90 m, 5 hooks, ~1400 tris)
# ---------------------------------------------------------------------------

def make_tool_stand() -> MeshBuilder:
    """2) Tool display stand: 3.00 x 0.90 m base, framed back wall with 5 display
    hooks/cradles, and sloped top canopy visor."""
    m = MeshBuilder("ToolStand")

    base_w = 3.00      # Exact X dimension
    base_d = 0.90      # Exact Z dimension
    base_h = 0.22      # Raised timber base platform height
    wall_h = 2.08      # Back wall top height
    visor_top_y = 2.32 # Top canopy peak

    # --- A) Exact 3.00 x 0.90 m Grounded Base Platform ---
    # Dark outer perimeter frame resting cleanly on y = 0
    m.add_box((0.0, 0.08, 0.0), (base_w, 0.16, base_d), SHOP_PALETTE["wood_dark"])
    # Upper stepped platform deck (planks running along X)
    for k in range(3):
        pz = -0.27 + k * 0.27
        col = SHOP_PALETTE["wood_main"] if k != 1 else SHOP_PALETTE["wood_light"]
        m.add_box((0.0, 0.19, pz), (base_w - 0.08, 0.06, 0.25), col)
    # Front decorative metal kickstrip + 4 heavy iron corner brackets
    m.add_box((0.0, 0.07, base_d * 0.5 - 0.006), (base_w - 0.20, 0.07, 0.012), SHOP_PALETTE["metal_dark"])
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.add_box(
                (sx * (base_w * 0.5 - 0.045), 0.095, sz * (base_d * 0.5 - 0.045)),
                (0.09, 0.19, 0.09),
                SHOP_PALETTE["metal_main"],
            )

    # --- B) Structural Uprights, Side A-Frame Braces & Back Display Wall ---
    z_wall = -0.24   # Rear wall centerline (leaves ~0.62 m front deck space)
    post_xs = (-1.38, 0.0, 1.38)
    for px in post_xs:
        m.add_chamfered_beam(
            (px, wall_h * 0.5 + 0.08, z_wall),
            (0.12, wall_h - 0.16, 0.12),
            SHOP_PALETTE["wood_dark"],
            chamfer=0.015,
            axis="y",
        )
        # Metal base bracket where post meets deck
        m.add_box((px, base_h + 0.05, z_wall), (0.145, 0.10, 0.145), SHOP_PALETTE["metal_main"])

    # Side A-frame triangular stability buttresses connecting wall to front of base
    for sx in (-1.0, 1.0):
        bx = sx * 1.38
        # Front-to-back diagonal timber brace
        m.add_cylinder_between(
            (bx, base_h, 0.34),
            (bx, 1.36, z_wall + 0.04),
            0.044, 0.040, 6, SHOP_PALETTE["wood_main"],
        )
        # Side wooden wing panel (low-profile gusset)
        wing_yz = [
            (base_h, 0.36),
            (base_h, z_wall),
            (0.82, z_wall),
            (0.50, 0.24),
        ]
        add_extruded_yz(
            m, wing_yz, bx - 0.025, bx + 0.025,
            side_color=SHOP_PALETTE["wood_dark"],
        )
        # Metal tie-down shoe at front of brace
        m.add_box((bx, base_h + 0.03, 0.34), (0.10, 0.06, 0.10), SHOP_PALETTE["metal_dark"])

    # Back wall solid backing + 6 horizontal display planks
    wall_w = 2.74
    m.add_box((0.0, 1.15, z_wall - 0.025), (wall_w, 1.72, 0.04), SHOP_PALETTE["wood_deep"])
    n_wall_planks = 6
    w_ph = 1.66 / n_wall_planks
    for k in range(n_wall_planks):
        py = 0.35 + (k + 0.5) * w_ph
        col = SHOP_PALETTE["wood_main"] if k % 2 == 0 else SHOP_PALETTE["wood_light"]
        m.add_box((0.0, py, z_wall + 0.015), (wall_w - 0.04, w_ph * 0.88, 0.034), col)

    # Top & bottom horizontal wall trim beams + metal tool-hanging rail bar
    m.add_box((0.0, 0.30, z_wall + 0.02), (wall_w + 0.12, 0.08, 0.09), SHOP_PALETTE["wood_dark"])
    m.add_box((0.0, 2.00, z_wall + 0.02), (wall_w + 0.12, 0.09, 0.10), SHOP_PALETTE["wood_dark"])
    # Heavy horizontal iron rack bar across the wall (for the 5 hook stations)
    m.add_box((0.0, 1.54, z_wall + 0.048), (wall_w - 0.08, 0.075, 0.032), SHOP_PALETTE["metal_dark"])
    m.add_box((0.0, 0.82, z_wall + 0.045), (wall_w - 0.08, 0.055, 0.028), SHOP_PALETTE["metal_dark"])

    # Bright header strip above hooks
    m.add_box((0.0, 1.88, z_wall + 0.044), (wall_w - 0.16, 0.12, 0.028), SHOP_PALETTE["turq_main"])
    m.add_box((0.0, 1.88, z_wall + 0.058), (wall_w - 0.30, 0.055, 0.014), SHOP_PALETTE["yellow_main"])

    # --- C) Five Tool Display Hooks & Rest Cradles (пять крючков-подставок) ---
    # Tier accent progression across the 5 slots: wood -> iron -> turquoise -> orange -> yellow
    tier_colors = [
        SHOP_PALETTE["wood_light"],
        SHOP_PALETTE["metal_light"],
        SHOP_PALETTE["turq_main"],
        SHOP_PALETTE["orange_main"],
        SHOP_PALETTE["yellow_main"],
    ]
    hook_xs = [-1.04, -0.52, 0.00, 0.52, 1.04]
    z_mount = z_wall + 0.064

    for idx, hx in enumerate(hook_xs):
        accent = tier_colors[idx]

        # 1) Upper bolted wall backplate for the forked tool hook
        m.add_box((hx, 1.54, z_mount), (0.19, 0.16, 0.026), SHOP_PALETTE["metal_main"])
        # Two twin forged curved metal J-hooks per slot (cradling an axe head or chainsaw bar)
        for dx_arm in (-0.055, 0.055):
            arm_pts = [
                (hx + dx_arm, 1.53, z_mount),
                (hx + dx_arm, 1.53, z_mount + 0.17),
                (hx + dx_arm, 1.63, z_mount + 0.23),
            ]
            add_curved_hook(
                m, arm_pts, [0.017, 0.015, 0.013],
                segments=4,
                color=SHOP_PALETTE["metal_light"],
                tip_color=accent,
            )

        # 2) Lower handle-guide U-cradle mounted on the lower iron rail
        m.add_box((hx, 0.82, z_mount), (0.14, 0.10, 0.024), SHOP_PALETTE["metal_main"])
        for dx_low in (-0.045, 0.045):
            low_pts = [
                (hx + dx_low, 0.82, z_mount),
                (hx + dx_low, 0.82, z_mount + 0.12),
                (hx + dx_low, 0.87, z_mount + 0.15),
            ]
            add_curved_hook(
                m, low_pts, [0.013, 0.012, 0.011],
                segments=4,
                color=SHOP_PALETTE["metal_dark"],
                tip_color=SHOP_PALETTE["metal_light"],
            )

        # 3) Bottom slotted base rest pad & angled tier plaque on the 3.00 x 0.90 deck
        m.add_box((hx, base_h + 0.025, 0.10), (0.24, 0.05, 0.20), SHOP_PALETTE["wood_dark"])
        # Angled front tier label badge on base edge
        plaque_yz = [
            (base_h + 0.005, 0.26),
            (base_h + 0.005, 0.38),
            (base_h + 0.055, 0.36),
            (base_h + 0.085, 0.26),
        ]
        add_extruded_yz(
            m, plaque_yz, hx - 0.13, hx + 0.13,
            side_color=SHOP_PALETTE["wood_dark"],
        )
        # Bright colored tier face plate sitting on the angled plaque
        m.add_box(
            (hx, base_h + 0.055, 0.325),
            (0.21, 0.020, 0.095),
            accent,
            transform=lambda p, piv=(hx, base_h + 0.055, 0.325): rot_x(p, 0.42, piv),
        )

    # --- D) Top Canopy Visor (козырёк сверху), strictly within X=3.00 m, Z=0.90 m ---
    z_vis_back = -base_d * 0.5      # -0.45 m
    z_vis_front = base_d * 0.5      # +0.45 m
    y_vis_back = visor_top_y        # 2.32 m
    y_vis_front = 2.02              # Sloped forward
    vis_thick = 0.055

    # 4 sloped wooden corbel brackets supporting the visor from the wall uprights
    for bx in (-1.34, -0.46, 0.46, 1.34):
        corbel_yz = [
            (1.78, z_wall + 0.03),
            (2.00, z_vis_front - 0.08),
            (2.06, z_vis_front - 0.08),
            (2.22, z_wall + 0.03),
        ]
        add_extruded_yz(m, corbel_yz, bx - 0.032, bx + 0.032, SHOP_PALETTE["wood_dark"])

    # Ribbed visor roof panels (5 alternating timber/accent roof planks spanning exact 3.00 m)
    n_vis_panels = 5
    vp_w = base_w / n_vis_panels
    visor_yz = [
        (y_vis_back - vis_thick, z_vis_back),
        (y_vis_front - vis_thick, z_vis_front),
        (y_vis_front, z_vis_front),
        (y_vis_back, z_vis_back),
    ]
    for i in range(n_vis_panels):
        x0 = -base_w * 0.5 + i * vp_w
        x1 = x0 + vp_w
        col = SHOP_PALETTE["orange_main"] if i % 2 == 0 else SHOP_PALETTE["wood_main"]
        side_c = SHOP_PALETTE["orange_dark"] if i % 2 == 0 else SHOP_PALETTE["wood_dark"]
        add_extruded_yz(
            m, visor_yz, x0 + 0.003, x1 - 0.003,
            side_color=col, neg_x_color=side_c, pos_x_color=side_c,
        )

    # Front visor trim fascia bar (dark metal flashing + warm yellow edge trim)
    m.add_box((0.0, y_vis_front - 0.05, z_vis_front - 0.025), (base_w, 0.095, 0.05), SHOP_PALETTE["metal_dark"])
    m.add_box((0.0, y_vis_front - 0.05, z_vis_front - 0.008), (base_w - 0.08, 0.036, 0.016), SHOP_PALETTE["yellow_main"])
    # Rear ridge cap beam
    m.add_box((0.0, y_vis_back - 0.025, z_vis_back + 0.04), (base_w, 0.05, 0.08), SHOP_PALETTE["metal_main"])

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 3) upgrade_pedestal — Пьедестал улучшения (Ø1.00 x 0.80 m, ~900 tris)
# ---------------------------------------------------------------------------

def make_upgrade_pedestal() -> MeshBuilder:
    """3) Upgrade pedestal: Ø1.00 m, height 0.80 m, stepped octagonal/16-sided base,
    vivid glowing vertex-colored ring, and concave item holder bowl on top."""
    m = MeshBuilder("UpgradePedestal")

    segs = 16
    r_base = 0.50   # Exact Ø1.00 m (since segs=16 is divisible by 4, vertices hit exact ±0.50 in X and Z!)
    h_total = 0.80  # Exact height 0.80 m

    # Stepped base -> tapered column -> recessed glowing ring -> flared chalice -> CONCAVE inner bowl
    profile = [
        # Tier 1: Heavy metal outer plinth (exact r = 0.50 at y = 0)
        (r_base, 0.000),
        (r_base, 0.085),
        # Tier 2: Stepped timber platform
        (0.415, 0.100),
        (0.415, 0.195),
        # Tier 3: Metal collar transition
        (0.320, 0.215),
        (0.265, 0.265),
        # Main column shaft
        (0.245, 0.485),
        # Lower metal bezel framing the glowing accent ring
        (0.305, 0.525),
        # Glowing ring channel (bright turquoise vertex color!)
        (0.340, 0.545),
        (0.340, 0.605),
        # Upper metal bezel + flared holder bowl exterior
        (0.305, 0.625),
        (0.382, 0.745),
        (0.372, 0.775),
        # Top rim lip -> dips DOWN into concave item holder bowl!
        (0.315, 0.775),
        (0.220, 0.695),
        (0.140, 0.675),
    ]

    band_colors = [
        SHOP_PALETTE["metal_dark"],     # 0: plinth vertical wall
        SHOP_PALETTE["metal_main"],     # 1: step 1-2 tread
        SHOP_PALETTE["wood_dark"],      # 2: tier 2 wood wall
        SHOP_PALETTE["wood_light"],     # 3: tier 2 tread
        SHOP_PALETTE["metal_main"],     # 4: collar bevel
        SHOP_PALETTE["wood_main"],      # 5: main timber column
        SHOP_PALETTE["yellow_main"],    # 6: lower gold trim bezel
        SHOP_PALETTE["turq_glow"],      # 7: glow ring lower bevel
        SHOP_PALETTE["turq_glow_hi"],   # 8: BRIGHT GLOWING ACCENT RING FACE
        SHOP_PALETTE["turq_glow"],      # 9: glow ring upper bevel
        SHOP_PALETTE["metal_main"],     # 10: bowl outer flare
        SHOP_PALETTE["metal_light"],    # 11: bowl outer rim
        SHOP_PALETTE["yellow_main"],    # 12: bowl top rim lip
        SHOP_PALETTE["turq_main"],      # 13: concave bowl inner slope
        SHOP_PALETTE["turq_glow"],      # 14: concave bowl inner glow well
    ]

    m.add_lathe_y(
        profile,
        segments=segs,
        band_colors=band_colors,
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=SHOP_PALETTE["metal_deep"],
        cap_top_color=SHOP_PALETTE["turq_glow_hi"],
    )

    # 4 structural vertical metal buttress fins around the stepped base & shaft (at 45°, 135°, 225°, 315°)
    for k in range(4):
        ang = math.pi * 0.25 + k * (math.pi * 0.5)
        # Profile in radial-Y plane, extruded thinly around the tangent
        # Build aligned along +X then rotate by ang around Y
        fin_xy = [
            (0.22, 0.10),
            (0.45, 0.10),
            (0.43, 0.20),
            (0.33, 0.30),
            (0.28, 0.50),
            (0.22, 0.50),
        ]
        add_extruded_xy(
            m,
            fin_xy,
            -0.028,
            0.028,
            side_color=SHOP_PALETTE["metal_dark"],
            front_color=SHOP_PALETTE["metal_main"],
            back_color=SHOP_PALETTE["metal_main"],
            transform=lambda p, a=ang: rot_y(p, a),
        )
        # Small warm yellow rune/bolt accent on each buttress foot
        add_extruded_xy(
            m,
            [(0.38, 0.115), (0.435, 0.115), (0.425, 0.175), (0.37, 0.175)],
            -0.034,
            0.034,
            side_color=SHOP_PALETTE["yellow_main"],
            front_color=SHOP_PALETTE["orange_main"],
            back_color=SHOP_PALETTE["orange_main"],
            transform=lambda p, a=ang: rot_y(p, a),
        )

    # 4 Sculpted Holder Prongs / Claws rising gracefully from bowl rim to exact y = 0.80 m
    for k in range(4):
        ang = k * (math.pi * 0.5)
        prong_xy = [
            (0.315, 0.720),
            (0.382, 0.720),
            (0.398, 0.775),
            (0.365, h_total),
            (0.322, h_total),
            (0.312, 0.768),
        ]
        add_extruded_xy(
            m,
            prong_xy,
            -0.032,
            0.032,
            side_color=SHOP_PALETTE["yellow_main"],
            front_color=SHOP_PALETTE["yellow_light"],
            back_color=SHOP_PALETTE["yellow_light"],
            transform=lambda p, a=ang: rot_y(p, a),
        )

    # 8 Bright Energy Nodes studding the glowing accent ring (vivid turquoise/orange contrast)
    for k in range(8):
        ang = k * (math.pi * 0.25)
        nx = 0.342 * math.cos(ang)
        nz = 0.342 * math.sin(ang)
        col_node = SHOP_PALETTE["turq_glow_hi"] if k % 2 == 0 else SHOP_PALETTE["orange_main"]
        m.add_box(
            (nx, 0.575, nz),
            (0.036, 0.042, 0.036),
            col_node,
            transform=lambda p, piv=(nx, 0.575, nz), a=ang: rot_y(p, -a, piv),
        )

    # Subtle glowing center crystal medallion resting in the bottom of the concave bowl
    add_cylinder_y(
        m, (0.0, 0.0), 0.672, 0.694, 0.115, 0.088, 8,
        SHOP_PALETTE["yellow_main"], top_color=SHOP_PALETTE["turq_glow_hi"],
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 4) sign_board — Вывеска (board 2.20 x 1.20 m on 2.40 m posts, ~800 tris)
# ---------------------------------------------------------------------------

def make_sign_board() -> MeshBuilder:
    """4) Wooden sign board: 2.20 x 1.20 m chamfered-corner shield on two 2.40 m
    posts, metal corner brackets, and decorative faceted nails."""
    m = MeshBuilder("SignBoard")

    board_w = 2.20   # Exact board width
    board_h = 1.20   # Exact board height
    post_h = 2.40    # Exact post height
    chamfer = 0.17   # Pronounced 45-degree chamfered board corners

    board_yc = 1.62  # Board spans y = [1.02, 2.22] (exact 1.20 m tall)
    post_x = 0.78    # Two sturdy posts spaced comfortably inside the 2.20 m board
    post_size = 0.15

    # --- A) Two Sturdy 2.40 m Vertical Timber Posts ---
    for sx in (-1.0, 1.0):
        px = sx * post_x
        # Main chamfered post shaft (from y = 0 to y = 2.30, topped by 0.10 m cap -> exact 2.40 m)
        m.add_chamfered_beam(
            (px, 1.15, 0.0),
            (post_size, 2.30, post_size),
            SHOP_PALETTE["wood_dark"],
            chamfer=0.022,
            axis="y",
        )
        # Beveled pyramid post cap reaching exact y = 2.40 m
        cap_profile = [
            (0.095, 2.29),
            (0.105, 2.31),
            (0.105, 2.345),
            (0.022, post_h),
        ]
        m.add_lathe_y(
            cap_profile,
            segments=4,
            band_colors=[
                SHOP_PALETTE["metal_dark"],
                SHOP_PALETTE["metal_main"],
                SHOP_PALETTE["yellow_main"],
            ],
            center_xz=(px, 0.0),
            angle_offset=math.pi * 0.25,
            cap_bottom=True,
            cap_top=True,
            cap_bottom_color=SHOP_PALETTE["metal_deep"],
            cap_top_color=SHOP_PALETTE["yellow_light"],
        )

        # Grounded timber-and-iron base foot shoe (y = 0 to 0.24)
        m.add_box((px, 0.055, 0.0), (0.28, 0.11, 0.36), SHOP_PALETTE["wood_deep"])
        m.add_box((px, 0.15, 0.0), (0.20, 0.12, 0.22), SHOP_PALETTE["metal_dark"])
        # Side wooden foot wedges stabilizing front & back (+Z / -Z)
        for sz in (-1.0, 1.0):
            wedge_yz = [
                (0.11, sz * 0.08),
                (0.11, sz * 0.175),
                (0.32, sz * 0.08),
            ]
            add_extruded_yz(m, wedge_yz, px - 0.045, px + 0.045, SHOP_PALETTE["wood_main"])

    # Lower horizontal tie rail between the two posts + 2 diagonal knee braces under board
    m.add_box((0.0, 0.56, 0.0), (post_x * 2.0 - 0.08, 0.10, 0.085), SHOP_PALETTE["wood_dark"])
    for sx in (-1.0, 1.0):
        m.add_cylinder_between(
            (sx * (post_x - 0.04), 0.72, 0.0),
            (sx * (post_x - 0.28), 1.04, 0.0),
            0.036, 0.036, 6, SHOP_PALETTE["wood_main"],
        )

    # --- B) 2.20 x 1.20 m Sign Shield with Chamfered Corners (скошенные углы) ---
    hw = board_w * 0.5   # 1.10 m
    hh = board_h * 0.5   # 0.60 m
    board_z0 = -0.055
    board_z1 = 0.055

    def chamfer_rect(w_half: float, h_half: float, ch: float) -> List[Tuple[float, float]]:
        return [
            (-w_half + ch, board_yc - h_half),
            (w_half - ch, board_yc - h_half),
            (w_half, board_yc - h_half + ch),
            (w_half, board_yc + h_half - ch),
            (w_half - ch, board_yc + h_half),
            (-w_half + ch, board_yc + h_half),
            (-w_half, board_yc + h_half - ch),
            (-w_half, board_yc - h_half + ch),
        ]

    # Outer beveled shield slab (exact 2.20 x 1.20 m)
    outer_poly = chamfer_rect(hw, hh, chamfer)
    add_extruded_xy(
        m,
        outer_poly,
        board_z0,
        board_z1,
        side_color=SHOP_PALETTE["wood_dark"],
        front_color=SHOP_PALETTE["wood_dark"],
        back_color=SHOP_PALETTE["wood_dark"],
    )

    # Inner recessed lighter wood plank field on BOTH front (+Z) and back (-Z) faces
    inner_poly = chamfer_rect(hw - 0.10, hh - 0.10, chamfer * 0.72)
    add_extruded_xy(
        m,
        inner_poly,
        board_z1 - 0.004,
        board_z1 + 0.018,
        side_color=SHOP_PALETTE["wood_dark"],
        front_color=SHOP_PALETTE["wood_main"],
        back_color=SHOP_PALETTE["wood_dark"],
    )
    add_extruded_xy(
        m,
        inner_poly,
        board_z0 - 0.018,
        board_z0 + 0.004,
        side_color=SHOP_PALETTE["wood_dark"],
        front_color=SHOP_PALETTE["wood_dark"],
        back_color=SHOP_PALETTE["wood_main"],
    )

    # 4 horizontal plank slats across the sign face (front + back) for rich plank grain
    for k in range(4):
        py = board_yc - 0.36 + k * 0.24
        pw_k = 1.92 if k in (1, 2) else 1.72
        col = SHOP_PALETTE["wood_light"] if k % 2 == 0 else SHOP_PALETTE["wood_warm"]
        m.add_box((0.0, py, board_z1 + 0.022), (pw_k, 0.205, 0.014), col)
        m.add_box((0.0, py, board_z0 - 0.022), (pw_k, 0.205, 0.014), col)

    # Bright header & accent trim banners across the sign face (orange + warm yellow + turquoise diamond)
    for sz in (-1.0, 1.0):
        zf = sz * (board_z1 + 0.032)
        m.add_box((0.0, board_yc + 0.30, zf), (1.42, 0.11, 0.014), SHOP_PALETTE["orange_main"])
        m.add_box((0.0, board_yc - 0.30, zf), (1.20, 0.075, 0.012), SHOP_PALETTE["turq_main"])
        # Stylized centered diamond/coin badge on the sign
        badge_xy = [
            (0.0, board_yc - 0.14),
            (0.16, board_yc),
            (0.0, board_yc + 0.14),
            (-0.16, board_yc),
        ]
        z_lo = zf - 0.008 if sz < 0 else zf
        z_hi = zf if sz < 0 else zf + 0.014
        add_extruded_xy(m, badge_xy, z_lo, z_hi, SHOP_PALETTE["yellow_main"], front_color=SHOP_PALETTE["yellow_light"], back_color=SHOP_PALETTE["yellow_light"])

    # 4 Metal corner reinforcement straps hugging the 4 chamfered corners (staying inside 2.20 x 1.20)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            cx_c = sx * (hw - chamfer * 0.68)
            cy_c = board_yc + sy * (hh - chamfer * 0.68)
            ang_c = math.atan2(-sy, sx)  # Align along the 45° chamfer edge
            m.add_box(
                (cx_c, cy_c, 0.0),
                (0.20, 0.068, 0.138),
                SHOP_PALETTE["metal_main"],
                transform=lambda p, piv=(cx_c, cy_c, 0.0), a=ang_c: rot_z(p, a, piv),
            )

    # --- C) Decorative Faceted Nails / Rivets (декоративные гвозди) ---
    # Placed on the 4 corner straps + 4 post-mount bolt positions (front & back faces = 16 nails)
    nail_positions_xy = [
        # 4 chamfered corners (brass accent studs)
        (-hw + 0.13, board_yc + hh - 0.13),
        (hw - 0.13, board_yc + hh - 0.13),
        (-hw + 0.13, board_yc - hh + 0.13),
        (hw - 0.13, board_yc - hh + 0.13),
        # Post-to-board heavy iron lag bolts (4 per face)
        (-post_x, board_yc + 0.44),
        (post_x, board_yc + 0.44),
        (-post_x, board_yc - 0.44),
        (post_x, board_yc - 0.44),
    ]

    for idx, (nx, ny) in enumerate(nail_positions_xy):
        is_brass = idx < 4
        c_base = SHOP_PALETTE["yellow_dark"] if is_brass else SHOP_PALETTE["metal_dark"]
        c_tip = SHOP_PALETTE["yellow_light"] if is_brass else SHOP_PALETTE["metal_light"]
        rad = 0.032
        nh = 0.032
        # Front face (+Z)
        add_pyramid_stud(
            m, (nx, ny, board_z1 + 0.012), (0.0, 0.0, 1.0),
            radius=rad, height=nh, base_color=c_base, tip_color=c_tip, sides=4,
        )
        # Back face (-Z)
        add_pyramid_stud(
            m, (nx, ny, board_z0 - 0.012), (0.0, 0.0, -1.0),
            radius=rad, height=nh, base_color=c_base, tip_color=c_tip, sides=4,
        )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) log_pile_sale — Штабель на продажу (3.00 x 1.20 x 1.50 m, Ø0.35 m logs, ~1200 tris)
# ---------------------------------------------------------------------------

def _add_sale_log(
    m: MeshBuilder,
    x0: float,
    x1: float,
    yc: float,
    zc: float,
    radius: float,
    segments: int,
    seed: float,
    max_y: float = 1.20,
) -> None:
    """Add a single horizontal Ø0.35 m sale log along X with bark facets & ringed light-wood ends."""
    n_bands = 1
    rings: List[List[Vec3]] = []
    for i in range(n_bands + 1):
        t = i / n_bands
        px = _lerp(x0, x1, t)
        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            # Subtle organic bark ridge variation while keeping nominal Ø0.35 m and <= max_y
            r = radius * (1.0 + 0.022 * _hash(j * 2.1 + i * 3.7, seed))
            # CCW looking from +X: (y, z) = (cos, sin) -> e1 x e2 = (+X)
            py = min(max_y, yc + r * math.cos(theta))
            pz = zc + r * math.sin(theta)
            ring.append((px, py, pz))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(n_bands):
        row: List[ColorRGB] = []
        for j in range(segments):
            if (j + b) % 3 == 0:
                row.append(SHOP_PALETTE["bark_light"])
            elif j % 2 == 0:
                row.append(SHOP_PALETTE["bark_mid"])
            else:
                row.append(SHOP_PALETTE["bark_dark"])
        per_seg.append(row)

    # Outer bark cylinder
    m.add_loft_rings(
        rings,
        [SHOP_PALETTE["bark_mid"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # Light-wood cut ends with concentric light wood + growth ring + pith center
    def add_log_end_cap(outer_ring: Sequence[Vec3], center: Vec3, is_end: bool) -> None:
        r_ccw = list(outer_ring) if is_end else list(reversed(outer_ring))
        seg = len(r_ccw)
        ring_specs = [
            (0.84, SHOP_PALETTE["wood_cut"]),
            (0.48, SHOP_PALETTE["wood_ring"]),
        ]
        prev = r_ccw
        for frac, col in ring_specs:
            curr = [
                (
                    _lerp(center[0], v[0], frac),
                    _lerp(center[1], v[1], frac),
                    _lerp(center[2], v[2], frac),
                )
                for v in r_ccw
            ]
            for j in range(seg):
                jn = (j + 1) % seg
                m.add_quad(curr[j], prev[j], prev[jn], curr[jn], col)
            prev = curr
        for j in range(seg):
            jn = (j + 1) % seg
            m.add_tri(center, prev[j], prev[jn], SHOP_PALETTE["wood_cut_alt"])

    add_log_end_cap(rings[0], (x0, yc, zc), is_end=False)
    add_log_end_cap(rings[-1], (x1, yc, zc), is_end=True)


def make_log_pile_sale() -> MeshBuilder:
    """5) Sale log stack: 3.00 x 1.20 x 1.50 m, 10 logs Ø0.35 m in a 4-3-2-1 pyramid
    with light-wood ringed ends, timber cradle skids, and sale bundling straps."""
    m = MeshBuilder("LogPileSale")

    log_d = 0.35
    log_r = log_d * 0.5  # 0.175 m
    pile_len = 3.00      # Exact X dimension
    pile_h = 1.20        # Exact Y dimension
    pile_w = 1.50        # Exact Z dimension

    # 4-3-2-1 pyramid of 10 logs:
    # Base row of 4 logs spans z = [-0.525 - 0.175, +0.525 + 0.175] = [-0.70, +0.70] = 1.40 m
    # Vertical row spacing tuned so top of row 3 sits cleanly at y = 1.20 m
    # Row 0 rests on low ground skids (y_skid_top = 0.050 -> row0 center = 0.215, wait:
    # let's check exact height: if row0 center = 0.195 and step_y = 0.2767:
    # row0=0.195, row1=0.4717, row2=0.7483, row3=1.025 -> top = 1.025 + 0.175 = 1.200 m!)
    # Check inter-log center distance: sqrt((0.175)^2 + (0.2767)^2) = 0.327 m (slight snug nesting of Ø0.35 m logs!)
    row_counts = [4, 3, 2, 1]
    row_ys = [0.195, 0.472, 0.748, 1.025]
    z_step = 0.35

    log_idx = 0
    for r_i, (cnt, yc) in enumerate(zip(row_counts, row_ys)):
        for c_i in range(cnt):
            zc = (c_i - (cnt - 1) * 0.5) * z_step
            # Slight natural length stagger while keeping overall X span exact 3.00 m
            if log_idx == 0:
                x0, x1 = -1.50, 1.48
            elif log_idx == 3:
                x0, x1 = -1.48, 1.50
            else:
                jit0 = 0.045 * _hash(log_idx * 3.1, 1.7)
                jit1 = 0.045 * _hash(log_idx * 5.3, 2.9)
                x0 = max(-1.49, -1.45 + jit0)
                x1 = min(1.49, 1.45 + jit1)

            _add_sale_log(
                m, x0, x1, yc, zc,
                radius=log_r,
                segments=8,
                seed=10.0 + log_idx * 3.7,
                max_y=pile_h,
            )
            log_idx += 1

    # --- Timber Bunk Skids & Side Retaining Chocks (define exact Z = 1.50 m, resting at y = 0) ---
    for sx_skid in (-0.95, 0.95):
        # Transverse ground skid beam under the bottom row (exact Z = 1.50 m)
        m.add_box((sx_skid, 0.032, 0.0), (0.14, 0.064, pile_w), SHOP_PALETTE["wood_dark"])
        # Side wooden wedge chocks gripping outer logs on both -Z and +Z sides
        for sz in (-1.0, 1.0):
            chock_yz = [
                (0.06, sz * 0.58),
                (0.06, sz * (pile_w * 0.5)),
                (0.26, sz * (pile_w * 0.5)),
                (0.24, sz * 0.67),
            ]
            add_extruded_yz(
                m, chock_yz, sx_skid - 0.055, sx_skid + 0.055,
                side_color=SHOP_PALETTE["wood_main"],
                neg_x_color=SHOP_PALETTE["wood_dark"],
                pos_x_color=SHOP_PALETTE["wood_dark"],
            )

    # --- Two Bright Orange & Metal Sale Bundling Straps wrapping the pyramid ---
    # Wrap cleanly around the triangular log stack silhouette at x = ±0.72 m
    strap_outer = [
        (0.065, -0.715),
        (0.065, 0.715),
        (0.240, 0.715),
        (1.095, 0.185),
        (1.198, 0.055),
        (1.198, -0.055),
        (1.095, -0.185),
        (0.240, -0.715),
    ]
    for sx_str in (-0.68, 0.68):
        # Build a slim outer strap band by placing small snug strap segments along the triangle slopes
        strap_segs = [
            ((sx_str, 0.22, 0.695), (sx_str, 1.06, 0.165)),
            ((sx_str, 0.22, -0.695), (sx_str, 1.06, -0.165)),
            ((sx_str, 1.06, 0.165), (sx_str, 1.178, 0.00)),
            ((sx_str, 1.06, -0.165), (sx_str, 1.178, 0.00)),
        ]
        for p0, p1 in strap_segs:
            m.add_cylinder_between(p0, p1, 0.020, 0.020, 4, SHOP_PALETTE["orange_main"])
        # Metal tension buckle on the +Z slope
        m.add_box(
            (sx_str, 0.65, 0.44),
            (0.075, 0.065, 0.045),
            SHOP_PALETTE["metal_main"],
            transform=lambda p, piv=(sx_str, 0.65, 0.44): rot_x(p, -0.56, piv),
        )

    # Small warm-yellow "FOR SALE" tag plaque tucked into the front (+Z) side of the stack
    tag_x, tag_y, tag_z = 0.0, 0.48, 0.565
    m.add_box(
        (tag_x, tag_y, tag_z),
        (0.46, 0.24, 0.032),
        SHOP_PALETTE["yellow_main"],
        transform=lambda p, piv=(tag_x, tag_y, tag_z): rot_x(p, -0.45, piv),
    )
    m.add_box(
        (tag_x, tag_y, tag_z + 0.012),
        (0.36, 0.14, 0.016),
        SHOP_PALETTE["orange_main"],
        transform=lambda p, piv=(tag_x, tag_y, tag_z): rot_x(p, -0.45, piv),
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) coin_pile — Куча монет (16 coins Ø0.12–0.18 x 0.03 m, Ø1.00 m pile, ~600 tris)
# ---------------------------------------------------------------------------

def _add_coin(
    m: MeshBuilder,
    center: Vec3,
    diameter: float,
    height: float,
    segments: int,
    tilt_x: float = 0.0,
    tilt_z: float = 0.0,
    yaw: float = 0.0,
    shade: int = 0,
) -> None:
    """Add a single watertight coin cylinder (Ø0.12–0.18 m, h=0.03 m) with arbitrary tilt."""
    r = diameter * 0.5
    hh = height * 0.5

    if shade == 0:
        c_side = SHOP_PALETTE["yellow_dark"]
        c_top = SHOP_PALETTE["yellow_main"]
        c_bot = SHOP_PALETTE["yellow_deep"]
    elif shade == 1:
        c_side = SHOP_PALETTE["yellow_main"]
        c_top = SHOP_PALETTE["yellow_light"]
        c_bot = SHOP_PALETTE["yellow_dark"]
    else:
        c_side = SHOP_PALETTE["orange_main"]
        c_top = SHOP_PALETTE["yellow_main"]
        c_bot = SHOP_PALETTE["yellow_deep"]

    def xform(p: Vec3) -> Vec3:
        q = rot_x(p, tilt_x)
        q = rot_z(q, tilt_z)
        q = rot_y(q, yaw)
        return v_add(q, center)

    ring0: List[Vec3] = []
    ring1: List[Vec3] = []
    for j in range(segments):
        theta = -(2.0 * math.pi * j) / segments
        cx = r * math.cos(theta)
        cz = r * math.sin(theta)
        ring0.append(xform((cx, -hh, cz)))
        ring1.append(xform((cx, hh, cz)))

    m.add_loft_rings(
        [ring0, ring1],
        [c_side],
        cap_start=True,
        cap_end=True,
        cap_start_color=c_bot,
        cap_end_color=c_top,
    )


def make_coin_pile() -> MeshBuilder:
    """6) Coin pile: 16 gold coins (Ø0.12–0.18 m, height 0.03 m) arranged in a
    grounded Ø1.00 m treasure mound (~600 tris)."""
    m = MeshBuilder("CoinPile")

    coin_h = 0.030

    # 16 coins (strictly within 14–18), each Ø0.12–0.18 m, h = 0.03 m.
    # Outer flat coins reach exact ±0.50 m in X and Z -> pile Ø1.00 m!
    # Format: (x, y_bottom_or_center, z, diam, tilt_x, tilt_z, yaw, shade, segs)
    # Note: for flat coins, center_y = y_base + 0.015. For tilted coins, we compute exact
    # center_y so lowest vertex touches its supporting plane without dipping below y = 0.
    coin_specs: List[Tuple[float, float, float, float, float, float, float, int, int]] = [
        # --- Layer 0: 9 grounded base coins (flat on y = 0.0) ---
        # 4 cardinal outer coins defining exact Ø1.00 m bounds (center + r = 0.50 m)
        (0.410, 0.015, 0.020, 0.18, 0.0, 0.0, 0.1, 0, 10),     # +X edge: 0.41 + 0.09 = 0.50
        (-0.410, 0.015, -0.025, 0.18, 0.0, 0.0, 0.4, 1, 10),   # -X edge: -0.41 - 0.09 = -0.50
        (-0.020, 0.015, 0.420, 0.16, 0.0, 0.0, 0.2, 1, 10),    # +Z edge: 0.42 + 0.08 = 0.50
        (0.030, 0.015, -0.420, 0.16, 0.0, 0.0, 0.5, 2, 10),    # -Z edge: -0.42 - 0.08 = -0.50
        # 4 diagonal perimeter coins filling out the circular Ø1.00 m scatter
        (0.280, 0.015, 0.275, 0.15, 0.0, 0.0, 0.3, 2, 9),
        (-0.295, 0.015, 0.255, 0.14, 0.0, 0.0, 0.8, 0, 9),
        (0.295, 0.015, -0.260, 0.15, 0.0, 0.0, 0.6, 1, 9),
        (-0.270, 0.015, -0.290, 0.13, 0.0, 0.0, 1.1, 2, 8),
        # Central foundation coin
        (0.000, 0.015, 0.000, 0.18, 0.0, 0.0, 0.0, 0, 10),

        # --- Layer 1: 4 stacked & leaning mid-tier coins ---
        # Neat central stack level 2
        (0.015, 0.045, -0.010, 0.17, 0.0, 0.0, 0.35, 1, 10),
        # Secondary mini-stack at (-0.15, +0.08)
        (-0.155, 0.015, 0.095, 0.16, 0.0, 0.0, 0.2, 2, 9),
        (-0.145, 0.045, 0.085, 0.15, 0.0, 0.0, 0.7, 0, 9),
        # Leaning coin resting from ground up onto the central stack (+X/+Z side)
        (0.165, 0.042, 0.075, 0.16, -0.18, 0.28, 0.2, 1, 10),

        # --- Layer 2 & Crown: 4 upper coins forming a taller treasure mound ---
        # Central stack level 3 & 4
        (-0.005, 0.075, 0.005, 0.16, 0.0, 0.0, 0.9, 2, 9),
        (0.010, 0.105, -0.005, 0.15, 0.0, 0.0, 0.2, 0, 9),
        # Leaning coin propped on the -Z/+X side of central stack
        (0.095, 0.056, -0.135, 0.14, 0.34, 0.16, 0.4, 0, 8),
        # Top crown coin tilted dynamically atop the stack peak
        (-0.020, 0.138, 0.018, 0.13, 0.16, -0.20, 0.5, 1, 8),
    ]

    for x, yc, z, diam, tx, tz, yaw, shade, segs in coin_specs:
        # Guarantee no tilted coin dips below y = 0
        r = diam * 0.5
        max_drop = r * math.sin(math.hypot(tx, tz)) + coin_h * 0.5 * math.cos(math.hypot(tx, tz))
        yc_safe = max(yc, max_drop)
        _add_coin(m, (x, yc_safe, z), diam, coin_h, segs, tx, tz, yaw, shade)

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Per-Component Volume, Holes, Normals, y=0)
# ---------------------------------------------------------------------------

def validate_shop_mesh(name: str, m: MeshBuilder, glb_bytes: bytes) -> Dict[str, object]:
    """Check positive volume (total & every connected component), 0 holes,
    0 inverted/bad normals, 0 zero-area tris, exact y=0 grounding, XZ centering,
    300–2000 tri budget, and glTF COLOR_0 without UVs/textures."""
    tris = m.triangle_count
    pos = m.positions
    norms = m.normals
    idx = m.indices

    signed_vol = 0.0
    zero_area_tris = 0
    bad_normal_tris = 0

    def key(v: Vec3) -> Tuple[int, int, int]:
        return (round(v[0] * 100000), round(v[1] * 100000), round(v[2] * 100000))

    directed_edges: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)
    vert_to_tris: Dict[Tuple[int, int, int], List[int]] = defaultdict(list)
    tri_vols: List[float] = []

    for t in range(tris):
        i0, i1, i2 = idx[3 * t], idx[3 * t + 1], idx[3 * t + 2]
        v0, v1, v2 = pos[i0], pos[i1], pos[i2]
        e1 = v_sub(v1, v0)
        e2 = v_sub(v2, v0)
        cr = v_cross(e1, e2)
        area = 0.5 * v_len(cr)
        if area < 1e-9:
            zero_area_tris += 1
        else:
            fn = v_norm(cr)
            if v_dot(fn, norms[i0]) < 0.999 or v_dot(fn, norms[i1]) < 0.999 or v_dot(fn, norms[i2]) < 0.999:
                bad_normal_tris += 1

        tv = v_dot(v0, v_cross(v1, v2)) / 6.0
        tri_vols.append(tv)
        signed_vol += tv

        k0, k1, k2 = key(v0), key(v1), key(v2)
        directed_edges[(k0, k1)] += 1
        directed_edges[(k1, k2)] += 1
        directed_edges[(k2, k0)] += 1
        vert_to_tris[k0].append(t)
        vert_to_tris[k1].append(t)
        vert_to_tris[k2].append(t)

    boundary_edges = 0
    for (a, b), cnt in directed_edges.items():
        opp = directed_edges.get((b, a), 0)
        if cnt != opp:
            boundary_edges += abs(cnt - opp)

    # Check connected components for any inside-out sub-part (negative signed volume)
    visited = [False] * tris
    inverted_parts = 0
    num_parts = 0
    for t in range(tris):
        if visited[t]:
            continue
        num_parts += 1
        comp_vol = 0.0
        q: deque[int] = deque([t])
        visited[t] = True
        while q:
            cur = q.popleft()
            comp_vol += tri_vols[cur]
            for corner in range(3):
                vk = key(pos[idx[3 * cur + corner]])
                for nb in vert_to_tris[vk]:
                    if not visited[nb]:
                        visited[nb] = True
                        q.append(nb)
        if comp_vol <= 0.0:
            inverted_parts += 1

    bmin, bmax = m.bounds()
    dims = m.dimensions()
    grounded = abs(bmin[1]) < 1e-5
    centered_xz = abs(0.5 * (bmin[0] + bmax[0])) < 1e-4 and abs(0.5 * (bmin[2] + bmax[2])) < 1e-4

    # Inspect exported GLB JSON chunk
    json_len, _ = struct.unpack_from("<I4s", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    attrs = gltf["meshes"][0]["primitives"][0]["attributes"]
    has_color0 = "COLOR_0" in attrs
    has_uv = any(k.startswith("TEXCOORD_") for k in attrs)
    has_textures = bool(gltf.get("textures") or gltf.get("images"))

    ok = (
        signed_vol > 0.0
        and inverted_parts == 0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and grounded
        and centered_xz
        and has_color0
        and not has_uv
        and not has_textures
        and 300 <= tris <= 2000
    )

    return {
        "name": name,
        "tris": tris,
        "signed_vol": signed_vol,
        "num_parts": num_parts,
        "inverted_parts": inverted_parts,
        "zero_area_tris": zero_area_tris,
        "bad_normal_tris": bad_normal_tris,
        "boundary_edges": boundary_edges,
        "bmin": bmin,
        "bmax": bmax,
        "dims": dims,
        "grounded": grounded,
        "centered_xz": centered_xz,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "ok": ok,
    }


SHOP_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = {
    "merchant_stand": make_merchant_stand,
    "tool_stand": make_tool_stand,
    "upgrade_pedestal": make_upgrade_pedestal,
    "sign_board": make_sign_board,
    "log_pile_sale": make_log_pile_sale,
    "coin_pile": make_coin_pile,
}


def build_and_save(prop_type: str, out_path: Path) -> Tuple[MeshBuilder, bytes]:
    mesh = SHOP_GENERATORS[prop_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 6 low-poly shop & upgrade .glb models (Batch B2) grounded at y = 0."
    )
    parser.add_argument(
        "--type",
        choices=list(SHOP_GENERATORS.keys()),
        help="Single shop model type to generate.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 6 shop models into props/shop/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/shop/ next to tools/).",
    )
    args = parser.parse_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "shop"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(SHOP_GENERATORS.keys()) if args.all else [args.type]
    all_ok = True

    print(
        f"{'Модель':<18} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'min_y':>7} {'Объём':>8} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Выв.':>4} {'OK':>3}"
    )
    print("-" * 92)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, glb_bytes = build_and_save(name, out_file)
        rep = validate_shop_mesh(name, mesh, glb_bytes)
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<18} {rep['tris']:>6} {dims_s:<22} "
            f"{bmin[1]:>7.4f} {rep['signed_vol']:>8.4f} {rep['num_parts']:>5} "
            f"{rep['inverted_parts']:>4} {rep['boundary_edges']:>4} "
            f"{rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
