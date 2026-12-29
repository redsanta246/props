#!/usr/bin/env python3
"""Procedural low-poly giant-tree clicker tools generator (Batch B1).

Generates 6 watertight, flat-shaded .glb tool models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, blade/bar facing +Z, and origin (0, 0, 0)
at the GRIP POINT (middle of the primary handle) for direct Roblox hand attachment:

  1) axe_stone    — Каменный топор (~700 tris)
  2) axe_iron     — Железный топор (~800 tris)
  3) axe_rune     — Рунный топор (~1000 tris)
  4) axe_double   — Двуручный топор (~1100 tris)
  5) chainsaw     — Бензопила (~1200 tris)
  6) chainsaw_pro — Бензопила про (~1400 tris)

Reuses MeshBuilder, glTF 2.0 binary exporter, and vector helpers from make_prop.py.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict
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
# Tool Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Requested base tones:
#   Handle: #8A6239 | Stone: #7C7A73 | Iron: #6E7681 | Gold/Runes: #D9A441
#   Bright accents: Orange #E8833A | Turquoise #3AA6A0
# ---------------------------------------------------------------------------

TOOL_PALETTE: Dict[str, ColorRGB] = {
    # Wood / handle
    "handle_main": hex_to_linear("#8A6239"),
    "handle_light": hex_to_linear("#9E7347"),
    "handle_dark": hex_to_linear("#6C4B2A"),
    "handle_deep": hex_to_linear("#4E351D"),
    # Leather / cord binding
    "wrap_main": hex_to_linear("#5B3A21"),
    "wrap_light": hex_to_linear("#734C2C"),
    "wrap_dark": hex_to_linear("#3F2715"),
    # Stone
    "stone_main": hex_to_linear("#7C7A73"),
    "stone_light": hex_to_linear("#96938B"),
    "stone_dark": hex_to_linear("#5F5E58"),
    "stone_edge": hex_to_linear("#B2AFA6"),
    # Iron & steel
    "iron_main": hex_to_linear("#6E7681"),
    "iron_light": hex_to_linear("#8B94A0"),
    "iron_dark": hex_to_linear("#4B525C"),
    "iron_deep": hex_to_linear("#32373F"),
    "steel_edge": hex_to_linear("#C4CCD6"),
    # Gold & runes
    "gold_main": hex_to_linear("#D9A441"),
    "gold_light": hex_to_linear("#F0C15A"),
    "gold_dark": hex_to_linear("#A87B28"),
    # Bright silhouette accents
    "orange_main": hex_to_linear("#E8833A"),
    "orange_light": hex_to_linear("#F79A54"),
    "orange_dark": hex_to_linear("#BD6223"),
    "turq_main": hex_to_linear("#3AA6A0"),
    "turq_light": hex_to_linear("#59CCC5"),
    "turq_dark": hex_to_linear("#267A75"),
    # Bright glowing edge / rune emission look (vivid vertex color)
    "rune_glow": hex_to_linear("#6EFFF7"),
    "rune_glow_mid": hex_to_linear("#48E0D8"),
    # Rubber grip & dark hardware
    "grip_dark": hex_to_linear("#2A2E35"),
    "grip_mid": hex_to_linear("#3C424C"),
    "chain_tooth": hex_to_linear("#D8DFE8"),
}

# Grip point is ALWAYS the model origin (0, 0, 0) for Roblox hand attachment
GRIP_ORIGIN: Vec3 = (0.0, 0.0, 0.0)


# ---------------------------------------------------------------------------
# Deterministic Noise & Math Helpers
# ---------------------------------------------------------------------------

def _hash(i: float, seed: float = 0.0) -> float:
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _compute_frames(points: Sequence[Vec3], closed: bool = False) -> List[Tuple[Vec3, Vec3, Vec3]]:
    """Compute rotation-minimizing right-handed frames (U, V, T) along a 3D polyline."""
    n = len(points)
    tangents: List[Vec3] = []
    for i in range(n):
        if closed:
            t = v_sub(points[(i + 1) % n], points[(i - 1) % n])
        elif i == 0:
            t = v_sub(points[1], points[0])
        elif i == n - 1:
            t = v_sub(points[-1], points[-2])
        else:
            t = v_sub(points[i + 1], points[i - 1])
        tangents.append(v_norm(t))

    t0 = tangents[0]
    ref = (0.0, 1.0, 0.0) if abs(t0[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, t0))
    v = v_norm(v_cross(t0, u))  # U x V = +T

    frames: List[Tuple[Vec3, Vec3, Vec3]] = [(u, v, t0)]
    for i in range(1, n):
        ti = tangents[i]
        u_proj = v_sub(u, v_scale(ti, v_dot(u, ti)))
        if v_len(u_proj) < 1e-6:
            ref2 = (0.0, 1.0, 0.0) if abs(ti[1]) < 0.9 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(ref2, ti))
        else:
            u = v_norm(u_proj)
        v = v_norm(v_cross(ti, u))
        frames.append((u, v, ti))
    return frames


# ---------------------------------------------------------------------------
# Watertight Primitives for Tools
# ---------------------------------------------------------------------------

def add_tube(
    m: MeshBuilder,
    points: Sequence[Vec3],
    radii: Sequence[Tuple[float, float]],
    segments: int,
    band_colors: Sequence[ColorRGB],
    per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
    cap_start: bool = True,
    cap_end: bool = True,
    cap_start_color: ColorRGB | None = None,
    cap_end_color: ColorRGB | None = None,
    closed: bool = False,
) -> List[List[Vec3]]:
    """Build a watertight open-capped or closed-loop swept oval tube."""
    n = len(points)
    frames = _compute_frames(points, closed=closed)

    if closed:
        # Twist compensation so the closing seam aligns cleanly without pinching
        u0, v0, t0 = frames[0]
        u_last, _, _ = frames[-1]
        u_back = v_sub(u_last, v_scale(t0, v_dot(u_last, t0)))
        if v_len(u_back) > 1e-6:
            u_back = v_norm(u_back)
            twist_err = math.atan2(v_dot(u_back, v0), v_dot(u_back, u0))
        else:
            twist_err = 0.0
    else:
        twist_err = 0.0

    rings: List[List[Vec3]] = []
    for i in range(n):
        p = points[i]
        ru, rv = radii[i]
        u, v, _ = frames[i]
        ang_corr = -twist_err * (i / max(1, n)) if closed else 0.0
        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments + ang_corr
            pt = v_add(p, v_add(v_scale(u, ru * math.cos(theta)), v_scale(v, rv * math.sin(theta))))
            ring.append(pt)
        rings.append(ring)

    if closed:
        for b in range(n):
            r0 = rings[b]
            r1 = rings[(b + 1) % n]
            default_col = band_colors[b % len(band_colors)]
            for j in range(segments):
                jn = (j + 1) % segments
                col = (
                    per_segment_colors[b][j % len(per_segment_colors[b])]
                    if per_segment_colors is not None
                    else default_col
                )
                m.add_quad(r0[j], r0[jn], r1[jn], r1[j], col)
    else:
        m.add_loft_rings(
            rings,
            band_colors,
            cap_start=cap_start,
            cap_end=cap_end,
            cap_start_color=cap_start_color,
            cap_end_color=cap_end_color,
            per_segment_colors=per_segment_colors,
        )
    return rings


def add_vertical_handle(
    m: MeshBuilder,
    length: float,
    rx_fn: Callable[[float], float],
    rz_fn: Callable[[float], float],
    z_curve_fn: Callable[[float], float],
    color_fn: Callable[[int, int], ColorRGB],
    stations: int = 12,
    segments: int = 10,
    cap_bottom_color: ColorRGB | None = None,
    cap_top_color: ColorRGB | None = None,
) -> None:
    """Build an ergonomic vertical wooden handle centered at y = 0 (range [-L/2, +L/2]).

    Rings are constructed directly in world X-Z planes (CCW when viewed from +Y)
    so the exact handle length along Y is preserved and grip center sits at (0, 0, 0).
    """
    rings: List[List[Vec3]] = []
    for i in range(stations):
        t = i / (stations - 1)
        y = (t - 0.5) * length
        rx = rx_fn(t)
        rz = rz_fn(t)
        zc = z_curve_fn(t)
        ring: List[Vec3] = []
        for j in range(segments):
            theta = -(2.0 * math.pi * j) / segments
            x = rx * math.cos(theta)
            z = zc + rz * math.sin(theta)
            ring.append((x, y, z))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(stations - 1):
        per_seg.append([color_fn(b, j) for j in range(segments)])

    m.add_loft_rings(
        rings,
        [TOOL_PALETTE["handle_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=cap_bottom_color or TOOL_PALETTE["handle_deep"],
        cap_end_color=cap_top_color or TOOL_PALETTE["handle_dark"],
        per_segment_colors=per_seg,
    )


def add_collar_ring_y(
    m: MeshBuilder,
    center: Vec3,
    rx_inner: float,
    rz_inner: float,
    thick: float,
    height: float,
    segments: int,
    color_outer: ColorRGB,
    color_trim: ColorRGB,
    tilt_x: float = 0.0,
) -> None:
    """Add a closed, bevelled metal or leather binding ring around a vertical shaft."""
    cx, cy, cz = center
    hh = height * 0.5
    # 4-station profile from bottom bevel -> outer wall -> top bevel (closed via top/bottom caps)
    # Using a solid wrapped band with recessed inner edge ensures watertightness
    profile = [
        (rx_inner, rz_inner, -hh),
        (rx_inner + thick, rz_inner + thick, -hh * 0.65),
        (rx_inner + thick, rz_inner + thick, hh * 0.65),
        (rx_inner, rz_inner, hh),
    ]
    rings: List[List[Vec3]] = []
    for rx, rz, dy in profile:
        ring: List[Vec3] = []
        for j in range(segments):
            theta = -(2.0 * math.pi * j) / segments
            pt = (cx + rx * math.cos(theta), cy + dy, cz + rz * math.sin(theta))
            if abs(tilt_x) > 1e-6:
                pt = rot_x(pt, tilt_x, center)
            ring.append(pt)
        rings.append(ring)

    m.add_loft_rings(
        rings,
        [color_trim, color_outer, color_trim],
        cap_start=True,
        cap_end=True,
        cap_start_color=color_trim,
        cap_end_color=color_trim,
    )


def add_blade_loft(
    m: MeshBuilder,
    stations: Sequence[Dict[str, float]],
    n_cheek_rows: int,
    color_fn: Callable[[int, int, str], ColorRGB],
    carve_fn: Callable[[int, int, float], Tuple[float, bool]] | None = None,
    direction: float = 1.0,
    z_origin: float = 0.0,
    y_origin: float = 0.0,
) -> None:
    """Build a watertight axe blade lofted along +Z (direction=+1) or -Z (direction=-1).

    Each station dict defines:
      - z_off: distance along `direction` from `z_origin`
      - y_bot, y_top: vertical span of the blade at this station
      - half_x: cheek half-thickness in X (strictly > 0.001 even at edge)
      - z_curve: forward bow of the blade middle relative to top/bottom tips
      - cheek_bulge: optional mid-height convexity multiplier (default 1.0)
      - jitter: optional stone chipping amplitude (default 0.0)
      - seed: deterministic noise seed (default 0.0)

    Ring vertex order (CCW when looking back along -direction so loft side normals point OUTWARD):
      For direction = +1 (lofting toward +Z), ring is CCW when viewed from +Z:
        0: bottom ridge (0, y_bot)
        1 .. n_cheek_rows-1: +X cheek ascending from bottom to top
        n_cheek_rows: top ridge (0, y_top)
        n_cheek_rows+1 .. 2*n_cheek_rows-1: -X cheek descending from top to bottom
      Check CCW from +Z: bottom (0,-1) -> right (+1,0) -> top (0,+1) -> left (-1,0).
      Cross((+1,+1,0), (0,+2,0)) = (0,0,+2) -> +Z! Exact match with add_loft_rings!
      For direction = -1 (lofting toward -Z), mirror Z and reverse ring order so
      CCW viewed from -Z produces outward normals!
    """
    n_st = len(stations)
    seg = 2 * n_cheek_rows
    rings: List[List[Vec3]] = []
    carve_grid: List[List[bool]] = []

    for si, st in enumerate(stations):
        z_base = st["z_off"]
        y_bot = st["y_bot"]
        y_top = st["y_top"]
        hx = st["half_x"]
        z_curve = st.get("z_curve", 0.0)
        bulge = st.get("cheek_bulge", 1.0)
        jitter = st.get("jitter", 0.0)
        seed = st.get("seed", 0.0)

        ring: List[Vec3] = []
        carved_flags: List[bool] = []

        for j in range(seg):
            if j == 0:
                u_y = 0.0
                side = 0.0
            elif j < n_cheek_rows:
                u_y = j / n_cheek_rows
                side = 1.0
            elif j == n_cheek_rows:
                u_y = 1.0
                side = 0.0
            else:
                u_y = (seg - j) / n_cheek_rows
                side = -1.0

            # Smooth vertical position & curved cutting-edge profile
            y = y_origin + _lerp(y_bot, y_top, u_y)
            arch = math.sin(math.pi * u_y)
            z_local = z_base + z_curve * arch

            # Cross-section thickness along cheek
            if side == 0.0:
                x = 0.0
            else:
                # Slight bevel rounding near top & bottom edges of blade
                edge_prof = math.sin(math.pi * u_y) ** 0.35
                x_mag = hx * (0.55 + 0.45 * edge_prof) * (1.0 + (bulge - 1.0) * arch)
                x = side * max(0.0015, x_mag)

            is_carved = False
            if carve_fn is not None and side != 0.0:
                # Row index on cheek: 1 .. n_cheek_rows-1
                row_idx = j if side > 0 else (seg - j)
                dx_carve, is_carved = carve_fn(si, row_idx, side)
                if dx_carve != 0.0:
                    new_mag = max(0.0035, abs(x) + dx_carve)
                    x = side * new_mag

            if jitter > 0.0:
                y += jitter * 0.45 * _hash(si * 13.7 + j * 3.1, seed)
                z_local += jitter * 0.65 * _hash(si * 7.3 + j * 5.9, seed + 2.0)
                if side != 0.0:
                    x_mag = max(0.002, abs(x) + jitter * 0.45 * _hash(si * 5.1 + j * 7.7, seed + 4.0))
                    x = side * x_mag

            z = z_origin + direction * z_local
            ring.append((x, y, z))
            carved_flags.append(is_carved)

        if direction < 0.0:
            ring.reverse()
            carved_flags.reverse()

        rings.append(ring)
        carve_grid.append(carved_flags)

    per_seg: List[List[ColorRGB]] = []
    for b in range(n_st - 1):
        row_cols: List[ColorRGB] = []
        for j in range(seg):
            jn = (j + 1) % seg
            c_cnt = (
                int(carve_grid[b][j])
                + int(carve_grid[b][jn])
                + int(carve_grid[b + 1][j])
                + int(carve_grid[b + 1][jn])
            )
            if c_cnt >= 3:
                tag = "rune_floor"
            elif c_cnt >= 1:
                tag = "rune_wall"
            else:
                tag = "body"
            row_cols.append(color_fn(b, j, tag))
        per_seg.append(row_cols)

    start_col = color_fn(0, 0, "cap_start")
    end_col = color_fn(n_st - 1, 0, "cap_end")

    m.add_loft_rings(
        rings,
        [TOOL_PALETTE["iron_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=start_col,
        cap_end_color=end_col,
        per_segment_colors=per_seg,
    )


def add_rounded_bar_z(
    m: MeshBuilder,
    z_start: float,
    z_end: float,
    y_center: float,
    half_h: float,
    half_x: float,
    color_body: ColorRGB,
    color_edge: ColorRGB,
    color_nose: ColorRGB,
    x_center: float = 0.0,
) -> None:
    """Build a watertight chainsaw guide bar along +Z with a rounded sprocket nose."""
    bar_len = z_end - z_start
    nose_r = half_h * 0.92
    z_straight_end = z_end - nose_r

    # Stations along Z from mount root to rounded nose tip
    stations = [
        {"z_off": z_start, "y_bot": -half_h * 0.88, "y_top": half_h * 0.88, "half_x": half_x * 1.15},
        {"z_off": z_start + bar_len * 0.25, "y_bot": -half_h, "y_top": half_h, "half_x": half_x},
        {"z_off": z_start + bar_len * 0.65, "y_bot": -half_h * 0.96, "y_top": half_h * 0.96, "half_x": half_x},
        {"z_off": z_straight_end, "y_bot": -nose_r, "y_top": nose_r, "half_x": half_x * 0.95},
        {"z_off": z_straight_end + nose_r * 0.55, "y_bot": -nose_r * 0.82, "y_top": nose_r * 0.82, "half_x": half_x * 0.85},
        {"z_off": z_straight_end + nose_r * 0.88, "y_bot": -nose_r * 0.48, "y_top": nose_r * 0.48, "half_x": half_x * 0.68},
        {"z_off": z_end, "y_bot": -nose_r * 0.12, "y_top": nose_r * 0.12, "half_x": half_x * 0.38},
    ]

    # Shift X by building locally and translating? Cleaner: pass direct helper with x_center
    n_rows = 3
    seg = 2 * n_rows
    rings: List[List[Vec3]] = []
    for st in stations:
        z = st["z_off"]
        yb, yt = st["y_bot"], st["y_top"]
        hx = st["half_x"]
        ring: List[Vec3] = []
        for j in range(seg):
            if j == 0:
                u_y, side = 0.0, 0.0
            elif j < n_rows:
                u_y, side = j / n_rows, 1.0
            elif j == n_rows:
                u_y, side = 1.0, 0.0
            else:
                u_y, side = (seg - j) / n_rows, -1.0
            y = y_center + _lerp(yb, yt, u_y)
            x = x_center + side * hx * (0.85 if u_y in (0.0, 1.0) else 1.0)
            ring.append((x, y, z))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(len(stations) - 1):
        row: List[ColorRGB] = []
        for j in range(seg):
            if b >= len(stations) - 3:
                row.append(color_nose)
            elif j in (0, n_rows - 1, n_rows, seg - 1):
                row.append(color_edge)
            else:
                row.append(color_body)
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [color_body],
        cap_start=True,
        cap_end=True,
        cap_start_color=color_body,
        cap_end_color=color_nose,
        per_segment_colors=per_seg,
    )


def add_cylinder_x(
    m: MeshBuilder,
    x0: float,
    x1: float,
    yc: float,
    zc: float,
    r0: float,
    r1: float,
    segments: int,
    color: ColorRGB,
    cap_start_color: ColorRGB | None = None,
    cap_end_color: ColorRGB | None = None,
) -> None:
    """Add a closed horizontal cylinder along +X."""
    rings: List[List[Vec3]] = []
    for x, r in ((x0, r0), (x1, r1)):
        ring: List[Vec3] = []
        for j in range(segments):
            # CCW looking from +X: (y, z) = (cos, sin) -> e1=(0,-1,1), e2=(0,-2,0) -> (+X)
            theta = (2.0 * math.pi * j) / segments
            ring.append((x, yc + r * math.cos(theta), zc + r * math.sin(theta)))
        rings.append(ring)
    m.add_loft_rings(
        rings,
        [color],
        cap_start=True,
        cap_end=True,
        cap_start_color=cap_start_color or color,
        cap_end_color=cap_end_color or color,
    )


def add_prism_wedge(
    m: MeshBuilder,
    p_base0: Vec3,
    p_base1: Vec3,
    p_tip: Vec3,
    half_x: float,
    color: ColorRGB,
) -> None:
    """Add a watertight triangular prism extruded symmetrically along X."""
    # Vertices in (y, z) must be CCW when viewed from +X
    # Verify orientation of (p_base0, p_base1, p_tip) in YZ plane:
    e1 = v_sub(p_base1, p_base0)
    e2 = v_sub(p_tip, p_base0)
    nx = e1[1] * e2[2] - e1[2] * e2[1]
    pts = [p_base0, p_base1, p_tip] if nx >= 0 else [p_base0, p_tip, p_base1]

    r_neg = [(p[0] - half_x, p[1], p[2]) for p in pts]
    r_pos = [(p[0] + half_x, p[1], p[2]) for p in pts]
    m.add_loft_rings([r_neg, r_pos], [color], cap_start=True, cap_end=True)


# ---------------------------------------------------------------------------
# 1) axe_stone — Каменный топор (~700 tris)
# ---------------------------------------------------------------------------

def make_axe_stone() -> MeshBuilder:
    """1) Stone axe: 0.90 m handle, 0.35 m lashed stone blade, 3 geometry binding rings."""
    m = MeshBuilder("AxeStone")
    handle_len = 0.90

    # Organic knotted wooden shaft centered at y = 0 ([-0.45, +0.45])
    def rx_fn(t: float) -> float:
        base = _lerp(0.024, 0.030, t)
        if t < 0.09:
            base += 0.008 * (1.0 - t / 0.09)  # butt swell
        if t > 0.72:
            base += 0.007 * math.sin(math.pi * (t - 0.72) / 0.28)  # head socket bulge
        return base + 0.002 * math.sin(t * 17.0)

    def rz_fn(t: float) -> float:
        return rx_fn(t) * 1.18

    def z_curve(t: float) -> float:
        # Subtle organic bend, strictly 0 at grip t = 0.5
        s = t - 0.5
        return -0.022 * math.sin(math.pi * s) + 0.014 * (s * s) - 0.0035 * (0.0 if abs(s) < 1e-6 else 0.0)

    def h_col(b: int, j: int) -> ColorRGB:
        # Subtle warm orange cord marker band at grip & natural wood grain elsewhere
        if b == 4 or b == 5:
            return TOOL_PALETTE["handle_dark"] if j % 2 == 0 else TOOL_PALETTE["handle_main"]
        return TOOL_PALETTE["handle_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["handle_light"]

    add_vertical_handle(
        m,
        length=handle_len,
        rx_fn=rx_fn,
        rz_fn=rz_fn,
        z_curve_fn=lambda t: -0.020 * math.sin(math.pi * (t - 0.5)),
        color_fn=h_col,
        stations=10,
        segments=8,
        cap_bottom_color=TOOL_PALETTE["handle_deep"],
        cap_top_color=TOOL_PALETTE["handle_dark"],
    )

    # Bright orange leather grip wrap around the grip area (makes silhouette pop)
    add_collar_ring_y(
        m,
        center=(0.0, 0.0, 0.0),
        rx_inner=0.023,
        rz_inner=0.028,
        thick=0.007,
        height=0.115,
        segments=8,
        color_outer=TOOL_PALETTE["orange_main"],
        color_trim=TOOL_PALETTE["orange_dark"],
    )

    # Chipped flint/stone head (0.35 m total Z span: z = -0.08 to +0.27)
    y_head = 0.295
    stone_stations = [
        {"z_off": -0.075, "y_bot": -0.048, "y_top": 0.046, "half_x": 0.024, "z_curve": -0.008, "jitter": 0.006, "seed": 1.1},
        {"z_off": -0.018, "y_bot": -0.064, "y_top": 0.062, "half_x": 0.042, "z_curve": 0.000, "jitter": 0.008, "seed": 2.3},
        {"z_off": 0.065, "y_bot": -0.074, "y_top": 0.070, "half_x": 0.046, "z_curve": 0.008, "jitter": 0.009, "seed": 3.7},
        {"z_off": 0.155, "y_bot": -0.088, "y_top": 0.082, "half_x": 0.036, "z_curve": 0.015, "jitter": 0.009, "seed": 5.1},
        {"z_off": 0.218, "y_bot": -0.098, "y_top": 0.092, "half_x": 0.018, "z_curve": 0.018, "jitter": 0.006, "seed": 6.4},
        {"z_off": 0.246, "y_bot": -0.100, "y_top": 0.094, "half_x": 0.003, "z_curve": 0.016, "jitter": 0.003, "seed": 7.8},
    ]

    def stone_col(b: int, j: int, tag: str) -> ColorRGB:
        if tag == "cap_end" or b == len(stone_stations) - 2:
            return TOOL_PALETTE["stone_edge"] if j % 2 == 0 else TOOL_PALETTE["stone_light"]
        if b == 0 or tag == "cap_start":
            return TOOL_PALETTE["stone_dark"]
        h = _hash(b * 5.3 + j * 2.7, 9.1)
        if h > 0.35:
            return TOOL_PALETTE["stone_light"]
        if h < -0.35:
            return TOOL_PALETTE["stone_dark"]
        return TOOL_PALETTE["stone_main"]

    add_blade_loft(
        m,
        stations=stone_stations,
        n_cheek_rows=4,
        color_fn=stone_col,
        direction=1.0,
        z_origin=0.0,
        y_origin=y_head,
    )

    # Rough geometry lashing / binding: 3 sturdy wrapped cord rings + criss-cross head bindings
    z_head_shaft = -0.020 * math.sin(math.pi * (0.83 - 0.5))
    # 3 thick horizontal lashing coils around shaft right under & around the stone head
    coil_specs = [
        (y_head - 0.095, 0.032, 0.038, 0.012, 0.026, 0.06, TOOL_PALETTE["wrap_main"], TOOL_PALETTE["wrap_dark"]),
        (y_head - 0.065, 0.035, 0.042, 0.013, 0.026, -0.05, TOOL_PALETTE["orange_dark"], TOOL_PALETTE["wrap_main"]),
        (y_head + 0.088, 0.032, 0.038, 0.012, 0.024, 0.04, TOOL_PALETTE["wrap_light"], TOOL_PALETTE["wrap_dark"]),
    ]
    for cy, rxi, rzi, th, hh, tilt, co, ct in coil_specs:
        add_collar_ring_y(
            m,
            center=(0.0, cy, z_head_shaft),
            rx_inner=rxi,
            rz_inner=rzi,
            thick=th,
            height=hh,
            segments=8,
            color_outer=co,
            color_trim=ct,
            tilt_x=tilt,
        )

    # 2 diagonal cross-lashing rope loops gripping over the stone head shoulder & shaft
    for sign in (-1.0, 1.0):
        loop_pts: List[Vec3] = []
        n_loop = 8
        for k in range(n_loop):
            a = (2.0 * math.pi * k) / n_loop
            lx = 0.054 * math.cos(a)
            ly = y_head + 0.072 * math.sin(a)
            lz = z_head_shaft + 0.012 + sign * 0.062 * math.sin(a)
            loop_pts.append((lx, ly, lz))
        add_tube(
            m,
            points=loop_pts,
            radii=[(0.011, 0.011)] * n_loop,
            segments=5,
            band_colors=[TOOL_PALETTE["wrap_light"], TOOL_PALETTE["wrap_main"]],
            closed=True,
        )

    return m


# ---------------------------------------------------------------------------
# 2) axe_iron — Железный топор (~800 tris)
# ---------------------------------------------------------------------------

def make_axe_iron() -> MeshBuilder:
    """2) Iron axe: 1.00 m sculpted handle, 0.45 m forged bearded iron blade."""
    m = MeshBuilder("AxeIron")
    handle_len = 1.00

    # Classic ergonomic curved lumberjack axe handle (y in [-0.50, +0.50], grip at 0)
    def rx_fn(t: float) -> float:
        if t < 0.07:
            return _lerp(0.032, 0.024, t / 0.07)  # fawn-foot pommel flare
        if t > 0.80:
            return _lerp(0.024, 0.030, (t - 0.80) / 0.20)
        return 0.022 + 0.002 * math.sin(math.pi * t)

    def rz_fn(t: float) -> float:
        if t < 0.07:
            return _lerp(0.044, 0.032, t / 0.07)
        if t > 0.80:
            return _lerp(0.033, 0.040, (t - 0.80) / 0.20)
        return 0.031 + 0.003 * math.sin(math.pi * t)

    def z_curve(t: float) -> float:
        s = t - 0.5
        # Graceful S-curve: grip strictly at z = 0 when t = 0.5
        return -0.028 * math.sin(math.pi * s) - 0.012 * math.sin(2.0 * math.pi * s)

    def h_col(b: int, j: int) -> ColorRGB:
        if b in (5, 6):
            return TOOL_PALETTE["grip_mid"] if j % 2 == 0 else TOOL_PALETTE["grip_dark"]
        return TOOL_PALETTE["handle_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["handle_light"]

    add_vertical_handle(
        m,
        length=handle_len,
        rx_fn=rx_fn,
        rz_fn=rz_fn,
        z_curve_fn=z_curve,
        color_fn=h_col,
        stations=13,
        segments=10,
        cap_bottom_color=TOOL_PALETTE["handle_deep"],
        cap_top_color=TOOL_PALETTE["iron_dark"],
    )

    # Bright orange accent grip collar bands & forged iron pommel cap
    for gy, col_o, col_t, th, hh in (
        (-0.482, TOOL_PALETTE["iron_dark"], TOOL_PALETTE["iron_main"], 0.008, 0.034),
        (-0.09, TOOL_PALETTE["orange_main"], TOOL_PALETTE["orange_dark"], 0.006, 0.024),
        (0.09, TOOL_PALETTE["orange_main"], TOOL_PALETTE["orange_dark"], 0.006, 0.024),
    ):
        t_g = max(0.0, min(1.0, gy / handle_len + 0.5))
        add_collar_ring_y(
            m,
            center=(0.0, gy, z_curve(t_g)),
            rx_inner=rx_fn(t_g) - 0.001,
            rz_inner=rz_fn(t_g) - 0.001,
            thick=th,
            height=hh,
            segments=10,
            color_outer=col_o,
            color_trim=col_t,
        )

    # Protective iron overstrike collar just beneath the axe head
    y_head = 0.345
    z_top_shaft = z_curve(0.845)
    add_collar_ring_y(
        m,
        center=(0.0, y_head - 0.095, z_curve(0.75)),
        rx_inner=0.024,
        rz_inner=0.034,
        thick=0.011,
        height=0.055,
        segments=10,
        color_outer=TOOL_PALETTE["iron_dark"],
        color_trim=TOOL_PALETTE["iron_main"],
    )

    # Forged iron axe head (0.45 m Z span: poll at -0.10 to curved edge at +0.35)
    # Bearded shape: flares lower on bottom (-Y) and sweeps slightly upward (+Y)
    iron_stations = [
        {"z_off": -0.095, "y_bot": -0.052, "y_top": 0.052, "half_x": 0.034, "z_curve": -0.004},
        {"z_off": -0.048, "y_bot": -0.064, "y_top": 0.062, "half_x": 0.044, "z_curve": 0.000},
        {"z_off": 0.030, "y_bot": -0.066, "y_top": 0.064, "half_x": 0.042, "z_curve": 0.006},
        {"z_off": 0.115, "y_bot": -0.085, "y_top": 0.072, "half_x": 0.028, "z_curve": 0.016},
        {"z_off": 0.205, "y_bot": -0.125, "y_top": 0.092, "half_x": 0.022, "z_curve": 0.028},
        {"z_off": 0.272, "y_bot": -0.156, "y_top": 0.112, "half_x": 0.015, "z_curve": 0.035},
        {"z_off": 0.305, "y_bot": -0.168, "y_top": 0.120, "half_x": 0.0025, "z_curve": 0.036},
    ]

    def iron_col(b: int, j: int, tag: str) -> ColorRGB:
        if tag == "cap_end" or b == len(iron_stations) - 2:
            return TOOL_PALETTE["steel_edge"]
        if b == len(iron_stations) - 3:
            return TOOL_PALETTE["iron_light"]
        if b <= 1 or tag == "cap_start":
            return TOOL_PALETTE["iron_dark"]
        return TOOL_PALETTE["iron_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["iron_dark"]

    add_blade_loft(
        m,
        stations=iron_stations,
        n_cheek_rows=5,
        color_fn=iron_col,
        direction=1.0,
        z_origin=z_top_shaft,
        y_origin=y_head,
    )

    # Forged cheek reinforcing ribs + rivets on both sides (+X and -X)
    for sx in (-1.0, 1.0):
        m.add_box(
            (sx * 0.041, y_head, z_top_shaft - 0.015),
            (0.010, 0.105, 0.068),
            TOOL_PALETTE["iron_light"],
        )
        # Orange forged clan stripe inset on eye cheek
        m.add_box(
            (sx * 0.046, y_head, z_top_shaft - 0.015),
            (0.005, 0.022, 0.052),
            TOOL_PALETTE["orange_main"],
        )
        # Pair of steel rivets
        for ry in (-0.032, 0.032):
            m.add_box(
                (sx * 0.048, y_head + ry, z_top_shaft - 0.015),
                (0.008, 0.014, 0.014),
                TOOL_PALETTE["steel_edge"],
            )

    # Squared hammer poll cap at back (-Z)
    m.add_box(
        (0.0, y_head, z_top_shaft - 0.102),
        (0.072, 0.108, 0.024),
        TOOL_PALETTE["iron_light"],
    )

    return m


# ---------------------------------------------------------------------------
# 3) axe_rune — Рунный топор (~1000 tris)
# ---------------------------------------------------------------------------

def make_axe_rune() -> MeshBuilder:
    """3) Rune axe: 1.10 m handle, 0.50 m blade with geometry-carved runes & glowing edge."""
    m = MeshBuilder("AxeRune")
    handle_len = 1.10

    # Ornate fantasy axe shaft (y in [-0.55, +0.55], grip centered at 0)
    def rx_fn(t: float) -> float:
        if t < 0.08:
            return _lerp(0.036, 0.024, t / 0.08)
        if t > 0.85:
            return _lerp(0.026, 0.033, (t - 0.85) / 0.15)
        return 0.024 + 0.003 * math.sin(math.pi * t)

    def rz_fn(t: float) -> float:
        return rx_fn(t) * 1.24

    def z_curve(t: float) -> float:
        s = t - 0.5
        return -0.024 * math.sin(math.pi * s)

    def h_col(b: int, j: int) -> ColorRGB:
        if b in (5, 6):
            return TOOL_PALETTE["turq_dark"] if j % 2 == 0 else TOOL_PALETTE["grip_dark"]
        return TOOL_PALETTE["handle_dark"] if (b + j) % 2 == 0 else TOOL_PALETTE["handle_main"]

    add_vertical_handle(
        m,
        length=handle_len,
        rx_fn=rx_fn,
        rz_fn=rz_fn,
        z_curve_fn=z_curve,
        color_fn=h_col,
        stations=13,
        segments=10,
        cap_bottom_color=TOOL_PALETTE["gold_dark"],
        cap_top_color=TOOL_PALETTE["gold_main"],
    )

    # Gold pommel finial & grip guard rings (#D9A441) + glowing turquoise gem in pommel
    for gy, th, hh, col_o, col_t in (
        (-0.525, 0.012, 0.048, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (-0.115, 0.009, 0.026, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (0.115, 0.009, 0.026, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (0.245, 0.012, 0.038, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (0.515, 0.012, 0.042, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
    ):
        t_g = max(0.0, min(1.0, gy / handle_len + 0.5))
        add_collar_ring_y(
            m,
            center=(0.0, gy, z_curve(t_g)),
            rx_inner=rx_fn(t_g) - 0.001,
            rz_inner=rz_fn(t_g) - 0.001,
            thick=th,
            height=hh,
            segments=10,
            color_outer=col_o,
            color_trim=col_t,
        )

    # Glowing turquoise rune stone set at top finial
    z_top = z_curve(1.0)
    m.add_lathe_y(
        [(0.018, 0.545), (0.028, 0.575), (0.006, 0.610)],
        segments=6,
        band_colors=[TOOL_PALETTE["turq_main"], TOOL_PALETTE["rune_glow"]],
        center_xz=(0.0, z_top),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=TOOL_PALETTE["gold_dark"],
        cap_top_color=TOOL_PALETTE["rune_glow"],
    )

    # Broad fantasy rune axe blade (0.50 m Z span: counter-poll -0.12 to glowing edge +0.38)
    # 9 stations x 16-vert ring (8 cheek rows) -> clean structured mesh for GEOMETRY-CARVED runes!
    y_head = 0.375
    z_head = z_curve(0.84)
    rune_stations = [
        {"z_off": -0.115, "y_bot": -0.050, "y_top": 0.050, "half_x": 0.020, "z_curve": -0.012},
        {"z_off": -0.055, "y_bot": -0.072, "y_top": 0.072, "half_x": 0.044, "z_curve": 0.000},
        {"z_off": 0.025, "y_bot": -0.078, "y_top": 0.078, "half_x": 0.042, "z_curve": 0.008},
        {"z_off": 0.095, "y_bot": -0.105, "y_top": 0.100, "half_x": 0.036, "z_curve": 0.018},
        {"z_off": 0.160, "y_bot": -0.145, "y_top": 0.132, "half_x": 0.034, "z_curve": 0.028},
        {"z_off": 0.225, "y_bot": -0.180, "y_top": 0.162, "half_x": 0.030, "z_curve": 0.038},
        {"z_off": 0.285, "y_bot": -0.202, "y_top": 0.182, "half_x": 0.024, "z_curve": 0.044},
        {"z_off": 0.320, "y_bot": -0.214, "y_top": 0.194, "half_x": 0.014, "z_curve": 0.046},
        {"z_off": 0.340, "y_bot": -0.218, "y_top": 0.198, "half_x": 0.0025, "z_curve": 0.045},
    ]

    # Geometry-carved Nordic/fantasy rune glyph recessed directly into both blade cheeks!
    # Stations 3..6, cheek rows 1..7 -> carved bold diamond + central stem + angled rune arms
    CARVED_RUNE_NODES = {
        (3, 4),          # rear rune stem
        (4, 3), (4, 4), (4, 5),  # central carved rune bar
        (5, 2), (5, 4), (5, 6),  # branching rune forks (top, center, bottom)
        (6, 3), (6, 5),          # forward rune chevrons
    }

    def rune_carve(si: int, row: int, side: float) -> Tuple[float, bool]:
        if (si, row) in CARVED_RUNE_NODES:
            # Deep geometric recess carved inward into the cheek (-0.013 m)
            return (-0.013, True)
        return (0.0, False)

    def rune_col(b: int, j: int, tag: str) -> ColorRGB:
        # Glowing cutting edge bevel (last 2 bands)
        if tag == "cap_end" or b == len(rune_stations) - 2:
            return TOOL_PALETTE["rune_glow"]
        if b == len(rune_stations) - 3:
            return TOOL_PALETTE["rune_glow_mid"] if j % 2 == 0 else TOOL_PALETTE["turq_light"]
        # Carved rune recesses: glowing turquoise core + gold carved walls
        if tag == "rune_floor":
            return TOOL_PALETTE["rune_glow"]
        if tag == "rune_wall":
            return TOOL_PALETTE["gold_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["turq_main"]
        if b <= 1 or tag == "cap_start":
            return TOOL_PALETTE["gold_dark"] if j % 2 == 0 else TOOL_PALETTE["iron_deep"]
        return TOOL_PALETTE["iron_dark"] if (b + j) % 2 == 0 else TOOL_PALETTE["iron_main"]

    add_blade_loft(
        m,
        stations=rune_stations,
        n_cheek_rows=8,
        color_fn=rune_col,
        carve_fn=rune_carve,
        direction=1.0,
        z_origin=z_head,
        y_origin=y_head,
    )

    # Raised gold rune socket frame & counter-spike at back (-Z)
    for sx in (-1.0, 1.0):
        m.add_box(
            (sx * 0.044, y_head, z_head - 0.010),
            (0.010, 0.130, 0.072),
            TOOL_PALETTE["gold_main"],
        )
        m.add_box(
            (sx * 0.050, y_head, z_head - 0.010),
            (0.006, 0.068, 0.026),
            TOOL_PALETTE["rune_glow_mid"],
        )

    # Sharp rear rune counter-spike in -Z (keeps total blade Z span at ~0.50 m)
    add_prism_wedge(
        m,
        (0.0, y_head - 0.040, z_head - 0.102),
        (0.0, y_head + 0.040, z_head - 0.102),
        (0.0, y_head + 0.010, z_head - 0.145),
        half_x=0.015,
        color=TOOL_PALETTE["gold_light"],
    )

    return m


# ---------------------------------------------------------------------------
# 4) axe_double — Двуручный топор (~1100 tris)
# ---------------------------------------------------------------------------

def make_axe_double() -> MeshBuilder:
    """4) Double-bit two-handed axe: 1.60 m heavy shaft, twin symmetrical blades (+Z & -Z)."""
    m = MeshBuilder("AxeDouble")
    handle_len = 1.60

    # Long straight two-handed felling/battle shaft (y in [-0.80, +0.80], grip at 0)
    def rx_fn(t: float) -> float:
        if t < 0.05:
            return _lerp(0.038, 0.027, t / 0.05)
        if t > 0.88:
            return _lerp(0.028, 0.035, (t - 0.88) / 0.12)
        return 0.027 + 0.003 * math.sin(math.pi * t)

    def rz_fn(t: float) -> float:
        return rx_fn(t) * 1.18

    def h_col(b: int, j: int) -> ColorRGB:
        # Dual two-handed grip zones (center around y=0 and lower hand near y=-0.42)
        if b in (6, 7) or b in (2, 3):
            return TOOL_PALETTE["grip_dark"] if j % 2 == 0 else TOOL_PALETTE["orange_dark"]
        return TOOL_PALETTE["handle_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["handle_light"]

    add_vertical_handle(
        m,
        length=handle_len,
        rx_fn=rx_fn,
        rz_fn=rz_fn,
        z_curve_fn=lambda t: 0.0,
        color_fn=h_col,
        stations=13,
        segments=8,
        cap_bottom_color=TOOL_PALETTE["gold_dark"],
        cap_top_color=TOOL_PALETTE["gold_main"],
    )

    # Pommel cap, grip guard rings, head collar rings
    for gy, th, hh, co, ct in (
        (-0.775, 0.012, 0.048, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (-0.460, 0.008, 0.024, TOOL_PALETTE["orange_main"], TOOL_PALETTE["orange_dark"]),
        (-0.110, 0.009, 0.026, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (0.110, 0.009, 0.026, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
        (0.365, 0.014, 0.044, TOOL_PALETTE["iron_dark"], TOOL_PALETTE["gold_main"]),
        (0.755, 0.012, 0.042, TOOL_PALETTE["gold_main"], TOOL_PALETTE["gold_dark"]),
    ):
        t_g = max(0.0, min(1.0, gy / handle_len + 0.5))
        add_collar_ring_y(
            m,
            center=(0.0, gy, 0.0),
            rx_inner=rx_fn(t_g) - 0.001,
            rz_inner=rz_fn(t_g) - 0.001,
            thick=th,
            height=hh,
            segments=8,
            color_outer=co,
            color_trim=ct,
        )

    # Top forged spear-tip finial spike
    m.add_lathe_y(
        [(0.032, 0.785), (0.024, 0.835), (0.004, 0.900)],
        segments=6,
        band_colors=[TOOL_PALETTE["gold_main"], TOOL_PALETTE["steel_edge"]],
        center_xz=(0.0, 0.0),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=TOOL_PALETTE["gold_dark"],
        cap_top_color=TOOL_PALETTE["steel_edge"],
    )

    # Twin symmetrical double-bit curved blades extending in +Z and -Z
    y_head = 0.565
    double_stations = [
        {"z_off": 0.018, "y_bot": -0.088, "y_top": 0.088, "half_x": 0.046, "z_curve": 0.000},
        {"z_off": 0.085, "y_bot": -0.095, "y_top": 0.095, "half_x": 0.036, "z_curve": 0.010},
        {"z_off": 0.165, "y_bot": -0.140, "y_top": 0.140, "half_x": 0.028, "z_curve": 0.022},
        {"z_off": 0.245, "y_bot": -0.195, "y_top": 0.195, "half_x": 0.022, "z_curve": 0.034},
        {"z_off": 0.305, "y_bot": -0.228, "y_top": 0.228, "half_x": 0.014, "z_curve": 0.042},
        {"z_off": 0.338, "y_bot": -0.238, "y_top": 0.238, "half_x": 0.0025, "z_curve": 0.044},
    ]

    for direction, is_primary in ((1.0, True), (-1.0, False)):
        def dbl_col(b: int, j: int, tag: str, prim: bool = is_primary) -> ColorRGB:
            if tag == "cap_end" or b == len(double_stations) - 2:
                return TOOL_PALETTE["steel_edge"]
            if b == len(double_stations) - 3:
                return TOOL_PALETTE["orange_main"] if (prim and j in (2, 3, 7, 8)) else TOOL_PALETTE["iron_light"]
            if b == 0 or tag == "cap_start":
                return TOOL_PALETTE["gold_dark"]
            return TOOL_PALETTE["iron_main"] if (b + j) % 2 == 0 else TOOL_PALETTE["iron_dark"]

        add_blade_loft(
            m,
            stations=double_stations,
            n_cheek_rows=5,
            color_fn=dbl_col,
            direction=direction,
            z_origin=0.0,
            y_origin=y_head,
        )

    # Central heavy socket housing & gold spine ribs + rivets
    m.add_box((0.0, y_head, 0.0), (0.098, 0.196, 0.092), TOOL_PALETTE["iron_dark"])
    for sx in (-1.0, 1.0):
        # Gold vertical brace & horizontal cross rib
        m.add_box((sx * 0.052, y_head, 0.0), (0.010, 0.176, 0.030), TOOL_PALETTE["gold_main"])
        m.add_box((sx * 0.052, y_head, 0.0), (0.010, 0.032, 0.115), TOOL_PALETTE["gold_main"])
        # Bright orange/turquoise accent core gem at blade center
        m.add_box((sx * 0.058, y_head, 0.0), (0.008, 0.044, 0.044), TOOL_PALETTE["orange_main"])
        for ry in (-0.068, 0.068):
            m.add_box((sx * 0.055, y_head + ry, 0.0), (0.008, 0.016, 0.016), TOOL_PALETTE["gold_light"])

    return m


# ---------------------------------------------------------------------------
# Shared Chainsaw Builder (chainsaw & chainsaw_pro)
# ---------------------------------------------------------------------------

def _add_chainsaw_rear_handle(
    m: MeshBuilder,
    z_attach: float,
    scale: float,
    accent_color: ColorRGB,
    accent_dark: ColorRGB,
) -> None:
    """Build rear trigger handle centered at grip point (0, 0, 0) connecting to body at +z_attach."""
    # Upper main grip bar right through (0, 0, 0)
    z_back = -0.15 * scale
    grip_pts = [
        (0.0, 0.025 * scale, z_attach + 0.03),
        (0.0, 0.005 * scale, 0.06 * scale),
        (0.0, 0.0, 0.0),
        (0.0, -0.008 * scale, -0.08 * scale),
        (0.0, -0.035 * scale, z_back),
    ]
    grip_radii = [
        (0.026 * scale, 0.028 * scale),
        (0.024 * scale, 0.026 * scale),
        (0.023 * scale, 0.025 * scale),
        (0.024 * scale, 0.026 * scale),
        (0.026 * scale, 0.028 * scale),
    ]
    add_tube(
        m,
        points=grip_pts,
        radii=grip_radii,
        segments=8,
        band_colors=[TOOL_PALETTE["grip_dark"], TOOL_PALETTE["grip_mid"], TOOL_PALETTE["grip_dark"], accent_dark],
        cap_start=True,
        cap_end=True,
    )

    # Lower hand-guard heel loop connecting rear butt back to lower motor body
    heel_pts = [
        (0.0, -0.030 * scale, z_back),
        (0.0, -0.125 * scale, z_back - 0.015 * scale),
        (0.0, -0.145 * scale, -0.04 * scale),
        (0.0, -0.140 * scale, z_attach + 0.04),
    ]
    heel_radii = [
        (0.022 * scale, 0.020 * scale),
        (0.026 * scale, 0.022 * scale),
        (0.028 * scale, 0.018 * scale),
        (0.032 * scale, 0.024 * scale),
    ]
    add_tube(
        m,
        points=heel_pts,
        radii=heel_radii,
        segments=6,
        band_colors=[accent_dark, accent_color, accent_dark],
        cap_start=True,
        cap_end=True,
    )

    # Throttle trigger underneath grip at (0, -0.032, +0.015)
    m.add_box(
        (0.0, -0.036 * scale, 0.012 * scale),
        (0.022 * scale, 0.038 * scale, 0.052 * scale),
        TOOL_PALETTE["gold_main"],
    )
    # Top safety interlock lever
    m.add_box(
        (0.0, 0.028 * scale, 0.010 * scale),
        (0.018 * scale, 0.016 * scale, 0.068 * scale),
        accent_color,
    )


def _add_chain_teeth(
    m: MeshBuilder,
    z_start: float,
    z_end: float,
    y_center: float,
    half_h: float,
    count_per_side: int,
    tooth_len: float,
    tooth_h: float,
    tooth_x: float,
    color_tooth: ColorRGB,
    color_link: ColorRGB,
) -> None:
    """Add crisp watertight saw-chain cutter teeth along top, bottom, and nose of guide bar."""
    z_span = z_end - z_start - half_h * 0.85
    step = z_span / max(1, count_per_side)

    for i in range(count_per_side):
        zc = z_start + (i + 0.5) * step
        col = color_tooth if i % 2 == 0 else color_link
        # Top teeth (cutting forward)
        m.add_box(
            (0.0, y_center + half_h + tooth_h * 0.42, zc),
            (tooth_x, tooth_h, tooth_len),
            col,
        )
        # Bottom teeth (cutting backward)
        m.add_box(
            (0.0, y_center - half_h - tooth_h * 0.42, zc),
            (tooth_x, tooth_h, tooth_len),
            col,
        )

    # Nose sprocket tip teeth (3 angled cutters around the +Z nose)
    nose_z = z_end - half_h * 0.85
    for ang_deg in (-52.0, 0.0, 52.0):
        ang = math.radians(ang_deg)
        ty = y_center + (half_h * 0.92 + tooth_h * 0.35) * math.sin(ang)
        tz = nose_z + (half_h * 0.92 + tooth_h * 0.35) * math.cos(ang)
        m.add_box(
            (0.0, ty, tz),
            (tooth_x, tooth_h * 0.95, tooth_len * 0.95),
            color_tooth,
            transform=lambda p, a=-ang, piv=(0.0, ty, tz): rot_x(p, a, piv),
        )


def _add_chamfered_housing(
    m: MeshBuilder,
    z_start: float,
    z_end: float,
    y_bot: float,
    y_top: float,
    half_x: float,
    main_col: ColorRGB,
    light_col: ColorRGB,
    dark_col: ColorRGB,
    chassis_col: ColorRGB,
) -> None:
    """Build a watertight sculpted chainsaw engine housing with tapered cowling along +Z."""
    length = z_end - z_start
    height = y_top - y_bot
    yc = 0.5 * (y_bot + y_top)

    # 6 stations along Z for bold industrial motor silhouette
    # (rear sloped tail -> full motor cowling -> engine hood -> sloped nose)
    st_defs = [
        (0.00, 0.72, 0.64, -0.02 * height),
        (0.14, 0.96, 0.92, 0.00),
        (0.45, 1.00, 1.00, 0.02 * height),
        (0.75, 0.98, 0.96, 0.01 * height),
        (0.92, 0.88, 0.84, -0.02 * height),
        (1.00, 0.70, 0.68, -0.04 * height),
    ]

    # 8-point chamfered octagon cross-section (CCW looking from +Z)
    ch_x = 0.24
    ch_y = 0.24
    oct_2d = [
        (1.0 - ch_x, -1.0),
        (1.0, -1.0 + ch_y),
        (1.0, 1.0 - ch_y),
        (1.0 - ch_x, 1.0),
        (-1.0 + ch_x, 1.0),
        (-1.0, 1.0 - ch_y),
        (-1.0, -1.0 + ch_y),
        (-1.0 + ch_x, -1.0),
    ]

    rings: List[List[Vec3]] = []
    for fz, sx, sy, dy in st_defs:
        z = z_start + fz * length
        hx = half_x * sx
        hy = (height * 0.5) * sy
        ring: List[Vec3] = []
        for ox, oy in oct_2d:
            # Flatten bottom slightly so chassis sits stoutly
            y_val = (yc + dy) + oy * hy
            if oy < -0.5:
                y_val = max(y_bot, y_val)
            ring.append((ox * hx, y_val, z))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(len(st_defs) - 1):
        row: List[ColorRGB] = []
        for j in range(8):
            if j in (0, 6, 7):  # dark lower chassis belly
                row.append(chassis_col)
            elif j in (2, 3, 4):  # sunlit upper cowling
                row.append(light_col if b in (1, 2) else main_col)
            else:  # side panels
                row.append(main_col if b % 2 == 0 else dark_col)
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [main_col],
        cap_start=True,
        cap_end=True,
        cap_start_color=chassis_col,
        cap_end_color=chassis_col,
        per_segment_colors=per_seg,
    )


# ---------------------------------------------------------------------------
# 5) chainsaw — Бензопила (~1200 tris)
# ---------------------------------------------------------------------------

def make_chainsaw() -> MeshBuilder:
    """5) Chainsaw: 0.70x0.35x0.30 m body, 0.90 m bar, two handles, fuel cap."""
    m = MeshBuilder("Chainsaw")

    # Body dimensions: Z = 0.70 m, Y = 0.35 m, X = 0.30 m
    z_body_start = 0.08
    z_body_end = 0.78       # 0.70 m long
    y_body_bot = -0.165
    y_body_top = 0.185      # 0.35 m tall
    body_half_x = 0.150     # 0.30 m wide

    # 1) Rear primary grip handle (centered at origin (0, 0, 0))
    _add_chainsaw_rear_handle(
        m,
        z_attach=z_body_start,
        scale=1.0,
        accent_color=TOOL_PALETTE["orange_main"],
        accent_dark=TOOL_PALETTE["orange_dark"],
    )

    # 2) Main orange sculpted motor housing (0.70 x 0.35 x 0.30 m)
    _add_chamfered_housing(
        m,
        z_start=z_body_start,
        z_end=z_body_end,
        y_bot=y_body_bot,
        y_top=y_body_top,
        half_x=body_half_x,
        main_col=TOOL_PALETTE["orange_main"],
        light_col=TOOL_PALETTE["orange_light"],
        dark_col=TOOL_PALETTE["orange_dark"],
        chassis_col=TOOL_PALETTE["iron_deep"],
    )

    # Raised top engine air-filter hood + cooling vents
    m.add_box((0.0, y_body_top + 0.014, 0.34), (0.19, 0.048, 0.34), TOOL_PALETTE["iron_dark"])
    for k in range(3):
        m.add_box((0.0, y_body_top + 0.040, 0.24 + k * 0.085), (0.15, 0.014, 0.032), TOOL_PALETTE["iron_light"])

    # Right side (+X) clutch cover & bar mount plate
    m.add_box((body_half_x - 0.004, -0.02, 0.56), (0.042, 0.21, 0.32), TOOL_PALETTE["iron_main"])
    # Two bar mounting nuts
    for nz in (0.50, 0.62):
        add_cylinder_x(
            m, body_half_x + 0.012, body_half_x + 0.034, -0.025, nz,
            0.018, 0.015, 6, TOOL_PALETTE["steel_edge"],
        )

    # Left side (-X) recoil starter housing & pull T-handle
    add_cylinder_x(
        m, -body_half_x - 0.036, -body_half_x + 0.010, -0.005, 0.34,
        0.105, 0.118, 10, TOOL_PALETTE["iron_dark"],
        cap_start_color=TOOL_PALETTE["iron_main"],
    )
    # Starter pull handle knob
    m.add_box((-body_half_x - 0.052, 0.065, 0.27), (0.028, 0.072, 0.032), TOOL_PALETTE["grip_dark"])

    # 3) Second handle (front top/side wrap-around handlebar)
    front_h_pts = [
        (body_half_x - 0.015, -0.08, 0.44),
        (body_half_x + 0.045, 0.04, 0.47),
        (body_half_x + 0.025, 0.235, 0.50),
        (0.0, 0.268, 0.52),
        (-body_half_x - 0.035, 0.230, 0.49),
        (-body_half_x - 0.068, 0.06, 0.46),
        (-body_half_x - 0.042, -0.10, 0.42),
        (-body_half_x + 0.015, -0.12, 0.40),
    ]
    add_tube(
        m,
        points=front_h_pts,
        radii=[(0.020, 0.020)] * len(front_h_pts),
        segments=8,
        band_colors=[
            TOOL_PALETTE["iron_light"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["grip_mid"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["grip_mid"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["iron_light"],
        ],
        cap_start=True,
        cap_end=True,
    )

    # 4) Fuel tank filler cap (крышка бака) on left-rear upper tank + oil cap forward
    add_cylinder_x(
        m, -body_half_x - 0.038, -body_half_x + 0.010, -0.070, 0.19,
        0.042, 0.046, 10, TOOL_PALETTE["gold_main"],
        cap_start_color=TOOL_PALETTE["gold_light"],
    )
    # Grip ridge on fuel cap
    m.add_box((-body_half_x - 0.042, -0.070, 0.19), (0.014, 0.068, 0.018), TOOL_PALETTE["gold_dark"])

    # Secondary bar-oil cap near front-left
    add_cylinder_x(
        m, -body_half_x - 0.030, -body_half_x + 0.008, -0.075, 0.62,
        0.032, 0.035, 8, TOOL_PALETTE["turq_main"],
        cap_start_color=TOOL_PALETTE["turq_light"],
    )

    # Standard compact exhaust louver at front-right + cooling slats + front bumper strip
    m.add_box((0.06, 0.02, z_body_end + 0.012), (0.12, 0.13, 0.055), TOOL_PALETTE["iron_dark"])
    for k in range(3):
        m.add_box((0.06, -0.025 + k * 0.045, z_body_end + 0.042), (0.095, 0.016, 0.014), TOOL_PALETTE["iron_light"])
    # Starter grille bars on left (-X) recoil drum
    for k in range(3):
        m.add_box((-body_half_x - 0.040, -0.05 + k * 0.045, 0.34), (0.012, 0.014, 0.14), TOOL_PALETTE["iron_light"])
    # Sprocket nose bearing hub on guide bar tip
    bar_z0 = z_body_end - 0.06
    bar_z1 = bar_z0 + 0.90  # exact 0.90 m bar length!
    bar_y = -0.020
    bar_hh = 0.078
    add_rounded_bar_z(
        m,
        z_start=bar_z0,
        z_end=bar_z1,
        y_center=bar_y,
        half_h=bar_hh,
        half_x=0.016,
        color_body=TOOL_PALETTE["iron_light"],
        color_edge=TOOL_PALETTE["iron_dark"],
        color_nose=TOOL_PALETTE["orange_main"],
    )
    add_cylinder_x(
        m, -0.022, 0.022, bar_y, bar_z1 - bar_hh * 0.88,
        0.026, 0.026, 8, TOOL_PALETTE["gold_main"],
    )
    # Bold turquoise accent stripe along both sides of guide bar
    m.add_box((0.0, bar_y, bar_z0 + 0.42), (0.036, 0.032, 0.56), TOOL_PALETTE["turq_main"])

    # 6) Saw chain cutter teeth along the 0.90 m bar
    _add_chain_teeth(
        m,
        z_start=z_body_end + 0.02,
        z_end=bar_z1,
        y_center=bar_y,
        half_h=bar_hh,
        count_per_side=12,
        tooth_len=0.032,
        tooth_h=0.022,
        tooth_x=0.024,
        color_tooth=TOOL_PALETTE["chain_tooth"],
        color_link=TOOL_PALETTE["iron_dark"],
    )

    return m


# ---------------------------------------------------------------------------
# 6) chainsaw_pro — Бензопила про (~1400 tris)
# ---------------------------------------------------------------------------

def make_chainsaw_pro() -> MeshBuilder:
    """6) Chainsaw Pro: 0.85 m body, 1.15 m bar, full-wrap 2nd handle, hand guard, thick muffler."""
    m = MeshBuilder("ChainsawPro")

    # Beefed-up pro body: Z = 0.85 m, Y = 0.40 m, X = 0.35 m
    z_body_start = 0.10
    z_body_end = 0.95       # exact 0.85 m long
    y_body_bot = -0.185
    y_body_top = 0.215      # 0.40 m tall
    body_half_x = 0.175     # 0.35 m wide

    # 1) Rear primary grip handle (centered at origin (0, 0, 0))
    _add_chainsaw_rear_handle(
        m,
        z_attach=z_body_start,
        scale=1.10,
        accent_color=TOOL_PALETTE["turq_main"],
        accent_dark=TOOL_PALETTE["turq_dark"],
    )

    # 2) Pro sculpted motor housing (turquoise + gold + orange accents for strong tier upgrade feel)
    _add_chamfered_housing(
        m,
        z_start=z_body_start,
        z_end=z_body_end,
        y_bot=y_body_bot,
        y_top=y_body_top,
        half_x=body_half_x,
        main_col=TOOL_PALETTE["turq_main"],
        light_col=TOOL_PALETTE["turq_light"],
        dark_col=TOOL_PALETTE["turq_dark"],
        chassis_col=TOOL_PALETTE["iron_deep"],
    )

    # Heavy top air-intake shroud + gold racing trim + 4 cooling fins
    m.add_box((0.0, y_body_top + 0.020, 0.42), (0.22, 0.056, 0.44), TOOL_PALETTE["iron_dark"])
    m.add_box((0.0, y_body_top + 0.050, 0.42), (0.06, 0.014, 0.40), TOOL_PALETTE["gold_main"])
    for k in range(4):
        m.add_box((0.0, y_body_top + 0.044, 0.26 + k * 0.095), (0.20, 0.014, 0.030), TOOL_PALETTE["iron_light"])

    # Right side (+X) reinforced clutch cover + gold accent stripe + dual nuts
    m.add_box((body_half_x - 0.004, -0.02, 0.68), (0.048, 0.24, 0.38), TOOL_PALETTE["iron_main"])
    m.add_box((body_half_x + 0.020, 0.05, 0.68), (0.010, 0.032, 0.32), TOOL_PALETTE["orange_main"])
    for nz in (0.61, 0.74):
        add_cylinder_x(
            m, body_half_x + 0.015, body_half_x + 0.042, -0.03, nz,
            0.020, 0.017, 6, TOOL_PALETTE["gold_main"],
        )

    # Left side (-X) heavy recoil starter drum + pull handle
    add_cylinder_x(
        m, -body_half_x - 0.042, -body_half_x + 0.010, 0.00, 0.40,
        0.120, 0.132, 10, TOOL_PALETTE["iron_dark"],
        cap_start_color=TOOL_PALETTE["iron_main"],
    )
    m.add_box((-body_half_x - 0.062, 0.085, 0.32), (0.032, 0.084, 0.036), TOOL_PALETTE["orange_main"])

    # 3) Heavy full-wrap SECOND HANDLE (вторая ручка) wrapping over top and both sides
    wrap_pts = [
        (body_half_x - 0.010, -0.11, 0.56),
        (body_half_x + 0.068, -0.02, 0.59),
        (body_half_x + 0.065, 0.15, 0.62),
        (body_half_x + 0.015, 0.295, 0.64),
        (0.0, 0.315, 0.65),
        (-body_half_x - 0.025, 0.290, 0.63),
        (-body_half_x - 0.082, 0.14, 0.59),
        (-body_half_x - 0.085, -0.04, 0.54),
        (-body_half_x - 0.045, -0.14, 0.49),
        (-body_half_x + 0.015, -0.14, 0.47),
    ]
    add_tube(
        m,
        points=wrap_pts,
        radii=[(0.023, 0.023)] * len(wrap_pts),
        segments=8,
        band_colors=[
            TOOL_PALETTE["gold_main"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["grip_mid"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["grip_mid"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["grip_mid"],
            TOOL_PALETTE["grip_dark"],
            TOOL_PALETTE["gold_main"],
        ],
        cap_start=True,
        cap_end=True,
    )

    # 4) Prominent HAND GUARD / CHAIN BRAKE SHIELD (защитный щиток) in front of top handle
    shield_piv = (0.0, 0.26, 0.78)
    shield_rot = lambda p: rot_x(p, math.radians(-22.0), shield_piv)
    # Main wide orange-and-dark protective baffle plate
    m.add_box((0.0, 0.27, 0.78), (0.36, 0.14, 0.032), TOOL_PALETTE["orange_main"], transform=shield_rot)
    m.add_box((0.0, 0.33, 0.78), (0.38, 0.036, 0.042), TOOL_PALETTE["iron_deep"], transform=shield_rot)
    # Left & right mounting stanchions connecting shield solidly to motor body
    for sx in (-1.0, 1.0):
        m.add_box(
            (sx * 0.155, 0.185, 0.76),
            (0.038, 0.14, 0.048),
            TOOL_PALETTE["iron_dark"],
            transform=lambda p, piv=(sx * 0.155, 0.185, 0.76): rot_x(p, math.radians(-16.0), piv),
        )

    # 5) THICKENED HEAVY MUFFLER / EXHAUST (утолщённый глушитель) on front-right (+X)
    muf_x = body_half_x + 0.045
    muf_y = 0.025
    muf_z = 0.855
    # Main chunky iron muffler canister
    m.add_box((muf_x, muf_y, muf_z), (0.135, 0.190, 0.200), TOOL_PALETTE["iron_dark"])
    # Outer ribbed heat-shield shroud + gold trim
    m.add_box((muf_x + 0.068, muf_y, muf_z), (0.024, 0.165, 0.170), TOOL_PALETTE["iron_light"])
    for k in range(3):
        m.add_box(
            (muf_x + 0.082, muf_y - 0.048 + k * 0.048, muf_z),
            (0.014, 0.018, 0.145),
            TOOL_PALETTE["gold_dark"],
        )
    # Dual flared exhaust pipes jutting from muffler
    for ey in (-0.042, 0.042):
        add_cylinder_x(
            m, muf_x + 0.055, muf_x + 0.118, muf_y + ey, muf_z + 0.045,
            0.028, 0.034, 8, TOOL_PALETTE["iron_deep"],
            cap_end_color=TOOL_PALETTE["grip_dark"],
        )

    # 6) Dual filler caps (fuel cap + bar oil cap) on left side
    add_cylinder_x(
        m, -body_half_x - 0.042, -body_half_x + 0.010, -0.075, 0.22,
        0.046, 0.050, 10, TOOL_PALETTE["gold_main"],
        cap_start_color=TOOL_PALETTE["gold_light"],
    )
    m.add_box((-body_half_x - 0.046, -0.075, 0.22), (0.015, 0.074, 0.020), TOOL_PALETTE["gold_dark"])
    add_cylinder_x(
        m, -body_half_x - 0.036, -body_half_x + 0.010, -0.080, 0.72,
        0.038, 0.042, 8, TOOL_PALETTE["orange_main"],
        cap_start_color=TOOL_PALETTE["orange_light"],
    )

    # Front steel bucking spikes (зубчатый упор) gripping giant tree bark
    for sp_y in (-0.095, -0.020, 0.055):
        add_prism_wedge(
            m,
            (0.0, sp_y - 0.028, z_body_end - 0.01),
            (0.0, sp_y + 0.028, z_body_end - 0.01),
            (0.0, sp_y, z_body_end + 0.075),
            half_x=0.052,
            color=TOOL_PALETTE["steel_edge"],
        )

    # 7) Heavy-duty long guide bar (шина): 1.15 m extending forward in +Z
    bar_z0 = z_body_end - 0.06
    bar_z1 = bar_z0 + 1.15  # exact 1.15 m bar length!
    bar_y = -0.022
    bar_hh = 0.090
    add_rounded_bar_z(
        m,
        z_start=bar_z0,
        z_end=bar_z1,
        y_center=bar_y,
        half_h=bar_hh,
        half_x=0.019,
        color_body=TOOL_PALETTE["iron_dark"],
        color_edge=TOOL_PALETTE["iron_light"],
        color_nose=TOOL_PALETTE["gold_main"],
    )
    # High-visibility gold & orange racing stripe along both sides of the pro bar + nose hub
    m.add_box((0.0, bar_y, bar_z0 + 0.54), (0.042, 0.038, 0.78), TOOL_PALETTE["orange_main"])
    m.add_box((0.0, bar_y, bar_z0 + 0.54), (0.045, 0.014, 0.72), TOOL_PALETTE["gold_light"])
    add_cylinder_x(
        m, -0.026, 0.026, bar_y, bar_z1 - bar_hh * 0.88,
        0.030, 0.030, 8, TOOL_PALETTE["gold_light"],
    )
    # Starter grille louver bars on left recoil drum
    for k in range(3):
        m.add_box((-body_half_x - 0.046, -0.055 + k * 0.055, 0.40), (0.014, 0.016, 0.16), TOOL_PALETTE["gold_main"])

    # 8) Aggressive pro saw chain teeth along the 1.15 m bar
    _add_chain_teeth(
        m,
        z_start=z_body_end + 0.03,
        z_end=bar_z1,
        y_center=bar_y,
        half_h=bar_hh,
        count_per_side=13,
        tooth_len=0.036,
        tooth_h=0.026,
        tooth_x=0.028,
        color_tooth=TOOL_PALETTE["chain_tooth"],
        color_link=TOOL_PALETTE["gold_dark"],
    )

    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite for Tools (Pivot at Grip Point, Watertight, 300-1500 tris)
# ---------------------------------------------------------------------------

def validate_tool_mesh(name: str, m: MeshBuilder) -> Dict[str, object]:
    """Verify positive volume, 0 boundary edges, 0 bad normals, 0 zero-area tris, tri budget."""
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
            if v_dot(fn, norms[i0]) < 0.999:
                bad_normal_tris += 1

        signed_vol += v_dot(v0, v_cross(v1, v2)) / 6.0

        k0, k1, k2 = key(v0), key(v1), key(v2)
        directed_edges[(k0, k1)] += 1
        directed_edges[(k1, k2)] += 1
        directed_edges[(k2, k0)] += 1

    boundary_edges = 0
    for (a, b), cnt in directed_edges.items():
        opp = directed_edges.get((b, a), 0)
        if cnt != opp:
            boundary_edges += abs(cnt - opp)

    bmin, bmax = m.bounds()
    dims = m.dimensions()

    # Check that grip point (0, 0, 0) lies inside the model's bounding box
    grip_inside = (
        bmin[0] <= 0.0 <= bmax[0]
        and bmin[1] <= 0.0 <= bmax[1]
        and bmin[2] <= 0.0 <= bmax[2]
    )

    ok = (
        signed_vol > 0.0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and grip_inside
        and 300 <= tris <= 1500
    )

    return {
        "name": name,
        "tris": tris,
        "signed_vol": signed_vol,
        "zero_area_tris": zero_area_tris,
        "bad_normal_tris": bad_normal_tris,
        "boundary_edges": boundary_edges,
        "bmin": bmin,
        "bmax": bmax,
        "dims": dims,
        "grip_local": GRIP_ORIGIN,
        "grip_from_min": (-bmin[0], -bmin[1], -bmin[2]),
        "grip_inside": grip_inside,
        "ok": ok,
    }


TOOL_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = {
    "axe_stone": make_axe_stone,
    "axe_iron": make_axe_iron,
    "axe_rune": make_axe_rune,
    "axe_double": make_axe_double,
    "chainsaw": make_chainsaw,
    "chainsaw_pro": make_chainsaw_pro,
}


def build_and_save(tool_type: str, out_path: Path) -> Tuple[MeshBuilder, int]:
    mesh = TOOL_GENERATORS[tool_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, len(glb_bytes)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 6 low-poly tool .glb models (Batch B1) with pivot at grip point."
    )
    parser.add_argument(
        "--type",
        choices=list(TOOL_GENERATORS.keys()),
        help="Single tool model type to generate.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 6 tool models into props/tools/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/tools/ next to tools/).",
    )
    args = parser.parse_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "tools"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(TOOL_GENERATORS.keys()) if args.all else [args.type]
    all_ok = True

    print(
        f"{'Модель':<14} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'Хват (лок.)':<18} {'Хват от min':<19} {'Объём':>8} {'Дыр':>4} {'Выв.':>4} {'OK':>3}"
    )
    print("-" * 106)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, size_b = build_and_save(name, out_file)
        rep = validate_tool_mesh(name, mesh)
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        gx, gy, gz = rep["grip_local"]  # type: ignore[misc]
        rx, ry, rz = rep["grip_from_min"]  # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        grip_s = f"({gx:.2f}, {gy:.2f}, {gz:.2f})"
        rel_s = f"({rx:.2f}, {ry:.2f}, {rz:.2f})"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<14} {rep['tris']:>6} {dims_s:<22} "
            f"{grip_s:<18} {rel_s:<19} {rep['signed_vol']:>8.4f} "
            f"{rep['boundary_edges']:>4} {rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
