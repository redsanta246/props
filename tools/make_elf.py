#!/usr/bin/env python3
"""Procedural low-poly elven tree-dwelling structures generator (Batch D2) for giant-tree game.

Generates 4 watertight, flat-shaded .glb static world props with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, centered in X/Z (cx = cz = 0):

  1) elf_platform    — Круглый настил-балкон (Ø4.00 м, 12 досок, перила h=1.00 м на 8 стойках
                       с 2 поручнями, 3 подкоса вниз до min_y=-1.20; пол на Y=0; ~1800 tris)
  2) rope_ladder     — Верёвочная лестница (длина 6.00 м, 2 верёвки Ø0.05 м на 0.40 м,
                       14 перекладин Ø0.04 м; свисает от max_y=0 до min_y=-6.00; ~1200 tris)
  3) log_bridge      — Мост-бревно (6.00 × 1.20 м, 3 продольных бревна, верёвочные перила
                       h=0.90 м на 6 стойках; настил на Y=0, брёвна до min_y=-0.30; ~1600 tris)
  4) hanging_lantern — Фонарь на верёвке (верёвка 1.20 м + фонарь 0.30×0.45×0.30 м:
                       4 стойки, 4 стекла #E8C15A, крышка; max_y=0, min_y=-1.65; ~900 tris)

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
    v_add,
    v_cross,
    v_dot,
    v_len,
    v_norm,
    v_scale,
    v_sub,
)
from make_shop import (  # noqa: E402
    add_extruded_xz,
)

# ---------------------------------------------------------------------------
# Elven Tree-Dwelling Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Golden wood: #C9B98A / #A8916A | Greenery: #8FA88A | Pale trim: #F0E6C8
# Rope: #8A7A5A | Fire / Lantern glass: #E8C15A
# ---------------------------------------------------------------------------

ELF_PALETTE: Dict[str, ColorRGB] = {
    # Golden elven wood (#C9B98A / #A8916A)
    "wood_gold_light": hex_to_linear("#D8C99D"),
    "wood_gold": hex_to_linear("#C9B98A"),
    "wood_gold_mid": hex_to_linear("#BAA57A"),
    "wood_warm": hex_to_linear("#A8916A"),
    "wood_dark": hex_to_linear("#8D7652"),
    "wood_deep": hex_to_linear("#6F5B3E"),
    "wood_bark": hex_to_linear("#7D6747"),
    "wood_cut": hex_to_linear("#E4D8B6"),
    "wood_ring": hex_to_linear("#B49E74"),
    # Pale elven ivory trim (#F0E6C8)
    "pale_bright": hex_to_linear("#F7F0DB"),
    "pale_main": hex_to_linear("#F0E6C8"),
    "pale_shade": hex_to_linear("#DFD3B1"),
    # Elven sage greenery (#8FA88A)
    "green_light": hex_to_linear("#A3BC9E"),
    "green_main": hex_to_linear("#8FA88A"),
    "green_dark": hex_to_linear("#748E70"),
    "green_deep": hex_to_linear("#5B7358"),
    # Rope & hemp lashing (#8A7A5A)
    "rope_light": hex_to_linear("#9E8D6B"),
    "rope_main": hex_to_linear("#8A7A5A"),
    "rope_dark": hex_to_linear("#706146"),
    "rope_deep": hex_to_linear("#584C36"),
    # Warm lantern fire / amber glass (#E8C15A)
    "fire_core": hex_to_linear("#FFF0B5"),
    "fire_bright": hex_to_linear("#F6D982"),
    "fire_main": hex_to_linear("#E8C15A"),
    "fire_warm": hex_to_linear("#D1A33E"),
}


# ---------------------------------------------------------------------------
# Deterministic Helpers & Guaranteed-Outward Watertight Primitives
# ---------------------------------------------------------------------------

def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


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


def _scale_around_origin(m: MeshBuilder, scale: float) -> None:
    """Uniformly scale mesh around (0, 0, 0), preserving origin Y convention."""
    s = max(1e-4, float(scale))
    if abs(s - 1.0) < 1e-9:
        return
    m.positions = [(p[0] * s, p[1] * s, p[2] * s) for p in m.positions]
    _recompute_flat_normals(m)


def _center_xz_preserve_y(m: MeshBuilder) -> None:
    """Center mesh strictly in X and Z while leaving Y coordinates untouched."""
    bmin, bmax = m.bounds()
    dx = -0.5 * (bmin[0] + bmax[0])
    dz = -0.5 * (bmin[2] + bmax[2])
    if abs(dx) > 1e-9 or abs(dz) > 1e-9:
        m.translate(dx, 0.0, dz)


def _compute_frames(pts: Sequence[Vec3], up_hint: Vec3 | None = None) -> List[Tuple[Vec3, Vec3, Vec3]]:
    """Compute smooth right-handed parallel-transport frames (u, v, w) along 3D polyline.

    Guarantees u x v = w (outward normals for CCW cross-section in (u, v)).
    """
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

    w0 = tangents[0]
    if up_hint is not None and abs(v_dot(w0, v_norm(up_hint))) < 0.96:
        ref = v_norm(up_hint)
    else:
        ref = (0.0, 1.0, 0.0) if abs(w0[1]) < 0.92 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w0))
    v = v_cross(w0, u)  # u x v = w0

    frames: List[Tuple[Vec3, Vec3, Vec3]] = [(u, v, w0)]
    for i in range(1, n):
        wi = tangents[i]
        # Project previous u onto plane perpendicular to wi
        u_proj = v_sub(u, v_scale(wi, v_dot(u, wi)))
        if v_len(u_proj) < 1e-7:
            ref_i = (0.0, 1.0, 0.0) if abs(wi[1]) < 0.92 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(ref_i, wi))
        else:
            u = v_norm(u_proj)
        v = v_cross(wi, u)  # u x v = wi
        frames.append((u, v, wi))
    return frames


def _add_tube_along_path(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    radii: Sequence[float] | float,
    segments: int,
    band_colors: Sequence[ColorRGB],
    cap_start: bool = True,
    cap_end: bool = True,
    cap_start_color: ColorRGB | None = None,
    cap_end_color: ColorRGB | None = None,
    per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
    twist_per_step: float = 0.0,
    angle_offset: float = 0.0,
    flat_caps_y: bool = False,
) -> None:
    """Sweep a circular cross-section along a 3D polyline with outward normals."""
    n = len(pts)
    if n < 2:
        return
    r_list = [float(radii)] * n if isinstance(radii, (int, float)) else list(radii)
    frames = _compute_frames(pts)
    rings: List[List[Vec3]] = []
    for i in range(n):
        p = pts[i]
        r = r_list[i]
        if flat_caps_y and (i == 0 or i == n - 1):
            # Force horizontal ring aligned with Y tangent direction
            w_y = frames[i][2][1]
            if w_y >= 0.0:
                u, v = (1.0, 0.0, 0.0), (0.0, 0.0, -1.0)  # u x v = (0, +1, 0)
            else:
                u, v = (1.0, 0.0, 0.0), (0.0, 0.0, 1.0)   # u x v = (0, -1, 0)
        else:
            u, v, _ = frames[i]
        ring: List[Vec3] = []
        ang0 = angle_offset + i * twist_per_step
        for j in range(segments):
            theta = ang0 + (2.0 * math.pi * j) / segments
            offset = v_add(v_scale(u, r * math.cos(theta)), v_scale(v, r * math.sin(theta)))
            ring.append(v_add(p, offset))
        rings.append(ring)

    m.add_loft_rings(
        rings,
        band_colors,
        cap_start=cap_start,
        cap_end=cap_end,
        cap_start_color=cap_start_color,
        cap_end_color=cap_end_color,
        per_segment_colors=per_segment_colors,
    )


def _add_profile_along_path(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    profile_uv: Sequence[Tuple[float, float]],
    band_colors: Sequence[ColorRGB],
    up_hint: Vec3 = (0.0, 1.0, 0.0),
    cap_start: bool = True,
    cap_end: bool = True,
    cap_color: ColorRGB | None = None,
    scales: Sequence[Tuple[float, float]] | None = None,
    per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
) -> None:
    """Sweep a 2D CCW (u, v) polygon along a 3D polyline with guaranteed outward normals."""
    n = len(pts)
    if n < 2:
        return
    # Ensure profile_uv is CCW in (u, v)
    area2 = 0.0
    k = len(profile_uv)
    for j in range(k):
        x0, y0 = profile_uv[j]
        x1, y1 = profile_uv[(j + 1) % k]
        area2 += x0 * y1 - x1 * y0
    prof = list(profile_uv) if area2 > 0.0 else list(reversed(profile_uv))

    frames = _compute_frames(pts, up_hint=up_hint)
    rings: List[List[Vec3]] = []
    for i in range(n):
        p = pts[i]
        u, v, _ = frames[i]
        su, sv = scales[i] if scales is not None else (1.0, 1.0)
        ring = [
            v_add(p, v_add(v_scale(u, pu * su), v_scale(v, pv * sv)))
            for pu, pv in prof
        ]
        rings.append(ring)

    m.add_loft_rings(
        rings,
        band_colors,
        cap_start=cap_start,
        cap_end=cap_end,
        cap_start_color=cap_color,
        cap_end_color=cap_color,
        per_segment_colors=per_segment_colors,
    )


def _add_closed_ring_y(
    m: MeshBuilder,
    profile_ry: Sequence[Tuple[float, float]],
    segments: int,
    band_colors: Sequence[ColorRGB],
    per_profile_colors: Sequence[ColorRGB] | None = None,
    angle_offset: float = 0.0,
) -> None:
    """Revolve a closed 2D (radius, y) cross-section 360 deg around Y into a watertight torus.

    Uses right-handed frame (U, V, T) where phi increases in (cos phi, 0, sin phi):
      U = (cos phi, 0, sin phi)  [outward radial]
      V = (0, 1, 0)              [upward]
      T = (-sin phi, 0, cos phi) [tangent, U x V = T]
    CCW cross-section in (U, V) produces guaranteed outward normals and positive volume.
    """
    pts2 = list(profile_ry)
    k = len(pts2)
    area2 = 0.0
    for j in range(k):
        r0, y0 = pts2[j]
        r1, y1 = pts2[(j + 1) % k]
        area2 += r0 * y1 - r1 * y0
    if area2 < 0.0:
        pts2.reverse()

    rings: List[List[Vec3]] = []
    for i in range(segments):
        phi = angle_offset + (2.0 * math.pi * i) / segments
        cp, sp = math.cos(phi), math.sin(phi)
        rings.append([(r * cp, y, r * sp) for r, y in pts2])

    for i in range(segments):
        r0 = rings[i]
        r1 = rings[(i + 1) % segments]
        base_col = band_colors[i % len(band_colors)]
        for j in range(k):
            jn = (j + 1) % k
            col = per_profile_colors[j % len(per_profile_colors)] if per_profile_colors is not None else base_col
            m.add_quad(r0[j], r0[jn], r1[jn], r1[j], col)


def _add_elven_leaf(
    m: MeshBuilder,
    origin: Vec3,
    direction: Vec3,
    length: float,
    width: float,
    thickness: float,
    col_top: ColorRGB,
    col_bot: ColorRGB,
) -> None:
    """Add a watertight 3D faceted elven diamond leaf (exact 8 triangles, positive volume)."""
    w = v_norm(direction)
    ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.92 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w))  # side axis
    v = v_cross(w, u)            # top/up axis (u x v = w)

    p_base = origin
    p_tip = v_add(origin, v_scale(w, length))
    mid = v_add(origin, v_scale(w, length * 0.44))
    p_left = v_add(mid, v_scale(u, -width * 0.5))
    p_right = v_add(mid, v_scale(u, width * 0.5))
    p_top = v_add(mid, v_scale(v, thickness * 0.55))
    p_bot = v_add(mid, v_scale(v, -thickness * 0.45))

    # Front pyramid (mid ring -> tip) & back pyramid (base -> mid ring)
    # Check outward winding for mid ring (p_right, p_top, p_left, p_bot) around +w:
    # From +w looking back at origin: u (+right) -> v (+top) -> -u (+left) -> -v (+bot) is CCW!
    ring = (p_right, p_top, p_left, p_bot)
    for j in range(4):
        jn = (j + 1) % 4
        c = col_top if j in (0, 1) else col_bot
        # Tip faces: ring[j] -> ring[jn] -> p_tip (outward toward +w)
        m.add_tri(ring[j], ring[jn], p_tip, c)
        # Base faces: ring[jn] -> ring[j] -> p_base (outward toward -w)
        m.add_tri(ring[jn], ring[j], p_base, c)


def _add_twisted_rope(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    radius: float,
    segments: int = 6,
    flat_caps_y: bool = False,
) -> None:
    """Add a watertight braided/twisted hemp rope along `pts` using alternating rope shades."""
    n = len(pts)
    per_seg: List[List[ColorRGB]] = []
    for b in range(n - 1):
        row: List[ColorRGB] = []
        for j in range(segments):
            phase = (j + b) % 3
            if phase == 0:
                row.append(ELF_PALETTE["rope_light"])
            elif phase == 1:
                row.append(ELF_PALETTE["rope_main"])
            else:
                row.append(ELF_PALETTE["rope_dark"])
        per_seg.append(row)

    _add_tube_along_path(
        m,
        pts,
        radii=radius,
        segments=segments,
        band_colors=[ELF_PALETTE["rope_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=ELF_PALETTE["rope_deep"],
        cap_end_color=ELF_PALETTE["rope_deep"],
        per_segment_colors=per_seg,
        twist_per_step=0.22,
        flat_caps_y=flat_caps_y,
    )


def _add_rope_knot_y(
    m: MeshBuilder,
    cx: float,
    cz: float,
    y_bot: float,
    y_top: float,
    r_mid: float,
    r_end: float,
    segments: int = 6,
) -> None:
    """Add a watertight wrapped rope knot / lashing collar along vertical Y axis."""
    y_mid = 0.5 * (y_bot + y_top)
    profile = [
        (r_end, y_bot),
        (r_mid, y_mid),
        (r_end, y_top),
    ]
    m.add_lathe_y(
        profile,
        segments=segments,
        band_colors=[
            ELF_PALETTE["rope_dark"],
            ELF_PALETTE["rope_light"],
        ],
        center_xz=(cx, cz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=ELF_PALETTE["rope_deep"],
        cap_top_color=ELF_PALETTE["rope_deep"],
    )


# ---------------------------------------------------------------------------
# 1) elf_platform — Круглый настил-балкон (Ø4.00 м, Y=0 пол, min_y=-1.20)
# ---------------------------------------------------------------------------

def make_elf_platform(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """1) Circular elven tree-balcony platform:
    - Outer diameter: Ø4.00 m (X = -2.00..+2.00, Z = -2.00..+2.00)
    - 12 wooden deck planks with walkable top surface strictly at Y = 0.00
    - Railing height: 1.00 m (Y = 0.00..+1.00), 8 sculpted elven posts & 2 curved handrails
    - 3 curved wooden knee-struts underneath angling back to tree trunk down to min_y = -1.20
    - Origin (0, 0, 0) at center of floor deck (Y = 0.00), centered in X/Z
    - Target ~1800 tris
    """
    m = MeshBuilder("ElfPlatform")
    rng = random.Random(seed * 419 + 11)
    n_clamped = _clamp(noise, 0.0, 1.0)

    R_outer = 2.00      # Exact Ø4.00 m outer radius
    R_deck = 1.925      # Inner deck radius inside circular fascia rim
    deck_thick = 0.075  # Planks span y = -0.075 .. 0.000
    y_floor = 0.000

    # --- A) 12 Chord-Trimmed Golden Wood Deck Planks (top flush at Y = 0.00) ---
    n_planks = 12 if count is None else int(_clamp(count, 8, 16))
    z_span = R_deck * 1.94
    pitch_z = z_span / n_planks
    gap_z = 0.016
    plank_shades = [
        ELF_PALETTE["wood_gold"],
        ELF_PALETTE["wood_gold_light"],
        ELF_PALETTE["wood_gold_mid"],
        ELF_PALETTE["wood_warm"],
    ]

    for i in range(n_planks):
        za = -0.5 * z_span + i * pitch_z + 0.5 * gap_z
        zb = za + pitch_z - gap_z
        zm = 0.5 * (za + zb)

        def chord_x(zv: float) -> float:
            rem = R_deck * R_deck - zv * zv
            return math.sqrt(max(0.08, rem))

        xa = chord_x(za)
        xb = chord_x(zb)
        xm = chord_x(zm)

        # 6-point convex hexagonal plank cleanly hugging circular rim
        poly_xz = [
            (-xa, za),
            (xa, za),
            (xm, zm),
            (xb, zb),
            (-xb, zb),
            (-xm, zm),
        ]
        # Subtle tonal alternation across the 12 planks (symmetric at seed=0)
        c_idx = (i + (rng.randint(0, 3) if seed != 0 else 0)) % len(plank_shades)
        c_top = plank_shades[c_idx]
        c_side = ELF_PALETTE["wood_dark"] if i % 2 == 0 else ELF_PALETTE["wood_warm"]
        c_bot = ELF_PALETTE["wood_deep"]

        # Slight plank height relief only downward so walkable top stays strictly Y = 0.00
        y_bot_i = -deck_thick - (0.006 if i % 2 == 0 else 0.0)
        add_extruded_xz(
            m,
            poly_xz,
            y0=y_bot_i,
            y1=y_floor,
            side_color=c_side,
            top_color=c_top,
            bot_color=c_bot,
        )

    # --- B) Circular Elven Fascia Rim (16 segments, exact outer radius 2.00 m) ---
    # Angle offset = 0 places vertices at 0, 90, 180, 270 deg -> exact X = +-2.00, Z = +-2.00!
    rim_profile = [
        (1.90, -0.150),
        (1.97, -0.150),
        (2.00, -0.095),
        (2.00, -0.015),
        (1.975, 0.000),
        (1.90, 0.000),
    ]
    rim_face_cols = [
        ELF_PALETTE["wood_deep"],       # bottom
        ELF_PALETTE["wood_dark"],       # lower bevel
        ELF_PALETTE["wood_warm"],       # outer band
        ELF_PALETTE["wood_gold_light"], # upper bevel
        ELF_PALETTE["wood_gold"],       # top rim flush with Y=0
        ELF_PALETTE["wood_dark"],       # inner wall
    ]
    _add_closed_ring_y(
        m,
        rim_profile,
        segments=16,
        band_colors=[ELF_PALETTE["wood_gold"]],
        per_profile_colors=rim_face_cols,
        angle_offset=0.0,
    )

    # Pale elven decorative trim band (#F0E6C8) hugging lower outer fascia
    trim_profile = [
        (1.955, -0.145),
        (1.995, -0.120),
        (1.995, -0.095),
        (1.955, -0.095),
    ]
    _add_closed_ring_y(
        m,
        trim_profile,
        segments=16,
        band_colors=[ELF_PALETTE["pale_main"]],
        per_profile_colors=[
            ELF_PALETTE["pale_shade"],
            ELF_PALETTE["pale_bright"],
            ELF_PALETTE["pale_main"],
            ELF_PALETTE["pale_shade"],
        ],
        angle_offset=0.0,
    )

    # --- C) Under-Deck Structural Floor Joists (y = -0.17 .. -0.07) ---
    for zj in (-1.05, 0.0, 1.05):
        half_len = math.sqrt(max(0.2, 1.84 * 1.84 - zj * zj))
        m.add_box(
            (0.0, -0.122, zj),
            (2.0 * half_len, 0.098, 0.11),
            ELF_PALETTE["wood_dark"],
        )
    for xj in (-0.85, 0.85):
        half_len = math.sqrt(max(0.2, 1.84 * 1.84 - xj * xj))
        m.add_box(
            (xj, -0.128, 0.0),
            (0.10, 0.092, 2.0 * half_len),
            ELF_PALETTE["wood_deep"],
        )

    # --- D) 3 Curved Elven Struts (подкосы к стволу) down to min_y = -1.20 ---
    # Back of balcony (-Z) faces the giant tree trunk; 3 graceful arched wooden struts
    # transfer load from the outer underside down to a curved trunk-ledger at y = -1.20.
    strut_specs = [
        # (top_pt under deck, ctrl_pt for elven arch, bot_pt inside trunk ledger)
        ((0.00, -0.11, +1.28), (0.00, -0.45, -0.40), (0.00, -1.10, -1.52)),
        ((-1.26, -0.11, +0.44), (-0.98, -0.45, -0.54), (-0.68, -1.10, -1.48)),
        ((+1.26, -0.11, +0.44), (+0.98, -0.45, -0.54), (+0.68, -1.10, -1.48)),
    ]
    # 6-sided chamfered rectangular cross-section for graceful wooden arch beams
    hw, hh = 0.068, 0.078
    strut_prof6 = [
        (hw * 0.65, -hh),
        (hw, -hh * 0.35),
        (hw * 0.85, hh),
        (-hw * 0.85, hh),
        (-hw, -hh * 0.35),
        (-hw * 0.65, -hh),
    ]

    for p0, p1, p2 in strut_specs:
        pts: List[Vec3] = []
        scales: List[Tuple[float, float]] = []
        n_steps = 5
        for s_i in range(n_steps):
            t = s_i / (n_steps - 1)
            mt = 1.0 - t
            px = mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0]
            py = mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1]
            pz = mt * mt * p0[2] + 2.0 * mt * t * p1[2] + t * t * p2[2]
            pts.append((px, py, pz))
            # Slightly thicker toward lower trunk base
            sc = _lerp(0.88, 1.06, t)
            scales.append((sc, sc))
        _add_profile_along_path(
            m,
            pts,
            strut_prof6,
            band_colors=[
                ELF_PALETTE["wood_warm"],
                ELF_PALETTE["wood_gold_mid"],
                ELF_PALETTE["wood_dark"],
                ELF_PALETTE["wood_warm"],
            ],
            up_hint=(0.0, 1.0, 0.0),
            cap_start=True,
            cap_end=True,
            cap_color=ELF_PALETTE["wood_deep"],
            scales=scales,
        )
        # Rope lashing cuff near upper & lower strut joints
        for idx_c in (1, 3):
            ca, cb = pts[idx_c - 1], pts[idx_c]
            mid_c = (0.5 * (ca[0] + cb[0]), 0.5 * (ca[1] + cb[1]), 0.5 * (ca[2] + cb[2]))
            d_dir = v_norm(v_sub(cb, ca))
            m.add_cylinder_between(
                v_add(mid_c, v_scale(d_dir, -0.055)),
                v_add(mid_c, v_scale(d_dir, +0.055)),
                0.092,
                0.092,
                6,
                ELF_PALETTE["rope_main"],
            )

    # Curved trunk-mounting timber ledger connecting the 3 strut bases at exact min_y = -1.20
    ledger_pts = [
        (-0.86, -1.12, -1.42),
        (-0.46, -1.12, -1.52),
        (0.00, -1.12, -1.56),
        (+0.46, -1.12, -1.52),
        (+0.86, -1.12, -1.42),
    ]
    ledger_prof = [
        (-0.075, -0.080),
        (+0.075, -0.080),
        (+0.085, +0.080),
        (-0.085, +0.080),
    ]
    _add_profile_along_path(
        m,
        ledger_pts,
        ledger_prof,
        band_colors=[ELF_PALETTE["wood_dark"], ELF_PALETTE["wood_warm"]],
        up_hint=(0.0, 1.0, 0.0),
        cap_start=True,
        cap_end=True,
        cap_color=ELF_PALETTE["wood_deep"],
    )

    # Two slender diagonal tie-braces linking center strut to side struts
    m.add_cylinder_between(
        (0.0, -0.82, -1.04),
        (-0.92, -0.44, -0.44),
        0.036,
        0.036,
        6,
        ELF_PALETTE["wood_gold_mid"],
    )
    m.add_cylinder_between(
        (0.0, -0.82, -1.04),
        (+0.92, -0.44, -0.44),
        0.036,
        0.036,
        6,
        ELF_PALETTE["wood_gold_mid"],
    )

    # --- E) 8 Sculpted Elven Railing Posts (height = 1.00 m, Y = 0.00..+1.00) ---
    # 7 bays around 315 deg, leaving a 45 deg entrance gap centered at +Z (front of balcony).
    R_rail = 1.87
    n_posts = 8
    post_angles_deg = [112.5 + k * 45.0 for k in range(n_posts)]
    post_angles_rad = [math.radians(a) for a in post_angles_deg]

    post_profile = [
        (0.066, -0.020),  # anchored into rim
        (0.050,  0.110),  # plinth shoulder
        (0.038,  0.840),  # slender elven shaft
        (0.056,  0.915),  # pale decorative collar bulge
        (0.015,  1.000),  # exact finial tip at Y = +1.000 m
    ]
    post_cols = [
        ELF_PALETTE["wood_dark"],
        ELF_PALETTE["wood_gold"],
        ELF_PALETTE["pale_main"],
        ELF_PALETTE["pale_bright"],
    ]

    for ang in post_angles_rad:
        px = R_rail * math.cos(ang)
        pz = R_rail * math.sin(ang)
        m.add_lathe_y(
            post_profile,
            segments=6,
            band_colors=post_cols,
            center_xz=(px, pz),
            angle_offset=ang,
            cap_bottom=True,
            cap_top=True,
            cap_bottom_color=ELF_PALETTE["wood_deep"],
            cap_top_color=ELF_PALETTE["pale_bright"],
        )

    # --- F) Two Curved Handrails (два поручня) across all 7 bays ---
    # Upper rail at y = 0.935 m (top edge ~0.97 m below 1.00 m finials), lower rail at y = 0.48 m
    rail_steps = 15  # 2 sub-steps per bay -> crisp circular curve
    start_rad = post_angles_rad[0]
    end_rad = post_angles_rad[-1]

    rail_specs = [
        # (center_y, half_width_r, half_height_y, colors)
        (
            0.930,
            0.042,
            0.032,
            [ELF_PALETTE["wood_gold_light"], ELF_PALETTE["pale_main"], ELF_PALETTE["wood_gold"], ELF_PALETTE["wood_warm"]],
        ),
        (
            0.470,
            0.030,
            0.024,
            [ELF_PALETTE["wood_gold"], ELF_PALETTE["wood_gold_mid"], ELF_PALETTE["wood_warm"], ELF_PALETTE["wood_dark"]],
        ),
    ]
    for ry, hr, hy, r_cols in rail_specs:
        r_pts: List[Vec3] = []
        for s_i in range(rail_steps):
            t = s_i / (rail_steps - 1)
            ang = _lerp(start_rad, end_rad, t)
            r_pts.append((R_rail * math.cos(ang), ry, R_rail * math.sin(ang)))
        r_prof = [
            (-hr, 0.0),
            (0.0, -hy),
            (+hr, 0.0),
            (0.0, +hy),
        ]
        per_seg_r = [r_cols for _ in range(rail_steps - 1)]
        _add_profile_along_path(
            m,
            r_pts,
            r_prof,
            band_colors=[r_cols[0]],
            up_hint=(0.0, 1.0, 0.0),
            cap_start=True,
            cap_end=True,
            cap_color=ELF_PALETTE["pale_main"],
            per_segment_colors=per_seg_r,
        )

    # --- G) Decorative Sage-Green Elven Leaf Accents (#8FA88A) on Railing Posts ---
    # Placed symmetrically on entrance & side posts, strictly inside R <= 1.96 m
    leaf_post_indices = (0, 2, 5, 7)
    for idx_p in leaf_post_indices:
        ang = post_angles_rad[idx_p]
        ca, sa = math.cos(ang), math.sin(ang)
        tx, tz = -sa, ca  # tangent around circle
        base_x = (R_rail - 0.02) * ca
        base_z = (R_rail - 0.02) * sa
        for sgn, ly, pitch in ((-1.0, 0.72, 0.35), (+1.0, 0.56, -0.25)):
            ldir = (tx * sgn * 0.80 - ca * 0.30, pitch, tz * sgn * 0.80 - sa * 0.30)
            _add_elven_leaf(
                m,
                origin=(base_x, ly, base_z),
                direction=ldir,
                length=0.20 + 0.03 * n_clamped,
                width=0.085,
                thickness=0.022,
                col_top=ELF_PALETTE["green_light"],
                col_bot=ELF_PALETTE["green_dark"],
            )

    _center_xz_preserve_y(m)
    _scale_around_origin(m, scale)
    return m


# ---------------------------------------------------------------------------
# 2) rope_ladder — Верёвочная лестница (6.00 м вниз, max_y=0, min_y=-6.00)
# ---------------------------------------------------------------------------

def make_rope_ladder(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """2) Elven hanging rope ladder:
    - Length: 6.00 m vertically hanging from top attachment point (max_y = 0.00, min_y = -6.00)
    - 2 vertical ropes Ø0.05 m (r = 0.025 m) spaced 0.40 m apart (x = -0.20, +0.20)
    - 14 wooden rungs Ø0.04 m (r = 0.020 m) with rope lashing collars
    - Origin (0, 0, 0) at top attachment point (max_y = 0.00), centered in X/Z
    - Target ~1200 tris
    """
    m = MeshBuilder("RopeLadder")
    rng = random.Random(seed * 521 + 19)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))

    length = 6.00
    rope_spacing = 0.40
    x_rope = 0.5 * rope_spacing  # 0.20 m
    rope_r = 0.025               # Ø0.05 m
    rung_r = 0.020               # Ø0.04 m
    rung_half_len = 0.265        # 0.53 m total rung length (protrudes cleanly past ropes)
    n_rungs = 14 if count is None else int(_clamp(count, 6, 20))

    # Subtle symmetric hanging wave in Z (zero at seed=0 top/bottom so max_y=0, min_y=-6.00)
    sway_z = 0.012 * n_clamped

    def rope_pos(side: float, t: float) -> Vec3:
        y = -length * t
        env = math.sin(math.pi * t)
        z = sway_z * env * math.sin(2.0 * math.pi * t)
        if abs(tilt_rad) > 1e-6:
            z += length * 0.35 * math.sin(tilt_rad) * (t ** 1.3)
        return (side * x_rope, y, z)

    # --- A) Two Vertical Twisted Hemp Ropes (y = -0.04 .. -5.94, knots reach 0.00 & -6.00) ---
    n_rope_steps = 16  # 15 vertical bands * 6 sides * 2 + 12 caps = 192 tris per rope -> 384 tris
    for side in (-1.0, +1.0):
        pts = [rope_pos(side, i / (n_rope_steps - 1)) for i in range(n_rope_steps)]
        # Keep exact top/bottom clamped so knots define exact 0.00 and -6.00
        pts[0] = (side * x_rope, -0.02, 0.0)
        pts[-1] = (side * x_rope, -length + 0.02, pts[-1][2])
        _add_twisted_rope(m, pts, radius=rope_r, segments=6, flat_caps_y=True)

        # Top attachment eye-knot touching exact max_y = 0.00
        _add_rope_knot_y(
            m,
            cx=side * x_rope,
            cz=0.0,
            y_bot=-0.085,
            y_top=0.000,
            r_mid=0.042,
            r_end=0.022,
            segments=6,
        )
        # Bottom weighted stopper knot touching exact min_y = -6.00
        _add_rope_knot_y(
            m,
            cx=side * x_rope,
            cz=pts[-1][2],
            y_bot=-length,
            y_top=-length + 0.095,
            r_mid=0.040,
            r_end=0.018,
            segments=6,
        )

    # --- B) 14 Golden Elven Wooden Rungs (Ø0.04 m) + 28 Rope Lashing Collars ---
    rung_colors = [
        ELF_PALETTE["wood_gold"],
        ELF_PALETTE["wood_gold_light"],
        ELF_PALETTE["wood_gold_mid"],
        ELF_PALETTE["wood_warm"],
    ]
    for i in range(n_rungs):
        t = _lerp(0.065, 0.935, i / max(1, n_rungs - 1))
        p_left = rope_pos(-1.0, t)
        p_right = rope_pos(+1.0, t)
        ry = 0.5 * (p_left[1] + p_right[1])
        rz = 0.5 * (p_left[2] + p_right[2])

        # Slight natural length/color variation when seed != 0
        extra_len = rng.uniform(-0.008, 0.008) * n_clamped if seed != 0 else 0.0
        hl = rung_half_len + extra_len
        c_rung = rung_colors[(i + (rng.randint(0, 3) if seed != 0 else 0)) % len(rung_colors)]

        # 6-sided wooden rung cylinder (24 tris each -> 14 * 24 = 336 tris)
        # Offset rung slightly toward +Z so rope hugs its back cleanly while staying symmetric
        m.add_cylinder_between(
            (-hl, ry, rz),
            (+hl, ry, rz),
            rung_r,
            rung_r,
            segments=6,
            color=c_rung,
            cap_start=True,
            cap_end=True,
        )

        # Two rope lashing wraps (one at each rope-rung joint: 28 * 12 = 336 tris)
        for side in (-1.0, +1.0):
            kx = side * x_rope
            c_lash = ELF_PALETTE["rope_dark"] if (i % 2 == 0) else ELF_PALETTE["rope_main"]
            # Diagonal-chamfered lashing block hugging both rope and rung
            m.add_box(
                (kx, ry, rz),
                (0.068, 0.066, 0.066),
                c_lash,
            )

    # --- C) Subtle Elven Pale Wood Top Spreader Bar & 4 Sage-Green Leaves ---
    # Pale elven decorative top anchor bar at y = -0.055 tying the two attachment points visually
    m.add_cylinder_between(
        (-x_rope - 0.045, -0.048, 0.0),
        (+x_rope + 0.045, -0.048, 0.0),
        0.022,
        0.022,
        6,
        ELF_PALETTE["pale_main"],
        cap_start=True,
        cap_end=True,
    )
    # 4 tiny symmetric sage-green elven leaves tucked near the top and mid ropes (4 * 8 = 32 tris)
    for side in (-1.0, +1.0):
        for ty, ly_dir in ((0.14, -0.55), (0.48, -0.60)):
            rp = rope_pos(side, ty)
            _add_elven_leaf(
                m,
                origin=(rp[0] - side * 0.01, rp[1], rp[2] + 0.015),
                direction=(-side * 0.55, ly_dir, 0.25),
                length=0.105,
                width=0.042,
                thickness=0.014,
                col_top=ELF_PALETTE["green_light"],
                col_bot=ELF_PALETTE["green_dark"],
            )

    _center_xz_preserve_y(m)
    _scale_around_origin(m, scale)
    return m


# ---------------------------------------------------------------------------
# 3) log_bridge — Мост-бревно (6.00 × 1.20 м, Y=0 настил, min_y=-0.30)
# ---------------------------------------------------------------------------

def make_log_bridge(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """3) Elven 3-log suspension footbridge:
    - Length: 6.00 m along X (-3.00..+3.00), Width: 1.20 m along Z (-0.60..+0.60)
    - Deck made of 3 longitudinal hewn-top golden logs (top walking plane at Y = 0.00,
      rounded undersides down to min_y = -0.30)
    - Side rope railings height 0.90 m (Y = 0.00..+0.90) supported on 6 sculpted posts (3 per side)
    - Origin (0, 0, 0) at center on DECK LEVEL (Y = 0.00), centered in X/Z
    - Target ~1600 tris
    """
    m = MeshBuilder("LogBridge")
    rng = random.Random(seed * 613 + 31)
    n_clamped = _clamp(noise, 0.0, 1.0)

    half_len = 3.00   # Total length = 6.00 m along X
    half_w = 0.60     # Total width = 1.20 m along Z
    log_depth = 0.30  # Logs go from Y = 0.00 down to min_y = -0.30

    # --- A) 3 Longitudinal Hewn-Top Logs (y = -0.30 .. 0.00, x = -3.00 .. +3.00) ---
    # 8-sided cross-section: flat walkable top at y = 0.00, rounded timber belly at y = -0.30
    log_z_centers = (-0.36, 0.00, +0.36)
    n_log_rings = 7  # 6 longitudinal segments per log

    # Cross-section in (u, v) where along +X: u = -Z, v = +Y (u x v = +X)!
    # Let's build explicit rings in 3D directly so winding is crystal clear:
    # Looking from +X back toward -X, CCW in (Y, Z) is:
    # (z, y) going: (+w, 0) -> (+w_top, 0) -> (-w_top, 0) -> ... wait:
    # Check: v0=(x, 0, -z0), v1=(x, 0, +z0), v2=(x, -h, 0):
    # (v1-v0)=(0,0,+2z0), (v2-v0)=(0,-h,+z0) -> cross = (+2*z0*h, 0, 0) -> +X!
    # So CCW when viewed from +X is: top-left(-Z) -> top-right(+Z) -> down(+Z) -> bottom -> up(-Z).
    log_profile_zy = [
        (-0.140,  0.000),  # 0: top-left flat walking edge
        (+0.140,  0.000),  # 1: top-right flat walking edge
        (+0.175, -0.080),  # 2: upper-right shoulder
        (+0.165, -0.195),  # 3: lower-right belly
        (+0.095, -0.280),  # 4: bottom-right curve
        (-0.095, -0.280),  # 5: bottom-left curve
        (-0.165, -0.195),  # 6: lower-left belly
        (-0.175, -0.080),  # 7: upper-left shoulder
    ]
    # Center log reaches exact -0.300; side logs reach -0.295..0.300
    face_cols_by_log = [
        [
            ELF_PALETTE["wood_gold"],       # top flat walking plank face
            ELF_PALETTE["wood_gold_mid"],   # upper-right shoulder
            ELF_PALETTE["wood_warm"],       # right bark
            ELF_PALETTE["wood_dark"],       # bottom-right
            ELF_PALETTE["wood_deep"],       # bottom
            ELF_PALETTE["wood_dark"],       # bottom-left
            ELF_PALETTE["wood_warm"],       # left bark
            ELF_PALETTE["wood_gold_mid"],   # upper-left shoulder
        ],
        [
            ELF_PALETTE["wood_gold_light"],
            ELF_PALETTE["wood_gold"],
            ELF_PALETTE["wood_warm"],
            ELF_PALETTE["wood_dark"],
            ELF_PALETTE["wood_deep"],
            ELF_PALETTE["wood_dark"],
            ELF_PALETTE["wood_warm"],
            ELF_PALETTE["wood_gold"],
        ],
        [
            ELF_PALETTE["wood_gold"],
            ELF_PALETTE["wood_gold_mid"],
            ELF_PALETTE["wood_warm"],
            ELF_PALETTE["wood_dark"],
            ELF_PALETTE["wood_deep"],
            ELF_PALETTE["wood_dark"],
            ELF_PALETTE["wood_warm"],
            ELF_PALETTE["wood_gold_mid"],
        ],
    ]

    for li, zc in enumerate(log_z_centers):
        rings: List[List[Vec3]] = []
        depth_scale = 1.0 / 0.280 * log_depth  # maps -0.280 -> exact -0.300
        for ri in range(n_log_rings):
            t = ri / (n_log_rings - 1)
            x = _lerp(-half_len, +half_len, t)
            # Subtle organic taper/knot ripple on underside ONLY (top stays dead flat at Y=0.00!)
            wobble = 1.0 + 0.035 * n_clamped * math.sin(t * math.pi * 4.0 + li * 1.7 + seed)
            ring: List[Vec3] = []
            for pz, py in log_profile_zy:
                if abs(py) < 1e-6:
                    # Flat top walking deck strictly at Y = 0.00
                    ring.append((x, 0.000, zc + pz))
                else:
                    y_val = max(-log_depth, py * depth_scale * (1.0 if (ri == 0 or ri == n_log_rings - 1) else wobble))
                    if abs(py + 0.280) < 1e-6 and (ri == 0 or ri == n_log_rings - 1 or li == 1):
                        y_val = -log_depth
                    ring.append((x, y_val, zc + pz * (1.0 if (ri == 0 or ri == n_log_rings - 1) else (0.98 + 0.02 * wobble))))
            rings.append(ring)

        per_seg = [face_cols_by_log[li] for _ in range(n_log_rings - 1)]
        m.add_loft_rings(
            rings,
            [ELF_PALETTE["wood_gold"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=ELF_PALETTE["wood_cut"],
            cap_end_color=ELF_PALETTE["wood_cut"],
            per_segment_colors=per_seg,
        )

    # --- B) 3 Under-Deck Cross-Tie Beams & Hemp Lashing Straps ---
    post_xs = (-2.40, 0.00, +2.40)
    for xb in post_xs:
        # Cross-tie beam tucked under logs from y = -0.300 to -0.205, spanning z = -0.575..+0.575
        m.add_box(
            (xb, -0.252, 0.0),
            (0.14, 0.095, 1.15),
            ELF_PALETTE["wood_dark"],
        )
        # Rope lashing collars binding outer logs down onto each cross-tie
        for side_z in (-0.36, +0.36):
            m.add_box(
                (xb, -0.155, side_z),
                (0.065, 0.275, 0.365),
                ELF_PALETTE["rope_dark"],
            )

    # --- C) 6 Sculpted Elven Railing Posts (3 per side, Y = -0.24..+0.90) ---
    # Post centers at z = +-0.545; angle_offset=pi/6 points hex corners along +-Z -> exact +-0.600 (1.20 m)!
    z_post = half_w - 0.055  # 0.545 m
    post_prof = [
        (0.052, -0.240),
        (0.055,  0.020),  # flush collar reaching exact z = +-0.600
        (0.038,  0.740),
        (0.055,  0.815),  # pale elven collar reaching exact z = +-0.600
        (0.015,  0.900),  # exact finial tip at max_y = +0.900 m
    ]
    post_band_cols = [
        ELF_PALETTE["wood_deep"],
        ELF_PALETTE["wood_gold"],
        ELF_PALETTE["pale_main"],
        ELF_PALETTE["pale_bright"],
    ]

    for side_s in (-1.0, +1.0):
        zp = side_s * z_post
        for xb in post_xs:
            m.add_lathe_y(
                post_prof,
                segments=6,
                band_colors=post_band_cols,
                center_xz=(xb, zp),
                angle_offset=math.pi / 6.0,
                cap_bottom=True,
                cap_top=True,
                cap_bottom_color=ELF_PALETTE["wood_deep"],
                cap_top_color=ELF_PALETTE["pale_bright"],
            )
            # Small diagonal wooden knee-brace locking post into deck edge
            m.add_cylinder_between(
                (xb, -0.24, side_s * 0.40),
                (xb, +0.16, side_s * 0.54),
                0.024,
                0.020,
                6,
                ELF_PALETTE["wood_warm"],
            )
            # Rope wrap knot at upper handrail attachment (y = 0.76)
            _add_rope_knot_y(
                m,
                cx=xb,
                cz=zp,
                y_bot=0.730,
                y_top=0.785,
                r_mid=0.050,
                r_end=0.040,
                segments=6,
            )

    # --- D) Side Catenary Rope Railings (Upper + Lower on both sides) ---
    # 2 continuous catenary ropes per side (upper & lower), spanning x = -2.40 .. 0.00 .. +2.40
    # 10 segments per rope (5 per bay) -> smooth realistic elven rope sag!
    bay_steps = 5
    rope_rail_specs = [
        # (y_at_post, sag_mid, rope_radius)
        (0.760, 0.110, 0.024),  # upper main handrail rope
        (0.410, 0.075, 0.019),  # lower safety guide rope
    ]
    for side_s in (-1.0, +1.0):
        zp = side_s * z_post
        for y_post, sag, r_rope in rope_rail_specs:
            r_pts: List[Vec3] = []
            # Bay 1: x = -2.40 -> 0.00, Bay 2: x = 0.00 -> +2.40
            for bay_idx, (xa, xb) in enumerate(((-2.40, 0.00), (0.00, +2.40))):
                start_k = 0 if bay_idx == 0 else 1
                for k in range(start_k, bay_steps + 1):
                    t = k / bay_steps
                    x = _lerp(xa, xb, t)
                    # Smooth parabolic catenary sag: 0 at posts, maximum `sag` at bay center
                    y = y_post - 4.0 * sag * t * (1.0 - t)
                    r_pts.append((x, y, zp))
            _add_twisted_rope(m, r_pts, radius=r_rope, segments=5, flat_caps_y=False)

    # --- E) 6 Subtle Sage-Green Elven Leaf Accents (#8FA88A) on Bridge Posts ---
    for side_s in (-1.0, +1.0):
        zp = side_s * (z_post - 0.02)
        for xb in (-2.40, 0.00, +2.40):
            _add_elven_leaf(
                m,
                origin=(xb, 0.56, zp),
                direction=(0.65 if xb <= 0.0 else -0.65, -0.35, -side_s * 0.35),
                length=0.16,
                width=0.068,
                thickness=0.018,
                col_top=ELF_PALETTE["green_light"],
                col_bot=ELF_PALETTE["green_dark"],
            )

    _center_xz_preserve_y(m)
    _scale_around_origin(m, scale)
    return m


# ---------------------------------------------------------------------------
# 4) hanging_lantern — Фонарь на верёвке (1.20 м + 0.30×0.45×0.30 м, max_y=0)
# ---------------------------------------------------------------------------

def make_hanging_lantern(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """4) Elven hanging rope lantern:
    - Rope: 1.20 m vertically hanging from top attachment point (y = 0.00 down to y = -1.20)
    - Lantern: 0.30 × 0.45 × 0.30 m (y = -1.20 down to min_y = -1.65):
      * Sloped elven pagoda roof lid (крышка) spanning exact 0.30 × 0.30 m
      * 4 tapered wooden corner posts (каркас из 4 стоек) + upper/lower rails
      * 4 faceted warm amber glass panes (#E8C15A) with glowing highlights
      * Stepped wooden base + elven teardrop finial touching exact min_y = -1.65
    - Origin (0, 0, 0) at top attachment point (max_y = 0.00), centered in X/Z
    - Target ~900 tris
    """
    m = MeshBuilder("HangingLantern")
    _ = (seed, count)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))

    rope_len = 1.20
    lantern_h = 0.45
    total_h = rope_len + lantern_h  # 1.65 m (min_y = -1.65)
    half_w = 0.15                   # 0.30 m width & depth

    # --- A) Hanging Twisted Rope (y = 0.00 down to y = -1.20) ---
    n_rope_pts = 15  # 14 vertical segments * 6 sides * 2 + 12 = 180 tris
    rope_pts: List[Vec3] = []
    for i in range(n_rope_pts):
        t = i / (n_rope_pts - 1)
        y = -rope_len * t
        # Tiny symmetric micro-sway only when tilt > 0
        z = (0.18 * math.sin(tilt_rad) * (t ** 1.4)) if abs(tilt_rad) > 1e-6 else 0.0
        rope_pts.append((0.0, y, z))

    lx, lz = rope_pts[-1][0], rope_pts[-1][2]
    _add_twisted_rope(m, rope_pts, radius=0.017, segments=6, flat_caps_y=True)

    # Top attachment knot touching exact max_y = 0.00
    _add_rope_knot_y(
        m,
        cx=0.0,
        cz=0.0,
        y_bot=-0.060,
        y_top=0.000,
        r_mid=0.030,
        r_end=0.015,
        segments=6,
    )
    # Bottom rope lashing knot at lantern suspension point (y = -1.16 .. -1.21)
    _add_rope_knot_y(
        m,
        cx=lx,
        cz=lz,
        y_bot=-1.215,
        y_top=-1.155,
        r_mid=0.030,
        r_end=0.017,
        segments=6,
    )

    # --- B) Lantern Suspension Crown & Elven Pagoda Roof Lid ("крышка") ---
    # Crown spire & neck (y = -1.20 .. -1.265)
    crown_prof = [
        (0.052, -1.270),
        (0.038, -1.245),
        (0.024, -1.225),
        (0.032, -1.210),
        (0.014, -1.200),
    ]
    m.add_lathe_y(
        crown_prof,
        segments=6,
        band_colors=[
            ELF_PALETTE["wood_gold"],
            ELF_PALETTE["pale_main"],
            ELF_PALETTE["wood_gold_light"],
            ELF_PALETTE["pale_bright"],
        ],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=ELF_PALETTE["wood_dark"],
        cap_top_color=ELF_PALETTE["pale_bright"],
    )

    # Sloped chamfered square roof lid (y = -1.260 .. -1.340), outer eaves exact +-0.150 m!
    # Built as a 4-ring loft of 8-point chamfered squares centered at (lx, lz)
    def chamfer_sq_ring(y_val: float, half_span: float, chamfer: float) -> List[Vec3]:
        h = half_span
        c = chamfer
        # CCW when viewed from +Y: (+h,-h+c) -> (+h-c,-h) -> (-h+c,-h) -> (-h,-h+c) -> ...
        pts_xz = [
            ( h,      h - c),
            ( h,     -h + c),
            ( h - c, -h),
            (-h + c, -h),
            (-h,     -h + c),
            (-h,      h - c),
            (-h + c,  h),
            ( h - c,  h),
        ]
        return [(lx + px, y_val, lz + pz) for px, pz in pts_xz]

    roof_rings = [
        chamfer_sq_ring(-1.342, 0.125, 0.018),  # underside soffit
        chamfer_sq_ring(-1.330, half_w, 0.016), # exact 0.30 × 0.30 m outer eave rim
        chamfer_sq_ring(-1.312, half_w, 0.018), # upper eave fascia
        chamfer_sq_ring(-1.262, 0.056, 0.010),  # roof peak joining crown
    ]
    m.add_loft_rings(
        roof_rings,
        [
            ELF_PALETTE["wood_dark"],
            ELF_PALETTE["pale_main"],       # pale elven eave trim
            ELF_PALETTE["wood_gold_mid"],   # sloped golden roof
        ],
        cap_start=True,
        cap_end=True,
        cap_start_color=ELF_PALETTE["wood_deep"],
        cap_end_color=ELF_PALETTE["wood_gold_light"],
    )

    # 4 corner upward-swept elven roof ridge accents (#F0E6C8)
    for sx in (-1.0, +1.0):
        for sz in (-1.0, +1.0):
            m.add_cylinder_between(
                (lx + sx * 0.050, -1.262, lz + sz * 0.050),
                (lx + sx * 0.138, -1.315, lz + sz * 0.138),
                0.010,
                0.012,
                4,
                ELF_PALETTE["pale_bright"],
            )

    # --- C) Lantern Frame: 4 Tapered Corner Posts + Upper & Lower Frame Rails ---
    y_top_ch = -1.336
    y_bot_ch = -1.568
    c_top = 0.104   # corner post offset at top
    c_bot = 0.088   # slight graceful inward taper toward bottom

    for sx in (-1.0, +1.0):
        for sz in (-1.0, +1.0):
            p_bot = (lx + sx * c_bot, y_bot_ch, lz + sz * c_bot)
            p_mid = (lx + sx * _lerp(c_bot, c_top, 0.52), _lerp(y_bot_ch, y_top_ch, 0.52), lz + sz * _lerp(c_bot, c_top, 0.52))
            p_top = (lx + sx * c_top, y_top_ch, lz + sz * c_top)
            _add_tube_along_path(
                m,
                [p_bot, p_mid, p_top],
                radii=[0.014, 0.011, 0.014],
                segments=6,
                band_colors=[ELF_PALETTE["wood_warm"], ELF_PALETTE["wood_gold"]],
                cap_start=True,
                cap_end=True,
                cap_start_color=ELF_PALETTE["wood_deep"],
                cap_end_color=ELF_PALETTE["wood_dark"],
            )

    # Upper & lower horizontal wooden frame rails connecting the 4 corner posts
    for y_rail, c_r, col_r in (
        (y_top_ch - 0.008, c_top, ELF_PALETTE["wood_gold_light"]),
        (y_bot_ch + 0.008, c_bot, ELF_PALETTE["wood_warm"]),
    ):
        # 4 sides around chamber
        m.add_box((lx, y_rail, lz + c_r), (2.0 * c_r, 0.020, 0.020), col_r)
        m.add_box((lx, y_rail, lz - c_r), (2.0 * c_r, 0.020, 0.020), col_r)
        m.add_box((lx + c_r, y_rail, lz), (0.020, 0.020, 2.0 * c_r), col_r)
        m.add_box((lx - c_r, y_rail, lz), (0.020, 0.020, 2.0 * c_r), col_r)

    # --- D) 4 Glowing Faceted Amber Glass Panes (#E8C15A) ---
    # Each pane is a watertight 3D beveled glowing slab inset cleanly between the 4 posts!
    y_g_bot = y_bot_ch + 0.016
    y_g_top = y_top_ch - 0.016
    y_g_mid = 0.5 * (y_g_bot + y_g_top)

    # Pane normal directions: +Z, -Z, +X, -X
    pane_axes = [
        ((0.0, 0.0, +1.0), (+1.0, 0.0, 0.0)),  # +Z face: u=+X, out=+Z
        ((0.0, 0.0, -1.0), (-1.0, 0.0, 0.0)),  # -Z face: u=-X, out=-Z
        ((+1.0, 0.0, 0.0), (0.0, 0.0, -1.0)),  # +X face: u=-Z, out=+X
        ((-1.0, 0.0, 0.0), (0.0, 0.0, +1.0)),  # -X face: u=+Z, out=-X
    ]
    for out_n, side_u in pane_axes:
        # Outer tapered glass perimeter sitting neatly inside posts
        wb = c_bot - 0.010  # 0.078 m
        wt = c_top - 0.010  # 0.094 m
        d_in = 0.072        # back plane inside chamber
        d_mid = 0.088       # beveled glass outer rim
        d_hi = 0.096        # raised luminous center facet

        def pt_face(u_off: float, y_v: float, d_out: float) -> Vec3:
            # Slight taper in outward depth matching posts
            t_y = (y_v - y_g_bot) / (y_g_top - y_g_bot)
            d_adj = d_out + _lerp(-0.008, +0.008, t_y)
            return (
                lx + out_n[0] * d_adj + side_u[0] * u_off,
                y_v,
                lz + out_n[2] * d_adj + side_u[2] * u_off,
            )

        # Back ring (CCW when looking from +out_n: u_bot_left -> u_bot_right -> u_top_right -> u_top_left)
        # Check: (side_u) x (+Y) = out_n!
        # Let's verify for +Z: side_u=(+1,0,0), up=(0,1,0) -> (+1,0,0)x(0,1,0) = (0,0,+1) = out_n! YES!
        ring_back = [
            pt_face(-wb, y_g_bot, d_in),
            pt_face(+wb, y_g_bot, d_in),
            pt_face(+wt, y_g_top, d_in),
            pt_face(-wt, y_g_top, d_in),
        ]
        ring_rim = [
            pt_face(-wb, y_g_bot, d_mid),
            pt_face(+wb, y_g_bot, d_mid),
            pt_face(+wt, y_g_top, d_mid),
            pt_face(-wt, y_g_top, d_mid),
        ]
        ring_glow = [
            pt_face(-wb * 0.56, _lerp(y_g_bot, y_g_top, 0.18), d_hi),
            pt_face(+wb * 0.56, _lerp(y_g_bot, y_g_top, 0.18), d_hi),
            pt_face(+wt * 0.56, _lerp(y_g_bot, y_g_top, 0.82), d_hi),
            pt_face(-wt * 0.56, _lerp(y_g_bot, y_g_top, 0.82), d_hi),
        ]
        # Loft back -> rim -> bright glowing center face (watertight, 24 tris per pane!)
        m.add_loft_rings(
            [ring_back, ring_rim, ring_glow],
            [ELF_PALETTE["fire_warm"], ELF_PALETTE["fire_main"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=ELF_PALETTE["fire_warm"],
            cap_end_color=ELF_PALETTE["fire_bright"],
        )

    # --- E) Stepped Lantern Base & Elven Teardrop Finial (exact min_y = -1.65) ---
    base_rings = [
        chamfer_sq_ring(-1.588, 0.095, 0.018),
        chamfer_sq_ring(-1.568, 0.114, 0.020),
        chamfer_sq_ring(-1.556, 0.104, 0.018),
    ]
    m.add_loft_rings(
        base_rings,
        [ELF_PALETTE["wood_dark"], ELF_PALETTE["pale_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=ELF_PALETTE["wood_deep"],
        cap_end_color=ELF_PALETTE["wood_gold"],
    )

    # Graceful underside teardrop finial reaching exact min_y = -1.650
    finial_prof = [
        (0.010, -total_h),     # exact min_y = -1.650
        (0.028, -1.622),
        (0.018, -1.602),
        (0.044, -1.586),
    ]
    m.add_lathe_y(
        finial_prof,
        segments=8,
        band_colors=[
            ELF_PALETTE["pale_bright"],
            ELF_PALETTE["wood_gold_light"],
            ELF_PALETTE["wood_warm"],
        ],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=ELF_PALETTE["pale_bright"],
        cap_top_color=ELF_PALETTE["wood_dark"],
    )

    # --- F) 4 Delicate Sage-Green Elven Leaves (#8FA88A) at Rope-to-Lantern Knot ---
    for k in range(4):
        ang = math.radians(45.0 + k * 90.0)
        ca, sa = math.cos(ang), math.sin(ang)
        _add_elven_leaf(
            m,
            origin=(lx + ca * 0.020, -1.175, lz + sa * 0.020),
            direction=(ca * 0.78, -0.58, sa * 0.78),
            length=0.088 + 0.012 * n_clamped,
            width=0.036,
            thickness=0.012,
            col_top=ELF_PALETTE["green_light"],
            col_bot=ELF_PALETTE["green_dark"],
        )

    _center_xz_preserve_y(m)
    _scale_around_origin(m, scale)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Per-Component Volume, Holes, Normals, Origin)
# ---------------------------------------------------------------------------

def validate_elf_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    origin_mode: str,
    min_tris: int = 800,
    max_tris: int = 2000,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 holes,
    0 inverted/bad normals, 0 zero-area tris, exact origin rule, XZ centering,
    800–2000 tri budget, and glTF COLOR_0 without UVs/textures.

    origin_mode:
      - "deck_negative": deck at Y=0, structure extends below (min_y < -0.10, max_y > 0.10)
      - "hanging": top attachment at max_y = 0.0, hangs down (min_y < -0.50)
    """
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

    if origin_mode == "hanging":
        y_ok = abs(bmax[1]) < 1e-5 and bmin[1] < -0.50
    else:
        y_ok = bmin[1] < -0.10 and bmax[1] > 0.10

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
        "has_textures": has_textures,
        "ok": ok,
    }


# (generator_fn, origin_mode)
ELF_GENERATORS: Dict[str, Tuple[Callable[..., MeshBuilder], str]] = {
    "elf_platform": (make_elf_platform, "deck_negative"),
    "rope_ladder": (make_rope_ladder, "hanging"),
    "log_bridge": (make_log_bridge, "deck_negative"),
    "hanging_lantern": (make_hanging_lantern, "hanging"),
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
    gen_fn, _ = ELF_GENERATORS[prop_type]
    mesh = gen_fn(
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
        description="Generate 4 low-poly elven structure .glb models (Batch D2)."
    )
    parser.add_argument(
        "--type",
        choices=list(ELF_GENERATORS.keys()),
        help="Single elf model type to generate.",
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
        help="Generate all 4 Batch D2 models into props/elf/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: ../props/elf).",
    )
    args, _ = parser.parse_known_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_out_dir = Path(__file__).resolve().parent.parent / "props" / "elf"
    out_dir = args.out_dir if args.out_dir is not None else default_out_dir

    targets = list(ELF_GENERATORS.keys()) if args.all else [args.type]
    custom_params = (
        args.seed != 0
        or abs(args.scale - 1.0) > 1e-6
        or abs(args.noise - 0.35) > 1e-6
        or args.count is not None
        or abs(args.tilt) > 1e-6
    )
    min_tris = 1 if custom_params else 800
    max_tris = 20000 if custom_params else 2000
    all_ok = True

    print(
        f"{'Модель':<16} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'Диапазон Y, м':<15} {'cx,cz':>11} {'Объём':>9} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Норм':>4} {'OK':>3}"
    )
    print("-" * 114)

    for name in targets:
        _, origin_mode = ELF_GENERATORS[name]
        out_file = (
            args.out
            if (not args.all and args.out is not None)
            else (out_dir / f"{name}.glb")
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
        rep = validate_elf_mesh(
            name,
            mesh,
            glb_bytes,
            origin_mode=origin_mode,
            min_tris=min_tris,
            max_tris=max_tris,
        )
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        bmax = rep["bmax"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        yrange_s = f"{bmin[1]:+.2f}..{bmax[1]:+.2f}"
        cxz_s = f"{cx:+.3f},{cz:+.3f}"
        ok_s = "OK" if rep["ok"] else "FAIL"
        print(
            f"{name:<16} {rep['tris']:>6} {dims_s:<22} "
            f"{yrange_s:<15} {cxz_s:>11} {rep['signed_vol']:>9.4f} "
            f"{rep['num_parts']:>5} {rep['inverted_parts']:>4} "
            f"{rep['boundary_edges']:>4} {rep['bad_normal_tris']:>4} {ok_s:>3}"
        )
        if not rep["ok"]:
            all_ok = False
            print(f"  [!] Validation detail for {name}: {rep}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
