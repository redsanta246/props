#!/usr/bin/env python3
"""Procedural low-poly giant fantasy tree generator (Lothlorien / Mirkwood style).

Generates 8 watertight, flat-shaded .glb models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, base at y = 0.

Reuses MeshBuilder and glTF 2.0 binary exporter from make_prop.py.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

# Ensure sibling module import works when invoked from any directory
_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from make_prop import (  # noqa: E402
    ColorRGB,
    MeshBuilder,
    Vec3,
    hex_to_linear,
    v_add,
    v_cross,
    v_dot,
    v_len,
    v_norm,
    v_scale,
    v_sub,
)

# ---------------------------------------------------------------------------
# Fantasy Giant Tree Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Bark: #4A3524 .. #5B4430 | Moss: #4E6B3A | Cut wood: #C9A978 / rings #A98A5F
# ---------------------------------------------------------------------------

TREE_PALETTE: Dict[str, ColorRGB] = {
    "bark_deep": hex_to_linear("#3E2C1E"),      # Deep crevices between ribs
    "bark_dark": hex_to_linear("#4A3524"),      # Primary dark bark
    "bark_mid": hex_to_linear("#523C29"),       # Mid-tone bark
    "bark_light": hex_to_linear("#5B4430"),     # Sun-lit outer bark ridges
    "bark_warm": hex_to_linear("#634B35"),      # Dry ridge highlight
    "moss_dark": hex_to_linear("#415A30"),      # Shaded moss
    "moss_main": hex_to_linear("#4E6B3A"),      # Muted forest green moss
    "moss_light": hex_to_linear("#5C7C46"),     # Highlighted upper moss
    "wood_cut": hex_to_linear("#C9A978"),       # Fresh cut light wood
    "wood_cut_alt": hex_to_linear("#C1A170"),   # Subtle light wood variation
    "wood_ring": hex_to_linear("#A98A5F"),      # Darker annual growth ring
    "wood_pith": hex_to_linear("#957851"),      # Heartwood pith center
    "wood_splinter": hex_to_linear("#B79667"),  # Torn / broken wood splinter
}


# ---------------------------------------------------------------------------
# Deterministic pseudo-noise helpers for organic sculpting
# ---------------------------------------------------------------------------

def _hash(i: float, seed: float = 0.0) -> float:
    """Deterministic value in [-1, 1]."""
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _smoothstep(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _v_lerp(a: Vec3, b: Vec3, t: float) -> Vec3:
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def _cubic_bezier(p0: Vec3, p1: Vec3, p2: Vec3, p3: Vec3, t: float) -> Vec3:
    u = 1.0 - t
    b0 = u * u * u
    b1 = 3.0 * u * u * t
    b2 = 3.0 * u * t * t
    b3 = t * t * t
    return (
        b0 * p0[0] + b1 * p1[0] + b2 * p2[0] + b3 * p3[0],
        b0 * p0[1] + b1 * p1[1] + b2 * p2[1] + b3 * p3[1],
        b0 * p0[2] + b1 * p1[2] + b2 * p2[2] + b3 * p3[2],
    )


# ---------------------------------------------------------------------------
# Shared Trunk Cross-Section (exact vertex-for-vertex docking for base/mid/top)
# ---------------------------------------------------------------------------

TRUNK_SEGMENTS = 24      # 12 vertical bark ribs (12 ridges + 12 furrows)
TRUNK_RIB_DEPTH = 0.065  # Furrow depth fraction of outer radius

# Canonical joint diameters (meters)
DIAM_BASE_BOTTOM = 5.00
DIAM_BASE_TOP = 4.20     # == DIAM_MID_BOTTOM
DIAM_MID_TOP = 3.50      # == DIAM_TOP_BOTTOM
DIAM_TOP_CROWN = 2.20


def make_trunk_ring(
    y: float,
    diameter: float,
    segments: int = TRUNK_SEGMENTS,
    rib_depth: float = TRUNK_RIB_DEPTH,
    twist_rad: float = 0.0,
    wobble_amp: float = 0.0,
    wobble_seed: float = 0.0,
    center_xz: Tuple[float, float] = (0.0, 0.0),
    y_offsets: Sequence[float] | None = None,
) -> List[Vec3]:
    """Generate a CCW (viewed from +Y) 12-ribbed bark ring at height y."""
    r_outer = diameter * 0.5
    cx, cz = center_xz
    ring: List[Vec3] = []
    for j in range(segments):
        # Negative angle step -> CCW when viewed from +Y (matches add_lathe_y)
        theta = -(2.0 * math.pi * j) / segments + twist_rad
        is_ridge = (j % 2 == 0)
        r = r_outer if is_ridge else r_outer * (1.0 - rib_depth)
        if wobble_amp > 0.0:
            r += wobble_amp * (
                0.6 * math.sin(3.0 * theta + wobble_seed)
                + 0.4 * math.cos(5.0 * theta - wobble_seed * 1.7)
            )
        yj = y + (y_offsets[j] if y_offsets is not None else 0.0)
        ring.append((cx + r * math.cos(theta), yj, cz + r * math.sin(theta)))
    return ring


def bark_rib_band_colors(
    segments: int,
    row_idx: int,
    moss_mask: Sequence[bool] | None = None,
) -> List[ColorRGB]:
    """Per-segment bark colors emphasizing alternating ridges and deep furrows."""
    cols: List[ColorRGB] = []
    for j in range(segments):
        if moss_mask is not None and moss_mask[j]:
            cols.append(
                TREE_PALETTE["moss_main"]
                if (j + row_idx) % 2 == 0
                else TREE_PALETTE["moss_dark"]
            )
            continue
        # Even j -> descending from ridge to furrow; odd j -> ascending furrow to ridge
        if j % 2 == 0:
            c = TREE_PALETTE["bark_light"] if (j // 2 + row_idx) % 3 != 0 else TREE_PALETTE["bark_mid"]
        else:
            c = TREE_PALETTE["bark_dark"] if (j // 2 + row_idx) % 2 == 0 else TREE_PALETTE["bark_deep"]
        cols.append(c)
    return cols


# ---------------------------------------------------------------------------
# Watertight Geometry Builders
# ---------------------------------------------------------------------------

def add_ringed_cap(
    m: MeshBuilder,
    outer_ring: Sequence[Vec3],
    center: Vec3,
    is_end: bool,
    ring_specs: Sequence[Tuple[float, ColorRGB]],
    center_color: ColorRGB,
    axis_normal: Vec3 = (0.0, 1.0, 0.0),
    wobble_amp: float = 0.025,
    wobble_seed: float = 1.3,
    height_jitter: float = 0.0,
) -> None:
    """Cap a closed ring with concentric annual growth rings (separate colored faces).

    `ring_specs` is a list of `(inner_fraction, color)` from outer edge (1.0)
    inward toward center (e.g. `[(0.92, bark_dark), (0.83, wood_cut), ...]`).
    Each band spans from the previous fraction to `inner_fraction` with `color`.
    The innermost circle is closed with a fan to `center` in `center_color`.

    Guarantees exact vertex sharing with `outer_ring` and watertight winding.
    """
    ring_ccw = list(outer_ring) if is_end else list(reversed(outer_ring))
    seg = len(ring_ccw)
    prev_ring = ring_ccw
    n_dir = v_norm(axis_normal)

    for band_idx, (frac, col) in enumerate(ring_specs):
        curr_ring: List[Vec3] = []
        for j in range(seg):
            v_out = ring_ccw[j]
            theta = (2.0 * math.pi * j) / seg
            # Subtle organic growth-ring eccentricity (fades near outer bark & center)
            fade = math.sin(math.pi * max(0.0, min(1.0, frac)))
            wob = 1.0 + wobble_amp * fade * (
                0.65 * math.sin(2.0 * theta + wobble_seed + band_idx * 0.12)
                + 0.35 * math.cos(3.0 * theta - wobble_seed * 1.4)
            )
            f_eff = max(0.03, min(0.985, frac * wob))
            pt = _v_lerp(center, v_out, f_eff)
            if height_jitter > 0.0:
                dh = height_jitter * math.sin(band_idx * 1.7 + j * 0.9 + wobble_seed)
                pt = v_add(pt, v_scale(n_dir, dh))
            curr_ring.append(pt)

        for j in range(seg):
            jn = (j + 1) % seg
            # Winding: outer edge (A[j] -> A[jn]) matches loft side's (A[jn] -> A[j])
            m.add_quad(curr_ring[j], prev_ring[j], prev_ring[jn], curr_ring[jn], col)

        prev_ring = curr_ring

    # Close innermost ring with triangle fan to center
    for j in range(seg):
        jn = (j + 1) % seg
        m.add_tri(center, prev_ring[j], prev_ring[jn], center_color)


def make_growth_ring_specs(num_dark_rings: int, has_bark_rim: bool = True) -> List[Tuple[float, ColorRGB]]:
    """Build concentric ring fractions & alternating light/dark wood colors."""
    specs: List[Tuple[float, ColorRGB]] = []
    outer_wood = 0.92 if has_bark_rim else 1.0
    if has_bark_rim:
        specs.append((outer_wood, TREE_PALETTE["bark_dark"]))

    # Alternate light wood band + narrower dark growth ring band
    inner_pith = 0.10
    span = outer_wood - inner_pith
    # Total visual cycles = num_dark_rings (each has a light wood band + dark ring)
    step = span / (num_dark_rings + 0.35)
    cur = outer_wood
    for k in range(num_dark_rings):
        light_w = step * 0.68
        dark_w = step * 0.32
        cur_light = max(inner_pith + 0.02, cur - light_w)
        light_col = TREE_PALETTE["wood_cut"] if k % 2 == 0 else TREE_PALETTE["wood_cut_alt"]
        specs.append((cur_light, light_col))

        cur_dark = max(inner_pith, cur_light - dark_w)
        specs.append((cur_dark, TREE_PALETTE["wood_ring"]))
        cur = cur_dark

    return specs


def compute_bishop_frames(points: Sequence[Vec3]) -> List[Tuple[Vec3, Vec3, Vec3]]:
    """Compute rotation-minimizing right-handed frames (U, V, T) along a 3D polyline."""
    n = len(points)
    tangents: List[Vec3] = []
    for i in range(n):
        if i == 0:
            t = v_sub(points[1], points[0])
        elif i == n - 1:
            t = v_sub(points[-1], points[-2])
        else:
            t = v_sub(points[i + 1], points[i - 1])
        tangents.append(v_norm(t))

    t0 = tangents[0]
    ref = (0.0, 1.0, 0.0) if abs(t0[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, t0))
    v = v_cross(t0, u)  # U x V = T? Check: (ref x T) x (T x (ref x T)) -> let's enforce!
    # Wait: u = ref x t0 -> u perp t0. If v = t0 x u, then u x v = u x (t0 x u) = t0!
    # Verified: (U, V, T) with V = T x U gives U x V = +T!

    frames: List[Tuple[Vec3, Vec3, Vec3]] = [(u, v, t0)]
    for i in range(1, n):
        ti = tangents[i]
        # Project previous U perpendicular to new tangent ti
        u_proj = v_sub(u, v_scale(ti, v_dot(u, ti)))
        if v_len(u_proj) < 1e-6:
            ref2 = (0.0, 1.0, 0.0) if abs(ti[1]) < 0.9 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(ref2, ti))
        else:
            u = v_norm(u_proj)
        v = v_norm(v_cross(ti, u))
        frames.append((u, v, ti))
    return frames


def add_swept_tube(
    m: MeshBuilder,
    points: Sequence[Vec3],
    radii: Sequence[float],
    segments: int,
    band_colors: Sequence[ColorRGB] | None = None,
    per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
    cap_start: bool = True,
    cap_end: bool = True,
    cap_start_color: ColorRGB | None = None,
    cap_end_color: ColorRGB | None = None,
    rib_depth: float = 0.0,
    scale_uv: Sequence[Tuple[float, float]] | None = None,
    clamp_min_y: float | None = None,
    twist_total: float = 0.0,
) -> List[List[Vec3]]:
    """Build a closed/open swept 3D tube along `points` with right-handed frames.

    Returns the generated rings so callers can optionally attach ringed caps.
    """
    n = len(points)
    frames = compute_bishop_frames(points)
    rings: List[List[Vec3]] = []

    for i in range(n):
        p = points[i]
        r_base = radii[i]
        u, v, _ = frames[i]
        su, sv = scale_uv[i] if scale_uv is not None else (1.0, 1.0)
        twist = twist_total * (i / max(1, n - 1))
        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments + twist
            r = r_base
            if rib_depth > 0.0 and (j % 2 == 1):
                r *= (1.0 - rib_depth)
            ca, sa = math.cos(theta) * su, math.sin(theta) * sv
            pt = v_add(p, v_add(v_scale(u, r * ca), v_scale(v, r * sa)))
            if clamp_min_y is not None and pt[1] < clamp_min_y:
                pt = (pt[0], clamp_min_y, pt[2])
            ring.append(pt)
        rings.append(ring)

    cols = band_colors if band_colors is not None else [TREE_PALETTE["bark_dark"]]
    m.add_loft_rings(
        rings,
        cols,
        cap_start=cap_start,
        cap_end=cap_end,
        cap_start_color=cap_start_color,
        cap_end_color=cap_end_color,
        per_segment_colors=per_segment_colors,
    )
    return rings


def add_moss_cushion(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float = 0.0,
    pitch: float = 0.0,
    segments: int = 8,
    rings_lat: int = 2,
    seed: float = 0.0,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a closed, pillowy low-poly moss cushion (watertight spheroid blob)."""
    rx, ry, rz = radii
    cy_cos, cy_sin = math.cos(yaw), math.sin(yaw)
    cp_cos, cp_sin = math.cos(pitch), math.sin(pitch)

    def xform(lx: float, ly: float, lz: float) -> Vec3:
        # Pitch around X, then yaw around Y
        y1 = ly * cp_cos - lz * cp_sin
        z1 = ly * cp_sin + lz * cp_cos
        x2 = lx * cy_cos + z1 * cy_sin
        z2 = -lx * cy_sin + z1 * cy_cos
        px = center[0] + x2
        py = max(clamp_min_y, center[1] + y1)
        pz = center[2] + z2
        return (px, py, pz)

    # Build latitude rings from bottom pole to top pole (CCW viewed from +Y)
    lat_rings: List[List[Vec3]] = []
    # Latitudes strictly inside (-pi/2, +pi/2)
    n_lat = max(2, rings_lat)
    for k in range(n_lat):
        # e.g., for n_lat=2: phi in [-0.35, +0.42] (flattened underside, rounded top)
        t = k / (n_lat - 1) if n_lat > 1 else 0.5
        phi = _lerp(-0.42, 0.55, t)
        ring: List[Vec3] = []
        for j in range(segments):
            theta = -(2.0 * math.pi * j) / segments
            bump = 1.0 + 0.14 * _hash(j + k * 13, seed)
            lx = rx * math.cos(phi) * math.cos(theta) * bump
            lz = rz * math.cos(phi) * math.sin(theta) * bump
            ly = ry * math.sin(phi) * (1.0 + 0.12 * _hash(j * 3 + k, seed + 5.0))
            ring.append(xform(lx, ly, lz))
        lat_rings.append(ring)

    # Side bands between latitude rings
    per_seg: List[List[ColorRGB]] = []
    for k in range(n_lat - 1):
        row = [
            TREE_PALETTE["moss_main"] if (j + k) % 2 == 0 else TREE_PALETTE["moss_dark"]
            for j in range(segments)
        ]
        per_seg.append(row)

    m.add_loft_rings(
        lat_rings,
        [TREE_PALETTE["moss_main"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # Bottom cap (flat-ish underside) & top domed cap
    bot_pole = xform(0.0, -ry * 0.65, 0.0)
    top_pole = xform(0.0, ry * 1.05, 0.0)
    r_bot = lat_rings[0]
    r_top = lat_rings[-1]
    for j in range(segments):
        jn = (j + 1) % segments
        # Bottom fan (outward = -Y): reversed order (bot_pole, r_bot[jn], r_bot[j])
        m.add_tri(bot_pole, r_bot[jn], r_bot[j], TREE_PALETTE["moss_dark"])
        # Top fan (outward = +Y): (top_pole, r_top[j], r_top[jn])
        col_top = TREE_PALETTE["moss_light"] if j % 2 == 0 else TREE_PALETTE["moss_main"]
        m.add_tri(top_pole, r_top[j], r_top[jn], col_top)


def add_splinter_shard(
    m: MeshBuilder,
    base_center: Vec3,
    tip: Vec3,
    radius_x: float,
    radius_z: float,
    color_bark: ColorRGB,
    color_wood: ColorRGB,
    sides: int = 5,
) -> None:
    """Add a watertight jagged wooden splinter prism tapering to a sharp tip."""
    axis = v_sub(tip, base_center)
    if v_len(axis) < 1e-5:
        return
    w = v_norm(axis)
    ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w))
    v = v_cross(w, u)  # U x V = W

    # Two rings: base and mid-taper, then closed apex at tip
    mid_pt = _v_lerp(base_center, tip, 0.52)
    r0: List[Vec3] = []
    r1: List[Vec3] = []
    for j in range(sides):
        theta = (2.0 * math.pi * j) / sides
        du = math.cos(theta) * radius_x
        dv = math.sin(theta) * radius_z
        off = v_add(v_scale(u, du), v_scale(v, dv))
        r0.append(v_add(base_center, off))
        r1.append(v_add(mid_pt, v_scale(off, 0.55)))

    side_cols = [color_bark if j < sides // 2 else color_wood for j in range(sides)]
    m.add_loft_rings(
        [r0, r1],
        [color_wood],
        cap_start=True,
        cap_end=False,
        cap_start_color=color_wood,
        per_segment_colors=[side_cols],
    )
    # Close tip with triangle fan (outward from r1[j] -> r1[jn] -> tip)
    for j in range(sides):
        jn = (j + 1) % sides
        m.add_tri(r1[j], r1[jn], tip, side_cols[j])


def add_buttress_root(
    m: MeshBuilder,
    angle: float,
    trunk_radius: float,
    reach: float,
    attach_height: float,
    width_base: float,
    height_mid: float,
    stations: int = 8,
    segments: int = 8,
    seed: float = 0.0,
    with_side_toe: bool = False,
) -> None:
    """Add a monumental Lothlorien-style buttress root fin sweeping from trunk to y=0.

    Starts slightly embedded inside the trunk (at radius = trunk_radius * 0.72)
    so there is never a seam, sweeps gracefully outward to `trunk_radius + reach`
    at y = 0, with a tall vertical fin cross-section that flattens onto the ground.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    # Tangential sideways direction
    tx, tz = -sa, ca

    # Lateral organic S-curve wiggle
    sway_sign = 1.0 if _hash(angle * 10.0, seed) >= 0 else -1.0
    sway_amp = reach * (0.10 + 0.06 * abs(_hash(angle * 7.0, seed + 2.0)))

    r_start = trunk_radius * 0.72
    r_end = trunk_radius + reach

    pts: List[Vec3] = []
    radii: List[float] = []
    scales: List[Tuple[float, float]] = []

    for i in range(stations):
        t = i / (stations - 1)
        # Radial distance along ground
        rad = _lerp(r_start, r_end, t ** 0.92)
        # Concave gothic buttress curve downward to ground
        y_top = attach_height * ((1.0 - t) ** 1.65)
        # Cross-section vertical half-height & horizontal half-width
        if i == 0:
            half_h = attach_height * 0.42
            half_w = width_base * 0.50
            yc = max(half_h, y_top * 0.55)
        elif i == stations - 1:
            half_h = 0.11
            half_w = width_base * 0.24
            yc = half_h * 0.65
        else:
            # Tall fin near trunk, broader gripping knuckle on ground
            half_h = max(0.14, y_top * 0.52 + height_mid * math.sin(math.pi * t) * 0.35)
            half_w = width_base * _lerp(0.55, 0.32, t) * (1.0 + 0.22 * math.sin(math.pi * t))
            yc = max(half_h * 0.75, y_top * 0.52)
            # Pull outer portion solidly onto the ground y = 0
            if t > 0.45:
                ground_blend = _smoothstep((t - 0.45) / 0.55)
                yc = _lerp(yc, half_h * 0.72, ground_blend)

        lat = sway_amp * math.sin(math.pi * t * 1.15) * sway_sign
        px = rad * ca + lat * tx
        pz = rad * sa + lat * tz
        pts.append((px, yc, pz))

        # Encode vertical vs horizontal scaling into radii + scale_uv
        # For a radial curve moving outward & downward, we want a reliable vertical fin!
        radii.append(1.0)
        scales.append((half_w, half_h))

    # Build rings explicitly with world-up vertical & tangential-horizontal axes
    # so the buttress fin ALWAYS stands vertically upright and rests flat on y = 0!
    rings: List[List[Vec3]] = []
    for i in range(stations):
        t = i / (stations - 1)
        p = pts[i]
        half_w, half_h = scales[i]

        # Local tangent along root
        if i == 0:
            tang = v_norm(v_sub(pts[1], pts[0]))
        elif i == stations - 1:
            tang = v_norm(v_sub(pts[-1], pts[-2]))
        else:
            tang = v_norm(v_sub(pts[i + 1], pts[i - 1]))

        # Right-handed frame (U = horizontal right, V = upright normal, T = tang)
        # Check: U = normalize(cross(world_up, tang))? Wait:
        # If tang = (+1, 0, 0), world_up = (0, 1, 0):
        # cross(world_up, tang) = (0, 0, -1). Then V = cross(tang, U) = (0, +1, 0)!
        # Check U x V = (0,0,-1) x (0,1,0) = (+1,0,0) = +tang! YES!
        u = v_cross((0.0, 1.0, 0.0), tang)
        if v_len(u) < 1e-5:
            u = (tx, 0.0, tz)
        else:
            u = v_norm(u)
        v = v_norm(v_cross(tang, u))

        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            cu, sv = math.cos(theta), math.sin(theta)
            # Slightly narrower ridge on top, wider splayed foot at bottom
            w_mod = half_w * (0.78 if sv > 0.2 else 1.15)
            h_mod = half_h * (1.05 if sv > 0.0 else 0.90)
            pt = v_add(p, v_add(v_scale(u, w_mod * cu), v_scale(v, h_mod * sv)))
            # Keep bottom flush with ground y = 0 on outer 65% of root
            if pt[1] < 0.0 or (t > 0.42 and sv < -0.55):
                pt = (pt[0], max(0.0, min(pt[1], 0.0) if t > 0.50 else pt[1]), pt[2])
            if pt[1] < 0.0:
                pt = (pt[0], 0.0, pt[2])
            ring.append(pt)
        rings.append(ring)

    # Color bands: darker near ground/underneath, lighter on upper crest, occasional moss on top
    per_seg: List[List[ColorRGB]] = []
    for b in range(stations - 1):
        t_mid = (b + 0.5) / (stations - 1)
        row: List[ColorRGB] = []
        for j in range(segments):
            theta = (2.0 * math.pi * (j + 0.5)) / segments
            sv = math.sin(theta)
            if sv > 0.45 and 0.20 < t_mid < 0.72 and int(abs(seed * 10 + b)) % 3 == 0:
                row.append(TREE_PALETTE["moss_main"])
            elif sv > 0.35:
                row.append(TREE_PALETTE["bark_light"])
            elif sv > -0.25:
                row.append(TREE_PALETTE["bark_mid"] if (j + b) % 2 == 0 else TREE_PALETTE["bark_dark"])
            else:
                row.append(TREE_PALETTE["bark_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=TREE_PALETTE["bark_deep"],
        cap_end_color=TREE_PALETTE["bark_dark"],
        per_segment_colors=per_seg,
    )

    # Optional gnarly secondary root toe forking off near the ground
    if with_side_toe:
        fork_idx = max(2, stations // 2)
        p_fork = pts[fork_idx]
        side_ang = angle + sway_sign * 0.44
        toe_len = reach * 0.46
        p0 = (p_fork[0], max(0.28, p_fork[1] * 0.7), p_fork[2])
        p1 = (
            p0[0] + math.cos(side_ang) * toe_len * 0.48,
            max(0.18, p0[1] * 0.55),
            p0[2] + math.sin(side_ang) * toe_len * 0.48,
        )
        p2 = (
            p0[0] + math.cos(side_ang) * toe_len,
            0.09,
            p0[2] + math.sin(side_ang) * toe_len,
        )
        add_swept_tube(
            m,
            [p0, p1, p2],
            [width_base * 0.28, width_base * 0.20, 0.08],
            segments=6,
            band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"]],
            cap_start=True,
            cap_end=True,
            clamp_min_y=0.0,
        )


# ---------------------------------------------------------------------------
# 1) trunk_base — Основание ствола (~2500 tris)
# ---------------------------------------------------------------------------

def make_trunk_base() -> MeshBuilder:
    """1) Giant trunk base: Ø5.00m -> Ø4.20m, height 8.00m, 8 buttresses (+2.50m), 12 bark ribs."""
    m = MeshBuilder("TrunkBase")
    height = 8.00
    n_bands = 10  # 11 rings along 8 m

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        y = height * t
        # Smooth organic taper from 5.00 m at y=0 to 4.20 m at y=8.00 m
        # Slightly broader flare near base, smoothly converging to exact 4.20 m at top
        diam = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t ** 0.85)
        if i == 0:
            diam = DIAM_BASE_BOTTOM
        elif i == n_bands:
            diam = DIAM_BASE_TOP

        # Gentle mid-section twist & organic bark swell that returns to 0 at joints
        env = math.sin(math.pi * t)
        twist = 0.085 * env
        wobble = 0.055 * env

        ring = make_trunk_ring(
            y=y,
            diameter=diam,
            segments=TRUNK_SEGMENTS,
            rib_depth=TRUNK_RIB_DEPTH,
            twist_rad=twist,
            wobble_amp=wobble,
            wobble_seed=1.1 + i * 0.45,
        )
        rings.append(ring)

    for b in range(n_bands):
        moss_mask = [
            (b <= 2 and (j % 4 == 1 or j % 6 == 3))
            for j in range(TRUNK_SEGMENTS)
        ]
        per_seg.append(bark_rib_band_colors(TRUNK_SEGMENTS, b, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=TREE_PALETTE["bark_deep"],
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=per_seg,
    )

    # 8 colossal buttress roots radiating outward 2.50 m along the ground
    for k in range(8):
        base_ang = (2.0 * math.pi * k) / 8.0
        ang_jitter = 0.09 * _hash(k, 3.7)
        ang = base_ang + ang_jitter
        # Reach ~2.50 m beyond the 2.50 m trunk radius (total radius ~5.00 m)
        reach = 2.50 + 0.06 * _hash(k, 1.9)
        attach_h = 3.20 + 0.85 * (0.5 + 0.5 * _hash(k, 8.2))
        width_b = 0.82 + 0.18 * (0.5 + 0.5 * _hash(k, 5.4))
        add_buttress_root(
            m,
            angle=ang,
            trunk_radius=DIAM_BASE_BOTTOM * 0.5,
            reach=reach,
            attach_height=attach_h,
            width_base=width_b,
            height_mid=0.72,
            stations=9,
            segments=8,
            seed=k * 1.7 + 0.5,
            with_side_toe=True,
        )

        # Moss cushion tucked into the crevice between adjacent buttress roots
        crevice_ang = base_ang + math.pi / 8.0
        r_moss = DIAM_BASE_BOTTOM * 0.5 + 0.35 + 0.15 * abs(_hash(k, 11.3))
        mx = r_moss * math.cos(crevice_ang)
        mz = r_moss * math.sin(crevice_ang)
        add_moss_cushion(
            m,
            center=(mx, 0.24, mz),
            radii=(0.55, 0.28, 0.42),
            yaw=crevice_ang,
            segments=8,
            rings_lat=2,
            seed=k * 2.3,
            clamp_min_y=0.0,
        )

    # Extra upper moss patches clinging to the colossal lower bark ribs
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.4
        ym = 2.6 + 1.4 * (k % 3) * 0.5
        t = ym / height
        r_at = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t ** 0.85) * 0.49
        add_moss_cushion(
            m,
            center=(r_at * math.cos(ang), ym, r_at * math.sin(ang)),
            radii=(0.45, 0.38, 0.24),
            yaw=ang + math.pi * 0.5,
            segments=8,
            rings_lat=2,
            seed=20.0 + k * 3.1,
            clamp_min_y=0.0,
        )

    # Keep trunk strictly centered on (0, 0) axis; ensure min_y == 0.0
    # Extra moss cushion clinging to mid-trunk bark crevice
    add_moss_cushion(
        m,
        center=(-DIAM_BASE_TOP * 0.44, 1.85, 0.42),
        radii=(0.34, 0.24, 0.22),
        yaw=0.6,
        segments=8,
        rings_lat=2,
        seed=37.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=False)
    return m


# ---------------------------------------------------------------------------
# 2) trunk_mid — Секция ствола (~1200 tris)
# ---------------------------------------------------------------------------

def make_trunk_mid() -> MeshBuilder:
    """2) Middle trunk section: Ø4.20m -> Ø3.50m (seamless base<->top), height 8.00m, 2 stubs."""
    m = MeshBuilder("TrunkMid")
    height = 8.00
    n_bands = 11  # 12 rings

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        y = height * t
        # Smooth taper from exact base-top Ø4.20m through ~Ø4.00m to exact Ø3.50m
        if i == 0:
            diam = DIAM_BASE_TOP
        elif i == n_bands:
            diam = DIAM_MID_TOP
        else:
            # Slightly quicker initial settle into 4.00m then steady taper to 3.50m
            diam = _lerp(DIAM_BASE_TOP, DIAM_MID_TOP, t ** 0.82)

        env = math.sin(math.pi * t)
        twist = 0.09 * env
        wobble = 0.045 * env

        ring = make_trunk_ring(
            y=y,
            diameter=diam,
            segments=TRUNK_SEGMENTS,
            rib_depth=TRUNK_RIB_DEPTH,
            twist_rad=twist,
            wobble_amp=wobble,
            wobble_seed=4.2 + i * 0.5,
        )
        rings.append(ring)

    for b in range(n_bands):
        moss_mask = [
            (b in (2, 3, 6) and j in (2, 3, 14, 15))
            for j in range(TRUNK_SEGMENTS)
        ]
        per_seg.append(bark_rib_band_colors(TRUNK_SEGMENTS, b + 2, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=TREE_PALETTE["wood_cut"],
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=per_seg,
    )

    # Pair of short gnarled branch stubs with bark collars and cut/broken tips
    stub_defs = [
        # (angle, y_attach, length, r_base, r_tip, rise, ringed_cut)
        (0.55, 3.10, 1.15, 0.42, 0.25, 0.42, True),    # Front-right (+Z/+X)
        (3.85, 5.45, 0.92, 0.35, 0.19, 0.40, False),   # Back-left (-Z/-X)
    ]

    for idx, (ang, y0, length, r0, r1, rise, ringed_cut) in enumerate(stub_defs):
        ca, sa = math.cos(ang), math.sin(ang)
        t_h = y0 / height
        r_trunk = _lerp(DIAM_BASE_TOP, DIAM_MID_TOP, t_h ** 0.82) * 0.5

        p_in = ((r_trunk * 0.78) * ca, y0 - 0.08, (r_trunk * 0.78) * sa)
        p_col = ((r_trunk * 0.98) * ca, y0 + 0.02, (r_trunk * 0.98) * sa)
        p_mid = ((r_trunk + length * 0.52) * ca, y0 + rise * 0.52, (r_trunk + length * 0.52) * sa)
        p_tip = ((r_trunk + length) * ca, y0 + rise, (r_trunk + length) * sa)

        stub_pts = [p_in, p_col, p_mid, p_tip]
        stub_rads = [r0 * 1.28, r0 * 1.05, _lerp(r0, r1, 0.55), r1]
        stub_seg = 12
        stub_cols = [
            bark_rib_band_colors(stub_seg, idx * 3 + b)
            for b in range(len(stub_pts) - 1)
        ]

        stub_rings = add_swept_tube(
            m,
            stub_pts,
            stub_rads,
            segments=stub_seg,
            per_segment_colors=stub_cols,
            cap_start=True,
            cap_end=False,
            cap_start_color=TREE_PALETTE["bark_deep"],
            rib_depth=0.06,
        )

        end_dir = v_norm(v_sub(p_tip, p_mid))
        if ringed_cut:
            # Cut stub end with 3 concentric annual growth rings
            specs = make_growth_ring_specs(num_dark_rings=3, has_bark_rim=True)
            add_ringed_cap(
                m,
                stub_rings[-1],
                p_tip,
                is_end=True,
                ring_specs=specs,
                center_color=TREE_PALETTE["wood_pith"],
                axis_normal=end_dir,
                wobble_amp=0.03,
                wobble_seed=idx + 2.1,
            )
        else:
            # Jagged broken stub end + 3 splinter shards
            specs = make_growth_ring_specs(num_dark_rings=2, has_bark_rim=True)
            add_ringed_cap(
                m,
                stub_rings[-1],
                p_tip,
                is_end=True,
                ring_specs=specs,
                center_color=TREE_PALETTE["wood_splinter"],
                axis_normal=end_dir,
                wobble_amp=0.05,
                wobble_seed=idx + 5.3,
                height_jitter=0.03,
            )
            for s_i in range(3):
                sa_off = (2.0 * math.pi * s_i) / 3.0 + 0.4
                # Offset shard slightly off center along ring
                pt_ring = stub_rings[-1][(s_i * 4) % stub_seg]
                shard_base = _v_lerp(p_tip, pt_ring, 0.58)
                shard_tip = v_add(shard_base, v_scale(end_dir, 0.16 + 0.08 * (s_i % 2)))
                add_splinter_shard(
                    m,
                    v_sub(shard_base, v_scale(end_dir, 0.06)),
                    shard_tip,
                    radius_x=0.055,
                    radius_z=0.04,
                    color_bark=TREE_PALETTE["bark_dark"],
                    color_wood=TREE_PALETTE["wood_splinter"],
                    sides=4,
                )

        # Moss tuft resting on upper shoulder of each stub
        moss_pt = (
            (r_trunk + length * 0.35) * ca,
            y0 + rise * 0.35 + r0 * 0.72,
            (r_trunk + length * 0.35) * sa,
        )
        add_moss_cushion(
            m,
            center=moss_pt,
            radii=(0.30, 0.16, 0.24),
            yaw=ang,
            segments=8,
            rings_lat=2,
            seed=30.0 + idx * 4.5,
            clamp_min_y=0.0,
        )

    # Extra moss cushion clinging to mid-trunk bark crevice
    add_moss_cushion(
        m,
        center=(-DIAM_BASE_TOP * 0.44, 1.85, 0.42),
        radii=(0.34, 0.24, 0.22),
        yaw=0.6,
        segments=8,
        rings_lat=2,
        seed=37.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=False)
    return m


# ---------------------------------------------------------------------------
# 3) trunk_top — Верхушка (~2000 tris)
# ---------------------------------------------------------------------------

def make_trunk_top() -> MeshBuilder:
    """3) Upper trunk section: Ø3.50m -> Ø2.20m, height 7.00m, 3 branches (2.5-3.5m), broken top."""
    m = MeshBuilder("TrunkTop")
    crown_base_y = 6.25
    total_height = 7.00
    n_bands = 9

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    # Jagged vertical rim offsets for the broken top ring
    top_y_offsets = [
        0.16 * math.sin(3.0 * (2.0 * math.pi * j / TRUNK_SEGMENTS) + 0.5)
        + 0.12 * math.cos(5.0 * (2.0 * math.pi * j / TRUNK_SEGMENTS) - 0.8)
        + 0.08 * _hash(j, 7.1)
        for j in range(TRUNK_SEGMENTS)
    ]

    for i in range(n_bands + 1):
        t = i / n_bands
        y = crown_base_y * t
        if i == 0:
            diam = DIAM_MID_TOP  # Exact match to trunk_mid top (Ø3.50m)
        elif i == n_bands:
            diam = DIAM_TOP_CROWN  # Ø2.20m at broken crown
        else:
            # Passes smoothly through ~Ø3.00m around y=2.0m down to Ø2.20m
            diam = _lerp(DIAM_MID_TOP, DIAM_TOP_CROWN, t ** 0.88)

        # Twist starts at 0 at y=0 (exact docking with trunk_mid)
        twist = 0.12 * math.sin(math.pi * t * 0.75)
        wobble = 0.045 * (t ** 0.7)
        y_offs = [off * (t ** 3.0) for off in top_y_offsets] if i > 0 else None

        ring = make_trunk_ring(
            y=y,
            diameter=diam,
            segments=TRUNK_SEGMENTS,
            rib_depth=TRUNK_RIB_DEPTH,
            twist_rad=twist,
            wobble_amp=wobble,
            wobble_seed=8.4 + i * 0.6,
            y_offsets=y_offs,
        )
        rings.append(ring)

    for b in range(n_bands):
        moss_mask = [
            (b in (1, 2, 4) and j in (6, 7, 18, 19))
            for j in range(TRUNK_SEGMENTS)
        ]
        per_seg.append(bark_rib_band_colors(TRUNK_SEGMENTS, b + 5, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=per_seg,
    )

    # Cap broken jagged crown with exposed light/splintered wood rings + central hollow dip
    top_center = (0.0, crown_base_y - 0.12, 0.0)
    broken_specs = [
        (0.90, TREE_PALETTE["bark_dark"]),
        (0.76, TREE_PALETTE["wood_cut"]),
        (0.60, TREE_PALETTE["wood_ring"]),
        (0.42, TREE_PALETTE["wood_splinter"]),
        (0.24, TREE_PALETTE["wood_ring"]),
    ]
    add_ringed_cap(
        m,
        rings[-1],
        top_center,
        is_end=True,
        ring_specs=broken_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, 1.0, 0.0),
        wobble_amp=0.06,
        wobble_seed=9.2,
        height_jitter=0.09,
    )

    # 6 jagged splintered wood spikes rising from the snapped crown up to y = 7.00 m
    spike_heights = [7.00, 6.82, 6.94, 6.72, 6.88, 6.66]
    for k in range(6):
        ang = (2.0 * math.pi * k) / 6.0 + 0.22 * _hash(k, 4.4)
        r_sp = (DIAM_TOP_CROWN * 0.5) * (0.76 if k % 2 == 0 else 0.54)
        bx = r_sp * math.cos(ang)
        bz = r_sp * math.sin(ang)
        by = crown_base_y - 0.18
        tip_x = bx * 0.94 + 0.08 * math.cos(ang)
        tip_z = bz * 0.94 + 0.08 * math.sin(ang)
        tip_y = spike_heights[k]
        add_splinter_shard(
            m,
            (bx, by, bz),
            (tip_x, tip_y, tip_z),
            radius_x=0.22 if k % 2 == 0 else 0.16,
            radius_z=0.14 if k % 2 == 0 else 0.12,
            color_bark=TREE_PALETTE["bark_dark"],
            color_wood=TREE_PALETTE["wood_cut"] if k % 2 == 0 else TREE_PALETTE["wood_splinter"],
            sides=5,
        )

    # 3 massive Lothlorien / Mirkwood limbs (length 2.50 - 3.50 m each) with forks
    # (angle, y_attach, length, r_base, r_tip, rise, curve_sway, sub_branches)
    branch_defs = [
        (0.62, 2.35, 3.45, 0.44, 0.11, 1.85, 0.48, 2),   # Front-right giant limb
        (2.78, 3.55, 3.05, 0.39, 0.10, 1.60, -0.42, 2),  # Back-left sweeping limb
        (4.82, 4.45, 2.60, 0.34, 0.09, 1.45, 0.35, 2),   # Front-left upper limb
    ]

    for b_idx, (ang, y0, length, r0, r1, rise, sway, n_subs) in enumerate(branch_defs):
        ca, sa = math.cos(ang), math.sin(ang)
        tx, tz = -sa, ca
        t_h = y0 / crown_base_y
        r_trunk = _lerp(DIAM_MID_TOP, DIAM_TOP_CROWN, t_h ** 0.88) * 0.5

        # Cubic Bezier from embedded trunk core out to sweeping tip
        p0 = ((r_trunk * 0.72) * ca, y0 - 0.10, (r_trunk * 0.72) * sa)
        p1 = ((r_trunk + length * 0.32) * ca + sway * 0.35 * tx, y0 + rise * 0.28, (r_trunk + length * 0.32) * sa + sway * 0.35 * tz)
        p2 = ((r_trunk + length * 0.72) * ca + sway * 0.85 * tx, y0 + rise * 0.85, (r_trunk + length * 0.72) * sa + sway * 0.85 * tz)
        p3 = ((r_trunk + length) * ca + sway * 0.45 * tx, min(total_height - 0.15, y0 + rise), (r_trunk + length) * sa + sway * 0.45 * tz)

        n_st = 8
        pts = [_cubic_bezier(p0, p1, p2, p3, i / (n_st - 1)) for i in range(n_st)]
        rads = [_lerp(r0 * 1.15, r1, (i / (n_st - 1)) ** 0.85) for i in range(n_st)]
        b_seg = 10
        b_cols = [
            bark_rib_band_colors(b_seg, b_idx * 4 + s)
            for s in range(n_st - 1)
        ]

        add_swept_tube(
            m,
            pts,
            rads,
            segments=b_seg,
            per_segment_colors=b_cols,
            cap_start=True,
            cap_end=True,
            cap_start_color=TREE_PALETTE["bark_deep"],
            cap_end_color=TREE_PALETTE["wood_splinter"],
            rib_depth=0.055,
        )

        # Secondary forked offshoots along each main branch
        for s_idx in range(n_subs):
            st_i = 3 if s_idx == 0 else 5
            base_pt = pts[st_i]
            base_r = rads[st_i] * 0.72
            side_sgn = 1.0 if (s_idx % 2 == 0) else -1.0
            sub_ang = ang + side_sgn * (0.58 + 0.15 * s_idx)
            sub_len = length * (0.40 if s_idx == 0 else 0.30)
            sca, ssa = math.cos(sub_ang), math.sin(sub_ang)

            sp0 = base_pt
            sp1 = (base_pt[0] + sca * sub_len * 0.42, base_pt[1] + sub_len * 0.28, base_pt[2] + ssa * sub_len * 0.42)
            sp2 = (base_pt[0] + sca * sub_len * 0.78, min(total_height - 0.18, base_pt[1] + sub_len * 0.56), base_pt[2] + ssa * sub_len * 0.78)
            sp3 = (base_pt[0] + sca * sub_len, min(total_height - 0.12, base_pt[1] + sub_len * 0.70), base_pt[2] + ssa * sub_len)

            s_pts = [_cubic_bezier(sp0, sp1, sp2, sp3, i / 4.0) for i in range(5)]
            s_rads = [_lerp(base_r, 0.055, i / 4.0) for i in range(5)]
            add_swept_tube(
                m,
                s_pts,
                s_rads,
                segments=8,
                band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"], TREE_PALETTE["bark_light"]],
                cap_start=True,
                cap_end=True,
                cap_end_color=TREE_PALETTE["wood_splinter"],
            )

        # Moss cushion draped on top of the heavy branch elbow
        elbow = pts[3]
        add_moss_cushion(
            m,
            center=(elbow[0], elbow[1] + rads[3] * 0.78, elbow[2]),
            radii=(0.36, 0.16, 0.26),
            yaw=ang,
            segments=8,
            rings_lat=2,
            seed=45.0 + b_idx * 3.3,
            clamp_min_y=0.0,
        )

    # Extra moss cushion clinging to mid-trunk bark crevice
    add_moss_cushion(
        m,
        center=(-DIAM_BASE_TOP * 0.44, 1.85, 0.42),
        radii=(0.34, 0.24, 0.22),
        yaw=0.6,
        segments=8,
        rings_lat=2,
        seed=37.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=False)
    return m


# ---------------------------------------------------------------------------
# 4) tree_stump — Пень (~1500 tris)
# ---------------------------------------------------------------------------

def make_tree_stump() -> MeshBuilder:
    """4) Giant tree stump: Ø5.20m, height 1.20m, 7 growth rings, 8 buttress roots, uneven rim."""
    m = MeshBuilder("TreeStump")
    base_diam = 5.20
    top_diam = 4.78
    height = 1.20
    seg = 24  # 12 bark ribs

    # Slightly uneven saw/axe-felled top rim (max Y = 1.20 m)
    raw_rim = [
        0.025 * math.sin(2.0 * (2.0 * math.pi * j / seg) + 0.6)
        + 0.018 * math.cos(5.0 * (2.0 * math.pi * j / seg) - 0.4)
        + 0.012 * _hash(j, 2.7)
        for j in range(seg)
    ]
    max_rim = max(raw_rim)
    rim_offsets = [v - max_rim for v in raw_rim]  # <= 0, max exactly 0.0

    # 4 height stations along the 1.20 m stump body
    n_bands = 3
    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        y = height * t
        # Flared skirt at base tapering smoothly to cut height
        diam = _lerp(base_diam, top_diam, t ** 0.72)
        y_offs = [off * (t ** 1.5) for off in rim_offsets] if i > 0 else None
        ring = make_trunk_ring(
            y=y,
            diameter=diam,
            segments=seg,
            rib_depth=0.068,
            twist_rad=0.04 * t,
            wobble_amp=0.04 * (0.4 + 0.6 * t),
            wobble_seed=3.3 + i * 0.4,
            y_offsets=y_offs,
        )
        rings.append(ring)

    for b in range(n_bands):
        moss_mask = [
            (b == 0 and (j % 3 == 1))
            for j in range(seg)
        ]
        per_seg.append(bark_rib_band_colors(seg, b, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=per_seg,
    )

    # Cut top surface with 7 distinct annual growth rings (separate colored faces!)
    top_center = (0.04, height - max_rim * 0.65, -0.03)
    specs = make_growth_ring_specs(num_dark_rings=7, has_bark_rim=True)
    add_ringed_cap(
        m,
        rings[-1],
        top_center,
        is_end=True,
        ring_specs=specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, 1.0, 0.0),
        wobble_amp=0.032,
        wobble_seed=6.1,
        height_jitter=0.004,
    )

    # 8 stout buttress roots gripping the ground around the stump
    for k in range(8):
        ang = (2.0 * math.pi * k) / 8.0 + 0.08 * _hash(k, 5.2)
        reach = 1.45 + 0.25 * (0.5 + 0.5 * _hash(k, 9.1))
        add_buttress_root(
            m,
            angle=ang,
            trunk_radius=base_diam * 0.48,
            reach=reach,
            attach_height=0.92 + 0.14 * _hash(k, 1.4),
            width_base=0.72 + 0.12 * _hash(k, 3.8),
            height_mid=0.38,
            stations=5,
            segments=6,
            seed=10.0 + k * 2.1,
            with_side_toe=False,
        )

    # 4 moss pillows nestled between the stump roots
    for k in range(4):
        ang = (2.0 * math.pi * k) / 4.0 + math.pi / 8.0
        r_m = base_diam * 0.5 + 0.28
        add_moss_cushion(
            m,
            center=(r_m * math.cos(ang), 0.18, r_m * math.sin(ang)),
            radii=(0.48, 0.22, 0.36),
            yaw=ang,
            segments=6,
            rings_lat=2,
            seed=60.0 + k * 2.9,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) fallen_log — Бревно (~1400 tris)
# ---------------------------------------------------------------------------

def make_fallen_log() -> MeshBuilder:
    """5) Fallen giant log: Ø2.00m, length 6.00m, lying on side, 1 ringed end, 1 broken end."""
    m = MeshBuilder("FallenLog")
    diam = 2.00
    radius = diam * 0.5
    total_len = 6.00
    # Body runs from x = -3.00 (clean ringed cut) to x = +2.48 (jagged break rim),
    # with wooden splinters protruding to x = +3.00 -> exact 6.00 m length!
    x_start = -total_len * 0.5
    x_break = total_len * 0.5 - 0.52
    seg = 20  # 10 longitudinal bark ribs
    n_bands = 9

    # Jagged break axial offsets at the +X broken end
    break_x_offs = [
        0.16 * math.sin(3.0 * (2.0 * math.pi * j / seg) + 0.4)
        + 0.11 * math.cos(5.0 * (2.0 * math.pi * j / seg) - 0.9)
        + 0.06 * _hash(j, 4.1)
        for j in range(seg)
    ]

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        x_base = _lerp(x_start, x_break, t)
        # Subtle organic arc/bend along the 6 m length
        z_curve = 0.09 * math.sin(math.pi * t)
        y_center = radius
        r_local = radius * _lerp(1.0, 0.95, t)

        # Build ring in (Y, Z) plane around +X tangent!
        # Right-handed frame for T = (+1, 0, 0): U = (0, 0, -1), V = (0, 1, 0) -> U x V = (+1, 0, 0)!
        ring: List[Vec3] = []
        for j in range(seg):
            theta = (2.0 * math.pi * j) / seg + 0.07 * math.sin(math.pi * t)
            is_ridge = (j % 2 == 0)
            r = r_local if is_ridge else r_local * 0.935
            r += 0.025 * math.sin(math.pi * t) * math.sin(3.0 * theta + i * 0.4)
            z_off = -r * math.cos(theta)
            y_off = r * math.sin(theta)
            py = max(0.0, y_center + y_off)
            # Slightly settle bottom flat onto ground y = 0
            if py < 0.05:
                py = 0.0
            px = x_base + (break_x_offs[j] * (t ** 3.0) if i > 0 else 0.0)
            ring.append((px, py, z_curve + z_off))
        rings.append(ring)

    for b in range(n_bands):
        row: List[ColorRGB] = []
        for j in range(seg):
            theta = (2.0 * math.pi * (j + 0.5)) / seg
            sv = math.sin(theta)
            # Lush moss along the top ridge of the fallen log
            if sv > 0.55 and (1 <= b <= 7) and (b + j) % 3 != 0:
                row.append(TREE_PALETTE["moss_main"] if (b + j) % 2 == 0 else TREE_PALETTE["moss_dark"])
            elif j % 2 == 0:
                row.append(TREE_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else TREE_PALETTE["bark_mid"])
            else:
                row.append(TREE_PALETTE["bark_dark"] if sv > -0.3 else TREE_PALETTE["bark_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # Start end (-X): clean cut face with 6 annual growth rings!
    start_center = (x_start, radius, 0.0)
    cut_specs = make_growth_ring_specs(num_dark_rings=6, has_bark_rim=True)
    add_ringed_cap(
        m,
        rings[0],
        start_center,
        is_end=False,
        ring_specs=cut_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(-1.0, 0.0, 0.0),
        wobble_amp=0.03,
        wobble_seed=2.4,
        height_jitter=0.004,
    )

    # End (+X): broken/splintered face + 5 jagged wood splinters reaching x = +3.00 m
    end_center = (x_break - 0.14, radius, 0.0)
    broken_specs = [
        (0.89, TREE_PALETTE["bark_dark"]),
        (0.72, TREE_PALETTE["wood_cut"]),
        (0.54, TREE_PALETTE["wood_ring"]),
        (0.32, TREE_PALETTE["wood_splinter"]),
    ]
    add_ringed_cap(
        m,
        rings[-1],
        end_center,
        is_end=True,
        ring_specs=broken_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(1.0, 0.0, 0.0),
        wobble_amp=0.055,
        wobble_seed=7.7,
        height_jitter=0.07,
    )

    # 5 chunky splinter shards jutting from the snapped +X end to exact +3.00 m
    shard_tips_x = [3.00, 2.86, 2.95, 2.80, 2.90]
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.35
        rr = radius * (0.68 if k % 2 == 0 else 0.46)
        by = max(0.35, radius + rr * math.sin(ang))
        bz = -rr * math.cos(ang)
        bx = x_break - 0.22
        add_splinter_shard(
            m,
            (bx, by, bz),
            (shard_tips_x[k], by + 0.06 * math.sin(ang), bz * 0.94),
            radius_x=0.19 if k % 2 == 0 else 0.15,
            radius_z=0.14,
            color_bark=TREE_PALETTE["bark_dark"],
            color_wood=TREE_PALETTE["wood_cut"] if k % 2 == 0 else TREE_PALETTE["wood_splinter"],
            sides=5,
        )

    # Two short broken branch stubs & 3 moss pillows along the top of the fallen log
    stub_cfgs = [
        (-0.85, 0.58, 0.52, 0.24, 0.13),
        (0.95, -0.52, 0.44, 0.20, 0.11),
    ]
    for idx, (sx, z_sgn, slen, sr0, sr1) in enumerate(stub_cfgs):
        p0 = (sx, radius + 0.45, z_sgn * 0.42)
        p1 = (sx + 0.12, radius + 0.85, z_sgn * 0.68)
        p2 = (sx + 0.24, radius + 0.85 + slen * 0.65, z_sgn * (0.68 + slen * 0.42))
        add_swept_tube(
            m,
            [p0, p1, p2],
            [sr0, _lerp(sr0, sr1, 0.5), sr1],
            segments=8,
            band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"]],
            cap_start=True,
            cap_end=True,
            cap_end_color=TREE_PALETTE["wood_splinter"],
        )

    for k, mx in enumerate((-1.65, 0.05, 1.45)):
        add_moss_cushion(
            m,
            center=(mx, diam - 0.10, 0.10 * (1 if k % 2 == 0 else -1)),
            radii=(0.55, 0.16, 0.38),
            yaw=0.25 * k,
            segments=8,
            rings_lat=2,
            seed=70.0 + k * 4.1,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) log_section — Чурбак (~800 tris)
# ---------------------------------------------------------------------------

def make_log_section() -> MeshBuilder:
    """6) Cut giant log section: Ø2.00m, length 1.50m, growth rings on BOTH ends."""
    m = MeshBuilder("LogSection")
    diam = 2.00
    radius = diam * 0.5
    length = 1.494
    x0 = -length * 0.5
    x1 = length * 0.5
    seg = 16  # 8 bark ribs
    n_bands = 3

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        px = _lerp(x0, x1, t)
        ring: List[Vec3] = []
        for j in range(seg):
            theta = (2.0 * math.pi * j) / seg
            is_ridge = (j % 2 == 0)
            r = radius if is_ridge else radius * 0.94
            r += 0.015 * math.sin(math.pi * t) * math.cos(3.0 * theta + 0.5)
            z_off = -r * math.cos(theta)
            y_off = r * math.sin(theta)
            py = max(0.0, radius + y_off)
            if py < 0.03:
                py = 0.0
            ring.append((px, py, z_off))
        rings.append(ring)

    for b in range(n_bands):
        row: List[ColorRGB] = []
        for j in range(seg):
            theta = (2.0 * math.pi * (j + 0.5)) / seg
            sv = math.sin(theta)
            if sv > 0.65 and b in (1, 2) and j % 3 == 0:
                row.append(TREE_PALETTE["moss_main"])
            elif j % 2 == 0:
                row.append(TREE_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else TREE_PALETTE["bark_mid"])
            else:
                row.append(TREE_PALETTE["bark_dark"] if sv > -0.35 else TREE_PALETTE["bark_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # Concentric annual growth rings on BOTH cut ends (-X and +X)
    specs = make_growth_ring_specs(num_dark_rings=5, has_bark_rim=True)
    add_ringed_cap(
        m,
        rings[0],
        (x0, radius, 0.0),
        is_end=False,
        ring_specs=specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(-1.0, 0.0, 0.0),
        wobble_amp=0.028,
        wobble_seed=1.8,
        height_jitter=0.003,
    )
    add_ringed_cap(
        m,
        rings[-1],
        (x1, radius, 0.0),
        is_end=True,
        ring_specs=specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(1.0, 0.0, 0.0),
        wobble_amp=0.028,
        wobble_seed=2.1,
        height_jitter=0.003,
    )

    # Small moss pillow on the upper bark
    add_moss_cushion(
        m,
        center=(0.12, diam - 0.09, 0.14),
        radii=(0.30, 0.10, 0.22),
        yaw=0.4,
        segments=6,
        rings_lat=2,
        seed=82.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 7) root_arch — Корневая арка (~2200 tris)
# ---------------------------------------------------------------------------

def _arch_spine(
    t: float,
    half_span: float,
    apex_y: float,
    z_off: float,
    helix_amp: float,
    helix_freq: float,
    helix_phase: float,
) -> Vec3:
    """Arch curve spanning from left foot (t=0) over crown (t=0.5) to right foot (t=1).

    Passage clears width 3.00 m (x in [-1.50, +1.50]) and height 4.00 m (y = 4.00 at apex).
    """
    # Angle phi from pi (left) to 0 (right)
    phi = math.pi * (1.0 - t)
    # Slight flare outward at the ground feet for grounded ancient stability
    foot_flare = 0.45 * ((2.0 * abs(t - 0.5)) ** 4.0)
    cx = (half_span + foot_flare) * math.cos(phi)
    # Arch height curve (slightly pointed gothic/elven silhouette)
    cy = apex_y * (math.sin(phi) ** 0.86)

    # Helical intertwining offset around the arch spine (fades at ground feet)
    env = math.sin(math.pi * t)
    theta = helix_freq * math.pi * t + helix_phase
    # Outward normal in XY plane
    nx = math.cos(phi)
    ny = math.sin(phi)
    # Bias helix outward (+0.15) so intertwined roots never encroach on clear passage
    r_shift = helix_amp * env * (math.cos(theta) + 0.35)
    z_shift = z_off + helix_amp * env * math.sin(theta)

    px = cx + nx * r_shift
    py = max(0.0, cy + ny * r_shift)
    return (px, py, z_shift)


def make_root_arch() -> MeshBuilder:
    """7) Intertwined root arch: clear passage 3.00m wide x 4.00m high, roots Ø0.20-0.60m."""
    m = MeshBuilder("RootArch")

    # Passage requirement: clear width >= 3.00 m (|x| >= 1.50), clear height >= 4.00 m.
    # Primary arch centerlines sit at half_span = 1.88 m, apex_y = 4.62 m with root radius <= 0.30 m,
    # guaranteeing clear width ~3.10-3.25 m and clear height ~4.08-4.15 m!
    # (half_span, apex_y, z_off, helix_amp, helix_freq, helix_phase, r_foot, r_crown, stations, segs)
    root_strands = [
        # 2 thick primary braided roots (Ø0.46 - 0.60 m -> radius 0.23 - 0.30 m)
        (1.88, 4.62, 0.00, 0.24, 2.5, 0.0, 0.30, 0.24, 19, 10),
        (1.92, 4.68, 0.00, 0.24, 2.5, math.pi, 0.29, 0.23, 19, 10),
        # 2 medium intertwining companion roots (Ø0.30 - 0.44 m -> radius 0.15 - 0.22 m)
        (2.02, 4.82, 0.24, 0.32, 3.5, 0.8, 0.22, 0.16, 17, 8),
        (2.02, 4.82, -0.24, 0.32, 3.5, 3.9, 0.21, 0.15, 17, 8),
        # 2 thinner spiraling tendrils (Ø0.20 - 0.30 m -> radius 0.10 - 0.15 m)
        (2.14, 4.98, 0.12, 0.38, 4.5, 2.1, 0.15, 0.10, 17, 6),
        (2.14, 4.98, -0.12, 0.38, 4.5, 5.2, 0.14, 0.10, 17, 6),
    ]

    for idx, (hs, ay, zo, hamp, hfreq, hph, rf, rc, n_st, seg) in enumerate(root_strands):
        pts: List[Vec3] = []
        rads: List[float] = []
        for i in range(n_st):
            t = i / (n_st - 1)
            pt = _arch_spine(t, hs, ay, zo, hamp, hfreq, hph)
            if i == 0 or i == n_st - 1:
                pt = (pt[0], 0.0, pt[2])
            pts.append(pt)
            # Thicker at ground feet, slightly slimmer at crown
            r = _lerp(rf, rc, math.sin(math.pi * t) ** 0.7)
            rads.append(r)

        cols = [
            bark_rib_band_colors(seg, idx * 3 + b)
            for b in range(n_st - 1)
        ]
        add_swept_tube(
            m,
            pts,
            rads,
            segments=seg,
            per_segment_colors=cols,
            cap_start=True,
            cap_end=True,
            cap_start_color=TREE_PALETTE["bark_deep"],
            cap_end_color=TREE_PALETTE["bark_deep"],
            rib_depth=0.05 if seg >= 8 else 0.0,
            clamp_min_y=0.0,
        )

    # 4 ground-gripping buttress anchor roots (2 on left pillar, 2 on right pillar)
    for side in (-1.0, 1.0):
        for k, z_dir in enumerate((-0.78, 0.78)):
            p0 = (side * 1.92, 1.55, z_dir * 0.22)
            p1 = (side * 2.32, 0.75, z_dir * 0.65)
            p2 = (side * 2.72, 0.24, z_dir * 1.15)
            p3 = (side * 3.05, 0.08, z_dir * 1.48)
            add_swept_tube(
                m,
                [p0, p1, p2, p3],
                [0.24, 0.21, 0.16, 0.10],
                segments=8,
                band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"], TREE_PALETTE["bark_light"]],
                cap_start=True,
                cap_end=True,
                cap_start_color=TREE_PALETTE["bark_deep"],
                cap_end_color=TREE_PALETTE["bark_dark"],
                clamp_min_y=0.0,
            )

    # Moss cushions draped on the crown, shoulders, and root feet
    moss_spots = [
        ((-0.62, 4.86, 0.18), (0.48, 0.18, 0.36), 0.2),
        ((0.42, 4.96, -0.15), (0.52, 0.20, 0.38), -0.3),
        ((-1.55, 3.65, 0.26), (0.34, 0.16, 0.26), 0.6),
        ((1.58, 3.55, -0.24), (0.34, 0.16, 0.26), -0.5),
        ((-2.30, 0.22, 0.35), (0.42, 0.20, 0.34), 0.5),
        ((2.32, 0.22, -0.32), (0.44, 0.20, 0.34), -0.4),
    ]
    for idx, (pos, rads, yaw) in enumerate(moss_spots):
        add_moss_cushion(
            m,
            center=pos,
            radii=rads,
            yaw=yaw,
            segments=8,
            rings_lat=2,
            seed=90.0 + idx * 3.7,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 8) branch_small — Сук (~400 tris)
# ---------------------------------------------------------------------------

def make_branch_small() -> MeshBuilder:
    """8) Fallen/cut branch: Ø0.40m, length 3.00m, slightly curved, 2 offshoots, ringed cut end."""
    m = MeshBuilder("BranchSmall")
    r_base = 0.20  # Ø0.40 m
    length = 2.97
    seg = 10
    n_st = 7

    # Slightly curved natural branch along X (from -1.50 to +1.50)
    p0 = (-length * 0.5, r_base, 0.0)
    p1 = (-length * 0.15, r_base + 0.12, 0.14)
    p2 = (length * 0.22, r_base + 0.05, -0.10)
    p3 = (length * 0.5, r_base + 0.18, 0.06)

    pts = [_cubic_bezier(p0, p1, p2, p3, i / (n_st - 1)) for i in range(n_st)]
    rads = [_lerp(r_base, 0.055, (i / (n_st - 1)) ** 0.85) for i in range(n_st)]

    b_cols = [bark_rib_band_colors(seg, b) for b in range(n_st - 1)]
    rings = add_swept_tube(
        m,
        pts,
        rads,
        segments=seg,
        per_segment_colors=b_cols,
        cap_start=False,
        cap_end=True,
        cap_end_color=TREE_PALETTE["wood_splinter"],
        rib_depth=0.05,
        clamp_min_y=0.0,
    )

    # Ringed cut butt end at p0 (3 dark growth rings on light cut wood)
    start_dir = v_norm(v_sub(pts[0], pts[1]))
    specs = make_growth_ring_specs(num_dark_rings=3, has_bark_rim=True)
    add_ringed_cap(
        m,
        rings[0],
        pts[0],
        is_end=False,
        ring_specs=specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=start_dir,
        wobble_amp=0.03,
        wobble_seed=3.1,
    )

    # 2 offshoots branching naturally off the main limb
    offshoots = [
        # (station_idx, tip_offset, r_start, r_end)
        (2, (0.68, 0.34, 0.58), 0.105, 0.032),
        (4, (0.58, 0.26, -0.46), 0.082, 0.026),
    ]
    for idx, (st_i, d_off, sr0, sr1) in enumerate(offshoots):
        bp = pts[st_i]
        sp0 = bp
        sp1 = (bp[0] + d_off[0] * 0.45, bp[1] + d_off[1] * 0.42, bp[2] + d_off[2] * 0.48)
        sp2 = (bp[0] + d_off[0] * 0.80, bp[1] + d_off[1] * 0.82, bp[2] + d_off[2] * 0.82)
        sp3 = (bp[0] + d_off[0], bp[1] + d_off[1], bp[2] + d_off[2])
        add_swept_tube(
            m,
            [sp0, sp1, sp2, sp3],
            [sr0, _lerp(sr0, sr1, 0.4), _lerp(sr0, sr1, 0.75), sr1],
            segments=6,
            band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"], TREE_PALETTE["bark_light"]],
            cap_start=True,
            cap_end=True,
            cap_end_color=TREE_PALETTE["wood_splinter"],
            clamp_min_y=0.0,
        )

    # Small moss tuft near the crook of the first offshoot
    crook = pts[2]
    add_moss_cushion(
        m,
        center=(crook[0] - 0.10, crook[1] + rads[2] * 0.78, crook[2] + 0.02),
        radii=(0.18, 0.07, 0.13),
        yaw=0.3,
        segments=6,
        rings_lat=2,
        seed=110.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Mesh Validation Suite (watertightness, signed volume, docking, grounding)
# ---------------------------------------------------------------------------

def validate_mesh(name: str, m: MeshBuilder) -> Dict[str, float | int | bool]:
    """Run strict geometric quality checks on a flat-shaded MeshBuilder."""
    tris = m.triangle_count
    pos = m.positions
    norms = m.normals
    idx = m.indices

    signed_vol = 0.0
    min_area = float("inf")
    zero_area_tris = 0
    bad_normal_tris = 0

    # Weld vertices by 1e-5 m for topological half-edge & watertightness checks
    def key(v: Vec3) -> Tuple[int, int, int]:
        return (round(v[0] * 100000), round(v[1] * 100000), round(v[2] * 100000))

    directed_edges: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)

    for t in range(tris):
        i0, i1, i2 = idx[3 * t], idx[3 * t + 1], idx[3 * t + 2]
        v0, v1, v2 = pos[i0], pos[i1], pos[i2]
        e1 = v_sub(v1, v0)
        e2 = v_sub(v2, v0)
        cr = v_cross(e1, e2)
        area = 0.5 * v_len(cr)
        min_area = min(min_area, area)
        if area < 1e-8:
            zero_area_tris += 1
        else:
            fn = v_norm(cr)
            if v_dot(fn, norms[i0]) < 0.999:
                bad_normal_tris += 1

        # Signed tetrahedron volume contribution
        signed_vol += v_dot(v0, v_cross(v1, v2)) / 6.0

        k0, k1, k2 = key(v0), key(v1), key(v2)
        directed_edges[(k0, k1)] += 1
        directed_edges[(k1, k2)] += 1
        directed_edges[(k2, k0)] += 1

    boundary_edges = 0
    duplicate_dir_edges = 0
    for (a, b), cnt in directed_edges.items():
        if cnt > 1:
            duplicate_dir_edges += cnt - 1
        opp = directed_edges.get((b, a), 0)
        if cnt != opp:
            boundary_edges += abs(cnt - opp)

    bmin, bmax = m.bounds()
    dims = m.dimensions()

    ok = (
        signed_vol > 0.0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and abs(bmin[1]) < 1e-5
        and 300 <= tris <= 2500
    )

    return {
        "name": name,
        "tris": tris,
        "signed_vol": signed_vol,
        "min_area": min_area,
        "zero_area_tris": zero_area_tris,
        "bad_normal_tris": bad_normal_tris,
        "boundary_edges": boundary_edges,
        "duplicate_dir_edges": duplicate_dir_edges,
        "min_y": bmin[1],
        "max_y": bmax[1],
        "dims": dims,
        "ok": ok,
    }


def verify_trunk_docking(
    base_m: MeshBuilder,
    mid_m: MeshBuilder,
    top_m: MeshBuilder,
) -> Tuple[float, float]:
    """Verify exact vertex-for-vertex docking between base<->mid and mid<->top."""

    def ring_pts_at_y(mesh: MeshBuilder, y_target: float, r_min: float = 0.5) -> List[Vec3]:
        seen = {}
        for x, y, z in mesh.positions:
            if abs(y - y_target) < 1e-4 and math.hypot(x, z) > r_min:
                k = (round(x, 5), round(y, 5), round(z, 5))
                seen[k] = (x, y, z)
        return sorted(seen.values(), key=lambda p: math.atan2(p[2], p[0]))

    def max_ring_error(r_a: List[Vec3], r_b: List[Vec3]) -> float:
        if len(r_a) != len(r_b) or len(r_a) != TRUNK_SEGMENTS:
            raise AssertionError(
                f"Joint ring vertex count mismatch: {len(r_a)} vs {len(r_b)} (expected {TRUNK_SEGMENTS})"
            )
        err = 0.0
        for a, b in zip(r_a, r_b):
            d = math.hypot(a[0] - b[0], a[2] - b[2])
            err = max(err, d)
        return err

    err_bm = max_ring_error(ring_pts_at_y(base_m, 8.0), ring_pts_at_y(mid_m, 0.0))
    err_mt = max_ring_error(ring_pts_at_y(mid_m, 8.0), ring_pts_at_y(top_m, 0.0))
    return err_bm, err_mt


def verify_arch_passage(arch_m: MeshBuilder) -> Tuple[float, float]:
    """Measure clear inner passage width (at y in [0.2, 2.5]) and clear apex height (at |x| < 0.5)."""
    min_abs_x = float("inf")
    min_apex_y = float("inf")
    for x, y, z in arch_m.positions:
        if 0.25 <= y <= 2.20:
            min_abs_x = min(min_abs_x, abs(x))
        if abs(x) <= 0.45 and y > 1.0:
            min_apex_y = min(min_apex_y, y)
    return 2.0 * min_abs_x, min_apex_y


# ---------------------------------------------------------------------------
# Generator Registry & CLI
# ---------------------------------------------------------------------------

TREE_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = {
    "trunk_base": make_trunk_base,
    "trunk_mid": make_trunk_mid,
    "trunk_top": make_trunk_top,
    "tree_stump": make_tree_stump,
    "fallen_log": make_fallen_log,
    "log_section": make_log_section,
    "root_arch": make_root_arch,
    "branch_small": make_branch_small,
}


def build_and_save(tree_type: str, out_path: Path) -> Tuple[MeshBuilder, int]:
    mesh = TREE_GENERATORS[tree_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, len(glb_bytes)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 8 low-poly giant fantasy tree .glb models with COLOR_0."
    )
    parser.add_argument(
        "--type",
        choices=list(TREE_GENERATORS.keys()),
        help="Single tree model type to generate.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 8 giant tree models into props/tree/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/tree/ next to tools/).",
    )
    args = parser.parse_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "tree"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(TREE_GENERATORS.keys()) if args.all else [args.type]
    built: Dict[str, MeshBuilder] = {}
    all_ok = True

    print(
        f"{'Модель':<14} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'Объём':>8} {'minY':>7} {'Дыр':>4} {'Выв.':>4} {'OK':>3}"
    )
    print("-" * 76)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, size_b = build_and_save(name, out_file)
        built[name] = mesh
        report = validate_mesh(name, mesh)
        dx, dy, dz = report["dims"]  # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ok_flag = "OK" if report["ok"] else "FAIL"
        if not report["ok"]:
            all_ok = False
        print(
            f"{name:<14} {report['tris']:>6} {dims_s:<22} "
            f"{report['signed_vol']:>8.2f} {report['min_y']:>7.4f} "
            f"{report['boundary_edges']:>4} {report['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    if {"trunk_base", "trunk_mid", "trunk_top"}.issubset(built.keys()):
        err_bm, err_mt = verify_trunk_docking(
            built["trunk_base"], built["trunk_mid"], built["trunk_top"]
        )
        print(
            f"\nDocking check: base<->mid max err = {err_bm:.6f} m, "
            f"mid<->top max err = {err_mt:.6f} m"
        )
        if err_bm > 1e-5 or err_mt > 1e-5:
            all_ok = False

    if "root_arch" in built:
        clear_w, clear_h = verify_arch_passage(built["root_arch"])
        print(f"Arch passage check: clear width = {clear_w:.2f} m, clear height = {clear_h:.2f} m")
        if clear_w < 2.95 or clear_h < 3.95:
            all_ok = False

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
