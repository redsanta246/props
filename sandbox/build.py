#!/usr/bin/env python3
"""Собирает самодостаточный HTML anim-sandbox.html: three.js + GLTFLoader + модели (gzip+base64) + код v2."""
import base64
import gzip
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ASSETS_DIR = os.path.join(HERE, "assets")
OUT = os.path.join(ROOT, "anim-sandbox.html")

MODELS = [
    ("trunk_stump_base", os.path.join(ROOT, "props", "destruction", "trunk_stump_base.glb")),
    ("trunk_chop_ring", os.path.join(ROOT, "props", "destruction", "trunk_chop_ring.glb")),
    ("trunk_upper_tall", os.path.join(ROOT, "props", "destruction", "trunk_upper_tall.glb")),
    ("trunk_mid", os.path.join(ASSETS_DIR, "trunk_mid.glb")),
    ("trunk_top", os.path.join(ASSETS_DIR, "trunk_top.glb")),
    ("canopy_cluster", os.path.join(ASSETS_DIR, "canopy_cluster.glb")),
    ("chip_debris", os.path.join(ASSETS_DIR, "chip_debris.glb")),
    ("wizard_sit", os.path.join(ROOT, "props", "characters", "wizard_sit.glb")),
    ("beaver_01", os.path.join(ROOT, "props", "characters", "beaver_01.glb")),
    ("beaver_02", os.path.join(ROOT, "props", "characters", "beaver_02.glb")),
    ("stump_seat", os.path.join(ASSETS_DIR, "stump_seat.glb")),
    ("campfire", os.path.join(ASSETS_DIR, "campfire.glb")),
    ("chop_deck_ring", os.path.join(ROOT, "props", "camp", "chop_deck_ring.glb")),
    ("timber_skid_cradle", os.path.join(ROOT, "props", "camp", "timber_skid_cradle.glb")),
    ("axe_iron", os.path.join(ROOT, "props", "tools", "axe_iron.glb")),
    ("axe_rune", os.path.join(ROOT, "props", "tools", "axe_rune.glb")),
    ("chainsaw", os.path.join(ROOT, "props", "tools", "chainsaw.glb")),
    ("chainsaw_pro", os.path.join(ROOT, "props", "tools", "chainsaw_pro.glb")),
]


def read(path):
    with open(path, "rb") as f:
        return f.read()


def main():
    shell = read(os.path.join(HERE, "shell.html")).decode("utf-8")
    three = read(os.path.join(ASSETS_DIR, "three.min.js")).decode("utf-8")
    loader = read(os.path.join(ASSETS_DIR, "GLTFLoader.js")).decode("utf-8")
    app = read(os.path.join(HERE, "app.js")).decode("utf-8")

    assets = {}
    for name, path in MODELS:
        raw = read(path)
        gz = gzip.compress(raw, 9)
        assets[name] = base64.b64encode(gz).decode("ascii")
        print(f"{name:22} raw={len(raw)/1024:6.1f}K gz={len(gz)/1024:6.1f}K")

    assets_json = json.dumps(assets, separators=(",", ":"))

    out = shell
    out = out.replace("/*__THREE__*/", three)
    out = out.replace("/*__LOADER__*/", loader)
    out = out.replace("/*__ASSETS__*/", assets_json)
    out = out.replace("/*__APP__*/", app)

    with open(OUT, "w", encoding="utf-8") as f:
        f.write(out)

    print(f"\nГотово: {OUT}  ({len(out.encode('utf-8'))/1024/1024:.2f} МБ)")


if __name__ == "__main__":
    main()
