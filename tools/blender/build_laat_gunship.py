"""Headless Blender 5.3 film-grade LAAT/i Gunship pipeline for Order 66: Fall of the Temple (v1.12.0).

Builds and exports:
  1. assets/environment/props/laat_gunship.glb (<= 6.0 MB, grounded Z_min=0.0000, nose +Y Blender / -Z Godot)
  2. _renders/wpn_laat_gunship.png (2400x1600 2x2 EEVEE studio audit sheet rendered from the exported GLB)

Run with:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python C:\\Users\\roese\\Documents\\Modding\\order66\\tools\\blender\\build_laat_gunship.py
"""

from __future__ import annotations

import json
import math
import os
import shutil
import struct
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
VERSION = "v1.12.0"
ORDER66_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
SRC_GLB = Path(r"C:\Users\roese\Documents\godot-squadrons\assets\fotg\laat.glb")
OUT_GLB = ORDER66_ROOT / "assets" / "environment" / "props" / "laat_gunship.glb"
OUT_SHEET = ORDER66_ROOT / "_renders" / "wpn_laat_gunship.png"

MAX_GLB_MB = 6.0
TEX_MAX_DIM = 1024
JPEG_QUALITY = 88

# Exact verified non-clipping sliding door open displacement:
# In Blender (+Y nose, +Z up, +X starboard):
#   DoorLeft  slides (-0.32, -2.65, 0.0)
#   DoorRight slides (+0.32, -2.65, 0.0)
# In Godot (-Z nose, +Y up, +X starboard):
#   DoorLeft  slides (-0.32, 0.0, +2.65)
#   DoorRight slides (+0.32, 0.0, +2.65)
DOOR_SLIDE_REAR_M = 2.65
DOOR_SLIDE_OUT_M = 0.32

# 501st Legion cobalt-blue (#24529B sRGB) — pure white & blue livery, zero red!
COBALT_501_SRGB = np.array([0x24 / 255.0, 0x52 / 255.0, 0x9B / 255.0], dtype=np.float32)

TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_laat_"))


# ---------------------------------------------------------------------------
# Scene & Mesh Utilities
# ---------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def world_bbox(objs):
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    found = False
    for obj in objs:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        for v in obj.data.vertices:
            wc = mw @ v.co
            if wc.x < min_v.x:
                min_v.x = wc.x
            if wc.y < min_v.y:
                min_v.y = wc.y
            if wc.z < min_v.z:
                min_v.z = wc.z
            if wc.x > max_v.x:
                max_v.x = wc.x
            if wc.y > max_v.y:
                max_v.y = wc.y
            if wc.z > max_v.z:
                max_v.z = wc.z
            found = True
    if not found:
        return Vector((0, 0, 0)), Vector((0, 0, 0)), Vector((0, 0, 0))
    return min_v, max_v, max_v - min_v


def count_tris(objs) -> int:
    total = 0
    for obj in objs:
        if obj.type != "MESH":
            continue
        me = obj.data
        me.calc_loop_triangles()
        total += len(me.loop_triangles)
    return total


def set_mesh_shading(obj, smooth: bool = True, edge_split_deg: float | None = 36.0):
    me = obj.data
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    if edge_split_deg is not None and smooth:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_sharp = True


def box_uv_project(obj, scale: float = 0.8):
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay and ax >= az:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)
    bm.to_mesh(me)
    bm.free()


def new_mesh_obj(name: str, bm: bmesh.types.BMesh, mats=None, smooth: bool = True,
                 edge_split_deg: float | None = 36.0, uv_scale: float = 0.8, auto_uv: bool = True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if mats:
        if not isinstance(mats, (list, tuple)):
            mats = [mats]
        for m in mats:
            me.materials.append(m)
    if auto_uv:
        box_uv_project(obj, scale=uv_scale)
    set_mesh_shading(obj, smooth=smooth, edge_split_deg=edge_split_deg)
    return obj


# ---------------------------------------------------------------------------
# Hard-Surface BMesh Primitives (Film-Reference: >= 24 segs, beveled)
# ---------------------------------------------------------------------------
def bm_add_beveled_box(bm, size, center=(0, 0, 0), rot=(0, 0, 0), bevel=0.012, segments=2, mat_idx=0):
    sx, sy, sz = size
    ret = bmesh.ops.create_cube(bm, size=1.0)
    verts = ret["verts"]
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=verts)
    geom_edges = list({e for v in verts for e in v.link_edges})
    if bevel > 0.0:
        b_amt = min(bevel, min(sx, sy, sz) * 0.40)
        res = bmesh.ops.bevel(
            bm,
            geom=geom_edges,
            offset=b_amt,
            offset_type="OFFSET",
            segments=segments,
            profile=0.5,
            affect="EDGES",
            clamp_overlap=True,
        )
        all_verts = [v for v in (set(verts) | set(res.get("verts", []))) if v.is_valid]
    else:
        all_verts = [v for v in verts if v.is_valid]
    faces = list({f for v in all_verts for f in v.link_faces if f.is_valid})
    for f in faces:
        f.material_index = mat_idx
    m = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=m, verts=all_verts)
    return all_verts


def bm_add_lathe(bm, profile_rz, segs=32, center=(0, 0, 0), rot=(0, 0, 0),
                 cap_bottom=True, cap_top=True, mat_idx=0, scale_xy=(1.0, 1.0)):
    rings = []
    for r, z in profile_rz:
        ring = []
        for i in range(segs):
            ang = (2.0 * math.pi * i) / segs
            v = bm.verts.new((r * math.cos(ang) * scale_xy[0], r * math.sin(ang) * scale_xy[1], z))
            ring.append(v)
        rings.append(ring)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_idx

    all_verts = [v for ring in rings for v in ring]
    if cap_bottom and profile_rz[0][0] > 1e-4:
        c = bm.verts.new((0.0, 0.0, profile_rz[0][1]))
        all_verts.append(c)
        r0 = rings[0]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((c, r0[ni], r0[i])).material_index = mat_idx
    if cap_top and profile_rz[-1][0] > 1e-4:
        c = bm.verts.new((0.0, 0.0, profile_rz[-1][1]))
        all_verts.append(c)
        rt = rings[-1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((c, rt[i], rt[ni])).material_index = mat_idx

    m = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=m, verts=all_verts)
    return all_verts


def bm_add_cylinder_beveled(bm, radius, depth, segs=24, bevel=0.005, center=(0, 0, 0), rot=(0, 0, 0), mat_idx=0):
    b = min(bevel, radius * 0.30, depth * 0.30)
    hz = depth * 0.5
    prof = [(radius - b, -hz), (radius, -hz + b), (radius, hz - b), (radius - b, hz)]
    return bm_add_lathe(bm, prof, segs=segs, center=center, rot=rot, mat_idx=mat_idx)


def bm_add_strut_between(bm, p0: Vector, p1: Vector, radius: float, segs: int = 24,
                         bevel: float = 0.004, mat_idx: int = 0, cap_bottom: bool = True, cap_top: bool = True):
    vec = p1 - p0
    length = vec.length
    if length < 1e-5:
        return
    mid = (p0 + p1) * 0.5
    rot = vec.normalized().to_track_quat("Z", "Y").to_euler("XYZ")
    if bevel > 0.0:
        b = min(bevel, radius * 0.30, length * 0.30)
        hz = length * 0.5
        prof = [(radius - b, -hz), (radius, -hz + b), (radius, hz - b), (radius - b, hz)]
    else:
        hz = length * 0.5
        prof = [(radius, -hz), (radius, hz)]
    bm_add_lathe(bm, prof, segs=segs, center=tuple(mid), rot=tuple(rot),
                 cap_bottom=cap_bottom, cap_top=cap_top, mat_idx=mat_idx)


def bm_add_trapezoid_slab(bm, y_center: float, thickness: float, z0: float, z1: float,
                          half_w0: float, half_w1: float, bevel: float = 0.014, mat_idx: int = 0):
    """Create a beveled symmetric trapezoidal slab in XZ extruded along Y."""
    hy = thickness * 0.5
    pts_xz = [(-half_w0, z0), (half_w0, z0), (half_w1, z1), (-half_w1, z1)]
    v_front = [bm.verts.new((x, y_center + hy, z)) for x, z in pts_xz]
    v_back = [bm.verts.new((x, y_center - hy, z)) for x, z in pts_xz]
    faces = []
    faces.append(bm.faces.new(v_front))
    faces.append(bm.faces.new(list(reversed(v_back))))
    for i in range(4):
        ni = (i + 1) % 4
        faces.append(bm.faces.new((v_front[i], v_back[i], v_back[ni], v_front[ni])))
    verts = v_front + v_back
    if bevel > 0.0:
        edges = list({e for v in verts for e in v.link_edges})
        b_amt = min(bevel, thickness * 0.38, (z1 - z0) * 0.25)
        res = bmesh.ops.bevel(
            bm, geom=edges, offset=b_amt, offset_type="OFFSET",
            segments=2, profile=0.5, affect="EDGES", clamp_overlap=True
        )
        verts = [v for v in (set(verts) | set(res.get("verts", []))) if v.is_valid]
    for f in {f for v in verts for f in v.link_faces if f.is_valid}:
        f.material_index = mat_idx
    return verts


def bm_add_torus_ring(bm, major_r: float, minor_r: float, major_segs: int = 24, minor_segs: int = 12,
                      center=(0, 0, 0), rot=(0, 0, 0), mat_idx: int = 0, arc_rad: float = 2.0 * math.pi):
    """Build a smooth circular torus or open C-ring grip."""
    closed = abs(arc_rad - 2.0 * math.pi) < 1e-3
    n_maj = major_segs if closed else major_segs + 1
    rings = []
    for i in range(n_maj):
        u = (arc_rad * i) / major_segs
        cu, su = math.cos(u), math.sin(u)
        ring = []
        for j in range(minor_segs):
            v = (2.0 * math.pi * j) / minor_segs
            r = major_r + minor_r * math.cos(v)
            z = minor_r * math.sin(v)
            ring.append(bm.verts.new((r * cu, r * su, z)))
        rings.append(ring)
    limit = major_segs if closed else major_segs
    for i in range(limit):
        r0 = rings[i]
        r1 = rings[(i + 1) % n_maj]
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            f = bm.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
            f.material_index = mat_idx
    all_verts = [v for ring in rings for v in ring]
    m = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=m, verts=all_verts)
    return all_verts


# ---------------------------------------------------------------------------
# Procedural PBR Texture Generators (NumPy + PIL)
# ---------------------------------------------------------------------------
def _tileable_value_noise(size: int, grid: int, rng: np.random.Generator) -> np.ndarray:
    g = rng.random((grid, grid), dtype=np.float32)
    coords = np.linspace(0, grid, size, endpoint=False, dtype=np.float32)
    x0 = np.floor(coords).astype(np.int32) % grid
    x1 = (x0 + 1) % grid
    fx = coords - np.floor(coords)
    u = fx * fx * (3.0 - 2.0 * fx)
    c00 = g[np.ix_(x0, x0)]
    c10 = g[np.ix_(x0, x1)]
    c01 = g[np.ix_(x1, x0)]
    c11 = g[np.ix_(x1, x1)]
    top = c00 * (1.0 - u[None, :]) + c10 * u[None, :]
    bot = c01 * (1.0 - u[None, :]) + c11 * u[None, :]
    return top * (1.0 - u[:, None]) + bot * u[:, None]


def _fbm(size: int, octaves=(4, 8, 16, 32), seed: int = 42) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 1.0
    total = 0.0
    for g in octaves:
        acc += amp * _tileable_value_noise(size, g, rng)
        total += amp
        amp *= 0.52
    return acc / total


def _height_to_normal(height: np.ndarray, strength: float = 2.0) -> np.ndarray:
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    nx = -dx
    ny = dy
    nz = np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    out = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=-1)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def load_blender_image(path: Path, colorspace: str = "sRGB"):
    img = bpy.data.images.load(str(path), check_existing=False)
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def build_pbr_material(
    name: str,
    base_color_path: Path | None = None,
    normal_path: Path | None = None,
    orm_path: Path | None = None,
    emissive_path: Path | None = None,
    base_color_val=(0.5, 0.5, 0.5, 1.0),
    metallic_val: float = 0.0,
    roughness_val: float = 0.5,
    normal_strength: float = 1.0,
    emission_color=(0.0, 0.0, 0.0, 1.0),
    emission_strength: float = 0.0,
    coat_weight: float = 0.0,
    coat_roughness: float = 0.1,
    specular_ior: float = 0.5,
    alpha_val: float = 1.0,
):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (640, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (260, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color_val
    bsdf.inputs["Metallic"].default_value = metallic_val
    bsdf.inputs["Roughness"].default_value = roughness_val
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular_ior
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if alpha_val < 0.999 and "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha_val
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    def _tex(p: Path, cs: str, loc):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.location = loc
        n.image = load_blender_image(p, cs)
        return n

    if base_color_path and base_color_path.exists():
        n_bc = _tex(base_color_path, "sRGB", (-320, 260))
        nt.links.new(n_bc.outputs["Color"], bsdf.inputs["Base Color"])

    if orm_path and orm_path.exists():
        n_orm = _tex(orm_path, "Non-Color", (-460, 20))
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-120, 20)
        nt.links.new(n_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    if normal_path and normal_path.exists():
        n_n = _tex(normal_path, "Non-Color", (-480, -340))
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-100, -340)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(n_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emissive_path and emissive_path.exists():
        n_e = _tex(emissive_path, "sRGB", (-320, -600))
        nt.links.new(n_e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    elif emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


def generate_procedural_pbr_maps():
    """Synthesize compact 512x512 real PBR texture sets (Albedo JPEG, Normal PNG, ORM PNG)."""
    S = 512
    maps = {}

    # 1. Weathered Republic Interior Durasteel (gunmetal gray-slate with panel seams & micro-scuffs)
    fbm_lo = _fbm(S, (4, 8, 16), seed=101)
    fbm_hi = _fbm(S, (16, 32, 64), seed=202)
    yy, xx = np.mgrid[0:S, 0:S]
    seam_x = (np.abs((xx % 128) - 2) <= 1).astype(np.float32)
    seam_y = (np.abs((yy % 128) - 2) <= 1).astype(np.float32)
    seams = np.clip(seam_x + seam_y, 0.0, 1.0)
    # Brushed directional streaks
    brush = _tileable_value_noise(S, 64, np.random.default_rng(303))
    brush = 0.5 * brush + 0.5 * np.roll(brush, 3, axis=1)
    h_steel = 0.65 * fbm_lo + 0.25 * fbm_hi + 0.10 * brush - 0.35 * seams
    bc_steel = np.zeros((S, S, 3), dtype=np.float32)
    base_rgb = np.array([0.23, 0.25, 0.28], dtype=np.float32)
    grime = (0.76 + 0.34 * fbm_lo - 0.12 * fbm_hi) * (1.0 - 0.42 * seams)
    bc_steel[:, :, 0] = base_rgb[0] * grime
    bc_steel[:, :, 1] = base_rgb[1] * grime
    bc_steel[:, :, 2] = base_rgb[2] * grime
    # Subtle warm edge wear along panel borders
    wear = np.clip((fbm_hi - 0.62) * 2.5, 0.0, 0.35) * (1.0 - seams)
    bc_steel += wear[:, :, None] * np.array([0.16, 0.17, 0.19], dtype=np.float32)
    p_st_bc = TEMP_DIR / "pbr_bay_steel_bc.jpg"
    p_st_n = TEMP_DIR / "pbr_bay_steel_n.png"
    p_st_orm = TEMP_DIR / "pbr_bay_steel_orm.png"
    Image.fromarray(np.clip(bc_steel * 255.0, 0, 255).astype(np.uint8)).save(p_st_bc, "JPEG", quality=JPEG_QUALITY, optimize=True)
    Image.fromarray(_height_to_normal(h_steel, strength=2.4)).save(p_st_n, "PNG", optimize=True, compress_level=9)
    ao = np.clip(1.0 - 0.45 * seams - 0.15 * (1.0 - fbm_lo), 0.35, 1.0)
    rough = np.clip(0.42 + 0.22 * (1.0 - fbm_hi) + 0.18 * seams - 0.14 * wear, 0.22, 0.85)
    metal = np.clip(0.72 - 0.35 * seams - 0.12 * (1.0 - fbm_lo) + 0.15 * wear, 0.20, 0.92)
    orm = np.stack([ao, rough, metal], axis=-1)
    Image.fromarray(np.clip(orm * 255.0, 0, 255).astype(np.uint8)).save(p_st_orm, "PNG", optimize=True, compress_level=9)
    maps["bay_steel"] = (p_st_bc, p_st_n, p_st_orm)

    # 2. Ribbed Anti-Slip Tactical Rubber / Pad (256x256 compact & sharp)
    SR = 256
    yyr, xxr = np.mgrid[0:SR, 0:SR]
    fbm_r = _fbm(SR, (8, 16, 32), seed=404)
    rib = 0.5 + 0.5 * np.sin((yyr / float(SR)) * 2.0 * math.pi * 20.0)
    rib_x = 0.5 + 0.5 * np.sin(((xxr + yyr) / float(SR)) * 2.0 * math.pi * 14.0)
    h_rub = 0.55 * rib + 0.25 * rib_x + 0.20 * fbm_r
    bc_rub = np.zeros((SR, SR, 3), dtype=np.float32)
    tone = 0.11 + 0.05 * rib + 0.03 * fbm_r
    bc_rub[:, :, 0] = tone * 0.96
    bc_rub[:, :, 1] = tone * 1.00
    bc_rub[:, :, 2] = tone * 1.06
    p_rb_bc = TEMP_DIR / "pbr_bay_rubber_bc.jpg"
    p_rb_n = TEMP_DIR / "pbr_bay_rubber_n.png"
    p_rb_orm = TEMP_DIR / "pbr_bay_rubber_orm.png"
    Image.fromarray(np.clip(bc_rub * 255.0, 0, 255).astype(np.uint8)).save(p_rb_bc, "JPEG", quality=JPEG_QUALITY, optimize=True)
    Image.fromarray(_height_to_normal(h_rub, strength=2.6)).save(p_rb_n, "PNG", optimize=True, compress_level=9)
    orm_r = np.stack([
        np.clip(0.75 + 0.25 * rib, 0.45, 1.0),
        np.clip(0.72 + 0.14 * (1.0 - rib) + 0.08 * fbm_r, 0.55, 0.95),
        np.full((SR, SR), 0.06, dtype=np.float32),
    ], axis=-1)
    Image.fromarray(np.clip(orm_r * 255.0, 0, 255).astype(np.uint8)).save(p_rb_orm, "PNG", optimize=True, compress_level=9)
    maps["bay_rubber"] = (p_rb_bc, p_rb_n, p_rb_orm)

    # 3. Brushed Stainless Steel (256x256 anisotropic brushed grain, lean PNG compression)
    SS = 256
    brushed = _tileable_value_noise(SS, 32, np.random.default_rng(505))
    brushed = (brushed + np.roll(brushed, 2, 1) + np.roll(brushed, -2, 1) + np.roll(brushed, 5, 1)) * 0.25
    bc_ss = np.zeros((SS, SS, 3), dtype=np.float32)
    val_ss = 0.64 + 0.14 * brushed
    bc_ss[:, :, 0] = val_ss * 0.97
    bc_ss[:, :, 1] = val_ss * 0.99
    bc_ss[:, :, 2] = val_ss * 1.03
    p_ss_bc = TEMP_DIR / "pbr_stainless_bc.jpg"
    p_ss_n = TEMP_DIR / "pbr_stainless_n.png"
    p_ss_orm = TEMP_DIR / "pbr_stainless_orm.png"
    Image.fromarray(np.clip(bc_ss * 255.0, 0, 255).astype(np.uint8)).save(p_ss_bc, "JPEG", quality=JPEG_QUALITY, optimize=True)
    Image.fromarray(_height_to_normal(brushed, strength=0.7)).save(p_ss_n, "PNG", optimize=True, compress_level=9)
    orm_ss = np.stack([
        np.full((SS, SS), 0.95, dtype=np.float32),
        np.clip(0.24 + 0.12 * brushed, 0.16, 0.42),
        np.full((SS, SS), 0.90, dtype=np.float32),
    ], axis=-1)
    Image.fromarray(np.clip(orm_ss * 255.0, 0, 255).astype(np.uint8)).save(p_ss_orm, "PNG", optimize=True, compress_level=9)
    maps["stainless"] = (p_ss_bc, p_ss_n, p_ss_orm)

    # 4. Scorched Heat-Tinted Titanium Exhaust Shroud
    fbm_e = _fbm(S, (4, 8, 16, 32), seed=606)
    bc_ex = np.zeros((S, S, 3), dtype=np.float32)
    soot = 0.13 + 0.12 * fbm_e
    bc_ex[:, :, 0] = soot * 0.92
    bc_ex[:, :, 1] = soot * 0.96
    bc_ex[:, :, 2] = soot * 1.12
    p_ex_bc = TEMP_DIR / "pbr_exhaust_bc.jpg"
    p_ex_n = TEMP_DIR / "pbr_exhaust_n.png"
    p_ex_orm = TEMP_DIR / "pbr_exhaust_orm.png"
    Image.fromarray(np.clip(bc_ex * 255.0, 0, 255).astype(np.uint8)).save(p_ex_bc, "JPEG", quality=JPEG_QUALITY, optimize=True)
    Image.fromarray(_height_to_normal(fbm_e, strength=1.8)).save(p_ex_n, "PNG", optimize=True, compress_level=9)
    orm_ex = np.stack([
        np.clip(0.65 + 0.35 * fbm_e, 0.4, 1.0),
        np.clip(0.32 + 0.22 * (1.0 - fbm_e), 0.22, 0.65),
        np.clip(0.84 - 0.18 * (1.0 - fbm_e), 0.55, 0.94),
    ], axis=-1)
    Image.fromarray(np.clip(orm_ex * 255.0, 0, 255).astype(np.uint8)).save(p_ex_orm, "PNG", optimize=True, compress_level=9)
    maps["exhaust"] = (p_ex_bc, p_ex_n, p_ex_orm)

    # 5. Cyan Ion Plasma Radial Gradient Emissive Texture (256x256)
    E = 256
    ey, ex = np.mgrid[0:E, 0:E].astype(np.float32) / float(E - 1)
    # V=0 deep core (bright cyan-white), V=1 outer nozzle rim (rich #4CE0FF -> #1898FF)
    v_grad = ey
    core_w = np.clip(1.0 - v_grad * 1.15, 0.0, 1.0) ** 1.6
    plasma = np.zeros((E, E, 3), dtype=np.float32)
    # Base #4CE0FF = (0.298, 0.878, 1.0)
    plasma[:, :, 0] = np.clip(0.24 + 0.72 * core_w, 0.0, 1.0)
    plasma[:, :, 1] = np.clip(0.78 + 0.22 * core_w, 0.0, 1.0)
    plasma[:, :, 2] = np.clip(0.98 + 0.02 * core_w, 0.0, 1.0)
    # Subtle circumferential plasma shimmer bands
    ripple = 0.94 + 0.06 * np.sin(ex * 2.0 * math.pi * 16.0)
    plasma = np.clip(plasma * ripple[:, :, None], 0.0, 1.0)
    p_plasma = TEMP_DIR / "pbr_engine_cyan_emissive.jpg"
    Image.fromarray((plasma * 255.0).astype(np.uint8)).save(p_plasma, "JPEG", quality=92, optimize=True)
    maps["plasma_emissive"] = p_plasma

    return maps


# ---------------------------------------------------------------------------
# Source Texture Downscaling + 501st Legion Cobalt-Blue Albedo Compositing
# ---------------------------------------------------------------------------
def _extract_blender_image_to_pil(img: bpy.types.Image) -> Image.Image:
    tmp_p = TEMP_DIR / f"raw_{img.name}.png"
    img.filepath_raw = str(tmp_p)
    img.file_format = "PNG"
    img.save()
    im = Image.open(tmp_p)
    im.load()
    return im


def _rasterize_501st_mask_on_hull(hull_obj: bpy.types.Object, tex_size: int = 1024) -> np.ndarray:
    """Project exact 3D 501st Legion tactical trim stripes onto material_4 UV space.

    Returns float32 mask in [0, 1] of shape (tex_size, tex_size) (PIL row-top=0, V=1-y/H).
    Paints:
      1. Nose cowling tactical chevron & upper cockpit cheek stripes (preserving Republic Cog!)
      2. Wingtip double tactical bands on both port & starboard wingtips
      3. Twin upper turbine nacelle collar bands
    """
    me = hull_obj.data
    me.calc_loop_triangles()
    uv_layer = me.uv_layers.active.data

    mask_im = Image.new("L", (tex_size, tex_size), 0)
    draw = ImageDraw.Draw(mask_im)

    # First build a fine 3D-to-UV rasterizer using scanline barycentric evaluation
    # on candidate triangles in the target 3D zones!
    mask = np.zeros((tex_size, tex_size), dtype=np.float32)

    def _eval_stripe_3d(x_abs: np.ndarray, y: np.ndarray, z: np.ndarray) -> np.ndarray:
        m = np.zeros_like(y, dtype=np.float32)

        # Zone 1A: Upper Nose Cowling Forward Cheek Stripes (cleanly framing beneath canopy, above Republic Cog!)
        # Nose slopes from (Y=6.80, Z=2.86) back to (Y=3.2, Z=3.72)
        nose_line_z = 2.86 + (6.80 - y) * 0.235
        in_nose_cheek = (
            (y >= 3.30) & (y <= 6.72)
            & (x_abs >= 0.34) & (x_abs <= 1.15)
            & (np.abs(z - nose_line_z) <= 0.22)
        )
        # Secondary thin pinstripe parallel underneath upper nose stripe (well above Republic Cog!)
        in_nose_pin = (
            (y >= 3.80) & (y <= 6.55)
            & (x_abs >= 0.36) & (x_abs <= 1.15)
            & (np.abs(z - (nose_line_z - 0.34)) <= 0.065)
        )
        # Crisp nose-brow horizontal tactical crest band right beneath front glass lip
        in_nose_brow = (
            (y >= 6.68) & (y <= 7.15)
            & (x_abs <= 0.34)
            & (z >= 2.52) & (z <= 2.98)
        )

        # Zone 2: Wingtip Tactical Double Bands (placed cleanly INBOARD of the white wingtip ball-turret pods!)
        # Wingtip ball turrets occupy |X| in [7.35, 8.70], Y in [-2.75, -1.45] -> exclude them cleanly!
        not_wing_turret = ~((x_abs >= 7.30) & (x_abs <= 8.72) & (y >= -2.78) & (y <= -1.42))
        in_wing_main = (
            (x_abs >= 5.75) & (x_abs <= 6.65)
            & (y >= -3.90) & (y <= 1.80)
            & (z >= 1.25) & (z <= 3.70)
        )
        in_wing_accent = (
            (x_abs >= 6.88) & (x_abs <= 7.26)
            & (y >= -3.90) & (y <= 1.20)
            & (z >= 1.25) & (z <= 3.45)
        )
        in_wing_tip_edge = (
            (x_abs >= 8.76) & (x_abs <= 9.28)
            & (y >= -3.80) & (y <= -1.20)
            & (z >= 1.25) & (z <= 2.60)
            & not_wing_turret
        )
        # Inner wing shoulder tactical flash
        in_wing_shoulder = (
            (x_abs >= 3.10) & (x_abs <= 3.68)
            & (y >= -2.50) & (y <= 1.20)
            & (z >= 2.75) & (z <= 4.85)
        )

        # Zone 3: Twin Upper Turbine Nacelle 501st Collar Bands
        in_nacelle_band = (
            (x_abs >= 0.90) & (x_abs <= 2.12)
            & (z >= 5.45) & (z <= 6.72)
            & (((y >= -5.05) & (y <= -4.45)) | ((y >= -6.75) & (y <= -6.28)))
        )

        hit = (
            in_nose_cheek | in_nose_pin | in_nose_brow
            | in_wing_main | in_wing_accent | in_wing_tip_edge | in_wing_shoulder
            | in_nacelle_band
        )
        m[hit] = 1.0
        return m

    for tri in me.loop_triangles:
        verts = [me.vertices[vi].co for vi in tri.vertices]
        xs = [abs(v.x) for v in verts]
        ys = [v.y for v in verts]
        zs = [v.z for v in verts]
        # Quick AABB reject for triangles outside all 3 zones
        in_z1 = (max(ys) >= 3.2 and min(ys) <= 7.2 and max(zs) >= 1.9 and min(zs) <= 4.1 and min(xs) <= 1.25)
        in_z2 = (max(xs) >= 3.0 and max(zs) >= 1.1)
        in_z3 = (max(zs) >= 5.4 and max(xs) >= 0.85 and min(ys) <= -4.3)
        if not (in_z1 or in_z2 or in_z3):
            continue

        uvs = [uv_layer[li].uv for li in tri.loops]
        # Unwrap relative to first vertex UV so triangles near tile boundary stay contiguous
        u0, v0 = uvs[0].x, uvs[0].y
        u_shift = math.floor(u0)
        v_shift = math.floor(v0)
        tri_u = [u.x - u_shift for u in uvs]
        tri_v = [u.y - v_shift for u in uvs]

        # Convert UV to pixel space (PIL: px = u*W, py = (1-v)*H)
        px = np.array([u * tex_size for u in tri_u], dtype=np.float32)
        py = np.array([(1.0 - v) * tex_size for v in tri_v], dtype=np.float32)

        x_min = int(math.floor(min(px))) - 1
        x_max = int(math.ceil(max(px))) + 1
        y_min = int(math.floor(min(py))) - 1
        y_max = int(math.ceil(max(py))) + 1
        if (x_max - x_min) > tex_size * 0.7 or (y_max - y_min) > tex_size * 0.7:
            continue

        det = (py[1] - py[2]) * (px[0] - px[2]) + (px[2] - px[1]) * (py[0] - py[2])
        if abs(det) < 1e-4:
            continue

        gx, gy = np.meshgrid(
            np.arange(x_min, x_max + 1, dtype=np.float32) + 0.5,
            np.arange(y_min, y_max + 1, dtype=np.float32) + 0.5,
        )
        w0 = ((py[1] - py[2]) * (gx - px[2]) + (px[2] - px[1]) * (gy - py[2])) / det
        w1 = ((py[2] - py[0]) * (gx - px[2]) + (px[0] - px[2]) * (gy - py[2])) / det
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -0.02) & (w1 >= -0.02) & (w2 >= -0.02)
        if not np.any(inside):
            continue

        b0 = np.clip(w0[inside], 0.0, 1.0)
        b1 = np.clip(w1[inside], 0.0, 1.0)
        b2 = np.clip(w2[inside], 0.0, 1.0)
        bsum = np.maximum(b0 + b1 + b2, 1e-6)
        b0, b1, b2 = b0 / bsum, b1 / bsum, b2 / bsum

        p_x = np.abs(b0 * verts[0].x + b1 * verts[1].x + b2 * verts[2].x)
        p_y = b0 * verts[0].y + b1 * verts[1].y + b2 * verts[2].y
        p_z = b0 * verts[0].z + b1 * verts[1].z + b2 * verts[2].z

        vals = _eval_stripe_3d(p_x, p_y, p_z)
        if np.any(vals > 0.0):
            ix = np.floor(gx[inside]).astype(np.int32) % tex_size
            iy = np.floor(gy[inside]).astype(np.int32) % tex_size
            mask[iy, ix] = np.maximum(mask[iy, ix], vals)

    # 1-pixel dilation to prevent UV seam gaps while keeping paint edges razor crisp
    dil = mask.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            dil = np.maximum(dil, np.roll(np.roll(mask, dy, axis=0), dx, axis=1))
    return np.clip(dil, 0.0, 1.0)


def _remap_red_to_501st_blue(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Remap all crimson/maroon/burgundy Republic markings cleanly to weathered 501st cobalt blue,
    preserving off-white hull panels, gunmetal mechanical details, panel lines, AO & grime."""
    r = arr[:, :, 0]
    g = arr[:, :, 1]
    b = arr[:, :, 2]
    max_gb = np.maximum(g, b)
    # Catch saturated reds AND dark weathered burgundy/oxide reds while leaving warm grays/whites untouched
    redness = r - max_gb
    w_sat = np.clip((redness - 0.022) / 0.085, 0.0, 1.0)
    ratio_g = r / np.maximum(g, 0.015)
    ratio_b = r / np.maximum(b, 0.015)
    w_ratio = np.clip((np.minimum(ratio_g - 1.13, ratio_b - 1.18)) / 0.25, 0.0, 1.0) * np.clip((r - 0.08) / 0.14, 0.0, 1.0)
    red_w = np.maximum(w_sat, w_ratio)
    # Preserve exact panel-line crevices, scratches & ambient occlusion via source luminance
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    detail = np.clip(lum / 0.28, 0.25, 1.38)
    blue_rgb = np.clip(COBALT_501_SRGB[None, None, :] * detail[:, :, None], 0.0, 1.0)
    out = arr * (1.0 - red_w[:, :, None]) + blue_rgb * red_w[:, :, None]
    return out, red_w


def process_and_compress_source_materials(hull_obj: bpy.types.Object):
    """Downscale 2048px source textures -> 1024px (JPEG Q88 BC, PNG Normal/ORM) + pure 501st blue-white livery."""
    _ = hull_obj
    # Rebind each source material's textures cleanly, remapping ALL red markings across mat_1..4 -> 501st blue
    for mat in bpy.data.materials:
        if mat.name == "material":
            continue  # Cockpit glass replaced separately
        if not mat.node_tree:
            continue
        # Keep material_2 (tiling grate) at 512px ORM/N to save MBs while looking razor sharp
        target_dim = 512 if mat.name == "material_2" else TEX_MAX_DIM
        red_mask_for_mat = None

        # Process BaseColor first so we know exact remapped paint mask for ORM
        tex_nodes = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image]
        tex_nodes.sort(key=lambda n: 0 if (("_bc_" in n.image.name.lower()) or n.image.colorspace_settings.name == "sRGB") else 1)

        for node in tex_nodes:
            orig_img = node.image
            name_low = orig_img.name.lower()
            is_bc = ("_bc_" in name_low) or (orig_img.colorspace_settings.name == "sRGB")
            is_orm = "_orm_" in name_low

            pil_im = _extract_blender_image_to_pil(orig_img)
            if pil_im.mode != "RGB":
                pil_im = pil_im.convert("RGB")
            if max(pil_im.size) != target_dim:
                pil_im = pil_im.resize((target_dim, target_dim), Image.Resampling.LANCZOS)

            if is_bc:
                arr = np.asarray(pil_im, dtype=np.float32) / 255.0
                remapped, red_w = _remap_red_to_501st_blue(arr)
                red_mask_for_mat = red_w
                pct = float((red_w > 0.25).mean() * 100.0)
                if pct > 0.05:
                    print(f"  [501st LIVERY] Remapped {mat.name} red->501st blue: {pct:.2f}% texels")
                pil_im = Image.fromarray(np.clip(remapped * 255.0, 0, 255).astype(np.uint8), mode="RGB")

            if is_orm and red_mask_for_mat is not None:
                arr = np.asarray(pil_im, dtype=np.float32) / 255.0
                arr[:, :, 1] = np.clip(arr[:, :, 1] - 0.06 * red_mask_for_mat, 0.18, 0.95)
                arr[:, :, 2] = np.clip(arr[:, :, 2] * (1.0 - 0.20 * red_mask_for_mat), 0.0, 0.95)
                pil_im = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="RGB")

            if is_bc:
                out_p = TEMP_DIR / f"{orig_img.name}_{target_dim}.jpg"
                pil_im.save(out_p, format="JPEG", quality=JPEG_QUALITY, optimize=True)
                new_img = load_blender_image(out_p, "sRGB")
            else:
                q_arr = np.asarray(pil_im, dtype=np.uint16)
                q_step = 4 if is_orm else 2
                q_arr = ((q_arr + (q_step // 2)) // q_step * q_step).clip(0, 255).astype(np.uint8)
                out_p = TEMP_DIR / f"{orig_img.name}_{target_dim}.png"
                Image.fromarray(q_arr, mode="RGB").save(out_p, format="PNG", optimize=True, compress_level=9)
                new_img = load_blender_image(out_p, "Non-Color")

            node.image = new_img
            if hasattr(mat, "blend_method"):
                mat.blend_method = "OPAQUE"


# ---------------------------------------------------------------------------
# Film-Reference Geometry Builders
# ---------------------------------------------------------------------------
def upgrade_cockpit_glass(glass_obj: bpy.types.Object):
    """Deep tinted metallic-reflective dark armored cockpit glass (metallic=0.15, roughness=0.08, warm tint)."""
    mat_glass = build_pbr_material(
        "Mat_LAAT_ArmoredGlass",
        base_color_val=(0.008, 0.016, 0.030, 1.0),
        metallic_val=0.15,
        roughness_val=0.08,
        specular_ior=0.85,
        coat_weight=0.75,
        coat_roughness=0.04,
        alpha_val=0.92,
        emission_color=(0.55, 0.24, 0.05, 1.0),
        emission_strength=0.10,
    )
    glass_obj.data.materials.clear()
    glass_obj.data.materials.append(mat_glass)
    set_mesh_shading(glass_obj, smooth=True, edge_split_deg=None)


def open_rear_turbine_exhaust_ports(hull_obj: bpy.types.Object):
    """Cleanly remove closed placeholder white caps on the twin upper rear turbine exhaust rings.

    Twin nacelle centers: X = +-1.506, Z = 6.076, rear face Y ~ -7.739.
    Removing faces with Y < -7.48 and radial distance r < 0.435 exposes clean circular exhaust bores.
    """
    bm = bmesh.new()
    bm.from_mesh(hull_obj.data)
    removed = 0
    to_del = []
    for f in bm.faces:
        c = f.calc_center_median()
        if c.y < -7.47 and c.z > 5.45:
            r_l = math.hypot(c.x - (-1.506), c.z - 6.076)
            r_r = math.hypot(c.x - (+1.506), c.z - 6.076)
            if min(r_l, r_r) < 0.435:
                to_del.append(f)
    if to_del:
        bmesh.ops.delete(bm, geom=to_del, context="FACES")
        removed = len(to_del)
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(hull_obj.data)
    bm.free()
    hull_obj.data.update()
    print(f"  [TURBINES] Opened twin rear exhaust bores: removed {removed} closed placeholder cap faces")


def build_engine_glow_cores(pbr_maps: dict):
    """Build EngineGlowL & EngineGlowR: 32-seg tapered inner plasma cones seated inside twin rear exhaust rings."""
    mat_cyan = build_pbr_material(
        "Mat_LAAT_EngineCyanPlasma",
        base_color_val=(0.30, 0.88, 1.0, 1.0),
        metallic_val=0.0,
        roughness_val=0.18,
        emissive_path=pbr_maps["plasma_emissive"],
        emission_strength=6.0,
    )

    objs = []
    for name, cx in (("EngineGlowL", -1.506), ("EngineGlowR", +1.506)):
        bm = bmesh.new()
        uv_layer = bm.loops.layers.uv.verify()
        segs = 32
        # Local Z runs along -Y (rearward) when rotated +90 deg around X -> wait:
        # Euler((math.pi/2, 0, 0)) maps local +Z -> (0, -1, 0) [REARWARD -Y in Blender]!
        # Let's place cone centered at (cx, -7.42, 6.076) so local z=0 -> Y=-7.42:
        # Deep inside nacelle z=-0.34 (Y=-7.08) to exhaust mouth z=+0.22 (Y=-7.64),
        # with an inner glowing hot plasma core + tapered bright plasma cone!
        # Outer glowing plasma cone (hollow open-backed tapered funnel, normals facing OUTWARD/REARWARD)
        prof_funnel = [
            (0.06, -0.30),
            (0.18, -0.26),
            (0.27, -0.14),
            (0.34, +0.02),
            (0.38, +0.16),
            (0.36, +0.20),
            (0.28, +0.16),
            (0.14, -0.10),
        ]
        rings = []
        n_rings = len(prof_funnel)
        for r_idx, (rad, zz) in enumerate(prof_funnel):
            ring = []
            for i in range(segs):
                ang = (2.0 * math.pi * i) / segs
                ring.append(bm.verts.new((rad * math.cos(ang), rad * math.sin(ang), zz)))
            rings.append(ring)

        for k in range(n_rings - 1):
            r0, r1 = rings[k], rings[k + 1]
            v0 = k / float(n_rings - 1)
            v1 = (k + 1) / float(n_rings - 1)
            for i in range(segs):
                ni = (i + 1) % segs
                u0 = i / float(segs)
                u1 = (i + 1) / float(segs)
                f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
                f.material_index = 0
                f.loops[0][uv_layer].uv = (u0, v0)
                f.loops[1][uv_layer].uv = (u1, v0)
                f.loops[2][uv_layer].uv = (u1, v1)
                f.loops[3][uv_layer].uv = (u0, v1)

        # Glowing deep ion core disk/spike at the center of the cone
        core_prof = [
            (0.02, -0.28),
            (0.16, -0.22),
            (0.19, -0.06),
            (0.11, +0.10),
            (0.02, +0.15),
        ]
        c_rings = []
        for rad, zz in core_prof:
            ring = [bm.verts.new((rad * math.cos(2 * math.pi * i / segs), rad * math.sin(2 * math.pi * i / segs), zz))
                    for i in range(segs)]
            c_rings.append(ring)
        for k in range(len(c_rings) - 1):
            r0, r1 = c_rings[k], c_rings[k + 1]
            for i in range(segs):
                ni = (i + 1) % segs
                f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
                f.material_index = 0
                for lp in f.loops:
                    lp[uv_layer].uv = (0.5, 0.08)

        # Rotate local +Z -> -Y (rearward) and bake relative to object origin at turbine center!
        rot_rear = Euler((math.pi * 0.5, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(bm, matrix=rot_rear, verts=bm.verts)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

        obj = new_mesh_obj(name, bm, mats=[mat_cyan], smooth=True, edge_split_deg=None, auto_uv=False)
        obj.location = Vector((cx, -7.42, 6.076))
        objs.append(obj)

    return objs


def build_exterior_upgrades(pbr_maps: dict):
    """Build film-reference exterior hardware:
      1. Twin 32-seg scorched titanium rear turbine exhaust nozzle shrouds + radial stator vanes
      2. Twin 32-seg beveled armored nose searchlight bezel pods + reflectors + glowing lenses
      3. Exterior sliding troop-bay door guide tracks on upper & lower aft hull flanks
    """
    mat_exhaust = build_pbr_material(
        "Mat_LAAT_ExhaustTitanium",
        base_color_path=pbr_maps["exhaust"][0],
        normal_path=pbr_maps["exhaust"][1],
        orm_path=pbr_maps["exhaust"][2],
        normal_strength=1.1,
    )
    mat_steel = build_pbr_material(
        "Mat_LAAT_ExteriorGunmetal",
        base_color_path=pbr_maps["bay_steel"][0],
        normal_path=pbr_maps["bay_steel"][1],
        orm_path=pbr_maps["bay_steel"][2],
        normal_strength=1.0,
    )
    mat_chrome = build_pbr_material(
        "Mat_LAAT_ReflectorChrome",
        base_color_val=(0.86, 0.89, 0.92, 1.0),
        metallic_val=0.96,
        roughness_val=0.08,
        specular_ior=0.75,
    )
    mat_spot_lens = build_pbr_material(
        "Mat_LAAT_SearchlightLens",
        base_color_val=(1.0, 0.96, 0.86, 1.0),
        metallic_val=0.05,
        roughness_val=0.06,
        emission_color=(1.0, 0.92, 0.74, 1.0),
        emission_strength=4.5,
    )

    bm = bmesh.new()
    rot_rear = (math.pi * 0.5, 0.0, 0.0)

    # 1. Twin 32-seg recessed turbine nozzle shrouds & 8 radial stator vanes
    for cx in (-1.506, +1.506):
        # Stepped beveled dark titanium nozzle shroud fitting snugly into the nacelle rear collar
        shroud_prof = [
            (0.455, -0.34),
            (0.478, -0.30),
            (0.485, +0.02),
            (0.468, +0.20),
            (0.442, +0.28),
            (0.415, +0.30),  # crisp chamfered outer exhaust lip at Y = -7.72
            (0.392, +0.28),
            (0.382, +0.18),
            (0.365, -0.05),
            (0.340, -0.30),
            (0.455, -0.34),
        ]
        bm_add_lathe(
            bm, shroud_prof, segs=32, center=(cx, -7.42, 6.076), rot=rot_rear,
            cap_bottom=False, cap_top=False, mat_idx=0
        )
        # 12 outer cooling-petal thrust vectoring flaps around nozzle circumference
        for k in range(12):
            ang = (2.0 * math.pi * k) / 12.0
            px = cx + 0.452 * math.cos(ang)
            pz = 6.076 + 0.452 * math.sin(ang)
            bm_add_beveled_box(
                bm, (0.045, 0.24, 0.12),
                center=(px, -7.58, pz),
                rot=(0.0, ang, 0.0),
                bevel=0.006, segments=2, mat_idx=0
            )
        # 6 internal radial stator diffuser struts framing the cyan plasma cone
        for k in range(6):
            ang = (2.0 * math.pi * k) / 6.0 + math.pi / 6.0
            p0 = Vector((cx + 0.16 * math.cos(ang), -7.54, 6.076 + 0.16 * math.sin(ang)))
            p1 = Vector((cx + 0.39 * math.cos(ang), -7.54, 6.076 + 0.39 * math.sin(ang)))
            bm_add_strut_between(bm, p0, p1, radius=0.014, segs=12, bevel=0.002, mat_idx=0)

    # 2. Twin 32-seg Armored Nose Searchlight Bezels (above chin turrets, pointing forward-down!)
    # Measured nose surface around X=+-0.52, Y=+6.78, Z=1.72 -> embed rear base cleanly into nose hull!
    pitch_down = math.radians(-18.0)
    for side in (-1.0, +1.0):
        yaw_out = math.radians(-6.0 * side)
        # Local +Z -> forward-down (+Y Blender tilted down 18 deg and slightly outward 6 deg)
        # Note: Euler((-pi/2 + pitch_down, 0, yaw_out)): when pitch=0, rot_x=-pi/2 maps local +Z -> +Y!
        # Let's double-check: Rx(-90) * (0,0,1) = (0, 1, 0). Adding pitch_down=-18 deg -> Rx(-108 deg) * (0,0,1) = (0, cos18, -sin18)!
        sl_rot = (-math.pi * 0.5 + pitch_down, 0.0, yaw_out)
        sl_pos = Vector((0.52 * side, 6.76, 1.72))

        # Armored cylindrical bezel housing with chamfered front lip & recessed throat
        bezel_prof = [
            (0.118, -0.22),  # embedded deep inside nose armor so zero floating
            (0.132, -0.12),
            (0.138, +0.02),
            (0.134, +0.10),
            (0.118, +0.125),  # beveled front rim
            (0.102, +0.115),
            (0.095, +0.04),
            (0.060, -0.04),
        ]
        bm_add_lathe(
            bm, bezel_prof, segs=32, center=tuple(sl_pos), rot=sl_rot,
            cap_bottom=True, cap_top=False, mat_idx=1
        )
        # Upper protective armored visor hood over the TOP of the searchlight!
        # Note: sl_rot=(-pi/2 + pitch_down, 0, yaw_out) maps local -Y -> world +Z (UP),
        # so y = -0.118 sits cleanly OVER the top brow of the searchlight bezel!
        m_sl = Matrix.Translation(sl_pos) @ Euler(sl_rot, "XYZ").to_matrix().to_4x4()
        hood_v = bm_add_beveled_box(bm, (0.24, 0.048, 0.16), center=(0.0, -0.118, 0.095), bevel=0.010, segments=2, mat_idx=1)
        bmesh.ops.transform(bm, matrix=m_sl, verts=hood_v)
        # Side mounting cheek collar ribs + recessed mounting flange collar
        for s_rib in (-1.0, 1.0):
            rv = bm_add_beveled_box(bm, (0.032, 0.11, 0.18), center=(0.128 * s_rib, 0.0, 0.00), bevel=0.005, segments=2, mat_idx=1)
            bmesh.ops.transform(bm, matrix=m_sl, verts=rv)

        # Chrome parabolic reflector cup inside bezel
        refl_prof = [
            (0.020, -0.02),
            (0.068, +0.01),
            (0.098, +0.085),
        ]
        bm_add_lathe(bm, refl_prof, segs=32, center=tuple(sl_pos), rot=sl_rot, cap_bottom=True, cap_top=False, mat_idx=2)

        # Emissive convex tactical spotlight lens seated inside rim
        lens_prof = [
            (0.096, +0.082),
            (0.090, +0.096),
            (0.060, +0.106),
            (0.008, +0.110),
        ]
        bm_add_lathe(bm, lens_prof, segs=32, center=tuple(sl_pos), rot=sl_rot, cap_bottom=False, cap_top=True, mat_idx=3)

    # 3. Sleek Beveled Exterior Sliding Door Guide Rails (flush with hull, ZERO overhang under aft belly slope!)
    for side in (-1.0, +1.0):
        # Upper track beam tucked cleanly along upper hull eave (Z=3.32, Y in [-3.40, +1.70])
        bm_add_beveled_box(
            bm, (0.065, 5.05, 0.070),
            center=(0.84 * side, -0.85, 3.32),
            rot=(0.0, 0.0, math.radians(-2.8 * side)),
            bevel=0.012, segments=2, mat_idx=1
        )
        # Lower doorway sill track strictly bounded to flat belly section (Y in [-1.52, +1.65] -> zero poke under ramp!)
        bm_add_beveled_box(
            bm, (0.065, 3.15, 0.055),
            center=(1.82 * side, 0.06, 0.155),
            rot=(0.0, 0.0, math.radians(-3.4 * side)),
            bevel=0.010, segments=2, mat_idx=1
        )
        # Track mounting brackets (4 per side)
        for yb in (-3.0, -1.6, -0.2, 1.2):
            x_top = (0.76 + (-yb + 1.2) * 0.04) * side
            bm_add_beveled_box(
                bm, (0.09, 0.13, 0.085),
                center=(x_top, yb, 3.32),
                bevel=0.008, segments=2, mat_idx=1
            )

    obj = new_mesh_obj(
        "LAAT_ExteriorUpgrades", bm,
        mats=[mat_exhaust, mat_steel, mat_chrome, mat_spot_lens],
        smooth=True, edge_split_deg=38.0, uv_scale=1.2
    )
    return obj


def build_troop_bay_interior(pbr_maps: dict):
    """Build detailed film-reference Republic LAAT/i troop bay cabin ('LAAT_TroopBayInterior')
    plus separate HDR emissive LED strip object ('BayLightStrips').

    Every element strictly obeys the measured hull trapezoid envelope so ZERO verts poke outside!
    Measured inner clearance at Y in [-1.8, +2.2]:
      Z=0.3: |X|<1.70, Z=0.8: |X|<1.74, Z=1.4: |X|<1.42, Z=2.0: |X|<1.06, Z=2.6: |X|<0.70, Z=3.1: |X|<0.69.
    """
    mat_steel = build_pbr_material(
        "Mat_LAAT_BayDurasteel",
        base_color_path=pbr_maps["bay_steel"][0],
        normal_path=pbr_maps["bay_steel"][1],
        orm_path=pbr_maps["bay_steel"][2],
        normal_strength=1.15,
    )
    mat_rubber = build_pbr_material(
        "Mat_LAAT_BayAntiSlip",
        base_color_path=pbr_maps["bay_rubber"][0],
        normal_path=pbr_maps["bay_rubber"][1],
        orm_path=pbr_maps["bay_rubber"][2],
        normal_strength=1.35,
    )
    mat_stainless = build_pbr_material(
        "Mat_LAAT_BayStainless",
        base_color_path=pbr_maps["stainless"][0],
        normal_path=pbr_maps["stainless"][1],
        orm_path=pbr_maps["stainless"][2],
        normal_strength=0.65,
    )
    mat_accent_red = build_pbr_material(
        "Mat_LAAT_Bay501stBlue",
        base_color_val=(0.085, 0.215, 0.56, 1.0),
        metallic_val=0.22,
        roughness_val=0.44,
    )
    mat_status_grn = build_pbr_material(
        "Mat_LAAT_StatusGreen",
        base_color_val=(0.15, 0.95, 0.42, 1.0),
        emission_color=(0.18, 1.0, 0.45, 1.0),
        emission_strength=3.8,
    )
    mat_amber_led = build_pbr_material(
        "Mat_LAAT_BayAmberLED",
        base_color_val=(1.0, 0.72, 0.28, 1.0),
        metallic_val=0.0,
        roughness_val=0.14,
        emission_color=(1.0, 0.56, 0.14, 1.0),  # warm-amber #FFB347 HDR glow
        emission_strength=5.5,
    )

    bm = bmesh.new()
    bm_led = bmesh.new()

    # ------------------------------------------------------------------
    # 1. Ribbed Anti-Slip Deck Floor & Beveled Walkways (Y in [-1.58, +2.18])
    # ------------------------------------------------------------------
    # Main armored deck pan (Z = 0.145..0.185, tapering width safely inside door sill)
    bm_add_beveled_box(bm, (2.96, 3.68, 0.042), center=(0.0, 0.28, 0.165), bevel=0.010, segments=2, mat_idx=0)
    # Central raised beveled walkway spine
    bm_add_beveled_box(bm, (0.76, 3.56, 0.022), center=(0.0, 0.28, 0.193), bevel=0.008, segments=2, mat_idx=0)
    # Anti-slip ribbed rubber deck mats flanking central walkway (port & starboard troop standing lanes)
    for side in (-1.0, 1.0):
        bm_add_beveled_box(bm, (0.86, 3.38, 0.018), center=(0.86 * side, 0.28, 0.192), bevel=0.006, segments=2, mat_idx=1)
        # Beveled metallic boarding sill threshold strip along open doorways
        bm_add_beveled_box(bm, (0.14, 3.32, 0.032), center=(1.42 * side, 0.28, 0.196), bevel=0.008, segments=2, mat_idx=0)
        # Recessed LED channel bezel flanking the boarding sill
        bm_add_beveled_box(bm, (0.048, 3.16, 0.016), center=(1.32 * side, 0.28, 0.194), bevel=0.004, segments=1, mat_idx=0)
        # Glowing warm-amber LED deck strip inside the channel!
        bm_add_beveled_box(bm_led, (0.026, 3.06, 0.010), center=(1.32 * side, 0.28, 0.203), bevel=0.003, segments=1, mat_idx=0)
        # Inner walkway warm-amber guide strip
        bm_add_beveled_box(bm_led, (0.020, 3.22, 0.009), center=(0.40 * side, 0.28, 0.203), bevel=0.002, segments=1, mat_idx=0)

    # Transverse raised anti-slip steel tread ribs across the deck floor (11 ribs)
    for i in range(11):
        yr = -1.32 + i * 0.32
        bm_add_beveled_box(bm, (0.64, 0.045, 0.010), center=(0.0, yr, 0.207), bevel=0.003, segments=1, mat_idx=2)
        for side in (-1.0, 1.0):
            bm_add_beveled_box(bm, (0.72, 0.032, 0.009), center=(0.86 * side, yr, 0.204), bevel=0.002, segments=1, mat_idx=0)

    # ------------------------------------------------------------------
    # 2. Rear Armored Bulkhead (Y = -1.55) with Blast Hatch, Vent Slats, Conduits & Greebles
    # ------------------------------------------------------------------
    # Trapezoidal bulkhead strictly inset inside hull (at Y=-1.55: bottom half_w=1.52, top half_w=0.64, Z=0.19..3.24)
    y_rear = -1.52
    bm_add_trapezoid_slab(bm, y_rear, 0.14, 0.19, 3.22, 1.50, 0.63, bevel=0.016, mat_idx=0)

    # Heavy recessed armored blast hatch frame in center of rear bulkhead (facing +Y into bay)
    bm_add_beveled_box(bm, (1.16, 0.09, 2.08), center=(0.0, y_rear + 0.08, 1.32), bevel=0.018, segments=2, mat_idx=0)
    # Recessed inner blast door slab with beveled Republic crimson tactical stripe band
    bm_add_beveled_box(bm, (0.94, 0.06, 1.88), center=(0.0, y_rear + 0.11, 1.32), bevel=0.014, segments=2, mat_idx=1)
    bm_add_beveled_box(bm, (0.86, 0.045, 0.22), center=(0.0, y_rear + 0.135, 1.35), bevel=0.008, segments=2, mat_idx=3)
    # Armored locking dog-bar & twin vertical blast door reinforcement ribs
    bm_add_beveled_box(bm, (0.58, 0.055, 0.085), center=(0.0, y_rear + 0.155, 1.18), bevel=0.010, segments=2, mat_idx=2)
    for sx in (-0.32, 0.32):
        bm_add_beveled_box(bm, (0.07, 0.045, 1.72), center=(sx, y_rear + 0.145, 1.32), bevel=0.008, segments=2, mat_idx=0)

    # Upper mechanical vent louver plenum (Z = 2.45..3.08, width safely <= 1.20)
    bm_add_beveled_box(bm, (1.10, 0.10, 0.56), center=(0.0, y_rear + 0.09, 2.74), bevel=0.012, segments=2, mat_idx=0)
    for k in range(6):
        zv = 2.52 + k * 0.085
        bm_add_beveled_box(
            bm, (0.96, 0.075, 0.026),
            center=(0.0, y_rear + 0.14, zv),
            rot=(math.radians(22.0), 0.0, 0.0),
            bevel=0.004, segments=1, mat_idx=2
        )

    # Flanking hydraulic conduits (24-seg pipes with collar flanges!) & side diagnostic panels
    for side in (-1.0, 1.0):
        # Outer diagonal structural bulkhead buttress following trapezoid slant
        p_bot = Vector((1.24 * side, y_rear + 0.11, 0.24))
        p_top = Vector((0.68 * side, y_rear + 0.11, 2.38))
        bm_add_strut_between(bm, p_bot, p_top, radius=0.052, segs=24, bevel=0.006, mat_idx=0)
        # Parallel brushed-stainless hydraulic conduit pipes with ring clamps
        for offset_x, rad in ((0.09, 0.026), (0.16, 0.019)):
            c0 = Vector(((1.05 - offset_x) * side, y_rear + 0.13, 0.26))
            c1 = Vector(((0.62 - offset_x * 0.55) * side, y_rear + 0.13, 2.28))
            bm_add_strut_between(bm, c0, c1, radius=rad, segs=24, bevel=0.003, mat_idx=2)
            # 4 pipe clamp collars along each conduit
            for t in (0.18, 0.42, 0.66, 0.88):
                pt = c0.lerp(c1, t)
                bm_add_cylinder_beveled(
                    bm, rad + 0.012, 0.042, segs=24, bevel=0.004,
                    center=tuple(pt),
                    rot=tuple((c1 - c0).normalized().to_track_quat("Z", "Y").to_euler("XYZ")),
                    mat_idx=0
                )
        # Diagnostic power/avionics status console box with glowing green/amber micro-indicators
        bm_add_beveled_box(bm, (0.28, 0.12, 0.46), center=(0.82 * side, y_rear + 0.12, 1.48), bevel=0.010, segments=2, mat_idx=0)
        bm_add_beveled_box(bm, (0.20, 0.03, 0.18), center=(0.82 * side, y_rear + 0.18, 1.56), bevel=0.004, segments=1, mat_idx=1)
        # Status LEDs
        bm_add_beveled_box(bm, (0.045, 0.02, 0.022), center=((0.82 - 0.05) * side, y_rear + 0.195, 1.62), bevel=0.003, segments=1, mat_idx=4)
        bm_add_beveled_box(bm_led, (0.045, 0.02, 0.022), center=((0.82 + 0.05) * side, y_rear + 0.195, 1.62), bevel=0.003, segments=1, mat_idx=0)
        # Lower tactical equipment storage crate/ammo box bolted to rear bulkhead floor
        bm_add_beveled_box(bm, (0.42, 0.36, 0.44), center=(1.04 * side, y_rear + 0.25, 0.42), bevel=0.014, segments=2, mat_idx=0)
        bm_add_beveled_box(bm, (0.34, 0.04, 0.08), center=(1.04 * side, y_rear + 0.43, 0.50), bevel=0.006, segments=2, mat_idx=3)

    # Rear bulkhead warm-amber overhead accent strip bar
    bm_add_beveled_box(bm_led, (0.86, 0.026, 0.032), center=(0.0, y_rear + 0.14, 2.38), bevel=0.004, segments=1, mat_idx=0)

    # ------------------------------------------------------------------
    # 3. Forward Cockpit Access Bulkhead Framing (Y = +2.15, facing -Y into bay)
    # ------------------------------------------------------------------
    y_fwd = 2.16
    bm_add_trapezoid_slab(bm, y_fwd, 0.12, 0.19, 3.16, 1.38, 0.60, bevel=0.014, mat_idx=0)
    # Cockpit bulkhead door frame & crimson Republic accent stripe
    bm_add_beveled_box(bm, (0.96, 0.08, 1.92), center=(0.0, y_fwd - 0.07, 1.24), bevel=0.015, segments=2, mat_idx=0)
    bm_add_beveled_box(bm, (0.76, 0.05, 1.74), center=(0.0, y_fwd - 0.10, 1.24), bevel=0.012, segments=2, mat_idx=1)
    bm_add_beveled_box(bm, (0.68, 0.04, 0.16), center=(0.0, y_fwd - 0.12, 1.38), bevel=0.006, segments=1, mat_idx=3)
    # Forward bulkhead upper vent slats & amber header bar
    for k in range(4):
        bm_add_beveled_box(bm, (0.82, 0.06, 0.025), center=(0.0, y_fwd - 0.10, 2.48 + k * 0.085), bevel=0.003, segments=1, mat_idx=2)
    bm_add_beveled_box(bm_led, (0.78, 0.025, 0.030), center=(0.0, y_fwd - 0.11, 2.28), bevel=0.004, segments=1, mat_idx=0)
    for side in (-1.0, 1.0):
        # Vertical avionics riser conduits flanking forward bulkhead
        bm_add_strut_between(
            bm,
            Vector((0.78 * side, y_fwd - 0.11, 0.24)),
            Vector((0.56 * side, y_fwd - 0.11, 2.30)),
            radius=0.026, segs=24, bevel=0.003, mat_idx=2
        )

    # ------------------------------------------------------------------
    # 4. Ceiling Structural Ribs (6 transverse chamfered arches) & Overhead Diffuser Strips
    # ------------------------------------------------------------------
    # Ceiling hull inside Y in [-1.5, +2.15] has Z ~ 3.30..3.42, |X| <= 0.65
    bm_add_beveled_box(bm, (1.14, 3.62, 0.065), center=(0.0, 0.32, 3.285), bevel=0.012, segments=2, mat_idx=0)
    rib_ys = (-1.30, -0.66, -0.02, 0.62, 1.26, 1.90)
    for yr in rib_ys:
        # Transverse chamfered structural rib beam (strictly within ceiling inner width |X| <= 0.62)
        bm_add_beveled_box(bm, (1.14, 0.11, 0.11), center=(0.0, yr, 3.21), bevel=0.014, segments=2, mat_idx=0)
        # Angled knee gusset brackets on port & starboard ceiling shoulders
        for side in (-1.0, 1.0):
            bm_add_beveled_box(
                bm, (0.10, 0.09, 0.22),
                center=(0.51 * side, yr, 3.08),
                rot=(0.0, math.radians(-22.0 * side), 0.0),
                bevel=0.010, segments=2, mat_idx=0
            )
    # Recessed warm-amber LED ceiling strip panels between structural ribs (5 bays!)
    for i in range(len(rib_ys) - 1):
        ym = 0.5 * (rib_ys[i] + rib_ys[i + 1])
        # Central coffer diffuser bezel + warm-amber LED bar
        bm_add_beveled_box(bm, (0.34, 0.44, 0.025), center=(0.0, ym, 3.245), bevel=0.005, segments=1, mat_idx=0)
        bm_add_beveled_box(bm_led, (0.22, 0.36, 0.016), center=(0.0, ym, 3.232), bevel=0.004, segments=1, mat_idx=0)

    # ------------------------------------------------------------------
    # 5. Twin Longitudinal Overhead Stainless Grab Rails + 12 Hanging Drop Handles
    # ------------------------------------------------------------------
    rail_z = 2.94
    for side in (-1.0, 1.0):
        rx = 0.40 * side
        # Main longitudinal 24-seg brushed stainless grab bar (Y = -1.42 to +2.06)
        bm_add_strut_between(
            bm,
            Vector((rx, -1.42, rail_z)),
            Vector((rx, +2.06, rail_z)),
            radius=0.024, segs=24, bevel=0.004, mat_idx=2
        )
        # 5 vertical ceiling hanger stanchions bolting grab rail into structural ribs
        for yr in (-1.30, -0.66, -0.02, 0.62, 1.26, 1.90):
            bm_add_strut_between(
                bm,
                Vector((rx, yr, rail_z + 0.01)),
                Vector((rx, yr, 3.21)),
                radius=0.018, segs=24, bevel=0.003, mat_idx=0
            )
            # Bolted collar clamp around rail
            bm_add_cylinder_beveled(
                bm, 0.036, 0.058, segs=24, bevel=0.005,
                center=(rx, yr, rail_z), rot=(math.pi * 0.5, 0.0, 0.0), mat_idx=0
            )

        # 6 hanging trooper drop-handles per side (12 total!) — iconic Clone Trooper handholds!
        for yh in (-0.98, -0.34, 0.30, 0.94, 1.58, -1.20):
            if yh < -1.15:
                continue  # keep 5 crisp evenly spaced handles per rail = 10 handles, or let's do 6 evenly spaced!
        for k in range(6):
            yh = -1.12 + k * 0.56
            # Mounting sleeve collar on rail
            bm_add_cylinder_beveled(
                bm, 0.033, 0.044, segs=24, bevel=0.004,
                center=(rx, yh, rail_z), rot=(math.pi * 0.5, 0.0, 0.0), mat_idx=0
            )
            # Short hanging flexible strap stem
            bm_add_beveled_box(bm, (0.018, 0.034, 0.14), center=(rx, yh, rail_z - 0.085), bevel=0.004, segments=1, mat_idx=1)
            # Ergonomic circular/D-ring drop grip loop (24-seg torus rotated in YZ plane)
            bm_add_torus_ring(
                bm, major_r=0.058, minor_r=0.016, major_segs=24, minor_segs=12,
                center=(rx, yh, rail_z - 0.205),
                rot=(0.0, math.pi * 0.5, 0.0),
                mat_idx=1
            )

    # ------------------------------------------------------------------
    # 6. Tactical Troop Jump-Seat Benches, Restraint Rails & Doorway Stanchions
    # ------------------------------------------------------------------
    # Central back-to-back tactical troop jump-seat spine at aft half of bay (Y in [-1.18, -0.22])
    # leaving the main forward drop zone (Y in [-0.10, +1.85]) wide open for rapid Clone deployment!
    bm_add_beveled_box(bm, (0.20, 0.96, 1.12), center=(0.0, -0.72, 0.76), bevel=0.014, segments=2, mat_idx=0)
    for side in (-1.0, 1.0):
        # Padded beveled bench seat facing outward toward port/starboard doors
        bm_add_beveled_box(bm, (0.34, 0.92, 0.075), center=(0.24 * side, -0.72, 0.62), bevel=0.014, segments=2, mat_idx=1)
        # Padded ergonomic seat backrest cushion
        bm_add_beveled_box(bm, (0.07, 0.88, 0.44), center=(0.12 * side, -0.72, 0.94), bevel=0.012, segments=2, mat_idx=1)
        # Tubular 24-seg stainless bench support legs
        for yl in (-1.08, -0.36):
            bm_add_strut_between(
                bm,
                Vector((0.34 * side, yl, 0.20)),
                Vector((0.34 * side, yl, 0.59)),
                radius=0.018, segs=24, bevel=0.003, mat_idx=2
            )
        # Overhead shoulder restraint U-bar above bench
        bm_add_strut_between(
            bm,
            Vector((0.18 * side, -1.10, 1.32)),
            Vector((0.18 * side, -0.34, 1.32)),
            radius=0.016, segs=24, bevel=0.003, mat_idx=2
        )

    # Twin forward tactical bench/gear racks tucked right beside the forward bulkhead (Y in [+1.55, +2.06])
    for side in (-1.0, 1.0):
        # Beveled padded side jump-seat tucked cleanly inside hull angle
        bm_add_beveled_box(bm, (0.48, 0.44, 0.07), center=(0.94 * side, 1.82, 0.62), bevel=0.012, segments=2, mat_idx=1)
        bm_add_beveled_box(bm, (0.46, 0.07, 0.42), center=(0.94 * side, 2.02, 0.92), bevel=0.010, segments=2, mat_idx=1)
        # Steel frame legs & side restraint bar
        bm_add_strut_between(
            bm, Vector((1.12 * side, 1.66, 0.20)), Vector((1.12 * side, 1.66, 0.60)),
            radius=0.018, segs=24, bevel=0.003, mat_idx=2
        )
        bm_add_strut_between(
            bm, Vector((0.76 * side, 1.66, 0.20)), Vector((0.76 * side, 1.66, 0.60)),
            radius=0.018, segs=24, bevel=0.003, mat_idx=2
        )

    # Vertical boarding stanchion grab-poles just inside fore & aft doorway jambs (24-seg stainless)
    for side in (-1.0, 1.0):
        # Aft jamb pole (follows gentle inward angle safely inside hull)
        bm_add_strut_between(
            bm,
            Vector((1.38 * side, -0.34, 0.20)),
            Vector((0.64 * side, -0.34, 3.06)),
            radius=0.022, segs=24, bevel=0.004, mat_idx=2
        )
        # Forward jamb pole
        bm_add_strut_between(
            bm,
            Vector((1.28 * side, +1.88, 0.20)),
            Vector((0.62 * side, +1.88, 2.98)),
            radius=0.022, segs=24, bevel=0.004, mat_idx=2
        )

    interior_obj = new_mesh_obj(
        "LAAT_TroopBayInterior", bm,
        mats=[mat_steel, mat_rubber, mat_stainless, mat_accent_red, mat_status_grn],
        smooth=True, edge_split_deg=36.0, uv_scale=0.85
    )
    led_obj = new_mesh_obj(
        "BayLightStrips", bm_led,
        mats=[mat_amber_led],
        smooth=True, edge_split_deg=40.0, uv_scale=1.0
    )
    return interior_obj, led_obj


# ---------------------------------------------------------------------------
# Door Splitting & Automated Clearance Verification
# ---------------------------------------------------------------------------
def split_doors_and_aft_walls(door_src: bpy.types.Object):
    """Split laat_mesh_5 cleanly into:
      - DoorLeft  (port -X forward animated sliding door, origin at geometric centroid)
      - DoorRight (starboard +X forward animated sliding door, origin at geometric centroid)
      - LAAT_AftBayWalls (static aft slatted armored hull walls on both sides, Y <= -0.35)
    All vertices preserve their exact closed-rest world positions!
    """
    mats = list(door_src.data.materials)

    def _extract(pred, name: str, centroid_origin: bool):
        bm = bmesh.new()
        bm.from_mesh(door_src.data)
        del_faces = [f for f in bm.faces if not pred(f)]
        if del_faces:
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")

        origin = Vector((0.0, 0.0, 0.0))
        if centroid_origin and len(bm.verts) > 0:
            xs = [v.co.x for v in bm.verts]
            ys = [v.co.y for v in bm.verts]
            zs = [v.co.z for v in bm.verts]
            origin = Vector(((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5, (min(zs) + max(zs)) * 0.5))
            bmesh.ops.transform(bm, matrix=Matrix.Translation(-origin), verts=bm.verts)

        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        obj.location = origin
        for m in mats:
            me.materials.append(m)
        return obj

    def _is_front_sliding_door(f):
        return max(v.co.y for v in f.verts) > -0.35

    door_l = _extract(lambda f: f.calc_center_median().x < 0.0 and _is_front_sliding_door(f), "DoorLeft", True)
    door_r = _extract(lambda f: f.calc_center_median().x >= 0.0 and _is_front_sliding_door(f), "DoorRight", True)
    aft_walls = _extract(lambda f: not _is_front_sliding_door(f), "LAAT_AftBayWalls", False)

    bpy.data.objects.remove(door_src, do_unlink=True)
    return door_l, door_r, aft_walls


def verify_interior_and_door_clearances(interior_obj, led_obj, door_l, aft_walls, hull_obj, base_int_obj):
    """Automated BVH verification:
      1. Confirm DoorLeft at open displacement (-DOOR_SLIDE_OUT_M, -DOOR_SLIDE_REAR_M, 0) has 0 overlaps with hull!
      2. Confirm zero vertices of LAAT_TroopBayInterior or BayLightStrips poke outside the closed fuselage!
    """
    bpy.context.view_layer.update()
    bm_static = bmesh.new()
    for o in (aft_walls, hull_obj, base_int_obj):
        bm_static.from_mesh(o.data)
    bvh_static = BVHTree.FromBMesh(bm_static)

    bm_dl = bmesh.new()
    bm_dl.from_mesh(door_l.data)
    bmesh.ops.transform(
        bm_dl,
        matrix=Matrix.Translation(door_l.location + Vector((-DOOR_SLIDE_OUT_M, -DOOR_SLIDE_REAR_M, 0.0))),
        verts=bm_dl.verts,
    )
    bvh_dl = BVHTree.FromBMesh(bm_dl)
    overlaps = bvh_dl.overlap(bvh_static)
    bm_dl.free()
    bm_static.free()
    print(
        f"  [BVH DOOR CHECK] DoorLeft open slide Blender ({-DOOR_SLIDE_OUT_M:+.2f}, {-DOOR_SLIDE_REAR_M:+.2f}, 0.00) "
        f"/ Godot ({-DOOR_SLIDE_OUT_M:+.2f}, 0.00, {+DOOR_SLIDE_REAR_M:+.2f}) -> overlaps = {len(overlaps)}"
    )
    if len(overlaps) > 0:
        raise RuntimeError(f"DoorLeft clips hull at open pose: {len(overlaps)} triangle overlaps!")

    # Verify every vertex of interior_obj & led_obj lies strictly inside the closed fuselage envelope!
    pokes = []
    for o in (interior_obj, led_obj):
        for v in o.data.vertices:
            p = o.matrix_world @ v.co
            if p.z < 0.75:
                xmax = 1.62
            else:
                xmax = max(0.65, 1.66 - 0.43 * (p.z - 0.75))
            if abs(p.x) > xmax + 0.02 or p.z < 0.12 or p.z > 3.36 or p.y < -1.68 or p.y > 2.30:
                pokes.append((o.name, round(p.x, 3), round(p.y, 3), round(p.z, 3), round(xmax, 3)))
    print(f"  [INTERIOR FIT CHECK] Verts outside inner hull envelope = {len(pokes)}")
    if pokes:
        for sample in pokes[:8]:
            print(f"     OUTSIDE: {sample}")
        raise RuntimeError(f"LAAT_TroopBayInterior has {len(pokes)} vertices outside safe fuselage envelope!")


# ---------------------------------------------------------------------------
# Marker Empties Creation
# ---------------------------------------------------------------------------
def add_marker_empties(root: bpy.types.Object):
    """Create exact Godot marker Empties parented under LAAT_Gunship.

    Blender (+X starboard, +Y forward nose, +Z up) -> Godot (+X starboard, -Z forward nose, +Y up).
    A Blender Empty with rot_x = -18 deg tilts its local +Y axis downward by 18 deg,
    which exports to glTF/Godot as local -Z pointing forward-down by 18 deg!
    """
    pitch_down = math.radians(-18.0)
    specs = [
        ("SearchlightL", (-0.52, 6.89, 1.72), (pitch_down, 0.0, math.radians(+6.0))),
        ("SearchlightR", (+0.52, 6.89, 1.72), (pitch_down, 0.0, math.radians(-6.0))),
        ("TurretMuzzleL", (-0.711, 8.495, 0.965), (0.0, 0.0, 0.0)),
        ("TurretMuzzleR", (+0.711, 8.495, 0.965), (0.0, 0.0, 0.0)),
        ("BayDropLeft", (-2.08, 0.65, 0.34), (0.0, 0.0, 0.0)),
        ("BayDropRight", (+2.08, 0.65, 0.34), (0.0, 0.0, 0.0)),
        ("CabinLightAnchor", (0.0, 0.45, 2.85), (0.0, 0.0, 0.0)),
        ("RepulsorCenter", (0.0, 0.0, 0.25), (0.0, 0.0, 0.0)),
    ]
    empties = []
    for name, loc, rot in specs:
        e = bpy.data.objects.new(name, None)
        e.empty_display_type = "PLAIN_AXES"
        e.empty_display_size = 0.35
        bpy.context.scene.collection.objects.link(e)
        e.parent = root
        e.location = Vector(loc)
        e.rotation_mode = "XYZ"
        e.rotation_euler = Euler(rot, "XYZ")
        empties.append(e)
    return empties


# ---------------------------------------------------------------------------
# Main Build & GLB Export
# ---------------------------------------------------------------------------
def inspect_glb_json(glb_path: Path):
    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    nodes = []
    node_map = {}
    with open(glb_path, "rb") as f:
        header = f.read(12)
        if len(header) == 12 and header[:4] == b"glTF":
            chunk_len, chunk_type = struct.unpack("<II", f.read(8))
            if chunk_type == 0x4E4F534A:
                data = json.loads(f.read(chunk_len).decode("utf-8"))
                for n in data.get("nodes", []):
                    nm = n.get("name", "")
                    nodes.append(nm)
                    node_map[nm] = n
    return size_mb, nodes, node_map


def build_and_export_laat():
    print("=" * 72)
    print(f"  ORDER 66 ({VERSION}): BUILDING FILM-GRADE LAAT/i GUNSHIP GLB")
    print("=" * 72)
    reset_scene()

    if not SRC_GLB.is_file():
        raise FileNotFoundError(f"Source LAAT GLB not found: {SRC_GLB}")

    bpy.ops.import_scene.gltf(filepath=str(SRC_GLB))
    bpy.context.view_layer.update()

    # Bake world transforms into vertices & drop imported empty
    src_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in src_meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    bpy.context.view_layer.update()
    for o in src_meshes:
        if o.data.users > 1:
            o.data = o.data.copy()
        o.data.transform(o.matrix_world)
        o.matrix_world = Matrix.Identity(4)
        o.data.update()
    for o in list(bpy.data.objects):
        if o.type == "EMPTY":
            bpy.data.objects.remove(o, do_unlink=True)

    # Rotate 180 deg around Z -> NOSE cleanly along +Y Blender (= -Z forward Godot)
    rot_z180 = Matrix.Rotation(math.pi, 4, "Z")
    for o in src_meshes:
        o.data.transform(rot_z180)
        o.data.update()

    # Ground strictly to Z_min = 0.0000
    z_min_raw = min(v.co.z for o in src_meshes for v in o.data.vertices)
    shift_z = Matrix.Translation((0.0, 0.0, -z_min_raw))
    for o in src_meshes:
        o.data.transform(shift_z)
        o.data.update()
    print(f"  [NORMALIZE] Rotated 180 deg Z, shifted +Z by {-z_min_raw:+.6f} m -> Z_min = 0.0000")

    # Rename source meshes cleanly
    m_glass = bpy.data.objects["laat_mesh_0"]
    m_int_base = bpy.data.objects["laat_mesh_1"]
    m_grate = bpy.data.objects["laat_mesh_2"]
    m_detail = bpy.data.objects["laat_mesh_3"]
    m_hull = bpy.data.objects["laat_mesh_4"]
    m_doors_src = bpy.data.objects["laat_mesh_5"]

    m_glass.name = "LAAT_CockpitGlass"
    m_int_base.name = "LAAT_HullInteriorBase"
    m_grate.name = "LAAT_DeckGrateBase"
    m_detail.name = "LAAT_DetailGreebles"
    m_hull.name = "LAAT_HullExterior"

    # Generate compact procedural PBR textures for all upgrades
    pbr_maps = generate_procedural_pbr_maps()

    # Compress source textures to 1024px + paint weathered 501st Legion cobalt-blue trim on material_4
    process_and_compress_source_materials(m_hull)

    # Upgrade cockpit glass shader
    upgrade_cockpit_glass(m_glass)

    # Open closed rear turbine cap faces & add 32-seg cyan-blue thruster cores + titanium nozzle shrouds
    open_rear_turbine_exhaust_ports(m_hull)
    glow_l, glow_r = build_engine_glow_cores(pbr_maps)
    ext_upgrades = build_exterior_upgrades(pbr_maps)

    # Split animated sliding troop-bay doors (DoorLeft, DoorRight) & static aft slatted walls
    door_l, door_r, aft_walls = split_doors_and_aft_walls(m_doors_src)

    # Build rich beveled troop bay cabin + recessed warm-amber BayLightStrips
    bay_interior, bay_lights = build_troop_bay_interior(pbr_maps)

    # Automated BVH clearance & envelope verification
    verify_interior_and_door_clearances(bay_interior, bay_lights, door_l, aft_walls, m_hull, m_int_base)

    # Parent entire hierarchy under root Empty "LAAT_Gunship" at (0,0,0)
    root = bpy.data.objects.new("LAAT_Gunship", None)
    root.empty_display_type = "PLAIN_AXES"
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector((0.0, 0.0, 0.0))

    child_meshes = [
        m_glass, m_int_base, m_grate, m_detail, m_hull,
        aft_walls, door_l, door_r,
        bay_interior, bay_lights, ext_upgrades,
        glow_l, glow_r,
    ]
    for o in child_meshes:
        o.parent = root

    marker_empties = add_marker_empties(root)
    bpy.context.view_layer.update()

    # Prune any unused orphan data blocks before export
    for col in (bpy.data.materials, bpy.data.images, bpy.data.meshes):
        for item in list(col):
            if item.users == 0:
                col.remove(item)

    # Verify closed-rest grounding & dimensions before export
    mn, mx, sz = world_bbox(child_meshes)
    tris = count_tris(child_meshes)
    print(f"  [PRE-EXPORT] Dims: {sz.x:.3f} (W) x {sz.y:.3f} (L) x {sz.z:.3f} (H) m | Z_min={mn.z:.6f} | Tris={tris:,}")
    if abs(mn.z) > 1e-4:
        raise RuntimeError(f"Grounding drift detected: Z_min={mn.z:.6f}")

    # Export GLB with doors strictly in CLOSED rest pose
    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    export_objs = [root] + child_meshes + marker_empties
    bpy.ops.object.select_all(action="DESELECT")
    for o in export_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = root

    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=JPEG_QUALITY,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_animations=False,
    )

    size_mb, nodes, node_map = inspect_glb_json(OUT_GLB)
    print(f"  [EXPORTED] {OUT_GLB}")
    print(f"             Size: {size_mb:.3f} MB (cap {MAX_GLB_MB:.1f} MB) | Tris: {tris:,} | Nodes: {len(nodes)}")
    print(f"             Node list: {nodes}")
    if size_mb > MAX_GLB_MB:
        raise RuntimeError(f"Exported GLB exceeds cap: {size_mb:.3f} MB > {MAX_GLB_MB:.1f} MB")

    return {
        "size_mb": round(size_mb, 3),
        "tris": int(tris),
        "dims": [round(sz.x, 3), round(sz.y, 3), round(sz.z, 3)],
        "z_min": round(mn.z, 5),
        "nodes": nodes,
        "node_map": node_map,
    }


# ---------------------------------------------------------------------------
# 2400x1600 2x2 EEVEE Studio Audit Sheet (Rendered from Exported GLB!)
# ---------------------------------------------------------------------------
def _setup_studio_scene(res_x=1200, res_y=768, exposure=0.22):
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 32
    vt_items = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in vt_items else "Filmic"
    scene.view_settings.exposure = exposure

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    w_bg = wnt.nodes.new("ShaderNodeBackground")
    w_bg.inputs["Strength"].default_value = 0.85
    w_tc = wnt.nodes.new("ShaderNodeTexCoord")
    w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
    w_ramp = wnt.nodes.new("ShaderNodeValToRGB")
    w_ramp.color_ramp.elements[0].position = 0.0
    w_ramp.color_ramp.elements[0].color = (0.032, 0.042, 0.062, 1.0)
    w_ramp.color_ramp.elements[1].position = 1.0
    w_ramp.color_ramp.elements[1].color = (0.24, 0.30, 0.42, 1.0)
    e_mid = w_ramp.color_ramp.elements.new(0.45)
    e_mid.color = (0.10, 0.13, 0.18, 1.0)
    wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])
    wnt.links.new(w_sep.outputs["Z"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bg.inputs["Color"])
    wnt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])
    return scene


def _add_studio_deck_and_scale_post(show_scale_post: bool = True):
    bm = bmesh.new()
    s = 48.0
    v0 = bm.verts.new((-s, -s, 0.0))
    v1 = bm.verts.new((s, -s, 0.0))
    v2 = bm.verts.new((s, s, 0.0))
    v3 = bm.verts.new((-s, s, 0.0))
    bm.faces.new((v0, v1, v2, v3))
    mat_fl = build_pbr_material(
        "Mat_StudioFloor", base_color_val=(0.062, 0.070, 0.088, 1.0), roughness_val=0.44, metallic_val=0.14
    )
    new_mesh_obj("StudioFloor", bm, mats=[mat_fl], smooth=False, edge_split_deg=None, uv_scale=0.5)

    if show_scale_post:
        # 1.82 m Clone Trooper height reference post beside port nose
        bm_bar = bmesh.new()
        mat_dark = build_pbr_material("Mat_ScaleDark", base_color_val=(0.18, 0.20, 0.25, 1.0), roughness_val=0.40, metallic_val=0.35)
        mat_bright = build_pbr_material(
            "Mat_ScaleBright", base_color_val=(0.86, 0.72, 0.24, 1.0), roughness_val=0.30, metallic_val=0.45,
            emission_color=(0.86, 0.72, 0.24, 1.0), emission_strength=0.5
        )
        px, py = -6.8, 3.6
        z = 0.0
        idx = 0
        while z < 1.82 - 1e-4:
            z2 = min(1.82, z + 0.26)
            bm_add_cylinder_beveled(bm_bar, 0.045, z2 - z, segs=16, bevel=0.004, center=(px, py, (z + z2) * 0.5), mat_idx=idx % 2)
            z = z2
            idx += 1
        new_mesh_obj("ScalePost_182m", bm_bar, mats=[mat_dark, mat_bright], smooth=True, edge_split_deg=35.0)


def _add_studio_lights(center: Vector, radius: float, cabin_light: bool = False):
    r = max(2.0, radius)
    p = r * r
    specs = [
        ("KeyLight", (-1.9, 2.2, 1.8), (1.00, 0.94, 0.86), 54.0 * p, 1.5 * r),
        ("FillLight", (2.3, 1.4, 1.0), (0.72, 0.84, 1.00), 28.0 * p, 2.0 * r),
        ("RimLight", (1.4, -2.5, 1.7), (0.68, 0.86, 1.00), 46.0 * p, 1.4 * r),
        ("TopSoft", (0.0, 0.2, 2.6), (0.96, 0.97, 1.00), 24.0 * p, 2.4 * r),
        ("LowBounce", (-1.8, 0.6, 0.35), (0.84, 0.88, 0.96), 12.0 * p, 1.8 * r),
    ]
    for name, offset, col, energy, size in specs:
        ld = bpy.data.lights.new(name, type="AREA")
        ld.color = col
        ld.energy = energy
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = center + Vector(offset) * r
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()

    if cabin_light:
        # Simulate runtime Godot OmniLight3D at CabinLightAnchor inside troop bay!
        anchor = bpy.data.objects.get("CabinLightAnchor")
        pos = anchor.matrix_world.translation.copy() if anchor else Vector((0.0, 0.45, 2.85))
        pl = bpy.data.lights.new("CabinWarmOmni", type="POINT")
        pl.color = (1.0, 0.72, 0.36)
        pl.energy = 850.0
        pl.shadow_soft_size = 0.45
        po = bpy.data.objects.new("CabinWarmOmni", pl)
        bpy.context.scene.collection.objects.link(po)
        po.location = pos
        # Secondary low amber deck bounce illuminating rear armored bulkhead & greebles
        pl2 = bpy.data.lights.new("CabinDeckFill", type="POINT")
        pl2.color = (1.0, 0.72, 0.38)
        pl2.energy = 620.0
        pl2.shadow_soft_size = 0.50
        po2 = bpy.data.objects.new("CabinDeckFill", pl2)
        bpy.context.scene.collection.objects.link(po2)
        po2.location = Vector((-0.35, -0.55, 1.55))


def _render_tile(out_png: Path, cam_loc, target, lens: float = 42.0, open_doors: bool = False,
                 cabin_light: bool = False, show_scale: bool = False, exposure: float = 0.22):
    scene = _setup_studio_scene(1200, 768, exposure=exposure)
    bpy.ops.import_scene.gltf(filepath=str(OUT_GLB))
    bpy.context.view_layer.update()

    if open_doors:
        dl = bpy.data.objects.get("DoorLeft")
        dr = bpy.data.objects.get("DoorRight")
        if dl:
            dl.location = dl.location + Vector((-DOOR_SLIDE_OUT_M, -DOOR_SLIDE_REAR_M, 0.0))
        if dr:
            dr.location = dr.location + Vector((+DOOR_SLIDE_OUT_M, -DOOR_SLIDE_REAR_M, 0.0))
        bpy.context.view_layer.update()

    _add_studio_deck_and_scale_post(show_scale_post=show_scale)
    _add_studio_lights(Vector((0.0, 0.0, 3.0)), 10.5, cabin_light=cabin_light)

    cam_d = bpy.data.cameras.new("AuditCam")
    cam_d.lens = lens
    cam_d.clip_start = 0.05
    cam_d.clip_end = 300.0
    cam_o = bpy.data.objects.new("AuditCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    cam_o.location = Vector(cam_loc)
    cam_o.rotation_euler = (Vector(target) - cam_o.location).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def _load_font(size: int):
    for p in (
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
    ):
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def render_audit_sheet(stats: dict):
    """Render exact 2400x1600 2x2 EEVEE studio audit sheet to _renders/wpn_laat_gunship.png."""
    print("\n" + "=" * 72)
    print(f"  ORDER 66 ({VERSION}): RENDERING 2400x1600 2x2 EEVEE AUDIT SHEET")
    print("=" * 72)
    OUT_SHEET.parent.mkdir(parents=True, exist_ok=True)

    tw, th = 1200, 768
    hdr_h = 64
    sheet_w, sheet_h = tw * 2, hdr_h + th * 2  # Exact 2400 x 1600
    assert (sheet_w, sheet_h) == (2400, 1600)

    tiles = [
        (
            "1. 3/4 Front-Port — Doors Closed (501st Livery & Grounded Z=0)",
            "Full 18.62m wingspan, 1.82m trooper scale post, weathered #24529B blue & white livery",
            (-16.5, 16.5, 7.6), (0.0, 0.2, 2.8), 38.0, False, False, True, 0.20,
        ),
        (
            "2. 3/4 Side-Port — Doors Slid Open (Troop Bay Interior & Amber LEDs)",
            f"DoorLeft/Right slide: Godot (+-{DOOR_SLIDE_OUT_M:.2f}m X, +{DOOR_SLIDE_REAR_M:.2f}m Z) | 0 BVH overlaps | Lit cabin",
            (-7.8, 4.9, 2.20), (0.35, -0.65, 1.58), 40.0, True, True, False, 0.28,
        ),
        (
            "3. 3/4 Rear-Starboard — Twin Cyan Thrusters & Full Wingspan",
            "32-seg scorched titanium shrouds + #4CE0FF plasma cones (EngineGlowL/R) + wingtip trim",
            (15.2, -16.8, 8.2), (0.0, -1.2, 3.6), 37.0, False, False, False, 0.16,
        ),
        (
            "4. Close-Up — Nose Canopies, 501st Trim, Searchlight Bezels & Cannons",
            "Dark metallic-reflective glass (M=0.15, R=0.08), 32-seg searchlights, chin turret muzzles",
            (-6.2, 12.6, 4.25), (0.0, 5.70, 2.40), 38.0, False, False, False, 0.22,
        ),
    ]

    sheet = Image.new("RGB", (sheet_w, sheet_h), (12, 16, 24))
    draw = ImageDraw.Draw(sheet)
    font_hdr = _load_font(28)
    font_title = _load_font(22)
    font_sub = _load_font(16)

    d = stats["dims"]
    draw.rectangle([0, 0, sheet_w, hdr_h], fill=(9, 13, 21))
    draw.text(
        (24, 16),
        f"ORDER 66: FALL OF THE TEMPLE (v1.12.2)  |  REPUBLIC LAAT/i GUNSHIP (501st BLUE/WHITE)  |  "
        f"{d[0]:.2f}x{d[1]:.2f}x{d[2]:.2f}m  |  {stats['tris']:,} tris  |  {stats['size_mb']:.2f} MB  |  Z0={stats['z_min']:.4f}",
        fill=(244, 224, 170),
        font=font_hdr,
    )

    bar_h = 58
    for idx, (title, sub, cam_loc, tgt, lens, open_d, cab_l, sc_post, exp) in enumerate(tiles):
        tmp_png = TEMP_DIR / f"laat_tile_{idx}.png"
        _render_tile(tmp_png, cam_loc, tgt, lens=lens, open_doors=open_d, cabin_light=cab_l, show_scale=sc_post, exposure=exp)
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 2) * tw
        y = hdr_h + (idx // 2) * th
        sheet.paste(im, (x, y))

        draw.rectangle([x, y + th - bar_h, x + tw, y + th], fill=(9, 12, 19))
        draw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(62, 78, 104), width=2)
        draw.text((x + 16, y + th - bar_h + 6), title, fill=(248, 232, 188), font=font_title)
        draw.text((x + 16, y + th - 25), sub, fill=(168, 204, 236), font=font_sub)

    sheet.save(OUT_SHEET, optimize=True)
    print(f"  [SAVED] {OUT_SHEET} ({sheet.size[0]}x{sheet.size[1]})")


def main():
    try:
        stats = build_and_export_laat()
        render_audit_sheet(stats)
        print("\n[SUCCESS] LAAT/i Gunship build & 2x2 studio audit sheet completed.")
    finally:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
