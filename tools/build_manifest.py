#!/usr/bin/env python3
"""Scan props/<category>/[<author>/]*.glb, inspect glTF JSON chunks, and write manifest.json."""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Sequence

GLB_MAGIC = b"glTF"
GLB_CHUNK_JSON = b"JSON"
TRUNK_CUT_RE = re.compile(r"^trunk_base_cut(\d+)$")
DEFAULT_AUTHOR = "redsanta246"

AUTHOR_TITLES: Dict[str, str] = {
    "redsanta246": "redsanta246",
}

CATEGORY_TITLES: Dict[str, str] = {
    "tree": "Дерево",
    "destruction": "Разрушение",
    "city": "Город",
    "tools": "Инструменты",
    "shop": "Магазин",
    "nature": "Природа",
    "camp": "Лагерь",
    "elf": "Эльфийские постройки",
    "characters": "Персонажи",
    "other": "Прочее",
}

CATEGORY_ORDER: Dict[str, int] = {key: idx for idx, key in enumerate(CATEGORY_TITLES)}

PROP_NAMES: Dict[str, str] = {
    # tree
    "trunk_base": "Основание ствола",
    "trunk_mid": "Секция ствола",
    "trunk_top": "Верхушка",
    "tree_stump": "Пень",
    "fallen_log": "Бревно",
    "log_section": "Чурбак",
    "root_arch": "Корневая арка",
    "branch_small": "Сук",
    "canopy_cluster": "Крона гиганта",
    "giant_bg_tree_01": "Фоновый гигант 1/2 (25 м)",
    "giant_bg_tree_02": "Фоновый гигант 2/2 (29 м)",
    "forest_backdrop_wall": "Стена леса для горизонта (32 м)",
    # destruction (cut01..cutNN handled dynamically)
    "trunk_stump_base": "Пень-основание с корнями (0…1.30 м)",
    "trunk_chop_ring": "Кольцо рубки 360° + шпилька (24×6, 145 узлов)",
    "trunk_upper_tall": "Верх основания ствола (2.20…8 м)",
    "trunk_lower": "Пень ствола (0…1.8 м)",
    "trunk_upper": "Верх основания ствола (1.8…8 м)",
    "trunk_base_vplug": "Ствол с V-пробкой (2 узла)",
    "trunk_base_socket": "Ствол с V-вырезом",
    "trunk_wedge_plug": "V-образная пробка",
    "chip_debris": "Щепка (частица)",
    "debris_chips": "Щепки",
    "log_piece_short": "Полено",
    "fall_debris": "Обломок ствола",
    # city
    "barrel": "Бочка",
    "crate": "Ящик",
    "fence": "Забор",
    "lamppost": "Фонарь",
    "bench": "Лавка",
    "bollard": "Столбик",
    "cone": "Конус",
    "barrier": "Блок",
    # tools
    "axe_stone": "Каменный топор",
    "axe_iron": "Железный топор",
    "axe_rune": "Рунный топор",
    "axe_double": "Двуручный топор",
    "chainsaw": "Бензопила",
    "chainsaw_pro": "Бензопила про",
    # shop
    "merchant_stand": "Прилавок торговца",
    "tool_stand": "Стенд инструментов",
    "upgrade_pedestal": "Пьедестал улучшения",
    "sign_board": "Вывеска",
    "log_pile_sale": "Штабель на продажу",
    "coin_pile": "Куча монет",
    "log_cart_loaded": "Телега с опилками и брёвнами",
    # nature
    "boulder_mossy": "Мшистый валун",
    "rock_large": "Крупный камень",
    "rock_small": "Маленький камень",
    "mushroom_glow": "Светящийся гриб",
    "mushroom_cluster": "Группа грибов",
    "fern": "Папоротник",
    "bush": "Куст",
    "grass_tuft": "Пучок травы",
    "flower_patch": "Цветы",
    "vine": "Лиана",
    "dead_branch": "Коряга",
    "leaves_pile": "Куча листьев",
    "sapling": "Саженец",
    # nature (Batch F1 — terrain & big nature)
    "rock_outcrop_01": "Скальная гряда 1/3",
    "rock_outcrop_02": "Скальная гряда 2/3",
    "rock_outcrop_03": "Скальная гряда 3/3",
    "cliff_chunk_01": "Скала-уступ 1/2",
    "cliff_chunk_02": "Скала-уступ 2/2",
    "fallen_log_mossy_01": "Бревно с мхом 1/3",
    "fallen_log_mossy_02": "Бревно с мхом 2/3",
    "fallen_log_mossy_03": "Бревно с мхом 3/3",
    "stump_hollow_01": "Пень с дуплом 1/3",
    "stump_hollow_02": "Пень с дуплом 2/3",
    "stump_hollow_03": "Пень с дуплом 3/3",
    "tree_young_01": "Молодое дерево 1/3",
    "tree_young_02": "Молодое дерево 2/3",
    "tree_young_03": "Молодое дерево 3/3",
    "anthill_01": "Муравейник 1/2",
    "anthill_02": "Муравейник 2/2",
    # nature (Batch F2 — accent props)
    "cave_burrow_01": "Нора под корнями 1/2",
    "cave_burrow_02": "Нора под корнями 2/2",
    "glow_flora_01": "Светящееся растение 1/3",
    "glow_flora_02": "Светящееся растение 2/3",
    "glow_flora_03": "Светящееся растение 3/3",
    "berry_bush_01": "Куст с ягодами 1/3",
    "berry_bush_02": "Куст с ягодами 2/3",
    "berry_bush_03": "Куст с ягодами 3/3",
    "reeds_01": "Камыш 1/3",
    "reeds_02": "Камыш 2/3",
    "reeds_03": "Камыш 3/3",
    "stepping_stones_01": "Дорожка из камней 1/3",
    "stepping_stones_02": "Дорожка из камней 2/3",
    "stepping_stones_03": "Дорожка из камней 3/3",
    "mushroom_ring_01": "Грибной круг 1/2",
    "mushroom_ring_02": "Грибной круг 2/2",
    "glow_crystal_cluster": "Светящиеся лесные кристаллы",
    "forest_pond_lily": "Лесной прудик с кувшинками",
    "mossy_stone_bench": "Мшистая скамья-бревно",
    "hollow_log_mushrooms": "Мшистое бревно с грибами",
    # camp
    "tent": "Шатёр",
    "campfire": "Костёр",
    "woodpile": "Поленница",
    "stump_seat": "Колода-стул",
    "workbench": "Верстак",
    "chopping_block_axe": "Колода с топором и дровами",
    "chop_deck_ring": "Помост лесоруба с фонарями (360°)",
    "timber_skid_cradle": "Бревенчатое ложе валки",
    "felling_winch_anchor": "Лебёдка-якорь оттяжки",
    "felling_barrier_sign": "Барьер зоны валки",
    # elf
    "elf_platform": "Круглый настил-балкон",
    "rope_ladder": "Верёвочная лестница",
    "log_bridge": "Мост-бревно",
    "hanging_lantern": "Фонарь на верёвке",
    "elf_wrap_balcony": "Круговая терраса вокруг ствола",
    "elf_house_tree": "Эльфийский домик на дереве",
    "elf_watchtower_pod": "Эльфийская беседка-башенка",
    "elf_rope_bridge": "Подвесной эльфийский мост (14 м)",
    "elf_lantern_bracket": "Фонарь на кронштейне в ствол",
    "elf_spiral_stair": "Винтовая лестница вокруг ствола",
    "elf_arch_gate": "Эльфийская арка-ворота",
    "elf_lamp_post": "Эльфийский фонарный столб",
    "elf_signpost": "Эльфийский указатель дорог",
    "firefly_jar_post": "Столбик с банкой светлячков",
    "elf_shrine_acorn": "Алтарь Золотого Жёлудя",
    # characters (Batch G1)
    "wizard_stand": "Колдун (стоит)",
    "wizard_sit": "Колдун (сидит)",
    "beaver_01": "Бобёр 1/3",
    "beaver_02": "Бобёр 2/3",
    "beaver_03": "Бобёр 3/3",
}

PROP_ORDER: Dict[str, int] = {key: idx for idx, key in enumerate(PROP_NAMES)}
NUMBERED_VARIANT_RE = re.compile(r"^(.+)_(\d+)$")


def read_glb_json(path: Path) -> Dict[str, Any]:
    """Read and parse the JSON chunk from a binary glTF 2.0 (.glb) file."""
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"{path}: file is too small to be a valid GLB")

    magic, version, total_length = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC:
        raise ValueError(f"{path}: invalid GLB magic {magic!r}")
    if version != 2:
        raise ValueError(f"{path}: unsupported glTF version {version}")
    if total_length > len(data):
        raise ValueError(f"{path}: truncated GLB file")

    offset = 12
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<I4s", data, offset)
        chunk_start = offset + 8
        chunk_end = chunk_start + chunk_len
        if chunk_end > len(data):
            raise ValueError(f"{path}: truncated GLB chunk")
        if chunk_type == GLB_CHUNK_JSON:
            return json.loads(data[chunk_start:chunk_end].decode("utf-8"))
        offset = chunk_end

    raise ValueError(f"{path}: JSON chunk not found")


def extract_gltf_metrics(gltf: Dict[str, Any]) -> tuple[int, List[float]]:
    """Compute triangle count and world-space bounding-box dimensions [X, Y, Z] in meters."""
    accessors = gltf.get("accessors", [])
    meshes = gltf.get("meshes", [])
    nodes = gltf.get("nodes", [])

    # Map mesh index -> node translation (accumulating parent translations if any)
    mesh_translations: Dict[int, List[float]] = {}
    parent_map: Dict[int, int] = {}
    for ni, node in enumerate(nodes):
        for ch in node.get("children", []):
            parent_map[int(ch)] = ni

    def _world_translation(ni: int) -> List[float]:
        tx = ty = tz = 0.0
        cur: int | None = ni
        seen: set[int] = set()
        while cur is not None and cur not in seen and 0 <= cur < len(nodes):
            seen.add(cur)
            tr = nodes[cur].get("translation")
            if isinstance(tr, list) and len(tr) >= 3:
                tx += float(tr[0])
                ty += float(tr[1])
                tz += float(tr[2])
            cur = parent_map.get(cur)
        return [tx, ty, tz]

    for ni, node in enumerate(nodes):
        if "mesh" in node:
            mesh_translations[int(node["mesh"])] = _world_translation(ni)

    tris = 0
    min_bounds: List[float] | None = None
    max_bounds: List[float] | None = None

    for mesh_idx, mesh in enumerate(meshes):
        tr = mesh_translations.get(mesh_idx, [0.0, 0.0, 0.0])
        for prim in mesh.get("primitives", []):
            mode = prim.get("mode", 4)
            attributes = prim.get("attributes", {})

            count = 0
            if "indices" in prim:
                idx_acc = accessors[prim["indices"]]
                count = int(idx_acc.get("count", 0))
            elif "POSITION" in attributes:
                pos_acc = accessors[attributes["POSITION"]]
                count = int(pos_acc.get("count", 0))

            if mode == 4:  # TRIANGLES
                tris += count // 3
            elif mode in (5, 6):  # TRIANGLE_STRIP / TRIANGLE_FAN
                tris += max(0, count - 2)

            if "POSITION" in attributes:
                pos_acc = accessors[attributes["POSITION"]]
                acc_min = pos_acc.get("min")
                acc_max = pos_acc.get("max")
                if (
                    isinstance(acc_min, list)
                    and isinstance(acc_max, list)
                    and len(acc_min) >= 3
                    and len(acc_max) >= 3
                ):
                    wmin = [float(acc_min[a]) + tr[a] for a in range(3)]
                    wmax = [float(acc_max[a]) + tr[a] for a in range(3)]
                    if min_bounds is None or max_bounds is None:
                        min_bounds = wmin
                        max_bounds = wmax
                    else:
                        for axis in range(3):
                            min_bounds[axis] = min(min_bounds[axis], wmin[axis])
                            max_bounds[axis] = max(max_bounds[axis], wmax[axis])

    if min_bounds is None or max_bounds is None:
        dims_m = [0.0, 0.0, 0.0]
    else:
        dims_m = [round(max_bounds[i] - min_bounds[i], 2) for i in range(3)]

    return tris, dims_m


def detect_category(glb_path: Path, props_dir: Path) -> str:
    """Derive machine category name from the immediate subfolder inside props/."""
    rel = glb_path.resolve().relative_to(props_dir.resolve())
    if len(rel.parts) >= 2:
        return rel.parts[0].lower()
    return "other"


def detect_author(glb_path: Path, props_dir: Path) -> str:
    """Derive author ID from props/<category>/<author>/<file>.glb (depth >= 3)."""
    rel = glb_path.resolve().relative_to(props_dir.resolve())
    if len(rel.parts) >= 3:
        author = rel.parts[1].strip().lower()
        if author:
            return author
    return DEFAULT_AUTHOR


def author_title(author: str) -> str:
    """Map machine author ID to a human-readable display name."""
    key = author.lower()
    if key in AUTHOR_TITLES:
        return AUTHOR_TITLES[key]
    return author.replace("_", " ").replace("-", " ").strip().title()


def category_title(category: str) -> str:
    """Map machine folder name to a Russian human-readable category title."""
    key = category.lower()
    if key in CATEGORY_TITLES:
        return CATEGORY_TITLES[key]
    return category.replace("_", " ").replace("-", " ").strip().title()


def human_name(stem: str, total_cuts: int = 10) -> str:
    key = stem.lower()
    if key in PROP_NAMES:
        return PROP_NAMES[key]
    m = TRUNK_CUT_RE.match(key)
    if m:
        stage_num = int(m.group(1))
        return f"Ствол — надруб {stage_num}/{total_cuts}"
    mv = NUMBERED_VARIANT_RE.match(key)
    if mv and mv.group(1) in PROP_NAMES:
        return f"{PROP_NAMES[mv.group(1)]} #{int(mv.group(2))}"
    return stem.replace("_", " ").replace("-", " ").strip().title()


def _prop_sort_key(path: Path, props_dir: Path) -> tuple[int, str, int, int, str, str]:
    cat = detect_category(path, props_dir)
    cat_rank = CATEGORY_ORDER.get(cat, len(CATEGORY_ORDER))
    author = detect_author(path, props_dir)
    key = path.stem.lower()
    m = TRUNK_CUT_RE.match(key)
    if m:
        # Cut stages come first inside destruction, sorted numerically 1..N
        return (cat_rank, cat, 0, int(m.group(1)), key, author)
    return (cat_rank, cat, 1, PROP_ORDER.get(key, len(PROP_ORDER)), key, author)


def read_model_json(path: Path) -> Dict[str, Any]:
    """Read glTF JSON from either a .glb binary or a .gltf JSON file."""
    if path.suffix.lower() == ".gltf":
        parsed = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(parsed, dict) or "asset" not in parsed:
            raise ValueError(f"{path}: invalid glTF JSON (missing 'asset')")
        return parsed
    return read_glb_json(path)


def build_manifest(project_root: Path, props_dir: Path) -> List[Dict[str, Any]]:
    raw_glbs = [
        p
        for p in props_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in (".glb", ".gltf")
    ]
    cut_nums = [
        int(m.group(1))
        for p in raw_glbs
        if (m := TRUNK_CUT_RE.match(p.stem.lower())) is not None
    ]
    total_cuts = max(cut_nums) if cut_nums else 10

    glb_files = sorted(raw_glbs, key=lambda p: _prop_sort_key(p, props_dir))

    entries: List[Dict[str, Any]] = []
    root_resolved = project_root.resolve()

    for glb_path in glb_files:
        gltf = read_model_json(glb_path)
        tris, dims_m = extract_gltf_metrics(gltf)
        size_kb = round(glb_path.stat().st_size / 1024.0, 1)
        rel_file = glb_path.resolve().relative_to(root_resolved).as_posix()
        cat = detect_category(glb_path, props_dir)
        author = detect_author(glb_path, props_dir)

        entries.append(
            {
                "name": human_name(glb_path.stem, total_cuts=total_cuts),
                "file": rel_file,
                "category": cat,
                "category_title": category_title(cat),
                "author": author,
                "author_title": author_title(author),
                "tris": tris,
                "size_kb": size_kb,
                "dims_m": dims_m,
            }
        )

    return entries


def main(argv: Sequence[str] | None = None) -> int:
    default_root = Path(__file__).resolve().parent.parent

    parser = argparse.ArgumentParser(
        description="Scan props/<category>/[<author>/]*.glb and build manifest.json for the 3D gallery."
    )
    parser.add_argument(
        "--props-dir",
        type=Path,
        default=default_root / "props",
        help="Root directory with category subfolders containing .glb files (default: props/).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=default_root / "manifest.json",
        help="Output manifest path (default: manifest.json in project root).",
    )
    args = parser.parse_args(argv)

    project_root = args.out.resolve().parent
    entries = build_manifest(project_root, args.props_dir)
    generated = datetime.now().astimezone().isoformat(timespec="seconds")
    manifest = {
        "generated": generated,
        "models": entries,
    }

    args.out.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Manifest written: {args.out} ({len(entries)} models, generated {generated})")
    for item in entries:
        dx, dy, dz = item["dims_m"]
        print(
            f"  - [{item['category_title']:<11}] {item['name']:<22} {item['file']:<38} "
            f"{item['tris']:>5} tris  {item['size_kb']:>5.1f} KB  "
            f"{dx:.2f} × {dy:.2f} × {dz:.2f} м"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
