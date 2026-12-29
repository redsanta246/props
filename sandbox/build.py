#!/usr/bin/env python3
"""Собирает самодостаточный HTML: three.js + GLTFLoader + модели (gzip+base64) + код."""
import base64
import gzip
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(HERE, "assets")
OUT = os.path.join(os.path.dirname(HERE), "anim-sandbox.html")

MODELS = [
    "trunk_base", "trunk_base_vplug", "trunk_lower", "trunk_upper",
    "trunk_mid", "trunk_top", "canopy_cluster", "chip_debris",
    "wizard_sit", "beaver_01", "stump_seat", "campfire",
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
    for name in MODELS:
        raw = read(os.path.join(ASSETS_DIR, name + ".glb"))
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
