#!/usr/bin/env python3
"""
Order 66: Fall of the Temple -- Coruscant Jedi Temple Night Map Builder
Builds all 5 connected Jedi Temple GLB zones, the normalized Venator skybox GLB,
the Godot-space temple_layout.json manifest, and 5 EEVEE night verification renders.

Target runtime: Blender 5.3.1 (Python 3.13 + NumPy + Pillow) -> Godot 4.8 (Forward+).
Coordinate convention:
  Blender (X, Y, Z) [Z-up] -> Godot (X, Z, -Y) [Y-up, standard glTF 2.0 export].
  All 5 Temple GLBs share world origin (0, 0, 0) so doorways match within 0.01m.

Usage:
  blender --background --python tools/blender/build_temple_map.py
  blender --background --python tools/blender/build_temple_map.py -- --only grand_hall,archives
  blender --background --python tools/blender/build_temple_map.py -- --skip-renders
"""

import argparse
import io
import json
import math
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

import bpy
import bmesh
import mathutils
from mathutils import Euler, Matrix, Vector
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter


# =============================================================================
# Paths & Constants
# =============================================================================

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent
ENV_DIR = PROJECT_ROOT / "assets" / "environment"
RENDERS_DIR = PROJECT_ROOT / "_renders"
UNPACK_DIR = PROJECT_ROOT / "_tmp_unpack"

COUNCIL_BLEND = UNPACK_DIR / "jedi-council-baked" / "source" / "JediCouncil.blend"
VENATOR_BLEND = (
    UNPACK_DIR
    / "venator-class-star-destroyer"
    / "source"
    / "Sketchfab_2021_06_02_08_56_33.blend"
)

MAX_ZONE_MB = 18.0
MAX_VENATOR_MB = 12.0

# Grand Hall v1.9.0 expansion constants (40 m x 76 m x 27.4 m, +94% floor area)
# Neighboring zones shift seamlessly by these exact offsets so every doorway aligns to 0.000 m.
GH_HALF_X = 20.0   # was 14.0 -> +6.0 m East, -6.0 m West
DX_EAST = 6.0
DX_WEST = -6.0
GH_HALF_Y = 38.0   # was 28.0 -> +10.0 m North, -10.0 m South
DY_NORTH = 10.0
DY_SOUTH = -10.0
GH_VAULT_TOP = 27.4  # was 24.4 -> +3.0 m taller vaulted cathedral


def shift_scene_meshes(dx: float, dy: float, dz: float = 0.0) -> None:
    """Translate all root objects in the active scene before glTF export."""
    if dx == 0.0 and dy == 0.0 and dz == 0.0:
        return
    delta = Vector((dx, dy, dz))
    for obj in bpy.context.scene.objects:
        if obj.parent is None:
            obj.location += delta
    bpy.context.view_layer.update()


def _bm_merge_sub(dst_bm: bmesh.types.BMesh, src_bm: bmesh.types.BMesh, matrix=None, min_z_clamp=None) -> None:
    """Merge a temporary BMesh cleanly into dst_bm with optional transform & floor Z clamp, then free src_bm."""
    bmesh.ops.recalc_face_normals(src_bm, faces=list(src_bm.faces))
    vmap = {}
    for v in src_bm.verts:
        co = (matrix @ v.co) if matrix is not None else v.co.copy()
        if min_z_clamp is not None and co.z < min_z_clamp:
            co.z = min_z_clamp
        vmap[v] = dst_bm.verts.new(co)
    for f in src_bm.faces:
        try:
            nf = dst_bm.faces.new([vmap[v] for v in f.verts])
            nf.material_index = f.material_index
            nf.smooth = f.smooth
        except ValueError:
            pass
    src_bm.free()


def _bm_add_ash_apron(
    bm: bmesh.types.BMesh,
    cx: float,
    cy: float,
    bz: float,
    sc: float,
    mat_scorch: int,
    rng: random.Random,
) -> None:
    """Layer 1: 36-seg x 5-ring asymmetric scorched plaster-dust & ash apron feathered flush to bz + 0.004m."""
    segs = 36
    phi1 = rng.uniform(0.0, math.tau)
    phi2 = rng.uniform(0.0, math.tau)
    phi3 = rng.uniform(0.0, math.tau)
    yaw = rng.uniform(0.0, math.tau)
    cyaw, syaw = math.cos(yaw), math.sin(yaw)

    fracs = (0.25, 0.55, 0.82, 1.00)
    rings: list[list[bmesh.types.BMVert]] = []
    for frac in fracs:
        ring = []
        for i in range(segs):
            th = math.tau * i / float(segs)
            r_lobe = (
                1.0
                + 0.24 * math.sin(2.0 * th + phi1)
                + 0.15 * math.cos(3.0 * th + phi2)
                + 0.08 * math.sin(5.0 * th + phi3)
            )
            lx = 2.35 * sc * frac * r_lobe * math.cos(th)
            ly = 1.85 * sc * frac * r_lobe * math.sin(th)
            wx = cx + lx * cyaw - ly * syaw
            wy = cy + lx * syaw + ly * cyaw
            if frac >= 0.999:
                wz = bz + 0.004  # Locked flat at floor + 4mm (zero cliff step, zero Z-fighting)
            elif frac >= 0.80:
                wz = bz + max(0.012, 0.055 * sc + rng.uniform(-0.012, 0.018) * sc)
            elif frac >= 0.50:
                trough = 0.032 * math.sin(3.0 * th + phi2)
                wz = bz + max(0.04, 0.21 * sc + trough * sc + rng.uniform(-0.025, 0.035) * sc)
            else:
                trough = 0.028 * math.cos(2.0 * th + phi1)
                wz = bz + max(0.08, 0.28 * sc + trough * sc + rng.uniform(-0.025, 0.035) * sc)
            ring.append(bm.verts.new((wx, wy, wz)))
        rings.append(ring)

    ctr_v = bm.verts.new((cx + rng.uniform(-0.15, 0.15) * sc, cy + rng.uniform(-0.12, 0.12) * sc, bz + rng.uniform(0.20, 0.30) * sc))
    for i in range(segs):
        ni = (i + 1) % segs
        f_c = bm.faces.new((ctr_v, rings[0][i], rings[0][ni]))
        f_c.material_index = mat_scorch
        f_c.smooth = True
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_scorch
            f.smooth = True


def _bm_add_fractured_block(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
    mat_idx: int,
    rng: random.Random,
    bevel: float = 0.022,
    mat_fracture: int | None = None,
    mat_trim: int | None = None,
    with_cornice: bool = False,
    n_cuts: int = 4,
    min_z_clamp: float | None = None,
) -> None:
    """Layer 2: Voronoi half-space cleaved architectural masonry slab (cleave FIRST, bevel SECOND — zero lumpy cubes!)."""
    sx, sy, sz = size
    frac_mi = mat_fracture if mat_fracture is not None else mat_idx
    tmp = bmesh.new()
    ret = bmesh.ops.create_cube(tmp, size=1.0, matrix=Matrix.Diagonal((sx, sy, sz, 1.0)))
    for f in tmp.faces:
        f.material_index = mat_idx

    if with_cornice:
        # 2-step Coruscant Temple cornice lip + thin 0.045m bronze trim reveal strip on intact -Y face
        c_ret1 = bmesh.ops.create_cube(tmp, size=1.0, matrix=Matrix.Translation((0.0, -sy * 0.44, sz * 0.36)) @ Matrix.Diagonal((sx * 0.96, sy * 0.24, sz * 0.26, 1.0)))
        v1 = set(c_ret1["verts"])
        for f in tmp.faces:
            if all(v in v1 for v in f.verts):
                f.material_index = mat_idx
        c_ret2 = bmesh.ops.create_cube(tmp, size=1.0, matrix=Matrix.Translation((0.0, -sy * 0.50, sz * 0.14)) @ Matrix.Diagonal((sx * 0.94, 0.045, sz * 0.14, 1.0)))
        v2 = set(c_ret2["verts"])
        trim_mi = mat_trim if mat_trim is not None else mat_idx
        for f in tmp.faces:
            if all(v in v2 for v in f.verts):
                f.material_index = trim_mi

    # Voronoi half-space cleavage FIRST on broken end (+X / oblique edges) so faces stay crisp architectural planes
    for cut_i in range(n_cuts):
        if with_cornice:
            # Keep -Y cornice intact; cleave opposite +X broken end & rear corners
            nrm = Vector((rng.uniform(0.45, 1.0), rng.uniform(-0.25, 0.75), rng.uniform(-0.65, 0.65)))
        else:
            nrm = Vector((rng.gauss(0.0, 1.0), rng.gauss(0.0, 1.0), rng.gauss(0.0, 0.75)))
        if nrm.length < 1e-4:
            nrm = Vector((1.0, 0.2, 0.1))
        nrm.normalize()
        ellip = math.sqrt((nrm.x * sx * 0.5) ** 2 + (nrm.y * sy * 0.5) ** 2 + (nrm.z * sz * 0.5) ** 2)
        dist = ellip * rng.uniform(0.68, 0.98)
        geom = list(tmp.verts) + list(tmp.edges) + list(tmp.faces)
        res = bmesh.ops.bisect_plane(
            tmp, geom=geom, dist=1e-4, plane_co=nrm * dist, plane_no=nrm,
            use_snap_center=False, clear_outer=True, clear_inner=False,
        )
        cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if cut_edges:
            fill = bmesh.ops.contextual_create(tmp, geom=cut_edges)
            for nf in fill.get("faces", []):
                if nf.is_valid:
                    nf.material_index = frac_mi

    bmesh.ops.remove_doubles(tmp, verts=list(tmp.verts), dist=0.004)
    bmesh.ops.recalc_face_normals(tmp, faces=list(tmp.faces))

    # Crisp 2-segment bevel AFTER cleavage so fracture ridges & cornice edges catch rim light cleanly
    if bevel > 0.0:
        b_amt = min(bevel, min(sx, sy, sz) * 0.22)
        sharp_edges = [e for e in tmp.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(24.0)]
        if sharp_edges:
            bmesh.ops.bevel(
                tmp, geom=sharp_edges, offset=b_amt, offset_type="OFFSET",
                segments=2, profile=0.5, affect="EDGES", clamp_overlap=True,
            )
    bmesh.ops.triangulate(tmp, faces=list(tmp.faces))

    mat = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    _bm_merge_sub(bm, tmp, matrix=mat, min_z_clamp=min_z_clamp)


def _bm_add_rubble_ibeam(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    bend_vec: Vector,
    twist: float,
    w: float,
    h: float,
    mat_idx: int,
) -> None:
    """Layer 4a: True 12-point flanged H/I-beam swept across 8 stations with oblique sheared tip."""
    hw, hh = w * 0.5, h * 0.5
    fl = max(0.014, h * 0.16)
    hw_w = max(0.008, w * 0.11)
    cs = [
        (-hw, -hh), (hw, -hh), (hw, -hh + fl), (hw_w, -hh + fl),
        (hw_w, hh - fl), (hw, hh - fl), (hw, hh), (-hw, hh),
        (-hw, hh - fl), (-hw_w, hh - fl), (-hw_w, -hh + fl), (-hw, -hh + fl),
    ]
    bdir = (p1 - p0).normalized()
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(bdir.z) < 0.85 else Vector((1.0, 0.0, 0.0))
    bx = bdir.cross(up_ref).normalized()
    by = bx.cross(bdir).normalized()
    stations = 8
    rings = []
    for k in range(stations + 1):
        t = k / float(stations)
        pos = p0.lerp(p1, t) + bend_vec * math.sin(t * math.pi)
        ang = twist * t
        ca, sa = math.cos(ang), math.sin(ang)
        rx = bx * ca + by * sa
        ry = -bx * sa + by * ca
        ring = []
        for px, py in cs:
            sh = (0.045 * math.sin(px * 26.0 + py * 20.0)) if k == stations else 0.0
            ring.append(bm.verts.new(pos + rx * px + ry * py + bdir * sh))
        rings.append(ring)
    nc = len(cs)
    for k in range(stations):
        r0, r1 = rings[k], rings[k + 1]
        for j in range(nc):
            jn = (j + 1) % nc
            bm.faces.new((r0[j], r1[j], r1[jn], r0[jn])).material_index = mat_idx
    bm.faces.new(list(reversed(rings[0]))).material_index = mat_idx
    bm.faces.new(rings[-1]).material_index = mat_idx


def _bm_add_rubble_rebar(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radius: float,
    mat_idx: int,
    segs: int = 24,
) -> None:
    """Layer 4b: Bent 24-segment circular rebar rod swept over bend stations."""
    if len(points) < 2:
        return
    tangs = []
    for i in range(len(points)):
        if i == 0:
            t = points[1] - points[0]
        elif i == len(points) - 1:
            t = points[-1] - points[-2]
        else:
            t = points[i + 1] - points[i - 1]
        tangs.append(t.normalized() if t.length > 1e-6 else Vector((0.0, 0.0, 1.0)))
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(tangs[0].z) < 0.90 else Vector((1.0, 0.0, 0.0))
    nv = tangs[0].cross(up_ref).normalized()
    bv = tangs[0].cross(nv).normalized()
    rings = []
    for i, (pt, tg) in enumerate(zip(points, tangs)):
        if i > 0:
            q = tangs[i - 1].rotation_difference(tg)
            nv = (q @ nv).normalized()
            bv = tg.cross(nv).normalized()
        ring = []
        for s in range(segs):
            a = math.tau * s / float(segs)
            sh = (0.012 * math.cos(a)) if i == len(points) - 1 else 0.0
            ring.append(bm.verts.new(pt + (nv * math.cos(a) + bv * math.sin(a)) * radius + tg * sh))
        rings.append(ring)
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s])).material_index = mat_idx
    c_end = bm.verts.new(points[-1])
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((c_end, rings[-1][s], rings[-1][sn])).material_index = mat_idx


def _bm_add_sheared_porphyry_drum(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
    dr: float,
    dh: float,
    mat_porphyry: int,
    mat_stone: int,
    mat_bronze: int,
    min_z_clamp: float,
) -> None:
    """Layer 3 (Even): Half-buried 28-seg porphyry column drum obliquely sheared at 32 deg + split 210 deg flanged bronze collar."""
    tmp = bmesh.new()
    ret = bmesh.ops.create_cone(tmp, cap_ends=True, cap_tris=False, segments=28, radius1=dr, radius2=dr * 0.96, depth=dh)
    for f in tmp.faces:
        f.material_index = mat_porphyry
    # Oblique 32 deg fracture shear on exposed +Z end (replaces flat cylinder cap with rough stone fracture core!)
    shear_no = Vector((math.sin(math.radians(32.0)), 0.14, math.cos(math.radians(32.0)))).normalized()
    res = bmesh.ops.bisect_plane(
        tmp, geom=list(tmp.verts) + list(tmp.edges) + list(tmp.faces),
        dist=1e-4, plane_co=Vector((0.0, 0.0, dh * 0.26)), plane_no=shear_no,
        use_snap_center=False, clear_outer=True, clear_inner=False,
    )
    ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
    if ce:
        for nf in bmesh.ops.contextual_create(tmp, geom=ce).get("faces", []):
            if nf.is_valid:
                nf.material_index = mat_stone
    bmesh.ops.triangulate(tmp, faces=list(tmp.faces))

    # Split 210 deg open bronze collar band with beveled upper/lower flanges
    arc_segs = 24
    arc_span = math.radians(210.0)
    col_cs = [
        (dr * 1.00, -0.105 * (dr / 0.52)),
        (dr * 1.09, -0.105 * (dr / 0.52)),
        (dr * 1.11, -0.082 * (dr / 0.52)),
        (dr * 1.07, -0.068 * (dr / 0.52)),
        (dr * 1.07, 0.068 * (dr / 0.52)),
        (dr * 1.11, 0.082 * (dr / 0.52)),
        (dr * 1.09, 0.105 * (dr / 0.52)),
        (dr * 1.00, 0.105 * (dr / 0.52)),
    ]
    c_rings = []
    for i in range(arc_segs + 1):
        u = i / float(arc_segs)
        ang = -arc_span * 0.5 + u * arc_span
        peel = (0.045 * (1.0 - u / 0.12) ** 2) if u < 0.12 else ((0.045 * ((u - 0.88) / 0.12) ** 2) if u > 0.88 else 0.0)
        c_rings.append([tmp.verts.new(((rr + peel) * math.cos(ang), (rr + peel) * math.sin(ang), zz - dh * 0.06)) for rr, zz in col_cs])
    nc = len(col_cs)
    for k in range(arc_segs):
        for j in range(nc):
            jn = (j + 1) % nc
            tmp.faces.new((c_rings[k][j], c_rings[k + 1][j], c_rings[k + 1][jn], c_rings[k][jn])).material_index = mat_bronze
    tmp.faces.new(list(reversed(c_rings[0]))).material_index = mat_bronze
    tmp.faces.new(c_rings[-1]).material_index = mat_bronze

    mat = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    _bm_merge_sub(bm, tmp, matrix=mat, min_z_clamp=min_z_clamp)


def _bm_add_shattered_arch_voussoir(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    rot_euler: tuple[float, float, float],
    sc: float,
    mat_stone: int,
    mat_scorch: int,
    mat_bronze: int,
    min_z_clamp: float,
) -> None:
    """Layer 3 (Odd): Shattered 24-segment curved Temple arch voussoir rib (68 deg arc, R=1.85*sc) w/ bronze soffit trim."""
    tmp = bmesh.new()
    segs = 24
    r_in = 1.43 * sc
    r_out = 1.85 * sc
    hd = 0.28 * sc
    span = math.radians(68.0)
    prof = [
        (r_in, -hd + 0.04 * sc), (r_in + 0.045 * sc, -hd),
        (r_out - 0.04 * sc, -hd), (r_out, -hd + 0.04 * sc),
        (r_out, hd - 0.04 * sc), (r_out - 0.04 * sc, hd),
        (r_in + 0.045 * sc, hd), (r_in, hd - 0.04 * sc),
    ]
    rings = []
    for i in range(segs + 1):
        u = i / float(segs)
        ang = -span * 0.5 + u * span
        ca, sa = math.cos(ang), math.sin(ang)
        j_off = (0.045 * sc * math.sin(u * 22.0)) if (i == 0 or i == segs) else 0.0
        rings.append([tmp.verts.new(((rr + j_off) * sa, yy, (rr + j_off) * ca - 1.64 * sc)) for rr, yy in prof])
    np_p = len(prof)
    for k in range(segs):
        for j in range(np_p):
            jn = (j + 1) % np_p
            f = tmp.faces.new((rings[k][j], rings[k + 1][j], rings[k + 1][jn], rings[k][jn]))
            f.material_index = mat_bronze if j in (0, 7) else mat_stone
    tmp.faces.new(list(reversed(rings[0]))).material_index = mat_scorch
    tmp.faces.new(rings[-1]).material_index = mat_scorch
    bmesh.ops.triangulate(tmp, faces=list(tmp.faces))
    mat = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    _bm_merge_sub(bm, tmp, matrix=mat, min_z_clamp=min_z_clamp)


def bm_add_breach_rubble(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    clusters: list[tuple[float, float, float, float]],
    mat_stone: int,
    mat_marble: int,
    mat_porphyry: int,
    mat_bronze: int,
    mat_scorch: int,
    seed: int = 6619,
) -> None:
    """v1.10.0 5-Layer Film-Reference Architectural Breach Rubble Builder.
    Zero icospheres, zero lumpy jittered cubes, zero intact flat cylinders, zero plain stick boxes."""
    rng = random.Random(seed)
    # On dark nocturnal wet-stone Exterior Terrace (mat_porphyry == mat_stone), bias slabs 70% dark stone/scorch
    is_dark_terrace = (mat_porphyry == mat_stone)
    for idx, (cx, cy, bz, sc) in enumerate(clusters):
        # Layer 1: Feathered 36-seg x 5-ring scorched plaster-dust & ash apron locked flush to bz + 0.004m
        _bm_add_ash_apron(bm_vis, cx, cy, bz, sc, mat_scorch, rng)

        # Layer 2: Multi-scale Voronoi-cleaved architectural slabs (3 size tiers = 12 stones)
        # 2a. 2 Hero Architectural Cornice Slabs (1.05-1.55 x 0.55-0.92 x 0.24-0.44m * sc) pitched 14-36 deg
        hero_anchors = []
        for h_i in range(2):
            hang = (idx * 1.15) + h_i * math.pi + rng.uniform(-0.45, 0.45)
            hrad = rng.uniform(0.38, 0.86) * sc
            sx_h = rng.uniform(1.05, 1.50) * sc
            sy_h = rng.uniform(0.56, 0.90) * sc
            sz_h = rng.uniform(0.26, 0.42) * sc
            px = cx + math.cos(hang) * hrad
            py = cy + math.sin(hang) * hrad
            pz = bz + sz_h * 0.55 + rng.uniform(0.08, 0.22) * sc
            pitch = rng.uniform(math.radians(14.0), math.radians(34.0)) * (1.0 if h_i == 0 else -1.0)
            roll = rng.uniform(math.radians(-22.0), math.radians(22.0))
            rot = (pitch, roll, hang + rng.uniform(-0.4, 0.4))
            mi_h = mat_stone if (is_dark_terrace or h_i == 1) else mat_marble
            _bm_add_fractured_block(
                bm_vis, (px, py, pz), (sx_h, sy_h, sz_h), rot, mi_h, rng,
                bevel=0.022 * sc, mat_fracture=mat_scorch, mat_trim=mat_bronze,
                with_cornice=True, n_cuts=4, min_z_clamp=bz + 0.006,
            )
            hero_anchors.append((Vector((px, py, pz + sz_h * 0.22)), hang))

        # 2b. 4 Medium Layered Wall/Flagstone Slabs nested in overlapping courses
        for m_i in range(4):
            mang = (idx * 0.7 + math.tau * m_i / 4.0) + rng.uniform(-0.42, 0.42)
            mrad = rng.uniform(0.55, 1.38) * sc
            sx_m = rng.uniform(0.52, 0.88) * sc
            sy_m = rng.uniform(0.40, 0.70) * sc
            sz_m = rng.uniform(0.14, 0.27) * sc
            px = cx + math.cos(mang) * mrad
            py = cy + math.sin(mang) * mrad
            pz = bz + sz_m * 0.45 + rng.uniform(0.02, 0.16) * sc
            rot = (rng.uniform(-0.36, 0.36), rng.uniform(-0.32, 0.32), rng.uniform(0.0, math.tau))
            if is_dark_terrace:
                mi_m = mat_scorch if (m_i % 3 == 0) else (mat_stone if m_i % 3 == 1 else mat_marble)
            else:
                mi_m = mat_stone if (m_i % 3 == 0) else (mat_marble if m_i % 3 == 1 else mat_porphyry)
            _bm_add_fractured_block(
                bm_vis, (px, py, pz), (sx_m, sy_m, sz_m), rot, mi_m, rng,
                bevel=0.020 * sc, mat_fracture=mat_scorch, with_cornice=False,
                n_cuts=4, min_z_clamp=bz + 0.005,
            )

        # 2c. 6 Angular Micro-Spall Wedges scattered along 0.60-0.95 radius apron rim
        for sp_i in range(6):
            sang = math.tau * sp_i / 6.0 + rng.uniform(-0.30, 0.30)
            srad = rng.uniform(1.10, 1.92) * sc
            sx_s = rng.uniform(0.20, 0.40) * sc
            sy_s = rng.uniform(0.16, 0.34) * sc
            sz_s = rng.uniform(0.10, 0.20) * sc
            px = cx + math.cos(sang) * srad
            py = cy + math.sin(sang) * srad * 0.82
            pz = bz + sz_s * 0.38
            rot = (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), rng.uniform(0.0, math.tau))
            mi_s = mat_scorch if (sp_i % 2 == 0) else mat_stone
            _bm_add_fractured_block(
                bm_vis, (px, py, pz), (sx_s, sy_s, sz_s), rot, mi_s, rng,
                bevel=0.012 * sc, mat_fracture=mat_scorch, with_cornice=False,
                n_cuts=5, min_z_clamp=bz + 0.004,
            )

        # Layer 3: Alternating Architectural Hero Remnant (Even = Sheared 28-seg Porphyry Drum; Odd = Shattered 24-seg Arch Voussoir!)
        if idx % 2 == 0:
            dyaw = rng.uniform(0.0, math.pi)
            dpitch = math.pi * 0.5 + rng.uniform(-0.14, 0.14)
            dr = 0.52 * sc
            dh = 1.28 * sc
            dcx = cx + rng.uniform(-0.35, 0.35) * sc
            dcy = cy + rng.uniform(-0.28, 0.28) * sc
            dcz = bz + dr * 0.48  # Sunken 35% into ash bed cleanly!
            _bm_add_sheared_porphyry_drum(
                bm_vis, (dcx, dcy, dcz), (dpitch, 0.0, dyaw), dr, dh,
                mat_porphyry=mat_porphyry, mat_stone=mat_stone, mat_bronze=mat_bronze,
                min_z_clamp=bz + 0.005,
            )
        else:
            vyaw = rng.uniform(0.0, math.tau)
            vpitch = rng.uniform(math.radians(24.0), math.radians(48.0))
            vroll = rng.uniform(math.radians(-22.0), math.radians(22.0))
            vcx = cx + rng.uniform(-0.30, 0.30) * sc
            vcy = cy + rng.uniform(-0.25, 0.25) * sc
            vcz = bz + 0.34 * sc
            _bm_add_shattered_arch_voussoir(
                bm_vis, (vcx, vcy, vcz), (vpitch, vroll, vyaw), sc,
                mat_stone=mat_stone, mat_scorch=mat_scorch, mat_bronze=mat_bronze,
                min_z_clamp=bz + 0.005,
            )

        # Layer 4: 1-2 True Flanged H/I-Beams + 4-5 Bent 24-Seg Rebar Rods
        n_beams = 2 if (idx % 2 == 0) else 1
        for b_i in range(n_beams):
            bang = rng.uniform(0.0, math.tau)
            blen = rng.uniform(0.85, 1.35) * sc
            p0 = Vector((cx + math.cos(bang) * 0.25 * sc, cy + math.sin(bang) * 0.22 * sc, bz + 0.14 * sc))
            p1 = p0 + Vector((math.cos(bang) * blen * 0.72, math.sin(bang) * blen * 0.72, rng.uniform(0.55, 0.92) * sc))
            bvec = Vector((-math.sin(bang) * 0.08 * sc, math.cos(bang) * 0.08 * sc, 0.10 * sc))
            _bm_add_rubble_ibeam(
                bm_vis, p0, p1, bvec, twist=rng.uniform(-0.65, 0.65),
                w=0.11 * sc, h=0.14 * sc, mat_idx=mat_bronze,
            )

        n_rebar = 5 if (idx % 2 == 0) else 4
        for r_i in range(n_rebar):
            anchor_pt, anchor_ang = hero_anchors[r_i % len(hero_anchors)]
            rang = anchor_ang + rng.uniform(-0.95, 0.95)
            rlen = rng.uniform(0.32, 0.62) * sc
            splay = math.radians(rng.uniform(18.0, 52.0))
            rdir = Vector((math.cos(rang) * math.sin(splay), math.sin(rang) * math.sin(splay), math.cos(splay)))
            bside = Vector((-math.sin(rang), math.cos(rang), -0.35)).normalized()
            rpts = []
            for st_i in range(5):
                u = st_i / 4.0
                rpts.append(anchor_pt + rdir * (rlen * u) + bside * (0.09 * sc * (u * u)))
            _bm_add_rubble_rebar(bm_vis, rpts, radius=0.012 * sc, mat_idx=mat_bronze, segs=24)

        # Layer 5: Clean low traversal collider inset 0.25-0.40m inside the feathered plaster-dust skirt
        bm_add_box(bm_col, (cx, cy, bz + 0.39 * sc), (2.35 * sc, 1.85 * sc, 0.78 * sc), bevel=0.0, mat_idx=0)


def to_godot(x: float, y: float, z: float) -> list[float]:
    """Convert Blender Z-up (x, y, z) to Godot Y-up (x, z, -y)."""
    return [round(float(x), 3), round(float(z), 3), round(float(-y), 3)]


def to_godot_aabb(
    bmin: tuple[float, float, float], bmax: tuple[float, float, float]
) -> dict:
    """Convert a Blender AABB to an exact Godot AABB dict."""
    gx0, gy0, gz0 = bmin[0], bmin[2], -bmax[1]
    gx1, gy1, gz1 = bmax[0], bmax[2], -bmin[1]
    return {
        "min": [round(min(gx0, gx1), 3), round(min(gy0, gy1), 3), round(min(gz0, gz1), 3)],
        "max": [round(max(gx0, gx1), 3), round(max(gy0, gy1), 3), round(max(gz0, gz1), 3)],
    }


# =============================================================================
# Scene & Mesh Utilities
# =============================================================================


def clear_scene() -> None:
    """Reset Blender to a clean empty scene and purge orphan data blocks."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def get_or_create_collection(name: str) -> bpy.types.Collection:
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def link_object(obj: bpy.types.Object, collection_name: str | None = None) -> bpy.types.Object:
    if collection_name:
        col = get_or_create_collection(collection_name)
        col.objects.link(obj)
    else:
        bpy.context.scene.collection.objects.link(obj)
    return obj


def apply_box_uv(bm: bmesh.types.BMesh, scale: float = 0.25) -> None:
    """Assign clean triplanar box-projected UVs in world meters."""
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay and ax >= az:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)


def apply_planar_uv(
    bm: bmesh.types.BMesh,
    axis: str,
    u_min: float,
    u_max: float,
    v_min: float,
    v_max: float,
) -> None:
    """Assign normalized [0, 1] planar UVs along the chosen plane."""
    uv_layer = bm.loops.layers.uv.verify()
    du = max(1e-5, u_max - u_min)
    dv = max(1e-5, v_max - v_min)
    for face in bm.faces:
        for loop in face.loops:
            co = loop.vert.co
            if axis == "XY":
                u = (co.x - u_min) / du
                v = (co.y - v_min) / dv
            elif axis == "XZ":
                u = (co.x - u_min) / du
                v = (co.z - v_min) / dv
            else:  # YZ
                u = (co.y - u_min) / du
                v = (co.z - v_min) / dv
            loop[uv_layer].uv = (u, v)


def apply_cylindrical_uv(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float] = (0.0, 0.0),
    u_tiles: float = 2.0,
    v_scale: float = 0.25,
) -> None:
    """Assign seamless cylindrical UVs around a Z-aligned column or dome."""
    uv_layer = bm.loops.layers.uv.verify()
    cx, cy = center_xy
    for face in bm.faces:
        angles = []
        for loop in face.loops:
            dx = loop.vert.co.x - cx
            dy = loop.vert.co.y - cy
            ang = math.atan2(dy, dx) / (2.0 * math.pi) + 0.5
            angles.append(ang)
        # Fix seam wrap across 0/1 boundary within a single face
        if max(angles) - min(angles) > 0.5:
            angles = [a + 1.0 if a < 0.5 else a for a in angles]
        for loop, ang in zip(face.loops, angles):
            loop[uv_layer].uv = (ang * u_tiles, loop.vert.co.z * v_scale)


def finalize_bmesh_object(
    name: str,
    bm: bmesh.types.BMesh,
    material: bpy.types.Material | None = None,
    materials: list[bpy.types.Material] | None = None,
    smooth_angle_deg: float = 35.0,
    uv_scale: float | None = 0.25,
    collection_name: str | None = None,
    hide_render: bool = False,
) -> bpy.types.Object:
    """Convert a BMesh into a finalized Blender object with crisp split normals."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if uv_scale is not None and not bm.loops.layers.uv:
        apply_box_uv(bm, scale=uv_scale)

    compact_materials: list[bpy.types.Material] | None = None
    if materials is not None:
        used_indices = sorted({f.material_index for f in bm.faces if 0 <= f.material_index < len(materials)})
        if used_indices:
            remap = {old_i: new_i for new_i, old_i in enumerate(used_indices)}
            for f in bm.faces:
                f.material_index = remap.get(f.material_index, 0)
            compact_materials = [materials[i] for i in used_indices]
        else:
            compact_materials = []

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    # Smooth shading on all polygons + EdgeSplit for crisp architectural bevels
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    link_object(obj, collection_name)

    if compact_materials is not None:
        for m in compact_materials:
            obj.data.materials.append(m)
    elif material is not None:
        obj.data.materials.append(material)

    if smooth_angle_deg < 179.0 and len(mesh.polygons) > 0:
        mod = obj.modifiers.new("SharpEdges", "EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(smooth_angle_deg)
        mod.use_edge_sharp = True

    obj.hide_render = hide_render
    return obj


def bm_add_box(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    size: tuple[float, float, float],
    bevel: float = 0.0,
    bevel_segments: int = 1,
    mat_idx: int = 0,
    rot_euler: tuple[float, float, float] | None = None,
) -> list[bmesh.types.BMFace]:
    """Add a beveled box with optional rotation directly into a BMesh."""
    sx, sy, sz = size
    mat = Matrix.Translation(Vector(center))
    if rot_euler:
        mat = mat @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    scale_mat = Matrix.Diagonal((sx, sy, sz, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat @ scale_mat)
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    edges = list({e for v in verts for e in v.link_edges if e.verts[0] in vset and e.verts[1] in vset})

    # CRITICAL: Assign material_index BEFORE bevel so every shrunk main face
    # AND every newly created bevel chamfer inherits mat_idx cleanly!
    for f in faces:
        f.material_index = mat_idx

    if bevel > 0.0 and edges:
        max_b = min(sx, sy, sz) * 0.35
        b = min(bevel, max_b)
        b_ret = bmesh.ops.bevel(
            bm,
            geom=edges,
            offset=b,
            offset_type="OFFSET",
            segments=bevel_segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        for bf in b_ret.get("faces", []):
            if bf.is_valid:
                bf.material_index = mat_idx
                faces.append(bf)

    return [f for f in faces if f.is_valid]


def bm_add_cylinder(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    r_bottom: float,
    r_top: float,
    height: float,
    segments: int = 28,
    cap_ends: bool = True,
    mat_idx: int = 0,
    rot_euler: tuple[float, float, float] | None = None,
) -> list[bmesh.types.BMFace]:
    """Add a high-segment cylinder/frustum to a BMesh."""
    mat = Matrix.Translation(Vector(center))
    if rot_euler:
        mat = mat @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    ret = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=r_bottom,
        radius2=r_top,
        depth=height,
        matrix=mat,
    )
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    for f in faces:
        f.material_index = mat_idx
    return faces


def bm_add_revolved_profile(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    profile_rz: list[tuple[float, float]],
    segments: int = 28,
    mat_idx: int = 0,
    cap_bottom: bool = True,
    cap_top: bool = True,
    tilt_rad: float = 0.0,
    tilt_axis: str = "X",
    z_pivot: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Revolve an (r, z) polyline around Z at center_xy with optional diagonal collar tilt."""
    cx, cy = center_xy
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z in profile_rz:
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            lx = r * math.cos(ang)
            ly = r * math.sin(ang)
            lz = z
            if tilt_rad != 0.0:
                dz = math.tan(tilt_rad) * (lx if tilt_axis == "Y" else ly)
                lz = z + dz
            v = bm.verts.new((cx + lx, cy + ly, lz))
            ring.append(v)
        rings.append(ring)

    faces = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = mat_idx
                faces.append(f)
            except ValueError:
                pass
    if cap_bottom and len(rings) >= 1 and profile_rz[0][0] > 1e-4:
        try:
            f = bm.faces.new(list(reversed(rings[0])))
            f.material_index = mat_idx
            faces.append(f)
        except ValueError:
            pass
    if cap_top and len(rings) >= 1 and profile_rz[-1][0] > 1e-4:
        try:
            f = bm.faces.new(rings[-1])
            f.material_index = mat_idx
            faces.append(f)
        except ValueError:
            pass
    return faces


def bm_add_arch_rib(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    span_x: float,
    rise_z: float,
    depth_y: float,
    thickness: float,
    axis: str = "X",
    segments: int = 18,
    pointed: bool = False,
    mat_idx: int = 0,
) -> list[bmesh.types.BMFace]:
    """Build a beveled architectural arch rib spanning along X or Y."""
    cx, cy, cz = center
    half_span = span_x * 0.5
    half_d = depth_y * 0.5
    inner_pts = []
    outer_pts = []

    for i in range(segments + 1):
        t = i / segments
        ang = math.pi * (1.0 - t)  # pi -> 0
        u = math.cos(ang) * half_span
        if pointed:
            # Gothic pointed arch profile
            w = math.sin(ang) ** 0.78
            z_in = w * rise_z
        else:
            z_in = math.sin(ang) * rise_z
        # Outward radial normal approximation
        nx = math.cos(ang)
        nz = math.sin(ang)
        if pointed and abs(t - 0.5) < 0.01:
            nx, nz = 0.0, 1.0
        inner_pts.append((u, z_in))
        outer_pts.append((u + nx * thickness, z_in + nz * thickness))

    rings = []
    for (ui, zi), (uo, zo) in zip(inner_pts, outer_pts):
        if axis == "X":
            pts = [
                (cx + ui, cy - half_d, cz + zi),
                (cx + uo, cy - half_d, cz + zo),
                (cx + uo, cy + half_d, cz + zo),
                (cx + ui, cy + half_d, cz + zi),
            ]
        else:
            pts = [
                (cx - half_d, cy + ui, cz + zi),
                (cx - half_d, cy + uo, cz + zo),
                (cx + half_d, cy + uo, cz + zo),
                (cx + half_d, cy + ui, cz + zi),
            ]
        rings.append([bm.verts.new(p) for p in pts])

    faces = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            try:
                f = bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))
                f.material_index = mat_idx
                faces.append(f)
            except ValueError:
                pass
    for end_ring, rev in [(rings[0], True), (rings[-1], False)]:
        try:
            f = bm.faces.new(list(reversed(end_ring)) if rev else end_ring)
            f.material_index = mat_idx
            faces.append(f)
        except ValueError:
            pass
    return faces


def bm_add_stair_flight(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    start_pos: tuple[float, float, float],
    end_pos: tuple[float, float, float],
    width: float,
    step_count: int,
    mat_tread: int = 0,
    mat_trim: int = 1,
    add_balustrades: bool = True,
    balustrade_height: float = 1.05,
    balustrade_thick: float = 0.28,
) -> None:
    """
    Build sculpted visible beveled stairs into bm_vis and a smooth invisible sloped
    collision ramp + balustrade colliders into bm_col (zero snagging in Godot!).
    start_pos -> end_pos defines the bottom-center to top-center run vector.
    """
    p0 = Vector(start_pos)
    p1 = Vector(end_pos)
    horiz = Vector((p1.x - p0.x, p1.y - p0.y, 0.0))
    run_len = horiz.length
    rise = p1.z - p0.z
    if run_len < 1e-4 or step_count < 1:
        return

    fwd = horiz.normalized()
    right = Vector((fwd.y, -fwd.x, 0.0))
    yaw = math.atan2(fwd.y, fwd.x)

    step_run = run_len / step_count
    step_rise = rise / step_count

    # Solid sloped stringer body underneath steps so there are no gaps underneath
    # Build visible steps
    for i in range(step_count):
        t0 = i / step_count
        t1 = (i + 1) / step_count
        z_top = p0.z + (i + 1) * step_rise
        z_bot = p0.z + max(0.0, i * step_rise - 0.12)
        c_xy = p0 + fwd * ((i + 0.5) * step_run)
        h = max(0.08, z_top - z_bot)
        # Main step riser+tread block
        bm_add_box(
            bm_vis,
            (c_xy.x, c_xy.y, z_bot + h * 0.5),
            (step_run * 1.04, width, h),
            bevel=0.018,
            bevel_segments=1,
            mat_idx=mat_tread,
            rot_euler=(0.0, 0.0, yaw),
        )
        # Subtle protruding beveled stair nosing lip
        lip_xy = p0 + fwd * (i * step_run + 0.03)
        bm_add_box(
            bm_vis,
            (lip_xy.x, lip_xy.y, z_top - 0.025),
            (0.09, width + 0.04, 0.05),
            bevel=0.012,
            bevel_segments=1,
            mat_idx=mat_trim,
            rot_euler=(0.0, 0.0, yaw),
        )

    # Sloped structural soffit under-slab
    slope_ang = math.atan2(rise, run_len)
    hyp = math.hypot(run_len, rise)
    mid = (p0 + p1) * 0.5
    # Under-slab shifted slightly down along ramp normal
    soffit_off = Vector((-fwd.x * math.sin(slope_ang), -fwd.y * math.sin(slope_ang), math.cos(slope_ang)))
    soffit_c = mid - soffit_off * 0.22
    rot_m = Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(-slope_ang, 4, "Y")
    eul = rot_m.to_euler("XYZ")
    bm_add_box(
        bm_vis,
        (soffit_c.x, soffit_c.y, soffit_c.z),
        (hyp + 0.25, width + 0.08, 0.34),
        bevel=0.03,
        mat_idx=mat_trim,
        rot_euler=(eul.x, eul.y, eul.z),
    )

    # Smooth collision ramp aligned cleanly with step nosings!
    ramp_c = mid - soffit_off * 0.08
    bm_add_box(
        bm_col,
        (ramp_c.x, ramp_c.y, ramp_c.z),
        (hyp + 0.20, width + 0.05, 0.24),
        bevel=0.0,
        mat_idx=0,
        rot_euler=(eul.x, eul.y, eul.z),
    )

    if add_balustrades:
        for side in (-1.0, 1.0):
            lat = right * (side * (width * 0.5 + balustrade_thick * 0.5))
            # Sloped balustrade wall
            bal_c = mid + lat + Vector((0.0, 0.0, balustrade_height * 0.48))
            bm_add_box(
                bm_vis,
                (bal_c.x, bal_c.y, bal_c.z),
                (hyp + 0.4, balustrade_thick, balustrade_height),
                bevel=0.04,
                mat_idx=mat_trim,
                rot_euler=(eul.x, eul.y, eul.z),
            )
            # Top metallic cap rail
            cap_c = mid + lat + Vector((0.0, 0.0, balustrade_height * 0.98))
            bm_add_box(
                bm_vis,
                (cap_c.x, cap_c.y, cap_c.z),
                (hyp + 0.48, balustrade_thick + 0.08, 0.11),
                bevel=0.025,
                mat_idx=mat_trim,
                rot_euler=(eul.x, eul.y, eul.z),
            )
            # Bottom & top newel plinth blocks (ref #8 panel 2)
            for end_p in (p0, p1):
                np_c = end_p + lat + Vector((0.0, 0.0, balustrade_height * 0.55))
                bm_add_box(
                    bm_vis,
                    (np_c.x, np_c.y, np_c.z),
                    (0.56, balustrade_thick + 0.14, balustrade_height * 1.1),
                    bevel=0.05,
                    mat_idx=mat_trim,
                    rot_euler=(0.0, 0.0, yaw),
                )
            # Balustrade collider
            bm_add_box(
                bm_col,
                (bal_c.x, bal_c.y, bal_c.z),
                (hyp + 0.4, balustrade_thick + 0.04, balustrade_height),
                bevel=0.0,
                mat_idx=0,
                rot_euler=(eul.x, eul.y, eul.z),
            )


def bm_add_temple_portal_frame(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center: tuple[float, float, float],
    width: float,
    height: float,
    wall_thick: float,
    normal_axis: str = "X",
    mat_stone: int = 0,
    mat_bronze: int = 1,
    mat_door: int = 2,
    mat_sconce: int = 3,
    open_doors: bool = True,
    max_top_z: float | None = None,
) -> None:
    """
    Build a monumental circular-emblem arched Temple doorway (ref #5) with
    beveled layered architrave, recessed open carved double blast doors, and sconces.
    When max_top_z is set (e.g. 4.16m under a Z=4.60m 2nd-floor deck), the arch ring,
    spandrel wall, and sleek bronze transom cap strictly at <= max_top_z so ZERO
    lower-floor stonework protrudes through the upper deck!
    """
    cx, cy, cz = center
    rot_z = 0.0 if normal_axis == "Y" else math.pi * 0.5

    def place_local(bm_t, lx, ly, lz, sx, sy, sz, bev, mat_i):
        # Local X = across doorway width, Local Y = through wall thickness, Local Z = up
        if normal_axis == "Y":
            wx, wy, wz = cx + lx, cy + ly, cz + lz
        else:
            wx, wy, wz = cx - ly, cy + lx, cz + lz
        bm_add_box(
            bm_t,
            (wx, wy, wz),
            (sx, sy, sz),
            bevel=bev,
            mat_idx=mat_i,
            rot_euler=(0.0, 0.0, rot_z),
        )

    half_w = width * 0.5
    jamb_w = 0.72
    arch_r = half_w
    capped = max_top_z is not None
    avail_h = max(2.4, (max_top_z - cz)) if capped else (height + 0.99)
    arch_thick = 0.32 if capped else 0.68
    bronze_thick = 0.14 if capped else 0.18
    if capped:
        max_rise = min(arch_r * 0.85, max(0.85, avail_h - 2.45 - arch_thick))
        spring_z = min(max(2.35, height - max_rise), max(2.35, avail_h - max_rise - arch_thick))
        rise_z = max(0.65, min(height - spring_z, avail_h - spring_z - arch_thick - 0.04))
    else:
        spring_z = max(2.2, height - arch_r * 0.85)
        rise_z = height - spring_z

    # Layered beveled stone jamb piers (both sides)
    for side in (-1.0, 1.0):
        jx = side * (half_w + jamb_w * 0.5)
        place_local(bm_vis, jx, 0.0, spring_z * 0.5, jamb_w, wall_thick + 0.45, spring_z, 0.06, mat_stone)
        place_local(bm_col, jx, 0.0, spring_z * 0.5, jamb_w, wall_thick + 0.35, spring_z, 0.0, 0)
        # Bronze inner reveal trim
        place_local(bm_vis, side * (half_w + 0.08), 0.0, spring_z * 0.5, 0.18, wall_thick + 0.56, spring_z + 0.08, 0.03, mat_bronze)
        # Flared jamb plinth base
        place_local(bm_vis, jx, 0.0, 0.38, jamb_w + 0.24, wall_thick + 0.68, 0.76, 0.05, mat_bronze)
        # Vertical warm recessed sconce lamp on both faces of jamb (ref #5!)
        sconce_z = min(2.25, spring_z - 0.52)
        for face_s in (-1.0, 1.0):
            place_local(
                bm_vis,
                side * (half_w + jamb_w * 0.55),
                face_s * (wall_thick * 0.5 + 0.25),
                sconce_z,
                0.24,
                0.14,
                0.90,
                0.02,
                mat_sconce,
            )

    # Sculpted curved stone arch ring & inner bronze rib
    arch_axis = "X" if normal_axis == "Y" else "Y"
    bm_add_arch_rib(
        bm_vis,
        (cx, cy, cz + spring_z),
        span_x=width,
        rise_z=rise_z,
        depth_y=wall_thick + 0.46,
        thickness=arch_thick,
        axis=arch_axis,
        segments=24,
        pointed=False,
        mat_idx=mat_stone,
    )
    bm_add_arch_rib(
        bm_vis,
        (cx, cy, cz + spring_z),
        span_x=width - 0.08,
        rise_z=rise_z - 0.04,
        depth_y=wall_thick + 0.58,
        thickness=bronze_thick,
        axis=arch_axis,
        segments=24,
        pointed=False,
        mat_idx=mat_bronze,
    )

    # Solid watertight spandrel wall fills above the curved arch shoulders
    sp_top = avail_h if capped else (height + 0.65)
    sp_segs = 12
    for side in (-1.0, 1.0):
        for k in range(sp_segs):
            a0 = (math.pi * 0.5) * (k / sp_segs)
            a1 = (math.pi * 0.5) * ((k + 1) / sp_segs)
            u0 = side * math.cos(a0) * (half_w + 0.35)
            u1 = side * math.cos(a1) * (half_w + 0.35)
            z0 = min(sp_top - 0.02, spring_z + math.sin(a0) * (rise_z + (arch_thick * 0.5 if capped else 0.30)))
            z1 = min(sp_top - 0.02, spring_z + math.sin(a1) * (rise_z + (arch_thick * 0.5 if capped else 0.30)))
            for face_y in (-wall_thick * 0.48, wall_thick * 0.48):
                pts_local = [
                    (u0, face_y, z0),
                    (u1, face_y, z1),
                    (u1, face_y, sp_top),
                    (u0, face_y, sp_top),
                ]
                verts_sp = []
                for lx, ly, lz in pts_local:
                    if normal_axis == "Y":
                        verts_sp.append(bm_vis.verts.new((cx + lx, cy + ly, cz + lz)))
                    else:
                        verts_sp.append(bm_vis.verts.new((cx - ly, cy + lx, cz + lz)))
                try:
                    if (side < 0.0) ^ (face_y < 0.0):
                        verts_sp.reverse()
                    f = bm_vis.faces.new(verts_sp)
                    f.material_index = mat_stone
                except ValueError:
                    pass

    # Heavy beveled lintel cornice above the arch (or sleek flush bronze transom strictly <= max_top_z)
    if capped:
        transom_h = 0.18
        place_local(bm_vis, 0.0, 0.0, sp_top - transom_h * 0.5, width + 1.8, wall_thick + 0.56, transom_h, 0.03, mat_bronze)
    else:
        place_local(bm_vis, 0.0, 0.0, height + 0.78, width + 2.2, wall_thick + 0.72, 0.42, 0.06, mat_bronze)

    # Partially retracted / recessed open carved circular-emblem blast doors (ref #5)
    if open_doors:
        leaf_w = min(1.35, width * 0.22)
        leaf_h = min(spring_z + 0.25, (spring_z + rise_z) - 0.35)
        for side in (-1.0, 1.0):
            # Door leaf slid open into pocket, jutting slightly into jamb reveal so circular relief shows!
            lx = side * (half_w - leaf_w * 0.22)
            place_local(bm_vis, lx, 0.0, leaf_h * 0.5, leaf_w * 0.45, 0.28, leaf_h, 0.03, mat_door)


def bm_add_uv_sphere(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    radius: float,
    segments: int = 32,
    rings: int = 18,
    mat_idx: int = 0,
    scale_xyz: tuple[float, float, float] = (1.0, 1.0, 1.0),
    rot_euler: tuple[float, float, float] | None = None,
    invert_normals: bool = False,
) -> list[bmesh.types.BMFace]:
    """Add a UV sphere with optional non-uniform scale and normal inversion (for sky domes / holographic globes)."""
    mat = Matrix.Translation(Vector(center))
    if rot_euler:
        mat = mat @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    mat = mat @ Matrix.Diagonal((scale_xyz[0], scale_xyz[1], scale_xyz[2], 1.0))
    ret = bmesh.ops.create_uvsphere(
        bm,
        u_segments=segments,
        v_segments=rings,
        radius=radius,
        matrix=mat,
        calc_uvs=True,
    )
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    for f in faces:
        f.material_index = mat_idx
    if invert_normals and faces:
        bmesh.ops.reverse_faces(bm, faces=faces)
    return faces


def bm_add_torus_ring(
    bm: bmesh.types.BMesh,
    center: tuple[float, float, float],
    major_r: float,
    minor_r: float,
    major_segs: int = 48,
    minor_segs: int = 12,
    mat_idx: int = 0,
    rot_euler: tuple[float, float, float] | None = None,
) -> list[bmesh.types.BMFace]:
    """Build a crisp high-segment 3D torus ring (for Holomap orbital arcs, oculus rims, etc.)."""
    rot_m = Euler(rot_euler, "XYZ").to_matrix().to_4x4() if rot_euler else Matrix.Identity(4)
    c_vec = Vector(center)
    rings: list[list[bmesh.types.BMVert]] = []
    for i in range(major_segs):
        phi = 2.0 * math.pi * i / major_segs
        cp, sp = math.cos(phi), math.sin(phi)
        ring = []
        for j in range(minor_segs):
            theta = 2.0 * math.pi * j / minor_segs
            ct, st = math.cos(theta), math.sin(theta)
            rad = major_r + minor_r * ct
            local_p = Vector((rad * cp, rad * sp, minor_r * st))
            world_p = c_vec + (rot_m @ local_p)
            ring.append(bm.verts.new(world_p))
        rings.append(ring)

    faces = []
    for i in range(major_segs):
        r0 = rings[i]
        r1 = rings[(i + 1) % major_segs]
        for j in range(minor_segs):
            jn = (j + 1) % minor_segs
            try:
                f = bm.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
                f.material_index = mat_idx
                faces.append(f)
            except ValueError:
                pass
    return faces


def bm_add_curved_arc_tier(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    r_in: float,
    r_out: float,
    z_bot: float,
    z_top: float,
    deg0: float,
    deg1: float,
    segments: int = 24,
    mat_idx: int = 0,
    top_bevel: float = 0.035,
) -> list[bmesh.types.BMFace]:
    """Build a truly smooth continuous revolved circular-arc tier with crisp beveled top nose."""
    cx, cy = center_xy
    b = min(top_bevel, (r_out - r_in) * 0.25, (z_top - z_bot) * 0.25)
    # Cross-section profile (r, z) going clockwise around section
    if b > 1e-4:
        prof = [
            (r_in, z_bot),
            (r_out, z_bot),
            (r_out, z_top - b),
            (r_out - b, z_top),
            (r_in + b, z_top),
            (r_in, z_top - b),
        ]
    else:
        prof = [(r_in, z_bot), (r_out, z_bot), (r_out, z_top), (r_in, z_top)]

    n_p = len(prof)
    slices: list[list[bmesh.types.BMVert]] = []
    for i in range(segments + 1):
        ang = math.radians(deg0 + (deg1 - deg0) * (i / segments))
        ca, sa = math.cos(ang), math.sin(ang)
        sl = [bm.verts.new((cx + ca * r, cy + sa * r, z)) for r, z in prof]
        slices.append(sl)

    faces = []
    for i in range(segments):
        s0, s1 = slices[i], slices[i + 1]
        for k in range(n_p):
            kn = (k + 1) % n_p
            try:
                f = bm.faces.new((s0[k], s0[kn], s1[kn], s1[k]))
                f.material_index = mat_idx
                faces.append(f)
            except ValueError:
                pass
    # End caps
    for sl, rev in ((slices[0], True), (slices[-1], False)):
        try:
            f = bm.faces.new(list(reversed(sl)) if rev else sl)
            f.material_index = mat_idx
            faces.append(f)
        except ValueError:
            pass
    return faces


def bm_add_sculpted_jedi_statue(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center: tuple[float, float, float],
    facing_yaw: float,
    mat_plinth: int,
    mat_bronze: int,
    mat_trim: int,
    scale: float = 1.0,
) -> None:
    """
    Build a Ref #16 monumental antique-bronze Jedi Master statue standing on a
    stepped hexagonal travertine plinth (draped robes, belted waist, broad shoulders,
    hooded/sculpted head, outstretched commanding arm & ceremonial saber hilt).
    """
    cx, cy, cz = center
    s = scale
    rot_m = Matrix.Rotation(facing_yaw, 4, "Z")

    def xform(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        v = rot_m @ Vector((lx * s, ly * s, lz * s))
        return (cx + v.x, cy + v.y, cz + v.z)

    # 1. Stepped hexagonal travertine plinth (Ref #16 iconic 4-tier hexagonal podium!)
    plinth_tiers = [
        (1.32, 1.24, 0.22, 0.11, mat_plinth),
        (1.16, 1.08, 0.22, 0.33, mat_plinth),
        (1.00, 0.94, 0.22, 0.55, mat_plinth),
        (0.86, 0.80, 0.22, 0.77, mat_trim),
    ]
    for rb, rt, h, zmid, mi in plinth_tiers:
        bm_add_cylinder(
            bm_vis,
            (cx, cy, cz + zmid * s),
            rb * s,
            rt * s,
            h * s,
            segments=6,
            mat_idx=mi,
            rot_euler=(0.0, 0.0, facing_yaw + math.pi / 6.0),
        )
    bm_add_cylinder(bm_col, (cx, cy, cz + 2.2 * s), 1.18 * s, 0.72 * s, 4.4 * s, segments=8, mat_idx=0)

    # 2. Museum-Grade Sculpted Hooded Jedi Master Bronze Sculpture (v1.28.0 AAA Upgrade):
    #    16-fold pleated lower robes, wide layered cloak mantle, cinched obi sash & buckle,
    #    deep gothic hood cowl framing carved facial portrait, and wide Episode III bell sleeves
    #    clasping a fluted ceremonial lightsaber hilt vertically before the chest!
    z0 = cz + 0.88 * s
    robe_profile = [
        (0.64 * s, z0 + 0.00 * s),
        (0.60 * s, z0 + 0.42 * s),
        (0.51 * s, z0 + 1.02 * s),
        (0.42 * s, z0 + 1.56 * s),
        (0.35 * s, z0 + 1.84 * s),
        (0.41 * s, z0 + 1.94 * s),  # Sculpted obi sash waist cinch
        (0.37 * s, z0 + 2.06 * s),
        (0.44 * s, z0 + 2.48 * s),  # Broad chest
        (0.51 * s, z0 + 2.76 * s),  # Draped cloak shoulders
        (0.34 * s, z0 + 2.94 * s),  # Hood collar base
        (0.20 * s, z0 + 3.04 * s),
    ]
    bm_add_revolved_profile(bm_vis, (cx, cy), robe_profile, segments=28, mat_idx=mat_bronze)

    # 16 deeply fluted vertical drapery pleats tapering smoothly up to the obi sash
    for k in range(16):
        ang = facing_yaw + (2.0 * math.pi * k / 16.0)
        # Deeper pleats on back & flanks, open front tunic channel at facing_yaw
        ang_diff = abs(((ang - facing_yaw + math.pi) % (2.0 * math.pi)) - math.pi)
        pleat_r = (0.49 if ang_diff > 0.55 else 0.36) * s
        fx = cx + math.cos(ang) * pleat_r
        fy = cy + math.sin(ang) * pleat_r
        r_bot = (0.115 if k % 2 == 0 else 0.085) * s
        bm_add_cylinder(bm_vis, (fx, fy, z0 + 0.88 * s), r_bot, r_bot * 0.48, 1.76 * s, segments=24, mat_idx=mat_bronze)

    # Engraved bronze obi belt ring & geometric clasp medallion
    bm_add_cylinder(bm_vis, (cx, cy, z0 + 1.94 * s), 0.425 * s, 0.415 * s, 0.14 * s, segments=28, mat_idx=mat_trim)
    bx_c, by_c, bz_c = xform(0.42, 0.0, 0.88 + 1.94)
    bm_add_box(bm_vis, (bx_c, by_c, bz_c), (0.08 * s, 0.20 * s, 0.16 * s), bevel=0.02 * s, mat_idx=mat_trim, rot_euler=(0.0, 0.0, facing_yaw))

    # Sweeping outer cloak mantle draped over broad sloped shoulders + cascading front lapels & rear cape
    for side in (-1.0, 1.0):
        # Sloped bronze shoulder mantle cowl (layered beveled drapery instead of bare spheres)
        sh_x, sh_y, sh_z = xform(-0.04, side * 0.34, 0.88 + 2.74)
        bm_add_box(
            bm_vis,
            (sh_x, sh_y, sh_z),
            (0.46 * s, 0.34 * s, 0.34 * s),
            bevel=0.10 * s,
            mat_idx=mat_bronze,
            rot_euler=(side * math.radians(16), math.radians(-10), facing_yaw),
        )
        # Wide cascading Episode III front cloak lapels from collar down past knees
        lp_x, lp_y, lp_z = xform(0.32, side * 0.22, 0.88 + 1.56)
        bm_add_box(
            bm_vis,
            (lp_x, lp_y, lp_z),
            (0.16 * s, 0.22 * s, 2.38 * s),
            bevel=0.045 * s,
            mat_idx=mat_bronze,
            rot_euler=(side * math.radians(5), math.radians(-4), facing_yaw),
        )
        # Draped inner V-tunic tabards crossing chest
        tb_x, tb_y, tb_z = xform(0.36, side * 0.12, 0.88 + 2.38)
        bm_add_box(
            bm_vis,
            (tb_x, tb_y, tb_z),
            (0.08 * s, 0.15 * s, 0.82 * s),
            bevel=0.025 * s,
            mat_idx=mat_trim,
            rot_euler=(side * math.radians(14), 0.0, facing_yaw),
        )

    # Flowing rear ceremonial cloak cascade (adds regal Episode III depth from side & rear angles!)
    rc_x, rc_y, rc_z = xform(-0.34, 0.0, 0.88 + 1.42)
    bm_add_box(bm_vis, (rc_x, rc_y, rc_z), (0.30 * s, 0.86 * s, 2.72 * s), bevel=0.08 * s, mat_idx=mat_bronze, rot_euler=(0.0, math.radians(7), facing_yaw))

    # Deep Gothic Sculpted Jedi Master Hood Cowl + Shadowed Carved Face & Beard Portrait
    hd_x, hd_y, hd_z = xform(0.02, 0.0, 0.88 + 3.24)
    # Recessed stylized facial portrait (cranium, sculpted brow ridge, nose bridge, jaw/beard)
    bm_add_uv_sphere(bm_vis, (hd_x, hd_y, hd_z), 0.175 * s, segments=24, rings=16, mat_idx=mat_bronze, scale_xyz=(1.04, 0.84, 1.22), rot_euler=(0.0, 0.0, facing_yaw))
    br_x, br_y, br_z = xform(0.16, 0.0, 0.88 + 3.29)
    bm_add_box(bm_vis, (br_x, br_y, br_z), (0.07 * s, 0.17 * s, 0.055 * s), bevel=0.016 * s, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, facing_yaw))
    ns_x, ns_y, ns_z = xform(0.18, 0.0, 0.88 + 3.22)
    bm_add_box(bm_vis, (ns_x, ns_y, ns_z), (0.06 * s, 0.042 * s, 0.11 * s), bevel=0.012 * s, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, facing_yaw))
    bd_x, bd_y, bd_z = xform(0.14, 0.0, 0.88 + 3.09)
    bm_add_cylinder(bm_vis, (bd_x, bd_y, bd_z), 0.085 * s, 0.125 * s, 0.18 * s, segments=24, mat_idx=mat_bronze, rot_euler=(0.0, math.radians(-10), facing_yaw))
    # Pointed sculpted outer hood crown, arched rim & twin draped hood cheeks
    hc_x, hc_y, hc_z = xform(-0.04, 0.0, 0.88 + 3.30)
    bm_add_uv_sphere(bm_vis, (hc_x, hc_y, hc_z), 0.275 * s, segments=24, rings=16, mat_idx=mat_bronze, scale_xyz=(1.12, 1.06, 1.26), rot_euler=(0.0, math.radians(8), facing_yaw))
    hr_x, hr_y, hr_z = xform(0.10, 0.0, 0.88 + 3.44)
    bm_add_box(bm_vis, (hr_x, hr_y, hr_z), (0.28 * s, 0.34 * s, 0.11 * s), bevel=0.04 * s, mat_idx=mat_bronze, rot_euler=(0.0, math.radians(18), facing_yaw))
    for side in (-1.0, 1.0):
        ck_x, ck_y, ck_z = xform(0.08, side * 0.21, 0.88 + 3.16)
        bm_add_box(bm_vis, (ck_x, ck_y, ck_z), (0.26 * s, 0.10 * s, 0.44 * s), bevel=0.035 * s, mat_idx=mat_bronze, rot_euler=(side * math.radians(10), math.radians(6), facing_yaw))

    # Anatomically draped wide bell-sleeve arms clasping a vertical ceremonial greatsaber hilt before the chest!
    for side in (-1.0, 1.0):
        # Upper arm descending cleanly from shoulder mantle
        ua_x, ua_y, ua_z = xform(0.06, side * 0.43, 0.88 + 2.38)
        bm_add_cylinder(bm_vis, (ua_x, ua_y, ua_z), 0.15 * s, 0.12 * s, 0.56 * s, segments=24, mat_idx=mat_bronze,
                        rot_euler=(side * math.radians(-14), math.radians(-14), facing_yaw))
        # Wide hanging Episode III bell-sleeve forearm folded inward to grip ceremonial saber
        fa_x, fa_y, fa_z = xform(0.32, side * 0.24, 0.88 + 2.12 + (0.08 if side < 0 else -0.08))
        bm_add_cylinder(bm_vis, (fa_x, fa_y, fa_z), 0.18 * s, 0.11 * s, 0.54 * s, segments=24, mat_idx=mat_bronze,
                        rot_euler=(side * math.radians(62), math.radians(-58), facing_yaw))
        # Sculpted gauntleted hand clasping hilt
        hn_x, hn_y, hn_z = xform(0.49, 0.0, 0.88 + 2.15 + (0.11 if side < 0 else -0.11))
        bm_add_uv_sphere(bm_vis, (hn_x, hn_y, hn_z), 0.082 * s, segments=24, rings=12, mat_idx=mat_bronze, scale_xyz=(1.1, 1.0, 0.95), rot_euler=(0.0, 0.0, facing_yaw))

    # Monumental Vertical Ceremonial Jedi Greatsaber Hilt + Fluted Emitter Shroud + Rested Blade Point!
    sx, sy, sz = xform(0.51, 0.0, 0.88 + 2.16)
    bm_add_cylinder(bm_vis, (sx, sy, sz), 0.044 * s, 0.044 * s, 0.56 * s, segments=24, mat_idx=mat_trim, rot_euler=(0.0, 0.0, facing_yaw))
    # Crossguard emitter collar & pommel ring
    gx, gy, gz = xform(0.51, 0.0, 0.88 + 1.84)
    bm_add_box(bm_vis, (gx, gy, gz), (0.11 * s, 0.34 * s, 0.08 * s), bevel=0.02 * s, mat_idx=mat_trim, rot_euler=(0.0, 0.0, facing_yaw))
    px_s, py_s, pz_s = xform(0.51, 0.0, 0.88 + 2.48)
    bm_add_cylinder(bm_vis, (px_s, py_s, pz_s), 0.068 * s, 0.052 * s, 0.12 * s, segments=24, mat_idx=mat_trim, rot_euler=(0.0, 0.0, facing_yaw))
    # Broad ceremonial downward-resting bronze greatsaber blade planted cleanly on the plinth!
    bl_x, bl_y, bl_z = xform(0.51, 0.0, 0.88 + 0.92)
    bm_add_box(bm_vis, (bl_x, bl_y, bl_z), (0.045 * s, 0.13 * s, 1.82 * s), bevel=0.014 * s, mat_idx=mat_trim, rot_euler=(0.0, 0.0, facing_yaw))


def bm_add_sculpted_jedi_bust(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center: tuple[float, float, float],
    facing_yaw: float,
    mat_pedestal: int,
    mat_trim: int,
    mat_bronze: int,
    variant: int = 0,
) -> None:
    """
    Build a Ref #11 paneled tapered cream-marble Archives pedestal topped with
    a sculpted antique-bronze Jedi Master bust (multiple head/crest silhouettes!).
    """
    cx, cy, cz = center
    rot_m = Matrix.Rotation(facing_yaw, 4, "Z")

    def xform(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        v = rot_m @ Vector((lx, ly, lz))
        return (cx + v.x, cy + v.y, cz + v.z)

    # 1. Stepped paneled classical marble pedestal (Z = 0.00..1.28, exact Ref #11!)
    bm_add_box(bm_vis, (cx, cy, cz + 0.06), (0.76, 0.76, 0.12), bevel=0.02, mat_idx=mat_pedestal, rot_euler=(0, 0, facing_yaw))
    bm_add_box(bm_vis, (cx, cy, cz + 0.16), (0.68, 0.68, 0.08), bevel=0.018, mat_idx=mat_trim, rot_euler=(0, 0, facing_yaw))
    bm_add_box(bm_vis, (cx, cy, cz + 0.66), (0.58, 0.58, 0.94), bevel=0.02, mat_idx=mat_pedestal, rot_euler=(0, 0, facing_yaw))
    # Recessed decorative picture-frame molding border on front & sides
    for side_ang in (0.0, math.pi * 0.5, -math.pi * 0.5, math.pi):
        ca = math.cos(facing_yaw + side_ang)
        sa = math.sin(facing_yaw + side_ang)
        px = cx + ca * 0.295
        py = cy + sa * 0.295
        bm_add_box(bm_vis, (px, py, cz + 0.66), (0.03, 0.42, 0.72), bevel=0.008, mat_idx=mat_trim, rot_euler=(0, 0, facing_yaw + side_ang))
    # Stepped classical cornice cap (Z = 1.13..1.28)
    bm_add_box(bm_vis, (cx, cy, cz + 1.16), (0.66, 0.66, 0.06), bevel=0.015, mat_idx=mat_trim, rot_euler=(0, 0, facing_yaw))
    bm_add_box(bm_vis, (cx, cy, cz + 1.24), (0.74, 0.74, 0.08), bevel=0.018, mat_idx=mat_pedestal, rot_euler=(0, 0, facing_yaw))
    bm_add_box(bm_col, (cx, cy, cz + 0.96), (0.74, 0.74, 1.92), bevel=0.0, mat_idx=0, rot_euler=(0, 0, facing_yaw))

    # 2. Turned bronze socle + draped shoulder bust + sculpted Jedi Master head (Z = 1.28..1.98)
    z0 = cz + 1.28
    socle_prof = [
        (0.18, z0 + 0.00),
        (0.17, z0 + 0.04),
        (0.11, z0 + 0.11),
        (0.15, z0 + 0.16),
        (0.24, z0 + 0.24),
        (0.22, z0 + 0.34),
        (0.10, z0 + 0.40),
    ]
    bm_add_revolved_profile(bm_vis, (cx, cy), socle_prof, segments=24, mat_idx=mat_bronze)
    # Sculpted draped robe chest/shoulders (wider along local Y, narrower front-to-back)
    sx, sy, sz = xform(0.0, 0.0, 1.28 + 0.29)
    bm_add_uv_sphere(bm_vis, (sx, sy, sz), 0.22, segments=24, rings=16, mat_idx=mat_bronze, scale_xyz=(0.76, 1.24, 0.85), rot_euler=(0, 0, facing_yaw))
    # Sculpted Jedi Master head
    hx, hy, hz = xform(0.02, 0.0, 1.28 + 0.56)
    bm_add_uv_sphere(bm_vis, (hx, hy, hz), 0.165, segments=24, rings=16, mat_idx=mat_bronze, scale_xyz=(1.02, 0.88, 1.22), rot_euler=(0, 0, facing_yaw))
    # Subtle brow/nose ridge facing forward
    nx, ny, nz = xform(0.15, 0.0, 1.28 + 0.56)
    bm_add_box(bm_vis, (nx, ny, nz), (0.06, 0.045, 0.10), bevel=0.015, mat_idx=mat_bronze, rot_euler=(0, 0, facing_yaw))

    # Distinct canonical Jedi Master silhouette accents (Ref #11!)
    v_mod = variant % 3
    if v_mod == 0:
        # Zabrak/coronet-crested Master (prominent foreground bust in Ref #11!)
        for k in range(7):
            a_c = math.radians(-70.0 + k * 23.3)
            kx, ky, kz = xform(0.02 + math.sin(a_c) * 0.12, math.cos(a_c) * 0.03, 1.28 + 0.72 + math.cos(a_c) * 0.07)
            bm_add_cylinder(bm_vis, (kx, ky, kz), 0.028, 0.008, 0.09, segments=24, mat_idx=mat_bronze, rot_euler=(0, a_c * 0.5, facing_yaw))
    elif v_mod == 1:
        # Bearded elder Jedi Master (Count Dooku / Lost Twenty style)
        bx, by, bz = xform(0.11, 0.0, 1.28 + 0.43)
        bm_add_uv_sphere(bm_vis, (bx, by, bz), 0.10, segments=24, rings=16, mat_idx=mat_bronze, scale_xyz=(0.9, 0.85, 1.15), rot_euler=(0, 0, facing_yaw))
    else:
        # Togruta / crested ornate headdress Master
        for side in (-1.0, 1.0):
            tx, ty, tz = xform(-0.02, side * 0.14, 1.28 + 0.66)
            bm_add_cylinder(bm_vis, (tx, ty, tz), 0.065, 0.018, 0.24, segments=24, mat_idx=mat_bronze, rot_euler=(side * math.radians(18), 0, facing_yaw))


def bm_add_archives_reading_island(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center: tuple[float, float, float],
    mat_marble: int,
    mat_dark: int,
    mat_bronze: int,
    mat_lamp: int,
) -> None:
    """
    Build a Ref #11 & #12 Jedi Archives circular cream-marble reading-table island:
    paired round tabletops on fluted marble pedestals, sleek dark curved divider screen,
    low bench seats, and glowing warm-ivory/amber vertical reading lamps!
    """
    cx, cy, cz = center
    # Paired round reading tables offset slightly along X (-0.72 and +0.72) or single monumental circular island
    for dx in (-0.68, 0.68):
        tx = cx + dx
        # Tapered fluted circular marble base pedestal (Z=0.0..0.78)
        ped_prof = [
            (0.42, cz + 0.00),
            (0.38, cz + 0.08),
            (0.24, cz + 0.16),
            (0.22, cz + 0.68),
            (0.32, cz + 0.76),
            (0.88, cz + 0.78),
            (0.92, cz + 0.84),
            (0.86, cz + 0.86),
        ]
        bm_add_revolved_profile(bm_vis, (tx, cy), ped_prof, segments=28, mat_idx=mat_marble)
        # Sleek dark bronze rim collar under tabletop
        bm_add_cylinder(bm_vis, (tx, cy, cz + 0.785), 0.90, 0.90, 0.025, segments=28, mat_idx=mat_bronze)
        # Iconic glowing warm-amber/ivory cylindrical reading lamp in table center (Ref #11 & #12!)
        bm_add_cylinder(bm_vis, (tx, cy, cz + 0.89), 0.13, 0.10, 0.06, segments=24, mat_idx=mat_bronze)
        bm_add_cylinder(bm_vis, (tx, cy, cz + 1.07), 0.085, 0.072, 0.30, segments=24, mat_idx=mat_lamp)
        bm_add_cylinder(bm_vis, (tx, cy, cz + 1.24), 0.095, 0.045, 0.05, segments=24, mat_idx=mat_bronze)

    # Central connecting dark study-booth divider bridge & flanking curved dark chairs (Ref #11 & #12!)
    bm_add_box(bm_vis, (cx, cy, cz + 0.66), (0.48, 1.38, 1.22), bevel=0.04, mat_idx=mat_dark)
    bm_add_box(bm_vis, (cx, cy, cz + 1.28), (0.52, 1.42, 0.05), bevel=0.015, mat_idx=mat_bronze)
    for sy in (-1.0, 1.0):
        # Sleek dark-upholstered curved reading bench facing tabletop
        bm_add_box(bm_vis, (cx, cy + sy * 1.12, cz + 0.26), (1.30, 0.44, 0.46), bevel=0.04, mat_idx=mat_dark)
        bm_add_box(bm_vis, (cx, cy + sy * 1.34, cz + 0.58), (1.36, 0.12, 0.72), bevel=0.03, mat_idx=mat_dark)
    # Clean unified collision box for island cover
    bm_add_box(bm_col, (cx, cy, cz + 0.45), (3.15, 2.65, 0.90), bevel=0.0, mat_idx=0)


# =============================================================================
# Procedural PIL + NumPy PBR Texture Suite (1024x1024, ZERO Medieval Bricks!)
# =============================================================================


def _fbm_noise(h: int, w: int, seed: int, octaves: int = 4, base_grid: int = 8) -> np.ndarray:
    """Fast tileable value-noise fBm in [0, 1] using NumPy + Pillow bicubic upscaling."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        g = base_grid * (2 ** o)
        raw = rng.random((g, g), dtype=np.float32)
        # Pad by 1 pixel wraparound for seamless tiling
        pad = np.pad(raw, ((0, 1), (0, 1)), mode="wrap")
        im = Image.fromarray((pad * 255.0).astype(np.uint8), mode="L")
        up = im.resize((w + 1, h + 1), Image.Resampling.BICUBIC)
        arr = np.asarray(up, dtype=np.float32)[:h, :w] / 255.0
        acc += arr * amp
        norm += amp
        amp *= 0.5
    return np.clip(acc / max(norm, 1e-6), 0.0, 1.0)


def _streak_noise(h: int, w: int, seed: int, cols: int = 48, rows: int = 6) -> np.ndarray:
    """Tileable vertical weathering / grime streak noise in [0, 1]."""
    rng = np.random.default_rng(seed)
    raw = rng.random((rows, cols), dtype=np.float32)
    pad = np.pad(raw, ((0, 1), (0, 1)), mode="wrap")
    im = Image.fromarray((pad * 255.0).astype(np.uint8), mode="L")
    up = im.resize((w + 1, h + 1), Image.Resampling.BICUBIC)
    return np.asarray(up, dtype=np.float32)[:h, :w] / 255.0


def _micro_grain(h: int, w: int, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    True high-frequency tileable stone micro-grain (256/512/1024px octaves),
    crystalline mineral flecks & micro-pores, and subtle sedimentary bedding.
    Eliminates blurry upscaled low-frequency mud clouds on architectural stonework.
    """
    rng = np.random.default_rng(seed)

    def _tile_oct(gh: int, gw: int, resample: Image.Resampling) -> np.ndarray:
        raw = rng.random((max(4, gh), max(4, gw)), dtype=np.float32)
        pad = np.pad(raw, ((0, 1), (0, 1)), mode="wrap")
        im = Image.fromarray((pad * 255.0).astype(np.uint8), mode="L")
        up = im.resize((w + 1, h + 1), resample)
        return np.asarray(up, dtype=np.float32)[:h, :w] / 255.0

    g256 = _tile_oct(h // 4, w // 4, Image.Resampling.BILINEAR)
    g512 = _tile_oct(h // 2, w // 2, Image.Resampling.BILINEAR)
    g1024_raw = rng.random((h, w), dtype=np.float32)
    g1024 = (
        0.56 * g1024_raw
        + 0.11 * np.roll(g1024_raw, 1, axis=1)
        + 0.11 * np.roll(g1024_raw, -1, axis=1)
        + 0.11 * np.roll(g1024_raw, 1, axis=0)
        + 0.11 * np.roll(g1024_raw, -1, axis=0)
    )
    grain = np.clip(0.42 * g256 + 0.36 * g512 + 0.22 * g1024, 0.0, 1.0)

    # Fine crystalline mineral flecks (+) and micro-pores (-) at true 512/1024px sharpness
    flecks = np.clip((g1024_raw - 0.85) / 0.15, 0.0, 1.0)
    pores = np.clip((0.16 - g512) / 0.16, 0.0, 1.0) * (0.45 + 0.55 * (1.0 - g256))
    speckle = flecks - pores

    # Subtle tileable horizontal travertine/slate sedimentary bedding gently warped along X
    def _row_1d(gh: int, resample: Image.Resampling) -> np.ndarray:
        raw = rng.random((max(4, gh), 1), dtype=np.float32)
        pad = np.pad(raw, ((0, 1), (0, 0)), mode="wrap")
        im = Image.fromarray((pad * 255.0).astype(np.uint8), mode="L")
        up = im.resize((1, h + 1), resample)
        return np.asarray(up, dtype=np.float32)[:h, 0] / 255.0

    strata_1d = (
        0.26 * _row_1d(h // 2, Image.Resampling.BILINEAR)
        + 0.44 * _row_1d(h // 8, Image.Resampling.BICUBIC)
        + 0.30 * _row_1d(h // 32, Image.Resampling.BICUBIC)
    )
    warp_y = (_fbm_noise(h, w, seed + 17, octaves=3, base_grid=6) - 0.5) * 24.0
    yy_w = (np.arange(h, dtype=np.int32)[:, None] + warp_y.astype(np.int32)) % h
    bedding = strata_1d[yy_w]
    return grain, speckle, bedding


def _fine_capillary_streaks(
    h: int,
    w: int,
    seed: int,
    cols: int = 256,
    rows: int = 16,
) -> np.ndarray:
    """Delicate high-frequency vertical capillary weathering (cols=256/512, ZERO broad muddy blotches!)."""
    s1 = _streak_noise(h, w, seed, cols=cols, rows=rows)
    s2 = _streak_noise(h, w, seed + 23, cols=min(w, cols * 2), rows=min(h // 4, rows * 2))
    return np.clip(0.56 * s1 + 0.44 * s2, 0.0, 1.0)


def _ashlar_panel_fields(
    s: int,
    course_h: int = 256,
    block_w: int = 512,
    running_bond: bool = True,
    seed_salt: int = 17,
) -> dict[str, np.ndarray]:
    """Compute monumental honed Coruscant ashlar slab indices, per-slab hashes, and beveled V-groove masks."""
    yy, xx = np.mgrid[0:s, 0:s]
    row_idx = yy // course_h
    x_shifted = (xx + (row_idx % 2) * (block_w // 2)) % s if running_bond else xx
    col_idx = x_shifted // block_w
    y_local = yy % course_h
    x_local = x_shifted % block_w

    h1 = (((row_idx * 37 + col_idx * 91 + seed_salt) * 2654435761) & 0xFFFF) / 65535.0
    h2 = (((row_idx * 73 + col_idx * 149 + seed_salt * 3) * 2246822519) & 0xFFFF) / 65535.0

    dy_edge = np.minimum(y_local, course_h - 1 - y_local)
    dx_edge = np.minimum(x_local, block_w - 1 - x_local)
    d_joint = np.minimum(dy_edge, dx_edge)

    seam = d_joint < 3
    bevel_zone = (d_joint >= 3) & (d_joint < 8)
    ao_factor = 1.0 - 0.14 * np.power(np.clip(1.0 - d_joint / 13.0, 0.0, 1.0), 1.8)
    top_lip = (y_local >= 4) & (y_local <= 7) & (dx_edge >= 5)
    drip_fade = np.power(np.clip(1.0 - y_local / 30.0, 0.0, 1.0), 1.8)

    return {
        "yy": yy,
        "xx": xx,
        "y_local": y_local,
        "x_local": x_local,
        "block_hash": h1.astype(np.float32),
        "block_hash2": h2.astype(np.float32),
        "d_joint": d_joint,
        "seam": seam,
        "bevel_zone": bevel_zone,
        "ao_factor": ao_factor.astype(np.float32),
        "top_lip": top_lip,
        "drip_fade": drip_fade.astype(np.float32),
    }


def _height_to_normal(height: np.ndarray, strength: float = 2.5) -> Image.Image:
    """Convert a [0, 1] float heightmap to an OpenGL tangent-space RGB normal map."""
    gx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    gy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    nx = -gx
    ny = gy  # OpenGL +Y up
    nz = np.ones_like(height)
    length = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    r = np.clip((nx / length) * 0.5 + 0.5, 0.0, 1.0)
    g = np.clip((ny / length) * 0.5 + 0.5, 0.0, 1.0)
    b = np.clip((nz / length) * 0.5 + 0.5, 0.0, 1.0)
    rgb = np.stack([r, g, b], axis=-1)
    return Image.fromarray((rgb * 255.0).astype(np.uint8), mode="RGB")


def _save_tex(
    tex_dir: Path,
    name: str,
    img: Image.Image,
    fmt: str = "JPEG",
    quality: int = 88,
    subsampling: int | None = None,
) -> Path:
    ext = ".png" if fmt == "PNG" else ".jpg"
    path = tex_dir / f"{name}{ext}"
    if fmt == "JPEG":
        save_kw: dict = {"format": "JPEG", "quality": quality, "optimize": True}
        if subsampling is not None:
            save_kw["subsampling"] = subsampling
        img.convert("RGB").save(path, **save_kw)
    else:
        img.save(path, format="PNG", optimize=True)
    return path


class TextureLibrary:
    """Generates and caches all procedural 1024x1024 AAA film-reference PBR maps (ZERO brick lines)."""

    def __init__(self, tex_dir: Path):
        self.tex_dir = tex_dir
        self.tex_dir.mkdir(parents=True, exist_ok=True)
        self.maps: dict[str, dict[str, Path]] = {}

    def generate_all(self) -> None:
        print("[TEX] Generating 1024x1024 film-reference procedural AAA PBR texture suite...")
        self._gen_marble_cream_inlay()
        self._gen_crimson_carpet_runner()
        self._gen_red_veined_marble(scorched=False)
        self._gen_red_veined_marble(scorched=True)
        self._gen_pewter_oxidized_bronze()
        self._gen_verdigris_bevel_rim()
        self._gen_antique_statue_bronze()
        self._gen_monolithic_temple_stone()
        self._gen_temple_slate_floor()
        self._gen_jedi_banner()
        self._gen_archives_marble_floor()
        self._gen_archives_holoshelf(damaged=False)
        self._gen_archives_holoshelf(damaged=True)
        self._gen_archives_stone_charcoal()
        self._gen_archives_marble_trim()
        self._gen_amphitheater_espresso()
        self._gen_dark_cloister_stone()
        self._gen_temple_blast_door()
        self._gen_terrace_facade_stone()
        self._gen_terrace_landing_pad()
        self._gen_coruscant_tower_atlas()
        self._gen_coruscant_storm_sky()
        self._gen_council_skyline_panorama()
        self._gen_cloud_mist_band()
        self._gen_temple_ziggurat_burning()
        self._gen_rose_window_moonlight()
        self._gen_holomap_globe_tex()
        self._gen_fire_smoke_plume()
        self._gen_volumetric_beam_tex()
        self._gen_hangar_magfield()
        print(f"[TEX] Generated {len(self.maps)} film-reference PBR texture sets.")

    def _gen_marble_cream_inlay(self) -> None:
        """Ref #16 & #17 crisp honed Coruscant travertine slabs with 1024px micro-grain & cool-bronze floor inlays."""
        S = 1024
        n1 = _fbm_noise(S, S, 101, 4, 8)
        grain, speckle, bedding = _micro_grain(S, S, 104)
        yy, xx = np.mgrid[0:S, 0:S]
        vein = np.sin((xx * 0.014 + yy * 0.009) + n1 * 5.2 + bedding * 1.4)
        vein = np.power(np.abs(vein), 0.44)
        # Warm honed golden-beige Coruscant travertine with crisp micro-pores & calcite grain
        r = 0.555 + 0.105 * vein + 0.028 * (grain - 0.5) + 0.018 * (bedding - 0.5) + 0.020 * speckle
        g = 0.458 + 0.088 * vein + 0.024 * (grain - 0.5) + 0.015 * (bedding - 0.5) + 0.017 * speckle
        b = 0.340 + 0.068 * vein + 0.020 * (grain - 0.5) + 0.012 * (bedding - 0.5) + 0.014 * speckle
        hmap = 0.54 + 0.036 * (grain - 0.5) + 0.024 * speckle + 0.018 * (bedding - 0.5)
        # Crisp beveled monumental 512px slab expansion joints + tight smooth AO
        dx_e = np.minimum(xx % 512, 511 - (xx % 512))
        dy_e = np.minimum(yy % 512, 511 - (yy % 512))
        d_j = np.minimum(dx_e, dy_e)
        seam = d_j < 3
        bev = (d_j >= 3) & (d_j < 8)
        ao = 1.0 - 0.13 * np.power(np.clip(1.0 - d_j / 12.0, 0.0, 1.0), 1.8)
        r *= ao; g *= ao; b *= ao
        r[seam] *= 0.50; g[seam] *= 0.48; b[seam] *= 0.46
        hmap[bev] -= (8.0 - d_j[bev]) * 0.044
        hmap[seam] -= 0.32
        # Subtle Ref #16/#17 cool pewter-slate geometric floor inlay border + elongated center bar motif
        lx = xx % 512
        ly = yy % 512
        inlay = ((np.abs(lx - 42) < 4) | (np.abs(lx - 470) < 4)) & (ly > 36) & (ly < 476)
        inlay |= ((np.abs(ly - 42) < 4) | (np.abs(ly - 470) < 4)) & (lx > 36) & (lx < 476)
        med = (np.abs(lx - 256) < 16) & (ly > 140) & (ly < 372)
        med |= (np.hypot(lx - 256, ly - 140) < 28) | (np.hypot(lx - 256, ly - 372) < 28)
        r[inlay] = 0.25 + 0.02 * (grain[inlay] - 0.5)
        g[inlay] = 0.24 + 0.02 * (grain[inlay] - 0.5)
        b[inlay] = 0.25 + 0.02 * (grain[inlay] - 0.5)
        r[med] = 0.28 + 0.03 * (grain[med] - 0.5)
        g[med] = 0.29 + 0.03 * (grain[med] - 0.5)
        b[med] = 0.33 + 0.03 * (grain[med] - 0.5)
        hmap[inlay | med] -= 0.14

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        # Natural honed travertine wear variation (worn smooth walkways vs matte mineral grain & dusty grout)
        wear_pat = _fbm_noise(S, S, 188, 4, 6)
        rough = np.clip(0.32 + 0.18 * (1.0 - vein) + 0.14 * wear_pat + 0.10 * (1.0 - grain) + 0.22 * seam, 0.24, 0.76)
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.0)
        self.maps["marble_cream"] = {
            "albedo": _save_tex(self.tex_dir, "marble_cream_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "marble_cream_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "marble_cream_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_crimson_carpet_runner(self) -> None:
        """Ref #16 & #17 weathered terracotta-crimson ceremonial wool runner with dark borders & corner arcs."""
        S = 1024
        n1 = _fbm_noise(S, S, 201, 5, 12)
        n2 = _fbm_noise(S, S, 202, 5, 32)
        yy, xx = np.mgrid[0:S, 0:S]
        # Fine woven textile micro-grain + subtle foot-traffic wear along center
        weave = 0.5 + 0.28 * np.sin(xx * 1.15) * np.sin(yy * 1.15)
        wear = np.exp(-((xx - S * 0.5) / (S * 0.28)) ** 2) * 0.045 * n1
        r = 0.30 + 0.08 * n1 + 0.03 * weave - 0.03 * n2 + wear
        g = 0.082 + 0.028 * n1 + 0.012 * weave - 0.01 * n2 + wear * 0.45
        b = 0.062 + 0.020 * n1 + 0.008 * weave + wear * 0.35
        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        draw = ImageDraw.Draw(albedo)
        # Rich dark espresso-burgundy outer border bands & subtle inlaid bronze threads (Ref #17!)
        draw.rectangle([28, 0, 56, S], fill=(42, 16, 12))
        draw.rectangle([S - 56, 0, S - 28, S], fill=(42, 16, 12))
        draw.rectangle([68, 0, 78, S], fill=(82, 34, 22))
        draw.rectangle([S - 78, 0, S - 68, S], fill=(82, 34, 22))
        draw.rectangle([86, 0, 92, S], fill=(108, 66, 36))
        draw.rectangle([S - 92, 0, S - 86, S], fill=(108, 66, 36))
        # Subtle geometric circular corner medallion arcs & dark center rectangles (exact Ref #17!)
        for y0 in (0, 512):
            draw.line([68, y0 + 14, S - 68, y0 + 14], fill=(48, 16, 12), width=8)
            for cx in (122, S - 122):
                draw.arc([cx - 52, y0 + 14, cx + 52, y0 + 118], 0, 360, fill=(52, 18, 13), width=8)
            # Weathered dark crimson elongated center runner panel (Ref #17!)
            draw.rectangle([466, y0 + 130, 558, y0 + 382], fill=(54, 15, 11))
            draw.rectangle([476, y0 + 142, 548, y0 + 370], outline=(76, 26, 18), width=4)

        # Blend fine weathering dust over drawn lines so it feels genuinely woven & walked on
        alb_arr = np.asarray(albedo, dtype=np.float32) / 255.0
        alb_arr = np.clip(alb_arr * (0.86 + 0.24 * n2[:, :, None]), 0.0, 1.0)
        albedo = Image.fromarray((alb_arr * 255).astype(np.uint8))

        hmap = 0.5 + 0.16 * weave + 0.08 * n2
        rough = np.clip(0.72 + 0.16 * n1 - 0.06 * wear, 0.60, 0.92)
        norm_img = _height_to_normal(hmap, 2.4).resize((512, 512), Image.Resampling.LANCZOS)
        self.maps["crimson_carpet"] = {
            "albedo": _save_tex(self.tex_dir, "crimson_carpet_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "crimson_carpet_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, "crimson_carpet_nrm", norm_img, fmt="PNG"),
        }

    def _gen_red_veined_marble(self, scorched: bool = False) -> None:
        """Ref #17 deep dark crimson-burgundy veined porphyry marble for ALL hero Grand Hall columns."""
        S = 1024
        seed_off = 350 if scorched else 300
        n1 = _fbm_noise(S, S, seed_off + 1, 5, 8)
        n2 = _fbm_noise(S, S, seed_off + 2, 5, 24)
        n3 = _fbm_noise(S, S, seed_off + 3, 4, 48)
        yy, xx = np.mgrid[0:S, 0:S]
        v1 = np.abs(np.sin((xx * 0.011 - yy * 0.008) + n1 * 10.5))
        v2 = np.abs(np.sin((xx * 0.022 + yy * 0.017) + n2 * 7.5))
        # High-frequency pale mineral fissures & dark oxblood porphyry depth (exact Ref #17!)
        vein_pale = np.clip(1.0 - np.power(v1, 0.16), 0.0, 1.0)
        vein_fine = np.clip(1.0 - np.power(v2, 0.18), 0.0, 1.0)
        base_r = 0.25 + 0.15 * n1 + 0.05 * n3
        base_g = 0.065 + 0.045 * n1 + 0.02 * n3
        base_b = 0.058 + 0.038 * n1 + 0.02 * n3
        r = base_r * (1.0 - 0.35 * vein_fine) + 0.44 * vein_pale * (0.55 + 0.45 * n2)
        g = base_g * (1.0 - 0.35 * vein_fine) + 0.39 * vein_pale * (0.55 + 0.45 * n2)
        b = base_b * (1.0 - 0.35 * vein_fine) + 0.35 * vein_pale * (0.55 + 0.45 * n2)
        # Subtle mineral grey-rose mottling
        mottle = np.clip((n2 - 0.58) * 2.2, 0.0, 1.0)
        r = r * (1.0 - 0.25 * mottle) + 0.34 * mottle * 0.25
        g = g * (1.0 - 0.25 * mottle) + 0.28 * mottle * 0.25
        b = b * (1.0 - 0.25 * mottle) + 0.26 * mottle * 0.25

        rough = np.clip(0.20 + 0.18 * vein_fine + 0.10 * n2, 0.14, 0.50)
        hmap = 0.50 + 0.12 * n3 - 0.14 * vein_fine

        if scorched:
            # Localized Order 66 carbon blaster/fire scorch patches WITHOUT changing material to bricks!
            scorch_n = _fbm_noise(S, S, 399, 4, 6)
            scorch_mask = np.clip((scorch_n - 0.46) * 3.0, 0.0, 1.0)
            r = r * (1.0 - 0.78 * scorch_mask) + 0.025 * scorch_mask
            g = g * (1.0 - 0.80 * scorch_mask) + 0.022 * scorch_mask
            b = b * (1.0 - 0.80 * scorch_mask) + 0.024 * scorch_mask
            rough = np.clip(rough + 0.42 * scorch_mask, 0.16, 0.88)
            hmap -= 0.12 * scorch_mask

        key = "red_marble_scorched" if scorched else "red_marble"
        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        norm_img = _height_to_normal(hmap, 2.8).resize((512, 512), Image.Resampling.LANCZOS)
        self.maps[key] = {
            "albedo": _save_tex(self.tex_dir, f"{key}_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, f"{key}_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, f"{key}_nrm", norm_img, fmt="PNG"),
        }

    def _gen_pewter_oxidized_bronze(self) -> None:
        """
        Ref #16 & #17 sleek dark brushed pewter / gunmetal-steel / aged oxidized dark bronze!
        Base RGB ~(0.22, 0.20, 0.18), metallic 0.85+, brushed horizontal grain, subtle dark oil crevices.
        Catches dramatic warm golden specular reflections from the collar sconces!
        """
        S = 1024
        n1 = _fbm_noise(S, S, 401, 5, 8)
        n2 = _fbm_noise(S, S, 402, 5, 24)
        # Fine horizontal lathe-brushed steel/pewter grain
        brush_raw = _fbm_noise(S, 64, 403, 4, 8)
        brush = np.asarray(Image.fromarray((brush_raw * 255).astype(np.uint8)).resize((S, S), Image.Resampling.BILINEAR)) / 255.0
        yy, xx = np.mgrid[0:S, 0:S]
        # Dark brushed gunmetal-pewter with rich burnished bronze-steel reflection tint (Ref #17!)
        r = 0.21 + 0.09 * brush + 0.06 * n1 - 0.03 * n2
        g = 0.19 + 0.08 * brush + 0.052 * n1 - 0.025 * n2
        b = 0.17 + 0.07 * brush + 0.044 * n1 - 0.020 * n2
        # Subtle worn burnished highlights & dark recessed lathe grooves
        hmap = 0.50 + 0.12 * brush + 0.08 * n2
        for yline in (128, 384, 640, 896):
            m = np.abs(yy - yline) < 4
            m_ao = np.abs(yy - yline) < 12
            r[m_ao] *= 0.82; g[m_ao] *= 0.82; b[m_ao] *= 0.82
            r[m] *= 0.42; g[m] *= 0.42; b[m] *= 0.42
            hmap[m] -= 0.40

        # Subtle micro-scratches for photoreal metallic breakup
        rng = np.random.default_rng(409)
        scratch = np.zeros((S, S), dtype=np.float32)
        for _ in range(140):
            sy = int(rng.integers(0, S))
            sx0 = int(rng.integers(0, S - 80))
            slen = int(rng.integers(30, 140))
            scratch[sy : min(S, sy + 2), sx0 : min(S, sx0 + slen)] = rng.uniform(0.05, 0.14)
        r += scratch * 0.65; g += scratch * 0.60; b += scratch * 0.52

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(0.24 + 0.18 * (1.0 - brush) + 0.10 * n2 - 0.12 * scratch, 0.18, 0.50)
        metal = np.clip(0.86 + 0.08 * brush - 0.10 * n2, 0.72, 0.95)
        norm_img = _height_to_normal(hmap, 3.0).resize((512, 512), Image.Resampling.LANCZOS)
        self.maps["bronze_gold"] = {
            "albedo": _save_tex(self.tex_dir, "pewter_bronze_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "pewter_bronze_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "metallic": _save_tex(self.tex_dir, "pewter_bronze_met", Image.fromarray((metal * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, "pewter_bronze_nrm", norm_img, fmt="PNG"),
        }

    def _gen_verdigris_bevel_rim(self) -> None:
        """Ref #17 subtle muted teal-blue-slate oxidized patina reserved ONLY for the thin spiral collar bevel rim!"""
        S = 512
        n1 = _fbm_noise(S, S, 431, 5, 10)
        n2 = _fbm_noise(S, S, 432, 4, 24)
        # Muted oxidized slate-teal blended over dark pewter metal
        pat = np.clip(0.35 + 0.65 * n1, 0.0, 1.0)
        r = 0.20 * (1.0 - pat) + 0.16 * pat + 0.04 * n2
        g = 0.19 * (1.0 - pat) + 0.27 * pat + 0.04 * n2
        b = 0.18 * (1.0 - pat) + 0.30 * pat + 0.05 * n2
        rough = np.clip(0.34 + 0.24 * pat + 0.08 * n2, 0.26, 0.66)
        metal = np.clip(0.76 - 0.32 * pat, 0.35, 0.84)
        hmap = 0.5 + 0.15 * n2
        self.maps["verdigris_rim"] = {
            "albedo": _save_tex(self.tex_dir, "verdigris_rim_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8)), quality=88),
            "roughness": _save_tex(self.tex_dir, "verdigris_rim_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "metallic": _save_tex(self.tex_dir, "verdigris_rim_met", Image.fromarray((metal * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, "verdigris_rim_nrm", _height_to_normal(hmap, 2.4), fmt="PNG"),
        }

    def _gen_antique_statue_bronze(self) -> None:
        """Ref #11 & #16 rich museum-grade antique warm dark bronze for Jedi Master statues & Archives busts."""
        S = 512
        n1 = _fbm_noise(S, S, 451, 5, 10)
        n2 = _fbm_noise(S, S, 452, 4, 24)
        r = 0.26 + 0.14 * n1 + 0.04 * n2
        g = 0.18 + 0.10 * n1 + 0.03 * n2
        b = 0.10 + 0.06 * n1 + 0.02 * n2
        rough = np.clip(0.24 + 0.22 * (1.0 - n1) + 0.08 * n2, 0.18, 0.52)
        metal = np.clip(0.84 + 0.08 * n1, 0.72, 0.94)
        hmap = 0.5 + 0.12 * n2
        self.maps["antique_bronze"] = {
            "albedo": _save_tex(self.tex_dir, "antique_bronze_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8)), quality=88),
            "roughness": _save_tex(self.tex_dir, "antique_bronze_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "metallic": _save_tex(self.tex_dir, "antique_bronze_met", Image.fromarray((metal * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, "antique_bronze_nrm", _height_to_normal(hmap, 2.2), fmt="PNG"),
        }

    def _gen_monolithic_temple_stone(self) -> None:
        """
        AAA Episode III monumental honed Coruscant travertine ashlar wall panels (ZERO bricks, ZERO blurry smears!).
        Large running-bond slabs (256x512px) with per-slab tonal variation, per-slab sedimentary veining,
        razor-sharp beveled V-groove reveal seams, true 256/512/1024px mineral micro-grain, and full 1024px normal map.
        """
        S = 1024
        n_broad = _fbm_noise(S, S, 511, octaves=4, base_grid=6)
        grain, speckle, bedding = _micro_grain(S, S, 514)
        cap = _fine_capillary_streaks(S, S, 513, cols=256, rows=16)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=512, running_bond=True, seed_salt=19)

        # Per-slab independent sedimentary bedding phase so veins terminate cleanly at beveled ashlar joints!
        slab_shift = (ash["block_hash2"] * 420.0).astype(np.int32)
        bedding_slab = bedding[(ash["yy"] + slab_shift) % S, ash["xx"]]

        # Subtle monumental per-slab mineral tonal shift (±4.5%) + delicate warm/cool drift
        tone = 0.955 + 0.090 * ash["block_hash"]
        warm_shift = (ash["block_hash2"] - 0.5) * 0.016

        # Honed Coruscant warm-taupe sandstone-travertine (zero blurry blotches!)
        base_mod = 0.022 * (n_broad - 0.5) + 0.024 * (grain - 0.5) + 0.022 * (bedding_slab - 0.5) + 0.024 * speckle
        r = (0.310 + warm_shift + base_mod) * tone
        g = (0.260 + 0.4 * warm_shift + base_mod * 0.88) * tone
        b = (0.208 - 0.6 * warm_shift + base_mod * 0.74) * tone

        # Delicate fine capillary weathering strictly directly beneath horizontal joints (never wall-wide smears!)
        drip = ash["drip_fade"] * (0.35 + 0.65 * (1.0 - cap))
        r *= 1.0 - 0.075 * drip
        g *= 1.0 - 0.075 * drip
        b *= 1.0 - 0.070 * drip

        # Razor-sharp beveled V-groove reveal seams + smooth tight crevice AO + subtle upper-lip light catch
        hmap = (
            0.55
            + 0.036 * (grain - 0.5)
            + 0.026 * (bedding_slab - 0.5)
            + 0.024 * speckle
            + 0.018 * (ash["block_hash"] - 0.5)
        )
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.048
        hmap[seam] -= 0.36

        top_lip = ash["top_lip"]
        r[top_lip] *= 1.065; g[top_lip] *= 1.065; b[top_lip] *= 1.055
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.44; g[seam] *= 0.43; b[seam] *= 0.43

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(
            0.40 + 0.06 * (ash["block_hash2"] - 0.5) + 0.11 * (1.0 - grain) - 0.05 * speckle + 0.06 * drip + 0.20 * seam,
            0.30,
            0.76,
        )
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.2)
        self.maps["monolithic_warm"] = {
            "albedo": _save_tex(self.tex_dir, "monolithic_warm_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "monolithic_warm_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "monolithic_warm_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_temple_slate_floor(self) -> None:
        """Dark honed slate-marble side-aisle & foyer floor with crisp 256px slabs, 1024px grain & bronze medallions."""
        S = 1024
        n_broad = _fbm_noise(S, S, 501, 4, 8)
        grain, speckle, bedding = _micro_grain(S, S, 504)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=256, running_bond=False, seed_salt=31)
        yy, xx = ash["yy"], ash["xx"]

        slab_shift = (ash["block_hash2"] * 340.0).astype(np.int32)
        bedding_slab = bedding[(yy + slab_shift) % S, xx]
        tone = 0.965 + 0.070 * ash["block_hash"]

        m_var = 0.016 * (n_broad - 0.5) + 0.020 * (grain - 0.5) + 0.014 * (bedding_slab - 0.5) + 0.020 * speckle
        r = (0.165 + m_var) * tone
        g = (0.160 + m_var) * tone
        b = (0.172 + m_var * 1.05) * tone

        hmap = 0.54 + 0.032 * (grain - 0.5) + 0.020 * speckle + 0.014 * (bedding_slab - 0.5)
        bev = ash["bevel_zone"]
        tile = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.042
        hmap[tile] -= 0.30
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[tile] *= 0.46; g[tile] *= 0.46; b[tile] *= 0.46

        dist = np.hypot(xx - 512, yy - 512)
        ring = ((dist > 330) & (dist < 354)) | ((dist > 192) & (dist < 208))
        r[ring] = 0.25 + 0.02 * (grain[ring] - 0.5)
        g[ring] = 0.21 + 0.02 * (grain[ring] - 0.5)
        b[ring] = 0.16 + 0.015 * (grain[ring] - 0.5)
        hmap[ring] -= 0.14

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        # Realistic honed Coruscant basalt/slate roughness: worn foot-traffic polish vs dusty matte stone & mortar joints!
        rough = np.clip(0.36 + 0.22 * (1.0 - n_broad) + 0.12 * (1.0 - grain) + 0.08 * (ash["block_hash2"] - 0.5) + 0.24 * tile, 0.28, 0.82)
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.0)
        self.maps["slate_floor"] = {
            "albedo": _save_tex(self.tex_dir, "slate_floor_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "slate_floor_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "slate_floor_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_jedi_banner(self) -> None:
        W, H = 512, 1024
        n1 = _fbm_noise(H, W, 601, 4, 8)
        yy, xx = np.mgrid[0:H, 0:W]
        fold = 0.5 + 0.5 * np.sin(xx * 0.045 + n1 * 1.4)
        # Deep dignified midnight-indigo silk (less saturated/bright so it blends photorealistically!)
        r = 0.055 + 0.035 * fold + 0.02 * n1
        g = 0.085 + 0.048 * fold + 0.02 * n1
        b = 0.19 + 0.095 * fold + 0.035 * n1
        rgb = (np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8)
        img = Image.fromarray(rgb, mode="RGB").convert("RGBA")
        draw = ImageDraw.Draw(img)

        gold = (165, 132, 72, 255)
        light_gold = (205, 186, 142, 255)
        draw.rectangle([22, 0, 38, H], fill=gold)
        draw.rectangle([W - 38, 0, W - 22, H], fill=gold)
        draw.rectangle([48, 0, 54, H], fill=light_gold)
        draw.rectangle([W - 54, 0, W - 48, H], fill=light_gold)
        draw.rectangle([22, 26, W - 22, 46], fill=gold)

        cx, cy = W // 2, int(H * 0.44)
        for rad, w_px in ((158, 12), (132, 9), (106, 7)):
            draw.arc([cx - rad, cy - rad, cx + rad, cy + rad], 130, 245, fill=light_gold, width=w_px)
            draw.arc([cx - rad, cy - rad, cx + rad, cy + rad], -65, 50, fill=light_gold, width=w_px)
        for side in (-1, 1):
            for k in range(3):
                y_off = -75 + k * 42
                pts = [
                    (cx + side * (78 + k * 14), cy + y_off),
                    (cx + side * (162 - k * 8), cy + y_off - 45),
                    (cx + side * (120 - k * 8), cy + y_off + 14),
                ]
                draw.polygon(pts, fill=light_gold)
        draw.polygon([(cx, cy - 175), (cx + 18, cy + 125), (cx, cy + 155), (cx - 18, cy + 125)], fill=light_gold)
        for dx, dy in ((0, -68), (68, 0), (0, 68), (-68, 0)):
            draw.polygon(
                [(cx + dx, cy + dy), (cx + dy * 0.22, cy - dx * 0.22), (cx - dy * 0.22, cy + dx * 0.22)],
                fill=gold,
            )
        draw.ellipse([cx - 24, cy - 24, cx + 24, cy + 24], fill=light_gold)

        alpha = np.full((H, W), 255, dtype=np.uint8)
        for x in range(W):
            cut = int(H - 55 - 45 * abs(math.sin(x * 0.045)) - 35 * n1[H - 1, x])
            v_cut = int(H - 125 + abs(x - W * 0.5) * 0.35)
            limit = min(cut, v_cut)
            alpha[limit:, x] = 0
        img.putalpha(Image.fromarray(alpha, mode="L"))

        hmap = 0.5 + 0.22 * fold + 0.06 * n1
        self.maps["jedi_banner"] = {
            "albedo": _save_tex(self.tex_dir, "jedi_banner_alb", img, fmt="PNG"),
            "normal": _save_tex(self.tex_dir, "jedi_banner_nrm", _height_to_normal(hmap, 2.0), fmt="PNG"),
        }

    def _gen_archives_marble_floor(self) -> None:
        """
        Ref #11 & #12 sleek glossy polished cream-ivory & muted cool-slate geometric inlaid marble bands!
        ZERO loud diner checkerboard! Mirror-like roughness 0.12-0.22 catching cyan holoshelf reflections!
        """
        S = 1024
        n1 = _fbm_noise(S, S, 701, 5, 10)
        n2 = _fbm_noise(S, S, 702, 5, 24)
        yy, xx = np.mgrid[0:S, 0:S]
        vein = np.power(np.abs(np.sin((xx * 0.012 + yy * 0.010) + n1 * 6.0)), 0.45)

        # Pale honed cream-ivory marble base (Ref #11 & #12!)
        r = 0.54 + 0.08 * vein + 0.04 * n2
        g = 0.52 + 0.08 * vein + 0.04 * n2
        b = 0.48 + 0.07 * vein + 0.04 * n2

        # Sleek geometric cool-slate architectural band inlays (NO loud 1x1 checkerboard!)
        band_slate = (yy < 136) | (yy > S - 136)
        # Subtle muted warm-grey cross-stripe bands
        band_warm = ((xx % 512) < 92) & (~band_slate)
        r[band_slate] = 0.19 + 0.04 * n1[band_slate] + 0.02 * vein[band_slate]
        g[band_slate] = 0.20 + 0.04 * n1[band_slate] + 0.02 * vein[band_slate]
        b[band_slate] = 0.22 + 0.045 * n1[band_slate] + 0.02 * vein[band_slate]

        r[band_warm] = 0.36 + 0.05 * vein[band_warm]
        g[band_warm] = 0.35 + 0.05 * vein[band_warm]
        b[band_warm] = 0.33 + 0.045 * vein[band_warm]

        # Fine architectural hairline inlay seams
        seam = (xx % 256 < 3) | (yy % 256 < 3) | (np.abs(yy - 136) < 4) | (np.abs(yy - (S - 136)) < 4)
        grain, speckle, _ = _micro_grain(S, S, 704)
        r += 0.015 * (grain - 0.5) + 0.010 * speckle
        g += 0.015 * (grain - 0.5) + 0.010 * speckle
        b += 0.014 * (grain - 0.5) + 0.010 * speckle
        r[seam] *= 0.55; g[seam] *= 0.55; b[seam] *= 0.55
        hmap = 0.50 + 0.022 * (grain - 0.5) + 0.014 * speckle
        hmap[seam] -= 0.24

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        # Ultra-sleek glossy polished marble (0.12 - 0.22) for crisp cyan shelf & lamp reflections!
        rough = np.clip(0.13 + 0.05 * n1 + 0.04 * (1.0 - vein) + 0.03 * (1.0 - grain) + 0.22 * seam, 0.11, 0.42)
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 2.2)
        self.maps["archives_floor"] = {
            "albedo": _save_tex(self.tex_dir, "archives_floor_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "archives_floor_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "archives_floor_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_archives_holoshelf(self, damaged: bool) -> None:
        """Refs #10, #11, #12 ultra-dense multi-row luminous turquoise/cobalt/white glowing holobook stacks."""
        S = 1024 if not damaged else 512
        rng = np.random.default_rng(802 if damaged else 801)
        alb = np.full((S, S, 3), 16, dtype=np.float32)
        emi = np.zeros((S, S, 3), dtype=np.float32)
        hmap = np.full((S, S), 0.5, dtype=np.float32)

        # Ultra-dense vertical micro-book spines matching Ref #11 & #12!
        rows = 16 if not damaged else 12
        cols = 5 if not damaged else 4
        row_h = S // rows
        col_w = S // cols
        bar_per_col = 20 if not damaged else 14

        for r_i in range(rows):
            shelf_bar = max(4, row_h // 7)
            y0 = r_i * row_h + shelf_bar
            y1 = (r_i + 1) * row_h - max(2, shelf_bar // 2)
            # Dark brushed steel horizontal shelf divider
            alb[r_i * row_h : y0, :] = [22, 26, 32]
            hmap[r_i * row_h : y0, :] = 0.90
            for c_i in range(cols):
                x_base = c_i * col_w
                mull = max(5, col_w // 16)
                alb[:, x_base : x_base + mull] = [20, 24, 30]
                hmap[:, x_base : x_base + mull] = 0.92
                inner_w = col_w - mull * 2
                bw = max(2, inner_w // bar_per_col)
                # Subtle cluster brightness per shelf section (Ref #12 organic glowing patches!)
                cluster_pwr = rng.uniform(0.65, 1.15)
                for b_i in range(bar_per_col):
                    bx0 = x_base + mull + b_i * bw + 1
                    bx1 = min(x_base + col_w - mull, bx0 + max(1, bw - 2))
                    if bx1 <= bx0:
                        continue
                    if damaged:
                        if rng.random() > 0.07:
                            alb[y0:y1, bx0:bx1] = [10, 12, 16]
                            hmap[y0:y1, bx0:bx1] = 0.22
                            continue
                        pwr = rng.uniform(0.22, 0.58)
                    else:
                        if rng.random() < 0.14:
                            alb[y0:y1, bx0:bx1] = [12, 20, 28]
                            hmap[y0:y1, bx0:bx1] = 0.28
                            continue
                        pwr = rng.uniform(0.35, 1.0) * cluster_pwr
                    # Varying spine heights inside each shelf cell!
                    top_pad = int(rng.integers(0, max(1, (y1 - y0) // 5)))
                    yy0 = y0 + top_pad
                    hue_mix = rng.random()
                    if hue_mix > 0.84:
                        col_rgb = np.array([205, 250, 255], dtype=np.float32) * min(1.15, pwr)
                    elif hue_mix > 0.38:
                        col_rgb = np.array([34, 212, 232], dtype=np.float32) * min(1.15, pwr)
                    else:
                        col_rgb = np.array([18, 128, 224], dtype=np.float32) * min(1.15, pwr)
                    cell_h = max(1, y1 - yy0)
                    grad = np.sin(np.linspace(0.2, math.pi - 0.2, cell_h))[:, None, None]
                    glow = col_rgb[None, None, :] * (0.62 + 0.38 * grad)
                    alb[yy0:y1, bx0:bx1] = np.clip(glow * 0.55 + 16, 0, 255)
                    emi[yy0:y1, bx0:bx1] = np.clip(glow, 0, 255)
                    hmap[yy0:y1, bx0:bx1] = 0.36

        alb_img = Image.fromarray(alb.astype(np.uint8))
        emi_img = Image.fromarray(emi.astype(np.uint8))
        if not damaged:
            bloom = emi_img.filter(ImageFilter.GaussianBlur(radius=3))
            emi_arr = np.clip(np.asarray(emi_img, np.float32) + np.asarray(bloom, np.float32) * 0.42, 0, 255)
            emi_img = Image.fromarray(emi_arr.astype(np.uint8))
        rgh = np.where(hmap > 0.75, 0.36, 0.16)
        key = "holoshelf_damaged" if damaged else "holoshelf_lit"
        norm_img = _height_to_normal(hmap, 3.0).resize((512, 512), Image.Resampling.LANCZOS)
        self.maps[key] = {
            "albedo": _save_tex(self.tex_dir, f"{key}_alb", alb_img, quality=88),
            "emissive": _save_tex(self.tex_dir, f"{key}_emi", emi_img, quality=88),
            "roughness": _save_tex(self.tex_dir, f"{key}_rgh", Image.fromarray((rgh * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, f"{key}_nrm", norm_img, fmt="PNG"),
        }

    def _gen_archives_stone_charcoal(self) -> None:
        """
        AAA Refs #11 & #12 monumental dark charcoal-slate honed ashlar panels (ZERO bricks, ZERO blurry smears!).
        Crisp beveled architectural reveals, fine 1024px slate mineral micro-grain & subtle veined stratification.
        """
        S = 1024
        n_broad = _fbm_noise(S, S, 901, octaves=4, base_grid=6)
        grain, speckle, bedding = _micro_grain(S, S, 904)
        cap = _fine_capillary_streaks(S, S, 903, cols=256, rows=16)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=512, running_bond=True, seed_salt=43)

        slab_shift = (ash["block_hash2"] * 380.0).astype(np.int32)
        bedding_slab = bedding[(ash["yy"] + slab_shift) % S, ash["xx"]]
        tone = 0.955 + 0.090 * ash["block_hash"]

        m_var = 0.014 * (n_broad - 0.5) + 0.016 * (grain - 0.5) + 0.015 * (bedding_slab - 0.5) + 0.016 * speckle
        r = (0.106 + m_var) * tone
        g = (0.112 + m_var * 1.03) * tone
        b = (0.126 + m_var * 1.08) * tone

        drip = ash["drip_fade"] * (0.30 + 0.70 * (1.0 - cap))
        r *= 1.0 - 0.055 * drip
        g *= 1.0 - 0.055 * drip
        b *= 1.0 - 0.050 * drip

        hmap = (
            0.55
            + 0.032 * (grain - 0.5)
            + 0.022 * (bedding_slab - 0.5)
            + 0.020 * speckle
            + 0.016 * (ash["block_hash"] - 0.5)
        )
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.046
        hmap[seam] -= 0.34

        top_lip = ash["top_lip"]
        r[top_lip] *= 1.07; g[top_lip] *= 1.07; b[top_lip] *= 1.08
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.44; g[seam] *= 0.44; b[seam] *= 0.45

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(
            0.36 + 0.06 * (ash["block_hash2"] - 0.5) + 0.11 * (1.0 - grain) - 0.04 * speckle + 0.05 * drip + 0.18 * seam,
            0.26,
            0.70,
        )
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.0)
        self.maps["archives_stone"] = {
            "albedo": _save_tex(self.tex_dir, "archives_stone_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "archives_stone_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "archives_stone_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_archives_marble_trim(self) -> None:
        """Refs #11 & #12 smooth honed warm-ivory / pale pearl-grey marble for pedestals, balusters & reading tables."""
        S = 512
        n1 = _fbm_noise(S, S, 941, 4, 8)
        n2 = _fbm_noise(S, S, 942, 4, 20)
        yy, xx = np.mgrid[0:S, 0:S]
        vein = np.power(np.abs(np.sin((xx * 0.018 + yy * 0.014) + n1 * 5.5)), 0.45)
        r = 0.48 + 0.10 * vein + 0.04 * n2
        g = 0.47 + 0.10 * vein + 0.04 * n2
        b = 0.44 + 0.09 * vein + 0.04 * n2
        rough = np.clip(0.22 + 0.14 * (1.0 - vein) + 0.08 * n2, 0.16, 0.46)
        hmap = 0.50 + 0.06 * n2
        self.maps["archives_trim"] = {
            "albedo": _save_tex(self.tex_dir, "archives_trim_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8)), quality=88),
            "roughness": _save_tex(self.tex_dir, "archives_trim_rgh", Image.fromarray((rough * 255).astype(np.uint8), mode="L"), quality=86),
            "normal": _save_tex(self.tex_dir, "archives_trim_nrm", _height_to_normal(hmap, 1.8), fmt="PNG"),
        }

    def _gen_amphitheater_espresso(self) -> None:
        """
        AAA Ref #8 Panel 1 sleek honed dark warm-espresso / charcoal-bronze curved amphitheater stone panels!
        Crisp recessed vertical & horizontal beveled reveals, subtle bronze-tinted mineral sheen, fine 1024px grain,
        ZERO blurry smudge smears!
        """
        S = 1024
        n_broad = _fbm_noise(S, S, 971, octaves=4, base_grid=6)
        grain, speckle, bedding = _micro_grain(S, S, 974)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=512, running_bond=False, seed_salt=59)

        slab_shift = (ash["block_hash2"] * 410.0).astype(np.int32)
        bedding_slab = bedding[(ash["yy"] + slab_shift) % S, ash["xx"]]
        tone = 0.960 + 0.080 * ash["block_hash"]

        # Sleek dark warm-espresso with subtle burnished bronze-mineral flecks
        m_var = 0.014 * (n_broad - 0.5) + 0.017 * (grain - 0.5) + 0.014 * (bedding_slab - 0.5) + 0.018 * speckle
        r = (0.152 + m_var * 1.15) * tone
        g = (0.111 + m_var * 0.88) * tone
        b = (0.086 + m_var * 0.70) * tone

        hmap = (
            0.55
            + 0.028 * (grain - 0.5)
            + 0.018 * (bedding_slab - 0.5)
            + 0.018 * speckle
            + 0.014 * (ash["block_hash"] - 0.5)
        )
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.048
        hmap[seam] -= 0.36

        top_lip = ash["top_lip"]
        r[top_lip] *= 1.08; g[top_lip] *= 1.07; b[top_lip] *= 1.06
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.42; g[seam] *= 0.42; b[seam] *= 0.42

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(
            0.27 + 0.05 * (ash["block_hash2"] - 0.5) + 0.10 * (1.0 - grain) - 0.05 * speckle + 0.18 * seam,
            0.20,
            0.56,
        )
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.0)
        self.maps["amphitheater_espresso"] = {
            "albedo": _save_tex(self.tex_dir, "amph_espresso_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "amph_espresso_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "amph_espresso_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_dark_cloister_stone(self) -> None:
        """AAA Refs #4 & #5 crisp monolithic honed dark Coruscant basalt ashlar slabs (ZERO blurry grey smudges!)."""
        S = 1024
        n_broad = _fbm_noise(S, S, 1001, octaves=4, base_grid=6)
        grain, speckle, bedding = _micro_grain(S, S, 1004)
        cap = _fine_capillary_streaks(S, S, 1003, cols=256, rows=16)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=512, running_bond=True, seed_salt=71)

        slab_shift = (ash["block_hash2"] * 360.0).astype(np.int32)
        bedding_slab = bedding[(ash["yy"] + slab_shift) % S, ash["xx"]]
        tone = 0.955 + 0.090 * ash["block_hash"]

        m_var = 0.010 * (n_broad - 0.5) + 0.015 * (grain - 0.5) + 0.012 * (bedding_slab - 0.5) + 0.018 * speckle
        r = (0.068 + m_var) * tone
        g = (0.070 + m_var) * tone
        b = (0.078 + m_var * 1.06) * tone

        drip = ash["drip_fade"] * (0.30 + 0.70 * (1.0 - cap))
        r *= 1.0 - 0.055 * drip
        g *= 1.0 - 0.055 * drip
        b *= 1.0 - 0.050 * drip

        hmap = (
            0.55
            + 0.038 * (grain - 0.5)
            + 0.022 * (bedding_slab - 0.5)
            + 0.026 * speckle
            + 0.016 * (ash["block_hash"] - 0.5)
        )
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.050
        hmap[seam] -= 0.36

        top_lip = ash["top_lip"]
        r[top_lip] *= 1.08; g[top_lip] *= 1.08; b[top_lip] *= 1.09
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.40; g[seam] *= 0.40; b[seam] *= 0.42

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(
            0.44 + 0.07 * (ash["block_hash2"] - 0.5) + 0.13 * (1.0 - grain) - 0.06 * speckle + 0.06 * drip + 0.18 * seam,
            0.34,
            0.80,
        )
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.2)
        self.maps["cloister_stone"] = {
            "albedo": _save_tex(self.tex_dir, "cloister_stone_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "cloister_stone_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "cloister_stone_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_temple_blast_door(self) -> None:
        """Ref #5 carved honed sandstone & dark bronze circular-emblem double blast doors."""
        S = 1024
        n1 = _fbm_noise(S, S, 1101, 5, 10)
        base = np.stack([0.38 + 0.07 * n1, 0.33 + 0.06 * n1, 0.26 + 0.05 * n1], -1)
        alb = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8))
        h_img = Image.new("L", (S, S), 140)
        d_alb = ImageDraw.Draw(alb)
        d_h = ImageDraw.Draw(h_img)
        # Carved architectural architrave frame + Ref #5 iconic double-crescent / circular emblem relief
        d_alb.rectangle([28, 28, S - 28, S - 28], outline=(62, 50, 38), width=24)
        d_h.rectangle([28, 28, S - 28, S - 28], outline=215, width=24)
        d_alb.ellipse([160, 200, S - 160, S - 120], outline=(76, 62, 46), width=42)
        d_h.ellipse([160, 200, S - 160, S - 120], outline=230, width=42)
        d_alb.ellipse([280, 320, S - 280, S - 240], outline=(58, 46, 34), width=26)
        d_h.ellipse([280, 320, S - 280, S - 240], outline=85, width=26)
        d_alb.line([S // 2, 0, S // 2, S], fill=(30, 24, 20), width=14)
        d_h.line([S // 2, 0, S // 2, S], fill=35, width=14)
        hmap = np.asarray(h_img, dtype=np.float32) / 255.0 + 0.06 * n1
        norm_img = _height_to_normal(hmap, 3.6).resize((512, 512), Image.Resampling.LANCZOS)
        self.maps["blast_door"] = {
            "albedo": _save_tex(self.tex_dir, "blast_door_alb", alb, quality=88),
            "normal": _save_tex(self.tex_dir, "blast_door_nrm", norm_img, fmt="PNG"),
        }

    def _gen_terrace_facade_stone(self) -> None:
        """
        Authentic nocturnal Episode III Jedi Temple weathered monolithic warm-slate ashlar masonry!
        Crisp 1024px mineral micro-grain, per-slab sedimentary bedding, beveled V-groove ashlar courses,
        fine capillary rain runoff beneath joints (ZERO blurry smudge bars!), and full 1024px normal map.
        """
        S = 1024
        n_broad = _fbm_noise(S, S, 1381, octaves=4, base_grid=6)
        grain, speckle, bedding = _micro_grain(S, S, 1385)
        cap = _fine_capillary_streaks(S, S, 1383, cols=256, rows=16)
        ash = _ashlar_panel_fields(S, course_h=256, block_w=512, running_bond=True, seed_salt=17)

        slab_shift = (ash["block_hash2"] * 400.0).astype(np.int32)
        bedding_slab = bedding[(ash["yy"] + slab_shift) % S, ash["xx"]]
        block_tone = 0.945 + 0.110 * ash["block_hash"]

        m_var = 0.018 * (n_broad - 0.5) + 0.022 * (grain - 0.5) + 0.018 * (bedding_slab - 0.5) + 0.022 * speckle
        r = (0.156 + m_var - 0.012 * (1.0 - cap)) * block_tone
        g = (0.148 + m_var * 0.96 - 0.011 * (1.0 - cap)) * block_tone
        b = (0.143 + m_var * 0.92 - 0.010 * (1.0 - cap)) * block_tone

        # Crisp fine rain-drip capillary weathering directly beneath each horizontal ashlar joint
        drip_mask = ash["drip_fade"] * (0.35 + 0.65 * (1.0 - cap))
        r *= 1.0 - 0.12 * drip_mask
        g *= 1.0 - 0.12 * drip_mask
        b *= 1.0 - 0.11 * drip_mask

        hmap = (
            0.55
            + 0.036 * (grain - 0.5)
            + 0.024 * (bedding_slab - 0.5)
            + 0.024 * speckle
            + 0.022 * (ash["block_hash"] - 0.5)
        )
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.050
        hmap[seam] -= 0.38

        top_lip = ash["top_lip"]
        r[top_lip] *= 1.10; g[top_lip] *= 1.10; b[top_lip] *= 1.08
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.42; g[seam] *= 0.42; b[seam] *= 0.43

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        rough = np.clip(
            0.44 + 0.07 * (ash["block_hash2"] - 0.5) + 0.12 * (1.0 - grain) - 0.06 * cap - 0.04 * speckle + 0.08 * drip_mask + 0.18 * seam,
            0.30,
            0.80,
        )
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.2)
        self.maps["terrace_facade"] = {
            "albedo": _save_tex(self.tex_dir, "terrace_facade_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "terrace_facade_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "terrace_facade_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_terrace_landing_pad(self) -> None:
        """Refs #1 & #3 sleek dark wet-stone elevated veranda deck with 1024px basalt micro-grain & crisp reflections."""
        S = 1024
        n_broad = _fbm_noise(S, S, 1401, 4, 8)
        grain, speckle, _ = _micro_grain(S, S, 1404)
        puddle = _fbm_noise(S, S, 1403, 4, 6)
        ash = _ashlar_panel_fields(S, course_h=512, block_w=512, running_bond=False, seed_salt=83)
        yy, xx = ash["yy"], ash["xx"]

        tone = 0.96 + 0.08 * ash["block_hash"]
        m_var = 0.015 * (n_broad - 0.5) + 0.016 * (grain - 0.5) + 0.016 * speckle
        r = (0.098 + m_var) * tone
        g = (0.093 + m_var) * tone
        b = (0.102 + m_var * 1.05) * tone

        hmap = 0.54 + 0.030 * (grain - 0.5) + 0.022 * speckle
        bev = ash["bevel_zone"]
        seam = ash["seam"]
        hmap[bev] -= (8.0 - ash["d_joint"][bev]) * 0.044
        hmap[seam] -= 0.34
        r *= ash["ao_factor"]; g *= ash["ao_factor"]; b *= ash["ao_factor"]
        r[seam] *= 0.40; g[seam] *= 0.40; b[seam] *= 0.40

        gx = xx % 256
        gy = yy % 256
        grate = ((gx > 108) & (gx < 148)) & ((gy > 96) & (gy < 160)) & ((gy % 10) < 4) & ((gx % 12) < 8)
        r[grate] *= 0.42; g[grate] *= 0.42; b[grate] *= 0.46
        hmap[grate] -= 0.32

        albedo = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))
        wet_patch = np.clip((puddle - 0.42) * 2.5, 0.0, 1.0)
        rough = np.clip(0.28 - 0.15 * wet_patch + 0.06 * (1.0 - grain) - 0.03 * speckle + 0.20 * seam + 0.18 * grate, 0.12, 0.56)
        rough_img = Image.fromarray((rough * 255).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS)
        norm_img = _height_to_normal(hmap, 3.0)
        self.maps["terrace_deck"] = {
            "albedo": _save_tex(self.tex_dir, "terrace_deck_alb", albedo, quality=88),
            "roughness": _save_tex(self.tex_dir, "terrace_deck_rgh", rough_img, quality=86),
            "normal": _save_tex(self.tex_dir, "terrace_deck_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_coruscant_tower_atlas(self) -> None:
        """
        Refs #0, #2, #3, #21 ULTRA-FINE distant Coruscant night Art-Deco skyscraper facade atlas!
        Deep dark charcoal silhouettes with tiny realistic micro-window clusters (2-3px specks!),
        unlit dark architectural crowns (top 18%), subtle vertical Deco fluting, ZERO chunky yellow polka dots!
        """
        S = 1024
        rng = np.random.default_rng(1209)
        n1 = _fbm_noise(S, S, 1202, 5, 12)
        alb = np.zeros((S, S, 3), dtype=np.float32)
        alb[:, :, 0] = 10 + 8 * n1
        alb[:, :, 1] = 11 + 8 * n1
        alb[:, :, 2] = 15 + 10 * n1
        emi = np.zeros((S, S, 3), dtype=np.float32)

        # Fine vertical Art-Deco structural ribs every 12px
        for cx in range(0, S, 12):
            alb[:, cx : cx + 2] += 5.5

        # Irregular occupied office bands: lively warm-amber & cool-cyan clusters across nocturnal towers
        # Top 145px (14% crown) and bottom 32px remain dark so tower tops silhouette cleanly!
        for band_idx in range(195):
            fy = int(rng.integers(148, S - 22))
            # Pick a contiguous office strip (3-13 crisp micro-windows in a horizontal row)
            start_col = int(rng.integers(0, S // 12))
            span_cols = int(rng.integers(3, 13))
            floor_rows = int(rng.integers(1, 4))
            pick = rng.random()
            if pick < 0.62:
                base_col = np.array([255, 178, 72], dtype=np.float32)   # Warm golden-amber
            elif pick < 0.80:
                base_col = np.array([255, 224, 166], dtype=np.float32)  # Warm ivory suite
            else:
                base_col = np.array([96, 206, 255], dtype=np.float32)   # Cool Coruscant cyan-blue
            for dr in range(floor_rows):
                wy = fy + dr * 5
                if wy + 2 >= S:
                    break
                for dc in range(span_cols):
                    if rng.random() < 0.24:
                        continue
                    wx = ((start_col + dc) * 12 + 4) % (S - 6)
                    pwr = rng.uniform(0.40, 1.00)
                    c = base_col * pwr
                    # Crisp 2px tall x 4px wide skyscraper office window cluster
                    emi[wy : wy + 2, wx : wx + 4] = np.maximum(emi[wy : wy + 2, wx : wx + 4], c)
                    alb[wy : wy + 2, wx : wx + 4] = np.maximum(alb[wy : wy + 2, wx : wx + 4], c * 0.42)

        # Delicate vertical Art-Deco warm & cyan uplight accent streaks along tower ribs
        for idx_v in range(28):
            vx = int(rng.integers(0, S // 12)) * 12 + 4
            vy0 = int(rng.integers(320, S - 110))
            vlen = int(rng.integers(40, 125))
            is_cyan = (idx_v % 4 == 0)
            c = np.array([86, 198, 255] if is_cyan else [238, 152, 62], dtype=np.float32) * rng.uniform(0.42, 0.85)
            for yy_p in range(vy0, min(S - 4, vy0 + vlen), 5):
                emi[yy_p : yy_p + 2, vx : vx + 2] = np.maximum(emi[yy_p : yy_p + 2, vx : vx + 2], c)

        emi_img = Image.fromarray(np.clip(emi, 0, 255).astype(np.uint8))
        bloom = emi_img.filter(ImageFilter.GaussianBlur(radius=1.4))
        emi_final = Image.fromarray(
            np.clip(np.asarray(emi_img, np.float32) + np.asarray(bloom, np.float32) * 0.34, 0, 255).astype(np.uint8)
        )
        self.maps["coruscant_tower"] = {
            "albedo": _save_tex(self.tex_dir, "coruscant_tower_alb", Image.fromarray(np.clip(alb, 0, 255).astype(np.uint8)), quality=88),
            "emissive": _save_tex(self.tex_dir, "coruscant_tower_emi", emi_final, quality=88),
        }

    def _gen_coruscant_storm_sky(self) -> None:
        """
        Refs #21 & #0 dramatic high-contrast churning stormy nocturnal Coruscant 360 panorama (2048x1024)!
        Deep brooding dark storm indigo-slate clouds with sharp moonlit silver-blue cloud breaks
        filling the upper Gothic Council arches (exact Ref #21!), rolling backlit misty cloud deck
        along the horizon backlighting slender dark needle spires, ZERO seams or milky washout!
        """
        W, H = 2048, 1024
        # Higher spatial frequency base grids so 2-4 distinct turbulent cumulus formations read per window bay!
        n_warp_u = _fbm_noise(H, W, 1500, 4, 10)
        n_warp_v = _fbm_noise(H, W, 1504, 4, 10)
        n_big = _fbm_noise(H, W, 1501, 5, 14)
        n_med = _fbm_noise(H, W, 1502, 5, 28)
        n_fine = _fbm_noise(H, W, 1503, 4, 56)
        n_wisp = _fbm_noise(H, W, 1505, 4, 96)

        yy, xx = np.mgrid[0:H, 0:W]
        v = yy / float(H)  # 0 = zenith (+Z, V=1), 0.5 = horizon (Z=0, V=0.5), 1.0 = nadir (-Z, V=0)

        # Periodic horizontal domain warp for genuine swirling turbulent storm fronts (ZERO U seam!)
        du_px = ((n_warp_u - 0.5) * 110.0).astype(np.int32)
        dv_px = ((n_warp_v - 0.5) * 48.0).astype(np.int32)
        wx = (xx + du_px) % W
        wy = np.clip(yy + dv_px, 0, H - 1)

        c_big = n_big[wy, wx]
        c_med = n_med[wy, wx]
        c_fine = n_fine[wy, wx]
        c_wisp = n_wisp[wy, wx]

        # Turbulent ridged cumulus structure: deep dark storm bellies vs bright moonlit rifts & wispy rims!
        cloud_raw = np.clip(0.46 * c_big + 0.30 * c_med + 0.16 * c_fine + 0.08 * c_wisp, 0.0, 1.0)
        # Sharp high-contrast moonlit cloud rifts (Ref #21 upper arched windows!)
        rift = np.power(np.clip((cloud_raw - 0.44) * 2.35, 0.0, 1.0), 1.55)
        # Crisp bright silver-blue moonlit cloud-edge linings hugging the dark thunderheads!
        rim_wisp = np.exp(-((cloud_raw - 0.54) / 0.065) ** 2) * (0.45 + 0.55 * c_fine)
        # Dark dramatic storm cloud bellies cutting sharply across the sky!
        dark_belly = np.clip((0.52 - cloud_raw) * 2.4, 0.0, 1.0) ** 1.3

        # Rolling backlit silver-blue misty Coruscant horizon cloud deck (exact Ref #21 lower panoramic window!)
        # Undulating mountainous mist ridge sitting right around eye-level horizon (v ~ 0.485..0.545)
        ridge_v = 0.492 + 0.022 * (c_big - 0.5) + 0.014 * (c_med - 0.5) + 0.008 * (c_fine - 0.5)
        mist_deck = np.clip((v - (ridge_v - 0.015)) / 0.055, 0.0, 1.0) * np.exp(-((v - 0.525) / 0.052) ** 2)
        mist_texture = 0.42 + 0.58 * np.clip(0.50 * c_med + 0.35 * c_fine + 0.15 * c_wisp, 0.0, 1.0)
        # Luminous thin silver-blue horizon glow peeking right under the dark overhanging thunderheads (Ref #21!)
        horizon_rift = np.exp(-((v - (ridge_v - 0.008)) / 0.022) ** 2) * (0.38 + 0.62 * c_big)

        # Brooding dark storm cloud wall towering directly over the backlit horizon (v ~ 0.38..0.47)
        upper_band = np.exp(-((v - 0.355) / 0.125) ** 2)
        overhang = np.exp(-((v - 0.435) / 0.045) ** 2) * (0.45 + 0.55 * dark_belly)

        # Calibrated moody nocturnal Coruscant sRGB palette (deep brooding indigo-slate -> bright silver-blue rifts!)
        r = (
            0.032
            + 0.210 * rift * (0.45 + 0.55 * upper_band)
            + 0.110 * rim_wisp * upper_band
            + 0.310 * mist_deck * mist_texture
            + 0.165 * horizon_rift
            - 0.030 * overhang
        )
        g = (
            0.052
            + 0.275 * rift * (0.45 + 0.55 * upper_band)
            + 0.150 * rim_wisp * upper_band
            + 0.385 * mist_deck * mist_texture
            + 0.210 * horizon_rift
            - 0.042 * overhang
        )
        b = (
            0.084
            + 0.345 * rift * (0.45 + 0.55 * upper_band)
            + 0.195 * rim_wisp * upper_band
            + 0.465 * mist_deck * mist_texture
            + 0.260 * horizon_rift
            - 0.055 * overhang
        )

        # Very subtle warm Coruscant deep-city haze well below the cloud deck (v ~ 0.57..0.64)
        chasm_glow = np.exp(-((v - 0.595) / 0.048) ** 2) * (0.40 + 0.60 * c_med)
        r += 0.095 * chasm_glow
        g += 0.055 * chasm_glow
        b += 0.025 * chasm_glow

        # Deep stormy zenith & dark urban chasm nadir
        zenith_w = np.clip((0.24 - v) / 0.24, 0.0, 1.0) ** 1.35
        r *= (1.0 - 0.65 * zenith_w)
        g *= (1.0 - 0.62 * zenith_w)
        b *= (1.0 - 0.54 * zenith_w)
        nadir_mask = np.clip((v - 0.58) / 0.28, 0.0, 1.0) ** 1.3
        r = r * (1.0 - 0.82 * nadir_mask) + 0.024 * nadir_mask
        g = g * (1.0 - 0.82 * nadir_mask) + 0.030 * nadir_mask
        b = b * (1.0 - 0.82 * nadir_mask) + 0.044 * nadir_mask

        rgb = (np.clip(np.stack([r, g, b], -1), 0.0, 1.0) * 255).astype(np.uint8)
        im = Image.fromarray(rgb, mode="RGB")
        self.maps["coruscant_storm_sky"] = {
            "albedo": _save_tex(self.tex_dir, "coruscant_storm_sky_alb", im, quality=92),
            "emissive": _save_tex(self.tex_dir, "coruscant_storm_sky_emi", im, quality=92),
        }

    def _gen_council_skyline_panorama(self) -> None:
        """
        Dramatic nocturnal Coruscant panoramic skyline backplate (2048x1024) for Council Chamber
        and Grand Hall North End Window HDR vista. Combines stormy silver-blue moonlit clouds,
        3 parallax layers of Art-Deco spire clusters lit in warm-amber & cool-cyan, lower-chasm
        smog underglow, and sweeping aerial speeder traffic streams (calibrated for AgX 1.18).
        """
        W, H = 2048, 1024
        rng = np.random.default_rng(2166)
        n_big = _fbm_noise(H, W, 2101, 5, 12)
        n_med = _fbm_noise(H, W, 2102, 5, 24)
        n_fine = _fbm_noise(H, W, 2103, 4, 48)
        yy, xx = np.mgrid[0:H, 0:W]
        v = yy / float(H)  # 0 = top (+Z), 0.56 = horizon eye-line, 1.0 = lower city chasm

        # 1. Stormy backlit Coruscant night sky + dramatic silver-cyan cloud breaks + warm city horizon mist
        cloud = np.clip(0.50 * n_big + 0.32 * n_med + 0.18 * n_fine, 0.0, 1.0)
        rift = np.power(np.clip((cloud - 0.42) * 2.25, 0.0, 1.0), 1.45)
        rim = np.exp(-((cloud - 0.53) / 0.07) ** 2) * (0.45 + 0.55 * n_fine)
        upper_band = np.exp(-((v - 0.28) / 0.20) ** 2)
        horizon_mist = np.exp(-((v - 0.55) / 0.095) ** 2) * (0.55 + 0.45 * n_med)
        smog_glow = np.exp(-((v - 0.72) / 0.16) ** 2) * (0.60 + 0.40 * n_big)

        r = 0.030 + 0.24 * rift * (0.55 + 0.45 * upper_band) + 0.13 * rim + 0.26 * horizon_mist + 0.30 * smog_glow
        g = 0.052 + 0.31 * rift * (0.55 + 0.45 * upper_band) + 0.17 * rim + 0.34 * horizon_mist + 0.19 * smog_glow
        b = 0.095 + 0.41 * rift * (0.55 + 0.45 * upper_band) + 0.23 * rim + 0.44 * horizon_mist + 0.10 * smog_glow

        zen = np.clip((0.18 - v) / 0.18, 0.0, 1.0) ** 1.3
        r *= (1.0 - 0.55 * zen)
        g *= (1.0 - 0.52 * zen)
        b *= (1.0 - 0.45 * zen)

        canvas = np.clip(np.stack([r, g, b], axis=-1), 0.0, 1.0)

        # 2. Three parallax silhouette layers of Coruscant Art-Deco spire clusters with warm-amber & cool-cyan lights
        layers = [
            (72, 20, 56, 0.30, 0.50, np.array([0.075, 0.105, 0.155], np.float32), 0.58, 0.38),
            (54, 24, 68, 0.24, 0.48, np.array([0.045, 0.062, 0.098], np.float32), 0.84, 0.20),
            (36, 30, 82, 0.22, 0.46, np.array([0.025, 0.032, 0.052], np.float32), 1.00, 0.06),
        ]
        for l_idx, (n_tw, min_w, max_w, tv_min, tv_max, body_rgb, win_s, haze_m) in enumerate(layers):
            for _ in range(n_tw):
                cx = int(rng.integers(0, W))
                tw = int(rng.integers(min_w, max_w))
                top_y = int(H * rng.uniform(tv_min, tv_max))
                x0 = max(0, cx - tw // 2)
                x1 = min(W, cx + tw // 2)
                if x1 - x0 < 8:
                    continue
                s_h1 = int(rng.uniform(28, 72))
                s_w1 = max(6, int((x1 - x0) * rng.uniform(0.54, 0.74)))
                sx0 = max(0, cx - s_w1 // 2)
                sx1 = min(W, cx + s_w1 // 2)
                crown_y = max(24, top_y - s_h1)
                spire_h = int(rng.uniform(35, 110))
                spire_top = max(12, crown_y - spire_h)

                y_grad = np.linspace(0.0, 1.0, H - top_y, dtype=np.float32)[:, None, None]
                block_col = body_rgb[None, None, :] * (0.85 + 0.35 * y_grad)
                block_col[:, :, 0] += 0.045 * (y_grad[:, :, 0] ** 1.8)
                block_col[:, :, 1] += 0.024 * (y_grad[:, :, 0] ** 1.8)
                canvas[top_y:H, x0:x1] = canvas[top_y:H, x0:x1] * haze_m + block_col * (1.0 - haze_m)
                canvas[crown_y:top_y, sx0:sx1] = canvas[crown_y:top_y, sx0:sx1] * haze_m + body_rgb * (1.0 - haze_m)
                sp_half = max(1, s_w1 // 9)
                for sy in range(spire_top, crown_y):
                    t_sp = (sy - spire_top) / max(1.0, float(crown_y - spire_top))
                    hw = max(1, int(round(1 + t_sp * sp_half)))
                    px0 = max(0, cx - hw)
                    px1 = min(W, cx + hw + 1)
                    canvas[sy, px0:px1] = canvas[sy, px0:px1] * (haze_m + 0.15) + body_rgb * (0.85 - haze_m)

                canvas[top_y : min(H, top_y + 2), x0:x1] += np.array([0.08, 0.12, 0.18], np.float32) * (1.0 - haze_m)

                win_step_y = 6 if l_idx == 2 else (5 if l_idx == 1 else 4)
                win_step_x = 5 if l_idx == 2 else 4
                is_cyan_tower = (rng.random() < 0.28)
                for wy in range(top_y + 10, H - 14, win_step_y):
                    if rng.random() < 0.44:
                        continue
                    row_pick = rng.random()
                    if is_cyan_tower and row_pick < 0.62:
                        wcol = np.array([0.32, 0.84, 1.00], np.float32)
                    elif row_pick < 0.66:
                        wcol = np.array([1.00, 0.70, 0.28], np.float32)
                    elif row_pick < 0.84:
                        wcol = np.array([1.00, 0.88, 0.64], np.float32)
                    else:
                        wcol = np.array([0.38, 0.86, 1.00], np.float32)
                    span_start = x0 + int(rng.integers(2, max(3, (x1 - x0) // 2)))
                    span_end = min(x1 - 2, span_start + int(rng.integers(8, max(10, (x1 - x0) - 4))))
                    for wx in range(span_start, span_end, win_step_x):
                        if rng.random() < 0.22:
                            continue
                        pwr = win_s * rng.uniform(0.45, 1.05)
                        ww = 3 if l_idx == 2 else 2
                        wh = 2
                        canvas[wy : min(H, wy + wh), wx : min(W, wx + ww)] = np.maximum(
                            canvas[wy : min(H, wy + wh), wx : min(W, wx + ww)],
                            wcol * pwr,
                        )

                if rng.random() < 0.55 and (x1 - x0) >= 24:
                    ac_col = np.array([0.34, 0.84, 1.00], np.float32) if is_cyan_tower else np.array([1.00, 0.68, 0.26], np.float32)
                    ax = cx + int(rng.choice([-1, 1])) * max(2, (x1 - x0) // 4)
                    ay0 = top_y + 6
                    ay1 = min(H - 40, top_y + int(rng.integers(60, 210)))
                    canvas[ay0:ay1:3, max(0, ax) : min(W, ax + 2)] = np.maximum(
                        canvas[ay0:ay1:3, max(0, ax) : min(W, ax + 2)],
                        ac_col * (0.72 * win_s),
                    )
                if rng.random() < 0.65:
                    bcol = np.array([1.0, 0.22, 0.14], np.float32) if rng.random() < 0.6 else np.array([0.45, 0.90, 1.0], np.float32)
                    canvas[max(0, spire_top - 1) : min(H, spire_top + 2), max(0, cx - 1) : min(W, cx + 2)] = bcol

        # 3. Sweeping aerial Coruscant speeder traffic streaks weaving across the panoramic city canyons
        lane_defs = [
            (0.48, 0.014, 1.5, np.array([1.00, 0.72, 0.30], np.float32), 68),
            (0.53, 0.018, 2.0, np.array([0.32, 0.86, 1.00], np.float32), 62),
            (0.58, 0.016, 1.8, np.array([1.00, 0.32, 0.16], np.float32), 58),
            (0.63, 0.020, 2.5, np.array([1.00, 0.76, 0.36], np.float32), 74),
            (0.68, 0.015, 1.2, np.array([0.40, 0.88, 1.00], np.float32), 56),
            (0.74, 0.012, 2.2, np.array([1.00, 0.54, 0.22], np.float32), 52),
        ]
        for base_v, amp_v, freq_u, tcol, n_streaks in lane_defs:
            for _ in range(n_streaks):
                sx = int(rng.integers(0, W))
                slen = int(rng.integers(14, 46))
                u_norm = sx / float(W)
                sy = int(H * (base_v + amp_v * math.sin(u_norm * math.pi * 2.0 * freq_u) + rng.uniform(-0.012, 0.012)))
                if sy < 4 or sy >= H - 4:
                    continue
                pwr = rng.uniform(0.65, 1.15)
                for dx in range(slen):
                    px = (sx + dx) % W
                    fade = math.sin(math.pi * (dx / max(1.0, float(slen - 1)))) ** 0.7
                    canvas[sy : sy + 2, px] = np.maximum(canvas[sy : sy + 2, px], tcol * (pwr * fade))

        base_img = Image.fromarray((np.clip(canvas, 0.0, 1.0) * 255).astype(np.uint8), mode="RGB")
        hi_only = np.clip(canvas - 0.42, 0.0, 1.0)
        bloom_img = Image.fromarray((hi_only * 255).astype(np.uint8), mode="RGB").filter(ImageFilter.GaussianBlur(radius=3.5))
        final_arr = np.clip(np.asarray(base_img, np.float32) + np.asarray(bloom_img, np.float32) * 0.55, 0, 255).astype(np.uint8)
        final_im = Image.fromarray(final_arr, mode="RGB")
        self.maps["council_skyline_pano"] = {
            "albedo": _save_tex(self.tex_dir, "council_skyline_pano_alb", final_im, quality=90),
            "emissive": _save_tex(self.tex_dir, "council_skyline_pano_emi", final_im, quality=90),
        }

    def _gen_cloud_mist_band(self) -> None:
        """
        100% seamless horizontally-periodic delicate lower-chasm mist bank (RGBA PNG, 1024x512).
        Sits behind Ring 1 spires to soften only the far Ring 2/3 spire bases into the lower storm deck.
        Fades smoothly to literal alpha=0.0 well before BOTH top (v=0 / Blender V=1) and
        bottom (v=1 / Blender V=0) edges — ZERO vertical seams, ZERO rectangular cutoffs, ZERO milky wash!
        """
        W, H = 1024, 512
        n_warp = _fbm_noise(H, W, 1540, 4, 8)
        n_big = _fbm_noise(H, W, 1541, 5, 10)
        n_med = _fbm_noise(H, W, 1542, 5, 22)
        n_fine = _fbm_noise(H, W, 1543, 4, 44)

        yy, xx = np.mgrid[0:H, 0:W]
        v = yy / float(H)  # 0 = top of cylinder (Blender V=1.0), 1 = bottom (Blender V=0.0)

        du_px = ((n_warp - 0.5) * 80.0).astype(np.int32)
        wx = (xx + du_px) % W
        c_big = n_big[yy, wx]
        c_med = n_med[yy, wx]
        c_fine = n_fine[yy, wx]
        cloud = np.clip(0.50 * c_big + 0.32 * c_med + 0.18 * c_fine, 0.0, 1.0)

        # Organic undulating top mist contour + guaranteed zero-alpha margins
        top_edge = 0.36 + 0.16 * c_big + 0.08 * c_med
        top_fade = np.clip((v - top_edge) / 0.24, 0.0, 1.0) ** 1.7
        safe_top = np.clip((v - 0.12) / 0.16, 0.0, 1.0)
        safe_bot = np.clip((0.96 - v) / 0.14, 0.0, 1.0)

        # Subtle wispy translucency (never opaque grey wall!)
        alpha = np.clip(top_fade * safe_top * safe_bot * (0.30 + 0.70 * cloud) * 0.22, 0.0, 0.22)

        lit = np.clip((cloud - 0.28) * 1.45, 0.0, 1.0)
        r = np.clip(0.16 + 0.26 * lit, 0.0, 1.0)
        g = np.clip(0.22 + 0.32 * lit, 0.0, 1.0)
        b = np.clip(0.30 + 0.38 * lit, 0.0, 1.0)

        rgba = Image.fromarray((np.clip(np.stack([r, g, b, alpha], -1), 0.0, 1.0) * 255).astype(np.uint8), mode="RGBA")
        emi = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0.0, 1.0) * 255).astype(np.uint8), mode="RGB")
        self.maps["cloud_mist_band"] = {
            "albedo": _save_tex(self.tex_dir, "cloud_mist_band_alb", rgba, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "cloud_mist_band_emi", emi, quality=88),
        }

    def _gen_temple_ziggurat_burning(self) -> None:
        """
        Ref #0 smooth dark monolithic burning Jedi Temple ziggurat stone cladding!
        Crisp 1024px obsidian-slate micro-grain & beveled tier seams + organic Order 66 fire radiance!
        """
        S = 1024
        n1 = _fbm_noise(S, S, 1301, 4, 8)
        grain, speckle, bedding = _micro_grain(S, S, 1304)
        cap = _fine_capillary_streaks(S, S, 1303, cols=256, rows=16)
        yy, xx = np.mgrid[0:S, 0:S]
        # Deep dark weathered obsidian-slate ziggurat cladding (exact Ref #0 dark silhouette!)
        m_var = 0.012 * (n1 - 0.5) + 0.012 * (grain - 0.5) + 0.010 * (bedding - 0.5) + 0.012 * speckle
        alb = np.stack([
            0.048 + m_var - 0.008 * (1.0 - cap),
            0.045 + m_var * 0.96 - 0.007 * (1.0 - cap),
            0.049 + m_var * 1.02 - 0.007 * (1.0 - cap),
        ], -1)
        # Subtle vertical structural ribbing & large horizontal tier seams
        seam = (xx % 128 < 3) | (yy % 256 < 3)
        alb[seam] *= 0.48
        emi = np.zeros((S, S, 3), dtype=np.float32)
        top_norm = yy / float(S)
        pockets = np.power(np.clip((np.sin(xx * 0.028 + n1 * 3.8) * 0.5 + 0.5), 0.0, 1.0), 2.2)
        pockets *= np.clip((n1 - 0.30) * 2.1, 0.0, 1.0)
        fire_wave = 0.05 + 0.21 * pockets + 0.07 * grain * pockets
        fire_int = np.clip((fire_wave - top_norm) * 5.6, 0.0, 1.0) * (0.35 + 0.65 * grain)
        bot_glow = np.clip((top_norm - 0.88) * 7.5, 0.0, 1.0) * (0.20 + 0.22 * n1)
        win_breach = ((xx % 64 < 12) & (yy > 180) & (yy < 460) & (yy % 48 < 10)).astype(np.float32) * (n1 > 0.56).astype(np.float32)
        emi[:, :, 0] = np.clip(fire_int * 1.0 + bot_glow * 0.72 + win_breach * 0.85, 0.0, 1.0)
        emi[:, :, 1] = np.clip(fire_int * 0.34 + bot_glow * 0.36 + win_breach * 0.32, 0.0, 1.0)
        emi[:, :, 2] = np.clip(fire_int * 0.05 + bot_glow * 0.11 + win_breach * 0.06, 0.0, 1.0)

        hmap = 0.54 + 0.032 * (grain - 0.5) + 0.020 * (bedding - 0.5) + 0.020 * speckle
        hmap[seam] -= 0.28
        norm_img = _height_to_normal(hmap, 2.8)
        self.maps["ziggurat_burning"] = {
            "albedo": _save_tex(self.tex_dir, "ziggurat_burning_alb", Image.fromarray((np.clip(alb, 0, 1) * 255).astype(np.uint8)), quality=88),
            "emissive": _save_tex(self.tex_dir, "ziggurat_burning_emi", Image.fromarray((np.clip(emi, 0, 1) * 255).astype(np.uint8)), quality=88),
            "normal": _save_tex(self.tex_dir, "ziggurat_burning_nrm", norm_img, fmt="JPEG", quality=92, subsampling=0),
        }

    def _gen_rose_window_moonlight(self) -> None:
        """Ref #12 intricate pale frosty-blue moonlit Gothic Rose Window tracery & stained glass."""
        S = 1024
        alb = Image.new("RGB", (S, S), (22, 28, 36))
        emi = Image.new("RGB", (S, S), (0, 0, 0))
        d_a = ImageDraw.Draw(alb)
        d_e = ImageDraw.Draw(emi)
        cx, cy = S // 2, S // 2
        for r_px, col in ((468, (110, 168, 212)), (390, (150, 206, 238)), (260, (192, 230, 250)), (120, (226, 244, 255))):
            d_a.ellipse([cx - r_px, cy - r_px, cx + r_px, cy + r_px], fill=col)
            d_e.ellipse([cx - r_px, cy - r_px, cx + r_px, cy + r_px], fill=col)
        dark = (18, 22, 28)
        for rad, w in ((470, 28), (368, 16), (228, 14), (108, 12)):
            d_a.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=dark, width=w)
            d_e.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=(0, 0, 0), width=w)
        for k in range(16):
            ang = 2.0 * math.pi * k / 16
            x1 = cx + int(math.cos(ang) * 468)
            y1 = cy + int(math.sin(ang) * 468)
            d_a.line([cx, cy, x1, y1], fill=dark, width=12)
            d_e.line([cx, cy, x1, y1], fill=(0, 0, 0), width=12)
            # Outer trefoil petal arches between spokes
            ang_m = ang + math.pi / 16.0
            px = cx + int(math.cos(ang_m) * 418)
            py = cy + int(math.sin(ang_m) * 418)
            d_a.ellipse([px - 44, py - 44, px + 44, py + 44], outline=dark, width=10)
            d_e.ellipse([px - 44, py - 44, px + 44, py + 44], outline=(0, 0, 0), width=10)
        self.maps["rose_window"] = {
            "albedo": _save_tex(self.tex_dir, "rose_window_alb", alb, quality=88),
            "emissive": _save_tex(self.tex_dir, "rose_window_emi", emi, quality=88),
        }

    def _gen_holomap_globe_tex(self) -> None:
        """Ref #8 Panel 1 translucent glowing cyan Galactic Holomap globe texture (starfields + lat/lon scanlines)."""
        S = 512
        rng = np.random.default_rng(1601)
        n1 = _fbm_noise(S, S, 1602, 5, 10)
        yy, xx = np.mgrid[0:S, 0:S]
        # Holographic galactic nebula + crisp latitude/longitude coordinate grid + fine scanlines
        scan = 0.72 + 0.28 * np.sin(yy * 0.95)
        lat_grid = (yy % 42 < 2).astype(np.float32) * 0.65
        lon_grid = (xx % 42 < 2).astype(np.float32) * 0.50
        nebula = np.clip((n1 - 0.35) * 1.9, 0.0, 1.0)
        # Scattered glowing star-system clusters
        stars = np.zeros((S, S), dtype=np.float32)
        for _ in range(380):
            sx, sy = int(rng.integers(4, S - 4)), int(rng.integers(4, S - 4))
            rad = int(rng.integers(1, 3))
            stars[sy - rad : sy + rad + 1, sx - rad : sx + rad + 1] = rng.uniform(0.6, 1.0)

        intensity = np.clip((0.18 + 0.55 * nebula + lat_grid + lon_grid + stars * 1.2) * scan, 0.0, 1.0)
        r = np.clip(intensity * 0.20 + stars * 0.75, 0.0, 1.0)
        g = np.clip(intensity * 0.85 + stars * 0.45, 0.0, 1.0)
        b = np.clip(intensity * 1.00 + 0.15, 0.0, 1.0)
        alpha = np.clip(0.14 + 0.52 * intensity + 0.35 * stars, 0.08, 0.88)

        rgba = np.stack([r, g, b, alpha], axis=-1)
        im = Image.fromarray((np.clip(rgba, 0, 1) * 255).astype(np.uint8), mode="RGBA")
        emi = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8), mode="RGB")
        self.maps["holomap_globe"] = {
            "albedo": _save_tex(self.tex_dir, "holomap_globe_alb", im, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "holomap_globe_emi", emi, quality=88),
        }

    def _gen_fire_smoke_plume(self) -> None:
        """Ref #0 translucent Order 66 fiery orange smoke & flame wisp texture for burning ziggurat battlements."""
        S = 512
        n1 = _fbm_noise(S, S, 1701, 5, 8)
        n2 = _fbm_noise(S, S, 1702, 4, 20)
        yy, xx = np.mgrid[0:S, 0:S]
        u = xx / float(S)
        v = yy / float(S)  # 0 = top (smoke), 1 = bottom (bright flame base)
        # Radial horizontal taper so edges dissolve invisibly into night air!
        horiz_fade = np.sin(np.clip(u, 0.0, 1.0) * math.pi) ** 1.35
        vert_fade = np.sin(np.clip(v, 0.0, 1.0) * math.pi) ** 0.85
        plume = np.clip((0.55 * n1 + 0.45 * n2) * 1.35 - 0.18, 0.0, 1.0) * horiz_fade * vert_fade

        # Bottom = fiery orange-gold flames; middle = glowing orange-lit soot; top = dark smoky plume!
        heat = np.clip((v - 0.32) * 1.65, 0.0, 1.0) * (0.45 + 0.55 * n2)
        r = np.clip(0.14 + 0.86 * heat, 0.0, 1.0)
        g = np.clip(0.08 + 0.42 * (heat ** 1.35), 0.0, 1.0)
        b = np.clip(0.06 + 0.10 * (heat ** 2.0), 0.0, 1.0)
        alpha = np.clip(plume * 0.92, 0.0, 0.82)

        rgba = Image.fromarray((np.clip(np.stack([r, g, b, alpha], -1), 0, 1) * 255).astype(np.uint8), mode="RGBA")
        emi = Image.fromarray((np.clip(np.stack([r * heat, g * heat, b * heat], -1), 0, 1) * 255).astype(np.uint8), mode="RGB")
        self.maps["fire_smoke_plume"] = {
            "albedo": _save_tex(self.tex_dir, "fire_smoke_alb", rgba, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "fire_smoke_emi", emi, quality=88),
        }

    def _gen_volumetric_beam_tex(self) -> None:
        """
        Ref #12 ultra-soft ethereal volumetric moonlight shaft textures (feathered Fresnel-friendly
        outer veil + lateral edge-faded crepuscular ribbons so ZERO hard triangular cone edges appear!).
        """
        S = 256
        n1 = _fbm_noise(S, S, 1801, 3, 8)
        yy, xx = np.mgrid[0:S, 0:S]
        v = yy / float(S)  # 0 = window source, 1 = floor end
        u = xx / float(S)
        soft_v = np.power(np.clip(1.0 - v, 0.0, 1.0), 1.95) * np.power(np.clip(v * 3.8, 0.0, 1.0), 1.25)
        r = np.full((S, S), 0.72, dtype=np.float32)
        g = np.full((S, S), 0.87, dtype=np.float32)
        b = np.full((S, S), 1.00, dtype=np.float32)

        # 1. Seamless circumferential outer volumetric cone veil (ultra-low base alpha; Fresnel-faded in shader!)
        ray_mod = 0.72 + 0.28 * np.sin(u * math.pi * 8.0) ** 2
        alpha_cone = np.clip(soft_v * ray_mod * (0.75 + 0.25 * n1) * 0.042, 0.0, 0.042)
        rgba_cone = Image.fromarray((np.clip(np.stack([r, g, b, alpha_cone], -1), 0, 1) * 255).astype(np.uint8), mode="RGBA")
        emi_cone = Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8), mode="RGB")
        self.maps["volumetric_beam"] = {
            "albedo": _save_tex(self.tex_dir, "vol_beam_alb", rgba_cone, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "vol_beam_emi", emi_cone, quality=86),
        }

        # 2. Lateral edge-faded crepuscular ribbon texture (literal alpha=0.0 at u=0 and u=1 edges!)
        soft_u = np.sin(np.clip(u, 0.0, 1.0) * math.pi) ** 2.85
        ray_streaks = 0.68 + 0.32 * np.sin(u * math.pi * 5.0) ** 2
        alpha_rib = np.clip(soft_u * soft_v * ray_streaks * (0.72 + 0.28 * n1) * 0.088, 0.0, 0.088)
        rgba_rib = Image.fromarray((np.clip(np.stack([r, g, b, alpha_rib], -1), 0, 1) * 255).astype(np.uint8), mode="RGBA")
        self.maps["volumetric_beam_ribbon"] = {
            "albedo": _save_tex(self.tex_dir, "vol_beam_rib_alb", rgba_rib, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "vol_beam_rib_emi", emi_cone, quality=86),
        }

    def _gen_hangar_magfield(self) -> None:
        """Translucent Coruscant Starfighter Hangar atmospheric magnetic containment force-field texture."""
        W, H = 512, 256
        n1 = _fbm_noise(H, W, 1901, 4, 12)
        yy, xx = np.mgrid[0:H, 0:W]
        u = xx / float(W)
        v = yy / float(H)  # 0 = top blast lintel, 1 = deck threshold
        # Subtle fine sci-fi horizontal harmonic plasma scanlines + faint vertical energy ripples
        scan = 0.65 + 0.35 * (np.sin(yy * 0.92) * 0.5 + 0.5)
        ripple = 0.78 + 0.22 * (np.sin(xx * 0.16 + n1 * 3.8) * 0.5 + 0.5)
        # Concentrated cyan containment emitter rim ONLY along outer frame border (3% width)
        edge_u = np.exp(-((u) / 0.024) ** 2) + np.exp(-((1.0 - u) / 0.024) ** 2)
        edge_v = np.exp(-((v) / 0.032) ** 2) + np.exp(-((1.0 - v) / 0.032) ** 2)
        rim = np.clip(edge_u + edge_v * 0.90, 0.0, 1.0)
        # Crystal-clear center alpha (0.022..0.052) so nocturnal Coruscant skyline & 3D spires stay razor-sharp!
        alpha = np.clip((0.022 + 0.026 * n1 * scan * ripple) + 0.38 * rim, 0.020, 0.44)
        r = np.clip(0.10 + 0.38 * rim + 0.04 * scan, 0.0, 1.0)
        g = np.clip(0.62 + 0.32 * rim + 0.08 * scan, 0.0, 1.0)
        b = np.clip(0.96 + 0.04 * rim, 0.0, 1.0)
        rgba = Image.fromarray((np.clip(np.stack([r, g, b, alpha], -1), 0, 1) * 255).astype(np.uint8), mode="RGBA")
        emi = Image.fromarray((np.clip(np.stack([r * (0.28 + 0.72 * rim), g * (0.34 + 0.66 * rim), b * (0.42 + 0.58 * rim)], -1), 0, 1) * 255).astype(np.uint8), mode="RGB")
        self.maps["hangar_magfield"] = {
            "albedo": _save_tex(self.tex_dir, "hangar_magfield_alb", rgba, fmt="PNG"),
            "emissive": _save_tex(self.tex_dir, "hangar_magfield_emi", emi, quality=88),
        }


# =============================================================================
# Blender PBR Material Factory
# =============================================================================


def make_pbr_material(
    name: str,
    tex_maps: dict[str, Path] | None = None,
    base_color: tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0),
    roughness: float = 0.45,
    metallic: float = 0.0,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
    normal_strength: float = 1.0,
    alpha_clip: bool = False,
    alpha_blend: bool = False,
    alpha_value: float = 1.0,
    double_sided: bool = False,
    invisible_collider: bool = False,
) -> bpy.types.Material:
    """Create a clean glTF-2.0-compliant Principled BSDF material (supports opaque, alpha-clip, and alpha-blend)."""
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Alpha"].default_value = alpha_value

    if invisible_collider:
        bsdf.inputs["Alpha"].default_value = 0.0
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        return mat

    if alpha_blend:
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        if hasattr(mat, "shadow_method"):
            mat.shadow_method = "NONE"
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"

    if tex_maps:
        if "albedo" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["albedo"]), check_existing=True)
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, 260)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
            if alpha_clip:
                nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
                if hasattr(mat, "blend_method"):
                    mat.blend_method = "CLIP"
                if hasattr(mat, "alpha_threshold"):
                    mat.alpha_threshold = 0.45
            elif alpha_blend:
                nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])

        if "roughness" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["roughness"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, 20)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

        if "metallic" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["metallic"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, -200)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])

        if "normal" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["normal"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-480, -440)
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_strength
            nmap.location = (-200, -440)
            nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

        if "emissive" in tex_maps and emission_strength > 0.0:
            img = bpy.data.images.load(str(tex_maps["emissive"]), check_existing=True)
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, -680)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    elif emission_color is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    mat.use_backface_culling = not double_sided
    return mat


def build_shared_materials(tex: TextureLibrary) -> dict[str, bpy.types.Material]:
    """Instantiate the film-reference PBR material palette for the current Blender scene."""
    return {
        "marble_cream": make_pbr_material("Mat_MarbleCream", tex.maps["marble_cream"], normal_strength=0.85),
        "crimson_carpet": make_pbr_material("Mat_CrimsonCarpet", tex.maps["crimson_carpet"], normal_strength=0.75),
        "red_marble": make_pbr_material("Mat_RedMarble", tex.maps["red_marble"], normal_strength=0.95),
        "red_marble_scorched": make_pbr_material("Mat_RedMarbleScorched", tex.maps["red_marble_scorched"], normal_strength=1.10),
        "bronze_gold": make_pbr_material("Mat_PewterBronze", tex.maps["bronze_gold"], normal_strength=0.95),
        "verdigris_rim": make_pbr_material("Mat_VerdigrisRim", tex.maps["verdigris_rim"], normal_strength=0.85),
        "antique_bronze": make_pbr_material("Mat_AntiqueBronze", tex.maps["antique_bronze"], normal_strength=0.85),
        "monolithic_warm": make_pbr_material("Mat_MonolithicWarmStone", tex.maps["monolithic_warm"], normal_strength=0.90),
        "slate_floor": make_pbr_material("Mat_SlateFloor", tex.maps["slate_floor"], normal_strength=0.85),
        "jedi_banner": make_pbr_material(
            "Mat_JediBanner",
            tex.maps["jedi_banner"],
            roughness=0.76,
            normal_strength=0.7,
            alpha_clip=True,
            double_sided=True,
        ),
        "archives_floor": make_pbr_material("Mat_ArchivesFloor", tex.maps["archives_floor"], normal_strength=0.65),
        "archives_trim": make_pbr_material("Mat_ArchivesMarbleTrim", tex.maps["archives_trim"], normal_strength=0.65),
        "holoshelf_lit": make_pbr_material(
            "Mat_HoloshelfLit",
            tex.maps["holoshelf_lit"],
            emission_strength=3.4,
            normal_strength=0.9,
        ),
        "holoshelf_damaged": make_pbr_material(
            "Mat_HoloshelfDamaged",
            tex.maps["holoshelf_damaged"],
            emission_strength=0.75,
            normal_strength=1.1,
        ),
        "archives_stone": make_pbr_material("Mat_ArchivesStone", tex.maps["archives_stone"], normal_strength=0.85),
        "amphitheater_espresso": make_pbr_material("Mat_AmphitheaterEspresso", tex.maps["amphitheater_espresso"], metallic=0.14, normal_strength=0.85),
        "cloister_stone": make_pbr_material("Mat_CloisterStone", tex.maps["cloister_stone"], normal_strength=1.0),
        "vault_obsidian": make_pbr_material(
            "Mat_VaultObsidian",
            tex.maps["cloister_stone"],
            base_color=(0.022, 0.024, 0.032, 1.0),
            roughness=0.46,
            metallic=0.14,
            normal_strength=1.15,
        ),
        "fountain_water": make_pbr_material(
            "Mat_FountainWater",
            base_color=(0.025, 0.21, 0.29, 1.0),
            roughness=0.04,
            metallic=0.08,
            emission_color=(0.04, 0.24, 0.34, 1.0),
            emission_strength=0.28,
            alpha_blend=True,
            alpha_value=0.78,
            double_sided=True,
        ),
        "fountain_water_cascade": make_pbr_material(
            "Mat_FountainWaterCascade",
            base_color=(0.46, 0.86, 0.96, 1.0),
            roughness=0.04,
            metallic=0.05,
            emission_color=(0.30, 0.78, 0.94, 1.0),
            emission_strength=0.42,
            alpha_blend=True,
            alpha_value=0.38,
            double_sided=True,
        ),
        "fountain_uplight_aqua": make_pbr_material(
            "Mat_FountainUplightAqua",
            base_color=(0.14, 0.84, 0.96, 1.0),
            roughness=0.14,
            metallic=0.02,
            emission_color=(0.10, 0.78, 0.94, 1.0),
            emission_strength=4.2,
        ),
        "blast_door": make_pbr_material("Mat_BlastDoor", tex.maps["blast_door"], roughness=0.40, metallic=0.18, normal_strength=1.1),
        "scorched_stone": make_pbr_material(
            "Mat_ScorchedStone",
            tex.maps["cloister_stone"],
            base_color=(0.045, 0.042, 0.042, 1.0),
            roughness=0.86,
            normal_strength=1.1,
        ),
        "terrace_facade": make_pbr_material("Mat_TerraceFacadeStone", tex.maps["terrace_facade"], normal_strength=0.90),
        "terrace_deck": make_pbr_material("Mat_TerraceDeck", tex.maps["terrace_deck"], normal_strength=0.85),
        "sconce_amber": make_pbr_material(
            "Mat_SconceAmber",
            base_color=(1.0, 0.76, 0.40, 1.0),
            roughness=0.14,
            emission_color=(1.0, 0.64, 0.24, 1.0),
            emission_strength=6.8,
        ),
        "oculus_warm_glass": make_pbr_material(
            "Mat_OculusWarmGlass",
            tex.maps["council_skyline_pano"],
            roughness=0.22,
            metallic=0.04,
            emission_strength=1.18,
            double_sided=True,
        ),
        "terrace_bollard_glass": make_pbr_material(
            "Mat_TerraceBollardGlass",
            base_color=(0.98, 0.74, 0.40, 1.0),
            roughness=0.20,
            emission_color=(1.0, 0.64, 0.24, 1.0),
            emission_strength=2.35,
        ),
        "damaged_spark": make_pbr_material(
            "Mat_DamagedConduitSpark",
            base_color=(1.0, 0.58, 0.20, 1.0),
            roughness=0.22,
            emission_color=(1.0, 0.46, 0.12, 1.0),
            emission_strength=3.6,
        ),
        "lamp_ivory": make_pbr_material(
            "Mat_LampIvory",
            base_color=(1.0, 0.95, 0.84, 1.0),
            roughness=0.14,
            emission_color=(1.0, 0.91, 0.75, 1.0),
            emission_strength=5.8,
        ),
        "slit_crisp_white": make_pbr_material(
            "Mat_SlitCrispWhite",
            base_color=(1.0, 0.98, 0.95, 1.0),
            roughness=0.10,
            emission_color=(1.0, 0.96, 0.90, 1.0),
            emission_strength=8.5,
        ),
        "cove_warm_amber": make_pbr_material(
            "Mat_CoveWarmAmber",
            base_color=(0.88, 0.62, 0.36, 1.0),
            roughness=0.30,
            emission_color=(1.0, 0.66, 0.32, 1.0),
            emission_strength=2.1,
        ),
        "holo_cyan_trim": make_pbr_material(
            "Mat_HoloCyanTrim",
            base_color=(0.22, 0.82, 1.0, 1.0),
            roughness=0.15,
            emission_color=(0.16, 0.76, 1.0, 1.0),
            emission_strength=5.2,
        ),
        "holomap_globe": make_pbr_material(
            "Mat_HolomapGlobe",
            tex.maps["holomap_globe"],
            roughness=0.12,
            emission_strength=4.6,
            alpha_blend=True,
            double_sided=True,
        ),
        "holomap_ring_cyan": make_pbr_material(
            "Mat_HolomapRingCyan",
            base_color=(0.20, 0.82, 1.0, 1.0),
            roughness=0.10,
            emission_color=(0.18, 0.78, 1.0, 1.0),
            emission_strength=6.5,
            alpha_blend=True,
            alpha_value=0.72,
            double_sided=True,
        ),
        "holomap_ring_magenta": make_pbr_material(
            "Mat_HolomapRingMagenta",
            base_color=(1.0, 0.32, 0.56, 1.0),
            roughness=0.10,
            emission_color=(1.0, 0.28, 0.52, 1.0),
            emission_strength=5.5,
            alpha_blend=True,
            alpha_value=0.76,
            double_sided=True,
        ),
        "holomap_cone": make_pbr_material(
            "Mat_HolomapCone",
            tex.maps["volumetric_beam"],
            roughness=0.10,
            emission_strength=3.6,
            alpha_blend=True,
            double_sided=True,
        ),
        "moonlight_lancet": make_pbr_material(
            "Mat_MoonlightLancet",
            base_color=(0.56, 0.80, 0.98, 1.0),
            roughness=0.18,
            emission_color=(0.58, 0.84, 1.0, 1.0),
            emission_strength=3.4,
        ),
        "rose_window": make_pbr_material(
            "Mat_RoseWindow",
            tex.maps["rose_window"],
            roughness=0.20,
            emission_strength=3.8,
        ),
        "volumetric_beam": make_pbr_material(
            "Mat_VolumetricMoonBeam",
            tex.maps["volumetric_beam"],
            roughness=0.50,
            emission_strength=1.15,
            alpha_blend=True,
            double_sided=False,
        ),
        "volumetric_beam_ribbon": make_pbr_material(
            "Mat_VolumetricMoonRibbon",
            tex.maps["volumetric_beam_ribbon"],
            roughness=0.50,
            emission_strength=1.25,
            alpha_blend=True,
            double_sided=True,
        ),
        "coruscant_tower": make_pbr_material(
            "Mat_CoruscantTower",
            tex.maps["coruscant_tower"],
            roughness=0.68,
            metallic=0.18,
            emission_strength=2.12,
        ),
        "council_skyline_pano": make_pbr_material(
            "Mat_CouncilSkylinePanorama",
            tex.maps["council_skyline_pano"],
            roughness=1.0,
            metallic=0.0,
            emission_strength=2.00,
            double_sided=True,
        ),
        "coruscant_spire_dark": make_pbr_material(
            "Mat_CoruscantSpireDark",
            base_color=(0.018, 0.026, 0.038, 1.0),
            roughness=0.52,
            metallic=0.24,
        ),
        "coruscant_storm_sky": make_pbr_material(
            "Mat_CoruscantStormSky",
            tex.maps["coruscant_storm_sky"],
            roughness=1.0,
            metallic=0.0,
            emission_strength=1.45,
            double_sided=True,
        ),
        "cloud_mist_ring": make_pbr_material(
            "Mat_CloudMistRing",
            tex.maps["cloud_mist_band"],
            roughness=0.98,
            emission_strength=0.95,
            alpha_blend=True,
            double_sided=True,
        ),
        "traffic_amber": make_pbr_material(
            "Mat_TrafficAmber",
            base_color=(0.98, 0.74, 0.34, 1.0),
            roughness=0.25,
            emission_color=(1.00, 0.70, 0.28, 1.0),
            emission_strength=2.20,
            double_sided=True,
        ),
        "traffic_cyan": make_pbr_material(
            "Mat_TrafficCyan",
            base_color=(0.34, 0.86, 1.00, 1.0),
            roughness=0.25,
            emission_color=(0.28, 0.84, 1.00, 1.0),
            emission_strength=2.20,
            double_sided=True,
        ),
        "traffic_red": make_pbr_material(
            "Mat_TrafficRed",
            base_color=(0.94, 0.34, 0.18, 1.0),
            roughness=0.25,
            emission_color=(0.96, 0.32, 0.16, 1.0),
            emission_strength=1.95,
            double_sided=True,
        ),
        "ziggurat_burning": make_pbr_material(
            "Mat_ZigguratBurning",
            tex.maps["ziggurat_burning"],
            roughness=0.78,
            metallic=0.06,
            emission_strength=4.8,
            normal_strength=0.95,
        ),
        "fire_smoke_plume": make_pbr_material(
            "Mat_FireSmokePlume",
            tex.maps["fire_smoke_plume"],
            roughness=0.90,
            emission_strength=4.8,
            alpha_blend=True,
            double_sided=True,
        ),
        "dark_steel": make_pbr_material(
            "Mat_DarkSteel",
            base_color=(0.065, 0.072, 0.088, 1.0),
            roughness=0.32,
            metallic=0.86,
        ),
        "beacon_red": make_pbr_material(
            "Mat_BeaconRed",
            base_color=(0.9, 0.12, 0.08, 1.0),
            roughness=0.20,
            emission_color=(1.0, 0.15, 0.08, 1.0),
            emission_strength=4.5,
        ),
        "cushion_crimson": make_pbr_material(
            "Mat_CushionCrimson",
            base_color=(0.16, 0.065, 0.055, 1.0),
            roughness=0.72,
            metallic=0.04,
        ),
        "hangar_magfield": make_pbr_material(
            "Mat_HangarMagField",
            tex.maps["hangar_magfield"],
            roughness=0.58,
            metallic=0.0,
            emission_strength=1.35,
            alpha_blend=True,
            double_sided=True,
        ),
        "collider": make_pbr_material("Mat_InvisibleCollider", invisible_collider=True),
    }


def export_glb(filepath: Path) -> tuple[float, int]:
    """Export the current Blender scene to a .glb and return (size_mb, total_tris)."""
    filepath.parent.mkdir(parents=True, exist_ok=True)
    # Count triangles after modifiers
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            eval_obj = obj.evaluated_get(depsgraph)
            mesh = eval_obj.to_mesh()
            mesh.calc_loop_triangles()
            total_tris += len(mesh.loop_triangles)
            eval_obj.to_mesh_clear()

    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=85,
        export_apply=True,
        export_yup=True,
        export_cameras=False,
        export_lights=False,
    )
    size_mb = filepath.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {filepath.name}: {size_mb:.2f} MB | {total_tris:,} tris")
    return size_mb, total_tris


# =============================================================================
# ZONE 1: Grand Processional Hall (temple_grand_hall.glb)
# Span: X [-20, +20], Y [-38, +38], Z [0, 27.4] (40 m x 76 m x 27.4 m, v1.9.0)
# =============================================================================


def build_grand_hall(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 1: Grand Processional Hall 40x76x27.4m (v1.9.0, Refs #16, #17, #24) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["marble_cream"],         # 0  Warm honed travertine floor & side slabs
        mats["crimson_carpet"],       # 1  Weathered terracotta-crimson runner
        mats["red_marble"],           # 2  Deep crimson-burgundy veined porphyry marble
        mats["bronze_gold"],          # 3  Dark brushed pewter / oxidized dark bronze
        mats["slate_floor"],          # 4  Dark honed side-aisle slate floor
        mats["monolithic_warm"],      # 5  Monumental warm-taupe monolithic wall stone (ZERO bricks!)
        mats["blast_door"],           # 6  Carved circular-emblem Temple doors
        mats["sconce_amber"],         # 7  Warm glowing amber sconce bulbs
        mats["red_marble_scorched"],  # 8  Scorched red porphyry marble (NO bricks on damaged pillars!)
        mats["dark_steel"],           # 9  Dark gunmetal rails & tracery
        mats["verdigris_rim"],        # 10 Subtle teal-slate oxidation ONLY on spiral collar diagonal bevel rim!
        mats["antique_bronze"],       # 11 Museum antique bronze for Jedi Master statues & sconce hoods
        mats["oculus_warm_glass"],    # 12 Soft warm-backlit oculus & clerestory windows (Ref #17!)
        mats["scorched_stone"],       # 13 Charred floor scorch rings & rubble
    ]

    # 1. Floors & Raised Central Crimson Walkway (-col) — 40 m wide x 76 m long!
    bm_floor = bmesh.new()
    # Sunken flanking aisles floor Z=0.0 (X: [-20.2, +20.2], Y: [-38.2, +38.2])
    bm_add_box(bm_floor, (0.0, 0.0, -0.35), (40.4, 76.4, 0.70), bevel=0.02, mat_idx=4)
    # Raised central processional walkway Z=0.40 (X: [-5.0, +5.0], Y: [-38, +38])
    bm_add_box(bm_floor, (0.0, 0.0, 0.20), (10.10, 76.2, 0.40), bevel=0.04, mat_idx=0)
    # Sleek beveled dark pewter-bronze floor curb trim strips along walkway edges
    for sx in (-5.10, 5.10):
        bm_add_box(bm_floor, (sx, 0.0, 0.16), (0.24, 76.0, 0.34), bevel=0.03, mat_idx=3)
    # Subtle bronze geometric framing strips inlaid flush along the runner margins
    for sx in (-2.66, 2.66):
        bm_add_box(bm_floor, (sx, 0.0, 0.402), (0.12, 75.4, 0.010), bevel=0.0, mat_idx=3)
    # Dramatic entrance blast scorch rings inside South breach
    for scx, scy, scr in ((-2.2, -33.5, 3.2), (3.4, -31.0, 2.6), (-5.8, -28.0, 2.8)):
        bm_add_cylinder(bm_floor, (scx, scy, 0.408 if abs(scx) < 4.9 else 0.008), scr, scr * 0.85, 0.012, segments=28, mat_idx=13)
    apply_box_uv(bm_floor, 0.24)

    # Fine-woven weathered terracotta-crimson ceremonial carpet runner at Z=0.408
    bm_carpet = bmesh.new()
    bm_add_box(bm_carpet, (0.0, 0.0, 0.404), (5.16, 75.4, 0.016), bevel=0.005, mat_idx=1)
    apply_planar_uv(bm_carpet, "XY", -2.58, 2.58, -37.7, 37.7)
    uv_l = bm_carpet.loops.layers.uv.active
    for f in bm_carpet.faces:
        for lp in f.loops:
            lp[uv_l].uv.y *= 14.0
    finalize_bmesh_object("GrandHall_Floor-col", bm_floor, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("GrandHall_CrimsonRunner", bm_carpet, materials=mat_list, uv_scale=None)

    # Wide side step-ramps connecting sunken aisles (Z=0.0) to central walkway (Z=0.40)
    bm_step_vis = bmesh.new()
    bm_step_col = bmesh.new()
    for sx in (-1.0, 1.0):
        for cy_step, w_step in ((0.0, 5.6), (-31.0, 5.2), (31.0, 5.2)):
            bm_add_stair_flight(
                bm_step_vis,
                bm_step_col,
                (sx * 6.25, cy_step, 0.0),
                (sx * 5.00, cy_step, 0.40),
                width=w_step,
                step_count=3,
                mat_tread=0,
                mat_trim=3,
                add_balustrades=False,
            )

    # 2. Monumental Hero Columns — 8 pairs (16 columns), 25.0 m cathedral height!
    bm_pillars = bmesh.new()
    bm_pillar_col = bmesh.new()
    pillar_ys = (-30.0, -21.4, -12.8, -4.2, 4.2, 12.8, 21.4, 30.0)
    scorched_set = {(-6.15, -30.0), (6.15, -30.0), (-6.15, -21.4)}

    for py in pillar_ys:
        for side in (-1.0, 1.0):
            px = side * 6.15
            is_scorched = (px, py) in scorched_set
            shaft_mat = 8 if is_scorched else 2
            drum_mat = 3

            plinth_base = [
                (1.28, 0.00),
                (1.22, 0.16),
                (1.02, 0.48),
                (0.94, 0.72),
                (1.22, 0.90),
                (1.24, 0.98),
                (1.18, 1.06),
            ]
            bm_add_revolved_profile(bm_pillars, (px, py), plinth_base, segments=32, mat_idx=shaft_mat)
            plinth_ring = [
                (1.20, 1.06),
                (1.24, 1.12),
                (1.22, 1.22),
                (0.94, 1.32),
                (0.88, 1.40),
            ]
            bm_add_revolved_profile(bm_pillars, (px, py), plinth_ring, segments=32, mat_idx=10)

            drum_profile = [
                (0.86, 1.40),
                (0.84, 2.02),
                (0.89, 2.10),
                (0.89, 2.22),
                (0.82, 2.30),
                (0.82, 3.02),
                (0.87, 3.10),
                (0.87, 3.18),
                (0.82, 3.26),
                (0.82, 3.96),
            ]
            bm_add_revolved_profile(bm_pillars, (px, py), drum_profile, segments=32, mat_idx=drum_mat)

            tilt_sign = -side * math.radians(33.0)
            collar_main = [
                (0.83, 3.18),
                (0.89, 3.28),
                (0.90, 4.30),
                (0.87, 4.40),
            ]
            bm_add_revolved_profile(
                bm_pillars, (px, py), collar_main, segments=32, mat_idx=3, tilt_rad=tilt_sign, tilt_axis="Y"
            )
            collar_bevel_rim = [
                (0.87, 4.40),
                (0.92, 4.48),
                (0.90, 4.72),
                (0.78, 4.84),
            ]
            bm_add_revolved_profile(
                bm_pillars, (px, py), collar_bevel_rim, segments=32, mat_idx=10, tilt_rad=tilt_sign, tilt_axis="Y"
            )

            if not is_scorched:
                sx_c = px - side * 0.88
                bm_add_cylinder(bm_pillars, (sx_c, py, 3.52), 0.08, 0.19, 0.28, segments=24, mat_idx=11)
                bm_add_cylinder(bm_pillars, (sx_c, py, 3.66), 0.20, 0.20, 0.04, segments=24, mat_idx=3)
                bm_add_cylinder(bm_pillars, (sx_c, py, 3.34), 0.04, 0.09, 0.14, segments=24, mat_idx=7)

            # Towering Ep.III-scale crimson-burgundy veined porphyry marble shaft (Z=3.55..23.95, 20.4m tall!)
            bm_add_cylinder(bm_pillars, (px, py, 13.75), 0.72, 0.64, 20.40, segments=32, cap_ends=False, mat_idx=shaft_mat)
            for ring_z, ring_r in ((11.40, 0.715), (18.20, 0.680)):
                bm_add_cylinder(bm_pillars, (px, py, ring_z), ring_r, ring_r, 0.18, segments=32, mat_idx=3)

            # Flared stepped dark pewter capital (Z=23.85..25.05)
            cap_profile = [
                (0.64, 23.85),
                (0.78, 24.10),
                (0.88, 24.38),
                (1.04, 24.75),
                (1.16, 25.05),
            ]
            bm_add_revolved_profile(bm_pillars, (px, py), cap_profile, segments=32, mat_idx=3)
            bm_add_cylinder(bm_pillar_col, (px, py, 12.5), 0.96, 0.70, 25.0, segments=12, mat_idx=0)

    # Low chamfered stone curb with angled buttress ramps + razor-sleek dark-pewter waist rail
    rail_spans = [(-30.0, -21.4), (-21.4, -12.8), (-12.8, -4.2), (4.2, 12.8), (12.8, 21.4), (21.4, 30.0)]
    for side in (-1.0, 1.0):
        rx = side * 6.05
        for y0, y1 in rail_spans:
            ymid = 0.5 * (y0 + y1)
            span = (y1 - y0) - 2.38
            bm_add_box(bm_pillars, (rx, ymid, 0.56), (0.24, span, 0.34), bevel=0.03, mat_idx=0)
            bm_add_box(bm_pillars, (rx, ymid, 0.74), (0.28, span + 0.06, 0.05), bevel=0.015, mat_idx=3)
            bm_add_box(bm_pillar_col, (rx, ymid, 0.65), (0.28, span, 0.50), bevel=0.0, mat_idx=0)
            for end_y, dir_y in ((y0 + 1.19, -1.0), (y1 - 1.19, 1.0)):
                bm_add_box(
                    bm_pillars,
                    (rx, end_y + dir_y * 0.22, 0.80),
                    (0.24, 0.52, 0.62),
                    bevel=0.03,
                    mat_idx=3,
                    rot_euler=(dir_y * math.radians(26.0), 0.0, 0.0),
                )
                bm_add_cylinder(bm_pillars, (rx, end_y - dir_y * 0.14, 1.18), 0.045, 0.012, 0.34, segments=24, mat_idx=11)
            bm_add_cylinder(
                bm_pillars,
                (rx, ymid, 1.16),
                0.038,
                0.038,
                span + 0.75,
                segments=24,
                mat_idx=3,
                rot_euler=(math.pi * 0.5, 0.0, 0.0),
            )

    apply_box_uv(bm_pillars, 0.26)
    finalize_bmesh_object("GrandHall_Pillars", bm_pillars, materials=mat_list, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("GrandHall_Pillars-colonly", bm_pillar_col, material=mats["collider"], hide_render=True)

    # 3. Upper Side Galleries (Z=4.60, X=±[12.8, 20.0]) + Towering Secondary Colonnade + 8 Statues + 4 Grand Stairs!
    bm_balc = bmesh.new()
    bm_balc_col = bmesh.new()

    for side in (-1.0, 1.0):
        # Upper gallery deck X = ±[12.8, 20.0], Y = [-38, +38], top surface Z = 4.60
        bx = side * 16.40
        bm_add_box(bm_balc, (bx, 0.0, 4.40), (7.20, 76.0, 0.40), bevel=0.04, mat_idx=5)
        bm_add_box(bm_balc_col, (bx, 0.0, 4.40), (7.20, 76.0, 0.40), bevel=0.0, mat_idx=0)
        bm_add_box(bm_balc, (side * 12.80, 0.0, 4.24), (0.36, 76.0, 0.48), bevel=0.05, mat_idx=3)

        # North & South stair top landing extensions (X = ±[9.4, 12.8], Y = ±[31.0, 37.6], Z = 4.60)
        for end_s in (-1.0, 1.0):
            ly = end_s * 34.30
            bm_add_box(bm_balc, (side * 11.10, ly, 4.40), (3.40, 6.60, 0.40), bevel=0.04, mat_idx=5)
            bm_add_box(bm_balc_col, (side * 11.10, ly, 4.40), (3.40, 6.60, 0.40), bevel=0.0, mat_idx=0)
            bm_add_box(bm_balc, (side * 9.52, ly, 5.12), (0.26, 6.40, 1.04), bevel=0.04, mat_idx=5)
            bm_add_box(bm_balc, (side * 9.52, ly, 5.66), (0.36, 6.50, 0.11), bevel=0.03, mat_idx=3)
            bm_add_box(bm_balc_col, (side * 9.52, ly, 5.12), (0.32, 6.40, 1.08), bevel=0.0, mat_idx=0)

        # Upper gallery balustrade along X = ±12.92 — cleanly split around Y = ±13.0 for the 2 Ceremonial Skybridges!
        for seg_y0, seg_y1 in ((-30.9, -14.8), (-11.2, 11.2), (14.8, 30.9)):
            ymid = 0.5 * (seg_y0 + seg_y1)
            slen = seg_y1 - seg_y0
            bm_add_box(bm_balc, (side * 12.92, ymid, 5.06), (0.26, slen, 0.92), bevel=0.04, mat_idx=5)
            bm_add_box(bm_balc, (side * 12.92, ymid, 5.58), (0.38, slen + 0.10, 0.12), bevel=0.03, mat_idx=3)
            bm_add_box(bm_balc_col, (side * 12.92, ymid, 5.10), (0.32, slen, 1.06), bevel=0.0, mat_idx=0)
        for by in (-29, -24, -19, -14.8, -11.2, -6, 0, 6, 11.2, 14.8, 19, 24, 29):
            bm_add_box(bm_balc, (side * 12.92, float(by), 5.12), (0.38, 0.30, 1.04), bevel=0.04, mat_idx=3)

        # Towering slim secondary outer colonnade along X = ±13.05
        outer_ys = (-31.0, -25.5, -20.0, -14.5, -9.0, 9.0, 14.5, 20.0, 25.5, 31.0)
        for ay in outer_ys:
            bm_add_cylinder(bm_balc, (side * 13.05, ay, 2.15), 0.34, 0.31, 4.10, segments=24, mat_idx=5)
            bm_add_revolved_profile(
                bm_balc,
                (side * 13.05, ay),
                [(0.52, 0.0), (0.48, 0.22), (0.40, 0.48), (0.35, 0.65)],
                segments=24,
                mat_idx=3,
            )
            for bz in (1.45, 2.85):
                bm_add_cylinder(bm_balc, (side * 13.05, ay, bz), 0.36, 0.36, 0.10, segments=24, mat_idx=3)
            bm_add_box(bm_balc_col, (side * 13.05, ay, 2.10), (0.76, 0.76, 4.20), bevel=0.0, mat_idx=0)

            bm_add_cylinder(bm_balc, (side * 13.05, ay, 14.725), 0.32, 0.27, 20.25, segments=24, mat_idx=5)
            bm_add_revolved_profile(
                bm_balc,
                (side * 13.05, ay),
                [(0.48, 4.60), (0.44, 4.82), (0.34, 5.10)],
                segments=24,
                mat_idx=3,
            )
            for bz in (8.80, 13.60, 18.60, 24.55):
                bm_add_cylinder(bm_balc, (side * 13.05, ay, bz), 0.34, 0.34, 0.14, segments=24, mat_idx=3)
            bm_add_box(bm_balc_col, (side * 13.05, ay, 14.70), (0.72, 0.72, 20.20), bevel=0.0, mat_idx=0)

        arch_pairs = [
            (-31.0, -25.5), (-25.5, -20.0), (-20.0, -14.5), (-14.5, -9.0),
            (-9.0, 9.0),
            (9.0, 14.5), (14.5, 20.0), (20.0, 25.5), (25.5, 31.0),
        ]
        for y0, y1 in arch_pairs:
            ymid = 0.5 * (y0 + y1)
            span = (y1 - y0) - 0.58
            # Lower colonnade arch strictly <= 4.08m so ZERO stonework pokes through the Z=4.20..4.60m 2nd-floor deck!
            bm_add_arch_rib(bm_balc, (side * 13.05, ymid, 2.50), span_x=span, rise_z=1.15 if span < 8.0 else 1.30, depth_y=0.66, thickness=0.28, axis="Y", segments=24, mat_idx=5)
            bm_add_arch_rib(bm_balc, (side * 13.05, ymid, 13.60), span_x=span, rise_z=min(2.10, span * 0.40), depth_y=0.58, thickness=0.30, axis="Y", segments=24, mat_idx=5)
            bm_add_arch_rib(bm_balc, (side * 13.05, ymid, 22.15), span_x=span, rise_z=min(2.50, span * 0.44), depth_y=0.64, thickness=0.38, axis="Y", segments=24, mat_idx=5)

        # 8 Monumental Antique-Bronze Jedi Master Statues (4 per side, cleanly clear of stairs Y=±[21.5..31.0] & columns!)
        for stat_y in (-17.5, -9.0, 9.0, 17.5):
            face_yaw = 0.0 if side < 0.0 else math.pi
            bm_add_sculpted_jedi_statue(
                bm_balc,
                bm_balc_col,
                (side * 10.05, stat_y, 0.0),
                facing_yaw=face_yaw,
                mat_plinth=0,
                mat_bronze=11,
                mat_trim=3,
                scale=1.12,
            )

        # 4 Wide Grand Staircases (2 per side, North & South, X=±10.9, Y=±21.5 -> ±31.0, Z=0.0 -> 4.60)
        for end_s in (-1.0, 1.0):
            bm_add_stair_flight(
                bm_step_vis,
                bm_step_col,
                (side * 10.9, end_s * 21.5, 0.0),
                (side * 10.9, end_s * 31.0, 4.60),
                width=3.20,
                step_count=18,
                mat_tread=4,
                mat_trim=3,
                add_balustrades=True,
                balustrade_height=1.05,
                balustrade_thick=0.26,
            )

    # 3b. Two Monumental Ceremonial Skybridges spanning Grand Hall galleries (Y = ±13.0, Z = 4.60, 4.1m clear headroom!)
    #     Gives vertical crossfire for 501st squads & elevated Force-Jump Slam dive perches for Jedi!
    for br_y in (-13.0, 13.0):
        # Main travertine bridge deck (X = [-12.92, +12.92], W = 3.40m, top Z = 4.60) + crimson center runner inlay
        bm_add_box(bm_balc, (0.0, br_y, 4.40), (25.84, 3.40, 0.40), bevel=0.04, mat_idx=5)
        bm_add_box(bm_balc, (0.0, br_y, 4.605), (25.20, 1.60, 0.02), bevel=0.0, mat_idx=1)
        bm_add_box(bm_balc_col, (0.0, br_y, 4.40), (25.84, 3.40, 0.40), bevel=0.0, mat_idx=0)
        # Sculpted pewter-bronze underside fascia & structural transverse arch ribs
        for edge_s in (-1.0, 1.0):
            bm_add_box(bm_balc, (0.0, br_y + edge_s * 1.66, 4.24), (25.84, 0.24, 0.44), bevel=0.04, mat_idx=3)
            # Low side balustrades with an open 2.8m center jump-down notch for Jedi Force-Jump Slams!
            for seg_x0, seg_x1 in ((-12.80, -1.45), (1.45, 12.80)):
                xmid = 0.5 * (seg_x0 + seg_x1)
                xlen = seg_x1 - seg_x0
                bm_add_box(bm_balc, (xmid, br_y + edge_s * 1.56, 5.02), (xlen, 0.22, 0.84), bevel=0.035, mat_idx=5)
                bm_add_box(bm_balc, (xmid, br_y + edge_s * 1.56, 5.49), (xlen + 0.08, 0.30, 0.10), bevel=0.025, mat_idx=3)
                bm_add_box(bm_balc_col, (xmid, br_y + edge_s * 1.56, 5.04), (xlen, 0.28, 0.96), bevel=0.0, mat_idx=0)
            for post_x in (-11.0, -6.5, -1.45, 1.45, 6.5, 11.0):
                bm_add_box(bm_balc, (post_x, br_y + edge_s * 1.56, 5.08), (0.30, 0.32, 0.98), bevel=0.035, mat_idx=3)
        # Decorative arched soffit haunches anchoring the skybridge into East & West gallery edges
        for haunch_s in (-1.0, 1.0):
            bm_add_box(bm_balc, (haunch_s * 11.4, br_y, 3.88), (2.8, 3.10, 0.65), bevel=0.08, mat_idx=3,
                       rot_euler=(0.0, haunch_s * math.radians(16), 0.0))

    apply_box_uv(bm_balc, 0.24)
    apply_box_uv(bm_step_vis, 0.28)
    finalize_bmesh_object("GrandHall_Balconies", bm_balc, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("GrandHall_Balconies-colonly", bm_balc_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("GrandHall_Stairs", bm_step_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("GrandHall_Stairs_ramp-colonly", bm_step_col, material=mats["collider"], hide_render=True)

    # 4. Perimeter Monolithic Walls (X=±20.0, Y=±38.0, H=26.6m) — exact 0.000m portal alignment!
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()

    for side in (-1.0, 1.0):
        wx = side * 20.35
        for y0, y1 in ((-38.0, -23.0), (-19.2, -4.0), (4.0, 19.2), (23.0, 38.0)):
            ymid = 0.5 * (y0 + y1)
            ylen = y1 - y0
            bm_add_box(bm_walls, (wx, ymid, 13.3), (0.70, ylen, 26.6), bevel=0.03, mat_idx=5)
            bm_add_box(bm_walls_col, (wx, ymid, 8.5), (0.70, ylen, 17.0), bevel=0.0, mat_idx=0)
        # Central doorway header Y=[-4,+4], Z=[4.15, 26.6] (cleanly beneath Z=4.20..4.60m 2nd-floor deck!)
        bm_add_box(bm_walls, (wx, 0.0, 15.375), (0.70, 8.2, 22.45), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (wx, 0.0, 10.575), (0.70, 8.2, 12.85), bevel=0.0, mat_idx=0)
        # SE / SW ground portal header Y=[-23.0, -19.2], Z=[4.15, 26.6]
        bm_add_box(bm_walls, (wx, -21.1, 15.375), (0.70, 3.85, 22.45), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (wx, -21.1, 10.575), (0.70, 3.85, 12.85), bevel=0.0, mat_idx=0)
        bm_add_temple_portal_frame(
            bm_walls, bm_walls_col, (side * 20.0, -21.1, 0.0),
            width=3.8, height=4.15, wall_thick=0.78, normal_axis="X",
            mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
            max_top_z=4.16,
        )
        # NE / NW ground + balcony portal transom Z=[4.15, 4.60] & upper header Z=[8.60, 26.6]
        bm_add_box(bm_walls, (wx, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.02, mat_idx=5)
        bm_add_box(bm_walls_col, (wx, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.0, mat_idx=0)
        bm_add_box(bm_walls, (wx, 21.1, 17.60), (0.70, 3.85, 18.00), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (wx, 21.1, 12.80), (0.70, 3.85, 8.40), bevel=0.0, mat_idx=0)
        bm_add_temple_portal_frame(
            bm_walls, bm_walls_col, (side * 20.0, 21.1, 0.0),
            width=3.8, height=4.15, wall_thick=0.78, normal_axis="X",
            mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
            max_top_z=4.16,
        )
        bm_add_temple_portal_frame(
            bm_walls, bm_walls_col, (side * 20.0, 21.1, 4.60),
            width=3.8, height=4.00, wall_thick=0.78, normal_axis="X",
            mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
        )
        bm_add_temple_portal_frame(
            bm_walls, bm_walls_col, (side * 20.0, 0.0, 0.0),
            width=8.0, height=4.15, wall_thick=0.80, normal_axis="X",
            mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
            max_top_z=4.16,
        )

        # Deep arched architectural side bays & slim fluted wall pilasters rising 26.6m along X=±19.75
        for bay_y in (-34.0, -28.5, -23.8, -18.4, -12.0, -6.5, 6.5, 12.0, 18.4, 23.8, 28.5, 34.0):
            bm_add_box(bm_walls, (side * 19.75, bay_y, 13.3), (0.65, 0.85, 26.6), bevel=0.07, mat_idx=5)
            bm_add_box(bm_walls, (side * 19.65, bay_y, 0.48), (0.86, 1.08, 0.96), bevel=0.06, mat_idx=3)
            bm_add_box(bm_walls, (side * 19.68, bay_y, 16.40), (0.78, 0.98, 0.34), bevel=0.05, mat_idx=3)
            bm_add_box(bm_walls_col, (side * 19.75, bay_y, 8.0), (0.70, 0.96, 16.0), bevel=0.0, mat_idx=0)
        for mid_y in (-31.2, -26.2, -15.2, -9.2, 9.2, 15.2, 26.2, 31.2):
            # Lower wall bay arch strictly <= 3.88m so ZERO trim clips into the Z=4.20..4.60m gallery deck!
            bm_add_arch_rib(bm_walls, (side * 19.82, mid_y, 2.45), span_x=4.6, rise_z=1.15, depth_y=0.45, thickness=0.28, axis="Y", segments=24, mat_idx=3)
            bm_add_arch_rib(bm_walls, (side * 19.82, mid_y, 16.5), span_x=4.6, rise_z=1.6, depth_y=0.45, thickness=0.35, axis="Y", segments=24, mat_idx=3)
            if mid_y > 0.0:
                bm_add_box(bm_walls, (side * 19.94, mid_y, 2.5), (0.10, 0.22, 3.0), bevel=0.02, mat_idx=7)
                bm_add_box(bm_walls, (side * 19.94, mid_y, 9.2), (0.10, 0.26, 4.4), bevel=0.02, mat_idx=7)
                bm_add_box(bm_walls, (side * 19.94, mid_y, 18.5), (0.10, 0.24, 3.8), bevel=0.02, mat_idx=7)
            elif mid_y == -9.2:
                bm_add_box(bm_walls, (side * 19.94, mid_y, 9.2), (0.10, 0.22, 3.4), bevel=0.02, mat_idx=7)

    # North Wall (Y = +38.0): Monumental 26.6m Apse + Oculus + Triple-Lancet Clerestory
    # Exact portal X=[-5, +5], Z=[0.4, 7.6] into shifted Council Approach Bridge!
    wy_n = 38.35
    for x0, x1 in ((-20.5, -5.0), (5.0, 20.5)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), wy_n, 13.3), (x1 - x0, 0.70, 26.6), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), wy_n, 8.5), (x1 - x0, 0.70, 17.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (0.0, wy_n + 0.16, 17.1), (10.4, 0.50, 19.0), bevel=0.03, mat_idx=5)
    bm_add_box(bm_walls_col, (0.0, wy_n, 12.3), (10.2, 0.70, 9.4), bevel=0.0, mat_idx=0)
    for fx in (-6.2, -4.6, 4.6, 6.2):
        bm_add_box(bm_walls, (fx, 37.78, 13.3), (0.76, 0.65, 26.4), bevel=0.07, mat_idx=5)
        bm_add_box(bm_walls, (fx, 37.68, 16.95), (0.90, 0.78, 0.38), bevel=0.05, mat_idx=3)
    bm_add_temple_portal_frame(
        bm_walls, bm_walls_col, (0.0, 38.0, 0.40),
        width=10.0, height=7.2, wall_thick=0.85, normal_axis="Y",
        mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
    )

    # Sculpted Beveled Sunburst Rose-Oculus Tracery (Z=13.80, R=2.75m)
    OC_Z = 13.80
    bm_add_torus_ring(bm_walls, (0.0, 37.76, OC_Z), major_r=2.90, minor_r=0.34, major_segs=48, minor_segs=24, mat_idx=5, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    bm_add_torus_ring(bm_walls, (0.0, 37.68, OC_Z), major_r=2.56, minor_r=0.12, major_segs=48, minor_segs=24, mat_idx=3, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    bm_add_torus_ring(bm_walls, (0.0, 37.74, OC_Z), major_r=1.52, minor_r=0.10, major_segs=36, minor_segs=24, mat_idx=5, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    bm_add_cylinder(bm_walls, (0.0, 37.74, OC_Z), 0.48, 0.38, 0.28, segments=32, mat_idx=11, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    for k in range(12):
        ang = 2.0 * math.pi * k / 12.0
        spoke_len = 2.48
        bm_add_box(
            bm_walls,
            (math.cos(ang) * (spoke_len * 0.52), 37.78, OC_Z + math.sin(ang) * (spoke_len * 0.52)),
            (spoke_len, 0.24, 0.15 if (k % 3 == 0) else 0.10),
            bevel=0.025,
            mat_idx=5 if (k % 3 == 0) else 3,
            rot_euler=(0.0, -ang, 0.0),
        )

    # Soaring Triple-Lancet Arched Clerestory Stone Mullion Tracery (Z=17.4..23.6)
    bm_add_box(bm_walls, (0.0, 37.72, 17.50), (6.80, 0.58, 0.38), bevel=0.05, mat_idx=5)
    for jx in (-3.05, 3.05):
        bm_add_box(bm_walls, (jx, 37.76, 19.95), (0.50, 0.52, 4.90), bevel=0.06, mat_idx=5)
    for mx_m in (-1.45, 0.0, 1.45):
        bm_add_box(bm_walls, (mx_m, 37.78, 20.65), (0.26 if mx_m == 0.0 else 0.19, 0.34, 5.75), bevel=0.03, mat_idx=5)
    for tz in (19.35, 21.25):
        bm_add_box(bm_walls, (0.0, 37.78, tz), (5.90, 0.30, 0.18), bevel=0.03, mat_idx=3)
    bm_add_arch_rib(bm_walls, (0.0, 37.74, 21.65), 6.10, 2.35, 0.56, 0.44, axis="X", segments=32, mat_idx=5)
    bm_add_arch_rib(bm_walls, (0.0, 37.68, 21.62), 5.82, 2.24, 0.24, 0.14, axis="X", segments=32, mat_idx=3)

    bm_north_win = bmesh.new()
    bm_add_cylinder(bm_north_win, (0.0, 37.98, OC_Z), 2.66, 2.66, 0.10, segments=48, cap_ends=True, mat_idx=12, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    cl_verts_f, cl_verts_b = [], []
    cl_profile = [(-2.85, 17.65), (2.85, 17.65)]
    for k in range(25):
        ang = math.pi * (k / 24.0)
        cl_profile.append((math.cos(ang) * 2.85, 21.65 + math.sin(ang) * 2.22))
    for px_w, pz_w in cl_profile:
        cl_verts_f.append(bm_north_win.verts.new((px_w, 37.94, pz_w)))
        cl_verts_b.append(bm_north_win.verts.new((px_w, 38.04, pz_w)))
    try:
        ff = bm_north_win.faces.new(list(reversed(cl_verts_f)))
        ff.material_index = 12
        fb = bm_north_win.faces.new(cl_verts_b)
        fb.material_index = 12
    except ValueError:
        pass
    apply_planar_uv(bm_north_win, "XZ", -4.2, 4.2, 10.6, 25.0)
    finalize_bmesh_object("GrandHall_NorthSkylineGlass", bm_north_win, materials=mat_list, uv_scale=None)

    # South Wall (Y = -38.0): Monumental 14.0m x 9.8m Breach Portal + Flanking 4.0m Side Breach Arches!
    wy_s = -38.35
    for x0, x1 in ((-20.5, -13.5), (13.5, 20.5)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), wy_s, 13.3), (x1 - x0, 0.70, 26.6), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), wy_s, 8.5), (x1 - x0, 0.70, 17.0), bevel=0.0, mat_idx=0)
    for side in (-1.0, 1.0):
        # Pier between central breach (±7.0) and side arch (±9.5..±13.5)
        bm_add_box(bm_walls, (side * 8.25, wy_s, 13.3), (2.5, 0.78, 26.6), bevel=0.04, mat_idx=5)
        bm_add_box(bm_walls_col, (side * 8.25, wy_s, 8.5), (2.5, 0.78, 17.0), bevel=0.0, mat_idx=0)
        # Header above side arch X=±[9.5, 13.5], Z=[4.2, 26.6]
        bm_add_box(bm_walls, (side * 11.5, wy_s, 15.4), (4.0, 0.70, 22.4), bevel=0.03, mat_idx=5)
        bm_add_box(bm_walls_col, (side * 11.5, wy_s, 11.6), (4.0, 0.70, 14.8), bevel=0.0, mat_idx=0)
        bm_add_arch_rib(bm_walls, (side * 11.5, -38.0, 2.55), span_x=3.9, rise_z=1.25, depth_y=0.95, thickness=0.30, axis="X", segments=24, mat_idx=3)
    # Header above central breach portal X=[-7.0, +7.0], Z=[10.2, 26.6]
    bm_add_box(bm_walls, (0.0, wy_s, 18.4), (14.4, 0.70, 16.4), bevel=0.03, mat_idx=5)
    bm_add_box(bm_walls_col, (0.0, wy_s, 14.6), (14.4, 0.70, 8.8), bevel=0.0, mat_idx=0)
    bm_add_arch_rib(bm_walls, (0.0, -37.82, 15.6), 13.0, 4.3, 0.62, 0.48, axis="X", segments=32, mat_idx=5)
    bm_add_box(bm_walls, (0.0, -37.78, 13.1), (14.2, 0.44, 0.38), bevel=0.04, mat_idx=3)
    bm_add_temple_portal_frame(
        bm_walls, bm_walls_col, (0.0, -38.0, 0.40),
        width=14.0, height=9.8, wall_thick=0.92, normal_axis="Y",
        mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
    )

    apply_box_uv(bm_walls, 0.20)
    finalize_bmesh_object("GrandHall_Walls", bm_walls, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("GrandHall_Walls-colonly", bm_walls_col, material=mats["collider"], hide_render=True)

    # 5. Soaring 27.4m Continuous Curved Barrel-Vaulted Ceiling & Structural Ribs
    bm_ceil = bmesh.new()
    for side in (-1.0, 1.0):
        bm_add_box(bm_ceil, (side * 13.25, 0.0, 25.45), (14.4, 77.0, 0.70), bevel=0.0, mat_idx=5)
    vault_segs = 32
    v_rings = []
    for vy in (-38.6, 38.6):
        ring = []
        for s in range(vault_segs + 1):
            ang = math.pi * (1.0 - s / vault_segs)
            vx = math.cos(ang) * 6.55
            vz = 24.15 + math.sin(ang) * 2.70
            ring.append(bm_ceil.verts.new((vx, vy, vz)))
        v_rings.append(ring)
    for s in range(vault_segs):
        f = bm_ceil.faces.new((v_rings[0][s], v_rings[0][s + 1], v_rings[1][s + 1], v_rings[1][s]))
        f.material_index = 5
    # Watertight outer dark roof cap Z=26.84..27.40 (strictly below Ziggurat podium base at Z=28.2!)
    bm_add_box(bm_ceil, (0.0, 0.0, 27.12), (41.4, 77.6, 0.56), bevel=0.0, mat_idx=5)

    for lx in (-13.05, -6.15, 6.15, 13.05):
        bm_add_box(bm_ceil, (lx, 0.0, 24.95), (1.02, 76.4, 0.78), bevel=0.05, mat_idx=3)
    for ry in (-34.0, -30.0, -21.4, -12.8, -4.2, 4.2, 12.8, 21.4, 30.0, 34.0):
        bm_add_arch_rib(bm_ceil, (0.0, ry, 24.05), span_x=12.8, rise_z=2.72, depth_y=0.86, thickness=0.48, axis="X", segments=32, mat_idx=5)
        bm_add_arch_rib(bm_ceil, (0.0, ry, 23.98), span_x=12.5, rise_z=2.62, depth_y=0.28, thickness=0.16, axis="X", segments=32, mat_idx=3)
        for side in (-1.0, 1.0):
            bm_add_box(bm_ceil, (side * 13.1, ry, 24.95), (13.8, 0.72, 0.68), bevel=0.04, mat_idx=5)

    apply_box_uv(bm_ceil, 0.20)
    finalize_bmesh_object("GrandHall_Ceiling", bm_ceil, materials=mat_list, uv_scale=None)

    # 6. Hanging Deep Indigo & Antique-Gold Jedi Order Banners (6 pairs = 12 grand 9.8m banners!)
    bm_ban = bmesh.new()
    bm_bar = bmesh.new()
    uv_l = bm_ban.loops.layers.uv.verify()
    for by in (-25.7, -17.1, -8.5, 8.5, 17.1, 25.7):
        for side in (-1.0, 1.0):
            bx = side * 9.55
            bm_add_cylinder(
                bm_bar,
                (bx, by, 20.45),
                0.072,
                0.072,
                2.95,
                segments=24,
                mat_idx=3,
                rot_euler=(0.0, math.pi * 0.5, 0.0),
            )
            nx_seg, nz_seg = 10, 16
            grid = []
            for iz in range(nz_seg + 1):
                vz = iz / nz_seg
                z_pos = 10.60 + vz * 9.80
                row_v = []
                for ix in range(nx_seg + 1):
                    ux = ix / nx_seg
                    x_pos = bx + (ux - 0.5) * 2.50
                    wave = (1.0 - vz) * 0.13 * math.sin(ux * math.pi * 3.0 + by * 0.4)
                    wave += (1.0 - vz) * 0.08 * math.sin(vz * math.pi * 2.0)
                    v = bm_ban.verts.new((x_pos, by + wave, z_pos))
                    row_v.append((v, ux, vz))
                grid.append(row_v)
            for iz in range(nz_seg):
                for ix in range(nx_seg):
                    v00, u00, w00 = grid[iz][ix]
                    v10, u10, w10 = grid[iz][ix + 1]
                    v11, u11, w11 = grid[iz + 1][ix + 1]
                    v01, u01, w01 = grid[iz + 1][ix]
                    f = bm_ban.faces.new((v00, v10, v11, v01))
                    for lp, (u_c, v_c) in zip(f.loops, [(u00, w00), (u10, w10), (u11, w11), (u01, w01)]):
                        lp[uv_l].uv = (u_c, v_c)

    apply_box_uv(bm_bar, 0.5)
    finalize_bmesh_object("GrandHall_BannerBars", bm_bar, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("GrandHall_Banners", bm_ban, material=mats["jedi_banner"], smooth_angle_deg=180.0, uv_scale=None)

    # 7. Interior South Breach Rubble (flanking X = ±[4.2, 13.0], keeping central lane X = [-3.8, +3.8] wide open!)
    bm_rub = bmesh.new()
    bm_rub_col = bmesh.new()
    gh_rubble_clusters = [
        (-5.6, -34.8, 0.0, 1.15),
        (5.8, -34.4, 0.0, 1.10),
        (-9.8, -33.2, 0.0, 1.05),
        (9.6, -32.6, 0.0, 1.00),
        (-4.5, -29.8, 0.40, 0.72),
        (8.4, -27.5, 0.0, 0.90),
    ]
    bm_add_breach_rubble(
        bm_rub, bm_rub_col, gh_rubble_clusters,
        mat_stone=5, mat_marble=0, mat_porphyry=8, mat_bronze=3, mat_scorch=13, seed=6621,
    )
    apply_box_uv(bm_rub, 0.42)
    finalize_bmesh_object("GrandHall_EntranceRubble", bm_rub, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("GrandHall_EntranceRubble-colonly", bm_rub_col, material=mats["collider"], hide_render=True)

    return export_glb(ENV_DIR / "temple_grand_hall.glb")


# =============================================================================
# ZONE 2: Jedi Archives (temple_archives.glb) — Refs #10, #11, #12
# Connects at X=+14, Y=[-4, +4]; Span: X [+14, +44], Y [-18, +18], Z [0, 14]
# =============================================================================


def build_archives(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 2: Jedi Archives (Refs #10, #11, #12) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["archives_floor"],    # 0  Glossy polished cream-ivory & muted cool-slate marble (NO diner checkerboard!)
        mats["archives_stone"],    # 1  Smooth dark charcoal-slate neoclassical walls (ZERO bricks!)
        mats["bronze_gold"],       # 2  Dark brushed pewter-bronze trim
        mats["holoshelf_lit"],     # 3  Ultra-dense glowing turquoise/cobalt/white holobook stacks
        mats["holoshelf_damaged"], # 4  Dark shattered South-West stealth bay stacks
        mats["dark_steel"],        # 5  Dark steel shelf mullions & reading booth accents
        mats["archives_trim"],     # 6  Honed pale ivory-pearl marble pedestals, balusters, cornices & reading tables
        mats["moonlight_lancet"],  # 7  Pale frosted blue moonlight lancet windows
        mats["rose_window"],       # 8  Gothic Rose Window tracery & moonlit stained glass
        mats["scorched_stone"],    # 9  Damaged South-West charred frames
        mats["blast_door"],        # 10 Monumental East double doors
        mats["lamp_ivory"],             # 11 Warm glowing amber-ivory reading lamps (Ref #11 & #12!)
        mats["antique_bronze"],         # 12 Museum antique bronze for Jedi Master busts (Ref #11!)
        mats["volumetric_beam"],        # 13 Translucent outer Fresnel volumetric moonlight cone veil (Ref #12!)
        mats["volumetric_beam_ribbon"], # 14 Lateral edge-faded crepuscular volumetric light ribbons
        mats["damaged_spark"],          # 15 Subtle severed-conduit spark/ember detail in damaged SW Archives bay
    ]

    # 1. Glossy Polished Cream-Ivory & Muted Cool-Slate Geometric Inlaid Marble Floor (Refs #11 & #12!)
    bm_floor = bmesh.new()
    bm_add_box(bm_floor, (29.0, 0.0, -0.35), (30.4, 36.4, 0.70), bevel=0.02, mat_idx=0)
    # Iconic Ref #11/#12 longitudinal cool-slate geometric border runners framing the central reading aisle
    for sy in (-4.25, -1.75, 1.75, 4.25):
        bm_add_box(bm_floor, (29.0, sy, 0.004), (29.6, 0.42, 0.012), bevel=0.0, mat_idx=1)
    # Subtle cross-aisle cool-slate bands aligned with every column bay (Ref #12!)
    for bx in (21.5, 25.5, 29.5, 33.5, 37.5, 41.0):
        bm_add_box(bm_floor, (bx, 0.0, 0.003), (0.48, 9.2, 0.010), bevel=0.0, mat_idx=1)
    apply_box_uv(bm_floor, 0.16)
    finalize_bmesh_object("Archives_Floor-col", bm_floor, materials=mat_list, uv_scale=None)

    # 2. Ultra-Dense Two-Story Luminous Cyan Holobook Stacks Recessed Behind Arched Bays (Refs #10, #11, #12!)
    bm_shelves_frame = bmesh.new()
    bm_shelves_col = bmesh.new()
    bm_holo_lit = bmesh.new()
    bm_holo_dmg = bmesh.new()

    stack_xs = (21.5, 25.5, 29.5, 33.5, 37.5, 41.0)
    for story_idx, z_base in enumerate((0.0, 4.60)):
        stack_h = 4.14 if story_idx == 0 else 4.45
        for sx in stack_xs:
            for side in (-1.0, 1.0):
                # South-West 3 stacks remain darkened & shattered for Order 66 stealth gameplay!
                is_damaged = (side < 0.0) and (sx <= 29.5)
                # Leave a wide 3.0m continuous walkable promenade along Y=±[6.20, 9.20] on BOTH floors!
                # On Floor 2, shorten the westernmost stack (sx=21.5) to Y=±14.40 so the West stair landing opens cleanly!
                y_inner = side * 9.20
                y_outer = side * (14.40 if (story_idx == 1 and sx == 21.5) else 17.50)
                y_mid = 0.5 * (y_inner + y_outer)
                stack_len = abs(y_outer - y_inner)

                tilt = math.radians(2.8) if (is_damaged and story_idx == 0 and sx == 25.5) else 0.0
                # Dark-steel shelf spine
                bm_add_box(
                    bm_shelves_frame,
                    (sx, y_mid, z_base + stack_h * 0.5),
                    (0.56, stack_len, stack_h),
                    bevel=0.025,
                    mat_idx=9 if is_damaged else 5,
                    rot_euler=(0.0, tilt, 0.0),
                )
                bm_add_box(
                    bm_shelves_col,
                    (sx, y_mid, z_base + stack_h * 0.5),
                    (0.76, stack_len + 0.16, stack_h),
                    bevel=0.0,
                    mat_idx=0,
                )

                # Glowing (or shattered dark) dense holobook panels on BOTH East & West stack faces
                target_bm = bm_holo_dmg if is_damaged else bm_holo_lit
                target_mat = 4 if is_damaged else 3
                for face_s in (-1.0, 1.0):
                    px = sx + face_s * 0.31
                    bm_add_box(
                        target_bm,
                        (px, y_mid, z_base + stack_h * 0.5),
                        (0.05, stack_len - 0.20, stack_h - 0.16),
                        bevel=0.0,
                        mat_idx=target_mat,
                        rot_euler=(0.0, tilt, 0.0),
                    )
                # Real 3D proud dark-steel vertical bay mullions along each stack (strictly within stack_len!)
                mull_ys = (-2.6, 0.0, 2.6) if stack_len >= 7.0 else (-1.4, 1.4)
                for ry in mull_ys:
                    if is_damaged and story_idx == 0 and ry == 0.0:
                        # Broken jagged sheared mullion stubs & twisted steel bracing in damaged SW bay
                        stub_h_bot = 1.15 if sx == 25.5 else 1.55
                        stub_h_top = 0.85 if sx == 25.5 else 1.05
                        bm_add_box(
                            bm_shelves_frame,
                            (sx + 0.05, y_mid + ry, z_base + stub_h_bot * 0.5),
                            (0.72, 0.13, stub_h_bot),
                            bevel=0.02,
                            mat_idx=9,
                            rot_euler=(math.radians(8.0), math.radians(6.0), 0.0),
                        )
                        bm_add_box(
                            bm_shelves_frame,
                            (sx - 0.06, y_mid + ry, z_base + stack_h - stub_h_top * 0.5),
                            (0.72, 0.13, stub_h_top),
                            bevel=0.02,
                            mat_idx=9,
                            rot_euler=(math.radians(-12.0), math.radians(-8.0), 0.0),
                        )
                        # Jagged sheared cross-beam hanging crookedly inside blasted holobook cavity (never blocking aisle!)
                        bm_add_box(
                            bm_shelves_frame,
                            (sx + 0.14, y_mid + 0.35, z_base + 2.35),
                            (0.38, 1.35, 0.14),
                            bevel=0.02,
                            mat_idx=5,
                            rot_euler=(math.radians(22.0), math.radians(14.0), math.radians(10.0)),
                        )
                    else:
                        bm_add_box(
                            bm_shelves_frame,
                            (sx, y_mid + ry, z_base + stack_h * 0.5),
                            (0.70, 0.12, stack_h),
                            bevel=0.015,
                            mat_idx=9 if is_damaged else 5,
                        )

                # Damaged SW bay storytelling: charred beveled blast framing, recessed scorched conduits (>=24 segs) tucked cleanly along stack!
                if is_damaged and story_idx == 0:
                    bm_add_box(
                        bm_shelves_frame,
                        (sx, y_inner - 0.12, z_base + 0.42),
                        (0.78, 0.36, 0.84),
                        bevel=0.055,
                        mat_idx=9,
                        rot_euler=(math.radians(-4.0), math.radians(3.0), 0.0),
                    )
                    bm_add_box(
                        bm_shelves_frame,
                        (sx, y_inner - 0.10, z_base + stack_h - 0.36),
                        (0.84, 0.42, 0.54),
                        bevel=0.055,
                        mat_idx=9,
                        rot_euler=(math.radians(9.0), math.radians(-5.0), 0.0),
                    )
                    # Recessed scorched armored power conduit pipes (24 segs) tucked tightly along damaged stack faces
                    for c_off_z, c_rad in ((1.25, 0.062), (2.35, 0.052), (3.25, 0.048)):
                        for face_s in (-1.0, 1.0):
                            cx_p = sx + face_s * 0.34
                            bm_add_cylinder(
                                bm_shelves_frame,
                                (cx_p, y_mid + 0.85, z_base + c_off_z),
                                c_rad,
                                c_rad,
                                3.60,
                                segments=24,
                                mat_idx=5,
                                rot_euler=(math.pi * 0.5, 0.0, 0.0),
                            )
                            for fl_y in (y_mid + 2.2, y_mid - 0.4):
                                bm_add_cylinder(
                                    bm_shelves_frame,
                                    (cx_p, fl_y, z_base + c_off_z),
                                    c_rad * 1.40,
                                    c_rad * 1.40,
                                    0.14,
                                    segments=24,
                                    mat_idx=9,
                                    rot_euler=(math.pi * 0.5, 0.0, 0.0),
                                )
                    # Overhead jagged shattered framing & spark stub strictly above head height (Z>=2.45m) inside SW stack entrance
                    bm_add_box(
                        bm_shelves_frame,
                        (sx + 0.25, y_inner - 0.25, z_base + 3.45),
                        (0.82, 0.22, 0.18),
                        bevel=0.03,
                        mat_idx=9,
                        rot_euler=(math.radians(14.0), math.radians(-20.0), math.radians(12.0)),
                    )
                    bm_add_cylinder(
                        bm_shelves_frame,
                        (sx + 0.36, y_mid - 1.15, z_base + 2.55),
                        0.052,
                        0.030,
                        0.12,
                        segments=24,
                        mat_idx=15,
                        rot_euler=(math.radians(52.0), math.radians(22.0), 0.0),
                    )
                    # Compact low beveled debris shards hugging the shelf plinth (never jutting into walking lanes!)
                    for r_idx, (rx_o, ry_o, rsx, rsy, rsz, ryaw) in enumerate((
                        (-0.44, 2.4, 0.38, 0.32, 0.14, 0.42),
                        (0.42, 1.4, 0.34, 0.28, 0.12, -0.68),
                        (-0.40, -0.9, 0.40, 0.30, 0.14, 1.12),
                        (0.42, -2.1, 0.36, 0.32, 0.13, 0.85),
                    )):
                        bm_add_box(
                            bm_shelves_frame,
                            (sx + rx_o, y_mid + ry_o, z_base + rsz * 0.45),
                            (rsx, rsy, rsz),
                            bevel=0.03,
                            mat_idx=9 if (r_idx % 2 == 0) else 1,
                            rot_euler=(math.radians(5.0), math.radians(-4.0), ryaw),
                        )

    # Outer perimeter recessed luminous holobook gallery walls on BOTH levels (strictly solid with matching colliders,
    # and cleanly SKIPPED across ALL 3 ground-floor portals so ZERO walk-through walls exist anywhere in the Archives!)
    for story_idx, z_base in enumerate((0.0, 4.60)):
        wall_h = 4.05 if story_idx == 0 else 4.35
        for sx in (19.5, 23.5, 27.5, 31.5, 35.5, 39.25):
            for side in (-1.0, 1.0):
                # Never cover the 3 open ground-floor perimeter portals (North X=23.5, 35.5; South X=35.5)!
                if story_idx == 0:
                    if side > 0.0 and sx in (23.5, 35.5):
                        continue
                    if side < 0.0 and sx == 35.5:
                        continue
                is_damaged = (side < 0.0) and (sx < 30.0)
                t_bm = bm_holo_dmg if is_damaged else bm_holo_lit
                t_mat = 4 if is_damaged else 3
                # Keep the westernmost bay (sx=19.5) strictly east of the West staircase opening (X>=19.75)
                panel_cx = 20.45 if sx == 19.5 else sx
                panel_w = 1.32 if sx == 19.5 else 3.35
                # Outer wall recessed holoshelves (Y = ±17.62) + solid backing frame + watertight flush collider!
                bm_add_box(t_bm, (panel_cx, side * 17.58, z_base + wall_h * 0.5), (panel_w, 0.10, wall_h - 0.12), bevel=0.0, mat_idx=t_mat)
                bm_add_box(bm_shelves_frame, (panel_cx, side * 17.74, z_base + wall_h * 0.5), (panel_w + 0.14, 0.24, wall_h + 0.04), bevel=0.02, mat_idx=9 if is_damaged else 5)
                bm_add_box(bm_shelves_col, (panel_cx, side * 17.74, z_base + wall_h * 0.5), (panel_w + 0.14, 0.42, wall_h + 0.06), bevel=0.0, mat_idx=0)

    # Main Aisle Set Dressing: Ref #11 Sculpted Antique-Bronze Jedi Master Busts on Paneled Marble Pedestals
    # + Ref #11/#12 Circular Marble Reading-Table Islands with Warm Glowing Reading Lamps!
    bm_decor = bmesh.new()
    bm_decor_col = bmesh.new()

    for idx_b, bx in enumerate(stack_xs):
        for side in (-1.0, 1.0):
            # Face inward across the central nave (+Y pedestals face -Y, -Y pedestals face +Y)
            f_yaw = -math.pi * 0.5 if side > 0.0 else math.pi * 0.5
            bm_add_sculpted_jedi_bust(
                bm_decor,
                bm_decor_col,
                (bx, side * 4.78, 0.0),
                facing_yaw=f_yaw,
                mat_pedestal=6,
                mat_trim=1,
                mat_bronze=12,
                variant=idx_b + (0 if side > 0 else 1),
            )

    # 3 Ref #11/#12 Circular Cream-Marble Reading-Table Islands down center aisle (X = 22.0, 28.4, 34.6, Y = 0.0)
    # Cleanly spaced between dynamic holo_table anchors (25.0, 31.5, 37.5) & spawns!
    for rx_isl in (22.0, 28.4, 34.6):
        bm_add_archives_reading_island(
            bm_decor,
            bm_decor_col,
            (rx_isl, 0.0, 0.0),
            mat_marble=6,
            mat_dark=5,
            mat_bronze=2,
            mat_lamp=11,
        )

    apply_box_uv(bm_shelves_frame, 0.28)
    apply_box_uv(bm_holo_lit, 0.26)
    apply_box_uv(bm_holo_dmg, 0.26)
    apply_box_uv(bm_decor, 0.45)
    finalize_bmesh_object("Archives_ShelfFrames", bm_shelves_frame, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_Shelves-colonly", bm_shelves_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("Archives_HoloPanels_Lit", bm_holo_lit, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_HoloPanels_Damaged", bm_holo_dmg, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_BustsAndTables", bm_decor, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Archives_BustsAndTables-colonly", bm_decor_col, material=mats["collider"], hide_render=True)

    # 3. Upper Mezzanine Balcony (Z=4.60) + Bold Profiled Cornices + Turned Balustrade Spindles + Round Tapered Columns (Ref #12!)
    bm_mezz = bmesh.new()
    bm_mezz_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()

    def add_turned_spindle(px_s: float, py_s: float, z0_s: float) -> None:
        """Slender turned neoclassical stone balustrade spindle (Ref #12!)."""
        sp_prof = [
            (0.068, z0_s + 0.00),
            (0.068, z0_s + 0.07),
            (0.042, z0_s + 0.14),
            (0.056, z0_s + 0.34),
            (0.048, z0_s + 0.56),
            (0.036, z0_s + 0.66),
            (0.062, z0_s + 0.72),
            (0.062, z0_s + 0.78),
        ]
        bm_add_revolved_profile(bm_mezz, (px_s, py_s), sp_prof, segments=24, mat_idx=6)

    for side in (-1.0, 1.0):
        ymid = side * 11.80
        # Main mezzanine deck X=[19.6, 44.0], Y=±[5.6, 18.0]
        bm_add_box(bm_mezz, (31.8, ymid, 4.38), (24.4, 12.4, 0.44), bevel=0.04, mat_idx=1)
        bm_add_box(bm_mezz_col, (31.8, ymid, 4.38), (24.4, 12.4, 0.44), bevel=0.0, mat_idx=0)
        # West top stair landing X=[14.0, 19.6], Y=±[14.6, 18.0]
        bm_add_box(bm_mezz, (16.8, side * 16.3, 4.38), (5.6, 3.4, 0.44), bevel=0.04, mat_idx=1)
        bm_add_box(bm_mezz_col, (16.8, side * 16.3, 4.38), (5.6, 3.4, 0.44), bevel=0.0, mat_idx=0)

        # Bold multi-tiered profiled dark charcoal-slate balcony entablature & cornice along Y=±5.55 (EXACT Ref #12!)
        bm_add_box(bm_mezz, (29.8, side * 5.72, 4.10), (21.2, 0.68, 0.32), bevel=0.04, mat_idx=1)
        bm_add_box(bm_mezz, (29.8, side * 5.56, 4.34), (21.2, 0.78, 0.24), bevel=0.04, mat_idx=1)
        bm_add_box(bm_mezz, (29.8, side * 5.44, 4.54), (21.2, 0.62, 0.18), bevel=0.03, mat_idx=6)
        # Subtle dark bronze trim line recessed along cornice frieze
        bm_add_box(bm_mezz, (29.8, side * 5.38, 4.22), (21.2, 0.10, 0.10), bevel=0.01, mat_idx=2)

        # Sloped neoclassical balustrade base curb + handrail + closely-spaced turned spindles (Ref #12!)
        bm_add_box(bm_mezz, (29.9, side * 5.55, 4.72), (20.8, 0.32, 0.22), bevel=0.03, mat_idx=1)
        bm_add_box(bm_mezz, (29.9, side * 5.55, 5.64), (21.0, 0.40, 0.14), bevel=0.03, mat_idx=6)
        bm_add_box(bm_mezz_col, (29.9, side * 5.55, 5.15), (20.8, 0.42, 1.12), bevel=0.0, mat_idx=0)
        bx = 20.0
        while bx <= 39.6:
            # Skip where column newels stand
            if all(abs(bx - cx_c) > 0.36 for cx_c in stack_xs):
                add_turned_spindle(bx, side * 5.55, 4.82)
            bx += 0.34

        # Balustrade along West mezzanine edge overlooking stairwell (X=19.65, Y=±[5.6, 14.6])
        bm_add_box(bm_mezz, (19.65, side * 10.1, 5.15), (0.32, 8.8, 1.08), bevel=0.04, mat_idx=1)
        bm_add_box(bm_mezz_col, (19.65, side * 10.1, 5.15), (0.38, 8.8, 1.12), bevel=0.0, mat_idx=0)

        # Iconic Round Tapered Dark Fluted Flanking Columns on Ref #11/#12 Sleek Sloped Stone Buttress Plinths!
        for cx in stack_xs:
            # Sleek classical stepped plinth base + Ref #11 clean triangular-profile buttress fin hugging the column!
            bm_add_box(bm_mezz, (cx, side * 5.78, 0.56), (0.84, 1.02, 1.12), bevel=0.04, mat_idx=6)
            bm_add_box(bm_mezz, (cx, side * 5.78, 1.15), (0.90, 1.08, 0.08), bevel=0.02, mat_idx=1)
            # Clean vertical wedge buttress fin tapering smoothly up from pedestal top (Z=1.18) into round column shaft (Z=2.05)
            bw_h = 0.24
            y_front = side * 5.26
            y_back = side * 5.84
            w_pts = [
                (cx - bw_h, y_front, 1.16),
                (cx + bw_h, y_front, 1.16),
                (cx + bw_h, y_back, 1.16),
                (cx - bw_h, y_back, 1.16),
                (cx - bw_h, y_back, 2.08),
                (cx + bw_h, y_back, 2.08),
            ]
            wv = [bm_mezz.verts.new(p) for p in w_pts]
            for f_idx in ((0, 1, 5, 4), (1, 2, 5), (0, 4, 3), (2, 3, 4, 5), (0, 3, 2, 1)):
                try:
                    fw = bm_mezz.faces.new([wv[i] for i in f_idx])
                    fw.material_index = 6
                except ValueError:
                    pass
            # Ground-floor round tapered dark fluted column (Z=1.16..4.05, 28 segs!)
            bm_add_cylinder(bm_mezz, (cx, side * 5.82, 2.66), 0.38, 0.34, 3.00, segments=28, mat_idx=1)
            # Classical molded column capital directly under mezzanine cornice
            cap_low = [(0.34, 3.82), (0.42, 3.94), (0.50, 4.10), (0.52, 4.22)]
            bm_add_revolved_profile(bm_mezz, (cx, side * 5.82), cap_low, segments=28, mat_idx=6)

            # Mezzanine balustrade newel pedestal block aligned with column (Ref #12!)
            bm_add_box(bm_mezz, (cx, side * 5.58, 5.18), (0.64, 0.64, 1.14), bevel=0.04, mat_idx=1)
            bm_add_box(bm_mezz, (cx, side * 5.58, 5.78), (0.72, 0.72, 0.10), bevel=0.025, mat_idx=6)

            # Upper-gallery round tapered dark column rising from Z=5.80 up to vault spring Z=9.65!
            bm_add_cylinder(bm_mezz, (cx, side * 5.82, 7.65), 0.34, 0.29, 3.85, segments=28, mat_idx=1)
            cap_hi = [(0.29, 9.30), (0.38, 9.44), (0.48, 9.65), (0.52, 9.80)]
            bm_add_revolved_profile(bm_mezz, (cx, side * 5.82), cap_hi, segments=28, mat_idx=6)
            bm_add_box(bm_mezz_col, (cx, side * 5.82, 4.95), (0.76, 0.76, 9.90), bevel=0.0, mat_idx=0)

        # Arched bay headers between columns on BOTH ground & upper stories (ground arch <= 3.96m < 4.16m mezzanine soffit!)
        for x0, x1 in ((21.5, 25.5), (25.5, 29.5), (29.5, 33.5), (33.5, 37.5), (37.5, 41.0)):
            xmid = 0.5 * (x0 + x1)
            span = (x1 - x0) - 0.68
            bm_add_arch_rib(bm_mezz, (xmid, side * 5.85, 2.82), span, 0.88, 0.55, 0.26, axis="X", segments=24, mat_idx=1)
            bm_add_arch_rib(bm_mezz, (xmid, side * 5.85, 8.35), span, 1.05, 0.55, 0.32, axis="X", segments=24, mat_idx=1)

        # Wide West Staircases ascending from Y=±5.8 (Z=0.0) to Y=±14.6 (Z=4.60) along X=16.8
        bm_add_stair_flight(
            bm_st_vis,
            bm_st_col,
            (16.8, side * 5.8, 0.0),
            (16.8, side * 14.6, 4.60),
            width=3.20,
            step_count=18,
            mat_tread=1,
            mat_trim=2,
            add_balustrades=True,
            balustrade_height=1.05,
            balustrade_thick=0.26,
        )

    # East Cross-Walkway connecting North & South mezzanines under the 3 lancet windows (Ref #12!)
    bm_add_box(bm_mezz, (41.8, 0.0, 4.38), (4.4, 11.4, 0.44), bevel=0.04, mat_idx=1)
    bm_add_box(bm_mezz_col, (41.8, 0.0, 4.38), (4.4, 11.4, 0.44), bevel=0.0, mat_idx=0)
    bm_add_box(bm_mezz, (39.72, 0.0, 4.18), (0.64, 11.4, 0.52), bevel=0.04, mat_idx=1)
    bm_add_box(bm_mezz, (39.62, 0.0, 4.52), (0.52, 11.4, 0.16), bevel=0.03, mat_idx=6)
    bm_add_box(bm_mezz, (39.72, 0.0, 4.72), (0.32, 11.2, 0.22), bevel=0.03, mat_idx=1)
    bm_add_box(bm_mezz, (39.72, 0.0, 5.64), (0.40, 11.4, 0.14), bevel=0.03, mat_idx=6)
    bm_add_box(bm_mezz_col, (39.72, 0.0, 5.15), (0.42, 11.2, 1.12), bevel=0.0, mat_idx=0)
    by = -5.0
    while by <= 5.05:
        add_turned_spindle(39.72, by, 4.82)
        by += 0.34

    apply_box_uv(bm_mezz, 0.22)
    apply_box_uv(bm_st_vis, 0.28)
    finalize_bmesh_object("Archives_Mezzanine", bm_mezz, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Archives_Mezzanine-colonly", bm_mezz_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("Archives_Stairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)

    # 4. Smooth Dark Charcoal-Slate Perimeter Walls + East Gothic Rose Window + 3 Pointed Lancet Windows (Ref #12!)
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()

    # North Wall (Y=+18.0): open 2 arched aisle portals centered on library aisles X=[22.1,24.9] & X=[34.1,36.9]
    for x0, x1 in ((13.8, 22.1), (24.9, 34.1), (36.9, 44.2)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), 18.35, 7.0), (x1 - x0, 0.70, 14.0), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), 18.35, 7.0), (x1 - x0, 0.70, 14.0), bevel=0.0, mat_idx=0)
    for ax_n in (23.5, 35.5):
        bm_add_box(bm_walls, (ax_n, 18.35, 9.075), (2.85, 0.70, 9.85), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (ax_n, 18.35, 9.075), (2.85, 0.70, 9.85), bevel=0.0, mat_idx=0)
        bm_add_temple_portal_frame(
            bm_walls, bm_walls_col, (ax_n, 18.0, 0.0),
            width=2.8, height=4.15, wall_thick=0.76, normal_axis="Y",
            mat_stone=6, mat_bronze=2, mat_door=10, mat_sconce=11, open_doors=True,
            max_top_z=4.14,
        )

    # South Wall (Y=-18.0): open flank portal X=[34.1, 36.9] connecting into SE Guardhouse
    for x0, x1 in ((13.8, 34.1), (36.9, 44.2)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), -18.35, 7.0), (x1 - x0, 0.70, 14.0), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), -18.35, 7.0), (x1 - x0, 0.70, 14.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (35.5, -18.35, 9.075), (2.85, 0.70, 9.85), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (35.5, -18.35, 9.075), (2.85, 0.70, 9.85), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(
        bm_walls, bm_walls_col, (35.5, -18.0, 0.0),
        width=2.8, height=4.15, wall_thick=0.76, normal_axis="Y",
        mat_stone=6, mat_bronze=2, mat_door=10, mat_sconce=11, open_doors=True,
        max_top_z=4.14,
    )

    # West Wall (X=+14.0) matching Grand Hall East ground doorway Y=[-4,+4], Z=[0, 4.15] (zero 2nd-floor hole!)
    for y0, y1 in ((-18.4, -4.0), (4.0, 18.4)):
        bm_add_box(bm_walls, (13.65, 0.5 * (y0 + y1), 7.0), (0.70, y1 - y0, 14.0), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (13.65, 0.5 * (y0 + y1), 7.0), (0.70, y1 - y0, 14.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (13.65, 0.0, 9.075), (0.70, 8.2, 9.85), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (13.65, 0.0, 9.075), (0.70, 8.2, 9.85), bevel=0.0, mat_idx=0)

    # East Gothic Cathedral End Wall (X=+44.0): split Y=[-2.0, +2.0], Z=[0, 4.15] for East Training Dojo portal!
    # Preserves all 3 Gothic Lancets (Z>=6.15) & Rose Window (Z=11.45) completely untouched.
    for y0, y1 in ((-18.4, -2.0), (2.0, 18.4)):
        bm_add_box(bm_walls, (44.35, 0.5 * (y0 + y1), 7.3), (0.70, y1 - y0, 14.6), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (44.35, 0.5 * (y0 + y1), 7.3), (0.70, y1 - y0, 14.6), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (44.35, 0.0, 9.375), (0.70, 4.1, 10.45), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (44.35, 0.0, 9.375), (0.70, 4.1, 10.45), bevel=0.0, mat_idx=0)

    # Parted monumental East double door leaves framing open portal into East Training Dojo
    for dy_d in (-2.02, 2.02):
        bm_add_box(bm_walls, (43.92, dy_d, 2.05), (0.34, 0.42, 4.10), bevel=0.04, mat_idx=10)
    bm_add_box(bm_walls, (43.82, -2.28, 2.02), (0.48, 0.46, 4.04), bevel=0.05, mat_idx=6)
    bm_add_box(bm_walls, (43.82, 2.28, 2.02), (0.48, 0.46, 4.04), bevel=0.05, mat_idx=6)
    bm_add_box(bm_walls, (43.80, 0.0, 4.02), (0.52, 5.10, 0.24), bevel=0.04, mat_idx=2)
    # Small glowing central Gothic oculus-triangle window right above ground door (Ref #11 & #12!)
    bm_add_box(bm_walls, (43.86, 0.0, 5.15), (0.14, 0.58, 0.62), bevel=0.02, mat_idx=7)

    # 3 Tall Pointed Gothic Lancet Windows glowing pale night moonlight (Ref #12!)
    for ly, lh in ((-3.2, 2.75), (0.0, 3.35), (3.2, 2.75)):
        z_bot = 6.15
        spring_h = lh * 0.60
        arch_rise = lh * 0.44
        half_lw = 0.58
        bm_add_box(bm_walls, (43.78, ly - half_lw - 0.14, z_bot + spring_h * 0.5), (0.44, 0.28, spring_h), bevel=0.04, mat_idx=6)
        bm_add_box(bm_walls, (43.78, ly + half_lw + 0.14, z_bot + spring_h * 0.5), (0.44, 0.28, spring_h), bevel=0.04, mat_idx=6)
        bm_add_box(bm_walls, (43.78, ly, z_bot - 0.12), (0.48, (half_lw + 0.28) * 2.0, 0.24), bevel=0.04, mat_idx=6)
        bm_add_arch_rib(
            bm_walls,
            (43.78, ly, z_bot + spring_h),
            span_x=half_lw * 2.0,
            rise_z=arch_rise,
            depth_y=0.44,
            thickness=0.28,
            axis="Y",
            segments=24,
            pointed=True,
            mat_idx=6,
        )
        pane_profile_yz = [(ly - half_lw, z_bot), (ly + half_lw, z_bot)]
        for k in range(13):
            ang = math.pi * (k / 12.0)
            py_p = ly + math.cos(ang) * half_lw
            pz_p = z_bot + spring_h + (math.sin(ang) ** 0.78) * arch_rise
            pane_profile_yz.append((py_p, pz_p))
        front_v = [bm_walls.verts.new((43.84, py_p, pz_p)) for py_p, pz_p in pane_profile_yz]
        back_v = [bm_walls.verts.new((43.98, py_p, pz_p)) for py_p, pz_p in pane_profile_yz]
        try:
            f_front = bm_walls.faces.new(front_v)
            f_front.material_index = 7
            f_back = bm_walls.faces.new(list(reversed(back_v)))
            f_back.material_index = 7
            n_p = len(front_v)
            for idx in range(n_p):
                nxt = (idx + 1) % n_p
                fs = bm_walls.faces.new((front_v[idx], front_v[nxt], back_v[nxt], back_v[idx]))
                fs.material_index = 7
        except ValueError:
            pass
        bm_add_box(bm_walls, (43.78, ly, z_bot + (spring_h + arch_rise * 0.8) * 0.5), (0.12, 0.07, spring_h + arch_rise * 0.8), bevel=0.015, mat_idx=1)

    # Slender round neoclassical half-columns framing the East apse wall (Ref #12!)
    for py in (-5.5, -1.75, 1.75, 5.5):
        bm_add_cylinder(bm_walls, (43.76, py, 7.1), 0.34, 0.30, 13.8, segments=24, mat_idx=1)
        bm_add_cylinder(bm_walls, (43.76, py, 6.0), 0.44, 0.44, 0.24, segments=24, mat_idx=6)

    apply_box_uv(bm_walls, 0.22)
    finalize_bmesh_object("Archives_Walls", bm_walls, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_Walls-colonly", bm_walls_col, material=mats["collider"], hide_render=True)

    # Iconic Gothic Rose Window on East End Wall (X=43.82, Y=0, Z=11.45, R=1.65m)
    bm_rose_frame = bmesh.new()
    bm_rose_glass = bmesh.new()
    bm_add_torus_ring(
        bm_rose_frame,
        (43.80, 0.0, 11.45),
        major_r=1.78,
        minor_r=0.22,
        major_segs=36,
        minor_segs=24,
        mat_idx=6,
        rot_euler=(0.0, math.pi * 0.5, 0.0),
    )
    bm_add_cylinder(
        bm_rose_glass,
        (43.92, 0.0, 11.45),
        1.68,
        1.68,
        0.10,
        segments=36,
        cap_ends=True,
        mat_idx=8,
        rot_euler=(0.0, math.pi * 0.5, 0.0),
    )
    apply_box_uv(bm_rose_frame, 0.35)
    apply_planar_uv(bm_rose_glass, "YZ", -1.70, 1.70, 11.45 - 1.70, 11.45 + 1.70)
    finalize_bmesh_object("Archives_RoseFrame", bm_rose_frame, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Archives_RoseGlass", bm_rose_glass, materials=mat_list, uv_scale=None)

    # 5. Watertight Soaring Coffered Barrel-Vaulted Ceiling (ZERO BLACK CORNER GAPS! Exact Ref #12!)
    bm_ceil = bmesh.new()
    # Continuous solid side-aisle ceiling slabs overlapping cleanly into central vault haunches (Y = ±[5.6, 18.6], Z = 9.55)
    for side in (-1.0, 1.0):
        bm_add_box(bm_ceil, (29.0, side * 12.1, 9.75), (31.0, 13.4, 0.70), bevel=0.0, mat_idx=1)
        # Solid watertight upper nave spandrel/clerestory wall closing ALL top corner gaps (Z = 9.4..14.4!)
        bm_add_box(bm_ceil, (29.0, side * 6.05, 11.90), (31.0, 0.85, 5.00), bevel=0.0, mat_idx=1)
        # Bold horizontal stone cornice molding at vault spring line (Z=9.65)
        bm_add_box(bm_ceil, (29.0, side * 5.65, 9.65), (30.6, 0.55, 0.36), bevel=0.04, mat_idx=6)

    # Smooth semicircular barrel vault shell (28 segments, Y=[-5.85, +5.85], Z=9.75 -> 13.95)
    vault_segs = 28
    v_rings = []
    for vx in (13.6, 44.4):
        ring = []
        for s in range(vault_segs + 1):
            ang = math.pi * (1.0 - s / vault_segs)
            vy = math.cos(ang) * 5.85
            vz = 9.75 + math.sin(ang) * 4.20
            ring.append(bm_ceil.verts.new((vx, vy, vz)))
        v_rings.append(ring)
    for s in range(vault_segs):
        f = bm_ceil.faces.new((v_rings[0][s], v_rings[0][s + 1], v_rings[1][s + 1], v_rings[1][s]))
        f.material_index = 1

    # Deep curved dark stone transverse Gothic vault ribs & longitudinal coffer purlins (Ref #12!)
    for rx in (15.5, 19.5, 21.5, 25.5, 29.5, 33.5, 37.5, 41.0, 43.4):
        bm_add_arch_rib(
            bm_ceil,
            (rx, 0.0, 9.70),
            span_x=11.5,
            rise_z=4.15,
            depth_y=0.58,
            thickness=0.52,
            axis="Y",
            segments=26,
            pointed=False,
            mat_idx=1,
        )
        bm_add_arch_rib(
            bm_ceil,
            (rx, 0.0, 9.66),
            span_x=11.2,
            rise_z=4.05,
            depth_y=0.22,
            thickness=0.14,
            axis="Y",
            segments=26,
            pointed=False,
            mat_idx=6,
        )
    # Longitudinal coffer ribs running along the barrel vault arc
    for ang_deg in (30.0, 60.0, 90.0, 120.0, 150.0):
        ang = math.radians(ang_deg)
        ry_c = math.cos(ang) * 5.62
        rz_c = 9.75 + math.sin(ang) * 4.00
        bm_add_box(
            bm_ceil,
            (29.0, ry_c, rz_c),
            (30.4, 0.34, 0.24),
            bevel=0.03,
            mat_idx=1,
            rot_euler=(ang - math.pi * 0.5, 0.0, 0.0),
        )
    # Watertight outer roof slab & West/East gable closure caps
    bm_add_box(bm_ceil, (29.0, 0.0, 14.35), (31.4, 13.6, 0.60), bevel=0.0, mat_idx=1)
    bm_add_box(bm_ceil, (13.65, 0.0, 12.1), (0.75, 13.0, 4.8), bevel=0.0, mat_idx=1)

    apply_box_uv(bm_ceil, 0.20)
    finalize_bmesh_object("Archives_Ceiling", bm_ceil, materials=mat_list, uv_scale=None)

    # 6. Soft Fresnel-Feathered Volumetric Moonlight Shafts from Rose Window & 3 Lancets (named ArchivesLightShafts!)
    bm_beams = bmesh.new()
    uv_b = bm_beams.loops.layers.uv.verify()

    def add_moon_shaft(p_start: tuple[float, float, float], p_end: tuple[float, float, float], r0: float, r1: float) -> None:
        v0 = Vector(p_start)
        v1 = Vector(p_end)
        axis = v1 - v0
        fwd = axis.normalized()
        up = Vector((0.0, 0.0, 1.0)) if abs(fwd.z) < 0.95 else Vector((1.0, 0.0, 0.0))
        side_a = fwd.cross(up).normalized()
        side_b = fwd.cross(side_a).normalized()
        # Smooth 32-segment outer volumetric cone veil (ultra-soft alpha, Fresnel-faded at grazing angles!)
        segs = 32
        ring0, ring1 = [], []
        for i in range(segs + 1):
            ang = 2.0 * math.pi * (i / segs)
            ca, sa = math.cos(ang), math.sin(ang)
            off = side_a * ca + side_b * sa
            ring0.append(bm_beams.verts.new(v0 + off * r0))
            ring1.append(bm_beams.verts.new(v1 + off * r1))
        for i in range(segs):
            u0 = i / segs
            u1 = (i + 1) / segs
            f = bm_beams.faces.new((ring0[i], ring0[i + 1], ring1[i + 1], ring1[i]))
            f.material_index = 13
            for lp, uv in zip(f.loops, [(u0, 0.02), (u1, 0.02), (u1, 0.98), (u0, 0.98)]):
                lp[uv_b].uv = uv
        # 3 intersecting lateral edge-faded crepuscular volumetric ribbons (sin(u*pi)^2.8 -> literal 0.0 alpha at every edge!)
        for rot_deg in (0.0, 60.0, 120.0):
            ang_r = math.radians(rot_deg)
            dir_r = side_a * math.cos(ang_r) + side_b * math.sin(ang_r)
            va = bm_beams.verts.new(v0 - dir_r * (r0 * 1.08))
            vb = bm_beams.verts.new(v0 + dir_r * (r0 * 1.08))
            vc = bm_beams.verts.new(v1 + dir_r * (r1 * 1.10))
            vd = bm_beams.verts.new(v1 - dir_r * (r1 * 1.10))
            fr = bm_beams.faces.new((va, vb, vc, vd))
            fr.material_index = 14
            for lp, uv in zip(fr.loops, [(0.0, 0.02), (1.0, 0.02), (1.0, 0.98), (0.0, 0.98)]):
                lp[uv_b].uv = uv

    # Main Rose Window dramatic diagonal moonlight shaft (wide, soft, ethereal — Ref #12!)
    add_moon_shaft((43.4, 0.0, 11.45), (30.5, 0.0, 0.8), 1.55, 3.85)
    # 3 Pointed Gothic Lancet moonlight shafts angling smoothly downward
    add_moon_shaft((43.4, -3.2, 7.75), (34.2, -2.2, 0.7), 0.62, 2.05)
    add_moon_shaft((43.4, 0.0, 8.00), (33.5, 0.0, 0.6), 0.68, 2.25)
    add_moon_shaft((43.4, 3.2, 7.75), (34.2, 2.2, 0.7), 0.62, 2.05)

    finalize_bmesh_object("ArchivesLightShafts", bm_beams, materials=mat_list, smooth_angle_deg=180.0, uv_scale=None)

    shift_scene_meshes(DX_EAST, 0.0, 0.0)
    return export_glb(ENV_DIR / "temple_archives.glb")


# =============================================================================
# ZONE 3: High Council Chamber (temple_council_chamber.glb)
# Approach Bridge: Y [28, 34.2], Z 0.40 -> 1.20
# Adapted JediCouncil.blend centered at (0.0, +42.0, +1.20), outer diam ~21.0m
# =============================================================================


def _night_grade_pil_image(img: Image.Image, kind: str, target_size: int) -> Image.Image:
    """
    Downscale and stormy-night color-grade baked Council Chamber textures (exact Ref #21!).
    Source JediCouncil.blend textures have very dark baked shadows (mean 0.08..0.15), so we
    lift shadows with a clean cool slate / deep oxblood albedo floor so fluted columns,
    mullions, sill, and leather chairs catch crisp stormy moonlight rim highlights instead
    of crushing to jet black or triggering EEVEE raytracing speckles!
    """
    im = img.convert("RGB")
    if max(im.size) > target_size:
        im.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)

    arr = np.asarray(im, dtype=np.float32) / 255.0

    # Stormy Coruscant night grading matching Ref #21 (moody dark cool slate catching silver moonlight rims,
    # deep velvety oxblood leather chairs, weathered travertine mosaic floor — NEVER flat daytime pastel!)
    if kind == "Chairs":
        # Detect reddish leather cushion regions vs dark charcoal-slate contoured shells
        r0, g0, b0 = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        red_mask = np.clip((r0 - 0.5 * (g0 + b0)) * 5.2, 0.0, 1.0)
        lifted = np.power(np.clip(arr, 0.0, 1.0), 0.78)
        # Moody dark charcoal-slate contoured shell with safe shadow floor (catches cool rim highlights!)
        shell_r = 0.040 + lifted[:, :, 0] * 0.22
        shell_g = 0.046 + lifted[:, :, 1] * 0.24
        shell_b = 0.056 + lifted[:, :, 2] * 0.29
        # Rich deep oxblood / dark burgundy leather cushions (exact Ref #21 — NOT bright cherry red!)
        ox_r = 0.095 + lifted[:, :, 0] * 0.48
        ox_g = 0.018 + lifted[:, :, 1] * 0.11
        ox_b = 0.020 + lifted[:, :, 2] * 0.11
        arr[:, :, 0] = shell_r * (1.0 - red_mask) + ox_r * red_mask
        arr[:, :, 1] = shell_g * (1.0 - red_mask) + ox_g * red_mask
        arr[:, :, 2] = shell_b * (1.0 - red_mask) + ox_b * red_mask
    elif kind == "Floor":
        # Moody nocturnal weathered ivory travertine mosaic catching cool stormy moonlight reflections (Ref #21!)
        lifted = np.power(np.clip(arr, 0.0, 1.0), 0.94)
        arr[:, :, 0] = 0.036 + lifted[:, :, 0] * 0.62
        arr[:, :, 1] = 0.035 + lifted[:, :, 1] * 0.60
        arr[:, :, 2] = 0.040 + lifted[:, :, 2] * 0.64
    else:
        # Columns, Dome, Door: moody dark stormy slate-blue architectural stone catching bright silver moonlight rims!
        lifted = np.power(np.clip(arr, 0.0, 1.0), 0.76)
        arr[:, :, 0] = 0.052 + lifted[:, :, 0] * 0.28
        arr[:, :, 1] = 0.064 + lifted[:, :, 1] * 0.34
        arr[:, :, 2] = 0.084 + lifted[:, :, 2] * 0.44

    out = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")
    out = ImageEnhance.Contrast(out).enhance(1.10)
    return out


_SKYLINE_BEACON_POINTS: list[dict] = []


def _bm_add_coruscant_tower(
    bm: bmesh.types.BMesh,
    tx: float,
    ty: float,
    z_base: float,
    w: float,
    h: float,
    arch: int,
    yaw: float,
    mat_body: int,
    mat_dark: int,
    mat_glow_a: int,
    mat_glow_b: int,
    far_lod: bool = False,
) -> tuple[float, float, float]:
    """Build one of 6 authentic Star Wars Episode III Coruscant megastructure archetypes (ZERO cones!).

    Returns the exact world-space (Blender XYZ) antenna/crown tip coordinate for skyline warning beacons.
    """
    r = w * 0.5
    c, s = math.cos(yaw), math.sin(yaw)
    bev_scale = 0.0 if far_lod else 1.0

    def _rot_off(lx: float, ly: float) -> tuple[float, float]:
        return (tx + c * lx - s * ly, ty + s * lx + c * ly)

    if arch == 0:
        # Arch 0: Stepped Trapezoidal Ziggurat Megatower (battered base, 3 setbacks, buttresses, crown slit, mast)
        bm_add_box(bm, (tx, ty, z_base + h * 0.24), (w * 1.18, w * 1.06, h * 0.48), bevel=w * 0.06 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.58), (w * 0.90, w * 0.84, h * 0.24), bevel=w * 0.05 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.80), (w * 0.64, w * 0.60, h * 0.22), bevel=w * 0.04 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.94), (w * 0.44, w * 0.44, h * 0.08), bevel=w * 0.03 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Glowing recessed crown fascia slit (crisp architectural line, never a wide band)
        bm_add_box(bm, (tx, ty, z_base + h * 0.90), (w * 0.67, w * 0.63, min(0.42, max(0.24, h * 0.004))), bevel=0.0, mat_idx=mat_glow_a, rot_euler=(0, 0, yaw))
        # 4 corner Art-Deco vertical buttress piers
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                px, py = _rot_off(sx * w * 0.56, sy * w * 0.50)
                bm_add_box(bm, (px, py, z_base + h * 0.32), (w * 0.14, w * 0.14, h * 0.64), bevel=w * 0.02 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        mast_h = max(8.0, h * 0.16)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.98 + mast_h * 0.5), r * 0.07, 0.14, mast_h, segments=24, mat_idx=mat_dark)
        return (tx, ty, z_base + h * 0.98 + mast_h)

    elif arch == 1:
        # Arch 1: 500 Republica Faceted Observation Monolith (24-seg chamfered shaft, cantilevered gallery, penthouse)
        prof_shaft = [
            (r * 1.08, z_base),
            (r * 1.02, z_base + h * 0.44),
            (r * 0.94, z_base + h * 0.46),
            (r * 0.94, z_base + h * 0.50),
            (r * 1.24, z_base + h * 0.52),
            (r * 1.24, z_base + h * 0.56),
            (r * 0.88, z_base + h * 0.59),
            (r * 0.82, z_base + h * 0.84),
        ]
        bm_add_revolved_profile(bm, (tx, ty), prof_shaft, segments=24, mat_idx=mat_body, cap_top=False)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.54), r * 1.27, r * 1.27, min(0.42, max(0.26, h * 0.005)), segments=24, cap_ends=False, mat_idx=mat_glow_b)
        # Stepped dark mechanical penthouse & rim ring
        prof_top = [
            (r * 0.86, z_base + h * 0.84),
            (r * 0.86, z_base + h * 0.88),
            (r * 0.62, z_base + h * 0.90),
            (r * 0.58, z_base + h * 0.96),
            (r * 0.34, z_base + h * 0.98),
            (r * 0.34, z_base + h * 1.02),
        ]
        bm_add_revolved_profile(bm, (tx, ty), prof_top, segments=24, mat_idx=mat_dark, cap_bottom=False)
        mast_h = max(10.0, h * 0.18)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 1.02 + mast_h * 0.5), r * 0.06, 0.12, mast_h, segments=24, mat_idx=mat_dark)
        return (tx, ty, z_base + h * 1.02 + mast_h)

    elif arch == 2:
        # Arch 2: Twin-Blade Corporate Citadel (paired beveled slabs, 2 skybridges, glowing central atrium slot)
        sep = w * 0.34
        for side in (-1.0, 1.0):
            px, py = _rot_off(side * sep, 0.0)
            bh = h * (1.0 if side < 0 else 0.90)
            bm_add_box(bm, (px, py, z_base + bh * 0.46), (w * 0.36, w * 0.92, bh * 0.92), bevel=w * 0.05 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
            bm_add_box(bm, (px, py, z_base + bh * 0.96), (w * 0.28, w * 0.72, bh * 0.08), bevel=w * 0.03 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Two illuminated connecting skybridges
        for frac in (0.38, 0.68):
            bm_add_box(bm, (tx, ty, z_base + h * frac), (sep * 2.0, w * 0.32, max(1.6, h * 0.035)), bevel=0.25 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
            bm_add_box(bm, (tx, ty, z_base + h * frac), (sep * 1.9, w * 0.35, min(0.42, max(0.26, h * 0.006))), bevel=0.0, mat_idx=mat_glow_b, rot_euler=(0, 0, yaw))
        # Dark recessed central spine accented by a razor-thin vertical architectural light slit
        bm_add_box(bm, (tx, ty, z_base + h * 0.44), (w * 0.16, w * 0.22, h * 0.72), bevel=w * 0.02 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        slit_w = min(0.32, w * 0.025)
        bm_add_box(bm, (tx, ty, z_base + h * 0.46), (slit_w, w * 0.24, h * 0.55), bevel=0.0, mat_idx=mat_glow_a, rot_euler=(0, 0, yaw))
        px_m, py_m = _rot_off(-sep, 0.0)
        mast_h = max(7.0, h * 0.14)
        bm_add_cylinder(bm, (px_m, py_m, z_base + h + mast_h * 0.5), r * 0.06, 0.12, mast_h, segments=24, mat_idx=mat_dark)
        return (px_m, py_m, z_base + h + mast_h)

    elif arch == 3:
        # Arch 3: Tiered Galactic Concourse Complex (broad terraced base + shallow Senate-style ribbed cupola + twin obelisks)
        bw = w * 1.48
        bm_add_box(bm, (tx, ty, z_base + h * 0.22), (bw, bw * 0.92, h * 0.44), bevel=w * 0.08 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.46), bw * 0.56, bw * 0.56, max(1.2, h * 0.04), segments=24, mat_idx=mat_dark)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.44), bw * 0.58, bw * 0.58, min(0.42, max(0.28, h * 0.006)), segments=24, cap_ends=False, mat_idx=mat_glow_a)
        # Broad, low-profile ceremonial dome (flatter Senate silhouette, NOT pointy!)
        dr = bw * 0.44
        dh = max(5.5, h * 0.14)
        dome_prof = [
            (dr, z_base + h * 0.48),
            (dr * 0.94, z_base + h * 0.48 + dh * 0.35),
            (dr * 0.76, z_base + h * 0.48 + dh * 0.68),
            (dr * 0.48, z_base + h * 0.48 + dh * 0.90),
            (dr * 0.14, z_base + h * 0.48 + dh),
        ]
        bm_add_revolved_profile(bm, (tx, ty), dome_prof, segments=24, mat_idx=mat_dark, cap_bottom=False)
        # Twin flanking obelisk pylons
        tip_pt = (tx, ty, z_base + h * 0.48 + dh)
        for side in (-1.0, 1.0):
            px, py = _rot_off(side * bw * 0.48, 0.0)
            bm_add_box(bm, (px, py, z_base + h * 0.46), (w * 0.24, w * 0.30, h * 0.92), bevel=w * 0.04 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
            bm_add_box(bm, (px, py, z_base + h * 0.94), (w * 0.16, w * 0.20, h * 0.08), bevel=w * 0.02 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
            if side < 0:
                tip_pt = (px, py, z_base + h * 0.98)
        return tip_pt

    elif arch == 4:
        # Arch 4: Razor-Slender Coruscant Needle Spire (stepped prism shaft, asymmetric fins, glowing vertical spine)
        bm_add_box(bm, (tx, ty, z_base + h * 0.25), (w * 0.92, w * 0.92, h * 0.50), bevel=w * 0.10 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.62), (w * 0.64, w * 0.64, h * 0.30), bevel=w * 0.08 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.85), (w * 0.40, w * 0.40, h * 0.20), bevel=w * 0.05 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Asymmetric vertical blade fin + glowing spine
        fx, fy = _rot_off(w * 0.34, 0.0)
        bm_add_box(bm, (fx, fy, z_base + h * 0.46), (w * 0.18, w * 0.62, h * 0.82), bevel=w * 0.02 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        sx_g, sy_g = _rot_off(-w * 0.34, 0.0)
        spine_w = min(0.22, w * 0.022)
        bm_add_box(bm, (sx_g, sy_g, z_base + h * 0.52), (spine_w, spine_w * 1.2, h * 0.48), bevel=0.0, mat_idx=mat_glow_b, rot_euler=(0, 0, yaw))
        # Stepped finial & slender needle antenna
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.99), w * 0.14, w * 0.08, h * 0.08, segments=24, mat_idx=mat_dark)
        ant_h = max(12.0, h * 0.22)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 1.03 + ant_h * 0.5), w * 0.05, 0.10, ant_h, segments=24, mat_idx=mat_dark)
        return (tx, ty, z_base + h * 1.03 + ant_h)

    else:
        # Arch 5: Cantilevered Landing-Deck Megatower (stepped core + 2 jutting circular sky-landing pads)
        bm_add_box(bm, (tx, ty, z_base + h * 0.44), (w * 0.96, w * 0.90, h * 0.88), bevel=w * 0.07 * bev_scale, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (tx, ty, z_base + h * 0.92), (w * 0.64, w * 0.62, h * 0.12), bevel=w * 0.05 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        for pad_frac, pad_dir in ((0.46, 1.0), (0.72, -1.0)):
            px, py = _rot_off(pad_dir * w * 0.66, 0.0)
            pz = z_base + h * pad_frac
            bm_add_box(bm, _rot_off(pad_dir * w * 0.34, 0.0) + (pz - 0.8,), (w * 0.62, w * 0.32, 1.6), bevel=0.18 * bev_scale, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
            bm_add_cylinder(bm, (px, py, pz), r * 0.64, r * 0.64, 1.2, segments=24, mat_idx=mat_dark)
            bm_add_cylinder(bm, (px, py, pz + 0.15), r * 0.66, r * 0.66, 0.30, segments=24, cap_ends=False, mat_idx=mat_glow_a)
        mast_h = max(8.0, h * 0.15)
        bm_add_cylinder(bm, (tx, ty, z_base + h * 0.98 + mast_h * 0.5), r * 0.07, 0.12, mast_h, segments=24, mat_idx=mat_dark)
        return (tx, ty, z_base + h * 0.98 + mast_h)


def build_council_chamber(tex: TextureLibrary, scratch_dir: Path) -> tuple[float, int]:
    print("\n=== Building Zone 3: High Council Chamber (Ref #21) ===")
    if not COUNCIL_BLEND.exists():
        raise FileNotFoundError(f"Missing Council source blend: {COUNCIL_BLEND}")

    bpy.ops.wm.open_mainfile(filepath=str(COUNCIL_BLEND))

    # 1. Remove giant baked daytime skybox meshes & helper empties
    for name in ("Background", "body", "Rotator"):
        obj = bpy.data.objects.get(name)
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)

    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    # 2. Bake transforms, normalize outer diameter to ~21.0m, and place at (0, +42.0, +1.20)
    COUNCIL_CENTER = Vector((0.0, 42.0, 1.20))
    NORM_SCALE = 0.973

    bpy.ops.object.select_all(action="DESELECT")
    for obj in list(bpy.data.objects):
        if obj.type == "MESH":
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            obj.select_set(False)

    for obj in bpy.data.objects:
        if obj.type == "MESH":
            me = obj.data
            for v in me.vertices:
                v.co = v.co * NORM_SCALE + COUNCIL_CENTER
            me.update()

    # 3. Open the South entrance doorway cleanly so players walk straight from Grand Hall into Council
    for cut_name in ("Door", "Dome"):
        obj = bpy.data.objects.get(cut_name)
        if not obj:
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        to_del = []
        for f in bm.faces:
            c = f.calc_center_median()
            if abs(c.x) < 2.38 and c.y < 36.8 and 1.21 < c.z < 5.15:
                to_del.append(f)
        if to_del:
            bmesh.ops.delete(bm, geom=to_del, context="FACES")
            bm.to_mesh(obj.data)
            obj.data.update()
            print(f"[COUNCIL] Opened {len(to_del)} closed doorway faces in '{cut_name}'")
        bm.free()

    # 4. Downscale & night-grade all 5 baked textures + Ref #21 PBR roughness/metallic calibration
    # NOTE: Dome (window mullions & lower sill) roughness=0.56 & metallic=0.06 keeps stone cleanly
    # satin-matte and prevents EEVEE screen-space raytracing specular speckles along the curved sill!
    # Columns roughness=0.34, metallic=0.22, Specular IOR Level=0.55 catches crisp Ref #21 moonlight flutes!
    tex_targets = {
        "Floor.jpg": ("Floor", 2048, 0.24, 0.04),
        "Floor.jpeg": ("Floor", 2048, 0.24, 0.04),
        "Columns.jpeg": ("Columns", 1024, 0.34, 0.22),
        "Dome.jpeg": ("Dome", 1024, 0.56, 0.06),
        "Chairs.jpeg": ("Chairs", 1024, 0.54, 0.04),
        "Door.jpeg": ("Door", 1024, 0.46, 0.12),
    }

    night_dir = scratch_dir / "council_night"
    night_dir.mkdir(parents=True, exist_ok=True)
    graded_images: dict[str, bpy.types.Image] = {}

    for img in list(bpy.data.images):
        if img.name not in tex_targets:
            continue
        kind, tsize, _, _ = tex_targets[img.name]
        if img.packed_file:
            pil_im = Image.open(io.BytesIO(img.packed_file.data))
        else:
            fp = bpy.path.abspath(img.filepath)
            if not os.path.exists(fp):
                fb = COUNCIL_BLEND.parent.parent / "textures" / Path(img.name).name
                fp = str(fb)
            pil_im = Image.open(fp)

        graded = _night_grade_pil_image(pil_im, kind, tsize)
        out_path = _save_tex(night_dir, f"council_{kind.lower()}_night", graded, fmt="JPEG", quality=88)
        new_img = bpy.data.images.load(str(out_path))
        new_img.pack()
        graded_images[img.name] = new_img

    for mat in bpy.data.materials:
        if mat.name == "Skybox":
            continue
        if not mat.node_tree:
            continue
        bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        tex_n = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"), None)
        if bsdf and tex_n and tex_n.image and tex_n.image.name in graded_images:
            orig_name = tex_n.image.name
            _, _, rgh, met = tex_targets[orig_name]
            tex_n.image = graded_images[orig_name]
            bsdf.inputs["Roughness"].default_value = rgh
            bsdf.inputs["Metallic"].default_value = met
            # Source JediCouncil.blend had Specular IOR Level = 0.0 on Column! Restore crisp dielectric sheen!
            if "Specular IOR Level" in bsdf.inputs:
                bsdf.inputs["Specular IOR Level"].default_value = 0.55

    sky_mat = bpy.data.materials.get("Skybox")
    if sky_mat:
        bpy.data.materials.remove(sky_mat, do_unlink=True)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    # 5. Keep Column 100% undecimated for pristine smooth vertical flutes (zero jagged highlight artifacts!)
    # and use only gentle decimation on Chairs + Godot -col naming
    decimate_ratios = {"Chairs": 0.68}
    rename_map = {
        "Floor": "Council_Floor-col",
        "Chairs": "Council_Chairs-col",
        "Column": "Council_Columns-col",
        "Door": "Council_DoorFrame-col",
        "Dome": "Council_Dome",
    }
    for orig_name, new_name in rename_map.items():
        obj = bpy.data.objects.get(orig_name)
        if not obj:
            continue
        obj.name = new_name
        obj.data.name = new_name
        if orig_name in decimate_ratios:
            mod = obj.modifiers.new("Optimize", "DECIMATE")
            mod.ratio = decimate_ratios[orig_name]
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.modifier_apply(modifier=mod.name)

    # 6. Ceremonial Approach Bridge (ZERO bricks! Monolithic warm stone + dark brushed pewter + Order 66 floor embers!)
    mats = build_shared_materials(tex)
    mat_list = [
        mats["marble_cream"],         # 0  Warm travertine floor slabs
        mats["slate_floor"],          # 1  Dark honed slate steps
        mats["bronze_gold"],          # 2  Dark brushed pewter-bronze trim (NO bright yellow!)
        mats["monolithic_warm"],      # 3  Smooth monolithic stone walls (ZERO bricks!)
        mats["sconce_amber"],         # 4  Warm glowing amber embers & sconces
        mats["lamp_ivory"],           # 5  Tall sleek bridge pier light strips
        mats["crimson_carpet"],       # 6  Weathered crimson threshold runner
        mats["scorched_stone"],       # 7  Order 66 subtle floor blaster scorches
        mats["council_skyline_pano"], # 8  Luminous nocturnal Coruscant panoramic skyline backplate (emission=2.0)
        mats["coruscant_tower"],      # 9  Warm-amber & cool-cyan Art-Deco skyscraper spire clusters (emission=2.12)
        mats["coruscant_spire_dark"], # 10 Dark metallic spire crowns & needles
        mats["traffic_amber"],        # 11 Luminous warm-amber aerial speeder traffic streaks (emission=2.2)
        mats["traffic_cyan"],         # 12 Luminous cool-cyan aerial speeder traffic streaks (emission=2.2)
        mats["traffic_red"],          # 13 Crimson speeder taillight streaks (emission=1.95)
    ]

    bm_br = bmesh.new()
    bm_br_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()

    # Approach Hall entry deck at Y=[28.0, 29.6], Z=0.40 (exact match to Grand Hall North walkway!)
    bm_add_box(bm_br, (0.0, 28.80, 0.20), (10.2, 1.70, 0.40), bevel=0.03, mat_idx=0)
    bm_add_box(bm_br_col, (0.0, 28.80, 0.20), (10.2, 1.70, 0.40), bevel=0.0, mat_idx=0)

    # Wide Ceremonial Dark-Slate Stairs (Ref #8 Panel 2!) climbing Y=29.5 -> 33.4, Z=0.40 -> 1.20
    bm_add_stair_flight(
        bm_st_vis,
        bm_st_col,
        (0.0, 29.50, 0.40),
        (0.0, 33.40, 1.20),
        width=7.40,
        step_count=7,
        mat_tread=1,
        mat_trim=2,
        add_balustrades=True,
        balustrade_height=1.08,
        balustrade_thick=0.38,
    )

    # Upper landing platform connecting seamlessly into Council Chamber floor (Y=[33.3, 35.6], Z=1.20)
    bm_add_box(bm_br, (0.0, 34.45, 0.60), (9.6, 2.30, 1.20), bevel=0.03, mat_idx=0)
    bm_add_box(bm_br_col, (0.0, 34.45, 0.60), (9.6, 2.30, 1.20), bevel=0.0, mat_idx=0)
    bm_add_box(bm_br, (0.0, 34.45, 1.206), (3.6, 2.1, 0.012), bevel=0.0, mat_idx=6)

    # Bridge Flanking Colonnade Walls (X=±5.05, Y=[28.0, 35.2]) with tall panoramic night windows (Ref #8 panel 2)
    for side in (-1.0, 1.0):
        bx = side * 5.05
        bm_add_box(bm_br, (bx, 31.6, 1.05), (0.65, 7.6, 2.10), bevel=0.05, mat_idx=3)
        bm_add_box(bm_br_col, (bx, 31.6, 2.50), (0.75, 7.6, 5.00), bevel=0.0, mat_idx=0)
        bm_add_box(bm_br, (bx, 31.6, 6.90), (0.72, 7.6, 1.80), bevel=0.05, mat_idx=3)
        for py in (28.3, 31.6, 34.9):
            bm_add_box(bm_br, (bx, py, 3.90), (0.88, 0.85, 7.80), bevel=0.08, mat_idx=3)
            bm_add_box(bm_br, (bx - side * 0.44, py, 3.80), (0.10, 0.16, 5.20), bevel=0.015, mat_idx=5)

    # Beveled vaulted ceiling over approach bridge (Z=7.4..8.2)
    bm_add_box(bm_br, (0.0, 31.6, 7.85), (11.0, 7.8, 0.65), bevel=0.04, mat_idx=3)
    for ry in (29.2, 31.6, 34.0):
        bm_add_arch_rib(bm_br, (0.0, ry, 6.0), 9.6, 1.65, 0.55, 0.45, axis="X", segments=24, mat_idx=2)

    # Beveled monolithic stone arch surround framing the opened Council Chamber portal at Y=35.1
    bm_add_arch_rib(bm_br, (0.0, 35.1, 3.8), 4.9, 1.65, 0.85, 0.48, axis="X", segments=24, mat_idx=3)
    for side in (-1.0, 1.0):
        bm_add_box(bm_br, (side * 2.65, 35.1, 2.55), (0.55, 0.85, 2.75), bevel=0.05, mat_idx=2)
        bm_add_box(bm_br_col, (side * 3.80, 35.1, 3.20), (2.70, 0.85, 4.40), bevel=0.0, mat_idx=0)

    # Subtle Order 66 Glowing Orange Ember Flecks & Tiny Charred Ash Shards on Council Floor (Ref #21! FX_ = zero collision!)
    # (No flat solid grey scorch discs blocking the travertine mosaic floor!)
    bm_embers = bmesh.new()
    rng_e = random.Random(2101)
    ember_clusters = [(1.8, 39.2), (-2.2, 41.0), (0.6, 43.2), (-1.2, 38.6)]
    for ex, ey in ember_clusters:
        for _ in range(8):
            ox = ex + rng_e.uniform(-0.85, 0.85)
            oy = ey + rng_e.uniform(-0.85, 0.85)
            rad = rng_e.uniform(0.015, 0.042)
            bm_add_box(bm_embers, (ox, oy, 1.216), (rad * 1.35, rad, 0.012), bevel=0.003, mat_idx=4, rot_euler=(0, 0, rng_e.uniform(0, 3.14)))
        for _ in range(5):
            ox = ex + rng_e.uniform(-0.65, 0.65)
            oy = ey + rng_e.uniform(-0.65, 0.65)
            rad = rng_e.uniform(0.025, 0.065)
            bm_add_box(bm_embers, (ox, oy, 1.212), (rad * 1.4, rad * 0.8, 0.008), bevel=0.002, mat_idx=7, rot_euler=(0, 0, rng_e.uniform(0, 3.14)))

    # Invisible curved safety barrier around the panoramic Council windows (R=7.95m, excludes South doorway!)
    bm_win_col = bmesh.new()
    segs = 28
    for i in range(segs):
        a0 = 2.0 * math.pi * i / segs
        a1 = 2.0 * math.pi * (i + 1) / segs
        amid = 0.5 * (a0 + a1)
        cx_p = math.cos(amid) * 7.95
        cy_p = math.sin(amid) * 7.95
        if cy_p < -6.0 and abs(cx_p) < 2.8:
            continue
        p0 = Vector((math.cos(a0) * 7.95, 42.0 + math.sin(a0) * 7.95, 1.20))
        p1 = Vector((math.cos(a1) * 7.95, 42.0 + math.sin(a1) * 7.95, 1.20))
        seg_v = p1 - p0
        yaw = math.atan2(seg_v.y, seg_v.x)
        mid = (p0 + p1) * 0.5
        bm_add_box(
            bm_win_col,
            (mid.x, mid.y, 2.90),
            (seg_v.length + 0.15, 0.30, 3.40),
            bevel=0.0,
            mat_idx=0,
            rot_euler=(0.0, 0.0, yaw),
        )

    apply_box_uv(bm_br, 0.22)
    apply_box_uv(bm_st_vis, 0.28)
    apply_box_uv(bm_embers, 0.5)
    finalize_bmesh_object("Council_ApproachBridge", bm_br, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Council_ApproachBridge-colonly", bm_br_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("Council_BridgeStairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Council_BridgeStairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("FX_Council_Order66Embers", bm_embers, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Council_WindowGuard-colonly", bm_win_col, material=mats["collider"], hide_render=True)

    # 7. True 3D Foreground Coruscant Megastructures outside Council Windows (R=68..124m)
    # Removed flat Council_SkylineBackplate & static Council_SkylineTraffic so the Council opens
    # straight onto outer 3D towers, live MultiMesh traffic rivers, and the 4K GPU storm skybox!
    COUNCIL_CX, COUNCIL_CY = 0.0, 42.0
    bm_sky_tw = bmesh.new()
    rng_c = random.Random(2166)
    n_c_towers = 24
    for idx_t in range(n_c_towers):
        t_frac = (idx_t + 0.5) / n_c_towers
        ang = math.radians(-10.0 + 200.0 * t_frac + rng_c.uniform(-2.0, 2.0))
        rad = rng_c.uniform(68.0, 124.0)
        tx = COUNCIL_CX + math.cos(ang) * rad
        ty = COUNCIL_CY + math.sin(ang) * rad
        is_hero_spire = (idx_t % 3 != 1)
        w = rng_c.uniform(8.2, 13.5) if is_hero_spire else rng_c.uniform(10.5, 16.0)
        z_bot_t = -48.0
        # Vary skyline height so upper arched windows reveal dramatic stormy cloud skies!
        z_top_t = rng_c.uniform(12.0, 28.0) if is_hero_spire else rng_c.uniform(2.0, 11.5)
        h_t = z_top_t - z_bot_t
        yaw_t = ang + rng_c.uniform(-0.35, 0.35)
        arche = [0, 1, 2, 4, 5, 3][idx_t % 6]
        _bm_add_coruscant_tower(
            bm_sky_tw,
            tx,
            ty,
            z_bot_t,
            w,
            h_t,
            arche,
            yaw_t,
            mat_body=9,
            mat_dark=10,
            mat_glow_a=11,
            mat_glow_b=12 if (idx_t % 2 == 0) else 11,
        )
    apply_box_uv(bm_sky_tw, 0.045)
    finalize_bmesh_object("Council_SkylineTowers", bm_sky_tw, materials=mat_list, smooth_angle_deg=34.0, uv_scale=None)

    shift_scene_meshes(0.0, DY_NORTH, 0.0)
    return export_glb(ENV_DIR / "temple_council_chamber.glb")


# =============================================================================
# ZONE 4: Holomap Amphitheater & Pitch-Dark Cloisters (temple_map_room.glb)
# Matches Ref #8 Panel 1 + Refs #4 & #5!
# Connects at X=-14, Y=[-4, +4]; Span: X [-42, -14], Y [-18, +18]
# =============================================================================


def build_map_room(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 4: Holomap Amphitheater & Dark Cloisters (Ref #8 P1 + Refs #4-5) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["slate_floor"],           # 0  Dark honed slate floor
        mats["amphitheater_espresso"], # 1  Sleek dark warm-espresso / charcoal-bronze curved amphitheater stone (ZERO bricks!)
        mats["bronze_gold"],           # 2  Dark brushed pewter-bronze trim (NO bright yellow!)
        mats["monolithic_warm"],       # 3  Warm stone interior vestibule reveal
        mats["dark_steel"],            # 4  Gunmetal Holomap pedestal & light-slit channel reveals
        mats["slit_crisp_white"],      # 5  Razor-thin crisp white vertical recessed light slits (Ref #8 P1!)
        mats["holo_cyan_trim"],        # 6  Holomap pedestal cyan emitter & console indicators
        mats["cushion_crimson"],       # 7  Subtle recessed dark crimson-brown leather seating pads (Ref #8 P1!)
        mats["cloister_stone"],        # 8  ZERO-emissive monolithic dark basalt stealth cloisters (ZERO bricks!)
        mats["cove_warm_amber"],       # 9  Subtle warm golden base-wall cove uplighting (Ref #8 P1!)
        mats["blast_door"],            # 10 Carved circular-emblem double blast doors (Ref #5!)
        mats["holomap_globe"],         # 11 Translucent glowing blue Galactic Holomap sphere
        mats["holomap_ring_cyan"],     # 12 Translucent glowing cyan tilted orbital rings
        mats["holomap_ring_magenta"],  # 13 Subtle glowing crimson-magenta inner orbital ring (Ref #8 P1!)
        mats["holomap_cone"],          # 14 Translucent upward holographic projector light cone
    ]

    HOLO_CX, HOLO_CY = -28.0, 9.2

    # -------------------------------------------------------------------------
    # A. Entry Cross-Foyer & Base Floor (X: [-42, -14], Y: [-18, +18], Z = 0.0)
    # -------------------------------------------------------------------------
    bm_floor = bmesh.new()
    bm_add_box(bm_floor, (-28.0, 9.0, -0.35), (28.4, 18.4, 0.70), bevel=0.02, mat_idx=0)
    bm_add_box(bm_floor, (-28.0, -9.0, -0.35), (28.4, 18.4, 0.70), bevel=0.02, mat_idx=8)
    # Concentric dark-pewter compass inlays encircling the Holomap pedestal (Ref #8 Panel 1!)
    bm_add_cylinder(bm_floor, (HOLO_CX, HOLO_CY, 0.008), 4.65, 4.65, 0.016, segments=48, mat_idx=2)
    bm_add_cylinder(bm_floor, (HOLO_CX, HOLO_CY, 0.012), 4.30, 4.30, 0.016, segments=48, mat_idx=0)
    bm_add_cylinder(bm_floor, (HOLO_CX, HOLO_CY, 0.016), 2.55, 2.55, 0.016, segments=48, mat_idx=2)
    bm_add_cylinder(bm_floor, (HOLO_CX, HOLO_CY, 0.020), 2.38, 2.38, 0.016, segments=48, mat_idx=0)
    # Circular inlaid floor medallion rings along cloister approach corridor (Ref #5!)
    for ry_m in (-2.4, -7.8):
        bm_add_cylinder(bm_floor, (-17.5, ry_m, 0.008), 1.65, 1.65, 0.012, segments=32, mat_idx=2)
        bm_add_cylinder(bm_floor, (-17.5, ry_m, 0.012), 1.48, 1.48, 0.012, segments=32, mat_idx=8)
    apply_box_uv(bm_floor, 0.24)
    finalize_bmesh_object("MapRoom_Floor-col", bm_floor, materials=mat_list, uv_scale=None)

    # -------------------------------------------------------------------------
    # B. Northern Half: Sleek Curved Dark-Espresso Holomap Amphitheater (EXACT Ref #8 Panel 1!)
    # -------------------------------------------------------------------------
    bm_amph = bmesh.new()
    bm_amph_col = bmesh.new()
    bm_amph_st_vis = bmesh.new()
    bm_amph_st_col = bmesh.new()

    # 1. Central Machined Circular Holomap Pedestal Console (48 segs, Ref #8 Panel 1!)
    ped_profile = [
        (1.48, 0.00),
        (1.38, 0.14),
        (1.04, 0.32),
        (0.92, 0.60),
        (1.18, 0.74),
        (1.88, 0.92),
        (1.94, 1.04),
        (1.76, 1.15),
        (1.22, 1.18),
        (1.06, 1.04),
        (0.18, 1.04),
    ]
    bm_add_revolved_profile(bm_amph, (HOLO_CX, HOLO_CY), ped_profile, segments=48, mat_idx=4)
    # Metallic outer bezel rim around console lip
    bm_add_torus_ring(bm_amph, (HOLO_CX, HOLO_CY, 1.05), 1.92, 0.045, major_segs=48, minor_segs=24, mat_idx=2)
    # Glowing cyan central holoprojector lens ring & 8 subtle console indicators
    bm_add_cylinder(bm_amph, (HOLO_CX, HOLO_CY, 1.06), 0.76, 0.64, 0.06, segments=36, mat_idx=6)
    bm_add_cylinder(bm_amph, (HOLO_CX, HOLO_CY, 1.09), 0.44, 0.44, 0.04, segments=32, mat_idx=4)
    for k in range(8):
        ang = k * math.pi * 0.25 + math.pi * 0.125
        kx = HOLO_CX + math.cos(ang) * 1.48
        ky = HOLO_CY + math.sin(ang) * 1.48
        bm_add_box(bm_amph, (kx, ky, 1.16), (0.34, 0.14, 0.04), bevel=0.012, mat_idx=6, rot_euler=(0.0, 0.0, ang + math.pi * 0.5))
    bm_add_cylinder(bm_amph_col, (HOLO_CX, HOLO_CY, 0.58), 1.88, 1.88, 1.16, segments=16, mat_idx=0)

    # 2. Truly Smooth Continuous Curved Concentric Amphitheater Seating Tiers (Ref #8 Panel 1!)
    # Two grand sweeping semicircular seating banks flanking the central monumental staircase!
    tier_specs = [
        (4.85, 6.25, 0.00, 0.44),
        (6.25, 7.65, 0.40, 0.90),
        (7.65, 9.05, 0.86, 1.36),
        (9.05, 10.65, 1.32, 1.82),
    ]
    arc_segments = [(14.0, 77.0), (103.0, 166.0)]
    for r_in, r_out, z_bot, z_top in tier_specs:
        for deg0, deg1 in arc_segments:
            # Smooth continuous curved dark-espresso stone tier with crisp beveled nosing!
            bm_add_curved_arc_tier(
                bm_amph,
                (HOLO_CX, HOLO_CY),
                r_in,
                r_out,
                0.0,
                z_top,
                deg0,
                deg1,
                segments=24,
                mat_idx=1,
                top_bevel=0.04,
            )
            # Subtle recessed dark toe-kick shadow strip at riser base
            bm_add_curved_arc_tier(
                bm_amph,
                (HOLO_CX, HOLO_CY),
                r_in - 0.03,
                r_in + 0.03,
                z_top - 0.09,
                z_top - 0.02,
                deg0,
                deg1,
                segments=24,
                mat_idx=2,
                top_bevel=0.01,
            )
            # Smooth collision arc
            bm_add_curved_arc_tier(
                bm_amph_col,
                (HOLO_CX, HOLO_CY),
                r_in,
                r_out,
                0.0,
                z_top,
                deg0,
                deg1,
                segments=12,
                mat_idx=0,
                top_bevel=0.0,
            )
            # Subtle recessed dark crimson-brown leather bench cushions flush-set along curved tier (Ref #8 Panel 1!)
            n_pads = 5
            pad_span = (deg1 - deg0) / n_pads
            for p_i in range(n_pads):
                p_d0 = deg0 + p_i * pad_span + 1.8
                p_d1 = deg0 + (p_i + 1) * pad_span - 1.8
                bm_add_curved_arc_tier(
                    bm_amph,
                    (HOLO_CX, HOLO_CY),
                    r_in + 0.24,
                    r_out - 0.28,
                    z_top - 0.01,
                    z_top + 0.045,
                    p_d0,
                    p_d1,
                    segments=12,
                    mat_idx=7,
                    top_bevel=0.015,
                )

    # 3. Monumental Wide Dark-Stone Central Staircase + Smooth Sloped Monolithic Parapets + Arched Upper Vestibule (Ref #8 P1!)
    bm_add_stair_flight(
        bm_amph_st_vis,
        bm_amph_st_col,
        (HOLO_CX, HOLO_CY + 4.45, 0.0),
        (HOLO_CX, HOLO_CY + 8.35, 1.82),
        width=2.70,
        step_count=11,
        mat_tread=1,
        mat_trim=1,  # Smooth monolithic dark-espresso stone parapets (NO bright yellow gold!)
        add_balustrades=True,
        balustrade_height=0.82,
        balustrade_thick=0.34,
    )
    # Open arched upper vestibule portal directly at the top of the stairs into NW Reflection Cloister!
    vest_y = HOLO_CY + 8.65  # Y = 17.85
    # Seamless upper vestibule threshold landing slab bridging Map Room stair (Y=17.55) to North wall face (Y=18.70) at Z=1.82
    bm_add_box(bm_amph, (HOLO_CX, 18.06, 0.91), (2.96, 1.32, 1.82), bevel=0.03, mat_idx=1)
    bm_add_box(bm_amph, (HOLO_CX, 18.06, 1.825), (2.86, 1.24, 0.02), bevel=0.005, mat_idx=2)
    bm_add_box(bm_amph_col, (HOLO_CX, 18.06, 0.91), (2.96, 1.32, 1.82), bevel=0.0, mat_idx=0)
    # Open jambs & curved arch ring (2.84m clear width matching West Sanctum NW stair!)
    for sx in (-1.63, 1.63):
        bm_add_box(bm_amph, (HOLO_CX + sx, vest_y - 0.12, 1.82 + 1.55), (0.42, 0.72, 3.10), bevel=0.04, mat_idx=1)
        bm_add_box(bm_amph_col, (HOLO_CX + sx, vest_y - 0.12, 1.82 + 1.55), (0.42, 0.72, 3.10), bevel=0.0, mat_idx=0)
    bm_add_arch_rib(bm_amph, (HOLO_CX, vest_y - 0.22, 1.82 + 2.35), 2.86, 0.98, 0.62, 0.36, axis="X", segments=24, mat_idx=1)
    bm_add_arch_rib(bm_amph, (HOLO_CX, vest_y - 0.26, 1.82 + 2.35), 2.74, 0.92, 0.16, 0.10, axis="X", segments=24, mat_idx=2)

    # 4. Smooth Curved Semicircular Amphitheater Perimeter Wall + Tall Dark Piers + Razor-Thin White Vertical Light Slits + Warm Base Cove!
    # Curved outer amphitheater drum wall (clamped nicely inside X=[-41.7, -14.3], Y=[0.6, 18.0]!)
    R_CURVE = 11.45
    wall_segs = 36
    # Build smooth curved backing wall behind the tiered seating (azimuth -6°..+186°)
    w_pts = []
    for i in range(wall_segs + 1):
        ang = math.radians(-8.0 + 196.0 * (i / wall_segs))
        wx = max(-41.8, min(-14.2, HOLO_CX + math.cos(ang) * (R_CURVE + 0.45)))
        wy = max(0.5, min(17.95, HOLO_CY + math.sin(ang) * (R_CURVE + 0.45)))
        w_pts.append((wx, wy, ang))
    for i in range(wall_segs):
        x0, y0, _ = w_pts[i]
        x1, y1, _ = w_pts[i + 1]
        # Skip curved wall directly across the recessed arched vestibule doorway at top of stairs!
        if abs(0.5 * (x0 + x1) - HOLO_CX) < 1.58 and 0.5 * (y0 + y1) > 17.1:
            continue
        seg_v = Vector((x1 - x0, y1 - y0, 0.0))
        slen = seg_v.length
        if slen < 0.05:
            continue
        yaw_w = math.atan2(seg_v.y, seg_v.x)
        mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        bm_add_box(bm_amph, (mx, my, 5.4), (slen + 0.14, 0.55, 10.8), bevel=0.02, mat_idx=1, rot_euler=(0, 0, yaw_w))
        bm_add_box(bm_amph_col, (mx, my, 5.4), (slen + 0.14, 0.60, 10.8), bevel=0.0, mat_idx=0, rot_euler=(0, 0, yaw_w))
        # Subtle Ref #8 Panel 1 warm golden cove uplight strip along curved wall base (Z=1.84..2.06)!
        nx = -seg_v.y / slen
        ny = seg_v.x / slen
        # Ensure normal points inward toward (HOLO_CX, HOLO_CY)
        if nx * (HOLO_CX - mx) + ny * (HOLO_CY - my) < 0.0:
            nx, ny = -nx, -ny
        bm_add_box(bm_amph, (mx + nx * 0.30, my + ny * 0.30, 1.98), (slen * 0.92, 0.08, 0.22), bevel=0.01, mat_idx=9, rot_euler=(0, 0, yaw_w))

    # Tall sleek dark-espresso perimeter wall piers with RAZOR-THIN crisp white vertical architectural light slits (EXACT Ref #8 P1!)
    for k in range(13):
        ang = math.radians(-6.0 + k * (192.0 / 12.0))
        # Leave clean clearance right in front of the central arched vestibule doorway (ang ~ 90°)
        if abs(math.degrees(ang) - 90.0) < 8.0:
            continue
        px = max(-41.3, min(-14.7, HOLO_CX + math.cos(ang) * (R_CURVE - 0.12)))
        py = max(0.8, min(17.55, HOLO_CY + math.sin(ang) * (R_CURVE - 0.12)))
        yaw = ang + math.pi * 0.5
        # Sleek twin-fluted dark-espresso architectural pier with recessed center channel
        bm_add_box(bm_amph, (px, py, 5.4), (0.78, 0.72, 10.8), bevel=0.08, mat_idx=1, rot_euler=(0.0, 0.0, yaw))
        bm_add_box(bm_amph, (px, py, 1.92), (0.94, 0.88, 0.26), bevel=0.04, mat_idx=2, rot_euler=(0.0, 0.0, yaw))
        bm_add_box(bm_amph_col, (px, py, 5.0), (0.86, 0.82, 10.0), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, yaw))
        # Dark recessed metal light-slit channel + RAZOR-THIN crisp white vertical architectural light slit (0.075m wide!)
        in_x = -math.cos(ang)
        in_y = -math.sin(ang)
        bm_add_box(bm_amph, (px + in_x * 0.36, py + in_y * 0.36, 5.95), (0.18, 0.08, 8.0), bevel=0.01, mat_idx=4, rot_euler=(0.0, 0.0, yaw))
        bm_add_box(bm_amph, (px + in_x * 0.39, py + in_y * 0.39, 5.95), (0.075, 0.05, 7.85), bevel=0.008, mat_idx=5, rot_euler=(0.0, 0.0, yaw))

    # Amphitheater Coffered Dome Ceiling (Z=10.2..12.2, smooth dark-espresso!)
    bm_amph_ceil = bmesh.new()
    bm_add_box(bm_amph_ceil, (-28.0, 9.0, 11.6), (28.8, 18.8, 0.70), bevel=0.0, mat_idx=1)
    dome_prof = [
        (11.6, 9.8),
        (10.2, 10.35),
        (8.6, 10.90),
        (6.4, 11.35),
        (3.8, 11.45),
    ]
    bm_add_revolved_profile(bm_amph_ceil, (HOLO_CX, HOLO_CY), dome_prof, segments=40, mat_idx=1, cap_bottom=False, cap_top=True)
    bm_add_torus_ring(bm_amph_ceil, (HOLO_CX, HOLO_CY, 11.35), 3.85, 0.16, major_segs=40, minor_segs=24, mat_idx=2)
    apply_box_uv(bm_amph_ceil, 0.20)
    finalize_bmesh_object("MapRoom_AmphitheaterCeiling", bm_amph_ceil, materials=mat_list, uv_scale=None)

    # 5. Iconic Translucent Glowing Blue Galactic Holomap Projection (EXACT Ref #8 Panel 1! FX_ = zero collision!)
    bm_holo = bmesh.new()
    HOLO_Z = 2.88
    # Translucent upward cyan projector light beam cone from pedestal lens (Z=1.08 -> 2.75)
    cone_segs = 28
    uv_h = bm_holo.loops.layers.uv.verify()
    c_bot, c_top = [], []
    for s in range(cone_segs + 1):
        ang = 2.0 * math.pi * (s / cone_segs)
        ca, sa = math.cos(ang), math.sin(ang)
        c_bot.append(bm_holo.verts.new((HOLO_CX + ca * 0.48, HOLO_CY + sa * 0.48, 1.08)))
        c_top.append(bm_holo.verts.new((HOLO_CX + ca * 1.28, HOLO_CY + sa * 1.28, 2.72)))
    for s in range(cone_segs):
        u0, u1 = s / cone_segs, (s + 1) / cone_segs
        f = bm_holo.faces.new((c_bot[s], c_bot[s + 1], c_top[s + 1], c_top[s]))
        f.material_index = 14
        for lp, uv in zip(f.loops, [(u0, 0.04), (u1, 0.04), (u1, 0.96), (u0, 0.96)]):
            lp[uv_h].uv = uv

    # Outer translucent holographic blue galactic sphere (R=1.36m) + luminous inner core (R=0.58m)
    bm_add_uv_sphere(bm_holo, (HOLO_CX, HOLO_CY, HOLO_Z), 1.36, segments=32, rings=20, mat_idx=11)
    bm_add_uv_sphere(bm_holo, (HOLO_CX, HOLO_CY, HOLO_Z), 0.62, segments=24, rings=14, mat_idx=11)

    # Ref #8 Panel 1 iconic thin tilted cyan orbital trajectories + crimson-magenta equatorial tracking ring!
    bm_add_torus_ring(bm_holo, (HOLO_CX, HOLO_CY, HOLO_Z), 1.48, 0.022, major_segs=56, minor_segs=24, mat_idx=13, rot_euler=(math.radians(14), math.radians(-10), 0.0))
    bm_add_torus_ring(bm_holo, (HOLO_CX, HOLO_CY, HOLO_Z), 1.72, 0.018, major_segs=56, minor_segs=24, mat_idx=12, rot_euler=(math.radians(-18), math.radians(12), math.radians(20)))
    bm_add_torus_ring(bm_holo, (HOLO_CX, HOLO_CY, HOLO_Z + 0.12), 2.85, 0.020, major_segs=64, minor_segs=24, mat_idx=12, rot_euler=(math.radians(16), math.radians(18), math.radians(-15)))
    bm_add_torus_ring(bm_holo, (HOLO_CX - 0.55, HOLO_CY + 0.25, HOLO_Z + 0.26), 4.15, 0.022, major_segs=72, minor_segs=24, mat_idx=12, rot_euler=(math.radians(12), math.radians(-16), math.radians(10)))

    # Secondary smaller orbiting glowing blue holographic planetoid (exact Ref #8 Panel 1 upper-left planetoid!)
    bm_add_uv_sphere(bm_holo, (HOLO_CX - 2.95, HOLO_CY + 1.45, HOLO_Z + 0.45), 0.34, segments=24, rings=16, mat_idx=11)
    bm_add_torus_ring(bm_holo, (HOLO_CX - 2.95, HOLO_CY + 1.45, HOLO_Z + 0.45), 0.52, 0.014, major_segs=32, minor_segs=24, mat_idx=12, rot_euler=(math.radians(24), math.radians(-12), 0.0))

    # Glowing star-system node clusters orbiting the outer rings
    rng_s = random.Random(808)
    for r_orb, n_pts in ((1.72, 8), (2.85, 12), (4.15, 14)):
        for p_i in range(n_pts):
            a_p = 2.0 * math.pi * p_i / n_pts + rng_s.uniform(-0.12, 0.12)
            sx = HOLO_CX + math.cos(a_p) * r_orb
            sy = HOLO_CY + math.sin(a_p) * r_orb
            sz = HOLO_Z + math.sin(a_p * 2.0) * 0.42 + rng_s.uniform(-0.18, 0.22)
            bm_add_uv_sphere(bm_holo, (sx, sy, sz), rng_s.uniform(0.032, 0.068), segments=24, rings=16, mat_idx=12)

    finalize_bmesh_object("FX_MapRoom_HolomapProjection", bm_holo, materials=mat_list, smooth_angle_deg=180.0, uv_scale=None)

    apply_box_uv(bm_amph, 0.24)
    apply_box_uv(bm_amph_st_vis, 0.28)
    finalize_bmesh_object("MapRoom_Amphitheater", bm_amph, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("MapRoom_Amphitheater-colonly", bm_amph_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("MapRoom_AmphStairs", bm_amph_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("MapRoom_AmphStairs_ramp-colonly", bm_amph_st_col, material=mats["collider"], hide_render=True)

    # -------------------------------------------------------------------------
    # C. Southern Half (Y: [-18, 0]): PITCH-DARK MEDITATION CLOISTERS & STEALTH CORRIDORS
    # ZERO emissive light! Pure monolithic dark Temple basalt stonework (ZERO bricks!) + Ref #5 blast doors!
    # -------------------------------------------------------------------------
    bm_cl = bmesh.new()
    bm_cl_col = bmesh.new()

    bm_add_box(bm_cl, (-28.0, -0.4, 5.8), (16.6, 0.90, 11.6), bevel=0.05, mat_idx=8)
    bm_add_box(bm_cl_col, (-28.0, -0.4, 5.8), (16.6, 0.90, 11.6), bevel=0.0, mat_idx=0)
    for ax_c, aw_c in ((-17.5, 4.4), (-38.4, 4.2)):
        bm_add_box(bm_cl, (ax_c, -0.4, 8.0), (aw_c, 0.90, 7.2), bevel=0.04, mat_idx=8)
        bm_add_box(bm_cl_col, (ax_c, -0.4, 8.0), (aw_c, 0.90, 7.2), bevel=0.0, mat_idx=0)
        bm_add_arch_rib(bm_cl, (ax_c, -0.4, 2.7), aw_c - 0.3, 1.5, 1.05, 0.42, axis="X", segments=24, mat_idx=8)
        # Partially parted Ref #5 circular-emblem carved double blast door leaves framing stealth passage!
        for d_side in (-1.0, 1.0):
            bm_add_box(bm_cl, (ax_c + d_side * (aw_c * 0.41), -0.4, 2.05), (0.68, 0.28, 4.10), bevel=0.03, mat_idx=10)

    bm_add_box(bm_cl, (-28.0, -9.2, 5.55), (28.6, 18.2, 0.70), bevel=0.0, mat_idx=8)

    cloister_cols_x = (-36.5, -31.0, -25.0, -19.5)
    cloister_cols_y = (-5.2, -10.8, -15.4)
    for cx_c in cloister_cols_x:
        for cy_c in cloister_cols_y:
            bm_add_box(bm_cl, (cx_c, cy_c, 2.60), (0.88, 0.88, 5.20), bevel=0.12, mat_idx=8)
            bm_add_box(bm_cl, (cx_c, cy_c, 0.32), (1.16, 1.16, 0.64), bevel=0.06, mat_idx=8)
            bm_add_box(bm_cl, (cx_c, cy_c, 4.88), (1.14, 1.14, 0.56), bevel=0.06, mat_idx=8)
            bm_add_box(bm_cl_col, (cx_c, cy_c, 2.60), (0.98, 0.98, 5.20), bevel=0.0, mat_idx=0)

    for cy_c in cloister_cols_y:
        for x0, x1 in ((-36.5, -31.0), (-31.0, -25.0), (-25.0, -19.5)):
            bm_add_arch_rib(bm_cl, (0.5 * (x0 + x1), cy_c, 3.65), (x1 - x0) - 0.8, 1.35, 0.65, 0.38, axis="X", segments=24, mat_idx=8)
    for cx_c in cloister_cols_x:
        for y0, y1 in ((-15.4, -10.8), (-10.8, -5.2)):
            bm_add_arch_rib(bm_cl, (cx_c, 0.5 * (y0 + y1), 3.65), (y1 - y0) - 0.8, 1.35, 0.65, 0.38, axis="Y", segments=24, mat_idx=8)

    full_partitions = [
        (-28.0, -8.0, 0.72, 4.8, 5.2),
        (-33.8, -13.1, 4.6, 0.72, 5.2),
        (-22.2, -8.0, 4.6, 0.72, 5.2),
    ]
    for px, py, sx, sy, sz in full_partitions:
        bm_add_box(bm_cl, (px, py, sz * 0.5), (sx, sy, sz), bevel=0.06, mat_idx=8)
        bm_add_box(bm_cl_col, (px, py, sz * 0.5), (sx, sy, sz), bevel=0.0, mat_idx=0)

    low_partitions = [
        (-22.2, -13.1, 3.6, 0.48, 1.15),
        (-28.0, -13.1, 0.48, 3.2, 1.15),
        (-33.8, -7.8, 3.4, 0.48, 1.15),
        (-17.2, -10.8, 0.48, 3.2, 1.15),
        (-28.0, -3.2, 3.8, 0.48, 1.15),
        (-38.8, -10.8, 2.8, 0.48, 1.15),
    ]
    for px, py, sx, sy, sz in low_partitions:
        bm_add_box(bm_cl, (px, py, sz * 0.5), (sx, sy, sz), bevel=0.05, mat_idx=8)
        bm_add_box(bm_cl, (px, py, sz + 0.04), (sx + 0.14, sy + 0.14, 0.10), bevel=0.03, mat_idx=8)
        bm_add_box(bm_cl_col, (px, py, sz * 0.55), (sx + 0.08, sy + 0.08, sz + 0.10), bevel=0.0, mat_idx=0)

    for ax in (-37.5, -31.5, -24.5, -18.5):
        for dx in (-1.35, 1.35):
            bm_add_box(bm_cl, (ax + dx, -17.1, 2.60), (0.52, 1.80, 5.20), bevel=0.06, mat_idx=8)
            bm_add_box(bm_cl_col, (ax + dx, -17.1, 2.60), (0.56, 1.80, 5.20), bevel=0.0, mat_idx=0)
        bm_add_arch_rib(bm_cl, (ax, -16.4, 3.1), 2.2, 1.2, 0.65, 0.35, axis="X", segments=24, mat_idx=8)
    for ay in (-13.0, -6.5):
        for dy in (-1.35, 1.35):
            bm_add_box(bm_cl, (-41.1, ay + dy, 2.60), (1.80, 0.52, 5.20), bevel=0.06, mat_idx=8)
            bm_add_box(bm_cl_col, (-41.1, ay + dy, 2.60), (1.80, 0.56, 5.20), bevel=0.0, mat_idx=0)
        bm_add_arch_rib(bm_cl, (-40.4, ay, 3.1), 2.2, 1.2, 0.65, 0.35, axis="Y", segments=24, mat_idx=8)

    # -------------------------------------------------------------------------
    # D. Map Room Outer Perimeter Walls (connecting to Grand Hall at X=-14, Y=[-4,+4])
    # -------------------------------------------------------------------------
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()
    # West Wall (X=-42.0): split at Y=[-14.2,-11.8] and Y=[-7.7,-5.3], Z=[0, 4.15] into West Sanctum
    for y0, y1 in ((-18.4, -14.2), (-11.8, -7.7), (-5.3, 18.4)):
        bm_add_box(bm_walls, (-42.35, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.02, mat_idx=8)
        bm_add_box(bm_walls_col, (-42.35, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.0, mat_idx=0)
    for ay_w in (-13.0, -6.5):
        bm_add_box(bm_walls, (-42.35, ay_w, 8.075), (0.70, 2.5, 7.85), bevel=0.02, mat_idx=8)
        bm_add_box(bm_walls_col, (-42.35, ay_w, 8.075), (0.70, 2.5, 7.85), bevel=0.0, mat_idx=0)
    # North Wall (Y=+18.0): split at X=[-29.45,-26.55] (2.9m clear), Z=[1.82, 5.10] for Holomap staircase -> NW Reflection Cloister
    for x0, x1 in ((-42.4, -29.45), (-26.55, -13.6)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), 18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.02, mat_idx=1)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), 18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (-28.0, 18.35, 0.91), (3.0, 0.70, 1.82), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (-28.0, 18.35, 0.91), (3.0, 0.70, 1.82), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (-28.0, 18.35, 8.55), (3.0, 0.70, 6.90), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (-28.0, 18.35, 8.55), (3.0, 0.70, 6.90), bevel=0.0, mat_idx=0)
    # South Wall (Y=-18.0): split at X=[-25.9,-23.1], Z=[0, 4.15] into SW Shadow Gallery
    for x0, x1 in ((-42.4, -25.9), (-23.1, -13.6)):
        bm_add_box(bm_walls, (0.5 * (x0 + x1), -18.35, 3.0), (x1 - x0, 0.70, 6.0), bevel=0.02, mat_idx=8)
        bm_add_box(bm_walls_col, (0.5 * (x0 + x1), -18.35, 3.0), (x1 - x0, 0.70, 6.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (-24.5, -18.35, 5.075), (2.9, 0.70, 1.85), bevel=0.02, mat_idx=8)
    bm_add_box(bm_walls_col, (-24.5, -18.35, 5.075), (2.9, 0.70, 1.85), bevel=0.0, mat_idx=0)
    for y0, y1, m_i in ((-18.4, -4.0, 8), (4.0, 18.4, 1)):
        bm_add_box(bm_walls, (-13.65, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.02, mat_idx=m_i)
        bm_add_box(bm_walls_col, (-13.65, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_walls, (-13.65, 0.0, 8.075), (0.70, 8.2, 7.85), bevel=0.02, mat_idx=1)
    bm_add_box(bm_walls_col, (-13.65, 0.0, 8.075), (0.70, 8.2, 7.85), bevel=0.0, mat_idx=0)

    apply_box_uv(bm_cl, 0.24)
    apply_box_uv(bm_walls, 0.22)
    finalize_bmesh_object("MapRoom_DarkCloisters", bm_cl, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("MapRoom_DarkCloisters-colonly", bm_cl_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("MapRoom_Walls", bm_walls, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("MapRoom_Walls-colonly", bm_walls_col, material=mats["collider"], hide_render=True)

    shift_scene_meshes(DX_WEST, 0.0, 0.0)
    return export_glb(ENV_DIR / "temple_map_room.glb")


# =============================================================================
# ZONE 5: Exterior Night Terrace, Burning Ziggurat & 360 Coruscant Skyline
# (temple_terrace_skyline.glb) — Matches Refs #0, #1, #2, #3 & #21!
# Connects at Y=-28, X=[-10, +10]; Terrace: X [-26, +26], Y [-50, -28]
# =============================================================================


def _bm_add_battered_prism(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    z0: float,
    z1: float,
    y_front_bot: float,
    y_front_top: float,
    y_back: float,
    bevel: float = 0.04,
    bevel_segments: int = 1,
    mat_idx: int = 1,
    taper_x_top: float = 0.0,
) -> list[bmesh.types.BMFace]:
    """Build a watertight horizontal-ended battered monolithic wall/pier prism facing -Y with clean bevels."""
    w_bot = abs(x1 - x0)
    w_top = max(0.06, w_bot - 2.0 * taper_x_top)
    cx = 0.5 * (x0 + x1)
    xb0, xb1 = cx - w_bot * 0.5, cx + w_bot * 0.5
    xt0, xt1 = cx - w_top * 0.5, cx + w_top * 0.5
    h = z1 - z0
    if w_bot < 1e-4 or h < 1e-4:
        return []

    v0 = bm.verts.new((xb0, y_front_bot, z0))
    v1 = bm.verts.new((xb1, y_front_bot, z0))
    v2 = bm.verts.new((xb1, y_back, z0))
    v3 = bm.verts.new((xb0, y_back, z0))
    v4 = bm.verts.new((xt0, y_front_top, z1))
    v5 = bm.verts.new((xt1, y_front_top, z1))
    v6 = bm.verts.new((xt1, y_back, z1))
    v7 = bm.verts.new((xt0, y_back, z1))
    vset = {v0, v1, v2, v3, v4, v5, v6, v7}

    quads = [
        (v0, v3, v2, v1),  # bottom (-Z)
        (v4, v5, v6, v7),  # top (+Z)
        (v0, v1, v5, v4),  # front battered south (-Y)
        (v2, v3, v7, v6),  # back vertical north (+Y)
        (v3, v0, v4, v7),  # west (-X)
        (v1, v2, v6, v5),  # east (+X)
    ]
    faces = []
    for q in quads:
        f = bm.faces.new(q)
        f.material_index = mat_idx
        faces.append(f)

    if bevel > 0.0:
        d_min = min(abs(y_back - y_front_bot), abs(y_back - y_front_top))
        b = min(bevel, w_top * 0.30, d_min * 0.30, h * 0.30)
        if b > 1e-4:
            edges = list({e for v in vset for e in v.link_edges if e.verts[0] in vset and e.verts[1] in vset})
            b_ret = bmesh.ops.bevel(
                bm,
                geom=edges,
                offset=b,
                offset_type="OFFSET",
                segments=bevel_segments,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
            for bf in b_ret.get("faces", []):
                if bf.is_valid:
                    bf.material_index = mat_idx
                    faces.append(bf)
    return [f for f in faces if f.is_valid]


def _bm_add_battered_arch_spandrels(
    bm: bmesh.types.BMesh,
    cx: float,
    y_front_fn,
    y_back: float,
    spring_z: float,
    top_z: float,
    half_w: float,
    rise_z: float,
    half_segs: int = 12,
    mat_idx: int = 1,
) -> None:
    """Fill watertight battered masonry spandrels above a semicircular/elliptical arch up to top_z."""
    y_top = y_front_fn(top_z)
    for side in (-1.0, 1.0):
        for k in range(half_segs):
            a0 = (math.pi * 0.5) * (k / half_segs)
            a1 = (math.pi * 0.5) * ((k + 1) / half_segs)
            x0 = cx + side * math.cos(a0) * half_w
            x1 = cx + side * math.cos(a1) * half_w
            z0 = spring_z + math.sin(a0) * rise_z
            z1 = spring_z + math.sin(a1) * rise_z
            if z0 >= top_z - 1e-4 and z1 >= top_z - 1e-4:
                continue
            z0c = min(z0, top_z - 0.005)
            z1c = min(z1, top_z - 0.005)
            yf0 = y_front_fn(z0c)
            yf1 = y_front_fn(z1c)

            vf0 = bm.verts.new((x0, yf0, z0c))
            vf1 = bm.verts.new((x1, yf1, z1c))
            vf2 = bm.verts.new((x1, y_top, top_z))
            vf3 = bm.verts.new((x0, y_top, top_z))

            vb0 = bm.verts.new((x0, y_back, z0c))
            vb1 = bm.verts.new((x1, y_back, z1c))
            vb2 = bm.verts.new((x1, y_back, top_z))
            vb3 = bm.verts.new((x0, y_back, top_z))

            # Orient outward normals cleanly for both left (-1) and right (+1) halves
            if side > 0.0:
                quads = [
                    (vf1, vf0, vf3, vf2),  # front (-Y)
                    (vb0, vb1, vb2, vb3),  # back (+Y)
                    (vf0, vf1, vb1, vb0),  # curved soffit underside
                    (vf3, vb3, vb2, vf2),  # top (+Z)
                ]
            else:
                quads = [
                    (vf0, vf1, vf2, vf3),  # front (-Y)
                    (vb1, vb0, vb3, vb2),  # back (+Y)
                    (vf1, vf0, vb0, vb1),  # curved soffit underside
                    (vf2, vb2, vb3, vf3),  # top (+Z)
                ]
            for q in quads:
                try:
                    f = bm.faces.new(q)
                    f.material_index = mat_idx
                except ValueError:
                    pass


def _bm_add_bronze_lantern_sconce(
    bm: bmesh.types.BMesh,
    cx: float,
    y_wall: float,
    cz: float,
    height: float = 1.42,
    width: float = 0.42,
    depth: float = 0.30,
    mat_bronze: int = 18,
    mat_trim: int = 2,
    mat_steel: int = 3,
    mat_glass: int = 17,
) -> None:
    """Build a crisp sculpted Episode III vertical bronze-caged architectural lantern sconce facing -Y."""
    z_bot = cz - height * 0.5
    z_top = cz + height * 0.5
    core_h = height * 0.78
    # Anchored dark-steel backplate + stepped antique-bronze lower corbel & finial
    bm_add_box(bm, (cx, y_wall - 0.04, cz), (width * 1.14, 0.12, height * 1.10), bevel=0.0, mat_idx=mat_steel)
    bm_add_box(bm, (cx, y_wall - depth * 0.48, z_bot - 0.06), (width * 0.92, depth * 0.92, 0.14), bevel=0.0, mat_idx=mat_bronze)
    bm_add_box(bm, (cx, y_wall - depth * 0.36, z_bot - 0.20), (width * 0.46, depth * 0.62, 0.16), bevel=0.0, mat_idx=mat_trim)
    # Recessed warm-amber frosted lantern core
    bm_add_box(bm, (cx, y_wall - depth * 0.46, cz), (width * 0.50, depth * 0.52, core_h), bevel=0.0, mat_idx=mat_glass)
    # Crisp protective dark-steel & pewter-bronze vertical louver cage bars (bevel=0.0 keeps GLB lean!)
    for sx_bar in (-0.24, 0.24):
        bm_add_box(bm, (cx + sx_bar * width, y_wall - depth * 0.78, cz), (0.045, 0.045, core_h + 0.06), bevel=0.0, mat_idx=mat_steel)
    for side_c in (-1.0, 1.0):
        bm_add_box(bm, (cx + side_c * width * 0.40, y_wall - depth * 0.50, cz), (0.055, depth * 0.62, core_h + 0.06), bevel=0.0, mat_idx=mat_trim)
    bm_add_box(bm, (cx, y_wall - depth * 0.58, cz), (width * 0.88, depth * 0.46, 0.06), bevel=0.0, mat_idx=mat_trim)
    # Stepped pyramidal antique-bronze hood crown
    bm_add_box(bm, (cx, y_wall - depth * 0.54, z_top + 0.06), (width * 1.10, depth * 1.04, 0.13), bevel=0.0, mat_idx=mat_bronze)
    bm_add_box(bm, (cx, y_wall - depth * 0.42, z_top + 0.20), (width * 0.62, depth * 0.68, 0.16), bevel=0.0, mat_idx=mat_trim)


def _bm_add_jedi_order_medallion(
    bm: bmesh.types.BMesh,
    cx: float,
    y_wall: float,
    cz: float,
    radius: float = 2.65,
    mat_stone: int = 1,
    mat_bronze: int = 2,
    mat_steel: int = 3,
    mat_trav: int = 8,
    mat_glass: int = 17,
    mat_antique: int = 18,
) -> None:
    """
    Build a monumental 3D sculpted Jedi Order Emblem Medallion (concentric 32-seg dark-stone &
    travertine oculus rings, recessed dark backdrop disc with warm recessed rim halo, raised
    3D antique-bronze winged-saber crest, and subtle warm uplight sill strip at its base).
    """
    rot_y = (math.pi * 0.5, 0.0, 0.0)
    # 1. Concentric beveled dark-stone outer oculus ring + 8 architectural radial clasp blocks
    bm_add_torus_ring(bm, (cx, y_wall - 0.12, cz), major_r=radius, minor_r=0.26, major_segs=32, minor_segs=8, mat_idx=mat_stone, rot_euler=rot_y)
    for k_cl in range(8):
        ang = k_cl * (math.pi * 0.25)
        cl_x = cx + math.cos(ang) * (radius + 0.08)
        cl_z = cz + math.sin(ang) * (radius + 0.08)
        is_card = (k_cl % 2 == 0)
        bm_add_box(
            bm,
            (cl_x, y_wall - 0.18, cl_z),
            (0.46 if is_card else 0.32, 0.48, 0.56 if is_card else 0.38),
            bevel=0.035 if is_card else 0.0,
            mat_idx=mat_trav if is_card else mat_bronze,
            rot_euler=(0.0, -ang + math.pi * 0.5, 0.0),
        )
    # 2. Inner honed travertine bezel ring + pewter-bronze collar + subtle recessed warm rim halo + dark backdrop disc
    bm_add_torus_ring(bm, (cx, y_wall - 0.25, cz), major_r=radius - 0.31, minor_r=0.14, major_segs=32, minor_segs=8, mat_idx=mat_trav, rot_euler=rot_y)
    bm_add_torus_ring(bm, (cx, y_wall - 0.30, cz), major_r=radius - 0.50, minor_r=0.075, major_segs=32, minor_segs=8, mat_idx=mat_bronze, rot_euler=rot_y)
    bm_add_torus_ring(bm, (cx, y_wall - 0.18, cz), major_r=radius - 0.58, minor_r=0.045, major_segs=32, minor_segs=6, mat_idx=mat_glass, rot_euler=rot_y)
    bm_add_cylinder(bm, (cx, y_wall - 0.06, cz), radius - 0.40, radius - 0.40, 0.16, segments=32, mat_idx=mat_steel, rot_euler=rot_y)
    bm_add_torus_ring(bm, (cx, y_wall - 0.20, cz), major_r=radius * 0.58, minor_r=0.04, major_segs=32, minor_segs=6, mat_idx=mat_bronze, rot_euler=rot_y)

    # 3. Raised 3D Antique-Bronze Winged-Saber Jedi Order Crest (mat_antique = 18) with subtle backlit saber spine!
    y_crest = y_wall - 0.40
    # Subtle recessed warm-amber vertical backlit core tucked behind the 3D bronze blade/starburst so crest pops from 90m!
    bm_add_box(bm, (cx, y_wall - 0.17, cz + 0.30), (0.14, 0.06, 2.85), bevel=0.0, mat_idx=mat_glass)
    bm_add_box(bm, (cx, y_wall - 0.17, cz + 0.72), (0.62, 0.06, 0.62), bevel=0.0, mat_idx=mat_glass, rot_euler=(0.0, math.pi * 0.25, 0.0))
    # Central stylized lightsaber hilt, pommel, flared crossguard, and soaring tapered blade
    bm_add_box(bm, (cx, y_crest, cz - 1.56), (0.28, 0.24, 0.24), bevel=0.0, mat_idx=mat_antique)
    bm_add_box(bm, (cx, y_crest, cz - 1.12), (0.20, 0.22, 0.72), bevel=0.0, mat_idx=mat_antique)
    bm_add_box(bm, (cx, y_crest - 0.03, cz - 0.72), (0.86, 0.28, 0.20), bevel=0.03, mat_idx=mat_antique)
    # Tapered vertical saber blade (lower wide section + upper pointed spire)
    _bm_add_battered_prism(bm, cx - 0.16, cx + 0.16, cz - 0.62, cz + 0.78, y_crest - 0.16, y_crest - 0.14, y_wall - 0.14, bevel=0.0, mat_idx=mat_antique, taper_x_top=0.03)
    _bm_add_battered_prism(bm, cx - 0.13, cx + 0.13, cz + 0.78, cz + 1.98, y_crest - 0.14, y_crest - 0.07, y_wall - 0.14, bevel=0.0, mat_idx=mat_antique, taper_x_top=0.10)
    # Iconic 4-point Jedi Starburst Diamond flare around upper blade
    bm_add_box(bm, (cx, y_crest - 0.06, cz + 0.72), (0.54, 0.24, 0.54), bevel=0.025, mat_idx=mat_antique, rot_euler=(0.0, math.pi * 0.25, 0.0))
    for ray_ang in (34.0, -34.0, 146.0, -146.0):
        rad_a = math.radians(ray_ang)
        rx = cx + math.cos(rad_a) * 0.44
        rz = cz + 0.72 + math.sin(rad_a) * 0.44
        bm_add_box(bm, (rx, y_crest - 0.04, rz), (0.70, 0.18, 0.13), bevel=0.0, mat_idx=mat_antique, rot_euler=(0.0, -rad_a, 0.0))

    # Sweeping 3-tier curved angelic Jedi Order wings (symmetrical left & right Bezier plumes)
    wing_curves = [
        ((0.32, -0.78), (1.42, -0.35), (1.94, 1.30), 0.27, 0.10, -0.06),  # Outer primary soaring plume
        ((0.36, -0.88), (1.18, -0.58), (1.64, 0.64), 0.24, 0.09, -0.03),  # Middle secondary wing plume
        ((0.38, -0.98), (0.94, -0.76), (1.28, 0.08), 0.21, 0.08, -0.01),  # Inner tertiary wing plume
    ]
    for side in (-1.0, 1.0):
        for (x0w, z0w), (x1w, z1w), (x2w, z2w), th0, th1, y_off in wing_curves:
            n_seg = 5
            for si in range(n_seg):
                ta = si / n_seg
                tb = (si + 1) / n_seg
                tm = 0.5 * (ta + tb)
                xa = side * ((1 - ta) ** 2 * x0w + 2 * (1 - ta) * ta * x1w + ta ** 2 * x2w)
                za = (1 - ta) ** 2 * z0w + 2 * (1 - ta) * ta * z1w + ta ** 2 * z2w
                xb = side * ((1 - tb) ** 2 * x0w + 2 * (1 - tb) * tb * x1w + tb ** 2 * x2w)
                zb = (1 - tb) ** 2 * z0w + 2 * (1 - tb) * tb * z1w + tb ** 2 * z2w
                seg_l = math.hypot(xb - xa, zb - za) + 0.07
                seg_ang = math.atan2(zb - za, xb - xa)
                th = th0 + (th1 - th0) * tm
                bm_add_box(
                    bm,
                    (cx + 0.5 * (xa + xb), y_crest + y_off, cz + 0.5 * (za + zb)),
                    (seg_l, 0.22, th),
                    bevel=0.0,
                    mat_idx=mat_antique,
                    rot_euler=(0.0, -seg_ang, 0.0),
                )

    # Curved lower basal crescent ribbon cradling the saber hilt & uniting the wings
    c_segs = 10
    c_rad = 1.62
    for ci in range(c_segs):
        a0 = math.radians(-144.0 + 108.0 * (ci / c_segs))
        a1 = math.radians(-144.0 + 108.0 * ((ci + 1) / c_segs))
        am = 0.5 * (a0 + a1)
        slen = 2.0 * c_rad * math.sin(0.5 * (a1 - a0)) + 0.06
        t_center = 1.0 - abs(ci + 0.5 - c_segs * 0.5) / (c_segs * 0.5)
        bm_add_box(
            bm,
            (cx + math.cos(am) * c_rad, y_crest - 0.02, cz + math.sin(am) * c_rad),
            (slen, 0.20, 0.12 + 0.10 * t_center),
            bevel=0.0,
            mat_idx=mat_antique,
            rot_euler=(0.0, -(am + math.pi * 0.5), 0.0),
        )

    # 4. Sculpted bronze sill bracket & restrained warm uplight strip at medallion base
    z_sill = cz - radius - 0.34
    bm_add_box(bm, (cx, y_wall - 0.28, z_sill), (3.85, 0.54, 0.24), bevel=0.03, mat_idx=mat_bronze)
    bm_add_box(bm, (cx, y_wall - 0.22, z_sill - 0.16), (3.45, 0.38, 0.14), bevel=0.0, mat_idx=mat_trav)
    for sx_corb in (-1.35, 0.0, 1.35):
        bm_add_box(bm, (cx + sx_corb, y_wall - 0.22, z_sill - 0.36), (0.30, 0.36, 0.34), bevel=0.0, mat_idx=mat_stone)
    bm_add_box(bm, (cx, y_wall - 0.28, z_sill + 0.12), (2.70, 0.12, 0.06), bevel=0.0, mat_idx=mat_glass)


def _bm_add_recessed_lancet_window(
    bm: bmesh.types.BMesh,
    cx: float,
    z_bot: float,
    z_top: float,
    width: float,
    y_wall_fn,
    y_glass: float,
    slit_ratio: float = 0.50,
    transom_rows: int = 5,
    mat_stone: int = 1,
    mat_bronze: int = 2,
    mat_steel: int = 3,
    mat_trav: int = 8,
    mat_glass: int = 17,
) -> None:
    """
    Build a deeply recessed brooding Episode III Jedi Temple arched clerestory lancet niche:
    - Stepped monumental stone reveal cheeks narrowing into a slender warm-amber vertical slit
    - 24-seg arched monolithic stone surround + inner bronze archivolt + watertight spandrels
    - Heavy dark-steel louver mullions & transoms (moody & cinematic, NOT bright factory glass!)
    - Projecting chamfered travertine sill with twin stone corbels
    """
    half_w = width * 0.5
    slit_w = max(0.42, width * slit_ratio)
    slit_hw = slit_w * 0.5
    arch_rise = min(width * 0.54, (z_top - z_bot) * 0.26)
    spring_z = z_top - arch_rise
    slit_rise = min(slit_w * 0.58, arch_rise * 0.72)
    slit_spr = z_top - arch_rise * 0.18 - slit_rise
    ym_bot = y_wall_fn(z_bot)
    ym_spr = y_wall_fn(spring_z)
    ym_top = y_wall_fn(z_top)
    ym_mid = y_wall_fn(0.5 * (z_bot + z_top))

    # 1. Dark recessed stone/steel backdrop lining outer cavity + slender warm-amber center slit glass
    bm_add_box(bm, (cx, y_glass + 0.02, 0.5 * (z_bot + spring_z)), (width - 0.02, 0.04, spring_z - z_bot + 0.04), bevel=0.0, mat_idx=mat_steel)
    bm_add_box(bm, (cx, y_glass - 0.02, 0.5 * (z_bot + slit_spr)), (slit_w, 0.04, slit_spr - z_bot + 0.04), bevel=0.0, mat_idx=mat_glass)
    arch_pts = [
        (cx + math.cos(math.pi * (i / 24.0)) * slit_hw, y_glass - 0.035, slit_spr + math.sin(math.pi * (i / 24.0)) * slit_rise)
        for i in range(25)
    ]
    v_arch = [bm.verts.new(p) for p in arch_pts]
    try:
        fg = bm.faces.new(list(reversed(v_arch)))
        fg.material_index = mat_glass
    except ValueError:
        pass

    # 2. Watertight battered stone arch spandrels filling the rectangular top corners
    _bm_add_battered_arch_spandrels(
        bm, cx, y_wall_fn, y_glass + 0.05, spring_z, z_top, half_w, arch_rise, half_segs=12, mat_idx=mat_stone
    )

    # 3. Deep 2-tier stepped stone jamb reveals narrowing dramatically into the slender slit core!
    step_w = max(0.18, half_w - slit_hw)
    for side in (-1.0, 1.0):
        # Outer projecting stone jamb pier
        jx0, jx1 = sorted((cx + side * half_w, cx + side * (half_w + 0.24)))
        _bm_add_battered_prism(bm, jx0, jx1, z_bot, spring_z + 0.06, ym_bot - 0.18, ym_spr - 0.18, y_glass + 0.05, bevel=0.0, mat_idx=mat_stone)
        # Stepped recessed inner stone shoulder cheek creating deep cathedral shadow pocket
        sx0, sx1 = sorted((cx + side * slit_hw, cx + side * (slit_hw + step_w)))
        _bm_add_battered_prism(bm, sx0, sx1, z_bot, slit_spr + 0.06, ym_bot + 0.12, ym_spr + 0.12, y_glass + 0.02, bevel=0.0, mat_idx=mat_stone)
        # Slim bronze edge fillet outlining the glowing slit
        bm_add_box(bm, (cx + side * (slit_hw + 0.03), 0.5 * (ym_mid + y_glass) + 0.06, 0.5 * (z_bot + slit_spr)), (0.07, abs(ym_mid - y_glass) * 0.55, slit_spr - z_bot), bevel=0.0, mat_idx=mat_bronze)

    # 4. 24-seg projecting arched stone archivolt & inner bronze arch rib
    arch_depth = abs(ym_spr - y_glass) + 0.22
    arch_yc = 0.5 * (ym_spr - 0.18 + y_glass)
    bm_add_arch_rib(bm, (cx, arch_yc, spring_z), span_x=width, rise_z=arch_rise, depth_y=arch_depth, thickness=0.28, axis="X", segments=24, mat_idx=mat_stone)
    bm_add_arch_rib(bm, (cx, arch_yc - 0.03, spring_z), span_x=width - 0.06, rise_z=arch_rise - 0.03, depth_y=arch_depth + 0.04, thickness=0.09, axis="X", segments=24, mat_idx=mat_bronze)
    bm_add_box(bm, (cx, ym_top - 0.20, z_top + 0.08), (0.28, 0.34, 0.36), bevel=0.0, mat_idx=mat_trav)

    # 5. Heavy dark-steel center spine & horizontal louver transoms (restraining glow to brooding Jedi Temple slits!)
    y_mul = y_glass - 0.12
    bm_add_box(bm, (cx, y_mul, 0.5 * (z_bot + slit_spr + slit_rise * 0.92)), (0.12, 0.18, (slit_spr + slit_rise * 0.92) - z_bot), bevel=0.0, mat_idx=mat_steel)
    for ti in range(1, transom_rows + 1):
        tz = z_bot + (slit_spr - z_bot) * (ti / (transom_rows + 0.45))
        bm_add_box(bm, (cx, y_mul, tz), (slit_w + 0.04, 0.20, 0.15), bevel=0.0, mat_idx=mat_steel)
    bm_add_box(bm, (cx, y_mul, slit_spr), (slit_w + 0.08, 0.22, 0.16), bevel=0.0, mat_idx=mat_steel)

    # 6. Projecting chamfered honed-travertine window sill with twin carved corbels
    sill_y_front = ym_bot - 0.30
    bm_add_box(bm, (cx, 0.5 * (sill_y_front + y_glass), z_bot - 0.10), (width + 0.62, abs(y_glass - sill_y_front) + 0.06, 0.24), bevel=0.0, mat_idx=mat_trav)
    bm_add_box(bm, (cx, sill_y_front + 0.08, z_bot + 0.04), (width + 0.42, 0.18, 0.08), bevel=0.0, mat_idx=mat_bronze)
    for side in (-1.0, 1.0):
        bm_add_box(bm, (cx + side * (half_w * 0.72), ym_bot - 0.16, z_bot - 0.34), (0.24, 0.34, 0.30), bevel=0.0, mat_idx=mat_stone)


def _bm_add_wing_bay_articulation(
    bm: bmesh.types.BMesh,
    x_left: float,
    x_right: float,
    y_wall_fn,
    has_lower_niche: bool = True,
    mat_stone: int = 1,
    mat_bronze: int = 2,
    mat_steel: int = 3,
    mat_trav: int = 8,
    mat_glass: int = 17,
    mat_antique: int = 18,
) -> None:
    """
    Articulate a flanking wing bay between buttress piers with lean, monumental Episode III relief:
    - Lower recessed arched blind Temple niche (Z=1.35..4.75, skipped over portal bays)
    - Upper double-tier slender tall slit clerestory window (Z=6.2..16.2) with dark mullions & muted amber slit
    """
    bay_w = x_right - x_left
    cx = 0.5 * (x_left + x_right)
    if bay_w < 1.8:
        return

    # 1. Lower Tier: Recessed Arched Blind Niche (Z=1.35..4.75)
    if has_lower_niche:
        niche_w = min(2.35, bay_w - 1.25)
        if niche_w >= 1.15:
            z0n, z1n = 1.35, 4.75
            ar_n = niche_w * 0.40
            spr_n = z1n - ar_n
            yn_b = y_wall_fn(z0n)
            yn_s = y_wall_fn(spr_n)
            _bm_add_battered_prism(bm, cx - niche_w * 0.5 + 0.04, cx + niche_w * 0.5 - 0.04, z0n, spr_n, yn_b - 0.07, yn_s - 0.07, yn_s + 0.06, bevel=0.0, mat_idx=mat_steel)
            _bm_add_battered_prism(bm, cx - 0.14, cx + 0.14, z0n + 0.08, spr_n - 0.05, yn_b - 0.17, yn_s - 0.17, yn_s + 0.02, bevel=0.0, mat_idx=mat_antique)
            for side in (-1.0, 1.0):
                jx = cx + side * (niche_w * 0.5 + 0.15)
                _bm_add_battered_prism(bm, jx - 0.16, jx + 0.16, z0n, spr_n + 0.06, yn_b - 0.34, yn_s - 0.34, yn_s + 0.10, bevel=0.0, mat_idx=mat_stone)
            bm_add_arch_rib(bm, (cx, yn_s - 0.18, spr_n), span_x=niche_w, rise_z=ar_n, depth_y=0.38, thickness=0.26, axis="X", segments=16, mat_idx=mat_stone)
            bm_add_box(bm, (cx, yn_b - 0.22, z0n + 0.04), (niche_w + 0.62, 0.42, 0.18), bevel=0.0, mat_idx=mat_trav)

    # 2. Upper Tier: Single Monumental Slender Slit Clerestory Window (Z = 6.2..16.2m)
    # Split cleanly into lower (Z=6.2..11.75) & upper arched head (Z=12.65..16.25) across Z=12.2m entablature!
    frame_w = min(1.06, bay_w * 0.32)
    slit_w = max(0.38, frame_w * 0.52)

    for z_lo, z_hi, has_arch in ((6.20, 11.75, False), (12.65, 16.25, True)):
        ym_lo = y_wall_fn(z_lo)
        ym_hi = y_wall_fn(z_hi)
        arch_r = frame_w * 0.52 if has_arch else 0.0
        z_spr = z_hi - arch_r
        ym_spr = y_wall_fn(z_spr)

        # Dark steel recess cheek + slender warm-amber vertical slit following EXACT wall batter!
        _bm_add_battered_prism(bm, cx - frame_w * 0.5 + 0.04, cx + frame_w * 0.5 - 0.04, z_lo, z_spr, ym_lo - 0.05, ym_spr - 0.05, ym_spr + 0.06, bevel=0.0, mat_idx=mat_steel)
        _bm_add_battered_prism(bm, cx - slit_w * 0.5, cx + slit_w * 0.5, z_lo, z_spr, ym_lo - 0.09, ym_spr - 0.09, ym_spr + 0.02, bevel=0.0, mat_idx=mat_glass)
        if has_arch:
            pts_a = [
                (cx + math.cos(math.pi * (i / 16.0)) * (slit_w * 0.5), y_wall_fn(z_spr + math.sin(math.pi * (i / 16.0)) * (slit_w * 0.52)) - 0.09, z_spr + math.sin(math.pi * (i / 16.0)) * (slit_w * 0.52))
                for i in range(17)
            ]
            va = [bm.verts.new(p) for p in pts_a]
            try:
                fa = bm.faces.new(list(reversed(va)))
                fa.material_index = mat_glass
            except ValueError:
                pass

        # Projecting deep stone casing cheeks (0.36m shadow reveal, bevel=0.0 for lean vertex budget!)
        for side in (-1.0, 1.0):
            jx = cx + side * (frame_w * 0.5 + 0.14)
            _bm_add_battered_prism(bm, jx - 0.15, jx + 0.15, z_lo, z_spr + 0.04, ym_lo - 0.36, ym_spr - 0.36, ym_spr + 0.10, bevel=0.0, mat_idx=mat_stone)

        # Heavy dark-steel center spine + crisp horizontal bronze louver transoms
        _bm_add_battered_prism(bm, cx - 0.05, cx + 0.05, z_lo, z_hi - 0.06, ym_lo - 0.18, ym_hi - 0.18, ym_hi - 0.02, bevel=0.0, mat_idx=mat_steel)
        n_tr = 3 if not has_arch else 2
        for ti in range(1, n_tr + 1):
            tz = z_lo + (z_spr - z_lo) * (ti / (n_tr + 0.5))
            bm_add_box(bm, (cx, y_wall_fn(tz) - 0.16, tz), (frame_w - 0.02, 0.18, 0.11), bevel=0.0, mat_idx=mat_steel)

        if has_arch:
            bm_add_arch_rib(bm, (cx, ym_spr - 0.18, z_spr), span_x=frame_w, rise_z=arch_r, depth_y=0.40, thickness=0.26, axis="X", segments=16, mat_idx=mat_stone)
        else:
            bm_add_box(bm, (cx, ym_lo - 0.26, z_lo - 0.08), (frame_w + 0.56, 0.44, 0.20), bevel=0.0, mat_idx=mat_trav)


def _bm_add_wing_exterior_portico(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    cx: float,
    y_wall_fn,
    y_inner_face: float = -37.54,
    width: float = 3.60,
    height: float = 4.15,
    mat_stone: int = 1,
    mat_bronze: int = 2,
    mat_steel: int = 3,
    mat_trav: int = 8,
    mat_glass: int = 17,
    mat_antique: int = 18,
) -> None:
    """
    Build a grand framed arched exterior portico surround around SE Guardhouse (X=+41.5) or
    SW Shadow Gallery (X=-50.0) keeping the 3.6m x 4.15m opening 100% walkable & collider-clear!
    """
    half_w = width * 0.5
    spring_z = 2.75
    rise_z = height - spring_z  # 1.40m -> apex Z = 4.15
    y_front_bot = y_wall_fn(0.0) - 0.58  # ~ -39.43
    y_front_spr = y_wall_fn(spring_z) - 0.52
    y_front_top = y_wall_fn(height) - 0.50

    # 1. Deep stepped stone reveal jamb pilasters strictly outside cx ± half_w
    for side in (-1.0, 1.0):
        x_in = cx + side * half_w
        x_out = cx + side * (half_w + 0.68)
        x_lo, x_hi = min(x_in, x_out), max(x_in, x_out)
        _bm_add_battered_prism(bm_vis, x_lo, x_hi, 0.0, spring_z + 0.25, y_front_bot, y_front_spr, y_inner_face, bevel=0.04, mat_idx=mat_stone)
        # Collider strictly outside opening!
        bm_add_box(bm_col, (0.5 * (x_lo + x_hi), 0.5 * (y_front_bot + y_inner_face), 2.10), (abs(x_hi - x_lo), abs(y_front_bot - y_inner_face), 4.20), bevel=0.0, mat_idx=0)
        # Stepped travertine & bronze plinth shoe resting flush at Z=0.0 (strictly outside cx ± half_w!)
        bm_add_box(bm_vis, (cx + side * (half_w + 0.44), 0.5 * (y_front_bot - 0.12 + y_inner_face), 0.34), (0.84, abs(y_front_bot - 0.12 - y_inner_face), 0.68), bevel=0.04, mat_idx=mat_bronze)
        bm_add_box(bm_vis, (cx + side * (half_w + 0.44), y_front_bot - 0.06, 0.72), (0.76, 0.36, 0.12), bevel=0.0, mat_idx=mat_trav)
        # Inner bronze reveal trim lining full tunnel depth back to interior portal at Y=-37.54
        bm_add_box(bm_vis, (cx + side * (half_w + 0.08), 0.5 * (y_front_bot - 0.04 + y_inner_face), spring_z * 0.5), (0.14, abs(y_front_bot - 0.04 - y_inner_face), spring_z + 0.08), bevel=0.0, mat_idx=mat_bronze)
        # Carved springline capital moulding (strictly outside cx ± half_w!)
        bm_add_box(bm_vis, (cx + side * (half_w + 0.44), y_front_spr - 0.06, spring_z + 0.06), (0.84, 0.52, 0.24), bevel=0.0, mat_idx=mat_trav)
        # Flanking sculpted antique-bronze lantern sconce illuminating the wing entrance!
        _bm_add_bronze_lantern_sconce(bm_vis, cx + side * (half_w + 0.44), y_front_spr + 0.04, 2.38, height=1.18, width=0.36, depth=0.26, mat_bronze=mat_antique, mat_trim=mat_bronze, mat_steel=mat_steel, mat_glass=mat_glass)

    # 2. Deep 24-seg arched monolithic stone & inner bronze archivolt spanning back to Y=-37.54
    tunnel_depth = abs(y_front_spr - y_inner_face)
    tunnel_yc = 0.5 * (y_front_spr + y_inner_face)
    bm_add_arch_rib(bm_vis, (cx, tunnel_yc - 0.02, spring_z), span_x=width, rise_z=rise_z, depth_y=tunnel_depth + 0.08, thickness=0.16, axis="X", segments=24, mat_idx=mat_bronze)
    bm_add_arch_rib(bm_vis, (cx, tunnel_yc - 0.08, spring_z), span_x=width + 0.26, rise_z=rise_z + 0.13, depth_y=tunnel_depth + 0.16, thickness=0.38, axis="X", segments=24, mat_idx=mat_stone)
    bm_add_arch_rib(bm_vis, (cx, y_front_spr - 0.06, spring_z), span_x=width + 0.96, rise_z=rise_z + 0.48, depth_y=0.34, thickness=0.12, axis="X", segments=24, mat_idx=mat_trav)

    # Watertight battered spandrel fill above arch up to entablature hood (Z=4.65)
    _bm_add_battered_arch_spandrels(
        bm_vis, cx, lambda z: y_wall_fn(z) - 0.42, y_inner_face, spring_z, 4.65, half_w + 0.18, rise_z + 0.10, half_segs=12, mat_idx=mat_stone
    )
    # Sculpted antique-bronze keystone crest at arch apex
    bm_add_box(bm_vis, (cx, y_front_top - 0.14, height + 0.24), (0.48, 0.44, 0.62), bevel=0.03, mat_idx=mat_trav)
    bm_add_box(bm_vis, (cx, y_front_top - 0.24, height + 0.26), (0.28, 0.20, 0.46), bevel=0.0, mat_idx=mat_antique)

    # 3. Projecting beveled portico entablature hood (Z=4.65..5.45) supported by carved corbels
    bm_add_box(bm_vis, (cx, y_front_top - 0.28, 4.95), (width + 1.95, 1.15, 0.46), bevel=0.04, mat_idx=mat_stone)
    bm_add_box(bm_vis, (cx, y_front_top - 0.36, 5.26), (width + 2.15, 1.28, 0.18), bevel=0.0, mat_idx=mat_bronze)
    bm_add_box(bm_vis, (cx, y_front_top - 0.20, 4.66), (width + 1.68, 0.92, 0.14), bevel=0.0, mat_idx=mat_trav)
    for cx_cb in (-2.05, -1.20, 1.20, 2.05):
        bm_add_box(bm_vis, (cx + cx_cb, y_front_top - 0.18, 4.46), (0.26, 0.42, 0.34), bevel=0.0, mat_idx=mat_trav)


def _bm_add_battered_prism_x(
    bm: bmesh.types.BMesh,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    x_lo_bot: float,
    x_hi_bot: float,
    x_lo_top: float,
    x_hi_top: float,
    mat_idx: int = 1,
) -> list[bmesh.types.BMFace]:
    """Build a watertight battered monolithic wall/pier prism with sloped X faces and guaranteed outward normals."""
    if y1 - y0 < 1e-4 or z1 - z0 < 1e-4:
        return []
    xb0, xb1 = (x_lo_bot, x_hi_bot) if x_lo_bot < x_hi_bot else (x_hi_bot, x_lo_bot)
    xt0, xt1 = (x_lo_top, x_hi_top) if x_lo_top < x_hi_top else (x_hi_top, x_lo_top)
    v0 = bm.verts.new((xb0, y0, z0))
    v1 = bm.verts.new((xb1, y0, z0))
    v2 = bm.verts.new((xb1, y1, z0))
    v3 = bm.verts.new((xb0, y1, z0))
    v4 = bm.verts.new((xt0, y0, z1))
    v5 = bm.verts.new((xt1, y0, z1))
    v6 = bm.verts.new((xt1, y1, z1))
    v7 = bm.verts.new((xt0, y1, z1))
    quads = [
        (v0, v3, v2, v1),  # -Z
        (v4, v5, v6, v7),  # +Z
        (v0, v1, v5, v4),  # -Y
        (v2, v3, v7, v6),  # +Y
        (v3, v0, v4, v7),  # -X
        (v1, v2, v6, v5),  # +X
    ]
    faces = []
    for q in quads:
        f = bm.faces.new(q)
        f.material_index = mat_idx
        faces.append(f)
    return faces


def _bm_add_coruscant_city_block(
    bm: bmesh.types.BMesh,
    bx: float,
    by: float,
    z_floor: float,
    bw: float,
    bd: float,
    bh: float,
    yaw: float,
    style: int,
    z_max_allowed: float = -6.0,
    mat_body: int = 6,
    mat_dark: int = 10,
    mat_trim: int = 3,
    mat_glow: int = 13,
) -> float:
    """
    Build an articulated Episode III Coruscant lower/mid-rise urban megablock (4 Art-Deco styles)
    seated solidly on z_floor with setbacks, corner piers, rooftop mechanical decks & antenna masts,
    strictly capped below z_max_allowed (protecting LAAT flight corridors!).
    Returns mid-tier Z suitable for connecting skybridges.
    """
    max_total_h = max(8.0, z_max_allowed - z_floor)
    h = min(bh, max_total_h)
    c, s = math.cos(yaw), math.sin(yaw)

    def _rot(lx: float, ly: float) -> tuple[float, float]:
        return (bx + c * lx - s * ly, by + s * lx + c * ly)

    if style == 0:
        # Style 0: Stepped Art-Deco Terrace Megablock with corner fins, cornice band & mechanical penthouse
        h1 = h * 0.56
        h2 = h * 0.28
        h3 = min(h * 0.10, max(1.4, max_total_h - (h1 + h2) - 2.0))
        bm_add_box(bm, (bx, by, z_floor + h1 * 0.5), (bw, bd, h1), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (bx, by, z_floor + h1 + 0.45), (bw + 0.7, bd + 0.7, 0.90), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (bx, by, z_floor + h1 + h2 * 0.5), (bw * 0.72, bd * 0.70, h2), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        # 4 dark-steel Art-Deco corner buttress ribs
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                px, py = _rot(sx * bw * 0.47, sy * bd * 0.47)
                bm_add_box(bm, (px, py, z_floor + (h1 + h2 * 0.45) * 0.5), (bw * 0.11, bd * 0.11, h1 + h2 * 0.45), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Offset mechanical penthouse + vent housing
        top_z = z_floor + h1 + h2
        if h3 > 0.8:
            px, py = _rot(bw * 0.08, -bd * 0.06)
            bm_add_box(bm, (px, py, top_z + h3 * 0.5), (bw * 0.42, bd * 0.38, h3), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
            vx, vy = _rot(-bw * 0.16, bd * 0.14)
            bm_add_box(bm, (vx, vy, top_z + h3 * 0.35), (bw * 0.18, bd * 0.22, h3 * 0.70), bevel=0.0, mat_idx=mat_trim, rot_euler=(0, 0, yaw))
            top_z += h3
        mast_h = min(6.5, max(0.0, z_max_allowed - top_z - 0.5))
        if mast_h >= 1.8:
            mx, my = _rot(bw * 0.08, -bd * 0.06)
            bm_add_box(bm, (mx, my, top_z + mast_h * 0.5), (0.55, 0.55, mast_h), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        return z_floor + h1 * 0.82

    elif style == 1:
        # Style 1: Twin-Wing Industrial Concourse with recessed service bridge & rooftop landing bezel
        h1 = h * 0.44
        h2 = h * 0.46
        bm_add_box(bm, (bx, by, z_floor + h1 * 0.5), (bw, bd, h1), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (bx, by, z_floor + h1 + 0.40), (bw + 0.5, bd + 0.5, 0.80), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        sep = bw * 0.27
        for side in (-1.0, 1.0):
            px, py = _rot(side * sep, 0.0)
            wh = h2 * (1.0 if side < 0 else 0.82)
            bm_add_box(bm, (px, py, z_floor + h1 + wh * 0.5), (bw * 0.34, bd * 0.82, wh), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
            bm_add_box(bm, (px, py, z_floor + h1 + wh + 0.45), (bw * 0.36, bd * 0.84, 0.90), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Recessed dark-steel connector bridge between twin wings
        bm_add_box(bm, (bx, by, z_floor + h1 + h2 * 0.48), (sep * 1.9, bd * 0.30, max(1.6, h2 * 0.16)), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        # Subtle muted rooftop landing deck pad bezel on lower wing
        pad_z = z_floor + h1 + h2 * 0.82 + 0.95
        if pad_z + 0.6 < z_max_allowed:
            px, py = _rot(sep, 0.0)
            pr = min(bw * 0.16, bd * 0.26)
            bm_add_cylinder(bm, (px, py, pad_z), pr, pr, 0.45, segments=24, mat_idx=mat_trim)
            bm_add_box(bm, (px, py, pad_z + 0.26), (pr * 1.4, pr * 0.22, 0.14), bevel=0.0, mat_idx=mat_glow, rot_euler=(0, 0, yaw))
        return z_floor + h1 + h2 * 0.35

    elif style == 2:
        # Style 2: Faceted Coruscant Rotunda Mid-Rise (broad podium + 24-seg cylindrical drum + collar + mast)
        h1 = h * 0.42
        h2 = h * 0.44
        r_drum = min(bw, bd) * 0.38
        bm_add_box(bm, (bx, by, z_floor + h1 * 0.5), (bw, bd, h1), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        bm_add_cylinder(bm, (bx, by, z_floor + h1 + h2 * 0.5), r_drum * 1.04, r_drum * 0.94, h2, segments=24, mat_idx=mat_body)
        # Cantilevered dark-steel observation collar & subtle thin trim line
        bm_add_cylinder(bm, (bx, by, z_floor + h1 + h2 * 0.68), r_drum * 1.16, r_drum * 1.16, max(1.0, h * 0.045), segments=24, mat_idx=mat_dark)
        # Stepped mechanical crown
        crown_h = min(h * 0.10, max(0.8, z_max_allowed - (z_floor + h1 + h2) - 1.0))
        top_z = z_floor + h1 + h2
        if crown_h > 0.7:
            bm_add_box(bm, (bx, by, top_z + crown_h * 0.5), (r_drum * 1.05, r_drum * 1.05, crown_h), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
            top_z += crown_h
        mast_h = min(7.0, max(0.0, z_max_allowed - top_z - 0.5))
        if mast_h >= 1.8:
            bm_add_box(bm, (bx, by, top_z + mast_h * 0.5), (0.50, 0.50, mast_h), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        return z_floor + h1 + h2 * 0.40

    else:
        # Style 3: Triple-Stepped Canyon Megastructure with vertical piers & thin recessed horizon light slit
        h1 = h * 0.46
        h2 = h * 0.30
        h3 = h * 0.16
        bm_add_box(bm, (bx, by, z_floor + h1 * 0.5), (bw, bd, h1), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        ox2, oy2 = _rot(bw * 0.06, bd * 0.05)
        bm_add_box(bm, (ox2, oy2, z_floor + h1 + h2 * 0.5), (bw * 0.78, bd * 0.74, h2), bevel=0.0, mat_idx=mat_body, rot_euler=(0, 0, yaw))
        # Crisp narrow horizon trim line (never thick blinding block!)
        bm_add_box(bm, (ox2, oy2, z_floor + h1 + h2 - 0.5), (bw * 0.80, bd * 0.76, 0.28), bevel=0.0, mat_idx=mat_glow, rot_euler=(0, 0, yaw))
        bm_add_box(bm, (ox2, oy2, z_floor + h1 + h2 + 0.35), (bw * 0.81, bd * 0.77, 0.70), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        ox3, oy3 = _rot(-bw * 0.08, -bd * 0.06)
        bm_add_box(bm, (ox3, oy3, z_floor + h1 + h2 + h3 * 0.5), (bw * 0.48, bd * 0.46, h3), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        for side in (-1.0, 1.0):
            px, py = _rot(side * bw * 0.46, 0.0)
            bm_add_box(bm, (px, py, z_floor + (h1 + h2 * 0.65) * 0.5), (bw * 0.12, bd * 0.28, h1 + h2 * 0.65), bevel=0.0, mat_idx=mat_dark, rot_euler=(0, 0, yaw))
        return z_floor + h1 * 0.85


def build_terrace_skyline(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 5: Exterior Night Terrace, Burning Ziggurat & 360 Coruscant Skyline ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["terrace_deck"],          # 0  Dark wet-stone reflective veranda deck (Refs #1 & #3!)
        mats["terrace_facade"],        # 1  Weathered monolithic warm-slate ashlar Temple facade
        mats["bronze_gold"],           # 2  Dark brushed pewter-bronze architectural trim
        mats["dark_steel"],            # 3  Matte black lamp poles, mullions, frames & spire crowns
        mats["lamp_ivory"],            # 4  Warm-ivory frosted vertical cylindrical lanterns (Refs #1 & #3!)
        mats["sconce_amber"],          # 5  Warm illuminated basal colonnade slits & alcove headers
        mats["coruscant_tower"],       # 6  Ultra-fine dark Art-Deco skyscraper facade atlas
        mats["ziggurat_burning"],      # 7  Dark battered monolithic burning Temple ziggurat (Ref #0!)
        mats["marble_cream"],          # 8  Honed travertine portal apron, sills & cornice accents
        mats["scorched_stone"],        # 9  Order 66 blast scorch marks
        mats["coruscant_spire_dark"],  # 10 Unlit dark metallic bullet-domes, spire tops & antennas
        mats["coruscant_storm_sky"],   # 11 2048x1024 dramatic stormy nocturnal Coruscant cloud sky dome
        mats["cloud_mist_ring"],       # 12 Translucent atmospheric storm-cloud mist ring
        mats["traffic_amber"],         # 13 Distant horizontal speeder traffic headlights
        mats["traffic_red"],           # 14 Distant speeder traffic taillights
        mats["fire_smoke_plume"],      # 15 Translucent fiery orange Order 66 smoke & flame plumes
        mats["beacon_red"],            # 16 Red aviation/security indicator
        mats["terrace_bollard_glass"], # 17 Recessed warm-amber fluted lantern & backlit lancet glass
        mats["antique_bronze"],        # 18 Sculpted Coruscant antique-bronze crest, sconces & bollards
        mats["fountain_water"],        # 19 West Memorial Courtyard reflection basin water
        mats["fountain_uplight_aqua"], # 20 Underwater aqua crystal fountain uplight accents
    ]

    # -------------------------------------------------------------------------
    # A. Playable Exterior Wet-Stone Terrace Deck & Film-Reference Temple South Facade (v1.12.0)
    # -------------------------------------------------------------------------
    bm_deck = bmesh.new()
    bm_deck_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()
    bm_terrace_water = bmesh.new()

    # Main exterior wet-stone terrace deck Z=0.0 (widened X: [-32, +32], shifted Y: [-60, -38]) + cantilevered sub-plinth
    bm_add_box(bm_deck, (0.0, -49.0, -0.55), (64.4, 22.4, 1.10), bevel=0.08, mat_idx=0)
    bm_add_box(bm_deck, (0.0, -49.0, -3.50), (61.0, 20.0, 4.80), bevel=0.25, mat_idx=1)
    bm_add_box(bm_deck_col, (0.0, -49.0, -0.55), (64.4, 22.4, 1.10), bevel=0.0, mat_idx=0)

    # Raised central entrance apron Z=0.40 matching widened 14.0m Grand Hall South breach doorway (X:[-7.8,+7.8], Y:[-42,-38])
    bm_add_box(bm_deck, (0.0, -40.0, 0.20), (15.6, 4.20, 0.40), bevel=0.04, mat_idx=8)
    bm_add_box(bm_deck_col, (0.0, -40.0, 0.20), (15.6, 4.20, 0.40), bevel=0.0, mat_idx=0)

    # Wide Ceremonial Exterior Steps descending from apron (Y=-42, Z=0.40) to Terrace Deck (Y=-44.8, Z=0.00)
    bm_add_stair_flight(
        bm_st_vis,
        bm_st_col,
        (0.0, -44.8, 0.0),
        (0.0, -42.0, 0.40),
        width=15.0,
        step_count=4,
        mat_tread=0,
        mat_trim=2,
        add_balustrades=True,
        balustrade_height=0.88,
        balustrade_thick=0.34,
    )

    # Subtle recessed pewter octagonal landing pad rings & scorched LAAT marks
    for lx in (-14.5, 0.0, 14.5):
        bm_add_cylinder(bm_deck, (lx, -52.5, 0.010), 4.6, 4.6, 0.018, segments=28, mat_idx=2)
        bm_add_cylinder(bm_deck, (lx, -52.5, 0.014), 4.35, 4.35, 0.018, segments=28, mat_idx=0)
    bm_add_cylinder(bm_deck, (-6.5, -49.5, 0.018), 2.3, 1.9, 0.012, segments=24, mat_idx=9)
    bm_add_cylinder(bm_deck, (8.5, -54.0, 0.018), 2.7, 2.1, 0.012, segments=24, mat_idx=9)

    # -------------------------------------------------------------------------
    # A1. MONUMENTAL BATTERED CENTRAL ENTRANCE PAVILION (X=[-20.75, +20.75], Z=0.0..28.2)
    # Clads cleanly in front of GrandHall_Walls (Y=-38.70, old lintel -38.82, ceiling -38.80)
    # with ZERO Z-fighting and 100% clear central (X=[-7,+7], Z=[0.4,10.2]) & side portals!
    # -------------------------------------------------------------------------
    def _y_center_face(z: float) -> float:
        # Authentic monolithic Episode III inward batter: -39.58 at Z=0.0 -> -38.94 at Z=26.6
        return -39.58 + (z / 26.6) * 0.64

    Y_CENTER_BACK = -38.73  # Strictly South of GrandHall_Walls (-38.70) — ZERO interior clipping!

    # 1. Lower Battered Cladding Panels (Z=0.0..12.1) strictly outside all 3 portal openings
    for side in (-1.0, 1.0):
        # Outer flank cladding X = ±[13.50, 20.80], Z = 0.0..12.1
        xo0, xo1 = sorted((side * 13.50, side * 20.80))
        _bm_add_battered_prism(bm_deck, xo0, xo1, 0.0, 12.1, _y_center_face(0.0), _y_center_face(12.1), Y_CENTER_BACK, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck_col, (0.5 * (xo0 + xo1), -39.15, 6.0), (abs(xo1 - xo0), 0.84, 12.0), bevel=0.0, mat_idx=0)
        # Stepped monolithic stone & bronze plinth base along outer flank (Z=0.0..1.30)
        _bm_add_battered_prism(bm_deck, xo0, xo1, 0.0, 1.18, _y_center_face(0.0) - 0.24, _y_center_face(1.18) - 0.16, _y_center_face(1.18) + 0.05, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (0.5 * (xo0 + xo1), _y_center_face(1.24) - 0.12, 1.24), (abs(xo1 - xo0) + 0.10, 0.42, 0.14), bevel=0.0, mat_idx=2)

        # Lower outer bay recessed blind double-arch panel between mid-pier (±14.2) & corner buttress (±19.6)
        bx_lo = side * 16.95
        _bm_add_battered_prism(bm_deck, bx_lo - 1.26, bx_lo + 1.26, 1.44, 4.10, _y_center_face(1.44) - 0.06, _y_center_face(4.10) - 0.06, _y_center_face(4.10) + 0.06, bevel=0.0, mat_idx=3)
        _bm_add_battered_prism(bm_deck, bx_lo - 0.16, bx_lo + 0.16, 1.48, 4.05, _y_center_face(1.48) - 0.14, _y_center_face(4.05) - 0.14, _y_center_face(4.05) + 0.02, bevel=0.0, mat_idx=18)
        bm_add_arch_rib(bm_deck, (bx_lo, _y_center_face(4.1) - 0.16, 4.10), span_x=2.55, rise_z=0.92, depth_y=0.36, thickness=0.28, axis="X", segments=24, mat_idx=1)
        bm_add_box(bm_deck, (bx_lo, _y_center_face(1.38) - 0.18, 1.40), (2.95, 0.36, 0.18), bevel=0.0, mat_idx=8)
        # Middle outer bay brooding recessed blind relief niche with slender warm-amber center slit (Z=5.8..11.2)
        _bm_add_battered_prism(bm_deck, bx_lo - 0.92, bx_lo + 0.92, 5.90, 10.25, _y_center_face(5.90) - 0.05, _y_center_face(10.25) - 0.05, _y_center_face(10.25) + 0.06, bevel=0.0, mat_idx=3)
        _bm_add_battered_prism(bm_deck, bx_lo - 0.12, bx_lo + 0.12, 6.20, 10.15, _y_center_face(6.20) - 0.11, _y_center_face(10.15) - 0.11, _y_center_face(10.15) + 0.02, bevel=0.0, mat_idx=17)
        for j_s in (-1.0, 1.0):
            _bm_add_battered_prism(bm_deck, bx_lo + j_s * 1.04 - 0.14, bx_lo + j_s * 1.04 + 0.14, 5.90, 10.30, _y_center_face(5.90) - 0.32, _y_center_face(10.30) - 0.32, _y_center_face(10.30) + 0.08, bevel=0.0, mat_idx=1)
            _bm_add_battered_prism(bm_deck, bx_lo + j_s * 0.44 - 0.08, bx_lo + j_s * 0.44 + 0.08, 6.05, 10.15, _y_center_face(6.05) - 0.16, _y_center_face(10.15) - 0.16, _y_center_face(10.15) + 0.02, bevel=0.0, mat_idx=18)
        bm_add_arch_rib(bm_deck, (bx_lo, _y_center_face(10.25) - 0.18, 10.25), span_x=1.84, rise_z=0.78, depth_y=0.38, thickness=0.26, axis="X", segments=24, mat_idx=1)
        bm_add_box(bm_deck, (bx_lo, _y_center_face(5.85) - 0.22, 5.85), (2.36, 0.40, 0.20), bevel=0.0, mat_idx=8)

        # Wall above Side-Aisle Portal X = ±[9.50, 13.50], Z = 4.20..12.1 (strictly ABOVE Z=4.20!)
        xs0, xs1 = sorted((side * 9.50, side * 13.50))
        _bm_add_battered_prism(bm_deck, xs0, xs1, 4.22, 12.1, _y_center_face(4.22), _y_center_face(12.1), Y_CENTER_BACK, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck_col, (side * 11.50, -39.12, 8.20), (4.00, 0.78, 7.90), bevel=0.0, mat_idx=0)
        # Middle tier brooding monolithic blind relief alcove above side portal (X=±11.5, Z=5.8..11.2, slender amber slit!)
        mx_s = side * 11.50
        _bm_add_battered_prism(bm_deck, mx_s - 1.15, mx_s + 1.15, 5.92, 10.20, _y_center_face(5.92) - 0.05, _y_center_face(10.20) - 0.05, _y_center_face(10.20) + 0.06, bevel=0.0, mat_idx=3)
        _bm_add_battered_prism(bm_deck, mx_s - 0.14, mx_s + 0.14, 6.20, 10.10, _y_center_face(6.20) - 0.11, _y_center_face(10.10) - 0.11, _y_center_face(10.10) + 0.02, bevel=0.0, mat_idx=17)
        for j_s in (-1.0, 1.0):
            _bm_add_battered_prism(bm_deck, mx_s + j_s * 1.28 - 0.15, mx_s + j_s * 1.28 + 0.15, 5.92, 10.25, _y_center_face(5.92) - 0.34, _y_center_face(10.25) - 0.34, _y_center_face(10.25) + 0.08, bevel=0.0, mat_idx=1)
            _bm_add_battered_prism(bm_deck, mx_s + j_s * 0.56 - 0.10, mx_s + j_s * 0.56 + 0.10, 6.08, 10.12, _y_center_face(6.08) - 0.18, _y_center_face(10.12) - 0.18, _y_center_face(10.12) + 0.02, bevel=0.0, mat_idx=18)
        bm_add_arch_rib(bm_deck, (mx_s, _y_center_face(10.20) - 0.18, 10.20), span_x=2.30, rise_z=0.92, depth_y=0.38, thickness=0.28, axis="X", segments=24, mat_idx=1)
        bm_add_box(bm_deck, (mx_s, _y_center_face(5.85) - 0.22, 5.85), (2.82, 0.42, 0.20), bevel=0.0, mat_idx=8)

        # --- Deeply Framed Arched Side-Aisle Portal Surround (X=±11.5, clear opening ±[9.5, 13.5], Z=[0, 4.20]) ---
        # Strictly ZERO colliders or protruding jamb trim inside X=±[9.5, 13.5], Z=[0.0, 4.20]!
        sp_spring = 2.80
        sp_rise = 1.40  # apex = 4.20 matching GrandHall_Walls side arch rib at Y=-38.0!
        # Stepped beveled jamb piers strictly outside ±9.50 and ±13.50
        bm_add_box(bm_deck, (side * 9.40, -39.24, sp_spring * 0.5), (0.18, 1.38, sp_spring + 0.08), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (side * 13.60, -39.24, sp_spring * 0.5), (0.18, 1.38, sp_spring + 0.08), bevel=0.0, mat_idx=2)
        _bm_add_battered_prism(bm_deck, min(side * 13.52, side * 14.18), max(side * 13.52, side * 14.18), 0.0, sp_spring + 0.28, -39.96, -39.88, -38.48, bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (side * 13.92, -39.32, 0.34), (0.78, 1.44, 0.68), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck, (side * 13.94, -39.94, sp_spring + 0.06), (0.80, 0.44, 0.24), bevel=0.0, mat_idx=8)
        bm_add_box(bm_deck, (side * 9.24, -39.94, sp_spring + 0.06), (0.48, 0.44, 0.24), bevel=0.0, mat_idx=8)
        # Sculpted 24-seg arched monolithic stone surround + chamfered inner bronze archivolt (meets interior arch at Y=-38.48!)
        bm_add_arch_rib(bm_deck, (mx_s, -39.18, sp_spring), span_x=4.00, rise_z=sp_rise, depth_y=1.42, thickness=0.16, axis="X", segments=24, mat_idx=2)
        bm_add_arch_rib(bm_deck, (mx_s, -39.32, sp_spring), span_x=4.26, rise_z=sp_rise + 0.13, depth_y=1.34, thickness=0.36, axis="X", segments=24, mat_idx=1)
        bm_add_arch_rib(bm_deck, (mx_s, -39.94, sp_spring), span_x=4.94, rise_z=sp_rise + 0.46, depth_y=0.28, thickness=0.11, axis="X", segments=24, mat_idx=8)
        _bm_add_battered_arch_spandrels(bm_deck, mx_s, _y_center_face, -38.50, sp_spring, 4.65, 2.12, sp_rise + 0.12, half_segs=12, mat_idx=1)
        # Carved antique-bronze keystone block above side arch
        bm_add_box(bm_deck, (mx_s, -39.98, 4.38), (0.46, 0.42, 0.56), bevel=0.03, mat_idx=8)
        bm_add_box(bm_deck, (mx_s, -40.10, 4.40), (0.26, 0.18, 0.42), bevel=0.0, mat_idx=18)
        # Carved transom entablature hood (Z=4.6..5.2) + corbels
        bm_add_box(bm_deck, (mx_s, -39.78, 4.92), (4.95, 1.08, 0.44), bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (mx_s, -39.88, 5.20), (5.15, 1.20, 0.16), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (mx_s, -39.72, 4.64), (4.72, 0.88, 0.14), bevel=0.0, mat_idx=8)
        for cb_off in (-1.95, -1.05, 1.05, 1.95):
            bm_add_box(bm_deck, (mx_s + cb_off, -39.76, 4.46), (0.24, 0.38, 0.30), bevel=0.0, mat_idx=8)

    # 2. Grand Recessed Central Cathedral Portico (X=[-7.0, +7.0], exact clear opening Z=[0.40, 10.20])
    # Watertight battered arch spandrels above central breach arch (spring Z=4.25, rise=5.95 -> apex 10.20) up to Z=12.1
    _bm_add_battered_arch_spandrels(bm_deck, 0.0, _y_center_face, Y_CENTER_BACK, 4.25, 12.10, 7.05, 6.02, half_segs=16, mat_idx=1)
    # Header fascia above arch apex Z=10.22..12.10 cleanly swallowing GrandHall_Walls' old lintel stick (Y=-38.82, Z=10.77..11.19)!
    _bm_add_battered_prism(bm_deck, -7.25, 7.25, 10.38, 12.10, _y_center_face(10.38), _y_center_face(12.10), Y_CENTER_BACK, bevel=0.03, mat_idx=1)
    bm_add_box(bm_deck_col, (0.0, -39.10, 11.20), (14.4, 0.72, 1.80), bevel=0.0, mat_idx=0)

    # 3-Tier Receding Stepped Stone & Pewter-Bronze Archivolts (32-seg curved arches, strictly >= radius 7.0!)
    # Tier 1 (Deepest Inner Reveal, Y=-39.18..-38.74): Chamfered Pewter-Bronze Archivolt & Inner Jambs
    bm_add_arch_rib(bm_deck, (0.0, -38.96, 4.25), span_x=14.00, rise_z=5.95, depth_y=0.46, thickness=0.26, axis="X", segments=32, mat_idx=2)
    # Tier 2 (Middle Stepped Reveal, Y=-39.66..-39.12): Honed Travertine Archivolt + Dark-Steel Shadow Fillet
    bm_add_arch_rib(bm_deck, (0.0, -39.39, 4.25), span_x=14.44, rise_z=6.18, depth_y=0.56, thickness=0.34, axis="X", segments=32, mat_idx=8)
    bm_add_arch_rib(bm_deck, (0.0, -39.50, 4.25), span_x=14.34, rise_z=6.12, depth_y=0.38, thickness=0.09, axis="X", segments=32, mat_idx=3)
    # Tier 3 (Monumental Outer Cathedral Ring, Y=-40.14..-39.42): Monolithic Slate-Stone Archivolt + Outer Bronze Hood
    bm_add_arch_rib(bm_deck, (0.0, -39.78, 4.25), span_x=15.08, rise_z=6.50, depth_y=0.72, thickness=0.50, axis="X", segments=32, mat_idx=1)
    bm_add_arch_rib(bm_deck, (0.0, -40.06, 4.25), span_x=16.06, rise_z=6.98, depth_y=0.36, thickness=0.16, axis="X", segments=32, mat_idx=2)

    # Matching 3-step recessed vertical jambs flanking X=±7.0 (Z=0.40..4.25, strictly |X| >= 7.01!)
    for side in (-1.0, 1.0):
        bm_add_box(bm_deck, (side * 7.13, -38.96, 2.34), (0.24, 0.48, 3.92), bevel=0.025, mat_idx=2)
        bm_add_box(bm_deck, (side * 7.39, -39.39, 2.34), (0.34, 0.58, 3.92), bevel=0.03, mat_idx=8)
        bm_add_box(bm_deck, (side * 7.73, -39.78, 2.34), (0.48, 0.72, 3.92), bevel=0.04, mat_idx=1)
        # Carved stepped impost capital shelf at arch springline Z=4.25
        bm_add_box(bm_deck, (side * 7.54, -39.58, 4.26), (1.04, 1.24, 0.28), bevel=0.035, mat_idx=8)
        bm_add_box(bm_deck, (side * 7.54, -39.66, 4.44), (1.12, 1.32, 0.14), bevel=0.025, mat_idx=2)

    # Sculpted Antique-Bronze Keystone Crest crowning the Central Breach Arch (Z=10.22..11.48)
    bm_add_box(bm_deck, (0.0, -40.04, 10.86), (1.16, 0.72, 1.26), bevel=0.06, mat_idx=8)
    bm_add_box(bm_deck, (0.0, -40.28, 10.92), (0.76, 0.34, 1.04), bevel=0.04, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -40.42, 10.90), (0.36, 0.20, 0.92), bevel=0.03, mat_idx=18)
    bm_add_box(bm_deck, (0.0, -40.44, 10.96), (0.68, 0.16, 0.18), bevel=0.02, mat_idx=18)

    # Bold Cantilevered Beveled Portico Cornice Brow (Z=11.4..12.4) supported by carved stone/bronze corbel dentils!
    bm_add_box(bm_deck, (0.0, -39.88, 11.72), (19.6, 1.56, 0.56), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (0.0, -39.96, 12.14), (20.2, 1.72, 0.32), bevel=0.04, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -39.86, 12.38), (19.9, 1.54, 0.18), bevel=0.0, mat_idx=8)
    bm_add_box(bm_deck, (0.0, -39.84, 11.40), (19.2, 1.40, 0.16), bevel=0.0, mat_idx=8)
    # Rhythmic carved travertine & bronze corbel dentil brackets under portico brow
    for d_i in range(-7, 8):
        dx_d = d_i * 1.12
        bm_add_box(bm_deck, (dx_d, -40.16, 11.24), (0.32, 0.58, 0.36), bevel=0.0, mat_idx=8 if (d_i % 2 == 0) else 2)

    # Continuous Horizontal Beveled Entablature Stringcourses across side bays (Z=4.9m, Z=12.1m, Z=25.4m)
    for side in (-1.0, 1.0):
        xc_f = side * 17.15
        bm_add_box(bm_deck, (xc_f, _y_center_face(4.92) - 0.24, 4.92), (7.6, 0.62, 0.38), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (xc_f, _y_center_face(5.18) - 0.28, 5.18), (7.8, 0.72, 0.14), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (xc_f, _y_center_face(4.68) - 0.20, 4.68), (7.5, 0.54, 0.14), bevel=0.0, mat_idx=8)
        xc_m = side * 15.25
        bm_add_box(bm_deck, (xc_m, _y_center_face(11.88) - 0.26, 11.88), (11.5, 0.84, 0.44), bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (xc_m, _y_center_face(12.22) - 0.32, 12.22), (11.8, 0.96, 0.24), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (xc_m, _y_center_face(11.60) - 0.22, 11.60), (11.3, 0.72, 0.14), bevel=0.0, mat_idx=8)

    # 3. Grand Upper Facade Clerestory Wall & Deeply Recessed Lancet Gallery (Z=12.4..25.4)
    _bm_add_battered_prism(bm_deck, -20.80, 20.80, 12.10, 14.20, _y_center_face(12.10), _y_center_face(14.20), Y_CENTER_BACK, bevel=0.0, mat_idx=1)
    _bm_add_battered_prism(bm_deck, -20.80, 20.80, 24.40, 25.80, _y_center_face(24.40), _y_center_face(25.80), Y_CENTER_BACK, bevel=0.0, mat_idx=1)

    # Solid masonry wall piers strictly BETWEEN the recessed lancet openings (Z=14.2..24.4)
    # Exact symmetrical lancet cavities: ±16.35 (w=1.86), ±11.50 (w=2.10), ±5.40 (w=1.56), upper twin ±2.35 (w=1.06, Z=20.2..24.4)
    upper_solid_spans = [
        (-20.80, -17.28), (-15.42, -12.55), (-10.45, -6.18),
        (6.18, 10.45), (12.55, 15.42), (17.28, 20.80),
    ]
    for ux0, ux1 in upper_solid_spans:
        _bm_add_battered_prism(bm_deck, ux0, ux1, 14.20, 24.40, _y_center_face(14.20), _y_center_face(24.40), Y_CENTER_BACK, bevel=0.0, mat_idx=1)
    # Central backdrop wall behind the 3D Jedi Order Medallion (X=[-4.62, +4.62], Z=14.20..20.20)
    _bm_add_battered_prism(bm_deck, -4.62, 4.62, 14.20, 20.20, _y_center_face(14.20), _y_center_face(20.20), Y_CENTER_BACK, bevel=0.0, mat_idx=1)
    # Upper twin-lancet masonry piers above the Medallion (Z=20.20..24.40)
    for mx0, mx1 in ((-4.62, -2.88), (-1.82, 1.82), (2.88, 4.62)):
        _bm_add_battered_prism(bm_deck, mx0, mx1, 20.20, 24.40, _y_center_face(20.20), _y_center_face(24.40), Y_CENTER_BACK, bevel=0.0, mat_idx=1)

    # Recessed Clerestory Lancet Window Niches (deep stepped stone reveals, moody slender warm-amber slits!)
    Y_LANCET_GLASS = -38.80  # 0.10m strictly in front of GrandHall_Walls (-38.70) — ZERO Z-fighting!
    for side in (-1.0, 1.0):
        _bm_add_recessed_lancet_window(bm_deck, side * 16.35, 14.20, 24.40, 1.86, _y_center_face, Y_LANCET_GLASS, slit_ratio=0.46, transom_rows=5)
        _bm_add_recessed_lancet_window(bm_deck, side * 11.50, 14.20, 24.40, 2.10, _y_center_face, Y_LANCET_GLASS, slit_ratio=0.46, transom_rows=5)
        _bm_add_recessed_lancet_window(bm_deck, side * 5.40, 14.20, 24.40, 1.56, _y_center_face, Y_LANCET_GLASS, slit_ratio=0.48, transom_rows=5)
        # Upper twin slender lancet slits flanking the Jedi Order Medallion crest (X = ±2.35, Z = 20.2..24.4)
        _bm_add_recessed_lancet_window(bm_deck, side * 2.35, 20.20, 24.40, 1.06, _y_center_face, Y_LANCET_GLASS, slit_ratio=0.46, transom_rows=2)
        # Slim stepped vertical stone/bronze shrine pilasters framing the Medallion at X = ±3.72
        _bm_add_battered_prism(bm_deck, min(side * 3.52, side * 3.92), max(side * 3.52, side * 3.92), 13.80, 24.80, _y_center_face(13.80) - 0.24, _y_center_face(24.80) - 0.20, _y_center_face(24.80) + 0.08, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (side * 3.72, _y_center_face(19.2) - 0.26, 19.20), (0.14, 0.14, 10.6), bevel=0.0, mat_idx=2)

    # Central Sculpted 3D Monumental Jedi Order Emblem Medallion (X=0.0, Y=-39.4, Z=16.8, R=2.65m)
    _bm_add_jedi_order_medallion(bm_deck, 0.0, -39.26, 16.80, radius=2.65)
    bm_add_box(bm_deck, (0.0, _y_center_face(22.3) - 0.22, 22.35), (0.48, 0.36, 5.20), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (0.0, _y_center_face(22.3) - 0.36, 22.35), (0.20, 0.16, 4.95), bevel=0.0, mat_idx=18)

    # 4. Twin Monumental Battered Entrance Pylon Towers (X=±8.25, Z=0.0..27.6), Mid-Piers (X=±14.2) & Corner Buttresses (X=±19.6)
    for side in (-1.0, 1.0):
        px_e = side * 8.25
        _bm_add_battered_prism(bm_deck, px_e - 1.23, px_e + 1.23, 0.0, 12.40, -40.40, -40.06, Y_CENTER_BACK, bevel=0.07, mat_idx=1, taper_x_top=0.06)
        _bm_add_battered_prism(bm_deck, px_e - 1.17, px_e + 1.17, 12.40, 25.60, -40.06, -39.66, Y_CENTER_BACK, bevel=0.07, mat_idx=1, taper_x_top=0.14)
        _bm_add_battered_prism(bm_deck, px_e - 1.12, px_e + 1.12, 25.60, 27.20, -39.80, -39.42, Y_CENTER_BACK, bevel=0.05, mat_idx=2, taper_x_top=0.26)
        _bm_add_battered_prism(bm_deck, px_e - 0.86, px_e + 0.86, 27.20, 27.70, -39.46, -39.18, Y_CENTER_BACK, bevel=0.0, mat_idx=18, taper_x_top=0.28)
        bm_add_box(bm_deck, (px_e, -39.64, 0.36), (2.46, 1.72, 0.72), bevel=0.05, mat_idx=2)
        bm_add_box(bm_deck, (px_e, -39.62, 0.92), (2.38, 1.60, 0.42), bevel=0.0, mat_idx=3)
        bm_add_box(bm_deck, (px_e, -39.60, 1.26), (2.42, 1.62, 0.24), bevel=0.0, mat_idx=18)
        for fx_off in (-0.72, 0.72):
            _bm_add_battered_prism(bm_deck, px_e + fx_off - 0.16, px_e + fx_off + 0.16, 1.38, 25.40, -40.48, -39.74, -39.55, bevel=0.0, mat_idx=1)
            bm_add_box(bm_deck, (px_e + fx_off, -40.12, 13.40), (0.09, 0.10, 23.6), bevel=0.0, mat_idx=8)
        bm_add_box(bm_deck, (px_e, -39.96, 12.14), (2.68, 1.68, 0.44), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck, (px_e, -39.62, 25.48), (2.44, 1.48, 0.42), bevel=0.0, mat_idx=2)
        _bm_add_bronze_lantern_sconce(bm_deck, px_e, -40.32, 3.60, height=2.55, width=0.58, depth=0.28, mat_bronze=18, mat_trim=2, mat_steel=3, mat_glass=17)
        _bm_add_bronze_lantern_sconce(bm_deck, px_e, -39.86, 18.40, height=4.10, width=0.44, depth=0.22, mat_bronze=18, mat_trim=2, mat_steel=3, mat_glass=17)
        bm_add_box(bm_deck_col, (px_e, -39.57, 6.0), (2.42, 1.70, 12.0), bevel=0.0, mat_idx=0)

        # --- Monumental Tapered Mid-Piers (X=±14.20, Z=0.0..27.6) + firmly anchored side-portal sconce ---
        px_m = side * 14.20
        _bm_add_battered_prism(bm_deck, px_m - 0.62, px_m + 0.62, 0.0, 25.60, -40.12, -39.42, Y_CENTER_BACK, bevel=0.06, mat_idx=1, taper_x_top=0.14)
        _bm_add_battered_prism(bm_deck, px_m - 0.56, px_m + 0.56, 25.60, 27.55, -39.52, -39.20, Y_CENTER_BACK, bevel=0.0, mat_idx=2, taper_x_top=0.16)
        bm_add_box(bm_deck, (px_m, -39.50, 0.54), (1.46, 1.56, 1.08), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck, (px_m, -39.78, 12.14), (1.42, 1.24, 0.36), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (px_m, -39.44, 25.48), (1.28, 1.12, 0.36), bevel=0.0, mat_idx=2)
        _bm_add_bronze_lantern_sconce(bm_deck, px_m, -40.04, 2.55, height=1.24, width=0.38, depth=0.26, mat_bronze=18, mat_trim=2, mat_steel=3, mat_glass=17)
        bm_add_box(bm_deck_col, (px_m, -39.42, 5.0), (1.30, 1.44, 10.0), bevel=0.0, mat_idx=0)

        # --- Monumental Tapered Corner Buttresses (X=±19.60, Z=0.0..27.6, wrapping GrandHall_Walls X=±20.7 corners!) ---
        px_c = side * 19.60
        _bm_add_battered_prism(bm_deck, px_c - 1.32, px_c + 1.32, 0.0, 25.60, -40.26, -39.48, -37.56, bevel=0.08, mat_idx=1, taper_x_top=0.24)
        _bm_add_battered_prism(bm_deck, px_c - 1.18, px_c + 1.18, 25.60, 27.65, -39.62, -39.24, -37.56, bevel=0.0, mat_idx=2, taper_x_top=0.22)
        bm_add_box(bm_deck, (px_c, -39.42, 0.64), (2.86, 2.02, 1.28), bevel=0.05, mat_idx=2)
        bm_add_box(bm_deck, (px_c, -39.88, 12.14), (2.78, 1.72, 0.42), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (px_c, -39.52, 25.48), (2.48, 1.54, 0.42), bevel=0.0, mat_idx=2)
        _bm_add_bronze_lantern_sconce(bm_deck, px_c, -40.16, 3.45, height=1.68, width=0.46, depth=0.30, mat_bronze=18, mat_trim=2, mat_steel=3, mat_glass=17)
        bm_add_box(bm_deck_col, (px_c, -39.40, 5.0), (2.68, 1.88, 10.0), bevel=0.0, mat_idx=0)

    # 5. Upper Entablature Stringcourse (Z=25.4m) & Stepped Crown Cornice Gallery (Z=26.6..28.2) bridging seamlessly into Ziggurat!
    bm_add_box(bm_deck, (0.0, -39.22, 25.18), (42.4, 1.10, 0.24), bevel=0.0, mat_idx=8)
    bm_add_box(bm_deck, (0.0, -39.32, 25.48), (42.8, 1.24, 0.38), bevel=0.04, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -39.28, 25.74), (42.6, 1.16, 0.16), bevel=0.0, mat_idx=8)
    bm_add_box(bm_deck, (0.0, -38.80, 26.26), (42.2, 1.48, 0.92), bevel=0.0, mat_idx=1)
    for k_mer in range(-9, 10):
        mx_mer = k_mer * 2.15
        bm_add_box(bm_deck, (mx_mer, -39.38, 26.26), (0.86, 0.56, 0.88), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (mx_mer + 1.075, -39.26, 26.26), (0.58, 0.16, 0.62), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -38.45, 27.06), (45.2, 3.20, 0.64), bevel=0.07, mat_idx=1)
    bm_add_box(bm_deck, (0.0, -38.62, 27.48), (46.0, 3.36, 0.26), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -38.58, 26.70), (44.4, 2.95, 0.16), bevel=0.0, mat_idx=8)
    _bm_add_battered_prism(bm_deck, -24.10, 24.10, 27.52, 28.26, -39.24, -37.02, -35.80, bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (0.0, -38.12, 28.18), (48.5, 2.40, 0.18), bevel=0.0, mat_idx=2)

    # Stepped Monumental Ziggurat Shoulder Buttresses (X=±[20.6, 24.2], Z=19.2..28.2)
    for side in (-1.0, 1.0):
        sh0, sh1 = sorted((side * 20.60, side * 24.25))
        _bm_add_battered_prism(bm_deck, sh0, sh1, 19.20, 27.60, -38.68, -37.82, -35.80, bevel=0.06, mat_idx=1, taper_x_top=0.12)
        bm_add_box(bm_deck, (side * 22.45, -38.15, 23.60), (3.85, 1.45, 0.34), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (side * 22.45, -37.90, 27.55), (3.95, 1.75, 0.36), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (side * 22.45, -38.30, 21.80), (0.85, 0.10, 3.20), bevel=0.0, mat_idx=3)
        bm_add_box(bm_deck, (side * 22.45, -38.34, 21.80), (0.14, 0.12, 3.05), bevel=0.0, mat_idx=2)

    # 6. Subtle Localized Order 66 Blast Scorches on lower entrance pylon flanks & mid-piers (Z=1.4..6.5)
    scorch_specs = [
        (-8.20, -40.38, 1.72, 1.05, 1.02, 0.18),
        (8.30, -40.38, 1.82, 1.12, 0.96, -0.22),
        (-8.40, -40.28, 5.85, 1.10, 1.15, 0.30),
        (8.15, -40.28, 5.95, 1.05, 1.00, -0.15),
        (-14.20, -40.08, 3.15, 0.92, 1.05, 0.12),
        (14.20, -40.08, 2.40, 0.96, 0.95, -0.28),
    ]
    for sx_sc, sy_sc, sz_sc, sw_sc, sh_sc, rot_sc in scorch_specs:
        bm_add_cylinder(
            bm_deck, (sx_sc, sy_sc, sz_sc), 0.5 * sw_sc, 0.42 * sh_sc, 0.05,
            segments=24, mat_idx=9, rot_euler=(math.pi * 0.5, rot_sc, 0.0),
        )

    # Sleek low dark tactical cover curb/parapet along open drop-off edges (OPEN South stair & East/West Promenades!)
    for x0_c, x1_c in ((-32.0, -9.5), (9.5, 32.0)):
        bm_add_box(bm_deck, (0.5 * (x0_c + x1_c), -59.68, 0.42), (x1_c - x0_c, 0.58, 0.84), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (0.5 * (x0_c + x1_c), -59.68, 0.88), (x1_c - x0_c + 0.16, 0.68, 0.10), bevel=0.025, mat_idx=2)
        bm_add_box(bm_deck_col, (0.5 * (x0_c + x1_c), -59.68, 0.90), (x1_c - x0_c + 0.2, 0.80, 1.80), bevel=0.0, mat_idx=0)
    for side in (-1.0, 1.0):
        bm_add_box(bm_deck, (side * 31.68, -57.75, 0.42), (0.58, 4.5, 0.84), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (side * 31.68, -57.75, 0.88), (0.68, 4.7, 0.10), bevel=0.025, mat_idx=2)
        bm_add_box(bm_deck_col, (side * 31.68, -57.75, 0.90), (0.80, 4.7, 1.80), bevel=0.0, mat_idx=0)
        bm_add_box(bm_deck, (side * 18.5, -46.5, 0.50), (5.0, 0.50, 1.00), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (side * 18.5, -46.5, 1.04), (5.15, 0.60, 0.10), bevel=0.025, mat_idx=2)
        bm_add_box(bm_deck_col, (side * 18.5, -46.5, 0.58), (5.2, 0.62, 1.16), bevel=0.0, mat_idx=0)

    # -------------------------------------------------------------------------
    # A1b. UNIFIED MONUMENTAL FLANKING EXTERIOR WINGS (X=±[20.5, 56.4], Z=0.0..19.8)
    # Cleanly in front of SE Guardhouse & SW Shadow Gallery walls (Y=-37.54), with
    # continuous plinth, rhythmic battered buttresses + bronze lantern sconces (ZERO red dots!),
    # 3 bronze-trimmed entablature bands, recessed blind niches, slit clerestories, and
    # grand framed arched exterior portals at X=+41.5 & X=-50.0 (100% walkable & collider-clear!).
    # -------------------------------------------------------------------------
    def _y_wing_face(z: float) -> float:
        # Unified monolithic batter: -38.85 at Z=0.0 -> -37.75 at Z=18.80
        return -38.85 + (z / 18.80) * 1.10

    Y_WING_BACK_LOW = -37.54   # Kisses SE Guardhouse / SW Shadow Gallery exterior face cleanly
    Y_WING_BACK_HIGH = -35.80  # Deep solid masonry above Z=6.2 corridor roofs

    # Wing wall segments strictly leaving SE Guardhouse (X=[39.70, 43.30], Z=[0, 4.15]) &
    # SW Shadow Gallery (X=[-51.80, -48.20], Z=[0, 4.15]) 100% open & collider-clear!
    wing_wall_segs = [
        # (x0, x1, z_bot)
        (20.50, 39.70, 0.0),
        (39.70, 43.30, 4.15),   # SE Guardhouse header strictly above Z=4.15!
        (43.30, 56.40, 0.0),
        (-48.20, -20.50, 0.0),
        (-51.80, -48.20, 4.15), # SW Shadow Gallery header strictly above Z=4.15!
        (-56.40, -51.80, 0.0),
    ]
    for wx0, wx1, wz_lo in wing_wall_segs:
        if wz_lo < 6.2:
            _bm_add_battered_prism(bm_deck, wx0, wx1, wz_lo, 6.20, _y_wing_face(wz_lo), _y_wing_face(6.20), Y_WING_BACK_LOW, bevel=0.0, mat_idx=1)
        _bm_add_battered_prism(bm_deck, wx0, wx1, 6.20, 18.80, _y_wing_face(6.20), _y_wing_face(18.80), Y_WING_BACK_HIGH, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck_col, (0.5 * (wx0 + wx1), -38.15, 0.5 * (wz_lo + 18.80)), (wx1 - wx0, 1.30, 18.80 - wz_lo), bevel=0.0, mat_idx=0)
        if wz_lo < 0.1:
            _bm_add_battered_prism(bm_deck, wx0, wx1, 0.0, 1.20, _y_wing_face(0.0) - 0.30, _y_wing_face(1.20) - 0.22, _y_wing_face(1.20) + 0.08, bevel=0.0, mat_idx=1)
            bm_add_box(bm_deck, (0.5 * (wx0 + wx1), _y_wing_face(1.26) - 0.16, 1.26), ((wx1 - wx0) + 0.08, 0.44, 0.14), bevel=0.0, mat_idx=2)

    # 3 Continuous Horizontal Bronze-Trimmed Entablature Bands (Z=5.4m, Z=12.2m, Z=18.8..19.8m Parapet & Coping!)
    for side in (-1.0, 1.0):
        ex0, ex1 = sorted((side * 20.50, side * 56.55))
        exc = 0.5 * (ex0 + ex1)
        exw = ex1 - ex0
        y54 = _y_wing_face(5.40)
        bm_add_box(bm_deck, (exc, y54 - 0.16, 5.38), (exw, 0.56, 0.36), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (exc, y54 - 0.22, 5.62), (exw + 0.14, 0.66, 0.14), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (exc, y54 - 0.12, 5.14), (exw - 0.06, 0.46, 0.12), bevel=0.0, mat_idx=8)
        y122 = _y_wing_face(12.20)
        bm_add_box(bm_deck, (exc, y122 - 0.20, 12.16), (exw, 0.68, 0.42), bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (exc, y122 - 0.26, 12.46), (exw + 0.16, 0.78, 0.18), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (exc, y122 - 0.16, 11.88), (exw - 0.06, 0.56, 0.14), bevel=0.0, mat_idx=8)
        y188 = _y_wing_face(18.80)
        bm_add_box(bm_deck, (exc, y188 + 0.72, 19.04), (exw + 0.20, 2.52, 0.52), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (exc, y188 - 0.46, 18.76), (exw + 0.06, 0.38, 0.16), bevel=0.0, mat_idx=8)
        bm_add_box(bm_deck, (exc, y188 - 0.40, 19.48), (exw + 0.16, 0.72, 0.40), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (exc, y188 - 0.44, 19.78), (exw + 0.30, 0.88, 0.20), bevel=0.0, mat_idx=2)

    # Rhythmic Battered Buttress Piers + Sculpted Bronze-Caged Lantern Sconces (straddling both wing portals cleanly!)
    east_piers = [24.6, 29.8, 34.4, 38.9, 44.1, 49.8, 55.6]
    west_piers = [-24.6, -29.8, -35.6, -41.5, -47.4, -52.6, -55.8]
    for bx_p in east_piers + west_piers:
        _bm_add_battered_prism(bm_deck, bx_p - 0.62, bx_p + 0.62, 0.0, 18.80, -39.66, -38.30, Y_WING_BACK_LOW, bevel=0.06, mat_idx=1, taper_x_top=0.14)
        bm_add_box(bm_deck, (bx_p, -39.04, 0.52), (1.44, 1.56, 1.04), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck, (bx_p, -39.06, 1.18), (1.36, 1.48, 0.28), bevel=0.0, mat_idx=3)
        bm_add_box(bm_deck, (bx_p, -39.18, 5.42), (1.38, 1.18, 0.34), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (bx_p, -38.74, 12.22), (1.30, 1.06, 0.36), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (bx_p, -38.32, 19.35), (1.24, 1.16, 0.96), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (bx_p, -38.34, 19.92), (1.34, 1.26, 0.22), bevel=0.0, mat_idx=2)
        y_pier_sconce = -39.66 + (3.35 / 18.80) * 1.36
        _bm_add_bronze_lantern_sconce(bm_deck, bx_p, y_pier_sconce, 3.35, height=1.38, width=0.40, depth=0.28, mat_bronze=18, mat_trim=2, mat_steel=3, mat_glass=17)
        bm_add_box(bm_deck_col, (bx_p, -38.92, 4.50), (1.28, 1.50, 9.00), bevel=0.0, mat_idx=0)

    # Articulated Recessed Blind Niches & Double-Tier Slit Clerestory Windows between every wing pier pair
    east_bays = [
        (20.9, 24.0, True),
        (25.2, 29.2, True),
        (30.4, 33.8, True),
        (35.0, 38.3, True),
        (39.5, 43.5, False),  # SE Guardhouse portal bay -> upper clerestory ONLY!
        (44.7, 49.2, True),
        (50.4, 55.0, True),
    ]
    west_bays = [
        (-24.0, -20.9, True),
        (-29.2, -25.2, True),
        (-35.0, -30.4, True),
        (-40.9, -36.2, True),
        (-46.8, -42.1, True),
        (-52.0, -48.0, False),  # SW Shadow Gallery portal bay -> upper clerestory ONLY!
        (-55.2, -53.2, True),
    ]
    for bx0, bx1, has_low in east_bays + west_bays:
        _bm_add_wing_bay_articulation(bm_deck, bx0, bx1, _y_wing_face, has_lower_niche=has_low)

    # Grand Framed Arched Exterior Portico Surrounds around SE Guardhouse (X=+41.5) & SW Shadow Gallery (X=-50.0)
    _bm_add_wing_exterior_portico(bm_deck, bm_deck_col, 41.50, _y_wing_face, y_inner_face=Y_WING_BACK_LOW, width=3.60, height=4.15)
    _bm_add_wing_exterior_portico(bm_deck, bm_deck_col, -50.00, _y_wing_face, y_inner_face=Y_WING_BACK_LOW, width=3.60, height=4.15)

    # -------------------------------------------------------------------------
    # A1c. EAST & WEST FLANK BASTION EXTENSIONS + SOUTH HANGAR EXTERIOR FACADE
    # Seals the raw grey East Training / Hangar exterior & matching West flank
    # seamlessly in monumental Episode III battered dark-ashlar architecture
    # (100% outside all playable interiors, SE Corridor, LAAT Pad & Hangar East aperture!).
    # -------------------------------------------------------------------------
    # 1. East & West Flank Bastion Extensions (X = ±[56.20, 78.60], Y = _y_wing_face(z), Z = 0.0..19.8)
    for side in (-1.0, 1.0):
        fx0, fx1 = sorted((side * 56.20, side * 78.60))
        fxc = 0.5 * (fx0 + fx1)
        fxw = fx1 - fx0
        _bm_add_battered_prism(bm_deck, fx0, fx1, 0.0, 18.80, _y_wing_face(0.0), _y_wing_face(18.80), -35.80, bevel=0.0, mat_idx=1)
        _bm_add_battered_prism(bm_deck, fx0, fx1, -5.50, 0.0, -39.12, _y_wing_face(0.0), -35.80, bevel=0.0, mat_idx=1)
        _bm_add_battered_prism(bm_deck, fx0, fx1, 0.0, 1.20, _y_wing_face(0.0) - 0.30, _y_wing_face(1.20) - 0.22, _y_wing_face(1.20) + 0.08, bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (fxc, _y_wing_face(1.26) - 0.16, 1.26), (fxw + 0.08, 0.44, 0.14), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck_col, (fxc, -37.50, 9.40), (fxw, 2.20, 18.80), bevel=0.0, mat_idx=0)
        # 3 Continuous Horizontal Bronze-Trimmed Entablature Bands (matching A1b seamlessly!)
        y54 = _y_wing_face(5.40)
        bm_add_box(bm_deck, (fxc, y54 - 0.16, 5.38), (fxw, 0.56, 0.36), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (fxc, y54 - 0.22, 5.62), (fxw + 0.14, 0.66, 0.14), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (fxc, y54 - 0.12, 5.14), (fxw - 0.06, 0.46, 0.12), bevel=0.0, mat_idx=8)
        y122 = _y_wing_face(12.20)
        bm_add_box(bm_deck, (fxc, y122 - 0.20, 12.16), (fxw, 0.68, 0.42), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (fxc, y122 - 0.26, 12.46), (fxw + 0.16, 0.78, 0.18), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (fxc, y122 - 0.16, 11.88), (fxw - 0.06, 0.56, 0.14), bevel=0.0, mat_idx=8)
        y188 = _y_wing_face(18.80)
        bm_add_box(bm_deck, (fxc, y188 + 0.72, 19.04), (fxw + 0.20, 2.52, 0.52), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (fxc, y188 - 0.46, 18.76), (fxw + 0.06, 0.38, 0.16), bevel=0.0, mat_idx=8)
        bm_add_box(bm_deck, (fxc, y188 - 0.40, 19.48), (fxw + 0.16, 0.72, 0.40), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (fxc, y188 - 0.44, 19.78), (fxw + 0.30, 0.88, 0.20), bevel=0.0, mat_idx=2)
        # Rhythmic Battered Buttress Piers + Clean Architectural Lantern Sconces along Extension
        for px_abs in (61.4, 67.2, 73.0, 78.2):
            bx_p = side * px_abs
            _bm_add_battered_prism(bm_deck, bx_p - 0.62, bx_p + 0.62, 0.0, 18.80, -39.66, -38.30, -35.80, bevel=0.0, mat_idx=1, taper_x_top=0.14)
            bm_add_box(bm_deck, (bx_p, -39.04, 0.52), (1.44, 1.56, 1.04), bevel=0.0, mat_idx=2)
            bm_add_box(bm_deck, (bx_p, -39.06, 1.18), (1.36, 1.48, 0.28), bevel=0.0, mat_idx=3)
            bm_add_box(bm_deck, (bx_p, -39.18, 5.42), (1.38, 1.18, 0.34), bevel=0.0, mat_idx=2)
            bm_add_box(bm_deck, (bx_p, -38.74, 12.22), (1.30, 1.06, 0.36), bevel=0.0, mat_idx=2)
            bm_add_box(bm_deck, (bx_p, -38.32, 19.35), (1.24, 1.16, 0.96), bevel=0.0, mat_idx=1)
            bm_add_box(bm_deck, (bx_p, -38.34, 19.92), (1.34, 1.26, 0.22), bevel=0.0, mat_idx=2)
            y_pier_sconce = -39.66 + (3.35 / 18.80) * 1.36
            bm_add_box(bm_deck, (bx_p, y_pier_sconce - 0.14, 3.35), (0.40, 0.26, 1.38), bevel=0.0, mat_idx=18)
            bm_add_box(bm_deck, (bx_p, y_pier_sconce - 0.22, 3.35), (0.20, 0.14, 1.04), bevel=0.0, mat_idx=17)
        # Articulated Recessed Blind Niches & Double-Tier Amber Slit Clerestories
        for a0, a1 in ((56.4, 60.8), (62.0, 66.6), (67.8, 72.4), (73.6, 77.6)):
            bx0_e, bx1_e = sorted((side * a0, side * a1))
            _bm_add_wing_bay_articulation(bm_deck, bx0_e, bx1_e, _y_wing_face, has_lower_niche=True)

        # Watertight Wing Bastion Roof Cap (X = ±[20.75, 78.60], Y = [-37.75, -18.00], Z = 18.70..19.25)
        # Seals over SE Guardhouse / SE Corridor / SW Shadow Gallery & hides naked Dojo/WestSanctum South walls!
        rc0, rc1 = sorted((side * 20.75, side * 78.60))
        rcx = 0.5 * (rc0 + rc1)
        rcw = rc1 - rc0
        bm_add_box(bm_deck, (rcx, -27.85, 18.96), (rcw, 19.85, 0.54), bevel=0.0, mat_idx=1)
        # Stepped North parapet curtain landing solidly onto Dojo / Archives / MapRoom / WestSanctum roofs
        z_curt_bot = 13.75 if side > 0 else 12.10
        bm_add_box(bm_deck, (rcx, -18.30, 0.5 * (z_curt_bot + 19.25)), (rcw, 0.65, 19.25 - z_curt_bot), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (rcx, -18.18, 19.48), (rcw + 0.16, 0.72, 0.42), bevel=0.0, mat_idx=2)
        # Dark weathered Temple roof armor over Archives/Dojo (East) & MapRoom/WestSanctum (West)
        ra0, ra1 = sorted((side * 24.10, side * 77.95))
        z_arm = 14.85 if side > 0 else 12.85
        bm_add_box(bm_deck, (0.5 * (ra0 + ra1), 0.0, z_arm), (ra1 - ra0, 36.2, 0.48), bevel=0.0, mat_idx=1)
        for ry_arm in (-12.0, 0.0, 12.0):
            bm_add_box(bm_deck, (0.5 * (ra0 + ra1), ry_arm, z_arm + 0.34), (ra1 - ra0 - 0.6, 0.55, 0.24), bevel=0.0, mat_idx=2)

    # 2. East Return Bastion Wall (X = 77.0..79.5, Y = [-38.8, -27.2], Z = -5.5..19.8)
    # Cleanly turns North toward the Hangar South Facade with ZERO clipping into SE Corridor (X<=78.04, Y in [-28,-21])!
    _bm_add_battered_prism_x(bm_deck, -38.80, -29.35, -5.50, 18.80, 76.80, 79.35, 76.80, 78.60, mat_idx=1)
    _bm_add_battered_prism_x(bm_deck, -29.45, -27.40, -5.50, 6.60, 78.80, 79.55, 78.80, 79.25, mat_idx=1)
    _bm_add_battered_prism_x(bm_deck, -29.45, -27.20, 6.60, 18.80, 76.80, 79.25, 76.80, 78.60, mat_idx=1)
    # East Return Wall bronze entablature bands, battered piers & vertical amber lancet slits
    bm_add_box(bm_deck, (79.32, -33.10, 0.65), (0.55, 11.4, 1.30), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (79.18, -33.10, 5.45), (0.68, 11.4, 0.42), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (78.95, -33.10, 12.22), (0.76, 11.4, 0.46), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (78.72, -33.10, 19.35), (0.96, 11.8, 0.96), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (78.76, -33.10, 19.84), (1.12, 12.0, 0.22), bevel=0.0, mat_idx=2)
    for py_er in (-38.2, -33.0, -28.2):
        _bm_add_battered_prism_x(bm_deck, py_er - 0.64, py_er + 0.64, 0.0, 18.80, 78.40, 80.10, 78.20, 79.15, mat_idx=1)
        bm_add_box(bm_deck, (79.55, py_er, 5.45), (1.05, 1.44, 0.36), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (79.25, py_er, 12.22), (1.00, 1.36, 0.38), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (78.90, py_er, 19.45), (1.10, 1.34, 0.96), bevel=0.0, mat_idx=1)
    for sy_er in (-35.6, -30.6):
        for z_lo_e, z_hi_e in ((6.30, 11.70), (12.75, 16.25)):
            xm_e = 79.35 - (0.5 * (z_lo_e + z_hi_e) / 18.80) * 0.75
            bm_add_box(bm_deck, (xm_e + 0.04, sy_er, 0.5 * (z_lo_e + z_hi_e)), (0.16, 1.04, z_hi_e - z_lo_e), bevel=0.0, mat_idx=3)
            bm_add_box(bm_deck, (xm_e + 0.10, sy_er, 0.5 * (z_lo_e + z_hi_e)), (0.10, 0.44, (z_hi_e - z_lo_e) - 0.16), bevel=0.0, mat_idx=17)

    # Matching West Return Bastion Wall (X = -79.6..-78.72, Y = [-38.8, -18.0], Z = -5.5..19.8, outside WestSanctum!)
    _bm_add_battered_prism_x(bm_deck, -38.80, -18.00, -5.50, 18.80, -79.55, -78.72, -78.80, -78.00, mat_idx=1)
    bm_add_box(bm_deck, (-79.35, -28.40, 5.45), (0.68, 20.8, 0.42), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (-79.10, -28.40, 12.22), (0.76, 20.8, 0.46), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (-78.85, -28.40, 19.35), (0.96, 21.0, 0.96), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (-78.90, -28.40, 19.84), (1.12, 21.2, 0.22), bevel=0.0, mat_idx=2)
    for py_wr in (-38.2, -31.6, -25.0, -18.6):
        _bm_add_battered_prism_x(bm_deck, py_wr - 0.64, py_wr + 0.64, 0.0, 18.80, -80.25, -78.72, -79.30, -78.40, mat_idx=1)

    # 3. South Hangar Exterior Facade Cladding (X = [78.60, 126.40], Y = -29.10 -> -27.95, Z = 0.0..19.6)
    # Cleanly envelops Hangar's plain South wall & 5.5-deg buttresses with ZERO Z-fighting; leaves X > 126.4 open!
    def _y_hangar_s(z: float) -> float:
        return -29.10 + (z / 18.80) * 1.15

    _bm_add_battered_prism(bm_deck, 78.60, 126.40, 0.0, 18.80, _y_hangar_s(0.0), _y_hangar_s(18.80), -27.45, bevel=0.0, mat_idx=1)
    _bm_add_battered_prism(bm_deck, 78.60, 126.40, -5.50, 0.0, -29.40, _y_hangar_s(0.0), -27.45, bevel=0.0, mat_idx=1)
    _bm_add_battered_prism(bm_deck, 78.60, 126.40, 0.0, 1.20, _y_hangar_s(0.0) - 0.28, _y_hangar_s(1.20) - 0.20, _y_hangar_s(1.20) + 0.08, bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (102.50, _y_hangar_s(1.26) - 0.14, 1.26), (47.90, 0.44, 0.14), bevel=0.0, mat_idx=2)
    # 3 Horizontal Bronze Entablature Bands & Parapet along Hangar South Facade (Z=5.4, 12.2, 18.8..19.6)
    yh54 = _y_hangar_s(5.40)
    bm_add_box(bm_deck, (102.50, yh54 - 0.16, 5.38), (47.90, 0.58, 0.36), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (102.50, yh54 - 0.22, 5.62), (48.05, 0.68, 0.14), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (102.50, yh54 - 0.12, 5.14), (47.80, 0.48, 0.12), bevel=0.0, mat_idx=8)
    yh122 = _y_hangar_s(12.20)
    bm_add_box(bm_deck, (102.50, yh122 - 0.20, 12.16), (47.90, 0.70, 0.42), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (102.50, yh122 - 0.26, 12.46), (48.05, 0.80, 0.18), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (102.50, yh122 - 0.16, 11.88), (47.80, 0.58, 0.14), bevel=0.0, mat_idx=8)
    yh188 = _y_hangar_s(18.80)
    bm_add_box(bm_deck, (102.50, yh188 + 0.60, 19.00), (48.00, 2.20, 0.50), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (102.50, yh188 - 0.42, 19.44), (48.00, 0.72, 0.38), bevel=0.0, mat_idx=1)
    bm_add_box(bm_deck, (102.50, yh188 - 0.46, 19.72), (48.16, 0.88, 0.20), bevel=0.0, mat_idx=2)
    # Seamless upper parapet deck joining Hangar South Parapet (Y=-27.9) flush to Hangar Roof Ridge (Y=-14.5, Z=19.25)
    bm_add_box(bm_deck, (102.50, -21.20, 19.04), (47.80, 13.50, 0.42), bevel=0.0, mat_idx=1)
    # 7 Monumental Battered Hangar South Buttress Piers (cleanly enveloping Hangar's 5.5-deg buttresses at X=82..122!)
    for hx_p in (82.0, 90.0, 98.0, 106.0, 114.0, 122.0, 125.6):
        _bm_add_battered_prism(bm_deck, hx_p - 0.74, hx_p + 0.74, 0.0, 18.80, -29.98, -28.56, -27.45, bevel=0.0, mat_idx=1, taper_x_top=0.14)
        bm_add_box(bm_deck, (hx_p, -29.32, 0.52), (1.68, 1.62, 1.04), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (hx_p, -29.46, 5.42), (1.62, 1.24, 0.34), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (hx_p, -29.00, 12.22), (1.54, 1.12, 0.36), bevel=0.0, mat_idx=2)
        bm_add_box(bm_deck, (hx_p, -28.58, 19.32), (1.46, 1.18, 0.92), bevel=0.0, mat_idx=1)
        bm_add_box(bm_deck, (hx_p, -28.60, 19.86), (1.56, 1.28, 0.22), bevel=0.0, mat_idx=2)
        y_hs = -29.98 + (3.35 / 18.80) * 1.42
        bm_add_box(bm_deck, (hx_p, y_hs - 0.14, 3.35), (0.40, 0.26, 1.38), bevel=0.0, mat_idx=18)
        bm_add_box(bm_deck, (hx_p, y_hs - 0.22, 3.35), (0.20, 0.14, 1.04), bevel=0.0, mat_idx=17)
    # 6 Articulated Hangar South Gallery Bays with Recessed Blind Arches & Vertical Amber Slits
    for hb0, hb1 in ((82.8, 89.2), (90.8, 97.2), (98.8, 105.2), (106.8, 113.2), (114.8, 121.2), (122.8, 124.8)):
        _bm_add_wing_bay_articulation(bm_deck, hb0, hb1, _y_hangar_s, has_lower_niche=True)

    # -------------------------------------------------------------------------
    # A2. Episode III Monumental Processional Causeway (X=[-14,14], Y=[-94,-60], Z=-2.40..0.00)
    # -------------------------------------------------------------------------
    bm_add_stair_flight(
        bm_st_vis, bm_st_col,
        (0.0, -68.0, -2.40), (0.0, -60.0, 0.00),
        width=18.0, step_count=12, mat_tread=0, mat_trim=2,
        add_balustrades=True, balustrade_height=0.90, balustrade_thick=0.44,
    )
    for side in (-1.0, 1.0):
        bm_add_box(bm_deck, (side * 11.6, -64.0, -1.20), (4.8, 8.2, 2.40), bevel=0.06, mat_idx=1)
        bm_add_box(bm_deck, (side * 11.6, -64.0, 0.04), (5.0, 8.4, 0.12), bevel=0.03, mat_idx=2)
        bm_add_box(bm_deck_col, (side * 11.6, -64.0, -1.20), (4.8, 8.2, 2.40), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (0.0, -81.0, -2.95), (28.4, 26.4, 1.10), bevel=0.08, mat_idx=0)
    bm_add_box(bm_deck, (0.0, -81.0, -6.20), (25.6, 23.6, 5.40), bevel=0.20, mat_idx=1)
    bm_add_box(bm_deck_col, (0.0, -81.0, -2.95), (28.4, 26.4, 1.10), bevel=0.0, mat_idx=0)
    for px_v in (-10.5, 10.5):
        for py_v in (-72.0, -90.0):
            bm_add_box(bm_deck, (px_v, py_v, -18.0), (2.8, 2.8, 28.0), bevel=0.14, mat_idx=1)
            bm_add_box(bm_deck, (px_v, py_v, -4.6), (3.4, 3.4, 1.2), bevel=0.08, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -80.5, -2.39), (5.4, 24.0, 0.025), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (0.0, -80.5, -2.382), (4.6, 23.2, 0.025), bevel=0.0, mat_idx=8)
    for side in (-1.0, 1.0):
        for cy_cw in (-78.5, -87.0):
            bm_add_box(bm_deck, (side * 5.6, cy_cw, -1.90), (3.6, 0.52, 1.00), bevel=0.05, mat_idx=1)
            bm_add_box(bm_deck, (side * 5.6, cy_cw, -1.36), (3.76, 0.62, 0.10), bevel=0.02, mat_idx=2)
            bm_add_box(bm_deck_col, (side * 5.6, cy_cw, -1.82), (3.8, 0.64, 1.16), bevel=0.0, mat_idx=0)
    for side in (-1.0, 1.0):
        for sy_st in (-74.0, -82.0, -90.0):
            bm_add_sculpted_jedi_statue(bm_deck, bm_deck_col, (side * 11.4, sy_st, -2.40), -side * math.pi * 0.5, mat_plinth=8, mat_bronze=18, mat_trim=2, scale=1.32)
    bm_add_box(bm_deck, (0.0, -93.68, -1.98), (28.0, 0.58, 0.84), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (0.0, -93.68, -1.52), (28.2, 0.68, 0.10), bevel=0.025, mat_idx=2)
    bm_add_box(bm_deck_col, (0.0, -93.68, -1.50), (28.4, 0.80, 1.80), bevel=0.0, mat_idx=0)
    for side in (-1.0, 1.0):
        for y0_p, y1_p in ((-93.8, -76.0), (-70.0, -67.8)):
            bm_add_box(bm_deck, (side * 13.68, 0.5 * (y0_p + y1_p), -1.98), (0.58, y1_p - y0_p, 0.84), bevel=0.05, mat_idx=1)
            bm_add_box(bm_deck, (side * 13.68, 0.5 * (y0_p + y1_p), -1.52), (0.68, y1_p - y0_p + 0.12, 0.10), bevel=0.025, mat_idx=2)
            bm_add_box(bm_deck_col, (side * 13.68, 0.5 * (y0_p + y1_p), -1.50), (0.80, y1_p - y0_p + 0.16, 1.80), bevel=0.0, mat_idx=0)

    # -------------------------------------------------------------------------
    # A3. East Promenade, Stepped Sky-Bridge & Cantilevered Circular LAAT Landing Pad (+6 X, -10 Y)
    # -------------------------------------------------------------------------
    bm_add_box(bm_deck, (44.0, -46.6, -0.55), (24.4, 19.2, 1.10), bevel=0.08, mat_idx=0)
    bm_add_box(bm_deck, (44.0, -46.6, -3.50), (22.0, 17.0, 4.80), bevel=0.22, mat_idx=1)
    bm_add_box(bm_deck_col, (44.0, -46.6, -0.55), (24.4, 19.2, 1.10), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (39.6, -55.68, 0.42), (15.2, 0.58, 0.84), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (39.6, -55.68, 0.88), (15.4, 0.68, 0.10), bevel=0.025, mat_idx=2)
    bm_add_box(bm_deck_col, (39.6, -55.68, 0.90), (15.4, 0.80, 1.80), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (55.68, -42.1, 0.42), (0.58, 9.8, 0.84), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (55.68, -42.1, 0.88), (0.68, 10.0, 0.10), bevel=0.025, mat_idx=2)
    bm_add_box(bm_deck_col, (55.68, -42.1, 0.90), (0.80, 10.0, 1.80), bevel=0.0, mat_idx=0)
    PX, PY, PR = 60.0, -60.0, 13.0
    bm_add_cylinder(bm_deck, (PX, PY, -0.55), PR, PR, 1.10, segments=36, mat_idx=0)
    bm_add_cylinder(bm_deck, (PX, PY, -12.55), 3.4, 11.4, 22.9, segments=36, mat_idx=1)
    bm_add_cylinder(bm_deck_col, (PX, PY, -0.55), PR, PR, 1.10, segments=24, mat_idx=0)
    bm_add_cylinder(bm_deck, (PX, PY, 0.012), 9.8, 9.8, 0.020, segments=36, mat_idx=2)
    bm_add_cylinder(bm_deck, (PX, PY, 0.016), 9.2, 9.2, 0.020, segments=36, mat_idx=0)
    bm_add_cylinder(bm_deck, (PX, PY, 0.020), 6.2, 6.2, 0.020, segments=36, mat_idx=2)
    bm_add_cylinder(bm_deck, (PX, PY, 0.024), 5.7, 5.7, 0.020, segments=36, mat_idx=0)
    bm_add_box(bm_deck, (PX, PY, 0.018), (18.4, 0.36, 0.020), bevel=0.0, mat_idx=2)
    bm_add_box(bm_deck, (PX, PY, 0.018), (0.36, 18.4, 0.020), bevel=0.0, mat_idx=2)
    bm_add_cylinder(bm_deck, (PX - 1.5, PY + 1.2, 0.028), 3.0, 2.4, 0.012, segments=24, mat_idx=9)
    for k_b in range(8):
        ang_b = k_b * (math.pi * 0.25)
        bx_p = PX + math.cos(ang_b) * 11.4
        by_p = PY + math.sin(ang_b) * 11.4
        bm_add_cylinder(bm_deck, (bx_p, by_p, 0.06), 0.32, 0.26, 0.12, segments=24, mat_idx=3)
        bm_add_cylinder(bm_deck, (bx_p, by_p, 0.12), 0.18, 0.18, 0.06, segments=24, mat_idx=17)
    for sx_c, sy_c, cyaw in ((55.5, -52.5, 0.4), (65.5, -65.0, -0.5)):
        bm_add_box(bm_deck, (sx_c, sy_c, 0.52), (3.4, 0.58, 1.04), bevel=0.05, mat_idx=1, rot_euler=(0.0, 0.0, cyaw))
        bm_add_box(bm_deck, (sx_c, sy_c, 1.06), (3.55, 0.68, 0.09), bevel=0.02, mat_idx=2, rot_euler=(0.0, 0.0, cyaw))
        bm_add_box(bm_deck_col, (sx_c, sy_c, 0.58), (3.6, 0.66, 1.16), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, cyaw))
    n_arc = 14
    for a_i in range(n_arc):
        a0 = math.radians(-90.0 + (200.0 * a_i / n_arc))
        a1 = math.radians(-90.0 + (200.0 * (a_i + 1) / n_arc))
        am = 0.5 * (a0 + a1)
        seg_len = 2.0 * (PR - 0.32) * math.sin(0.5 * (a1 - a0)) + 0.12
        cx_a = PX + math.cos(am) * (PR - 0.32)
        cy_a = PY + math.sin(am) * (PR - 0.32)
        bm_add_box(bm_deck, (cx_a, cy_a, 0.42), (0.58, seg_len, 0.84), bevel=0.04, mat_idx=1, rot_euler=(0.0, 0.0, am))
        bm_add_box(bm_deck, (cx_a, cy_a, 0.88), (0.68, seg_len + 0.06, 0.10), bevel=0.02, mat_idx=2, rot_euler=(0.0, 0.0, am))
        bm_add_box(bm_deck_col, (cx_a, cy_a, 0.90), (0.80, seg_len + 0.12, 1.80), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, am))
    bm_add_box(bm_deck, (53.5, -57.5, -0.55), (12.8, 5.4, 1.10), bevel=0.06, mat_idx=0)
    bm_add_box(bm_deck_col, (53.5, -57.5, -0.55), (12.8, 5.4, 1.10), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (53.6, -71.5, -0.55), (9.8, 9.2, 1.10), bevel=0.06, mat_idx=0)
    bm_add_box(bm_deck_col, (53.6, -71.5, -0.55), (9.8, 9.2, 1.10), bevel=0.0, mat_idx=0)
    # East Stepped Sky-Bridge extended 6m to span X=[14,40], Y=-73.0
    bm_add_box(bm_deck, (27.0, -73.0, -2.95), (26.4, 5.8, 1.10), bevel=0.06, mat_idx=0)
    bm_add_box(bm_deck_col, (27.0, -73.0, -2.95), (26.4, 5.8, 1.10), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (27.0, -73.0, -16.0), (2.4, 3.6, 25.0), bevel=0.10, mat_idx=1)
    for sb_y in (-1.0, 1.0):
        bm_add_box(bm_deck, (27.0, -73.0 + sb_y * 2.65, -1.98), (26.2, 0.50, 0.84), bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (27.0, -73.0 + sb_y * 2.65, -1.52), (26.4, 0.60, 0.10), bevel=0.02, mat_idx=2)
        bm_add_box(bm_deck_col, (27.0, -73.0 + sb_y * 2.65, -1.50), (26.4, 0.70, 1.80), bevel=0.0, mat_idx=0)
    bm_add_stair_flight(
        bm_st_vis, bm_st_col,
        (40.0, -73.0, -2.40), (49.0, -73.0, 0.00),
        width=5.2, step_count=12, mat_tread=0, mat_trim=2,
        add_balustrades=True, balustrade_height=0.88, balustrade_thick=0.34,
    )

    # -------------------------------------------------------------------------
    # A4. West Promenade, Stepped Sky-Bridge & Jedi Memorial Courtyard (-6 X, -10 Y)
    # -------------------------------------------------------------------------
    bm_add_box(bm_deck, (-44.0, -46.6, -0.55), (24.4, 19.2, 1.10), bevel=0.08, mat_idx=0)
    bm_add_box(bm_deck, (-44.0, -46.6, -3.50), (22.0, 17.0, 4.80), bevel=0.22, mat_idx=1)
    bm_add_box(bm_deck_col, (-44.0, -46.6, -0.55), (24.4, 19.2, 1.10), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (-40.0, -55.68, 0.42), (16.0, 0.58, 0.84), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (-40.0, -55.68, 0.88), (16.2, 0.68, 0.10), bevel=0.025, mat_idx=2)
    bm_add_box(bm_deck_col, (-40.0, -55.68, 0.90), (16.2, 0.80, 1.80), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (-55.68, -41.6, 0.42), (0.58, 8.8, 0.84), bevel=0.05, mat_idx=1)
    bm_add_box(bm_deck, (-55.68, -41.6, 0.88), (0.68, 9.0, 0.10), bevel=0.025, mat_idx=2)
    bm_add_box(bm_deck_col, (-55.68, -41.6, 0.90), (0.80, 9.0, 1.80), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (-60.0, -59.0, -0.55), (24.4, 26.4, 1.10), bevel=0.08, mat_idx=0)
    bm_add_box(bm_deck, (-60.0, -59.0, -3.50), (22.0, 24.0, 4.80), bevel=0.22, mat_idx=1)
    bm_add_box(bm_deck_col, (-60.0, -59.0, -0.55), (24.4, 26.4, 1.10), bevel=0.0, mat_idx=0)
    for px_w in (-68.0, -52.0):
        bm_add_box(bm_deck, (px_w, -68.0, -18.0), (2.8, 2.8, 28.0), bevel=0.14, mat_idx=1)
    # Triple-A West Memorial Courtyard Reflection Fountain (-60.0, -59.0) with chamfered stepped stone & bronze curbing,
    # underwater warm amber & aqua uplight strips, twin flanking bronze lotus cascades, and animated 3D water jets!
    _bm_add_terrace_memorial_fountain(
        bm_deck,
        bm_deck_col,
        bm_terrace_water,
        center_xy=(-60.0, -59.0),
        mat_stone=1,
        mat_marble=8,
        mat_slate=0,
        mat_trim=2,
        mat_bronze=18,
        mat_amber=17,
        mat_aqua=20,
    )
    bm_add_sculpted_jedi_statue(bm_deck, bm_deck_col, (-60.0, -59.0, 0.42), -math.pi * 0.5, mat_plinth=8, mat_bronze=18, mat_trim=2, scale=1.50)
    for cx_m, cy_m, sx_m, sy_m in (
        (-71.68, -59.0, 0.58, 26.2),
        (-64.0, -46.32, 16.0, 0.58),
        (-64.3, -71.68, 15.4, 0.58),
        (-48.32, -62.9, 0.58, 13.8),  # Stops cleanly at Y=-69.8, 100% clear of West Sky-Bridge stair (Y=[-75.6,-70.4])!
    ):
        bm_add_box(bm_deck, (cx_m, cy_m, 0.42), (sx_m, sy_m, 0.84), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (cx_m, cy_m, 0.88), (sx_m + 0.10, sy_m + 0.10, 0.10), bevel=0.025, mat_idx=2)
        bm_add_box(bm_deck_col, (cx_m, cy_m, 0.90), (sx_m + 0.22, sy_m + 0.22, 1.80), bevel=0.0, mat_idx=0)
    for py_col in (-50.0, -59.0, -68.0):
        bm_add_box(bm_deck, (-70.6, py_col, 2.30), (0.86, 0.86, 4.60), bevel=0.05, mat_idx=1)
        bm_add_box(bm_deck, (-70.6, py_col, 0.22), (1.12, 1.12, 0.44), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck, (-70.6, py_col, 4.55), (1.10, 1.10, 0.34), bevel=0.04, mat_idx=2)
        bm_add_box(bm_deck_col, (-70.6, py_col, 2.30), (0.96, 0.96, 4.60), bevel=0.0, mat_idx=0)
    for ay_col in (-54.5, -63.5):
        bm_add_arch_rib(bm_deck, (-70.6, ay_col, 4.55), 8.2, 2.0, 0.82, 0.46, axis="Y", segments=24, mat_idx=2)
    bm_add_box(bm_deck, (-52.65, -73.0, -0.55), (7.8, 6.2, 1.10), bevel=0.06, mat_idx=0)
    bm_add_box(bm_deck_col, (-52.65, -73.0, -0.55), (7.8, 6.2, 1.10), bevel=0.0, mat_idx=0)
    # West Sky-Bridge extended 6m to span X=[-40, -14], Y=-73.0
    bm_add_box(bm_deck, (-27.0, -73.0, -2.95), (26.4, 5.8, 1.10), bevel=0.06, mat_idx=0)
    bm_add_box(bm_deck_col, (-27.0, -73.0, -2.95), (26.4, 5.8, 1.10), bevel=0.0, mat_idx=0)
    bm_add_box(bm_deck, (-27.0, -73.0, -16.0), (2.4, 3.6, 25.0), bevel=0.10, mat_idx=1)
    for sb_y in (-1.0, 1.0):
        bm_add_box(bm_deck, (-27.0, -73.0 + sb_y * 2.65, -1.98), (26.2, 0.50, 0.84), bevel=0.04, mat_idx=1)
        bm_add_box(bm_deck, (-27.0, -73.0 + sb_y * 2.65, -1.52), (26.4, 0.60, 0.10), bevel=0.02, mat_idx=2)
        bm_add_box(bm_deck_col, (-27.0, -73.0 + sb_y * 2.65, -1.50), (26.4, 0.70, 1.80), bevel=0.0, mat_idx=0)
    bm_add_stair_flight(
        bm_st_vis, bm_st_col,
        (-40.0, -73.0, -2.40), (-49.0, -73.0, 0.00),
        width=5.2, step_count=12, mat_tread=0, mat_trim=2,
        add_balustrades=True, balustrade_height=0.88, balustrade_thick=0.34,
    )

    # 22 Sculpted Beveled Coruscant Bronze Bollard Lanterns across expanded Terrace, Causeway, LAAT Pad & Courtyard!
    lamp_coords = [
        (-30.2, -43.5, 0.0), (30.2, -43.5, 0.0),
        (-30.2, -51.5, 0.0), (30.2, -51.5, 0.0),
        (-19.5, -58.6, 0.0), (19.5, -58.6, 0.0),
        (-7.5, -58.6, 0.0),  (7.5, -58.6, 0.0),
        (-9.4, -46.2, 0.0),  (9.4, -46.2, 0.0),
        (-12.4, -77.5, -2.40), (12.4, -77.5, -2.40),
        (-12.4, -85.5, -2.40), (12.4, -85.5, -2.40),
        (-9.8, -92.4, -2.40),  (9.8, -92.4, -2.40),
        (48.5, -55.2, 0.0), (70.8, -60.0, 0.0), (60.0, -71.8, 0.0),
        (-49.5, -47.2, 0.0), (-70.2, -54.5, 0.0), (-70.2, -63.5, 0.0),
    ]
    for lx, ly, lz in lamp_coords:
        bollard_base = [
            (0.36, lz + 0.00), (0.36, lz + 0.07), (0.32, lz + 0.11),
            (0.27, lz + 0.14), (0.27, lz + 0.24), (0.23, lz + 0.30), (0.21, lz + 0.34),
        ]
        bm_add_revolved_profile(bm_deck, (lx, ly), bollard_base, segments=28, mat_idx=3)
        bollard_shaft = [
            (0.21, lz + 0.34), (0.195, lz + 0.88), (0.235, lz + 0.94),
            (0.245, lz + 0.99), (0.215, lz + 1.04), (0.175, lz + 1.06),
        ]
        bm_add_revolved_profile(bm_deck, (lx, ly), bollard_shaft, segments=28, mat_idx=18)
        for rib_i in range(8):
            r_ang = (2.0 * math.pi * rib_i / 8.0)
            rx = lx + math.cos(r_ang) * 0.205
            ry = ly + math.sin(r_ang) * 0.205
            bm_add_box(bm_deck, (rx, ry, lz + 0.62), (0.042, 0.036, 0.56), bevel=0.0, mat_idx=2, rot_euler=(0.0, 0.0, r_ang))
        bm_add_cylinder(bm_deck, (lx, ly, lz + 1.46), 0.128, 0.122, 0.80, segments=24, mat_idx=17)
        for cage_i in range(8):
            c_ang = (2.0 * math.pi * cage_i / 8.0) + (math.pi / 8.0)
            cx_m = lx + math.cos(c_ang) * 0.168
            cy_m = ly + math.sin(c_ang) * 0.168
            bm_add_box(bm_deck, (cx_m, cy_m, lz + 1.46), (0.046, 0.038, 0.84), bevel=0.0, mat_idx=2, rot_euler=(0.0, 0.0, c_ang))
        for lz_ring in (lz + 1.30, lz + 1.62):
            bm_add_torus_ring(bm_deck, (lx, ly, lz_ring), major_r=0.168, minor_r=0.016, major_segs=24, minor_segs=8, mat_idx=3)
        bollard_cap = [
            (0.175, lz + 1.84), (0.245, lz + 1.90), (0.265, lz + 1.95),
            (0.215, lz + 2.02), (0.155, lz + 2.08), (0.115, lz + 2.13),
            (0.052, lz + 2.19), (0.022, lz + 2.28),
        ]
        bm_add_revolved_profile(bm_deck, (lx, ly), bollard_cap, segments=28, mat_idx=18)
        bm_add_cylinder(bm_deck_col, (lx, ly, lz + 1.15), 0.34, 0.24, 2.30, segments=12, mat_idx=0)

    apply_box_uv(bm_deck, 0.20)
    apply_box_uv(bm_st_vis, 0.28)
    finalize_bmesh_object("Terrace_Deck", bm_deck, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Terrace_Deck-colonly", bm_deck_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("Terrace_Stairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Terrace_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object(
        "Terrace_FountainWater",
        bm_terrace_water,
        materials=[mats["fountain_water"], mats["fountain_water_cascade"]],
        smooth_angle_deg=180.0,
        uv_scale=None,
    )

    # Exterior breach rubble flanking the widened South entrance apron (keeping X=[-3.8, +3.8] & Entrance Steps Y=-42 clear!)
    bm_ext_rub = bmesh.new()
    bm_ext_rub_col = bmesh.new()
    ext_rubble_clusters = [
        (-7.8, -40.2, 0.40, 0.80),
        (6.0, -40.8, 0.40, 0.84),
        (-9.8, -43.4, 0.00, 1.05),
        (9.6, -43.0, 0.00, 1.00),
    ]
    bm_add_breach_rubble(
        bm_ext_rub, bm_ext_rub_col, ext_rubble_clusters,
        mat_stone=1, mat_marble=8, mat_porphyry=1, mat_bronze=2, mat_scorch=9, seed=6633,
    )
    apply_box_uv(bm_ext_rub, 0.40)
    finalize_bmesh_object("Terrace_EntranceRubble", bm_ext_rub, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Terrace_EntranceRubble-colonly", bm_ext_rub_col, material=mats["collider"], hide_render=True)

    # -------------------------------------------------------------------------
    # B0. Monumental Ziggurat Base Support Skirts & Flank Bastions (Z=12..28.6)
    # Anchors the Burning Ziggurat lower podium (X=±24.2, Y=[-37,+35], Z=28.2) solidly
    # down onto the Grand Hall, Archives, Map Room & Wing Bastion roofs — ZERO floating gap!
    # -------------------------------------------------------------------------
    bm_zskirt = bmesh.new()
    # Solid underside podium seal slab bridging the 0.8m sliver above Grand Hall roof cap (Z=27.40 -> 28.50)
    bm_add_box(bm_zskirt, (0.0, -0.90, 28.00), (48.40, 71.80, 1.05), bevel=0.0, mat_idx=1)
    for side in (-1.0, 1.0):
        # 3 Y-segments per side tailored to exact roof heights underneath (ZERO interior clipping!)
        # South Wing Bastion (Y=[-36.6,-18.0], Z_bot=18.2), Center Archives/MapRoom (Y=[-18.0,+18.0]),
        # North Fountains/Reflection (Y=[+18.0,+35.0], Z_bot=11.9)
        z_mid_bot = 14.50 if side > 0 else 12.25
        skirt_segs = [
            (-36.60, -18.00, 18.20),
            (-18.00,  18.00, z_mid_bot),
            ( 18.00,  35.00, 11.95),
        ]
        for sy0, sy1, sz_lo in skirt_segs:
            x_out_b = side * (24.30 + (28.60 - sz_lo) * 0.045)
            x_out_t = side * 24.25
            x_in = side * 20.68
            _bm_add_battered_prism_x(bm_zskirt, sy0, sy1, sz_lo, 28.60, x_in, x_out_b, x_in, x_out_t, mat_idx=1)

        # Continuous Horizontal Bronze Entablature Bands & Stone Cornices along full Ziggurat Flank (Y=[-36.6,+35.0])
        for bz_z, b_h, b_mat in ((19.35, 0.36, 2), (24.00, 0.44, 2), (23.70, 0.16, 8), (28.18, 0.46, 2)):
            x_b = side * (24.30 + (28.60 - bz_z) * 0.045 + 0.14)
            bm_add_box(bm_zskirt, (x_b, -0.80, bz_z), (0.85, 71.80, b_h), bevel=0.0, mat_idx=b_mat)

        # 9 Rhythmic Battered Flank Buttress Piers along Y=[-32..+32]
        for py_z in (-32.0, -24.0, -16.0, -8.0, 0.0, 8.0, 16.0, 24.0, 32.0):
            sz_p = 18.20 if py_z < -18.0 else (z_mid_bot if py_z <= 18.0 else 11.95)
            x_pb = side * (24.30 + (28.60 - sz_p) * 0.045 + 0.85)
            x_pt = side * 24.95
            _bm_add_battered_prism_x(bm_zskirt, py_z - 0.72, py_z + 0.72, sz_p, 28.55, side * 23.60, x_pb, side * 23.60, x_pt, mat_idx=1)
            bm_add_box(bm_zskirt, (side * 24.98, py_z, 24.00), (1.05, 1.62, 0.46), bevel=0.0, mat_idx=2)
            bm_add_box(bm_zskirt, (side * 24.85, py_z, 28.20), (1.12, 1.66, 0.48), bevel=0.0, mat_idx=2)

        # 8 Pairs of Recessed Vertical Warm-Amber Flank Lancet Slits (Z=20.2..23.2 & Z=24.7..27.4)
        for ly_z in (-28.0, -20.0, -12.0, -4.0, 4.0, 12.0, 20.0, 28.0):
            for zl_a, zl_b in ((20.20, 23.20), (24.75, 27.45)):
                zm = 0.5 * (zl_a + zl_b)
                x_face = side * (24.30 + (28.60 - zm) * 0.045)
                bm_add_box(bm_zskirt, (x_face + side * 0.04, ly_z, zm), (0.16, 1.08, zl_b - zl_a), bevel=0.0, mat_idx=3)
                bm_add_box(bm_zskirt, (x_face + side * 0.10, ly_z, zm), (0.10, 0.42, (zl_b - zl_a) - 0.18), bevel=0.0, mat_idx=17)

    apply_box_uv(bm_zskirt, 0.20)
    finalize_bmesh_object("Temple_Ziggurat_BaseSkirt", bm_zskirt, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)

    # -------------------------------------------------------------------------
    # B1. Monumental Under-Temple Megastructure Foundation Podium (Z = -60.5 .. -2.5m)
    # Anchors Terrace, Causeway, East LAAT Pad, West Courtyard & Hangar solidly to the
    # Coruscant canyon floor (strictly below Black Vault floor Z=-6.8 under West Wing!).
    # -------------------------------------------------------------------------
    bm_found = bmesh.new()

    # 1. Sub-Temple Deep Megastructure Core (Z = -60.5 .. -9.0, safely 2.2m below Black Vault floor -6.8!)
    bm_add_box(bm_found, (0.0, 0.0, -34.75), (154.0, 78.0, 51.5), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (0.0, 0.0, -24.00), (156.5, 80.5, 1.40), bevel=0.0, mat_idx=2)
    bm_add_box(bm_found, (0.0, 0.0, -44.00), (160.0, 84.0, 1.60), bevel=0.0, mat_idx=2)

    # 2. Main Terrace Stepped Battered Foundation Bastion (X=[-31.5,+31.5], Y=[-58.5,-36.5], Z=-60.5..-5.0)
    bm_add_box(bm_found, (0.0, -47.5, -11.5), (62.0, 21.0, 13.0), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (0.0, -47.5, -27.0), (65.5, 24.0, 18.0), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (0.0, -47.5, -48.25), (70.0, 28.0, 24.5), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (0.0, -47.5, -18.0), (66.5, 24.8, 1.20), bevel=0.0, mat_idx=2)
    bm_add_box(bm_found, (0.0, -47.5, -36.0), (71.0, 28.8, 1.40), bevel=0.0, mat_idx=2)
    for fx_b in (-26.0, -14.0, 0.0, 14.0, 26.0):
        _bm_add_battered_prism(bm_found, fx_b - 1.6, fx_b + 1.6, -60.5, -5.0, -63.0, -58.2, -55.0, bevel=0.0, mat_idx=1)
        # Diagonal cantilevered dark-steel under-deck truss strut supporting Terrace edge
        bm_add_box(bm_found, (fx_b, -58.6, -3.4), (0.85, 5.2, 0.95), bevel=0.0, mat_idx=10, rot_euler=(math.radians(38.0), 0.0, 0.0))

    # 3. East Promenade & East Flank Bastion Deep Foundation (X=[31.5, 78.6], Y=[-55.0,-28.0], Z=-60.5..-5.0)
    bm_add_box(bm_found, (55.0, -42.5, -13.5), (46.0, 25.0, 17.0), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (55.0, -42.5, -41.25), (50.0, 29.0, 38.5), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (55.0, -42.5, -22.0), (50.8, 29.8, 1.20), bevel=0.0, mat_idx=2)
    for fx_e in (36.0, 46.0, 56.0, 66.0, 76.0):
        _bm_add_battered_prism(bm_found, fx_e - 1.4, fx_e + 1.4, -60.5, -5.0, -58.5, -54.5, -51.0, bevel=0.0, mat_idx=1)
    for fz_s in (-18.0, -36.0):
        for fx_sl in (41.0, 51.0, 61.0, 71.0):
            bm_add_box(bm_found, (fx_sl, -57.1, fz_s), (0.65, 0.16, 7.5), bevel=0.0, mat_idx=17)

    # 4. West Promenade & West Memorial Courtyard Deep Foundation (Y <= -36.5, strictly South of Black Vault!)
    bm_add_box(bm_found, (-51.5, -53.0, -13.5), (41.0, 33.0, 17.0), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (-51.5, -53.0, -41.25), (45.0, 37.0, 38.5), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (-51.5, -53.0, -22.0), (45.8, 37.8, 1.20), bevel=0.0, mat_idx=2)
    for fx_w in (-68.0, -56.0, -44.0, -36.0):
        _bm_add_battered_prism(bm_found, fx_w - 1.4, fx_w + 1.4, -60.5, -5.0, -73.0, -69.5, -66.0, bevel=0.0, mat_idx=1)

    # 5. East Circular LAAT Landing Pad Monumental Foundation Column & 6 Radial Cantilever Trusses (PX=60, PY=-60)
    bm_add_cylinder(bm_found, (60.0, -60.0, -38.0), 10.6, 5.4, 45.0, segments=24, mat_idx=1)
    bm_add_cylinder(bm_found, (60.0, -60.0, -57.0), 13.8, 11.2, 7.2, segments=24, mat_idx=1)
    for rz_p, rr_p in ((-16.0, 7.6), (-32.0, 8.8), (-48.0, 10.4)):
        bm_add_cylinder(bm_found, (60.0, -60.0, rz_p), rr_p, rr_p, 1.15, segments=24, mat_idx=2)
    for k_tr in range(6):
        ang_tr = k_tr * (math.pi / 3.0) + math.pi / 6.0
        tx_tr = 60.0 + math.cos(ang_tr) * 8.2
        ty_tr = -60.0 + math.sin(ang_tr) * 8.2
        bm_add_box(bm_found, (tx_tr, ty_tr, -6.2), (10.8, 1.25, 1.35), bevel=0.0, mat_idx=10, rot_euler=(0.0, math.radians(-46.0), ang_tr))

    # 6. Processional Causeway Viaduct Piers & East/West Sky-Bridge Piers extended solidly down to Z = -60.5m!
    bm_add_box(bm_found, (0.0, -81.0, -34.5), (22.0, 18.0, 52.0), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (0.0, -81.0, -24.0), (23.2, 19.2, 1.20), bevel=0.0, mat_idx=2)
    bm_add_box(bm_found, (0.0, -81.0, -44.0), (24.6, 20.6, 1.40), bevel=0.0, mat_idx=2)
    for px_v in (-10.5, 10.5):
        for py_v in (-72.0, -90.0):
            bm_add_box(bm_found, (px_v, py_v, -45.0), (4.4, 4.4, 31.0), bevel=0.0, mat_idx=1)
            bm_add_box(bm_found, (px_v, py_v, -57.5), (6.2, 6.2, 6.0), bevel=0.0, mat_idx=1)
    for sx_sb in (-27.0, 27.0):
        bm_add_box(bm_found, (sx_sb, -73.0, -44.5), (3.8, 4.8, 32.0), bevel=0.0, mat_idx=1)
        bm_add_box(bm_found, (sx_sb, -73.0, -57.5), (5.8, 6.6, 6.0), bevel=0.0, mat_idx=1)
        for side_br in (-1.0, 1.0):
            bm_add_box(bm_found, (sx_sb + side_br * 5.2, -73.0, -6.4), (9.8, 1.20, 1.15), bevel=0.0, mat_idx=10, rot_euler=(0.0, side_br * math.radians(-32.0), 0.0))

    # 7. Starfighter Hangar Deep Megastructure Foundation Podium (X=[78,127], Y=[-29,+27], Z=-60.5..-5.2)
    # Flush with South Hangar Exterior Facade (Y=-29.1, Z=-5.5) so zero floating overhang is ever visible!
    bm_add_box(bm_found, (102.5, -1.5, -13.8), (48.0, 54.5, 17.2), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (102.5, -1.5, -41.5), (51.5, 57.5, 38.2), bevel=0.0, mat_idx=1)
    bm_add_box(bm_found, (102.5, -1.5, -22.4), (52.4, 58.4, 1.30), bevel=0.0, mat_idx=2)
    bm_add_box(bm_found, (102.5, -1.5, -42.5), (54.5, 60.5, 1.40), bevel=0.0, mat_idx=2)
    for hx_f in (82.0, 90.0, 98.0, 106.0, 114.0, 122.0, 125.6):
        _bm_add_battered_prism(bm_found, hx_f - 1.5, hx_f + 1.5, -60.5, -5.0, -33.2, -29.4, -26.5, bevel=0.0, mat_idx=1)
        bm_add_box(bm_found, (hx_f, -29.2, -3.4), (0.90, 4.8, 0.95), bevel=0.0, mat_idx=10, rot_euler=(math.radians(38.0), 0.0, 0.0))
    for hy_f in (-16.0, -5.5, 5.5, 16.0):
        bm_add_box(bm_found, (126.2, hy_f, -4.6), (5.2, 1.15, 1.15), bevel=0.0, mat_idx=10, rot_euler=(0.0, math.radians(-40.0), 0.0))
    for fz_h in (-18.0, -36.0):
        for hx_sl in (86.0, 94.0, 102.0, 110.0, 118.0):
            bm_add_box(bm_found, (hx_sl, -29.4, fz_h), (0.65, 0.16, 7.5), bevel=0.0, mat_idx=17)

    apply_box_uv(bm_found, 0.08)
    finalize_bmesh_object("Temple_Foundation_Megastructure", bm_found, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)

    # -------------------------------------------------------------------------
    # B. Monumental Smooth Dark Burning Jedi Temple Ziggurat & 5 Ultra-Slender Spires (EXACT Ref #0!)
    # Cleanly setback behind South Wall (Y = [-26.2, +24.2], Z = 16.8..42.5) — ZERO clipping over doorway!
    # -------------------------------------------------------------------------
    bm_zig = bmesh.new()
    uv_zig = bm_zig.loops.layers.uv.verify()

    def add_ziggurat_tier(cx, cy, z0, z1, wx0, wy0, wx1, wy1, mat_i, v0_uv=0.0, v1_uv=1.0):
        v0 = [
            bm_zig.verts.new((cx - wx0 * 0.5, cy - wy0 * 0.5, z0)),
            bm_zig.verts.new((cx + wx0 * 0.5, cy - wy0 * 0.5, z0)),
            bm_zig.verts.new((cx + wx0 * 0.5, cy + wy0 * 0.5, z0)),
            bm_zig.verts.new((cx - wx0 * 0.5, cy + wy0 * 0.5, z0)),
        ]
        v1 = [
            bm_zig.verts.new((cx - wx1 * 0.5, cy - wy1 * 0.5, z1)),
            bm_zig.verts.new((cx + wx1 * 0.5, cy - wy1 * 0.5, z1)),
            bm_zig.verts.new((cx + wx1 * 0.5, cy + wy1 * 0.5, z1)),
            bm_zig.verts.new((cx - wx1 * 0.5, cy + wy1 * 0.5, z1)),
        ]
        for k in range(4):
            kn = (k + 1) % 4
            f = bm_zig.faces.new((v0[k], v0[kn], v1[kn], v1[k]))
            f.material_index = mat_i
            for lp, (u_c, v_c) in zip(f.loops, [(0.0, v0_uv), (1.0, v0_uv), (1.0, v1_uv), (0.0, v1_uv)]):
                lp[uv_zig].uv = (u_c, v_c)
        ft = bm_zig.faces.new(v1)
        ft.material_index = mat_i
        for lp in ft.loops:
            lp[uv_zig].uv = (0.5, 0.96)

    # Lower stepped dark monolithic colonnade podium (Z=28.2..33.2, seated cleanly on 40x76m Grand Hall roof!)
    ZIG_Z_OFF = 11.4
    add_ziggurat_tier(0.0, -1.0, 16.8 + ZIG_Z_OFF, 21.8 + ZIG_Z_OFF, 48.4, 72.0, 46.2, 68.8, 1, 0.0, 1.0)
    # True 3D recessed warm-glowing basal colonnade vertical window slits along South face (tucked inside sloped podium)
    for idx_s in range(-9, 10):
        sx_slit = idx_s * 2.15
        bm_add_box(bm_zig, (sx_slit, -35.85, 19.25 + ZIG_Z_OFF), (0.50, 0.25, 2.75), bevel=0.02, mat_idx=5)
        bm_add_box(bm_zig, (sx_slit + 1.075, -36.05, 19.30 + ZIG_Z_OFF), (1.05, 0.65, 4.40), bevel=0.05, mat_idx=1)
    add_ziggurat_tier(0.0, -1.0, 21.8 + ZIG_Z_OFF, 22.8 + ZIG_Z_OFF, 47.4, 70.4, 44.6, 65.8, 2, 0.0, 1.0)

    # Main monumental smooth dark battered truncated ziggurat pyramid (Z=34.2..53.4)
    add_ziggurat_tier(0.0, -1.0, 22.8 + ZIG_Z_OFF, 42.0 + ZIG_Z_OFF, 44.2, 64.0, 28.0, 36.0, 7, 0.04, 0.98)

    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_ziggurat_tier(sx * 16.6, -1.0 + sy * 23.6, 22.4 + ZIG_Z_OFF, 41.8 + ZIG_Z_OFF, 4.8, 4.8, 2.4, 2.4, 1, 0.0, 1.0)
        bm_add_box(
            bm_zig,
            (sx * 15.6, -22.8, 32.8 + ZIG_Z_OFF),
            (1.45, 1.05, 19.4),
            bevel=0.08,
            mat_idx=8,
            rot_euler=(math.radians(-26.0), sx * math.radians(-18.0), 0.0),
        )

    bm_add_box(bm_zig, (0.0, -1.0, 42.3 + ZIG_Z_OFF), (26.4, 34.2, 0.75), bevel=0.10, mat_idx=5)

    # 5 Iconic Ultra-Slender Tapered Jedi Temple Spires (EXACT Ref #0 proportions: tall central spire + 4 flanking!)
    central_spire = [
        (3.4, 42.0 + ZIG_Z_OFF),
        (2.8, 56.0 + ZIG_Z_OFF),
        (2.3, 72.0 + ZIG_Z_OFF),
        (2.0, 86.0 + ZIG_Z_OFF),
        (3.6, 88.5 + ZIG_Z_OFF),  # Iconic Ref #0 flat cantilevered Council observation crown!
        (3.8, 91.5 + ZIG_Z_OFF),
        (2.2, 93.2 + ZIG_Z_OFF),
        (1.0, 96.5 + ZIG_Z_OFF),
        (0.24, 102.0 + ZIG_Z_OFF),
    ]
    spire_faces = bm_add_revolved_profile(bm_zig, (0.0, -1.0), central_spire, segments=28, mat_idx=1)

    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            sp_x = sx * 12.2
            sp_y = -1.0 + sy * 12.0
            corner_spire = [
                (2.1, 41.8 + ZIG_Z_OFF),
                (1.75, 54.0 + ZIG_Z_OFF),
                (1.45, 66.0 + ZIG_Z_OFF),
                (2.15, 68.4 + ZIG_Z_OFF),
                (2.15, 70.4 + ZIG_Z_OFF),
                (1.15, 72.6 + ZIG_Z_OFF),
                (0.20, 77.0 + ZIG_Z_OFF),
            ]
            spire_faces.extend(bm_add_revolved_profile(bm_zig, (sp_x, sp_y), corner_spire, segments=24, mat_idx=1))

    for f in spire_faces:
        for lp in f.loops:
            co = lp.vert.co
            lp[uv_zig].uv = ((co.x + co.y) * 0.08, co.z * 0.05)
    finalize_bmesh_object("Temple_BurningZiggurat_Spires", bm_zig, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)

    # Translucent Fiery Orange Order 66 Smoke & Flame Plumes rising tall around the 5 Ziggurat Spires (FX_ = zero col!)
    bm_plumes = bmesh.new()
    uv_pl = bm_plumes.loops.layers.uv.verify()
    plume_specs = [
        (-9.0, -13.8, 42.0 + ZIG_Z_OFF, 15.0, 24.0, 15.0),
        (0.0, -14.6, 42.2 + ZIG_Z_OFF, 19.0, 32.0, -8.0),
        (9.4, -13.2, 42.0 + ZIG_Z_OFF, 16.0, 26.0, 22.0),
        (-12.2, -5.0, 42.2 + ZIG_Z_OFF, 17.0, 28.0, 68.0),
        (12.4, -4.5, 42.2 + ZIG_Z_OFF, 17.0, 27.0, -62.0),
        (-3.6, -3.8, 42.5 + ZIG_Z_OFF, 21.0, 34.0, 42.0),
        (4.8, 3.2, 42.4 + ZIG_Z_OFF, 20.0, 31.0, -35.0),
    ]
    for px, py, pz, pw, ph, yaw_d in plume_specs:
        # Crossed billboard cards (2 intersecting soft alpha-blended sheets so plumes look volumetric from EVERY angle!)
        for rot_off in (0.0, 78.0):
            ang = math.radians(yaw_d + rot_off)
            dx = math.cos(ang) * (pw * 0.5)
            dy = math.sin(ang) * (pw * 0.5)
            v0 = bm_plumes.verts.new((px - dx, py - dy, pz))
            v1 = bm_plumes.verts.new((px + dx, py + dy, pz))
            v2 = bm_plumes.verts.new((px + dx * 1.18, py + dy * 1.18, pz + ph))
            v3 = bm_plumes.verts.new((px - dx * 1.18, py - dy * 1.18, pz + ph))
            f = bm_plumes.faces.new((v0, v1, v2, v3))
            f.material_index = 15
            for lp, uv in zip(f.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
                lp[uv_pl].uv = uv
    finalize_bmesh_object("FX_Ziggurat_FireSmokePlumes", bm_plumes, materials=mat_list, smooth_angle_deg=180.0, uv_scale=None)

    # -------------------------------------------------------------------------
    # C. Dense 3D Coruscant Ecumenopolis City-Canyon Blanket + 168 Megatowers (148m-520m!)
    # Removed sky-blocking Distant_Coruscant_CloudSkyDome, CloudMist & static TrafficLanes so
    # Godot's 4K seamless skybox, world-space tower shader, and 260 live GPU speeders shine!
    # -------------------------------------------------------------------------
    global _SKYLINE_BEACON_POINTS
    _SKYLINE_BEACON_POINTS = []
    rng = random.Random(6609)

    bm_floor = bmesh.new()

    # 1. Continuous Coruscant Deep-City Canyon Floor Plate (Z = -60.0m, R = 540m) + Stepped Infrastructure Grid
    # Eliminates ALL black void holes when looking down from the LAAT gunship!
    bm_add_cylinder(bm_floor, (0.0, 0.0, -61.0), 540.0, 540.0, 2.0, segments=48, mat_idx=6)
    # 6 Concentric Stepped Dark-Steel Lower-City Ring Viaducts
    for r_ring, w_ring in ((115.0, 4.8), (165.0, 5.4), (225.0, 6.0), (295.0, 6.5), (380.0, 7.0), (470.0, 7.5)):
        n_seg = 24
        for k_s in range(n_seg):
            a0 = 2.0 * math.pi * k_s / n_seg
            a1 = 2.0 * math.pi * (k_s + 1) / n_seg
            am = 0.5 * (a0 + a1)
            seg_l = 2.0 * r_ring * math.sin(0.5 * (a1 - a0)) + 1.2
            bm_add_box(
                bm_floor,
                (math.cos(am) * r_ring, math.sin(am) * r_ring, -59.3),
                (w_ring, seg_l, 1.4),
                bevel=0.0,
                mat_idx=10,
                rot_euler=(0.0, 0.0, am),
            )
    # 16 Radial Deep-City Canyon Viaduct Infrastructure Spines
    for k_rad in range(16):
        ang_r = 2.0 * math.pi * k_rad / 16.0
        r_mid = 0.5 * (96.0 + 532.0)
        bm_add_box(
            bm_floor,
            (math.cos(ang_r) * r_mid, math.sin(ang_r) * r_mid, -59.2),
            (436.0, 4.2, 1.6),
            bevel=0.0,
            mat_idx=10,
            rot_euler=(0.0, 0.0, ang_r),
        )

    # Strict 30m clear flight tunnel guard for all 3 LAAT approach splines (+ SE entry extension)
    laat_splines = [
        ((58.0, -102.0, 26.0), (-1.2, -55.8, 0.24)),   # CentralTerrace
        ((88.0, -102.0, 28.0), (61.8, -60.0, 0.24)),   # EastLaatPad
        ((74.0, -100.0, 26.0), (24.8, -53.8, 0.24)),   # EastTerrace
    ]

    def _laat_clearance_z_cap(px: float, py: float, foot_r: float) -> float:
        """Return max allowed building top Z so every LAAT approach spline retains a strict >=30m flight tunnel."""
        z_cap = -6.5
        for (x0, y0, z0), (x1, y1, z1) in laat_splines:
            # Extend entry ray 1.6x backward Southeast so t=0 spawn & incoming frames stay clear
            ex0 = x1 + (x0 - x1) * 1.85
            ey0 = y1 + (y0 - y1) * 1.85
            ez0 = z1 + (z0 - z1) * 1.85
            dx = x1 - ex0
            dy = y1 - ey0
            seg_len2 = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((px - ex0) * dx + (py - ey0) * dy) / max(seg_len2, 1e-6)))
            cx = ex0 + t * dx
            cy = ey0 + t * dy
            cz = ez0 + t * (z1 - ez0)
            d_xy = math.hypot(px - cx, py - cy) - foot_r
            if d_xy < 32.0:
                z_cap = min(z_cap, cz - 30.0, -8.0)
        return z_cap

    def _in_temple_exclusion(px: float, py: float, pad: float = 0.0) -> bool:
        return (
            (-86.0 - pad <= px <= 86.0 + pad and -98.0 - pad <= py <= 68.0 + pad)
            or (70.0 - pad <= px <= 142.0 + pad and -42.0 - pad <= py <= 42.0 + pad)
        )

    # 2. Dense Articulated Episode III Coruscant Mid-Rise & Canyon Blocks (strictly obeying 30m LAAT tunnel!)
    block_centers: list[tuple[float, float, float]] = []

    # 2a. Priority dense inner SE / South / SW Coruscant canyon infill blocks along LAAT arrival vista (R = 92..195m)
    for k_in in range(74):
        ang = math.radians(-172.0 + (164.0 * k_in / 73.0)) + rng.uniform(-0.035, 0.035)
        rad = rng.uniform(94.0, 196.0)
        bx = math.cos(ang) * rad
        by = math.sin(ang) * rad
        bw = rng.uniform(18.0, 34.0)
        bd = rng.uniform(18.0, 34.0)
        foot_r = 0.60 * max(bw, bd)
        if _in_temple_exclusion(bx, by, pad=foot_r * 0.45):
            continue
        z_cap = _laat_clearance_z_cap(bx, by, foot_r)
        if z_cap < -48.0:
            continue
        bh = min(rng.uniform(22.0, 50.0), max(10.0, z_cap + 60.0))
        yaw_b = rng.uniform(-0.18, 0.18) + (math.pi * 0.5 if (k_in % 2 == 0) else 0.0)
        mid_z = _bm_add_coruscant_city_block(
            bm_floor, bx, by, -60.0, bw, bd, bh, yaw_b, style=k_in % 4, z_max_allowed=z_cap,
            mat_body=6, mat_dark=10, mat_trim=3, mat_glow=13 if (k_in % 3 != 0) else 14,
        )
        block_centers.append((bx, by, mid_z))

    # 2b. Full 360-degree dense articulated mid-ground city blocks (R = 96..455m)
    for _attempt in range(360):
        ang = rng.uniform(0.0, 2.0 * math.pi)
        rad = rng.uniform(96.0, 455.0)
        bx = math.cos(ang) * rad
        by = math.sin(ang) * rad
        bw = rng.uniform(20.0, 44.0)
        bd = rng.uniform(20.0, 42.0)
        foot_r = 0.60 * max(bw, bd)
        if _in_temple_exclusion(bx, by, pad=foot_r * 0.40):
            continue
        z_cap = _laat_clearance_z_cap(bx, by, foot_r)
        if z_cap < -48.0:
            continue
        bh = min(rng.uniform(24.0, 52.0), max(10.0, z_cap + 60.0))
        yaw_b = rng.uniform(-0.18, 0.18) + (math.pi * 0.5 if rng.random() < 0.5 else 0.0)
        style_i = len(block_centers) % 4
        mid_z = _bm_add_coruscant_city_block(
            bm_floor, bx, by, -60.0, bw, bd, bh, yaw_b, style=style_i, z_max_allowed=z_cap,
            mat_body=6, mat_dark=10, mat_trim=3, mat_glow=13 if (style_i % 2 == 0) else 14,
        )
        block_centers.append((bx, by, mid_z))
        if len(block_centers) >= 256:
            break

    # 3. Structural Steel Canyon Viaduct Girders seated ON the deep undercity canyon floor (Z = -59.2m)
    # Procedural arterial glow now renders via coruscant_skyline_tower.gdshader (zero bright neon planks!).
    for av_i in range(36):
        ang = (2.0 * math.pi * av_i / 36.0) + rng.uniform(-0.04, 0.04)
        rad = rng.uniform(118.0, 395.0)
        ax = math.cos(ang) * rad
        ay = math.sin(ang) * rad
        if _in_temple_exclusion(ax, ay, pad=12.0):
            continue
        av_len = rng.uniform(34.0, 74.0)
        av_w = rng.uniform(2.2, 3.8)
        bm_add_box(bm_floor, (ax, ay, -59.2), (av_len, av_w, 1.25), bevel=0.0, mat_idx=10, rot_euler=(0, 0, ang + math.pi * 0.5))

    # 4. Articulated Elevated Skybridge Viaducts linking nearby megablocks (muted trim, strictly obeying 30m LAAT tunnel!)
    bridges_added = 0
    for i in range(0, len(block_centers) - 1, 4):
        x0, y0, z0 = block_centers[i]
        x1, y1, z1 = block_centers[i + 1]
        d = math.hypot(x1 - x0, y1 - y0)
        if 26.0 <= d <= 72.0:
            mx, my, mz = (x0 + x1) * 0.5, (y0 + y1) * 0.5, min(z0, z1)
            if _in_temple_exclusion(mx, my, pad=8.0):
                continue
            if mz > _laat_clearance_z_cap(mx, my, d * 0.35) - 2.0:
                continue
            ba = math.atan2(y1 - y0, x1 - x0)
            bm_add_box(bm_floor, (mx, my, mz), (d, 2.4, 1.25), bevel=0.0, mat_idx=10, rot_euler=(0, 0, ba))
            bm_add_box(bm_floor, (mx, my, mz - 0.50), (d, 2.55, 0.24), bevel=0.0, mat_idx=13 if bridges_added % 3 != 0 else 14, rot_euler=(0, 0, ba))
            bridges_added += 1
            if bridges_added >= 46:
                break

    apply_box_uv(bm_floor, 0.018)
    finalize_bmesh_object("Coruscant_CityFloor_Blocks", bm_floor, materials=mat_list, smooth_angle_deg=34.0, uv_scale=None)

    # 3 deep parallax rings of authentic Star Wars megastructure towers (168 total, R = 148..520m, ZERO rocket cones!)
    bm_sky = bmesh.new()
    tower_specs = []
    # Ring 1: Mid-distant hero Coruscant megatowers (R = 148..236m, 52 towers)
    for i in range(52):
        ang = (2.0 * math.pi * i / 52.0) + rng.uniform(-0.032, 0.032)
        rad = rng.uniform(148.0, 236.0)
        tx = math.cos(ang) * rad
        ty = math.sin(ang) * rad
        # Keep East Starfighter Hangar & launch flight corridor (X <= 154, |Y| <= 44) clear!
        if 72.0 <= tx <= 158.0 and abs(ty) <= 44.0:
            tx = 166.0 + rng.uniform(0.0, 22.0)
        # Keep strict >=36m horizontal clearance from LAAT entry spline spawn corridor
        if _laat_clearance_z_cap(tx, ty, 16.0) < -7.0:
            r_cur = max(1.0, math.hypot(tx, ty))
            tx += (tx / r_cur) * 44.0
            ty += (ty / r_cur) * 44.0
        is_north_council_arc = ty > 52.0 and abs(tx) < 215.0
        if is_north_council_arc:
            if i % 3 == 1:
                continue
            d_council = math.hypot(tx, ty - 52.0)
            if d_council < 235.0:
                sp = 240.0 / max(d_council, 1.0)
                tx *= sp
                ty = 52.0 + (ty - 52.0) * sp
            w = rng.uniform(10.5, 16.5)
            h = rng.uniform(76.0, 110.0)
            archetype = 4 if (i % 2 == 0) else 1
        else:
            w = rng.uniform(15.0, 25.0)
            az_deg = math.degrees(math.atan2(ty + 58.0, tx + 26.8))
            if -10.0 <= az_deg <= 36.0:
                h = rng.uniform(54.0, 96.0)  # Cap Z_top <= 64m inside Venator sky corridor!
            else:
                h = rng.uniform(96.0, 185.0)
            archetype = i % 6
        tower_specs.append((tx, ty, w, h, archetype, rng.uniform(0.0, math.pi), is_north_council_arc))

    # Ring 2: Far monumental horizon skyline (R = 248..368m, 68 towers)
    for i in range(68):
        ang = (2.0 * math.pi * i / 68.0) + rng.uniform(-0.035, 0.035)
        rad = rng.uniform(248.0, 368.0)
        tx = math.cos(ang) * rad
        ty = math.sin(ang) * rad
        is_north = ty > 58.0 and abs(tx) < 285.0
        az_deg = math.degrees(math.atan2(ty + 58.0, tx + 26.8))
        if is_north:
            if i % 2 == 1:
                continue
            w = rng.uniform(12.0, 20.0)
            h = rng.uniform(86.0, 128.0)
            archetype = [0, 1, 4, 2][i % 4]
        else:
            w = rng.uniform(20.0, 34.0)
            h = rng.uniform(68.0, 108.0) if (-10.0 <= az_deg <= 36.0) else rng.uniform(130.0, 240.0)
            archetype = (i + 2) % 6
        tower_specs.append((tx, ty, w, h, archetype, rng.uniform(0.0, math.pi), is_north))

    # Ring 3: Extreme distant misty horizon megatowers (R = 380..520m, 48 towers)
    for i in range(48):
        ang = (2.0 * math.pi * i / 48.0) + rng.uniform(-0.04, 0.04)
        rad = rng.uniform(380.0, 520.0)
        tx = math.cos(ang) * rad
        ty = math.sin(ang) * rad
        is_north = ty > 64.0 and abs(tx) < 340.0
        az_deg = math.degrees(math.atan2(ty + 58.0, tx + 26.8))
        w = rng.uniform(22.0, 38.0)
        if is_north:
            h = rng.uniform(98.0, 140.0)
        else:
            h = rng.uniform(76.0, 114.0) if (-10.0 <= az_deg <= 36.0) else rng.uniform(155.0, 265.0)
        archetype = [0, 1, 3, 4, 2, 5][i % 6]
        tower_specs.append((tx, ty, w, h, archetype, rng.uniform(0.0, math.pi), True))

    z_base_city = -60.0
    beacon_candidates: list[tuple[float, dict]] = []
    for idx_tw, (tx, ty, w, h, arch, yaw, dark_needle) in enumerate(tower_specs):
        body_mat = 6
        glow_a = 13
        glow_b = 17 if (idx_tw % 3 == 0) else 14
        tip_x, tip_y, tip_z = _bm_add_coruscant_tower(
            bm_sky,
            tx,
            ty,
            z_base_city,
            w,
            h,
            arch,
            yaw,
            mat_body=body_mat,
            mat_dark=10,
            mat_glow_a=glow_a,
            mat_glow_b=glow_b,
            far_lod=(math.hypot(tx, ty) > 140.0),
        )
        color_sel = 0.25 if (idx_tw % 5 < 3) else (0.72 if (idx_tw % 5 == 3) else 0.92)
        beacon_candidates.append((tip_z, {"pos": to_godot(tip_x, tip_y, tip_z + 0.6), "phase": round((idx_tw * 0.37) % 1.0, 3), "color_sel": color_sel}))

    # Export the ~85 tallest hero spire tips to temple_layout.json for exact MultiMesh beacon placement
    beacon_candidates.sort(key=lambda pair: pair[0], reverse=True)
    _SKYLINE_BEACON_POINTS = [item[1] for item in beacon_candidates[:86]]

    apply_box_uv(bm_sky, 0.014)
    finalize_bmesh_object("Coruscant_NightSkyline_Towers", bm_sky, materials=mat_list, smooth_angle_deg=34.0, uv_scale=None)

    return export_glb(ENV_DIR / "temple_terrace_skyline.glb")


# =============================================================================
# ASSET 6: Republic Venator-Class Star Destroyer Skybox (venator_skybox.glb)
# Target: ~25k-32k tris, normalized length 100.0m, bow -> +Y (Godot -Z), <= 12 MB
# =============================================================================


# =============================================================================
# Zone 6: East Wing — Saber Training Dojo, Room of a Thousand Fountains & SE Guardhouse
# =============================================================================


def _bm_add_water_pool_surface(
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    z: float,
    rx: float,
    ry: float | None = None,
    segments: int = 48,
    mat_idx: int = 0,
    inner_rx: float = 0.0,
    inner_ry: float | None = None,
    octagonal_chamfer: float = 0.0,
) -> None:
    """Build a smooth subdivided water pool/annulus surface with centered [0,1] planar UVs for concentric ripples."""
    cx, cy = center_xy
    ry = rx if ry is None else ry
    uv_layer = bm_water.loops.layers.uv.verify()

    def _perim_pt(ang: float, sx: float, sy: float) -> tuple[float, float]:
        if octagonal_chamfer > 0.0:
            # Smoothly project onto a chamfered elongated octagon perimeter
            ca, sa = math.cos(ang), math.sin(ang)
            c_lim = max(0.25, 1.0 - octagonal_chamfer)
            # Distance to horizontal/vertical sides and 45-deg bevels
            t_x = sx / max(1e-5, abs(ca))
            t_y = sy / max(1e-5, abs(sa))
            # Diagonal line: |x|/sx + |y|/sy = 1 + c_lim
            t_d = (1.0 + c_lim) / max(1e-5, abs(ca) / sx + abs(sa) / sy)
            t = min(t_x, t_y, t_d)
            return (ca * t, sa * t)
        return (math.cos(ang) * sx, math.sin(ang) * sy)

    def _set_uv(face: bmesh.types.BMFace) -> None:
        for lp in face.loops:
            u = 0.5 + (lp.vert.co.x - cx) / max(1e-4, 2.0 * rx)
            v = 0.5 + (lp.vert.co.y - cy) / max(1e-4, 2.0 * ry)
            lp[uv_layer].uv = (u, v)

    if inner_rx > 1e-4:
        inner_ry = inner_rx if inner_ry is None else inner_ry
        ring_fracs = [0.0, 0.34, 0.68, 1.0]
        rings = []
        for frac in ring_fracs:
            srx = inner_rx + (rx - inner_rx) * frac
            sry = inner_ry + (ry - inner_ry) * frac
            ring = []
            for s in range(segments):
                ang = 2.0 * math.pi * s / segments
                px, py = _perim_pt(ang, srx, sry)
                ring.append(bm_water.verts.new((cx + px, cy + py, z)))
            rings.append(ring)
        for ri in range(len(rings) - 1):
            r0, r1 = rings[ri], rings[ri + 1]
            for s in range(segments):
                sn = (s + 1) % segments
                try:
                    f = bm_water.faces.new((r0[s], r1[s], r1[sn], r0[sn]))
                    f.material_index = mat_idx
                    f.smooth = True
                    _set_uv(f)
                except ValueError:
                    pass
    else:
        v_ctr = bm_water.verts.new((cx, cy, z))
        ring_fracs = [0.24, 0.52, 0.78, 1.0]
        rings = []
        for frac in ring_fracs:
            ring = []
            for s in range(segments):
                ang = 2.0 * math.pi * s / segments
                px, py = _perim_pt(ang, rx * frac, ry * frac)
                ring.append(bm_water.verts.new((cx + px, cy + py, z)))
            rings.append(ring)
        # Inner triangle fan
        r_in = rings[0]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                f = bm_water.faces.new((v_ctr, r_in[s], r_in[sn]))
                f.material_index = mat_idx
                f.smooth = True
                _set_uv(f)
            except ValueError:
                pass
        for ri in range(len(rings) - 1):
            r0, r1 = rings[ri], rings[ri + 1]
            for s in range(segments):
                sn = (s + 1) % segments
                try:
                    f = bm_water.faces.new((r0[s], r1[s], r1[sn], r0[sn]))
                    f.material_index = mat_idx
                    f.smooth = True
                    _set_uv(f)
                except ValueError:
                    pass


def _bm_add_water_jet_arc(
    bm_water: bmesh.types.BMesh,
    p_start: tuple[float, float, float],
    p_end: tuple[float, float, float],
    apex_boost: float = 0.24,
    r_start: float = 0.032,
    r_end: float = 0.056,
    length_segs: int = 16,
    radial_segs: int = 24,
    mat_idx: int = 1,
) -> None:
    """Loft a smooth 24-seg parabolic arching water jet with flow-aligned UVs (v=0 spout -> v=1 splash)."""
    uv_layer = bm_water.loops.layers.uv.verify()
    p0 = Vector(p_start)
    p1 = Vector(p_end)
    pts: list[Vector] = []
    radii: list[float] = []
    for i in range(length_segs + 1):
        t = i / length_segs
        xy = p0.lerp(p1, t)
        # Quadratic gravity parabola peaking nicely near t~0.28 and plunging steeply at impact
        z = (1.0 - t) * p0.z + t * p1.z + 4.0 * apex_boost * t * (1.0 - t)
        pts.append(Vector((xy.x, xy.y, z)))
        # Slight mist flare near bottom impact
        radii.append(r_start + (r_end - r_start) * (t ** 1.35))

    tangents: list[Vector] = []
    for i in range(len(pts)):
        if i == 0:
            tv = pts[1] - pts[0]
        elif i == len(pts) - 1:
            tv = pts[-1] - pts[-2]
        else:
            tv = pts[i + 1] - pts[i - 1]
        tangents.append(tv.normalized() if tv.length > 1e-6 else Vector((0.0, 0.0, -1.0)))

    ref = Vector((0.0, 0.0, 1.0)) if abs(tangents[0].z) < 0.85 else Vector((1.0, 0.0, 0.0))
    n = (ref - tangents[0] * ref.dot(tangents[0])).normalized()
    b = tangents[0].cross(n).normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    for i, (pt, rad) in enumerate(zip(pts, radii)):
        t = tangents[i]
        if i > 0:
            prev_t = tangents[i - 1]
            axis = prev_t.cross(t)
            if axis.length > 1e-5:
                ang = math.acos(max(-1.0, min(1.0, prev_t.dot(t))))
                rot = Matrix.Rotation(ang, 3, axis.normalized())
                n = (rot @ n).normalized()
                b = t.cross(n).normalized()
        ring = []
        for s in range(radial_segs):
            phi = 2.0 * math.pi * s / radial_segs
            ring.append(bm_water.verts.new(pt + (n * math.cos(phi) + b * math.sin(phi)) * rad))
        rings.append(ring)

    for i in range(length_segs):
        r0, r1 = rings[i], rings[i + 1]
        v0 = i / length_segs
        v1 = (i + 1) / length_segs
        for s in range(radial_segs):
            sn = (s + 1) % radial_segs
            u0 = s / radial_segs
            u1 = (s + 1) / radial_segs
            try:
                f = bm_water.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = mat_idx
                f.smooth = True
                for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                    lp[uv_layer].uv = uv
            except ValueError:
                pass


def _bm_add_waterfall_curtain(
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    r_top: float,
    z_top: float,
    r_bot: float,
    z_bot: float,
    segments: int = 48,
    v_segs: int = 10,
    mat_idx: int = 1,
    scallop_lobes: int = 8,
    scallop_amp: float = 0.032,
    u_tiles: float = 4.0,
    ribbon_count: int = 8,
    ribbon_fill: float = 0.56,
    angle_offset: float = 0.0,
) -> None:
    """Build sculpted fluted parabolic waterfall ribbons spilling from scalloped bowl petals with flow-aligned UVs (v=0 top lip -> v=1 bottom splash)."""
    cx, cy = center_xy
    uv_layer = bm_water.loops.layers.uv.verify()
    rib_segs = max(4, segments // max(1, ribbon_count))
    pitch = (2.0 * math.pi) / max(1, ribbon_count)
    half_arc = 0.5 * pitch * max(0.2, min(1.0, ribbon_fill))

    for ri in range(max(1, ribbon_count)):
        ang_c = angle_offset + ri * pitch
        grid: list[list[bmesh.types.BMVert]] = []
        for iv in range(v_segs + 1):
            t = iv / v_segs
            r_base = r_top + (r_bot - r_top) * (t ** 0.72) + 0.038 * math.sin(math.pi * t)
            z = z_top - (z_top - z_bot) * (t ** 1.38)
            row = []
            for iu in range(rib_segs + 1):
                fu = iu / rib_segs
                # Slight natural narrowing/fluting as the water ribbon falls
                arc_scale = 1.0 - 0.14 * t
                ang = ang_c + (fu * 2.0 - 1.0) * half_arc * arc_scale
                # Crown bulge at center of each ribbon for organic liquid volume
                flute = 1.0 + scallop_amp * math.sin(math.pi * fu) * (1.0 - 0.4 * t)
                rr = r_base * flute
                row.append(bm_water.verts.new((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr, z)))
            grid.append(row)

        for iv in range(v_segs):
            v0 = iv / v_segs
            v1 = (iv + 1) / v_segs
            for iu in range(rib_segs):
                u0 = (iu / rib_segs) * (u_tiles / max(1, ribbon_count) * 2.0)
                u1 = ((iu + 1) / rib_segs) * (u_tiles / max(1, ribbon_count) * 2.0)
                try:
                    f = bm_water.faces.new((grid[iv][iu], grid[iv][iu + 1], grid[iv + 1][iu + 1], grid[iv + 1][iu]))
                    f.material_index = mat_idx
                    f.smooth = True
                    for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                        lp[uv_layer].uv = uv
                except ValueError:
                    pass


def _bm_add_scalloped_bowl(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    profile_rz: list[tuple[float, float, float]],
    segments: int = 48,
    lobes: int = 8,
    mat_idx: int = 0,
    cap_bottom: bool = False,
    cap_top: bool = False,
) -> None:
    """Revolve an (r, z, scallop_amp) profile to carve an ornate lotus-petal fluted Temple catch basin."""
    cx, cy = center_xy
    rings: list[list[bmesh.types.BMVert]] = []
    for r, z, amp in profile_rz:
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            rr = r * (1.0 + amp * math.cos(lobes * ang))
            ring.append(bm.verts.new((cx + math.cos(ang) * rr, cy + math.sin(ang) * rr, z)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = mat_idx
                f.smooth = True
            except ValueError:
                pass
    if cap_bottom and profile_rz[0][0] > 1e-4:
        try:
            f = bm.faces.new(list(reversed(rings[0])))
            f.material_index = mat_idx
        except ValueError:
            pass
    if cap_top and profile_rz[-1][0] > 1e-4:
        try:
            f = bm.faces.new(rings[-1])
            f.material_index = mat_idx
        except ValueError:
            pass


def _bm_add_fountain_lantern_pier(
    bm: bmesh.types.BMesh,
    pos_xy: tuple[float, float],
    base_z: float,
    mat_stone: int,
    mat_bronze: int,
    mat_trim: int,
    mat_amber: int,
    scale: float = 1.0,
) -> None:
    """Build a beveled travertine & bronze corner lantern pedestal with warm glowing amber core."""
    px, py = pos_xy
    s = scale
    # Stepped chamfered stone pedestal base
    bm_add_box(bm, (px, py, base_z + 0.10 * s), (0.64 * s, 0.64 * s, 0.20 * s), bevel=0.03 * s, mat_idx=mat_trim)
    bm_add_box(bm, (px, py, base_z + 0.44 * s), (0.50 * s, 0.50 * s, 0.52 * s), bevel=0.035 * s, mat_idx=mat_stone)
    bm_add_box(bm, (px, py, base_z + 0.74 * s), (0.58 * s, 0.58 * s, 0.10 * s), bevel=0.025 * s, mat_idx=mat_bronze)
    # Sculpted bronze lantern cage & warm glowing amber core
    bm_add_cylinder(bm, (px, py, base_z + 1.02 * s), 0.12 * s, 0.11 * s, 0.42 * s, segments=24, mat_idx=mat_amber)
    for ci in range(4):
        c_ang = ci * math.pi * 0.5 + math.pi * 0.25
        bm_add_box(
            bm,
            (px + math.cos(c_ang) * 0.155 * s, py + math.sin(c_ang) * 0.155 * s, base_z + 1.02 * s),
            (0.045 * s, 0.045 * s, 0.46 * s),
            bevel=0.008 * s,
            mat_idx=mat_bronze,
            rot_euler=(0.0, 0.0, c_ang),
        )
    cap_prof = [
        (0.22 * s, base_z + 1.24 * s),
        (0.24 * s, base_z + 1.28 * s),
        (0.16 * s, base_z + 1.36 * s),
        (0.07 * s, base_z + 1.44 * s),
        (0.02 * s, base_z + 1.54 * s),
    ]
    bm_add_revolved_profile(bm, (px, py), cap_prof, segments=24, mat_idx=mat_bronze)


def _bm_add_spout_bracket(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    angle: float,
    r_shaft: float,
    z_bot: float,
    r_spout: float,
    z_spout: float,
    mat_bronze: int,
    mat_trim: int,
) -> tuple[float, float, float]:
    """Add a sculpted curved bronze scroll-rib bracket + 24-seg tubular water spout nozzle; returns spout tip xyz."""
    cx, cy = center_xy
    ca, sa = math.cos(angle), math.sin(angle)
    # Sweeping curved scroll bracket under catch bowl
    n_seg = 6
    for i in range(n_seg):
        t0 = i / n_seg
        t1 = (i + 1) / n_seg
        tm = 0.5 * (t0 + t1)
        r0 = r_shaft + (r_spout - 0.10 - r_shaft) * (t0 ** 0.78)
        r1 = r_shaft + (r_spout - 0.10 - r_shaft) * (t1 ** 0.78)
        z0 = z_bot + (z_spout - 0.08 - z_bot) * (t0 ** 1.25)
        z1 = z_bot + (z_spout - 0.08 - z_bot) * (t1 ** 1.25)
        seg_len = math.hypot(r1 - r0, z1 - z0) + 0.03
        pitch = math.atan2(z1 - z0, r1 - r0)
        rm = 0.5 * (r0 + r1)
        zm = 0.5 * (z0 + z1)
        bm_add_box(
            bm,
            (cx + ca * rm, cy + sa * rm, zm),
            (seg_len, 0.095 - 0.025 * tm, 0.095 - 0.02 * tm),
            bevel=0.015,
            mat_idx=mat_bronze,
            rot_euler=(0.0, -pitch, angle),
        )
    # Sculpted projecting water-spout collar & nozzle lip (24 segs)
    rot_spout = (0.0, math.radians(82.0), angle)
    bm_add_cylinder(
        bm,
        (cx + ca * (r_spout - 0.05), cy + sa * (r_spout - 0.05), z_spout),
        0.072,
        0.052,
        0.22,
        segments=24,
        mat_idx=mat_trim,
        rot_euler=rot_spout,
    )
    bm_add_cylinder(
        bm,
        (cx + ca * (r_spout + 0.03), cy + sa * (r_spout + 0.03), z_spout + 0.01),
        0.056,
        0.044,
        0.07,
        segments=24,
        mat_idx=mat_bronze,
        rot_euler=rot_spout,
    )
    return (cx + ca * (r_spout + 0.06), cy + sa * (r_spout + 0.06), z_spout + 0.01)


def _bm_add_terrace_memorial_fountain(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    mat_stone: int,
    mat_marble: int,
    mat_slate: int,
    mat_trim: int,
    mat_bronze: int,
    mat_amber: int,
    mat_aqua: int,
) -> None:
    """Triple-A West Memorial Courtyard Reflection Basin with chamfered coping, uplights & twin bronze lotus cascades."""
    cx, cy = center_xy
    rx, ry = 5.90, 3.60
    ch = 1.15
    # 8 vertices of elongated chamfered octagonal reflection pool
    verts_2d = [
        (cx - rx + ch, cy - ry),
        (cx + rx - ch, cy - ry),
        (cx + rx, cy - ry + ch),
        (cx + rx, cy + ry - ch),
        (cx + rx - ch, cy + ry),
        (cx - rx + ch, cy + ry),
        (cx - rx, cy + ry - ch),
        (cx - rx, cy - ry + ch),
    ]
    # Wet dark-slate submerged basin floor (Z=0.05) + perimeter underwater warm-amber & aqua uplight strips!
    bm_add_box(bm, (cx, cy, 0.03), (rx * 2.0 - 0.5, ry * 2.0 - 0.5, 0.06), bevel=0.0, mat_idx=mat_slate)
    for sy_u in (-1.0, 1.0):
        bm_add_box(bm, (cx, cy + sy_u * (ry - 0.55), 0.075), (rx * 2.0 - 2.6, 0.14, 0.05), bevel=0.01, mat_idx=mat_aqua)
        bm_add_box(bm, (cx, cy + sy_u * (ry - 0.85), 0.070), (rx * 2.0 - 3.2, 0.08, 0.04), bevel=0.0, mat_idx=mat_amber)
    for sx_u in (-1.0, 1.0):
        bm_add_box(bm, (cx + sx_u * (rx - 0.55), cy, 0.075), (0.14, ry * 2.0 - 2.6, 0.05), bevel=0.01, mat_idx=mat_aqua)

    # Multi-tier beveled stone & bronze coping walls along all 8 chamfered perimeter sides
    for i in range(8):
        x0, y0 = verts_2d[i]
        x1, y1 = verts_2d[(i + 1) % 8]
        dx, dy = x1 - x0, y1 - y0
        slen = math.hypot(dx, dy)
        ang = math.atan2(dy, dx)
        mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        # Base travertine plinth step
        bm_add_box(bm, (mx, my, 0.08), (slen + 0.24, 0.72, 0.16), bevel=0.03, mat_idx=mat_marble, rot_euler=(0.0, 0.0, ang))
        # Main carved stone basin wall
        bm_add_box(bm, (mx, my, 0.30), (slen + 0.12, 0.48, 0.34), bevel=0.035, mat_idx=mat_stone, rot_euler=(0.0, 0.0, ang))
        # Molded pewter-bronze coping cap
        bm_add_box(bm, (mx, my, 0.50), (slen + 0.22, 0.60, 0.09), bevel=0.025, mat_idx=mat_trim, rot_euler=(0.0, 0.0, ang))
        bm_add_box(bm_col, (mx, my, 0.28), (slen + 0.16, 0.58, 0.58), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, ang))

    # 4 Corner Sculpted Memorial Lantern Pedestals framing the reflection basin
    for lx_c, ly_c in (
        (cx - rx + ch * 0.5, cy - ry + ch * 0.5),
        (cx + rx - ch * 0.5, cy - ry + ch * 0.5),
        (cx + rx - ch * 0.5, cy + ry - ch * 0.5),
        (cx - rx + ch * 0.5, cy + ry - ch * 0.5),
    ):
        _bm_add_fountain_lantern_pier(bm, (lx_c, ly_c), 0.0, mat_marble, mat_bronze, mat_trim, mat_amber, scale=0.88)

    # Central stepped octagonal travertine & bronze memorial island pedestal (underneath the hero Jedi Master statue at Z=0.42)
    bm_add_cylinder(bm, (cx, cy, 0.14), 2.15, 2.02, 0.28, segments=8, mat_idx=mat_trim, rot_euler=(0.0, 0.0, math.pi / 8.0))
    bm_add_cylinder(bm, (cx, cy, 0.34), 1.92, 1.84, 0.16, segments=8, mat_idx=mat_marble, rot_euler=(0.0, 0.0, math.pi / 8.0))
    bm_add_torus_ring(bm, (cx, cy, 0.08), 2.38, 0.045, major_segs=36, minor_segs=12, mat_idx=mat_aqua)
    bm_add_box(bm_col, (cx, cy, 0.21), (3.8, 3.8, 0.42), bevel=0.0, mat_idx=0)

    # Twin Flanking Sculpted Bronze Lotus Cascades at X = cx ± 3.55
    for sx_f in (-1.0, 1.0):
        fx = cx + sx_f * 3.55
        fy = cy
        bm_add_torus_ring(bm, (fx, fy, 0.08), 1.28, 0.04, major_segs=32, minor_segs=10, mat_idx=mat_aqua)
        ped_p = [
            (0.68, 0.04), (0.62, 0.24), (0.36, 0.48), (0.28, 0.92),
            (0.36, 1.02), (0.86, 1.16), (0.92, 1.28), (0.84, 1.32),
            (0.24, 1.24), (0.18, 1.72), (0.24, 1.78), (0.10, 1.98), (0.03, 2.22),
        ]
        bm_add_revolved_profile(bm, (fx, fy), ped_p, segments=32, mat_idx=mat_bronze)
        bm_add_torus_ring(bm, (fx, fy, 1.29), 0.90, 0.04, major_segs=32, minor_segs=12, mat_idx=mat_trim)
        bm_add_cylinder(bm_col, (fx, fy, 1.0), 0.90, 0.35, 2.0, segments=12, mat_idx=0)
        # Catch bowl water + 8 fluted overflow waterfall ribbons + 4 spire jets landing cleanly INTO catch bowl + 4 lower rim spouts!
        _bm_add_water_pool_surface(bm_water, (fx, fy), 1.25, 0.80, segments=28, mat_idx=0)
        _bm_add_waterfall_curtain(bm_water, (fx, fy), 0.90, 1.28, 1.12, 0.33, segments=32, v_segs=8, mat_idx=1, scallop_lobes=8, scallop_amp=0.028, u_tiles=3.0, ribbon_count=8, ribbon_fill=0.46, angle_offset=0.0)
        for k_j in range(4):
            ang_j = k_j * math.pi * 0.5 + math.pi * 0.25
            ca_j, sa_j = math.cos(ang_j), math.sin(ang_j)
            # Upper spire jets arcing cleanly into the catch basin (zero rim clipping!)
            p_sp = (fx + ca_j * 0.20, fy + sa_j * 0.20, 1.74)
            p_ld = (fx + ca_j * 0.64, fy + sa_j * 0.64, 1.25)
            _bm_add_water_jet_arc(bm_water, p_sp, p_ld, apex_boost=0.14, r_start=0.020, r_end=0.032, length_segs=12, radial_segs=24, mat_idx=1)
            # Lower rim spouts arcing gracefully out into the reflection pool over the glowing aqua ring!
            p_sp2 = (fx + ca_j * 0.92, fy + sa_j * 0.92, 1.26)
            p_ld2 = (fx + ca_j * 1.36, fy + sa_j * 1.36, 0.33)
            _bm_add_water_jet_arc(bm_water, p_sp2, p_ld2, apex_boost=0.16, r_start=0.022, r_end=0.038, length_segs=12, radial_segs=24, mat_idx=1)

    # Main shimmering reflection pool surface (chamfered octagon)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 0.34, rx - 0.16, ry - 0.16, segments=48, mat_idx=0, octagonal_chamfer=0.26)


def _bm_add_tiered_fountain(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    mat_stone: int,
    mat_slate: int,
    mat_trim: int,
    mat_bronze: int,
    mat_amber: int,
    mat_aqua: int,
    radius_x: float = 4.2,
    radius_y: float = 2.8,
) -> None:
    """
    Triple-A Film-Reference Room of a Thousand Fountains Hero Monumental Fountain:
      - Chamfered octagonal stepped travertine & slate basin curb with molded bronze coping
      - 8 carved corner pier pedestals crowned with warm glowing amber Temple lanterns
      - Submerged wet dark-slate basin floor with bronze mosaic rings & glowing aqua underwater uplights
      - Monumental 3-tier carved marble & antique-bronze scalloped lotus centerpiece (48 segs)
      - 8 radial sculpted bronze scroll brackets & tubular water spouts per tier
      - 20 graceful 24-seg parabolic arching water jets + 2 shimmering 48-seg waterfall curtains
    """
    cx, cy = center_xy
    ch = min(radius_x, radius_y) * 0.38
    verts_2d = [
        (cx - radius_x + ch, cy - radius_y),
        (cx + radius_x - ch, cy - radius_y),
        (cx + radius_x, cy - radius_y + ch),
        (cx + radius_x, cy + radius_y - ch),
        (cx + radius_x - ch, cy + radius_y),
        (cx - radius_x + ch, cy + radius_y),
        (cx - radius_x, cy + radius_y - ch),
        (cx - radius_x, cy - radius_y + ch),
    ]

    # 1. Wet dark-slate submerged basin floor + sculpted submerged bronze mosaic rings & glowing aqua crystal uplights!
    bm_add_box(bm, (cx, cy, 0.03), (radius_x * 2.0 - 0.40, radius_y * 2.0 - 0.40, 0.06), bevel=0.0, mat_idx=mat_slate)
    for r_m, w_m in ((1.68, 0.08), (2.42, 0.07)):
        bm_add_torus_ring(bm, (cx, cy, 0.068), r_m, w_m * 0.45, major_segs=48, minor_segs=12, mat_idx=mat_bronze)
    # Glowing aqua-cyan underwater crystal uplight rings (inner pedestal halo + jet-impact splash halo!)
    bm_add_torus_ring(bm, (cx, cy, 0.072), 1.38, 0.042, major_segs=48, minor_segs=12, mat_idx=mat_aqua)
    bm_add_torus_ring(bm, (cx, cy, 0.072), 2.18, 0.048, major_segs=48, minor_segs=12, mat_idx=mat_aqua)
    for k_rad in range(8):
        ang_r = k_rad * math.pi * 0.25
        bm_add_box(
            bm,
            (cx + math.cos(ang_r) * 1.78, cy + math.sin(ang_r) * 1.78, 0.068),
            (0.76, 0.07, 0.035),
            bevel=0.008,
            mat_idx=mat_aqua,
            rot_euler=(0.0, 0.0, ang_r),
        )

    # 2. Multi-tier beveled chamfered octagonal travertine & bronze curb walls + carved relief panels
    for i in range(8):
        x0, y0 = verts_2d[i]
        x1, y1 = verts_2d[(i + 1) % 8]
        dx, dy = x1 - x0, y1 - y0
        slen = math.hypot(dx, dy)
        ang = math.atan2(dy, dx)
        mx, my = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        nx, ny = dy / max(1e-5, slen), -dx / max(1e-5, slen)
        # Ensure (nx, ny) points outward away from center
        if nx * (mx - cx) + ny * (my - cy) < 0.0:
            nx, ny = -nx, -ny
        # Stepped dark honed-slate outer plinth
        bm_add_box(bm, (mx, my, 0.07), (slen + 0.30, 0.78, 0.14), bevel=0.03, mat_idx=mat_slate, rot_euler=(0.0, 0.0, ang))
        # Main carved warm travertine basin curb
        bm_add_box(bm, (mx, my, 0.33), (slen + 0.14, 0.48, 0.40), bevel=0.035, mat_idx=mat_stone, rot_euler=(0.0, 0.0, ang))
        # Recessed bronze relief framing panel on exterior curb face
        if slen > 1.2:
            bm_add_box(
                bm,
                (mx + nx * 0.245, my + ny * 0.245, 0.33),
                (slen - 0.55, 0.05, 0.22),
                bevel=0.012,
                mat_idx=mat_trim,
                rot_euler=(0.0, 0.0, ang),
            )
            bm_add_box(
                bm,
                (mx + nx * 0.268, my + ny * 0.268, 0.33),
                (slen - 0.72, 0.03, 0.12),
                bevel=0.008,
                mat_idx=mat_bronze,
                rot_euler=(0.0, 0.0, ang),
            )
        # Molded overhanging double coping rim (travertine + antique bronze lip)
        bm_add_box(bm, (mx, my, 0.54), (slen + 0.24, 0.62, 0.08), bevel=0.025, mat_idx=mat_stone, rot_euler=(0.0, 0.0, ang))
        bm_add_box(bm, (mx, my, 0.595), (slen + 0.28, 0.56, 0.05), bevel=0.018, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, ang))
        # Smooth outer curb collider
        bm_add_box(bm_col, (mx, my, 0.31), (slen + 0.18, 0.58, 0.64), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, ang))

    # 3. 8 Sculpted Corner Pier Pedestals with glowing warm-amber Temple Lantern Finials
    for vx, vy in verts_2d:
        _bm_add_fountain_lantern_pier(bm, (vx, vy), 0.0, mat_stone, mat_bronze, mat_trim, mat_amber, scale=0.86)

    # 4. Monumental 3-Tier Carved Marble & Antique-Bronze Centerpiece (48 segs!)
    # Tier 0: Stepped octagonal travertine & bronze submerged plinth + fluted lower pedestal
    bm_add_cylinder(bm, (cx, cy, 0.16), 1.24, 1.14, 0.32, segments=8, mat_idx=mat_stone, rot_euler=(0.0, 0.0, math.pi / 8.0))
    bm_add_cylinder(bm, (cx, cy, 0.42), 1.06, 0.94, 0.24, segments=8, mat_idx=mat_trim, rot_euler=(0.0, 0.0, math.pi / 8.0))
    bm_add_torus_ring(bm, (cx, cy, 0.55), 0.92, 0.065, major_segs=48, minor_segs=16, mat_idx=mat_bronze)
    # Lower fluted travertine shaft (Z=0.52..1.20)
    shaft_lo = [
        (0.84, 0.52), (0.76, 0.64), (0.62, 0.80), (0.56, 1.06), (0.66, 1.20),
    ]
    bm_add_revolved_profile(bm, (cx, cy), shaft_lo, segments=48, mat_idx=mat_stone)
    for kf in range(8):
        ang_f = kf * math.pi * 0.25 + math.pi * 0.125
        bm_add_cylinder(
            bm,
            (cx + math.cos(ang_f) * 0.60, cy + math.sin(ang_f) * 0.60, 0.86),
            0.075, 0.065, 0.64, segments=24, mat_idx=mat_bronze,
        )

    # Tier 1: Grand Scalloped Lotus Catch Basin (R=1.54m, Z=1.08..1.48, 48 segs, 8 petals hugged cleanly by bronze rim!)
    bowl1_prof = [
        (0.62, 1.08, 0.00),
        (0.92, 1.16, 0.018),
        (1.32, 1.26, 0.028),
        (1.50, 1.38, 0.030),
        (1.53, 1.46, 0.026),
        (1.44, 1.48, 0.022),
        (1.34, 1.34, 0.018),
        (0.54, 1.28, 0.00),
    ]
    _bm_add_scalloped_bowl(bm, (cx, cy), bowl1_prof, segments=48, lobes=8, mat_idx=mat_stone)
    bm_add_torus_ring(bm, (cx, cy, 1.47), 1.56, 0.062, major_segs=48, minor_segs=16, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 1.26), 1.28, 0.042, major_segs=48, minor_segs=14, mat_idx=mat_trim)

    # Tier 1: 8 Sculpted Antique-Bronze Scroll Brackets + Spouts + 8 Parabolic Arching Jets into Main Pool!
    for k1 in range(8):
        ang1 = k1 * math.pi * 0.25
        tip1 = _bm_add_spout_bracket(bm, (cx, cy), ang1, 0.56, 0.72, 1.60, 1.40, mat_bronze, mat_trim)
        # Land jets cleanly on elliptical halo inside the pool (radius ~2.22m)
        land_r = 2.24 if abs(math.cos(ang1)) > 0.5 else 2.02
        p_land1 = (cx + math.cos(ang1) * land_r, cy + math.sin(ang1) * land_r, 0.36)
        _bm_add_water_jet_arc(bm_water, tip1, p_land1, apex_boost=0.22, r_start=0.030, r_end=0.055, length_segs=16, radial_segs=24, mat_idx=1)

    # Tier 2: Middle Fluted Shaft (Z=1.30..2.18) + Middle Scalloped Lotus Catch Basin (R=1.04m, Z=2.04..2.42)
    shaft_mid = [
        (0.56, 1.28), (0.48, 1.42), (0.38, 1.72), (0.36, 2.04), (0.46, 2.16),
    ]
    bm_add_revolved_profile(bm, (cx, cy), shaft_mid, segments=48, mat_idx=mat_stone)
    bm_add_torus_ring(bm, (cx, cy, 1.42), 0.50, 0.048, major_segs=36, minor_segs=14, mat_idx=mat_bronze)
    bowl2_prof = [
        (0.42, 2.02, 0.00),
        (0.70, 2.12, 0.025),
        (0.98, 2.26, 0.048),
        (1.04, 2.38, 0.052),
        (0.95, 2.41, 0.042),
        (0.84, 2.28, 0.025),
        (0.32, 2.22, 0.00),
    ]
    _bm_add_scalloped_bowl(bm, (cx, cy), bowl2_prof, segments=48, lobes=8, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 2.39), 1.00, 0.042, major_segs=48, minor_segs=16, mat_idx=mat_trim)

    # Tier 2: 8 Interlocking Offset Scroll Brackets + Spouts + 8 Parabolic Arching Jets into Tier 1 Basin!
    for k2 in range(8):
        ang2 = k2 * math.pi * 0.25 + math.pi * 0.125
        tip2 = _bm_add_spout_bracket(bm, (cx, cy), ang2, 0.36, 1.62, 1.02, 2.34, mat_bronze, mat_trim)
        p_land2 = (cx + math.cos(ang2) * 1.32, cy + math.sin(ang2) * 1.32, 1.40)
        _bm_add_water_jet_arc(bm_water, tip2, p_land2, apex_boost=0.18, r_start=0.024, r_end=0.044, length_segs=14, radial_segs=24, mat_idx=1)

    # Tier 3: Crown Lotus Chalice (R=0.52m, Z=2.84..3.06) + Carved Jedi Temple Spire Finial & Aqua Crystal Crown!
    crown_prof = [
        (0.32, 2.24), (0.24, 2.42), (0.20, 2.74), (0.34, 2.84),
        (0.52, 2.94), (0.54, 3.02), (0.46, 3.04), (0.22, 2.94),
        (0.16, 3.16), (0.22, 3.24), (0.14, 3.38), (0.08, 3.60), (0.025, 3.84),
    ]
    bm_add_revolved_profile(bm, (cx, cy), crown_prof, segments=36, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 3.02), 0.52, 0.030, major_segs=36, minor_segs=12, mat_idx=mat_trim)
    # Glowing aqua crystal medallion nested inside crown finial
    bm_add_uv_sphere(bm, (cx, cy, 3.34), 0.115, segments=24, rings=16, mat_idx=mat_aqua)
    for k3 in range(4):
        ang3 = k3 * math.pi * 0.5
        ca3, sa3 = math.cos(ang3), math.sin(ang3)
        p_sp3 = (cx + ca3 * 0.22, cy + sa3 * 0.22, 3.18)
        p_ld3 = (cx + ca3 * 0.74, cy + sa3 * 0.74, 2.34)
        _bm_add_water_jet_arc(bm_water, p_sp3, p_ld3, apex_boost=0.16, r_start=0.020, r_end=0.036, length_segs=12, radial_segs=24, mat_idx=1)

    # 5. Sculpted 3D Pool Surfaces & Shimmering 360-deg Waterfall Curtains (bm_water!)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 0.37, radius_x - 0.16, radius_y - 0.16, segments=48, mat_idx=0, octagonal_chamfer=0.38)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 1.42, 1.48, segments=48, mat_idx=0)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 2.35, 0.94, segments=48, mat_idx=0)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 2.98, 0.46, segments=32, mat_idx=0)
    # Sculpted fluted waterfall ribbons spilling between the 8 bronze scroll brackets so sculpted craftsmanship shines through!
    _bm_add_waterfall_curtain(bm_water, (cx, cy), 0.52, 2.99, 0.66, 2.34, segments=36, v_segs=8, mat_idx=1, scallop_lobes=8, scallop_amp=0.024, u_tiles=3.0, ribbon_count=8, ribbon_fill=0.46, angle_offset=math.pi * 0.125)
    _bm_add_waterfall_curtain(bm_water, (cx, cy), 1.00, 2.36, 1.18, 1.41, segments=48, v_segs=10, mat_idx=1, scallop_lobes=8, scallop_amp=0.032, u_tiles=4.0, ribbon_count=8, ribbon_fill=0.48, angle_offset=0.0)
    _bm_add_waterfall_curtain(bm_water, (cx, cy), 1.56, 1.44, 1.80, 0.36, segments=48, v_segs=10, mat_idx=1, scallop_lobes=8, scallop_amp=0.036, u_tiles=5.0, ribbon_count=8, ribbon_fill=0.48, angle_offset=math.pi * 0.125)

    # Smooth central pedestal collider (no player snagging)
    bm_add_cylinder(bm_col, (cx, cy, 1.85), 1.58, 0.52, 3.70, segments=16, mat_idx=0)


def _bm_add_healing_sanctuary_fountain(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    mat_stone: int,
    mat_slate: int,
    mat_trim: int,
    mat_bronze: int,
    mat_aqua: int,
) -> None:
    """Triple-A West Healing Sanctuary Lotus Fountain: stepped circular plinth, fluted lotus pedestal, scalloped bronze basin & 8 crystal-fed water jets."""
    cx, cy = center_xy
    # Stepped beveled circular travertine & dark-slate plinth (40 segs)
    plinth_p = [
        (1.76, 0.00), (1.74, 0.11), (1.60, 0.14), (1.58, 0.24),
        (1.42, 0.28), (1.02, 0.36), (0.76, 0.54), (0.64, 0.78), (0.78, 0.90),
    ]
    bm_add_revolved_profile(bm, (cx, cy), plinth_p, segments=40, mat_idx=mat_stone)
    bm_add_torus_ring(bm, (cx, cy, 0.13), 1.66, 0.042, major_segs=40, minor_segs=14, mat_idx=mat_trim)
    bm_add_torus_ring(bm, (cx, cy, 0.27), 1.48, 0.040, major_segs=40, minor_segs=14, mat_idx=mat_bronze)
    # 8 sculpted antique-bronze scroll ribs hugging the fluted travertine pedestal
    for kr in range(8):
        ang_r = kr * math.pi * 0.25
        _bm_add_spout_bracket(bm, (cx, cy), ang_r, 0.66, 0.34, 1.24, 0.92, mat_bronze, mat_trim)
    # Beaded antique-bronze scalloped lotus basin (40 segs, 8 petals!)
    bowl_p = [
        (0.72, 0.84, 0.00),
        (1.06, 0.92, 0.025),
        (1.38, 1.04, 0.048),
        (1.44, 1.16, 0.052),
        (1.34, 1.20, 0.042),
        (1.22, 1.06, 0.025),
        (0.42, 0.98, 0.00),
    ]
    _bm_add_scalloped_bowl(bm, (cx, cy), bowl_p, segments=40, lobes=8, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 1.18), 1.40, 0.046, major_segs=40, minor_segs=16, mat_idx=mat_trim)
    # Submerged dark-slate inner basin floor + glowing underwater aqua crystal ring
    bm_add_cylinder(bm, (cx, cy, 0.99), 1.18, 1.18, 0.04, segments=40, mat_idx=mat_slate)
    bm_add_torus_ring(bm, (cx, cy, 1.025), 0.90, 0.036, major_segs=40, minor_segs=12, mat_idx=mat_aqua)
    # Carved central crystal-fed spout spire (32 segs)
    spire_p = [
        (0.36, 0.98), (0.30, 1.14), (0.20, 1.42), (0.28, 1.62),
        (0.34, 1.72), (0.26, 1.78), (0.16, 1.94), (0.06, 2.26), (0.02, 2.42),
    ]
    bm_add_revolved_profile(bm, (cx, cy), spire_p, segments=32, mat_idx=mat_stone)
    bm_add_torus_ring(bm, (cx, cy, 1.72), 0.32, 0.034, major_segs=32, minor_segs=12, mat_idx=mat_bronze)
    bm_add_uv_sphere(bm, (cx, cy, 2.04), 0.11, segments=24, rings=16, mat_idx=mat_aqua)
    # Translucent pool surface + 8 graceful parabolic arching water jets into the glowing aqua halo!
    _bm_add_water_pool_surface(bm_water, (cx, cy), 1.11, 1.28, segments=40, mat_idx=0)
    for kj in range(8):
        ang_j = kj * math.pi * 0.25 + math.pi * 0.125
        ca_j, sa_j = math.cos(ang_j), math.sin(ang_j)
        bm_add_cylinder(
            bm,
            (cx + ca_j * 0.28, cy + sa_j * 0.28, 1.70),
            0.034, 0.024, 0.12, segments=24, mat_idx=mat_bronze,
            rot_euler=(0.0, math.radians(78.0), ang_j),
        )
        p_sp = (cx + ca_j * 0.34, cy + sa_j * 0.34, 1.71)
        p_ld = (cx + ca_j * 0.90, cy + sa_j * 0.90, 1.10)
        _bm_add_water_jet_arc(bm_water, p_sp, p_ld, apex_boost=0.18, r_start=0.020, r_end=0.038, length_segs=14, radial_segs=24, mat_idx=1)
    # Clean collider matching plinth & basin
    bm_add_cylinder(bm_col, (cx, cy, 0.62), 1.62, 1.44, 1.24, segments=16, mat_idx=0)
    bm_add_cylinder(bm_col, (cx, cy, 1.78), 0.36, 0.18, 1.12, segments=12, mat_idx=0)


def _bm_add_meditation_rotunda_fountain(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    bm_water: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    mat_stone: int,
    mat_slate: int,
    mat_trim: int,
    mat_bronze: int,
    mat_amber: int,
    mat_aqua: int,
) -> None:
    """
    Triple-A NW Meditation Rotunda Concentric Water Sanctuary:
      - Beveled bronze-capped outer basin curb (R=5.65m, 48 segs) with 8 carved glowing lantern posts
      - Recessed wet dark-slate reflection ring floor with submerged bronze mosaic & glowing cyan meditation ring
      - 2 beveled travertine & bronze stepped access bridges (South & East) onto the inner sanctuary island
      - Sculpted stepped marble inner meditation island with lotus bronze water centerpiece & arching water jets!
    """
    cx, cy = center_xy
    # 1. Outer concentric terraced curb wall (R_in=5.18, R_out=5.72, 48 segs)
    outer_curb_prof = [
        (5.90, 0.00), (5.88, 0.10), (5.72, 0.14), (5.70, 0.42),
        (5.78, 0.46), (5.76, 0.52), (5.16, 0.52), (5.14, 0.44),
        (5.18, 0.06),
    ]
    bm_add_revolved_profile(bm, (cx, cy), outer_curb_prof, segments=48, mat_idx=mat_stone, cap_bottom=False, cap_top=False)
    bm_add_torus_ring(bm, (cx, cy, 0.52), 5.46, 0.075, major_segs=48, minor_segs=16, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 0.13), 5.79, 0.045, major_segs=48, minor_segs=14, mat_idx=mat_trim)

    # 8 Carved Lantern Posts evenly arranged around outer basin rim (offset 22.5 deg from outer colonnade!)
    for kl in range(8):
        ang_l = kl * math.pi * 0.25 + math.pi * 0.125
        lx = cx + math.cos(ang_l) * 5.48
        ly = cy + math.sin(ang_l) * 5.48
        _bm_add_fountain_lantern_pier(bm, (lx, ly), 0.0, mat_stone, mat_bronze, mat_trim, mat_amber, scale=0.82)

    # 2. Recessed wet dark-slate pool ring floor + concentric bronze rings + glowing submerged cyan meditation ring!
    bm_add_cylinder(bm, (cx, cy, 0.03), 5.20, 5.20, 0.06, segments=48, mat_idx=mat_slate)
    bm_add_torus_ring(bm, (cx, cy, 0.075), 4.00, 0.042, major_segs=48, minor_segs=12, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 0.080), 4.38, 0.056, major_segs=48, minor_segs=14, mat_idx=mat_aqua)
    bm_add_torus_ring(bm, (cx, cy, 0.075), 4.76, 0.042, major_segs=48, minor_segs=12, mat_idx=mat_bronze)

    # 3. Sculpted Stepped Marble Inner Meditation Island (R=3.55m, Z=0.0..0.40, 48 segs!)
    island_prof = [
        (3.64, 0.04), (3.58, 0.34), (3.62, 0.39), (3.44, 0.42),
    ]
    bm_add_revolved_profile(bm, (cx, cy), island_prof, segments=48, mat_idx=mat_stone, cap_bottom=False, cap_top=True)
    bm_add_torus_ring(bm, (cx, cy, 0.40), 3.56, 0.055, major_segs=48, minor_segs=16, mat_idx=mat_bronze)
    # Concentric bronze & slate Jedi meditation compass inlay on island floor
    bm_add_cylinder(bm, (cx, cy, 0.424), 2.75, 2.75, 0.016, segments=48, mat_idx=mat_trim)
    bm_add_cylinder(bm, (cx, cy, 0.428), 2.58, 2.58, 0.016, segments=48, mat_idx=mat_slate)
    bm_add_cylinder(bm, (cx, cy, 0.432), 1.92, 1.92, 0.016, segments=48, mat_idx=mat_bronze)
    bm_add_cylinder(bm, (cx, cy, 0.436), 1.78, 1.78, 0.016, segments=48, mat_idx=mat_stone)
    bm_add_cylinder(bm_col, (cx, cy, 0.21), 3.60, 3.55, 0.42, segments=24, mat_idx=0)

    # 2 Walkable Beveled Travertine & Bronze Access Footbridges seated cleanly flush between inner island & outer basin curb
    for b_ang in (-math.pi * 0.5, 0.0):
        ca_b, sa_b = math.cos(b_ang), math.sin(b_ang)
        bx, by = cx + ca_b * 4.50, cy + sa_b * 4.50
        bm_add_box(bm, (bx, by, 0.40), (2.22, 1.82, 0.16), bevel=0.03, mat_idx=mat_stone, rot_euler=(0.0, 0.0, b_ang))
        bm_add_box(bm_col, (bx, by, 0.24), (2.22, 1.82, 0.48), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, b_ang))
        for side_r in (-0.88, 0.88):
            rx_b = bx - sa_b * side_r
            ry_b = by + ca_b * side_r
            bm_add_box(bm, (rx_b, ry_b, 0.53), (2.18, 0.14, 0.16), bevel=0.025, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, b_ang))

    # 4. Central Lotus Bronze Water Crown Centerpiece on the Meditation Island (Z=0.42..2.52m!)
    cen_base = [
        (1.36, 0.42), (1.30, 0.54), (1.16, 0.62), (0.72, 0.78), (0.52, 1.02),
    ]
    bm_add_revolved_profile(bm, (cx, cy), cen_base, segments=40, mat_idx=mat_stone)
    bm_add_torus_ring(bm, (cx, cy, 0.56), 1.32, 0.042, major_segs=40, minor_segs=14, mat_idx=mat_bronze)
    # Scalloped 8-petal lotus catch basin (R=1.22m, Z=0.96..1.34)
    lotus_p = [
        (0.52, 0.96, 0.00),
        (0.86, 1.06, 0.028),
        (1.18, 1.20, 0.052),
        (1.24, 1.32, 0.056),
        (1.14, 1.36, 0.044),
        (1.02, 1.22, 0.025),
        (0.32, 1.16, 0.00),
    ]
    _bm_add_scalloped_bowl(bm, (cx, cy), lotus_p, segments=40, lobes=8, mat_idx=mat_bronze)
    bm_add_torus_ring(bm, (cx, cy, 1.34), 1.20, 0.044, major_segs=40, minor_segs=16, mat_idx=mat_trim)
    bm_add_torus_ring(bm, (cx, cy, 1.19), 0.78, 0.036, major_segs=36, minor_segs=12, mat_idx=mat_aqua)
    # Bubbling Lotus Crown Spire + Aqua Crystal Finial (Z=1.16..2.54)
    crown_p = [
        (0.32, 1.16), (0.24, 1.38), (0.20, 1.72), (0.34, 1.84),
        (0.46, 1.94), (0.40, 2.00), (0.18, 1.92), (0.12, 2.16), (0.04, 2.52),
    ]
    bm_add_revolved_profile(bm, (cx, cy), crown_p, segments=32, mat_idx=mat_bronze)
    bm_add_uv_sphere(bm, (cx, cy, 2.24), 0.11, segments=24, rings=16, mat_idx=mat_aqua)
    bm_add_cylinder(bm_col, (cx, cy, 1.45), 1.24, 0.42, 2.10, segments=16, mat_idx=0)

    # 5. Sculpted 3D Water Surfaces, Arching Jets & Waterfall Veil (bm_water!)
    # Concentric annular reflection ring (R=3.54..5.20, Z=0.31)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 0.31, 5.20, segments=48, mat_idx=0, inner_rx=3.54)
    # Central lotus basin water & crown pool
    _bm_add_water_pool_surface(bm_water, (cx, cy), 1.28, 1.10, segments=40, mat_idx=0)
    _bm_add_water_pool_surface(bm_water, (cx, cy), 1.96, 0.38, segments=28, mat_idx=0)
    # Delicate fluted overflowing crown ribbons into lotus basin
    _bm_add_waterfall_curtain(bm_water, (cx, cy), 0.44, 1.96, 0.62, 1.27, segments=36, v_segs=8, mat_idx=1, scallop_lobes=8, scallop_amp=0.025, u_tiles=3.0, ribbon_count=8, ribbon_fill=0.45, angle_offset=0.0)
    # 8 graceful arching jets from central spire into lotus catch basin
    for kj in range(8):
        ang_j = kj * math.pi * 0.25 + math.pi * 0.125
        ca_j, sa_j = math.cos(ang_j), math.sin(ang_j)
        _bm_add_water_jet_arc(
            bm_water,
            (cx + ca_j * 0.24, cy + sa_j * 0.24, 1.88),
            (cx + ca_j * 0.86, cy + sa_j * 0.86, 1.27),
            apex_boost=0.18, r_start=0.020, r_end=0.036, length_segs=14, radial_segs=24, mat_idx=1,
        )
    # 8 perimeter bronze island-rim spouts arcing gracefully outward into the concentric reflection ring (clear of South/East bridges!)
    for kp in range(8):
        ang_p = kp * math.pi * 0.25 + math.pi * 0.125
        ca_p, sa_p = math.cos(ang_p), math.sin(ang_p)
        bm_add_cylinder(
            bm,
            (cx + ca_p * 3.58, cy + sa_p * 3.58, 0.44),
            0.055, 0.042, 0.20, segments=24, mat_idx=mat_bronze,
            rot_euler=(0.0, math.radians(74.0), ang_p),
        )
        _bm_add_water_jet_arc(
            bm_water,
            (cx + ca_p * 3.66, cy + sa_p * 3.66, 0.46),
            (cx + ca_p * 4.38, cy + sa_p * 4.38, 0.30),
            apex_boost=0.22, r_start=0.024, r_end=0.044, length_segs=14, radial_segs=24, mat_idx=1,
        )


def build_east_training(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 6: East Wing (Training Dojo, Thousand Fountains & SE Guardhouse) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["marble_cream"],     # 0  Warm travertine floors & arches
        mats["slate_floor"],      # 1  Dark honed slate accent decks
        mats["monolithic_warm"],  # 2  Warm monolithic stone walls
        mats["bronze_gold"],      # 3  Dark brushed pewter-bronze trim
        mats["antique_bronze"],   # 4  Antique bronze fountains & training ring
        mats["red_marble"],       # 5  Crimson porphyry column shafts
        mats["dark_steel"],       # 6  Dark gunmetal rails & weapon racks
        mats["sconce_amber"],     # 7  Warm glowing amber wall sconces
        mats["fountain_water"],   # 8  Translucent turquoise reflection pools
        mats["cloister_stone"],   # 9  Dark basalt SE Guardhouse stonework
        mats["crimson_carpet"],   # 10 Sparring ring crimson inlay
        mats["fountain_uplight_aqua"],  # 11 Underwater aqua crystal uplights
    ]

    bm_arch = bmesh.new()
    bm_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()
    bm_water = bmesh.new()

    # --- A. Saber Training Dojo (X=[44,72], Y=[-18,18], Z=[0,13.5]) ---
    bm_add_box(bm_arch, (58.0, 0.0, -0.35), (28.6, 36.6, 0.70), bevel=0.02, mat_idx=1)
    bm_add_box(bm_col, (58.0, 0.0, -0.35), (28.6, 36.6, 0.70), bevel=0.0, mat_idx=0)
    # Recessed circular bronze-trimmed dueling arena at (58, 0)
    bm_add_cylinder(bm_arch, (58.0, 0.0, 0.012), 7.2, 7.2, 0.024, segments=48, mat_idx=3)
    bm_add_cylinder(bm_arch, (58.0, 0.0, 0.018), 6.6, 6.6, 0.024, segments=48, mat_idx=0)
    bm_add_cylinder(bm_arch, (58.0, 0.0, 0.024), 4.1, 4.1, 0.024, segments=48, mat_idx=10)
    bm_add_cylinder(bm_arch, (58.0, 0.0, 0.028), 3.7, 3.7, 0.024, segments=48, mat_idx=0)
    # Overhead suspended bronze training ring (36 segs, Z=7.6)
    bm_add_torus_ring(bm_arch, (58.0, 0.0, 7.6), 6.4, 0.24, major_segs=48, minor_segs=24, mat_idx=4)
    bm_add_torus_ring(bm_arch, (58.0, 0.0, 7.95), 4.2, 0.16, major_segs=36, minor_segs=24, mat_idx=3)
    for k in range(8):
        ang = k * math.pi * 0.25 + math.pi * 0.125
        cx_p = 58.0 + math.cos(ang) * 9.8
        cy_p = math.sin(ang) * 9.8
        bm_add_revolved_profile(bm_arch, (cx_p, cy_p), [(0.82, 0.0), (0.76, 0.45), (0.58, 0.95), (0.52, 4.2), (0.68, 4.6)], segments=28, mat_idx=3)
        bm_add_cylinder(bm_arch, (cx_p, cy_p, 8.85), 0.48, 0.44, 8.5, segments=28, mat_idx=5)
        bm_add_cylinder(bm_arch, (cx_p, cy_p, 12.8), 0.68, 0.82, 0.65, segments=28, mat_idx=3)
        bm_add_cylinder(bm_col, (cx_p, cy_p, 6.5), 0.68, 0.56, 13.0, segments=12, mat_idx=0)
        # Warm amber sconce on inward column face
        bm_add_cylinder(bm_arch, (cx_p - math.cos(ang) * 0.62, cy_p - math.sin(ang) * 0.62, 3.2), 0.07, 0.14, 0.28, segments=24, mat_idx=7)

    # Upper perimeter catwalk (Z=4.60) along North, South, and West walls of Dojo + dual stairs
    bm_add_box(bm_arch, (58.0, 15.8, 4.40), (28.0, 4.4, 0.40), bevel=0.04, mat_idx=2)
    bm_add_box(bm_col, (58.0, 15.8, 4.40), (28.0, 4.4, 0.40), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (58.0, -15.8, 4.40), (28.0, 4.4, 0.40), bevel=0.04, mat_idx=2)
    bm_add_box(bm_col, (58.0, -15.8, 4.40), (28.0, 4.4, 0.40), bevel=0.0, mat_idx=0)
    for sy_b in (-1.0, 1.0):
        # Balustrades along inner catwalk edges — cleanly SPLIT around top stair landings X=[59.35, 63.05]!
        for bx0, bx1 in ((44.30, 59.35), (63.05, 71.70)):
            bm_add_box(bm_arch, (0.5 * (bx0 + bx1), sy_b * 13.68, 5.05), (bx1 - bx0, 0.24, 0.90), bevel=0.03, mat_idx=3)
            bm_add_box(bm_col, (0.5 * (bx0 + bx1), sy_b * 13.68, 5.05), (bx1 - bx0, 0.28, 0.96), bevel=0.0, mat_idx=0)
        # Sculpted bronze newel posts framing the open top landing portal onto the catwalk
        for nx_p in (59.35, 63.05):
            bm_add_box(bm_arch, (nx_p, sy_b * 13.68, 5.10), (0.36, 0.36, 1.04), bevel=0.035, mat_idx=4)
            bm_add_box(bm_arch, (nx_p, sy_b * 13.68, 5.65), (0.42, 0.42, 0.08), bevel=0.02, mat_idx=3)
        # Grand stairs from ground (X=51.0, Y=±12.2, Z=0) up to catwalk landing (X=59.5..63.0, Z=4.60)
        bm_add_stair_flight(bm_st_vis, bm_st_col, (51.0, sy_b * 12.2, 0.0), (59.5, sy_b * 12.2, 4.60), width=2.4, step_count=16, mat_tread=0, mat_trim=3, add_balustrades=True)
        # Generous landing slab covering full stair width (Y=±[10.8, 14.5]) + finished East & inner guardrails
        bm_add_box(bm_arch, (61.2, sy_b * 12.65, 4.40), (3.6, 3.7, 0.40), bevel=0.03, mat_idx=2)
        bm_add_box(bm_col, (61.2, sy_b * 12.65, 4.40), (3.6, 3.7, 0.40), bevel=0.0, mat_idx=0)
        bm_add_box(bm_arch, (62.90, sy_b * 12.25, 5.05), (0.24, 2.8, 0.90), bevel=0.03, mat_idx=3)
        bm_add_box(bm_col, (62.90, sy_b * 12.25, 5.05), (0.28, 2.8, 0.96), bevel=0.0, mat_idx=0)
        bm_add_box(bm_arch, (61.2, sy_b * 10.88, 5.05), (3.5, 0.24, 0.90), bevel=0.03, mat_idx=3)
        bm_add_box(bm_col, (61.2, sy_b * 10.88, 5.05), (3.5, 0.28, 0.96), bevel=0.0, mat_idx=0)

    # 2 Partitioned East Sparring Alcoves (X=[64,72]) with grounded pillared archways & low cover barriers
    for py_part in (-6.0, 6.0):
        bm_add_box(bm_arch, (68.0, py_part, 2.4), (7.6, 0.65, 4.8), bevel=0.05, mat_idx=2)
        bm_add_box(bm_col, (68.0, py_part, 2.4), (7.6, 0.65, 4.8), bevel=0.0, mat_idx=0)
        # Bronze pilaster cap & plinth finishing the exposed West edge of each partition wall
        bm_add_box(bm_arch, (64.22, py_part, 2.4), (0.28, 0.80, 4.86), bevel=0.03, mat_idx=3)
        bm_add_box(bm_arch, (64.22, py_part, 0.18), (0.44, 0.94, 0.36), bevel=0.03, mat_idx=3)
    for ay_gap, w_gap in ((-11.0, 3.8), (0.0, 4.4), (11.0, 3.8)):
        bm_add_arch_rib(bm_arch, (64.4, ay_gap, 3.1), w_gap, 1.4, 0.62, 0.34, axis="Y", segments=24, mat_idx=3)
        for s_leg in (-1.0, 1.0):
            y_leg = ay_gap + s_leg * (w_gap * 0.5)
            # Solid grounded stone pier + bronze plinth & capital supporting each arch leg
            bm_add_box(bm_arch, (64.4, y_leg, 1.55), (0.64, 0.38, 3.10), bevel=0.03, mat_idx=2)
            bm_add_box(bm_arch, (64.4, y_leg, 0.16), (0.82, 0.56, 0.32), bevel=0.03, mat_idx=3)
            bm_add_box(bm_arch, (64.4, y_leg, 3.06), (0.80, 0.52, 0.24), bevel=0.03, mat_idx=3)
            bm_add_box(bm_col, (64.4, y_leg, 1.60), (0.68, 0.44, 3.20), bevel=0.0, mat_idx=0)
    for y_low in (-8.8, 8.8):
        bm_add_box(bm_arch, (67.2, y_low, 0.55), (0.50, 2.8, 1.10), bevel=0.04, mat_idx=0)
        bm_add_box(bm_col, (67.2, y_low, 0.55), (0.56, 2.85, 1.12), bevel=0.0, mat_idx=0)

    # Dojo Perimeter Walls & Ceiling
    # West wall (X=44.0): matches Archives portal Y=[-2.0, +2.0], Z=[0, 4.15]
    for y0, y1 in ((-18.4, -2.0), (2.0, 18.4)):
        bm_add_box(bm_arch, (44.35, 0.5 * (y0 + y1), 6.75), (0.70, y1 - y0, 13.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (44.35, 0.5 * (y0 + y1), 6.75), (0.70, y1 - y0, 13.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (44.35, 0.0, 8.825), (0.70, 4.1, 9.35), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (44.35, 0.0, 8.825), (0.70, 4.1, 9.35), bevel=0.0, mat_idx=0)
    # East wall (X=72.0 -> post-shift X=78.0): Portal 1 into Starfighter Hangar Bay Y=[-2.3, +2.3], Z=[0.0, 4.5]
    for y0, y1 in ((-18.4, -2.3), (2.3, 18.4)):
        bm_add_box(bm_arch, (72.35, 0.5 * (y0 + y1), 6.75), (0.70, y1 - y0, 13.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (72.35, 0.5 * (y0 + y1), 6.75), (0.70, y1 - y0, 13.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (72.35, 0.0, 9.00), (0.70, 4.7, 9.00), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (72.35, 0.0, 9.00), (0.70, 4.7, 9.00), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(
        bm_arch, bm_col, (72.0, 0.0, 0.0),
        width=4.6, height=4.5, wall_thick=0.76, normal_axis="X",
        mat_stone=2, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
    )
    # North wall (Y=18.0): open X=[48.0, 52.0], Z=[0, 4.15] into Fountains Wing
    for x0, x1 in ((44.0, 48.0), (52.0, 72.4)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), 18.35, 6.75), (x1 - x0, 0.70, 13.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (0.5 * (x0 + x1), 18.35, 6.75), (x1 - x0, 0.70, 13.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (50.0, 18.35, 8.825), (4.1, 0.70, 9.35), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (50.0, 18.35, 8.825), (4.1, 0.70, 9.35), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(bm_arch, bm_col, (50.0, 18.0, 0.0), width=4.0, height=4.15, wall_thick=0.76, normal_axis="Y", mat_stone=2, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True, max_top_z=4.16)
    # South wall (Y=-18.0): open X=[45.0, 49.0], Z=[0, 4.15] into SE Guardhouse bend
    for x0, x1 in ((44.0, 45.0), (49.0, 72.4)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), -18.35, 6.75), (x1 - x0, 0.70, 13.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (0.5 * (x0 + x1), -18.35, 6.75), (x1 - x0, 0.70, 13.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (47.0, -18.35, 8.825), (4.1, 0.70, 9.35), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (47.0, -18.35, 8.825), (4.1, 0.70, 9.35), bevel=0.0, mat_idx=0)
    # Dojo coffered ceiling
    bm_add_box(bm_arch, (58.0, 0.0, 13.6), (29.2, 37.2, 0.70), bevel=0.0, mat_idx=2)
    for ry_d in (-12.0, -4.0, 4.0, 12.0):
        bm_add_box(bm_arch, (58.0, ry_d, 13.1), (28.2, 0.65, 0.65), bevel=0.04, mat_idx=3)

    # --- B. Room of a Thousand Fountains Annex & Study Cells (X=[14,54], Y=[18,42], Z=[0,11.5]) ---
    bm_add_box(bm_arch, (34.0, 30.0, -0.35), (40.6, 24.6, 0.70), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (34.0, 30.0, -0.35), (40.6, 24.6, 0.70), bevel=0.0, mat_idx=0)
    # 2 Triple-A Film-Reference Monumental Tiered Fountains with lantern piers, scalloped lotus basins, waterfall curtains & arching jets!
    _bm_add_tiered_fountain(
        bm_arch, bm_col, bm_water, (25.5, 26.0),
        mat_stone=0, mat_slate=1, mat_trim=3, mat_bronze=4, mat_amber=7, mat_aqua=11,
        radius_x=4.2, radius_y=2.8,
    )
    _bm_add_tiered_fountain(
        bm_arch, bm_col, bm_water, (42.5, 26.0),
        mat_stone=0, mat_slate=1, mat_trim=3, mat_bronze=4, mat_amber=7, mat_aqua=11,
        radius_x=4.2, radius_y=2.8,
    )
    # NE Upper Mezzanine (X=[14.0, 19.5], Y=[18.2, 26.5], Z=4.60) linking Grand Hall NE balcony
    bm_add_box(bm_arch, (16.75, 22.35, 4.40), (5.5, 8.3, 0.40), bevel=0.04, mat_idx=2)
    bm_add_box(bm_col, (16.75, 22.35, 4.40), (5.5, 8.3, 0.40), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (19.42, 22.35, 5.05), (0.24, 8.1, 0.90), bevel=0.03, mat_idx=3)
    bm_add_box(bm_col, (19.42, 22.35, 5.05), (0.28, 8.1, 0.96), bevel=0.0, mat_idx=0)
    # North edge return balustrade West of stairwell opening (X=[14.0, 16.35])
    bm_add_box(bm_arch, (15.175, 26.42, 5.05), (2.35, 0.24, 0.90), bevel=0.03, mat_idx=3)
    bm_add_box(bm_col, (15.175, 26.42, 5.05), (2.35, 0.28, 0.96), bevel=0.0, mat_idx=0)
    bm_add_stair_flight(bm_st_vis, bm_st_col, (17.8, 34.5, 0.0), (17.8, 26.5, 4.60), width=2.4, step_count=16, mat_tread=0, mat_trim=3, add_balustrades=True)
    # 3 Interconnected Monastic Study Chambers along Y=[32, 42]
    for sx_w in (27.0, 40.0):
        for y0, y1 in ((32.0, 35.4), (38.6, 42.0)):
            bm_add_box(bm_arch, (sx_w, 0.5 * (y0 + y1), 3.0), (0.58, y1 - y0, 6.0), bevel=0.04, mat_idx=2)
            bm_add_box(bm_col, (sx_w, 0.5 * (y0 + y1), 3.0), (0.62, y1 - y0, 6.0), bevel=0.0, mat_idx=0)
        bm_add_arch_rib(bm_arch, (sx_w, 37.0, 3.0), 3.2, 1.3, 0.58, 0.34, axis="Y", segments=24, mat_idx=3)
    # Study-chamber South colonnade wall (Y=32.2): cleanly OPEN across X=[15.6, 19.9] for the NE Mezzanine Stairwell!
    for x0, x1 in ((14.0, 15.6), (19.9, 20.5), (23.7, 32.0), (35.2, 45.2), (48.4, 54.0)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), 32.2, 3.0), (x1 - x0, 0.58, 6.0), bevel=0.04, mat_idx=2)
        bm_add_box(bm_col, (0.5 * (x0 + x1), 32.2, 3.0), (x1 - x0, 0.62, 6.0), bevel=0.0, mat_idx=0)
    # Monumental Carved Stairwell Gallery Portal Arch framing the NE Mezzanine Stair at Y=32.2 (X=[15.6, 19.9], clear headroom >= 4.85m!)
    for px_st in (15.60, 19.90):
        bm_add_box(bm_arch, (px_st, 32.2, 2.35), (0.56, 0.88, 4.70), bevel=0.04, mat_idx=0)
        bm_add_box(bm_arch, (px_st, 32.2, 0.24), (0.74, 1.06, 0.48), bevel=0.035, mat_idx=3)
        bm_add_box(bm_arch, (px_st, 32.2, 4.62), (0.72, 1.04, 0.26), bevel=0.03, mat_idx=3)
        bm_add_box(bm_arch, (px_st, 32.2, 2.45), (0.20, 0.96, 3.90), bevel=0.02, mat_idx=4)
        bm_add_box(bm_col, (px_st, 32.2, 2.35), (0.60, 0.92, 4.70), bevel=0.0, mat_idx=0)
        # Warm glowing amber wall sconce on North & South faces of each portal pilaster
        for sy_sc in (-0.54, 0.54):
            bm_add_cylinder(bm_arch, (px_st, 32.2 + sy_sc, 3.15), 0.06, 0.12, 0.28, segments=24, mat_idx=7)
            bm_add_cylinder(bm_arch, (px_st, 32.2 + sy_sc, 2.95), 0.09, 0.05, 0.14, segments=24, mat_idx=4)
    # Double-layered sculpted Temple arch spanning 4.30m cleanly high over the stairwell (spring Z=4.65 -> crown Z=6.30!)
    bm_add_arch_rib(bm_arch, (17.75, 32.2, 4.65), 4.30, 1.65, 0.84, 0.34, axis="X", segments=28, mat_idx=3)
    bm_add_arch_rib(bm_arch, (17.75, 32.2, 4.65), 4.82, 1.92, 0.68, 0.24, axis="X", segments=28, mat_idx=0)
    bm_add_box(bm_arch, (17.75, 32.2, 6.72), (5.20, 0.86, 0.36), bevel=0.04, mat_idx=3)
    bm_add_box(bm_arch, (17.75, 32.2, 6.38), (0.48, 0.94, 0.52), bevel=0.03, mat_idx=4)
    for ax_s in (22.1, 33.6, 46.8):
        bm_add_arch_rib(bm_arch, (ax_s, 32.2, 3.0), 3.2, 1.3, 0.68, 0.34, axis="X", segments=24, mat_idx=3)
        bm_add_box(bm_arch, (ax_s, 32.2, 4.95), (3.3, 0.58, 2.1), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (ax_s, 32.2, 4.95), (3.3, 0.62, 2.1), bevel=0.0, mat_idx=0)
    # Fountains Perimeter Walls (West X=14 open for Grand Hall NE ground & balcony portals!)
    for y0, y1 in ((18.0, 19.2), (23.0, 42.4)):
        bm_add_box(bm_arch, (13.65, 0.5 * (y0 + y1), 5.75), (0.70, y1 - y0, 11.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (13.65, 0.5 * (y0 + y1), 5.75), (0.70, y1 - y0, 11.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (13.65, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (13.65, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (13.65, 21.1, 10.05), (0.70, 3.85, 2.90), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (13.65, 21.1, 10.05), (0.70, 3.85, 2.90), bevel=0.0, mat_idx=0)
    # North & East walls + South wall (matching Archives X=23.5, 35.5 & Dojo X=50.0)
    bm_add_box(bm_arch, (34.0, 42.35, 5.75), (40.8, 0.70, 11.5), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (34.0, 42.35, 5.75), (40.8, 0.70, 11.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (54.35, 30.0, 5.75), (0.70, 24.8, 11.5), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (54.35, 30.0, 5.75), (0.70, 24.8, 11.5), bevel=0.0, mat_idx=0)
    # Ceiling slab over Fountains Annex
    bm_add_box(bm_arch, (34.0, 30.0, 11.6), (41.2, 25.0, 0.65), bevel=0.0, mat_idx=2)
    for px_f in (20.5, 34.0, 47.5):
        bm_add_box(bm_arch, (px_f, 26.0, 11.1), (0.55, 24.0, 0.55), bevel=0.04, mat_idx=3)
    # Warm bronze colonnade wall sconces framing the fountains
    for sx_sc in (21.0, 28.0, 34.0, 40.0, 47.0):
        bm_add_cylinder(bm_arch, (sx_sc, 41.8, 3.3), 0.08, 0.16, 0.30, segments=24, mat_idx=7)

    # --- C. SE Guardhouse & Armory Corridor (X=[14,50], Y=[-37.2,-18.0], Z=[0,6.2], shifted +6 X -> [20,56]) ---
    bm_add_box(bm_arch, (32.0, -27.6, -0.35), (36.6, 19.6, 0.70), bevel=0.02, mat_idx=9)
    bm_add_box(bm_col, (32.0, -27.6, -0.35), (36.6, 19.6, 0.70), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (32.0, -27.6, 6.2), (36.8, 19.8, 0.60), bevel=0.0, mat_idx=9)
    # South wall strictly at Y=-37.2 — open 3.6m exterior portal at X=[33.7, 37.3] (shifted X=41.5!) into East Promenade!
    for x0_s, x1_s in ((13.6, 33.7), (37.3, 50.4)):
        bm_add_box(bm_arch, (0.5 * (x0_s + x1_s), -37.2, 3.1), (x1_s - x0_s, 0.68, 6.2), bevel=0.02, mat_idx=9)
        bm_add_box(bm_col, (0.5 * (x0_s + x1_s), -37.2, 3.1), (x1_s - x0_s, 0.68, 6.2), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (35.5, -37.2, 5.175), (3.7, 0.68, 2.05), bevel=0.02, mat_idx=9)
    bm_add_box(bm_col, (35.5, -37.2, 5.175), (3.7, 0.68, 2.05), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(bm_arch, bm_col, (35.5, -37.2, 0.0), width=3.6, height=4.15, wall_thick=0.72, normal_axis="Y", mat_stone=2, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True)
    # East closure wall (X=50.0 -> post-shift X=56.0): Portal 2 into SE Hangar Access Corridor Y=[-26.5, -22.5], Z=[0.0, 4.15]
    for y0, y1 in ((-37.5, -26.5), (-22.5, -17.7)):
        bm_add_box(bm_arch, (50.35, 0.5 * (y0 + y1), 3.1), (0.70, y1 - y0, 6.2), bevel=0.02, mat_idx=9)
        bm_add_box(bm_col, (50.35, 0.5 * (y0 + y1), 3.1), (0.70, y1 - y0, 6.2), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (50.35, -24.5, 5.175), (0.70, 4.1, 2.05), bevel=0.02, mat_idx=9)
    bm_add_box(bm_col, (50.35, -24.5, 5.175), (0.70, 4.1, 2.05), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(
        bm_arch, bm_col, (50.0, -24.5, 0.0),
        width=4.0, height=4.15, wall_thick=0.76, normal_axis="X",
        mat_stone=2, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True,
    )
    # Tactical half-cover walls & armory weapon racks along extended guardhouse corridor
    for cx_g in (20.5, 27.5, 39.5):
        bm_add_box(bm_arch, (cx_g, -24.5, 0.56), (0.48, 2.8, 1.12), bevel=0.04, mat_idx=3)
        bm_add_box(bm_col, (cx_g, -24.5, 0.56), (0.54, 2.86, 1.15), bevel=0.0, mat_idx=0)
    for cx_g2 in (24.0, 31.5, 42.5):
        bm_add_box(bm_arch, (cx_g2, -32.2, 0.56), (0.48, 2.8, 1.12), bevel=0.04, mat_idx=3)
        bm_add_box(bm_col, (cx_g2, -32.2, 0.56), (0.54, 2.86, 1.15), bevel=0.0, mat_idx=0)
    for rx_a in (18.0, 25.0, 32.0, 42.0):
        bm_add_box(bm_arch, (rx_a, -36.55, 1.35), (2.4, 0.52, 2.7), bevel=0.04, mat_idx=6)
        bm_add_box(bm_col, (rx_a, -36.55, 1.35), (2.45, 0.58, 2.7), bevel=0.0, mat_idx=0)
        bm_add_cylinder(bm_arch, (rx_a, -36.25, 2.85), 0.06, 0.12, 0.24, segments=24, mat_idx=7)

    apply_box_uv(bm_arch, 0.22)
    apply_box_uv(bm_st_vis, 0.28)
    finalize_bmesh_object("EastWing_Architecture", bm_arch, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("EastWing_Architecture-colonly", bm_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("EastWing_Stairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("EastWing_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object(
        "EastWing_FountainWater",
        bm_water,
        materials=[mats["fountain_water"], mats["fountain_water_cascade"]],
        smooth_angle_deg=180.0,
        uv_scale=None,
    )
    shift_scene_meshes(DX_EAST, 0.0, 0.0)
    return export_glb(ENV_DIR / "temple_east_training.glb")


# =============================================================================
# Zone 7: West Wing — Healing Halls, NW Reflection Rotunda & SW Shadow Gallery
# =============================================================================


def build_west_sanctum(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 7: West Wing (Healing Halls, NW Reflection Rotunda & SW Shadow Gallery) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["marble_cream"],     # 0  Warm travertine sanctuary floors & plinths
        mats["slate_floor"],      # 1  Dark slate cloister floors
        mats["monolithic_warm"],  # 2  Tranquil warm stone walls
        mats["bronze_gold"],      # 3  Dark brushed pewter-bronze trim
        mats["antique_bronze"],   # 4  Antique bronze accents
        mats["cloister_stone"],   # 5  Dark basalt SW Shadow Gallery & Initiates' Cloister
        mats["dark_steel"],       # 6  Dark gunmetal rails & stairwell frames
        mats["sconce_amber"],     # 7  Warm glowing amber sconces
        mats["fountain_water"],   # 8  Serene reflection basin ring
        mats["vault_obsidian"],   # 9  Pitch-black transition down into Black Vault
        mats["fountain_uplight_aqua"],  # 10 Underwater aqua crystal uplights
    ]

    bm_arch = bmesh.new()
    bm_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()
    bm_water = bmesh.new()

    # --- A. West Sanctum: Healing Halls & Initiates' Cloister (X=[-72,-42], Y=[-18,18], Z=[0,12.0]) ---
    # Split floor around the NW Black Vault descent cutout X=[-55.6, -51.4], Y=[-10.0, 2.0]!
    floor_patches = [
        ((-63.8, 0.0, -0.35), (16.4, 36.6, 0.70), 0),    # West strip [-72, -55.6]
        ((-46.7, 0.0, -0.35), (9.4, 36.6, 0.70), 0),     # East strip [-51.4, -42]
        ((-53.5, 10.0, -0.35), (4.2, 16.0, 0.70), 0),    # North of shaft [2.0, 18.0]
        ((-53.5, -14.0, -0.35), (4.2, 8.0, 0.70), 5),    # South of shaft [-18.0, -10.0]
    ]
    for c_pos, s_sz, mi in floor_patches:
        bm_add_box(bm_arch, c_pos, s_sz, bevel=0.02, mat_idx=mi)
        bm_add_box(bm_col, c_pos, s_sz, bevel=0.0, mat_idx=0)

    # Monumental West descent stairwell into the pitch-black Black Vault (X=[-55.5,-51.5], Y=2.0 -> -10.0, Z=0.0 -> -6.8)
    bm_add_stair_flight(bm_st_vis, bm_st_col, (-53.5, -10.0, -6.8), (-53.5, 2.0, 0.0), width=4.0, step_count=24, mat_tread=9, mat_trim=6, add_balustrades=True, balustrade_height=1.05, balustrade_thick=0.28)
    # Dark obsidian stairwell side walls enclosing descent to prevent light bleed
    for sx_st in (-55.7, -51.3):
        bm_add_box(bm_arch, (sx_st, -4.0, 1.35), (0.36, 12.6, 2.70), bevel=0.03, mat_idx=5)
        bm_add_box(bm_col, (sx_st, -4.0, 1.35), (0.40, 12.6, 2.70), bevel=0.0, mat_idx=0)

    # North Healing Sanctuary (Y=[2,18]): arched bays, curved treatment plinths & tranquil stone columns
    for cx_h in (-66.0, -60.0, -48.0):
        for cy_h in (6.5, 13.5):
            bm_add_cylinder(bm_arch, (cx_h, cy_h, 5.8), 0.44, 0.38, 11.6, segments=24, mat_idx=2)
            bm_add_revolved_profile(bm_arch, (cx_h, cy_h), [(0.62, 0.0), (0.56, 0.36), (0.45, 0.65)], segments=24, mat_idx=3)
            bm_add_cylinder(bm_col, (cx_h, cy_h, 5.8), 0.50, 0.42, 11.6, segments=12, mat_idx=0)
    # 2 Triple-A Sculpted Lotus Healing Sanctuary Fountains (-63.0, 10.0) and (-56.0, 10.0)
    for hx_p in (-63.0, -56.0):
        _bm_add_healing_sanctuary_fountain(
            bm_arch, bm_col, bm_water, (hx_p, 10.0),
            mat_stone=0, mat_slate=1, mat_trim=3, mat_bronze=4, mat_aqua=10,
        )
    # Partition dividing North Healing Sanctuary from South Initiates' Cloister (open central arches)
    for x0, x1 in ((-72.0, -62.5), (-58.5, -55.7), (-51.3, -46.8), (-43.2, -42.0)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), 2.0, 2.8), (x1 - x0, 0.62, 5.6), bevel=0.04, mat_idx=2)
        bm_add_box(bm_col, (0.5 * (x0 + x1), 2.0, 2.8), (x1 - x0, 0.66, 5.6), bevel=0.0, mat_idx=0)
    # Warm sconces in Healing Sanctuary only (South stays brooding!)
    for sx_hs in (-68.0, -62.0, -56.0, -48.0):
        bm_add_cylinder(bm_arch, (sx_hs, 17.5, 3.2), 0.08, 0.16, 0.28, segments=24, mat_idx=7)

    # South Initiates' Cloister cross-corridors & low stone benches
    for px_c, py_c in ((-64.5, -8.5), (-60.5, -13.5), (-47.2, -10.5)):
        bm_add_box(bm_arch, (px_c, py_c, 2.5), (0.72, 3.4, 5.0), bevel=0.05, mat_idx=5)
        bm_add_box(bm_col, (px_c, py_c, 2.5), (0.76, 3.45, 5.0), bevel=0.0, mat_idx=0)

    # West Sanctum Perimeter Walls & Ceiling
    # East wall (X=-42.0) matching Dark Cloisters portals Y=[-14.2,-11.8], [-7.7,-5.3]
    for y0, y1 in ((-18.4, -14.2), (-11.8, -7.7), (-5.3, 18.4)):
        bm_add_box(bm_arch, (-42.35, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.02, mat_idx=5)
        bm_add_box(bm_col, (-42.35, 0.5 * (y0 + y1), 6.0), (0.70, y1 - y0, 12.0), bevel=0.0, mat_idx=0)
    for ay_w in (-13.0, -6.5):
        bm_add_box(bm_arch, (-42.35, ay_w, 8.075), (0.70, 2.5, 7.85), bevel=0.02, mat_idx=5)
        bm_add_box(bm_col, (-42.35, ay_w, 8.075), (0.70, 2.5, 7.85), bevel=0.0, mat_idx=0)
    # West solid wall (X=-72.0)
    bm_add_box(bm_arch, (-72.35, 0.0, 6.0), (0.70, 36.8, 12.0), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-72.35, 0.0, 6.0), (0.70, 36.8, 12.0), bevel=0.0, mat_idx=0)
    # North wall (Y=18.0): open X=[-50.0,-46.0] into NW Reflection Cloister
    for x0, x1 in ((-72.4, -50.0), (-46.0, -42.0)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), 18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (0.5 * (x0 + x1), 18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-48.0, 18.35, 8.075), (4.1, 0.70, 7.85), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-48.0, 18.35, 8.075), (4.1, 0.70, 7.85), bevel=0.0, mat_idx=0)
    # South wall (Y=-18.0): open X=[-49.0,-45.0] into SW Shadow Gallery
    for x0, x1 in ((-72.4, -49.0), (-45.0, -42.0)):
        bm_add_box(bm_arch, (0.5 * (x0 + x1), -18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.02, mat_idx=5)
        bm_add_box(bm_col, (0.5 * (x0 + x1), -18.35, 6.0), (x1 - x0, 0.70, 12.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-47.0, -18.35, 8.075), (4.1, 0.70, 7.85), bevel=0.02, mat_idx=5)
    bm_add_box(bm_col, (-47.0, -18.35, 8.075), (4.1, 0.70, 7.85), bevel=0.0, mat_idx=0)
    # Ceiling
    bm_add_box(bm_arch, (-57.0, 0.0, 12.1), (31.2, 37.2, 0.70), bevel=0.0, mat_idx=2)

    # --- B. NW Reflection Cloister & Meditation Rotunda (X=[-54,-14], Y=[18,42], Z=[0,11.5]) ---
    bm_add_box(bm_arch, (-34.0, 30.0, -0.35), (40.6, 24.6, 0.70), bevel=0.02, mat_idx=1)
    bm_add_box(bm_col, (-34.0, 30.0, -0.35), (40.6, 24.6, 0.70), bevel=0.0, mat_idx=0)
    # Stair descending North from Map Room vestibule threshold (-28, 18.68, 1.82) -> (-28, 22.88, 0.0)
    # Flush with MapRoom North wall (Y=18.70) -> ZERO wall-sill ledge, ZERO pit gap!
    bm_add_stair_flight(bm_st_vis, bm_st_col, (-28.0, 22.88, 0.0), (-28.0, 18.68, 1.82), width=2.8, step_count=8, mat_tread=0, mat_trim=3, add_balustrades=True)
    # NW Upper Mezzanine (X=[-19.5, -14.0], Y=[18.2, 26.5], Z=4.60) linking Grand Hall NW balcony
    bm_add_box(bm_arch, (-16.75, 22.35, 4.40), (5.5, 8.3, 0.40), bevel=0.04, mat_idx=2)
    bm_add_box(bm_col, (-16.75, 22.35, 4.40), (5.5, 8.3, 0.40), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-19.42, 22.35, 5.05), (0.24, 8.1, 0.90), bevel=0.03, mat_idx=3)
    bm_add_box(bm_col, (-19.42, 22.35, 5.05), (0.28, 8.1, 0.96), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-15.175, 26.42, 5.05), (2.35, 0.24, 0.90), bevel=0.03, mat_idx=3)
    bm_add_box(bm_col, (-15.175, 26.42, 5.05), (2.35, 0.28, 0.96), bevel=0.0, mat_idx=0)
    bm_add_stair_flight(bm_st_vis, bm_st_col, (-17.8, 34.5, 0.0), (-17.8, 26.5, 4.60), width=2.4, step_count=16, mat_tread=0, mat_trim=3, add_balustrades=True)
    # Central Triple-A Concentric Meditation Rotunda Water Sanctuary at (-34.0, 31.5)
    RCX, RCY = -34.0, 31.5
    _bm_add_meditation_rotunda_fountain(
        bm_arch, bm_col, bm_water, (RCX, RCY),
        mat_stone=0, mat_slate=1, mat_trim=3, mat_bronze=4, mat_amber=7, mat_aqua=10,
    )
    # 8 ring columns framing the Meditation Rotunda + winding outer cloister shrines
    for k in range(8):
        ang = k * math.pi * 0.25
        rx_p = RCX + math.cos(ang) * 6.8
        ry_p = RCY + math.sin(ang) * 6.8
        bm_add_cylinder(bm_arch, (rx_p, ry_p, 5.4), 0.38, 0.34, 10.8, segments=24, mat_idx=2)
        bm_add_cylinder(bm_arch, (rx_p, ry_p, 0.36), 0.56, 0.44, 0.72, segments=24, mat_idx=3)
        bm_add_cylinder(bm_col, (rx_p, ry_p, 5.4), 0.46, 0.42, 10.8, segments=12, mat_idx=0)
    bm_add_torus_ring(bm_arch, (RCX, RCY, 8.6), 6.8, 0.26, major_segs=48, minor_segs=24, mat_idx=3)
    # Perimeter walls (East X=-14 matches Grand Hall NW ground & upper portals!)
    for y0, y1 in ((18.0, 19.2), (23.0, 42.4)):
        bm_add_box(bm_arch, (-13.65, 0.5 * (y0 + y1), 5.75), (0.70, y1 - y0, 11.5), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (-13.65, 0.5 * (y0 + y1), 5.75), (0.70, y1 - y0, 11.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-13.65, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-13.65, 21.1, 4.375), (0.70, 3.85, 0.45), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-13.65, 21.1, 10.05), (0.70, 3.85, 2.90), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-13.65, 21.1, 10.05), (0.70, 3.85, 2.90), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-34.0, 42.35, 5.75), (40.8, 0.70, 11.5), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-34.0, 42.35, 5.75), (40.8, 0.70, 11.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-54.35, 30.0, 5.75), (0.70, 24.8, 11.5), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (-54.35, 30.0, 5.75), (0.70, 24.8, 11.5), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-34.0, 30.0, 11.6), (41.2, 25.0, 0.65), bevel=0.0, mat_idx=2)
    for sx_nw in (-44.0, -34.0, -24.0):
        bm_add_cylinder(bm_arch, (sx_nw, 41.7, 3.3), 0.08, 0.16, 0.28, segments=24, mat_idx=7)

    # --- C. SW Shadow Gallery (X=[-50,-14], Y=[-37.2,-18.0], Z=[0,6.0], shifted -6 X -> [-56,-20]) ---
    # Split floor around the SE Black Vault catacomb stairwell cutout X=[-39.0,-27.0], Y=[-25.5,-22.1]!
    sw_patches = [
        ((-44.5, -27.6, -0.35), (11.0, 19.6, 0.70), 5),   # West [-50, -39]
        ((-20.5, -27.6, -0.35), (13.0, 19.6, 0.70), 5),   # East [-27, -14]
        ((-33.0, -20.05, -0.35), (12.0, 4.1, 0.70), 5),   # North of shaft [-22.1, -18.0]
        ((-33.0, -31.35, -0.35), (12.0, 11.7, 0.70), 5),  # South of shaft [-37.2, -25.5]
    ]
    for c_pos, s_sz, mi in sw_patches:
        bm_add_box(bm_arch, c_pos, s_sz, bevel=0.02, mat_idx=mi)
        bm_add_box(bm_col, c_pos, s_sz, bevel=0.0, mat_idx=0)
    # Second catacomb descent stair (-27.0, -23.8, 0.0) -> (-39.0, -23.8, -6.8)
    bm_add_stair_flight(bm_st_vis, bm_st_col, (-39.0, -23.8, -6.8), (-27.0, -23.8, 0.0), width=3.2, step_count=24, mat_tread=9, mat_trim=6, add_balustrades=True, balustrade_height=1.0, balustrade_thick=0.24)
    # Perimeter walls strictly Y >= -37.2 — open 3.6m exterior portal at X=[-45.8, -42.2] (shifted -50.0!) into West Promenade!
    bm_add_box(bm_arch, (-32.0, -27.6, 6.0), (36.8, 19.8, 0.60), bevel=0.0, mat_idx=5)
    for x0_w, x1_w in ((-50.4, -45.8), (-42.2, -13.6)):
        bm_add_box(bm_arch, (0.5 * (x0_w + x1_w), -37.2, 3.0), (x1_w - x0_w, 0.68, 6.0), bevel=0.02, mat_idx=5)
        bm_add_box(bm_col, (0.5 * (x0_w + x1_w), -37.2, 3.0), (x1_w - x0_w, 0.68, 6.0), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (-44.0, -37.2, 5.075), (3.7, 0.68, 1.85), bevel=0.02, mat_idx=5)
    bm_add_box(bm_col, (-44.0, -37.2, 5.075), (3.7, 0.68, 1.85), bevel=0.0, mat_idx=0)
    bm_add_temple_portal_frame(bm_arch, bm_col, (-44.0, -37.2, 0.0), width=3.6, height=4.15, wall_thick=0.72, normal_axis="Y", mat_stone=5, mat_bronze=3, mat_door=6, mat_sconce=7, open_doors=True)
    bm_add_box(bm_arch, (-50.35, -27.6, 3.0), (0.70, 19.8, 6.0), bevel=0.02, mat_idx=5)
    bm_add_box(bm_col, (-50.35, -27.6, 3.0), (0.70, 19.8, 6.0), bevel=0.0, mat_idx=0)

    apply_box_uv(bm_arch, 0.22)
    apply_box_uv(bm_st_vis, 0.28)
    finalize_bmesh_object("WestWing_Architecture", bm_arch, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("WestWing_Architecture-colonly", bm_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("WestWing_Stairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("WestWing_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object(
        "WestWing_FountainWater",
        bm_water,
        materials=[mats["fountain_water"], mats["fountain_water_cascade"]],
        smooth_angle_deg=180.0,
        uv_scale=None,
    )
    shift_scene_meshes(DX_WEST, 0.0, 0.0)
    return export_glb(ENV_DIR / "temple_west_sanctum.glb")


# =============================================================================
# Zone 8: Darkened Subterranean Jedi Training Chamber (Power Outage)
# ZERO emissive materials! Pitch-black when unlit; severed cables spark live
# in Godot, and an ignited lightsaber clearly reveals the Jedi training dojo.
# =============================================================================


def _bm_add_tube_polyline(
    bm: bmesh.types.BMesh,
    pts: list[tuple[float, float, float]],
    radius: float,
    segments: int = 24,
    mat_idx: int = 0,
) -> None:
    """Loft a smooth capped circular tube along an arbitrary 3D polyline using parallel transport."""
    if len(pts) < 2:
        return
    vecs = [Vector(p) for p in pts]
    tangents: list[Vector] = []
    for i in range(len(vecs)):
        if i == 0:
            t = vecs[1] - vecs[0]
        elif i == len(vecs) - 1:
            t = vecs[-1] - vecs[-2]
        else:
            t = (vecs[i + 1] - vecs[i - 1])
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0.0, 0.0, -1.0)))

    ref = Vector((1.0, 0.0, 0.0)) if abs(tangents[0].x) < 0.85 else Vector((0.0, 1.0, 0.0))
    n = (ref - tangents[0] * ref.dot(tangents[0])).normalized()
    b = tangents[0].cross(n).normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    for i, p in enumerate(vecs):
        t = tangents[i]
        if i > 0:
            prev_t = tangents[i - 1]
            axis = prev_t.cross(t)
            if axis.length > 1e-5:
                ang = math.acos(max(-1.0, min(1.0, prev_t.dot(t))))
                rot = Matrix.Rotation(ang, 3, axis.normalized())
                n = (rot @ n).normalized()
                b = t.cross(n).normalized()
        ring = []
        for s in range(segments):
            phi = 2.0 * math.pi * s / segments
            offset = (n * math.cos(phi) + b * math.sin(phi)) * radius
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            try:
                f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
                f.material_index = mat_idx
            except ValueError:
                pass
    try:
        f_start = bm.faces.new(list(reversed(rings[0])))
        f_start.material_index = mat_idx
    except ValueError:
        pass
    try:
        f_end = bm.faces.new(rings[-1])
        f_end.material_index = mat_idx
    except ValueError:
        pass


def _bm_add_saber_training_dummy(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    pos_xy: tuple[float, float],
    base_z: float,
    yaw: float,
    mat_steel: int,
    mat_bronze: int,
    mat_stone: int,
) -> None:
    """Multi-part film-reference Jedi lightsaber training dummy (beveled armor, shock spine, parry arms)."""
    cx, cy = pos_xy
    rot_m = Matrix.Rotation(yaw, 4, "Z")

    def to_w(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        p = rot_m @ Vector((lx, ly, lz))
        return (cx + p.x, cy + p.y, base_z + p.z)

    def add_local_box(lx: float, ly: float, lz: float, size: tuple[float, float, float], bevel: float, mat_idx: int, rot_local: tuple[float, float, float] = (0.0, 0.0, 0.0)) -> None:
        r_tot = (Euler((0.0, 0.0, yaw), "XYZ").to_matrix() @ Euler(rot_local, "XYZ").to_matrix()).to_euler("XYZ")
        bm_add_box(bm, to_w(lx, ly, lz), size, bevel=bevel, mat_idx=mat_idx, rot_euler=(r_tot.x, r_tot.y, r_tot.z))

    # Weighted 24-seg baseplate & bronze mounting ring
    bm_add_cylinder(bm, (cx, cy, base_z + 0.045), 0.44, 0.36, 0.09, segments=24, mat_idx=mat_steel)
    bm_add_cylinder(bm, (cx, cy, base_z + 0.105), 0.31, 0.27, 0.04, segments=24, mat_idx=mat_bronze)
    # Ribbed hydraulic shock spine
    spine_prof = [
        (0.18, base_z + 0.12), (0.18, base_z + 0.22), (0.11, base_z + 0.25),
        (0.15, base_z + 0.30), (0.10, base_z + 0.34), (0.15, base_z + 0.39),
        (0.10, base_z + 0.43), (0.15, base_z + 0.48), (0.11, base_z + 0.54),
        (0.20, base_z + 0.62), (0.20, base_z + 0.72),
    ]
    bm_add_revolved_profile(bm, (cx, cy), spine_prof, segments=24, mat_idx=mat_steel)
    bm_add_cylinder(bm, (cx, cy, base_z + 0.69), 0.23, 0.23, 0.06, segments=24, mat_idx=mat_bronze)
    # Beveled armored torso, sternum target plate & shoulder yoke
    add_local_box(0.0, 0.0, 1.04, (0.44, 0.28, 0.62), 0.04, mat_steel)
    add_local_box(0.0, 0.145, 1.08, (0.28, 0.06, 0.42), 0.02, mat_bronze)
    add_local_box(0.0, -0.145, 1.08, (0.26, 0.05, 0.40), 0.02, mat_stone)
    add_local_box(0.0, 0.0, 1.36, (0.62, 0.30, 0.14), 0.03, mat_steel)
    # Two articulated parrying arms with flanged wrist guards & practice rods
    for s_arm in (-1.0, 1.0):
        bm_add_cylinder(bm, to_w(s_arm * 0.33, 0.0, 1.30), 0.11, 0.095, 0.14, segments=24, mat_idx=mat_bronze, rot_euler=(0.0, math.pi * 0.5, yaw))
        add_local_box(s_arm * 0.38, 0.14, 1.18, (0.09, 0.34, 0.09), 0.02, mat_steel, rot_local=(-0.42, 0.0, s_arm * 0.22))
        add_local_box(s_arm * 0.40, 0.32, 1.11, (0.075, 0.08, 0.075), 0.02, mat_bronze)
        bm_add_cylinder(bm, to_w(s_arm * 0.34, 0.50, 1.16), 0.026, 0.022, 0.48, segments=24, mat_idx=mat_bronze, rot_euler=(1.32, 0.0, yaw + s_arm * 0.36))
    # Neck collar & rounded target helmet
    bm_add_cylinder(bm, (cx, cy, base_z + 1.48), 0.11, 0.095, 0.14, segments=24, mat_idx=mat_bronze)
    bm_add_uv_sphere(bm, (cx, cy, base_z + 1.66), 0.145, segments=24, rings=14, mat_idx=mat_steel, scale_xyz=(0.94, 1.04, 1.12), rot_euler=(0.0, 0.0, yaw))
    bm_add_torus_ring(bm, (cx, cy, base_z + 1.66), 0.14, 0.018, major_segs=24, minor_segs=12, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    bm_add_cylinder(bm_col, (cx, cy, base_z + 0.90), 0.36, 0.28, 1.80, segments=12, mat_idx=0)


def _bm_add_saber_weapon_rack(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center_xyz: tuple[float, float, float],
    normal_axis: str,
    facing_sign: float,
    mat_steel: int,
    mat_bronze: int,
) -> None:
    """Wall-mounted Jedi training lightsaber & bo-staff rack with 5 detailed 24-seg hilts."""
    cx, cy, cz = center_xyz
    if normal_axis == "Y":
        yaw = 0.0 if facing_sign > 0.0 else math.pi
    else:
        yaw = -math.pi * 0.5 if facing_sign > 0.0 else math.pi * 0.5
    rot_m = Matrix.Rotation(yaw, 4, "Z")

    def to_w(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        p = rot_m @ Vector((lx, ly, lz))
        return (cx + p.x, cy + p.y, cz + p.z)

    def add_local_box(lx: float, ly: float, lz: float, size: tuple[float, float, float], bevel: float, mat_idx: int) -> None:
        bm_add_box(bm, to_w(lx, ly, lz), size, bevel=bevel, mat_idx=mat_idx, rot_euler=(0.0, 0.0, yaw))

    # Beveled backplate & bronze frame rails
    add_local_box(0.0, 0.04, 0.0, (1.68, 0.08, 1.44), 0.02, mat_steel)
    for sz_rail in (-0.68, 0.68):
        add_local_box(0.0, 0.09, sz_rail, (1.72, 0.06, 0.08), 0.015, mat_bronze)
    for sx_post in (-0.62, 0.62):
        add_local_box(sx_post, 0.13, 0.0, (0.09, 0.18, 1.32), 0.015, mat_steel)
        for slot_i in range(5):
            lz = -0.44 + slot_i * 0.22
            add_local_box(sx_post, 0.23, lz - 0.03, (0.07, 0.12, 0.04), 0.01, mat_bronze)
    # 5 horizontal training bo-staves / lightsabers with emitter shrouds & pommel caps
    for slot_i in range(5):
        lz = -0.44 + slot_i * 0.22
        is_staff = slot_i in (0, 4)
        length = 1.48 if is_staff else 0.96
        r_shaft = 0.022 if is_staff else 0.026
        axis_rot = Euler((0.0, 0.0, yaw), "XYZ").to_matrix() @ Euler((0.0, math.pi * 0.5, 0.0), "XYZ").to_matrix()
        er = axis_rot.to_euler("XYZ")
        bm_add_cylinder(bm, to_w(0.0, 0.22, lz), r_shaft, r_shaft, length, segments=24, mat_idx=mat_steel, rot_euler=(er.x, er.y, er.z))
        for s_end in (-1.0, 1.0):
            bm_add_cylinder(bm, to_w(s_end * length * 0.48, 0.22, lz), r_shaft * 1.42, r_shaft * 1.30, 0.08, segments=24, mat_idx=mat_bronze, rot_euler=(er.x, er.y, er.z))
    bm_add_box(bm_col, to_w(0.0, 0.14, 0.0), (1.72, 0.28, 1.48), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, yaw))


def _bm_add_training_remote(
    bm: bmesh.types.BMesh,
    center_xyz: tuple[float, float, float],
    ceiling_z: float,
    mat_steel: int,
    mat_bronze: int,
) -> None:
    """Marksman-H hovering training remote tethered cleanly to a bolted ceiling anchor plate."""
    cx, cy, cz = center_xyz
    bm_add_uv_sphere(bm, (cx, cy, cz), 0.17, segments=24, rings=16, mat_idx=mat_steel)
    bm_add_torus_ring(bm, (cx, cy, cz), 0.165, 0.020, major_segs=24, minor_segs=12, mat_idx=mat_bronze)
    for k in range(6):
        ang = k * (math.pi / 3.0)
        z_off = 0.06 if (k % 2 == 0) else -0.06
        px = cx + math.cos(ang) * 0.165
        py = cy + math.sin(ang) * 0.165
        bm_add_cylinder(bm, (px, py, cz + z_off), 0.028, 0.022, 0.05, segments=24, mat_idx=mat_bronze, rot_euler=(0.0, math.pi * 0.5, ang))
    tether_len = max(0.2, ceiling_z - (cz + 0.16))
    bm_add_cylinder(bm, (cx, cy, cz + 0.16 + tether_len * 0.5), 0.010, 0.010, tether_len, segments=24, mat_idx=mat_steel)
    bm_add_cylinder(bm, (cx, cy, ceiling_z - 0.03), 0.10, 0.12, 0.06, segments=24, mat_idx=mat_bronze)


def _bm_add_severed_power_cable(
    bm: bmesh.types.BMesh,
    mount_pos: tuple[float, float, float],
    tip_pos: tuple[float, float, float],
    floor_z: float,
    mat_steel: int,
    mat_bronze: int,
    mat_scorch: int,
    breaker_pos: tuple[float, float, float] | None = None,
) -> None:
    """Damaged ceiling busbar conduit with blasted breaker box & frayed catenary dangling power cables."""
    mx, my, mz = mount_pos
    tx, ty, tz = tip_pos
    # Ceiling armored busbar flange & short conduit stub
    bm_add_cylinder(bm, (mx, my, mz - 0.04), 0.24, 0.28, 0.08, segments=24, mat_idx=mat_steel)
    bm_add_cylinder(bm, (mx, my, mz - 0.18), 0.10, 0.12, 0.24, segments=24, mat_idx=mat_bronze)
    # 3 curved catenary severed cables drooping from ceiling flange to spark tip
    cable_specs = [
        (0.038, (0.0, 0.0), (0.0, 0.0), 0.0),
        (0.028, (-0.11, 0.08), (-0.06, 0.07), -0.18),
        (0.024, (0.10, -0.06), (0.07, -0.05), 0.12),
    ]
    for rad, m_off, t_off, dz_tip in cable_specs:
        p0 = (mx + m_off[0], my + m_off[1], mz - 0.26)
        p1 = (mx + m_off[0] * 1.4, my + m_off[1] * 1.3, mz - 0.95)
        p2 = (0.55 * mx + 0.45 * tx + m_off[0] * 0.6, 0.55 * my + 0.45 * ty + t_off[1] * 0.8, 0.55 * mz + 0.45 * tz - 0.22)
        p3 = (0.25 * mx + 0.75 * tx + t_off[0], 0.25 * my + 0.75 * ty + t_off[1], 0.28 * mz + 0.72 * tz - 0.14)
        p4 = (tx + t_off[0], ty + t_off[1], tz + dz_tip)
        _bm_add_tube_polyline(bm, [p0, p1, p2, p3, p4], rad, segments=24, mat_idx=mat_steel)
        # Splayed frayed bronze/copper conductor strands at severed tip
        for k_w in range(3):
            ang_w = k_w * 2.094 + dz_tip * 4.0
            wt = (p4[0] + math.cos(ang_w) * 0.11, p4[1] + math.sin(ang_w) * 0.11, p4[2] - 0.15)
            _bm_add_tube_polyline(bm, [p4, wt], rad * 0.34, segments=12, mat_idx=mat_bronze)
    # Optional column-mounted blasted breaker box + severed jumper cable sweeping into spark tip
    if breaker_pos is not None:
        bx, by, bz = breaker_pos
        bm_add_box(bm, (bx, by, bz), (0.34, 0.58, 0.78), bevel=0.03, mat_idx=mat_steel)
        bm_add_box(bm, (bx - 0.19, by, bz), (0.04, 0.48, 0.66), bevel=0.01, mat_idx=mat_scorch)
        # Twisted blown-open access door hinged on North side
        bm_add_box(bm, (bx - 0.28, by + 0.36, bz - 0.04), (0.04, 0.46, 0.68), bevel=0.015, mat_idx=mat_bronze, rot_euler=(0.08, 0.0, -0.68))
        jp0 = (bx - 0.18, by - 0.06, bz - 0.10)
        jp1 = (bx - 0.55, by - 0.35, bz - 0.48)
        jp2 = (bx - 0.85, by - 0.85, bz - 0.72)
        jp3 = (tx, ty, tz)
        _bm_add_tube_polyline(bm, [jp0, jp1, jp2, jp3], 0.026, segments=24, mat_idx=mat_steel)
        # Armored conduit rising straight from breaker box into ceiling slab
        c_h = max(0.2, mz - (bz + 0.39))
        bm_add_cylinder(bm, (bx, by, bz + 0.39 + c_h * 0.5), 0.055, 0.055, c_h, segments=24, mat_idx=mat_bronze)
    # Scorched blast mark on the stone floor beneath the sparking tips
    bm_add_cylinder(bm, (tx, ty, floor_z + 0.008), 1.35, 1.35, 0.016, segments=24, mat_idx=mat_scorch)


def build_black_vault(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 8: Darkened Subterranean Jedi Training Chamber (Power Outage) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    # ZERO emissive materials so the chamber is pitch-black unlit, yet unmistakably a Temple Dojo when lit!
    mat_list = [
        mats["cloister_stone"],   # 0  Temple walls & ceiling shell
        mats["slate_floor"],      # 1  Dark honed sparring chamber floor
        mats["marble_cream"],     # 2  Inlaid Jedi dueling circle mat
        mats["crimson_carpet"],   # 3  Crimson combat boundary ring
        mats["bronze_gold"],      # 4  Dueling bezel, overhead rings & weapon trim
        mats["antique_bronze"],   # 5  Dummy target plates, frayed copper strands & mounts
        mats["dark_steel"],       # 6  Training dummies, racks, remotes & severed power cables
        mats["red_marble"],       # 7  Lower colonnade drum accents matching East Dojo
        mats["scorched_stone"],   # 8  Blast scorch patches beneath damaged cable tips
        mats["vault_obsidian"],   # 9  Unpowered dead ceiling light coffers
    ]

    bm = bmesh.new()
    bm_col = bmesh.new()

    # Main subterranean floor Z = -6.8 (X=[-70,-24], Y=[-28,14])
    bm_add_box(bm, (-47.0, -7.0, -7.15), (46.8, 42.8, 0.70), bevel=0.02, mat_idx=1)
    bm_add_box(bm_col, (-47.0, -7.0, -7.15), (46.8, 42.8, 0.70), bevel=0.0, mat_idx=0)

    # Outer watertight perimeter walls (Z=[-6.8, -0.85])
    bm_add_box(bm, (-47.0, 14.35, -3.825), (46.8, 0.75, 5.95), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (-47.0, 14.35, -3.825), (46.8, 0.75, 5.95), bevel=0.0, mat_idx=0)
    bm_add_box(bm, (-47.0, -28.35, -3.825), (46.8, 0.75, 5.95), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (-47.0, -28.35, -3.825), (46.8, 0.75, 5.95), bevel=0.0, mat_idx=0)
    bm_add_box(bm, (-70.35, -7.0, -3.825), (0.75, 42.8, 5.95), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (-70.35, -7.0, -3.825), (0.75, 42.8, 5.95), bevel=0.0, mat_idx=0)
    bm_add_box(bm, (-23.65, -7.0, -3.825), (0.75, 42.8, 5.95), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (-23.65, -7.0, -3.825), (0.75, 42.8, 5.95), bevel=0.0, mat_idx=0)

    # Sealed ceiling slab at Z=-1.15 (bottom -1.45, top -0.85, leaving ONLY exact 2 stairwell cutouts!)
    ceil_strips = [
        (-62.85, -7.0, 14.3, 42.0),   # X=[-70.0, -55.7], full Y
        (-53.5, 8.05, 4.4, 11.9),     # X=[-55.7, -51.3], Y=[2.1, 14.0]
        (-53.5, -19.05, 4.4, 17.9),   # X=[-55.7, -51.3], Y=[-28.0, -10.1]
        (-45.2, -7.0, 12.2, 42.0),    # X=[-51.3, -39.1], full Y
        (-33.0, -4.0, 12.2, 36.0),    # X=[-39.1, -26.9], Y=[-22.0, 14.0]
        (-33.0, -26.8, 12.2, 2.4),    # X=[-39.1, -26.9], Y=[-28.0, -25.6]
        (-25.45, -7.0, 2.9, 42.0),    # X=[-26.9, -24.0], full Y
    ]
    for cx_s, cy_s, sx_s, sy_s in ceil_strips:
        bm_add_box(bm, (cx_s, cy_s, -1.15), (sx_s, sy_s, 0.60), bevel=0.0, mat_idx=0)
        bm_add_box(bm_col, (cx_s, cy_s, -1.15), (sx_s, sy_s, 0.60), bevel=0.0, mat_idx=0)

    # Double L-bend light-trap baffles guarding both stairwell landings so ZERO exterior light bleeds in!
    baffles = [
        (-55.8, -4.0, 0.55, 13.0, 5.4),
        (-53.5, -13.2, 5.4, 0.55, 5.4),
        (-51.2, -3.5, 0.55, 11.4, 5.4),
        (-49.2, -13.0, 0.55, 4.0, 5.4),
        (-33.0, -25.6, 12.8, 0.55, 5.4),
        (-33.0, -21.9, 12.8, 0.55, 5.4),
        (-41.8, -24.4, 0.55, 6.2, 5.4),
    ]
    for bx, by, sx, sy, sz in baffles:
        bm_add_box(bm, (bx, by, -6.8 + sz * 0.5), (sx, sy, sz), bevel=0.04, mat_idx=0)
        bm_add_box(bm_col, (bx, by, -6.8 + sz * 0.5), (sx, sy, sz), bevel=0.0, mat_idx=0)

    # --- Central Inlaid Jedi Dueling Circle at (-45.5, -7.0, -6.8) ---
    DX, DY = -45.5, -7.0
    bm_add_cylinder(bm, (DX, DY, -6.788), 5.8, 5.8, 0.024, segments=48, mat_idx=4)
    bm_add_cylinder(bm, (DX, DY, -6.782), 5.4, 5.4, 0.024, segments=48, mat_idx=2)
    bm_add_cylinder(bm, (DX, DY, -6.776), 3.5, 3.5, 0.024, segments=48, mat_idx=3)
    bm_add_cylinder(bm, (DX, DY, -6.770), 3.1, 3.1, 0.024, segments=48, mat_idx=2)
    bm_add_cylinder(bm, (DX, DY, -6.764), 0.85, 0.85, 0.024, segments=36, mat_idx=4)
    # Recessed bronze centerline cross inlays inside the dueling circle
    bm_add_box(bm, (DX, DY, -6.768), (10.6, 0.14, 0.020), bevel=0.0, mat_idx=4)
    bm_add_box(bm, (DX, DY, -6.768), (0.14, 10.6, 0.020), bevel=0.0, mat_idx=4)

    # --- Overhead Suspended Bronze Target Rings + 4 Struts + 4 Dead Ceiling Light Coffers ---
    bm_add_torus_ring(bm, (DX, DY, -2.35), 4.8, 0.19, major_segs=48, minor_segs=24, mat_idx=4)
    bm_add_torus_ring(bm, (DX, DY, -2.05), 3.0, 0.13, major_segs=36, minor_segs=24, mat_idx=5)
    for k_st in range(4):
        ang_s = k_st * math.pi * 0.5 + math.pi * 0.25
        sx_t = DX + math.cos(ang_s) * 4.8
        sy_t = DY + math.sin(ang_s) * 4.8
        bm_add_cylinder(bm, (sx_t, sy_t, -1.90), 0.055, 0.075, 0.90, segments=24, mat_idx=6)
        bm_add_cylinder(bm, (sx_t, sy_t, -1.48), 0.14, 0.16, 0.06, segments=24, mat_idx=5)
    for cx_l in (-48.5, -42.5):
        for cy_l in (-10.0, -4.0):
            bm_add_box(bm, (cx_l, cy_l, -1.52), (2.2, 0.72, 0.16), bevel=0.02, mat_idx=6)
            bm_add_box(bm, (cx_l, cy_l, -1.61), (1.96, 0.48, 0.04), bevel=0.0, mat_idx=9)

    # --- Clear Perimeter Colonnade matching East Training Dojo (bronze plinths, red-marble drums, cloister shafts) ---
    col_positions = [
        (-58.0, -15.5), (-58.0, -7.0), (-58.0, 1.5),
        (-52.5, -15.5), (-38.5, -15.5), (-38.5, -7.0), (-38.5, 1.5),
        (-49.5, 1.5), (-42.0, 1.5),
    ]
    for cx_v, cy_v in col_positions:
        bm_add_revolved_profile(
            bm, (cx_v, cy_v),
            [(0.72, -6.8), (0.64, -6.45), (0.48, -6.10), (0.44, -4.50), (0.58, -4.32)],
            segments=24, mat_idx=4,
        )
        bm_add_cylinder(bm, (cx_v, cy_v, -3.15), 0.44, 0.42, 2.34, segments=24, mat_idx=7)
        bm_add_cylinder(bm, (cx_v, cy_v, -1.72), 0.56, 0.68, 0.52, segments=24, mat_idx=4)
        bm_add_cylinder(bm_col, (cx_v, cy_v, -4.1), 0.56, 0.46, 5.4, segments=12, mat_idx=0)
    # Vaulted ceiling ribs spanning the central training hall
    for rx_v in (-58.0, -52.5, -45.5, -38.5):
        bm_add_box(bm, (rx_v, -7.0, -1.72), (0.48, 24.0, 0.48), bevel=0.04, mat_idx=6)

    # --- Labyrinthine outer catacomb ring walls (preserved layout & looping routes) ---
    ring_walls = [
        (-61.0, -19.0, 0.65, 10.0),
        (-61.0, -7.0, 0.65, 8.0),
        (-61.0, 5.0, 0.65, 8.0),
        (-34.0, -15.0, 0.65, 6.0),
        (-34.0, -3.0, 0.65, 6.0),
        (-34.0, 6.5, 0.65, 5.0),
        (-52.5, 5.0, 8.5, 0.65),
        (-40.5, 5.0, 7.0, 0.65),
        (-46.5, -19.0, 9.0, 0.65),
    ]
    for wx, wy, sx, sy in ring_walls:
        bm_add_box(bm, (wx, wy, -4.125), (sx, sy, 5.35), bevel=0.05, mat_idx=0)
        bm_add_box(bm_col, (wx, wy, -4.125), (sx, sy, 5.35), bevel=0.0, mat_idx=0)

    # --- 5 Film-Reference Jedi Saber Training Dummies ---
    dummies = [
        ((-40.6, -11.2), -2.45),
        ((-40.6, -2.8), -0.68),
        ((-45.5, -0.5), 3.14),
        ((-65.5, -10.5), -1.57),
        ((-29.0, -2.0), 1.57),
    ]
    for d_xy, d_yaw in dummies:
        _bm_add_saber_training_dummy(bm, bm_col, d_xy, -6.8, d_yaw, mat_steel=6, mat_bronze=5, mat_stone=0)

    # --- 4 Wall-Mounted Training Lightsaber & Bo-Staff Weapon Racks ---
    racks = [
        ((-34.365, -14.8, -5.0), "X", -1.0),
        ((-34.365, -3.0, -5.0), "X", -1.0),
        ((-46.5, -18.635, -5.0), "Y", 1.0),
        ((-52.5, 4.635, -5.0), "Y", -1.0),
    ]
    for r_pos, r_axis, r_sign in racks:
        _bm_add_saber_weapon_rack(bm, bm_col, r_pos, r_axis, r_sign, mat_steel=6, mat_bronze=4)

    # --- 3 Tethered Marksman-H Training Remotes ---
    for rem_pos in ((-43.0, -4.5, -4.4), (-48.2, -5.0, -4.2), (-43.5, -9.8, -4.5)):
        _bm_add_training_remote(bm, rem_pos, ceiling_z=-1.45, mat_steel=6, mat_bronze=5)

    # --- North Agility Balance Pylons + Tactical Meditation Benches ---
    for px_a, h_a in ((-52.0, 0.45), (-48.0, 0.75), (-44.0, 1.05)):
        bm_add_cylinder(bm, (px_a, 9.5, -6.8 + h_a * 0.5), 0.46, 0.42, h_a, segments=24, mat_idx=0)
        bm_add_cylinder(bm, (px_a, 9.5, -6.8 + h_a + 0.02), 0.43, 0.43, 0.04, segments=24, mat_idx=4)
        bm_add_cylinder(bm_col, (px_a, 9.5, -6.8 + h_a * 0.5), 0.48, 0.44, h_a + 0.04, segments=12, mat_idx=0)
    for sl_x, sl_y, sl_yaw in ((-65.5, 1.0, 0.2), (-29.0, 4.0, -0.15), (-54.0, -23.5, 0.0)):
        bm_add_box(bm, (sl_x, sl_y, -6.32), (0.85, 2.2, 0.56), bevel=0.05, mat_idx=6, rot_euler=(0.0, 0.0, sl_yaw))
        bm_add_box(bm, (sl_x, sl_y, -6.02), (0.92, 2.3, 0.08), bevel=0.02, mat_idx=4, rot_euler=(0.0, 0.0, sl_yaw))
        bm_add_box(bm_col, (sl_x, sl_y, -6.30), (0.92, 2.3, 0.64), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, sl_yaw))

    # --- 2 Hero Severed Power Cables (main column breaker + NW catacomb conduit) ---
    _bm_add_severed_power_cable(
        bm,
        mount_pos=(-40.4, -8.2, -1.45),
        tip_pos=(-40.2, -8.4, -4.35),
        floor_z=-6.8,
        mat_steel=6,
        mat_bronze=5,
        mat_scorch=8,
        breaker_pos=(-39.10, -7.0, -3.55),
    )
    _bm_add_severed_power_cable(
        bm,
        mount_pos=(-55.8, 4.8, -1.45),
        tip_pos=(-55.5, 4.5, -4.35),
        floor_z=-6.8,
        mat_steel=6,
        mat_bronze=5,
        mat_scorch=8,
        breaker_pos=None,
    )

    apply_box_uv(bm, 0.24)
    finalize_bmesh_object("BlackVault_TrainingChamber", bm, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("BlackVault_TrainingChamber-colonly", bm_col, material=mats["collider"], hide_render=True)
    shift_scene_meshes(DX_WEST, 0.0, 0.0)
    return export_glb(ENV_DIR / "temple_black_vault.glb")


# =============================================================================
# Zone 9: Monumental Jedi Temple Starfighter Hangar Bay & SE Access Corridor
# (temple_hangar.glb) — v1.11.0
# Main Bay: X=[78.0, 126.0] (48m), Y=[-26.0, +26.0] (52m), Z=[0.0, 18.5]
# SE Access Corridor: X=[56.0, 78.0] (22m), Y=[-28.0, -21.0] (7m), Z=[0.0, 5.8]
# =============================================================================


def _bm_add_hangar_umbilical_pylon(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    pos_xy: tuple[float, float],
    yaw: float,
    mat_steel: int,
    mat_bronze: int,
    mat_amber: int,
    mat_cyan: int,
) -> None:
    """Film-reference beveled starfighter fuel/power umbilical pylon (~0.95m tall tactical cover)."""
    cx, cy = pos_xy
    rot_m = Matrix.Rotation(yaw, 4, "Z")

    def to_w(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        v = rot_m @ Vector((lx, ly, lz))
        return (cx + v.x, cy + v.y, v.z)

    # Heavy chamfered deck anchor plinth
    bm_add_box(bm, to_w(0.0, 0.0, 0.065), (0.78, 1.48, 0.13), bevel=0.035, mat_idx=mat_steel, rot_euler=(0.0, 0.0, yaw))
    bm_add_box(bm, to_w(0.0, 0.0, 0.155), (0.68, 1.36, 0.06), bevel=0.02, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    # Armored tapered central manifold housing
    bm_add_box(bm, to_w(0.0, 0.0, 0.50), (0.56, 1.20, 0.64), bevel=0.04, mat_idx=mat_steel, rot_euler=(0.0, 0.0, yaw))
    # Side cooling louver fins & bronze bumper rails
    for sy_fin in (-0.42, -0.14, 0.14, 0.42):
        bm_add_box(bm, to_w(0.0, sy_fin, 0.50), (0.62, 0.08, 0.46), bevel=0.015, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    # Cantilevered sloped top telemetry hood (~0.95m total height)
    bm_add_box(bm, to_w(0.0, 0.0, 0.875), (0.64, 1.28, 0.14), bevel=0.035, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    # Backlit cyan diagnostic telemetry bar + warm amber status beacons on both ends
    for sx_s in (-1.0, 1.0):
        bm_add_box(bm, to_w(sx_s * 0.305, 0.0, 0.875), (0.04, 0.72, 0.055), bevel=0.008, mat_idx=mat_cyan, rot_euler=(0.0, 0.0, yaw))
    for sy_b in (-0.54, 0.54):
        bm_add_cylinder(bm, to_w(0.0, sy_b, 0.955), 0.055, 0.045, 0.04, segments=24, mat_idx=mat_steel)
        bm_add_cylinder(bm, to_w(0.0, sy_b, 0.980), 0.038, 0.030, 0.025, segments=24, mat_idx=mat_amber)
        # Flanged circular fuel/power coupler port + curved 24-seg umbilical hose loop
        bm_add_cylinder(
            bm, to_w(0.0, sy_b * 1.14, 0.56), 0.085, 0.072, 0.12, segments=24,
            mat_idx=mat_bronze, rot_euler=(math.pi * 0.5, 0.0, yaw),
        )
        hose_pts = [
            to_w(0.0, sy_b * 1.18, 0.56),
            to_w(0.18, sy_b * 1.32, 0.50),
            to_w(0.26, sy_b * 1.26, 0.30),
            to_w(0.18, sy_b * 1.14, 0.16),
            to_w(0.06, sy_b * 1.04, 0.12),
        ]
        _bm_add_tube_polyline(bm, hose_pts, radius=0.034, segments=24, mat_idx=mat_steel)
    # Clean solid cover collider
    bm_add_box(bm_col, to_w(0.0, 0.0, 0.48), (0.80, 1.50, 0.96), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, yaw))


def _bm_add_hangar_flight_console(
    bm: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    center_xyz: tuple[float, float, float],
    yaw: float,
    mat_steel: int,
    mat_bronze: int,
    mat_cyan: int,
    mat_amber: int,
) -> None:
    """Sculpted Flight-Control Observation Bridge holo-tactical terminal station."""
    cx, cy, cz = center_xyz
    rot_m = Matrix.Rotation(yaw, 4, "Z")

    def to_w(lx: float, ly: float, lz: float) -> tuple[float, float, float]:
        v = rot_m @ Vector((lx, ly, lz))
        return (cx + v.x, cy + v.y, cz + v.z)

    # Pedestal & angled bronze cheek panels
    bm_add_box(bm, to_w(0.0, 0.0, 0.06), (0.92, 2.30, 0.12), bevel=0.025, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    bm_add_box(bm, to_w(-0.08, 0.0, 0.46), (0.68, 2.08, 0.72), bevel=0.035, mat_idx=mat_steel, rot_euler=(0.0, 0.0, yaw))
    for sy_c in (-1.04, 1.04):
        bm_add_box(bm, to_w(0.0, sy_c, 0.56), (0.86, 0.14, 0.94), bevel=0.03, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    # Sloped upper control desk facing East (+X) + backlit cyan tactical flight screen
    eul_desk = (Euler((0.0, 0.0, yaw), "XYZ").to_matrix() @ Euler((0.0, math.radians(24.0), 0.0), "XYZ").to_matrix()).to_euler("XYZ")
    bm_add_box(bm, to_w(0.04, 0.0, 0.92), (0.72, 2.18, 0.12), bevel=0.025, mat_idx=mat_steel, rot_euler=(eul_desk.x, eul_desk.y, eul_desk.z))
    bm_add_box(bm, to_w(0.09, 0.0, 0.99), (0.44, 1.84, 0.035), bevel=0.008, mat_idx=mat_cyan, rot_euler=(eul_desk.x, eul_desk.y, eul_desk.z))
    # Amber landing-clearance status pips flanking the main holo readout
    for sy_p in (-0.86, 0.86):
        bm_add_box(bm, to_w(-0.18, sy_p, 1.04), (0.10, 0.18, 0.04), bevel=0.008, mat_idx=mat_amber, rot_euler=(eul_desk.x, eul_desk.y, eul_desk.z))
    # Vertical twin stanchions + hovering upper cyan holographic status visor
    for sy_st in (-0.84, 0.84):
        bm_add_cylinder(bm, to_w(0.28, sy_st, 1.18), 0.032, 0.026, 0.48, segments=24, mat_idx=mat_bronze)
    bm_add_box(bm, to_w(0.28, 0.0, 1.40), (0.06, 1.76, 0.24), bevel=0.015, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, yaw))
    bm_add_box(bm, to_w(0.24, 0.0, 1.40), (0.04, 1.62, 0.16), bevel=0.008, mat_idx=mat_cyan, rot_euler=(0.0, 0.0, yaw))
    bm_add_box(bm_col, to_w(0.0, 0.0, 0.62), (0.96, 2.34, 1.24), bevel=0.0, mat_idx=0, rot_euler=(0.0, 0.0, yaw))


def _bm_add_hangar_landing_bay(
    bm: bmesh.types.BMesh,
    center_xy: tuple[float, float],
    yaw_deg: float,
    mat_wet: int,
    mat_bronze: int,
    mat_antique: int,
    mat_steel: int,
    mat_amber: int,
    mat_scorch: int,
    is_hero: bool = False,
) -> None:
    """Build an illuminated chamfered octagonal starfighter landing bay or raised hero launch turntable."""
    cx, cy = center_xy
    # Convert Godot yaw_deg (nose = +Z Godot -> Blender (sin(y), -cos(y))) into Blender XY heading angle
    yr = math.radians(yaw_deg)
    fwd_ang = math.atan2(-math.cos(yr), math.sin(yr))

    if is_hero:
        # Center Hero Launch Turntable (raised 0.04m chamfered octagonal bronze-rimmed dark-slate turntable + 8 beacons!)
        bm_add_cylinder(bm, (cx, cy, 0.017), 5.62, 5.32, 0.034, segments=8, mat_idx=mat_antique, rot_euler=(0.0, 0.0, math.pi / 8.0))
        bm_add_cylinder(bm, (cx, cy, 0.019), 5.08, 5.04, 0.038, segments=32, mat_idx=mat_bronze)
        bm_add_cylinder(bm, (cx, cy, 0.0205), 4.68, 4.68, 0.041, segments=32, mat_idx=mat_wet)
        # Subtle thruster scorch wear ring
        bm_add_cylinder(bm, (cx - 0.55, cy, 0.043), 2.85, 2.45, 0.006, segments=28, mat_idx=mat_scorch)
        # Radial bronze turntable alignment ribs
        for k_sp in range(4):
            ang_sp = k_sp * (math.pi * 0.25)
            bm_add_box(bm, (cx, cy, 0.044), (9.1, 0.14, 0.008), bevel=0.003, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, ang_sp))
        # Flanking glowing amber launch guide strips aligned straight East (+X)
        for sy_g in (-2.55, 2.55):
            bm_add_box(bm, (cx, cy + sy_g, 0.046), (6.4, 0.18, 0.012), bevel=0.004, mat_idx=mat_steel)
            bm_add_box(bm, (cx, cy + sy_g, 0.050), (6.1, 0.09, 0.010), bevel=0.0, mat_idx=mat_amber)
        # 8 Perimeter 24-segment Amber Approach Beacons!
        for k_b in range(8):
            ang_b = k_b * (math.pi * 0.25) + math.pi / 8.0
            bx = cx + math.cos(ang_b) * 5.64
            by = cy + math.sin(ang_b) * 5.64
            bm_add_cylinder(bm, (bx, by, 0.035), 0.22, 0.16, 0.070, segments=24, mat_idx=mat_steel)
            bm_add_cylinder(bm, (bx, by, 0.072), 0.115, 0.090, 0.032, segments=24, mat_idx=mat_amber)
    else:
        # Recessed chamfered octagonal brushed-bronze deck inlay & dark wet-slate pad
        bm_add_cylinder(bm, (cx, cy, 0.006), 4.62, 4.54, 0.012, segments=8, mat_idx=mat_bronze, rot_euler=(0.0, 0.0, fwd_ang + math.pi / 8.0))
        bm_add_cylinder(bm, (cx, cy, 0.009), 4.24, 4.22, 0.012, segments=8, mat_idx=mat_wet, rot_euler=(0.0, 0.0, fwd_ang + math.pi / 8.0))
        # Subtle thruster scorch wear apron
        bm_add_cylinder(bm, (cx, cy, 0.013), 2.65, 2.25, 0.008, segments=28, mat_idx=mat_scorch)
        # Parallel glowing amber guide lines aligned with the bay's launch vector
        cf, sf = math.cos(fwd_ang), math.sin(fwd_ang)
        rx_v, ry_v = -sf, cf
        for lat in (-2.15, 2.15):
            gx = cx + rx_v * lat
            gy = cy + ry_v * lat
            bm_add_box(bm, (gx, gy, 0.014), (5.8, 0.14, 0.010), bevel=0.003, mat_idx=mat_steel, rot_euler=(0.0, 0.0, fwd_ang))
            bm_add_box(bm, (gx, gy, 0.018), (5.5, 0.075, 0.008), bevel=0.0, mat_idx=mat_amber, rot_euler=(0.0, 0.0, fwd_ang))
        # Nose-out forward chevron marker
        nx_c = cx + cf * 3.55
        ny_c = cy + sf * 3.55
        bm_add_box(bm, (nx_c, ny_c, 0.017), (0.28, 1.65, 0.010), bevel=0.004, mat_idx=mat_amber, rot_euler=(0.0, 0.0, fwd_ang))
        # 4 Low-profile 24-seg corner deck tie-down approach beacons
        for k_c in range(4):
            ca = fwd_ang + k_c * (math.pi * 0.5) + math.pi * 0.25
            bx = cx + math.cos(ca) * 4.52
            by = cy + math.sin(ca) * 4.52
            bm_add_cylinder(bm, (bx, by, 0.024), 0.16, 0.12, 0.048, segments=24, mat_idx=mat_steel)
            bm_add_cylinder(bm, (bx, by, 0.050), 0.085, 0.068, 0.022, segments=24, mat_idx=mat_amber)


def _bm_add_hangar_crane_bridge(
    bm: bmesh.types.BMesh,
    x_pos: float,
    z_rail: float,
    mat_steel: int,
    mat_bronze: int,
    mat_antique: int,
    mat_amber: int,
    mat_red: int,
) -> None:
    """High overhead Starfighter Maintenance Crane Bridge with wheeled hoist trolley & hazard strobes (visual only)."""
    # Twin longitudinal crane runway I-beam rails hugging North/South walls (X=[85.5, 123.5], Y=±23.8)
    for sy in (-1.0, 1.0):
        ry = sy * 23.8
        bm_add_box(bm, (104.5, ry, z_rail), (38.0, 0.52, 0.58), bevel=0.03, mat_idx=mat_steel)
        bm_add_box(bm, (104.5, ry, z_rail + 0.30), (38.0, 0.68, 0.10), bevel=0.02, mat_idx=mat_bronze)
        bm_add_box(bm, (104.5, ry, z_rail - 0.30), (38.0, 0.68, 0.10), bevel=0.02, mat_idx=mat_bronze)
        # Cantilevered support corbels anchoring rail to wall piers
        for px in (86.0, 94.0, 102.0, 110.0, 118.0, 123.0):
            bm_add_box(bm, (px, sy * 24.8, z_rail - 0.52), (0.85, 2.2, 0.55), bevel=0.04, mat_idx=mat_bronze)
        # End-truck bogie riding the runway rail at x_pos
        bm_add_box(bm, (x_pos, ry, z_rail + 0.62), (3.4, 0.72, 0.52), bevel=0.04, mat_idx=mat_steel)
        bm_add_box(bm, (x_pos, ry, z_rail + 0.90), (3.5, 0.78, 0.10), bevel=0.02, mat_idx=mat_antique)
        for wx_off in (-1.25, 1.25):
            bm_add_cylinder(
                bm, (x_pos + wx_off, ry, z_rail + 0.44), 0.24, 0.24, 0.30, segments=24,
                mat_idx=mat_bronze, rot_euler=(math.pi * 0.5, 0.0, 0.0),
            )
        # Aviation red warning strobe at each crane bogie end
        bm_add_cylinder(bm, (x_pos, sy * 22.8, z_rail + 0.24), 0.12, 0.10, 0.18, segments=24, mat_idx=mat_red)

    # Twin main steel bridge box-girders spanning Y=[-23.8, +23.8] at x_pos ± 0.95
    z_girder = z_rail + 0.88
    for sx_g in (-0.95, 0.95):
        bm_add_box(bm, (x_pos + sx_g, 0.0, z_girder), (0.46, 48.2, 0.86), bevel=0.035, mat_idx=mat_steel)
        bm_add_box(bm, (x_pos + sx_g, 0.0, z_girder + 0.46), (0.62, 48.2, 0.10), bevel=0.02, mat_idx=mat_bronze)
        bm_add_box(bm, (x_pos + sx_g, 0.0, z_girder - 0.46), (0.62, 48.2, 0.10), bevel=0.02, mat_idx=mat_bronze)
    # Cross-tie truss diaphragms & glowing amber underside hazard strips every 4.0m
    for ty in range(-20, 21, 4):
        bm_add_box(bm, (x_pos, float(ty), z_girder), (1.65, 0.26, 0.58), bevel=0.02, mat_idx=mat_bronze)
        if ty % 8 == 0:
            bm_add_box(bm, (x_pos, float(ty), z_girder - 0.50), (0.95, 0.22, 0.08), bevel=0.01, mat_idx=mat_amber)

    # Sculpted Wheeled Hoist Trolley centered at (x_pos, +4.5) with 24-seg cable drum & suspended lifter beam
    ty_tr = 4.5
    z_tr = z_girder + 0.52
    bm_add_box(bm, (x_pos, ty_tr, z_tr), (2.55, 3.20, 0.64), bevel=0.05, mat_idx=mat_steel)
    bm_add_box(bm, (x_pos, ty_tr, z_tr + 0.36), (2.25, 2.70, 0.22), bevel=0.04, mat_idx=mat_antique)
    # 4 flanged 24-seg trolley bogie wheels resting on the twin girders
    for sx_w in (-0.95, 0.95):
        for sy_w in (-1.20, 1.20):
            bm_add_cylinder(
                bm, (x_pos + sx_w, ty_tr + sy_w, z_girder + 0.54), 0.22, 0.22, 0.24, segments=24,
                mat_idx=mat_bronze, rot_euler=(0.0, math.pi * 0.5, 0.0),
            )
    # 24-segment ribbed cable hoist drum & bronze drive motor housing underneath trolley
    bm_add_cylinder(
        bm, (x_pos, ty_tr, z_girder - 0.05), 0.34, 0.34, 1.65, segments=24,
        mat_idx=mat_steel, rot_euler=(math.pi * 0.5, 0.0, 0.0),
    )
    bm_add_cylinder(
        bm, (x_pos, ty_tr + 1.15, z_girder - 0.05), 0.28, 0.24, 0.52, segments=24,
        mat_idx=mat_antique, rot_euler=(math.pi * 0.5, 0.0, 0.0),
    )
    # Twin steel hoist cables descending to magnetic starfighter lifting spreader bar (Z=10.9m, well above ships!)
    z_spread = 10.90
    cable_h = (z_girder - 0.32) - (z_spread + 0.22)
    for sy_cb in (-0.65, 0.65):
        bm_add_cylinder(bm, (x_pos, ty_tr + sy_cb, z_spread + 0.22 + cable_h * 0.5), 0.032, 0.032, cable_h, segments=24, mat_idx=mat_steel)
        bm_add_cylinder(bm, (x_pos, ty_tr + sy_cb, z_spread + 0.24), 0.11, 0.09, 0.18, segments=24, mat_idx=mat_bronze)
    bm_add_box(bm, (x_pos, ty_tr, z_spread), (0.68, 2.40, 0.34), bevel=0.04, mat_idx=mat_steel)
    bm_add_box(bm, (x_pos, ty_tr, z_spread - 0.19), (0.76, 2.52, 0.08), bevel=0.02, mat_idx=mat_bronze)
    for sy_l in (-0.95, 0.95):
        bm_add_cylinder(bm, (x_pos, ty_tr + sy_l, z_spread - 0.24), 0.11, 0.09, 0.06, segments=24, mat_idx=mat_amber)


def build_hangar(tex: TextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 9: Jedi Temple Starfighter Hangar Bay & SE Access Corridor (v1.11.0) ===")
    clear_scene()
    mats = build_shared_materials(tex)
    mat_list = [
        mats["slate_floor"],      # 0  Honed dark slate hangar deck
        mats["terrace_deck"],     # 1  Glossy dark wet-stone landing bay pads & launch apron
        mats["monolithic_warm"],  # 2  Warm monolithic Coruscant Temple stone interior walls
        mats["terrace_facade"],   # 3  Dark weathered battered exterior Temple facade cladding
        mats["bronze_gold"],      # 4  Dark brushed pewter-bronze ribs, arches, inlays & mullions
        mats["antique_bronze"],   # 5  Warm antique bronze turntable bezel, crane & accent trim
        mats["dark_steel"],       # 6  Gunmetal crane rails, blast lintel, louvers & umbilical manifolds
        mats["marble_cream"],     # 7  Honed travertine stair treads, walkway inlays & mezzanine trim
        mats["cloister_stone"],   # 8  Dark basalt SE Access Corridor stonework & vaulted ceiling coffers
        mats["scorched_stone"],   # 9  Subtle thruster scorch aprons & battle scorch patches
        mats["sconce_amber"],     # 10 Glowing amber guide lines, beacons, threshold strobes & sconces
        mats["slit_crisp_white"], # 11 Overhead warm-white hangar bay luminaire strips
        mats["holo_cyan_trim"],   # 12 Glowing cyan flight-control holo-tactical displays
        mats["beacon_red"],       # 13 Red aviation hazard strobes on crane & launch aperture
        mats["blast_door"],       # 14 Carved Temple blast doors inside portals
        mats["red_marble"],       # 15 Crimson porphyry architectural pier accents
    ]

    bm_arch = bmesh.new()
    bm_col = bmesh.new()
    bm_st_vis = bmesh.new()
    bm_st_col = bmesh.new()

    # =========================================================================
    # A. Honed Dark Slate Main Deck (X=[78.3, 126.4], Y=[-26.4, +26.4], Z=0.0)
    #    + Cantilevered Exterior Launch Lip (X=[126.0, 129.2], Y=[-21.5, +21.5])
    # =========================================================================
    bm_add_box(bm_arch, (102.35, 0.0, -0.35), (48.10, 52.80, 0.70), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (102.35, 0.0, -0.35), (48.10, 52.80, 0.70), bevel=0.0, mat_idx=0)
    # Monumental cantilevered structural under-plinth visible from Coruscant skyline & LAAT Pad
    bm_add_box(bm_arch, (102.5, 0.0, -3.45), (45.8, 49.4, 5.50), bevel=0.28, mat_idx=3)
    bm_add_box(bm_arch, (102.5, 0.0, -0.78), (48.4, 53.0, 0.24), bevel=0.04, mat_idx=4)

    # Cantilevered Exterior Launch Lip (X=[126.0, 129.2], Y=[-21.6, +21.6], Z=0.0)
    bm_add_box(bm_arch, (127.6, 0.0, -0.42), (3.4, 43.2, 0.84), bevel=0.06, mat_idx=1)
    bm_add_box(bm_arch, (127.3, 0.0, -1.65), (2.6, 40.8, 1.70), bevel=0.14, mat_idx=3)
    bm_add_box(bm_arch, (129.26, 0.0, -0.10), (0.20, 43.3, 0.26), bevel=0.03, mat_idx=4)
    # Launch threshold bronze deck plate & 15 flush glowing amber threshold approach strobes along X=125.0
    bm_add_box(bm_arch, (125.15, 0.0, 0.008), (1.30, 41.2, 0.016), bevel=0.004, mat_idx=6)
    for k_st in range(15):
        sy_st = -19.6 + k_st * 2.8
        bm_add_box(bm_arch, (125.0, sy_st, 0.018), (0.58, 0.42, 0.022), bevel=0.008, mat_idx=4)
        bm_add_box(bm_arch, (125.0, sy_st, 0.026), (0.38, 0.26, 0.016), bevel=0.004, mat_idx=10)

    # Central Processional Launch Spine from Dojo Portal 1 (X=78.3) straight to Hero Launch Pad & Aperture
    bm_add_box(bm_arch, (94.0, 0.0, 0.005), (30.8, 5.20, 0.010), bevel=0.0, mat_idx=1)
    for sy_sp in (-2.68, 2.68):
        bm_add_box(bm_arch, (101.8, sy_sp, 0.008), (46.2, 0.26, 0.014), bevel=0.005, mat_idx=4)
        bm_add_box(bm_arch, (93.2, sy_sp * 0.72, 0.011), (13.4, 0.085, 0.010), bevel=0.0, mat_idx=10)
    # Forward launch centerline strobe dashes from Hero Pad (X=114.6) to East Threshold (X=124.4)
    for dx_dash in (115.6, 117.8, 120.0, 122.2, 124.0):
        bm_add_box(bm_arch, (dx_dash, 0.0, 0.011), (1.35, 0.26, 0.012), bevel=0.004, mat_idx=6)
        bm_add_box(bm_arch, (dx_dash, 0.0, 0.015), (1.15, 0.11, 0.008), bevel=0.0, mat_idx=10)
    # Beveled bronze threshold strips bridging Zone seams at X=78.30 & X=56.30 (zero Z-fighting!)
    bm_add_box(bm_arch, (78.32, 0.0, 0.006), (0.78, 4.72, 0.012), bevel=0.004, mat_idx=4)
    bm_add_box(bm_arch, (78.32, -23.5, 0.006), (0.78, 4.12, 0.012), bevel=0.004, mat_idx=4)
    bm_add_box(bm_arch, (56.32, -24.5, 0.006), (0.78, 4.12, 0.012), bevel=0.004, mat_idx=4)

    # 7 Illuminated Starfighter Landing Bays (6 Flank Bays + Center Hero Launch Turntable!)
    flank_bays = [
        ((91.0, 15.0), 62.0),
        ((103.5, 15.0), 66.0),
        ((115.5, 14.2), 72.0),
        ((91.0, -15.0), 118.0),
        ((103.5, -15.0), 114.0),
        ((115.5, -14.2), 108.0),
    ]
    for b_xy, b_yaw in flank_bays:
        _bm_add_hangar_landing_bay(
            bm_arch, b_xy, b_yaw,
            mat_wet=1, mat_bronze=4, mat_antique=5, mat_steel=6, mat_amber=10, mat_scorch=9, is_hero=False,
        )
    _bm_add_hangar_landing_bay(
        bm_arch, (108.5, 0.0), 90.0,
        mat_wet=1, mat_bronze=4, mat_antique=5, mat_steel=6, mat_amber=10, mat_scorch=9, is_hero=True,
    )

    # Subtle battle scorch floor patches beneath Hangar fire anchors (SW Bay & North Crate bay)
    bm_add_cylinder(bm_arch, (84.5, -18.5, 0.010), 2.45, 2.05, 0.012, segments=24, mat_idx=9)
    bm_add_cylinder(bm_arch, (97.8, 22.0, 0.010), 1.90, 1.55, 0.012, segments=24, mat_idx=9)

    # 10 Low Sculpted Fuel/Power Umbilical Pylons (~0.95m tall tactical cover, safely clear of ships, droids & stairs!)
    umbilical_specs = [
        ((97.25, 19.4), 0.0),
        ((109.5, 19.4), 0.0),
        ((121.2, 18.2), math.radians(-18.0)),
        ((97.25, -19.4), math.pi),
        ((109.5, -19.4), math.pi),
        ((121.2, -18.2), math.radians(198.0)),
        ((101.2, 5.8), math.pi * 0.5),
        ((101.2, -5.8), -math.pi * 0.5),
        ((116.5, 5.6), math.pi * 0.5),
        ((116.5, -5.6), -math.pi * 0.5),
    ]
    for u_xy, u_yaw in umbilical_specs:
        _bm_add_hangar_umbilical_pylon(
            bm_arch, bm_col, u_xy, u_yaw,
            mat_steel=6, mat_bronze=4, mat_amber=10, mat_cyan=12,
        )

    # =========================================================================
    # B. Vaulted Cathedral-Hangar Roof (Z=14.5..18.5), 6 Arched 24-Seg Ribs,
    #    Side Buttressed Walls (Y=±26.0) & Exterior Battered Facade Cladding
    # =========================================================================
    # North & South Perimeter Walls (interior monolithic_warm + exterior battered terrace_facade)
    for sy in (-1.0, 1.0):
        # Interior wall shell (Y = ±26.35, Z = [0.0, 15.2])
        bm_add_box(bm_arch, (102.2, sy * 26.35, 7.60), (48.4, 0.70, 15.2), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (102.2, sy * 26.35, 7.60), (48.4, 0.78, 15.2), bevel=0.0, mat_idx=0)
        # Exterior dark weathered battered Temple facade cladding + cornice (cohesive from Terrace & skyline!)
        bm_add_box(bm_arch, (102.2, sy * 27.10, 8.00), (49.2, 0.90, 16.0), bevel=0.08, mat_idx=3)
        bm_add_box(bm_arch, (102.2, sy * 27.25, 16.05), (49.6, 1.35, 0.72), bevel=0.06, mat_idx=4)
        # Continuous lower armored steel & bronze bumper dado along interior side walls (Z=0..1.55)
        bm_add_box(bm_arch, (102.2, sy * 25.86, 0.78), (47.4, 0.30, 1.56), bevel=0.03, mat_idx=6)
        bm_add_box(bm_arch, (102.2, sy * 25.72, 1.58), (47.4, 0.36, 0.14), bevel=0.02, mat_idx=4)
        # Upper warm horizontal architectural cornice & indirect bronze frieze (Z=10.8)
        bm_add_box(bm_arch, (102.2, sy * 25.78, 10.80), (47.4, 0.44, 0.38), bevel=0.03, mat_idx=4)
        # Sloped exterior Temple buttress ribs every 8.0m along North & South facades
        for bx_ext in (82.0, 90.0, 98.0, 106.0, 114.0, 122.0):
            bm_add_box(
                bm_arch, (bx_ext, sy * 28.05, 7.80), (1.20, 1.65, 15.6),
                bevel=0.08, mat_idx=3, rot_euler=(sy * math.radians(5.5), 0.0, 0.0),
            )
            bm_add_box(bm_arch, (bx_ext, sy * 28.65, 0.55), (1.42, 1.60, 1.10), bevel=0.05, mat_idx=4)

        # Recessed architectural wall ventilation louver bays & amber sconce headers between piers
        for bay_x in (90.0, 98.0, 106.0, 114.0, 121.5):
            # Framed steel louver recess (Z=3.2..8.6)
            bm_add_box(bm_arch, (bay_x, sy * 25.92, 5.90), (5.20, 0.24, 5.40), bevel=0.03, mat_idx=8)
            for s_post in (-2.55, 0.0, 2.55):
                bm_add_box(bm_arch, (bay_x + s_post, sy * 25.78, 5.90), (0.24, 0.28, 5.50), bevel=0.02, mat_idx=4)
            # Real 3D angled dark-steel ventilation louver slats
            for lz_i in range(9):
                lz = 3.55 + lz_i * 0.58
                bm_add_box(
                    bm_arch, (bay_x, sy * 25.82, lz), (4.86, 0.20, 0.14),
                    bevel=0.012, mat_idx=6, rot_euler=(sy * math.radians(24.0), 0.0, 0.0),
                )
            # Glowing warm-amber horizontal architectural valance bar above each bay
            bm_add_box(bm_arch, (bay_x, sy * 25.74, 9.25), (4.80, 0.14, 0.22), bevel=0.015, mat_idx=10)

    # 6 Monumental 24-Segment Vaulted Arched Brushed-Bronze & Stone Roof Ribs + Grounded Wall Piers
    rib_xs = (86.0, 94.0, 102.0, 110.0, 118.0, 125.0)
    for rx in rib_xs:
        for sy in (-1.0, 1.0):
            # Multi-layered interior structural wall pier supporting arch spring
            bm_add_box(bm_arch, (rx, sy * 25.45, 7.00), (1.35, 1.25, 14.0), bevel=0.06, mat_idx=2)
            bm_add_box(bm_col, (rx, sy * 25.45, 7.00), (1.40, 1.30, 14.0), bevel=0.0, mat_idx=0)
            bm_add_box(bm_arch, (rx, sy * 25.20, 0.65), (1.62, 1.65, 1.30), bevel=0.05, mat_idx=4)
            # Crimson porphyry Temple accent pilaster inset echoing Grand Hall & Dojo!
            bm_add_box(bm_arch, (rx, sy * 24.80, 7.20), (0.68, 0.22, 11.4), bevel=0.03, mat_idx=15)
            # Vertical glowing amber wall-wash sconce strips on pier faces (Z=2.6..5.6)
            bm_add_box(bm_arch, (rx, sy * 24.66, 4.10), (0.20, 0.10, 2.85), bevel=0.015, mat_idx=10)
            # Bronze upper corbel capital flaring into vaulted rib spring
            bm_add_box(bm_arch, (rx, sy * 25.05, 13.45), (1.68, 1.85, 0.90), bevel=0.06, mat_idx=4)

        # Monumental 24-segment curved stone & nested brushed-bronze roof arch ribs spanning Y=[-26, +26]
        bm_add_arch_rib(
            bm_arch, (rx, 0.0, 13.80), span_x=52.0, rise_z=4.40,
            depth_y=1.28, thickness=0.78, axis="Y", segments=24, pointed=False, mat_idx=2,
        )
        bm_add_arch_rib(
            bm_arch, (rx, 0.0, 13.72), span_x=51.5, rise_z=4.22,
            depth_y=0.68, thickness=0.28, axis="Y", segments=24, pointed=False, mat_idx=4,
        )
        bm_add_arch_rib(
            bm_arch, (rx, 0.0, 13.66), span_x=51.2, rise_z=4.14,
            depth_y=0.24, thickness=0.14, axis="Y", segments=24, pointed=False, mat_idx=6,
        )

    # Watertight 24-Segment Curved Vaulted Roof Shell (interior dark coffered stone + exterior battered Temple roof!)
    vault_segs = 24
    x0_v, x1_v = 78.0, 126.4
    inner_0, inner_1 = [], []
    outer_0, outer_1 = [], []
    for i in range(vault_segs + 1):
        t = i / float(vault_segs)
        ang = math.pi * (1.0 - t)  # pi (-Y) -> 0 (+Y)
        yi = math.cos(ang) * 26.20
        zi = 14.38 + math.sin(ang) * 4.36
        # Smooth stepped battered exterior roof silhouette (parapet Z=16.0 sloping up to flat Temple crown Z=19.25)
        yo = math.cos(ang) * 27.35
        if abs(yo) >= 14.5:
            frac = (27.35 - abs(yo)) / (27.35 - 14.5)
            zo = 16.05 + frac * 3.20
        else:
            zo = 19.25
        inner_0.append(bm_arch.verts.new((x0_v, yi, zi)))
        inner_1.append(bm_arch.verts.new((x1_v, yi, zi)))
        outer_0.append(bm_arch.verts.new((x0_v, yo, zo)))
        outer_1.append(bm_arch.verts.new((x1_v, yo, zo)))
    for i in range(vault_segs):
        # Interior vaulted ceiling soffit (faces downward into Hangar)
        f_in = bm_arch.faces.new((inner_0[i], inner_1[i], inner_1[i + 1], inner_0[i + 1]))
        f_in.material_index = 8
        # Exterior Temple battered roof cladding (faces upward/outward to Coruscant sky)
        f_out = bm_arch.faces.new((outer_0[i], outer_0[i + 1], outer_1[i + 1], outer_1[i]))
        f_out.material_index = 3
        # West & East watertight vault gable end-caps between inner arch & outer roof
        f_w = bm_arch.faces.new((inner_0[i], inner_0[i + 1], outer_0[i + 1], outer_0[i]))
        f_w.material_index = 3
        f_e = bm_arch.faces.new((inner_1[i], outer_1[i], outer_1[i + 1], inner_1[i + 1]))
        f_e.material_index = 3
    # Close side wall roof soffit ledges at i=0 (-Y) and i=vault_segs (+Y)
    bm_arch.faces.new((inner_0[0], outer_0[0], outer_1[0], inner_1[0])).material_index = 3
    bm_arch.faces.new((inner_0[-1], inner_1[-1], outer_1[-1], outer_0[-1])).material_index = 3
    # Exterior bronze crown trim rails running along roof ridge (Y=±14.5, Z=19.25)
    for sy_r in (-14.5, 14.5):
        bm_add_box(bm_arch, (102.2, sy_r, 19.32), (48.8, 0.55, 0.30), bevel=0.04, mat_idx=4)

    # Longitudinal Coffered Purlin Beams & Overhead Glowing Hangar Strip Luminaires + Exhaust Grilles
    for py_p in (-17.5, -9.2, 0.0, 9.2, 17.5):
        p_ang = math.acos(max(-1.0, min(1.0, py_p / 26.0)))
        pz = 14.20 + math.sin(p_ang) * 4.30
        bm_add_box(bm_arch, (102.2, py_p, pz), (47.4, 0.62, 0.52), bevel=0.03, mat_idx=4)
    # Glowing recessed warm-white & amber overhead hangar luminaire bays + exhaust grilles
    for bay_x in (82.0, 90.0, 98.0, 106.0, 114.0, 121.5):
        for ly_l in (-13.4, 0.0, 13.4):
            l_ang = math.acos(max(-1.0, min(1.0, ly_l / 26.0)))
            lz = 14.28 + math.sin(l_ang) * 4.32
            tilt_x = math.atan2(-ly_l, 26.0 * max(0.2, math.sin(l_ang))) * 0.45
            # Dark steel luminaire housing frame
            bm_add_box(bm_arch, (bay_x, ly_l, lz), (5.6, 1.45, 0.28), bevel=0.03, mat_idx=6, rot_euler=(tilt_x, 0.0, 0.0))
            # Crisp glowing overhead hangar strip diffuser + warm amber twin accent bars
            bm_add_box(bm_arch, (bay_x, ly_l, lz - 0.14), (5.1, 0.72, 0.08), bevel=0.01, mat_idx=11, rot_euler=(tilt_x, 0.0, 0.0))
            for sy_acc in (-0.54, 0.54):
                bm_add_box(bm_arch, (bay_x, ly_l + sy_acc, lz - 0.12), (5.2, 0.10, 0.06), bevel=0.008, mat_idx=10, rot_euler=(tilt_x, 0.0, 0.0))
        # Recessed ceiling ventilation exhaust grilles at Y=±4.6
        for gy_v in (-4.6, 4.6):
            g_ang = math.acos(max(-1.0, min(1.0, gy_v / 26.0)))
            gz = 14.32 + math.sin(g_ang) * 4.32
            bm_add_box(bm_arch, (bay_x, gy_v, gz), (4.4, 2.2, 0.22), bevel=0.02, mat_idx=6)
            for gs_i in range(-2, 3):
                bm_add_box(bm_arch, (bay_x + gs_i * 0.76, gy_v, gz - 0.12), (0.14, 1.95, 0.10), bevel=0.01, mat_idx=4)

    # High Overhead Starfighter Maintenance Crane Bridge at X=102.0, Z=13.4m (visual only!)
    _bm_add_hangar_crane_bridge(
        bm_arch, x_pos=102.0, z_rail=13.40,
        mat_steel=6, mat_bronze=4, mat_antique=5, mat_amber=10, mat_red=13,
    )

    # =========================================================================
    # C. West Wall (X=78.40), Dual Seamless Portals, West Flight-Control
    #    Mezzanine (X=[78.76, 86.2], Z=4.60), Overhead Bridge & Twin Stairs
    # =========================================================================
    # West wall spans X=[78.04, 78.76] (zero Z-fighting with Dojo East wall [78.00, 78.70]!)
    # Open at Portal 1 (Dojo: Y=[-2.3, +2.3], Z=[0, 4.5]) and SE Corridor Portal (Y=[-25.5, -21.5], Z=[0, 4.15])
    for y0_w, y1_w in ((-26.4, -25.5), (-21.5, -2.3), (2.3, 26.4)):
        bm_add_box(bm_arch, (78.40, 0.5 * (y0_w + y1_w), 7.20), (0.72, y1_w - y0_w, 14.40), bevel=0.02, mat_idx=2)
        bm_add_box(bm_col, (78.40, 0.5 * (y0_w + y1_w), 7.20), (0.72, y1_w - y0_w, 14.40), bevel=0.0, mat_idx=0)
    # Lintel above Portal 1 (Dojo: Z=4.50..14.40) & Lintel above SE Corridor Portal (Z=4.15..14.40)
    bm_add_box(bm_arch, (78.40, 0.0, 9.45), (0.72, 4.70, 9.90), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (78.40, 0.0, 9.45), (0.72, 4.70, 9.90), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (78.40, -23.5, 9.275), (0.72, 4.10, 10.25), bevel=0.02, mat_idx=2)
    bm_add_box(bm_col, (78.40, -23.5, 9.275), (0.72, 4.10, 10.25), bevel=0.0, mat_idx=0)
    # Watertight closed-manifold West gable prism closing Z=[14.00 .. outer_roof(Y)] with ZERO leaks & outward normals!
    g_segs = 24
    g_bot_w, g_top_w, g_bot_e, g_top_e = [], [], [], []
    for i in range(g_segs + 1):
        ang = math.pi * (1.0 - i / float(g_segs))
        gy = math.cos(ang) * 26.85
        if abs(gy) >= 14.5:
            frac = max(0.0, (27.35 - abs(gy)) / (27.35 - 14.5))
            gz = 16.05 + frac * 3.15
        else:
            gz = 19.20
        g_bot_w.append(bm_arch.verts.new((78.00, gy, 13.90)))
        g_top_w.append(bm_arch.verts.new((78.00, gy, gz)))
        g_bot_e.append(bm_arch.verts.new((78.76, gy, 13.90)))
        g_top_e.append(bm_arch.verts.new((78.76, gy, gz)))
    for i in range(g_segs):
        bm_arch.faces.new((g_bot_e[i], g_bot_e[i + 1], g_top_e[i + 1], g_top_e[i])).material_index = 2
        bm_arch.faces.new((g_bot_w[i], g_top_w[i], g_top_w[i + 1], g_bot_w[i + 1])).material_index = 3
        bm_arch.faces.new((g_top_w[i], g_top_e[i], g_top_e[i + 1], g_top_w[i + 1])).material_index = 3
        bm_arch.faces.new((g_bot_w[i], g_bot_w[i + 1], g_bot_e[i + 1], g_bot_e[i])).material_index = 2
    bm_arch.faces.new((g_bot_w[0], g_bot_e[0], g_top_e[0], g_top_w[0])).material_index = 3
    bm_arch.faces.new((g_bot_w[-1], g_top_w[-1], g_top_e[-1], g_bot_e[-1])).material_index = 3
    # Cohesive dark weathered exterior Temple cladding on exposed West flank wings (outside Dojo Y=[-18.4,+18.4] & Corridor!)
    bm_add_box(bm_arch, (77.96, 22.8, 8.0), (0.16, 8.8, 16.0), bevel=0.04, mat_idx=3)
    bm_add_box(bm_arch, (77.96, -22.8, 11.0), (0.16, 8.8, 10.0), bevel=0.04, mat_idx=3)
    bm_add_box(bm_arch, (77.96, -19.6, 3.0), (0.16, 2.4, 6.0), bevel=0.04, mat_idx=3)

    # Hangar-side Monumental Arched Surround framing Dojo Portal 1 (X=78.76..79.28, clear Y=[-2.3,+2.3], Z=[0,4.32])
    for sy_p1 in (-1.0, 1.0):
        bm_add_box(bm_arch, (79.00, sy_p1 * 2.66, 2.15), (0.52, 0.72, 4.30), bevel=0.05, mat_idx=2)
        bm_add_box(bm_arch, (79.02, sy_p1 * 2.38, 2.15), (0.56, 0.18, 4.30), bevel=0.025, mat_idx=4)
        bm_add_box(bm_arch, (79.06, sy_p1 * 2.66, 0.36), (0.64, 0.90, 0.72), bevel=0.04, mat_idx=4)
        bm_add_box(bm_arch, (79.28, sy_p1 * 2.70, 2.25), (0.12, 0.24, 1.15), bevel=0.02, mat_idx=10)
    bm_add_arch_rib(bm_arch, (79.00, 0.0, 2.68), span_x=4.60, rise_z=1.64, depth_y=0.52, thickness=0.52, axis="Y", segments=24, mat_idx=4)
    # Full Temple Portal Frame on SE Hangar Access Corridor Portal (X=78.40, Y=-23.5, width=4.0, height=4.15)
    bm_add_temple_portal_frame(
        bm_arch, bm_col, (78.40, -23.5, 0.0),
        width=4.0, height=4.15, wall_thick=0.76, normal_axis="X",
        mat_stone=2, mat_bronze=4, mat_door=14, mat_sconce=10, open_doors=True,
    )

    # Upper West Wall Cathedral Articulation (pilasters + warm amber vertical light slits Z=6.2..13.5)
    for wy_sl in (-19.0, -13.0, -7.0, 0.0, 7.0, 13.0, 19.0):
        bm_add_box(bm_arch, (78.92, wy_sl, 10.6), (0.44, 0.92, 9.6), bevel=0.04, mat_idx=4)
        if abs(wy_sl) > 1.0:
            bm_add_box(bm_arch, (78.88, wy_sl - (3.0 if wy_sl > 0 else -3.0), 10.8), (0.14, 0.26, 4.8), bevel=0.015, mat_idx=10)
    # Grand Jedi Hangar Wing Emblem Wall Frame high on West Wall center (Z=11.6)
    bm_add_torus_ring(bm_arch, (78.95, 0.0, 12.2), 2.35, 0.16, major_segs=36, minor_segs=24, mat_idx=5, rot_euler=(0.0, math.pi * 0.5, 0.0))
    bm_add_torus_ring(bm_arch, (78.98, 0.0, 12.2), 1.65, 0.10, major_segs=36, minor_segs=24, mat_idx=4, rot_euler=(0.0, math.pi * 0.5, 0.0))

    # West Flight-Control Mezzanine Deck (Z=4.60) with Contoured Central Observation Bridge Prow:
    # - Central Flight-Control Bridge Prow: X=[78.76, 86.20], Y=[-7.6, +7.6] (cantilevered proud over Hangar Bay!)
    # - Recessed Side Gallery Walkways: X=[78.76, 81.80], Y=[-18.2, -7.6] & [+7.6, +19.4] (3.04m wide walkable!)
    # - North & South Stair Landing Wings: X=[78.76, 86.20], Y=[-25.8, -18.2] & [+19.4, +25.8]
    mezz_decks = [
        (78.76, 86.20, -25.8, -18.2, 0.40),  # South stair landing wing
        (78.76, 81.80, -18.2, -7.6,  0.40),  # South recessed gallery walkway
        (78.76, 86.20, -7.6,   7.6,  0.28),  # Central Flight-Control Bridge prow (sleek 0.28m span over Dojo portal!)
        (78.76, 81.80,  7.6,  19.4,  0.40),  # North recessed gallery walkway
        (78.76, 86.20,  19.4, 25.8,  0.40),  # North stair landing wing
    ]
    for x0_m, x1_m, y0_m, y1_m, th_m in mezz_decks:
        cx_m, sx_m = 0.5 * (x0_m + x1_m), x1_m - x0_m
        cy_m, sy_m = 0.5 * (y0_m + y1_m), y1_m - y0_m
        bm_add_box(bm_arch, (cx_m, cy_m, 4.60 - th_m * 0.5), (sx_m, sy_m, th_m), bevel=0.03, mat_idx=0)
        bm_add_box(bm_col, (cx_m, cy_m, 4.60 - th_m * 0.5), (sx_m, sy_m, th_m), bevel=0.0, mat_idx=0)
        # Beveled brushed-bronze fascia cornice along exposed East deck lip
        bm_add_box(bm_arch, (x1_m + 0.06, cy_m, 4.44), (0.32, sy_m + 0.16, 0.40), bevel=0.035, mat_idx=4)
    # Recessed honed travertine central walkway strip running along the West gallery spine (X=[79.6, 81.2])
    bm_add_box(bm_arch, (80.40, 0.0, 4.606), (1.60, 50.6, 0.012), bevel=0.0, mat_idx=7)
    bm_add_box(bm_arch, (83.40, 0.0, 4.606), (3.80, 14.2, 0.012), bevel=0.0, mat_idx=7)

    # Sculpted Mezzanine Support Columns (wide open under Y=[-6.5,+6.5] Dojo portal, Y=[-25.8,-20.5] SE Corridor exit & burning_debris!)
    mezz_cols = [
        (85.65, -7.2),
        (85.65,  7.2),
        (81.40, -13.0),
        (81.40, -18.4),
        (81.40,  13.5),
        (85.65,  19.8),
    ]
    for cx_col, cy_col in mezz_cols:
        bm_add_revolved_profile(
            bm_arch, (cx_col, cy_col),
            [(0.58, 0.0), (0.52, 0.36), (0.40, 0.72), (0.36, 3.85), (0.50, 4.22)],
            segments=24, mat_idx=4,
        )
        bm_add_cylinder(bm_arch, (cx_col, cy_col, 2.25), 0.38, 0.36, 2.95, segments=24, mat_idx=15)
        bm_add_cylinder(bm_col, (cx_col, cy_col, 2.15), 0.48, 0.42, 4.30, segments=12, mat_idx=0)
        bm_add_cylinder(bm_arch, (cx_col - 0.42, cy_col, 3.30), 0.06, 0.12, 0.24, segments=24, mat_idx=10)
    # Grand bronze archway soffit frame marking the central Dojo->Hangar opening under the Flight Control Bridge!
    bm_add_arch_rib(bm_arch, (85.95, 0.0, 2.85), span_x=13.6, rise_z=1.45, depth_y=0.68, thickness=0.34, axis="Y", segments=24, mat_idx=4)

    # Flight-Control Observation Bridge Overhead Structure (Y=[-7.6, +7.6], X=[78.8, 86.7], Z=[4.60, 8.75])
    # Cantilevered forward observation deck brow & low beveled console bulkhead
    bm_add_box(bm_arch, (86.42, 0.0, 4.50), (0.64, 15.6, 0.34), bevel=0.04, mat_idx=6)
    bm_add_box(bm_arch, (86.52, 0.0, 5.04), (0.34, 15.4, 0.88), bevel=0.04, mat_idx=4)
    bm_add_box(bm_col, (86.52, 0.0, 5.15), (0.42, 15.4, 1.10), bevel=0.0, mat_idx=0)
    # Overhanging brushed-bronze control bridge roof canopy (Z=8.35..8.82)
    bm_add_box(bm_arch, (83.15, 0.0, 8.58), (8.60, 16.0, 0.46), bevel=0.05, mat_idx=4)
    bm_add_box(bm_arch, (83.20, 0.0, 8.32), (7.80, 15.0, 0.10), bevel=0.02, mat_idx=6)
    bm_add_box(bm_arch, (84.60, 0.0, 8.26), (0.32, 13.6, 0.06), bevel=0.01, mat_idx=11)
    # 7 Angled outward-raked brushed-bronze structural window mullions spanning bulkhead to canopy brow
    for my_m in (-7.2, -4.8, -2.4, 0.0, 2.4, 4.8, 7.2):
        bm_add_box(
            bm_arch, (86.88, my_m, 6.95), (0.28, 0.24, 3.25),
            bevel=0.025, mat_idx=4, rot_euler=(0.0, math.radians(12.0), 0.0),
        )
        bm_add_box(
            bm_arch, (86.72, my_m, 6.95), (0.10, 0.10, 3.10),
            bevel=0.01, mat_idx=6, rot_euler=(0.0, math.radians(12.0), 0.0),
        )
    # Open glazed-style bronze flank mullions on North & South prow sides (X=[81.8, 86.5], Y=±7.60 — ZERO opaque wall blocking views!)
    for sy_br in (-7.60, 7.60):
        bm_add_box(bm_arch, (84.15, sy_br, 5.04), (4.70, 0.28, 0.88), bevel=0.03, mat_idx=4)
        bm_add_box(bm_col, (84.15, sy_br, 5.14), (4.75, 0.34, 1.08), bevel=0.0, mat_idx=0)
        for mx_fl in (82.0, 84.3):
            bm_add_box(bm_arch, (mx_fl, sy_br, 6.90), (0.22, 0.22, 3.30), bevel=0.02, mat_idx=4)
        # Subtle glowing cyan prow accent stripe along exterior bridge fascia
        bm_add_box(bm_arch, (84.20, sy_br + (0.15 if sy_br > 0 else -0.15), 4.46), (4.40, 0.06, 0.10), bevel=0.01, mat_idx=12)
    # 3 Glowing Cyan Holo-Tactical Flight Control Consoles inside the Observation Bridge (clear of gold droid at (83.2, 5.2, 4.6)!)
    for cy_con in (-4.4, 0.0, 4.4):
        _bm_add_hangar_flight_console(
            bm_arch, bm_col, (85.10, cy_con, 4.60), yaw=0.0,
            mat_steel=6, mat_bronze=4, mat_cyan=12, mat_amber=10,
        )

    # Open-Rail Brushed-Bronze Mezzanine Gallery Balustrades hugging exact contoured deck edges (+ solid colliders!)
    # Gaps strictly at North stair top landing Y=[+21.4, +24.2] & South stair top landing Y=[-21.2, -18.8]
    def _add_mezz_rail_y(rx_rail: float, y0_b: float, y1_b: float) -> None:
        seg_len = y1_b - y0_b
        ym = 0.5 * (y0_b + y1_b)
        bm_add_box(bm_arch, (rx_rail, ym, 4.72), (0.26, seg_len, 0.24), bevel=0.03, mat_idx=4)
        bm_add_box(bm_arch, (rx_rail, ym, 5.16), (0.09, seg_len, 0.07), bevel=0.012, mat_idx=6)
        bm_add_box(bm_arch, (rx_rail, ym, 5.54), (0.16, seg_len + 0.08, 0.09), bevel=0.02, mat_idx=4)
        n_st = max(2, int(round(seg_len / 2.6)) + 1)
        for ks in range(n_st):
            ys = y0_b + (seg_len * ks / max(1, n_st - 1))
            bm_add_box(bm_arch, (rx_rail, ys, 5.10), (0.13, 0.13, 0.86), bevel=0.02, mat_idx=4)
        bm_add_box(bm_col, (rx_rail, ym, 5.14), (0.32, seg_len, 1.08), bevel=0.0, mat_idx=0)

    def _add_mezz_rail_x(ry_rail: float, x0_b: float, x1_b: float) -> None:
        seg_len = x1_b - x0_b
        xm = 0.5 * (x0_b + x1_b)
        bm_add_box(bm_arch, (xm, ry_rail, 4.72), (seg_len, 0.26, 0.24), bevel=0.03, mat_idx=4)
        bm_add_box(bm_arch, (xm, ry_rail, 5.16), (seg_len, 0.09, 0.07), bevel=0.012, mat_idx=6)
        bm_add_box(bm_arch, (xm, ry_rail, 5.54), (seg_len + 0.08, 0.16, 0.09), bevel=0.02, mat_idx=4)
        for xs in (x0_b, 0.5 * (x0_b + x1_b), x1_b):
            bm_add_box(bm_arch, (xs, ry_rail, 5.10), (0.13, 0.13, 0.86), bevel=0.02, mat_idx=4)
        bm_add_box(bm_col, (xm, ry_rail, 5.14), (seg_len, 0.32, 1.08), bevel=0.0, mat_idx=0)

    _add_mezz_rail_y(86.10, -25.6, -21.25)   # South landing edge (South of South stair)
    _add_mezz_rail_y(86.10, -18.75, -18.20)  # South landing short return corner
    _add_mezz_rail_x(-18.20, 81.70, 86.10)   # Step-in return rail to South recessed gallery
    _add_mezz_rail_y(81.70, -18.20, -7.65)   # South recessed gallery railing (leaves (82.5,-11.5,5.4) 100% clear!)
    _add_mezz_rail_y(81.70,  7.65,  19.40)   # North recessed gallery railing
    _add_mezz_rail_x(19.40,  81.70, 86.10)   # Step-out return rail to North landing wing
    _add_mezz_rail_y(86.10,  19.40, 21.45)   # North landing edge (South of North stair)
    _add_mezz_rail_y(86.10,  24.15, 25.60)   # North landing edge (North of North stair)

    # Twin Walkable Stone-and-Bronze Mezzanine Stairs (X=95.0, Z=0.0 -> X=86.2, Z=4.60)
    # North Stair hugs North wall at Y=+22.8; South Stair at Y=-20.0 (100% clear of SE Corridor Portal Y=[-25.5,-21.5] & Ship Bay S1!)
    bm_add_stair_flight(
        bm_st_vis, bm_st_col,
        (95.0, 22.8, 0.0), (86.2, 22.8, 4.60),
        width=2.4, step_count=16, mat_tread=7, mat_trim=4,
        add_balustrades=True, balustrade_height=0.98, balustrade_thick=0.26,
    )
    bm_add_stair_flight(
        bm_st_vis, bm_st_col,
        (95.0, -20.0, 0.0), (86.2, -20.0, 4.60),
        width=2.2, step_count=16, mat_tread=7, mat_trim=4,
        add_balustrades=True, balustrade_height=0.98, balustrade_thick=0.24,
    )

    # =========================================================================
    # D. Monumental East Coruscant Skyline Launch Aperture (X=126.0, Y=[-20.5, +20.5], Z=[0.0, 14.0])
    # =========================================================================
    for sy in (-1.0, 1.0):
        # Massive battered flanking Temple stone buttresses (Y=±[20.5, 26.8], Z=[0, 18.8])
        bm_add_box(bm_arch, (126.2, sy * 23.65, 9.40), (3.80, 6.30, 18.80), bevel=0.14, mat_idx=3)
        bm_add_box(bm_col, (126.2, sy * 23.65, 9.40), (3.80, 6.30, 18.80), bevel=0.0, mat_idx=0)
        # Sloped outer battered shoulder fin facing East Coruscant skyline
        bm_add_box(
            bm_arch, (127.8, sy * 24.4, 9.0), (2.2, 3.8, 18.4),
            bevel=0.12, mat_idx=3, rot_euler=(0.0, math.radians(-7.5), 0.0),
        )
        # Bronze monumental plinth & inner dark-steel magnetic containment emitter channel at Y=±20.5
        bm_add_box(bm_arch, (126.2, sy * 23.4, 0.72), (4.30, 6.60, 1.44), bevel=0.06, mat_idx=4)
        bm_add_box(bm_arch, (125.6, sy * 20.42, 7.00), (1.15, 0.42, 14.0), bevel=0.04, mat_idx=6)
        # Glowing cyan magnetic field emitter bar & warm vertical amber guide lights
        bm_add_box(bm_arch, (125.6, sy * 20.18, 7.00), (0.20, 0.10, 13.6), bevel=0.01, mat_idx=12)
        for az_l in (2.2, 5.4, 8.6, 11.8):
            bm_add_box(bm_arch, (124.25, sy * 21.8, az_l), (0.16, 0.48, 1.45), bevel=0.02, mat_idx=10)
        # Outer red aviation warning beacons flanking the East launch aperture
        bm_add_cylinder(bm_arch, (128.4, sy * 21.2, 13.8), 0.24, 0.20, 0.42, segments=24, mat_idx=6)
        bm_add_cylinder(bm_arch, (128.4, sy * 21.2, 14.12), 0.18, 0.14, 0.24, segments=24, mat_idx=13)

    # Massive Beveled Bronze & Dark-Steel Blast Lintel spanning Y=[-26.8, +26.8], Z=[14.0, 18.8]
    bm_add_box(bm_arch, (126.1, 0.0, 16.40), (3.40, 53.6, 4.80), bevel=0.14, mat_idx=3)
    bm_add_box(bm_col, (126.1, 0.0, 16.40), (3.40, 53.6, 4.80), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (126.1, 0.0, 14.18), (3.75, 42.4, 0.65), bevel=0.06, mat_idx=4)
    bm_add_box(bm_arch, (126.4, 0.0, 18.85), (4.10, 54.4, 0.85), bevel=0.08, mat_idx=4)
    # Retracted armored dark-steel blast-shutter teeth + overhead cyan mag-field emitter bar at Z=13.85
    for ty_sh in range(-18, 19, 3):
        bm_add_box(bm_arch, (126.3, float(ty_sh), 13.94), (1.35, 2.20, 0.34), bevel=0.04, mat_idx=6)
    bm_add_box(bm_arch, (125.6, 0.0, 13.84), (0.24, 40.6, 0.14), bevel=0.01, mat_idx=12)
    bm_add_box(bm_arch, (124.35, 0.0, 14.35), (0.14, 38.0, 0.20), bevel=0.015, mat_idx=10)

    # =========================================================================
    # E. SE Hangar Access Corridor (X=[56.3, 78.3], Y=[-28.0, -21.0], Z=[0.0, 5.8])
    #    Connects SE Guardhouse Portal 2 (X=56.0, Y=[-26.5,-22.5]) to Hangar West Portal (X=78.0, Y=[-25.5,-21.5])
    # =========================================================================
    # Corridor floor & structural under-plinth
    bm_add_box(bm_arch, (67.30, -24.5, -0.35), (22.00, 7.60, 0.70), bevel=0.02, mat_idx=0)
    bm_add_box(bm_col, (67.30, -24.5, -0.35), (22.00, 7.60, 0.70), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (67.30, -24.5, -2.60), (21.60, 7.20, 3.80), bevel=0.14, mat_idx=3)
    # Recessed honed travertine central walkway strip & bronze floor borders
    bm_add_box(bm_arch, (67.30, -24.5, 0.005), (21.40, 2.60, 0.010), bevel=0.0, mat_idx=7)
    for sy_tr in (-25.88, -23.12):
        bm_add_box(bm_arch, (67.30, sy_tr, 0.008), (21.40, 0.18, 0.012), bevel=0.004, mat_idx=4)

    # Corridor North wall (Y=-21.0..-20.3) & South wall (Y=-28.7..-28.0) with exterior Temple facade cladding
    bm_add_box(bm_arch, (67.20, -20.65, 2.95), (22.40, 0.70, 5.90), bevel=0.02, mat_idx=8)
    bm_add_box(bm_col, (67.20, -20.65, 2.95), (22.40, 0.74, 5.90), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (67.20, -28.35, 2.95), (22.40, 0.70, 5.90), bevel=0.02, mat_idx=8)
    bm_add_box(bm_col, (67.20, -28.35, 2.95), (22.40, 0.74, 5.90), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (67.20, -28.90, 3.15), (22.60, 0.55, 6.30), bevel=0.06, mat_idx=3)
    # Corridor West closure wall at X=[56.04, 56.74] matching Portal 2 opening Y=[-26.5, -22.5], Z=[0.0, 4.15]
    for y0_c, y1_c in ((-28.7, -26.5), (-22.5, -20.3)):
        bm_add_box(bm_arch, (56.39, 0.5 * (y0_c + y1_c), 2.95), (0.70, y1_c - y0_c, 5.90), bevel=0.02, mat_idx=8)
        bm_add_box(bm_col, (56.39, 0.5 * (y0_c + y1_c), 2.95), (0.70, y1_c - y0_c, 5.90), bevel=0.0, mat_idx=0)
    bm_add_box(bm_arch, (56.39, -24.5, 5.025), (0.70, 4.10, 1.75), bevel=0.02, mat_idx=8)
    bm_add_box(bm_col, (56.39, -24.5, 5.025), (0.70, 4.10, 1.75), bevel=0.0, mat_idx=0)
    # Corridor-side bronze reveal trim framing Portal 2
    for sy_p2 in (-26.62, -22.38):
        bm_add_box(bm_arch, (56.86, sy_p2, 2.08), (0.28, 0.28, 4.16), bevel=0.025, mat_idx=4)
    bm_add_arch_rib(bm_arch, (56.86, -24.5, 2.45), span_x=4.0, rise_z=1.70, depth_y=0.28, thickness=0.28, axis="Y", segments=24, mat_idx=4)

    # Corridor East end-cap closing Y=[-28.7, -25.5] at X=78.40 cleanly into Hangar South wall (100% watertight!)
    bm_add_box(bm_arch, (78.40, -27.10, 2.95), (0.72, 3.20, 5.90), bevel=0.02, mat_idx=8)
    bm_add_box(bm_col, (78.40, -27.10, 2.95), (0.74, 3.20, 5.90), bevel=0.0, mat_idx=0)

    # Watertight Coffered Corridor Ceiling Slab (Z=5.80..6.45) + exterior dark roof
    bm_add_box(bm_arch, (67.20, -24.5, 6.125), (22.60, 8.60, 0.65), bevel=0.04, mat_idx=3)
    bm_add_box(bm_col, (67.20, -24.5, 6.125), (22.60, 8.60, 0.65), bevel=0.0, mat_idx=0)

    # 5 Sculpted 24-Segment Ribbed Bronze Corridor Archways + Wall Sconces + Overhead Light Strips
    for cx_rib in (59.5, 63.5, 67.5, 71.5, 75.5):
        for sy_c in (-1.0, 1.0):
            py_c = -24.5 + sy_c * 3.32
            bm_add_box(bm_arch, (cx_rib, py_c, 1.95), (0.56, 0.44, 3.90), bevel=0.03, mat_idx=2)
            bm_add_box(bm_arch, (cx_rib, py_c, 0.22), (0.72, 0.58, 0.44), bevel=0.03, mat_idx=4)
            bm_add_box(bm_col, (cx_rib, py_c, 1.95), (0.60, 0.48, 3.90), bevel=0.0, mat_idx=0)
            bm_add_cylinder(bm_arch, (cx_rib, py_c - sy_c * 0.28, 2.65), 0.06, 0.12, 0.26, segments=24, mat_idx=10)
        bm_add_arch_rib(bm_arch, (cx_rib, -24.5, 3.85), span_x=6.64, rise_z=1.78, depth_y=0.52, thickness=0.32, axis="Y", segments=24, mat_idx=4)
    for cx_lit in (58.0, 61.5, 65.5, 69.5, 73.5, 76.8):
        bm_add_box(bm_arch, (cx_lit, -24.5, 5.74), (1.76, 0.56, 0.14), bevel=0.02, mat_idx=6)
        bm_add_box(bm_arch, (cx_lit, -24.5, 5.66), (1.56, 0.24, 0.05), bevel=0.0, mat_idx=11)

    # 3 Sculpted Low Tactical Cover Half-Walls inside SE Access Corridor (clear of portals & black droid at (63.5, -23.0)!)
    for bx_cov, by_cov in ((61.5, -26.55), (67.8, -22.45), (73.2, -26.55)):
        bm_add_box(bm_arch, (bx_cov, by_cov, 0.48), (1.85, 0.54, 0.96), bevel=0.04, mat_idx=6)
        bm_add_box(bm_arch, (bx_cov, by_cov, 1.00), (1.96, 0.64, 0.10), bevel=0.025, mat_idx=4)
        bm_add_box(bm_arch, (bx_cov, by_cov, 0.06), (2.02, 0.68, 0.12), bevel=0.02, mat_idx=4)
        bm_add_box(bm_col, (bx_cov, by_cov, 0.54), (1.98, 0.64, 1.08), bevel=0.0, mat_idx=0)

    # Finalize Main Hangar Architecture, Colliders & Walkable Stairs
    apply_box_uv(bm_arch, 0.20)
    apply_box_uv(bm_st_vis, 0.28)
    finalize_bmesh_object("Hangar_Architecture", bm_arch, materials=mat_list, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Hangar_Architecture-colonly", bm_col, material=mats["collider"], hide_render=True)
    finalize_bmesh_object("Hangar_Stairs", bm_st_vis, materials=mat_list, uv_scale=None)
    finalize_bmesh_object("Hangar_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], hide_render=True)

    # =========================================================================
    # F. Separate FX_Hangar_MagField (FX_ prefix -> Godot skips auto-collision!)
    #    + Separate Invisible Boundary Collider Hangar_MagField-colonly at X=125.4
    # =========================================================================
    bm_mf = bmesh.new()
    # Dual closely spaced translucent plasma veil sheets covering exact open aperture X=125.6, Y=[-20.5,+20.5], Z=[0,14.0]
    v0 = bm_mf.verts.new((125.60, -20.50, 0.00))
    v1 = bm_mf.verts.new((125.60, 20.50, 0.00))
    v2 = bm_mf.verts.new((125.60, 20.50, 14.00))
    v3 = bm_mf.verts.new((125.60, -20.50, 14.00))
    f_mf = bm_mf.faces.new((v0, v1, v2, v3))
    f_mf.material_index = 0
    apply_planar_uv(bm_mf, "YZ", -20.50, 20.50, 0.00, 14.00)
    finalize_bmesh_object("FX_Hangar_MagField", bm_mf, material=mats["hangar_magfield"], smooth_angle_deg=180.0, uv_scale=None)

    bm_mf_col = bmesh.new()
    bm_add_box(bm_mf_col, (125.40, 0.0, 7.25), (0.40, 42.0, 14.50), bevel=0.0, mat_idx=0)
    finalize_bmesh_object("Hangar_MagField-colonly", bm_mf_col, material=mats["collider"], hide_render=True)

    return export_glb(ENV_DIR / "temple_hangar.glb")


# =============================================================================
# Venator Star Destroyer Skybox
# =============================================================================

def build_venator_skybox(scratch_dir: Path) -> tuple[float, int]:
    print("\n=== Building Asset 6: Venator-Class Star Destroyer Skybox ===")
    if not VENATOR_BLEND.exists():
        raise FileNotFoundError(f"Missing Venator source blend: {VENATOR_BLEND}")

    bpy.ops.wm.open_mainfile(filepath=str(VENATOR_BLEND))

    # Remove non-mesh objects
    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)

    # 1. Deduplicate .001 / .002 materials so duplicate 2K/4K textures are purged!
    base_mats: dict[str, bpy.types.Material] = {}
    for mat in list(bpy.data.materials):
        base_name = mat.name.split(".")[0]
        if base_name not in base_mats or mat.name == base_name:
            base_mats[base_name] = mat

    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        for idx, slot in enumerate(obj.material_slots):
            if slot.material is None:
                continue
            bname = slot.material.name.split(".")[0]
            if bname in base_mats and slot.material != base_mats[bname]:
                slot.material = base_mats[bname]

    for mat in list(bpy.data.materials):
        if mat.users == 0:
            bpy.data.materials.remove(mat)

    # 2. Rewire EVERY material into glTF-compliant Principled BSDF (fixes broken Add Shader -> Emission!),
    #    strip unused Height/Displacement maps, and downscale textures cleanly with PIL!
    ven_tex_dir = scratch_dir / "venator_opt"
    ven_tex_dir.mkdir(parents=True, exist_ok=True)
    resized_cache: dict[tuple[str, int, str], bpy.types.Image] = {}

    HULL_MAJOR = {"Front Half", "Back Half", "Command Area", "Hangar Bay", "Tail"}
    TINY_PARTS = {"Engine Folds", "Turbolaser Barrell", "Turbolaser Body", "Dots Stroke"}

    def get_resized_image(src_img: bpy.types.Image, max_dim: int, is_normal: bool, is_emissive: bool) -> bpy.types.Image | None:
        if src_img is None:
            return None
        key = (src_img.name, max_dim, "NRM" if is_normal else ("EMI" if is_emissive else "COL"))
        if key in resized_cache:
            return resized_cache[key]
        try:
            if src_img.packed_file:
                pil_im = Image.open(io.BytesIO(src_img.packed_file.data))
            else:
                # Fallback search in unpacked textures folder
                clean = src_img.name.split(".png")[0].replace(" ", "")
                fb_dir = VENATOR_BLEND.parent.parent / "textures"
                cand = None
                for p in fb_dir.glob("*"):
                    if p.stem.lower().replace("_", "").startswith(clean.lower().replace("_", "")[:16]):
                        cand = p
                        break
                if cand is None:
                    return None
                pil_im = Image.open(cand)
        except Exception as exc:
            print(f"[VENATOR] Warning reading image {src_img.name}: {exc}")
            return None

        im = pil_im.convert("RGB")
        if max(im.size) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        safe_stem = "".join(c if c.isalnum() else "_" for c in src_img.name)[:42]
        fmt = "PNG" if is_normal else "JPEG"
        qual = 82 if not is_emissive else 86
        out_p = _save_tex(ven_tex_dir, f"{safe_stem}_{max_dim}", im, fmt=fmt, quality=qual)
        new_img = bpy.data.images.load(str(out_p))
        if is_normal:
            new_img.colorspace_settings.name = "Non-Color"
        new_img.pack()
        resized_cache[key] = new_img
        return new_img

    for mat in list(bpy.data.materials):
        if not mat.node_tree:
            continue
        nt = mat.node_tree
        bname = mat.name.split(".")[0]
        if bname in HULL_MAJOR:
            col_sz, nrm_sz = 1024, 512
        elif bname in TINY_PARTS:
            col_sz, nrm_sz = 256, 256
        else:
            col_sz, nrm_sz = 512, 256

        # Discover existing textures by inspecting linked nodes/names
        tex_base = None
        tex_rough = None
        tex_metal = None
        tex_norm = None
        tex_emi = None
        for node in nt.nodes:
            if node.type == "TEX_IMAGE" and node.image:
                iname = node.image.name.lower()
                if "height" in iname:
                    continue
                elif "emissive" in iname:
                    tex_emi = node.image
                elif "normal" in iname:
                    tex_norm = node.image
                elif "roughness" in iname:
                    tex_rough = node.image
                elif "metallic" in iname:
                    tex_metal = node.image
                elif "base_color" in iname or "base color" in iname or "albedo" in iname:
                    tex_base = node.image

        # Rebuild clean glTF-2.0 Principled BSDF node tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (400, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (0, 0)
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        # Default naval hull PBR values if maps are absent
        bsdf.inputs["Base Color"].default_value = (0.36, 0.37, 0.39, 1.0)
        bsdf.inputs["Metallic"].default_value = 0.55
        bsdf.inputs["Roughness"].default_value = 0.48

        if tex_base:
            r_im = get_resized_image(tex_base, col_sz, is_normal=False, is_emissive=False)
            if r_im:
                n = nt.nodes.new("ShaderNodeTexImage"); n.image = r_im; n.location = (-360, 260)
                nt.links.new(n.outputs["Color"], bsdf.inputs["Base Color"])
        if tex_rough:
            r_im = get_resized_image(tex_rough, min(col_sz, 512), is_normal=False, is_emissive=False)
            if r_im:
                r_im.colorspace_settings.name = "Non-Color"
                n = nt.nodes.new("ShaderNodeTexImage"); n.image = r_im; n.location = (-360, 20)
                nt.links.new(n.outputs["Color"], bsdf.inputs["Roughness"])
        if tex_metal:
            r_im = get_resized_image(tex_metal, min(col_sz, 512), is_normal=False, is_emissive=False)
            if r_im:
                r_im.colorspace_settings.name = "Non-Color"
                n = nt.nodes.new("ShaderNodeTexImage"); n.image = r_im; n.location = (-360, -200)
                nt.links.new(n.outputs["Color"], bsdf.inputs["Metallic"])
        if tex_norm and bname in HULL_MAJOR:
            r_im = get_resized_image(tex_norm, nrm_sz, is_normal=True, is_emissive=False)
            if r_im:
                n = nt.nodes.new("ShaderNodeTexImage"); n.image = r_im; n.location = (-460, -440)
                nm = nt.nodes.new("ShaderNodeNormalMap"); nm.location = (-200, -440)
                nt.links.new(n.outputs["Color"], nm.inputs["Color"])
                nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        if tex_emi:
            r_im = get_resized_image(tex_emi, min(col_sz, 1024), is_normal=False, is_emissive=True)
            if r_im:
                n = nt.nodes.new("ShaderNodeTexImage"); n.image = r_im; n.location = (-360, -680)
                nt.links.new(n.outputs["Color"], bsdf.inputs["Emission Color"])
                bsdf.inputs["Emission Strength"].default_value = 4.5 if "thruster" in bname.lower() or "window" in bname.lower() else 2.6
        elif "window" in bname.lower():
            bsdf.inputs["Base Color"].default_value = (0.05, 0.08, 0.12, 1.0)
            bsdf.inputs["Emission Color"].default_value = (0.82, 0.90, 1.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 3.2
        elif "thruster" in bname.lower():
            bsdf.inputs["Base Color"].default_value = (0.15, 0.55, 1.0, 1.0)
            bsdf.inputs["Emission Color"].default_value = (0.25, 0.72, 1.0, 1.0)
            bsdf.inputs["Emission Strength"].default_value = 6.0

    # Purge all original unused 4K/2K packed images
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    # 3. FIRST bake exact world-space matrices & break multi-level parent hierarchy cleanly!
    # (Venator -> MidThruster -> Pins and Venator -> Venator.001 -> Venator.002 have non-unit parent scales!)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    bpy.context.view_layer.update()
    world_mats = {o: o.matrix_world.copy() for o in meshes}
    for o in meshes:
        # Remove Blender Auto Smooth GeoNodes modifier before decimation to preserve clean UVs/normals
        for m in list(o.modifiers):
            o.modifiers.remove(m)
        o.parent = None
        o.matrix_world = world_mats[o]

    bpy.ops.object.select_all(action="DESELECT")
    for o in meshes:
        o.select_set(True)
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        o.select_set(False)

    # 4. Decimate cleanly by mesh importance to hit ~26k-31k tris while preserving dagger hull & bridges!
    for obj in list(meshes):
        tris = sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)
        if tris < 300:
            continue
        if obj.name.startswith("Pins"):
            ratio = 0.06  # 29.1k tiny engine pins -> ~1.7k
        elif obj.name.startswith("MidThruster"):
            ratio = 0.14  # 17.8k thruster shrouds -> ~2.5k
        elif obj.name == "Venator":
            ratio = 0.44  # 43.2k hero main hull -> ~19.0k (razor-sharp dagger silhouette & twin bridges!)
        elif obj.name.startswith("Venator."):
            ratio = 0.12  # 44.6k 16 small turbolaser turrets -> ~5.3k
        else:
            ratio = 0.35

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        mod = obj.modifiers.new("Decimate", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)

    # 5. Rotate 180 deg around Z so bow faces +Y (Godot -Z forward), center at (0,0,0), scale length to 100.0m!
    all_min = Vector((1e18, 1e18, 1e18))
    all_max = Vector((-1e18, -1e18, -1e18))
    for obj in meshes:
        for v in obj.data.vertices:
            for i in range(3):
                all_min[i] = min(all_min[i], v.co[i])
                all_max[i] = max(all_max[i], v.co[i])

    center = (all_min + all_max) * 0.5
    length_y = all_max.y - all_min.y
    scale_fac = 100.0 / max(length_y, 1e-4)
    rot_z_180 = Matrix.Rotation(math.pi, 4, "Z")

    for obj in meshes:
        me = obj.data
        for v in me.vertices:
            p = (v.co - center) * scale_fac
            v.co = (rot_z_180 @ p)
        me.update()

    # Join into one super-clean skybox mesh object (optimal draw calls in Godot!)
    bpy.ops.object.select_all(action="DESELECT")
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects.get("Venator") or meshes[0]
    bpy.ops.object.join()
    ven_obj = bpy.context.view_layer.objects.active
    ven_obj.name = "Venator_StarDestroyer_Skybox"
    ven_obj.data.name = "Venator_StarDestroyer_Skybox"
    # Verify normalized final bounding box
    v_xs = [v.co.x for v in ven_obj.data.vertices]
    v_ys = [v.co.y for v in ven_obj.data.vertices]
    v_zs = [v.co.z for v in ven_obj.data.vertices]
    print(
        f"[VENATOR] Normalized bbox: X=[{min(v_xs):.1f},{max(v_xs):.1f}] "
        f"Y=[{min(v_ys):.1f},{max(v_ys):.1f}] Z=[{min(v_zs):.1f},{max(v_zs):.1f}]"
    )

    return export_glb(ENV_DIR / "venator_skybox.glb")


# =============================================================================
# Layout Manifest (assets/environment/temple_layout.json)
# =============================================================================


def build_layout_manifest() -> dict:
    """
    Generate exact Godot-space coordinates for spawns, props, fire emitters,
    fallen battlefield casualties, dark stealth zones, holomap pedestal, and camera views.
    All positions reflect the v1.9.0 enlarged Grand Hall (40m x 76m x 27.4m).
    """
    jedi_spawns = [
        {
            "id": "jedi_grand_hall_dais",
            "zone": "grand_hall",
            "pos": to_godot(0.0, 29.5, 0.40),
            "yaw_deg": 180.0,
            "note": "Grand Hall North central walkway overlooking the South 501st breach",
        },
        {
            "id": "jedi_grand_hall_skybridge",
            "zone": "grand_hall",
            "pos": to_godot(0.0, 13.0, 4.60),
            "yaw_deg": 180.0,
            "note": "Grand Hall North upper skybridge overlooking the 501st breach",
        },
        {
            "id": "jedi_grand_hall_west_aisle",
            "zone": "grand_hall",
            "pos": to_godot(-8.5, 8.0, 0.00),
            "yaw_deg": -155.0,
            "note": "Grand Hall West marble colonnade overlooking the central nave",
        },
        {
            "id": "jedi_council_chamber",
            "zone": "council_chamber",
            "pos": to_godot(0.0, 49.0, 1.20),
            "yaw_deg": 180.0,
            "note": "High Council Chamber floor center facing the ceremonial approach bridge",
        },
        {
            "id": "jedi_archives_mezzanine",
            "zone": "archives",
            "pos": to_godot(32.8, 8.2, 4.60),
            "yaw_deg": 90.0,
            "note": "Jedi Archives North mezzanine overlooking glowing holoshelf stacks",
        },
        {
            "id": "jedi_archives_hall",
            "zone": "archives",
            "pos": to_godot(36.2, 3.2, 0.00),
            "yaw_deg": 90.0,
            "note": "Jedi Archives illuminated main aisle facing the Grand Hall archway",
        },
        {
            "id": "jedi_holomap_north",
            "zone": "map_room",
            "pos": to_godot(-34.0, 13.5, 0.00),
            "yaw_deg": -140.0,
            "note": "Galactic Holomap Amphitheater North illuminated by the holographic galaxy",
        },
        {
            "id": "jedi_fountains_garden",
            "zone": "east_training",
            "pos": to_godot(40.0, 26.0, 0.00),
            "yaw_deg": 180.0,
            "note": "Room of a Thousand Fountains sunlit terrace facing the Archives entry",
        },
        {
            "id": "jedi_reflection_rotunda",
            "zone": "west_sanctum",
            "pos": to_godot(-40.0, 31.5, 0.40),
            "yaw_deg": 180.0,
            "note": "Northwest Reflection Rotunda facing South toward the Holomap archway",
        },
        {
            "id": "jedi_east_training_dojo",
            "zone": "east_training",
            "pos": to_godot(64.0, 3.5, 0.00),
            "yaw_deg": 90.0,
            "note": "East Training Dojo floor facing West toward the Archives",
        },
        {
            "id": "jedi_west_sanctum_healing",
            "zone": "west_sanctum",
            "pos": to_godot(-64.0, 10.5, 0.00),
            "yaw_deg": -90.0,
            "note": "West Sanctum upper Healing Halls (bright upper deck) facing East",
        },
        {
            "id": "jedi_hangar_deck",
            "zone": "hangar",
            "pos": to_godot(90.0, 0.0, 0.00),
            "yaw_deg": 90.0,
            "note": "Jedi Temple Starfighter Hangar deck facing West toward the Dojo doorway",
        },
    ]

    # Exterior Night Terrace 28-trooper staging (shifted -10 Y, >= 52 m from all Jedi spawns!)
    trooper_raw = [
        ("alpha_01", "terrace_skyline", -12.0, -42.0, 0.0, 0.0),
        ("alpha_02", "terrace_skyline", -8.0, -41.0, 0.0, 0.0),
        ("alpha_03", "terrace_skyline", -4.0, -40.5, 0.0, 0.0),
        ("alpha_04", "terrace_skyline", 0.0, -40.5, 0.0, 0.0),
        ("alpha_05", "terrace_skyline", 4.0, -40.5, 0.0, 0.0),
        ("alpha_06", "terrace_skyline", 8.0, -41.0, 0.0, 0.0),
        ("alpha_07", "terrace_skyline", 12.0, -42.0, 0.0, 0.0),
        ("bravo_01", "terrace_skyline", -15.0, -47.0, 0.0, 0.0),
        ("bravo_02", "terrace_skyline", -10.0, -46.5, 0.0, 0.0),
        ("bravo_03", "terrace_skyline", -5.0, -46.0, 0.0, 0.0),
        ("bravo_04", "terrace_skyline", 0.0, -46.5, 0.0, 0.0),
        ("bravo_05", "terrace_skyline", 5.0, -46.0, 0.0, 0.0),
        ("bravo_06", "terrace_skyline", 10.0, -46.5, 0.0, 0.0),
        ("bravo_07", "terrace_skyline", 15.0, -47.0, 0.0, 0.0),
        ("charlie_01", "terrace_skyline", -20.0, -51.0, 0.0, 0.0),
        ("charlie_02", "terrace_skyline", -16.5, -51.5, 0.0, 0.0),
        ("charlie_03", "terrace_skyline", -13.0, -52.0, 0.0, 0.0),
        ("charlie_04", "terrace_skyline", -9.5, -52.5, 0.0, 0.0),
        ("charlie_05", "terrace_skyline", -6.0, -53.0, 0.0, 0.0),
        ("charlie_06", "terrace_skyline", -3.0, -53.5, 0.0, 0.0),
        ("charlie_07", "terrace_skyline", -17.5, -55.0, 0.0, 0.0),
        ("delta_01", "terrace_skyline", 3.0, -53.5, 0.0, 0.0),
        ("delta_02", "terrace_skyline", 6.0, -53.0, 0.0, 0.0),
        ("delta_03", "terrace_skyline", 9.5, -52.5, 0.0, 0.0),
        ("delta_04", "terrace_skyline", 13.0, -52.0, 0.0, 0.0),
        ("delta_05", "terrace_skyline", 16.5, -51.5, 0.0, 0.0),
        ("delta_06", "terrace_skyline", 20.0, -51.0, 0.0, 0.0),
        ("delta_07", "terrace_skyline", 17.5, -55.0, 0.0, 0.0),
    ]
    trooper_spawns = [
        {"id": tid, "zone": z, "pos": to_godot(x, y, zb), "yaw_deg": yaw}
        for tid, z, x, y, zb, yaw in trooper_raw
    ]

    prop_raw = [
        # --- Grand Hall (enlarged 40x76m) ---
        ("republic_crate_low", "grand_hall", -3.1, -22.5, 0.40, 12.0),
        ("republic_crate_low", "grand_hall", 3.1, -22.5, 0.40, -8.0),
        ("republic_crate_low", "grand_hall", -2.2, -5.5, 0.40, 5.0),
        ("republic_crate_low", "grand_hall", 2.5, 8.5, 0.40, -14.0),
        ("republic_crate_tall", "grand_hall", -10.8, -11.5, 0.00, 0.0),
        ("republic_crate_tall", "grand_hall", 10.8, -11.5, 0.00, 180.0),
        ("republic_crate_tall", "grand_hall", -16.4, -14.0, 0.00, 90.0),
        ("republic_crate_tall", "grand_hall", 16.4, 5.0, 4.60, -90.0),
        ("broken_pillar_drum", "grand_hall", -2.6, -27.2, 0.40, 35.0),
        ("broken_pillar_drum", "grand_hall", 8.8, -28.5, 0.00, -25.0),
        ("broken_pillar_drum", "grand_hall", -10.4, 3.8, 0.00, 62.0),
        ("jedi_statue", "grand_hall", -16.8, -20.0, 0.00, 90.0),
        ("jedi_statue", "grand_hall", 16.8, -20.0, 0.00, -90.0),
        ("jedi_statue", "grand_hall", -16.8, 20.0, 0.00, 90.0),
        ("jedi_statue", "grand_hall", 16.8, 20.0, 0.00, -90.0),
        ("temple_bench", "grand_hall", -17.2, 11.2, 0.00, 90.0),
        ("temple_bench", "grand_hall", 17.2, 11.2, 0.00, -90.0),
        ("jedi_crest", "grand_hall", 0.0, 37.6, 9.40, 0.0),
        ("jedi_crest", "grand_hall", 0.0, -37.5, 11.20, 180.0),
        ("burning_debris", "grand_hall", -5.2, -33.2, 0.00, 20.0),
        ("burning_debris", "grand_hall", 5.4, -32.4, 0.00, -40.0),
        ("burning_debris", "grand_hall", -8.8, -29.0, 0.00, 15.0),
        ("burning_debris", "grand_hall", 8.8, -26.5, 0.00, -28.0),
        ("burning_debris", "grand_hall", -9.20, 18.50, 0.00, 32.0),  # grounds fire_gh_north_w
        ("burning_arch_keystone", "grand_hall", 8.80, -14.50, 0.00, -35.0),  # v1.10.0 hero keystone beneath fire_gh_aisle_e
        # --- Jedi Archives (+6 X) ---
        ("archive_bust", "archives", 27.5, 7.60, 4.60, 0.0),
        ("archive_bust", "archives", 31.5, 7.60, 4.60, 0.0),
        ("archive_bust", "archives", 35.5, 7.60, 4.60, 0.0),
        ("archive_bust", "archives", 39.5, 7.60, 4.60, 0.0),
        ("archive_bust", "archives", 43.5, 7.60, 4.60, 0.0),
        ("archive_bust", "archives", 39.5, -7.60, 4.60, 180.0),
        ("archive_bust", "archives", 43.5, -7.60, 4.60, 180.0),
        ("archive_bust", "archives", 47.0, -7.60, 4.60, 180.0),
        ("holo_table", "archives", 31.0, 0.0, 0.00, 0.0),
        ("holo_table", "archives", 37.5, 0.0, 0.00, 0.0),
        ("holo_table", "archives", 43.5, 0.0, 0.00, 0.0),
        ("temple_bench", "archives", 34.5, 2.2, 0.00, 0.0),
        ("temple_bench", "archives", 34.5, -2.2, 0.00, 180.0),
        ("republic_crate_low", "archives", 26.2, -1.5, 0.00, 15.0),
        ("republic_crate_tall", "archives", 36.2, 11.0, 0.00, 0.0),
        ("astromech_r2", "archives", 40.2, 1.8, 0.00, -120.0),
        ("burning_debris", "archives", 31.0, -9.2, 0.00, 45.0),
        ("burning_holo_wreck", "archives", 33.50, -4.15, 0.00, 18.0),   # v1.10.0 hero holo wreck (clear of X=29.5 ambush test lane)
        ("burning_holo_wreck", "archives", 29.50, -13.40, 0.00, 82.0),  # v1.10.0 deep SW Archives bay cover
        # --- High Council Chamber & Bridge (+10 Y) ---
        ("council_chair", "council_chamber", -2.8, 44.0, 1.20, 35.0),
        ("republic_crate_low", "council_chamber", 2.4, 40.2, 0.55, -12.0),
        ("jedi_crest", "council_chamber", 0.0, 44.7, 5.80, 0.0),
        ("burning_debris", "council_chamber", -3.2, 41.4, 0.78, 15.0),
        # --- Map Room & Dark Cloisters (-6 X) ---
        ("astromech_r2", "map_room", -31.6, 8.2, 0.00, 135.0),
        ("holo_table", "map_room", -23.5, 3.2, 0.00, 90.0),
        ("republic_crate_low", "map_room", -29.5, 2.5, 0.00, -20.0),
        ("republic_crate_tall", "map_room", -40.5, 2.2, 0.00, 0.0),
        ("republic_crate_low", "map_room", -30.5, -11.5, 0.00, 10.0),
        ("republic_crate_tall", "map_room", -38.0, -6.2, 0.00, 90.0),
        ("temple_bench", "map_room", -43.5, -16.8, 0.00, 180.0),
        ("broken_pillar_drum", "map_room", -35.8, -14.2, 0.00, 28.0),
        # --- Exterior Night Terrace (-10 Y) ---
        ("republic_crate_low", "terrace_skyline", -6.8, -48.0, 0.00, 15.0),
        ("republic_crate_low", "terrace_skyline", 6.8, -48.0, 0.00, -18.0),
        ("republic_crate_low", "terrace_skyline", -15.0, -52.5, 0.00, 25.0),
        ("republic_crate_tall", "terrace_skyline", 15.0, -52.5, 0.00, -15.0),
        ("republic_crate_tall", "terrace_skyline", -23.5, -45.0, 0.00, 0.0),
        ("broken_pillar_drum", "terrace_skyline", 3.6, -51.5, 0.00, 50.0),
        ("burning_debris", "terrace_skyline", -6.5, -49.5, 0.00, 0.0),
        ("burning_debris", "terrace_skyline", 8.5, -54.0, 0.00, 75.0),
        ("burning_debris", "terrace_skyline", -17.5, -55.5, 0.00, -30.0),
        ("burning_arch_keystone", "terrace_skyline", -11.80, -49.20, 0.00, 28.0),    # v1.10.0 hero keystone on Terrace
        ("scorched_gunship_panel", "terrace_skyline", -13.20, -56.40, 0.00, 32.0),   # v1.10.0 downed LAAT/i hull armor on Terrace
        ("scorched_gunship_panel", "terrace_skyline", 55.20, -63.40, 0.00, -142.0),  # v1.10.0 downed LAAT/i panel on East LAAT Pad
        # --- v1.11.0 Starfighter Hangar Bay & Colored Astromech Droids across Temple ---
        ("astromech_r2", "hangar", 104.2, 3.6, 0.00, 40.0),
        ("astromech_r2_red", "hangar", 89.2, 10.2, 0.00, -35.0),
        ("astromech_r2_gold", "hangar", 101.8, 10.2, 0.00, -15.0),
        ("astromech_r2_black", "hangar", 113.8, 9.6, 0.00, -55.0),
        ("astromech_r2_green", "hangar", 89.2, -10.2, 0.00, 35.0),
        ("astromech_r2_purple", "hangar", 101.8, -10.2, 0.00, 20.0),
        ("astromech_r2_gold", "hangar", 83.2, 5.2, 4.60, 95.0),
        ("astromech_r2_gold", "grand_hall", 11.8, 17.5, 0.00, -110.0),
        ("astromech_r2_red", "east_training", 74.2, 4.6, 0.00, -140.0),
        ("astromech_r2_green", "east_training", 34.5, 29.5, 0.00, 180.0),
        ("astromech_r2_black", "hangar", 63.5, -23.0, 0.00, 90.0),
        ("astromech_r2_purple", "terrace_skyline", 54.0, -56.5, 0.00, -30.0),
        ("republic_crate_low", "hangar", 92.8, 4.2, 0.00, 14.0),
        ("republic_crate_low", "hangar", 92.8, -4.4, 0.00, -18.0),
        ("republic_crate_tall", "hangar", 97.8, 22.0, 0.00, 8.0),
        ("republic_crate_low", "hangar", 99.6, 22.4, 0.00, -24.0),
        ("republic_crate_tall", "hangar", 118.2, -22.2, 0.00, 165.0),
        ("republic_crate_low", "hangar", 80.4, -14.2, 4.60, 10.0),
        ("burning_debris", "hangar", 84.5, -18.5, 0.00, 25.0),
    ]
    prop_anchors = [
        {"type": ptype, "zone": z, "pos": to_godot(x, y, zb), "yaw_deg": yaw}
        for ptype, z, x, y, zb, yaw in prop_raw
    ]

    # 16 Fire Emitters & Smoke Plumes (5 Grand Hall entrance fires FIRST so they always stay within MAX_FIRE_LIGHTS!)
    fire_raw = [
        # 5 Grand Hall South Breach Entrance Flames (flanking rubble & walkway — top light priority)
        ("fire_gh_entry_ext_w", "terrace_skyline", -6.2, -39.5, 0.65, 2.5, 1.45, True),
        ("fire_gh_entry_ext_e", "terrace_skyline", 6.0, -39.2, 0.65, 2.4, 1.40, True),
        ("fire_gh_entry_in_w", "grand_hall", -5.2, -33.2, 0.35, 2.6, 1.45, True),
        ("fire_gh_entry_in_e", "grand_hall", 5.4, -32.4, 0.35, 2.5, 1.38, True),
        ("fire_gh_entry_mid_w", "grand_hall", -8.8, -31.0, 0.35, 2.1, 1.20, True),
        ("fire_terrace_west", "terrace_skyline", -6.5, -49.5, 0.15, 2.4, 1.35, True),
        ("fire_terrace_east", "terrace_skyline", 8.5, -54.0, 0.15, 2.8, 1.45, True),
        ("fire_terrace_flank", "terrace_skyline", -17.5, -55.5, 0.15, 2.0, 1.15, True),
        ("fire_gh_pillar_se", "grand_hall", 8.8, -26.5, 0.15, 2.0, 1.20, True),
        ("fire_gh_pillar_sw", "grand_hall", -7.2, -20.5, 0.15, 1.8, 1.10, True),
        ("fire_gh_aisle_e", "grand_hall", 8.8, -14.5, 0.15, 1.6, 1.00, True),
        ("fire_gh_north_w", "grand_hall", -9.2, 18.5, 0.15, 1.5, 0.90, False),
        ("fire_archives_dmg1", "archives", 31.0, -9.2, 0.15, 2.0, 1.15, True),
        ("fire_archives_dmg2", "archives", 27.8, -13.8, 0.15, 1.6, 0.95, True),
        ("fire_council_bridge", "council_chamber", -3.2, 41.4, 0.90, 1.4, 0.85, False),
        ("fire_ziggurat_crown", "terrace_skyline", 0.0, -14.0, 53.4, 16.0, 2.80, True),
        # v1.10.0 Hero Wreckage Paired Emitters (after primary light-budget fires so MAX_FIRE_LIGHTS stays capped!)
        ("fire_terrace_keystone", "terrace_skyline", -11.80, -49.20, 0.28, 1.9, 1.05, True),
        ("fire_archives_holo_wreck", "archives", 33.62, -4.15, 0.42, 1.4, 0.72, True),
        ("fire_terrace_gunship", "terrace_skyline", -13.40, -56.25, 0.52, 2.1, 1.12, True),
        # v1.11.0 Starfighter Hangar Bay fire emitters
        ("fire_hangar_sw_bay", "hangar", 84.50, -18.50, 0.25, 2.2, 1.25, True),
        ("fire_hangar_north_crate", "hangar", 97.80, 22.00, 0.35, 1.8, 1.05, True),
    ]
    fire_emitters = [
        {
            "id": fid,
            "zone": z,
            "pos": to_godot(x, y, zb),
            "radius": rad,
            "intensity": inten,
            "smoke": smoke,
        }
        for fid, z, x, y, zb, rad, inten, smoke in fire_raw
    ]

    # Fallen Soldiers & Jedi along Grand Hall South Breach & Lower Nave (Battle Mode only!)
    fallen_casualties = [
        {"id": "fallen_trooper_01", "team": "trooper", "zone": "grand_hall", "pos": to_godot(-2.6, -34.2, 0.40), "yaw_deg": 42.0, "skin": "standard_501st"},
        {"id": "fallen_trooper_02", "team": "trooper", "zone": "grand_hall", "pos": to_godot(3.4, -31.6, 0.40), "yaw_deg": -128.0, "skin": "appo"},
        {"id": "fallen_trooper_03", "team": "trooper", "zone": "grand_hall", "pos": to_godot(7.2, -30.2, 0.00), "yaw_deg": 96.0, "skin": "dogma"},
        {"id": "fallen_jedi_01", "team": "jedi", "zone": "grand_hall", "pos": to_godot(1.8, -28.6, 0.40), "yaw_deg": 162.0, "body": "male", "head": "mh_male_elder", "hair": "long_master", "hair_color_index": 5, "wear_robe": True, "hilt": "master"},
        {"id": "fallen_jedi_02", "team": "jedi", "zone": "grand_hall", "pos": to_godot(-7.4, -27.8, 0.00), "yaw_deg": -64.0, "body": "female", "head": "mh_female_caucasian", "hair": "braid_guardian", "hair_color_index": 2, "wear_robe": False, "hilt": "consular"},
        {"id": "fallen_jedi_03", "team": "jedi", "zone": "grand_hall", "pos": to_godot(-2.1, -21.8, 0.40), "yaw_deg": 18.0, "body": "armored", "head": "mh_male_young", "hair": "short_knight", "hair_color_index": 1, "wear_robe": True, "hilt": "guardian"},
    ]

    # 8 Dark Stealth Zones (shifted to exact new coordinates!)
    dark_stealth_zones = [
        {
            "id": "map_cloisters_south",
            "zone": "map_room",
            **to_godot_aabb((-48.0, -18.0, 0.0), (-20.0, -0.5, 5.4)),
            "light_level": 0.04,
            "flashlight_required": True,
        },
        {
            "id": "map_cloisters_west_bypass",
            "zone": "map_room",
            **to_godot_aabb((-48.0, -1.0, 0.0), (-41.5, 8.5, 5.4)),
            "light_level": 0.08,
            "flashlight_required": True,
        },
        {
            "id": "archives_damaged_south",
            "zone": "archives",
            **to_godot_aabb((24.5, -18.0, 0.0), (36.5, -5.6, 4.5)),
            "light_level": 0.10,
            "flashlight_required": True,
        },
        {
            "id": "grand_hall_west_alcoves",
            "zone": "grand_hall",
            **to_godot_aabb((-20.0, -30.0, 0.0), (-13.0, -6.5, 4.4)),
            "light_level": 0.14,
            "flashlight_required": True,
        },
        {
            "id": "grand_hall_east_alcoves",
            "zone": "grand_hall",
            **to_godot_aabb((13.0, -30.0, 0.0), (20.0, -6.5, 4.4)),
            "light_level": 0.14,
            "flashlight_required": True,
        },
        {
            "id": "sw_shadow_gallery",
            "zone": "west_sanctum",
            **to_godot_aabb((-56.0, -37.2, 0.0), (-20.0, -18.0, 5.8)),
            "light_level": 0.05,
            "flashlight_required": True,
        },
        {
            "id": "se_guardhouse_corridor",
            "zone": "east_training",
            **to_godot_aabb((20.0, -37.2, 0.0), (56.0, -18.0, 5.8)),
            "light_level": 0.12,
            "flashlight_required": True,
        },
        {
            "id": "black_vault_undercroft",
            "zone": "black_vault",
            **to_godot_aabb((-77.0, -29.0, -7.5), (-29.0, 15.0, -1.2)),
            "light_level": 0.005,
            "flashlight_required": True,
        },
    ]

    black_vault_zones = [
        {
            "id": "black_vault_undercroft",
            "zone": "black_vault",
            **to_godot_aabb((-77.0, -29.0, -7.5), (-29.0, 15.0, -1.2)),
        }
    ]

    explore_npcs = [
        {"id": "npc_gh_master", "team": "jedi", "pos": to_godot(0.0, 22.0, 0.40), "yaw_deg": 180.0, "body": "male", "head": "human_male_a", "saber_ignited": False},
        {"id": "npc_gh_guard", "team": "trooper", "pos": to_godot(7.6, 15.0, 0.00), "yaw_deg": 90.0, "skin": "standard_501st", "flashlight": False},
        {"id": "npc_terrace_sentry", "team": "trooper", "pos": to_godot(4.5, -49.0, 0.00), "yaw_deg": 180.0, "skin": "appo", "flashlight": False},
        {"id": "npc_council_master", "team": "jedi", "pos": to_godot(0.0, 52.5, 1.20), "yaw_deg": 180.0, "body": "male", "head": "human_male_c", "saber_ignited": False},
        {"id": "npc_archives_scholar", "team": "jedi", "pos": to_godot(36.2, 3.2, 0.00), "yaw_deg": -90.0, "body": "female", "head": "mh_female_asian", "saber_ignited": False},
        {"id": "npc_map_tactician", "team": "jedi", "pos": to_godot(-34.0, 4.2, 0.00), "yaw_deg": 0.0, "body": "sentinel", "head": "human_male_a", "saber_ignited": False},
        {"id": "npc_dojo_swordmaster", "team": "jedi", "pos": to_godot(64.0, -2.5, 0.00), "yaw_deg": 0.0, "body": "armored", "head": "jedi_armored_helmet", "saber_ignited": True},
        {"id": "npc_dojo_sparrer", "team": "jedi", "pos": to_godot(64.0, 3.5, 0.00), "yaw_deg": 180.0, "body": "male", "head": "human_male_b", "saber_ignited": False},
        {"id": "npc_fountains_monk", "team": "jedi", "pos": to_godot(40.0, 26.0, 0.00), "yaw_deg": 180.0, "body": "sentinel", "head": "mh_male_asian", "saber_ignited": False},
        {"id": "npc_sanctum_healer", "team": "jedi", "pos": to_godot(-64.0, 10.5, 0.00), "yaw_deg": -90.0, "body": "female", "head": "mh_female_african", "saber_ignited": False},
        {"id": "npc_rotunda_master", "team": "jedi", "pos": to_godot(-40.0, 31.5, 0.40), "yaw_deg": 180.0, "body": "sentinel", "head": "human_male_c", "saber_ignited": False},
        {"id": "npc_vault_stair_sentry", "team": "trooper", "pos": to_godot(-59.5, 4.0, 0.00), "yaw_deg": 180.0, "skin": "kix", "flashlight": True},
        {"id": "npc_processional_guard", "team": "trooper", "pos": to_godot(0.0, -82.0, -2.40), "yaw_deg": 180.0, "skin": "standard_501st", "flashlight": False},
        {"id": "npc_laat_commander", "team": "trooper", "pos": to_godot(60.0, -58.0, 0.00), "yaw_deg": -45.0, "skin": "appo", "flashlight": False},
        {"id": "npc_memorial_master", "team": "jedi", "pos": to_godot(-54.5, -59.0, 0.00), "yaw_deg": 90.0, "body": "sentinel", "head": "mh_male_elder", "saber_ignited": False},
        {"id": "npc_hangar_pilot_jedi", "team": "jedi", "pos": to_godot(102.5, -3.5, 0.00), "yaw_deg": 45.0, "body": "male", "head": "human_male_b", "saber_ignited": False},
        {"id": "npc_hangar_deck_trooper", "team": "trooper", "pos": to_godot(87.5, 4.5, 0.00), "yaw_deg": 120.0, "skin": "standard_501st", "flashlight": False},
    ]

    # v1.11.0 7 Parked Jedi Eta-2 Actis-Class Starfighter Interceptors (nose-out toward +X East launch aperture)
    hangar_ships = [
        {"id": "hangar_eta2_anakin", "model": "eta2_anakin", "name": "Anakin's Eta-2 (Yellow)", "zone": "hangar", "pos": to_godot(108.5, 0.0, 0.0), "yaw_deg": 90.0},
        {"id": "hangar_eta2_obiwan", "model": "eta2_obiwan", "name": "Obi-Wan's Eta-2 (Crimson)", "zone": "hangar", "pos": to_godot(91.0, 15.0, 0.0), "yaw_deg": 62.0},
        {"id": "hangar_eta2_utapau", "model": "eta2_utapau", "name": "Utapau Eta-2 (Royal Blue)", "zone": "hangar", "pos": to_godot(103.5, 15.0, 0.0), "yaw_deg": 66.0},
        {"id": "hangar_eta2_ahsoka", "model": "eta2_ahsoka", "name": "Ahsoka's Eta-2 (Burgundy)", "zone": "hangar", "pos": to_godot(115.5, 14.2, 0.0), "yaw_deg": 72.0},
        {"id": "hangar_eta2_mustafar", "model": "eta2_mustafar", "name": "Consular Eta-2 (Emerald)", "zone": "hangar", "pos": to_godot(91.0, -15.0, 0.0), "yaw_deg": 118.0},
        {"id": "hangar_eta2_mace", "model": "eta2_mace", "name": "Mace Windu's Eta-2 (Amethyst)", "zone": "hangar", "pos": to_godot(103.5, -15.0, 0.0), "yaw_deg": 114.0},
        {"id": "hangar_eta2_yoda", "model": "eta2_yoda", "name": "Yoda's Eta-2 (Lime Green)", "zone": "hangar", "pos": to_godot(115.5, -14.2, 0.0), "yaw_deg": 108.0},
    ]

    holomap_center = {
        "zone": "map_room",
        "pos": to_godot(-34.0, 9.2, 2.75),
        "pedestal_pos": to_godot(-34.0, 9.2, 0.0),
        "pedestal_top_y": 1.18,
        "hologram_radius": 2.25,
    }

    camera_views_blender = {
        "grand_hall": {
            "b_pos": (-1.8, -32.2, 2.75),
            "b_target": (0.8, 22.0, 5.8),
            "fov": 60.0,
        },
        "grand_hall_entrance": {
            "b_pos": (-3.6, -18.5, 2.45),
            "b_target": (0.6, -37.2, 2.2),
            "fov": 66.0,
        },
        "archives": {
            "b_pos": (22.2, 0.0, 5.85),
            "b_target": (49.5, 0.0, 5.65),
            "fov": 62.0,
        },
        "council": {
            "b_pos": (0.0, 45.6, 2.75),
            "b_target": (0.0, 58.0, 3.25),
            "fov": 64.0,
        },
        "map_room": {
            "b_pos": (-26.4, 2.4, 3.85),
            "b_target": (-34.6, 10.6, 2.55),
            "fov": 62.0,
        },
        "terrace_venator": {
            "b_pos": (-26.8, -58.0, 3.45),
            "b_target": (27.5, -34.5, 19.5),
            "fov": 72.0,
        },
        "east_training": {
            "b_pos": (52.5, -10.5, 3.4),
            "b_target": (67.0, 3.5, 2.2),
            "fov": 64.0,
        },
        "west_sanctum": {
            "b_pos": (-44.4, 20.9, 3.0),
            "b_target": (-40.0, 31.5, 1.6),
            "fov": 64.0,
        },
        "black_vault": {
            "b_pos": (-51.5, -15.2, -4.2),
            "b_target": (-50.8, -6.5, -5.3),
            "fov": 66.0,
        },
        "exterior_causeway": {
            "b_pos": (-18.5, -89.5, 4.2),
            "b_target": (12.0, -44.0, 13.5),
            "fov": 70.0,
        },
        "hangar_hero": {
            "b_pos": (82.5, -11.5, 5.4),
            "b_target": (114.0, 2.5, 2.2),
            "fov": 68.0,
        },
        "hangar_bays_closeup": {
            "b_pos": (96.5, 6.2, 2.6),
            "b_target": (106.5, 14.5, 1.1),
            "fov": 58.0,
        },
    }
    camera_views = {
        k: {
            "pos": to_godot(*v["b_pos"]),
            "target": to_godot(*v["b_target"]),
            "fov": v["fov"],
        }
        for k, v in camera_views_blender.items()
    }

    beacon_pts = list(_SKYLINE_BEACON_POINTS)
    if not beacon_pts:
        # Deterministic fallback ring if --only layout ran without rebuilding terrace
        rng_b = random.Random(6610)
        for bi in range(84):
            ba = 2.0 * math.pi * bi / 84.0
            br = rng_b.uniform(165.0, 420.0)
            bz = rng_b.uniform(42.0, 165.0)
            beacon_pts.append({
                "pos": to_godot(math.cos(ba) * br, math.sin(ba) * br, bz),
                "phase": round((bi * 0.37) % 1.0, 3),
                "color_sel": 0.25 if (bi % 5 < 3) else (0.72 if (bi % 5 == 3) else 0.92),
            })

    manifest = {
        "version": "1.35.0",
        "map_name": "Coruscant Jedi Temple (Night - Order 66)",
        "map_metrics": {
            "original_area_m2": 5350,
            "expanded_area_m2": 19270,
            "expansion_ratio": 3.60,
            "grand_hall_m": [40.0, 76.0, 27.4],
        },
        "coordinate_system": {
            "space": "Godot 4.8 Y-up right-handed",
            "conversion_from_blender": "godot(x, y, z) = blender(x, z, -y)",
            "shared_origin": [0.0, 0.0, 0.0],
            "note": "Instantiate all 9 temple_*.glb scenes at (0,0,0); doorways align within 0.01m.",
        },
        "zones": {
            "grand_hall": {
                "glb": "res://assets/environment/temple_grand_hall.glb",
                "aabb": to_godot_aabb((-20.0, -38.0, 0.0), (20.0, 38.0, 27.4)),
            },
            "archives": {
                "glb": "res://assets/environment/temple_archives.glb",
                "aabb": to_godot_aabb((20.0, -18.0, 0.0), (50.0, 18.0, 14.0)),
            },
            "council_chamber": {
                "glb": "res://assets/environment/temple_council_chamber.glb",
                "aabb": to_godot_aabb((-11.0, 38.0, 0.4), (11.0, 63.0, 17.5)),
            },
            "map_room": {
                "glb": "res://assets/environment/temple_map_room.glb",
                "aabb": to_godot_aabb((-48.0, -18.0, 0.0), (-20.0, 18.0, 12.0)),
            },
            "terrace_skyline": {
                "glb": "res://assets/environment/temple_terrace_skyline.glb",
                "aabb": to_godot_aabb((-73.0, -94.0, -2.4), (73.0, -37.2, 20.0)),
            },
            "east_training": {
                "glb": "res://assets/environment/temple_east_training.glb",
                "aabb": to_godot_aabb((20.0, -37.2, 0.0), (78.0, 42.0, 13.5)),
            },
            "west_sanctum": {
                "glb": "res://assets/environment/temple_west_sanctum.glb",
                "aabb": to_godot_aabb((-78.0, -37.2, -6.8), (-20.0, 42.0, 12.0)),
            },
            "black_vault": {
                "glb": "res://assets/environment/temple_black_vault.glb",
                "aabb": to_godot_aabb((-76.0, -28.0, -6.8), (-30.0, 14.0, -0.85)),
                "description": "Darkened subterranean Jedi training chamber with power outage, severed sparking conduits, dueling circle, training dummies, weapon racks, and tethered Marksman-H remotes.",
            },
            "hangar": {
                "glb": "res://assets/environment/temple_hangar.glb",
                "aabb": to_godot_aabb((78.0, -26.0, 0.0), (126.0, 26.0, 18.5)),
            },
            "venator_skybox": {
                "glb": "res://assets/environment/venator_skybox.glb",
                "normalized_length_m": 100.0,
                "bow_direction_godot": [0.0, 0.0, -1.0],
                "recommended_skybox_placement": {
                    "pos": to_godot(206.0, -28.0, 124.0),
                    "rot_deg": [8.73, 136.19, 14.17],
                    "scale": 1.30,
                },
            },
        },
        "doorway_thresholds": [
            {"connects": ["grand_hall", "archives"], "center": to_godot(20.0, 0.0, 0.0), "width": 8.0, "height": 4.15},
            {"connects": ["grand_hall", "map_room"], "center": to_godot(-20.0, 0.0, 0.0), "width": 8.0, "height": 4.15},
            {"connects": ["grand_hall", "council_chamber"], "center": to_godot(0.0, 38.0, 0.40), "width": 10.0, "height": 7.2},
            {"connects": ["grand_hall", "terrace_skyline"], "center": to_godot(0.0, -38.0, 0.40), "width": 14.0, "height": 9.8},
            {"connects": ["grand_hall", "east_training_ne"], "center": to_godot(20.0, 21.1, 0.0), "width": 3.8, "height": 4.15},
            {"connects": ["grand_hall_balc", "east_training_mezz"], "center": to_godot(20.0, 21.1, 4.60), "width": 3.8, "height": 4.0},
            {"connects": ["grand_hall", "east_training_se"], "center": to_godot(20.0, -21.1, 0.0), "width": 3.8, "height": 4.15},
            {"connects": ["grand_hall", "west_sanctum_nw"], "center": to_godot(-20.0, 21.1, 0.0), "width": 3.8, "height": 4.15},
            {"connects": ["grand_hall_balc", "west_sanctum_mezz"], "center": to_godot(-20.0, 21.1, 4.60), "width": 3.8, "height": 4.0},
            {"connects": ["grand_hall", "west_sanctum_sw"], "center": to_godot(-20.0, -21.1, 0.0), "width": 3.8, "height": 4.15},
            {"connects": ["archives", "east_training_dojo"], "center": to_godot(50.0, 0.0, 0.0), "width": 4.0, "height": 4.15},
            {"connects": ["archives", "fountains_west"], "center": to_godot(29.5, 18.0, 0.0), "width": 2.8, "height": 4.15},
            {"connects": ["archives", "fountains_east"], "center": to_godot(41.5, 18.0, 0.0), "width": 2.8, "height": 4.15},
            {"connects": ["archives", "se_guardhouse"], "center": to_godot(41.5, -18.0, 0.0), "width": 2.8, "height": 4.15},
            {"connects": ["east_training_dojo", "fountains"], "center": to_godot(56.0, 18.0, 0.0), "width": 4.0, "height": 4.15},
            {"connects": ["east_training_dojo", "se_guardhouse"], "center": to_godot(53.0, -18.0, 0.0), "width": 4.0, "height": 4.15},
            {"connects": ["map_room", "west_sanctum_rotunda"], "center": to_godot(-34.0, 18.0, 1.82), "width": 2.6, "height": 3.2},
            {"connects": ["map_room", "west_sanctum_south"], "center": to_godot(-48.0, -13.0, 0.0), "width": 2.4, "height": 4.15},
            {"connects": ["map_room", "west_sanctum_mid"], "center": to_godot(-48.0, -6.5, 0.0), "width": 2.4, "height": 4.15},
            {"connects": ["map_room", "sw_shadow_gallery"], "center": to_godot(-30.5, -18.0, 0.0), "width": 2.8, "height": 4.15},
            {"connects": ["west_sanctum", "black_vault_nw"], "center": to_godot(-59.5, -10.0, -6.8), "width": 4.0, "height": 4.0},
            {"connects": ["sw_shadow_gallery", "black_vault_se"], "center": to_godot(-45.0, -23.8, -6.8), "width": 3.2, "height": 4.0},
            {"connects": ["se_guardhouse", "exterior_east_promenade"], "center": to_godot(41.5, -37.2, 0.0), "width": 3.6, "height": 4.15},
            {"connects": ["sw_shadow_gallery", "exterior_west_promenade"], "center": to_godot(-50.0, -37.2, 0.0), "width": 3.6, "height": 4.15},
            {"connects": ["terrace", "processional_causeway"], "center": to_godot(0.0, -60.0, 0.0), "width": 18.0, "height": 6.0},
            {"connects": ["east_promenade", "east_laat_pad"], "center": to_godot(52.0, -56.0, 0.0), "width": 8.0, "height": 6.0},
            {"connects": ["west_promenade", "west_memorial_courtyard"], "center": to_godot(-52.0, -56.0, 0.0), "width": 8.0, "height": 6.0},
            {"connects": ["east_training_dojo", "hangar"], "center": to_godot(78.0, 0.0, 0.0), "width": 4.6, "height": 4.5},
            {"connects": ["se_guardhouse", "hangar_access_corridor"], "center": to_godot(56.0, -24.5, 0.0), "width": 4.0, "height": 4.15},
            {"connects": ["hangar_access_corridor", "hangar"], "center": to_godot(78.0, -23.5, 0.0), "width": 4.0, "height": 4.15},
        ],
        "jedi_spawns": jedi_spawns,
        "trooper_spawns": trooper_spawns,
        "hangar_ships": hangar_ships,
        "prop_anchors": prop_anchors,
        "fire_emitters": fire_emitters,
        "fallen_casualties": fallen_casualties,
        "dark_stealth_zones": dark_stealth_zones,
        "black_vault_zones": black_vault_zones,
        "sparking_cables": [
            {
                "id": "cable_training_main",
                "pos": to_godot(-46.2, -8.4, -4.35),
                "dir": [0.0, -1.0, 0.0],
                "range": 11.5,
                "peak_energy": 6.8,
            },
            {
                "id": "cable_catacomb_nw",
                "pos": to_godot(-61.5, 4.5, -4.35),
                "dir": [0.2, -1.0, -0.2],
                "range": 9.5,
                "peak_energy": 5.2,
            },
        ],
        "explore_npcs": explore_npcs,
        "skyline_beacon_points": beacon_pts,
        "holomap_center": holomap_center,
        "camera_views": camera_views,
    }
    return manifest


# =============================================================================
# Cinema-Grade 1600x900 Blender 5.3 EEVEE Verification Renders (_renders/env_*.png)
# Raytracing Reflections + Subtle Volumetric Haze + Compositor Bloom + AgX High Contrast
# =============================================================================


def _add_light(name: str, ltype: str, loc: tuple[float, float, float], color: tuple[float, float, float], energy: float, size: float = 1.0, rot: tuple[float, float, float] = (0, 0, 0), cast_shadow: bool = True) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name, type=ltype)
    ldata.color = color
    ldata.energy = energy
    ldata.use_shadow = cast_shadow
    if ltype == "POINT":
        ldata.shadow_soft_size = size
    elif ltype == "AREA":
        ldata.size = size
    elif ltype == "SPOT":
        ldata.shadow_soft_size = size
        ldata.spot_size = math.radians(52.0)
        ldata.spot_blend = 0.45
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = loc
    lobj.rotation_euler = rot
    bpy.context.scene.collection.objects.link(lobj)
    return lobj


def _setup_compositor_bloom(scene: bpy.types.Scene, threshold: float = 1.05, strength: float = 0.28, size: float = 0.65) -> None:
    """Attach a Blender 5.3 Compositor Bloom Glare graph for cinema-grade HDR highlight bloom."""
    try:
        ng = bpy.data.node_groups.new("Order66_BloomComp", "CompositorNodeTree")
        scene.compositing_node_group = ng
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        out = ng.nodes.new("NodeGroupOutput")
        gl.inputs["Type"].default_value = "Bloom"
        gl.inputs["Threshold"].default_value = threshold
        gl.inputs["Strength"].default_value = strength
        gl.inputs["Size"].default_value = size
        if "Saturation" in gl.inputs:
            gl.inputs["Saturation"].default_value = 1.05
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs["Image"], out.inputs["Image"])
    except Exception as exc:
        print(f"[RENDER] Compositor Bloom setup skipped: {exc}")


def _setup_night_world_and_camera(
    cam_pos: tuple[float, float, float],
    target: tuple[float, float, float],
    fov_deg: float,
    bg_col=(0.012, 0.018, 0.032),
    bg_strength: float = 0.30,
    exposure: float = 0.15,
    vol_density: float = 0.0,
    vol_color=(0.35, 0.42, 0.56),
    vol_anisotropy: float = 0.58,
    vol_end: float = 120.0,
    bloom_strength: float = 0.28,
    pano_path: Path | None = None,
) -> None:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    # EEVEE 5.3 cinema quality: raytraced glossy reflections + crisp shadows + smooth AA
    scene.eevee.taa_render_samples = 48
    scene.eevee.use_raytracing = True
    scene.eevee.use_shadows = True
    scene.eevee.shadow_resolution_scale = 1.0
    if vol_density > 0.0:
        scene.eevee.volumetric_start = 0.5
        scene.eevee.volumetric_end = vol_end
        scene.eevee.volumetric_samples = 64
        scene.eevee.use_volumetric_shadows = True

    # AgX Medium High Contrast for cinematic Star Wars film look!
    avail_vt = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in avail_vt else "Filmic"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = exposure

    _setup_compositor_bloom(scene, threshold=1.05, strength=bloom_strength, size=0.65)

    world = bpy.data.worlds.new("NightCoruscantWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    w_out = nt.nodes.get("World Output")
    if bg and pano_path is not None and pano_path.is_file():
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(-90.0))
        env_tex = nt.nodes.new("ShaderNodeTexEnvironment")
        env_img = bpy.data.images.load(str(pano_path), check_existing=True)
        env_tex.image = env_img
        nt.links.new(tex_coord.outputs["Generated"], mapping.inputs["Vector"])
        nt.links.new(mapping.outputs["Vector"], env_tex.inputs["Vector"])
        nt.links.new(env_tex.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = bg_strength
    elif bg:
        bg.inputs["Color"].default_value = (*bg_col, 1.0)
        bg.inputs["Strength"].default_value = bg_strength
    if vol_density > 0.0 and w_out is not None:
        vscat = nt.nodes.new("ShaderNodeVolumeScatter")
        vscat.inputs["Color"].default_value = (*vol_color, 1.0)
        vscat.inputs["Density"].default_value = vol_density
        vscat.inputs["Anisotropy"].default_value = vol_anisotropy
        nt.links.new(vscat.outputs["Volume"], w_out.inputs["Volume"])

    cam_data = bpy.data.cameras.new("VerifyCam")
    cam_data.lens_unit = "FOV"
    cam_data.angle = math.radians(fov_deg)
    cam_data.clip_start = 0.1
    cam_data.clip_end = 1200.0
    cam_obj = bpy.data.objects.new("VerifyCam", cam_data)
    cam_obj.location = Vector(cam_pos)
    direction = Vector(target) - Vector(cam_pos)
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj


def _import_glb_clean(glb_path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    added = [o for o in bpy.data.objects if o not in before]
    for o in added:
        lname = o.name.lower()
        if "-colonly" in lname:
            o.hide_render = True
            o.hide_viewport = True
        if lname.startswith("fx_") or "distant" in lname or "skyline" in lname or "cloud" in lname or "traffic" in lname or "lightshaft" in lname:
            if hasattr(o, "visible_shadow"):
                o.visible_shadow = False
        if o.type == "MESH" and o.data:
            for mat in o.data.materials:
                if mat is None:
                    continue
                mlow = mat.name.lower()
                if any(k in mlow for k in ("beam", "ribbon", "holomap", "plume", "mist", "cone", "ring", "magfield")):
                    if hasattr(mat, "surface_render_method"):
                        mat.surface_render_method = "BLENDED"
                    mat.use_backface_culling = False
                # Smooth analytical Fresnel alpha edge fade for volumetric moon-beam cones in EEVEE renders
                if "volumetricmoonbeam" in mlow and mat.node_tree:
                    nt = mat.node_tree
                    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
                    if bsdf is not None and bsdf.inputs["Alpha"].is_linked:
                        src_sock = bsdf.inputs["Alpha"].links[0].from_socket
                        lw = nt.nodes.new("ShaderNodeLayerWeight")
                        lw.inputs["Blend"].default_value = 0.45
                        inv = nt.nodes.new("ShaderNodeMath")
                        inv.operation = "SUBTRACT"
                        inv.inputs[0].default_value = 1.0
                        pwr = nt.nodes.new("ShaderNodeMath")
                        pwr.operation = "POWER"
                        pwr.inputs[1].default_value = 2.6
                        mul = nt.nodes.new("ShaderNodeMath")
                        mul.operation = "MULTIPLY"
                        nt.links.new(lw.outputs["Facing"], inv.inputs[1])
                        nt.links.new(inv.outputs[0], pwr.inputs[0])
                        nt.links.new(src_sock, mul.inputs[0])
                        nt.links.new(pwr.outputs[0], mul.inputs[1])
                        nt.links.new(mul.outputs[0], bsdf.inputs["Alpha"])
    return added


def render_verification_shots(selected_renders: set[str] | None = None) -> None:
    """Render all 5 cinema-grade 1600x900 night verification screenshots directly from the exported GLBs."""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    all_shots = {"grand_hall", "archives", "council", "map_room", "terrace_venator", "east_training", "west_sanctum", "black_vault", "hangar"}
    shots = all_shots if not selected_renders else (all_shots & selected_renders)

    # 1. Grand Processional Hall (Refs #16, #17, #24 — warm amber sconces on dark brushed pewter collars + moody smoky haze!)
    if "grand_hall" in shots and (ENV_DIR / "temple_grand_hall.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_grand_hall.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_grand_hall.glb")
        if (ENV_DIR / "temple_council_chamber.glb").exists():
            _import_glb_clean(ENV_DIR / "temple_council_chamber.glb")
        _setup_night_world_and_camera(
            (-1.80, -32.2, 2.75),
            (0.85, 22.0, 8.80),
            64.0,
            bg_col=(0.015, 0.014, 0.018),
            bg_strength=0.14,
            exposure=0.16,
            vol_density=0.0052,
            vol_color=(0.76, 0.58, 0.42),
            vol_anisotropy=0.62,
            vol_end=92.0,
            bloom_strength=0.28,
        )
        for py in (-30.0, -21.4, -12.8, -4.2, 4.2, 12.8, 21.4, 30.0):
            if py not in (-30.0, -21.4):
                _add_light(f"SconceL_{py}", "POINT", (-4.95, py, 3.25), (1.0, 0.62, 0.24), 310.0, 0.35, cast_shadow=(py in (-12.8, 4.2)))
            if py != -30.0:
                _add_light(f"SconceR_{py}", "POINT", (4.95, py, 3.25), (1.0, 0.62, 0.24), 310.0, 0.35, cast_shadow=(py in (-21.4, 12.8)))
        _add_light("StatueRimL1", "SPOT", (-8.8, -24.0, 9.8), (1.0, 0.72, 0.38), 2600.0, 1.5, (math.radians(32), math.radians(-18), 0), False)
        _add_light("StatueRimR1", "SPOT", (8.8, 6.5, 9.8), (1.0, 0.72, 0.38), 2600.0, 1.5, (math.radians(-30), math.radians(18), 0), False)
        _add_light("MoonSouthBreach", "AREA", (0.0, -36.5, 8.2), (0.45, 0.62, 0.92), 880.0, 7.0, (math.radians(65), 0, 0), True)
        _add_light("FireBreachSW", "POINT", (-5.2, -31.8, 1.5), (1.0, 0.42, 0.12), 1250.0, 1.1, cast_shadow=True)
        _add_light("FireBreachSE", "POINT", (5.4, -31.4, 1.5), (1.0, 0.42, 0.12), 1150.0, 1.1, cast_shadow=False)
        _add_light("NorthEndBacklight", "AREA", (0.0, 39.8, 5.6), (1.0, 0.78, 0.50), 2800.0, 7.0, (math.radians(-85), 0, 0), False)
        _add_light("OculusGlow", "POINT", (0.0, 35.0, 14.5), (0.88, 0.78, 0.64), 1150.0, 3.0, cast_shadow=False)
        _add_light("UpperVaultFill", "POINT", (0.0, 4.0, 22.0), (0.95, 0.72, 0.44), 2400.0, 5.5, cast_shadow=False)
        _add_light("UpperVaultFillN", "POINT", (0.0, 24.0, 22.4), (0.68, 0.78, 0.96), 1800.0, 4.5, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_grand_hall.png")
        bpy.ops.render.render(write_still=True)

    # 2. Jedi Archives (Refs #10, #11, #12 — moody cathedral library, cyan holobooks, bronze busts, warm table lamps, moonbeams!)
    if "archives" in shots and (ENV_DIR / "temple_archives.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_archives.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_archives.glb")
        _setup_night_world_and_camera(
            (22.2, 0.0, 5.85),
            (49.5, 0.0, 5.65),
            62.0,
            bg_col=(0.006, 0.010, 0.018),
            bg_strength=0.14,
            exposure=0.10,
            vol_density=0.0045,
            vol_color=(0.45, 0.72, 0.92),
            vol_anisotropy=0.65,
            vol_end=60.0,
            bloom_strength=0.32,
        )
        for lx in (29.5, 35.5, 41.5, 46.5):
            _add_light(f"HoloN_{lx}", "POINT", (lx, 5.3, 2.6), (0.08, 0.78, 0.96), 620.0, 1.8, cast_shadow=(lx == 35.5))
            _add_light(f"HoloTopN_{lx}", "POINT", (lx, 5.3, 7.0), (0.08, 0.78, 0.96), 520.0, 1.8, cast_shadow=False)
            if lx >= 37.5:
                _add_light(f"HoloS_{lx}", "POINT", (lx, -5.3, 2.6), (0.08, 0.78, 0.96), 620.0, 1.8, cast_shadow=(lx == 41.5))
                _add_light(f"HoloTopS_{lx}", "POINT", (lx, -5.3, 7.0), (0.08, 0.78, 0.96), 520.0, 1.8, cast_shadow=False)
        for rx_isl in (28.0, 34.4, 40.6):
            _add_light(f"ReadLamp_{rx_isl}", "POINT", (rx_isl, 0.0, 1.65), (1.0, 0.78, 0.44), 240.0, 0.45, cast_shadow=False)
        _add_light("RoseMoon", "AREA", (48.0, 0.0, 11.2), (0.58, 0.80, 1.0), 2600.0, 4.2, (0, math.radians(62), 0), True)
        _add_light("DamagedEmber", "POINT", (30.5, -7.2, 1.8), (1.0, 0.34, 0.08), 520.0, 0.8, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_archives.png")
        bpy.ops.render.render(write_still=True)

    # 3. High Council Chamber + Stormy Misty Distant Coruscant Spires (EXACT Ref #21!)
    if "council" in shots and (ENV_DIR / "temple_council_chamber.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_council.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_council_chamber.glb")
        if (ENV_DIR / "temple_terrace_skyline.glb").exists():
            _import_glb_clean(ENV_DIR / "temple_terrace_skyline.glb")
        _setup_night_world_and_camera(
            (0.0, 45.6, 2.75),
            (0.0, 58.0, 3.25),
            64.0,
            bg_col=(0.012, 0.020, 0.036),
            bg_strength=0.16,
            exposure=-0.18,
            vol_density=0.0020,
            vol_color=(0.44, 0.62, 0.84),
            vol_anisotropy=0.64,
            vol_end=38.0,
            bloom_strength=0.22,
            pano_path=ENV_DIR / "coruscant_skybox_360.jpg",
        )
        # Clean full-res EEVEE 5.3 raytracing + indirect glossy clamping (eliminates ALL lower-sill speckles!)
        ee = bpy.context.scene.eevee
        ee.taa_render_samples = 64
        ee.clamp_surface_direct = 12.0
        ee.clamp_surface_indirect = 3.0
        ee.gi_glossy_clamp = 3.0
        ee.shadow_ray_count = 3
        ee.shadow_step_count = 8
        if hasattr(ee, "ray_tracing_options"):
            rto = ee.ray_tracing_options
            rto.resolution_scale = "1"
            rto.screen_trace_quality = 0.65
            rto.trace_max_roughness = 0.45
            rto.use_denoise = True
            rto.denoise_spatial = True
            rto.denoise_bilateral = True

        # Dramatic moody Ref #21 nocturnal backlighting: directional stormy moonlight streaming ONLY from
        # OUTSIDE the curved windows to carve bright silvery-blue rim highlights along the fluted pillars,
        # Gothic window bevels & oxblood chair silhouettes while keeping interior faces in brooding night shadow!
        def _aim_light(lobj: bpy.types.Object, tgt: tuple[float, float, float]) -> None:
            lobj.rotation_euler = (Vector(tgt) - lobj.location).to_track_quat("-Z", "Y").to_euler()

        moon_nw = _add_light("StormMoonNW", "AREA", (-14.8, 64.0, 8.8), (0.58, 0.80, 1.0), 4600.0, 5.2, cast_shadow=True)
        _aim_light(moon_nw, (1.8, 50.2, 1.4))
        moon_ne = _add_light("StormMoonNE", "AREA", (14.8, 64.0, 8.4), (0.52, 0.76, 1.0), 2800.0, 5.2, cast_shadow=True)
        _aim_light(moon_ne, (-1.8, 50.5, 1.6))
        moon_hi = _add_light("StormMoonHighN", "AREA", (0.0, 68.5, 12.0), (0.56, 0.78, 1.0), 2600.0, 7.0, cast_shadow=False)
        _aim_light(moon_hi, (0.0, 51.2, 1.4))
        rim_w = _add_light("MoonRimW", "AREA", (-11.6, 54.5, 4.8), (0.56, 0.78, 1.0), 750.0, 3.6, cast_shadow=False)
        _aim_light(rim_w, (0.0, 55.8, 3.2))
        rim_e = _add_light("MoonRimE", "AREA", (11.6, 54.5, 4.8), (0.52, 0.76, 1.0), 620.0, 3.6, cast_shadow=False)
        _aim_light(rim_e, (0.0, 55.8, 3.2))
        _add_light("MoonFloorBounce", "POINT", (0.0, 52.2, 2.2), (0.56, 0.76, 1.0), 58.0, 3.0, cast_shadow=False)
        _add_light("EmberFloor", "POINT", (1.8, 49.2, 1.48), (1.0, 0.40, 0.10), 140.0, 0.55, cast_shadow=False)
        _add_light("EmberFloorL", "POINT", (-2.2, 50.8, 1.46), (1.0, 0.36, 0.08), 75.0, 0.50, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_council.png")
        bpy.ops.render.render(write_still=True)

    # 4. Map Room Holomap Amphitheater (EXACT Ref #8 Panel 1 — glowing blue Galactic Holomap + dark espresso tiers + razor-thin light slits!)
    if "map_room" in shots and (ENV_DIR / "temple_map_room.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_map_room.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_map_room.glb")
        _setup_night_world_and_camera(
            (-26.4, 2.4, 3.85),
            (-34.6, 10.6, 2.55),
            62.0,
            bg_col=(0.004, 0.005, 0.009),
            bg_strength=0.08,
            exposure=0.14,
            vol_density=0.0042,
            vol_color=(0.30, 0.64, 0.92),
            vol_anisotropy=0.62,
            vol_end=45.0,
            bloom_strength=0.34,
        )
        _add_light("HolomapCoreLight", "POINT", (-34.0, 9.2, 2.95), (0.14, 0.74, 1.0), 1950.0, 1.2, cast_shadow=True)
        _add_light("HolomapLowerBounce", "POINT", (-34.0, 9.2, 1.55), (0.16, 0.76, 1.0), 520.0, 0.8, cast_shadow=False)
        _add_light("VestibuleWarm", "POINT", (-34.0, 17.4, 3.6), (1.0, 0.72, 0.38), 540.0, 1.2, cast_shadow=False)
        _add_light("CoveW", "POINT", (-43.2, 12.2, 2.8), (1.0, 0.68, 0.34), 380.0, 1.8, cast_shadow=False)
        _add_light("CoveE", "POINT", (-24.8, 12.2, 2.8), (1.0, 0.68, 0.34), 380.0, 1.8, cast_shadow=False)
        _add_light("CoveNW", "POINT", (-39.5, 16.5, 2.8), (1.0, 0.68, 0.34), 360.0, 1.8, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_map_room.png")
        bpy.ops.render.render(write_still=True)

    # 5. Exterior Night Terrace + Wet Deck + Sleek Pole Lamps + Burning Ziggurat & 5 Spires + 155-425m Coruscant Skyline + Looming Venator!
    if "terrace_venator" in shots and (ENV_DIR / "temple_terrace_skyline.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_terrace_skyline.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_terrace_skyline.glb")
        if (ENV_DIR / "temple_grand_hall.glb").exists():
            _import_glb_clean(ENV_DIR / "temple_grand_hall.glb")
        if (ENV_DIR / "venator_skybox.glb").exists():
            ven_objs = _import_glb_clean(ENV_DIR / "venator_skybox.glb")
            # Frame the normalized 100m Venator cleanly high & distant in open night sky with generous
            # breathing room clear of the burning Temple roof ridge!
            for o in ven_objs:
                if o.parent is None:
                    o.location = Vector((206.0, -28.0, 124.0))
                    o.rotation_euler = Euler((math.radians(9.0), math.radians(-14.0), math.radians(134.0)), "XYZ")
                    o.scale = Vector((1.30, 1.30, 1.30))
        _setup_night_world_and_camera(
            (-26.8, -58.0, 3.45),
            (27.5, -34.5, 19.5),
            72.0,
            bg_col=(0.012, 0.018, 0.032),
            bg_strength=0.35,
            exposure=0.14,
            vol_density=0.00075,
            vol_color=(0.32, 0.42, 0.58),
            vol_anisotropy=0.58,
            vol_end=450.0,
            bloom_strength=0.28,
            pano_path=ENV_DIR / "coruscant_skybox_360.jpg",
        )
        _add_light("MoonSun", "SUN", (0, 0, 140), (0.54, 0.72, 1.0), 1.45, 1.0, (math.radians(46), math.radians(-20), math.radians(34)), True)
        for lx, ly in ((-19.5, -58.6), (-7.5, -58.6), (-9.4, -46.2), (9.4, -46.2), (7.5, -58.6), (19.5, -58.6), (30.2, -51.5), (30.2, -43.5)):
            _add_light(f"Lamp_{lx}_{ly}", "POINT", (lx, ly, 1.55), (1.0, 0.76, 0.38), 280.0, 0.38, cast_shadow=False)
        _add_light("FireDeckW", "POINT", (-6.2, -39.5, 1.4), (1.0, 0.38, 0.08), 1600.0, 1.2, cast_shadow=True)
        _add_light("FireDeckE", "POINT", (6.0, -39.2, 1.4), (1.0, 0.38, 0.08), 1500.0, 1.2, cast_shadow=False)
        _add_light("TempleBlaze", "POINT", (0.0, -14.0, 57.4), (1.0, 0.34, 0.06), 72000.0, 12.0, cast_shadow=False)
        # Crisp cool moonlight rim + warm city underside bounce illuminating the repositioned distant Venator!
        _add_light("VenatorRim", "POINT", (160.0, -56.0, 142.0), (0.72, 0.86, 1.0), 340000.0, 26.0, cast_shadow=False)
        _add_light("VenatorWarmUnder", "POINT", (175.0, -32.0, 56.0), (1.0, 0.50, 0.18), 105000.0, 22.0, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_terrace_skyline.png")
        bpy.ops.render.render(write_still=True)

    # 6. East Training Dojo & Fountains (+ seamless Portal 1 look-through into Starfighter Hangar Bay!)
    if "east_training" in shots and (ENV_DIR / "temple_east_training.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_east_training.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_east_training.glb")
        if (ENV_DIR / "temple_hangar.glb").exists():
            _import_glb_clean(ENV_DIR / "temple_hangar.glb")
        _setup_night_world_and_camera((52.5, -10.5, 3.4), (67.0, 3.5, 2.2), 64.0, bg_col=(0.012, 0.018, 0.032), bg_strength=0.16, exposure=0.22, vol_density=0.0028, vol_color=(0.68, 0.60, 0.48), vol_end=65.0)
        _add_light("DojoKey", "POINT", (64.0, 0.0, 9.5), (1.0, 0.80, 0.56), 2800.0, 3.2, cast_shadow=True)
        _add_light("DojoRimE", "POINT", (72.5, 0.0, 4.2), (0.62, 0.82, 1.0), 1100.0, 1.6, cast_shadow=False)
        _add_light("DojoFillS", "POINT", (58.0, -9.0, 3.8), (1.0, 0.72, 0.42), 750.0, 1.2, cast_shadow=False)
        _add_light("HangarPortalGlow", "POINT", (85.0, 0.0, 3.4), (0.62, 0.82, 1.0), 1600.0, 2.2, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_east_training.png")
        bpy.ops.render.render(write_still=True)

    # 7. West Sanctum & NW Reflection Rotunda
    if "west_sanctum" in shots and (ENV_DIR / "temple_west_sanctum.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_west_sanctum.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_west_sanctum.glb")
        _setup_night_world_and_camera((-44.4, 20.9, 3.0), (-40.0, 31.5, 1.6), 64.0, bg_col=(0.010, 0.016, 0.030), bg_strength=0.16, exposure=0.22, vol_density=0.0026, vol_color=(0.45, 0.68, 0.86), vol_end=65.0)
        _add_light("RotundaKey", "POINT", (-40.0, 31.5, 7.6), (0.56, 0.82, 1.0), 2200.0, 2.8, cast_shadow=True)
        _add_light("RotundaWarm", "POINT", (-30.0, 36.0, 4.2), (1.0, 0.76, 0.46), 900.0, 1.4, cast_shadow=False)
        _add_light("RotundaPool", "POINT", (-40.0, 31.5, 1.2), (0.18, 0.78, 0.96), 460.0, 0.9, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_west_sanctum.png")
        bpy.ops.render.render(write_still=True)

    # 8. Darkened Subterranean Training Chamber (lightsaber + severed sparking power cable!)
    if "black_vault" in shots and (ENV_DIR / "temple_black_vault.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_black_vault.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_black_vault.glb")
        _setup_night_world_and_camera((-51.5, -15.2, -4.2), (-50.8, -6.5, -5.3), 66.0, bg_col=(0.001, 0.001, 0.002), bg_strength=0.01, exposure=0.25, vol_density=0.0030, vol_color=(0.24, 0.56, 0.96), vol_end=35.0)
        _add_light("SimulatedSaberLight", "POINT", (-50.6, -9.8, -4.4), (0.22, 0.62, 1.0), 1100.0, 0.35, cast_shadow=True)
        _add_light("SimulatedCableSpark", "POINT", (-46.2, -8.4, -4.35), (0.65, 0.88, 1.0), 420.0, 0.14, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_black_vault.png")
        bpy.ops.render.render(write_still=True)

    # 9. Monumental Jedi Temple Starfighter Hangar Bay + Open East Coruscant Skyline Launch Aperture!
    if "hangar" in shots and (ENV_DIR / "temple_hangar.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_hangar.png ...")
        clear_scene()
        _import_glb_clean(ENV_DIR / "temple_hangar.glb")
        if (ENV_DIR / "temple_terrace_skyline.glb").exists():
            _import_glb_clean(ENV_DIR / "temple_terrace_skyline.glb")
        _setup_night_world_and_camera(
            (82.5, -11.5, 5.4),
            (114.0, 2.5, 2.2),
            68.0,
            bg_col=(0.012, 0.018, 0.032),
            bg_strength=0.40,
            exposure=0.22,
            vol_density=0.0018,
            vol_color=(0.48, 0.62, 0.82),
            vol_anisotropy=0.60,
            vol_end=140.0,
            bloom_strength=0.30,
            pano_path=ENV_DIR / "coruscant_skybox_360.jpg",
        )
        # Overhead warm cathedral-hangar luminaire key lights along the vaulted bay ceiling
        for hx in (90.0, 102.0, 114.0):
            _add_light(f"HangarVaultKey_{hx}", "AREA", (hx, 0.0, 15.2), (1.0, 0.84, 0.62), 6200.0, 6.5, (0.0, 0.0, 0.0), cast_shadow=(hx == 102.0))
            _add_light(f"HangarBayN_{hx}", "POINT", (hx, 14.5, 9.8), (1.0, 0.78, 0.50), 2200.0, 2.6, cast_shadow=False)
            _add_light(f"HangarBayS_{hx}", "POINT", (hx, -14.5, 9.8), (1.0, 0.78, 0.50), 2200.0, 2.6, cast_shadow=False)
        # Cool Coruscant night skyline rim light streaming in through the East magnetic launch aperture!
        ap_light = _add_light("CoruscantApertureRim", "AREA", (128.5, 0.0, 9.6), (0.46, 0.74, 1.0), 7500.0, 12.0, cast_shadow=True)
        ap_light.rotation_euler = (Vector((92.0, 0.0, 1.5)) - ap_light.location).to_track_quat("-Z", "Y").to_euler()
        # Center Hero Launch Turntable pool + Flight-Control Bridge cyan console glow + SW Bay ember glow
        _add_light("HeroPadPool", "POINT", (108.5, 0.0, 4.8), (1.0, 0.72, 0.36), 2400.0, 2.2, cast_shadow=False)
        _add_light("ControlBridgeCyan", "POINT", (84.2, 0.0, 6.2), (0.18, 0.78, 1.0), 1500.0, 1.6, cast_shadow=False)
        _add_light("MezzanineFillS", "POINT", (83.0, -14.0, 7.2), (1.0, 0.74, 0.44), 680.0, 1.4, cast_shadow=False)
        _add_light("SWBayEmber", "POINT", (84.5, -18.5, 1.6), (1.0, 0.38, 0.10), 1450.0, 1.1, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_hangar.png")
        bpy.ops.render.render(write_still=True)


# =============================================================================
# Main Entrypoint
# =============================================================================


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Build Order 66 Coruscant Jedi Temple Night Map")
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help="Comma-separated subset of zones to build: grand_hall,archives,council,map_room,terrace,east_training,west_sanctum,black_vault,hangar,venator,layout",
    )
    parser.add_argument("--skip-renders", action="store_true", help="Skip Blender EEVEE verification renders")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    all_targets = {"grand_hall", "archives", "council", "map_room", "terrace", "east_training", "west_sanctum", "black_vault", "hangar", "venator", "layout"}
    targets = {t.strip() for t in args.only.split(",") if t.strip()} if args.only else all_targets
    if "terrace_skyline" in targets:
        targets.discard("terrace_skyline")
        targets.add("terrace")

    stats: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="order66_temple_tex_") as tmp_str:
        scratch_dir = Path(tmp_str)
        tex = TextureLibrary(scratch_dir / "pbr")
        if targets & {"grand_hall", "archives", "council", "map_room", "terrace", "east_training", "west_sanctum", "black_vault", "hangar"}:
            tex.generate_all()

        if "grand_hall" in targets:
            mb, tris = build_grand_hall(tex)
            stats["temple_grand_hall.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "archives" in targets:
            mb, tris = build_archives(tex)
            stats["temple_archives.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "council" in targets:
            mb, tris = build_council_chamber(tex, scratch_dir)
            stats["temple_council_chamber.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "map_room" in targets:
            mb, tris = build_map_room(tex)
            stats["temple_map_room.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "terrace" in targets:
            mb, tris = build_terrace_skyline(tex)
            stats["temple_terrace_skyline.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "east_training" in targets:
            mb, tris = build_east_training(tex)
            stats["temple_east_training.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "west_sanctum" in targets:
            mb, tris = build_west_sanctum(tex)
            stats["temple_west_sanctum.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "black_vault" in targets:
            mb, tris = build_black_vault(tex)
            stats["temple_black_vault.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "hangar" in targets:
            mb, tris = build_hangar(tex)
            stats["temple_hangar.glb"] = {"size_mb": round(mb, 2), "tris": tris}
        if "venator" in targets:
            mb, tris = build_venator_skybox(scratch_dir)
            stats["venator_skybox.glb"] = {"size_mb": round(mb, 2), "tris": tris}

        if "layout" in targets:
            manifest = build_layout_manifest()
            layout_path = ENV_DIR / "temple_layout.json"
            layout_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(
                f"\n[LAYOUT] Wrote {layout_path.name} (v{manifest['version']}): "
                f"{len(manifest['jedi_spawns'])} Jedi spawns, "
                f"{len(manifest['trooper_spawns'])} Trooper spawns, "
                f"{len(manifest['hangar_ships'])} Hangar ships, "
                f"{len(manifest['prop_anchors'])} Prop anchors, "
                f"{len(manifest['fire_emitters'])} Fire emitters, "
                f"{len(manifest['explore_npcs'])} Explore NPCs, "
                f"{len(manifest['dark_stealth_zones'])} Dark stealth zones."
            )

        if not args.skip_renders:
            shot_map = {
                "grand_hall": "grand_hall",
                "archives": "archives",
                "council": "council",
                "map_room": "map_room",
                "terrace": "terrace_venator",
                "venator": "terrace_venator",
                "east_training": "east_training",
                "west_sanctum": "west_sanctum",
                "black_vault": "black_vault",
                "hangar": "hangar",
            }
            selected_shots = {shot_map[t] for t in targets if t in shot_map} if args.only else None
            render_verification_shots(selected_shots)

    # Budget verification summary
    print("\n" + "=" * 72)
    print("ORDER 66 CORUSCANT JEDI TEMPLE BUILD SUMMARY")
    print("=" * 72)
    budget_ok = True
    for fname, info in stats.items():
        cap = MAX_VENATOR_MB if "venator" in fname else MAX_ZONE_MB
        status = "OK" if info["size_mb"] <= cap else "OVER CAP!"
        if info["size_mb"] > cap:
            budget_ok = False
        print(f"  {fname:<32} {info['size_mb']:6.2f} MB (cap {cap:4.1f} MB) | {info['tris']:8,} tris | {status}")
    print("=" * 72)

    if not budget_ok:
        raise RuntimeError("One or more GLBs exceeded the VRAM/size cap!")


if __name__ == "__main__":
    main()
