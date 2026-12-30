#!/usr/bin/env python3
"""Procedural low-poly giant fantasy tree destruction states (Batch A2).

Generates watertight, flat-shaded .glb models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, base at y = 0:

  1) trunk_base_cut01 .. trunk_base_cutNN (--cuts N, default 10)
     — Parametric progressive +Z axe notch stages on trunk_base, from a shallow
       0.25 m chop up to an almost-felled trunk with a 0.30 m -Z hinge
  2) debris_chips     — Pile of 16 flat wood chips (Ø1.30 m x 0.30 m)
  3) log_piece_short  — Short sawing log round (Ø2.00 m x 0.80 m, ringed ends)
  4) fall_debris      — Fallen snapped trunk piece (Ø1.80 m x 3.00 m, 1 ringed / 1 fibrous end)

Reuses MeshBuilder, glTF 2.0 binary exporter, and giant tree helpers from
make_prop.py and make_tree.py.
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from make_prop import (  # noqa: E402
    ColorRGB,
    MeshBuilder,
    Vec3,
    export_multi_node_glb,
    rot_x,
    rot_y,
    rot_z,
    v_add,
    v_cross,
    v_len,
    v_norm,
    v_scale,
    v_sub,
)
from make_tree import (  # noqa: E402
    DIAM_BASE_BOTTOM,
    DIAM_BASE_TOP,
    TREE_PALETTE,
    TRUNK_RIB_DEPTH,
    TRUNK_SEGMENTS,
    _hash,
    _lerp,
    _smoothstep,
    _v_lerp,
    add_buttress_root,
    add_moss_cushion,
    add_ringed_cap,
    add_splinter_shard,
    add_swept_tube,
    bark_rib_band_colors,
    make_growth_ring_specs,
    make_trunk_base,
    make_trunk_mid,
    make_trunk_ring,
    validate_mesh,
    verify_trunk_docking,
)


# ---------------------------------------------------------------------------
# Shared Helpers for Selective Ring Subdivision & Watertight Transitions
# ---------------------------------------------------------------------------

def _trunk_diam_at(y: float, height: float = 8.0) -> float:
    t = max(0.0, min(1.0, y / height))
    if t <= 0.0:
        return DIAM_BASE_BOTTOM
    if t >= 1.0:
        return DIAM_BASE_TOP
    return _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t ** 0.85)


def _trunk_ring_sample(
    y: float,
    j_float: float,
    height: float = 8.0,
    wobble_seed: float = 1.1,
) -> Vec3:
    """Evaluate a point on the canonical trunk_base outer bark at height y and fractional index j."""
    t = max(0.0, min(1.0, y / height))
    diam = _trunk_diam_at(y, height)
    r_outer = diam * 0.5
    env = math.sin(math.pi * t)
    twist = 0.085 * env
    wobble = 0.055 * env

    theta = -(2.0 * math.pi * j_float) / TRUNK_SEGMENTS + twist
    # Smoothly interpolate rib furrow depth between integer ridge (even j) and furrow (odd j)
    rib_wave = 0.5 * (1.0 - math.cos(math.pi * j_float))  # 0 on even (ridge), 1 on odd (furrow)
    r = r_outer * (1.0 - TRUNK_RIB_DEPTH * rib_wave)
    if wobble > 0.0:
        r += wobble * (
            0.6 * math.sin(3.0 * theta + wobble_seed)
            + 0.4 * math.cos(5.0 * theta - wobble_seed * 1.7)
        )
    return (r * math.cos(theta), y, r * math.sin(theta))


def _build_subdivided_j_list(subdiv_indices: Sequence[int]) -> Tuple[List[float], List[int]]:
    """Build ordered fractional j indices for a selectively 2x-subdivided 24-segment ring.

    Returns:
      - `j_vals`: fractional j positions around [0, 24)
      - `base_to_sub`: index in `j_vals` corresponding to each base integer j in 0..23
    """
    sub_set = set(subdiv_indices)
    j_vals: List[float] = []
    base_to_sub: List[int] = []
    for j in range(TRUNK_SEGMENTS):
        base_to_sub.append(len(j_vals))
        j_vals.append(float(j))
        if j in sub_set:
            j_vals.append(j + 0.5)
    return j_vals, base_to_sub


def _add_transition_24_to_sub(
    m: MeshBuilder,
    ring_24: Sequence[Vec3],
    ring_sub: Sequence[Vec3],
    subdiv_indices: Sequence[int],
    base_to_sub: Sequence[int],
    seg_colors: Sequence[ColorRGB],
) -> None:
    """Watertight transition band from a 24-vert bottom ring to a subdivided top ring."""
    sub_set = set(subdiv_indices)
    n_sub = len(ring_sub)
    for j in range(TRUNK_SEGMENTS):
        jn = (j + 1) % TRUNK_SEGMENTS
        a = base_to_sub[j]
        b = base_to_sub[jn]
        col = seg_colors[j % len(seg_colors)]
        if j in sub_set:
            mid = (a + 1) % n_sub
            # 3-triangle fan with strictly matched boundary edges
            m.add_tri(ring_24[j], ring_24[jn], ring_sub[mid], col)
            m.add_tri(ring_24[j], ring_sub[mid], ring_sub[a], col)
            m.add_tri(ring_24[jn], ring_sub[b], ring_sub[mid], col)
        else:
            m.add_quad(ring_24[j], ring_24[jn], ring_sub[b], ring_sub[a], col)


def _add_transition_sub_to_24(
    m: MeshBuilder,
    ring_sub: Sequence[Vec3],
    ring_24: Sequence[Vec3],
    subdiv_indices: Sequence[int],
    base_to_sub: Sequence[int],
    seg_colors: Sequence[ColorRGB],
) -> None:
    """Watertight transition band from a subdivided bottom ring back to a 24-vert top ring."""
    sub_set = set(subdiv_indices)
    n_sub = len(ring_sub)
    for j in range(TRUNK_SEGMENTS):
        jn = (j + 1) % TRUNK_SEGMENTS
        a = base_to_sub[j]
        b = base_to_sub[jn]
        col = seg_colors[j % len(seg_colors)]
        if j in sub_set:
            mid = (a + 1) % n_sub
            m.add_tri(ring_sub[a], ring_sub[mid], ring_24[j], col)
            m.add_tri(ring_sub[mid], ring_sub[b], ring_24[jn], col)
            m.add_tri(ring_sub[mid], ring_24[jn], ring_24[j], col)
        else:
            m.add_quad(ring_sub[a], ring_sub[b], ring_24[jn], ring_24[j], col)


def _add_chopped_buttress_root(
    m: MeshBuilder,
    angle: float,
    trunk_radius: float,
    reach: float,
    attach_height: float,
    width_base: float,
    height_mid: float,
    cut_y_ceil: float,
    stations: int = 7,
    segments: int = 8,
    seed: float = 0.0,
    with_side_toe: bool = True,
) -> None:
    """Buttress root identical in ground footprint/reach to trunk_base, cleanly severed below `cut_y_ceil`.

    Keeps the exact outer ground tip coordinates so bounding box matches trunk_base seamlessly,
    while exposing light chopped wood (#C9A978) along the severed upper crest near the trunk.
    """
    ca, sa = math.cos(angle), math.sin(angle)
    tx, tz = -sa, ca

    sway_sign = 1.0 if _hash(angle * 10.0, seed) >= 0 else -1.0
    sway_amp = reach * (0.10 + 0.06 * abs(_hash(angle * 7.0, seed + 2.0)))

    r_start = trunk_radius * 0.72
    r_end = trunk_radius + reach

    pts: List[Vec3] = []
    scales: List[Tuple[float, float]] = []
    was_chopped: List[bool] = []

    for i in range(stations):
        t = i / (stations - 1)
        rad = _lerp(r_start, r_end, t ** 0.92)
        y_top_orig = attach_height * ((1.0 - t) ** 1.65)

        if i == 0:
            half_h = attach_height * 0.42
            half_w = width_base * 0.50
            yc = max(half_h, y_top_orig * 0.55)
        elif i == stations - 1:
            half_h = 0.11
            half_w = width_base * 0.24
            yc = half_h * 0.65
        else:
            half_h = max(0.14, y_top_orig * 0.52 + height_mid * math.sin(math.pi * t) * 0.35)
            half_w = width_base * _lerp(0.55, 0.32, t) * (1.0 + 0.22 * math.sin(math.pi * t))
            yc = max(half_h * 0.75, y_top_orig * 0.52)
            if t > 0.45:
                ground_blend = _smoothstep((t - 0.45) / 0.55)
                yc = _lerp(yc, half_h * 0.72, ground_blend)

        # Sever the upper fin cleanly below the axe cut floor while keeping the root grounded
        chopped = False
        if yc + half_h * 1.05 > cut_y_ceil and i < stations - 1:
            chopped = True
            target_top = max(0.24, cut_y_ceil - 0.04 * (1.0 - t))
            half_h = max(0.14, target_top * 0.50)
            yc = target_top * 0.50

        lat = sway_amp * math.sin(math.pi * t * 1.15) * sway_sign
        px = rad * ca + lat * tx
        pz = rad * sa + lat * tz
        pts.append((px, yc, pz))
        scales.append((half_w, half_h))
        was_chopped.append(chopped)

    rings: List[List[Vec3]] = []
    for i in range(stations):
        t = i / (stations - 1)
        p = pts[i]
        half_w, half_h = scales[i]

        if i == 0:
            tang = v_norm(v_sub(pts[1], pts[0]))
        elif i == stations - 1:
            tang = v_norm(v_sub(pts[-1], pts[-2]))
        else:
            tang = v_norm(v_sub(pts[i + 1], pts[i - 1]))

        u = v_cross((0.0, 1.0, 0.0), tang)
        if v_len(u) < 1e-5:
            u = (tx, 0.0, tz)
        else:
            u = v_norm(u)
        v = v_norm(v_cross(tang, u))

        ring: List[Vec3] = []
        for j in range(segments):
            theta = (2.0 * math.pi * j) / segments
            cu, sv = math.cos(theta), math.sin(theta)
            w_mod = half_w * (0.86 if (was_chopped[i] and sv > 0.2) else (0.78 if sv > 0.2 else 1.15))
            h_mod = half_h * (1.00 if sv > 0.0 else 0.90)
            pt = v_add(p, v_add(v_scale(u, w_mod * cu), v_scale(v, h_mod * sv)))
            if pt[1] > cut_y_ceil:
                pt = (pt[0], cut_y_ceil, pt[2])
            if pt[1] < 0.0 or (t > 0.42 and sv < -0.55):
                pt = (pt[0], max(0.0, min(pt[1], 0.0) if t > 0.50 else pt[1]), pt[2])
            if pt[1] < 0.0:
                pt = (pt[0], 0.0, pt[2])
            ring.append(pt)
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(stations - 1):
        row: List[ColorRGB] = []
        for j in range(segments):
            theta = (2.0 * math.pi * (j + 0.5)) / segments
            sv = math.sin(theta)
            if sv > 0.35:
                row.append(TREE_PALETTE["bark_light"] if (j + b) % 2 == 0 else TREE_PALETTE["bark_mid"])
            elif sv > -0.25:
                row.append(TREE_PALETTE["bark_mid"] if (j + b) % 2 == 0 else TREE_PALETTE["bark_dark"])
            else:
                row.append(TREE_PALETTE["bark_deep"])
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

    if with_side_toe:
        fork_idx = max(2, stations // 2)
        p_fork = pts[fork_idx]
        side_ang = angle + sway_sign * 0.44
        toe_len = reach * 0.46
        p0 = (p_fork[0], min(cut_y_ceil - 0.12, max(0.24, p_fork[1] * 0.7)), p_fork[2])
        p1 = (
            p0[0] + math.cos(side_ang) * toe_len * 0.48,
            max(0.16, p0[1] * 0.55),
            p0[2] + math.sin(side_ang) * toe_len * 0.48,
        )
        p2 = (
            p0[0] + math.cos(side_ang) * toe_len,
            0.09,
            p0[2] + math.sin(side_ang) * toe_len,
        )
        add_swept_tube(
            m,
            [p0, p1, p2],
            [width_base * 0.28, width_base * 0.20, 0.08],
            segments=6,
            band_colors=[TREE_PALETTE["bark_dark"], TREE_PALETTE["bark_mid"]],
            cap_start=True,
            cap_end=True,
            clamp_min_y=0.0,
        )


def _wood_grain_color(band_idx: int, seg_idx: int, seed: float) -> ColorRGB:
    """Light cut wood #C9A978 with subtle darker wood-fiber facets."""
    h = _hash(seg_idx * 3.1 + band_idx * 7.3, seed)
    if h < -0.52:
        return TREE_PALETTE["wood_splinter"]
    if h < -0.15:
        return TREE_PALETTE["wood_cut_alt"]
    if h > 0.78:
        return TREE_PALETTE["wood_ring"]
    return TREE_PALETTE["wood_cut"]


def _add_trunk_base_shared_details(
    m: MeshBuilder,
    chopped_roots: Dict[int, float],
    root_stations_chopped: int = 9,
    cut_phi_rad: float = 0.0,
    cut_y_top: float = 0.0,
) -> None:
    """Add the exact 8 buttress roots & moss cushions from trunk_base (chopping specified roots)."""
    height = 8.00

    for k in range(8):
        base_ang = (2.0 * math.pi * k) / 8.0
        ang_jitter = 0.09 * _hash(k, 3.7)
        ang = base_ang + ang_jitter
        reach = 2.50 + 0.06 * _hash(k, 1.9)
        attach_h = 3.20 + 0.85 * (0.5 + 0.5 * _hash(k, 8.2))
        width_b = 0.82 + 0.18 * (0.5 + 0.5 * _hash(k, 5.4))

        if k in chopped_roots:
            _add_chopped_buttress_root(
                m,
                angle=ang,
                trunk_radius=DIAM_BASE_BOTTOM * 0.5,
                reach=reach,
                attach_height=attach_h,
                width_base=width_b,
                height_mid=0.72,
                cut_y_ceil=chopped_roots[k],
                stations=root_stations_chopped,
                segments=8,
                seed=k * 1.7 + 0.5,
                with_side_toe=True,
            )
        else:
            add_buttress_root(
                m,
                angle=ang,
                trunk_radius=DIAM_BASE_BOTTOM * 0.5,
                reach=reach,
                attach_height=attach_h,
                width_base=width_b,
                height_mid=0.72,
                stations=9,
                segments=8,
                seed=k * 1.7 + 0.5,
                with_side_toe=True,
            )

        # Crevice moss cushions between adjacent roots (identical to trunk_base)
        crevice_ang = base_ang + math.pi / 8.0
        r_moss = DIAM_BASE_BOTTOM * 0.5 + 0.35 + 0.15 * abs(_hash(k, 11.3))
        mx = r_moss * math.cos(crevice_ang)
        mz = r_moss * math.sin(crevice_ang)
        add_moss_cushion(
            m,
            center=(mx, 0.24, mz),
            radii=(0.55, 0.28, 0.42),
            yaw=crevice_ang,
            segments=8,
            rings_lat=2,
            seed=k * 2.3,
            clamp_min_y=0.0,
        )

    # Extra upper moss patches clinging to bark ribs (skip any patch overlapping the cut lip)
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.4
        ym = 2.6 + 1.4 * (k % 3) * 0.5
        t = ym / height
        r_at = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t ** 0.85) * 0.49
        mx = r_at * math.cos(ang)
        mz = r_at * math.sin(ang)
        phi_moss = abs(math.atan2(mx, mz))
        if phi_moss <= cut_phi_rad + 0.18 and (ym - 0.42) < cut_y_top + 0.08:
            continue
        add_moss_cushion(
            m,
            center=(mx, ym, mz),
            radii=(0.45, 0.38, 0.24),
            yaw=ang + math.pi * 0.5,
            segments=8,
            rings_lat=2,
            seed=20.0 + k * 3.1,
            clamp_min_y=0.0,
        )

    # Mid-trunk moss cushion at y=1.85 (omit if it falls within the cut arc)
    mid_mx = -DIAM_BASE_TOP * 0.44
    mid_mz = 0.42
    mid_phi = abs(math.atan2(mid_mx, mid_mz))
    if mid_phi > cut_phi_rad + 0.18:
        add_moss_cushion(
            m,
            center=(mid_mx, 1.85, mid_mz),
            radii=(0.34, 0.24, 0.22),
            yaw=0.6,
            segments=8,
            rings_lat=2,
            seed=37.0,
            clamp_min_y=0.0,
        )


# ---------------------------------------------------------------------------
# 1) Parametric Trunk Base Cut Stages — build_trunk_base_cut(depth, spread, tooth)
# ---------------------------------------------------------------------------

DEFAULT_CUTS = 10
CUT_DEPTH_MIN = 0.25
CUT_HINGE_MIN = 0.30
CUT_WIDTH_MIN = 1.60
CUT_WIDTH_MAX = 2.40
CUT_HEIGHT_MIN = 0.90
CUT_HEIGHT_MAX = 1.60
CUT_TOOTH_MIN = 0.02
CUT_TOOTH_MAX = 0.08
_HINGE_KEEP = {4, 5, 6, 7}


def get_trunk_cut_span(y: float = 1.23, height: float = 8.0) -> Tuple[float, float, float]:
    """Measure canonical trunk_base front (+Z), back (-Z), and front-to-back span at height y."""
    subdiv_indices = [j for j in range(TRUNK_SEGMENTS) if j not in _HINGE_KEEP]
    j_vals, _ = _build_subdivided_j_list(subdiv_indices)
    w_seed = 1.1 + (y / height) * 4.5
    zs = [_trunk_ring_sample(y, jf, height, wobble_seed=w_seed)[2] for jf in j_vals]
    z_front = max(zs)
    z_back = min(zs)
    return z_front, z_back, z_front - z_back


def compute_cut_stage_params(stage_idx: int, total_cuts: int = DEFAULT_CUTS) -> Dict[str, float]:
    """Compute uniform stage parameters for stage `stage_idx` in 1..`total_cuts`.

    On stage 1: depth=0.25 m, width=1.60 m, height=0.90 m, tooth=0.02 m.
    On stage N: depth leaves an exact 0.30 m -Z hinge across the ~4.83 m trunk,
                width=2.40 m (matching the ~2.40 m hinge chord), height=1.60 m, tooth=0.08 m.
    """
    if total_cuts < 1:
        raise ValueError(f"total_cuts must be >= 1, got {total_cuts}")
    if not (1 <= stage_idx <= total_cuts):
        raise ValueError(f"stage_idx must be in 1..{total_cuts}, got {stage_idx}")

    t = 1.0 if total_cuts == 1 else (stage_idx - 1) / (total_cuts - 1)
    _, _, span = get_trunk_cut_span(1.23)
    depth_max = span - CUT_HINGE_MIN

    return {
        "stage": float(stage_idx),
        "total": float(total_cuts),
        "t": t,
        "depth": _lerp(CUT_DEPTH_MIN, depth_max, t),
        "width": _lerp(CUT_WIDTH_MIN, CUT_WIDTH_MAX, t),
        "height": _lerp(CUT_HEIGHT_MIN, CUT_HEIGHT_MAX, t),
        "tooth": _lerp(CUT_TOOTH_MIN, CUT_TOOTH_MAX, t),
    }


def build_trunk_base_cut(
    depth: float,
    spread: float | Tuple[float, float],
    tooth: float,
    *,
    height: float | None = None,
    mesh_name: str = "TrunkBaseCut",
    seed: float = 11.3,
) -> MeshBuilder:
    """Build trunk_base with a parametric watertight +Z axe notch.

    Args:
      depth:  Cut depth in meters measured inward from the +Z bark face
              (clamped to preserve at least a 0.30 m -Z hinge).
      spread: Cut mouth/chord width in meters (1.60..2.40 m), or a `(width, height)`
              tuple. When passed as a scalar and `height` is None, cut height is
              interpolated linearly across 0.90..1.60 m from `spread`.
      tooth:  Amplitude of jagged chipped-rim teeth in meters (0.02..0.08 m).
    """
    if isinstance(spread, (tuple, list)):
        if len(spread) != 2:
            raise ValueError("spread tuple must be (width, height)")
        wedge_width = float(spread[0])
        wedge_height = float(spread[1]) if height is None else float(height)
    else:
        wedge_width = float(spread)
        if height is not None:
            wedge_height = float(height)
        else:
            u_w = max(0.0, min(1.0, (wedge_width - CUT_WIDTH_MIN) / (CUT_WIDTH_MAX - CUT_WIDTH_MIN)))
            wedge_height = _lerp(CUT_HEIGHT_MIN, CUT_HEIGHT_MAX, u_w)

    tooth_amp = max(0.0, float(tooth))
    trunk_h = 8.00

    # Keep the deepest V-apex steadily around y ≈ 1.22–1.23 m across all cut heights
    u_h = max(0.0, min(1.0, (wedge_height - CUT_HEIGHT_MIN) / (CUT_HEIGHT_MAX - CUT_HEIGHT_MIN)))
    y_bot = _lerp(0.95, 0.75, u_h)
    y_top = y_bot + wedge_height
    y_apex = y_bot + wedge_height * 0.30

    # Subdivide 20 segments (all except the uncut -Z hinge j=4,5,6,7) -> 44 ring vertices
    subdiv_indices = [j for j in range(TRUNK_SEGMENTS) if j not in _HINGE_KEEP]
    j_vals, base_to_sub = _build_subdivided_j_list(subdiv_indices)
    n_sub = len(j_vals)

    idx_hinge_left = next(i for i, jf in enumerate(j_vals) if abs(jf - 8.0) < 1e-6)
    idx_hinge_right = next(i for i, jf in enumerate(j_vals) if abs(jf - 4.0) < 1e-6)

    # Determine the canonical cut arc once at y_apex so vertical quads align cleanly
    w_seed_apex = 1.1 + (y_apex / trunk_h) * 4.5
    apex_bark = [_trunk_ring_sample(y_apex, jf, trunk_h, wobble_seed=w_seed_apex) for jf in j_vals]
    z_front_ref = max(p[2] for p in apex_bark)
    z_back_ref = min(p[2] for p in apex_bark)
    span_ref = z_front_ref - z_back_ref
    eff_depth = max(0.05, min(float(depth), span_ref - CUT_HINGE_MIN))
    z_cut_ref = max(z_back_ref + CUT_HINGE_MIN, z_front_ref - eff_depth)
    r_ref = 0.5 * span_ref

    # Smooth angular opening from localized +Z wedge (width) to full chord slice across trunk
    phi_chord = math.acos(max(-0.995, min(0.995, z_cut_ref / r_ref)))
    phi_width = math.asin(min(0.98, (wedge_width * 0.5) / r_ref))
    wrap_t = _smoothstep((eff_depth - 0.80) / (2.00 - 0.80))
    phi_cut = _lerp(min(phi_width, phi_chord), phi_chord, wrap_t)
    phi_cut = min(phi_cut, math.radians(146.0))

    # Find frontmost vertex (+Z) and expand left/right along ring order within |phi| < phi_cut
    phis_apex = [math.atan2(p[0], p[2]) for p in apex_bark]
    s_front = min(range(n_sub), key=lambda idx: abs(phis_apex[idx]))

    idx_left = (s_front - 1) % n_sub
    while idx_left != idx_hinge_left and abs(phis_apex[idx_left]) < phi_cut:
        idx_left = (idx_left - 1) % n_sub

    idx_right = (s_front + 1) % n_sub
    while idx_right != idx_hinge_right and abs(phis_apex[idx_right]) < phi_cut:
        idx_right = (idx_right + 1) % n_sub

    # Ensure at least 3 interior cut vertices for even the shallowest chop
    cut_arc_indices: List[int] = []
    cur = (idx_left + 1) % n_sub
    while cur != idx_right:
        cut_arc_indices.append(cur)
        cur = (cur + 1) % n_sub
    if len(cut_arc_indices) < 3:
        if idx_left != idx_hinge_left:
            idx_left = (idx_left - 1) % n_sub
        if idx_right != idx_hinge_right:
            idx_right = (idx_right + 1) % n_sub
        cut_arc_indices = []
        cur = (idx_left + 1) % n_sub
        while cur != idx_right:
            cut_arc_indices.append(cur)
            cur = (cur + 1) % n_sub

    cut_arc_pos = {
        s_idx: (pos + 1) / (len(cut_arc_indices) + 1)
        for pos, s_idx in enumerate(cut_arc_indices)
    }
    actual_phi_cut = max(
        abs(phis_apex[idx_left]),
        abs(phis_apex[idx_right]),
        phi_cut,
    )

    # Progressive vertical stress cracks on deep stages (depth > 2.6 m)
    crack_t = _smoothstep((eff_depth - 2.60) / max(0.20, (span_ref - CUT_HINGE_MIN) - 2.60))
    crack_s_map: Dict[int, Tuple[float, bool]] = {}
    if crack_t > 0.05:
        crack_targets = [
            (10.5, 0.22 * crack_t, True),   # Left side stress crack
            (1.5, 0.20 * crack_t, True),    # Right side stress crack
            (17.5, 0.16 * crack_t, False),  # Front upper stress crack
        ]
        for target_j, depth_c, both_ends in crack_targets:
            best_s = min(range(n_sub), key=lambda idx: abs(j_vals[idx] - target_j))
            if best_s in cut_arc_pos:
                crack_s_map[best_s] = (depth_c, both_ends)

    m = MeshBuilder(mesh_name)

    # Bottom canonical 24-vert rings
    y_low_0 = 0.0
    y_low_1 = max(0.32, y_bot - 0.32)
    ring_0 = make_trunk_ring(
        y=y_low_0,
        diameter=DIAM_BASE_BOTTOM,
        segments=TRUNK_SEGMENTS,
        rib_depth=TRUNK_RIB_DEPTH,
    )
    ring_low = [
        _trunk_ring_sample(y_low_1, float(j), trunk_h, wobble_seed=1.1 + (y_low_1 / trunk_h) * 4.5)
        for j in range(TRUNK_SEGMENTS)
    ]

    # 6 cut-zone rings (consistent smooth topology across all stages)
    y_fade = y_top + 0.45
    cut_levels = [
        (y_bot, 0.00, "rim_bot"),
        (_lerp(y_bot, y_apex, 0.56), 0.60, "floor"),
        (y_apex, 1.00, "apex"),
        (_lerp(y_apex, y_top, 0.50), 0.48, "ceil"),
        (y_top, 0.00, "rim_top"),
        (y_fade, 0.00, "crack_fade"),
    ]

    cut_rings: List[List[Vec3]] = []
    cut_role_mask: List[List[str]] = []

    for lvl_idx, (yl, v_env, role) in enumerate(cut_levels):
        w_seed = 1.1 + (yl / trunk_h) * 4.5
        bark_pts = [_trunk_ring_sample(yl, jf, trunk_h, wobble_seed=w_seed) for jf in j_vals]
        z_front_l = max(p[2] for p in bark_pts)
        z_back_l = min(p[2] for p in bark_pts)
        z_cut_l = max(z_back_l + CUT_HINGE_MIN, z_front_l - eff_depth)

        p_left = bark_pts[idx_left]
        p_right = bark_pts[idx_right]
        z_edge = 0.5 * (p_left[2] + p_right[2])
        # Push depth past the chord line when the wedge is narrower than the full chord
        extra_push = max(0.0, z_edge - z_cut_l)

        ring_pts: List[Vec3] = []
        roles: List[str] = []

        for s_idx, p_bark in enumerate(bark_pts):
            px, py, pz = p_bark

            if role == "crack_fade":
                if s_idx in crack_s_map:
                    c_depth, _ = crack_s_map[s_idx]
                    r_xy = math.hypot(px, pz)
                    if r_xy > 1e-5:
                        sc = (r_xy - c_depth * 0.52) / r_xy
                        ring_pts.append((px * sc, py, pz * sc))
                        roles.append("crack")
                        continue
                ring_pts.append(p_bark)
                roles.append("bark")
                continue

            if s_idx in cut_arc_pos:
                u_arc = cut_arc_pos[s_idx]
                u_sym = abs(2.0 * u_arc - 1.0)  # 0 at +Z center, 1 at boundary
                edge_fade = math.sin(math.pi * u_arc) ** 0.5
                arch = math.sin(math.pi * u_arc)

                if role in ("rim_bot", "rim_top"):
                    if s_idx in crack_s_map:
                        c_depth, both_ends = crack_s_map[s_idx]
                        if role == "rim_top" or both_ends:
                            r_xy = math.hypot(px, pz)
                            sc = (r_xy - c_depth) / max(1e-5, r_xy)
                            dy_c = (0.14 if role == "rim_top" else -0.12) * crack_t
                            ring_pts.append((px * sc, py + dy_c, pz * sc))
                            roles.append("crack")
                            continue

                    # Jagged chipped bark rim scaled directly by `tooth`
                    jy = tooth_amp * edge_fade * _hash(s_idx * 2.9 + lvl_idx * 7.0, seed)
                    jr = -tooth_amp * 0.65 * edge_fade * (
                        0.5 + 0.5 * _hash(s_idx * 4.3 + lvl_idx * 5.0, seed + 2.0)
                    )
                    r_xy = math.hypot(px, pz)
                    sc = (r_xy + jr) / max(1e-5, r_xy)
                    ring_pts.append((px * sc, py + jy, pz * sc))
                    roles.append("wood")
                else:
                    # Smooth convex-arc-to-target interpolation -> guaranteed non-crossing ring
                    p_chord = _v_lerp(p_left, p_right, u_arc)
                    h_env = max(0.0, 1.0 - (u_sym ** 3.0))
                    z_tgt = max(z_cut_l, p_chord[2] - extra_push * h_env)
                    # Guarantee exact target depth at the +Z center of the cut
                    if u_sym < 0.15 and z_edge > z_cut_l:
                        z_tgt = z_cut_l
                    p_target = (p_chord[0], yl, min(pz, z_tgt))
                    pt = _v_lerp(p_bark, p_target, v_env)

                    # Subtle fibrous wood relief (+Z biased near apex so hinge stays >= 0.30 m)
                    y_rip = min(0.025, tooth_amp * 0.32) * arch * _hash(
                        s_idx * 5.1 + lvl_idx * 4.0, seed + 8.0
                    )
                    z_rip_amp = min(0.030, tooth_amp * 0.38)
                    # Keep center apex vertex strictly at z_cut_l for exact measured depth/hinge
                    if role == "apex" and s_idx == s_front:
                        z_rip = 0.0
                    else:
                        z_rip = z_rip_amp * arch * (
                            0.5 + 0.5 * _hash(s_idx * 3.1 + lvl_idx * 9.0, seed + 5.0)
                        )
                    ring_pts.append((pt[0], pt[1] + y_rip, max(z_cut_l, pt[2] + z_rip)))
                    roles.append("wood")
            else:
                ring_pts.append(p_bark)
                roles.append("bark")

        cut_rings.append(ring_pts)
        cut_role_mask.append(roles)

    # Upper canonical 24-vert rings up to exact y = 8.00 m (vertex-for-vertex docking with trunk_mid)
    y_upper_0 = max(3.15, y_fade + 0.50)
    upper_ys = [_lerp(y_upper_0, trunk_h, i / 4.0) for i in range(5)]
    upper_rings: List[List[Vec3]] = []
    for u_i, yu in enumerate(upper_ys):
        if u_i == len(upper_ys) - 1:
            ring_u = make_trunk_ring(
                y=trunk_h,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_u = [
                _trunk_ring_sample(yu, float(j), trunk_h, wobble_seed=1.1 + (yu / trunk_h) * 4.5)
                for j in range(TRUNK_SEGMENTS)
            ]
        upper_rings.append(ring_u)

    # 1) Bottom band + bottom cap
    moss_b0 = [(j % 4 == 1 or j % 6 == 3) for j in range(TRUNK_SEGMENTS)]
    m.add_loft_rings(
        [ring_0, ring_low],
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=[bark_rib_band_colors(TRUNK_SEGMENTS, 0, moss_mask=moss_b0)],
    )

    # 2) Transition 24 -> 44
    moss_b1 = [(j % 4 == 1 or j % 6 == 3) for j in range(TRUNK_SEGMENTS)]
    _add_transition_24_to_sub(
        m,
        ring_low,
        cut_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 1, moss_mask=moss_b1),
    )

    # 3) Cut-zone bands + crack-fade band
    cut_per_seg: List[List[ColorRGB]] = []
    for b in range(len(cut_rings) - 1):
        row: List[ColorRGB] = []
        r0 = cut_role_mask[b]
        r1 = cut_role_mask[b + 1]
        for s in range(n_sub):
            sn = (s + 1) % n_sub
            if "crack" in (r0[s], r0[sn], r1[s], r1[sn]):
                row.append(TREE_PALETTE["bark_deep"] if b >= 4 else TREE_PALETTE["wood_pith"])
            elif b < 4 and ("wood" in (r0[s], r0[sn])) and ("wood" in (r1[s], r1[sn])):
                if b in (1, 2) and (s % 4 == 0) and eff_depth > 1.80:
                    row.append(TREE_PALETTE["wood_ring"])
                else:
                    row.append(_wood_grain_color(b, s, seed))
            else:
                j_int = int(math.floor(j_vals[s]))
                if j_int % 2 == 0:
                    c = TREE_PALETTE["bark_light"] if (j_int // 2 + b) % 3 != 0 else TREE_PALETTE["bark_mid"]
                else:
                    c = TREE_PALETTE["bark_dark"] if (j_int // 2 + b) % 2 == 0 else TREE_PALETTE["bark_deep"]
                row.append(c)
        cut_per_seg.append(row)

    m.add_loft_rings(
        cut_rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=cut_per_seg,
    )

    # 4) Transition 44 -> 24
    _add_transition_sub_to_24(
        m,
        cut_rings[-1],
        upper_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 3),
    )

    # 5) Upper bands + exact top docking cap
    upper_cols = [
        bark_rib_band_colors(TRUNK_SEGMENTS, 4 + b)
        for b in range(len(upper_rings) - 1)
    ]
    m.add_loft_rings(
        upper_rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=True,
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=upper_cols,
    )

    # Progressive rim & stress splinters (positioned strictly inside trunk radius)
    if eff_depth >= 1.00 and len(cut_arc_indices) >= 5:
        splinter_fracs = (0.28, 0.72) if eff_depth < 2.60 else (0.18, 0.42, 0.62, 0.84)
        for idx_sp, frac in enumerate(splinter_fracs):
            s_pick = cut_arc_indices[min(len(cut_arc_indices) - 1, int(frac * len(cut_arc_indices)))]
            on_top = (idx_sp % 2 == 0)
            rim_pt = cut_rings[4][s_pick] if on_top else cut_rings[0][s_pick]
            # Pull base slightly inward along radial direction so splinter never expands bounds
            r_xy = math.hypot(rim_pt[0], rim_pt[2])
            inset = max(0.0, (r_xy - 0.14) / max(1e-5, r_xy))
            bx = rim_pt[0] * inset
            bz = rim_pt[2] * inset
            by = rim_pt[1] + (0.04 if on_top else -0.04)
            sp_len = _lerp(0.16, 0.30, min(1.0, (eff_depth - 1.0) / 3.5))
            ty = by + (-sp_len if on_top else sp_len)
            tx = bx * 0.94 + (0.04 if idx_sp % 2 == 0 else -0.04)
            tz = bz * 0.94
            rx = _lerp(0.055, 0.085, min(1.0, tooth_amp / CUT_TOOTH_MAX))
            rz = rx * 0.62
            add_splinter_shard(
                m,
                (bx, by, bz),
                (tx, ty, tz),
                radius_x=rx,
                radius_z=rz,
                color_bark=TREE_PALETTE["bark_dark"],
                color_wood=TREE_PALETTE["wood_cut"] if idx_sp % 2 == 0 else TREE_PALETTE["wood_splinter"],
                sides=4,
            )

    # Sever any buttress roots whose upper fin overlaps the cut opening (never severing root 6 on -Z hinge)
    chopped: Dict[int, float] = {}
    for k in range(8):
        if k == 6:
            continue
        base_ang = (2.0 * math.pi * k) / 8.0
        ang = base_ang + 0.09 * _hash(k, 3.7)
        phi_root = abs(math.atan2(math.cos(ang), math.sin(ang)))
        if phi_root <= actual_phi_cut + 0.22:
            chopped[k] = y_bot - 0.04

    _add_trunk_base_shared_details(
        m,
        chopped_roots=chopped,
        root_stations_chopped=9,
        cut_phi_rad=actual_phi_cut,
        cut_y_top=y_top,
    )

    m.ground_to_zero(center_xz=False)
    return m


# ---------------------------------------------------------------------------
# 4) debris_chips — Куча щепок (~600 tris)
# ---------------------------------------------------------------------------

def _add_wood_chip(
    m: MeshBuilder,
    center: Vec3,
    length: float,
    width: float,
    thickness: float,
    yaw: float,
    pitch: float,
    roll: float,
    seed: float,
    with_bark_edge: bool = False,
) -> None:
    """Add a watertight flat angular low-poly wood chip (36 triangles).

    Local frame: length along X, thickness along Y, width along Z.
    """
    hl = length * 0.5
    hw = width * 0.5
    ht = thickness * 0.5

    # 3 stations along X: tapered split start -> full middle -> sharp split tip
    # 6-vertex flattened hexagonal cross-section (CCW looking from +X -> -X)
    # Right-handed frame for +X axis: U = (0, 0, -1), V = (0, 1, 0) -> U x V = +X
    x_pos = [-hl, 0.04 * length * _hash(1.0, seed), hl]
    w_scales = [0.52, 1.00, 0.42]
    t_scales = [0.46, 1.00, 0.38]
    # Slight bow/twist along the chip length
    y_bows = [-0.14 * thickness, 0.16 * thickness, -0.10 * thickness]

    # 6-gon in (u, v) = (-z, y) coordinates, CCW
    hex_uv = [
        (1.00, 0.00),
        (0.58, 1.00),
        (-0.58, 1.00),
        (-1.00, 0.00),
        (-0.58, -1.00),
        (0.58, -1.00),
    ]

    def xform(p: Vec3) -> Vec3:
        q = rot_z(p, roll)
        q = rot_x(q, pitch)
        q = rot_y(q, yaw)
        return v_add(center, q)

    rings: List[List[Vec3]] = []
    for i in range(3):
        lx = x_pos[i]
        ws = w_scales[i]
        ts = t_scales[i]
        yb = y_bows[i]
        ring: List[Vec3] = []
        for j, (u_c, v_c) in enumerate(hex_uv):
            jit = 1.0 + 0.10 * _hash(i * 7 + j, seed)
            lz = -u_c * hw * ws * jit
            ly = yb + v_c * ht * ts * jit
            ring.append(xform((lx, ly, lz)))
        rings.append(ring)

    # Check if lowest vertex dips below y = 0; lift whole chip cleanly so zero-area clamping never occurs
    min_y = min(pt[1] for r in rings for pt in r)
    if min_y < 0.0:
        lift = -min_y
        rings = [[(pt[0], pt[1] + lift, pt[2]) for pt in r] for r in rings]

    per_seg: List[List[ColorRGB]] = []
    for b in range(2):
        row: List[ColorRGB] = []
        for j in range(6):
            if with_bark_edge and j in (0, 5):
                row.append(TREE_PALETTE["bark_mid"])
            elif (j + b + int(abs(seed))) % 4 == 0:
                row.append(TREE_PALETTE["wood_splinter"])
            elif (j + b) % 2 == 0:
                row.append(TREE_PALETTE["wood_cut"])
            else:
                row.append(TREE_PALETTE["wood_cut_alt"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["wood_cut"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=TREE_PALETTE["wood_cut_alt"],
        cap_end_color=TREE_PALETTE["wood_splinter"],
        per_segment_colors=per_seg,
    )


def make_debris_chips() -> MeshBuilder:
    """4) debris_chips — Pile of 16 flat wood chips (0.15-0.45 m long, 0.03-0.08 m thick), Ø1.30 m x 0.30 m."""
    m = MeshBuilder("DebrisChips")

    # 16 flat chips arranged in an organic mound:
    #   - 10 outer/base chips defining Ø1.30 m footprint on y = 0
    #   - 6 upper heaped chips piled up to exact height 0.30 m
    # Tuple: (cx, cy, cz, length, width, thickness, yaw, pitch, roll, with_bark)
    chip_defs = [
        # Outer ring / base layer (10 chips)
        (0.44, 0.04, 0.08, 0.42, 0.14, 0.055, 0.25, 0.08, -0.10, True),
        (-0.45, 0.04, -0.06, 0.40, 0.15, 0.060, -0.35, -0.06, 0.12, True),
        (0.08, 0.04, 0.45, 0.43, 0.14, 0.052, 1.38, 0.10, -0.08, False),
        (-0.06, 0.04, -0.45, 0.41, 0.15, 0.058, 1.72, -0.08, 0.09, True),
        (0.32, 0.05, 0.34, 0.34, 0.13, 0.048, 0.88, 0.14, -0.12, False),
        (-0.34, 0.05, 0.31, 0.36, 0.12, 0.045, 2.25, -0.10, 0.14, False),
        (0.35, 0.05, -0.30, 0.32, 0.12, 0.044, -0.82, 0.12, 0.10, False),
        (-0.31, 0.05, -0.33, 0.35, 0.14, 0.050, -2.35, -0.12, -0.10, False),
        (0.16, 0.04, -0.18, 0.26, 0.11, 0.042, 0.55, 0.05, 0.08, False),
        (-0.19, 0.04, 0.16, 0.24, 0.10, 0.038, -1.10, -0.06, -0.07, False),
        # Middle & upper heaped layer (6 chips rising naturally to y = 0.30 m)
        (0.15, 0.12, 0.10, 0.38, 0.14, 0.064, 0.42, 0.22, -0.26, False),
        (-0.16, 0.13, -0.08, 0.36, 0.13, 0.062, -0.65, -0.18, 0.28, False),
        (0.04, 0.15, -0.16, 0.30, 0.12, 0.056, 1.25, 0.24, 0.22, False),
        (-0.08, 0.16, 0.15, 0.28, 0.11, 0.052, -1.45, -0.20, -0.25, False),
        (0.05, 0.22, 0.03, 0.34, 0.13, 0.068, 0.95, 0.28, -0.32, False),
        (-0.04, 0.24, -0.03, 0.22, 0.11, 0.060, -0.40, -0.25, 0.35, False),
    ]

    for idx, (cx, cy, cz, length, width, thick, yaw, pitch, roll, bark) in enumerate(chip_defs):
        _add_wood_chip(
            m,
            center=(cx, cy, cz),
            length=length,
            width=width,
            thickness=thick,
            yaw=yaw,
            pitch=pitch,
            roll=roll,
            seed=idx * 3.7 + 1.2,
            with_bark_edge=bark,
        )

    # Normalize pile cleanly to exact target envelope Ø1.30 m x height 0.30 m on y = 0
    m.ground_to_zero(center_xz=True)
    dx, dy, dz = m.dimensions()
    sx = 1.30 / dx if dx > 1e-5 else 1.0
    sy = 0.30 / dy if dy > 1e-5 else 1.0
    sz = 1.30 / dz if dz > 1e-5 else 1.0
    # Recompute exact positions & flat normals after uniform per-axis fit
    if abs(sx - 1.0) > 1e-4 or abs(sy - 1.0) > 1e-4 or abs(sz - 1.0) > 1e-4:
        m.positions = [(x * sx, y * sy, z * sz) for (x, y, z) in m.positions]
        for t in range(m.triangle_count):
            i0, i1, i2 = m.indices[3 * t], m.indices[3 * t + 1], m.indices[3 * t + 2]
            n = v_norm(v_cross(v_sub(m.positions[i1], m.positions[i0]), v_sub(m.positions[i2], m.positions[i0])))
            m.normals[i0] = n
            m.normals[i1] = n
            m.normals[i2] = n

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 5) log_piece_short — Полено (~500 tris)
# ---------------------------------------------------------------------------

def make_log_piece_short() -> MeshBuilder:
    """5) log_piece_short — Short sawing log round: Ø2.00 m, length 0.80 m, growth rings on both ends."""
    m = MeshBuilder("LogPieceShort")
    diam = 2.00
    radius = diam * 0.5
    length = 0.794  # Accounts for subtle 0.003 m cap height jitter -> exact 0.80 m total X length
    x0 = -length * 0.5
    x1 = length * 0.5
    seg = 16  # 8 longitudinal bark ribs (matches log_section & fallen_log)
    n_bands = 2

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        px = _lerp(x0, x1, t)
        ring: List[Vec3] = []
        for j in range(seg):
            theta = (2.0 * math.pi * j) / seg
            is_ridge = (j % 2 == 0)
            r = radius if is_ridge else radius * 0.942
            r += 0.012 * math.sin(math.pi * t) * math.cos(3.0 * theta + 0.8)
            z_off = -r * math.cos(theta)
            y_off = r * math.sin(theta)
            py = max(0.0, radius + y_off)
            if py < 0.025:
                py = 0.0
            ring.append((px, py, z_off))
        rings.append(ring)

    for b in range(n_bands):
        row: List[ColorRGB] = []
        for j in range(seg):
            theta = (2.0 * math.pi * (j + 0.5)) / seg
            sv = math.sin(theta)
            if sv > 0.65 and b == 1 and j % 3 == 0:
                row.append(TREE_PALETTE["moss_main"])
            elif j % 2 == 0:
                row.append(TREE_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else TREE_PALETTE["bark_mid"])
            else:
                row.append(TREE_PALETTE["bark_dark"] if sv > -0.35 else TREE_PALETTE["bark_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # 3 visible concentric dark/light growth rings on BOTH cut ends (6 bands + pith fan -> ~480 tris total)
    ring_specs = [
        (0.92, TREE_PALETTE["bark_dark"]),
        (0.76, TREE_PALETTE["wood_cut"]),
        (0.65, TREE_PALETTE["wood_ring"]),
        (0.49, TREE_PALETTE["wood_cut_alt"]),
        (0.38, TREE_PALETTE["wood_ring"]),
        (0.22, TREE_PALETTE["wood_cut"]),
    ]
    add_ringed_cap(
        m,
        rings[0],
        (x0, radius, 0.0),
        is_end=False,
        ring_specs=ring_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(-1.0, 0.0, 0.0),
        wobble_amp=0.028,
        wobble_seed=3.4,
        height_jitter=0.003,
    )
    add_ringed_cap(
        m,
        rings[-1],
        (x1, radius, 0.0),
        is_end=True,
        ring_specs=ring_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(1.0, 0.0, 0.0),
        wobble_amp=0.028,
        wobble_seed=5.1,
        height_jitter=0.003,
    )

    # Small moss tuft on the top bark crest (+24 tris -> 504 tris total)
    add_moss_cushion(
        m,
        center=(0.05, diam - 0.08, 0.12),
        radii=(0.20, 0.08, 0.18),
        yaw=0.35,
        segments=6,
        rings_lat=2,
        seed=91.0,
        clamp_min_y=0.0,
    )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) fall_debris — Обломок ствола (~900 tris)
# ---------------------------------------------------------------------------

def make_fall_debris() -> MeshBuilder:
    """6) fall_debris — Fallen trunk debris: Ø1.80 m, length 3.00 m, lying on side, 1 ringed / 1 torn fibrous end."""
    m = MeshBuilder("FallDebris")
    diam = 1.80
    radius = diam * 0.5  # 0.90 m
    total_len = 3.00
    # Body runs from x = -1.50 (flat ringed cut) to x = +0.94 (jagged snap rim),
    # with torn wood-fiber splinters protruding out to exact x = +1.50 m -> total length 3.00 m!
    x_start = -total_len * 0.5
    x_break = total_len * 0.5 - 0.56
    seg = 16  # 8 longitudinal bark ribs
    n_bands = 5

    # Jagged snap axial offsets along the +X torn rim
    break_x_offs = [
        0.14 * math.sin(3.0 * (2.0 * math.pi * j / seg) + 0.7)
        + 0.09 * math.cos(5.0 * (2.0 * math.pi * j / seg) - 0.5)
        + 0.06 * _hash(j, 6.3)
        for j in range(seg)
    ]

    rings: List[List[Vec3]] = []
    per_seg: List[List[ColorRGB]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        x_base = _lerp(x_start, x_break, t)
        z_curve = 0.05 * math.sin(math.pi * t)
        r_local = radius * _lerp(1.00, 0.96, t)

        ring: List[Vec3] = []
        for j in range(seg):
            theta = (2.0 * math.pi * j) / seg + 0.06 * math.sin(math.pi * t)
            is_ridge = (j % 2 == 0)
            r = r_local if is_ridge else r_local * 0.935
            r += 0.020 * math.sin(math.pi * t) * math.sin(3.0 * theta + i * 0.5)
            z_off = -r * math.cos(theta)
            y_off = r * math.sin(theta)
            py = max(0.0, radius + y_off)
            if py < 0.035:
                py = 0.0
            px = x_base + (break_x_offs[j] * (t ** 2.6) if i > 0 else 0.0)
            ring.append((px, py, z_curve + z_off))
        rings.append(ring)

    for b in range(n_bands):
        row: List[ColorRGB] = []
        for j in range(seg):
            theta = (2.0 * math.pi * (j + 0.5)) / seg
            sv = math.sin(theta)
            if sv > 0.55 and (1 <= b <= 3) and (b + j) % 3 != 0:
                row.append(TREE_PALETTE["moss_main"] if (b + j) % 2 == 0 else TREE_PALETTE["moss_dark"])
            elif j % 2 == 0:
                row.append(TREE_PALETTE["bark_light"] if (b + j // 2) % 2 == 0 else TREE_PALETTE["bark_mid"])
            else:
                row.append(TREE_PALETTE["bark_dark"] if sv > -0.30 else TREE_PALETTE["bark_deep"])
        per_seg.append(row)

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=per_seg,
    )

    # -X flat cut end with 4 clear annual growth rings (9 bands + fan = 304 tris)
    cut_specs = make_growth_ring_specs(num_dark_rings=4, has_bark_rim=True)
    add_ringed_cap(
        m,
        rings[0],
        (x_start, radius, 0.0),
        is_end=False,
        ring_specs=cut_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(-1.0, 0.0, 0.0),
        wobble_amp=0.030,
        wobble_seed=4.8,
        height_jitter=0.003,
    )

    # +X torn broken face (4 rough uneven wood bands = 144 tris)
    broken_specs = [
        (0.88, TREE_PALETTE["bark_dark"]),
        (0.70, TREE_PALETTE["wood_cut"]),
        (0.50, TREE_PALETTE["wood_splinter"]),
        (0.28, TREE_PALETTE["wood_ring"]),
    ]
    add_ringed_cap(
        m,
        rings[-1],
        (x_break - 0.14, radius, 0.0),
        is_end=True,
        ring_specs=broken_specs,
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(1.0, 0.0, 0.0),
        wobble_amp=0.06,
        wobble_seed=9.4,
        height_jitter=0.075,
    )

    # 10 torn wooden fiber splinters jutting wildly from the snapped +X face (up to exact x = +1.50 m)
    # Mix of thick outer bark-backed splinters and thinner inner heartwood fibers
    fiber_specs = [
        # (ang, rad_frac, tip_x, dy_splay, dz_splay, rx, rz, sides)
        (0.15, 0.72, 1.50, 0.04, 0.04, 0.15, 0.10, 5),
        (0.95, 0.66, 1.38, 0.08, -0.05, 0.13, 0.09, 5),
        (1.75, 0.74, 1.46, 0.07, 0.02, 0.16, 0.11, 5),
        (2.55, 0.68, 1.32, 0.03, 0.06, 0.13, 0.09, 5),
        (3.40, 0.64, 1.42, -0.02, 0.05, 0.14, 0.09, 5),
        (4.30, 0.58, 1.28, 0.02, -0.04, 0.12, 0.08, 4),
        (5.25, 0.66, 1.44, -0.03, -0.06, 0.14, 0.10, 5),
        # Inner core torn fibers
        (0.60, 0.34, 1.36, 0.03, -0.02, 0.10, 0.07, 4),
        (1.65, 0.32, 1.43, 0.04, 0.03, 0.095, 0.065, 4),
        (2.40, 0.30, 1.40, -0.02, 0.03, 0.09, 0.07, 4),
        (3.55, 0.26, 1.33, -0.03, -0.02, 0.085, 0.06, 4),
        (4.20, 0.28, 1.26, 0.04, 0.02, 0.09, 0.06, 4),
        (5.40, 0.31, 1.38, -0.02, -0.03, 0.095, 0.065, 4),
    ]
    for k, (ang, rf, tx, dy, dz, rx, rz, sides) in enumerate(fiber_specs):
        rr = radius * rf
        by = max(0.24, radius + rr * math.sin(ang))
        bz = -rr * math.cos(ang)
        bx = x_break - 0.24
        tip_y = max(0.18, min(diam - 0.12, by + dy))
        add_splinter_shard(
            m,
            (bx, by, bz),
            (tx, tip_y, bz * 0.94 + dz),
            radius_x=rx,
            radius_z=rz,
            color_bark=TREE_PALETTE["bark_dark"] if rf > 0.55 else TREE_PALETTE["wood_ring"],
            color_wood=TREE_PALETTE["wood_cut"] if k % 2 == 0 else TREE_PALETTE["wood_splinter"],
            sides=sides,
        )

    # 2 moss cushions resting on the upper bark
    for k, (mx, mz) in enumerate(((-0.72, 0.12), (0.18, -0.14))):
        add_moss_cushion(
            m,
            center=(mx, diam - 0.11, mz),
            radii=(0.36, 0.11, 0.26),
            yaw=0.35 * (1 if k == 0 else -1),
            segments=6,
            rings_lat=2,
            seed=120.0 + k * 5.3,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 6) Split Trunk at Chest Height (Y = 1.80 m): trunk_lower + trunk_upper
# ---------------------------------------------------------------------------

SPLIT_Y = 1.80


def _canonical_split_ring(y_world: float = SPLIT_Y, trunk_h: float = 8.00) -> List[Vec3]:
    """Canonical 24-vertex trunk ring at height y_world shared by trunk_lower and trunk_upper."""
    w_seed = 1.1 + (y_world / trunk_h) * 4.5
    return [
        _trunk_ring_sample(y_world, float(j), trunk_h, wobble_seed=w_seed)
        for j in range(TRUNK_SEGMENTS)
    ]


def make_trunk_lower() -> MeshBuilder:
    """Chest-high stump base (0.00..1.80 m) with buttress roots and flat ringed cut top."""
    m = MeshBuilder("TrunkLower")
    trunk_h = 8.00
    ys = [0.0, 0.45, 0.90, 1.35, SPLIT_Y]

    rings: List[List[Vec3]] = []
    for idx, y in enumerate(ys):
        if idx == 0:
            ring = make_trunk_ring(
                y=0.0,
                diameter=DIAM_BASE_BOTTOM,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
            )
        else:
            ring = _canonical_split_ring(y, trunk_h)
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(len(rings) - 1):
        moss_mask = [(b <= 1 and (j % 4 == 1 or j % 6 == 3)) for j in range(TRUNK_SEGMENTS)]
        per_seg.append(bark_rib_band_colors(TRUNK_SEGMENTS, b, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=per_seg,
    )

    # Flat horizontal wood cut face at exact Y = SPLIT_Y with concentric growth rings
    add_ringed_cap(
        m,
        outer_ring=rings[-1],
        center=(0.0, SPLIT_Y, 0.0),
        is_end=True,
        ring_specs=make_growth_ring_specs(5, has_bark_rim=True),
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, 1.0, 0.0),
        wobble_amp=0.022,
        wobble_seed=2.7,
        height_jitter=0.0,
    )

    # All 8 buttress roots cleanly capped below SPLIT_Y + crevice moss cushions
    for k in range(8):
        base_ang = (2.0 * math.pi * k) / 8.0
        ang = base_ang + 0.09 * _hash(k, 3.7)
        reach = 2.50 + 0.06 * _hash(k, 1.9)
        attach_h = 3.20 + 0.85 * (0.5 + 0.5 * _hash(k, 8.2))
        width_b = 0.82 + 0.18 * (0.5 + 0.5 * _hash(k, 5.4))
        _add_chopped_buttress_root(
            m,
            angle=ang,
            trunk_radius=DIAM_BASE_BOTTOM * 0.5,
            reach=reach,
            attach_height=attach_h,
            width_base=width_b,
            height_mid=0.72,
            cut_y_ceil=SPLIT_Y - 0.08,
            stations=9,
            segments=8,
            seed=k * 1.7 + 0.5,
            with_side_toe=True,
        )

        crevice_ang = base_ang + math.pi / 8.0
        r_moss = DIAM_BASE_BOTTOM * 0.5 + 0.35 + 0.15 * abs(_hash(k, 11.3))
        mx = r_moss * math.cos(crevice_ang)
        mz = r_moss * math.sin(crevice_ang)
        add_moss_cushion(
            m,
            center=(mx, 0.24, mz),
            radii=(0.55, 0.28, 0.42),
            yaw=crevice_ang,
            segments=8,
            rings_lat=2,
            seed=k * 2.3,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=False)
    return m


def make_trunk_upper() -> MeshBuilder:
    """Upper base trunk (1.80..8.00 m, local Y = 0.00..6.20 m) docking onto trunk_lower & trunk_mid."""
    m = MeshBuilder("TrunkUpper")
    trunk_h = 8.00
    n_bands = 7
    rings: List[List[Vec3]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        y_world = _lerp(SPLIT_Y, trunk_h, t)
        if i == n_bands:
            ring_w = make_trunk_ring(
                y=trunk_h,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_w = _canonical_split_ring(y_world, trunk_h)
        rings.append([(x, y - SPLIT_Y, z) for (x, y, z) in ring_w])

    per_seg = [bark_rib_band_colors(TRUNK_SEGMENTS, 3 + b) for b in range(n_bands)]

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=True,
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=per_seg,
    )

    # Flat bottom wood cut face at local y = 0.0 matching trunk_lower top ring vertex-for-vertex
    add_ringed_cap(
        m,
        outer_ring=rings[0],
        center=(0.0, 0.0, 0.0),
        is_end=False,
        ring_specs=make_growth_ring_specs(5, has_bark_rim=True),
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, -1.0, 0.0),
        wobble_amp=0.022,
        wobble_seed=2.7,
        height_jitter=0.0,
    )

    # Upper moss cushions (shifted down by SPLIT_Y)
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.4
        ym_world = 2.6 + 1.4 * (k % 3) * 0.5
        t_m = ym_world / trunk_h
        r_at = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t_m ** 0.85) * 0.49
        add_moss_cushion(
            m,
            center=(r_at * math.cos(ang), ym_world - SPLIT_Y, r_at * math.sin(ang)),
            radii=(0.45, 0.38, 0.24),
            yaw=ang + math.pi * 0.5,
            segments=8,
            rings_lat=2,
            seed=20.0 + k * 3.1,
            clamp_min_y=0.05,
        )

    m.ground_to_zero(center_xz=False)
    return m


# ---------------------------------------------------------------------------
# 7) Smooth V-Plug Destruction System: trunk_base_socket + trunk_wedge_plug
# ---------------------------------------------------------------------------

VPLUG_Y_BOT = 0.85
VPLUG_Y_APEX = 1.35
VPLUG_Y_TOP = 1.95
VPLUG_DEPTH = 2.05
VPLUG_WIDTH = 2.15


def build_vplug_pair(
    depth: float = VPLUG_DEPTH,
    width: float = VPLUG_WIDTH,
    seed: float = 19.7,
) -> Tuple[MeshBuilder, MeshBuilder]:
    """Build exact-matching watertight trunk_base_socket + sliding trunk_wedge_plug.

    The V-notch faces +Z. As trunk_wedge_plug translates along -Z by `progress * VPLUG_DEPTH`
    (progress in 0..1), every vertex of the plug remains strictly inside the outer bark
    cylinder of the trunk (zero back-side or side poke-through).
    """
    trunk_h = 8.00
    y_bot = VPLUG_Y_BOT
    y_apex = VPLUG_Y_APEX
    y_top = VPLUG_Y_TOP

    subdiv_indices = [j for j in range(TRUNK_SEGMENTS) if j not in _HINGE_KEEP]
    j_vals, base_to_sub = _build_subdivided_j_list(subdiv_indices)
    n_sub = len(j_vals)

    idx_hinge_left = next(i for i, jf in enumerate(j_vals) if abs(jf - 8.0) < 1e-6)
    idx_hinge_right = next(i for i, jf in enumerate(j_vals) if abs(jf - 4.0) < 1e-6)

    w_seed_apex = 1.1 + (y_apex / trunk_h) * 4.5
    apex_bark = [_trunk_ring_sample(y_apex, jf, trunk_h, wobble_seed=w_seed_apex) for jf in j_vals]
    z_front_ref = max(p[2] for p in apex_bark)
    z_back_ref = min(p[2] for p in apex_bark)
    span_ref = z_front_ref - z_back_ref
    eff_depth = max(0.30, min(float(depth), span_ref * 0.46))
    r_ref = 0.5 * span_ref

    # Keep mouth angular half-width safely below ~30 deg so z_edge > eff_depth / 2 (zero side poke)
    phi_cut = min(math.asin(min(0.85, (width * 0.5) / r_ref)), math.radians(32.0))
    phis_apex = [math.atan2(p[0], p[2]) for p in apex_bark]
    s_front = min(range(n_sub), key=lambda idx: abs(phis_apex[idx]))

    idx_left = (s_front - 1) % n_sub
    while idx_left != idx_hinge_left and abs(phis_apex[idx_left]) < phi_cut:
        idx_left = (idx_left - 1) % n_sub

    idx_right = (s_front + 1) % n_sub
    while idx_right != idx_hinge_right and abs(phis_apex[idx_right]) < phi_cut:
        idx_right = (idx_right + 1) % n_sub

    # Ordered list of indices along the cut arc INCLUDING boundary idx_left and idx_right
    arc_full: List[int] = []
    cur = idx_left
    while True:
        arc_full.append(cur)
        if cur == idx_right:
            break
        cur = (cur + 1) % n_sub

    cut_arc_indices = arc_full[1:-1]
    cut_arc_pos = {
        s_idx: (pos + 1) / (len(cut_arc_indices) + 1)
        for pos, s_idx in enumerate(cut_arc_indices)
    }
    actual_phi_cut = max(abs(phis_apex[idx_left]), abs(phis_apex[idx_right]), phi_cut)

    cut_levels = [
        (y_bot, 0.00, "rim_bot"),
        (_lerp(y_bot, y_apex, 0.52), 0.55, "floor"),
        (y_apex, 1.00, "apex"),
        (_lerp(y_apex, y_top, 0.50), 0.50, "ceil"),
        (y_top, 0.00, "rim_top"),
    ]

    bark_rings: List[List[Vec3]] = []
    socket_rings: List[List[Vec3]] = []
    role_masks: List[List[str]] = []

    for yl, v_env, role in cut_levels:
        w_seed = 1.1 + (yl / trunk_h) * 4.5
        b_pts = [_trunk_ring_sample(yl, jf, trunk_h, wobble_seed=w_seed) for jf in j_vals]
        z_front_l = max(p[2] for p in b_pts)
        z_cut_l = z_front_l - eff_depth

        p_left = b_pts[idx_left]
        p_right = b_pts[idx_right]
        z_edge = 0.5 * (p_left[2] + p_right[2])
        extra_push = max(0.0, z_edge - z_cut_l)

        s_pts: List[Vec3] = []
        roles: List[str] = []

        for s_idx, p_bark in enumerate(b_pts):
            if s_idx in cut_arc_pos and v_env > 0.0:
                u_arc = cut_arc_pos[s_idx]
                u_sym = abs(2.0 * u_arc - 1.0)
                p_chord = _v_lerp(p_left, p_right, u_arc)
                # Taper plug/notch smoothly inward toward X=0 at deep apex for natural V-wedge
                x_taper = _lerp(p_chord[0], p_chord[0] * 0.72, v_env)
                h_env = max(0.0, 1.0 - (u_sym ** 2.4))
                z_tgt = max(z_cut_l, p_chord[2] - extra_push * h_env)
                if u_sym < 0.12:
                    z_tgt = z_cut_l
                p_target = (x_taper, yl, min(p_bark[2], z_tgt))
                s_pts.append(_v_lerp(p_bark, p_target, v_env))
                roles.append("wood")
            elif s_idx in cut_arc_pos:
                s_pts.append(p_bark)
                roles.append("wood")
            else:
                s_pts.append(p_bark)
                roles.append("bark")

        bark_rings.append(b_pts)
        socket_rings.append(s_pts)
        role_masks.append(roles)

    # --- Build trunk_base_socket ---
    ms = MeshBuilder("TrunkBaseSocket")

    y_low_1 = max(0.32, y_bot - 0.30)
    ring_0 = make_trunk_ring(
        y=0.0,
        diameter=DIAM_BASE_BOTTOM,
        segments=TRUNK_SEGMENTS,
        rib_depth=TRUNK_RIB_DEPTH,
    )
    ring_low = [
        _trunk_ring_sample(y_low_1, float(j), trunk_h, wobble_seed=1.1 + (y_low_1 / trunk_h) * 4.5)
        for j in range(TRUNK_SEGMENTS)
    ]

    y_upper_0 = y_top + 0.65
    upper_ys = [_lerp(y_upper_0, trunk_h, i / 4.0) for i in range(5)]
    upper_rings: List[List[Vec3]] = []
    for u_i, yu in enumerate(upper_ys):
        if u_i == len(upper_ys) - 1:
            ring_u = make_trunk_ring(
                y=trunk_h,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_u = [
                _trunk_ring_sample(yu, float(j), trunk_h, wobble_seed=1.1 + (yu / trunk_h) * 4.5)
                for j in range(TRUNK_SEGMENTS)
            ]
        upper_rings.append(ring_u)

    moss_b0 = [(j % 4 == 1 or j % 6 == 3) for j in range(TRUNK_SEGMENTS)]
    ms.add_loft_rings(
        [ring_0, ring_low],
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=[bark_rib_band_colors(TRUNK_SEGMENTS, 0, moss_mask=moss_b0)],
    )

    _add_transition_24_to_sub(
        ms,
        ring_low,
        socket_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 1, moss_mask=moss_b0),
    )

    cut_per_seg: List[List[ColorRGB]] = []
    for b in range(len(socket_rings) - 1):
        row: List[ColorRGB] = []
        r0 = role_masks[b]
        r1 = role_masks[b + 1]
        for s in range(n_sub):
            sn = (s + 1) % n_sub
            if ("wood" in (r0[s], r0[sn])) and ("wood" in (r1[s], r1[sn])):
                if b in (1, 2) and (s % 3 == 0):
                    row.append(TREE_PALETTE["wood_ring"])
                else:
                    row.append(_wood_grain_color(b, s, seed))
            else:
                j_int = int(math.floor(j_vals[s]))
                if j_int % 2 == 0:
                    c = TREE_PALETTE["bark_light"] if (j_int // 2 + b) % 3 != 0 else TREE_PALETTE["bark_mid"]
                else:
                    c = TREE_PALETTE["bark_dark"] if (j_int // 2 + b) % 2 == 0 else TREE_PALETTE["bark_deep"]
                row.append(c)
        cut_per_seg.append(row)

    ms.add_loft_rings(
        socket_rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=False,
        per_segment_colors=cut_per_seg,
    )

    _add_transition_sub_to_24(
        ms,
        socket_rings[-1],
        upper_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 3),
    )

    upper_cols = [bark_rib_band_colors(TRUNK_SEGMENTS, 4 + b) for b in range(len(upper_rings) - 1)]
    ms.add_loft_rings(
        upper_rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=True,
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=upper_cols,
    )

    chopped: Dict[int, float] = {}
    for k in range(8):
        if k == 6:
            continue
        base_ang = (2.0 * math.pi * k) / 8.0
        ang = base_ang + 0.09 * _hash(k, 3.7)
        phi_root = abs(math.atan2(math.cos(ang), math.sin(ang)))
        if phi_root <= actual_phi_cut + 0.25:
            chopped[k] = y_bot - 0.05

    _add_trunk_base_shared_details(
        ms,
        chopped_roots=chopped,
        root_stations_chopped=9,
        cut_phi_rad=actual_phi_cut,
        cut_y_top=y_top,
    )
    ms.ground_to_zero(center_xz=False)

    # --- Build exact-matching watertight trunk_wedge_plug ---
    # Front face = bark_rings patch (colored fresh chopped wood so retracting reveals wood),
    # Back face = socket_rings patch (reversed winding -> watertight closed wedge!).
    mp = MeshBuilder("TrunkWedgePlug")
    n_arc = len(arc_full)
    n_lvl = len(cut_levels)

    # Tiny uniform shrink toward plug centroid? No — share exact boundary loop so 0 open edges!
    # We offset the whole plug -0.005 m in Z after building so it never Z-fights the bark rim.
    for b in range(n_lvl - 1):
        for k in range(n_arc - 1):
            s0 = arc_full[k]
            s1 = arc_full[k + 1]

            # Front (+Z) face of plug: fresh chopped wood grain
            f00 = bark_rings[b][s0]
            f01 = bark_rings[b][s1]
            f11 = bark_rings[b + 1][s1]
            f10 = bark_rings[b + 1][s0]
            col_front = (
                TREE_PALETTE["wood_ring"]
                if (b in (1, 2) and k % 3 == 1)
                else _wood_grain_color(b, k, seed + 4.1)
            )
            mp.add_quad(f00, f01, f11, f10, col_front)

            # Back (-Z) V-face of plug: opposite winding closes the solid shell seamlessly
            k00 = socket_rings[b][s0]
            k01 = socket_rings[b][s1]
            k11 = socket_rings[b + 1][s1]
            k10 = socket_rings[b + 1][s0]
            col_back = TREE_PALETTE["wood_pith"]
            mp.add_quad(k01, k00, k10, k11, col_back)

    mp.translate(0.0, 0.0, -0.005)
    return ms, mp


def make_trunk_base_socket() -> MeshBuilder:
    ms, _ = build_vplug_pair()
    return ms


def make_trunk_wedge_plug() -> MeshBuilder:
    """Standalone sliding V-plug grounded to y = 0 (anchor in trunk space is Y = VPLUG_Y_BOT)."""
    _, mp = build_vplug_pair()
    mp.ground_to_zero(center_xz=False)
    return mp


def verify_vplug_no_poke_through(socket_m: MeshBuilder, plug_m: MeshBuilder) -> Tuple[bool, float]:
    """Verify at 101 slide steps in [0, VPLUG_DEPTH] that plug never pokes outside outer trunk bark."""
    trunk_h = 8.00
    min_clearance = 999.0
    for step in range(1, 101):
        t = step / 100.0
        slide = t * VPLUG_DEPTH
        for x, y, z in plug_m.positions:
            z_s = z - slide
            r_pt = math.hypot(x, z_s)
            # Evaluate exact outer bark radius at this exact (y, theta)
            theta = math.atan2(z_s, x)
            env = math.sin(math.pi * max(0.0, min(1.0, y / trunk_h)))
            twist = 0.085 * env
            j_float = (-(theta - twist) * TRUNK_SEGMENTS) / (2.0 * math.pi)
            w_seed = 1.1 + (y / trunk_h) * 4.5
            bx, _, bz = _trunk_ring_sample(y, j_float, trunk_h, wobble_seed=w_seed)
            r_bark = math.hypot(bx, bz)
            clearance = r_bark - r_pt
            if clearance < min_clearance:
                min_clearance = clearance
    return (min_clearance >= -0.002), min_clearance


# ---------------------------------------------------------------------------
# 8) chip_debris — Single lightweight flying wood chip (36 tris)
# ---------------------------------------------------------------------------

def make_chip_debris() -> MeshBuilder:
    """Single low-poly watertight flying wood chip (~36 tris) for hit particle bursts."""
    m = MeshBuilder("ChipDebris")
    _add_wood_chip(
        m,
        center=(0.0, 0.06, 0.0),
        length=0.26,
        width=0.11,
        thickness=0.045,
        yaw=0.18,
        pitch=0.06,
        roll=-0.08,
        seed=7.4,
        with_bark_edge=True,
    )
    m.ground_to_zero(center_xz=True)
    return m


# ---------------------------------------------------------------------------
# 9) 360° "The Forest"-Style Radial Chop System:
#    trunk_stump_base (0..1.25 m) + trunk_chop_ring (48 V-chunks + spindle, 1.25..2.35 m)
#    + trunk_upper_tall (2.35..8.00 m, local 0..5.65 m)
# ---------------------------------------------------------------------------

RADIAL_Y_BOT = 1.30
RADIAL_Y_MID = 1.75
RADIAL_Y_TOP = 2.20
RADIAL_SECTORS = 24  # 1 exact trunk segment (15°, ~0.58 m wide!) per sector -> 0.000000 m seam!
RADIAL_LAYERS = 6    # 6 fine nested V-notched depth shells per sector -> 144 removable chunks!

# 5-ring progressive V-wedge radial fractions (y_bot, y_lo, y_mid, y_hi, y_top):
# Outer shells keep bark flush at top & bottom and carve a true horizontal V-notch in the middle
# (The Forest style — never punching out a tall rectangular window in the bark!).
_RADIAL_BOUNDS: List[Tuple[float, float, float, float, float]] = [
    (1.000, 1.000, 1.000, 1.000, 1.000),  # Shell 0: intact outer bark (0.0000 m seam)
    (0.992, 0.975, 0.825, 0.975, 0.992),  # Shell 1: shallow crisp V-bite in center, bark unbroken above/below
    (0.982, 0.895, 0.675, 0.895, 0.982),  # Shell 2: wider golden V-wedge with bark rim framing top & bottom
    (0.958, 0.775, 0.515, 0.775, 0.958),  # Shell 3: deep 45° V-cut into mid sapwood
    (0.840, 0.605, 0.355, 0.605, 0.840),  # Shell 4: deep amber heartwood V-trough
    (0.560, 0.385, 0.205, 0.385, 0.560),  # Shell 5: narrow core waist
    (0.185, 0.115, 0.078, 0.115, 0.185),  # Shell 6: exposes thin hourglass pencil spindle (Ø~0.35 m)
]


def make_trunk_stump_base() -> MeshBuilder:
    """Lower stump base (0.00..1.30 m) with 8 dark-bark buttress roots cleanly below chop zone."""
    m = MeshBuilder("TrunkStumpBase")
    trunk_h = 8.00
    ys = [0.0, 0.35, 0.70, 1.02, RADIAL_Y_BOT]

    rings: List[List[Vec3]] = []
    for idx, y in enumerate(ys):
        if idx == 0:
            ring = make_trunk_ring(
                y=0.0,
                diameter=DIAM_BASE_BOTTOM,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
            )
        else:
            ring = _canonical_split_ring(y, trunk_h)
        rings.append(ring)

    per_seg: List[List[ColorRGB]] = []
    for b in range(len(rings) - 1):
        moss_mask = [(b <= 1 and (j % 4 == 1 or j % 6 == 3)) for j in range(TRUNK_SEGMENTS)]
        per_seg.append(bark_rib_band_colors(TRUNK_SEGMENTS, b, moss_mask=moss_mask))

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=per_seg,
    )

    # Ringed wood top surface at Y = RADIAL_Y_BOT (revealed as outer sectors are carved away!)
    add_ringed_cap(
        m,
        outer_ring=rings[-1],
        center=(0.0, RADIAL_Y_BOT, 0.0),
        is_end=True,
        ring_specs=make_growth_ring_specs(5, has_bark_rim=True),
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, 1.0, 0.0),
        wobble_amp=0.022,
        wobble_seed=3.1,
        height_jitter=0.0,
    )

    # 8 colossal buttress roots staying 100% dark bark below RADIAL_Y_BOT (zero peeled roots!)
    for k in range(8):
        base_ang = (2.0 * math.pi * k) / 8.0
        ang = base_ang + 0.09 * _hash(k, 3.7)
        reach = 2.50 + 0.06 * _hash(k, 1.9)
        attach_h = 1.18 + 0.10 * (0.5 + 0.5 * _hash(k, 8.2))
        width_b = 0.84 + 0.16 * (0.5 + 0.5 * _hash(k, 5.4))
        _add_chopped_buttress_root(
            m,
            angle=ang,
            trunk_radius=DIAM_BASE_BOTTOM * 0.5,
            reach=reach,
            attach_height=attach_h,
            width_base=width_b,
            height_mid=0.58,
            cut_y_ceil=RADIAL_Y_BOT - 0.08,
            stations=9,
            segments=8,
            seed=k * 1.7 + 0.5,
            with_side_toe=True,
        )

        crevice_ang = base_ang + math.pi / 8.0
        r_moss = DIAM_BASE_BOTTOM * 0.5 + 0.35 + 0.15 * abs(_hash(k, 11.3))
        mx = r_moss * math.cos(crevice_ang)
        mz = r_moss * math.sin(crevice_ang)
        add_moss_cushion(
            m,
            center=(mx, 0.24, mz),
            radii=(0.55, 0.28, 0.42),
            yaw=crevice_ang,
            segments=8,
            rings_lat=2,
            seed=k * 2.3,
            clamp_min_y=0.0,
        )

    m.ground_to_zero(center_xz=False)
    return m


def make_trunk_upper_tall() -> MeshBuilder:
    """Upper base trunk (2.20..8.00 m, local Y = 0.00..5.80 m) docking onto chop ring & trunk_mid."""
    m = MeshBuilder("TrunkUpperTall")
    trunk_h = 8.00
    n_bands = 6
    rings: List[List[Vec3]] = []

    for i in range(n_bands + 1):
        t = i / n_bands
        y_world = _lerp(RADIAL_Y_TOP, trunk_h, t)
        if i == n_bands:
            ring_w = make_trunk_ring(
                y=trunk_h,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_w = _canonical_split_ring(y_world, trunk_h)
        rings.append([(x, y - RADIAL_Y_TOP, z) for (x, y, z) in ring_w])

    per_seg = [bark_rib_band_colors(TRUNK_SEGMENTS, 3 + b) for b in range(n_bands)]

    m.add_loft_rings(
        rings,
        [TREE_PALETTE["bark_dark"]],
        cap_start=False,
        cap_end=True,
        cap_end_color=TREE_PALETTE["wood_cut"],
        per_segment_colors=per_seg,
    )

    # Ringed wood underside at local Y = 0.0 (world Y = 2.20 m)
    add_ringed_cap(
        m,
        outer_ring=rings[0],
        center=(0.0, 0.0, 0.0),
        is_end=False,
        ring_specs=make_growth_ring_specs(5, has_bark_rim=True),
        center_color=TREE_PALETTE["wood_pith"],
        axis_normal=(0.0, -1.0, 0.0),
        wobble_amp=0.022,
        wobble_seed=3.1,
        height_jitter=0.0,
    )

    # Upper moss cushions cleanly above RADIAL_Y_TOP
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.4
        ym_world = 2.85 + 1.3 * (k % 3) * 0.5
        t_m = ym_world / trunk_h
        r_at = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t_m ** 0.85) * 0.49
        add_moss_cushion(
            m,
            center=(r_at * math.cos(ang), ym_world - RADIAL_Y_TOP, r_at * math.sin(ang)),
            radii=(0.45, 0.38, 0.24),
            yaw=ang + math.pi * 0.5,
            segments=8,
            rings_lat=2,
            seed=20.0 + k * 3.1,
            clamp_min_y=0.10,
        )

    m.ground_to_zero(center_xz=False)
    return m


def build_radial_chop_ring() -> List[Tuple[str, MeshBuilder, Vec3]]:
    """Build 145 watertight multi-node parts for organic 360° The Forest-style circular chopping:
      - 1 thin hourglass central pencil core: `trunk_spindle` (Y = 1.30..2.20 m, waist Ø~0.35 m)
      - 144 sculpted V-notched jagged-wood chunks: `sec_{00..23}_{0..5}` (24 sectors × 6 depth layers)
    Outer bark (layer 0) stays 100% flush with stump & upper trunk (0.0000 m seam); inner shells
    (layers 1..5) have 5-ring sculpted V-gouge facets + subtle organic splinter ridge jitter so every
    carved hole looks like real axe-split timber rather than a flat rectangular cutout!
    """
    trunk_h = 8.00
    ys = [
        RADIAL_Y_BOT,
        _lerp(RADIAL_Y_BOT, RADIAL_Y_MID, 0.52),
        RADIAL_Y_MID,
        _lerp(RADIAL_Y_MID, RADIAL_Y_TOP, 0.48),
        RADIAL_Y_TOP,
    ]
    bark_rings = [_canonical_split_ring(y, trunk_h) for y in ys]
    bark_cols_lo = bark_rib_band_colors(TRUNK_SEGMENTS, 1)
    bark_cols_hi = bark_rib_band_colors(TRUNK_SEGMENTS, 2)

    parts: List[Tuple[str, MeshBuilder, Vec3]] = []

    # 1) Central thin wooden hourglass spindle ("шпилька") connecting stump to upper trunk
    spindle = MeshBuilder("trunk_spindle")
    sp_fracs = [0.180, 0.112, 0.075, 0.112, 0.180]
    sp_rings: List[List[Vec3]] = []
    for lvl_i, (sy, sf) in enumerate(zip(ys, sp_fracs)):
        ref_r = _canonical_split_ring(sy, trunk_h)
        ring: List[Vec3] = []
        for j in range(TRUNK_SEGMENTS):
            bx, _, bz = ref_r[j]
            jag = 1.0 + (0.09 if lvl_i == 2 else 0.04) * _hash(j * 3.1 + lvl_i * 5.7, 4.2)
            ring.append((bx * sf * jag, sy, bz * sf * jag))
        sp_rings.append(ring)

    sp_cols: List[List[ColorRGB]] = []
    for b in range(len(sp_rings) - 1):
        row: List[ColorRGB] = []
        for j in range(TRUNK_SEGMENTS):
            if (j + b) % 4 == 0:
                row.append(TREE_PALETTE["wood_ring"])
            elif (j + b) % 2 == 0:
                row.append(TREE_PALETTE["wood_cut"])
            else:
                row.append(TREE_PALETTE["wood_splinter"])
        sp_cols.append(row)

    spindle.add_loft_rings(
        sp_rings,
        [TREE_PALETTE["wood_cut"]],
        cap_start=True,
        cap_end=True,
        cap_start_color=TREE_PALETTE["wood_pith"],
        cap_end_color=TREE_PALETTE["wood_pith"],
        per_segment_colors=sp_cols,
    )
    parts.append(("trunk_spindle", spindle, (0.0, RADIAL_Y_MID, 0.0)))

    # 2) 24 sectors (15° each) × 6 concentric progressive V-wedge shells = 144 chunks
    def sample_shell_pt(lvl_i: int, j_idx: int, frac: float, shell_idx: int, is_mid_col: bool) -> Vec3:
        """Compute organic sculpted vertex on radial shell (strictly shared across adjacent chunks!)."""
        j0 = j_idx % TRUNK_SEGMENTS
        if not is_mid_col:
            bx, by, bz = bark_rings[lvl_i][j0]
        else:
            j1 = (j0 + 1) % TRUNK_SEGMENTS
            p0 = bark_rings[lvl_i][j0]
            p1 = bark_rings[lvl_i][j1]
            bx = 0.5 * (p0[0] + p1[0])
            by = 0.5 * (p0[1] + p1[1])
            bz = 0.5 * (p0[2] + p1[2])

        # Outer bark (shell 0) & top/bottom docking caps stay 100% exact -> 0.0000 m seam!
        if shell_idx == 0 or lvl_i in (0, 4):
            return (bx * frac, by, bz * frac)

        # Organic wavy height & radial axe-split relief on V-cut lips (lvl 1, 3) and valley (lvl 2)
        seed_col = j0 * 2 + (1 if is_mid_col else 0)
        h_r = _hash(seed_col * 7.3 + shell_idx * 13.7 + lvl_i * 5.1, 2.9)
        h_y = _hash(seed_col * 11.1 + shell_idx * 6.3 + lvl_i * 3.7, 8.4)
        # Keep bark skirt lips (shell 1 at lvl 1/3) close to bark radius so no gap appears,
        # while giving the V-valley (lvl 2) a crisp tapered deeper bite in the middle of each sector!
        if shell_idx == 1 and lvl_i in (1, 3):
            y_lip = (0.045 * h_y) + (0.025 if (is_mid_col and lvl_i == 3) else (-0.025 if (is_mid_col and lvl_i == 1) else 0.0))
            return (bx * frac, by + y_lip, bz * frac)

        r_jag = 1.0 + (0.036 if lvl_i == 2 else 0.020) * h_r - (0.032 if (is_mid_col and lvl_i == 2) else 0.0)
        y_off = (0.042 if lvl_i == 2 else 0.035) * h_y
        return (bx * frac * r_jag, by + y_off, bz * frac * r_jag)

    for s in range(RADIAL_SECTORS):
        j0 = s
        j1 = (s + 1) % TRUNK_SEGMENTS
        for layer in range(RADIAL_LAYERS):
            f_out5 = _RADIAL_BOUNDS[layer]
            f_in5 = _RADIAL_BOUNDS[layer + 1]
            node_name = f"sec_{s:02d}_{layer}"
            cm = MeshBuilder(node_name)

            # 5 vertical rings × 3 azimuth columns (left j0, mid-splinter, right j1)
            O = [
                [
                    sample_shell_pt(l, j0, f_out5[l], layer, False),
                    sample_shell_pt(l, j0, f_out5[l], layer, True),
                    sample_shell_pt(l, j1, f_out5[l], layer, False),
                ]
                for l in range(5)
            ]
            I = [
                [
                    sample_shell_pt(l, j0, f_in5[l], layer + 1, False),
                    sample_shell_pt(l, j0, f_in5[l], layer + 1, True),
                    sample_shell_pt(l, j1, f_in5[l], layer + 1, False),
                ]
                for l in range(5)
            ]

            wood_pal = [
                TREE_PALETTE["wood_splinter"],
                TREE_PALETTE["wood_cut"],
                TREE_PALETTE["wood_cut_alt"],
                TREE_PALETTE["wood_ring"],
            ]
            wood_side = TREE_PALETTE["wood_cut_alt"] if layer < 3 else TREE_PALETTE["wood_ring"]
            wood_cap = TREE_PALETTE["wood_cut"] if layer % 2 == 0 else TREE_PALETTE["wood_cut_alt"]

            # Outer face:
            # - layer 0: 100% dark ribbed bark
            # - layer 1: bands 0 & 3 stay DARK BARK (unbroken trunk above & below!) while bands 1 & 2
            #   form a clean, unmistakable golden V-shaped axe notch right in the center!
            # - layer 2: bands 0 & 3 keep thin shaded bark collar at extreme edge, bands 1 & 2 bright V-wood
            # - layers 3..5: full multi-ring sculpted V-cut sapwood -> warm amber heartwood
            for l in range(4):
                for c_idx in range(2):
                    if layer == 0:
                        col = bark_cols_lo[j0] if l < 2 else bark_cols_hi[j0]
                    elif layer == 1 and l in (0, 3):
                        col = bark_cols_lo[j0] if l == 0 else bark_cols_hi[j0]
                    elif layer == 2 and l in (0, 3):
                        col = TREE_PALETTE["bark_deep"] if c_idx == 0 else bark_cols_lo[j0]
                    else:
                        # Keep BOTH angled V-slopes clearly readable as warm freshly split wood
                        # (upper slope faces slightly downward, so give it bright sapwood!)
                        if l == 1:
                            col = TREE_PALETTE["wood_cut"] if (s + c_idx) % 2 == 0 else TREE_PALETTE["wood_cut_alt"]
                        elif l == 2:
                            col = TREE_PALETTE["wood_cut"] if (s + c_idx) % 2 == 1 else TREE_PALETTE["wood_splinter"]
                        else:
                            tone = (layer // 2 + (s + c_idx) % 2) % len(wood_pal)
                            col = wood_pal[tone]
                    cm.add_quad(O[l][c_idx], O[l][c_idx + 1], O[l + 1][c_idx + 1], O[l + 1][c_idx], col)

            # Inner face (facing toward trunk center)
            for l in range(4):
                for c_idx in range(2):
                    cm.add_quad(I[l][c_idx + 1], I[l][c_idx], I[l + 1][c_idx], I[l + 1][c_idx + 1], TREE_PALETTE["wood_pith"])

            # Left & Right radial side walls (4 vertical bands)
            for l in range(4):
                if layer <= 1 and l in (0, 3):
                    side_col = bark_cols_lo[j0]
                else:
                    side_col = TREE_PALETTE["wood_splinter"] if (l in (1, 2) and layer < 3) else wood_side
                cm.add_quad(I[l][0], O[l][0], O[l + 1][0], I[l + 1][0], side_col)
                cm.add_quad(O[l][2], I[l][2], I[l + 1][2], O[l + 1][2], side_col)

            # Top cap (l = 4, +Y) and Bottom cap (l = 0, -Y), split across the 2 columns cleanly
            for c_idx in range(2):
                cap_col = TREE_PALETTE["bark_dark"] if layer <= 1 else wood_cap
                cm.add_quad(I[4][c_idx], O[4][c_idx], O[4][c_idx + 1], I[4][c_idx + 1], cap_col)
                cm.add_quad(O[0][c_idx], I[0][c_idx], I[0][c_idx + 1], O[0][c_idx + 1], cap_col)

            bmin, bmax = cm.bounds()
            piv = (
                0.5 * (bmin[0] + bmax[0]),
                0.5 * (bmin[1] + bmax[1]),
                0.5 * (bmin[2] + bmax[2]),
            )
            parts.append((node_name, cm, piv))

    return parts


def build_and_save_radial_chop_ring(out_path: Path) -> Tuple[List[Tuple[str, MeshBuilder, Vec3]], int]:
    """Export 145-node trunk_chop_ring.glb for fine 360° directional chopping."""
    parts = build_radial_chop_ring()
    glb_bytes = export_multi_node_glb("TrunkChopRing", parts)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return parts, len(glb_bytes)


# ---------------------------------------------------------------------------
# Registry, Extended Validation & CLI
# ---------------------------------------------------------------------------

STATIC_DESTRUCTION_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = {
    "debris_chips": make_debris_chips,
    "chip_debris": make_chip_debris,
    "log_piece_short": make_log_piece_short,
    "fall_debris": make_fall_debris,
    "trunk_lower": make_trunk_lower,
    "trunk_upper": make_trunk_upper,
    "trunk_stump_base": make_trunk_stump_base,
    "trunk_upper_tall": make_trunk_upper_tall,
    "trunk_base_socket": make_trunk_base_socket,
    "trunk_wedge_plug": make_trunk_wedge_plug,
}

TRI_LIMITS: Dict[str, Tuple[int, int]] = {
    "trunk_base_cut": (2000, 3200),
    "trunk_base_socket": (1800, 3200),
    "trunk_wedge_plug": (80, 600),
    "trunk_lower": (1200, 2600),
    "trunk_upper": (400, 1400),
    "trunk_stump_base": (1200, 2600),
    "trunk_upper_tall": (400, 1400),
    "debris_chips": (450, 750),
    "chip_debris": (20, 80),
    "log_piece_short": (380, 620),
    "fall_debris": (750, 1050),
}


def get_destruction_generators(num_cuts: int = DEFAULT_CUTS) -> Dict[str, Callable[[], MeshBuilder]]:
    """Build generator registry containing `num_cuts` parametric notch stages + static debris."""
    gens: Dict[str, Callable[[], MeshBuilder]] = {}
    width_digits = max(2, len(str(num_cuts)))
    for idx in range(1, num_cuts + 1):
        params = compute_cut_stage_params(idx, num_cuts)
        name = f"trunk_base_cut{idx:0{width_digits}d}"

        def _make_stage(p: Dict[str, float] = params, stage_num: int = idx) -> MeshBuilder:
            return build_trunk_base_cut(
                p["depth"],
                (p["width"], p["height"]),
                p["tooth"],
                mesh_name=f"TrunkBaseCut{stage_num:0{width_digits}d}",
                seed=11.3 + stage_num * 3.7,
            )

        gens[name] = _make_stage

    gens.update(STATIC_DESTRUCTION_GENERATORS)
    return gens


DESTRUCTION_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = get_destruction_generators(DEFAULT_CUTS)


def validate_destruction_mesh(name: str, m: MeshBuilder) -> Dict[str, float | int | bool]:
    rep = validate_mesh(name, m)
    limit_key = "trunk_base_cut" if name.startswith("trunk_base_cut") else name
    lo, hi = TRI_LIMITS.get(limit_key, (200, 3200))
    rep["ok"] = (
        rep["signed_vol"] > 0.0
        and rep["zero_area_tris"] == 0
        and rep["bad_normal_tris"] == 0
        and rep["boundary_edges"] == 0
        and abs(rep["min_y"]) < 1e-5
        and lo <= rep["tris"] <= hi
    )
    return rep


def build_and_save(
    model_type: str,
    out_path: Path,
    generators: Dict[str, Callable[[], MeshBuilder]] | None = None,
) -> Tuple[MeshBuilder, int]:
    reg = generators if generators is not None else DESTRUCTION_GENERATORS
    mesh = reg[model_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, len(glb_bytes)


def build_and_save_vplug_combined(out_path: Path) -> Tuple[MeshBuilder, MeshBuilder, int]:
    """Export combined 2-node trunk_base_vplug.glb (trunk_socket + trunk_plug pre-aligned)."""
    ms, mp = build_vplug_pair()
    glb_bytes = export_multi_node_glb(
        "TrunkBaseVPlug",
        [
            ("trunk_socket", ms, (0.0, 0.0, 0.0)),
            ("trunk_plug", mp, (0.0, VPLUG_Y_APEX, 0.0)),
        ],
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return ms, mp, len(glb_bytes)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate parametric trunk notch stages and tree destruction .glb models (Batch A2)."
    )
    parser.add_argument(
        "--cuts",
        type=int,
        default=DEFAULT_CUTS,
        help=f"Number of progressive trunk notch stages to generate (default: {DEFAULT_CUTS}).",
    )
    parser.add_argument(
        "--cuts-only",
        action="store_true",
        help="Generate only the trunk_base_cutNN stages (skip debris models).",
    )
    parser.add_argument(
        "--type",
        help="Single destruction model type to generate (e.g. trunk_base_cut01 or debris_chips).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all N cut stages and 3 debris models into props/destruction/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for generated models (default: props/destruction/ next to tools/).",
    )
    args = parser.parse_args(argv)

    if args.cuts < 1:
        parser.error("--cuts must be >= 1")

    generators = get_destruction_generators(args.cuts)
    if args.type and args.type not in generators:
        parser.error(f"Unknown --type {args.type!r}. Available: {', '.join(generators.keys())}")

    if not args.all and not args.type and not args.cuts_only:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props" / "destruction"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    if args.type:
        targets = [args.type]
    elif args.cuts_only:
        targets = [k for k in generators.keys() if k.startswith("trunk_base_cut")]
    else:
        targets = list(generators.keys())

    built: Dict[str, MeshBuilder] = {}
    sizes: Dict[str, int] = {}
    stage_meta: Dict[str, Dict[str, float]] = {}
    width_digits = max(2, len(str(args.cuts)))
    for idx in range(1, args.cuts + 1):
        stage_meta[f"trunk_base_cut{idx:0{width_digits}d}"] = compute_cut_stage_params(idx, args.cuts)

    all_ok = True

    print(
        f"{'Модель':<18} {'Треуг.':>6} {'Глуб.':>6} {'Объём':>7} "
        f"{'Размер':>8} {'minY':>7} {'Дыр':>4} {'Выв.':>4} {'Выр.':>4} {'OK':>3}"
    )
    print("-" * 79)

    for name in targets:
        out_file = args.out if (args.type and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, size_b = build_and_save(name, out_file, generators=generators)
        built[name] = mesh
        sizes[name] = size_b
        report = validate_destruction_mesh(name, mesh)
        ok_flag = "OK" if report["ok"] else "FAIL"
        if not report["ok"]:
            all_ok = False
        depth_str = f"{stage_meta[name]['depth']:>5.2f}м" if name in stage_meta else "   —  "
        print(
            f"{name:<18} {report['tris']:>6} {depth_str:>6} {report['signed_vol']:>7.2f} "
            f"{size_b / 1024.0:>6.1f}KB {report['min_y']:>7.4f} "
            f"{report['boundary_edges']:>4} {report['bad_normal_tris']:>4} "
            f"{report['zero_area_tris']:>4} {ok_flag:>3}"
        )

    # Verify seamless swap parity with trunk_base & exact docking with trunk_mid
    cut_names = [n for n in targets if n.startswith("trunk_base_cut") and n in built]
    if cut_names:
        ref_base = make_trunk_base()
        ref_mid = make_trunk_mid()
        ref_bmin, ref_bmax = ref_base.bounds()
        print("\nSeamless swap & docking check vs trunk_base / trunk_mid:")

        def ring_at_y(mesh: MeshBuilder, y_target: float) -> List[Vec3]:
            seen = {}
            for x, y, z in mesh.positions:
                if abs(y - y_target) < 1e-4 and math.hypot(x, z) > 0.5:
                    seen[(round(x, 5), round(y, 5), round(z, 5))] = (x, y, z)
            return sorted(seen.values(), key=lambda p: math.atan2(p[2], p[0]))

        r_mid_bot = ring_at_y(ref_mid, 0.0)
        z_front_ref, z_back_ref, _ = get_trunk_cut_span(1.23)

        for cname in cut_names:
            cm = built[cname]
            bmin, bmax = cm.bounds()
            bound_err = max(
                max(abs(bmin[a] - ref_bmin[a]) for a in range(3)),
                max(abs(bmax[a] - ref_bmax[a]) for a in range(3)),
            )
            r_cur_top = ring_at_y(cm, 8.0)
            top_err = (
                max(math.hypot(a[0] - b[0], a[2] - b[2]) for a, b in zip(r_mid_bot, r_cur_top))
                if len(r_mid_bot) == len(r_cur_top) == TRUNK_SEGMENTS
                else 999.0
            )
            # Measure actual apex center z near (x ≈ 0, y ≈ 1.23)
            center_zs = [
                z for (x, y, z) in cm.positions
                if abs(x) < 0.25 and 1.10 <= y <= 1.35 and z > z_back_ref + 0.05
            ]
            z_min_cut = min(center_zs) if center_zs else z_front_ref
            hinge_m = z_min_cut - z_back_ref
            print(
                f"  {cname:<18} bounds_err={bound_err:.6f} m  "
                f"mid_dock_err={top_err:.6f} m  hinge={hinge_m:.3f} m"
            )
            if bound_err >= 0.001 or top_err > 1e-5:
                all_ok = False

    # Export combined 2-node trunk_base_vplug.glb and verify V-plug + split-trunk geometry
    if args.all or (args.type in ("trunk_base_socket", "trunk_wedge_plug")):
        ms, mp, vplug_kb = build_and_save_vplug_combined(out_dir / "trunk_base_vplug.glb")
        vplug_ok, min_clr = verify_vplug_no_poke_through(ms, mp)
        rep_s = validate_mesh("trunk_socket", ms)
        rep_p = validate_mesh("trunk_plug", mp)
        print(
            f"\nV-plug combined check (trunk_base_vplug.glb, {vplug_kb / 1024.0:.1f} KB): "
            f"socket_vol={rep_s['signed_vol']:.2f} plug_vol={rep_p['signed_vol']:.2f} "
            f"plug_open_edges={rep_p['boundary_edges']} min_bark_clearance={min_clr:.3f} m "
            f"-> {'OK' if vplug_ok and rep_p['boundary_edges'] == 0 else 'FAIL'}"
        )
        if not vplug_ok or rep_p["boundary_edges"] != 0 or rep_p["signed_vol"] <= 0.0:
            all_ok = False

    if "trunk_lower" in built and "trunk_upper" in built:
        def _outer_ring_match(mesh: MeshBuilder, y_target: float, ref_ring: List[Vec3]) -> float:
            verts_y = [
                (x, z) for (x, y, z) in mesh.positions
                if abs(y - y_target) < 1e-4
            ]
            if not verts_y:
                return 999.0
            max_err = 0.0
            for rx, _, rz in ref_ring:
                best = min(math.hypot(vx - rx, vz - rz) for (vx, vz) in verts_y)
                if best > max_err:
                    max_err = best
            return max_err

        ref_split = _canonical_split_ring(SPLIT_Y, 8.0)
        split_err_low = _outer_ring_match(built["trunk_lower"], SPLIT_Y, ref_split)
        split_err_up = _outer_ring_match(built["trunk_upper"], 0.0, ref_split)
        split_err = max(split_err_low, split_err_up)

        ref_top = make_trunk_ring(
            y=8.0,
            diameter=DIAM_BASE_TOP,
            segments=TRUNK_SEGMENTS,
            rib_depth=TRUNK_RIB_DEPTH,
            twist_rad=0.0,
            wobble_amp=0.0,
        )
        mid_err = max(
            _outer_ring_match(built["trunk_upper"], 8.0 - SPLIT_Y, ref_top),
            _outer_ring_match(make_trunk_mid(), 0.0, ref_top),
        )
        print(
            f"Split trunk docking check: lower<->upper_err={split_err:.6f} m, "
            f"upper<->mid_err={mid_err:.6f} m -> {'OK' if split_err < 1e-5 and mid_err < 1e-5 else 'FAIL'}"
        )
        if split_err >= 1e-5 or mid_err >= 1e-5:
            all_ok = False

    # Export and strictly validate 49-node 360° The Forest radial chop ring + docking
    if args.all or args.type in ("trunk_stump_base", "trunk_upper_tall"):
        ring_parts, ring_bytes = build_and_save_radial_chop_ring(out_dir / "trunk_chop_ring.glb")
        bad_parts = []
        total_tris = 0
        for pname, pm, _ in ring_parts:
            r = validate_mesh(pname, pm)
            total_tris += int(r["tris"])
            if r["boundary_edges"] != 0 or r["signed_vol"] <= 0.0 or r["bad_normal_tris"] != 0 or r["zero_area_tris"] != 0:
                bad_parts.append((pname, r))
        ring_ok = (len(ring_parts) == 1 + RADIAL_SECTORS * RADIAL_LAYERS) and (len(bad_parts) == 0)
        print(
            f"Radial 360° chop ring (trunk_chop_ring.glb, {ring_bytes / 1024.0:.1f} KB): "
            f"nodes={len(ring_parts)} tris={total_tris} bad_nodes={len(bad_parts)} -> {'OK' if ring_ok else 'FAIL'}"
        )
        if not ring_ok:
            for bp_name, bp_r in bad_parts[:5]:
                print(f"  [!] Bad radial node {bp_name}: {bp_r}")
            all_ok = False

        if "trunk_stump_base" in built and "trunk_upper_tall" in built:
            def _ring_match(mesh: MeshBuilder, y_t: float, ref_r: List[Vec3]) -> float:
                vy = [(x, z) for (x, y, z) in mesh.positions if abs(y - y_t) < 1e-4]
                if not vy:
                    return 999.0
                return max(min(math.hypot(vx - rx, vz - rz) for (vx, vz) in vy) for rx, _, rz in ref_r)

            e_bot = _ring_match(built["trunk_stump_base"], RADIAL_Y_BOT, _canonical_split_ring(RADIAL_Y_BOT, 8.0))
            e_top = _ring_match(built["trunk_upper_tall"], 0.0, _canonical_split_ring(RADIAL_Y_TOP, 8.0))
            ref_8 = make_trunk_ring(y=8.0, diameter=DIAM_BASE_TOP, segments=TRUNK_SEGMENTS, rib_depth=TRUNK_RIB_DEPTH, twist_rad=0.0, wobble_amp=0.0)
            e_mid = _ring_match(built["trunk_upper_tall"], 8.0 - RADIAL_Y_TOP, ref_8)
            dock_ok = max(e_bot, e_top, e_mid) < 1e-5
            print(
                f"Radial trunk docking check: stump_bot={e_bot:.6f} m, upper_bot={e_top:.6f} m, "
                f"upper_mid={e_mid:.6f} m -> {'OK' if dock_ok else 'FAIL'}"
            )
            if not dock_ok:
                all_ok = False

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
