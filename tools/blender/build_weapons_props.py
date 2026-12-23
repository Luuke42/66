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


def _save_pbr_set(prefix: str, albedo: np.ndarray, height: np.ndarray, rough: np.ndarray,
                  metal: np.ndarray = None, emissive: np.ndarray = None, normal_strength: float = 2.4):
    paths = {}
    bc_path = TEMP_DIR / f"proc_{prefix}_bc.jpg"
    Image.fromarray(np.clip(albedo * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
        bc_path, format="JPEG", quality=91, optimize=True
    )
    paths["base_color"] = bc_path

    n_path = TEMP_DIR / f"proc_{prefix}_n.png"
    Image.fromarray(_height_to_normal(height, strength=normal_strength), mode="RGB").save(
        n_path, format="PNG", optimize=True
    )
    paths["normal"] = n_path

    r_path = TEMP_DIR / f"proc_{prefix}_r.png"
    Image.fromarray(np.clip(rough * 255.0, 0, 255).astype(np.uint8), mode="L").save(
        r_path, format="PNG", optimize=True
    )
    paths["roughness"] = r_path

    if metal is not None:
        m_path = TEMP_DIR / f"proc_{prefix}_m.png"
        Image.fromarray(np.clip(metal * 255.0, 0, 255).astype(np.uint8), mode="L").save(
            m_path, format="PNG", optimize=True
        )
        paths["metallic"] = m_path

    if emissive is not None:
        e_path = TEMP_DIR / f"proc_{prefix}_e.png"
        Image.fromarray(np.clip(emissive * 255.0, 0, 255).astype(np.uint8), mode="RGB").save(
            e_path, format="PNG", optimize=True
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
    bc_out = TEMP_DIR / f"lambert2_Base_color_dc15s_{max_dim}.jpg"
    mt_out = TEMP_DIR / f"lambert2_Metallic_dc15s_{max_dim}.png"
    rg_out = TEMP_DIR / f"lambert2_Roughness_dc15s_{max_dim}.png"

    bc_img = Image.fromarray(np.clip(bc, 0, 255).astype(np.uint8), mode="RGB").resize(
        (max_dim, max_dim), Image.Resampling.LANCZOS
    )
    mt_img = Image.fromarray(np.clip(mt, 0, 255).astype(np.uint8), mode="L").resize(
        (max_dim, max_dim), Image.Resampling.LANCZOS
    )
    rg_img = Image.fromarray(np.clip(rg, 0, 255).astype(np.uint8), mode="L").resize(
        (max_dim, max_dim), Image.Resampling.LANCZOS
    )
    bc_img.save(bc_out, format="JPEG", quality=90, optimize=True)
    mt_img.save(mt_out, format="PNG", optimize=True)
    rg_img.save(rg_out, format="PNG", optimize=True)

    # Also refresh Godot-extracted companion DC-15S textures in assets/weapons/ if present
    ext_bc = WEAPONS_DIR / f"dc15s_blaster_lambert2_Base_color_dc15s_{max_dim}.jpg"
    ext_mr = WEAPONS_DIR / f"dc15s_blaster_lambert2_Metallic_dc15s_{max_dim}-lambert2_Roughness_dc15s_{max_dim}.png"
    if ext_bc.exists():
        bc_img.save(ext_bc, format="JPEG", quality=90, optimize=True)
    if ext_mr.exists():
        # glTF 2.0 MetallicRoughness texture packing: R=255 (AO unused), G=Roughness, B=Metallic
        mr_rgb = np.stack(
            [np.full((max_dim, max_dim), 255, dtype=np.uint8), np.asarray(rg_img, dtype=np.uint8), np.asarray(mt_img, dtype=np.uint8)],
            axis=-1,
        )
        Image.fromarray(mr_rgb, mode="RGB").save(ext_mr, format="PNG", optimize=True)

    nm_out = prepare_image_file(tex_dir / "lambert2_Normal.png", max_dim=max_dim, tag="dc15s")
    em_out = prepare_image_file(tex_dir / "lambert2_Emissive.png", max_dim=max_dim, tag="dc15s")
    return bc_out, mt_out, rg_out, nm_out, em_out


def build_dc15s():
    print("\n[WEAPON 1/6] Building dc15s_blaster.glb ...")
    reset_scene()
    src = UNPACK / "dc-15s-blaster-rifle-with-markings" / "source" / "DC-15s Final.fbx"
    tex_dir = UNPACK / "dc-15s-blaster-rifle-with-markings" / "textures"
    bpy.ops.import_scene.fbx(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "DC15S_Blaster")
    apply_all_transforms([obj])

    # Wire cleaned canon 501st weathered gunmetal PBR textures (zero '5555'/'7567' decals!)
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
    # Find grip center: vertices in lower third of Z (z < mn.z + 0.35*sz.z) and rear half (y < mn.y + 0.45*sz.y)
    pts = np.array([list(v.co) for v in obj.data.vertices])
    grip_pts = pts[(pts[:, 2] < mn.z + 0.35 * sz.z) & (pts[:, 1] < mn.y + 0.45 * sz.y)]
    # Centerline X from upper barrel shroud (ignoring side folding stock protrusion)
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
    # Compute exact barrel bore center at the muzzle (+Y tip)
    pts_scaled = np.array([list(v.co) for v in obj.data.vertices])
    tip_pts = pts_scaled[pts_scaled[:, 1] > mx.y - 0.03]
    # Bore sits below the raised front sight blade (median Z of upper-mid barrel)
    barrel_ring = tip_pts[tip_pts[:, 2] < mx.z - 0.028]
    muzzle_z = float(np.median(barrel_ring[:, 2])) if len(barrel_ring) > 0 else float(mx.z - 0.05)
    muzzle_loc = Vector((0.0, float(mx.y) + 0.006, muzzle_z))

    # Build machined under-barrel tactical flashlight assembly (beveled clamp, knurled tube, bezel, glass lens)
    fl_y_center = float(mx.y) - 0.095
    fl_z_center = muzzle_z - 0.029
    fl_x_center = 0.0
    fl_lens_y = fl_y_center + 0.052

    mat_fl_body = get_proc_republic_crate_mat("Mat_DC15S_FlashlightBody", variant="hardware", seed=511, size=256)
    mat_fl_bezel = get_proc_bronze_mat("Mat_DC15S_FlashlightBezel", patina="scorched", seed=512, size=256)
    mat_fl_lens = build_pbr_material(
        "Mat_DC15S_FlashlightLens",
        base_color_val=(0.82, 0.92, 1.0, 1.0),
        metallic_val=0.05,
        roughness_val=0.08,
        emission_color=(0.75, 0.90, 1.0, 1.0),
        emission_strength=3.5,
        coat_weight=0.9,
    )

    bm_fl = bmesh.new()
    # Mounting saddle clamp bridging flashlight to under-barrel rail
    bm_add_beveled_box(bm_fl, (0.020, 0.044, 0.024), center=(fl_x_center, fl_y_center - 0.008, fl_z_center + 0.015), bevel=0.0025, segments=2, mat_idx=0)
    # Cross-bolt hex nuts on clamp sides
    bm_add_cylinder_beveled(bm_fl, 0.0042, 0.025, segs=6, bevel=0.001, center=(fl_x_center, fl_y_center - 0.018, fl_z_center + 0.016), rot=(0, math.pi / 2, 0), mat_idx=1)
    bm_add_cylinder_beveled(bm_fl, 0.0042, 0.025, segs=6, bevel=0.001, center=(fl_x_center, fl_y_center + 0.004, fl_z_center + 0.016), rot=(0, math.pi / 2, 0), mat_idx=1)

    # Turned tactical flashlight body along +Y (profile along local Z, rotated -90 deg X -> +Y!)
    fl_profile = [
        (0.0095, -0.048),  # tail switch cap
        (0.0112, -0.045),
        (0.0112, -0.036),
        (0.0102, -0.034),  # waist groove
        (0.0118, -0.030),  # main knurled housing
        (0.0118, 0.022),
        (0.0138, 0.026),   # stepped heat-sink collar
        (0.0138, 0.033),
        (0.0124, 0.035),
        (0.0146, 0.038),   # flared emitter head
        (0.0146, 0.050),
        (0.0132, 0.053),   # beveled front crown
    ]
    bm_add_lathe(bm_fl, fl_profile, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), mat_idx=0)

    # Protective emitter bezel ring (hollowed front collar)
    bezel_prof = [
        (0.0135, 0.046),
        (0.0150, 0.048),
        (0.0150, 0.055),
        (0.0122, 0.055),
        (0.0115, 0.051),
        (0.0115, 0.046),
    ]
    bm_add_lathe(bm_fl, bezel_prof, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=False, mat_idx=1)

    # Recessed parabolic glass lens dome inside emitter bezel
    lens_prof = [
        (0.0112, 0.049),
        (0.0102, 0.0512),
        (0.0068, 0.0528),
        (0.0020, 0.0534),
    ]
    bm_add_lathe(bm_fl, lens_prof, segs=28, center=(fl_x_center, fl_y_center, fl_z_center), rot=(-math.pi / 2, 0, 0), cap_bottom=False, cap_top=True, mat_idx=2)

    fl_obj = new_mesh_obj("DC15S_FlashlightHardware", bm_fl, mat=mat_fl_body, smooth=True, edge_split_deg=36, uv_mode="box", uv_scale=8.0)
    fl_obj.data.materials.append(mat_fl_bezel)
    fl_obj.data.materials.append(mat_fl_lens)

    obj = join_objects([obj, fl_obj], "DC15S_Blaster")
    flashlight_loc = Vector((fl_x_center, fl_lens_y + 0.004, fl_z_center))
    # Exact support-hand handguard palm cradle position (Y=0.270m forward of pistol grip,
    # verified against DC15S handguard cross-section X=[-0.021,+0.021], Z=[0.050,0.122]).
    foregrip_loc = Vector((0.0, 0.270, 0.056))
    emp_muzzle = add_empty_marker("Muzzle", muzzle_loc, parent=obj)
    emp_flash = add_empty_marker("Flashlight", flashlight_loc, parent=obj)
    emp_foregrip = add_empty_marker("Foregrip", foregrip_loc, parent=obj)
    print(f"    DC-15S Foregrip: Blender={[round(c, 5) for c in foregrip_loc]} | Godot={blender_to_godot(foregrip_loc)}")

    mn, mx, sz = world_bbox([obj])
    out_glb = WEAPONS_DIR / "dc15s_blaster.glb"
    size_mb, tris, nodes = export_glb([obj, emp_muzzle, emp_flash, emp_foregrip], out_glb, max_mb=5.0)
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


def build_dc17():
    print("\n[WEAPON 2/6] Building dc17_sidearm.glb ...")
    reset_scene()
    src = UNPACK / "dc-17-side-arm" / "source" / "DC-17s UV Map.fbx"
    tex_dir = UNPACK / "dc-17-side-arm" / "textures"
    bpy.ops.import_scene.fbx(filepath=str(src))
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    obj = join_objects(meshes, "DC17_Sidearm")
    apply_all_transforms([obj])

    # Rotate +90 deg around Z so muzzle (+X) points +Y (exports as -Z in Godot)
    obj.rotation_euler = (0.0, 0.0, math.pi / 2.0)
    apply_all_transforms([obj])

    # Scale to ~0.24m long along Y, center grip at (0,0,0)
    mn, mx, sz = world_bbox([obj])
    scale = 0.24 / sz.y
    pts = np.array([list(v.co) for v in obj.data.vertices])
    grip_pts = pts[(pts[:, 2] < mn.z + 0.40 * sz.z) & (pts[:, 1] < mn.y + 0.45 * sz.y)]
    center_x = float((mn.x + mx.x) * 0.5)
    grip_y = float(np.median(grip_pts[:, 1]))
    grip_z = float(np.median(grip_pts[:, 2])) + 0.012

    for v in obj.data.vertices:
        v.co.x = (v.co.x - center_x) * scale
        v.co.y = (v.co.y - grip_y) * scale
        v.co.z = (v.co.z - grip_z) * scale
    obj.data.update()

    # Wire lambert1_* PBR (OpenGL normal -> flip_green=False, blend AO gently into base color)
    bc = prepare_image_file(
        tex_dir / "lambert1_Base_color.png",
        max_dim=1024,
        as_jpeg=True,
        ao_path=tex_dir / "lambert1_Mixed_AO.png",
        ao_strength=0.55,
        tag="dc17",
    )
    rg = prepare_image_file(tex_dir / "lambert1_Roughness.png", max_dim=1024, grayscale=True, tag="dc17")
    nm = prepare_image_file(tex_dir / "lambert1_Normal_OpenGL.png", max_dim=1024, flip_green=False, tag="dc17")
    mat_dc17 = build_pbr_material(
        "Mat_DC17",
        base_color_path=bc,
        roughness_path=rg,
        normal_path=nm,
        metallic_val=0.42,
    )
    obj.data.materials.clear()
    obj.data.materials.append(mat_dc17)

    mn, mx, sz = world_bbox([obj])
    pts_scaled = np.array([list(v.co) for v in obj.data.vertices])
    tip_pts = pts_scaled[pts_scaled[:, 1] > mx.y - 0.02]
    muzzle_z = float(np.median(tip_pts[:, 2])) if len(tip_pts) > 0 else float((mn.z + mx.z) * 0.5)
    muzzle_loc = Vector((0.0, float(mx.y) + 0.004, muzzle_z))
    emp_muzzle = add_empty_marker("Muzzle", muzzle_loc, parent=obj)

    out_glb = WEAPONS_DIR / "dc17_sidearm.glb"
    size_mb, tris, nodes = export_glb([obj, emp_muzzle], out_glb, max_mb=5.0)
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
    """~1.10m tall fractured Jedi Temple column drum with fluted marble, angled bronze collar, jagged core & soot."""
    print("\n[PROP 4/11] Building broken_pillar_drum.glb ...")
    reset_scene()

    mat_marble = get_proc_marble_mat("Mat_Pillar_Marble", tone="taupe", scorch=True, seed=111, size=512)
    mat_fracture = get_proc_marble_mat("Mat_Pillar_FractureCore", tone="fracture", scorch=True, seed=112, size=512)
    mat_bronze = get_proc_bronze_mat("Mat_Pillar_BronzeCollar", patina="antique", seed=113, size=512)

    # 1. Main fluted column drum with jagged diagonal sheared fracture top (Refs 13, 14, 16, 23)
    bm = bmesh.new()
    segs = 48
    z_rings = 18
    base_r = 0.43
    rng = np.random.default_rng(1414)

    def top_height_at(ang):
        # Diagonal shear plane from ~0.76m on back-right to ~1.10m on front-left + multi-harmonic jagged fracture
        plane = 0.93 + 0.145 * math.cos(ang - 0.7) + 0.045 * math.sin(2.0 * ang + 0.4)
        jagged = 0.032 * math.sin(5.0 * ang + 1.1) + 0.018 * math.cos(9.0 * ang - 0.5) + 0.011 * math.sin(13.0 * ang)
        return plane + jagged

    # Stepped beveled architectural collar plinth at base (Z = 0.00 .. 0.14m)
    plinth_prof = [
        (0.495, 0.000),
        (0.505, 0.012),
        (0.505, 0.055),
        (0.488, 0.070),
        (0.472, 0.075),
        (0.468, 0.115),
        (0.445, 0.138),
    ]
    bm_add_lathe(bm, plinth_prof, segs=40, mat_idx=0)

    # Fluted column shaft rising from Z=0.135 to jagged top_height_at(ang)
    rings = []
    for rz in range(z_rings + 1):
        t = rz / float(z_rings)
        ring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            z_top = top_height_at(ang)
            z = 0.135 + t * (z_top - 0.135)
            # 16 subtle architectural concave flutes fading near base & chipped near top edge
            flute = max(0.0, math.cos(16.0 * ang)) ** 2.0
            fade = min(1.0, t * 6.0)
            chip = 0.018 * max(0.0, (t - 0.85) / 0.15) * (0.5 + 0.5 * math.sin(11.0 * ang + 0.3))
            r = base_r - 0.014 * flute * fade - chip
            v = bm.verts.new((r * math.cos(ang), r * math.sin(ang), z))
            ring.append(v)
        rings.append(ring)

    for k in range(z_rings):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = 0

    # Multi-ring jagged interior fractured stone cap (radial rings to center so it's a real 3D rock fracture!)
    cap_rings = [rings[-1]]
    for rr_frac in (0.78, 0.52, 0.25):
        cring = []
        for i in range(segs):
            ang = 2.0 * math.pi * i / segs
            r = base_r * rr_frac
            z_base = 0.93 + 0.145 * math.cos(ang - 0.7) * rr_frac
            # Stepped rocky fracture strata inside broken marble core
            strata = (
                0.042 * math.sin(3.0 * ang + rr_frac * 4.5)
                + 0.025 * math.cos(7.0 * ang - rr_frac * 6.0)
                + float(rng.uniform(-0.014, 0.014))
            )
            cring.append(bm.verts.new((r * math.cos(ang), r * math.sin(ang), z_base + strata)))
        cap_rings.append(cring)

    for k in range(len(cap_rings) - 1):
        r0, r1 = cap_rings[k], cap_rings[k + 1]
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = 1

    ctr_v = bm.verts.new((0.0, 0.0, 0.95))
    inner = cap_rings[-1]
    for i in range(segs):
        ni = (i + 1) % segs
        f = bm.faces.new((inner[i], inner[ni], ctr_v))
        f.material_index = 1

    drum_obj = new_mesh_obj("PillarDrum_Body", bm, mat=mat_marble, smooth=True, edge_split_deg=36, uv_mode="cyl", uv_scale=1.1)
    drum_obj.data.materials.append(mat_fracture)

    # 2. Iconic Jedi Temple angled helical bronze collar band (Refs 16 & 23), spanning across front 3/4 view!
    bm_br = bmesh.new()
    band_segs = 44
    band_arc = 0.80 * 2.0 * math.pi  # broken open gap on back-left (+Y), full bronze band gleaming on front!
    # Cross-section profile of beveled bronze collar with upper & lower trim flanges
    cs = [
        (0.432, -0.105),
        (0.468, -0.105),
        (0.474, -0.096),
        (0.474, -0.072),
        (0.459, -0.065),
        (0.459, 0.065),
        (0.474, 0.072),
        (0.474, 0.096),
        (0.468, 0.105),
        (0.432, 0.105),
    ]
    b_rings = []
    for i in range(band_segs + 1):
        u = i / float(band_segs)
        ang = -3.85 + u * band_arc
        # Helical slant just like Temple Grand Hall columns in Refs 16 & 23!
        z_mid = 0.44 + 0.17 * math.cos(ang + 0.95)
        # Outward curl/peel right at the torn metal ends!
        peel = 0.0
        if u < 0.08:
            peel = (1.0 - u / 0.08) ** 2 * 0.036
        elif u > 0.92:
            peel = ((u - 0.92) / 0.08) ** 2 * 0.044
        ring = []
        for rr, dz in cs:
            r_eff = rr + peel
            ring.append(bm_br.verts.new((r_eff * math.cos(ang), r_eff * math.sin(ang), z_mid + dz)))
        b_rings.append(ring)

    n_cs = len(cs)
    for k in range(band_segs):
        r0, r1 = b_rings[k], b_rings[k + 1]
        for j in range(n_cs):
            nj = (j + 1) % n_cs
            f = bm_br.faces.new((r0[j], r1[j], r1[nj], r0[nj]))
            f.material_index = 0
    # Cap both torn ends
    bm_br.faces.new(list(reversed(b_rings[0]))).material_index = 0
    bm_br.faces.new(b_rings[-1]).material_index = 0

    # Rivet studs along the upper & lower bronze band ribs
    for i in range(2, band_segs - 1, 4):
        u = i / float(band_segs)
        ang = -3.85 + u * band_arc
        z_mid = 0.44 + 0.17 * math.cos(ang + 0.95)
        for dz in (-0.084, 0.084):
            pos = (0.476 * math.cos(ang), 0.476 * math.sin(ang), z_mid + dz)
            bm_add_cylinder_beveled(bm_br, 0.0085, 0.011, segs=10, bevel=0.002, center=pos, rot=(0, math.pi / 2, ang), mat_idx=0)

    collar_obj = new_mesh_obj("PillarDrum_BronzeCollar", bm_br, mat=mat_bronze, smooth=True, edge_split_deg=34, uv_mode="cyl", uv_scale=1.6)

    # 3. Fractured marble rubble chunks settled cleanly at base Z=0
    bm_rb = bmesh.new()
    chunk_specs = [
        ((0.48, -0.26, 0.06), (0.22, 0.16, 0.12), (0.12, -0.18, 0.6)),
        ((-0.44, -0.32, 0.05), (0.19, 0.15, 0.10), (-0.1, 0.15, 1.4)),
        ((0.26, 0.46, 0.045), (0.17, 0.13, 0.09), (0.08, 0.12, 2.2)),
        ((-0.38, 0.36, 0.065), (0.24, 0.17, 0.13), (-0.15, -0.1, 0.9)),
        ((0.12, -0.50, 0.035), (0.14, 0.11, 0.07), (0.05, -0.06, 0.2)),
    ]
    for ctr, sz, rot in chunk_specs:
        verts = bm_add_beveled_box(bm_rb, sz, center=(0, 0, 0), bevel=0.018, segments=1, mat_idx=0)
        for v in verts:
            v.co.x *= float(rng.uniform(0.84, 1.18))
            v.co.y *= float(rng.uniform(0.84, 1.18))
            v.co.z *= float(rng.uniform(0.82, 1.16))
        m_tr = Matrix.Translation(Vector(ctr)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(bm_rb, matrix=m_tr, verts=verts)
        # Flatten bottom to Z >= 0.002 so rubble sits flush on floor
        for v in verts:
            if v.co.z < 0.002:
                v.co.z = 0.002
    rubble_obj = new_mesh_obj("PillarDrum_Rubble", bm_rb, mat=mat_fracture, smooth=False, uv_mode="box", uv_scale=1.8)

    obj = join_objects([drum_obj, collar_obj, rubble_obj], "Broken_Pillar_Drum")
    ground_and_center([obj], target_height=1.10)
    return export_glb([obj], PROPS_DIR / "broken_pillar_drum.glb", max_mb=5.0)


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
    """~2.20m wide x 0.90m tall fallen Temple masonry, twisted bronze girders & glowing ember fissures."""
    print("\n[PROP 11/11] Building burning_debris.glb ...")
    reset_scene()

    mat_stone = get_proc_marble_mat("Mat_Debris_ScorchedStone", tone="taupe", scorch=True, seed=161, size=512)
    mat_fracture = get_proc_marble_mat("Mat_Debris_FracturedAsh", tone="fracture", scorch=True, seed=162, size=512)
    mat_girder = get_proc_bronze_mat("Mat_Debris_TwistedGirder", patina="scorched", seed=163, size=512)
    mat_ember = get_proc_ember_mat("Mat_Debris_EmberFissure", seed=164, size=512)

    rng = np.random.default_rng(66066)

    # 1. Sculpted organic ash & rubble mound base (footprint ~2.15m x 1.45m, flush at Z=0!)
    bm_mound = bmesh.new()
    m_rad_rings = 10
    m_segs = 36
    m_rings = []
    for ir in range(1, m_rad_rings + 1):
        frac = ir / float(m_rad_rings)
        ring = []
        for iu in range(m_segs):
            ang = 2.0 * math.pi * iu / float(m_segs)
            # Irregular elliptical debris pile outline
            outline = 1.0 + 0.16 * math.sin(3.0 * ang + 0.5) + 0.09 * math.cos(5.0 * ang - 0.8)
            rx = 1.04 * frac * outline
            ry = 0.72 * frac * outline
            # Dome height tapering cleanly to Z = 0.0 at outer rim (frac = 1.0)
            dome = 0.34 * ((1.0 - frac * frac) ** 1.35)
            bump = (0.045 * math.sin(4.0 * ang + frac * 5.0) + float(rng.uniform(-0.015, 0.015))) * (1.0 - frac)
            z = max(0.0, dome + bump) if ir < m_rad_rings else 0.0
            ring.append(bm_mound.verts.new((rx * math.cos(ang), ry * math.sin(ang), z)))
        m_rings.append(ring)

    ctr_top = bm_mound.verts.new((0.0, 0.0, 0.36))
    ctr_bot = bm_mound.verts.new((0.0, 0.0, 0.0))
    for iu in range(m_segs):
        ni = (iu + 1) % m_segs
        bm_mound.faces.new((ctr_top, m_rings[0][iu], m_rings[0][ni])).material_index = 0
        bm_mound.faces.new((ctr_bot, m_rings[-1][ni], m_rings[-1][iu])).material_index = 0
    for k in range(len(m_rings) - 1):
        r0, r1 = m_rings[k], m_rings[k + 1]
        for iu in range(m_segs):
            ni = (iu + 1) % m_segs
            # Central crater faces get ember fissure material!
            mi = 1 if k <= 3 else 0
            bm_mound.faces.new((r0[iu], r0[ni], r1[ni], r1[iu])).material_index = mi

    mound_obj = new_mesh_obj("Debris_AshMound", bm_mound, mat=mat_fracture, smooth=True, edge_split_deg=55, uv_mode="box", uv_scale=1.1)
    mound_obj.data.materials.append(mat_ember)

    # 2. Large shattered Temple architectural masonry slabs (cornice blocks, fractured arch stones)
    bm_stone = bmesh.new()
    masonry_specs = [
        # (size, center, rot, has_molding)
        ((0.74, 0.44, 0.36), (-0.42, -0.14, 0.30), (0.28, -0.35, 0.32), True),
        ((0.68, 0.38, 0.32), (0.46, 0.12, 0.28), (-0.22, 0.42, -0.48), True),
        ((0.56, 0.42, 0.28), (-0.08, 0.34, 0.36), (0.48, 0.18, 0.85), False),
        ((0.52, 0.34, 0.24), (0.24, -0.34, 0.22), (-0.34, -0.22, -0.25), False),
        ((0.40, 0.30, 0.20), (-0.76, 0.18, 0.12), (0.14, -0.28, 1.15), False),
        ((0.36, 0.28, 0.18), (0.78, -0.16, 0.11), (-0.18, 0.24, 0.62), False),
    ]
    for sz, ctr, rot, has_mold in masonry_specs:
        verts = bm_add_beveled_box(bm_stone, sz, center=(0, 0, 0), bevel=0.024, segments=2, mat_idx=0)
        if has_mold:
            # Architectural Temple stepped cornice lip on one side of shattered masonry block
            mv = bm_add_beveled_box(bm_stone, (sz[0] * 0.96, sz[1] * 0.35, 0.085), center=(0, -sz[1] * 0.42, sz[2] * 0.36), bevel=0.012, segments=2, mat_idx=0)
            verts = list(set(verts) | set(mv))
        # Apply jagged stone spall perturbation on broken end (+X end)
        for v in verts:
            if v.co.x > sz[0] * 0.22:
                v.co.x += float(rng.uniform(-0.055, 0.045))
                v.co.y += float(rng.uniform(-0.03, 0.03))
                v.co.z += float(rng.uniform(-0.04, 0.035))
        m_tr = Matrix.Translation(Vector(ctr)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(bm_stone, matrix=m_tr, verts=verts)
        for v in verts:
            if v.co.z < 0.004:
                v.co.z = 0.004

    # Smaller scattered broken stone chunks around base
    for i in range(11):
        ang = 2.0 * math.pi * i / 11.0 + float(rng.uniform(-0.2, 0.2))
        rad = float(rng.uniform(0.55, 0.96))
        csz = (float(rng.uniform(0.14, 0.26)), float(rng.uniform(0.11, 0.20)), float(rng.uniform(0.08, 0.15)))
        ctr = (rad * math.cos(ang), rad * 0.68 * math.sin(ang), csz[2] * 0.48)
        rot = (float(rng.uniform(-0.3, 0.3)), float(rng.uniform(-0.3, 0.3)), float(rng.uniform(0, 3.14)))
        verts = bm_add_beveled_box(bm_stone, csz, center=(0, 0, 0), bevel=0.018, segments=1, mat_idx=1)
        for v in verts:
            v.co.x *= float(rng.uniform(0.85, 1.18))
            v.co.y *= float(rng.uniform(0.85, 1.18))
        bmesh.ops.transform(bm_stone, matrix=Matrix.Translation(Vector(ctr)) @ Euler(rot, "XYZ").to_matrix().to_4x4(), verts=verts)
        for v in verts:
            if v.co.z < 0.002:
                v.co.z = 0.002

    # Fallen shattered fluted Temple column drum fragment wedged on left flank of debris
    bm_add_lathe(
        bm_stone,
        [(0.17, -0.22), (0.19, -0.18), (0.19, 0.18), (0.15, 0.24)],
        segs=24,
        center=(-0.64, -0.26, 0.20),
        rot=(0.42, 1.15, 0.35),
        mat_idx=0,
        flute_count=10,
        flute_depth=0.012,
    )

    stone_obj = new_mesh_obj("Debris_Masonry", bm_stone, mat=mat_stone, smooth=False, uv_mode="box", uv_scale=1.0)
    stone_obj.data.materials.append(mat_fracture)

    # 3. Two twisted/bent Temple bronze structural I-beam girders jutting dramatically up to Z ~ 0.90m!
    bm_g = bmesh.new()

    def add_twisted_ibeam(start, end, bend_vec, twist_rad, width=0.13, height=0.16, flange=0.024, web=0.020):
        # 12-point I-beam cross-section
        hw, hh = width * 0.5, height * 0.5
        hw_w = web * 0.5
        cs = [
            (-hw, -hh), (hw, -hh), (hw, -hh + flange), (hw_w, -hh + flange),
            (hw_w, hh - flange), (hw, hh - flange), (hw, hh), (-hw, hh),
            (-hw, hh - flange), (-hw_w, hh - flange), (-hw_w, -hh + flange), (-hw, -hh + flange),
        ]
        n_steps = 16
        s_v, e_v, b_v = Vector(start), Vector(end), Vector(bend_vec)
        beam_dir = (e_v - s_v).normalized()
        up_ref = Vector((0, 0, 1)) if abs(beam_dir.z) < 0.85 else Vector((1, 0, 0))
        bx = beam_dir.cross(up_ref).normalized()
        by = bx.cross(beam_dir).normalized()
        rings = []
        for k in range(n_steps + 1):
            t = k / float(n_steps)
            pos = s_v.lerp(e_v, t) + b_v * math.sin(t * math.pi)
            ang = twist_rad * t
            ca, sa = math.cos(ang), math.sin(ang)
            rx = bx * ca + by * sa
            ry = -bx * sa + by * ca
            # Jagged sheared tip at t==1
            ring = []
            for px, py in cs:
                shear = (0.045 * math.sin(px * 25.0 + py * 18.0)) if k == n_steps else 0.0
                ring.append(bm_g.verts.new(pos + rx * px + ry * py + beam_dir * shear))
            rings.append(ring)
        nc = len(cs)
        for k in range(n_steps):
            r0, r1 = rings[k], rings[k + 1]
            for j in range(nc):
                nj = (j + 1) % nc
                bm_g.faces.new((r0[j], r1[j], r1[nj], r0[nj])).material_index = 0
        bm_g.faces.new(list(reversed(rings[0]))).material_index = 0
        bm_g.faces.new(rings[-1]).material_index = 0

    add_twisted_ibeam((-0.62, -0.18, 0.14), (0.38, 0.16, 0.88), (0.05, -0.09, 0.12), twist_rad=0.65)
    add_twisted_ibeam((0.68, -0.12, 0.12), (-0.28, 0.24, 0.72), (-0.04, 0.08, 0.09), twist_rad=-0.52, width=0.11, height=0.14)

    girder_obj = new_mesh_obj("Debris_TwistedGirders", bm_g, mat=mat_girder, smooth=True, edge_split_deg=32, uv_mode="box", uv_scale=1.2)

    # 4. Glowing charred timber & molten ember chunks nestled inside the central crater
    bm_em = bmesh.new()
    for ex, ey, ez, er in ((0.0, 0.0, 0.30, 0.28), (-0.18, -0.08, 0.26, 0.20), (0.20, 0.06, 0.25, 0.21)):
        ret = bmesh.ops.create_icosphere(bm_em, subdivisions=2, radius=er)
        for v in ret["verts"]:
            v.co.x = ex + v.co.x * 1.15 * float(rng.uniform(0.85, 1.15))
            v.co.y = ey + v.co.y * 0.90 * float(rng.uniform(0.85, 1.15))
            v.co.z = max(0.06, ez + v.co.z * 0.42 * float(rng.uniform(0.82, 1.18)))
    ember_obj = new_mesh_obj("Debris_EmberCore", bm_em, mat=mat_ember, smooth=True, edge_split_deg=None, uv_mode="box", uv_scale=2.2)

    obj = join_objects([mound_obj, stone_obj, girder_obj, ember_obj], "Burning_Debris")
    # Ensure width ~2.20m and height ~0.90m (scale by height 0.90m, check width)
    mn, mx, sz = ground_and_center([obj], target_height=0.90)
    print(f"    Burning debris dims: {sz.x:.2f}m W x {sz.y:.2f}m D x {sz.z:.2f}m H")
    return export_glb([obj], PROPS_DIR / "burning_debris.glb", max_mb=5.0)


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
    """6 Voronoi-chipped beveled fractured Jedi Temple marble/sandstone debris chunks for ForceGripAura (<=2 MB).

    Exports 6 separated mesh nodes named Chunk_01 .. Chunk_06. Each chunk's local mesh vertices are
    centered at (0, 0, 0) (~0.14-0.22m size) so ForceGripAura can extract meshes cleanly for tumbling.
    """
    print("\n[PROP 13/14] Building temple_debris_chunks.glb ...")
    reset_scene()

    mat_marble = get_proc_marble_mat("Mat_DebrisChunk_TempleMarble", tone="cream", scorch=False, seed=811, size=512)
    mat_sandstone = get_proc_marble_mat("Mat_DebrisChunk_FracturedStone", tone="fracture", scorch=True, seed=812, size=512)
    mat_taupe = get_proc_marble_mat("Mat_DebrisChunk_TaupeMarble", tone="taupe", scorch=True, seed=813, size=512)

    # 6 distinct architectural chunk archetypes: (name, seed, base_extents, n_cuts, outer_mat_idx, display_xy)
    chunk_defs = [
        ("Chunk_01", 901, (0.19, 0.14, 0.12), 16, 0, (-0.34, -0.18)),  # fractured cream marble cornice corner
        ("Chunk_02", 902, (0.16, 0.16, 0.11), 15, 2, (0.00, -0.18)),   # chipped taupe pillar shard
        ("Chunk_03", 903, (0.21, 0.12, 0.09), 14, 0, (0.34, -0.18)),   # cleaved flat temple slab wedge
        ("Chunk_04", 904, (0.15, 0.13, 0.14), 17, 2, (-0.34, 0.18)),   # chunky fractured masonry block
        ("Chunk_05", 905, (0.18, 0.11, 0.11), 15, 0, (0.00, 0.18)),    # jagged spalled arch rib shard
        ("Chunk_06", 906, (0.14, 0.14, 0.10), 16, 2, (0.34, 0.18)),    # scorched faceted sandstone fragment
    ]

    chunk_objs = []
    for cname, cseed, (sx, sy, sz), n_cuts, outer_mi, (dx, dy) in chunk_defs:
        rng = np.random.default_rng(cseed)
        bm = bmesh.new()
        # Start from a slightly oversized architectural stone block with carved outer surface (outer_mi)
        ret = bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(sx * 1.25, sy * 1.25, sz * 1.25), verts=ret["verts"])
        for f in bm.faces:
            f.material_index = outer_mi

        # Perform Voronoi-style half-space plane fractures (cleaving crisp natural rock facets!)
        for cut_i in range(n_cuts):
            # Random outward fracture normal on unit sphere
            nrm = Vector((float(rng.normal()), float(rng.normal()), float(rng.normal())))
            if nrm.length < 1e-4:
                nrm = Vector((1.0, 0.0, 0.0))
            nrm.normalize()
            # Keep cuts outside inner core radius so volume stays chunky & substantial
            ellip_r = math.sqrt((nrm.x * sx * 0.5) ** 2 + (nrm.y * sy * 0.5) ** 2 + (nrm.z * sz * 0.5) ** 2)
            dist = ellip_r * float(rng.uniform(0.68, 1.06))
            plane_co = nrm * dist
            geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
            res = bmesh.ops.bisect_plane(
                bm,
                geom=geom,
                dist=1e-4,
                plane_co=plane_co,
                plane_no=nrm,
                use_snap_center=False,
                clear_outer=True,
                clear_inner=False,
            )
            # Fill freshly cleaved fracture plane cleanly and assign rough fractured stone material (1)
            cut_edges = [g for g in res.get("geom_cut", []) if isinstance(g, bmesh.types.BMEdge) and g.is_valid]
            if cut_edges:
                fill = bmesh.ops.contextual_create(bm, geom=cut_edges)
                for nf in fill.get("faces", []):
                    if nf.is_valid:
                        nf.material_index = 1

        # Clean degenerate micro-edges before beveling so chamfer ridges stay crisp & manifold
        bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=0.0025)
        bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

        # Bevel fracture ridges subtly so every stone chip catches specular rim light (NO razor-sharp low-poly boxes!)
        sharp_edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(24.0)]
        if sharp_edges:
            bmesh.ops.bevel(
                bm,
                geom=sharp_edges,
                offset=0.0045,
                offset_type="OFFSET",
                segments=2,
                profile=0.5,
                affect="EDGES",
                clamp_overlap=True,
            )

        # Triangulate n-gons cleanly & center local mesh vertices exactly on centroid (0, 0, 0)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        if bm.verts:
            ctr = sum((v.co for v in bm.verts), Vector((0.0, 0.0, 0.0))) / float(len(bm.verts))
            for v in bm.verts:
                v.co -= ctr

        min_local_z = min((v.co.z for v in bm.verts), default=0.0)
        obj = new_mesh_obj(cname, bm, mat=mat_marble, smooth=True, edge_split_deg=38, uv_mode="box", uv_scale=4.2)
        obj.data.materials.append(mat_sandstone)
        obj.data.materials.append(mat_taupe)
        # Position object in a clean non-overlapping display row while keeping mesh vertices centered at (0,0,0)!
        obj.location = Vector((dx, dy, -min_local_z))
        chunk_objs.append(obj)

    print(f"    Debris chunks built: {[o.name for o in chunk_objs]} (each mesh locally centered at 0,0,0)")
    return export_glb(chunk_objs, PROPS_DIR / "temple_debris_chunks.glb", max_mb=2.0)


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
# STUDIO CONTACT SHEET RENDERER (Re-imports final exported .glb files!)
# ---------------------------------------------------------------------------
def _setup_studio_scene(res_x=800, res_y=600, bg_color=(0.055, 0.065, 0.085)):
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    scene.view_settings.exposure = 0.25

    # Studio gradient world lighting (essential for metallic PBR weapons/hilts/bronze!)
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    w_bg = wnt.nodes.new("ShaderNodeBackground")
    w_bg.inputs["Strength"].default_value = 1.15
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


def _add_studio_lights(center: Vector, radius: float):
    # 3-point + top softbox studio rig scaled to asset radius
    specs = [
        ("KeyLight", (2.2, -2.5, 2.4), (1.0, 0.93, 0.84), 85.0 * (radius ** 2 + 0.08), 1.8 * radius),
        ("FillLight", (-2.6, -1.8, 1.2), (0.72, 0.84, 1.0), 38.0 * (radius ** 2 + 0.08), 2.4 * radius),
        ("RimLight", (-1.0, 2.6, 2.0), (0.65, 0.85, 1.0), 65.0 * (radius ** 2 + 0.08), 1.5 * radius),
        ("TopSoft", (0.2, -0.4, 3.0), (1.0, 0.98, 0.95), 32.0 * (radius ** 2 + 0.08), 2.8 * radius),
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


def render_glb_tile(glb_path: Path, out_png: Path, cam_dir, res=(800, 600), show_ground=False, tilt_deg=0.0, fov_margin=1.32):
    scene = _setup_studio_scene(res[0], res[1])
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

    _add_studio_lights(ctr, radius)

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
    return sz, ref_h, tri_count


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


def render_contact_sheets(weapon_stats, prop_stats):
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_title = _load_font(22)
    font_sub = _load_font(15)
    font_hdr = _load_font(28)

    # 1. WEAPONS & HILTS 2x3 CONTACT SHEET
    print("\n[RENDER] Rendering _renders/wpn_weapons_hilts.png (2x3) ...")
    w_tiles = [
        ("DC-15S Blaster Rifle", WEAPONS_DIR / "dc15s_blaster.glb", (1.65, -0.55, 0.35), 1.05),
        ("DC-17 Sidearm", WEAPONS_DIR / "dc17_sidearm.glb", (1.65, -0.55, 0.32), 1.15),
        ("Hilt: Guardian", WEAPONS_DIR / "hilt_guardian.glb", (1.2, -1.1, 0.48), 1.08),
        ("Hilt: Sentinel", WEAPONS_DIR / "hilt_sentinel.glb", (1.2, -1.1, 0.45), 1.08),
        ("Hilt: Consular", WEAPONS_DIR / "hilt_consular.glb", (1.2, -1.1, 0.45), 1.08),
        ("Hilt: Master", WEAPONS_DIR / "hilt_master.glb", (1.2, -1.1, 0.45), 1.08),
    ]
    tw, th = 800, 580
    hdr_h = 56
    sheet_w = Image.new("RGB", (tw * 3, th * 2 + hdr_h), (18, 22, 30))
    dw = ImageDraw.Draw(sheet_w)
    dw.rectangle([0, 0, tw * 3, hdr_h], fill=(12, 16, 24))
    dw.text((22, 13), "ORDER 66: FALL OF THE TEMPLE  |  WEAPONS & LIGHTSABER HILTS (Exported GLB Verification)", fill=(235, 220, 175), font=font_hdr)

    for idx, (label, glb_p, cdir, margin) in enumerate(w_tiles):
        tmp_png = TEMP_DIR / f"tile_w_{idx}.png"
        sz, _, measured_tris = render_glb_tile(glb_p, tmp_png, cdir, res=(tw, th), show_ground=False, fov_margin=margin)
        im = Image.open(tmp_png).convert("RGB")
        x = (idx % 3) * tw
        y = hdr_h + (idx // 3) * th
        sheet_w.paste(im, (x, y))
        # Info overlay bar at bottom of tile
        st = weapon_stats.get(glb_p.stem, {})
        size_mb = st.get("size_mb", os.path.getsize(glb_p) / (1024 * 1024))
        tris = st.get("tris", 0) or measured_tris
        length = st.get("length_m", max(sz.x, sz.y, sz.z))
        dw.rectangle([x, y + th - 56, x + tw, y + th], fill=(10, 13, 20))
        dw.rectangle([x, y, x + tw - 1, y + th - 1], outline=(55, 65, 85), width=2)
        dw.text((x + 14, y + th - 50), label, fill=(245, 232, 190), font=font_title)
        dw.text((x + 14, y + th - 24), f"{glb_p.name}  |  L={length:.2f}m  |  {tris:,} tris  |  {size_mb:.2f} MB", fill=(165, 195, 225), font=font_sub)

    out_w = RENDERS_DIR / "wpn_weapons_hilts.png"
    sheet_w.save(out_w, optimize=True)
    print(f"  [SAVED] {out_w}")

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
        sz, ref_h, measured_tris = render_glb_tile(glb_p, tmp_png, cdir, res=(pw, ph), show_ground=True, fov_margin=margin)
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
    dp.text((x0 + 16, y0 + 12), "ASSET QUALITY & SIZE AUDIT (v1.4.0)", fill=(245, 215, 145), font=font_title)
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
        choices=["all", "weapons", "props", "render", "dc15s", "new_props", "dc15s_new_props"],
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

    if args.only in ("dc15s", "dc15s_new_props"):
        print("==========================================================")
        print("  ORDER 66 DELEGATE B: REBUILDING DC-15S BLASTER")
        print("==========================================================")
        weapon_stats["dc15s_blaster"] = build_dc15s()

    if args.only in ("all", "weapons"):
        print("==========================================================")
        print("  ORDER 66 DELEGATE B: BUILDING 6 WEAPONS & HILTS")
        print("==========================================================")
        weapon_stats = {
            "dc15s_blaster": build_dc15s(),
            "dc17_sidearm": build_dc17(),
            "hilt_guardian": build_hilt_guardian(),
            "hilt_sentinel": build_hilt_sentinel(),
            "hilt_consular": build_hilt_consular(),
            "hilt_master": build_hilt_master(),
        }
        manifest_doc = {
            "schema_version": 1,
            "coordinate_convention": {
                "blasters_blender": "grip origin (0,0,0), muzzle +Y, up +Z",
                "blasters_godot_gltf": "grip origin (0,0,0), muzzle -Z, up +Y",
                "hilts_blender": "grip center origin (0,0,0), blade emitter +Z",
                "hilts_godot_gltf": "grip center origin (0,0,0), blade emitter +Y",
                "blender_to_godot_formula": "(x, y, z)_blender -> (x, z, -y)_godot",
            },
            "weapons": weapon_stats,
        }
        with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
            json.dump(manifest_doc, f, indent=2)
        print(f"\n[MANIFEST] Wrote {MANIFEST_PATH}")

    if args.only in ("all", "props", "new_props", "dc15s_new_props"):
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
        ]
        if args.only in ("new_props", "dc15s_new_props"):
            prop_builders = all_prop_builders[-3:]
        else:
            prop_builders = all_prop_builders
        for key, fn in prop_builders:
            size_mb, tris, nodes = fn()
            prop_stats[key] = {"size_mb": round(size_mb, 3), "tris": tris, "nodes": nodes}

    if args.only in ("all", "render", "dc15s_new_props"):
        print("\n==========================================================")
        print("  ORDER 66 DELEGATE B: RENDERING VERIFICATION SHEETS")
        print("==========================================================")
        render_contact_sheets(weapon_stats, prop_stats)

    # Clean up temporary working texture directory
    try:
        import shutil
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    except Exception:
        pass

    print("\n[SUCCESS] Delegate B weapon & prop pipeline completed cleanly.")


if __name__ == "__main__":
    main()
