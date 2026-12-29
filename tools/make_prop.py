#!/usr/bin/env python3
"""Procedural low-poly 3D prop generator for Roblox (.glb with COLOR_0 vertex colors).

Zero third-party dependencies — includes a minimal, spec-compliant glTF 2.0
binary (.glb) exporter with POSITION, NORMAL, COLOR_0, and indices accessors.

Conventions:
- Units: meters (1 stud = 0.28 m in Roblox)
- Up axis: +Y
- Forward axis: +Z
- Origin: center of the model's base (min Y = 0.0)
- Shading: flat shading (per-face normals), no UVs, no textures
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from pathlib import Path
from typing import Callable, Iterable, List, Sequence, Tuple

Vec3 = Tuple[float, float, float]
ColorRGB = Tuple[float, float, float]


# ---------------------------------------------------------------------------
# Color helpers (sRGB hex -> linear RGB for glTF 2.0 COLOR_0)
# ---------------------------------------------------------------------------

def _srgb_channel_to_linear(c: float) -> float:
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(hex_color: str, brightness: float = 1.0) -> ColorRGB:
    """Convert '#rrggbb' sRGB color to linear RGB tuple for glTF COLOR_0."""
    h = hex_color.lstrip("#")
    r = min(1.0, max(0.0, (int(h[0:2], 16) / 255.0) * brightness))
    g = min(1.0, max(0.0, (int(h[2:4], 16) / 255.0) * brightness))
    b = min(1.0, max(0.0, (int(h[4:6], 16) / 255.0) * brightness))
    return (
        _srgb_channel_to_linear(r),
        _srgb_channel_to_linear(g),
        _srgb_channel_to_linear(b),
    )


# Muted, grounded color palette (calm, non-acidic Roblox style)
PALETTE = {
    "wood_main": hex_to_linear("#8b6343"),
    "wood_light": hex_to_linear("#9a7150"),
    "wood_dark": hex_to_linear("#6e4c32"),
    "wood_deep": hex_to_linear("#543824"),
    "wood_fence": hex_to_linear("#8f6c4a"),
    "wood_fence_dark": hex_to_linear("#745539"),
    "wood_bench": hex_to_linear("#936844"),
    "wood_bench_alt": hex_to_linear("#845c3c"),
    "metal_dark": hex_to_linear("#3f444d"),
    "metal_mid": hex_to_linear("#5d6470"),
    "metal_light": hex_to_linear("#7b8391"),
    "iron_dark": hex_to_linear("#353942"),
    "lamp_glass": hex_to_linear("#dfd2a6"),
    "lamp_inner": hex_to_linear("#efe4be"),
    "bollard_body": hex_to_linear("#3d424b"),
    "bollard_base": hex_to_linear("#30343c"),
    "reflective_white": hex_to_linear("#d4d9e0"),
    "cone_orange": hex_to_linear("#cf642b"),
    "cone_orange_dark": hex_to_linear("#b25220"),
    "cone_rubber": hex_to_linear("#32353b"),
    "concrete_main": hex_to_linear("#94989d"),
    "concrete_light": hex_to_linear("#a4a8ad"),
    "concrete_dark": hex_to_linear("#767a80"),
    "hazard_amber": hex_to_linear("#c48935"),
}


# ---------------------------------------------------------------------------
# Vector math helpers
# ---------------------------------------------------------------------------

def v_sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def v_scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def v_cross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_len(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a: Vec3) -> Vec3:
    length = v_len(a)
    if length < 1e-12:
        return (0.0, 1.0, 0.0)
    return (a[0] / length, a[1] / length, a[2] / length)


def rot_x(p: Vec3, angle: float, pivot: Vec3 = (0.0, 0.0, 0.0)) -> Vec3:
    x, y, z = v_sub(p, pivot)
    c, s = math.cos(angle), math.sin(angle)
    return (x + pivot[0], y * c - z * s + pivot[1], y * s + z * c + pivot[2])


def rot_y(p: Vec3, angle: float, pivot: Vec3 = (0.0, 0.0, 0.0)) -> Vec3:
    x, y, z = v_sub(p, pivot)
    c, s = math.cos(angle), math.sin(angle)
    return (x * c + z * s + pivot[0], y + pivot[1], -x * s + z * c + pivot[2])


def rot_z(p: Vec3, angle: float, pivot: Vec3 = (0.0, 0.0, 0.0)) -> Vec3:
    x, y, z = v_sub(p, pivot)
    c, s = math.cos(angle), math.sin(angle)
    return (x * c - y * s + pivot[0], x * s + y * c + pivot[1], z + pivot[2])


# ---------------------------------------------------------------------------
# Flat-shaded Mesh Builder & Minimal GLB 2.0 Exporter
# ---------------------------------------------------------------------------

class MeshBuilder:
    """Collects flat-shaded colored triangles and exports binary glTF 2.0 (.glb)."""

    def __init__(self, name: str = "Prop") -> None:
        self.name = name
        self.positions: List[Vec3] = []
        self.normals: List[Vec3] = []
        self.colors: List[ColorRGB] = []
        self.indices: List[int] = []

    @property
    def triangle_count(self) -> int:
        return len(self.indices) // 3

    def add_tri(self, v0: Vec3, v1: Vec3, v2: Vec3, color: ColorRGB) -> None:
        """Add a single CCW triangle with computed flat face normal."""
        e1 = v_sub(v1, v0)
        e2 = v_sub(v2, v0)
        cr = v_cross(e1, e2)
        if v_len(cr) < 1e-11:
            return
        n = v_norm(cr)
        base = len(self.positions)
        self.positions.extend((v0, v1, v2))
        self.normals.extend((n, n, n))
        self.colors.extend((color, color, color))
        self.indices.extend((base, base + 1, base + 2))

    def add_quad(self, v0: Vec3, v1: Vec3, v2: Vec3, v3: Vec3, color: ColorRGB) -> None:
        """Add a CCW quad (v0 -> v1 -> v2 -> v3) split into two flat triangles."""
        self.add_tri(v0, v1, v2, color)
        self.add_tri(v0, v2, v3, color)

    def add_convex_polygon(self, verts: Sequence[Vec3], color: ColorRGB) -> None:
        """Add a flat convex polygon as a triangle fan around its centroid."""
        n = len(verts)
        if n < 3:
            return
        if n == 3:
            self.add_tri(verts[0], verts[1], verts[2], color)
            return
        cx = sum(v[0] for v in verts) / n
        cy = sum(v[1] for v in verts) / n
        cz = sum(v[2] for v in verts) / n
        center = (cx, cy, cz)
        for i in range(n):
            self.add_tri(center, verts[i], verts[(i + 1) % n], color)

    def add_box(
        self,
        center: Vec3,
        size: Vec3,
        color: ColorRGB,
        transform: Callable[[Vec3], Vec3] | None = None,
    ) -> None:
        """Add an axis-aligned box centered at `center` with dimensions `size`."""
        cx, cy, cz = center
        hx, hy, hz = size[0] * 0.5, size[1] * 0.5, size[2] * 0.5
        pts = [
            (cx - hx, cy - hy, cz - hz),  # 0: -X -Y -Z
            (cx + hx, cy - hy, cz - hz),  # 1: +X -Y -Z
            (cx + hx, cy + hy, cz - hz),  # 2: +X +Y -Z
            (cx - hx, cy + hy, cz - hz),  # 3: -X +Y -Z
            (cx - hx, cy - hy, cz + hz),  # 4: -X -Y +Z
            (cx + hx, cy - hy, cz + hz),  # 5: +X -Y +Z
            (cx + hx, cy + hy, cz + hz),  # 6: +X +Y +Z
            (cx - hx, cy + hy, cz + hz),  # 7: -X +Y +Z
        ]
        if transform is not None:
            pts = [transform(p) for p in pts]

        # Outward CCW faces
        faces = [
            (4, 5, 6, 7),  # +Z
            (1, 0, 3, 2),  # -Z
            (5, 1, 2, 6),  # +X
            (0, 4, 7, 3),  # -X
            (7, 6, 2, 3),  # +Y
            (0, 1, 5, 4),  # -Y
        ]
        for a, b, c, d in faces:
            self.add_quad(pts[a], pts[b], pts[c], pts[d], color)

    def add_chamfered_beam(
        self,
        center: Vec3,
        size: Vec3,
        color: ColorRGB,
        chamfer: float = 0.01,
        axis: str = "x",
        transform: Callable[[Vec3], Vec3] | None = None,
    ) -> None:
        """Add a beam with an 8-sided chamfered cross-section along `axis` ('x','y','z')."""
        cx, cy, cz = center
        sx, sy, sz = size
        if axis == "x":
            half_len = sx * 0.5
            ha, hb = sy * 0.5, sz * 0.5
            ch = min(chamfer, ha * 0.45, hb * 0.45)
            # 2D octagon in (Y, Z), CCW looking from +X (so e1 x +X = outward)
            profile_2d = [
                (ha - ch, -hb),
                (ha, -hb + ch),
                (ha, hb - ch),
                (ha - ch, hb),
                (-ha + ch, hb),
                (-ha, hb - ch),
                (-ha, -hb + ch),
                (-ha + ch, -hb),
            ]
            ring0 = [(cx - half_len, cy + a, cz + b) for a, b in profile_2d]
            ring1 = [(cx + half_len, cy + a, cz + b) for a, b in profile_2d]
        elif axis == "y":
            half_len = sy * 0.5
            ha, hb = sx * 0.5, sz * 0.5
            ch = min(chamfer, ha * 0.45, hb * 0.45)
            # 2D octagon in (X, Z), CCW looking from +Y -> (x, -z) order
            profile_2d = [
                (ha - ch, -hb),
                (ha, -hb + ch),
                (ha, hb - ch),
                (ha - ch, hb),
                (-ha + ch, hb),
                (-ha, hb - ch),
                (-ha, -hb + ch),
                (-ha + ch, -hb),
            ]
            # Wait: check outward normal from +Y:
            # (+X, +Z) -> (+X, -Z) is CCW when viewed from +Y?
            # e1 = (0, 0, -1), e2 = (-1, 0, 0) -> e1 x e2 = (0, +1, 0). Yes!
            profile_2d = list(reversed(profile_2d))
            ring0 = [(cx + a, cy - half_len, cz + b) for a, b in profile_2d]
            ring1 = [(cx + a, cy + half_len, cz + b) for a, b in profile_2d]
        else:  # axis == "z"
            half_len = sz * 0.5
            ha, hb = sx * 0.5, sy * 0.5
            ch = min(chamfer, ha * 0.45, hb * 0.45)
            # 2D octagon in (X, Y), CCW looking from +Z
            profile_2d = [
                (ha, -hb + ch),
                (ha, hb - ch),
                (ha - ch, hb),
                (-ha + ch, hb),
                (-ha, hb - ch),
                (-ha, -hb + ch),
                (-ha + ch, -hb),
                (ha - ch, -hb),
            ]
            ring0 = [(cx + a, cy + b, cz - half_len) for a, b in profile_2d]
            ring1 = [(cx + a, cy + b, cz + half_len) for a, b in profile_2d]

        if transform is not None:
            ring0 = [transform(p) for p in ring0]
            ring1 = [transform(p) for p in ring1]

        self.add_loft_rings([ring0, ring1], [color], cap_start=True, cap_end=True)

    def add_loft_rings(
        self,
        rings: Sequence[Sequence[Vec3]],
        band_colors: Sequence[ColorRGB],
        cap_start: bool = False,
        cap_end: bool = False,
        cap_start_color: ColorRGB | None = None,
        cap_end_color: ColorRGB | None = None,
        per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
    ) -> None:
        """Connect consecutive closed rings (same vertex count, CCW looking from end -> start).

        Convention: When looking from ring[i+1] back toward ring[i] (i.e. along -axis),
        ring vertices go counter-clockwise so that:
        - end cap (ring[-1]) uses ring[-1] directly (normal points along +axis)
        - start cap (ring[0]) uses reversed(ring[0]) (normal points along -axis)
        - side quad (r0[j], r0[j+1], r1[j+1], r1[j]) has outward normal!
        """
        n_rings = len(rings)
        if n_rings < 2:
            return
        seg = len(rings[0])
        for b in range(n_rings - 1):
            r0 = rings[b]
            r1 = rings[b + 1]
            default_col = band_colors[b % len(band_colors)]
            for j in range(seg):
                jn = (j + 1) % seg
                col = (
                    per_segment_colors[b][j % len(per_segment_colors[b])]
                    if per_segment_colors is not None
                    else default_col
                )
                self.add_quad(r0[j], r0[jn], r1[jn], r1[j], col)

        if cap_start:
            c0 = cap_start_color if cap_start_color is not None else band_colors[0]
            self.add_convex_polygon(list(reversed(rings[0])), c0)
        if cap_end:
            c1 = cap_end_color if cap_end_color is not None else band_colors[-1]
            self.add_convex_polygon(list(rings[-1]), c1)

    def add_lathe_y(
        self,
        profile: Sequence[Tuple[float, float]],
        segments: int,
        band_colors: Sequence[ColorRGB],
        center_xz: Tuple[float, float] = (0.0, 0.0),
        angle_offset: float = 0.0,
        cap_bottom: bool = True,
        cap_top: bool = True,
        cap_bottom_color: ColorRGB | None = None,
        cap_top_color: ColorRGB | None = None,
        per_segment_colors: Sequence[Sequence[ColorRGB]] | None = None,
    ) -> None:
        """Revolve a 2D (radius, y) profile around a vertical axis."""
        cx, cz = center_xz
        rings: List[List[Vec3]] = []
        for r, y in profile:
            ring: List[Vec3] = []
            for j in range(segments):
                # Going -angle around Y produces CCW when viewed from +Y:
                # angle 0 -> (+r, 0), angle -pi/2 -> (0, -r) -> Wait:
                # v0=(1,0,0), v1=(0,0,-1), v2=(-1,0,0):
                # (v1-v0)x(v2-v0) = (-1,0,-1)x(-2,0,0) = (0, +2, 0) -> +Y!
                theta = angle_offset - (2.0 * math.pi * j) / segments
                x = cx + r * math.cos(theta)
                z = cz + r * math.sin(theta)
                ring.append((x, y, z))
            rings.append(ring)

        self.add_loft_rings(
            rings,
            band_colors,
            cap_start=cap_bottom,
            cap_end=cap_top,
            cap_start_color=cap_bottom_color,
            cap_end_color=cap_top_color,
            per_segment_colors=per_segment_colors,
        )

    def add_cylinder_between(
        self,
        p0: Vec3,
        p1: Vec3,
        r0: float,
        r1: float,
        segments: int,
        color: ColorRGB,
        cap_start: bool = True,
        cap_end: bool = True,
    ) -> None:
        """Add a tapered cylinder/frustum between two 3D points p0 -> p1."""
        axis = v_sub(p1, p0)
        if v_len(axis) < 1e-9:
            return
        w = v_norm(axis)
        ref = (0.0, 1.0, 0.0) if abs(w[1]) < 0.92 else (1.0, 0.0, 0.0)
        u = v_norm(v_cross(ref, w))
        v = v_cross(w, u)  # Right-handed basis (u, v, w): u x v = w

        ring0: List[Vec3] = []
        ring1: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            cu, sv = math.cos(theta), math.sin(theta)
            dir_vec = v_add(v_scale(u, cu), v_scale(v, sv))
            ring0.append(v_add(p0, v_scale(dir_vec, r0)))
            ring1.append(v_add(p1, v_scale(dir_vec, r1)))

        self.add_loft_rings(
            [ring0, ring1],
            [color],
            cap_start=cap_start,
            cap_end=cap_end,
        )

    def translate(self, dx: float, dy: float, dz: float) -> None:
        self.positions = [(x + dx, y + dy, z + dz) for x, y, z in self.positions]

    def bounds(self) -> Tuple[Vec3, Vec3]:
        if not self.positions:
            return ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        xs = [p[0] for p in self.positions]
        ys = [p[1] for p in self.positions]
        zs = [p[2] for p in self.positions]
        return ((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))

    def dimensions(self) -> Vec3:
        bmin, bmax = self.bounds()
        return (bmax[0] - bmin[0], bmax[1] - bmin[1], bmax[2] - bmin[2])

    def ground_to_zero(self, center_xz: bool = False) -> None:
        """Ensure min Y sits exactly at 0.0 (and optionally center X/Z)."""
        bmin, bmax = self.bounds()
        dx = -0.5 * (bmin[0] + bmax[0]) if center_xz else 0.0
        dy = -bmin[1]
        dz = -0.5 * (bmin[2] + bmax[2]) if center_xz else 0.0
        if abs(dx) > 1e-9 or abs(dy) > 1e-9 or abs(dz) > 1e-9:
            self.translate(dx, dy, dz)

    def to_glb_bytes(self) -> bytes:
        """Pack mesh into a valid binary glTF 2.0 (.glb) byte stream."""
        num_verts = len(self.positions)
        num_indices = len(self.indices)
        if num_verts == 0 or num_indices == 0:
            raise ValueError("Cannot export an empty mesh.")

        pos_min, pos_max = self.bounds()

        # Pack binary chunks (each padded to 4-byte alignment)
        def pad4(data: bytes) -> bytes:
            rem = len(data) % 4
            return data + (b"\x00" * (4 - rem) if rem else b"")

        pos_buf = bytearray()
        for x, y, z in self.positions:
            pos_buf += struct.pack("<3f", x, y, z)
        pos_bytes = pad4(bytes(pos_buf))

        norm_buf = bytearray()
        for nx, ny, nz in self.normals:
            norm_buf += struct.pack("<3f", nx, ny, nz)
        norm_bytes = pad4(bytes(norm_buf))

        col_buf = bytearray()
        for r, g, b in self.colors:
            col_buf += struct.pack("<3f", r, g, b)
        col_bytes = pad4(bytes(col_buf))

        use_u32 = num_verts >= 65535
        idx_fmt = "<I" if use_u32 else "<H"
        idx_component_type = 5125 if use_u32 else 5123  # UNSIGNED_INT / UNSIGNED_SHORT
        idx_raw = bytearray()
        for idx in self.indices:
            idx_raw += struct.pack(idx_fmt, idx)
        idx_unpadded_len = len(idx_raw)
        idx_bytes = pad4(bytes(idx_raw))

        # Assemble single BIN buffer
        offset_pos = 0
        offset_norm = offset_pos + len(pos_bytes)
        offset_col = offset_norm + len(norm_bytes)
        offset_idx = offset_col + len(col_bytes)
        bin_chunk = pos_bytes + norm_bytes + col_bytes + idx_bytes

        gltf = {
            "asset": {
                "version": "2.0",
                "generator": "make_prop.py (Roblox Low-Poly Prop Generator)",
            },
            "scene": 0,
            "scenes": [{"name": "Scene", "nodes": [0]}],
            "nodes": [{"name": self.name, "mesh": 0}],
            "materials": [
                {
                    "name": "VertexColorMat",
                    "pbrMetallicRoughness": {
                        "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                        "metallicFactor": 0.05,
                        "roughnessFactor": 0.78,
                    },
                    "doubleSided": False,
                }
            ],
            "meshes": [
                {
                    "name": self.name,
                    "primitives": [
                        {
                            "attributes": {
                                "POSITION": 0,
                                "NORMAL": 1,
                                "COLOR_0": 2,
                            },
                            "indices": 3,
                            "material": 0,
                            "mode": 4,  # TRIANGLES
                        }
                    ],
                }
            ],
            "buffers": [{"byteLength": len(bin_chunk)}],
            "bufferViews": [
                {
                    "buffer": 0,
                    "byteOffset": offset_pos,
                    "byteLength": len(pos_bytes),
                    "target": 34962,  # ARRAY_BUFFER
                },
                {
                    "buffer": 0,
                    "byteOffset": offset_norm,
                    "byteLength": len(norm_bytes),
                    "target": 34962,
                },
                {
                    "buffer": 0,
                    "byteOffset": offset_col,
                    "byteLength": len(col_bytes),
                    "target": 34962,
                },
                {
                    "buffer": 0,
                    "byteOffset": offset_idx,
                    "byteLength": idx_unpadded_len,
                    "target": 34963,  # ELEMENT_ARRAY_BUFFER
                },
            ],
            "accessors": [
                {
                    "bufferView": 0,
                    "componentType": 5126,  # FLOAT
                    "count": num_verts,
                    "type": "VEC3",
                    "min": [round(pos_min[0], 6), round(pos_min[1], 6), round(pos_min[2], 6)],
                    "max": [round(pos_max[0], 6), round(pos_max[1], 6), round(pos_max[2], 6)],
                },
                {
                    "bufferView": 1,
                    "componentType": 5126,
                    "count": num_verts,
                    "type": "VEC3",
                },
                {
                    "bufferView": 2,
                    "componentType": 5126,
                    "count": num_verts,
                    "type": "VEC3",
                },
                {
                    "bufferView": 3,
                    "componentType": idx_component_type,
                    "count": num_indices,
                    "type": "SCALAR",
                    "min": [0],
                    "max": [num_verts - 1],
                },
            ],
        }

        json_raw = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        json_pad = (4 - (len(json_raw) % 4)) % 4
        json_chunk = json_raw + (b" " * json_pad)

        total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)

        header = struct.pack("<4sII", b"glTF", 2, total_length)
        chunk0 = struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
        chunk1 = struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk
        return header + chunk0 + chunk1


def export_multi_node_glb(
    root_name: str,
    parts: Sequence[Tuple[str, MeshBuilder, Vec3]],
) -> bytes:
    """Pack multiple named MeshBuilders into one glTF 2.0 (.glb) with per-node pivot translations.

    Each entry in `parts` is `(node_name, mesh, pivot)`.
    Vertex positions in `mesh` are expected in model/world space and are stored relative to
    `pivot` so that `node.translation == pivot` reconstructs the exact world silhouette while
    rotating a node around its local origin pivots cleanly around `pivot`.
    """
    if not parts:
        raise ValueError("Cannot export empty multi-node GLB.")

    def pad4(data: bytes) -> bytes:
        rem = len(data) % 4
        return data + (b"\x00" * (4 - rem) if rem else b"")

    bin_chunks: List[bytes] = []
    bin_offset = 0
    buffer_views: List[Dict[str, object]] = []
    accessors: List[Dict[str, object]] = []
    meshes_json: List[Dict[str, object]] = []
    nodes_json: List[Dict[str, object]] = [
        {"name": root_name, "children": list(range(1, len(parts) + 1))}
    ]

    for part_idx, (node_name, mesh, pivot) in enumerate(parts):
        num_verts = len(mesh.positions)
        num_indices = len(mesh.indices)
        if num_verts == 0 or num_indices == 0:
            raise ValueError(f"Part {node_name!r} has empty geometry.")

        px, py, pz = pivot
        local_pos = [(x - px, y - py, z - pz) for (x, y, z) in mesh.positions]
        xs = [p[0] for p in local_pos]
        ys = [p[1] for p in local_pos]
        zs = [p[2] for p in local_pos]
        pos_min = [round(min(xs), 6), round(min(ys), 6), round(min(zs), 6)]
        pos_max = [round(max(xs), 6), round(max(ys), 6), round(max(zs), 6)]

        pos_buf = bytearray()
        for x, y, z in local_pos:
            pos_buf += struct.pack("<3f", x, y, z)
        pos_bytes = pad4(bytes(pos_buf))

        norm_buf = bytearray()
        for nx, ny, nz in mesh.normals:
            norm_buf += struct.pack("<3f", nx, ny, nz)
        norm_bytes = pad4(bytes(norm_buf))

        col_buf = bytearray()
        for r, g, b in mesh.colors:
            col_buf += struct.pack("<3f", r, g, b)
        col_bytes = pad4(bytes(col_buf))

        use_u32 = num_verts >= 65535
        idx_fmt = "<I" if use_u32 else "<H"
        idx_component_type = 5125 if use_u32 else 5123
        idx_raw = bytearray()
        for idx in mesh.indices:
            idx_raw += struct.pack(idx_fmt, idx)
        idx_unpadded_len = len(idx_raw)
        idx_bytes = pad4(bytes(idx_raw))

        bv_base = len(buffer_views)
        acc_base = len(accessors)

        for chunk_data, unpadded_len, target in (
            (pos_bytes, len(pos_bytes), 34962),
            (norm_bytes, len(norm_bytes), 34962),
            (col_bytes, len(col_bytes), 34962),
            (idx_bytes, idx_unpadded_len, 34963),
        ):
            buffer_views.append(
                {
                    "buffer": 0,
                    "byteOffset": bin_offset,
                    "byteLength": unpadded_len,
                    "target": target,
                }
            )
            bin_chunks.append(chunk_data)
            bin_offset += len(chunk_data)

        accessors.extend(
            [
                {
                    "bufferView": bv_base,
                    "componentType": 5126,
                    "count": num_verts,
                    "type": "VEC3",
                    "min": pos_min,
                    "max": pos_max,
                },
                {
                    "bufferView": bv_base + 1,
                    "componentType": 5126,
                    "count": num_verts,
                    "type": "VEC3",
                },
                {
                    "bufferView": bv_base + 2,
                    "componentType": 5126,
                    "count": num_verts,
                    "type": "VEC3",
                },
                {
                    "bufferView": bv_base + 3,
                    "componentType": idx_component_type,
                    "count": num_indices,
                    "type": "SCALAR",
                    "min": [0],
                    "max": [num_verts - 1],
                },
            ]
        )

        meshes_json.append(
            {
                "name": node_name,
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": acc_base,
                            "NORMAL": acc_base + 1,
                            "COLOR_0": acc_base + 2,
                        },
                        "indices": acc_base + 3,
                        "material": 0,
                        "mode": 4,
                    }
                ],
            }
        )

        node_entry: Dict[str, object] = {
            "name": node_name,
            "mesh": part_idx,
        }
        if abs(px) > 1e-7 or abs(py) > 1e-7 or abs(pz) > 1e-7:
            node_entry["translation"] = [round(px, 6), round(py, 6), round(pz, 6)]
        nodes_json.append(node_entry)

    bin_chunk = b"".join(bin_chunks)
    gltf = {
        "asset": {
            "version": "2.0",
            "generator": "make_prop.py (Roblox Multi-Node Low-Poly Generator)",
        },
        "scene": 0,
        "scenes": [{"name": "Scene", "nodes": [0]}],
        "nodes": nodes_json,
        "materials": [
            {
                "name": "VertexColorMat",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.78,
                },
                "doubleSided": False,
            }
        ],
        "meshes": meshes_json,
        "buffers": [{"byteLength": len(bin_chunk)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }

    json_raw = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    json_pad = (4 - (len(json_raw) % 4)) % 4
    json_chunk = json_raw + (b" " * json_pad)

    total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    header = struct.pack("<4sII", b"glTF", 2, total_length)
    chunk0 = struct.pack("<I4s", len(json_chunk), b"JSON") + json_chunk
    chunk1 = struct.pack("<I4s", len(bin_chunk), b"BIN\x00") + bin_chunk
    return header + chunk0 + chunk1


# ---------------------------------------------------------------------------
# 8 Parameterized Low-Poly Roblox Prop Generators
# ---------------------------------------------------------------------------

def make_barrel(
    height: float = 1.2,
    radius: float = 0.36,
    bulge: float = 0.06,
    segments: int = 12,
) -> MeshBuilder:
    """1) 12-sided wooden barrel with two metal hoops, height 1.2 m."""
    m = MeshBuilder("Barrel")

    r_end = radius
    r_mid = radius + bulge
    r_inner = radius - 0.045
    recess = 0.055

    # Profile from recessed bottom lid -> chime -> belly -> top chime -> recessed top lid
    profile = [
        (r_inner, recess),
        (r_inner, 0.0),
        (r_end, 0.0),
        (r_end + bulge * 0.45, height * 0.16),
        (r_end + bulge * 0.88, height * 0.34),
        (r_mid, height * 0.50),
        (r_end + bulge * 0.88, height * 0.66),
        (r_end + bulge * 0.45, height * 0.84),
        (r_end, height),
        (r_inner, height),
        (r_inner, height - recess),
    ]

    # Subtle stave-to-stave wood variation for authentic stylized look
    stave_cols = [
        PALETTE["wood_main"] if i % 2 == 0 else PALETTE["wood_light"]
        for i in range(segments)
    ]
    rim_cols = [PALETTE["wood_dark"]] * segments
    inner_cols = [PALETTE["wood_deep"]] * segments

    # 10 bands between 11 profile points
    band_per_seg = [
        inner_cols,   # bottom inner wall
        rim_cols,     # bottom chime ring
        stave_cols,   # lower stave 1
        stave_cols,   # lower stave 2
        stave_cols,   # mid-lower stave
        stave_cols,   # mid-upper stave
        stave_cols,   # upper stave 2
        stave_cols,   # upper stave 1
        rim_cols,     # top chime ring
        inner_cols,   # top inner wall
    ]

    m.add_lathe_y(
        profile,
        segments=segments,
        band_colors=[PALETTE["wood_main"]],
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=PALETTE["wood_dark"],
        cap_top_color=PALETTE["wood_dark"],
        per_segment_colors=band_per_seg,
    )

    # Recessed top wooden lid planks + bung plug
    plank_w = (r_inner * 1.65) / 4.0
    for idx in range(4):
        px = -r_inner * 0.825 + (idx + 0.5) * plank_w
        half_z = math.sqrt(max(0.01, r_inner * r_inner - px * px)) * 0.92
        col = PALETTE["wood_main"] if idx % 2 == 0 else PALETTE["wood_light"]
        m.add_box((px, height - recess + 0.008, 0.0), (plank_w * 0.92, 0.016, half_z * 2.0), col)

    # Small wooden bung plug on the top lid (towards +Z)
    m.add_lathe_y(
        [(0.026, height - recess + 0.014), (0.024, height - recess + 0.032)],
        segments=8,
        band_colors=[PALETTE["wood_deep"]],
        center_xz=(0.0, r_inner * 0.42),
        cap_bottom=False,
        cap_top=True,
        cap_top_color=PALETTE["wood_dark"],
    )

    # Helper to interpolate barrel outer radius at a given y
    def barrel_r_at(y: float) -> float:
        t = (y / height) * 2.0 - 1.0  # -1..1
        return r_end + bulge * max(0.0, 1.0 - t * t)

    # Two metallic hoops
    hoop_heights = [height * 0.25, height * 0.75]
    hoop_band = 0.075
    hoop_thick = 0.016
    for hy in hoop_heights:
        y0 = hy - hoop_band * 0.5
        y1 = hy + hoop_band * 0.5
        r0_in = barrel_r_at(y0) - 0.004
        r1_in = barrel_r_at(y1) - 0.004
        r0_out = barrel_r_at(y0) + hoop_thick
        r1_out = barrel_r_at(y1) + hoop_thick
        hoop_prof = [
            (r0_in, y0),
            (r0_out, y0 + 0.006),
            (r1_out, y1 - 0.006),
            (r1_in, y1),
        ]
        m.add_lathe_y(
            hoop_prof,
            segments=segments,
            band_colors=[PALETTE["metal_dark"], PALETTE["metal_mid"], PALETTE["metal_dark"]],
            cap_bottom=False,
            cap_top=False,
        )

        # Hoop clasp plate + 2 rivets on the front (+Z) side
        r_front = max(r0_out, r1_out) + 0.004
        m.add_box((0.0, hy, r_front), (0.08, hoop_band * 1.05, 0.014), PALETTE["metal_dark"])
        for rx in (-0.022, 0.022):
            m.add_box((rx, hy, r_front + 0.009), (0.015, 0.015, 0.01), PALETTE["metal_light"])

    m.ground_to_zero(center_xz=True)
    return m


def make_crate(
    width: float = 1.0,
    height: float = 1.0,
    depth: float = 1.0,
    frame_thickness: float = 0.11,
) -> MeshBuilder:
    """2) Wooden crate 1x1x1 m with reinforced frame edges, braces, and corner brackets."""
    m = MeshBuilder("Crate")
    ft = frame_thickness
    inset = 0.035

    # Core solid box (prevents any light leaks between planks)
    m.add_box(
        (0.0, height * 0.5, 0.0),
        (width - inset * 2.2, height - inset * 2.2, depth - inset * 2.2),
        PALETTE["wood_deep"],
    )

    # Recessed planks on all 4 vertical sides + top + bottom (4 planks per face)
    n_planks = 4
    inner_w = width - ft * 1.9
    inner_h = height - ft * 1.9
    inner_d = depth - ft * 1.9
    plank_thick = 0.022

    # +Z and -Z faces (horizontal planks)
    ph = inner_h / n_planks
    for sgn in (-1.0, 1.0):
        z_pos = sgn * (depth * 0.5 - inset)
        for i in range(n_planks):
            py = height * 0.5 - inner_h * 0.5 + (i + 0.5) * ph
            col = PALETTE["wood_main"] if i % 2 == 0 else PALETTE["wood_light"]
            m.add_box((0.0, py, z_pos), (inner_w, ph * 0.88, plank_thick), col)

    # +X and -X faces (horizontal planks)
    for sgn in (-1.0, 1.0):
        x_pos = sgn * (width * 0.5 - inset)
        for i in range(n_planks):
            py = height * 0.5 - inner_h * 0.5 + (i + 0.5) * ph
            col = PALETTE["wood_main"] if i % 2 == 0 else PALETTE["wood_light"]
            m.add_box((x_pos, py, 0.0), (plank_thick, ph * 0.88, inner_d), col)

    # +Y and -Y faces (planks running along X)
    pd = inner_d / n_planks
    for y_pos in (inset, height - inset):
        for i in range(n_planks):
            pz = -inner_d * 0.5 + (i + 0.5) * pd
            col = PALETTE["wood_main"] if i % 2 == 0 else PALETTE["wood_light"]
            m.add_box((0.0, y_pos, pz), (inner_w, plank_thick, pd * 0.88), col)

    # 12 Reinforced outer frame edges forming exact width x height x depth
    hx, hz = width * 0.5, depth * 0.5
    # 4 vertical corner posts
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.add_box(
                (sx * (hx - ft * 0.5), height * 0.5, sz * (hz - ft * 0.5)),
                (ft, height, ft),
                PALETTE["wood_dark"],
            )
    # 4 horizontal beams along X (top & bottom, front & back)
    x_span = width - ft * 2.0
    for sy_pos in (ft * 0.5, height - ft * 0.5):
        for sz in (-1.0, 1.0):
            m.add_box(
                (0.0, sy_pos, sz * (hz - ft * 0.5)),
                (x_span, ft, ft),
                PALETTE["wood_dark"],
            )
    # 4 horizontal beams along Z (top & bottom, left & right)
    z_span = depth - ft * 2.0
    for sy_pos in (ft * 0.5, height - ft * 0.5):
        for sx in (-1.0, 1.0):
            m.add_box(
                (sx * (hx - ft * 0.5), sy_pos, 0.0),
                (ft, ft, z_span),
                PALETTE["wood_dark"],
            )

    # Diagonal reinforcing braces on the 4 vertical faces
    diag_w = ft * 0.78
    diag_thick = 0.032
    diag_len_xy = math.hypot(width - ft * 2.05, height - ft * 2.05) * 0.96
    diag_ang_xy = math.atan2(height - ft * 2.0, width - ft * 2.0)
    for sgn in (-1.0, 1.0):
        z_pos = sgn * (hz - inset * 0.6)
        ang = diag_ang_xy if sgn > 0 else -diag_ang_xy
        m.add_box(
            (0.0, height * 0.5, z_pos),
            (diag_len_xy, diag_w, diag_thick),
            PALETTE["wood_dark"],
            transform=lambda p, a=ang: rot_z(p, a, (0.0, height * 0.5, 0.0)),
        )

    diag_len_zy = math.hypot(depth - ft * 2.05, height - ft * 2.05) * 0.96
    diag_ang_zy = math.atan2(height - ft * 2.0, depth - ft * 2.0)
    for sgn in (-1.0, 1.0):
        x_pos = sgn * (hx - inset * 0.6)
        ang = diag_ang_zy if sgn > 0 else -diag_ang_zy
        m.add_box(
            (x_pos, height * 0.5, 0.0),
            (diag_thick, diag_w, diag_len_zy),
            PALETTE["wood_dark"],
            transform=lambda p, a=ang: rot_x(p, a, (0.0, height * 0.5, 0.0)),
        )

    # 8 metal corner reinforcements (kept flush within 1x1x1 bounds)
    cap_s = ft * 1.04
    cap_t = 0.012
    for sx in (-1.0, 1.0):
        for sy_i, sy_base in enumerate((0.0, height)):
            sy_dir = 1.0 if sy_i == 0 else -1.0
            for sz in (-1.0, 1.0):
                # 3 thin plates meeting cleanly at the outer corner without exceeding bounds
                cx = sx * (hx - cap_s * 0.5)
                cy = sy_base + sy_dir * (cap_s * 0.5)
                cz = sz * (hz - cap_s * 0.5)
                m.add_box((cx, cy, sz * (hz - cap_t * 0.45)), (cap_s, cap_s, cap_t), PALETTE["metal_dark"])
                m.add_box((sx * (hx - cap_t * 0.45), cy, cz), (cap_t, cap_s, cap_s), PALETTE["metal_dark"])
                m.add_box((cx, sy_base + sy_dir * (cap_t * 0.45), cz), (cap_s, cap_t, cap_s), PALETTE["metal_dark"])

    m.ground_to_zero(center_xz=True)
    return m


def make_fence(
    length: float = 2.0,
    height: float = 1.25,
    post_width: float = 0.14,
) -> MeshBuilder:
    """3) Fence section 2 m wide: two posts + 3 horizontal rails."""
    m = MeshBuilder("Fence")

    # Posts positioned so total outer X span (including base plinths) is exact `length` (2.0 m)
    plinth_width = post_width + 0.04
    post_x = (length - plinth_width) * 0.5
    post_h = height - 0.055  # leave room for pyramidal cap to hit exact `height`

    for sx in (-1.0, 1.0):
        px = sx * post_x
        # Concrete/metal base plinth collar at y=0
        m.add_chamfered_beam(
            (px, 0.05, 0.0),
            (plinth_width, 0.10, plinth_width),
            PALETTE["concrete_dark"],
            chamfer=0.018,
            axis="y",
        )
        # Main chamfered wooden post
        m.add_chamfered_beam(
            (px, 0.10 + (post_h - 0.10) * 0.5, 0.0),
            (post_width, post_h - 0.10, post_width),
            PALETTE["wood_fence_dark"],
            chamfer=0.015,
            axis="y",
        )
        # Decorative collar under cap
        m.add_chamfered_beam(
            (px, post_h + 0.012, 0.0),
            (post_width + 0.024, 0.024, post_width + 0.024),
            PALETTE["wood_dark"],
            chamfer=0.012,
            axis="y",
        )
        # Pyramidal wooden cap reaching exact `height`
        cap_r = (post_width + 0.012) * 0.5
        base_ring = [
            (px + cap_r, post_h + 0.024, -cap_r),
            (px - cap_r, post_h + 0.024, -cap_r),
            (px - cap_r, post_h + 0.024, cap_r),
            (px + cap_r, post_h + 0.024, cap_r),
        ]
        top_r = 0.018
        top_ring = [
            (px + top_r, height, -top_r),
            (px - top_r, height, -top_r),
            (px - top_r, height, top_r),
            (px + top_r, height, top_r),
        ]
        m.add_loft_rings(
            [base_ring, top_ring],
            [PALETTE["wood_fence"]],
            cap_start=True,
            cap_end=True,
            cap_end_color=PALETTE["wood_light"],
        )

    # 3 horizontal rails spanning between the two posts
    rail_span = length - post_width * 1.4
    rail_heights = [height * 0.25, height * 0.54, height * 0.82]
    rail_h = 0.115
    rail_thick = 0.052
    rail_z = 0.018  # slightly forward (+Z) face of the fence

    for idx, ry in enumerate(rail_heights):
        col = PALETTE["wood_fence"] if idx != 1 else PALETTE["wood_light"]
        m.add_chamfered_beam(
            (0.0, ry, rail_z),
            (rail_span, rail_h, rail_thick),
            col,
            chamfer=0.01,
            axis="x",
        )

        # Metal mounting brackets & bolt heads at both ends of each rail
        for sx in (-1.0, 1.0):
            bx = sx * (post_x - post_width * 0.5 - 0.018)
            m.add_box(
                (bx, ry, rail_z),
                (0.055, rail_h + 0.016, rail_thick + 0.016),
                PALETTE["metal_dark"],
            )
            # Front & back bolt heads
            for sz in (-1.0, 1.0):
                for dy in (-0.026, 0.026):
                    m.add_box(
                        (bx, ry + dy, rail_z + sz * (rail_thick * 0.5 + 0.012)),
                        (0.018, 0.018, 0.012),
                        PALETTE["metal_light"],
                    )

    m.ground_to_zero(center_xz=True)
    return m


def make_lamppost(
    height: float = 4.0,
    arm_reach: float = 0.95,
) -> MeshBuilder:
    """4) Street lamppost 4 m tall with angled bracket arm and lantern facing +Z."""
    m = MeshBuilder("Lamppost")
    segs = 10

    # Base plinth + stepped cast-iron pedestal (centered at x=0, z=0)
    base_profile = [
        (0.24, 0.0),
        (0.24, 0.09),
        (0.19, 0.14),
        (0.175, 0.48),
        (0.14, 0.56),
        (0.155, 0.60),
        (0.12, 0.66),
    ]
    m.add_lathe_y(
        base_profile,
        segments=segs,
        band_colors=[
            PALETTE["iron_dark"],
            PALETTE["metal_dark"],
            PALETTE["iron_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_dark"],
            PALETTE["iron_dark"],
        ],
        cap_bottom=True,
        cap_top=False,
        cap_bottom_color=PALETTE["iron_dark"],
    )

    # Main tapered vertical pole up to top finial
    pole_top = height - 0.12
    pole_profile = [
        (0.105, 0.66),
        (0.092, 1.60),
        (0.112, 1.64),  # mid decorative collar
        (0.112, 1.70),
        (0.088, 1.74),
        (0.070, 3.25),
        (0.085, 3.30),  # upper mount collar
        (0.085, 3.42),
        (0.068, 3.46),
        (0.062, pole_top),
        (0.078, pole_top + 0.025),
        (0.032, height - 0.025),
        (0.008, height),
    ]
    m.add_lathe_y(
        pole_profile,
        segments=segs,
        band_colors=[
            PALETTE["metal_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_mid"],
            PALETTE["metal_dark"],
            PALETTE["metal_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_mid"],
            PALETTE["metal_dark"],
            PALETTE["metal_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_dark"],
            PALETTE["metal_light"],
        ],
        cap_bottom=False,
        cap_top=True,
        cap_top_color=PALETTE["metal_light"],
    )

    # Angled bracket arm extending toward +Z
    arm_p0 = (0.0, 3.36, 0.04)
    arm_p1 = (0.0, 3.74, arm_reach * 0.56)
    arm_p2 = (0.0, 3.86, arm_reach)
    m.add_cylinder_between(arm_p0, arm_p1, 0.042, 0.035, 8, PALETTE["metal_dark"])
    m.add_cylinder_between(arm_p1, arm_p2, 0.035, 0.030, 8, PALETTE["metal_dark"])

    # Lower diagonal brace strut under the arm
    strut_p0 = (0.0, 2.95, 0.05)
    strut_p1 = (0.0, 3.66, arm_reach * 0.48)
    m.add_cylinder_between(strut_p0, strut_p1, 0.024, 0.022, 8, PALETTE["iron_dark"])

    # Decorative brace collar on pole at strut attachment
    m.add_lathe_y(
        [(0.082, 2.90), (0.092, 2.93), (0.092, 2.99), (0.082, 3.02)],
        segments=segs,
        band_colors=[PALETTE["metal_mid"]],
        cap_bottom=True,
        cap_top=True,
    )

    # Lantern housing (плафон) suspended at arm_p2
    lx, ly, lz = arm_p2
    lantern_segs = 8
    # Hood + metal cap (from ly+0.02 down to ly-0.13)
    hood_profile = [
        (0.19, ly - 0.12),
        (0.21, ly - 0.10),
        (0.14, ly - 0.03),
        (0.06, ly + 0.02),
        (0.035, ly + 0.06),
        (0.015, ly + 0.09),
    ]
    m.add_lathe_y(
        hood_profile,
        segments=lantern_segs,
        band_colors=[
            PALETTE["metal_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_dark"],
            PALETTE["metal_mid"],
            PALETTE["metal_light"],
        ],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=PALETTE["lamp_inner"],
    )

    # Warm cream glass diffuser (muted, non-neon)
    glass_top = ly - 0.12
    glass_bot = ly - 0.40
    glass_profile = [
        (0.11, glass_bot),
        (0.165, glass_top),
    ]
    m.add_lathe_y(
        glass_profile,
        segments=lantern_segs,
        band_colors=[PALETTE["lamp_glass"]],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=False,
        cap_bottom_color=PALETTE["lamp_inner"],
    )

    # Bottom metal ring + finial under diffuser
    bot_profile = [
        (0.014, glass_bot - 0.075),
        (0.045, glass_bot - 0.035),
        (0.125, glass_bot - 0.015),
        (0.125, glass_bot + 0.015),
    ]
    m.add_lathe_y(
        bot_profile,
        segments=lantern_segs,
        band_colors=[PALETTE["metal_mid"], PALETTE["metal_dark"], PALETTE["metal_dark"]],
        center_xz=(lx, lz),
        cap_bottom=True,
        cap_top=True,
    )

    # 4 vertical metal ribs around the glass lantern
    for k in range(4):
        ang = (math.pi * 0.25) + k * (math.pi * 0.5)
        ca, sa = math.cos(ang), math.sin(ang)
        p_bot = (lx + ca * 0.122, glass_bot, lz + sa * 0.122)
        p_top = (lx + ca * 0.175, glass_top + 0.005, lz + sa * 0.175)
        m.add_cylinder_between(p_bot, p_top, 0.012, 0.012, 6, PALETTE["iron_dark"])

    # Keep pole base centered at (0, 0, 0) and grounded at y = 0
    m.ground_to_zero(center_xz=False)
    return m


def make_bench(
    length: float = 1.8,
    seat_height: float = 0.45,
    total_height: float = 0.86,
    depth: float = 0.60,
) -> MeshBuilder:
    """5) Street bench 1.8 m long: seat slats, backrest slats, and 2 metal leg supports."""
    m = MeshBuilder("Bench")

    leg_x_offset = length * 0.5 - 0.24
    front_z = depth * 0.5 - 0.06
    back_z = -depth * 0.5 + 0.10
    back_tilt = math.radians(-16.0)  # tilted back toward -Z

    # 2 dark cast-iron / steel leg frames
    for sx in (-1.0, 1.0):
        lx = sx * leg_x_offset
        # Front leg
        m.add_chamfered_beam(
            (lx, seat_height * 0.5, front_z),
            (0.055, seat_height, 0.06),
            PALETTE["iron_dark"],
            chamfer=0.009,
            axis="y",
        )
        # Rear leg (up to seat)
        m.add_chamfered_beam(
            (lx, seat_height * 0.5, back_z),
            (0.055, seat_height, 0.06),
            PALETTE["iron_dark"],
            chamfer=0.009,
            axis="y",
        )
        # Foot pads at y = 0
        m.add_box((lx, 0.015, front_z), (0.09, 0.03, 0.10), PALETTE["metal_dark"])
        m.add_box((lx, 0.015, back_z), (0.09, 0.03, 0.10), PALETTE["metal_dark"])

        # Horizontal under-seat beam
        seat_span_z = front_z - back_z + 0.06
        m.add_chamfered_beam(
            (lx, seat_height - 0.028, (front_z + back_z) * 0.5),
            (0.052, 0.055, seat_span_z),
            PALETTE["iron_dark"],
            chamfer=0.008,
            axis="z",
        )
        # Lower stretcher between front and rear legs
        m.add_box(
            (lx, seat_height * 0.36, (front_z + back_z) * 0.5),
            (0.036, 0.036, front_z - back_z),
            PALETTE["metal_dark"],
        )

        # Armrest upright & horizontal top rail
        arm_h = seat_height + 0.19
        m.add_chamfered_beam(
            (lx, (seat_height + arm_h) * 0.5, front_z - 0.02),
            (0.044, arm_h - seat_height, 0.044),
            PALETTE["iron_dark"],
            chamfer=0.008,
            axis="y",
        )
        arm_back_z = back_z - (arm_h - seat_height) * math.tan(abs(back_tilt))
        m.add_chamfered_beam(
            (lx, arm_h, (front_z - 0.02 + arm_back_z) * 0.5),
            (0.056, 0.034, (front_z - 0.02) - arm_back_z + 0.05),
            PALETTE["metal_dark"],
            chamfer=0.008,
            axis="z",
        )

        # Angled backrest upright support
        back_len = (total_height - seat_height) / math.cos(back_tilt)
        p_start = (lx, seat_height - 0.01, back_z)
        p_end = (
            lx,
            seat_height - 0.01 + back_len * math.cos(back_tilt),
            back_z + back_len * math.sin(back_tilt),
        )
        m.add_cylinder_between(p_start, p_end, 0.028, 0.024, 6, PALETTE["iron_dark"])

    # Subtle center under-seat steel bar connecting the two leg frames
    m.add_box(
        (0.0, seat_height - 0.04, (front_z + back_z) * 0.5),
        (leg_x_offset * 2.0, 0.036, 0.036),
        PALETTE["metal_dark"],
    )

    # 4 Wooden seat slats running full `length` (1.8 m)
    n_seat = 4
    seat_z_start = back_z + 0.045
    seat_z_end = front_z + 0.035
    slat_thick = 0.032
    slat_w = (seat_z_end - seat_z_start) / n_seat * 0.84
    for i in range(n_seat):
        t = (i + 0.5) / n_seat
        sz = seat_z_start + t * (seat_z_end - seat_z_start)
        col = PALETTE["wood_bench"] if i % 2 == 0 else PALETTE["wood_bench_alt"]
        m.add_chamfered_beam(
            (0.0, seat_height + slat_thick * 0.5, sz),
            (length, slat_thick, slat_w),
            col,
            chamfer=0.007,
            axis="x",
        )
        # Bolts where slats meet supports
        for sx in (-1.0, 1.0):
            m.add_box(
                (sx * leg_x_offset, seat_height + slat_thick + 0.004, sz),
                (0.018, 0.008, 0.018),
                PALETTE["metal_light"],
            )

    # 3 Wooden backrest slats tilted back
    n_back = 3
    pivot = (0.0, seat_height, back_z)
    back_span = total_height - seat_height - 0.07
    bslat_h = (back_span / n_back) * 0.82
    for i in range(n_back):
        t = (i + 0.5) / n_back
        local_y = seat_height + 0.08 + t * back_span
        local_z = back_z + 0.028
        col = PALETTE["wood_bench"] if i % 2 == 0 else PALETTE["wood_bench_alt"]
        m.add_chamfered_beam(
            (0.0, local_y, local_z),
            (length, bslat_h, slat_thick),
            col,
            chamfer=0.007,
            axis="x",
            transform=lambda p, pv=pivot: rot_x(p, back_tilt, pv),
        )
        for sx in (-1.0, 1.0):
            m.add_box(
                (sx * leg_x_offset, local_y, local_z + slat_thick * 0.5 + 0.004),
                (0.018, 0.018, 0.008),
                PALETTE["metal_light"],
                transform=lambda p, pv=pivot: rot_x(p, back_tilt, pv),
            )

    m.ground_to_zero(center_xz=True)
    return m


def make_bollard(
    height: float = 0.8,
    radius: float = 0.075,
    base_radius: float = 0.13,
    segments: int = 16,
) -> MeshBuilder:
    """6) Road bollard 0.8 m tall with reflective ring and bolted flange base."""
    m = MeshBuilder("Bollard")

    # Profile from bolted base flange -> body -> recessed reflective ring -> domed top
    dome_start = height - radius * 0.92
    ring_bot = height * 0.64
    ring_top = height * 0.78

    profile = [
        (base_radius, 0.0),
        (base_radius, 0.024),
        (base_radius - 0.014, 0.038),
        (radius + 0.018, 0.042),
        (radius + 0.014, 0.085),
        (radius, 0.10),
        (radius, ring_bot - 0.008),
        (radius + 0.004, ring_bot),
        (radius + 0.004, ring_top),
        (radius, ring_top + 0.008),
        (radius, dome_start),
        (radius * 0.86, dome_start + (height - dome_start) * 0.45),
        (radius * 0.56, dome_start + (height - dome_start) * 0.80),
        (radius * 0.22, dome_start + (height - dome_start) * 0.96),
        (0.004, height),
    ]

    band_colors = [
        PALETTE["bollard_base"],      # flange edge
        PALETTE["bollard_base"],      # flange bevel
        PALETTE["metal_dark"],        # flange top
        PALETTE["bollard_base"],      # collar step
        PALETTE["bollard_body"],      # collar taper
        PALETTE["bollard_body"],      # lower shaft
        PALETTE["metal_dark"],        # lower ring border
        PALETTE["reflective_white"],  # reflective ring!
        PALETTE["metal_dark"],        # upper ring border
        PALETTE["bollard_body"],      # upper shaft
        PALETTE["bollard_body"],      # dome ring 1
        PALETTE["metal_dark"],        # dome ring 2
        PALETTE["metal_mid"],         # dome ring 3
        PALETTE["metal_mid"],         # dome tip
    ]

    m.add_lathe_y(
        profile,
        segments=segments,
        band_colors=band_colors,
        cap_bottom=True,
        cap_top=True,
        cap_bottom_color=PALETTE["bollard_base"],
        cap_top_color=PALETTE["metal_mid"],
    )

    # 4 hex anchor bolts around the base flange
    bolt_r = (base_radius + radius + 0.015) * 0.52
    for k in range(4):
        ang = (math.pi * 0.25) + k * (math.pi * 0.5)
        bx = bolt_r * math.cos(ang)
        bz = bolt_r * math.sin(ang)
        m.add_lathe_y(
            [(0.015, 0.036), (0.015, 0.052), (0.011, 0.056)],
            segments=6,
            band_colors=[PALETTE["metal_light"], PALETTE["metal_mid"]],
            center_xz=(bx, bz),
            cap_bottom=False,
            cap_top=True,
            cap_top_color=PALETTE["metal_light"],
        )

    m.ground_to_zero(center_xz=True)
    return m


def make_cone(
    height: float = 0.7,
    base_size: float = 0.36,
    segments: int = 16,
) -> MeshBuilder:
    """7) Traffic cone 0.7 m tall with weighted square base and reflective bands."""
    m = MeshBuilder("Cone")

    base_h = 0.048
    # Heavy rubber square base with chamfered corners
    m.add_chamfered_beam(
        (0.0, base_h * 0.5, 0.0),
        (base_size, base_h, base_size),
        PALETTE["cone_rubber"],
        chamfer=0.042,
        axis="y",
    )
    # Slight upper orange plinth step on the square base
    m.add_chamfered_beam(
        (0.0, base_h + 0.014, 0.0),
        (base_size * 0.84, 0.028, base_size * 0.84),
        PALETTE["cone_orange_dark"],
        chamfer=0.036,
        axis="y",
    )
    # 4 corner stability pads along the base edge (flush at y=0..0.012)
    pad_off = base_size * 0.5 - 0.055
    for sx in (-1.0, 1.0):
        for sz in (-1.0, 1.0):
            m.add_box(
                (sx * pad_off, base_h + 0.004, sz * pad_off),
                (0.05, 0.012, 0.05),
                PALETTE["cone_rubber"],
            )

    # Tapered 16-sided cone body with two crisp reflective collars & hollow top throat
    y_start = base_h + 0.015
    r_bot = base_size * 0.36
    r_top = 0.036

    def cone_r(y: float) -> float:
        t = (y - y_start) / (height - y_start)
        return r_bot + (r_top - r_bot) * t

    y_b1_0 = height * 0.36
    y_b1_1 = height * 0.49
    y_b2_0 = height * 0.62
    y_b2_1 = height * 0.76

    profile = [
        (r_bot + 0.014, y_start),
        (r_bot, y_start + 0.035),
        (cone_r(y_b1_0), y_b1_0),
        (cone_r(y_b1_0) + 0.002, y_b1_0 + 0.003),
        (cone_r(y_b1_1) + 0.002, y_b1_1 - 0.003),
        (cone_r(y_b1_1), y_b1_1),
        (cone_r(y_b2_0), y_b2_0),
        (cone_r(y_b2_0) + 0.002, y_b2_0 + 0.003),
        (cone_r(y_b2_1) + 0.002, y_b2_1 - 0.003),
        (cone_r(y_b2_1), y_b2_1),
        (r_top + 0.003, height - 0.012),
        (r_top, height),
        (r_top - 0.012, height),
        (r_top - 0.016, height - 0.055),
    ]

    band_colors = [
        PALETTE["cone_orange_dark"],
        PALETTE["cone_orange"],
        PALETTE["cone_orange_dark"],
        PALETTE["reflective_white"],
        PALETTE["cone_orange_dark"],
        PALETTE["cone_orange"],
        PALETTE["cone_orange_dark"],
        PALETTE["reflective_white"],
        PALETTE["cone_orange_dark"],
        PALETTE["cone_orange"],
        PALETTE["cone_orange_dark"],
        PALETTE["cone_orange_dark"],
        PALETTE["cone_rubber"],
    ]

    m.add_lathe_y(
        profile,
        segments=segments,
        band_colors=band_colors,
        cap_bottom=False,
        cap_top=True,
        cap_top_color=PALETTE["cone_rubber"],
    )

    m.ground_to_zero(center_xz=True)
    return m


def make_barrier(
    length: float = 2.0,
    height: float = 0.8,
    depth: float = 0.4,
) -> MeshBuilder:
    """8) Concrete road barrier 2.0 x 0.8 x 0.4 m with downward taper (сужение книзу)."""
    m = MeshBuilder("Barrier")

    # Cross-section profile in (Y, Z), narrower at the bottom ("с сужением книзу")
    # Max depth = `depth` (0.40 m) along the upper shoulder, tapering down to ~0.25 m at base.
    hz_max = depth * 0.50       # 0.20 m -> total depth 0.40 m
    hz_top = depth * 0.42       # 0.168 m chamfered top edge
    hz_mid = depth * 0.45       # 0.18 m
    hz_bot = depth * 0.31       # 0.124 m -> narrower base (0.248 m)
    hz_foot = depth * 0.34      # 0.136 m small chamfer at very bottom

    # Cross-section vertices in (y, z), CCW when viewed from +X
    # Check normal from +X: (y0, z0) -> (y1, z1) -> ...
    # At +Z face going up (+Y): (0, +z) -> (H, +z) -> edge is (+Y), ring0->ring1 is (+X)
    # Side quad (r0[j], r0[j+1], r1[j+1], r1[j]):
    # e1 = r0[j+1]-r0[j] = (0, +dy, 0), e2 = r1[j+1]-r0[j] = (+dx, +dy, 0)
    # e1 x e2 = (0, +dy, 0) x (+dx, 0, 0) = (0, 0, -dx*dy) -> -Z!
    # So to get +Z outward normal on the +Z side, we must go DOWN (-Y) on the +Z side
    # and UP (+Y) on the -Z side!
    # Wait: let's check end cap (+X): going (-Y) on +Z then (-Z) on bottom then (+Y) on -Z then (+Z) on top
    # -> at top (+Z -> 0): e1=(0,0,+1), going from -Z to +Z at top, then down on +Z:
    # (top,-z) -> (top,+z) -> (bot,+z): e1=(0,0,+1), e2=(0,-1,0) -> e1 x e2 = (+1, 0, 0) = +X! YES!
    section_yz = [
        (height, -hz_top),           # 0: top back edge
        (height, hz_top),            # 1: top front edge
        (height - 0.05, hz_max),     # 2: upper front chamfer
        (height * 0.72, hz_max),     # 3: upper front shoulder (widest: 0.40 m)
        (height * 0.56, hz_mid),     # 4: lower stripe boundary
        (0.08, hz_bot),              # 5: tapered lower front wall
        (0.0, hz_foot),              # 6: bottom front bevel
        (0.0, -hz_foot),             # 7: bottom back bevel
        (0.08, -hz_bot),             # 8: tapered lower back wall
        (height * 0.56, -hz_mid),    # 9: back stripe boundary
        (height * 0.72, -hz_max),    # 10: upper back shoulder
        (height - 0.05, -hz_max),    # 11: upper back chamfer
    ]

    # Segment colors around the 12-edge perimeter (indices 0..11)
    # Edges 2->3 and 10->11 are the painted hazard band on both +Z and -Z faces
    perim_plain = [
        PALETTE["concrete_light"],  # 0->1 top flat
        PALETTE["concrete_light"],  # 1->2 top front bevel
        PALETTE["concrete_main"],   # 2->3 upper front wall
        PALETTE["concrete_main"],   # 3->4 mid front taper
        PALETTE["concrete_dark"],   # 4->5 lower front taper
        PALETTE["concrete_dark"],   # 5->6 bottom front chamfer
        PALETTE["concrete_dark"],   # 6->7 bottom flat
        PALETTE["concrete_dark"],   # 7->8 bottom back chamfer
        PALETTE["concrete_dark"],   # 8->9 lower back taper
        PALETTE["concrete_main"],   # 9->10 mid back taper
        PALETTE["concrete_main"],   # 10->11 upper back wall
        PALETTE["concrete_light"],  # 11->0 top back bevel
    ]
    perim_stripe = list(perim_plain)
    perim_stripe[2] = PALETTE["hazard_amber"]
    perim_stripe[10] = PALETTE["hazard_amber"]

    # Build longitudinal stations along X with chamfered ends & alternating amber hazard stripes
    hx = length * 0.5
    chamfer_x = 0.045
    stations = [
        (-hx, 0.90),
        (-hx + chamfer_x, 1.0),
        (-hx + 0.34, 1.0),
        (-hx + 0.62, 1.0),
        (-hx + 0.88, 1.0),
        (hx - 0.88, 1.0),
        (hx - 0.62, 1.0),
        (hx - 0.34, 1.0),
        (hx - chamfer_x, 1.0),
        (hx, 0.90),
    ]

    rings: List[List[Vec3]] = []
    for x_pos, scale_yz in stations:
        ring: List[Vec3] = []
        for y, z in section_yz:
            if scale_yz < 1.0:
                # Chamfer end inward slightly toward center y=height*0.5, z=0
                yc = height * 0.5 + (y - height * 0.5) * scale_yz
                zc = z * scale_yz
                ring.append((x_pos, yc, zc))
            else:
                ring.append((x_pos, y, z))
        rings.append(ring)

    # 9 longitudinal bands between 10 stations: highlight stripes on bands 2, 4, 6
    stripe_bands = {2, 4, 6}
    per_seg_colors = [
        perim_stripe if b in stripe_bands else perim_plain
        for b in range(len(stations) - 1)
    ]

    m.add_loft_rings(
        rings,
        [PALETTE["concrete_main"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=PALETTE["concrete_dark"],
        cap_end_color=PALETTE["concrete_dark"],
        per_segment_colors=per_seg_colors,
    )

    # Subtle recessed lifting eyes / metal bars flush with the top surface
    for sx in (-1.0, 1.0):
        ex = sx * (length * 0.28)
        m.add_box((ex, height - 0.012, 0.0), (0.09, 0.020, 0.06), PALETTE["concrete_dark"])
        m.add_box((ex, height - 0.006, 0.0), (0.055, 0.012, 0.016), PALETTE["metal_dark"])

    # Concrete reinforcement ribs along the tapered lower sides (within 0.40 m depth)
    for rx in (-0.52, 0.0, 0.52):
        for sz in (-1.0, 1.0):
            p_bot = (rx, 0.07, sz * (hz_bot - 0.002))
            p_top = (rx, height * 0.54, sz * (hz_mid - 0.006))
            m.add_cylinder_between(p_bot, p_top, 0.015, 0.015, 6, PALETTE["concrete_dark"])

    m.ground_to_zero(center_xz=True)
    return m


GENERATORS: dict[str, Callable[[], MeshBuilder]] = {
    "barrel": make_barrel,
    "crate": make_crate,
    "fence": make_fence,
    "lamppost": make_lamppost,
    "bench": make_bench,
    "bollard": make_bollard,
    "cone": make_cone,
    "barrier": make_barrier,
}


def build_and_save(prop_type: str, out_path: Path) -> Tuple[Path, int, Vec3, int]:
    if prop_type not in GENERATORS:
        raise ValueError(
            f"Unknown prop type '{prop_type}'. Available: {', '.join(GENERATORS.keys())}"
        )
    mesh = GENERATORS[prop_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return out_path, mesh.triangle_count, mesh.dimensions(), len(glb_bytes)


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate low-poly Roblox .glb props with vertex colors (COLOR_0)."
    )
    parser.add_argument(
        "--type",
        choices=list(GENERATORS.keys()),
        help="Prop type to generate.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb file path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 8 prop types at once.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/city/ next to tools/).",
    )

    args = parser.parse_args(argv)

    if not args.all and not args.type:
        parser.error("Specify either --type <name> or --all.")

    if args.all:
        default_dir = Path(__file__).resolve().parent.parent / "props" / "city"
        out_dir = args.out_dir if args.out_dir is not None else default_dir
        results = []
        for prop_type in GENERATORS:
            out_file = out_dir / f"{prop_type}.glb"
            results.append((prop_type, *build_and_save(prop_type, out_file)))

        print(f"{'Файл':<26} {'Треуг.':>8}  {'Габариты (X × Y × Z), м':<26} {'Размер':>9}")
        print("-" * 74)
        for _, path, tris, (dx, dy, dz), size in results:
            disp = _display_path(path)
            dims = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
            print(f"{disp:<26} {tris:>8}  {dims:<26} {size / 1024:>6.1f} KB")
        return 0

    prop_type = args.type
    if args.out is not None:
        out_path = args.out
    else:
        out_path = Path(__file__).resolve().parent.parent / "props" / "city" / f"{prop_type}.glb"

    path, tris, (dx, dy, dz), size = build_and_save(prop_type, out_path)
    print(
        f"Файл: {_display_path(path)} | Треугольников: {tris} | "
        f"Габариты: {dx:.2f} × {dy:.2f} × {dz:.2f} м | Размер: {size / 1024:.1f} KB"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
