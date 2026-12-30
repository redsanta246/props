#!/usr/bin/env python3
"""Procedural low-poly fantasy forest accent props generator (Batch F2).

Generates 16 watertight, flat-shaded .glb models (6 types x 2-3 silhouette-distinct
variants) with COLOR_0 vertex colors (no textures, no UVs, no emission) in meters,
Y up, facing +Z, min_y = 0.0, centered in X/Z, all saved in props/nature/:

  1) cave_burrow_01..02      (2.2-2.8 x 1.4-1.9 x 1.8-2.4 m, ~1300 tris)
  2) glow_flora_01..03       (0.5-0.9 x 0.6-1.1 x 0.5-0.9 m, ~600 tris)
  3) berry_bush_01..03       (1.2-1.7 x 1.0-1.4 x 1.2-1.7 m, ~1200 tris)
  4) reeds_01..03            (0.7-1.1 x 1.3-1.9 x 0.7-1.1 m, ~700 tris)
  5) stepping_stones_01..03  (2.2-3.0 x 0.12-0.20 x 2.2-3.0 m, ~800 tris)
  6) mushroom_ring_01..02    (D 1.8-2.4 m, H 0.30-0.45 m, ~900 tris)

CLI supports both variant names (--type cave_burrow_01, etc.) and base type names
(--type cave_burrow, etc.) plus --seed, --scale, --noise, --count, --tilt, --out, --all.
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
from make_nature import (  # noqa: E402
    _clamp,
    _clip_rock_radius,
    _hash,
    _lerp,
    _recompute_flat_normals,
    _trig_noise3,
    add_sculpted_geodesic,
    scale_mesh_to_dims,
    scale_mesh_uniform,
)
from make_nature2 import (  # noqa: E402
    _add_almond_leaf_16,
    _add_closed_4ring_blade,
)
from make_tree import (  # noqa: E402
    add_swept_tube,
)

# ---------------------------------------------------------------------------
# Batch F2 Palette (sRGB hex -> linear RGB for glTF COLOR_0, NO emission)
# Stone: #7A7A72 | Moss: #4E6B3A | Earth: #6B5A42
# Grass: #5C8A47 / #6E9B55 | Berries: #C8553D / #8E3A5C
# Glow: #7FE3C0 / #A8F0D8 | Mushrooms: #B98BD6 / #E8C15A | Reeds: #8A7A4A
# ---------------------------------------------------------------------------

F2_PALETTE: Dict[str, ColorRGB] = {
    # Stone (#7A7A72)
    "stone_hi": hex_to_linear("#8D8D85"),
    "stone_main": hex_to_linear("#7A7A72"),
    "stone_mid": hex_to_linear("#6A6B63"),
    "stone_dark": hex_to_linear("#585A52"),
    "stone_deep": hex_to_linear("#454741"),
    # Moss (#4E6B3A)
    "moss_deep": hex_to_linear("#39512A"),
    "moss_main": hex_to_linear("#4E6B3A"),
    "moss_light": hex_to_linear("#5B7D43"),
    # Earth (#6B5A42)
    "earth_deep": hex_to_linear("#473B2B"),
    "earth_dark": hex_to_linear("#594A36"),
    "earth_main": hex_to_linear("#6B5A42"),
    "earth_light": hex_to_linear("#7E6B50"),
    "earth_hi": hex_to_linear("#8F7B5E"),
    # Cave niche dark interior (closed recess, very dark earthy shadow)
    "niche_rim": hex_to_linear("#362B20"),
    "niche_mid": hex_to_linear("#231B14"),
    "niche_deep": hex_to_linear("#14100C"),
    # Roots / woody bark (for cave_burrow roots & berry_bush stems)
    "bark_deep": hex_to_linear("#38271A"),
    "bark_dark": hex_to_linear("#4B3625"),
    "bark_main": hex_to_linear("#5C4430"),
    "bark_light": hex_to_linear("#6F543D"),
    # Grass (#5C8A47 / #6E9B55)
    "grass_deep": hex_to_linear("#446A34"),
    "grass_main": hex_to_linear("#5C8A47"),
    "grass_light": hex_to_linear("#6E9B55"),
    "grass_hi": hex_to_linear("#80AE65"),
    # Foliage (bush canopy harmonized with moss & grass)
    "foliage_deep": hex_to_linear("#365229"),
    "foliage_dark": hex_to_linear("#4E6B3A"),
    "foliage_mid": hex_to_linear("#567E42"),
    "foliage_light": hex_to_linear("#5C8A47"),
    "foliage_hi": hex_to_linear("#6E9B55"),
    # Berries (#C8553D / #8E3A5C)
    "berry_red_dark": hex_to_linear("#A63F2B"),
    "berry_red": hex_to_linear("#C8553D"),
    "berry_red_hi": hex_to_linear("#DE6C53"),
    "berry_plum_dark": hex_to_linear("#6F2A47"),
    "berry_plum": hex_to_linear("#8E3A5C"),
    "berry_plum_hi": hex_to_linear("#AA4E74"),
    # Glow flora (#7FE3C0 / #A8F0D8) — pure bright vertex colors, no emissive material
    "glow_deep": hex_to_linear("#57B898"),
    "glow_main": hex_to_linear("#7FE3C0"),
    "glow_hi": hex_to_linear("#A8F0D8"),
    "glow_core": hex_to_linear("#C9F8E8"),
    # Mushrooms (#B98BD6 / #E8C15A)
    "mush_lav_dark": hex_to_linear("#9668B4"),
    "mush_lav": hex_to_linear("#B98BD6"),
    "mush_lav_hi": hex_to_linear("#CFA8E8"),
    "mush_lav_gill": hex_to_linear("#D7C7E3"),
    "mush_gold_dark": hex_to_linear("#C49D3D"),
    "mush_gold": hex_to_linear("#E8C15A"),
    "mush_gold_hi": hex_to_linear("#F5D882"),
    "mush_gold_gill": hex_to_linear("#E6D7AD"),
    "mush_stem_base": hex_to_linear("#C8BCA4"),
    "mush_stem": hex_to_linear("#E4D9C2"),
    "mush_stem_hi": hex_to_linear("#F1E9D6"),
    # Reeds (#8A7A4A) + cattail brown
    "reed_base": hex_to_linear("#586B3A"),
    "reed_dark": hex_to_linear("#72643C"),
    "reed_main": hex_to_linear("#8A7A4A"),
    "reed_light": hex_to_linear("#A08F5B"),
    "cattail_dark": hex_to_linear("#432B1A"),
    "cattail_main": hex_to_linear("#593A24"),
    "cattail_hi": hex_to_linear("#6E4A30"),
}


# ---------------------------------------------------------------------------
# Shared Geometry Helpers
# ---------------------------------------------------------------------------

def _xform_ypr(p: Vec3, yaw: float, pitch: float, roll: float) -> Vec3:
    q = rot_z(p, roll)
    q = rot_x(q, pitch)
    q = rot_y(q, yaw)
    return q


def _apply_tilt_mesh(m: MeshBuilder, tilt_deg: float, seed: int) -> None:
    """Apply subtle global tilt around base when user adjusts panel tilt slider."""
    t_clamped = _clamp(tilt_deg, 0.0, 45.0)
    if t_clamped < 1e-4:
        return
    rad = math.radians(t_clamped * 0.55)
    az = (seed * 1.6180339) % (2.0 * math.pi)
    c_az, s_az = math.cos(az), math.sin(az)
    new_pos: List[Vec3] = []
    for p in m.positions:
        x1 = p[0] * c_az + p[2] * s_az
        z1 = -p[0] * s_az + p[2] * c_az
        p_rot = rot_z((x1, p[1], z1), -rad)
        x2 = p_rot[0] * c_az - p_rot[2] * s_az
        z2 = p_rot[0] * s_az + p_rot[2] * c_az
        new_pos.append((x2, p_rot[1], z2))
    m.positions = new_pos
    m.ground_to_zero(center_xz=True)
    _recompute_flat_normals(m)


def _add_star_cap(
    m: MeshBuilder,
    ring: Sequence[Vec3],
    center: Vec3,
    is_top: bool,
    color: ColorRGB,
) -> None:
    """Triangulate a star-shaped closed ring around center with guaranteed outward winding."""
    pts = list(ring) if is_top else list(reversed(ring))
    n = len(pts)
    for j in range(n):
        m.add_tri(center, pts[j], pts[(j + 1) % n], color)


def _add_moss_pillow(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float = 0.0,
    pitch: float = 0.0,
    roll: float = 0.0,
    seed: float = 1.0,
    freq: int = 2,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a watertight low-poly moss cushion (#4E6B3A)."""
    rx, ry, rz = radii

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.9, d[1] * 1.7, d[2] * 1.9), seed=seed)
        bump = 1.0 + 0.14 * n1
        lx = d[0] * rx * bump
        lz = d[2] * rz * bump
        ly = d[1] * ry * (0.42 if d[1] < 0.0 else bump)
        w = v_add(center, _xform_ypr((lx, ly, lz), yaw, pitch, roll))
        if w[1] < clamp_min_y:
            w = (w[0], clamp_min_y, w[2])
        return w

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        jit = _hash(ti * 2.1, seed + 5.7)
        if fn[1] > 0.50:
            return F2_PALETTE["grass_main"] if jit > 0.30 else F2_PALETTE["moss_light"]
        if fn[1] > 0.02:
            return F2_PALETTE["moss_main"] if jit > -0.15 else F2_PALETTE["moss_deep"]
        return F2_PALETTE["moss_deep"]

    add_sculpted_geodesic(m, "ico", freq, deform, color_fn)


def _add_faceted_stone(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float,
    pitch: float,
    roll: float,
    seed: float,
    base: str = "pentakis",
    freq: int = 1,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a watertight angular low-poly stone (#7A7A72)."""
    rng = random.Random(int(round(seed * 1000)) + 23)
    planes: List[Tuple[Vec3, float]] = [((0.0, -1.0, 0.0), 0.72)]
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(9):
        t = (i + 0.5) / 9.0
        y = _lerp(-0.4, 0.95, t)
        r_xy = math.sqrt(max(0.0, 1.0 - y * y))
        ang = i * golden + rng.uniform(-0.35, 0.35)
        n = v_norm((r_xy * math.cos(ang), y, r_xy * math.sin(ang)))
        planes.append((n, rng.uniform(0.72, 1.00)))
    rx, ry, rz = radii

    def deform(d: Vec3) -> Vec3:
        rc = _clip_rock_radius(d, planes, smoothness=0.055)
        nv = _trig_noise3((d[0] * 1.5, d[1] * 1.5, d[2] * 1.5), seed=seed)
        re = max(0.38, rc * (1.0 + 0.10 * nv))
        w = v_add(center, _xform_ypr((d[0] * re * rx, d[1] * re * ry, d[2] * re * rz), yaw, pitch, roll))
        if w[1] < clamp_min_y:
            w = (w[0], clamp_min_y, w[2])
        return w

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        jit = _hash(ti * 1.7, seed + 2.1)
        val = fn[1] * 0.65 + 0.15 * jit
        if val > 0.42:
            return F2_PALETTE["stone_hi"] if jit > 0.25 else F2_PALETTE["stone_main"]
        if val > 0.05:
            return F2_PALETTE["stone_main"] if jit > -0.1 else F2_PALETTE["stone_mid"]
        return F2_PALETTE["stone_dark"] if val > -0.28 else F2_PALETTE["stone_deep"]

    add_sculpted_geodesic(m, base, freq, deform, color_fn)


def _add_grass_blade_simple(
    m: MeshBuilder,
    base: Vec3,
    yaw: float,
    height: float,
    reach: float,
    half_w: float,
    sway: float,
    is_light: bool,
    twist_deg: float = 10.0,
    droop_tip: bool = False,
) -> None:
    """Add one watertight 4-ring grass blade (22 tris) grounded at base."""
    ca, sa = math.cos(yaw), math.sin(yaw)
    tx, tz = -sa, ca
    bx, by, bz = base
    p0 = (bx, by, bz)
    p1 = (bx + reach * 0.28 * ca + sway * 0.3 * tx, by + height * 0.48, bz + reach * 0.28 * sa + sway * 0.3 * tz)
    p2 = (bx + reach * 0.68 * ca + sway * 0.8 * tx, by + height * (0.86 if droop_tip else 0.84), bz + reach * 0.68 * sa + sway * 0.8 * tz)
    p3 = (bx + reach * ca + sway * tx, by + height * (0.76 if droop_tip else 0.98), bz + reach * sa + sway * tz)

    c_main = F2_PALETTE["grass_light"] if is_light else F2_PALETTE["grass_main"]
    c_shad = F2_PALETTE["grass_main"] if is_light else F2_PALETTE["grass_deep"]
    c_tip = F2_PALETTE["grass_hi"] if is_light else F2_PALETTE["grass_light"]

    _add_closed_4ring_blade(
        m,
        spine=[p0, p1, p2, p3],
        half_widths=[half_w * 0.88, half_w * 1.00, half_w * 0.54],
        half_thicks=[0.008, 0.006, 0.004],
        yaw_hint=yaw,
        band_top_colors=[c_shad, c_main],
        band_bot_colors=[F2_PALETTE["grass_deep"], c_shad],
        tip_top_color=c_tip,
        tip_bot_color=c_main,
        base_color=F2_PALETTE["grass_deep"],
        twist_rad=math.radians(twist_deg),
        cup_amount=0.12,
        clamp_min_y=0.0,
    )


# ---------------------------------------------------------------------------
# 1) cave_burrow — Нора под корнями (2 variants: 2.2-2.8 x 1.4-1.9 x 1.8-2.4 m, ~1300 tris)
# ---------------------------------------------------------------------------

def _add_burrow_niche(
    m: MeshBuilder,
    mouth_center: Vec3,
    outward_dir: Vec3,
    r_horiz: float,
    r_vert: float,
    collar_thick: float,
    depth: float,
    segs: int,
    seed: float,
) -> None:
    """Build a watertight dark oval dungeon entrance niche (recessed cavity, NOT an open hole).

    Stations sweep: buried rear skirt -> raised earthen rim -> bevel into dark oval ->
    deep dark recessed throat -> dark oval rear wall cap. Zero boundary edges, positive volume.
    """
    fwd = v_norm(outward_dir)
    up_ref = (0.0, 1.0, 0.0) if abs(fwd[1]) < 0.92 else (1.0, 0.0, 0.0)
    u_vec = v_norm(v_cross(up_ref, fwd))
    v_vec = v_norm(v_cross(fwd, u_vec))

    stations = [
        (-depth - 0.14, r_horiz + collar_thick * 1.10, r_vert + collar_thick * 1.08),
        ( 0.06,         r_horiz + collar_thick * 0.95, r_vert + collar_thick * 0.92),
        ( 0.08,         r_horiz * 0.98,                r_vert * 0.96),
        (-depth * 0.55, r_horiz * 0.84,                r_vert * 0.84),
        (-depth,        r_horiz * 0.64,                r_vert * 0.64),
    ]

    rings: List[List[Vec3]] = []
    for s_idx, (s_fwd, rx, ry) in enumerate(stations):
        ring: List[Vec3] = []
        for j in range(segs):
            th = (2.0 * math.pi * j) / segs
            wob = 1.0 + (0.07 if s_idx <= 1 else 0.03) * _hash(j * 2.1 + s_idx * 3.7, seed)
            ca, sa = math.cos(th), math.sin(th)
            # Flat-bottomed arched oval entrance (dungeon doorway silhouette)
            y_mul = 0.62 if sa < 0.0 else 1.08
            pt = v_add(
                mouth_center,
                v_add(
                    v_scale(fwd, s_fwd),
                    v_add(v_scale(u_vec, rx * ca * wob), v_scale(v_vec, ry * sa * y_mul * wob)),
                ),
            )
            if pt[1] < 0.0:
                pt = (pt[0], 0.0, pt[2])
            ring.append(pt)
        rings.append(ring)

    per_seg = [
        [F2_PALETTE["earth_main"] if j % 2 == 0 else F2_PALETTE["earth_dark"] for j in range(segs)],
        [F2_PALETTE["niche_rim"] if j % 2 == 0 else F2_PALETTE["earth_deep"] for j in range(segs)],
        [F2_PALETTE["niche_mid"] if j % 2 == 0 else F2_PALETTE["niche_deep"] for j in range(segs)],
        [F2_PALETTE["niche_deep"]] * segs,
    ]
    m.add_loft_rings(
        rings,
        [F2_PALETTE["earth_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=F2_PALETTE["earth_deep"],
        cap_end_color=F2_PALETTE["niche_deep"],
        per_segment_colors=per_seg,
    )


def make_cave_burrow(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Earthen burrow mound with 3-5 arching roots over closed dark oval dungeon entrance(s).

    Variant 1: Single grand dungeon entrance under 4 gnarled root arches (2.42 x 1.82 x 2.28 m)
    Variant 2: Twin side-by-side burrow entrances under 5 arching roots (2.74 x 1.54 x 1.92 m)
    """
    m = MeshBuilder(f"CaveBurrow_{variant:02d}")
    rng = random.Random(seed * 503 + variant * 89 + 17)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        target_dims = (2.42, 1.82, 2.28)
        rx_m, ry_m, rz_m = 1.18, 1.54, 1.06
        # Single grand central dungeon entrance facing +Z
        niches = [
            ((0.0, 0.56, 0.86), (0.0, 0.06, 1.0), 0.44, 0.54, 0.14, 0.52, 12),
        ]
        # 4 thick arching roots over the entrance + 1 back anchor root
        root_arches = [
            # (spine_pts, radii)
            (
                [(-0.08, 1.48, -0.52), (-0.12, 1.66, 0.18), (-0.34, 1.44, 0.82), (-0.72, 0.94, 1.04), (-0.98, 0.34, 0.96), (-1.12, 0.02, 0.82)],
                [0.14, 0.13, 0.12, 0.105, 0.085, 0.055],
            ),
            (
                [(0.12, 1.46, -0.44), (0.18, 1.64, 0.24), (0.42, 1.40, 0.84), (0.76, 0.88, 1.02), (0.98, 0.30, 0.90), (1.10, 0.02, 0.72)],
                [0.135, 0.125, 0.115, 0.10, 0.082, 0.052],
            ),
            (
                [(-0.48, 1.24, -0.18), (-0.28, 1.52, 0.52), (0.16, 1.38, 0.98), (0.62, 0.92, 1.08), (0.86, 0.36, 1.04), (0.94, 0.02, 0.98)],
                [0.11, 0.105, 0.095, 0.085, 0.070, 0.045],
            ),
            (
                [(0.52, 1.22, -0.22), (0.24, 1.46, 0.48), (-0.26, 1.34, 0.96), (-0.64, 0.84, 1.08), (-0.84, 0.28, 1.04), (-0.90, 0.02, 0.98)],
                [0.105, 0.10, 0.092, 0.082, 0.068, 0.045],
            ),
        ]
        clods = [
            ((-0.94, 0.36, -0.32), (0.42, 0.42, 0.44)),
            (( 0.96, 0.34, -0.28), (0.40, 0.40, 0.42)),
            (( 0.04, 0.46, -0.82), (0.54, 0.48, 0.38)),
        ]
        moss_specs = [
            ((-0.34, 1.38, -0.16), (0.52, 0.22, 0.46),  0.22,  0.14,  0.12),
            (( 0.44, 1.28, -0.24), (0.48, 0.20, 0.44), -0.34,  0.10, -0.14),
            (( 0.02, 1.46,  0.34), (0.44, 0.18, 0.36),  0.10, -0.12,  0.04),
        ]
        stone_specs = [
            ((-0.74, 0.18,  0.88), (0.28, 0.22, 0.24),  0.35, 0.06,  0.08),
            (( 0.78, 0.16,  0.84), (0.26, 0.20, 0.22), -0.45, 0.04, -0.10),
            ((-0.98, 0.20,  0.32), (0.28, 0.24, 0.26),  0.80, 0.08,  0.06),
        ]
        grass_anchors = [
            ((-0.62, 0.0, 1.02),  0.55),
            ((-0.56, 0.0, 1.06),  1.15),
            (( 0.64, 0.0, 0.98), -0.60),
            (( 0.58, 0.0, 1.04), -1.10),
        ]
    else:
        # Variant 2: Twin burrow entrances side-by-side under 5 arching roots!
        target_dims = (2.74, 1.54, 1.92)
        rx_m, ry_m, rz_m = 1.36, 1.32, 0.92
        niches = [
            ((-0.52, 0.44, 0.72), (-0.10, 0.06, 0.99), 0.34, 0.42, 0.12, 0.46, 10),
            (( 0.50, 0.40, 0.70), ( 0.12, 0.06, 0.99), 0.30, 0.38, 0.12, 0.44, 10),
        ]
        root_arches = [
            # Central dividing root plunging cleanly between the two entrances!
            (
                [(0.02, 1.24, -0.42), (0.00, 1.38, 0.16), (-0.02, 1.18, 0.68), (0.02, 0.68, 0.88), (0.04, 0.22, 0.90), (0.02, 0.02, 0.86)],
                [0.135, 0.125, 0.115, 0.10, 0.085, 0.060],
            ),
            # Left outer arch over left entrance
            (
                [(-0.22, 1.26, -0.32), (-0.42, 1.36, 0.28), (-0.76, 1.12, 0.74), (-1.04, 0.64, 0.84), (-1.18, 0.22, 0.78), (-1.24, 0.02, 0.68)],
                [0.125, 0.118, 0.105, 0.092, 0.075, 0.048],
            ),
            # Right outer arch over right entrance
            (
                [(0.26, 1.22, -0.34), (0.48, 1.32, 0.24), (0.80, 1.08, 0.70), (1.06, 0.60, 0.80), (1.20, 0.20, 0.72), (1.26, 0.02, 0.60)],
                [0.120, 0.112, 0.102, 0.088, 0.072, 0.046],
            ),
            # Diagonal crossover arch framing left doorway
            (
                [(0.12, 1.18, -0.10), (-0.28, 1.28, 0.56), (-0.68, 1.04, 0.84), (-0.92, 0.52, 0.88), (-1.00, 0.02, 0.82)],
                [0.10, 0.095, 0.086, 0.072, 0.045],
            ),
            # Diagonal crossover arch framing right doorway
            (
                [(-0.14, 1.16, -0.12), (0.28, 1.24, 0.54), (0.66, 0.98, 0.82), (0.88, 0.48, 0.84), (0.96, 0.02, 0.78)],
                [0.098, 0.092, 0.084, 0.070, 0.044],
            ),
        ]
        clods = [
            ((-1.10, 0.30, -0.22), (0.38, 0.34, 0.40)),
            (( 1.12, 0.28, -0.20), (0.38, 0.34, 0.38)),
        ]
        moss_specs = [
            ((-0.56, 1.14, -0.14), (0.50, 0.19, 0.42),  0.18, 0.12,  0.10),
            (( 0.54, 1.10, -0.18), (0.48, 0.18, 0.40), -0.24, 0.10, -0.12),
            (( 0.00, 1.26,  0.16), (0.46, 0.18, 0.34),  0.05, -0.08, 0.02),
        ]
        stone_specs = [
            ((-1.04, 0.15,  0.74), (0.25, 0.19, 0.22),  0.30, 0.04,  0.08),
            (( 1.02, 0.14,  0.72), (0.24, 0.18, 0.20), -0.40, 0.04, -0.08),
            (( 0.00, 0.12,  0.86), (0.20, 0.16, 0.18),  0.15, 0.06,  0.04),
        ]
        grass_anchors = [
            ((-0.90, 0.0, 0.86),  0.50),
            ((-0.14, 0.0, 0.90),  1.45),
            (( 0.16, 0.0, 0.88), -1.45),
            (( 0.88, 0.0, 0.82), -0.55),
        ]

    # 1) Main Earthen Hill Mound (pentakis freq=2 -> 240 tris) indented deeply behind each niche
    def mound_deform(d: Vec3) -> Vec3:
        if d[1] <= -0.18:
            rb = math.hypot(d[0], d[2])
            s = (1.0 / max(1.0, rb)) if rb > 1e-5 else 1.0
            return (d[0] * rx_m * 0.96 * s, 0.0, d[2] * rz_m * 0.96 * s)
        h_t = _clamp((d[1] + 0.18) / 1.18, 0.0, 1.0)
        r_prof = (1.0 - h_t ** 1.38) ** 0.56
        n1 = _trig_noise3((d[0] * 2.4, h_t * 2.8, d[2] * 2.4), seed=seed * 2.3 + variant * 13.7)
        lump = 1.0 + (0.08 + 0.10 * n_clamped) * n1
        hl = math.hypot(d[0], d[2])
        ux, uz = (d[0] / hl, d[2] / hl) if hl > 1e-5 else (0.0, 0.0)
        px = ux * rx_m * r_prof * lump
        pz = uz * rz_m * r_prof * lump
        py = ry_m * (h_t ** 0.86) * (1.0 + 0.05 * n1)
        # Slightly flatter back-to-front earthen shoulder
        if pz < 0.0:
            pz *= 1.04
        # Indent mound deeply behind each cave niche so dark cavity is never occluded
        for mctr, mdir, rh, rv, _, ndepth, _ in niches:
            dv = v_sub((px, py, pz), mctr)
            # Elliptical distance in entrance plane + depth check
            dx_e = dv[0] / max(0.1, rh * 1.35)
            dy_e = dv[1] / max(0.1, rv * 1.35)
            ed2 = dx_e * dx_e + dy_e * dy_e
            if ed2 < 1.0 and dv[2] > -ndepth * 1.35:
                push = ((1.0 - math.sqrt(ed2)) ** 1.15) * (ndepth * 1.18)
                px -= mdir[0] * push
                py = max(0.0, py - mdir[1] * push)
                pz -= mdir[2] * push
        return (px, max(0.0, py), pz)

    def mound_color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        jit = _hash(ti * 1.7, seed + variant * 6.3)
        h_t = _clamp(fc[1] / max(0.1, ry_m), 0.0, 1.0)
        if fn[1] > 0.68 and h_t > 0.60 and jit > -0.15:
            return F2_PALETTE["moss_main"]
        val = fn[1] * 0.45 + h_t * 0.30 + 0.18 * jit
        if val > 0.56:
            return F2_PALETTE["earth_hi"]
        if val > 0.30:
            return F2_PALETTE["earth_light"]
        if val > 0.06:
            return F2_PALETTE["earth_main"]
        if val > -0.18:
            return F2_PALETTE["earth_dark"]
        return F2_PALETTE["earth_deep"]

    add_sculpted_geodesic(m, "pentakis", 2, mound_deform, mound_color)

    # 2) Flanking earth clods (ico freq=1 = 20 tris each)
    for k, (cctr, crad) in enumerate(clods):
        add_sculpted_geodesic(
            m,
            "ico",
            1,
            lambda d, c=cctr, r=crad, sd=seed * 2.1 + k * 4.7 + variant * 11.0: (
                c[0] + d[0] * r[0] * (1.0 + 0.14 * _trig_noise3(d, sd)),
                max(0.0, c[1] + d[1] * r[1] * (1.0 + 0.14 * _trig_noise3(d, sd + 2.0))),
                c[2] + d[2] * r[2] * (1.0 + 0.14 * _trig_noise3(d, sd + 4.0)),
            ),
            lambda fc, fn, ti, k0=k: (
                F2_PALETTE["earth_light"] if fn[1] > 0.48 else (
                    F2_PALETTE["earth_main"] if (fn[1] > 0.0 or (ti + k0) % 2 == 0) else F2_PALETTE["earth_dark"]
                )
            ),
        )

    # 3) Closed dark oval cave niche entrance(s)
    for k, (mctr, mdir, rh, rv, cthick, ndepth, nsegs) in enumerate(niches):
        _add_burrow_niche(
            m,
            mouth_center=mctr,
            outward_dir=mdir,
            r_horiz=rh,
            r_vert=rv,
            collar_thick=cthick,
            depth=ndepth,
            segs=nsegs,
            seed=seed * 3.1 + k * 7.3 + variant * 17.0,
        )

    # 4) 3-5 Gnarled arching roots over the entrance(s)
    n_roots = len(root_arches) if count is None else int(_clamp(count, 3, 6))
    for k in range(n_roots):
        if k < len(root_arches):
            pts, rads = root_arches[k]
        else:
            side = -1.0 if k % 2 == 0 else 1.0
            pts = [
                (side * 0.15, ry_m * 0.90, -0.35),
                (side * 0.55, ry_m * 0.92, 0.35),
                (side * 0.92, ry_m * 0.48, 0.80),
                (side * 1.08, 0.02, 0.72),
            ]
            rads = [0.11, 0.095, 0.075, 0.045]
        if seed != 0:
            pts = [
                (
                    p[0] + rng.uniform(-0.04, 0.04) * n_clamped,
                    max(0.02, p[1] + rng.uniform(-0.04, 0.04) * n_clamped),
                    p[2] + rng.uniform(-0.04, 0.04) * n_clamped,
                )
                for p in pts
            ]
        segs_r = 6
        r_cols = [
            [F2_PALETTE["bark_light"] if (j + b) % 2 == 0 else F2_PALETTE["bark_dark"] for j in range(segs_r)]
            for b in range(len(pts) - 1)
        ]
        add_swept_tube(
            m,
            pts,
            rads,
            segments=segs_r,
            per_segment_colors=r_cols,
            cap_start=True,
            cap_end=True,
            cap_start_color=F2_PALETTE["bark_deep"],
            cap_end_color=F2_PALETTE["bark_deep"],
            clamp_min_y=0.0,
        )

    # 5) Moss cushions draped on the earthen crown
    for k, (mctr, mrad, myaw, mpitch, mroll) in enumerate(moss_specs):
        _add_moss_pillow(
            m, mctr, mrad, yaw=myaw, pitch=mpitch, roll=mroll,
            seed=seed * 2.7 + k * 5.3 + variant * 19.0, freq=2, clamp_min_y=0.0,
        )

    # 6) Flanking threshold stones
    for k, (sctr, srad, syaw, spitch, sroll) in enumerate(stone_specs):
        _add_faceted_stone(
            m, sctr, srad, yaw=syaw, pitch=spitch, roll=sroll,
            seed=seed * 3.3 + k * 6.1 + variant * 23.0, base="pentakis", freq=1, clamp_min_y=0.0,
        )

    # 7) Small grass accents by the entrance
    for k, (gpos, gyaw) in enumerate(grass_anchors):
        _add_grass_blade_simple(
            m, base=gpos, yaw=gyaw, height=0.26 + 0.05 * (k % 2), reach=0.14,
            half_w=0.026, sway=0.02 * (1 if k % 2 == 0 else -1), is_light=(k % 2 == 0),
        )

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 2) glow_flora — Светящиеся растения (3 variants: 0.5-0.9 x 0.6-1.1 x 0.5-0.9 m, ~600 tris)
# ---------------------------------------------------------------------------

def _add_glow_bud(
    m: MeshBuilder,
    base_pos: Vec3,
    axis_dir: Vec3,
    length: float,
    radius: float,
    segs: int = 6,
    hanging: bool = False,
) -> None:
    """Add a watertight luminous teardrop flower bud (#7FE3C0 / #A8F0D8) with a green calyx cup.

    Pure vertex-colored glow (no emissive material).
    """
    fwd = v_norm(axis_dir)
    up_ref = (0.0, 1.0, 0.0) if abs(fwd[1]) < 0.92 else (1.0, 0.0, 0.0)
    u_vec = v_norm(v_cross(up_ref, fwd))
    v_vec = v_norm(v_cross(fwd, u_vec))

    # Profile along bud axis: (s_frac, r_frac)
    profile = [
        (0.00, 0.24),  # sepal socket
        (0.18, 0.58),  # calyx lip
        (0.46, 1.00),  # glowing belly
        (0.76, 0.72),  # upper lantern taper
        (0.94, 0.28),  # bright glowing crown
    ]
    rings: List[List[Vec3]] = []
    for k, (sf, rf) in enumerate(profile):
        ring: List[Vec3] = []
        for j in range(segs):
            th = (2.0 * math.pi * j) / segs + (0.18 if k % 2 == 1 else 0.0)
            # Subtle floral petal fluting
            flute = 1.0 + (0.10 if k in (2, 3) else 0.04) * (1.0 if j % 2 == 0 else -1.0)
            r_here = radius * rf * flute
            pt = v_add(
                base_pos,
                v_add(
                    v_scale(fwd, length * sf),
                    v_add(v_scale(u_vec, r_here * math.cos(th)), v_scale(v_vec, r_here * math.sin(th))),
                ),
            )
            ring.append(pt)
        rings.append(ring)

    per_seg = [
        [F2_PALETTE["moss_main"] if j % 2 == 0 else F2_PALETTE["grass_main"] for j in range(segs)],
        [F2_PALETTE["glow_deep"] if j % 2 == 0 else F2_PALETTE["glow_main"] for j in range(segs)],
        [F2_PALETTE["glow_main"] if j % 2 == 0 else F2_PALETTE["glow_hi"] for j in range(segs)],
        [F2_PALETTE["glow_hi"] if j % 2 == 0 else F2_PALETTE["glow_core"] for j in range(segs)],
    ]
    m.add_loft_rings(
        rings,
        [F2_PALETTE["glow_main"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=F2_PALETTE["moss_deep"],
        per_segment_colors=per_seg,
    )
    # Pointed glowing tip apex
    tip = v_add(base_pos, v_scale(fwd, length * 1.04))
    last = rings[-1]
    for j in range(segs):
        jn = (j + 1) % segs
        col = F2_PALETTE["glow_core"] if j % 2 == 0 else F2_PALETTE["glow_hi"]
        m.add_tri(last[j], last[jn], tip, col)


def make_glow_flora(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Glowing forest flora: thin curved stems with 3-6 luminous mint/aqua buds + 2-3 basal leaves (~600 tris).

    Variant 1: Solitary tall graceful plant with 3 buds & 3 basal leaves (0.56 x 1.06 x 0.54 m)
    Variant 2: Low bushy cluster with 6 buds & 3 spreading basal leaves (0.86 x 0.64 x 0.84 m)
    Variant 3: Wind-swept leaning weeping lantern plant with 4 hanging buds & 3 basal leaves (0.74 x 0.84 x 0.66 m)
    """
    m = MeshBuilder(f"GlowFlora_{variant:02d}")
    rng = random.Random(seed * 541 + variant * 97 + 23)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        # Solitary tall graceful specimen: 1 tall central stalk with 3 high lantern buds + 1 low bud = 4 buds
        target_dims = (0.56, 1.06, 0.54)
        base_r = 0.085
        stems = [
            # (spine_pts, rads, bud_dir, bud_len, bud_rad, bud_segs)
            (
                [(0.0, 0.02, 0.0), (0.03, 0.34, 0.02), (-0.02, 0.68, 0.04), (0.04, 0.88, 0.06)],
                [0.022, 0.017, 0.013, 0.010],
                (0.22, 0.94, 0.25), 0.22, 0.085, 8,
            ),
            (
                [(0.01, 0.16, 0.01), (0.10, 0.44, 0.08), (0.18, 0.66, 0.12), (0.21, 0.72, 0.14)],
                [0.015, 0.012, 0.010, 0.008],
                (0.42, 0.86, 0.28), 0.17, 0.066, 7,
            ),
            (
                [(-0.01, 0.20, -0.01), (-0.11, 0.48, -0.08), (-0.19, 0.68, -0.14), (-0.22, 0.75, -0.16)],
                [0.015, 0.012, 0.010, 0.008],
                (-0.38, 0.88, -0.28), 0.16, 0.064, 7,
            ),
            (
                [(0.00, 0.12, 0.02), (-0.04, 0.32, 0.12), (-0.08, 0.50, 0.20)],
                [0.014, 0.011, 0.008],
                (-0.26, 0.82, 0.52), 0.14, 0.056, 7,
            ),
        ]
        leaves = [
            # (yaw, length, half_w, arch_h)
            (0.40,  0.32, 0.095, 0.085),
            (2.55,  0.30, 0.088, 0.080),
            (-1.65, 0.28, 0.085, 0.075),
        ]
    elif variant == 2:
        # Low bushy cluster: 6 radiating stems with 6 glowing buds at varied heights
        target_dims = (0.86, 0.64, 0.84)
        base_r = 0.115
        stems = [
            ([( 0.00, 0.02,  0.00), ( 0.02, 0.26,  0.02), ( 0.05, 0.46,  0.04)], [0.018, 0.013, 0.009], ( 0.16, 0.96,  0.18), 0.16, 0.066, 6),
            ([( 0.03, 0.02,  0.02), ( 0.16, 0.22,  0.12), ( 0.30, 0.36,  0.22)], [0.016, 0.012, 0.008], ( 0.56, 0.72,  0.40), 0.15, 0.060, 6),
            ([(-0.03, 0.02,  0.02), (-0.18, 0.24,  0.14), (-0.32, 0.38,  0.24)], [0.016, 0.012, 0.008], (-0.54, 0.74,  0.40), 0.15, 0.060, 6),
            ([( 0.02, 0.02, -0.03), ( 0.16, 0.20, -0.18), ( 0.28, 0.32, -0.32)], [0.016, 0.012, 0.008], ( 0.46, 0.70, -0.54), 0.14, 0.056, 6),
            ([(-0.03, 0.02, -0.02), (-0.18, 0.22, -0.14), (-0.32, 0.34, -0.26)], [0.016, 0.012, 0.008], (-0.52, 0.72, -0.46), 0.14, 0.056, 6),
            ([( 0.00, 0.02,  0.04), ( 0.02, 0.18,  0.22), ( 0.04, 0.28,  0.36)], [0.015, 0.011, 0.008], ( 0.08, 0.68,  0.72), 0.13, 0.054, 6),
        ]
        leaves = [
            (0.15,  0.38, 0.105, 0.075),
            (2.25,  0.36, 0.100, 0.070),
            (-1.95, 0.37, 0.102, 0.072),
        ]
    else:
        # Variant 3: Leaning/weeping forest lantern arching strongly to +X/+Z with 4 drooping glowing buds
        target_dims = (0.74, 0.84, 0.66)
        base_r = 0.095
        stems = [
            (
                [(-0.14, 0.02, -0.08), (-0.04, 0.38, -0.02), (0.14, 0.70, 0.08), (0.34, 0.80, 0.18), (0.44, 0.72, 0.24)],
                [0.021, 0.017, 0.014, 0.011, 0.009],
                (0.40, -0.84, 0.36), 0.20, 0.078, 7,
            ),
            (
                [(-0.12, 0.02, -0.06), (0.04, 0.32, 0.04), (0.22, 0.56, 0.14), (0.32, 0.54, 0.20)],
                [0.017, 0.014, 0.011, 0.008],
                (0.44, -0.82, 0.36), 0.17, 0.066, 7,
            ),
            (
                [(-0.14, 0.02, -0.06), (-0.06, 0.30, 0.10), (0.06, 0.54, 0.26), (0.14, 0.52, 0.34)],
                [0.016, 0.013, 0.010, 0.008],
                (0.28, -0.84, 0.46), 0.16, 0.064, 6,
            ),
            (
                [(-0.14, 0.02, -0.10), (0.00, 0.28, -0.16), (0.16, 0.46, -0.22), (0.24, 0.42, -0.24)],
                [0.015, 0.012, 0.010, 0.008],
                (0.46, -0.80, -0.38), 0.15, 0.060, 6,
            ),
        ]
        leaves = [
            (0.48,  0.34, 0.095, 0.080),
            (-0.62, 0.31, 0.088, 0.072),
            (2.85,  0.26, 0.082, 0.068),
        ]

    # 1) Small mossy root rosette base (grounded at y = 0)
    m.add_lathe_y(
        [(base_r, 0.00), (base_r * 1.06, 0.025), (base_r * 0.72, 0.058), (base_r * 0.32, 0.075)],
        segments=7,
        band_colors=[F2_PALETTE["earth_dark"], F2_PALETTE["moss_deep"], F2_PALETTE["moss_main"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=F2_PALETTE["earth_deep"],
        cap_top_color=F2_PALETTE["moss_light"],
    )

    # 2) Thin curved stems + glowing buds
    n_buds = len(stems) if count is None else int(_clamp(count, 3, 8))
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    for k in range(n_buds):
        if k < len(stems):
            s_pts, s_rads, b_dir, b_len, b_rad, b_segs = stems[k]
        else:
            ang = rng.uniform(0.0, 2.0 * math.pi)
            h_e = rng.uniform(0.42, 0.72)
            r_e = rng.uniform(0.18, 0.34)
            s_pts = [
                (0.0, 0.02, 0.0),
                (r_e * 0.45 * math.cos(ang), h_e * 0.55, r_e * 0.45 * math.sin(ang)),
                (r_e * math.cos(ang), h_e, r_e * math.sin(ang)),
            ]
            s_rads = [0.015, 0.011, 0.008]
            b_dir = (math.cos(ang) * 0.45, 0.85, math.sin(ang) * 0.45)
            b_len, b_rad, b_segs = 0.14, 0.056, 6

        if seed != 0:
            s_pts = [rot_y(p, yaw_seed) for p in s_pts]
            b_dir = rot_y(b_dir, yaw_seed)

        stem_segs = 5
        stem_cols = [
            [
                F2_PALETTE["grass_main"] if b == len(s_pts) - 2 else (
                    F2_PALETTE["moss_light"] if j % 2 == 0 else F2_PALETTE["moss_main"]
                )
                for j in range(stem_segs)
            ]
            for b in range(len(s_pts) - 1)
        ]
        add_swept_tube(
            m,
            s_pts,
            s_rads,
            segments=stem_segs,
            per_segment_colors=stem_cols,
            cap_start=True,
            cap_end=True,
            cap_start_color=F2_PALETTE["moss_deep"],
            cap_end_color=F2_PALETTE["grass_main"],
            clamp_min_y=0.0,
        )
        _add_glow_bud(
            m,
            base_pos=s_pts[-1],
            axis_dir=b_dir,
            length=b_len,
            radius=b_rad,
            segs=b_segs,
            hanging=(variant == 3),
        )

    # 3) 2-3 Broad curved basal leaves (16 tris each, plus 1 extra mid-rib accent blade)
    base_origin = (-0.12, 0.035, -0.08) if variant == 3 else (0.0, 0.035, 0.0)
    if seed != 0:
        base_origin = rot_y(base_origin, yaw_seed)
    for k, (lyaw, llen, lhw, larch) in enumerate(leaves):
        ang = lyaw + yaw_seed
        fwd = v_norm((math.cos(ang), 0.34, math.sin(ang)))
        up_l = v_norm((-math.cos(ang) * 0.25, 0.96, -math.sin(ang) * 0.25))
        _add_almond_leaf_16(
            m,
            p_base=base_origin,
            dir_fwd=fwd,
            dir_up=up_l,
            length=llen,
            half_width=lhw,
            half_thick=0.011,
            arch_height=larch,
            cup_lift=0.022,
            col_top_a=F2_PALETTE["grass_main"] if k % 2 == 0 else F2_PALETTE["moss_light"],
            col_top_b=F2_PALETTE["grass_light"] if k % 2 == 0 else F2_PALETTE["grass_main"],
            col_bot=F2_PALETTE["moss_deep"],
        )

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 3) berry_bush — Куст с ягодами (3 variants: 1.2-1.7 x 1.0-1.4 x 1.2-1.7 m, ~1200 tris)
# ---------------------------------------------------------------------------

def _add_bush_clump(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    tone: str,
    base: str,
    freq: int,
    seed: float,
    noise_level: float = 0.35,
) -> None:
    """Add a sculpted faceted low-poly foliage clump (same style as bush)."""
    rx, ry, rz = radii
    n_mul = _lerp(0.25, 1.8, _clamp(noise_level, 0.0, 1.0))

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.9, d[1] * 1.9, d[2] * 1.9), seed)
        lobes = 0.08 * n_mul * math.sin(d[0] * 4.2 + seed) * math.cos(d[2] * 4.2 - seed)
        r_mod = max(0.58, 1.0 + 0.13 * n_mul * n1 + lobes)
        sy = ry * (0.82 if d[1] < 0.0 else 1.04)
        px = center[0] + d[0] * rx * r_mod
        py = max(0.05, center[1] + d[1] * sy * max(0.62, 1.0 + 0.09 * n_mul * n1))
        pz = center[2] + d[2] * rz * r_mod
        return (px, py, pz)

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if tone == "dark":
            if fn[1] < -0.25:
                return F2_PALETTE["foliage_deep"]
            if fn[1] > 0.55 and ti % 3 == 0:
                return F2_PALETTE["foliage_mid"]
            return F2_PALETTE["foliage_dark"]
        else:
            if fn[1] < -0.30:
                return F2_PALETTE["foliage_dark"]
            if fn[1] > 0.58:
                return F2_PALETTE["foliage_hi"] if ti % 3 == 0 else F2_PALETTE["foliage_light"]
            return F2_PALETTE["foliage_light"]

    add_sculpted_geodesic(m, base, freq, deform, color_fn)


def _add_berry(
    m: MeshBuilder,
    center: Vec3,
    radius: float,
    palette_kind: str,
    seed: float,
) -> None:
    """Add one watertight faceted berry (ico freq=1 = 20 tris, diam 0.05-0.08 m)."""
    def deform(d: Vec3) -> Vec3:
        wob = 1.0 + 0.06 * _trig_noise3((d[0] * 2.5, d[1] * 2.5, d[2] * 2.5), seed)
        return (
            center[0] + d[0] * radius * wob,
            max(0.04, center[1] + d[1] * radius * 0.96 * wob),
            center[2] + d[2] * radius * wob,
        )

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if palette_kind == "red":
            if fn[1] > 0.48:
                return F2_PALETTE["berry_red_hi"]
            if fn[1] < -0.25:
                return F2_PALETTE["berry_red_dark"]
            return F2_PALETTE["berry_red"]
        else:
            if fn[1] > 0.48:
                return F2_PALETTE["berry_plum_hi"]
            if fn[1] < -0.25:
                return F2_PALETTE["berry_plum_dark"]
            return F2_PALETTE["berry_plum"]

    add_sculpted_geodesic(m, "ico", 1, deform, color_fn)


def make_berry_bush(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Forest bush (same woody + clump base as bush) with 12-20 outer berries (D 0.05-0.08 m, ~1200 tris).

    Variant 1: Broad rounded red-berry bush, 18 berries (1.64 x 1.12 x 1.56 m)
    Variant 2: Twin-lobed dark-plum berry bush, 16 berries (1.42 x 1.02 x 1.66 m)
    Variant 3: Taller narrow upright bush with fewer berries, 12 berries (1.26 x 1.38 x 1.24 m)
    """
    m = MeshBuilder(f"BerryBush_{variant:02d}")
    rng = random.Random(seed * 577 + variant * 101 + 31)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        # Broad rounded lush bush loaded with 18 bright red berries (#C8553D)
        target_dims = (1.64, 1.12, 1.56)
        clumps = [
            # (center, radii, tone, base, freq)
            (( 0.02, 0.72, -0.02), (0.48, 0.40, 0.46), "light", "ico",      3),
            ((-0.04, 0.42,  0.04), (0.56, 0.36, 0.52), "dark",  "ico",      2),
            (( 0.46, 0.40,  0.22), (0.36, 0.32, 0.36), "dark",  "ico",      2),
            ((-0.48, 0.38,  0.18), (0.36, 0.31, 0.35), "dark",  "ico",      2),
            (( 0.16, 0.38, -0.46), (0.38, 0.32, 0.35), "dark",  "ico",      2),
            ((-0.34, 0.40, -0.40), (0.35, 0.32, 0.36), "light", "ico",      2),
            (( 0.04, 0.36,  0.46), (0.40, 0.30, 0.35), "light", "ico",      2),
            (( 0.34, 0.68, -0.20), (0.32, 0.28, 0.32), "light", "ico",      2),
            ((-0.32, 0.66,  0.16), (0.32, 0.28, 0.31), "light", "pentakis", 1),
        ]
        n_berries_def = 18
        berry_kind = "red"
    elif variant == 2:
        # Asymmetric spreading twin-mound bush with 16 dark wine-plum berries (#8E3A5C)
        target_dims = (1.42, 1.02, 1.66)
        clumps = [
            ((-0.14, 0.64,  0.24), (0.42, 0.36, 0.44), "light", "ico",      2),
            (( 0.16, 0.56, -0.28), (0.40, 0.34, 0.42), "light", "ico",      2),
            (( 0.00, 0.38,  0.00), (0.50, 0.34, 0.56), "dark",  "ico",      2),
            (( 0.38, 0.36,  0.24), (0.34, 0.30, 0.36), "dark",  "ico",      2),
            ((-0.40, 0.38, -0.14), (0.34, 0.30, 0.36), "dark",  "ico",      2),
            (( 0.06, 0.34,  0.54), (0.36, 0.28, 0.34), "light", "ico",      2),
            ((-0.08, 0.34, -0.54), (0.36, 0.28, 0.34), "dark",  "ico",      2),
            (( 0.34, 0.62, -0.06), (0.30, 0.26, 0.30), "light", "ico",      2),
            ((-0.34, 0.58,  0.34), (0.30, 0.26, 0.30), "light", "ico",      2),
            ((-0.26, 0.54, -0.38), (0.30, 0.26, 0.30), "dark",  "ico",      2),
        ]
        n_berries_def = 16
        berry_kind = "plum"
    else:
        # Variant 3: Taller upright slender bush with fewer berries (12 berries)
        target_dims = (1.26, 1.38, 1.24)
        clumps = [
            (( 0.00, 0.98,  0.00), (0.38, 0.40, 0.38), "light", "ico",      3),
            (( 0.02, 0.64, -0.02), (0.44, 0.38, 0.44), "dark",  "ico",      2),
            ((-0.02, 0.36,  0.02), (0.42, 0.32, 0.42), "dark",  "ico",      2),
            (( 0.32, 0.48,  0.20), (0.30, 0.32, 0.30), "dark",  "ico",      2),
            ((-0.34, 0.46,  0.16), (0.30, 0.31, 0.29), "light", "ico",      2),
            (( 0.14, 0.46, -0.34), (0.31, 0.31, 0.29), "dark",  "ico",      2),
            ((-0.24, 0.50, -0.28), (0.29, 0.30, 0.30), "light", "ico",      2),
            (( 0.04, 0.44,  0.34), (0.31, 0.30, 0.29), "light", "ico",      2),
            (( 0.24, 0.84, -0.14), (0.28, 0.28, 0.28), "light", "ico",      2),
            ((-0.24, 0.82,  0.16), (0.28, 0.28, 0.28), "light", "ico",      2),
        ]
        n_berries_def = 12
        berry_kind = "red"

    # 1) Grounded woody hub & 4 short diverging stems (resting on y = 0)
    m.add_lathe_y(
        [(0.16, 0.00), (0.125, 0.14), (0.09, 0.28)],
        segments=7,
        band_colors=[F2_PALETTE["bark_deep"], F2_PALETTE["bark_dark"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=F2_PALETTE["bark_deep"],
        cap_top_color=F2_PALETTE["bark_dark"],
    )
    for k in range(4):
        ang = math.radians(k * 90.0 + 32.0 + seed * 23.0 + variant * 17.0)
        p0 = (0.05 * math.cos(ang), 0.10, 0.05 * math.sin(ang))
        p1 = (0.28 * math.cos(ang), 0.44 if variant != 3 else 0.54, 0.28 * math.sin(ang))
        m.add_cylinder_between(p0, p1, 0.048, 0.028, 6, F2_PALETTE["bark_dark"])

    # 2) Sculpted foliage clumps
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    placed_clumps: List[Tuple[Vec3, Vec3]] = []
    for i, (ctr, rad, tone, base_g, freq) in enumerate(clumps):
        c_pos = rot_y(ctr, yaw_seed) if seed != 0 else ctr
        _add_bush_clump(
            m, c_pos, rad, tone=tone, base=base_g, freq=freq,
            seed=1.3 + seed * 2.3 + variant * 11.7 + i * 1.4, noise_level=n_clamped,
        )
        placed_clumps.append((c_pos, rad))

    # 3) 12-20 berries (D 0.05-0.08 m => radius 0.028-0.038 m) placed cleanly on OUTER crown surface!
    n_berries = n_berries_def if count is None else int(_clamp(count, 6, 26))
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for b_idx in range(n_berries):
        # Pick outer clumps and project outward from bush center so berries sit on exterior crown
        clump_idx = (b_idx * 3 + variant) % len(placed_clumps)
        c_pos, c_rad = placed_clumps[clump_idx]
        az = b_idx * golden + variant * 1.1 + seed * 0.7
        elev = _lerp(0.18, 0.86, ((b_idx * 5) % max(1, n_berries)) / max(1, n_berries - 1))
        # Bias direction outward from bush vertical axis so berries never hide inside core
        out_xz = (c_pos[0], 0.0, c_pos[2])
        out_len = v_len(out_xz)
        dir_raw = (math.cos(az) * math.cos(elev), math.sin(elev), math.sin(az) * math.cos(elev))
        if out_len > 0.12:
            out_u = v_norm((c_pos[0], max(0.10, c_pos[1] - 0.35), c_pos[2]))
            d_surf = v_norm(v_add(v_scale(out_u, 0.65), v_scale(dir_raw, 0.55)))
        else:
            d_surf = v_norm((dir_raw[0], max(0.35, dir_raw[1]), dir_raw[2]))

        # Sit right on the sculpted surface (1.03x clump radius) so berries clearly pop out!
        bx = c_pos[0] + d_surf[0] * c_rad[0] * 1.04
        by = max(0.28, c_pos[1] + d_surf[1] * c_rad[1] * 1.04)
        bz = c_pos[2] + d_surf[2] * c_rad[2] * 1.04
        # Diameter 0.055-0.076 m -> radius 0.0275-0.038 m
        b_rad = _lerp(0.028, 0.037, abs(_hash(b_idx * 3.1, seed + variant * 2.7)))
        # Variant 2 mixes mostly plum with occasional red; Variant 3 mixes red with occasional plum
        if variant == 1:
            b_col = "red"
        elif variant == 2:
            b_col = "plum" if b_idx % 5 != 0 else "red"
        else:
            b_col = "red" if b_idx % 3 != 0 else "plum"
        _add_berry(m, (bx, by, bz), b_rad, b_col, seed=b_idx * 4.3 + seed + variant * 7.0)

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 4) reeds — Камыш (3 variants: 0.7-1.1 x 1.3-1.9 x 0.7-1.1 m, ~700 tris)
# ---------------------------------------------------------------------------

def _add_cattail_stalk(
    m: MeshBuilder,
    base_xz: Tuple[float, float],
    yaw: float,
    height: float,
    lean_dist: float,
    wind_shift: Tuple[float, float],
    stalk_r: float,
    head_r: float,
    seed: float,
) -> None:
    """Add a watertight leaning reed stalk with a swollen brown cattail head + top spike (~72 tris)."""
    bx, bz = base_xz
    ca, sa = math.cos(yaw), math.sin(yaw)
    wx, wz = wind_shift

    def pt_at(t: float) -> Vec3:
        arc = t ** 1.45
        sway = 0.025 * math.sin(t * math.pi + seed)
        px = bx + (lean_dist * arc) * ca - sway * sa + wx * arc
        pz = bz + (lean_dist * arc) * sa + sway * ca + wz * arc
        py = height * (t - 0.06 * (t ** 2.6))
        return (px, max(0.0, py), pz)

    # 8 stations along stalk: root -> lower -> mid -> below cattail -> cattail lower -> cattail upper -> neck -> spike tip
    ts = [0.00, 0.30, 0.58, 0.68, 0.71, 0.87, 0.90, 1.00]
    rads = [
        stalk_r * 1.15,
        stalk_r * 1.00,
        stalk_r * 0.88,
        stalk_r * 0.82,
        head_r * 1.00,
        head_r * 0.96,
        stalk_r * 0.52,
        stalk_r * 0.22,
    ]
    pts = [pt_at(t) for t in ts]
    segs = 5
    band_cols: List[List[ColorRGB]] = []
    for b in range(len(ts) - 1):
        if b == 0:
            row = [F2_PALETTE["reed_base"] if j % 2 == 0 else F2_PALETTE["reed_dark"] for j in range(segs)]
        elif b in (1, 2):
            row = [F2_PALETTE["reed_main"] if j % 2 == 0 else F2_PALETTE["reed_dark"] for j in range(segs)]
        elif b == 3:
            row = [F2_PALETTE["cattail_dark"]] * segs
        elif b == 4:
            row = [F2_PALETTE["cattail_main"] if j % 2 == 0 else F2_PALETTE["cattail_hi"] for j in range(segs)]
        elif b == 5:
            row = [F2_PALETTE["cattail_dark"]] * segs
        else:
            row = [F2_PALETTE["reed_light"] if j % 2 == 0 else F2_PALETTE["reed_main"] for j in range(segs)]
        band_cols.append(row)

    add_swept_tube(
        m,
        pts,
        rads,
        segments=segs,
        per_segment_colors=band_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=F2_PALETTE["reed_base"],
        cap_end_color=F2_PALETTE["reed_light"],
        clamp_min_y=0.0,
    )


def make_reeds(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Clump of 12-18 thin leaning reed stalks sprouting from one point, 3-5 with cattail heads (~700 tris).

    Variant 1: Balanced fountain spray, 15 stalks (4 cattails) (0.94 x 1.62 x 0.90 m)
    Variant 2: Tall dense slender sheaf, 18 stalks (5 cattails) (0.76 x 1.86 x 0.74 m)
    Variant 3: Wind-swept low wide clump, 13 stalks (3 cattails) (1.08 x 1.36 x 1.04 m)
    """
    m = MeshBuilder(f"Reeds_{variant:02d}")
    rng = random.Random(seed * 613 + variant * 103 + 37)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        target_dims = (0.94, 1.62, 0.90)
        n_total_def = 15
        n_cattails = 4
        h_range = (1.18, 1.66)
        lean_range = (0.18, 0.44)
        wind_shift = (0.04, 0.02)
        base_spread = 0.055
    elif variant == 2:
        target_dims = (0.76, 1.86, 0.74)
        n_total_def = 18
        n_cattails = 5
        h_range = (1.35, 1.90)
        lean_range = (0.10, 0.33)
        wind_shift = (-0.03, 0.04)
        base_spread = 0.045
    else:
        target_dims = (1.08, 1.36, 1.04)
        n_total_def = 15
        n_cattails = 4
        h_range = (1.02, 1.44)
        lean_range = (0.24, 0.50)
        wind_shift = (0.28, 0.14)
        base_spread = 0.062

    n_total = n_total_def if count is None else int(_clamp(count, 8, 22))
    n_cattails = min(n_cattails, max(2, n_total // 3))
    n_plain = n_total - n_cattails

    # 1) Tiny shared muddy root tuft at origin ("пучком из одной точки")
    m.add_lathe_y(
        [(base_spread * 1.45, 0.00), (base_spread * 1.55, 0.03), (base_spread * 1.05, 0.075)],
        segments=7,
        band_colors=[F2_PALETTE["earth_deep"], F2_PALETTE["moss_deep"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=F2_PALETTE["earth_deep"],
        cap_top_color=F2_PALETTE["earth_dark"],
    )

    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    golden = math.pi * (3.0 - math.sqrt(5.0))

    # 2) 3-5 Cattail stalks (tallest stalks near inner ring leaning gracefully)
    for k in range(n_cattails):
        ang = yaw_seed + (2.0 * math.pi * k) / max(1, n_cattails) + 0.32 * _hash(k, seed + variant * 5.0)
        r0 = base_spread * (0.25 + 0.35 * ((k % 2) * 0.5 + 0.25))
        bx = r0 * math.cos(ang)
        bz = r0 * math.sin(ang)
        h_frac = _lerp(0.76, 1.00, (k / max(1, n_cattails - 1)) if n_cattails > 1 else 0.9)
        h = _lerp(h_range[0], h_range[1], h_frac) * (1.0 + 0.06 * _hash(k * 2.3, seed + variant))
        lean = _lerp(lean_range[0], lean_range[1] * 0.78, (k % 3) / 2.0)
        _add_cattail_stalk(
            m,
            base_xz=(bx, bz),
            yaw=ang,
            height=h,
            lean_dist=lean,
            wind_shift=wind_shift,
            stalk_r=0.0155,
            head_r=0.036,
            seed=seed * 1.9 + k * 3.7 + variant * 13.0,
        )

    # 3) Plain thin leaning reed blades/stalks sprouting from same point (22 tris each)
    for k in range(n_plain):
        ang = yaw_seed + k * golden + 0.24 * _hash(k * 1.7, seed + variant * 7.0)
        r0 = base_spread * _lerp(0.30, 1.00, (k % 4) / 3.0)
        bx = r0 * math.cos(ang)
        bz = r0 * math.sin(ang)
        ca, sa = math.cos(ang), math.sin(ang)
        tx, tz = -sa, ca
        h = _lerp(h_range[0] * 0.78, h_range[1] * 0.96, ((k * 5) % max(1, n_plain)) / max(1, n_plain - 1))
        reach = _lerp(lean_range[0] * 0.95, lean_range[1] * 1.12, (k % 5) / 4.0)
        sway = (0.03 + 0.05 * n_clamped) * _hash(k * 2.9, seed + variant * 3.0)
        wx, wz = wind_shift

        p0 = (bx, 0.00, bz)
        p1 = (bx + reach * 0.26 * ca + sway * 0.3 * tx + wx * 0.22, h * 0.42, bz + reach * 0.26 * sa + sway * 0.3 * tz + wz * 0.22)
        p2 = (bx + reach * 0.66 * ca + sway * 0.8 * tx + wx * 0.62, h * 0.80, bz + reach * 0.66 * sa + sway * 0.8 * tz + wz * 0.62)
        p3 = (bx + reach * ca + sway * tx + wx, h * (0.90 if variant == 3 else 0.96), bz + reach * sa + sway * tz + wz)

        c_low = F2_PALETTE["reed_base"] if k % 2 == 0 else F2_PALETTE["grass_main"]
        c_mid = F2_PALETTE["reed_main"] if k % 3 != 0 else F2_PALETTE["reed_dark"]
        c_tip = F2_PALETTE["reed_light"] if k % 2 == 0 else F2_PALETTE["reed_main"]
        hw = _lerp(0.017, 0.024, abs(_hash(k, variant * 9.0)))

        _add_closed_4ring_blade(
            m,
            spine=[p0, p1, p2, p3],
            half_widths=[hw * 0.90, hw * 1.00, hw * 0.48],
            half_thicks=[0.009, 0.007, 0.005],
            yaw_hint=ang,
            band_top_colors=[c_low, c_mid],
            band_bot_colors=[F2_PALETTE["reed_dark"], c_mid],
            tip_top_color=c_tip,
            tip_bot_color=c_mid,
            base_color=F2_PALETTE["reed_base"],
            twist_rad=math.radians(16.0 * _hash(k * 3.1, seed + variant)),
            cup_amount=0.14,
            clamp_min_y=0.0,
        )

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) stepping_stones — Дорожка из плоских камней (3 variants: 2.2-3.0 x 0.12-0.20 x 2.2-3.0 m, ~800 tris)
# ---------------------------------------------------------------------------

def _add_flat_stepping_slab(
    m: MeshBuilder,
    center_xz: Tuple[float, float],
    rx: float,
    rz: float,
    height: float,
    yaw: float,
    segs: int,
    seed: float,
    mossy_edge: bool = False,
) -> None:
    """Add a watertight flat flagstone slab grounded into the earth (y = 0) with beveled top."""
    cx, cz = center_xz
    ca_y, sa_y = math.cos(yaw), math.sin(yaw)

    # 3 rings: sunken base (y=0) -> mid rim -> beveled top rim -> star cap at slightly domed center
    profile = [
        (1.03, 0.00),
        (1.00, height * 0.62),
        (0.84, height * 0.96),
    ]
    rings: List[List[Vec3]] = []
    for k, (rf, y_val) in enumerate(profile):
        ring: List[Vec3] = []
        for j in range(segs):
            # Clockwise in (X, Z) so loft_rings outward normals face outward!
            th = -(2.0 * math.pi * j) / segs
            wob = 1.0 + 0.13 * math.sin(2.0 * th + seed) + 0.09 * math.cos(3.0 * th - seed * 1.4) + 0.05 * _hash(j, seed)
            lx = rx * rf * wob * math.cos(th)
            lz = rz * rf * wob * math.sin(th)
            wx = cx + lx * ca_y - lz * sa_y
            wz = cz + lx * sa_y + lz * ca_y
            wy = y_val if k == 0 else max(0.01, y_val + 0.008 * _hash(j * 2 + k, seed + 3.0))
            ring.append((wx, wy, wz))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = [
        [
            F2_PALETTE["moss_main"] if (mossy_edge and j % 3 == 0) else (
                F2_PALETTE["stone_dark"] if j % 2 == 0 else F2_PALETTE["stone_deep"]
            )
            for j in range(segs)
        ],
        [
            F2_PALETTE["moss_light"] if (mossy_edge and j % 3 == 0) else (
                F2_PALETTE["stone_mid"] if j % 2 == 0 else F2_PALETTE["stone_main"]
            )
            for j in range(segs)
        ],
    ]
    m.add_loft_rings(
        rings,
        [F2_PALETTE["stone_main"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )
    # Bottom flat star cap (y=0, outward normal -Y) & top gently domed star cap (outward normal +Y)
    _add_star_cap(m, rings[0], (cx, 0.0, cz), is_top=False, color=F2_PALETTE["earth_deep"])
    top_ctr = (cx, height * 1.02, cz)
    top_ring = rings[-1]
    for j in range(segs):
        jn = (j + 1) % segs
        col = F2_PALETTE["stone_hi"] if (j + int(seed)) % 3 == 0 else F2_PALETTE["stone_main"]
        m.add_tri(top_ctr, top_ring[j], top_ring[jn], col)


def make_stepping_stones(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Guiding arc of 5-7 flat sunken flagstones with gaps + 2-3 grass tufts between them (~800 tris).

    Variant 1: Smooth guiding arc of 6 varied slabs + 3 grass tufts (2.62 x 0.16 x 2.48 m)
    Variant 2: Tight curve of 5 broader mossy slabs + 2 lush grass tufts (2.28 x 0.19 x 2.26 m)
    Variant 3: Long sweeping arc of 7 stepping slabs + 3 low grass tufts (2.96 x 0.13 x 2.88 m)
    """
    m = MeshBuilder(f"SteppingStones_{variant:02d}")
    rng = random.Random(seed * 643 + variant * 109 + 41)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        # Neat straight-meandering flagstone path segment aligned cleanly along local Z!
        target_dims = (1.18, 0.12, 3.60)
        n_stones_def = 6
        arc_r = 0.0
        ang_start, ang_end = 0.0, 0.0
        size_pairs = [(0.34, 0.25), (0.29, 0.23), (0.36, 0.26), (0.31, 0.24), (0.35, 0.25), (0.30, 0.23)]
        slab_h = 0.075
        slab_segs = 10
        tuft_gap_indices = [1, 3, 4]
        blades_per_tuft = 6
        grass_h = 0.125
    elif variant == 2:
        target_dims = (2.28, 0.19, 2.26)
        n_stones_def = 5
        arc_r = 1.24
        ang_start, ang_end = math.radians(-145.0), math.radians(25.0)
        size_pairs = [(0.38, 0.32), (0.34, 0.29), (0.41, 0.34), (0.33, 0.28), (0.37, 0.30)]
        slab_h = 0.115
        slab_segs = 12
        tuft_gap_indices = [1, 3]
        blades_per_tuft = 9
        grass_h = 0.195
    else:
        target_dims = (2.96, 0.13, 2.88)
        n_stones_def = 7
        arc_r = 1.72
        ang_start, ang_end = math.radians(-130.0), math.radians(20.0)
        size_pairs = [(0.33, 0.26), (0.27, 0.23), (0.36, 0.28), (0.29, 0.24), (0.34, 0.27), (0.26, 0.22), (0.32, 0.26)]
        slab_h = 0.082
        slab_segs = 10
        tuft_gap_indices = [1, 3, 5]
        blades_per_tuft = 6
        grass_h = 0.135

    n_stones = n_stones_def if count is None else int(_clamp(count, 4, 9))
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0

    # Place stones along the trail with natural stagger & gaps
    stone_centers: List[Tuple[float, float]] = []
    for i in range(n_stones):
        t = i / max(1, n_stones - 1)
        if variant == 1:
            pz = _lerp(-1.52, 1.52, t) + 0.06 * _hash(i * 2.3, seed + 1.0)
            px = (0.17 if i % 2 == 0 else -0.17) + 0.04 * _hash(i * 4.1, seed + 3.0)
            tang_yaw = 0.16 * _hash(i * 3.7, seed + variant)
        else:
            ang = _lerp(ang_start, ang_end, t) + (0.04 * n_clamped * _hash(i, seed + variant * 3.0))
            r_here = arc_r + 0.08 * _hash(i * 2.1, seed + variant * 5.0)
            px = r_here * math.cos(ang)
            pz = r_here * math.sin(ang)
            tang_yaw = ang + math.pi * 0.5 + yaw_seed + 0.28 * _hash(i * 3.7, seed + variant)
        if seed != 0:
            p_rot = rot_y((px, 0.0, pz), yaw_seed)
            px, pz = p_rot[0], p_rot[2]
        stone_centers.append((px, pz))

        rx, rz = size_pairs[i % len(size_pairs)]
        if seed != 0:
            rx *= rng.uniform(0.90, 1.12)
            rz *= rng.uniform(0.90, 1.12)
        h_i = slab_h * (0.88 + 0.24 * abs(_hash(i * 1.9, seed + variant * 7.0)))
        _add_flat_stepping_slab(
            m,
            center_xz=(px, pz),
            rx=rx,
            rz=rz,
            height=h_i,
            yaw=tang_yaw,
            segs=slab_segs,
            seed=seed * 2.3 + i * 5.1 + variant * 11.0,
            mossy_edge=(variant == 2 or i % 2 == 1),
        )

    # 2-3 Grass tufts nestled in the gaps between stones
    for g_idx, gap_i in enumerate(tuft_gap_indices):
        if gap_i >= len(stone_centers):
            continue
        ax, az = stone_centers[gap_i - 1]
        bx, bz = stone_centers[gap_i]
        mx = 0.5 * (ax + bx) + 0.07 * _hash(g_idx * 3.1, seed + variant)
        mz = 0.5 * (az + bz) + 0.07 * _hash(g_idx * 5.3, seed + variant + 2.0)
        for b in range(blades_per_tuft):
            b_yaw = (2.0 * math.pi * b) / blades_per_tuft + g_idx * 0.7 + 0.25 * _hash(b, seed + g_idx)
            r_off = 0.02 + 0.03 * (b % 2)
            bx_b = mx + r_off * math.cos(b_yaw)
            bz_b = mz + r_off * math.sin(b_yaw)
            bh = grass_h * _lerp(0.76, 1.04, (b % 3) / 2.0)
            _add_grass_blade_simple(
                m,
                base=(bx_b, 0.0, bz_b),
                yaw=b_yaw,
                height=bh,
                reach=bh * 0.62,
                half_w=0.022,
                sway=0.018 * (1 if b % 2 == 0 else -1),
                is_light=((b + g_idx) % 2 == 0),
                twist_deg=12.0 * (1 if b % 2 == 0 else -1),
            )

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) mushroom_ring — Грибной круг (2 variants: D 1.8-2.4 m, H 0.30-0.45 m, ~900 tris)
# ---------------------------------------------------------------------------

def _add_ring_mushroom(
    m: MeshBuilder,
    base_pos: Vec3,
    stem_h: float,
    stem_r: float,
    cap_r: float,
    cap_h: float,
    lean_x: float,
    lean_z: float,
    palette_kind: str,
    seed: float,
) -> None:
    """Add one compact watertight fantasy mushroom (~78 tris) in lavender (#B98BD6) or gold (#E8C15A)."""
    # 1) Slender curved stem (5 segs, 2 bands -> 20 + 10 caps = 30 tris)
    s_segs = 5
    s_bands = 2
    s_rings: List[List[Vec3]] = []
    for i in range(s_bands + 1):
        t = i / s_bands
        cx = base_pos[0] + lean_x * (t ** 1.3)
        cz = base_pos[2] + lean_z * (t ** 1.3)
        cy = base_pos[1] + stem_h * t
        r_here = stem_r * (1.14 if i == 0 else (0.90 if i == 1 else 1.02))
        ring = []
        for j in range(s_segs):
            th = -(2.0 * math.pi * j) / s_segs
            ring.append((cx + r_here * math.cos(th), max(0.0, cy), cz + r_here * math.sin(th)))
        s_rings.append(ring)

    s_cols = [
        [F2_PALETTE["mush_stem_base"] if j % 2 == 0 else F2_PALETTE["mush_stem"] for j in range(s_segs)],
        [F2_PALETTE["mush_stem"] if j % 2 == 0 else F2_PALETTE["mush_stem_hi"] for j in range(s_segs)],
    ]
    m.add_loft_rings(
        s_rings,
        [F2_PALETTE["mush_stem"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=F2_PALETTE["mush_stem_base"],
        cap_end_color=F2_PALETTE["mush_stem"],
        per_segment_colors=s_cols,
    )

    # 2) Dome cap with underside gills (6 segs, 3 bands -> 36 + 12 caps = 48 tris)
    c_segs = 6
    cap_cx = base_pos[0] + lean_x
    cap_cz = base_pos[2] + lean_z
    cap_by = base_pos[1] + stem_h * 0.94
    tilt_z = -math.atan2(lean_x, max(0.12, stem_h)) * 0.55
    tilt_x = math.atan2(lean_z, max(0.12, stem_h)) * 0.55

    def cap_xf(lx: float, ly: float, lz: float) -> Vec3:
        p = rot_x(rot_z((lx, ly, lz), tilt_z), tilt_x)
        return (cap_cx + p[0], max(0.02, cap_by + p[1]), cap_cz + p[2])

    profile = [
        (0.28,  0.06),  # inner gill socket
        (1.00, -0.04),  # outer cap rim
        (0.70,  0.58),  # mid dome
        (0.28,  0.94),  # crown ring
    ]
    c_rings: List[List[Vec3]] = []
    for rf, hf in profile:
        ring = []
        for j in range(c_segs):
            th = -(2.0 * math.pi * j) / c_segs
            wob = 1.0 + 0.06 * math.sin(3.0 * th + seed)
            rl = cap_r * rf * wob
            yl = cap_h * hf
            ring.append(cap_xf(rl * math.cos(th), yl, rl * math.sin(th)))
        c_rings.append(ring)

    if palette_kind == "lav":
        c_dark, c_main, c_hi, c_gill = (
            F2_PALETTE["mush_lav_dark"],
            F2_PALETTE["mush_lav"],
            F2_PALETTE["mush_lav_hi"],
            F2_PALETTE["mush_lav_gill"],
        )
    else:
        c_dark, c_main, c_hi, c_gill = (
            F2_PALETTE["mush_gold_dark"],
            F2_PALETTE["mush_gold"],
            F2_PALETTE["mush_gold_hi"],
            F2_PALETTE["mush_gold_gill"],
        )

    c_cols = [
        [c_gill if j % 2 == 0 else F2_PALETTE["mush_stem_base"] for j in range(c_segs)],
        [c_dark if j % 2 == 0 else c_main for j in range(c_segs)],
        [c_main if j % 2 == 0 else c_hi for j in range(c_segs)],
    ]
    m.add_loft_rings(
        c_rings,
        [c_main],
        cap_start=True,
        cap_end=False,
        cap_start_color=c_gill,
        per_segment_colors=c_cols,
    )
    peak = cap_xf(0.0, cap_h, 0.0)
    top_r = c_rings[-1]
    for j in range(c_segs):
        jn = (j + 1) % c_segs
        m.add_tri(peak, top_r[j], top_r[jn], c_hi if j % 2 == 0 else c_main)


def make_mushroom_ring(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Fairy ring of 7-9 small mushrooms (D 1.6-2.2 m) with trampled grass in the center (~900 tris).

    Variant 1: Level wide fairy ring, 7 mushrooms + swirled trampled central grass (2.30 x 0.34 x 2.26 m)
    Variant 2: Sloped/tilted tighter fairy ring, 9 mushrooms on subtle sloped mossy ground (1.92 x 0.43 x 1.88 m)
    """
    m = MeshBuilder(f"MushroomRing_{variant:02d}")
    rng = random.Random(seed * 683 + variant * 113 + 47)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        target_dims = (2.30, 0.34, 2.26)
        n_mush_def = 7
        ring_radius = 1.02      # ring diameter ~2.04 m -> outer cap bounds ~2.30 m
        ring_slope = 0.0        # level ring
        h_lo, h_hi = 0.21, 0.33
        n_trampled_blades = 14
    else:
        # Variant 2: Tighter tilted/sloped fairy ring with 9 mushrooms (differs in count AND ring tilt!)
        target_dims = (1.92, 0.43, 1.88)
        n_mush_def = 9
        ring_radius = 0.84      # ring diameter ~1.68 m -> outer cap bounds ~1.92 m
        ring_slope = 0.055      # tilted plane rising +0.09 m across the ring diameter!
        h_lo, h_hi = 0.20, 0.34
        n_trampled_blades = 10

    n_mush = n_mush_def if count is None else int(_clamp(count, 5, 13))
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0

    # Helper for sloped fairy-ring ground height at (x, z)
    def ground_y(x: float, z: float) -> float:
        if ring_slope <= 1e-6:
            return 0.018
        # Tilted plane sloping cleanly from -X (low) to +X (high), always >= 0.02 m
        return max(0.02, 0.068 + ring_slope * x + 0.018 * z)

    # 1) Subtle grounded mossy-earth fairy-ring center pad (sloped for variant 2, flat thin disc for variant 1)
    pad_segs = 12
    pad_r = ring_radius * (1.06 if variant == 2 else 0.56)
    pad_rings: List[List[Vec3]] = []
    for k, (rf, y_mul) in enumerate([(1.00, 0.0), (0.94, 0.72), (0.58, 1.00)]):
        ring: List[Vec3] = []
        for j in range(pad_segs):
            th = -(2.0 * math.pi * j) / pad_segs
            wob = 1.0 + 0.07 * math.sin(3.0 * th + variant * 2.1 + seed)
            px = pad_r * rf * wob * math.cos(th)
            pz = pad_r * rf * wob * math.sin(th)
            py = 0.0 if k == 0 else ground_y(px, pz) * y_mul
            ring.append((px, py, pz))
        pad_rings.append(ring)

    pad_cols = [
        [F2_PALETTE["earth_dark"] if j % 2 == 0 else F2_PALETTE["moss_deep"] for j in range(pad_segs)],
        [F2_PALETTE["moss_main"] if j % 2 == 0 else F2_PALETTE["grass_deep"] for j in range(pad_segs)],
    ]
    m.add_loft_rings(
        pad_rings,
        [F2_PALETTE["moss_main"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=pad_cols,
    )
    _add_star_cap(m, pad_rings[0], (0.0, 0.0, 0.0), is_top=False, color=F2_PALETTE["earth_deep"])
    top_ctr_y = ground_y(0.0, 0.0) * 0.92  # slight pressed dip in very center
    _add_star_cap(m, pad_rings[-1], (0.0, top_ctr_y, 0.0), is_top=True, color=F2_PALETTE["grass_deep"])

    # 2) Trampled grass in the center (flattened blades pressed outward/swirled low to the ground)
    for b in range(n_trampled_blades):
        ang = yaw_seed + (2.0 * math.pi * b) / n_trampled_blades + 0.25 * _hash(b, seed + variant)
        rad = _lerp(0.08, ring_radius * 0.50, (b % 4) / 3.0)
        bx = rad * math.cos(ang)
        bz = rad * math.sin(ang)
        by = max(0.005, ground_y(bx, bz) * 0.78) if variant == 2 else 0.010
        # Swirled flattened direction (bent low, almost horizontal = trampled grass!)
        swirl_yaw = ang + 0.85 + 0.35 * _hash(b * 2.1, variant)
        blade_len = _lerp(0.24, 0.38, (b % 3) / 2.0)
        blade_h = _lerp(0.055, 0.095, (b % 3) / 2.0)
        _add_grass_blade_simple(
            m,
            base=(bx, by, bz),
            yaw=swirl_yaw,
            height=blade_h,
            reach=blade_len,
            half_w=0.026,
            sway=0.045,
            is_light=(b % 2 == 0),
            twist_deg=18.0,
            droop_tip=True,
        )

    # 3) 7-9 Small fantasy mushrooms standing around the ring (lavender #B98BD6 & golden #E8C15A)
    for k in range(n_mush):
        ang = yaw_seed + (2.0 * math.pi * k) / n_mush + 0.14 * _hash(k * 2.3, seed + variant * 5.0)
        r_m = ring_radius * (1.0 + 0.06 * _hash(k * 3.7, seed + variant * 9.0))
        mx = r_m * math.cos(ang)
        mz = r_m * math.sin(ang)
        my = max(0.0, ground_y(mx, mz) - 0.012) if variant == 2 else 0.0

        # Vary individual mushroom heights; in variant 2 also reinforce the ring slope!
        h_frac = (0.5 + 0.5 * math.cos(ang - 0.4)) if variant == 2 else ((k * 3) % max(1, n_mush)) / max(1, n_mush - 1)
        total_h = _lerp(h_lo, h_hi, h_frac) * (1.0 + 0.08 * _hash(k, seed + variant))
        cap_h = total_h * 0.32
        cap_r = _lerp(0.095, 0.138, h_frac)
        stem_r = _lerp(0.026, 0.036, h_frac)
        stem_h = max(0.08, total_h - cap_h * 0.90)

        # Gentle outward lean + directional tilt bias on variant 2
        out_lean = 0.032 + 0.018 * abs(_hash(k * 1.9, variant))
        lx = math.cos(ang) * out_lean + (0.022 if variant == 2 else 0.0)
        lz = math.sin(ang) * out_lean + (0.012 if variant == 2 else 0.0)

        # Variant 1: predominantly lavender with golden accents; Variant 2: predominantly gold with lavender accents
        if variant == 1:
            p_kind = "lav" if k % 3 != 1 else "gold"
        else:
            p_kind = "gold" if k % 3 != 0 else "lav"

        _add_ring_mushroom(
            m,
            base_pos=(mx, my, mz),
            stem_h=stem_h,
            stem_r=stem_r,
            cap_r=cap_r,
            cap_h=cap_h,
            lean_x=lx,
            lean_z=lz,
            palette_kind=p_kind,
            seed=seed * 2.1 + k * 4.3 + variant * 13.0,
        )

    _apply_tilt_mesh(m, tilt, seed)
    if not custom:
        scale_mesh_to_dims(
            m,
            target_x=target_dims[0] * scale,
            target_y=target_dims[1] * scale,
            target_z=target_dims[2] * scale,
            center_xz=True,
        )
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Watertightness, Normals, Origin, Diff >= 5%)
# ---------------------------------------------------------------------------

def validate_f2_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    min_tris: int = 250,
    max_tris: int = 1600,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 open edges,
    0 bad normals, 0 zero-area tris, min_y = 0, centered X/Z, COLOR_0 without UVs/textures/emission."""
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
    y_ok = abs(bmin[1]) < 1e-5
    centered_xz = abs(center_x) < 1e-4 and abs(center_z) < 1e-4

    json_len, _ = struct.unpack_from("<I4s", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    attrs = gltf["meshes"][0]["primitives"][0]["attributes"]
    has_color0 = "COLOR_0" in attrs
    has_uv = any(k.startswith("TEXCOORD_") for k in attrs)
    has_textures = bool(gltf.get("textures") or gltf.get("images"))
    has_emission = any(
        "emissiveFactor" in mat or "emissiveTexture" in mat
        for mat in gltf.get("materials", [])
    )

    ok = (
        signed_vol > 0.0
        and inverted_parts == 0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and y_ok
        and centered_xz
        and has_color0
        and not has_uv
        and not has_textures
        and not has_emission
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
        "y_ok": y_ok,
        "centered_xz": centered_xz,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "has_emission": has_emission,
        "ok": ok,
    }


# ---------------------------------------------------------------------------
# Registry: 16 Batch F2 Variants + 6 Base Type Aliases (for gen_server panel)
# ---------------------------------------------------------------------------

def _make_base_dispatch(fn: Callable[..., MeshBuilder], n_variants: int) -> Callable[..., MeshBuilder]:
    def _wrapped(
        seed: int = 0,
        scale: float = 1.0,
        noise: float = 0.35,
        count: int | None = None,
        tilt: float = 0.0,
    ) -> MeshBuilder:
        variant = (abs(seed) % n_variants) + 1
        return fn(variant=variant, seed=seed, scale=scale, noise=noise, count=count, tilt=tilt)
    return _wrapped


def _make_variant_dispatch(fn: Callable[..., MeshBuilder], variant: int) -> Callable[..., MeshBuilder]:
    def _wrapped(
        seed: int = 0,
        scale: float = 1.0,
        noise: float = 0.35,
        count: int | None = None,
        tilt: float = 0.0,
    ) -> MeshBuilder:
        return fn(variant=variant, seed=seed, scale=scale, noise=noise, count=count, tilt=tilt)
    return _wrapped


F2_VARIANT_GROUPS: List[Tuple[str, Callable[..., MeshBuilder], int]] = [
    ("cave_burrow", make_cave_burrow, 2),
    ("glow_flora", make_glow_flora, 3),
    ("berry_bush", make_berry_bush, 3),
    ("reeds", make_reeds, 3),
    ("stepping_stones", make_stepping_stones, 3),
    ("mushroom_ring", make_mushroom_ring, 2),
]

F2_VARIANT_GENERATORS: Dict[str, Callable[..., MeshBuilder]] = {}
F2_ALL_TYPES: Dict[str, Callable[..., MeshBuilder]] = {}

for _base_name, _fn, _n_var in F2_VARIANT_GROUPS:
    F2_ALL_TYPES[_base_name] = _make_base_dispatch(_fn, _n_var)
    for _v in range(1, _n_var + 1):
        _v_name = f"{_base_name}_{_v:02d}"
        _disp = _make_variant_dispatch(_fn, _v)
        F2_VARIANT_GENERATORS[_v_name] = _disp
        F2_ALL_TYPES[_v_name] = _disp


def build_and_save(
    prop_type: str,
    out_path: Path,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> Tuple[MeshBuilder, bytes]:
    gen_fn = F2_ALL_TYPES[prop_type]
    mesh = gen_fn(seed=seed, scale=scale, noise=noise, count=count, tilt=tilt)
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def check_variant_dim_diffs(reports: Dict[str, Dict[str, object]], min_pct: float = 5.0) -> bool:
    """Verify every pair of variants within each type differs in dimensions by >= min_pct%."""
    all_pass = True
    print("\nПроверка различий габаритов вариантов (требование >= 5%):")
    for base_name, _, n_var in F2_VARIANT_GROUPS:
        names = [f"{base_name}_{v:02d}" for v in range(1, n_var + 1)]
        if not all(n in reports for n in names):
            continue
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                na, nb = names[i], names[j]
                da = reports[na]["dims"]  # type: ignore[index]
                db = reports[nb]["dims"]  # type: ignore[index]
                pcts = [
                    100.0 * abs(da[k] - db[k]) / max(da[k], db[k], 1e-9)
                    for k in range(3)
                ]
                max_diff = max(pcts)
                min_diff = min(pcts)
                ok = max_diff >= min_pct
                if not ok:
                    all_pass = False
                status = "OK" if ok else "FAIL"
                print(
                    f"  {na:<20} vs {nb:<20}  "
                    f"dX={pcts[0]:5.1f}%  dY={pcts[1]:5.1f}%  dZ={pcts[2]:5.1f}%  "
                    f"(max={max_diff:5.1f}%, min={min_diff:5.1f}%) [{status}]"
                )
    return all_pass


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 16 low-poly fantasy forest accent .glb models (Batch F2)."
    )
    parser.add_argument(
        "--type",
        choices=list(F2_ALL_TYPES.keys()),
        help="Single model type or variant (e.g. cave_burrow_01 or cave_burrow).",
    )
    parser.add_argument("--seed", type=int, default=0, help="Procedural RNG seed (default: 0).")
    parser.add_argument("--scale", type=float, default=1.0, help="Uniform scale multiplier (default: 1.0).")
    parser.add_argument("--noise", type=float, default=0.35, help="Shape noise intensity 0..1 (default: 0.35).")
    parser.add_argument("--count", type=int, default=None, help="Element count override.")
    parser.add_argument("--tilt", type=float, default=0.0, help="Tilt/lean angle in degrees 0..45 (default: 0).")
    parser.add_argument("--out", type=Path, help="Output .glb path (used with --type).")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 16 Batch F2 models into props/nature/.",
    )
    parser.add_argument(
        "--props-dir",
        type=Path,
        default=None,
        help="Root props directory containing nature/ (default: ../props).",
    )
    args, _ = parser.parse_known_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_props_dir = Path(__file__).resolve().parent.parent / "props"
    props_dir = args.props_dir if args.props_dir is not None else default_props_dir

    targets = list(F2_VARIANT_GENERATORS.keys()) if args.all else [args.type]
    custom_params = (
        args.seed != 0
        or abs(args.scale - 1.0) > 1e-6
        or abs(args.noise - 0.35) > 1e-6
        or args.count is not None
        or abs(args.tilt) > 1e-6
    )
    min_tris = 1 if custom_params else 250
    max_tris = 20000 if custom_params else 1600
    all_ok = True
    reports: Dict[str, Dict[str, object]] = {}

    print(
        f"{'Модель':<22} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'min_y':>7} {'cx,cz':>11} {'Объём':>9} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Норм':>4} {'OK':>3}"
    )
    print("-" * 116)

    for name in targets:
        out_file = (
            args.out
            if (not args.all and args.out is not None)
            else (props_dir / "nature" / f"{name}.glb")
        )
        mesh, glb_bytes = build_and_save(
            name,
            out_file,
            seed=args.seed,
            scale=args.scale,
            noise=args.noise,
            count=args.count,
            tilt=args.tilt,
        )
        rep = validate_f2_mesh(
            name,
            mesh,
            glb_bytes,
            min_tris=min_tris,
            max_tris=max_tris,
        )
        reports[name] = rep
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ctr_s = f"{cx:+.2f},{cz:+.2f}"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<22} {rep['tris']:>6} {dims_s:<22} "
            f"{bmin[1]:>+7.4f} {ctr_s:>11} {rep['signed_vol']:>9.4f} {rep['num_parts']:>5} "
            f"{rep['inverted_parts']:>4} {rep['boundary_edges']:>4} "
            f"{rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    if args.all:
        if not check_variant_dim_diffs(reports, min_pct=5.0):
            all_ok = False

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
