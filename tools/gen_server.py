#!/usr/bin/env python3
"""Localhost-only HTTP server (127.0.0.1:8100) for the Props Generator Control Panel.

Standard library only (no Flask or third-party packages).
Endpoints:
  GET  /            -> tools/gen_panel.html
  GET  /types       -> JSON whitelist of supported prop types & categories
  POST /generate    -> Run whitelisted generator via subprocess (shell=False), return GLB URL + metrics
  GET  /out/<file>  -> Serve .glb strictly from tools/out/ with Content-Type: model/gltf-binary
  POST /save        -> Copy generated .glb to props/<category>/<name>.glb and rebuild manifest.json
"""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Tuple
from urllib.parse import unquote, urlsplit

TOOLS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TOOLS_DIR.parent
OUT_DIR = TOOLS_DIR / "out"
PROPS_DIR = PROJECT_ROOT / "props"
PANEL_HTML = TOOLS_DIR / "gen_panel.html"
MANIFEST_SCRIPT = TOOLS_DIR / "build_manifest.py"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from build_manifest import extract_gltf_metrics, read_glb_json  # noqa: E402

HOST = "127.0.0.1"  # Strictly localhost only — never 0.0.0.0
PORT = 8100
MAX_BODY_BYTES = 65_536
GEN_TIMEOUT_SEC = 30
STUDS_PER_METER = 3.571

SAFE_IDENT_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
SAFE_OUT_FILE_RE = re.compile(r"^[a-z0-9_-]+\.glb$")

def _nature_params(default_count: int, supports_count: bool = True) -> List[Dict[str, Any]]:
    return [
        {
            "key": "scale",
            "min": 0.5,
            "max": 2.0,
            "step": 0.05,
            "default": 1.0,
            "label_ru": "Масштаб",
            "unit": "×",
            "api_min": 0.25,
            "api_max": 4.0,
        },
        {
            "key": "noise",
            "min": 0.0,
            "max": 1.0,
            "step": 0.05,
            "default": 0.35,
            "label_ru": "Шум формы",
        },
        {
            "key": "count",
            "min": 3,
            "max": 20,
            "step": 1,
            "default": default_count,
            "label_ru": "Число элементов",
            "dimmed": not supports_count,
            "hint_ru": "(не влияет на этот тип)" if not supports_count else "",
            "api_min": 1,
            "api_max": 30,
        },
        {
            "key": "tilt",
            "min": 0,
            "max": 45,
            "step": 1,
            "default": 0,
            "label_ru": "Наклон",
            "unit": "°",
        },
    ]


BEAVER_PARAMS: List[Dict[str, Any]] = [
    {"key": "head_ratio", "min": 0.9, "max": 1.5, "step": 0.02, "default": 1.15, "label_ru": "Голова / тело"},
    {"key": "eye_size", "min": 0.6, "max": 1.6, "step": 0.05, "default": 1.0, "label_ru": "Размер глаз"},
    {"key": "eye_spacing", "min": 0.5, "max": 1.2, "step": 0.05, "default": 0.85, "label_ru": "Расстояние глаз"},
    {"key": "muzzle", "min": 0.0, "max": 0.5, "step": 0.02, "default": 0.0, "label_ru": "Вытянутость морды"},
    {"key": "teeth_len", "min": 0.5, "max": 1.5, "step": 0.05, "default": 1.0, "label_ru": "Длина зубов"},
    {"key": "teeth_gap", "min": 0.0, "max": 0.03, "step": 0.002, "default": 0.008, "label_ru": "Щель между зубами", "unit": " м"},
    {"key": "cheek", "min": 0.0, "max": 1.0, "step": 0.05, "default": 0.5, "label_ru": "Пухлость щёк"},
    {"key": "ear_size", "min": 0.6, "max": 1.6, "step": 0.05, "default": 1.0, "label_ru": "Размер ушей"},
    {"key": "hue_shift", "min": -20, "max": 20, "step": 1, "default": 0, "label_ru": "Сдвиг оттенка меха", "unit": "°"},
]

WIZARD_PARAMS: List[Dict[str, Any]] = [
    {"key": "hat_height", "min": 0.3, "max": 0.7, "step": 0.02, "default": 0.45, "label_ru": "Высота шляпы", "unit": " м"},
    {"key": "hat_brim", "min": 0.5, "max": 0.9, "step": 0.02, "default": 0.62, "label_ru": "Поля шляпы", "unit": " м"},
    {"key": "hat_bend", "min": 0.0, "max": 1.0, "step": 0.05, "default": 0.6, "label_ru": "Загиб шляпы"},
    {"key": "beard_len", "min": 0.2, "max": 0.7, "step": 0.02, "default": 0.45, "label_ru": "Длина бороды"},
    {"key": "beard_width", "min": 0.4, "max": 1.0, "step": 0.02, "default": 0.7, "label_ru": "Ширина бороды"},
    {"key": "nose_size", "min": 0.06, "max": 0.16, "step": 0.005, "default": 0.10, "label_ru": "Размер носа", "unit": " м"},
    {"key": "body_width", "min": 0.4, "max": 0.8, "step": 0.02, "default": 0.55, "label_ru": "Ширина тела", "unit": " м"},
    {"key": "staff_height", "min": 1.2, "max": 2.0, "step": 0.05, "default": 1.75, "label_ru": "Высота посоха", "unit": " м"},
    {"key": "hue_shift", "min": -25, "max": 25, "step": 1, "default": 0, "label_ru": "Сдвиг оттенка мантии", "unit": "°"},
]

# Strict whitelist of supported prop & character types -> generator script + param schema
TYPE_SPECS: List[Dict[str, Any]] = [
    # Персонажи (Batch G1)
    {
        "id": "beaver",
        "label": "Бобёр",
        "script": "make_characters.py",
        "cli_args": ["--type", "beaver"],
        "category": "characters",
        "supports_count": False,
        "params": BEAVER_PARAMS,
    },
    {
        "id": "wizard_stand",
        "label": "Гном-колдун (стоит)",
        "script": "make_characters.py",
        "cli_args": ["--type", "wizard", "--variant", "stand"],
        "category": "characters",
        "supports_count": False,
        "params": WIZARD_PARAMS,
    },
    {
        "id": "wizard_sit",
        "label": "Гном-колдун (сидит)",
        "script": "make_characters.py",
        "cli_args": ["--type", "wizard", "--variant", "sit"],
        "category": "characters",
        "supports_count": False,
        "params": WIZARD_PARAMS,
    },
    # Природа и лагерь
    {
        "id": "rock_small",
        "label": "Маленький камень",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": False,
        "params": _nature_params(6, supports_count=False),
    },
    {
        "id": "rock_medium",
        "label": "Средний камень",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": False,
        "params": _nature_params(6, supports_count=False),
    },
    {
        "id": "boulder_mossy",
        "label": "Мшистый валун",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(6),
    },
    {
        "id": "grass_tuft",
        "label": "Пучок травы",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(14),
    },
    {
        "id": "flower_patch",
        "label": "Цветы",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(5),
    },
    {
        "id": "mushroom_glow",
        "label": "Светящийся гриб",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(9),
    },
    {
        "id": "mushroom_cluster",
        "label": "Группа грибов",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(6),
    },
    {
        "id": "fern",
        "label": "Папоротник",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(7),
    },
    {
        "id": "bush",
        "label": "Куст",
        "script": "make_nature.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(10),
    },
    {
        "id": "leaves_pile",
        "label": "Куча листьев",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(16),
    },
    {
        "id": "dead_branch",
        "label": "Коряга",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(12),
    },
    {
        "id": "sapling",
        "label": "Саженец",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(10),
    },
    {
        "id": "vine",
        "label": "Лиана",
        "script": "make_nature2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(10),
    },
    {
        "id": "campfire",
        "label": "Костёр",
        "script": "make_camp.py",
        "category": "camp",
        "supports_count": True,
        "params": _nature_params(9),
    },
    {
        "id": "stump_seat",
        "label": "Колода-стул",
        "script": "make_camp.py",
        "category": "camp",
        "supports_count": False,
        "params": _nature_params(6, supports_count=False),
    },
    # Batch F1 — крупные элементы окружения фэнтези-леса
    {
        "id": "rock_outcrop",
        "label": "Скальная гряда",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(6),
    },
    {
        "id": "cliff_chunk",
        "label": "Скала-уступ",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(9),
    },
    {
        "id": "fallen_log_mossy",
        "label": "Бревно с мхом",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(4),
    },
    {
        "id": "stump_hollow",
        "label": "Пень с дуплом",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(3),
    },
    {
        "id": "tree_young",
        "label": "Молодое дерево",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(11),
    },
    {
        "id": "anthill",
        "label": "Муравейник",
        "script": "make_nature_f1.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(7),
    },
    # Batch F2 — акцентные элементы окружения фэнтези-леса
    {
        "id": "cave_burrow",
        "label": "Нора под корнями",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(4),
    },
    {
        "id": "glow_flora",
        "label": "Светящееся растение",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(4),
    },
    {
        "id": "berry_bush",
        "label": "Куст с ягодами",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(16),
    },
    {
        "id": "reeds",
        "label": "Камыш",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(15),
    },
    {
        "id": "stepping_stones",
        "label": "Дорожка из камней",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(6),
    },
    {
        "id": "mushroom_ring",
        "label": "Грибной круг",
        "script": "make_nature_f2.py",
        "category": "nature",
        "supports_count": True,
        "params": _nature_params(8),
    },
]

TYPE_WHITELIST: Dict[str, Dict[str, Any]] = {spec["id"]: spec for spec in TYPE_SPECS}
for _base_id, _n_var in (
    ("rock_outcrop", 3),
    ("cliff_chunk", 2),
    ("fallen_log_mossy", 3),
    ("stump_hollow", 3),
    ("tree_young", 3),
    ("anthill", 2),
    ("cave_burrow", 2),
    ("glow_flora", 3),
    ("berry_bush", 3),
    ("reeds", 3),
    ("stepping_stones", 3),
    ("mushroom_ring", 2),
):
    _base_spec = TYPE_WHITELIST[_base_id]
    for _vi in range(1, _n_var + 1):
        TYPE_WHITELIST[f"{_base_id}_{_vi:02d}"] = _base_spec

CATEGORIES: List[Dict[str, str]] = [
    {"id": "characters", "label": "Персонажи (characters)"},
    {"id": "nature", "label": "Природа (nature)"},
    {"id": "camp", "label": "Лагерь (camp)"},
    {"id": "tree", "label": "Дерево (tree)"},
    {"id": "shop", "label": "Магазин (shop)"},
    {"id": "city", "label": "Город (city)"},
    {"id": "tools", "label": "Инструменты (tools)"},
    {"id": "destruction", "label": "Разрушение (destruction)"},
    {"id": "other", "label": "Прочее (other)"},
]


def _parse_int(value: Any, field: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Поле '{field}' должно быть целым числом.")
    if value < lo or value > hi:
        raise ValueError(f"Поле '{field}' вне допустимых пределов ({lo}..{hi}).")
    return value


def _parse_float(value: Any, field: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Поле '{field}' должно быть числом.")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"Поле '{field}' должно быть конечным числом.")
    if fval < lo or fval > hi:
        raise ValueError(f"Поле '{field}' вне допустимых пределов ({lo}..{hi}).")
    return fval


def _validate_ident(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"Поле '{field}' должно быть строкой.")
    cleaned = value.strip().lower()
    if not SAFE_IDENT_RE.fullmatch(cleaned):
        raise ValueError(
            f"Поле '{field}' должно содержать только латиницу a-z, цифры 0-9, '_' или '-' (длина 1..32)."
        )
    return cleaned


def _out_filename(prop_type: str, seed: int) -> str:
    return f"{prop_type}_{seed}.glb"


def _resolve_out_file(filename: str) -> Path | None:
    if not filename or "/" in filename or "\\" in filename or ".." in filename or "\x00" in filename:
        return None
    if not SAFE_OUT_FILE_RE.fullmatch(filename):
        return None
    out_root = OUT_DIR.resolve()
    candidate = (out_root / filename).resolve()
    if candidate.parent != out_root:
        return None
    return candidate


def _public_param(p: Dict[str, Any]) -> Dict[str, Any]:
    item: Dict[str, Any] = {
        "key": p["key"],
        "min": p["min"],
        "max": p["max"],
        "step": p["step"],
        "default": p["default"],
        "label_ru": p["label_ru"],
    }
    if "unit" in p:
        item["unit"] = p["unit"]
    if p.get("dimmed"):
        item["dimmed"] = True
    if p.get("hint_ru"):
        item["hint_ru"] = p["hint_ru"]
    return item


def _parse_type_params(spec: Dict[str, Any], raw_params: Dict[str, Any]) -> Dict[str, Any]:
    resolved: Dict[str, Any] = {}
    for p in spec["params"]:
        key = p["key"]
        lo = p.get("api_min", p["min"])
        hi = p.get("api_max", p["max"])
        is_int = isinstance(p["step"], int) and isinstance(p["default"], int)
        raw_val = raw_params.get(key, p["default"])
        if raw_val is None:
            raw_val = p["default"]
        if is_int:
            if isinstance(raw_val, float) and math.isfinite(raw_val) and raw_val.is_integer():
                raw_val = int(raw_val)
            resolved[key] = _parse_int(raw_val, key, int(lo), int(hi))
        else:
            fval = _parse_float(raw_val, key, float(lo) - 1e-9, float(hi) + 1e-9)
            resolved[key] = max(float(lo), min(float(hi), fval))
    return resolved


def _run_generator(
    prop_type: str,
    seed: int,
    params: Dict[str, Any],
) -> Tuple[Path, str]:
    spec = TYPE_WHITELIST[prop_type]
    script_path = (TOOLS_DIR / spec["script"]).resolve()
    if script_path.parent != TOOLS_DIR.resolve() or not script_path.is_file():
        raise RuntimeError(f"Скрипт генератора не найден: {spec['script']}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    filename = _out_filename(prop_type, seed)
    out_path = _resolve_out_file(filename)
    if out_path is None:
        raise ValueError("Некорректное имя выходного файла.")

    base_cli = list(spec["cli_args"]) if "cli_args" in spec else ["--type", prop_type]
    cmd: List[str] = [
        sys.executable,
        str(script_path),
        *base_cli,
        "--seed",
        str(seed),
    ]
    for p in spec["params"]:
        key = p["key"]
        if key not in params or params[key] is None:
            continue
        flag = "--" + key.replace("_", "-")
        val = params[key]
        if isinstance(val, int) and not isinstance(val, bool):
            cmd.extend([flag, str(val)])
        else:
            cmd.extend([flag, f"{float(val):.4f}"])
    cmd.extend(["--out", str(out_path)])

    proc = subprocess.run(
        cmd,
        cwd=str(PROJECT_ROOT),
        shell=False,
        capture_output=True,
        text=True,
        timeout=GEN_TIMEOUT_SEC,
        check=False,
    )
    if proc.returncode != 0 or not out_path.is_file():
        err_detail = (proc.stderr or proc.stdout or "").strip()
        if len(err_detail) > 400:
            err_detail = err_detail[-400:]
        raise RuntimeError(f"Генератор завершился с ошибкой (код {proc.returncode}): {err_detail}")

    return out_path, filename


class GenPanelHandler(BaseHTTPRequestHandler):
    server_version = "PropsGenServer/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        sys.stderr.write(f"[gen_server] {self.address_string()} - {format % args}\n")

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: Dict[str, Any]) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, raw, "application/json; charset=utf-8")

    def _read_json_body(self) -> Dict[str, Any]:
        length_header = self.headers.get("Content-Length")
        if length_header is None:
            raise ValueError("Отсутствует тело JSON-запроса.")
        try:
            length = int(length_header)
        except ValueError as exc:
            raise ValueError("Некорректный заголовок Content-Length.") from exc
        if length <= 0 or length > MAX_BODY_BYTES:
            raise ValueError(f"Размер запроса должен быть от 1 до {MAX_BODY_BYTES} байт.")
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Некорректный JSON в теле запроса.") from exc
        if not isinstance(data, dict):
            raise ValueError("Ожидался JSON-объект.")
        return data

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            if not PANEL_HTML.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Файл gen_panel.html не найден."})
                return
            self._send_bytes(HTTPStatus.OK, PANEL_HTML.read_bytes(), "text/html; charset=utf-8")
            return

        if path == "/types":
            public_types = [
                {
                    "id": s["id"],
                    "label": s["label"],
                    "category": s["category"],
                    "supports_count": s.get("supports_count", False),
                    "defaults": {p["key"]: p["default"] for p in s["params"]},
                    "params": [_public_param(p) for p in s["params"]],
                }
                for s in TYPE_SPECS
            ]
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "types": public_types,
                    "categories": CATEGORIES,
                },
            )
            return

        if path.startswith("/out/"):
            raw_rel = path[len("/out/"):]
            filename = unquote(raw_rel)
            # Double-check raw path too (blocks encoded %2e%2e or %2f)
            if ".." in raw_rel or "/" in raw_rel or "\\" in raw_rel:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Доступ запрещён."})
                return
            target = _resolve_out_file(filename)
            if target is None:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Недопустимое имя файла."})
                return
            if not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Файл не найден."})
                return
            self._send_bytes(HTTPStatus.OK, target.read_bytes(), "model/gltf-binary")
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Маршрут не найден."})

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path

        if path == "/generate":
            self._handle_generate()
            return

        if path == "/save":
            self._handle_save()
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Маршрут не найден."})

    def _handle_generate(self) -> None:
        try:
            body = self._read_json_body()
            prop_type = body.get("type")
            if not isinstance(prop_type, str) or prop_type not in TYPE_WHITELIST:
                raise ValueError("Недопустимый тип модели (отсутствует в белом списке).")

            seed = _parse_int(body.get("seed", 0), "seed", -999_999_999, 999_999_999)
            params = body.get("params", {})
            if params is None:
                params = {}
            if not isinstance(params, dict):
                raise ValueError("Поле 'params' должно быть JSON-объектом.")

            spec = TYPE_WHITELIST[prop_type]
            resolved_params = _parse_type_params(spec, params)
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        try:
            out_path, filename = _run_generator(prop_type, seed, resolved_params)
            gltf = read_glb_json(out_path)
            tris, dims_m = extract_gltf_metrics(gltf)
            dims_studs = [round(d * STUDS_PER_METER, 2) for d in dims_m]
        except subprocess.TimeoutExpired:
            self._send_json(
                HTTPStatus.GATEWAY_TIMEOUT,
                {"ok": False, "error": "Генератор превысил время ожидания."},
            )
            return
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return

        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "glb_url": f"/out/{filename}",
                "tris": tris,
                "dims_m": dims_m,
                "dims_studs": dims_studs,
                "seed": seed,
                "params": resolved_params,
            },
        )

    def _handle_save(self) -> None:
        try:
            body = self._read_json_body()
            prop_type = body.get("type")
            if not isinstance(prop_type, str) or prop_type not in TYPE_WHITELIST:
                raise ValueError("Недопустимый тип модели.")

            seed = _parse_int(body.get("seed"), "seed", -999_999_999, 999_999_999)
            name = _validate_ident(body.get("name"), "name")
            category = _validate_ident(body.get("category"), "category")
            overwrite_raw = body.get("overwrite", False)
            if not isinstance(overwrite_raw, bool):
                raise ValueError("Поле 'overwrite' должно быть булевым (true/false).")
            overwrite = overwrite_raw
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        src_path = _resolve_out_file(_out_filename(prop_type, seed))
        if src_path is None or not src_path.is_file():
            self._send_json(
                HTTPStatus.NOT_FOUND,
                {
                    "ok": False,
                    "error": "Сначала сгенерируйте модель с этим типом и сидом.",
                },
            )
            return

        props_root = PROPS_DIR.resolve()
        dest_dir = (props_root / category).resolve()
        dest_path = (dest_dir / f"{name}.glb").resolve()
        if dest_dir.parent != props_root or dest_path.parent != dest_dir:
            self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Недопустимый путь сохранения."})
            return

        if dest_path.exists() and not overwrite:
            rel_dest = dest_path.relative_to(PROJECT_ROOT.resolve()).as_posix()
            self._send_json(
                HTTPStatus.CONFLICT,
                {
                    "ok": False,
                    "exists": True,
                    "path": rel_dest,
                    "error": f"Файл {rel_dest} уже существует. Перезаписать?",
                },
            )
            return

        try:
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dest_path)

            proc = subprocess.run(
                [sys.executable, str(MANIFEST_SCRIPT)],
                cwd=str(PROJECT_ROOT),
                shell=False,
                capture_output=True,
                text=True,
                timeout=GEN_TIMEOUT_SEC,
                check=False,
            )
            if proc.returncode != 0:
                err_detail = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"Ошибка build_manifest.py: {err_detail}")
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
            return

        rel_dest = dest_path.relative_to(PROJECT_ROOT.resolve()).as_posix()
        self._send_json(
            HTTPStatus.OK,
            {
                "ok": True,
                "path": rel_dest,
                "message": f"Сохранено в {rel_dest} и обновлён manifest.json",
            },
        )


class LocalhostHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    server = LocalhostHTTPServer((HOST, PORT), GenPanelHandler)
    print(f"Пульт генератора запущен: http://localhost:{PORT} (только {HOST})")
    print("Для остановки нажмите Ctrl+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановка сервера…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
