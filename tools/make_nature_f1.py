#!/usr/bin/env python3
"""Procedural low-poly fantasy forest terrain & big nature generator (Batch F1).

Generates 16 watertight, flat-shaded .glb models (6 types x 2-3 silhouette-distinct
variants) with COLOR_0 vertex colors (no textures, no UVs) in meters, Y up, facing +Z,
min_y = 0.0, centered in X/Z, all saved in props/nature/:

  1) rock_outcrop_01..03     (2.5-3.5 x 1.5-2.0 x 2.0-3.0 m, ~1200 tris)
  2) cliff_chunk_01..02      (3.5-4.5 x 2.5-3.5 x 3.0-4.0 m, ~1600 tris)
  3) fallen_log_mossy_01..03 (L 3.5-5.0 m, D 0.8-1.1 m, ~1000 tris)
  4) stump_hollow_01..03     (D 0.9-1.2 m, H 0.7-1.0 m, ~900 tris)
  5) tree_young_01..03       (H 3.0-4.5 m, trunk D 0.15-0.25 m, ~1100 tris)
  6) anthill_01..02          (D 1.0-1.4 m, H 0.6-0.9 m, ~700 tris)

CLI supports both variant names (--type rock_outcrop_01, etc.) and base type names
(--type rock_outcrop, etc.) plus --seed, --scale, --noise, --count, --tilt, --out, --all.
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
)
from make_tree import (  # noqa: E402
    add_ringed_cap,
    add_swept_tube,
    compute_bishop_frames,
    make_growth_ring_specs,
)

# ---------------------------------------------------------------------------
# Batch F1 Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Stone: #7A7A72 / #5F6259 | Moss: #4E6B3A / #5C8A47
# Bark: #4A3524 / #5B4430  | Cut wood: #C9A978 | Earth: #6B5A42
# ---------------------------------------------------------------------------

F1_PALETTE: Dict[str, ColorRGB] = {
    # Stone (#7A7A72 / #5F6259)
    "stone_hi": hex_to_linear("#8A8A82"),
    "stone_light": hex_to_linear("#7A7A72"),
    "stone_mid": hex_to_linear("#6C6E65"),
    "stone_dark": hex_to_linear("#5F6259"),
    "stone_deep": hex_to_linear("#4B4E46"),
    "stone_crack": hex_to_linear("#383B35"),
    # Moss (#4E6B3A / #5C8A47)
    "moss_deep": hex_to_linear("#3B542B"),
    "moss_dark": hex_to_linear("#4E6B3A"),
    "moss_mid": hex_to_linear("#557A40"),
    "moss_light": hex_to_linear("#5C8A47"),
    "moss_hi": hex_to_linear("#6D9B55"),
    # Bark (#4A3524 / #5B4430)
    "bark_deep": hex_to_linear("#37271A"),
    "bark_dark": hex_to_linear("#4A3524"),
    "bark_mid": hex_to_linear("#533D2A"),
    "bark_light": hex_to_linear("#5B4430"),
    "bark_hi": hex_to_linear("#6C533C"),
    "hollow_dark": hex_to_linear("#261910"),
    "hollow_mid": hex_to_linear("#362518"),
    # Cut wood (#C9A978)
    "wood_cut": hex_to_linear("#C9A978"),
    "wood_cut_alt": hex_to_linear("#BEA070"),
    "wood_ring": hex_to_linear("#A48559"),
    "wood_pith": hex_to_linear("#8B6D47"),
    # Earth (#6B5A42)
    "earth_deep": hex_to_linear("#4A3E2D"),
    "earth_dark": hex_to_linear("#5B4C38"),
    "earth_main": hex_to_linear("#6B5A42"),
    "earth_light": hex_to_linear("#7C6A50"),
    "earth_hi": hex_to_linear("#8C795D"),
    "tunnel_dark": hex_to_linear("#241C14"),
    # Foliage (tree_young, harmonized with forest moss/green palette)
    "foliage_deep": hex_to_linear("#365229"),
    "foliage_dark": hex_to_linear("#4E6B3A"),
    "foliage_mid": hex_to_linear("#547B41"),
    "foliage_light": hex_to_linear("#5C8A47"),
    "foliage_hi": hex_to_linear("#6D9D55"),
    # Small log mushrooms (fallen_log_mossy_02)
    "mush_cap_dark": hex_to_linear("#A3422E"),
    "mush_cap_main": hex_to_linear("#C8553D"),
    "mush_cap_hi": hex_to_linear("#DA6B52"),
    "mush_gill": hex_to_linear("#CBB99B"),
    "mush_stem": hex_to_linear("#E4D8BF"),
    # Dry leaves (anthill)
    "leaf_dry_dark": hex_to_linear("#7B5E34"),
    "leaf_dry": hex_to_linear("#967340"),
}


# ---------------------------------------------------------------------------
# Shared Sculpting & Organic Geometry Helpers
# ---------------------------------------------------------------------------

def _xform_ypr(p: Vec3, yaw: float, pitch: float, roll: float) -> Vec3:
    q = rot_z(p, roll)
    q = rot_x(q, pitch)
    q = rot_y(q, yaw)
    return q


def _make_rock_planes(
    rng: random.Random,
    n_planes: int,
    sharpness: float = 0.06,
    dist_lo: float = 0.72,
    dist_hi: float = 1.05,
    flat_bottom: bool = True,
) -> List[Tuple[Vec3, float]]:
    """Create random cleavage planes for crisp faceted low-poly boulders/crags."""
    planes: List[Tuple[Vec3, float]] = []
    if flat_bottom:
        planes.append(((0.0, -1.0, 0.0), 0.72))
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n_planes):
        t = (i + 0.5) / max(1, n_planes)
        y = _lerp(-0.45, 0.96, t)
        r_xy = math.sqrt(max(0.0, 1.0 - y * y))
        ang = i * golden + rng.uniform(-0.35, 0.35)
        n = v_norm((r_xy * math.cos(ang), y, r_xy * math.sin(ang)))
        dist = rng.uniform(dist_lo, dist_hi)
        planes.append((n, dist))
    return planes


def _add_faceted_rock(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float,
    pitch: float,
    roll: float,
    seed: float,
    base: str = "ico",
    freq: int = 2,
    n_planes: int = 11,
    smoothness: float = 0.055,
    noise_amp: float = 0.12,
    taper_top: float = 0.0,
    skew_x: float = 0.0,
    clamp_min_y: float = 0.0,
    moss_top_thresh: float | None = None,
    dark_bias: float = 0.0,
) -> None:
    """Add a closed, faceted, cleaved low-poly stone chunk (watertight geodesic)."""
    rng = random.Random(int(round(seed * 1000)) + 17)
    planes = _make_rock_planes(rng, n_planes=n_planes, dist_lo=0.70, dist_hi=1.02)
    rx, ry, rz = radii

    def deform(d: Vec3) -> Vec3:
        r_clip = _clip_rock_radius(d, planes, smoothness=smoothness)
        n_val = _trig_noise3((d[0] * 1.4, d[1] * 1.4, d[2] * 1.4), seed=seed)
        r_eff = max(0.35, r_clip * (1.0 + noise_amp * n_val))
        lx = d[0] * r_eff * rx
        ly = d[1] * r_eff * ry
        lz = d[2] * r_eff * rz
        # Optional crag spire taper & lean
        h_frac = _clamp((d[1] + 1.0) * 0.5, 0.0, 1.0)
        if abs(taper_top) > 1e-5:
            scale_xz = max(0.28, 1.0 - taper_top * (h_frac ** 1.35))
            lx *= scale_xz
            lz *= scale_xz
        if abs(skew_x) > 1e-5:
            lx += skew_x * (h_frac ** 1.2) * ry
        w = v_add(center, _xform_ypr((lx, ly, lz), yaw, pitch, roll))
        if w[1] < clamp_min_y:
            w = (w[0], clamp_min_y, w[2])
        return w

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        up = fn[1]
        jit = _hash(ti * 1.7, seed + 3.1)
        if moss_top_thresh is not None and up > moss_top_thresh + 0.06 * jit and fc[1] > clamp_min_y + 0.25:
            return F1_PALETTE["moss_light"] if (up > moss_top_thresh + 0.18 and jit > -0.1) else F1_PALETTE["moss_dark"]
        val = up * 0.65 + 0.15 * jit - dark_bias
        if val > 0.42:
            return F1_PALETTE["stone_hi"] if jit > 0.25 else F1_PALETTE["stone_light"]
        if val > 0.12:
            return F1_PALETTE["stone_light"] if jit > 0.0 else F1_PALETTE["stone_mid"]
        if val > -0.22:
            return F1_PALETTE["stone_dark"] if jit > -0.25 else F1_PALETTE["stone_mid"]
        return F1_PALETTE["stone_deep"]

    add_sculpted_geodesic(m, base, freq, deform, color_fn)


def _add_moss_patch(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float = 0.0,
    pitch: float = 0.0,
    roll: float = 0.0,
    seed: float = 1.0,
    freq: int = 2,
    flatten_top: float = 0.0,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a watertight organic moss pillow (#4E6B3A / #5C8A47)."""
    rx, ry, rz = radii

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.9, d[1] * 1.7, d[2] * 1.9), seed=seed)
        bump = 1.0 + 0.15 * n1
        lx = d[0] * rx * bump
        lz = d[2] * rz * bump
        if d[1] < 0.0:
            ly = d[1] * ry * 0.42
        else:
            ly = d[1] * ry * bump
            if flatten_top > 0.0:
                cap_h = ry * (1.0 - 0.55 * flatten_top)
                ly = min(ly, cap_h + 0.18 * max(0.0, ly - cap_h))
        w = v_add(center, _xform_ypr((lx, ly, lz), yaw, pitch, roll))
        if w[1] < clamp_min_y:
            w = (w[0], clamp_min_y, w[2])
        return w

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        jit = _hash(ti * 2.1, seed + 5.7)
        if fn[1] > 0.55:
            return F1_PALETTE["moss_hi"] if jit > 0.35 else F1_PALETTE["moss_light"]
        if fn[1] > 0.05:
            return F1_PALETTE["moss_mid"] if jit > 0.0 else F1_PALETTE["moss_dark"]
        return F1_PALETTE["moss_deep"]

    add_sculpted_geodesic(m, "ico", freq, deform, color_fn)


def _add_foliage_clump(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    seed: float,
    base: str = "pentakis",
    freq: int = 1,
    tone: str = "mid",
    noise_level: float = 0.35,
    y_lo: float = 1.2,
    y_hi: float = 4.0,
    clamp_min_y: float = 0.8,
) -> None:
    """Add a chunky stylized low-poly canopy foliage clump."""
    rx, ry, rz = radii
    amp = _lerp(0.08, 0.24, _clamp(noise_level, 0.0, 1.0))

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.8, d[1] * 1.8, d[2] * 1.8), seed=seed)
        lobe = 1.0 + amp * n1 + 0.08 * math.sin(d[0] * 4.0 + seed) * math.cos(d[2] * 4.0 - seed)
        lx = d[0] * rx * lobe
        lz = d[2] * rz * lobe
        ly = d[1] * ry * (lobe * (0.78 if d[1] < 0.0 else 1.04))
        wx = center[0] + lx
        wy = max(clamp_min_y, center[1] + ly)
        wz = center[2] + lz
        return (wx, wy, wz)

    def color_fn(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        h_t = _clamp((fc[1] - y_lo) / max(0.1, y_hi - y_lo), 0.0, 1.0)
        jit = _hash(ti * 1.9, seed + 2.3)
        score = fn[1] * 0.55 + h_t * 0.45 + 0.12 * jit
        if tone == "light":
            score += 0.14
        elif tone == "dark":
            score -= 0.14
        if score > 0.78:
            return F1_PALETTE["foliage_hi"]
        if score > 0.48:
            return F1_PALETTE["foliage_light"]
        if score > 0.22:
            return F1_PALETTE["foliage_mid"]
        if score > -0.08:
            return F1_PALETTE["foliage_dark"]
        return F1_PALETTE["foliage_deep"]

    add_sculpted_geodesic(m, base, freq, deform, color_fn)


def _apply_tilt_mesh(m: MeshBuilder, tilt_deg: float, seed: int) -> None:
    """Apply subtle global tilt (around ground base) when user adjusts panel tilt slider."""
    t_clamped = _clamp(tilt_deg, 0.0, 45.0)
    if t_clamped < 1e-4:
        return
    rad = math.radians(t_clamped * 0.55)
    az = (seed * 1.6180339) % (2.0 * math.pi)
    c_az, s_az = math.cos(az), math.sin(az)
    new_pos: List[Vec3] = []
    for p in m.positions:
        # Rotate into azimuth frame, pitch around Z, rotate back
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
    """Triangulate a star-shaped closed ring around `center` with guaranteed outward winding."""
    pts = list(ring) if is_top else list(reversed(ring))
    n = len(pts)
    for j in range(n):
        m.add_tri(center, pts[j], pts[(j + 1) % n], color)


# ---------------------------------------------------------------------------
# 1) rock_outcrop (3 variants: 2.5-3.5 x 1.5-2.0 x 2.0-3.0 m, ~1200 tris)
# ---------------------------------------------------------------------------

def make_rock_outcrop(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Jagged rock outcrop made of 4-6 fused angular crag rocks (~1200 tris).

    Variant 1: Raw jagged 5-rock granite crag ridge (3.15 x 1.84 x 2.38 m)
    Variant 2: Moss-draped twin-peak chunky massif (2.68 x 1.96 x 2.86 m)
    Variant 3: Sweeping low sawtooth slanted rock fins (3.42 x 1.58 x 2.08 m)
    """
    m = MeshBuilder(f"RockOutcrop_{variant:02d}")
    rng = random.Random(seed * 401 + variant * 79 + 11)
    n_clamped = _clamp(noise, 0.0, 1.0)
    n_amp = _lerp(0.05, 0.22, n_clamped)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        # Jagged toothy 5-spire granite crag + 2 low flank shards = 1240 tris
        target_dims = (3.15, 1.84, 2.38)
        rock_specs = [
            # (center, radii, yaw, pitch, roll, base, freq, taper, skew, dark_bias)
            ((0.08, 0.84, -0.04), (0.86, 1.18, 0.78),  0.22,  0.08, -0.14, "pentakis", 2, 0.44,  0.18, 0.00),
            ((-0.88, 0.66, 0.16), (0.76, 0.96, 0.72), -0.48,  0.10,  0.16, "pentakis", 2, 0.40, -0.14, 0.04),
            ((0.92, 0.56, 0.24),  (0.74, 0.82, 0.68),  0.65, -0.08, -0.22, "pentakis", 2, 0.38,  0.20, 0.05),
            ((-0.18, 0.44, 0.72), (0.78, 0.66, 0.62),  0.12,  0.16,  0.06, "ico",      3, 0.28,  0.06, 0.08),
            ((0.16, 0.52, -0.76), (0.82, 0.74, 0.64), -0.30, -0.12, -0.08, "ico",      3, 0.32, -0.06, 0.10),
            ((-1.26, 0.28, -0.32), (0.52, 0.44, 0.50), 0.80,  0.05,  0.18, "ico",      2, 0.22, -0.10, 0.12),
            ((1.28, 0.26, -0.26), (0.50, 0.42, 0.48), -0.75, -0.06, -0.16, "ico",      2, 0.25,  0.12, 0.12),
        ]
        moss_specs: List[Tuple[Vec3, Vec3, float, float, float]] = []
    elif variant == 2:
        # Chunky twin-peak boulder massif with moss cushions draped on top = 1240 tris
        target_dims = (2.68, 1.96, 2.86)
        rock_specs = [
            ((-0.34, 0.88, -0.22), (0.88, 1.18, 0.90),  0.18,  0.05,  0.06, "ico",      3, 0.24, -0.06, 0.02),
            ((0.46, 0.76, 0.36),   (0.84, 1.02, 0.86), -0.42, -0.06, -0.10, "ico",      3, 0.22,  0.08, 0.00),
            ((-0.44, 0.54, 0.82),  (0.76, 0.72, 0.74),  0.55,  0.12,  0.08, "ico",      3, 0.18,  0.00, 0.06),
            ((0.32, 0.56, -0.88),  (0.80, 0.76, 0.72), -0.60, -0.10, -0.05, "ico",      3, 0.20,  0.04, 0.08),
            ((0.92, 0.36, -0.18),  (0.56, 0.50, 0.62),  0.32,  0.04, -0.12, "pentakis", 1, 0.16,  0.08, 0.10),
            ((-0.94, 0.34, 0.22),  (0.54, 0.48, 0.60), -0.28, -0.05,  0.14, "pentakis", 1, 0.15, -0.08, 0.10),
        ]
        # 5 lush moss cushions draped over the upper rock ledges (5 x 80 = 400 tris)
        moss_specs = [
            ((-0.32, 1.72, -0.22), (0.56, 0.22, 0.52),  0.20,  0.10,  0.08),
            ((0.44, 1.48, 0.36),   (0.52, 0.20, 0.48), -0.35, -0.12, -0.10),
            ((-0.40, 1.06, 0.78),  (0.46, 0.18, 0.42),  0.40,  0.18,  0.05),
            ((0.30, 1.12, -0.80),  (0.48, 0.18, 0.40), -0.50, -0.16, -0.04),
            ((0.06, 1.24, 0.08),   (0.42, 0.18, 0.44),  0.12,  0.06, -0.08),
        ]
    else:
        # Variant 3: Sweeping low sawtooth slanted rock fins (dragon-teeth ridge) = 1200 tris
        target_dims = (3.42, 1.58, 2.08)
        rock_specs = [
            ((-1.08, 0.58, 0.06),  (0.84, 0.92, 0.68),  0.14,  0.06, -0.32, "pentakis", 2, 0.48,  0.28, 0.02),
            ((-0.18, 0.74, -0.10), (0.92, 1.08, 0.76), -0.12, -0.05, -0.28, "pentakis", 2, 0.50,  0.30, 0.00),
            ((0.76, 0.64, 0.14),   (0.88, 0.96, 0.72),  0.26,  0.08, -0.34, "pentakis", 2, 0.46,  0.32, 0.04),
            ((1.44, 0.40, -0.06),  (0.68, 0.66, 0.58), -0.22, -0.06, -0.38, "pentakis", 2, 0.44,  0.26, 0.08),
            ((-0.62, 0.30, 0.62),  (0.62, 0.44, 0.48),  0.42,  0.12, -0.16, "ico",      2, 0.25,  0.14, 0.10),
            ((0.36, 0.32, -0.64),  (0.66, 0.46, 0.48), -0.36, -0.10, -0.18, "ico",      2, 0.28,  0.16, 0.10),
            ((-1.42, 0.26, -0.34), (0.50, 0.38, 0.44),  0.60,  0.08, -0.12, "ico",      2, 0.20,  0.10, 0.12),
        ]
        moss_specs = []

    if count is not None:
        n_rocks = int(_clamp(count, 3, 12))
        if n_rocks < len(rock_specs):
            rock_specs = rock_specs[:n_rocks]
        else:
            extra = n_rocks - len(rock_specs)
            for k in range(extra):
                ang = rng.uniform(0.0, 2.0 * math.pi)
                dist = rng.uniform(0.55, 1.35)
                rock_specs.append((
                    (dist * math.cos(ang), rng.uniform(0.28, 0.68), dist * math.sin(ang) * 0.8),
                    (rng.uniform(0.48, 0.78), rng.uniform(0.45, 0.88), rng.uniform(0.45, 0.72)),
                    rng.uniform(-1.5, 1.5),
                    rng.uniform(-0.15, 0.15),
                    rng.uniform(-0.25, 0.25),
                    "ico",
                    2,
                    rng.uniform(0.18, 0.42),
                    rng.uniform(-0.15, 0.20),
                    rng.uniform(0.02, 0.12),
                ))

    for idx, (ctr, rad, yaw, pitch, roll, base_t, freq, taper, skew, dbias) in enumerate(rock_specs):
        j_ctr = ctr
        j_yaw = yaw
        if seed != 0:
            j_ctr = (
                ctr[0] + rng.uniform(-0.18, 0.18),
                max(0.18, ctr[1] + rng.uniform(-0.08, 0.10)),
                ctr[2] + rng.uniform(-0.16, 0.16),
            )
            j_yaw += rng.uniform(-0.55, 0.55)
        _add_faceted_rock(
            m,
            center=j_ctr,
            radii=rad,
            yaw=j_yaw,
            pitch=pitch,
            roll=roll,
            seed=seed * 3.7 + variant * 13.1 + idx * 2.9 + 1.0,
            base=base_t,
            freq=freq,
            n_planes=10 if variant == 1 else (12 if variant == 2 else 9),
            smoothness=0.045 if variant != 2 else 0.065,
            noise_amp=n_amp,
            taper_top=taper,
            skew_x=skew,
            clamp_min_y=0.0,
            moss_top_thresh=0.62 if (variant == 2 and idx < 4) else None,
            dark_bias=dbias,
        )

    for idx, (mctr, mrad, myaw, mpitch, mroll) in enumerate(moss_specs):
        j_mctr = mctr
        if seed != 0:
            j_mctr = (mctr[0] + rng.uniform(-0.12, 0.12), mctr[1], mctr[2] + rng.uniform(-0.12, 0.12))
        _add_moss_patch(
            m,
            center=j_mctr,
            radii=mrad,
            yaw=myaw + (rng.uniform(-0.4, 0.4) if seed != 0 else 0.0),
            pitch=mpitch,
            roll=mroll,
            seed=seed * 2.3 + idx * 4.1 + 50.0,
            freq=2,
            flatten_top=0.25,
            clamp_min_y=0.10,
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
# 2) cliff_chunk (2 variants: 3.5-4.5 x 2.5-3.5 x 3.0-4.0 m, ~1600 tris)
# ---------------------------------------------------------------------------

def _add_stratified_cliff_block(
    m: MeshBuilder,
    center_xz: Tuple[float, float],
    rx: float,
    rz: float,
    height: float,
    segments: int,
    tiers: int,
    crack_angles: Sequence[Tuple[float, float, float]],  # (angle_rad, half_width, depth)
    overhang_z: float,
    seed: float,
    noise_amp: float = 0.08,
    back_slope: float = 0.0,
    moss_rim_top: bool = False,
) -> None:
    """Build a watertight stratified sheer cliff bastion with a flat top plateau
    and deep vertical/diagonal rock cracks carved into the front wall."""
    cx, cz = center_xz
    rings: List[List[Vec3]] = []
    crack_flags: List[List[bool]] = []

    for k in range(tiers + 1):
        t = k / tiers
        y = height * t
        # Horizontal strata shelf step (subtle geological layering)
        strata = 1.0 + 0.045 * math.sin(t * math.pi * (tiers - 1) * 1.4 + seed)
        # Slight base flare at y=0, crisp plateau lip at y=height
        base_flare = 1.08 if k == 0 else (1.03 if k == 1 else (0.98 if k == tiers else 1.0))

        ring: List[Vec3] = []
        row_crack: List[bool] = []
        for j in range(segments):
            # CCW when viewed from +Y
            theta = -(2.0 * math.pi * j) / segments
            ct, st = math.cos(theta), math.sin(theta)
            # Squared-off cliff profile (superellipse) so front (+Z) is a bold sheer face
            sq = 1.0 / ((abs(ct) ** 2.6 + abs(st) ** 2.6) ** (1.0 / 2.6))
            r_mod = sq * strata * base_flare

            # Faceted organic irregularity (less at top rim so plateau stays crisp)
            facet_w = 1.0 - 0.35 * (t ** 2)
            n_val = _trig_noise3((ct * 1.8, t * 2.4, st * 1.8), seed=seed)
            r_mod *= (1.0 + noise_amp * facet_w * n_val)

            # Diagonal/vertical cliff cracks
            is_crack = False
            for c_ang, c_hw, c_depth in crack_angles:
                # Slight diagonal drift with height
                ang_shifted = c_ang + 0.16 * (t - 0.5) * (1.0 if c_ang >= 0 else -1.0)
                d_ang = abs(math.atan2(math.sin(theta - ang_shifted), math.cos(theta - ang_shifted)))
                if d_ang < c_hw:
                    notch = (1.0 - d_ang / c_hw) ** 1.35
                    r_mod *= (1.0 - c_depth * notch)
                    if notch > 0.32:
                        is_crack = True

            px = cx + ct * rx * r_mod
            pz = cz + st * rz * r_mod

            # Overhang brow along +Z cliff face
            if st > 0.15 and abs(overhang_z) > 1e-4:
                brow = (t ** 1.65) * overhang_z * _clamp((st - 0.15) / 0.85, 0.0, 1.0)
                pz += brow
            # Optional sloped rear (-Z)
            if st < -0.15 and back_slope > 0.0:
                pz += back_slope * t * abs(st)

            # Top plateau: slight natural stone undulation, strictly flat-ish walkable surface
            py = y
            if k == tiers:
                py = height - 0.03 * abs(_hash(j * 1.7, seed + 9.0))
            elif k > 0:
                py = y + 0.06 * _hash(j + k * 7, seed + 3.0)

            ring.append((px, max(0.0, py), pz))
            row_crack.append(is_crack)

        rings.append(ring)
        crack_flags.append(row_crack)

    # Color side bands: highlight rock strata, deep shadow in cracks, darker near base
    per_seg: List[List[ColorRGB]] = []
    for b in range(tiers):
        t_mid = (b + 0.5) / tiers
        row_cols: List[ColorRGB] = []
        for j in range(segments):
            jn = (j + 1) % segments
            in_crack = crack_flags[b][j] or crack_flags[b][jn] or crack_flags[b + 1][j]
            if in_crack:
                row_cols.append(F1_PALETTE["stone_crack"] if (j + b) % 2 == 0 else F1_PALETTE["stone_deep"])
            elif b == tiers - 1 and moss_rim_top and (j % 3 == 0):
                row_cols.append(F1_PALETTE["moss_dark"])
            else:
                jit = _hash(j * 3.1 + b * 7.3, seed)
                if b == 0:
                    row_cols.append(F1_PALETTE["stone_deep"] if jit < 0.2 else F1_PALETTE["stone_dark"])
                elif b % 2 == 1:
                    row_cols.append(F1_PALETTE["stone_light"] if jit > -0.15 else F1_PALETTE["stone_mid"])
                else:
                    row_cols.append(F1_PALETTE["stone_dark"] if jit < 0.1 else F1_PALETTE["stone_mid"])
        per_seg.append(row_cols)

    m.add_loft_rings(
        rings,
        [F1_PALETTE["stone_mid"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # Star-shaped bottom cap (y = 0) and top walkable plateau cap (y = height)
    _add_star_cap(m, rings[0], (cx, 0.0, cz), is_top=False, color=F1_PALETTE["stone_deep"])
    # Slightly raised inner plateau ring + center fan for richer top facets (still flat walkable)
    top_ring = rings[-1]
    inner_top: List[Vec3] = []
    for j, pt in enumerate(top_ring):
        ix = _lerp(cx, pt[0], 0.56)
        iz = _lerp(cz, pt[2], 0.56)
        iy = height - 0.015 * _hash(j, seed + 21.0)
        inner_top.append((ix, iy, iz))
    for j in range(segments):
        jn = (j + 1) % segments
        col = F1_PALETTE["stone_hi"] if (j % 3 == 0) else (
            F1_PALETTE["moss_dark"] if (moss_rim_top and j % 4 == 1) else F1_PALETTE["stone_light"]
        )
        m.add_quad(inner_top[j], top_ring[j], top_ring[jn], inner_top[jn], col)
    _add_star_cap(m, inner_top, (cx, height, cz), is_top=True, color=F1_PALETTE["stone_light"])


def make_cliff_chunk(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Sheer cliff wall with walkable top plateau, rock cracks, and talus scree at base (~1600 tris).

    Variant 1: Broad terraced bastion cliff (4.30 x 2.72 x 3.22 m)
    Variant 2: Tall overhanging double-tier crag cliff (3.68 x 3.42 x 3.86 m)
    """
    m = MeshBuilder(f"CliffChunk_{variant:02d}")
    rng = random.Random(seed * 419 + variant * 83 + 19)
    n_clamped = _clamp(noise, 0.0, 1.0)
    n_amp = _lerp(0.03, 0.14, n_clamped)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        target_dims = (4.30, 2.72, 3.22)
        # Main broad cliff bastion (18 segs x 6 tiers -> 18*(12+4) = 288 tris)
        _add_stratified_cliff_block(
            m,
            center_xz=(-0.22, -0.25),
            rx=1.78,
            rz=1.22,
            height=2.70,
            segments=18,
            tiers=6,
            crack_angles=[(1.52, 0.24, 0.22), (1.05, 0.20, 0.18), (2.15, 0.22, 0.20)],
            overhang_z=0.14,
            seed=seed * 2.1 + 11.0,
            noise_amp=n_amp,
            back_slope=0.22,
            moss_rim_top=True,
        )
        # Secondary stepped lower terrace shelf on +X side (14 segs x 5 tiers -> 196 tris)
        _add_stratified_cliff_block(
            m,
            center_xz=(1.28, -0.05),
            rx=0.92,
            rz=1.08,
            height=1.92,
            segments=14,
            tiers=5,
            crack_angles=[(1.45, 0.26, 0.20), (0.60, 0.24, 0.16)],
            overhang_z=0.08,
            seed=seed * 2.1 + 29.0,
            noise_amp=n_amp,
            back_slope=0.18,
            moss_rim_top=True,
        )
        # 4 sculpted cliff-face buttress ribs framing the cracks (4 x 80 = 320 tris)
        buttresses = [
            ((-1.42, 1.05, 0.72), (0.58, 1.24, 0.56),  0.18,  0.04,  0.08),
            ((-0.24, 1.18, 0.86), (0.54, 1.32, 0.48), -0.10,  0.06, -0.05),
            ((0.68, 0.98, 0.84),  (0.56, 1.12, 0.52),  0.24, -0.04, -0.08),
            ((-1.72, 0.78, -0.42), (0.52, 0.96, 0.62), -0.35,  0.05,  0.12),
        ]
        # 3 moss cushions hugging the upper plateau edges (3 x 80 = 240 tris)
        top_moss = [
            ((-1.15, 2.68, -0.78), (0.72, 0.16, 0.56),  0.15, 0.0, 0.0),
            ((0.25, 2.68, -0.95),  (0.68, 0.15, 0.52), -0.22, 0.0, 0.0),
            ((1.32, 1.92, -0.42),  (0.56, 0.15, 0.48),  0.30, 0.0, 0.0),
        ]
        # Talus scree apron piled along cliff base (9 boulders -> ~540 tris)
        scree_specs = [
            ((-1.55, 0.30, 1.18), (0.52, 0.38, 0.48),  0.3, "ico", 2),
            ((-0.82, 0.24, 1.34), (0.44, 0.32, 0.42), -0.5, "pentakis", 1),
            ((-0.12, 0.34, 1.26), (0.56, 0.44, 0.50),  0.8, "ico", 2),
            ((0.62, 0.26, 1.38),  (0.46, 0.34, 0.44), -0.2, "pentakis", 1),
            ((1.35, 0.32, 1.16),  (0.54, 0.40, 0.48),  0.6, "ico", 2),
            ((1.88, 0.24, 0.66),  (0.42, 0.32, 0.44), -0.9, "pentakis", 1),
            ((-1.92, 0.22, 0.46), (0.44, 0.30, 0.42),  1.1, "pentakis", 1),
            ((0.24, 0.18, 1.56),  (0.32, 0.22, 0.30),  0.4, "ico", 1),
            ((-0.48, 0.16, 1.58), (0.30, 0.20, 0.28), -0.7, "ico", 1),
        ]
    else:
        # Variant 2: Tall overhanging crag cliff with deep central cleft & heavy scree
        target_dims = (3.68, 3.42, 3.86)
        # Tall main overhanging monolith (18 segs x 7 tiers -> 324 tris)
        _add_stratified_cliff_block(
            m,
            center_xz=(0.12, -0.35),
            rx=1.54,
            rz=1.42,
            height=3.40,
            segments=18,
            tiers=7,
            crack_angles=[(1.58, 0.28, 0.28), (1.18, 0.22, 0.22), (2.25, 0.22, 0.20)],
            overhang_z=0.46,
            seed=seed * 2.1 + 47.0,
            noise_amp=n_amp * 1.15,
            back_slope=0.32,
            moss_rim_top=True,
        )
        # Flanking mid-height crag shoulder on -X (14 segs x 5 tiers -> 196 tris)
        _add_stratified_cliff_block(
            m,
            center_xz=(-1.05, 0.22),
            rx=0.78,
            rz=1.02,
            height=2.32,
            segments=14,
            tiers=5,
            crack_angles=[(1.62, 0.28, 0.22), (2.40, 0.24, 0.18)],
            overhang_z=0.22,
            seed=seed * 2.1 + 61.0,
            noise_amp=n_amp,
            back_slope=0.16,
            moss_rim_top=False,
        )
        # 4 protruding faceted crag buttresses (4 x 80 = 320 tris)
        buttresses = [
            ((1.12, 1.48, 0.92),  (0.56, 1.56, 0.56), -0.22,  0.08, -0.10),
            ((-0.18, 1.62, 1.08), (0.58, 1.64, 0.54),  0.14,  0.10,  0.06),
            ((-1.26, 0.96, 0.98), (0.52, 1.10, 0.52),  0.34,  0.06,  0.10),
            ((1.36, 1.12, -0.56), (0.54, 1.24, 0.64), -0.45, -0.06, -0.08),
        ]
        # 3 moss patches on top plateau & mid shelf (3 x 80 = 240 tris)
        top_moss = [
            ((0.35, 3.38, -0.68),  (0.74, 0.18, 0.62), -0.18, 0.0, 0.0),
            ((-0.42, 3.38, -0.92), (0.58, 0.16, 0.52),  0.25, 0.0, 0.0),
            ((-1.08, 2.30, 0.12),  (0.52, 0.16, 0.48),  0.12, 0.0, 0.0),
        ]
        # Heavy talus scree apron along base (10 boulders -> ~540 tris)
        scree_specs = [
            ((-1.32, 0.36, 1.42), (0.54, 0.44, 0.52),  0.4, "ico", 2),
            ((-0.58, 0.32, 1.56), (0.52, 0.40, 0.48), -0.3, "ico", 2),
            ((0.26, 0.38, 1.52),  (0.58, 0.48, 0.54),  0.7, "ico", 2),
            ((1.08, 0.32, 1.36),  (0.50, 0.38, 0.48), -0.6, "pentakis", 1),
            ((1.58, 0.28, 0.78),  (0.46, 0.36, 0.46),  0.9, "pentakis", 1),
            ((-1.68, 0.26, 0.76), (0.44, 0.34, 0.44), -0.8, "pentakis", 1),
            ((-0.14, 0.22, 1.84), (0.38, 0.26, 0.36),  0.2, "pentakis", 1),
            ((0.76, 0.20, 1.76),  (0.34, 0.24, 0.32), -0.4, "ico", 1),
            ((-0.94, 0.18, 1.78), (0.32, 0.22, 0.30),  1.0, "ico", 1),
            ((0.18, 0.16, 1.98),  (0.28, 0.18, 0.26), -0.5, "ico", 1),
        ]

    for idx, (bctr, brad, byaw, bpitch, broll) in enumerate(buttresses):
        _add_faceted_rock(
            m,
            center=bctr,
            radii=brad,
            yaw=byaw + (rng.uniform(-0.3, 0.3) if seed != 0 else 0.0),
            pitch=bpitch,
            roll=broll,
            seed=seed * 3.1 + variant * 19.0 + idx * 3.7 + 5.0,
            base="ico",
            freq=2,
            n_planes=9,
            smoothness=0.045,
            noise_amp=n_amp,
            taper_top=0.18,
            clamp_min_y=0.0,
            dark_bias=0.04,
        )

    for idx, (mctr, mrad, myaw, mpitch, mroll) in enumerate(top_moss):
        _add_moss_patch(
            m,
            center=mctr,
            radii=mrad,
            yaw=myaw,
            pitch=mpitch,
            roll=mroll,
            seed=seed * 1.9 + idx * 5.3 + 80.0,
            freq=2,
            flatten_top=0.55,
            clamp_min_y=0.2,
        )

    n_scree = len(scree_specs) if count is None else int(_clamp(count, 3, 14))
    for idx in range(n_scree):
        if idx < len(scree_specs):
            sctr, srad, syaw, sbase, sfreq = scree_specs[idx]
        else:
            ang = rng.uniform(0.35, 2.75)
            dist = rng.uniform(1.35, 1.85)
            sctr = (dist * math.cos(ang), rng.uniform(0.18, 0.32), dist * math.sin(ang))
            srad = (rng.uniform(0.30, 0.48), rng.uniform(0.22, 0.36), rng.uniform(0.28, 0.45))
            syaw = rng.uniform(-1.5, 1.5)
            sbase, sfreq = "ico", 1
        if seed != 0:
            sctr = (sctr[0] + rng.uniform(-0.16, 0.16), sctr[1], sctr[2] + rng.uniform(-0.12, 0.12))
            syaw += rng.uniform(-0.6, 0.6)
        _add_faceted_rock(
            m,
            center=sctr,
            radii=srad,
            yaw=syaw,
            pitch=rng.uniform(-0.12, 0.12) if seed != 0 else 0.05 * (idx % 3 - 1),
            roll=rng.uniform(-0.12, 0.12) if seed != 0 else -0.04 * (idx % 2),
            seed=seed * 4.3 + variant * 31.0 + idx * 6.1 + 100.0,
            base=sbase,
            freq=sfreq,
            n_planes=8,
            smoothness=0.05,
            noise_amp=n_amp,
            clamp_min_y=0.0,
            dark_bias=0.08,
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
# 3) fallen_log_mossy (3 variants: L 3.5-5.0 m, D 0.8-1.1 m, ~1000 tris)
# ---------------------------------------------------------------------------

def _add_small_log_mushroom(
    m: MeshBuilder,
    base_pt: Vec3,
    up_dir: Vec3,
    stem_h: float,
    stem_r: float,
    cap_r: float,
    cap_h: float,
    seed: float,
) -> None:
    """Add a compact, watertight stylized forest mushroom (~62 tris) on a fallen log."""
    up = v_norm(up_dir)
    ref = (1.0, 0.0, 0.0) if abs(up[0]) < 0.85 else (0.0, 0.0, 1.0)
    ux = v_norm(v_cross(ref, up))
    uz = v_norm(v_cross(up, ux))  # Right-handed (ux, uz, up): ux x uz = +up

    # Curved 5-sided stem (2 bands + 2 caps = 30 tris)
    p0 = v_add(base_pt, v_scale(up, -0.02))
    p1 = v_add(v_add(base_pt, v_scale(up, stem_h * 0.52)), v_scale(ux, stem_h * 0.09))
    p2 = v_add(v_add(base_pt, v_scale(up, stem_h)), v_scale(ux, stem_h * 0.05))
    add_swept_tube(
        m,
        [p0, p1, p2],
        [stem_r * 1.15, stem_r * 0.85, stem_r * 0.78],
        segments=5,
        band_colors=[F1_PALETTE["mush_stem"], F1_PALETTE["mush_gill"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=F1_PALETTE["mush_gill"],
        cap_end_color=F1_PALETTE["mush_stem"],
    )

    # Low-poly domed cap (7-sided lathe: underside gill + rim + dome = 42 tris)
    cap_base = v_add(p2, v_scale(up, -0.015))
    segs = 7
    prof = [
        (stem_r * 0.55, 0.0),
        (cap_r * 1.00, cap_h * 0.14),
        (cap_r * 0.86, cap_h * 0.58),
        (cap_r * 0.36, cap_h * 0.96),
    ]
    rings: List[List[Vec3]] = []
    for r_i, h_i in prof:
        ring: List[Vec3] = []
        for j in range(segs):
            # CCW when viewed from +up: (ux, uz) with ux x uz = +up -> +theta is CCW!
            th = (2.0 * math.pi * j) / segs + seed * 0.4
            wob = 1.0 + 0.07 * _hash(j * 2.1, seed)
            radial = v_add(v_scale(ux, math.cos(th)), v_scale(uz, math.sin(th)))
            pt = v_add(cap_base, v_add(v_scale(up, h_i), v_scale(radial, r_i * wob)))
            ring.append(pt)
        rings.append(ring)

    cap_cols = [
        [F1_PALETTE["mush_gill"]] * segs,
        [F1_PALETTE["mush_cap_dark"] if j % 2 == 0 else F1_PALETTE["mush_cap_main"] for j in range(segs)],
        [F1_PALETTE["mush_cap_main"] if j % 2 == 0 else F1_PALETTE["mush_cap_hi"] for j in range(segs)],
    ]
    m.add_loft_rings(
        rings,
        [F1_PALETTE["mush_cap_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=F1_PALETTE["mush_gill"],
        cap_end_color=F1_PALETTE["mush_cap_hi"],
        per_segment_colors=cap_cols,
    )


def _log_cross_section_ring(
    center: Vec3,
    ry: float,
    rz: float,
    segments: int,
    rib_depth: float,
    flatten_top: float,
    x_offset_fn: Callable[[float], float] | None = None,
    seed: float = 0.0,
) -> List[Vec3]:
    """Build one horizontal log ring perpendicular to +X (CCW viewed from +X).

    Check winding: viewed from +X looking toward -X, +Y is up and -Z is right?
    Wait: standard right-handed axes: (+X) = (+Y) x (+Z).
    So in the YZ plane, going from +Y toward +Z has (0,1,0) x (0,0,1) = (+1, 0, 0) = +X!
    Therefore `y = r*cos(th), z = r*sin(th)` with INCREASING `th` is CCW viewed from +X!
    Let's verify: v0=(0,1,0), v1=(0,0,1), v2=(0,-1,0):
    (v1-v0) x (v2-v0) = (0,-1,1) x (0,-2,0) = (2, 0, 0) = +X! Exact!
    """
    cx, cy, cz = center
    ring: List[Vec3] = []
    for j in range(segments):
        th = (2.0 * math.pi * j) / segments
        is_furrow = (j % 2 == 1)
        r_rib = (1.0 - rib_depth) if is_furrow else 1.0
        wob = 1.0 + 0.035 * _hash(j * 1.9, seed)
        # cos(th) = +1 at top (+Y), -1 at bottom (-Y)
        cy_raw = math.cos(th)
        cz_raw = math.sin(th)
        y_off = cy_raw * ry * r_rib * wob
        z_off = cz_raw * rz * r_rib * wob
        # Flatten the top walkway so players/ants can jump onto the log easily
        if flatten_top > 0.0 and y_off > ry * (1.0 - flatten_top):
            flat_y = ry * (1.0 - flatten_top)
            y_off = flat_y + 0.14 * (y_off - flat_y)
        # Gently flatten bottom contact patch with ground
        if y_off < -ry * 0.84:
            y_off = -ry * 0.84 + 0.15 * (y_off + ry * 0.84)
        x_off = x_offset_fn(th) if x_offset_fn is not None else 0.0
        ring.append((cx + x_off, max(0.0, cy + y_off), cz + z_off))
    return ring


def make_fallen_log_mossy(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Fallen mossy log lying horizontally with flat jumpable top & visible cut end (~1000 tris).

    Variant 1: Long slightly curved mossy log, fresh ringed cut + broken end + stub (4.75 x 0.86 x 0.90 m)
    Variant 2: Thicker curved log with 4 small mushrooms + root flare (4.05 x 1.04 x 1.02 m)
    Variant 3: Stout hollow log (watertight recessed cavity at +X end) + moss (3.58 x 0.94 x 1.08 m)
    """
    m = MeshBuilder(f"FallenLogMossy_{variant:02d}")
    rng = random.Random(seed * 431 + variant * 89 + 29)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    segs = 18
    if variant == 1:
        target_dims = (4.75, 0.86, 0.90)
        length = 4.65
        r_start, r_end = 0.45, 0.37
        curve_z = 0.14
        n_stations = 9
    elif variant == 2:
        target_dims = (4.05, 1.04, 1.02)
        length = 3.95
        r_start, r_end = 0.48, 0.43
        curve_z = -0.20
        n_stations = 8
    else:
        target_dims = (3.58, 0.94, 1.08)
        length = 3.55
        r_start, r_end = 0.50, 0.46
        curve_z = 0.10
        n_stations = 8

    if seed != 0:
        curve_z += rng.uniform(-0.14, 0.14)

    def spine_at(t: float) -> Tuple[float, float, float, float]:
        x = (t - 0.5) * length
        z = curve_z * math.sin(math.pi * t) + 0.05 * n_clamped * math.sin(2.0 * math.pi * t + seed)
        r = _lerp(r_start, r_end, t) * (1.0 + 0.04 * math.sin(t * math.pi * 3.0 + variant))
        y = r * 0.86
        return (x, y, z, r)

    rings: List[List[Vec3]] = []
    for i in range(n_stations):
        t = i / (n_stations - 1)
        x, y, z, r = spine_at(t)
        # Variant 3 has an angled open notch on the +X hollow entrance!
        x_fn = None
        if variant == 3 and i == n_stations - 1:
            def x_fn(th: float) -> float:
                # Top-front (+Y / +Z) recessed back to expose hollow cavity!
                open_fac = max(0.0, math.cos(th - 0.55))
                return -0.46 * (open_fac ** 1.4)
        elif variant == 1 and i == n_stations - 1:
            # Jagged broken splinter end on +X
            def x_fn(th: float) -> float:
                return 0.14 * math.sin(3.0 * th + 0.6) + 0.09 * math.cos(5.0 * th - 0.3)

        rings.append(
            _log_cross_section_ring(
                (x, y, z),
                ry=r * 0.94,
                rz=r * 1.04,
                segments=segs,
                rib_depth=0.055 + 0.03 * n_clamped,
                flatten_top=0.22,
                x_offset_fn=x_fn,
                seed=seed * 2.7 + variant * 11.0 + i * 1.3,
            )
        )

    # Outer bark band colors (top segments get mossy bark hints, sides/bottom rich bark)
    per_seg: List[List[ColorRGB]] = []
    for b in range(len(rings) - 1):
        row: List[ColorRGB] = []
        for j in range(segs):
            th_mid = (2.0 * math.pi * (j + 0.5)) / segs
            if math.cos(th_mid) > 0.62 and ((b + j) % 2 == 0):
                row.append(F1_PALETTE["moss_dark"] if (b + j) % 4 == 0 else F1_PALETTE["moss_mid"])
            elif j % 2 == 0:
                row.append(F1_PALETTE["bark_light"] if (b + j // 2) % 3 != 0 else F1_PALETTE["bark_mid"])
            else:
                row.append(F1_PALETTE["bark_dark"] if (b + j // 2) % 2 == 0 else F1_PALETTE["bark_deep"])
        per_seg.append(row)

    if variant == 3:
        # Continue rings INWARD at +X to form a 100% watertight deep hollow cavity!
        x_end, y_end, z_end, r_end_v = spine_at(1.0)
        x_mid, y_mid, z_mid, r_mid_v = spine_at(0.76)
        x_deep, y_deep, z_deep, r_deep_v = spine_at(0.48)

        def notch_x(th: float) -> float:
            open_fac = max(0.0, math.cos(th - 0.55))
            return -0.46 * (open_fac ** 1.4)

        rim_inner = _log_cross_section_ring(
            (x_end, y_end, z_end),
            ry=r_end_v * 0.66,
            rz=r_end_v * 0.72,
            segments=segs,
            rib_depth=0.03,
            flatten_top=0.14,
            x_offset_fn=notch_x,
            seed=seed + 91.0,
        )
        cav_mid = _log_cross_section_ring(
            (x_mid, y_mid, z_mid),
            ry=r_mid_v * 0.58,
            rz=r_mid_v * 0.62,
            segments=segs,
            rib_depth=0.02,
            flatten_top=0.10,
            seed=seed + 92.0,
        )
        cav_deep = _log_cross_section_ring(
            (x_deep, y_deep, z_deep),
            ry=r_deep_v * 0.40,
            rz=r_deep_v * 0.44,
            segments=segs,
            rib_depth=0.0,
            flatten_top=0.0,
            seed=seed + 93.0,
        )
        rings.extend([rim_inner, cav_mid, cav_deep])
        # Rim bevel band (light cut wood / decayed bark), then dark hollow interior bands
        per_seg.append([
            F1_PALETTE["wood_cut_alt"] if j % 2 == 0 else F1_PALETTE["wood_ring"]
            for j in range(segs)
        ])
        per_seg.append([
            F1_PALETTE["hollow_mid"] if j % 2 == 0 else F1_PALETTE["hollow_dark"]
            for j in range(segs)
        ])
        per_seg.append([F1_PALETTE["hollow_dark"]] * segs)

        m.add_loft_rings(
            rings,
            [F1_PALETTE["bark_dark"]],
            cap_start=False,
            cap_end=True,
            cap_end_color=F1_PALETTE["hollow_dark"],
            per_segment_colors=per_seg,
        )
    else:
        m.add_loft_rings(
            rings,
            [F1_PALETTE["bark_dark"]],
            cap_start=False,
            cap_end=True,
            cap_end_color=F1_PALETTE["wood_ring"] if variant == 1 else F1_PALETTE["bark_deep"],
            per_segment_colors=per_seg,
        )

    # Fresh ringed cut cross-section on -X end (visible on one side, #C9A978 + growth rings!)
    x0, y0, z0, _ = spine_at(0.0)
    cut_ring_specs = [
        (0.90, F1_PALETTE["bark_dark"]),
        (0.72, F1_PALETTE["wood_cut"]),
        (0.58, F1_PALETTE["wood_ring"]),
        (0.36, F1_PALETTE["wood_cut_alt"]),
        (0.24, F1_PALETTE["wood_ring"]),
    ]
    add_ringed_cap(
        m,
        rings[0],
        center=(x0, y0, z0),
        is_end=False,
        ring_specs=cut_ring_specs,
        center_color=F1_PALETTE["wood_pith"],
        axis_normal=(-1.0, 0.0, 0.0),
        wobble_amp=0.03,
        wobble_seed=variant * 2.3 + seed,
    )

    # Low-profile flat-topped moss cushions along the top walkway
    if variant == 1:
        moss_positions = [0.18, 0.38, 0.56, 0.74, 0.86]
        # Short broken side branch stub jutting sideways near lower flank
        bx, by, bz, br = spine_at(0.62)
        add_swept_tube(
            m,
            [(bx, by - 0.04, bz + br * 0.55), (bx + 0.16, by + 0.08, bz + br * 1.18), (bx + 0.28, by + 0.16, bz + br * 1.56)],
            [0.12, 0.085, 0.055],
            segments=6,
            band_colors=[F1_PALETTE["bark_dark"], F1_PALETTE["bark_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["wood_cut"],
            clamp_min_y=0.0,
        )
    elif variant == 2:
        moss_positions = [0.22, 0.48, 0.74]
        # Two weathered root flares at +X end resting on ground
        ex, ey, ez, er = spine_at(0.95)
        for sgn, z_sp in ((-1.0, -0.58), (1.0, 0.54)):
            add_swept_tube(
                m,
                [(ex - 0.10, ey - 0.06, ez + sgn * er * 0.42), (ex + 0.22, ey * 0.48, ez + z_sp * 0.72), (ex + 0.42, 0.06, ez + z_sp)],
                [0.16, 0.11, 0.065],
                segments=6,
                band_colors=[F1_PALETTE["bark_dark"], F1_PALETTE["bark_mid"]],
                cap_start=True,
                cap_end=True,
                cap_start_color=F1_PALETTE["bark_deep"],
                cap_end_color=F1_PALETTE["bark_deep"],
                clamp_min_y=0.0,
            )
        # 4 small mushrooms along upper side flank (leaving main flat top jumpable!)
        n_mush = 4 if count is None else int(_clamp(count, 3, 7))
        mush_specs = [
            (0.28,  0.64, 0.16, 0.030, 0.105, 0.065),
            (0.36,  0.72, 0.12, 0.024, 0.082, 0.052),
            (0.64, -0.66, 0.18, 0.032, 0.115, 0.072),
            (0.71, -0.58, 0.13, 0.024, 0.086, 0.054),
        ]
        for k in range(n_mush):
            if k < len(mush_specs):
                mt, z_side, sh, sr, cr, ch = mush_specs[k]
            else:
                mt = rng.uniform(0.18, 0.82)
                z_side = rng.choice([-0.68, 0.68])
                sh = rng.uniform(0.11, 0.18)
                sr = sh * 0.18
                cr = sh * 0.64
                ch = cr * 0.62
            mx, my, mz, mr = spine_at(mt)
            base_pt = (mx, my + mr * 0.56, mz + z_side * mr * 0.72)
            up_v = v_norm((0.0, 0.92, 0.38 * (1.0 if z_side > 0 else -1.0)))
            _add_small_log_mushroom(m, base_pt, up_v, sh, sr, cr, ch, seed=seed * 3.1 + k * 5.7 + 1.0)
    else:
        # Variant 3: hollow log — keep moss cushions on the intact 0.14..0.68 section
        moss_positions = [0.16, 0.34, 0.50, 0.66]
        # Two small splintered bark snags near the hollow mouth & base
        hx, hy, hz, hr = spine_at(0.78)
        add_swept_tube(
            m,
            [(hx, hy - 0.10, hz - hr * 0.70), (hx + 0.24, hy + 0.04, hz - hr * 1.12)],
            [0.11, 0.055],
            segments=5,
            band_colors=[F1_PALETTE["bark_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["wood_cut_alt"],
            clamp_min_y=0.0,
        )
        hx2, hy2, hz2, hr2 = spine_at(0.32)
        add_swept_tube(
            m,
            [(hx2, hy2 - 0.08, hz2 + hr2 * 0.66), (hx2 - 0.18, hy2 + 0.06, hz2 + hr2 * 1.10)],
            [0.10, 0.05],
            segments=5,
            band_colors=[F1_PALETTE["bark_dark"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["wood_cut"],
            clamp_min_y=0.0,
        )

    n_moss = len(moss_positions) if (count is None or variant == 2) else int(_clamp(count, 2, 7))
    for k in range(n_moss):
        t_m = moss_positions[k] if k < len(moss_positions) else _lerp(0.14, 0.80, k / max(1, n_moss - 1))
        mx, my, mz, mr = spine_at(t_m)
        z_j = 0.08 * _hash(k * 3.7, seed + variant)
        _add_moss_patch(
            m,
            center=(mx, my + mr * 0.70, mz + z_j),
            radii=(0.36 + 0.08 * (k % 2), 0.11, mr * 0.64),
            yaw=0.14 * _hash(k, seed + 2.0),
            pitch=0.0,
            roll=0.0,
            seed=seed * 2.9 + variant * 17.0 + k * 4.3,
            freq=2,
            flatten_top=0.72,
            clamp_min_y=0.05,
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
# 4) stump_hollow (3 variants: D 0.9-1.2 m, H 0.7-1.0 m, ~900 tris)
# ---------------------------------------------------------------------------

def make_stump_hollow(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Hollow tree stump with top-side open cavity, 2-3 splayed roots, and base moss (~900 tris).

    Variant 1: Broad low squat hollow stump, 3 roots, wide +Z notch (1.18 x 0.74 x 1.12 m)
    Variant 2: Tall narrow leaning jagged-rim hollow stump, 2 buttress roots (0.94 x 0.98 x 0.96 m)
    Variant 3: Mid-height gnarled hollow stump, 3 asymmetric roots + side moss (1.06 x 0.85 x 1.04 m)
    """
    m = MeshBuilder(f"StumpHollow_{variant:02d}")
    rng = random.Random(seed * 443 + variant * 97 + 37)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    segs = 22
    if variant == 1:
        target_dims = (1.18, 0.74, 1.12)
        r_base, r_top = 0.44, 0.36
        h_back, h_notch = 0.72, 0.22
        notch_center = math.pi * 0.50  # +Z opening
        notch_half = 0.86
        lean_xz = (0.02, -0.02)
        root_specs = [
            (-0.45, 0.62, 0.16, 0.065, 0.00),
            (-2.15, 0.66, 0.15, 0.060, 0.00),
            (2.45,  0.58, 0.14, 0.058, 0.00),
        ]
        moss_angles = [-1.15, 0.18, 2.95, -2.65]
    elif variant == 2:
        target_dims = (0.94, 0.98, 0.96)
        r_base, r_top = 0.38, 0.30
        h_back, h_notch = 0.98, 0.26
        notch_center = math.pi * 0.44  # +Z/+X opening
        notch_half = 0.72
        lean_xz = (-0.07, -0.05)
        root_specs = [
            (-0.85, 0.54, 0.15, 0.062, 0.00),
            (-2.45, 0.56, 0.15, 0.060, 0.00),
        ]
        moss_angles = [-1.60, 0.05, 2.50, -0.35]
    else:
        target_dims = (1.06, 0.85, 1.04)
        r_base, r_top = 0.41, 0.33
        h_back, h_notch = 0.85, 0.24
        notch_center = math.pi * 0.58  # +Z/-X opening
        notch_half = 0.94
        lean_xz = (0.05, -0.04)
        root_specs = [
            (-0.25, 0.58, 0.15, 0.060, 0.10),  # Arched root
            (-1.85, 0.60, 0.14, 0.058, 0.00),
            (2.75,  0.56, 0.14, 0.055, 0.04),
        ]
        moss_angles = [-0.95, -2.50, 0.35, 2.15]

    if seed != 0:
        notch_center += rng.uniform(-0.8, 0.8)

    # Precompute per-angle rim height and outer/inner radii
    y_rims: List[float] = []
    r_outs: List[float] = []
    for j in range(segs):
        theta = -(2.0 * math.pi * j) / segs
        # Angular distance to opening notch
        d_ang = abs(math.atan2(math.sin(theta - notch_center), math.cos(theta - notch_center)))
        if d_ang < notch_half:
            u = d_ang / notch_half
            dip = 0.5 * (1.0 + math.cos(math.pi * u))
        else:
            dip = 0.0
        # Variant 2 gets a jagged splintered peak on the tall back rim
        jag = 0.0
        if variant == 2 and dip < 0.15:
            jag = 0.08 * math.sin(theta * 5.0 + 1.2) + 0.05 * math.cos(theta * 3.0)
        elif variant == 3:
            jag = 0.045 * math.sin(theta * 4.0 - 0.5)
        yr = _lerp(h_back, h_notch, dip ** 1.15) + jag + 0.025 * n_clamped * _hash(j, seed + variant)
        y_rims.append(max(0.20, yr))
        rib = 1.0 - (0.065 if (j % 2 == 1) else 0.0)
        wob = 1.0 + (0.05 + 0.06 * n_clamped) * math.sin(3.0 * theta + variant * 1.7 + seed)
        r_outs.append(rib * wob)

    # Build continuous manifold ring sequence:
    # 5 outer wall rings (y=0 -> y_rim) -> inner rim ring -> 2 inner hollow rings -> y_floor cap
    n_outer = 5
    y_floor = 0.11
    rings: List[List[Vec3]] = []

    for k in range(n_outer + 1):
        t = k / n_outer
        ring: List[Vec3] = []
        for j in range(segs):
            theta = -(2.0 * math.pi * j) / segs
            y = y_rims[j] * t
            # Flared base tapering smoothly into trunk
            flare = 1.0 + 0.24 * ((1.0 - t) ** 2.1)
            r_cur = _lerp(r_base, r_top, t) * flare * r_outs[j]
            cx = lean_xz[0] * (t ** 1.2)
            cz = lean_xz[1] * (t ** 1.2)
            ring.append((cx + r_cur * math.cos(theta), y, cz + r_cur * math.sin(theta)))
        rings.append(ring)

    # Rim inner lip (step radially inward at y_rim - 0.015 -> creates upward-facing cut edge)
    wall_frac = 0.65 if variant != 2 else 0.60
    rim_in: List[Vec3] = []
    cav_mid: List[Vec3] = []
    cav_bot: List[Vec3] = []
    for j in range(segs):
        theta = -(2.0 * math.pi * j) / segs
        r_top_j = r_top * r_outs[j] * wall_frac
        cx = lean_xz[0]
        cz = lean_xz[1]
        y_top_j = max(y_floor + 0.06, y_rims[j] - 0.012)
        y_mid_j = _lerp(y_floor + 0.02, y_top_j, 0.48)
        rim_in.append((cx + r_top_j * math.cos(theta), y_top_j, cz + r_top_j * math.sin(theta)))
        cav_mid.append((cx * 0.5 + r_top_j * 0.94 * math.cos(theta), y_mid_j, cz * 0.5 + r_top_j * 0.94 * math.sin(theta)))
        cav_bot.append((r_top_j * 0.78 * math.cos(theta), y_floor, r_top_j * 0.78 * math.sin(theta)))

    rings.extend([rim_in, cav_mid, cav_bot])

    # Per-band colors: outer bark -> cut wood rim (#C9A978) -> dark hollow interior
    per_seg: List[List[ColorRGB]] = []
    for b in range(n_outer):
        row: List[ColorRGB] = []
        for j in range(segs):
            if b == 0 and (j % 3 == 0):
                row.append(F1_PALETTE["moss_dark"])
            elif j % 2 == 0:
                row.append(F1_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else F1_PALETTE["bark_mid"])
            else:
                row.append(F1_PALETTE["bark_dark"] if (b + j // 2) % 2 == 0 else F1_PALETTE["bark_deep"])
        per_seg.append(row)
    # Cut rim band
    per_seg.append([
        F1_PALETTE["wood_cut"] if j % 2 == 0 else F1_PALETTE["wood_ring"]
        for j in range(segs)
    ])
    # Inner hollow cavity wall (upper & lower)
    per_seg.append([
        F1_PALETTE["hollow_mid"] if j % 2 == 0 else F1_PALETTE["hollow_dark"]
        for j in range(segs)
    ])
    per_seg.append([F1_PALETTE["hollow_dark"]] * segs)

    m.add_loft_rings(
        rings,
        [F1_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )
    # Star-shaped bottom base cap (y=0) and hollow floor cap (y=y_floor)
    _add_star_cap(m, rings[0], (0.0, 0.0, 0.0), is_top=False, color=F1_PALETTE["bark_deep"])
    _add_star_cap(m, rings[-1], (0.0, y_floor, 0.0), is_top=True, color=F1_PALETTE["hollow_dark"])

    # 2-3 organic splayed roots around base
    n_roots = len(root_specs) if count is None else int(_clamp(count, 2, 5))
    for k in range(n_roots):
        if k < len(root_specs):
            r_ang, r_len, r0, r1, arch = root_specs[k]
        else:
            r_ang = rng.uniform(-math.pi, math.pi)
            r_len = rng.uniform(0.50, 0.64)
            r0, r1, arch = 0.14, 0.055, rng.uniform(0.0, 0.06)
        if seed != 0:
            r_ang += rng.uniform(-0.35, 0.35)
        ca, sa = math.cos(r_ang), math.sin(r_ang)
        tx, tz = -sa, ca
        bend = (0.08 if k % 2 == 0 else -0.08) * (0.6 + n_clamped)
        p0 = (r_base * 0.58 * ca, 0.28, r_base * 0.58 * sa)
        p1 = ((r_base + r_len * 0.34) * ca + bend * tx, 0.20 + arch, (r_base + r_len * 0.34) * sa + bend * tz)
        p2 = ((r_base + r_len * 0.72) * ca + bend * 1.3 * tx, 0.09 + arch * 0.4, (r_base + r_len * 0.72) * sa + bend * 1.3 * tz)
        p3 = ((r_base + r_len) * ca + bend * 0.9 * tx, 0.03, (r_base + r_len) * sa + bend * 0.9 * tz)
        add_swept_tube(
            m,
            [p0, p1, p2, p3],
            [r0, r0 * 0.78, r0 * 0.54, r1],
            segments=6,
            band_colors=[F1_PALETTE["bark_dark"], F1_PALETTE["bark_light"], F1_PALETTE["bark_mid"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["bark_deep"],
            clamp_min_y=0.0,
        )

    # Moss cushions nestled at the base between roots (and one higher patch on variant 3)
    for k, m_ang in enumerate(moss_angles):
        ang = m_ang + (rng.uniform(-0.25, 0.25) if seed != 0 else 0.0)
        dist = r_base * 1.08
        my = 0.09 if not (variant == 3 and k == len(moss_angles) - 1) else 0.42
        dist_eff = dist if my < 0.2 else r_top * 1.06
        _add_moss_patch(
            m,
            center=(dist_eff * math.cos(ang), my, dist_eff * math.sin(ang)),
            radii=(0.20 + 0.03 * (k % 2), 0.11, 0.18),
            yaw=-ang,
            pitch=0.14 if my > 0.2 else 0.0,
            roll=0.0,
            seed=seed * 3.3 + variant * 23.0 + k * 5.1,
            freq=2,
            flatten_top=0.18,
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
# 5) tree_young (3 variants: H 3.0-4.5 m, trunk D 0.15-0.25 m, ~1100 tris)
# ---------------------------------------------------------------------------

def make_tree_young(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Young forest tree with real flared roots, visible branching boughs, and 8-12 foliage clumps (~1100 tris).

    Variant 1: Broad spreading oak-like crown (2.55 x 3.55 x 2.40 m, trunk D ~0.23 m)
    Variant 2: Tall elongated slender crown (1.76 x 4.38 x 1.70 m, trunk D ~0.18 m)
    Variant 3: Asymmetric leaning wind-sculpted crown (2.22 x 3.14 x 2.02 m, trunk D ~0.20 m)
    """
    m = MeshBuilder(f"TreeYoung_{variant:02d}")
    rng = random.Random(seed * 457 + variant * 101 + 43)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        # Broad spreading crown (height ~3.55 m, trunk D ~0.23 m -> radius ~0.115 m)
        trunk_pts = [
            (0.00, 0.00, 0.00),
            (0.03, 0.48, 0.02),
            (0.06, 1.04, 0.03),
            (0.04, 1.62, 0.01),
            (-0.02, 2.15, -0.02),
            (-0.03, 2.52, -0.01),
        ]
        trunk_rads = [0.165, 0.128, 0.116, 0.104, 0.078, 0.052]
        root_angles = [0.25, 1.85, 3.45, 5.05]
        branches = [
            # (pts, rads)
            ([(0.04, 1.58, 0.01), (0.48, 1.98, 0.24), (0.86, 2.34, 0.42)], [0.062, 0.044, 0.026]),
            ([(0.04, 1.66, 0.01), (-0.46, 2.04, 0.22), (-0.84, 2.36, 0.38)], [0.060, 0.042, 0.025]),
            ([(0.01, 1.82, -0.01), (0.36, 2.22, -0.44), (0.68, 2.52, -0.74)], [0.056, 0.038, 0.024]),
            ([(-0.01, 1.92, -0.02), (-0.38, 2.28, -0.42), (-0.68, 2.56, -0.70)], [0.054, 0.038, 0.022]),
            ([(0.48, 1.98, 0.24), (0.72, 2.48, 0.04)], [0.034, 0.020]),
            ([(-0.46, 2.04, 0.22), (-0.66, 2.52, -0.06)], [0.034, 0.020]),
        ]
        # 11 broad spreading foliage clumps (6x80 + 5x60 = 780 tris)
        clumps = [
            (( 0.00, 3.06,  0.00), (0.66, 0.48, 0.64), "ico",      2, "light"),
            (( 0.78, 2.50,  0.38), (0.58, 0.44, 0.54), "ico",      2, "mid"),
            ((-0.78, 2.52,  0.34), (0.56, 0.44, 0.54), "ico",      2, "dark"),
            (( 0.66, 2.60, -0.64), (0.56, 0.42, 0.54), "ico",      2, "light"),
            ((-0.66, 2.62, -0.62), (0.54, 0.42, 0.52), "ico",      2, "dark"),
            (( 0.04, 2.46,  0.76), (0.56, 0.40, 0.52), "ico",      2, "mid"),
            ((-0.08, 2.54, -0.78), (0.52, 0.40, 0.50), "pentakis", 1, "dark"),
            (( 0.92, 2.28, -0.14), (0.48, 0.36, 0.46), "pentakis", 1, "dark"),
            ((-0.90, 2.30, -0.12), (0.46, 0.36, 0.46), "pentakis", 1, "mid"),
            (( 0.36, 2.90,  0.34), (0.46, 0.38, 0.44), "pentakis", 1, "light"),
            ((-0.38, 2.92, -0.26), (0.46, 0.38, 0.44), "pentakis", 1, "light"),
        ]
    elif variant == 2:
        # Tall elongated crown (height ~4.38 m, trunk D ~0.18 m -> radius ~0.09 m)
        trunk_pts = [
            (0.00, 0.00, 0.00),
            (0.02, 0.64, -0.01),
            (0.04, 1.38, 0.02),
            (0.01, 2.18, 0.03),
            (-0.02, 2.98, 0.00),
            (0.00, 3.68, -0.01),
        ]
        trunk_rads = [0.132, 0.098, 0.090, 0.078, 0.060, 0.038]
        root_angles = [0.50, 2.60, 4.70]
        branches = [
            ([(0.04, 1.62, 0.02), (0.36, 2.08, 0.24), (0.54, 2.50, 0.34)], [0.048, 0.034, 0.020]),
            ([(0.02, 1.88, 0.02), (-0.34, 2.34, 0.20), (-0.50, 2.74, 0.30)], [0.046, 0.032, 0.020]),
            ([(0.01, 2.28, 0.02), (0.28, 2.76, -0.34), (0.44, 3.16, -0.46)], [0.044, 0.030, 0.018]),
            ([(-0.01, 2.64, 0.01), (-0.28, 3.12, -0.26), (-0.40, 3.48, -0.36)], [0.040, 0.028, 0.018]),
            ([(-0.01, 3.06, 0.00), (0.24, 3.52, 0.20)], [0.032, 0.018]),
        ]
        # 11 vertically tiered elongated crown clumps (5x80 + 6x60 = 760 tris)
        clumps = [
            (( 0.00, 3.96,  0.00), (0.44, 0.44, 0.42), "ico",      2, "light"),
            (( 0.26, 3.56,  0.22), (0.44, 0.42, 0.42), "ico",      2, "light"),
            ((-0.28, 3.52, -0.22), (0.44, 0.42, 0.42), "ico",      2, "mid"),
            (( 0.44, 2.98, -0.28), (0.48, 0.46, 0.46), "ico",      2, "mid"),
            ((-0.44, 2.92,  0.26), (0.48, 0.46, 0.46), "ico",      2, "dark"),
            (( 0.06, 3.14,  0.42), (0.44, 0.42, 0.44), "pentakis", 1, "light"),
            ((-0.08, 3.06, -0.44), (0.44, 0.42, 0.44), "pentakis", 1, "dark"),
            (( 0.48, 2.38,  0.32), (0.46, 0.44, 0.46), "pentakis", 1, "dark"),
            ((-0.48, 2.42, -0.28), (0.46, 0.44, 0.44), "pentakis", 1, "dark"),
            (( 0.00, 2.32, -0.42), (0.44, 0.40, 0.44), "pentakis", 1, "dark"),
            (( 0.04, 2.52,  0.44), (0.44, 0.40, 0.42), "pentakis", 1, "mid"),
        ]
    else:
        # Variant 3: Asymmetric leaning wind-sculpted crown (height ~3.14 m, trunk D ~0.20 m)
        trunk_pts = [
            (-0.18, 0.00, -0.04),
            (-0.10, 0.44, -0.02),
            ( 0.06, 0.96,  0.04),
            ( 0.24, 1.50,  0.10),
            ( 0.34, 2.04,  0.14),
            ( 0.26, 2.44,  0.10),
        ]
        trunk_rads = [0.148, 0.112, 0.102, 0.092, 0.068, 0.046]
        root_angles = [2.25, 3.35, 0.30]
        branches = [
            ([(0.22, 1.46, 0.09), (0.68, 1.78, 0.32), (1.02, 2.04, 0.46)], [0.058, 0.042, 0.024]),
            ([(0.28, 1.72, 0.12), (0.64, 2.16, -0.26), (0.92, 2.42, -0.46)], [0.052, 0.036, 0.022]),
            ([(0.16, 1.32, 0.07), (-0.30, 1.66, -0.24), (-0.64, 1.92, -0.42)], [0.050, 0.034, 0.020]),
            ([(0.32, 2.04, 0.14), (-0.06, 2.46, 0.36)], [0.040, 0.024]),
            ([(0.68, 1.78, 0.32), (0.88, 2.24, 0.16)], [0.032, 0.018]),
        ]
        # 10 asymmetric clumps weighted toward +X/+Z with an offset lower counter-lobe (5x80 + 5x60 = 700 tris)
        clumps = [
            (( 0.36, 2.74,  0.14), (0.56, 0.42, 0.54), "ico",      2, "light"),
            (( 0.94, 2.22,  0.42), (0.56, 0.44, 0.52), "ico",      2, "mid"),
            (( 0.86, 2.46, -0.36), (0.52, 0.42, 0.50), "ico",      2, "light"),
            ((-0.58, 2.04, -0.38), (0.50, 0.38, 0.48), "ico",      2, "dark"),
            (( 0.02, 2.52,  0.46), (0.48, 0.38, 0.46), "ico",      2, "mid"),
            (( 0.56, 1.92,  0.62), (0.44, 0.34, 0.44), "pentakis", 1, "dark"),
            (( 0.44, 2.18, -0.58), (0.46, 0.36, 0.44), "pentakis", 1, "dark"),
            (( 1.06, 2.02, -0.02), (0.44, 0.36, 0.44), "pentakis", 1, "dark"),
            ((-0.18, 2.38, -0.14), (0.46, 0.36, 0.44), "pentakis", 1, "mid"),
            (( 0.72, 2.68,  0.18), (0.42, 0.34, 0.40), "pentakis", 1, "light"),
        ]

    # Optional seed variation on trunk sway & global yaw
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    if seed != 0:
        trunk_pts = [rot_y(p, yaw_seed) for p in trunk_pts]
        branches = [([rot_y(p, yaw_seed) for p in pts], rads) for pts, rads in branches]
        clumps = [
            (
                v_add(rot_y(ctr, yaw_seed), (rng.uniform(-0.08, 0.08), rng.uniform(-0.06, 0.08), rng.uniform(-0.08, 0.08))),
                (rad[0] * rng.uniform(0.92, 1.08), rad[1] * rng.uniform(0.92, 1.08), rad[2] * rng.uniform(0.92, 1.08)),
                bt, fr, tn,
            )
            for ctr, rad, bt, fr, tn in clumps
        ]

    # 1) Trunk (7-sided swept tube with bark shading)
    t_segs = 7
    t_cols = [
        [F1_PALETTE["bark_light"] if (j + b) % 2 == 0 else F1_PALETTE["bark_dark"] for j in range(t_segs)]
        for b in range(len(trunk_pts) - 1)
    ]
    add_swept_tube(
        m,
        trunk_pts,
        trunk_rads,
        segments=t_segs,
        per_segment_colors=t_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=F1_PALETTE["bark_deep"],
        cap_end_color=F1_PALETTE["bark_dark"],
        clamp_min_y=0.0,
    )

    # 2) Flared surface roots at trunk base
    base_pt = trunk_pts[0]
    for k, r_ang in enumerate(root_angles):
        ang = r_ang + yaw_seed + (rng.uniform(-0.25, 0.25) if seed != 0 else 0.0)
        ca, sa = math.cos(ang), math.sin(ang)
        r_len = 0.38 if variant == 1 else (0.30 if variant == 2 else 0.36)
        p0 = (base_pt[0] + 0.06 * ca, 0.24, base_pt[2] + 0.06 * sa)
        p1 = (base_pt[0] + r_len * 0.55 * ca, 0.11, base_pt[2] + r_len * 0.55 * sa)
        p2 = (base_pt[0] + r_len * ca, 0.025, base_pt[2] + r_len * sa)
        add_swept_tube(
            m,
            [p0, p1, p2],
            [trunk_rads[0] * 0.52, trunk_rads[0] * 0.36, 0.028],
            segments=5,
            band_colors=[F1_PALETTE["bark_dark"], F1_PALETTE["bark_mid"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["bark_deep"],
            clamp_min_y=0.0,
        )

    # 3) Visible branching boughs
    for b_idx, (b_pts, b_rads) in enumerate(branches):
        add_swept_tube(
            m,
            b_pts,
            b_rads,
            segments=5,
            band_colors=[F1_PALETTE["bark_dark"] if b_idx % 2 == 0 else F1_PALETTE["bark_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=F1_PALETTE["bark_deep"],
            cap_end_color=F1_PALETTE["bark_dark"],
            clamp_min_y=0.4,
        )

    # 4) 8-12 Foliage clumps
    n_clumps = len(clumps) if count is None else int(_clamp(count, 6, 16))
    y_lo = 1.65 if variant != 2 else 1.95
    y_hi = 3.55 if variant == 1 else (4.35 if variant == 2 else 3.15)
    for k in range(n_clumps):
        if k < len(clumps):
            ctr, rad, bt, fr, tn = clumps[k]
        else:
            ang = rng.uniform(0.0, 2.0 * math.pi)
            rr = rng.uniform(0.35, 0.78)
            ctr = (rr * math.cos(ang), rng.uniform(y_lo + 0.3, y_hi - 0.3), rr * math.sin(ang))
            rad = (rng.uniform(0.38, 0.50), rng.uniform(0.32, 0.42), rng.uniform(0.38, 0.50))
            bt, fr, tn = "pentakis", 1, rng.choice(["dark", "mid", "light"])
        _add_foliage_clump(
            m,
            center=ctr,
            radii=rad,
            seed=seed * 3.9 + variant * 17.3 + k * 2.7 + 1.0,
            base=bt,
            freq=fr,
            tone=tn,
            noise_level=n_clamped,
            y_lo=y_lo,
            y_hi=y_hi,
            clamp_min_y=1.25,
        )

    _apply_tilt_mesh(m, tilt, seed)
    # Uniform scale preserves true trunk diameter (0.15-0.25 m) and natural proportions!
    scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) anthill (2 variants: D 1.0-1.4 m, H 0.6-0.9 m, ~700 tris)
# ---------------------------------------------------------------------------

def _add_anthill_tunnel_entrance(
    m: MeshBuilder,
    mouth_center: Vec3,
    outward_dir: Vec3,
    r_horiz: float,
    r_vert: float,
    collar_thick: float,
    depth: float,
    seed: float,
) -> None:
    """Add a watertight raised earthen arch collar + deep dark ant tunnel opening (~64 tris).

    Sweep goes from buried back skirt -> raised flared lip outside the mound -> inner lip ->
    deep recessed dark throat -> capped dark interior back. Zero holes, exact outward normals!
    """
    fwd = v_norm(outward_dir)
    # Construct right-handed (U = right, V = up, T = fwd): U x V = +T
    up_ref = (0.0, 1.0, 0.0) if abs(fwd[1]) < 0.92 else (1.0, 0.0, 0.0)
    u_vec = v_norm(v_cross(up_ref, fwd))
    v_vec = v_norm(v_cross(fwd, u_vec))

    segs = 8
    # Station specs along fwd axis: (s_along_fwd, rx, ry, is_arch_bottom_flat)
    stations = [
        (-0.08, r_horiz + collar_thick * 1.15, r_vert + collar_thick * 1.15),  # buried base skirt
        ( 0.04, r_horiz + collar_thick * 0.95, r_vert + collar_thick * 0.92),  # raised earthen collar
        ( 0.06, r_horiz * 0.96,                r_vert * 0.94),                 # mouth inner edge
        (-depth * 0.65, r_horiz * 0.78,        r_vert * 0.78),                 # deep tunnel throat
        (-depth,        r_horiz * 0.56,        r_vert * 0.56),                 # tunnel back cap
    ]

    rings: List[List[Vec3]] = []
    for s_idx, (s_fwd, rx, ry) in enumerate(stations):
        ring: List[Vec3] = []
        for j in range(segs):
            # CCW viewed from +fwd: u_vec * cos(th) + v_vec * sin(th) since U x V = +T!
            th = (2.0 * math.pi * j) / segs
            wob = 1.0 + (0.08 if s_idx <= 1 else 0.03) * _hash(j * 2.3 + s_idx, seed)
            ca, sa = math.cos(th), math.sin(th)
            # Slightly flatter floor of tunnel arch (sa < 0)
            y_mul = 0.78 if sa < 0.0 else 1.06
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

    # 4 bands: outer collar -> rim bevel -> outer throat -> deep dark throat
    per_seg = [
        [F1_PALETTE["earth_light"] if j % 2 == 0 else F1_PALETTE["earth_main"] for j in range(segs)],
        [F1_PALETTE["earth_dark"] if j % 2 == 0 else F1_PALETTE["earth_deep"] for j in range(segs)],
        [F1_PALETTE["earth_deep"] if j % 2 == 0 else F1_PALETTE["tunnel_dark"] for j in range(segs)],
        [F1_PALETTE["tunnel_dark"]] * segs,
    ]
    m.add_loft_rings(
        rings,
        [F1_PALETTE["earth_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=F1_PALETTE["earth_deep"],
        cap_end_color=F1_PALETTE["tunnel_dark"],
        per_segment_colors=per_seg,
    )


def make_anthill(
    variant: int = 1,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Earth-clump anthill cone with 2-3 tunnel entrances, twigs, and leaves (~700 tris).

    Variant 1: Broad dome-cone anthill, 3 tunnel holes, twigs & leaves (1.34 x 0.68 x 1.28 m)
    Variant 2: Tall steep twin-lobe spire anthill, 2 big tunnel holes, upright sticks (1.08 x 0.86 x 1.12 m)
    """
    m = MeshBuilder(f"Anthill_{variant:02d}")
    rng = random.Random(seed * 467 + variant * 107 + 53)
    n_clamped = _clamp(noise, 0.0, 1.0)
    custom = (
        seed != 0
        or count is not None
        or abs(tilt) > 1e-6
        or abs(n_clamped - 0.35) > 1e-6
    )

    if variant == 1:
        target_dims = (1.34, 0.68, 1.28)
        rx_m, ry_m, rz_m = 0.66, 0.67, 0.63
        # 3 tunnel entrances (azimuth_rad, y_frac, rx_h, ry_h)
        tunnels = [
            ( 0.35, 0.24, 0.085, 0.078),
            ( 2.48, 0.28, 0.078, 0.072),
            (-1.62, 0.44, 0.072, 0.068),
        ]
        clods = [
            (( 0.44, 0.14, -0.34), (0.24, 0.18, 0.22)),
            ((-0.46, 0.16, -0.26), (0.22, 0.18, 0.24)),
            ((-0.18, 0.15,  0.48), (0.24, 0.17, 0.20)),
            (( 0.32, 0.34,  0.22), (0.20, 0.16, 0.19)),
            ((-0.28, 0.38,  0.14), (0.19, 0.16, 0.20)),
            (( 0.04, 0.50, -0.14), (0.18, 0.15, 0.17)),
        ]
        sticks = [
            # (p0, p1, r0, r1)
            (( 0.52, 0.02,  0.28), ( 0.18, 0.46,  0.12), 0.017, 0.010),
            ((-0.56, 0.02,  0.16), (-0.22, 0.48,  0.04), 0.016, 0.009),
            (( 0.26, 0.02, -0.54), ( 0.06, 0.50, -0.16), 0.018, 0.010),
            ((-0.24, 0.02, -0.52), (-0.08, 0.40, -0.24), 0.015, 0.009),
            (( 0.58, 0.03, -0.18), ( 0.34, 0.32, -0.10), 0.015, 0.009),
            ((-0.42, 0.03,  0.44), (-0.18, 0.28,  0.30), 0.014, 0.008),
            (( 0.12, 0.22,  0.44), (-0.14, 0.44,  0.22), 0.013, 0.008),
        ]
        leaves = [
            # (az, y_frac, length, hw, dry)
            (-0.42, 0.32, 0.22, 0.072, True),
            ( 1.42, 0.28, 0.21, 0.068, False),
            ( 2.95, 0.36, 0.20, 0.066, True),
            (-2.35, 0.22, 0.23, 0.074, False),
            ( 0.92, 0.56, 0.18, 0.060, True),
        ]
    else:
        # Variant 2: Tall steeper twin-lobe spire anthill with 2 larger entrances
        target_dims = (1.08, 0.86, 1.12)
        rx_m, ry_m, rz_m = 0.52, 0.86, 0.54
        tunnels = [
            ( 0.55, 0.20, 0.095, 0.088),
            (-2.15, 0.46, 0.084, 0.078),
        ]
        clods = [
            # Prominent fused side shoulder mound (distinct twin-lobe silhouette!)
            ((-0.34, 0.24,  0.20), (0.28, 0.32, 0.26)),
            (( 0.34, 0.16, -0.26), (0.22, 0.20, 0.22)),
            ((-0.18, 0.14, -0.38), (0.22, 0.18, 0.22)),
            (( 0.24, 0.42,  0.14), (0.19, 0.20, 0.19)),
            ((-0.22, 0.48, -0.10), (0.18, 0.18, 0.18)),
            (( 0.06, 0.66, -0.06), (0.16, 0.18, 0.16)),
        ]
        sticks = [
            (( 0.42, 0.02,  0.24), ( 0.12, 0.66,  0.08), 0.017, 0.010),
            ((-0.44, 0.02, -0.18), (-0.12, 0.68, -0.04), 0.016, 0.009),
            (( 0.22, 0.02, -0.44), ( 0.04, 0.62, -0.14), 0.016, 0.009),
            ((-0.46, 0.04,  0.26), (-0.22, 0.50,  0.12), 0.015, 0.009),
            (( 0.14, 0.52, -0.14), ( 0.22, 0.84, -0.18), 0.013, 0.008),  # poking near spire
            ((-0.10, 0.58,  0.10), (-0.18, 0.86,  0.14), 0.013, 0.008),
            (( 0.46, 0.03, -0.08), ( 0.22, 0.36, -0.02), 0.015, 0.008),
            ((-0.12, 0.02,  0.46), ( 0.04, 0.34,  0.28), 0.014, 0.008),
        ]
        leaves = [
            (-0.35, 0.28, 0.21, 0.068, True),
            ( 1.65, 0.34, 0.20, 0.066, False),
            (-1.20, 0.46, 0.19, 0.062, True),
            ( 2.85, 0.22, 0.22, 0.070, False),
        ]

    # Precompute tunnel surface anchors & outward normals so we can dimple the main mound behind them
    yaw_seed = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    tunnel_records: List[Tuple[Vec3, Vec3, float, float]] = []
    for t_az, y_frac, rh, rv in tunnels:
        az = t_az + yaw_seed
        # Cone profile radius at y_frac
        cone_r_frac = max(0.28, (1.0 - y_frac) ** 0.72)
        cx_t = math.cos(az) * rx_m * cone_r_frac * 0.94
        cz_t = math.sin(az) * rz_m * cone_r_frac * 0.94
        cy_t = max(rv * 1.15, ry_m * y_frac)
        out_dir = v_norm((math.cos(az) * 0.94, 0.30, math.sin(az) * 0.94))
        tunnel_records.append(((cx_t, cy_t, cz_t), out_dir, rh, rv))

    # 1) Main lumpy earth cone (ico freq=3 -> 180 tris)
    def mound_deform(d: Vec3) -> Vec3:
        if d[1] <= -0.15:
            # Flat grounded base
            r_b = math.hypot(d[0], d[2])
            if r_b > 1e-5:
                s = 1.0 / max(1.0, r_b)
                return (d[0] * rx_m * 0.95 * s, 0.0, d[2] * rz_m * 0.95 * s)
            return (0.0, 0.0, 0.0)
        h_t = _clamp((d[1] + 0.15) / 1.15, 0.0, 1.0)
        # Conical-dome profile: broad base tapering gracefully to rounded peak
        r_prof = (1.0 - h_t ** 1.18) ** 0.68
        n1 = _trig_noise3((d[0] * 3.1, h_t * 3.6, d[2] * 3.1), seed=seed * 2.1 + variant * 13.0)
        lump = 1.0 + (0.09 + 0.10 * n_clamped) * n1
        horiz_len = math.hypot(d[0], d[2])
        if horiz_len > 1e-5:
            ux, uz = d[0] / horiz_len, d[2] / horiz_len
        else:
            ux, uz = 0.0, 0.0
        px = ux * rx_m * r_prof * lump
        pz = uz * rz_m * r_prof * lump
        py = ry_m * (h_t ** 0.92) * (1.0 + 0.06 * n1)

        # Gently indent mound behind each tunnel entrance so dark cavity never gets occluded!
        for mctr, mdir, rh, rv in tunnel_records:
            dv = v_sub((px, py, pz), mctr)
            dist = v_len(dv)
            rad_inf = max(rh, rv) * 1.45
            if dist < rad_inf:
                push = ((1.0 - dist / rad_inf) ** 1.4) * 0.13
                px -= mdir[0] * push
                py = max(0.0, py - mdir[1] * push)
                pz -= mdir[2] * push

        return (px, max(0.0, py), pz)

    def mound_color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        jit = _hash(ti * 1.7, seed + variant * 5.0)
        h_t = _clamp(fc[1] / max(0.1, ry_m), 0.0, 1.0)
        val = fn[1] * 0.45 + h_t * 0.35 + 0.20 * jit
        if val > 0.62:
            return F1_PALETTE["earth_hi"]
        if val > 0.34:
            return F1_PALETTE["earth_light"]
        if val > 0.08:
            return F1_PALETTE["earth_main"]
        if val > -0.15:
            return F1_PALETTE["earth_dark"]
        return F1_PALETTE["earth_deep"]

    add_sculpted_geodesic(m, "ico", 3, mound_deform, mound_color)

    # 2) Merged lumpy earth clods around the mound (6 x 20 = 120 tris, or shoulder uses pentakis=60)
    for k, (cctr, crad) in enumerate(clods):
        ctr_r = rot_y(cctr, yaw_seed) if seed != 0 else cctr
        is_shoulder = (variant == 2 and k == 0)
        add_sculpted_geodesic(
            m,
            "pentakis" if is_shoulder else "ico",
            1,
            lambda d, c=ctr_r, r=crad, sd=seed * 2.5 + k * 4.3 + variant * 19.0: (
                c[0] + d[0] * r[0] * (1.0 + 0.16 * _trig_noise3(d, sd)),
                max(0.0, c[1] + d[1] * r[1] * (1.0 + 0.16 * _trig_noise3(d, sd + 2.0))),
                c[2] + d[2] * r[2] * (1.0 + 0.16 * _trig_noise3(d, sd + 4.0)),
            ),
            lambda fc, fn, ti, k0=k: (
                F1_PALETTE["earth_light"] if fn[1] > 0.45 else (
                    F1_PALETTE["earth_main"] if (fn[1] > 0.0 or (ti + k0) % 2 == 0) else F1_PALETTE["earth_dark"]
                )
            ),
        )

    # 3) 2-3 Arched watertight tunnel entrances (each 64 tris)
    for k, (mctr, mdir, rh, rv) in enumerate(tunnel_records):
        _add_anthill_tunnel_entrance(
            m,
            mouth_center=mctr,
            outward_dir=mdir,
            r_horiz=rh,
            r_vert=rv,
            collar_thick=0.044,
            depth=0.16,
            seed=seed * 3.1 + k * 7.3 + variant * 11.0,
        )

    # 4) Sticks/twigs leaning against the mound (4-sided cylinders = 12 tris each)
    n_sticks = len(sticks) if count is None else int(_clamp(count, 3, 14))
    for k in range(n_sticks):
        if k < len(sticks):
            p0, p1, r0, r1 = sticks[k]
            if seed != 0:
                p0 = rot_y(p0, yaw_seed)
                p1 = rot_y(p1, yaw_seed)
        else:
            ang = rng.uniform(0.0, 2.0 * math.pi)
            p0 = (rx_m * 0.92 * math.cos(ang), 0.02, rz_m * 0.92 * math.sin(ang))
            p1 = (rx_m * 0.34 * math.cos(ang + 0.2), ry_m * rng.uniform(0.55, 0.92), rz_m * 0.34 * math.sin(ang + 0.2))
            r0, r1 = 0.015, 0.009
        col = F1_PALETTE["bark_light"] if k % 2 == 0 else F1_PALETTE["bark_dark"]
        m.add_cylinder_between(p0, p1, r0, r1, segments=4, color=col, cap_start=True, cap_end=True)

    # 5) Fallen leaves nestled along the slopes (16 tris each)
    for k, (l_az, y_frac, l_len, l_hw, is_dry) in enumerate(leaves):
        az = l_az + yaw_seed
        r_f = max(0.32, (1.0 - y_frac) ** 0.72)
        px = math.cos(az) * rx_m * r_f * 0.98
        pz = math.sin(az) * rz_m * r_f * 0.98
        py = max(0.06, ry_m * y_frac)
        # Leaf points slightly down-slope & tangentially along the mound flank
        fwd = v_norm((math.cos(az + 0.55) * 0.78, -0.58, math.sin(az + 0.55) * 0.78))
        up_l = v_norm((math.cos(az) * 0.65, 0.76, math.sin(az) * 0.65))
        c_top_a = F1_PALETTE["leaf_dry"] if is_dry else F1_PALETTE["moss_light"]
        c_top_b = F1_PALETTE["leaf_dry_dark"] if is_dry else F1_PALETTE["moss_dark"]
        c_bot = F1_PALETTE["earth_dark"] if is_dry else F1_PALETTE["moss_deep"]
        _add_almond_leaf_16(
            m,
            p_base=(px, py, pz),
            dir_fwd=fwd,
            dir_up=up_l,
            length=l_len,
            half_width=l_hw,
            half_thick=0.008,
            arch_height=0.022,
            cup_lift=0.012,
            col_top_a=c_top_a,
            col_top_b=c_top_b,
            col_bot=c_bot,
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

def validate_f1_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    min_tris: int = 300,
    max_tris: int = 2000,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 holes,
    0 bad normals, 0 zero-area tris, min_y = 0, centered X/Z, COLOR_0 without UVs/textures."""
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


# ---------------------------------------------------------------------------
# Registry: 16 Batch F1 Variants + 6 Base Type Aliases (for gen_server panel)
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


# Ordered 16 Batch F1 files (all in props/nature/)
F1_VARIANT_GROUPS: List[Tuple[str, Callable[..., MeshBuilder], int]] = [
    ("rock_outcrop", make_rock_outcrop, 3),
    ("cliff_chunk", make_cliff_chunk, 2),
    ("fallen_log_mossy", make_fallen_log_mossy, 3),
    ("stump_hollow", make_stump_hollow, 3),
    ("tree_young", make_tree_young, 3),
    ("anthill", make_anthill, 2),
]

F1_VARIANT_GENERATORS: Dict[str, Callable[..., MeshBuilder]] = {}
F1_ALL_TYPES: Dict[str, Callable[..., MeshBuilder]] = {}

for _base_name, _fn, _n_var in F1_VARIANT_GROUPS:
    F1_ALL_TYPES[_base_name] = _make_base_dispatch(_fn, _n_var)
    for _v in range(1, _n_var + 1):
        _v_name = f"{_base_name}_{_v:02d}"
        _disp = _make_variant_dispatch(_fn, _v)
        F1_VARIANT_GENERATORS[_v_name] = _disp
        F1_ALL_TYPES[_v_name] = _disp


def build_and_save(
    prop_type: str,
    out_path: Path,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> Tuple[MeshBuilder, bytes]:
    gen_fn = F1_ALL_TYPES[prop_type]
    mesh = gen_fn(seed=seed, scale=scale, noise=noise, count=count, tilt=tilt)
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def check_variant_dim_diffs(reports: Dict[str, Dict[str, object]], min_pct: float = 5.0) -> bool:
    """Verify every pair of variants within each type differs in dimensions by >= min_pct%."""
    all_pass = True
    print("\nПроверка различий габаритов вариантов (требование >= 5%):")
    for base_name, _, n_var in F1_VARIANT_GROUPS:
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
        description="Generate 16 low-poly fantasy forest terrain & big nature .glb models (Batch F1)."
    )
    parser.add_argument(
        "--type",
        choices=list(F1_ALL_TYPES.keys()),
        help="Single model type or variant (e.g. rock_outcrop_01 or rock_outcrop).",
    )
    parser.add_argument("--seed", type=int, default=0, help="Procedural RNG seed (default: 0).")
    parser.add_argument("--scale", type=float, default=1.0, help="Uniform scale multiplier (default: 1.0).")
    parser.add_argument("--noise", type=float, default=0.35, help="Shape noise intensity 0..1 (default: 0.35).")
    parser.add_argument("--count", type=int, default=None, help="Element count override (ignored if unsupported).")
    parser.add_argument("--tilt", type=float, default=0.0, help="Tilt/lean angle in degrees 0..45 (default: 0).")
    parser.add_argument("--out", type=Path, help="Output .glb path (used with --type).")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 16 Batch F1 models into props/nature/.",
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

    targets = list(F1_VARIANT_GENERATORS.keys()) if args.all else [args.type]
    custom_params = (
        args.seed != 0
        or abs(args.scale - 1.0) > 1e-6
        or abs(args.noise - 0.35) > 1e-6
        or args.count is not None
        or abs(args.tilt) > 1e-6
    )
    min_tris = 1 if custom_params else 300
    max_tris = 20000 if custom_params else 2000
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
        rep = validate_f1_mesh(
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
