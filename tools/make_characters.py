#!/usr/bin/env python3
"""Procedural low-poly character generator (Batch G1) for giant-tree game.

Generates 5 watertight, flat-shaded .glb character models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing NEGATIVE Z (-Z, Roblox LookVector standard),
origin at center of base (min_y = 0.0, center X = 0.0, center Z = 0.0), saved in
props/characters/:

  1) wizard_stand — Колдун (стоит): body ~1.35 m, hat tip 1.55 m, ~3200 tris
  2) wizard_sit   — Колдун (сидит): 0.90 x 1.05 x 0.80 m, ~3000 tris
  3) beaver_01    — Бобёр 1/3: standing gnawing beaver, H 0.75 m, ~1800 tris
  4) beaver_02    — Бобёр 2/3: chubby tilted-head beaver, H 0.70 m, ~1700 tris
  5) beaver_03    — Бобёр 3/3: tall lanky winding-up beaver, H 0.85 m, ~1700 tris

Reuses MeshBuilder and math/export utilities from make_prop.py.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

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
# Character Palettes (sRGB hex -> linear RGB for glTF COLOR_0)
# ---------------------------------------------------------------------------

WIZARD_PAL: Dict[str, ColorRGB] = {
    # Robe: #3A3550 / #4E4568 (dark indigo-violet) + harmonious depth/trim shades
    "robe_deep": hex_to_linear("#29253B"),
    "robe_dark": hex_to_linear("#3A3550"),
    "robe_mid": hex_to_linear("#443D5C"),
    "robe_light": hex_to_linear("#4E4568"),
    "robe_trim": hex_to_linear("#625782"),
    "robe_gold": hex_to_linear("#B89E68"),
    # Hat: #2F2A44
    "hat_deep": hex_to_linear("#231F34"),
    "hat_main": hex_to_linear("#2F2A44"),
    "hat_light": hex_to_linear("#3C3657"),
    "hat_band": hex_to_linear("#4E4568"),
    # Shadowed head interior under hat brim
    "face_shadow": hex_to_linear("#191626"),
    "face_deep": hex_to_linear("#120F1C"),
    # Beard & mustache: #D8D2C4
    "beard_hi": hex_to_linear("#E6E1D5"),
    "beard_main": hex_to_linear("#D8D2C4"),
    "beard_shade": hex_to_linear("#C4BEB0"),
    "beard_deep": hex_to_linear("#ADA799"),
    # Skin (nose tip & mittens): #C99A78
    "skin_hi": hex_to_linear("#D6A988"),
    "skin_main": hex_to_linear("#C99A78"),
    "skin_shade": hex_to_linear("#B28363"),
    # Boots
    "boot_dark": hex_to_linear("#3D2D22"),
    "boot_main": hex_to_linear("#523C2C"),
    # Staff wood: #6B4E32
    "staff_deep": hex_to_linear("#4F3923"),
    "staff_dark": hex_to_linear("#5D432A"),
    "staff_main": hex_to_linear("#6B4E32"),
    "staff_light": hex_to_linear("#7E5E3E"),
    # Crystal (glowing bright vertex colors): #7FE3C0
    "crystal_core": hex_to_linear("#B8F7E2"),
    "crystal_hi": hex_to_linear("#96EED0"),
    "crystal_main": hex_to_linear("#7FE3C0"),
    "crystal_shade": hex_to_linear("#5CC8A4"),
    # Glowing eyes: #E8E0A0
    "eye_glow": hex_to_linear("#E8E0A0"),
    "eye_hi": hex_to_linear("#F6F0BE"),
}

BEAVER_PAL: Dict[str, ColorRGB] = {
    # Fur: #8A5A3A / #A06A45
    "fur_deep": hex_to_linear("#6E462C"),
    "fur_dark": hex_to_linear("#7E5134"),
    "fur_main": hex_to_linear("#8A5A3A"),
    "fur_mid": hex_to_linear("#966240"),
    "fur_light": hex_to_linear("#A06A45"),
    "fur_hi": hex_to_linear("#B07852"),
    # Belly (lighter): #C0A183
    "belly_hi": hex_to_linear("#CEB296"),
    "belly_main": hex_to_linear("#C0A183"),
    "belly_shade": hex_to_linear("#AC8E71"),
    # Tail: #5E4630 (with scaly checkerboard facet contrast)
    "tail_deep": hex_to_linear("#493523"),
    "tail_dark": hex_to_linear("#543E2A"),
    "tail_main": hex_to_linear("#5E4630"),
    "tail_light": hex_to_linear("#6D5239"),
    # Paws / inner ears
    "paw_dark": hex_to_linear("#5A422E"),
    "paw_main": hex_to_linear("#6C4F37"),
    "ear_inner": hex_to_linear("#64432F"),
    # Teeth: #F0EAD8
    "tooth_hi": hex_to_linear("#F8F4E8"),
    "tooth_main": hex_to_linear("#F0EAD8"),
    "tooth_shade": hex_to_linear("#DDD6C2"),
    # Nose & eyes: #2A2018
    "dark_feature": hex_to_linear("#2A2018"),
    "dark_deep": hex_to_linear("#1E1711"),
    "dark_hi": hex_to_linear("#3A2E23"),
}


# ---------------------------------------------------------------------------
# Feature Tracking Wrapper (for programmatic -Z / +Z orientation verification)
# ---------------------------------------------------------------------------

class FeatureTracker:
    """Tracks vertex index ranges for named character parts (eyes, nose, teeth, tail)."""

    def __init__(self) -> None:
        self.ranges: Dict[str, List[Tuple[int, int]]] = defaultdict(list)

    def mark(self, m: MeshBuilder, tag: str, start_idx: int) -> None:
        end_idx = len(m.positions)
        if end_idx > start_idx:
            self.ranges[tag].append((start_idx, end_idx))

    def z_stats(self, m: MeshBuilder, tag: str) -> Optional[Tuple[float, float, float]]:
        """Return (min_z, mean_z, max_z) for vertices tagged with `tag`, or None."""
        zs: List[float] = []
        for s, e in self.ranges.get(tag, []):
            for i in range(s, e):
                zs.append(m.positions[i][2])
        if not zs:
            return None
        return (min(zs), sum(zs) / len(zs), max(zs))


# ---------------------------------------------------------------------------
# Math & Transform Helpers
# ---------------------------------------------------------------------------

def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _xform_local(
    p: Vec3,
    center: Vec3 = (0.0, 0.0, 0.0),
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> Vec3:
    """Rotate around local origin (Z -> X -> Y) then translate to `center`."""
    q = p
    if abs(rz) > 1e-9:
        q = rot_z(q, rz)
    if abs(rx) > 1e-9:
        q = rot_x(q, rx)
    if abs(ry) > 1e-9:
        q = rot_y(q, ry)
    return (q[0] + center[0], q[1] + center[1], q[2] + center[2])


def _recompute_flat_normals(m: MeshBuilder) -> None:
    """Recompute exact per-triangle flat normals after global transforms."""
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


def _rotate_y_180(m: MeshBuilder) -> None:
    """Rotate entire mesh 180 deg around Y axis: (x, y, z) -> (-x, y, -z)."""
    m.positions = [(-x, y, -z) for x, y, z in m.positions]
    _recompute_flat_normals(m)


def _scale_to_height(m: MeshBuilder, target_y: float) -> None:
    """Uniformly scale mesh so height == target_y, min_y = 0, centered in X/Z."""
    bmin, bmax = m.bounds()
    dy = bmax[1] - bmin[1]
    if dy < 1e-9:
        return
    s = target_y / dy
    cx = 0.5 * (bmin[0] + bmax[0])
    cz = 0.5 * (bmin[2] + bmax[2])
    y0 = bmin[1]
    m.positions = [((x - cx) * s, (y - y0) * s, (z - cz) * s) for x, y, z in m.positions]
    _recompute_flat_normals(m)


# ---------------------------------------------------------------------------
# Guaranteed-Watertight Character Primitives (Outward Normals, Positive Volume)
# ---------------------------------------------------------------------------

def add_ellipsoid(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    seg_u: int = 12,
    seg_v: int = 8,
    color: ColorRGB | Callable[[float, float, float, int, int], ColorRGB] = (0.5, 0.5, 0.5),
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
    deform: Optional[Callable[[float, float, float], Vec3]] = None,
    angle_offset: float = 0.0,
) -> None:
    """Add a watertight UV ellipsoid with exact outward winding.

    `color` may be a constant ColorRGB or a callable(nx, ny, nz, iv, iu) -> ColorRGB
    where (nx, ny, nz) is the unit sphere normal in local coordinates.
    `deform`, if provided, maps local unrotated point (x, y, z) -> (x', y', z').
    """
    rad_x, rad_y, rad_z = radii
    is_fn = callable(color)

    def xform(p: Vec3) -> Vec3:
        q = deform(p[0], p[1], p[2]) if deform is not None else p
        return _xform_local(q, center, rx=rx, ry=ry, rz=rz)

    def pick_col(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        if is_fn:
            return color(nx, ny, nz, iv, iu)  # type: ignore[operator]
        return color  # type: ignore[return-value]

    south = xform((0.0, -rad_y, 0.0))
    north = xform((0.0, +rad_y, 0.0))

    rings: List[List[Vec3]] = []
    ring_dirs: List[List[Vec3]] = []
    for iv in range(1, seg_v):
        phi = -0.5 * math.pi + (math.pi * iv) / seg_v
        c_phi = math.cos(phi)
        s_phi = math.sin(phi)
        ring: List[Vec3] = []
        dirs: List[Vec3] = []
        for iu in range(seg_u):
            theta = angle_offset - (2.0 * math.pi * iu) / seg_u
            nx = c_phi * math.cos(theta)
            ny = s_phi
            nz = c_phi * math.sin(theta)
            ring.append(xform((nx * rad_x, ny * rad_y, nz * rad_z)))
            dirs.append((nx, ny, nz))
        rings.append(ring)
        ring_dirs.append(dirs)

    # South cap: (south, ring0[jn], ring0[j]) -> outward -Y
    r0 = rings[0]
    d0 = ring_dirs[0]
    for j in range(seg_u):
        jn = (j + 1) % seg_u
        nx = 0.5 * (d0[j][0] + d0[jn][0])
        ny = -0.5 + 0.5 * d0[j][1]
        nz = 0.5 * (d0[j][2] + d0[jn][2])
        m.add_tri(south, r0[jn], r0[j], pick_col(nx, ny, nz, 0, j))

    # Middle latitude bands: (ra[j], ra[jn], rb[jn], rb[j]) -> outward
    for iv in range(len(rings) - 1):
        ra, rb = rings[iv], rings[iv + 1]
        da, db = ring_dirs[iv], ring_dirs[iv + 1]
        for j in range(seg_u):
            jn = (j + 1) % seg_u
            nx = 0.25 * (da[j][0] + da[jn][0] + db[j][0] + db[jn][0])
            ny = 0.5 * (da[j][1] + db[j][1])
            nz = 0.25 * (da[j][2] + da[jn][2] + db[j][2] + db[jn][2])
            m.add_quad(ra[j], ra[jn], rb[jn], rb[j], pick_col(nx, ny, nz, iv + 1, j))

    # North cap: (north, rtop[j], rtop[jn]) -> outward +Y
    rt = rings[-1]
    dt = ring_dirs[-1]
    for j in range(seg_u):
        jn = (j + 1) % seg_u
        nx = 0.5 * (dt[j][0] + dt[jn][0])
        ny = 0.5 + 0.5 * dt[j][1]
        nz = 0.5 * (dt[j][2] + dt[jn][2])
        m.add_tri(north, rt[j], rt[jn], pick_col(nx, ny, nz, seg_v - 1, j))


def add_tapered_box(
    m: MeshBuilder,
    center: Vec3,
    size_bot: Tuple[float, float],
    size_top: Tuple[float, float],
    height: float,
    color: ColorRGB,
    top_color: Optional[ColorRGB] = None,
    bot_color: Optional[ColorRGB] = None,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Add a watertight tapered 6-face box centered at `center` along local Y."""
    hxb, hzb = size_bot[0] * 0.5, size_bot[1] * 0.5
    hxt, hzt = size_top[0] * 0.5, size_top[1] * 0.5
    hy = height * 0.5

    local_pts = [
        (-hxb, -hy, -hzb),  # 0
        (+hxb, -hy, -hzb),  # 1
        (+hxt, +hy, -hzt),  # 2
        (-hxt, +hy, -hzt),  # 3
        (-hxb, -hy, +hzb),  # 4
        (+hxb, -hy, +hzb),  # 5
        (+hxt, +hy, +hzt),  # 6
        (-hxt, +hy, +hzt),  # 7
    ]
    pts = [_xform_local(p, center, rx=rx, ry=ry, rz=rz) for p in local_pts]
    c_top = top_color if top_color is not None else color
    c_bot = bot_color if bot_color is not None else color

    m.add_quad(pts[4], pts[5], pts[6], pts[7], color)  # +Z
    m.add_quad(pts[1], pts[0], pts[3], pts[2], color)  # -Z
    m.add_quad(pts[5], pts[1], pts[2], pts[6], color)  # +X
    m.add_quad(pts[0], pts[4], pts[7], pts[3], color)  # -X
    m.add_quad(pts[7], pts[6], pts[2], pts[3], c_top)  # +Y
    m.add_quad(pts[0], pts[1], pts[5], pts[4], c_bot)  # -Y


def _compute_frames(
    pts: Sequence[Vec3],
    up_hint: Optional[Vec3] = None,
) -> List[Tuple[Vec3, Vec3, Vec3]]:
    """Right-handed parallel-transport frames (u, v, w) with u x v = w."""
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
        u_proj = v_sub(u, v_scale(wi, v_dot(u, wi)))
        if v_len(u_proj) < 1e-7:
            ref_i = (0.0, 1.0, 0.0) if abs(wi[1]) < 0.92 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(ref_i, wi))
        else:
            u = v_norm(u_proj)
        v = v_cross(wi, u)
        frames.append((u, v, wi))
    return frames


def add_curved_tube(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    radii: Sequence[Tuple[float, float]] | Sequence[float],
    segments: int,
    band_colors: Sequence[ColorRGB],
    cap_start: bool = True,
    cap_end: bool = True,
    apex_start: Optional[Vec3] = None,
    apex_end: Optional[Vec3] = None,
    cap_start_color: Optional[ColorRGB] = None,
    cap_end_color: Optional[ColorRGB] = None,
    per_segment_colors: Optional[Sequence[Sequence[ColorRGB]]] = None,
    up_hint: Optional[Vec3] = None,
    angle_offset: float = 0.0,
) -> None:
    """Sweep a circular or elliptical cross-section along 3D polyline `pts`.

    Supports optional pointed `apex_start` / `apex_end` for watertight cone tips.
    """
    n = len(pts)
    if n < 2:
        return
    r_pairs: List[Tuple[float, float]] = [
        (r[0], r[1]) if isinstance(r, tuple) else (float(r), float(r))
        for r in radii
    ]
    frames = _compute_frames(pts, up_hint=up_hint)
    rings: List[List[Vec3]] = []
    for i in range(n):
        p = pts[i]
        ru, rv = r_pairs[i]
        u, v, _ = frames[i]
        ring: List[Vec3] = []
        for j in range(segments):
            theta = angle_offset + (2.0 * math.pi * j) / segments
            off = v_add(v_scale(u, ru * math.cos(theta)), v_scale(v, rv * math.sin(theta)))
            ring.append(v_add(p, off))
        rings.append(ring)

    m.add_loft_rings(
        rings,
        band_colors,
        cap_start=(cap_start and apex_start is None),
        cap_end=(cap_end and apex_end is None),
        cap_start_color=cap_start_color,
        cap_end_color=cap_end_color,
        per_segment_colors=per_segment_colors,
    )

    if apex_start is not None:
        c0 = cap_start_color if cap_start_color is not None else band_colors[0]
        r0 = rings[0]
        for j in range(segments):
            jn = (j + 1) % segments
            # Outward toward -w: (apex_start, r0[jn], r0[j])
            m.add_tri(apex_start, r0[jn], r0[j], c0)

    if apex_end is not None:
        c1 = cap_end_color if cap_end_color is not None else band_colors[-1]
        rt = rings[-1]
        for j in range(segments):
            jn = (j + 1) % segments
            # Outward toward +w: (apex_end, rt[j], rt[jn])
            m.add_tri(apex_end, rt[j], rt[jn], c1)


def add_crystal_octahedron(
    m: MeshBuilder,
    center: Vec3,
    diameter: float = 0.12,
    height: float = 0.17,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Add a crisp beveled glowing magic crystal octahedron (Ø0.12 m, watertight)."""
    r = diameter * 0.5
    hy = height * 0.5
    girdle_h = height * 0.08

    # 8-point octagonal girdle (alternating major corners at r and beveled corners at 0.84*r)
    # Gives a jewel-cut octahedron silhouette that pops in flat shading!
    ring_lo: List[Vec3] = []
    ring_hi: List[Vec3] = []
    segs = 8
    for j in range(segs):
        theta = -(2.0 * math.pi * j) / segs + math.pi / 8.0
        rr = r if j % 2 == 0 else r * 0.86
        x = rr * math.cos(theta)
        z = rr * math.sin(theta)
        ring_lo.append(_xform_local((x, -girdle_h, z), center, rx=rx, ry=ry, rz=rz))
        ring_hi.append(_xform_local((x, +girdle_h, z), center, rx=rx, ry=ry, rz=rz))

    bot_tip = _xform_local((0.0, -hy, 0.0), center, rx=rx, ry=ry, rz=rz)
    top_tip = _xform_local((0.0, +hy, 0.0), center, rx=rx, ry=ry, rz=rz)

    c_hi = WIZARD_PAL["crystal_hi"]
    c_core = WIZARD_PAL["crystal_core"]
    c_main = WIZARD_PAL["crystal_main"]
    c_shade = WIZARD_PAL["crystal_shade"]

    for j in range(segs):
        jn = (j + 1) % segs
        # Girdle band
        m.add_quad(
            ring_lo[j],
            ring_lo[jn],
            ring_hi[jn],
            ring_hi[j],
            c_core if j % 2 == 0 else c_hi,
        )
        # Upper pyramid facets
        m.add_tri(top_tip, ring_hi[j], ring_hi[jn], c_hi if j % 2 == 0 else c_main)
        # Lower pyramid facets
        m.add_tri(bot_tip, ring_lo[jn], ring_lo[j], c_main if j % 2 == 0 else c_shade)


# ---------------------------------------------------------------------------
# Shared Wizard Sub-Assemblies (Head, Hat, Beard, Mustache Braids, Mittens, Staff)
# Facing NEGATIVE Z (-Z)! Right side is +X, Left side is -X.
# ---------------------------------------------------------------------------

def _add_wizard_head_hat_beard(
    m: MeshBuilder,
    ft: FeatureTracker,
    head_y: float,
    head_z: float = 0.0,
    hat_tip_y: float = 1.55,
    beard_bottom_y: float = 0.56,
    beard_forward_z: float = -0.05,
) -> None:
    """Build the iconic wizard head, shadowed face, nose, glowing eyes, lush beard,
    two braided mustache pigtails, and wide Ø0.55 m crooked hat — all facing -Z."""
    P = WIZARD_PAL

    # 1) Shadowed Head Sphere (deep shadow so only nose & glowing eyes pop out!)
    head_r = 0.145
    add_ellipsoid(
        m,
        center=(0.0, head_y, head_z),
        radii=(head_r, head_r * 1.04, head_r * 0.98),
        seg_u=12,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: P["face_deep"] if nz < -0.15 else P["face_shadow"],
    )

    # 2) Nose tip (#C99A78) peeking clearly out from under the brim in -Z
    s_nose = len(m.positions)
    nose_y = head_y - 0.018
    nose_z = head_z - head_r * 1.18
    add_ellipsoid(
        m,
        center=(0.0, nose_y, nose_z),
        radii=(0.034, 0.030, 0.048),
        seg_u=10,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: (
            P["skin_hi"] if ny > 0.20 else (P["skin_shade"] if ny < -0.35 else P["skin_main"])
        ),
        rx=-0.16,  # slightly hooked/bulbous wizard nose tip
    )
    ft.mark(m, "nose", s_nose)

    # 3) Two Glowing Eyes (#E8E0A0) tucked in the shadow right under the brim (z < 0)
    s_eyes = len(m.positions)
    eye_y = head_y + 0.010
    eye_z = head_z - head_r * 1.00
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.054, eye_y, eye_z),
            radii=(0.022, 0.020, 0.018),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["eye_hi"] if nz < -0.25 else P["eye_glow"],
            ry=sx * 0.18,
        )
    ft.mark(m, "eyes", s_eyes)

    # 4) Lush Beard Cone (from chin down to waist, curving gently forward in -Z)
    beard_top_y = head_y - 0.058
    beard_h = max(0.24, beard_top_y - beard_bottom_y)
    # Central beard body (curved cone down to tip)
    b_pts: List[Vec3] = []
    b_radii: List[Tuple[float, float]] = []
    n_b = 6
    for i in range(n_b):
        t = i / (n_b - 1)  # 0 at chin -> 1 near bottom tip
        by = _lerp(beard_top_y, beard_bottom_y + 0.03, t)
        bz = head_z - 0.095 + beard_forward_z * math.sin(t * math.pi * 0.85) - 0.032 * math.sin(t * math.pi)
        # Wide at jaw/upper chest, tapering to a classic wizard point
        ru = _lerp(0.132, 0.024, t ** 1.15) * (1.0 + 0.10 * math.sin(t * math.pi))
        rv = _lerp(0.082, 0.020, t ** 1.15)
        b_pts.append((0.0, by, bz))
        b_radii.append((ru, rv))

    b_tip = (0.0, beard_bottom_y, b_pts[-1][2] - 0.012)
    b_seg_cols: List[List[ColorRGB]] = []
    for band in range(n_b - 1):
        row = []
        for j in range(10):
            if (j + band) % 3 == 0:
                row.append(P["beard_hi"])
            elif (j + band) % 3 == 1:
                row.append(P["beard_main"])
            else:
                row.append(P["beard_shade"])
        b_seg_cols.append(row)

    add_curved_tube(
        m,
        b_pts,
        b_radii,
        segments=10,
        band_colors=[P["beard_main"]],
        per_segment_colors=b_seg_cols,
        cap_start=True,
        cap_end=False,
        apex_end=b_tip,
        cap_start_color=P["beard_shade"],
        cap_end_color=P["beard_hi"],
        up_hint=(0.0, 0.0, -1.0),
    )

    # 4 layered sculpting beard locks (fluffy side & front beard tufts)
    lock_specs = [
        # (x_start, x_end, z_extra, len_frac, r_start, col_main, col_hi)
        (-0.082, -0.052, -0.018, 0.78, 0.048, P["beard_main"], P["beard_hi"]),
        (+0.082, +0.052, -0.018, 0.78, 0.048, P["beard_main"], P["beard_hi"]),
        (-0.038, -0.020, -0.042, 0.88, 0.050, P["beard_hi"], P["beard_main"]),
        (+0.038, +0.020, -0.042, 0.88, 0.050, P["beard_hi"], P["beard_main"]),
    ]
    for xs, xe, z_ex, l_frac, r0, cm, ch in lock_specs:
        l_pts: List[Vec3] = []
        l_rads: List[Tuple[float, float]] = []
        l_bot = beard_top_y - beard_h * l_frac
        for i in range(4):
            t = i / 3.0
            lx = _lerp(xs, xe, t) + (0.012 if xs > 0 else -0.012) * math.sin(t * math.pi)
            ly = _lerp(beard_top_y - 0.01, l_bot + 0.025, t)
            lz = head_z - 0.105 + z_ex - 0.025 * math.sin(t * math.pi) + beard_forward_z * t * 0.7
            rr = _lerp(r0, 0.014, t)
            l_pts.append((lx, ly, lz))
            l_rads.append((rr, rr * 0.78))
        l_tip = (xe, l_bot, l_pts[-1][2] - 0.006)
        add_curved_tube(
            m,
            l_pts,
            l_rads,
            segments=6,
            band_colors=[ch, cm, P["beard_shade"]],
            cap_start=True,
            cap_end=False,
            apex_end=l_tip,
            cap_start_color=P["beard_shade"],
            cap_end_color=ch,
            up_hint=(0.0, 0.0, -1.0),
        )

    # 5) Mustache with TWO BRAIDED PIGTAILS (усы двумя косичками) sweeping clearly outward from under nose!
    for sx in (-1.0, 1.0):
        # Upper sweeping mustache wing sitting just beneath the exposed nose tip
        wing_pts = [
            (sx * 0.010, nose_y - 0.028, nose_z + 0.014),
            (sx * 0.068, nose_y - 0.032, nose_z + 0.012),
            (sx * 0.125, nose_y - 0.052, nose_z + 0.022),
            (sx * 0.155, nose_y - 0.088, nose_z + 0.035),
        ]
        add_curved_tube(
            m,
            wing_pts,
            [(0.024, 0.020), (0.029, 0.023), (0.025, 0.021), (0.020, 0.018)],
            segments=6,
            band_colors=[P["beard_hi"], P["beard_main"], P["beard_hi"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["beard_hi"],
            cap_end_color=P["beard_shade"],
            up_hint=(0.0, 1.0, 0.0),
        )
        # Braided pigtail hanging outside beard silhouette (4 angled braid beads + ribbon tie + tassel)
        bx0 = sx * 0.158
        by0 = nose_y - 0.106
        bz0 = nose_z + 0.034
        for k in range(4):
            ky = by0 - k * 0.036
            kx = bx0 + sx * (0.008 * k * 0.35 + 0.005 * math.sin(k * 1.6))
            kz = bz0 - 0.008 * k
            rb = _lerp(0.024, 0.018, k / 3.0)
            add_ellipsoid(
                m,
                center=(kx, ky, kz),
                radii=(rb * 1.18, rb * 0.92, rb * 0.95),
                seg_u=6,
                seg_v=4,
                color=P["beard_hi"] if k % 2 == 0 else P["beard_shade"],
                rz=sx * (0.38 if k % 2 == 0 else -0.38),
            )
        # Distinct indigo-gold tie band near end of each mustache braid
        tie_x = bx0 + sx * 0.012
        tie_y = by0 - 4 * 0.036 + 0.004
        tie_z = bz0 - 0.028
        m.add_lathe_y(
            [(0.019, tie_y - 0.011), (0.024, tie_y), (0.019, tie_y + 0.011)],
            segments=7,
            band_colors=[P["robe_gold"], P["robe_trim"]],
            center_xz=(tie_x, tie_z),
            cap_bottom=True,
            cap_top=True,
        )
        # Flared little hair tassel at bottom of braid
        add_curved_tube(
            m,
            [(tie_x, tie_y - 0.007, tie_z), (tie_x + sx * 0.010, tie_y - 0.036, tie_z - 0.006)],
            [(0.012, 0.012), (0.021, 0.018)],
            segments=6,
            band_colors=[P["beard_hi"]],
            cap_start=True,
            cap_end=False,
            apex_end=(tie_x + sx * 0.016, tie_y - 0.064, tie_z - 0.010),
            cap_end_color=P["beard_main"],
            up_hint=(0.0, 0.0, -1.0),
        )

    # 6) Wide-Brimmed Wizard Hat (Ø0.55 m brim, pulled low over forehead/eyes, tall crooked crown)
    brim_y = head_y + 0.058
    brim_r = 0.275  # Exact Ø0.55 m!
    brim_segs = 16

    # Build thick wavy brim as closed loft of 5 rings around hat base -> outer top -> rim -> outer bot -> inner bot
    brim_rings: List[List[Vec3]] = []
    # (r_frac, y_off_base, front_droop, wave_amp)
    brim_profile = [
        (0.46, -0.022, -0.015, 0.004),  # inner underside (tucked onto head)
        (0.84, -0.028, -0.032, 0.012),  # mid underside
        (1.00, -0.012, -0.044, 0.016),  # outer sharp edge (exact r = 0.275 -> Ø0.55 m)
        (0.97, +0.008, -0.038, 0.015),  # outer upper bevel
        (0.50, +0.022, -0.012, 0.005),  # inner crown junction
    ]
    for r_f, y_o, f_drp, w_amp in brim_profile:
        ring: List[Vec3] = []
        rr = brim_r * r_f
        for j in range(brim_segs):
            theta = -(2.0 * math.pi * j) / brim_segs
            ct, st = math.cos(theta), math.sin(theta)
            x = rr * ct
            z = head_z + rr * st
            # st == -1 is FRONT (-Z): brim pulls low in front over eyes!
            front_w = max(0.0, -st)
            back_w = max(0.0, st)
            wave = w_amp * math.sin(3.0 * theta + 0.4)
            y = brim_y + y_o + f_drp * (front_w ** 1.2) + 0.016 * back_w + wave
            ring.append((x, y, z))
        brim_rings.append(ring)

    # Close brim solidly by capping inner underside & inner top inside head/crown
    m.add_loft_rings(
        brim_rings,
        [P["hat_deep"], P["hat_deep"], P["hat_main"], P["hat_light"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["hat_deep"],
        cap_end_color=P["hat_main"],
    )

    # Hatband (#4E4568) around base of crown + small golden/trim buckle facing -Z
    band_y0 = brim_y + 0.005
    band_y1 = brim_y + 0.056
    m.add_lathe_y(
        [(0.145, band_y0), (0.148, band_y0 + 0.025), (0.136, band_y1)],
        segments=12,
        band_colors=[P["hat_band"], P["robe_trim"]],
        center_xz=(0.0, head_z + 0.005),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=P["hat_deep"],
        cap_top_color=P["hat_band"],
    )
    # Front hat buckle (-Z)
    add_tapered_box(
        m,
        center=(0.0, band_y0 + 0.026, head_z - 0.146),
        size_bot=(0.060, 0.018),
        size_top=(0.056, 0.018),
        height=0.048,
        color=P["robe_gold"],
        rx=0.14,
    )
    add_tapered_box(
        m,
        center=(0.0, band_y0 + 0.026, head_z - 0.152),
        size_bot=(0.030, 0.010),
        size_top=(0.028, 0.010),
        height=0.024,
        color=P["hat_deep"],
        rx=0.14,
    )

    # High crooked pointed wizard hat crown rising to exact `hat_tip_y`
    c_pts: List[Vec3] = []
    c_rads: List[Tuple[float, float]] = []
    n_c = 7
    # Classic fairy-tale bend: rises slightly back, then crooks stylishly to the left-back
    for i in range(n_c):
        t = i / (n_c - 1)  # 0 at brim -> 1 near tip
        cy = _lerp(brim_y + 0.01, hat_tip_y - 0.022, t)
        # Gentle S-curve / storybook crook
        cx = -0.020 * (t ** 2) - 0.058 * max(0.0, t - 0.42) ** 1.4
        cz = head_z + 0.008 + 0.062 * (t ** 1.5) + 0.045 * max(0.0, t - 0.55) ** 1.5
        # Subtle mid-crown crease/pinch
        pinch = 1.0 - 0.08 * math.exp(-((t - 0.52) / 0.12) ** 2)
        rr = _lerp(0.142, 0.016, t ** 0.92) * pinch
        c_pts.append((cx, cy, cz))
        c_rads.append((rr, rr * 0.96))

    crown_tip = (c_pts[-1][0] - 0.024, hat_tip_y, c_pts[-1][2] + 0.018)
    c_seg_cols: List[List[ColorRGB]] = []
    for band in range(n_c - 1):
        row = []
        for j in range(12):
            row.append(P["hat_main"] if (j + band) % 2 == 0 else P["hat_light"] if band > 3 else P["hat_deep"])
        c_seg_cols.append(row)

    add_curved_tube(
        m,
        c_pts,
        c_rads,
        segments=12,
        band_colors=[P["hat_main"]],
        per_segment_colors=c_seg_cols,
        cap_start=True,
        cap_end=False,
        apex_end=crown_tip,
        cap_start_color=P["hat_deep"],
        cap_end_color=P["hat_light"],
        up_hint=(0.0, 0.0, -1.0),
    )


def _add_wizard_mitten(
    m: MeshBuilder,
    center: Vec3,
    scale: float = 1.0,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
    side: float = 1.0,  # +1 for right hand (+X), -1 for left hand (-X)
) -> None:
    """Add a cute low-poly mitten hand («варежка») in warm skin tone #C99A78."""
    P = WIZARD_PAL
    # Main rounded palm/fingers lobe
    add_ellipsoid(
        m,
        center=center,
        radii=(0.042 * scale, 0.036 * scale, 0.056 * scale),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["skin_hi"] if ny > 0.2 else P["skin_main"],
        rx=rx,
        ry=ry,
        rz=rz,
    )
    # Thumb lobe tucked on the inner side (-side in X)
    thumb_local = (-side * 0.034 * scale, 0.008 * scale, -0.012 * scale)
    thumb_pos = _xform_local(thumb_local, center, rx=rx, ry=ry, rz=rz)
    add_ellipsoid(
        m,
        center=thumb_pos,
        radii=(0.020 * scale, 0.019 * scale, 0.030 * scale),
        seg_u=6,
        seg_v=4,
        color=P["skin_shade"],
        rx=rx,
        ry=ry + side * 0.45,
        rz=rz,
    )


def _add_wizard_staff(
    m: MeshBuilder,
    p_bot: Vec3,
    p_top: Vec3,
    crystal_diam: float = 0.12,
    crystal_height: float = 0.17,
) -> None:
    """Add a gnarled wooden wizard staff (Ø0.05 m shaft) with wooden prongs & glowing Ø0.12 m crystal.
    `p_top` is the exact outer tip of the crystal."""
    P = WIZARD_PAL
    axis = v_sub(p_top, p_bot)
    total_len = v_len(axis)
    w = v_norm(axis)
    ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.92 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(ref, w))
    v = v_cross(w, u)

    # Crystal tip sits exactly at `total_len`, center at `total_len - 0.5*crystal_height`
    crys_center = v_add(p_bot, v_scale(w, total_len - crystal_height * 0.50))
    shaft_len = max(0.30, total_len - crystal_height * 1.06)
    n_s = 8
    s_pts: List[Vec3] = []
    s_rads: List[Tuple[float, float]] = []
    for i in range(n_s):
        t = i / (n_s - 1)
        # Very subtle organic wood crook so it feels hand-carved, not a PVC pipe
        wobble_u = 0.008 * math.sin(t * math.pi * 2.2)
        wobble_v = 0.006 * math.sin(t * math.pi * 1.6 + 0.7)
        pt = v_add(
            p_bot,
            v_add(
                v_scale(w, t * shaft_len),
                v_add(v_scale(u, wobble_u), v_scale(v, wobble_v)),
            ),
        )
        # Ø0.05 m shaft -> radius 0.025 m, gently flared near top collar & bottom ferrule
        r = 0.025 * (1.0 + 0.10 * math.sin(t * math.pi * 4.0) * 0.3)
        if i == 0:
            r = 0.027
        elif i == n_s - 1:
            r = 0.036
        s_pts.append(pt)
        s_rads.append((r, r))

    s_cols = [
        P["staff_deep"] if i == 0 else (P["staff_main"] if i % 2 == 0 else P["staff_light"])
        for i in range(n_s - 1)
    ]
    add_curved_tube(
        m,
        s_pts,
        s_rads,
        segments=8,
        band_colors=s_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["staff_deep"],
        cap_end_color=P["staff_dark"],
    )

    # Decorative carved wooden collar below the crystal
    collar_p0 = v_add(p_bot, v_scale(w, shaft_len - 0.042))
    collar_p1 = v_add(p_bot, v_scale(w, shaft_len + 0.014))
    add_curved_tube(
        m,
        [collar_p0, v_add(p_bot, v_scale(w, shaft_len - 0.014)), collar_p1],
        [0.032, 0.045, 0.037],
        segments=8,
        band_colors=[P["staff_dark"], P["robe_gold"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["staff_deep"],
        cap_end_color=P["staff_dark"],
    )

    # 4 curved wooden prongs cradling the glowing crystal octahedron
    for k in range(4):
        ang = (math.pi * 0.5) * k + math.pi * 0.25
        dir_r = v_add(v_scale(u, math.cos(ang)), v_scale(v, math.sin(ang)))
        pr0 = v_add(collar_p1, v_scale(dir_r, 0.022))
        pr1 = v_add(
            v_add(p_bot, v_scale(w, shaft_len + crystal_height * 0.34)),
            v_scale(dir_r, crystal_diam * 0.58),
        )
        pr2 = v_add(
            v_add(p_bot, v_scale(w, shaft_len + crystal_height * 0.66)),
            v_scale(dir_r, crystal_diam * 0.54),
        )
        pr_tip = v_add(
            v_add(p_bot, v_scale(w, shaft_len + crystal_height * 0.84)),
            v_scale(dir_r, crystal_diam * 0.38),
        )
        add_curved_tube(
            m,
            [pr0, pr1, pr2],
            [0.014, 0.011, 0.007],
            segments=5,
            band_colors=[P["staff_dark"], P["staff_light"]],
            cap_start=True,
            cap_end=False,
            apex_end=pr_tip,
            cap_start_color=P["staff_deep"],
            cap_end_color=P["staff_light"],
        )

    # Align crystal local +Y axis to staff axis `w`
    c_rx = 0.0
    c_ry = 0.0
    c_rz = 0.0
    if abs(w[1]) < 0.99:
        horiz = math.hypot(w[0], w[2])
        c_rz = -math.atan2(horiz, w[1])
        c_ry = math.atan2(-w[2], w[0])

    add_crystal_octahedron(
        m,
        center=crys_center,
        diameter=crystal_diam,
        height=crystal_height,
        rx=c_rx,
        ry=c_ry,
        rz=c_rz,
    )


def _add_wizard_capelet(
    m: MeshBuilder,
    shoulder_y: float,
    center_z: float = 0.0,
    radius_bot: float = 0.275,
    radius_top: float = 0.140,
    height: float = 0.19,
) -> None:
    """Add a scalloped layered wizard shoulder mantle / capelet."""
    P = WIZARD_PAL
    segs = 14
    rings: List[List[Vec3]] = []
    # (t_h, r_factor, y_scallop)
    steps = [
        (0.00, 1.00, 0.016),
        (0.22, 0.96, 0.010),
        (0.65, 0.78, 0.004),
        (1.00, 0.50, 0.000),
    ]
    for t_h, r_f, sc in steps:
        ring: List[Vec3] = []
        rr = _lerp(radius_bot, radius_top, t_h) * (0.5 + 0.5 * r_f)
        if t_h == 0.0:
            rr = radius_bot
        elif t_h == 1.0:
            rr = radius_top
        for j in range(segs):
            theta = -(2.0 * math.pi * j) / segs
            ct, st = math.cos(theta), math.sin(theta)
            # Slightly narrower in Z than X for natural shoulders
            x = rr * ct * 1.06
            z = center_z + rr * st * 0.90
            scallop = sc * math.cos(8.0 * theta)
            y = shoulder_y - height * (1.0 - t_h) + scallop
            ring.append((x, y, z))
        rings.append(ring)

    per_seg = []
    for b in range(len(steps) - 1):
        row = []
        for j in range(segs):
            if b == 0:
                row.append(P["robe_trim"] if j % 2 == 0 else P["robe_light"])
            else:
                row.append(P["robe_light"] if j % 2 == 0 else P["robe_dark"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [P["robe_light"]],
        per_segment_colors=per_seg,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_dark"],
    )


# ---------------------------------------------------------------------------
# 1) wizard_stand — Колдун (стоит), высота до верха шляпы 1.55 м (~3200 tris)
# ---------------------------------------------------------------------------

def make_wizard_stand() -> Tuple[MeshBuilder, FeatureTracker]:
    """Standing wizard: 8-sided uneven hem cone robe, wide Ø0.55 m hat pulled low,
    glowing eyes + nose peeking out in -Z, long beard + 2 mustache braids, wide sleeves,
    mitten hands, arms slightly abducted, vertical staff Ø0.05 m + Ø0.12 m crystal in right hand (+X)."""
    m = MeshBuilder("WizardStand")
    ft = FeatureTracker()
    P = WIZARD_PAL

    # --- A) 8-Sided Cone Robe with Slightly Uneven Hem (y = 0.00 .. 0.96) ---
    robe_segs = 8
    # (y, rx, rz, hem_wave_amp)
    robe_levels = [
        (0.008, 0.315, 0.305, 0.014),  # bottom uneven hem
        (0.065, 0.302, 0.292, 0.008),  # trim band top
        (0.200, 0.275, 0.262, 0.005),
        (0.360, 0.242, 0.228, 0.003),
        (0.520, 0.208, 0.192, 0.002),
        (0.620, 0.184, 0.168, 0.000),  # waist pinch
        (0.740, 0.204, 0.182, 0.000),  # chest
        (0.860, 0.214, 0.178, 0.000),  # upper chest/shoulders
        (0.960, 0.135, 0.128, 0.000),  # neck collar
    ]
    robe_rings: List[List[Vec3]] = []
    # Slight asymmetric uneven hem offsets for each of the 8 robe corners
    hem_y_offsets = [-0.008, +0.010, -0.005, +0.014, -0.008, +0.008, -0.004, +0.012]
    hem_r_factors = [1.04, 0.97, 1.03, 0.96, 1.05, 0.98, 1.02, 0.97]

    for li, (ry, rx, rz, w_amp) in enumerate(robe_levels):
        ring: List[Vec3] = []
        w_t = max(0.0, 1.0 - li / 3.0)
        for j in range(robe_segs):
            # Offset by pi/8 so flat faces face straight front (-Z) & back (+Z)
            theta = math.pi / 8.0 - (2.0 * math.pi * j) / robe_segs
            rf = 1.0 + (hem_r_factors[j] - 1.0) * w_t
            x = rx * rf * math.cos(theta)
            z = rz * rf * math.sin(theta)
            y = ry + (hem_y_offsets[j] * w_t if li <= 2 else 0.0)
            y = max(0.0, y)
            ring.append((x, y, z))
        robe_rings.append(ring)

    robe_per_seg: List[List[ColorRGB]] = []
    for b in range(len(robe_levels) - 1):
        row = []
        for j in range(robe_segs):
            if b == 0:
                # Decorative lower hem trim band
                row.append(P["robe_trim"] if j % 2 == 0 else P["robe_light"])
            elif b == 4:
                row.append(P["robe_mid"] if j % 2 == 0 else P["robe_dark"])
            else:
                row.append(P["robe_dark"] if j % 2 == 0 else P["robe_light"])
        robe_per_seg.append(row)

    m.add_loft_rings(
        robe_rings,
        [P["robe_dark"]],
        per_segment_colors=robe_per_seg,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
    )

    # 8 sculpted drapery fold ridges running down the lower robe (gives cloth volume!)
    for j in range(robe_segs):
        theta = math.pi / 8.0 - (2.0 * math.pi * j) / robe_segs + math.pi / 8.0
        ct, st = math.cos(theta), math.sin(theta)
        f_pts = [
            (0.186 * ct, 0.56, 0.172 * st),
            (0.245 * ct, 0.30, 0.232 * st),
            (0.306 * ct, 0.024, 0.296 * st),
        ]
        add_curved_tube(
            m,
            f_pts,
            [0.014, 0.026, 0.026],
            segments=5,
            band_colors=[
                P["robe_mid"] if j % 2 == 0 else P["robe_dark"],
                P["robe_light"] if j % 2 == 0 else P["robe_mid"],
            ],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_deep"],
        )

    # Two sturdy rounded boots peeking out slightly under the front hem (-Z), grounded at y=0
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.105, 0.042, -0.245),
            radii=(0.056, 0.042, 0.092),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            ry=sx * -0.15,
        )

    # --- B) Waist Belt / Sash + Hanging Front Robe Stole + Belt Pouch ---
    m.add_lathe_y(
        [(0.194, 0.575), (0.208, 0.605), (0.208, 0.642), (0.194, 0.662)],
        segments=12,
        band_colors=[P["robe_deep"], P["robe_trim"], P["robe_deep"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=P["robe_deep"],
        cap_top_color=P["robe_deep"],
    )
    # Front golden belt clasp (-Z)
    add_tapered_box(
        m,
        center=(0.0, 0.622, -0.208),
        size_bot=(0.068, 0.022),
        size_top=(0.068, 0.022),
        height=0.056,
        color=P["robe_gold"],
    )
    # Hanging front embroidered sash tab draping down over lower robe (-Z)
    stole_pts = [
        (0.0, 0.590, -0.204),
        (0.0, 0.340, -0.256),
        (0.0, 0.085, -0.312),
    ]
    add_curved_tube(
        m,
        stole_pts,
        [(0.042, 0.015), (0.050, 0.015), (0.058, 0.014)],
        segments=6,
        band_colors=[P["robe_trim"], P["robe_gold"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_gold"],
        up_hint=(1.0, 0.0, 0.0),
    )
    # Small magic pouch hanging on left hip (-X)
    add_ellipsoid(
        m,
        center=(-0.215, 0.520, -0.045),
        radii=(0.048, 0.062, 0.052),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.3 else P["staff_dark"],
        rz=0.14,
    )

    # --- C) Layered Shoulder Capelet ---
    _add_wizard_capelet(m, shoulder_y=0.955, center_z=0.0, radius_bot=0.275, radius_top=0.142, height=0.185)

    # --- D) Arms with Wide Bell Sleeves & Mitten Hands (slightly abducted neutral pose) ---
    # Left arm (-X): abducted ~28 deg away from torso, relaxed open mitten
    l_arm_pts = [
        (-0.185, 0.875, 0.005),
        (-0.275, 0.785, -0.020),
        (-0.335, 0.675, -0.058),
        (-0.365, 0.565, -0.095),
    ]
    add_curved_tube(
        m,
        l_arm_pts,
        [(0.068, 0.066), (0.078, 0.074), (0.096, 0.088), (0.114, 0.104)],
        segments=8,
        band_colors=[P["robe_dark"], P["robe_light"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 0.0, -1.0),
    )
    _add_wizard_mitten(
        m,
        center=(-0.375, 0.515, -0.115),
        scale=1.0,
        rx=0.45,
        ry=-0.20,
        rz=-0.22,
        side=-1.0,
    )

    # Right arm (+X): abducted & reaching slightly forward (-Z) to hold vertical staff!
    staff_x = 0.365
    staff_z = -0.145
    r_arm_pts = [
        (+0.185, 0.875, 0.005),
        (+0.275, 0.805, -0.032),
        (+0.330, 0.745, -0.082),
        (+0.352, 0.735, -0.118),
    ]
    add_curved_tube(
        m,
        r_arm_pts,
        [(0.068, 0.066), (0.078, 0.074), (0.096, 0.088), (0.110, 0.100)],
        segments=8,
        band_colors=[P["robe_dark"], P["robe_light"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )
    _add_wizard_mitten(
        m,
        center=(staff_x, 0.735, staff_z + 0.004),
        scale=1.02,
        rx=0.05,
        ry=0.18,
        rz=0.10,
        side=+1.0,
    )

    # --- E) Vertical Staff in Right Hand (+X), taller than head (head top ~1.18, staff top 1.545) ---
    _add_wizard_staff(
        m,
        p_bot=(staff_x, 0.000, staff_z),
        p_top=(staff_x, 1.545, staff_z),
        crystal_diam=0.12,
        crystal_height=0.17,
    )

    # --- F) Head, Face (nose + glowing eyes in -Z), Beard, Mustache Braids, Hat (tip at 1.55 m) ---
    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=1.035,
        head_z=-0.005,
        hat_tip_y=1.550,
        beard_bottom_y=0.560,
        beard_forward_z=-0.045,
    )

    m.ground_to_zero(center_xz=True)
    _recompute_flat_normals(m)
    return m, ft


# ---------------------------------------------------------------------------
# 2) wizard_sit — Колдун (сидит), 0.90 × 1.05 × 0.80 м (~3000 tris)
# ---------------------------------------------------------------------------

def make_wizard_sit() -> Tuple[MeshBuilder, FeatureTracker]:
    """Sitting wizard: sits on a flat surface (as if on a stump), horizontal thighs,
    vertical shins down to grounded boots (min_y = 0), straight upright back,
    staff lying horizontally across knees with both mitten hands resting on it,
    same iconic silhouette & Ø0.55 m hat up to 1.05 m."""
    m = MeshBuilder("WizardSit")
    ft = FeatureTracker()
    P = WIZARD_PAL

    # Coordinate layout (facing -Z):
    # - Boots rest solidly on ground: y = 0.00 .. 0.075, z ≈ -0.29
    # - Shins vertical: y = 0.05 .. 0.27, z ≈ -0.25
    # - Flat seated hip underside (for sitting on a stump): y = 0.17, z = -0.14 .. +0.20
    # - Horizontal thighs: y = 0.23, z = +0.06 -> -0.25
    # - Straight upright torso: y = 0.22 .. 0.60, z ≈ +0.07
    # - Head center: y = 0.655, z ≈ +0.06
    # - Hat brim Ø0.55 m: y = 0.71, hat tip: y = 1.050 m!
    # - Staff horizontally across knees at y = 0.315, z = -0.215, x = -0.45 .. +0.45 (width 0.90 m!)

    torso_z = 0.075
    seat_y = 0.175

    # --- A) Seated Robe Base (flat underside at seat_y, 8-sided drape behind hips) ---
    hip_segs = 8
    hip_levels = [
        (seat_y, 0.245, 0.200),
        (0.240, 0.252, 0.205),
        (0.320, 0.210, 0.178),
        (0.400, 0.186, 0.165),  # waist
        (0.490, 0.200, 0.174),  # chest
        (0.565, 0.205, 0.168),  # shoulders
        (0.625, 0.132, 0.125),  # neck
    ]
    hip_rings: List[List[Vec3]] = []
    for li, (ry, rx, rz) in enumerate(hip_levels):
        ring: List[Vec3] = []
        for j in range(hip_segs):
            theta = math.pi / 8.0 - (2.0 * math.pi * j) / hip_segs
            x = rx * math.cos(theta)
            # Extend slightly backward in +Z at the seated hips for a flat stump-sitting base
            z_bias = 0.035 * max(0.0, 1.0 - li / 2.5) if math.sin(theta) > 0 else 0.0
            z = torso_z + (rz + z_bias) * math.sin(theta)
            ring.append((x, ry, z))
        hip_rings.append(ring)

    hip_per_seg = [
        [P["robe_dark"] if j % 2 == 0 else P["robe_light"] for j in range(hip_segs)]
        for _ in range(len(hip_levels) - 1)
    ]
    m.add_loft_rings(
        hip_rings,
        [P["robe_dark"]],
        per_segment_colors=hip_per_seg,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
    )

    # Back robe skirt resting neatly on the flat seat plane (+Z, extending to z ≈ +0.39)
    skirt_back_pts = [
        (0.0, seat_y + 0.06, torso_z + 0.10),
        (0.0, seat_y + 0.04, torso_z + 0.21),
        (0.0, seat_y + 0.02, torso_z + 0.31),
    ]
    add_curved_tube(
        m,
        skirt_back_pts,
        [(0.240, 0.055), (0.255, 0.040), (0.215, 0.022)],
        segments=8,
        band_colors=[P["robe_light"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- B) Horizontal Thighs + Vertical Shins + Draped Knee Robe + Grounded Boots ---
    for sx in (-1.0, 1.0):
        # Horizontal thigh wrapped in robe cloth (from hip to knee in -Z)
        thigh_pts = [
            (sx * 0.115, 0.235, torso_z - 0.02),
            (sx * 0.125, 0.240, -0.095),
            (sx * 0.130, 0.240, -0.225),
        ]
        add_curved_tube(
            m,
            thigh_pts,
            [(0.095, 0.072), (0.092, 0.070), (0.088, 0.068)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_mid"],
            up_hint=(0.0, 1.0, 0.0),
        )
        # Rounded knee cap
        add_ellipsoid(
            m,
            center=(sx * 0.130, 0.238, -0.235),
            radii=(0.088, 0.072, 0.076),
            seg_u=8,
            seg_v=5,
            color=P["robe_light"] if sx > 0 else P["robe_mid"],
        )
        # Vertical shin draped in robe down to ankle
        shin_pts = [
            (sx * 0.130, 0.230, -0.242),
            (sx * 0.126, 0.145, -0.252),
            (sx * 0.124, 0.062, -0.258),
        ]
        add_curved_tube(
            m,
            shin_pts,
            [(0.082, 0.078), (0.086, 0.080), (0.092, 0.084)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_trim"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_deep"],
            up_hint=(0.0, 0.0, -1.0),
        )
        # Boot resting squarely at y = 0.00!
        add_ellipsoid(
            m,
            center=(sx * 0.126, 0.042, -0.312),
            radii=(0.056, 0.042, 0.092),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            ry=sx * -0.14,
        )

    # Central lap robe fold connecting left & right knees/shins cleanly
    lap_pts = [
        (0.0, 0.252, torso_z - 0.06),
        (0.0, 0.248, -0.155),
        (0.0, 0.205, -0.245),
        (0.0, 0.075, -0.262),
    ]
    add_curved_tube(
        m,
        lap_pts,
        [(0.145, 0.048), (0.140, 0.045), (0.142, 0.040), (0.150, 0.036)],
        segments=7,
        band_colors=[P["robe_mid"], P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- C) Belt / Sash & Shoulder Capelet ---
    m.add_lathe_y(
        [(0.190, 0.375), (0.204, 0.398), (0.204, 0.428), (0.190, 0.446)],
        segments=12,
        band_colors=[P["robe_deep"], P["robe_trim"], P["robe_deep"]],
        center_xz=(0.0, torso_z),
        cap_bottom=True,
        cap_top=True,
    )
    add_tapered_box(
        m,
        center=(0.0, 0.412, torso_z - 0.192),
        size_bot=(0.064, 0.020),
        size_top=(0.064, 0.020),
        height=0.050,
        color=P["robe_gold"],
    )
    # Small magic pouch on left hip
    add_ellipsoid(
        m,
        center=(-0.220, 0.315, torso_z - 0.020),
        radii=(0.045, 0.054, 0.048),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.2 else P["staff_dark"],
        rz=0.16,
    )

    _add_wizard_capelet(m, shoulder_y=0.618, center_z=torso_z, radius_bot=0.268, radius_top=0.138, height=0.165)

    # --- D) Staff Lying Horizontally Across Knees (total X = 0.90 m!) ---
    staff_y = 0.318
    staff_z = -0.205
    # Shaft runs left (-X) to right (+X) with crystal glowing on the right (+X) end!
    _add_wizard_staff(
        m,
        p_bot=(-0.450, staff_y, staff_z),
        p_top=(+0.450, staff_y, staff_z),
        crystal_diam=0.12,
        crystal_height=0.17,
    )

    # --- E) Both Wide Bell Sleeves & Mitten Hands Resting on the Staff ---
    for sx in (-1.0, 1.0):
        hand_x = sx * 0.165
        arm_pts = [
            (sx * 0.180, 0.555, torso_z - 0.005),
            (sx * 0.235, 0.465, torso_z - 0.095),
            (sx * 0.215, 0.382, -0.105),
            (sx * 0.175, 0.342, staff_z + 0.032),
        ]
        add_curved_tube(
            m,
            arm_pts,
            [(0.064, 0.062), (0.074, 0.070), (0.090, 0.082), (0.100, 0.090)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_light"], P["robe_trim"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_deep"],
            up_hint=(0.0, 1.0, 0.0),
        )
        # Mitten wrapped over the top of the horizontal staff
        _add_wizard_mitten(
            m,
            center=(hand_x, staff_y + 0.018, staff_z - 0.006),
            scale=0.98,
            rx=-0.35,
            ry=sx * -0.15,
            rz=sx * 0.12,
            side=sx,
        )

    # --- F) Same Iconic Head, Face (-Z), Beard, Mustache Braids & Ø0.55 m Hat (tip at 1.05 m) ---
    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=0.668,
        head_z=torso_z - 0.012,
        hat_tip_y=1.050,
        beard_bottom_y=0.335,
        beard_forward_z=-0.065,
    )

    m.ground_to_zero(center_xz=True)
    _recompute_flat_normals(m)
    return m, ft


# ---------------------------------------------------------------------------
# Shared Beaver Builder (3 Expressive Distinct Variants, all facing -Z, tail in +Z)
# ---------------------------------------------------------------------------

def _add_beaver_body(
    m: MeshBuilder,
    ft: FeatureTracker,
    variant: str,
) -> None:
    """Build a charming, funny low-poly beaver facing -Z with paddle tail in +Z.

    Variants:
      - "beaver_01": Classic standing gnawing beaver (H 0.75 m, big Ø0.30 m head,
                     paws raised forward toward tree in -Z, paddle tail on ground in +Z)
      - "beaver_02": Chubby round beaver (H 0.70 m, wide belly, stubby limbs, shorter
                     wider tail, head tilted sideways, one buck tooth longer/more prominent)
      - "beaver_03": Tall lanky beaver (H 0.85 m, stretched upright body, long front arms
                     in dynamic 'winding up / замахнулся' pose, longer tail, bigger ears)
    """
    P = BEAVER_PAL

    if variant == "beaver_01":
        # Classic funny gnawing beaver (H = 0.75 m, head Ø0.30 m)
        body_c = (0.0, 0.275, 0.010)
        body_r = (0.195, 0.235, 0.175)
        body_pitch = -0.10  # slight lean forward toward -Z
        belly_r = (0.140, 0.192, 0.090)
        belly_z = -0.115

        head_c = (0.0, 0.568, -0.048)
        head_r = (0.150, 0.142, 0.148)  # Ø ~0.30 m! Oversized & funny
        head_pitch = -0.20  # tilted slightly forward/down to gnaw
        head_roll = 0.0
        head_yaw = 0.0
        ear_r = (0.036, 0.040, 0.022)
        tooth_lens = (0.052, 0.052)  # (left, right)

        tail_len = 0.26
        tail_w = 0.160
        tail_thick = 0.038
        leg_x = 0.118
        foot_len = 0.125
        seg_body = (14, 9)
        seg_head = (14, 9)

    elif variant == "beaver_02":
        # Chubby round fat beaver (H = 0.70 m, extra wide round belly, short limbs, tilted head)
        body_c = (0.0, 0.265, 0.010)
        body_r = (0.245, 0.232, 0.215)
        body_pitch = -0.04
        belly_r = (0.194, 0.192, 0.120)
        belly_z = -0.154

        head_c = (0.010, 0.535, -0.055)
        head_r = (0.158, 0.140, 0.150)
        head_pitch = -0.10
        head_roll = 0.26  # goofy sideways head tilt!
        head_yaw = 0.08
        ear_r = (0.034, 0.036, 0.022)
        tooth_lens = (0.034, 0.064)  # one tooth visibly much more prominent!

        tail_len = 0.21   # shorter
        tail_w = 0.200    # wider!
        tail_thick = 0.042
        leg_x = 0.148
        foot_len = 0.110
        seg_body = (14, 8)
        seg_head = (14, 8)

    else:  # beaver_03
        # Tall lanky 'winding up / замахнулся' beaver (H = 0.85 m, narrow body, long arms, big ears)
        body_c = (0.0, 0.335, 0.015)
        body_r = (0.152, 0.285, 0.142)
        body_pitch = -0.06
        belly_r = (0.112, 0.232, 0.078)
        belly_z = -0.092

        head_c = (-0.012, 0.678, -0.042)
        head_r = (0.136, 0.140, 0.138)
        head_pitch = -0.12
        head_roll = -0.10
        head_yaw = -0.12  # intense focused gaze forward
        ear_r = (0.048, 0.056, 0.024)  # noticeably bigger ears!
        tooth_lens = (0.056, 0.054)

        tail_len = 0.31   # longer!
        tail_w = 0.134    # sleeker
        tail_thick = 0.036
        leg_x = 0.096
        foot_len = 0.132
        seg_body = (14, 8)
        seg_head = (14, 8)

    # --- A) Pear-Shaped Body with Contrasting Light Belly (#C0A183 on -Z) ---
    def body_deform(x: float, y: float, z: float) -> Vec3:
        # Pear shape: wider hips at bottom (y < 0), narrower shoulders at top (y > 0)
        yn = _clamp(y / max(1e-5, body_r[1]), -1.0, 1.0)
        pear = 1.0 - 0.20 * yn + 0.06 * (1.0 - yn * yn)
        # Slightly flatter back (+Z) and plumper belly (-Z)
        z_out = z * (1.06 if z < 0 else 0.96) * pear
        return (x * pear, y, z_out)

    def body_color(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        # Clean fur body; dedicated raised oval belly pad handles the crisp #C0A183 belly!
        if ny > 0.35:
            return P["fur_light"] if (iu + iv) % 2 == 0 else P["fur_mid"]
        if ny < -0.45:
            return P["fur_deep"]
        return P["fur_main"] if (iu + iv) % 2 == 0 else P["fur_dark"]

    add_ellipsoid(
        m,
        center=body_c,
        radii=body_r,
        seg_u=seg_body[0],
        seg_v=seg_body[1],
        color=body_color,
        rx=body_pitch,
        deform=body_deform,
    )

    # Raised crisp light belly pad (#C0A183) on front (-Z) for clean adorable silhouette
    add_ellipsoid(
        m,
        center=(body_c[0], body_c[1] - 0.018, body_c[2] + belly_z),
        radii=belly_r,
        seg_u=10,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: (
            P["belly_hi"] if nz < -0.45 else (P["belly_shade"] if ny < -0.45 else P["belly_main"])
        ),
        rx=body_pitch,
    )

    # --- B) Chunky Hind Haunches & Flat Webbed Feet (grounded at y = 0.00) ---
    for sx in (-1.0, 1.0):
        # Haunch / hip drumstick
        haunch_r = (0.088, 0.098, 0.095) if variant != "beaver_03" else (0.072, 0.115, 0.080)
        add_ellipsoid(
            m,
            center=(sx * leg_x, 0.115, 0.015),
            radii=haunch_r,
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["fur_dark"] if ny < -0.2 else P["fur_main"],
            rz=sx * -0.10,
        )
        # Short ankle stub
        m.add_cylinder_between(
            (sx * leg_x, 0.028, -0.010),
            (sx * leg_x, 0.095, 0.005),
            0.044 if variant != "beaver_03" else 0.036,
            0.052 if variant != "beaver_03" else 0.042,
            6,
            P["paw_main"],
        )
        # Flat webbed beaver hind foot resting solidly at y = 0.00, pointing forward (-Z)
        foot_cx = sx * (leg_x + 0.012)
        foot_cz = -0.052
        add_tapered_box(
            m,
            center=(foot_cx, 0.019, foot_cz),
            size_bot=(0.086, foot_len),
            size_top=(0.074, foot_len * 0.88),
            height=0.038,
            color=P["paw_main"],
            top_color=P["paw_dark"],
            bot_color=P["paw_dark"],
            ry=sx * -0.22,
        )
        # 3 webbed toes protruding forward (-Z) at y = 0.00..0.03
        for ti, tx_off in enumerate((-0.026, 0.0, +0.026)):
            toe_local = (tx_off, 0.015, -foot_len * 0.52)
            toe_pos = _xform_local(toe_local, (foot_cx, 0.0, foot_cz), ry=sx * -0.22)
            add_ellipsoid(
                m,
                center=toe_pos,
                radii=(0.015, 0.015, 0.028),
                seg_u=5,
                seg_v=3,
                color=P["paw_dark"] if ti == 1 else P["paw_main"],
                ry=sx * -0.22,
            )

    # --- C) Flat Scaly Paddle Tail (#5E4630) going back into +Z, lying on ground ---
    s_tail = len(m.positions)
    tail_root_z = body_c[2] + body_r[2] * 0.60
    tail_root_y = 0.105 if variant != "beaver_03" else 0.135
    n_t = 6
    t_pts: List[Vec3] = []
    t_rads: List[Tuple[float, float]] = []
    for i in range(n_t):
        t = i / (n_t - 1)
        # Sweeps cleanly down from rump onto the ground (y ≈ tail_thick/2) into +Z
        tz = tail_root_z + tail_len * t
        # Smooth descent curve reaching ground by t = 0.45 and lying flat to tip
        if t < 0.45:
            u_t = t / 0.45
            ty = _lerp(tail_root_y, tail_thick * 0.65, u_t * u_t * (3.0 - 2.0 * u_t))
        else:
            ty = tail_thick * 0.65 + 0.004 * math.sin((t - 0.45) * math.pi)
        # Classic beaver paddle outline: narrow base -> broad rounded paddle -> rounded tip
        width_prof = math.sin(math.pi * (0.14 + 0.78 * t)) ** 0.75
        rw = tail_w * 0.5 * max(0.32, width_prof)
        rh = tail_thick * 0.5 * _lerp(1.35, 0.65, t)
        t_pts.append((0.0, ty, tz))
        t_rads.append((rw, rh))

    # Rounded paddle tail tip
    t_tip = (0.0, tail_thick * 0.55, tail_root_z + tail_len + 0.022)

    # Alternating checkerboard scaly pattern in #5E4630 shades
    tail_segs = 8
    t_seg_cols: List[List[ColorRGB]] = []
    for b in range(n_t - 1):
        row = []
        for j in range(tail_segs):
            if (j + b) % 2 == 0:
                row.append(P["tail_main"])
            else:
                row.append(P["tail_dark"] if j % 3 != 0 else P["tail_light"])
        t_seg_cols.append(row)

    add_curved_tube(
        m,
        t_pts,
        t_rads,
        segments=tail_segs,
        band_colors=[P["tail_main"]],
        per_segment_colors=t_seg_cols,
        cap_start=True,
        cap_end=False,
        apex_end=t_tip,
        cap_start_color=P["tail_deep"],
        cap_end_color=P["tail_dark"],
        up_hint=(0.0, 1.0, 0.0),
    )
    ft.mark(m, "tail", s_tail)

    # --- D) Front Arms & Expressive Paws (distinct pose per variant!) ---
    if variant == "beaver_01":
        # Both front paws raised forward toward the "tree" (-Z) in gnawing grip!
        for sx in (-1.0, 1.0):
            arm_pts = [
                (sx * 0.140, 0.395, -0.025),
                (sx * 0.162, 0.375, -0.105),
                (sx * 0.130, 0.405, -0.188),
                (sx * 0.102, 0.430, -0.228),
            ]
            add_curved_tube(
                m,
                arm_pts,
                [0.048, 0.042, 0.036, 0.030],
                segments=7,
                band_colors=[P["fur_main"], P["fur_light"], P["fur_dark"]],
                cap_start=True,
                cap_end=True,
                up_hint=(0.0, 1.0, 0.0),
            )
            # Little front paw with stubby claw fingers facing -Z
            paw_c = (sx * 0.095, 0.438, -0.244)
            add_ellipsoid(
                m,
                center=paw_c,
                radii=(0.034, 0.030, 0.036),
                seg_u=7,
                seg_v=4,
                color=P["paw_main"],
                ry=sx * 0.25,
            )
            for fi in (-1, 0, 1):
                add_ellipsoid(
                    m,
                    center=(paw_c[0] + fi * 0.014, paw_c[1] + 0.008, paw_c[2] - 0.024),
                    radii=(0.009, 0.010, 0.016),
                    seg_u=5,
                    seg_v=3,
                    color=P["paw_dark"],
                )

    elif variant == "beaver_02":
        # Chubby short stubby arms — left paw hugging round belly, right paw stubby wave forward
        # Left arm (-X): tucked clumsily on chubby belly
        l_pts = [
            (-0.185, 0.375, -0.020),
            (-0.225, 0.335, -0.088),
            (-0.182, 0.305, -0.172),
            (-0.128, 0.312, -0.212),
        ]
        add_curved_tube(
            m,
            l_pts,
            [0.054, 0.048, 0.040, 0.034],
            segments=7,
            band_colors=[P["fur_main"], P["fur_light"], P["fur_dark"]],
            cap_start=True,
            cap_end=True,
            up_hint=(0.0, 1.0, 0.0),
        )
        add_ellipsoid(
            m,
            center=(-0.115, 0.315, -0.224),
            radii=(0.036, 0.030, 0.034),
            seg_u=7,
            seg_v=4,
            color=P["paw_main"],
        )
        # Right arm (+X): raised slightly forward-out in clumsy chubby wave
        r_pts = [
            (+0.185, 0.382, -0.020),
            (+0.238, 0.365, -0.075),
            (+0.242, 0.395, -0.138),
            (+0.215, 0.425, -0.175),
        ]
        add_curved_tube(
            m,
            r_pts,
            [0.054, 0.048, 0.040, 0.034],
            segments=7,
            band_colors=[P["fur_main"], P["fur_light"], P["fur_dark"]],
            cap_start=True,
            cap_end=True,
            up_hint=(0.0, 1.0, 0.0),
        )
        add_ellipsoid(
            m,
            center=(+0.205, 0.435, -0.188),
            radii=(0.036, 0.032, 0.034),
            seg_u=7,
            seg_v=4,
            color=P["paw_main"],
        )

    else:  # beaver_03
        # Dynamic 'winding up / замахнулся' pose:
        # Right long arm (+X) raised HIGH & slightly back/out, ready to strike!
        r_pts = [
            (+0.118, 0.510, -0.010),
            (+0.185, 0.575, -0.005),
            (+0.218, 0.670, +0.020),
            (+0.195, 0.755, -0.015),
        ]
        add_curved_tube(
            m,
            r_pts,
            [0.042, 0.036, 0.032, 0.028],
            segments=7,
            band_colors=[P["fur_main"], P["fur_light"], P["fur_dark"]],
            cap_start=True,
            cap_end=True,
            up_hint=(0.0, 0.0, -1.0),
        )
        # Raised clenched fist/paw at top of wind-up
        add_ellipsoid(
            m,
            center=(+0.188, 0.782, -0.025),
            radii=(0.034, 0.038, 0.034),
            seg_u=7,
            seg_v=4,
            color=P["paw_main"],
        )
        # Left long arm (-X) reaching forward (-Z) for balance & aim!
        l_pts = [
            (-0.118, 0.500, -0.015),
            (-0.165, 0.480, -0.105),
            (-0.160, 0.485, -0.200),
            (-0.125, 0.500, -0.268),
        ]
        add_curved_tube(
            m,
            l_pts,
            [0.042, 0.036, 0.032, 0.028],
            segments=7,
            band_colors=[P["fur_main"], P["fur_light"], P["fur_dark"]],
            cap_start=True,
            cap_end=True,
            up_hint=(0.0, 1.0, 0.0),
        )
        add_ellipsoid(
            m,
            center=(-0.118, 0.506, -0.286),
            radii=(0.032, 0.028, 0.038),
            seg_u=7,
            seg_v=4,
            color=P["paw_main"],
        )

    # --- E) Big Oversized Expressive Head (facing -Z!) ---
    def h_pos(local_p: Vec3) -> Vec3:
        return _xform_local(local_p, head_c, rx=head_pitch, ry=head_yaw, rz=head_roll)

    def head_deform(x: float, y: float, z: float) -> Vec3:
        # Chubby wide cheeks on lower half, slightly tapered crown
        yn = _clamp(y / max(1e-5, head_r[1]), -1.0, 1.0)
        cheek_bulge = 1.0 + 0.14 * max(0.0, -yn)
        crown_taper = 1.0 - 0.12 * max(0.0, yn)
        return (x * cheek_bulge * crown_taper, y, z * (1.05 if z < 0 else 0.96))

    def head_color(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        # Lighter chin/lower muzzle area
        if nz < -0.55 and ny < -0.25:
            return P["fur_hi"]
        if ny > 0.35:
            return P["fur_light"] if (iu + iv) % 2 == 0 else P["fur_mid"]
        return P["fur_main"] if (iu + iv) % 2 == 0 else P["fur_dark"]

    add_ellipsoid(
        m,
        center=head_c,
        radii=head_r,
        seg_u=seg_head[0],
        seg_v=seg_head[1],
        color=head_color,
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
        deform=head_deform,
    )

    # Two plump chubby muzzle-cheek cushions on front (-Z)
    for sx in (-1.0, 1.0):
        ck_c = h_pos((sx * 0.044, -0.042, -head_r[2] * 0.86))
        add_ellipsoid(
            m,
            center=ck_c,
            radii=(0.052, 0.044, 0.048),
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["belly_main"] if nz < -0.2 else P["fur_hi"],
            rx=head_pitch,
            ry=head_yaw,
            rz=head_roll,
        )

    # Cute lower chin cushion under the teeth
    chin_c = h_pos((0.0, -0.095, -head_r[2] * 0.72))
    add_ellipsoid(
        m,
        center=chin_c,
        radii=(0.048, 0.032, 0.040),
        seg_u=7,
        seg_v=4,
        color=P["belly_shade"],
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
    )

    # Dark rounded-triangular Beaver Nose (#2A2018) at tip of snout (-Z)
    s_nose = len(m.positions)
    nose_c = h_pos((0.0, -0.012, -head_r[2] * 1.12))
    add_ellipsoid(
        m,
        center=nose_c,
        radii=(0.040, 0.029, 0.032),
        seg_u=8,
        seg_v=4,
        color=lambda nx, ny, nz, iv, iu: P["dark_hi"] if ny > 0.35 else P["dark_feature"],
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
    )
    ft.mark(m, "nose", s_nose)

    # TWO BIG FRONT BUCK TEETH (#F0EAD8) protruding down from under the upper cheeks (-Z)
    s_teeth = len(m.positions)
    for idx_t, sx in enumerate((-1.0, 1.0)):
        t_len = tooth_lens[idx_t]
        t_w = 0.026 if variant != "beaver_02" else (0.024 if idx_t == 0 else 0.030)
        t_center_local = (sx * (t_w * 0.56), -0.064 - t_len * 0.42, -head_r[2] * 1.02)
        t_c = h_pos(t_center_local)
        add_tapered_box(
            m,
            center=t_c,
            size_bot=(t_w * 0.90, 0.011),  # sharp chisel edge at bottom
            size_top=(t_w, 0.020),
            height=t_len,
            color=P["tooth_main"],
            top_color=P["tooth_shade"],
            bot_color=P["tooth_hi"],
            rx=head_pitch + 0.12,
            ry=head_yaw,
            rz=head_roll + (0.04 * sx),
        )
    ft.mark(m, "teeth", s_teeth)

    # TWO BLACK BEAD EYES (#2A2018) + Expressive Fur Brow Ridges (all in -Z)
    s_eyes = len(m.positions)
    for sx in (-1.0, 1.0):
        eye_c = h_pos((sx * 0.066, 0.036, -head_r[2] * 0.85))
        add_ellipsoid(
            m,
            center=eye_c,
            radii=(0.022, 0.024, 0.020),
            seg_u=7,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["dark_hi"] if (ny > 0.35 and nz < -0.3) else P["dark_feature"],
            rx=head_pitch,
            ry=head_yaw + sx * 0.25,
            rz=head_roll,
        )
    ft.mark(m, "eyes", s_eyes)

    # Subtle fur brow ridges for personality (goofy arched on 01/02, determined angled on 03!)
    for sx in (-1.0, 1.0):
        brow_ang = sx * (-0.30 if variant == "beaver_03" else 0.14)
        brow_c = h_pos((sx * 0.064, 0.064, -head_r[2] * 0.83))
        add_ellipsoid(
            m,
            center=brow_c,
            radii=(0.028, 0.011, 0.015),
            seg_u=6,
            seg_v=3,
            color=P["fur_deep"],
            rx=head_pitch,
            ry=head_yaw + sx * 0.22,
            rz=head_roll + brow_ang,
        )

    # Small Round Beaver Ears (bigger on beaver_03!)
    for sx in (-1.0, 1.0):
        ear_c = h_pos((sx * (head_r[0] * 0.78), head_r[1] * 0.72, -0.005))
        add_ellipsoid(
            m,
            center=ear_c,
            radii=ear_r,
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["ear_inner"] if nz < -0.35 else P["fur_dark"],
            rx=head_pitch,
            ry=head_yaw + sx * 0.32,
            rz=head_roll - sx * 0.35,
        )

    # Small cute head fur tuft on top for silhouette charm
    tuft_c = h_pos((0.0, head_r[1] * 0.96, -0.015))
    add_ellipsoid(
        m,
        center=tuft_c,
        radii=(0.032, 0.022, 0.036),
        seg_u=6,
        seg_v=3,
        color=P["fur_light"],
        rx=head_pitch - 0.25,
        ry=head_yaw,
        rz=head_roll,
    )


def make_beaver_01() -> Tuple[MeshBuilder, FeatureTracker]:
    """3) beaver_01 — Standing gnawing beaver, height 0.75 m (~1800 tris)."""
    m = MeshBuilder("Beaver01")
    ft = FeatureTracker()
    _add_beaver_body(m, ft, "beaver_01")
    _scale_to_height(m, 0.75)
    return m, ft


def make_beaver_02() -> Tuple[MeshBuilder, FeatureTracker]:
    """4) beaver_02 — Chubby round beaver, tilted head, 1 prominent tooth, height 0.70 m (~1700 tris)."""
    m = MeshBuilder("Beaver02")
    ft = FeatureTracker()
    _add_beaver_body(m, ft, "beaver_02")
    _scale_to_height(m, 0.70)
    return m, ft


def make_beaver_03() -> Tuple[MeshBuilder, FeatureTracker]:
    """5) beaver_03 — Tall lanky beaver, winding-up pose, big ears, long tail, height 0.85 m (~1700 tris)."""
    m = MeshBuilder("Beaver03")
    ft = FeatureTracker()
    _add_beaver_body(m, ft, "beaver_03")
    _scale_to_height(m, 0.85)
    return m, ft


# ---------------------------------------------------------------------------
# Strict Validation + Programmatic -Z Face / +Z Tail Orientation Verification
# ---------------------------------------------------------------------------

def ensure_orientation_neg_z(
    name: str,
    m: MeshBuilder,
    ft: FeatureTracker,
    is_beaver: bool,
) -> Tuple[bool, str]:
    """Verify eyes/nose(/teeth) are in z < 0 and beaver tail is in z > 0.
    If reversed, rotate 180 deg around Y, re-ground/re-center, and re-verify."""
    def check_now() -> Tuple[bool, str]:
        eyes = ft.z_stats(m, "eyes")
        nose = ft.z_stats(m, "nose")
        teeth = ft.z_stats(m, "teeth")
        tail = ft.z_stats(m, "tail")

        parts_ok = True
        info_bits: List[str] = []
        if eyes is not None:
            info_bits.append(f"глаза z={eyes[1]:+.3f}")
            if not (eyes[2] < 0.0):
                parts_ok = False
        else:
            parts_ok = False
        if nose is not None:
            info_bits.append(f"нос z={nose[1]:+.3f}")
            if not (nose[2] < 0.0):
                parts_ok = False
        else:
            parts_ok = False
        if is_beaver:
            if teeth is not None:
                info_bits.append(f"зубы z={teeth[1]:+.3f}")
                if not (teeth[2] < 0.0):
                    parts_ok = False
            else:
                parts_ok = False
            if tail is not None:
                info_bits.append(f"хвост z={tail[1]:+.3f}")
                if not (tail[1] > 0.0 and tail[2] > 0.05):
                    parts_ok = False
            else:
                parts_ok = False
        return parts_ok, ", ".join(info_bits)

    ok, desc = check_now()
    if not ok:
        # Rotate 180 deg around Y and re-center
        _rotate_y_180(m)
        m.ground_to_zero(center_xz=True)
        _recompute_flat_normals(m)
        ok, desc = check_now()
        desc = "[ROT180] " + desc
    return ok, desc


def validate_character_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    ft: FeatureTracker,
    is_beaver: bool,
    min_tris: int = 1200,
    max_tris: int = 4000,
) -> Dict[str, object]:
    """Verify volume (>0 total & every connected component), 0 boundary edges,
    exact outward flat normals, min_y = 0, centered X/Z, COLOR_0 without UVs/textures,
    triangle budget 1200-4000, and -Z face / +Z tail orientation."""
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
        if area < 1e-10:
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
    min_y_ok = abs(bmin[1]) < 1e-5
    centered_xz = abs(center_x) < 1e-4 and abs(center_z) < 1e-4

    # Inspect exported GLB JSON chunk
    json_len, _ = struct.unpack_from("<I4s", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    single_mesh = len(gltf.get("meshes", [])) == 1 and len(gltf["meshes"][0]["primitives"]) == 1
    attrs = gltf["meshes"][0]["primitives"][0]["attributes"]
    has_color0 = "COLOR_0" in attrs
    has_uv = any(k.startswith("TEXCOORD_") for k in attrs)
    has_textures = bool(gltf.get("textures") or gltf.get("images"))

    orient_ok, orient_desc = ensure_orientation_neg_z(name, m, ft, is_beaver=is_beaver)

    ok = (
        signed_vol > 0.0
        and inverted_parts == 0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and min_y_ok
        and centered_xz
        and single_mesh
        and has_color0
        and not has_uv
        and not has_textures
        and min_tris <= tris <= max_tris
        and orient_ok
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
        "min_y_ok": min_y_ok,
        "centered_xz": centered_xz,
        "single_mesh": single_mesh,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "has_textures": has_textures,
        "orient_ok": orient_ok,
        "orient_desc": orient_desc,
        "ok": ok,
    }


CHARACTER_GENERATORS: Dict[str, Tuple[Callable[[], Tuple[MeshBuilder, FeatureTracker]], bool]] = {
    "wizard_stand": (make_wizard_stand, False),
    "wizard_sit": (make_wizard_sit, False),
    "beaver_01": (make_beaver_01, True),
    "beaver_02": (make_beaver_02, True),
    "beaver_03": (make_beaver_03, True),
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 5 low-poly character .glb models (Batch G1) in props/characters/."
    )
    parser.add_argument(
        "--type",
        choices=list(CHARACTER_GENERATORS.keys()),
        help="Single character model to generate.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory (default: ../props/characters).",
    )
    args = parser.parse_args(argv)

    default_out = Path(__file__).resolve().parent.parent / "props" / "characters"
    out_dir = args.out_dir if args.out_dir is not None else default_out
    out_dir.mkdir(parents=True, exist_ok=True)

    targets = [args.type] if args.type else list(CHARACTER_GENERATORS.keys())
    all_ok = True

    print(
        f"{'Модель':<14} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<21} "
        f"{'min_y':>7} {'cx,cz':>11} {'Объём':>8} {'Инв':>3} {'Дыр':>3} {'Норм':>4} {'OK':>3}  Ориентация (-Z)"
    )
    print("-" * 124)

    for name in targets:
        gen_fn, is_beaver = CHARACTER_GENERATORS[name]
        mesh, ft = gen_fn()
        # Check orientation BEFORE saving GLB (auto-rotates if ever inverted!)
        ensure_orientation_neg_z(name, mesh, ft, is_beaver=is_beaver)
        glb_bytes = mesh.to_glb_bytes()
        out_file = out_dir / f"{name}.glb"
        out_file.write_bytes(glb_bytes)

        rep = validate_character_mesh(name, mesh, glb_bytes, ft, is_beaver=is_beaver)
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        ok_s = "OK" if rep["ok"] else "FAIL"
        print(
            f"{name:<14} {rep['tris']:>6} {dx:.2f} × {dy:.2f} × {dz:.2f} м   "
            f"{bmin[1]:>7.4f} {cx:+.3f},{cz:+.3f} {rep['signed_vol']:>8.4f} "
            f"{rep['inverted_parts']:>3} {rep['boundary_edges']:>3} "
            f"{rep['bad_normal_tris']:>4} {ok_s:>3}  {rep['orient_desc']}"
        )
        if not rep["ok"]:
            all_ok = False
            print(f"  [!] Validation detail for {name}: {rep}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
