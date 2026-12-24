"""Headless Blender 5.3.1 asset pipeline for Order 66: Fall of the Temple (v1.11.0).

Builds and exports the Jedi Temple Hangar Fleet:
  5 Colored Astromech Droids (assets/environment/props/, 1.09 m tall, <= 2.5 MB each):
    1. astromech_r2_red.glb     (R4-P17 Crimson Red, ruby emissive)
    2. astromech_r2_gold.glb    (R2-A6 Sunburst Gold-Amber, amber emissive)
    3. astromech_r2_green.glb   (R2-C4 Jedi Consular Emerald Green, emerald emissive)
    4. astromech_r2_black.glb   (R2-Q5 Obsidian & Burnished Copper-Bronze, crimson-amber emissive)
    5. astromech_r2_purple.glb  (R2-M5 Royal Amethyst Purple, violet-cyan emissive)

  7 Parked Eta-2 Actis-Class Interceptors (assets/environment/props/, <= 3.5 MB each):
    6. eta2_anakin.glb          (5.47 m, yellow/grey, R2-D2 dome, folded S-foils, 3-pt tripod gear)
    7. eta2_obiwan.glb          (5.47 m, crimson/grey, R4-P17 dome, folded S-foils, 3-pt tripod gear)
    8. eta2_utapau.glb          (5.47 m, cobalt/grey, bronze R4-G9 dome, folded S-foils, 3-pt tripod gear)
    9. eta2_mustafar.glb        (5.47 m, emerald/grey, cobalt R2 dome, folded S-foils, 3-pt tripod gear)
   10. eta2_mace.glb            (5.47 m, royal amethyst/slate, amethyst R2 dome, folded S-foils, 3-pt tripod gear)
   11. eta2_ahsoka.glb          (5.47 m, crimson/cream, R7-A7 dome, folded S-foils, 3-pt tripod gear)
   12. eta2_yoda.glb            (4.20 m compact lime-green Eta-2, leveled native gear, polished PBR)

  Verification Contact Sheet (_renders/):
    - wpn_hangar_fleet_sheet.png (2880x1800 4x4 EEVEE studio contact sheet + 3 macro close-up panels)

All GLBs are grounded cleanly at Z_min = 0.0000, centered XY, facing -Y Blender (+Z Godot).
Note: Existing astromech_r2.glb is NEVER modified; it is only read for side-by-side comparison.
"""

import argparse
import json
import math
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
VERSION = "v1.11.0"
ORDER66_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
SQUADRONS_ROOT = Path(r"C:\Users\roese\Documents\godot-squadrons")

R2_OBJ_PATH = ORDER66_ROOT / "_tmp_unpack" / "r2-d2-low-poly" / "source" / "Model" / "Model" / "Rtwo_low.obj"
R2_TEX_DIR = ORDER66_ROOT / "_tmp_unpack" / "r2-d2-low-poly" / "textures"

FOTG_DIR = SQUADRONS_ROOT / "assets" / "fotg"
LIVERIES_DIR = SQUADRONS_ROOT / "assets" / "liveries"

PROPS_DIR = ORDER66_ROOT / "assets" / "environment" / "props"
RENDERS_DIR = ORDER66_ROOT / "_renders"

MAX_DROID_MB = 2.5
MAX_SHIP_MB = 3.5

TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_hangar_fleet_"))
TEX_CACHE = {}


# ---------------------------------------------------------------------------
# Scene, Math & Mesh Utilities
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


def apply_all_transforms(objs):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)


def bake_world_transforms_to_mesh(objs):
    """Unparent meshes while preserving exact world transforms, then bake into mesh vertices."""
    bpy.context.view_layer.update()
    world_mats = {o: o.matrix_world.copy() for o in objs}
    for o in objs:
        o.parent = None
        o.matrix_world = world_mats[o]
    bpy.context.view_layer.update()
    # Apply transforms directly on mesh data so multi-user or quaternion modes never surprise us
    for o in objs:
        if o.type != "MESH":
            continue
        if o.data.users > 1:
            o.data = o.data.copy()
        mw = o.matrix_world.copy()
        o.data.transform(mw)
        o.matrix_world = Matrix.Identity(4)
        o.data.update()
    bpy.context.view_layer.update()


def count_tris(objs):
    total = 0
    for obj in objs:
        if obj.type != "MESH":
            continue
        me = obj.data
        me.calc_loop_triangles()
        total += len(me.loop_triangles)
    return total


def set_mesh_shading(obj, smooth=True, edge_split_deg=None):
    me = obj.data
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    if edge_split_deg is not None and smooth:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_sharp = True


def box_uv_project(obj, scale=1.0):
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


def join_objects(objs, name):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1:
        bpy.ops.object.join()
    res = bpy.context.active_object
    res.name = name
    res.data.name = name
    return res


def ground_and_center(objs, target_height=None, target_length_y=None, z_offset=0.0):
    """Scale uniformly (by Z height or Y length), center XY at 0, place bottom at z_offset."""
    bake_world_transforms_to_mesh(objs)
    mn, mx, sz = world_bbox(objs)
    scale = 1.0
    if target_height is not None and sz.z > 1e-6:
        scale = target_height / sz.z
    elif target_length_y is not None and sz.y > 1e-6:
        scale = target_length_y / sz.y

    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    min_z = mn.z
    for o in objs:
        if o.type == "MESH":
            for v in o.data.vertices:
                v.co.x = (v.co.x - cx) * scale
                v.co.y = (v.co.y - cy) * scale
                v.co.z = (v.co.z - min_z) * scale + z_offset
            o.data.update()
    bpy.context.view_layer.update()
    return world_bbox(objs), scale


def verify_glb_info(glb_path: Path):
    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    nodes = []
    with open(glb_path, "rb") as f:
        header = f.read(12)
        if len(header) == 12 and header[:4] == b"glTF":
            chunk_len, chunk_type = struct.unpack("<II", f.read(8))
            if chunk_type == 0x4E4F534A:
                data = json.loads(f.read(chunk_len).decode("utf-8"))
                nodes = [n.get("name", "") for n in data.get("nodes", [])]
    return size_mb, nodes


def export_glb(objs, out_path: Path, max_mb: float, jpeg_quality: int = 88):
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=jpeg_quality,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_animations=False,
    )
    size_mb, nodes = verify_glb_info(out_path)
    tris = count_tris(objs)
    mn, mx, sz = world_bbox(objs)
    print(
        f"  [EXPORT] {out_path.name:26s} | {size_mb:.2f} MB (cap {max_mb:.1f}) | "
        f"{tris:6,d} tris | {sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m | Z_min={mn.z:.4f}"
    )
    if size_mb > max_mb:
        raise RuntimeError(f"Exported {out_path.name} exceeded cap: {size_mb:.2f} MB > {max_mb:.2f} MB")
    return {
        "file": out_path.name,
        "size_mb": round(size_mb, 3),
        "tris": int(tris),
        "dims": [round(sz.x, 4), round(sz.y, 4), round(sz.z, 4)],
        "z_min": round(mn.z, 4),
        "nodes": nodes,
    }


# ---------------------------------------------------------------------------
# Image, HSV Color Remapping & Procedural PBR Helpers (NumPy + PIL)
# ---------------------------------------------------------------------------
def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rgb_to_hsv(rgb: np.ndarray):
    """Vectorized RGB [0,1] -> H [0,360), S [0,1], V [0,1]."""
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    cmax = np.maximum(np.maximum(r, g), b)
    cmin = np.minimum(np.minimum(r, g), b)
    delta = cmax - cmin

    s = np.where(cmax > 1e-6, delta / np.maximum(cmax, 1e-6), 0.0)
    h = np.zeros_like(cmax)
    nz = delta > 1e-6
    mr = nz & (cmax == r)
    mg = nz & (cmax == g) & (~mr)
    mb = nz & (~mr) & (~mg)
    h[mr] = 60.0 * (((g[mr] - b[mr]) / delta[mr]) % 6.0)
    h[mg] = 60.0 * (((b[mg] - r[mg]) / delta[mg]) + 2.0)
    h[mb] = 60.0 * (((r[mb] - g[mb]) / delta[mb]) + 4.0)
    return h % 360.0, s, cmax


def _hsv_to_rgb(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized H [0,360), S [0,1], V [0,1] -> RGB [0,1]."""
    h = h % 360.0
    c = v * s
    x = c * (1.0 - np.abs(((h / 60.0) % 2.0) - 1.0))
    m = v - c
    sector = np.floor(h / 60.0).astype(np.int32) % 6

    r = np.zeros_like(h)
    g = np.zeros_like(h)
    b = np.zeros_like(h)

    s0 = sector == 0
    s1 = sector == 1
    s2 = sector == 2
    s3 = sector == 3
    s4 = sector == 4
    s5 = sector == 5

    r[s0], g[s0], b[s0] = c[s0], x[s0], 0.0
    r[s1], g[s1], b[s1] = x[s1], c[s1], 0.0
    r[s2], g[s2], b[s2] = 0.0, c[s2], x[s2]
    r[s3], g[s3], b[s3] = 0.0, x[s3], c[s3]
    r[s4], g[s4], b[s4] = x[s4], 0.0, c[s4]
    r[s5], g[s5], b[s5] = c[s5], 0.0, x[s5]

    return np.clip(np.stack([r + m, g + m, b + m], axis=-1), 0.0, 1.0)


def _to_rgb(im: Image.Image) -> Image.Image:
    if im.mode == "RGB":
        return im
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bg.paste(im, mask=im.split()[3])
        return bg
    return im.convert("RGB")


def _to_gray(im: Image.Image) -> Image.Image:
    if im.mode == "L":
        return im
    return im.convert("L")


def load_blender_image(path: Path, colorspace: str = "sRGB"):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def prepare_image_file(
    src_path: Path,
    max_dim: int = 1024,
    grayscale: bool = False,
    as_jpeg: bool = False,
    jpeg_quality: int = 90,
    quant_step: int = 0,
    tag: str = "",
) -> Path:
    key = (str(src_path), max_dim, grayscale, as_jpeg, jpeg_quality, quant_step, tag)
    if key in TEX_CACHE and TEX_CACHE[key].exists():
        return TEX_CACHE[key]

    with Image.open(src_path) as im:
        im.load()
        im = _to_gray(im) if grayscale else _to_rgb(im)
        w, h = im.size
        if max(w, h) > max_dim:
            sc = max_dim / float(max(w, h))
            im = im.resize((max(16, int(round(w * sc))), max(16, int(round(h * sc)))), Image.Resampling.LANCZOS)

        if quant_step > 1 and not as_jpeg:
            arr = np.array(im, dtype=np.uint16)
            arr = ((arr + (quant_step // 2)) // quant_step * quant_step).clip(0, 255).astype(np.uint8)
            im = Image.fromarray(arr, mode="L" if grayscale else "RGB")

        ext = ".jpg" if as_jpeg else ".png"
        stem = f"{src_path.stem}_{tag}_{max_dim}"
        safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in stem)
        out_file = TEMP_DIR / f"{safe}{ext}"
        if as_jpeg:
            im.save(out_file, format="JPEG", quality=jpeg_quality, optimize=True)
        else:
            im.save(out_file, format="PNG", optimize=True, compress_level=9)

    TEX_CACHE[key] = out_file
    return out_file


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


def build_pbr_material(
    name: str,
    base_color_path: Path = None,
    normal_path: Path = None,
    roughness_path: Path = None,
    metallic_path: Path = None,
    orm_path: Path = None,
    emissive_path: Path = None,
    base_color_val=(0.75, 0.75, 0.75, 1.0),
    metallic_val: float = 0.0,
    roughness_val: float = 0.5,
    normal_strength: float = 1.0,
    emission_strength: float = 0.0,
    emission_color=(0.0, 0.0, 0.0, 1.0),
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

    def _add_tex(path: Path, cs: str, loc):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.location = loc
        node.image = load_blender_image(path, cs)
        return node

    if base_color_path and base_color_path.exists():
        n_bc = _add_tex(base_color_path, "sRGB", (-320, 280))
        nt.links.new(n_bc.outputs["Color"], bsdf.inputs["Base Color"])

    if orm_path and orm_path.exists():
        n_orm = _add_tex(orm_path, "Non-Color", (-460, 20))
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        sep.location = (-120, 20)
        nt.links.new(n_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    else:
        if metallic_path and metallic_path.exists():
            n_m = _add_tex(metallic_path, "Non-Color", (-320, 40))
            nt.links.new(n_m.outputs["Color"], bsdf.inputs["Metallic"])
        if roughness_path and roughness_path.exists():
            n_r = _add_tex(roughness_path, "Non-Color", (-320, -180))
            nt.links.new(n_r.outputs["Color"], bsdf.inputs["Roughness"])

    if normal_path and normal_path.exists():
        n_n = _add_tex(normal_path, "Non-Color", (-480, -400))
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-100, -400)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(n_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emissive_path and emissive_path.exists():
        n_e = _add_tex(emissive_path, "sRGB", (-320, -640))
        nt.links.new(n_e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength if emission_strength > 0 else 2.5
    elif emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


# ---------------------------------------------------------------------------
# BMesh Film-Reference Hard-Surface Primitives (>= 24 segs, beveled)
# ---------------------------------------------------------------------------
def new_mesh_obj(name: str, bm: bmesh.types.BMesh, mat=None, smooth=True, edge_split_deg=36, uv_scale=1.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if mat is not None:
        me.materials.append(mat)
    box_uv_project(obj, scale=uv_scale)
    set_mesh_shading(obj, smooth=smooth, edge_split_deg=edge_split_deg)
    return obj


def bm_add_beveled_box(bm, size, center=(0, 0, 0), rot=(0, 0, 0), bevel=0.008, segments=2, mat_idx=0):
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


def bm_add_lathe(bm, profile_rz, segs=24, center=(0, 0, 0), rot=(0, 0, 0),
                 cap_bottom=True, cap_top=True, mat_idx=0, octagonal=False, scale_xy=(1.0, 1.0)):
    if octagonal:
        segs = 8
    rings = []
    for r, z in profile_rz:
        ring = []
        for i in range(segs):
            ang = (2.0 * math.pi * i) / segs + (math.pi / segs if octagonal else 0.0)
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


def bm_add_cylinder_beveled(bm, radius, depth, segs=24, bevel=0.004, center=(0, 0, 0), rot=(0, 0, 0), mat_idx=0):
    b = min(bevel, radius * 0.32, depth * 0.32)
    hz = depth * 0.5
    prof = [(radius - b, -hz), (radius, -hz + b), (radius, hz - b), (radius - b, hz)]
    return bm_add_lathe(bm, prof, segs=segs, center=center, rot=rot, mat_idx=mat_idx)


def _strut_rotation_from_vec(vec: Vector) -> Euler:
    """Euler XYZ that maps local +Z onto vec."""
    d = vec.normalized()
    return d.to_track_quat("Z", "Y").to_euler("XYZ")


def bm_add_strut_between(bm, p0: Vector, p1: Vector, radius: float, segs: int = 24,
                         bevel: float = 0.003, mat_idx: int = 0, profile_extra=None,
                         cap_bottom: bool = False, cap_top: bool = False):
    """Create a 24-seg beveled cylinder or multi-ring lathe oriented cleanly from p0 to p1."""
    vec = p1 - p0
    length = vec.length
    if length < 1e-5:
        return
    mid = (p0 + p1) * 0.5
    rot = _strut_rotation_from_vec(vec)
    if profile_extra is not None:
        prof = [(r, (f - 0.5) * length) for (r, f) in profile_extra]
        bm_add_lathe(bm, prof, segs=segs, center=tuple(mid), rot=tuple(rot),
                     cap_bottom=cap_bottom, cap_top=cap_top, mat_idx=mat_idx)
    elif bevel > 0.0 and (cap_bottom or cap_top):
        b = min(bevel, radius * 0.32, length * 0.32)
        hz = length * 0.5
        prof = [(radius - b, -hz), (radius, -hz + b), (radius, hz - b), (radius - b, hz)]
        bm_add_lathe(bm, prof, segs=segs, center=tuple(mid), rot=tuple(rot),
                     cap_bottom=cap_bottom, cap_top=cap_top, mat_idx=mat_idx)
    else:
        hz = length * 0.5
        prof = [(radius, -hz), (radius, hz)]
        bm_add_lathe(bm, prof, segs=segs, center=tuple(mid), rot=tuple(rot),
                     cap_bottom=cap_bottom, cap_top=cap_top, mat_idx=mat_idx)


def bm_add_swept_hose(bm, points, radius: float, segs: int = 24, mat_idx: int = 0):
    """Sweep a smooth 24-seg circular hydraulic hose along a 3D polyline."""
    pts = [Vector(p) for p in points]
    if len(pts) < 2:
        return
    rings = []
    prev_n = None
    for idx, p in enumerate(pts):
        if idx == 0:
            t = (pts[1] - pts[0]).normalized()
        elif idx == len(pts) - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = ((pts[idx + 1] - pts[idx]).normalized() + (pts[idx] - pts[idx - 1]).normalized()).normalized()
        if prev_n is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
            n = t.cross(ref).normalized()
        else:
            # Parallel transport
            n = (prev_n - t * prev_n.dot(t))
            if n.length < 1e-5:
                ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
                n = t.cross(ref).normalized()
            else:
                n.normalize()
        b = t.cross(n).normalized()
        prev_n = n
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            offset = (n * math.cos(ang) + b * math.sin(ang)) * radius
            ring.append(bm.verts.new(p + offset))
        rings.append(ring)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i])).material_index = mat_idx
    # Cap both ends
    c0 = bm.verts.new(pts[0])
    c1 = bm.verts.new(pts[-1])
    for i in range(segs):
        ni = (i + 1) % segs
        bm.faces.new((c0, rings[0][ni], rings[0][i])).material_index = mat_idx
        bm.faces.new((c1, rings[-1][i], rings[-1][ni])).material_index = mat_idx


# ---------------------------------------------------------------------------
# PART 1: 5 COLORED ASTROMECH DROIDS (1.09 m tall, <= 2.5 MB each)
# ---------------------------------------------------------------------------
ASTROMECH_VARIANTS = {
    "astromech_r2_red": {
        "title": "R4-P17 Crimson Red",
        "hue_deg": 354.0,
        "sat_mult": 1.14,
        "sat_cap": 0.88,
        "val_mult": 0.98,
        "val_cap": 0.86,
        "obsidian_hull": False,
        "emissive_blue_rgb": (1.00, 0.16, 0.22),
        "emissive_red_rgb": (1.00, 0.12, 0.16),
    },
    "astromech_r2_gold": {
        "title": "R2-A6 Sunburst Gold",
        "hue_deg": 39.0,
        "sat_mult": 1.22,
        "sat_cap": 0.93,
        "val_mult": 1.66,
        "val_cap": 0.95,
        "obsidian_hull": False,
        "emissive_blue_rgb": (1.00, 0.70, 0.14),
        "emissive_red_rgb": (1.00, 0.42, 0.08),
    },
    "astromech_r2_green": {
        "title": "R2-C4 Consular Green",
        "hue_deg": 146.0,
        "sat_mult": 1.06,
        "sat_cap": 0.86,
        "val_mult": 0.96,
        "val_cap": 0.78,
        "obsidian_hull": False,
        "emissive_blue_rgb": (0.14, 1.00, 0.44),
        "emissive_red_rgb": (0.28, 1.00, 0.56),
    },
    "astromech_r2_black": {
        "title": "R2-Q5 Obsidian & Copper",
        "hue_deg": 28.0,
        "sat_mult": 0.98,
        "sat_min": 0.54,
        "sat_cap": 0.78,
        "val_mult": 1.54,
        "val_cap": 0.86,
        "obsidian_hull": True,
        "emissive_blue_rgb": (1.00, 0.44, 0.06),
        "emissive_red_rgb": (1.00, 0.10, 0.06),
    },
    "astromech_r2_purple": {
        "title": "R2-M5 Royal Amethyst",
        "hue_deg": 277.0,
        "sat_mult": 1.05,
        "sat_cap": 0.84,
        "val_mult": 1.18,
        "val_cap": 0.78,
        "obsidian_hull": False,
        "emissive_blue_rgb": (0.68, 0.34, 1.00),
        "emissive_red_rgb": (0.24, 0.88, 1.00),
    },
}


def _build_r2_variant_textures(variant_key: str, cfg: dict):
    """Surgical HSV remap at 2048px -> Lanczos 1024px with 0.45 AO multiply + tinted emissive + compact ORM."""
    work_dim = 2048
    out_bc_dim = 1024

    with Image.open(R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_BaseColor.png") as im:
        bc_im = _to_rgb(im).resize((work_dim, work_dim), Image.Resampling.LANCZOS)
    with Image.open(R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_AO.png") as im:
        ao_im = _to_gray(im).resize((work_dim, work_dim), Image.Resampling.LANCZOS)

    rgb = np.array(bc_im, dtype=np.float32) / 255.0
    ao = np.array(ao_im, dtype=np.float32) / 255.0

    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]
    h, s, v = _rgb_to_hsv(rgb)

    # Smooth feathered cobalt-blue trim mask: H in [195, 255], S > 0.28 (soft shoulder from 0.16), B > R + 0.06
    h_mask = _smoothstep(192.0, 200.0, h) * (1.0 - _smoothstep(250.0, 258.0, h))
    s_mask = _smoothstep(0.18, 0.30, s)
    br_mask = _smoothstep(0.032, 0.075, b - r)
    blue_w = np.clip(h_mask * s_mask * br_mask, 0.0, 1.0)

    # Remapped cobalt trim color (preserves all weathering, scratches, scuffs & luminance modulation!)
    h_new = np.full_like(h, cfg["hue_deg"]) + (h - 229.0) * 0.28
    s_new = np.clip(s * cfg["sat_mult"], cfg.get("sat_min", 0.0), cfg["sat_cap"])
    v_new = np.clip(v * cfg["val_mult"], 0.0, cfg["val_cap"])
    trim_rgb = _hsv_to_rgb(h_new, s_new, v_new)

    if cfg.get("obsidian_hull", False):
        # Protect copper ankle hoses (H in [12, 54], S > 0.22, R > B + 0.08)
        copper_w = (
            _smoothstep(10.0, 18.0, h)
            * (1.0 - _smoothstep(48.0, 58.0, h))
            * _smoothstep(0.20, 0.32, s)
            * _smoothstep(0.05, 0.10, r - b)
        )
        # Darken neutral white/silver hull panels to satin charcoal-obsidian (V * 0.24) while keeping seams crisp
        hull_w = np.clip((1.0 - blue_w) * (1.0 - copper_w), 0.0, 1.0)
        # Preserve faint dark-steel nuance: slight blue-charcoal cast on darkened hull
        v_obs = np.where(v > 0.06, 0.025 + (v - 0.06) * 0.24, v * 0.42)
        s_obs = np.clip(s * 0.55 + 0.05, 0.0, 0.20)
        h_obs = np.full_like(h, 218.0)
        obs_rgb = _hsv_to_rgb(h_obs, s_obs, v_obs)
        base_rgb = rgb * (1.0 - hull_w[:, :, None]) + obs_rgb * hull_w[:, :, None]
        out_rgb = base_rgb * (1.0 - blue_w[:, :, None]) + trim_rgb * blue_w[:, :, None]
    else:
        out_rgb = rgb * (1.0 - blue_w[:, :, None]) + trim_rgb * blue_w[:, :, None]

    # Multiply 0.45 AO cleanly into BaseColor (matching existing astromech_r2.glb)
    ao_factor = (1.0 - 0.45) + 0.45 * ao
    out_rgb = np.clip(out_rgb * ao_factor[:, :, None], 0.0, 1.0)

    bc_out_im = Image.fromarray(np.clip(out_rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB").resize(
        (out_bc_dim, out_bc_dim), Image.Resampling.LANCZOS
    )
    bc_path = TEMP_DIR / f"{variant_key}_bc.jpg"
    bc_out_im.save(bc_path, format="JPEG", quality=90, optimize=True)

    # Emissive tinting (512px PNG -> ~12-18 KB!)
    with Image.open(R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_Emissive.png") as im:
        em_im = _to_rgb(im).resize((512, 512), Image.Resampling.LANCZOS)
    em_arr = np.array(em_im, dtype=np.float32) / 255.0
    em_lum = em_arr.max(axis=-1)
    is_red_led = _smoothstep(0.08, 0.25, em_arr[:, :, 0] - em_arr[:, :, 2])
    c_blue = np.array(cfg["emissive_blue_rgb"], dtype=np.float32)[None, None, :]
    c_red = np.array(cfg["emissive_red_rgb"], dtype=np.float32)[None, None, :]
    em_tinted = (c_blue * (1.0 - is_red_led[:, :, None]) + c_red * is_red_led[:, :, None]) * em_lum[:, :, None]
    em_path = TEMP_DIR / f"{variant_key}_em.png"
    Image.fromarray(np.clip(em_tinted * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        em_path, format="PNG", optimize=True, compress_level=9
    )

    # Metallic & Roughness -> packed single ORM PNG (R=AO, G=Roughness, B=Metallic) at 512px (super crisp & small!)
    orm_dim = 512
    with Image.open(R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_Metallic.png") as im:
        mt_arr = np.array(_to_gray(im).resize((orm_dim, orm_dim), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    with Image.open(R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_Roughness.png") as im:
        rg_arr = np.array(_to_gray(im).resize((orm_dim, orm_dim), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    ao_orm = np.array(ao_im.resize((orm_dim, orm_dim), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

    if cfg.get("obsidian_hull", False):
        # Downsample masks to orm_dim for satin gunmetal hull + gleaming burnished bronze trim
        bw_orm = np.array(
            Image.fromarray(np.clip(blue_w * 255.0, 0, 255).astype(np.uint8), mode="L").resize(
                (orm_dim, orm_dim), Image.Resampling.LANCZOS
            ),
            dtype=np.float32,
        ) / 255.0
        cw_orm = np.array(
            Image.fromarray(np.clip(copper_w * 255.0, 0, 255).astype(np.uint8), mode="L").resize(
                (orm_dim, orm_dim), Image.Resampling.LANCZOS
            ),
            dtype=np.float32,
        ) / 255.0
        hw_orm = np.clip((1.0 - bw_orm) * (1.0 - cw_orm), 0.0, 1.0)
        # Subtle gunmetal sheen on obsidian hull (boost matte white metallic slightly, tighten roughness)
        mt_arr = np.clip(mt_arr + hw_orm * 0.24 * (1.0 - mt_arr) + bw_orm * 0.62 * (1.0 - mt_arr), 0.0, 0.95)
        rg_arr = np.clip(rg_arr * (1.0 - hw_orm * 0.18) * (1.0 - bw_orm * 0.26), 0.16, 0.85)

    orm_rgb = np.stack([ao_orm, rg_arr, mt_arr], axis=-1)
    orm_path = TEMP_DIR / f"{variant_key}_orm.png"
    Image.fromarray(np.clip(orm_rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        orm_path, format="PNG", optimize=True, compress_level=9
    )

    # Shared Normal map: 1024px crisp PNG with mild 4-level quantization (~1.4 deg precision, ~400 KB)
    nm_path = prepare_image_file(
        R2_TEX_DIR / "Rtwo_lownew_Rtwo_low1_Normal.png",
        max_dim=1024,
        grayscale=False,
        as_jpeg=False,
        quant_step=4,
        tag="r2_norm_q4",
    )

    return bc_path, orm_path, nm_path, em_path


def build_astromech_variant(variant_key: str):
    cfg = ASTROMECH_VARIANTS[variant_key]
    print(f"\n[DROID] Building {variant_key}.glb ({cfg['title']}) ...")
    reset_scene()

    bpy.ops.wm.obj_import(filepath=str(R2_OBJ_PATH))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, f"Astromech_{variant_key.split('_')[-1].upper()}")
    apply_all_transforms([obj])

    bc_path, orm_path, nm_path, em_path = _build_r2_variant_textures(variant_key, cfg)
    mat = build_pbr_material(
        f"Mat_{variant_key}",
        base_color_path=bc_path,
        orm_path=orm_path,
        normal_path=nm_path,
        emissive_path=em_path,
        emission_strength=3.4,
        coat_weight=0.18 if cfg.get("obsidian_hull", False) else 0.08,
        coat_roughness=0.18,
    )
    obj.data.materials.clear()
    obj.data.materials.append(mat)

    ground_and_center([obj], target_height=1.09, z_offset=0.0)
    return export_glb([obj], PROPS_DIR / f"{variant_key}.glb", max_mb=MAX_DROID_MB)


# ---------------------------------------------------------------------------
# PART 2: 6 FULL-SIZE PARKED ETA-2 ACTIS-CLASS INTERCEPTORS (5.47 m, <= 3.5 MB)
# ---------------------------------------------------------------------------
def _make_tinted_dome_texture(src_path: Path, variant_key: str, mode: str) -> Path:
    """Create crisp HSV-remapped astromech dome textures preserving silver metal & optics."""
    out_path = TEMP_DIR / f"dome_{variant_key}.jpg"
    if out_path.exists():
        return out_path

    with Image.open(src_path) as im:
        im.load()
        im_rgb = _to_rgb(im).copy()
        if max(im_rgb.size) > 512:
            im_rgb = im_rgb.resize((512, 512), Image.Resampling.LANCZOS)
    rgb = np.array(im_rgb, dtype=np.float32) / 255.0
    h, s, v = _rgb_to_hsv(rgb)
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    if mode == "bronze_r4":
        # Remap Obi-Wan's burgundy-red R4 dome panels -> burnished bronze-copper (R4-G9)
        red_h = np.maximum(1.0 - _smoothstep(18.0, 28.0, h), _smoothstep(332.0, 342.0, h))
        mask = red_h * _smoothstep(0.24, 0.36, s) * _smoothstep(0.06, 0.14, r - b)
        h_new = np.full_like(h, 25.0)
        s_new = np.clip(s * 0.86, 0.48, 0.76)
        v_new = np.clip(v * 1.48, 0.0, 0.82)
        remapped = _hsv_to_rgb(h_new, s_new, v_new)
        rgb = rgb * (1.0 - mask[:, :, None]) + remapped * mask[:, :, None]
    elif mode == "amethyst_r2":
        # Remap Anakin's cobalt-blue R2 dome panels -> Mace Windu royal amethyst purple
        blue_h = _smoothstep(195.0, 205.0, h) * (1.0 - _smoothstep(250.0, 260.0, h))
        mask = blue_h * _smoothstep(0.24, 0.36, s) * _smoothstep(0.06, 0.14, b - r)
        h_new = np.full_like(h, 276.0)
        s_new = np.clip(s * 0.96, 0.45, 0.82)
        v_new = np.clip(v * 1.24, 0.0, 0.80)
        remapped = _hsv_to_rgb(h_new, s_new, v_new)
        rgb = rgb * (1.0 - mask[:, :, None]) + remapped * mask[:, :, None]
    elif mode == "cobalt_r2":
        # Clean vibrant sapphire-cobalt R2 dome for Mustafar
        blue_h = _smoothstep(195.0, 205.0, h) * (1.0 - _smoothstep(250.0, 260.0, h))
        mask = blue_h * _smoothstep(0.24, 0.36, s) * _smoothstep(0.06, 0.14, b - r)
        h_new = np.full_like(h, 222.0)
        s_new = np.clip(s * 1.08, 0.55, 0.90)
        v_new = np.clip(v * 1.18, 0.0, 0.84)
        remapped = _hsv_to_rgb(h_new, s_new, v_new)
        rgb = rgb * (1.0 - mask[:, :, None]) + remapped * mask[:, :, None]

    Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        out_path, format="JPEG", quality=92, optimize=True
    )
    return out_path


def _get_landing_gear_materials():
    """Create crisp procedural PBR materials for the sculpted 3-point retractable tripod landing gear."""
    size = 256
    mats = {}

    # 1. Dark Kuat Gunmetal Hydraulic Housing
    if "gear_gunmetal" not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=301)
        fine = _fbm(size, (16, 32, 64), seed=302)
        # Directional brushed machining streaks
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        brush = _fbm(size, (4, 16, 64), seed=303) * 0.5 + 0.5 * np.sin(yy * 90.0 * math.pi + n1 * 3.0) * 0.5 + 0.25
        base = np.array([0.16, 0.175, 0.195], dtype=np.float32)[None, None, :]
        albedo = np.clip(base * (0.78 + 0.38 * n1[:, :, None] + 0.10 * fine[:, :, None]), 0.06, 0.32)
        rough = np.clip(0.30 + 0.20 * fine + 0.08 * (1.0 - n1), 0.22, 0.56)
        metal = np.clip(0.84 - 0.10 * (1.0 - n1), 0.68, 0.92)
        height = 0.55 * fine + 0.35 * brush + 0.10 * n1

        bc_p = TEMP_DIR / "gear_gunmetal_bc.jpg"
        nm_p = TEMP_DIR / "gear_gunmetal_n.png"
        orm_p = TEMP_DIR / "gear_gunmetal_orm.png"
        Image.fromarray(np.clip(albedo * 255, 0, 255).astype(np.uint8), mode="RGB").save(bc_p, format="JPEG", quality=90)
        Image.fromarray(_height_to_normal(height, strength=1.5), mode="RGB").save(nm_p, format="PNG", optimize=True, compress_level=9)
        orm_arr = np.stack([np.ones_like(rough), rough, metal], axis=-1)
        Image.fromarray(np.clip(orm_arr * 255, 0, 255).astype(np.uint8), mode="RGB").save(orm_p, format="PNG", optimize=True, compress_level=9)
        TEX_CACHE["gear_gunmetal"] = (bc_p, orm_p, nm_p)

    bc_p, orm_p, nm_p = TEX_CACHE["gear_gunmetal"]
    mats["gunmetal"] = build_pbr_material(
        "Mat_Gear_Gunmetal",
        base_color_path=bc_p,
        orm_path=orm_p,
        normal_path=nm_p,
        normal_strength=0.65,
    )

    # 2. Bright Polished Chrome Inner Damper Piston
    mats["chrome"] = build_pbr_material(
        "Mat_Gear_Chrome",
        base_color_val=(0.86, 0.88, 0.91, 1.0),
        metallic_val=0.98,
        roughness_val=0.10,
        coat_weight=0.45,
        coat_roughness=0.05,
    )

    # 3. Vulcanized Dark Durasteel / Rubber Tread Pad
    if "gear_tread" not in TEX_CACHE:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        grain = _fbm(size, (8, 16, 32, 64), seed=311)
        ribs = 0.5 + 0.5 * np.sin((xx * 24.0 + yy * 24.0) * math.pi)
        albedo = np.clip(np.array([0.09, 0.095, 0.105])[None, None, :] * (0.75 + 0.45 * grain[:, :, None]), 0.04, 0.22)
        rough = np.clip(0.56 + 0.22 * grain - 0.10 * ribs, 0.42, 0.82)
        metal = np.full_like(rough, 0.28)
        height = 0.55 * ribs + 0.45 * grain
        bc_p = TEMP_DIR / "gear_tread_bc.jpg"
        nm_p = TEMP_DIR / "gear_tread_n.png"
        orm_p = TEMP_DIR / "gear_tread_orm.png"
        Image.fromarray(np.clip(albedo * 255, 0, 255).astype(np.uint8), mode="RGB").save(bc_p, format="JPEG", quality=88)
        Image.fromarray(_height_to_normal(height, strength=2.2), mode="RGB").save(nm_p, format="PNG", optimize=True, compress_level=9)
        orm_arr = np.stack([np.ones_like(rough), rough, metal], axis=-1)
        Image.fromarray(np.clip(orm_arr * 255, 0, 255).astype(np.uint8), mode="RGB").save(orm_p, format="PNG", optimize=True, compress_level=9)
        TEX_CACHE["gear_tread"] = (bc_p, orm_p, nm_p)

    bc_p, orm_p, nm_p = TEX_CACHE["gear_tread"]
    mats["pad"] = build_pbr_material(
        "Mat_Gear_PadTread",
        base_color_path=bc_p,
        orm_path=orm_p,
        normal_path=nm_p,
        normal_strength=0.80,
    )

    # 4. Braided Hydraulic Hose
    mats["hose"] = build_pbr_material(
        "Mat_Gear_Hose",
        base_color_val=(0.055, 0.060, 0.068, 1.0),
        metallic_val=0.22,
        roughness_val=0.48,
    )

    # 5. Burnished Brass/Copper Hydraulic Fitting Accent
    mats["brass"] = build_pbr_material(
        "Mat_Gear_BrassFitting",
        base_color_val=(0.68, 0.48, 0.24, 1.0),
        metallic_val=0.90,
        roughness_val=0.28,
    )

    return mats


def _raycast_hull_underside(hull_obj, x: float, y: float, half_w: float = 0.05, half_l: float = 0.05, fallback: float = 0.94):
    """Exact Blender raycast straight up (+Z) across mount footprint to seat bay collars 100% flush with zero air gap."""
    sample_pts = [
        (x, y),
        (x - half_w, y - half_l),
        (x + half_w, y - half_l),
        (x - half_w, y + half_l),
        (x + half_w, y + half_l),
    ]
    z_bots = []
    z_tops = []
    for sx, sy in sample_pts:
        hb, lb, _, _ = hull_obj.ray_cast(Vector((sx, sy, 0.0)), Vector((0.0, 0.0, 1.0)))
        ht, lt, _, _ = hull_obj.ray_cast(Vector((sx, sy, 3.0)), Vector((0.0, 0.0, -1.0)))
        if hb:
            z_bots.append(lb.z)
        if ht:
            z_tops.append(lt.z)
    if not z_bots:
        return fallback, fallback + 0.40
    # Use the highest underside sample so EVERY corner embeds cleanly inside the hull skin, clamped safely below z_top!
    z_bot = max(z_bots)
    z_top = min(z_tops) if z_tops else (z_bot + 0.40)
    return z_bot, z_top


def _add_octagonal_landing_pad(bm, cx: float, cy: float, radius_x: float, radius_y: float,
                               mat_gun: int = 0, mat_pad: int = 2, mat_brass: int = 4):
    """Build a heavy film-quality multi-tier chamfered octagonal landing foot pad grounded at exact Z = 0.0000."""
    # Sole tread plate (Z = 0.000 .. 0.028)
    sole_prof = [
        (0.94, 0.000),
        (1.00, 0.008),
        (1.00, 0.024),
        (0.92, 0.032),
    ]
    bm_add_lathe(
        bm,
        [(r * radius_x, z) for r, z in sole_prof],
        octagonal=True,
        center=(cx, cy, 0.0),
        mat_idx=mat_pad,
        scale_xy=(1.0, radius_y / max(radius_x, 1e-4)),
    )
    # Upper beveled durasteel armor shroud cap (Z = 0.026 .. 0.064)
    cap_prof = [
        (0.90, 0.026),
        (0.92, 0.034),
        (0.76, 0.056),
        (0.60, 0.066),
    ]
    bm_add_lathe(
        bm,
        [(r * radius_x, z) for r, z in cap_prof],
        octagonal=True,
        center=(cx, cy, 0.0),
        mat_idx=mat_gun,
        scale_xy=(1.0, radius_y / max(radius_x, 1e-4)),
    )
    # 4 corner armor gusset ribs on the octagonal cap
    for a_deg in (45, 135, 225, 315):
        ang = math.radians(a_deg)
        gx = cx + math.cos(ang) * radius_x * 0.62
        gy = cy + math.sin(ang) * radius_y * 0.62
        bm_add_beveled_box(
            bm, (0.042, 0.022, 0.024), center=(gx, gy, 0.052), rot=(0.0, 0.0, ang), bevel=0.004, segments=1, mat_idx=mat_gun
        )
    # Central spherical ankle socket collar + clevis cheeks (Z = 0.062 .. 0.116)
    bm_add_cylinder_beveled(bm, 0.046, 0.024, segs=24, bevel=0.004, center=(cx, cy, 0.072), mat_idx=mat_gun)
    for side in (-1.0, 1.0):
        bm_add_beveled_box(
            bm, (0.016, 0.054, 0.048), center=(cx + side * 0.034, cy, 0.095), bevel=0.003, segments=1, mat_idx=mat_gun
        )
    # Horizontal stainless/brass ankle clevis axle bolt (24-seg curved hub)
    bm_add_strut_between(
        bm, Vector((cx - 0.048, cy, 0.102)), Vector((cx + 0.048, cy, 0.102)),
        radius=0.014, segs=24, bevel=0.002, mat_idx=mat_brass, cap_bottom=True, cap_top=True
    )


def _add_oleo_strut_assembly(
    bm,
    p_top: Vector,
    p_bot: Vector,
    outer_r: float,
    inner_r: float,
    scissor_dir: Vector,
    hose_side: Vector,
    mat_gun: int = 0,
    mat_chrome: int = 1,
    mat_hose: int = 3,
    mat_brass: int = 4,
):
    """Build a multi-stage 24-seg telescoping hydraulic shock strut with collars, chrome piston, scissor torque link, and braided hose."""
    axis = (p_bot - p_top).normalized()
    total_len = (p_bot - p_top).length

    # Upper outer shock barrel (0% .. 60% down) with stepped machined flange collars (lean 7-ring 24-seg profile)
    p_barrel_end = p_top + axis * (total_len * 0.60)
    barrel_profile = [
        (outer_r * 1.24, 0.00),
        (outer_r * 1.24, 0.14),
        (outer_r * 1.00, 0.18),
        (outer_r * 1.00, 0.50),
        (outer_r * 1.18, 0.54),
        (outer_r * 1.18, 0.64),
        (outer_r * 0.98, 0.68),
        (outer_r * 1.14, 0.94),
        (outer_r * 0.88, 1.00),
    ]
    bm_add_strut_between(bm, p_top, p_barrel_end, outer_r, segs=24, mat_idx=mat_gun, profile_extra=barrel_profile, cap_bottom=False, cap_top=True)

    # Brass gland nut / wiper seal ring at bottom of outer barrel
    p_gland0 = p_top + axis * (total_len * 0.585)
    p_gland1 = p_top + axis * (total_len * 0.640)
    bm_add_strut_between(bm, p_gland0, p_gland1, inner_r * 1.30, segs=24, bevel=0.0, mat_idx=mat_brass, cap_bottom=False, cap_top=True)

    # Gleaming bright chrome inner oleo damper piston (58% .. 100%)
    p_piston0 = p_top + axis * (total_len * 0.58)
    bm_add_strut_between(bm, p_piston0, p_bot, inner_r, segs=24, bevel=0.0, mat_idx=mat_chrome, cap_bottom=False, cap_top=False)

    # Lower ankle clamp collar above the clevis
    p_low0 = p_top + axis * (total_len * 0.88)
    p_low1 = p_top + axis * (total_len * 0.96)
    bm_add_strut_between(bm, p_low0, p_low1, inner_r * 1.38, segs=24, bevel=0.0, mat_idx=mat_gun, cap_bottom=True, cap_top=True)

    # Hinged 2-piece Scissor Torque Link (chamfered structural bars + 24-seg brass pivot pin!)
    sdir = (scissor_dir - axis * scissor_dir.dot(axis)).normalized()
    p_up_lug = p_top + axis * (total_len * 0.54) + sdir * (outer_r * 1.10)
    p_lo_lug = p_top + axis * (total_len * 0.90) + sdir * (inner_r * 1.30)
    p_knee = (p_up_lug + p_lo_lug) * 0.5 + sdir * 0.088
    for pa, pb in ((p_up_lug, p_knee), (p_lo_lug, p_knee)):
        v_arm = pb - pa
        bm_add_beveled_box(
            bm,
            (0.022, 0.014, v_arm.length),
            center=tuple((pa + pb) * 0.5),
            rot=tuple(_strut_rotation_from_vec(v_arm)),
            bevel=0.003,
            segments=1,
            mat_idx=mat_gun,
        )
    pin_axis = axis.cross(sdir).normalized()
    bm_add_strut_between(
        bm, p_knee - pin_axis * 0.022, p_knee + pin_axis * 0.022, 0.011, segs=24, bevel=0.0, mat_idx=mat_brass, cap_bottom=True, cap_top=True
    )

    # Swept 24-seg flexible hydraulic pressure hose routed cleanly along the side of the strut
    hdir = (hose_side - axis * hose_side.dot(axis)).normalized()
    hose_pts = [
        p_top + axis * (total_len * 0.16) + hdir * (outer_r * 1.15),
        p_top + axis * (total_len * 0.44) + hdir * (outer_r * 1.46),
        p_top + axis * (total_len * 0.70) + hdir * (outer_r * 1.54) + sdir * 0.022,
        p_top + axis * (total_len * 0.88) + hdir * (inner_r * 1.35),
    ]
    bm_add_swept_hose(bm, hose_pts, radius=0.0085, segs=24, mat_idx=mat_hose)


def build_eta2_landing_gear(hull_obj):
    """Sculpt film-reference 3-point retractable tripod landing gear beneath the scaled Eta-2 (belly at Z=0.78m).
    Uses exact hull.ray_cast() so every bay collar & drag brace embeds 100% flush with ZERO floating gaps or poke-through."""
    mats = _get_landing_gear_materials()
    # Material indices: 0=gunmetal, 1=chrome, 2=pad, 3=hose, 4=brass
    bm = bmesh.new()

    # ------------------------------------------------------------------
    # 1. FORWARD NOSE GEAR STRUT (centered X = 0.0, forward cockpit chin bay)
    # ------------------------------------------------------------------
    fwd_bay_y = 0.38
    fwd_zb, fwd_zt = _raycast_hull_underside(hull_obj, 0.0, fwd_bay_y, half_w=0.09, half_l=0.11, fallback=0.94)
    fwd_bay_z = min(fwd_zb + 0.020, fwd_zt - 0.08)
    fwd_pad_x, fwd_pad_y = 0.0, -0.18

    # Recessed beveled mounting bay collar box + flanking open bay doors
    bm_add_beveled_box(bm, (0.22, 0.28, 0.068), center=(0.0, fwd_bay_y, fwd_bay_z + 0.014), bevel=0.008, segments=1, mat_idx=0)
    bm_add_strut_between(
        bm, Vector((0.0, fwd_bay_y, fwd_bay_z - 0.036)), Vector((0.0, fwd_bay_y, fwd_bay_z + 0.020)),
        radius=0.084, segs=24, bevel=0.0, mat_idx=0, cap_bottom=True, cap_top=False
    )
    for side in (-1.0, 1.0):
        bm_add_beveled_box(
            bm,
            (0.016, 0.26, 0.13),
            center=(side * 0.135, fwd_bay_y, fwd_bay_z - 0.056),
            rot=(0.0, side * math.radians(-18.0), 0.0),
            bevel=0.003,
            segments=1,
            mat_idx=0,
        )

    p_fwd_top = Vector((0.0, fwd_bay_y, fwd_bay_z - 0.015))
    p_fwd_ankle = Vector((fwd_pad_x, fwd_pad_y, 0.102))
    _add_oleo_strut_assembly(
        bm,
        p_top=p_fwd_top,
        p_bot=p_fwd_ankle,
        outer_r=0.044,
        inner_r=0.028,
        scissor_dir=Vector((0.0, 1.0, 0.0)),
        hose_side=Vector((1.0, 0.0, 0.0)),
    )

    # Twin aft diagonal folding drag-brace linkages anchoring flush into cockpit belly behind nose bay
    p_fwd_mid = p_fwd_top.lerp(p_fwd_ankle, 0.44)
    for side in (-1.0, 1.0):
        ax, ay = side * 0.18, 0.84
        azb, azt = _raycast_hull_underside(hull_obj, ax, ay, half_w=0.03, half_l=0.03, fallback=0.87)
        az = min(azb + 0.020, azt - 0.06)
        p_anchor = Vector((ax, ay, az))
        p_collar = p_fwd_mid + Vector((side * 0.044, 0.02, 0.0))
        bm_add_beveled_box(bm, (0.052, 0.072, 0.044), center=tuple(p_anchor), bevel=0.005, segments=1, mat_idx=0)
        bm_add_strut_between(bm, p_collar, p_anchor, radius=0.016, segs=24, bevel=0.0, mat_idx=0)
        bm_add_strut_between(
            bm, p_anchor + Vector((-0.032, 0, -0.014)), p_anchor + Vector((0.032, 0, -0.014)),
            radius=0.010, segs=24, bevel=0.0, mat_idx=4, cap_bottom=True, cap_top=True
        )

    # Twin forward lateral stabilizing links tying upper strut into armored nose-fork cheek bulkheads (x=+-0.55, thick=0.51m!)
    p_fwd_up = p_fwd_top.lerp(p_fwd_ankle, 0.18)
    for side in (-1.0, 1.0):
        cx, cy = side * 0.55, -0.04
        czb, czt = _raycast_hull_underside(hull_obj, cx, cy, half_w=0.03, half_l=0.03, fallback=0.80)
        cz = min(czb + 0.024, czt - 0.06)
        p_cheek = Vector((cx, cy, cz))
        bm_add_beveled_box(bm, (0.058, 0.076, 0.046), center=tuple(p_cheek), bevel=0.005, segments=1, mat_idx=0)
        bm_add_strut_between(bm, p_fwd_up + Vector((side * 0.044, -0.02, 0.0)), p_cheek, radius=0.015, segs=24, bevel=0.0, mat_idx=0)

    # Forward octagonal chamfered landing pad (exact Z_min = 0.0000)
    _add_octagonal_landing_pad(bm, fwd_pad_x, fwd_pad_y, radius_x=0.135, radius_y=0.165)

    # ------------------------------------------------------------------
    # 2. & 3. TWO AFT WING-ROOT GEAR STRUTS
    # Seated 100% flush inside the thick solid wing-root shoulder (x = +-0.56, y = +1.46, thick = 0.78m!)
    # and splaying cleanly outward to wide stable octagonal pads at x = +-0.82, y = +1.56!
    # ------------------------------------------------------------------
    for side in (-1.0, 1.0):
        bay_x = side * 0.56
        bay_y = 1.46
        bay_zb, bay_zt = _raycast_hull_underside(hull_obj, bay_x, bay_y, half_w=0.08, half_l=0.12, fallback=0.97)
        bay_z = min(bay_zb + 0.022, bay_zt - 0.08)
        pad_x = side * 0.82
        pad_y = 1.56

        # Recessed beveled wing-root landing gear bay housing + outboard hinged bay door
        bm_add_beveled_box(bm, (0.19, 0.30, 0.072), center=(bay_x, bay_y, bay_z + 0.018), bevel=0.008, segments=1, mat_idx=0)
        bm_add_strut_between(
            bm, Vector((bay_x, bay_y, bay_z - 0.036)), Vector((bay_x, bay_y, bay_z + 0.022)),
            radius=0.078, segs=24, bevel=0.0, mat_idx=0, cap_bottom=True, cap_top=False
        )
        bm_add_beveled_box(
            bm,
            (0.016, 0.28, 0.135),
            center=(bay_x + side * 0.118, bay_y, bay_z - 0.056),
            rot=(0.0, side * math.radians(-24.0), 0.0),
            bevel=0.003,
            segments=1,
            mat_idx=0,
        )

        p_top = Vector((bay_x, bay_y, bay_z - 0.015))
        p_ankle = Vector((pad_x, pad_y, 0.102))
        _add_oleo_strut_assembly(
            bm,
            p_top=p_top,
            p_bot=p_ankle,
            outer_r=0.042,
            inner_r=0.026,
            scissor_dir=Vector((0.0, -1.0, 0.0)),
            hose_side=Vector((-side, 0.0, 0.0)),
        )

        p_mid = p_top.lerp(p_ankle, 0.45)

        # Inboard diagonal side-brace linkage into lower cockpit pod flank (exact raycast!)
        in_x, in_y = side * 0.28, 1.48
        in_zb, in_zt = _raycast_hull_underside(hull_obj, in_x, in_y, half_w=0.03, half_l=0.03, fallback=0.86)
        in_z = min(in_zb + 0.024, in_zt - 0.06)
        p_in_anchor = Vector((in_x, in_y, in_z))
        bm_add_beveled_box(bm, (0.056, 0.074, 0.048), center=tuple(p_in_anchor), bevel=0.005, segments=1, mat_idx=0)
        bm_add_strut_between(bm, p_mid + Vector((-side * 0.040, 0.0, 0.0)), p_in_anchor, radius=0.016, segs=24, bevel=0.0, mat_idx=0)

        # Forward diagonal drag-brace linkage into solid forward wing-root shoulder (x=+-0.56, y=+1.00, thick=0.68m!)
        dr_x, dr_y = side * 0.56, 1.00
        dr_zb, dr_zt = _raycast_hull_underside(hull_obj, dr_x, dr_y, half_w=0.03, half_l=0.03, fallback=1.01)
        dr_z = min(dr_zb + 0.024, dr_zt - 0.06)
        p_dr_anchor = Vector((dr_x, dr_y, dr_z))
        bm_add_beveled_box(bm, (0.056, 0.074, 0.048), center=tuple(p_dr_anchor), bevel=0.005, segments=1, mat_idx=0)
        bm_add_strut_between(bm, p_mid + Vector((0.0, -0.040, 0.0)), p_dr_anchor, radius=0.015, segs=24, bevel=0.0, mat_idx=0)

        # Aft octagonal chamfered landing pad (exact Z_min = 0.0000)
        _add_octagonal_landing_pad(bm, pad_x, pad_y, radius_x=0.145, radius_y=0.175)

    gear_obj = new_mesh_obj("Eta2_LandingGear", bm, mat=mats["gunmetal"], smooth=True, edge_split_deg=35, uv_scale=2.2)
    for m_key in ("chrome", "pad", "hose", "brass"):
        gear_obj.data.materials.append(mats[m_key])
    return gear_obj


ETA2_VARIANTS = {
    "eta2_anakin": {
        "title": "Eta-2 Anakin (Sunburst Yellow)",
        "body_bc": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Body_BC_1.png",
        "body_n": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Body_N_2.png",
        "body_orm": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Body_ORM_3.png",
        "wings_bc": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Wings_BC_7.png",
        "wings_n": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Wings_N_8.png",
        "wings_orm": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Wings_ORM_9.png",
        "dome_src": FOTG_DIR / "eta2_anakin_astro_r2_anakin.jpg",
        "dome_mode": "native",
        "dome_ceramic": False,
    },
    "eta2_obiwan": {
        "title": "Eta-2 Obi-Wan (Republic Crimson)",
        "body_bc": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_BC_10.png",
        "body_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_N_11.png",
        "body_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_ORM_12.png",
        "wings_bc": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_BC_16.png",
        "wings_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_N_17.png",
        "wings_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_ORM_18.png",
        "dome_src": FOTG_DIR / "eta2_obiwan_astro_r4_obiwan.jpg",
        "dome_mode": "native",
        "dome_ceramic": False,
    },
    "eta2_utapau": {
        "title": "Eta-2 Utapau (Cobalt Blue / R4-G9)",
        "body_bc": LIVERIES_DIR / "eta2_utapau_hull.png",
        "body_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_N_11.png",
        "body_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_ORM_12.png",
        "wings_bc": LIVERIES_DIR / "eta2_utapau_wing.png",
        "wings_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_N_17.png",
        "wings_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_ORM_18.png",
        "dome_src": FOTG_DIR / "eta2_obiwan_astro_r4_obiwan.jpg",
        "dome_mode": "bronze_r4",
        "dome_ceramic": False,
    },
    "eta2_mustafar": {
        "title": "Eta-2 Mustafar (Emerald / R2)",
        "body_bc": LIVERIES_DIR / "eta2_mustafar_hull.png",
        "body_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_N_11.png",
        "body_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_ORM_12.png",
        "wings_bc": LIVERIES_DIR / "eta2_mustafar_wing.png",
        "wings_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_N_17.png",
        "wings_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_ORM_18.png",
        "dome_src": FOTG_DIR / "eta2_anakin_astro_r2_anakin.jpg",
        "dome_mode": "cobalt_r2",
        "dome_ceramic": False,
    },
    "eta2_mace": {
        "title": "Eta-2 Mace Windu (Amethyst)",
        "body_bc": LIVERIES_DIR / "eta2_mace_hull.png",
        "body_n": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Body_N_2.png",
        "body_orm": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Body_ORM_3.png",
        "wings_bc": LIVERIES_DIR / "eta2_mace_wing.png",
        "wings_n": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Wings_N_8.png",
        "wings_orm": FOTG_DIR / "eta2_anakin_eta2_anakin_glb_Eta2_Wings_ORM_9.png",
        "dome_src": FOTG_DIR / "eta2_anakin_astro_r2_anakin.jpg",
        "dome_mode": "amethyst_r2",
        "dome_ceramic": False,
    },
    "eta2_ahsoka": {
        "title": "Eta-2 Ahsoka Tano (Crimson / R7-A7)",
        "body_bc": LIVERIES_DIR / "eta2_ahsoka_hull.png",
        "body_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_N_11.png",
        "body_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Body_ORM_12.png",
        "wings_bc": LIVERIES_DIR / "eta2_ahsoka_wing.png",
        "wings_n": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_N_17.png",
        "wings_orm": FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Wings_ORM_18.png",
        "dome_src": LIVERIES_DIR / "eta2_ahsoka_r7.png",
        "dome_mode": "native",
        "dome_ceramic": True,
    },
}


def build_eta2_fullsize(variant_key: str):
    cfg = ETA2_VARIANTS[variant_key]
    print(f"\n[ETA-2] Building {variant_key}.glb ({cfg['title']}) ...")
    reset_scene()

    bpy.ops.import_scene.gltf(filepath=str(FOTG_DIR / "eta2_obiwan.glb"))
    bpy.context.view_layer.update()

    # 1. Fold the 4 radiator S-foil wingtips cleanly FLAT against the main wing plane
    #    (glTF imports in QUATERNION mode -> switch to XYZ Euler first!)
    fold_angles_y = {
        "WingTopLeft": -1.04,
        "WingTopRight": +1.04,
        "WingBottomLeft": +1.44,
        "WingBottomRight": -1.44,
    }
    for wname, ang_y in fold_angles_y.items():
        wo = bpy.data.objects.get(wname)
        if wo is None:
            raise RuntimeError(f"Missing expected S-foil mesh '{wname}' in eta2_obiwan.glb")
        wo.rotation_mode = "XYZ"
        wo.rotation_euler = (0.0, ang_y, 0.0)
    bpy.context.view_layer.update()

    # Remove parent empties & bake exact folded world coordinates into vertices
    ship_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    bake_world_transforms_to_mesh(ship_meshes)

    # Verify nose points -Y Blender (narrow nose forks at y_min, cockpit glass in +Y rear half)
    hull = bpy.data.objects["hull"]
    mn_raw, mx_raw, sz_raw = world_bbox(ship_meshes)
    nose_vs = [v.co for v in hull.data.vertices if v.co.y < mn_raw.y + 1.0]
    tail_vs = [v.co for v in hull.data.vertices if v.co.y > mx_raw.y - 1.5]
    assert max(abs(v.x) for v in nose_vs) < 1.25 and max(v.z for v in tail_vs) > 1.0, (
        "Eta-2 orientation sanity check failed: nose must point -Y Blender"
    )

    # 2. Scale uniformly to canonical 5.47 m length, center XY, and elevate hull belly to Z = +0.780 m
    (mn_s, mx_s, sz_s), _ = ground_and_center(ship_meshes, target_length_y=5.47, z_offset=0.780)
    print(f"    Folded hull scaled: {sz_s.x:.2f}m W x {sz_s.y:.2f}m L x {sz_s.z:.2f}m H (belly Z={mn_s.z:.3f}m)")

    # 3. Sculpt 3-point retractable tripod landing gear resting flush at exact Z_min = 0.0000
    gear_obj = build_eta2_landing_gear(hull)
    all_meshes = ship_meshes + [gear_obj]

    # Final grounding verification: clamp exact Z_min = 0.0000 without shifting hull belly noticeably
    mn_f, mx_f, sz_f = world_bbox(all_meshes)
    if abs(mn_f.z) > 1e-5:
        for o in all_meshes:
            for v in o.data.vertices:
                v.co.z -= mn_f.z
            o.data.update()

    # 4. Build compressed 1024px JPEG BaseColor + 1024px compact PNG Normal/ORM PBR materials
    body_bc = prepare_image_file(cfg["body_bc"], max_dim=1024, as_jpeg=True, jpeg_quality=90, tag=f"{variant_key}_bbc")
    body_n = prepare_image_file(cfg["body_n"], max_dim=1024, as_jpeg=False, quant_step=4, tag=f"{cfg['body_n'].stem}_q4")
    body_orm = prepare_image_file(cfg["body_orm"], max_dim=1024, as_jpeg=False, quant_step=4, tag=f"{cfg['body_orm'].stem}_q4")

    wings_bc = prepare_image_file(cfg["wings_bc"], max_dim=1024, as_jpeg=True, jpeg_quality=90, tag=f"{variant_key}_wbc")
    wings_n = prepare_image_file(cfg["wings_n"], max_dim=1024, as_jpeg=False, quant_step=4, tag=f"{cfg['wings_n'].stem}_q4")
    wings_orm = prepare_image_file(cfg["wings_orm"], max_dim=1024, as_jpeg=False, quant_step=4, tag=f"{cfg['wings_orm'].stem}_q4")

    int_bc = prepare_image_file(
        FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Interior_BC_13.png", max_dim=512, as_jpeg=True, jpeg_quality=88, tag="eta2_int_bc"
    )
    int_n = prepare_image_file(
        FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Interior_N_14.png", max_dim=512, as_jpeg=False, quant_step=4, tag="eta2_int_n"
    )
    int_orm = prepare_image_file(
        FOTG_DIR / "eta2_obiwan_eta2_obiwan_glb_Eta2_Interior_ORM_15.png", max_dim=512, as_jpeg=False, quant_step=4, tag="eta2_int_orm"
    )

    if cfg["dome_mode"] == "native":
        dome_bc = prepare_image_file(cfg["dome_src"], max_dim=512, as_jpeg=True, jpeg_quality=92, tag=f"{variant_key}_dome")
    else:
        dome_bc = _make_tinted_dome_texture(cfg["dome_src"], variant_key, cfg["dome_mode"])

    mat_body = build_pbr_material(
        "Eta2_Body",
        base_color_path=body_bc,
        orm_path=body_orm,
        normal_path=body_n,
        normal_strength=0.95,
        coat_weight=0.12,
        coat_roughness=0.22,
    )
    mat_wings = build_pbr_material(
        "Eta2_Wings",
        base_color_path=wings_bc,
        orm_path=wings_orm,
        normal_path=wings_n,
        normal_strength=0.95,
        coat_weight=0.12,
        coat_roughness=0.22,
    )
    mat_interior = build_pbr_material(
        "Eta2_Interior",
        base_color_path=int_bc,
        orm_path=int_orm,
        normal_path=int_n,
        normal_strength=0.85,
    )
    # Glossy dark-tinted reflective canopy glass (metallic=0.15, roughness=0.08, dark blue-smoke tint, semi-transparent so interior seat shows through!)
    mat_glass = build_pbr_material(
        "Eta2_Glass",
        base_color_val=(0.045, 0.080, 0.135, 1.0),
        metallic_val=0.15,
        roughness_val=0.08,
        specular_ior=0.88,
        coat_weight=0.90,
        coat_roughness=0.04,
        alpha_val=0.58,
    )
    if cfg["dome_ceramic"]:
        mat_dome = build_pbr_material(
            "R2_Dome",
            base_color_path=dome_bc,
            metallic_val=0.22,
            roughness_val=0.24,
            coat_weight=0.65,
            coat_roughness=0.12,
        )
    else:
        mat_dome = build_pbr_material(
            "R2_Dome",
            base_color_path=dome_bc,
            metallic_val=0.52,
            roughness_val=0.28,
            coat_weight=0.32,
            coat_roughness=0.14,
        )

    mat_map = {
        "Eta2_Body": mat_body,
        "Eta2_Wings": mat_wings,
        "Eta2_Interior": mat_interior,
        "Eta2_Glass": mat_glass,
        "R2_Dome": mat_dome,
    }
    for obj in ship_meshes:
        for idx, old_m in enumerate(obj.data.materials):
            if old_m is None:
                continue
            base_name = old_m.name.split(".")[0]
            if base_name in mat_map:
                obj.data.materials[idx] = mat_map[base_name]

    # Purge old unused high-res imported images/materials so GLB stays compact
    for m in list(bpy.data.materials):
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    # Create clean parent root so all sub-parts (hull, folded S-foils, dome, landing gear) stay well organized
    root = bpy.data.objects.new(f"Eta2_{variant_key.split('_')[-1].title()}", None)
    bpy.context.scene.collection.objects.link(root)
    for o in all_meshes:
        o.parent = root

    return export_glb([root] + all_meshes, PROPS_DIR / f"{variant_key}.glb", max_mb=MAX_SHIP_MB)


# ---------------------------------------------------------------------------
# PART 3: 7th INTERCEPTOR — GRAND MASTER YODA'S COMPACT ETA-2 (4.20 m, <= 3.5 MB)
# ---------------------------------------------------------------------------
def build_eta2_yoda():
    print("\n[ETA-2] Building eta2_yoda.glb (Grand Master Yoda Compact Lime-Green Eta-2, 4.20 m) ...")
    reset_scene()

    bpy.ops.import_scene.gltf(filepath=str(FOTG_DIR / "eta2_yoda.glb"))
    bpy.context.view_layer.update()

    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)
    bake_world_transforms_to_mesh(meshes)

    # Verify nose points -Y Blender (nose forks at y_min are much thinner in Z than cockpit pod at +Y)
    hull = bpy.data.objects["hull"]
    gear = bpy.data.objects["gear"]
    mn_h, mx_h, _ = world_bbox([hull])
    front_h = [v.co.z for v in hull.data.vertices if v.co.y < mn_h.y + 0.9]
    rear_h = [v.co.z for v in hull.data.vertices if v.co.y > 0.0]
    if (max(front_h) - min(front_h)) > (max(rear_h) - min(rear_h)):
        # Rotate 180 deg around Z if reversed
        rot_z180 = Matrix.Rotation(math.pi, 4, "Z")
        for o in meshes:
            o.data.transform(rot_z180)
            o.data.update()

    # Level Yoda's native 3-point gear (front twin struts at Y~0.1 vs rear tail strut at Y~2.38) so ALL feet touch Z=0!
    g_verts = [v.co for v in gear.data.vertices]
    fwd_legs = [v for v in g_verts if v.y < 0.8]
    aft_legs = [v for v in g_verts if v.y >= 1.8]
    if fwd_legs and aft_legs:
        fwd_lowest = min(fwd_legs, key=lambda v: v.z)
        aft_lowest = min(aft_legs, key=lambda v: v.z)
        dz = aft_lowest.z - fwd_lowest.z
        dy = aft_lowest.y - fwd_lowest.y
        if abs(dy) > 0.5 and abs(dz) > 0.002:
            pitch_rad = -math.atan2(dz, dy)
            rot_x = Matrix.Rotation(pitch_rad, 4, "X")
            for o in meshes:
                o.data.transform(rot_x)
                o.data.update()
            print(f"    Leveled Yoda gear pitch by {math.degrees(pitch_rad):+.2f} deg (dz={dz:.4f} over dy={dy:.2f})")

    # Scale uniformly to canonical compact length 4.20 m, center XY, ground at exact Z_min = 0.0000
    (mn_s, mx_s, sz_s), _ = ground_and_center(meshes, target_length_y=4.20, z_offset=0.0)

    # Polish Yoda PBR material (roughness=0.34, metallic=0.42, subtle specular + gentle lime-green richness + micro-normal)
    albedo_src = FOTG_DIR / "eta2_yoda_YodaBakedAlbedo.jpg"
    yoda_bc = TEMP_DIR / "yoda_enriched_bc.jpg"
    with Image.open(albedo_src) as im:
        im.load()
        rgb = np.array(_to_rgb(im), dtype=np.float32) / 255.0
    yh, ys, yv = _rgb_to_hsv(rgb)
    # Gently enrich Yoda's green trim markings (+22% sat, slight lime shift) while keeping white hull crisp
    green_w = _smoothstep(80.0, 100.0, yh) * (1.0 - _smoothstep(160.0, 180.0, yh)) * _smoothstep(0.14, 0.26, ys)
    ys_new = np.clip(ys * (1.0 + 0.28 * green_w), 0.0, 0.88)
    yh_new = yh - 6.0 * green_w  # subtle rich forest-lime warmth
    rgb_out = _hsv_to_rgb(yh_new, ys_new, yv)
    Image.fromarray(np.clip(rgb_out * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        yoda_bc, format="JPEG", quality=90, optimize=True
    )

    # Subtle 512px normal map derived from panel grooves in baked albedo for crisp studio highlights
    yoda_nm = TEMP_DIR / "yoda_micro_n.png"
    with Image.open(albedo_src) as im:
        im.load()
        lum = np.array(_to_gray(im).resize((512, 512), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    n_arr = _height_to_normal(lum, strength=0.65)
    n_arr = ((n_arr.astype(np.uint16) + 2) // 4 * 4).clip(0, 255).astype(np.uint8)
    Image.fromarray(n_arr, mode="RGB").save(yoda_nm, format="PNG", optimize=True, compress_level=9)

    mat_yoda = build_pbr_material(
        "YodaEta2Mat",
        base_color_path=yoda_bc,
        normal_path=yoda_nm,
        normal_strength=0.32,
        metallic_val=0.42,
        roughness_val=0.34,
        specular_ior=0.58,
        coat_weight=0.10,
        coat_roughness=0.18,
    )
    for o in meshes:
        o.data.materials.clear()
        o.data.materials.append(mat_yoda)
        set_mesh_shading(o, smooth=True, edge_split_deg=None)

    for m in list(bpy.data.materials):
        if m.users == 0:
            bpy.data.materials.remove(m)
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)

    root = bpy.data.objects.new("Eta2_Yoda", None)
    bpy.context.scene.collection.objects.link(root)
    for o in meshes:
        o.parent = root

    return export_glb([root] + meshes, PROPS_DIR / "eta2_yoda.glb", max_mb=MAX_SHIP_MB)


# ---------------------------------------------------------------------------
# PART 4: 2880x1800 4x4 EEVEE STUDIO AUDIT CONTACT SHEET
# ---------------------------------------------------------------------------
def _setup_studio_scene(res_x=720, res_y=434, bg_color=(0.055, 0.068, 0.092), bg_strength=1.22, exposure=0.28):
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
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
    w_bg.inputs["Strength"].default_value = bg_strength
    w_tc = wnt.nodes.new("ShaderNodeTexCoord")
    w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
    w_ramp = wnt.nodes.new("ShaderNodeValToRGB")
    w_ramp.color_ramp.elements[0].position = 0.0
    w_ramp.color_ramp.elements[0].color = (bg_color[0] * 0.9, bg_color[1] * 0.9, bg_color[2] * 1.1, 1.0)
    w_ramp.color_ramp.elements[1].position = 1.0
    w_ramp.color_ramp.elements[1].color = (0.38, 0.44, 0.56, 1.0)
    e_mid = w_ramp.color_ramp.elements.new(0.45)
    e_mid.color = (0.18, 0.21, 0.27, 1.0)
    wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])
    wnt.links.new(w_sep.outputs["Z"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bg.inputs["Color"])
    wnt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])
    return scene


def _add_studio_lights(center: Vector, radius: float):
    r = max(0.40, radius)
    p = r * r + 0.10
    specs = [
        ("KeyLight", (2.2, -2.5, 2.3), (1.00, 0.94, 0.86), 92.0 * p, 1.9 * r),
        ("FillLight", (-2.6, -1.9, 1.1), (0.74, 0.86, 1.00), 46.0 * p, 2.4 * r),
        ("RimLight", (-1.1, 2.6, 2.0), (0.68, 0.86, 1.00), 70.0 * p, 1.6 * r),
        ("TopSoft", (0.2, -0.4, 3.0), (1.00, 0.98, 0.95), 40.0 * p, 2.8 * r),
        ("LowBounce", (0.6, -2.2, 0.25), (0.85, 0.90, 0.98), 18.0 * p, 2.2 * r),
    ]
    for name, offset, col, energy, size in specs:
        ld = bpy.data.lights.new(name, type="AREA")
        ld.color = col
        ld.energy = energy
        ld.size = max(0.30, size)
        lo = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = center + Vector(offset) * r
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()


def _add_ground_and_scale_bar(center_xy, span, max_z, show_scale_ref=True):
    bm = bmesh.new()
    s = max(4.0, span * 4.5)
    v0 = bm.verts.new((-s, -s, 0.0))
    v1 = bm.verts.new((s, -s, 0.0))
    v2 = bm.verts.new((s, s, 0.0))
    v3 = bm.verts.new((-s, s, 0.0))
    bm.faces.new((v0, v1, v2, v3))
    mat_fl = build_pbr_material(
        "Mat_StudioFloor", base_color_val=(0.085, 0.095, 0.115, 1.0), roughness_val=0.52, metallic_val=0.08
    )
    new_mesh_obj("StudioFloor", bm, mat=mat_fl, smooth=False, edge_split_deg=None, uv_scale=1.0)

    if show_scale_ref:
        bar_x = center_xy[0] + (max(span * 0.43, 0.50) if max_z > 1.35 else max(span * 0.56, 0.52))
        bar_y = center_xy[1] + (max(span * 0.16, 0.18) if max_z > 1.35 else max(span * 0.22, 0.18))
        ref_h = 1.82 if max_z > 1.35 else 1.00
        bm_bar = bmesh.new()
        mat_dark = build_pbr_material(
            "Mat_ScaleDark", base_color_val=(0.18, 0.20, 0.25, 1.0), roughness_val=0.42, metallic_val=0.35
        )
        mat_bright = build_pbr_material(
            "Mat_ScaleBright",
            base_color_val=(0.86, 0.72, 0.24, 1.0),
            roughness_val=0.32,
            metallic_val=0.45,
            emission_color=(0.86, 0.72, 0.24, 1.0),
            emission_strength=0.45,
        )
        step = 0.25
        z = 0.0
        idx = 0
        post_r = 0.022 if ref_h > 1.5 else 0.015
        while z < ref_h - 1e-4:
            z2 = min(ref_h, z + step)
            bm_add_cylinder_beveled(
                bm_bar, post_r, z2 - z, segs=16, bevel=0.002, center=(bar_x, bar_y, (z + z2) * 0.5), mat_idx=idx % 2
            )
            z = z2
            idx += 1
        bm_add_beveled_box(
            bm_bar,
            (post_r * 6.0, post_r * 1.8, post_r * 1.2),
            center=(bar_x - post_r * 2.5, bar_y, ref_h),
            bevel=0.002,
            segments=1,
            mat_idx=1,
        )
        bar_obj = new_mesh_obj("ScalePost", bm_bar, mat=mat_dark, smooth=True, edge_split_deg=35, uv_scale=1.0)
        bar_obj.data.materials.append(mat_bright)
        return ref_h
    return None


def _place_camera_frame(scene, target: Vector, cam_dir: Vector, radius: float, res, lens=50.0, fov_margin=1.18):
    cam_d = bpy.data.cameras.new("RenderCam")
    cam_d.lens = lens
    cam_d.clip_start = 0.01
    cam_d.clip_end = 250.0
    cam_o = bpy.data.objects.new("RenderCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    aspect = res[0] / float(res[1])
    hfov = 2.0 * math.atan(cam_d.sensor_width / (2.0 * cam_d.lens))
    vfov = 2.0 * math.atan(math.tan(hfov / 2.0) / aspect)
    cdir = Vector(cam_dir).normalized()
    dist = (radius * fov_margin) / math.sin(min(hfov, vfov) * 0.5)
    cam_o.location = target + cdir * dist
    cam_o.rotation_euler = (target - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    return cam_o


def render_glb_tile(glb_path: Path, out_png: Path, cam_dir, res=(720, 434), show_ground=True, fov_margin=1.18, lens=50.0, target_z_bias=0.0):
    scene = _setup_studio_scene(res[0], res[1])
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    tri_count = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)

    mn, mx, sz = world_bbox(meshes)
    ctr = (mn + mx) * 0.5 + Vector((0.0, 0.0, target_z_bias * sz.z))
    radius = max(sz.length * 0.5, 0.12)

    ref_h = None
    if show_ground:
        ref_h = _add_ground_and_scale_bar((ctr.x, ctr.y), max(sz.x, sz.y), mx.z, show_scale_ref=True)

    _add_studio_lights(ctr, radius)
    _place_camera_frame(scene, ctr, Vector(cam_dir), radius, res, lens=lens, fov_margin=fov_margin)

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)
    return sz, ref_h, tri_count, mn.z


def render_macro_landing_gear_tile(out_png: Path, res=(720, 434)):
    """Macro 1: Low-angle close-up of folded S-foils + sculpted 3-pt tripod landing gear grounded on Z=0."""
    scene = _setup_studio_scene(res[0], res[1], exposure=0.36)
    bpy.ops.import_scene.gltf(filepath=str(PROPS_DIR / "eta2_anakin.glb"))
    bpy.context.view_layer.update()
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    mn, mx, sz = world_bbox(meshes)
    _add_ground_and_scale_bar((0.0, 0.0), max(sz.x, sz.y), mx.z, show_scale_ref=False)
    _add_studio_lights(Vector((0.2, 0.6, 0.55)), 2.2)

    cam_d = bpy.data.cameras.new("MacroCam1")
    cam_d.lens = 46.0
    cam_o = bpy.data.objects.new("MacroCam1", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    # Low 3/4 view showing ALL 3 chamfered octagonal pads cleanly above bottom bar + flush aft bay + folded S-foil!
    target = Vector((0.30, 0.68, 0.44))
    cam_o.location = Vector((3.10, -2.55, 0.70))
    cam_o.rotation_euler = (target - cam_o.location).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def render_macro_droids_closeup(out_png: Path, res=(720, 434)):
    """Macro 2: Side-by-side close-up of R2-Q5 Obsidian/Copper + R4-P17 Red showing domes, masks, weathering, copper hoses."""
    scene = _setup_studio_scene(res[0], res[1], exposure=0.32)

    bpy.ops.import_scene.gltf(filepath=str(PROPS_DIR / "astromech_r2_black.glb"))
    left_objs = [o for o in bpy.data.objects if o.parent is None]
    for o in left_objs:
        o.location.x -= 0.40
        o.rotation_mode = "XYZ"
        o.rotation_euler.z = math.radians(18.0)

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(PROPS_DIR / "astromech_r2_red.glb"))
    right_objs = [o for o in bpy.data.objects if o not in before and o.parent is None]
    for o in right_objs:
        o.location.x += 0.40
        o.rotation_mode = "XYZ"
        o.rotation_euler.z = math.radians(-18.0)

    bpy.context.view_layer.update()
    _add_ground_and_scale_bar((0.0, 0.0), 1.8, 1.1, show_scale_ref=False)
    _add_studio_lights(Vector((0.0, 0.0, 0.62)), 0.95)

    cam_d = bpy.data.cameras.new("MacroCam2")
    cam_d.lens = 58.0
    cam_o = bpy.data.objects.new("MacroCam2", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    target = Vector((0.0, 0.0, 0.60))
    cam_o.location = Vector((0.0, -2.25, 0.84))
    cam_o.rotation_euler = (target - cam_o.location).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def render_macro_cockpit_dome_split(out_png: Path, res=(720, 434)):
    """Macro 3: Split left/right close-up of Anakin cockpit+R2 dome & Ahsoka cockpit+R7-A7 dome."""
    half_w = res[0] // 2
    half_h = res[1]
    halves = []

    for idx, glb_name in enumerate(("eta2_anakin.glb", "eta2_ahsoka.glb")):
        tmp_h = TEMP_DIR / f"macro_cockpit_{idx}.png"
        scene = _setup_studio_scene(half_w, half_h, exposure=0.34)
        bpy.ops.import_scene.gltf(filepath=str(PROPS_DIR / glb_name))
        bpy.context.view_layer.update()
        _add_ground_and_scale_bar((0.0, 0.0), 5.5, 2.2, show_scale_ref=False)
        _add_studio_lights(Vector((0.35, 0.45, 1.35)), 1.9)

        cam_d = bpy.data.cameras.new(f"MacroCam3_{idx}")
        cam_d.lens = 52.0
        cam_o = bpy.data.objects.new(f"MacroCam3_{idx}", cam_d)
        scene.collection.objects.link(cam_o)
        scene.camera = cam_o
        # Full curved blue-smoke canopy arc + visible interior seat + full astromech dome socket!
        target = Vector((0.26, 0.46, 1.42))
        cam_o.location = Vector((2.32, -1.88, 2.24))
        cam_o.rotation_euler = (target - cam_o.location).to_track_quat("-Z", "Y").to_euler()

        scene.render.filepath = str(tmp_h)
        bpy.ops.render.render(write_still=True)
        halves.append(Image.open(tmp_h).convert("RGB"))

    combined = Image.new("RGB", res, (12, 16, 24))
    combined.paste(halves[0], (0, 0))
    combined.paste(halves[1], (half_w, 0))
    d = ImageDraw.Draw(combined)
    d.line([(half_w, 0), (half_w, half_h)], fill=(95, 118, 150), width=2)
    combined.save(out_png)


def _load_font(size):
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


def render_hangar_fleet_sheet(build_stats: dict):
    """Render exact 2880x1800 4x4 EEVEE studio contact sheet (_renders/wpn_hangar_fleet_sheet.png)."""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_hdr = _load_font(28)
    font_title = _load_font(20)
    font_sub = _load_font(14)

    tw, th = 720, 434
    hdr_h = 64
    sheet_w, sheet_h = tw * 4, hdr_h + th * 4  # Exact 2880 x 1800!
    assert (sheet_w, sheet_h) == (2880, 1800)

    print(f"\n[RENDER] Rendering _renders/wpn_hangar_fleet_sheet.png ({sheet_w}x{sheet_h}, 4x4 EEVEE) ...")
    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 18, 26))
    draw = ImageDraw.Draw(sheet)
    draw.rectangle([0, 0, sheet_w, hdr_h], fill=(10, 14, 22))
    draw.text(
        (24, 16),
        f"ORDER 66: FALL OF THE TEMPLE ({VERSION})  |  JEDI TEMPLE HANGAR FLEET AUDIT  (6 Astromechs + 7 Parked Eta-2s + 3 Macro Panels)",
        fill=(244, 224, 170),
        font=font_hdr,
    )

    # 13 standard tiles (6 Astromechs + 7 Parked Eta-2s)
    droid_cam = (0.92, -1.42, 0.50)
    ship_cam = (1.18, -1.52, 0.52)

    tiles = [
        # Row 0: Astromechs 1-4
        ("1. R2-D2 Classic [Ref]", PROPS_DIR / "astromech_r2.glb", droid_cam, 1.24, 52.0, -0.02),
        ("2. R4-P17 Crimson Red", PROPS_DIR / "astromech_r2_red.glb", droid_cam, 1.24, 52.0, -0.02),
        ("3. R2-A6 Sunburst Gold", PROPS_DIR / "astromech_r2_gold.glb", droid_cam, 1.24, 52.0, -0.02),
        ("4. R2-C4 Consular Green", PROPS_DIR / "astromech_r2_green.glb", droid_cam, 1.24, 52.0, -0.02),
        # Row 1: Astromechs 5-6 + Eta-2s 1-2
        ("5. R2-Q5 Obsidian & Copper", PROPS_DIR / "astromech_r2_black.glb", droid_cam, 1.24, 52.0, -0.02),
        ("6. R2-M5 Royal Amethyst", PROPS_DIR / "astromech_r2_purple.glb", droid_cam, 1.24, 52.0, -0.02),
        ("7. Eta-2 Anakin (Yellow / R2)", PROPS_DIR / "eta2_anakin.glb", ship_cam, 0.78, 52.0, -0.03),
        ("8. Eta-2 Obi-Wan (Crimson / R4)", PROPS_DIR / "eta2_obiwan.glb", ship_cam, 0.78, 52.0, -0.03),
        # Row 2: Eta-2s 3-6
        ("9. Eta-2 Utapau (Cobalt / R4-G9)", PROPS_DIR / "eta2_utapau.glb", ship_cam, 0.78, 52.0, -0.03),
        ("10. Eta-2 Mustafar (Emerald / R2)", PROPS_DIR / "eta2_mustafar.glb", ship_cam, 0.78, 52.0, -0.03),
        ("11. Eta-2 Mace Windu (Amethyst)", PROPS_DIR / "eta2_mace.glb", ship_cam, 0.78, 52.0, -0.03),
        ("12. Eta-2 Ahsoka (Crimson / R7-A7)", PROPS_DIR / "eta2_ahsoka.glb", ship_cam, 0.78, 52.0, -0.03),
        # Row 3: Yoda Eta-2
        ("13. Eta-2 Master Yoda (Compact 4.2m)", PROPS_DIR / "eta2_yoda.glb", ship_cam, 0.82, 52.0, -0.02),
    ]

    bar_h = 52
    for idx, (label, glb_p, cdir, margin, lens, zbias) in enumerate(tiles):
        tmp_png = TEMP_DIR / f"tile_hf_{idx:02d}.png"
        sz, ref_h, m_tris, m_zmin = render_glb_tile(
            glb_p, tmp_png, cdir, res=(tw, th), show_ground=True, fov_margin=margin, lens=lens, target_z_bias=zbias
        )
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 4) * tw
        y = hdr_h + (idx // 4) * th
        sheet.paste(im, (x, y))

        st = build_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or m_tris
        ref_tag = f"Post={ref_h:.2f}m" if ref_h else ""

        draw.rectangle([x, y + th - bar_h, x + tw, y + th], fill=(9, 12, 19))
        draw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(58, 72, 96), width=2)
        draw.text((x + 12, y + th - bar_h + 4), label, fill=(248, 232, 188), font=font_title)
        draw.text(
            (x + 12, y + th - 22),
            f"{sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m | {tris:,} tris | {size_mb:.2f} MB | Z0={m_zmin:.4f} | {ref_tag}",
            fill=(168, 202, 234),
            font=font_sub,
        )

    # Row 3, Tiles 13, 14, 15: 3 Macro Close-Up Panels
    macros = [
        (
            13,
            "14. Macro: Folded S-Foils & 3-Pt Tripod Gear",
            "24-seg gunmetal struts, chrome oleo pistons, scissor links, hoses, octagonal pads at Z=0",
            render_macro_landing_gear_tile,
        ),
        (
            14,
            "15. Macro: R2-Q5 Obsidian & R4-P17 Red Masks",
            "Surgical HSV remap: obsidian+bronze & crimson weathering, copper hoses untouched, zero halo",
            render_macro_droids_closeup,
        ),
        (
            15,
            "16. Macro: Canopy Glass & R2 / R7-A7 Domes",
            "Left: Anakin reflective blue-smoke glass + R2 dome | Right: Ahsoka glass + R7-A7 dome",
            render_macro_cockpit_dome_split,
        ),
    ]
    for idx, title, sub, fn in macros:
        tmp_png = TEMP_DIR / f"tile_hf_macro_{idx}.png"
        fn(tmp_png, res=(tw, th))
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 4) * tw
        y = hdr_h + (idx // 4) * th
        sheet.paste(im, (x, y))
        draw.rectangle([x, y + th - bar_h, x + tw, y + th], fill=(9, 12, 19))
        draw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(82, 108, 145), width=2)
        draw.text((x + 12, y + th - bar_h + 4), title, fill=(165, 236, 200), font=font_title)
        draw.text((x + 12, y + th - 22), sub, fill=(182, 208, 235), font=font_sub)

    out_sheet = RENDERS_DIR / "wpn_hangar_fleet_sheet.png"
    sheet.save(out_sheet, optimize=True)
    print(f"  [SAVED] {out_sheet} ({sheet.size[0]}x{sheet.size[1]})")
    return out_sheet


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Order 66 Hangar Fleet (5 Astromechs + 7 Parked Eta-2s)")
    parser.add_argument("--only", choices=["all", "droids", "eta2", "yoda", "render"], default="all")
    args = parser.parse_args(argv)

    PROPS_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    stats = {}

    if args.only in ("all", "droids"):
        print("=" * 66)
        print(f"  ORDER 66 ({VERSION}): BUILDING 5 COLORED ASTROMECH DROIDS")
        print("=" * 66)
        for key in ASTROMECH_VARIANTS:
            stats[key] = build_astromech_variant(key)

    if args.only in ("all", "eta2"):
        print("\n" + "=" * 66)
        print(f"  ORDER 66 ({VERSION}): BUILDING 6 PARKED FULL-SIZE ETA-2 INTERCEPTORS")
        print("=" * 66)
        for key in ETA2_VARIANTS:
            stats[key] = build_eta2_fullsize(key)

    if args.only in ("all", "eta2", "yoda"):
        print("\n" + "=" * 66)
        print(f"  ORDER 66 ({VERSION}): BUILDING YODA COMPACT ETA-2 INTERCEPTOR")
        print("=" * 66)
        stats["eta2_yoda"] = build_eta2_yoda()

    if args.only in ("all", "render"):
        print("\n" + "=" * 66)
        print(f"  ORDER 66 ({VERSION}): RENDERING 4x4 STUDIO AUDIT CONTACT SHEET")
        print("=" * 66)
        render_hangar_fleet_sheet(stats)

    if stats:
        print("\n" + "=" * 66)
        print(f"  BUILD SUMMARY ({len(stats)} NEW GLBs)")
        print("=" * 66)
        for k, v in stats.items():
            d = v["dims"]
            print(
                f"  {v['file']:26s} | {d[0]:.3f} x {d[1]:.3f} x {d[2]:.3f} m | "
                f"{v['tris']:6,d} tris | {v['size_mb']:.3f} MB | Z_min={v['z_min']:.4f}"
            )

    try:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    except Exception:
        pass

    print("\n[SUCCESS] Hangar Fleet build & audit sheet completed cleanly.")


if __name__ == "__main__":
    main()
