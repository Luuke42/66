#!/usr/bin/env python3
"""Order 66: Fall of the Temple (v3.0.0) — Film-Reference Campaign Characters Pipeline.

Builds, validates, and renders the 4 canonical 69-bone Order66Rig campaign characters
using Blender 5.3.1, NumPy, and Pillow:
  1. assets/characters/huyang.glb             — Professor Huyang (Architect Droid, ~1.72 m)
  2. assets/characters/mace_windu.glb         — Master Mace Windu (Intact, ~1.92 m)
  3. assets/characters/mace_windu_one_arm.glb — Master Mace Windu (One-Armed, Battle-Scarred, ~1.92 m)
  4. assets/characters/darth_jar_jar.glb      — Darth Jar Jar (Gungan Sith Lord Boss, ~1.96 m)

Every GLB:
  - Uses the exact 69-bone tools/blender/canonical_rig.blend skeleton (100% compatible with
    all 93 v2.2.0 Jedi combat animations & RobeClothModifier).
  - Strictly < 6.0 MB (Quest 3 / GTX 1650 friendly).
  - Full procedural PBR maps (Albedo, Normal, Roughness, Metallic, Emissive).

Usage:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background ^
      --python tools\\blender\\build_campaign_characters.py -- [--only all|huyang|mace|mace_one_arm|jarjar|render]
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import struct
import sys
import tempfile
import time
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

# ==============================================================================
# PATHS & CANONICAL CONSTANTS
# ==============================================================================

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
RIG_BLEND = ROOT / "tools" / "blender" / "canonical_rig.blend"
RIG_SPEC_PATH = ROOT / "assets" / "characters" / "rig_spec.json"
OUT_CHAR_DIR = ROOT / "assets" / "characters"
JEDI_BODY_MALE_GLB = OUT_CHAR_DIR / "jedi_body_male.glb"
MACE_HEAD_GLB = OUT_CHAR_DIR / "jedi_heads" / "head_human_male_c.glb"

AUDIT_PNG = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch"
    r"\v300_campaign_chars_audit.png"
)

HEAD_PIVOT_WORLD = Vector((-0.00043, 0.05095, 1.57852))
NECK_PIVOT_WORLD = Vector((-0.00054, 0.06415, 1.52488))
MAX_GLB_MB = 6.0

TMP_DIR = Path(tempfile.mkdtemp(prefix="order66_v300_chars_"))
_IMG_CACHE: dict[tuple[str, str], bpy.types.Image] = {}


# ==============================================================================
# GENERAL SCENE, MATH & RIG UTILITIES
# ==============================================================================


def reset_scene() -> None:
    _IMG_CACHE.clear()
    bpy.ops.wm.read_factory_settings(use_empty=True)


def select_only(objs) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    if isinstance(objs, bpy.types.Object):
        objs = [objs]
    for obj in objs:
        obj.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def set_smooth_shading(mesh_obj: bpy.types.Object) -> None:
    mesh = mesh_obj.data
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def apply_modifiers_eval(obj: bpy.types.Object) -> bpy.types.Object:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(depsgraph)
    new_mesh = bpy.data.meshes.new_from_object(eo, preserve_all_data_layers=True, depsgraph=depsgraph)
    old_mesh = obj.data
    obj.modifiers.clear()
    obj.data = new_mesh
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    return obj


def append_canonical_rig() -> bpy.types.Object:
    with bpy.data.libraries.load(str(RIG_BLEND), link=False) as (data_from, data_to):
        data_to.objects = [name for name in data_from.objects if name == "Order66Rig"]
    if not data_to.objects:
        raise RuntimeError(f"Order66Rig not found in {RIG_BLEND}")
    rig = data_to.objects[0]
    bpy.context.scene.collection.objects.link(rig)
    rig.location = Vector((0.0, 0.0, 0.0))
    rig.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    rig.scale = Vector((1.0, 1.0, 1.0))
    rig.animation_data_clear()
    for pb in rig.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    return rig


def bind_mesh_to_rig(mesh_obj: bpy.types.Object, rig: bpy.types.Object) -> None:
    mesh_obj.parent = rig
    mesh_obj.matrix_parent_inverse.identity()
    for mod in list(mesh_obj.modifiers):
        if mod.type == "ARMATURE":
            mesh_obj.modifiers.remove(mod)
    arm_mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    arm_mod.object = rig
    arm_mod.use_vertex_groups = True


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-12:
        return 1.0 if x >= e1 else 0.0
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def smoothstep_np(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def point_to_segment_dist(p: Vector, a: Vector, b: Vector) -> tuple[float, float]:
    ab = b - a
    l2 = ab.length_squared
    if l2 < 1e-10:
        return (p - a).length, 0.0
    t = max(0.0, min(1.0, (p - a).dot(ab) / l2))
    return (p - (a + ab * t)).length, t


def orthonormal_basis_from_axis(axis: Vector, ref: Vector | None = None) -> tuple[Vector, Vector, Vector]:
    z = axis.normalized()
    if ref is None:
        ref = Vector((0.0, -1.0, 0.0)) if abs(z.y) < 0.85 else Vector((1.0, 0.0, 0.0))
    x = ref.cross(z)
    if x.length < 1e-5:
        ref2 = Vector((1.0, 0.0, 0.0)) if abs(z.x) < 0.85 else Vector((0.0, 0.0, 1.0))
        x = ref2.cross(z)
    x.normalize()
    y = z.cross(x).normalized()
    return x, y, z


def catmull_rom_chain(pts: list[Vector], samples_per_seg: int = 8) -> list[Vector]:
    n = len(pts)
    if n < 2:
        return list(pts)
    ext = [pts[0] * 2.0 - pts[1]] + list(pts) + [pts[-1] * 2.0 - pts[-2]]
    out: list[Vector] = []
    for i in range(n - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        steps = samples_per_seg if i < n - 2 else samples_per_seg + 1
        for k in range(steps):
            t = k / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            p = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(p)
    return out


def catmull_rom_scalar(vals: list[float], samples_per_seg: int = 8) -> list[float]:
    n = len(vals)
    if n < 2:
        return list(vals)
    ext = [vals[0] * 2.0 - vals[1]] + list(vals) + [vals[-1] * 2.0 - vals[-2]]
    out: list[float] = []
    for i in range(n - 1):
        v0, v1, v2, v3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        steps = samples_per_seg if i < n - 2 else samples_per_seg + 1
        for k in range(steps):
            t = k / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            v = 0.5 * (
                (2.0 * v1)
                + (-v0 + v2) * t
                + (2.0 * v0 - 5.0 * v1 + 4.0 * v2 - v3) * t2
                + (-v0 + 3.0 * v1 - 3.0 * v2 + v3) * t3
            )
            out.append(max(0.0008, v))
    return out


def compute_transport_frames(pts: list[Vector], init_side: Vector) -> list[tuple[Vector, Vector, Vector]]:
    n = len(pts)
    frames: list[tuple[Vector, Vector, Vector]] = []
    prev_t: Vector | None = None
    prev_s: Vector | None = None
    for i in range(n):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        if prev_t is None:
            side = init_side - tang * init_side.dot(tang)
            if side.length < 1e-5:
                side = Vector((1.0, 0.0, 0.0))
                side = side - tang * side.dot(tang)
            side.normalize()
        else:
            rot_q = prev_t.rotation_difference(tang)
            side = rot_q @ prev_s
            side = (side - tang * side.dot(tang)).normalized()
        fwd = tang.cross(side).normalized()
        side = fwd.cross(tang).normalized()
        frames.append((tang, side, fwd))
        prev_t, prev_s = tang, side
    return frames


# ==============================================================================
# HIGH-DETAIL HARD-SURFACE & ORGANIC BMESH BUILDERS (>= 24 SEGS, BEVELED!)
# ==============================================================================


def _superellipse_xy(ang: float, rx: float, ry: float, power: float = 2.0, trap: float = 0.0) -> tuple[float, float]:
    c = math.cos(ang)
    s = math.sin(ang)
    exp = 2.0 / max(power, 0.5)
    x = math.copysign(abs(c) ** exp, c) * rx
    y = math.copysign(abs(s) ** exp, s) * ry
    # Optional trapezoid taper along y (narrower in front or back)
    x *= 1.0 + trap * s
    return x, y


def add_superellipse_loft(
    bm: bmesh.types.BMesh,
    stations: list[tuple[Vector, Vector, Vector, float, float, float, float]],
    segs: int = 32,
    cap_start: bool = True,
    cap_end: bool = True,
    mat_idx: int = 0,
    uv_scale: float = 2.5,
) -> list[bmesh.types.BMFace]:
    """Loft a beveled superellipse/trapezoid solid through 3D stations.

    Each station = (center, right_vec, fwd_vec, rx, ry, power, trap).
    """
    uv_layer = bm.loops.layers.uv.verify()
    rings: list[list[bmesh.types.BMVert]] = []
    arc_v = [0.0]
    for i in range(1, len(stations)):
        arc_v.append(arc_v[-1] + (stations[i][0] - stations[i - 1][0]).length * uv_scale)

    for c, rvec, fvec, rx, ry, pwr, trp in stations:
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            lx, ly = _superellipse_xy(ang, rx, ry, pwr, trp)
            p = c + rvec * lx + fvec * ly
            ring.append(bm.verts.new(p))
        rings.append(ring)

    created: list[bmesh.types.BMFace] = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        v0, v1 = arc_v[i], arc_v[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            u0 = s / float(segs)
            u1 = (s + 1) / float(segs)
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            for lp, uv in zip(f.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                lp[uv_layer].uv = uv
            created.append(f)

    if cap_start and len(rings) >= 2:
        c0 = stations[0][0]
        vc = bm.verts.new(c0)
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((rings[0][sn], rings[0][s], vc))
            f.material_index = mat_idx
            for lp in f.loops:
                lp[uv_layer].uv = (0.5, 0.5)
            created.append(f)

    if cap_end and len(rings) >= 2:
        cn = stations[-1][0]
        vc = bm.verts.new(cn)
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((rings[-1][s], rings[-1][sn], vc))
            f.material_index = mat_idx
            for lp in f.loops:
                lp[uv_layer].uv = (0.5, 0.5)
            created.append(f)

    return created


def add_lathe_profile(
    bm: bmesh.types.BMesh,
    origin: Vector,
    axis: Vector,
    profile_zr: list[tuple[float, float]],
    segs: int = 32,
    cap_start: bool = True,
    cap_end: bool = True,
    mat_idx: int = 0,
    uv_scale: float = 3.0,
    radial_uv: bool = False,
) -> list[bmesh.types.BMFace]:
    """Revolve a multi-step lathe profile [(axial_dist, radius), ...] around origin+axis."""
    bx, by, bz = orthonormal_basis_from_axis(axis)
    uv_layer = bm.loops.layers.uv.verify()
    rings = []
    arc_v = [0.0]
    for i in range(1, len(profile_zr)):
        dz = profile_zr[i][0] - profile_zr[i - 1][0]
        dr = profile_zr[i][1] - profile_zr[i - 1][1]
        arc_v.append(arc_v[-1] + math.hypot(dz, dr) * uv_scale)

    max_r = max((r for _, r in profile_zr), default=0.01) + 1e-6
    for z_off, rad in profile_zr:
        ring = []
        base = origin + bz * z_off
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            p = base + (bx * math.cos(ang) + by * math.sin(ang)) * rad
            ring.append(bm.verts.new(p))
        rings.append(ring)

    created = []
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        rad0, rad1 = profile_zr[i][1], profile_zr[i + 1][1]
        v0, v1 = arc_v[i], arc_v[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_idx
            if radial_uv:
                a0 = 2.0 * math.pi * s / segs
                a1 = 2.0 * math.pi * sn / segs
                uvs = (
                    (0.5 + 0.48 * (rad0 / max_r) * math.cos(a0), 0.5 + 0.48 * (rad0 / max_r) * math.sin(a0)),
                    (0.5 + 0.48 * (rad0 / max_r) * math.cos(a1), 0.5 + 0.48 * (rad0 / max_r) * math.sin(a1)),
                    (0.5 + 0.48 * (rad1 / max_r) * math.cos(a1), 0.5 + 0.48 * (rad1 / max_r) * math.sin(a1)),
                    (0.5 + 0.48 * (rad1 / max_r) * math.cos(a0), 0.5 + 0.48 * (rad1 / max_r) * math.sin(a0)),
                )
            else:
                u0 = s / float(segs)
                u1 = (s + 1) / float(segs)
                uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for lp, uv in zip(f.loops, uvs):
                lp[uv_layer].uv = uv
            created.append(f)

    if cap_start:
        vc = bm.verts.new(origin + bz * profile_zr[0][0])
        rad0 = profile_zr[0][1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((rings[0][sn], rings[0][s], vc))
            f.material_index = mat_idx
            if radial_uv:
                a0 = 2.0 * math.pi * s / segs
                a1 = 2.0 * math.pi * sn / segs
                for lp, uv in zip(
                    f.loops,
                    (
                        (0.5 + 0.48 * (rad0 / max_r) * math.cos(a1), 0.5 + 0.48 * (rad0 / max_r) * math.sin(a1)),
                        (0.5 + 0.48 * (rad0 / max_r) * math.cos(a0), 0.5 + 0.48 * (rad0 / max_r) * math.sin(a0)),
                        (0.5, 0.5),
                    ),
                ):
                    lp[uv_layer].uv = uv
            else:
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5, 0.5)
            created.append(f)

    if cap_end:
        vc = bm.verts.new(origin + bz * profile_zr[-1][0])
        radn = profile_zr[-1][1]
        for s in range(segs):
            sn = (s + 1) % segs
            f = bm.faces.new((rings[-1][s], rings[-1][sn], vc))
            f.material_index = mat_idx
            if radial_uv:
                a0 = 2.0 * math.pi * s / segs
                a1 = 2.0 * math.pi * sn / segs
                for lp, uv in zip(
                    f.loops,
                    (
                        (0.5 + 0.48 * (radn / max_r) * math.cos(a0), 0.5 + 0.48 * (radn / max_r) * math.sin(a0)),
                        (0.5 + 0.48 * (radn / max_r) * math.cos(a1), 0.5 + 0.48 * (radn / max_r) * math.sin(a1)),
                        (0.5, 0.5),
                    ),
                ):
                    lp[uv_layer].uv = uv
            else:
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5, 0.5)
            created.append(f)

    return created


def add_hydraulic_piston(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    r_cyl: float = 0.0085,
    r_rod: float = 0.0046,
    mat_cyl: int = 2,
    mat_rod: int = 1,
    segs: int = 24,
) -> None:
    """Build a multi-stage mechanical hydraulic actuator with clevis caps, wiper collar & chrome rod."""
    vec = p1 - p0
    L = vec.length
    if L < 1e-4:
        return
    ax = vec / L
    # Outer dark cylinder body (0% .. 56% of length) with flanged collar & bevels
    prof_cyl = [
        (0.0, r_cyl * 0.65),
        (L * 0.04, r_cyl * 1.12),
        (L * 0.08, r_cyl * 1.12),
        (L * 0.10, r_cyl * 0.96),
        (L * 0.48, r_cyl * 0.96),
        (L * 0.51, r_cyl * 1.18),
        (L * 0.56, r_cyl * 1.18),
        (L * 0.58, r_rod * 1.15),
    ]
    add_lathe_profile(bm, p0, ax, prof_cyl, segs=segs, mat_idx=mat_cyl)
    # Inner gleaming rod (54% .. 100%) with end clevis collar
    prof_rod = [
        (L * 0.54, r_rod),
        (L * 0.90, r_rod),
        (L * 0.92, r_cyl * 0.95),
        (L * 0.97, r_cyl * 0.95),
        (L, r_cyl * 0.60),
    ]
    add_lathe_profile(bm, p0, ax, prof_rod, segs=segs, mat_idx=mat_rod)


def add_beveled_bar(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    rx0: float,
    ry0: float,
    rx1: float | None = None,
    ry1: float | None = None,
    ref_fwd: Vector | None = None,
    power: float = 3.4,
    segs: int = 24,
    mat_idx: int = 0,
    bevel_frac: float = 0.08,
) -> None:
    """Create a chamfered/beveled structural armor strut or limb casing between p0 and p1."""
    if rx1 is None:
        rx1 = rx0
    if ry1 is None:
        ry1 = ry0
    vec = p1 - p0
    L = vec.length
    if L < 1e-5:
        return
    ax = vec / L
    rx_v, ry_v, _ = orthonormal_basis_from_axis(ax, ref_fwd)
    bf = max(0.02, min(0.20, bevel_frac))
    stations = [
        (p0, rx_v, ry_v, rx0 * 0.78, ry0 * 0.78, power, 0.0),
        (p0 + ax * (L * bf), rx_v, ry_v, rx0, ry0, power, 0.0),
        (p0 + ax * (L * (1.0 - bf)), rx_v, ry_v, rx1, ry1, power, 0.0),
        (p1, rx_v, ry_v, rx1 * 0.78, ry1 * 0.78, power, 0.0),
    ]
    add_superellipse_loft(bm, stations, segs=segs, mat_idx=mat_idx)


def add_curved_armor_shell(
    bm: bmesh.types.BMesh,
    center: Vector,
    right: Vector,
    up: Vector,
    fwd: Vector,
    width: float,
    height: float,
    thick: float,
    curve_x: float = 0.025,
    curve_z: float = 0.012,
    nu: int = 12,
    nv: int = 10,
    mat_idx: int = 0,
    taper_top: float = 1.0,
    taper_bot: float = 1.0,
) -> None:
    """Build a thick solid curved beveled armor plate (pauldrons, chestplates, greaves)."""
    uv_layer = bm.loops.layers.uv.verify()
    front_grid = []
    back_grid = []
    for iv in range(nv + 1):
        tv = iv / float(nv)  # 0=bot .. 1=top
        v_s = (tv - 0.5) * 2.0  # -1..1
        w_taper = taper_bot + (taper_top - taper_bot) * tv
        row_f = []
        row_b = []
        for iu in range(nu + 1):
            tu = iu / float(nu)
            u_s = (tu - 0.5) * 2.0  # -1..1
            # Smooth edge bevel thinning right at border
            edge_u = min(tu, 1.0 - tu)
            edge_v = min(tv, 1.0 - tv)
            edge_f = min(1.0, min(edge_u, edge_v) * 6.0)
            th_local = thick * (0.35 + 0.65 * edge_f)
            lx = u_s * 0.5 * width * w_taper
            lz = v_s * 0.5 * height
            # Outward dome curve along fwd
            ly = -curve_x * (u_s * u_s) - curve_z * (v_s * v_s)
            p_mid = center + right * lx + up * lz + fwd * ly
            # Approximate outward normal of curved shell
            nrm = (fwd + right * (2.0 * curve_x * u_s / max(width, 0.02)) + up * (2.0 * curve_z * v_s / max(height, 0.02))).normalized()
            row_f.append(bm.verts.new(p_mid + nrm * (0.5 * th_local)))
            row_b.append(bm.verts.new(p_mid - nrm * (0.5 * th_local)))
        front_grid.append(row_f)
        back_grid.append(row_b)

    def _mk_face(verts, uvs):
        f = bm.faces.new(verts)
        f.material_index = mat_idx
        for lp, uv in zip(f.loops, uvs):
            lp[uv_layer].uv = uv

    for iv in range(nv):
        for iu in range(nu):
            u0, u1 = iu / float(nu), (iu + 1) / float(nu)
            v0, v1 = iv / float(nv), (iv + 1) / float(nv)
            # Front outer face
            _mk_face(
                (front_grid[iv][iu], front_grid[iv][iu + 1], front_grid[iv + 1][iu + 1], front_grid[iv + 1][iu]),
                ((u0, v0), (u1, v0), (u1, v1), (u0, v1)),
            )
            # Back inner face (reversed winding)
            _mk_face(
                (back_grid[iv][iu + 1], back_grid[iv][iu], back_grid[iv + 1][iu], back_grid[iv + 1][iu + 1]),
                ((u1, v0), (u0, v0), (u0, v1), (u1, v1)),
            )

    # Stitch perimeter rim cleanly
    for iu in range(nu):
        u0, u1 = iu / float(nu), (iu + 1) / float(nu)
        _mk_face((back_grid[0][iu], back_grid[0][iu + 1], front_grid[0][iu + 1], front_grid[0][iu]), ((u0, 0), (u1, 0), (u1, 0.05), (u0, 0.05)))
        _mk_face((front_grid[nv][iu], front_grid[nv][iu + 1], back_grid[nv][iu + 1], back_grid[nv][iu]), ((u0, 0.95), (u1, 0.95), (u1, 1), (u0, 1)))
    for iv in range(nv):
        v0, v1 = iv / float(nv), (iv + 1) / float(nv)
        _mk_face((front_grid[iv][0], front_grid[iv + 1][0], back_grid[iv + 1][0], back_grid[iv][0]), ((0, v0), (0, v1), (0.05, v1), (0.05, v0)))
        _mk_face((back_grid[iv][nu], back_grid[iv + 1][nu], front_grid[iv + 1][nu], front_grid[iv][nu]), ((0.95, v0), (0.95, v1), (1, v1), (1, v0)))


def add_curved_spike(
    bm: bmesh.types.BMesh,
    ctrl_pts: list[Vector],
    radii: list[float],
    segs: int = 24,
    mat_idx: int = 0,
    ridge_sharp: float = 2.6,
) -> None:
    """Build a sculpted forged curved armor spike/blade along a 3D spline."""
    pts = catmull_rom_chain(ctrl_pts, samples_per_seg=5)
    rads = catmull_rom_scalar(radii, samples_per_seg=5)
    frames = compute_transport_frames(pts, Vector((0.0, -1.0, 0.0)))
    stations = []
    for i, (p, r, (t, s, f)) in enumerate(zip(pts, rads, frames)):
        frac = i / float(max(len(pts) - 1, 1))
        # Blade-like forged cross section slightly flatter in side, sharper edge toward fwd
        rx = max(0.0008, r * (0.78 - 0.15 * frac))
        ry = max(0.0010, r * (1.15 - 0.15 * frac))
        stations.append((p, s, f, rx, ry, ridge_sharp, 0.18))
    add_superellipse_loft(bm, stations, segs=segs, cap_start=True, cap_end=True, mat_idx=mat_idx)


def add_closed_organic_loft(
    bm: bmesh.types.BMesh,
    ctrl_pts: list[Vector],
    ctrl_rx: list[float],
    ctrl_ry: list[float],
    init_side: Vector,
    segs: int = 28,
    samples_per_seg: int = 6,
    cap_start_dome: bool = True,
    cap_end_tip: bool = True,
    flute_amp: float = 0.0,
) -> None:
    """Create a watertight smooth organic spline-loft for Voxel Remesh fusion."""
    pts = catmull_rom_chain(ctrl_pts, samples_per_seg)
    rxs = catmull_rom_scalar(ctrl_rx, samples_per_seg)
    rys = catmull_rom_scalar(ctrl_ry, samples_per_seg)
    frames = compute_transport_frames(pts, init_side)

    ring_pts, ring_rx, ring_ry, ring_fr = [], [], [], []
    if cap_start_dome:
        t0, _, _ = frames[0]
        r_d = 0.45 * min(rxs[0], rys[0])
        for k in (0.82, 0.42):
            ang = k * math.pi * 0.5
            ring_pts.append(pts[0] - t0 * (r_d * math.sin(ang)))
            c = math.cos(ang)
            ring_rx.append(max(0.002, rxs[0] * c))
            ring_ry.append(max(0.002, rys[0] * c))
            ring_fr.append(frames[0])

    ring_pts.extend(pts)
    ring_rx.extend(rxs)
    ring_ry.extend(rys)
    ring_fr.extend(frames)

    if cap_end_tip:
        tn, _, _ = frames[-1]
        r_t = max(0.002, 0.5 * (rxs[-1] + rys[-1]))
        for frac, sc in ((0.45, 0.68), (0.82, 0.30)):
            ring_pts.append(pts[-1] + tn * (r_t * 1.9 * frac))
            ring_rx.append(max(0.001, rxs[-1] * sc))
            ring_ry.append(max(0.001, rys[-1] * sc))
            ring_fr.append(frames[-1])

    rings = []
    n_r = len(ring_pts)
    for idx_r, (p, rx, ry, (t, s, f)) in enumerate(zip(ring_pts, ring_rx, ring_ry, ring_fr)):
        frac = idx_r / float(max(n_r - 1, 1))
        ring = []
        for j in range(segs):
            a = 2.0 * math.pi * j / segs
            ca, sa = math.cos(a), math.sin(a)
            # Subtle organic longitudinal cartilage rib fluting for Gungan haillu ears
            rib = 1.0 + flute_amp * math.sin(frac * math.pi) * (0.5 * math.cos(2.0 * a) + 0.35 * math.cos(4.0 * a))
            co = p + s * (ca * rx * rib) + f * (sa * ry)
            ring.append(bm.verts.new(co))
        rings.append(ring)

    for i in range(n_r - 1):
        r0, r1 = rings[i], rings[i + 1]
        for j in range(segs):
            jn = (j + 1) % segs
            try:
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
            except ValueError:
                pass

    t0, _, _ = ring_fr[0]
    vs = bm.verts.new(ring_pts[0] - t0 * (0.28 * min(ring_rx[0], ring_ry[0])))
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bm.faces.new((vs, rings[0][jn], rings[0][j]))
        except ValueError:
            pass

    tn, _, _ = ring_fr[-1]
    ve = bm.verts.new(ring_pts[-1] + tn * (0.60 * max(0.0015, min(ring_rx[-1], ring_ry[-1]))))
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bm.faces.new((rings[-1][j], rings[-1][jn], ve))
        except ValueError:
            pass


# ==============================================================================
# PROCEDURAL FILM-REFERENCE PBR TEXTURE & MATERIAL LIBRARY
# ==============================================================================


def _periodic_fft_noise(size: int, sigma_freq: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft_n = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    filtered = np.fft.irfft2(fft_n * np.exp(-f2 / (sigma_freq * sigma_freq)), s=(size, size)).astype(np.float32)
    return filtered / max(float(filtered.std()), 1e-5)


def value_noise_3d(x: np.ndarray, y: np.ndarray, z: np.ndarray, seed: int = 17) -> np.ndarray:
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    iz = np.floor(z).astype(np.int64)
    fx = x - ix
    fy = y - iy
    fz = z - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    uz = fz * fz * (3.0 - 2.0 * fz)

    def h(ax, ay, az):
        n = (ax * 374761393 + ay * 668265263 + az * 2147483647 + seed * 1597334677) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        n = n ^ (n >> 16)
        return (n.astype(np.float32) / 2147483647.5) - 1.0

    c000 = h(ix, iy, iz)
    c100 = h(ix + 1, iy, iz)
    c010 = h(ix, iy + 1, iz)
    c110 = h(ix + 1, iy + 1, iz)
    c001 = h(ix, iy, iz + 1)
    c101 = h(ix + 1, iy, iz + 1)
    c011 = h(ix, iy + 1, iz + 1)
    c111 = h(ix + 1, iy + 1, iz + 1)
    c00 = c000 * (1.0 - ux) + c100 * ux
    c10 = c010 * (1.0 - ux) + c110 * ux
    c01 = c001 * (1.0 - ux) + c101 * ux
    c11 = c011 * (1.0 - ux) + c111 * ux
    c0 = c00 * (1.0 - uy) + c10 * uy
    c1 = c01 * (1.0 - uy) + c11 * uy
    return c0 * (1.0 - uz) + c1 * uz


def fbm_3d(x: np.ndarray, y: np.ndarray, z: np.ndarray, octaves: int = 4, seed: int = 17) -> np.ndarray:
    tot = np.zeros_like(x, dtype=np.float32)
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for o in range(octaves):
        tot += amp * value_noise_3d(x * freq, y * freq, z * freq, seed=seed + o * 31)
        norm += amp
        amp *= 0.5
        freq *= 2.05
    return tot / max(norm, 1e-6)


def height_to_normal_png(height: np.ndarray, strength: float, out_path: Path, quantize_6bit: bool = False) -> Path:
    h = height.astype(np.float32)
    tl = np.roll(np.roll(h, 1, axis=0), 1, axis=1)
    tc = np.roll(h, 1, axis=0)
    tr = np.roll(np.roll(h, 1, axis=0), -1, axis=1)
    ml = np.roll(h, 1, axis=1)
    mr = np.roll(h, -1, axis=1)
    bl = np.roll(np.roll(h, -1, axis=0), 1, axis=1)
    bc = np.roll(h, -1, axis=0)
    br = np.roll(np.roll(h, -1, axis=0), -1, axis=1)
    dx = ((tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl)) / 8.0
    dy = ((bl + 2.0 * bc + br) - (tl + 2.0 * tc + tr)) / 8.0
    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(nx)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    out_arr = np.empty((h.shape[0], h.shape[1], 3), dtype=np.uint8)
    if quantize_6bit:
        out_arr[:, :, 0] = (np.clip(np.round((nx * inv * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)
        out_arr[:, :, 1] = (np.clip(np.round((ny * inv * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)
        out_arr[:, :, 2] = (np.clip(np.round((nz * inv * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)
    else:
        out_arr[:, :, 0] = np.clip((nx * inv * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
        out_arr[:, :, 1] = np.clip((ny * inv * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
        out_arr[:, :, 2] = np.clip((nz * inv * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_arr, mode="RGB").save(out_path, format="PNG", optimize=True, compress_level=9)
    return out_path


def save_jpg(rgb_01: np.ndarray, out_path: Path, quality: int = 90) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(rgb_01, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB").save(
        out_path, format="JPEG", quality=quality, optimize=True
    )
    return out_path


def save_gray_png(gray_01: np.ndarray, out_path: Path, resize_to: int | None = None) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray((np.clip(gray_01, 0.0, 1.0) * 255.0).astype(np.uint8), mode="L")
    if resize_to is not None and im.size[0] != resize_to:
        im = im.resize((resize_to, resize_to), Image.Resampling.LANCZOS)
    im.save(out_path, format="PNG", optimize=True, compress_level=9)
    return out_path


def load_packed_image(img_path: Path, colorspace: str = "sRGB", name: str | None = None) -> bpy.types.Image:
    key = (str(img_path.resolve()), colorspace)
    cached = _IMG_CACHE.get(key)
    if cached is not None and cached.name in bpy.data.images:
        return cached
    img = bpy.data.images.load(str(img_path), check_existing=False)
    if name:
        img.name = name
    img.colorspace_settings.name = colorspace
    img.pack()
    _IMG_CACHE[key] = img
    return img


def make_pbr_material(
    name: str,
    base_color_path: Path | None = None,
    normal_path: Path | None = None,
    roughness_path: Path | None = None,
    metallic_path: Path | None = None,
    emissive_path: Path | None = None,
    base_color: tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0),
    roughness_val: float = 0.5,
    metallic_val: float = 0.0,
    normal_strength: float = 0.9,
    emissive_color: tuple[float, float, float, float] | None = None,
    emissive_strength: float = 0.0,
    subsurface_weight: float = 0.0,
    coat_weight: float = 0.0,
    double_sided: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (480, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (140, 0)
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness_val
    bsdf.inputs["Metallic"].default_value = metallic_val
    if subsurface_weight > 0.0 and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface_weight
    if coat_weight > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        bsdf.inputs["Coat Roughness"].default_value = 0.08
    if emissive_strength > 0.0 and "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = emissive_strength
        if emissive_color is not None and "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emissive_color

    if base_color_path is not None and base_color_path.exists():
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-360, 280)
        tex.image = load_packed_image(base_color_path, "sRGB", f"{name}_bc")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if roughness_path is not None and roughness_path.exists():
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-360, 20)
        tex.image = load_packed_image(roughness_path, "Non-Color", f"{name}_r")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

    if metallic_path is not None and metallic_path.exists():
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-360, -220)
        tex.image = load_packed_image(metallic_path, "Non-Color", f"{name}_m")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])

    if normal_path is not None and normal_path.exists():
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-540, -480)
        tex.image = load_packed_image(normal_path, "Non-Color", f"{name}_n")
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-160, -480)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emissive_path is not None and emissive_path.exists() and emissive_strength > 0.0 and "Emission Color" in bsdf.inputs:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-360, -740)
        tex.image = load_packed_image(emissive_path, "sRGB", f"{name}_em")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])

    mat.use_backface_culling = not double_sided
    return mat


def synth_woven_wool_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    weave_cycles: int = 240,
    rough_base: float = 0.88,
    bc_size: int = 512,
    n_size: int = 512,
    seed: int = 1001,
    crimson_stripe_edges: bool = False,
    soot_weathering: float = 0.0,
) -> tuple[Path, Path, Path]:
    """Synthesize seamless fine Star Wars 2/2 diagonal wool twill Albedo (JPG) + Normal/Roughness (PNG)."""
    sz = max(bc_size, n_size)
    u = np.arange(sz, dtype=np.float32)[None, :] * (weave_cycles / float(sz))
    v = np.arange(sz, dtype=np.float32)[:, None] * (weave_cycles / float(sz))
    fu = u - np.floor(u)
    fv = v - np.floor(v)
    warp_p = np.sin(fu * math.pi) ** 0.72
    weft_p = np.sin(fv * math.pi) ** 0.72
    tw_ph = (u + v) * (math.pi * 0.5)
    w_over = 0.5 + 0.5 * np.tanh(2.2 * np.sin(tw_ph))
    yarn_h = w_over * warp_p * (0.55 + 0.45 * np.sin(tw_ph)) + (1.0 - w_over) * weft_p * (0.55 - 0.45 * np.sin(tw_ph))

    slub = _periodic_fft_noise(sz, 0.065, seed)
    macro = _periodic_fft_noise(sz, 0.016, seed + 1)
    height = np.clip(0.50 + (yarn_h - 0.50) * 0.34 + slub * 0.045 + macro * 0.035, 0.0, 1.0)

    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    crevice_ao = np.clip(0.92 + 0.14 * height, 0.86, 1.06)
    tonal = (0.045 * slub + 0.065 * macro)[:, :, None] * np.array([[[1.06, 0.99, 0.92]]], dtype=np.float32)
    albedo = np.clip(base * (1.0 + tonal) * crevice_ao[:, :, None], 0.010, 0.98)

    if crimson_stripe_edges:
        un = np.linspace(0.0, 1.0, sz, dtype=np.float32)[None, :]
        stripe = (
            np.exp(-((un - 0.09) / 0.028) ** 2)
            + np.exp(-((un - 0.91) / 0.028) ** 2)
        )
        stripe = np.clip(stripe, 0.0, 1.0)[:, :, None]
        crim = np.array([[[0.44, 0.028, 0.038]]], dtype=np.float32) * crevice_ao[:, :, None]
        albedo = albedo * (1.0 - 0.88 * stripe) + crim * (0.88 * stripe)

    if soot_weathering > 0.0:
        soot_m = np.clip((macro * 0.6 + slub * 0.4 + 0.25) * soot_weathering, 0.0, 0.72)[:, :, None]
        soot_col = np.array([[[0.055, 0.050, 0.048]]], dtype=np.float32)
        albedo = albedo * (1.0 - soot_m) + soot_col * soot_m

    rough = np.clip(rough_base - 0.05 * (height - 0.5) + 0.03 * macro, 0.78, 0.97)

    if bc_size != sz:
        im_bc = Image.fromarray((albedo * 255.0).astype(np.uint8), "RGB").resize((bc_size, bc_size), Image.Resampling.LANCZOS)
        bc_path = TMP_DIR / f"{tag}_bc.jpg"
        im_bc.save(bc_path, format="JPEG", quality=90, optimize=True)
    else:
        bc_path = save_jpg(albedo, TMP_DIR / f"{tag}_bc.jpg", quality=90)

    h_n = height
    if n_size != sz:
        h_n = np.asarray(
            Image.fromarray((height * 255.0).astype(np.uint8), "L").resize((n_size, n_size), Image.Resampling.LANCZOS),
            dtype=np.float32,
        ) / 255.0
    n_path = height_to_normal_png(h_n, strength=1.55, out_path=TMP_DIR / f"{tag}_n.png", quantize_6bit=True)
    r_path = save_gray_png(rough, TMP_DIR / f"{tag}_r.png", resize_to=256)
    return bc_path, n_path, r_path


def synth_droid_metal_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    patina_rgb: tuple[float, float, float],
    rough_clean: float = 0.34,
    rough_worn: float = 0.58,
    metal_base: float = 0.82,
    size: int = 512,
    seed: int = 2001,
    panel_grid: bool = True,
) -> tuple[Path, Path, Path, Path]:
    """Synthesize sleek brushed weathered metallic droid chassis PBR (Albedo JPG + Normal/Rough/Metal PNG)."""
    macro = _periodic_fft_noise(size, 0.022, seed)
    mid = _periodic_fft_noise(size, 0.075, seed + 1)
    fine = _periodic_fft_noise(size, 0.30, seed + 2)

    # Fine anisotropic brushed metal micro-streaks (sleek machined metal, ZERO bumpy stucco!)
    rng = np.random.default_rng(seed + 7)
    row_brush = rng.normal(0.0, 1.0, (size, 1)).astype(np.float32)
    brush_2d = np.repeat(row_brush, size, axis=1) * 0.65 + fine * 0.35
    brush = 0.4 * brush_2d + 0.3 * np.roll(brush_2d, 2, axis=1) + 0.3 * np.roll(brush_2d, -2, axis=1)

    patina = np.clip(0.36 + 0.25 * macro + 0.14 * mid, 0.0, 1.0)
    scuff = np.clip((fine - 0.90) * 2.8, 0.0, 1.0)

    seam_h = np.zeros((size, size), dtype=np.float32)
    if panel_grid:
        u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
        v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
        for pos in (0.25, 0.50, 0.75):
            seam_h -= 0.42 * np.exp(-((u - pos) / 0.0028) ** 2)
            seam_h -= 0.42 * np.exp(-((v - pos) / 0.0028) ** 2)
        for rx in (0.22, 0.28, 0.47, 0.53, 0.72, 0.78):
            for ry in (0.12, 0.37, 0.62, 0.87):
                d2 = (u - rx) ** 2 + (v - ry) ** 2
                seam_h += 0.28 * np.exp(-d2 / (0.0038 ** 2))

    # Clean machined heightfield: crisp recessed seams + subtle brushed micro-grain (no lumpy mid-noise!)
    height = np.clip(0.55 + 0.022 * brush + 0.015 * fine + 0.24 * seam_h, 0.0, 1.0)

    c_base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    c_pat = np.array(patina_rgb, dtype=np.float32)[None, None, :]
    albedo = c_base * (1.0 - patina[:, :, None] * 0.52) + c_pat * (patina[:, :, None] * 0.52)
    albedo = albedo * (1.0 + 0.12 * scuff[:, :, None] + 0.03 * brush[:, :, None])
    crevice_dark = np.clip(-seam_h * 1.4, 0.0, 0.62)[:, :, None]
    albedo = np.clip(albedo * (1.0 - crevice_dark), 0.02, 0.96)

    rough = np.clip(rough_clean + (rough_worn - rough_clean) * patina - 0.10 * scuff + 0.16 * np.clip(-seam_h, 0.0, 1.0), 0.20, 0.85)
    metal = np.clip(metal_base - 0.18 * patina + 0.08 * scuff - 0.30 * np.clip(-seam_h, 0.0, 1.0), 0.20, 0.96)

    bc_path = save_jpg(albedo, TMP_DIR / f"{tag}_bc.jpg", quality=92)
    n_path = height_to_normal_png(height, strength=1.45, out_path=TMP_DIR / f"{tag}_n.png", quantize_6bit=True)
    r_path = save_gray_png(rough, TMP_DIR / f"{tag}_r.png", resize_to=256)
    m_path = save_gray_png(metal, TMP_DIR / f"{tag}_m.png", resize_to=256)
    return bc_path, n_path, r_path, m_path


def synth_leather_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    rough_base: float = 0.58,
    size: int = 512,
    seed: int = 3001,
) -> tuple[Path, Path, Path]:
    pebble = _periodic_fft_noise(size, 0.14, seed)
    pebble_dome = 1.0 - np.clip(np.abs(pebble) * 0.65, 0.0, 1.0)
    crease = _periodic_fft_noise(size, 0.022, seed + 1)
    height = np.clip(0.50 + 0.26 * pebble_dome + 0.09 * crease, 0.0, 1.0)
    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    albedo = np.clip(base * (0.86 + 0.28 * height[:, :, None] + 0.06 * crease[:, :, None]), 0.012, 0.95)
    rough = np.clip(rough_base + 0.10 - 0.14 * pebble_dome - 0.04 * crease, 0.36, 0.84)
    bc_path = save_jpg(albedo, TMP_DIR / f"{tag}_bc.jpg", quality=90)
    n_path = height_to_normal_png(height, strength=3.2, out_path=TMP_DIR / f"{tag}_n.png", quantize_6bit=True)
    r_path = save_gray_png(rough, TMP_DIR / f"{tag}_r.png", resize_to=256)
    return bc_path, n_path, r_path


def synth_huyang_optics_pbr(tag: str = "huyang_optics", size: int = 512) -> tuple[Path, Path]:
    """Generate concentric glowing amber-yellow optical aperture BaseColor & Emissive maps."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    dx = (xx - 0.5) * 2.0
    dy = (yy - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    # Aperture diaphragm rings & glowing hot amber-gold lens core
    core = np.exp(-((r / 0.34) ** 2.4))
    inner_ring = np.exp(-(((r - 0.44) / 0.06) ** 2))
    outer_ring = np.exp(-(((r - 0.68) / 0.11) ** 2))
    aperture_blades = 0.85 + 0.15 * np.sin(ang * 8.0 + r * 4.0)
    bezel_mask = smoothstep_np(0.84, 0.95, r)

    glow = np.clip((1.05 * core + 0.72 * inner_ring + 0.48 * outer_ring) * aperture_blades * (1.0 - bezel_mask), 0.0, 1.0)
    em_r = np.clip(glow * 1.15, 0.0, 1.0)
    em_g = np.clip((glow ** 1.18) * 0.86 + 0.12 * core, 0.0, 1.0)
    em_b = np.clip((glow ** 2.2) * 0.24 + 0.10 * core, 0.0, 1.0)

    em = np.stack([em_r, em_g, em_b], axis=-1)
    # Dark optical glass housing around glowing iris
    bc = np.clip(em * 0.92 + np.array([[[0.06, 0.04, 0.02]]], dtype=np.float32) * (1.0 - glow[:, :, None]), 0.0, 1.0)
    bc_path = save_jpg(bc, TMP_DIR / f"{tag}_bc.jpg", quality=92)
    em_path = save_jpg(em, TMP_DIR / f"{tag}_em.jpg", quality=92)
    return bc_path, em_path


def synth_sith_eye_pbr(tag: str = "darth_jarjar_eye", size: int = 512) -> tuple[Path, Path]:
    """Generate fiercely glowing molten-yellow / blood-crimson Sith eye albedo & emissive maps.

    Mapped via planar/spherical front projection where (0.5, 0.5) is dead-center forward pupil!
    """
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    dx = (xx - 0.5) * 2.0
    dy = (yy - 0.5) * 2.0
    r = np.sqrt(dx * dx + dy * dy)
    ang = np.arctan2(dy, dx)

    n_rad = _periodic_fft_noise(size, 0.08, 991)
    # Radial iris fibers
    fibers = 0.5 + 0.5 * np.sin(ang * 34.0 + n_rad * 2.8) * np.cos(ang * 19.0 - r * 14.0)

    # Sharp predatory slightly-elliptical dark Sith pupil at center (r < 0.20)
    r_pupil = np.sqrt((dx * 1.18) ** 2 + (dy * 0.92) ** 2)
    pupil = smoothstep_np(0.20, 0.14, r_pupil)
    # Molten yellow-gold inner iris (0.18 .. 0.44)
    iris_inner = smoothstep_np(0.15, 0.24, r) * smoothstep_np(0.50, 0.34, r)
    # Fiery orange-crimson outer iris corona (0.36 .. 0.62)
    iris_outer = smoothstep_np(0.32, 0.46, r) * smoothstep_np(0.66, 0.56, r)
    # Dark blood-veined Sith sclera outside 0.62
    sclera = smoothstep_np(0.58, 0.68, r)

    c_yellow = np.array([[[1.00, 0.84, 0.12]]], dtype=np.float32)
    c_crimson = np.array([[[0.92, 0.12, 0.02]]], dtype=np.float32)
    c_sclera = np.array([[[0.36, 0.16, 0.09]]], dtype=np.float32)

    iris_col = (c_yellow * iris_inner[:, :, None] + c_crimson * iris_outer[:, :, None]) * (0.72 + 0.42 * fibers[:, :, None])
    em = np.clip(iris_col * (1.0 - pupil[:, :, None]), 0.0, 1.0)
    # Subtle red-vein glow bleeding slightly into sclera edge
    em += np.array([[[0.22, 0.03, 0.01]]], dtype=np.float32) * (sclera * smoothstep_np(0.88, 0.58, r))[:, :, None]

    bc = np.clip(
        (iris_col + c_sclera * sclera[:, :, None] * (0.85 + 0.15 * n_rad[:, :, None])) * (1.0 - pupil[:, :, None]),
        0.01,
        1.0,
    )
    bc_path = save_jpg(bc, TMP_DIR / f"{tag}_bc.jpg", quality=94)
    em_path = save_jpg(np.clip(em, 0.0, 1.0), TMP_DIR / f"{tag}_em.jpg", quality=94)
    return bc_path, em_path


def synth_field_gauze_pbr(tag: str = "mace_gauze", size: int = 512) -> tuple[Path, Path, Path]:
    """Synthesize clean woven off-white medical field-gauze linen with subtle cauterization soot near the tip."""
    u = np.arange(size, dtype=np.float32)[None, :] * (128.0 / float(size))
    v = np.arange(size, dtype=np.float32)[:, None] * (128.0 / float(size))
    weave = 0.5 * np.sin(u * math.tau) + 0.5 * np.sin(v * math.tau)
    macro = _periodic_fft_noise(size, 0.035, 4401)
    stain = _periodic_fft_noise(size, 0.06, 4402)
    height = np.clip(0.50 + 0.16 * weave + 0.06 * macro, 0.0, 1.0)

    # Clean warm off-white field gauze with localized scorch/cauterization stain ONLY near distal stump end
    vn = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    char_m = np.clip(smoothstep_np(0.74, 0.98, vn) * (0.42 + 0.40 * np.clip(stain + 0.35, 0.0, 1.0)), 0.0, 0.62)
    dust_m = np.clip(0.14 + 0.14 * macro, 0.0, 0.28)

    gauze = np.array([[[0.88, 0.83, 0.74]]], dtype=np.float32) * (0.93 + 0.10 * height[:, :, None])
    dust = np.array([[[0.58, 0.51, 0.43]]], dtype=np.float32)
    char = np.array([[[0.22, 0.14, 0.10]]], dtype=np.float32)

    albedo = gauze * (1.0 - dust_m[:, :, None]) + dust * dust_m[:, :, None]
    albedo = np.clip(albedo * (1.0 - char_m[:, :, None]) + char * char_m[:, :, None], 0.05, 0.96)
    rough = np.clip(0.90 - 0.04 * weave + 0.04 * char_m, 0.82, 0.97)

    bc_path = save_jpg(albedo, TMP_DIR / f"{tag}_bc.jpg", quality=92)
    n_path = height_to_normal_png(height, strength=2.0, out_path=TMP_DIR / f"{tag}_n.png", quantize_6bit=True)
    r_path = save_gray_png(rough, TMP_DIR / f"{tag}_r.png", resize_to=256)
    return bc_path, n_path, r_path


def synth_mace_hand_skin_pbr(tag: str = "mace_hand_skin", size: int = 512) -> tuple[Path, Path, Path]:
    """Rich dark-skinned Master Windu bare hands PBR (calibrated to head_human_male_c skin tone)."""
    pores = _periodic_fft_noise(size, 0.22, 5501)
    wrinkle = _periodic_fft_noise(size, 0.055, 5502)
    macro = _periodic_fft_noise(size, 0.018, 5503)
    height = np.clip(0.50 + 0.10 * pores + 0.10 * wrinkle + 0.04 * macro, 0.0, 1.0)
    base = np.array([[[0.26, 0.165, 0.112]]], dtype=np.float32)
    albedo = np.clip(base * (0.90 + 0.14 * height[:, :, None] + 0.06 * macro[:, :, None]), 0.03, 0.65)
    rough = np.clip(0.52 - 0.05 * wrinkle + 0.05 * pores, 0.40, 0.66)
    bc_path = save_jpg(albedo, TMP_DIR / f"{tag}_bc.jpg", quality=90)
    n_path = height_to_normal_png(height, strength=1.5, out_path=TMP_DIR / f"{tag}_n.png", quantize_6bit=True)
    r_path = save_gray_png(rough, TMP_DIR / f"{tag}_r.png", resize_to=256)
    return bc_path, n_path, r_path


def bake_3d_field_to_uv(
    mesh: bpy.types.Mesh,
    res: int,
    eval_fn,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fast vectorized NumPy barycentric UV baker evaluating 3D surface positions & normals.

    eval_fn(P_3d: (M,3), N_3d: (M,3)) -> (albedo_rgb (M,3), height (M,), rough (M,))
    Returns (albedo (res,res,3), height (res,res), rough (res,res)) with dilation bleeding across UV seams!
    """
    mesh.calc_loop_triangles()
    uv_lay = mesh.uv_layers.active
    if uv_lay is None:
        raise RuntimeError(f"Mesh {mesh.name} has no active UV layer for baking")

    verts = np.array([v.co[:] for v in mesh.vertices], dtype=np.float32)
    vnorms = np.array([v.normal[:] for v in mesh.vertices], dtype=np.float32)

    n_tris = len(mesh.loop_triangles)
    tri_vi = np.empty((n_tris, 3), dtype=np.int32)
    tri_uv = np.empty((n_tris, 3, 2), dtype=np.float32)
    uv_data = uv_lay.data
    for i, lt in enumerate(mesh.loop_triangles):
        tri_vi[i, 0] = lt.vertices[0]
        tri_vi[i, 1] = lt.vertices[1]
        tri_vi[i, 2] = lt.vertices[2]
        tri_uv[i, 0] = uv_data[lt.loops[0]].uv[:]
        tri_uv[i, 1] = uv_data[lt.loops[1]].uv[:]
        tri_uv[i, 2] = uv_data[lt.loops[2]].uv[:]

    pos_buf = np.zeros((res, res, 3), dtype=np.float32)
    nrm_buf = np.zeros((res, res, 3), dtype=np.float32)
    cov_buf = np.zeros((res, res), dtype=bool)

    # Rasterize triangles onto pixel centers in UV space (image row 0 = V=1, row res-1 = V=0)
    ux = tri_uv[:, :, 0] * (res - 1)
    vy = (1.0 - tri_uv[:, :, 1]) * (res - 1)
    x0 = np.clip(np.floor(ux.min(axis=1)).astype(np.int32), 0, res - 1)
    x1 = np.clip(np.ceil(ux.max(axis=1)).astype(np.int32), 0, res - 1)
    y0 = np.clip(np.floor(vy.min(axis=1)).astype(np.int32), 0, res - 1)
    y1 = np.clip(np.ceil(vy.max(axis=1)).astype(np.int32), 0, res - 1)

    for ti in range(n_tris):
        ax, ay = float(ux[ti, 0]), float(vy[ti, 0])
        bx, by = float(ux[ti, 1]), float(vy[ti, 1])
        cx, cy = float(ux[ti, 2]), float(vy[ti, 2])
        denom = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(denom) < 1e-8:
            continue
        inv_d = 1.0 / denom
        gx = np.arange(x0[ti], x1[ti] + 1, dtype=np.float32)[None, :]
        gy = np.arange(y0[ti], y1[ti] + 1, dtype=np.float32)[:, None]
        w0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) * inv_d
        w1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) * inv_d
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not np.any(inside):
            continue
        yy_i, xx_i = np.where(inside)
        py = y0[ti] + yy_i
        px = x0[ti] + xx_i
        b0 = w0[yy_i, xx_i][:, None]
        b1 = w1[yy_i, xx_i][:, None]
        b2 = w2[yy_i, xx_i][:, None]
        p0, p1, p2 = verts[tri_vi[ti, 0]], verts[tri_vi[ti, 1]], verts[tri_vi[ti, 2]]
        n0, n1, n2 = vnorms[tri_vi[ti, 0]], vnorms[tri_vi[ti, 1]], vnorms[tri_vi[ti, 2]]
        pos_buf[py, px] = b0 * p0 + b1 * p1 + b2 * p2
        nrm_buf[py, px] = b0 * n0 + b1 * n1 + b2 * n2
        cov_buf[py, px] = True

    albedo = np.zeros((res, res, 3), dtype=np.float32)
    height = np.full((res, res), 0.5, dtype=np.float32)
    rough = np.full((res, res), 0.5, dtype=np.float32)

    valid_y, valid_x = np.where(cov_buf)
    if len(valid_y) > 0:
        P_v = pos_buf[valid_y, valid_x]
        N_v = nrm_buf[valid_y, valid_x]
        N_v /= np.maximum(np.linalg.norm(N_v, axis=1, keepdims=True), 1e-6)
        a_v, h_v, r_v = eval_fn(P_v, N_v)
        albedo[valid_y, valid_x] = a_v
        height[valid_y, valid_x] = h_v
        rough[valid_y, valid_x] = r_v

        # Fast 8-pass morphological dilation so UV island borders have zero black seams!
        mask = cov_buf.copy()
        for _ in range(8):
            unfilled = ~mask
            if not np.any(unfilled):
                break
            acc_a = np.zeros_like(albedo)
            acc_h = np.zeros_like(height)
            acc_r = np.zeros_like(rough)
            cnt = np.zeros((res, res), dtype=np.float32)
            for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                sm = np.roll(np.roll(mask, dy, axis=0), dx, axis=1)
                add_m = unfilled & sm
                if np.any(add_m):
                    acc_a[add_m] += np.roll(np.roll(albedo, dy, axis=0), dx, axis=1)[add_m]
                    acc_h[add_m] += np.roll(np.roll(height, dy, axis=0), dx, axis=1)[add_m]
                    acc_r[add_m] += np.roll(np.roll(rough, dy, axis=0), dx, axis=1)[add_m]
                    cnt[add_m] += 1.0
            fill = cnt > 0.0
            albedo[fill] = acc_a[fill] / cnt[fill, None]
            height[fill] = acc_h[fill] / cnt[fill]
            rough[fill] = acc_r[fill] / cnt[fill]
            mask |= fill

    return albedo, height, rough


# ==============================================================================
# EXPORT & VERIFICATION UTILITIES
# ==============================================================================


def export_character_glb(out_path: Path, rig: bpy.types.Object, meshes: list[bpy.types.Object]) -> dict:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    objs = [rig] + meshes
    select_only(objs)

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_skins=True,
        export_def_bones=False,
        export_animations=False,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=True,
        export_attributes=True,
    )
    return verify_glb(out_path)


def verify_glb(glb_path: Path) -> dict:
    with open(RIG_SPEC_PATH, "r", encoding="utf-8") as f:
        spec = json.load(f)
    expected_bones = {b["name"] for b in spec["bones"]}

    raw_bytes = glb_path.read_bytes()
    magic, ver, total_len = struct.unpack_from("<III", raw_bytes, 0)
    if magic != 0x46546C67 or ver != 2:
        raise RuntimeError(f"Invalid GLB header in {glb_path}: magic={hex(magic)} ver={ver}")
    json_len, json_type = struct.unpack_from("<II", raw_bytes, 12)
    if json_type != 0x4E4F534A:
        raise RuntimeError(f"Invalid JSON chunk in {glb_path}")
    gltf = json.loads(raw_bytes[20 : 20 + json_len].decode("utf-8"))

    skins = gltf.get("skins", [])
    if not skins:
        raise RuntimeError(f"No skin found in {glb_path}")
    joint_names = [gltf["nodes"][j].get("name", "") for j in skins[0]["joints"]]
    missing = expected_bones - set(joint_names)
    if missing:
        raise RuntimeError(f"{glb_path.name} missing canonical bones: {sorted(missing)}")

    # Count tris & verts directly from glTF accessors
    verts = 0
    tris = 0
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "POSITION" in prim.get("attributes", {}):
                verts += gltf["accessors"][prim["attributes"]["POSITION"]]["count"]
            if "indices" in prim:
                tris += gltf["accessors"][prim["indices"]]["count"] // 3

    size_bytes = glb_path.stat().st_size
    size_mb = size_bytes / (1024.0 * 1024.0)
    if size_mb >= MAX_GLB_MB:
        raise RuntimeError(f"{glb_path.name} exceeded {MAX_GLB_MB:.1f} MB cap: {size_mb:.2f} MB")

    stats = {
        "file": str(glb_path),
        "name": glb_path.name,
        "size_mb": round(size_mb, 2),
        "size_bytes": size_bytes,
        "verts": verts,
        "tris": tris,
        "bones": len(joint_names),
        "images": len(gltf.get("images", [])),
    }
    print(
        f"[VERIFY OK] {glb_path.name:26s} | {size_mb:5.2f} MB (< {MAX_GLB_MB:.1f} MB) | "
        f"tris={tris:6d} | verts={verts:6d} | bones={len(joint_names)}/69 | imgs={stats['images']}"
    )
    return stats


# ==============================================================================
# CHARACTER 1: PROFESSOR HUYANG (ARCHITECT DROID, ~1.72 m)
# ==============================================================================


def _new_weighted_part(
    name: str,
    bm: bmesh.types.BMesh,
    mats: list[bpy.types.Material],
    rig: bpy.types.Object,
    weight_fn,
) -> bpy.types.Object:
    """Convert a BMesh into a smooth-shaded Blender object skinned via weight_fn(v.co) -> dict[bone, w]."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)
    set_smooth_shading(obj)

    vgs: dict[str, bpy.types.VertexGroup] = {}
    for v in obj.data.vertices:
        wdict = weight_fn(v.co)
        tot = sum(w for w in wdict.values() if w > 1e-4)
        if tot <= 1e-6:
            wdict = {"Hips": 1.0}
            tot = 1.0
        for bname, w in wdict.items():
            if w <= 1e-4:
                continue
            vg = vgs.get(bname)
            if vg is None:
                vg = obj.vertex_groups.new(name=bname)
                vgs[bname] = vg
            vg.add([v.index], w / tot, "REPLACE")

    bind_mesh_to_rig(obj, rig)
    return obj


def build_huyang() -> dict:
    """Build assets/characters/huyang.glb — Film-Reference Professor Huyang Architect Droid (~1.72 m)."""
    print("\n" + "=" * 72)
    print("[1/4] Building Professor Huyang (Architect Droid, ~1.72 m)...")
    print("=" * 72)
    reset_scene()
    rig = append_canonical_rig()

    # Materials (index map: 0=AgedBronze, 1=WeatheredSteel, 2=DarkGunmetal, 3=AmberOptics, 4=CyanLED, 5=ObsidianVisor)
    br_bc, br_n, br_r, br_m = synth_droid_metal_pbr(
        "huyang_bronze",
        base_rgb=(0.56, 0.44, 0.30),
        patina_rgb=(0.24, 0.21, 0.16),
        rough_clean=0.32,
        rough_worn=0.58,
        metal_base=0.82,
        size=512,
        seed=2101,
    )
    st_bc, st_n, st_r, st_m = synth_droid_metal_pbr(
        "huyang_steel",
        base_rgb=(0.64, 0.61, 0.56),
        patina_rgb=(0.30, 0.28, 0.25),
        rough_clean=0.34,
        rough_worn=0.56,
        metal_base=0.78,
        size=512,
        seed=2105,
    )
    gm_bc, gm_n, gm_r, gm_m = synth_droid_metal_pbr(
        "huyang_gunmetal",
        base_rgb=(0.20, 0.19, 0.18),
        patina_rgb=(0.10, 0.095, 0.095),
        rough_clean=0.36,
        rough_worn=0.55,
        metal_base=0.85,
        size=512,
        seed=2109,
        panel_grid=False,
    )
    opt_bc, opt_em = synth_huyang_optics_pbr("huyang_optics", size=512)

    mat_bronze = make_pbr_material("Huyang_AgedBronze", br_bc, br_n, br_r, br_m, normal_strength=0.38)
    mat_steel = make_pbr_material("Huyang_WeatheredSteel", st_bc, st_n, st_r, st_m, normal_strength=0.35)
    mat_gunmetal = make_pbr_material("Huyang_DarkGunmetal", gm_bc, gm_n, gm_r, gm_m, normal_strength=0.35)
    mat_optics = make_pbr_material(
        "Huyang_AmberOptics",
        base_color_path=opt_bc,
        emissive_path=opt_em,
        roughness_val=0.08,
        metallic_val=0.10,
        emissive_strength=4.5,
        coat_weight=0.9,
    )
    mat_cyan = make_pbr_material(
        "Huyang_CyanLED",
        base_color=(0.02, 0.76, 1.0, 1.0),
        emissive_color=(0.02, 0.80, 1.0, 1.0),
        roughness_val=0.14,
        metallic_val=0.05,
        emissive_strength=2.2,
    )
    mat_visor = make_pbr_material(
        "Huyang_ObsidianVisor",
        base_color=(0.035, 0.036, 0.042, 1.0),
        roughness_val=0.16,
        metallic_val=0.55,
        coat_weight=0.5,
    )
    mats = [mat_bronze, mat_steel, mat_gunmetal, mat_optics, mat_cyan, mat_visor]

    M_BRONZE, M_STEEL, M_GUN, M_OPT, M_CYAN, M_VISOR = 0, 1, 2, 3, 4, 5
    bones = rig.data.bones
    parts: list[bpy.types.Object] = []

    # ------------------------------------------------------------------
    # 1) SCULPTED ICONIC HUYANG HEAD (Domed-Trapezoid + Visor + Twin Amber Lenses + Chin Grille + Ear Pods)
    # ------------------------------------------------------------------
    bm_head = bmesh.new()
    hp = bones["Head"].head_local.copy()  # (-0.00043, 0.05095, 1.57852)
    X_V = Vector((1.0, 0.0, 0.0))
    Y_FWD = Vector((0.0, -1.0, 0.0))
    Z_UP = Vector((0.0, 0.0, 1.0))

    # Main tapered domed-trapezoid droid cranium (36-seg superellipse-trapezoid loft!)
    # Sculpted Ahsoka/Clone Wars profile: narrow beveled chin -> sleek cheeks -> tall domed crown!
    head_stations = [
        (hp + Vector((0.0, -0.012, 0.024)), X_V, Y_FWD, 0.034, 0.042, 3.0, -0.18),
        (hp + Vector((0.0, -0.016, 0.042)), X_V, Y_FWD, 0.048, 0.058, 3.2, -0.16),
        (hp + Vector((0.0, -0.010, 0.074)), X_V, Y_FWD, 0.062, 0.072, 3.0, -0.10),
        (hp + Vector((0.0, -0.004, 0.108)), X_V, Y_FWD, 0.076, 0.082, 2.8, -0.05),
        (hp + Vector((0.0, -0.005, 0.145)), X_V, Y_FWD, 0.082, 0.088, 3.0, 0.02),
        (hp + Vector((0.0, -0.004, 0.175)), X_V, Y_FWD, 0.078, 0.088, 3.0, 0.03),
        (hp + Vector((0.0, +0.004, 0.205)), X_V, Y_FWD, 0.068, 0.080, 2.8, 0.01),
        (hp + Vector((0.0, +0.010, 0.228)), X_V, Y_FWD, 0.050, 0.064, 2.6, 0.00),
        (hp + Vector((0.0, +0.014, 0.244)), X_V, Y_FWD, 0.028, 0.038, 2.4, 0.00),
    ]
    add_superellipse_loft(bm_head, head_stations, segs=36, mat_idx=M_STEEL, uv_scale=3.0)

    # Sculpted overhanging antique-bronze brow crown cap (sleek tapered dome, NO mushroom brim!)
    brow_stations = [
        (hp + Vector((0.0, -0.014, 0.145)), X_V, Y_FWD, 0.085, 0.094, 3.2, 0.05),
        (hp + Vector((0.0, -0.016, 0.162)), X_V, Y_FWD, 0.086, 0.098, 3.2, 0.05),
        (hp + Vector((0.0, -0.006, 0.192)), X_V, Y_FWD, 0.076, 0.090, 3.0, 0.02),
        (hp + Vector((0.0, +0.006, 0.222)), X_V, Y_FWD, 0.056, 0.070, 2.8, 0.00),
        (hp + Vector((0.0, +0.014, 0.247)), X_V, Y_FWD, 0.030, 0.040, 2.5, 0.00),
    ]
    add_superellipse_loft(bm_head, brow_stations, segs=36, mat_idx=M_BRONZE, uv_scale=3.0)

    # Dorsal cranial ridge spine running front-to-back along top of skull
    crest_pts = [
        hp + Vector((0.0, -0.094, 0.172)),
        hp + Vector((0.0, -0.070, 0.214)),
        hp + Vector((0.0, -0.010, 0.249)),
        hp + Vector((0.0, +0.052, 0.236)),
        hp + Vector((0.0, +0.088, 0.180)),
    ]
    for i in range(len(crest_pts) - 1):
        add_beveled_bar(bm_head, crest_pts[i], crest_pts[i + 1], 0.012, 0.011, 0.012, 0.011, segs=24, mat_idx=M_BRONZE)

    # Recessed Dark Obsidian Brow Visor Backing Cavity (front face between cheeks & overhanging brow!)
    add_curved_armor_shell(
        bm_head,
        center=hp + Vector((0.0, -0.086, 0.118)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.138,
        height=0.056,
        thick=0.014,
        curve_x=0.024,
        curve_z=0.006,
        nu=14,
        nv=8,
        mat_idx=M_VISOR,
        taper_top=1.06,
        taper_bot=0.88,
    )

    # Central Nasal Sensor Bridge Strut + tiny cyan status dot
    add_beveled_bar(
        bm_head,
        hp + Vector((0.0, -0.095, 0.086)),
        hp + Vector((0.0, -0.104, 0.152)),
        0.0085,
        0.0075,
        0.010,
        0.009,
        segs=24,
        mat_idx=M_BRONZE,
    )
    add_lathe_profile(
        bm_head,
        hp + Vector((0.0, -0.104, 0.140)),
        Y_FWD,
        [(0.0, 0.0038), (0.003, 0.0038), (0.005, 0.0022)],
        segs=24,
        mat_idx=M_CYAN,
    )

    # TWIN GLOWING AMBER-YELLOW CIRCULAR OPTICAL LENSES (Huyang's signature expressive eyes!)
    for sgn in (-1.0, 1.0):
        eye_pos = hp + Vector((sgn * 0.0365, -0.086, 0.121))
        eye_dir = Vector((sgn * 0.10, -0.99, -0.04)).normalized()
        # Stepped precision brass/bronze outer lens barrel housing (32-seg lathe)
        barrel_prof = [
            (-0.008, 0.0245),
            (0.000, 0.0245),
            (0.005, 0.0255),
            (0.009, 0.0238),
            (0.013, 0.0238),
            (0.016, 0.0218),
            (0.021, 0.0215),
            (0.023, 0.0185),
            (0.019, 0.0172),
        ]
        add_lathe_profile(bm_head, eye_pos, eye_dir, barrel_prof, segs=32, mat_idx=M_BRONZE)
        # Inner dark gunmetal focusing ring
        ring_prof = [
            (0.016, 0.0192),
            (0.0225, 0.0188),
            (0.0235, 0.0165),
        ]
        add_lathe_profile(bm_head, eye_pos, eye_dir, ring_prof, segs=32, mat_idx=M_GUN)
        # Glowing domed amber-yellow optical glass lens (radial UV so concentric aperture iris centers 100%!)
        lens_prof = [
            (0.018, 0.0168),
            (0.0215, 0.0156),
            (0.0242, 0.0115),
            (0.0258, 0.0055),
            (0.0263, 0.0010),
        ]
        add_lathe_profile(bm_head, eye_pos, eye_dir, lens_prof, segs=32, mat_idx=M_OPT, radial_uv=True)

    # Sculpted Angled Cheek Armor Flanges & Chin Vocoder Grille
    for sgn in (-1.0, 1.0):
        c_fwd = Vector((sgn * 0.48, -0.87, -0.06)).normalized()
        c_rt = Z_UP.cross(c_fwd).normalized()
        add_curved_armor_shell(
            bm_head,
            center=hp + Vector((sgn * 0.056, -0.056, 0.072)),
            right=c_rt,
            up=Z_UP,
            fwd=c_fwd,
            width=0.054,
            height=0.056,
            thick=0.008,
            curve_x=0.008,
            curve_z=0.004,
            nu=8,
            nv=6,
            mat_idx=M_BRONZE,
            taper_top=1.08,
            taper_bot=0.76,
        )

    # Chin Vocoder Recess + 7 Slatted Beveled Grille Louvers
    add_curved_armor_shell(
        bm_head,
        center=hp + Vector((0.0, -0.072, 0.055)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.054,
        height=0.044,
        thick=0.008,
        curve_x=0.009,
        curve_z=0.004,
        nu=8,
        nv=6,
        mat_idx=M_GUN,
        taper_top=1.12,
        taper_bot=0.72,
    )
    for gi in range(7):
        t = gi / 6.0
        gz = 0.038 + t * 0.034
        gw = 0.020 + 0.008 * math.sin(t * math.pi)
        add_beveled_bar(
            bm_head,
            hp + Vector((-gw, -0.078 - 0.004 * t, gz)),
            hp + Vector((gw, -0.078 - 0.004 * t, gz)),
            0.0022,
            0.0042,
            segs=16,
            mat_idx=M_STEEL,
        )
    # Beveled chin guard rim
    add_beveled_bar(
        bm_head,
        hp + Vector((-0.028, -0.068, 0.027)),
        hp + Vector((0.028, -0.068, 0.027)),
        0.0055,
        0.0070,
        segs=20,
        mat_idx=M_BRONZE,
    )

    # Twin Side Ear-Sensor Pods (32-seg multi-tiered rotary housings + glowing cyan sensor ring + antenna!)
    for sgn in (-1.0, 1.0):
        ear_o = hp + Vector((sgn * 0.076, +0.005, 0.118))
        ear_ax = Vector((sgn * 1.0, 0.0, 0.04)).normalized()
        ear_prof = [
            (0.000, 0.036),
            (0.010, 0.036),
            (0.014, 0.031),
            (0.021, 0.030),
            (0.024, 0.022),
            (0.031, 0.020),
            (0.034, 0.013),
        ]
        add_lathe_profile(bm_head, ear_o, ear_ax, ear_prof, segs=32, mat_idx=M_BRONZE)
        # Inner gunmetal acoustic turbine disc
        add_lathe_profile(bm_head, ear_o + ear_ax * 0.020, ear_ax, [(0.0, 0.025), (0.006, 0.023), (0.012, 0.015)], segs=32, mat_idx=M_GUN)
        # Glowing cyan ear telemetry ring
        add_lathe_profile(bm_head, ear_o + ear_ax * 0.028, ear_ax, [(0.0, 0.011), (0.004, 0.011), (0.007, 0.006)], segs=24, mat_idx=M_CYAN)
        # Left ear compact scholar comms antenna mast
        if sgn > 0:
            add_lathe_profile(
                bm_head,
                ear_o + ear_ax * 0.016 + Vector((0.0, 0.012, 0.024)),
                Vector((0.08, 0.18, 0.98)).normalized(),
                [(0.0, 0.0065), (0.012, 0.0055), (0.014, 0.0032), (0.082, 0.0022), (0.088, 0.0040), (0.092, 0.0015)],
                segs=24,
                mat_idx=M_STEEL,
            )

    # Rear Cranium Cooling Manifold Housing
    add_curved_armor_shell(
        bm_head,
        center=hp + Vector((0.0, +0.084, 0.118)),
        right=-X_V,
        up=Z_UP,
        fwd=-Y_FWD,
        width=0.088,
        height=0.072,
        thick=0.012,
        curve_x=0.014,
        curve_z=0.008,
        nu=10,
        nv=8,
        mat_idx=M_GUN,
    )

    parts.append(_new_weighted_part("Huyang_Head", bm_head, mats, rig, lambda p: {"Head": 1.0}))

    # ------------------------------------------------------------------
    # 2) MULTI-PISTON ARTICULATED NECK
    # ------------------------------------------------------------------
    bm_neck = bmesh.new()
    nk_h = bones["Neck"].head_local.copy()
    nk_t = hp + Vector((0.0, -0.005, 0.032))
    nk_vec = nk_t - nk_h
    nk_L = nk_vec.length
    nk_ax = nk_vec / max(nk_L, 1e-4)

    # Central corrugated 28-seg flexible bellows neck column
    bellows_prof = []
    n_ribs = 7
    for ri in range(n_ribs * 2 + 1):
        t = ri / float(n_ribs * 2)
        rad = 0.030 if (ri % 2 == 0) else 0.0235
        bellows_prof.append((t * nk_L, rad))
    add_lathe_profile(bm_neck, nk_h, nk_ax, bellows_prof, segs=28, mat_idx=M_GUN)

    # Beveled antique-bronze armored collar ring at neck base
    add_lathe_profile(
        bm_neck,
        nk_h + Vector((0.0, -0.006, -0.014)),
        Z_UP,
        [(0.0, 0.076), (0.010, 0.080), (0.022, 0.072), (0.028, 0.056), (0.032, 0.048)],
        segs=32,
        mat_idx=M_BRONZE,
    )
    # 4 Articulated Hydraulic Neck Pistons (2 front-lateral, 2 rear-lateral)
    for sgn in (-1.0, 1.0):
        add_hydraulic_piston(
            bm_neck,
            nk_h + Vector((sgn * 0.046, -0.032, -0.008)),
            nk_t + Vector((sgn * 0.032, -0.024, 0.002)),
            r_cyl=0.0075,
            r_rod=0.0040,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
            segs=24,
        )
        add_hydraulic_piston(
            bm_neck,
            nk_h + Vector((sgn * 0.042, +0.034, -0.006)),
            nk_t + Vector((sgn * 0.028, +0.026, 0.006)),
            r_cyl=0.0070,
            r_rod=0.0038,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
            segs=24,
        )

    def _w_neck(p: Vector) -> dict[str, float]:
        t_h = smoothstep(nk_h.z + 0.01, nk_t.z - 0.01, p.z)
        t_s = smoothstep(nk_h.z + 0.025, nk_h.z - 0.015, p.z)
        return {"Head": t_h * (1.0 - t_s), "Neck": (1.0 - t_h) * (1.0 - t_s), "Spine2": t_s}

    parts.append(_new_weighted_part("Huyang_Neck", bm_neck, mats, rig, _w_neck))

    # ------------------------------------------------------------------
    # 3) LAYERED TORSO CHASSIS, CHEST VENTS, CYAN DIAGNOSTIC LEDs & PELVIS
    # ------------------------------------------------------------------
    bm_torso = bmesh.new()
    sp2_h = bones["Spine2"].head_local.copy()
    sp2_t = bones["Spine2"].tail_local.copy()
    sp1_h = bones["Spine1"].head_local.copy()
    sp_h = bones["Spine"].head_local.copy()
    hips_h = bones["Hips"].head_local.copy()

    # Upper Ribcage / Chest Carapace (tapered beveled trapezoidal droid thorax!)
    chest_stations = [
        (Vector((0.0, 0.036, 1.245)), X_V, Y_FWD, 0.098, 0.074, 3.2, -0.08),
        (Vector((0.0, 0.044, 1.310)), X_V, Y_FWD, 0.128, 0.094, 3.3, -0.06),
        (Vector((0.0, 0.052, 1.390)), X_V, Y_FWD, 0.158, 0.106, 3.4, -0.04),
        (Vector((0.0, 0.058, 1.462)), X_V, Y_FWD, 0.168, 0.102, 3.4, 0.00),
        (Vector((0.0, 0.060, 1.505)), X_V, Y_FWD, 0.124, 0.082, 3.2, 0.04),
        (Vector((0.0, 0.062, 1.522)), X_V, Y_FWD, 0.078, 0.068, 2.6, 0.00),
    ]
    add_superellipse_loft(bm_torso, chest_stations, segs=36, mat_idx=M_BRONZE, uv_scale=2.2)

    # Sculpted Curved Weathered-Steel Pectoral Overlay Plate
    add_curved_armor_shell(
        bm_torso,
        center=Vector((0.0, -0.052, 1.398)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.245,
        height=0.178,
        thick=0.014,
        curve_x=0.032,
        curve_z=0.016,
        nu=14,
        nv=10,
        mat_idx=M_STEEL,
        taper_top=1.08,
        taper_bot=0.76,
    )

    # Central Recessed Chest Cooling Vent Bay + 6 Beveled Louver Slats
    add_curved_armor_shell(
        bm_torso,
        center=Vector((0.0, -0.064, 1.355)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.108,
        height=0.088,
        thick=0.010,
        curve_x=0.010,
        curve_z=0.005,
        nu=8,
        nv=6,
        mat_idx=M_GUN,
        taper_top=1.10,
        taper_bot=0.84,
    )
    for vi in range(6):
        tz = vi / 5.0
        vz = 1.320 + tz * 0.066
        vw = 0.040 + 0.008 * tz
        add_beveled_bar(
            bm_torso,
            Vector((-vw, -0.070 - 0.003 * tz, vz)),
            Vector((vw, -0.070 - 0.003 * tz, vz)),
            0.0028,
            0.0052,
            segs=16,
            mat_idx=M_BRONZE,
        )

    # Left-Chest Diagnostic Telemetry Console + Glowing Cyan LEDs!
    add_curved_armor_shell(
        bm_torso,
        center=Vector((0.076, -0.056, 1.438)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.052,
        height=0.034,
        thick=0.009,
        curve_x=0.006,
        curve_z=0.003,
        nu=6,
        nv=4,
        mat_idx=M_VISOR,
    )
    for li in range(3):
        lz = 1.428 + li * 0.009
        lw = 0.016 - li * 0.0025
        add_beveled_bar(
            bm_torso,
            Vector((0.060, -0.062, lz)),
            Vector((0.060 + lw * 2.0, -0.060, lz)),
            0.0022,
            0.0026,
            segs=16,
            mat_idx=M_CYAN,
        )
    # Right-Chest Bronze Inspector Plate + Twin Glowing Cyan Status Pips
    add_curved_armor_shell(
        bm_torso,
        center=Vector((-0.076, -0.056, 1.438)),
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.048,
        height=0.032,
        thick=0.009,
        curve_x=0.006,
        curve_z=0.003,
        nu=6,
        nv=4,
        mat_idx=M_BRONZE,
    )
    for pi in (-0.010, 0.010):
        add_lathe_profile(
            bm_torso,
            Vector((-0.076 + pi, -0.062, 1.438)),
            Y_FWD,
            [(0.0, 0.0040), (0.003, 0.0040), (0.005, 0.0022)],
            segs=20,
            mat_idx=M_CYAN,
        )

    # Slender Articulated Droid Waist / Mechanical Spine Column + Abdominal Pistons!
    spine_stations = [
        (Vector((0.0, 0.006, 1.045)), X_V, Y_FWD, 0.060, 0.054, 2.4, 0.0),
        (Vector((0.0, 0.018, 1.135)), X_V, Y_FWD, 0.052, 0.048, 2.4, 0.0),
        (Vector((0.0, 0.030, 1.245)), X_V, Y_FWD, 0.064, 0.056, 2.6, 0.0),
    ]
    add_superellipse_loft(bm_torso, spine_stations, segs=28, mat_idx=M_GUN, uv_scale=3.0)

    # 2 Floating Segmented Bronze Abdominal Guard Rings around the slender waist
    for wz, wrx, wry in ((1.148, 0.092, 0.072), (1.202, 0.098, 0.078)):
        add_superellipse_loft(
            bm_torso,
            [
                (Vector((0.0, 0.022, wz - 0.014)), X_V, Y_FWD, wrx * 0.94, wry * 0.94, 3.2, -0.04),
                (Vector((0.0, 0.022, wz)), X_V, Y_FWD, wrx, wry, 3.4, -0.04),
                (Vector((0.0, 0.022, wz + 0.014)), X_V, Y_FWD, wrx * 0.94, wry * 0.94, 3.2, -0.04),
            ],
            segs=32,
            mat_idx=M_BRONZE,
        )

    # 4 External Abdominal Hydraulic Actuators
    for sgn in (-1.0, 1.0):
        add_hydraulic_piston(
            bm_torso,
            Vector((sgn * 0.074, -0.046, 1.072)),
            Vector((sgn * 0.092, -0.034, 1.258)),
            r_cyl=0.0095,
            r_rod=0.0052,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )
        add_hydraulic_piston(
            bm_torso,
            Vector((sgn * 0.068, +0.066, 1.075)),
            Vector((sgn * 0.088, +0.082, 1.260)),
            r_cyl=0.0090,
            r_rod=0.0050,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )

    # Sculpted Beveled Droid Pelvis Housing + Hip Socket Gimbals + Tool Canisters
    pelvis_stations = [
        (Vector((0.0, 0.000, 0.908)), X_V, Y_FWD, 0.042, 0.056, 3.2, 0.0),
        (Vector((0.0, 0.000, 0.955)), X_V, Y_FWD, 0.094, 0.084, 3.4, -0.06),
        (Vector((0.0, 0.002, 1.032)), X_V, Y_FWD, 0.132, 0.094, 3.4, -0.06),
        (Vector((0.0, 0.006, 1.084)), X_V, Y_FWD, 0.118, 0.086, 3.2, -0.04),
    ]
    add_superellipse_loft(bm_torso, pelvis_stations, segs=32, mat_idx=M_BRONZE, uv_scale=2.5)
    # Waist Tool Canisters (Architect Droid precision lightsaber components!)
    for sgn in (-1.0, 1.0):
        for off_y in (-0.045, +0.025):
            add_lathe_profile(
                bm_torso,
                Vector((sgn * 0.136, off_y, 1.018)),
                Z_UP,
                [(0.0, 0.011), (0.008, 0.014), (0.048, 0.014), (0.056, 0.011), (0.060, 0.006)],
                segs=24,
                mat_idx=M_STEEL,
            )

    def _w_torso(p: Vector) -> dict[str, float]:
        z = p.z
        if z <= 1.075:
            t = smoothstep(1.03, 1.075, z)
            return {"Hips": 1.0 - t * 0.25, "Spine": t * 0.25}
        if z <= 1.185:
            t = smoothstep(1.075, 1.185, z)
            return {"Hips": (1.0 - t) * 0.75, "Spine": 0.25 + 0.55 * t, "Spine1": 0.20 * t}
        if z <= 1.315:
            t = smoothstep(1.185, 1.315, z)
            return {"Spine": (1.0 - t) * 0.65, "Spine1": 0.35 + 0.35 * (1.0 - t), "Spine2": 0.65 * t}
        return {"Spine2": 0.90, "Spine1": 0.10}

    parts.append(_new_weighted_part("Huyang_Torso", bm_torso, mats, rig, _w_torso))

    # ------------------------------------------------------------------
    # 4) WORKSHOP BACKPACK + TWO FOLDED ARTICULATED SECONDARY WORKSHOP ARMS!
    # ------------------------------------------------------------------
    bm_pack = bmesh.new()
    # Layered Rounded-Beveled Dorsal Workshop Backpack Housing
    pack_stations = [
        (Vector((0.0, 0.165, 1.185)), X_V, Y_FWD, 0.095, 0.042, 3.6, 0.0),
        (Vector((0.0, 0.195, 1.240)), X_V, Y_FWD, 0.122, 0.068, 3.6, 0.0),
        (Vector((0.0, 0.208, 1.375)), X_V, Y_FWD, 0.128, 0.072, 3.6, 0.0),
        (Vector((0.0, 0.198, 1.475)), X_V, Y_FWD, 0.108, 0.062, 3.4, 0.0),
        (Vector((0.0, 0.172, 1.505)), X_V, Y_FWD, 0.076, 0.040, 3.2, 0.0),
    ]
    add_superellipse_loft(bm_pack, pack_stations, segs=32, mat_idx=M_BRONZE, uv_scale=2.5)

    # Twin Vertical Weathered-Steel Power Cells + Radiator Grill + Cyan Status Strip on Backpack
    for sgn in (-1.0, 1.0):
        add_lathe_profile(
            bm_pack,
            Vector((sgn * 0.068, 0.248, 1.225)),
            Z_UP,
            [(0.0, 0.018), (0.015, 0.025), (0.185, 0.025), (0.205, 0.019), (0.225, 0.012)],
            segs=28,
            mat_idx=M_STEEL,
        )
    # Central dark radiator grill + cyan telemetry strip
    add_beveled_bar(bm_pack, Vector((0.0, 0.262, 1.260)), Vector((0.0, 0.262, 1.415)), 0.032, 0.016, segs=24, mat_idx=M_GUN)
    add_beveled_bar(bm_pack, Vector((-0.026, 0.278, 1.438)), Vector((0.026, 0.278, 1.438)), 0.0045, 0.0045, segs=20, mat_idx=M_CYAN)

    # TWO FOLDED ARTICULATED SECONDARY PRECISION WORKSHOP ARMS (Huyang's iconic signature!)
    for sgn in (-1.0, 1.0):
        p_mount = Vector((sgn * 0.118, 0.212, 1.438))
        p_elbow = Vector((sgn * 0.186, 0.278, 1.258))
        p_wrist = Vector((sgn * 0.146, 0.285, 1.448))
        p_tip = Vector((sgn * 0.132, 0.272, 1.506))

        # Rotary Dorsal Turret Shoulder Drum (28-seg lathe)
        add_lathe_profile(
            bm_pack,
            p_mount - Vector((sgn * 0.015, 0.0, 0.0)),
            Vector((sgn, 0.25, 0.0)).normalized(),
            [(0.0, 0.028), (0.014, 0.028), (0.024, 0.022), (0.032, 0.016)],
            segs=28,
            mat_idx=M_GUN,
        )
        # Upper Articulated Boom (parallel twin precision struts + bronze armor guard + hydraulic actuator)
        add_beveled_bar(bm_pack, p_mount, p_elbow, 0.016, 0.014, 0.013, 0.012, segs=24, mat_idx=M_BRONZE)
        add_hydraulic_piston(
            bm_pack,
            p_mount + Vector((0.0, 0.022, -0.016)),
            p_elbow + Vector((0.0, 0.018, 0.020)),
            r_cyl=0.0068,
            r_rod=0.0036,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )
        # Rotary Geared Elbow Disc
        add_lathe_profile(
            bm_pack,
            p_elbow - Vector((sgn * 0.016, 0.0, 0.0)),
            Vector((sgn, 0.0, 0.0)),
            [(0.0, 0.014), (0.006, 0.024), (0.026, 0.024), (0.032, 0.014)],
            segs=28,
            mat_idx=M_STEEL,
        )
        # Folded Precision Forearm Boom sweeping back UP to shoulder-top height (super readable silhouette!)
        add_beveled_bar(bm_pack, p_elbow, p_wrist, 0.013, 0.012, 0.010, 0.010, segs=24, mat_idx=M_STEEL)
        # Stepped Precision Wrist Chuck Collar
        w_dir = (p_tip - p_wrist).normalized()
        add_lathe_profile(
            bm_pack,
            p_wrist,
            w_dir,
            [(0.0, 0.014), (0.012, 0.016), (0.022, 0.013), (0.030, 0.010)],
            segs=24,
            mat_idx=M_BRONZE,
        )
        # 3-Prong Articulated Craftsman Micro-Claws + Glowing Cyan Calibration Emitter!
        wx, wy, _ = orthonormal_basis_from_axis(w_dir)
        for ci in range(3):
            ca = ci * (math.tau / 3.0) + 0.4
            rad_d = wx * math.cos(ca) + wy * math.sin(ca)
            c0 = p_wrist + w_dir * 0.026 + rad_d * 0.009
            c1 = p_wrist + w_dir * 0.050 + rad_d * 0.017
            c2 = p_wrist + w_dir * 0.072 + rad_d * 0.006
            add_beveled_bar(bm_pack, c0, c1, 0.0032, 0.0028, 0.0026, 0.0024, segs=16, mat_idx=M_GUN)
            add_beveled_bar(bm_pack, c1, c2, 0.0026, 0.0022, 0.0014, 0.0012, segs=16, mat_idx=M_STEEL)
        add_lathe_profile(bm_pack, p_wrist + w_dir * 0.028, w_dir, [(0.0, 0.0045), (0.009, 0.0032)], segs=16, mat_idx=M_CYAN)

    parts.append(_new_weighted_part("Huyang_Backpack_Arms", bm_pack, mats, rig, lambda p: {"Spine2": 0.88, "Spine1": 0.12}))

    # ------------------------------------------------------------------
    # 5) MECHANICAL SHOULDERS, ARMS, ELBOWS & ARTICULATED DROID HANDS
    # ------------------------------------------------------------------
    for side in ("Left", "Right"):
        sgn = 1.0 if side == "Left" else -1.0
        bm_arm = bmesh.new()

        sh_h = bones[f"{side}Shoulder"].head_local.copy()
        arm_h = bones[f"{side}Arm"].head_local.copy()
        arm_t = bones[f"{side}Arm"].tail_local.copy()
        fa_h = bones[f"{side}ForeArm"].head_local.copy()
        fa_t = bones[f"{side}ForeArm"].tail_local.copy()
        hd_h = bones[f"{side}Hand"].head_local.copy()
        hd_t = bones[f"{side}Hand"].tail_local.copy()

        arm_ax = (arm_t - arm_h).normalized()
        fa_ax = (fa_t - fa_h).normalized()
        hd_ax = (hd_t - hd_h).normalized()

        # Clavicle Actuator Strut
        add_beveled_bar(bm_arm, sh_h, arm_h, 0.022, 0.024, 0.026, 0.026, segs=24, mat_idx=M_GUN)

        # Shoulder Ball-Gimbal & Layered Curved Antique-Bronze Pauldron Shell
        add_lathe_profile(
            bm_arm,
            arm_h - arm_ax * 0.028,
            arm_ax,
            [(0.0, 0.026), (0.014, 0.038), (0.032, 0.040), (0.048, 0.034), (0.058, 0.022)],
            segs=28,
            mat_idx=M_GUN,
        )
        p_up = Vector((sgn * 0.45, 0.0, 0.89)).normalized()
        p_fwd = p_up.cross(Vector((0.0, -1.0, 0.0))).normalized()
        add_curved_armor_shell(
            bm_arm,
            center=arm_h + Vector((sgn * 0.018, 0.0, 0.038)),
            right=Vector((0.0, -1.0, 0.0)),
            up=arm_ax,
            fwd=p_up,
            width=0.118,
            height=0.105,
            thick=0.010,
            curve_x=0.026,
            curve_z=0.016,
            nu=12,
            nv=8,
            mat_idx=M_BRONZE,
            taper_top=0.88,
            taper_bot=1.06,
        )

        # Slender Tapered Upper-Arm Armor Housing + Exposed External Bicep Hydraulic Piston
        add_beveled_bar(bm_arm, arm_h + arm_ax * 0.025, arm_t - arm_ax * 0.025, 0.033, 0.030, 0.026, 0.024, segs=28, mat_idx=M_BRONZE)
        add_beveled_bar(bm_arm, arm_h + arm_ax * 0.06, arm_t - arm_ax * 0.06, 0.037, 0.026, 0.030, 0.022, segs=24, mat_idx=M_STEEL)
        add_hydraulic_piston(
            bm_arm,
            arm_h + arm_ax * 0.04 + Vector((0.0, -0.034, 0.0)),
            arm_t - arm_ax * 0.03 + Vector((0.0, -0.028, 0.0)),
            r_cyl=0.0075,
            r_rod=0.0042,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )

        # Geared Disc Elbow Joint (28-seg lathe perpendicular to arm bend!)
        elbow_pin = Vector((0.0, -1.0, 0.0))
        add_lathe_profile(
            bm_arm,
            fa_h - elbow_pin * 0.030,
            elbow_pin,
            [(0.0, 0.014), (0.006, 0.028), (0.014, 0.032), (0.046, 0.032), (0.054, 0.028), (0.060, 0.014)],
            segs=28,
            mat_idx=M_GUN,
        )
        add_lathe_profile(
            bm_arm,
            fa_h - elbow_pin * 0.033,
            elbow_pin,
            [(0.0, 0.016), (0.006, 0.018), (0.060, 0.018), (0.066, 0.016)],
            segs=24,
            mat_idx=M_BRONZE,
        )

        # Sculpted Tapered Forearm Casing + Wrist Servo Ring
        add_beveled_bar(bm_arm, fa_h + fa_ax * 0.022, fa_t - fa_ax * 0.016, 0.029, 0.027, 0.022, 0.020, segs=28, mat_idx=M_STEEL)
        add_beveled_bar(bm_arm, fa_h + fa_ax * 0.055, fa_t - fa_ax * 0.060, 0.033, 0.024, 0.027, 0.021, segs=24, mat_idx=M_BRONZE)
        add_lathe_profile(
            bm_arm,
            fa_t - fa_ax * 0.024,
            fa_ax,
            [(0.0, 0.023), (0.010, 0.025), (0.018, 0.020), (0.026, 0.017)],
            segs=28,
            mat_idx=M_GUN,
        )

        # Sculpted Mechanical Palm & Individual Articulated Droid Fingers aligned to EVERY finger bone!
        add_beveled_bar(bm_arm, hd_h, hd_t, 0.024, 0.014, 0.032, 0.013, segs=24, mat_idx=M_BRONZE)
        finger_bones_meta = []
        for f_name, r_base in (("Thumb", 0.0082), ("Index", 0.0068), ("Middle", 0.0070), ("Ring", 0.0066), ("Pinky", 0.0058)):
            for seg_i in (1, 2, 3):
                bn = f"{side}Hand{f_name}{seg_i}"
                b = bones[bn]
                r0 = r_base * (1.0 - 0.14 * (seg_i - 1))
                r1 = r_base * (1.0 - 0.14 * seg_i)
                add_beveled_bar(bm_arm, b.head_local, b.tail_local, r0, r0 * 0.92, r1, r1 * 0.92, segs=16, mat_idx=M_STEEL if seg_i % 2 else M_GUN)
                finger_bones_meta.append((bn, b.head_local.copy(), b.tail_local.copy()))

        # Precise Bone-Segment Weighting for Arm + Articulated Fingers
        arm_segs = [
            (f"{side}Shoulder", sh_h, arm_h),
            (f"{side}Arm", arm_h, arm_t),
            (f"{side}ForeArm", fa_h, fa_t),
            (f"{side}Hand", hd_h, hd_t),
        ] + finger_bones_meta

        def _make_arm_weight(asegs, s_name):
            def _w(p: Vector) -> dict[str, float]:
                best = []
                for bname, a, b in asegs:
                    d, t = point_to_segment_dist(p, a, b)
                    # Slightly favor hand/fingers when very close
                    bias = 0.004 if "Hand" in bname and bname != f"{s_name}Hand" else 0.0
                    best.append((d - bias, bname))
                best.sort(key=lambda kv: kv[0])
                d0, b0 = best[0]
                if len(best) > 1 and (best[1][0] - d0) < 0.014:
                    d1, b1 = best[1]
                    t_blend = smoothstep(0.0, 0.014, d1 - d0)
                    return {b0: 0.5 + 0.5 * t_blend, b1: 0.5 - 0.5 * t_blend}
                return {b0: 1.0}
            return _w

        parts.append(_new_weighted_part(f"Huyang_Arm_{side}", bm_arm, mats, rig, _make_arm_weight(arm_segs, side)))

    # ------------------------------------------------------------------
    # 6) VINTAGE SCUFFED DROID LEGS, KNEECAPS, SHOCK PISTONS & GROUNDED FEET
    # ------------------------------------------------------------------
    for side in ("Left", "Right"):
        sgn = 1.0 if side == "Left" else -1.0
        bm_leg = bmesh.new()

        ul_h = bones[f"{side}UpLeg"].head_local.copy()
        ul_t = bones[f"{side}UpLeg"].tail_local.copy()
        lg_h = bones[f"{side}Leg"].head_local.copy()
        lg_t = bones[f"{side}Leg"].tail_local.copy()
        ft_h = bones[f"{side}Foot"].head_local.copy()
        ft_t = bones[f"{side}Foot"].tail_local.copy()
        tb_h = bones[f"{side}ToeBase"].head_local.copy()
        tb_t = bones[f"{side}ToeBase"].tail_local.copy()

        ul_ax = (ul_t - ul_h).normalized()
        lg_ax = (lg_t - lg_h).normalized()

        # Hip Ball-Joint
        add_lathe_profile(
            bm_leg,
            ul_h - Vector((sgn * 0.024, 0.0, 0.0)),
            Vector((sgn, 0.0, 0.0)),
            [(0.0, 0.024), (0.012, 0.038), (0.034, 0.040), (0.048, 0.028)],
            segs=28,
            mat_idx=M_GUN,
        )

        # Tapered Vintage Thigh Armor Housing + Rear Hydraulic Piston
        add_beveled_bar(bm_leg, ul_h + ul_ax * 0.02, ul_t - ul_ax * 0.025, 0.056, 0.062, 0.042, 0.046, segs=32, mat_idx=M_BRONZE)
        add_beveled_bar(bm_leg, ul_h + ul_ax * 0.08, ul_t - ul_ax * 0.08, 0.060, 0.046, 0.046, 0.036, segs=28, mat_idx=M_STEEL)
        add_hydraulic_piston(
            bm_leg,
            ul_h + ul_ax * 0.05 + Vector((0.0, +0.058, 0.0)),
            ul_t - ul_ax * 0.04 + Vector((0.0, +0.046, 0.0)),
            r_cyl=0.010,
            r_rod=0.0055,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )

        # Hinged Mechanical Knee Drum + Curved Beveled Kneecap Shield
        add_lathe_profile(
            bm_leg,
            lg_h - Vector((0.046, 0.0, 0.0)),
            X_V,
            [(0.0, 0.020), (0.008, 0.038), (0.018, 0.044), (0.074, 0.044), (0.084, 0.038), (0.092, 0.020)],
            segs=32,
            mat_idx=M_GUN,
        )
        add_curved_armor_shell(
            bm_leg,
            center=lg_h + Vector((0.0, -0.050, 0.008)),
            right=X_V,
            up=Z_UP,
            fwd=Y_FWD,
            width=0.078,
            height=0.092,
            thick=0.012,
            curve_x=0.018,
            curve_z=0.012,
            nu=10,
            nv=8,
            mat_idx=M_BRONZE,
            taper_top=0.88,
            taper_bot=0.72,
        )

        # Sleek Curved Vintage Shin Greave + Calf Shock Piston + Ankle Yoke
        add_beveled_bar(bm_leg, lg_h + lg_ax * 0.03, lg_t - lg_ax * 0.02, 0.044, 0.050, 0.032, 0.036, segs=32, mat_idx=M_STEEL)
        add_curved_armor_shell(
            bm_leg,
            center=lg_h.lerp(lg_t, 0.48) + Vector((0.0, -0.040, 0.0)),
            right=X_V,
            up=-lg_ax,
            fwd=Y_FWD,
            width=0.072,
            height=0.310,
            thick=0.011,
            curve_x=0.018,
            curve_z=0.008,
            nu=10,
            nv=10,
            mat_idx=M_BRONZE,
            taper_top=1.08,
            taper_bot=0.72,
        )
        add_hydraulic_piston(
            bm_leg,
            lg_h + lg_ax * 0.04 + Vector((0.0, +0.050, 0.0)),
            lg_t - lg_ax * 0.03 + Vector((0.0, +0.038, 0.0)),
            r_cyl=0.0095,
            r_rod=0.0052,
            mat_cyl=M_GUN,
            mat_rod=M_STEEL,
        )
        add_lathe_profile(
            bm_leg,
            ft_h - Vector((0.036, 0.0, 0.0)),
            X_V,
            [(0.0, 0.016), (0.008, 0.028), (0.064, 0.028), (0.072, 0.016)],
            segs=28,
            mat_idx=M_GUN,
        )

        # Grounded Articulated Droid Foot (flush at Z = 0.000!)
        # Instep wedge + Heel spur + Twin split articulated front toe pads!
        heel_p = Vector((ft_h.x, ft_h.y + 0.048, 0.024))
        mid_p = Vector((ft_t.x, ft_t.y + 0.035, 0.032))
        add_beveled_bar(bm_leg, heel_p, mid_p, 0.038, 0.024, 0.046, 0.028, ref_fwd=Z_UP, segs=24, mat_idx=M_BRONZE)
        add_beveled_bar(bm_leg, ft_h, mid_p, 0.032, 0.032, 0.042, 0.028, segs=24, mat_idx=M_GUN)
        # Split articulated toe pads sitting flat at Z = 0.000..0.036
        for t_sgn in (-1.0, 1.0):
            toe0 = Vector((tb_h.x + t_sgn * 0.022, tb_h.y + 0.015, 0.018))
            toe1 = Vector((tb_t.x + t_sgn * 0.020, tb_t.y - 0.028, 0.014))
            add_beveled_bar(bm_leg, toe0, toe1, 0.019, 0.018, 0.016, 0.014, ref_fwd=Z_UP, segs=20, mat_idx=M_STEEL)

        # Clamp lowest sole verts cleanly to Z >= 0.000
        for v in bm_leg.verts:
            if v.co.z < 0.0:
                v.co.z = 0.0

        leg_segs = [
            (f"{side}UpLeg", ul_h, ul_t),
            (f"{side}Leg", lg_h, lg_t),
            (f"{side}Foot", ft_h, ft_t),
            (f"{side}ToeBase", tb_h, tb_t),
        ]

        def _make_leg_weight(lsegs):
            def _w(p: Vector) -> dict[str, float]:
                ds = sorted(((point_to_segment_dist(p, a, b)[0], bn) for bn, a, b in lsegs), key=lambda kv: kv[0])
                d0, b0 = ds[0]
                if len(ds) > 1 and (ds[1][0] - d0) < 0.028:
                    t = smoothstep(0.0, 0.028, ds[1][0] - d0)
                    return {b0: 0.5 + 0.5 * t, ds[1][1]: 0.5 - 0.5 * t}
                return {b0: 1.0}
            return _w

        parts.append(_new_weighted_part(f"Huyang_Leg_{side}", bm_leg, mats, rig, _make_leg_weight(leg_segs)))

    # Scale Order66Rig uniformly so Huyang stands ~1.72 m tall while preserving 100% canonical bone space!
    huyang_scale = 1.72 / 1.82
    rig.scale = Vector((huyang_scale, huyang_scale, huyang_scale))
    bpy.context.view_layer.update()

    return export_character_glb(OUT_CHAR_DIR / "huyang.glb", rig, parts)


# ==============================================================================
# SHARED JEDI BODY LOADER & MATERIAL RE-AUTHORING HELPER (MACE & DARTH JAR JAR)
# ==============================================================================


def _import_clean_jedi_male_base() -> tuple[bpy.types.Object, dict[str, bpy.types.Object]]:
    """Import jedi_body_male.glb, strip stray Icosphere, return (Order66Rig, meshes_by_name)."""
    bpy.ops.import_scene.gltf(filepath=str(JEDI_BODY_MALE_GLB))
    bpy.context.view_layer.update()

    rig = None
    meshes: dict[str, bpy.types.Object] = {}
    for obj in list(bpy.data.objects):
        if obj.type == "ARMATURE":
            rig = obj
            rig.name = "Order66Rig"
            rig.data.name = "Order66RigData"
            rig.animation_data_clear()
            for pb in rig.pose.bones:
                pb.matrix_basis.identity()
        elif obj.type == "MESH":
            if obj.name.startswith("Icosphere") and len(obj.data.materials) == 0:
                bpy.data.objects.remove(obj, do_unlink=True)
                continue
            meshes[obj.name] = obj

    if rig is None:
        raise RuntimeError(f"Order66Rig not found in {JEDI_BODY_MALE_GLB}")
    bpy.context.view_layer.update()
    return rig, meshes


def _replace_material_on_meshes(meshes: list[bpy.types.Object], old_mat_name: str, new_mat: bpy.types.Material) -> None:
    for obj in meshes:
        for i, m in enumerate(obj.data.materials):
            if m is not None and m.name == old_mat_name:
                obj.data.materials[i] = new_mat


def _build_mace_belt_pouches(rig: bpy.types.Object, mat_leather: bpy.types.Material, mat_bronze: bpy.types.Material) -> bpy.types.Object:
    """Sculpt film-accurate Episode III Master Windu bronze-clasped utility belt pouches & food capsules."""
    bm = bmesh.new()
    X_V = Vector((1.0, 0.0, 0.0))
    Z_UP = Vector((0.0, 0.0, 1.0))

    # 4 Beveled Contoured Leather Utility Pouches with Antique-Bronze Clasps around waist (Z ~ 1.195)
    # Front-lateral pouches at +-30 deg sit prominently visible beside the bronze belt buckle!
    pouch_angles_deg = (-30.0, 30.0, -135.0, 135.0)
    for deg in pouch_angles_deg:
        rad = math.radians(deg)
        out_d = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
        tan_d = Vector((math.cos(rad), math.sin(rad), 0.0)).normalized()
        rx = 0.156
        ry = 0.128
        cx = math.sin(rad) * rx
        cy = 0.004 - math.cos(rad) * ry
        p_center = Vector((cx, cy, 1.186)) + out_d * 0.015

        # Main beveled leather pouch body
        add_beveled_bar(
            bm,
            p_center - Z_UP * 0.034,
            p_center + Z_UP * 0.034,
            0.025,
            0.015,
            0.024,
            0.015,
            ref_fwd=out_d,
            power=3.6,
            segs=24,
            mat_idx=0,
        )
        # Overhanging sculpted pouch flap
        add_curved_armor_shell(
            bm,
            center=p_center + out_d * 0.014 + Z_UP * 0.015,
            right=tan_d,
            up=Z_UP,
            fwd=out_d,
            width=0.050,
            height=0.036,
            thick=0.006,
            curve_x=0.006,
            curve_z=0.004,
            nu=8,
            nv=6,
            mat_idx=0,
        )
        # Antique-bronze clasp stud & strap bar
        add_lathe_profile(
            bm,
            p_center + out_d * 0.016 + Z_UP * 0.001,
            out_d,
            [(0.0, 0.0078), (0.005, 0.0078), (0.0075, 0.0055)],
            segs=24,
            mat_idx=1,
        )

    # 8 Lathe-Turned Metallic Antique-Bronze Jedi Food/Energy Capsules (front-visible flanking pouches + hip racks!)
    for sgn in (-1.0, 1.0):
        for deg_abs in (14.5, 48.0, 58.0, 68.0):
            deg = sgn * deg_abs
            rad = math.radians(deg)
            out_d = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
            cx = math.sin(rad) * 0.158
            cy = 0.004 - math.cos(rad) * 0.130
            c_bot = Vector((cx, cy, 1.168)) + out_d * 0.013
            add_lathe_profile(
                bm,
                c_bot,
                Z_UP,
                [
                    (0.000, 0.0042),
                    (0.005, 0.0078),
                    (0.022, 0.0078),
                    (0.026, 0.0064),
                    (0.032, 0.0064),
                    (0.036, 0.0080),
                    (0.054, 0.0080),
                    (0.060, 0.0045),
                ],
                segs=24,
                mat_idx=1,
            )

    # Left-Hip Metallic Lightsaber Belt Clip D-Ring Mount
    clip_o = Vector((0.162, -0.022, 1.186))
    add_beveled_bar(bm, clip_o - Z_UP * 0.018, clip_o + Z_UP * 0.018, 0.012, 0.008, ref_fwd=X_V, segs=20, mat_idx=1)

    return _new_weighted_part(
        "Mace_Belt_Pouches",
        bm,
        [mat_leather, mat_bronze],
        rig,
        lambda p: {"Hips": 0.45, "Spine": 0.55},
    )


def _import_and_skin_mace_head(rig: bpy.types.Object, battle_scarred: bool = False) -> list[bpy.types.Object]:
    """Import sculpted Master Mace Windu head, optimize/weather PBR maps, and skin cleanly to Order66Rig."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(MACE_HEAD_GLB))
    bpy.context.view_layer.update()
    new_objs = [o for o in bpy.data.objects if o not in before]

    head_meshes: list[bpy.types.Object] = []
    for o in new_objs:
        if o.type == "MESH":
            mw = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = mw
            select_only(o)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
            # Translate head-pivot-origin mesh to canonical HEAD_PIVOT_WORLD
            for v in o.data.vertices:
                v.co += HEAD_PIVOT_WORLD
            o.data.update()
            head_meshes.append(o)
        else:
            bpy.data.objects.remove(o, do_unlink=True)

    # Extract embedded head textures, optimize to compact JPEG/PNG, and optionally apply Naboo battle-soot weathering!
    src_bc_img = None
    src_n_img = None
    src_r_img = None
    for o in head_meshes:
        for m in o.data.materials:
            if m and m.use_nodes:
                for nd in m.node_tree.nodes:
                    if nd.type == "TEX_IMAGE" and nd.image is not None:
                        nm = nd.image.name.lower()
                        if "_bc" in nm or "base" in nm or "diffuse" in nm:
                            src_bc_img = nd.image
                        elif "_n" in nm or "norm" in nm:
                            src_n_img = nd.image
                        elif "_r" in nm or "rough" in nm:
                            src_r_img = nd.image

    tag = "mace_head_scarred" if battle_scarred else "mace_head_intact"
    bc_path = TMP_DIR / f"{tag}_bc.jpg"
    n_path = TMP_DIR / f"{tag}_n.png"
    r_path = TMP_DIR / f"{tag}_r.png"

    if src_bc_img is not None:
        w, h = src_bc_img.size[0], src_bc_img.size[1]
        arr = np.array(src_bc_img.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3]
        arr = np.flipud(arr)  # Blender bottom-up -> PIL top-down
        # Deepen warm rich Mace Windu skin contrast slightly
        arr = np.clip(arr * np.array([[[1.02, 0.99, 0.96]]], dtype=np.float32), 0.0, 1.0)
        if battle_scarred:
            # Subtle Naboo reunion battle weathering: ash/soot smudge & Force-lightning scorch on right brow & cheek!
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            u_g = xx / float(w)
            v_g = 1.0 - yy / float(h)
            noise_s = _periodic_fft_noise(min(w, 512), 0.07, 6611)
            if w != noise_s.shape[1]:
                noise_s = np.asarray(
                    Image.fromarray(((np.clip(noise_s, -3, 3) + 3) * (255 / 6)).astype(np.uint8), "L").resize((w, h), Image.Resampling.BILINEAR),
                    dtype=np.float32,
                ) * (6.0 / 255.0) - 3.0
            # Right brow/temple & right cheekbone regions in Mace UV space (u ~ 0.32..0.44, v ~ 0.42..0.60)
            brow_scorch = np.exp(-(((u_g - 0.37) / 0.075) ** 2 + ((v_g - 0.56) / 0.055) ** 2))
            cheek_soot = np.exp(-(((u_g - 0.36) / 0.068) ** 2 + ((v_g - 0.44) / 0.062) ** 2))
            soot_m = np.clip((brow_scorch * 0.72 + cheek_soot * 0.58) * (0.65 + 0.35 * np.clip(noise_s + 0.5, 0.0, 1.0)), 0.0, 0.72)
            ash_col = np.array([[[0.075, 0.065, 0.060]]], dtype=np.float32)
            arr = arr * (1.0 - soot_m[:, :, None]) + ash_col * soot_m[:, :, None]
            # Subtle healed reddish-charred lightning graze line along right brow
            graze = np.exp(-(((u_g - 0.385) / 0.012) ** 2 + ((v_g - 0.565) / 0.042) ** 2))
            arr = arr * (1.0 - 0.45 * graze[:, :, None]) + np.array([[[0.22, 0.08, 0.06]]], dtype=np.float32) * (0.45 * graze[:, :, None])
        save_jpg(arr, bc_path, quality=92)
    else:
        bc_path = None

    if src_n_img is not None:
        w, h = src_n_img.size[0], src_n_img.size[1]
        arr_n = np.flipud(np.array(src_n_img.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3])
        im_n = Image.fromarray((np.clip(arr_n, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
        if max(w, h) > 512:
            im_n = im_n.resize((512, 512), Image.Resampling.LANCZOS)
        im_n.save(n_path, format="PNG", optimize=True, compress_level=9)
    else:
        n_path = None

    if src_r_img is not None:
        w, h = src_r_img.size[0], src_r_img.size[1]
        arr_r = np.flipud(np.array(src_r_img.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, 0])
        if battle_scarred:
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            u_g = xx / float(w)
            v_g = 1.0 - yy / float(h)
            dust_r = np.exp(-(((u_g - 0.37) / 0.085) ** 2 + ((v_g - 0.51) / 0.11) ** 2))
            arr_r = np.clip(arr_r + 0.28 * dust_r, 0.08, 0.85)
        save_gray_png(arr_r, r_path, resize_to=256)
    else:
        r_path = None

    mat_head = make_pbr_material(
        name="Mace_Head_Skin",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=0.45,
        normal_strength=0.72,
        subsurface_weight=0.06,
    )

    # Skin head & neck smoothly to Order66Rig (Head -> Neck -> Spine2)
    for o in head_meshes:
        o.data.materials.clear()
        o.data.materials.append(mat_head)
        set_smooth_shading(o)
        o.vertex_groups.clear()
        vg_h = o.vertex_groups.new(name="Head")
        vg_n = o.vertex_groups.new(name="Neck")
        vg_s2 = o.vertex_groups.new(name="Spine2")
        for v in o.data.vertices:
            z = v.co.z
            if z >= 1.548:
                vg_h.add([v.index], 1.0, "REPLACE")
            elif z >= 1.500:
                t = smoothstep(1.500, 1.548, z)
                vg_h.add([v.index], t, "REPLACE")
                vg_n.add([v.index], 1.0 - t, "REPLACE")
            else:
                t = smoothstep(1.455, 1.500, z)
                vg_n.add([v.index], t, "REPLACE")
                vg_s2.add([v.index], 1.0 - t, "REPLACE")
        bind_mesh_to_rig(o, rig)

    return head_meshes


def _sever_and_bandage_mace_right_arm(
    rig: bpy.types.Object,
    meshes: dict[str, bpy.types.Object],
    mat_hand_skin: bpy.types.Material,
    mat_gauze: bpy.types.Material,
    mat_charred_cloth: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Sever Mace Windu's right forearm & hand below the elbow; sculpt cauterized stump + wrapped field gauze + frayed singed sleeves."""
    bones = rig.data.bones
    elbow = bones["RightForeArm"].head_local.copy()
    wrist = bones["RightForeArm"].tail_local.copy()
    arm_sh = bones["RightArm"].head_local.copy()
    fa_vec = wrist - elbow
    fa_len = fa_vec.length
    fa_ax = fa_vec / max(fa_len, 1e-5)
    bx, by, _ = orthonormal_basis_from_axis(fa_ax, Vector((0.0, 0.0, 1.0)))

    # 1) Remove entire RIGHT hand (x < 0) from Jedi_Gloves (Mace_Hands); keep LEFT hand 100% intact!
    hands_obj = meshes.get("Jedi_Gloves")
    if hands_obj is not None:
        bm = bmesh.new()
        bm.from_mesh(hands_obj.data)
        del_v = [v for v in bm.verts if v.co.x < 0.0]
        if del_v:
            bmesh.ops.delete(bm, geom=del_v, context="VERTS")
        bm.to_mesh(hands_obj.data)
        bm.free()
        hands_obj.data.update()

    # 2) Sever & fray RIGHT tunic sleeve on "Outer tunic covered" cleanly at ~6.2 cm below elbow
    tunic_obj = meshes.get("Outer tunic covered")
    if tunic_obj is not None:
        bm = bmesh.new()
        bm.from_mesh(tunic_obj.data)
        del_v = []
        for v in bm.verts:
            if v.co.x < -0.26 and v.co.z > 0.85:
                rel = v.co - elbow
                s = rel.dot(fa_ax)
                ang = math.atan2(rel.dot(by), rel.dot(bx))
                s_cut = 0.062 + 0.008 * math.sin(5.0 * ang) + 0.005 * math.cos(3.0 * ang + 0.8)
                if s > s_cut:
                    del_v.append(v)
                elif s > 0.025:
                    proj = elbow + fa_ax * s
                    rvec = v.co - proj
                    rlen = rvec.length
                    if rlen > 0.048:
                        t_c = smoothstep(0.025, s_cut, s)
                        new_r = rlen * (1.0 - 0.35 * t_c) + 0.047 * (0.35 * t_c)
                        v.co = proj + (rvec / rlen) * new_r
        if del_v:
            bmesh.ops.delete(bm, geom=del_v, context="VERTS")
        bm.to_mesh(tunic_obj.data)
        bm.free()
        tunic_obj.data.update()

    # 3) Sever & cleanly shorten RIGHT outer robe bell sleeve ("Outer rove") back to just past elbow
    #    using exact radial distance to RightForeArm/RightArm so ZERO ragged vertical slit ever forms on the lower skirt!
    rove_obj = meshes.get("Outer rove")
    if rove_obj is not None:
        vg_r_indices = {
            vg.index for vg in rove_obj.vertex_groups
            if vg.name in ("RightArm", "RightForeArm", "RightHand")
        }
        vg_rf_indices = {
            vg.index for vg in rove_obj.vertex_groups
            if vg.name in ("RightForeArm", "RightHand")
        }
        sleeve_verts = set()
        for v in rove_obj.data.vertices:
            rw = sum(g.weight for g in v.groups if g.group in vg_r_indices)
            rfw = sum(g.weight for g in v.groups if g.group in vg_rf_indices)
            if (rw > 0.22 and v.co.x < -0.28 and v.co.z > 0.72) or (rfw > 0.08 and v.co.x < -0.28 and v.co.z > 0.72):
                sleeve_verts.add(v.index)

        bm = bmesh.new()
        bm.from_mesh(rove_obj.data)
        bm.verts.ensure_lookup_table()
        del_v = []
        for idx in sleeve_verts:
            v = bm.verts[idx]
            rel = v.co - elbow
            s = rel.dot(fa_ax)
            ang = math.atan2(rel.dot(by), rel.dot(bx))
            s_cut = 0.058 + 0.009 * math.sin(4.0 * ang + 0.4) + 0.005 * math.cos(7.0 * ang)
            # Also trim any loose hanging bell-sleeve corner below the right elbow (x < -0.34, z > 0.74, s > -0.02 and far below arm axis)
            proj_c = elbow + fa_ax * max(-0.08, s)
            r_arm = (v.co - proj_c).length
            if s > s_cut or (v.co.x < -0.33 and v.co.z > 0.74 and s > -0.03 and r_arm > 0.145):
                del_v.append(v)
            elif s > -0.035:
                proj = elbow + fa_ax * max(0.0, s)
                rvec = v.co - proj
                rlen = rvec.length
                if rlen > 0.072:
                    t_cinch = smoothstep(-0.035, s_cut, s)
                    new_r = rlen * (1.0 - 0.78 * t_cinch) + 0.068 * (0.78 * t_cinch)
                    v.co = proj + (rvec / rlen) * new_r
        if del_v:
            bmesh.ops.delete(bm, geom=del_v, context="VERTS")
        # Remove any tiny disconnected cloth slivers left behind by the cut
        bm.verts.ensure_lookup_table()
        vis = set()
        slivers = []
        for v in bm.verts:
            if v in vis:
                continue
            st = [v]
            vis.add(v)
            comp = []
            while st:
                cur = st.pop()
                comp.append(cur)
                for e in cur.link_edges:
                    oth = e.other_vert(cur)
                    if oth not in vis:
                        vis.add(oth)
                        st.append(oth)
            if len(comp) < 40:
                slivers.extend(comp)
        if slivers:
            bmesh.ops.delete(bm, geom=slivers, context="VERTS")
        bm.to_mesh(rove_obj.data)
        bm.free()
        rove_obj.data.update()

    # 4) Sculpt CLEAN, REALISTIC, HIGH-DETAIL Bandaged & Cauterized Right Forearm Stump + Singed Torn Sleeve Cuff!
    bm_stump = bmesh.new()

    # 4a. Anatomical Forearm Core inside sleeve + rounded distal stump core (s = -0.025 .. 0.140)
    stump_prof = [
        (-0.025, 0.043),
        (0.020, 0.042),
        (0.065, 0.040),
        (0.105, 0.038),
        (0.125, 0.034),
        (0.136, 0.026),
        (0.142, 0.014),
        (0.145, 0.003),
    ]
    add_lathe_profile(bm_stump, elbow, fa_ax, stump_prof, segs=32, mat_idx=0)

    # 4b. Continuous Smooth Wrapped Field-Gauze Bandage Cylinder + 6 Crisp Shallow Overlapping Diagonal Wraps (NO spiky gaps!)
    wrap_base_prof = [
        (0.035, 0.0445),
        (0.058, 0.0458),
        (0.082, 0.0446),
        (0.106, 0.0435),
        (0.126, 0.0418),
        (0.139, 0.0365),
        (0.148, 0.0260),
        (0.153, 0.0135),
        (0.155, 0.0020),
    ]
    add_lathe_profile(bm_stump, elbow, fa_ax, wrap_base_prof, segs=36, mat_idx=1, uv_scale=4.2)

    # 6 Subtle Layered Angled Cloth Bandage Overlap Ridges (authentic medical spiral wrap silhouette!)
    for bi in range(6):
        s_mid = 0.046 + bi * 0.0168
        tilt = 0.14 if (bi % 2 == 0) else -0.12
        r_b = 0.0462 - 0.0007 * bi + (0.0012 if bi % 2 else 0.0)
        band_ax = (fa_ax + bx * tilt * 0.28 + by * (tilt * 0.20)).normalized()
        band_prof = [
            (-0.0095, r_b - 0.0010),
            (-0.0065, r_b + 0.0014),
            (0.0000, r_b + 0.0018),
            (+0.0065, r_b + 0.0014),
            (+0.0095, r_b - 0.0010),
        ]
        add_lathe_profile(bm_stump, elbow + fa_ax * s_mid, band_ax, band_prof, segs=32, cap_start=False, cap_end=False, mat_idx=1, uv_scale=4.5)

    # Subtle cauterized char/burn center patch peeking gently at very tip of stump cap
    add_lathe_profile(
        bm_stump,
        elbow + fa_ax * 0.148,
        fa_ax,
        [(0.0, 0.022), (0.004, 0.015), (0.0072, 0.006), (0.0080, 0.001)],
        segs=24,
        mat_idx=2,
    )

    # 4c. Singed Charred Torn Robe Sleeve Cuff Collar framing the severed sleeve opening cleanly at s = 0.032..0.068!
    cuff_o = elbow + fa_ax * 0.042
    cuff_rings = []
    n_cseg = 32
    for ring_i, (s_off, r_off) in enumerate(((-0.022, 0.062), (0.000, 0.066), (0.020, 0.068), (0.032, 0.058))):
        ring = []
        for s in range(n_cseg):
            ang = math.tau * s / n_cseg
            jag = (0.010 * math.sin(5.0 * ang) + 0.006 * math.cos(3.0 * ang + 0.6)) if ring_i >= 2 else 0.0
            rad_jag = r_off + (0.006 * math.sin(4.0 * ang) if ring_i >= 2 else 0.0)
            p = cuff_o + fa_ax * (s_off + jag) + (bx * math.cos(ang) + by * math.sin(ang)) * rad_jag
            ring.append(bm_stump.verts.new(p))
        cuff_rings.append(ring)
    uv_lay = bm_stump.loops.layers.uv.verify()
    for ri in range(len(cuff_rings) - 1):
        for s in range(n_cseg):
            sn = (s + 1) % n_cseg
            f = bm_stump.faces.new((cuff_rings[ri][s], cuff_rings[ri][sn], cuff_rings[ri + 1][sn], cuff_rings[ri + 1][s]))
            f.material_index = 2
            for lp, uv in zip(f.loops, ((s / n_cseg, ri / 3.0), ((s + 1) / n_cseg, ri / 3.0), ((s + 1) / n_cseg, (ri + 1) / 3.0), (s / n_cseg, (ri + 1) / 3.0))):
                lp[uv_lay].uv = uv

    def _w_stump(p: Vector) -> dict[str, float]:
        s = (p - elbow).dot(fa_ax)
        t_el = smoothstep(-0.02, 0.035, s)
        return {"RightForeArm": t_el, "RightArm": 1.0 - t_el}

    stump_obj = _new_weighted_part(
        "Mace_Severed_Forearm_Bandage",
        bm_stump,
        [mat_hand_skin, mat_gauze, mat_charred_cloth],
        rig,
        _w_stump,
    )
    return [stump_obj]


def build_mace_windu(one_arm: bool = False) -> dict:
    """Build Master Mace Windu (intact OR one-armed battle-scarred Naboo reunion, ~1.92 m)."""
    label = "Mace Windu (One-Armed, Battle-Scarred)" if one_arm else "Mace Windu (Intact)"
    out_name = "mace_windu_one_arm.glb" if one_arm else "mace_windu.glb"
    print("\n" + "=" * 72)
    print(f"[{'3' if one_arm else '2'}/4] Building {label} (~1.92 m)...")
    print("=" * 72)
    reset_scene()

    rig, meshes = _import_clean_jedi_male_base()
    mesh_list = list(meshes.values())
    soot = 0.34 if one_arm else 0.0
    pfx = "mace_1arm" if one_arm else "mace"

    # Re-author ALL Episode III Master Mace Windu PBR materials cleanly (fine Episode III wool twill, < 4.8 MB!)
    it_bc, it_n, it_r = synth_woven_wool_pbr(f"{pfx}_inner_tunic", (0.86, 0.79, 0.68), weave_cycles=220, rough_base=0.86, bc_size=512, n_size=512, seed=3101, soot_weathering=soot * 0.45)
    ot_bc, ot_n, ot_r = synth_woven_wool_pbr(f"{pfx}_outer_tunic", (0.82, 0.75, 0.64), weave_cycles=220, rough_base=0.86, bc_size=512, n_size=512, seed=3102, soot_weathering=soot * 0.55)
    tb_bc, tb_n, tb_r = synth_woven_wool_pbr(f"{pfx}_tabard", (0.18, 0.115, 0.074), weave_cycles=240, rough_base=0.88, bc_size=512, n_size=512, seed=3103, soot_weathering=soot * 0.70)
    or_bc, or_n, or_r = synth_woven_wool_pbr(f"{pfx}_outer_robe", (0.105, 0.068, 0.048), weave_cycles=256, rough_base=0.90, bc_size=1024, n_size=512, seed=3104, soot_weathering=soot * 0.85)
    tr_bc, tr_n, tr_r = synth_woven_wool_pbr(f"{pfx}_trousers", (0.40, 0.33, 0.26), weave_cycles=220, rough_base=0.86, bc_size=512, n_size=512, seed=3105)
    lt_bc, lt_n, lt_r = synth_leather_pbr(f"{pfx}_leather", (0.14, 0.092, 0.062), rough_base=0.55, size=512, seed=3106)
    bt_bc, bt_n, bt_r = synth_leather_pbr(f"{pfx}_boots", (0.095, 0.064, 0.044), rough_base=0.52, size=512, seed=3107)
    bz_bc, bz_n, bz_r, bz_m = synth_droid_metal_pbr(f"{pfx}_bronze", (0.72, 0.53, 0.25), (0.36, 0.25, 0.12), rough_clean=0.26, rough_worn=0.44, metal_base=0.90, size=256, seed=3108, panel_grid=False)
    hs_bc, hs_n, hs_r = synth_mace_hand_skin_pbr(f"{pfx}_hand_skin", size=512)

    # IMPORTANT: Keep canonical Jedi material names (`Jedi_Outer_Robe_Wool`, `Jedi_Outer_tunic`, `Jedi_Tabard`)
    # so Godot's RobeClothModifier automatically detects and simulates every cloth layer!
    # Share woven-twill Normal/Roughness across fabrics & pebble-leather Normal/Roughness across belt/boots so GLB stays < 4.8 MB!
    mat_inner = make_pbr_material("Jedi_Inner_tunic", it_bc, or_n, or_r, normal_strength=0.38)
    mat_outer_tunic = make_pbr_material("Jedi_Outer_tunic", ot_bc, or_n, or_r, normal_strength=0.42)
    mat_tabard = make_pbr_material("Jedi_Tabard", tb_bc, or_n, or_r, normal_strength=0.48)
    mat_outer_robe = make_pbr_material("Jedi_Outer_Robe_Wool", or_bc, or_n, or_r, normal_strength=0.48, double_sided=True)
    mat_trousers = make_pbr_material("Jedi_Trousers", tr_bc, or_n, or_r, normal_strength=0.40)
    mat_liner = make_pbr_material("Jedi_Collar_Liner", base_color=(0.12, 0.085, 0.065, 1.0), roughness_val=0.90)
    mat_belt = make_pbr_material("Jedi_Belt", lt_bc, lt_n, lt_r, normal_strength=0.68)
    mat_obelt = make_pbr_material("Jedi_Outer_belt", lt_bc, lt_n, lt_r, normal_strength=0.68)
    mat_clasp = make_pbr_material("Jedi_Belt_clasp", bz_bc, bz_n, bz_r, bz_m, normal_strength=0.38)
    mat_supp = make_pbr_material("Jedi_Belt_supports", bz_bc, bz_n, bz_r, bz_m, normal_strength=0.38)
    mat_boot = make_pbr_material("Jedi_Boot", bt_bc, lt_n, lt_r, normal_strength=0.68)
    mat_sole = make_pbr_material("Jedi_Sole", base_color=(0.055, 0.048, 0.044, 1.0), roughness_val=0.86)
    mat_hand_skin = make_pbr_material("Mace_Skin_Hands", hs_bc, hs_n, hs_r, normal_strength=0.45, subsurface_weight=0.06)

    # Raise & widen Jedi_Neck_Liner + upper Inner tunic collar slightly so Mace's neck opening has ZERO dark side gaps!
    liner_obj = meshes.get("Jedi_Neck_Liner")
    if liner_obj is not None:
        for v in liner_obj.data.vertices:
            v.co.x *= 1.16
            v.co.y -= 0.008
            if v.co.z > 1.42:
                v.co.z += 0.072
        liner_obj.data.update()
    in_tunic = meshes.get("Inner tunic")
    if in_tunic is not None:
        for v in in_tunic.data.vertices:
            if v.co.z > 1.44:
                v.co.x *= 1.10
                v.co.z += 0.012
        in_tunic.data.update()

    mat_map = {
        "Jedi_Inner_tunic": mat_inner,
        "Jedi_Outer_tunic": mat_outer_tunic,
        "Jedi_Tabard": mat_tabard,
        "Jedi_Outer_Robe_Wool": mat_outer_robe,
        "Jedi_Trousers": mat_trousers,
        "Jedi_Collar_Liner": mat_liner,
        "Jedi_Belt": mat_belt,
        "Jedi_Outer_belt": mat_obelt,
        "Jedi_Belt_clasp": mat_clasp,
        "Jedi_Belt_supports": mat_supp,
        "Jedi_Boot": mat_boot,
        "Jedi_Sole": mat_sole,
        "Jedi_Leather_Glove": mat_hand_skin,
    }
    for old_n, new_m in mat_map.items():
        _replace_material_on_meshes(mesh_list, old_n, new_m)

    # Purge unused imported images & materials so old 2048px PNGs aren't accidentally kept in memory
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    # Add Sculpted Episode III Bronze Utility Belt Pouches & Food Capsules
    pouch_obj = _build_mace_belt_pouches(rig, mat_belt, mat_clasp)
    mesh_list.append(pouch_obj)

    # Import & Skin Sculpted Bald Dark-Skinned Mace Windu Head
    head_objs = _import_and_skin_mace_head(rig, battle_scarred=one_arm)
    mesh_list.extend(head_objs)

    # If one-armed Naboo reunion variant: sever right forearm/hand & sculpt bandaged cauterized stump + singed cuff!
    if one_arm:
        gz_bc, gz_n, gz_r = synth_field_gauze_pbr("mace_1arm_gauze", size=512)
        ch_bc, ch_n, ch_r = synth_woven_wool_pbr("mace_1arm_charred", (0.055, 0.042, 0.036), weave_cycles=80, rough_base=0.94, bc_size=256, n_size=256, seed=3199, soot_weathering=0.75)
        mat_gauze = make_pbr_material("Mace_Field_Gauze", gz_bc, gz_n, gz_r, normal_strength=0.95)
        mat_charred = make_pbr_material("Mace_Singed_Cuff", ch_bc, ch_n, ch_r, normal_strength=0.85, double_sided=True)
        stump_objs = _sever_and_bandage_mace_right_arm(rig, meshes, mat_hand_skin, mat_gauze, mat_charred)
        mesh_list.extend(stump_objs)

    # Scale Order66Rig uniformly so Master Mace Windu stands a tall, commanding ~1.92 m!
    mace_scale = 1.92 / 1.82
    rig.scale = Vector((mace_scale, mace_scale, mace_scale))
    bpy.context.view_layer.update()

    return export_character_glb(OUT_CHAR_DIR / out_name, rig, mesh_list)


# ==============================================================================
# CHARACTER 4: DARTH JAR JAR (GUNGAN SITH LORD BOSS, ~1.96 m)
# ==============================================================================


def _sculpt_gungan_sith_head(rig: bpy.types.Object) -> list[bpy.types.Object]:
    """100% original volumetric-fused & anatomically sculpted Gungan Sith Lord head, eye-stalks, bill, sneer, & sweeping haillu ears!"""
    # Build parts in Head-pivot local space (0,0,0) = HEAD_PIVOT_WORLD, then shift + skin cleanly to Order66Rig!
    fuse_objs: list[bpy.types.Object] = []

    def _bm_to_temp_obj(name: str, bm: bmesh.types.BMesh) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        return o

    # 1) Narrow elongated amphibian Gungan cranium core + brow + throat
    bm_cr = bmesh.new()
    bmesh.ops.create_icosphere(bm_cr, subdivisions=4, radius=1.0)
    for v in bm_cr.verts:
        nx, ny, nz = v.co.x, v.co.y, v.co.z
        rx = 0.064 * (1.0 - 0.14 * max(0.0, nz))
        ry_f = 0.088
        ry_b = 0.095
        rz_t = 0.095
        rz_b = 0.086
        x = nx * rx
        y = 0.008 + (ny * ry_b if ny >= 0 else ny * ry_f)
        z = 0.105 + (nz * rz_t if nz >= 0 else nz * rz_b)
        # Taper crown gracefully toward dorsal occiput
        if z > 0.145:
            t_u = smoothstep(0.145, 0.200, z)
            x *= 1.0 - 0.24 * t_u
            y += 0.015 * t_u
        v.co = Vector((x, y, z))
    fuse_objs.append(_bm_to_temp_obj("_G_Cranium", bm_cr))

    # 2) Strong muscular amphibian neck column blending down into Sith collar (Z = -0.125 .. +0.065)
    bm_nk = bmesh.new()
    add_closed_organic_loft(
        bm_nk,
        ctrl_pts=[
            Vector((0.0, 0.022, -0.122)),
            Vector((0.0, 0.018, -0.055)),
            Vector((0.0, 0.006, 0.010)),
            Vector((0.0, -0.004, 0.068)),
        ],
        ctrl_rx=[0.056, 0.050, 0.048, 0.054],
        ctrl_ry=[0.058, 0.054, 0.055, 0.062],
        init_side=Vector((1.0, 0.0, 0.0)),
        segs=24,
        samples_per_seg=5,
    )
    fuse_objs.append(_bm_to_temp_obj("_G_Neck", bm_nk))

    # 3) Iconic Elongated Gungan Bill / Amphibian Snout (sweeping forward to Y = -0.175!)
    bm_bill = bmesh.new()
    # Upper bill/muzzle loft (broadened flattened spatulate Gungan bill tip!)
    add_closed_organic_loft(
        bm_bill,
        ctrl_pts=[
            Vector((0.0, -0.042, 0.105)),
            Vector((0.0, -0.088, 0.094)),
            Vector((0.0, -0.136, 0.082)),
            Vector((0.0, -0.168, 0.072)),
        ],
        ctrl_rx=[0.054, 0.049, 0.052, 0.048],
        ctrl_ry=[0.042, 0.030, 0.022, 0.017],
        init_side=Vector((1.0, 0.0, 0.0)),
        segs=28,
        samples_per_seg=6,
    )
    # Lower mandible / sinister jaw & throat pouch
    add_closed_organic_loft(
        bm_bill,
        ctrl_pts=[
            Vector((0.0, -0.022, 0.044)),
            Vector((0.0, -0.075, 0.042)),
            Vector((0.0, -0.125, 0.042)),
            Vector((0.0, -0.152, 0.046)),
        ],
        ctrl_rx=[0.048, 0.043, 0.038, 0.032],
        ctrl_ry=[0.032, 0.024, 0.017, 0.013],
        init_side=Vector((1.0, 0.0, 0.0)),
        segs=24,
        samples_per_seg=5,
    )
    # Paired raised amphibian cheek/jaw cheekbones flanking the sneer
    for sgn in (-1.0, 1.0):
        add_closed_organic_loft(
            bm_bill,
            ctrl_pts=[
                Vector((sgn * 0.048, -0.018, 0.092)),
                Vector((sgn * 0.056, -0.068, 0.080)),
                Vector((sgn * 0.048, -0.118, 0.074)),
            ],
            ctrl_rx=[0.020, 0.018, 0.014],
            ctrl_ry=[0.022, 0.019, 0.014],
            init_side=Vector((sgn, 0.0, 0.0)),
            segs=20,
            samples_per_seg=4,
        )
    fuse_objs.append(_bm_to_temp_obj("_G_Bill", bm_bill))

    # 4) Twin Prominent Raised Gungan Eye-Stalks + Heavy Sinister Angled Sith Brow Hoods!
    eye_centers = []
    bm_stalks = bmesh.new()
    for sgn in (-1.0, 1.0):
        ec = Vector((sgn * 0.038, -0.072, 0.204))
        eye_centers.append((sgn, ec))
        # Fleshy stalk pedestal rising proudly from upper cranium into bulbous eye housing
        add_closed_organic_loft(
            bm_stalks,
            ctrl_pts=[
                Vector((sgn * 0.030, -0.042, 0.145)),
                Vector((sgn * 0.035, -0.054, 0.175)),
                Vector((sgn * 0.038, -0.064, 0.206)),
                Vector((sgn * 0.036, -0.056, 0.228)),
            ],
            ctrl_rx=[0.024, 0.023, 0.027, 0.020],
            ctrl_ry=[0.026, 0.026, 0.028, 0.022],
            init_side=Vector((sgn, 0.0, 0.0)),
            segs=24,
            samples_per_seg=5,
        )
        # Heavy fiercely canted Sith scowl brow hood overhanging upper third of each eye-stalk (sinister V-glare!)
        add_closed_organic_loft(
            bm_stalks,
            ctrl_pts=[
                Vector((sgn * 0.014, -0.090, 0.200)),
                Vector((sgn * 0.036, -0.097, 0.214)),
                Vector((sgn * 0.058, -0.080, 0.222)),
            ],
            ctrl_rx=[0.010, 0.013, 0.011],
            ctrl_ry=[0.011, 0.013, 0.011],
            init_side=Vector((0.0, 0.0, 1.0)),
            segs=20,
            samples_per_seg=4,
        )
        # Lower eyelid pouch cradle under each eye
        add_closed_organic_loft(
            bm_stalks,
            ctrl_pts=[
                Vector((sgn * 0.019, -0.084, 0.191)),
                Vector((sgn * 0.038, -0.091, 0.188)),
                Vector((sgn * 0.057, -0.075, 0.194)),
            ],
            ctrl_rx=[0.007, 0.009, 0.008],
            ctrl_ry=[0.008, 0.009, 0.008],
            init_side=Vector((0.0, 0.0, 1.0)),
            segs=20,
            samples_per_seg=4,
        )
    fuse_objs.append(_bm_to_temp_obj("_G_EyeStalks", bm_stalks))

    # 5) LONG SWEEPING SCULPTED DUAL FLOPPY HAILLU EARS (hanging back & wide down past the shoulders with ZERO pauldron clipping!)
    bm_ears = bmesh.new()
    for sgn in (-1.0, 1.0):
        # Sweeps back cleanly behind spiked pauldrons (Y_rel = +0.13..+0.15 > pauldron rear +0.095) and flares wide (|X| = 0.24..0.26)
        # so BOTH long floppy mottled haillu ears hang past the shoulders cleanly and read unmistakably in Front/3/4 AND Side/Rear!
        ear_ctrl = [
            Vector((sgn * 0.054, +0.022, 0.132)),
            Vector((sgn * 0.108, +0.088, 0.102)),
            Vector((sgn * 0.175, +0.138, 0.032)),
            Vector((sgn * 0.232, +0.152, -0.072)),
            Vector((sgn * 0.256, +0.156, -0.195)),
            Vector((sgn * 0.244, +0.152, -0.310)),
            Vector((sgn * 0.252, +0.138, -0.405)),
        ]
        # Muscular root -> sweeping lateral ribbon -> broad fluted lower paddle lobe -> scalloped tapered tip!
        ear_rx = [0.022, 0.027, 0.036, 0.048, 0.056, 0.048, 0.020]
        ear_ry = [0.024, 0.018, 0.017, 0.018, 0.019, 0.016, 0.010]
        add_closed_organic_loft(
            bm_ears,
            ctrl_pts=ear_ctrl,
            ctrl_rx=ear_rx,
            ctrl_ry=ear_ry,
            init_side=Vector((sgn * 0.88, 0.48, 0.0)).normalized(),
            segs=28,
            samples_per_seg=6,
            flute_amp=0.16,
        )
    fuse_objs.append(_bm_to_temp_obj("_G_HailluEars", bm_ears))

    # Join all organic volumes & Voxel Remesh into ONE seamless watertight Gungan head sculpt!
    select_only(fuse_objs)
    bpy.ops.object.join()
    head_obj = bpy.context.active_object
    head_obj.name = "DarthJarJar_Head"

    remesh = head_obj.modifiers.new("VoxelRemesh", "REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = 0.0042
    remesh.adaptivity = 0.0
    remesh.use_smooth_shade = True
    apply_modifiers_eval(head_obj)

    # High-Res NumPy Anatomical Sculpt Pass: carve eye sockets, nostrils, sinister sneer mouth, brow wrinkles & amphibian skin folds!
    me = head_obj.data
    nv = len(me.vertices)
    coords = np.empty(nv * 3, dtype=np.float32)
    norms = np.empty(nv * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    me.vertices.foreach_get("normal", norms)
    P = coords.reshape((nv, 3))
    N = norms.reshape((nv, 3))
    N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-6)
    px, py, pz = P[:, 0], P[:, 1], P[:, 2]
    ax = np.abs(px)

    # A) Deeply carve clean front orbital eye sockets right in front of the glowing Sith eyeballs!
    for sgn, ec in eye_centers:
        dx = px - ec.x
        dy = py - (ec.y - 0.005)
        dz = pz - ec.z
        dist_e = np.sqrt(dx * dx + dy * dy + dz * dz)
        in_front = (py < ec.y + 0.006) & (dist_e < 0.024)
        if np.any(in_front):
            # Push socket vertices slightly back around eyeball (radius 0.0175) so eyeballs sit crisply framed!
            push_s = smoothstep_np(0.023, 0.012, dist_e[in_front])
            P[in_front, 1] += 0.016 * push_s

    # B) Carve Sinister Sweeping Sith Sneer Mouth Crease + Upper Lip Ridge!
    # Mouth curve z_mouth(y): dips slightly at bill tip (y=-0.175 -> z=0.056), sweeps UP menacingly at cheeks (y=-0.085 -> z=0.072)
    t_bill = np.clip((-py - 0.068) / 0.112, 0.0, 1.0)
    z_mouth = 0.072 - 0.016 * (t_bill ** 1.35) + 0.004 * np.sin(t_bill * math.pi)
    # Slight sinister asymmetric smirk (higher on character's left +X!)
    z_mouth += 0.0032 * np.clip(px / 0.055, -1.0, 1.0) * (1.0 - 0.6 * t_bill)
    in_mouth_zone = (py < -0.068) & (ax < 0.064)
    dz_m = pz - z_mouth
    mouth_groove = np.exp(-((dz_m / 0.0058) ** 2)) * smoothstep_np(-0.068, -0.090, py) * smoothstep_np(0.064, 0.044, ax)
    # Push mouth groove deeply inward (-Y -> +Y) and slightly plump upper bill lip above it
    P[:, 1] += 0.016 * mouth_groove
    upper_lip = np.exp(-(((dz_m - 0.0095) / 0.0075) ** 2)) * smoothstep_np(-0.082, -0.115, py) * smoothstep_np(0.058, 0.036, ax)
    P[:, 1] -= 0.0045 * upper_lip

    # C) Carve Paired Amphibian Nostrils on Dorsal Bill Bridge
    for sgn in (-1.0, 1.0):
        dn = np.sqrt((px - sgn * 0.0155) ** 2 + (py - (-0.132)) ** 2 + (pz - 0.099) ** 2)
        nostril_pit = np.exp(-((dn / 0.0052) ** 2))
        nostril_rim = np.exp(-(((dn - 0.0072) / 0.0038) ** 2))
        P += N * (-0.0055 * nostril_pit + 0.0022 * nostril_rim)[:, None]

    # D) Carve Stern Furrowed Sith Glabella / Inter-Stalk Frown & Longitudinal Ear Cartilage Folds
    frown = np.exp(-((px / 0.010) ** 2)) * np.exp(-(((pz - 0.165) / 0.025) ** 2)) * smoothstep_np(-0.035, -0.075, py)
    P += N * (-0.0042 * frown)[:, None]

    # Subtle amphibious skin pebble & throat ridges
    n_skin = fbm_3d(px * 38.0, py * 38.0, pz * 38.0, octaves=3, seed=7701)
    throat_ribs = np.sin(pz * 180.0) * smoothstep_np(0.05, -0.02, pz) * smoothstep_np(0.01, -0.06, py) * smoothstep_np(0.055, 0.015, ax)
    P += N * (0.0009 * n_skin + 0.0014 * throat_ribs)[:, None]

    me.vertices.foreach_set("co", P.reshape(-1))
    me.update()

    # Smooth gently + Decimate cleanly to ~13k tris for crisp Quest-3 / GTX 1650 performance
    sm = head_obj.modifiers.new("Smooth", "SMOOTH")
    sm.factor = 0.42
    sm.iterations = 3
    dec = head_obj.modifiers.new("Decimate", "DECIMATE")
    dec.ratio = min(1.0, 13800.0 / max(len(me.polygons) * 2.0, 1.0))
    apply_modifiers_eval(head_obj)
    set_smooth_shading(head_obj)

    # Smart UV Project cleanly so our vectorized 3D-to-UV painter bakes zero-seam Gungan Sith skin!
    select_only(head_obj)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.018)
    bpy.ops.object.mode_set(mode="OBJECT")

    # Bake 1024px Mottled Burnt-Ochre / Dark-Ash Gungan Sith Skin PBR directly from exact 3D anatomy!
    def _eval_gungan_skin(P3: np.ndarray, N3: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        x, y, z = P3[:, 0], P3[:, 1], P3[:, 2]
        ax_p = np.abs(x)
        n_macro = fbm_3d(x * 11.0, y * 11.0, z * 11.0, octaves=4, seed=7711)
        n_spot = fbm_3d(x * 26.0, y * 26.0, z * 26.0, octaves=3, seed=7723)
        n_pore = fbm_3d(x * 95.0, y * 95.0, z * 95.0, octaves=2, seed=7737)

        # Base amphibian palette: deeper dramatic burnt-ochre vs charred dark-ash Sith corruption mottling!
        ochre = np.array([0.56, 0.26, 0.12], dtype=np.float32)[None, :]
        tan_belly = np.array([0.68, 0.44, 0.26], dtype=np.float32)[None, :]
        dark_ash = np.array([0.115, 0.095, 0.092], dtype=np.float32)[None, :]
        sith_bruise = np.array([0.20, 0.038, 0.042], dtype=np.float32)[None, :]

        # Lighter warm tan-ochre on underside of bill, throat, and cheek highlights
        under_m = np.clip(smoothstep_np(0.085, 0.025, z) * smoothstep_np(0.01, -0.09, y) + 0.35 * np.clip(-N3[:, 2], 0.0, 1.0), 0.0, 1.0)
        col = ochre * (1.0 - 0.52 * under_m[:, None]) + tan_belly * (0.52 * under_m[:, None])

        # Organic amphibious spots + dorsal dark-ash Sith corruption mottling across crown, dorsal bill, & ear backs!
        dorsal_m = np.clip(smoothstep_np(0.090, 0.185, z) * 0.80 + smoothstep_np(-0.04, 0.10, y) * 0.55, 0.0, 1.0)
        spot_m = smoothstep_np(-0.10, 0.30, n_spot + 0.48 * n_macro + 0.38 * dorsal_m)
        # Ear-tip charred ash gradient & mottled stripes down BOTH long haillu ears!
        ear_m = smoothstep_np(0.080, 0.145, ax_p)
        ear_tip_dark = ear_m * smoothstep_np(-0.04, -0.36, z)
        ear_band = ear_m * (0.5 + 0.5 * np.sin(z * 46.0 + n_macro * 3.5)) * 0.62
        ash_w = np.clip(0.74 * spot_m + 0.58 * ear_tip_dark + 0.48 * ear_band, 0.0, 0.94)
        col = col * (1.0 - ash_w[:, None]) + dark_ash * ash_w[:, None]

        # Fierce Dark-Side Blood-Crimson/Charred Corruption around Eye-Stalk Sockets!
        eye_corr = np.zeros_like(x)
        for sgn, ec in eye_centers:
            de = np.sqrt((x - ec.x) ** 2 + (y - ec.y) ** 2 + (z - ec.z) ** 2)
            eye_corr = np.maximum(eye_corr, np.exp(-((de / 0.032) ** 2)))
        col = col * (1.0 - 0.72 * eye_corr[:, None]) + sith_bruise * (0.72 * eye_corr[:, None])

        # Darkened Nostril Cavities & Deep Shadowed Sinister Sneer Mouth Line!
        for sgn in (-1.0, 1.0):
            dn = np.sqrt((x - sgn * 0.0155) ** 2 + (y - (-0.132)) ** 2 + (z - 0.099) ** 2)
            nm = np.exp(-((dn / 0.0062) ** 2))
            col *= (1.0 - 0.78 * nm)[:, None]

        tb = np.clip((-y - 0.068) / 0.112, 0.0, 1.0)
        zm = 0.072 - 0.016 * (tb ** 1.35) + 0.004 * np.sin(tb * math.pi) + 0.0032 * np.clip(x / 0.055, -1.0, 1.0) * (1.0 - 0.6 * tb)
        mouth_d = np.exp(-(((z - zm) / 0.0065) ** 2)) * smoothstep_np(-0.066, -0.088, y) * smoothstep_np(0.066, 0.042, ax_p)
        col = col * (1.0 - 0.85 * mouth_d[:, None]) + np.array([[0.04, 0.015, 0.015]], dtype=np.float32) * (0.85 * mouth_d[:, None])

        # Subtle micro-pore & mottled bump height + damp amphibian vs dry ash roughness!
        h_val = np.clip(0.50 + 0.16 * n_pore + 0.12 * n_spot - 0.18 * mouth_d, 0.0, 1.0)
        r_val = np.clip(0.42 + 0.18 * ash_w - 0.08 * smoothstep_np(-0.09, -0.16, y) + 0.05 * n_pore, 0.30, 0.72)
        return np.clip(col, 0.015, 0.96), h_val, r_val

    g_bc_arr, g_h_arr, g_r_arr = bake_3d_field_to_uv(head_obj.data, res=1024, eval_fn=_eval_gungan_skin)
    g_bc_path = save_jpg(g_bc_arr, TMP_DIR / "jarjar_skin_bc.jpg", quality=92)
    h_512 = np.asarray(Image.fromarray((g_h_arr * 255.0).astype(np.uint8), "L").resize((512, 512), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    g_n_path = height_to_normal_png(h_512, strength=2.6, out_path=TMP_DIR / "jarjar_skin_n.png", quantize_6bit=True)
    g_r_path = save_gray_png(g_r_arr, TMP_DIR / "jarjar_skin_r.png", resize_to=256)

    mat_gungan = make_pbr_material(
        name="DarthJarJar_GunganSkin",
        base_color_path=g_bc_path,
        normal_path=g_n_path,
        roughness_path=g_r_path,
        normal_strength=0.85,
        subsurface_weight=0.06,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_gungan)

    # Translate head from Head-pivot local space into canonical Order66Rig world space!
    for v in head_obj.data.vertices:
        v.co += HEAD_PIVOT_WORLD
    head_obj.data.update()

    # Smart Dual-Bone Skinning on Gungan Head + Long Sweeping Haillu Ears!
    # Head cranium/eye-stalks/bill = 100% Head; lower neck = Neck->Spine2; long hanging haillu ears = Head -> Spine2 so they flow naturally over shoulders!
    head_obj.vertex_groups.clear()
    vg_h = head_obj.vertex_groups.new(name="Head")
    vg_n = head_obj.vertex_groups.new(name="Neck")
    vg_s2 = head_obj.vertex_groups.new(name="Spine2")
    for v in head_obj.data.vertices:
        rel = v.co - HEAD_PIVOT_WORLD
        is_ear_tail = (abs(rel.x) > 0.095 and rel.z < 0.085)
        if is_ear_tail:
            # Smooth cascade down hanging haillu ear from Head (root) -> Spine2 (lower paddle lobe)
            t_sp = smoothstep(0.075, -0.210, rel.z) * 0.72
            vg_h.add([v.index], 1.0 - t_sp, "REPLACE")
            if t_sp > 0.01:
                vg_s2.add([v.index], t_sp, "REPLACE")
        elif rel.z >= -0.028:
            vg_h.add([v.index], 1.0, "REPLACE")
        elif rel.z >= -0.080:
            t = smoothstep(-0.080, -0.028, rel.z)
            vg_h.add([v.index], t, "REPLACE")
            vg_n.add([v.index], 1.0 - t, "REPLACE")
        else:
            t = smoothstep(-0.125, -0.080, rel.z)
            vg_n.add([v.index], t, "REPLACE")
            vg_s2.add([v.index], 1.0 - t, "REPLACE")
    bind_mesh_to_rig(head_obj, rig)

    # 6) TWIN FIERCELY GLOWING MOLTEN-YELLOW/CRIMSON SITH EYEBALLS (32-seg globes with forward planar-spherical UV!)
    eye_bc, eye_em = synth_sith_eye_pbr("jarjar_sith_eye", size=512)
    mat_eye = make_pbr_material(
        name="DarthJarJar_SithEyes",
        base_color_path=eye_bc,
        emissive_path=eye_em,
        roughness_val=0.06,
        metallic_val=0.0,
        emissive_strength=4.2,
        coat_weight=1.0,
    )
    bm_eyes = bmesh.new()
    uv_e = bm_eyes.loops.layers.uv.verify()
    for sgn, ec in eye_centers:
        c_w = ec + HEAD_PIVOT_WORLD + Vector((0.0, -0.006, 0.0))
        r_eye = 0.0185
        res_s = bmesh.ops.create_uvsphere(bm_eyes, u_segments=32, v_segments=24, radius=r_eye, matrix=Matrix.Translation(c_w))
        vset = set(res_s["verts"])
        # Map forward-facing hemisphere (-Y) cleanly onto circular iris UV centered at (0.5, 0.5)!
        for f in bm_eyes.faces:
            if all(v in vset for v in f.verts):
                for lp in f.loops:
                    d = (lp.vert.co - c_w) / r_eye
                    if d.y < 0.15:
                        u = 0.5 + d.x * 0.48
                        v = 0.5 + d.z * 0.48
                    else:
                        u, v = 0.96, 0.96
                    lp[uv_e].uv = (max(0.01, min(0.99, u)), max(0.01, min(0.99, v)))
    eyes_obj = _new_weighted_part("DarthJarJar_SithEyes", bm_eyes, [mat_eye], rig, lambda p: {"Head": 1.0})

    # 7) Subtle Glinting Predatory Sith Upper Fangs tucked inside the sneer crease!
    mat_teeth = make_pbr_material("DarthJarJar_Teeth", base_color=(0.78, 0.72, 0.58, 1.0), roughness_val=0.30)
    bm_t = bmesh.new()
    for ti in (-3, -2, -1, 1, 2, 3):
        frac = abs(ti) / 3.5
        tx = ti * 0.0105
        ty = -0.155 + 0.042 * (frac ** 1.4)
        tz = 0.062 + 0.006 * frac
        p0 = HEAD_PIVOT_WORLD + Vector((tx, ty, tz + 0.005))
        p1 = HEAD_PIVOT_WORLD + Vector((tx, ty - 0.002, tz - (0.009 if abs(ti) == 2 else 0.0065)))
        add_beveled_bar(bm_t, p0, p1, 0.0032, 0.0026, 0.0009, 0.0009, segs=12, mat_idx=0)
    teeth_obj = _new_weighted_part("DarthJarJar_Teeth", bm_t, [mat_teeth], rig, lambda p: {"Head": 1.0})

    return [head_obj, eyes_obj, teeth_obj]


def _build_darth_jarjar_sith_hood(
    rig: bpy.types.Object,
    mat_black_wool: bpy.types.Material,
    mat_crimson_lining: bpy.types.Material,
) -> bpy.types.Object:
    """Sculpt dramatic thick-rimmed shadowed Sith Lord hood framing the Gungan eye-stalks & bill while clearing the sweeping haillu ears!"""
    bm = bmesh.new()
    uv_lay = bm.loops.layers.uv.verify()
    hp = HEAD_PIVOT_WORLD

    # Parametric sculpted cowl from deep peaked brow overhang (t=0) back over crown (t=0.45) down onto rear shoulders/mantle (t=1.0)!
    n_u = 36  # around face arch (from left shoulder-mantle -> over gothic peak -> right shoulder-mantle)
    n_v = 18  # front brow rim -> back occiput & shoulder drape
    outer_g = []
    inner_g = []
    thick = 0.013

    for iv in range(n_v + 1):
        tv = iv / float(n_v)  # 0=front overhanging cowl lip .. 1=rear draped shoulder mantle
        row_o = []
        row_i = []
        for iu in range(n_u + 1):
            tu = iu / float(n_u)  # 0..1 across arch (-pi*0.72 .. +pi*0.72 where 0=top peak!)
            ang = (tu - 0.5) * math.tau * 0.74
            sa = math.sin(ang)  # -1 right .. +1 left
            ca = math.cos(ang)  # +1 top peak .. -0.68 bottom neck/collar sides

            # Sleek gothic peaked Sith hood framing eye-stalks & 100% enclosing occiput while letting long haillu ears emerge cleanly out the sides!
            top_peak = max(0.0, ca) ** 2.2
            rx_base = 0.120 + 0.048 * (tv ** 1.10) + 0.016 * (1.0 - max(0.0, ca))

            x = sa * rx_base
            # Front brow overhang projects ominously to Y_rel = -0.125 at peak, sweeping smoothly behind occiput (Y_back = +0.168) with zero poke-through!
            y_front = -0.116 * (0.42 + 0.58 * max(0.0, ca)) - 0.016 * top_peak
            side_pull = smoothstep(0.48, 0.88, abs(sa)) * smoothstep(0.22, -0.25, ca)
            y_front += 0.056 * side_pull
            y_back = 0.168 + 0.036 * (1.0 - max(0.0, ca))
            y = y_front + (y_back - y_front) * (tv ** 0.85)
            # Sweeping draped cloth folds along cowl sides
            fold = 0.007 * math.sin(ang * 5.0 + tv * 4.0) * math.sin(tv * math.pi)

            z_top = 0.278 + 0.020 * top_peak - 0.048 * (tv ** 1.45)
            z_bot = -0.062 - 0.062 * tv
            z_arch = 0.112 + ca * (z_top - 0.112)
            # Taper bottom edges down into mantle drape across collarbone & upper back
            if ca < 0.0:
                z_arch = 0.112 + ca * 0.215 - 0.055 * (tv ** 1.1)
            z = max(z_bot, z_arch)

            p_mid = hp + Vector((x, y, z))
            out_n = Vector((sa * 0.85, (tv - 0.35) * 0.55, max(-0.2, ca * 0.85))).normalized()
            # Slightly puffed curled outer cowl lip at tv=0
            lip_puff = 0.006 * math.exp(-((tv / 0.12) ** 2))
            row_o.append(bm.verts.new(p_mid + out_n * (0.5 * thick + lip_puff + fold)))
            row_i.append(bm.verts.new(p_mid - out_n * (0.5 * thick - fold * 0.5)))
        outer_g.append(row_o)
        inner_g.append(row_i)

    def _mk(vs, uvs, mi):
        f = bm.faces.new(vs)
        f.material_index = mi
        for lp, uv in zip(f.loops, uvs):
            lp[uv_lay].uv = uv

    for iv in range(n_v):
        v0, v1 = iv / float(n_v), (iv + 1) / float(n_v)
        for iu in range(n_u):
            u0, u1 = iu / float(n_u), (iu + 1) / float(n_u)
            # Outer black Sith wool cowl
            _mk((outer_g[iv][iu], outer_g[iv][iu + 1], outer_g[iv + 1][iu + 1], outer_g[iv + 1][iu]), ((u0 * 2.0, v0 * 2.0), (u1 * 2.0, v0 * 2.0), (u1 * 2.0, v1 * 2.0), (u0 * 2.0, v1 * 2.0)), 0)
            # Inner BLOOD-CRIMSON brocade Sith hood lining!
            _mk((inner_g[iv][iu + 1], inner_g[iv][iu], inner_g[iv + 1][iu], inner_g[iv + 1][iu + 1]), ((u1 * 2.0, v0 * 2.0), (u0 * 2.0, v0 * 2.0), (u0 * 2.0, v1 * 2.0), (u1 * 2.0, v1 * 2.0)), 1)

    # Stitch rolled front rim & rear/side edges cleanly (front rim has subtle crimson inner edge reveal!)
    for iu in range(n_u):
        u0, u1 = iu / float(n_u), (iu + 1) / float(n_u)
        _mk((inner_g[0][iu], inner_g[0][iu + 1], outer_g[0][iu + 1], outer_g[0][iu]), ((u0, 0.0), (u1, 0.0), (u1, 0.08), (u0, 0.08)), 0)
        _mk((outer_g[n_v][iu], outer_g[n_v][iu + 1], inner_g[n_v][iu + 1], inner_g[n_v][iu]), ((u0, 0.92), (u1, 0.92), (u1, 1.0), (u0, 1.0)), 0)
    for iv in range(n_v):
        v0, v1 = iv / float(n_v), (iv + 1) / float(n_v)
        _mk((outer_g[iv][0], outer_g[iv + 1][0], inner_g[iv + 1][0], inner_g[iv][0]), ((0.0, v0), (0.0, v1), (0.08, v1), (0.08, v0)), 1)
        _mk((inner_g[iv][n_u], inner_g[iv + 1][n_u], outer_g[iv + 1][n_u], outer_g[iv][n_u]), ((0.92, v0), (0.92, v1), (1.0, v1), (1.0, v0)), 1)

    def _w_hood(p: Vector) -> dict[str, float]:
        z_rel = p.z - hp.z
        t_head = smoothstep(-0.045, 0.085, z_rel)
        return {"Head": t_head * 0.85, "Neck": t_head * 0.15, "Spine2": 1.0 - t_head}

    return _new_weighted_part("DarthJarJar_SithHood", bm, [mat_black_wool, mat_crimson_lining], rig, _w_hood)


def _build_darth_jarjar_sith_armor(
    rig: bpy.types.Object,
    mat_gunmetal: bpy.types.Material,
    mat_obsidian: bpy.types.Material,
    mat_crimson_glow: bpy.types.Material,
    mat_crimson_cloth: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build Spiked Gunmetal Shoulder Pauldrons, Ornate Obsidian Sith Belt, Blood-Crimson Robe Lapels & Armored Boot Greaves/Gauntlets."""
    bones = rig.data.bones
    X_V = Vector((1.0, 0.0, 0.0))
    Y_FWD = Vector((0.0, -1.0, 0.0))
    Z_UP = Vector((0.0, 0.0, 1.0))
    armor_objs: list[bpy.types.Object] = []

    # ------------------------------------------------------------------
    # 1) SPIKED GUNMETAL SITH SHOULDER GUARDS (3 Tiered Armor Lames + 3 Forged Curved Spikes per Shoulder!)
    # ------------------------------------------------------------------
    for side in ("Left", "Right"):
        sgn = 1.0 if side == "Left" else -1.0
        bm_p = bmesh.new()
        sh_h = bones[f"{side}Shoulder"].head_local.copy()
        arm_h = bones[f"{side}Arm"].head_local.copy()
        arm_t = bones[f"{side}Arm"].tail_local.copy()
        arm_ax = (arm_t - arm_h).normalized()

        # 3 overlapping tiered curved gunmetal armor lames sitting 100% proud OVER the black Sith cloak shoulders!
        for li, (dist_a, w_l, h_l, z_lift, mat_i) in enumerate((
            (-0.010, 0.228, 0.122, 0.088, 0),
            (+0.058, 0.208, 0.104, 0.070, 0),
            (+0.118, 0.180, 0.090, 0.052, 1),
        )):
            c_pt = arm_h + arm_ax * dist_a + Vector((sgn * 0.016, 0.002, z_lift))
            fwd_n = Vector((sgn * 0.42, 0.0, 0.91)).normalized()
            add_curved_armor_shell(
                bm_p,
                center=c_pt,
                right=Y_FWD,
                up=arm_ax,
                fwd=fwd_n,
                width=w_l,
                height=h_l,
                thick=0.013,
                curve_x=0.044,
                curve_z=0.018,
                nu=12,
                nv=8,
                mat_idx=mat_i,
                taper_top=0.92,
                taper_bot=1.08,
            )
            # Subtle crimson bevel edge inlay bar along lame crest
            if li < 2:
                add_beveled_bar(
                    bm_p,
                    c_pt + Y_FWD * (-0.055) + fwd_n * 0.008,
                    c_pt + Y_FWD * (+0.055) + fwd_n * 0.008,
                    0.0038,
                    0.0038,
                    segs=16,
                    mat_idx=2,
                )

        # 3 AGGRESSIVE FORGED CURVED GUNMETAL SHOULDER SPIKES rising proudly from each pauldron!
        spike_specs = [
            # (base_offset_from_arm_h, tip_delta, r_base)
            (Vector((sgn * 0.018, -0.024, 0.090)), Vector((sgn * 0.078, -0.022, 0.104)), 0.016),
            (Vector((sgn * 0.050, +0.006, 0.078)), Vector((sgn * 0.106, +0.018, 0.080)), 0.018),
            (Vector((sgn * 0.080, +0.028, 0.060)), Vector((sgn * 0.116, +0.048, 0.050)), 0.014),
        ]
        for b_off, t_del, rb in spike_specs:
            p0 = arm_h + b_off
            p1 = p0 + t_del * 0.42 + Vector((0.0, 0.0, 0.018))
            p2 = p0 + t_del * 0.78 + Vector((0.0, 0.0, 0.014))
            p3 = p0 + t_del
            add_curved_spike(bm_p, [p0, p1, p2, p3], [rb, rb * 0.65, rb * 0.30, 0.0014], segs=24, mat_idx=0)
            # Flanged hexagonal/lathed spike collar mount at base
            s_dir = (p1 - p0).normalized()
            add_lathe_profile(bm_p, p0 - s_dir * 0.004, s_dir, [(0.0, rb * 1.38), (0.008, rb * 1.32), (0.014, rb * 1.02)], segs=24, mat_idx=1)

        def _make_pauldron_w(s_name, ah, a_ax):
            def _w(p: Vector) -> dict[str, float]:
                t_a = smoothstep(-0.02, 0.11, (p - ah).dot(a_ax))
                return {f"{s_name}Arm": 0.35 + 0.55 * t_a, f"{s_name}Shoulder": 0.55 * (1.0 - t_a), "Spine2": 0.10 * (1.0 - t_a)}
            return _w

        armor_objs.append(
            _new_weighted_part(
                f"DarthJarJar_Pauldron_{side}",
                bm_p,
                [mat_gunmetal, mat_obsidian, mat_crimson_glow],
                rig,
                _make_pauldron_w(side, arm_h, arm_ax),
            )
        )

    # ------------------------------------------------------------------
    # 2) ORNATE OBSIDIAN SITH BELT, CHEVRON BUCKLE & ARMORED HIP TASSETS
    # ------------------------------------------------------------------
    bm_belt = bmesh.new()
    # Thick segmented obsidian waist belt plates wrapping smoothly around waist (Z = 1.14..1.24)
    n_seg_b = 12
    for bi in range(n_seg_b):
        ang = (bi / float(n_seg_b)) * math.tau
        rad_out = Vector((math.sin(ang), -math.cos(ang), 0.0)).normalized()
        tan_b = Vector((math.cos(ang), math.sin(ang), 0.0)).normalized()
        cx = math.sin(ang) * 0.162
        cy = 0.004 - math.cos(ang) * 0.130
        add_curved_armor_shell(
            bm_belt,
            center=Vector((cx, cy, 1.192)) + rad_out * 0.008,
            right=tan_b,
            up=Z_UP,
            fwd=rad_out,
            width=0.072,
            height=0.092,
            thick=0.012,
            curve_x=0.009,
            curve_z=0.004,
            nu=8,
            nv=6,
            mat_idx=1 if (bi % 2 == 0) else 0,
        )

    # Sculpted Angular Obsidian & Gunmetal Sith Chevron Centerpiece Buckle + Glowing Crimson Core Slit!
    b_c = Vector((0.0, -0.138, 1.192))
    add_curved_armor_shell(
        bm_belt,
        center=b_c,
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.118,
        height=0.116,
        thick=0.020,
        curve_x=0.016,
        curve_z=0.010,
        nu=10,
        nv=8,
        mat_idx=1,
        taper_top=0.82,
        taper_bot=0.72,
    )
    # Stepped forged gunmetal inner diamond bezel
    add_curved_armor_shell(
        bm_belt,
        center=b_c + Y_FWD * 0.012,
        right=X_V,
        up=Z_UP,
        fwd=Y_FWD,
        width=0.072,
        height=0.076,
        thick=0.014,
        curve_x=0.008,
        curve_z=0.006,
        nu=8,
        nv=6,
        mat_idx=0,
        taper_top=0.58,
        taper_bot=0.58,
    )
    # Angular Menacing Sith V-Chevron Crimson Energy Core Slit inside obsidian buckle (pure Dark Side motif!)
    add_beveled_bar(bm_belt, b_c + Vector((-0.024, -0.020, +0.016)), b_c + Vector((0.0, -0.022, -0.022)), 0.0052, 0.0052, segs=20, mat_idx=2)
    add_beveled_bar(bm_belt, b_c + Vector((+0.024, -0.020, +0.016)), b_c + Vector((0.0, -0.022, -0.022)), 0.0052, 0.0052, segs=20, mat_idx=2)
    add_beveled_bar(bm_belt, b_c + Vector((-0.016, -0.020, +0.022)), b_c + Vector((+0.016, -0.020, +0.022)), 0.0040, 0.0040, segs=20, mat_idx=2)

    # Twin Angled Obsidian Hip Tasset Plates + 6 Gunmetal Sith Energy Canisters
    for sgn in (-1.0, 1.0):
        out_s = Vector((sgn * 0.96, -0.26, -0.10)).normalized()
        rt_s = Z_UP.cross(out_s).normalized()
        add_curved_armor_shell(
            bm_belt,
            center=Vector((sgn * 0.175, -0.010, 1.095)),
            right=rt_s,
            up=Z_UP,
            fwd=out_s,
            width=0.145,
            height=0.145,
            thick=0.011,
            curve_x=0.022,
            curve_z=0.008,
            nu=10,
            nv=8,
            mat_idx=1,
            taper_top=1.06,
            taper_bot=0.68,
        )
        for ci in range(3):
            deg = sgn * (55.0 + ci * 15.0)
            rad = math.radians(deg)
            od = Vector((math.sin(rad), -math.cos(rad), 0.0)).normalized()
            cpos = Vector((math.sin(rad) * 0.168, 0.004 - math.cos(rad) * 0.136, 1.158)) + od * 0.014
            add_lathe_profile(
                bm_belt,
                cpos,
                Z_UP,
                [(0.0, 0.006), (0.008, 0.010), (0.056, 0.010), (0.064, 0.006)],
                segs=20,
                mat_idx=0,
            )

    armor_objs.append(
        _new_weighted_part(
            "DarthJarJar_SithBelt",
            bm_belt,
            [mat_gunmetal, mat_obsidian, mat_crimson_glow],
            rig,
            lambda p: {"Hips": 0.65, "Spine": 0.35} if p.z > 1.13 else {"Hips": 1.0},
        )
    )

    # ------------------------------------------------------------------
    # 3) BLOOD-CRIMSON INNER SITH SASH PANEL (Zero-clip sculpted lower crimson under-sash framing knees)
    # ------------------------------------------------------------------
    # Note: Outer rove open front edge + Tabard carry our blood-crimson lining/trim directly on the welded cloth meshes
    # (zero floating lapel clipping!), while this sleek beveled waist-to-knee crimson under-sash peeks dramatically below the obsidian belt!
    bm_crim = bmesh.new()
    sash_pts = [
        Vector((0.0, -0.126, 1.150)),
        Vector((0.0, -0.132, 0.980)),
        Vector((0.0, -0.140, 0.780)),
        Vector((0.0, -0.152, 0.560)),
        Vector((0.0, -0.162, 0.360)),
    ]
    pts_s = catmull_rom_chain(sash_pts, samples_per_seg=4)
    frames = compute_transport_frames(pts_s, Vector((1.0, 0.0, 0.0)))
    stations = []
    for i, (p, (t, s, f)) in enumerate(zip(pts_s, frames)):
        frac = i / float(max(len(pts_s) - 1, 1))
        w_r = 0.048 + 0.016 * frac * (1.0 - 0.35 * max(0.0, frac - 0.75) / 0.25)
        stations.append((p, s, f, w_r, 0.0045, 3.6, 0.0))
    add_superellipse_loft(bm_crim, stations, segs=20, mat_idx=0, uv_scale=2.2)

    def _w_crim_sash(p: Vector) -> dict[str, float]:
        if p.z >= 0.95:
            return {"Hips": 1.0}
        t_r = smoothstep(0.95, 0.58, p.z)
        return {"RobeFrontL": t_r * 0.46, "RobeFrontR": t_r * 0.46, "Hips": 1.0 - t_r * 0.92}

    armor_objs.append(_new_weighted_part("DarthJarJar_CrimsonSash", bm_crim, [mat_crimson_cloth], rig, _w_crim_sash))

    # ------------------------------------------------------------------
    # 4) DARK ARMORED SITH BOOT GREAVES, KNEE GUARDS & FOREARM VAMBRACES
    # ------------------------------------------------------------------
    bm_gear = bmesh.new()
    for side in ("Left", "Right"):
        sgn = 1.0 if side == "Left" else -1.0
        lg_h = bones[f"{side}Leg"].head_local.copy()
        lg_t = bones[f"{side}Leg"].tail_local.copy()
        lg_ax = (lg_t - lg_h).normalized()

        # Angular Beveled Sith Knee-Guard Plate
        add_curved_armor_shell(
            bm_gear,
            center=lg_h + Vector((0.0, -0.068, 0.015)),
            right=X_V,
            up=Z_UP,
            fwd=Y_FWD,
            width=0.108,
            height=0.115,
            thick=0.012,
            curve_x=0.026,
            curve_z=0.014,
            nu=10,
            nv=8,
            mat_idx=0,
            taper_top=0.84,
            taper_bot=0.72,
        )
        # Armored Obsidian Shin Greave over Boots
        add_curved_armor_shell(
            bm_gear,
            center=lg_h.lerp(lg_t, 0.54) + Vector((0.0, -0.062, 0.0)),
            right=X_V,
            up=-lg_ax,
            fwd=Y_FWD,
            width=0.112,
            height=0.310,
            thick=0.012,
            curve_x=0.032,
            curve_z=0.010,
            nu=12,
            nv=10,
            mat_idx=1,
            taper_top=1.08,
            taper_bot=0.76,
        )
        # Armored Forearm Vambrace Cuff
        fa_h = bones[f"{side}ForeArm"].head_local.copy()
        fa_t = bones[f"{side}ForeArm"].tail_local.copy()
        fa_ax = (fa_t - fa_h).normalized()
        add_beveled_bar(bm_gear, fa_h + fa_ax * 0.11, fa_t - fa_ax * 0.015, 0.048, 0.046, 0.038, 0.036, segs=24, mat_idx=0)

    def _w_gear(p: Vector) -> dict[str, float]:
        if p.z > 0.85:
            return {"LeftForeArm": 1.0} if p.x >= 0.0 else {"RightForeArm": 1.0}
        return {"LeftLeg": 1.0} if p.x >= 0.0 else {"RightLeg": 1.0}

    armor_objs.append(_new_weighted_part("DarthJarJar_ArmorGreaves", bm_gear, [mat_gunmetal, mat_obsidian], rig, _w_gear))
    return armor_objs


def build_darth_jar_jar() -> dict:
    """Build assets/characters/darth_jar_jar.glb — Film-Reference Darth Jar Jar Gungan Sith Lord Boss (~1.96 m)."""
    print("\n" + "=" * 72)
    print("[4/4] Building Darth Jar Jar (Gungan Sith Lord Boss, ~1.96 m)...")
    print("=" * 72)
    reset_scene()

    rig, meshes = _import_clean_jedi_male_base()
    # Replace plain Jedi belt meshes with our custom Ornate Obsidian Sith Belt!
    for drop_name in ("Inner belt", "Outer belt", "Outer belt clasp"):
        if drop_name in meshes:
            bpy.data.objects.remove(meshes.pop(drop_name), do_unlink=True)

    mesh_list = list(meshes.values())

    # Sculpt dramatic RAGGED / TATTERED battle-hem tears along bottom of Outer rove!
    rove_obj = meshes.get("Outer rove")
    if rove_obj is not None:
        for v in rove_obj.data.vertices:
            if v.co.z < 0.36 and abs(v.co.x) < 0.42:
                t_hem = smoothstep(0.36, 0.14, v.co.z)
                ang = math.atan2(v.co.y, v.co.x)
                # Multi-harmonic ragged Sith hem scallops dropping down dramatically to Z ~ 0.07..0.24
                tear = (
                    0.048 * math.sin(7.0 * ang + 0.5)
                    + 0.032 * math.cos(11.0 * ang - 0.8)
                    + 0.018 * math.sin(17.0 * ang + 1.4)
                )
                v.co.z = max(0.045, v.co.z + tear * t_hem)
                # Slight dramatic outward Sith flare near bottom hem
                r_xy = math.hypot(v.co.x, v.co.y)
                if r_xy > 0.05:
                    v.co.x += (v.co.x / r_xy) * (0.018 * t_hem)
                    v.co.y += (v.co.y / r_xy) * (0.018 * t_hem)
        rove_obj.data.update()

    # Synthesize Sith Lord PBR Textures (fine Episode III wool twill, < 5.0 MB GLB!)
    or_bc, or_n, or_r = synth_woven_wool_pbr("sith_outer_robe", (0.048, 0.045, 0.052), weave_cycles=256, rough_base=0.90, bc_size=1024, n_size=512, seed=4101, soot_weathering=0.25)
    ot_bc, ot_n, ot_r = synth_woven_wool_pbr("sith_tunic", (0.078, 0.074, 0.084), weave_cycles=240, rough_base=0.87, bc_size=512, n_size=512, seed=4102)
    tb_bc, tb_n, tb_r = synth_woven_wool_pbr("sith_tabard", (0.058, 0.052, 0.058), weave_cycles=240, rough_base=0.88, bc_size=512, n_size=512, seed=4103, crimson_stripe_edges=True)
    cr_bc, cr_n, cr_r = synth_woven_wool_pbr("sith_crimson", (0.38, 0.024, 0.034), weave_cycles=240, rough_base=0.68, bc_size=512, n_size=256, seed=4104)
    lt_bc, lt_n, lt_r = synth_leather_pbr("sith_leather", (0.052, 0.048, 0.056), rough_base=0.44, size=512, seed=4105)
    gm_bc, gm_n, gm_r, gm_m = synth_droid_metal_pbr("sith_gunmetal", (0.20, 0.21, 0.24), (0.08, 0.08, 0.09), rough_clean=0.26, rough_worn=0.44, metal_base=0.88, size=512, seed=4106, panel_grid=False)
    ob_bc, ob_n, ob_r, ob_m = synth_droid_metal_pbr("sith_obsidian", (0.062, 0.058, 0.072), (0.022, 0.022, 0.028), rough_clean=0.14, rough_worn=0.28, metal_base=0.72, size=512, seed=4107, panel_grid=False)

    # Preserve RobeClothModifier keywords (`Jedi_Outer_Robe_Wool`, `Jedi_Outer_tunic`, `Jedi_Tabard`) for live cloth physics!
    # Share woven-wool Normal/Roughness & metal Normal across Sith layers so GLB stays cleanly < 5.0 MB!
    mat_outer_robe = make_pbr_material("Jedi_Outer_Robe_Wool", or_bc, or_n, or_r, normal_strength=0.46, double_sided=True)
    mat_outer_tunic = make_pbr_material("Jedi_Outer_tunic", ot_bc, or_n, or_r, normal_strength=0.42)
    mat_inner_tunic = make_pbr_material("Jedi_Inner_tunic", cr_bc, or_n, cr_r, normal_strength=0.38)  # Blood-crimson inner collar!
    mat_tabard = make_pbr_material("Jedi_Tabard", tb_bc, or_n, or_r, normal_strength=0.45)
    mat_trousers = make_pbr_material("Jedi_Trousers", ot_bc, or_n, or_r, normal_strength=0.38)
    mat_liner = make_pbr_material("Jedi_Collar_Liner", base_color=(0.04, 0.035, 0.04, 1.0), roughness_val=0.92)
    mat_boot = make_pbr_material("Jedi_Boot", lt_bc, lt_n, lt_r, normal_strength=0.65)
    mat_sole = make_pbr_material("Jedi_Sole", base_color=(0.035, 0.035, 0.038, 1.0), roughness_val=0.88)
    mat_gloves = make_pbr_material("Jedi_Leather_Glove", lt_bc, lt_n, lt_r, normal_strength=0.65, metallic_val=0.12)

    mat_crimson_cloth = make_pbr_material("Sith_Crimson_Lining", cr_bc, or_n, cr_r, normal_strength=0.40, double_sided=True)
    mat_gunmetal = make_pbr_material("Sith_Gunmetal_Armor", gm_bc, gm_n, gm_r, gm_m, normal_strength=0.38)
    mat_obsidian = make_pbr_material("Sith_Obsidian_Armor", ob_bc, gm_n, ob_r, ob_m, normal_strength=0.35, coat_weight=0.6)
    mat_crimson_glow = make_pbr_material(
        "Sith_Crimson_Ember",
        base_color=(0.82, 0.02, 0.015, 1.0),
        emissive_color=(0.98, 0.03, 0.02, 1.0),
        roughness_val=0.18,
        emissive_strength=2.2,
    )

    mat_map = {
        "Jedi_Outer_Robe_Wool": mat_outer_robe,
        "Jedi_Outer_tunic": mat_outer_tunic,
        "Jedi_Inner_tunic": mat_inner_tunic,
        "Jedi_Tabard": mat_tabard,
        "Jedi_Trousers": mat_trousers,
        "Jedi_Collar_Liner": mat_liner,
        "Jedi_Boot": mat_boot,
        "Jedi_Sole": mat_sole,
        "Jedi_Leather_Glove": mat_gloves,
    }
    for old_n, new_m in mat_map.items():
        _replace_material_on_meshes(mesh_list, old_n, new_m)

    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    # Assign crisp blood-crimson inner lining ONLY onto the true inward-facing open front border of Outer rove (clean tailored edge!)
    if rove_obj is not None:
        rove_obj.data.materials.append(mat_crimson_cloth)
        crim_slot = len(rove_obj.data.materials) - 1
        me_r = rove_obj.data
        for poly in me_r.polygons:
            c = poly.center
            if c.y < -0.065 and 0.040 < abs(c.x) < 0.132 and c.z > 0.14:
                inward = -c.x * poly.normal.x
                if inward > 0.03 or abs(c.x) < 0.105:
                    poly.material_index = crim_slot
        me_r.update()

    # 1) Sculpt 100% Original Gungan Sith Lord Head + Twin Eye-Stalks + Molten Sith Eyes + Bill + Long Haillu Ears!
    gungan_head_objs = _sculpt_gungan_sith_head(rig)
    mesh_list.extend(gungan_head_objs)

    # 2) Sculpt Deep Shadowed Sith Lord Hood with Blood-Crimson Inner Lining framing the Gungan head & clearing haillu ears!
    hood_obj = _build_darth_jarjar_sith_hood(rig, mat_outer_robe, mat_crimson_cloth)
    mesh_list.append(hood_obj)

    # 3) Sculpt Spiked Gunmetal Pauldrons, Ornate Obsidian Sith Belt, Blood-Crimson Robe Lapels & Armored Boot Greaves!
    armor_objs = _build_darth_jarjar_sith_armor(rig, mat_gunmetal, mat_obsidian, mat_crimson_glow, mat_crimson_cloth)
    mesh_list.extend(armor_objs)

    # Scale Order66Rig slightly taller (~1.96 m imposing Gungan Sith Lord Boss height!)
    sith_scale = 1.04
    rig.scale = Vector((sith_scale, sith_scale, sith_scale))
    bpy.context.view_layer.update()

    return export_character_glb(OUT_CHAR_DIR / "darth_jar_jar.glb", rig, mesh_list)


# ==============================================================================
# STUDIO EEVEE 4-CHARACTER AUDIT SHEET RENDERER (1920x1080)
# ==============================================================================


def _setup_eevee_studio(res_x: int, res_y: int) -> bpy.types.Scene:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 32
    if hasattr(scene.eevee, "use_bloom"):
        scene.eevee.use_bloom = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.25

    world = bpy.data.worlds.new("AuditStudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.052, 0.068, 1.0)
        bg.inputs["Strength"].default_value = 0.85
    return scene


def _add_studio_lights(center: Vector, warm_rim: bool = False) -> None:
    def _mk_area(name, loc, look_at, energy, size, color):
        ld = bpy.data.lights.new(name, type="AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = loc
        direction = (look_at - loc).normalized()
        lo.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

    # Key front-left warm studio softbox
    _mk_area("KeyLight", center + Vector((1.6, -2.4, 1.4)), center, 260.0, 1.6, (1.0, 0.96, 0.90))
    # Fill front-right cool softbox
    _mk_area("FillLight", center + Vector((-1.9, -1.8, 0.8)), center, 120.0, 2.2, (0.78, 0.88, 1.0))
    # Crisp edge rim behind character so dark robes & silhouettes pop cleanly!
    rim_col = (1.0, 0.42, 0.32) if warm_rim else (0.82, 0.90, 1.0)
    _mk_area("RimLight", center + Vector((-0.6, 2.3, 1.3)), center, 280.0, 1.4, rim_col)
    # Overhead top sheen light
    _mk_area("TopLight", center + Vector((0.0, -0.5, 2.8)), center, 95.0, 2.0, (0.95, 0.96, 1.0))


def _add_studio_floor() -> None:
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=2, y_segments=2, size=5.0)
    me = bpy.data.meshes.new("StudioFloor")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("StudioFloor", me)
    bpy.context.scene.collection.objects.link(obj)
    mat = make_pbr_material("StudioFloorMat", base_color=(0.08, 0.088, 0.105, 1.0), roughness_val=0.62, metallic_val=0.05)
    obj.data.materials.append(mat)


def _strip_imported_vc_multiply() -> None:
    """When re-importing GLBs into Blender for rendering, disconnect Blender's auto-added VertexColor multiply on cloth COLOR_0 masks."""
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        bc_inp = bsdf.inputs.get("Base Color")
        if bc_inp and bc_inp.is_linked:
            src_node = bc_inp.links[0].from_node
            if src_node.type in ("MIX", "MIX_RGB"):
                # Check if one input is Vertex Color / Attribute and another is Image Texture
                has_vc = any(
                    inp.is_linked and inp.links[0].from_node.type in ("VERTEX_COLOR", "ATTRIBUTE")
                    for inp in src_node.inputs
                )
                if has_vc:
                    tex_link = next(
                        (
                            inp.links[0].from_socket
                            for inp in src_node.inputs
                            if inp.is_linked and inp.links[0].from_node.type == "TEX_IMAGE"
                        ),
                        None,
                    )
                    if tex_link is not None:
                        nt.links.new(tex_link, bc_inp)


def _render_view(cam_loc: Vector, target: Vector, lens: float, out_path: Path) -> None:
    cam_d = bpy.data.cameras.new("AuditCam")
    cam_d.lens = lens
    cam_d.clip_start = 0.05
    cam_d.clip_end = 50.0
    cam_o = bpy.data.objects.new("AuditCam", cam_d)
    bpy.context.scene.collection.objects.link(cam_o)
    cam_o.location = cam_loc
    cam_o.rotation_euler = (target - cam_loc).normalized().to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cam_o
    bpy.context.scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam_o, do_unlink=True)
    bpy.data.cameras.remove(cam_d)


def render_audit_sheet(stats_map: dict[str, dict]) -> Path:
    """Render 1920x1080 4-character close-up + full-body EEVEE studio audit sheet directly from exported GLBs."""
    print("\n" + "=" * 72)
    print("[AUDIT] Rendering 1920x1080 4-Character Studio Audit Sheet...")
    print("=" * 72)

    panel_w, panel_h = 480, 540
    specs = [
        {
            "key": "huyang",
            "glb": OUT_CHAR_DIR / "huyang.glb",
            "title": "1. PROFESSOR HUYANG (~1.72m)",
            "head_cam": (Vector((0.32, -0.92, 1.56)), Vector((0.02, 0.02, 1.44)), 54.0),
            "rear_inset": (Vector((-0.44, 0.72, 1.48)), Vector((0.0, 0.14, 1.32)), 46.0),
            "full_cam": (Vector((0.68, -2.55, 1.05)), Vector((0.0, 0.02, 0.88)), 48.0),
            "warm_rim": False,
        },
        {
            "key": "mace_windu",
            "glb": OUT_CHAR_DIR / "mace_windu.glb",
            "title": "2. MACE WINDU — INTACT (~1.92m)",
            "head_cam": (Vector((0.30, -1.04, 1.72)), Vector((0.0, 0.02, 1.58)), 50.0),
            "rear_inset": None,
            "full_cam": (Vector((0.72, -2.75, 1.15)), Vector((0.0, 0.02, 0.96)), 48.0),
            "warm_rim": False,
        },
        {
            "key": "mace_windu_one_arm",
            "glb": OUT_CHAR_DIR / "mace_windu_one_arm.glb",
            "title": "3. MACE WINDU — ONE-ARMED (~1.92m)",
            # Angled toward his RIGHT side (-X) so scarred face + severed bandaged forearm stump are 100% framed!
            "head_cam": (Vector((-0.80, -1.30, 1.62)), Vector((-0.18, 0.02, 1.46)), 48.0),
            "rear_inset": None,
            "full_cam": (Vector((-1.05, -2.65, 1.18)), Vector((-0.06, 0.03, 0.96)), 48.0),
            "warm_rim": False,
        },
        {
            "key": "darth_jar_jar",
            "glb": OUT_CHAR_DIR / "darth_jar_jar.glb",
            "title": "4. DARTH JAR JAR — SITH BOSS (~1.96m)",
            "head_cam": (Vector((0.68, -1.08, 1.74)), Vector((0.0, 0.02, 1.58)), 48.0),
            "rear_inset": (Vector((0.62, 0.84, 1.74)), Vector((0.0, 0.08, 1.48)), 42.0),
            "full_cam": (Vector((0.88, -2.85, 1.18)), Vector((0.0, 0.02, 0.98)), 48.0),
            "warm_rim": True,
        },
    ]

    canvas = Image.new("RGB", (1920, 1080), (14, 16, 22))
    draw = ImageDraw.Draw(canvas)
    try:
        font_title = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 18)
        font_sub = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 13)
    except Exception:
        font_title = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    for col_i, sp in enumerate(specs):
        reset_scene()
        _setup_eevee_studio(panel_w, panel_h)
        bpy.ops.import_scene.gltf(filepath=str(sp["glb"]))
        _strip_imported_vc_multiply()
        _add_studio_floor()
        _add_studio_lights(Vector((0.0, 0.0, 1.15)), warm_rim=sp["warm_rim"])

        p_head = TMP_DIR / f"audit_{sp['key']}_head.png"
        p_full = TMP_DIR / f"audit_{sp['key']}_full.png"
        _render_view(*sp["head_cam"], p_head)
        _render_view(*sp["full_cam"], p_full)

        im_head = Image.open(p_head).convert("RGB")
        im_full = Image.open(p_full).convert("RGB")

        # Optional Rear-3/4 verification inset (Huyang folded workshop arms / Darth Jar Jar sweeping haillu ears!)
        if sp["rear_inset"] is not None:
            bpy.context.scene.render.resolution_x = 188
            bpy.context.scene.render.resolution_y = 188
            p_rear = TMP_DIR / f"audit_{sp['key']}_rear.png"
            _render_view(*sp["rear_inset"], p_rear)
            im_rear = Image.open(p_rear).convert("RGB")
            ix0 = panel_w - 196
            iy0 = panel_h - 196
            im_head.paste(im_rear, (ix0, iy0))
            hd = ImageDraw.Draw(im_head)
            hd.rectangle([ix0 - 1, iy0 - 1, ix0 + 189, iy0 + 189], outline=(220, 180, 95), width=2)
            hd.rectangle([ix0, iy0 + 170, ix0 + 188, iy0 + 188], fill=(15, 18, 24))
            inset_lbl = "REAR: WORKSHOP ARMS" if sp["key"] == "huyang" else "REAR: HAILLU EARS"
            hd.text((ix0 + 10, iy0 + 172), inset_lbl, fill=(240, 215, 130), font=font_sub)

        x0 = col_i * panel_w
        canvas.paste(im_head, (x0, 0))
        canvas.paste(im_full, (x0, panel_h))

        # Clean header banner & footer metrics bar
        st = stats_map.get(sp["key"]) or verify_glb(sp["glb"])
        draw.rectangle([x0, 0, x0 + panel_w, 30], fill=(12, 15, 22))
        draw.text((x0 + 10, 5), sp["title"], fill=(242, 238, 226), font=font_title)

        foot = f"{st['name']} | {st['size_mb']:.2f} MB | {st['tris']:,} tris | {st['bones']} bones"
        draw.rectangle([x0, 1054, x0 + panel_w, 1080], fill=(12, 15, 22))
        draw.text((x0 + 10, 1059), foot, fill=(175, 205, 235), font=font_sub)

        # Panel divider lines
        draw.line([(x0, 0), (x0, 1080)], fill=(48, 56, 72), width=2)
        draw.line([(x0, panel_h), (x0 + panel_w, panel_h)], fill=(48, 56, 72), width=2)

    AUDIT_PNG.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(AUDIT_PNG, format="PNG", optimize=True)
    print(f"[AUDIT SAVED] {AUDIT_PNG} ({AUDIT_PNG.stat().st_size / 1024:.0f} KB)")
    return AUDIT_PNG


# ==============================================================================
# CLI ENTRYPOINT
# ==============================================================================


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Build Order 66 v3.0.0 Campaign Characters")
    ap.add_argument(
        "--only",
        choices=("all", "huyang", "mace", "mace_one_arm", "jarjar", "render"),
        default="all",
    )
    return ap.parse_args(argv)


def main() -> None:
    t0 = time.time()
    args = parse_args()
    stats_map: dict[str, dict] = {}
    try:
        if args.only in ("all", "huyang"):
            stats_map["huyang"] = build_huyang()
        if args.only in ("all", "mace"):
            stats_map["mace_windu"] = build_mace_windu(one_arm=False)
        if args.only in ("all", "mace_one_arm"):
            stats_map["mace_windu_one_arm"] = build_mace_windu(one_arm=True)
        if args.only in ("all", "jarjar"):
            stats_map["darth_jar_jar"] = build_darth_jar_jar()

        if args.only in ("all", "render"):
            render_audit_sheet(stats_map)

        print("\n" + "=" * 72)
        print(f"[ALL DONE] Completed in {time.time() - t0:.1f}s")
        for k, st in stats_map.items():
            print(
                f"  - {st['name']:26s}: {st['size_mb']:5.2f} MB | {st['tris']:6d} tris | "
                f"{st['verts']:6d} verts | {st['bones']} bones"
            )
        print("=" * 72)
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
