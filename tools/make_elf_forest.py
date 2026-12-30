#!/usr/bin/env python3
"""Procedural generator for the Endless Elven Giant-Tree Forest pack (10 watertight GLBs).

Generates 3 lightweight background giant-forest models in props/tree/:
  1) giant_bg_tree_01      — Фоновый гигант 1/2 (22 м, 6 корней, широкая крона, ~750 tris)
  2) giant_bg_tree_02      — Фоновый гигант 2/2 (26 м, мощный древний ствол, ~820 tris)
  3) forest_backdrop_wall  — Стена леса для горизонта (32×28 м дуга из 7 стволов + кроны, ~480 tris)

And 7 physically-anchored elven treetop village structures in props/elf/:
  4) elf_wrap_balcony      — Круговая терраса вокруг ствола (360°, обнимает ствол, с подкосами и фонарями)
  5) elf_house_tree        — Эльфийский домик на дереве (светящиеся окна, изогнутая крыша, стоит на террасе)
  6) elf_watchtower_pod    — Эльфийская беседка-башенка (6 колонн, шпиль, подвесной фонарь внутри)
  7) elf_rope_bridge       — Подвесной эльфийский мост (пролёт ровно 14.0 м по Z, оба конца на Y=0)
  8) elf_lantern_bracket   — Фонарь на кронштейне в ствол (задняя планка в коре Z=0, фонарь на крюке +Z)
  9) elf_spiral_stair      — Винтовая лестница вокруг ствола (от земли Y=0 до балкона Y=12.0 м)
 10) elf_arch_gate         — Эльфийская арка-ворота на тропе (4.8×5.2 м, стоит на земле Y=0, с фонарями)

All models are strictly watertight (0 open edges), flat-shaded, COLOR_0 vertex colors only
(no UVs, no textures), positive signed volume, meters, Y up.
"""

from __future__ import annotations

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
from make_elf import ELF_PALETTE  # noqa: E402
from make_tree import TREE_PALETTE  # noqa: E402

REPO_ROOT = _TOOLS_DIR.parent
OUT_TREE = REPO_ROOT / "props" / "tree"
OUT_ELF = REPO_ROOT / "props" / "elf"

# Foliage & forest depth shades matching canopy_cluster & young trees
FOLIAGE_PAL: Dict[str, ColorRGB] = {
    "deep": hex_to_linear("#213D1C"),
    "dark": hex_to_linear("#2C4F24"),
    "mid": hex_to_linear("#39652D"),
    "light": hex_to_linear("#487A38"),
    "hi": hex_to_linear("#598D44"),
    "mist_bark": hex_to_linear("#32261C"),
    "mist_bark_hi": hex_to_linear("#3F3023"),
    "mist_canopy_dark": hex_to_linear("#223F20"),
    "mist_canopy_mid": hex_to_linear("#2C4F28"),
    "mist_canopy_hi": hex_to_linear("#376131"),
    "stone_dark": hex_to_linear("#5A5E62"),
    "stone_main": hex_to_linear("#70757A"),
    "stone_hi": hex_to_linear("#878D92"),
}


def _hash(i: float, seed: float = 0.0) -> float:
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _add_tube(
    m: MeshBuilder,
    p0: Vec3,
    p1: Vec3,
    r0: float,
    r1: float,
    color: ColorRGB,
    sides: int = 6,
    cap_color: ColorRGB | None = None,
) -> None:
    """Watertight outward-wound tapered cylinder/beam from p0 to p1."""
    axis = v_sub(p1, p0)
    length = v_len(axis)
    if length < 1e-6:
        return
    d = v_scale(axis, 1.0 / length)
    up = (0.0, 1.0, 0.0) if abs(d[1]) < 0.92 else (1.0, 0.0, 0.0)
    u = v_norm(v_cross(up, d))
    v = v_cross(d, u)
    # Right-handed (u, v, d) frame -> +ang is CCW looking down +d (outward normals!)
    ring0: List[Vec3] = []
    ring1: List[Vec3] = []
    for k in range(sides):
        ang = (2.0 * math.pi * k) / sides
        ca, sa = math.cos(ang), math.sin(ang)
        dir_r = v_add(v_scale(u, ca), v_scale(v, sa))
        ring0.append(v_add(p0, v_scale(dir_r, r0)))
        ring1.append(v_add(p1, v_scale(dir_r, r1)))
    cc = cap_color if cap_color is not None else color
    m.add_loft_rings(
        [ring0, ring1],
        [color],
        cap_start=True,
        cap_end=True,
        cap_start_color=cc,
        cap_end_color=cc,
    )


def _add_polyline_tube(
    m: MeshBuilder,
    pts: Sequence[Vec3],
    radii: Sequence[float],
    colors: Sequence[ColorRGB],
    sides: int = 6,
) -> None:
    """Watertight multi-segment tube along polyline (no duplicate internal end caps!)."""
    n = len(pts)
    if n < 2:
        return
    rings: List[List[Vec3]] = []
    prev_u: Vec3 | None = None
    for i in range(n):
        if i == 0:
            d = v_norm(v_sub(pts[1], pts[0]))
        elif i == n - 1:
            d = v_norm(v_sub(pts[-1], pts[-2]))
        else:
            d = v_norm(v_add(v_norm(v_sub(pts[i], pts[i - 1])), v_norm(v_sub(pts[i + 1], pts[i]))))
        if prev_u is None:
            up = (0.0, 1.0, 0.0) if abs(d[1]) < 0.92 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(up, d))
        else:
            u = v_sub(prev_u, v_scale(d, v_dot(prev_u, d)))
            u = v_norm(u) if v_len(u) > 1e-6 else v_norm(v_cross((0.0, 1.0, 0.0), d))
        prev_u = u
        v = v_cross(d, u)
        rad = radii[i]
        ring: List[Vec3] = []
        for k in range(sides):
            ang = (2.0 * math.pi * k) / sides
            ca, sa = math.cos(ang), math.sin(ang)
            dir_r = v_add(v_scale(u, ca), v_scale(v, sa))
            ring.append(v_add(pts[i], v_scale(dir_r, rad)))
        rings.append(ring)
    band_cols = [colors[min(i, len(colors) - 1)] for i in range(n - 1)]
    m.add_loft_rings(
        rings,
        band_cols,
        cap_start=True,
        cap_end=True,
        cap_start_color=band_cols[0],
        cap_end_color=band_cols[-1],
    )


def _add_box_oriented(
    m: MeshBuilder,
    center: Vec3,
    size: Tuple[float, float, float],
    color: ColorRGB,
    yaw: float = 0.0,
    pitch: float = 0.0,
    roll: float = 0.0,
    top_color: ColorRGB | None = None,
    bot_color: ColorRGB | None = None,
) -> None:
    """Watertight oriented box centered at `center` with dimensions (sx, sy, sz)."""
    hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
    local = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz),
        (-hx,  hy, -hz), (hx,  hy, -hz), (hx,  hy, hz), (-hx,  hy, hz),
    ]
    pts: List[Vec3] = []
    for p in local:
        q = rot_z(p, roll)
        q = rot_x(q, pitch)
        q = rot_y(q, yaw)
        pts.append(v_add(center, q))
    tc = top_color if top_color is not None else color
    bc = bot_color if bot_color is not None else color
    # Outward CCW faces
    m.add_quad(pts[0], pts[1], pts[2], pts[3], bc)  # -Y
    m.add_quad(pts[4], pts[7], pts[6], pts[5], tc)  # +Y
    m.add_quad(pts[3], pts[2], pts[6], pts[7], color)  # +Z
    m.add_quad(pts[1], pts[0], pts[4], pts[5], color)  # -Z
    m.add_quad(pts[2], pts[1], pts[5], pts[6], color)  # +X
    m.add_quad(pts[0], pts[3], pts[7], pts[4], color)  # -X


def _add_canopy_blob(
    m: MeshBuilder,
    center: Vec3,
    radii: Tuple[float, float, float],
    seed: float = 0.0,
    seg_u: int = 8,
    seg_v: int = 4,
    pal_dark: ColorRGB | None = None,
    pal_mid: ColorRGB | None = None,
    pal_hi: ColorRGB | None = None,
) -> None:
    """Watertight outward-wound faceted low-poly foliage crown puff with organic jitter."""
    c_dark = pal_dark if pal_dark is not None else FOLIAGE_PAL["dark"]
    c_mid = pal_mid if pal_mid is not None else FOLIAGE_PAL["mid"]
    c_hi = pal_hi if pal_hi is not None else FOLIAGE_PAL["light"]
    rx, ry, rz = radii
    rings: List[List[Vec3]] = []
    for iv in range(1, seg_v):
        phi = -math.pi * 0.5 + math.pi * (iv / seg_v)
        cp, sp = math.cos(phi), math.sin(phi)
        ring: List[Vec3] = []
        for iu in range(seg_u):
            th = -(2.0 * math.pi * iu) / seg_u  # CCW from +Y
            jit = 1.0 + 0.14 * _hash(iv * 17 + iu * 5.3, seed)
            x = center[0] + rx * cp * math.cos(th) * jit
            y = center[1] + ry * sp * (0.85 if sp < 0 else 1.05) * jit
            z = center[2] + rz * cp * math.sin(th) * jit
            ring.append((x, y, z))
        rings.append(ring)

    bot_pole = (center[0], center[1] - ry * 0.85, center[2])
    top_pole = (center[0], center[1] + ry * 1.05, center[2])

    # Bottom fan (outward = -Y)
    r0 = rings[0]
    for iu in range(seg_u):
        inext = (iu + 1) % seg_u
        m.add_tri(bot_pole, r0[inext], r0[iu], c_dark)

    # Middle bands (outward radial)
    for b in range(len(rings) - 1):
        ra, rb = rings[b], rings[b + 1]
        for iu in range(seg_u):
            inext = (iu + 1) % seg_u
            col = c_hi if (b == len(rings) - 2 and (iu % 2 == 0)) else (c_mid if b > 0 else c_dark)
            m.add_quad(ra[iu], ra[inext], rb[inext], rb[iu], col)

    # Top fan (outward = +Y)
    rt = rings[-1]
    for iu in range(seg_u):
        inext = (iu + 1) % seg_u
        col = c_hi if (iu % 2 == 0) else c_mid
        m.add_tri(top_pole, rt[iu], rt[inext], col)


def _add_glow_lantern(
    m: MeshBuilder,
    top_hook: Vec3,
    rope_len: float = 0.45,
    scale: float = 1.0,
) -> None:
    """Watertight glowing elven lantern hanging cleanly from `top_hook` down along -Y."""
    P = ELF_PALETTE
    # Rope down from hook
    if rope_len > 0.02:
        _add_tube(
            m,
            top_hook,
            (top_hook[0], top_hook[1] - rope_len, top_hook[2]),
            0.022 * scale,
            0.022 * scale,
            P["rope_main"],
            sides=5,
        )
    ly = top_hook[1] - rope_len
    lx, lz = top_hook[0], top_hook[2]
    # Top cap pyramid/box
    _add_box_oriented(m, (lx, ly - 0.04 * scale, lz), (0.34 * scale, 0.08 * scale, 0.34 * scale), P["wood_deep"])
    # Warm glowing amber glass core
    _add_box_oriented(
        m,
        (lx, ly - 0.24 * scale, lz),
        (0.24 * scale, 0.32 * scale, 0.24 * scale),
        P["fire_bright"],
        top_color=P["fire_core"],
        bot_color=P["fire_main"],
    )
    # 4 corner timber ribs
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            _add_box_oriented(
                m,
                (lx + sx * 0.13 * scale, ly - 0.24 * scale, lz + sz * 0.13 * scale),
                (0.045 * scale, 0.36 * scale, 0.045 * scale),
                P["wood_dark"],
            )
    # Bottom cap
    _add_box_oriented(m, (lx, ly - 0.43 * scale, lz), (0.30 * scale, 0.07 * scale, 0.30 * scale), P["wood_deep"])


# ===========================================================================
# 1 & 2) giant_bg_tree_01 / giant_bg_tree_02 — Lightweight Perimeter Giants
# ===========================================================================

def _build_giant_bg_tree(
    name: str,
    trunk_h: float,
    r_base: float,
    r_mid: float,
    r_top: float,
    canopy_spread: float,
    seed: float,
) -> MeshBuilder:
    """Lightweight (~750 tris) towering ancient redwood for Ring 1 & Ring 2 forest perimeter.

    Exact mathematical trunk profile so elven wrap balconies & houses dock with 0.00 m gap.
    Grounded cleanly at Y = 0.0 with 6 flaring buttress roots and broad tiered foliage.
    """
    m = MeshBuilder(name)
    segs = 10
    levels = [
        (0.00, r_base),
        (0.10, _lerp(r_base, r_mid, 0.65)),
        (0.32, r_mid),
        (0.55, _lerp(r_mid, r_top, 0.32)),
        (0.78, _lerp(r_mid, r_top, 0.72)),
        (1.00, r_top),
    ]
    rings: List[List[Vec3]] = []
    for li, (tf, rad) in enumerate(levels):
        y = tf * trunk_h
        # Gentle organic sway high up, strictly centered in lower 60% so balconies align cleanly
        sway_x = 0.0 if tf < 0.60 else 0.45 * (tf - 0.60) * _hash(li, seed + 1.0)
        sway_z = 0.0 if tf < 0.60 else 0.45 * (tf - 0.60) * _hash(li, seed + 2.0)
        ring: List[Vec3] = []
        for j in range(segs):
            ang = -(2.0 * math.pi * j) / segs
            rib = 1.0 + (0.06 if j % 2 == 0 else -0.05)
            ring.append((sway_x + rad * rib * math.cos(ang), y, sway_z + rad * rib * math.sin(ang)))
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(len(rings) - 1):
        row: List[ColorRGB] = []
        for j in range(segs):
            if b == 0 and (j % 3 == 0):
                row.append(TREE_PALETTE["moss_dark"])
            elif j % 2 == 0:
                row.append(TREE_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else TREE_PALETTE["bark_mid"])
            else:
                row.append(TREE_PALETTE["bark_dark"] if (b + j) % 2 == 0 else TREE_PALETTE["bark_deep"])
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

    # 6 thick buttress roots grounded solidly at Y = 0.0 (continuous watertight polyline tubes!)
    for k in range(6):
        ang = (2.0 * math.pi * k) / 6.0 + 0.14 * _hash(k, seed)
        ca, sa = math.cos(ang), math.sin(ang)
        reach = r_base + 1.85 + 0.35 * abs(_hash(k, seed + 4.0))
        p_in = (ca * (r_base * 0.55), 2.1, sa * (r_base * 0.55))
        p_mid = (ca * (r_base * 1.15), 0.72, sa * (r_base * 1.15))
        p_out = (ca * reach, 0.16, sa * reach)
        _add_polyline_tube(
            m,
            [p_in, p_mid, p_out],
            [0.58, 0.44, 0.16],
            [TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_deep"]],
            sides=5,
        )

    # 5 sweeping upper boughs branching cleanly from trunk into broad tiered canopy
    top_y = trunk_h
    n_boughs = 5
    for k in range(n_boughs):
        ang = (2.0 * math.pi * k) / n_boughs + 0.35 * seed
        ca, sa = math.cos(ang), math.sin(ang)
        b_y0 = top_y * _lerp(0.76, 0.88, (k % 3) / 2.0)
        b_len = canopy_spread * _lerp(0.55, 0.78, (k % 2))
        b_y1 = top_y + _lerp(-1.2, 1.4, (k % 3) / 2.0)
        _add_tube(
            m,
            (ca * (r_top * 0.5), b_y0, sa * (r_top * 0.5)),
            (ca * b_len, b_y1, sa * b_len),
            0.52,
            0.24,
            TREE_PALETTE["bark_mid"],
            sides=5,
        )
        # Canopy puff seated cleanly at branch tip
        _add_canopy_blob(
            m,
            center=(ca * (b_len * 0.95), b_y1 + 1.2, sa * (b_len * 0.95)),
            radii=(canopy_spread * 0.52, 2.35, canopy_spread * 0.50),
            seed=seed * 10.0 + k * 3.1,
            seg_u=7,
            seg_v=4,
        )

    # Grand central crown dome on top of trunk
    _add_canopy_blob(
        m,
        center=(0.0, top_y + 2.2, 0.0),
        radii=(canopy_spread * 0.65, 2.85, canopy_spread * 0.65),
        seed=seed * 10.0 + 99.0,
        seg_u=8,
        seg_v=4,
    )

    m.ground_to_zero(center_xz=False)
    return m


def make_giant_bg_tree_01() -> MeshBuilder:
    return _build_giant_bg_tree("GiantBgTree01", trunk_h=20.0, r_base=2.10, r_mid=1.50, r_top=1.18, canopy_spread=6.2, seed=1.3)


def make_giant_bg_tree_02() -> MeshBuilder:
    return _build_giant_bg_tree("GiantBgTree02", trunk_h=24.0, r_base=2.30, r_mid=1.62, r_top=1.24, canopy_spread=7.2, seed=4.7)


# ===========================================================================
# 3) forest_backdrop_wall — Ultra-Light Horizon Forest Silhouette Arc (32×28m)
# ===========================================================================

def make_forest_backdrop_wall() -> MeshBuilder:
    """Curved 32 m wide × 28 m tall deep-forest horizon backdrop (~480 tris).

    12 segments placed around R=58 m close the 360° horizon completely so the player
    sees an endless misty ancient redwood forest from every angle at minimal GPU cost!
    """
    m = MeshBuilder("ForestBackdropWall")
    arc_w = 32.0
    curve_depth = 3.2  # Slight concave curve facing -Z toward clearing center

    # 9 tall dark-bark deep-forest trunks along the arc, all grounded solidly at Y = 0
    n_trunks = 9
    for k in range(n_trunks):
        u = (k / (n_trunks - 1)) * 2.0 - 1.0  # -1 .. +1
        tx = u * (arc_w * 0.47) + 0.55 * _hash(k, 2.1)
        tz = -(1.0 - u * u) * curve_depth + 1.3 * _hash(k, 5.3)
        th = 22.0 + 6.0 * (0.5 + 0.5 * _hash(k, 8.7))
        rb = 1.30 + 0.48 * (0.5 + 0.5 * _hash(k, 3.4))
        rt = rb * 0.64
        col = FOLIAGE_PAL["mist_bark_hi"] if k % 2 == 0 else FOLIAGE_PAL["mist_bark"]
        _add_tube(m, (tx, 0.0, tz), (tx + 0.3 * _hash(k, 9.1), th, tz), rb, rt, col, sides=6)

        # Continuous dense misty upper canopy puffs bridging across the entire top
        _add_canopy_blob(
            m,
            center=(tx, th + 0.5, tz),
            radii=(4.9, 3.8, 4.1),
            seed=30.0 + k * 4.3,
            seg_u=6,
            seg_v=3,
            pal_dark=FOLIAGE_PAL["mist_canopy_dark"],
            pal_mid=FOLIAGE_PAL["mist_canopy_mid"],
            pal_hi=FOLIAGE_PAL["mist_canopy_hi"],
        )

    # Mid-tier misty deep-woods canopy curtain (Y = 6..15 m) so no bare sky stripe leaks at horizon!
    for k in range(6):
        u = ((k + 0.5) / 6.0) * 2.0 - 1.0
        mx = u * (arc_w * 0.46)
        mz = -(1.0 - u * u) * curve_depth + 1.4
        my = 9.5 + 2.4 * _hash(k, 11.3)
        _add_canopy_blob(
            m,
            center=(mx, my, mz),
            radii=(4.8, 4.8, 3.2),
            seed=55.0 + k * 3.7,
            seg_u=6,
            seg_v=3,
            pal_dark=FOLIAGE_PAL["deep"],
            pal_mid=FOLIAGE_PAL["mist_canopy_dark"],
            pal_hi=FOLIAGE_PAL["mist_canopy_mid"],
        )

    # Low misty undergrowth bushes along Y = 0..5.5 m so the horizon floor never looks flat
    for k in range(7):
        u = ((k + 0.5) / 7.0) * 2.0 - 1.0
        bx = u * (arc_w * 0.48)
        bz = -(1.0 - u * u) * curve_depth - 0.8
        _add_canopy_blob(
            m,
            center=(bx, 2.2, bz),
            radii=(4.3, 3.0, 2.8),
            seed=70.0 + k * 2.9,
            seg_u=6,
            seg_v=3,
            pal_dark=FOLIAGE_PAL["deep"],
            pal_mid=FOLIAGE_PAL["mist_canopy_dark"],
            pal_hi=FOLIAGE_PAL["mist_canopy_mid"],
        )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 4) elf_wrap_balcony — 360° Octagonal/Ring Balcony Wrapping Around Trunk
# ===========================================================================

def make_elf_wrap_balcony() -> MeshBuilder:
    """Full 360° wooden ring terrace hugging around a giant trunk!

    Origin Y = 0.0 is exact walking deck top surface.
    inner_r = 1.25 m embeds cleanly inside any giant trunk (R = 1.50..2.10 m -> ZERO gap!).
    outer_r = 3.25 m gives a generous elven walkway with carved railings, 12 heavy knee-braces
    bolted inward into the trunk bark, and 4 glowing corner post lanterns!
    """
    m = MeshBuilder("ElfWrapBalcony")
    P = ELF_PALETTE
    n_seg = 12
    r_in = 1.25
    r_out = 3.25
    deck_h = 0.22

    # 1) 12-sided thick wooden ring deck (watertight outward-wound annular prism)
    for k in range(n_seg):
        a0 = -(2.0 * math.pi * k) / n_seg
        a1 = -(2.0 * math.pi * (k + 1)) / n_seg
        ca0, sa0 = math.cos(a0), math.sin(a0)
        ca1, sa1 = math.cos(a1), math.sin(a1)
        p_in_t0, p_in_t1 = (r_in * ca0, 0.0, r_in * sa0), (r_in * ca1, 0.0, r_in * sa1)
        p_ou_t0, p_ou_t1 = (r_out * ca0, 0.0, r_out * sa0), (r_out * ca1, 0.0, r_out * sa1)
        p_in_b0, p_in_b1 = (r_in * ca0, -deck_h, r_in * sa0), (r_in * ca1, -deck_h, r_in * sa1)
        p_ou_b0, p_ou_b1 = (r_out * ca0, -deck_h, r_out * sa0), (r_out * ca1, -deck_h, r_out * sa1)

        col_top = P["wood_gold"] if k % 2 == 0 else P["wood_gold_mid"]
        # Outward CCW faces: Top (+Y), Bottom (-Y), Outer (+R), Inner (-R)
        m.add_quad(p_in_t0, p_ou_t0, p_ou_t1, p_in_t1, col_top)
        m.add_quad(p_ou_b0, p_in_b0, p_in_b1, p_ou_b1, P["wood_deep"])
        m.add_quad(p_ou_b0, p_ou_b1, p_ou_t1, p_ou_t0, P["wood_warm"])
        m.add_quad(p_in_b1, p_in_b0, p_in_t0, p_in_t1, P["wood_deep"])

        # Heavy angled knee-brace bolted deep into trunk!
        _add_tube(
            m,
            (ca0 * (r_out - 0.18), -deck_h * 0.8, sa0 * (r_out - 0.18)),
            (ca0 * 1.00, -1.65, sa0 * 1.00),
            0.11,
            0.12,
            P["wood_dark"],
            sides=5,
        )

        # Outer carved railing post
        r_post = r_out - 0.12
        px, pz = r_post * ca0, r_post * sa0
        post_h = 1.05 if (k % 3 != 0) else 1.45
        _add_tube(m, (px, -0.05, pz), (px, post_h, pz), 0.075, 0.065, P["pale_main"], sides=6)

        # 4 glowing amber post-lanterns perched cleanly on every 3rd taller post!
        if k % 3 == 0:
            _add_box_oriented(m, (px, post_h + 0.16, pz), (0.22, 0.28, 0.22), P["fire_bright"], top_color=P["fire_core"])
            _add_box_oriented(m, (px, post_h + 0.33, pz), (0.30, 0.08, 0.30), P["wood_deep"])

    # Continuous polyline handrail & mid-rope from post 1 around to post 12 (leaving 1 open gate at k=0!)
    r_post = r_out - 0.12
    hi_pts = [(r_post * math.cos(-(2.0 * math.pi * k) / n_seg), 0.96, r_post * math.sin(-(2.0 * math.pi * k) / n_seg)) for k in range(1, n_seg + 1)]
    mid_pts = [(p[0], 0.50, p[2]) for p in hi_pts]
    _add_polyline_tube(m, hi_pts, [0.055] * len(hi_pts), [P["wood_gold_light"]], sides=5)
    _add_polyline_tube(m, mid_pts, [0.040] * len(mid_pts), [P["rope_main"]], sides=5)

    return m


# ===========================================================================
# 5) elf_house_tree — Cozy Curved-Roof Elven Treehouse (rests on deck Y = 0)
# ===========================================================================

def make_elf_house_tree() -> MeshBuilder:
    """Charming elven wooden treehouse with glowing amber windows & curved sage-green leaf roof.

    Base sits cleanly at Y = 0.0 (so it rests solidly on elf_wrap_balcony or a platform),
    facing +Z with arched doorway, 3 glowing windows, curved overhanging roof, and porch lantern.
    """
    m = MeshBuilder("ElfHouseTree")
    P = ELF_PALETTE

    _add_box_oriented(m, (0.0, 0.09, 0.0), (2.75, 0.18, 2.55), P["wood_dark"], top_color=P["wood_gold"])

    # Tapered cozy octagonal timber cabin walls (CCW from +Y!)
    wall_rings: List[List[Vec3]] = []
    for y, sx, sz in ((0.18, 1.15, 1.05), (1.20, 1.22, 1.12), (2.25, 1.32, 1.20)):
        ring: List[Vec3] = []
        for k in range(8):
            ang = -(2.0 * math.pi * k) / 8.0 + math.pi / 8.0
            ring.append((sx * math.cos(ang), y, sz * math.sin(ang)))
        wall_rings.append(ring)

    wall_cols = [
        [P["wood_gold"] if k % 2 == 0 else P["wood_warm"] for k in range(8)],
        [P["wood_gold_light"] if k % 2 == 0 else P["wood_gold_mid"] for k in range(8)],
    ]
    m.add_loft_rings(
        wall_rings,
        [P["wood_gold"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["wood_deep"],
        cap_end_color=P["wood_dark"],
        per_segment_colors=wall_cols,
    )

    for k in range(8):
        ang = -(2.0 * math.pi * k) / 8.0 + math.pi / 8.0
        _add_tube(
            m,
            (1.16 * math.cos(ang), 0.16, 1.06 * math.sin(ang)),
            (1.33 * math.cos(ang), 2.30, 1.21 * math.sin(ang)),
            0.075,
            0.065,
            P["pale_main"],
            sides=5,
        )

    # Arched front doorway (+Z)
    _add_box_oriented(m, (0.0, 0.88, 1.10), (0.86, 1.38, 0.14), P["pale_main"])
    _add_box_oriented(m, (0.0, 0.85, 1.14), (0.68, 1.24, 0.10), P["wood_deep"])
    _add_box_oriented(m, (0.0, 1.12, 1.18), (0.30, 0.34, 0.06), P["fire_bright"], top_color=P["fire_core"])

    # Glowing amber windows on left (-X) and right (+X)
    for sx in (-1.0, 1.0):
        _add_box_oriented(m, (sx * 1.17, 1.28, 0.0), (0.14, 0.68, 0.62), P["pale_main"])
        _add_box_oriented(m, (sx * 1.22, 1.28, 0.0), (0.08, 0.52, 0.46), P["fire_bright"], top_color=P["fire_core"])
        _add_box_oriented(m, (sx * 1.26, 1.28, 0.0), (0.04, 0.54, 0.05), P["wood_dark"])
        _add_box_oriented(m, (sx * 1.26, 1.28, 0.0), (0.04, 0.05, 0.48), P["wood_dark"])

    # Sweeping curved sage-green leaf-shingle roof (CCW from +Y!)
    roof_levels = [
        (2.12, 1.88, 1.75),
        (2.55, 1.48, 1.38),
        (3.15, 0.92, 0.86),
        (3.75, 0.36, 0.34),
        (4.15, 0.06, 0.06),
    ]
    r_rings: List[List[Vec3]] = []
    for y, rx, rz in roof_levels:
        ring = []
        for k in range(8):
            ang = -(2.0 * math.pi * k) / 8.0 + math.pi / 8.0
            ring.append((rx * math.cos(ang), y, rz * math.sin(ang)))
        r_rings.append(ring)

    r_cols = [
        [P["green_deep"] if k % 2 == 0 else P["green_dark"] for k in range(8)],
        [P["green_dark"] if k % 2 == 0 else P["green_main"] for k in range(8)],
        [P["green_main"] if k % 2 == 0 else P["green_light"] for k in range(8)],
        [P["green_light"] if k % 2 == 0 else P["pale_main"] for k in range(8)],
    ]
    m.add_loft_rings(
        r_rings,
        [P["green_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=P["wood_deep"],
        cap_end_color=P["pale_bright"],
        per_segment_colors=r_cols,
    )
    _add_tube(m, (0.0, 4.10, 0.0), (0.0, 4.55, 0.0), 0.07, 0.015, P["fire_main"], sides=6)
    _add_glow_lantern(m, top_hook=(0.0, 2.15, 1.48), rope_len=0.22, scale=0.68)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 6) elf_watchtower_pod — Open 6-Pillared Elven Gazebo Pavilion (Y = 0 base)
# ===========================================================================

def make_elf_watchtower_pod() -> MeshBuilder:
    """Graceful 6-pillared open elven lookout gazebo with glowing crystal chandelier inside."""
    m = MeshBuilder("ElfWatchtowerPod")
    P = ELF_PALETTE
    n_p = 6
    r_p = 1.38

    base_rings = []
    for y in (0.0, 0.16):
        base_rings.append([(1.55 * math.cos(-2 * math.pi * k / n_p), y, 1.55 * math.sin(-2 * math.pi * k / n_p)) for k in range(n_p)])
    m.add_loft_rings(base_rings, [P["wood_warm"]], cap_start=True, cap_end=True, cap_start_color=P["wood_deep"], cap_end_color=P["wood_gold"])

    for k in range(n_p):
        a0 = -(2.0 * math.pi * k) / n_p
        a1 = -(2.0 * math.pi * (k + 1)) / n_p
        p0 = (r_p * math.cos(a0), 0.14, r_p * math.sin(a0))
        p1 = (r_p * math.cos(a0), 2.55, r_p * math.sin(a0))
        _add_tube(m, p0, p1, 0.08, 0.065, P["pale_main"], sides=6)
        if k not in (0, 3):
            q0 = (r_p * math.cos(a1), 0.88, r_p * math.sin(a1))
            _add_tube(m, (p0[0], 0.88, p0[2]), q0, 0.045, 0.045, P["wood_gold_light"], sides=5)

    roof_specs = [(2.45, 1.92), (2.90, 1.42), (3.55, 0.82), (4.20, 0.30), (4.65, 0.05)]
    rr = []
    for y, rad in roof_specs:
        rr.append([(rad * math.cos(-2 * math.pi * k / n_p), y, rad * math.sin(-2 * math.pi * k / n_p)) for k in range(n_p)])
    rc = [
        [P["green_deep"] if k % 2 == 0 else P["green_dark"] for k in range(n_p)],
        [P["green_dark"] if k % 2 == 0 else P["green_main"] for k in range(n_p)],
        [P["green_main"] if k % 2 == 0 else P["green_light"] for k in range(n_p)],
        [P["pale_main"] for _ in range(n_p)],
    ]
    m.add_loft_rings(rr, [P["green_main"]], cap_start=True, cap_end=True, cap_start_color=P["wood_dark"], cap_end_color=P["fire_bright"], per_segment_colors=rc)

    _add_glow_lantern(m, top_hook=(0.0, 2.52, 0.0), rope_len=0.42, scale=1.05)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 7) elf_rope_bridge — 14.0 m Catenary Suspension Bridge Between Balconies
# ===========================================================================

def make_elf_rope_bridge() -> MeshBuilder:
    """14.0 m elven suspension bridge along Z (z = -7.0 .. +7.0 m), both ends flush at Y = 0.0!"""
    m = MeshBuilder("ElfRopeBridge")
    P = ELF_PALETTE
    span = 14.0
    half = span * 0.5
    width = 1.45
    hw = width * 0.5
    sag = 0.68

    def sag_y(z: float) -> float:
        u = z / half
        return -sag * (1.0 - u * u)

    n_planks = 24
    for i in range(n_planks):
        t = (i + 0.5) / n_planks
        z = -half + t * span
        y = sag_y(z)
        dy_dz = (2.0 * sag * z) / (half * half)
        pitch = -math.atan(dy_dz)
        col = P["wood_gold"] if i % 2 == 0 else P["wood_warm"]
        _add_box_oriented(m, (0.0, y - 0.05, z), (width, 0.09, 0.44), col, pitch=pitch)

    n_posts = 7
    post_zs = [-half + (k / (n_posts - 1)) * span for k in range(n_posts)]
    for sx in (-1.0, 1.0):
        px = sx * (hw + 0.04)
        carry_pts: List[Vec3] = []
        hi_pts: List[Vec3] = []
        mid_pts: List[Vec3] = []
        for k, pz in enumerate(post_zs):
            py = sag_y(pz)
            ph = 1.65 if k in (0, n_posts - 1) else 1.02
            _add_tube(m, (px, py - 0.14, pz), (px, py + ph, pz), 0.065, 0.055, P["wood_dark"], sides=5)
            carry_pts.append((sx * (hw - 0.14), py - 0.11, pz))
            hi_pts.append((px, py + 0.96, pz))
            mid_pts.append((px, py + 0.48, pz))
        _add_polyline_tube(m, carry_pts, [0.045] * n_posts, [P["rope_dark"]], sides=5)
        _add_polyline_tube(m, hi_pts, [0.045] * n_posts, [P["rope_light"]], sides=5)
        _add_polyline_tube(m, mid_pts, [0.032] * n_posts, [P["rope_main"]], sides=5)

    for end_z in (-half, +half):
        _add_tube(m, (-(hw + 0.04), 1.62, end_z), (hw + 0.04, 1.62, end_z), 0.065, 0.065, P["pale_main"], sides=5)
        _add_glow_lantern(m, top_hook=(0.0, 1.62, end_z), rope_len=0.18, scale=0.72)

    return m


# ===========================================================================
# 8) elf_lantern_bracket — Carved Wall Bracket Bolted Into Bark + Lantern
# ===========================================================================

def make_elf_lantern_bracket() -> MeshBuilder:
    """Carved wooden bracket bolted directly into a tree trunk at Z = 0, extending along +Z."""
    m = MeshBuilder("ElfLanternBracket")
    P = ELF_PALETTE
    _add_box_oriented(m, (0.0, 0.0, -0.08), (0.26, 0.92, 0.28), P["wood_dark"], top_color=P["pale_main"])
    _add_tube(m, (0.0, 0.34, -0.10), (0.0, 0.34, 1.05), 0.075, 0.055, P["wood_gold"], sides=6)
    _add_tube(m, (0.0, -0.34, -0.02), (0.0, 0.32, 0.72), 0.060, 0.052, P["wood_warm"], sides=5)
    _add_box_oriented(m, (0.0, 0.34, 1.08), (0.12, 0.12, 0.12), P["pale_bright"])
    _add_glow_lantern(m, top_hook=(0.0, 0.30, 0.94), rope_len=0.38, scale=0.95)
    return m


# ===========================================================================
# 9) elf_spiral_stair — Ground-to-Balcony Spiral Stair Wrapping Around Trunk
# ===========================================================================

def make_elf_spiral_stair() -> MeshBuilder:
    """32-step wooden spiral staircase climbing from ground Y = 0.0 up to balcony Y = 12.0 m!"""
    m = MeshBuilder("ElfSpiralStair")
    P = ELF_PALETTE
    n_steps = 32
    total_h = 12.0
    total_ang = 1.5 * math.pi
    r_in = 1.25
    r_out = 2.75
    r_rail = r_out - 0.10

    rail_pts: List[Vec3] = []
    mid_pts: List[Vec3] = []
    for i in range(n_steps):
        t = i / (n_steps - 1)
        y = 0.18 + t * (total_h - 0.18)
        ang = t * total_ang
        ca, sa = math.cos(ang), math.sin(ang)
        mid_r = 0.5 * (r_in + r_out)
        sx, sz = mid_r * ca, mid_r * sa
        col = P["wood_gold"] if i % 2 == 0 else P["wood_warm"]
        _add_box_oriented(
            m,
            center=(sx, y, sz),
            size=(r_out - r_in, 0.14, 0.56),
            color=col,
            yaw=-ang,
            top_color=P["wood_gold_light"],
            bot_color=P["wood_deep"],
        )
        rx, rz = r_rail * ca, r_rail * sa
        rail_pts.append((rx, y + 0.98, rz))
        mid_pts.append((rx, y + 0.52, rz))
        if i % 3 == 0 or i == n_steps - 1:
            _add_tube(m, (rx, y - 0.04, rz), (rx, y + 1.02, rz), 0.055, 0.048, P["pale_main"], sides=5)
        if i % 4 == 0 and i > 0:
            _add_tube(m, (rx, y - 0.08, rz), (1.05 * ca, y - 1.15, 1.05 * sa), 0.065, 0.070, P["wood_dark"], sides=5)

    _add_polyline_tube(m, rail_pts, [0.048] * len(rail_pts), [P["wood_gold_light"]], sides=5)
    _add_polyline_tube(m, mid_pts, [0.032] * len(mid_pts), [P["rope_main"]], sides=5)

    _add_box_oriented(m, (0.5 * (r_in + r_out), 0.09, -0.35), (1.55, 0.18, 0.85), FOLIAGE_PAL["stone_main"], top_color=FOLIAGE_PAL["stone_hi"])

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 10) elf_arch_gate — Carved Forest Trailhead Archway Grounded at Y = 0
# ===========================================================================

def make_elf_arch_gate() -> MeshBuilder:
    """4.8 m wide × 5.2 m tall curved elven living-wood archway with hanging lanterns."""
    m = MeshBuilder("ElfArchGate")
    P = ELF_PALETTE
    half_w = 2.15

    for sx in (-1.0, 1.0):
        _add_box_oriented(
            m,
            (sx * half_w, 0.275, 0.0),
            (0.92, 0.55, 0.92),
            FOLIAGE_PAL["stone_main"],
            top_color=FOLIAGE_PAL["stone_hi"],
            bot_color=FOLIAGE_PAL["stone_dark"],
        )
        pts = [
            (sx * half_w, 0.48, 0.0),
            (sx * (half_w + 0.10), 1.75, 0.0),
            (sx * (half_w - 0.15), 3.05, 0.0),
            (sx * 1.15, 4.18, 0.0),
            (sx * 0.04, 4.95, 0.0),
        ]
        rads = [0.34, 0.30, 0.26, 0.22, 0.18]
        _add_polyline_tube(m, pts, rads, [P["wood_gold"], P["wood_warm"], P["wood_gold"], P["wood_warm"]], sides=6)

        _add_tube(m, (sx * (half_w - 0.36), 2.95, 0.0), (sx * 0.04, 4.52, 0.0), 0.08, 0.07, P["pale_main"], sides=5)
        _add_glow_lantern(m, top_hook=(sx * 1.25, 3.85, 0.0), rope_len=0.45, scale=0.88)

        _add_canopy_blob(
            m,
            center=(sx * (half_w - 0.05), 3.35, 0.0),
            radii=(0.55, 0.45, 0.48),
            seed=12.0 + sx * 3.0,
            seg_u=6,
            seg_v=3,
            pal_dark=P["green_deep"],
            pal_mid=P["green_main"],
            pal_hi=P["green_light"],
        )

    _add_box_oriented(m, (0.0, 5.10, 0.0), (0.36, 0.56, 0.24), P["pale_bright"], top_color=P["fire_core"])
    _add_canopy_blob(
        m,
        center=(0.0, 4.82, 0.0),
        radii=(0.72, 0.36, 0.44),
        seed=99.0,
        seg_u=6,
        seg_v=3,
        pal_dark=P["green_dark"],
        pal_mid=P["green_main"],
        pal_hi=P["green_light"],
    )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# Validation & Export Runner
# ===========================================================================

def validate_mesh(name: str, m: MeshBuilder) -> Tuple[bool, str]:
    tris = m.triangle_count
    pos = m.positions
    idx = m.indices
    edges: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)
    signed_vol = 0.0
    for t in range(tris):
        v0, v1, v2 = pos[idx[3 * t]], pos[idx[3 * t + 1]], pos[idx[3 * t + 2]]
        signed_vol += v_dot(v0, v_cross(v1, v2)) / 6.0
        k0 = (round(v0[0] * 1e4), round(v0[1] * 1e4), round(v0[2] * 1e4))
        k1 = (round(v1[0] * 1e4), round(v1[1] * 1e4), round(v1[2] * 1e4))
        k2 = (round(v2[0] * 1e4), round(v2[1] * 1e4), round(v2[2] * 1e4))
        for a, b in ((k0, k1), (k1, k2), (k2, k0)):
            ek = (a, b) if a < b else (b, a)
            edges[ek] += 1
    open_edges = sum(1 for c in edges.values() if c != 2)
    bmin, bmax = m.bounds()
    dims = m.dimensions()
    ok = tris > 0 and open_edges == 0 and signed_vol > 0.0
    status = "OK" if ok else "FAIL"
    line = (
        f"{name:<22} tris={tris:>4} vol={signed_vol:>8.2f} open={open_edges} "
        f"dims={dims[0]:5.2f}×{dims[1]:5.2f}×{dims[2]:5.2f}m  minY={bmin[1]:+6.2f}  {status}"
    )
    return ok, line


GENERATORS: List[Tuple[str, Path, Callable[[], MeshBuilder]]] = [
    ("giant_bg_tree_01",     OUT_TREE / "giant_bg_tree_01.glb",     make_giant_bg_tree_01),
    ("giant_bg_tree_02",     OUT_TREE / "giant_bg_tree_02.glb",     make_giant_bg_tree_02),
    ("forest_backdrop_wall", OUT_TREE / "forest_backdrop_wall.glb", make_forest_backdrop_wall),
    ("elf_wrap_balcony",     OUT_ELF / "elf_wrap_balcony.glb",      make_elf_wrap_balcony),
    ("elf_house_tree",       OUT_ELF / "elf_house_tree.glb",        make_elf_house_tree),
    ("elf_watchtower_pod",   OUT_ELF / "elf_watchtower_pod.glb",    make_elf_watchtower_pod),
    ("elf_rope_bridge",      OUT_ELF / "elf_rope_bridge.glb",       make_elf_rope_bridge),
    ("elf_lantern_bracket",  OUT_ELF / "elf_lantern_bracket.glb",   make_elf_lantern_bracket),
    ("elf_spiral_stair",     OUT_ELF / "elf_spiral_stair.glb",      make_elf_spiral_stair),
    ("elf_arch_gate",        OUT_ELF / "elf_arch_gate.glb",         make_elf_arch_gate),
]


def main() -> int:
    all_ok = True
    for name, out_path, fn in GENERATORS:
        m = fn()
        ok, report = validate_mesh(name, m)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        glb = m.to_glb_bytes()
        out_path.write_bytes(glb)
        print(f"{report}  ({len(glb)/1024:5.1f} KB)")
        if not ok:
            all_ok = False
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
