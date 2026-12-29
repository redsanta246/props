#!/usr/bin/env python3
"""Procedural low-poly fantasy forest nature generator (Batch C1) for giant-tree game.

Generates 7 watertight, flat-shaded .glb nature props with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, and origin (0, 0, 0) at the
CENTER OF THE BASE (min Y = 0.0, centered in X and Z):

  1) boulder_mossy    — Мшистый валун (2.20 × 1.60 × 1.80 м, ~1200 tris)
  2) rock_large       — Крупный камень (1.40 × 1.00 × 1.20 м, ~600 tris)
  3) rock_small       — Маленький камень (0.55 × 0.40 × 0.50 м, ~250 tris)
  4) mushroom_glow    — Светящийся гриб (ножка Ø0.14 × 0.40 м, шляпка Ø0.50 м, ~400 tris)
  5) mushroom_cluster — Группа грибов (6 шт, 0.15–0.45 м, база Ø0.80 м, ~700 tris)
  6) fern             — Папоротник (7 зазубренных листьев, 1.20 × 0.70 м, ~1000 tris)
  7) bush             — Куст (1.60 × 1.20 × 1.60 м, 10 комков листвы, ~1100 tris)

Reuses MeshBuilder, glTF 2.0 binary exporter, and math helpers from make_prop.py.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import struct
import sys
from collections import defaultdict, deque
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

# ---------------------------------------------------------------------------
# Fantasy Forest Nature Palette (sRGB hex -> linear RGB for glTF COLOR_0)
# Stone: #7A7A72 / #8C8C84 | Moss: #4E6B3A / #5F8046
# Foliage: #3F6B3A / #57874A | Grass: #5C8A47
# Mushrooms: Cap #C8553D or Glow Turquoise #3FD2C7 | Stem #E8DFC8
# ---------------------------------------------------------------------------

NATURE_PALETTE: Dict[str, ColorRGB] = {
    # Stone grays
    "stone_deep": hex_to_linear("#61615A"),
    "stone_dark": hex_to_linear("#7A7A72"),
    "stone_mid": hex_to_linear("#83837B"),
    "stone_light": hex_to_linear("#8C8C84"),
    "stone_hi": hex_to_linear("#9C9C93"),
    # Moss greens
    "moss_deep": hex_to_linear("#3E562E"),
    "moss_dark": hex_to_linear("#4E6B3A"),
    "moss_light": hex_to_linear("#5F8046"),
    "moss_hi": hex_to_linear("#6E9152"),
    # Foliage greens
    "foliage_deep": hex_to_linear("#31542D"),
    "foliage_dark": hex_to_linear("#3F6B3A"),
    "foliage_mid": hex_to_linear("#4B7942"),
    "foliage_light": hex_to_linear("#57874A"),
    "foliage_hi": hex_to_linear("#689B58"),
    # Grass
    "grass_dark": hex_to_linear("#497238"),
    "grass_main": hex_to_linear("#5C8A47"),
    "grass_light": hex_to_linear("#6FA056"),
    # Earth / bark / woody stems
    "wood_deep": hex_to_linear("#3E2D20"),
    "wood_dark": hex_to_linear("#523C2B"),
    "wood_mid": hex_to_linear("#664C37"),
    # Red-brown mushrooms
    "cap_red_deep": hex_to_linear("#9B3D29"),
    "cap_red_dark": hex_to_linear("#B34932"),
    "cap_red_main": hex_to_linear("#C8553D"),
    "cap_red_light": hex_to_linear("#DA6A51"),
    "gill_warm": hex_to_linear("#D6C7AA"),
    "gill_shaded": hex_to_linear("#BFA988"),
    # Glowing turquoise mushroom
    "glow_deep": hex_to_linear("#165252"),
    "glow_speck": hex_to_linear("#1E6866"),
    "glow_dark": hex_to_linear("#29A49B"),
    "glow_main": hex_to_linear("#3FD2C7"),
    "glow_hi": hex_to_linear("#62EAE0"),
    "glow_gill": hex_to_linear("#2BA9A0"),
    # Mushroom stems
    "stem_base": hex_to_linear("#C2B59B"),
    "stem_shaded": hex_to_linear("#D8CEB5"),
    "stem_main": hex_to_linear("#E8DFC8"),
    "stem_hi": hex_to_linear("#F2EBDA"),
}


# ---------------------------------------------------------------------------
# Deterministic Noise & Math Helpers
# ---------------------------------------------------------------------------

def _hash(i: float, seed: float = 0.0) -> float:
    """Deterministic value in [-1, 1]."""
    x = math.sin(i * 127.1 + seed * 311.7) * 43758.5453123
    return (x - math.floor(x)) * 2.0 - 1.0


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = _clamp((x - edge0) / max(1e-9, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _trig_noise3(p: Vec3, seed: float = 0.0) -> float:
    """Smooth, deterministic multi-octave 3D pseudo-noise in approximately [-1, 1]."""
    x, y, z = p
    s1 = seed * 1.37
    s2 = seed * 2.91 + 4.1
    n1 = (
        math.sin(x * 2.3 + y * 1.7 + s1) * math.cos(z * 2.1 - x * 1.3 + s2)
        + 0.65 * math.sin(y * 3.7 - z * 2.9 + s2) * math.cos(x * 3.1 + y * 1.9 - s1)
    )
    n2 = (
        0.35 * math.sin(x * 5.9 + z * 4.7 - s1 * 1.5)
        * math.cos(y * 5.3 - x * 4.1 + s2 * 0.7)
    )
    return (n1 + n2) / 2.0


def _recompute_flat_normals(m: MeshBuilder) -> None:
    """Recompute exact per-triangle flat normals."""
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


def scale_mesh_uniform(
    m: MeshBuilder,
    factor: float,
    center_xz: bool = True,
) -> None:
    """Uniformly scale mesh by `factor`, ground min_y=0, center XZ, and recompute normals."""
    bmin, bmax = m.bounds()
    cx = 0.5 * (bmin[0] + bmax[0]) if center_xz else 0.0
    cz = 0.5 * (bmin[2] + bmax[2]) if center_xz else 0.0
    y0 = bmin[1]
    s = max(1e-4, float(factor))
    m.positions = [
        ((p[0] - cx) * s, (p[1] - y0) * s, (p[2] - cz) * s)
        for p in m.positions
    ]
    _recompute_flat_normals(m)


def scale_mesh_to_dims(
    m: MeshBuilder,
    target_x: float | None = None,
    target_y: float | None = None,
    target_z: float | None = None,
    center_xz: bool = True,
) -> None:
    """Scale mesh cleanly to hit target dimensions, ground min_y=0, and recompute flat normals."""
    bmin, bmax = m.bounds()
    dx = bmax[0] - bmin[0]
    dy = bmax[1] - bmin[1]
    dz = bmax[2] - bmin[2]
    sx = (target_x / dx) if (target_x is not None and dx > 1e-9) else 1.0
    sy = (target_y / dy) if (target_y is not None and dy > 1e-9) else 1.0
    sz = (target_z / dz) if (target_z is not None and dz > 1e-9) else 1.0

    cx = 0.5 * (bmin[0] + bmax[0]) if center_xz else 0.0
    cz = 0.5 * (bmin[2] + bmax[2]) if center_xz else 0.0
    y0 = bmin[1]

    m.positions = [
        ((p[0] - cx) * sx, (p[1] - y0) * sy, (p[2] - cz) * sz)
        for p in m.positions
    ]
    _recompute_flat_normals(m)


# ---------------------------------------------------------------------------
# Isotropic Geodesic Polyhedra (Watertight, Zero Pole Pinching)
# ---------------------------------------------------------------------------

def _base_icosahedron() -> Tuple[List[Vec3], List[Tuple[int, int, int]]]:
    """Unit icosahedron: 12 vertices, 20 outward-CCW triangles."""
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    raw_verts = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    verts = [v_norm((float(x), float(y), float(z))) for x, y, z in raw_verts]
    raw_faces = [
        (0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11),
        (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
        (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9),
        (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1),
    ]
    faces: List[Tuple[int, int, int]] = []
    for a, b, c in raw_faces:
        va, vb, vc = verts[a], verts[b], verts[c]
        centroid = v_add(v_add(va, vb), vc)
        if v_dot(v_cross(v_sub(vb, va), v_sub(vc, va)), centroid) < 0.0:
            faces.append((a, c, b))
        else:
            faces.append((a, b, c))
    return verts, faces


def _base_pentakis_dodecahedron() -> Tuple[List[Vec3], List[Tuple[int, int, int]]]:
    """Unit pentakis dodecahedron (dual-triangulated icosahedron): 32 vertices, 60 outward-CCW tris."""
    ico_v, ico_f = _base_icosahedron()
    # 12 icosahedron vertices (indices 0..11) + 20 icosahedron face centroids (indices 12..31)
    verts: List[Vec3] = list(ico_v)
    for a, b, c in ico_f:
        centroid = v_norm(v_add(v_add(ico_v[a], ico_v[b]), ico_v[c]))
        verts.append(centroid)

    # Map each directed edge of icosahedron to its face index
    edge_to_face: Dict[Tuple[int, int], int] = {}
    for fi, (a, b, c) in enumerate(ico_f):
        edge_to_face[(a, b)] = fi
        edge_to_face[(b, c)] = fi
        edge_to_face[(c, a)] = fi

    # For each undirected icosahedron edge (u, v) shared by faces f_left and f_right,
    # add the two triangles (u, centroid(f_left), centroid(f_right)) and (v, centroid(f_right), centroid(f_left)).
    # 30 edges × 2 = 60 triangles!
    faces: List[Tuple[int, int, int]] = []
    seen_edges = set()
    for (u, v), f_uv in edge_to_face.items():
        key = (min(u, v), max(u, v))
        if key in seen_edges:
            continue
        seen_edges.add(key)
        f_vu = edge_to_face[(v, u)]
        c_uv = 12 + f_uv
        c_vu = 12 + f_vu
        for tri in ((u, c_uv, c_vu), (v, c_vu, c_uv)):
            a, b, c = tri
            va, vb, vc = verts[a], verts[b], verts[c]
            ctr = v_add(v_add(va, vb), vc)
            if v_dot(v_cross(v_sub(vb, va), v_sub(vc, va)), ctr) < 0.0:
                faces.append((a, c, b))
            else:
                faces.append((a, b, c))
    return verts, faces


def build_geodesic_unit(
    base: str,
    freq: int,
) -> Tuple[List[Vec3], List[Tuple[int, int, int]]]:
    """Subdivide base polyhedron ('ico' -> 20*freq^2 tris, 'pentakis' -> 60*freq^2 tris).

    Vertices along shared edges are strictly deduplicated so any vertex deformation
    produces a 100% manifold, watertight closed mesh with zero boundary edges.
    """
    base_v, base_f = _base_icosahedron() if base == "ico" else _base_pentakis_dodecahedron()
    k = max(1, freq)
    if k == 1:
        return base_v, base_f

    vert_map: Dict[Tuple[int, int, int], int] = {}
    out_verts: List[Vec3] = []
    out_faces: List[Tuple[int, int, int]] = []

    def get_vert(p: Vec3) -> int:
        pn = v_norm(p)
        key = (round(pn[0] * 100000), round(pn[1] * 100000), round(pn[2] * 100000))
        idx = vert_map.get(key)
        if idx is None:
            idx = len(out_verts)
            out_verts.append(pn)
            vert_map[key] = idx
        return idx

    for ia, ib, ic in base_f:
        va, vb, vc = base_v[ia], base_v[ib], base_v[ic]
        grid: Dict[Tuple[int, int], int] = {}
        for i in range(k + 1):
            for j in range(k + 1 - i):
                w0 = (k - i - j) / k
                w1 = i / k
                w2 = j / k
                px = w0 * va[0] + w1 * vb[0] + w2 * vc[0]
                py = w0 * va[1] + w1 * vb[1] + w2 * vc[1]
                pz = w0 * va[2] + w1 * vb[2] + w2 * vc[2]
                grid[(i, j)] = get_vert((px, py, pz))

        for i in range(k):
            for j in range(k - i):
                v00 = grid[(i, j)]
                v10 = grid[(i + 1, j)]
                v01 = grid[(i, j + 1)]
                out_faces.append((v00, v10, v01))
                if i + j < k - 1:
                    v11 = grid[(i + 1, j + 1)]
                    out_faces.append((v10, v11, v01))

    # Enforce outward CCW on all subdivided triangles
    checked: List[Tuple[int, int, int]] = []
    for a, b, c in out_faces:
        va, vb, vc = out_verts[a], out_verts[b], out_verts[c]
        ctr = v_add(v_add(va, vb), vc)
        if v_dot(v_cross(v_sub(vb, va), v_sub(vc, va)), ctr) < 0.0:
            checked.append((a, c, b))
        else:
            checked.append((a, b, c))
    return out_verts, checked


def add_sculpted_geodesic(
    m: MeshBuilder,
    base: str,
    freq: int,
    deform_fn: Callable[[Vec3], Vec3],
    color_fn: Callable[[Vec3, Vec3, int], ColorRGB],
) -> None:
    """Emit a watertight deformed geodesic mesh into MeshBuilder `m`.

    `deform_fn(unit_dir)` returns the final 3D position for each shared vertex.
    `color_fn(face_center, face_normal, tri_idx)` returns the flat face color.
    """
    unit_verts, faces = build_geodesic_unit(base, freq)
    world_verts = [deform_fn(d) for d in unit_verts]
    for ti, (a, b, c) in enumerate(faces):
        v0, v1, v2 = world_verts[a], world_verts[b], world_verts[c]
        fn = v_norm(v_cross(v_sub(v1, v0), v_sub(v2, v0)))
        fc = (
            (v0[0] + v1[0] + v2[0]) / 3.0,
            (v0[1] + v1[1] + v2[1]) / 3.0,
            (v0[2] + v1[2] + v2[2]) / 3.0,
        )
        col = color_fn(fc, fn, ti)
        m.add_tri(v0, v1, v2, col)


def _clip_rock_radius(
    d: Vec3,
    planes: Sequence[Tuple[Vec3, float]],
    smoothness: float = 0.06,
) -> float:
    """Compute ray distance along unit direction `d` inside a smooth-clipped convex rock hull.

    Each plane is `(outward_unit_normal, distance_from_origin)`.
    Using smooth-min over plane intersection distances produces crisp, faceted rock
    cleavage planes with naturally beveled edges and zero self-intersections!
    """
    r_best = 1e6
    for pn, dist in planes:
        denom = v_dot(d, pn)
        if denom > 0.08:
            r_hit = dist / denom
            if r_best > 1e5:
                r_best = r_hit
            else:
                # Polynomial smooth-minimum for crisp rock bevels
                h = max(smoothness - abs(r_best - r_hit), 0.0) / max(smoothness, 1e-6)
                r_best = min(r_best, r_hit) - h * h * smoothness * 0.25
    return min(r_best, 1.5)


def _add_moss_blob(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    yaw: float,
    pitch: float,
    roll: float,
    seed: float,
    freq: int = 2,
    clamp_min_y: float = 0.0,
) -> None:
    """Add a closed, organic low-poly 3D moss cushion (icosahedron freq=2 -> 80 tris)."""
    rx, ry, rz = radii

    def deform(d: Vec3) -> Vec3:
        n = _trig_noise3((d[0] * 1.4, d[1] * 1.4, d[2] * 1.4), seed)
        bump = 1.0 + 0.16 * n
        # Slightly flattened underside, pillowy domed top
        sy = ry * (0.55 if d[1] < 0.0 else 1.05)
        lx = d[0] * rx * bump
        ly = d[1] * sy * (1.0 + 0.10 * n)
        lz = d[2] * rz * bump
        p = rot_z((lx, ly, lz), roll)
        p = rot_x(p, pitch)
        p = rot_y(p, yaw)
        px, py, pz = v_add(center, p)
        if py < clamp_min_y:
            py = clamp_min_y
        return (px, py, pz)

    def color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if fn[1] > 0.62:
            return NATURE_PALETTE["moss_hi"] if ti % 3 == 0 else NATURE_PALETTE["moss_light"]
        if fn[1] > 0.10:
            return NATURE_PALETTE["moss_light"] if ti % 2 == 0 else NATURE_PALETTE["moss_dark"]
        return NATURE_PALETTE["moss_deep"]

    add_sculpted_geodesic(m, "ico", freq, deform, color)


def _perturb_rock_planes(
    raw_planes: Sequence[Tuple[Vec3, float]],
    seed: int,
    noise: float,
) -> List[Tuple[Vec3, float]]:
    """Perturb and rotate non-bottom cleavage planes deterministically by seed and noise."""
    if seed == 0 and abs(noise - 0.35) < 1e-6:
        return [(v_norm(n), dist) for n, dist in raw_planes]
    rng = random.Random(seed * 7919 + 17)
    yaw = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.0
    j_ang = 0.14 + 0.28 * _clamp(noise, 0.0, 1.0)
    j_dist = 0.06 + 0.14 * _clamp(noise, 0.0, 1.0)
    out: List[Tuple[Vec3, float]] = []
    for idx, (n, dist) in enumerate(raw_planes):
        if idx == 0 and n[1] < -0.9:
            out.append((v_norm(n), dist))
            continue
        nx, ny, nz = rot_y(v_norm(n), yaw)
        if seed != 0:
            nx += rng.uniform(-j_ang, j_ang)
            ny += rng.uniform(-j_ang * 0.65, j_ang * 0.65)
            nz += rng.uniform(-j_ang, j_ang)
            d_eff = dist * rng.uniform(1.0 - j_dist, 1.0 + j_dist)
        else:
            d_eff = dist
        out.append((v_norm((nx, ny, nz)), max(0.32, d_eff)))
    return out


# ---------------------------------------------------------------------------
# 1) boulder_mossy — Крупный мшистый валун (2.20 × 1.60 × 1.80 м, ~1200 tris)
# ---------------------------------------------------------------------------

def make_boulder_mossy(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """1) Large mossy forest boulder: 2.20 × 1.60 × 1.80 m, irregular sculpted shape
    with 5–6 large cleavage planes and 3D moss patches draped across top (~1200 tris)."""
    m = MeshBuilder("BoulderMossy")
    rng = random.Random(seed * 101 + 7)
    n_clamped = _clamp(noise, 0.0, 1.0)
    noise_mul = _lerp(0.15, 2.3, n_clamped)
    seed_f = 1.7 + seed * 3.13
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.45
    lean_k = math.sin(tilt_rad) * 0.62

    # 6 major rock cleavage planes + grounded flat bottom plane (asymmetric natural boulder)
    raw_planes = [
        ((0.0, -1.0, 0.0), 0.56),        # Broad flat grounded base
        ((0.18, 0.94, 0.28), 0.84),      # Broad tilted top-front mossy slab
        ((-0.52, 0.78, -0.35), 0.82),    # Secondary upper-left shoulder slab
        ((0.92, 0.22, 0.32), 0.98),      # Steep right-front rock face
        ((-0.88, 0.15, 0.45), 0.94),     # Broad left-front flank
        ((0.12, 0.28, -0.95), 0.86),     # Steep rear cliff face
        ((0.25, 0.18, 0.95), 0.88),      # Front angled face
    ]
    planes = _perturb_rock_planes(raw_planes, seed, n_clamped)
    smooth_val = _lerp(0.12, 0.03, n_clamped)

    # Pre-ellipsoidal proportions matching 2.20 : 1.60 : 1.80
    ax = 1.12 * (rng.uniform(0.90, 1.12) if seed != 0 else 1.0)
    ay = 0.86 * (rng.uniform(0.88, 1.14) if seed != 0 else 1.0)
    az = 0.92 * (rng.uniform(0.90, 1.12) if seed != 0 else 1.0)

    def boulder_deform(d: Vec3) -> Vec3:
        r = _clip_rock_radius(d, planes, smoothness=smooth_val)
        chip = 0.055 * noise_mul * _trig_noise3((d[0] * 1.9, d[1] * 2.2, d[2] * 1.9), seed=seed_f)
        ledge = 0.032 * noise_mul * math.sin(d[1] * 5.2 + d[0] * 1.6 + seed * 0.7)
        r_eff = max(0.25, r + chip + ledge)
        x = d[0] * r_eff * ax
        y = d[1] * r_eff * ay + 0.50
        z = d[2] * r_eff * az
        x += 0.09 * math.sin(y * 1.8 + seed * 0.5) - 0.06 * (z * z)
        if y < 0.0:
            y = 0.0
        if lean_k > 1e-4 and y > 0.12:
            lift = (y - 0.12) * lean_k
            x += math.cos(tilt_az) * lift
            z += math.sin(tilt_az) * lift
        return (x, y, z)

    moss_patches = [
        (0.15, 0.95, 0.22),
        (-0.48, 0.82, -0.25),
        (0.52, 0.72, -0.18),
        (-0.22, 0.74, 0.52),
    ]
    if seed != 0:
        moss_yaw = rng.uniform(0.0, 2.0 * math.pi)
        moss_patches = [rot_y(mp, moss_yaw) for mp in moss_patches]

    def boulder_color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        d_approx = v_norm((fc[0], max(0.0, fc[1] - 0.5), fc[2]))
        patch_score = max(v_dot(d_approx, v_norm(mp)) for mp in moss_patches)
        n_var = _trig_noise3((fc[0] * 2.5, fc[1] * 2.5, fc[2] * 2.5), seed=4.2 + seed * 1.7)

        if fn[1] > 0.54 and (patch_score + 0.14 * n_var) > 0.74:
            if fn[1] > 0.80 and n_var > 0.05:
                return NATURE_PALETTE["moss_light"]
            return NATURE_PALETTE["moss_dark"]

        if fc[1] < 0.20 or fn[1] < -0.15:
            return NATURE_PALETTE["stone_deep"]
        if fn[1] > 0.58:
            return NATURE_PALETTE["stone_hi"] if n_var > 0.18 else NATURE_PALETTE["stone_light"]
        if n_var > 0.12:
            return NATURE_PALETTE["stone_light"]
        if n_var < -0.22:
            return NATURE_PALETTE["stone_dark"]
        return NATURE_PALETTE["stone_mid"] if ti % 2 == 0 else NATURE_PALETTE["stone_dark"]

    # Main boulder body: icosahedron freq=6 -> 720 tris
    add_sculpted_geodesic(m, "ico", 6, boulder_deform, boulder_color)

    # Tactile 3D moss pads draped across upper boulder slabs
    default_pad_specs = [
        ((0.10, 0.96, 0.18), (0.46, 0.11, 0.36), 0.3, 0.18, -0.12, 10.1),
        ((-0.44, 0.84, -0.26), (0.42, 0.10, 0.34), -0.6, -0.22, 0.38, 12.4),
        ((0.52, 0.74, -0.24), (0.34, 0.09, 0.28), 0.9, -0.20, -0.42, 15.7),
        ((-0.24, 0.76, 0.52), (0.36, 0.09, 0.26), 0.2, 0.42, 0.20, 18.2),
        ((0.28, 0.68, 0.56), (0.28, 0.08, 0.24), -0.4, 0.46, -0.25, 21.5),
        ((-0.62, 0.62, 0.22), (0.26, 0.08, 0.26), 0.5, 0.18, 0.52, 24.9),
    ]
    if count is None and seed == 0:
        pad_specs = default_pad_specs
    else:
        n_pads = 6 if count is None else int(_clamp(count, 3, 14))
        pad_specs = []
        base_az = rng.uniform(0.0, 2.0 * math.pi)
        for p_i in range(n_pads):
            frac = p_i / max(1, n_pads)
            ang = base_az + p_i * 2.39996 + rng.uniform(-0.22, 0.22)
            elev = _lerp(0.95, 0.58, frac) + rng.uniform(-0.04, 0.04)
            elev = _clamp(elev, 0.52, 0.97)
            horiz = math.sqrt(max(0.01, 1.0 - elev * elev))
            ud_raw = (horiz * math.cos(ang), elev, horiz * math.sin(ang))
            pr = _lerp(0.44, 0.24, frac) * rng.uniform(0.85, 1.15)
            pad_specs.append((
                ud_raw,
                (pr, pr * 0.25, pr * rng.uniform(0.75, 0.95)),
                ang,
                math.sin(ang) * horiz * 0.65,
                -math.cos(ang) * horiz * 0.65,
                10.0 + seed * 3.1 + p_i * 2.7,
            ))

    for raw_dir, radii, yaw, pitch, roll, p_seed in pad_specs:
        ud = v_norm(raw_dir)
        surf_pt = boulder_deform(ud)
        embed_pt = (surf_pt[0] * 0.94, surf_pt[1] - 0.025, surf_pt[2] * 0.94)
        _add_moss_blob(m, embed_pt, radii, yaw, pitch, roll, p_seed, freq=2, clamp_min_y=0.05)

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=2.20 * scale, target_y=1.60 * scale, target_z=1.80 * scale, center_xz=True)
    else:
        _, dy_cur, _ = m.dimensions()
        base_factor = (1.60 / dy_cur) if dy_cur > 1e-6 else 1.0
        scale_mesh_uniform(m, base_factor * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 2) rock_large & rock_medium — Острый камень (1.40 / 1.10 м, ~600 tris)
# ---------------------------------------------------------------------------

def _make_angular_rock(
    mesh_name: str,
    target_dims: Tuple[float, float, float],
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    tilt: float = 0.0,
    base_seed_offset: int = 0,
) -> MeshBuilder:
    """Shared angular forest rock builder used by `rock_large` and `rock_medium`."""
    m = MeshBuilder(mesh_name)
    eff_seed = seed + base_seed_offset
    rng = random.Random(eff_seed * 131 + 19)
    n_clamped = _clamp(noise, 0.0, 1.0)
    noise_mul = _lerp(0.15, 2.4, n_clamped)
    seed_f = 5.3 + eff_seed * 2.71
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if eff_seed != 0 else 0.0
    lean_k = math.sin(tilt_rad) * 0.72

    raw_planes = [
        ((0.0, -1.0, 0.0), 0.46),
        ((0.36, 0.88, 0.26), 0.72),
        ((-0.62, 0.74, -0.25), 0.68),
        ((0.08, 0.72, -0.68), 0.66),
        ((0.88, 0.26, -0.38), 0.78),
        ((-0.85, 0.22, 0.46), 0.76),
        ((0.28, 0.24, 0.93), 0.74),
        ((-0.25, 0.30, -0.92), 0.70),
    ]
    planes = _perturb_rock_planes(raw_planes, eff_seed, n_clamped)
    smooth_val = _lerp(0.08, 0.015, n_clamped)
    ax = 0.92 * (rng.uniform(0.88, 1.14) if eff_seed != 0 else 1.0)
    ay = 0.78 * (rng.uniform(0.88, 1.14) if eff_seed != 0 else 1.0)
    az = 0.82 * (rng.uniform(0.88, 1.14) if eff_seed != 0 else 1.0)

    def main_deform(d: Vec3) -> Vec3:
        r = _clip_rock_radius(d, planes, smoothness=smooth_val)
        n = _trig_noise3((d[0] * 2.4, d[1] * 2.6, d[2] * 2.4), seed=seed_f)
        r_eff = max(0.20, r + 0.045 * noise_mul * n)
        x = d[0] * r_eff * ax
        y = d[1] * r_eff * ay + 0.36
        z = d[2] * r_eff * az
        peak_lean = max(0.0, y - 0.30)
        x += 0.14 * peak_lean
        z -= 0.07 * peak_lean
        if y < 0.0:
            y = 0.0
        if lean_k > 1e-4 and y > 0.08:
            shift = (y - 0.08) * lean_k
            x += math.cos(tilt_az) * shift
            z += math.sin(tilt_az) * shift
        return (x, y, z)

    def rock_color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        n_var = _trig_noise3((fc[0] * 3.8, fc[1] * 3.8, fc[2] * 3.8), seed=7.1 + eff_seed * 1.3)
        if fn[1] > 0.68 and fc[0] < -0.15 and fc[1] > 0.48 and n_var > 0.25:
            return NATURE_PALETTE["moss_dark"]
        if fc[1] < 0.12 or fn[1] < -0.15:
            return NATURE_PALETTE["stone_deep"]
        if fn[1] > 0.62:
            return NATURE_PALETTE["stone_hi"] if n_var > 0.0 else NATURE_PALETTE["stone_light"]
        if fn[0] > 0.45:
            return NATURE_PALETTE["stone_light"]
        if fn[0] < -0.45:
            return NATURE_PALETTE["stone_dark"]
        return NATURE_PALETTE["stone_mid"] if (ti % 3 != 0) else NATURE_PALETTE["stone_dark"]

    add_sculpted_geodesic(m, "pentakis", 3, main_deform, rock_color)

    spur_planes = [
        ((0.0, -1.0, 0.0), 0.30),
        ((0.5, 0.8, 0.2), 0.44),
        ((-0.7, 0.6, 0.3), 0.40),
        ((0.1, 0.3, -0.9), 0.42),
        ((0.2, 0.2, 0.9), 0.42),
    ]
    spur_planes_n = _perturb_rock_planes(spur_planes, eff_seed * 3, n_clamped)
    spur_yaw = 0.65 + (rng.uniform(0.0, 2.0 * math.pi) if eff_seed != 0 else 0.0)
    spur_ang = math.atan2(0.24, -0.36) + (rng.uniform(-1.5, 1.5) if eff_seed != 0 else 0.0)
    spur_off_x = 0.43 * math.cos(spur_ang)
    spur_off_z = 0.43 * math.sin(spur_ang)

    def spur_deform(d: Vec3) -> Vec3:
        r = _clip_rock_radius(d, spur_planes_n, smoothness=0.02)
        p = (d[0] * r * 0.72, d[1] * r * 0.52, d[2] * r * 0.64)
        p = rot_y(p, spur_yaw)
        x, y, z = p[0] + spur_off_x, p[1] + 0.16, p[2] + spur_off_z
        if y < 0.0:
            y = 0.0
        return (x, y, z)

    add_sculpted_geodesic(m, "pentakis", 1, spur_deform, rock_color)

    tx, ty, tz = target_dims
    if seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6 and base_seed_offset == 0:
        scale_mesh_to_dims(m, target_x=tx * scale, target_y=ty * scale, target_z=tz * scale, center_xz=True)
    else:
        _, dy_cur, _ = m.dimensions()
        base_factor = (ty / dy_cur) if dy_cur > 1e-6 else 1.0
        scale_mesh_uniform(m, base_factor * scale, center_xz=True)
    return m


def make_rock_large(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """2) Sharper, more angular medium-large forest rock: 1.40 × 1.00 × 1.20 m (~600 tris)."""
    return _make_angular_rock("RockLarge", (1.40, 1.00, 1.20), seed=seed, scale=scale, noise=noise, tilt=tilt)


def make_rock_medium(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """Medium angular forest rock: 1.10 × 0.80 × 0.96 m (~600 tris)."""
    return _make_angular_rock(
        "RockMedium", (1.10, 0.80, 0.96), seed=seed, scale=scale, noise=noise, tilt=tilt, base_seed_offset=13
    )


# ---------------------------------------------------------------------------
# 3) rock_small — Маленький камень (0.55 × 0.40 × 0.50 м, ~250 tris)
# ---------------------------------------------------------------------------

def make_rock_small(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """3) Small faceted forest stone: 0.55 × 0.40 × 0.50 m (~250 tris)."""
    m = MeshBuilder("RockSmall")
    rng = random.Random(seed * 173 + 29)
    n_clamped = _clamp(noise, 0.0, 1.0)
    noise_mul = _lerp(0.15, 2.4, n_clamped)
    seed_f = 9.4 + seed * 2.31
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.7
    lean_k = math.sin(tilt_rad) * 0.65

    raw_planes = [
        ((0.0, -1.0, 0.0), 0.52),
        ((0.22, 0.94, -0.25), 0.72),
        ((-0.58, 0.76, 0.28), 0.70),
        ((0.86, 0.30, 0.40), 0.78),
        ((-0.82, 0.25, -0.52), 0.76),
        ((0.10, 0.32, 0.94), 0.74),
        ((-0.18, 0.28, -0.94), 0.72),
    ]
    planes = _perturb_rock_planes(raw_planes, seed, n_clamped)
    smooth_val = _lerp(0.10, 0.018, n_clamped)
    ax = 0.36 * (rng.uniform(0.86, 1.16) if seed != 0 else 1.0)
    ay = 0.28 * (rng.uniform(0.86, 1.16) if seed != 0 else 1.0)
    az = 0.33 * (rng.uniform(0.86, 1.16) if seed != 0 else 1.0)

    def small_deform(d: Vec3) -> Vec3:
        r = _clip_rock_radius(d, planes, smoothness=smooth_val)
        n = _trig_noise3((d[0] * 2.2, d[1] * 2.2, d[2] * 2.2), seed=seed_f)
        r_eff = max(0.22, r + 0.04 * noise_mul * n)
        x = d[0] * r_eff * ax
        y = d[1] * r_eff * ay + 0.14
        z = d[2] * r_eff * az
        if y < 0.0:
            y = 0.0
        if lean_k > 1e-4 and y > 0.04:
            shift = (y - 0.04) * lean_k
            x += math.cos(tilt_az) * shift
            z += math.sin(tilt_az) * shift
        return (x, y, z)

    def small_color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if fc[1] < 0.06 or fn[1] < -0.15:
            return NATURE_PALETTE["stone_deep"]
        if fn[1] > 0.65:
            return NATURE_PALETTE["stone_hi"] if ti % 3 == 0 else NATURE_PALETTE["stone_light"]
        if fn[0] > 0.30:
            return NATURE_PALETTE["stone_light"]
        if fn[0] < -0.35:
            return NATURE_PALETTE["stone_dark"]
        return NATURE_PALETTE["stone_mid"] if ti % 2 == 0 else NATURE_PALETTE["stone_dark"]

    add_sculpted_geodesic(m, "pentakis", 2, small_deform, small_color)

    if seed == 0 and tilt == 0.0 and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=0.55 * scale, target_y=0.40 * scale, target_z=0.50 * scale, center_xz=True)
    else:
        _, dy_cur, _ = m.dimensions()
        base_factor = (0.40 / dy_cur) if dy_cur > 1e-6 else 1.0
        scale_mesh_uniform(m, base_factor * scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Shared Curved Mushroom Builder (for mushroom_glow & mushroom_cluster)
# ---------------------------------------------------------------------------

def _add_mushroom_unit(
    m: MeshBuilder,
    base_pos: Vec3,
    stem_height: float,
    stem_diam: float,
    cap_diam: float,
    cap_height: float,
    lean_x: float,
    lean_z: float,
    stem_segs: int,
    stem_bands: int,
    cap_segs: int,
    cap_color_main: ColorRGB,
    cap_color_dark: ColorRGB,
    cap_color_light: ColorRGB,
    gill_color: ColorRGB,
    gill_alt_color: ColorRGB,
    seed: float = 0.0,
    speckle_color: ColorRGB | None = None,
    add_3d_speckles: int = 0,
    cap_wobble: float = 0.045,
    compact_cap: bool = False,
) -> Vec3:
    """Build a complete watertight organic mushroom (curved stem + domed cap + optional 3D speckles).

    Returns the world position of the cap peak.
    """
    r_stem = stem_diam * 0.5
    r_cap = cap_diam * 0.5

    # --- 1) Curved organic stem (swept vertical rings with bulbous base) ---
    stem_rings: List[List[Vec3]] = []
    stem_per_seg: List[List[ColorRGB]] = []

    for i in range(stem_bands + 1):
        t = i / stem_bands
        # Gentle organic S-curve lean
        cx = base_pos[0] + lean_x * (t ** 1.35) + 0.012 * r_stem * math.sin(t * math.pi * 1.5 + seed)
        cz = base_pos[2] + lean_z * (t ** 1.35) + 0.012 * r_stem * math.cos(t * math.pi * 1.3 + seed)
        cy = base_pos[1] + stem_height * t

        # Organic taper: slightly bulbous foot -> slender waist -> gentle flare into cap underside
        if t < 0.22:
            rad_mul = _lerp(1.14, 0.96, t / 0.22)
        elif t < 0.78:
            rad_mul = _lerp(0.96, 0.88, (t - 0.22) / 0.56)
        else:
            rad_mul = _lerp(0.88, 1.04, (t - 0.78) / 0.22)
        r_here = r_stem * rad_mul

        ring: List[Vec3] = []
        for j in range(stem_segs):
            theta = -(2.0 * math.pi * j) / stem_segs
            wob = 1.0 + 0.04 * _hash(j + i * 7, seed)
            px = cx + r_here * wob * math.cos(theta)
            pz = cz + r_here * wob * math.sin(theta)
            py = max(base_pos[1], cy)
            ring.append((px, py, pz))
        stem_rings.append(ring)

    for b in range(stem_bands):
        t_mid = (b + 0.5) / stem_bands
        row: List[ColorRGB] = []
        for j in range(stem_segs):
            if t_mid < 0.22:
                c = NATURE_PALETTE["stem_base"] if j % 2 == 0 else NATURE_PALETTE["stem_shaded"]
            elif t_mid < 0.65:
                c = NATURE_PALETTE["stem_main"] if j % 2 == 0 else NATURE_PALETTE["stem_shaded"]
            else:
                c = NATURE_PALETTE["stem_hi"] if j % 3 == 0 else NATURE_PALETTE["stem_main"]
            row.append(c)
        stem_per_seg.append(row)

    m.add_loft_rings(
        stem_rings,
        [NATURE_PALETTE["stem_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=NATURE_PALETTE["stem_base"],
        cap_end_color=NATURE_PALETTE["stem_shaded"],
        per_segment_colors=stem_per_seg,
    )

    # --- 2) Sculpted Mushroom Cap seated atop stem ---
    # Cap center sits near top of stem, tilted subtly in the direction of the stem lean
    cap_cx = base_pos[0] + lean_x
    cap_cz = base_pos[2] + lean_z
    cap_base_y = base_pos[1] + stem_height * 0.94

    # Tilt angles from lean vector
    tilt_z = -math.atan2(lean_x, max(0.15, stem_height)) * 0.55
    tilt_x = math.atan2(lean_z, max(0.15, stem_height)) * 0.55

    def cap_xform(lx: float, ly: float, lz: float) -> Vec3:
        p = rot_z((lx, ly, lz), tilt_z)
        p = rot_x(p, tilt_x)
        return (cap_cx + p[0], cap_base_y + p[1], cap_cz + p[2])

    # Cap profile from inner underside socket -> gill bevel -> outer rim -> dome rings -> upper crown
    # Format: (radius_frac, height_frac_of_cap_height)
    if compact_cap:
        cap_profile = [
            (0.26, 0.06),   # Inner underside socket hugging top of stem
            (0.95, -0.07),  # Outer underside gill rim lip
            (1.00, 0.04),   # Widest rim edge
            (0.76, 0.54),   # Mid dome slope
            (0.32, 0.92),   # Upper dome crown
        ]
    else:
        cap_profile = [
            (0.24, 0.08),   # Inner underside socket hugging top of stem
            (0.68, -0.02),  # Mid underside gills (concave slight arch)
            (0.96, -0.08),  # Outer underside rim lip
            (1.00, 0.02),   # Widest rim edge
            (0.88, 0.36),   # Lower dome slope
            (0.62, 0.72),   # Mid dome slope
            (0.28, 0.94),   # Upper dome crown
        ]

    cap_rings: List[List[Vec3]] = []
    for k, (rf, hf) in enumerate(cap_profile):
        ring = []
        for j in range(cap_segs):
            theta = -(2.0 * math.pi * j) / cap_segs
            # Organic rim wave strongest near the outer rim
            rim_w = math.sin(math.pi * rf)
            wob_r = 1.0 + cap_wobble * rim_w * (
                0.65 * math.sin(3.0 * theta + seed) + 0.35 * math.cos(2.0 * theta - seed * 1.4)
            )
            wob_y = cap_height * 0.045 * rim_w * math.sin(3.0 * theta + seed * 1.9)
            r_local = r_cap * rf * wob_r
            y_local = cap_height * hf + wob_y
            ring.append(cap_xform(r_local * math.cos(theta), y_local, r_local * math.sin(theta)))
        cap_rings.append(ring)

    # Color each band: underside gills, rim edge, upper dome
    cap_per_seg: List[List[ColorRGB]] = []
    n_bands = len(cap_profile) - 1
    gill_end = 0 if compact_cap else 1
    rim_band = 1 if compact_cap else 2
    for b in range(n_bands):
        row = []
        for j in range(cap_segs):
            if b <= gill_end:
                # Radial gill striping on underside
                row.append(gill_color if j % 2 == 0 else gill_alt_color)
            elif b == rim_band:
                # Rim edge
                row.append(cap_color_dark if j % 2 == 0 else cap_color_main)
            else:
                # Upper dome with optional painted dark speckles
                hval = _hash(j * 13 + b * 7, seed + 3.1)
                if speckle_color is not None and hval > 0.52 and b in (rim_band + 1, rim_band + 2):
                    row.append(speckle_color)
                elif b >= n_bands - 1 and hval < -0.15:
                    row.append(cap_color_light)
                elif hval > 0.20:
                    row.append(cap_color_dark)
                else:
                    row.append(cap_color_main)
        cap_per_seg.append(row)

    # Loft cap bands; close underside socket & top peak cleanly
    m.add_loft_rings(
        cap_rings,
        [cap_color_main],
        cap_start=True,
        cap_end=False,
        cap_start_color=gill_alt_color,
        per_segment_colors=cap_per_seg,
    )
    peak_pt = cap_xform(0.0, cap_height, 0.0)
    top_ring = cap_rings[-1]
    for j in range(cap_segs):
        jn = (j + 1) % cap_segs
        col_t = cap_color_light if j % 2 == 0 else cap_color_main
        m.add_tri(peak_pt, top_ring[j], top_ring[jn], col_t)

    # --- 3) Optional 3D Raised Dark Speckles (for glowing mushroom) ---
    if add_3d_speckles > 0 and speckle_color is not None:
        speck_dark = NATURE_PALETTE["glow_deep"]
        for s_idx in range(add_3d_speckles):
            # Distribute speckles organically across the upper dome
            phi_s = (2.0 * math.pi * s_idx) / add_3d_speckles + 0.45 * _hash(s_idx, seed + 8.0)
            elev = _lerp(0.32, 0.78, (s_idx % 3) / 2.0)  # radial position on dome
            # Approximate dome surface radius & height at elev
            rf_s = _lerp(0.86, 0.28, (elev - 0.30) / 0.55)
            hf_s = _lerp(0.36, 0.90, (elev - 0.30) / 0.55)
            lx = r_cap * rf_s * math.cos(phi_s)
            lz = r_cap * rf_s * math.sin(phi_s)
            ly = cap_height * hf_s
            p_surf = cap_xform(lx, ly, lz)
            # Local outward dome normal
            n_loc = v_norm((math.cos(phi_s) * 0.65, 0.95, math.sin(phi_s) * 0.65))
            n_w = v_norm(rot_x(rot_z(n_loc, tilt_z), tilt_x))
            ref = (0.0, 1.0, 0.0) if abs(n_w[1]) < 0.9 else (1.0, 0.0, 0.0)
            u = v_norm(v_cross(ref, n_w))
            v = v_norm(v_cross(n_w, u))

            spot_r = r_cap * (0.105 + 0.035 * abs(_hash(s_idx * 3, seed)))
            spot_h = spot_r * 0.42
            sides = 5
            base_c = v_add(p_surf, v_scale(n_w, -spot_h * 0.55))
            tip_c = v_add(p_surf, v_scale(n_w, spot_h * 0.75))
            ring_s: List[Vec3] = []
            for j in range(sides):
                ang = (2.0 * math.pi * j) / sides + s_idx * 0.6
                off = v_add(v_scale(u, spot_r * math.cos(ang)), v_scale(v, spot_r * math.sin(ang)))
                ring_s.append(v_add(base_c, off))
            # Watertight 5-sided flattened bipyramid spot (10 tris each)
            for j in range(sides):
                jn = (j + 1) % sides
                col_sp = speck_dark if (j + s_idx) % 2 == 0 else speckle_color
                m.add_tri(ring_s[j], ring_s[jn], tip_c, col_sp)
                m.add_tri(base_c, ring_s[jn], ring_s[j], speck_dark)

    return peak_pt


# ---------------------------------------------------------------------------
# 4) mushroom_glow — Светящийся гриб (ножка Ø0.14 × 0.40 м, шляпка Ø0.50 м, ~400 tris)
# ---------------------------------------------------------------------------

def make_mushroom_glow(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """4) Glowing fantasy mushroom: stem Ø0.14 × 0.40 m, cap Ø0.50 m,
    bright turquoise cap (#3FD2C7) with dark speckles (~400 tris)."""
    m = MeshBuilder("MushroomGlow")
    rng = random.Random(seed * 197 + 31)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    lean_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else math.atan2(0.014, 0.025)
    stem_h = 0.40 * (rng.uniform(0.86, 1.18) if seed != 0 else 1.0)
    cap_d = 0.50 * (rng.uniform(0.90, 1.12) if seed != 0 else 1.0)
    cap_h = 0.18 * (rng.uniform(0.85, 1.20) if seed != 0 else 1.0)
    base_lean = 0.029 if seed == 0 else rng.uniform(0.018, 0.065)
    lean_mag = base_lean + stem_h * math.sin(tilt_rad) * 0.72
    lean_x = math.cos(lean_az) * lean_mag
    lean_z = math.sin(lean_az) * lean_mag
    n_speckles = 9 if count is None else int(_clamp(count, 3, 20))
    cap_wobble = _lerp(0.008, 0.12, n_clamped)

    _add_mushroom_unit(
        m,
        base_pos=(0.0, 0.0, 0.0),
        stem_height=stem_h,
        stem_diam=0.145 * (rng.uniform(0.88, 1.14) if seed != 0 else 1.0),
        cap_diam=cap_d,
        cap_height=cap_h,
        lean_x=lean_x,
        lean_z=lean_z,
        stem_segs=10,
        stem_bands=6,
        cap_segs=12,
        cap_color_main=NATURE_PALETTE["glow_main"],
        cap_color_dark=NATURE_PALETTE["glow_dark"],
        cap_color_light=NATURE_PALETTE["glow_hi"],
        gill_color=NATURE_PALETTE["glow_gill"],
        gill_alt_color=NATURE_PALETTE["glow_dark"],
        seed=2.4 + seed * 1.9,
        speckle_color=NATURE_PALETTE["glow_speck"],
        add_3d_speckles=n_speckles,
        cap_wobble=cap_wobble,
    )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=0.50 * scale, target_y=None, target_z=0.50 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) mushroom_cluster — Группа грибов (0.15–0.45 м, база Ø0.80 м, ~700 tris)
# ---------------------------------------------------------------------------

def make_mushroom_cluster(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """5) Cluster of forest mushrooms (default 6, heights 0.15–0.45 m) on a shared Ø0.80 m
    mossy ground base, reddish-brown caps (#C8553D) (~700 tris)."""
    m = MeshBuilder("MushroomCluster")
    rng = random.Random(seed * 223 + 41)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    wind_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.5
    wob_amp = _lerp(0.012, 0.13, n_clamped)

    # --- A) Shared Mossy Forest Floor Base (Ø0.80 m, grounded at y = 0) ---
    base_segs = 12
    r_base = 0.40
    base_profile = [
        (r_base * 0.96, 0.00),
        (r_base * 1.00, 0.025),
        (r_base * 0.86, 0.058),
        (r_base * 0.48, 0.072),
    ]
    base_rings: List[List[Vec3]] = []
    for k, (rad, y) in enumerate(base_profile):
        ring: List[Vec3] = []
        for j in range(base_segs):
            theta = -(2.0 * math.pi * j) / base_segs
            wob = 1.0 + wob_amp * (math.sin(3.0 * theta + 0.6 + seed) + 0.6 * math.cos(5.0 * theta - 1.1 - seed))
            r_j = rad * wob
            y_j = y if k == 0 else y + 0.012 * (0.4 + n_clamped) * math.sin(2.0 * theta + k + seed)
            ring.append((r_j * math.cos(theta), max(0.0, y_j), r_j * math.sin(theta)))
        base_rings.append(ring)

    base_per_seg: List[List[ColorRGB]] = [
        [NATURE_PALETTE["wood_dark"] if j % 2 == 0 else NATURE_PALETTE["moss_deep"] for j in range(base_segs)],
        [NATURE_PALETTE["moss_dark"] if j % 2 == 0 else NATURE_PALETTE["moss_light"] for j in range(base_segs)],
        [NATURE_PALETTE["moss_light"] if j % 3 == 0 else NATURE_PALETTE["grass_main"] for j in range(base_segs)],
    ]
    m.add_loft_rings(
        base_rings,
        [NATURE_PALETTE["moss_dark"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=NATURE_PALETTE["wood_deep"],
        cap_end_color=NATURE_PALETTE["moss_dark"],
        per_segment_colors=base_per_seg,
    )

    # --- B) Mushrooms of Varied Heights (0.15 m .. 0.45 m) ---
    default_specs = [
        (-0.04, -0.05, 0.45, 0.088, 0.28, 0.115, -0.020, 0.025, 7, 8, 1.1),
        (0.14, 0.07, 0.36, 0.074, 0.23, 0.095, 0.055, 0.032, 6, 8, 2.3),
        (-0.18, 0.09, 0.31, 0.068, 0.21, 0.088, -0.058, 0.036, 6, 8, 3.7),
        (0.11, -0.17, 0.25, 0.058, 0.17, 0.074, 0.045, -0.048, 6, 7, 4.9),
        (-0.02, 0.21, 0.20, 0.050, 0.14, 0.062, -0.012, 0.048, 6, 7, 6.2),
        (-0.21, -0.14, 0.15, 0.042, 0.11, 0.050, -0.042, -0.035, 6, 7, 7.5),
    ]
    if count is None and seed == 0 and tilt == 0.0:
        cluster_specs = default_specs
    else:
        n_mush = 6 if count is None else int(_clamp(count, 3, 18))
        cluster_specs = []
        base_ang = rng.uniform(0.0, 2.0 * math.pi)
        for idx in range(n_mush):
            frac = idx / max(1, n_mush - 1)
            ang = base_ang + idx * 2.39996 + rng.uniform(-0.22, 0.22)
            rad = (0.04 + 0.24 * math.sqrt(frac)) * rng.uniform(0.88, 1.08)
            mx = rad * math.cos(ang)
            mz = rad * math.sin(ang)
            total_h = _lerp(0.45, 0.16, frac) * rng.uniform(0.90, 1.12)
            s_diam = _lerp(0.084, 0.040, frac) * rng.uniform(0.90, 1.10)
            c_diam = _lerp(0.26, 0.11, frac) * rng.uniform(0.90, 1.12)
            c_h = c_diam * rng.uniform(0.38, 0.46)
            out_lean = rad * (0.28 + 0.45 * math.sin(tilt_rad))
            wind_lean = total_h * math.sin(tilt_rad) * 0.42
            lx = math.cos(ang) * out_lean + math.cos(wind_az) * wind_lean
            lz = math.sin(ang) * out_lean + math.sin(wind_az) * wind_lean
            s_segs = 6 if n_mush > 8 else 7
            c_segs = 7 if n_mush > 8 else 8
            cluster_specs.append((mx, mz, total_h, s_diam, c_diam, c_h, lx, lz, s_segs, c_segs, 1.1 + seed * 1.7 + idx * 1.3))

    for idx, (mx, mz, total_h, s_diam, c_diam, c_h, lx, lz, s_segs, c_segs, m_seed) in enumerate(cluster_specs):
        y_start = 0.042
        stem_h = max(0.06, (total_h - y_start - c_h) / 0.94)
        c_main = NATURE_PALETTE["cap_red_main"] if (idx + seed) % 2 == 0 else NATURE_PALETTE["cap_red_dark"]
        c_light = NATURE_PALETTE["cap_red_light"] if (idx + seed) % 3 != 2 else NATURE_PALETTE["cap_red_main"]
        c_dark = NATURE_PALETTE["cap_red_deep"] if (idx + seed) % 2 == 1 else NATURE_PALETTE["cap_red_dark"]

        _add_mushroom_unit(
            m,
            base_pos=(mx, y_start, mz),
            stem_height=stem_h,
            stem_diam=s_diam,
            cap_diam=c_diam,
            cap_height=c_h,
            lean_x=lx,
            lean_z=lz,
            stem_segs=s_segs,
            stem_bands=2,
            cap_segs=c_segs,
            cap_color_main=c_main,
            cap_color_dark=c_dark,
            cap_color_light=c_light,
            gill_color=NATURE_PALETTE["gill_warm"],
            gill_alt_color=NATURE_PALETTE["gill_shaded"],
            seed=m_seed,
            speckle_color=None,
            add_3d_speckles=0,
            cap_wobble=wob_amp,
            compact_cap=True,
        )

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=0.80 * scale, target_y=0.45 * scale, target_z=0.80 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) fern — Папоротник (7 зазубренных листьев, 1.20 × 0.70 м, ~1000 tris)
# ---------------------------------------------------------------------------

def _add_serrated_fern_frond(
    m: MeshBuilder,
    yaw: float,
    reach: float,
    peak_y: float,
    tip_y: float,
    max_half_w: float,
    n_teeth: int,
    seed: float,
    base_y: float = 0.035,
    noise_level: float = 0.35,
    wind_shift: Tuple[float, float] = (0.0, 0.0),
) -> None:
    """Build one watertight, arched, deeply serrated 3D fern frond with diamond cross-section."""
    n_rings = n_teeth * 2 + 2
    ca, sa = math.cos(yaw), math.sin(yaw)
    sway = (0.015 + 0.085 * noise_level) * _hash(yaw * 5.0, seed)
    tooth_hi = _lerp(0.95, 1.24, noise_level)
    tooth_lo = _lerp(0.62, 0.32, noise_level)

    spine_pts: List[Vec3] = []
    half_ws: List[float] = []
    half_ts: List[float] = []
    ts: List[float] = []

    for i in range(n_rings + 1):
        t = i / n_rings
        ts.append(t)

        p0 = (0.025, base_y)
        p1 = (reach * 0.28, peak_y * 1.18)
        p2 = (reach * 0.72, peak_y * 1.06)
        p3 = (reach, tip_y)
        u = 1.0 - t
        rad = (u ** 3) * p0[0] + 3 * (u ** 2) * t * p1[0] + 3 * u * (t ** 2) * p2[0] + (t ** 3) * p3[0]
        y = (u ** 3) * p0[1] + 3 * (u ** 2) * t * p1[1] + 3 * u * (t ** 2) * p2[1] + (t ** 3) * p3[1]

        lat = sway * math.sin(math.pi * t)
        px = rad * ca - lat * sa + wind_shift[0] * (t ** 1.4)
        pz = rad * sa + lat * ca + wind_shift[1] * (t ** 1.4)
        spine_pts.append((px, max(0.015, y), pz))

        env = math.sin(math.pi * (t ** 0.76))
        if i == 0:
            w = max_half_w * 0.14
            thick = 0.016
        elif i == 1:
            w = max_half_w * 0.20
            thick = 0.015
        elif i == n_rings:
            w = 0.0
            thick = 0.0
        else:
            is_tooth = (i % 2 == 0)
            tooth_mul = tooth_hi if is_tooth else tooth_lo
            w = max(0.014, max_half_w * env * tooth_mul)
            thick = _lerp(0.015, 0.006, t) * (1.05 if is_tooth else 0.85)
        half_ws.append(w)
        half_ts.append(thick)

    rings: List[List[Vec3]] = []
    for i in range(n_rings):
        p = spine_pts[i]
        if i == 0:
            tang = v_norm(v_sub(spine_pts[1], spine_pts[0]))
        else:
            tang = v_norm(v_sub(spine_pts[i + 1], spine_pts[i - 1]))

        u_vec = v_cross((0.0, 1.0, 0.0), tang)
        if v_len(u_vec) < 1e-5:
            u_vec = (-sa, 0.0, ca)
        else:
            u_vec = v_norm(u_vec)
        v_vec = v_norm(v_cross(tang, u_vec))

        twist = (0.06 + 0.24 * noise_level) * _hash(yaw * 3.0, seed + 2.0) * math.sin(math.pi * ts[i])
        ct, st = math.cos(twist), math.sin(twist)
        u_rot = v_add(v_scale(u_vec, ct), v_scale(v_vec, st))
        v_rot = v_add(v_scale(u_vec, -st), v_scale(v_vec, ct))

        w = half_ws[i]
        th = half_ts[i]
        is_tooth = (i >= 2 and i % 2 == 0)
        fwd_sweep = (0.022 * w / max(0.01, max_half_w)) if is_tooth else 0.0
        cup_lift = 0.014 * (w / max(0.01, max_half_w))

        p_right = v_add(p, v_add(v_scale(u_rot, w), v_add(v_scale(tang, fwd_sweep), v_scale(v_rot, cup_lift))))
        p_top = v_add(p, v_scale(v_rot, th))
        p_left = v_add(p, v_add(v_scale(u_rot, -w), v_add(v_scale(tang, fwd_sweep), v_scale(v_rot, cup_lift))))
        p_bot = v_add(p, v_scale(v_rot, -th))
        rings.append([p_right, p_top, p_left, p_bot])

    per_seg: List[List[ColorRGB]] = []
    for b in range(n_rings - 1):
        t_mid = 0.5 * (ts[b] + ts[b + 1])
        is_tooth_band = (b % 2 == 1)
        if b == 0:
            top_l = NATURE_PALETTE["foliage_deep"]
            top_r = NATURE_PALETTE["foliage_dark"]
            bot_c = NATURE_PALETTE["wood_dark"]
        elif t_mid < 0.35:
            top_l = NATURE_PALETTE["foliage_dark"]
            top_r = NATURE_PALETTE["foliage_mid"] if is_tooth_band else NATURE_PALETTE["foliage_dark"]
            bot_c = NATURE_PALETTE["foliage_deep"]
        elif t_mid < 0.72:
            top_l = NATURE_PALETTE["foliage_light"] if is_tooth_band else NATURE_PALETTE["foliage_mid"]
            top_r = NATURE_PALETTE["grass_main"] if is_tooth_band else NATURE_PALETTE["foliage_light"]
            bot_c = NATURE_PALETTE["foliage_dark"]
        else:
            top_l = NATURE_PALETTE["grass_main"]
            top_r = NATURE_PALETTE["grass_light"] if is_tooth_band else NATURE_PALETTE["grass_main"]
            bot_c = NATURE_PALETTE["foliage_mid"]
        per_seg.append([top_r, top_l, bot_c, bot_c])

    m.add_loft_rings(
        rings,
        [NATURE_PALETTE["foliage_light"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=NATURE_PALETTE["wood_dark"],
        per_segment_colors=per_seg,
    )

    tip_pt = spine_pts[-1]
    last_r = rings[-1]
    tip_cols = [
        NATURE_PALETTE["grass_light"],
        NATURE_PALETTE["grass_main"],
        NATURE_PALETTE["foliage_mid"],
        NATURE_PALETTE["foliage_dark"],
    ]
    for j in range(4):
        jn = (j + 1) % 4
        m.add_tri(last_r[j], last_r[jn], tip_pt, tip_cols[j])


def make_fern(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """6) Fantasy forest fern: arched serrated fronds radiating from a mossy root crown,
    span 1.20 m, height 0.70 m (~1000 tris)."""
    m = MeshBuilder("Fern")
    rng = random.Random(seed * 251 + 47)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    wind_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.3
    wind_mag = 0.28 * math.sin(tilt_rad)
    wind_shift = (math.cos(wind_az) * wind_mag, math.sin(wind_az) * wind_mag)

    # --- A) Central Grounded Root Crown / Mossy Rosette Base (y = 0) ---
    m.add_lathe_y(
        [
            (0.115, 0.00),
            (0.125, 0.025),
            (0.105, 0.065),
            (0.065, 0.095),
        ],
        segments=10,
        band_colors=[
            NATURE_PALETTE["wood_deep"],
            NATURE_PALETTE["wood_dark"],
            NATURE_PALETTE["moss_dark"],
        ],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=NATURE_PALETTE["wood_deep"],
        cap_top_color=NATURE_PALETTE["moss_light"],
    )

    # --- B) Arched Serrated Fronds Radiating From Center ---
    default_fronds = [
        (0.0,   0.61, 0.56, 0.34, 0.145),
        (52.0,  0.56, 0.69, 0.48, 0.132),
        (104.0, 0.62, 0.54, 0.31, 0.148),
        (156.0, 0.55, 0.70, 0.50, 0.130),
        (208.0, 0.60, 0.58, 0.36, 0.144),
        (260.0, 0.57, 0.66, 0.45, 0.136),
        (312.0, 0.61, 0.52, 0.29, 0.146),
    ]
    if count is None and seed == 0 and tilt == 0.0:
        frond_specs = default_fronds
    else:
        n_fronds = 7 if count is None else int(_clamp(count, 3, 20))
        frond_specs = []
        base_deg = rng.uniform(0.0, 360.0) if seed != 0 else 0.0
        splay_mul = 1.0 + 0.32 * math.sin(tilt_rad)
        droop_mul = 1.0 - 0.38 * math.sin(tilt_rad)
        for idx in range(n_fronds):
            ang_deg = base_deg + (360.0 * idx) / n_fronds + rng.uniform(-12.0, 12.0) * (0.4 + n_clamped)
            is_inner = (idx % 2 == 1)
            reach = (0.55 if is_inner else 0.61) * splay_mul * rng.uniform(0.90, 1.12)
            peak_y = (0.68 if is_inner else 0.55) * droop_mul * rng.uniform(0.90, 1.12)
            tip_y = max(0.10, (0.46 if is_inner else 0.32) * droop_mul * rng.uniform(0.85, 1.15))
            half_w = (0.132 if is_inner else 0.146) * rng.uniform(0.88, 1.12)
            frond_specs.append((ang_deg, reach, peak_y, tip_y, half_w))

    n_teeth = 5 if len(frond_specs) > 12 else 6
    for idx, (ang_deg, reach, peak_y, tip_y, half_w) in enumerate(frond_specs):
        _add_serrated_fern_frond(
            m,
            yaw=math.radians(ang_deg),
            reach=reach,
            peak_y=peak_y,
            tip_y=tip_y,
            max_half_w=half_w,
            n_teeth=n_teeth,
            seed=idx * 2.1 + 0.7 + seed * 1.9,
            base_y=0.042,
            noise_level=n_clamped,
            wind_shift=wind_shift,
        )

    # --- C) 3 Tiny Central Fiddlehead / Young Sprout Shoots ---
    for k in range(3):
        ang = math.radians(k * 120.0 + 25.0 + seed * 19.0)
        p0 = (0.015 * math.cos(ang), 0.055, 0.015 * math.sin(ang))
        p1 = (0.045 * math.cos(ang), 0.145, 0.045 * math.sin(ang))
        p2 = (0.068 * math.cos(ang), 0.205, 0.068 * math.sin(ang))
        m.add_cylinder_between(p0, p1, 0.013, 0.010, 5, NATURE_PALETTE["foliage_dark"])
        m.add_cylinder_between(p1, p2, 0.010, 0.005, 5, NATURE_PALETTE["grass_light"])

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=1.20 * scale, target_y=0.70 * scale, target_z=1.20 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 7) bush — Куст (1.60 × 1.20 × 1.60 м, комки листвы, два зелёных, ~1100 tris)
# ---------------------------------------------------------------------------

def _add_foliage_clump(
    m: MeshBuilder,
    center: Vec3,
    radii: Vec3,
    tone: str,
    freq: int,
    seed: float,
    noise_level: float = 0.35,
) -> None:
    """Add a sculpted, irregular faceted low-poly foliage clump in dark or light green tone."""
    rx, ry, rz = radii
    n_mul = _lerp(0.20, 2.2, _clamp(noise_level, 0.0, 1.0))

    def deform(d: Vec3) -> Vec3:
        n1 = _trig_noise3((d[0] * 1.9, d[1] * 1.9, d[2] * 1.9), seed)
        lobes = 0.085 * n_mul * math.sin(d[0] * 4.2 + seed) * math.cos(d[2] * 4.2 - seed)
        r_mod = max(0.55, 1.0 + 0.14 * n_mul * n1 + lobes)
        sy = ry * (0.82 if d[1] < 0.0 else 1.04)
        px = center[0] + d[0] * rx * r_mod
        py = max(0.04, center[1] + d[1] * sy * max(0.6, 1.0 + 0.10 * n_mul * n1))
        pz = center[2] + d[2] * rz * r_mod
        return (px, py, pz)

    def color(fc: Vec3, fn: Vec3, ti: int) -> ColorRGB:
        if tone == "dark":
            if fn[1] < -0.25:
                return NATURE_PALETTE["foliage_deep"]
            if fn[1] > 0.55 and ti % 3 == 0:
                return NATURE_PALETTE["foliage_mid"]
            return NATURE_PALETTE["foliage_dark"]
        else:
            if fn[1] < -0.30:
                return NATURE_PALETTE["foliage_dark"]
            if fn[1] > 0.60:
                return NATURE_PALETTE["foliage_hi"] if ti % 3 == 0 else NATURE_PALETTE["grass_main"]
            return NATURE_PALETTE["foliage_light"]

    add_sculpted_geodesic(m, "ico", freq, deform, color)


def make_bush(
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> MeshBuilder:
    """7) Lush forest bush: 1.60 × 1.20 × 1.60 m, composed of overlapping foliage
    clumps in two green shades (#3F6B3A / #57874A) over a grounded woody base (~1100 tris)."""
    m = MeshBuilder("Bush")
    rng = random.Random(seed * 277 + 53)
    n_clamped = _clamp(noise, 0.0, 1.0)
    tilt_rad = math.radians(_clamp(tilt, 0.0, 45.0))
    tilt_az = rng.uniform(0.0, 2.0 * math.pi) if seed != 0 else 0.4
    lean_k = math.sin(tilt_rad) * 0.55

    # --- A) Grounded Woody Root Hub & 4 Short Diverging Stems (resting on y = 0) ---
    m.add_lathe_y(
        [(0.18, 0.00), (0.14, 0.14), (0.10, 0.28)],
        segments=7,
        band_colors=[NATURE_PALETTE["wood_deep"], NATURE_PALETTE["wood_dark"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=NATURE_PALETTE["wood_deep"],
        cap_top_color=NATURE_PALETTE["wood_dark"],
    )
    for k in range(4):
        ang = math.radians(k * 90.0 + 32.0 + seed * 23.0)
        p0 = (0.06 * math.cos(ang), 0.10, 0.06 * math.sin(ang))
        p1 = (
            0.34 * math.cos(ang) + math.cos(tilt_az) * 0.34 * lean_k,
            0.44,
            0.34 * math.sin(ang) + math.sin(tilt_az) * 0.34 * lean_k,
        )
        m.add_cylinder_between(p0, p1, 0.055, 0.032, 6, NATURE_PALETTE["wood_dark"])

    # --- B) Overlapping Sculpted Foliage Clumps ---
    default_clumps = [
        ((0.02, 0.78, -0.02), (0.48, 0.44, 0.46), "light", 3, 1.3),
        ((-0.04, 0.46, 0.04), (0.56, 0.40, 0.54), "dark",  3, 2.7),
        ((0.46, 0.42, 0.24),  (0.38, 0.34, 0.38), "dark",  2, 4.1),
        ((-0.48, 0.40, 0.20), (0.38, 0.33, 0.36), "dark",  2, 5.5),
        ((0.18, 0.38, -0.48), (0.40, 0.34, 0.36), "dark",  2, 6.9),
        ((-0.34, 0.42, -0.42),(0.36, 0.34, 0.38), "light", 2, 8.2),
        ((0.02, 0.36, 0.48),  (0.42, 0.32, 0.36), "light", 2, 9.6),
        ((0.36, 0.74, -0.22), (0.34, 0.30, 0.34), "light", 2, 11.0),
        ((-0.34, 0.72, 0.16), (0.35, 0.31, 0.33), "light", 2, 12.4),
        ((0.14, 0.68, 0.34),  (0.32, 0.28, 0.32), "dark",  2, 13.8),
    ]
    if count is None and seed == 0 and tilt == 0.0:
        clump_specs = default_clumps
    else:
        n_clumps = 10 if count is None else int(_clamp(count, 3, 20))
        clump_specs = []
        base_ang = rng.uniform(0.0, 2.0 * math.pi)
        for i in range(n_clumps):
            if i == 0:
                cx, cy, cz = rng.uniform(-0.08, 0.08), rng.uniform(0.70, 0.84), rng.uniform(-0.08, 0.08)
                rad = (rng.uniform(0.42, 0.52), rng.uniform(0.38, 0.48), rng.uniform(0.42, 0.52))
                tone, freq = "light", 3
            elif i == 1:
                cx, cy, cz = rng.uniform(-0.08, 0.08), rng.uniform(0.42, 0.50), rng.uniform(-0.08, 0.08)
                rad = (rng.uniform(0.48, 0.58), rng.uniform(0.35, 0.43), rng.uniform(0.48, 0.58))
                tone, freq = "dark", 3
            else:
                k = i - 2
                n_outer = max(1, n_clumps - 2)
                ang = base_ang + k * 2.39996 + rng.uniform(-0.25, 0.25)
                upper = (k % 3 == 2)
                ring_r = rng.uniform(0.28, 0.42) if upper else rng.uniform(0.38, 0.54)
                cx = ring_r * math.cos(ang)
                cz = ring_r * math.sin(ang)
                cy = rng.uniform(0.64, 0.80) if upper else rng.uniform(0.34, 0.48)
                r_base = rng.uniform(0.28, 0.36) if upper else rng.uniform(0.32, 0.42)
                rad = (r_base, r_base * rng.uniform(0.80, 0.94), r_base * rng.uniform(0.88, 1.06))
                tone = "light" if (upper or k % 3 == 1) else "dark"
                freq = 2
            shift = max(0.0, cy - 0.15) * lean_k
            cx += math.cos(tilt_az) * shift
            cz += math.sin(tilt_az) * shift
            clump_specs.append(((cx, cy, cz), rad, tone, freq, 1.3 + seed * 2.3 + i * 1.4))

    for center, radii, tone, freq, c_seed in clump_specs:
        _add_foliage_clump(m, center, radii, tone, freq, c_seed, noise_level=n_clamped)

    if seed == 0 and tilt == 0.0 and count is None and abs(n_clamped - 0.35) < 1e-6:
        scale_mesh_to_dims(m, target_x=1.60 * scale, target_y=1.20 * scale, target_z=1.60 * scale, center_xz=True)
    else:
        scale_mesh_uniform(m, scale, center_xz=True)
    return m


# ---------------------------------------------------------------------------
# Strict Validation Suite (Volume, Per-Component Volume, Holes, Normals, y=0)
# ---------------------------------------------------------------------------

def validate_nature_mesh(
    name: str,
    m: MeshBuilder,
    glb_bytes: bytes,
    min_tris: int = 200,
    max_tris: int = 2000,
) -> Dict[str, object]:
    """Verify positive volume (total & every connected component), 0 holes,
    0 inverted/bad normals, 0 zero-area tris, exact y=0 grounding, XZ centering,
    200–2000 tri budget, and glTF COLOR_0 without UVs/textures."""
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
        if area < 1e-9:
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
    grounded = abs(bmin[1]) < 1e-5
    centered_xz = abs(center_x) < 1e-4 and abs(center_z) < 1e-4

    # Inspect exported GLB JSON chunk
    json_len, _ = struct.unpack_from("<I4s", glb_bytes, 12)
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    attrs = gltf["meshes"][0]["primitives"][0]["attributes"]
    has_color0 = "COLOR_0" in attrs
    has_uv = any(k.startswith("TEXCOORD_") for k in attrs)
    has_textures = bool(gltf.get("textures") or gltf.get("images"))

    ok = (
        signed_vol > 0.0
        and inverted_parts == 0
        and zero_area_tris == 0
        and bad_normal_tris == 0
        and boundary_edges == 0
        and grounded
        and centered_xz
        and has_color0
        and not has_uv
        and not has_textures
        and min_tris <= tris <= max_tris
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
        "grounded": grounded,
        "centered_xz": centered_xz,
        "has_color0": has_color0,
        "has_uv": has_uv,
        "ok": ok,
    }


NATURE_GENERATORS: Dict[str, Callable[..., MeshBuilder]] = {
    "boulder_mossy": make_boulder_mossy,
    "rock_large": make_rock_large,
    "rock_small": make_rock_small,
    "mushroom_glow": make_mushroom_glow,
    "mushroom_cluster": make_mushroom_cluster,
    "fern": make_fern,
    "bush": make_bush,
}

ALL_NATURE_GENERATORS: Dict[str, Callable[..., MeshBuilder]] = {
    **NATURE_GENERATORS,
    "rock_medium": make_rock_medium,
}


def build_and_save(
    prop_type: str,
    out_path: Path,
    seed: int = 0,
    scale: float = 1.0,
    noise: float = 0.35,
    count: int | None = None,
    tilt: float = 0.0,
) -> Tuple[MeshBuilder, bytes]:
    mesh = ALL_NATURE_GENERATORS[prop_type](
        seed=seed,
        scale=scale,
        noise=noise,
        count=count,
        tilt=tilt,
    )
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, glb_bytes


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate low-poly fantasy forest nature .glb models (Batch C1) grounded at y = 0."
    )
    parser.add_argument(
        "--type",
        choices=list(ALL_NATURE_GENERATORS.keys()),
        help="Single nature model type to generate.",
    )
    parser.add_argument("--seed", type=int, default=0, help="Procedural RNG seed (default: 0).")
    parser.add_argument("--scale", type=float, default=1.0, help="Uniform scale multiplier (default: 1.0).")
    parser.add_argument("--noise", type=float, default=0.35, help="Shape noise intensity 0..1 (default: 0.35).")
    parser.add_argument("--count", type=int, default=None, help="Element count override (ignored if unsupported).")
    parser.add_argument("--tilt", type=float, default=0.0, help="Tilt/lean angle in degrees 0..45 (default: 0).")
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 7 Batch C1 nature models into props/nature/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/nature/ next to tools/).",
    )
    args, _ = parser.parse_known_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "nature"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(NATURE_GENERATORS.keys()) if args.all else [args.type]
    custom_params = (
        args.seed != 0
        or abs(args.scale - 1.0) > 1e-6
        or abs(args.noise - 0.35) > 1e-6
        or args.count is not None
        or abs(args.tilt) > 1e-6
    )
    min_tris = 1 if custom_params else 200
    max_tris = 20000 if custom_params else 2000
    all_ok = True

    print(
        f"{'Модель':<18} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'min_y':>7} {'cx,cz':>11} {'Объём':>8} {'Част.':>5} {'Инв.':>4} {'Дыр':>4} {'Норм':>4} {'OK':>3}"
    )
    print("-" * 106)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, glb_bytes = build_and_save(
            name,
            out_file,
            seed=args.seed,
            scale=args.scale,
            noise=args.noise,
            count=args.count,
            tilt=args.tilt,
        )
        rep = validate_nature_mesh(name, mesh, glb_bytes, min_tris=min_tris, max_tris=max_tris)
        dx, dy, dz = rep["dims"]  # type: ignore[misc]
        bmin = rep["bmin"]        # type: ignore[misc]
        cx, cz = rep["center_xz"] # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ctr_s = f"{cx:+.2f},{cz:+.2f}"
        ok_flag = "OK" if rep["ok"] else "FAIL"
        if not rep["ok"]:
            all_ok = False
        print(
            f"{name:<18} {rep['tris']:>6} {dims_s:<22} "
            f"{bmin[1]:>7.4f} {ctr_s:>11} {rep['signed_vol']:>8.4f} {rep['num_parts']:>5} "
            f"{rep['inverted_parts']:>4} {rep['boundary_edges']:>4} "
            f"{rep['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
