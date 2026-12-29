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
    "robe_trim": hex_to_linear("#5E547C"),
    # Belt leather & bright golden buckle: #E8C15A
    "belt_dark": hex_to_linear("#3A2A1E"),
    "belt_main": hex_to_linear("#4E3928"),
    "robe_gold": hex_to_linear("#E8C15A"),
    "robe_gold_shade": hex_to_linear("#C9A142"),
    # Hat: crown #2F2A44, brim darker #262138
    "hat_brim_deep": hex_to_linear("#1E1A2D"),
    "hat_brim": hex_to_linear("#262138"),
    "hat_deep": hex_to_linear("#262138"),
    "hat_main": hex_to_linear("#2F2A44"),
    "hat_light": hex_to_linear("#3C3657"),
    "hat_band": hex_to_linear("#4E4568"),
    # Shadowed head interior under hat brim
    "face_shadow": hex_to_linear("#181524"),
    "face_deep": hex_to_linear("#110E1A"),
    # Beard & mustache: #D8D2C4, darker at roots #BDB6A6
    "beard_hi": hex_to_linear("#E5E0D3"),
    "beard_main": hex_to_linear("#D8D2C4"),
    "beard_shade": hex_to_linear("#CBC4B5"),
    "beard_root": hex_to_linear("#BDB6A6"),
    "beard_deep": hex_to_linear("#ACA595"),
    # Skin (potato nose & big mittens): #C99A78
    "skin_hi": hex_to_linear("#D7AA89"),
    "skin_main": hex_to_linear("#C99A78"),
    "skin_shade": hex_to_linear("#B38463"),
    # Boots
    "boot_dark": hex_to_linear("#3A2B20"),
    "boot_main": hex_to_linear("#4E3A2B"),
    # Staff wood: #6B4E32
    "staff_deep": hex_to_linear("#4D3722"),
    "staff_dark": hex_to_linear("#5C4229"),
    "staff_main": hex_to_linear("#6B4E32"),
    "staff_light": hex_to_linear("#7F5E3D"),
    # Crystal (glowing bright vertex colors): #7FE3C0
    "crystal_core": hex_to_linear("#B6F6E0"),
    "crystal_hi": hex_to_linear("#96EED0"),
    "crystal_main": hex_to_linear("#7FE3C0"),
    "crystal_shade": hex_to_linear("#5CC8A4"),
    # Glowing eyes: #E8E0A0
    "eye_glow": hex_to_linear("#E8E0A0"),
    "eye_hi": hex_to_linear("#F5EFBE"),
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

    def bounds_of(self, m: MeshBuilder, tag: str) -> Optional[Tuple[Vec3, Vec3]]:
        """Return ((min_x, min_y, min_z), (max_x, max_y, max_z)) for vertices tagged with `tag`."""
        xs: List[float] = []
        ys: List[float] = []
        zs: List[float] = []
        for s, e in self.ranges.get(tag, []):
            for i in range(s, e):
                x, y, z = m.positions[i]
                xs.append(x)
                ys.append(y)
                zs.append(z)
        if not xs:
            return None
        return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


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
# Shared Gnome/Dwarf Wizard Sub-Assemblies
# Tiny stout gnome (body ~0.95 m, hat top 1.25 m stand / 0.85 m sit) + GIANT 1.75 m staff!
# Facing NEGATIVE Z (-Z)! Right side is +X, Left side is -X.
# ---------------------------------------------------------------------------

def _add_belt_with_gold_buckle(
    m: MeshBuilder,
    belt_y: float,
    radius_x: float,
    radius_z: float,
    center_z: float = 0.0,
) -> None:
    """Add a sturdy leather gnome belt with a crisp 3D framed golden buckle (#E8C15A) facing -Z."""
    P = WIZARD_PAL
    segs = 14
    belt_h = 0.056
    # Elliptical belt ring matching the wide gnome waist
    rings: List[List[Vec3]] = []
    prof = [
        (0.95, belt_y - belt_h * 0.55),
        (1.03, belt_y - belt_h * 0.42),
        (1.03, belt_y + belt_h * 0.42),
        (0.95, belt_y + belt_h * 0.55),
    ]
    for rf, ry in prof:
        ring: List[Vec3] = []
        for j in range(segs):
            theta = -(2.0 * math.pi * j) / segs
            ring.append((radius_x * rf * math.cos(theta), ry, center_z + radius_z * rf * math.sin(theta)))
        rings.append(ring)

    m.add_loft_rings(
        rings,
        [P["belt_dark"], P["belt_main"], P["belt_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["belt_dark"],
        cap_end_color=P["belt_dark"],
    )

    # 3D Golden Buckle (#E8C15A) centered on front (-Z)
    bz = center_z - radius_z * 1.04
    bw = 0.088
    bh = 0.068
    bt = 0.018
    bar = 0.014
    # Dark backing plate inside the buckle
    add_tapered_box(
        m,
        center=(0.0, belt_y, bz + 0.004),
        size_bot=(bw - 0.010, 0.012),
        size_top=(bw - 0.010, 0.012),
        height=bh - 0.010,
        color=P["belt_dark"],
    )
    # 4 golden frame bars (top, bottom, left, right) + center prong
    add_tapered_box(
        m,
        center=(0.0, belt_y + (bh - bar) * 0.5, bz - 0.004),
        size_bot=(bw, bt),
        size_top=(bw * 0.96, bt * 0.90),
        height=bar,
        color=P["robe_gold"],
        top_color=P["robe_gold"],
        bot_color=P["robe_gold_shade"],
    )
    add_tapered_box(
        m,
        center=(0.0, belt_y - (bh - bar) * 0.5, bz - 0.004),
        size_bot=(bw * 0.96, bt * 0.90),
        size_top=(bw, bt),
        height=bar,
        color=P["robe_gold"],
        top_color=P["robe_gold"],
        bot_color=P["robe_gold_shade"],
    )
    for sx in (-1.0, 1.0):
        add_tapered_box(
            m,
            center=(sx * (bw - bar) * 0.5, belt_y, bz - 0.004),
            size_bot=(bar, bt),
            size_top=(bar, bt),
            height=bh - bar * 1.6,
            color=P["robe_gold"],
            top_color=P["robe_gold"],
            bot_color=P["robe_gold_shade"],
        )
    # Center horizontal buckle tongue pin
    add_tapered_box(
        m,
        center=(0.006, belt_y, bz - 0.007),
        size_bot=(bw * 0.42, 0.011),
        size_top=(bw * 0.42, 0.011),
        height=0.011,
        color=P["robe_gold"],
    )


def _add_wizard_head_hat_beard(
    m: MeshBuilder,
    ft: FeatureTracker,
    head_y: float,
    head_z: float = 0.0,
    brim_y: float = 0.800,
    hat_top_y: float = 1.250,
    beard_bottom_y: float = 0.375,
    head_scale: float = 1.0,
    beard_protrude_z: float = -0.305,
) -> None:
    """Build the gnome/dwarf wizard's oversized hat (Ø0.62 m wavy brim #262138,
    0.45 m crown #2F2A44 with bent-DOWN tip), shadowed face with BIG Ø0.10 m potato nose,
    two flat glowing Ø0.03 m eye spots (#E8E0A0) hidden in shadow, lush 3D volumetric forked
    beard protruding 0.10-0.12 m in -Z (#D8D2C4 / roots #BDB6A6), and short downward mustache."""
    P = WIZARD_PAL

    # 1) Shadowed Head Sphere tucked deep under the low hat brim
    head_r = 0.134 * head_scale
    add_ellipsoid(
        m,
        center=(0.0, head_y, head_z),
        radii=(head_r * 1.03, head_r * 0.96, head_r * 0.96),
        seg_u=12,
        seg_v=7,
        color=lambda nx, ny, nz, iv, iu: P["face_deep"] if nz < -0.05 else P["face_shadow"],
    )

    # Subtle cozy dwarf hair tufts tucked neatly at the back under the hat brim
    for ang_deg in (-142.0, -168.0, 168.0, 142.0):
        ang = math.radians(ang_deg)
        hx = math.sin(ang) * (head_r * 0.82)
        hz = head_z - math.cos(ang) * (head_r * 0.80)
        add_ellipsoid(
            m,
            center=(hx, head_y - 0.036 * head_scale, hz),
            radii=(0.046 * head_scale, 0.048 * head_scale, 0.042 * head_scale),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["beard_root"] if ny > 0.05 else P["beard_shade"],
        )

    # 2) BIG Potato Nose (Ø0.10 m = radius 0.050 m, #C99A78) peeking BOLDLY out in -Z under the brim!
    s_nose = len(m.positions)
    nose_y = head_y - 0.042 * head_scale
    nose_z = head_z - head_r * 1.40

    def potato_deform(x: float, y: float, z: float) -> Vec3:
        # Plump bulbous potato-nose silhouette: wider & fuller at the front tip (-Z) and lower lobe
        zn = _clamp(-z / 0.054, -1.0, 1.0)
        yn = _clamp(y / 0.044, -1.0, 1.0)
        bulb = 1.0 + 0.12 * max(0.0, zn) - 0.18 * max(0.0, -zn)
        droop_y = y - 0.007 * max(0.0, zn) - 0.004 * (1.0 - yn * yn)
        return (x * bulb, droop_y, z)

    add_ellipsoid(
        m,
        center=(0.0, nose_y, nose_z),
        radii=(0.051, 0.043, 0.055),
        seg_u=12,
        seg_v=7,
        color=lambda nx, ny, nz, iv, iu: (
            P["skin_hi"] if ny > 0.25 else (P["skin_shade"] if ny < -0.35 else P["skin_main"])
        ),
        deform=potato_deform,
    )
    ft.mark(m, "nose", s_nose)

    # 3) Two Glowing Eye Spots (#E8E0A0, Ø0.03 m) — flat glowing patches nestled in shadow under brim!
    s_eyes = len(m.positions)
    eye_y = head_y - 0.004 * head_scale
    eye_z = head_z - head_r * 0.995
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.056 * head_scale, eye_y, eye_z),
            radii=(0.0155, 0.0120, 0.0055),  # Ø0.031 m wide, flat glowing spot (NOT round beads!)
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["eye_hi"] if nz < -0.20 else P["eye_glow"],
            ry=sx * 0.26,
        )
    ft.mark(m, "eyes", s_eyes)

    # 4) VOLUMETRIC Sculpted Dwarf Beard (5 overlapping 3D spheres/wedges, cleanly forked twin tip!)
    # Protrudes 0.10-0.12 m forward (-Z) from the chest; roots darker #BDB6A6, body #D8D2C4.
    s_beard = len(m.positions)
    cheek_y = head_y - 0.072 * head_scale
    beard_span = max(0.18, cheek_y - beard_bottom_y)
    belly_front_z = beard_protrude_z

    # 4a) Two lush side-cheek beard bolsters wrapping around cheeks/jaw under hat brim (roots #BDB6A6)
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.100 * head_scale, cheek_y - 0.014, head_z - 0.128),
            radii=(0.074 * head_scale, 0.068 * head_scale, 0.076),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: (
                P["beard_root"] if ny > 0.05 else (P["beard_hi"] if nz < -0.35 else P["beard_main"])
            ),
            ry=sx * -0.25,
            rz=sx * 0.18,
        )

    # 4b) Big volumetric central upper-mid beard cushion protruding far forward in -Z!
    core_cy = cheek_y - beard_span * 0.28
    core_rz = 0.092
    core_cz = belly_front_z + core_rz + 0.014  # sits smoothly behind front mustache while bulging 0.11 m from chest

    def beard_core_deform(x: float, y: float, z: float) -> Vec3:
        yn = _clamp(y / 0.085, -1.0, 1.0)
        # Wide at cheeks, tapering cleanly downward into the fork; rich round 3D volume in -Z
        taper_x = 1.0 + 0.14 * yn - 0.22 * max(0.0, -yn)
        bulge_z = 1.0 + 0.08 * (1.0 - yn * yn) if z < 0 else 0.90
        return (x * taper_x, y, z * bulge_z)

    add_ellipsoid(
        m,
        center=(0.0, core_cy, core_cz),
        radii=(0.124 * head_scale, max(0.072, beard_span * 0.34), core_rz),
        seg_u=12,
        seg_v=7,
        color=lambda nx, ny, nz, iv, iu: (
            P["beard_root"]
            if ny > 0.30
            else (P["beard_hi"] if (nz < -0.45 and ny > -0.20) else (P["beard_shade"] if ny < -0.35 else P["beard_main"]))
        ),
        deform=beard_core_deform,
    )

    # 4c) Two soft sculpted side-taper cheek swells (blend smoothly INTO the two main prongs — no extra spikes!)
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.092 * head_scale, cheek_y - beard_span * 0.42, belly_front_z + 0.096),
            radii=(0.060 * head_scale, max(0.064, beard_span * 0.32), 0.064),
            seg_u=9,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: (
                P["beard_root"] if ny > 0.35 else (P["beard_main"] if nz < -0.2 else P["beard_shade"])
            ),
            rz=sx * -0.22,
        )

    # 4d) Two MAIN FORKED lower beard strands (кончик раздвоен на две пряди!)
    # Thick lush volumetric wedges flowing seamlessly from cheeks/mid-beard into TWO crisp forked prongs!
    for sx in (-1.0, 1.0):
        fork_pts: List[Vec3] = [
            (sx * 0.056 * head_scale, cheek_y - beard_span * 0.14, belly_front_z + 0.088),
            (sx * 0.062 * head_scale, cheek_y - beard_span * 0.44, belly_front_z + 0.056),
            (sx * 0.066 * head_scale, cheek_y - beard_span * 0.74, belly_front_z + 0.052),
            (sx * 0.070 * head_scale, beard_bottom_y + 0.032, belly_front_z + 0.058),
        ]
        fork_rads: List[Tuple[float, float]] = [
            (0.074, 0.068),
            (0.064, 0.062),
            (0.044, 0.046),
            (0.022, 0.024),
        ]
        fork_tip = (sx * 0.074 * head_scale, beard_bottom_y, belly_front_z + 0.062)
        f_seg_cols = [
            [P["beard_root"] if j in (0, 1, 8, 9) else P["beard_main"] for j in range(10)],
            [P["beard_hi"] if j in (2, 3, 4, 5) else P["beard_main"] for j in range(10)],
            [P["beard_hi"] if j in (2, 3, 4, 5) else P["beard_shade"] for j in range(10)],
        ]
        add_curved_tube(
            m,
            fork_pts,
            fork_rads,
            segments=10,
            band_colors=[P["beard_main"]],
            per_segment_colors=f_seg_cols,
            cap_start=True,
            cap_end=False,
            apex_end=fork_tip,
            cap_start_color=P["beard_root"],
            cap_end_color=P["beard_hi"],
            up_hint=(0.0, 0.0, -1.0),
        )
    ft.mark(m, "beard", s_beard)

    # 5) Short Soft Downward Mustache (две короткие пряди вниз — clearly layered ON TOP of upper beard!)
    # Sweeps cleanly downward & outward from beneath the big potato nose with soft rounded tips!
    for sx in (-1.0, 1.0):
        # Positioned proudly IN FRONT of the upper beard surface (-Z) so both locks read crisply
        mz0 = min(nose_z - 0.005, belly_front_z + 0.045)
        mz1 = belly_front_z + 0.012
        mz2 = belly_front_z + 0.002
        mz3 = belly_front_z + 0.014
        m_pts: List[Vec3] = [
            (sx * 0.012, nose_y - 0.032, mz0),
            (sx * 0.052, nose_y - 0.046, mz1),
            (sx * 0.086, nose_y - 0.078, mz2),
            (sx * 0.098, nose_y - 0.112, mz3),
        ]
        m_rads: List[Tuple[float, float]] = [
            (0.024, 0.020),
            (0.030, 0.025),
            (0.027, 0.023),
            (0.020, 0.018),
        ]
        add_curved_tube(
            m,
            m_pts,
            m_rads,
            segments=8,
            band_colors=[P["beard_hi"], P["beard_hi"], P["beard_main"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["beard_root"],
            cap_end_color=P["beard_main"],
            up_hint=(0.0, 0.0, -1.0),
        )
        # Soft rounded blunt mustache tip (never looks like fangs!)
        add_ellipsoid(
            m,
            center=(sx * 0.099, nose_y - 0.118, mz3 + 0.002),
            radii=(0.021, 0.019, 0.018),
            seg_u=7,
            seg_v=4,
            color=P["beard_hi"],
        )

    # 6) Giant Oversized Gnome Hat (Ø0.62 m wavy brim #262138 + 0.45 m crown #2F2A44 bent DOWN!)
    s_hat = len(m.positions)
    brim_r = 0.310  # Exact Ø0.62 m!
    brim_segs = 20

    s_brim = len(m.positions)
    brim_rings: List[List[Vec3]] = []
    # (r_frac, y_off_base, front_droop, wave_amp)
    brim_profile = [
        (0.45, -0.022, -0.012, 0.004),  # inner underside tucked cleanly onto head
        (0.82, -0.028, -0.030, 0.014),  # mid underside
        (1.00, -0.010, -0.038, 0.018),  # outer wavy edge (exact r = 0.310 -> Ø0.62 m!)
        (0.96, +0.010, -0.032, 0.016),  # outer upper bevel
        (0.50, +0.024, -0.010, 0.005),  # inner crown base junction
    ]
    for r_f, y_o, f_drp, w_amp in brim_profile:
        ring: List[Vec3] = []
        rr = brim_r * r_f
        for j in range(brim_segs):
            theta = -(2.0 * math.pi * j) / brim_segs
            ct, st = math.cos(theta), math.sin(theta)
            x = rr * ct
            z = head_z + rr * st
            # st == -1 is FRONT (-Z): brim pulls low over forehead/eyes to shadow them while letting nose & eyes peek!
            front_w = max(0.0, -st)
            back_w = max(0.0, st)
            # Gentle organic waviness along the outer edge
            wave = w_amp * (0.65 * math.sin(3.0 * theta + 0.45) + 0.35 * math.cos(5.0 * theta - 0.3))
            y = brim_y + y_o + f_drp * (front_w ** 1.15) - 0.008 * back_w + wave
            ring.append((x, y, z))
        brim_rings.append(ring)

    m.add_loft_rings(
        brim_rings,
        [P["hat_brim_deep"], P["hat_brim_deep"], P["hat_brim"], P["hat_brim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["hat_brim_deep"],
        cap_end_color=P["hat_brim"],
    )
    ft.mark(m, "hat_brim", s_brim)

    # Hatband around base of crown (#4E4568) + subtle golden clasp (#E8C15A)
    band_y0 = brim_y + 0.006
    band_y1 = brim_y + 0.056
    m.add_lathe_y(
        [(0.166, band_y0), (0.170, band_y0 + 0.025), (0.156, band_y1)],
        segments=14,
        band_colors=[P["hat_band"], P["robe_dark"]],
        center_xz=(0.0, head_z + 0.006),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=P["hat_brim_deep"],
        cap_top_color=P["hat_main"],
    )
    add_tapered_box(
        m,
        center=(0.0, band_y0 + 0.026, head_z - 0.164),
        size_bot=(0.054, 0.016),
        size_top=(0.050, 0.016),
        height=0.042,
        color=P["robe_gold"],
        rx=0.14,
    )
    add_tapered_box(
        m,
        center=(0.0, band_y0 + 0.026, head_z - 0.170),
        size_bot=(0.026, 0.009),
        size_top=(0.024, 0.009),
        height=0.022,
        color=P["hat_brim_deep"],
        rx=0.14,
    )

    # Tall Crown (0.45 m high on stand) rising to exact `hat_top_y` with BENT-DOWN floppy tip!
    crown_h = max(0.28, hat_top_y - brim_y)
    hs = crown_h / 0.450  # 1.0 for standing gnome (0.45 m crown), scaled slightly for seated
    raw_curve = [
        # (x_off, y_rel_at_045, z_off, radius)
        (0.000, 0.004, 0.006, 0.164),
        (-0.008, 0.092, 0.016, 0.148),
        (-0.022, 0.184, 0.032, 0.128),
        (-0.042, 0.276, 0.056, 0.106),
        (-0.070, 0.352, 0.088, 0.084),
        (-0.108, 0.396, 0.128, 0.064),  # arch crest: upper rim reaches exact crown_h above brim!
        (-0.150, 0.388, 0.170, 0.048),  # bending clearly DOWNWARD!
        (-0.188, 0.346, 0.208, 0.034),  # drooping downward
        (-0.218, 0.292, 0.238, 0.021),
        (-0.238, 0.246, 0.258, 0.011),
    ]
    c_pts: List[Vec3] = [
        (xo, brim_y + yr * hs, head_z + zo) for xo, yr, zo, _ in raw_curve
    ]
    c_rads: List[Tuple[float, float]] = [(rr, rr * 0.96) for _, _, _, rr in raw_curve]
    crown_tip = (-0.252, brim_y + 0.210 * hs, head_z + 0.272)

    crown_segs = 14
    # Smooth clean fabric shading by height band (NO checkerboard!)
    c_band_cols = [
        P["hat_deep"],   # base crease above hatband
        P["hat_main"],
        P["hat_main"],
        P["hat_main"],
        P["hat_light"],  # upper crest catchlight
        P["hat_main"],   # arch bend
        P["hat_main"],   # drooping tip
        P["hat_deep"],
        P["hat_deep"],
    ]

    s_crown = len(m.positions)
    add_curved_tube(
        m,
        c_pts,
        c_rads,
        segments=crown_segs,
        band_colors=c_band_cols,
        cap_start=True,
        cap_end=False,
        apex_end=crown_tip,
        cap_start_color=P["hat_deep"],
        cap_end_color=P["hat_deep"],
        up_hint=(0.0, 0.0, -1.0),
    )
    # Fine-tune exact crown crest height to hit `hat_top_y` within 1 mm
    crown_max_y = max(m.positions[i][1] for i in range(s_crown, len(m.positions)))
    if crown_max_y > brim_y + 0.05:
        y_scale = (hat_top_y - brim_y) / (crown_max_y - brim_y)
        for i in range(s_crown, len(m.positions)):
            px, py, pz = m.positions[i]
            m.positions[i] = (px, brim_y + (py - brim_y) * y_scale, pz)

    ft.mark(m, "hat", s_hat)


def _add_wizard_mitten(
    m: MeshBuilder,
    center: Vec3,
    scale: float = 1.32,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
    side: float = 1.0,  # +1 for right hand (+X), -1 for left hand (-X)
) -> None:
    """Add a LARGE chunky gnome mitten hand («крупная варежка») in warm skin tone #C99A78."""
    P = WIZARD_PAL
    # Big plump rounded palm/fingers lobe
    add_ellipsoid(
        m,
        center=center,
        radii=(0.045 * scale, 0.039 * scale, 0.058 * scale),
        seg_u=10,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: P["skin_hi"] if ny > 0.25 else P["skin_main"],
        rx=rx,
        ry=ry,
        rz=rz,
    )
    # Chunky thumb lobe tucked on the inner side (-side in X)
    thumb_local = (-side * 0.036 * scale, 0.010 * scale, -0.014 * scale)
    thumb_pos = _xform_local(thumb_local, center, rx=rx, ry=ry, rz=rz)
    add_ellipsoid(
        m,
        center=thumb_pos,
        radii=(0.023 * scale, 0.022 * scale, 0.032 * scale),
        seg_u=8,
        seg_v=5,
        color=P["skin_shade"],
        rx=rx,
        ry=ry + side * 0.45,
        rz=rz,
    )


def _gnome_staff_center_at_y(
    base_x: float,
    base_z: float,
    y: float,
    shaft_top_y: float = 1.440,
) -> Vec3:
    """Return the exact 3D centerline of the slightly curved gnome staff at height `y`.
    Stays strictly vertical near y = 0 so the grounded base sits 100% flat on min_y = 0."""
    t = _clamp(y / max(1e-5, shaft_top_y), 0.0, 1.0)
    # Smoothly ramp curve from 0 at the base (smoothstep^2) so tangent at y = 0 is pure +Y!
    ramp = (t * t) * (3.0 - 2.0 * t)
    dx = ramp * (0.032 * math.sin(t * math.pi * 1.35) + 0.010 * math.sin(t * math.pi * 2.6))
    dz = ramp * (-0.018 * math.sin(t * math.pi * 1.30))
    return (base_x + dx, y, base_z + dz)


def _add_wizard_staff(
    m: MeshBuilder,
    ft: FeatureTracker,
    base_x: float,
    base_z: float,
    grip_y: float = 0.650,
    total_height: float = 1.750,
    crystal_diam: float = 0.220,
    crystal_height: float = 0.310,
) -> None:
    """Add a MASSIVE 1.75 m gnarled wooden gnome staff:
    - Shaft Ø0.07 m (r = 0.035 m) with gentle organic curve & thickened root base at min_y = 0
    - BIG glowing crystal octahedron Ø0.22 m (#7FE3C0) at the top (apex == total_height)
    - 3 organic short wooden twigs/offshoots cradling the crystal."""
    P = WIZARD_PAL
    s_staff = len(m.positions)

    # Crystal spans [total_height - crystal_height .. total_height]; center at total_height - 0.5*h
    crys_center_y = total_height - crystal_height * 0.50
    shaft_top_y = total_height - crystal_height * 0.96  # ~1.452 m, cradles crystal bottom cleanly

    # --- A) Slightly Curved Wooden Shaft (Ø0.07 m, thickened at ground y = 0) ---
    n_s = 13
    s_pts: List[Vec3] = []
    s_rads: List[Tuple[float, float]] = []
    for i in range(n_s):
        t = i / (n_s - 1)
        yy = t * shaft_top_y
        pt = _gnome_staff_center_at_y(base_x, base_z, yy, shaft_top_y=shaft_top_y)
        # Base radius: Ø0.07 m -> r = 0.035 m; thickened flared base at ground (r = 0.056 m!)
        if t < 0.16:
            u = t / 0.16
            r = _lerp(0.056, 0.036, u ** 0.72)
        elif t > 0.86:
            u = (t - 0.86) / 0.14
            r = _lerp(0.036, 0.052, u ** 1.15)
        else:
            # Subtle natural wood knots/bulges along the Ø0.07 m shaft
            r = 0.035 * (1.0 + 0.055 * math.sin(t * math.pi * 5.0))
        s_pts.append(pt)
        s_rads.append((r, r * (1.0 + 0.04 * math.cos(i * 1.7))))

    s_segs = 10
    s_per_seg: List[List[ColorRGB]] = []
    for b in range(n_s - 1):
        row = []
        for j in range(s_segs):
            if b == 0:
                row.append(P["staff_deep"] if j % 2 == 0 else P["staff_dark"])
            elif b == n_s - 2:
                row.append(P["staff_dark"] if j % 2 == 0 else P["staff_main"])
            else:
                row.append(P["staff_main"] if (j + b) % 2 == 0 else (P["staff_light"] if j % 3 == 0 else P["staff_dark"]))
        s_per_seg.append(row)

    add_curved_tube(
        m,
        s_pts,
        s_rads,
        segments=s_segs,
        band_colors=[P["staff_main"]],
        per_segment_colors=s_per_seg,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["staff_deep"],
        cap_end_color=P["staff_dark"],
        up_hint=(1.0, 0.0, 0.0),
    )

    # Subtle gnarled root-foot reinforcement ring sitting 100% flat on ground y = 0.000
    root_pts = [
        (base_x, 0.000, base_z),
        (base_x, 0.035, base_z),
        (base_x, 0.080, base_z),
    ]
    add_curved_tube(
        m,
        root_pts,
        [(0.060, 0.056), (0.053, 0.050), (0.041, 0.040)],
        segments=8,
        band_colors=[P["staff_deep"], P["staff_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["staff_deep"],
        cap_end_color=P["staff_dark"],
        up_hint=(1.0, 0.0, 0.0),
    )

    # Decorative carved wooden grip bands bracketing the right hand at `grip_y`
    for dy_ring in (-0.068, +0.068):
        p0 = _gnome_staff_center_at_y(base_x, base_z, grip_y + dy_ring - 0.014, shaft_top_y=shaft_top_y)
        p1 = _gnome_staff_center_at_y(base_x, base_z, grip_y + dy_ring, shaft_top_y=shaft_top_y)
        p2 = _gnome_staff_center_at_y(base_x, base_z, grip_y + dy_ring + 0.014, shaft_top_y=shaft_top_y)
        add_curved_tube(
            m,
            [p0, p1, p2],
            [0.036, 0.044, 0.036],
            segments=8,
            band_colors=[P["staff_deep"], P["belt_main"]],
            cap_start=True,
            cap_end=True,
            up_hint=(1.0, 0.0, 0.0),
        )

    # Carved wooden bough collar just below the big crystal
    top_c = _gnome_staff_center_at_y(base_x, base_z, shaft_top_y, shaft_top_y=shaft_top_y)
    col_p0 = _gnome_staff_center_at_y(base_x, base_z, shaft_top_y - 0.065, shaft_top_y=shaft_top_y)
    col_p1 = _gnome_staff_center_at_y(base_x, base_z, shaft_top_y - 0.025, shaft_top_y=shaft_top_y)
    col_p2 = (top_c[0], shaft_top_y + 0.025, top_c[2])
    add_curved_tube(
        m,
        [col_p0, col_p1, col_p2],
        [0.046, 0.062, 0.052],
        segments=10,
        band_colors=[P["staff_dark"], P["staff_light"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["staff_deep"],
        cap_end_color=P["staff_dark"],
        up_hint=(1.0, 0.0, 0.0),
    )

    # --- B) 3 Organic Short Wooden Twigs / Offshoots Around the Ø0.22 m Crystal ---
    # Each twig sprouts asymmetrically from the staff head & curls around the crystal!
    twig_specs = [
        # (angle_rad, base_y_off, radial_reach, tip_h_frac, r_base, has_fork)
        (0.45, -0.025, crystal_diam * 0.66, 0.72, 0.022, True),   # main curling branch + mini fork
        (2.55, -0.040, crystal_diam * 0.62, 0.54, 0.020, False),  # shorter opposite gnarly branch
        (4.55, -0.018, crystal_diam * 0.64, 0.62, 0.019, False),  # third side offshoot
    ]
    for ang, by_off, reach, h_frac, rb, has_fork in twig_specs:
        ca, sa = math.cos(ang), math.sin(ang)
        # Slight tangential twist so the twigs look like real crooked forest branches
        ta, tb = -sa, ca
        p0 = (top_c[0] + ca * 0.032, shaft_top_y + by_off, top_c[2] + sa * 0.032)
        p1 = (top_c[0] + ca * (reach * 0.78) + ta * 0.015, shaft_top_y + crystal_height * (h_frac * 0.36), top_c[2] + sa * (reach * 0.78) + tb * 0.015)
        p2 = (top_c[0] + ca * reach + ta * 0.028, shaft_top_y + crystal_height * (h_frac * 0.74), top_c[2] + sa * reach + tb * 0.028)
        p3 = (top_c[0] + ca * (reach * 0.84) + ta * 0.018, shaft_top_y + crystal_height * (h_frac * 0.94), top_c[2] + sa * (reach * 0.84) + tb * 0.018)
        tip = (top_c[0] + ca * (reach * 0.74) + ta * 0.012, shaft_top_y + crystal_height * (h_frac * 1.06), top_c[2] + sa * (reach * 0.74) + tb * 0.012)
        add_curved_tube(
            m,
            [p0, p1, p2, p3],
            [rb, rb * 0.76, rb * 0.56, rb * 0.34],
            segments=6,
            band_colors=[P["staff_dark"], P["staff_main"], P["staff_light"]],
            cap_start=True,
            cap_end=False,
            apex_end=tip,
            cap_start_color=P["staff_deep"],
            cap_end_color=P["staff_light"],
        )
        if has_fork:
            # Tiny short side-twig offshoot branching outward from p1
            fp1 = (
                p1[0] + ca * 0.048 - ta * 0.035,
                p1[1] + 0.048,
                p1[2] + sa * 0.048 - tb * 0.035,
            )
            ftip = (
                p1[0] + ca * 0.068 - ta * 0.052,
                p1[1] + 0.082,
                p1[2] + sa * 0.068 - tb * 0.052,
            )
            add_curved_tube(
                m,
                [p1, fp1],
                [rb * 0.55, rb * 0.28],
                segments=5,
                band_colors=[P["staff_main"]],
                cap_start=True,
                cap_end=False,
                apex_end=ftip,
                cap_start_color=P["staff_dark"],
                cap_end_color=P["staff_light"],
            )

    # --- C) LARGE Glowing Crystal Octahedron (Ø0.22 m, #7FE3C0) ---
    s_crys = len(m.positions)
    add_crystal_octahedron(
        m,
        center=(top_c[0], crys_center_y, top_c[2]),
        diameter=crystal_diam,
        height=crystal_height,
        rx=0.0,
        ry=0.22,
        rz=0.0,
    )
    ft.mark(m, "crystal", s_crys)
    ft.mark(m, "staff", s_staff)


def _add_wizard_capelet(
    m: MeshBuilder,
    shoulder_y: float,
    center_z: float = 0.0,
    radius_bot: float = 0.265,
    radius_top: float = 0.145,
    height: float = 0.145,
) -> None:
    """Add a wide scalloped gnome shoulder mantle / capelet."""
    P = WIZARD_PAL
    segs = 16
    rings: List[List[Vec3]] = []
    steps = [
        (0.00, 1.00, 0.014),
        (0.28, 0.95, 0.008),
        (0.68, 0.78, 0.003),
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
            x = rr * ct * 1.06
            z = center_z + rr * st * 0.92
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
# 1) wizard_stand — Гном-колдун (стоит): тело ~0.95 м, до шляпы 1.25 м, посох 1.75 м
# ---------------------------------------------------------------------------

def make_wizard_stand() -> Tuple[MeshBuilder, FeatureTracker]:
    """Standing dwarf/gnome wizard:
    - Tiny stout proportions (body ~0.95 m, hat top 1.25 m; head+hat = half of height)
    - Wide flared Ø0.55 m robe to the ground with 10 sculpted folds, uneven hem, #E8C15A buckle
    - Almost hidden tiny boot tips, short arms with LARGE mittens (right hand at y = 0.65 m)
    - Oversized Ø0.62 m wavy hat (#262138 brim, 0.45 m #2F2A44 crown with bent-DOWN tip)
    - Shadowed face with Ø0.10 m potato nose + two Ø0.03 m glowing eye spots (#E8E0A0)
    - Volumetric 3D forked beard protruding 0.10-0.12 m in -Z + short downward mustache
    - MASSIVE 1.75 m wooden staff (Ø0.07 m, thickened at ground, Ø0.22 m crystal + 3 twigs)."""
    m = MeshBuilder("WizardStand")
    ft = FeatureTracker()
    P = WIZARD_PAL

    # --- A) Flared 10-Fold Robe to Ground (bottom Ø0.55 m, uneven hem, short & wide) ---
    s_robe = len(m.positions)
    n_folds = 10
    robe_segs = n_folds * 2  # 20 vertices: 10 ridges + 10 valleys!
    # (y, r_ridge, r_valley, hem_w)
    robe_levels = [
        (0.006, 0.275, 0.240, 1.00),  # bottom uneven hem: max radius 0.275 -> exact Ø0.55 m!
        (0.068, 0.268, 0.236, 0.65),  # decorative hem trim band
        (0.165, 0.254, 0.228, 0.30),
        (0.270, 0.236, 0.218, 0.10),
        (0.365, 0.212, 0.204, 0.00),  # waist under belt
        (0.455, 0.222, 0.216, 0.00),  # stout gnome belly/chest
        (0.555, 0.216, 0.212, 0.00),  # wide gnome shoulders
        (0.635, 0.140, 0.138, 0.00),  # neck collar
    ]
    # Uneven scalloped hem offsets (min reaches exact 0.000!)
    hem_y_pattern = [
        -0.006, +0.012, -0.004, +0.018, -0.006,
        +0.010, -0.003, +0.016, -0.006, +0.011,
        -0.005, +0.015, -0.006, +0.009, -0.004,
        +0.017, -0.006, +0.012, -0.003, +0.014,
    ]
    robe_rings: List[List[Vec3]] = []
    for li, (ry, r_hi, r_lo, hw) in enumerate(robe_levels):
        ring: List[Vec3] = []
        for j in range(robe_segs):
            theta = -(2.0 * math.pi * j) / robe_segs
            is_ridge = (j % 2 == 0)
            rr = r_hi if is_ridge else r_lo
            # Slight organic asymmetry on lower skirt
            asym = 1.0 + hw * 0.025 * math.sin(3.0 * theta + 0.5)
            x = rr * asym * math.cos(theta)
            # Slightly narrower in Z at upper torso, round Ø0.55 m at bottom hem
            z_ratio = _lerp(1.00, 0.88, _clamp((ry - 0.15) / 0.45, 0.0, 1.0))
            z = rr * asym * z_ratio * math.sin(theta)
            y = max(0.0, ry + hem_y_pattern[j] * hw)
            ring.append((x, y, z))
        robe_rings.append(ring)

    robe_per_seg: List[List[ColorRGB]] = []
    for b in range(len(robe_levels) - 1):
        row = []
        for j in range(robe_segs):
            if b == 0:
                row.append(P["robe_trim"] if j % 2 == 0 else P["robe_light"])
            elif b >= 4:
                # Clean stout upper torso in #3A3550 / #4E4568 (no checkerboard)
                row.append(P["robe_light"] if b == 5 else P["robe_dark"])
            else:
                # Crisp light/shadow contrast on the 10 vertical drapery folds!
                row.append(P["robe_light"] if j % 2 == 0 else P["robe_dark"])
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
    ft.mark(m, "torso", s_robe)

    # Almost-hidden tiny boot tips barely peeking out under the front hem (-Z), grounded at y = 0
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.095, 0.028, -0.220),
            radii=(0.044, 0.028, 0.058),
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            ry=sx * -0.14,
        )

    # --- B) Belt with Golden Buckle (#E8C15A) + Cozy Left-Hip Belt Pouch ---
    _add_belt_with_gold_buckle(m, belt_y=0.350, radius_x=0.222, radius_z=0.205, center_z=0.0)
    add_ellipsoid(
        m,
        center=(-0.228, 0.290, -0.050),
        radii=(0.046, 0.056, 0.048),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.25 else P["staff_dark"],
        rz=0.14,
    )

    # --- C) Layered Gnome Shoulder Mantle / Capelet ---
    _add_wizard_capelet(m, shoulder_y=0.635, center_z=0.0, radius_bot=0.268, radius_top=0.145, height=0.145)

    # --- D) Staff Position & GIANT 1.75 m Gnarled Staff ---
    # Placed cleanly outside the Ø0.62 m hat brim (distance ~0.41 m > 0.31 + 0.035 m)
    staff_base_x = 0.365
    staff_base_z = -0.145
    grip_y = 0.650
    _add_wizard_staff(
        m,
        ft=ft,
        base_x=staff_base_x,
        base_z=staff_base_z,
        grip_y=grip_y,
        total_height=1.750,
        crystal_diam=0.220,
        crystal_height=0.310,
    )
    grip_pt = _gnome_staff_center_at_y(staff_base_x, staff_base_z, grip_y, shaft_top_y=1.750 - 0.310 * 0.96)

    # --- E) Short Stubby Arms + BIG Chunky Mittens (Right Hand Grips Staff at y = 0.65 m!) ---
    # Left short arm (-X)
    l_arm_pts = [
        (-0.190, 0.580, 0.000),
        (-0.262, 0.525, -0.040),
        (-0.296, 0.460, -0.082),
    ]
    add_curved_tube(
        m,
        l_arm_pts,
        [(0.068, 0.066), (0.080, 0.076), (0.098, 0.090)],
        segments=9,
        band_colors=[P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 0.0, -1.0),
    )
    _add_wizard_mitten(
        m,
        center=(-0.312, 0.418, -0.105),
        scale=1.32,
        rx=0.42,
        ry=-0.18,
        rz=-0.20,
        side=-1.0,
    )

    # Right short arm (+X) reaching out & slightly up to grip the giant staff at EXACT y = 0.65 m!
    r_arm_pts = [
        (+0.190, 0.585, 0.000),
        (+0.268, 0.608, -0.056),
        (grip_pt[0] - 0.036, grip_pt[1] - 0.008, grip_pt[2] + 0.024),
    ]
    add_curved_tube(
        m,
        r_arm_pts,
        [(0.068, 0.066), (0.080, 0.076), (0.096, 0.088)],
        segments=9,
        band_colors=[P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )
    s_rhand = len(m.positions)
    _add_wizard_mitten(
        m,
        center=(grip_pt[0] - 0.004, grip_pt[1], grip_pt[2] + 0.004),
        scale=1.35,
        rx=0.05,
        ry=0.22,
        rz=0.08,
        side=+1.0,
    )
    ft.mark(m, "right_hand", s_rhand)

    # --- F) Gnome Head, Potato Nose, Glowing Eyes, Volumetric Forked Beard, Giant Hat (1.25 m!) ---
    # Chest front surface at y = 0.45 is z ≈ -0.195 -> beard front at z = -0.310 (+0.115 m protrusion!)
    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=0.725,
        head_z=-0.005,
        brim_y=0.800,
        hat_top_y=1.250,
        beard_bottom_y=0.382,
        head_scale=1.0,
        beard_protrude_z=-0.310,
    )

    m.ground_to_zero(center_xz=True)
    _recompute_flat_normals(m)
    return m, ft


# ---------------------------------------------------------------------------
# 2) wizard_sit — Гном-колдун (сидит на пне): до шляпы 0.85 м, посох вертикально 1.75 м
# ---------------------------------------------------------------------------

def make_wizard_sit() -> Tuple[MeshBuilder, FeatureTracker]:
    """Sitting dwarf/gnome wizard (as if perched on a stump):
    - Short legs dangling down in front (-Z), straight upright back, flat seated underside
    - Hat top at exact 0.85 m (same Ø0.62 m wavy brim & bent-down crown!)
    - Same big Ø0.10 m potato nose, Ø0.03 m glowing eyes, volumetric forked beard (+0.11 m in -Z)
    - Vertical GIANT 1.75 m wooden staff in right hand, resting on ground (min_y = 0)
    - Facing -Z, min_y = 0, centered X/Z = 0."""
    m = MeshBuilder("WizardSit")
    ft = FeatureTracker()
    P = WIZARD_PAL

    torso_z = 0.055
    seat_y = 0.148

    # --- A) Seated Stout Gnome Torso & Hip Robe (flat seat underside at seat_y, straight back) ---
    s_torso = len(m.positions)
    hip_segs = 16
    hip_levels = [
        (seat_y, 0.236, 0.195),
        (0.195, 0.240, 0.198),
        (0.250, 0.214, 0.184),  # waist under belt
        (0.320, 0.218, 0.186),  # stout chest
        (0.375, 0.206, 0.175),  # shoulders
        (0.415, 0.135, 0.128),  # neck collar
    ]
    hip_rings: List[List[Vec3]] = []
    for li, (ry, rx, rz) in enumerate(hip_levels):
        ring: List[Vec3] = []
        fold_w = max(0.0, 1.0 - li / 2.5)
        for j in range(hip_segs):
            theta = -(2.0 * math.pi * j) / hip_segs
            fold = 1.0 + fold_w * (0.045 if j % 2 == 0 else -0.045)
            x = rx * fold * math.cos(theta)
            z_back = 0.030 * fold_w if math.sin(theta) > 0 else 0.0
            z = torso_z + (rz * fold + z_back) * math.sin(theta)
            ring.append((x, ry, z))
        hip_rings.append(ring)

    hip_per_seg = [
        [P["robe_light"] if j % 2 == 0 else P["robe_dark"] for j in range(hip_segs)]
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
    ft.mark(m, "torso", s_torso)

    # Back robe hem draped smoothly behind the seated hips (+Z) on the stump plane
    skirt_back_pts = [
        (0.0, seat_y + 0.056, torso_z + 0.085),
        (0.0, seat_y + 0.044, torso_z + 0.165),
        (0.0, seat_y + 0.032, torso_z + 0.220),
    ]
    add_curved_tube(
        m,
        skirt_back_pts,
        [(0.232, 0.052), (0.222, 0.040), (0.175, 0.028)],
        segments=10,
        band_colors=[P["robe_dark"], P["robe_light"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- B) Short Gnome Legs Dangling Down in Front (-Z) ---
    for sx in (-1.0, 1.0):
        # Short horizontal thigh in robe
        thigh_pts = [
            (sx * 0.105, seat_y + 0.044, torso_z - 0.010),
            (sx * 0.114, seat_y + 0.044, -0.075),
            (sx * 0.118, seat_y + 0.036, -0.175),
        ]
        add_curved_tube(
            m,
            thigh_pts,
            [(0.090, 0.066), (0.086, 0.064), (0.080, 0.060)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_mid"],
            up_hint=(0.0, 1.0, 0.0),
        )
        # Rounded knee
        add_ellipsoid(
            m,
            center=(sx * 0.118, seat_y + 0.032, -0.184),
            radii=(0.080, 0.064, 0.068),
            seg_u=8,
            seg_v=5,
            color=P["robe_light"] if sx > 0 else P["robe_mid"],
        )
        # Short vertical shin hanging DOWN (dangling!)
        shin_pts = [
            (sx * 0.118, seat_y + 0.022, -0.192),
            (sx * 0.116, 0.115, -0.200),
            (sx * 0.115, 0.066, -0.206),
        ]
        add_curved_tube(
            m,
            shin_pts,
            [(0.074, 0.072), (0.078, 0.074), (0.082, 0.076)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_trim"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_deep"],
            up_hint=(0.0, 0.0, -1.0),
        )
        # Cute stubby gnome boot dangling down above ground (y ≈ 0.032 .. 0.088 m)
        add_ellipsoid(
            m,
            center=(sx * 0.116, 0.056, -0.244),
            radii=(0.050, 0.034, 0.074),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            rx=-0.26,  # toes drooping slightly downward as feet dangle!
            ry=sx * -0.12,
        )

    # Draped central lap robe hanging down between the dangling legs
    lap_pts = [
        (0.0, seat_y + 0.060, torso_z - 0.050),
        (0.0, seat_y + 0.052, -0.125),
        (0.0, seat_y + 0.015, -0.198),
        (0.0, 0.078, -0.212),
    ]
    add_curved_tube(
        m,
        lap_pts,
        [(0.135, 0.044), (0.130, 0.042), (0.132, 0.038), (0.140, 0.034)],
        segments=8,
        band_colors=[P["robe_mid"], P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- C) Belt with Golden Buckle (#E8C15A), Left Pouch & Shoulder Capelet ---
    _add_belt_with_gold_buckle(m, belt_y=0.242, radius_x=0.220, radius_z=0.190, center_z=torso_z)
    add_ellipsoid(
        m,
        center=(-0.225, 0.215, torso_z - 0.030),
        radii=(0.042, 0.048, 0.044),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.2 else P["staff_dark"],
        rz=0.16,
    )
    _add_wizard_capelet(m, shoulder_y=0.415, center_z=torso_z, radius_bot=0.258, radius_top=0.138, height=0.125)

    # --- D) Vertical GIANT 1.75 m Staff in Right Hand, Resting on Ground (min_y = 0) ---
    staff_base_x = 0.365
    staff_base_z = -0.105
    grip_y = 0.405
    _add_wizard_staff(
        m,
        ft=ft,
        base_x=staff_base_x,
        base_z=staff_base_z,
        grip_y=grip_y,
        total_height=1.750,
        crystal_diam=0.220,
        crystal_height=0.310,
    )
    grip_pt = _gnome_staff_center_at_y(staff_base_x, staff_base_z, grip_y, shaft_top_y=1.750 - 0.310 * 0.96)

    # --- E) Short Arms + BIG Chunky Mittens ---
    # Left short arm (-X): resting cozily on left knee/lap
    l_arm_pts = [
        (-0.185, 0.368, torso_z - 0.005),
        (-0.242, 0.312, torso_z - 0.088),
        (-0.205, 0.268, -0.115),
    ]
    add_curved_tube(
        m,
        l_arm_pts,
        [(0.064, 0.062), (0.076, 0.072), (0.092, 0.084)],
        segments=9,
        band_colors=[P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )
    _add_wizard_mitten(
        m,
        center=(-0.168, 0.248, -0.155),
        scale=1.28,
        rx=-0.30,
        ry=0.25,
        rz=-0.12,
        side=-1.0,
    )

    # Right short arm (+X): gripping the vertical 1.75 m staff firmly!
    r_arm_pts = [
        (+0.185, 0.372, torso_z - 0.005),
        (+0.265, 0.388, torso_z - 0.068),
        (grip_pt[0] - 0.036, grip_pt[1] - 0.006, grip_pt[2] + 0.022),
    ]
    add_curved_tube(
        m,
        r_arm_pts,
        [(0.064, 0.062), (0.076, 0.072), (0.092, 0.084)],
        segments=9,
        band_colors=[P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )
    s_rhand = len(m.positions)
    _add_wizard_mitten(
        m,
        center=(grip_pt[0] - 0.004, grip_pt[1], grip_pt[2] + 0.004),
        scale=1.32,
        rx=0.05,
        ry=0.22,
        rz=0.08,
        side=+1.0,
    )
    ft.mark(m, "right_hand", s_rhand)

    # --- F) Same Gnome Head, Potato Nose, Glowing Eyes, Forked Beard & Hat Peaking at 0.85 m! ---
    # Chest front at y = 0.30 is z ≈ torso_z - 0.186 = -0.131 -> beard front at z = -0.245 (+0.114 m protrusion!)
    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=0.435,
        head_z=torso_z - 0.015,
        brim_y=0.490,
        hat_top_y=0.850,
        beard_bottom_y=0.195,
        head_scale=0.96,
        beard_protrude_z=-0.248,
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
    min_tris: Optional[int] = None,
    max_tris: Optional[int] = None,
) -> Dict[str, object]:
    """Verify volume (>0 total & every connected component), 0 boundary edges,
    exact outward flat normals, min_y = 0, centered X/Z, COLOR_0 without UVs/textures,
    triangle budget (3500-4500 for hero gnome wizards, 1200-4000 for beavers),
    -Z face / +Z tail orientation, and gnome wizard proportions (staff > 1.70 m, hat <= 1.30 m)."""
    if min_tris is None:
        min_tris = 1200 if is_beaver else 3500
    if max_tris is None:
        max_tris = 4000 if is_beaver else 4500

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

    staff_h: Optional[float] = None
    hat_h: Optional[float] = None
    gnome_props_ok = True
    if not is_beaver:
        sb = ft.bounds_of(m, "staff")
        hb = ft.bounds_of(m, "hat")
        if sb is not None:
            staff_h = sb[1][1] - sb[0][1]
            if staff_h <= 1.70 or abs(sb[0][1]) > 1e-4:
                gnome_props_ok = False
        else:
            gnome_props_ok = False
        if hb is not None:
            hat_h = hb[1][1]
            if hat_h > 1.30:
                gnome_props_ok = False
        else:
            gnome_props_ok = False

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
        and gnome_props_ok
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
        "staff_h": staff_h,
        "hat_h": hat_h,
        "gnome_props_ok": gnome_props_ok,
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
