#!/usr/bin/env python3
"""Procedural generator for 6 living-forest & elven-clearing detail models (watertight GLBs).

Generates:
  props/elf/elf_lamp_post.glb          — Эльфийский фонарный столб на тропе (3.3 м, каменное основание + фонарь)
  props/elf/elf_signpost.glb           — Эльфийский указатель дорог (2.4 м, 3 таблички + направляющий фонарь)
  props/elf/firefly_jar_post.glb       — Столбик с банкой светлячков (1.4 м, светящаяся колба на коряжке)
  props/nature/glow_crystal_cluster.glb — Светящиеся лесные кристаллы (1.5 м, бирюзово-изумрудные кристаллы в камне)
  props/nature/forest_pond_lily.glb    — Лесной прудик с кувшинками (4.2×3.6 м, камни, листья, розовый лотос, камыш)
  props/nature/mossy_stone_bench.glb   — Мшистая скамья-бревно (2.1 м, бревно на каменных опорах со мхом и грибами)

All models are strictly watertight (0 open edges), flat-shaded, COLOR_0 vertex colors only,
positive signed volume, grounded cleanly at Y = 0.0.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Callable, Dict, List, Tuple

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from make_elf import ELF_PALETTE  # noqa: E402
from make_elf_forest import (  # noqa: E402
    FOLIAGE_PAL,
    _add_box_oriented,
    _add_canopy_blob,
    _add_glow_lantern,
    _add_polyline_tube,
    _add_tube,
    _hash,
    validate_mesh,
)
from make_prop import ColorRGB, MeshBuilder, Vec3, hex_to_linear  # noqa: E402
from make_tree import TREE_PALETTE  # noqa: E402

REPO_ROOT = _TOOLS_DIR.parent
OUT_ELF = REPO_ROOT / "props" / "elf"
OUT_NATURE = REPO_ROOT / "props" / "nature"
OUT_SHOP = REPO_ROOT / "props" / "shop"
OUT_CAMP = REPO_ROOT / "props" / "camp"

DETAIL_PAL: Dict[str, ColorRGB] = {
    "crystal_deep": hex_to_linear("#1FA89A"),
    "crystal_main": hex_to_linear("#4BEAD6"),
    "crystal_bright": hex_to_linear("#96FFF0"),
    "water_deep": hex_to_linear("#1D4E63"),
    "water_mid": hex_to_linear("#296D86"),
    "water_hi": hex_to_linear("#3E92AC"),
    "lily_dark": hex_to_linear("#2D6B32"),
    "lily_light": hex_to_linear("#438C45"),
    "lotus_pink": hex_to_linear("#F288B4"),
    "lotus_hi": hex_to_linear("#FFC4DE"),
    "reed_stem": hex_to_linear("#4F7835"),
    "reed_head": hex_to_linear("#5B3A24"),
    "moss_hi": hex_to_linear("#5B8E3B"),
    "moss_mid": hex_to_linear("#3F6D2B"),
    "shroom_cap": hex_to_linear("#D65A3E"),
    "shroom_stem": hex_to_linear("#EADCC2"),
    "acorn_gold_hi": hex_to_linear("#FFE68A"),
    "acorn_gold": hex_to_linear("#F2BE42"),
    "acorn_cap": hex_to_linear("#6E4627"),
    "sack_main": hex_to_linear("#D4BC90"),
    "sack_shade": hex_to_linear("#B3986A"),
    "iron_hi": hex_to_linear("#B8C4CC"),
    "iron_dark": hex_to_linear("#66737D"),
    "wheel_wood": hex_to_linear("#784E2C"),
    "wheel_rim": hex_to_linear("#474E54"),
    "rope_main": hex_to_linear("#C9A66B"),
    "rope_dark": hex_to_linear("#967442"),
    "warn_amber": hex_to_linear("#F2A830"),
    "warn_red": hex_to_linear("#C94A32"),
}


def _add_crystal_prism(
    m: MeshBuilder,
    base: Vec3,
    tip_dir: Vec3,
    length: float,
    radius: float,
    sides: int = 5,
) -> None:
    """Watertight glowing faceted crystal spire rising from `base` along `tip_dir`."""
    ln = math.sqrt(tip_dir[0] ** 2 + tip_dir[1] ** 2 + tip_dir[2] ** 2) or 1.0
    d = (tip_dir[0] / ln, tip_dir[1] / ln, tip_dir[2] / ln)
    up = (0.0, 1.0, 0.0) if abs(d[1]) < 0.92 else (1.0, 0.0, 0.0)
    ux = up[1] * d[2] - up[2] * d[1]
    uy = up[2] * d[0] - up[0] * d[2]
    uz = up[0] * d[1] - up[1] * d[0]
    ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    u = (ux / ul, uy / ul, uz / ul)
    v = (d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0])

    def ring_at(dist: float, rad: float) -> List[Vec3]:
        out: List[Vec3] = []
        for k in range(sides):
            ang = (2.0 * math.pi * k) / sides
            ca, sa = math.cos(ang), math.sin(ang)
            rx = u[0] * ca + v[0] * sa
            ry = u[1] * ca + v[1] * sa
            rz = u[2] * ca + v[2] * sa
            out.append((base[0] + d[0] * dist + rx * rad, base[1] + d[1] * dist + ry * rad, base[2] + d[2] * dist + rz * rad))
        return out

    r0 = ring_at(0.0, radius)
    r1 = ring_at(length * 0.72, radius * 0.78)
    r2 = ring_at(length, radius * 0.04)
    m.add_loft_rings(
        [r0, r1, r2],
        [DETAIL_PAL["crystal_main"], DETAIL_PAL["crystal_bright"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=DETAIL_PAL["crystal_deep"],
        cap_end_color=DETAIL_PAL["crystal_bright"],
    )


# ===========================================================================
# 1) elf_lamp_post — Grounded Curved Elven Trail Lantern Post (3.3 m)
# ===========================================================================

def make_elf_lamp_post() -> MeshBuilder:
    """Graceful curved living-wood lantern post grounded on carved stone plinth at Y = 0."""
    m = MeshBuilder("ElfLampPost")
    P = ELF_PALETTE

    # Octagonal stone base plinth + mossy collar
    _add_tube(m, (0.0, 0.0, 0.0), (0.0, 0.36, 0.0), 0.42, 0.34, FOLIAGE_PAL["stone_main"], sides=8, cap_color=FOLIAGE_PAL["stone_hi"])
    _add_tube(m, (0.0, 0.34, 0.0), (0.0, 0.52, 0.0), 0.28, 0.22, DETAIL_PAL["moss_mid"], sides=7)

    # Graceful S-curved timber post arching forward (+Z)
    post_pts: List[Vec3] = [
        (0.0, 0.42, 0.0),
        (0.0, 1.35, -0.08),
        (0.0, 2.35, -0.04),
        (0.0, 2.95, 0.22),
        (0.0, 3.12, 0.74),
        (0.0, 2.96, 0.96),
    ]
    post_rads = [0.16, 0.13, 0.11, 0.095, 0.075, 0.055]
    _add_polyline_tube(
        m,
        post_pts,
        post_rads,
        [P["wood_dark"], P["wood_warm"], P["wood_gold"], P["wood_gold"], P["pale_main"]],
        sides=6,
    )

    # Decorative carved curl brace under arch
    _add_tube(m, (0.0, 2.25, 0.0), (0.0, 2.98, 0.58), 0.045, 0.040, P["pale_main"], sides=5)

    # Small sprout leaves near crown
    _add_canopy_blob(
        m,
        center=(0.0, 3.18, 0.18),
        radii=(0.28, 0.18, 0.28),
        seed=5.1,
        seg_u=6,
        seg_v=3,
        pal_dark=P["green_dark"],
        pal_mid=P["green_main"],
        pal_hi=P["green_light"],
    )

    # Glowing amber crystal lantern hanging cleanly from tip
    _add_glow_lantern(m, top_hook=(0.0, 2.95, 0.92), rope_len=0.28, scale=0.95)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 2) elf_signpost — Carved Wooden Trail Signpost with 3 Plaques + Lantern
# ===========================================================================

def make_elf_signpost() -> MeshBuilder:
    """Grounded carved trail signpost pointing toward Camp, Shop & Elven Village + warm lantern."""
    m = MeshBuilder("ElfSignpost")
    P = ELF_PALETTE

    # Stone footing
    _add_tube(m, (0.0, 0.0, 0.0), (0.0, 0.24, 0.0), 0.36, 0.28, FOLIAGE_PAL["stone_main"], sides=7)
    # Main timber post
    _add_tube(m, (0.0, 0.20, 0.0), (0.0, 2.38, 0.0), 0.13, 0.10, P["wood_dark"], sides=6, cap_color=P["wood_gold"])
    # Carved finial roof cap
    _add_box_oriented(m, (0.0, 2.42, 0.0), (0.34, 0.10, 0.34), P["green_main"], top_color=P["green_light"])

    # 3 wooden arrow signs at distinct heights & angles
    signs = [
        (1.88,  0.35, 1.05, 0.26, P["wood_gold"]),
        (1.52, -0.55, 0.98, 0.25, P["wood_warm"]),
        (1.18,  2.55, 0.92, 0.24, P["wood_gold_mid"]),
    ]
    for sy, syaw, slen, sh, col in signs:
        cx = math.cos(syaw) * (slen * 0.34)
        cz = -math.sin(syaw) * (slen * 0.34)
        _add_box_oriented(m, (cx, sy, cz), (slen, sh, 0.08), col, yaw=syaw, top_color=P["wood_gold_light"])
        # Pale engraved rune strip on sign
        _add_box_oriented(m, (cx, sy, cz), (slen * 0.66, 0.05, 0.10), P["pale_main"], yaw=syaw)

    # Small side arm + glowing trail guide lantern
    _add_tube(m, (0.0, 2.22, 0.0), (0.0, 2.22, 0.56), 0.045, 0.038, P["wood_gold"], sides=5)
    _add_glow_lantern(m, top_hook=(0.0, 2.20, 0.52), rope_len=0.18, scale=0.68)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 3) firefly_jar_post — Cute Low Stump Post with Glowing Firefly Jar
# ===========================================================================

def make_firefly_jar_post() -> MeshBuilder:
    """Cozy low mossy wooden stump-post holding a glowing golden firefly jar on a curved twig."""
    m = MeshBuilder("FireflyJarPost")
    P = ELF_PALETTE

    # Flared mossy stump base
    _add_tube(m, (0.0, 0.0, 0.0), (0.0, 0.95, 0.0), 0.22, 0.13, TREE_PALETTE["bark_dark"], sides=7)
    _add_canopy_blob(
        m,
        center=(-0.10, 0.18, -0.08),
        radii=(0.24, 0.14, 0.22),
        seed=2.3,
        seg_u=6,
        seg_v=3,
        pal_dark=DETAIL_PAL["moss_mid"],
        pal_mid=DETAIL_PAL["moss_hi"],
        pal_hi=P["green_light"],
    )

    # Curved branch hook reaching +Z
    hook_pts: List[Vec3] = [
        (0.0, 0.86, 0.0),
        (0.0, 1.24, 0.08),
        (0.0, 1.38, 0.34),
        (0.0, 1.28, 0.48),
    ]
    _add_polyline_tube(m, hook_pts, [0.09, 0.065, 0.050, 0.038], [TREE_PALETTE["bark_mid"], P["wood_warm"], P["wood_gold"]], sides=5)

    # Glowing firefly jar hanging from twig
    jx, jy, jz = 0.0, 0.95, 0.46
    _add_tube(m, (0.0, 1.28, 0.46), (jx, jy + 0.18, jz), 0.018, 0.018, P["rope_main"], sides=5)
    # Cork lid
    _add_tube(m, (jx, jy + 0.14, jz), (jx, jy + 0.21, jz), 0.09, 0.08, P["wood_dark"], sides=6)
    # Warm glowing jar body
    _add_tube(m, (jx, jy - 0.14, jz), (jx, jy + 0.14, jz), 0.14, 0.12, P["fire_bright"], sides=8, cap_color=P["fire_core"])

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 4) glow_crystal_cluster — Bioluminescent Forest Mana Crystals in Mossy Rock
# ===========================================================================

def make_glow_crystal_cluster() -> MeshBuilder:
    """Cluster of 6 glowing cyan-emerald forest crystals emerging from mossy stones (Y = 0)."""
    m = MeshBuilder("GlowCrystalCluster")

    # 3 mossy grounding rocks at base
    rock_specs = [
        ((0.0, 0.20, 0.0), (0.72, 0.30, 0.68), 1.1),
        ((-0.42, 0.15, 0.28), (0.46, 0.22, 0.42), 3.4),
        ((0.38, 0.14, -0.25), (0.44, 0.20, 0.46), 6.2),
    ]
    for ctr, rads, sd in rock_specs:
        _add_canopy_blob(
            m,
            center=ctr,
            radii=rads,
            seed=sd,
            seg_u=7,
            seg_v=3,
            pal_dark=FOLIAGE_PAL["stone_dark"],
            pal_mid=FOLIAGE_PAL["stone_main"],
            pal_hi=DETAIL_PAL["moss_hi"],
        )

    # 6 angled glowing crystal spires
    crystals = [
        ((0.0, 0.24, 0.0),    (0.06, 1.0, 0.04),  1.28, 0.20),
        ((-0.24, 0.20, 0.14), (-0.36, 0.92, 0.24), 0.96, 0.16),
        ((0.26, 0.20, 0.16),  (0.42, 0.88, 0.22),  0.88, 0.15),
        ((0.08, 0.22, -0.24), (0.14, 0.90, -0.40), 0.92, 0.15),
        ((-0.28, 0.18, -0.18), (-0.46, 0.82, -0.32), 0.72, 0.13),
        ((0.34, 0.16, -0.06), (0.55, 0.78, -0.10), 0.62, 0.12),
    ]
    for b, d, l, r in crystals:
        _add_crystal_prism(m, b, d, l, r, sides=5)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 5) forest_pond_lily — Scenic Grounded Forest Pond with Stones, Lilies & Reeds
# ===========================================================================

def make_forest_pond_lily() -> MeshBuilder:
    """Cozy 4.2 × 3.6 m forest spring pond ringed by mossy boulders, lily pads, lotus & reeds."""
    m = MeshBuilder("ForestPondLily")

    # Shallow oval water mirror disc (watertight 12-sided prism resting cleanly on ground)
    n_seg = 12
    rx, rz = 1.85, 1.52
    r_bot = [(rx * math.cos(-2 * math.pi * k / n_seg), 0.0, rz * math.sin(-2 * math.pi * k / n_seg)) for k in range(n_seg)]
    r_top = [(rx * 0.98 * math.cos(-2 * math.pi * k / n_seg), 0.12, rz * 0.98 * math.sin(-2 * math.pi * k / n_seg)) for k in range(n_seg)]
    m.add_loft_rings(
        [r_bot, r_top],
        [DETAIL_PAL["water_deep"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=DETAIL_PAL["water_deep"],
        cap_end_color=DETAIL_PAL["water_hi"],
    )

    # Ring of 11 organic mossy shore stones hiding the pond edge
    for k in range(11):
        ang = (2.0 * math.pi * k) / 11.0 + 0.12 * _hash(k, 2.7)
        sx = math.cos(ang) * (rx + 0.05)
        sz = math.sin(ang) * (rz + 0.05)
        sr = 0.34 + 0.16 * (0.5 + 0.5 * _hash(k, 5.1))
        sh = 0.18 + 0.12 * (0.5 + 0.5 * _hash(k, 8.3))
        _add_canopy_blob(
            m,
            center=(sx, sh * 0.65, sz),
            radii=(sr, sh, sr * 0.88),
            seed=10.0 + k * 2.1,
            seg_u=6,
            seg_v=3,
            pal_dark=FOLIAGE_PAL["stone_dark"],
            pal_mid=FOLIAGE_PAL["stone_main"],
            pal_hi=DETAIL_PAL["moss_hi"] if k % 2 == 0 else FOLIAGE_PAL["stone_hi"],
        )

    # 5 floating lily pads + 2 glowing pink lotus blossoms
    lilies = [(-0.55, 0.35, 0.34, True), (0.62, -0.28, 0.30, True), (0.15, 0.55, 0.26, False), (-0.75, -0.35, 0.24, False), (0.45, 0.38, 0.22, False)]
    for lx, lz, lr, has_flower in lilies:
        _add_tube(m, (lx, 0.11, lz), (lx, 0.15, lz), lr, lr, DETAIL_PAL["lily_dark"], sides=7, cap_color=DETAIL_PAL["lily_light"])
        if has_flower:
            _add_canopy_blob(
                m,
                center=(lx, 0.24, lz),
                radii=(0.14, 0.11, 0.14),
                seed=lx * 10 + lz,
                seg_u=6,
                seg_v=3,
                pal_dark=DETAIL_PAL["lotus_pink"],
                pal_mid=DETAIL_PAL["lotus_pink"],
                pal_hi=DETAIL_PAL["lotus_hi"],
            )

    # 2 cattail reed clumps on opposite shores
    for cx, cz in ((-1.55, -0.75), (1.48, 0.72)):
        for j in range(3):
            ox = cx + (j - 1) * 0.14
            oz = cz + (0.10 if j == 1 else -0.06)
            rh = 0.85 + j * 0.18
            lean = (j - 1) * 0.12
            _add_tube(m, (ox, 0.04, oz), (ox + lean, rh, oz), 0.032, 0.022, DETAIL_PAL["reed_stem"], sides=5)
            _add_tube(m, (ox + lean * 0.82, rh * 0.74, oz), (ox + lean * 0.96, rh * 0.94, oz), 0.055, 0.050, DETAIL_PAL["reed_head"], sides=5)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 6) mossy_stone_bench — Rustic Log & Mossy Stone Resting Bench (2.1 m)
# ===========================================================================

def make_mossy_stone_bench() -> MeshBuilder:
    """Cozy forest bench made of a split ancient log resting on two mossy stone blocks + mushrooms."""
    m = MeshBuilder("MossyStoneBench")
    P = ELF_PALETTE

    # Two sturdy stone leg pedestals
    for sx in (-0.78, 0.78):
        _add_box_oriented(
            m,
            (sx, 0.22, 0.0),
            (0.42, 0.44, 0.56),
            FOLIAGE_PAL["stone_main"],
            top_color=DETAIL_PAL["moss_hi"],
            bot_color=FOLIAGE_PAL["stone_dark"],
        )

    # Thick split-timber seat slab spanning across both stone blocks
    _add_box_oriented(
        m,
        (0.0, 0.51, 0.0),
        (2.12, 0.16, 0.62),
        TREE_PALETTE["bark_mid"],
        top_color=P["wood_gold"],
        bot_color=TREE_PALETTE["bark_deep"],
    )

    # Moss cushion tuft on left edge
    _add_canopy_blob(
        m,
        center=(-0.82, 0.60, -0.14),
        radii=(0.24, 0.08, 0.18),
        seed=4.4,
        seg_u=6,
        seg_v=3,
        pal_dark=DETAIL_PAL["moss_mid"],
        pal_mid=DETAIL_PAL["moss_hi"],
        pal_hi=P["green_light"],
    )

    # Cute pair of forest mushrooms growing by the right stone leg
    for mx, mz, mh, mr in ((1.06, 0.18, 0.22, 0.10), (1.16, 0.04, 0.15, 0.075)):
        _add_tube(m, (mx, 0.0, mz), (mx, mh, mz), mr * 0.38, mr * 0.32, DETAIL_PAL["shroom_stem"], sides=5)
        _add_canopy_blob(
            m,
            center=(mx, mh + 0.03, mz),
            radii=(mr, mr * 0.65, mr),
            seed=mx * 10,
            seg_u=6,
            seg_v=3,
            pal_dark=DETAIL_PAL["shroom_cap"],
            pal_mid=DETAIL_PAL["shroom_cap"],
            pal_hi=P["fire_main"],
        )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 7) elf_shrine_acorn — Elven Golden Acorn Pedestal Shrine (2.35 m)
# ===========================================================================

def make_elf_shrine_acorn() -> MeshBuilder:
    """Ancient mossy stone & wood shrine holding a glowing Golden Acorn emblem (lore anchor for Beavers!)."""
    m = MeshBuilder("ElfShrineAcorn")
    P = ELF_PALETTE

    # 2-tier mossy stone base (grounded at Y = 0)
    _add_tube(m, (0.0, 0.0, 0.0), (0.0, 0.24, 0.0), 0.72, 0.64, FOLIAGE_PAL["stone_dark"], sides=8, cap_color=DETAIL_PAL["moss_hi"])
    _add_tube(m, (0.0, 0.24, 0.0), (0.0, 0.96, 0.0), 0.42, 0.34, FOLIAGE_PAL["stone_main"], sides=8, cap_color=FOLIAGE_PAL["stone_hi"])
    _add_tube(m, (0.0, 0.96, 0.0), (0.0, 1.10, 0.0), 0.48, 0.46, FOLIAGE_PAL["stone_hi"], sides=8, cap_color=DETAIL_PAL["moss_hi"])

    # Two graceful wooden elven arch ribs framing the glowing acorn
    for sx in (-1.0, 1.0):
        pts = [
            (sx * 0.44, 0.22, 0.0),
            (sx * 0.56, 1.15, 0.0),
            (sx * 0.42, 1.88, 0.0),
            (sx * 0.04, 2.22, 0.0),
        ]
        _add_polyline_tube(m, pts, [0.09, 0.08, 0.07, 0.06], [P["wood_dark"], P["wood_warm"], P["wood_gold"]], sides=6)
        _add_glow_lantern(m, top_hook=(sx * 0.54, 1.54, 0.0), rope_len=0.14, scale=0.62)
    # Carved ivory/gold keystone finial at the arch apex
    _add_tube(m, (0.0, 2.15, 0.0), (0.0, 2.34, 0.0), 0.11, 0.04, P["pale_main"], sides=6, cap_color=P["wood_gold"])

    # Golden glowing Acorn centerpiece resting cleanly on pedestal cradle
    _add_tube(m, (0.0, 1.10, 0.0), (0.0, 1.24, 0.0), 0.16, 0.10, P["wood_gold"], sides=6)
    _add_canopy_blob(
        m,
        center=(0.0, 1.48, 0.0),
        radii=(0.24, 0.30, 0.24),
        seed=7.7,
        seg_u=10,
        seg_v=6,
        pal_dark=DETAIL_PAL["acorn_gold"],
        pal_mid=DETAIL_PAL["acorn_gold_hi"],
        pal_hi=P["fire_core"],
    )
    # Textured acorn cap + stem on top
    _add_canopy_blob(
        m,
        center=(0.0, 1.72, 0.0),
        radii=(0.27, 0.15, 0.27),
        seed=11.1,
        seg_u=10,
        seg_v=5,
        pal_dark=DETAIL_PAL["acorn_cap"],
        pal_mid=DETAIL_PAL["acorn_cap"],
        pal_hi=TREE_PALETTE["bark_light"],
    )
    _add_tube(m, (0.0, 1.82, 0.0), (0.04, 1.98, 0.0), 0.045, 0.032, DETAIL_PAL["acorn_cap"], sides=5)

    # Moss tuft & tiny crystal by base
    _add_canopy_blob(
        m,
        center=(-0.56, 0.24, 0.34),
        radii=(0.24, 0.12, 0.20),
        seed=3.3,
        seg_u=6,
        seg_v=3,
        pal_dark=DETAIL_PAL["moss_mid"],
        pal_mid=DETAIL_PAL["moss_hi"],
        pal_hi=P["green_light"],
    )
    _add_crystal_prism(m, (0.52, 0.10, 0.32), (0.18, 0.95, 0.12), 0.42, 0.08, sides=5)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 8) log_cart_loaded — Loaded Lumberjack Sawdust & Log Handcart (2.2 m)
# ===========================================================================

def make_log_cart_loaded() -> MeshBuilder:
    """Grounded wooden lumberjack cart loaded with cut logs & sawdust sacks beside Merchant Shop."""
    m = MeshBuilder("LogCartLoaded")
    P = ELF_PALETTE

    wheel_r = 0.42
    axle_y = wheel_r
    # Two sturdy spoked wooden wheels resting cleanly at Y = 0
    for sx in (-0.68, 0.68):
        _add_tube(
            m,
            (sx - 0.07, axle_y, 0.0),
            (sx + 0.07, axle_y, 0.0),
            wheel_r,
            wheel_r,
            DETAIL_PAL["wheel_rim"],
            sides=10,
            cap_color=DETAIL_PAL["wheel_wood"],
        )
        _add_tube(
            m,
            (sx - 0.09, axle_y, 0.0),
            (sx + 0.09, axle_y, 0.0),
            0.12,
            0.12,
            DETAIL_PAL["iron_dark"],
            sides=6,
        )

    # Axle + wooden cart bed + side rails + front support leg (touches Y = 0)
    _add_tube(m, (-0.72, axle_y, 0.0), (0.72, axle_y, 0.0), 0.06, 0.06, DETAIL_PAL["wheel_wood"], sides=6)
    _add_box_oriented(m, (0.0, axle_y + 0.12, 0.05), (1.16, 0.12, 1.65), P["wood_warm"], top_color=P["wood_gold"])
    for sx in (-0.54, 0.54):
        _add_box_oriented(m, (sx, axle_y + 0.36, 0.05), (0.08, 0.38, 1.65), P["wood_dark"], top_color=P["wood_warm"])
        # Pull shafts extending forward (-Z)
        _add_tube(m, (sx * 0.72, axle_y + 0.12, -0.74), (sx * 0.72, axle_y + 0.02, -1.52), 0.045, 0.038, P["wood_warm"], sides=6)
        # Resting wooden leg props so cart sits level and grounded at Y = 0!
        _add_tube(m, (sx * 0.72, 0.0, -0.92), (sx * 0.72, axle_y + 0.10, -0.84), 0.045, 0.045, P["wood_dark"], sides=5)
    _add_box_oriented(m, (0.0, axle_y + 0.36, 0.84), (1.16, 0.38, 0.08), P["wood_dark"], top_color=P["wood_warm"])

    # 4 stacked cut logs in the cart bed
    log_specs = [(-0.26, axle_y + 0.34), (0.0, axle_y + 0.34), (0.26, axle_y + 0.34), (-0.12, axle_y + 0.56)]
    for lx, ly in log_specs:
        _add_tube(
            m,
            (lx, ly, -0.68),
            (lx, ly, 0.76),
            0.13,
            0.125,
            TREE_PALETTE["bark_mid"],
            sides=7,
            cap_color=TREE_PALETTE["wood_cut"],
        )

    # 2 plump beige sawdust sacks tied with rope sitting neatly on the logs
    for sx, sz, sr in ((0.22, -0.18, 0.25), (0.16, 0.32, 0.23)):
        _add_canopy_blob(
            m,
            center=(sx, axle_y + 0.62, sz),
            radii=(sr, sr * 1.15, sr),
            seed=sx * 20 + sz * 5,
            seg_u=8,
            seg_v=5,
            pal_dark=DETAIL_PAL["sack_shade"],
            pal_mid=DETAIL_PAL["sack_main"],
            pal_hi=DETAIL_PAL["sack_main"],
        )
        _add_tube(m, (sx, axle_y + 0.82, sz), (sx, axle_y + 0.94, sz), 0.06, 0.09, DETAIL_PAL["sack_shade"], sides=6)

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 9) chopping_block_axe — Camp Chopping Block w/ Embedded Axe & Firewood (1.2 m)
# ===========================================================================

def make_chopping_block_axe() -> MeshBuilder:
    """Wide stump chopping block with an iron axe firmly embedded in the top & split firewood around base."""
    m = MeshBuilder("ChoppingBlockAxe")
    P = ELF_PALETTE

    # Thick oak chopping stump (Y = 0..0.68 m)
    _add_tube(
        m,
        (0.0, 0.0, 0.0),
        (0.0, 0.68, 0.0),
        0.44,
        0.38,
        TREE_PALETTE["bark_dark"],
        sides=10,
        cap_color=TREE_PALETTE["wood_cut"],
    )

    # Iron axe blade wedged cleanly into the top surface + curved wooden handle angled up
    _add_box_oriented(
        m,
        (0.06, 0.74, 0.0),
        (0.24, 0.18, 0.055),
        DETAIL_PAL["iron_hi"],
        top_color=DETAIL_PAL["iron_dark"],
        bot_color=DETAIL_PAL["iron_hi"],
    )
    _add_polyline_tube(
        m,
        [(0.02, 0.74, 0.0), (-0.22, 1.02, 0.02), (-0.42, 1.24, 0.03)],
        [0.032, 0.028, 0.034],
        [P["wood_dark"], P["wood_warm"]],
        sides=6,
    )

    # 4 split firewood billets resting cleanly on the ground around the stump
    for k, (bx, bz, ang) in enumerate(((0.56, 0.18, 0.4), (0.48, -0.34, -0.6), (-0.54, 0.28, 1.1), (-0.44, -0.42, -1.2))):
        dx = math.cos(ang) * 0.22
        dz = math.sin(ang) * 0.22
        _add_tube(
            m,
            (bx - dx, 0.08, bz - dz),
            (bx + dx, 0.08, bz + dz),
            0.085,
            0.08,
            TREE_PALETTE["wood_cut"] if k % 2 == 0 else TREE_PALETTE["bark_mid"],
            sides=6,
            cap_color=TREE_PALETTE["wood_splinter"],
        )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 10) hollow_log_mushrooms — Mossy Fallen Log w/ Glowing Shelf-Mushrooms (2.8 m)
# ===========================================================================

def make_hollow_log_mushrooms() -> MeshBuilder:
    """Grounded mossy fallen forest log adorned with glowing shelf mushrooms & moss cushions."""
    m = MeshBuilder("HollowLogMushrooms")
    P = ELF_PALETTE

    # Slightly curved fallen trunk lying flat on the forest floor
    pts = [(-1.35, 0.30, -0.10), (-0.45, 0.31, 0.06), (0.50, 0.29, 0.08), (1.38, 0.26, -0.06)]
    _add_polyline_tube(
        m,
        pts,
        [0.34, 0.32, 0.29, 0.25],
        [TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"], TREE_PALETTE["bark_dark"]],
        sides=9,
    )

    # Broken side branch stub
    _add_tube(m, (0.35, 0.36, 0.12), (0.72, 0.72, 0.44), 0.11, 0.065, TREE_PALETTE["bark_mid"], sides=6, cap_color=TREE_PALETTE["wood_cut"])

    # Lush moss cushions draped across the top of the log
    for mx, my, mz, rx, ry, rz in (
        (-0.72, 0.56, 0.02, 0.42, 0.12, 0.28),
        (0.18, 0.54, 0.08, 0.48, 0.13, 0.30),
        (0.95, 0.48, 0.0, 0.34, 0.10, 0.24),
    ):
        _add_canopy_blob(
            m,
            center=(mx, my, mz),
            radii=(rx, ry, rz),
            seed=mx * 7 + mz * 3,
            seg_u=7,
            seg_v=3,
            pal_dark=DETAIL_PAL["moss_mid"],
            pal_mid=DETAIL_PAL["moss_hi"],
            pal_hi=P["green_light"],
        )

    # Glowing turquoise-amber shelf mushrooms sprouting along the side & base
    for sx, sy, sz, sr in (
        (-0.92, 0.34, 0.26, 0.15),
        (-0.74, 0.24, 0.30, 0.12),
        (-0.18, 0.40, 0.28, 0.17),
        (0.62, 0.28, -0.22, 0.15),
        (0.84, 0.20, -0.20, 0.11),
    ):
        _add_canopy_blob(
            m,
            center=(sx, sy, sz),
            radii=(sr, sr * 0.42, sr * 0.9),
            seed=sx * 15,
            seg_u=7,
            seg_v=3,
            pal_dark=DETAIL_PAL["crystal_deep"],
            pal_mid=DETAIL_PAL["crystal_main"],
            pal_hi=DETAIL_PAL["crystal_bright"],
        )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 11) chop_deck_ring — Circular Lumberjack Felling Deck + 4 Ramps + 6 Lanterns
# ===========================================================================

def make_chop_deck_ring() -> MeshBuilder:
    """360° circular timber chopping deck (top Y = 0.98 m, r = 2.66..4.62 m) bridging cleanly
    over the giant tree's buttress roots for ergonomic first-person chopping (chest/axe height = 1.75 m),
    complete with 4 gentle ramps aligned to the 4 clearing paths and 6 warm glowing work lanterns!"""
    m = MeshBuilder("ChopDeckRing")
    P = ELF_PALETTE

    deck_top_y = 0.98
    deck_bot_y = 0.84
    r_in = 2.66
    r_out = 4.62
    n_seg = 16

    # 1) 16-segment circular timber deck ring (watertight annular plank ring)
    ring_out_bot: List[Vec3] = []
    ring_out_top: List[Vec3] = []
    ring_in_top: List[Vec3] = []
    ring_in_bot: List[Vec3] = []
    for k in range(n_seg):
        ang = (2.0 * math.pi * k) / n_seg
        sa, ca = math.sin(ang), math.cos(ang)
        ring_out_bot.append((sa * r_out, deck_bot_y, ca * r_out))
        ring_out_top.append((sa * r_out, deck_top_y, ca * r_out))
        ring_in_top.append((sa * r_in, deck_top_y, ca * r_in))
        ring_in_bot.append((sa * r_in, deck_bot_y, ca * r_in))

    for k in range(n_seg):
        kn = (k + 1) % n_seg
        top_c = P["wood_gold"] if k % 2 == 0 else P["wood_gold_mid"]
        rim_c = P["wood_dark"] if k % 2 == 0 else P["wood_warm"]
        bot_c = P["wood_deep"]
        # Top walkable deck surface (+Y outward)
        m.add_quad(ring_in_top[k], ring_out_top[k], ring_out_top[kn], ring_in_top[kn], top_c)
        # Bottom underside (-Y outward)
        m.add_quad(ring_out_bot[k], ring_in_bot[k], ring_in_bot[kn], ring_out_bot[kn], bot_c)
        # Outer rim wall (+R outward)
        m.add_quad(ring_out_bot[k], ring_out_bot[kn], ring_out_top[kn], ring_out_top[k], rim_c)
        # Inner rim wall (-R outward, facing trunk)
        m.add_quad(ring_in_top[k], ring_in_top[kn], ring_in_bot[kn], ring_in_bot[k], P["wood_warm"])

    # 2) 16 grounded outer timber support pillars + radial joist beams underneath
    for k in range(n_seg):
        ang = (2.0 * math.pi * k) / n_seg
        sa, ca = math.sin(ang), math.cos(ang)
        # Outer pillar grounded strictly at Y = 0.00
        px, pz = sa * (r_out - 0.14), ca * (r_out - 0.14)
        _add_tube(m, (px, 0.0, pz), (px, deck_bot_y + 0.04, pz), 0.11, 0.095, P["wood_deep"], sides=6)
        # Radial support beam under deck (every 2nd segment to stay crisp & lightweight)
        if k % 2 == 0:
            _add_tube(
                m,
                (sa * (r_in + 0.12), deck_bot_y - 0.04, ca * (r_in + 0.12)),
                (sa * (r_out - 0.10), deck_bot_y - 0.04, ca * (r_out - 0.10)),
                0.075,
                0.075,
                P["wood_dark"],
                sides=5,
            )

    # 3) 3 wide gentle wooden access ramps aligned with the 3 safe player paths:
    #    South/Spawn (0°), Camp (+60°), Shop (-63°). North (180°) stays OPEN as the Felling Corridor!
    ramp_degs = (0.0, 60.0, -63.0)
    ramp_w = 1.85
    r_ramp_start = r_out - 0.10
    r_ramp_end = 6.85
    n_treads = 7

    for rdeg in ramp_degs:
        rad = math.radians(rdeg)
        sa, ca = math.sin(rad), math.cos(rad)
        tx, tz = ca, -sa  # tangent vector perpendicular to radial direction

        # 2 sturdy sloped side stringer beams running cleanly from deck rim down to ground Y = 0
        for side_s in (-1.0, 1.0):
            ox = tx * (side_s * (ramp_w * 0.48))
            oz = tz * (side_s * (ramp_w * 0.48))
            p_top = (sa * r_ramp_start + ox, deck_top_y - 0.05, ca * r_ramp_start + oz)
            p_bot = (sa * r_ramp_end + ox, 0.06, ca * r_ramp_end + oz)
            _add_tube(m, p_bot, p_top, 0.095, 0.095, P["wood_dark"], sides=6)
            # Short entrance bollard post at foot of ramp (grounded at Y = 0)
            bx = sa * (r_ramp_end - 0.08) + ox * 1.04
            bz = ca * (r_ramp_end - 0.08) + oz * 1.04
            _add_tube(m, (bx, 0.0, bz), (bx, 0.62, bz), 0.08, 0.068, P["wood_warm"], sides=6, cap_color=P["pale_main"])
            # Matching top railing post where ramp meets deck + handrail connecting them
            ux = sa * (r_ramp_start + 0.06) + ox * 1.04
            uz = ca * (r_ramp_start + 0.06) + oz * 1.04
            _add_tube(m, (ux, deck_top_y - 0.02, uz), (ux, deck_top_y + 0.68, uz), 0.075, 0.065, P["wood_warm"], sides=6, cap_color=P["pale_main"])
            _add_tube(m, (bx, 0.54, bz), (ux, deck_top_y + 0.60, uz), 0.042, 0.042, P["pale_main"], sides=5)

        # 7 wide overlapping sloped ramp planks (comfortable 23° slope, zero root overlap!)
        for ti in range(n_treads):
            u = (ti + 0.5) / n_treads
            rr = (r_ramp_start + 0.08) + ((r_ramp_end - 0.06) - (r_ramp_start + 0.08)) * u
            ry = (deck_top_y - 0.04) + (0.055 - (deck_top_y - 0.04)) * u
            plank_c = P["wood_gold"] if ti % 2 == 0 else P["wood_gold_mid"]
            _add_box_oriented(
                m,
                (sa * rr, ry, ca * rr),
                (ramp_w * 0.94, 0.11, 0.36),
                plank_c,
                yaw=rad,
                top_color=P["wood_gold_light"] if ti % 2 == 0 else P["wood_gold"],
                bot_color=P["wood_deep"],
            )

    # 3b) Two low amber-tipped directional guide bollards on the North deck rim (±150°) marking the felling gate
    for gdeg in (150.0, -150.0):
        grad = math.radians(gdeg)
        gx, gz = math.sin(grad) * (r_out - 0.18), math.cos(grad) * (r_out - 0.18)
        _add_tube(m, (gx, deck_top_y - 0.02, gz), (gx, deck_top_y + 0.42, gz), 0.085, 0.072, P["wood_dark"], sides=6, cap_color=DETAIL_PAL["warn_amber"])

    # 4) 6 Built-in Tall Carved Work Lantern Posts around the deck shining warm light ONTO the chop zone!
    #    North flanking posts at ±134° (x = ±3.22 m) clear the 4.2 m falling trunk by >1.1 m on each side!
    lantern_degs = (30.0, 96.0, 134.0, -134.0, -96.0, -31.0)
    for ldeg in lantern_degs:
        rad = math.radians(ldeg)
        sa, ca = math.sin(rad), math.cos(rad)
        r_post = r_out - 0.14
        # Grounded timber lantern post rising through deck rim up to Y = 3.12 m, curving INWARD toward trunk!
        pts: List[Vec3] = [
            (sa * r_post, 0.0, ca * r_post),
            (sa * r_post, deck_top_y, ca * r_post),
            (sa * (r_post + 0.04), 2.15, ca * (r_post + 0.04)),
            (sa * (r_post - 0.14), 2.95, ca * (r_post - 0.14)),
            (sa * (r_post - 0.68), 3.08, ca * (r_post - 0.68)),
            (sa * (r_post - 0.86), 2.94, ca * (r_post - 0.86)),
        ]
        rads = [0.115, 0.10, 0.088, 0.075, 0.058, 0.044]
        _add_polyline_tube(
            m,
            pts,
            rads,
            [P["wood_deep"], P["wood_dark"], P["wood_warm"], P["wood_gold"], P["pale_main"]],
            sides=6,
        )
        # Decorative diagonal elven brace under the overhanging lantern arm
        _add_tube(
            m,
            (sa * (r_post - 0.02), 2.42, ca * (r_post - 0.02)),
            (sa * (r_post - 0.56), 3.02, ca * (r_post - 0.56)),
            0.036,
            0.032,
            P["pale_main"],
            sides=5,
        )
        # Glowing warm amber work-lantern hanging directly over the chopping walkway & bark!
        _add_glow_lantern(
            m,
            top_hook=(sa * (r_post - 0.84), 2.92, ca * (r_post - 0.84)),
            rope_len=0.22,
            scale=1.05,
        )

    m.ground_to_zero(center_xz=False)
    return m


# ===========================================================================
# 12) timber_skid_cradle — Heavy V-Saddle Timber Felling Bed (Ложе валки)
# ===========================================================================

def make_timber_skid_cradle() -> MeshBuilder:
    """Heavy horizontal timber landing cradle (6.8 × 1.45 × 2.2 m) laid across the North
    Felling Corridor to catch the falling 26 m Giant Tree cleanly without rolling."""
    m = MeshBuilder("TimberSkidCradle")
    P = ELF_PALETTE
    bark_c = TREE_PALETTE["bark_mid"]
    bark_d = TREE_PALETTE["bark_dark"]
    cut_c = P["wood_gold_light"]

    # 1) 3 grounded longitudinal timber sleepers (along Z) supporting the bumper logs
    for sx in (-2.45, 0.0, 2.45):
        _add_box_oriented(
            m,
            (sx, 0.14, 0.0),
            (0.46, 0.28, 2.15),
            P["wood_deep"],
            top_color=P["wood_dark"],
            bot_color=P["wood_deep"],
        )

    # 2) Two massive parallel horizontal bumper-skid logs spanning X = -3.25..+3.25 m
    for sz in (-0.56, 0.56):
        _add_tube(
            m,
            (-3.25, 0.44, sz),
            (3.25, 0.44, sz),
            0.30,
            0.30,
            bark_c,
            sides=8,
            cap_color=cut_c,
        )
        # Rope lashings binding skid logs to the outer sleepers
        for lx in (-2.45, 2.45):
            _add_tube(
                m,
                (lx - 0.16, 0.44, sz),
                (lx + 0.16, 0.44, sz),
                0.335,
                0.335,
                DETAIL_PAL["rope_main"],
                sides=8,
                cap_color=DETAIL_PAL["rope_dark"],
            )

    # 3) Heavy angled V-saddle cheek chocks on left & right (x = ±2.1..±3.05 m) so trunk centers neatly!
    for side in (-1.0, 1.0):
        # Upper angled stopper log sitting on outer ends of the cradle
        _add_tube(
            m,
            (side * 2.15, 0.72, -0.82),
            (side * 2.15, 0.72, 0.82),
            0.24,
            0.24,
            P["wood_warm"],
            sides=7,
            cap_color=cut_c,
        )
        _add_tube(
            m,
            (side * 2.75, 0.96, -0.86),
            (side * 2.75, 0.96, 0.86),
            0.26,
            0.26,
            bark_d,
            sides=7,
            cap_color=cut_c,
        )
        # Pair of stout diagonal timber buttress stakes driven into ground behind the cheek logs
        for bz in (-0.55, 0.55):
            _add_tube(
                m,
                (side * 3.32, 0.0, bz),
                (side * 2.68, 1.18, bz),
                0.105,
                0.088,
                P["wood_dark"],
                sides=6,
                cap_color=P["pale_main"],
            )
        # Bright amber-banded alignment guide stake on outer edge (visible from Spawn & Deck!)
        _add_tube(
            m,
            (side * 3.36, 0.0, 0.0),
            (side * 3.36, 1.24, 0.0),
            0.078,
            0.064,
            P["wood_warm"],
            sides=6,
            cap_color=DETAIL_PAL["warn_amber"],
        )
        _add_tube(
            m,
            (side * 3.36, 1.02, 0.0),
            (side * 3.36, 1.38, 0.0),
            0.086,
            0.042,
            DETAIL_PAL["warn_amber"],
            sides=6,
            cap_color=DETAIL_PAL["acorn_gold_hi"],
        )

    m.ground_to_zero(center_xz=True)
    return m


# ===========================================================================
# 13) felling_winch_anchor — Heavy Capstan Winch & Boulder Anchor (Лебёдка валки)
# ===========================================================================

def make_felling_winch_anchor() -> MeshBuilder:
    """Heavy timber felling capstan winch anchored by a mossy counterweight boulder & ground stakes,
    with coiled hemp drum, iron ratchet wheel, wooden turn-bars, and hanging work lantern."""
    m = MeshBuilder("FellingWinchAnchor")
    P = ELF_PALETTE

    # 1) Heavy timber base sled frame grounded cleanly at Y = 0
    for sx in (-0.82, 0.82):
        _add_box_oriented(m, (sx, 0.12, 0.0), (0.28, 0.24, 2.30), P["wood_deep"], top_color=P["wood_dark"])
    for sz in (-0.92, 0.0, 0.92):
        _add_box_oriented(m, (0.0, 0.26, sz), (1.92, 0.16, 0.26), P["wood_dark"], top_color=P["wood_warm"])

    # 2) 4 heavy angled iron-capped anchor stakes driven into the earth around the base
    for sx in (-1.05, 1.05):
        for sz in (-0.88, 0.88):
            _add_tube(
                m,
                (sx * 1.12, 0.0, sz * 1.05),
                (sx * 0.94, 0.62, sz * 0.96),
                0.085,
                0.072,
                P["wood_deep"],
                sides=6,
                cap_color=DETAIL_PAL["iron_dark"],
            )

    # 3) Massive mossy counterweight boulder wedged on the rear sled (z = -0.78)
    _add_canopy_blob(m, center=(0.0, 0.62, -0.78), radii=(0.72, 0.50, 0.58), seed=401.0, seg_u=7, seg_v=4, pal_dark=FOLIAGE_PAL["stone_dark"], pal_mid=FOLIAGE_PAL["stone_main"], pal_hi=FOLIAGE_PAL["stone_hi"])
    _add_canopy_blob(m, center=(0.06, 0.98, -0.76), radii=(0.52, 0.16, 0.42), seed=402.0, seg_u=6, seg_v=3, pal_dark=DETAIL_PAL["moss_mid"], pal_mid=DETAIL_PAL["moss_hi"], pal_hi=DETAIL_PAL["moss_hi"])

    # 4) Twin sturdy A-frame timber uprights + rear diagonal braces resisting forward tree pull (+Z)
    for sx in (-0.78, 0.78):
        _add_tube(m, (sx, 0.22, 0.36), (sx, 1.56, 0.26), 0.115, 0.095, P["wood_warm"], sides=6, cap_color=P["pale_main"])
        _add_tube(m, (sx, 0.22, -0.58), (sx, 1.44, 0.22), 0.095, 0.085, P["wood_dark"], sides=6)
        _add_tube(m, (sx, 0.22, 0.98), (sx, 1.24, 0.32), 0.082, 0.075, P["wood_dark"], sides=6)

    # Top crossbar tying the A-frame together
    _add_tube(m, (-0.92, 1.52, 0.26), (0.92, 1.52, 0.26), 0.085, 0.085, P["wood_gold"], sides=6)

    # 5) Horizontal capstan winch axle + thick coiled hemp rope drum (Y = 1.04, Z = 0.28)
    _add_tube(m, (-1.12, 1.04, 0.28), (1.12, 1.04, 0.28), 0.11, 0.11, DETAIL_PAL["iron_dark"], sides=8, cap_color=DETAIL_PAL["iron_hi"])
    # 5 ribbed hemp rope coils wound tightly around the drum
    for ci in range(5):
        cx = -0.46 + ci * 0.23
        c_col = DETAIL_PAL["rope_main"] if ci % 2 == 0 else DETAIL_PAL["rope_dark"]
        _add_tube(m, (cx - 0.10, 1.04, 0.28), (cx + 0.10, 1.04, 0.28), 0.32, 0.32, c_col, sides=10)
    # Two wooden drum end flanges
    for fx in (-0.60, 0.60):
        _add_tube(m, (fx - 0.04, 1.04, 0.28), (fx + 0.04, 1.04, 0.28), 0.42, 0.42, P["wood_dark"], sides=10, cap_color=P["wood_gold"])
    # Iron ratchet gear wheel on right side + 4 wooden crank levers sticking out on left side
    _add_tube(m, (0.94, 1.04, 0.28), (1.04, 1.04, 0.28), 0.30, 0.30, DETAIL_PAL["iron_dark"], sides=8, cap_color=DETAIL_PAL["iron_hi"])
    for k in range(4):
        ang = k * (math.pi * 0.5) + 0.35
        dy, dz = math.sin(ang) * 0.62, math.cos(ang) * 0.62
        _add_tube(m, (-1.04, 1.04, 0.28), (-1.04, 1.04 + dy, 0.28 + dz), 0.045, 0.036, P["wood_gold"], sides=5, cap_color=P["pale_main"])

    # 6) Front rope lead guide roller + corner lantern post with glowing amber work-lantern!
    _add_tube(m, (-0.55, 0.42, 0.94), (0.55, 0.42, 0.94), 0.075, 0.075, DETAIL_PAL["iron_hi"], sides=7)
    _add_tube(m, (0.86, 0.20, 0.94), (0.94, 2.08, 0.94), 0.068, 0.052, P["wood_warm"], sides=6)
    _add_tube(m, (0.94, 2.04, 0.94), (0.64, 2.06, 1.18), 0.042, 0.036, P["pale_main"], sides=5)
    _add_glow_lantern(m, top_hook=(0.66, 2.04, 1.16), rope_len=0.16, scale=0.88)

    m.ground_to_zero(center_xz=True)
    return m


# ===========================================================================
# 14) felling_barrier_sign — Lumberjack Drop-Zone Hazard Barrier & Lantern
# ===========================================================================

def make_felling_barrier_sign() -> MeshBuilder:
    """Rustic lumberjack safety rail barrier (3.3 × 1.95 × 0.80 m) with amber chevron plank
    and hanging warning lantern framing the edges of the North Felling Corridor."""
    m = MeshBuilder("FellingBarrierSign")
    P = ELF_PALETTE

    # 1) Twin sturdy A-frame sawhorse timber legs at X = -1.25 and X = +1.25 m
    for sx in (-1.25, 1.25):
        _add_tube(m, (sx, 0.0, -0.34), (sx, 1.12, 0.0), 0.082, 0.070, P["wood_deep"], sides=6)
        _add_tube(m, (sx, 0.0,  0.34), (sx, 1.12, 0.0), 0.082, 0.070, P["wood_deep"], sides=6)
        _add_box_oriented(m, (sx, 0.34, 0.0), (0.14, 0.10, 0.60), P["wood_dark"])

    # 2) Two horizontal barrier rails spanning X = -1.62 .. +1.62 m
    _add_box_oriented(m, (0.0, 0.62, 0.0), (3.18, 0.15, 0.12), P["wood_warm"], top_color=P["wood_gold"])
    # Upper warning plank segmented into alternating amber & dark-timber hazard blocks!
    seg_w = 0.54
    for si in range(6):
        cx = -1.35 + si * seg_w
        c_hi = DETAIL_PAL["warn_amber"] if si % 2 == 0 else P["wood_dark"]
        c_top = DETAIL_PAL["acorn_gold_hi"] if si % 2 == 0 else P["wood_warm"]
        _add_box_oriented(m, (cx, 0.98, 0.0), (seg_w - 0.02, 0.22, 0.13), c_hi, top_color=c_top)

    # 3) Taller carved corner post on +X end holding a directional arrow sign + warm amber lantern!
    _add_tube(m, (1.42, 0.0, 0.0), (1.42, 1.98, 0.0), 0.082, 0.066, P["wood_warm"], sides=6, cap_color=P["pale_main"])
    # Carved wooden arrow board pointing along -X (North along corridor when placed at yaw = ±90°)
    _add_box_oriented(m, (1.16, 1.48, 0.09), (0.78, 0.26, 0.07), P["wood_gold"], top_color=P["wood_gold_light"])
    # Pointed amber arrow tip at X = 0.68
    _add_tube(m, (0.77, 1.48, 0.09), (0.56, 1.48, 0.09), 0.16, 0.02, DETAIL_PAL["warn_amber"], sides=4)
    # Lantern arm + glowing amber safety lantern
    _add_tube(m, (1.42, 1.90, 0.0), (1.74, 1.96, 0.0), 0.042, 0.036, P["pale_main"], sides=5)
    _add_glow_lantern(m, top_hook=(1.72, 1.94, 0.0), rope_len=0.14, scale=0.84)

    m.ground_to_zero(center_xz=True)
    return m


GENERATORS: List[Tuple[str, Path, Callable[[], MeshBuilder]]] = [
    ("elf_lamp_post",        OUT_ELF / "elf_lamp_post.glb",           make_elf_lamp_post),
    ("elf_signpost",         OUT_ELF / "elf_signpost.glb",            make_elf_signpost),
    ("firefly_jar_post",     OUT_ELF / "firefly_jar_post.glb",        make_firefly_jar_post),
    ("elf_shrine_acorn",     OUT_ELF / "elf_shrine_acorn.glb",        make_elf_shrine_acorn),
    ("glow_crystal_cluster", OUT_NATURE / "glow_crystal_cluster.glb", make_glow_crystal_cluster),
    ("forest_pond_lily",     OUT_NATURE / "forest_pond_lily.glb",     make_forest_pond_lily),
    ("mossy_stone_bench",    OUT_NATURE / "mossy_stone_bench.glb",    make_mossy_stone_bench),
    ("hollow_log_mushrooms", OUT_NATURE / "hollow_log_mushrooms.glb", make_hollow_log_mushrooms),
    ("log_cart_loaded",      OUT_SHOP / "log_cart_loaded.glb",        make_log_cart_loaded),
    ("chopping_block_axe",   OUT_CAMP / "chopping_block_axe.glb",     make_chopping_block_axe),
    ("chop_deck_ring",       OUT_CAMP / "chop_deck_ring.glb",         make_chop_deck_ring),
    ("timber_skid_cradle",   OUT_CAMP / "timber_skid_cradle.glb",     make_timber_skid_cradle),
    ("felling_winch_anchor", OUT_CAMP / "felling_winch_anchor.glb",   make_felling_winch_anchor),
    ("felling_barrier_sign", OUT_CAMP / "felling_barrier_sign.glb",   make_felling_barrier_sign),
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
