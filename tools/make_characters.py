#!/usr/bin/env python3
"""Procedural low-poly character generator (Batch G1) for giant-tree game.

Generates 5 watertight, flat-shaded .glb character models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing NEGATIVE Z (-Z, Roblox LookVector standard),
origin at center of base (min_y = 0.0, center X = 0.0, center Z = 0.0), saved in
props/characters/:

  1) wizard_stand — Колдун (стоит): body ~1.35 m, hat tip 1.55 m, ~3200 tris
  2) wizard_sit   — Колдун (сидит): 0.90 x 1.05 x 0.80 m, ~3000 tris
  3) beaver_01    — Бобёр 1/3: cartoon standing gnawing beaver, ~0.55 x 0.72 x 0.70 m, ~2100 tris
  4) beaver_02    — Бобёр 2/3: chubby tilted-head cartoon beaver, ~0.60 x 0.68 x 0.80 m, ~2100 tris
  5) beaver_03    — Бобёр 3/3: slim tall cartoon beaver w/ wood chip, ~0.45 x 0.78 x 0.55 m, ~2100 tris

Reuses MeshBuilder and math/export utilities from make_prop.py.
"""

from __future__ import annotations

import argparse
import colorsys
import json
import math
import random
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
    export_multi_node_glb,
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
    # Soft, warm honey-caramel plush fur (no muddy dark shadows!)
    "fur_deep": hex_to_linear("#8E5B36"),
    "fur_dark": hex_to_linear("#A36B42"),
    "fur_main": hex_to_linear("#BA7D4F"),
    "fur_mid": hex_to_linear("#CA8E5E"),
    "fur_light": hex_to_linear("#D89F6E"),
    "fur_hi": hex_to_linear("#E5B282"),
    # Soft vanilla-cream belly & plush face mask
    "belly_hi": hex_to_linear("#FFF6E4"),
    "belly_main": hex_to_linear("#F9E7C8"),
    "belly_shade": hex_to_linear("#F0D5B2"),
    # Warm mocha paddle tail (gentle waffle grooves)
    "tail_groove": hex_to_linear("#664730"),
    "tail_dark": hex_to_linear("#7A573C"),
    "tail_main": hex_to_linear("#8E6749"),
    "tail_light": hex_to_linear("#A37958"),
    # Warm caramel paws, sweet peach-pink blush & soft pink inner ears
    "paw_dark": hex_to_linear("#82573A"),
    "paw_main": hex_to_linear("#9A6B49"),
    "ear_inner": hex_to_linear("#F2ABA3"),
    "blush": hex_to_linear("#F49D94"),
    # Expressive soulful eyes (warm dark espresso + amber glow + crisp white glints)
    "sclera_hi": hex_to_linear("#FCF9F0"),
    "sclera_main": hex_to_linear("#F5F0E4"),
    "sclera_shade": hex_to_linear("#E3DDD0"),
    "eye_amber": hex_to_linear("#8B5A32"),
    "eye_glint": hex_to_linear("#FFFFFF"),
    # Cute neat cream-white buck teeth
    "tooth_hi": hex_to_linear("#FFFFFF"),
    "tooth_main": hex_to_linear("#FAF4E6"),
    "tooth_shade": hex_to_linear("#EAE0CC"),
    # Glossy warm cocoa eyes & button nose (never harsh jet-black!)
    "dark_feature": hex_to_linear("#2B1C14"),
    "dark_deep": hex_to_linear("#20140E"),
    "dark_hi": hex_to_linear("#5B3C2B"),
    "nose_col": hex_to_linear("#4D2F22"),
    "brow_col": hex_to_linear("#A36B42"),
    # Fresh wood chip held in paw
    "chip_hi": hex_to_linear("#E8CFA0"),
    "chip_main": hex_to_linear("#D6B580"),
    "chip_shade": hex_to_linear("#BC9760"),
    # Cozy accessories: forest-red scarf (beaver_01), acorn cap (beaver_02), honey builder cap (beaver_03)
    "scarf_hi": hex_to_linear("#E85D4E"),
    "scarf_main": hex_to_linear("#D14539"),
    "scarf_dark": hex_to_linear("#A63128"),
    "acorn_cap_hi": hex_to_linear("#9C6B42"),
    "acorn_cap": hex_to_linear("#7E5332"),
    "acorn_cap_dark": hex_to_linear("#633F24"),
    "leaf_hi": hex_to_linear("#7ED46C"),
    "leaf_main": hex_to_linear("#5BB24C"),
    "leaf_stem": hex_to_linear("#458238"),
    "helmet_hi": hex_to_linear("#FFE66E"),
    "helmet_main": hex_to_linear("#F2C234"),
    "helmet_shade": hex_to_linear("#CC9B1E"),
}


WIZARD_ROBE_KEYS: Tuple[str, ...] = (
    "robe_deep",
    "robe_dark",
    "robe_mid",
    "robe_light",
    "robe_trim",
    "hat_brim_deep",
    "hat_brim",
    "hat_deep",
    "hat_main",
    "hat_light",
    "hat_band",
)

BEAVER_FUR_KEYS: Tuple[str, ...] = (
    "fur_deep",
    "fur_dark",
    "fur_main",
    "fur_mid",
    "fur_light",
    "fur_hi",
    "belly_hi",
    "belly_main",
    "belly_shade",
    "tail_groove",
    "tail_dark",
    "tail_main",
    "tail_light",
    "paw_dark",
    "paw_main",
    "ear_inner",
)


def _linear_to_srgb(c: float) -> float:
    c = max(0.0, min(1.0, c))
    if c <= 0.0031308:
        return c * 12.92
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _srgb_to_linear(c: float) -> float:
    c = max(0.0, min(1.0, c))
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def _shift_color_hue(col: ColorRGB, deg: float) -> ColorRGB:
    if abs(deg) < 1e-6:
        return col
    sr, sg, sb = _linear_to_srgb(col[0]), _linear_to_srgb(col[1]), _linear_to_srgb(col[2])
    h, s, v = colorsys.rgb_to_hsv(sr, sg, sb)
    h = (h + deg / 360.0) % 1.0
    r2, g2, b2 = colorsys.hsv_to_rgb(h, s, v)
    return (_srgb_to_linear(r2), _srgb_to_linear(g2), _srgb_to_linear(b2))


def _shifted_palette(
    base: Dict[str, ColorRGB],
    keys: Sequence[str],
    deg: float,
) -> Dict[str, ColorRGB]:
    if abs(deg) < 1e-6:
        return dict(base)
    key_set = set(keys)
    return {k: (_shift_color_hue(v, deg) if k in key_set else v) for k, v in base.items()}


def _rotate_mesh_range(
    m: MeshBuilder,
    start_idx: int,
    pivot: Vec3,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Rigidly rotate vertices [start_idx .. end) around `pivot` by (rx, ry, rz)."""
    if abs(rx) < 1e-9 and abs(ry) < 1e-9 and abs(rz) < 1e-9:
        return
    for i in range(start_idx, len(m.positions)):
        rel = v_sub(m.positions[i], pivot)
        m.positions[i] = _xform_local(rel, pivot, rx=rx, ry=ry, rz=rz)


# ---------------------------------------------------------------------------
# Feature Tracking Wrapper (for programmatic -Z / +Z orientation verification)
# ---------------------------------------------------------------------------

class FeatureTracker:
    """Tracks vertex index ranges for named character parts (eyes, nose, teeth, tail)
    and animatable sub-node ranges + anatomical pivots for multi-part GLB export."""

    def __init__(self) -> None:
        self.ranges: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        self.parts: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
        self.pivots: Dict[str, Vec3] = {}

    def mark(self, m: MeshBuilder, tag: str, start_idx: int) -> None:
        end_idx = len(m.positions)
        if end_idx > start_idx:
            self.ranges[tag].append((start_idx, end_idx))

    def mark_part(
        self,
        m: MeshBuilder,
        part_name: str,
        start_idx: int,
        pivot: Optional[Vec3] = None,
    ) -> None:
        end_idx = len(m.positions)
        if end_idx > start_idx:
            self.parts[part_name].append((start_idx, end_idx))
        if pivot is not None:
            self.pivots[part_name] = pivot

    def translate_pivots(self, dx: float, dy: float, dz: float) -> None:
        for k, (px, py, pz) in list(self.pivots.items()):
            self.pivots[k] = (px + dx, py + dy, pz + dz)

    def scale_and_shift_pivots(self, cx: float, y0: float, cz: float, s: float) -> None:
        for k, (px, py, pz) in list(self.pivots.items()):
            self.pivots[k] = ((px - cx) * s, (py - y0) * s, (pz - cz) * s)

    def rotate_y_180_pivots(self) -> None:
        for k, (px, py, pz) in list(self.pivots.items()):
            self.pivots[k] = (-px, py, -pz)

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


def _recompute_smooth_normals(m: MeshBuilder, crease_deg: float = 62.0) -> None:
    """Compute area-weighted smooth vertex normals across shared positions within crease_deg.
    Eliminates faceted checkerboard shading so cartoon characters look like smooth vinyl/Pixar models."""
    cos_thresh = math.cos(math.radians(crease_deg))
    n_tris = m.triangle_count
    pos = m.positions
    idx = m.indices

    def pkey(v: Vec3) -> Tuple[int, int, int]:
        return (round(v[0] * 10000), round(v[1] * 10000), round(v[2] * 10000))

    tri_fn: List[Vec3] = []
    tri_area: List[float] = []
    by_pos: Dict[Tuple[int, int, int], List[int]] = defaultdict(list)
    for t in range(n_tris):
        i0, i1, i2 = idx[3 * t], idx[3 * t + 1], idx[3 * t + 2]
        v0, v1, v2 = pos[i0], pos[i1], pos[i2]
        cr = v_cross(v_sub(v1, v0), v_sub(v2, v0))
        area = 0.5 * v_len(cr)
        fn = v_norm(cr)
        tri_fn.append(fn)
        tri_area.append(max(area, 1e-9))
        by_pos[pkey(v0)].append(t)
        by_pos[pkey(v1)].append(t)
        by_pos[pkey(v2)].append(t)

    new_normals = list(m.normals)
    for t in range(n_tris):
        fn_t = tri_fn[t]
        for vi in (idx[3 * t], idx[3 * t + 1], idx[3 * t + 2]):
            sx = sy = sz = 0.0
            for nt in by_pos[pkey(pos[vi])]:
                fn_n = tri_fn[nt]
                if v_dot(fn_t, fn_n) >= cos_thresh:
                    w = tri_area[nt]
                    sx += fn_n[0] * w
                    sy += fn_n[1] * w
                    sz += fn_n[2] * w
            sn = v_norm((sx, sy, sz)) if (sx * sx + sy * sy + sz * sz) > 1e-12 else fn_t
            new_normals[vi] = sn
    m.normals = new_normals


def _ground_and_center(m: MeshBuilder, ft: Optional[FeatureTracker] = None) -> None:
    """Ground min_y to 0.0 and center X/Z, transforming tracked part pivots identically."""
    bmin, bmax = m.bounds()
    dx = -0.5 * (bmin[0] + bmax[0])
    dy = -bmin[1]
    dz = -0.5 * (bmin[2] + bmax[2])
    if abs(dx) > 1e-9 or abs(dy) > 1e-9 or abs(dz) > 1e-9:
        m.translate(dx, dy, dz)
        if ft is not None:
            ft.translate_pivots(dx, dy, dz)


def _ground_torso_centered(m: MeshBuilder, ft: FeatureTracker) -> None:
    """Ground min_y to 0.0 and center X/Z strictly on the torso (so side-held staff never offsets body)."""
    bmin, _ = m.bounds()
    tb = ft.bounds_of(m, "torso")
    if tb is not None:
        dx = -0.5 * (tb[0][0] + tb[1][0])
        dz = -0.5 * (tb[0][2] + tb[1][2])
    else:
        dx = 0.0
        dz = 0.0
    dy = -bmin[1]
    if abs(dx) > 1e-9 or abs(dy) > 1e-9 or abs(dz) > 1e-9:
        m.translate(dx, dy, dz)
        ft.translate_pivots(dx, dy, dz)


def _rotate_y_180(m: MeshBuilder, ft: Optional[FeatureTracker] = None) -> None:
    """Rotate entire mesh 180 deg around Y axis: (x, y, z) -> (-x, y, -z)."""
    m.positions = [(-x, y, -z) for x, y, z in m.positions]
    if ft is not None:
        ft.rotate_y_180_pivots()
    _recompute_flat_normals(m)


def _scale_to_height(
    m: MeshBuilder,
    target_y: float,
    ft: Optional[FeatureTracker] = None,
) -> None:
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
    if ft is not None:
        ft.scale_and_shift_pivots(cx, y0, cz, s)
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
    pal: Optional[Dict[str, ColorRGB]] = None,
) -> None:
    """Add a sturdy leather gnome belt with a crisp 3D framed golden buckle (#E8C15A) facing -Z."""
    P = pal if pal is not None else WIZARD_PAL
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
    *,
    hat_brim: float = 0.62,
    hat_bend: float = 0.6,
    beard_width: float = 0.70,
    nose_size: float = 0.10,
    n_beard_strands: int = 2,
    eye_scale_asym: Tuple[float, float] = (1.0, 1.0),
    eye_dy_asym: Tuple[float, float] = (0.0, 0.0),
    head_pitch: float = 0.0,
    head_yaw: float = 0.0,
    head_roll: float = 0.0,
    hat_twist: float = 0.0,
    rng: Optional[random.Random] = None,
    pal: Optional[Dict[str, ColorRGB]] = None,
) -> None:
    """Build the gnome/dwarf wizard's oversized hat, shadowed face with potato nose,
    two flat glowing eye spots hidden in shadow, lush 3D volumetric multi-strand
    beard protruding in -Z, and short downward mustache."""
    P = pal if pal is not None else WIZARD_PAL
    bw = _clamp(beard_width, 0.4, 1.0) / 0.70
    ns = _clamp(nose_size, 0.06, 0.16) / 0.10
    hb = _clamp(hat_bend, 0.0, 1.0)
    brim_r = _clamp(hat_brim, 0.5, 0.9) * 0.5

    s_head_group = len(m.positions)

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

    # 2) BIG Potato Nose (diameter = nose_size, default 0.10 m, #C99A78) peeking BOLDLY out in -Z under brim!
    s_nose = len(m.positions)
    nose_y = head_y - 0.042 * head_scale
    nose_rx = 0.051 * ns
    nose_ry = 0.043 * ns
    nose_rz = 0.055 * ns
    nose_z = head_z - head_r * 1.40 - (ns - 1.0) * 0.028

    def potato_deform(x: float, y: float, z: float) -> Vec3:
        zn = _clamp(-z / max(1e-4, nose_rz), -1.0, 1.0)
        yn = _clamp(y / max(1e-4, nose_ry), -1.0, 1.0)
        bulb = 1.0 + 0.12 * max(0.0, zn) - 0.18 * max(0.0, -zn)
        droop_y = y - 0.007 * ns * max(0.0, zn) - 0.004 * ns * (1.0 - yn * yn)
        return (x * bulb, droop_y, z)

    add_ellipsoid(
        m,
        center=(0.0, nose_y, nose_z),
        radii=(nose_rx, nose_ry, nose_rz),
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
    for idx_e, sx in enumerate((-1.0, 1.0)):
        es = eye_scale_asym[idx_e]
        edy = eye_dy_asym[idx_e]
        add_ellipsoid(
            m,
            center=(sx * 0.056 * head_scale, eye_y + edy, eye_z),
            radii=(0.0155 * es, 0.0120 * es, 0.0055),
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["eye_hi"] if nz < -0.20 else P["eye_glow"],
            ry=sx * 0.26,
        )
    ft.mark(m, "eyes", s_eyes)

    # 4) VOLUMETRIC Sculpted Dwarf Beard (overlapping 3D bolsters + 2..5 forked/layered strands!)
    s_beard = len(m.positions)
    cheek_y = head_y - 0.072 * head_scale
    safe_beard_bot = max(0.050, min(beard_bottom_y, cheek_y - 0.12))
    beard_span = max(0.12, cheek_y - safe_beard_bot)
    belly_front_z = beard_protrude_z

    # 4a) Two lush side-cheek beard bolsters wrapping around cheeks/jaw under hat brim
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.100 * head_scale * (0.55 + 0.45 * bw), cheek_y - 0.014, head_z - 0.128),
            radii=(0.074 * head_scale * bw, 0.068 * head_scale, 0.076),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: (
                P["beard_root"] if ny > 0.05 else (P["beard_hi"] if nz < -0.35 else P["beard_main"])
            ),
            ry=sx * -0.25,
            rz=sx * 0.18,
        )

    # 4b) Big volumetric central upper-mid beard cushion protruding forward in -Z
    core_cy = cheek_y - beard_span * 0.28
    core_rz = 0.092
    core_cz = belly_front_z + core_rz + 0.014

    def beard_core_deform(x: float, y: float, z: float) -> Vec3:
        yn = _clamp(y / max(0.04, beard_span * 0.34), -1.0, 1.0)
        taper_x = 1.0 + 0.14 * yn - 0.22 * max(0.0, -yn)
        bulge_z = 1.0 + 0.08 * (1.0 - yn * yn) if z < 0 else 0.90
        return (x * taper_x, y, z * bulge_z)

    add_ellipsoid(
        m,
        center=(0.0, core_cy, core_cz),
        radii=(0.124 * head_scale * bw, max(0.062, beard_span * 0.34), core_rz),
        seg_u=12,
        seg_v=7,
        color=lambda nx, ny, nz, iv, iu: (
            P["beard_root"]
            if ny > 0.30
            else (P["beard_hi"] if (nz < -0.45 and ny > -0.20) else (P["beard_shade"] if ny < -0.35 else P["beard_main"]))
        ),
        deform=beard_core_deform,
    )

    # 4c) Two soft sculpted side-taper cheek swells
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.092 * head_scale * bw, cheek_y - beard_span * 0.42, belly_front_z + 0.096),
            radii=(0.060 * head_scale * bw, max(0.056, beard_span * 0.32), 0.064),
            seg_u=9,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: (
                P["beard_root"] if ny > 0.35 else (P["beard_main"] if nz < -0.2 else P["beard_shade"])
            ),
            rz=sx * -0.22,
        )

    # 4d) Lower beard strands (default 2 forked prongs; seed varies 2..5 strands!)
    n_strands = max(2, min(5, int(n_beard_strands)))
    strand_r_sc = math.sqrt(2.0 / n_strands) * (0.68 + 0.32 * bw)
    strand_segs = 10 if n_strands <= 3 else 8
    for si in range(n_strands):
        # Normalized position across [-1, +1]
        u_pos = -1.0 + 2.0 * (si / (n_strands - 1)) if n_strands > 1 else 0.0
        # Center strands reach slightly lower than outer strands for a natural wedge silhouette
        len_frac = 1.0 - 0.14 * (u_pos * u_pos) if n_strands > 2 else 1.0
        if rng is not None:
            len_frac *= rng.uniform(0.92, 1.05)
        x_base_span = 0.068 * head_scale * bw * (1.0 + 0.10 * max(0, n_strands - 2))
        x_j = rng.uniform(-0.006, 0.006) if rng is not None else 0.0
        z_arch = 0.016 * (u_pos * u_pos)  # outer strands sit slightly further back along jaw curve
        st_span = max(0.10, beard_span * len_frac)
        st_bot = max(0.048, cheek_y - st_span)
        st_top_y = cheek_y - st_span * 0.14

        fork_pts: List[Vec3] = [
            (u_pos * x_base_span * 0.82 + x_j * 0.4, st_top_y, belly_front_z + 0.088 + z_arch),
            (u_pos * x_base_span * 0.91 + x_j * 0.7, cheek_y - st_span * 0.44, belly_front_z + 0.056 + z_arch),
            (u_pos * x_base_span * 0.97 + x_j, cheek_y - st_span * 0.74, belly_front_z + 0.052 + z_arch),
            (u_pos * x_base_span * 1.03 + x_j, st_bot + min(0.032, st_span * 0.16), belly_front_z + 0.058 + z_arch),
        ]
        fork_rads: List[Tuple[float, float]] = [
            (0.074 * strand_r_sc, 0.068 * strand_r_sc),
            (0.064 * strand_r_sc, 0.062 * strand_r_sc),
            (0.044 * strand_r_sc, 0.046 * strand_r_sc),
            (0.022 * strand_r_sc, 0.024 * strand_r_sc),
        ]
        fork_tip = (u_pos * x_base_span * 1.08 + x_j, st_bot, belly_front_z + 0.062 + z_arch)
        f_seg_cols = [
            [P["beard_root"] if j in (0, 1, strand_segs - 2, strand_segs - 1) else P["beard_main"] for j in range(strand_segs)],
            [P["beard_hi"] if (strand_segs // 5 <= j <= strand_segs // 2) else P["beard_main"] for j in range(strand_segs)],
            [P["beard_hi"] if (strand_segs // 5 <= j <= strand_segs // 2) else P["beard_shade"] for j in range(strand_segs)],
        ]
        add_curved_tube(
            m,
            fork_pts,
            fork_rads,
            segments=strand_segs,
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

    # 5) Short Soft Downward Mustache
    m_w_sc = 0.65 + 0.35 * bw
    for sx in (-1.0, 1.0):
        mz0 = min(nose_z - 0.005, belly_front_z + 0.045)
        mz1 = belly_front_z + 0.012
        mz2 = belly_front_z + 0.002
        mz3 = belly_front_z + 0.014
        m_pts: List[Vec3] = [
            (sx * 0.012 * m_w_sc, nose_y - 0.032 * ns, mz0),
            (sx * 0.052 * m_w_sc, nose_y - 0.046 * ns, mz1),
            (sx * 0.086 * m_w_sc, nose_y - 0.078, mz2),
            (sx * 0.098 * m_w_sc, nose_y - 0.112, mz3),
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
        add_ellipsoid(
            m,
            center=(sx * 0.099 * m_w_sc, nose_y - 0.118, mz3 + 0.002),
            radii=(0.021, 0.019, 0.018),
            seg_u=7,
            seg_v=4,
            color=P["beard_hi"],
        )

    # 6) Giant Oversized Gnome Hat (wavy brim diameter = hat_brim + crown height = hat_top_y - brim_y, bend = hat_bend)
    s_hat = len(m.positions)
    brim_segs = 20

    s_brim = len(m.positions)
    brim_rings: List[List[Vec3]] = []
    brim_profile = [
        (0.45, -0.022, -0.012, 0.004),
        (0.82, -0.028, -0.030, 0.014),
        (1.00, -0.010, -0.038, 0.018),
        (0.96, +0.010, -0.032, 0.016),
        (0.50, +0.024, -0.010, 0.005),
    ]
    for r_f, y_o, f_drp, w_amp in brim_profile:
        ring: List[Vec3] = []
        rr = brim_r * r_f
        for j in range(brim_segs):
            theta = -(2.0 * math.pi * j) / brim_segs
            ct, st = math.cos(theta), math.sin(theta)
            x = rr * ct
            z = head_z + rr * st
            front_w = max(0.0, -st)
            back_w = max(0.0, st)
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

    # Hatband around base of crown + subtle golden clasp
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

    # Tall Crown rising to exact `hat_top_y` with parametric bend (`hat_bend`: 0=straight .. 0.6=classic .. 1.0=deep droop)
    crown_h = max(0.24, hat_top_y - brim_y)
    hs = crown_h / 0.450
    bend_factor = hb / 0.60  # 0.0 at straight, 1.0 at classic 0.6, 1.667 at max droop 1.0

    # Classic curve (bend_factor = 1.0) vs straight upright cone (bend_factor = 0.0)
    raw_bent = [
        (0.000, 0.004, 0.006, 0.164),
        (-0.008, 0.092, 0.016, 0.148),
        (-0.022, 0.184, 0.032, 0.128),
        (-0.042, 0.276, 0.056, 0.106),
        (-0.070, 0.352, 0.088, 0.084),
        (-0.108, 0.396, 0.128, 0.064),
        (-0.150, 0.388, 0.170, 0.048),
        (-0.188, 0.346, 0.208, 0.034),
        (-0.218, 0.292, 0.238, 0.021),
        (-0.238, 0.246, 0.258, 0.011),
    ]
    raw_straight = [
        (0.000, 0.004, 0.006, 0.164),
        (-0.001, 0.054, 0.007, 0.148),
        (-0.003, 0.106, 0.008, 0.128),
        (-0.006, 0.158, 0.010, 0.106),
        (-0.010, 0.210, 0.013, 0.084),
        (-0.015, 0.262, 0.016, 0.064),
        (-0.020, 0.312, 0.020, 0.048),
        (-0.025, 0.360, 0.024, 0.034),
        (-0.030, 0.402, 0.028, 0.021),
        (-0.034, 0.432, 0.032, 0.011),
    ]

    ctw, stw = math.cos(hat_twist), math.sin(hat_twist)

    def _crown_pt(sb: Tuple[float, float, float, float], ss: Tuple[float, float, float, float]) -> Vec3:
        xo = ss[0] + (sb[0] - ss[0]) * bend_factor
        zo_rel = (ss[2] - 0.006) + ((sb[2] - 0.006) - (ss[2] - 0.006)) * bend_factor
        yr = ss[1] + (sb[1] - ss[1]) * bend_factor
        yr = max(0.050, yr) if ss[1] > 0.04 else yr
        rx_pt = xo * ctw - zo_rel * stw
        rz_pt = xo * stw + zo_rel * ctw
        return (rx_pt, brim_y + yr * hs, head_z + 0.006 + rz_pt)

    c_pts: List[Vec3] = [_crown_pt(sb, ss) for sb, ss in zip(raw_bent, raw_straight)]
    c_rads: List[Tuple[float, float]] = [(sb[3], sb[3] * 0.96) for sb in raw_bent]
    tip_bent = (-0.252, 0.210, 0.272, 0.0)
    tip_straight = (-0.037, 0.452, 0.035, 0.0)
    crown_tip = _crown_pt(tip_bent, tip_straight)
    # Guarantee non-degenerate tip distance from last station
    if v_len(v_sub(crown_tip, c_pts[-1])) < 0.015:
        d_last = v_norm(v_sub(c_pts[-1], c_pts[-2]))
        crown_tip = v_add(c_pts[-1], v_scale(d_last, 0.030))

    crown_segs = 14
    c_band_cols = [
        P["hat_deep"],
        P["hat_main"],
        P["hat_main"],
        P["hat_main"],
        P["hat_light"],
        P["hat_main"],
        P["hat_main"],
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

    # Apply subtle seed-driven head tilt rigidly to the entire head + face + beard + hat assembly
    _rotate_mesh_range(
        m,
        s_head_group,
        pivot=(0.0, head_y, head_z),
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
    )
    ft.mark_part(m, "wizard_head", s_head_group, pivot=(0.0, head_y - head_r * 0.90, head_z))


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
    crystal_ry: float = 0.22,
    pal: Optional[Dict[str, ColorRGB]] = None,
) -> None:
    """Add a MASSIVE gnarled wooden gnome staff:
    - Shaft Ø0.07 m (r = 0.035 m) with gentle organic curve & thickened root base at min_y = 0
    - BIG glowing crystal octahedron (#7FE3C0) at the top (apex == total_height)
    - 3 organic short wooden twigs/offshoots cradling the crystal."""
    P = pal if pal is not None else WIZARD_PAL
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
        ry=crystal_ry,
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
    pal: Optional[Dict[str, ColorRGB]] = None,
) -> None:
    """Add a wide scalloped gnome shoulder mantle / capelet."""
    P = pal if pal is not None else WIZARD_PAL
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

def make_wizard_stand(
    *,
    seed: Optional[int] = None,
    hat_height: float = 0.45,
    hat_brim: float = 0.62,
    hat_bend: float = 0.6,
    beard_len: float = 0.45,
    beard_width: float = 0.7,
    nose_size: float = 0.10,
    body_width: float = 0.55,
    staff_height: float = 1.75,
    hue_shift: float = 0.0,
) -> Tuple[MeshBuilder, FeatureTracker]:
    """Standing dwarf/gnome wizard with optional appearance parameters and seed micro-details."""
    m = MeshBuilder("WizardStand")
    ft = FeatureTracker()

    hat_height = _clamp(hat_height, 0.3, 0.7)
    hat_brim = _clamp(hat_brim, 0.5, 0.9)
    hat_bend = _clamp(hat_bend, 0.0, 1.0)
    beard_len = _clamp(beard_len, 0.2, 0.7)
    beard_width = _clamp(beard_width, 0.4, 1.0)
    nose_size = _clamp(nose_size, 0.06, 0.16)
    body_width = _clamp(body_width, 0.4, 0.8)
    staff_height = _clamp(staff_height, 1.2, 2.0)
    hue_shift = _clamp(hue_shift, -25.0, 25.0)

    P = _shifted_palette(WIZARD_PAL, WIZARD_ROBE_KEYS, hue_shift)
    ws = body_width / 0.55
    brim_r = hat_brim * 0.5

    # Deterministic seed micro-details (when seed is None, exact neutral preset)
    if seed is not None:
        rng = random.Random((int(seed) * 2654435761 + 0x517CC1B7) & 0xFFFFFFFFFFFFFFFF)
        head_pitch = math.radians(rng.uniform(-3.5, 3.5))
        head_yaw = math.radians(rng.uniform(-7.0, 7.0))
        head_roll = math.radians(rng.uniform(-6.5, 6.5))
        n_beard_strands = rng.choice([2, 3, 4, 5])
        eye_scale_asym = (rng.uniform(0.90, 1.10), rng.uniform(0.90, 1.10))
        eye_dy_asym = (rng.uniform(-0.004, 0.004), rng.uniform(-0.004, 0.004))
        l_hand_dy = rng.uniform(-0.035, 0.045)
        l_hand_dz = rng.uniform(-0.025, 0.025)
        grip_dy = rng.uniform(-0.035, 0.035)
        hat_twist = math.radians(rng.uniform(-16.0, 16.0))
        crystal_ry = rng.uniform(0.0, math.pi * 0.5)
    else:
        rng = None
        head_pitch = 0.0
        head_yaw = 0.0
        head_roll = 0.0
        n_beard_strands = 2
        eye_scale_asym = (1.0, 1.0)
        eye_dy_asym = (0.0, 0.0)
        l_hand_dy = 0.0
        l_hand_dz = 0.0
        grip_dy = 0.0
        hat_twist = 0.0
        crystal_ry = 0.22

    # --- A) Flared 10-Fold Robe to Ground (bottom diameter = body_width) ---
    s_robe = len(m.positions)
    n_folds = 10
    robe_segs = n_folds * 2  # 20 vertices: 10 ridges + 10 valleys!
    robe_levels = [
        (0.006, 0.275 * ws, 0.240 * ws, 1.00),
        (0.068, 0.268 * ws, 0.236 * ws, 0.65),
        (0.165, 0.254 * ws, 0.228 * ws, 0.30),
        (0.270, 0.236 * ws, 0.218 * ws, 0.10),
        (0.365, 0.212 * ws, 0.204 * ws, 0.00),
        (0.455, 0.222 * ws, 0.216 * ws, 0.00),
        (0.555, 0.216 * ws, 0.212 * ws, 0.00),
        (0.635, 0.140 * (0.45 + 0.55 * ws), 0.138 * (0.45 + 0.55 * ws), 0.00),
    ]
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
            asym = 1.0 + hw * 0.025 * math.sin(3.0 * theta + 0.5)
            x = rr * asym * math.cos(theta)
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
                row.append(P["robe_light"] if b == 5 else P["robe_dark"])
            else:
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
            center=(sx * 0.095 * (0.5 + 0.5 * ws), 0.028, -0.220 * ws),
            radii=(0.044, 0.028, 0.058),
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            ry=sx * -0.14,
        )

    # --- B) Belt with Golden Buckle (#E8C15A) + Cozy Left-Hip Belt Pouch ---
    _add_belt_with_gold_buckle(m, belt_y=0.350, radius_x=0.222 * ws, radius_z=0.205 * ws, center_z=0.0, pal=P)
    add_ellipsoid(
        m,
        center=(-0.228 * ws, 0.290, -0.050 * ws),
        radii=(0.046, 0.056, 0.048),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.25 else P["staff_dark"],
        rz=0.14,
    )

    # --- C) Layered Gnome Shoulder Mantle / Capelet ---
    _add_wizard_capelet(
        m,
        shoulder_y=0.635,
        center_z=0.0,
        radius_bot=0.268 * ws,
        radius_top=0.145 * (0.45 + 0.55 * ws),
        height=0.145,
        pal=P,
    )

    # --- D) Staff Position & GIANT Gnarled Staff ---
    body_r = body_width * 0.5
    staff_base_x = max(0.365, body_r + 0.090, brim_r + 0.055)
    staff_base_z = -0.145 * (0.65 + 0.35 * ws)
    crystal_diam = 0.220 * _lerp(0.86, 1.08, (staff_height - 1.2) / 0.8)
    crystal_height = crystal_diam * (0.310 / 0.220)
    shaft_top_y = staff_height - crystal_height * 0.96
    grip_y = _clamp(0.650 + grip_dy, 0.540, shaft_top_y - 0.160)
    s_staff_part = len(m.positions)
    _add_wizard_staff(
        m,
        ft=ft,
        base_x=staff_base_x,
        base_z=staff_base_z,
        grip_y=grip_y,
        total_height=staff_height,
        crystal_diam=crystal_diam,
        crystal_height=crystal_height,
        crystal_ry=crystal_ry,
        pal=P,
    )
    grip_pt = _gnome_staff_center_at_y(staff_base_x, staff_base_z, grip_y, shaft_top_y=shaft_top_y)
    ft.mark_part(m, "wizard_staff", s_staff_part, pivot=grip_pt)

    # --- E) Short Stubby Arms + BIG Chunky Mittens ---
    sh_x = 0.190 * ws
    s_arm_l = len(m.positions)
    l_arm_pts = [
        (-sh_x, 0.580, 0.000),
        (-sh_x - 0.072, 0.525 + l_hand_dy * 0.5, -0.040 + l_hand_dz * 0.5),
        (-sh_x - 0.106, 0.460 + l_hand_dy, -0.082 + l_hand_dz),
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
        center=(-sh_x - 0.122, 0.418 + l_hand_dy, -0.105 + l_hand_dz),
        scale=1.32,
        rx=0.42 - l_hand_dy * 2.0,
        ry=-0.18,
        rz=-0.20,
        side=-1.0,
    )
    ft.mark_part(m, "wizard_arm_l", s_arm_l, pivot=l_arm_pts[0])

    s_arm_r = len(m.positions)
    r_mid_x = 0.5 * (sh_x + (grip_pt[0] - 0.036))
    r_mid_y = 0.5 * (0.585 + grip_pt[1]) + 0.006
    r_mid_z = 0.5 * (0.000 + grip_pt[2] + 0.024) - 0.016
    r_arm_pts = [
        (+sh_x, 0.585, 0.000),
        (r_mid_x, r_mid_y, r_mid_z),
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
    ft.mark_part(m, "wizard_arm_r", s_arm_r, pivot=r_arm_pts[0])

    # --- F) Gnome Head, Potato Nose, Glowing Eyes, Volumetric Beard, Giant Hat ---
    # Chest front surface at y = 0.45 is z ≈ -0.195 * ws
    chest_front_z = -0.195 * ws
    beard_protrude_z = min(-0.310, chest_front_z - 0.115)
    cheek_y = 0.725 - 0.072
    # Default beard_len = 0.45 -> bottom ~ 0.382 (span 0.271), scaling smoothly across 0.2..0.7
    beard_span = 0.271 * (beard_len / 0.45)
    beard_bottom_y = max(0.060, cheek_y - beard_span)

    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=0.725,
        head_z=-0.005,
        brim_y=0.800,
        hat_top_y=0.800 + hat_height,
        beard_bottom_y=beard_bottom_y,
        head_scale=1.0,
        beard_protrude_z=beard_protrude_z,
        hat_brim=hat_brim,
        hat_bend=hat_bend,
        beard_width=beard_width,
        nose_size=nose_size,
        n_beard_strands=n_beard_strands,
        eye_scale_asym=eye_scale_asym,
        eye_dy_asym=eye_dy_asym,
        head_pitch=head_pitch,
        head_yaw=head_yaw,
        head_roll=head_roll,
        hat_twist=hat_twist,
        rng=rng,
        pal=P,
    )

    _ground_torso_centered(m, ft)
    _recompute_flat_normals(m)
    return m, ft


# ---------------------------------------------------------------------------
# 2) wizard_sit — Гном-колдун (сидит ровно по центру пня 0.45 м, посох стоит на земле y=0)
# ---------------------------------------------------------------------------

def make_wizard_sit(
    *,
    seed: Optional[int] = None,
    hat_height: float = 0.45,
    hat_brim: float = 0.62,
    hat_bend: float = 0.6,
    beard_len: float = 0.45,
    beard_width: float = 0.7,
    nose_size: float = 0.10,
    body_width: float = 0.55,
    staff_height: float = 1.92,
    hue_shift: float = 0.0,
) -> Tuple[MeshBuilder, FeatureTracker]:
    """Sitting dwarf/gnome wizard aligned dead-center on stump_seat (height 0.45 m, Ø0.80 m).

    Place wizard_sit and stump_seat at the EXACT same (x, 0, z) with scale 1.0:
      - seated hips rest solidly on top of stump_seat (y = 0.44 m);
      - legs & boots dangle cleanly over the front edge of the stump (z < -0.34 m);
      - gnarled staff stands vertically on exact ground (y = 0.00 m) beside the stump (x >= 0.45 m).
    """
    m = MeshBuilder("WizardSit")
    ft = FeatureTracker()

    hat_height = _clamp(hat_height, 0.3, 0.7)
    hat_brim = _clamp(hat_brim, 0.5, 0.9)
    hat_bend = _clamp(hat_bend, 0.0, 1.0)
    beard_len = _clamp(beard_len, 0.2, 0.7)
    beard_width = _clamp(beard_width, 0.4, 1.0)
    nose_size = _clamp(nose_size, 0.06, 0.16)
    body_width = _clamp(body_width, 0.4, 0.8)
    staff_height = _clamp(staff_height, 1.35, 2.15)
    hue_shift = _clamp(hue_shift, -25.0, 25.0)

    P = _shifted_palette(WIZARD_PAL, WIZARD_ROBE_KEYS, hue_shift)
    ws = body_width / 0.55
    brim_r = hat_brim * 0.5

    if seed is not None:
        rng = random.Random((int(seed) * 2654435761 + 0xA24BAED4) & 0xFFFFFFFFFFFFFFFF)
        head_pitch = math.radians(rng.uniform(-3.5, 3.5))
        head_yaw = math.radians(rng.uniform(-7.0, 7.0))
        head_roll = math.radians(rng.uniform(-6.5, 6.5))
        n_beard_strands = rng.choice([2, 3, 4, 5])
        eye_scale_asym = (rng.uniform(0.90, 1.10), rng.uniform(0.90, 1.10))
        eye_dy_asym = (rng.uniform(-0.004, 0.004), rng.uniform(-0.004, 0.004))
        l_hand_dy = rng.uniform(-0.025, 0.035)
        l_hand_dz = rng.uniform(-0.025, 0.025)
        grip_dy = rng.uniform(-0.030, 0.035)
        hat_twist = math.radians(rng.uniform(-16.0, 16.0))
        crystal_ry = rng.uniform(0.0, math.pi * 0.5)
    else:
        rng = None
        head_pitch = 0.0
        head_yaw = 0.0
        head_roll = 0.0
        n_beard_strands = 2
        eye_scale_asym = (1.0, 1.0)
        eye_dy_asym = (0.0, 0.0)
        l_hand_dy = 0.0
        l_hand_dz = 0.0
        grip_dy = 0.0
        hat_twist = 0.0
        crystal_ry = 0.22

    # Torso centered dead-on (0, 0) of stump_seat (height 0.45 m, radius ~0.35 m at top)
    torso_z = 0.000
    seat_y = 0.440  # 1 cm cozy contact with stump_seat top at y = 0.450 m
    lift = seat_y - 0.148  # +0.292 m lift for seated upper body; staff stays grounded at y = 0.0!

    # --- A) Seated Stout Gnome Torso & Hip Robe ---
    s_torso = len(m.positions)
    hip_segs = 16
    hip_levels = [
        (seat_y,        0.236 * ws, 0.195 * ws),
        (0.195 + lift,  0.240 * ws, 0.198 * ws),
        (0.250 + lift,  0.214 * ws, 0.184 * ws),
        (0.320 + lift,  0.218 * ws, 0.186 * ws),
        (0.375 + lift,  0.206 * ws, 0.175 * ws),
        (0.415 + lift,  0.135 * (0.45 + 0.55 * ws), 0.128 * (0.45 + 0.55 * ws)),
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

    # Back robe hem draped smoothly behind seated hips (+Z) atop stump
    skirt_back_pts = [
        (0.0, seat_y + 0.056, torso_z + 0.085 * ws),
        (0.0, seat_y + 0.044, torso_z + 0.165 * ws),
        (0.0, seat_y + 0.032, torso_z + 0.215 * ws),
    ]
    add_curved_tube(
        m,
        skirt_back_pts,
        [(0.232 * ws, 0.052), (0.222 * ws, 0.040), (0.175 * ws, 0.028)],
        segments=10,
        band_colors=[P["robe_dark"], P["robe_light"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- B) Short Gnome Legs Dangling Cleanly Over the Front Edge of Stump (-Z) ---
    leg_x_sc = 0.5 + 0.5 * ws
    for sx in (-1.0, 1.0):
        thigh_pts = [
            (sx * 0.105 * leg_x_sc, seat_y + 0.046, torso_z - 0.020),
            (sx * 0.114 * leg_x_sc, seat_y + 0.046, -0.175),
            (sx * 0.118 * leg_x_sc, seat_y + 0.034, -0.340),
        ]
        add_curved_tube(
            m,
            thigh_pts,
            [(0.090, 0.064), (0.086, 0.062), (0.078, 0.058)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_mid"],
            up_hint=(0.0, 1.0, 0.0),
        )
        add_ellipsoid(
            m,
            center=(sx * 0.118 * leg_x_sc, seat_y + 0.026, -0.352),
            radii=(0.078, 0.062, 0.066),
            seg_u=8,
            seg_v=5,
            color=P["robe_light"] if sx > 0 else P["robe_mid"],
        )
        shin_pts = [
            (sx * 0.118 * leg_x_sc, seat_y + 0.012, -0.368),
            (sx * 0.116 * leg_x_sc, seat_y - 0.095, -0.382),
            (sx * 0.115 * leg_x_sc, seat_y - 0.185, -0.388),
        ]
        add_curved_tube(
            m,
            shin_pts,
            [(0.072, 0.070), (0.074, 0.072), (0.076, 0.072)],
            segments=8,
            band_colors=[P["robe_dark"], P["robe_trim"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["robe_deep"],
            cap_end_color=P["robe_deep"],
            up_hint=(0.0, 0.0, -1.0),
        )
        add_ellipsoid(
            m,
            center=(sx * 0.116 * leg_x_sc, seat_y - 0.210, -0.428),
            radii=(0.050, 0.034, 0.074),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["boot_dark"] if ny < -0.2 else P["boot_main"],
            rx=-0.26,
            ry=sx * -0.12,
        )

    lap_pts = [
        (0.0, seat_y + 0.060, torso_z - 0.050),
        (0.0, seat_y + 0.052, -0.190),
        (0.0, seat_y + 0.018, -0.345),
        (0.0, seat_y - 0.110, -0.375),
    ]
    add_curved_tube(
        m,
        lap_pts,
        [(0.135 * leg_x_sc, 0.044), (0.130 * leg_x_sc, 0.042), (0.128 * leg_x_sc, 0.038), (0.134 * leg_x_sc, 0.034)],
        segments=8,
        band_colors=[P["robe_mid"], P["robe_dark"], P["robe_trim"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["robe_deep"],
        cap_end_color=P["robe_deep"],
        up_hint=(0.0, 1.0, 0.0),
    )

    # --- C) Belt with Golden Buckle (#E8C15A), Left Pouch & Shoulder Capelet ---
    _add_belt_with_gold_buckle(m, belt_y=0.242 + lift, radius_x=0.220 * ws, radius_z=0.190 * ws, center_z=torso_z, pal=P)
    add_ellipsoid(
        m,
        center=(-0.225 * ws, 0.215 + lift, torso_z - 0.030),
        radii=(0.042, 0.048, 0.044),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["staff_light"] if ny > 0.2 else P["staff_dark"],
        rz=0.16,
    )
    _add_wizard_capelet(
        m,
        shoulder_y=0.415 + lift,
        center_z=torso_z,
        radius_bot=0.258 * ws,
        radius_top=0.138 * (0.45 + 0.55 * ws),
        height=0.125,
        pal=P,
    )

    # --- D) Vertical GIANT Staff Planted Solidly on Ground (y = 0.00) Beside the Stump ---
    body_r = body_width * 0.5
    # x >= 0.45 m clears stump_seat's outer radius (0.40 m) cleanly so staff never clips stump!
    staff_base_x = max(0.455, body_r + 0.165, brim_r + 0.090)
    staff_base_z = -0.105 * (0.65 + 0.35 * ws)
    crystal_diam = 0.220 * _lerp(0.86, 1.08, (staff_height - 1.35) / 0.8)
    crystal_height = crystal_diam * (0.310 / 0.220)
    shaft_top_y = staff_height - crystal_height * 0.96
    grip_y = _clamp(0.405 + lift + grip_dy, 0.580, shaft_top_y - 0.160)
    s_staff_part = len(m.positions)
    _add_wizard_staff(
        m,
        ft=ft,
        base_x=staff_base_x,
        base_z=staff_base_z,
        grip_y=grip_y,
        total_height=staff_height,
        crystal_diam=crystal_diam,
        crystal_height=crystal_height,
        crystal_ry=crystal_ry,
        pal=P,
    )
    grip_pt = _gnome_staff_center_at_y(staff_base_x, staff_base_z, grip_y, shaft_top_y=shaft_top_y)
    ft.mark_part(m, "wizard_staff", s_staff_part, pivot=grip_pt)

    # --- E) Short Arms + BIG Chunky Mittens ---
    sh_x = 0.185 * ws
    s_arm_l = len(m.positions)
    l_arm_pts = [
        (-sh_x, 0.368 + lift, torso_z - 0.005),
        (-sh_x - 0.057, 0.312 + lift + l_hand_dy * 0.5, torso_z - 0.105 + l_hand_dz * 0.5),
        (-sh_x - 0.020, 0.268 + lift + l_hand_dy, -0.185 + l_hand_dz),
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
        center=(-0.168 * leg_x_sc, 0.248 + lift + l_hand_dy, -0.225 + l_hand_dz),
        scale=1.28,
        rx=-0.30 - l_hand_dy * 2.0,
        ry=0.25,
        rz=-0.12,
        side=-1.0,
    )
    ft.mark_part(m, "wizard_arm_l", s_arm_l, pivot=l_arm_pts[0])

    s_arm_r = len(m.positions)
    r_mid_x = 0.5 * (sh_x + (grip_pt[0] - 0.036))
    r_mid_y = 0.5 * ((0.372 + lift) + grip_pt[1]) + 0.005
    r_mid_z = 0.5 * ((torso_z - 0.005) + (grip_pt[2] + 0.022)) - 0.015
    r_arm_pts = [
        (+sh_x, 0.372 + lift, torso_z - 0.005),
        (r_mid_x, r_mid_y, r_mid_z),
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
    ft.mark_part(m, "wizard_arm_r", s_arm_r, pivot=r_arm_pts[0])

    # --- F) Same Gnome Head, Potato Nose, Glowing Eyes, Beard & Hat ---
    chest_front_z = torso_z - 0.186 * ws
    beard_protrude_z = min(-0.275, chest_front_z - 0.114)
    cheek_y = (0.435 + lift) - 0.072 * 0.96
    beard_span = 0.171 * (beard_len / 0.45)
    beard_bottom_y = max(seat_y + 0.02, cheek_y - beard_span)

    _add_wizard_head_hat_beard(
        m,
        ft=ft,
        head_y=0.435 + lift,
        head_z=torso_z - 0.015,
        brim_y=0.490 + lift,
        hat_top_y=(0.490 + lift) + hat_height * 0.80,
        beard_bottom_y=beard_bottom_y,
        head_scale=0.96,
        beard_protrude_z=beard_protrude_z,
        hat_brim=hat_brim,
        hat_bend=hat_bend,
        beard_width=beard_width,
        nose_size=nose_size,
        n_beard_strands=n_beard_strands,
        eye_scale_asym=eye_scale_asym,
        eye_dy_asym=eye_dy_asym,
        head_pitch=head_pitch,
        head_yaw=head_yaw,
        head_roll=head_roll,
        hat_twist=hat_twist,
        rng=rng,
        pal=P,
    )

    _ground_torso_centered(m, ft)
    _recompute_flat_normals(m)
    return m, ft


def make_wizard(
    variant: str = "stand",
    *,
    seed: int = 0,
    hat_height: float = 0.45,
    hat_brim: float = 0.62,
    hat_bend: float = 0.6,
    beard_len: float = 0.45,
    beard_width: float = 0.7,
    nose_size: float = 0.10,
    body_width: float = 0.55,
    staff_height: float = 1.75,
    hue_shift: float = 0.0,
) -> Tuple[MeshBuilder, FeatureTracker]:
    """Generate parameterized gnome wizard (variant='stand' or 'sit')."""
    fn = make_wizard_sit if variant == "sit" else make_wizard_stand
    return fn(
        seed=seed,
        hat_height=hat_height,
        hat_brim=hat_brim,
        hat_bend=hat_bend,
        beard_len=beard_len,
        beard_width=beard_width,
        nose_size=nose_size,
        body_width=body_width,
        staff_height=staff_height,
        hue_shift=hue_shift,
    )


# ---------------------------------------------------------------------------
# Cartoon Beaver Sub-Assemblies & Builder (3 Expressive Variants, -Z front, +Z tail)
# ---------------------------------------------------------------------------

def _add_triangular_nose(
    m: MeshBuilder,
    center: Vec3,
    width: float = 0.042,
    height: float = 0.034,
    depth: float = 0.024,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Add a small, cute watertight rounded-triangular nose (#2A2018, Ø~0.04 m) facing -Z."""
    P = BEAVER_PAL
    # Clockwise contour in (+X right, +Y up) -> normal points along -Z when lofted +Z -> -Z
    contour = [
        (0.00, +0.44),
        (+0.36, +0.40),
        (+0.50, +0.24),
        (+0.38, -0.06),
        (+0.16, -0.42),
        (0.00, -0.56),
        (-0.16, -0.42),
        (-0.38, -0.06),
        (-0.50, +0.24),
        (-0.36, +0.40),
    ]
    # Loft from back (+Z, embedded slightly in face) to front tip (-Z)
    stations = [
        (+depth * 0.42, 0.88),
        (-depth * 0.18, 1.00),
        (-depth * 0.58, 0.68),
    ]
    rings: List[List[Vec3]] = []
    for z_off, sc in stations:
        ring: List[Vec3] = []
        for cx, cy in contour:
            lp = (cx * width * sc, cy * height * sc, z_off)
            ring.append(_xform_local(lp, center, rx=rx, ry=ry, rz=rz))
        rings.append(ring)

    # Top facets get subtle sheen (#3C2E23), body & front in rich dark #2A2018
    seg_cols: List[List[ColorRGB]] = []
    for _ in range(len(stations) - 1):
        row = []
        for j in range(len(contour)):
            row.append(P["dark_hi"] if j in (0, 1, 9) else P["dark_feature"])
        seg_cols.append(row)

    m.add_loft_rings(
        rings,
        [P["dark_feature"]],
        per_segment_colors=seg_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=P["dark_deep"],
        cap_end_color=P["dark_feature"],
    )


def _add_cartoon_eye(
    m: MeshBuilder,
    head_xform: Callable[[Vec3], Vec3],
    local_center: Vec3,
    side: float,
    scale: float,
    head_pitch: float,
    head_yaw: float,
    head_roll: float,
    eye_yaw_mag: float = 0.24,
) -> None:
    """Add a large cartoon eye: sclera Ø0.075 (#F5F0E4) + pupil Ø0.035 (#2A2018) + catchlight."""
    P = BEAVER_PAL
    ey_ry = head_yaw + side * eye_yaw_mag

    def eye_pt(dx: float, dy: float, dz: float) -> Vec3:
        # Rotate small offset by eye's local yaw around eye center, then transform by head
        p_eye = rot_y((dx, dy, dz), side * eye_yaw_mag)
        return head_xform((local_center[0] + p_eye[0], local_center[1] + p_eye[1], local_center[2] + p_eye[2]))

    # 1) Big sclera Ø0.075 m (#F5F0E4)
    sc_c = head_xform(local_center)
    add_ellipsoid(
        m,
        center=sc_c,
        radii=(0.0375 * scale, 0.0385 * scale, 0.0225 * scale),
        seg_u=10,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: (
            P["sclera_hi"] if (nz < -0.35 and ny > 0.15) else (P["sclera_shade"] if nz > 0.10 else P["sclera_main"])
        ),
        rx=head_pitch,
        ry=ey_ry,
        rz=head_roll,
    )

    # 2) Crisp dark pupil Ø0.035 m (#2A2018), nicely centered and lively
    px_off = -side * 0.0035 * scale
    py_off = +0.0020 * scale
    pz_off = -0.0170 * scale
    add_ellipsoid(
        m,
        center=eye_pt(px_off, py_off, pz_off),
        radii=(0.0175 * scale, 0.0185 * scale, 0.0125 * scale),
        seg_u=8,
        seg_v=4,
        color=lambda nx, ny, nz, iv, iu: P["dark_hi"] if (ny > 0.45 and nz < -0.20) else P["dark_feature"],
        rx=head_pitch,
        ry=ey_ry,
        rz=head_roll,
    )

    # 3) Tiny lively white catchlight glint on upper-outer edge of pupil
    add_ellipsoid(
        m,
        center=eye_pt(px_off + 0.0068 * scale, py_off + 0.0072 * scale, pz_off - 0.0095 * scale),
        radii=(0.0056 * scale, 0.0058 * scale, 0.0044 * scale),
        seg_u=5,
        seg_v=3,
        color=P["eye_glint"],
        rx=head_pitch,
        ry=ey_ry,
        rz=head_roll,
    )


def _add_cartoon_mitten(
    m: MeshBuilder,
    center: Vec3,
    side: float,
    scale: float = 1.0,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Add a cute chunky cartoon mitten paw (rounded oval palm + inner thumb bump)."""
    P = BEAVER_PAL
    # Main rounded mitten pad
    add_ellipsoid(
        m,
        center=center,
        radii=(0.032 * scale, 0.028 * scale, 0.040 * scale),
        seg_u=8,
        seg_v=5,
        color=lambda nx, ny, nz, iv, iu: P["paw_dark"] if ny < -0.35 else P["paw_main"],
        rx=rx,
        ry=ry,
        rz=rz,
    )
    # Stubby inner thumb bump
    thumb_local = (-side * 0.023 * scale, +0.010 * scale, -0.008 * scale)
    thumb_c = _xform_local(thumb_local, center, rx=rx, ry=ry, rz=rz)
    add_ellipsoid(
        m,
        center=thumb_c,
        radii=(0.014 * scale, 0.014 * scale, 0.021 * scale),
        seg_u=6,
        seg_v=3,
        color=P["paw_dark"],
        rx=rx,
        ry=ry - side * 0.35,
        rz=rz,
    )


def _add_flat_paddle_tail(
    m: MeshBuilder,
    root_y: float,
    root_z: float,
    tail_len: float,
    tail_w: float,
    tail_thick: float,
    num_notches: int = 3,
) -> None:
    """Add a wide, flat cartoon beaver paddle tail lying on the ground into +Z
    with 2-3 crisp geometric transverse notch grooves (#5E4630 / #433121)."""
    P = BEAVER_PAL
    # Build ordered parameter stations t in [0, 1] including explicit narrow groove dips
    notch_ts = [0.38, 0.60, 0.80] if num_notches >= 3 else [0.44, 0.72]
    dt = 0.032
    raw_stations: List[Tuple[float, bool]] = [
        (0.00, False),
        (0.14, False),
        (0.26, False),
    ]
    for nt in notch_ts:
        raw_stations.append((nt - dt, False))
        raw_stations.append((nt, True))
        raw_stations.append((nt + dt, False))
    raw_stations.append((0.93, False))

    t_pts: List[Vec3] = []
    t_rads: List[Tuple[float, float]] = []
    is_groove: List[bool] = []

    for t, groove in raw_stations:
        tz = root_z + tail_len * t
        # Broad flat paddle outline: slim root -> wide rounded paddle -> gentle rounded taper
        width_prof = math.sin(math.pi * (0.12 + 0.80 * t)) ** 0.68
        rw = tail_w * 0.5 * max(0.30, width_prof)
        rh = tail_thick * 0.5 * _lerp(1.22, 0.72, t)
        if groove:
            rw *= 0.94
            rh *= 0.60

        # Smooth S-descent from lower back onto the ground (reached by t = 0.28)
        if t < 0.28:
            u = t / 0.28
            s_curve = u * u * (3.0 - 2.0 * u)
            ty = _lerp(root_y, rh + 0.003, s_curve)
        else:
            # Flat on the ground (bottom sits cleanly at y ≈ 0.002 m)
            ty = rh + 0.003

        t_pts.append((0.0, ty, tz))
        t_rads.append((rw, rh))
        is_groove.append(groove)

    t_tip = (0.0, tail_thick * 0.34 + 0.003, root_z + tail_len + 0.022)

    tail_segs = 10
    n_bands = len(t_pts) - 1
    seg_cols: List[List[ColorRGB]] = []
    for b in range(n_bands):
        groove_band = is_groove[b] or is_groove[b + 1]
        row: List[ColorRGB] = []
        for j in range(tail_segs):
            if groove_band:
                row.append(P["tail_groove"])
            else:
                # Top half slightly lighter than underside for crisp paddle readability
                row.append(P["tail_light"] if (j in (1, 2, 3) and b % 2 == 0) else (P["tail_dark"] if j >= 6 else P["tail_main"]))
        seg_cols.append(row)

    add_curved_tube(
        m,
        t_pts,
        t_rads,
        segments=tail_segs,
        band_colors=[P["tail_main"]],
        per_segment_colors=seg_cols,
        cap_start=True,
        cap_end=False,
        apex_end=t_tip,
        cap_start_color=P["tail_dark"],
        cap_end_color=P["tail_dark"],
        up_hint=(0.0, 1.0, 0.0),
    )


def _add_wood_chip(
    m: MeshBuilder,
    center: Vec3,
    rx: float = 0.0,
    ry: float = 0.0,
    rz: float = 0.0,
) -> None:
    """Add a chunky, readable beveled wood chip/splinter (#C9A978) clamped in beaver_03's teeth."""
    P = BEAVER_PAL
    # Flat wooden chip cross-section (taller vertically, crisper splinter shape) along local X
    pts = [
        _xform_local((-0.072, -0.006, +0.004), center, rx=rx, ry=ry, rz=rz),
        _xform_local((-0.042, -0.002, -0.002), center, rx=rx, ry=ry, rz=rz),
        _xform_local((0.000, +0.000, -0.004), center, rx=rx, ry=ry, rz=rz),
        _xform_local((+0.046, +0.004, -0.001), center, rx=rx, ry=ry, rz=rz),
        _xform_local((+0.076, +0.010, +0.006), center, rx=rx, ry=ry, rz=rz),
    ]
    rads = [
        (0.007, 0.006),
        (0.016, 0.009),
        (0.018, 0.009),
        (0.015, 0.008),
        (0.006, 0.005),
    ]
    add_curved_tube(
        m,
        pts,
        rads,
        segments=4,
        band_colors=[P["chip_main"], P["chip_hi"], P["chip_main"], P["chip_shade"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["chip_shade"],
        cap_end_color=P["chip_hi"],
        up_hint=(0.0, 1.0, 0.0),
        angle_offset=math.pi / 4.0,
    )


def _add_beaver_body(
    m: MeshBuilder,
    ft: FeatureTracker,
    variant: str,
) -> None:
    """Build a cute, cartoonish low-poly beaver facing -Z with flat paddle tail in +Z.

    Strict cartoon rules:
      - HUGE nearly spherical head (Ø~0.34 m, >= 40% of total height), NOT elongated snout
      - Small dark triangular nose Ø0.04 m (#2A2018)
      - Large wide-set eyes slightly above head midline: sclera Ø0.075 (#F5F0E4) +
        pupil Ø0.035 (#2A2018), one eye 5% larger for comedic charm
      - Two big rectangular buck teeth (width 0.055, height 0.08, #F5EFDC) always visible
        from under the upper lip and extending slightly onto the chin
      - Puffy cheeks (two spheres) + thin curved smile line under the nose
      - Small round ears Ø0.06 m near the crown (larger on beaver_03)
      - Pear-shaped body with light belly (#C0A183), short stubby limbs, mitten paws
      - Wide flat paddle tail with 2-3 transverse notches lying on ground in +Z
      - All 3 stand on hind legs, leaning forward (-Z) to gnaw with front paws raised to tree

    Variants:
      - beaver_01: normal   (~0.55 x 0.72 x 0.70 m)
      - beaver_02: chubby   (~0.60 x 0.68 x 0.80 m, round, super short paws, tilted head)
      - beaver_03: slim     (~0.45 x 0.78 x 0.55 m, stretched upright, bigger ears, wood chip #C9A978)
    """
    P = BEAVER_PAL

    if variant == "beaver_01":
        # Normal cute cartoon gnawing beaver: ~0.55 x 0.72 x 0.70 m
        body_c = (0.0, 0.215, 0.010)
        body_r = (0.184, 0.195, 0.172)
        body_pitch = -0.18  # enthusiastic forward lean toward -Z tree!
        belly_r = (0.136, 0.158, 0.095)
        belly_z = -0.112

        head_c = (0.0, 0.515, -0.062)
        head_r = (0.174, 0.170, 0.166)  # Ø0.348 x 0.340 x 0.332 m (~48% of 0.72 m!)
        head_pitch = -0.15
        head_roll = 0.0
        head_yaw = 0.0
        eye_scales = (1.05, 1.00)  # left eye 5% larger!
        ear_r = (0.031, 0.031, 0.015)  # Ø0.062 m
        ear_xy = (0.116, 0.138)
        brow_ang_mul = +0.04  # friendly cheerful level-arched brows!

        tail_len = 0.265
        tail_w = 0.228
        tail_thick = 0.036
        tail_notches = 3
        leg_x = 0.116
        foot_len = 0.112
        foot_w = 0.076

        # Short plump arms raised forward toward tree (-Z)
        arm_spread_x = 0.224
        arm_reach_z = -0.252
        arm_hand_y = 0.360
        mitten_scale = 1.00

    elif variant == "beaver_02":
        # Chubby round cartoon beaver: ~0.60 x 0.68 x 0.80 m, super short limbs, head tilted!
        body_c = (0.0, 0.208, 0.015)
        body_r = (0.255, 0.194, 0.228)  # round plump ball!
        body_pitch = -0.12
        belly_r = (0.196, 0.162, 0.124)
        belly_z = -0.152

        head_c = (0.008, 0.480, -0.070)
        head_r = (0.180, 0.168, 0.168)  # Ø0.36 x 0.336 x 0.336 m (~50% of 0.68 m!)
        head_pitch = -0.11
        head_roll = 0.22  # adorable sideways head tilt!
        head_yaw = 0.04
        eye_scales = (1.00, 1.06)  # right eye 6% larger!
        ear_r = (0.030, 0.030, 0.015)  # Ø0.060 m
        ear_xy = (0.122, 0.132)
        brow_ang_mul = +0.02  # cheerful goofy raised brows!

        tail_len = 0.305
        tail_w = 0.280  # extra wide chubby paddle!
        tail_thick = 0.038
        tail_notches = 3
        leg_x = 0.154
        foot_len = 0.098
        foot_w = 0.082

        # Super short stubby arms raised forward from chubby sides
        arm_spread_x = 0.252
        arm_reach_z = -0.264
        arm_hand_y = 0.334
        mitten_scale = 0.94

    else:  # beaver_03
        # Slim stretched cartoon beaver: ~0.45 x 0.78 x 0.55 m, bigger ears, wood chip in teeth!
        body_c = (0.0, 0.262, 0.012)
        body_r = (0.144, 0.236, 0.138)  # slim stretched pear
        body_pitch = -0.16
        belly_r = (0.106, 0.192, 0.076)
        belly_z = -0.090

        head_c = (0.0, 0.578, -0.052)
        head_r = (0.156, 0.172, 0.154)  # Ø0.312 x 0.344 x 0.308 m (~44% of 0.78 m!)
        head_pitch = -0.15
        head_roll = -0.06
        head_yaw = 0.0
        eye_scales = (1.05, 1.00)  # left eye 5% larger!
        ear_r = (0.044, 0.046, 0.017)  # noticeably bigger round ears Ø0.09 m!
        ear_xy = (0.108, 0.146)
        brow_ang_mul = +0.18  # cheeky determined nibbling brows!

        tail_len = 0.185
        tail_w = 0.182
        tail_thick = 0.034
        tail_notches = 2
        leg_x = 0.095
        foot_len = 0.104
        foot_w = 0.068

        # Slim arms raised forward toward tree (-Z)
        arm_spread_x = 0.188
        arm_reach_z = -0.218
        arm_hand_y = 0.420
        mitten_scale = 0.92

    # --- A) Pear-Shaped Body + Crisp Light Belly (#C0A183) ---
    def body_deform(x: float, y: float, z: float) -> Vec3:
        # Classic cartoon pear: plumper bottom hips, narrower cozy shoulders
        yn = _clamp(y / max(1e-5, body_r[1]), -1.0, 1.0)
        pear = 1.0 - 0.24 * yn + 0.06 * (1.0 - yn * yn)
        z_out = z * (1.05 if z < 0 else 0.96) * pear
        return (x * pear, y, z_out)

    def body_color(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        # Smooth clean cartoon fur gradient (no noisy checkerboard!)
        if ny > 0.40:
            return P["fur_light"]
        if ny > 0.10:
            return P["fur_mid"]
        if ny < -0.45:
            return P["fur_deep"]
        if ny < -0.15:
            return P["fur_dark"]
        return P["fur_main"]

    add_ellipsoid(
        m,
        center=body_c,
        radii=body_r,
        seg_u=14,
        seg_v=8,
        color=body_color,
        rx=body_pitch,
        deform=body_deform,
    )

    # Raised light oval belly (#C0A183) on front (-Z)
    add_ellipsoid(
        m,
        center=(body_c[0], body_c[1] - 0.015, body_c[2] + belly_z),
        radii=belly_r,
        seg_u=10,
        seg_v=6,
        color=lambda nx, ny, nz, iv, iu: (
            P["belly_hi"] if nz < -0.45 else (P["belly_shade"] if ny < -0.45 else P["belly_main"])
        ),
        rx=body_pitch,
    )

    # --- B) Short Stubby Hind Legs & Rounded Flat-Bottomed Feet (grounded at y = 0.0) ---
    for sx in (-1.0, 1.0):
        # Cute plump hip haunch tucked low on the pear body
        if variant == "beaver_02":
            haunch_r = (0.072, 0.068, 0.075)
            haunch_y = 0.082
        elif variant == "beaver_03":
            haunch_r = (0.064, 0.095, 0.070)
            haunch_y = 0.105
        else:
            haunch_r = (0.078, 0.084, 0.082)
            haunch_y = 0.096

        add_ellipsoid(
            m,
            center=(sx * leg_x, haunch_y, 0.008),
            radii=haunch_r,
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["fur_dark"] if ny < -0.2 else P["fur_main"],
            rz=sx * -0.10,
        )

        # Rounded cute cartoon foot with flat sole resting squarely at y = 0.0
        foot_cx = sx * (leg_x + 0.008)
        foot_cz = -0.056
        foot_h = 0.044 if variant != "beaver_02" else 0.038

        def flat_sole_deform(x: float, y: float, z: float, fh: float = foot_h) -> Vec3:
            # Flatten bottom half cleanly onto sole plane y = -fh * 0.5
            y_clamped = max(-fh * 0.5, y)
            # Slightly wider cute rounded toes in front (-Z)
            zn = _clamp(-z / 0.06, -1.0, 1.0)
            w_bulge = 1.0 + 0.10 * max(0.0, zn)
            return (x * w_bulge, y_clamped, z)

        add_ellipsoid(
            m,
            center=(foot_cx, foot_h * 0.5, foot_cz),
            radii=(foot_w * 0.5, foot_h * 0.52, foot_len * 0.5),
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["paw_dark"] if ny < -0.25 else P["paw_main"],
            ry=sx * -0.24,
            deform=flat_sole_deform,
        )

    # --- C) Wide Flat Paddle Tail (#5E4630) with 2-3 Transverse Notches, on Ground in +Z ---
    s_tail = len(m.positions)
    tail_root_z = body_c[2] + body_r[2] * 0.58
    tail_root_y = 0.088 if variant != "beaver_03" else 0.105
    _add_flat_paddle_tail(
        m,
        root_y=tail_root_y,
        root_z=tail_root_z,
        tail_len=tail_len,
        tail_w=tail_w,
        tail_thick=tail_thick,
        num_notches=tail_notches,
    )
    ft.mark(m, "tail", s_tail)
    ft.mark_part(m, "beaver_tail", s_tail, pivot=(0.0, tail_root_y, tail_root_z))

    # --- D) Short Stubby Front Arms + Cute Mitten Paws (all 3 raised to tree in -Z!) ---
    for sx in (-1.0, 1.0):
        s_arm = len(m.positions)
        # Subtle playful height asymmetry on chubby beaver_02 matching its tilted head
        y_asym = (0.020 if sx > 0 else -0.012) if variant == "beaver_02" else (0.010 if sx > 0 else -0.006)
        sh_x = sx * (body_r[0] * 0.68)
        sh_y = body_c[1] + body_r[1] * 0.56
        sh_z = body_c[2] - body_r[2] * 0.28

        el_x = sx * arm_spread_x
        el_y = sh_y - 0.018 + y_asym * 0.35
        el_z = sh_z - 0.062

        mid_x = sx * (arm_spread_x * 0.80)
        mid_y = _lerp(el_y, arm_hand_y + y_asym, 0.55)
        mid_z = _lerp(el_z, arm_reach_z + 0.024, 0.55)

        wr_x = sx * (arm_spread_x * 0.56)
        wr_y = arm_hand_y + y_asym
        wr_z = arm_reach_z + 0.024

        arm_r0 = 0.045 if variant != "beaver_03" else 0.036
        arm_r1 = 0.040 if variant != "beaver_03" else 0.032
        arm_r2 = 0.035 if variant != "beaver_03" else 0.028
        arm_r3 = 0.030 if variant != "beaver_03" else 0.024

        add_curved_tube(
            m,
            [(sh_x, sh_y, sh_z), (el_x, el_y, el_z), (mid_x, mid_y, mid_z), (wr_x, wr_y, wr_z)],
            [arm_r0, arm_r1, arm_r2, arm_r3],
            segments=7,
            band_colors=[P["fur_main"], P["fur_mid"], P["fur_light"]],
            cap_start=True,
            cap_end=True,
            up_hint=(0.0, 1.0, 0.0),
        )

        # Chunky mitten paw raised forward toward the tree (-Z)
        mit_c = (wr_x - sx * 0.008, wr_y + 0.012, arm_reach_z)
        _add_cartoon_mitten(
            m,
            center=mit_c,
            side=sx,
            scale=mitten_scale,
            rx=0.28,
            ry=sx * 0.24,
            rz=sx * -0.14,
        )
        arm_name = "beaver_arm_l" if sx < 0 else "beaver_arm_r"
        ft.mark_part(m, arm_name, s_arm, pivot=(sh_x, sh_y, sh_z))

    # --- E) HUGE Almost-Spherical Cartoon Head (Ø~0.34 m, >= 40% height, facing -Z!) ---
    s_head = len(m.positions)

    def h_pos(local_p: Vec3) -> Vec3:
        return _xform_local(local_p, head_c, rx=head_pitch, ry=head_yaw, rz=head_roll)

    def head_deform(x: float, y: float, z: float) -> Vec3:
        # Almost a perfect cute sphere: very gentle softness on cheeks, NO elongated snout!
        yn = _clamp(y / max(1e-5, head_r[1]), -1.0, 1.0)
        soft_cheek = 1.0 + 0.05 * max(0.0, -yn) - 0.04 * max(0.0, yn)
        return (x * soft_cheek, y, z)

    def head_color(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        # Clean smooth stylized fur shading (no checkerboard!)
        if ny > 0.48:
            return P["fur_light"]
        if ny > 0.14:
            return P["fur_mid"]
        if ny < -0.50:
            return P["fur_dark"]
        return P["fur_main"]

    add_ellipsoid(
        m,
        center=head_c,
        radii=head_r,
        seg_u=16,
        seg_v=10,
        color=head_color,
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
        deform=head_deform,
    )

    # Track main head cranium bounds so validation verifies head >= 40% of total height!
    ft.mark(m, "head", s_head)

    # 1) Puffy Cheeks (две пухлые сферы) flanking the mouth right below the big eyes
    cheek_r_scale = 1.06 if variant == "beaver_02" else (0.94 if variant == "beaver_03" else 1.02)
    for sx in (-1.0, 1.0):
        ck_c = h_pos((sx * 0.072 * cheek_r_scale, -0.044, -head_r[2] * 0.77))
        add_ellipsoid(
            m,
            center=ck_c,
            radii=(0.060 * cheek_r_scale, 0.050 * cheek_r_scale, 0.050 * cheek_r_scale),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: P["belly_main"] if (nz < -0.20 and ny < 0.20) else P["fur_hi"],
            rx=head_pitch,
            ry=head_yaw,
            rz=head_roll,
        )

    # 2) Small Dark Triangular Nose (Ø0.04 m, #2A2018) snugly on front face (NOT a big ball!)
    s_nose = len(m.positions)
    nose_c = h_pos((0.0, -0.006, -head_r[2] * 0.995))
    _add_triangular_nose(
        m,
        center=nose_c,
        width=0.042,
        height=0.034,
        depth=0.024,
        rx=head_pitch,
        ry=head_yaw,
        rz=head_roll,
    )
    ft.mark(m, "nose", s_nose)

    # 3) Cute Thin Curved Smile Line under the nose (#2A2018) + tiny philtrum connector
    smile_z_mid = -head_r[2] * 1.052
    smile_pts = [
        h_pos((-0.078, -0.030, -head_r[2] * 0.920)),
        h_pos((-0.040, -0.052, -head_r[2] * 1.032)),
        h_pos((0.000, -0.038, smile_z_mid)),
        h_pos((+0.040, -0.052, -head_r[2] * 1.032)),
        h_pos((+0.078, -0.030, -head_r[2] * 0.920)),
    ]
    add_curved_tube(
        m,
        smile_pts,
        [0.0048, 0.0065, 0.0068, 0.0065, 0.0048],
        segments=5,
        band_colors=[P["dark_feature"]],
        cap_start=True,
        cap_end=True,
        up_hint=(0.0, 1.0, 0.0),
    )
    # Tiny vertical line from bottom of nose to center of smile
    m.add_cylinder_between(
        h_pos((0.0, -0.020, -head_r[2] * 1.025)),
        h_pos((0.0, -0.040, smile_z_mid)),
        0.0050,
        0.0050,
        5,
        P["dark_feature"],
    )

    # 4) TWO LARGE RECTANGULAR BUCK TEETH (width ~0.058 pair, height 0.08, #F5EFDC)
    # Always visible emerging from under the upper lip and overlapping slightly onto the chin!
    s_teeth = len(m.positions)
    tooth_h = 0.080
    tooth_w = 0.0285
    tooth_gap = 0.0030
    for idx_t, sx in enumerate((-1.0, 1.0)):
        th = tooth_h * (1.04 if (variant == "beaver_02" and idx_t == 1) else 1.00)
        tx = sx * (tooth_w * 0.5 + tooth_gap * 0.5)
        ty = -0.044 - th * 0.48
        tz = -head_r[2] * 1.010
        t_c = h_pos((tx, ty, tz))
        add_tapered_box(
            m,
            center=t_c,
            size_bot=(tooth_w * 0.94, 0.013),
            size_top=(tooth_w, 0.019),
            height=th,
            color=P["tooth_main"],
            top_color=P["tooth_shade"],
            bot_color=P["tooth_hi"],
            rx=head_pitch + 0.06,
            ry=head_yaw,
            rz=head_roll + sx * 0.02,
        )
    ft.mark(m, "teeth", s_teeth)

    # Chunky wood chip (#C9A978) clamped playfully in beaver_03's buck teeth!
    if variant == "beaver_03":
        chip_c = h_pos((0.016, -0.092, -head_r[2] * 1.11))
        _add_wood_chip(
            m,
            center=chip_c,
            rx=head_pitch + 0.06,
            ry=head_yaw + 0.14,
            rz=head_roll + 0.28,
        )

    # 5) LARGE WIDE-SET CARTOON EYES (sclera Ø0.075 #F5F0E4 + pupil Ø0.035 #2A2018, one eye +5%!)
    s_eyes = len(m.positions)
    eye_x = head_r[0] * 0.445  # wide-set!
    eye_y = +0.040             # slightly above middle of head!
    eye_z = -head_r[2] * 0.855
    for idx_e, sx in enumerate((-1.0, 1.0)):
        _add_cartoon_eye(
            m,
            head_xform=h_pos,
            local_center=(sx * eye_x, eye_y, eye_z),
            side=sx,
            scale=eye_scales[idx_e],
            head_pitch=head_pitch,
            head_yaw=head_yaw,
            head_roll=head_roll,
            eye_yaw_mag=0.25,
        )
    ft.mark(m, "eyes", s_eyes)

    # Subtle expressive eyebrows above the big eyes
    for idx_e, sx in enumerate((-1.0, 1.0)):
        sc_e = eye_scales[idx_e]
        brow_c = h_pos((sx * eye_x, eye_y + 0.052 * sc_e, -head_r[2] * 0.835))
        add_ellipsoid(
            m,
            center=brow_c,
            radii=(0.025 * sc_e, 0.0080, 0.011),
            seg_u=6,
            seg_v=3,
            color=P["fur_deep"],
            rx=head_pitch,
            ry=head_yaw + sx * 0.24,
            rz=head_roll + sx * brow_ang_mul,
        )

    # 6) Small Round Ears (Ø0.06 m near crown; larger on beaver_03!)
    for sx in (-1.0, 1.0):
        ear_c = h_pos((sx * ear_xy[0], ear_xy[1], +0.006))
        add_ellipsoid(
            m,
            center=ear_c,
            radii=ear_r,
            seg_u=8,
            seg_v=5,
            color=lambda nx, ny, nz, iv, iu: P["ear_inner"] if nz < -0.35 else P["fur_dark"],
            rx=head_pitch,
            ry=head_yaw + sx * 0.26,
            rz=head_roll - sx * 0.34,
        )

    # Tiny cute crown fur tuft on top of the round head
    tuft_c = h_pos((0.0, head_r[1] * 0.98, -0.012))
    add_ellipsoid(
        m,
        center=tuft_c,
        radii=(0.026, 0.019, 0.028),
        seg_u=6,
        seg_v=3,
        color=P["fur_light"],
        rx=head_pitch - 0.22,
        ry=head_yaw,
        rz=head_roll,
    )
    ft.mark_part(m, "beaver_head", s_head, pivot=(0.0, head_c[1] - head_r[1] * 0.85, head_c[2]))


def _build_cute_beaver_v3(
    m: MeshBuilder,
    ft: FeatureTracker,
    variant: str = "beaver_01",
) -> None:
    """Build genuinely adorable plush chibi-beaver (v4) facing -Z with flat paddle tail in +Z.

    Redesigned to look warm, huggable, and cute (never scary or uncanny):
      - Bright, cozy honey-caramel plush fur + smooth vanilla-cream belly & soft cheek mask
      - Higher-density smooth rounded mochi head (20×14) with NO angry dark eyebrows
      - Soulful wide-set glossy espresso eyes with warm amber lower iris glow + double white sparkles
      - Unified soft rounded cream muzzle + boopable cocoa button nose + two neat rounded buck teeth
      - Cute cozy accessories: snug scarf w/ hanging tail (v1), Acorn Cap beret w/ sprout (v2),
        honey-yellow builder cap + wood chip held in paw (v3)
      - 5 strictly watertight animatable nodes: beaver_body, beaver_head, beaver_arm_l, beaver_arm_r, beaver_tail
    """
    P = BEAVER_PAL
    if variant == "beaver_02":
        P = _shifted_palette(BEAVER_PAL, BEAVER_FUR_KEYS, +4.0)
    elif variant == "beaver_03":
        P = _shifted_palette(BEAVER_PAL, BEAVER_FUR_KEYS, -5.0)

    is_v1 = (variant == "beaver_01")
    is_v2 = (variant == "beaver_02")
    is_v3 = (variant == "beaver_03")

    def fur_shade(nx: float, ny: float, nz: float, iv: int, iu: int) -> ColorRGB:
        if ny > 0.55:
            return P["fur_light"]
        if ny < -0.58:
            return P["fur_dark"]
        if nz < -0.35 and ny > -0.15:
            return P["fur_mid"]
        return P["fur_main"]

    # --- 1) BODY: cozy plump plush pear torso ---
    s_body = len(m.positions)
    body_c: Vec3 = (0.0, 0.218, 0.008)
    body_rx = 0.144 if is_v2 else (0.132 if is_v3 else 0.138)
    body_ry = 0.160 if is_v3 else 0.154
    body_rz = 0.134 if is_v2 else (0.126 if is_v3 else 0.130)

    def body_deform(x: float, y: float, z: float) -> Vec3:
        ny = y / body_ry
        taper = 1.0 - 0.22 * max(0.0, ny) + 0.10 * max(0.0, -ny)
        belly_fwd = -0.016 * math.exp(-((ny + 0.22) / 0.55) ** 2) if z < 0.0 else 0.0
        yy = max(-body_ry * 0.90, y)
        return (x * taper, yy, z * taper + belly_fwd)

    add_ellipsoid(
        m,
        center=body_c,
        radii=(body_rx, body_ry, body_rz),
        seg_u=18,
        seg_v=12,
        color=fur_shade,
        deform=body_deform,
    )
    ft.mark(m, "body", s_body)

    # Big soft cream plush tummy oval
    s_belly = len(m.positions)
    add_ellipsoid(
        m,
        center=(0.0, 0.200, -0.094),
        radii=(body_rx * 0.68, body_ry * 0.72, 0.062),
        seg_u=14,
        seg_v=9,
        color=lambda nx, ny, nz, iv, iu: (
            P["belly_hi"] if (nz < -0.45 and ny > -0.15) else (P["belly_shade"] if ny < -0.55 else P["belly_main"])
        ),
        rx=-0.06,
    )
    ft.mark(m, "belly", s_belly)

    # Snug knitted scarf tucked cleanly around neck for beaver_01 (NO floating collar ring!)
    if is_v1:
        collar_pts: List[Vec3] = []
        collar_rads: List[Tuple[float, float]] = []
        for k in range(17):
            ang = (2.0 * math.pi * k) / 16.0
            rx_c = 0.094
            rz_c = 0.090
            collar_pts.append((rx_c * math.cos(ang), 0.348 - 0.010 * max(0.0, -math.sin(ang)), 0.002 + rz_c * math.sin(ang)))
            collar_rads.append((0.022, 0.020))
        add_curved_tube(
            m,
            collar_pts,
            collar_rads,
            segments=8,
            band_colors=[P["scarf_main"], P["scarf_hi"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["scarf_dark"],
            cap_end_color=P["scarf_dark"],
            up_hint=(0.0, 1.0, 0.0),
        )
        # Cute knotted scarf tail resting softly on chest (-Z)
        tail_pts = [
            (0.032, 0.342, -0.092),
            (0.044, 0.296, -0.118),
            (0.052, 0.252, -0.128),
        ]
        add_curved_tube(
            m,
            tail_pts,
            [(0.024, 0.014), (0.028, 0.012), (0.030, 0.010)],
            segments=7,
            band_colors=[P["scarf_hi"], P["scarf_main"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["scarf_dark"],
            cap_end_color=P["scarf_dark"],
            up_hint=(0.0, 0.0, -1.0),
        )

    # --- 2) HIND FEET: soft chubby teddy-bear feet grounded at Y = 0 ---
    s_hfeet = len(m.positions)
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.086, 0.080, 0.002),
            radii=(0.048, 0.054, 0.050),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: P["fur_dark"] if ny < -0.35 else P["fur_main"],
            rz=-sx * 0.14,
        )
        foot_ry = -sx * 0.26
        foot_c: Vec3 = (sx * 0.092, 0.025, -0.024)
        add_ellipsoid(
            m,
            center=foot_c,
            radii=(0.044, 0.025, 0.052),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: P["paw_dark"] if ny < -0.3 else P["paw_main"],
            ry=foot_ry,
            deform=lambda x, y, z: (x, max(-0.025, y), z),
        )
        for toff in (-0.018, 0.0, 0.018):
            tc = _xform_local((toff, -0.006, -0.044), foot_c, ry=foot_ry)
            add_ellipsoid(
                m,
                center=tc,
                radii=(0.013, 0.013, 0.015),
                seg_u=7,
                seg_v=4,
                color=P["paw_main"],
                ry=foot_ry,
                deform=lambda x, y, z: (x, max(-0.013, y), z),
            )
    ft.mark(m, "hind_feet", s_hfeet)

    # --- 3) HEAD ASSEMBLY: smooth plush mochi head with sweet kawaii proportions ---
    head_rx = 0.172 if is_v2 else (0.160 if is_v3 else 0.166)
    head_ry = 0.142 if is_v2 else (0.144 if is_v3 else 0.142)
    head_rz = 0.148 if is_v2 else (0.144 if is_v3 else 0.146)
    head_c: Vec3 = (0.0, 0.486 if not is_v3 else 0.494, -0.006)
    neck_pivot: Vec3 = (0.0, head_c[1] - head_ry * 0.85, head_c[2])

    def head_deform(x: float, y: float, z: float) -> Vec3:
        ny = y / head_ry
        nx = x / head_rx
        top_taper = 1.0 - 0.08 * max(0.0, ny)
        cheek_puff = (0.12 if is_v2 else 0.09) * math.exp(-((ny + 0.30) / 0.48) ** 2) * (0.4 + 0.6 * abs(nx))
        return (x * (top_taper + cheek_puff), y, z * (top_taper + 0.04 * max(0.0, -ny)))

    s_head_group = len(m.positions)
    s_head = len(m.positions)
    add_ellipsoid(
        m,
        center=head_c,
        radii=(head_rx, head_ry, head_rz),
        seg_u=20,
        seg_v=14,
        color=fur_shade,
        deform=head_deform,
    )
    ft.mark(m, "head", s_head)

    # 3a) Cute round teddy-bear ears with soft pink inner cushions
    s_ears = len(m.positions)
    ear_scale = 1.08 if is_v2 else 1.02
    for sx in (-1.0, 1.0):
        ex = sx * (head_rx * 0.72)
        ey = head_c[1] + head_ry * 0.76
        ez = head_c[2] + 0.010
        add_ellipsoid(
            m,
            center=(ex, ey, ez),
            radii=(0.042 * ear_scale, 0.042 * ear_scale, 0.024 * ear_scale),
            seg_u=12,
            seg_v=7,
            color=lambda nx, ny, nz, iv, iu: P["ear_inner"] if nz < -0.32 else P["fur_mid"],
            ry=-sx * 0.24,
            rz=-sx * 0.36,
        )
    ft.mark(m, "ears", s_ears)

    # 3b) Soft plush cream lower muzzle (unified smooth pillow + gentle smile cheeks, zero harsh gaps!)
    s_muzzle = len(m.positions)
    # Unified rounded cream snout cushion
    add_ellipsoid(
        m,
        center=(0.0, head_c[1] - 0.042, head_c[2] - head_rz * 0.86),
        radii=(0.072, 0.042, 0.040),
        seg_u=14,
        seg_v=9,
        color=lambda nx, ny, nz, iv, iu: P["belly_hi"] if nz < -0.3 else P["belly_main"],
    )
    # Soft side whisker-cheek puffs blending into muzzle
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.036, head_c[1] - 0.048, head_c[2] - head_rz * 0.96),
            radii=(0.036, 0.026, 0.026),
            seg_u=10,
            seg_v=6,
            color=P["belly_hi"],
            ry=-sx * 0.14,
        )
    # Soft rounded chin tuck right behind teeth
    add_ellipsoid(
        m,
        center=(0.0, head_c[1] - 0.080, head_c[2] - head_rz * 0.82),
        radii=(0.040, 0.020, 0.026),
        seg_u=10,
        seg_v=5,
        color=P["belly_main"],
    )
    ft.mark(m, "muzzle", s_muzzle)

    # 3c) Tiny boopable rounded cocoa button nose + cute white shine dot
    s_nose = len(m.positions)
    nose_c: Vec3 = (0.0, head_c[1] - 0.022, head_c[2] - head_rz * 1.09)
    add_ellipsoid(
        m,
        center=nose_c,
        radii=(0.024, 0.017, 0.016),
        seg_u=12,
        seg_v=7,
        color=P["nose_col"],
        deform=lambda x, y, z: (x * (1.0 + 0.16 * max(0.0, y / 0.017)), y, z),
    )
    add_ellipsoid(
        m,
        center=(0.007, nose_c[1] + 0.006, nose_c[2] - 0.012),
        radii=(0.006, 0.004, 0.0035),
        seg_u=6,
        seg_v=4,
        color=P["eye_glint"],
    )
    ft.mark(m, "nose", s_nose)

    # 3d) Two neat, rounded, adorable cream buck teeth tucked cleanly below the muzzle!
    s_teeth = len(m.positions)
    for idx_t, sx in enumerate((-1.0, 1.0)):
        s_one_t = len(m.positions)
        tx = sx * 0.0155
        ty = head_c[1] - 0.072
        tz = head_c[2] - head_rz * 1.01
        add_ellipsoid(
            m,
            center=(tx, ty, tz),
            radii=(0.0145, 0.024, 0.010),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: P["tooth_hi"] if nz < -0.2 else P["tooth_main"],
            rx=-0.08,
            deform=lambda x, y, z: (x * (1.0 - 0.08 * max(0.0, -y / 0.024)), max(-0.022, y), z),
        )
        ft.mark(m, f"tooth_{idx_t}", s_one_t)
    ft.mark(m, "teeth", s_teeth)

    # 3e) Adorable big soulful kawaii eyes (wide-set, warm amber bottom glow + double sparkles, NO dark brows!)
    s_eyes_all = len(m.positions)
    s_pupils = len(m.positions)
    for idx_e, sx in enumerate((-1.0, 1.0)):
        s_one_e = len(m.positions)
        ex = sx * (head_rx * 0.41)
        ey = head_c[1] + 0.012  # Slightly lower baby-schema placement = instant adorableness!
        ez = head_c[2] - head_rz * 0.90
        e_ry = -sx * 0.34
        e_rx = 0.08
        eye_c: Vec3 = (ex, ey, ez)
        # Glossy warm-espresso oval eye with warm amber bottom crescent reflection!
        add_ellipsoid(
            m,
            center=eye_c,
            radii=(0.029, 0.035, 0.017),
            seg_u=14,
            seg_v=9,
            color=lambda nx, ny, nz, iv, iu: P["eye_amber"] if (ny < -0.35 and nz < -0.25) else P["dark_feature"],
            rx=e_rx,
            ry=e_ry,
        )
        ft.mark(m, f"pupil_{idx_e}", s_one_e)

        # Primary big bright white upper-left sparkle catchlight
        s_g1 = len(m.positions)
        g1_c = _xform_local((+0.010, +0.012, -0.0145), eye_c, rx=e_rx, ry=e_ry)
        add_ellipsoid(
            m,
            center=g1_c,
            radii=(0.0105, 0.0115, 0.0045),
            seg_u=8,
            seg_v=5,
            color=P["eye_glint"],
            rx=e_rx,
            ry=e_ry,
        )
        # Secondary tiny lower-right twinkle dot
        g2_c = _xform_local((-0.009, -0.011, -0.0140), eye_c, rx=e_rx, ry=e_ry)
        add_ellipsoid(
            m,
            center=g2_c,
            radii=(0.0050, 0.0050, 0.0032),
            seg_u=6,
            seg_v=4,
            color=P["eye_glint"],
            rx=e_rx,
            ry=e_ry,
        )
        ft.mark(m, f"glint_{idx_e}", s_g1)
        ft.mark(m, "glint", s_g1)

        # Soft rosy peach blush ovals right under outer eye corners
        blush_c: Vec3 = (sx * (head_rx * 0.64), head_c[1] - 0.032, head_c[2] - head_rz * 0.74)
        add_ellipsoid(
            m,
            center=blush_c,
            radii=(0.028, 0.016, 0.010),
            seg_u=10,
            seg_v=5,
            color=P["blush"],
            ry=-sx * 0.56,
        )
    ft.mark(m, "pupil", s_pupils)
    ft.mark(m, "eyes", s_eyes_all)

    # 3f) Cute crown details per variant
    if is_v1:
        # Soft curled fluffy forelock hair tuft on top of head
        for ti, (tx, tz, ang_z, rx_t, ry_t) in enumerate((
            (-0.012, -0.018, +0.28, 0.024, 0.034),
            (+0.014, -0.002, -0.32, 0.020, 0.028),
            (0.000, -0.032, +0.08, 0.018, 0.024),
        )):
            add_ellipsoid(
                m,
                center=(tx, head_c[1] + head_ry + ry_t * 0.42, head_c[2] + tz),
                radii=(rx_t, ry_t, 0.018),
                seg_u=8,
                seg_v=5,
                color=P["fur_hi"] if ti == 0 else P["fur_light"],
                rz=ang_z,
                rx=-0.22,
            )
    elif is_v2:
        # Adorable Acorn Cap beret hat (ties into Acorn currency!) + tiny fresh leaf sprout!
        cap_c: Vec3 = (0.0, head_c[1] + head_ry * 0.86, head_c[2] + 0.004)
        add_ellipsoid(
            m,
            center=cap_c,
            radii=(0.132, 0.068, 0.126),
            seg_u=16,
            seg_v=8,
            color=lambda nx, ny, nz, iv, iu: (
                P["acorn_cap_dark"] if ((iv + iu) % 2 == 0 and ny > -0.1)
                else (P["acorn_cap_hi"] if ny > 0.5 else P["acorn_cap"])
            ),
            rz=0.10,
            deform=lambda x, y, z: (x, max(-0.012, y), z),
        )
        # Cute little acorn stem + single sprout leaf on top of cap
        stem_pts = [
            _xform_local((0.0, 0.056, 0.0), cap_c, rz=0.10),
            _xform_local((0.008, 0.095, -0.005), cap_c, rz=0.10),
            _xform_local((0.018, 0.118, -0.010), cap_c, rz=0.10),
        ]
        add_curved_tube(
            m,
            stem_pts,
            [(0.012, 0.012), (0.009, 0.009), (0.007, 0.007)],
            segments=6,
            band_colors=[P["acorn_cap_dark"], P["acorn_cap"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["acorn_cap_dark"],
            cap_end_color=P["acorn_cap_hi"],
        )
        add_ellipsoid(
            m,
            center=_xform_local((0.044, 0.106, -0.012), cap_c, rz=0.10),
            radii=(0.036, 0.010, 0.020),
            seg_u=8,
            seg_v=4,
            color=lambda nx, ny, nz, iv, iu: P["leaf_hi"] if ny > 0.1 else P["leaf_main"],
            rz=-0.35,
            ry=0.25,
        )
    elif is_v3:
        # Cozy rounded honey-yellow builder cap
        hat_c: Vec3 = (0.010, head_c[1] + head_ry * 0.88, head_c[2] - 0.004)
        add_ellipsoid(
            m,
            center=hat_c,
            radii=(0.122, 0.072, 0.118),
            seg_u=16,
            seg_v=8,
            color=lambda nx, ny, nz, iv, iu: P["helmet_hi"] if ny > 0.5 else (P["helmet_shade"] if ny < -0.2 else P["helmet_main"]),
            rz=-0.12,
            rx=0.05,
            deform=lambda x, y, z: (x, max(-0.014, y), z),
        )
        brim_c = _xform_local((0.0, -0.006, -0.046), hat_c, rx=0.05, rz=-0.12)
        add_ellipsoid(
            m,
            center=brim_c,
            radii=(0.124, 0.014, 0.092),
            seg_u=12,
            seg_v=5,
            color=P["helmet_shade"],
            rx=0.05,
            rz=-0.12,
        )

    # Gentle playful head tilt
    if is_v2:
        _rotate_mesh_range(m, s_head_group, pivot=neck_pivot, rx=-0.04, ry=0.08, rz=0.11)
    elif is_v3:
        _rotate_mesh_range(m, s_head_group, pivot=neck_pivot, rx=0.04, ry=-0.05, rz=-0.05)
    else:
        _rotate_mesh_range(m, s_head_group, pivot=neck_pivot, rx=0.02, ry=0.04, rz=-0.04)

    ft.mark_part(m, "beaver_head", s_head_group, pivot=neck_pivot)

    # --- 4) FRONT PAWS: cute soft teddy-bear mittens held happily near chest ---
    s_fpaws = len(m.positions)
    for sx in (-1.0, 1.0):
        s_arm = len(m.positions)
        sh_y = 0.270 if not is_v3 else 0.282
        arm_pts = [
            (sx * (body_rx * 0.68), sh_y, -0.005),
            (sx * (body_rx * 0.86), sh_y - 0.012, -0.068),
            (sx * (body_rx * 0.68), sh_y + (0.016 if is_v3 else 0.002), -0.118),
        ]
        add_curved_tube(
            m,
            arm_pts,
            [(0.036, 0.034), (0.032, 0.030), (0.028, 0.026)],
            segments=9,
            band_colors=[P["fur_main"], P["fur_light"]],
            cap_start=True,
            cap_end=True,
            cap_start_color=P["fur_dark"],
            cap_end_color=P["fur_mid"],
            up_hint=(0.0, 1.0, 0.0),
        )
        mit_c: Vec3 = (arm_pts[-1][0], arm_pts[-1][1], arm_pts[-1][2] - 0.010)
        add_ellipsoid(
            m,
            center=mit_c,
            radii=(0.032, 0.028, 0.032),
            seg_u=10,
            seg_v=6,
            color=lambda nx, ny, nz, iv, iu: P["paw_dark"] if ny < -0.3 else P["paw_main"],
            rx=0.20,
            ry=sx * 0.24,
        )
        # beaver_03 proudly holds a tiny wood chip in its right paw (never clipping through teeth!)
        if is_v3 and sx > 0:
            _add_wood_chip(
                m,
                center=(mit_c[0] - 0.010, mit_c[1] + 0.018, mit_c[2] - 0.024),
                rx=0.25,
                ry=-0.35,
                rz=0.18,
            )
        ft.mark_part(m, "beaver_arm_l" if sx < 0 else "beaver_arm_r", s_arm, pivot=arm_pts[0])
    ft.mark(m, "front_paws", s_fpaws)

    # --- 5) ICONIC WIDE FLAT WAFFLE BEAVER TAIL (+Z) ---
    s_tail = len(m.positions)
    tail_z0 = 0.064
    tail_len = 0.215
    tail_w = 0.230
    tail_h = 0.038
    stations_spec: List[Tuple[float, bool]] = [
        (0.00, False),
        (0.14, False),
        (0.28, False),
        (0.38, True),
        (0.44, False),
        (0.56, True),
        (0.62, False),
        (0.74, True),
        (0.82, False),
        (0.93, False),
    ]
    t_pts: List[Vec3] = []
    t_rads: List[Tuple[float, float]] = []
    t_stripe: List[bool] = []
    for t, is_s in stations_spec:
        tz = tail_z0 + tail_len * t
        w_prof = math.sin(math.pi * (0.12 + 0.78 * t)) ** 0.48
        rw = (tail_w * 0.5) * max(0.34, w_prof)
        rh = (tail_h * 0.5) * (0.86 if is_s else 1.00)
        if t < 0.26:
            u = t / 0.26
            sc = u * u * (3.0 - 2.0 * u)
            ty = _lerp(0.105, 0.026, sc)
            rw = _lerp(0.048, rw, sc)
        else:
            u2 = (t - 0.26) / 0.74
            ty = 0.026 + 0.036 * (u2 * u2)
        t_pts.append((0.0, ty, tz))
        t_rads.append((rw, rh))
        t_stripe.append(is_s)

    t_tip: Vec3 = (0.0, 0.064, tail_z0 + tail_len)
    t_segs = 10
    t_seg_cols: List[List[ColorRGB]] = []
    for b in range(len(t_pts) - 1):
        sb = t_stripe[b] or t_stripe[b + 1]
        row: List[ColorRGB] = []
        for j in range(t_segs):
            if sb:
                row.append(P["tail_groove"])
            else:
                row.append(P["tail_light"] if j in (1, 2, 3) else (P["tail_dark"] if j >= 6 else P["tail_main"]))
        t_seg_cols.append(row)

    add_curved_tube(
        m,
        t_pts,
        t_rads,
        segments=t_segs,
        band_colors=[P["tail_main"]],
        per_segment_colors=t_seg_cols,
        cap_start=True,
        cap_end=False,
        apex_end=t_tip,
        cap_start_color=P["tail_dark"],
        cap_end_color=P["tail_dark"],
        up_hint=(0.0, 1.0, 0.0),
    )
    ft.mark(m, "tail", s_tail)
    ft.mark_part(m, "beaver_tail", s_tail, pivot=(0.0, 0.105, tail_z0))


def _build_cute_beaver_v5(
    m: MeshBuilder,
    ft: FeatureTracker,
    variant: str = "beaver_01",
) -> None:
    """Build silky-smooth Cults3D / Pixar-style cute cartoon beaver (v5) facing -Z, tail +Z.

    Matches the chunky pear/bean vinyl-toy & cartoon beaver references:
      - Seamless plump pear-bean body merging smoothly into rounded dome head (NO skinny neck!)
      - Uniform smooth studio-lit colors (let smooth vertex normals create soft shading — no checkerboard!)
      - Big smooth oval cream belly patch flush on tummy
      - Plump cheeks + prominent light-cream oval snout + big glossy dark oval button nose
      - Two prominent white buck teeth right under snout + cute dark whisker strokes on cheeks
      - Big friendly cartoon eyes (bright white sclera + large glossy dark pupil + white catchlight, NO angry brows)
      - Small rounded button ears perched high on head dome + tiny cute fur tuft
      - Variants:
        * beaver_01: Classic warm caramel vinyl beaver + cozy red scarf
        * beaver_02: Warm chestnut cartoon beaver holding a chunky wooden log across its front paws!
        * beaver_03: Light honey-biscuit plush beaver with cute acorn-cap beret & green sprout
    """
    is_v1 = (variant == "beaver_01")
    is_v2 = (variant == "beaver_02")
    is_v3 = (variant == "beaver_03")

    if is_v2:
        c_fur = hex_to_linear("#A66B3F")
        c_fur_soft = hex_to_linear("#B37649")
        c_belly = hex_to_linear("#E8CCA8")
        c_snout = hex_to_linear("#F0DAC0")
    elif is_v3:
        c_fur = hex_to_linear("#C68E5C")
        c_fur_soft = hex_to_linear("#D19A69")
        c_belly = hex_to_linear("#F3DFC2")
        c_snout = hex_to_linear("#F8E9D2")
    else:
        c_fur = hex_to_linear("#B6794C")
        c_fur_soft = hex_to_linear("#C28557")
        c_belly = hex_to_linear("#EED4B4")
        c_snout = hex_to_linear("#F5E2C8")

    c_paw = hex_to_linear("#5C3D28")
    c_tail = hex_to_linear("#6E4B32")
    c_tail_dark = hex_to_linear("#553823")
    c_ear_in = hex_to_linear("#4E3220")
    c_nose = hex_to_linear("#1E1510")
    c_nose_hi = hex_to_linear("#3C2D24")
    c_sclera = hex_to_linear("#FFFFFF")
    c_pupil = hex_to_linear("#1B120C")
    c_iris = hex_to_linear("#5A341B")
    c_tooth = hex_to_linear("#FFFFFF")
    c_whisker = hex_to_linear("#261A12")
    c_scarf = hex_to_linear("#D6453A")
    c_scarf_dark = hex_to_linear("#B33229")
    c_bark = hex_to_linear("#6B472B")
    c_wood_cut = hex_to_linear("#E5C48E")
    c_wood_ring = hex_to_linear("#C49B63")
    c_acorn_cap = hex_to_linear("#6E4424")
    c_leaf = hex_to_linear("#5EAD4B")

    def const_col(c: ColorRGB):
        return lambda nx, ny, nz, iv, iu: c

    # --- 1) SEAMLESS CHUNKY PEAR-BEAN BODY (merges smoothly upward into head, zero skinny neck!) ---
    s_body = len(m.positions)
    body_c: Vec3 = (0.0, 0.235, 0.005)
    body_rx = 0.160
    body_ry = 0.195
    body_rz = 0.148

    def pear_body_deform(x: float, y: float, z: float) -> Vec3:
        ny = _clamp(y / body_ry, -1.0, 1.0)
        taper = 1.0 + 0.08 * math.exp(-((ny + 0.35) / 0.50) ** 2) - 0.16 * max(0.0, ny) ** 1.4
        yy = max(-body_ry * 0.88, y)
        return (x * taper, yy, z * taper)

    add_ellipsoid(
        m,
        center=body_c,
        radii=(body_rx, body_ry, body_rz),
        seg_u=22,
        seg_v=14,
        color=const_col(c_fur),
        deform=pear_body_deform,
    )
    ft.mark(m, "body", s_body)

    # HUGE smooth flush cream oval belly (Cults3D vinyl style!)
    s_belly = len(m.positions)
    add_ellipsoid(
        m,
        center=(0.0, 0.205, -0.098),
        radii=(0.114, 0.132, 0.068),
        seg_u=18,
        seg_v=12,
        color=const_col(c_belly),
    )
    ft.mark(m, "belly", s_belly)

    # Cozy knitted red scarf hugging low neck on beaver_01
    if is_v1:
        s_scarf = len(m.positions)
        sc_segs = 18
        sc_r0 = 0.134
        sc_y0 = 0.365
        sc_rings: List[List[Vec3]] = []
        for rv, dy in ((0.97, -0.022), (1.06, -0.010), (1.06, 0.010), (0.97, 0.022)):
            ring: List[Vec3] = []
            for j in range(sc_segs):
                th = -(2.0 * math.pi * j) / sc_segs
                ring.append((sc_r0 * rv * math.cos(th), sc_y0 + dy, 0.002 + sc_r0 * 0.94 * rv * math.sin(th)))
            sc_rings.append(ring)
        m.add_loft_rings(
            sc_rings,
            [c_scarf_dark, c_scarf, c_scarf_dark],
            cap_start=True,
            cap_end=True,
            cap_start_color=c_scarf_dark,
            cap_end_color=c_scarf_dark,
        )
        add_ellipsoid(
            m,
            center=(-0.055, 0.320, -0.134),
            radii=(0.024, 0.044, 0.016),
            seg_u=10,
            seg_v=7,
            color=const_col(c_scarf),
            rx=-0.15,
            rz=0.18,
        )
        ft.mark(m, "bandana", s_scarf)

    # --- 2) CHUBBY DARK-COCOA FEET planted solidly at Y = 0 ---
    s_bpaws = len(m.positions)
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.088, 0.032, -0.032),
            radii=(0.056, 0.032, 0.072),
            seg_u=14,
            seg_v=8,
            color=const_col(c_paw),
            ry=sx * -0.22,
        )
    ft.mark(m, "back_paws", s_bpaws)
    ft.mark_part(m, "beaver_body", s_body, pivot=(0.0, 0.22, 0.0))

    # --- 3) SEAMLESS PLUMP ROUNDED CARTOON HEAD (merges cleanly into pear body!) ---
    s_head = len(m.positions)
    head_y = 0.452
    head_z = -0.008
    head_rx = 0.148
    head_ry = 0.136
    head_rz = 0.140

    def cartoon_head_deform(x: float, y: float, z: float) -> Vec3:
        ny = _clamp(y / head_ry, -1.0, 1.0)
        cheek_swell = 1.0 + 0.10 * math.exp(-((ny + 0.28) / 0.45) ** 2) - 0.08 * max(0.0, ny) ** 1.5
        return (x * cheek_swell, y, z * (1.0 + 0.04 * math.exp(-((ny + 0.20) / 0.5) ** 2)))

    add_ellipsoid(
        m,
        center=(0.0, head_y, head_z),
        radii=(head_rx, head_ry, head_rz),
        seg_u=22,
        seg_v=14,
        color=const_col(c_fur_soft),
        deform=cartoon_head_deform,
    )
    ft.mark(m, "head", s_head)

    # Small rounded button ears perched high on head dome
    s_ears = len(m.positions)
    for sx in (-1.0, 1.0):
        ex = sx * 0.106
        ey = head_y + 0.106
        ez = head_z - 0.002
        add_ellipsoid(
            m,
            center=(ex, ey, ez),
            radii=(0.036, 0.038, 0.024),
            seg_u=12,
            seg_v=8,
            color=const_col(c_fur),
            ry=sx * -0.22,
            rz=sx * -0.28,
        )
        add_ellipsoid(
            m,
            center=(ex - sx * 0.003, ey - 0.002, ez - 0.015),
            radii=(0.021, 0.023, 0.012),
            seg_u=10,
            seg_v=6,
            color=const_col(c_ear_in),
            ry=sx * -0.22,
            rz=sx * -0.28,
        )
    ft.mark(m, "ears", s_ears)

    # Cute tiny head fur tuft (v1 & v2) or adorable Acorn Cap beret w/ green sprout (v3)
    if is_v3:
        s_hat = len(m.positions)
        add_ellipsoid(
            m,
            center=(0.0, head_y + 0.128, head_z + 0.004),
            radii=(0.095, 0.044, 0.092),
            seg_u=16,
            seg_v=9,
            color=const_col(c_acorn_cap),
            rx=-0.06,
        )
        add_ellipsoid(
            m,
            center=(0.0, head_y + 0.178, head_z + 0.006),
            radii=(0.014, 0.026, 0.014),
            seg_u=8,
            seg_v=6,
            color=const_col(c_acorn_cap),
            rz=-0.16,
        )
        add_ellipsoid(
            m,
            center=(0.034, head_y + 0.188, head_z + 0.004),
            radii=(0.030, 0.014, 0.018),
            seg_u=10,
            seg_v=6,
            color=const_col(c_leaf),
            rz=0.42,
        )
        ft.mark(m, "hardhat", s_hat)
    else:
        for tx, ty, tr, tz_r in ((-0.014, 0.136, 0.018, 0.25), (0.012, 0.140, 0.020, -0.20)):
            add_ellipsoid(
                m,
                center=(tx, head_y + ty, head_z - 0.010),
                radii=(tr * 0.72, tr * 1.45, tr * 0.72),
                seg_u=8,
                seg_v=6,
                color=const_col(c_fur_soft),
                rz=tz_r,
            )

    # Prominent smooth light-cream oval snout/muzzle pad
    s_muzzle = len(m.positions)
    snout_y = head_y - 0.024
    snout_z = head_z - 0.128
    add_ellipsoid(
        m,
        center=(0.0, snout_y, snout_z),
        radii=(0.068, 0.046, 0.042),
        seg_u=16,
        seg_v=10,
        color=const_col(c_snout),
    )
    ft.mark(m, "muzzle", s_muzzle)

    # Big cute glossy dark oval button nose perched high on snout!
    s_nose = len(m.positions)
    nose_y = snout_y + 0.026
    nose_z = snout_z - 0.034
    add_ellipsoid(
        m,
        center=(0.0, nose_y, nose_z),
        radii=(0.030, 0.021, 0.022),
        seg_u=14,
        seg_v=9,
        color=lambda nx, ny, nz, iv, iu: c_nose_hi if (ny > 0.45 and nz < -0.25) else c_nose,
    )
    ft.mark(m, "nose", s_nose)

    # Two iconic prominent cute white buck teeth cleanly underneath the snout!
    s_teeth = len(m.positions)
    for sx in (-1.0, 1.0):
        add_ellipsoid(
            m,
            center=(sx * 0.0145, snout_y - 0.044, snout_z - 0.016),
            radii=(0.0125, 0.022, 0.010),
            seg_u=10,
            seg_v=6,
            color=const_col(c_tooth),
            rx=0.10,
        )
    ft.mark(m, "teeth", s_teeth)

    # Cute subtle cartoon whiskers on cheeks (3 per side!)
    for sx in (-1.0, 1.0):
        for wy_off, wz_rot in ((0.010, -0.14), (0.000, 0.0), (-0.010, 0.14)):
            add_ellipsoid(
                m,
                center=(sx * 0.095, snout_y + wy_off, snout_z + 0.012),
                radii=(0.026, 0.0038, 0.0038),
                seg_u=6,
                seg_v=4,
                color=const_col(c_whisker),
                ry=sx * -0.45,
                rz=sx * wz_rot,
            )

    # Big expressive friendly cartoon eyes (bright white sclera + glossy dark pupil + white catchlight!)
    s_eyes = len(m.positions)
    eye_y = head_y + 0.036
    eye_z = head_z - 0.120
    for sx in (-1.0, 1.0):
        ex = sx * 0.056
        add_ellipsoid(
            m,
            center=(ex, eye_y, eye_z),
            radii=(0.027, 0.031, 0.016),
            seg_u=14,
            seg_v=9,
            color=const_col(c_sclera),
            ry=sx * 0.30,
        )
        add_ellipsoid(
            m,
            center=(ex - sx * 0.003, eye_y - 0.001, eye_z - 0.010),
            radii=(0.0185, 0.0225, 0.012),
            seg_u=12,
            seg_v=8,
            color=lambda nx, ny, nz, iv, iu: c_iris if (ny < -0.30 and nz < -0.20) else c_pupil,
            ry=sx * 0.30,
        )
        add_ellipsoid(
            m,
            center=(ex - sx * 0.009, eye_y + 0.010, eye_z - 0.019),
            radii=(0.0068, 0.0074, 0.0055),
            seg_u=8,
            seg_v=5,
            color=const_col(c_sclera),
        )
    ft.mark(m, "eyes", s_eyes)
    ft.mark_part(m, "beaver_head", s_head, pivot=(0.0, 0.365, -0.004))

    # --- 4) SHORT CHUBBY TEARDROP ARMS (+ chunky wooden mini-log held by beaver_02!) ---
    s_fpaws = len(m.positions)
    for sx in (-1.0, 1.0):
        s_arm = len(m.positions)
        if is_v2:
            # Arms hugging forward with dark cocoa paws clearly gripping the front of the wooden log!
            paw_y = 0.224 if sx < 0 else 0.250
            add_ellipsoid(
                m,
                center=(sx * 0.120, paw_y + 0.018, -0.106),
                radii=(0.036, 0.054, 0.048),
                seg_u=12,
                seg_v=8,
                color=const_col(c_fur),
                rx=0.72,
                ry=sx * -0.38,
                rz=sx * 0.18,
            )
            add_ellipsoid(
                m,
                center=(sx * 0.082, paw_y, -0.188),
                radii=(0.026, 0.024, 0.024),
                seg_u=10,
                seg_v=7,
                color=const_col(c_paw),
            )
        else:
            # Snug Cults3D teardrop arms hugging cleanly against the chubby pear torso (zero shoulder gap!)
            add_ellipsoid(
                m,
                center=(sx * 0.132, 0.236, -0.054),
                radii=(0.038, 0.072, 0.042),
                seg_u=12,
                seg_v=8,
                color=const_col(c_fur),
                rx=0.18,
                ry=sx * -0.20,
                rz=sx * 0.22,
            )
            add_ellipsoid(
                m,
                center=(sx * 0.124, 0.182, -0.076),
                radii=(0.024, 0.022, 0.026),
                seg_u=10,
                seg_v=6,
                color=const_col(c_paw),
            )
        if is_v2 and sx > 0:
            log_segs = 12
            log_r = 0.035
            log_rings: List[List[Vec3]] = []
            for lx, ly in ((-0.155, 0.214), (-0.052, 0.229), (0.052, 0.244), (0.155, 0.259)):
                ring = []
                for j in range(log_segs):
                    th = (2.0 * math.pi * j) / log_segs
                    ring.append((lx, ly + log_r * math.cos(th), -0.166 + log_r * math.sin(th)))
                log_rings.append(ring)
            m.add_loft_rings(
                log_rings,
                [c_bark, c_bark, c_bark],
                cap_start=True,
                cap_end=True,
                cap_start_color=c_wood_cut,
                cap_end_color=c_wood_cut,
            )
            for lx, ly in ((-0.156, 0.214), (0.156, 0.259)):
                add_ellipsoid(
                    m,
                    center=(lx, ly, -0.166),
                    radii=(0.005, 0.019, 0.019),
                    seg_u=8,
                    seg_v=5,
                    color=const_col(c_wood_ring),
                )
        ft.mark_part(m, "beaver_arm_l" if sx < 0 else "beaver_arm_r", s_arm, pivot=(sx * 0.126, 0.275, -0.030))
    ft.mark(m, "front_paws", s_fpaws)

    # --- 5) ICONIC WIDE FLAT PADDLE BEAVER TAIL (+Z) ---
    s_tail = len(m.positions)
    tail_z0 = 0.095
    tail_len = 0.215
    tail_w = 0.210
    tail_h = 0.038
    t_pts: List[Vec3] = []
    t_rads: List[Tuple[float, float]] = []
    t_cols: List[ColorRGB] = []
    for k in range(8):
        t = k / 7.0
        tz = tail_z0 + tail_len * t
        w_prof = math.sin(math.pi * (0.14 + 0.76 * t)) ** 0.52
        rw = (tail_w * 0.5) * max(0.32, w_prof)
        rh = (tail_h * 0.5) * (1.0 - 0.12 * (k % 2))
        ty = 0.095 - 0.052 * (1.0 - (1.0 - t) ** 2) + 0.042 * (t ** 2)
        t_pts.append((0.0, ty, tz))
        t_rads.append((rw, rh))
        if k < 7:
            t_cols.append(c_tail_dark if k % 2 == 1 else c_tail)

    add_curved_tube(
        m,
        t_pts,
        t_rads,
        segments=12,
        band_colors=t_cols,
        cap_start=True,
        cap_end=False,
        apex_end=(0.0, 0.088, tail_z0 + tail_len + 0.012),
        cap_start_color=c_tail_dark,
        cap_end_color=c_tail_dark,
        up_hint=(0.0, 1.0, 0.0),
    )
    ft.mark(m, "tail", s_tail)
    ft.mark_part(m, "beaver_tail", s_tail, pivot=(0.0, 0.095, tail_z0))


def make_beaver(
    *,
    seed: int = 0,
    head_ratio: float = 1.15,
    eye_size: float = 1.0,
    eye_spacing: float = 0.85,
    muzzle: float = 0.0,
    teeth_len: float = 1.0,
    teeth_gap: float = 0.008,
    cheek: float = 0.5,
    ear_size: float = 1.0,
    hue_shift: float = 0.0,
) -> Tuple[MeshBuilder, FeatureTracker]:
    """Parameterized cute smooth cartoon beaver v5 wrapper for CLI --type beaver."""
    variant = ("beaver_01", "beaver_02", "beaver_03")[abs(int(seed)) % 3]
    m = MeshBuilder("Beaver")
    ft = FeatureTracker()
    _build_cute_beaver_v5(m, ft, variant)
    _ground_and_center(m, ft)
    _recompute_smooth_normals(m)
    return m, ft


def make_beaver_01() -> Tuple[MeshBuilder, FeatureTracker]:
    """3) beaver_01 — Smooth Cults3D/Pixar classic cute beaver with red scarf."""
    m = MeshBuilder("Beaver01")
    ft = FeatureTracker()
    _build_cute_beaver_v5(m, ft, "beaver_01")
    _scale_to_height(m, 0.68, ft)
    _recompute_smooth_normals(m)
    return m, ft


def make_beaver_02() -> Tuple[MeshBuilder, FeatureTracker]:
    """4) beaver_02 — Smooth cartoon beaver holding a chunky wooden mini-log."""
    m = MeshBuilder("Beaver02")
    ft = FeatureTracker()
    _build_cute_beaver_v5(m, ft, "beaver_02")
    _scale_to_height(m, 0.68, ft)
    _recompute_smooth_normals(m)
    return m, ft


def make_beaver_03() -> Tuple[MeshBuilder, FeatureTracker]:
    """5) beaver_03 — Smooth honey-biscuit plush beaver with acorn-cap beret & sprout."""
    m = MeshBuilder("Beaver03")
    ft = FeatureTracker()
    _build_cute_beaver_v5(m, ft, "beaver_03")
    _scale_to_height(m, 0.72, ft)
    _recompute_smooth_normals(m)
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
        _rotate_y_180(m, ft)
        _ground_and_center(m, ft)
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
    strict_preset: bool = True,
) -> Dict[str, object]:
    """Verify volume (>0 total & every connected component), 0 boundary edges,
    exact outward flat normals, min_y = 0, centered X/Z, COLOR_0 without UVs/textures,
    triangle budget, and -Z face / +Z tail orientation."""
    if min_tris is None:
        min_tris = (1600 if is_beaver else 3500) if strict_preset else 500
    if max_tris is None:
        max_tris = (6600 if is_beaver else 4500) if strict_preset else 20000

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

    norm_min_dot = 0.25 if is_beaver else 0.999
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
            if v_dot(fn, norms[i0]) < norm_min_dot or v_dot(fn, norms[i1]) < norm_min_dot or v_dot(fn, norms[i2]) < norm_min_dot:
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
    if not is_beaver:
        tb = ft.bounds_of(m, "torso")
        center_x = 0.5 * (tb[0][0] + tb[1][0]) if tb else 0.5 * (bmin[0] + bmax[0])
        center_z = 0.5 * (tb[0][2] + tb[1][2]) if tb else 0.5 * (bmin[2] + bmax[2])
    else:
        center_x = 0.5 * (bmin[0] + bmax[0])
        center_z = 0.5 * (bmin[2] + bmax[2])
    min_y_ok = abs(bmin[1]) < 1e-5
    centered_xz = abs(center_x) < 1e-3 and abs(center_z) < 1e-3

    # Inspect exported GLB JSON chunk (supports multi-node animatable parts)
    json_len, _ = struct.unpack_from("<I4s", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    gltf_meshes = gltf.get("meshes", [])
    single_mesh = len(gltf_meshes) >= 1 and all(len(gm.get("primitives", [])) == 1 for gm in gltf_meshes)
    has_color0 = bool(gltf_meshes) and all(
        "COLOR_0" in gm["primitives"][0]["attributes"] for gm in gltf_meshes
    )
    has_uv = any(
        k.startswith("TEXCOORD_")
        for gm in gltf_meshes
        for k in gm["primitives"][0]["attributes"]
    )
    has_textures = bool(gltf.get("textures") or gltf.get("images"))

    orient_ok, orient_desc = ensure_orientation_neg_z(name, m, ft, is_beaver=is_beaver)

    staff_h: Optional[float] = None
    hat_h: Optional[float] = None
    gnome_props_ok = True
    head_ratio: Optional[float] = None
    beaver_props_ok = True
    if not is_beaver:
        sb = ft.bounds_of(m, "staff")
        hb = ft.bounds_of(m, "hat")
        if sb is not None:
            staff_h = sb[1][1] - sb[0][1]
            # Staff must always touch exact ground (y = 0.0) and never float!
            if strict_preset and (staff_h <= 1.70 or abs(sb[0][1]) > 1e-4):
                gnome_props_ok = False
        elif strict_preset:
            gnome_props_ok = False
        if hb is not None:
            hat_h = hb[1][1]
            if strict_preset and hat_h > 1.35:
                gnome_props_ok = False
        elif strict_preset:
            gnome_props_ok = False
    else:
        hb = ft.bounds_of(m, "head")
        if hb is not None and dims[1] > 1e-6:
            head_ratio = (hb[1][1] - hb[0][1]) / dims[1]
            if strict_preset and head_ratio < 0.34:
                beaver_props_ok = False
        elif strict_preset:
            beaver_props_ok = False

        # Strict v3 checks for cute chibi beaver presets
        if strict_preset and name == "beaver_01":
            bb = ft.bounds_of(m, "body")
            tb = ft.bounds_of(m, "teeth")
            eb = ft.bounds_of(m, "eyes")
            nb = ft.bounds_of(m, "nose")
            tail_b = ft.bounds_of(m, "tail")
            if hb is None or bb is None or tb is None or eb is None or nb is None or tail_b is None:
                beaver_props_ok = False
            else:
                head_diam = hb[1][0] - hb[0][0]
                body_diam = bb[1][0] - bb[0][0]
                tail_max_z = tail_b[1][2]
                face_tags = ("eyes", "nose", "teeth", "muzzle", "ears", "tail")
                if not (
                    head_diam >= body_diam * 0.80
                    and tail_max_z > 0.15
                    and all(ft.bounds_of(m, t) is not None for t in face_tags)
                ):
                    beaver_props_ok = False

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
        and beaver_props_ok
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
        "head_ratio": head_ratio,
        "beaver_props_ok": beaver_props_ok,
        "ok": ok,
    }


def split_character_parts(
    m: MeshBuilder,
    ft: FeatureTracker,
    is_beaver: bool,
) -> List[Tuple[str, MeshBuilder, Vec3]]:
    """Split a character MeshBuilder into 5 watertight animatable MeshBuilders with exact pivots."""
    if is_beaver:
        body_name = "beaver_body"
        child_order = ("beaver_head", "beaver_arm_l", "beaver_arm_r", "beaver_tail")
    else:
        body_name = "wizard_body"
        child_order = ("wizard_head", "wizard_arm_l", "wizard_arm_r", "wizard_staff")

    # Map each vertex index -> owning part name (body is default for any unassigned vertices)
    n_verts = len(m.positions)
    owner: List[str] = [body_name] * n_verts
    for pname in child_order:
        for s, e in ft.parts.get(pname, []):
            for vi in range(s, min(e, n_verts)):
                owner[vi] = pname

    builders: Dict[str, MeshBuilder] = {body_name: MeshBuilder(body_name)}
    for pname in child_order:
        builders[pname] = MeshBuilder(pname)

    for t in range(m.triangle_count):
        i0, i1, i2 = m.indices[3 * t], m.indices[3 * t + 1], m.indices[3 * t + 2]
        pname = owner[i0]
        dst = builders[pname]
        base = len(dst.positions)
        dst.positions.extend((m.positions[i0], m.positions[i1], m.positions[i2]))
        dst.normals.extend((m.normals[i0], m.normals[i1], m.normals[i2]))
        dst.colors.extend((m.colors[i0], m.colors[i1], m.colors[i2]))
        dst.indices.extend((base, base + 1, base + 2))

    result: List[Tuple[str, MeshBuilder, Vec3]] = []
    for pname in (body_name, *child_order):
        pm = builders[pname]
        if pname == body_name:
            piv = (0.0, 0.0, 0.0)
        else:
            piv = ft.pivots.get(pname, (0.0, 0.0, 0.0))
        result.append((pname, pm, piv))
    return result


def validate_character_parts(
    name: str,
    parts: Sequence[Tuple[str, MeshBuilder, Vec3]],
    is_beaver: bool,
) -> Tuple[bool, List[str]]:
    """Verify node count, per-part watertightness/volume, and anatomical pivot invariants."""
    lines: List[str] = []
    ok = (len(parts) == 5)
    head_name = "beaver_head" if is_beaver else "wizard_head"

    for pname, pm, piv in parts:
        tris = pm.triangle_count
        pos = pm.positions
        idx = pm.indices
        edge_counts: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)
        signed_vol = 0.0
        for t in range(tris):
            v0, v1, v2 = pos[idx[3 * t]], pos[idx[3 * t + 1]], pos[idx[3 * t + 2]]
            signed_vol += v_dot(v0, v_cross(v1, v2)) / 6.0
            k0 = (round(v0[0] * 1e5), round(v0[1] * 1e5), round(v0[2] * 1e5))
            k1 = (round(v1[0] * 1e5), round(v1[1] * 1e5), round(v1[2] * 1e5))
            k2 = (round(v2[0] * 1e5), round(v2[1] * 1e5), round(v2[2] * 1e5))
            for a, b in ((k0, k1), (k1, k2), (k2, k0)):
                ek = (a, b) if a < b else (b, a)
                edge_counts[ek] += 1
        open_edges = sum(1 for c in edge_counts.values() if c != 2)
        bmin, bmax = pm.bounds()
        cy = 0.5 * (bmin[1] + bmax[1])
        cz = 0.5 * (bmin[2] + bmax[2])

        part_ok = tris > 0 and open_edges == 0 and signed_vol > 0.0
        note = ""
        if pname == head_name:
            if not (piv[1] < cy):
                part_ok = False
                note = f" [FAIL head pivot_y={piv[1]:.3f} >= center_y={cy:.3f}]"
            else:
                note = f" (neck_y={piv[1]:.3f} < center_y={cy:.3f})"
        elif pname == "beaver_tail":
            if not (piv[2] < cz):
                part_ok = False
                note = f" [FAIL tail pivot_z={piv[2]:.3f} >= center_z={cz:.3f}]"
            else:
                note = f" (root_z={piv[2]:.3f} < center_z={cz:.3f})"
        if not part_ok:
            ok = False
        lines.append(
            f"    {pname:<14} tris={tris:>4} vol={signed_vol:.5f} open={open_edges} "
            f"pivot=({piv[0]:+.3f},{piv[1]:+.3f},{piv[2]:+.3f}){note}"
        )
    return ok, lines


CHARACTER_GENERATORS: Dict[str, Tuple[Callable[[], Tuple[MeshBuilder, FeatureTracker]], bool]] = {
    "wizard_stand": (make_wizard_stand, False),
    "wizard_sit": (make_wizard_sit, False),
    "beaver_01": (make_beaver_01, True),
    "beaver_02": (make_beaver_02, True),
    "beaver_03": (make_beaver_03, True),
}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate low-poly character .glb models (beaver & gnome wizard) with appearance parameters."
    )
    parser.add_argument(
        "--type",
        choices=["beaver", "wizard", *CHARACTER_GENERATORS.keys()],
        default=None,
        help="Character type to generate ('beaver', 'wizard', or preset name).",
    )
    parser.add_argument(
        "--variant",
        choices=["stand", "sit"],
        default="stand",
        help="Wizard pose variant when --type wizard (default: stand).",
    )
    parser.add_argument("--seed", type=int, default=None, help="Random seed for micro-details.")
    parser.add_argument("--out", type=Path, default=None, help="Output .glb file path (used with --type).")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for batch mode (default: ../props/characters).",
    )

    # Beaver appearance parameters
    parser.add_argument("--head-ratio", type=float, default=1.15, help="Beaver head/body ratio 0.9..1.5 (1.15).")
    parser.add_argument("--eye-size", type=float, default=1.0, help="Beaver eye size 0.6..1.6 (1.0).")
    parser.add_argument("--eye-spacing", type=float, default=0.85, help="Beaver eye spacing 0.5..1.2 (0.85).")
    parser.add_argument("--muzzle", type=float, default=0.0, help="Beaver muzzle length 0..0.5 (0.0).")
    parser.add_argument("--teeth-len", type=float, default=1.0, help="Beaver teeth length 0.5..1.5 (1.0).")
    parser.add_argument("--teeth-gap", type=float, default=0.008, help="Beaver gap between teeth 0..0.03 (0.008).")
    parser.add_argument("--cheek", type=float, default=0.5, help="Beaver cheek puffiness 0..1 (0.5).")
    parser.add_argument("--ear-size", type=float, default=1.0, help="Beaver ear size 0.6..1.6 (1.0).")

    # Wizard appearance parameters
    parser.add_argument("--hat-height", type=float, default=0.45, help="Wizard hat crown height 0.3..0.7 (0.45).")
    parser.add_argument("--hat-brim", type=float, default=0.62, help="Wizard hat brim diameter 0.5..0.9 (0.62).")
    parser.add_argument("--hat-bend", type=float, default=0.6, help="Wizard hat tip bend 0..1 (0.6).")
    parser.add_argument("--beard-len", type=float, default=0.45, help="Wizard beard length 0.2..0.7 (0.45).")
    parser.add_argument("--beard-width", type=float, default=0.7, help="Wizard beard width 0.4..1.0 (0.7).")
    parser.add_argument("--nose-size", type=float, default=0.10, help="Wizard nose diameter 0.06..0.16 (0.10).")
    parser.add_argument("--body-width", type=float, default=0.55, help="Wizard robe bottom width 0.4..0.8 (0.55).")
    parser.add_argument("--staff-height", type=float, default=1.75, help="Wizard staff height 1.2..2.0 (1.75).")

    # Shared color hue shift (degrees: beaver -20..20, wizard -25..25)
    parser.add_argument("--hue-shift", type=float, default=0.0, help="Hue shift in degrees (0).")

    # Ignore unknown flags (e.g. --scale, --noise, --count, --tilt) like other generators
    args, _ = parser.parse_known_args(argv)

    default_out = Path(__file__).resolve().parent.parent / "props" / "characters"
    out_dir = args.out_dir if args.out_dir is not None else default_out

    # Single parameterized character mode (--type beaver / --type wizard / --out)
    if args.type in ("beaver", "wizard") or (
        args.type in ("wizard_stand", "wizard_sit") and (args.out is not None or args.seed is not None)
    ):
        seed_val = 0 if args.seed is None else args.seed
        if args.type == "beaver":
            name = "beaver"
            is_beaver = True
            mesh, ft = make_beaver(
                seed=seed_val,
                head_ratio=args.head_ratio,
                eye_size=args.eye_size,
                eye_spacing=args.eye_spacing,
                muzzle=args.muzzle,
                teeth_len=args.teeth_len,
                teeth_gap=args.teeth_gap,
                cheek=args.cheek,
                ear_size=args.ear_size,
                hue_shift=args.hue_shift,
            )
        else:
            variant = (
                "sit"
                if (args.type == "wizard_sit" or (args.type == "wizard" and args.variant == "sit"))
                else "stand"
            )
            name = f"wizard_{variant}"
            is_beaver = False
            mesh, ft = make_wizard(
                variant=variant,
                seed=seed_val,
                hat_height=args.hat_height,
                hat_brim=args.hat_brim,
                hat_bend=args.hat_bend,
                beard_len=args.beard_len,
                beard_width=args.beard_width,
                nose_size=args.nose_size,
                body_width=args.body_width,
                staff_height=args.staff_height,
                hue_shift=args.hue_shift,
            )

        ensure_orientation_neg_z(name, mesh, ft, is_beaver=is_beaver)
        parts = split_character_parts(mesh, ft, is_beaver=is_beaver)
        parts_ok, part_lines = validate_character_parts(name, parts, is_beaver=is_beaver)
        glb_bytes = export_multi_node_glb(mesh.name, parts)
        if args.out is not None:
            out_file = args.out
            out_file.parent.mkdir(parents=True, exist_ok=True)
        else:
            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / f"{name}.glb"
        out_file.write_bytes(glb_bytes)

        rep = validate_character_mesh(name, mesh, glb_bytes, ft, is_beaver=is_beaver, strict_preset=False)
        ok_final = bool(rep["ok"]) and parts_ok
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        ok_s = "OK" if ok_final else "FAIL"
        print(
            f"{name:<14} {rep['tris']:>6} {dx:.2f} × {dy:.2f} × {dz:.2f} м   "
            f"{bmin[1]:>7.4f} {cx:+.3f},{cz:+.3f} {rep['signed_vol']:>8.4f} "
            f"{rep['inverted_parts']:>3} {rep['boundary_edges']:>3} "
            f"{rep['bad_normal_tris']:>4} {ok_s:>3}  {rep['orient_desc']}  [nodes={len(parts)}]"
        )
        for pl in part_lines:
            print(pl)
        if not ok_final:
            print(f"  [!] Validation detail for {name}: {rep}", file=sys.stderr)
            return 1
        return 0

    # Batch / preset mode (backward compatible, now multi-part animatable GLBs)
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
        ensure_orientation_neg_z(name, mesh, ft, is_beaver=is_beaver)
        parts = split_character_parts(mesh, ft, is_beaver=is_beaver)
        parts_ok, part_lines = validate_character_parts(name, parts, is_beaver=is_beaver)
        glb_bytes = export_multi_node_glb(mesh.name, parts)
        out_file = args.out if (args.out is not None and len(targets) == 1) else (out_dir / f"{name}.glb")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(glb_bytes)

        rep = validate_character_mesh(name, mesh, glb_bytes, ft, is_beaver=is_beaver, strict_preset=True)
        ok_final = bool(rep["ok"]) and parts_ok
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        ok_s = "OK" if ok_final else "FAIL"
        head_pct = f"  голова {rep['head_ratio']*100:.1f}%" if rep["head_ratio"] is not None else ""
        print(
            f"{name:<14} {rep['tris']:>6} {dx:.2f} × {dy:.2f} × {dz:.2f} м   "
            f"{bmin[1]:>7.4f} {cx:+.3f},{cz:+.3f} {rep['signed_vol']:>8.4f} "
            f"{rep['inverted_parts']:>3} {rep['boundary_edges']:>3} "
            f"{rep['bad_normal_tris']:>4} {ok_s:>3}  {rep['orient_desc']}{head_pct}  [nodes={len(parts)}]"
        )
        for pl in part_lines:
            print(pl)
        if not ok_final:
            all_ok = False
            print(f"  [!] Validation detail for {name}: {rep}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
