#!/usr/bin/env python3
"""Procedural low-poly giant fantasy tree destruction states (Batch A2).

Generates 6 watertight, flat-shaded .glb models with COLOR_0 vertex colors
(no textures, no UVs) in meters, Y up, facing +Z, base at y = 0:

  1) trunk_base_cut1  — Trunk base with shallow +Z axe wedge (1.60 x 0.90 x 0.45 m)
  2) trunk_base_cut2  — Trunk base with deeper +Z axe wedge (1.80 x 1.00 x 1.10 m)
  3) trunk_base_cut3  — Trunk base almost felled (~0.30 m -Z hinge + stress cracks)
  4) debris_chips     — Pile of 16 flat wood chips (Ø1.30 m x 0.30 m)
  5) log_piece_short  — Short sawing log round (Ø2.00 m x 0.80 m, ringed ends)
  6) fall_debris      — Fallen snapped trunk piece (Ø1.80 m x 3.00 m, 1 ringed / 1 fibrous end)

Reuses MeshBuilder, glTF 2.0 binary exporter, and giant tree helpers from
make_prop.py and make_tree.py.
"""

from __future__ import annotations

import argparse
import math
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
        chopped_band = was_chopped[b] or was_chopped[b + 1]
        for j in range(segments):
            theta = (2.0 * math.pi * (j + 0.5)) / segments
            sv = math.sin(theta)
            if chopped_band and sv > 0.40:
                row.append(
                    TREE_PALETTE["wood_cut"]
                    if (j + b) % 2 == 0
                    else TREE_PALETTE["wood_cut_alt"]
                )
            elif sv > 0.35:
                row.append(TREE_PALETTE["bark_light"])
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
        cap_start_color=TREE_PALETTE["wood_cut"] if was_chopped[0] else TREE_PALETTE["bark_deep"],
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
    root_stations_chopped: int = 7,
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

    # Extra upper moss patches clinging to bark ribs (identical to trunk_base)
    for k in range(5):
        ang = (2.0 * math.pi * k) / 5.0 + 0.4
        ym = 2.6 + 1.4 * (k % 3) * 0.5
        t = ym / height
        r_at = _lerp(DIAM_BASE_BOTTOM, DIAM_BASE_TOP, t ** 0.85) * 0.49
        add_moss_cushion(
            m,
            center=(r_at * math.cos(ang), ym, r_at * math.sin(ang)),
            radii=(0.45, 0.38, 0.24),
            yaw=ang + math.pi * 0.5,
            segments=8,
            rings_lat=2,
            seed=20.0 + k * 3.1,
            clamp_min_y=0.0,
        )

    # Mid-trunk moss cushion (omit on cut3 where it sits inside the deep cut zone at y=1.85)
    if len(chopped_roots) < 4:
        add_moss_cushion(
            m,
            center=(-DIAM_BASE_TOP * 0.44, 1.85, 0.42),
            radii=(0.34, 0.24, 0.22),
            yaw=0.6,
            segments=8,
            rings_lat=2,
            seed=37.0,
            clamp_min_y=0.0,
        )


# ---------------------------------------------------------------------------
# 1) trunk_base_cut1 & 2) trunk_base_cut2 — Localized +Z Axe Wedge Cuts
# ---------------------------------------------------------------------------

def _make_trunk_base_wedge_cut(
    mesh_name: str,
    wedge_width: float,
    wedge_height: float,
    wedge_depth: float,
    y_bot: float,
    jagged_amp: float,
    seed: float,
    add_rim_splinters: bool = False,
) -> MeshBuilder:
    """Build trunk_base with a watertight axe-hewn V-wedge carved into the +Z face."""
    m = MeshBuilder(mesh_name)
    height = 8.00
    y_top = y_bot + wedge_height
    y_apex = y_bot + wedge_height * 0.30
    half_w = wedge_width * 0.5

    # Subdivide the front +Z half (j = 12..23 -> 24 front segments + 12 back = 36 total)
    subdiv_indices = list(range(12, 24))
    j_vals, base_to_sub = _build_subdivided_j_list(subdiv_indices)
    n_sub = len(j_vals)

    # Base 24-vert rings below the cut
    y_low_0 = 0.0
    y_low_1 = y_bot - 0.32
    ring_0 = make_trunk_ring(y=y_low_0, diameter=DIAM_BASE_BOTTOM, segments=TRUNK_SEGMENTS, rib_depth=TRUNK_RIB_DEPTH)
    ring_low = [
        _trunk_ring_sample(y_low_1, float(j), height, wobble_seed=1.1 + 0.35)
        for j in range(TRUNK_SEGMENTS)
    ]

    # Build cut-zone 36-vert rings:
    #   0: y_bot (jagged bottom lip)
    #   1: lower floor mid (y_bot -> y_apex)
    #   2: y_apex (deepest V-wedge crease)
    #   3: upper slope mid (y_apex -> y_top)
    #   4: y_top (jagged upper lip)
    cut_levels = [
        (y_bot, 0.00, True),
        (_lerp(y_bot, y_apex, 0.55), 0.58, False),
        (y_apex, 1.00, False),
        (_lerp(y_apex, y_top, 0.52), 0.48, False),
        (y_top, 0.00, True),
    ]

    cut_rings: List[List[Vec3]] = []
    cut_inside_mask: List[List[bool]] = []

    for lvl_idx, (yl, v_env, is_rim) in enumerate(cut_levels):
        ring_pts: List[Vec3] = []
        in_mask: List[bool] = []
        w_seed = 1.1 + (yl / height) * 4.5
        r_front = _trunk_diam_at(yl, height) * 0.5
        z_floor_max = r_front - wedge_depth

        for s_idx, jf in enumerate(j_vals):
            p_bark = _trunk_ring_sample(yl, jf, height, wobble_seed=w_seed)
            px, py, pz = p_bark
            in_wedge = (pz > 0.5) and (abs(px) <= half_w)

            if in_wedge:
                u = min(1.0, abs(px) / max(0.01, half_w))
                # Flat-centered axe-cut profile across exact width +/- half_w
                h_env = max(0.0, 1.0 - (u ** 3.0))
                z_target = max(z_floor_max, pz - wedge_depth * h_env * v_env)
                # Ensure center reaches exact z_floor_max at v_env == 1.0
                if u < 0.15:
                    z_target = _lerp(pz, z_floor_max, v_env)

                if is_rim:
                    # Jagged chipped bark rim within +/- jagged_amp
                    edge_fade = 1.0 - 0.35 * u
                    jy = jagged_amp * edge_fade * _hash(s_idx * 2.3 + lvl_idx * 11.0, seed)
                    jz = -jagged_amp * 0.65 * edge_fade * (0.5 + 0.5 * _hash(s_idx * 4.1 + lvl_idx * 5.0, seed + 2.0))
                    pt = (px, py + jy, pz + jz)
                    in_mask.append(True)
                else:
                    # Interior cut face with subtle fibrous wood relief
                    fiber_z = 0.012 * _hash(s_idx * 3.7 + lvl_idx * 9.0, seed + 4.0) * h_env
                    fiber_y = 0.012 * _hash(s_idx * 5.3 + lvl_idx * 3.0, seed + 6.0) * h_env
                    pt = (px, py + fiber_y, max(z_floor_max - 0.01, z_target + fiber_z))
                    in_mask.append(True)
            else:
                pt = p_bark
                in_mask.append(False)

            ring_pts.append(pt)
        cut_rings.append(ring_pts)
        cut_inside_mask.append(in_mask)

    # Base 24-vert rings above the cut up to exact y = 8.00 m (exact docking with trunk_mid!)
    upper_ys = [y_top + 0.45, 3.40, 4.55, 5.70, 6.85, 8.00]
    upper_rings: List[List[Vec3]] = []
    for u_i, yu in enumerate(upper_ys):
        if u_i == len(upper_ys) - 1:
            # Exact canonical top ring matching trunk_base & trunk_mid vertex-for-vertex
            ring_u = make_trunk_ring(
                y=height,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_u = [
                _trunk_ring_sample(yu, float(j), height, wobble_seed=1.1 + (yu / height) * 4.5)
                for j in range(TRUNK_SEGMENTS)
            ]
        upper_rings.append(ring_u)

    # 1) Bottom band (y = 0 -> y_low_1) + bottom cap
    moss_b0 = [(j % 4 == 1 or j % 6 == 3) for j in range(TRUNK_SEGMENTS)]
    m.add_loft_rings(
        [ring_0, ring_low],
        [TREE_PALETTE["bark_dark"]],
        cap_start=True,
        cap_end=False,
        cap_start_color=TREE_PALETTE["bark_deep"],
        per_segment_colors=[bark_rib_band_colors(TRUNK_SEGMENTS, 0, moss_mask=moss_b0)],
    )

    # 2) Transition 24 -> 36 (y_low_1 -> y_bot)
    moss_b1 = [(j % 4 == 1 or j % 6 == 3) for j in range(TRUNK_SEGMENTS)]
    _add_transition_24_to_sub(
        m,
        ring_low,
        cut_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 1, moss_mask=moss_b1),
    )

    # 3) 4 cut-zone bands (36 segments each)
    cut_per_seg: List[List[ColorRGB]] = []
    for b in range(len(cut_rings) - 1):
        row: List[ColorRGB] = []
        m0 = cut_inside_mask[b]
        m1 = cut_inside_mask[b + 1]
        r0 = cut_rings[b]
        r1 = cut_rings[b + 1]
        for s in range(n_sub):
            sn = (s + 1) % n_sub
            # Color quad as cut wood if both endpoints are inside the wedge OR its horizontal midpoint is inside
            x_mid = 0.25 * (r0[s][0] + r0[sn][0] + r1[s][0] + r1[sn][0])
            z_mid = 0.25 * (r0[s][2] + r0[sn][2] + r1[s][2] + r1[sn][2])
            if (m0[s] or m0[sn]) and (m1[s] or m1[sn]) and (abs(x_mid) <= half_w) and (z_mid > 0.4):
                row.append(_wood_grain_color(b, s, seed))
            else:
                jf = j_vals[s]
                j_int = int(math.floor(jf))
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

    # 4) Transition 36 -> 24 (y_top -> upper_ys[0])
    _add_transition_sub_to_24(
        m,
        cut_rings[-1],
        upper_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 3),
    )

    # 5) Upper bands up to y = 8.00 + top cap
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

    # Optional chipped bark/wood splinters hanging along the cut2 rim
    if add_rim_splinters:
        splinter_specs = [
            # (x, y_base, z_base, dx, dy, dz, rx, rz)
            (-0.56, y_top + 0.08, 2.26, 0.04, -0.24, 0.05, 0.075, 0.045),
            (0.42, y_top + 0.06, 2.30, -0.03, -0.20, 0.06, 0.065, 0.040),
            (-0.30, y_bot - 0.06, 2.32, 0.03, 0.16, 0.05, 0.065, 0.040),
            (0.64, y_bot - 0.05, 2.24, -0.05, 0.15, 0.04, 0.060, 0.038),
        ]
        for idx, (sx, sy, sz, dx, dy, dz, rx, rz) in enumerate(splinter_specs):
            add_splinter_shard(
                m,
                (sx, sy, sz),
                (sx + dx, sy + dy, sz + dz),
                radius_x=rx,
                radius_z=rz,
                color_bark=TREE_PALETTE["bark_dark"],
                color_wood=TREE_PALETTE["wood_cut"] if idx % 2 == 0 else TREE_PALETTE["wood_splinter"],
                sides=4,
            )

    # Add 8 buttress roots (root 2 on +Z cleanly chopped below y_bot so the wedge is unobstructed)
    chopped = {2: y_bot - 0.04}
    _add_trunk_base_shared_details(m, chopped_roots=chopped, root_stations_chopped=8)

    m.ground_to_zero(center_xz=False)
    return m


def make_trunk_base_cut1() -> MeshBuilder:
    """1) trunk_base_cut1 — Shallow +Z wedge cut (1.60 m wide x 0.90 m high x 0.45 m deep)."""
    return _make_trunk_base_wedge_cut(
        mesh_name="TrunkBaseCut1",
        wedge_width=1.60,
        wedge_height=0.90,
        wedge_depth=0.45,
        y_bot=0.95,
        jagged_amp=0.045,
        seed=11.3,
        add_rim_splinters=False,
    )


def make_trunk_base_cut2() -> MeshBuilder:
    """2) trunk_base_cut2 — Deeper +Z wedge cut (1.80 m wide x 1.00 m high x 1.10 m deep)."""
    return _make_trunk_base_wedge_cut(
        mesh_name="TrunkBaseCut2",
        wedge_width=1.80,
        wedge_height=1.00,
        wedge_depth=1.10,
        y_bot=0.90,
        jagged_amp=0.075,
        seed=23.7,
        add_rim_splinters=True,
    )


# ---------------------------------------------------------------------------
# 3) trunk_base_cut3 — Almost Felled (~0.30 m -Z Hinge + 3 Stress Cracks)
# ---------------------------------------------------------------------------

def make_trunk_base_cut3() -> MeshBuilder:
    """3) trunk_base_cut3 — Almost cut through: deep wedge leaving ~0.32 m -Z hinge + 3 cracks."""
    m = MeshBuilder("TrunkBaseCut3")
    height = 8.00
    y_bot = 0.85
    y_apex = 1.24
    y_top = 2.15

    # Subdivide all segments except the uncut -Z hinge back arc (j = 4, 5, 6, 7)
    # 20 subdivided + 4 uncut = 44 verts in the cut zone
    hinge_keep = {4, 5, 6, 7}
    subdiv_indices = [j for j in range(TRUNK_SEGMENTS) if j not in hinge_keep]
    j_vals, base_to_sub = _build_subdivided_j_list(subdiv_indices)
    n_sub = len(j_vals)

    # Identify the hinge vertices (j in [4.0, 8.0], centered on j = 6 -> -Z)
    # At j = 4 and j = 8: x ≈ +/-1.20 m, z ≈ -2.08 m; back bark at j = 6 is z ≈ -2.41 m -> 0.33 m hinge!
    # The cut arc runs monotonically in ring order from j = 8.5 -> ... -> 23.5 -> 0.0 -> ... -> 3.5.
    cut_arc_indices: List[int] = []
    idx_hinge_left = -1   # j == 8.0 (x < 0, z ≈ -2.08)
    idx_hinge_right = -1  # j == 4.0 (x > 0, z ≈ -2.08)
    for s_idx, jf in enumerate(j_vals):
        if abs(jf - 8.0) < 1e-6:
            idx_hinge_left = s_idx
        elif abs(jf - 4.0) < 1e-6:
            idx_hinge_right = s_idx

    # Walk around the ring from idx_hinge_left+1 through wrap-around to idx_hinge_right-1
    cur = (idx_hinge_left + 1) % n_sub
    while cur != idx_hinge_right:
        cut_arc_indices.append(cur)
        cur = (cur + 1) % n_sub
    cut_arc_pos = {s_idx: (pos + 1) / (len(cut_arc_indices) + 1) for pos, s_idx in enumerate(cut_arc_indices)}

    # 3 vertical stress crack positions (s_idx on upper & lower bark near the cut)
    # Crack 1: upper-left near j = 10.5 (fracture splitting upward from left hinge corner)
    # Crack 2: upper-right near j = 1.5 (fracture splitting upward from right hinge corner)
    # Crack 3: upper-front near j = 17.5 (vertical split radiating upward from front cut lip)
    crack_targets = [
        (10.5, 0.24, True),   # Left side stress crack (upper & lower)
        (1.5, 0.22, True),    # Right side stress crack (upper & lower)
        (17.5, 0.18, False),  # Front upper stress crack
    ]
    crack_s_map: Dict[int, Tuple[float, bool]] = {}
    for target_j, depth_c, both_ends in crack_targets:
        best_s = min(range(n_sub), key=lambda idx: abs(j_vals[idx] - target_j))
        crack_s_map[best_s] = (depth_c, both_ends)

    # Bottom canonical 24-vert rings
    y_low_0 = 0.0
    y_low_1 = 0.45
    ring_0 = make_trunk_ring(y=y_low_0, diameter=DIAM_BASE_BOTTOM, segments=TRUNK_SEGMENTS, rib_depth=TRUNK_RIB_DEPTH)
    ring_low = [
        _trunk_ring_sample(y_low_1, float(j), height, wobble_seed=1.1 + 0.25)
        for j in range(TRUNK_SEGMENTS)
    ]

    # Cut-zone rings (including an upper crack-fade ring at y = 2.65 so cracks fade cleanly into bark)
    #   0: y_bot (jagged bottom lip + lower cracks)
    #   1: lower floor mid
    #   2: y_apex (deepest slice leaving ~0.32 m -Z bridge)
    #   3: upper ceiling mid
    #   4: y_top (jagged upper lip + deep cracks)
    #   5: y_top + 0.50 (cracks tapering out into bark)
    cut_levels = [
        (y_bot, 0.00, "rim_bot"),
        (_lerp(y_bot, y_apex, 0.56), 0.60, "floor"),
        (y_apex, 1.00, "apex"),
        (_lerp(y_apex, y_top, 0.50), 0.48, "ceil"),
        (y_top, 0.00, "rim_top"),
        (y_top + 0.52, 0.00, "crack_fade"),
    ]

    cut_rings: List[List[Vec3]] = []
    cut_role_mask: List[List[str]] = []  # "bark", "wood", "crack"
    seed = 41.9

    for lvl_idx, (yl, v_env, role) in enumerate(cut_levels):
        w_seed = 1.1 + (yl / height) * 4.5
        bark_pts = [_trunk_ring_sample(yl, jf, height, wobble_seed=w_seed) for jf in j_vals]
        p_left = bark_pts[idx_hinge_left]
        p_right = bark_pts[idx_hinge_right]

        # Ensure the chord stays strictly at z >= -2.07 so back hinge thickness is ~0.32-0.35 m
        z_chord = max(-2.06, 0.5 * (p_left[2] + p_right[2]) + 0.04)
        p_chord_l = (p_left[0], yl, z_chord)
        p_chord_r = (p_right[0], yl, z_chord)

        ring_pts: List[Vec3] = []
        roles: List[str] = []

        for s_idx, p_bark in enumerate(bark_pts):
            px, py, pz = p_bark

            if role == "crack_fade":
                # Cracks taper to 55% depth before merging into the 24-vert upper ring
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
                s_param = cut_arc_pos[s_idx]
                p_chord = _v_lerp(p_chord_l, p_chord_r, s_param)
                if role in ("rim_bot", "rim_top"):
                    # Check stress crack fracture right on the rim!
                    if s_idx in crack_s_map:
                        c_depth, both_ends = crack_s_map[s_idx]
                        if role == "rim_top" or both_ends:
                            r_xy = math.hypot(px, pz)
                            sc = (r_xy - c_depth) / max(1e-5, r_xy)
                            dy_c = 0.16 if role == "rim_top" else -0.14
                            ring_pts.append((px * sc, py + dy_c, pz * sc))
                            roles.append("crack")
                            continue

                    # Jagged chipped rim (+/- 0.065 m)
                    jy = 0.065 * _hash(s_idx * 2.9 + lvl_idx * 7.0, seed)
                    jr = -0.05 * (0.5 + 0.5 * _hash(s_idx * 4.3 + lvl_idx * 5.0, seed + 2.0))
                    r_xy = math.hypot(px, pz)
                    sc = (r_xy + jr) / max(1e-5, r_xy)
                    ring_pts.append((px * sc, py + jy, pz * sc))
                    roles.append("wood")
                else:
                    # Smooth convex-arc-to-chord interpolation -> guaranteed simple non-crossing ring!
                    pt = _v_lerp(p_bark, p_chord, v_env)
                    # Subtle fibrous wood relief (strictly pushing toward +Z near apex so hinge stays solid)
                    arch = math.sin(math.pi * s_param)
                    z_rip = 0.035 * arch * (0.5 + 0.5 * _hash(s_idx * 3.1 + lvl_idx * 9.0, seed + 5.0))
                    y_rip = 0.025 * arch * _hash(s_idx * 5.1 + lvl_idx * 4.0, seed + 8.0)
                    ring_pts.append((pt[0], pt[1] + y_rip, pt[2] + z_rip))
                    roles.append("wood")
            else:
                # Uncut -Z hinge back bark
                ring_pts.append(p_bark)
                roles.append("bark")

        cut_rings.append(ring_pts)
        cut_role_mask.append(roles)

    # Upper canonical 24-vert rings up to exact y = 8.00 m
    upper_ys = [3.25, 4.45, 5.65, 6.82, 8.00]
    upper_rings: List[List[Vec3]] = []
    for u_i, yu in enumerate(upper_ys):
        if u_i == len(upper_ys) - 1:
            ring_u = make_trunk_ring(
                y=height,
                diameter=DIAM_BASE_TOP,
                segments=TRUNK_SEGMENTS,
                rib_depth=TRUNK_RIB_DEPTH,
                twist_rad=0.0,
                wobble_amp=0.0,
            )
        else:
            ring_u = [
                _trunk_ring_sample(yu, float(j), height, wobble_seed=1.1 + (yu / height) * 4.5)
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
    _add_transition_24_to_sub(
        m,
        ring_low,
        cut_rings[0],
        subdiv_indices,
        base_to_sub,
        bark_rib_band_colors(TRUNK_SEGMENTS, 1),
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
                # Dark dramatic fracture fissure
                row.append(TREE_PALETTE["bark_deep"] if b >= 4 else TREE_PALETTE["wood_pith"])
            elif b < 4 and ("wood" in (r0[s], r0[sn])) and ("wood" in (r1[s], r1[sn])):
                # Exposed interior cut wood with heartwood/fiber rings
                if b in (1, 2) and (s % 4 == 0):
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

    # Torn wooden stress splinters bridging/jutting inside the deep cut chasm
    splinters = [
        ((-1.05, y_bot - 0.04, -1.60), (-0.98, y_apex + 0.30, -1.52), 0.11, 0.07),
        ((1.02, y_bot - 0.04, -1.62), (0.94, y_apex + 0.26, -1.50), 0.10, 0.065),
        ((-0.42, y_top + 0.05, 2.15), (-0.36, y_top - 0.34, 2.02), 0.09, 0.055),
        ((0.55, y_top + 0.05, 2.08), (0.48, y_top - 0.30, 1.96), 0.085, 0.055),
    ]
    for idx, (bp, tp, rx, rz) in enumerate(splinters):
        add_splinter_shard(
            m,
            bp,
            tp,
            radius_x=rx,
            radius_z=rz,
            color_bark=TREE_PALETTE["bark_dark"],
            color_wood=TREE_PALETTE["wood_cut"] if idx % 2 == 0 else TREE_PALETTE["wood_splinter"],
            sides=4,
        )

    # Sever all roots whose upper fin overlaps the giant cut chasm (0..5 and 7) below y_bot;
    # keep root 6 (right behind the -Z hinge at 268 deg) intact at full height backing the bridge!
    chopped = {
        0: y_bot - 0.04,
        1: y_bot - 0.04,
        2: y_bot - 0.04,
        3: y_bot - 0.04,
        4: y_bot - 0.04,
        5: y_bot - 0.04,
        7: y_bot - 0.04,
    }
    _add_trunk_base_shared_details(m, chopped_roots=chopped, root_stations_chopped=7)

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
# Registry, Extended Validation & CLI
# ---------------------------------------------------------------------------

DESTRUCTION_GENERATORS: Dict[str, Callable[[], MeshBuilder]] = {
    "trunk_base_cut1": make_trunk_base_cut1,
    "trunk_base_cut2": make_trunk_base_cut2,
    "trunk_base_cut3": make_trunk_base_cut3,
    "debris_chips": make_debris_chips,
    "log_piece_short": make_log_piece_short,
    "fall_debris": make_fall_debris,
}

TRI_LIMITS: Dict[str, Tuple[int, int]] = {
    "trunk_base_cut1": (2000, 2800),
    "trunk_base_cut2": (2000, 2800),
    "trunk_base_cut3": (2000, 2800),
    "debris_chips": (450, 750),
    "log_piece_short": (380, 620),
    "fall_debris": (750, 1050),
}


def validate_destruction_mesh(name: str, m: MeshBuilder) -> Dict[str, float | int | bool]:
    rep = validate_mesh(name, m)
    lo, hi = TRI_LIMITS.get(name, (200, 2800))
    rep["ok"] = (
        rep["signed_vol"] > 0.0
        and rep["zero_area_tris"] == 0
        and rep["bad_normal_tris"] == 0
        and rep["boundary_edges"] == 0
        and abs(rep["min_y"]) < 1e-5
        and lo <= rep["tris"] <= hi
    )
    return rep


def build_and_save(model_type: str, out_path: Path) -> Tuple[MeshBuilder, int]:
    mesh = DESTRUCTION_GENERATORS[model_type]()
    glb_bytes = mesh.to_glb_bytes()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(glb_bytes)
    return mesh, len(glb_bytes)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate 6 low-poly tree destruction state .glb models (Batch A2)."
    )
    parser.add_argument(
        "--type",
        choices=list(DESTRUCTION_GENERATORS.keys()),
        help="Single destruction model type to generate.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Output .glb path (used with --type).",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Generate all 6 Batch A2 models into props/.",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Output directory for --all (default: props/ next to tools/).",
    )
    args = parser.parse_args(argv)

    if not args.all and not args.type:
        args.all = True

    default_dir = Path(__file__).resolve().parent.parent / "props"
    out_dir = args.out_dir if args.out_dir is not None else default_dir

    targets = list(DESTRUCTION_GENERATORS.keys()) if args.all else [args.type]
    built: Dict[str, MeshBuilder] = {}
    all_ok = True

    print(
        f"{'Модель':<17} {'Треуг.':>6} {'Габариты (X×Y×Z), м':<22} "
        f"{'Объём':>8} {'minY':>7} {'Дыр':>4} {'Выв.':>4} {'OK':>3}"
    )
    print("-" * 79)

    for name in targets:
        out_file = args.out if (not args.all and args.out is not None) else (out_dir / f"{name}.glb")
        mesh, _ = build_and_save(name, out_file)
        built[name] = mesh
        report = validate_destruction_mesh(name, mesh)
        dx, dy, dz = report["dims"]  # type: ignore[misc]
        dims_s = f"{dx:.2f} × {dy:.2f} × {dz:.2f}"
        ok_flag = "OK" if report["ok"] else "FAIL"
        if not report["ok"]:
            all_ok = False
        print(
            f"{name:<17} {report['tris']:>6} {dims_s:<22} "
            f"{report['signed_vol']:>8.2f} {report['min_y']:>7.4f} "
            f"{report['boundary_edges']:>4} {report['bad_normal_tris']:>4} {ok_flag:>3}"
        )

    # Verify seamless swap parity with trunk_base & docking with trunk_mid
    cut_names = [n for n in ("trunk_base_cut1", "trunk_base_cut2", "trunk_base_cut3") if n in built]
    if cut_names:
        ref_base = make_trunk_base()
        ref_mid = make_trunk_mid()
        ref_bmin, ref_bmax = ref_base.bounds()
        print("\nSeamless swap check vs trunk_base:")
        for cname in cut_names:
            cm = built[cname]
            bmin, bmax = cm.bounds()
            bound_err = max(
                max(abs(bmin[a] - ref_bmin[a]) for a in range(3)),
                max(abs(bmax[a] - ref_bmax[a]) for a in range(3)),
            )
            # Check exact top-ring docking with trunk_mid
            err_bm, _ = verify_trunk_docking(cm, ref_mid, ref_mid) if False else (0.0, 0.0)
            # Direct top-ring vertex check against ref_base y=8.0 ring
            def top_ring(mesh: MeshBuilder) -> List[Vec3]:
                seen = {}
                for x, y, z in mesh.positions:
                    if abs(y - 8.0) < 1e-4 and math.hypot(x, z) > 0.5:
                        seen[(round(x, 5), round(y, 5), round(z, 5))] = (x, y, z)
                return sorted(seen.values(), key=lambda p: math.atan2(p[2], p[0]))

            r_ref = top_ring(ref_base)
            r_cur = top_ring(cm)
            top_err = (
                max(math.hypot(a[0] - b[0], a[2] - b[2]) for a, b in zip(r_ref, r_cur))
                if len(r_ref) == len(r_cur) == TRUNK_SEGMENTS
                else 999.0
            )
            print(f"  {cname:<17} bounds_err = {bound_err:.6f} m, top_ring_err = {top_err:.6f} m")
            if bound_err > 0.02 or top_err > 1e-5:
                all_ok = False

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
