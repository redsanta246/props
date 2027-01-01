#!/usr/bin/env python3
"""Собирает полностью самодостаточный place-sandbox.html:
three.js + GLTFLoader + manifest.json + 38 базовых 3D-моделей (gzip+base64).
Открывается мгновенно и с GitHub Pages, и локально из Telegram (content://) без сети!
"""
from __future__ import annotations

import base64
import gzip
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ASSETS_DIR = REPO / "sandbox" / "assets"
TEMPLATE = HERE / "template.html"
OUT = REPO / "place-sandbox.html"

CORE_STEMS = [
    # Гигантское дерево (6)
    "trunk_stump_base", "trunk_chop_ring", "trunk_upper_tall",
    "trunk_mid", "trunk_top", "canopy_cluster",
    # Бесконечный лес великанов (3)
    "giant_bg_tree_01", "giant_bg_tree_02", "forest_backdrop_wall",
    # Эльфийская деревня и уютные детали поляны (11)
    "elf_wrap_balcony", "elf_house_tree", "elf_watchtower_pod",
    "elf_rope_bridge", "elf_lantern_bracket", "elf_spiral_stair", "elf_arch_gate",
    "elf_lamp_post", "elf_signpost", "firefly_jar_post", "elf_shrine_acorn",
    # Лагерь, помост рубки и оборудование просеки валки (11)
    "tent", "campfire", "stump_seat", "wizard_sit", "workbench", "woodpile", "chopping_block_axe", "chop_deck_ring",
    "timber_skid_cradle", "felling_winch_anchor", "felling_barrier_sign",
    # Магазин (7)
    "merchant_stand", "tool_stand", "sign_board", "log_pile_sale", "coin_pile", "upgrade_pedestal", "log_cart_loaded",
    # 3 милых бобра (3)
    "beaver_01", "beaver_02", "beaver_03",
    # Живой подлесок, прудики, кристаллы, скамьи, тропинки и разнообразие растений (28)
    "forest_pond_lily", "glow_crystal_cluster", "mossy_stone_bench", "hollow_log_mushrooms",
    "stepping_stones_01", "reeds_01", "tree_young_01", "tree_young_02",
    "boulder_mossy", "rock_outcrop_01", "rock_small_02", "rock_small_03",
    "fallen_log_mossy_01", "stump_hollow_01", "dead_branch_02", "leaves_pile_02",
    "bush", "bush_02", "berry_bush_01", "berry_bush_02",
    "fern", "fern_02", "grass_tuft", "grass_tuft_02",
    "flower_patch", "flower_patch_02", "flower_patch_03",
    "mushroom_cluster_02", "mushroom_ring_01", "glow_flora_01", "glow_flora_02",
]


def main() -> None:
    manifest_raw = (REPO / "manifest.json").read_text(encoding="utf-8")
    manifest = json.loads(manifest_raw)
    by_stem = {Path(m["file"]).stem: m["file"] for m in manifest["models"]}

    bundled = {}
    total_raw = 0
    total_gz = 0
    for stem in CORE_STEMS:
        rel = by_stem.get(stem)
        if not rel:
            raise FileNotFoundError(f"Модель {stem} не найдена в manifest.json")
        raw = (REPO / rel).read_bytes()
        gz = gzip.compress(raw, 9)
        bundled[stem] = base64.b64encode(gz).decode("ascii")
        total_raw += len(raw)
        total_gz += len(gz)

    tpl = TEMPLATE.read_text(encoding="utf-8")
    three = (ASSETS_DIR / "three.min.js").read_text(encoding="utf-8")
    loader = (ASSETS_DIR / "GLTFLoader.js").read_text(encoding="utf-8")

    out = tpl
    out = out.replace("/*__THREE__*/", three)
    out = out.replace("/*__LOADER__*/", loader)
    out = out.replace("null/*__MANIFEST__*/", json.dumps(manifest, separators=(",", ":"), ensure_ascii=False))
    out = out.replace("null/*__BUNDLED__*/", json.dumps(bundled, separators=(",", ":")))

    OUT.write_text(out, encoding="utf-8")
    size_mb = len(out.encode("utf-8")) / (1024 * 1024)
    print(
        f"Готово: {OUT} ({size_mb:.2f} МБ) · {len(CORE_STEMS)} встроенных моделей "
        f"(raw={total_raw/1024:.0f}K, gz={total_gz/1024:.0f}K)"
    )


if __name__ == "__main__":
    main()
