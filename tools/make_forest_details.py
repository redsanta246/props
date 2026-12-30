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


GENERATORS: List[Tuple[str, Path, Callable[[], MeshBuilder]]] = [
    ("elf_lamp_post",        OUT_ELF / "elf_lamp_post.glb",           make_elf_lamp_post),
    ("elf_signpost",         OUT_ELF / "elf_signpost.glb",            make_elf_signpost),
    ("firefly_jar_post",     OUT_ELF / "firefly_jar_post.glb",        make_firefly_jar_post),
    ("glow_crystal_cluster", OUT_NATURE / "glow_crystal_cluster.glb", make_glow_crystal_cluster),
    ("forest_pond_lily",     OUT_NATURE / "forest_pond_lily.glb",     make_forest_pond_lily),
    ("mossy_stone_bench",    OUT_NATURE / "mossy_stone_bench.glb",    make_mossy_stone_bench),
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
