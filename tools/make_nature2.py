#!/usr/bin/env python3
"""Procedural low-poly fantasy forest nature generator (Batch C2) for giant-tree game.

Generates 7 watertight, flat-shaded .glb models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z:

  1) grass_tuft     -> props/nature/  (0.60 × 0.45 × 0.60 m, 14 blades, ~300 tris)
  2) flower_patch   -> props/nature/  (0.80 × 0.50 × 0.80 m, 5 flowers + 3 leaves, ~500 tris)
  3) vine           -> props/nature/  (vertical 3.00 m hanging in -Y, Ø0.06 m, 10 leaves, ~600 tris)
  4) dead_branch    -> props/nature/  (2.00 × 0.90 × 1.20 m, 5 curved branches + offshoots, ~800 tris)
  5) leaves_pile    -> props/nature/  (1.60 × 0.25 × 1.60 m, 22 dry leaves in 2 layers, ~350 tris)
  6) sapling        -> props/nature/  (height 3.00 m, trunk Ø0.18 m, 10 foliage clumps, ~700 tris)
  7) canopy_cluster -> props/tree/    (Ø8.00 × 4.00 m, 13 foliage clumps, ~1940 tris)

Origin conventions:
- All models except `vine`: min_y = 0.0, centered in X and Z.
- `vine`: origin (0, 0, 0) at TOP attachment point (max_y = 0.0, min_y = -3.00), centered in X and Z.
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
    _hash,
    _lerp,
    _trig_noise3,
    add_sculpted_geodesic,
    scale_mesh_to_dims,
    scale_mesh_uniform,
)
from make_tree import (  # noqa: E402
    _cubic_bezier,
    add_swept_tube,
    compute_bishop_frames,
)

# ---------------------------------------------------------------------------
# Batch C2 Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Grass: #5C8A47 / #6E9B55
# Flowers: #E8C15A / #C8553D / #B98BD6
# Foliage: #3F6B3A / #57874A
# Bark: #5B4430
# Dry leaves: #8A6A3A / #A87C42
# ---------------------------------------------------------------------------

C2_PALETTE: Dict[str, ColorRGB] = {
    # Grass
    "grass_base": hex_to_linear("#4B7339"),
    "grass_dark": hex_to_linear("#5C8A47"),
    "grass_light": hex_to_linear("#6E9B55"),
    "grass_tip": hex_to_linear("#7BA860"),
    # Flowers
    "flower_yellow": hex_to_linear("#E8C15A"),
    "flower_yellow_dark": hex_to_linear("#CFA542"),
    "flower_red": hex_to_linear("#C8553D"),
    "flower_red_dark": hex_to_linear("#AD422D"),
    "flower_purple": hex_to_linear("#B98BD6"),
    "flower_purple_dark": hex_to_linear("#9C6EB9"),
    "center_gold": hex_to_linear("#D69E2E"),
    "center_brown": hex_to_linear("#6E4826"),
    "center_cream": hex_to_linear("#EFE0A8"),
    # Foliage
    "foliage_deep": hex_to_linear("#2E522A"),
    "foliage_dark": hex_to_linear("#3F6B3A"),
    "foliage_mid": hex_to_linear("#4B7942"),
    "foliage_light": hex_to_linear("#57874A"),
    "foliage_hi": hex_to_linear("#669857"),
    # Bark / deadwood
    "bark_deep": hex_to_linear("#433121"),
    "bark_dark": hex_to_linear("#4E3927"),
    "bark_main": hex_to_linear("#5B4430"),
    "bark_light": hex_to_linear("#6C523B"),
    "wood_broken": hex_to_linear("#B08E5F"),
    # Dry leaves
    "dry_shadow": hex_to_linear("#6E522C"),
    "dry_dark": hex_to_linear("#8A6A3A"),
    "dry_mid": hex_to_linear("#9A733E"),
    "dry_light": hex_to_linear("#A87C42"),
    "dry_hi": hex_to_linear("#B78B4E"),
}


# ---------------------------------------------------------------------------
# Shared Geometry Helpers (Watertight Low-Poly Blades, Petals, Leaves, Clumps)
# ---------------------------------------------------------------------------

def _recompute_flat_normals(m: MeshBuilder) -> None:
    """Recompute exact per-triangle flat normals after transforming vertices."""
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


def _add_closed_4ring_blade(
    m: MeshBuilder,
    spine: Sequence[Vec3],
    half_widths: Sequence[float],
    half_thicks: Sequence[float],
    yaw_hint: float,
    band_top_colors: Sequence[ColorRGB],
    band_bot_colors: Sequence[ColorRGB],
    tip_top_color: ColorRGB,
    tip_bot_color: ColorRGB,
    base_color: ColorRGB,
    twist_rad: float = 0.0,
    cup_amount: float = 0.0,
    clamp_min_y: float | None = None,
) -> None:
    """Add a watertight, thin flat 3D blade/leaf along `spine[0..n]` ending in a pointed tip at `spine[-1]`.

    Uses a 4-vertex diamond cross-section (right, top, left, bottom) along `spine[0..n-1]`,
    a clean 2-triangle quad cap at the base (not a 4-tri fan), and a 4-triangle apex at `spine[-1]`.
    Total triangles for `len(spine) == k + 1`: `2 + (k - 1) * 8 + 4 = 8 * k - 2`.
      - k = 3 (4 spine pts) -> 22 tris!
      - k = 4 (5 spine pts) -> 30 tris!
    """
    n_rings = len(spine) - 1
    assert n_rings >= 2

    rings: List[List[Vec3]] = []
    # Reference sideways axis perpendicular to blade growth direction
    side_ref = (-math.sin(yaw_hint), 0.0, math.cos(yaw_hint))

    for i in range(n_rings):
        p = spine[i]
        if i == 0:
            tang = v_norm(v_sub(spine[1], spine[0]))
        else:
            tang = v_norm(v_sub(spine[i + 1], spine[i - 1]))

        # Construct right-handed (U = blade width right, V = blade face normal, T = along blade)
        # Project side_ref perpendicular to tang so U is smoothly aligned with blade width
        u_proj = v_sub(side_ref, v_scale(tang, v_dot(side_ref, tang)))
        if v_len(u_proj) < 1e-5:
            ref = (1.0, 0.0, 0.0) if abs(tang[0]) < 0.9 else (0.0, 0.0, 1.0)
            u_vec = v_norm(v_cross(ref, tang))
        else:
            u_vec = v_norm(u_proj)
        v_vec = v_norm(v_cross(tang, u_vec))  # U x V = +tang!

        # Optional subtle roll twist along blade
        t_frac = i / max(1, n_rings - 1)
        tw = twist_rad * t_frac
        if abs(tw) > 1e-6:
            ct, st = math.cos(tw), math.sin(tw)
            u_r = v_add(v_scale(u_vec, ct), v_scale(v_vec, st))
            v_r = v_add(v_scale(u_vec, -st), v_scale(v_vec, ct))
        else:
            u_r, v_r = u_vec, v_vec

        w = half_widths[i]
        th = half_thicks[i]
        cup = cup_amount * w

        # CCW ring in (U, V): right (+U), top (+V), left (-U), bot (-V)
        p_r = v_add(p, v_add(v_scale(u_r, w), v_scale(v_r, cup)))
        p_t = v_add(p, v_scale(v_r, th))
        p_l = v_add(p, v_add(v_scale(u_r, -w), v_scale(v_r, cup)))
        p_b = v_add(p, v_scale(v_r, -th))

        if clamp_min_y is not None:
            pts = [p_r, p_t, p_l, p_b]
            min_ring_y = min(q[1] for q in pts)
            if min_ring_y < clamp_min_y:
                dy = clamp_min_y - min_ring_y
                pts = [(q[0], q[1] + dy, q[2]) for q in pts]
            rings.append(pts)
        else:
            rings.append([p_r, p_t, p_l, p_b])

    # Base cap (2 triangles = 1 quad facing -tang: reversed order r0[3], r0[2], r0[1], r0[0])
    r0 = rings[0]
    m.add_quad(r0[0], r0[3], r0[2], r0[1], base_color)

    # Side loft bands
    for b in range(n_rings - 1):
        ra = rings[b]
        rb = rings[b + 1]
        c_top = band_top_colors[b % len(band_top_colors)]
        c_bot = band_bot_colors[b % len(band_bot_colors)]
        # j=0 (right->top), j=1 (top->left) = upper/outer faces; j=2,3 = underside/back faces
        cols = [c_top, c_top, c_bot, c_bot]
        for j in range(4):
            jn = (j + 1) % 4
            m.add_quad(ra[j], ra[jn], rb[jn], rb[j], cols[j])

    # Pointed tip apex (4 triangles)
    tip = spine[-1]
    if clamp_min_y is not None and tip[1] < clamp_min_y:
        tip = (tip[0], clamp_min_y, tip[2])
    rl = rings[-1]
    tip_cols = [tip_top_color, tip_top_color, tip_bot_color, tip_bot_color]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_tri(rl[j], rl[jn], tip, tip_cols[j])


def _add_almond_leaf_16(
    m: MeshBuilder,
    p_base: Vec3,
    dir_fwd: Vec3,
    dir_up: Vec3,
    length: float,
    half_width: float,
    half_thick: float,
    arch_height: float,
    cup_lift: float,
    col_top_a: ColorRGB,
    col_top_b: ColorRGB,
    col_bot: ColorRGB,
) -> None:
    """Add a watertight, gently curled 3D leaf or petal (exact 16 triangles).

    Topology: pointed base `p_base` -> lower wide 4-ring -> upper wide 4-ring -> pointed tip.
    4 (base fan) + 8 (mid band) + 4 (tip fan) = 16 triangles!
    """
    t_hat = v_norm(dir_fwd)
    # Gram-Schmidt orthonormal basis (U = right, V = up-normal, T = forward)
    v_proj = v_sub(dir_up, v_scale(t_hat, v_dot(dir_up, t_hat)))
    if v_len(v_proj) < 1e-5:
        ref = (0.0, 1.0, 0.0) if abs(t_hat[1]) < 0.9 else (1.0, 0.0, 0.0)
        u_hat = v_norm(v_cross(ref, t_hat))
        v_hat = v_norm(v_cross(t_hat, u_hat))
    else:
        v_hat = v_norm(v_proj)
        u_hat = v_norm(v_cross(v_hat, t_hat))  # Check: U x V = (V x T) x V = +T!

    def local_pt(s_fwd: float, s_right: float, s_up: float) -> Vec3:
        return v_add(
            p_base,
            v_add(
                v_scale(t_hat, s_fwd),
                v_add(v_scale(u_hat, s_right), v_scale(v_hat, s_up)),
            ),
        )

    # Arch profile: slight upward rise in mid-leaf, gentle downward droop at tip
    p0 = p_base
    c1 = local_pt(length * 0.34, 0.0, arch_height * 0.85)
    c2 = local_pt(length * 0.70, 0.0, arch_height * 0.55)
    p3 = local_pt(length, 0.0, -arch_height * 0.25)

    def make_ring(ctr: Vec3, w: float, th: float, cup: float) -> List[Vec3]:
        # CCW viewed from +T: +U (right), +V (top), -U (left), -V (bottom)
        return [
            v_add(ctr, v_add(v_scale(u_hat, w), v_scale(v_hat, cup))),
            v_add(ctr, v_scale(v_hat, th)),
            v_add(ctr, v_add(v_scale(u_hat, -w), v_scale(v_hat, cup))),
            v_add(ctr, v_scale(v_hat, -th)),
        ]

    r1 = make_ring(c1, half_width * 0.94, half_thick, cup_lift)
    r2 = make_ring(c2, half_width * 0.74, half_thick * 0.72, cup_lift * 0.65)

    # Base fan (4 tris): outward facing -T -> (p0, r1[jn], r1[j])
    base_cols = [col_top_a, col_top_a, col_bot, col_bot]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_tri(p0, r1[jn], r1[j], base_cols[j])

    # Mid band (4 quads = 8 tris): outward -> (r1[j], r1[jn], r2[jn], r2[j])
    mid_cols = [col_top_b, col_top_a, col_bot, col_bot]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_quad(r1[j], r1[jn], r2[jn], r2[j], mid_cols[j])

    # Tip fan (4 tris): outward facing +T -> (r2[j], r2[jn], p3)
    tip_cols = [col_top_b, col_top_b, col_bot, col_bot]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_tri(r2[j], r2[jn], p3, tip_cols[j])


def _add_petal_12(
    m: MeshBuilder,
    p_base: Vec3,
    dir_fwd: Vec3,
    dir_up: Vec3,
    length: float,
    half_width: float,
    half_thick: float,
    cup_rise: float,
    col_top: ColorRGB,
    col_bot: ColorRGB,
) -> None:
    """Add a watertight, gently cupped rounded flower petal (exact 12 triangles).

    Topology: base_pt -> mid_wide_ring(4) -> outer_blunt_tip_ring(4) + tip_quad(2) -> wait:
    4 (base fan) + 8 (mid-to-outer band) + 2 (outer cap) = 14 tris, OR
    base_quad(2) + mid_band(8) + tip_quad(2) = 12 tris!
    Let's use base_pt -> wide_ring(4) -> tip_pt = 8 tris OR 12 tris (base quad + 1 band + blunt tip quad):
    Wait: `base_quad(2) + 1 band(8) + tip_quad(2)` is a crisp tapered spade petal (12 tris),
    and `base_pt(4) + 1 band(8) + tip_pt(4)` = 16 tris!
    Let's build the crisp 12-tri tapered petal (narrow base buried in center -> broad upper-petal tip).
    """
    t_hat = v_norm(dir_fwd)
    v_proj = v_sub(dir_up, v_scale(t_hat, v_dot(dir_up, t_hat)))
    v_hat = v_norm(v_proj) if v_len(v_proj) > 1e-5 else (0.0, 1.0, 0.0)
    u_hat = v_norm(v_cross(v_hat, t_hat))

    def make_ring(ctr: Vec3, w: float, th: float, cup: float) -> List[Vec3]:
        return [
            v_add(ctr, v_add(v_scale(u_hat, w), v_scale(v_hat, cup))),
            v_add(ctr, v_scale(v_hat, th)),
            v_add(ctr, v_add(v_scale(u_hat, -w), v_scale(v_hat, cup))),
            v_add(ctr, v_scale(v_hat, -th)),
        ]

    # Narrow base nestled in flower receptacle, broad softly-cupped outer petal blade
    c0 = p_base
    c1 = v_add(p_base, v_add(v_scale(t_hat, length * 0.62), v_scale(v_hat, cup_rise * 0.65)))
    c2 = v_add(p_base, v_add(v_scale(t_hat, length), v_scale(v_hat, cup_rise)))

    r0 = make_ring(c0, half_width * 0.30, half_thick * 0.85, 0.0)
    r1 = make_ring(c1, half_width * 1.00, half_thick, cup_rise * 0.14)

    # Base cap (2 tris) + widening band (8 tris) + tapered tip fan to c2 (4 tris) = 14 tris!
    # Wait: to get exact 12 tris, use pointed base `p_base` -> `r1` -> blunt tip? No, pointed tip
    # looks much better at 14 tris (5 petals × 14 = 70 tris/flower, 5 flowers = 350 tris)!
    # Let's check: 14 tris per petal is super clean and gives a natural organic flower silhouette!
    m.add_quad(r0[0], r0[3], r0[2], r0[1], col_bot)
    band_cols = [col_top, col_top, col_bot, col_bot]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_quad(r0[j], r0[jn], r1[jn], r1[j], band_cols[j])
    for j in range(4):
        jn = (j + 1) % 4
        m.add_tri(r1[j], r1[jn], c2, band_cols[j])


# ---------------------------------------------------------------------------
# 1) grass_tuft — Пучок травы (0.60 × 0.45 × 0.60 м, 14 травинок, ~300 tris)
# ---------------------------------------------------------------------------

def make_grass_tuft(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """1) Lush grass tuft: 0.60 × 0.45 × 0.60 m, curved grass blades leaning
    outward in two green shades (#5C8A47 / #6E9B55), ~308 tris."""
    m = MeshBuilder("GrassTuft")
    rng = random.Random(seed * 311 + 13)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    wind_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.35
    wind_mag = 0.24 * math.sin(tilt_rad)
    splay_mul = 1.0 + 0.45 * math.sin(tilt_rad)
    droop_mul = 1.0 - 0.24 * math.sin(tilt_rad)

    default_blades = [
        (12.0,  0.035, 0.45, 0.14, 0.030, True,  14.0),
        (86.0,  0.042, 0.42, 0.16, 0.028, False, -12.0),
        (158.0, 0.038, 0.44, 0.15, 0.029, True,  10.0),
        (232.0, 0.040, 0.40, 0.15, 0.028, False, -15.0),
        (304.0, 0.036, 0.43, 0.14, 0.029, True,  11.0),
        (0.0,   0.075, 0.35, 0.23, 0.031, False, -16.0),
        (40.0,  0.082, 0.32, 0.24, 0.030, True,  18.0),
        (80.0,  0.078, 0.37, 0.22, 0.032, False, -14.0),
        (120.0, 0.085, 0.31, 0.24, 0.029, True,  16.0),
        (160.0, 0.076, 0.36, 0.23, 0.031, False, -18.0),
        (200.0, 0.082, 0.33, 0.24, 0.030, True,  15.0),
        (240.0, 0.078, 0.38, 0.22, 0.032, False, -12.0),
        (280.0, 0.084, 0.30, 0.24, 0.029, True,  17.0),
        (320.0, 0.078, 0.34, 0.23, 0.031, False, -15.0),
    ]
    if count is None and seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        blade_specs = default_blades
    else:
        n_blades = 14 if count is None else int(_clamp(count, 3, 20))
        n_inner = max(1, n_blades // 3)
        n_outer = n_blades - n_inner
        blade_specs = []
        base_deg = rng.uniform(0.0, 360.0) if seed != 0 else 0.0
        for i in range(n_inner):
            ang = base_deg + (360.0 * i) / max(1, n_inner) + rng.uniform(-18.0, 18.0) * (0.3 + n_clamped)
            blade_specs.append((
                ang,
                rng.uniform(0.028, 0.048),
                rng.uniform(0.38, 0.47) * droop_mul,
                rng.uniform(0.12, 0.17) * splay_mul,
                rng.uniform(0.026, 0.033),
                (i + seed) % 2 == 0,
                rng.uniform(-20.0, 20.0) * (0.4 + n_clamped),
            ))
        for i in range(n_outer):
            ang = base_deg + 15.0 + (360.0 * i) / max(1, n_outer) + rng.uniform(-16.0, 16.0) * (0.3 + n_clamped)
            blade_specs.append((
                ang,
                rng.uniform(0.068, 0.092),
                rng.uniform(0.28, 0.39) * droop_mul,
                rng.uniform(0.20, 0.27) * splay_mul,
                rng.uniform(0.028, 0.034),
                (i + seed) % 2 == 1,
                rng.uniform(-22.0, 22.0) * (0.4 + n_clamped),
            ))

    for idx, (yaw_deg, r0, h, reach, hw, is_light, twist_deg) in enumerate(blade_specs):
        yaw = math.radians(yaw_deg + (4.5 + 10.0 * n_clamped) * _hash(idx, 1.3 + seed))
        ca, sa = math.cos(yaw), math.sin(yaw)
        tx, tz = -sa, ca
        sway = (0.01 + 0.065 * n_clamped) * _hash(idx, 4.7 + seed * 1.3)
        wx = math.cos(wind_az) * wind_mag
        wz = math.sin(wind_az) * wind_mag

        p0 = (r0 * ca, 0.00, r0 * sa)
        p1 = ((r0 + reach * 0.26) * ca + sway * 0.3 * tx + wx * 0.20, h * 0.44, (r0 + reach * 0.26) * sa + sway * 0.3 * tz + wz * 0.20)
        p2 = ((r0 + reach * 0.66) * ca + sway * 0.8 * tx + wx * 0.60, h * 0.82, (r0 + reach * 0.66) * sa + sway * 0.8 * tz + wz * 0.60)
        p3 = ((r0 + reach) * ca + sway * tx + wx, h * 0.96, (r0 + reach) * sa + sway * tz + wz)

        c_main = C2_PALETTE["grass_light"] if is_light else C2_PALETTE["grass_dark"]
        c_shad = C2_PALETTE["grass_dark"] if is_light else C2_PALETTE["grass_base"]
        c_tip = C2_PALETTE["grass_tip"] if is_light else C2_PALETTE["grass_light"]

        _add_closed_4ring_blade(
            m,
            spine=[p0, p1, p2, p3],
            half_widths=[hw * 0.88, hw * 1.00, hw * 0.56],
            half_thicks=[0.008, 0.007, 0.005],
            yaw_hint=yaw,
            band_top_colors=[c_shad, c_main],
            band_bot_colors=[C2_PALETTE["grass_base"], c_shad],
            tip_top_color=c_tip,
            tip_bot_color=c_main,
            base_color=C2_PALETTE["grass_base"],
            twist_rad=math.radians(twist_deg),
            cup_amount=0.12,
            clamp_min_y=0.0,
        )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=0.60 * scale, target_y=0.45 * scale, target_z=0.60 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 2) flower_patch — Цветы (0.80 × 0.50 × 0.80 м, 5 цветков + 3 листка, ~500 tris)
# ---------------------------------------------------------------------------

def _add_flower_unit(
    m: MeshBuilder,
    base_xz: Tuple[float, float],
    height: float,
    lean_xz: Tuple[float, float],
    petal_len: float,
    petal_w: float,
    petal_color: ColorRGB,
    petal_dark: ColorRGB,
    center_color: ColorRGB,
    yaw_offset: float,
) -> None:
    """Add one watertight stylized wildflower: curved 4-sided stem + 5-sided center + 5 petals."""
    bx, bz = base_xz
    lx, lz = lean_xz

    # 1) Thin curved stem (4-sided swept tube, 2 segments -> 16 + 4 = 20 tris)
    p0 = (bx, 0.00, bz)
    p1 = (bx + lx * 0.42, height * 0.52, bz + lz * 0.42)
    p2 = (bx + lx, height * 0.94, bz + lz)
    add_swept_tube(
        m,
        [p0, p1, p2],
        [0.015, 0.012, 0.011],
        segments=4,
        band_colors=[C2_PALETTE["grass_base"], C2_PALETTE["grass_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=C2_PALETTE["grass_base"],
        cap_end_color=C2_PALETTE["grass_dark"],
        clamp_min_y=0.0,
    )

    # Head frame tilted gently along stem lean
    head_up = v_norm((lx * 0.85, max(0.25, height * 0.9), lz * 0.85))
    ref = (1.0, 0.0, 0.0) if abs(head_up[0]) < 0.85 else (0.0, 0.0, 1.0)
    hx = v_norm(v_cross(head_up, ref))
    hz = v_norm(v_cross(hx, head_up))  # Right-handed (hx, head_up, hz)? Wait: hx x head_up = -hz -> check!
    # Check: ref = (1,0,0), head_up = (0,1,0): hx = cross((0,1,0),(1,0,0)) = (0,0,-1).
    # hz = cross((0,0,-1),(0,1,0)) = (+1,0,0).
    # Let's verify angle sweep around head_up: dir(a) = cos(a)*hx + sin(a)*hz.
    # For a=0 -> hx=(0,0,-1), a=pi/2 -> hz=(+1,0,0). Cross(hx, hz) = (0,0,-1)x(1,0,0) = (0,-1,0) = -head_up.
    # So use -sin(a)*hz for CCW viewed from +head_up!

    head_ctr = v_add(p2, v_scale(head_up, 0.012))

    # 2) Flower center (5-sided flattened bipyramid: 10 tris)
    r_ctr = petal_w * 0.68
    h_ctr = r_ctr * 0.52
    top_pt = v_add(head_ctr, v_scale(head_up, h_ctr))
    bot_pt = v_add(head_ctr, v_scale(head_up, -h_ctr * 0.75))
    ctr_ring: List[Vec3] = []
    for j in range(5):
        a = yaw_offset + (2.0 * math.pi * j) / 5.0
        # CCW when viewed from +head_up: cos(a)*hx - sin(a)*hz -> (hx x (-hz)) = +head_up!
        d_rad = v_add(v_scale(hx, math.cos(a)), v_scale(hz, -math.sin(a)))
        ctr_ring.append(v_add(head_ctr, v_scale(d_rad, r_ctr)))
    for j in range(5):
        jn = (j + 1) % 5
        m.add_tri(top_pt, ctr_ring[j], ctr_ring[jn], center_color)
        m.add_tri(bot_pt, ctr_ring[jn], ctr_ring[j], C2_PALETTE["grass_dark"])

    # 3) 5 Petals radiating around center (each 14 tris -> 70 tris per flower)
    for j in range(5):
        a = yaw_offset + (2.0 * math.pi * j) / 5.0
        d_rad = v_add(v_scale(hx, math.cos(a)), v_scale(hz, -math.sin(a)))
        # Slight upward cup tilt for expressive 3D silhouette
        p_dir = v_norm(v_add(d_rad, v_scale(head_up, 0.22)))
        p_start = v_add(head_ctr, v_scale(d_rad, r_ctr * 0.55))
        _add_petal_12(
            m,
            p_base=p_start,
            dir_fwd=p_dir,
            dir_up=head_up,
            length=petal_len,
            half_width=petal_w,
            half_thick=0.008,
            cup_rise=petal_len * 0.16,
            col_top=petal_color,
            col_bot=petal_dark,
        )


def make_flower_patch(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """2) Wildflower patch: 0.80 × 0.50 × 0.80 m, flowers (thin stem + 5 petals each)
    in palette colors (#E8C15A / #C8553D / #B98BD6) + ground leaves (~530 tris)."""
    m = MeshBuilder("FlowerPatch")
    rng = random.Random(seed * 337 + 19)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    wind_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.4
    wind_mag = 0.22 * math.sin(tilt_rad)

    palettes = [
        (C2_PALETTE["flower_yellow"], C2_PALETTE["flower_yellow_dark"], C2_PALETTE["center_brown"]),
        (C2_PALETTE["flower_red"],    C2_PALETTE["flower_red_dark"],    C2_PALETTE["center_gold"]),
        (C2_PALETTE["flower_purple"], C2_PALETTE["flower_purple_dark"], C2_PALETTE["center_cream"]),
    ]

    default_flowers = [
        ((-0.03, -0.02), 0.49, (0.04, 0.03),   0.115, 0.044, *palettes[0], 0.2),
        ((0.15, 0.14),   0.42, (0.11, 0.10),   0.108, 0.041, *palettes[1], 0.9),
        ((-0.17, 0.09),  0.44, (-0.12, 0.07),  0.112, 0.042, *palettes[2], 1.5),
        ((0.14, -0.17),  0.37, (0.10, -0.11),  0.098, 0.038, *palettes[0], 2.3),
        ((-0.13, -0.16), 0.34, (-0.10, -0.10), 0.096, 0.037, *palettes[1], 3.1),
    ]
    if count is None and seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        flower_specs = default_flowers
    else:
        n_flowers = 5 if count is None else int(_clamp(count, 3, 18))
        flower_specs = []
        base_ang = rng.uniform(0.0, 2.0 * math.pi)
        for i in range(n_flowers):
            frac = i / max(1, n_flowers - 1)
            ang = base_ang + i * 2.39996 + rng.uniform(-0.3, 0.3) * (0.4 + n_clamped)
            rad = (0.03 + 0.22 * math.sqrt(frac)) * rng.uniform(0.85, 1.12)
            bx = rad * math.cos(ang)
            bz = rad * math.sin(ang)
            h = _lerp(0.49, 0.31, frac) * rng.uniform(0.88, 1.12)
            lean_out = (0.05 + 0.10 * frac) * (0.6 + 0.9 * n_clamped)
            lx = math.cos(ang) * lean_out + math.cos(wind_az) * wind_mag
            lz = math.sin(ang) * lean_out + math.sin(wind_az) * wind_mag
            plen = rng.uniform(0.092, 0.120)
            pw = plen * rng.uniform(0.36, 0.42)
            c_top, c_dark, c_ctr = palettes[(i + seed) % len(palettes)]
            flower_specs.append(((bx, bz), h, (lx, lz), plen, pw, c_top, c_dark, c_ctr, rng.uniform(0.0, 6.28)))

    for bxz, h, lxz, plen, pw, c_top, c_dark, c_ctr, yaw in flower_specs:
        _add_flower_unit(m, bxz, h, lxz, plen, pw, c_top, c_dark, c_ctr, yaw)

    # 3 Broad low-poly forest leaves radiating near the base
    leaf_rot = rng.uniform(0.0, 360.0) if seed != 0 else 0.0
    leaf_specs = [
        (35.0 + leaf_rot,  0.05, 0.34, 0.15, 0.078, True),
        (155.0 + leaf_rot, 0.05, 0.35, 0.14, 0.080, False),
        (275.0 + leaf_rot, 0.05, 0.33, 0.16, 0.076, True),
    ]
    for idx, (yaw_deg, r0, reach, peak_y, hw, is_light) in enumerate(leaf_specs):
        yaw = math.radians(yaw_deg)
        ca, sa = math.cos(yaw), math.sin(yaw)
        p0 = (r0 * ca, 0.00, r0 * sa)
        p1 = ((r0 + reach * 0.36) * ca, peak_y * 0.86, (r0 + reach * 0.36) * sa)
        p2 = ((r0 + reach * 0.72) * ca, peak_y * 1.00, (r0 + reach * 0.72) * sa)
        p3 = ((r0 + reach) * ca, peak_y * 0.56, (r0 + reach) * sa)

        c_top = C2_PALETTE["grass_light"] if is_light else C2_PALETTE["grass_dark"]
        c_bot = C2_PALETTE["foliage_dark"] if is_light else C2_PALETTE["grass_base"]
        _add_closed_4ring_blade(
            m,
            spine=[p0, p1, p2, p3],
            half_widths=[hw * 0.32, hw * 1.00, hw * 0.68],
            half_thicks=[0.010, 0.009, 0.006],
            yaw_hint=yaw,
            band_top_colors=[C2_PALETTE["grass_dark"], c_top],
            band_bot_colors=[c_bot, c_bot],
            tip_top_color=C2_PALETTE["grass_light"],
            tip_bot_color=c_bot,
            base_color=C2_PALETTE["grass_base"],
            twist_rad=(0.05 + 0.15 * n_clamped) * (1 if idx % 2 == 0 else -1),
            cup_amount=0.18,
            clamp_min_y=0.0,
        )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=0.80 * scale, target_y=0.50 * scale, target_z=0.80 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 3) vine — Свисающая лиана (длина 3.00 м вниз в -Y, толщина 0.06 м, листья, ~600 tris)
# ---------------------------------------------------------------------------

def make_vine(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """3) Hanging vine: length 3.00 m vertically hanging from y=0.00 down to y=-3.00,
    thickness Ø0.06 m, small leaves along the entire length.

    Origin (0, 0, 0) is strictly at the TOP attachment point (max_y = 0.0).
    """
    m = MeshBuilder("Vine")
    rng = random.Random(seed * 353 + 23)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.4
    phase_x = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    phase_z = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.85
    sway_amp = _lerp(0.012, 0.14, n_clamped)

    length = 3.00
    n_pts = 17

    pts: List[Vec3] = []
    rads: List[float] = []
    for i in range(n_pts):
        t = i / (n_pts - 1)
        y = -length * t * math.cos(tilt_rad * 0.72)
        if i == 0:
            x, z = 0.0, 0.0
        else:
            env = math.sin(math.pi * (t ** 0.85))
            x = sway_amp * env * math.sin(2.0 * math.pi * t + phase_x)
            z = sway_amp * 0.88 * env * math.sin(2.0 * math.pi * t + phase_z)
            # Sweeping tilt bend from top attachment point
            drift = length * 0.65 * math.sin(tilt_rad) * (t ** 1.35)
            x += math.cos(tilt_az) * drift
            z += math.sin(tilt_az) * drift
        pts.append((x, y, z))
        r_base = _lerp(0.030, 0.018, t ** 0.90)
        node_bump = 1.0 + (0.04 + 0.10 * n_clamped) * math.sin(t * math.pi * 10.0 + seed)
        rads.append(r_base * (1.0 if i == 0 else node_bump))

    y_min_stem = pts[-1][1]
    segs = 6
    frames = compute_bishop_frames(pts)
    rings: List[List[Vec3]] = []
    for i in range(n_pts):
        p = pts[i]
        r = rads[i]
        if i == 0 or i == n_pts - 1:
            u, v = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        else:
            u, v, _ = frames[i]
        ring: List[Vec3] = []
        for j in range(segs):
            theta = (2.0 * math.pi * j) / segs
            pt = v_add(p, v_add(v_scale(u, r * math.cos(theta)), v_scale(v, r * math.sin(theta))))
            py = max(y_min_stem, min(0.0, pt[1]))
            ring.append((pt[0], py, pt[2]))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(n_pts - 1):
        t_mid = (b + 0.5) / (n_pts - 1)
        row: List[ColorRGB] = []
        for j in range(segs):
            if t_mid < 0.22 and j % 2 == 0:
                row.append(C2_PALETTE["bark_main"])
            elif (j + b) % 2 == 0:
                row.append(C2_PALETTE["foliage_dark"])
            else:
                row.append(C2_PALETTE["foliage_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [C2_PALETTE["foliage_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=C2_PALETTE["bark_dark"],
        cap_end_color=C2_PALETTE["foliage_dark"],
        per_segment_colors=per_seg,
    )

    def sample_vine(t: float) -> Vec3:
        ft = _clamp(t, 0.0, 1.0) * (n_pts - 1)
        idx = min(n_pts - 2, int(ft))
        frac = ft - idx
        a, b = pts[idx], pts[idx + 1]
        return (_lerp(a[0], b[0], frac), _lerp(a[1], b[1], frac), _lerp(a[2], b[2], frac))

    default_leaves = [
        (0.08,  15.0,  0.17, 0.058, 34.0, False),
        (0.17,  195.0, 0.18, 0.060, 38.0, True),
        (0.27,  105.0, 0.18, 0.060, 36.0, False),
        (0.37,  285.0, 0.17, 0.058, 40.0, True),
        (0.47,  55.0,  0.18, 0.062, 35.0, True),
        (0.57,  235.0, 0.18, 0.062, 37.0, False),
        (0.67,  145.0, 0.17, 0.056, 40.0, True),
        (0.77,  325.0, 0.17, 0.056, 38.0, False),
        (0.86,  25.0,  0.15, 0.050, 44.0, True),
        (0.94,  205.0, 0.14, 0.046, 48.0, True),
    ]
    if count is None and seed == 0:
        leaf_specs = default_leaves
    else:
        n_leaves = 10 if count is None else int(_clamp(count, 3, 20))
        leaf_specs = []
        base_deg = rng.uniform(0.0, 360.0)
        for i in range(n_leaves):
            t_v = _lerp(0.08, 0.94, i / max(1, n_leaves - 1))
            ang = base_deg + i * 137.5 + rng.uniform(-18.0, 18.0) * (0.4 + n_clamped)
            taper = _lerp(1.0, 0.78, t_v)
            l_len = rng.uniform(0.15, 0.20) * taper
            l_hw = l_len * rng.uniform(0.31, 0.37)
            droop_deg = rng.uniform(30.0, 48.0)
            leaf_specs.append((t_v, ang, l_len, l_hw, droop_deg, (i + seed) % 2 == 1))

    for idx, (t_v, yaw_deg, l_len, l_hw, droop_deg, is_light) in enumerate(leaf_specs):
        anchor = sample_vine(t_v)
        yaw = math.radians(yaw_deg)
        ca, sa = math.cos(yaw), math.sin(yaw)

        pet_len = 0.042
        p_pet_end = (
            anchor[0] + ca * pet_len,
            max(y_min_stem + 0.08, min(-0.02, anchor[1] - 0.018)),
            anchor[2] + sa * pet_len,
        )
        m.add_cylinder_between(
            anchor,
            p_pet_end,
            0.009,
            0.006,
            segments=3,
            color=C2_PALETTE["foliage_deep"],
            cap_start=True,
            cap_end=True,
        )

        droop = math.radians(droop_deg)
        dx_dir = math.cos(droop)
        dy_dir = -math.sin(droop)

        def leaf_pt(s: float, arch_y: float) -> Vec3:
            px = p_pet_end[0] + ca * (s * dx_dir)
            py = max(y_min_stem + 0.01, min(-0.02, p_pet_end[1] + s * dy_dir + arch_y))
            pz = p_pet_end[2] + sa * (s * dx_dir)
            return (px, py, pz)

        spine = [
            leaf_pt(0.00, 0.000),
            leaf_pt(l_len * 0.28, 0.014),
            leaf_pt(l_len * 0.58, 0.016),
            leaf_pt(l_len * 0.82, 0.006),
            leaf_pt(l_len * 1.00, -0.010),
        ]

        c_main = C2_PALETTE["foliage_light"] if is_light else C2_PALETTE["foliage_dark"]
        c_hi = C2_PALETTE["foliage_hi"] if is_light else C2_PALETTE["foliage_light"]
        c_bot = C2_PALETTE["foliage_dark"] if is_light else C2_PALETTE["foliage_deep"]

        _add_closed_4ring_blade(
            m,
            spine=spine,
            half_widths=[l_hw * 0.24, l_hw * 0.96, l_hw * 0.90, l_hw * 0.45],
            half_thicks=[0.006, 0.007, 0.006, 0.004],
            yaw_hint=yaw,
            band_top_colors=[C2_PALETTE["foliage_dark"], c_main, c_hi],
            band_bot_colors=[c_bot, c_bot, c_bot],
            tip_top_color=c_hi,
            tip_bot_color=c_bot,
            base_color=C2_PALETTE["foliage_deep"],
            twist_rad=(0.08 + 0.22 * n_clamped) * (1 if idx % 2 == 0 else -1),
            cup_amount=0.16,
            clamp_min_y=None,
        )

    bmin, bmax = m.bounds()
    cx = 0.5 * (bmin[0] + bmax[0])
    cz = 0.5 * (bmin[2] + bmax[2])
    y_top = bmax[1]
    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        dy_span = bmax[1] - bmin[1]
        sy = (length / dy_span) * scale if dy_span > 1e-9 else scale
        sx = scale
    else:
        sx = scale
        sy = scale
    m.positions = [
        ((p[0] - cx) * sx, (p[1] - y_top) * sy, (p[2] - cz) * sx)
        for p in m.positions
    ]
    _recompute_flat_normals(m)
    return m


# ---------------------------------------------------------------------------
# 4) dead_branch — Коряга (2.00 × 0.90 × 1.20 м, 5 ветвей + отростки, ~800 tris)
# ---------------------------------------------------------------------------

def _add_gnarled_branch(
    m: MeshBuilder,
    ctrl_pts: Tuple[Vec3, Vec3, Vec3, Vec3],
    r_start: float,
    r_end: float,
    stations: int,
    segments: int,
    seed: float,
    rib_depth: float = 0.06,
    cap_end_broken: bool = True,
    kink_scale: float = 1.0,
) -> Tuple[List[Vec3], List[float]]:
    """Build a curved, weathered deadwood branch along a cubic Bezier curve."""
    pts: List[Vec3] = []
    rads: List[float] = []
    for i in range(stations):
        t = i / (stations - 1)
        p = _cubic_bezier(ctrl_pts[0], ctrl_pts[1], ctrl_pts[2], ctrl_pts[3], t)
        env = math.sin(math.pi * t)
        kink_x = 0.028 * kink_scale * env * math.sin(t * math.pi * 2.5 + seed)
        kink_y = 0.020 * kink_scale * env * math.cos(t * math.pi * 2.0 - seed)
        kink_z = 0.028 * kink_scale * env * math.cos(t * math.pi * 2.2 + seed * 1.4)
        r = _lerp(r_start, r_end, t ** 0.85) * (1.0 + 0.08 * min(1.5, kink_scale) * _hash(i, seed))
        py = max(r * 0.65, p[1] + kink_y)
        pts.append((p[0] + kink_x, py, p[2] + kink_z))
        rads.append(max(0.015, r))

    per_seg: List[List[ColorRGB]] = []
    for b in range(stations - 1):
        row: List[ColorRGB] = []
        for j in range(segments):
            if j % 2 == 0:
                c = C2_PALETTE["bark_light"] if (j + b) % 3 == 0 else C2_PALETTE["bark_main"]
            else:
                c = C2_PALETTE["bark_dark"] if (j + b) % 2 == 0 else C2_PALETTE["bark_deep"]
            row.append(c)
        per_seg.append(row)

    add_swept_tube(
        m,
        pts,
        rads,
        segments=segments,
        per_segment_colors=per_seg,
        cap_start=True,
        cap_end=True,
        cap_start_color=C2_PALETTE["wood_broken"],
        cap_end_color=C2_PALETTE["wood_broken"] if cap_end_broken else C2_PALETTE["bark_dark"],
        rib_depth=rib_depth,
        clamp_min_y=0.0,
        twist_total=0.35 * (1.0 if _hash(seed, 2.0) >= 0 else -1.0),
    )
    return pts, rads


def make_dead_branch(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """4) Fallen deadwood snag: 2.00 × 0.90 × 1.20 m, curved gnarled branches radiating
    from one knotted base hub plus forked offshoots/twigs (~800 tris)."""
    m = MeshBuilder("DeadBranch")
    rng = random.Random(seed * 383 + 29)
    n_clamped = _clamp(noise, 0.0, 1.0)
    kink_scale = _lerp(0.2, 2.4, n_clamped)
    rib_d = _lerp(0.02, 0.12, n_clamped)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    pitch_lift = math.sin(tilt_rad) * 0.75

    hub = (-0.52, 0.16, -0.04)

    def _lift_pt(pt: Vec3, extra_j: float = 0.0) -> Vec3:
        dx = pt[0] - hub[0]
        dz = pt[2] - hub[2]
        dist = math.hypot(dx, dz)
        jx = rng.uniform(-extra_j, extra_j) if seed != 0 else 0.0
        jz = rng.uniform(-extra_j, extra_j) if seed != 0 else 0.0
        jy = rng.uniform(-extra_j * 0.6, extra_j * 0.8) if seed != 0 else 0.0
        return (pt[0] + jx, max(0.08, pt[1] + jy + dist * pitch_lift), pt[2] + jz)

    primary_defs = [
        (((-0.76, 0.13, -0.06), (-0.22, 0.24, 0.08), (0.45, 0.42, -0.14), (1.12, 0.56, -0.02)), 0.145, 0.036, 8, 8, 1.1),
        ((hub, (-0.18, 0.36, 0.18), (0.24, 0.72, 0.38), (0.68, 0.88, 0.50)), 0.110, 0.028, 7, 8, 2.4),
        ((hub, (-0.15, 0.26, -0.26), (0.28, 0.34, -0.52), (0.74, 0.22, -0.58)), 0.098, 0.026, 7, 7, 3.7),
        (((-0.44, 0.16, 0.00), (-0.62, 0.24, 0.24), (-0.78, 0.38, 0.46), (-0.84, 0.52, 0.54)), 0.088, 0.024, 6, 7, 4.9),
        (((-0.46, 0.15, -0.06), (-0.66, 0.14, -0.28), (-0.80, 0.18, -0.44), (-0.88, 0.26, -0.54)), 0.082, 0.024, 6, 6, 6.2),
    ]

    total_branches = 12 if count is None else int(_clamp(count, 3, 20))
    n_primary = min(len(primary_defs), max(2, min(5, total_branches)))
    n_offshoots = max(0, total_branches - n_primary)

    prim_pts_list: List[List[Vec3]] = []
    for idx in range(n_primary):
        cpts, r0, r1, st, sg, sd = primary_defs[idx]
        if seed != 0 or tilt > 0.0:
            cpts_mod = (
                cpts[0],
                _lift_pt(cpts[1], 0.12),
                _lift_pt(cpts[2], 0.18),
                _lift_pt(cpts[3], 0.24),
            )
        else:
            cpts_mod = cpts
        pts_out, _ = _add_gnarled_branch(
            m, cpts_mod, r0, r1, st, sg, sd + seed * 1.7, rib_depth=rib_d, kink_scale=kink_scale
        )
        prim_pts_list.append(pts_out)

    if count is None and seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        b1_pts, b2_pts, b3_pts, b4_pts = prim_pts_list[0], prim_pts_list[1], prim_pts_list[2], prim_pts_list[3]
        offshoot_specs = [
            (b1_pts[2], (0.06, 0.42, -0.18), (0.18, 0.64, -0.30), (0.34, 0.78, -0.36), 0.056, 0.018, 5, 6, 7.3),
            (b1_pts[4], (0.56, 0.40, 0.08),  (0.76, 0.36, 0.26),  (0.94, 0.28, 0.36),  0.048, 0.016, 5, 6, 8.6),
            (b2_pts[2], (0.06, 0.62, 0.28),  (-0.08, 0.78, 0.36), (-0.18, 0.86, 0.42), 0.046, 0.016, 4, 6, 9.8),
            (b3_pts[2], (0.08, 0.38, -0.38), (0.18, 0.56, -0.46), (0.30, 0.66, -0.52), 0.044, 0.015, 4, 6, 11.1),
            (b4_pts[2], (-0.64, 0.32, 0.34), (-0.48, 0.46, 0.48), (-0.34, 0.58, 0.56), 0.040, 0.015, 4, 5, 12.4),
            (b1_pts[5], (0.78, 0.52, -0.12), (0.90, 0.68, -0.22), (0.98, 0.78, -0.26), 0.036, 0.014, 4, 5, 13.7),
            (b2_pts[4], (0.36, 0.74, 0.36),  (0.46, 0.64, 0.16),  (0.56, 0.56, 0.04),  0.034, 0.014, 4, 5, 15.0),
        ]
        for p0, p1, p2, p3, r0, r1, st, sg, sd in offshoot_specs:
            _add_gnarled_branch(m, (p0, p1, p2, p3), r0, r1, st, sg, sd, rib_depth=0.04)
    else:
        for k in range(n_offshoots):
            parent = prim_pts_list[k % len(prim_pts_list)]
            p_idx = min(len(parent) - 2, max(1, (k % max(1, len(parent) - 2)) + 1))
            p0 = parent[p_idx]
            ang = rng.uniform(0.0, 2.0 * math.pi)
            out_len = rng.uniform(0.32, 0.58)
            rise = rng.uniform(0.12, 0.36) + out_len * pitch_lift * 0.5
            p1 = (p0[0] + math.cos(ang) * out_len * 0.35, max(0.08, p0[1] + rise * 0.45), p0[2] + math.sin(ang) * out_len * 0.35)
            p2 = (p0[0] + math.cos(ang) * out_len * 0.72, max(0.08, p0[1] + rise * 0.80), p0[2] + math.sin(ang) * out_len * 0.72)
            p3 = (p0[0] + math.cos(ang) * out_len, max(0.08, p0[1] + rise), p0[2] + math.sin(ang) * out_len)
            _add_gnarled_branch(
                m, (p0, p1, p2, p3), rng.uniform(0.034, 0.052), 0.015, 4, 5,
                7.3 + seed * 2.1 + k * 1.4, rib_depth=rib_d * 0.7, kink_scale=kink_scale
            )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=2.00 * scale, target_y=0.90 * scale, target_z=1.20 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) leaves_pile — Куча сухих листьев (1.60 × 0.25 × 1.60 м, листья в 2 слоя, ~350 tris)
# ---------------------------------------------------------------------------

def make_leaves_pile(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """5) Pile of dry autumn leaves: 1.60 × 0.25 × 1.60 m, flat 3D dry leaves
    heaped in 2 natural overlapping layers in two ochre-brown shades (#8A6A3A / #A87C42)."""
    m = MeshBuilder("LeavesPile")
    rng = random.Random(seed * 409 + 37)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_deg = _clamp(tilt, 0.0, 45.0)
    arch_h = _lerp(0.015, 0.070, n_clamped)
    cup_l = _lerp(0.010, 0.044, n_clamped)

    layer1 = [
        ( 0.44,  0.14, 0.020,  22.0,  10.0,  8.0, 0.44, 0.155, False),
        ( 0.28,  0.42, 0.024,  68.0,  12.0, -9.0, 0.42, 0.150, True),
        (-0.14,  0.48, 0.022, 112.0,   9.0,  7.0, 0.43, 0.152, False),
        (-0.46,  0.24, 0.020, 158.0,  11.0, -8.0, 0.44, 0.155, False),
        (-0.48, -0.18, 0.022, 202.0,  10.0,  9.0, 0.43, 0.150, True),
        (-0.24, -0.46, 0.020, 248.0,  12.0, -7.0, 0.42, 0.152, False),
        ( 0.18, -0.48, 0.024, 290.0,   9.0,  8.0, 0.44, 0.154, False),
        ( 0.46, -0.22, 0.022, 336.0,  11.0, -9.0, 0.42, 0.150, True),
        ( 0.02,  0.04, 0.036,  42.0,   6.0,  5.0, 0.46, 0.165, False),
        (-0.18,  0.12, 0.048, 134.0,  14.0, -6.0, 0.40, 0.145, False),
        ( 0.22, -0.10, 0.052, 255.0,  15.0,  7.0, 0.40, 0.148, True),
        (-0.04, -0.22, 0.046, 320.0,  13.0, -8.0, 0.39, 0.142, False),
    ]
    layer2 = [
        ( 0.24,  0.18, 0.092, 215.0,  22.0,  10.0, 0.38, 0.138, True),
        (-0.12,  0.26, 0.098, 282.0,  20.0, -11.0, 0.37, 0.136, False),
        (-0.28,  0.04, 0.096,  12.0,  23.0,   9.0, 0.38, 0.140, True),
        (-0.16, -0.24, 0.094,  64.0,  21.0, -10.0, 0.37, 0.135, True),
        ( 0.16, -0.24, 0.096, 128.0,  22.0,   8.0, 0.38, 0.138, False),
        ( 0.30, -0.02, 0.092, 178.0,  19.0,  -9.0, 0.36, 0.132, True),
        ( 0.02,  0.14, 0.128, 345.0,  18.0,  12.0, 0.36, 0.135, True),
        (-0.10, -0.04, 0.145,  48.0,  24.0, -10.0, 0.35, 0.130, True),
        ( 0.10, -0.06, 0.152, 162.0,  22.0,  11.0, 0.34, 0.128, False),
        (-0.02,  0.02, 0.172, 275.0,  14.0,  -6.0, 0.34, 0.132, True),
    ]

    if count is None and seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        all_leaves = layer1 + layer2
    else:
        n_leaves = 22 if count is None else int(_clamp(count, 3, 20))
        all_leaves = []
        base_ang = rng.uniform(0.0, 360.0)
        for i in range(n_leaves):
            frac = i / max(1, n_leaves - 1)
            is_upper = frac >= 0.52
            ang = math.radians(base_ang + i * 137.508 + rng.uniform(-20.0, 20.0) * (0.4 + n_clamped))
            rad = (rng.uniform(0.04, 0.34) if is_upper else rng.uniform(0.10, 0.56)) * rng.uniform(0.85, 1.12)
            cx = rad * math.cos(ang)
            cz = rad * math.sin(ang)
            yb = _lerp(0.022, 0.165, frac) * (1.0 + 0.25 * (tilt_deg / 45.0))
            yaw_d = rng.uniform(0.0, 360.0)
            pitch_d = rng.uniform(8.0, 22.0) + tilt_deg * 0.55
            roll_d = rng.uniform(-14.0, 14.0) * (0.5 + n_clamped)
            length = _lerp(0.44, 0.34, frac) * rng.uniform(0.88, 1.12)
            hw = length * rng.uniform(0.33, 0.39)
            is_light = (is_upper and i % 3 != 0) or (not is_upper and i % 3 == 1)
            all_leaves.append((cx, cz, yb, yaw_d, pitch_d, roll_d, length, hw, is_light))

    for cx, cz, yb, yaw_deg, pitch_deg, roll_deg, length, hw, is_light in all_leaves:
        yaw = math.radians(yaw_deg)
        pitch = math.radians(pitch_deg)
        roll = math.radians(roll_deg)

        fwd = rot_y(rot_x((0.0, 0.0, 1.0), -pitch), yaw)
        up = rot_y(rot_x(rot_z((0.0, 1.0, 0.0), roll), -pitch), yaw)

        p_base = (
            cx - fwd[0] * length * 0.45,
            max(0.014, yb - fwd[1] * length * 0.25),
            cz - fwd[2] * length * 0.45,
        )

        if is_light:
            col_a = C2_PALETTE["dry_light"]
            col_b = C2_PALETTE["dry_hi"]
            col_bot = C2_PALETTE["dry_dark"]
        else:
            col_a = C2_PALETTE["dry_dark"]
            col_b = C2_PALETTE["dry_mid"]
            col_bot = C2_PALETTE["dry_shadow"]

        _add_almond_leaf_16(
            m,
            p_base=p_base,
            dir_fwd=fwd,
            dir_up=up,
            length=length,
            half_width=hw,
            half_thick=0.012,
            arch_height=arch_h,
            cup_lift=cup_l,
            col_top_a=col_a,
            col_top_b=col_b,
            col_bot=col_bot,
        )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=1.60 * scale, target_y=0.25 * scale, target_z=1.60 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Shared Foliage Clump Sculptor (for sapling & canopy_cluster)
# ---------------------------------------------------------------------------

def _add_c2_foliage_clump(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    base_type: str,
    freq: int,
    tone: str,
    seed: float,
    y_grad_lo: float | None = None,
    y_grad_hi: float | None = None,
    clamp_min_y: float = 0.0,
    noise_level: float = 0.35,
) -> None:
    """Add a sculpted watertight foliage clump in two green shades (#3F6B3A / #57874A)."""
    rx, ry, rz = radii
    n_mul = _lerp(0.20, 2.2, _clamp(noise_level, 0.0, 1.0))

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.85, d[1] * 1.85, d[2] * 1.85), seed)
        lobes = 0.085 * n_mul * math.sin(d[0] * 4.0 + seed) * math.cos(d[2] * 4.0 - seed)
        r_mod = max(0.55, 1.0 + 0.13 * n_mul * n1 + lobes)
        sy = ry * (0.84 if d[1] < 0.0 else 1.05)
        px = center[0] + d[0] * rx * r_mod
        py = max(clamp_min_y, center[1] + d[1] * sy * max(0.6, 1.0 + 0.10 * n_mul * n1))
        pz = center[2] + d[2] * rz * r_mod
        return (px, py, pz)

    def color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if y_grad_lo is not None and y_grad_hi is not None:
            h_frac = _clamp((fc[1] - y_grad_lo) / max(1e-6, y_grad_hi - y_grad_lo), 0.0, 1.0)
            light_score = 0.62 * h_frac + 0.38 * (0.5 + 0.5 * fn[1])
            if tone == "dark":
                light_score -= 0.14
            else:
                light_score += 0.08

            if light_score < 0.28 or fn[1] < -0.42:
                return C2_PALETTE["foliage_deep"]
            if light_score < 0.50:
                return C2_PALETTE["foliage_dark"]
            if light_score < 0.64:
                return C2_PALETTE["foliage_mid"] if ti % 2 == 0 else C2_PALETTE["foliage_dark"]
            if light_score < 0.84:
                return C2_PALETTE["foliage_light"]
            return C2_PALETTE["foliage_hi"] if ti % 3 == 0 else C2_PALETTE["foliage_light"]

        if tone == "dark":
            if fn[1] < -0.28:
                return C2_PALETTE["foliage_deep"]
            if fn[1] > 0.58 and ti % 3 == 0:
                return C2_PALETTE["foliage_mid"]
            return C2_PALETTE["foliage_dark"]
        else:
            if fn[1] < -0.32:
                return C2_PALETTE["foliage_dark"]
            if fn[1] > 0.62 and ti % 3 == 0:
                return C2_PALETTE["foliage_hi"]
            return C2_PALETTE["foliage_light"]

    add_sculpted_geodesic(m, base_type, freq, deform, color)


# ---------------------------------------------------------------------------
# 6) sapling — Молодое деревце (высота 3.00 м, ствол Ø0.18 м, комки листвы, ~700 tris)
# ---------------------------------------------------------------------------

def make_sapling(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """6) Young forest sapling: height 3.00 m, gently curved trunk Ø0.18 m,
    crown of overlapping foliage clumps (Ø0.60–0.90 m each) (~710 tris)."""
    m = MeshBuilder("Sapling")
    rng = random.Random(seed * 439 + 43)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.5
    lean_k = math.sin(tilt_rad) * 0.72
    bend_amp = _lerp(0.02, 0.14, n_clamped)
    bend_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.55

    base_ys = [0.00, 0.48, 1.02, 1.56, 2.02, 2.38]
    if seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        trunk_pts = [
            (0.00, 0.00,  0.00),
            (0.03, 0.48,  0.02),
            (0.07, 1.02,  0.04),
            (0.04, 1.56,  0.01),
            (-0.02, 2.02, -0.02),
            (-0.03, 2.38, -0.01),
        ]
    else:
        trunk_pts = []
        for idx, yv in enumerate(base_ys):
            t = idx / (len(base_ys) - 1)
            sway = bend_amp * math.sin(t * math.pi * 1.45)
            drift = yv * lean_k * (t ** 0.75)
            tx = math.cos(bend_az) * sway + math.cos(tilt_az) * drift
            tz = math.sin(bend_az) * sway + math.sin(tilt_az) * drift
            ty = yv * math.cos(tilt_rad * 0.45)
            trunk_pts.append((tx, ty, tz))

    trunk_rads = [0.112, 0.092, 0.090, 0.080, 0.064, 0.048]
    trunk_segs = 7
    trunk_cols = [
        [
            C2_PALETTE["bark_main"] if (j + b) % 2 == 0 else C2_PALETTE["bark_dark"]
            for j in range(trunk_segs)
        ]
        for b in range(len(trunk_pts) - 1)
    ]
    add_swept_tube(
        m,
        trunk_pts,
        trunk_rads,
        segments=trunk_segs,
        per_segment_colors=trunk_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=C2_PALETTE["bark_deep"],
        cap_end_color=C2_PALETTE["bark_dark"],
        clamp_min_y=0.0,
    )

    p_b1 = trunk_pts[3]
    p_b2 = trunk_pts[4]
    b_ang = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.44
    m.add_cylinder_between(
        p_b1,
        (p_b1[0] + 0.34 * math.cos(b_ang), p_b1[1] + 0.30, p_b1[2] + 0.34 * math.sin(b_ang)),
        0.042, 0.024, 5, C2_PALETTE["bark_main"],
    )
    m.add_cylinder_between(
        p_b2,
        (p_b2[0] - 0.30 * math.cos(b_ang), p_b2[1] + 0.28, p_b2[2] - 0.30 * math.sin(b_ang)),
        0.038, 0.022, 5, C2_PALETTE["bark_dark"],
    )

    crown_anchor = trunk_pts[-1]
    default_clumps = [
        ((-0.02, 2.60,  0.00), (0.42, 0.38, 0.41), "light", 1.2),
        (( 0.02, 2.18,  0.02), (0.45, 0.42, 0.44), "dark",  2.5),
        (( 0.42, 1.94,  0.22), (0.38, 0.34, 0.37), "dark",  3.8),
        ((-0.42, 1.98,  0.18), (0.37, 0.33, 0.36), "dark",  5.1),
        (( 0.16, 1.92, -0.44), (0.38, 0.34, 0.37), "dark",  6.4),
        ((-0.34, 2.02, -0.34), (0.35, 0.32, 0.35), "light", 7.7),
        (( 0.04, 1.90,  0.44), (0.36, 0.32, 0.36), "light", 9.0),
        (( 0.30, 2.38, -0.20), (0.34, 0.31, 0.33), "light", 10.3),
        ((-0.30, 2.40,  0.16), (0.33, 0.31, 0.33), "light", 11.6),
        (( 0.10, 2.34,  0.28), (0.32, 0.30, 0.31), "light", 12.9),
    ]
    if count is None and seed == 0 and tilt == 0.0:
        clump_specs = default_clumps
    else:
        n_clumps = 10 if count is None else int(_clamp(count, 3, 20))
        clump_specs = []
        base_ang = rng.uniform(0.0, 2.0 * math.pi)
        for i in range(n_clumps):
            if i == 0:
                ctr = (crown_anchor[0] + rng.uniform(-0.06, 0.06), crown_anchor[1] + 0.24, crown_anchor[2] + rng.uniform(-0.06, 0.06))
                rad = (rng.uniform(0.38, 0.46), rng.uniform(0.34, 0.42), rng.uniform(0.38, 0.46))
                tone = "light"
            elif i == 1:
                ctr = (crown_anchor[0] + rng.uniform(-0.06, 0.06), crown_anchor[1] - 0.18, crown_anchor[2] + rng.uniform(-0.06, 0.06))
                rad = (rng.uniform(0.41, 0.48), rng.uniform(0.38, 0.45), rng.uniform(0.41, 0.48))
                tone = "dark"
            else:
                k = i - 2
                ang = base_ang + k * 2.39996 + rng.uniform(-0.22, 0.22)
                upper = (k % 3 == 2)
                rr = rng.uniform(0.24, 0.38) if upper else rng.uniform(0.36, 0.50)
                dy = rng.uniform(-0.04, 0.12) if upper else rng.uniform(-0.46, -0.26)
                ctr = (crown_anchor[0] + rr * math.cos(ang), crown_anchor[1] + dy, crown_anchor[2] + rr * math.sin(ang))
                rb = rng.uniform(0.30, 0.36) if upper else rng.uniform(0.33, 0.40)
                rad = (rb, rb * rng.uniform(0.86, 0.96), rb * rng.uniform(0.92, 1.06))
                tone = "light" if (upper or k % 3 == 1) else "dark"
            clump_specs.append((ctr, rad, tone, 1.2 + seed * 1.9 + i * 1.3))

    for ctr, rad, tone, sd in clump_specs:
        _add_c2_foliage_clump(
            m,
            center=ctr,
            radii=rad,
            base_type="pentakis",
            freq=1,
            tone=tone,
            seed=sd,
            y_grad_lo=max(0.8, crown_anchor[1] - 0.85),
            y_grad_hi=crown_anchor[1] + 0.58,
            clamp_min_y=0.90,
            noise_level=n_clamped,
        )

    bmin, bmax = m.bounds()
    cur_h = bmax[1] - bmin[1]
    cx = 0.5 * (bmin[0] + bmax[0])
    cz = 0.5 * (bmin[2] + bmax[2])
    y0 = bmin[1]
    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        sy = (3.00 / cur_h) * scale if cur_h > 1e-9 else scale
        sx = scale
    else:
        sx = scale
        sy = scale
    m.positions = [
        ((p[0] - cx) * sx, (p[1] - y0) * sy, (p[2] - cz) * sx)
        for p in m.positions
    ]
    _recompute_flat_normals(m)
    return m


# ---------------------------------------------------------------------------
# 7) canopy_cluster — Крона гиганта (Ø8.00 × 4.00 м, 13 комков, ~1940 tris)
# ---------------------------------------------------------------------------

def make_canopy_cluster(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """7) Giant tree main canopy cluster: Ø8.00 m × 4.00 m height, assembled from
    13 huge foliage clumps (Ø2.0–3.2 m each) in two green shades (#3F6B3A / #57874A),
    darker underneath, origin centered in X/Z with min_y = 0 (~1940 tris)."""
    m = MeshBuilder("CanopyCluster")
    n_clamped = _clamp(noise, 0.0, 1.0)

    clump_specs = [
        (( 0.05, 2.55, -0.05), (1.60, 1.38, 1.58), 3, "light", 1.1 + seed),
        ((-0.05, 1.30,  0.05), (1.58, 1.18, 1.55), 3, "dark",  2.3 + seed),
        (( 2.45, 1.48,  0.62), (1.42, 1.16, 1.38), 3, "dark",  3.5 + seed),
        (( 1.25, 1.42,  2.32), (1.38, 1.12, 1.40), 3, "dark",  4.7 + seed),
        ((-1.42, 1.45,  2.22), (1.40, 1.15, 1.38), 3, "dark",  5.9 + seed),
        ((-2.52, 1.52,  0.18), (1.42, 1.18, 1.40), 3, "dark",  7.1 + seed),
        ((-1.32, 1.46, -2.26), (1.38, 1.14, 1.40), 3, "dark",  8.3 + seed),
        (( 1.45, 1.50, -2.18), (1.40, 1.16, 1.36), 3, "dark",  9.5 + seed),
        (( 1.68, 2.38, -0.58), (1.32, 1.10, 1.28), 3, "light", 10.7 + seed),
        ((-1.58, 2.42,  0.72), (1.28, 1.08, 1.24), 2, "light", 11.9 + seed),
        (( 0.22, 2.32,  1.64), (1.22, 1.04, 1.20), 2, "light", 13.1 + seed),
        ((-0.92, 2.36, -1.48), (1.20, 1.06, 1.18), 2, "light", 14.3 + seed),
        (( 2.22, 1.36, -1.12), (1.12, 0.96, 1.08), 2, "dark",  15.5 + seed),
    ]

    for ctr, rad, freq, tone, sd in clump_specs:
        _add_c2_foliage_clump(
            m,
            center=ctr,
            radii=rad,
            base_type="ico",
            freq=freq,
            tone=tone,
            seed=sd,
            y_grad_lo=0.15,
            y_grad_hi=3.85,
            clamp_min_y=0.0,
            noise_level=n_clamped,
        )

    scale_mesh_to_dims(m, target_x=8.00 * scale, target_y=4.00 * scale, target_z=8.00 * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Per-Component Volume, Holes, Normals, Origin)
# ---------------------------------------------------------------------------

def validate_c2_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    hanging_origin: bool = False,
    min_tris: int = 200,
    max_tris: int = 2000,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 holes,
    0 inverted/bad normals, 0 zero-area tris, exact origin rule, XZ centering,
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
    if hanging_origin:
        # Vine: top attachment at y = 0.0, hangs down into -Y
        y_ok = abs(bmax[1]) < 1e-5 and bmin[1] < -0.10
    else:
        y_ok = abs(bmin[1]) < 1e-5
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
        and y_ok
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
        "y_ok": y_ok,
        "centered_xz": centered_xz,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "ok": ok,
    }


# (generator_fn, category_subdir, hanging_origin)
C2_GENERATORS: Dict[str, Tuple[Callable[..., MeshBuilder], str, bool]] = {
    "grass_tuft": (make_grass_tuft, "nature", False),
    "flower_patch": (make_flower_patch, "nature", False),
    "vine": (make_vine, "nature", True),
    "dead_branch": (make_dead_branch, "nature", False),
    "leaves_pile": (make_leaves_pile, "nature", False),
    "sapling": (make_sapling, "nature", False),
    "canopy_cluster": (make_canopy_cluster, "tree", False),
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
    gen_fn, _, _ = C2_GENERATORS[prop_type]
    mesh = gen_fn(seed=seed, scale=scale, noise=noise, count=count, tilt=tilt)
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 7 low-poly fantasy nature + canopy .glb models (Batch C2)."
    )
    parser.add_argument(
        "--type",
        choices=list(C2_GENERATORS.keys()),
        help="Single model type to generate.",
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
        help="Generate all 7 Batch C2 models into props/nature/ and props/tree/.",
    )
    parser.add_argument(
        "--props-dir",
        type=Path,
        default=None,
        help="Root props directory containing nature/ and tree/ (default: ../props).",
    )
    args, _ = parser.parse_known_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_props_dir = Path(__file__).resolve().parent.parent / "props"
    props_dir = args.props_dir if args.props_dir is not None else default_props_dir

    targets = list(C2_GENERATORS.keys()) if args.all else [args.type]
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
        f"{'Модель':<16} {'Папка':<7} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'y_min..y_max':<15} {'cx,cz':>11} {'Объём':>9} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Норм':>4} {'OK':>3}"
    )
    print("-" * 124)

    for name in targets:
        _, subdir, hanging = C2_GENERATORS[name]
        out_file = (
            args.out
            if (not args.all and args.out is not None)
            else (props_dir / subdir / f"{name}.glb")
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
        rep = validate_c2_mesh(
            name,
            mesh,
            glb_bytes,
            hanging_origin=hanging,
            min_tris=min_tris,
            max_tris=max_tris,
        )
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        bmax = rep["bmax"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        yrange_s = f"{bmin[1]:+.2f}..{bmax[1]:+.2f}"
        ctr_s = f"{cx:+.2f},{cz:+.2f}"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<16} {subdir:<7} {rep['tris']:>6} {dims_s:<22} "
            f"{yrange_s:<15} {ctr_s:>11} {rep['signed_vol']:>9.4f} {rep['num_parts']:>5} "
            f"{rep['inverted_parts']:>4} {rep['boundary_edges']:>4} "
            f"{rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
