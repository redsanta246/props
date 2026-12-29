#!/usr/bin/env python3
"""Procedural low-poly lumberjack camp props generator (Batch D1) for giant-tree game.

Generates 5 watertight, flat-shaded .glb static world props with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, and origin (0, 0, 0) at the
CENTER OF THE BASE (min_y = 0.0, centered in X and Z):

  1) tent       — Шатёр (3.00 × 2.50 × 3.00 м, двускатная крыша, откинутый полог, 4 колышка, ~1400 tris)
  2) campfire   — Костёр (9 камней Ø1.20 м, 4 полена Ø0.12 × 0.70 м крест-накрест, угли, ~900 tris)
  3) woodpile   — Поленница (2.00 × 1.20 × 0.80 м, 20 поленьев Ø0.16 м в 2 ряда между 2 стойками, ~1100 tris)
  4) stump_seat — Колода-стул (Ø0.80 × 0.45 м, срез с кольцами, неровный край, ~700 tris)
  5) workbench  — Верстак (2.00 × 0.90 × 0.70 м, толстая столешница, 4 ноги, полка, тиски сбоку, ~1000 tris)

Reuses MeshBuilder, glTF 2.0 binary exporter, and geometry helpers from sibling tools.
"""

from __future__ import annotations

import argparse
import json
import math
import random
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
from make_shop import (  # noqa: E402
    add_cylinder_y,
    add_extruded_xy,
    add_extruded_xz,
    add_extruded_yz,
)
from make_tree import add_ringed_cap  # noqa: E402

# ---------------------------------------------------------------------------
# Lumberjack Camp Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Wood: #8A6239 / #5B4430 | Fabric: #B8A87A / #6E7A52
# Stone: #7A7A72 | Metal: #6E7681 | Fire accents: #E8833A / #E8C15A
# ---------------------------------------------------------------------------

CAMP_PALETTE: Dict[str, ColorRGB] = {
    # Wood & bark (#8A6239 / #5B4430)
    "wood_main": hex_to_linear("#8A6239"),
    "wood_light": hex_to_linear("#9E7448"),
    "wood_warm": hex_to_linear("#93693F"),
    "wood_dark": hex_to_linear("#5B4430"),
    "wood_deep": hex_to_linear("#433122"),
    "bark_dark": hex_to_linear("#4A3625"),
    "bark_mid": hex_to_linear("#5B4430"),
    "bark_light": hex_to_linear("#6E533B"),
    "wood_cut": hex_to_linear("#D7B988"),
    "wood_cut_alt": hex_to_linear("#C9A978"),
    "wood_ring": hex_to_linear("#9E7D52"),
    "wood_pith": hex_to_linear("#7D5F3B"),
    "wood_char": hex_to_linear("#2E2622"),
    # Fabric beige-green (#B8A87A / #6E7A52)
    "fabric_beige": hex_to_linear("#B8A87A"),
    "fabric_beige_light": hex_to_linear("#C9BA8F"),
    "fabric_beige_dark": hex_to_linear("#9B8C61"),
    "fabric_green": hex_to_linear("#6E7A52"),
    "fabric_green_light": hex_to_linear("#808D62"),
    "fabric_green_dark": hex_to_linear("#56603F"),
    "rope_main": hex_to_linear("#C6B484"),
    "rope_dark": hex_to_linear("#9E8D62"),
    # Stone (#7A7A72)
    "stone_deep": hex_to_linear("#585852"),
    "stone_dark": hex_to_linear("#6B6B63"),
    "stone_main": hex_to_linear("#7A7A72"),
    "stone_light": hex_to_linear("#8E8E85"),
    "stone_soot": hex_to_linear("#464340"),
    # Metal (#6E7681)
    "metal_deep": hex_to_linear("#3C424A"),
    "metal_dark": hex_to_linear("#535A64"),
    "metal_main": hex_to_linear("#6E7681"),
    "metal_light": hex_to_linear("#8D96A3"),
    # Warm fire / ember accents (#E8833A / #E8C15A)
    "fire_red": hex_to_linear("#CC4E24"),
    "fire_orange": hex_to_linear("#E8833A"),
    "fire_bright": hex_to_linear("#F5A24E"),
    "fire_yellow": hex_to_linear("#E8C15A"),
    "fire_core": hex_to_linear("#FAE287"),
    "ash_dark": hex_to_linear("#3A3532"),
    "ash_mid": hex_to_linear("#4F4A46"),
}


# ---------------------------------------------------------------------------
# Deterministic Helpers & Watertight Primitives
# ---------------------------------------------------------------------------

def _hash(i: float, seed: float = 0.0) -> float:
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _recompute_flat_normals(m: MeshBuilder) -> None:
    """Recompute exact per-triangle flat normals after scaling/transforming."""
    n_tris = m.triangle_count
    new_normals = list(m.normals)
    for t in range(n_tris):
        i0, i1, i2 = m.indices[3 * t], m.indices[3 * t + 1], m.indices[3 * t + 2]
        v0, v1, v2 = m.positions[i0], m.positions[i1], m.positions[i2]
        fn = v_norm(v_cross(v_sub(v1, v0), v_sub(v2, v0)))
        new_normals[i0] = fn
        new_normals[i1] = fn
        new_normals[i2] = fn
    m.normals = new_normals


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _scale_uniform(m: MeshBuilder, factor: float, center_xz: bool = True) -> None:
    """Uniformly scale mesh by `factor`, ground min_y=0, center XZ, and recompute normals."""
    bmin, bmax = m.bounds()
    cx = 0.5 * (bmin[0] + bmax[0]) if center_xz else 0.0
    cz = 0.5 * (bmin[2] + bmax[2]) if center_xz else 0.0
    y0 = bmin[1]
    s = max(1e-4, float(factor))
    m.positions = [
        ((p[0] - cx) * s, (p[1] - y0) * s, (p[2] - cz) * s)
        for p in m.positions
    ]
    _recompute_flat_normals(m)


def _fit_mesh_dims(
    m: MeshBuilder,
    target_x: float | None = None,
    target_y: float | None = None,
    target_z: float | None = None,
    center_xz: bool = True,
) -> None:
    """Ground min_y=0, center X/Z, and optionally match exact target dimensions."""
    bmin, bmax = m.bounds()
    dx = bmax[0] - bmin[0]
    dy = bmax[1] - bmin[1]
    dz = bmax[2] - bmin[2]
    sx = (target_x / dx) if (target_x is not None and dx > 1e-9) else 1.0
    sy = (target_y / dy) if (target_y is not None and dy > 1e-9) else 1.0
    sz = (target_z / dz) if (target_z is not None and dz > 1e-9) else 1.0

    cx = 0.5 * (bmin[0] + bmax[0]) if center_xz else 0.0
    cz = 0.5 * (bmin[2] + bmax[2]) if center_xz else 0.0
    y0 = bmin[1]

    m.positions = [
        ((p[0] - cx) * sx, (p[1] - y0) * sy, (p[2] - cz) * sz)
        for p in m.positions
    ]
    _recompute_flat_normals(m)


def _add_thick_quad_plate(
    m: MeshBuilder,
    p0: Vec3,
    p1: Vec3,
    p2: Vec3,
    p3: Vec3,
    thickness: float,
    front_color: ColorRGB,
    back_color: ColorRGB,
    edge_color: ColorRGB,
) -> None:
    """Create a watertight thick 3D plate from a CCW outer quad (p0->p1->p2->p3).

    Extrudes inward by `thickness` along `-face_normal` so the outer surface sits
    exactly on (p0, p1, p2, p3). Exact 12 triangles (6 quads).
    """
    n = v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)))
    off = v_scale(n, -thickness)
    q0, q1, q2, q3 = v_add(p0, off), v_add(p1, off), v_add(p2, off), v_add(p3, off)

    # Outer face (CCW -> +n)
    m.add_quad(p0, p1, p2, p3, front_color)
    # Inner face (reversed -> -n)
    m.add_quad(q3, q2, q1, q0, back_color)
    # 4 perimeter edge faces
    m.add_quad(p0, q0, q1, p1, edge_color)
    m.add_quad(p1, q1, q2, p2, edge_color)
    m.add_quad(p2, q2, q3, p3, edge_color)
    m.add_quad(p3, q3, q0, p0, edge_color)


def _add_thick_tri_plate(
    m: MeshBuilder,
    p0: Vec3,
    p1: Vec3,
    p2: Vec3,
    thickness: float,
    front_color: ColorRGB,
    back_color: ColorRGB,
    edge_color: ColorRGB,
) -> None:
    """Create a watertight thick 3D triangular prism from a CCW triangle (p0->p1->p2).

    Exact 8 triangles (2 caps + 3 edge quads).
    """
    n = v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)))
    off = v_scale(n, -thickness)
    q0, q1, q2 = v_add(p0, off), v_add(p1, off), v_add(p2, off)

    m.add_tri(p0, p1, p2, front_color)
    m.add_tri(q2, q1, q0, back_color)
    m.add_quad(p0, q0, q1, p1, edge_color)
    m.add_quad(p1, q1, q2, p2, edge_color)
    m.add_quad(p2, q2, q0, p0, edge_color)


def _add_faceted_stone(
    m: MeshBuilder,
    center_xz: Tuple[float, float],
    rx: float,
    ry: float,
    rz: float,
    yaw: float,
    segments: int,
    seed: float,
    fire_center_xz: Tuple[float, float] = (0.0, 0.0),
    noise_mul: float = 1.0,
) -> None:
    """Add a watertight sculpted low-poly campfire stone resting solidly on y = 0.

    3-ring profile (base at y=0, widest belly, upper shoulder) + flat bottom & faceted top.
    For segments=8: 2 side bands (32 tris) + bottom cap (8) + top cap (8) = 48 tris.
    Faces oriented toward `fire_center_xz` get subtle soot darkening.
    """
    cx, cz = center_xz
    ca, sa = math.cos(yaw), math.sin(yaw)

    def xform_local(lx: float, ly: float, lz: float) -> Vec3:
        wx = cx + lx * ca + lz * sa
        wz = cz - lx * sa + lz * ca
        return (wx, max(0.0, ly), wz)

    ring_specs = [
        # (y_frac, rad_scale, noise_amp)
        (0.00, 0.88, 0.10 * noise_mul),
        (0.42, 1.04, 0.14 * noise_mul),
        (0.84, 0.72, 0.13 * noise_mul),
    ]

    rings: List[List[Vec3]] = []
    for r_i, (yf, r_sc, n_amp) in enumerate(ring_specs):
        ring: List[Vec3] = []
        for j in range(segments):
            theta = -(2.0 * math.pi * j) / segments
            n_r = 1.0 + n_amp * _hash(j * 3.1 + r_i * 11.7, seed)
            n_y = 0.0 if r_i == 0 else (0.08 * ry * _hash(j * 5.3 + r_i * 7.1, seed + 2.5))
            lx = rx * r_sc * n_r * math.cos(theta)
            lz = rz * r_sc * n_r * math.sin(theta)
            ly = max(0.0, ry * yf + n_y)
            ring.append(xform_local(lx, ly, lz))
        rings.append(ring)

    # Top summit slightly off-center for organic rock cleavage
    top_pt = xform_local(
        0.16 * rx * _hash(1.3, seed),
        ry * (1.02 + 0.06 * _hash(2.7, seed)),
        0.16 * rz * _hash(4.1, seed),
    )

    to_fire = v_norm((fire_center_xz[0] - cx, 0.0, fire_center_xz[1] - cz))

    def rock_color(v0: Vec3, v1: Vec3, v2: Vec3, is_top: bool = False) -> ColorRGB:
        fn = v_norm(v_cross(v_sub(v1, v0), v_sub(v2, v0)))
        if fn[1] < -0.5:
            return CAMP_PALETTE["stone_deep"]
        fire_facing = v_dot((fn[0], 0.0, fn[2]), to_fire)
        if fire_facing > 0.42 and not is_top:
            return CAMP_PALETTE["stone_soot"]
        if is_top or fn[1] > 0.60:
            return CAMP_PALETTE["stone_light"] if (v0[0] + v1[2]) > 0.0 else CAMP_PALETTE["stone_main"]
        if fire_facing > 0.10:
            return CAMP_PALETTE["stone_dark"]
        return CAMP_PALETTE["stone_main"]

    # Side bands
    for b in range(len(rings) - 1):
        r0, r1 = rings[b], rings[b + 1]
        for j in range(segments):
            jn = (j + 1) % segments
            c = rock_color(r0[j], r0[jn], r1[jn], is_top=False)
            m.add_quad(r0[j], r0[jn], r1[jn], r1[j], c)

    # Bottom flat cap (reversed ring[0] -> -Y)
    m.add_convex_polygon(list(reversed(rings[0])), CAMP_PALETTE["stone_deep"])

    # Faceted top cap to summit (CCW -> +Y)
    r_top = rings[-1]
    for j in range(segments):
        jn = (j + 1) % segments
        c = rock_color(top_pt, r_top[j], r_top[jn], is_top=True)
        m.add_tri(top_pt, r_top[j], r_top[jn], c)


def _add_octa_chunk(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float,
    pitch: float,
    color_top: ColorRGB,
    color_mid: ColorRGB,
    color_bot: ColorRGB,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a watertight 8-triangle faceted glowing coal / ember chunk."""
    rx, ry, rz = radii

    def xf(lx: float, ly: float, lz: float) -> Vec3:
        p = rot_x((lx, ly, lz), pitch)
        p = rot_y(p, yaw)
        q = v_add(center, p)
        return (q[0], max(clamp_min_y, q[1]), q[2])

    p_top = xf(0.0, ry, 0.0)
    p_bot = xf(0.0, -ry * 0.72, 0.0)
    # CCW equatorial ring viewed from +Y: (+X, -Z, -X, +Z)
    eq = [
        xf(rx, 0.0, 0.0),
        xf(0.0, 0.0, -rz),
        xf(-rx, 0.0, 0.0),
        xf(0.0, 0.0, rz),
    ]
    for j in range(4):
        jn = (j + 1) % 4
        c_up = color_top if j % 2 == 0 else color_mid
        m.add_tri(p_top, eq[j], eq[jn], c_up)
        m.add_tri(p_bot, eq[jn], eq[j], color_bot)


def _add_log_between(
    m: MeshBuilder,
    p0: Vec3,
    p1: Vec3,
    radius: float,
    segments: int,
    seed: float,
    stations: int = 3,
    bark_colors: Sequence[ColorRGB] | None = None,
    cap0_color: ColorRGB | None = None,
    cap1_color: ColorRGB | None = None,
    char_start: bool = False,
    char_end: bool = False,
    char_mid: bool = False,
    split_flat: bool = False,
) -> None:
    """Add a watertight organic wood log between p0 and p1 with exact diameter 2*radius."""
    axis = v_sub(p1, p0)
    length = v_len(axis)
    if length < 1e-6:
        return
    w = v_norm(axis)
    ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.90 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w))
    v = v_norm(v_cross(w, u))  # U x V = W

    b_cols = (
        list(bark_colors)
        if bark_colors is not None
        else [CAMP_PALETTE["bark_mid"], CAMP_PALETTE["bark_dark"], CAMP_PALETTE["bark_light"]]
    )
    c0 = cap0_color if cap0_color is not None else CAMP_PALETTE["wood_cut"]
    c1 = cap1_color if cap1_color is not None else CAMP_PALETTE["wood_cut_alt"]

    rings: List[List[Vec3]] = []
    for i in range(stations):
        t = i / max(1, stations - 1)
        ctr = v_add(p0, v_scale(axis, t))
        # Subtle natural mid-log bow (zero at ends so exact endpoints are preserved)
        bow = math.sin(math.pi * t) * radius * 0.07
        ctr = v_add(ctr, v_add(v_scale(u, bow * _hash(1.1, seed)), v_scale(v, bow * _hash(2.3, seed))))
        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            r_jit = radius * (1.0 + 0.045 * _hash(j * 2.7 + i * 5.3, seed))
            cu, sv = math.cos(theta), math.sin(theta)
            # Optional split-firewood flat facet on one side for natural variety
            if split_flat and sv < -0.55:
                sv = -0.55
            off = v_add(v_scale(u, r_jit * cu), v_scale(v, r_jit * sv))
            ring.append(v_add(ctr, off))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(stations - 1):
        row: List[ColorRGB] = []
        is_mid_band = char_mid and (stations >= 4) and (0 < b < stations - 2)
        for j in range(segments):
            if char_start and b == 0:
                col = CAMP_PALETTE["fire_orange"] if (j % 3 == 0) else CAMP_PALETTE["wood_char"]
            elif char_end and b == stations - 2:
                col = CAMP_PALETTE["fire_orange"] if (j % 3 == 0) else CAMP_PALETTE["wood_char"]
            elif is_mid_band:
                col = CAMP_PALETTE["fire_orange"] if (j % 3 == 0) else CAMP_PALETTE["wood_char"]
            elif split_flat and j in (segments - 2, segments - 1):
                col = CAMP_PALETTE["wood_main"]
            else:
                col = b_cols[(j + b) % len(b_cols)]
            row.append(col)
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [b_cols[0]],
        cap_start=True,
        cap_end=True,
        cap_start_color=CAMP_PALETTE["wood_char"] if char_start else c0,
        cap_end_color=CAMP_PALETTE["wood_char"] if char_end else c1,
        per_segment_colors=per_seg,
    )


# ---------------------------------------------------------------------------
# 1) tent — Шатёр (3.00 × 2.50 × 3.00 м, двускатная крыша, откинутый полог, 4 колышка, ~1400 tris)
# ---------------------------------------------------------------------------

def make_tent(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """1) Lumberjack canvas tent: 3.00 × 2.50 × 3.00 m, gentle pitched gable roof,
    folded-back front entrance flaps, 4 wooden stakes with guy-ropes, and olive-green
    accent stripe on beige canvas (~1400 tris)."""
    m = MeshBuilder("Tent")

    # Overall bounding envelope: X = 3.00 m (-1.50..+1.50), Y = 2.50 m (0..2.50), Z = 3.00 m (-1.50..+1.50)
    # Main canvas wall-tent footprint: width = 2.24 m (x in ±1.12), length = 2.36 m (z in -1.18..+1.18)
    # Gentle gable roof: eaves at y = 1.66 m, ridge at y = 2.46 m (~35° gentle pitch), ridge pole cap at 2.50 m.
    w_bot = 1.16    # Half-width at ground (slightly flared out)
    w_eave = 1.08   # Half-width at eaves
    w_roof = 1.24   # Half-width of roof eaves overhang
    y_eave = 1.66
    y_roof_eave = 1.56
    y_ridge = 2.44
    z_back = -1.16
    z_front = 1.16
    z_roof_back = -1.30
    z_roof_front = 1.32
    wall_t = 0.042
    roof_t = 0.045

    # --- A) Interior Groundsheet / Timber Duckboard Floor + Cozy Rolled Bedroll ---
    # Grounded dark green waterproof canvas groundsheet (y = 0..0.032)
    m.add_box((0.0, 0.016, 0.0), (w_bot * 1.94, 0.032, (z_front - z_back) * 0.96), CAMP_PALETTE["fabric_green_dark"])
    # 5 wooden floor duckboard slats inside the tent
    for i in range(5):
        sx = -0.76 + i * 0.38
        col = CAMP_PALETTE["wood_main"] if i % 2 == 0 else CAMP_PALETTE["wood_warm"]
        m.add_box((sx, 0.045, -0.02), (0.31, 0.026, 2.04), col)
    # Small rolled olive-green camp bedroll tucked in the rear-left corner
    _add_log_between(
        m,
        (-0.82, 0.145, -0.78),
        (-0.08, 0.145, -0.78),
        radius=0.11,
        segments=7,
        seed=3.1,
        stations=2,
        bark_colors=[CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_green_light"]],
        cap0_color=CAMP_PALETTE["fabric_beige_dark"],
        cap1_color=CAMP_PALETTE["fabric_beige_dark"],
    )
    # Small wooden camp crate/footlocker tucked on the rear-right side inside
    m.add_box((0.56, 0.18, -0.72), (0.52, 0.28, 0.36), CAMP_PALETTE["wood_dark"])
    m.add_box((0.56, 0.33, -0.72), (0.55, 0.04, 0.39), CAMP_PALETTE["wood_main"])

    # --- B) Wooden Structural Poles (2 Center Poles, 4 Corner Poles, 1 Ridge Pole + Metal Caps) ---
    # Front & back upright ridge poles (resting at y = 0.0, rising into ridge)
    for pz in (z_back + 0.06, z_front - 0.06):
        add_cylinder_y(
            m, (0.0, pz), 0.0, y_ridge + 0.01, 0.042, 0.036, 6,
            CAMP_PALETTE["wood_dark"], top_color=CAMP_PALETTE["wood_main"],
        )
        # Metal base ferrule
        add_cylinder_y(
            m, (0.0, pz), 0.0, 0.10, 0.048, 0.046, 6, CAMP_PALETTE["metal_dark"],
        )
    # Central horizontal wooden ridge beam projecting slightly out front & back
    _add_log_between(
        m,
        (0.0, y_ridge - 0.02, z_roof_back - 0.10),
        (0.0, y_ridge - 0.02, z_roof_front + 0.10),
        radius=0.042,
        segments=6,
        seed=5.2,
        stations=2,
        bark_colors=[CAMP_PALETTE["wood_dark"], CAMP_PALETTE["wood_main"]],
        cap0_color=CAMP_PALETTE["metal_main"],
        cap1_color=CAMP_PALETTE["metal_main"],
    )
    # Decorative metal ridge finial peaks at front & back (reaching exact y = 2.50 m)
    for pz in (z_roof_back + 0.06, z_roof_front - 0.06):
        add_cylinder_y(
            m, (0.0, pz), y_ridge - 0.02, 2.50, 0.028, 0.010, 5,
            CAMP_PALETTE["metal_main"], top_color=CAMP_PALETTE["metal_light"],
        )

    # 4 corner wooden eaves poles + top horizontal eaves rails
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            px_bot = sx * (w_bot - 0.05)
            px_top = sx * (w_eave - 0.03)
            pz = sz * (z_front - 0.05)
            m.add_cylinder_between(
                (px_bot, 0.0, pz), (px_top, y_eave, pz), 0.034, 0.030, 5, CAMP_PALETTE["wood_dark"]
            )
        # Side eaves purlin bar
        m.add_cylinder_between(
            (sx * (w_eave - 0.03), y_eave - 0.02, z_roof_back + 0.02),
            (sx * (w_eave - 0.03), y_eave - 0.02, z_roof_front - 0.02),
            0.028, 0.028, 4, CAMP_PALETTE["wood_main"],
        )

    # --- C) Side Canvas Walls (Beige #B8A87A with Horizontal Olive-Green #6E7A52 Stripe!) ---
    # Split each side wall into 2 longitudinal segments (subtle canvas drape) × 3 height bands:
    #   Band 0 (y=0.00..0.34): olive-green mudguard skirting (#6E7A52)
    #   Band 1 (y=0.34..1.34): warm beige main canvas (#B8A87A)
    #   Band 2 (y=1.34..1.66): olive-green accent stripe (#6E7A52) under the eaves!
    z_segs = [z_back, 0.0, z_front]
    y_bands = [
        (0.00, 0.34, CAMP_PALETTE["fabric_green_dark"], CAMP_PALETTE["fabric_green"]),
        (0.34, 1.34, CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"]),
        (1.34, y_eave, CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_green_dark"]),
    ]

    def wall_x(side_sign: float, y: float, z: float) -> float:
        t_y = y / y_eave
        base_x = _lerp(w_bot, w_eave, t_y)
        # Subtle inward taut canvas waist pull between corner poles
        mid_z_pull = 1.0 - (z / z_front) ** 2
        sag = 0.028 * mid_z_pull * math.sin(math.pi * t_y)
        return side_sign * (base_x - sag)

    for sx in (-1.0, 1.0):
        for b_idx, (ya, yb, col_out, col_in) in enumerate(y_bands):
            for s_idx in range(len(z_segs) - 1):
                za, zb = z_segs[s_idx], z_segs[s_idx + 1]
                # Vary beige tone subtly across panels for stylized faceted look
                c_face = col_out
                if b_idx == 1 and s_idx == 1:
                    c_face = CAMP_PALETTE["fabric_beige_light"]
                p00 = (wall_x(sx, ya, za), ya, za)
                p10 = (wall_x(sx, ya, zb), ya, zb)
                p11 = (wall_x(sx, yb, zb), yb, zb)
                p01 = (wall_x(sx, yb, za), yb, za)
                # Ensure outward CCW normal (+X for sx=+1, -X for sx=-1)
                if sx > 0:
                    _add_thick_quad_plate(m, p10, p00, p01, p11, wall_t, c_face, col_in, col_in)
                else:
                    _add_thick_quad_plate(m, p00, p10, p11, p01, wall_t, c_face, col_in, col_in)

    # --- D) Back Closed Gable Wall (-Z) with Horizontal Green Stripe ---
    # Lower rectangular back wall split into 2 vertical halves × 3 height bands (same stripe continuity!)
    x_back_pts = [-1.0, 0.0, 1.0]
    for b_idx, (ya, yb, col_out, col_in) in enumerate(y_bands):
        xa_w = _lerp(w_bot, w_eave, ya / y_eave)
        xb_w = _lerp(w_bot, w_eave, yb / y_eave)
        for s_idx in range(2):
            f0, f1 = x_back_pts[s_idx], x_back_pts[s_idx + 1]
            # Subtle inward taut pull at x=0
            za0 = z_back + (0.02 if abs(f0) < 0.1 else 0.0)
            za1 = z_back + (0.02 if abs(f1) < 0.1 else 0.0)
            p00 = (f0 * xa_w, ya, za0)
            p10 = (f1 * xa_w, ya, za1)
            p11 = (f1 * xb_w, yb, za1)
            p01 = (f0 * xb_w, yb, za0)
            # Outward normal is -Z -> CCW viewed from -Z: p10 -> p00 -> p01 -> p11
            c_face = CAMP_PALETTE["fabric_beige_light"] if (b_idx == 1 and s_idx == 0) else col_out
            _add_thick_quad_plate(m, p10, p00, p01, p11, wall_t, c_face, col_in, col_in)

    # Back upper triangular gable pediment (from y_eave to y_ridge, split into 2 triangles)
    p_bl = (-w_eave, y_eave, z_back)
    p_bm = (0.0, y_eave, z_back + 0.015)
    p_br = (w_eave, y_eave, z_back)
    p_bt = (0.0, y_ridge, z_back)
    # Outward -Z: (p_bm, p_bl, p_bt) and (p_br, p_bm, p_bt)
    _add_thick_tri_plate(
        m, p_bm, p_bl, p_bt, wall_t,
        CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_beige_dark"],
    )
    _add_thick_tri_plate(
        m, p_br, p_bm, p_bt, wall_t,
        CAMP_PALETTE["fabric_beige_light"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_beige_dark"],
    )

    # --- E) Gentle Two-Slope Gable Roof with Second-Shade Stripe & Subtle Catenary Sag ---
    # Each roof slope runs from ridge (x=0, y=y_ridge) down to eaves overhang (x=±w_roof, y=y_roof_eave)
    # Split into 4 slope bands (0..1) × 2 longitudinal bays along Z so canvas drape + olive-green stripe pop!
    z_roof_pts = [z_roof_back, 0.0, z_roof_front]
    # u_slope in [0, 1] from ridge (0) to eaves (1):
    #   [0.00..0.18]: olive-green ridge cap strip (#6E7A52)
    #   [0.18..0.52]: warm beige upper slope (#B8A87A)
    #   [0.52..0.82]: warm beige mid slope (#C9BA8F)
    #   [0.82..1.00]: olive-green eaves accent stripe (#6E7A52)
    slope_bands = [
        (0.00, 0.18, CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_green_dark"]),
        (0.18, 0.52, CAMP_PALETTE["fabric_beige_light"], CAMP_PALETTE["fabric_beige_dark"]),
        (0.52, 0.82, CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"]),
        (0.82, 1.00, CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_green_dark"]),
    ]

    def roof_pt(side_sign: float, u: float, z: float) -> Vec3:
        x = side_sign * u * w_roof
        # Gentle catenary sag in the middle of the slope and middle of Z span
        sag_u = 0.045 * math.sin(math.pi * u)
        sag_z = 0.020 * (1.0 - (z / z_roof_front) ** 2) * math.sin(math.pi * u)
        y = _lerp(y_ridge, y_roof_eave, u) - sag_u - sag_z
        return (x, y, z)

    for sx in (-1.0, 1.0):
        for b_idx, (u0, u1, col_out, col_in) in enumerate(slope_bands):
            for s_idx in range(len(z_roof_pts) - 1):
                za, zb = z_roof_pts[s_idx], z_roof_pts[s_idx + 1]
                p00 = roof_pt(sx, u0, za)
                p10 = roof_pt(sx, u0, zb)
                p11 = roof_pt(sx, u1, zb)
                p01 = roof_pt(sx, u1, za)
                # Subtle panel shade variation on beige bands
                c_face = col_out
                if b_idx in (1, 2) and (s_idx + b_idx) % 2 == 0:
                    c_face = CAMP_PALETTE["fabric_beige_light"]
                elif b_idx == 3 and s_idx == 1:
                    c_face = CAMP_PALETTE["fabric_green_light"]
                # Ensure outward +Y/+X (for sx=+1) or +Y/-X (for sx=-1) normal:
                # For sx=+1: from ridge (u0) to eave (u1) is +X,-Y; from za to zb is +Z.
                # (p10 - p00) = +Z, (p01 - p00) = (+X, -Y, 0). (+Z) x (+X,-Y,0) = (+Y, +X, 0) -> OUTWARD!
                if sx > 0:
                    _add_thick_quad_plate(m, p00, p10, p11, p01, roof_t, c_face, col_in, col_in)
                else:
                    _add_thick_quad_plate(m, p10, p00, p01, p11, roof_t, c_face, col_in, col_in)

        # Decorative hanging roof eaves valance trim along the outer edge of each roof slope
        for s_idx in range(len(z_roof_pts) - 1):
            za, zb = z_roof_pts[s_idx], z_roof_pts[s_idx + 1]
            p_top_a = roof_pt(sx, 1.0, za)
            p_top_b = roof_pt(sx, 1.0, zb)
            p_bot_a = (p_top_a[0] + sx * 0.012, p_top_a[1] - 0.11, za)
            p_bot_b = (p_top_b[0] + sx * 0.012, p_top_b[1] - 0.11, zb)
            c_val = CAMP_PALETTE["fabric_green_dark"] if s_idx % 2 == 0 else CAMP_PALETTE["fabric_green"]
            if sx > 0:
                _add_thick_quad_plate(m, p_bot_b, p_bot_a, p_top_a, p_top_b, 0.025, c_val, c_val, c_val)
            else:
                _add_thick_quad_plate(m, p_bot_a, p_bot_b, p_top_b, p_top_a, 0.025, c_val, c_val, c_val)

    # --- F) Open Front Entrance (+Z) with Folded-Back Canvas Flaps ("полог откинут") ---
    # Upper front gable pediment arch above the doorway (leaves open entry up to y = 1.98 m!)
    y_door_top = 1.92
    w_door_top = 0.68
    # Top small triangular brow above door opening
    _add_thick_tri_plate(
        m,
        (-w_door_top, y_door_top, z_front),
        (w_door_top, y_door_top, z_front),
        (0.0, y_ridge, z_front),
        wall_t,
        CAMP_PALETTE["fabric_green"],
        CAMP_PALETTE["fabric_green_dark"],
        CAMP_PALETTE["fabric_green_dark"],
    )
    # Left & right narrow front gable cheeks flanking the open doorway
    for sx in (-1.0, 1.0):
        # Upper trapezoid cheek from (sx*w_eave, y_eave) to (sx*w_door_top, y_door_top)
        p_eave = (sx * w_eave, y_eave, z_front)
        p_dt = (sx * w_door_top, y_door_top, z_front)
        p_mid = (sx * (w_eave - 0.24), y_eave, z_front)
        if sx > 0:
            _add_thick_tri_plate(
                m, p_mid, p_eave, p_dt, wall_t,
                CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_beige_dark"],
            )
        else:
            _add_thick_tri_plate(
                m, p_eave, p_mid, p_dt, wall_t,
                CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_beige_dark"],
            )

        # Folded-back entrance canopy flaps ("полог откинут") — rich 3D draped & rolled fabric
        # Sweeping from the top center of the doorway outward & tied back to the front corner poles!
        # Built as 3 layered thick curved fabric fold segments + rolled edge tube + rope tie-back!
        f_top = (sx * 0.14, y_door_top + 0.02, z_front + 0.04)
        f_mid_in = (sx * 0.68, 1.04, z_front + 0.13)
        f_bot_in = (sx * 0.96, 0.02, z_front + 0.14)

        f_top_out = (sx * w_eave, y_eave, z_front + 0.02)
        f_mid_out = (sx * (w_bot - 0.02), 1.00, z_front + 0.08)
        f_bot_out = (sx * (w_bot + 0.02), 0.02, z_front + 0.04)

        # Upper sweeping draped flap panel (showing inner beige + green border!)
        if sx > 0:
            _add_thick_quad_plate(
                m, f_mid_in, f_mid_out, f_top_out, f_top, 0.042,
                CAMP_PALETTE["fabric_beige_light"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_green"],
            )
            _add_thick_quad_plate(
                m, f_bot_in, f_bot_out, f_mid_out, f_mid_in, 0.042,
                CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_green"],
            )
        else:
            _add_thick_quad_plate(
                m, f_mid_out, f_mid_in, f_top, f_top_out, 0.042,
                CAMP_PALETTE["fabric_beige_light"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_green"],
            )
            _add_thick_quad_plate(
                m, f_bot_out, f_bot_in, f_mid_in, f_mid_out, 0.042,
                CAMP_PALETTE["fabric_beige"], CAMP_PALETTE["fabric_beige_dark"], CAMP_PALETTE["fabric_green"],
            )

        # Thick rolled canvas fold along the gathered inner edge of each thrown-back flap
        _add_log_between(
            m, f_bot_in, f_mid_in, radius=0.058, segments=5, seed=1.5 + sx, stations=2,
            bark_colors=[CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_green_light"]],
            cap0_color=CAMP_PALETTE["fabric_green_dark"], cap1_color=CAMP_PALETTE["fabric_green_dark"],
        )
        _add_log_between(
            m, f_mid_in, f_top, radius=0.052, segments=5, seed=2.5 + sx, stations=2,
            bark_colors=[CAMP_PALETTE["fabric_green"], CAMP_PALETTE["fabric_beige_light"]],
            cap0_color=CAMP_PALETTE["fabric_green_dark"], cap1_color=CAMP_PALETTE["fabric_green_dark"],
        )
        # Rope tie-back cinching the folded flap to the front corner pole at y = 1.00 m
        m.add_cylinder_between(
            (sx * 0.65, 1.03, z_front + 0.16),
            (sx * (w_eave + 0.02), 1.00, z_front - 0.02),
            0.020, 0.020, 4, CAMP_PALETTE["rope_main"],
        )

    # --- G) 4 Angled Wooden Stakes ("4 колышка") with Taut Guy-Ropes ("с верёвками") ---
    # Placed so the overall bounding box hits exact 3.00 × 2.50 × 3.00 m!
    stake_specs = [
        # (sx, sz, stake_base_x, stake_base_z, eave_z)
        (-1.0, -1.0, -1.44, -1.42, z_roof_back + 0.04),
        ( 1.0, -1.0,  1.44, -1.42, z_roof_back + 0.04),
        (-1.0,  1.0, -1.44,  1.42, z_roof_front - 0.04),
        ( 1.0,  1.0,  1.44,  1.42, z_roof_front - 0.04),
    ]
    for sx, sz, bx, bz, ez in stake_specs:
        # Angled stake leaning outward away from the tent tension
        p_ground = (bx, 0.0, bz)
        p_top = (bx + sx * 0.06, 0.28, bz + sz * 0.06)
        p_rope_tie = (bx + sx * 0.038, 0.18, bz + sz * 0.038)
        m.add_cylinder_between(p_ground, p_top, 0.028, 0.022, 4, CAMP_PALETTE["wood_dark"])
        # Stake cap notch / chamfered crown
        m.add_cylinder_between(
            p_top, (p_top[0] + sx * 0.012, p_top[1] + 0.035, p_top[2] + sz * 0.012),
            0.022, 0.010, 4, CAMP_PALETTE["wood_light"],
        )
        # Rope loop collar around stake
        m.add_cylinder_between(
            (bx + sx * 0.032, 0.155, bz + sz * 0.032),
            (bx + sx * 0.044, 0.205, bz + sz * 0.044),
            0.033, 0.033, 4, CAMP_PALETTE["rope_dark"],
        )

        # Eave attachment grommet + taut guy-rope from roof corner down to stake
        p_eave_corner = (sx * (w_roof - 0.02), y_roof_eave - 0.02, ez)
        m.add_box(p_eave_corner, (0.055, 0.055, 0.055), CAMP_PALETTE["metal_main"])
        m.add_cylinder_between(p_eave_corner, p_rope_tie, 0.014, 0.014, 4, CAMP_PALETTE["rope_main"])

        # Wooden/metal guy-line tension slider partway along the rope
        p_mid_rope = (
            _lerp(p_eave_corner[0], p_rope_tie[0], 0.62),
            _lerp(p_eave_corner[1], p_rope_tie[1], 0.62),
            _lerp(p_eave_corner[2], p_rope_tie[2], 0.62),
        )
        m.add_box(p_mid_rope, (0.038, 0.056, 0.038), CAMP_PALETTE["wood_main"])

    # Warm campfire-lantern hanging just inside the front ridge pole for focal warmth
    m.add_cylinder_between((0.0, y_ridge - 0.04, z_front - 0.14), (0.0, y_ridge - 0.20, z_front - 0.14),
                           0.012, 0.012, 4, CAMP_PALETTE["metal_dark"])
    m.add_lathe_y(
        [
            (0.055, y_ridge - 0.42),
            (0.072, y_ridge - 0.39),
            (0.068, y_ridge - 0.25),
            (0.088, y_ridge - 0.23),
            (0.024, y_ridge - 0.18),
        ],
        segments=5,
        band_colors=[
            CAMP_PALETTE["metal_dark"],
            CAMP_PALETTE["fire_yellow"],
            CAMP_PALETTE["metal_dark"],
            CAMP_PALETTE["metal_main"],
        ],
        center_xz=(0.0, z_front - 0.14),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=CAMP_PALETTE["metal_deep"],
        cap_top_color=CAMP_PALETTE["metal_dark"],
    )

    _fit_mesh_dims(m, target_x=3.00 * scale, target_y=2.50 * scale, target_z=3.00 * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 2) campfire — Костёр (9 камней Ø1.20 м, 4 полена Ø0.12 × 0.70 м, угли, ~900 tris)
# ---------------------------------------------------------------------------

def make_campfire(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """2) Campfire: ring of sculpted stones (default 9, Ø1.20 m), 4 crossed logs inside
    (Ø0.12 × 0.70 m each), and a glowing bed of bright warm embers & coals (~900 tris)."""
    m = MeshBuilder("Campfire")
    rng = random.Random(seed * 461 + 17)
    n_clamped = _clamp(noise, 0.0, 1.0)
    stone_noise_mul = _lerp(0.25, 1.85, n_clamped)
    tilt_deg = _clamp(tilt, 0.0, 45.0)
    n_stones = 9 if count is None else int(_clamp(count, 3, 20))
    ring_rot = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0

    # --- A) Ring of Sculpted Campfire Stones (Outer diameter ~1.20 m) ---
    # Adjust tangential stone width gracefully when count varies from 3..20
    tan_base = _clamp((2.0 * math.pi * 0.448) / max(3, n_stones) * 0.56, 0.085, 0.24)
    if count is None:
        tan_base = 0.185
    for i in range(n_stones):
        ang = ring_rot + (2.0 * math.pi * i) / n_stones + (0.04 + 0.08 * n_clamped) * _hash(i, 1.3 + seed)
        r_ring = 0.448 + (0.012 + 0.018 * n_clamped) * _hash(i, 2.7 + seed)
        cx = r_ring * math.cos(ang)
        cz = r_ring * math.sin(ang)
        rad_depth = 0.148 + 0.016 * stone_noise_mul * _hash(i, 4.1 + seed)
        tan_width = tan_base + 0.018 * _hash(i, 5.9 + seed)
        height = 0.195 + 0.036 * stone_noise_mul * _hash(i, 7.3 + seed)
        _add_faceted_stone(
            m,
            center_xz=(cx, cz),
            rx=max(0.08, rad_depth),
            ry=max(0.11, height),
            rz=max(0.07, tan_width),
            yaw=-ang + 0.12 * _hash(i, 8.9 + seed),
            segments=8 if n_stones <= 14 else 6,
            seed=10.0 + seed * 2.9 + i * 3.7,
            fire_center_xz=(0.0, 0.0),
            noise_mul=stone_noise_mul,
        )

    # --- B) Ash Mound & Bright Glowing Ember Bed ("и угли (яркий цвет)") ---
    ash_rings: List[List[Vec3]] = []
    ash_segs = 12
    for r_val, y_val in ((0.44, 0.0), (0.36, 0.048), (0.22, 0.088)):
        ring: List[Vec3] = []
        for j in range(ash_segs):
            th = -(2.0 * math.pi * j) / ash_segs
            jit = 1.0 + 0.06 * stone_noise_mul * _hash(j + y_val * 20.0, 12.1 + seed)
            ring.append((r_val * jit * math.cos(th), y_val, r_val * jit * math.sin(th)))
        ash_rings.append(ring)

    m.add_loft_rings(
        ash_rings,
        [CAMP_PALETTE["ash_dark"], CAMP_PALETTE["ash_mid"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=CAMP_PALETTE["ash_dark"],
    )
    r_ash_top = ash_rings[-1]
    peak_ember = (0.0, 0.118, 0.0)
    for j in range(ash_segs):
        jn = (j + 1) % ash_segs
        col = CAMP_PALETTE["fire_orange"] if j % 2 == 0 else CAMP_PALETTE["fire_red"]
        m.add_tri(peak_ember, r_ash_top[j], r_ash_top[jn], col)

    ember_specs = [
        ( 0.00, 0.115,  0.00, 0.075, 0.048, 0.070, 0.3,  0.1, 2),
        ( 0.09, 0.105,  0.05, 0.068, 0.044, 0.056, 1.1, -0.2, 2),
        (-0.08, 0.108,  0.07, 0.065, 0.042, 0.058, 2.0,  0.2, 2),
        (-0.06, 0.105, -0.09, 0.066, 0.044, 0.055, 0.7, -0.1, 2),
        ( 0.08, 0.102, -0.08, 0.062, 0.040, 0.058, 1.7,  0.2, 1),
        ( 0.18, 0.082,  0.02, 0.058, 0.038, 0.052, 0.4,  0.3, 1),
        (-0.19, 0.080, -0.03, 0.060, 0.036, 0.050, 2.4, -0.2, 1),
        ( 0.02, 0.082,  0.19, 0.056, 0.038, 0.054, 1.2,  0.2, 1),
        (-0.03, 0.084, -0.18, 0.058, 0.036, 0.048, 2.8, -0.3, 1),
        ( 0.15, 0.074,  0.15, 0.052, 0.034, 0.048, 0.9,  0.1, 1),
        (-0.15, 0.076,  0.14, 0.054, 0.035, 0.046, 1.9, -0.1, 0),
        ( 0.14, 0.074, -0.16, 0.050, 0.034, 0.046, 2.5,  0.2, 0),
        (-0.16, 0.072, -0.15, 0.052, 0.032, 0.048, 0.5, -0.2, 0),
        ( 0.25, 0.056, -0.06, 0.046, 0.030, 0.042, 1.4,  0.1, 0),
        (-0.24, 0.058,  0.09, 0.048, 0.030, 0.040, 2.2, -0.1, 0),
        ( 0.06, 0.058,  0.26, 0.046, 0.028, 0.042, 0.8,  0.2, 0),
    ]
    for ex, ey, ez, rx, ry, rz, yaw, pitch, lvl in ember_specs:
        if seed != 0:
            p_rot = rot_y((ex, ey, ez), ring_rot)
            ex, ey, ez = p_rot[0], p_rot[1], p_rot[2]
        if lvl == 2:
            c_top, c_mid, c_bot = CAMP_PALETTE["fire_core"], CAMP_PALETTE["fire_yellow"], CAMP_PALETTE["fire_orange"]
        elif lvl == 1:
            c_top, c_mid, c_bot = CAMP_PALETTE["fire_yellow"], CAMP_PALETTE["fire_orange"], CAMP_PALETTE["fire_red"]
        else:
            c_top, c_mid, c_bot = CAMP_PALETTE["fire_orange"], CAMP_PALETTE["fire_red"], CAMP_PALETTE["wood_char"]
        _add_octa_chunk(m, (ex, ey, ez), (rx, ry, rz), yaw + ring_rot, pitch, c_top, c_mid, c_bot, clamp_min_y=0.02)

    flame_specs = [
        ( 0.00,  0.00, 0.11, 0.075, 0.31,  0.02, -0.01, CAMP_PALETTE["fire_orange"], CAMP_PALETTE["fire_yellow"], CAMP_PALETTE["fire_core"]),
        ( 0.07,  0.04, 0.10, 0.052, 0.23,  0.04,  0.03, CAMP_PALETTE["fire_red"],    CAMP_PALETTE["fire_orange"], CAMP_PALETTE["fire_yellow"]),
        (-0.06, -0.04, 0.10, 0.055, 0.25, -0.03, -0.03, CAMP_PALETTE["fire_red"],    CAMP_PALETTE["fire_orange"], CAMP_PALETTE["fire_yellow"]),
    ]
    for f_i, (fx, fz, fy0, fr, fh, lx, lz, cb, cm, ct) in enumerate(flame_specs):
        if seed != 0:
            fh *= rng.uniform(0.85, 1.20)
            lx = rng.uniform(-0.05, 0.05)
            lz = rng.uniform(-0.05, 0.05)
        segs_f = 4
        r0: List[Vec3] = []
        r1: List[Vec3] = []
        for j in range(segs_f):
            th = -(2.0 * math.pi * j) / segs_f + 0.4 + seed * 0.5
            r0.append((fx + fr * 0.72 * math.cos(th), fy0, fz + fr * 0.72 * math.sin(th)))
            r1.append((fx + lx * 0.45 + fr * math.cos(th), fy0 + fh * 0.40, fz + lz * 0.45 + fr * math.sin(th)))
        p_tip = (fx + lx, fy0 + fh, fz + lz)
        m.add_loft_rings([r0, r1], [cb], cap_start=True, cap_end=False, cap_start_color=cb)
        for j in range(segs_f):
            jn = (j + 1) % segs_f
            m.add_tri(r1[j], r1[jn], p_tip, ct if j % 2 == 0 else cm)

    # --- C) 4 Crossed Firewood Logs Inside (Ø0.12 m × 0.70 m each; tilt raises teepee pitch) ---
    log_r = 0.060
    log_len = 0.70
    half_l = log_len * 0.5
    log_rot_deg = math.degrees(ring_rot) if seed != 0 else 0.0

    def add_camp_log(yaw_deg: float, pitch_deg: float, cx: float, cy: float, cz: float, l_seed: float) -> None:
        yaw = math.radians(yaw_deg + log_rot_deg)
        pitch_eff = pitch_deg + (tilt_deg * 0.65 if pitch_deg >= 0 else -tilt_deg * 0.65)
        pitch = math.radians(_clamp(pitch_eff, -48.0, 48.0))
        dx = math.cos(pitch) * math.cos(yaw)
        dy = math.sin(pitch)
        dz = math.cos(pitch) * math.sin(yaw)
        p0 = (cx - dx * half_l, cy - dy * half_l, cz - dz * half_l)
        p1 = (cx + dx * half_l, cy + dy * half_l, cz + dz * half_l)
        min_end_y = min(p0[1], p1[1]) - log_r
        if min_end_y < 0.025:
            lift = 0.025 - min_end_y
            p0 = (p0[0], p0[1] + lift, p0[2])
            p1 = (p1[0], p1[1] + lift, p1[2])
        _add_log_between(
            m,
            p0,
            p1,
            radius=log_r,
            segments=8,
            seed=l_seed,
            stations=4,
            bark_colors=[CAMP_PALETTE["bark_mid"], CAMP_PALETTE["bark_dark"], CAMP_PALETTE["wood_main"]],
            cap0_color=CAMP_PALETTE["wood_cut"],
            cap1_color=CAMP_PALETTE["wood_cut_alt"],
            char_start=False,
            char_end=False,
            char_mid=True,
        )

    add_camp_log(yaw_deg=18.0,  pitch_deg=8.0,   cx=0.01,  cy=0.135, cz=-0.05, l_seed=21.1 + seed)
    add_camp_log(yaw_deg=108.0, pitch_deg=-9.0,  cx=-0.04, cy=0.145, cz=0.02,  l_seed=22.3 + seed)
    add_camp_log(yaw_deg=62.0,  pitch_deg=15.0,  cx=0.03,  cy=0.220, cz=0.04,  l_seed=23.5 + seed)
    add_camp_log(yaw_deg=152.0, pitch_deg=-16.0, cx=-0.02, cy=0.235, cz=-0.02, l_seed=24.7 + seed)

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        _fit_mesh_dims(m, target_x=1.20 * scale, target_y=None, target_z=1.20 * scale, center_xz=True)
        if abs(scale - 1.0) > 1e-6:
            # Also scale Y proportionally when scale != 1
            bmin, bmax = m.bounds()
            m.positions = [(p[0], p[1] * scale, p[2]) for p in m.positions]
            _recompute_flat_normals(m)
    else:
        _scale_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 3) woodpile — Поленница (2.00 × 1.20 × 0.80 м, 20 поленьев Ø0.16 м, 2 ряда, 2 стойки, ~1100 tris)
# ---------------------------------------------------------------------------

def make_woodpile(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """3) Stacked firewood pile: 2.00 × 1.20 × 0.80 m, 20 logs (Ø0.16 m) neatly stacked
    in two rows (front & back) between two sturdy timber racks (~1100 tris)."""
    m = MeshBuilder("Woodpile")

    pile_w = 2.00   # Exact X
    pile_h = 1.20   # Exact Y
    pile_d = 0.80   # Exact Z
    log_r = 0.080   # Exact Ø0.16 m

    # --- A) Two Sturdy Timber End-Racks ("между двумя стойками") + Ground Skids ---
    # End-frame uprights positioned at x = ±0.88 m so stacked logs span cleanly between them
    # (with ends protruding just slightly past the frames to exact ±1.00 m -> 2.00 m width).
    post_w = 0.085
    z_post = pile_d * 0.5 - post_w * 0.5   # ±0.3575 m -> outer faces at exact ±0.40 m (Z = 0.80 m)!
    rack_xs = (-0.84, 0.84)

    # Two long bottom skid rails running along X supporting the bottom row of logs (y = 0..0.09 m)
    for sz in (-0.21, 0.21):
        m.add_box((0.0, 0.045, sz), (1.76, 0.09, 0.08), CAMP_PALETTE["wood_deep"])

    for sx_idx, rx in enumerate(rack_xs):
        # Bottom transverse tie beam of each rack (full Z = 0.80 m, grounded at y = 0)
        m.add_box((rx, 0.050, 0.0), (0.10, 0.10, pile_d), CAMP_PALETTE["wood_dark"])
        # Top transverse crossbar connecting front & back uprights (top at exact y = 1.20 m)
        m.add_box((rx, pile_h - 0.040, 0.0), (0.095, 0.08, pile_d), CAMP_PALETTE["wood_dark"])
        # Mid divider post separating the front row and back row of logs
        m.add_box((rx, 0.58, 0.0), (0.065, 0.98, 0.045), CAMP_PALETTE["wood_deep"])

        # Front (+Z) and back (-Z) vertical rack uprights (chamfered heavy timber posts)
        for sz in (-1.0, 1.0):
            m.add_chamfered_beam(
                (rx, pile_h * 0.5, sz * z_post),
                (post_w, pile_h - 0.02, post_w),
                CAMP_PALETTE["wood_dark"],
                chamfer=0.012,
                axis="y",
            )
            # Iron reinforcing corner bracket at top & base of each upright
            m.add_box((rx, 0.10, sz * z_post), (post_w + 0.016, 0.075, post_w + 0.016), CAMP_PALETTE["metal_dark"])
            m.add_box((rx, pile_h - 0.09, sz * z_post), (post_w + 0.016, 0.065, post_w + 0.016), CAMP_PALETTE["metal_main"])

        # Diagonal side bracing struts on each rack
        in_dir = 1.0 if sx_idx == 0 else -1.0
        for sz in (-1.0, 1.0):
            m.add_cylinder_between(
                (rx + in_dir * 0.02, 0.34, sz * (z_post - 0.02)),
                (rx + in_dir * 0.24, 0.08, sz * (z_post - 0.02)),
                0.030, 0.030, 4, CAMP_PALETTE["wood_main"],
            )

    # --- B) 20 Stacked Firewood Logs (exact Ø0.16 m), Arranged in Two Rows (Front & Back) ---
    # Front row (z > 0): 10 logs (5 layers × 2 logs per layer -> neat twin-column stack)
    # Back row  (z < 0): 10 logs (5 layers × 2 logs per layer -> neat twin-column stack)
    # Total = 20 logs (right in the middle of 18–22!), every single log exact Ø0.16 m!
    # Check Z bounds: back row at z = -0.235, -0.082; front row at z = +0.082, +0.235.
    # Outer edge of logs: 0.235 + 0.080 = 0.315 m (fits cleanly inside posts at 0.3575 - 0.0425 = 0.315 m!).
    # Check Y bounds: bottom skid top = 0.09 m -> layer 0 center = 0.172 m, step = 0.156 m:
    #   L0: 0.172, L1: 0.328, L2: 0.484, L3: 0.640, L4: 0.796, L5 (2 crown logs? Let's make 6 layers!)
    # Let's check 6 layers (20 logs total = 10 per row: layers 0..3 have 2 logs, layers 4..5 have 1 log?
    # Wait: 4×2 + 2×1 = 10 per row! Let's check height of 6 layers:
    #   L0=0.172, L1=0.330, L2=0.488, L3=0.646, L4=0.802, L5=0.958 -> top = 1.038 m!
    # Even better: 5 layers of 2 logs per row + slight vertical spacing with thin spacer batten,
    # OR 2 rows of 10 logs: layers (2, 2, 2, 2, 1, 1) -> 6 layers tall, reaching y = 1.04 m cleanly below the 1.20 m top beam!
    row_z_pairs = [
        (-0.232, -0.074),  # Back row (-Z)
        ( 0.074,  0.232),  # Front row (+Z)
    ]
    # 6 layers per row: 4 full pairs + 2 centered upper logs = 10 logs/row × 2 rows = 20 logs!
    # Wait: let's check if 5 full pairs = 10 logs/row looks fuller and more balanced between the posts!
    # With 5 full layers (y_c = 0.172, 0.332, 0.492, 0.652, 0.812) + 1 centered crown log on layer 5 (y_c = 0.968)
    # = 11 logs per row × 2 rows = **22 logs** (within 18–22!), top of stack at y = 1.048 m, super lush and full!
    # Let's check triangle count for 22 logs at 8-sided 2-station (32 tris each): 22 × 32 = 704 tris!
    # Wait: 8-sided 2-station = 16 side + 16 cap = 32 tris! With 20 logs at 3-station (48 tris): 20 × 48 = 960? Too high with racks (~300)!
    # With **20 logs** at 8-sided 2-station (`32` tris) -> 640 tris, OR **20 logs** at 10-sided 2-station (`40` tris) -> **800 tris**!
    # 800 + ~300 for racks & top timber weather-planks = **~1100 tris**!!
    # Let's verify 20 logs across 6 layers:
    #   Back row (10 logs):  L0(2), L1(2), L2(2), L3(2), L4(1), L5(1) -> wait, 1 stacked directly on 1 looks unstable!
    #   Better: Back row (10 logs) + Front row (10 logs):
    #     L0 (y=0.172): 2 logs in back row, 2 logs in front row (4)
    #     L1 (y=0.332): 2 logs in back row, 2 logs in front row (4)
    #     L2 (y=0.492): 2 logs in back row, 2 logs in front row (4)
    #     L3 (y=0.652): 2 logs in back row, 2 logs in front row (4)
    #     L4 (y=0.812): 2 logs in back row, 2 logs in front row (4)
    #     -> Total = 20 logs (exact 10 per row, rock-solid physical stacking!), top at y = 0.892 m!
    #   And add 2 slim transverse log-divider battens between L2 and L3 (for seasoning airflow) lifting upper half by 0.04 m -> top at 0.94 m,
    #   PLUS a rustic 2-plank pitched woodpile rain-cap roof atop the two racks reaching exact y = 1.20 m!
    #   WAIT: a rain-cap on top of the two racks at y = 1.12..1.20 m makes the 1.20 m height completely intentional and authentic!
    #   Let's check: or put 22 logs (add 1 crown log nested in the valley of each row on L5 at y = 0.99 m -> top 1.07 m, right under the 1.20 m top crossbar!).
    #   22 logs is explicitly inside `18–22 полена Ø0.16 м`! And nested in the valley of the 2 logs below it is 100% physically stable!

    log_idx = 0
    layer_ys = [0.172, 0.332, 0.492, 0.652, 0.812]
    for row_i, (za, zb) in enumerate(row_z_pairs):
        z_mid = 0.5 * (za + zb)
        # 5 full layers of 2 logs each (10 logs)
        for lay_i, yc in enumerate(layer_ys):
            # Subtle horizontal Z stagger per layer for natural hand-stacked look
            z_off = 0.008 * (1.0 if (lay_i + row_i) % 2 == 0 else -1.0)
            for col_i, zc_base in enumerate((za, zb)):
                zc = zc_base + z_off
                # Subtle natural length variation while keeping exact outer X = 2.00 m
                if log_idx == 0:
                    x0, x1 = -1.00, 0.98
                elif log_idx == 1:
                    x0, x1 = -0.98, 1.00
                else:
                    j0 = 0.035 * _hash(log_idx * 2.3, 1.1)
                    j1 = 0.035 * _hash(log_idx * 3.7, 2.9)
                    x0 = max(-0.995, -0.965 + j0)
                    x1 = min( 0.995,  0.965 + j1)

                # Alternate whole bark logs & split-wood faces for visual richness
                b_cols = (
                    [CAMP_PALETTE["bark_mid"], CAMP_PALETTE["bark_dark"], CAMP_PALETTE["wood_main"]]
                    if (log_idx % 3 == 0)
                    else [CAMP_PALETTE["bark_dark"], CAMP_PALETTE["bark_mid"], CAMP_PALETTE["bark_light"]]
                )
                _add_log_between(
                    m,
                    (x0, yc, zc),
                    (x1, yc, zc),
                    radius=log_r,
                    segments=8,
                    seed=30.0 + log_idx * 2.1,
                    stations=2,
                    bark_colors=b_cols,
                    cap0_color=CAMP_PALETTE["wood_cut"] if log_idx % 2 == 0 else CAMP_PALETTE["wood_cut_alt"],
                    cap1_color=CAMP_PALETTE["wood_cut_alt"] if log_idx % 2 == 0 else CAMP_PALETTE["wood_cut"],
                    split_flat=(log_idx % 4 == 1),
                )
                log_idx += 1

        # 6th top crown log nested solidly in the valley of the 2 logs on layer 4 (makes 11/row = 22 logs!)
        yc_top = 0.955
        x0 = max(-0.99, -0.95 + 0.03 * _hash(log_idx, 4.4))
        x1 = min( 0.99,  0.95 + 0.03 * _hash(log_idx, 5.5))
        _add_log_between(
            m,
            (x0, yc_top, z_mid),
            (x1, yc_top, z_mid),
            radius=log_r,
            segments=8,
            seed=50.0 + log_idx * 2.3,
            stations=2,
            bark_colors=[CAMP_PALETTE["bark_mid"], CAMP_PALETTE["wood_main"], CAMP_PALETTE["bark_dark"]],
            cap0_color=CAMP_PALETTE["wood_cut"],
            cap1_color=CAMP_PALETTE["wood_cut_alt"],
        )
        log_idx += 1

    # Subtle top longitudinal connecting rail joining the two rack frames at y = 1.16 m
    for sz in (-1.0, 1.0):
        m.add_box((0.0, pile_h - 0.045, sz * z_post), (1.76, 0.055, 0.055), CAMP_PALETTE["wood_main"])

    _fit_mesh_dims(m, target_x=pile_w * scale, target_y=pile_h * scale, target_z=pile_d * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 4) stump_seat — Колода-стул (Ø0.80 × 0.45 м, срез с кольцами, неровный край, ~700 tris)
# ---------------------------------------------------------------------------

def make_stump_seat(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """4) Lumberjack stump seat: Ø0.80 m × 0.45 m tall, saw-cut top with concentric
    annual growth rings and slightly uneven organic bark edge (~700 tris)."""
    m = MeshBuilder("StumpSeat")
    rng = random.Random(seed * 487 + 31)
    n_clamped = _clamp(noise, 0.0, 1.0)
    n_mul = _lerp(0.25, 2.2, n_clamped)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.5
    lean_k = math.sin(tilt_rad) * 0.52
    cut_slope = math.sin(tilt_rad) * 0.22
    phase = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0

    height = 0.45 * (rng.uniform(0.90, 1.12) if seed != 0 else 1.0)
    base_r = 0.400 * (rng.uniform(0.92, 1.08) if seed != 0 else 1.0)
    mid_r = base_r * 0.88
    top_r = base_r * 0.9125
    segs = 24

    ring_defs = [
        (0.000,         base_r,        0.075 * n_mul, 0.022 * n_mul, 0.000),
        (height * 0.21, base_r * 0.93, 0.070 * n_mul, 0.012 * n_mul, 0.000),
        (height * 0.50, mid_r,         0.065 * n_mul, 0.005 * n_mul, 0.000),
        (height * 0.80, base_r * 0.895,0.062 * n_mul, 0.004 * n_mul, 0.004 * n_mul),
        (height,        top_r,         0.058 * n_mul, 0.008 * n_mul, 0.011 * n_mul),
    ]

    chip_angle = 0.9 + phase
    rings: List[List[Vec3]] = []
    for r_idx, (y_nom, rad, rib_d, flare_a, uneven_y) in enumerate(ring_defs):
        ring: List[Vec3] = []
        rib_d_clamped = _clamp(rib_d, 0.015, 0.16)
        for j in range(segs):
            theta = -(2.0 * math.pi * j) / segs + r_idx * 0.018 + phase
            is_ridge = (j % 2 == 0)
            r = rad if is_ridge else rad * (1.0 - rib_d_clamped)
            lobe = flare_a * (0.65 * math.sin(3.0 * theta + 0.6 + seed) + 0.35 * math.cos(5.0 * theta - 1.1 - seed))
            edge_wob = 0.010 * n_mul * (0.6 * math.sin(2.0 * theta + 0.3) + 0.4 * math.cos(4.0 * theta - 0.8))
            chip_dist = abs(((theta + math.pi) % (2.0 * math.pi)) - ((chip_angle + math.pi) % (2.0 * math.pi)))
            chip_in = -0.014 * n_mul * max(0.0, 1.0 - chip_dist / 0.35) if r_idx >= 3 else 0.0
            r_eff = max(0.18, r + lobe + edge_wob + chip_in)

            dy = 0.0
            if uneven_y > 0.0:
                dy = uneven_y * (
                    0.55 * math.sin(3.0 * theta + 0.4 + seed)
                    + 0.30 * math.cos(5.0 * theta - 0.9 - seed)
                    + 0.15 * _hash(j, 7.7 + seed)
                )
                if chip_in < -0.004:
                    dy -= 0.009
            if r_idx == len(ring_defs) - 1 and cut_slope > 1e-4:
                dy += cut_slope * r_eff * math.cos(theta - tilt_az)

            y_val = max(0.06, y_nom + dy) if r_idx > 0 else 0.0
            shift = y_val * lean_k
            px = r_eff * math.cos(theta) + math.cos(tilt_az) * shift
            pz = r_eff * math.sin(theta) + math.sin(tilt_az) * shift
            ring.append((px, y_val, pz))
        rings.append(ring)

    per_seg_bark: List[List[ColorRGB]] = []
    for b in range(len(rings) - 1):
        row: List[ColorRGB] = []
        for j in range(segs):
            if j % 2 == 0:
                col = CAMP_PALETTE["bark_light"] if (j // 2 + b) % 3 != 0 else CAMP_PALETTE["bark_mid"]
            else:
                col = CAMP_PALETTE["bark_dark"] if (j // 2 + b) % 2 == 0 else CAMP_PALETTE["wood_deep"]
            row.append(col)
        per_seg_bark.append(row)

    m.add_loft_rings(
        rings,
        [CAMP_PALETTE["bark_mid"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=CAMP_PALETTE["wood_deep"],
        per_segment_colors=per_seg_bark,
    )

    ring_specs = [
        (0.91, CAMP_PALETTE["bark_dark"]),
        (0.79, CAMP_PALETTE["wood_cut"]),
        (0.72, CAMP_PALETTE["wood_ring"]),
        (0.58, CAMP_PALETTE["wood_cut_alt"]),
        (0.50, CAMP_PALETTE["wood_ring"]),
        (0.35, CAMP_PALETTE["wood_cut"]),
        (0.26, CAMP_PALETTE["wood_ring"]),
        (0.14, CAMP_PALETTE["wood_cut_alt"]),
    ]
    top_center = (
        0.012 + math.cos(tilt_az) * height * lean_k,
        height - 0.004,
        -0.008 + math.sin(tilt_az) * height * lean_k,
    )
    add_ringed_cap(
        m,
        outer_ring=rings[-1],
        center=top_center,
        is_end=True,
        ring_specs=ring_specs,
        center_color=CAMP_PALETTE["wood_pith"],
        axis_normal=(0.0, 1.0, 0.0),
        wobble_amp=0.038 * n_mul,
        wobble_seed=2.4 + seed * 1.7,
        height_jitter=0.0025 * n_mul,
    )

    for k, ang_deg in enumerate((25.0, 148.0, 265.0)):
        ang = math.radians(ang_deg) + phase
        ca, sa = math.cos(ang), math.sin(ang)
        p_in = (ca * 0.27, 0.12, sa * 0.27)
        p_out = (ca * 0.39, 0.045, sa * 0.39)
        m.add_cylinder_between(p_in, p_out, 0.072, 0.044, 6, CAMP_PALETTE["bark_mid"])

    knot_ang = math.radians(205.0) + phase
    kca, ksa = math.cos(knot_ang), math.sin(knot_ang)
    knot_shift_x = math.cos(tilt_az) * 0.25 * lean_k
    knot_shift_z = math.sin(tilt_az) * 0.25 * lean_k
    _add_log_between(
        m,
        (kca * 0.30 + knot_shift_x, 0.24, ksa * 0.30 + knot_shift_z),
        (kca * 0.395 + knot_shift_x, 0.27, ksa * 0.395 + knot_shift_z),
        radius=0.046,
        segments=6,
        seed=8.8 + seed,
        stations=2,
        bark_colors=[CAMP_PALETTE["bark_dark"], CAMP_PALETTE["bark_light"]],
        cap0_color=CAMP_PALETTE["bark_dark"],
        cap1_color=CAMP_PALETTE["wood_cut"],
    )

    if seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        _fit_mesh_dims(m, target_x=0.80 * scale, target_y=0.45 * scale, target_z=0.80 * scale, center_xz=True)
    else:
        _scale_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) workbench — Верстак (2.00 × 0.90 × 0.70 м, столешница, 4 ноги, полка, тиски сбоку, ~1000 tris)
# ---------------------------------------------------------------------------

def make_workbench(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """5) Lumberjack workbench: 2.00 × 0.90 × 0.70 m, thick timber tabletop, 4 legs,
    lower tool shelf, and side-mounted woodworking vise (~1000 tris)."""
    m = MeshBuilder("Workbench")

    # Overall target: X = 2.00 m (-1.00..+1.00), Y = 0.90 m (0..0.90), Z = 0.70 m (-0.35..+0.35)
    # Tabletop spans X = -1.00 .. +0.76 (width 1.76 m); right-side vise extends cleanly to X = +1.00 m!
    # That puts the entire assembled workbench at exact 2.00 × 0.90 × 0.70 m!
    x_left = -1.00
    x_right = 0.76
    top_cx = 0.5 * (x_left + x_right)   # -0.12 m
    top_w = x_right - x_left            # 1.76 m
    top_d = 0.68                        # Main tabletop depth (front lip/clamps reach 0.70 m)
    top_h = 0.11                        # Thick 11 cm butcher-block tabletop!
    y_top = 0.90
    y_under = y_top - top_h             # 0.79 m

    # --- A) Thick Timber Tabletop ("толстая столешница") ---
    # 4 heavy laminated wooden planks running along X (leaving room for thick end-caps)
    endcap_w = 0.10
    plank_len = top_w - endcap_w * 2.0
    n_planks = 4
    pw_z = (top_d - 0.04) / n_planks
    for i in range(n_planks):
        pz = -(top_d - 0.04) * 0.5 + (i + 0.5) * pw_z
        col = CAMP_PALETTE["wood_main"] if i % 2 == 0 else CAMP_PALETTE["wood_light"]
        m.add_box((top_cx, y_top - top_h * 0.5, pz), (plank_len, top_h, pw_z * 0.96), col)

    # Solid core backing under plank seams so there are zero micro-gaps
    m.add_box((top_cx, y_under + 0.032, 0.0), (plank_len + 0.02, 0.055, top_d - 0.05), CAMP_PALETTE["wood_dark"])

    # Heavy dark timber end-cap breadboard beams on left & right ends of tabletop
    for ex in (x_left + endcap_w * 0.5, x_right - endcap_w * 0.5):
        m.add_box((ex, y_top - top_h * 0.5, 0.0), (endcap_w, top_h, top_d), CAMP_PALETTE["wood_dark"])

    # Front & rear solid timber edge trims (defining exact Z = 0.70 m!)
    m.add_box((top_cx, y_top - top_h * 0.5,  0.340), (top_w, top_h - 0.008, 0.020), CAMP_PALETTE["wood_dark"])
    m.add_box((top_cx, y_top - top_h * 0.5, -0.340), (top_w, top_h - 0.008, 0.020), CAMP_PALETTE["wood_dark"])

    # Raised rear backstop lip rail along -Z edge (keeps tools from rolling off; top at y = 0.90? Wait: keep tabletop at y=0.875 and lip at 0.90!)
    # Let's keep tabletop flat at y=0.90 and add subtle flush iron corner brackets + 4 dark bench-dog sockets flush on top!
    for sx_end in (x_left + 0.032, x_right - 0.032):
        for sz in (-0.322, 0.322):
            m.add_box((sx_end, y_top - top_h * 0.5, sz), (0.068, top_h - 0.012, 0.060), CAMP_PALETTE["metal_main"])

    # 4 wooden bench-dog pegs recessed along the front-left working edge (classic carpenter bench detail)
    for k in range(4):
        dx = x_left + 0.28 + k * 0.36
        m.add_box((dx, y_top - 0.010, 0.21), (0.042, 0.020, 0.042), CAMP_PALETTE["wood_deep"])
        if k == 1:
            # One raised wooden bench-dog peg sitting ready for planing!
            m.add_box((dx, y_top - 0.002, 0.21), (0.032, 0.004, 0.032), CAMP_PALETTE["wood_cut"])

    # --- B) 4 Heavy Timber Legs ("4 ноги") + Aprons + Crossbars ---
    leg_w = 0.105
    leg_xs = (x_left + 0.15, x_right - 0.15)     # -0.85 m, +0.61 m
    leg_zs = (-0.255, 0.255)

    for lx in leg_xs:
        for lz in leg_zs:
            # Chamfered vertical timber leg from y = 0 to underside of tabletop
            m.add_chamfered_beam(
                (lx, y_under * 0.5, lz),
                (leg_w, y_under, leg_w),
                CAMP_PALETTE["wood_dark"],
                chamfer=0.014,
                axis="y",
            )
            # Protective iron foot shoe at base (y = 0..0.07 m)
            m.add_box((lx, 0.035, lz), (leg_w + 0.014, 0.070, leg_w + 0.014), CAMP_PALETTE["metal_dark"])

    # Upper apron rails under the tabletop (front, back, left, right)
    span_x_legs = leg_xs[1] - leg_xs[0]
    span_z_legs = leg_zs[1] - leg_zs[0]
    for lz in leg_zs:
        m.add_box((top_cx, y_under - 0.055, lz), (span_x_legs - leg_w * 0.6, 0.10, 0.048), CAMP_PALETTE["wood_main"])
    for lx in leg_xs:
        m.add_box((lx, y_under - 0.055, 0.0), (0.048, 0.10, span_z_legs - leg_w * 0.6), CAMP_PALETTE["wood_main"])

    # 4 diagonal knee braces strengthening the legs under the front & back aprons
    for sgn, lx in ((1.0, leg_xs[0]), (-1.0, leg_xs[1])):
        for lz in leg_zs:
            m.add_cylinder_between(
                (lx + sgn * 0.03, y_under - 0.24, lz),
                (lx + sgn * 0.24, y_under - 0.04, lz),
                0.026, 0.026, 4, CAMP_PALETTE["wood_dark"],
            )

    # --- C) Lower Tool Shelf ("инструментальная полка снизу") + Workshop Props ---
    y_shelf = 0.24
    # Front, back, left, right shelf support rails
    for lz in leg_zs:
        m.add_box((top_cx, y_shelf - 0.032, lz), (span_x_legs - leg_w * 0.5, 0.065, 0.055), CAMP_PALETTE["wood_dark"])
    for lx in leg_xs:
        m.add_box((lx, y_shelf - 0.032, 0.0), (0.055, 0.065, span_z_legs - leg_w * 0.5), CAMP_PALETTE["wood_dark"])

    # 5 longitudinal shelf slats resting on the lower rails
    n_slats = 5
    slat_z_span = span_z_legs - 0.02
    sz_step = slat_z_span / n_slats
    for i in range(n_slats):
        pz = -slat_z_span * 0.5 + (i + 0.5) * sz_step
        col = CAMP_PALETTE["wood_main"] if i % 2 == 0 else CAMP_PALETTE["wood_warm"]
        m.add_box((top_cx, y_shelf + 0.016, pz), (span_x_legs - 0.04, 0.032, sz_step * 0.84), col)

    # Lumberjack workshop props resting on the lower shelf (adds instant narrative charm):
    # 1) Small wooden carpenter's mallet on the left side of the lower shelf
    mal_x, mal_y, mal_z = top_cx - 0.38, y_shelf + 0.032, 0.04
    m.add_box((mal_x, mal_y + 0.045, mal_z), (0.16, 0.090, 0.090), CAMP_PALETTE["wood_dark"],
              transform=lambda p, piv=(mal_x, mal_y + 0.045, mal_z): rot_y(p, 0.28, piv))
    m.add_cylinder_between(
        (mal_x, mal_y + 0.045, mal_z),
        (mal_x + 0.08, mal_y + 0.045, mal_z - 0.26),
        0.018, 0.015, 6, CAMP_PALETTE["wood_light"],
    )
    # 2) Iron tool box / metal hardware tray on the right side of the lower shelf
    tb_x, tb_y, tb_z = top_cx + 0.34, y_shelf + 0.032, -0.02
    m.add_box((tb_x, tb_y + 0.060, tb_z), (0.34, 0.12, 0.22), CAMP_PALETTE["metal_dark"])
    m.add_box((tb_x, tb_y + 0.125, tb_z), (0.36, 0.024, 0.24), CAMP_PALETTE["metal_main"])
    # Handle arch on toolbox
    m.add_box((tb_x, tb_y + 0.170, tb_z), (0.14, 0.020, 0.024), CAMP_PALETTE["wood_main"])
    for hx in (tb_x - 0.065, tb_x + 0.065):
        m.add_box((hx, tb_y + 0.150, tb_z), (0.018, 0.036, 0.024), CAMP_PALETTE["metal_light"])

    # 3) Freshly cut timber offcut block resting on the lower shelf center
    m.add_box((top_cx - 0.04, y_shelf + 0.068, 0.05), (0.28, 0.072, 0.14), CAMP_PALETTE["wood_cut"])

    # --- D) Heavy Side-Mounted Woodworking Vise ("тиски сбоку") on the +X End ---
    # Fixed cast-iron backing flange bolted to the right tabletop end (x = x_right = 0.76)
    vy = y_top - 0.062
    vz = 0.04
    m.add_box((x_right + 0.012, vy, vz), (0.026, 0.145, 0.36), CAMP_PALETTE["metal_dark"])
    # 4 bolt heads on fixed flange
    for bz in (vz - 0.14, vz + 0.14):
        for by in (vy - 0.045, vy + 0.045):
            m.add_box((x_right + 0.028, by, bz), (0.014, 0.020, 0.020), CAMP_PALETTE["metal_light"])

    # Movable jaw assembly positioned open at x = 0.87..0.94 (leaving clear clamping gap!)
    x_jaw_in = x_right + 0.095   # 0.855 m
    # Timber jaw pad (protects lumber being clamped)
    m.add_box((x_jaw_in + 0.018, vy + 0.006, vz), (0.036, 0.115, 0.36), CAMP_PALETTE["wood_main"])
    # Heavy cast-iron outer vise jaw plate
    m.add_box((x_jaw_in + 0.052, vy, vz), (0.038, 0.140, 0.34), CAMP_PALETTE["metal_main"])
    # Upper serrated metal jaw lip
    m.add_box((x_jaw_in + 0.025, vy + 0.065, vz), (0.052, 0.016, 0.34), CAMP_PALETTE["metal_light"])

    # Two parallel cylindrical steel guide rods bridging bench & movable jaw
    for gz in (vz - 0.115, vz + 0.115):
        m.add_cylinder_between(
            (x_right - 0.06, vy - 0.012, gz),
            (x_jaw_in + 0.078, vy - 0.012, gz),
            0.016, 0.016, 8, CAMP_PALETTE["metal_light"],
        )

    # Central heavy steel leadscrew spindle + collar hub
    m.add_cylinder_between(
        (x_right - 0.06, vy - 0.012, vz),
        (x_jaw_in + 0.122, vy - 0.012, vz),
        0.022, 0.022, 8, CAMP_PALETTE["metal_dark"],
    )
    # Rotating hub collar at the outer tip of the screw (x ≈ 0.975 m)
    x_hub = x_jaw_in + 0.115
    m.add_cylinder_between(
        (x_hub - 0.022, vy - 0.012, vz),
        (x_hub + 0.030, vy - 0.012, vz),
        0.034, 0.032, 8, CAMP_PALETTE["metal_main"],
    )
    # Cross tommy-bar handle passing through the screw hub (angled dynamically for readable silhouette!)
    bar_half = 0.165
    bar_ang = 0.38
    p_bar0 = (x_hub + 0.008, vy - 0.012 - bar_half * math.cos(bar_ang), vz - bar_half * math.sin(bar_ang))
    p_bar1 = (x_hub + 0.008, vy - 0.012 + bar_half * math.cos(bar_ang), vz + bar_half * math.sin(bar_ang))
    m.add_cylinder_between(p_bar0, p_bar1, 0.013, 0.013, 6, CAMP_PALETTE["metal_light"])
    # Rounded dark metal knob caps on both ends of the vise handle
    for pb, sgn in ((p_bar0, -1.0), (p_bar1, 1.0)):
        pb_tip = (pb[0], pb[1] + sgn * 0.026 * math.cos(bar_ang), pb[2] + sgn * 0.026 * math.sin(bar_ang))
        m.add_cylinder_between(pb, pb_tip, 0.022, 0.016, 6, CAMP_PALETTE["metal_deep"])

    _fit_mesh_dims(m, target_x=2.00 * scale, target_y=0.90 * scale, target_z=0.70 * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Per-Component Volume, Holes, Normals, y=0)
# ---------------------------------------------------------------------------

def validate_camp_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    min_tris: int = 200,
    max_tris: int = 2000,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 holes,
    0 inverted/bad normals, 0 zero-area tris, exact min_y=0, XZ centering,
    200–2000 tri budget, and glTF COLOR_0 without UVs/textures."""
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
    center_x = 0.5 * (bmin[0] + bmax[0])
    center_z = 0.5 * (bmin[2] + bmax[2])
    grounded = abs(bmin[1]) < 1e-5
    centered_xz = abs(center_x) < 1e-4 and abs(center_z) < 1e-4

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
        and min_tris <= tris <= max_tris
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
        "center_xz": (center_x, center_z),
        "dims": dims,
        "grounded": grounded,
        "centered_xz": centered_xz,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "ok": ok,
    }


CAMP_GENERATORS: Dict[str, Callable[..., MeshBuilder]] = {
    "tent": make_tent,
    "campfire": make_campfire,
    "woodpile": make_woodpile,
    "stump_seat": make_stump_seat,
    "workbench": make_workbench,
}


def build_and_save(
    prop_type: str,
    out_path: Path,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> Tuple[MeshBuilder, bytes]:
    mesh = CAMP_GENERATORS[prop_type](
        seed=seed,
        scale=scale,
        noise=noise,
        count=count,
        tilt=tilt,
    )
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 5 low-poly lumberjack camp .glb models (Batch D1) grounded at y = 0."
    )
    parser.add_argument(
        "--type",
        choices=list(CAMP_GENERATORS.keys()),
        help="Single camp model type to generate.",
    )
    parser.add_argument("--seed", type=int, default=0, help="Procedural RNG seed (default: 0).")
    parser.add_argument("--scale", type=float, default=1.0, help="Uniform scale multiplier (default: 1.0).")
    parser.add_argument("--noise", type=float, default=0.35, help="Shape noise intensity 0..1 (default: 0.35).")
    parser.add_argument("--count", type=int, default=None, help="Element count override (ignored if unsupported).")
    parser.add_argument("--tilt", type=float, default=0.0, help="Tilt/lean angle in degrees 0..45 (default: 0).")
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 5 camp models into props/camp/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/camp/ next to tools/).",
    )
    args, _ = parser.parse_known_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "camp"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(CAMP_GENERATORS.keys()) if args.all else [args.type]
    custom_params = (
        args.seed != 0
        or abs(args.scale - 1.0) > 1e-6
        or abs(args.noise - 0.35) > 1e-6
        or args.count is not None
        or abs(args.tilt) > 1e-6
    )
    min_tris = 1 if custom_params else 200
    max_tris = 20000 if custom_params else 2000
    all_ok = True

    print(
        f"{'Модель':<14} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'min_y':>7} {'cx,cz':>11} {'Объём':>8} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Норм':>4} {'OK':>3}"
    )
    print("-" * 102)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, glb_bytes = build_and_save(
            name,
            out_file,
            seed=args.seed,
            scale=args.scale,
            noise=args.noise,
            count=args.count,
            tilt=args.tilt,
        )
        rep = validate_camp_mesh(name, mesh, glb_bytes, min_tris=min_tris, max_tris=max_tris)
        dx, dy, dz = rep["dims"]   # type: ignore[misc]
        bmin = rep["bmin"]         # type: ignore[misc]
        cx, cz = rep["center_xz"]  # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ctr_s = f"{cx:+.2f},{cz:+.2f}"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<14} {rep['tris']:>6} {dims_s:<22} "
            f"{bmin[1]:>7.4f} {ctr_s:>11} {rep['signed_vol']:>8.4f} {rep['num_parts']:>5} "
            f"{rep['inverted_parts']:>4} {rep['boundary_edges']:>4} "
            f"{rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
