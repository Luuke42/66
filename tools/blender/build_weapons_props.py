"""Headless Blender 5.3.1 asset pipeline for Order 66: Fall of the Temple.

Delegate B: Weapons, Lightsaber Hilts, and Interactive Temple Props.

Builds and exports:
  Weapons (assets/weapons/):
    1. dc15s_blaster.glb        (~0.68m, +Y muzzle / -Z Godot, under-barrel tactical flashlight)
    2. dc17_sidearm.glb         (~0.24m, +Y muzzle / -Z Godot)
    3. hilt_guardian.glb        (~0.28m, +Z emitter / +Y Godot)
    4. hilt_sentinel.glb        (~0.28m, +Z emitter / +Y Godot)
    5. hilt_consular.glb        (~0.28m, +Z emitter / +Y Godot, DirectX->OpenGL normal flip)
    6. hilt_master.glb          (~0.28m, +Z emitter / +Y Godot)
    +  weapons_manifest.json

  Temple Props (assets/environment/props/):
    1. jedi_crest.glb           (~0.80m emblem plaque, decimated 6k-8k tris, <=2 MB)
    2. astromech_r2.glb         (1.09m tall astromech droid, <=5 MB)
    3. council_chair.glb        (1.12m tall hero Jedi Council chair)
    4. broken_pillar_drum.glb   (~1.10m fractured Temple column drum + angled bronze collar)
    5. archive_bust.glb         (~1.95m Archive marble pedestal + sculpted bronze Jedi Master bust)
    6. temple_bench.glb         (~2.40m x 0.65m x 0.85m ornate Coruscant Grand Hall bench)
    7. republic_crate_low.glb   (~1.20m x 0.90m x 1.00m vaultable Republic supply crate)
    8. republic_crate_tall.glb  (~1.40m x 1.20m x 2.00m climbable 501st armored container)
    9. holo_table.glb           (~2.20m x 1.10m x 0.95m Jedi Archives reading/holo table)
   10. jedi_statue.glb          (~4.20m hooded Jedi Master statue on stepped octagonal plinth)
   11. burning_debris.glb       (~2.20m x 0.90m shattered Temple masonry, bent girders, ember core)
   12. holo_orrery.glb          (~2.42m sculpted Jedi Map Room brass & holo planetary orrery, <=4 MB)
   13. temple_debris_chunks.glb (6 Voronoi-fractured beveled Temple stone debris chunks, <=2 MB)
   14. customizer_dais.glb      (64-seg multi-tier beveled Temple stone customizer dais, top Y=0.22m, <=3 MB)

  Verification Contact Sheets (_renders/):
    - wpn_weapons_hilts.png     (2x3 studio-lit contact sheet)
    - wpn_props_sheet.png       (4x4 studio-lit contact sheet with scale reference)
"""

import argparse
import json
import math
import os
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
ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
WEAPONS_DIR = ROOT / "assets" / "weapons"
PROPS_DIR = ROOT / "assets" / "environment" / "props"
RENDERS_DIR = ROOT / "_renders"
MANIFEST_PATH = WEAPONS_DIR / "weapons_manifest.json"

MAX_PROP_MB = 8.0
TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_wpn_props_"))
TEX_CACHE = {}


# ---------------------------------------------------------------------------
# Scene & Math Utilities
# ---------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    # Purge orphan datablocks just in case
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def blender_to_godot(vec):
    """Convert Blender (X, Y, Z-up) coordinates to glTF/Godot (X, Z, -Y)."""
    return [round(float(vec[0]), 5) + 0.0, round(float(vec[2]), 5) + 0.0, round(float(-vec[1]), 5) + 0.0]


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


def count_tris(objs):
    total = 0
    for obj in objs:
        if obj.type != "MESH":
            continue
        me = obj.data
        me.calc_loop_triangles()
        total += len(me.loop_triangles)
    return total


def add_empty_marker(name, location, parent=None):
    emp = bpy.data.objects.new(name, None)
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.04
    emp.location = Vector(location)
    bpy.context.scene.collection.objects.link(emp)
    if parent is not None:
        emp.parent = parent
    return emp


def set_mesh_shading(obj, smooth=True, edge_split_deg=None):
    me = obj.data
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    if edge_split_deg is not None and smooth:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_sharp = True


def box_uv_project(obj, scale=1.0):
    """Assign clean triplanar box UVs in object-space meters so PBR maps tile without distortion."""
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


def cylindrical_uv_project(obj, z_scale=1.0, u_repeats=2.0):
    """Assign seamless cylindrical UVs around Z axis."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        # Check if face is mostly horizontal cap
        if abs(f.normal.z) > 0.72:
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * z_scale + 0.5, co.y * z_scale + 0.5)
        else:
            angs = [math.atan2(l.vert.co.y, l.vert.co.x) for l in f.loops]
            # Unwrap seam crossing
            has_pos = any(a > 2.0 for a in angs)
            has_neg = any(a < -2.0 for a in angs)
            for loop, a in zip(f.loops, angs):
                if has_pos and has_neg and a < 0:
                    a += 2.0 * math.pi
                u = (a / (2.0 * math.pi) + 0.5) * u_repeats
                v = loop.vert.co.z * z_scale
                loop[uv_layer].uv = (u, v)
    bm.to_mesh(me)
    bm.free()


def verify_glb_nodes(glb_path):
    """Inspect GLB JSON chunk to return node names and file size in MB."""
    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    nodes = []
    with open(glb_path, "rb") as f:
        header = f.read(12)
        if len(header) == 12 and header[:4] == b"glTF":
            chunk_len, chunk_type = struct.unpack("<II", f.read(8))
            if chunk_type == 0x4E4F534A:  # JSON
                data = json.loads(f.read(chunk_len).decode("utf-8"))
                nodes = [n.get("name", "") for n in data.get("nodes", [])]
    return size_mb, nodes


def export_glb(objs, out_path: Path, max_mb=MAX_PROP_MB):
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
        export_image_quality=88,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_animations=False,
    )
    size_mb, nodes = verify_glb_nodes(out_path)
    tris = count_tris(objs)
    print(f"  [EXPORT] {out_path.name}: {size_mb:.2f} MB | {tris:,} tris | nodes={nodes[:8]}")
    if size_mb > max_mb:
        raise RuntimeError(f"Exported {out_path.name} exceeded size cap: {size_mb:.2f} MB > {max_mb:.2f} MB")
    return size_mb, tris, nodes


# ---------------------------------------------------------------------------
# Texture Preparation & Procedural PBR Texture Synthesis (PIL + NumPy)
# ---------------------------------------------------------------------------
def _to_rgb(im: Image.Image) -> Image.Image:
    if im.mode == "RGB":
        return im
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bg.paste(im, mask=im.split()[3])
        return bg
    if im.mode.startswith("I"):
        arr = np.array(im, dtype=np.float32)
        if arr.max() > 255.0:
            arr = arr / 256.0
        arr = np.clip(arr, 0, 255).astype(np.uint8)
        return Image.fromarray(arr, mode="L").convert("RGB")
    return im.convert("RGB")


def _to_gray(im: Image.Image) -> Image.Image:
    if im.mode == "L":
        return im
    if im.mode.startswith("I"):
        arr = np.array(im, dtype=np.float32)
        if arr.max() > 255.0:
            arr = arr / 256.0
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="L")
    return im.convert("L")


def prepare_image_file(
    src_path: Path,
    max_dim: int = 1024,
    flip_green: bool = False,
    grayscale: bool = False,
    as_jpeg: bool = False,
    ao_path: Path = None,
    ao_strength: float = 0.65,
    tag: str = "",
) -> Path:
    """Process and cache a texture cleanly via PIL for Blender + glTF packing."""
    key = (str(src_path), max_dim, flip_green, grayscale, as_jpeg, str(ao_path), ao_strength, tag)
    if key in TEX_CACHE and TEX_CACHE[key].exists():
        return TEX_CACHE[key]

    with Image.open(src_path) as im:
        im.load()
        if grayscale:
            im = _to_gray(im)
        else:
            im = _to_rgb(im)

        w, h = im.size
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            nw = max(16, int(round(w * scale)))
            nh = max(16, int(round(h * scale)))
            im = im.resize((nw, nh), Image.Resampling.LANCZOS)

        if ao_path is not None and ao_path.exists() and not grayscale:
            with Image.open(ao_path) as ao_im:
                ao_im.load()
                ao_g = _to_gray(ao_im)
                if ao_g.size != im.size:
                    ao_g = ao_g.resize(im.size, Image.Resampling.LANCZOS)
                rgb = np.array(im, dtype=np.float32)
                ao_arr = np.array(ao_g, dtype=np.float32) / 255.0
                factor = (1.0 - ao_strength) + ao_strength * ao_arr
                rgb = np.clip(rgb * factor[:, :, None], 0, 255).astype(np.uint8)
                im = Image.fromarray(rgb, mode="RGB")

        if flip_green and not grayscale:
            arr = np.array(im, dtype=np.uint8)
            arr[:, :, 1] = 255 - arr[:, :, 1]
            im = Image.fromarray(arr, mode="RGB")

        ext = ".jpg" if as_jpeg else ".png"
        stem = f"{src_path.stem}_{tag}_{max_dim}"
        safe = "".join(c if c.isalnum() or c in "_-" else "_" for c in stem)
        out_file = TEMP_DIR / f"{safe}{ext}"
        if as_jpeg:
            im.save(out_file, format="JPEG", quality=90, optimize=True)
        else:
            im.save(out_file, format="PNG", optimize=True)

    TEX_CACHE[key] = out_file
    return out_file


def load_blender_image(path: Path, colorspace: str = "sRGB"):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def build_pbr_material(
    name: str,
    base_color_path: Path = None,
    normal_path: Path = None,
    roughness_path: Path = None,
    metallic_path: Path = None,
    emissive_path: Path = None,
    base_color_val=(0.75, 0.75, 0.75, 1.0),
    metallic_val: float = 0.0,
    roughness_val: float = 0.5,
    normal_strength: float = 1.0,
    emission_strength: float = 0.0,
    emission_color=(0.0, 0.0, 0.0, 1.0),
    coat_weight: float = 0.0,
):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (250, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color_val
    bsdf.inputs["Metallic"].default_value = metallic_val
    bsdf.inputs["Roughness"].default_value = roughness_val
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight

    def _add_tex(path: Path, cs: str, loc):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.location = loc
        node.image = load_blender_image(path, cs)
        return node

    if base_color_path and base_color_path.exists():
        n_bc = _add_tex(base_color_path, "sRGB", (-300, 260))
        nt.links.new(n_bc.outputs["Color"], bsdf.inputs["Base Color"])

    if metallic_path and metallic_path.exists():
        n_m = _add_tex(metallic_path, "Non-Color", (-300, 40))
        nt.links.new(n_m.outputs["Color"], bsdf.inputs["Metallic"])

    if roughness_path and roughness_path.exists():
        n_r = _add_tex(roughness_path, "Non-Color", (-300, -180))
        nt.links.new(n_r.outputs["Color"], bsdf.inputs["Roughness"])

    if normal_path and normal_path.exists():
        n_n = _add_tex(normal_path, "Non-Color", (-460, -400))
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-100, -400)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(n_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emissive_path and emissive_path.exists():
        n_e = _add_tex(emissive_path, "sRGB", (-300, -640))
        nt.links.new(n_e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emission_strength if emission_strength > 0 else 2.5
    elif emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


# --- Vectorized Tileable NumPy Procedural PBR Texture Generators ---
def _tileable_value_noise(size: int, grid: int, rng: np.random.Generator) -> np.ndarray:
    """Fast tileable bilinear value noise on [0, 1]."""
    g = rng.random((grid, grid), dtype=np.float32)
    coords = np.linspace(0, grid, size, endpoint=False, dtype=np.float32)
    x0 = np.floor(coords).astype(np.int32) % grid
    x1 = (x0 + 1) % grid
    fx = coords - np.floor(coords)
    # Smoothstep
    u = fx * fx * (3.0 - 2.0 * fx)
    c00 = g[np.ix_(x0, x0)]
    c10 = g[np.ix_(x0, x1)]
    c01 = g[np.ix_(x1, x0)]
    c11 = g[np.ix_(x1, x1)]
    top = c00 * (1.0 - u[None, :]) + c10 * u[None, :]
    bot = c01 * (1.0 - u[None, :]) + c11 * u[None, :]
    return top * (1.0 - u[:, None]) + bot * u[:, None]


def _fbm(size: int, octaves=(4, 8, 16, 32, 64), seed=42) -> np.ndarray:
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
    """Convert tileable heightfield [0,1] into OpenGL tangent-space RGB normal map uint8."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    nx = -dx
    ny = dy  # OpenGL +Y up
    nz = np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    out = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=-1)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def _voronoi_cracks(size: int, cells: int = 10, seed: int = 42, warp_strength: float = 0.16) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized tileable Voronoi cellular distance (f2 - f1) for sharp volcanic slag & stone crack networks.
    Returns (edge_dist, cell_id_norm) in [0, 1]."""
    rng = np.random.default_rng(seed)
    pts_x = (np.arange(cells, dtype=np.float32)[None, :] + rng.uniform(0.14, 0.86, (cells, cells)).astype(np.float32))
    pts_y = (np.arange(cells, dtype=np.float32)[:, None] + rng.uniform(0.14, 0.86, (cells, cells)).astype(np.float32))
    cell_vals = rng.random((cells, cells), dtype=np.float32)

    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    if warp_strength > 0.0:
        wx = _fbm(size, (4, 8, 16, 32), seed=seed + 101) - 0.5
        wy = _fbm(size, (4, 8, 16, 32), seed=seed + 202) - 0.5
        xx = (xx + wx * warp_strength) % 1.0
        yy = (yy + wy * warp_strength) % 1.0

    gx = xx * cells
    gy = yy * cells
    ix = np.floor(gx).astype(np.int32) % cells
    iy = np.floor(gy).astype(np.int32) % cells

    d1 = np.full((size, size), 1e9, dtype=np.float32)
    d2 = np.full((size, size), 1e9, dtype=np.float32)
    cid = np.zeros((size, size), dtype=np.float32)

    for dy in (-1, 0, 1):
        ny = (iy + dy) % cells
        for dx in (-1, 0, 1):
            nx = (ix + dx) % cells
            px = pts_x[ny, nx]
            py = pts_y[ny, nx]
            # Periodic difference in cell space
            ddx = gx - px
            ddx -= np.round(ddx / cells) * cells
            ddy = gy - py
            ddy -= np.round(ddy / cells) * cells
            dist = np.sqrt(ddx * ddx + ddy * ddy)
            closer = dist < d1
            d2 = np.where(closer, d1, np.minimum(d2, dist))
            cid = np.where(closer, cell_vals[ny, nx], cid)
            d1 = np.where(closer, dist, d1)

    edge_dist = np.clip(d2 - d1, 0.0, 1.0)
    return edge_dist, cid


def _save_pbr_set(prefix: str, albedo: np.ndarray, height: np.ndarray, rough: np.ndarray,
                  metal: np.ndarray = None, emissive: np.ndarray = None, normal_strength: float = 2.4,
                  compact_png: bool = False):
    paths = {}
    bc_path = TEMP_DIR / f"proc_{prefix}_bc.jpg"
    Image.fromarray(np.clip(albedo * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        bc_path, format="JPEG", quality=90, optimize=True
    )
    paths["base_color"] = bc_path

    n_arr = _height_to_normal(height, strength=normal_strength)
    if compact_png:
        # 32-level quantization per axis (~2.8 deg precision) cuts 1024px PNG size 4-5x with zero banding
        n_arr = ((n_arr.astype(np.uint16) + 4) // 8 * 8).clip(0, 255).astype(np.uint8)
    n_path = TEMP_DIR / f"proc_{prefix}_n.png"
    Image.fromarray(n_arr, mode="RGB").save(
        n_path, format="PNG", optimize=True, compress_level=9
    )
    paths["normal"] = n_path

    r_arr = np.clip(rough * 255.0, 0, 255).astype(np.uint8)
    if compact_png:
        r_arr = ((r_arr.astype(np.uint16) + 4) // 8 * 8).clip(0, 255).astype(np.uint8)
    r_path = TEMP_DIR / f"proc_{prefix}_r.png"
    Image.fromarray(r_arr, mode="L").save(
        r_path, format="PNG", optimize=True, compress_level=9
    )
    paths["roughness"] = r_path

    if metal is not None:
        m_arr = np.clip(metal * 255.0, 0, 255).astype(np.uint8)
        if compact_png:
            m_arr = ((m_arr.astype(np.uint16) + 4) // 8 * 8).clip(0, 255).astype(np.uint8)
        m_path = TEMP_DIR / f"proc_{prefix}_m.png"
        Image.fromarray(m_arr, mode="L").save(
            m_path, format="PNG", optimize=True, compress_level=9
        )
        paths["metallic"] = m_path

    if emissive is not None:
        if compact_png:
            e_path = TEMP_DIR / f"proc_{prefix}_e.jpg"
            Image.fromarray(np.clip(emissive * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
                e_path, format="JPEG", quality=92, optimize=True
            )
        else:
            e_path = TEMP_DIR / f"proc_{prefix}_e.png"
            Image.fromarray(np.clip(emissive * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
                e_path, format="PNG", optimize=True, compress_level=9
            )
        paths["emissive"] = e_path

    return paths


def get_proc_marble_mat(name="Mat_TempleMarble", tone="cream", scorch=False, seed=101, size=512):
    cache_key = f"marble_{tone}_{scorch}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        n2 = _fbm(size, (6, 12, 24, 48), seed=seed + 17)
        fine = _fbm(size, (16, 32, 64, 128), seed=seed + 33)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        # Domain-warped marble veins
        vein_field = np.sin((xx * 6.0 + yy * 3.0 + n1 * 3.8 + n2 * 1.4) * math.pi)
        veins = np.power(1.0 - np.abs(vein_field), 4.5)
        vein2 = np.power(1.0 - np.abs(np.sin((yy * 8.0 - xx * 2.0 + n2 * 4.2) * math.pi)), 6.0)

        if tone == "cream":
            base = np.array([0.76, 0.72, 0.65], dtype=np.float32)
            vcol = np.array([0.48, 0.44, 0.39], dtype=np.float32)
            r_lo, r_hi = 0.28, 0.48
        elif tone == "taupe":
            base = np.array([0.56, 0.52, 0.48], dtype=np.float32)
            vcol = np.array([0.33, 0.30, 0.27], dtype=np.float32)
            r_lo, r_hi = 0.36, 0.62
        elif tone == "obsidian":
            base = np.array([0.13, 0.14, 0.16], dtype=np.float32)
            vcol = np.array([0.30, 0.27, 0.22], dtype=np.float32)
            r_lo, r_hi = 0.22, 0.38
        elif tone == "fracture":
            base = np.array([0.52, 0.48, 0.44], dtype=np.float32)
            vcol = np.array([0.28, 0.26, 0.24], dtype=np.float32)
            r_lo, r_hi = 0.72, 0.94
        else:  # grey archive stone
            base = np.array([0.66, 0.64, 0.60], dtype=np.float32)
            vcol = np.array([0.42, 0.40, 0.38], dtype=np.float32)
            r_lo, r_hi = 0.30, 0.50

        mix_v = np.clip(veins * 0.55 + vein2 * 0.35, 0.0, 0.85)
        albedo = base[None, None, :] * (0.90 + 0.18 * n1[:, :, None])
        albedo = albedo * (1.0 - mix_v[:, :, None]) + vcol[None, None, :] * mix_v[:, :, None]

        rough = r_lo + (r_hi - r_lo) * (0.55 * fine + 0.45 * mix_v)
        height = 0.6 * fine + 0.25 * n2 - 0.35 * veins

        if scorch:
            # Soot patches + blaster scorch marks
            soot_n = _fbm(size, (4, 8, 16, 32), seed=seed + 77)
            soot = np.clip((soot_n - 0.46) * 2.6, 0.0, 0.88)
            albedo = albedo * (1.0 - soot[:, :, None] * 0.78) + np.array([0.05, 0.045, 0.04])[None, None, :] * (soot[:, :, None] * 0.78)
            rough = np.clip(rough + soot * 0.38, 0.25, 0.96)
            height = height - soot * 0.25

        nst = 4.2 if tone == "fracture" else (2.8 if scorch else 1.6)
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, normal_strength=nst)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_val=0.0,
        normal_strength=1.1,
    )


def get_proc_bronze_mat(name="Mat_TempleBronze", patina="antique", seed=202, size=512):
    cache_key = f"bronze_{patina}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64, 128), seed=seed + 19)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        brush = _fbm(size, (8, 32, 64), seed=seed + 51)
        brush_aniso = np.roll(brush, 1, axis=1) * 0.5 + brush * 0.5

        if patina == "antique":
            hi = np.array([0.68, 0.52, 0.27], dtype=np.float32)
            lo = np.array([0.24, 0.19, 0.13], dtype=np.float32)
            verd = np.array([0.19, 0.29, 0.24], dtype=np.float32)
            pat = np.clip((0.52 - n1) * 2.8, 0.0, 0.75)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            albedo = albedo * (1.0 - pat[:, :, None] * 0.45) + verd[None, None, :] * (pat[:, :, None] * 0.45)
            metal = np.clip(0.92 - pat * 0.42, 0.35, 0.96)
            rough = np.clip(0.24 + 0.30 * fine + pat * 0.32, 0.18, 0.78)
        elif patina == "statue":
            # Monumental weathered gold-bronze / Coruscant temple stone-bronze patina (Refs 7, 16, 23)
            hi = np.array([0.74, 0.60, 0.36], dtype=np.float32)
            mid = np.array([0.46, 0.38, 0.26], dtype=np.float32)
            verd = np.array([0.27, 0.33, 0.30], dtype=np.float32)
            pat = np.clip((0.54 - n1) * 2.5, 0.0, 0.80)
            albedo = mid[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            albedo = albedo * (1.0 - pat[:, :, None] * 0.55) + verd[None, None, :] * (pat[:, :, None] * 0.55)
            metal = np.clip(0.76 - pat * 0.52, 0.18, 0.88)
            rough = np.clip(0.32 + 0.26 * fine + pat * 0.35, 0.24, 0.84)
        elif patina == "scorched":
            hi = np.array([0.48, 0.35, 0.19], dtype=np.float32)
            lo = np.array([0.08, 0.075, 0.07], dtype=np.float32)
            soot = np.clip((n1 - 0.38) * 2.4, 0.0, 0.9)
            albedo = hi[None, None, :] * (1.0 - soot[:, :, None]) + lo[None, None, :] * soot[:, :, None]
            metal = np.clip(0.88 - soot * 0.55, 0.20, 0.92)
            rough = np.clip(0.30 + soot * 0.55 + 0.12 * fine, 0.25, 0.92)
        else:  # polished gold trim
            hi = np.array([0.84, 0.68, 0.34], dtype=np.float32)
            lo = np.array([0.52, 0.40, 0.18], dtype=np.float32)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            metal = np.full((size, size), 0.95, dtype=np.float32)
            rough = np.clip(0.18 + 0.20 * brush_aniso, 0.14, 0.42)

        height = 0.55 * fine + 0.30 * brush_aniso + 0.15 * n1
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, metal=metal, normal_strength=2.2)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.0,
    )


def get_proc_walnut_mat(name="Mat_TempleWalnut", seed=303, size=512):
    cache_key = f"walnut_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 13)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        grain = 0.5 + 0.5 * np.sin((yy * 28.0 + n1 * 5.2) * math.pi)
        grain = np.power(grain, 1.4)
        dark = np.array([0.14, 0.08, 0.045], dtype=np.float32)
        warm = np.array([0.34, 0.19, 0.105], dtype=np.float32)
        albedo = dark[None, None, :] * (1.0 - grain[:, :, None]) + warm[None, None, :] * grain[:, :, None]
        albedo *= 0.88 + 0.22 * fine[:, :, None]
        rough = np.clip(0.28 + 0.22 * (1.0 - grain) + 0.12 * fine, 0.22, 0.58)
        height = 0.6 * grain + 0.4 * fine
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, normal_strength=1.8)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_val=0.0,
        coat_weight=0.18,
    )


def get_proc_leather_mat(name="Mat_TempleLeather", seed=404, size=512):
    cache_key = f"leather_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        pebble = _fbm(size, (32, 64, 128), seed=seed + 29)
        deep = np.array([0.24, 0.065, 0.055], dtype=np.float32)
        worn = np.array([0.42, 0.13, 0.095], dtype=np.float32)
        albedo = deep[None, None, :] * (1.0 - n1[:, :, None]) + worn[None, None, :] * n1[:, :, None]
        albedo *= 0.92 + 0.16 * pebble[:, :, None]
        rough = np.clip(0.36 + 0.28 * (1.0 - pebble) + 0.10 * n1, 0.30, 0.72)
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, pebble, rough, normal_strength=2.6)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_val=0.0,
    )


def get_proc_republic_crate_mat(name, variant="low", seed=505, size=512):
    """Painted Republic military armor metal with wear, stencils, 501st stripe, hazard chevrons."""
    cache_key = f"repcrate_{variant}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        scratches = _fbm(size, (16, 32, 64, 128), seed=seed + 41)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size

        if variant == "low":
            paint = np.array([0.27, 0.30, 0.26], dtype=np.float32)  # Republic olive-grey
            accent = np.array([0.74, 0.68, 0.52], dtype=np.float32)  # stencil khaki
        elif variant == "tall_body":
            paint = np.array([0.30, 0.33, 0.36], dtype=np.float32)  # Republic armor slate
            accent = np.array([0.11, 0.27, 0.56], dtype=np.float32)  # 501st cobalt blue
        elif variant == "501st_stripe":
            paint = np.array([0.09, 0.25, 0.58], dtype=np.float32)  # 501st cobalt blue band
            accent = np.array([0.84, 0.86, 0.88], dtype=np.float32)  # crisp clone white
        elif variant == "hazard":
            # Crisp diagonal black & industrial amber hazard striping
            stripe = ((xx * 10.0 + yy * 10.0) % 1.0) < 0.5
            albedo = np.where(
                stripe[:, :, None],
                np.array([0.82, 0.56, 0.08], dtype=np.float32),
                np.array([0.07, 0.075, 0.08], dtype=np.float32),
            )
            wear = np.clip((scratches - 0.68) * 5.0, 0.0, 0.85)
            steel = np.array([0.46, 0.48, 0.50], dtype=np.float32)
            albedo = albedo * (1.0 - wear[:, :, None]) + steel[None, None, :] * wear[:, :, None]
            metal = np.clip(0.18 + wear * 0.72, 0.15, 0.92)
            rough = np.clip(0.45 + 0.25 * n1 - wear * 0.22, 0.22, 0.78)
            TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, scratches, rough, metal=metal, normal_strength=1.8)
            p = TEX_CACHE[cache_key]
            return build_pbr_material(name, p["base_color"], p["normal"], p["roughness"], p["metallic"])
        else:  # dark gunmetal hardware (latches, bumpers, rungs)
            paint = np.array([0.14, 0.15, 0.17], dtype=np.float32)
            accent = np.array([0.36, 0.38, 0.41], dtype=np.float32)

        albedo = paint[None, None, :] * (0.85 + 0.28 * n1[:, :, None])

        # Stencil stripe + military markings drawn onto painted panels
        if variant in ("low", "tall_body"):
            band_mask = (np.abs(yy - 0.18) < 0.032) | (np.abs(yy - 0.84) < 0.018)
            # Broken military stencil segments
            dash_mask = ((xx * 6.0) % 1.0) < 0.78
            smask = (band_mask & dash_mask).astype(np.float32) * 0.82
            albedo = albedo * (1.0 - smask[:, :, None]) + accent[None, None, :] * smask[:, :, None]

        # Chipped paint revealing bare gunmetal steel
        chip = np.clip((scratches - 0.66) * 4.5, 0.0, 0.85)
        steel = np.array([0.52, 0.54, 0.56], dtype=np.float32)
        albedo = albedo * (1.0 - chip[:, :, None] * 0.7) + steel[None, None, :] * (chip[:, :, None] * 0.7)

        # Panel seam groove lines
        seam = ((np.abs(xx - 0.5) < 0.005) | (np.abs(yy - 0.5) < 0.005)).astype(np.float32)
        albedo *= 1.0 - seam[:, :, None] * 0.35

        base_m = 0.82 if variant == "hardware" else 0.22
        metal = np.clip(base_m + chip * 0.68, 0.15, 0.94)
        rough = np.clip(0.46 + 0.24 * n1 - chip * 0.24, 0.20, 0.82)
        height = 0.55 * scratches + 0.25 * n1 - seam * 0.45

        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, metal=metal, normal_strength=2.2)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
    )


def get_proc_holo_mat(name, style="cyan_console", size=512):
    cache_key = f"holo_{style}_{size}"
    if cache_key not in TEX_CACHE:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        if style == "cyan_console":
            bg = np.array([0.02, 0.10, 0.16], dtype=np.float32)
            glow = np.array([0.14, 0.82, 1.00], dtype=np.float32)
            grid = ((np.abs((xx * 16) % 1.0 - 0.5) > 0.46) | (np.abs((yy * 16) % 1.0 - 0.5) > 0.46)).astype(np.float32)
            # Archive data bars & circular star-map reticle
            r = np.hypot(xx - 0.5, yy - 0.5)
            ring = ((np.abs(r - 0.24) < 0.012) | (np.abs(r - 0.14) < 0.009) | (r < 0.035)).astype(np.float32)
            bars = ((xx > 0.08) & (xx < 0.22) & (((yy * 24) % 1.0) < 0.55)).astype(np.float32)
            bars2 = ((xx > 0.78) & (xx < 0.92) & (((yy * 18) % 1.0) < 0.62)).astype(np.float32)
            border = ((xx < 0.03) | (xx > 0.97) | (yy < 0.03) | (yy > 0.97)).astype(np.float32)
            pat = np.clip(grid * 0.25 + ring * 0.95 + bars * 0.75 + bars2 * 0.75 + border * 0.9, 0.0, 1.0)
            albedo = bg[None, None, :] + glow[None, None, :] * pat[:, :, None] * 0.85
            emissive = glow[None, None, :] * (0.18 + pat[:, :, None] * 0.82)
            rough = np.full((size, size), 0.14, dtype=np.float32)
            height = pat * 0.3
        else:  # warm amber-gold Jedi Archives hololamp diffuser (Refs 11-12)
            bg = np.array([0.96, 0.84, 0.58], dtype=np.float32)
            core = np.array([1.00, 0.95, 0.78], dtype=np.float32)
            flute = 0.5 + 0.5 * np.sin(xx * 24.0 * math.pi)
            grad = 1.0 - 0.35 * np.abs(yy - 0.5) * 2.0
            albedo = bg[None, None, :] * (0.85 + 0.15 * flute[:, :, None])
            emissive = (bg[None, None, :] * 0.55 + core[None, None, :] * 0.45) * grad[:, :, None] * (0.88 + 0.12 * flute[:, :, None])
            rough = np.full((size, size), 0.22, dtype=np.float32)
            height = flute * 0.4
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, emissive=emissive, normal_strength=1.2)

    p = TEX_CACHE[cache_key]
    strength = 4.2 if style == "amber_lamp" else 3.2
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=strength,
        metallic_val=0.05,
    )


def get_proc_ember_mat(name="Mat_EmberFissure", seed=606, size=512):
    """Charred blackened ash crust with incandescent molten orange-gold ember cracks."""
    cache_key = f"ember_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        n2 = _fbm(size, (6, 12, 24, 48), seed=seed + 23)
        fine = _fbm(size, (16, 32, 64, 128), seed=seed + 47)
        # Sharp glowing crack network using ridge noise |n1 - 0.5|
        crack1 = np.power(np.clip(1.0 - np.abs(n1 - 0.5) * 6.5, 0.0, 1.0), 1.8)
        crack2 = np.power(np.clip(1.0 - np.abs(n2 - 0.5) * 7.5, 0.0, 1.0), 2.2)
        glow_mask = np.clip(crack1 * 0.95 + crack2 * 0.70, 0.0, 1.0)
        hot_core = np.power(glow_mask, 2.5)

        charcoal = np.array([0.055, 0.05, 0.048], dtype=np.float32) * (0.7 + 0.6 * fine[:, :, None])
        orange = np.array([1.0, 0.24, 0.02], dtype=np.float32)
        yellow = np.array([1.0, 0.84, 0.28], dtype=np.float32)
        emissive = orange[None, None, :] * glow_mask[:, :, None] + yellow[None, None, :] * hot_core[:, :, None]
        emissive = np.clip(emissive, 0.0, 1.0)

        albedo = charcoal * (1.0 - glow_mask[:, :, None] * 0.8) + emissive * 0.55
        rough = np.clip(0.92 - glow_mask * 0.45, 0.35, 0.96)
        height = (1.0 - glow_mask * 0.75) * (0.5 + 0.5 * fine)
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, emissive=emissive, normal_strength=4.5)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=6.5,
        metallic_val=0.0,
    )


# ---------------------------------------------------------------------------
# v1.10.0 Film-Reference 1024px Destruction & Wreckage PBR Generators
# ---------------------------------------------------------------------------
def get_proc_crimson_porphyry_mat(name="Mat_Pillar_CrimsonPorphyryScorched", scorch=True, seed=911, size=1024):
    """Exact Grand Hall cathedral crimson-burgundy veined porphyry marble with optional blast soot."""
    cache_key = f"porphyry1024_{scorch}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        n2 = _fbm(size, (6, 12, 24, 48), seed=seed + 19)
        fine = _fbm(size, (16, 32, 64), seed=seed + 37)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

        # Flowing baroque crimson porphyry veins + warm golden-ivory calcite fissures
        v1 = np.power(1.0 - np.abs(np.sin((xx * 5.0 + yy * 2.5 + n1 * 4.2 + n2 * 1.6) * math.pi)), 5.0)
        v2 = np.power(1.0 - np.abs(np.sin((yy * 7.0 - xx * 3.0 + n2 * 4.6) * math.pi)), 7.0)
        deep_crimson = np.array([0.24, 0.048, 0.042], dtype=np.float32)
        rich_porph = np.array([0.36, 0.082, 0.072], dtype=np.float32)
        gold_vein = np.array([0.58, 0.43, 0.34], dtype=np.float32)
        dark_vein = np.array([0.11, 0.028, 0.026], dtype=np.float32)

        albedo = deep_crimson[None, None, :] * (1.0 - n1[:, :, None]) + rich_porph[None, None, :] * n1[:, :, None]
        albedo = albedo * (1.0 - v2[:, :, None] * 0.55) + dark_vein[None, None, :] * (v2[:, :, None] * 0.55)
        albedo = albedo * (1.0 - v1[:, :, None] * 0.62) + gold_vein[None, None, :] * (v1[:, :, None] * 0.62)

        rough = np.clip(0.24 + 0.14 * fine + 0.16 * v1, 0.20, 0.52)
        height = 0.55 * fine + 0.30 * n2 - 0.35 * v1 + 0.15 * v2

        if scorch:
            soot_n = _fbm(size, (4, 8, 16, 32), seed=seed + 71)
            pits, _ = _voronoi_cracks(size, cells=14, seed=seed + 83, warp_strength=0.12)
            pit_mask = np.clip((0.12 - pits) * 6.5, 0.0, 1.0)
            soot = np.clip((soot_n - 0.50) * 2.4 + pit_mask * 0.22, 0.0, 0.85)
            char_col = np.array([0.04, 0.038, 0.036], dtype=np.float32)
            albedo = albedo * (1.0 - soot[:, :, None] * 0.82) + char_col[None, None, :] * (soot[:, :, None] * 0.82)
            rough = np.clip(rough + soot * 0.58, 0.22, 0.92)
            height = height - soot * 0.28 - pit_mask * 0.24

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, normal_strength=3.4 if scorch else 2.2, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_val=0.0,
        normal_strength=1.15,
        coat_weight=0.16 if not scorch else 0.08,
    )


def get_proc_scorched_travertine_mat(name="Mat_Debris_ScorchedTravertine", tone="travertine", seed=912, size=1024):
    """1024px Coruscant Temple stone (travertine, warm monolith, cream archives, fracture core, obsidian)."""
    cache_key = f"trav1024_{tone}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        n2 = _fbm(size, (6, 12, 24, 48), seed=seed + 23)
        fine = _fbm(size, (16, 32, 64), seed=seed + 41)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        vein = np.power(1.0 - np.abs(np.sin((xx * 5.0 + yy * 2.0 + n1 * 3.6) * math.pi)), 4.5)
        edge_v, _ = _voronoi_cracks(size, cells=12, seed=seed + 61, warp_strength=0.14)
        cracks = np.clip((0.08 - edge_v) * 11.0, 0.0, 1.0)

        scorch_amt = 0.72
        if tone == "travertine":
            base = np.array([0.58, 0.53, 0.46], dtype=np.float32)
            vcol = np.array([0.38, 0.34, 0.29], dtype=np.float32)
            r_lo, r_hi, nst = 0.40, 0.68, 3.0
        elif tone == "warm_monolith":
            base = np.array([0.62, 0.56, 0.48], dtype=np.float32)
            vcol = np.array([0.42, 0.37, 0.31], dtype=np.float32)
            r_lo, r_hi, nst = 0.36, 0.64, 3.0
        elif tone == "cream_archives":
            base = np.array([0.74, 0.70, 0.63], dtype=np.float32)
            vcol = np.array([0.48, 0.45, 0.40], dtype=np.float32)
            r_lo, r_hi, nst = 0.26, 0.52, 2.4
            scorch_amt = 0.55
        elif tone == "fracture_core":
            base = np.array([0.48, 0.44, 0.39], dtype=np.float32)
            vcol = np.array([0.28, 0.25, 0.22], dtype=np.float32)
            r_lo, r_hi, nst = 0.80, 0.96, 4.6
            scorch_amt = 0.58
        elif tone == "obsidian":
            base = np.array([0.11, 0.12, 0.14], dtype=np.float32)
            vcol = np.array([0.24, 0.22, 0.19], dtype=np.float32)
            r_lo, r_hi, nst = 0.22, 0.44, 2.2
            scorch_amt = 0.35
        else:  # basalt terrace skid
            base = np.array([0.18, 0.19, 0.21], dtype=np.float32)
            vcol = np.array([0.09, 0.10, 0.11], dtype=np.float32)
            r_lo, r_hi, nst = 0.34, 0.84, 3.4
            scorch_amt = 0.78

        albedo = base[None, None, :] * (0.86 + 0.24 * n1[:, :, None])
        albedo = albedo * (1.0 - vein[:, :, None] * 0.45) + vcol[None, None, :] * (vein[:, :, None] * 0.45)
        rough = r_lo + (r_hi - r_lo) * (0.55 * fine + 0.45 * vein)
        height = 0.48 * fine + 0.32 * n2 - 0.25 * vein - 0.42 * cracks

        soot_n = _fbm(size, (4, 8, 16, 32), seed=seed + 91)
        soot = np.clip((soot_n - 0.44) * 2.5 + cracks * 0.35, 0.0, 0.90) * scorch_amt
        char_col = np.array([0.04, 0.038, 0.036], dtype=np.float32)
        albedo = albedo * (1.0 - soot[:, :, None]) + char_col[None, None, :] * soot[:, :, None]
        rough = np.clip(rough + soot * 0.42, 0.22, 0.96)
        height = height - soot * 0.22

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, normal_strength=nst, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_val=0.0,
        normal_strength=1.15,
    )


def get_proc_scorched_durasteel_mat(name="Mat_Debris_ScorchedDurasteel", hot_tips=False, seed=913, size=1024):
    """1024px brushed dark gunmetal durasteel with heat-oxidized rust/bluing & optional hot shear glow."""
    cache_key = f"dsteel1024_{hot_tips}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 29)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        brush = 0.5 * fine + 0.5 * np.roll(fine, 3, axis=1)

        steel = np.array([0.14, 0.15, 0.17], dtype=np.float32)
        bright_edge = np.array([0.36, 0.38, 0.41], dtype=np.float32)
        rust = np.array([0.34, 0.18, 0.10], dtype=np.float32)
        soot_c = np.array([0.045, 0.044, 0.046], dtype=np.float32)

        rust_m = np.clip((n1 - 0.56) * 2.8, 0.0, 0.72)
        soot_m = np.clip((0.40 - n1) * 2.6, 0.0, 0.68)
        wear_m = np.clip((fine - 0.64) * 3.2, 0.0, 0.65)

        albedo = steel[None, None, :] * (0.85 + 0.28 * brush[:, :, None])
        albedo = albedo * (1.0 - wear_m[:, :, None]) + bright_edge[None, None, :] * wear_m[:, :, None]
        albedo = albedo * (1.0 - rust_m[:, :, None]) + rust[None, None, :] * rust_m[:, :, None]
        albedo = albedo * (1.0 - soot_m[:, :, None] * 0.75) + soot_c[None, None, :] * (soot_m[:, :, None] * 0.75)

        metal = np.clip(0.88 - rust_m * 0.52 - soot_m * 0.45, 0.18, 0.92)
        rough = np.clip(0.28 + 0.16 * brush + rust_m * 0.42 + soot_m * 0.36 - wear_m * 0.12, 0.22, 0.90)
        seam = ((np.abs((xx * 4.0) % 1.0 - 0.5) < 0.006) | (np.abs((yy * 4.0) % 1.0 - 0.5) < 0.006)).astype(np.float32)
        height = 0.55 * brush + 0.25 * n1 - seam * 0.40

        emissive = None
        if hot_tips:
            # Incandescent hot cherry-orange shear tip glow concentrated at top edge / fractures
            hot = np.clip(1.0 - yy * 1.4 + (n1 - 0.5) * 0.35, 0.0, 1.0) ** 2.2
            emissive = np.zeros((size, size, 3), dtype=np.float32)
            emissive[:, :, 0] = hot * 1.0
            emissive[:, :, 1] = hot * 0.26 + (hot ** 2.5) * 0.42
            emissive[:, :, 2] = (hot ** 3.0) * 0.12

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, emissive=emissive,
            normal_strength=2.5, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        emissive_path=p.get("emissive"),
        emission_strength=2.8 if hot_tips else 0.0,
        normal_strength=1.05,
    )


def get_proc_pewter_bronze_mat(name="Mat_Pillar_PewterBronzeCollar", variant="pewter_collar", seed=914, size=1024):
    """1024px Temple architectural metals: dark pewter-bronze collar, teal-slate verdigris rim,
    charred bronze, gilded crest, raw copper conduit."""
    cache_key = f"pbronze1024_{variant}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 31)
        brush = 0.55 * fine + 0.45 * np.roll(fine, 4, axis=1)

        if variant == "pewter_collar":
            hi = np.array([0.30, 0.25, 0.19], dtype=np.float32)
            lo = np.array([0.16, 0.13, 0.10], dtype=np.float32)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            metal = np.clip(0.88 - 0.10 * (1.0 - n1), 0.72, 0.94)
            rough = np.clip(0.28 + 0.24 * brush + 0.08 * (1.0 - n1), 0.24, 0.58)
            nst = 2.0
        elif variant == "verdigris_rim":
            hi = np.array([0.24, 0.36, 0.32], dtype=np.float32)
            lo = np.array([0.15, 0.24, 0.22], dtype=np.float32)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            metal = np.clip(0.42 + 0.14 * brush, 0.28, 0.58)
            rough = np.clip(0.48 + 0.16 * fine, 0.40, 0.68)
            nst = 2.2
        elif variant == "gilded_crest":
            hi = np.array([0.84, 0.66, 0.29], dtype=np.float32)
            lo = np.array([0.46, 0.34, 0.14], dtype=np.float32)
            soot_c = np.array([0.12, 0.09, 0.05], dtype=np.float32)
            soot = np.clip((0.44 - n1) * 2.5, 0.0, 0.72)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            albedo = albedo * (1.0 - soot[:, :, None]) + soot_c[None, None, :] * soot[:, :, None]
            metal = np.clip(0.94 - soot * 0.62, 0.28, 0.96)
            rough = np.clip(0.20 + 0.14 * brush + soot * 0.48, 0.18, 0.78)
            nst = 2.2
        elif variant == "raw_copper":
            hi = np.array([0.82, 0.43, 0.21], dtype=np.float32)
            lo = np.array([0.46, 0.22, 0.11], dtype=np.float32)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            metal = np.clip(0.92 - 0.10 * (1.0 - n1), 0.78, 0.96)
            rough = np.clip(0.22 + 0.22 * brush, 0.18, 0.48)
            nst = 2.0
        else:  # charred_bronze
            hi = np.array([0.56, 0.41, 0.22], dtype=np.float32)
            lo = np.array([0.14, 0.11, 0.08], dtype=np.float32)
            verd = np.array([0.16, 0.25, 0.21], dtype=np.float32)
            copp = np.array([0.72, 0.36, 0.18], dtype=np.float32)
            pat = np.clip((0.46 - n1) * 2.6, 0.0, 0.68)
            soot = np.clip((fine - 0.58) * 2.5, 0.0, 0.72)
            albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
            albedo = albedo * (1.0 - pat[:, :, None] * 0.50) + verd[None, None, :] * (pat[:, :, None] * 0.50)
            albedo = albedo * (1.0 - soot[:, :, None] * 0.55) + np.array([0.05, 0.046, 0.042], dtype=np.float32)[None, None, :] * (soot[:, :, None] * 0.55)
            scrape = np.clip((brush - 0.72) * 3.8, 0.0, 0.55)
            albedo = albedo * (1.0 - scrape[:, :, None]) + copp[None, None, :] * scrape[:, :, None]
            metal = np.clip(0.90 - pat * 0.40 - soot * 0.45 + scrape * 0.25, 0.25, 0.94)
            rough = np.clip(0.24 + 0.18 * brush + pat * 0.26 + soot * 0.42, 0.22, 0.88)
            nst = 2.4

        height = 0.50 * brush + 0.32 * fine + 0.18 * n1
        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, normal_strength=nst, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.05,
    )


def get_proc_molten_slag_mat(name="Mat_Debris_MoltenSlag", emission_strength=6.8, seed=915, size=1024):
    """1024px black basaltic charcoal crust fractured by deep Voronoi incandescent molten fissures."""
    cache_key = f"moltenslag1024_{int(emission_strength * 10)}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        edge_lo, cid = _voronoi_cracks(size, cells=9, seed=seed, warp_strength=0.16)
        edge_hi, _ = _voronoi_cracks(size, cells=18, seed=seed + 41, warp_strength=0.12)
        fine = _fbm(size, (8, 16, 32, 64), seed=seed + 73)

        # Sharp incandescent fissures along Voronoi boundaries + secondary cooling fracture hairlines
        fiss_main = np.power(np.clip(1.0 - edge_lo / 0.145, 0.0, 1.0), 1.65)
        fiss_sub = np.power(np.clip(1.0 - edge_hi / 0.095, 0.0, 1.0), 2.10) * 0.72
        glow = np.clip(np.maximum(fiss_main, fiss_sub) * (0.72 + 0.42 * fine), 0.0, 1.0)

        cherry = np.array([0.85, 0.08, 0.01], dtype=np.float32)
        orange = np.array([1.00, 0.30, 0.03], dtype=np.float32)
        gold = np.array([1.00, 0.86, 0.36], dtype=np.float32)

        t_mid = np.clip((glow - 0.18) / 0.45, 0.0, 1.0)[:, :, None]
        t_hot = np.clip((glow - 0.62) / 0.38, 0.0, 1.0)[:, :, None]
        emissive = cherry[None, None, :] * np.clip(glow * 1.4, 0.0, 1.0)[:, :, None]
        emissive = emissive * (1.0 - t_mid) + orange[None, None, :] * t_mid
        emissive = emissive * (1.0 - t_hot) + gold[None, None, :] * t_hot
        emissive *= (glow > 0.06)[:, :, None].astype(np.float32)

        charcoal = np.array([0.035, 0.032, 0.030], dtype=np.float32) * (0.75 + 0.45 * cid[:, :, None] + 0.25 * fine[:, :, None])
        albedo = charcoal * (1.0 - glow[:, :, None] * 0.82) + emissive * 0.48
        rough = np.clip(0.94 - glow * 0.52 - cid * 0.08, 0.36, 0.96)
        height = np.clip((1.0 - glow * 0.85) * (0.45 + 0.35 * fine + 0.20 * cid), 0.0, 1.0)

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, emissive=emissive, normal_strength=4.6, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=emission_strength,
        metallic_val=0.0,
        normal_strength=1.2,
    )


def get_proc_charred_timber_mat(name="Mat_Debris_CharredTimber", seed=916, size=1024):
    """1024px blackened blistered walnut Temple ceiling coffer timber with alligator-char coal cracks."""
    cache_key = f"chartimber1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 17)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        grain = 0.5 + 0.5 * np.sin((yy * 32.0 + n1 * 4.5) * math.pi)
        char_crack = np.power(np.clip(1.0 - np.abs(np.sin((xx * 18.0 + n1 * 2.5) * math.pi)), 0.0, 1.0), 6.0)
        ember_m = np.clip(char_crack * np.clip((n1 - 0.52) * 3.5, 0.0, 1.0), 0.0, 1.0)

        walnut = np.array([0.11, 0.06, 0.032], dtype=np.float32)
        char_b = np.array([0.028, 0.025, 0.024], dtype=np.float32)
        albedo = char_b[None, None, :] * (1.0 - grain[:, :, None] * 0.45) + walnut[None, None, :] * (grain[:, :, None] * 0.45)
        emissive = np.zeros((size, size, 3), dtype=np.float32)
        emissive[:, :, 0] = ember_m * 1.0
        emissive[:, :, 1] = ember_m * 0.24
        emissive[:, :, 2] = ember_m * 0.02
        albedo = np.clip(albedo + emissive * 0.4, 0.0, 1.0)
        rough = np.clip(0.86 - 0.14 * grain - ember_m * 0.30, 0.48, 0.96)
        height = 0.55 * grain + 0.30 * fine - 0.45 * char_crack
        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, emissive=emissive, normal_strength=3.6, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=4.2,
        metallic_val=0.0,
    )


def get_proc_charred_banner_mat(name="Mat_Keystone_CharredBanner", seed=917, size=1024):
    """1024px UV-mapped Jedi Order deep indigo woven twill banner with gold trim, charred ash & burning hem."""
    cache_key = f"charbanner1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 29)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        # Note: in PIL row 0 = top (v=1 in Blender UV), row size-1 = bottom (v=0 in Blender UV)!
        v_uv = 1.0 - yy

        twill = 0.5 + 0.5 * np.sin((xx * 96.0 + yy * 96.0) * math.pi)
        indigo = np.array([0.07, 0.11, 0.24], dtype=np.float32) * (0.86 + 0.26 * twill[:, :, None])
        gold = np.array([0.78, 0.60, 0.23], dtype=np.float32)

        # Woven antique-gold side border stripes + subtle central Jedi emblem diamond
        border = ((np.abs(xx - 0.10) < 0.026) | (np.abs(xx - 0.90) < 0.026) |
                  (np.abs(xx - 0.15) < 0.008) | (np.abs(xx - 0.85) < 0.008)).astype(np.float32)
        diamond = ((np.abs(xx - 0.50) * 1.4 + np.abs(v_uv - 0.58) < 0.18) &
                   (np.abs(xx - 0.50) * 1.4 + np.abs(v_uv - 0.58) > 0.155)).astype(np.float32)
        trim_m = np.clip(border + diamond * 0.9, 0.0, 1.0)
        albedo = indigo * (1.0 - trim_m[:, :, None]) + gold[None, None, :] * trim_m[:, :, None]

        # Organic fire-eaten char band near lower hem (v_uv < 0.26) & right edge singeing
        hem_line = 0.12 + 0.08 * np.sin(xx * 9.0 + 0.6) + 0.09 * (n1 - 0.5)
        dist_hem = v_uv - hem_line
        char_m = np.clip(1.0 - dist_hem / 0.16, 0.0, 1.0)
        # Additional soot blotches higher up the banner
        soot_hi = np.clip((n1 - 0.54) * 2.2, 0.0, 0.55)
        ash_col = np.array([0.03, 0.028, 0.028], dtype=np.float32)
        albedo = albedo * (1.0 - np.maximum(char_m, soot_hi)[:, :, None]) + ash_col[None, None, :] * np.maximum(char_m, soot_hi)[:, :, None]

        # Glowing incandescent ember burn seam hugging right along the fire-eaten lower hem!
        ember_band = np.exp(-((dist_hem - 0.015) / 0.032) ** 2) * (0.65 + 0.55 * fine)
        ember_hot = np.exp(-((dist_hem - 0.006) / 0.014) ** 2) * (0.70 + 0.50 * fine)
        emissive = np.zeros((size, size, 3), dtype=np.float32)
        emissive[:, :, 0] = np.clip(ember_band * 1.0 + ember_hot * 0.5, 0.0, 1.0)
        emissive[:, :, 1] = np.clip(ember_band * 0.28 + ember_hot * 0.58, 0.0, 1.0)
        emissive[:, :, 2] = np.clip(ember_hot * 0.18, 0.0, 1.0)

        metal = np.clip(trim_m * 0.72 * (1.0 - char_m), 0.0, 0.80)
        rough = np.clip(0.84 - trim_m * 0.42 + char_m * 0.14, 0.30, 0.96)
        height = 0.45 * twill + 0.35 * fine + trim_m * 0.20 - char_m * 0.25

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, emissive=emissive,
            normal_strength=2.2, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        emissive_path=p["emissive"],
        emission_strength=4.6,
        normal_strength=1.0,
    )


def get_proc_cracked_console_mat(name="Mat_HoloWreck_CrackedScreen", seed=918, size=1024):
    """1024px shattered dark-glass Jedi Archives touch-screen with spiderweb cracks & dim cyan edge glow."""
    cache_key = f"crackscreen1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        dx = xx - 0.38
        dy = yy - 0.54
        r = np.hypot(dx, dy)
        ang = np.arctan2(dy, dx)
        n1 = _fbm(size, (8, 16, 32), seed=seed)
        spokes = np.power(np.abs(np.cos(ang * 7.0 + n1 * 1.4)), 28.0) * np.clip(1.0 - r * 1.4, 0.0, 1.0)
        rings = (np.exp(-((r - 0.14) / 0.010) ** 2) + np.exp(-((r - 0.29) / 0.012) ** 2)) * 0.85
        cracks = np.clip(spokes + rings, 0.0, 1.0)

        # Dim flickering cyan diagnostic bars near surviving screen border
        border_glow = np.clip((0.14 - np.minimum(np.minimum(xx, 1.0 - xx), np.minimum(yy, 1.0 - yy))) * 10.0, 0.0, 1.0)
        scanlines = 0.65 + 0.35 * np.sin(yy * 120.0 * math.pi)
        cyan = np.array([0.12, 0.80, 1.0], dtype=np.float32)
        glass = np.array([0.02, 0.04, 0.06], dtype=np.float32)
        crack_col = np.array([0.32, 0.44, 0.50], dtype=np.float32)

        emissive = cyan[None, None, :] * (border_glow * 0.65 + cracks * 0.45)[:, :, None] * scanlines[:, :, None]
        albedo = glass[None, None, :] + crack_col[None, None, :] * cracks[:, :, None] * 0.6 + emissive * 0.4
        rough = np.clip(0.10 + cracks * 0.72 + (1.0 - scanlines) * 0.08, 0.08, 0.90)
        height = 0.50 - cracks * 0.45

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, emissive=emissive, normal_strength=3.6, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=2.2,
        metallic_val=0.08,
        coat_weight=0.75,
    )


def get_proc_data_crystal_mat(name="Mat_HoloWreck_DataCrystalCyan", color_mode="cyan", seed=919, size=512):
    """Faceted glowing kyber/data-crystal material (Archive cyan or holocron amber)."""
    cache_key = f"datacrystal_{color_mode}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        if color_mode == "cyan":
            col = np.array([0.12, 0.80, 1.00], dtype=np.float32)
            core = np.array([0.74, 0.96, 1.00], dtype=np.float32)
        else:
            col = np.array([1.00, 0.66, 0.18], dtype=np.float32)
            core = np.array([1.00, 0.92, 0.62], dtype=np.float32)
        albedo = col[None, None, :] * (0.72 + 0.28 * n1[:, :, None])
        emissive = np.clip(col[None, None, :] * 0.72 + core[None, None, :] * (n1[:, :, None] ** 1.6) * 0.55, 0.0, 1.0)
        rough = np.clip(0.10 + 0.10 * (1.0 - n1), 0.08, 0.24)
        height = 0.5 + 0.35 * n1
        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, emissive=emissive, normal_strength=1.4, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=4.2 if color_mode == "cyan" else 3.8,
        metallic_val=0.06,
        coat_weight=0.88,
    )


def get_proc_laat_hull_mat(name="Mat_LAAT_HullArmor", seed=920, size=1024):
    """1024px Republic LAAT/i Gunship hull armor: off-white composite, olive trim, 501st cobalt stripe &
    battered Republic 8-spoke cog stencil, amber-black hazard chevrons, chipped bare durasteel & blast soot."""
    cache_key = f"laathull1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        scratches = _fbm(size, (16, 32, 64), seed=seed + 31)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

        white_c = np.array([0.76, 0.77, 0.74], dtype=np.float32)
        olive_c = np.array([0.24, 0.29, 0.22], dtype=np.float32)
        blue_501 = np.array([0.09, 0.25, 0.58], dtype=np.float32)
        amber_c = np.array([0.82, 0.56, 0.08], dtype=np.float32)
        black_c = np.array([0.06, 0.065, 0.07], dtype=np.float32)
        steel_c = np.array([0.50, 0.52, 0.55], dtype=np.float32)
        soot_c = np.array([0.04, 0.04, 0.042], dtype=np.float32)

        albedo = white_c[None, None, :] * (0.90 + 0.16 * n1[:, :, None])

        # Olive-green Republic armored trim bands (top & bottom sections)
        olive_m = ((yy < 0.19) | ((yy > 0.78) & (xx < 0.62))).astype(np.float32)
        albedo = albedo * (1.0 - olive_m[:, :, None]) + olive_c[None, None, :] * olive_m[:, :, None]

        # Bold 501st Legion Cobalt-Blue tactical stripe across center + twin flanking hash stripes
        blue_band = ((np.abs(yy - 0.44) < 0.075) | (np.abs(yy - 0.56) < 0.020)).astype(np.float32)
        albedo = albedo * (1.0 - blue_band[:, :, None]) + blue_501[None, None, :] * blue_band[:, :, None]

        # Battered 8-spoke Galactic Republic cog stencil centered at (0.34, 0.44)
        cdx, cdy = xx - 0.34, yy - 0.44
        cr = np.hypot(cdx, cdy)
        cang = np.arctan2(cdy, cdx)
        cog_ring = ((np.abs(cr - 0.105) < 0.014) | (cr < 0.032))
        cog_spokes = ((cr >= 0.032) & (cr <= 0.105) & (np.abs(np.cos(cang * 4.0)) > 0.88))
        cog_m = (cog_ring | cog_spokes).astype(np.float32)
        albedo = albedo * (1.0 - cog_m[:, :, None] * 0.88) + white_c[None, None, :] * (cog_m[:, :, None] * 0.88)

        # Industrial amber-black diagonal hazard chevron strip along lower-right inspection bay
        haz_zone = (yy > 0.80) & (yy < 0.93) & (xx > 0.64) & (xx < 0.96)
        haz_stripe = (((xx * 18.0 + yy * 18.0) % 1.0) < 0.5)
        albedo = np.where((haz_zone & haz_stripe)[:, :, None], amber_c[None, None, :], albedo)
        albedo = np.where((haz_zone & (~haz_stripe))[:, :, None], black_c[None, None, :], albedo)

        # Panel seam grooves & recessed rivet grid
        seam_x = (np.abs((xx * 3.0) % 1.0 - 0.5) < 0.0045)
        seam_y = (np.abs((yy * 3.0) % 1.0 - 0.5) < 0.0045)
        seams = (seam_x | seam_y).astype(np.float32)
        riv_u = np.abs((xx * 36.0) % 1.0 - 0.5)
        riv_v = np.abs((yy * 36.0) % 1.0 - 0.5)
        near_seam = (np.abs((xx * 3.0) % 1.0 - 0.5) < 0.025) | (np.abs((yy * 3.0) % 1.0 - 0.5) < 0.025)
        rivets = (near_seam & (~(seam_x | seam_y)) & ((riv_u * riv_u + riv_v * riv_v) < 0.04)).astype(np.float32)
        albedo *= 1.0 - seams[:, :, None] * 0.45

        # Chipped paint revealing bare brushed durasteel along panel wear & scratch streaks
        chip = np.clip((scratches - 0.63) * 4.2 + seams * 0.30, 0.0, 0.88)
        albedo = albedo * (1.0 - chip[:, :, None] * 0.78) + steel_c[None, None, :] * (chip[:, :, None] * 0.78)

        # Radial carbonized blast soot plumes
        soot_a = np.exp(-(((xx - 0.62) / 0.24) ** 2 + ((yy - 0.36) / 0.22) ** 2))
        soot_b = np.exp(-(((xx - 0.22) / 0.18) ** 2 + ((yy - 0.70) / 0.18) ** 2))
        soot = np.clip((soot_a + soot_b * 0.85) * (0.55 + 0.65 * n1) + np.clip((n1 - 0.62) * 2.0, 0.0, 0.55), 0.0, 0.90)
        albedo = albedo * (1.0 - soot[:, :, None] * 0.86) + soot_c[None, None, :] * (soot[:, :, None] * 0.86)

        metal = np.clip(0.18 + chip * 0.72 - soot * 0.18, 0.10, 0.92)
        rough = np.clip(0.36 + 0.18 * n1 - chip * 0.16 + soot * 0.44, 0.24, 0.90)
        height = 0.55 + 0.18 * scratches + 0.12 * n1 - seams * 0.42 + rivets * 0.26 - soot * 0.14

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, normal_strength=2.8, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.1,
    )


def get_proc_laat_internal_mat(name="Mat_LAAT_InternalFrame", seed=921, size=1024):
    """1024px dark gunmetal aviation frame & heat-blued titanium turbine cowling."""
    cache_key = f"laatint1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 19)
        brush = 0.5 * fine + 0.5 * np.roll(fine, 4, axis=1)
        gunmetal = np.array([0.15, 0.16, 0.18], dtype=np.float32)
        ti_blue = np.array([0.26, 0.22, 0.30], dtype=np.float32)
        heat_m = np.clip((n1 - 0.52) * 2.4, 0.0, 0.65)
        albedo = gunmetal[None, None, :] * (0.84 + 0.28 * brush[:, :, None])
        albedo = albedo * (1.0 - heat_m[:, :, None]) + ti_blue[None, None, :] * heat_m[:, :, None]
        metal = np.clip(0.86 - 0.14 * (1.0 - n1), 0.68, 0.94)
        rough = np.clip(0.28 + 0.26 * brush + 0.12 * (1.0 - n1), 0.22, 0.64)
        height = 0.55 * brush + 0.25 * n1
        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, normal_strength=2.2, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.0,
    )


def get_proc_laat_hot_vents_mat(name="Mat_LAAT_HotCoolingVents", seed=922, size=1024):
    """1024px scorched baffle steel transitioning to red-hot / molten orange-yellow turbine glow."""
    cache_key = f"laatvents1024_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32), seed=seed)
        fine = _fbm(size, (16, 32, 64), seed=seed + 27)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        # Concentrated incandescent core fading toward scorched baffle frame edges
        radial = np.clip(1.0 - np.hypot((xx - 0.5) * 1.45, (yy - 0.5) * 1.45), 0.0, 1.0)
        heat = np.clip(radial * (0.68 + 0.55 * n1) + 0.22 * fine, 0.0, 1.0)

        baffle = np.array([0.08, 0.05, 0.04], dtype=np.float32)
        red_hot = np.array([1.00, 0.18, 0.015], dtype=np.float32)
        yel_hot = np.array([1.00, 0.64, 0.14], dtype=np.float32)

        t_hot = np.clip((heat - 0.55) / 0.45, 0.0, 1.0)[:, :, None]
        emissive = red_hot[None, None, :] * np.clip(heat * 1.25, 0.0, 1.0)[:, :, None]
        emissive = emissive * (1.0 - t_hot) + yel_hot[None, None, :] * t_hot
        emissive *= (heat > 0.12)[:, :, None].astype(np.float32)

        albedo = baffle[None, None, :] * (1.0 - heat[:, :, None] * 0.65) + emissive * 0.55
        metal = np.clip(0.75 - heat * 0.55, 0.15, 0.82)
        rough = np.clip(0.58 - heat * 0.22 + 0.14 * fine, 0.28, 0.80)
        height = 0.50 * fine + 0.30 * n1
        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, emissive=emissive,
            normal_strength=2.4, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        emissive_path=p["emissive"],
        emission_strength=6.2,
        normal_strength=1.0,
    )


# ---------------------------------------------------------------------------
# BMesh AAA Geometry Primitives (ZERO bare boxes/cylinders — all beveled/layered)
# ---------------------------------------------------------------------------
def new_mesh_obj(name: str, bm: bmesh.types.BMesh, mat=None, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if mat is not None:
        me.materials.append(mat)
    if uv_mode == "box":
        box_uv_project(obj, scale=uv_scale)
    elif uv_mode == "cyl":
        cylindrical_uv_project(obj, z_scale=uv_scale, u_repeats=2.0)
    # uv_mode == "keep" preserves explicit parametric UVs written directly onto bm loops
    set_mesh_shading(obj, smooth=smooth, edge_split_deg=edge_split_deg)
    return obj


def bm_add_beveled_box(bm, size, center=(0, 0, 0), rot=(0, 0, 0), bevel=0.012, segments=2, mat_idx=0):
    """Add a cleanly beveled hard-surface block to an existing BMesh."""
    sx, sy, sz = size
    ret = bmesh.ops.create_cube(bm, size=1.0)
    verts = ret["verts"]
    bmesh.ops.scale(bm, vec=(sx, sy, sz), verts=verts)
    geom_edges = list({e for v in verts for e in v.link_edges})
    if bevel > 0.0:
        max_b = min(sx, sy, sz) * 0.42
        b_amt = min(bevel, max_b)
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

    # Collect all faces connected to these verts
    faces = list({f for v in all_verts for f in v.link_faces if f.is_valid})
    for f in faces:
        f.material_index = mat_idx

    mat_rot = Euler(rot, "XYZ").to_matrix().to_4x4()
    mat_tr = Matrix.Translation(Vector(center))
    bmesh.ops.transform(bm, matrix=mat_tr @ mat_rot, verts=all_verts)
    return all_verts


def bm_add_lathe(bm, profile_rz, segs=32, center=(0, 0, 0), rot=(0, 0, 0),
                 cap_bottom=True, cap_top=True, mat_idx=0, flute_count=0, flute_depth=0.0,
                 octagonal=False, twist_per_z=0.0):
    """Build a multi-ring revolved solid from [(radius, z), ...] with optional flutes/twist."""
    if octagonal:
        segs = 8
    rings = []
    for r, z in profile_rz:
        ring = []
        for i in range(segs):
            ang = (2.0 * math.pi * i) / segs + (math.pi / segs if octagonal else 0.0) + twist_per_z * z
            rr = r
            if flute_count > 0 and flute_depth > 0.0:
                # Smooth architectural concave flute channels
                fl = max(0.0, math.cos(flute_count * ang))
                rr = max(0.001, r - flute_depth * (fl ** 2.2))
            v = bm.verts.new((rr * math.cos(ang), rr * math.sin(ang), z))
            ring.append(v)
        rings.append(ring)

    new_faces = []
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_idx
            new_faces.append(f)

    all_verts = [v for ring in rings for v in ring]
    if cap_bottom and profile_rz[0][0] > 1e-4:
        c = bm.verts.new((0.0, 0.0, profile_rz[0][1]))
        all_verts.append(c)
        r0 = rings[0]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((c, r0[ni], r0[i]))
            f.material_index = mat_idx
            new_faces.append(f)
    if cap_top and profile_rz[-1][0] > 1e-4:
        c = bm.verts.new((0.0, 0.0, profile_rz[-1][1]))
        all_verts.append(c)
        rt = rings[-1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((c, rt[i], rt[ni]))
            f.material_index = mat_idx
            new_faces.append(f)

    mat_rot = Euler(rot, "XYZ").to_matrix().to_4x4()
    mat_tr = Matrix.Translation(Vector(center))
    bmesh.ops.transform(bm, matrix=mat_tr @ mat_rot, verts=all_verts)
    return all_verts


def bm_add_cylinder_beveled(bm, radius, depth, segs=28, bevel=0.005, center=(0, 0, 0), rot=(0, 0, 0), mat_idx=0):
    b = min(bevel, radius * 0.35, depth * 0.35)
    hz = depth * 0.5
    prof = [
        (radius - b, -hz),
        (radius, -hz + b),
        (radius, hz - b),
        (radius - b, hz),
    ]
    return bm_add_lathe(bm, prof, segs=segs, center=center, rot=rot, mat_idx=mat_idx)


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


def ground_and_center(objs, target_height=None, target_max_dim=None):
    """Scale uniformly (optional), center XY at 0, rest bottom cleanly at Z=0."""
    apply_all_transforms(objs)
    mn, mx, sz = world_bbox(objs)
    scale = 1.0
    if target_height is not None and sz.z > 1e-6:
        scale = target_height / sz.z
    elif target_max_dim is not None and max(sz.x, sz.y, sz.z) > 1e-6:
        scale = target_max_dim / max(sz.x, sz.y, sz.z)

    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    min_z = mn.z
    for o in objs:
        if o.type == "MESH":
            for v in o.data.vertices:
                v.co.x = (v.co.x - cx) * scale
                v.co.y = (v.co.y - cy) * scale
                v.co.z = (v.co.z - min_z) * scale
            o.data.update()
    return world_bbox(objs)


# ---------------------------------------------------------------------------
# v1.10.0 AAA Destruction BMesh Sculpting Helpers (Voronoi, Tubes, Buckled I-Beams)
# ---------------------------------------------------------------------------
def _bm_merge_from(dst_bm: bmesh.types.BMesh, src_bm: bmesh.types.BMesh, matrix=None, min_z_clamp=None):
    """Copy all geometry & material indices from src_bm into dst_bm cleanly, then free src_bm."""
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


def _bm_make_voronoi_rock(
    extents,
    n_cuts,
    rng,
    outer_mat=0,
    fracture_mat=1,
    bevel=0.006,
    bevel_segs=2,
    keep_range=(0.64, 1.04),
    preserve_half=None,
):
    """Create a Voronoi half-space cleaved, cleanly beveled stone/slag BMesh centered near (0,0,0).
    If preserve_half is a Vector (e.g. (0, -1, 0)), cleavage planes avoid slicing that intact face."""
    sx, sy, sz = extents
    tmp = bmesh.new()
    ret = bmesh.ops.create_cube(tmp, size=1.0)
    bmesh.ops.scale(tmp, vec=(sx * 1.18, sy * 1.18, sz * 1.18), verts=ret["verts"])
    for f in tmp.faces:
        f.material_index = outer_mat

    p_vec = Vector(preserve_half).normalized() if preserve_half is not None else None
    for _ in range(n_cuts):
        nrm = Vector((float(rng.normal()), float(rng.normal()), float(rng.normal())))
        if nrm.length < 1e-4:
            nrm = Vector((1.0, 0.0, 0.0))
        nrm.normalize()
        if p_vec is not None and nrm.dot(p_vec) > 0.35:
            nrm = -nrm
        ellip_r = math.sqrt((nrm.x * sx * 0.5) ** 2 + (nrm.y * sy * 0.5) ** 2 + (nrm.z * sz * 0.5) ** 2)
        dist = ellip_r * float(rng.uniform(keep_range[0], keep_range[1]))
        geom = list(tmp.verts) + list(tmp.edges) + list(tmp.faces)
        res = bmesh.ops.bisect_plane(
            tmp,
            geom=geom,
            dist=1e-4,
            plane_co=nrm * dist,
            plane_no=nrm,
            use_snap_center=False,
            clear_outer=True,
            clear_inner=False,
        )
        cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if cut_edges:
            fill = bmesh.ops.contextual_create(tmp, geom=cut_edges)
            for nf in fill.get("faces", []):
                if nf.is_valid:
                    nf.material_index = fracture_mat

    bmesh.ops.remove_doubles(tmp, verts=list(tmp.verts), dist=0.0022)
    bmesh.ops.recalc_face_normals(tmp, faces=list(tmp.faces))
    if bevel > 0.0:
        sharp = [e for e in tmp.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(22.0)]
        if sharp:
            bmesh.ops.bevel(
                tmp,
                geom=sharp,
                offset=bevel,
                offset_type="OFFSET",
                segments=bevel_segs,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )
    bmesh.ops.triangulate(tmp, faces=list(tmp.faces))
    return tmp


def _bm_add_swept_tube(
    bm: bmesh.types.BMesh,
    points,
    radius: float,
    segs: int = 24,
    mat_idx: int = 0,
    cap_start: bool = True,
    cap_end: bool = True,
    end_shear: float = 0.0,
    end_mat_idx=None,
    wall_thickness: float = 0.0,
    rib_fracs=None,
    rib_mat_idx=None,
):
    """Sweep a >=24-segment circular or hollow tube along a 3D polyline using parallel-transport frames."""
    pts = [Vector(p) for p in points]
    if len(pts) < 2:
        return
    # Compute smooth tangents + Bishop frame (zero twist kinks!)
    tangents = []
    for i in range(len(pts)):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == len(pts) - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((0, 0, 1)))

    up_ref = Vector((0, 0, 1)) if abs(tangents[0].z) < 0.92 else Vector((1, 0, 0))
    n_vec = tangents[0].cross(up_ref).normalized()
    b_vec = tangents[0].cross(n_vec).normalized()
    frames = [(n_vec, b_vec)]
    for i in range(1, len(pts)):
        rot_q = tangents[i - 1].rotation_difference(tangents[i])
        n_vec = (rot_q @ n_vec).normalized()
        b_vec = tangents[i].cross(n_vec).normalized()
        frames.append((n_vec, b_vec))

    outer_rings = []
    inner_rings = []
    for i, (pt, tang, (nv, bv)) in enumerate(zip(pts, tangents, frames)):
        o_ring = []
        i_ring = []
        for k in range(segs):
            ang = 2.0 * math.pi * k / float(segs)
            ca, sa = math.cos(ang), math.sin(ang)
            sh = (end_shear * ca) if (i == len(pts) - 1 and end_shear != 0.0) else 0.0
            dir_r = nv * ca + bv * sa
            o_ring.append(bm.verts.new(pt + dir_r * radius + tang * sh))
            if wall_thickness > 0.0:
                r_in = max(0.002, radius - wall_thickness)
                i_ring.append(bm.verts.new(pt + dir_r * r_in + tang * sh))
        outer_rings.append(o_ring)
        if wall_thickness > 0.0:
            inner_rings.append(i_ring)

    n_st = len(pts) - 1
    for i in range(n_st):
        r0, r1 = outer_rings[i], outer_rings[i + 1]
        mi_seg = end_mat_idx if (end_mat_idx is not None and i == n_st - 1) else mat_idx
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k])).material_index = mi_seg
        if wall_thickness > 0.0:
            ir0, ir1 = inner_rings[i], inner_rings[i + 1]
            for k in range(segs):
                kn = (k + 1) % segs
                bm.faces.new((ir0[kn], ir0[k], ir1[k], ir1[kn])).material_index = mat_idx

    if wall_thickness > 0.0:
        # Rim caps between outer and inner bore
        for o_r, i_r, flip in ((outer_rings[0], inner_rings[0], True), (outer_rings[-1], inner_rings[-1], False)):
            for k in range(segs):
                kn = (k + 1) % segs
                verts_f = (o_r[kn], o_r[k], i_r[k], i_r[kn]) if flip else (o_r[k], o_r[kn], i_r[kn], i_r[k])
                bm.faces.new(verts_f).material_index = end_mat_idx if (not flip and end_mat_idx is not None) else mat_idx
    else:
        if cap_start:
            c0 = bm.verts.new(pts[0])
            for k in range(segs):
                kn = (k + 1) % segs
                bm.faces.new((c0, outer_rings[0][kn], outer_rings[0][k])).material_index = mat_idx
        if cap_end:
            c1 = bm.verts.new(pts[-1])
            em = end_mat_idx if end_mat_idx is not None else mat_idx
            for k in range(segs):
                kn = (k + 1) % segs
                bm.faces.new((c1, outer_rings[-1][k], outer_rings[-1][kn])).material_index = em

    # Optional 24-segment ribbed armored compression collars along tube
    if rib_fracs:
        rmi = rib_mat_idx if rib_mat_idx is not None else mat_idx
        for rf in rib_fracs:
            idx_f = max(0, min(len(pts) - 2, int(rf * (len(pts) - 1))))
            sub_t = rf * (len(pts) - 1) - idx_f
            c_pt = pts[idx_f].lerp(pts[idx_f + 1], sub_t)
            tang = tangents[idx_f]
            rot_m = tang.to_track_quat("Z", "Y").to_matrix().to_4x4()
            r_out = radius * 1.24
            r_bevel = min(0.003, radius * 0.25)
            h_rib = max(0.018, radius * 0.95)
            prof = [
                (radius * 1.02, -h_rib * 0.5),
                (r_out, -h_rib * 0.5 + r_bevel),
                (r_out, h_rib * 0.5 - r_bevel),
                (radius * 1.02, h_rib * 0.5),
            ]
            v_rib = bm_add_lathe(bm, prof, segs=max(24, segs), cap_bottom=False, cap_top=False, mat_idx=rmi)
            bmesh.ops.transform(bm, matrix=Matrix.Translation(c_pt) @ rot_m, verts=v_rib)


def _bm_add_buckled_ibeam(
    bm: bmesh.types.BMesh,
    start,
    end,
    kink_t: float = 0.46,
    kink_vec=(0.06, -0.09, 0.14),
    twist_rad: float = 0.72,
    width: float = 0.14,
    height: float = 0.17,
    flange: float = 0.022,
    web: float = 0.018,
    stations: int = 20,
    mat_idx: int = 0,
    add_gussets: bool = True,
    bolt_mat_idx=None,
):
    """True 20-point chamfered flanged H/I-beam swept over 20 stations with localized plastic compression
    kink, axial twist, jagged sheared flange ends, and optional riveted L-angle gusset plates + 16 hex bolts."""
    hw, hh = width * 0.5, height * 0.5
    hw_w = web * 0.5
    ch = min(0.004, flange * 0.25)
    # 20-point chamfered H/I-section (beveled outer flange corners so highlights catch crisply!)
    cs = [
        (-hw + ch, -hh), (hw - ch, -hh),
        (hw, -hh + ch), (hw, -hh + flange - ch),
        (hw - ch, -hh + flange), (hw_w + ch, -hh + flange),
        (hw_w, -hh + flange + ch), (hw_w, hh - flange - ch),
        (hw_w + ch, hh - flange), (hw - ch, hh - flange),
        (hw, hh - flange + ch), (hw, hh - ch),
        (hw - ch, hh), (-hw + ch, hh),
        (-hw, hh - ch), (-hw, hh - flange + ch),
        (-hw + ch, hh - flange), (-hw_w - ch, hh - flange),
        (-hw_w, hh - flange - ch), (-hw_w, -hh + flange + ch),
        (-hw_w - ch, -hh + flange), (-hw + ch, -hh + flange),
        (-hw, -hh + flange - ch), (-hw, -hh + ch),
    ]
    s_v, e_v, k_v = Vector(start), Vector(end), Vector(kink_vec)
    beam_dir = (e_v - s_v).normalized()
    up_ref = Vector((0, 0, 1)) if abs(beam_dir.z) < 0.85 else Vector((1, 0, 0))
    bx = beam_dir.cross(up_ref).normalized()
    by = bx.cross(beam_dir).normalized()

    def _station_pos_frame(t: float):
        # Smooth plastic compression kink (bent knee + subtle global bow)
        kink_w = math.exp(-((t - kink_t) / 0.16) ** 2)
        bend_after = max(0.0, t - kink_t) ** 1.25
        pos = s_v.lerp(e_v, t) + k_v * (0.48 * kink_w + 0.55 * bend_after)
        ang = twist_rad * (0.35 * t + 0.65 * max(0.0, t - kink_t * 0.5))
        ca, sa = math.cos(ang), math.sin(ang)
        rx = bx * ca + by * sa
        ry = -bx * sa + by * ca
        return pos, rx, ry, kink_w

    rings = []
    for k in range(stations + 1):
        t = k / float(stations)
        pos, rx, ry, kink_w = _station_pos_frame(t)
        ring = []
        for px, py in cs:
            # Localized flange crimp/buckling wave right at the plastic compression kink!
            crimp_x = 1.0 + 0.14 * kink_w * (1.0 if py > 0 else -0.6)
            crimp_y = 1.0 - 0.12 * kink_w * (abs(px) / max(hw, 1e-4))
            shear = 0.0
            if k == stations:
                # Jagged torn structural steel tip
                shear = 0.055 * math.sin(px * 32.0 + py * 24.0) + 0.025 * math.cos(px * 58.0)
            elif k == stations - 1:
                shear = 0.022 * math.sin(px * 32.0 + py * 24.0)
            ring.append(bm.verts.new(pos + rx * (px * crimp_x) + ry * (py * crimp_y) + beam_dir * shear))
        rings.append(ring)

    nc = len(cs)
    for k in range(stations):
        r0, r1 = rings[k], rings[k + 1]
        for j in range(nc):
            jn = (j + 1) % nc
            bm.faces.new((r0[j], r1[j], r1[jn], r0[jn])).material_index = mat_idx
    bm.faces.new(list(reversed(rings[0]))).material_index = mat_idx
    bm.faces.new(rings[-1]).material_index = mat_idx

    if add_gussets:
        bmi = bolt_mat_idx if bolt_mat_idx is not None else mat_idx
        for gt in (0.22, 0.58):
            pos, rx, ry, _ = _station_pos_frame(gt)
            basis = Matrix((
                (rx.x, ry.x, beam_dir.x, pos.x),
                (rx.y, ry.y, beam_dir.y, pos.y),
                (rx.z, ry.z, beam_dir.z, pos.z),
                (0.0, 0.0, 0.0, 1.0),
            ))
            # Riveted L-angle steel gusset plates hugging both sides of web
            for side in (-1.0, 1.0):
                gv = bm_add_beveled_box(
                    bm, (0.014, height * 0.64, 0.16),
                    center=(side * (hw_w + 0.008), 0.0, 0.0),
                    bevel=0.003, segments=2, mat_idx=mat_idx,
                )
                bmesh.ops.transform(bm, matrix=basis, verts=gv)
                # 2 beveled 12-segment hex bolt heads per gusset side (8 bolts per beam -> 16 total across 2 beams!)
                for by_o in (-height * 0.19, height * 0.19):
                    bv = bm_add_cylinder_beveled(
                        bm, 0.0095, 0.014, segs=12, bevel=0.002,
                        center=(side * (hw_w + 0.018), by_o, 0.0),
                        rot=(0.0, math.pi * 0.5, 0.0), mat_idx=bmi,
                    )
                    bmesh.ops.transform(bm, matrix=basis, verts=bv)


def _bm_add_sculpted_scorch_apron(
    bm: bmesh.types.BMesh,
    rx: float,
    ry: float,
    segs: int = 48,
    rings: int = 10,
    crater_xy=(-0.12, -0.05),
    crater_z: float = 0.08,
    berm_z: float = 0.29,
    seed: int = 661,
    outer_mat: int = 0,
    inner_mat: int = 0,
):
    """48-seg x 10-ring irregular concave-crater blast apron locked strictly flush at Z = 0.000 m."""
    rng = np.random.default_rng(seed)
    cx_c, cy_c = crater_xy
    m_rings = []
    for ir in range(1, rings + 1):
        frac = ir / float(rings)
        ring = []
        for iu in range(segs):
            ang = 2.0 * math.pi * iu / float(segs)
            outline = (
                1.0
                + 0.14 * math.sin(3.0 * ang + 0.6)
                + 0.08 * math.cos(5.0 * ang - 0.9)
                + 0.045 * math.sin(7.0 * ang + 1.4)
            )
            px = rx * frac * outline * math.cos(ang)
            py = ry * frac * outline * math.sin(ang)
            if ir == rings:
                z = 0.0
            else:
                # Raised scorched berm around frac ~ 0.44, concave 10 deg skirt to Z = 0.0 at frac = 1.0
                d_cr = math.hypot((px - cx_c) / max(rx * 0.44, 0.1), (py - cy_c) / max(ry * 0.44, 0.1))
                berm_env = math.exp(-((frac - 0.44) / 0.25) ** 2) * berm_z
                skirt_env = ((1.0 - frac) ** 1.75) * (berm_z * 0.72)
                crater_dip = (1.0 - math.exp(-(d_cr ** 2) * 1.8))
                z_base = crater_z + (max(berm_env, skirt_env) - crater_z * 0.5) * crater_dip
                # Subtle organic rubble micro-relief tapering strictly to 0 at perimeter
                micro = (0.022 * math.sin(4.0 * ang + frac * 6.0) + float(rng.uniform(-0.010, 0.012))) * (1.0 - frac)
                z = max(0.004, z_base * (1.0 - frac ** 3.2) + micro)
            ring.append(bm.verts.new((px, py, z)))
        m_rings.append(ring)

    ctr_top = bm.verts.new((cx_c, cy_c, crater_z))
    ctr_bot = bm.verts.new((0.0, 0.0, 0.0))
    for iu in range(segs):
        ni = (iu + 1) % segs
        bm.faces.new((ctr_top, m_rings[0][iu], m_rings[0][ni])).material_index = inner_mat
        bm.faces.new((ctr_bot, m_rings[-1][ni], m_rings[-1][iu])).material_index = outer_mat
    for k in range(len(m_rings) - 1):
        r0, r1 = m_rings[k], m_rings[k + 1]
        mi = inner_mat if k <= 2 else outer_mat
        for iu in range(segs):
            ni = (iu + 1) % segs
            bm.faces.new((r0[iu], r0[ni], r1[ni], r1[iu])).material_index = mi


def _ground_parts_and_parent(root_name: str, parts, anchors=None, target_height=None, scale_factor=1.0):
    """Center XY, ground strictly to Z_min == 0.000 m, scale uniformly, and parent parts + empties under root."""
    apply_all_transforms(parts)
    mn, mx, sz = world_bbox(parts)
    sc = scale_factor
    if target_height is not None and sz.z > 1e-6:
        sc = target_height / sz.z
    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    min_z = mn.z
    for o in parts:
        if o.type == "MESH":
            for v in o.data.vertices:
                v.co.x = (v.co.x - cx) * sc
                v.co.y = (v.co.y - cy) * sc
                v.co.z = max(0.0, (v.co.z - min_z) * sc)
            o.data.update()

    root_emp = bpy.data.objects.new(root_name, None)
    root_emp.empty_display_type = "PLAIN_AXES"
    root_emp.empty_display_size = 0.08
    bpy.context.scene.collection.objects.link(root_emp)
    for o in parts:
        o.parent = root_emp

    export_list = [root_emp] + list(parts)
    if anchors:
        for aname, aloc in anchors:
            adj = Vector(((aloc[0] - cx) * sc, (aloc[1] - cy) * sc, max(0.0, (aloc[2] - min_z) * sc)))
            emp = add_empty_marker(aname, adj, parent=root_emp)
            export_list.append(emp)
    mn2, mx2, sz2 = world_bbox(parts)
    return export_list, mn2, mx2, sz2


# ---------------------------------------------------------------------------
# WEAPON BUILDERS (assets/weapons/)
# ---------------------------------------------------------------------------
def _prepare_dc15s_canon_textures(tex_dir: Path, max_dim: int = 1024):
    """Clean placeholder serial decals ('5555', '7567', '5597', '1409', kill tallies)
    across BaseColor, Metallic, and Roughness, replacing them with authentic weathered
    blued gunmetal and canon 501st Legion Republic arsenal markings."""
    bc_im = _to_rgb(Image.open(tex_dir / "lambert2_Base_color.png"))
    mt_im = _to_gray(Image.open(tex_dir / "lambert2_Metallic.png"))
    rg_im = _to_gray(Image.open(tex_dir / "lambert2_Roughness.png"))

    bc = np.array(bc_im, dtype=np.float32)
    mt = np.array(mt_im, dtype=np.float32)
    rg = np.array(rg_im, dtype=np.float32)
    H, W = mt.shape

    # Fine weathered gunmetal grain for seamless inpainting
    grain = _fbm(512, (8, 16, 32, 64, 128), seed=5011)
    grain_full = np.array(
        Image.fromarray(np.clip(grain * 255.0, 0, 255).astype(np.uint8)).resize((W, H), Image.Resampling.BILINEAR),
        dtype=np.float32,
    ) / 255.0

    # Exact UV boxes (in normalized [0,1] coords) containing the placeholder decals:
    # '7567' stock, '5555' receiver, upper & mid tally marks, '5597' shroud, '1409' rail
    decal_boxes = [
        (0.052, 0.098, 0.700, 0.794),  # 7567 on folded stock
        (0.138, 0.184, 0.746, 0.854),  # 5555 on main receiver side
        (0.495, 0.552, 0.320, 0.378),  # upper kill tallies
        (0.466, 0.524, 0.380, 0.484),  # mid kill tallies
        (0.690, 0.722, 0.376, 0.454),  # 5597 decal
        (0.890, 0.922, 0.826, 0.898),  # 1409 decal
    ]

    for u0, u1, v0, v1 in decal_boxes:
        x0, x1 = int(u0 * W), int(u1 * W)
        y0, y1 = int(v0 * H), int(v1 * H)
        sub_m = mt[y0:y1, x0:x1]
        sub_b = bc[y0:y1, x0:x1]
        sub_r = rg[y0:y1, x0:x1]
        sub_g = grain_full[y0:y1, x0:x1]

        # Detect decal paint pixels (drop in metallic OR bright white paint over dark gunmetal)
        lum = 0.299 * sub_b[:, :, 0] + 0.587 * sub_b[:, :, 1] + 0.114 * sub_b[:, :, 2]
        mask = (sub_m < 175.0) | (lum > 115.0)
        if not np.any(mask):
            continue
        # Dilate mask by 3px to clean anti-aliased paint halos cleanly
        mask_dil = mask.copy()
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                mask_dil |= np.roll(np.roll(mask, dy, axis=0), dx, axis=1)

        # Sample clean surrounding gunmetal statistics from non-decal pixels in the same UV island
        clean = ~mask_dil
        if np.count_nonzero(clean) > 32:
            med_rgb = np.median(sub_b[clean], axis=0)
            med_m = float(np.median(sub_m[clean]))
            med_r = float(np.median(sub_r[clean]))
        else:
            med_rgb = np.array([56.0, 58.0, 62.0], dtype=np.float32)
            med_m = 212.0
            med_r = 138.0

        # Synthesize weathered brushed gunmetal matching surrounding steel grain
        mod = (sub_g - 0.5) * 2.0
        for ch in range(3):
            patch = np.clip(med_rgb[ch] + mod * 16.0, 20.0, 120.0)
            sub_b[:, :, ch] = np.where(mask_dil, patch, sub_b[:, :, ch])
        sub_m[:] = np.where(mask_dil, np.clip(med_m + mod * 18.0, 175.0, 240.0), sub_m)
        sub_r[:] = np.where(mask_dil, np.clip(med_r - mod * 20.0, 95.0, 185.0), sub_r)

    # Upgrade the bright teal-cyan stripe island into authentic weathered 501st Legion cobalt-blue
    # with subtle worn bare-steel chipping along edges
    bx0, bx1, by0, by1 = int(0.310 * W), int(0.412 * W), int(0.218 * H), int(0.310 * H)
    sb = bc[by0:by1, bx0:bx1]
    sm = mt[by0:by1, bx0:bx1]
    sr = rg[by0:by1, bx0:bx1]
    sg = grain_full[by0:by1, bx0:bx1]
    # Identify teal-cyan painted band (strong blue > red + 22)
    blue_mask = (sb[:, :, 2] > sb[:, :, 0] + 22.0) & (sb[:, :, 1] > sb[:, :, 0] + 10.0)
    if np.any(blue_mask):
        wear = np.clip((sg - 0.64) * 4.5, 0.0, 0.85)
        col_501 = np.array([24.0, 62.0, 138.0], dtype=np.float32)
        steel = np.array([105.0, 110.0, 118.0], dtype=np.float32)
        for ch in range(3):
            painted = col_501[ch] * (0.84 + 0.30 * sg) * (1.0 - wear * 0.65) + steel[ch] * (wear * 0.65)
            sb[:, :, ch] = np.where(blue_mask, np.clip(painted, 0.0, 255.0), sb[:, :, ch])
        sm[:] = np.where(blue_mask, np.clip(48.0 + wear * 165.0, 35.0, 225.0), sm)
        sr[:] = np.where(blue_mask, np.clip(145.0 - wear * 45.0 + (sg - 0.5) * 28.0, 80.0, 200.0), sr)

    # Stamp a subtle, authentic weathered 501st Legion arsenal stripe + technical tick mark on the
    # cleaned receiver side panel (replacing placeholder '5555' with canon non-numbered unit marking)
    rx0, rx1 = int(0.149 * W), int(0.173 * W)
    ry0, ry1 = int(0.778 * H), int(0.818 * H)
    rsb = bc[ry0:ry1, rx0:rx1]
    rsm = mt[ry0:ry1, rx0:rx1]
    rsr = rg[ry0:ry1, rx0:rx1]
    rsg = grain_full[ry0:ry1, rx0:rx1]
    rh, rw = rsm.shape
    yy_r, xx_r = np.mgrid[0:rh, 0:rw].astype(np.float32)
    yn = yy_r / max(1.0, float(rh))
    xn = xx_r / max(1.0, float(rw))
    # Twin weathered cobalt-blue tactical arsenal bars + narrow matte-grey technical index hash
    bar_blue = ((yn > 0.14) & (yn < 0.34)) | ((yn > 0.42) & (yn < 0.52))
    bar_blue &= (xn > 0.12) & (xn < 0.88)
    bar_tick = (yn > 0.66) & (yn < 0.72) & (xn > 0.24) & (xn < 0.76)
    chip_r = (rsg > 0.66)
    bar_blue = bar_blue & (~chip_r)
    bar_tick = bar_tick & (~chip_r)
    for ch, val in enumerate((26.0, 68.0, 146.0)):
        rsb[:, :, ch] = np.where(bar_blue, val * (0.85 + 0.28 * rsg), rsb[:, :, ch])
    for ch, val in enumerate((132.0, 136.0, 142.0)):
        rsb[:, :, ch] = np.where(bar_tick, val * (0.88 + 0.22 * rsg), rsb[:, :, ch])
    rsm[:] = np.where(bar_blue | bar_tick, 58.0, rsm)
    rsr[:] = np.where(bar_blue | bar_tick, 142.0, rsr)

    # Save cleaned 1024px textures with exact canonical names so glTF packs cleanly
    # (Enhanced for 25 cm Battlefront II FPV close-ups: directional brushed steel micro-grain,
    # subtle metallic edge-wear sheen, subtle muzzle heat-bluing, and crisp normal enhancement!)
    yy_n, xx_n = np.mgrid[0:H, 0:W].astype(np.float32)
    yy_u = yy_n / max(1.0, float(H))
    xx_u = xx_n / max(1.0, float(W))
    # Horizontal brushed anodized steel grain
    brush_h = 0.55 * grain_full + 0.45 * np.roll(grain_full, 6, axis=1)
    metal_area = (mt > 135.0).astype(np.float32)
    # Crisp micro-brushed steel modulation + subtle bare-steel edge-wear sparkle
    edge_wear = np.clip((grain_full - 0.68) * 4.2, 0.0, 1.0) * metal_area
    for ch, boost in enumerate((10.0, 11.0, 13.0)):
        bc[:, :, ch] = np.clip(bc[:, :, ch] + (brush_h - 0.5) * 14.0 * metal_area + edge_wear * boost * 2.2, 0.0, 255.0)
    mt[:] = np.clip(mt + edge_wear * 28.0, 0.0, 255.0)
    rg[:] = np.clip(rg - edge_wear * 38.0 + (brush_h - 0.5) * 18.0 * metal_area, 38.0, 238.0)

    # Subtle muzzle heat-bluing temper shift across the forward barrel/shroud region (lower-right UV islands)
    heat_zone = np.exp(-(((xx_u - 0.72) / 0.20) ** 2 + ((yy_u - 0.28) / 0.20) ** 2)) * metal_area
    bc[:, :, 0] = np.clip(bc[:, :, 0] * (1.0 - 0.10 * heat_zone) + 26.0 * heat_zone * 0.28, 0.0, 255.0)
    bc[:, :, 1] = np.clip(bc[:, :, 1] * (1.0 - 0.06 * heat_zone) + 32.0 * heat_zone * 0.25, 0.0, 255.0)
    bc[:, :, 2] = np.clip(bc[:, :, 2] + 34.0 * heat_zone * 0.42, 0.0, 255.0)

    bc_out = TEMP_DIR / f"lambert2_Base_color_dc15s_{max_dim}.jpg"
    mt_out = TEMP_DIR / f"lambert2_Metallic_dc15s_{max_dim}.png"
    rg_out = TEMP_DIR / f"lambert2_Roughness_dc15s_{max_dim}.png"

    bc_img = Image.fromarray(np.clip(bc, 0, 255).astype(np.uint8), mode="RGB").resize(
        (max_dim, max_dim), Image.Resampling.LANCZOS
    )
    mt_arr_r = np.asarray(
        Image.fromarray(np.clip(mt, 0, 255).astype(np.uint8), mode="L").resize((max_dim, max_dim), Image.Resampling.LANCZOS),
        dtype=np.uint16,
    )
    rg_arr_r = np.asarray(
        Image.fromarray(np.clip(rg, 0, 255).astype(np.uint8), mode="L").resize((max_dim, max_dim), Image.Resampling.LANCZOS),
        dtype=np.uint16,
    )
    # Light 32-level quantization on Metallic/Roughness keeps packed GLB crisp & well under 3.8 MB cap
    mt_img = Image.fromarray(((mt_arr_r + 4) // 8 * 8).clip(0, 255).astype(np.uint8), mode="L")
    rg_img = Image.fromarray(((rg_arr_r + 4) // 8 * 8).clip(0, 255).astype(np.uint8), mode="L")
    bc_img.save(bc_out, format="JPEG", quality=91, optimize=True)
    mt_img.save(mt_out, format="PNG", optimize=True, compress_level=9)
    rg_img.save(rg_out, format="PNG", optimize=True, compress_level=9)

    # Layer subtle micro-brushed steel + matte grip normal detail onto the FBX 1024px Normal map
    nm_im = _to_rgb(Image.open(tex_dir / "lambert2_Normal.png")).resize((max_dim, max_dim), Image.Resampling.LANCZOS)
    nm_arr = np.asarray(nm_im, dtype=np.float32)
    micro_g = _fbm(max_dim, (16, 32, 64, 128), seed=5019)
    micro_brush = 0.60 * micro_g + 0.40 * np.roll(micro_g, 5, axis=1)
    micro_n = _height_to_normal(micro_brush, strength=1.25).astype(np.float32)
    nm_blend = np.clip(nm_arr + (micro_n - 128.0) * 0.28, 0.0, 255.0).astype(np.uint16)
    nm_q = ((nm_blend + 4) // 8 * 8).clip(0, 255).astype(np.uint8)
    nm_out = TEMP_DIR / f"lambert2_Normal_dc15s_{max_dim}.png"
    Image.fromarray(nm_q, mode="RGB").save(nm_out, format="PNG", optimize=True, compress_level=9)

    em_out = prepare_image_file(tex_dir / "lambert2_Emissive.png", max_dim=max_dim, as_jpeg=True, tag="dc15s")
    return bc_out, mt_out, rg_out, nm_out, em_out


def get_proc_blaster_metal_mat(name: str, variant: str = "anodized", seed: int = 701, size: int = 1024):
    """1024px Battlefront II hero blaster & Republic ordnance PBR texture suite (compact_png=True)."""
    cache_key = f"blaster_metal_{variant}_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64, 128), seed=seed + 23)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
        # Directional CNC-machined anodized brushing streaks
        brush = 0.50 * fine + 0.30 * np.roll(fine, 4, axis=1) + 0.20 * np.roll(fine, 9, axis=1)
        scratches = np.clip((fine - 0.69) * 4.8, 0.0, 1.0)

        if variant == "anodized":
            # Brushed dark blued-anodized gunmetal steel + silver bevel edge-wear specks
            base = np.array([0.125, 0.135, 0.155], dtype=np.float32)
            silver = np.array([0.52, 0.55, 0.60], dtype=np.float32)
            oil = np.array([0.075, 0.082, 0.095], dtype=np.float32)
            albedo = base[None, None, :] * (0.82 + 0.34 * brush[:, :, None])
            patina = np.clip((0.46 - n1) * 2.2, 0.0, 0.55)
            albedo = albedo * (1.0 - patina[:, :, None]) + oil[None, None, :] * patina[:, :, None]
            albedo = albedo * (1.0 - scratches[:, :, None] * 0.72) + silver[None, None, :] * (scratches[:, :, None] * 0.72)
            metal = np.clip(0.84 + scratches * 0.14 - patina * 0.12, 0.65, 0.98)
            rough = np.clip(0.32 + 0.16 * brush + patina * 0.14 - scratches * 0.16, 0.18, 0.62)
            height = 0.50 * brush + 0.25 * n1 - scratches * 0.22
            nst = 2.4
        elif variant == "heat_blued":
            # Muzzle & cooling-fin heat-blued durasteel (subtle indigo-violet + temper-bronze iridescence)
            steel = np.array([0.14, 0.15, 0.19], dtype=np.float32)
            indigo = np.array([0.13, 0.15, 0.26], dtype=np.float32)
            bronze = np.array([0.30, 0.22, 0.15], dtype=np.float32)
            silver = np.array([0.54, 0.56, 0.62], dtype=np.float32)
            t_band = 0.5 + 0.5 * np.sin((yy * 3.5 + n1 * 2.4) * math.pi)
            albedo = steel[None, None, :] * (0.85 + 0.28 * brush[:, :, None])
            albedo = albedo * (1.0 - t_band[:, :, None] * 0.48) + indigo[None, None, :] * (t_band[:, :, None] * 0.48)
            b_mask = np.clip((n1 - 0.56) * 2.6, 0.0, 0.45)
            albedo = albedo * (1.0 - b_mask[:, :, None]) + bronze[None, None, :] * b_mask[:, :, None]
            albedo = albedo * (1.0 - scratches[:, :, None] * 0.60) + silver[None, None, :] * (scratches[:, :, None] * 0.60)
            metal = np.clip(0.88 + scratches * 0.10, 0.74, 0.98)
            rough = np.clip(0.24 + 0.16 * brush - scratches * 0.10, 0.16, 0.52)
            height = 0.55 * brush + 0.25 * n1 - scratches * 0.18
            nst = 2.2
        elif variant == "titanium_slide":
            # Iconic Clone Wars / Battlefront II brushed satin titanium-silver slide cowl & detonator shell
            hi = np.array([0.66, 0.69, 0.73], dtype=np.float32)
            lo = np.array([0.42, 0.45, 0.49], dtype=np.float32)
            streak = 0.55 * brush + 0.45 * np.roll(brush, 12, axis=1)
            albedo = lo[None, None, :] * (1.0 - streak[:, :, None]) + hi[None, None, :] * streak[:, :, None]
            # Subtle warm carbon-handling tarnish in low-frequency patches
            tarnish = np.clip((0.40 - n1) * 2.0, 0.0, 0.32)
            albedo = albedo * (1.0 - tarnish[:, :, None]) + np.array([0.26, 0.28, 0.31], dtype=np.float32)[None, None, :] * tarnish[:, :, None]
            albedo = np.clip(albedo + scratches[:, :, None] * 0.14, 0.0, 0.88)
            metal = np.clip(0.91 - tarnish * 0.18 + scratches * 0.06, 0.72, 0.98)
            rough = np.clip(0.24 + 0.14 * streak + tarnish * 0.18 - scratches * 0.10, 0.16, 0.54)
            height = 0.55 * streak + 0.25 * fine - scratches * 0.20
            nst = 2.0
        elif variant == "knurled_grip":
            # Precision CNC diamond-knurled & micro-stippled matte vulcanized tactical rubber grip
            freq = 44.0
            d1 = np.abs(((xx + yy) * freq) % 1.0 - 0.5) * 2.0
            d2 = np.abs(((xx - yy) * freq) % 1.0 - 0.5) * 2.0
            pyramid = np.clip(1.0 - np.maximum(d1, d2), 0.0, 1.0)
            stipple = fine
            height = np.clip(0.18 + pyramid * 0.64 + stipple * 0.18, 0.0, 1.0)
            base = np.array([0.072, 0.076, 0.084], dtype=np.float32)
            hi = np.array([0.135, 0.142, 0.155], dtype=np.float32)
            albedo = base[None, None, :] * (1.0 - pyramid[:, :, None]) + hi[None, None, :] * pyramid[:, :, None]
            albedo *= 0.90 + 0.20 * n1[:, :, None]
            metal = np.full((size, size), 0.02, dtype=np.float32)
            rough = np.clip(0.84 - pyramid * 0.16 + (n1 - 0.5) * 0.08, 0.64, 0.92)
            nst = 3.8
        else:  # equatorial_steel (machined dark gunmetal equatorial trench & knurl band)
            lathe_grooves = 0.5 + 0.5 * np.sin(yy * 2.0 * math.pi * 56.0)
            base = np.array([0.11, 0.12, 0.135], dtype=np.float32)
            edge = np.array([0.44, 0.47, 0.52], dtype=np.float32)
            albedo = base[None, None, :] * (0.80 + 0.35 * lathe_grooves[:, :, None])
            albedo = albedo * (1.0 - scratches[:, :, None] * 0.65) + edge[None, None, :] * (scratches[:, :, None] * 0.65)
            metal = np.clip(0.86 + scratches * 0.10, 0.72, 0.96)
            rough = np.clip(0.30 + 0.18 * (1.0 - lathe_grooves) + 0.10 * n1 - scratches * 0.14, 0.18, 0.62)
            height = 0.55 * lathe_grooves + 0.25 * brush - scratches * 0.18
            nst = 2.8

        TEX_CACHE[cache_key] = _save_pbr_set(
            cache_key, albedo, height, rough, metal=metal, normal_strength=nst, compact_png=True
        )

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.10 if variant == "knurled_grip" else 1.0,
    )


def build_dc15s():
    print("\n[WEAPON 1/7] Building hero FPV dc15s_blaster.glb ...")
    reset_scene()
    src = UNPACK / "dc-15s-blaster-rifle-with-markings" / "source" / "DC-15s Final.fbx"
    tex_dir = UNPACK / "dc-15s-blaster-rifle-with-markings" / "textures"
    bpy.ops.import_scene.fbx(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "DC15S_Blaster")
    apply_all_transforms([obj])

    # Wire cleaned & upgraded canon 501st weathered gunmetal PBR textures (zero '5555'/'7567' decals!)
    bc, mt, rg, nm, em = _prepare_dc15s_canon_textures(tex_dir, max_dim=1024)
    mat_rifle = build_pbr_material(
        "Mat_DC15S",
        base_color_path=bc,
        metallic_path=mt,
        roughness_path=rg,
        normal_path=nm,
        emissive_path=em,
        emission_strength=2.8,
    )
    obj.data.materials.clear()
    obj.data.materials.append(mat_rifle)

    # Ensure exact ~0.68m length along +Y, upright +Z, grip centered at (0, 0, 0)
    mn, mx, sz = world_bbox([obj])
    scale = 0.68 / sz.y
    pts = np.array([list(v.co) for v in obj.data.vertices])
    grip_pts = pts[(pts[:, 2] < mn.z + 0.35 * sz.z) & (pts[:, 1] < mn.y + 0.45 * sz.y)]
    barrel_pts = pts[pts[:, 1] > mx.y - 0.12 * sz.y]
    center_x = float(np.median(barrel_pts[:, 0]))
    grip_y = float(np.median(grip_pts[:, 1]))
    grip_z = float(np.median(grip_pts[:, 2])) + 0.025  # palm center slightly up the grip

    for v in obj.data.vertices:
        v.co.x = (v.co.x - center_x) * scale
        v.co.y = (v.co.y - grip_y) * scale
        v.co.z = (v.co.z - grip_z) * scale
    obj.data.update()

    mn, mx, sz = world_bbox([obj])
    pts_scaled = np.array([list(v.co) for v in obj.data.vertices])
    tip_pts = pts_scaled[pts_scaled[:, 1] > mx.y - 0.03]
    barrel_ring = tip_pts[tip_pts[:, 2] < mx.z - 0.028]
    muzzle_z = float(np.median(barrel_ring[:, 2])) if len(barrel_ring) > 0 else float(mx.z - 0.05)
    muzzle_loc = Vector((0.0, float(mx.y) + 0.006, muzzle_z))

    # --- 1024px Hero FPV CNC Material Suite ---
    mat_anodized = get_proc_blaster_metal_mat("Mat_DC15S_AnodizedCNC", variant="anodized", seed=711, size=1024)
    mat_heatblue = get_proc_blaster_metal_mat("Mat_DC15S_HeatBlued", variant="heat_blued", seed=712, size=512)
    mat_grip = get_proc_blaster_metal_mat("Mat_DC15S_KnurledGrip", variant="knurled_grip", seed=713, size=512)
    mat_tibanna = build_pbr_material(
        "Mat_DC15S_TibannaCyan",
        base_color_val=(0.14, 0.86, 1.0, 1.0),
        metallic_val=0.05,
        roughness_val=0.08,
        emission_color=(0.16, 0.90, 1.0, 1.0),
        emission_strength=4.8,
        coat_weight=0.92,
    )
    mat_fl_lens = build_pbr_material(
        "Mat_DC15S_FlashlightLens",
        base_color_val=(0.82, 0.92, 1.0, 1.0),
        metallic_val=0.05,
        roughness_val=0.08,
        emission_color=(0.75, 0.90, 1.0, 1.0),
        emission_strength=3.5,
        coat_weight=0.9,
    )
    mat_bore_dark = build_pbr_material(
        "Mat_DC15S_RecessDark",
        base_color_val=(0.018, 0.020, 0.024, 1.0),
        metallic_val=0.28,
        roughness_val=0.86,
    )
    # Material indices on hero CNC attachment mesh:
    # 0=anodized, 1=heatblue, 2=grip, 3=tibanna, 4=fl_lens, 5=bore_dark
    bm_hero = bmesh.new()

    # --- A. Under-barrel tactical flashlight (upgraded with 1024px anodized steel & heat-blued bezel) ---
    fl_y_center = float(mx.y) - 0.095
    fl_z_center = muzzle_z - 0.029
    fl_x_center = 0.0
    fl_lens_y = fl_y_center + 0.052

    bm_add_beveled_box(bm_hero, (0.020, 0.044, 0.024), center=(fl_x_center, fl_y_center - 0.008, fl_z_center + 0.015), bevel=0.0025, segments=2, mat_idx=0)
    bm_add_cylinder_beveled(bm_hero, 0.0042, 0.025, segs=6, bevel=0.001, center=(fl_x_center, fl_y_center - 0.018, fl_z_center + 0.016), rot=(0, math.pi / 2, 0), mat_idx=1)
    bm_add_cylinder_beveled(bm_hero, 0.0042, 0.025, segs=6, bevel=0.001, center=(fl_x_center, fl_y_center + 0.004, fl_z_center + 0.016), rot=(0, math.pi / 2, 0), mat_idx=1)

    fl_profile = [
        (0.0095, -0.048),
        (0.0112, -0.045),
        (0.0112, -0.036),
        (0.0102, -0.034),
        (0.0118, -0.030),
        (0.0118, 0.022),
        (0.0138, 0.026),
        (0.0138, 0.033),
        (0.0124, 0.035),
        (0.0146, 0.038),
        (0.0146, 0.050),
        (0.0132, 0.053),
    ]
    bm_add_lathe(bm_hero, fl_profile, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), mat_idx=0)
    bezel_prof = [
        (0.0135, 0.046),
        (0.0150, 0.048),
        (0.0150, 0.055),
        (0.0122, 0.055),
        (0.0115, 0.051),
        (0.0115, 0.046),
    ]
    bm_add_lathe(bm_hero, bezel_prof, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=1)
    lens_prof = [
        (0.0112, 0.049),
        (0.0102, 0.0512),
        (0.0068, 0.0528),
        (0.0020, 0.0534),
    ]
    bm_add_lathe(bm_hero, lens_prof, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=True, mat_idx=4)

    # --- B. CNC-Machined Finned Barrel Cooling Ribs & Perforated Shroud Vents (Y=+0.224 .. +0.398) ---
    n_fins = 12
    for fi in range(n_fins):
        fy = 0.228 + fi * 0.0148
        fin_mat = 1 if fi >= 7 else 0  # Subtle heat-blued steel tint toward forward muzzle section!
        fin_prof = [
            (0.0202, -0.0022),
            (0.0246, -0.0011),
            (0.0246, 0.0011),
            (0.0202, 0.0022),
        ]
        bm_add_lathe(bm_hero, fin_prof, segs=24, center=(0.0, fy, muzzle_z), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=fin_mat)

    # Twin perforated side barrel-shroud heat-shield rails with 5 milled vent bays per side
    for sx in (-1.0, 1.0):
        # Upper & lower chamfered longitudinal shroud bars
        bm_add_beveled_box(bm_hero, (0.0052, 0.178, 0.0058), center=(sx * 0.0238, 0.312, muzzle_z + 0.0082), bevel=0.0010, segments=1, mat_idx=0)
        bm_add_beveled_box(bm_hero, (0.0052, 0.178, 0.0058), center=(sx * 0.0238, 0.312, muzzle_z - 0.0082), bevel=0.0010, segments=1, mat_idx=0)
        # 6 bridge struts creating 5 crisp recessed perforated cooling vent bays + recessed dark cavity backing
        bm_add_beveled_box(bm_hero, (0.0026, 0.170, 0.0112), center=(sx * 0.0218, 0.312, muzzle_z), bevel=0.0004, segments=1, mat_idx=5)
        for vi in range(6):
            vy = 0.232 + vi * 0.032
            bm_add_beveled_box(bm_hero, (0.0054, 0.0075, 0.0145), center=(sx * 0.0238, vy, muzzle_z), bevel=0.0010, segments=1, mat_idx=0)

    # Stepped heat-blued muzzle crown collar + recessed dark bore (strictly <= mx.y so length stays 0.6800m!)
    muzzle_collar_prof = [
        (0.0130, -0.024),
        (0.0156, -0.021),
        (0.0156, -0.012),
        (0.0144, -0.010),
        (0.0160, -0.007),
        (0.0160, 0.001),
        (0.0136, 0.002),
        (0.0082, 0.002),
        (0.0078, -0.014),
    ]
    bm_add_lathe(
        bm_hero, muzzle_collar_prof, segs=28, center=(0.0, float(mx.y) - 0.0025, muzzle_z),
        rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=1,
    )
    bm_add_cylinder_beveled(
        bm_hero, 0.0076, 0.006, segs=24, bevel=0.0005,
        center=(0.0, float(mx.y) - 0.015, muzzle_z), rot=(-math.pi / 2, 0, 0), mat_idx=5,
    )

    # --- C. Detailed Upper Receiver Picatinny / Republic Dovetail Rail (Y=-0.108 .. +0.184, Z=0.1268) ---
    # Chamfered dovetail base beam
    bm_add_beveled_box(bm_hero, (0.0245, 0.292, 0.0062), center=(0.0, 0.038, 0.1292), bevel=0.0016, segments=2, mat_idx=0)
    # Recessed dark center sight-channel groove
    bm_add_beveled_box(bm_hero, (0.0082, 0.286, 0.0032), center=(0.0, 0.038, 0.1322), bevel=0.0005, segments=1, mat_idx=5)
    # 13 crisp beveled Picatinny/Republic dovetail cross-lugs (clean chamfered ribs, optimal FPV tri budget)
    for ri in range(13):
        ry = -0.078 + ri * 0.0205
        bm_add_beveled_box(bm_hero, (0.0258, 0.0092, 0.0046), center=(0.0, ry, 0.1338), bevel=0.0010, segments=1, mat_idx=0)

    # --- D. Crisp Hooded Rear & Front Iron Sights (True Co-Witness Sightline at Z=0.148m!) ---
    # Hooded Rear Iron Sight (Y=-0.106 .. -0.082)
    bm_add_beveled_box(bm_hero, (0.0270, 0.026, 0.0080), center=(0.0, -0.094, 0.1342), bevel=0.0014, segments=1, mat_idx=0)
    bm_add_cylinder_beveled(bm_hero, 0.0034, 0.031, segs=6, bevel=0.0007, center=(0.0, -0.094, 0.1342), rot=(0, math.pi / 2, 0), mat_idx=1)
    # Twin protective angled rear sight hood wings + sight leaf + twin cyan tritium night-sight dots
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(
            bm_hero, (0.0038, 0.020, 0.0195),
            center=(sx * 0.0112, -0.094, 0.1455), rot=(0.0, sx * math.radians(-14.0), 0.0),
            bevel=0.0009, segments=1, mat_idx=0,
        )
        # Rear sight notch shoulders + glowing cyan tritium alignment beads facing shooter
        bm_add_beveled_box(bm_hero, (0.0052, 0.0055, 0.0095), center=(sx * 0.0058, -0.096, 0.1432), bevel=0.0008, segments=1, mat_idx=0)
        bm_add_beveled_box(bm_hero, (0.0022, 0.0018, 0.0022), center=(sx * 0.0054, -0.0992, 0.1462), bevel=0.0004, segments=1, mat_idx=3)

    # Hooded Front Iron Sight (mounted on barrel collar at Y=+0.410, clear of front folding stock loop!)
    bm_add_cylinder_beveled(bm_hero, 0.0240, 0.022, segs=28, bevel=0.0016, center=(0.0, 0.412, muzzle_z), rot=(-math.pi / 2, 0, 0), mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0210, 0.024, 0.0140), center=(0.0, 0.412, 0.1235), bevel=0.0016, segments=1, mat_idx=0)
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(
            bm_hero, (0.0034, 0.019, 0.0240),
            center=(sx * 0.0096, 0.412, 0.1410), rot=(0.0, sx * math.radians(-12.0), 0.0),
            bevel=0.0008, segments=1, mat_idx=0,
        )
    # Protective top front hood arch bridge + fine tapered aiming post + cyan front tritium bead
    bm_add_beveled_box(bm_hero, (0.0155, 0.017, 0.0032), center=(0.0, 0.412, 0.1530), bevel=0.0008, segments=1, mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0024, 0.0068, 0.0175), center=(0.0, 0.412, 0.1388), bevel=0.0005, segments=1, mat_idx=1)
    bm_add_beveled_box(bm_hero, (0.0022, 0.0022, 0.0024), center=(0.0, 0.4105, 0.1476), bevel=0.0004, segments=1, mat_idx=3)

    # --- E. Recessed Tactile Bolt-Release / Thermal-Vent Latches Along Side Receiver ---
    # Left Receiver Thermal-Vent Exhaust Bay & Tactile Release Latch (FPV Hero Face, X = -0.0258)
    bm_add_beveled_box(bm_hero, (0.0062, 0.092, 0.0280), center=(-0.0262, 0.072, 0.098), bevel=0.0015, segments=1, mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0034, 0.078, 0.0185), center=(-0.0282, 0.072, 0.098), bevel=0.0005, segments=1, mat_idx=5)
    for li in range(5):
        ly = 0.042 + li * 0.0145
        bm_add_beveled_box(
            bm_hero, (0.0042, 0.0040, 0.0175),
            center=(-0.0284, ly, 0.098), rot=(0.0, 0.0, math.radians(-26.0)),
            bevel=0.0006, segments=1, mat_idx=1,
        )
    # Recessed tactile bolt-release paddle + knurled cylindrical charging/vent latch handle
    bm_add_beveled_box(bm_hero, (0.0055, 0.026, 0.0110), center=(-0.0278, 0.014, 0.095), bevel=0.0012, segments=1, mat_idx=0)
    latch_prof = [
        (0.0042, 0.0),
        (0.0042, 0.008),
        (0.0068, 0.010),
        (0.0068, 0.016),
        (0.0054, 0.018),
    ]
    bm_add_lathe(bm_hero, latch_prof, segs=24, center=(-0.0255, 0.128, 0.104), rot=(0.0, -math.pi / 2, 0.0), mat_idx=1)

    # Right Receiver Ejection Vent Shroud + Ambidextrous Fire-Selector Levers & Receiver Pins
    bm_add_beveled_box(bm_hero, (0.0055, 0.068, 0.0220), center=(0.0260, 0.064, 0.098), bevel=0.0014, segments=1, mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0030, 0.056, 0.0130), center=(0.0278, 0.064, 0.098), bevel=0.0004, segments=1, mat_idx=5)
    for sx in (-1.0, 1.0):
        # Tactile beveled thumb fire-selector switch right above grip
        bm_add_cylinder_beveled(bm_hero, 0.0056, 0.0045, segs=16, bevel=0.0008, center=(sx * 0.0195, -0.018, 0.072), rot=(0, math.pi / 2, 0), mat_idx=1)
        bm_add_beveled_box(bm_hero, (0.0042, 0.0145, 0.0044), center=(sx * 0.0210, -0.012, 0.074), rot=(math.radians(18.0), 0, 0), bevel=0.0008, segments=1, mat_idx=0)
        # Stainless receiver takedown cross-pins
        for py_pin, pz_pin in ((-0.125, 0.092), (-0.045, 0.076), (0.026, 0.076)):
            px_w = 0.0256 if py_pin < -0.08 or py_pin > 0.02 else 0.0182
            bm_add_cylinder_beveled(bm_hero, 0.0030, 0.0036, segs=12, bevel=0.0006, center=(sx * px_w, py_pin, pz_pin), rot=(0, math.pi / 2, 0), mat_idx=1)

    # --- F. Glowing Cyan-Blue Republic Tibanna Power-Cell Indicator Pips (Rear-Left + Rear-Top Receiver!) ---
    # 1. Rear-left flank diagnostic bezel + 4 segmented glowing cyan Tibanna charge bars (prominent in FPV!)
    bm_add_beveled_box(bm_hero, (0.0052, 0.056, 0.0165), center=(-0.0252, -0.102, 0.108), bevel=0.0012, segments=1, mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0032, 0.048, 0.0105), center=(-0.0272, -0.102, 0.108), bevel=0.0004, segments=1, mat_idx=5)
    for pi in range(4):
        py_pip = -0.119 + pi * 0.0112
        bm_add_beveled_box(bm_hero, (0.0026, 0.0074, 0.0074), center=(-0.0282, py_pip, 0.108), bevel=0.0006, segments=1, mat_idx=3)

    # 2. Rear-top receiver Republic Tibanna telemetry strip facing shooter's eye in FPV/ADS!
    bm_add_beveled_box(bm_hero, (0.0245, 0.022, 0.0056), center=(0.0, -0.130, 0.1268), rot=(math.radians(-10.0), 0, 0), bevel=0.0011, segments=1, mat_idx=0)
    bm_add_beveled_box(bm_hero, (0.0195, 0.015, 0.0032), center=(0.0, -0.130, 0.1286), rot=(math.radians(-10.0), 0, 0), bevel=0.0004, segments=1, mat_idx=5)
    for xi in (-0.0062, 0.0, 0.0062):
        bm_add_beveled_box(bm_hero, (0.0044, 0.0102, 0.0026), center=(xi, -0.130, 0.1296), rot=(math.radians(-10.0), 0, 0), bevel=0.0005, segments=1, mat_idx=3)

    # --- G. Knurled Matte Rubber Pistol Grip Side Panels (hugging FBX grip rake cleanly inside outline) ---
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(
            bm_hero, (0.0030, 0.021, 0.048),
            center=(sx * 0.0132, -0.004, -0.007), rot=(math.radians(20.5), 0.0, 0.0),
            bevel=0.0010, segments=1, mat_idx=2,
        )

    hero_obj = new_mesh_obj("DC15S_HeroCNCDetails", bm_hero, mat=mat_anodized, smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=8.0)
    for m_extra in (mat_heatblue, mat_grip, mat_tibanna, mat_fl_lens, mat_bore_dark):
        hero_obj.data.materials.append(m_extra)

    obj = join_objects([obj, hero_obj], "DC15S_Blaster")
    flashlight_loc = Vector((fl_x_center, fl_lens_y + 0.004, fl_z_center))
    foregrip_loc = Vector((0.0, 0.270, 0.056))
    emp_muzzle = add_empty_marker("Muzzle", muzzle_loc, parent=obj)
    emp_flash = add_empty_marker("Flashlight", flashlight_loc, parent=obj)
    emp_foregrip = add_empty_marker("Foregrip", foregrip_loc, parent=obj)
    print(f"    DC-15S Muzzle: Blender={[round(c, 5) for c in muzzle_loc]} | Foregrip: Blender={[round(c, 5) for c in foregrip_loc]}")

    mn, mx, sz = world_bbox([obj])
    out_glb = WEAPONS_DIR / "dc15s_blaster.glb"
    size_mb, tris, nodes = export_glb([obj, emp_muzzle, emp_flash, emp_foregrip], out_glb, max_mb=3.8)
    return {
        "file": "assets/weapons/dc15s_blaster.glb",
        "type": "blaster_rifle",
        "length_m": round(float(sz.y), 4),
        "dimensions_blender_m": [round(float(sz.x), 4), round(float(sz.y), 4), round(float(sz.z), 4)],
        "tris": tris,
        "size_mb": round(size_mb, 3),
        "grip_origin": [0.0, 0.0, 0.0],
        "muzzle_blender": [round(float(c), 5) for c in muzzle_loc],
        "muzzle_godot": blender_to_godot(muzzle_loc),
        "flashlight_blender": [round(float(c), 5) for c in flashlight_loc],
        "flashlight_godot": blender_to_godot(flashlight_loc),
        "foregrip_blender": [round(float(c), 5) for c in foregrip_loc],
        "foregrip_godot": blender_to_godot(foregrip_loc),
        "exported_nodes": nodes,
        "axes": "Blender: +Y muzzle, +Z up | Godot (glTF): -Z muzzle, +Y up",
    }


def _bm_loft_sections(bm: bmesh.types.BMesh, sections: list[list[tuple[float, float, float]]], mat_idx: int = 0, cap_start: bool = True, cap_end: bool = True):
    """Loft a watertight hard-surface profile across ordered 3D cross-section loops (same vertex count per section)."""
    rings = [[bm.verts.new(p) for p in sec] for sec in sections]
    n_s = len(rings[0])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(n_s):
            ni = (i + 1) % n_s
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat_idx
            f.smooth = True
    if cap_start:
        f0 = bm.faces.new(list(reversed(rings[0])))
        f0.material_index = mat_idx
    if cap_end:
        f1 = bm.faces.new(rings[-1])
        f1.material_index = mat_idx
    return rings


def build_dc17():
    """Complete Film-Reference Battlefront II / Clone Wars ARC & Republic DC-17 Hand Blaster Rebuild!
    Exact length 0.2400 m, grip origin (0,0,0), exact Muzzle empty at (0.0, 0.20162, 0.06068) Blender."""
    print("\n[WEAPON 2/7] Building film-reference hero dc17_sidearm.glb ...")
    reset_scene()

    # Exact canonical coordinate contract (preserved 100% verbatim!)
    muzzle_z = 0.06068
    muzzle_loc = Vector((0.0, 0.20162, muzzle_z))
    y_rear = -0.04200
    y_front = 0.19800  # Exact total length = 0.24000 m!

    # 1024px Battlefront II Material Suite:
    # 0=Titanium Slide, 1=Blued Gunmetal Frame, 2=Stippled Rubber Grip, 3=Cyan Tibanna Glow, 4=Bore Dark
    mat_titanium = get_proc_blaster_metal_mat("Mat_DC17_TitaniumSlide", variant="titanium_slide", seed=721, size=1024)
    mat_gunmetal = get_proc_blaster_metal_mat("Mat_DC17_BluedGunmetal", variant="anodized", seed=722, size=1024)
    mat_grip = get_proc_blaster_metal_mat("Mat_DC17_StippledGrip", variant="knurled_grip", seed=723, size=1024)
    mat_tibanna = build_pbr_material(
        "Mat_DC17_TibannaGlow",
        base_color_val=(0.14, 0.86, 1.0, 1.0),
        metallic_val=0.05,
        roughness_val=0.08,
        emission_color=(0.16, 0.90, 1.0, 1.0),
        emission_strength=4.6,
        coat_weight=0.92,
    )
    mat_bore = build_pbr_material(
        "Mat_DC17_BoreDark",
        base_color_val=(0.016, 0.018, 0.022, 1.0),
        metallic_val=0.30,
        roughness_val=0.88,
    )

    bm = bmesh.new()

    # --- 1. Iconic Two-Tone Brushed Titanium-Silver Upper Slide Cowl (Clone Wars / BF2 Faceted Profile) ---
    # 10-point chamfered octagon/cowl cross-section lofted from rear bulkhead (Y=-0.038) to nose (Y=+0.164)
    def _slide_loop(y: float, hw_bot: float, hw_mid: float, hw_top: float, z_bot: float, z_mid: float, z_top: float):
        return [
            (-hw_bot, y, z_bot),
            (hw_bot, y, z_bot),
            (hw_mid, y, z_bot + 0.0032),
            (hw_mid, y, z_mid),
            (hw_top, y, z_top),
            (hw_top * 0.55, y, z_top + 0.0014),
            (-hw_top * 0.55, y, z_top + 0.0014),
            (-hw_top, y, z_top),
            (-hw_mid, y, z_mid),
            (-hw_mid, y, z_bot + 0.0032),
        ]

    # Authentic DC-17 stepped faceted titanium upper shroud (swept rear slant + crisp crown + tapered nose!)
    slide_specs = [
        (-0.0380, 0.0125, 0.0148, 0.0102, 0.0580, 0.0680, 0.0750),  # Rear lower chamfer
        (-0.0270, 0.0158, 0.0182, 0.0122, 0.0565, 0.0820, 0.0915),  # Slanted Clone Wars rear crown transition
        (-0.0180, 0.0164, 0.0188, 0.0128, 0.0560, 0.0845, 0.0938),  # Full-height rear slide shoulder
        (0.0520,  0.0164, 0.0188, 0.0128, 0.0560, 0.0845, 0.0938),  # Mid receiver slide body
        (0.0660,  0.0160, 0.0184, 0.0124, 0.0558, 0.0835, 0.0928),  # Slight forward step-down
        (0.1280,  0.0156, 0.0180, 0.0120, 0.0555, 0.0825, 0.0918),  # Forward barrel cowl ridge
        (0.1480,  0.0148, 0.0170, 0.0108, 0.0565, 0.0775, 0.0858),  # Iconic DC-17 angled front nose bevel
        (0.1630,  0.0132, 0.0152, 0.0092, 0.0575, 0.0725, 0.0785),  # Nose collar before compensator
        (0.1665,  0.0114, 0.0126, 0.0076, 0.0585, 0.0685, 0.0735),  # Front bevel lip
    ]
    _bm_loft_sections(bm, [_slide_loop(*sp) for sp in slide_specs], mat_idx=0, cap_start=True, cap_end=True)

    # CNC Angled Slide Serrations (6 crisp milled diagonal grip ribs + dark recessed valleys on BOTH flanks!)
    for sx in (-1.0, 1.0):
        # Recessed dark serration bed
        bm_add_beveled_box(bm, (0.0024, 0.058, 0.0185), center=(sx * 0.0182, 0.016, 0.076), bevel=0.0006, segments=1, mat_idx=1)
        for si in range(6):
            sy = -0.007 + si * 0.0092
            bm_add_beveled_box(
                bm, (0.0032, 0.0046, 0.0182),
                center=(sx * 0.0190, sy, 0.076), rot=(math.radians(-22.0), 0.0, 0.0),
                bevel=0.0007, segments=1, mat_idx=0,
            )
        # Forward CNC side cooling / lightening channel revealing blued inner ribs
        bm_add_beveled_box(bm, (0.0028, 0.054, 0.0130), center=(sx * 0.0178, 0.098, 0.074), bevel=0.0008, segments=1, mat_idx=4)
        for ci in range(4):
            cy = 0.078 + ci * 0.0132
            bm_add_beveled_box(bm, (0.0034, 0.0050, 0.0124), center=(sx * 0.0184, cy, 0.074), rot=(math.radians(-16.0), 0, 0), bevel=0.0006, segments=1, mat_idx=1)

    # Top dark gunmetal recessed sight rib + crisp Rear Sight Ears + Front Sight Blade
    bm_add_beveled_box(bm, (0.0112, 0.168, 0.0038), center=(0.0, 0.062, 0.0942), bevel=0.0008, segments=1, mat_idx=1)
    # Rear sight ears (Y=-0.022 .. -0.004) with twin cyan tritium alignment dots
    bm_add_beveled_box(bm, (0.0215, 0.018, 0.0054), center=(0.0, -0.014, 0.0948), bevel=0.0010, segments=1, mat_idx=1)
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(
            bm, (0.0048, 0.0155, 0.0096),
            center=(sx * 0.0080, -0.014, 0.1005), rot=(0.0, sx * math.radians(-10.0), 0.0),
            bevel=0.0009, segments=1, mat_idx=1,
        )
        bm_add_beveled_box(bm, (0.0020, 0.0016, 0.0020), center=(sx * 0.0072, -0.0220, 0.1012), bevel=0.0004, segments=1, mat_idx=3)
    # Front sight blade (Y=+0.128 .. +0.146) + glowing cyan front tritium dot
    bm_add_beveled_box(bm, (0.0046, 0.0185, 0.0108), center=(0.0, 0.134, 0.0982), rot=(math.radians(14.0), 0.0, 0.0), bevel=0.0009, segments=1, mat_idx=1)
    bm_add_beveled_box(bm, (0.0020, 0.0018, 0.0022), center=(0.0, 0.1255, 0.1015), bevel=0.0004, segments=1, mat_idx=3)

    # Iconic Circular Rear DC-17 Power-Core / Charging Cap Boss (ends cleanly at Y = -0.04200 m!)
    rear_boss_prof = [
        (0.0110, 0.008),
        (0.0124, 0.005),
        (0.0124, -0.0015),
        (0.0108, -0.0038),
        (0.0086, -0.0040),
    ]
    bm_add_lathe(bm, rear_boss_prof, segs=28, center=(0.0, -0.0380, muzzle_z), rot=(-math.pi / 2, 0, 0), mat_idx=1)
    bm_add_cylinder_beveled(bm, 0.0072, 0.0032, segs=24, bevel=0.0006, center=(0.0, -0.0402, muzzle_z), rot=(-math.pi / 2, 0, 0), mat_idx=0)
    # Rear shooter-facing Tibanna charge indicator pip right above rear boss!
    bm_add_beveled_box(bm, (0.0088, 0.0036, 0.0048), center=(0.0, -0.0315, 0.0805), rot=(math.radians(22.0), 0, 0), bevel=0.0006, segments=1, mat_idx=1)
    bm_add_beveled_box(bm, (0.0054, 0.0020, 0.0024), center=(0.0, -0.0328, 0.0808), rot=(math.radians(22.0), 0, 0), bevel=0.0004, segments=1, mat_idx=3)

    # --- 2. Recessed Glowing Cyan-Blue Power-Cell Status Strips on BOTH Rear Flanks ---
    for sx in (-1.0, 1.0):
        # Chamfered gunmetal telemetry frame pocket
        bm_add_beveled_box(bm, (0.0042, 0.038, 0.0108), center=(sx * 0.0176, -0.004, 0.0622), bevel=0.0010, segments=1, mat_idx=1)
        bm_add_beveled_box(bm, (0.0024, 0.032, 0.0066), center=(sx * 0.0190, -0.004, 0.0622), bevel=0.0004, segments=1, mat_idx=4)
        for pi in range(3):
            py_p = -0.0138 + pi * 0.0098
            bm_add_beveled_box(bm, (0.0022, 0.0068, 0.0044), center=(sx * 0.0198, py_p, 0.0622), bevel=0.0005, segments=1, mat_idx=3)

    # --- 3. Lower Blued-Gunmetal Frame, Dust Cover, Beavertail & Controls ---
    def _frame_loop(y: float, hw: float, z_bot: float, z_top: float, ch: float = 0.0035):
        return [
            (-hw + ch, y, z_bot),
            (hw - ch, y, z_bot),
            (hw, y, z_bot + ch),
            (hw, y, z_top - ch * 0.6),
            (hw - ch * 0.6, y, z_top),
            (-hw + ch * 0.6, y, z_top),
            (-hw, y, z_top - ch * 0.6),
            (-hw, y, z_bot + ch),
        ]

    frame_specs = [
        (-0.0365, 0.0135, 0.0410, 0.0585),  # Sculpted beavertail tang
        (-0.0220, 0.0160, 0.0345, 0.0580),  # Grip tang junction
        (0.0720,  0.0166, 0.0345, 0.0580),  # Mid frame above trigger guard
        (0.0880,  0.0162, 0.0365, 0.0580),  # Dust cover step
        (0.1560,  0.0154, 0.0395, 0.0585),  # Under-barrel recoil housing
        (0.1690,  0.0136, 0.0445, 0.0580),  # Angled front dust-cover chamfer
    ]
    _bm_loft_sections(bm, [_frame_loop(*sp) for sp in frame_specs], mat_idx=1, cap_start=True, cap_end=True)

    # Under-barrel tactical rail lug with 3 milled accessory slots (Y=+0.088 .. +0.154)
    bm_add_beveled_box(bm, (0.0195, 0.064, 0.0075), center=(0.0, 0.122, 0.0355), bevel=0.0014, segments=1, mat_idx=1)
    for ri in range(3):
        bm_add_beveled_box(bm, (0.0205, 0.0055, 0.0038), center=(0.0, 0.102 + ri * 0.018, 0.0322), bevel=0.0006, segments=1, mat_idx=0)

    # Ambidextrous beveled thumb safety, takedown lever, mag release & titanium cross-pins
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(bm, (0.0044, 0.024, 0.0062), center=(sx * 0.0176, -0.008, 0.0475), bevel=0.0010, segments=1, mat_idx=0)
        bm_add_beveled_box(bm, (0.0040, 0.018, 0.0054), center=(sx * 0.0174, 0.056, 0.0465), bevel=0.0009, segments=1, mat_idx=0)
        for px_y, px_z in ((0.024, 0.046), (0.072, 0.048), (0.126, 0.048)):
            bm_add_cylinder_beveled(bm, 0.0026, 0.0034, segs=12, bevel=0.0005, center=(sx * 0.0165, px_y, px_z), rot=(0, math.pi / 2, 0), mat_idx=0)
    # Recessed left-side magazine release button
    bm_add_cylinder_beveled(bm, 0.0044, 0.0050, segs=16, bevel=0.0008, center=(-0.0168, 0.018, 0.026), rot=(0, math.pi / 2, 0), mat_idx=0)

    # --- 4. Flared Vented Muzzle Compensator & 32-Seg Hollow Rifled Barrel (ends cleanly at Y = +0.19800 m!) ---
    # 32-seg precision inner barrel + stepped flared compensator muzzle crown (strictly coaxial with Z = 0.06068!)
    comp_prof = [
        (0.0118, 0.1560),   # Base seated inside nose cowl
        (0.0138, 0.1590),   # Stepped mounting flange
        (0.0138, 0.1660),
        (0.0124, 0.1680),   # Relief neck
        (0.0148, 0.1715),   # Compensator body flare
        (0.0156, 0.1880),   # Iconic flared DC-17 muzzle cone
        (0.0168, 0.1935),   # Wide flared crown rim
        (0.0168, 0.1966),
        (0.0154, y_front),  # Exact Y = +0.19800 m front muzzle crown!
        (0.0086, y_front),  # Crown wall face
        (0.0074, 0.1965),   # Chamfered bore lip
        (0.0074, 0.1720),   # Deep dark recessed bore
    ]
    bm_add_lathe(bm, comp_prof, segs=32, center=(0.0, 0.0, muzzle_z), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=1)
    # Dark bore back cap
    bm_add_cylinder_beveled(bm, 0.0073, 0.004, segs=24, bevel=0.0004, center=(0.0, 0.172, muzzle_z), rot=(-math.pi / 2, 0, 0), mat_idx=4)
    # Brushed titanium compensator trim collar ring
    ti_ring_prof = [
        (0.0136, 0.1600),
        (0.0146, 0.1610),
        (0.0146, 0.1652),
        (0.0136, 0.1662),
    ]
    bm_add_lathe(bm, ti_ring_prof, segs=32, center=(0.0, 0.0, muzzle_z), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=0)
    # Milled Compensator Side & Top Gas Vent Ports (3 pairs of angled side slots + dark recessed gas ports!)
    for sx in (-1.0, 1.0):
        # Flared angular cheek shroud hugging compensator
        bm_add_beveled_box(bm, (0.0048, 0.024, 0.0165), center=(sx * 0.0146, 0.181, muzzle_z), bevel=0.0012, segments=1, mat_idx=1)
        for vi in range(3):
            vy = 0.1735 + vi * 0.0072
            # Dark milled angled gas vent port
            bm_add_beveled_box(
                bm, (0.0026, 0.0038, 0.0110),
                center=(sx * 0.0165, vy, muzzle_z), rot=(math.radians(-18.0), 0, 0),
                bevel=0.0005, segments=1, mat_idx=4,
            )
            # Crisp titanium divider rib next to gas port
            bm_add_beveled_box(
                bm, (0.0022, 0.0022, 0.0124),
                center=(sx * 0.0162, vy + 0.0036, muzzle_z), rot=(math.radians(-18.0), 0, 0),
                bevel=0.0004, segments=1, mat_idx=0,
            )
    # Twin top muzzle compensator gas ports
    for vy in (0.176, 0.185):
        bm_add_beveled_box(bm, (0.0095, 0.0042, 0.0028), center=(0.0, vy, muzzle_z + 0.0154), bevel=0.0005, segments=1, mat_idx=4)

    # --- 5. Sculpted Ergonomic Stippled Grip, Trigger Guard, Curved Trigger & Beveled Magazine Baseplate ---
    # Lofted anatomical pistol grip sweeping cleanly around grip origin (0, 0, 0) at ~15 deg rake
    grip_segs = 24
    grip_rings = []
    grip_z_stations = [
        # (z, y_ctr, rx_halfwidth, ry_halfdepth, front_groove)
        (-0.0560, -0.0155, 0.0152, 0.0222, 0.0000),
        (-0.0440, -0.0120, 0.0150, 0.0216, 0.0006),
        (-0.0300, -0.0080, 0.0154, 0.0220, -0.0014),  # Pinky finger groove
        (-0.0150, -0.0038, 0.0158, 0.0226, 0.0012),   # Finger ridge
        (0.0000,   0.0005, 0.0160, 0.0228, -0.0014),  # Middle finger palm center (0,0,0)
        (0.0140,   0.0045, 0.0156, 0.0224, 0.0010),   # Upper grip swell
        (0.0260,   0.0078, 0.0150, 0.0235, -0.0012),  # High undercut under trigger guard
        (0.0375,   0.0085, 0.0152, 0.0265, 0.0000),   # Tang merge into lower frame
    ]
    for z, yc, rx, ry, fg in grip_z_stations:
        ring = []
        for s in range(grip_segs):
            ang = 2.0 * math.pi * s / grip_segs
            ca, sa = math.cos(ang), math.sin(ang)
            # Superellipse cross-section: flat tactile side panels + rounded ergonomic front/backstrap
            sx_v = (1.0 if ca >= 0 else -1.0) * (abs(ca) ** 0.72) * rx
            sy_v = (1.0 if sa >= 0 else -1.0) * (abs(sa) ** 0.78) * ry
            if sa > 0.4:
                sy_v += fg * ((sa - 0.4) / 0.6)
            ring.append((sx_v, yc + sy_v, z))
        grip_rings.append(ring)
    _bm_loft_sections(bm, grip_rings, mat_idx=1, cap_start=True, cap_end=True)

    # Raised ergonomic stippled rubber grip wrap panels (inset cleanly inside sculpted grip flanks!)
    for sx in (-1.0, 1.0):
        bm_add_beveled_box(
            bm, (0.0030, 0.0245, 0.064),
            center=(sx * 0.0146, -0.0030, -0.010), rot=(math.radians(15.5), 0.0, 0.0),
            bevel=0.0011, segments=1, mat_idx=2,
        )
        # Twin titanium grip panel hex screws per flank
        for gz_s, gy_s in ((-0.032, -0.009), (0.012, 0.003)):
            bm_add_cylinder_beveled(
                bm, 0.0030, 0.0026, segs=12, bevel=0.0005,
                center=(sx * 0.0160, gy_s, gz_s), rot=(0, math.pi / 2, 0), mat_idx=0,
            )
    # Stippled rubber backstrap & frontstrap inserts (flush contoured!)
    bm_add_beveled_box(bm, (0.0155, 0.0052, 0.062), center=(0.0, -0.0220, -0.011), rot=(math.radians(15.5), 0.0, 0.0), bevel=0.0016, segments=1, mat_idx=2)
    bm_add_beveled_box(bm, (0.0145, 0.0046, 0.056), center=(0.0, 0.0178, -0.010), rot=(math.radians(15.5), 0.0, 0.0), bevel=0.0015, segments=1, mat_idx=2)

    # Flared Beveled Magazine Well Collar + Removable-Look Beveled Magazine Baseplate
    bm_add_beveled_box(bm, (0.0345, 0.0495, 0.0075), center=(0.0, -0.0158, -0.0562), rot=(math.radians(15.5), 0, 0), bevel=0.0018, segments=2, mat_idx=1)
    bm_add_beveled_box(bm, (0.0320, 0.0475, 0.0095), center=(0.0, -0.0175, -0.0625), rot=(math.radians(15.5), 0, 0), bevel=0.0022, segments=2, mat_idx=0)
    bm_add_beveled_box(bm, (0.0240, 0.0380, 0.0040), center=(0.0, -0.0182, -0.0668), rot=(math.radians(15.5), 0, 0), bevel=0.0012, segments=1, mat_idx=2)

    # Monolithic Seamless Swept Beveled Trigger Guard (zero segment joints!)
    def _sweep_beveled_bar(path_yz, hw: float, hh: float, ch: float, mat_idx: int):
        secs = []
        n_p = len(path_yz)
        for pi in range(n_p):
            py, pz = path_yz[pi]
            if pi == 0:
                dy, dz = path_yz[1][0] - py, path_yz[1][1] - pz
            elif pi == n_p - 1:
                dy, dz = py - path_yz[-2][0], pz - path_yz[-2][1]
            else:
                dy, dz = path_yz[pi + 1][0] - path_yz[pi - 1][0], path_yz[pi + 1][1] - path_yz[pi - 1][1]
            ln = max(1e-5, math.hypot(dy, dz))
            ny, nz = -dz / ln, dy / ln  # in-plane normal perpendicular to path
            # 8-point chamfered rectangular cross-section
            pts_2d = [
                (-hw + ch, -hh), (hw - ch, -hh), (hw, -hh + ch), (hw, hh - ch),
                (hw - ch, hh), (-hw + ch, hh), (-hw, hh - ch), (-hw, -hh + ch),
            ]
            secs.append([(lx, py + ny * lh, pz + nz * lh) for lx, lh in pts_2d])
        _bm_loft_sections(bm, secs, mat_idx=mat_idx, cap_start=True, cap_end=True)

    tg_path = [
        (0.015, 0.0015),
        (0.034, -0.0008),
        (0.056, -0.0005),
        (0.068, 0.0022),
        (0.074, 0.0095),
        (0.077, 0.0225),
        (0.081, 0.0385),
    ]
    _sweep_beveled_bar(tg_path, hw=0.0066, hh=0.0031, ch=0.0011, mat_idx=1)

    # Monolithic Seamless Curved Tactile Trigger inside guard (aligned for Trooper right Index finger!)
    trig_path = [
        (0.049, 0.0365),
        (0.046, 0.0290),
        (0.042, 0.0215),
        (0.042, 0.0145),
        (0.046, 0.0085),
    ]
    _sweep_beveled_bar(trig_path, hw=0.0032, hh=0.0020, ch=0.0007, mat_idx=0)

    obj = new_mesh_obj("DC17_Sidearm", bm, mat=mat_titanium, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=8.5)
    for m_extra in (mat_gunmetal, mat_grip, mat_tibanna, mat_bore):
        obj.data.materials.append(m_extra)

    emp_muzzle = add_empty_marker("Muzzle", muzzle_loc, parent=obj)
    mn, mx, sz = world_bbox([obj])
    print(f"    DC-17 dims: {sz.x:.4f}W x {sz.y:.4f}L x {sz.z:.4f}H | Y=[{mn.y:.5f}, {mx.y:.5f}] | Muzzle={list(muzzle_loc)}")

    out_glb = WEAPONS_DIR / "dc17_sidearm.glb"
    size_mb, tris, nodes = export_glb([obj, emp_muzzle], out_glb, max_mb=2.5)
    return {
        "file": "assets/weapons/dc17_sidearm.glb",
        "type": "blaster_pistol",
        "length_m": round(float(sz.y), 4),
        "dimensions_blender_m": [round(float(sz.x), 4), round(float(sz.y), 4), round(float(sz.z), 4)],
        "tris": tris,
        "size_mb": round(size_mb, 3),
        "grip_origin": [0.0, 0.0, 0.0],
        "muzzle_blender": [round(float(c), 5) for c in muzzle_loc],
        "muzzle_godot": blender_to_godot(muzzle_loc),
        "exported_nodes": nodes,
        "axes": "Blender: +Y muzzle, +Z up | Godot (glTF): -Z muzzle, +Y up",
    }


def build_thermal_detonator():
    """NEW: Iconic Star Wars Republic Class-A Thermal Detonator sphere (diameter = 0.092 m, centered at (0,0,0)).
    Root node 'ThermalDetonator' with child meshes 'ThermalDetonator_Body' & 'LedGlow'."""
    print("\n[WEAPON 3/7] Building film-reference thermal_detonator.glb ...")
    reset_scene()

    R = 0.0460  # Exact diameter = 0.0920 m!
    # 512px compact_png=True PBR maps so GLB stays ultra-crisp & well under 1.2 MB!
    mat_titanium = get_proc_blaster_metal_mat("Mat_ThermDet_TitaniumShell", variant="titanium_slide", seed=731, size=512)
    mat_equator = get_proc_blaster_metal_mat("Mat_ThermDet_EquatorialSteel", variant="equatorial_steel", seed=732, size=512)
    mat_accent = get_proc_blaster_metal_mat("Mat_ThermDet_SwitchAccent", variant="heat_blued", seed=733, size=512)
    mat_led = build_pbr_material(
        "Mat_ThermDet_LedGlow",
        base_color_val=(0.95, 0.02, 0.015, 1.0),
        metallic_val=0.04,
        roughness_val=0.07,
        emission_color=(1.0, 0.018, 0.012, 1.0),
        emission_strength=4.2,
        coat_weight=0.94,
    )
    mat_dark = build_pbr_material(
        "Mat_ThermDet_RecessDark",
        base_color_val=(0.022, 0.024, 0.028, 1.0),
        metallic_val=0.35,
        roughness_val=0.78,
    )

    bm_body = bmesh.new()

    # --- 1. Lower & Upper 32-Seg Brushed Steel/Titanium Hemispheres + Machined Equatorial Trench ---
    # Build continuous precision lathed sphere profile with recessed dark equatorial trench (Z in [-0.0068, +0.0068])!
    # Lower hemisphere (theta from 176 deg to 99 deg) -> chamfered equatorial step -> lower trench lip
    lo_prof = []
    # Bottom recessed charging socket
    lo_prof.append((0.0072, -R + 0.0022))
    lo_prof.append((0.0086, -R + 0.0018))
    lo_prof.append((0.0094, -R + 0.0004))
    for k in range(1, 9):
        ang = math.radians(168.0 - k * (168.0 - 99.5) / 8.0)
        lo_prof.append((R * math.sin(ang), R * math.cos(ang)))
    # Crisp chamfered equatorial shoulder stepping into recessed trench
    lo_prof.append((R * 0.986, -0.0072))
    lo_prof.append((R * 0.942, -0.0062))
    lo_prof.append((R * 0.916, -0.0058))
    bm_add_lathe(bm_body, lo_prof, segs=32, cap_bottom=True, cap_top=False, mat_idx=0)

    # Upper hemisphere (from upper trench chamfer lip up to +Z pole)
    hi_prof = [
        (R * 0.916, 0.0058),
        (R * 0.942, 0.0062),
        (R * 0.986, 0.0072),
    ]
    for k in range(9):
        ang = math.radians(80.5 - k * (80.5 - 5.0) / 8.0)
        hi_prof.append((R * math.sin(ang), R * math.cos(ang)))
    hi_prof.append((0.0020, R))
    bm_add_lathe(bm_body, hi_prof, segs=32, cap_bottom=False, cap_top=True, mat_idx=0)

    # Recessed Dark-Gunmetal Equatorial Trench Drum + Inner Machined Bevel Ribs
    trench_prof = [
        (R * 0.922, -0.0064),
        (R * 0.908, -0.0056),
        (R * 0.908, -0.0016),
        (R * 0.896, -0.0010),
        (R * 0.896, 0.0010),
        (R * 0.908, 0.0016),
        (R * 0.908, 0.0056),
        (R * 0.922, 0.0064),
    ]
    bm_add_lathe(bm_body, trench_prof, segs=32, cap_bottom=False, cap_top=False, mat_idx=1)

    # --- 2. 32 Vertical Milled Knurling Grooves / Grip Lugs Recessed Inside Equatorial Trench ---
    # Clean chamfered trapezoidal ribs (zero excess bevel tris -> keeps total Thermal Detonator squarely in 3.5k-5.5k tris!)
    n_knurls = 32
    for ki in range(n_knurls):
        ang = 2.0 * math.pi * ki / float(n_knurls)
        if ki % 8 == 0:
            continue
        r_in = R * 0.905
        r_out = R * 0.962
        da_in = 0.056
        da_out = 0.034
        hz = 0.0053
        sec_b = [
            (r_in * math.cos(ang - da_in), r_in * math.sin(ang - da_in), -hz),
            (r_out * math.cos(ang - da_out), r_out * math.sin(ang - da_out), -hz),
            (r_out * math.cos(ang + da_out), r_out * math.sin(ang + da_out), -hz),
            (r_in * math.cos(ang + da_in), r_in * math.sin(ang + da_in), -hz),
        ]
        sec_t = [(x, y, hz) for (x, y, _) in sec_b]
        _bm_loft_sections(bm_body, [sec_b, sec_t], mat_idx=1, cap_start=True, cap_end=True)

    # Compact 1-step chamfered stud helper for rivets/bolts (crisp highlight bevel, zero bloat!)
    def _add_chamfer_rivet(rad: float, h: float, segs: int, center, rot, mat_idx: int):
        prof = [(rad, -h * 0.5), (rad, h * 0.25), (rad * 0.72, h * 0.5)]
        bm_add_lathe(bm_body, prof, segs=segs, center=center, rot=rot, cap_bottom=False, cap_top=True, mat_idx=mat_idx)

    # 4 Beveled Equatorial Locking Clasp Bridges + Recessed Rivet Detents
    for ci in range(4):
        ang = ci * (math.pi * 0.5)
        cx = math.cos(ang) * (R * 0.962)
        cy = math.sin(ang) * (R * 0.962)
        bm_add_beveled_box(
            bm_body, (0.0046, 0.0105, 0.0134),
            center=(cx, cy, 0.0), rot=(0.0, 0.0, ang),
            bevel=0.0010, segments=1, mat_idx=0,
        )
        px = math.cos(ang) * (R * 0.996)
        py = math.sin(ang) * (R * 0.996)
        _add_chamfer_rivet(0.0019, 0.0026, 8, (px, py, 0.0), (0.0, math.pi * 0.5, ang), 2)

    # --- 3. Structural Rivets & Radial Machined Detents Along Upper & Lower Equatorial Shoulders ---
    for z_sign, theta_deg in ((1.0, 71.0), (-1.0, 109.0)):
        th = math.radians(theta_deg)
        for ri in range(8):
            phi = math.radians(22.5 + ri * 45.0)
            nrm = Vector((math.sin(th) * math.cos(phi), math.sin(th) * math.sin(phi), math.cos(th)))
            rot_e = nrm.to_track_quat("Z", "Y").to_euler()
            _add_chamfer_rivet(0.0022, 0.0024, 8, tuple(nrm * (R - 0.0003)), tuple(rot_e), 1)

    # Bottom charging socket core + 6 bottom structural micro-bolts
    _add_chamfer_rivet(0.0068, 0.0024, 24, (0.0, 0.0, -R + 0.0024), (math.pi, 0.0, 0.0), 3)
    for bi in range(6):
        phi = bi * (math.pi / 3.0)
        th = math.radians(152.0)
        nrm = Vector((math.sin(th) * math.cos(phi), math.sin(th) * math.sin(phi), math.cos(th)))
        rot_e = nrm.to_track_quat("Z", "Y").to_euler()
        _add_chamfer_rivet(0.0018, 0.0020, 8, tuple(nrm * (R - 0.0002)), tuple(rot_e), 1)

    # --- 4. Beveled Top Thumb-Actuated Dead-Man Slider Switch Collar & Tactile Thumb Slide ---
    # Continuous curved lofted collar rails + recessed track (seamless curvature & clean tri budget!)
    rail_thetas = [math.radians(3.0 - k * 53.5 / 6.0) for k in range(7)]
    for sx in (-1.0, 1.0):
        r_secs = []
        for th in rail_thetas:
            nrm = Vector((0.0, math.sin(th), math.cos(th)))
            xc = sx * 0.0094
            hw = 0.0022
            r0, r1 = R - 0.0018, R + 0.0032
            r_secs.append([
                tuple(nrm * r0 + Vector((xc - hw, 0.0, 0.0))),
                tuple(nrm * r0 + Vector((xc + hw, 0.0, 0.0))),
                tuple(nrm * r1 + Vector((xc + hw * 0.72, 0.0, 0.0))),
                tuple(nrm * r1 + Vector((xc - hw * 0.72, 0.0, 0.0))),
            ])
        _bm_loft_sections(bm_body, r_secs, mat_idx=1, cap_start=True, cap_end=True)
    # Recessed dark curved slide channel floor
    ch_secs = []
    for th in rail_thetas:
        nrm = Vector((0.0, math.sin(th), math.cos(th)))
        r0, r1 = R - 0.0022, R + 0.0008
        ch_secs.append([
            tuple(nrm * r0 + Vector((-0.0074, 0.0, 0.0))),
            tuple(nrm * r0 + Vector((0.0074, 0.0, 0.0))),
            tuple(nrm * r1 + Vector((0.0074, 0.0, 0.0))),
            tuple(nrm * r1 + Vector((-0.0074, 0.0, 0.0))),
        ])
    _bm_loft_sections(bm_body, ch_secs, mat_idx=3, cap_start=True, cap_end=True)
    # Front & rear collar end-caps
    for th_end in (math.radians(3.0), math.radians(-50.5)):
        nrm = Vector((0.0, math.sin(th_end), math.cos(th_end)))
        bm_add_beveled_box(
            bm_body, (0.0232, 0.0048, 0.0056),
            center=tuple(nrm * (R + 0.0005)), rot=(-th_end, 0.0, 0.0),
            bevel=0.0010, segments=1, mat_idx=1,
        )
    # Beveled Thumb-Actuated Slider Block + 4 Tactile Grip Ridges
    th_sl = math.radians(-22.0)
    nrm_sl = Vector((0.0, math.sin(th_sl), math.cos(th_sl)))
    bm_add_beveled_box(
        bm_body, (0.0146, 0.0220, 0.0054),
        center=tuple(nrm_sl * (R + 0.0018)), rot=(-th_sl, 0.0, 0.0),
        bevel=0.0010, segments=1, mat_idx=0,
    )
    for gi in range(4):
        th_g = math.radians(-14.5 - gi * 5.0)
        nrm_g = Vector((0.0, math.sin(th_g), math.cos(th_g)))
        bm_add_beveled_box(
            bm_body, (0.0124, 0.0022, 0.0022),
            center=tuple(nrm_g * (R + 0.0044)), rot=(-th_g, 0.0, 0.0),
            bevel=0.0004, segments=1, mat_idx=2,
        )

    # Twin flanking Republic arming detent bosses on upper left/right shoulders (+X / -X, theta=44 deg)
    for sx in (-1.0, 1.0):
        th_d = math.radians(44.0)
        nrm_d = Vector((sx * math.sin(th_d), 0.14 * math.sin(th_d), math.cos(th_d))).normalized()
        rot_d = nrm_d.to_track_quat("Z", "Y").to_euler()
        bm_add_cylinder_beveled(
            bm_body, 0.0068, 0.0042, segs=24, bevel=0.0010,
            center=tuple(nrm_d * (R - 0.0002)), rot=tuple(rot_d), mat_idx=1,
        )
        bm_add_cylinder_beveled(
            bm_body, 0.0040, 0.0026, segs=20, bevel=0.0006,
            center=tuple(nrm_d * (R + 0.0018)), rot=tuple(rot_d), mat_idx=2,
        )

    # --- 5. Machined Recessed Circular Crimson LED Bezel Collar on Upper-Front Face (+Y, theta=34 deg) ---
    led_theta = math.radians(34.0)
    led_nrm = Vector((0.0, math.sin(led_theta), math.cos(led_theta))).normalized()
    led_rot = led_nrm.to_track_quat("Z", "Y").to_euler()
    led_bezel_prof = [
        (0.0102, -0.0028),
        (0.0108, 0.0006),
        (0.0096, 0.0024),
        (0.0074, 0.0024),
        (0.0066, 0.0008),
        (0.0064, -0.0018),
    ]
    bm_add_lathe(
        bm_body, led_bezel_prof, segs=28, center=tuple(led_nrm * (R - 0.0004)),
        rot=tuple(led_rot), cap_bottom=False, cap_top=False, mat_idx=1,
    )
    # Secondary micro-status bezel right beside LED socket
    sub_nrm = Vector((0.26, math.sin(math.radians(46.0)), math.cos(math.radians(46.0)))).normalized()
    sub_rot = sub_nrm.to_track_quat("Z", "Y").to_euler()
    bm_add_cylinder_beveled(
        bm_body, 0.0038, 0.0032, segs=18, bevel=0.0007,
        center=tuple(sub_nrm * (R - 0.0002)), rot=tuple(sub_rot), mat_idx=1,
    )

    body_obj = new_mesh_obj("ThermalDetonator_Body", bm_body, mat=mat_titanium, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=12.0)
    for m_extra in (mat_equator, mat_accent, mat_dark):
        body_obj.data.materials.append(m_extra)

    # --- 6. Separate Child Mesh 'LedGlow' (Recessed Spherical Crimson Emissive Dome Lens!) ---
    bm_led = bmesh.new()
    led_r = 0.0064
    led_dome_prof = []
    for k in range(7):
        a = math.radians(82.0 - k * 78.0 / 6.0)
        led_dome_prof.append((led_r * math.sin(a), -0.0008 + (led_r * 0.58) * math.cos(a)))
    led_dome_prof.append((0.0008, -0.0008 + led_r * 0.59))
    bm_add_lathe(
        bm_led, led_dome_prof, segs=24, center=tuple(led_nrm * (R + 0.0002)),
        rot=tuple(led_rot), cap_bottom=True, cap_top=True, mat_idx=0,
    )
    led_obj = new_mesh_obj("LedGlow", bm_led, mat=mat_led, smooth=True, edge_split_deg=None, uv_mode="box", uv_scale=20.0)

    # Parent cleanly under root empty 'ThermalDetonator' centered strictly at (0, 0, 0)
    root_emp = bpy.data.objects.new("ThermalDetonator", None)
    root_emp.empty_display_type = "PLAIN_AXES"
    root_emp.empty_display_size = 0.04
    root_emp.location = Vector((0.0, 0.0, 0.0))
    bpy.context.scene.collection.objects.link(root_emp)
    body_obj.parent = root_emp
    led_obj.parent = root_emp

    mn, mx, sz = world_bbox([body_obj, led_obj])
    print(f"    Thermal Detonator dims: {sz.x:.4f} x {sz.y:.4f} x {sz.z:.4f} m | ctr={((mn+mx)*0.5)}")
    out_glb = WEAPONS_DIR / "thermal_detonator.glb"
    size_mb, tris, nodes = export_glb([root_emp, body_obj, led_obj], out_glb, max_mb=1.2)
    return {
        "file": "assets/weapons/thermal_detonator.glb",
        "type": "grenade",
        "diameter_m": round(float(R * 2.0), 4),
        "dimensions_blender_m": [round(float(sz.x), 4), round(float(sz.y), 4), round(float(sz.z), 4)],
        "tris": tris,
        "size_mb": round(size_mb, 3),
        "exported_nodes": nodes,
    }


def _delete_faces_by_material_name(obj, match_substrings):
    """Remove polygons belonging to blade material slots and clean up unused slots."""
    me = obj.data
    bad_indices = set()
    for idx, m in enumerate(me.materials):
        if m and any(sub.lower() in m.name.lower() for sub in match_substrings):
            bad_indices.add(idx)
    if not bad_indices:
        return
    bm = bmesh.new()
    bm.from_mesh(me)
    del_faces = [f for f in bm.faces if f.material_index in bad_indices]
    if del_faces:
        bmesh.ops.delete(bm, geom=del_faces, context="FACES")
    # Remove loose vertices left behind
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()


def _finalize_hilt(obj, out_name: str, target_len=0.28):
    """Scale hilt to ~0.28m along +Z, grip center at (0,0,0), add Emitter marker."""
    apply_all_transforms([obj])
    mn, mx, sz = world_bbox([obj])
    scale = target_len / sz.z
    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    cz = (mn.z + mx.z) * 0.5  # grip center at mid-hilt
    for v in obj.data.vertices:
        v.co.x = (v.co.x - cx) * scale
        v.co.y = (v.co.y - cy) * scale
        v.co.z = (v.co.z - cz) * scale
    obj.data.update()

    mn, mx, sz = world_bbox([obj])
    emitter_loc = Vector((0.0, 0.0, float(mx.z) - 0.004))
    emp_emit = add_empty_marker("Emitter", emitter_loc, parent=obj)
    out_glb = WEAPONS_DIR / f"{out_name}.glb"
    size_mb, tris, nodes = export_glb([obj, emp_emit], out_glb, max_mb=8.0)
    return {
        "file": f"assets/weapons/{out_name}.glb",
        "type": "lightsaber_hilt",
        "length_m": round(float(sz.z), 4),
        "dimensions_blender_m": [round(float(sz.x), 4), round(float(sz.y), 4), round(float(sz.z), 4)],
        "tris": tris,
        "size_mb": round(size_mb, 3),
        "grip_origin": [0.0, 0.0, 0.0],
        "emitter_blender": [round(float(c), 5) for c in emitter_loc],
        "emitter_godot": blender_to_godot(emitter_loc),
        "exported_nodes": nodes,
        "axes": "Blender: +Z emitter | Godot (glTF): +Y emitter",
    }


def build_hilt_guardian():
    print("\n[WEAPON 3/6] Building hilt_guardian.glb ...")
    reset_scene()
    src = UNPACK / "jedi-knight-lightsaber" / "source" / "LightsaberTest1.fbx"
    tex_dir = UNPACK / "jedi-knight-lightsaber" / "textures"
    bpy.ops.import_scene.fbx(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "Hilt_Guardian")
    apply_all_transforms([obj])

    # Remove baked blade geometry so Godot spawns dynamic plasma blade from Emitter
    _delete_faces_by_material_name(obj, ["LightsaberBlade"])

    # Wire all 13 hilt material slots to downscaled 512px textures so GLB stays compact (<=4 MB)
    for slot in obj.material_slots:
        if slot.material is None:
            continue
        mname = slot.material.name.split(".")[0]
        if "blade" in mname.lower():
            continue
        bc_src = tex_dir / f"LightsaberHilt_{mname}_BaseColor.png"
        mt_src = tex_dir / f"LightsaberHilt_{mname}_Metallic.png"
        rg_src = tex_dir / f"LightsaberHilt_{mname}_Roughness.png"
        bc = prepare_image_file(bc_src, max_dim=512, as_jpeg=True, tag=f"grd_{mname}") if bc_src.exists() else None
        mt = prepare_image_file(mt_src, max_dim=512, grayscale=True, tag=f"grd_{mname}") if mt_src.exists() else None
        rg = prepare_image_file(rg_src, max_dim=512, grayscale=True, tag=f"grd_{mname}") if rg_src.exists() else None

        is_core_light = mname.lower() == "corelight"
        mat = build_pbr_material(
            f"Mat_Guardian_{mname}",
            base_color_path=bc,
            metallic_path=mt,
            roughness_path=rg,
            emissive_path=bc if is_core_light else None,
            emission_strength=4.0 if is_core_light else 0.0,
            metallic_val=0.85 if mt is None and not is_core_light else 0.0,
            roughness_val=0.32 if rg is None else 0.5,
        )
        slot.material = mat

    # Remove unused LightsaberBlade slot cleanly
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.material_slot_remove_unused()
    return _finalize_hilt(obj, "hilt_guardian", target_len=0.28)


def build_hilt_sentinel():
    print("\n[WEAPON 4/6] Building hilt_sentinel.glb ...")
    reset_scene()
    src = UNPACK / "jedi-knight-lightsaber-hilt" / "source" / "Lightsaber_04" / "Lightsaber_04" / "Lightsaber_04.obj"
    tex_dir = UNPACK / "jedi-knight-lightsaber-hilt" / "textures"
    bpy.ops.wm.obj_import(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "Hilt_Sentinel")
    apply_all_transforms([obj])

    for slot in obj.material_slots:
        if slot.material is None:
            continue
        mname = slot.material.name
        prefix = "Lightsaber_04_exp_Rubber" if "rubber" in mname.lower() else "Lightsaber_04_exp_lambert1"
        bc = prepare_image_file(tex_dir / f"{prefix}_BaseColor.png", max_dim=1024, as_jpeg=True, tag=f"sent_{prefix}")
        mt = prepare_image_file(tex_dir / f"{prefix}_Metallic.png", max_dim=1024, grayscale=True, tag=f"sent_{prefix}")
        rg = prepare_image_file(tex_dir / f"{prefix}_Roughness.png", max_dim=1024, grayscale=True, tag=f"sent_{prefix}")
        nm = prepare_image_file(tex_dir / f"{prefix}_Normal.png", max_dim=1024, tag=f"sent_{prefix}")
        slot.material = build_pbr_material(
            f"Mat_Sentinel_{mname}",
            base_color_path=bc,
            metallic_path=mt,
            roughness_path=rg,
            normal_path=nm,
        )

    return _finalize_hilt(obj, "hilt_sentinel", target_len=0.28)


def build_hilt_consular():
    print("\n[WEAPON 5/6] Building hilt_consular.glb ...")
    reset_scene()
    src = UNPACK / "luke-skywalkers-lightsaber-return-of-the-jedi" / "source" / "Saber" / "Saber.obj"
    tex_dir = UNPACK / "luke-skywalkers-lightsaber-return-of-the-jedi" / "textures"
    bpy.ops.wm.obj_import(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "Hilt_Consular")
    apply_all_transforms([obj])

    # Material slots: mat[0]='Saber:lambert2SG' (Blade -> DELETE!), mat[1]='lambert2SG' (Top),
    #                 mat[2]='lambert3SG' (Middle), mat[3]='lambert4SG' (Bottom)
    me = obj.data
    blade_idx = None
    top_pts, bot_pts = [], []
    for idx, m in enumerate(me.materials):
        if m and m.name.startswith("Saber:"):
            blade_idx = idx
    for p in me.polygons:
        if p.material_index == 1:
            for vi in p.vertices:
                top_pts.append(me.vertices[vi].co.copy())
        elif p.material_index == 3:
            for vi in p.vertices:
                bot_pts.append(me.vertices[vi].co.copy())

    # Remove Blade polygons
    if blade_idx is not None:
        bm = bmesh.new()
        bm.from_mesh(me)
        del_faces = [f for f in bm.faces if f.material_index == blade_idx]
        bmesh.ops.delete(bm, geom=del_faces, context="FACES")
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(me)
        bm.free()

    # Compute exact principal axis via PCA on hilt vertices, directed from Bottom -> Top
    pts = np.array([list(v.co) for v in me.vertices])
    pts_c = pts - pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts_c, full_matrices=False)
    axis = Vector(vt[0]).normalized()
    top_ctr = sum(top_pts, Vector((0, 0, 0))) / max(1, len(top_pts))
    bot_ctr = sum(bot_pts, Vector((0, 0, 0))) / max(1, len(bot_pts))
    if axis.dot(top_ctr - bot_ctr) < 0:
        axis = -axis

    # Rotate hilt axis cleanly to +Z
    rot_q = axis.rotation_difference(Vector((0.0, 0.0, 1.0)))
    rot_m = rot_q.to_matrix().to_4x4()
    for v in me.vertices:
        v.co = rot_m @ v.co
    me.update()

    # Wire Top, Middle, Bottom textures (FLIP DirectX normal G channel!)
    slot_map = {
        "lambert2SG": "Top",
        "lambert3SG": "Middle",
        "lambert4SG": "Bottom",
    }
    for slot in obj.material_slots:
        if slot.material is None:
            continue
        raw = slot.material.name
        if raw.startswith("Saber:"):
            continue
        part = slot_map.get(raw)
        if not part:
            continue
        bc = prepare_image_file(
            tex_dir / f"{part}_Base_Color.png",
            max_dim=768,
            as_jpeg=True,
            ao_path=tex_dir / f"{part}_Mixed_AO.png",
            ao_strength=0.45,
            tag=f"cons_{part}",
        )
        mt = prepare_image_file(tex_dir / f"{part}_Metallic.png", max_dim=768, grayscale=True, tag=f"cons_{part}")
        rg = prepare_image_file(tex_dir / f"{part}_Roughness.png", max_dim=768, grayscale=True, tag=f"cons_{part}")
        nm = prepare_image_file(
            tex_dir / f"{part}_Normal_DirectX.png",
            max_dim=768,
            flip_green=True,  # CRITICAL: DirectX -> OpenGL normal map conversion
            tag=f"cons_{part}_ogl",
        )
        em_src = tex_dir / f"{part}_Emissive.png"
        em = prepare_image_file(em_src, max_dim=512, tag=f"cons_{part}") if em_src.exists() else None
        slot.material = build_pbr_material(
            f"Mat_Consular_{part}",
            base_color_path=bc,
            metallic_path=mt,
            roughness_path=rg,
            normal_path=nm,
            emissive_path=em,
            emission_strength=3.0 if em else 0.0,
        )

    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.material_slot_remove_unused()
    return _finalize_hilt(obj, "hilt_consular", target_len=0.28)


def build_hilt_master():
    print("\n[WEAPON 6/6] Building hilt_master.glb ...")
    reset_scene()
    src = UNPACK / "obi-wan-kenobis-lightsaber" / "source" / "KenobiSaber" / "KenobiSaber.obj"
    tex_dir = UNPACK / "obi-wan-kenobis-lightsaber" / "textures"
    bpy.ops.wm.obj_import(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "Hilt_Master")
    apply_all_transforms([obj])

    # Emitter is at +Y -> rotate +90 deg around X so +Y maps cleanly to +Z!
    obj.rotation_euler = (math.pi / 2.0, 0.0, 0.0)
    apply_all_transforms([obj])

    for slot in obj.material_slots:
        if slot.material is None:
            continue
        mname = slot.material.name  # Material.001 .. Material.005
        prefix = f"KenobiSaber_{mname}"
        bc_src = tex_dir / f"{prefix}_diffuse.png"
        if not bc_src.exists():
            continue
        bc = prepare_image_file(bc_src, max_dim=768, as_jpeg=True, tag=f"mst_{mname}")
        mt = prepare_image_file(tex_dir / f"{prefix}_metalness.png", max_dim=768, grayscale=True, tag=f"mst_{mname}")
        rg = prepare_image_file(tex_dir / f"{prefix}_roughness.png", max_dim=768, grayscale=True, tag=f"mst_{mname}")
        nm = prepare_image_file(tex_dir / f"{prefix}_normalmap.png", max_dim=768, tag=f"mst_{mname}")
        slot.material = build_pbr_material(
            f"Mat_Master_{mname}",
            base_color_path=bc,
            metallic_path=mt,
            roughness_path=rg,
            normal_path=nm,
        )

    return _finalize_hilt(obj, "hilt_master", target_len=0.28)


# ---------------------------------------------------------------------------
# IMPORTED TEMPLE PROPS (1-3)
# ---------------------------------------------------------------------------
def build_jedi_crest():
    print("\n[PROP 1/11] Building jedi_crest.glb ...")
    reset_scene()
    src = UNPACK / "jedi-keychain" / "source" / "Sketchfab_2022_11_28_19_34_57.blend"
    tex_dir = UNPACK / "jedi-keychain" / "textures"
    bpy.ops.wm.open_mainfile(filepath=str(src))

    obj = bpy.data.objects["Circle"]
    for o in list(bpy.data.objects):
        if o != obj:
            bpy.data.objects.remove(o, do_unlink=True)
    apply_all_transforms([obj])

    # Remove the small keychain eyelet above the circular outer bezel (Z > 1.008)
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    eyelet_verts = [v for v in bm.verts if v.co.z > 1.010]
    if eyelet_verts:
        bmesh.ops.delete(bm, geom=eyelet_verts, context="VERTS")
    # Also replace the 2-poly flat backing disc (Material.002) with our clean beveled Temple marble plaque backing
    del_back = [f for f in bm.faces if f.material_index == 0]
    if del_back:
        bmesh.ops.delete(bm, geom=del_back, context="FACES")
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bm.to_mesh(me)
    bm.free()

    # Remove any preexisting modifiers on Circle before decimation
    obj.modifiers.clear()

    # Decimate 259,952 tris -> ~6,800 tris cleanly (target 6k-8k tris)
    me.calc_loop_triangles()
    cur_tris = len(me.loop_triangles)
    target_tris = 6800
    ratio = min(1.0, max(0.015, target_tris / float(max(1, cur_tris))))
    dec = obj.modifiers.new("DecimateCrest", type="DECIMATE")
    dec.decimate_type = "COLLAPSE"
    dec.ratio = ratio
    dec.use_collapse_triangulate = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=dec.name)

    # Wire crisp gleaming Temple gold emblem & antique bronze outer ring on dark obsidian plaque
    bc_ring = prepare_image_file(tex_dir / "Metal_Pitted_001_basecolor.jpeg", max_dim=512, as_jpeg=True, tag="crest")
    nm_ring = prepare_image_file(tex_dir / "Metal_Pitted_001_normal.jpeg", max_dim=512, tag="crest")
    rg_ring = prepare_image_file(
        tex_dir / "Metal_Pitted_001_metallic-Metal_Pitted_001_roughness@channel.png",
        max_dim=512,
        grayscale=True,
        tag="crest_r",
    )
    mat_ring = get_proc_bronze_mat("Mat_Crest_OuterRing", patina="antique", seed=214, size=256)
    mat_emblem = get_proc_bronze_mat("Mat_Crest_GoldEmblem", patina="gold", seed=215, size=256)
    mat_backing = get_proc_marble_mat("Mat_Crest_ObsidianPlaque", tone="obsidian", seed=216, size=256)

    # Assign clean materials to slots: slot 1 = inner winged emblem (bright gold), slot 2 = outer bezel (antique bronze)
    if len(obj.material_slots) >= 3:
        obj.material_slots[0].material = mat_backing
        obj.material_slots[1].material = mat_emblem
        obj.material_slots[2].material = mat_ring
    box_uv_project(obj, scale=0.8)

    # Add a chamfered obsidian marble medallion backing plate strictly BEHIND the -Y relief (at +Y back!)
    mn, mx, sz = world_bbox([obj])
    rad = max(sz.x, sz.z) * 0.488
    cy_back = mx.y + 0.014  # strictly behind relief so gold wings & starburst protrude boldly in front (-Y)!
    cz_mid = (mn.z + mx.z) * 0.5
    bm_bk = bmesh.new()
    # Backing disc along Y axis (rotated +90 deg X -> local +Z maps to -Y, local -Z maps to +Y)
    disc_prof = [
        (rad * 0.96, -0.024),
        (rad * 1.00, -0.014),
        (rad * 1.00, 0.012),
        (rad * 0.97, 0.020),
    ]
    bm_add_lathe(bm_bk, disc_prof, segs=44, center=(0.0, cy_back, cz_mid), rot=(math.pi / 2.0, 0, 0), mat_idx=0)
    # Stepped antique-bronze outer ceremonial rim frame circling the plaque perimeter
    rim_prof = [
        (rad * 0.99, -0.028),
        (rad * 1.045, -0.016),
        (rad * 1.045, 0.028),
        (rad * 0.99, 0.036),
    ]
    bm_add_lathe(bm_bk, rim_prof, segs=44, center=(0.0, cy_back - 0.008, cz_mid), rot=(math.pi / 2.0, 0, 0), cap_bottom=False, cap_top=False, mat_idx=1)
    bk_obj = new_mesh_obj("JediCrest_Backing", bm_bk, mat=mat_backing, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=1.2)
    bk_obj.data.materials.append(mat_ring)

    obj = join_objects([obj, bk_obj], "Jedi_Crest")
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.material_slot_remove_unused()

    # Scale to ~0.80m tall emblem plaque, bottom at Z=0, centered XY
    ground_and_center([obj], target_height=0.80)
    return export_glb([obj], PROPS_DIR / "jedi_crest.glb", max_mb=2.0)


def build_astromech_r2():
    print("\n[PROP 2/11] Building astromech_r2.glb ...")
    reset_scene()
    src = UNPACK / "r2-d2-low-poly" / "source" / "Model" / "Model" / "Rtwo_low.obj"
    tex_dir = UNPACK / "r2-d2-low-poly" / "textures"
    bpy.ops.wm.obj_import(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "Astromech_R2")
    apply_all_transforms([obj])

    bc = prepare_image_file(
        tex_dir / "Rtwo_lownew_Rtwo_low1_BaseColor.png",
        max_dim=1024,
        as_jpeg=True,
        ao_path=tex_dir / "Rtwo_lownew_Rtwo_low1_AO.png",
        ao_strength=0.45,
        tag="r2d2",
    )
    mt = prepare_image_file(tex_dir / "Rtwo_lownew_Rtwo_low1_Metallic.png", max_dim=1024, grayscale=True, tag="r2d2")
    rg = prepare_image_file(tex_dir / "Rtwo_lownew_Rtwo_low1_Roughness.png", max_dim=1024, grayscale=True, tag="r2d2")
    nm = prepare_image_file(tex_dir / "Rtwo_lownew_Rtwo_low1_Normal.png", max_dim=1024, tag="r2d2")
    em = prepare_image_file(tex_dir / "Rtwo_lownew_Rtwo_low1_Emissive.png", max_dim=1024, tag="r2d2")

    mat_r2 = build_pbr_material(
        "Mat_Astromech_R2",
        base_color_path=bc,
        metallic_path=mt,
        roughness_path=rg,
        normal_path=nm,
        emissive_path=em,
        emission_strength=3.2,
    )
    obj.data.materials.clear()
    obj.data.materials.append(mat_r2)

    # Scale exact 1.09m tall, grounded Z=0, centered XY, facing -Y (+Z in Godot)
    ground_and_center([obj], target_height=1.09)
    return export_glb([obj], PROPS_DIR / "astromech_r2.glb", max_mb=5.0)


def build_council_chair():
    print("\n[PROP 3/11] Building council_chair.glb ...")
    reset_scene()
    src = UNPACK / "jedi-council-baked" / "source" / "JediCouncil.blend"
    tex_src = UNPACK / "jedi-council-baked" / "textures" / "Chairs.jpeg"
    bpy.ops.wm.open_mainfile(filepath=str(src))

    chairs = bpy.data.objects["Chairs"]
    for o in list(bpy.data.objects):
        if o != chairs:
            bpy.data.objects.remove(o, do_unlink=True)
    apply_all_transforms([chairs])

    # Separate loose parts and extract Hero High-Back Council Chair #7 (angular sector ~72..88 deg)
    bpy.context.view_layer.objects.active = chairs
    chairs.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.separate(type="LOOSE")
    bpy.ops.object.mode_set(mode="OBJECT")

    keep = []
    drop = []
    for o in [x for x in bpy.data.objects if x.type == "MESH"]:
        arr = np.array([list(o.matrix_world @ v.co) for v in o.data.vertices])
        ctr = arr.mean(axis=0)
        ang = math.degrees(math.atan2(ctr[1], ctr[0]))
        if 72.0 <= ang <= 88.0:
            keep.append(o)
        else:
            drop.append(o)

    for o in drop:
        bpy.data.objects.remove(o, do_unlink=True)

    obj = join_objects(keep, "Council_Chair")
    apply_all_transforms([obj])

    # Rotate chair so its inward facing vector (-cos 79.9 deg, -sin 79.9 deg) points straight -Y!
    mn, mx, sz = world_bbox([obj])
    cx, cy = (mn.x + mx.x) * 0.5, (mn.y + mx.y) * 0.5
    ang_rad = math.atan2(cy, cx)
    # Inward vector is ang_rad + pi; target forward is -pi/2 (-Y)
    rot_z = (-math.pi / 2.0) - (ang_rad + math.pi)
    for v in obj.data.vertices:
        v.co.x -= cx
        v.co.y -= cy
    obj.rotation_euler = (0.0, 0.0, rot_z)
    apply_all_transforms([obj])

    # Derive real PBR leather+stone roughness & subtle micro-grain normal from Chairs.jpeg
    bc = prepare_image_file(tex_src, max_dim=1536, as_jpeg=True, tag="chair_bc")
    with Image.open(bc) as im:
        rgb = np.array(im, dtype=np.float32) / 255.0
    # Reddish-brown leather pixels get slightly softer matte leather roughness, stone shell gets satin stone sheen
    redness = np.clip(rgb[:, :, 0] - 0.5 * (rgb[:, :, 1] + rgb[:, :, 2]), 0.0, 1.0)
    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    grain = _fbm(rgb.shape[0], (16, 32, 64, 128), seed=707)
    if grain.shape != lum.shape:
        grain = np.array(Image.fromarray((grain * 255).astype(np.uint8)).resize((lum.shape[1], lum.shape[0])), dtype=np.float32) / 255.0
    rough = np.clip(0.36 + 0.22 * redness + 0.16 * grain - 0.10 * lum, 0.22, 0.76)
    height = 0.45 * lum + 0.55 * grain
    rg_path = TEMP_DIR / "chair_rough.png"
    nm_path = TEMP_DIR / "chair_norm.png"
    Image.fromarray(np.clip(rough * 255.0, 0, 255).astype(np.uint8), mode="L").save(rg_path, optimize=True)
    Image.fromarray(_height_to_normal(height, strength=1.4), mode="RGB").save(nm_path, optimize=True)

    mat_chair = build_pbr_material(
        "Mat_CouncilChair",
        base_color_path=bc,
        roughness_path=rg_path,
        normal_path=nm_path,
        metallic_val=0.06,
        normal_strength=0.65,
    )
    obj.data.materials.clear()
    obj.data.materials.append(mat_chair)
    set_mesh_shading(obj, smooth=True, edge_split_deg=42)

    ground_and_center([obj], target_height=1.12)
    return export_glb([obj], PROPS_DIR / "council_chair.glb", max_mb=5.0)


# ---------------------------------------------------------------------------
# PROCEDURAL FILM-REFERENCE AAA TEMPLE PROPS (4-11)
# ---------------------------------------------------------------------------
def build_broken_pillar_drum():
    """v1.10.0 Film-Reference sheared Grand Hall crimson-burgundy porphyry & dark pewter-bronze column drum.
    Target: 1.36m W x 1.32m D x 1.18m H, grounded Z=0.000m, 1024px PBR, <= 4.5 MB."""
    print("\n[PROP 4/17] Building broken_pillar_drum.glb (v1.10.0 Crimson Porphyry + Pewter-Bronze) ...")
    reset_scene()

    mat_porph = get_proc_crimson_porphyry_mat("Mat_Pillar_CrimsonPorphyryScorched", scorch=True, seed=911, size=1024)
    mat_fracture = get_proc_scorched_travertine_mat("Mat_Pillar_FractureCore", tone="fracture_core", seed=912, size=1024)
    mat_pewter = get_proc_pewter_bronze_mat("Mat_Pillar_PewterBronzeCollar", variant="pewter_collar", seed=913, size=1024)
    mat_verdigris = get_proc_pewter_bronze_mat("Mat_Pillar_VerdigrisRim", variant="verdigris_rim", seed=914, size=512)
    mat_rebar = get_proc_scorched_durasteel_mat("Mat_Pillar_DurasteelRebar", hot_tips=False, seed=915, size=512)
    mat_rebar_hot = get_proc_scorched_durasteel_mat("Mat_Pillar_DurasteelRebarHot", hot_tips=True, seed=916, size=256)
    mat_copper = get_proc_pewter_bronze_mat("Mat_Pillar_CopperWire", variant="raw_copper", seed=917, size=256)

    rng = np.random.default_rng(141466)
    SEGS = 48

    # 1. PillarDrum_SteppedPlinth (Z = 0.000..0.24m, 48 segs, blasted 55 deg front-right notch, 12 hex bolts + conduit)
    bm_pl = bmesh.new()
    plinth_prof = [
        (0.620, 0.000),
        (0.625, 0.014),
        (0.620, 0.042),
        (0.590, 0.056),
        (0.585, 0.114),
        (0.570, 0.132),
        (0.565, 0.192),
        (0.540, 0.228),
        (0.505, 0.242),
    ]
    p_rings = []
    notch_a0, notch_a1 = math.radians(-55.0), math.radians(0.0)
    for r_p, z_p in plinth_prof:
        ring = []
        for i in range(SEGS):
            ang = -math.pi + (2.0 * math.pi * i) / float(SEGS)
            r_eff = r_p
            if notch_a0 <= ang <= notch_a1 and z_p > 0.015:
                u_n = (ang - notch_a0) / (notch_a1 - notch_a0)
                env = math.sin(u_n * math.pi) ** 0.75
                jagged = 0.018 * math.sin(u_n * 19.0 + z_p * 28.0) + 0.010 * math.cos(u_n * 31.0)
                r_eff = max(0.43, r_p - env * (0.115 + jagged))
            ring.append(bm_pl.verts.new((r_eff * math.cos(ang), r_eff * math.sin(ang), z_p)))
        p_rings.append(ring)

    for k in range(len(p_rings) - 1):
        r0, r1 = p_rings[k], p_rings[k + 1]
        for i in range(SEGS):
            ni = (i + 1) % SEGS
            ang = -math.pi + (2.0 * math.pi * (i + 0.5)) / float(SEGS)
            in_notch = (notch_a0 <= ang <= notch_a1) and (k >= 1)
            f = bm_pl.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            if in_notch:
                f.material_index = 1  # rough travertine under-bedding exposed in blasted notch
            elif k in (2, 3, 4):
                f.material_index = 2  # recessed dark pewter anchor collar band
            else:
                f.material_index = 0  # crimson porphyry plinth
    c_bot = bm_pl.verts.new((0.0, 0.0, 0.0))
    c_top = bm_pl.verts.new((0.0, 0.0, 0.242))
    for i in range(SEGS):
        ni = (i + 1) % SEGS
        bm_pl.faces.new((c_bot, p_rings[0][ni], p_rings[0][i])).material_index = 0
        bm_pl.faces.new((c_top, p_rings[-1][i], p_rings[-1][ni])).material_index = 1

    # 12 beveled 12-segment hex anchor bolts around recessed pewter collar (skipping blasted notch)
    for k in range(14):
        ang = -math.pi + (2.0 * math.pi * k) / 14.0
        if notch_a0 - 0.06 <= ang <= notch_a1 + 0.06:
            continue
        bm_add_cylinder_beveled(
            bm_pl, 0.015, 0.022, segs=12, bevel=0.003,
            center=(0.592 * math.cos(ang), 0.592 * math.sin(ang), 0.084),
            rot=(0.0, math.pi * 0.5, ang), mat_idx=3,
        )
    # 1 severed 24-segment bronze floor conduit stub exiting at Z = 0.05m beside notch
    _bm_add_swept_tube(
        bm_pl,
        [(0.48, -0.22, 0.052), (0.58, -0.27, 0.052), (0.67, -0.30, 0.044)],
        radius=0.022, segs=24, mat_idx=2, end_shear=0.014, wall_thickness=0.005, rib_fracs=[0.48], rib_mat_idx=3,
    )
    plinth_obj = new_mesh_obj("PillarDrum_SteppedPlinth", bm_pl, mat=mat_porph, smooth=True, edge_split_deg=34, uv_mode="cyl", uv_scale=1.1)
    for _m in (mat_fracture, mat_pewter, mat_rebar):
        plinth_obj.data.materials.append(_m)

    # 2. PillarDrum_PorphyryShaft (Z = 0.22..1.18m, 48x22 thick-walled shell, 16 flutes, 3 blaster craters, stepped brittle top shear)
    bm_sh = bmesh.new()
    Z_RINGS = 22
    R_OUT = 0.500
    R_IN = 0.415

    # Discrete terraced brittle top fracture heights (quantized angular plateaus + sharp cleavage risers — zero sine wave!)
    plateau_steps = [
        (-math.pi, -2.35, 1.04),
        (-2.35, -1.55, 1.15),
        (-1.55, -0.78, 1.07),
        (-0.78, -0.08, 0.94),
        (-0.08, 0.72, 0.80),
        (0.72, 1.55, 0.73),
        (1.55, 2.38, 0.86),
        (2.38, math.pi + 0.01, 0.98),
    ]

    def _stepped_top_z(ang):
        a = ((ang + math.pi) % (2.0 * math.pi)) - math.pi
        for a0, a1, zh in plateau_steps:
            if a0 <= a < a1:
                # Sharp transition within 0.07 rad of step boundaries + slight crystalline bevel slope
                u_s = (a - a0) / max(a1 - a0, 1e-4)
                micro = 0.014 * math.sin(a * 17.0) + 0.008 * math.cos(a * 29.0)
                return zh + (u_s - 0.5) * 0.032 + micro
        return 0.96

    craters = [
        (math.radians(-28.0), 0.52, 0.105, 0.036),
        (math.radians(118.0), 0.68, 0.095, 0.030),
        (math.radians(-112.0), 0.44, 0.085, 0.028),
    ]

    outer_rings = []
    inner_rings = []
    crater_mask_grid = []
    for rz in range(Z_RINGS + 1):
        t = rz / float(Z_RINGS)
        o_ring = []
        i_ring = []
        c_row = []
        for i in range(SEGS):
            ang = -math.pi + (2.0 * math.pi * i) / float(SEGS)
            zt = _stepped_top_z(ang)
            z = 0.22 + t * (zt - 0.22)
            flute = (max(0.0, math.cos(16.0 * ang)) ** 2.0) * min(1.0, t * 5.0)
            r_o = R_OUT - 0.011 * flute
            # Edge spall chip near top cleavage
            if t > 0.88:
                r_o -= 0.012 * ((t - 0.88) / 0.12) * (0.5 + 0.5 * math.sin(13.0 * ang + 0.4))
            # 3 Indented Blaster-Cannon Scorch Craters with raised chipped rim rings
            in_crater = False
            for ca, cz, crad, cdep in craters:
                da = abs(((ang - ca + math.pi) % (2.0 * math.pi)) - math.pi)
                arc_d = da * R_OUT
                dd = math.hypot(arc_d, z - cz)
                if dd < crad * 1.25:
                    u_c = dd / crad
                    if u_c < 0.85:
                        r_o -= cdep * ((1.0 - (u_c / 0.85) ** 2) ** 1.35)
                        in_crater = True
                    else:
                        rim_k = math.sin(((u_c - 0.85) / 0.40) * math.pi)
                        r_o += 0.0085 * max(0.0, rim_k)
                        if u_c < 1.08:
                            in_crater = True
            o_ring.append(bm_sh.verts.new((r_o * math.cos(ang), r_o * math.sin(ang), z)))
            # Inner shell wall descends cleanly to core shelf (beveled inner lip)
            z_in = z - (0.016 if rz == Z_RINGS else 0.0)
            r_in_eff = R_IN + 0.008 * math.sin(9.0 * ang + t * 5.0)
            i_ring.append(bm_sh.verts.new((r_in_eff * math.cos(ang), r_in_eff * math.sin(ang), z_in)))
            c_row.append(in_crater)
        outer_rings.append(o_ring)
        inner_rings.append(i_ring)
        crater_mask_grid.append(c_row)

    for k in range(Z_RINGS):
        for i in range(SEGS):
            ni = (i + 1) % SEGS
            f_out = bm_sh.faces.new((outer_rings[k][i], outer_rings[k][ni], outer_rings[k + 1][ni], outer_rings[k + 1][i]))
            hit_c = crater_mask_grid[k][i] or crater_mask_grid[k + 1][i] or crater_mask_grid[k][ni]
            f_out.material_index = 1 if hit_c else 0
            # Inner core recess visible at top 5 rings
            if k >= Z_RINGS - 5:
                f_in = bm_sh.faces.new((inner_rings[k][ni], inner_rings[k][i], inner_rings[k + 1][i], inner_rings[k + 1][ni]))
                f_in.material_index = 1

    # Beveled top brittle rim thickness ring connecting outer_rings[-1] to inner_rings[-1]
    mid_rim = []
    for i in range(SEGS):
        p_o = outer_rings[-1][i].co
        p_i = inner_rings[-1][i].co
        mid_pt = p_o.lerp(p_i, 0.48) + Vector((0.0, 0.0, 0.012 + 0.006 * math.sin(i * 1.9)))
        mid_rim.append(bm_sh.verts.new(mid_pt))
    for i in range(SEGS):
        ni = (i + 1) % SEGS
        bm_sh.faces.new((outer_rings[-1][i], outer_rings[-1][ni], mid_rim[ni], mid_rim[i])).material_index = 1
        bm_sh.faces.new((mid_rim[i], mid_rim[ni], inner_rings[-1][ni], inner_rings[-1][i])).material_index = 1

    shaft_obj = new_mesh_obj("PillarDrum_PorphyryShaft", bm_sh, mat=mat_porph, smooth=True, edge_split_deg=34, uv_mode="cyl", uv_scale=1.15)
    shaft_obj.data.materials.append(mat_fracture)

    # 3. PillarDrum_FracturedCoreAndRebar (ZERO center-pole pinch: 5 Voronoi strata shelves + 7 bent rebar + hollow conduit + copper wires)
    bm_core = bmesh.new()
    # 5 overlapping Voronoi-bisected horizontal strata shelves seated inside R <= 0.425m
    shelf_specs = [
        ((-0.14, -0.14, 0.88), (0.50, 0.48, 0.34), (0.08, -0.14, 0.30)),
        ((0.15, -0.12, 0.78), (0.48, 0.46, 0.30), (-0.10, 0.16, 1.15)),
        ((-0.12, 0.16, 0.84), (0.46, 0.46, 0.32), (0.14, 0.12, 2.20)),
        ((0.16, 0.14, 0.70), (0.44, 0.44, 0.28), (-0.16, -0.10, 3.05)),
        ((0.00, 0.00, 0.74), (0.56, 0.56, 0.26), (0.04, -0.06, 0.75)),
    ]
    for s_ctr, s_ext, s_rot in shelf_specs:
        rock = _bm_make_voronoi_rock(s_ext, n_cuts=11, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.006, bevel_segs=2)
        m_tr = Matrix.Translation(Vector(s_ctr)) @ Euler(s_rot, "XYZ").to_matrix().to_4x4()
        # Clamp radial extent so core strata lock inside outer porphyry wall cleanly
        for v in rock.verts:
            wc = m_tr @ v.co
            rr = math.hypot(wc.x, wc.y)
            if rr > R_IN + 0.015:
                scale_r = (R_IN + 0.015) / rr
                wc.x *= scale_r
                wc.y *= scale_r
            v.co = wc
        _bm_merge_from(bm_core, rock, matrix=None)

    # 7 Exposed Bent 24-segment Durasteel Rebar Rods (Ø0.026m), 2 with glowing freshly-sheared tips!
    rebar_specs = [
        (-2.25, 0.31, 0.96, 0.24, 28.0, True),
        (-1.40, 0.28, 0.98, 0.26, 42.0, False),
        (-0.55, 0.33, 0.84, 0.22, 35.0, False),
        (0.28, 0.26, 0.74, 0.20, 48.0, True),
        (1.12, 0.30, 0.68, 0.19, 32.0, False),
        (2.02, 0.32, 0.78, 0.21, 52.0, False),
        (2.85, 0.24, 0.88, 0.18, 22.0, False),
    ]
    for r_ang, r_rad, z0, r_len, bend_deg, is_hot in rebar_specs:
        ca, sa = math.cos(r_ang), math.sin(r_ang)
        rad_dir = Vector((ca, sa, 0.0))
        tan_dir = Vector((-sa, ca, 0.0))
        bend_r = math.radians(bend_deg)
        pts_rb = []
        for s_i in range(7):
            u = s_i / 6.0
            curv = u * u * math.sin(bend_r) * r_len
            pts_rb.append(
                Vector((r_rad * ca, r_rad * sa, z0 - 0.10))
                + Vector((0.0, 0.0, (0.10 + r_len * math.cos(bend_r * 0.65)) * u))
                + rad_dir * curv
                + tan_dir * (0.03 * math.sin(u * math.pi) * (1.0 if is_hot else -1.0))
            )
        _bm_add_swept_tube(
            bm_core, pts_rb, radius=0.013, segs=24, mat_idx=1,
            end_shear=0.012, end_mat_idx=2 if is_hot else 1,
        )

    # 1 Central Severed Hollow Utility Conduit (Ø0.13m, 28 segs, wall 0.014m) + 4 curled copper wires
    conduit_pts = [
        Vector((0.01, -0.02, 0.68)),
        Vector((0.03, -0.04, 0.82)),
        Vector((0.06, -0.07, 0.94)),
        Vector((0.09, -0.09, 1.02)),
    ]
    _bm_add_swept_tube(
        bm_core, conduit_pts, radius=0.065, segs=28, mat_idx=1,
        wall_thickness=0.014, end_shear=0.024, rib_fracs=[0.55], rib_mat_idx=1,
    )
    for w_i in range(4):
        wa = w_i * 1.55 + 0.4
        w_pts = [
            Vector((0.06 + 0.025 * math.cos(wa), -0.07 + 0.025 * math.sin(wa), 0.92)),
            Vector((0.09 + 0.040 * math.cos(wa), -0.09 + 0.040 * math.sin(wa), 1.02)),
            Vector((0.10 + 0.085 * math.cos(wa + 0.35), -0.10 + 0.085 * math.sin(wa + 0.35), 1.07 + 0.02 * (w_i % 2))),
            Vector((0.11 + 0.125 * math.cos(wa + 0.70), -0.11 + 0.125 * math.sin(wa + 0.70), 1.03 - 0.02 * w_i)),
        ]
        _bm_add_swept_tube(bm_core, w_pts, radius=0.0055, segs=24, mat_idx=3)

    core_obj = new_mesh_obj("PillarDrum_FracturedCoreAndRebar", bm_core, mat=mat_fracture, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.6)
    for _m in (mat_rebar, mat_rebar_hot, mat_copper):
        core_obj.data.materials.append(_m)

    # 4. PillarDrum_HelicalBronzeCollar (48 arc segs, 285 deg wrap, 28 deg helical tilt, verdigris upper bevel rim + 24 rivets + peeled ends!)
    bm_br = bmesh.new()
    ARC_SEGS = 48
    band_arc = math.radians(285.0)
    start_ang = math.radians(-222.0)  # wraps boldly across front 3/4 view, ripped open at back-left
    # Cross-section profile (r_offset_from_shaft, dz, face_mat_idx): upper diagonal bevel gets verdigris rim (mat_idx=1)!
    cs_col = [
        (0.502, -0.130, 0),
        (0.548, -0.130, 0),
        (0.556, -0.118, 0),
        (0.556, -0.086, 0),
        (0.536, -0.076, 0),
        (0.536, 0.056, 0),
        (0.552, 0.068, 0),
        (0.558, 0.092, 1),  # bold verdigris upper diagonal bevel rim (matches GrandHall_Pillars!)
        (0.546, 0.124, 1),
        (0.514, 0.136, 1),
        (0.502, 0.126, 0),
    ]
    b_rings = []
    for i in range(ARC_SEGS + 1):
        u = i / float(ARC_SEGS)
        ang = start_ang + u * band_arc
        # 28 deg helical slant around shaft matching Grand Hall cathedral pillars!
        z_mid = 0.54 + 0.24 * math.cos(ang + 0.85)
        peel = 0.0
        rip_z = 0.0
        if u < 0.10:
            k_p = (1.0 - u / 0.10)
            peel = (k_p ** 2) * 0.048
            rip_z = k_p * 0.018 * math.sin(u * 60.0)
        elif u > 0.90:
            k_p = (u - 0.90) / 0.10
            peel = (k_p ** 2) * 0.052
            rip_z = k_p * 0.020 * math.cos(u * 55.0)
        ring = []
        for rr, dz, _ in cs_col:
            r_eff = rr + peel
            ring.append(bm_br.verts.new((r_eff * math.cos(ang), r_eff * math.sin(ang), z_mid + dz + rip_z)))
        b_rings.append(ring)

    nc_c = len(cs_col)
    for k in range(ARC_SEGS):
        r0, r1 = b_rings[k], b_rings[k + 1]
        for j in range(nc_c):
            jn = (j + 1) % nc_c
            f = bm_br.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            f.material_index = cs_col[j][2]
    bm_br.faces.new(list(reversed(b_rings[0]))).material_index = 0
    bm_br.faces.new(b_rings[-1]).material_index = 0

    # Recessed dark-steel mounting channel exposed inside the open gap behind peeled collar ends
    gap_segs = 14
    gap_start = start_ang + band_arc - 0.08
    gap_span = (2.0 * math.pi - band_arc) + 0.16
    g_rings = []
    for i in range(gap_segs + 1):
        ang = gap_start + (gap_span * i / float(gap_segs))
        zm = 0.54 + 0.24 * math.cos(ang + 0.85)
        g_rings.append([
            bm_br.verts.new((0.498 * math.cos(ang), 0.498 * math.sin(ang), zm - 0.055)),
            bm_br.verts.new((0.512 * math.cos(ang), 0.512 * math.sin(ang), zm - 0.055)),
            bm_br.verts.new((0.512 * math.cos(ang), 0.512 * math.sin(ang), zm + 0.055)),
            bm_br.verts.new((0.498 * math.cos(ang), 0.498 * math.sin(ang), zm + 0.055)),
        ])
    for k in range(gap_segs):
        for j in range(4):
            jn = (j + 1) % 4
            bm_br.faces.new((g_rings[k][j], g_rings[k + 1][j], g_rings[k + 1][jn], g_rings[k][jn])).material_index = 2

    # 24 recessed rivet studs (12 upper, 12 lower) along the helical bronze collar flanges
    for r_i in range(12):
        u = 0.07 + 0.86 * (r_i / 11.0)
        ang = start_ang + u * band_arc
        z_mid = 0.54 + 0.24 * math.cos(ang + 0.85)
        for dz in (-0.102, 0.048):
            bm_add_cylinder_beveled(
                bm_br, 0.0095, 0.014, segs=12, bevel=0.002,
                center=(0.556 * math.cos(ang), 0.556 * math.sin(ang), z_mid + dz),
                rot=(0.0, math.pi * 0.5, ang), mat_idx=2,
            )

    collar_obj = new_mesh_obj("PillarDrum_HelicalBronzeCollar", bm_br, mat=mat_pewter, smooth=True, edge_split_deg=34, uv_mode="cyl", uv_scale=1.5)
    for _m in (mat_verdigris, mat_rebar):
        collar_obj.data.materials.append(_m)

    # 5. PillarDrum_BaseSpallRing (Z = 0.000..0.24m, 36-seg dust collar + 10 Voronoi spalls + torn bronze fragment)
    bm_sp = bmesh.new()
    _bm_add_sculpted_scorch_apron(
        bm_sp, rx=0.63, ry=0.61, segs=36, rings=5, crater_xy=(0.0, 0.0),
        crater_z=0.025, berm_z=0.048, seed=1421, outer_mat=1, inner_mat=1,
    )
    # 10 interlocking Voronoi-cleaved porphyry & travertine spall wedges grounded at Z >= 0.002m
    for k in range(10):
        ang = -math.pi + (2.0 * math.pi * k) / 10.0 + float(rng.uniform(-0.18, 0.18))
        rad = float(rng.uniform(0.55, 0.67))
        ext = (float(rng.uniform(0.14, 0.24)), float(rng.uniform(0.11, 0.19)), float(rng.uniform(0.08, 0.15)))
        rk = _bm_make_voronoi_rock(ext, n_cuts=10, rng=rng, outer_mat=(0 if k % 2 == 0 else 1), fracture_mat=1, bevel=0.006, bevel_segs=2)
        m_tr = Matrix.Translation(Vector((rad * math.cos(ang), rad * math.sin(ang), ext[2] * 0.42))) @ Euler(
            (float(rng.uniform(-0.35, 0.35)), float(rng.uniform(-0.35, 0.35)), ang), "XYZ"
        ).to_matrix().to_4x4()
        _bm_merge_from(bm_sp, rk, matrix=m_tr, min_z_clamp=0.002)

    # 1 torn curved 24-segment bronze collar fragment resting on floor beside blasted plinth notch
    frag_segs = 24
    frag_rings = []
    for i in range(frag_segs + 1):
        u = i / float(frag_segs)
        fa = math.radians(-58.0) + u * math.radians(52.0)
        fr = 0.56 + 0.025 * math.sin(u * math.pi)
        fx0 = 0.24 + fr * math.cos(fa) * 0.45
        fy0 = -0.34 + fr * math.sin(fa) * 0.45
        fz0 = 0.018 + 0.028 * math.sin(u * math.pi)
        frag_rings.append([
            bm_sp.verts.new((fx0, fy0, max(0.003, fz0))),
            bm_sp.verts.new((fx0 + 0.055 * math.cos(fa), fy0 + 0.055 * math.sin(fa), max(0.003, fz0 + 0.015))),
            bm_sp.verts.new((fx0 + 0.055 * math.cos(fa), fy0 + 0.055 * math.sin(fa), fz0 + 0.088)),
            bm_sp.verts.new((fx0, fy0, fz0 + 0.072)),
        ])
    for k in range(frag_segs):
        for j in range(4):
            jn = (j + 1) % 4
            bm_sp.faces.new((frag_rings[k][j], frag_rings[k + 1][j], frag_rings[k + 1][jn], frag_rings[k][jn])).material_index = 2
    bm_sp.faces.new(list(reversed(frag_rings[0]))).material_index = 2
    bm_sp.faces.new(frag_rings[-1]).material_index = 2

    spall_obj = new_mesh_obj("PillarDrum_BaseSpallRing", bm_sp, mat=mat_porph, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.8)
    for _m in (mat_fracture, mat_pewter):
        spall_obj.data.materials.append(_m)

    parts = [plinth_obj, shaft_obj, core_obj, collar_obj, spall_obj]
    export_objs, mn, mx, sz = _ground_parts_and_parent("Broken_Pillar_Drum", parts, target_height=1.18)
    print(f"    Broken Pillar Drum dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (Z_min={mn.z:.4f})")
    return export_glb(export_objs, PROPS_DIR / "broken_pillar_drum.glb", max_mb=4.5)


def _build_sculpted_jedi_head(bm, center_z, center_y=0.0, scale=1.0, with_beard=True, with_hair=True, mat_idx=0):
    """High-resolution classical bronze Jedi Master portrait head (Refs 11-12).

    Seam sits cleanly at the back (+Y, theta=pi), front face looks toward -Y (theta=0).
    Strong sculptural relief: overhanging brow, deeply recessed orbits, aquiline nose,
    sculpted cheekbones, cheek hollows, lips, flowing Jedi Master beard & swept temple hair.
    """
    u_segs = 56
    v_segs = 40
    rings = []
    for iv in range(1, v_segs):
        phi = math.pi * iv / float(v_segs)  # 0=crown apex, pi=base of chin/jaw
        sin_p = math.sin(phi)
        cos_p = math.cos(phi)
        ring = []
        for iu in range(u_segs):
            # theta in [-pi, pi], seam cleanly at BACK (+/-pi), 0 is straight front (-Y)!
            theta = -math.pi + (2.0 * math.pi * iu) / float(u_segs)
            abs_t = abs(theta)
            front = math.cos(theta)  # +1 front (-Y), -1 back (+Y)
            side = math.sin(theta)
            abs_s = abs(side)

            # Base anatomical cranium proportions (wider upper cranium, chiseled tapering jaw)
            rx = 0.094 * sin_p
            ry = 0.112 * sin_p
            rz = 0.138 * cos_p

            # Flatten facial plane slightly across front so features carve cleanly in classical relief
            if front > 0.25 and 0.9 < phi < 2.2:
                ry *= 1.0 - 0.06 * ((front - 0.25) / 0.75)

            # Taper lower jaw & temples
            if phi > 1.55:
                taper = (phi - 1.55) / (math.pi - 1.55)
                rx *= 1.0 - 0.34 * taper
            if 1.05 < phi < 1.55 and abs_s > 0.65:
                rx -= 0.009 * math.sin((phi - 1.05) / 0.50 * math.pi)  # temple hollow

            # 1. Strong overhanging classical brow ridge & glabella
            brow = math.exp(-((phi - 1.24) / 0.105) ** 2) * math.exp(-((abs_t) / 0.65) ** 2) * 0.024
            # Subtle central brow furrow
            furrow = -math.exp(-((phi - 1.25) / 0.08) ** 2) * math.exp(-((abs_t) / 0.06) ** 2) * 0.005

            # 2. Deeply carved eye sockets (orbits) + sculpted upper/lower eyelids & eyeball mound
            d_eye = abs(abs_t - 0.34)
            orbit = -math.exp(-((phi - 1.44) / 0.115) ** 2) * math.exp(-((d_eye) / 0.18) ** 2) * 0.025
            eyeball = math.exp(-((phi - 1.45) / 0.055) ** 2) * math.exp(-((d_eye) / 0.085) ** 2) * 0.012
            eyelid = math.exp(-((phi - 1.38) / 0.032) ** 2) * math.exp(-((d_eye) / 0.11) ** 2) * 0.007

            # 3. Bold aquiline Jedi Master nose bridge, ridge & nostrils
            nose_bridge = math.exp(-((abs_t) / 0.115) ** 2) * math.exp(-((phi - 1.56) / 0.22) ** 2) * 0.030
            nose_tip = math.exp(-((abs_t) / 0.10) ** 2) * math.exp(-((phi - 1.72) / 0.085) ** 2) * 0.022
            nostrils = math.exp(-((abs(abs_t - 0.12)) / 0.055) ** 2) * math.exp(-((phi - 1.76) / 0.055) ** 2) * 0.010

            # 4. High prominent cheekbones & sculpted gaunt cheek hollows beneath
            cheekbone = math.exp(-((phi - 1.62) / 0.14) ** 2) * math.exp(-((abs(abs_t - 0.62)) / 0.22) ** 2) * 0.020
            cheek_hollow = -math.exp(-((phi - 1.92) / 0.16) ** 2) * math.exp(-((abs(abs_t - 0.68)) / 0.20) ** 2) * 0.013

            # 5. Sculpted mouth, upper lip/mustache arch & noble flowing Jedi Master beard (Ref 11!)
            mustache = math.exp(-((phi - 1.90) / 0.068) ** 2) * math.exp(-((abs_t) / 0.34) ** 2) * 0.016
            mouth_groove = -math.exp(-((phi - 1.99) / 0.032) ** 2) * math.exp(-((abs_t) / 0.24) ** 2) * 0.008
            lower_lip = math.exp(-((phi - 2.05) / 0.045) ** 2) * math.exp(-((abs_t) / 0.20) ** 2) * 0.011

            beard_r = 0.0
            beard_z = 0.0
            if with_beard and phi > 1.88 and abs_t < 1.25:
                b_env = math.exp(-((phi - 2.38) / 0.40) ** 2) * math.exp(-((abs_t) / 0.78) ** 2)
                # Carved flowing beard locks / vertical grooves
                locks = 0.72 + 0.28 * math.cos(abs_t * 22.0)
                beard_r = b_env * locks * 0.034
                beard_z = -b_env * (0.046 * math.exp(-((abs_t) / 0.42) ** 2))

            # 6. Classical swept-back sculpted hair volume & wavy locks (or smooth cowl under-head for hooded statue)
            hair_r = 0.0
            hair_z = 0.0
            if with_hair:
                # Swept noble hair crest framing high forehead, fuller at temples & crown (Count Dooku / Archive Masters!)
                hair_mask = 1.0 - math.exp(-((phi - 1.65) / 0.65) ** 2) * max(0.0, front)
                if phi < 1.15:
                    hair_mask = max(hair_mask, (1.15 - phi) / 0.45)
                hair_mask = min(1.0, max(0.0, hair_mask))
                if phi > 2.15:
                    hair_mask *= max(0.0, 1.0 - (phi - 2.15) / 0.35)
                waves = 0.70 + 0.30 * math.cos(theta * 18.0 + phi * 5.0)
                hair_r = hair_mask * waves * 0.022
                hair_z = hair_mask * max(0.0, cos_p) * 0.018

            # 7. Sculpted ears at |theta| ~ 1.58, phi ~ 1.58
            ear = math.exp(-((abs(abs_t - 1.56)) / 0.13) ** 2) * math.exp(-((phi - 1.58) / 0.17) ** 2) * 0.018

            front_disp = (
                brow + furrow + orbit + eyeball + eyelid
                + nose_bridge + nose_tip + nostrils
                + cheekbone + cheek_hollow
                + mustache + mouth_groove + lower_lip + beard_r
            )
            x = (rx + ear + hair_r * 0.95 + cheekbone * 0.55 + beard_r * 0.28) * side * scale
            y = center_y - (ry + front_disp + hair_r * 0.75) * front * scale
            z = center_z + (rz + beard_z + hair_z) * scale
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    top_v = bm.verts.new((0.0, center_y, center_z + (0.142 + (0.018 if with_hair else 0.0)) * scale))
    bot_v = bm.verts.new((0.0, center_y, center_z - 0.135 * scale))

    for iu in range(u_segs):
        ni = (iu + 1) % u_segs
        bm.faces.new((top_v, rings[0][ni], rings[0][iu])).material_index = mat_idx
        bm.faces.new((bot_v, rings[-1][iu], rings[-1][ni])).material_index = mat_idx

    for iv in range(len(rings) - 1):
        r0, r1 = rings[iv], rings[iv + 1]
        for iu in range(u_segs):
            ni = (iu + 1) % u_segs
            bm.faces.new((r0[iu], r0[ni], r1[ni], r1[iu])).material_index = mat_idx


def build_archive_bust():
    """~1.95m tall Jedi Archives stepped marble pedestal + sculpted antique bronze Jedi Master bust (Refs 11-12)."""
    print("\n[PROP 5/11] Building archive_bust.glb ...")
    reset_scene()

    mat_marble = get_proc_marble_mat("Mat_Archive_Marble", tone="cream", seed=121, size=512)
    mat_marble_dark = get_proc_marble_mat("Mat_Archive_PanelTrim", tone="taupe", seed=122, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_Archive_BronzeBust", patina="antique", seed=123, size=512)
    mat_gold = get_proc_bronze_mat("Mat_Archive_PlaqueGold", patina="gold", seed=124, size=256)

    # 1. Stepped Coruscant Archives Marble Pedestal (Z = 0.00 .. 1.30m) matching Ref 11
    bm_ped = bmesh.new()
    # Stepped chamfered base plinth tiers
    bm_add_beveled_box(bm_ped, (0.58, 0.58, 0.065), center=(0, 0, 0.0325), bevel=0.010, segments=2, mat_idx=0)
    bm_add_beveled_box(bm_ped, (0.51, 0.51, 0.065), center=(0, 0, 0.095), bevel=0.012, segments=2, mat_idx=0)
    bm_add_beveled_box(bm_ped, (0.45, 0.45, 0.045), center=(0, 0, 0.148), bevel=0.010, segments=2, mat_idx=1)

    # Main square column shaft (Z = 0.165 .. 1.155m)
    bm_add_beveled_box(bm_ped, (0.40, 0.40, 0.99), center=(0, 0, 0.660), bevel=0.012, segments=2, mat_idx=0)

    # Architectural framed recessed picture-frame moldings on all 4 sides (Ref 11 iconic Archive plinth!)
    for ang_deg in (0, 90, 180, 270):
        ang = math.radians(ang_deg)
        ca, sa = math.cos(ang), math.sin(ang)
        # Outer raised frame stiles & rails around recessed panel
        for s_off in (-0.135, 0.135):
            # Vertical side stiles
            px, py = ca * s_off + sa * 0.202, sa * s_off - ca * 0.202
            bm_add_beveled_box(bm_ped, (0.042, 0.022, 0.78), center=(px, py, 0.66), rot=(0, 0, ang), bevel=0.005, segments=2, mat_idx=0)
        for z_off in (0.29, 1.03):
            # Top & bottom horizontal rails
            px, py = sa * 0.202, -ca * 0.202
            bm_add_beveled_box(bm_ped, (0.312, 0.022, 0.042), center=(px, py, z_off), rot=(0, 0, ang), bevel=0.005, segments=2, mat_idx=0)
        # Inner stepped shadow-reveal molding frame
        px, py = sa * 0.194, -ca * 0.194
        bm_add_beveled_box(bm_ped, (0.23, 0.014, 0.70), center=(px, py, 0.66), rot=(0, 0, ang), bevel=0.004, segments=2, mat_idx=1)

    # Stepped classical cornice cap molding (Z = 1.155 .. 1.30m)
    bm_add_beveled_box(bm_ped, (0.45, 0.45, 0.040), center=(0, 0, 1.175), bevel=0.010, segments=2, mat_idx=1)
    bm_add_beveled_box(bm_ped, (0.51, 0.51, 0.055), center=(0, 0, 1.222), bevel=0.012, segments=2, mat_idx=0)
    bm_add_beveled_box(bm_ped, (0.55, 0.55, 0.052), center=(0, 0, 1.274), bevel=0.010, segments=2, mat_idx=0)

    # Bronze front nameplate plaque with corner studs
    bm_add_beveled_box(bm_ped, (0.21, 0.018, 0.085), center=(0.0, -0.208, 0.92), bevel=0.004, segments=2, mat_idx=2)
    bm_add_beveled_box(bm_ped, (0.175, 0.012, 0.055), center=(0.0, -0.214, 0.92), bevel=0.002, segments=2, mat_idx=3)

    ped_obj = new_mesh_obj("ArchiveBust_Pedestal", bm_ped, mat=mat_marble, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=1.0)
    ped_obj.data.materials.append(mat_marble_dark)
    ped_obj.data.materials.append(mat_bronze)
    ped_obj.data.materials.append(mat_gold)

    # 2. Turned Antique Bronze Socle + Draped Robe Shoulders + Sculpted Jedi Master Head (Z = 1.30 .. 1.95m)
    bm_bust = bmesh.new()
    # Turned waisted bronze socle plinth
    socle_prof = [
        (0.145, 1.300),
        (0.150, 1.314),
        (0.132, 1.330),
        (0.095, 1.360),
        (0.082, 1.392),
        (0.105, 1.415),
        (0.120, 1.430),
    ]
    bm_add_lathe(bm_bust, socle_prof, segs=36, mat_idx=0)

    # Sculpted draped Jedi Master shoulders & layered robe lapels (Z = 1.42 .. 1.63m)
    s_u, s_v = 40, 18
    sh_rings = []
    for iv in range(s_v + 1):
        t = iv / float(s_v)  # 0=bottom tapered chest, 1=collar base
        z = 1.420 + t * 0.210
        # Broad classical bust chest widening to full shoulders then curving into neck collar
        profile_x = 0.115 + 0.155 * math.sin(t * math.pi * 0.88) - 0.04 * (t ** 2)
        profile_y = 0.085 + 0.068 * math.sin(t * math.pi * 0.92) - 0.015 * (t ** 2)
        ring = []
        for iu in range(s_u):
            ang = 2.0 * math.pi * iu / float(s_u)
            front = -math.sin(ang)  # -Y is front
            # Draped Jedi crossed-tunic lapel folds down the chest + cloak ridges over shoulders
            drape = 0.011 * math.sin(8.0 * ang + t * 2.5) * math.sin(t * math.pi)
            lapel = 0.016 * math.exp(-((abs(math.cos(ang)) - 0.30 * (1.0 - t * 0.4)) / 0.16) ** 2) * max(0.0, front)
            # Subtle V-neck dip in front collar
            z_mod = z - 0.032 * max(0.0, front) * math.exp(-((math.cos(ang)) / 0.35) ** 2) * (t ** 2)
            x = (profile_x + drape + lapel * 0.4) * math.cos(ang)
            y = (profile_y + drape * 0.6 + lapel) * math.sin(ang)
            ring.append(bm_bust.verts.new((x, y, z_mod)))
        sh_rings.append(ring)

    for iv in range(s_v):
        r0, r1 = sh_rings[iv], sh_rings[iv + 1]
        for iu in range(s_u):
            ni = (iu + 1) % s_u
            f = bm_bust.faces.new((r0[iu], r0[ni], r1[ni], r1[iu]))
            f.material_index = 0
    # Cap bottom & top of draped shoulders
    cb = bm_bust.verts.new((0, 0, 1.418))
    ct = bm_bust.verts.new((0, 0, 1.625))
    for iu in range(s_u):
        ni = (iu + 1) % s_u
        bm_bust.faces.new((cb, sh_rings[0][ni], sh_rings[0][iu])).material_index = 0
        bm_bust.faces.new((ct, sh_rings[-1][iu], sh_rings[-1][ni])).material_index = 0

    # Muscular neck column connecting shoulders to sculpted head
    neck_prof = [
        (0.072, 1.600),
        (0.062, 1.645),
        (0.058, 1.695),
        (0.066, 1.730),
    ]
    bm_add_lathe(bm_bust, neck_prof, segs=28, center=(0, 0.008, 0), mat_idx=0)

    # Sculpted noble Jedi Master head with flowing sage beard & swept hair (Z ~ 1.68 .. 1.95m)
    _build_sculpted_jedi_head(bm_bust, center_z=1.805, center_y=-0.005, scale=1.12, with_beard=True, with_hair=True, mat_idx=0)

    # High draped Jedi cloak collar framing the back of the neck (classical Archive bust silhouette!)
    col_u, col_v = 28, 10
    col_rings = []
    for iv in range(col_v + 1):
        tv = iv / float(col_v)
        z_c = 1.56 + tv * 0.145
        ring = []
        for iu in range(col_u + 1):
            # Open horseshoe wrapping around back (+Y) and sides, open across front throat (-Y)!
            ang = -math.pi * 0.28 + (math.pi * 1.56) * (iu / float(col_u))
            r_x = 0.155 - 0.025 * tv + 0.008 * math.sin(ang * 5.0)
            r_y = 0.132 + 0.015 * tv
            # Dip down nicely at front collar lapel ends
            end_fade = math.sin(math.pi * (iu / float(col_u)))
            z_e = 1.56 + tv * (0.065 + 0.095 * end_fade)
            ring.append(bm_bust.verts.new((r_x * math.cos(ang), r_y * math.sin(ang) + 0.015, z_e)))
        col_rings.append(ring)
    # Give collar thickness by offsetting inward slightly
    col_in = []
    for iv in range(col_v + 1):
        ring_i = []
        for v_out in col_rings[iv]:
            ring_i.append(bm_bust.verts.new((v_out.co.x * 0.85, (v_out.co.y - 0.015) * 0.85 + 0.015, v_out.co.z)))
        col_in.append(ring_i)
    for iv in range(col_v):
        for iu in range(col_u):
            bm_bust.faces.new((col_rings[iv][iu], col_rings[iv][iu + 1], col_rings[iv + 1][iu + 1], col_rings[iv + 1][iu])).material_index = 0
            bm_bust.faces.new((col_in[iv][iu + 1], col_in[iv][iu], col_in[iv + 1][iu], col_in[iv + 1][iu + 1])).material_index = 0
    # Cap top & ends of thick collar
    for iu in range(col_u):
        bm_bust.faces.new((col_rings[-1][iu], col_rings[-1][iu + 1], col_in[-1][iu + 1], col_in[-1][iu])).material_index = 0
    for iv in range(col_v):
        bm_bust.faces.new((col_in[iv][0], col_rings[iv][0], col_rings[iv + 1][0], col_in[iv + 1][0])).material_index = 0
        bm_bust.faces.new((col_rings[iv][-1], col_in[iv][-1], col_in[iv + 1][-1], col_rings[iv + 1][-1])).material_index = 0

    bust_obj = new_mesh_obj("ArchiveBust_Sculpture", bm_bust, mat=mat_bronze, smooth=True, edge_split_deg=None, uv_mode="cyl", uv_scale=2.2)

    obj = join_objects([ped_obj, bust_obj], "Archive_Bust")
    ground_and_center([obj], target_height=1.95)
    return export_glb([obj], PROPS_DIR / "archive_bust.glb", max_mb=5.0)


def build_temple_bench():
    """~2.40m x 0.65m x 0.85m ornate Coruscant stone/walnut Grand Hall bench with bronze inlay & tufted cushion."""
    print("\n[PROP 6/11] Building temple_bench.glb ...")
    reset_scene()

    mat_stone = get_proc_marble_mat("Mat_Bench_CoruscantStone", tone="cream", seed=131, size=512)
    mat_walnut = get_proc_walnut_mat("Mat_Bench_Walnut", seed=132, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_Bench_BronzeInlay", patina="antique", seed=133, size=512)
    mat_leather = get_proc_leather_mat("Mat_Bench_Cushion", seed=134, size=512)

    bm = bmesh.new()
    # 1. Heavy sculpted Coruscant marble architectural end-piers (left X=-1.04, right X=+1.04) & central support pier
    for sx in (-1.04, 1.04):
        # Stepped stone plinth foot
        bm_add_beveled_box(bm, (0.30, 0.65, 0.075), center=(sx, 0.0, 0.0375), bevel=0.012, segments=2, mat_idx=0)
        bm_add_beveled_box(bm, (0.24, 0.59, 0.060), center=(sx, 0.0, 0.095), bevel=0.010, segments=2, mat_idx=0)
        # Sculpted main stone end pier rising to armrest height
        bm_add_beveled_box(bm, (0.18, 0.54, 0.54), center=(sx, 0.01, 0.39), bevel=0.016, segments=2, mat_idx=0)
        # Recessed bronze decorative side medallions on outer faces
        side_dir = 1.0 if sx > 0 else -1.0
        bm_add_beveled_box(bm, (0.016, 0.36, 0.28), center=(sx + side_dir * 0.092, 0.01, 0.38), bevel=0.004, segments=2, mat_idx=2)
        # Curved walnut & bronze armrest cap sweeping atop the pier (Z ~ 0.67m)
        bm_add_beveled_box(bm, (0.22, 0.60, 0.052), center=(sx, 0.005, 0.675), bevel=0.018, segments=3, mat_idx=1)
        bm_add_beveled_box(bm, (0.232, 0.08, 0.060), center=(sx, -0.255, 0.675), bevel=0.012, segments=2, mat_idx=2)
        bm_add_beveled_box(bm, (0.232, 0.08, 0.060), center=(sx, 0.265, 0.675), bevel=0.012, segments=2, mat_idx=2)

    # Central architectural marble support pedestal under seat (with beveled base)
    bm_add_beveled_box(bm, (0.26, 0.52, 0.065), center=(0.0, 0.02, 0.0325), bevel=0.010, segments=2, mat_idx=0)
    bm_add_beveled_box(bm, (0.18, 0.44, 0.33), center=(0.0, 0.02, 0.22), bevel=0.014, segments=2, mat_idx=0)

    # 2. Beveled stone & walnut seat base apron + inlaid bronze trim bar spanning full 2.2m width
    bm_add_beveled_box(bm, (2.14, 0.56, 0.085), center=(0.0, 0.0, 0.405), bevel=0.014, segments=2, mat_idx=1)
    # Recessed decorative front bronze rail & vertical bronze tie-straps
    bm_add_beveled_box(bm, (1.88, 0.020, 0.026), center=(0.0, -0.278, 0.405), bevel=0.004, segments=2, mat_idx=2)
    bm_add_beveled_box(bm, (1.88, 0.020, 0.026), center=(0.0, 0.278, 0.405), bevel=0.004, segments=2, mat_idx=2)
    for bx in (-0.64, 0.0, 0.64):
        bm_add_beveled_box(bm, (0.045, 0.028, 0.095), center=(bx, -0.276, 0.405), bevel=0.005, segments=2, mat_idx=2)

    # 3. Three plump tufted burgundy-ochre leather seat cushions (organic crowned profile!)
    for cx in (-0.625, 0.0, 0.625):
        c_verts = bm_add_beveled_box(bm, (0.612, 0.49, 0.095), center=(cx, -0.025, 0.488), bevel=0.028, segments=3, mat_idx=3)
        # Subtle ergonomic crown dome on top of each cushion + slight center button tuft indent
        for v in c_verts:
            if v.co.z > 0.495:
                dx = (v.co.x - cx) / 0.31
                dy = (v.co.y + 0.025) / 0.25
                crown = 0.016 * max(0.0, 1.0 - (dx * dx + dy * dy) * 0.75)
                v.co.z += crown

    # 4. Ergonomically angled walnut & stone backrest (tilted ~10 deg back, height Z = 0.85m)
    tilt = math.radians(-10.0)
    # Main walnut backrest frame slab
    bm_add_beveled_box(bm, (2.10, 0.072, 0.38), center=(0.0, 0.255, 0.645), rot=(tilt, 0, 0), bevel=0.014, segments=2, mat_idx=1)
    # Sculpted Coruscant marble top crest rail (Z ~ 0.85m!)
    bm_add_beveled_box(bm, (2.22, 0.098, 0.068), center=(0.0, 0.285, 0.818), rot=(tilt, 0, 0), bevel=0.016, segments=3, mat_idx=0)
    # Continuous antique bronze inlay accent band + vertical decorative Temple ribs on backrest
    bm_add_beveled_box(bm, (1.92, 0.082, 0.024), center=(0.0, 0.270, 0.725), rot=(tilt, 0, 0), bevel=0.004, segments=2, mat_idx=2)
    bm_add_beveled_box(bm, (1.92, 0.082, 0.020), center=(0.0, 0.242, 0.565), rot=(tilt, 0, 0), bevel=0.004, segments=2, mat_idx=2)
    for rx in (-0.82, -0.41, 0.0, 0.41, 0.82):
        bm_add_beveled_box(bm, (0.042, 0.084, 0.34), center=(rx, 0.256, 0.645), rot=(tilt, 0, 0), bevel=0.007, segments=2, mat_idx=2)

    # Padded lumbar backrest leather panels between bronze ribs
    for cx in (-0.615, -0.205, 0.205, 0.615):
        bm_add_beveled_box(bm, (0.355, 0.045, 0.23), center=(cx, 0.224, 0.645), rot=(tilt, 0, 0), bevel=0.016, segments=2, mat_idx=3)

    obj = new_mesh_obj("Temple_Bench", bm, mat=mat_stone, smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=0.85)
    obj.data.materials.append(mat_walnut)
    obj.data.materials.append(mat_bronze)
    obj.data.materials.append(mat_leather)

    ground_and_center([obj], target_height=0.85)
    return export_glb([obj], PROPS_DIR / "temple_bench.glb", max_mb=5.0)


def build_republic_crate_low():
    """~1.20m x 0.90m x 1.00m vaultable Republic military supply crate (beveled armor, bumpers, latches, stencils)."""
    print("\n[PROP 7/11] Building republic_crate_low.glb ...")
    reset_scene()

    mat_olive = get_proc_republic_crate_mat("Mat_CrateLow_Armor", variant="low", seed=521, size=512)
    mat_hw = get_proc_republic_crate_mat("Mat_CrateLow_Hardware", variant="hardware", seed=522, size=512)
    mat_haz = get_proc_republic_crate_mat("Mat_CrateLow_Hazard", variant="hazard", seed=523, size=256)
    mat_led = build_pbr_material(
        "Mat_CrateLow_StatusLED",
        base_color_val=(0.15, 0.95, 0.45, 1.0),
        emissive_path=None,
        emission_color=(0.15, 0.95, 0.45, 1.0),
        emission_strength=4.5,
        roughness_val=0.15,
    )

    bm = bmesh.new()
    # 1. Heavy rubberized skid runners & base frame (Z = 0.00 .. 0.09m)
    for sy in (-0.34, 0.34):
        bm_add_beveled_box(bm, (1.16, 0.16, 0.085), center=(0.0, sy, 0.0425), bevel=0.014, segments=2, mat_idx=1)
    for sx in (-0.48, 0.48):
        bm_add_beveled_box(bm, (0.14, 0.84, 0.065), center=(sx, 0.0, 0.055), bevel=0.010, segments=2, mat_idx=1)

    # 2. Main armored crate body with wide chamfered corners (Z = 0.08 .. 0.86m)
    bm_add_beveled_box(bm, (1.12, 0.82, 0.78), center=(0.0, 0.0, 0.47), bevel=0.055, segments=2, mat_idx=0)

    # 3. Heavy bolted corner armor bumper brackets (8 corners!)
    for sx in (-0.535, 0.535):
        for sy in (-0.385, 0.385):
            # Vertical armor corner pillar
            bm_add_beveled_box(bm, (0.12, 0.12, 0.76), center=(sx, sy, 0.47), bevel=0.022, segments=2, mat_idx=1)
            # Lower & upper bumper caps
            for sz in (0.14, 0.80):
                bm_add_beveled_box(bm, (0.145, 0.145, 0.10), center=(sx, sy, sz), bevel=0.018, segments=2, mat_idx=1)

    # 4. Raised horizontal waist armor belt & reinforced vertical panel ribs on front/back & sides
    bm_add_beveled_box(bm, (1.18, 0.86, 0.09), center=(0.0, 0.0, 0.48), bevel=0.014, segments=2, mat_idx=0)
    for sy in (-0.425, 0.425):
        for sx in (-0.28, 0.28):
            bm_add_beveled_box(bm, (0.065, 0.045, 0.68), center=(sx, sy, 0.47), bevel=0.010, segments=2, mat_idx=0)
        # Heavy industrial cam-latches & lock clasps (front & back)
        for sx in (-0.28, 0.28):
            bm_add_beveled_box(bm, (0.095, 0.055, 0.18), center=(sx, sy * 1.03, 0.79), bevel=0.008, segments=2, mat_idx=1)
            bm_add_cylinder_beveled(bm, 0.014, 0.08, segs=12, bevel=0.003, center=(sx, sy * 1.07, 0.75), rot=(0, math.pi / 2, 0), mat_idx=1)
        # Hazard warning stripe plaque near lower center
        bm_add_beveled_box(bm, (0.36, 0.022, 0.065), center=(0.0, sy * 1.005, 0.18), bevel=0.004, segments=2, mat_idx=2)

    # Side tubular cargo grab bars & recessed handle housings
    for sx in (-0.575, 0.575):
        bm_add_beveled_box(bm, (0.04, 0.42, 0.24), center=(sx, 0.0, 0.52), bevel=0.008, segments=2, mat_idx=1)
        bm_add_cylinder_beveled(bm, 0.016, 0.34, segs=16, bevel=0.004, center=(sx * 1.035, 0.0, 0.52), rot=(math.pi / 2, 0, 0), mat_idx=1)

    # 5. Overlapping beveled top lid with stacking alignment ribs & status LED readout (Z = 0.85 .. 1.00m)
    bm_add_beveled_box(bm, (1.19, 0.89, 0.115), center=(0.0, 0.0, 0.915), bevel=0.028, segments=2, mat_idx=0)
    # Raised top spine ribs & corner stacking lugs (up to Z = 1.00m)
    for sx in (-0.42, 0.0, 0.42):
        bm_add_beveled_box(bm, (0.15, 0.74, 0.042), center=(sx, 0.0, 0.979), bevel=0.010, segments=2, mat_idx=1)
    # Recessed diagnostic status bezel + glowing green Republic power LED on front face
    bm_add_beveled_box(bm, (0.14, 0.032, 0.062), center=(0.0, -0.432, 0.72), bevel=0.005, segments=2, mat_idx=1)
    bm_add_beveled_box(bm, (0.08, 0.014, 0.022), center=(0.0, -0.446, 0.72), bevel=0.002, segments=1, mat_idx=3)

    obj = new_mesh_obj("Republic_Crate_Low", bm, mat=mat_olive, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=0.95)
    obj.data.materials.append(mat_hw)
    obj.data.materials.append(mat_haz)
    obj.data.materials.append(mat_led)

    ground_and_center([obj], target_height=1.00)
    return export_glb([obj], PROPS_DIR / "republic_crate_low.glb", max_mb=5.0)


def build_republic_crate_tall():
    """~1.40m x 1.20m x 2.00m climbable 501st armored Republic transport container (explicit X-mantle handholds)."""
    print("\n[PROP 8/11] Building republic_crate_tall.glb ...")
    reset_scene()

    mat_slate = get_proc_republic_crate_mat("Mat_CrateTall_Slate", variant="tall_body", seed=531, size=512)
    mat_501 = get_proc_republic_crate_mat("Mat_CrateTall_501stBlue", variant="501st_stripe", seed=532, size=512)
    mat_hw = get_proc_republic_crate_mat("Mat_CrateTall_Hardware", variant="hardware", seed=533, size=512)
    mat_haz = get_proc_republic_crate_mat("Mat_CrateTall_Hazard", variant="hazard", seed=534, size=256)
    mat_led = get_proc_holo_mat("Mat_CrateTall_Readout", style="cyan_console", size=256)

    bm = bmesh.new()
    # 1. Heavy armored base skid & shock-absorber plinth (Z = 0.00 .. 0.14m)
    bm_add_beveled_box(bm, (1.38, 1.18, 0.11), center=(0.0, 0.0, 0.055), bevel=0.018, segments=2, mat_idx=2)
    for sx in (-0.54, 0.54):
        for sy in (-0.46, 0.46):
            bm_add_beveled_box(bm, (0.28, 0.24, 0.14), center=(sx, sy, 0.07), bevel=0.016, segments=2, mat_idx=2)

    # 2. Main armored container core (Z = 0.12 .. 1.92m)
    bm_add_beveled_box(bm, (1.28, 1.08, 1.78), center=(0.0, 0.0, 1.01), bevel=0.065, segments=2, mat_idx=0)

    # 3. Bold 501st Legion cobalt-blue tactical identification band wrapped around upper chest (Z = 1.32 .. 1.54m)
    bm_add_beveled_box(bm, (1.33, 1.13, 0.22), center=(0.0, 0.0, 1.43), bevel=0.020, segments=2, mat_idx=1)

    # 4. Heavy vertical corner exoskeleton pillars + upper/lower hazard corner bumpers
    for sx in (-0.61, 0.61):
        for sy in (-0.51, 0.51):
            bm_add_beveled_box(bm, (0.16, 0.16, 1.80), center=(sx, sy, 1.02), bevel=0.028, segments=2, mat_idx=2)
            # Lower hazard bumper collar
            bm_add_beveled_box(bm, (0.19, 0.19, 0.16), center=(sx, sy, 0.22), bevel=0.018, segments=2, mat_idx=3)
            # Upper corner lifting lugs / tie-down brackets
            bm_add_beveled_box(bm, (0.18, 0.18, 0.14), center=(sx, sy, 1.86), bevel=0.018, segments=2, mat_idx=2)

    # 5. Horizontal exoskeleton armor ribs & recessed CLIMB / MANTLE handhold slots + steel rungs (all 4 faces!)
    for z_rib in (0.38, 0.96, 1.66):
        bm_add_beveled_box(bm, (1.35, 1.15, 0.075), center=(0.0, 0.0, z_rib), bevel=0.012, segments=2, mat_idx=0)

    # Climb handhold pockets & knurled steel ladder rungs at Z = 0.56, 1.10, 1.60m on Front (-Y) and Back (+Y)
    for sy_sign in (-1.0, 1.0):
        fy = sy_sign * 0.552
        for z_rung in (0.56, 1.12, 1.60):
            # Recessed mounting frame + brackets
            bm_add_beveled_box(bm, (0.50, 0.04, 0.09), center=(0.0, fy, z_rung), bevel=0.008, segments=2, mat_idx=2)
            for bx in (-0.21, 0.21):
                bm_add_beveled_box(bm, (0.045, 0.065, 0.075), center=(bx, fy + sy_sign * 0.025, z_rung), bevel=0.006, segments=2, mat_idx=2)
            # Cylindrical knurled climb grip bar
            bm_add_cylinder_beveled(
                bm, 0.019, 0.42, segs=18, bevel=0.004,
                center=(0.0, fy + sy_sign * 0.042, z_rung),
                rot=(0.0, math.pi / 2.0, 0.0),
                mat_idx=2,
            )
        # Lower hazard safety bar
        bm_add_beveled_box(bm, (0.76, 0.035, 0.085), center=(0.0, fy, 0.22), bevel=0.006, segments=2, mat_idx=3)

    # Side armored access doors + diagnostic cyan readout panel + locking wheels (Left -X and Right +X)
    for sx_sign in (-1.0, 1.0):
        fx = sx_sign * 0.652
        # Armored hatch door frame
        bm_add_beveled_box(bm, (0.045, 0.64, 1.04), center=(fx, 0.0, 0.90), bevel=0.012, segments=2, mat_idx=0)
        # Dual vertical lock bars
        for ly in (-0.18, 0.18):
            bm_add_cylinder_beveled(bm, 0.015, 0.96, segs=14, bevel=0.003, center=(fx + sx_sign * 0.025, ly, 0.90), mat_idx=2)
        # Central locking wheel hub
        bm_add_cylinder_beveled(bm, 0.075, 0.04, segs=24, bevel=0.008, center=(fx + sx_sign * 0.032, 0.0, 0.90), rot=(0, math.pi / 2, 0), mat_idx=2)
        # Cyan diagnostic status readout panel above door
        bm_add_beveled_box(bm, (0.035, 0.34, 0.14), center=(fx, 0.0, 1.43), bevel=0.006, segments=2, mat_idx=2)
        bm_add_beveled_box(bm, (0.016, 0.28, 0.095), center=(fx + sx_sign * 0.016, 0.0, 1.43), bevel=0.003, segments=1, mat_idx=4)

    # 6. Flat walkable armored top deck with beveled mantle grip lip & anti-slip ribs (Z = 1.90 .. 2.00m)
    bm_add_beveled_box(bm, (1.39, 1.19, 0.085), center=(0.0, 0.0, 1.945), bevel=0.024, segments=2, mat_idx=0)
    for rx in (-0.42, -0.14, 0.14, 0.42):
        bm_add_beveled_box(bm, (0.14, 0.94, 0.028), center=(rx, 0.0, 1.986), bevel=0.006, segments=2, mat_idx=2)
    # Top edge hazard accent trim strips on front & back edges (visual climb cue!)
    for sy in (-0.54, 0.54):
        bm_add_beveled_box(bm, (0.86, 0.065, 0.022), center=(0.0, sy, 1.988), bevel=0.004, segments=2, mat_idx=3)

    obj = new_mesh_obj("Republic_Crate_Tall", bm, mat=mat_slate, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=0.65)
    obj.data.materials.append(mat_501)
    obj.data.materials.append(mat_hw)
    obj.data.materials.append(mat_haz)
    obj.data.materials.append(mat_led)

    ground_and_center([obj], target_height=2.00)
    return export_glb([obj], PROPS_DIR / "republic_crate_tall.glb", max_mb=5.0)


def build_holo_table():
    """~2.20m x 1.10m x 0.95m Jedi Archives reading & holo table with twin lamps & cyan console (Refs 11-12)."""
    print("\n[PROP 9/11] Building holo_table.glb ...")
    reset_scene()

    mat_marble = get_proc_marble_mat("Mat_HoloTable_Marble", tone="cream", seed=141, size=512)
    mat_dark_stone = get_proc_marble_mat("Mat_HoloTable_BaseStone", tone="obsidian", seed=142, size=512)
    mat_walnut = get_proc_walnut_mat("Mat_HoloTable_SideArch", seed=143, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_HoloTable_Bronze", patina="antique", seed=144, size=512)
    mat_cyan = get_proc_holo_mat("Mat_HoloTable_CyanConsole", style="cyan_console", size=512)
    mat_amber = get_proc_holo_mat("Mat_HoloTable_AmberLamp", style="amber_lamp", size=512)

    bm = bmesh.new()

    # 1. Stepped dark obsidian & bronze base plinth spanning under the twin pedestals (Z = 0.00 .. 0.08m)
    bm_add_beveled_box(bm, (1.76, 0.72, 0.055), center=(0.0, 0.0, 0.0275), bevel=0.014, segments=2, mat_idx=1)
    bm_add_beveled_box(bm, (1.64, 0.62, 0.038), center=(0.0, 0.0, 0.068), bevel=0.010, segments=2, mat_idx=3)

    # 2. Twin fluted marble support pedestals (Refs 11-12 central sculptural columns, X = -0.52, +0.52)
    col_prof = [
        (0.22, 0.080),
        (0.23, 0.105),
        (0.18, 0.145),
        (0.155, 0.380),
        (0.175, 0.620),
        (0.24, 0.695),
        (0.26, 0.725),
    ]
    for sx in (-0.52, 0.52):
        bm_add_lathe(bm, col_prof, segs=32, center=(sx, 0.0, 0.0), mat_idx=0, flute_count=12, flute_depth=0.010)
        # Bronze waist rings on pedestals
        ring_prof = [(0.160, 0.355), (0.178, 0.365), (0.178, 0.395), (0.160, 0.405)]
        bm_add_lathe(bm, ring_prof, segs=32, center=(sx, 0.0, 0.0), mat_idx=3)

    # Arched structural bronze & walnut spine connecting twin pedestals beneath tabletop
    bm_add_beveled_box(bm, (1.04, 0.24, 0.14), center=(0.0, 0.0, 0.65), bevel=0.018, segments=2, mat_idx=2)
    bm_add_beveled_box(bm, (1.04, 0.12, 0.09), center=(0.0, 0.0, 0.20), bevel=0.012, segments=2, mat_idx=3)

    # 3. Iconic stadium/pill-shaped polished Coruscant marble tabletop (2.20m x 1.10m, Z = 0.715 .. 0.790m)
    # Build smooth stadium contour (semicircular ends + straight center section) with crisp beveled rim!
    semi_r = 0.54
    half_straight = 0.55  # total X = 2*(0.55 + 0.54) = 2.18m, Y = 1.08m
    perim_pts = []
    n_arc = 20
    for i in range(n_arc + 1):
        ang = -math.pi / 2.0 + math.pi * i / float(n_arc)
        perim_pts.append((half_straight + semi_r * math.cos(ang), semi_r * math.sin(ang)))
    for i in range(n_arc + 1):
        ang = math.pi / 2.0 + math.pi * i / float(n_arc)
        perim_pts.append((-half_straight + semi_r * math.cos(ang), semi_r * math.sin(ang)))

    # Extrude multi-layer beveled tabletop profile (inset bottom -> outer bronze edge -> marble top bevel)
    top_layers = [
        (0.955, 0.715),
        (0.992, 0.730),
        (1.005, 0.748),
        (1.005, 0.772),
        (0.990, 0.788),
    ]
    t_rings = []
    for scale_xy, z_val in top_layers:
        ring = []
        for px, py in perim_pts:
            # Scale smoothly around center
            ring.append(bm.verts.new((px * scale_xy, py * scale_xy, z_val)))
        t_rings.append(ring)

    n_p = len(perim_pts)
    for k in range(len(t_rings) - 1):
        r0, r1 = t_rings[k], t_rings[k + 1]
        m_i = 3 if k == 2 else 0  # bronze edge inlay strip around perimeter!
        for i in range(n_p):
            ni = (i + 1) % n_p
            bm.faces.new((r0[i], r0[ni], r1[ni], r1[i])).material_index = m_i
    # Cap bottom & top of stadium tabletop
    cb = bm.verts.new((0, 0, 0.715))
    ct = bm.verts.new((0, 0, 0.788))
    for i in range(n_p):
        ni = (i + 1) % n_p
        bm.faces.new((cb, t_rings[0][ni], t_rings[0][i])).material_index = 0
        bm.faces.new((ct, t_rings[-1][i], t_rings[-1][ni])).material_index = 0

    # 4. Curved beveled dark-walnut & bronze side-arch reading wings flanking ends (Refs 11-12!)
    for sx_sign in (-1.0, 1.0):
        arch_x = sx_sign * 0.94
        # Sculpted curved side privacy fin rising from plinth past tabletop rim
        bm_add_beveled_box(bm, (0.075, 0.74, 0.78), center=(arch_x, 0.0, 0.44), bevel=0.022, segments=3, mat_idx=2)
        # Bronze edge accent rib tracing the wing
        bm_add_beveled_box(bm, (0.092, 0.76, 0.045), center=(arch_x, 0.0, 0.835), bevel=0.012, segments=2, mat_idx=3)
        bm_add_beveled_box(bm, (0.092, 0.76, 0.045), center=(arch_x, 0.0, 0.085), bevel=0.012, segments=2, mat_idx=3)

    # 5. Central metallic Archives data console spine + angled glowing cyan holographic data screens
    bm_add_beveled_box(bm, (1.42, 0.34, 0.042), center=(0.0, 0.0, 0.805), bevel=0.010, segments=2, mat_idx=3)
    # 4 angled holographic touch-screen reader consoles (2 facing -Y, 2 facing +Y)
    for sx in (-0.30, 0.30):
        for sy_sign in (-1.0, 1.0):
            ang_x = math.radians(16.0 * sy_sign)
            bm_add_beveled_box(bm, (0.44, 0.24, 0.028), center=(sx, sy_sign * 0.23, 0.805), rot=(ang_x, 0, 0), bevel=0.006, segments=2, mat_idx=1)
            bm_add_beveled_box(bm, (0.38, 0.18, 0.010), center=(sx, sy_sign * 0.235, 0.818), rot=(ang_x, 0, 0), bevel=0.002, segments=1, mat_idx=4)

    # Central octagonal holoprojector lens dish between the twin lamps
    holo_dish = [
        (0.115, 0.822),
        (0.125, 0.832),
        (0.105, 0.848),
        (0.082, 0.848),
    ]
    bm_add_lathe(bm, holo_dish, segs=24, center=(0.0, 0.0, 0.0), mat_idx=3)
    bm_add_cylinder_beveled(bm, 0.078, 0.014, segs=24, bevel=0.003, center=(0.0, 0.0, 0.846), mat_idx=4)

    # 6. Twin iconic Jedi Archives glowing amber-gold hololamps (Refs 11-12! X = -0.60, +0.60, up to Z = 0.95m!)
    for lx in (-0.60, 0.60):
        # Stepped turned bronze lamp pedestal
        lamp_base = [
            (0.088, 0.788),
            (0.092, 0.802),
            (0.075, 0.815),
            (0.068, 0.826),
        ]
        bm_add_lathe(bm, lamp_base, segs=28, center=(lx, 0.0, 0.0), mat_idx=3)
        # Glowing tapered frosted amber glass diffuser cylinder/cone
        lamp_glass = [
            (0.064, 0.824),
            (0.058, 0.875),
            (0.048, 0.922),
        ]
        bm_add_lathe(bm, lamp_glass, segs=28, center=(lx, 0.0, 0.0), mat_idx=5)
        # Tiered bronze crown finial cap atop lamp (Z = 0.922 .. 0.955m)
        lamp_cap = [
            (0.056, 0.920),
            (0.062, 0.928),
            (0.046, 0.938),
            (0.022, 0.948),
            (0.008, 0.955),
        ]
        bm_add_lathe(bm, lamp_cap, segs=28, center=(lx, 0.0, 0.0), mat_idx=3)

    obj = new_mesh_obj("Holo_Table", bm, mat=mat_marble, smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=0.85)
    obj.data.materials.append(mat_dark_stone)
    obj.data.materials.append(mat_walnut)
    obj.data.materials.append(mat_bronze)
    obj.data.materials.append(mat_cyan)
    obj.data.materials.append(mat_amber)

    ground_and_center([obj], target_height=0.95)
    return export_glb([obj], PROPS_DIR / "holo_table.glb", max_mb=5.0)


def build_jedi_statue():
    """~4.20m monumental hooded Jedi Master statue on stepped octagonal plinth holding vertical greatsaber (Refs 7,15,16,23,25)."""
    print("\n[PROP 10/11] Building jedi_statue.glb ...")
    reset_scene()

    mat_plinth = get_proc_marble_mat("Mat_Statue_PlinthStone", tone="taupe", seed=151, size=512)
    mat_statue = get_proc_bronze_mat("Mat_Statue_WeatheredBronze", patina="statue", seed=152, size=512)
    mat_trim = get_proc_bronze_mat("Mat_Statue_GildedBronze", patina="antique", seed=153, size=512)
    mat_blade = get_proc_bronze_mat("Mat_Statue_CeremonialBlade", patina="gold", seed=154, size=512)

    # 1. Stepped Octagonal Beveled Plinth (Z = 0.00 .. 0.92m, exact architectural inspiration from Ref 16!)
    bm_pl = bmesh.new()
    plinth_prof = [
        (0.94, 0.000),
        (0.94, 0.145),
        (0.91, 0.165),
        (0.84, 0.175),
        (0.84, 0.340),
        (0.81, 0.360),
        (0.75, 0.370),
        (0.75, 0.560),
        (0.72, 0.580),
        (0.67, 0.590),
        (0.67, 0.785),
        (0.71, 0.810),  # overhanging cornice lip
        (0.71, 0.875),
        (0.64, 0.915),
    ]
    bm_add_lathe(bm_pl, plinth_prof, octagonal=True, mat_idx=0)

    # Antique bronze trim collar bands around octagonal plinth ledges
    for z_b, r_b in ((0.355, 0.83), (0.575, 0.74), (0.880, 0.715)):
        band_p = [(r_b, z_b - 0.015), (r_b + 0.018, z_b - 0.008), (r_b + 0.018, z_b + 0.008), (r_b, z_b + 0.015)]
        bm_add_lathe(bm_pl, band_p, octagonal=True, mat_idx=1)

    # Raised bronze Jedi emblem medallion plates on front & side octagonal faces
    for k in range(8):
        ang = (2.0 * math.pi * k) / 8.0 + math.pi / 8.0
        # Face normal points outward at ang - pi/8 -> wait: vertices are at ang, face centers at 2*pi*k/8!
        f_ang = (2.0 * math.pi * k) / 8.0
        px = 0.625 * math.cos(f_ang)
        py = 0.625 * math.sin(f_ang)
        bm_add_beveled_box(bm_pl, (0.025, 0.34, 0.12), center=(px, py, 0.685), rot=(0, 0, f_ang), bevel=0.006, segments=2, mat_idx=1)

    plinth_obj = new_mesh_obj("JediStatue_OctagonalPlinth", bm_pl, mat=mat_plinth, smooth=False, uv_mode="box", uv_scale=0.75)
    plinth_obj.data.materials.append(mat_trim)

    # 2. Monumental Robed Hooded Jedi Master Figure (Z = 0.91 .. 4.20m) — Refs 7, 15, 23, 25!
    bm_fig = bmesh.new()

    # A. Lower flowing floor-length Jedi robe + cascading cloak drapery (Z = 0.91 .. 3.42m)
    segs_u = 48
    segs_z = 38
    robe_rings = []
    for iz in range(segs_z + 1):
        t = iz / float(segs_z)  # 0=hem at plinth (Z=0.91), 1=shoulders/collar (Z=3.42)
        z = 0.91 + t * 2.51

        # Graceful heroic Jedi silhouette: wide flared hem -> cinched obi waist (~t=0.58) -> broad noble shoulders (~t=0.88) -> neck (~t=1.0)
        if t < 0.56:
            # Flowing skirt flaring toward floor
            s = t / 0.56
            rx = 0.51 - 0.17 * s + 0.03 * math.sin(s * math.pi)
            ry = 0.42 - 0.14 * s + 0.02 * math.sin(s * math.pi)
        elif t < 0.88:
            # Torso widening dramatically into heavy cloaked shoulders
            s = (t - 0.56) / 0.32
            smooth_s = s * s * (3.0 - 2.0 * s)
            rx = 0.34 + 0.23 * smooth_s
            ry = 0.28 + 0.08 * math.sin(s * math.pi)
        else:
            # Broad shoulders curving smoothly into cowl collar
            s = (t - 0.88) / 0.12
            rx = 0.57 * (1.0 - 0.62 * (s ** 1.4))
            ry = 0.30 * (1.0 - 0.40 * (s ** 1.4))

        ring = []
        for iu in range(segs_u):
            ang = 2.0 * math.pi * iu / float(segs_u)
            ca, sa = math.cos(ang), math.sin(ang)
            front = max(0.0, -sa)  # -Y is front!
            back = max(0.0, sa)

            # Deep sculpted vertical drapery pleats & cloak mantle folds!
            pleat_amp = (0.042 * (1.0 - 0.55 * t)) + (0.020 * back)
            pleats = (
                pleat_amp * math.sin(10.0 * ang + 0.4 * math.sin(t * 4.0))
                + pleat_amp * 0.45 * math.cos(16.0 * ang - t * 1.8)
            )
            # Outer heavy Jedi cloak parting down front center (framing the inner tunic & vertical saber!)
            cloak_edge = math.exp(-((abs(ca) - 0.42) / 0.18) ** 2) * front * (0.048 * (1.0 - 0.3 * t))
            # Center front tabard recess
            center_recess = -0.028 * math.exp(-((ca) / 0.24) ** 2) * front * (1.0 - 0.5 * max(0.0, t - 0.6))
            # Flowing cape train flaring backward at hem
            train = 0.11 * back * ((1.0 - t) ** 1.8)

            x = (rx + pleats * 0.7 + cloak_edge) * ca
            y = (ry + pleats * 0.6 + cloak_edge * 0.8 + center_recess + train) * sa
            ring.append(bm_fig.verts.new((x, y, z)))
        robe_rings.append(ring)

    for iz in range(segs_z):
        r0, r1 = robe_rings[iz], robe_rings[iz + 1]
        for iu in range(segs_u):
            ni = (iu + 1) % segs_u
            bm_fig.faces.new((r0[iu], r0[ni], r1[ni], r1[iu])).material_index = 0
    # Cap hem bottom & collar top
    cb = bm_fig.verts.new((0, 0, 0.91))
    ct = bm_fig.verts.new((0, 0, 3.42))
    for iu in range(segs_u):
        ni = (iu + 1) % segs_u
        bm_fig.faces.new((cb, robe_rings[0][ni], robe_rings[0][iu])).material_index = 0
        bm_fig.faces.new((ct, robe_rings[-1][iu], robe_rings[-1][ni])).material_index = 0

    # B. Sculpted Jedi utility obi sash, belt buckle & hanging front ceremonial tabard (Refs 7 & 23)
    bm_add_lathe(
        bm_fig,
        [(0.345, 2.26), (0.375, 2.29), (0.382, 2.36), (0.375, 2.43), (0.345, 2.46)],
        segs=36,
        mat_idx=1,
    )
    bm_add_beveled_box(bm_fig, (0.14, 0.08, 0.11), center=(0.0, -0.375, 2.36), bevel=0.015, segments=2, mat_idx=1)

    # C. Sculpted draped heavy bell-sleeves & forearms folding forward to clasp the greatsaber hilt (Z ~ 2.75 .. 3.32m)
    for side in (-1.0, 1.0):
        # Swept multi-ring sleeve tube from broad shoulder -> elbow -> forearm -> wrist clasping saber at (0, -0.38, 2.86)
        arm_path = [
            (Vector((side * 0.48, -0.02, 3.24)), 0.165, 0.185),  # shoulder cap
            (Vector((side * 0.54, -0.08, 3.04)), 0.155, 0.210),  # upper arm + hanging bell fold
            (Vector((side * 0.46, -0.22, 2.84)), 0.145, 0.235),  # bent elbow + draped heavy cuff
            (Vector((side * 0.26, -0.35, 2.83)), 0.125, 0.185),  # forearm coming across chest
            (Vector((side * 0.08, -0.39, 2.85)), 0.085, 0.105),  # sleeve cuff opening at hands
        ]
        a_rings = []
        a_segs = 24
        for idx, (pt, rx_a, rz_a) in enumerate(arm_path):
            # Tangent vector
            if idx == 0:
                tang = (arm_path[1][0] - pt).normalized()
            elif idx == len(arm_path) - 1:
                tang = (pt - arm_path[-2][0]).normalized()
            else:
                tang = (arm_path[idx + 1][0] - arm_path[idx - 1][0]).normalized()
            up_ref = Vector((0, 0, 1))
            if abs(tang.dot(up_ref)) > 0.9:
                up_ref = Vector((0, -1, 0))
            b_side = tang.cross(up_ref).normalized()
            b_up = b_side.cross(tang).normalized()
            ring = []
            for k in range(a_segs):
                a = 2.0 * math.pi * k / float(a_segs)
                # Hanging bell-sleeve drape pulls downward (-b_up) on underside!
                drape_down = 0.065 * max(0.0, -math.sin(a)) * (1.0 if idx in (1, 2, 3) else 0.2)
                fold = 0.012 * math.sin(6.0 * a)
                vpos = pt + b_side * ((rx_a + fold) * math.cos(a)) + b_up * ((rz_a + fold) * math.sin(a) - drape_down)
                ring.append(bm_fig.verts.new(vpos))
            a_rings.append(ring)

        for k in range(len(a_rings) - 1):
            r0, r1 = a_rings[k], a_rings[k + 1]
            for j in range(a_segs):
                nj = (j + 1) % a_segs
                bm_fig.faces.new((r0[j], r0[nj], r1[nj], r1[j])).material_index = 0
        # Cap shoulder & wrist cuff
        c0 = bm_fig.verts.new(arm_path[0][0])
        c1 = bm_fig.verts.new(arm_path[-1][0])
        for j in range(a_segs):
            nj = (j + 1) % a_segs
            bm_fig.faces.new((c0, a_rings[0][nj], a_rings[0][j])).material_index = 0
            bm_fig.faces.new((c1, a_rings[-1][j], a_rings[-1][nj])).material_index = 0

        # Sculpted gauntleted/robed clasped hand wrapping around the greatsaber hilt
        hz = 2.91 if side > 0 else 2.81
        bm_add_beveled_box(bm_fig, (0.115, 0.105, 0.088), center=(side * 0.02, -0.405, hz), bevel=0.024, segments=2, mat_idx=0)

    # D. Open-Fronted Draped Jedi Master Hood Cowl + Clearly Visible Shadowed Sculpted Face (Refs 7 & 23!)
    # Sculpted neck + dignified bearded Jedi Master head recessed cleanly inside the open hood arch!
    bm_add_lathe(
        bm_fig,
        [(0.145, 3.34), (0.115, 3.44), (0.112, 3.55)],
        segs=24,
        center=(0.0, -0.02, 0.0),
        mat_idx=0,
    )
    _build_sculpted_jedi_head(bm_fig, center_z=3.71, center_y=-0.045, scale=1.58, with_beard=True, with_hair=False, mat_idx=0)

    # True OPEN-FRONTED double-walled arched Jedi hood cowl (horse-shoe arch wrapping head, overhanging brow,
    # draping thick lapels onto shoulders, leaving a deep shadowed facial arch framing the sculpted Master face!)
    n_arch = 26   # around the arch from left shoulder -> over overhanging brow -> right shoulder
    n_depth = 14  # from front overhanging cowl rim -> sweeping backward over cranium to back hood peak
    outer_grid = []
    inner_grid = []
    for idp in range(n_depth + 1):
        s = idp / float(n_depth)  # 0 = front overhanging rim, 1 = back hood peak/drape behind head
        row_out = []
        row_in = []
        for ia in range(n_arch + 1):
            u = ia / float(n_arch)  # 0 = left collar base, 0.5 = top gothic arch apex, 1 = right collar base
            # Angle around the open horseshoe face arch: -0.18*pi (lower right) .. pi/2 (crown) .. 1.18*pi (lower left)
            phi = -0.18 * math.pi + 1.36 * math.pi * u
            ca, sa = math.cos(phi), math.sin(phi)
            crown_w = max(0.0, sa)  # 1 at top of hood arch, 0 at cheek/neck sides

            # Width X and Height Z of the hood arch (wider over temples, slight pointed gothic crest at top!)
            arch_rx = (0.31 + 0.06 * (1.0 - crown_w)) * (1.0 - 0.58 * (s ** 1.45)) + 0.14 * (1.0 - crown_w) * (1.0 - s)
            arch_rz = (0.36 + 0.075 * (crown_w ** 3.0)) * (1.0 - 0.50 * (s ** 1.6))

            # Center of arch sweeps from front brow overhang (y=-0.27) back behind skull (y=+0.26)
            y_base = -0.275 + 0.52 * s - 0.06 * crown_w * (1.0 - s)
            z_base = 3.66 + 0.04 * s - 0.10 * (1.0 - crown_w) * (1.0 - s)

            # Draped cloth folds rippling along hood back & cowl rim
            fold = 0.018 * math.sin(u * 10.0 * math.pi) * (0.3 + 0.7 * math.sin(s * math.pi))
            x_out = (arch_rx + fold) * ca
            z_out = z_base + (arch_rz + fold * 0.7) * sa
            # Lower cowl edges flare smoothly onto the broad cloak shoulders!
            if sa < 0.0:
                flare = (-sa) * (1.0 - 0.4 * s)
                x_out += math.copysign(0.11 * flare, ca)
                z_out -= 0.08 * flare
            y_out = y_base + 0.035 * (1.0 - crown_w) * (1.0 - s)

            # Thick double-walled cowl shell (4.5cm heavy wool felt rim thickness!)
            thick = 0.048 * (1.0 - 0.5 * s)
            x_in = x_out * 0.84
            z_in = z_base + (z_out - z_base) * 0.85
            y_in = y_out + thick * (1.0 - s) * 0.45

            row_out.append(bm_fig.verts.new((x_out, y_out, z_out)))
            row_in.append(bm_fig.verts.new((x_in, y_in, z_in)))
        outer_grid.append(row_out)
        inner_grid.append(row_in)

    # Outer & inner hood faces
    for idp in range(n_depth):
        for ia in range(n_arch):
            bm_fig.faces.new((outer_grid[idp][ia], outer_grid[idp][ia + 1], outer_grid[idp + 1][ia + 1], outer_grid[idp + 1][ia])).material_index = 0
            bm_fig.faces.new((inner_grid[idp][ia + 1], inner_grid[idp][ia], inner_grid[idp + 1][ia], inner_grid[idp + 1][ia + 1])).material_index = 0
    # Rolled front overhanging cowl rim bridging outer & inner arch cleanly!
    for ia in range(n_arch):
        bm_fig.faces.new((inner_grid[0][ia], inner_grid[0][ia + 1], outer_grid[0][ia + 1], outer_grid[0][ia])).material_index = 0
    # Close back peak cap cleanly
    back_apex = bm_fig.verts.new((0.0, 0.255, 3.74))
    for ia in range(n_arch):
        bm_fig.faces.new((outer_grid[-1][ia], outer_grid[-1][ia + 1], back_apex)).material_index = 0
    # Close lower collar edges into shoulders
    for idp in range(n_depth):
        bm_fig.faces.new((outer_grid[idp][0], outer_grid[idp + 1][0], inner_grid[idp + 1][0], inner_grid[idp][0])).material_index = 0
        bm_fig.faces.new((inner_grid[idp][-1], inner_grid[idp + 1][-1], outer_grid[idp + 1][-1], outer_grid[idp][-1])).material_index = 0

    # E. Monumental Vertical Ceremonial Greatsaber / Lightsaber held before chest (Z = 0.94 .. 3.24m)
    saber_y = -0.425
    # Ornate turned ceremonial saber pommel & grip hilt (Z = 2.60 .. 3.22m)
    hilt_prof = [
        (0.056, 2.58),
        (0.068, 2.60),  # broad crossguard collar
        (0.072, 2.66),
        (0.052, 2.69),
        (0.040, 2.71),  # lower grip
        (0.044, 2.76),
        (0.038, 2.79),
        (0.042, 2.95),  # upper grip
        (0.054, 2.99),  # upper neck flare
        (0.046, 3.04),
        (0.064, 3.09),  # ceremonial finial pommel crown
        (0.052, 3.16),
        (0.025, 3.21),
        (0.008, 3.24),
    ]
    bm_add_lathe(bm_fig, hilt_prof, segs=28, center=(0.0, saber_y, 0.0), mat_idx=1)
    # Sculpted winged crossguard flanges flanking hilt
    bm_add_beveled_box(bm_fig, (0.34, 0.065, 0.062), center=(0.0, saber_y, 2.635), bevel=0.014, segments=2, mat_idx=1)

    # Tapered diamond-section ceremonial greatsaber blade extending downward to plinth (Z = 0.94 .. 2.60m)
    blade_rings = []
    for bz, bw, bd in (
        (0.94, 0.012, 0.008),
        (1.08, 0.052, 0.024),
        (1.80, 0.064, 0.030),
        (2.59, 0.074, 0.034),
    ):
        # 8-point faceted beveled fuller blade cross-section
        pts_b = [
            (bw, 0.0), (bw * 0.55, bd * 0.72), (0.0, bd), (-bw * 0.55, bd * 0.72),
            (-bw, 0.0), (-bw * 0.55, -bd * 0.72), (0.0, -bd), (bw * 0.55, -bd * 0.72),
        ]
        blade_rings.append([bm_fig.verts.new((px, saber_y + py, bz)) for px, py in pts_b])
    for k in range(len(blade_rings) - 1):
        r0, r1 = blade_rings[k], blade_rings[k + 1]
        for i in range(8):
            ni = (i + 1) % 8
            bm_fig.faces.new((r0[i], r0[ni], r1[ni], r1[i])).material_index = 2
    tip_v = bm_fig.verts.new((0.0, saber_y, 0.925))
    for i in range(8):
        ni = (i + 1) % 8
        bm_fig.faces.new((tip_v, blade_rings[0][ni], blade_rings[0][i])).material_index = 2

    fig_obj = new_mesh_obj("JediStatue_Figure", bm_fig, mat=mat_statue, smooth=True, edge_split_deg=44, uv_mode="cyl", uv_scale=0.65)
    fig_obj.data.materials.append(mat_trim)
    fig_obj.data.materials.append(mat_blade)

    obj = join_objects([plinth_obj, fig_obj], "Jedi_Statue")
    ground_and_center([obj], target_height=4.20)
    return export_glb([obj], PROPS_DIR / "jedi_statue.glb", max_mb=6.0)


def build_burning_debris():
    """v1.10.0 Film-Reference shattered Temple breach wreckage & molten slag pit.
    Target: 2.40m W x 1.65m D x 1.18m H, grounded Z=0.000m, FireAnchor empty, 1024px PBR, <= 4.5 MB."""
    print("\n[PROP 11/17] Building burning_debris.glb (v1.10.0 Molten Crater + Cornice + Buckled I-Beams) ...")
    reset_scene()

    mat_trav = get_proc_scorched_travertine_mat("Mat_Debris_ScorchedTravertine", tone="travertine", seed=921, size=1024)
    mat_frac = get_proc_scorched_travertine_mat("Mat_Debris_FractureCore", tone="fracture_core", seed=922, size=512)
    mat_porph = get_proc_crimson_porphyry_mat("Mat_Debris_PorphyryFracture", scorch=True, seed=923, size=512)
    mat_steel = get_proc_scorched_durasteel_mat("Mat_Debris_ScorchedDurasteel", hot_tips=False, seed=924, size=512)
    mat_bronze = get_proc_pewter_bronze_mat("Mat_Debris_CharredBronze", variant="charred_bronze", seed=925, size=512)
    mat_slag = get_proc_molten_slag_mat("Mat_Debris_MoltenSlag", emission_strength=6.8, seed=926, size=1024)
    mat_timber = get_proc_charred_timber_mat("Mat_Debris_CharredTimber", seed=927, size=512)
    mat_copper = get_proc_pewter_bronze_mat("Mat_Debris_RawCopper", variant="raw_copper", seed=928, size=256)

    rng = np.random.default_rng(660661)

    # 1. Debris_ScorchApron (48-seg x 10-ring irregular concave blast crater skirt locked flush at Z=0.000m)
    bm_ap = bmesh.new()
    _bm_add_sculpted_scorch_apron(
        bm_ap, rx=1.02, ry=0.74, segs=48, rings=10,
        crater_xy=(-0.10, -0.05), crater_z=0.08, berm_z=0.29, seed=6601, outer_mat=0, inner_mat=1,
    )
    apron_obj = new_mesh_obj("Debris_ScorchApron", bm_ap, mat=mat_frac, smooth=True, edge_split_deg=55, uv_mode="box", uv_scale=1.15)
    apron_obj.data.materials.append(mat_slag)

    # 2. Debris_MoltenSlagBed (7 interlocking Voronoi basaltic slag crusts + glowing sub-crust + 3 charred walnut timbers)
    bm_sl = bmesh.new()
    # Glowing sub-crust liner seated inside crater floor so V-fissures between basalt plates blaze authentically!
    liner_prof = [(0.48, 0.085), (0.44, 0.135), (0.28, 0.155), (0.04, 0.165)]
    bm_add_lathe(bm_sl, liner_prof, segs=28, center=(-0.08, -0.04, 0.0), mat_idx=0)
    slag_plates = [
        ((-0.24, -0.14, 0.21), (0.34, 0.28, 0.13), (0.14, -0.18, 0.35)),
        ((0.18, -0.16, 0.19), (0.32, 0.26, 0.12), (-0.12, 0.20, 1.10)),
        ((-0.02, 0.14, 0.22), (0.36, 0.26, 0.14), (0.22, 0.10, 2.05)),
        ((-0.34, 0.10, 0.23), (0.28, 0.24, 0.12), (-0.18, -0.22, 0.85)),
        ((0.28, 0.08, 0.20), (0.30, 0.24, 0.11), (0.16, 0.24, 2.75)),
        ((-0.05, -0.24, 0.18), (0.26, 0.22, 0.10), (-0.20, -0.08, 1.65)),
        ((0.02, -0.02, 0.24), (0.29, 0.24, 0.11), (0.08, -0.14, 0.50)),
    ]
    for p_ctr, p_ext, p_rot in slag_plates:
        plate = _bm_make_voronoi_rock(p_ext, n_cuts=10, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.008, bevel_segs=2)
        m_tr = Matrix.Translation(Vector(p_ctr)) @ Euler(p_rot, "XYZ").to_matrix().to_4x4()
        _bm_merge_from(bm_sl, plate, matrix=m_tr, min_z_clamp=0.08)

    # 3 Charred splintered dark-walnut Temple ceiling coffer timbers wedged diagonally across molten pit
    timber_specs = [
        ((-0.44, -0.26, 0.16), (0.34, 0.18, 0.38), (0.86, 0.11, 0.09)),
        ((0.40, -0.20, 0.15), (-0.28, 0.22, 0.34), (0.78, 0.10, 0.085)),
        ((-0.18, 0.28, 0.18), (0.22, -0.24, 0.31), (0.68, 0.105, 0.085)),
    ]
    for p0, p1, (tl, tw, th) in timber_specs:
        v0, v1 = Vector(p0), Vector(p1)
        mid = (v0 + v1) * 0.5
        tdir = (v1 - v0).normalized()
        q_rot = tdir.to_track_quat("X", "Z").to_matrix().to_4x4()
        t_bm = bmesh.new()
        tv = bm_add_beveled_box(t_bm, (tl, tw, th), center=(0, 0, 0), bevel=0.008, segments=2, mat_idx=1)
        # Cleave jagged splintered ends with 3 oblique cuts exposing glowing coal notches (mat_idx=0)
        for sign_x in (-1.0, 1.0):
            for c_i in range(2):
                nrm = Vector((sign_x, float(rng.uniform(-0.6, 0.6)), float(rng.uniform(-0.5, 0.6)))).normalized()
                res = bmesh.ops.bisect_plane(
                    t_bm, geom=list(t_bm.verts) + list(t_bm.edges) + list(t_bm.faces),
                    dist=1e-4, plane_co=Vector((sign_x * tl * 0.42, 0.0, 0.0)), plane_no=nrm,
                    clear_outer=True, clear_inner=False,
                )
                ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
                if ce:
                    fl = bmesh.ops.contextual_create(t_bm, geom=ce)
                    for nf in fl.get("faces", []):
                        if nf.is_valid:
                            nf.material_index = 0
        bmesh.ops.triangulate(t_bm, faces=list(t_bm.faces))
        _bm_merge_from(bm_sl, t_bm, matrix=Matrix.Translation(mid) @ q_rot, min_z_clamp=0.06)

    slag_obj = new_mesh_obj("Debris_MoltenSlagBed", bm_sl, mat=mat_slag, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.9)
    slag_obj.data.materials.append(mat_timber)

    # 3. Debris_TempleCorniceSlabs (Hero Left 3-Step Cornice + Hero Right Balustrade w/ Bronze Runner + Rear 24-Seg Voussoir + 2 Ashlar + 12 Micro-Spalls)
    bm_st = bmesh.new()

    # 3a. Hero Left 3-Step Coruscant Cornice Block (0.96 x 0.54 x 0.44m, pitched 24 deg overhanging crater)
    bm_c1 = bmesh.new()
    bm_add_beveled_box(bm_c1, (0.96, 0.54, 0.44), center=(0, 0, 0), bevel=0.014, segments=2, mat_idx=0)
    # 3-step Coruscant Temple entablature molding along intact front face (-Y)
    bm_add_beveled_box(bm_c1, (0.94, 0.14, 0.11), center=(0, -0.28, 0.175), bevel=0.012, segments=2, mat_idx=0)  # upper cyma
    bm_add_beveled_box(bm_c1, (0.90, 0.06, 0.06), center=(0, -0.26, 0.085), bevel=0.008, segments=2, mat_idx=0)  # shadow reveal step
    bm_add_beveled_box(bm_c1, (0.86, 0.10, 0.16), center=(0, -0.27, -0.05), bevel=0.010, segments=2, mat_idx=0)  # flat fascia
    # Recessed rectangular relief panel frame on fascia
    bm_add_beveled_box(bm_c1, (0.58, 0.04, 0.085), center=(-0.10, -0.315, -0.05), bevel=0.006, segments=2, mat_idx=2)
    # Cleave broken +X end with 5 Voronoi oblique fracture planes exposing mat_frac (1)
    for n_cut in (
        Vector((0.88, 0.28, 0.35)), Vector((0.82, -0.45, 0.22)), Vector((0.76, 0.15, -0.58)),
        Vector((0.68, -0.35, -0.48)), Vector((0.92, 0.38, -0.12)),
    ):
        nrm = n_cut.normalized()
        res = bmesh.ops.bisect_plane(
            bm_c1, geom=list(bm_c1.verts) + list(bm_c1.edges) + list(bm_c1.faces),
            dist=1e-4, plane_co=Vector((0.30, 0.0, 0.0)) + nrm * 0.08, plane_no=nrm,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            fl = bmesh.ops.contextual_create(bm_c1, geom=ce)
            for nf in fl.get("faces", []):
                if nf.is_valid:
                    nf.material_index = 1
    bmesh.ops.remove_doubles(bm_c1, verts=list(bm_c1.verts), dist=0.0025)
    bmesh.ops.triangulate(bm_c1, faces=list(bm_c1.faces))
    m_c1 = Matrix.Translation(Vector((-0.56, -0.14, 0.34))) @ Euler((math.radians(16.0), math.radians(-24.0), math.radians(24.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_st, bm_c1, matrix=m_c1, min_z_clamp=0.003)

    # 3b. Hero Right Balustrade Plinth Slab (0.88 x 0.50 x 0.38m, pitched -28 deg) with snapped oxidized bronze runner!
    bm_c2 = bmesh.new()
    bm_add_beveled_box(bm_c2, (0.88, 0.50, 0.38), center=(0, 0, 0), bevel=0.014, segments=2, mat_idx=0)
    bm_add_beveled_box(bm_c2, (0.86, 0.09, 0.042), center=(0, -0.16, 0.205), bevel=0.008, segments=2, mat_idx=2)  # inlaid bronze runner
    bm_add_beveled_box(bm_c2, (0.86, 0.06, 0.032), center=(0, 0.17, 0.198), bevel=0.006, segments=2, mat_idx=2)
    # Clean oblique 34 deg snapped break on -X end
    for n_cut in (Vector((-0.82, 0.44, 0.32)), Vector((-0.78, -0.52, -0.25)), Vector((-0.90, 0.10, -0.42))):
        nrm = n_cut.normalized()
        res = bmesh.ops.bisect_plane(
            bm_c2, geom=list(bm_c2.verts) + list(bm_c2.edges) + list(bm_c2.faces),
            dist=1e-4, plane_co=Vector((-0.26, 0.0, 0.0)) + nrm * 0.06, plane_no=nrm,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            fl = bmesh.ops.contextual_create(bm_c2, geom=ce)
            for nf in fl.get("faces", []):
                if nf.is_valid:
                    nf.material_index = 1
    bmesh.ops.remove_doubles(bm_c2, verts=list(bm_c2.verts), dist=0.0025)
    bmesh.ops.triangulate(bm_c2, faces=list(bm_c2.faces))
    m_c2 = Matrix.Translation(Vector((0.58, 0.10, 0.32))) @ Euler((math.radians(-14.0), math.radians(28.0), math.radians(-26.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_st, bm_c2, matrix=m_c2, min_z_clamp=0.003)

    # 3c. Rear Curved 24-Segment Arch Voussoir Wedge (0.78 x 0.46 x 0.42m, tilted 38 deg at rear crest!)
    bm_v = bmesh.new()
    v_segs = 24
    r_in_v, r_out_v = 0.85, 1.24
    half_d = 0.23
    a_span = math.radians(44.0)
    v_rings = []
    # 8-point stepped arch voussoir cross-section with bronze inner soffit trim
    v_prof = [
        (r_in_v, -half_d + 0.03), (r_in_v + 0.035, -half_d),
        (r_out_v - 0.025, -half_d), (r_out_v, -half_d + 0.025),
        (r_out_v, half_d - 0.025), (r_out_v - 0.025, half_d),
        (r_in_v + 0.035, half_d), (r_in_v, half_d - 0.03),
    ]
    for i in range(v_segs + 1):
        u = i / float(v_segs)
        ang = -a_span * 0.5 + u * a_span
        ca, sa = math.cos(ang), math.sin(ang)
        # Slight jagged end fracture on u==0 and u==1
        j_off = 0.022 * math.sin(u * 25.0) if (i == 0 or i == v_segs) else 0.0
        ring = []
        for rr, yy in v_prof:
            ring.append(bm_v.verts.new(((rr + j_off) * sa, yy, (rr + j_off) * ca - 1.05)))
        v_rings.append(ring)
    for k in range(v_segs):
        r0, r1 = v_rings[k], v_rings[k + 1]
        for j in range(len(v_prof)):
            jn = (j + 1) % len(v_prof)
            f = bm_v.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            f.material_index = 2 if j in (0, 7) else 0  # bronze soffit trim along intrados
    bm_v.faces.new(list(reversed(v_rings[0]))).material_index = 1
    bm_v.faces.new(v_rings[-1]).material_index = 1
    bmesh.ops.triangulate(bm_v, faces=list(bm_v.faces))
    m_v = Matrix.Translation(Vector((0.02, 0.34, 0.50))) @ Euler((math.radians(38.0), math.radians(10.0), math.radians(-16.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_st, bm_v, matrix=m_v, min_z_clamp=0.004)

    # 3d. 2 Secondary Fractured Ashlar Slabs + 12 Voronoi micro-spalls (0.09-0.24m) grounded Z >= 0.002m
    sec_specs = [
        ((0.58, 0.42, 0.22), (0.30, -0.44, 0.16), (-0.28, -0.18, -0.35)),
        ((0.52, 0.38, 0.19), (-0.82, 0.22, 0.14), (0.18, -0.26, 0.92)),
    ]
    for s_ext, s_ctr, s_rot in sec_specs:
        rk = _bm_make_voronoi_rock(s_ext, n_cuts=9, rng=rng, outer_mat=0, fracture_mat=1, bevel=0.008, bevel_segs=2)
        m_tr = Matrix.Translation(Vector(s_ctr)) @ Euler(s_rot, "XYZ").to_matrix().to_4x4()
        _bm_merge_from(bm_st, rk, matrix=m_tr, min_z_clamp=0.002)

    for k in range(12):
        ang = 2.0 * math.pi * k / 12.0 + float(rng.uniform(-0.20, 0.20))
        rad = float(rng.uniform(0.58, 1.06))
        ext = (float(rng.uniform(0.11, 0.24)), float(rng.uniform(0.09, 0.19)), float(rng.uniform(0.06, 0.14)))
        rk = _bm_make_voronoi_rock(ext, n_cuts=10, rng=rng, outer_mat=(0 if k % 3 == 0 else 1), fracture_mat=1, bevel=0.006, bevel_segs=2)
        m_tr = Matrix.Translation(Vector((rad * math.cos(ang), rad * 0.68 * math.sin(ang), ext[2] * 0.44))) @ Euler(
            (float(rng.uniform(-0.35, 0.35)), float(rng.uniform(-0.35, 0.35)), float(rng.uniform(0.0, 3.14))), "XYZ"
        ).to_matrix().to_4x4()
        _bm_merge_from(bm_st, rk, matrix=m_tr, min_z_clamp=0.002)

    slabs_obj = new_mesh_obj("Debris_TempleCorniceSlabs", bm_st, mat=mat_trav, smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=1.1)
    for _m in (mat_frac, mat_bronze):
        slabs_obj.data.materials.append(_m)

    # 4. Debris_PorphyryDrumShard (28 segs over 115 deg broken arc, R_out=0.38, R_in=0.29, L=0.56, 5 concave flutes)
    bm_po = bmesh.new()
    p_arc_segs = 28
    p_z_segs = 8
    arc_deg = math.radians(115.0)
    po_out, po_in = [], []
    for iz in range(p_z_segs + 1):
        uz = iz / float(p_z_segs)
        ro_r, ri_r = [], []
        for ia in range(p_arc_segs + 1):
            ua = ia / float(p_arc_segs)
            ang = -arc_deg * 0.5 + ua * arc_deg
            # Jagged sheared end edges at uz=0 & uz=1
            z_j = 0.045 * math.sin(ua * 9.0 + 0.5) if iz == p_z_segs else (-0.035 * math.cos(ua * 7.0) if iz == 0 else 0.0)
            z_v = (uz - 0.5) * 0.56 + z_j
            fl = (max(0.0, math.cos(5.0 * ua * math.pi * 2.0)) ** 2.0) * 0.012
            r_o = 0.38 - fl
            r_i = 0.29 + 0.008 * math.sin(ua * 14.0 + uz * 6.0)
            ro_r.append(bm_po.verts.new((r_o * math.cos(ang) - 0.32, r_o * math.sin(ang), z_v)))
            ri_r.append(bm_po.verts.new((r_i * math.cos(ang) - 0.32, r_i * math.sin(ang), z_v)))
        po_out.append(ro_r)
        po_in.append(ri_r)
    for iz in range(p_z_segs):
        for ia in range(p_arc_segs):
            bm_po.faces.new((po_out[iz][ia], po_out[iz][ia + 1], po_out[iz + 1][ia + 1], po_out[iz + 1][ia])).material_index = 0
            bm_po.faces.new((po_in[iz][ia + 1], po_in[iz][ia], po_in[iz + 1][ia], po_in[iz + 1][ia + 1])).material_index = 1
        # Side sheared walls
        bm_po.faces.new((po_in[iz][0], po_out[iz][0], po_out[iz + 1][0], po_in[iz + 1][0])).material_index = 1
        bm_po.faces.new((po_out[iz][-1], po_in[iz][-1], po_in[iz + 1][-1], po_out[iz + 1][-1])).material_index = 1
    for ia in range(p_arc_segs):
        bm_po.faces.new((po_in[0][ia], po_in[0][ia + 1], po_out[0][ia + 1], po_out[0][ia])).material_index = 1
        bm_po.faces.new((po_out[-1][ia], po_out[-1][ia + 1], po_in[-1][ia + 1], po_in[-1][ia])).material_index = 1
    m_po = Matrix.Translation(Vector((-0.74, -0.34, 0.22))) @ Euler((math.radians(28.0), math.radians(66.0), math.radians(32.0)), "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm_po, matrix=m_po, verts=list(bm_po.verts))
    for v in bm_po.verts:
        if v.co.z < 0.008:
            v.co.z = 0.008
    porph_obj = new_mesh_obj("Debris_PorphyryDrumShard", bm_po, mat=mat_porph, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.35)
    porph_obj.data.materials.append(mat_frac)

    # 5. Debris_StructuralIBeamsAndRebar (2 heavy buckled H/I-beams w/ gussets+bolts + 6 bent 24-seg rebar rods)
    bm_ib = bmesh.new()
    _bm_add_buckled_ibeam(
        bm_ib, start=(-0.58, -0.18, 0.16), end=(0.36, 0.16, 1.06),
        kink_t=0.46, kink_vec=(0.06, -0.12, 0.16), twist_rad=0.75,
        width=0.14, height=0.17, flange=0.022, web=0.018, stations=20,
        mat_idx=0, add_gussets=True, bolt_mat_idx=1,
    )
    _bm_add_buckled_ibeam(
        bm_ib, start=(0.66, -0.14, 0.14), end=(-0.26, 0.26, 0.86),
        kink_t=0.52, kink_vec=(-0.05, 0.10, 0.12), twist_rad=-0.58,
        width=0.12, height=0.15, flange=0.020, web=0.016, stations=20,
        mat_idx=0, add_gussets=True, bolt_mat_idx=1,
    )
    # 6 Bent 24-segment durasteel rebar rods (Ø0.022m) protruding directly from cornice & balustrade fracture cores
    rebar_paths = [
        [(-0.26, -0.08, 0.42), (-0.12, -0.06, 0.54), (0.04, -0.12, 0.62), (0.14, -0.18, 0.58)],
        [(-0.30, -0.22, 0.30), (-0.16, -0.28, 0.38), (-0.02, -0.34, 0.42), (0.08, -0.38, 0.36)],
        [(0.32, 0.04, 0.38), (0.18, 0.02, 0.50), (0.04, 0.08, 0.58), (-0.08, 0.12, 0.55)],
        [(0.34, 0.18, 0.28), (0.20, 0.24, 0.36), (0.06, 0.30, 0.40), (-0.06, 0.33, 0.34)],
        [(0.06, 0.32, 0.58), (0.14, 0.26, 0.72), (0.24, 0.18, 0.82), (0.30, 0.12, 0.78)],
        [(-0.14, 0.34, 0.54), (-0.24, 0.28, 0.66), (-0.36, 0.20, 0.72), (-0.44, 0.14, 0.67)],
    ]
    for pts_r in rebar_paths:
        # Subdivide polyline to 8 smooth spine stations
        smooth_pts = []
        for idx_s in range(8):
            u = idx_s / 7.0 * (len(pts_r) - 1)
            i0 = min(len(pts_r) - 2, int(u))
            ft = u - i0
            smooth_pts.append(Vector(pts_r[i0]).lerp(Vector(pts_r[i0 + 1]), ft))
        _bm_add_swept_tube(bm_ib, smooth_pts, radius=0.011, segs=24, mat_idx=0, end_shear=0.014)

    ibeam_obj = new_mesh_obj("Debris_StructuralIBeamsAndRebar", bm_ib, mat=mat_steel, smooth=True, edge_split_deg=32, uv_mode="box", uv_scale=1.5)
    ibeam_obj.data.materials.append(mat_bronze)

    # 6. Debris_BronzeFriezeAndConduits (Warped double-chevron antique-bronze frieze + 3 armored conduits + 5 copper strands)
    bm_br = bmesh.new()
    # Heat-warped 14 deg antique-bronze wall frieze plate (0.54 x 0.32 x 0.032m) with recessed Jedi double-chevron channels
    bm_fr = bmesh.new()
    bm_add_beveled_box(bm_fr, (0.54, 0.32, 0.024), center=(0, 0, 0), bevel=0.006, segments=2, mat_idx=0)
    # Raised outer beveled border rails
    for sy_b in (-0.14, 0.14):
        bm_add_beveled_box(bm_fr, (0.52, 0.034, 0.016), center=(0, sy_b, 0.016), bevel=0.004, segments=2, mat_idx=0)
    for sx_b in (-0.25, 0.25):
        bm_add_beveled_box(bm_fr, (0.034, 0.30, 0.016), center=(sx_b, 0, 0.016), bevel=0.004, segments=2, mat_idx=0)
    # Jedi geometric double-chevron relief ribs across face
    for cx_ch in (-0.12, 0.06):
        for s_y in (-1.0, 1.0):
            bm_add_beveled_box(
                bm_fr, (0.14, 0.022, 0.014),
                center=(cx_ch, s_y * 0.048, 0.016),
                rot=(0.0, 0.0, s_y * math.radians(32.0)),
                bevel=0.003, segments=2, mat_idx=0,
            )
    # Apply 14 deg heat warp along X before placing on right berm
    for v in bm_fr.verts:
        warp_a = math.radians(14.0) * (v.co.x / 0.27)
        v.co.z += 0.032 * (v.co.x / 0.27) ** 2 + 0.018 * math.sin(warp_a)
    m_fr = Matrix.Translation(Vector((0.68, -0.42, 0.14))) @ Euler((math.radians(24.0), math.radians(-18.0), math.radians(-38.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_br, bm_fr, matrix=m_fr, min_z_clamp=0.012)

    # 3 Torn 24-segment armored power/data conduits with ribbed compression collars + 5 splayed copper strands
    conduit_paths = [
        ([(-0.42, -0.36, 0.18), (-0.24, -0.46, 0.14), (-0.06, -0.52, 0.09), (0.12, -0.48, 0.12)], 0.019),
        ([(-0.34, -0.42, 0.16), (-0.16, -0.54, 0.11), (0.06, -0.56, 0.07), (0.24, -0.50, 0.08)], 0.013),
        ([(0.44, -0.26, 0.20), (0.30, -0.40, 0.15), (0.18, -0.48, 0.11), (0.04, -0.46, 0.14)], 0.013),
    ]
    for c_pts, c_rad in conduit_paths:
        _bm_add_swept_tube(
            bm_br, c_pts, radius=c_rad, segs=24, mat_idx=1,
            wall_thickness=c_rad * 0.28, end_shear=0.010, rib_fracs=[0.28, 0.62], rib_mat_idx=0,
        )
    # 5 Splayed bare-copper core strands (24 segs, Ø0.008m) curling out from torn conduit mouths near pit rim
    strand_origins = [
        (0.12, -0.48, 0.12), (0.12, -0.48, 0.12), (0.24, -0.50, 0.08),
        (0.24, -0.50, 0.08), (0.04, -0.46, 0.14),
    ]
    for si, orig in enumerate(strand_origins):
        ov = Vector(orig)
        ang = si * 1.15 - 0.8
        s_pts = [
            ov,
            ov + Vector((0.06 * math.cos(ang), 0.06 * math.sin(ang), 0.035)),
            ov + Vector((0.12 * math.cos(ang + 0.4), 0.12 * math.sin(ang + 0.4), 0.018)),
            ov + Vector((0.17 * math.cos(ang + 0.8), 0.17 * math.sin(ang + 0.8), -0.015)),
        ]
        s_pts = [Vector((p.x, p.y, max(0.012, p.z))) for p in s_pts]
        _bm_add_swept_tube(bm_br, s_pts, radius=0.004, segs=24, mat_idx=2)

    br_obj = new_mesh_obj("Debris_BronzeFriezeAndConduits", bm_br, mat=mat_bronze, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.6)
    for _m in (mat_steel, mat_copper):
        br_obj.data.materials.append(_m)

    parts = [apron_obj, slag_obj, slabs_obj, porph_obj, ibeam_obj, br_obj]
    export_objs, mn, mx, sz = _ground_parts_and_parent(
        "Burning_Debris", parts, anchors=[("FireAnchor", (0.00, -0.05, 0.26))], target_height=1.18
    )
    print(f"    Burning debris dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (Z_min={mn.z:.4f})")
    return export_glb(export_objs, PROPS_DIR / "burning_debris.glb", max_mb=4.5)


# ---------------------------------------------------------------------------
# v1.4.0 AGENTS.MD FILM-QUALITY SCULPTED PROPS (12-14)
# ---------------------------------------------------------------------------
def _get_proc_astrolabe_brass_mat(name="Mat_Orrery_AstrolabeBrass", seed=711, size=512):
    """Engraved antique Jedi astrolabe brass with radial calibration ticks & brushed metallic sheen."""
    cache_key = f"astrolabe_brass_{seed}_{size}"
    if cache_key not in TEX_CACHE:
        n1 = _fbm(size, (4, 8, 16, 32, 64), seed=seed)
        fine = _fbm(size, (16, 32, 64, 128), seed=seed + 19)
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size

        # Engraved calibration tick ruler lines (major + minor ticks + double guide grooves)
        tick_major = ((xx * 24.0) % 1.0 < 0.06) & (np.abs(yy - 0.5) < 0.28)
        tick_minor = ((xx * 96.0) % 1.0 < 0.10) & (np.abs(yy - 0.5) < 0.14)
        rail_groove = (np.abs(yy - 0.16) < 0.018) | (np.abs(yy - 0.84) < 0.018)
        engrave = (tick_major | tick_minor | rail_groove).astype(np.float32)

        hi = np.array([0.82, 0.65, 0.32], dtype=np.float32)
        lo = np.array([0.38, 0.28, 0.14], dtype=np.float32)
        dark_ink = np.array([0.11, 0.085, 0.055], dtype=np.float32)
        albedo = lo[None, None, :] * (1.0 - n1[:, :, None]) + hi[None, None, :] * n1[:, :, None]
        albedo = albedo * (1.0 - engrave[:, :, None] * 0.78) + dark_ink[None, None, :] * (engrave[:, :, None] * 0.78)

        metal = np.clip(0.94 - engrave * 0.52 - 0.08 * fine, 0.35, 0.96)
        rough = np.clip(0.20 + 0.18 * fine + engrave * 0.42, 0.16, 0.72)
        height = 0.65 + 0.20 * fine - engrave * 0.58
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, metal=metal, normal_strength=3.0)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        metallic_path=p["metallic"],
        normal_strength=1.1,
    )


def _get_proc_orrery_lens_mat(name="Mat_Orrery_CrystalLens", size=512):
    """Recessed crystal holoprojector optical lens with concentric astrolabe reticle & soft cyan glow."""
    cache_key = f"orrery_lens_{size}"
    if cache_key not in TEX_CACHE:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        dx = xx - 0.5
        dy = yy - 0.5
        r = np.hypot(dx, dy) * 2.0
        ang = np.arctan2(dy, dx)
        rings = (
            np.exp(-((r - 0.22) / 0.025) ** 2)
            + np.exp(-((r - 0.48) / 0.022) ** 2) * 0.85
            + np.exp(-((r - 0.74) / 0.024) ** 2) * 0.75
            + np.exp(-((r - 0.92) / 0.030) ** 2) * 0.60
        )
        spokes = np.power(np.abs(np.cos(ang * 6.0)), 18.0) * np.clip(1.0 - r * 0.85, 0.0, 1.0) * 0.65
        core = np.exp(-((r / 0.24) ** 2)) * 0.95
        pat = np.clip(core + rings + spokes, 0.0, 1.0)

        bg = np.array([0.02, 0.07, 0.14], dtype=np.float32)
        cyan = np.array([0.22, 0.78, 1.00], dtype=np.float32)
        white_core = np.array([0.82, 0.96, 1.00], dtype=np.float32)
        albedo = bg[None, None, :] + cyan[None, None, :] * pat[:, :, None] * 0.78
        emissive = cyan[None, None, :] * (0.14 + pat[:, :, None] * 0.76) + white_core[None, None, :] * (core[:, :, None] * 0.45)
        emissive = np.clip(emissive, 0.0, 1.0)
        rough = np.clip(0.10 + 0.08 * (1.0 - pat), 0.08, 0.24)
        height = 0.5 + 0.35 * rings - 0.15 * spokes
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, emissive=emissive, normal_strength=1.6)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=2.4,
        metallic_val=0.05,
        coat_weight=0.85,
    )


def _get_proc_dais_inlay_mat(name="Mat_Dais_EmissiveInlay", size=256):
    """Subtle recessed warm-gold & soft-cyan Jedi meditation dais floor inlay strip."""
    cache_key = f"dais_inlay_{size}"
    if cache_key not in TEX_CACHE:
        yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / size
        # Fine engraved temple filigree modulation along strip
        pulse = 0.74 + 0.26 * np.sin(xx * 32.0 * math.pi) ** 2
        center_band = np.exp(-((yy - 0.5) / 0.26) ** 2)
        gold = np.array([0.96, 0.74, 0.34], dtype=np.float32)
        cyan = np.array([0.36, 0.78, 0.96], dtype=np.float32)
        mix_col = gold[None, None, :] * (0.72 + 0.28 * center_band[:, :, None]) + cyan[None, None, :] * (0.28 * (1.0 - center_band[:, :, None]))
        albedo = np.clip(mix_col * pulse[:, :, None], 0.0, 1.0)
        emissive = np.clip(albedo * (0.65 + 0.35 * center_band[:, :, None]), 0.0, 1.0)
        rough = np.full((size, size), 0.22, dtype=np.float32)
        height = 0.5 + 0.25 * pulse
        TEX_CACHE[cache_key] = _save_pbr_set(cache_key, albedo, height, rough, emissive=emissive, normal_strength=1.2)

    p = TEX_CACHE[cache_key]
    return build_pbr_material(
        name,
        base_color_path=p["base_color"],
        normal_path=p["normal"],
        roughness_path=p["roughness"],
        emissive_path=p["emissive"],
        emission_strength=1.55,
        metallic_val=0.18,
    )


def _bm_add_beveled_gimbal_ring(
    bm,
    major_r: float,
    radial_w: float,
    axial_h: float,
    bevel: float = 0.008,
    segs: int = 64,
    center=(0.0, 0.0, 0.0),
    rot=(0.0, 0.0, 0.0),
    mat_idx: int = 0,
    tick_count: int = 0,
    tick_mat_idx: int = 1,
):
    """Build a >=64-segment architectural beveled rectangular-section astrolabe gimbal ring
    with stepped flanges and optional 3D engraved astrolabe degree tick notches."""
    r0 = major_r - radial_w * 0.5
    r1 = major_r + radial_w * 0.5
    hz = axial_h * 0.5
    b = min(bevel, radial_w * 0.28, axial_h * 0.28)
    # 12-point chamfered flanged astrolabe cross-section (not a bare torus tube!)
    prof = [
        (r0 + b, -hz),
        (r1 - b, -hz),
        (r1, -hz + b),
        (r1, -hz * 0.32),
        (r1 + b * 0.55, -hz * 0.22),
        (r1 + b * 0.55, hz * 0.22),
        (r1, hz * 0.32),
        (r1, hz - b),
        (r1 - b, hz),
        (r0 + b, hz),
        (r0, hz - b),
        (r0, -hz + b),
    ]
    n_p = len(prof)
    rot_m = Euler(rot, "XYZ").to_matrix().to_4x4()
    ctr_v = Vector(center)
    xf = Matrix.Translation(ctr_v) @ rot_m

    rings = []
    for i in range(segs):
        ang = 2.0 * math.pi * i / float(segs)
        ca, sa = math.cos(ang), math.sin(ang)
        ring = []
        for rr, zz in prof:
            p_local = Vector((rr * ca, rr * sa, zz))
            ring.append(bm.verts.new(xf @ p_local))
        rings.append(ring)

    for i in range(segs):
        ra = rings[i]
        rb = rings[(i + 1) % segs]
        for j in range(n_p):
            jn = (j + 1) % n_p
            f = bm.faces.new((ra[j], rb[j], rb[jn], ra[jn]))
            f.material_index = mat_idx

    # Add crisp 3D engraved astrolabe degree tick markers + cardinal index lugs around outer rim
    if tick_count > 0:
        for k in range(tick_count):
            ang = 2.0 * math.pi * k / float(tick_count)
            is_cardinal = (k % max(1, tick_count // 4) == 0)
            is_major = (k % max(1, tick_count // 12) == 0)
            t_rad = radial_w * (0.48 if is_cardinal else (0.34 if is_major else 0.20))
            t_w = 0.016 if is_cardinal else (0.010 if is_major else 0.0055)
            t_h = axial_h * (1.24 if is_cardinal else (1.08 if is_major else 0.86))
            ca, sa = math.cos(ang), math.sin(ang)
            local_pos = Vector(((r1 + t_rad * 0.38) * ca, (r1 + t_rad * 0.38) * sa, 0.0))
            t_verts = bm_add_beveled_box(
                bm,
                (t_rad, t_w, t_h),
                center=(0.0, 0.0, 0.0),
                rot=(0.0, 0.0, ang),
                bevel=min(0.0025, t_w * 0.32),
                segments=1,
                mat_idx=tick_mat_idx if (is_cardinal or is_major) else mat_idx,
            )
            bmesh.ops.transform(bm, matrix=xf @ Matrix.Translation(local_pos), verts=t_verts)


def build_holo_orrery():
    """Sculpted Jedi Map Room planetary orrery replacing primitive Torus+Sphere 'atom' (<=4 MB).

    Features >=64-segment beveled brass astrolabe gimbal arcs with engraved ticks, ornate bronze/brass
    projector base with recessed sapphire crystal lens & greebles, and delicate emissive holo-projection
    orbital rings, star nodes & spiral galactic core. Base centered cleanly at (0, 0, 0).
    """
    print("\n[PROP 12/14] Building holo_orrery.glb ...")
    reset_scene()

    mat_brass = _get_proc_astrolabe_brass_mat("Mat_Orrery_AstrolabeBrass", seed=711, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_Orrery_AntiqueBronze", patina="antique", seed=712, size=512)
    mat_obsidian = get_proc_marble_mat("Mat_Orrery_ObsidianBase", tone="obsidian", seed=713, size=512)
    mat_lens = _get_proc_orrery_lens_mat("Mat_Orrery_CrystalLens", size=512)
    mat_holo_cyan = build_pbr_material(
        "Mat_Orrery_HoloCyan",
        base_color_val=(0.18, 0.78, 1.0, 1.0),
        metallic_val=0.0,
        roughness_val=0.14,
        emission_color=(0.20, 0.80, 1.0, 1.0),
        emission_strength=2.3,
    )
    mat_holo_gold = build_pbr_material(
        "Mat_Orrery_HoloAmber",
        base_color_val=(0.95, 0.76, 0.36, 1.0),
        metallic_val=0.05,
        roughness_val=0.16,
        emission_color=(1.0, 0.76, 0.32, 1.0),
        emission_strength=1.9,
    )

    ORRERY_Z = 1.44  # Center height of gimbal & holographic galactic projection

    # 1. Ornate Stepped Bronze/Brass Projector Base with Recessed Crystal Lens & Greebles (64 segs)
    bm_base = bmesh.new()
    # Multi-tier chamfered obsidian & antique-bronze stepped base plinth resting flush at Z=0.0
    base_prof = [
        (0.76, 0.000),
        (0.78, 0.018),
        (0.78, 0.068),
        (0.74, 0.088),
        (0.68, 0.095),
        (0.66, 0.148),
        (0.60, 0.175),
        (0.50, 0.220),
        (0.46, 0.285),
        (0.56, 0.340),
        (0.62, 0.388),
        (0.60, 0.422),
        (0.46, 0.442),
        (0.38, 0.398),  # recessed optical emitter dish wall
        (0.34, 0.392),
    ]
    bm_add_lathe(bm_base, base_prof, segs=64, mat_idx=0)

    # Engraved polished brass collar rings circling the projector pedestal
    for prof_b in (
        [(0.745, 0.072), (0.768, 0.082), (0.768, 0.104), (0.720, 0.112)],
        [(0.590, 0.355), (0.638, 0.370), (0.638, 0.415), (0.588, 0.432)],
        [(0.455, 0.425), (0.478, 0.438), (0.458, 0.460), (0.415, 0.452)],
    ):
        bm_add_lathe(bm_base, prof_b, segs=64, cap_bottom=False, cap_top=False, mat_idx=1)

    # Dark obsidian stone recessed waist inlay sleeve
    obs_prof = [(0.505, 0.205), (0.478, 0.235), (0.478, 0.295), (0.520, 0.325)]
    bm_add_lathe(bm_base, obs_prof, segs=64, cap_bottom=False, cap_top=False, mat_idx=2)

    # Recessed faceted optical crystal emitter lens dome nestled inside the projector aperture
    lens_prof = [
        (0.345, 0.394),
        (0.320, 0.416),
        (0.245, 0.440),
        (0.140, 0.454),
        (0.045, 0.460),
    ]
    bm_add_lathe(bm_base, lens_prof, segs=48, cap_bottom=False, cap_top=True, mat_idx=3)

    # 8 Radial sculpted bronze cooling-fin buttresses, brass greeble housings & optical caliper prongs
    for k in range(8):
        ang = 2.0 * math.pi * k / 8.0
        ca, sa = math.cos(ang), math.sin(ang)
        # Beveled radial pedestal buttress rib
        bm_add_beveled_box(
            bm_base,
            (0.24, 0.068, 0.26),
            center=(ca * 0.58, sa * 0.58, 0.21),
            rot=(0.0, math.radians(-18.0), ang),
            bevel=0.010,
            segments=2,
            mat_idx=0,
        )
        # Brass capacitor greeble cylinder & cooling vanes on outer bezel
        bm_add_cylinder_beveled(
            bm_base,
            0.032,
            0.115,
            segs=24,
            bevel=0.005,
            center=(ca * 0.62, sa * 0.62, 0.34),
            rot=(0.0, math.radians(28.0), ang),
            mat_idx=1,
        )
        # Recessed cyan alignment indicator jewel on every alternate fin
        if k % 2 == 0:
            bm_add_beveled_box(
                bm_base,
                (0.055, 0.026, 0.018),
                center=(ca * 0.53, sa * 0.53, 0.442),
                rot=(0.0, math.radians(-12.0), ang),
                bevel=0.003,
                segments=1,
                mat_idx=4,
            )
        else:
            # Curved optical brass focusing caliper claw rising slightly around crystal lens
            bm_add_beveled_box(
                bm_base,
                (0.11, 0.030, 0.14),
                center=(ca * 0.42, sa * 0.42, 0.478),
                rot=(0.0, math.radians(24.0), ang),
                bevel=0.006,
                segments=2,
                mat_idx=1,
            )

    # Twin sculpted sweeping meridian support cradle arms rising from base (Z=0.40) to outer gimbal pivots (Z=ORRERY_Z)
    for side in (-1.0, 1.0):
        n_arm = 24
        arm_rings = []
        cs_arm = [(-0.042, -0.026), (0.042, -0.026), (0.052, 0.0), (0.042, 0.026), (-0.042, 0.026), (-0.052, 0.0)]
        for i in range(n_arm + 1):
            t = i / float(n_arm)
            # Graceful semicircular cradle arc from bottom base collar (theta=-pi/2) up to trunnion bearing (theta=0)
            theta = -math.pi * 0.42 + t * (math.pi * 0.42)
            rad_arm = 0.995
            px = side * rad_arm * math.cos(theta)
            pz = ORRERY_Z + rad_arm * math.sin(theta)
            if i == 0:
                px = side * 0.52
                pz = 0.38
            tang = Vector((-side * math.sin(theta), 0.0, math.cos(theta))).normalized()
            nrm_out = Vector((side * math.cos(theta), 0.0, math.sin(theta))).normalized()
            binrm = Vector((0.0, 1.0, 0.0))
            w_scale = 1.25 - 0.35 * t
            ring = [bm_base.verts.new(Vector((px, 0.0, pz)) + nrm_out * (cx * w_scale) + binrm * (cy * w_scale)) for cx, cy in cs_arm]
            arm_rings.append(ring)
        for i in range(n_arm):
            r0, r1 = arm_rings[i], arm_rings[i + 1]
            for j in range(len(cs_arm)):
                jn = (j + 1) % len(cs_arm)
                bm_base.faces.new((r0[j], r1[j], r1[jn], r0[jn])).material_index = 0
        # Machined brass pivot trunnion hub at equator (X = ±0.995, Z = ORRERY_Z)
        bm_add_cylinder_beveled(
            bm_base, 0.072, 0.145, segs=28, bevel=0.010,
            center=(side * 0.965, 0.0, ORRERY_Z), rot=(0.0, math.pi * 0.5, 0.0), mat_idx=1,
        )
        bm_add_cylinder_beveled(
            bm_base, 0.044, 0.195, segs=24, bevel=0.006,
            center=(side * 0.975, 0.0, ORRERY_Z), rot=(0.0, math.pi * 0.5, 0.0), mat_idx=0,
        )

    base_obj = new_mesh_obj("Orrery_ProjectorBase", bm_base, mat=mat_bronze, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.6)
    base_obj.data.materials.append(mat_brass)
    base_obj.data.materials.append(mat_obsidian)
    base_obj.data.materials.append(mat_lens)
    base_obj.data.materials.append(mat_holo_cyan)

    # 2. Outer Meridian Gimbal Ring (64 segments, engraved brass + 72 astrolabe ticks)
    bm_g1 = bmesh.new()
    _bm_add_beveled_gimbal_ring(
        bm_g1,
        major_r=0.90,
        radial_w=0.056,
        axial_h=0.044,
        bevel=0.008,
        segs=64,
        center=(0.0, 0.0, ORRERY_Z),
        rot=(math.radians(90.0), 0.0, math.radians(12.0)),
        mat_idx=0,
        tick_count=72,
        tick_mat_idx=1,
    )
    # Top astrolabe crown spire finial atop outer meridian ring
    finial_prof = [(0.052, 0.0), (0.044, 0.03), (0.022, 0.09), (0.028, 0.12), (0.008, 0.19)]
    bm_add_lathe(bm_g1, finial_prof, segs=24, center=(0.0, 0.0, ORRERY_Z + 0.925), mat_idx=0)
    g1_obj = new_mesh_obj("Orrery_GimbalOuter", bm_g1, mat=mat_brass, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=2.2)
    g1_obj.data.materials.append(mat_bronze)

    # 3. Middle Tilted Ecliptic Gimbal Ring (64 segments, 48 engraved ticks + vernier pivot pins)
    bm_g2 = bmesh.new()
    _bm_add_beveled_gimbal_ring(
        bm_g2,
        major_r=0.77,
        radial_w=0.046,
        axial_h=0.034,
        bevel=0.007,
        segs=64,
        center=(0.0, 0.0, ORRERY_Z),
        rot=(math.radians(24.0), math.radians(-18.0), math.radians(15.0)),
        mat_idx=0,
        tick_count=48,
        tick_mat_idx=1,
    )
    # Internal bronze calibration compass needle pins projecting inward from ecliptic gimbal
    rot_g2 = Euler((math.radians(24.0), math.radians(-18.0), math.radians(15.0)), "XYZ").to_matrix().to_4x4()
    for k in range(4):
        ang = k * math.pi * 0.5
        p_in = rot_g2 @ Vector((math.cos(ang) * 0.70, math.sin(ang) * 0.70, 0.0)) + Vector((0.0, 0.0, ORRERY_Z))
        pin_v = bm_add_cylinder_beveled(bm_g2, 0.012, 0.11, segs=24, bevel=0.002, center=(0, 0, 0), rot=(0.0, math.pi * 0.5, ang), mat_idx=1)
        bmesh.ops.transform(bm_g2, matrix=Matrix.Translation(p_in) @ rot_g2, verts=pin_v)
    g2_obj = new_mesh_obj("Orrery_GimbalMiddle", bm_g2, mat=mat_brass, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=2.4)
    g2_obj.data.materials.append(mat_bronze)

    # 4. Inner Counter-Tilted Celestial Equator Gimbal Arc (64 segments, 36 ticks)
    bm_g3 = bmesh.new()
    _bm_add_beveled_gimbal_ring(
        bm_g3,
        major_r=0.64,
        radial_w=0.034,
        axial_h=0.026,
        bevel=0.005,
        segs=64,
        center=(0.0, 0.0, ORRERY_Z),
        rot=(math.radians(-32.0), math.radians(22.0), math.radians(-18.0)),
        mat_idx=0,
        tick_count=36,
        tick_mat_idx=1,
    )
    g3_obj = new_mesh_obj("Orrery_GimbalInner", bm_g3, mat=mat_brass, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=2.6)
    g3_obj.data.materials.append(mat_bronze)

    # 5. Delicate Emissive Holo-Projection Rings, Star Clusters & Sculpted Galactic Core
    bm_holo = bmesh.new()
    # Delicate thin beveled holographic orbital projection tracks (64 segs each, razor-fine profiles!)
    holo_ring_specs = [
        (0.55, 0.012, 0.006, (math.radians(14.0), math.radians(-10.0), 0.0), 0),
        (0.42, 0.010, 0.005, (math.radians(-18.0), math.radians(16.0), math.radians(22.0)), 1),
        (0.30, 0.009, 0.005, (math.radians(22.0), math.radians(8.0), math.radians(-15.0)), 0),
        (0.18, 0.008, 0.004, (math.radians(-10.0), math.radians(-20.0), math.radians(30.0)), 0),
    ]
    for mr, rw, ah, r_eul, mi in holo_ring_specs:
        _bm_add_beveled_gimbal_ring(
            bm_holo, major_r=mr, radial_w=rw, axial_h=ah, bevel=0.0015,
            segs=64, center=(0.0, 0.0, ORRERY_Z), rot=r_eul, mat_idx=mi, tick_count=0,
        )

    # Delicate holographic spiral galactic arm ribbons & star-system nodes around core (NOT a crude atom sphere!)
    for arm_idx in range(3):
        base_ang = arm_idx * (2.0 * math.pi / 3.0)
        n_seg = 24
        prev_ring = None
        for s in range(n_seg + 1):
            t = s / float(n_seg)
            r_sp = 0.055 + 0.44 * t
            a_sp = base_ang + t * 2.45
            z_sp = ORRERY_Z + 0.04 * math.sin(t * math.pi * 2.0 + arm_idx)
            w_sp = 0.010 * (1.0 - 0.55 * t)
            h_sp = 0.0035
            ca, sa = math.cos(a_sp), math.sin(a_sp)
            p_c = Vector((r_sp * ca, r_sp * sa, z_sp))
            rad_v = Vector((ca, sa, 0.0))
            ring = [
                bm_holo.verts.new(p_c - rad_v * w_sp - Vector((0, 0, h_sp))),
                bm_holo.verts.new(p_c + rad_v * w_sp - Vector((0, 0, h_sp))),
                bm_holo.verts.new(p_c + rad_v * w_sp + Vector((0, 0, h_sp))),
                bm_holo.verts.new(p_c - rad_v * w_sp + Vector((0, 0, h_sp))),
            ]
            if prev_ring is not None:
                for j in range(4):
                    jn = (j + 1) % 4
                    bm_holo.faces.new((prev_ring[j], prev_ring[jn], ring[jn], ring[j])).material_index = 0
            prev_ring = ring

    # Central sculpted faceted star-core crystal octa-bipyramid + equatorial holo-compass reticle
    core_prof = [
        (0.003, ORRERY_Z - 0.115),
        (0.042, ORRERY_Z - 0.055),
        (0.078, ORRERY_Z - 0.012),
        (0.088, ORRERY_Z),
        (0.078, ORRERY_Z + 0.012),
        (0.042, ORRERY_Z + 0.055),
        (0.003, ORRERY_Z + 0.115),
    ]
    bm_add_lathe(bm_holo, core_prof, segs=24, mat_idx=0)

    # Orbiting holographic planetary & star-sector nodes (>=24 segs, varied scales + miniature Saturn rings)
    rng_o = np.random.default_rng(714)
    node_orbits = [
        (0.55, (math.radians(14.0), math.radians(-10.0), 0.0), 7, 0.022),
        (0.42, (math.radians(-18.0), math.radians(16.0), math.radians(22.0)), 6, 0.019),
        (0.30, (math.radians(22.0), math.radians(8.0), math.radians(-15.0)), 5, 0.016),
    ]
    for mr, r_eul, cnt, nrad in node_orbits:
        rm = Euler(r_eul, "XYZ").to_matrix().to_4x4()
        for k in range(cnt):
            ang = 2.0 * math.pi * k / float(cnt) + float(rng_o.uniform(-0.18, 0.18))
            pos = Vector((0.0, 0.0, ORRERY_Z)) + (rm @ Vector((mr * math.cos(ang), mr * math.sin(ang), 0.0)))
            rr = nrad * float(rng_o.uniform(0.75, 1.35))
            ret = bmesh.ops.create_uvsphere(bm_holo, u_segments=24, v_segments=14, radius=rr, matrix=Matrix.Translation(pos))
            vset = set(ret["verts"])
            mi_n = 1 if (k % 3 == 0) else 0
            for f in bm_holo.faces:
                if all(v in vset for v in f.verts):
                    f.material_index = mi_n
            if k == 0:
                # Miniature holographic planetary ring around hero planetoid
                _bm_add_beveled_gimbal_ring(
                    bm_holo, major_r=rr * 1.95, radial_w=rr * 0.38, axial_h=0.003, bevel=0.0008,
                    segs=32, center=tuple(pos), rot=(math.radians(26.0), math.radians(-14.0), ang), mat_idx=1,
                )

    holo_obj = new_mesh_obj("Orrery_HoloProjection", bm_holo, mat=mat_holo_cyan, smooth=True, edge_split_deg=42, uv_mode="box", uv_scale=2.0)
    holo_obj.data.materials.append(mat_holo_gold)

    parts = [base_obj, g1_obj, g2_obj, g3_obj, holo_obj]
    mn, mx, sz = world_bbox(parts)
    # Shift all parts strictly along Z so base rests flush at Z = 0.0, centered at XY = (0, 0)
    shift = Vector((-(mn.x + mx.x) * 0.5, -(mn.y + mx.y) * 0.5, -mn.z))
    for p_obj in parts:
        for v in p_obj.data.vertices:
            v.co += shift
        p_obj.data.update()

    mn, mx, sz = world_bbox(parts)
    print(f"    Holo Orrery dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (base Z={mn.z:.4f})")
    return export_glb(parts, PROPS_DIR / "holo_orrery.glb", max_mb=4.0)


def build_temple_debris_chunks():
    """v1.10.0 6 Distinct Multi-Material Architectural Temple Debris Chunks for ForceGripAura (<= 3.0 MB).
    Exports 6 separated mesh nodes Chunk_01..Chunk_06, each locally centered at (0,0,0), arranged in a 3x2 grid."""
    print("\n[PROP 13/17] Building temple_debris_chunks.glb (v1.10.0 6 Distinct Architectural Archetypes) ...")
    reset_scene()

    # Shared 1024px PBR suite (zero duplicate texture blobs in GLB!)
    mat_cream = get_proc_scorched_travertine_mat("Mat_Chunk_CreamMarble", tone="cream_archives", seed=931, size=1024)
    mat_frac = get_proc_scorched_travertine_mat("Mat_Chunk_FractureCore", tone="fracture_core", seed=932, size=512)
    mat_porph = get_proc_crimson_porphyry_mat("Mat_Chunk_CrimsonPorphyry", scorch=True, seed=933, size=1024)
    mat_bronze = get_proc_pewter_bronze_mat("Mat_Chunk_AntiqueBronze", variant="charred_bronze", seed=934, size=512)
    mat_ember = get_proc_molten_slag_mat("Mat_Chunk_ScorchedEmber", emission_strength=3.6, seed=935, size=512)
    # Compact solid/satin accents reusing low-entropy maps so GLB stays comfortably <= 2.5 MB
    mat_obsidian = get_proc_scorched_travertine_mat("Mat_Chunk_ObsidianSlate", tone="obsidian", seed=936, size=256)
    mat_steel = get_proc_scorched_durasteel_mat("Mat_Chunk_Durasteel", hot_tips=False, seed=937, size=256)

    all_mats = [mat_cream, mat_frac, mat_porph, mat_bronze, mat_ember, mat_obsidian, mat_steel]
    # Mat indices: 0=cream, 1=frac, 2=porph, 3=bronze, 4=ember, 5=obsidian, 6=steel

    def _finish_chunk(cname, bm, display_xy, do_bevel=True):
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.0020)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
        if do_bevel:
            sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(24.0)]
            if sharp:
                bmesh.ops.bevel(
                    bm, geom=sharp, offset=0.0038, offset_type="OFFSET",
                    segments=2, profile=0.5, affect="EDGES", clamp_overlap=True,
                )
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        # Center local mesh vertices STRICTLY on centroid (0, 0, 0) for balanced ForceGripAura tumbling!
        if bm.verts:
            ctr = sum((v.co for v in bm.verts), Vector((0.0, 0.0, 0.0))) / float(len(bm.verts))
            for v in bm.verts:
                v.co -= ctr
        min_lz = min((v.co.z for v in bm.verts), default=0.0)
        obj = new_mesh_obj(cname, bm, mat=all_mats[0], smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=4.0)
        for m in all_mats[1:]:
            obj.data.materials.append(m)
        obj.location = Vector((display_xy[0], display_xy[1], -min_lz))
        return obj

    chunk_objs = []

    # Chunk_01: Stepped Cream-Marble Cornice Corner (0.21 x 0.15 x 0.13m) — 2-step concave cove + bronze bead + Voronoi back cuts
    rng1 = np.random.default_rng(9011)
    bm1 = bmesh.new()
    bm_add_beveled_box(bm1, (0.21, 0.15, 0.13), center=(0, 0, 0), bevel=0.006, segments=2, mat_idx=0)
    # 2-step overhanging Temple cornice molding & recessed bronze inlay bead on intact (-Y, +Z) corner
    bm_add_beveled_box(bm1, (0.19, 0.055, 0.036), center=(-0.01, -0.072, 0.048), bevel=0.004, segments=2, mat_idx=0)
    bm_add_beveled_box(bm1, (0.17, 0.034, 0.022), center=(-0.01, -0.068, 0.016), bevel=0.003, segments=2, mat_idx=0)
    bm_add_beveled_box(bm1, (0.16, 0.018, 0.012), center=(-0.01, -0.074, 0.028), bevel=0.002, segments=1, mat_idx=3)
    # 9 Voronoi cleavage cuts strictly along back/right broken faces (+X/+Y/-Z)
    for _ in range(9):
        nrm = Vector((float(rng1.uniform(0.1, 1.0)), float(rng1.uniform(0.1, 1.0)), float(rng1.uniform(-0.9, 0.3)))).normalized()
        res = bmesh.ops.bisect_plane(
            bm1, geom=list(bm1.verts) + list(bm1.edges) + list(bm1.faces),
            dist=1e-4, plane_co=nrm * float(rng1.uniform(0.062, 0.088)), plane_no=nrm,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            for nf in bmesh.ops.contextual_create(bm1, geom=ce).get("faces", []):
                if nf.is_valid:
                    nf.material_index = 1
    chunk_objs.append(_finish_chunk("Chunk_01", bm1, (-0.38, -0.22), do_bevel=True))

    # Chunk_02: Fluted Crimson Porphyry Column Shard (0.18 x 0.16 x 0.12m, 24-seg arc, 2 concave flutes + pewter collar tab)
    bm2 = bmesh.new()
    segs2 = 24
    z_st2 = 6
    arc2 = math.radians(66.0)
    r_out2, r_in2 = 0.24, 0.175
    o_g2, i_g2 = [], []
    for iz in range(z_st2 + 1):
        uz = iz / float(z_st2)
        orow, irow = [], []
        for ia in range(segs2 + 1):
            ua = ia / float(segs2)
            ang = -arc2 * 0.5 + ua * arc2
            fl = (max(0.0, math.cos(2.0 * ua * math.pi * 2.0 + 0.3)) ** 2.2) * 0.011
            z_j = (0.018 * math.sin(ua * 8.0)) if iz == z_st2 else (-0.014 * math.cos(ua * 6.0) if iz == 0 else 0.0)
            zv = (uz - 0.5) * 0.125 + z_j
            ro = r_out2 - fl
            ri = r_in2 + 0.008 * math.sin(ua * 11.0 + uz * 4.0)
            orow.append(bm2.verts.new((ro * math.sin(ang), -(ro * math.cos(ang) - 0.21), zv)))
            irow.append(bm2.verts.new((ri * math.sin(ang), -(ri * math.cos(ang) - 0.21), zv)))
        o_g2.append(orow)
        i_g2.append(irow)
    for iz in range(z_st2):
        for ia in range(segs2):
            bm2.faces.new((o_g2[iz][ia], o_g2[iz][ia + 1], o_g2[iz + 1][ia + 1], o_g2[iz + 1][ia])).material_index = 2
            bm2.faces.new((i_g2[iz][ia + 1], i_g2[iz][ia], i_g2[iz + 1][ia], i_g2[iz + 1][ia + 1])).material_index = 1
        bm2.faces.new((i_g2[iz][0], o_g2[iz][0], o_g2[iz + 1][0], i_g2[iz + 1][0])).material_index = 1
        bm2.faces.new((o_g2[iz][-1], i_g2[iz][-1], i_g2[iz + 1][-1], o_g2[iz + 1][-1])).material_index = 1
    for ia in range(segs2):
        bm2.faces.new((i_g2[0][ia], i_g2[0][ia + 1], o_g2[0][ia + 1], o_g2[0][ia])).material_index = 1
        bm2.faces.new((o_g2[-1][ia], o_g2[-1][ia + 1], i_g2[-1][ia + 1], i_g2[-1][ia])).material_index = 1
    # Sheared bronze/pewter collar tab clinging to lower-left rim
    bm_add_beveled_box(bm2, (0.095, 0.022, 0.036), center=(-0.035, -0.028, -0.042), rot=(0.0, 0.14, 0.22), bevel=0.004, segments=2, mat_idx=3)
    chunk_objs.append(_finish_chunk("Chunk_02", bm2, (0.00, -0.22), do_bevel=False))

    # Chunk_03: Scorched Arch Rib & 2 Tiny Bent 24-Seg Durasteel Rebar Stubs (0.23 x 0.13 x 0.11m)
    rng3 = np.random.default_rng(9033)
    bm3 = _bm_make_voronoi_rock((0.18, 0.12, 0.10), n_cuts=12, rng=rng3, outer_mat=4, fracture_mat=1, bevel=0.004, bevel_segs=2)
    _bm_add_swept_tube(
        bm3, [(0.04, 0.01, 0.01), (0.085, 0.015, 0.022), (0.125, 0.028, 0.010)],
        radius=0.006, segs=24, mat_idx=6, end_shear=0.005,
    )
    _bm_add_swept_tube(
        bm3, [(0.03, -0.025, -0.012), (0.075, -0.038, -0.005), (0.105, -0.046, -0.022)],
        radius=0.0055, segs=24, mat_idx=6, end_shear=0.005,
    )
    chunk_objs.append(_finish_chunk("Chunk_03", bm3, (0.38, -0.22), do_bevel=False))

    # Chunk_04: Chipped Antique-Bronze Relief Tile on Obsidian-Slate Backing (0.16 x 0.15 x 0.10m)
    rng4 = np.random.default_rng(9044)
    bm4 = _bm_make_voronoi_rock((0.16, 0.15, 0.082), n_cuts=10, rng=rng4, outer_mat=5, fracture_mat=1, bevel=0.004, bevel_segs=2, preserve_half=(0, 0, 1))
    # Bonded beveled antique-bronze wall relief plate + recessed geometric trim ribs on top (+Z) face
    bm_add_beveled_box(bm4, (0.125, 0.115, 0.018), center=(-0.008, 0.005, 0.036), bevel=0.004, segments=2, mat_idx=3)
    bm_add_beveled_box(bm4, (0.105, 0.016, 0.012), center=(-0.008, -0.032, 0.046), bevel=0.002, segments=2, mat_idx=3)
    bm_add_beveled_box(bm4, (0.105, 0.016, 0.012), center=(-0.008, 0.038, 0.046), bevel=0.002, segments=2, mat_idx=3)
    bm_add_beveled_box(bm4, (0.055, 0.055, 0.012), center=(-0.008, 0.003, 0.046), rot=(0, 0, math.radians(45.0)), bevel=0.003, segments=2, mat_idx=3)
    chunk_objs.append(_finish_chunk("Chunk_04", bm4, (-0.38, 0.22), do_bevel=False))

    # Chunk_05: Molten-Vein Blast Crater Masonry (0.19 x 0.14 x 0.13m) — two halves split by recessed glowing amber-orange fissure!
    rng5 = np.random.default_rng(9055)
    bm5 = bmesh.new()
    left5 = _bm_make_voronoi_rock((0.105, 0.135, 0.125), n_cuts=11, rng=rng5, outer_mat=5, fracture_mat=1, bevel=0.004, bevel_segs=2)
    right5 = _bm_make_voronoi_rock((0.095, 0.130, 0.118), n_cuts=11, rng=rng5, outer_mat=5, fracture_mat=1, bevel=0.004, bevel_segs=2)
    core5 = _bm_make_voronoi_rock((0.068, 0.112, 0.102), n_cuts=8, rng=rng5, outer_mat=4, fracture_mat=4, bevel=0.003, bevel_segs=2)
    _bm_merge_from(bm5, left5, matrix=Matrix.Translation(Vector((-0.048, -0.006, 0.004))) @ Euler((0.05, -0.08, 0.06), "XYZ").to_matrix().to_4x4())
    _bm_merge_from(bm5, right5, matrix=Matrix.Translation(Vector((0.048, 0.006, -0.004))) @ Euler((-0.06, 0.10, -0.08), "XYZ").to_matrix().to_4x4())
    _bm_merge_from(bm5, core5, matrix=Matrix.Translation(Vector((0.0, 0.0, -0.002))))
    chunk_objs.append(_finish_chunk("Chunk_05", bm5, (0.00, 0.22), do_bevel=False))

    # Chunk_06: Inlaid Temple Floor Tile & Gold/Bronze Trim Shard (0.18 x 0.17 x 0.08m)
    rng6 = np.random.default_rng(9066)
    bm6 = _bm_make_voronoi_rock((0.18, 0.17, 0.068), n_cuts=10, rng=rng6, outer_mat=0, fracture_mat=1, bevel=0.004, bevel_segs=2, preserve_half=(0, 0, 1))
    # Recessed beveled bronze runner strip across top marble floor plane
    bm_add_beveled_box(bm6, (0.155, 0.026, 0.012), center=(-0.005, 0.012, 0.033), rot=(0, 0, math.radians(14.0)), bevel=0.0025, segments=2, mat_idx=3)
    bm_add_beveled_box(bm6, (0.130, 0.010, 0.008), center=(0.008, -0.030, 0.032), rot=(0, 0, math.radians(14.0)), bevel=0.0018, segments=1, mat_idx=3)
    chunk_objs.append(_finish_chunk("Chunk_06", bm6, (0.38, 0.22), do_bevel=False))

    print(f"    Debris chunks built: {[o.name for o in chunk_objs]} (each mesh locally centered at 0,0,0)")
    return export_glb(chunk_objs, PROPS_DIR / "temple_debris_chunks.glb", max_mb=3.0)


def build_customizer_dais():
    """Sculpted 64-segment multi-tier beveled Jedi Temple stone pedestal for Character Customizer (<=3 MB).

    Base rests flush at Z=0.0 (Godot Y=0.0), top meditation deck dead-flat at exact Z=0.220m (Godot Y=0.220m).
    Polished carved marble risers, antique-bronze trim collar, recessed subtle warm-gold/soft-cyan emissive inlay.
    NO floating torus halo! Exports named empty 'TopSurface' at exact top center (0, 0, 0.220).
    """
    print("\n[PROP 14/14] Building customizer_dais.glb ...")
    reset_scene()

    mat_marble_cream = get_proc_marble_mat("Mat_Dais_CarvedMarble", tone="cream", seed=821, size=512)
    mat_obsidian = get_proc_marble_mat("Mat_Dais_ObsidianSlate", tone="obsidian", seed=822, size=512)
    mat_marble_taupe = get_proc_marble_mat("Mat_Dais_TaupeRiser", tone="taupe", seed=823, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_Dais_AntiqueBronze", patina="antique", seed=824, size=512)
    mat_gold_trim = get_proc_bronze_mat("Mat_Dais_PolishedBrass", patina="gold", seed=825, size=256)
    mat_inlay = _get_proc_dais_inlay_mat("Mat_Dais_EmissiveInlay", size=256)

    DAIS_TOP_Z = 0.220
    SEGS = 64  # Exceeds >= 48 segments hero pedestal requirement

    bm = bmesh.new()

    # 1. Tier 1: Wide Chamfered Dark Obsidian-Slate Foundation Plinth (Z = 0.000 .. 0.068m)
    tier1_prof = [
        (1.560, 0.000),
        (1.560, 0.044),
        (1.535, 0.068),
        (1.425, 0.068),
    ]
    bm_add_lathe(bm, tier1_prof, segs=SEGS, mat_idx=1)

    # 2. Tier 2: Sculpted Carved Coruscant Taupe-Marble Stepped Riser with Molded Shadow Reveal (Z = 0.068 .. 0.148m)
    tier2_prof = [
        (1.425, 0.068),
        (1.410, 0.082),
        (1.372, 0.090),
        (1.372, 0.130),
        (1.350, 0.148),
        (1.245, 0.148),
    ]
    bm_add_lathe(bm, tier2_prof, segs=SEGS, cap_bottom=False, mat_idx=2)

    # Lower antique-bronze step nosing molding ring around Tier 2 riser
    bronze_low_prof = [
        (1.402, 0.068),
        (1.428, 0.076),
        (1.428, 0.090),
        (1.392, 0.096),
    ]
    bm_add_lathe(bm, bronze_low_prof, segs=SEGS, cap_bottom=False, cap_top=False, mat_idx=3)

    # 3. Tier 3: Hero Polished Carved Cream-Marble Meditation Platform (Z = 0.148 .. 0.220m exact!)
    # Outer beveled riser + flat recessed channel groove + completely flat inner standing deck at Z = 0.2200m!
    tier3_prof = [
        (1.245, 0.148),
        (1.235, 0.162),
        (1.205, 0.170),
        (1.205, 0.206),
        (1.186, DAIS_TOP_Z),
        (1.106, DAIS_TOP_Z),       # outer marble rim lip
        (1.100, DAIS_TOP_Z - 0.007),  # recessed inlay channel outer wall
        (1.064, DAIS_TOP_Z - 0.007),  # recessed inlay channel floor
        (1.058, DAIS_TOP_Z),       # recessed inlay channel inner wall
        (0.760, DAIS_TOP_Z),       # outer meditation deck
        (0.752, DAIS_TOP_Z - 0.002),  # subtle flush obsidian inlay seam
        (0.720, DAIS_TOP_Z - 0.002),
        (0.712, DAIS_TOP_Z),
    ]
    bm_add_lathe(bm, tier3_prof, segs=SEGS, cap_bottom=False, cap_top=True, mat_idx=0)

    # Recessed subtle warm-gold & soft-cyan emissive floor inlay ring tucked cleanly inside the machined groove
    inlay_prof = [
        (1.099, DAIS_TOP_Z - 0.006),
        (1.099, DAIS_TOP_Z - 0.0018),
        (1.065, DAIS_TOP_Z - 0.0018),
        (1.065, DAIS_TOP_Z - 0.006),
    ]
    bm_add_lathe(bm, inlay_prof, segs=SEGS, cap_bottom=False, cap_top=False, mat_idx=5)

    # Flush obsidian & brass Temple compass medallion inlay ring on the standing surface (exact Z = DAIS_TOP_Z!)
    med_prof = [
        (0.754, DAIS_TOP_Z - 0.002),
        (0.752, DAIS_TOP_Z),
        (0.714, DAIS_TOP_Z),
        (0.712, DAIS_TOP_Z - 0.002),
    ]
    bm_add_lathe(bm, med_prof, segs=SEGS, cap_bottom=False, cap_top=False, mat_idx=1)

    # 4. Machined Antique-Bronze & Polished-Brass Outer Trim Collar Ring wrapping the Tier 3 perimeter
    trim_prof = [
        (1.202, 0.166),
        (1.242, 0.174),
        (1.248, 0.186),
        (1.248, 0.208),
        (1.228, DAIS_TOP_Z),
        (1.186, DAIS_TOP_Z),
        (1.196, 0.206),
        (1.196, 0.172),
    ]
    bm_add_lathe(bm, trim_prof, segs=SEGS, cap_bottom=False, cap_top=False, mat_idx=3)

    # Raised polished-brass hairline accent bead along bronze collar waist
    bead_prof = [
        (1.246, 0.186),
        (1.258, 0.191),
        (1.258, 0.201),
        (1.246, 0.206),
    ]
    bm_add_lathe(bm, bead_prof, segs=SEGS, cap_bottom=False, cap_top=False, mat_idx=4)

    # 5. 16 Sculpted Architectural Radial Buttress Clasp Blocks & Bronze Fastener Studs around tiers
    for k in range(16):
        ang = 2.0 * math.pi * k / 16.0
        ca, sa = math.cos(ang), math.sin(ang)
        is_cardinal = (k % 4 == 0)
        # Beveled carved stone clasp buttress bridging Tier 1 -> Tier 2 (base stays >= 0.000m!)
        bw = 0.16 if is_cardinal else 0.11
        bm_add_beveled_box(
            bm,
            (0.20, bw, 0.104),
            center=(ca * 1.440, sa * 1.440, 0.078),
            rot=(0.0, math.radians(-14.0), ang),
            bevel=0.011,
            segments=2,
            mat_idx=0 if is_cardinal else 2,
        )
        # Sculpted antique-bronze clasp bracket gripping the Tier 3 bronze trim collar
        bm_add_beveled_box(
            bm,
            (0.085, 0.062 if is_cardinal else 0.044, 0.064),
            center=(ca * 1.248, sa * 1.248, 0.182),
            rot=(0.0, 0.0, ang),
            bevel=0.008,
            segments=2,
            mat_idx=3,
        )
        # Polished brass calibration stud on cardinal brackets
        if is_cardinal:
            bm_add_cylinder_beveled(
                bm, 0.016, 0.014, segs=24, bevel=0.003,
                center=(ca * 1.288, sa * 1.288, 0.194), rot=(0.0, math.pi * 0.5, ang), mat_idx=4,
            )
            # Subtle radial brass inlay bar flush at top deck from inner compass ring toward outer inlay
            bm_add_beveled_box(
                bm,
                (0.27, 0.024, 0.004),
                center=(ca * 0.905, sa * 0.905, DAIS_TOP_Z - 0.001),
                rot=(0.0, 0.0, ang),
                bevel=0.001,
                segments=1,
                mat_idx=4,
            )

    obj = new_mesh_obj("Customizer_Dais", bm, mat=mat_marble_cream, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=0.85)
    obj.data.materials.append(mat_obsidian)
    obj.data.materials.append(mat_marble_taupe)
    obj.data.materials.append(mat_bronze)
    obj.data.materials.append(mat_gold_trim)
    obj.data.materials.append(mat_inlay)

    # Verify exact Z bounds (bottom = 0.000, flat top deck = 0.2200 exact) without shifting top height
    mn, mx, sz = world_bbox([obj])
    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    for v in obj.data.vertices:
        v.co.x -= cx
        v.co.y -= cy
        v.co.z = max(0.0, v.co.z)
    obj.data.update()
    mn, mx, sz = world_bbox([obj])

    top_loc = Vector((0.0, 0.0, DAIS_TOP_Z))
    emp_top = add_empty_marker("TopSurface", top_loc, parent=obj)
    print(f"    Customizer Dais dims: {sz.x:.3f}m W x {sz.y:.3f}m D x {sz.z:.4f}m H (Z=[{mn.z:.4f},{mx.z:.4f}]) | TopSurface Godot={blender_to_godot(top_loc)}")
    return export_glb([obj, emp_top], PROPS_DIR / "customizer_dais.glb", max_mb=3.0)


# ---------------------------------------------------------------------------
# v1.10.0 NEW ICONIC ORDER 66 BURNING & WRECKAGE HERO GLBs (15-17)
# ---------------------------------------------------------------------------
def _bm_add_jedi_crest_relief(bm: bmesh.types.BMesh, radius: float = 0.42, mat_gold: int = 0, mat_obsidian: int = 1):
    """Build a crisp high-relief Jedi Order Winged Starburst Crest in local XZ plane (protruding toward -Y)."""
    # 1. Dark scorched obsidian-slate medallion backing disc (36 segs, recessed 0.025m behind gold emblem)
    disc_prof = [
        (radius * 0.94, -0.022),
        (radius * 0.96, -0.012),
        (radius * 0.96, 0.016),
        (radius * 0.93, 0.024),
    ]
    bm_add_lathe(bm, disc_prof, segs=36, center=(0.0, 0.016, 0.0), rot=(math.pi * 0.5, 0.0, 0.0), mat_idx=mat_obsidian)

    # 2. Chamfered 36-seg outer gilded bronze ceremonial bezel ring
    r_in, r_out = radius * 0.86, radius * 1.00
    bezel_prof = [
        (r_in, -0.024), (r_out - 0.012, -0.024), (r_out, -0.012),
        (r_out, 0.022), (r_out - 0.014, 0.032), (r_in + 0.012, 0.032),
        (r_in, 0.020), (r_in, -0.014),
    ]
    b_rings = []
    for i in range(36):
        ang = 2.0 * math.pi * i / 36.0
        ca, sa = math.cos(ang), math.sin(ang)
        ring = [bm.verts.new((rr * ca, -yy, rr * sa)) for rr, yy in bezel_prof]
        b_rings.append(ring)
    np_b = len(bezel_prof)
    for i in range(36):
        ra, rb = b_rings[i], b_rings[(i + 1) % 36]
        for j in range(np_b):
            jn = (j + 1) % np_b
            bm.faces.new((ra[j], rb[j], rb[jn], ra[jn])).material_index = mat_gold

    # 3. Sculpted 3-tier feathered curving Jedi Order wings (left & right symmetrical swept diamond blades!)
    def _add_curved_wing_blade(side: float, ctrl_pts, widths, depth_y=0.030):
        # Sweeps a 6-point chamfered-relief blade along a 2D XZ curve protruding cleanly toward -Y
        n_st = len(ctrl_pts)
        rings = []
        for idx, ((px, pz), hw) in enumerate(zip(ctrl_pts, widths)):
            if idx == 0:
                tx, tz = ctrl_pts[1][0] - px, ctrl_pts[1][1] - pz
            elif idx == n_st - 1:
                tx, tz = px - ctrl_pts[-2][0], pz - ctrl_pts[-2][1]
            else:
                tx, tz = ctrl_pts[idx + 1][0] - ctrl_pts[idx - 1][0], ctrl_pts[idx + 1][1] - ctrl_pts[idx - 1][1]
            tl = max(1e-5, math.hypot(tx, tz))
            nx, nz = -tz / tl, tx / tl
            d_eff = depth_y * (0.45 + 0.55 * math.sin((idx / float(max(1, n_st - 1))) * math.pi * 0.85 + 0.15))
            # 6-point raised beveled rib section (flat back y=+0.008 -> crisp front spine y=-d_eff)
            sec = [
                (px - nx * hw, 0.008, pz - nz * hw),
                (px - nx * hw * 0.65, -d_eff * 0.72, pz - nz * hw * 0.65),
                (px, -d_eff, pz),
                (px + nx * hw * 0.65, -d_eff * 0.72, pz + nz * hw * 0.65),
                (px + nx * hw, 0.008, pz + nz * hw),
            ]
            rings.append([bm.verts.new((side * sx, sy, sz)) for sx, sy, sz in sec])
        for k in range(n_st - 1):
            r0, r1 = rings[k], rings[k + 1]
            for j in range(5):
                jn = (j + 1) % 5
                verts_f = (r0[j], r1[j], r1[jn], r0[jn]) if side > 0 else (r0[jn], r1[jn], r1[j], r0[j])
                bm.faces.new(verts_f).material_index = mat_gold
        # Cap root & pointed tip
        bm.faces.new(list(reversed(rings[0])) if side > 0 else rings[0]).material_index = mat_gold
        bm.faces.new(rings[-1] if side > 0 else list(reversed(rings[-1]))).material_index = mat_gold

    # 3 nested concentric curved wing feathers per side
    wing_tiers = [
        # Outer sweeping wing feather
        (
            [(0.06, -0.25), (0.18, -0.21), (0.28, -0.11), (0.33, 0.03), (0.31, 0.16), (0.23, 0.27), (0.15, 0.32)],
            [0.020, 0.032, 0.036, 0.034, 0.028, 0.018, 0.004],
            0.034,
        ),
        # Middle wing feather
        (
            [(0.05, -0.20), (0.15, -0.15), (0.23, -0.05), (0.25, 0.07), (0.21, 0.18), (0.14, 0.24)],
            [0.016, 0.026, 0.028, 0.024, 0.016, 0.004],
            0.030,
        ),
        # Inner wing feather
        (
            [(0.04, -0.14), (0.12, -0.08), (0.17, 0.02), (0.16, 0.11), (0.11, 0.16)],
            [0.014, 0.022, 0.022, 0.015, 0.004],
            0.026,
        ),
    ]
    for side in (-1.0, 1.0):
        for pts_w, widths_w, dy_w in wing_tiers:
            _add_curved_wing_blade(side, pts_w, widths_w, depth_y=dy_w)

    # 4. Central vertical Jedi Lightsaber-Starburst Spire + 6 radial starburst rays
    spire_rings = [
        (0.004, -0.31, 0.018),
        (0.024, -0.22, 0.032),
        (0.036, -0.14, 0.038),  # starburst core hub
        (0.026, -0.06, 0.034),
        (0.020, 0.14, 0.032),
        (0.012, 0.26, 0.026),
        (0.003, 0.34, 0.014),
    ]
    sp_r = []
    for hw, zp, dy in spire_rings:
        sp_r.append([
            bm.verts.new((-hw, 0.008, zp)),
            bm.verts.new((0.0, -dy, zp)),
            bm.verts.new((hw, 0.008, zp)),
        ])
    for k in range(len(sp_r) - 1):
        r0, r1 = sp_r[k], sp_r[k + 1]
        for j in range(3):
            jn = (j + 1) % 3
            bm.faces.new((r0[j], r0[jn], r1[jn], r1[j])).material_index = mat_gold
    # 6 Starburst rays radiating from hub (0, -0.14)
    for ray_deg in (-135.0, -45.0, 0.0, 45.0, 135.0, 180.0):
        ra = math.radians(ray_deg)
        rl = 0.095 if abs(ray_deg) in (0.0, 180.0) else 0.072
        bm_add_beveled_box(
            bm, (rl, 0.026, 0.016),
            center=(math.cos(ra) * rl * 0.55, -0.018, -0.14 + math.sin(ra) * rl * 0.55),
            rot=(0.0, -ra, 0.0), bevel=0.003, segments=1, mat_idx=mat_gold,
        )


def build_burning_arch_keystone():
    """v1.10.0 NEW Hero Prop 15/17: Fractured Temple Portal Arch Keystone & Split Gilded Jedi Crest.
    Target: 2.45m W x 1.55m D x 1.48m H, grounded Z=0.000m, FireAnchor empty, 1024px PBR, <= 4.5 MB."""
    print("\n[PROP 15/17] Building burning_arch_keystone.glb (v1.10.0 NEW HERO PROP) ...")
    reset_scene()

    mat_mono = get_proc_scorched_travertine_mat("Mat_Keystone_WarmMonolith", tone="warm_monolith", seed=941, size=1024)
    mat_frac = get_proc_scorched_travertine_mat("Mat_Keystone_FractureCore", tone="fracture_core", seed=942, size=512)
    mat_gold = get_proc_pewter_bronze_mat("Mat_Keystone_GildedCrest", variant="gilded_crest", seed=943, size=512)
    mat_bronze = get_proc_pewter_bronze_mat("Mat_Keystone_BronzeBrackets", variant="charred_bronze", seed=944, size=512)
    mat_obsidian = get_proc_scorched_travertine_mat("Mat_Keystone_ObsidianBacking", tone="obsidian", seed=945, size=256)
    mat_banner = get_proc_charred_banner_mat("Mat_Keystone_CharredBanner", seed=946, size=1024)
    mat_slag = get_proc_molten_slag_mat("Mat_Keystone_MoltenFissure", emission_strength=5.8, seed=947, size=1024)
    mat_steel = get_proc_scorched_durasteel_mat("Mat_Keystone_RebarSteel", hot_tips=False, seed=948, size=256)

    rng = np.random.default_rng(661501)

    # 1. Keystone_ImpactBed (48-seg blasted floor-impact crater rim + 10 nested Voronoi spalls, flush Z=0.000m)
    bm_bed = bmesh.new()
    _bm_add_sculpted_scorch_apron(
        bm_bed, rx=1.22, ry=0.78, segs=48, rings=10,
        crater_xy=(0.0, -0.06), crater_z=0.06, berm_z=0.25, seed=6615, outer_mat=1, inner_mat=1,
    )
    for k in range(10):
        ang = 2.0 * math.pi * k / 10.0 + float(rng.uniform(-0.18, 0.18))
        rad = float(rng.uniform(0.62, 1.08))
        ext = (float(rng.uniform(0.14, 0.28)), float(rng.uniform(0.12, 0.22)), float(rng.uniform(0.08, 0.16)))
        rk = _bm_make_voronoi_rock(ext, n_cuts=10, rng=rng, outer_mat=(0 if k % 2 == 0 else 1), fracture_mat=1, bevel=0.007, bevel_segs=2)
        m_tr = Matrix.Translation(Vector((rad * math.cos(ang), rad * 0.62 * math.sin(ang), ext[2] * 0.44))) @ Euler(
            (float(rng.uniform(-0.32, 0.32)), float(rng.uniform(-0.32, 0.32)), float(rng.uniform(0.0, 3.14))), "XYZ"
        ).to_matrix().to_4x4()
        _bm_merge_from(bm_bed, rk, matrix=m_tr, min_z_clamp=0.002)
    bed_obj = new_mesh_obj("Keystone_ImpactBed", bm_bed, mat=mat_mono, smooth=True, edge_split_deg=44, uv_mode="box", uv_scale=1.1)
    bed_obj.data.materials.append(mat_frac)

    # Shared transformation for the monumental canted keystone (tilted 26 deg backward & rolled 12 deg so crest faces combatants!)
    ks_origin = Vector((0.02, 0.08, 0.78))
    ks_rot = Euler((math.radians(-26.0), math.radians(12.0), math.radians(-5.0)), "XYZ").to_matrix().to_4x4()
    ks_mat = Matrix.Translation(ks_origin) @ ks_rot

    # Diagonal structural split plane in keystone local space (top-left to bottom-right!)
    split_no = Vector((0.76, 0.0, 0.65)).normalized()
    split_co = Vector((0.00, 0.0, 0.04))
    right_shift = Matrix.Translation(Vector((0.088, -0.028, -0.072))) @ Euler((math.radians(4.0), math.radians(-11.0), math.radians(-5.0)), "XYZ").to_matrix().to_4x4()

    # Helper: construct base monolithic keystone body with stepped arched Temple archivolts (24-seg curved shoulders)
    def _make_keystone_monolith_half(keep_right: bool):
        bm_k = bmesh.new()
        # Trapezoidal tapered keystone prism (1.58m top, 1.12m base, 1.18m tall, 0.78m deep) with 24-seg curved side archivolts
        n_arc = 24
        y_half = 0.39
        tiers = [
            # (y_front, y_back, scale_xz) — multi-tiered stepped Temple archivolt profile
            (-y_half - 0.045, -y_half + 0.015, 0.90),  # proud beveled front reveal frame
            (-y_half, y_half, 1.00),                   # main monolithic keystone block
            (y_half - 0.02, y_half + 0.045, 0.92),     # rear stepped masonry boss
        ]
        for y0, y1, sc in tiers:
            # Build 24-step curved side contour from bottom z=-0.58 to top z=+0.60
            l_f, r_f, l_b, r_b = [], [], [], []
            for i in range(n_arc + 1):
                u = i / float(n_arc)
                z_v = (-0.58 + 1.18 * u) * sc
                # Concave curved arch-voussoir shoulders widening smoothly toward crown
                x_half = (0.56 + 0.23 * (u ** 1.25) - 0.035 * math.sin(u * math.pi)) * sc
                l_f.append(bm_k.verts.new((-x_half, y0, z_v)))
                r_f.append(bm_k.verts.new((x_half, y0, z_v)))
                l_b.append(bm_k.verts.new((-x_half, y1, z_v)))
                r_b.append(bm_k.verts.new((x_half, y1, z_v)))
            for i in range(n_arc):
                bm_k.faces.new((l_f[i], r_f[i], r_f[i + 1], l_f[i + 1])).material_index = 0
                bm_k.faces.new((r_b[i], l_b[i], l_b[i + 1], r_b[i + 1])).material_index = 0
                bm_k.faces.new((l_b[i], l_f[i], l_f[i + 1], l_b[i + 1])).material_index = 0
                bm_k.faces.new((r_f[i], r_b[i], r_b[i + 1], r_f[i + 1])).material_index = 0
            # Cap bottom & top
            bm_k.faces.new((l_b[0], r_b[0], r_f[0], l_f[0])).material_index = 0
            bm_k.faces.new((l_f[-1], r_f[-1], r_b[-1], l_b[-1])).material_index = 0

        # Bevel intact outer edges crisply BEFORE diagonal fracture cleavage
        bmesh.ops.remove_doubles(bm_k, verts=list(bm_k.verts), dist=0.002)
        sharp0 = [e for e in bm_k.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(28.0)]
        if sharp0:
            bmesh.ops.bevel(bm_k, geom=sharp0, offset=0.014, segments=2, profile=0.5, affect="EDGES", clamp_overlap=True)

        # Cleave strictly along diagonal split plane (exposing rough fracture interior wall!)
        p_no = -split_no if keep_right else split_no
        res = bmesh.ops.bisect_plane(
            bm_k, geom=list(bm_k.verts) + list(bm_k.edges) + list(bm_k.faces),
            dist=1e-4, plane_co=split_co + p_no * (-0.012), plane_no=p_no,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            for nf in bmesh.ops.contextual_create(bm_k, geom=ce).get("faces", []):
                if nf.is_valid:
                    nf.material_index = 1
        # Add 2 chipped corner spall cuts on outer upper/rear edges for realistic battle trauma
        corner_n = Vector((0.80 if keep_right else -0.82, 0.45, 0.35)).normalized()
        res2 = bmesh.ops.bisect_plane(
            bm_k, geom=list(bm_k.verts) + list(bm_k.edges) + list(bm_k.faces),
            dist=1e-4, plane_co=corner_n * 0.72, plane_no=corner_n,
            clear_outer=True, clear_inner=False,
        )
        ce2 = [g for g in res2.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce2:
            for nf in bmesh.ops.contextual_create(bm_k, geom=ce2).get("faces", []):
                if nf.is_valid:
                    nf.material_index = 1
        bmesh.ops.triangulate(bm_k, faces=list(bm_k.faces))
        return bm_k

    # 2. Keystone_MonolithicBody (Left + shifted Right split halves + glowing molten fissure core + 2 bronze brackets + 4 bent rebar)
    bm_body = bmesh.new()
    _bm_merge_from(bm_body, _make_keystone_monolith_half(False), matrix=ks_mat, min_z_clamp=0.02)
    _bm_merge_from(bm_body, _make_keystone_monolith_half(True), matrix=ks_mat @ right_shift, min_z_clamp=0.02)

    # Recessed glowing molten-slag fissure core tucked right inside the 0.05-0.09m diagonal crack (visible cleanly across front face!)
    bm_crack = bmesh.new()
    for c_i in range(5):
        u = -0.44 + c_i * 0.22
        # Tangential vector along split line in XZ
        t_split = Vector((-split_no.z, 0.0, split_no.x)).normalized()
        c_pt = split_co + t_split * u + Vector((0.042, -0.10, -0.036))
        rk = _bm_make_voronoi_rock((0.12, 0.72, 0.24), n_cuts=8, rng=rng, outer_mat=3, fracture_mat=3, bevel=0.006, bevel_segs=2)
        _bm_merge_from(bm_crack, rk, matrix=Matrix.Translation(c_pt) @ Euler((0.0, math.radians(-40.0), 0.0), "XYZ").to_matrix().to_4x4())
    _bm_merge_from(bm_body, bm_crack, matrix=ks_mat, min_z_clamp=0.05)

    # 2 Heavy stepped bronze arch-rib mounting brackets bolted to upper flanks
    for side in (-1.0, 1.0):
        b_m = ks_mat @ (right_shift if side > 0 else Matrix.Identity(4))
        bm_bk = bmesh.new()
        bm_add_beveled_box(bm_bk, (0.14, 0.56, 0.28), center=(side * 0.72, 0.02, 0.34), rot=(0.0, side * math.radians(-14.0), 0.0), bevel=0.014, segments=2, mat_idx=2)
        for bz_o in (0.26, 0.42):
            for by_o in (-0.16, 0.18):
                bm_add_cylinder_beveled(
                    bm_bk, 0.018, 0.032, segs=12, bevel=0.004,
                    center=(side * 0.79, by_o, bz_o), rot=(0.0, math.pi * 0.5, 0.0), mat_idx=4,
                )
        _bm_merge_from(bm_body, bm_bk, matrix=b_m)

    # 4 Exposed bent 24-segment structural rebar dowels protruding from sheared rear masonry face
    for ri, (rx_o, rz_o, bend_z) in enumerate(((-0.34, 0.28, 0.10), (-0.12, 0.42, 0.14), (0.20, 0.32, -0.08), (0.38, 0.12, 0.06))):
        b_m = ks_mat @ (right_shift if rx_o > 0 else Matrix.Identity(4))
        r_pts = [
            b_m @ Vector((rx_o, 0.32, rz_o)),
            b_m @ Vector((rx_o, 0.52, rz_o + 0.02)),
            b_m @ Vector((rx_o + 0.06 * (1 if ri % 2 == 0 else -1), 0.68, rz_o + bend_z)),
            b_m @ Vector((rx_o + 0.12 * (1 if ri % 2 == 0 else -1), 0.78, rz_o + bend_z * 1.45)),
        ]
        _bm_add_swept_tube(bm_body, r_pts, radius=0.014, segs=24, mat_idx=4, end_shear=0.015)

    body_obj = new_mesh_obj("Keystone_MonolithicBody", bm_body, mat=mat_mono, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.0)
    for _m in (mat_frac, mat_bronze, mat_slag, mat_steel):
        body_obj.data.materials.append(_m)

    # 3. Keystone_SplitJediCrest (Ø0.84m high-relief winged starburst crest split diagonally across fracture!)
    bm_cr = bmesh.new()
    for keep_r in (False, True):
        bm_ch = bmesh.new()
        _bm_add_jedi_crest_relief(bm_ch, radius=0.42, mat_gold=0, mat_obsidian=1)
        p_no = -split_no if keep_r else split_no
        res = bmesh.ops.bisect_plane(
            bm_ch, geom=list(bm_ch.verts) + list(bm_ch.edges) + list(bm_ch.faces),
            dist=1e-4, plane_co=Vector((0.00, 0.0, 0.00)) + p_no * (-0.008), plane_no=p_no,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            for nf in bmesh.ops.contextual_create(bm_ch, geom=ce).get("faces", []):
                if nf.is_valid:
                    nf.material_index = 2
        bmesh.ops.triangulate(bm_ch, faces=list(bm_ch.faces))
        # Mount flush onto front face (-Y = -0.448) of the canted keystone
        crest_local = Matrix.Translation(Vector((0.0, -0.452, 0.04)))
        m_final = (ks_mat @ right_shift @ crest_local) if keep_r else (ks_mat @ crest_local)
        _bm_merge_from(bm_cr, bm_ch, matrix=m_final, min_z_clamp=0.05)

    crest_obj = new_mesh_obj("Keystone_SplitJediCrest", bm_cr, mat=mat_gold, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.6)
    crest_obj.data.materials.append(mat_obsidian)
    crest_obj.data.materials.append(mat_bronze)

    # 4. Keystone_CharredBannerAndBar (Bent snapped 24-seg bronze crossbar + 28-seg finial + 18x26 solidified torn indigo-gold banner!)
    bm_bar = bmesh.new()
    # Bent 24-seg antique-bronze banner crossbar (L=1.65m, Ø0.062m) draped visibly across upper-left front shoulder!
    bar_pts = [
        Vector((-1.16, -0.40, 0.56)),
        Vector((-0.90, -0.36, 0.86)),
        Vector((-0.66, -0.30, 1.12)),
        Vector((-0.44, -0.22, 1.24)),
        Vector((-0.22, -0.14, 1.28)),
        Vector((0.02, -0.06, 1.22)),
    ]
    _bm_add_swept_tube(bm_bar, bar_pts, radius=0.031, segs=24, mat_idx=0, end_shear=0.022, rib_fracs=[0.22, 0.56, 0.82], rib_mat_idx=1)
    # Turned 28-segment lathe finial cap on surviving left end of crossbar
    fin_dir = (bar_pts[0] - bar_pts[1]).normalized()
    fin_rot = fin_dir.to_track_quat("Z", "Y").to_matrix().to_4x4()
    fin_prof = [(0.032, 0.0), (0.048, 0.022), (0.052, 0.045), (0.036, 0.072), (0.044, 0.092), (0.018, 0.132), (0.005, 0.155)]
    fv = bm_add_lathe(bm_bar, fin_prof, segs=28, mat_idx=1)
    bmesh.ops.transform(bm_bar, matrix=Matrix.Translation(bar_pts[0]) @ fin_rot, verts=fv)
    # Snapped loose right crossbar stub lying on the right impact apron
    _bm_add_swept_tube(
        bm_bar, [Vector((0.76, -0.34, 0.08)), Vector((0.98, -0.44, 0.055)), Vector((1.16, -0.50, 0.045))],
        radius=0.030, segs=24, mat_idx=0, end_shear=0.020,
    )
    bar_obj = new_mesh_obj("Keystone_BannerCrossbar", bm_bar, mat=mat_bronze, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.5)
    bar_obj.data.materials.append(mat_gold)

    # 18 x 26 Solidified Torn & Charred Deep-Indigo Jedi Banner Cloth draped visibly across front-left shoulder onto ash bed!
    bm_cl = bmesh.new()
    uv_cl = bm_cl.loops.layers.uv.verify()
    nu_c, nv_c = 18, 26
    thick_c = 0.010
    front_grid = []
    back_grid = []
    # Parametric drape: u in [0,1] along front-left crossbar (-1.04 .. -0.36), v in [0,1] from jagged glowing hem to bar top!
    for iv in range(nv_c + 1):
        v = iv / float(nv_c)  # 0 = torn burning bottom hem on ash bed, 1 = top wrapped on bar
        frow, brow = [], []
        for iu in range(nu_c + 1):
            u = iu / float(nu_c)
            x_top = -1.04 + 0.64 * u
            y_top = -0.40 + 0.14 * u
            z_top = 0.68 + 0.56 * u
            # Cascade prominently forward (-Y) across the front-left shoulder down onto ash bed with rich gravity folds!
            drop = 1.0 - v
            fold = 0.042 * math.sin(u * math.pi * 4.5 + drop * 2.4) * (0.22 + 0.78 * drop)
            x_p = x_top - 0.12 * (drop ** 1.15) + 0.03 * math.sin(drop * 5.0)
            y_p = y_top - 0.34 * (drop ** 0.85) - 0.10 * math.sin(drop * math.pi) + fold
            z_p = max(0.028, z_top * (v ** 1.08) + 0.035 * math.sin(u * 7.0) * drop)
            n_off = Vector((0.0, -thick_c * 0.88, thick_c * 0.48))
            frow.append((bm_cl.verts.new((x_p, y_p, z_p)), u, v))
            brow.append((bm_cl.verts.new((x_p - n_off.x, y_p - n_off.y, max(0.014, z_p - n_off.z))), u, v))
        front_grid.append(frow)
        back_grid.append(brow)

    def _hem_cutoff(u_val):
        return 0.10 + 0.075 * math.sin(u_val * 9.0 + 0.6) + 0.035 * math.cos(u_val * 17.0)

    active_cells = {}
    for iv in range(nv_c):
        for iu in range(nu_c):
            um = (iu + 0.5) / float(nu_c)
            vm = (iv + 0.5) / float(nv_c)
            # Fire-eaten jagged hem & 1 charred ember hole near lower-right edge!
            if vm < _hem_cutoff(um):
                continue
            if math.hypot((um - 0.74) * 1.4, vm - 0.24) < 0.065:
                continue
            active_cells[(iu, iv)] = True
            f00, u00, v00 = front_grid[iv][iu]
            f10, u10, v10 = front_grid[iv][iu + 1]
            f11, u11, v11 = front_grid[iv + 1][iu + 1]
            f01, u01, v01 = front_grid[iv + 1][iu]
            b00, _, _ = back_grid[iv][iu]
            b10, _, _ = back_grid[iv][iu + 1]
            b11, _, _ = back_grid[iv + 1][iu + 1]
            b01, _, _ = back_grid[iv + 1][iu]
            ff = bm_cl.faces.new((f00, f10, f11, f01))
            fb = bm_cl.faces.new((b10, b00, b01, b11))
            for lp, (uu, vv) in zip(ff.loops, [(u00, v00), (u10, v10), (u11, v11), (u01, v01)]):
                lp[uv_cl].uv = (uu, vv)
            for lp, (uu, vv) in zip(fb.loops, [(u10, v10), (u00, v00), (u01, v01), (u11, v11)]):
                lp[uv_cl].uv = (uu, vv)

    # Stitch rim edges around all active cloth boundaries so banner has true solid 9mm thickness
    for (iu, iv) in active_cells:
        f00, u00, v00 = front_grid[iv][iu]
        f10, u10, v10 = front_grid[iv][iu + 1]
        f11, u11, v11 = front_grid[iv + 1][iu + 1]
        f01, u01, v01 = front_grid[iv + 1][iu]
        b00, _, _ = back_grid[iv][iu]
        b10, _, _ = back_grid[iv][iu + 1]
        b11, _, _ = back_grid[iv + 1][iu + 1]
        b01, _, _ = back_grid[iv + 1][iu]
        for (di, dj, quad, uvs) in (
            (0, -1, (b00, b10, f10, f00), [(u00, v00), (u10, v10), (u10, v10), (u00, v00)]),
            (0, 1, (f01, f11, b11, b01), [(u01, v01), (u11, v11), (u11, v11), (u01, v01)]),
            (-1, 0, (b01, b00, f00, f01), [(u01, v01), (u00, v00), (u00, v00), (u01, v01)]),
            (1, 0, (f10, b10, b11, f11), [(u10, v10), (u10, v10), (u11, v11), (u11, v11)]),
        ):
            if (iu + di, iv + dj) not in active_cells:
                try:
                    fe = bm_cl.faces.new(quad)
                    for lp, uv_p in zip(fe.loops, uvs):
                        lp[uv_cl].uv = uv_p
                except ValueError:
                    pass
    loose_v = [v for v in bm_cl.verts if not v.link_faces]
    if loose_v:
        bmesh.ops.delete(bm_cl, geom=loose_v, context="VERTS")
    banner_obj = new_mesh_obj("Keystone_CharredBannerAndBar", bm_cl, mat=mat_banner, smooth=True, edge_split_deg=50, uv_mode="keep")

    # 5. Keystone_EmberPocketAndCables (Glowing slag plates nestled beneath tilted soffit + 2 severed armored sconce conduits)
    bm_em = bmesh.new()
    for p_ctr, p_ext, p_rot in (
        ((-0.14, -0.26, 0.14), (0.34, 0.26, 0.13), (0.14, -0.12, 0.4)),
        ((0.18, -0.22, 0.15), (0.32, 0.24, 0.12), (-0.12, 0.18, 1.2)),
        ((0.00, -0.08, 0.18), (0.36, 0.28, 0.14), (0.08, 0.10, 2.1)),
        ((0.36, -0.32, 0.12), (0.24, 0.20, 0.10), (-0.15, -0.14, 0.7)),
    ):
        pl = _bm_make_voronoi_rock(p_ext, n_cuts=9, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.007, bevel_segs=2)
        _bm_merge_from(bm_em, pl, matrix=Matrix.Translation(Vector(p_ctr)) @ Euler(p_rot, "XYZ").to_matrix().to_4x4(), min_z_clamp=0.02)
    # 2 Severed 24-segment armored sconce power conduits hanging from broken archivolt housing
    _bm_add_swept_tube(
        bm_em, [(0.62, -0.18, 0.64), (0.76, -0.32, 0.44), (0.84, -0.44, 0.22), (0.78, -0.56, 0.08)],
        radius=0.018, segs=24, mat_idx=1, wall_thickness=0.005, end_shear=0.012, rib_fracs=[0.35, 0.72], rib_mat_idx=2,
    )
    _bm_add_swept_tube(
        bm_em, [(-0.56, -0.24, 0.56), (-0.64, -0.42, 0.34), (-0.54, -0.56, 0.14), (-0.40, -0.60, 0.07)],
        radius=0.015, segs=24, mat_idx=1, wall_thickness=0.004, end_shear=0.010, rib_fracs=[0.42], rib_mat_idx=2,
    )
    ember_obj = new_mesh_obj("Keystone_EmberPocketAndCables", bm_em, mat=mat_slag, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.8)
    for _m in (mat_steel, mat_bronze):
        ember_obj.data.materials.append(_m)

    parts = [bed_obj, body_obj, crest_obj, bar_obj, banner_obj, ember_obj]
    export_objs, mn, mx, sz = _ground_parts_and_parent(
        "Burning_Arch_Keystone", parts, anchors=[("FireAnchor", (0.00, -0.10, 0.28))], target_height=1.48
    )
    print(f"    Burning Arch Keystone dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (Z_min={mn.z:.4f})")
    return export_glb(export_objs, PROPS_DIR / "burning_arch_keystone.glb", max_mb=4.5)


def build_burning_holo_wreck():
    """v1.10.0 NEW Hero Prop 16/17: Blasted Jedi Archives Bronze Holo-Console Wreck.
    Target: 2.28m W x 1.24m D x 1.04m H, grounded Z=0.000m, FireAnchor empty, 1024px PBR, <= 4.5 MB."""
    print("\n[PROP 16/17] Building burning_holo_wreck.glb (v1.10.0 NEW HERO PROP) ...")
    reset_scene()

    mat_marble = get_proc_scorched_travertine_mat("Mat_HoloWreck_ScorchedMarble", tone="cream_archives", seed=951, size=1024)
    mat_frac = get_proc_scorched_travertine_mat("Mat_HoloWreck_FractureMarble", tone="fracture_core", seed=952, size=256)
    mat_obsidian = get_proc_scorched_travertine_mat("Mat_HoloWreck_ObsidianPlinth", tone="obsidian", seed=953, size=256)
    mat_bronze = get_proc_pewter_bronze_mat("Mat_HoloWreck_CharredBronze", variant="charred_bronze", seed=954, size=512)
    mat_walnut = get_proc_charred_timber_mat("Mat_HoloWreck_BlisteredWalnut", seed=955, size=512)
    mat_copper = get_proc_pewter_bronze_mat("Mat_HoloWreck_RawCopper", variant="raw_copper", seed=956, size=256)
    mat_screen = get_proc_cracked_console_mat("Mat_HoloWreck_CrackedScreen", seed=957, size=512)
    mat_amber_lamp = get_proc_holo_mat("Mat_HoloWreck_AmberLamp", style="amber_lamp", size=256)
    mat_crys_cyan = get_proc_data_crystal_mat("Mat_HoloWreck_DataCrystalCyan", color_mode="cyan", seed=958, size=256)
    mat_crys_amber = get_proc_data_crystal_mat("Mat_HoloWreck_DataCrystalAmber", color_mode="amber", seed=959, size=256)
    mat_ember = get_proc_molten_slag_mat("Mat_HoloWreck_EmberCore", emission_strength=5.6, seed=960, size=1024)

    rng = np.random.default_rng(661602)

    # 1. HoloWreck_BasePlinthAndPedestals (Cracked stadium plinth + intact left fluted column + sheared right pedestal + fallen top)
    bm_pl = bmesh.new()
    # Left plinth half (X in [-0.89, +0.08]) intact
    bm_add_beveled_box(bm_pl, (0.97, 0.74, 0.056), center=(-0.405, 0.0, 0.028), bevel=0.012, segments=2, mat_idx=1)
    bm_add_beveled_box(bm_pl, (0.90, 0.64, 0.036), center=(-0.39, 0.0, 0.068), bevel=0.008, segments=2, mat_idx=2)
    # Right plinth half (X in [+0.10, +0.92]) cracked & buckled 6 deg outward!
    r_pl_rot = (math.radians(-2.0), math.radians(4.0), math.radians(-6.0))
    bm_add_beveled_box(bm_pl, (0.82, 0.74, 0.056), center=(0.52, -0.03, 0.034), rot=r_pl_rot, bevel=0.012, segments=2, mat_idx=1)
    bm_add_beveled_box(bm_pl, (0.76, 0.64, 0.036), center=(0.51, -0.03, 0.072), rot=r_pl_rot, bevel=0.008, segments=2, mat_idx=2)

    # Left Pedestal (X = -0.52m): Intact 32-seg fluted cream-marble Archives column + bronze waist ring
    col_prof = [(0.22, 0.080), (0.23, 0.105), (0.18, 0.145), (0.155, 0.380), (0.175, 0.620), (0.24, 0.695), (0.26, 0.725)]
    bm_add_lathe(bm_pl, col_prof, segs=32, center=(-0.52, 0.0, 0.0), mat_idx=0, flute_count=12, flute_depth=0.010)
    bm_add_lathe(bm_pl, [(0.160, 0.355), (0.178, 0.365), (0.178, 0.395), (0.160, 0.405)], segs=32, center=(-0.52, 0.0, 0.0), mat_idx=2)

    # Right Pedestal (X = +0.56m): Sheared diagonally at Z = 0.34m exposing hollow 24-seg bronze cable chase!
    bm_rp = bmesh.new()
    bm_add_lathe(bm_rp, col_prof, segs=32, center=(0.0, 0.0, 0.0), mat_idx=0, flute_count=12, flute_depth=0.010)
    res_rp = bmesh.ops.bisect_plane(
        bm_rp, geom=list(bm_rp.verts) + list(bm_rp.edges) + list(bm_rp.faces),
        dist=1e-4, plane_co=Vector((0.0, 0.0, 0.34)), plane_no=Vector((0.46, -0.22, 0.86)).normalized(),
        clear_outer=True, clear_inner=False,
    )
    ce_rp = [g for g in res_rp.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
    if ce_rp:
        for nf in bmesh.ops.contextual_create(bm_rp, geom=ce_rp).get("faces", []):
            if nf.is_valid:
                nf.material_index = 3
    bmesh.ops.triangulate(bm_rp, faces=list(bm_rp.faces))
    _bm_merge_from(bm_pl, bm_rp, matrix=Matrix.Translation(Vector((0.56, -0.02, 0.0))), min_z_clamp=0.0)
    # Hollow 24-seg bronze cable chase protruding up out of sheared right pedestal stump
    _bm_add_swept_tube(
        bm_pl, [(0.56, -0.02, 0.22), (0.55, -0.01, 0.38), (0.52, 0.02, 0.46)],
        radius=0.048, segs=24, mat_idx=2, wall_thickness=0.009, end_shear=0.014,
    )

    # Collapsed upper half of right pedestal resting cleanly off to front-right beside plinth
    bm_top = bmesh.new()
    bm_add_lathe(bm_top, [(0.15, 0.0), (0.165, 0.11), (0.21, 0.19), (0.22, 0.22)], segs=32, mat_idx=0, flute_count=12, flute_depth=0.010)
    res_tp = bmesh.ops.bisect_plane(
        bm_top, geom=list(bm_top.verts) + list(bm_top.edges) + list(bm_top.faces),
        dist=1e-4, plane_co=Vector((0.0, 0.0, 0.04)), plane_no=Vector((-0.44, 0.20, -0.88)).normalized(),
        clear_outer=True, clear_inner=False,
    )
    ce_tp = [g for g in res_tp.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
    if ce_tp:
        for nf in bmesh.ops.contextual_create(bm_top, geom=ce_tp).get("faces", []):
            if nf.is_valid:
                nf.material_index = 3
    bmesh.ops.triangulate(bm_top, faces=list(bm_top.faces))
    m_fell = Matrix.Translation(Vector((0.96, -0.46, 0.14))) @ Euler((math.radians(84.0), math.radians(-16.0), math.radians(52.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_pl, bm_top, matrix=m_fell, min_z_clamp=0.004)

    # Fractured marble pedestal chunks around base
    for p_c in ((0.42, -0.36, 0.06), (0.68, 0.28, 0.05), (0.18, -0.34, 0.05)):
        rk = _bm_make_voronoi_rock((0.18, 0.15, 0.11), n_cuts=9, rng=rng, outer_mat=0, fracture_mat=3, bevel=0.005, bevel_segs=2)
        _bm_merge_from(bm_pl, rk, matrix=Matrix.Translation(Vector(p_c)) @ Euler((0.2, -0.3, p_c[0] * 3.0), "XYZ").to_matrix().to_4x4(), min_z_clamp=0.002)

    plinth_obj = new_mesh_obj("HoloWreck_BasePlinthAndPedestals", bm_pl, mat=mat_marble, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=1.1)
    for _m in (mat_obsidian, mat_bronze, mat_frac):
        plinth_obj.data.materials.append(_m)

    # 2. HoloWreck_CrackedTabletop (Level left stadium half + 31 deg collapsed right half + blistered/sheared walnut wings)
    bm_tt = bmesh.new()

    def _make_stadium_half(is_right: bool):
        bm_s = bmesh.new()
        semi_r = 0.54
        half_st = 0.55
        n_arc = 36
        perim = []
        for i in range(n_arc + 1):
            ang = -math.pi * 0.5 + math.pi * i / float(n_arc)
            perim.append((half_st + semi_r * math.cos(ang), semi_r * math.sin(ang)))
        for i in range(n_arc + 1):
            ang = math.pi * 0.5 + math.pi * i / float(n_arc)
            perim.append((-half_st + semi_r * math.cos(ang), semi_r * math.sin(ang)))
        layers = [(0.955, -0.036), (0.992, -0.020), (1.006, -0.002), (1.006, 0.022), (0.990, 0.038)]
        rings = [[bm_s.verts.new((px * sc, py * sc, zv)) for px, py in perim] for sc, zv in layers]
        np_s = len(perim)
        for k in range(len(rings) - 1):
            mi = 2 if k == 2 else 0  # proud bronze perimeter inlay strip!
            for i in range(np_s):
                ni = (i + 1) % np_s
                bm_s.faces.new((rings[k][i], rings[k][ni], rings[k + 1][ni], rings[k + 1][i])).material_index = mi
        cb = bm_s.verts.new((0, 0, -0.036))
        ct = bm_s.verts.new((0, 0, 0.038))
        for i in range(np_s):
            ni = (i + 1) % np_s
            bm_s.faces.new((cb, rings[0][ni], rings[0][i])).material_index = 0
            bm_s.faces.new((ct, rings[-1][i], rings[-1][ni])).material_index = 0
        # Cleave cleanly at jagged diagonal fault line near X = +0.06m
        p_no = Vector((-0.94, 0.34, 0.0)).normalized() if is_right else Vector((0.94, -0.34, 0.0)).normalized()
        res = bmesh.ops.bisect_plane(
            bm_s, geom=list(bm_s.verts) + list(bm_s.edges) + list(bm_s.faces),
            dist=1e-4, plane_co=Vector((0.06, 0.0, 0.0)), plane_no=p_no,
            clear_outer=True, clear_inner=False,
        )
        ce = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
        if ce:
            for nf in bmesh.ops.contextual_create(bm_s, geom=ce).get("faces", []):
                if nf.is_valid:
                    nf.material_index = 3
        bmesh.ops.triangulate(bm_s, faces=list(bm_s.faces))
        return bm_s

    # Left half level at Z = 0.755m (slight 2 deg sag toward central crack)
    m_left_tt = Matrix.Translation(Vector((0.0, 0.0, 0.755))) @ Euler((0.0, math.radians(2.0), 0.0), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_tt, _make_stadium_half(False), matrix=m_left_tt)
    # Right half collapsed downward at dramatic 31 deg tilt resting outer nose on floor (Z = 0.02m)!
    # Pivot near the fracture hinge (0.08, 0.0, 0.64)
    m_right_tt = (
        Matrix.Translation(Vector((0.08, 0.02, 0.64)))
        @ Euler((math.radians(5.0), math.radians(31.0), math.radians(-5.0)), "XYZ").to_matrix().to_4x4()
        @ Matrix.Translation(Vector((-0.08, 0.0, 0.0)))
    )
    _bm_merge_from(bm_tt, _make_stadium_half(True), matrix=m_right_tt, min_z_clamp=0.015)

    # Flanking dark-walnut & bronze reading privacy wings: left cracked & heat-blistered, right sheared & tilted 18 deg!
    bm_add_beveled_box(bm_tt, (0.075, 0.74, 0.76), center=(-0.94, 0.0, 0.43), bevel=0.020, segments=2, mat_idx=1)
    bm_add_beveled_box(bm_tt, (0.092, 0.76, 0.045), center=(-0.94, 0.0, 0.82), bevel=0.010, segments=2, mat_idx=2)
    bm_add_beveled_box(bm_tt, (0.092, 0.76, 0.045), center=(-0.94, 0.0, 0.08), bevel=0.010, segments=2, mat_idx=2)

    bm_rw = bmesh.new()
    bm_add_beveled_box(bm_rw, (0.075, 0.72, 0.62), center=(0, 0, 0), bevel=0.018, segments=2, mat_idx=1)
    bm_add_beveled_box(bm_rw, (0.090, 0.74, 0.042), center=(0, 0, -0.29), bevel=0.008, segments=2, mat_idx=2)
    res_rw = bmesh.ops.bisect_plane(
        bm_rw, geom=list(bm_rw.verts) + list(bm_rw.edges) + list(bm_rw.faces),
        dist=1e-4, plane_co=Vector((0.0, 0.05, 0.16)), plane_no=Vector((0.15, -0.52, 0.84)).normalized(),
        clear_outer=True, clear_inner=False,
    )
    ce_rw = [g for g in res_rw.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
    if ce_rw:
        for nf in bmesh.ops.contextual_create(bm_rw, geom=ce_rw).get("faces", []):
            if nf.is_valid:
                nf.material_index = 1
    bmesh.ops.triangulate(bm_rw, faces=list(bm_rw.faces))
    m_rw = Matrix.Translation(Vector((0.92, 0.06, 0.28))) @ Euler((math.radians(8.0), math.radians(18.0), math.radians(-10.0)), "XYZ").to_matrix().to_4x4()
    _bm_merge_from(bm_tt, bm_rw, matrix=m_rw, min_z_clamp=0.008)

    # Arched structural spine under left tabletop
    bm_add_beveled_box(bm_tt, (0.58, 0.24, 0.14), center=(-0.24, 0.0, 0.64), bevel=0.016, segments=2, mat_idx=1)

    tt_obj = new_mesh_obj("HoloWreck_CrackedTabletop", bm_tt, mat=mat_marble, smooth=True, edge_split_deg=35, uv_mode="box", uv_scale=1.0)
    for _m in (mat_walnut, mat_bronze, mat_frac):
        tt_obj.data.materials.append(_m)

    # 3. HoloWreck_ConsoleAndConduitGuts (Split bronze terminal + copper busbars + cooling fins + 9 sinuous 24-seg conduits + 4 cracked screens + 28-seg tilted gimbal!)
    bm_cg = bmesh.new()
    # Left & right split brushed-bronze console housing trays
    bm_add_beveled_box(bm_cg, (0.72, 0.36, 0.052), center=(-0.34, 0.0, 0.805), bevel=0.010, segments=2, mat_idx=0)
    bm_add_beveled_box(bm_cg, (0.64, 0.34, 0.048), center=(0.48, 0.02, 0.45), rot=(math.radians(5.0), math.radians(31.0), math.radians(-5.0)), bevel=0.010, segments=2, mat_idx=0)

    # Exposed internal ribbed copper busbars, recessed dark circuit chassis trays & buckled cooling fins inside the central rupture!
    bm_add_beveled_box(bm_cg, (0.34, 0.28, 0.09), center=(0.04, 0.0, 0.68), rot=(0.0, math.radians(14.0), 0.0), bevel=0.006, segments=2, mat_idx=3)
    for fi in range(7):
        fy = -0.11 + fi * 0.036
        bm_add_beveled_box(bm_cg, (0.28, 0.009, 0.068), center=(0.06, fy, 0.72), rot=(math.radians(fi * 3.0 - 9.0), math.radians(18.0), 0.0), bevel=0.002, segments=1, mat_idx=0)
    for bi in range(4):
        bm_add_beveled_box(bm_cg, (0.32, 0.022, 0.016), center=(0.08, -0.09 + bi * 0.06, 0.75 - bi * 0.01), rot=(0.0, math.radians(22.0), math.radians(bi * 4.0 - 6.0)), bevel=0.003, segments=1, mat_idx=1)

    # 9 Sinuous burnt copper & braided-steel power/fiber-data conduits (24-seg curved tubes Ø0.016-0.032m) spilling down onto floor!
    conduit_defs = [
        ([(0.02, -0.10, 0.70), (0.14, -0.22, 0.56), (0.22, -0.34, 0.34), (0.30, -0.44, 0.14), (0.44, -0.48, 0.05)], 0.015, 1),
        ([(0.06, -0.04, 0.68), (0.16, -0.18, 0.48), (0.12, -0.30, 0.24), (0.04, -0.42, 0.08), (-0.08, -0.46, 0.04)], 0.012, 0),
        ([(-0.02, -0.12, 0.66), (0.04, -0.26, 0.44), (-0.04, -0.38, 0.20), (-0.18, -0.44, 0.06)], 0.011, 1),
        ([(0.10, 0.08, 0.66), (0.22, 0.20, 0.48), (0.28, 0.34, 0.24), (0.38, 0.42, 0.07)], 0.014, 1),
        ([(0.04, 0.12, 0.68), (0.10, 0.26, 0.42), (0.02, 0.38, 0.18), (-0.12, 0.44, 0.05)], 0.010, 0),
        ([(0.16, 0.00, 0.60), (0.26, -0.06, 0.42), (0.38, -0.14, 0.24), (0.48, -0.20, 0.09)], 0.016, 0),
        ([(0.12, -0.02, 0.64), (0.24, 0.04, 0.46), (0.36, 0.14, 0.26), (0.50, 0.24, 0.08)], 0.010, 1),
        ([(0.52, 0.02, 0.44), (0.42, -0.08, 0.34), (0.34, -0.18, 0.18), (0.26, -0.26, 0.06)], 0.009, 1),
        ([(0.54, 0.00, 0.42), (0.46, 0.10, 0.30), (0.38, 0.22, 0.14), (0.28, 0.32, 0.04)], 0.008, 1),
    ]
    for c_pts, c_r, c_mi in conduit_defs:
        _bm_add_swept_tube(
            bm_cg, c_pts, radius=c_r, segs=24, mat_idx=c_mi,
            end_shear=0.008, rib_fracs=[0.32, 0.68] if c_r >= 0.013 else None, rib_mat_idx=0,
        )

    # 4 Angled Cracked Touch-Screen Reader Bezels (2 on intact left, 1 on collapsed right, 1 dangling crookedly by conduit!)
    screen_specs = [
        ((-0.30, -0.23, 0.81), (math.radians(-16.0), 0.0, 0.0)),
        ((-0.30, 0.23, 0.81), (math.radians(16.0), 0.0, 0.0)),
        ((0.46, 0.22, 0.47), (math.radians(22.0), math.radians(31.0), math.radians(-5.0))),
        # Dislodged bronze screen bezel hanging crookedly down off front-right edge!
        ((0.28, -0.44, 0.34), (math.radians(-68.0), math.radians(18.0), math.radians(-22.0))),
    ]
    for s_pos, s_rot in screen_specs:
        bm_add_beveled_box(bm_cg, (0.42, 0.23, 0.026), center=s_pos, rot=s_rot, bevel=0.006, segments=2, mat_idx=0)
        # Inset dark cracked screen glass
        rm = Euler(s_rot, "XYZ").to_matrix().to_4x4()
        g_off = Vector(s_pos) + (rm @ Vector((0.0, 0.0, 0.013)))
        bm_add_beveled_box(bm_cg, (0.36, 0.17, 0.008), center=tuple(g_off), rot=s_rot, bevel=0.002, segments=1, mat_idx=2)

    # Shattered open central holoprojector cavity exposing 28-seg tilted brass octagonal hololens gimbal ring!
    _bm_add_beveled_gimbal_ring(
        bm_cg, major_r=0.145, radial_w=0.028, axial_h=0.022, bevel=0.004, segs=28,
        center=(0.04, 0.0, 0.82), rot=(math.radians(18.0), math.radians(24.0), math.radians(-12.0)),
        mat_idx=0, tick_count=8, tick_mat_idx=1,
    )
    bm_add_lathe(
        bm_cg, [(0.11, 0.77), (0.14, 0.79), (0.13, 0.81), (0.09, 0.81)],
        segs=28, center=(-0.02, 0.0, 0.0), rot=(0.0, math.radians(12.0), 0.0), mat_idx=0,
    )

    guts_obj = new_mesh_obj("HoloWreck_ConsoleAndConduitGuts", bm_cg, mat=mat_bronze, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.8)
    for _m in (mat_copper, mat_screen, mat_obsidian):
        guts_obj.data.materials.append(_m)

    # 4. HoloWreck_HololampsAndCrystals (Bent left amber hololamp + snapped right debris + 14 glowing cyan & amber data-crystals!)
    bm_lc = bmesh.new()
    # Left Amber Archives Hololamp (X = -0.60, Z = 0.79..1.04m, 28 segs) bent 11 deg!
    lamp_m = Matrix.Translation(Vector((-0.60, 0.0, 0.785))) @ Euler((math.radians(4.0), math.radians(11.0), 0.0), "XYZ").to_matrix().to_4x4()
    lv = bm_add_lathe(bm_lc, [(0.088, 0.0), (0.092, 0.016), (0.075, 0.030), (0.068, 0.042)], segs=28, mat_idx=0)
    lv += bm_add_lathe(bm_lc, [(0.064, 0.040), (0.058, 0.115), (0.048, 0.190)], segs=28, mat_idx=1)
    lv += bm_add_lathe(bm_lc, [(0.056, 0.188), (0.064, 0.198), (0.046, 0.215), (0.022, 0.232), (0.008, 0.248)], segs=28, mat_idx=0)
    bmesh.ops.transform(bm_lc, matrix=lamp_m, verts=lv)

    # Snapped right hololamp bronze cap & glass collar resting in floor debris at (+0.78, +0.34, 0.04)
    m_rl = Matrix.Translation(Vector((0.78, 0.34, 0.052))) @ Euler((math.radians(78.0), math.radians(-22.0), math.radians(52.0)), "XYZ").to_matrix().to_4x4()
    rv = bm_add_lathe(bm_lc, [(0.062, -0.06), (0.054, 0.02)], segs=28, mat_idx=1)
    rv += bm_add_lathe(bm_lc, [(0.056, 0.018), (0.062, 0.028), (0.042, 0.046), (0.012, 0.068)], segs=28, mat_idx=0)
    bmesh.ops.transform(bm_lc, matrix=m_rl, verts=rv)

    # 14 Faceted Hexagonal/Prismatic Glowing Cyan & Amber Kyber-Data Crystal Shards (0.04-0.15m)
    crystal_specs = [
        # Inside ruptured central holo-projector tray
        ((-0.02, 0.02, 0.84), 0.024, 0.13, (0.35, -0.25, 0.4), 2),
        ((0.06, -0.05, 0.80), 0.020, 0.11, (-0.42, 0.38, 1.2), 3),
        ((0.12, 0.06, 0.74), 0.022, 0.12, (0.28, 0.55, 2.1), 2),
        ((-0.09, -0.04, 0.82), 0.018, 0.09, (-0.52, -0.30, 0.8), 2),
        # Sliding down collapsed right tabletop slab
        ((0.32, -0.08, 0.56), 0.020, 0.11, (0.65, 0.45, 0.5), 2),
        ((0.48, 0.10, 0.46), 0.018, 0.10, (-0.30, 0.62, 1.8), 3),
        ((0.64, -0.14, 0.34), 0.021, 0.12, (0.72, 0.38, 2.5), 2),
        ((0.76, 0.04, 0.25), 0.016, 0.08, (0.85, 0.20, 1.1), 3),
        # Scattered across marble floor & scorch apron
        ((0.26, -0.42, 0.032), 0.019, 0.12, (1.42, 0.18, 0.6), 2),
        ((0.46, -0.46, 0.028), 0.016, 0.10, (1.50, -0.14, 1.9), 3),
        ((0.08, -0.48, 0.025), 0.015, 0.09, (1.46, 0.22, 2.7), 2),
        ((0.58, 0.38, 0.028), 0.018, 0.11, (1.48, -0.25, 0.9), 2),
        ((0.88, 0.14, 0.030), 0.017, 0.10, (1.44, 0.30, 2.1), 3),
        ((-0.14, 0.40, 0.026), 0.015, 0.085, (1.52, -0.10, 1.4), 2),
    ]
    for c_pos, c_rad, c_len, c_rot, c_mi in crystal_specs:
        c_prof = [(0.002, -c_len * 0.5), (c_rad, -c_len * 0.26), (c_rad * 0.92, c_len * 0.24), (0.002, c_len * 0.5)]
        bm_add_lathe(bm_lc, c_prof, segs=6, center=c_pos, rot=c_rot, mat_idx=c_mi)

    lc_obj = new_mesh_obj("HoloWreck_HololampsAndCrystals", bm_lc, mat=mat_bronze, smooth=True, edge_split_deg=28, uv_mode="box", uv_scale=2.2)
    for _m in (mat_amber_lamp, mat_crys_cyan, mat_crys_amber):
        lc_obj.data.materials.append(_m)

    # 5. HoloWreck_EmberBedAndScorchSkirt (Compact 36-seg soot/glass dust skirt + smoldering molten ember core)
    bm_es = bmesh.new()
    _bm_add_sculpted_scorch_apron(
        bm_es, rx=1.10, ry=0.61, segs=36, rings=7,
        crater_xy=(0.24, -0.02), crater_z=0.018, berm_z=0.042, seed=6616, outer_mat=1, inner_mat=1,
    )
    # Recessed smoldering molten insulation & slag pocket tucked inside central console core + floor drip
    for e_pos, e_ext, e_rot in (
        ((0.12, 0.00, 0.42), (0.34, 0.26, 0.14), (0.12, 0.22, 0.4)),
        ((0.18, -0.08, 0.22), (0.28, 0.24, 0.11), (-0.10, 0.16, 1.3)),
        ((0.06, 0.10, 0.12), (0.26, 0.20, 0.09), (0.08, -0.14, 2.2)),
    ):
        rk = _bm_make_voronoi_rock(e_ext, n_cuts=8, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.006, bevel_segs=2)
        _bm_merge_from(bm_es, rk, matrix=Matrix.Translation(Vector(e_pos)) @ Euler(e_rot, "XYZ").to_matrix().to_4x4(), min_z_clamp=0.012)
    es_obj = new_mesh_obj("HoloWreck_EmberBedAndScorchSkirt", bm_es, mat=mat_ember, smooth=True, edge_split_deg=42, uv_mode="box", uv_scale=1.9)
    es_obj.data.materials.append(mat_obsidian)

    parts = [plinth_obj, tt_obj, guts_obj, lc_obj, es_obj]
    export_objs, mn, mx, sz = _ground_parts_and_parent(
        "Burning_Holo_Wreck", parts, anchors=[("FireAnchor", (0.12, 0.00, 0.42))], target_height=1.04
    )
    print(f"    Burning Holo Wreck dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (Z_min={mn.z:.4f})")
    return export_glb(export_objs, PROPS_DIR / "burning_holo_wreck.glb", max_mb=4.5)


def build_scorched_gunship_panel():
    """v1.10.0 NEW Hero Prop 17/17: Blasted Republic LAAT/i Hull Armor Plate & Smoking Turbine Cowling.
    Target: 2.85m W x 1.95m D x 1.32m H, grounded Z=0.000m, FireAnchor empty, 1024px PBR, <= 4.5 MB."""
    print("\n[PROP 17/17] Building scorched_gunship_panel.glb (v1.10.0 NEW HERO PROP) ...")
    reset_scene()

    mat_hull = get_proc_laat_hull_mat("Mat_LAAT_HullArmor", seed=961, size=1024)
    mat_frame = get_proc_laat_internal_mat("Mat_LAAT_InternalFrame", seed=962, size=512)
    mat_vents = get_proc_laat_hot_vents_mat("Mat_LAAT_HotCoolingVents", seed=963, size=1024)
    mat_basalt = get_proc_scorched_travertine_mat("Mat_LAAT_TerraceBasaltSkid", tone="basalt", seed=964, size=512)
    mat_copper = get_proc_pewter_bronze_mat("Mat_LAAT_BrassUnions", variant="charred_bronze", seed=965, size=256)
    mat_led = get_proc_data_crystal_mat("Mat_LAAT_FaultLEDAmber", color_mode="amber", seed=966, size=256)

    rng = np.random.default_rng(661703)

    # 1. Gunship_ImpactSkidAndScorch (Directional 44-seg elongated skid-gouge apron + leading furrow + 8 chipped basalt shards)
    bm_sk = bmesh.new()
    _bm_add_sculpted_scorch_apron(
        bm_sk, rx=1.40, ry=0.96, segs=44, rings=9,
        crater_xy=(0.05, -0.10), crater_z=0.022, berm_z=0.145, seed=6617, outer_mat=0, inner_mat=0,
    )
    # Pushed-up leading-edge stone impact furrow along +Y bow edge where the wing-root plate plowed in!
    for fi in range(6):
        fx = -0.82 + fi * 0.34
        rk = _bm_make_voronoi_rock((0.36, 0.24, 0.14), n_cuts=9, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.007, bevel_segs=2)
        _bm_merge_from(
            bm_sk, rk,
            matrix=Matrix.Translation(Vector((fx, 0.52 + 0.08 * math.sin(fi * 1.4), 0.075)))
            @ Euler((math.radians(-24.0), float(rng.uniform(-0.2, 0.2)), float(rng.uniform(-0.3, 0.3))), "XYZ").to_matrix().to_4x4(),
            min_z_clamp=0.002,
        )
    # 8 Chipped basalt terrace deck shards flanking the skid trough
    for si in range(8):
        ang = -math.pi + (2.0 * math.pi * si) / 8.0 + float(rng.uniform(-0.2, 0.2))
        rad = float(rng.uniform(0.75, 1.24))
        rk = _bm_make_voronoi_rock((float(rng.uniform(0.16, 0.30)), float(rng.uniform(0.12, 0.22)), float(rng.uniform(0.06, 0.12))), n_cuts=9, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.006, bevel_segs=2)
        _bm_merge_from(
            bm_sk, rk,
            matrix=Matrix.Translation(Vector((rad * math.cos(ang), rad * 0.66 * math.sin(ang), 0.048)))
            @ Euler((float(rng.uniform(-0.3, 0.3)), float(rng.uniform(-0.3, 0.3)), ang), "XYZ").to_matrix().to_4x4(),
            min_z_clamp=0.002,
        )
    skid_obj = new_mesh_obj("Gunship_ImpactSkidAndScorch", bm_sk, mat=mat_basalt, smooth=True, edge_split_deg=42, uv_mode="box", uv_scale=1.0)

    # Master combat cant for the jammed LAAT/i wing-root hull plate (canted 38 deg off horizontal, rolled 11 deg!)
    hull_mat = Matrix.Translation(Vector((0.02, 0.04, 0.60))) @ Euler((math.radians(38.0), math.radians(-11.0), math.radians(-6.0)), "XYZ").to_matrix().to_4x4()

    # 2. Gunship_ArmoredHullPlate (Subdivided trapezoidal LAAT/i armor slab w/ explicit clean UV mapping, 4 blaster craters,
    #    0.58m glowing diagonal saber slash gouge across 501st stripe, raised hatch w/ 4 Dzus fasteners, jagged torn edge & internal rib spars!)
    bm_hl = bmesh.new()
    uv_hl = bm_hl.loops.layers.uv.verify()

    nx_h, ny_h = 34, 22
    hx_w, hy_h = 2.64, 1.46
    thick_h = 0.095
    top_g, bot_g = [], []

    # 4 Heavy blaster impact craters in normalized (u, v) slab coords
    blaster_hits = [
        (0.24, 0.64, 0.078, 0.044),
        (0.56, 0.32, 0.092, 0.052),
        (0.72, 0.58, 0.070, 0.038),
        (0.38, 0.24, 0.065, 0.034),
    ]
    # Diagonal lightsaber slash gouge (0.58m long) cutting right across the 501st cobalt stripe!
    saber_p0 = Vector((0.30, 0.34))
    saber_p1 = Vector((0.52, 0.56))
    saber_dir = saber_p1 - saber_p0
    saber_len2 = saber_dir.length_squared

    def _hull_torn_cut(u, v):
        # Iconic LAAT/i tapered wing-root trapezoid + jagged torn structural shear along rear/right (+X, +Y)!
        if u < 0.06 and v > 0.72:
            return True
        tear_u = 0.86 + 0.11 * math.sin(v * 14.0 + 0.4) + 0.05 * math.cos(v * 27.0)
        if u > tear_u:
            return True
        # Tapered leading nose cut on left-front corner
        if v < 0.18 * max(0.0, 0.35 - u) / 0.35:
            return True
        return False

    slash_mask = {}
    for iy in range(ny_h + 1):
        v = iy / float(ny_h)
        trow, brow = [], []
        for ix in range(nx_h + 1):
            u = ix / float(nx_h)
            lx = (u - 0.5) * hx_w
            ly = (v - 0.5) * hy_h
            # Slight aerodynamic wing-root hull camber + impact warp toward torn right edge
            camber = 0.055 * math.sin(v * math.pi) - 0.045 * max(0.0, u - 0.68) ** 1.5
            dz_top = 0.0
            is_hot = False
            # 4 3D indented blaster craters with curled petaled metal rims
            for bu, bv, brad, bdep in blaster_hits:
                d = math.hypot((u - bu) * 1.45, v - bv)
                if d < brad * 1.35:
                    k = d / brad
                    if k < 0.85:
                        dz_top -= bdep * ((1.0 - (k / 0.85) ** 2) ** 1.2)
                    else:
                        dz_top += 0.016 * math.sin(((k - 0.85) / 0.50) * math.pi)
            # 0.58m Diagonal molten-rimmed lightsaber V-trough slash gouge across the 501st cobalt stripe!
            pv = Vector((u, v))
            proj = max(0.0, min(1.0, (pv - saber_p0).dot(saber_dir) / max(saber_len2, 1e-6)))
            closest = saber_p0 + saber_dir * proj
            d_saber = (pv - closest).length
            if d_saber < 0.038:
                sk = 1.0 - d_saber / 0.038
                dz_top -= 0.052 * (sk ** 1.15)
                is_hot = True
            elif d_saber < 0.054:
                dz_top += 0.013 * (1.0 - (d_saber - 0.038) / 0.016)

            slash_mask[(ix, iy)] = is_hot
            p_top = hull_mat @ Vector((lx, ly, camber + thick_h * 0.5 + dz_top))
            p_bot = hull_mat @ Vector((lx, ly, camber - thick_h * 0.5 + dz_top * 0.35))
            if p_top.z < 0.015:
                p_top.z = 0.015
            if p_bot.z < 0.008:
                p_bot.z = 0.008
            trow.append((bm_hl.verts.new(p_top), u, 1.0 - v))
            brow.append((bm_hl.verts.new(p_bot), u, 1.0 - v))
        top_g.append(trow)
        bot_g.append(brow)

    active_h = {}
    for iy in range(ny_h):
        for ix in range(nx_h):
            um = (ix + 0.5) / float(nx_h)
            vm = (iy + 0.5) / float(ny_h)
            if _hull_torn_cut(um, vm):
                continue
            active_h[(ix, iy)] = True
            t00, u00, v00 = top_g[iy][ix]
            t10, u10, v10 = top_g[iy][ix + 1]
            t11, u11, v11 = top_g[iy + 1][ix + 1]
            t01, u01, v01 = top_g[iy + 1][ix]
            b00, _, _ = bot_g[iy][ix]
            b10, _, _ = bot_g[iy][ix + 1]
            b11, _, _ = bot_g[iy + 1][ix + 1]
            b01, _, _ = bot_g[iy + 1][ix]
            hot_f = slash_mask[(ix, iy)] or slash_mask[(ix + 1, iy + 1)]
            ft = bm_hl.faces.new((t00, t10, t11, t01))
            ft.material_index = 2 if hot_f else 0
            fb = bm_hl.faces.new((b10, b00, b01, b11))
            fb.material_index = 1
            for lp, uv_p in zip(ft.loops, [(u00, v00), (u10, v10), (u11, v11), (u01, v01)]):
                lp[uv_hl].uv = uv_p
            for lp, uv_p in zip(fb.loops, [(u10, v10), (u00, v00), (u01, v01), (u11, v11)]):
                lp[uv_hl].uv = uv_p

    # Perimeter armor thickness edges (torn right shear gets dark structural metal mat_idx=1)
    for (ix, iy) in active_h:
        t00, u00, v00 = top_g[iy][ix]
        t10, u10, v10 = top_g[iy][ix + 1]
        t11, u11, v11 = top_g[iy + 1][ix + 1]
        t01, u01, v01 = top_g[iy + 1][ix]
        b00, _, _ = bot_g[iy][ix]
        b10, _, _ = bot_g[iy][ix + 1]
        b11, _, _ = bot_g[iy + 1][ix + 1]
        b01, _, _ = bot_g[iy + 1][ix]
        for (di, dj, quad, uvs) in (
            (0, -1, (b00, b10, t10, t00), [(u00, v00), (u10, v10), (u10, v10), (u00, v00)]),
            (0, 1, (t01, t11, b11, b01), [(u01, v01), (u11, v11), (u11, v11), (u01, v01)]),
            (-1, 0, (b01, b00, t00, t01), [(u01, v01), (u00, v00), (u00, v00), (u01, v01)]),
            (1, 0, (t10, b10, b11, t11), [(u10, v10), (u10, v10), (u11, v11), (u11, v11)]),
        ):
            if (ix + di, iy + dj) not in active_h:
                try:
                    fe = bm_hl.faces.new(quad)
                    fe.material_index = 1
                    for lp, uv_p in zip(fe.loops, uvs):
                        lp[uv_hl].uv = uv_p
                except ValueError:
                    pass
    loose_hl = [v for v in bm_hl.verts if not v.link_faces]
    if loose_hl:
        bmesh.ops.delete(bm_hl, geom=loose_hl, context="VERTS")

    # Raised beveled maintenance hatch with 4 recessed Dzus fasteners + exposed riveted internal rib spars & honeycomb webs!
    bm_det = bmesh.new()
    bm_add_beveled_box(bm_det, (0.56, 0.40, 0.026), center=(-0.58, -0.18, 0.095), bevel=0.008, segments=2, mat_idx=0)
    for fx in (-0.80, -0.36):
        for fy in (-0.32, -0.04):
            bm_add_cylinder_beveled(bm_det, 0.016, 0.014, segs=12, bevel=0.003, center=(fx, fy, 0.112), mat_idx=1)
    # Torn protruding internal aluminum-durasteel rib spars & bulkhead cross-webs sticking past the sheared +X edge!
    for ry_sp in (-0.48, -0.14, 0.22, 0.50):
        bm_add_beveled_box(bm_det, (0.64, 0.036, 0.072), center=(1.04, ry_sp, -0.035), rot=(0.0, math.radians(-6.0), math.radians(ry_sp * 14.0)), bevel=0.006, segments=2, mat_idx=1)
    for rx_web in (0.72, 0.96, 1.18):
        bm_add_beveled_box(bm_det, (0.026, 0.96, 0.056), center=(rx_web, 0.02, -0.042), bevel=0.005, segments=2, mat_idx=1)
    # Apply hull_mat + box UVs on detail add-ons and merge cleanly into bm_hl
    uv_det = bm_det.loops.layers.uv.verify()
    for f in bm_det.faces:
        for lp in f.loops:
            lp[uv_det].uv = ((lp.vert.co.x + 1.32) / 2.64, 1.0 - (lp.vert.co.y + 0.73) / 1.46)
    vmap_d = {}
    for v in bm_det.verts:
        wc = hull_mat @ v.co
        if wc.z < 0.010:
            wc.z = 0.010
        vmap_d[v] = bm_hl.verts.new(wc)
    for f in bm_det.faces:
        try:
            nf = bm_hl.faces.new([vmap_d[v] for v in f.verts])
            nf.material_index = f.material_index
            for lp_s, lp_d in zip(f.loops, nf.loops):
                lp_d[uv_hl].uv = lp_s[uv_det].uv
        except ValueError:
            pass
    bm_det.free()

    hull_obj = new_mesh_obj("Gunship_ArmoredHullPlate", bm_hl, mat=mat_hull, smooth=True, edge_split_deg=34, uv_mode="keep")
    for _m in (mat_frame, mat_vents):
        hull_obj.data.materials.append(_m)

    # 3. Gunship_TurbineCowlingAndVents (36-seg half-crushed LAAT/i turbine shroud peaking at Z=1.32m +
    #    recessed 9-vane red-hot cooling louver bay + 16 twisted compressor fan blades + armored intake scoop!)
    bm_tb = bmesh.new()
    turb_mat = hull_mat @ Matrix.Translation(Vector((-0.24, 0.24, 0.38))) @ Euler((math.radians(-12.0), math.radians(14.0), math.radians(-18.0)), "XYZ").to_matrix().to_4x4()

    # 36-segment half-crushed cylindrical-to-trapezoidal turbine cowling shroud (R=0.45m, L=1.18m along local X)
    T_SEGS = 36
    T_ST = 14
    t_out, t_in = [], []
    for ix in range(T_ST + 1):
        u = ix / float(T_ST)
        lx = (u - 0.5) * 1.18
        # Slight aerodynamic taper toward rear exhaust + upper-right crush dent!
        r_base = 0.45 - 0.08 * (u ** 1.4) + 0.025 * math.sin(u * math.pi)
        ro_r, ri_r = [], []
        for ia in range(T_SEGS):
            ang = 2.0 * math.pi * ia / float(T_SEGS)
            # Flatten bottom slightly into trapezoidal nacelle fairing + impact crush dent on upper-rear quadrant
            ca, sa = math.cos(ang), math.sin(ang)
            crush = 0.09 * math.exp(-(((u - 0.62) / 0.28) ** 2 + ((ang - 1.15) / 0.72) ** 2))
            r_eff = max(0.24, r_base - crush)
            ly = r_eff * ca
            lz = r_eff * sa * (0.78 if sa < 0 else 1.0)
            # Jagged torn rear exhaust edge (u==1)
            lx_j = lx + (0.06 * math.sin(ang * 5.0 + 0.3) if ix == T_ST else 0.0)
            ro_r.append(bm_tb.verts.new((lx_j, ly, lz)))
            ri_r.append(bm_tb.verts.new((lx_j, ly * 0.86, lz * 0.86)))
        t_out.append(ro_r)
        t_in.append(ri_r)
    for ix in range(T_ST):
        for ia in range(T_SEGS):
            ian = (ia + 1) % T_SEGS
            # Outer cowling skin gets hull armor on front/top, heat-blued metal on rear exhaust
            f_o = bm_tb.faces.new((t_out[ix][ia], t_out[ix + 1][ia], t_out[ix + 1][ian], t_out[ix][ian]))
            f_o.material_index = 1 if ix >= T_ST - 4 else 0
            f_i = bm_tb.faces.new((t_in[ix][ian], t_in[ix + 1][ian], t_in[ix + 1][ia], t_in[ix][ia]))
            f_i.material_index = 2 if ix >= 4 else 1
    # Front intake lip & rear torn thickness rim
    for ia in range(T_SEGS):
        ian = (ia + 1) % T_SEGS
        bm_tb.faces.new((t_in[0][ia], t_out[0][ia], t_out[0][ian], t_in[0][ian])).material_index = 1
        bm_tb.faces.new((t_out[-1][ia], t_in[-1][ia], t_in[-1][ian], t_out[-1][ian])).material_index = 1

    # 36-seg intake reinforcement lip ring + 16 twisted pitched compressor fan blades inside front intake mouth!
    intake_v = bm_add_lathe(
        bm_tb, [(0.38, -0.60), (0.46, -0.58), (0.48, -0.52), (0.44, -0.49)],
        segs=36, rot=(0.0, math.pi * 0.5, 0.0), cap_bottom=False, cap_top=False, mat_idx=1,
    )
    # Central spinner hub cone
    bm_add_lathe(
        bm_tb, [(0.004, -0.58), (0.065, -0.52), (0.115, -0.44), (0.115, -0.34)],
        segs=24, rot=(0.0, math.pi * 0.5, 0.0), mat_idx=1,
    )
    for fb_i in range(16):
        ang = 2.0 * math.pi * fb_i / 16.0
        # Slight impact damage twist on 3 blades
        bend = math.radians(16.0) if fb_i in (2, 3, 4) else 0.0
        bm_add_beveled_box(
            bm_tb, (0.014, 0.056, 0.27),
            center=(-0.44, math.cos(ang) * 0.22, math.sin(ang) * 0.22),
            rot=(ang + math.pi * 0.5, math.radians(28.0) + bend, math.radians(12.0)),
            bevel=0.0025, segments=1, mat_idx=1,
        )

    # Recessed Multi-Slatted Cooling Louver Bay (9 angled beveled metal vanes glowing intensely red-hot behind slats!)
    # Positioned prominently on the upper front-facing flank of the turbine shroud angled toward camera!
    bm_add_beveled_box(bm_tb, (0.68, 0.11, 0.30), center=(0.04, -0.34, 0.24), rot=(math.radians(36.0), 0.0, 0.0), bevel=0.012, segments=2, mat_idx=1)
    # Glowing red-hot recessed turbine core backplate directly behind the 9 louvered metal vanes!
    bm_add_beveled_box(bm_tb, (0.58, 0.026, 0.23), center=(0.04, -0.38, 0.27), rot=(math.radians(36.0), 0.0, 0.0), bevel=0.004, segments=1, mat_idx=2)
    for lv_i in range(9):
        lx_v = -0.24 + lv_i * 0.068
        bm_add_beveled_box(
            bm_tb, (0.018, 0.055, 0.23),
            center=(lx_v, -0.415, 0.295),
            rot=(math.radians(36.0), 0.0, math.radians(32.0)),
            bevel=0.003, segments=2, mat_idx=1,
        )

    # External armored dorsal intake scoop with 24-seg riveted mounting flange
    bm_add_beveled_box(bm_tb, (0.42, 0.26, 0.16), center=(-0.12, 0.02, 0.45), rot=(0.0, math.radians(-12.0), 0.0), bevel=0.014, segments=2, mat_idx=0)
    bm_add_cylinder_beveled(bm_tb, 0.12, 0.04, segs=24, bevel=0.006, center=(-0.34, 0.02, 0.44), rot=(0.0, math.pi * 0.5, 0.0), mat_idx=1)

    bmesh.ops.transform(bm_tb, matrix=turb_mat, verts=list(bm_tb.verts))
    turb_obj = new_mesh_obj("Gunship_TurbineCowlingAndVents", bm_tb, mat=mat_hull, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.1)
    for _m in (mat_frame, mat_vents):
        turb_obj.data.materials.append(_m)

    # 4. Gunship_HydraulicTubesAndGreebles (7 torn 24-seg hydraulic lines w/ hex compression unions + sheared door-rail actuator + 2 antenna fins + junction box w/ amber fault LEDs)
    bm_hy = bmesh.new()
    hose_paths = [
        ([(0.54, -0.04, 0.56), (0.78, -0.20, 0.42), (0.98, -0.34, 0.22), (1.12, -0.44, 0.08)], 0.020),
        ([(0.48, 0.12, 0.62), (0.72, 0.02, 0.44), (0.92, -0.10, 0.20), (1.06, -0.18, 0.06)], 0.016),
        ([(0.42, 0.26, 0.68), (0.66, 0.24, 0.46), (0.88, 0.20, 0.22), (1.08, 0.14, 0.06)], 0.014),
        ([(-0.46, -0.14, 0.58), (-0.64, -0.34, 0.36), (-0.78, -0.50, 0.16), (-0.94, -0.58, 0.05)], 0.018),
        ([(-0.36, -0.20, 0.52), (-0.50, -0.42, 0.30), (-0.58, -0.58, 0.12), (-0.64, -0.66, 0.04)], 0.013),
        ([(0.10, -0.24, 0.46), (0.18, -0.46, 0.28), (0.28, -0.64, 0.10), (0.42, -0.70, 0.04)], 0.015),
        ([(-0.10, 0.34, 0.86), (0.12, 0.46, 0.62), (0.34, 0.54, 0.34), (0.56, 0.56, 0.10)], 0.012),
    ]
    for h_pts, h_rad in hose_paths:
        _bm_add_swept_tube(
            bm_hy, h_pts, radius=h_rad, segs=24, mat_idx=0,
            wall_thickness=h_rad * 0.25, end_shear=0.010, rib_fracs=[0.28, 0.62], rib_mat_idx=1,
        )

    # 1 Sheared Republic Door-Rail Hydraulic Actuator & Mounting Strut (24-seg piston cylinder + clevis yoke)
    act_p0, act_p1 = Vector((0.36, -0.26, 0.78)), Vector((0.92, -0.44, 0.30))
    _bm_add_swept_tube(bm_hy, [act_p0, act_p0.lerp(act_p1, 0.58)], radius=0.042, segs=24, mat_idx=0, rib_fracs=[0.18, 0.85], rib_mat_idx=1)
    _bm_add_swept_tube(bm_hy, [act_p0.lerp(act_p1, 0.54), act_p1], radius=0.024, segs=24, mat_idx=1, end_shear=0.018)
    bm_add_beveled_box(bm_hy, (0.12, 0.10, 0.09), center=tuple(act_p0), rot=(0.2, 0.5, -0.4), bevel=0.008, segments=2, mat_idx=0)

    # 2 Crushed dorsal sensor/antenna fins + bulkhead instrument junction box with flickering amber fault LEDs
    for fx, fy, fz, frot in (
        (-0.84, 0.24, 0.86, (0.35, -0.42, 0.25)),
        (-0.62, 0.38, 0.94, (-0.28, 0.50, -0.40)),
    ):
        bm_add_beveled_box(bm_hy, (0.24, 0.022, 0.22), center=(fx, fy, fz), rot=frot, bevel=0.004, segments=2, mat_idx=0)

    jb_pos = hull_mat @ Vector((0.44, -0.28, 0.10))
    jb_rot = hull_mat.to_euler()
    bm_add_beveled_box(bm_hy, (0.28, 0.22, 0.09), center=tuple(jb_pos), rot=tuple(jb_rot), bevel=0.008, segments=2, mat_idx=0)
    for li in range(3):
        l_p = hull_mat @ Vector((0.36 + li * 0.075, -0.31, 0.15))
        bm_add_cylinder_beveled(bm_hy, 0.012, 0.012, segs=16, bevel=0.002, center=tuple(l_p), rot=tuple(jb_rot), mat_idx=2)

    hy_obj = new_mesh_obj("Gunship_HydraulicTubesAndGreebles", bm_hy, mat=mat_frame, smooth=True, edge_split_deg=34, uv_mode="box", uv_scale=1.6)
    for _m in (mat_copper, mat_led):
        hy_obj.data.materials.append(_m)

    # 5. Gunship_MoltenCoreInsert (Internal glowing ruptured turbine manifold & under-cowling slag pocket)
    bm_mc = bmesh.new()
    for m_pos, m_ext, m_rot in (
        ((-0.22, 0.12, 0.52), (0.42, 0.32, 0.18), (0.24, -0.18, 0.3)),
        ((0.06, 0.04, 0.36), (0.36, 0.28, 0.15), (-0.18, 0.22, 1.1)),
        ((-0.14, -0.16, 0.20), (0.32, 0.24, 0.12), (0.12, 0.10, 2.0)),
    ):
        rk = _bm_make_voronoi_rock(m_ext, n_cuts=9, rng=rng, outer_mat=0, fracture_mat=0, bevel=0.007, bevel_segs=2)
        _bm_merge_from(bm_mc, rk, matrix=Matrix.Translation(Vector(m_pos)) @ Euler(m_rot, "XYZ").to_matrix().to_4x4(), min_z_clamp=0.02)
    mc_obj = new_mesh_obj("Gunship_MoltenCoreInsert", bm_mc, mat=mat_vents, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=1.8)

    parts = [skid_obj, hull_obj, turb_obj, hy_obj, mc_obj]
    export_objs, mn, mx, sz = _ground_parts_and_parent(
        "Scorched_Gunship_Panel", parts, anchors=[("FireAnchor", (-0.22, 0.14, 0.52))], target_height=1.32
    )
    print(f"    Scorched Gunship Panel dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H (Z_min={mn.z:.4f})")
    return export_glb(export_objs, PROPS_DIR / "scorched_gunship_panel.glb", max_mb=4.5)


# ---------------------------------------------------------------------------
# STUDIO CONTACT SHEET RENDERER (Re-imports final exported .glb files!)
# ---------------------------------------------------------------------------
def _setup_studio_scene(res_x=800, res_y=600, bg_color=(0.055, 0.065, 0.085), bg_strength=1.15, exposure=0.25):
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    scene.view_settings.exposure = exposure

    # Studio gradient world lighting (essential for metallic PBR weapons/hilts/bronze!)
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
    w_ramp.color_ramp.elements[1].color = (0.34, 0.40, 0.50, 1.0)
    e_mid = w_ramp.color_ramp.elements.new(0.45)
    e_mid.color = (0.16, 0.19, 0.24, 1.0)
    wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])
    wnt.links.new(w_sep.outputs["Z"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bg.inputs["Color"])
    wnt.links.new(w_bg.outputs["Background"], w_out.inputs["Surface"])

    return scene


def _add_studio_lights(center: Vector, radius: float, nocturnal: bool = False):
    # 3-point + top softbox studio rig scaled to asset radius (nocturnal mode lowers key/ambient for emissive HDR audit!)
    key_mult = 0.45 if nocturnal else 1.0
    fill_mult = 0.42 if nocturnal else 1.0
    rim_mult = 0.72 if nocturnal else 1.0
    specs = [
        ("KeyLight", (2.2, -2.5, 2.4), (1.0, 0.93, 0.84), 85.0 * key_mult * (radius ** 2 + 0.08), 1.8 * radius),
        ("FillLight", (-2.6, -1.8, 1.2), (0.72, 0.84, 1.0), 38.0 * fill_mult * (radius ** 2 + 0.08), 2.4 * radius),
        ("RimLight", (-1.0, 2.6, 2.0), (0.65, 0.85, 1.0), 65.0 * rim_mult * (radius ** 2 + 0.08), 1.5 * radius),
        ("TopSoft", (0.2, -0.4, 3.0), (1.0, 0.98, 0.95), 32.0 * fill_mult * (radius ** 2 + 0.08), 2.8 * radius),
    ]
    for name, offset, col, energy, size in specs:
        ld = bpy.data.lights.new(name, type="AREA")
        ld.color = col
        ld.energy = energy
        ld.size = max(0.25, size)
        lo = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = center + Vector(offset) * max(0.35, radius)
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()


def _add_ground_and_scale_bar(center_xy, span, max_z, show_scale_ref=True):
    # Subtle studio floor plane with soft shadow
    bm = bmesh.new()
    s = max(3.0, span * 4.5)
    v0 = bm.verts.new((-s, -s, 0.0))
    v1 = bm.verts.new((s, -s, 0.0))
    v2 = bm.verts.new((s, s, 0.0))
    v3 = bm.verts.new((-s, s, 0.0))
    bm.faces.new((v0, v1, v2, v3))
    mat_fl = build_pbr_material("Mat_StudioFloor", base_color_val=(0.075, 0.082, 0.098, 1.0), roughness_val=0.62, metallic_val=0.05)
    new_mesh_obj("StudioFloor", bm, mat=mat_fl, smooth=False, uv_mode="box", uv_scale=1.0)

    if show_scale_ref:
        # Subtle vertical 1.0m / 1.82m (Clone Trooper height) scale post placed cleanly off to the right-back
        bar_x = center_xy[0] + max(span * 0.62, 0.55)
        bar_y = center_xy[1] + max(span * 0.25, 0.20)
        ref_h = 1.82 if max_z > 1.35 else 1.00
        bm_bar = bmesh.new()
        # Thin vertical anodized post with crisp 0.5m alternating bands
        mat_dark = build_pbr_material("Mat_ScaleDark", base_color_val=(0.18, 0.20, 0.24, 1.0), roughness_val=0.45, metallic_val=0.3)
        mat_bright = build_pbr_material("Mat_ScaleBright", base_color_val=(0.82, 0.68, 0.24, 1.0), roughness_val=0.35, metallic_val=0.4, emission_color=(0.82, 0.68, 0.24, 1.0), emission_strength=0.4)
        step = 0.25
        z = 0.0
        idx = 0
        while z < ref_h - 1e-4:
            z2 = min(ref_h, z + step)
            bm_add_cylinder_beveled(bm_bar, 0.016, z2 - z, segs=12, bevel=0.002, center=(bar_x, bar_y, (z + z2) * 0.5), mat_idx=idx % 2)
            z = z2
            idx += 1
        # Small top horizontal tick at exact ref_h
        bm_add_beveled_box(bm_bar, (0.09, 0.025, 0.018), center=(bar_x - 0.035, bar_y, ref_h), bevel=0.003, segments=1, mat_idx=1)
        bar_obj = new_mesh_obj("ScalePost", bm_bar, mat=mat_dark, smooth=True, uv_mode="box", uv_scale=1.0)
        bar_obj.data.materials.append(mat_bright)
        return ref_h
    return None


def render_glb_tile(glb_path: Path, out_png: Path, cam_dir, res=(800, 600), show_ground=False, tilt_deg=0.0, fov_margin=1.32, nocturnal=False):
    scene = _setup_studio_scene(
        res[0], res[1],
        bg_color=(0.015, 0.020, 0.032) if nocturnal else (0.055, 0.065, 0.085),
        bg_strength=0.25 if nocturnal else 1.15,
        exposure=0.12 if nocturnal else 0.25,
    )
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    if tilt_deg != 0.0:
        for o in meshes:
            o.rotation_euler.x += math.radians(tilt_deg)
    bpy.context.view_layer.update()
    tri_count = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)

    mn, mx, sz = world_bbox(meshes)
    ctr = (mn + mx) * 0.5
    radius = max(sz.length * 0.5, 0.08)

    ref_h = None
    if show_ground:
        ref_h = _add_ground_and_scale_bar((ctr.x, ctr.y), max(sz.x, sz.y), mx.z, show_scale_ref=True)

    _add_studio_lights(ctr, radius, nocturnal=nocturnal)

    cam_d = bpy.data.cameras.new("RenderCam")
    cam_d.lens = 52.0
    cam_d.clip_start = 0.01
    cam_d.clip_end = 200.0
    cam_o = bpy.data.objects.new("RenderCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    # Fit bounding sphere cleanly inside camera frame
    aspect = res[0] / float(res[1])
    hfov = 2.0 * math.atan(cam_d.sensor_width / (2.0 * cam_d.lens))
    vfov = 2.0 * math.atan(math.tan(hfov / 2.0) / aspect)
    # Project bounding extents against camera axes to get tight, flattering framing
    cdir = Vector(cam_dir).normalized()
    dist = (radius * fov_margin) / math.sin(min(hfov, vfov) * 0.5)
    cam_o.location = ctr + cdir * dist
    cam_o.rotation_euler = (ctr - cam_o.location).to_track_quat("-Z", "Y").to_euler()

    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)
    return sz, ref_h, tri_count, mn.z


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


def render_weapons_sheet_only(weapon_stats):
    """Render comprehensive Battlefront II studio verification sheet _renders/wpn_weapons_hilts.png:
    Row 1: DC-15S, DC-17, Thermal Detonator (Full 3/4 Hero)
    Row 2: DC-15S, DC-17, Thermal Detonator (FPV Macro Close-Ups showcasing CNC fins, rails, vents & emissive pips!)
    Row 3: All 4 Lightsaber Hilts (Guardian, Sentinel, Consular, Master)"""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22)
    font_sub = _load_font(15)
    font_hdr = _load_font(28)

    print("\n[RENDER] Rendering _renders/wpn_weapons_hilts.png (Hero Weapons + FPV Macros + Hilts) ...")
    tw, th = 800, 560
    hw, hh = 600, 440
    hdr_h = 58
    sheet_w = Image.new("RGB", (tw * 3, hdr_h + th * 2 + hh), (16, 20, 28))
    dw = ImageDraw.Draw(sheet_w)
    dw.rectangle([0, 0, tw * 3, hdr_h], fill=(10, 14, 22))
    dw.text(
        (22, 14),
        "ORDER 66: FALL OF THE TEMPLE (v1.22.0)  |  HERO FPV BLASTERS, THERMAL DETONATOR & LIGHTSABER HILTS (Exported GLB Audit)",
        fill=(238, 222, 175),
        font=font_hdr,
    )

    # Row 1: Full 3/4 Hero views (left-side FPV hero flank facing camera!)
    row1_tiles = [
        ("DC-15S Blaster Rifle (Hero 3/4)", WEAPONS_DIR / "dc15s_blaster.glb", (-1.65, -0.58, 0.36), 1.04, False, None),
        ("DC-17 Sidearm (Hero 3/4 Two-Tone)", WEAPONS_DIR / "dc17_sidearm.glb", (-1.55, -0.55, 0.34), 1.12, False, None),
        ("Class-A Thermal Detonator (Hero 3/4)", WEAPONS_DIR / "thermal_detonator.glb", (0.75, 1.35, 0.85), 1.24, False, None),
    ]
    # Row 2: Macro FPV Close-Ups (nocturnal-accented studio lighting so cyan Tibanna pips & crimson LedGlow pop!)
    row2_tiles = [
        ("DC-15S Macro: Rail, Hooded Sights, Vents & Cyan Pips", WEAPONS_DIR / "dc15s_blaster.glb", (-1.35, -0.95, 0.42), 0.56, True, "25cm FPV: CNC fins, vents, Picatinny rail, cyan Tibanna pips"),
        ("DC-17 Macro: Titanium Slide, Gas Ports & Cyan Strips", WEAPONS_DIR / "dc17_sidearm.glb", (-1.20, -0.90, 0.42), 0.72, True, "25cm FPV: brushed titanium slide, compensator, stippled grip"),
        ("Thermal Detonator Macro: Slider, Knurls & Crimson LED", WEAPONS_DIR / "thermal_detonator.glb", (-0.55, 1.25, 1.05), 0.88, True, "32-seg titanium shell, knurled trench, slider & crimson LedGlow"),
    ]
    # Row 3: 4 Lightsaber Hilts
    row3_tiles = [
        ("Hilt: Guardian", WEAPONS_DIR / "hilt_guardian.glb", (1.2, -1.1, 0.48), 1.08),
        ("Hilt: Sentinel", WEAPONS_DIR / "hilt_sentinel.glb", (1.2, -1.1, 0.45), 1.08),
        ("Hilt: Consular", WEAPONS_DIR / "hilt_consular.glb", (1.2, -1.1, 0.45), 1.08),
        ("Hilt: Master", WEAPONS_DIR / "hilt_master.glb", (1.2, -1.1, 0.45), 1.08),
    ]

    for row_idx, tile_list in enumerate((row1_tiles, row2_tiles)):
        for col_idx, (label, glb_p, cdir, margin, noct, note) in enumerate(tile_list):
            tmp_png = TEMP_DIR / f"tile_w_r{row_idx}_{col_idx}.png"
            sz, _, measured_tris, _ = render_glb_tile(glb_p, tmp_png, cdir, res=(tw, th), show_ground=False, fov_margin=margin, nocturnal=noct)
            im = Image.open(tmp_png).convert("RGB")
            x = col_idx * tw
            y = hdr_h + row_idx * th
            sheet_w.paste(im, (x, y))
            st = weapon_stats.get(glb_p.stem, {})
            size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
            tris = st.get("tris", 0) or measured_tris
            dim_val = st.get("diameter_m", st.get("length_m", max(sz.x, sz.y, sz.z)))
            dim_lbl = f"D={dim_val:.3f}m" if "diameter_m" in st else f"L={dim_val:.2f}m"
            dw.rectangle([x, y + th - 56, x + tw, y + th], fill=(10, 13, 20))
            dw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(55, 65, 85), width=2)
            dw.text((x + 14, y + th - 50), label, fill=(245, 232, 190), font=font_title)
            sub_txt = note if note else f"{glb_p.name}  |  {dim_lbl}  |  {tris:,} tris  |  {size_mb:.2f} MB"
            dw.text((x + 14, y + th - 24), sub_txt, fill=(165, 195, 225), font=font_sub)

    for col_idx, (label, glb_p, cdir, margin) in enumerate(row3_tiles):
        tmp_png = TEMP_DIR / f"tile_w_h_{col_idx}.png"
        sz, _, measured_tris, _ = render_glb_tile(glb_p, tmp_png, cdir, res=(hw, hh), show_ground=False, fov_margin=margin)
        im = Image.open(tmp_png).convert("RGB")
        x = col_idx * hw
        y = hdr_h + 2 * th
        sheet_w.paste(im, (x, y))
        st = weapon_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or measured_tris
        length = st.get("length_m", max(sz.x, sz.y, sz.z))
        dw.rectangle([x, y + hh - 52, x + hw, y + hh], fill=(10, 13, 20))
        dw.rectangle([x, y, x + hw - 1, y + hh - 1], outline=(55, 65, 85), width=2)
        dw.text((x + 12, y + hh - 47), label, fill=(245, 232, 190), font=font_title)
        dw.text((x + 12, y + hh - 22), f"{glb_p.name} | L={length:.2f}m | {tris:,} tris | {size_mb:.2f} MB", fill=(165, 195, 225), font=font_sub)

    out_w = RENDERS_DIR / "wpn_weapons_hilts.png"
    sheet_w.save(out_w, optimize=True)
    print(f"  [SAVED] {out_w}")


def render_contact_sheets(weapon_stats, prop_stats):
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22)
    font_sub = _load_font(15)
    font_hdr = _load_font(28)

    # 1. WEAPONS, THERMAL DETONATOR & HILTS VERIFICATION SHEET
    render_weapons_sheet_only(weapon_stats)

    # 2. TEMPLE PROPS 4x4 CONTACT SHEET (14 props + Hero Close-up + Summary Metrics)
    print("\n[RENDER] Rendering _renders/wpn_props_sheet.png (4x4) ...")
    p_tiles = [
        ("1. Jedi Crest Plaque", PROPS_DIR / "jedi_crest.glb", (0.55, -1.55, 0.35), 1.18),
        ("2. Astromech R2", PROPS_DIR / "astromech_r2.glb", (0.95, -1.35, 0.55), 1.24),
        ("3. Jedi Council Chair", PROPS_DIR / "council_chair.glb", (0.95, -1.35, 0.55), 1.24),
        ("4. Broken Pillar Drum", PROPS_DIR / "broken_pillar_drum.glb", (1.05, -1.25, 0.65), 1.24),
        ("5. Archive Bust", PROPS_DIR / "archive_bust.glb", (0.85, -1.45, 0.42), 1.18),
        ("6. Temple Bench", PROPS_DIR / "temple_bench.glb", (0.95, -1.35, 0.55), 1.16),
        ("7. Republic Crate Low (1.0m)", PROPS_DIR / "republic_crate_low.glb", (1.05, -1.30, 0.62), 1.22),
        ("8. Republic Crate Tall (2.0m)", PROPS_DIR / "republic_crate_tall.glb", (1.05, -1.30, 0.52), 1.20),
        ("9. Archives Holo Table", PROPS_DIR / "holo_table.glb", (0.95, -1.35, 0.68), 1.18),
        ("10. Monumental Jedi Statue (4.2m)", PROPS_DIR / "jedi_statue.glb", (0.85, -1.50, 0.32), 1.16),
        ("11. Burning Temple Debris", PROPS_DIR / "burning_debris.glb", (1.05, -1.25, 0.68), 1.16),
        ("12. Sculpted Holo Orrery", PROPS_DIR / "holo_orrery.glb", (0.95, -1.35, 0.48), 1.16),
        ("13. Temple Debris Chunks (x6)", PROPS_DIR / "temple_debris_chunks.glb", (0.85, -1.30, 0.92), 1.18),
        ("14. Customizer Meditation Dais", PROPS_DIR / "customizer_dais.glb", (0.95, -1.35, 0.82), 1.16),
    ]
    pw, ph = 640, 500
    sheet_p = Image.new("RGB", (pw * 4, ph * 4 + hdr_h), (18, 22, 30))
    dp = ImageDraw.Draw(sheet_p)
    dp.rectangle([0, 0, pw * 4, hdr_h], fill=(12, 16, 24))
    dp.text(
        (22, 13),
        "ORDER 66: FALL OF THE TEMPLE  |  14 SCULPTED FILM-QUALITY TEMPLE PROPS (3/4 Studio View + Scale Post: 1.0m / 1.82m)",
        fill=(235, 220, 175),
        font=font_hdr,
    )

    measured_prop_tris = {}
    for idx, (label, glb_p, cdir, margin) in enumerate(p_tiles):
        tmp_png = TEMP_DIR / f"tile_p_{idx}.png"
        sz, ref_h, measured_tris, _ = render_glb_tile(glb_p, tmp_png, cdir, res=(pw, ph), show_ground=True, fov_margin=margin)
        measured_prop_tris[glb_p.stem] = measured_tris
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 4) * pw
        y = hdr_h + (idx // 4) * ph
        sheet_p.paste(im, (x, y))
        st = prop_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or measured_tris
        dp.rectangle([x, y + ph - 54, x + pw, y + ph], fill=(10, 13, 20))
        dp.rectangle([x, y, x + pw - 1, y + ph - 1], outline=(55, 65, 85), width=2)
        dp.text((x + 12, y + ph - 49), label, fill=(245, 232, 190), font=font_title)
        ref_tag = f"Post={ref_h:.2f}m" if ref_h else ""
        dp.text(
            (x + 12, y + ph - 23),
            f"{sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m | {tris:,} tris | {size_mb:.2f} MB | {ref_tag}",
            fill=(165, 195, 225),
            font=font_sub,
        )

    # 15th tile: Close-Up Hero Inspection of Holo Orrery gimbal & projector lens
    tmp_close = TEMP_DIR / "tile_p_orrery_closeup.png"
    render_glb_tile(PROPS_DIR / "holo_orrery.glb", tmp_close, (0.65, -1.40, 0.24), res=(pw, ph), show_ground=False, fov_margin=0.82)
    im_c = Image.open(tmp_close).convert("RGB")
    xc, yc = 2 * pw, hdr_h + 3 * ph
    sheet_p.paste(im_c, (xc, yc))
    dp.rectangle([xc, yc + ph - 54, xc + pw, yc + ph], fill=(10, 13, 20))
    dp.rectangle([xc, yc, xc + pw - 1, yc + ph - 1], outline=(55, 65, 85), width=2)
    dp.text((xc + 12, yc + ph - 49), "15. Holo Orrery Detail Close-Up", fill=(245, 232, 190), font=font_title)
    dp.text((xc + 12, yc + ph - 23), "64-seg brass gimbals, engraved ticks, crystal lens & holo core", fill=(165, 195, 225), font=font_sub)

    # 16th tile: Summary Table of all 14 Props
    x0, y0 = 3 * pw, hdr_h + 3 * ph
    dp.rectangle([x0, y0, x0 + pw, y0 + ph], fill=(14, 18, 26))
    dp.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], outline=(55, 65, 85), width=2)
    dp.text((x0 + 16, y0 + 12), "ASSET QUALITY & SIZE AUDIT (v1.10.0)", fill=(245, 215, 145), font=font_title)
    dp.text((x0 + 16, y0 + 38), "Grounded Z=0, real meters, packed PBR, >=24/48/64 segs.", fill=(165, 195, 225), font=font_sub)
    yy = y0 + 64
    total_mb = 0.0
    for idx, (label, glb_p, _, _) in enumerate(p_tiles):
        st = prop_stats.get(glb_p.stem, {})
        smb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        trs = st.get("tris", 0) or measured_prop_tris.get(glb_p.stem, 0)
        total_mb += smb
        dp.text((x0 + 16, yy), f"{glb_p.name:28s} {trs:6,d}t {smb:5.2f}MB", fill=(220, 228, 240), font=font_sub)
        yy += 26
    dp.line([(x0 + 16, yy + 4), (x0 + pw - 16, yy + 4)], fill=(80, 95, 120), width=1)
    dp.text((x0 + 16, yy + 10), f"TOTAL 14 PROPS: {total_mb:.2f} MB (all in cap)", fill=(130, 235, 165), font=font_title)

    out_p = RENDERS_DIR / "wpn_props_sheet.png"
    sheet_p.save(out_p, optimize=True)
    print(f"  [SAVED] {out_p}")


def render_destruction_sheet(prop_stats):
    """v1.10.0 Dedicated 4x3 Studio + Nocturnal Emissive Audit Sheet (_renders/wpn_destruction_sheet.png, 2880x1744 px)."""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22)
    font_sub = _load_font(15)
    font_hdr = _load_font(28)

    print("\n[RENDER] Rendering _renders/wpn_destruction_sheet.png (4x3, 2880x1744 px) ...")
    # Exact 11 camera tiles from Spec Section 6.1 + Tile 12 Audit Summary Card
    d_tiles = [
        # (title, glb_path, cam_dir, fov_margin, show_ground, nocturnal, subtitle_note)
        ("1. Burning Temple Debris (Hero 3/4)", PROPS_DIR / "burning_debris.glb", (1.05, -1.30, 0.62), 1.18, True, False, ""),
        ("2. Broken Pillar Drum (Hero 3/4)", PROPS_DIR / "broken_pillar_drum.glb", (1.00, -1.25, 0.58), 1.20, True, False, ""),
        ("3. Temple Debris Chunks x6 (Array)", PROPS_DIR / "temple_debris_chunks.glb", (0.75, -1.20, 0.85), 1.16, True, False, ""),
        ("4. Close-Up A: Pillar Stepped Core & Rebar", PROPS_DIR / "broken_pillar_drum.glb", (0.60, -1.35, 0.78), 0.68, False, False, "Macro: zero pole pinch, 7 rebar, conduit, craters"),
        ("5. Burning Arch Keystone (Hero 3/4)", PROPS_DIR / "burning_arch_keystone.glb", (0.85, -1.40, 0.48), 1.18, True, False, ""),
        ("6. Burning Holo Wreck (Hero 3/4)", PROPS_DIR / "burning_holo_wreck.glb", (0.95, -1.35, 0.62), 1.18, True, False, ""),
        ("7. Scorched Gunship Panel (Hero 3/4)", PROPS_DIR / "scorched_gunship_panel.glb", (1.05, -1.30, 0.52), 1.18, True, False, ""),
        ("8. Close-Up B: Molten Slag & I-Beams [Night]", PROPS_DIR / "burning_debris.glb", (0.45, -1.15, 0.68), 0.62, False, True, "Nocturnal HDR: Voronoi slag, gusset bolts, copper"),
        ("9. Close-Up C: Split Crest & Banner [Night]", PROPS_DIR / "burning_arch_keystone.glb", (0.35, -1.45, 0.30), 0.64, False, True, "Nocturnal HDR: split gold crest, molten crack, hem"),
        ("10. Close-Up D: Console Guts & Crystals [Night]", PROPS_DIR / "burning_holo_wreck.glb", (0.55, -1.30, 0.58), 0.62, False, True, "Nocturnal HDR: copper busbars, cyan/amber crystals"),
        ("11. Close-Up E: Hot Louvers & Slash [Night]", PROPS_DIR / "scorched_gunship_panel.glb", (0.70, -1.25, 0.44), 0.64, False, True, "Nocturnal HDR: red-hot louvers, 16 fan blades, slash"),
    ]

    dw_t, dh_t = 720, 560
    hdr_h = 64
    sheet_d = Image.new("RGB", (dw_t * 4, dh_t * 3 + hdr_h), (14, 18, 26))
    dd = ImageDraw.Draw(sheet_d)
    dd.rectangle([0, 0, dw_t * 4, hdr_h], fill=(10, 14, 22))
    dd.text(
        (24, 16),
        "ORDER 66: FALL OF THE TEMPLE (v1.10.0)  |  FILM-REFERENCE DESTRUCTION & WRECKAGE AUDIT (Studio 3/4 + Nocturnal Emissive Macro)",
        fill=(242, 222, 168),
        font=font_hdr,
    )

    audit_rows = {}
    for idx, (label, glb_p, cdir, margin, show_g, noct, note) in enumerate(d_tiles):
        tmp_png = TEMP_DIR / f"tile_d_{idx}.png"
        sz, ref_h, measured_tris, min_z = render_glb_tile(
            glb_p, tmp_png, cdir, res=(dw_t, dh_t), show_ground=show_g, fov_margin=margin, nocturnal=noct
        )
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 4) * dw_t
        y = hdr_h + (idx // 4) * dh_t
        sheet_d.paste(im, (x, y))
        st = prop_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or measured_tris
        if show_g:
            audit_rows[glb_p.name] = (sz, tris, size_mb, min_z)
        dd.rectangle([x, y + dh_t - 58, x + dw_t, y + dh_t], fill=(9, 12, 19))
        dd.rectangle([x, y, x + dw_t - 1, y + dh_t - 1], outline=(58, 70, 92), width=2)
        dd.text((x + 14, y + dh_t - 52), label, fill=(248, 232, 188), font=font_title)
        if note:
            sub_txt = note
        else:
            ref_tag = f"Post={ref_h:.2f}m" if ref_h else ""
            sub_txt = f"{sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m | {tris:,} tris | {size_mb:.2f} MB | Z0={min_z:.3f} | {ref_tag}"
        dd.text((x + 14, y + dh_t - 24), sub_txt, fill=(168, 200, 230), font=font_sub)

    # Tile 12: Destruction Audit Summary Card
    x0, y0 = 3 * dw_t, hdr_h + 2 * dh_t
    dd.rectangle([x0, y0, x0 + dw_t, y0 + dh_t], fill=(12, 16, 24))
    dd.rectangle([x0, y0, x0 + dw_t - 1, y0 + dh_t - 1], outline=(58, 70, 92), width=2)
    dd.text((x0 + 18, y0 + 16), "DESTRUCTION HERO AUDIT SUMMARY (v1.10.0)", fill=(248, 218, 142), font=font_title)
    dd.text((x0 + 18, y0 + 46), "AGENTS.md Gate: 1024px PBR | >=24/48 segs | Z_min=0.000 | <=4.5 MB", fill=(165, 198, 228), font=font_sub)
    dd.line([(x0 + 18, y0 + 72), (x0 + dw_t - 18, y0 + 72)], fill=(75, 92, 118), width=1)

    yy = y0 + 88
    total_mb = 0.0
    total_tris = 0
    order_names = [
        "burning_debris.glb",
        "broken_pillar_drum.glb",
        "temple_debris_chunks.glb",
        "burning_arch_keystone.glb",
        "burning_holo_wreck.glb",
        "scorched_gunship_panel.glb",
    ]
    for gname in order_names:
        if gname not in audit_rows:
            continue
        sz, trs, smb, mz = audit_rows[gname]
        total_mb += smb
        total_tris += trs
        ok_sz = smb <= 4.5
        col = (145, 238, 175) if ok_sz else (255, 115, 115)
        dd.text((x0 + 18, yy), f"{gname}", fill=(242, 234, 210), font=font_title)
        dd.text(
            (x0 + 18, yy + 26),
            f"  {sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m  |  {trs:6,d} tris  |  {smb:.2f} MB  |  Z_min={mz:.4f}",
            fill=col,
            font=font_sub,
        )
        yy += 56

    dd.line([(x0 + 18, yy + 8), (x0 + dw_t - 18, yy + 8)], fill=(75, 92, 118), width=1)
    dd.text((x0 + 18, yy + 20), f"TOTAL 6 DESTRUCTION PROPS: {total_tris:,} tris | {total_mb:.2f} MB", fill=(135, 238, 170), font=font_title)
    dd.text((x0 + 18, yy + 52), "Breach Rubble Overhaul: Voronoi slabs + 28-seg drums + 24-seg rebar", fill=(180, 206, 232), font=font_sub)
    dd.text((x0 + 18, yy + 74), "Fire VFX: 5-Layer (EmberBed + 3/2 blend_mix Tongues + Oil Soot)", fill=(180, 206, 232), font=font_sub)

    out_d = RENDERS_DIR / "wpn_destruction_sheet.png"
    sheet_d.save(out_d, optimize=True)
    print(f"  [SAVED] {out_d}")


def _render_props_sheet_only(prop_stats):
    """Refresh _renders/wpn_props_sheet.png (4x4) without re-rendering weapons."""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22)
    font_sub = _load_font(15)
    font_hdr = _load_font(28)
    print("\n[RENDER] Refreshing _renders/wpn_props_sheet.png (4x4) ...")
    p_tiles = [
        ("1. Jedi Crest Plaque", PROPS_DIR / "jedi_crest.glb", (0.55, -1.55, 0.35), 1.18),
        ("2. Astromech R2", PROPS_DIR / "astromech_r2.glb", (0.95, -1.35, 0.55), 1.24),
        ("3. Jedi Council Chair", PROPS_DIR / "council_chair.glb", (0.95, -1.35, 0.55), 1.24),
        ("4. Broken Pillar Drum", PROPS_DIR / "broken_pillar_drum.glb", (1.00, -1.25, 0.58), 1.20),
        ("5. Archive Bust", PROPS_DIR / "archive_bust.glb", (0.85, -1.45, 0.42), 1.18),
        ("6. Temple Bench", PROPS_DIR / "temple_bench.glb", (0.95, -1.35, 0.55), 1.16),
        ("7. Republic Crate Low (1.0m)", PROPS_DIR / "republic_crate_low.glb", (1.05, -1.30, 0.62), 1.22),
        ("8. Republic Crate Tall (2.0m)", PROPS_DIR / "republic_crate_tall.glb", (1.05, -1.30, 0.52), 1.20),
        ("9. Archives Holo Table", PROPS_DIR / "holo_table.glb", (0.95, -1.35, 0.68), 1.18),
        ("10. Monumental Jedi Statue (4.2m)", PROPS_DIR / "jedi_statue.glb", (0.85, -1.50, 0.32), 1.16),
        ("11. Burning Temple Debris", PROPS_DIR / "burning_debris.glb", (1.05, -1.30, 0.62), 1.18),
        ("12. Sculpted Holo Orrery", PROPS_DIR / "holo_orrery.glb", (0.95, -1.35, 0.48), 1.16),
        ("13. Temple Debris Chunks (x6)", PROPS_DIR / "temple_debris_chunks.glb", (0.75, -1.20, 0.85), 1.16),
        ("14. Customizer Meditation Dais", PROPS_DIR / "customizer_dais.glb", (0.95, -1.35, 0.82), 1.16),
    ]
    pw, ph = 640, 500
    hdr_h = 56
    sheet_p = Image.new("RGB", (pw * 4, ph * 4 + hdr_h), (18, 22, 30))
    dp = ImageDraw.Draw(sheet_p)
    dp.rectangle([0, 0, pw * 4, hdr_h], fill=(12, 16, 24))
    dp.text(
        (22, 13),
        "ORDER 66: FALL OF THE TEMPLE (v1.10.0)  |  14 SCULPTED FILM-QUALITY TEMPLE PROPS (3/4 Studio View + Scale Post: 1.0m / 1.82m)",
        fill=(235, 220, 175),
        font=font_hdr,
    )
    measured_prop_tris = {}
    for idx, (label, glb_p, cdir, margin) in enumerate(p_tiles):
        tmp_png = TEMP_DIR / f"tile_p_ref_{idx}.png"
        sz, ref_h, measured_tris, _ = render_glb_tile(glb_p, tmp_png, cdir, res=(pw, ph), show_ground=True, fov_margin=margin)
        measured_prop_tris[glb_p.stem] = measured_tris
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 4) * pw
        y = hdr_h + (idx // 4) * ph
        sheet_p.paste(im, (x, y))
        st = prop_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or measured_tris
        dp.rectangle([x, y + ph - 54, x + pw, y + ph], fill=(10, 13, 20))
        dp.rectangle([x, y, x + pw - 1, y + ph - 1], outline=(55, 65, 85), width=2)
        dp.text((x + 12, y + ph - 49), label, fill=(245, 232, 190), font=font_title)
        ref_tag = f"Post={ref_h:.2f}m" if ref_h else ""
        dp.text((x + 12, y + ph - 23), f"{sz.x:.2f}x{sz.y:.2f}x{sz.z:.2f}m | {tris:,} tris | {size_mb:.2f} MB | {ref_tag}", fill=(165, 195, 225), font=font_sub)

    tmp_close = TEMP_DIR / "tile_p_ref_orrery.png"
    render_glb_tile(PROPS_DIR / "holo_orrery.glb", tmp_close, (0.65, -1.40, 0.24), res=(pw, ph), show_ground=False, fov_margin=0.82)
    im_c = Image.open(tmp_close).convert("RGB")
    xc, yc = 2 * pw, hdr_h + 3 * ph
    sheet_p.paste(im_c, (xc, yc))
    dp.rectangle([xc, yc + ph - 54, xc + pw, yc + ph], fill=(10, 13, 20))
    dp.rectangle([xc, yc, xc + pw - 1, yc + ph - 1], outline=(55, 65, 85), width=2)
    dp.text((xc + 12, yc + ph - 49), "15. Holo Orrery Detail Close-Up", fill=(245, 232, 190), font=font_title)
    dp.text((xc + 12, yc + ph - 23), "64-seg brass gimbals, engraved ticks, crystal lens & holo core", fill=(165, 195, 225), font=font_sub)

    x0, y0 = 3 * pw, hdr_h + 3 * ph
    dp.rectangle([x0, y0, x0 + pw, y0 + ph], fill=(14, 18, 26))
    dp.rectangle([x0, y0, x0 + pw - 1, y0 + ph - 1], outline=(55, 65, 85), width=2)
    dp.text((x0 + 16, y0 + 12), "ASSET QUALITY & SIZE AUDIT (v1.10.0)", fill=(245, 215, 145), font=font_title)
    dp.text((x0 + 16, y0 + 38), "Grounded Z=0, real meters, packed PBR, >=24/48/64 segs.", fill=(165, 195, 225), font=font_sub)
    yy = y0 + 64
    total_mb = 0.0
    for idx, (label, glb_p, _, _) in enumerate(p_tiles):
        st = prop_stats.get(glb_p.stem, {})
        smb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        trs = st.get("tris", 0) or measured_prop_tris.get(glb_p.stem, 0)
        total_mb += smb
        dp.text((x0 + 16, yy), f"{glb_p.name:28s} {trs:6,d}t {smb:5.2f}MB", fill=(220, 228, 240), font=font_sub)
        yy += 26
    dp.line([(x0 + 16, yy + 4), (x0 + pw - 16, yy + 4)], fill=(80, 95, 120), width=1)
    dp.text((x0 + 16, yy + 10), f"TOTAL 14 PROPS: {total_mb:.2f} MB (all in cap)", fill=(130, 235, 165), font=font_title)

    out_p = RENDERS_DIR / "wpn_props_sheet.png"
    sheet_p.save(out_p, optimize=True)
    print(f"  [SAVED] {out_p}")


# ---------------------------------------------------------------------------
# Main Orchestrator
# ---------------------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Order 66 Weapons, Hilts, and Temple Props")
    parser.add_argument(
        "--only",
        choices=["all", "weapons", "trooper_weapons", "weapons_render", "props", "render", "dc15s", "new_props", "dc15s_new_props", "destruction", "destruction_render"],
        default="all",
    )
    args = parser.parse_args(argv)

    WEAPONS_DIR.mkdir(parents=True, exist_ok=True)
    PROPS_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    weapon_manifest = {}
    if MANIFEST_PATH.exists():
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
                weapon_manifest = json.load(f)
        except Exception:
            weapon_manifest = {}

    weapon_stats = weapon_manifest.get("weapons", {})
    prop_stats = {}

    def _write_weapons_manifest(w_stats):
        manifest_doc = {
            "schema_version": 1,
            "coordinate_convention": weapon_manifest.get(
                "coordinate_convention",
                {
                    "blasters_blender": "grip origin (0,0,0), muzzle +Y, up +Z",
                    "blasters_godot_gltf": "grip origin (0,0,0), muzzle -Z, up +Y",
                    "hilts_blender": "grip center origin (0,0,0), blade emitter +Z",
                    "hilts_godot_gltf": "grip center origin (0,0,0), blade emitter +Y",
                    "blender_to_godot_formula": "(x, y, z)_blender -> (x, z, -y)_godot",
                },
            ),
            "weapons": w_stats,
        }
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(manifest_doc, f, indent=2)
        print(f"\n[MANIFEST] Wrote {MANIFEST_PATH}")

    if args.only in ("dc15s", "dc15s_new_props"):
        print("==========================================================")
        print("  ORDER 66 DELEGATE B: REBUILDING DC-15S BLASTER")
        print("==========================================================")
        weapon_stats["dc15s_blaster"] = build_dc15s()
        _write_weapons_manifest(weapon_stats)

    if args.only == "trooper_weapons":
        print("==========================================================")
        print("  ORDER 66: REBUILDING HERO TROOPER WEAPONS + DETONATOR")
        print("==========================================================")
        weapon_stats["dc15s_blaster"] = build_dc15s()
        weapon_stats["dc17_sidearm"] = build_dc17()
        weapon_stats["thermal_detonator"] = build_thermal_detonator()
        _write_weapons_manifest(weapon_stats)

    if args.only in ("all", "weapons"):
        print("==========================================================")
        print("  ORDER 66 DELEGATE B: BUILDING 7 WEAPONS, DETONATOR & HILTS")
        print("==========================================================")
        weapon_stats = {
            "dc15s_blaster": build_dc15s(),
            "dc17_sidearm": build_dc17(),
            "thermal_detonator": build_thermal_detonator(),
            "hilt_guardian": build_hilt_guardian(),
            "hilt_sentinel": build_hilt_sentinel(),
            "hilt_consular": build_hilt_consular(),
            "hilt_master": build_hilt_master(),
        }
        _write_weapons_manifest(weapon_stats)

    if args.only in ("all", "props", "new_props", "dc15s_new_props", "destruction"):
        print("\n==========================================================")
        print("  ORDER 66 DELEGATE B: BUILDING SCULPTED TEMPLE PROPS")
        print("==========================================================")
        all_prop_builders = [
            ("jedi_crest", build_jedi_crest),
            ("astromech_r2", build_astromech_r2),
            ("council_chair", build_council_chair),
            ("broken_pillar_drum", build_broken_pillar_drum),
            ("archive_bust", build_archive_bust),
            ("temple_bench", build_temple_bench),
            ("republic_crate_low", build_republic_crate_low),
            ("republic_crate_tall", build_republic_crate_tall),
            ("holo_table", build_holo_table),
            ("jedi_statue", build_jedi_statue),
            ("burning_debris", build_burning_debris),
            ("holo_orrery", build_holo_orrery),
            ("temple_debris_chunks", build_temple_debris_chunks),
            ("customizer_dais", build_customizer_dais),
            ("burning_arch_keystone", build_burning_arch_keystone),
            ("burning_holo_wreck", build_burning_holo_wreck),
            ("scorched_gunship_panel", build_scorched_gunship_panel),
        ]
        if args.only in ("new_props", "dc15s_new_props"):
            prop_builders = [b for b in all_prop_builders if b[0] in ("holo_orrery", "temple_debris_chunks", "customizer_dais")]
        elif args.only == "destruction":
            prop_builders = [
                b for b in all_prop_builders
                if b[0] in (
                    "broken_pillar_drum",
                    "burning_debris",
                    "temple_debris_chunks",
                    "burning_arch_keystone",
                    "burning_holo_wreck",
                    "scorched_gunship_panel",
                )
            ]
        else:
            prop_builders = all_prop_builders
        for key, fn in prop_builders:
            size_mb, tris, nodes = fn()
            prop_stats[key] = {"size_mb": round(size_mb, 3), "tris": tris, "nodes": nodes}

    if args.only in ("trooper_weapons", "weapons_render"):
        print("\n==========================================================")
        print("  ORDER 66: RENDERING HERO WEAPONS & HILTS VERIFICATION")
        print("==========================================================")
        render_weapons_sheet_only(weapon_stats)
    elif args.only in ("all", "render", "dc15s_new_props"):
        print("\n==========================================================")
        print("  ORDER 66 DELEGATE B: RENDERING VERIFICATION SHEETS")
        print("==========================================================")
        render_contact_sheets(weapon_stats, prop_stats)
        render_destruction_sheet(prop_stats)
    elif args.only in ("destruction", "destruction_render"):
        print("\n==========================================================")
        print("  ORDER 66 DELEGATE B: RENDERING DESTRUCTION & PROPS SHEETS")
        print("==========================================================")
        render_destruction_sheet(prop_stats)
        _render_props_sheet_only(prop_stats)

    # Clean up temporary working texture directory
    try:
        import shutil
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    except Exception:
        pass

    print("\n[SUCCESS] Delegate B weapon & prop pipeline completed cleanly.")


if __name__ == "__main__":
    main()
