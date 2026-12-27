"""Headless Blender 5.3.1 Modular Lightsaber Forge Asset Pipeline for Order 66: Fall of the Temple.

Builds a Star Wars Jedi: Fallen Order grade modular lightsaber library (34 sculpted components,
10 emitters x 8 switches x 8 sleeves x 8 pommels = 5,120 seamless combinations) plus 4 shared
512px tileable PBR normal/roughness detail texture pairs and a 2400x1600 EEVEE macro studio
audit sheet (_renders/saber_parts_sheet.png).

Coaxial Joinery Contract (Blender +Z emitter-up -> Godot +Y emitter-up via glTF 2.0):
  - Centerline:  X = 0, Y = 0; right-hand grip center Z = -0.025 m
  - Pommels:     Z in [-0.145, -0.095], top collar flush at Z = -0.095 (R = 0.0175 m)
                 + chamfered inner male tenon to Z = -0.091 (R = 0.0145 m)
  - Sleeves:     Z in [-0.095, +0.025], beveled collars at Z = -0.095 & +0.025 (R = 0.0175 m)
  - Switches:    Z in [+0.025, +0.085], beveled collars at Z = +0.025 & +0.085 (R = 0.0175 m)
  - Emitters:    bottom flange flush at Z = +0.085 (R = 0.0175 m) + male tenon to Z = +0.081
                 (R = 0.0145 m); extends to Z = +0.165 .. +0.198 m.
                 Every emitter exports a `BladeOrigin` Empty at (0, 0, z_aperture).
                 `emitter_kylo_crossguard.glb` also exports `QuillonLeft` & `QuillonRight`.

Canonical Semantic Material Slots (for runtime Fallen Order customization in Godot):
  - Saber_Primary
  - Saber_Secondary
  - Saber_Grip
  - Saber_Accent
  - Saber_Emissive
  - Saber_Wire  (Kylo Ren red braided conduit)
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import sys
import tempfile
from pathlib import Path

try:
    import bmesh
    import bpy
    from mathutils import Euler, Matrix, Quaternion, Vector
except ImportError:
    bmesh = None
    bpy = None
    Euler = Matrix = Quaternion = Vector = None

import numpy as np
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------
ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
PARTS_DIR = ROOT / "assets" / "weapons" / "saber_parts"
RENDERS_DIR = ROOT / "_renders"
TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_modular_sabers_"))

MAX_PART_MB = 1.2
MATING_R = 0.0175
TENON_R = 0.0145
SOCKET_R = 0.01465
TENON_LEN = 0.004

Z_POMMEL_MIN = -0.145
Z_POMMEL_TOP = -0.095
Z_SLEEVE_BOT = -0.095
Z_SLEEVE_TOP = 0.025
Z_SWITCH_BOT = 0.025
Z_SWITCH_TOP = 0.085
Z_EMITTER_BOT = 0.085

# Material slot indices inside BMesh builders
M_PRI = 0  # Saber_Primary
M_SEC = 1  # Saber_Secondary
M_GRP = 2  # Saber_Grip
M_ACC = 3  # Saber_Accent
M_EMI = 4  # Saber_Emissive
M_WIR = 5  # Saber_Wire

CANONICAL_MAT_NAMES = {
    M_PRI: "Saber_Primary",
    M_SEC: "Saber_Secondary",
    M_GRP: "Saber_Grip",
    M_ACC: "Saber_Accent",
    M_EMI: "Saber_Emissive",
    M_WIR: "Saber_Wire",
}

TEX_PATHS = {}


# ---------------------------------------------------------------------------
# Vectorized Procedural 512px PBR Detail Texture Synthesis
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


def _tileable_aniso_noise(size: int, grid_y: int, grid_x: int, rng: np.random.Generator) -> np.ndarray:
    g = rng.random((grid_y, grid_x), dtype=np.float32)
    cy = np.linspace(0, grid_y, size, endpoint=False, dtype=np.float32)
    cx = np.linspace(0, grid_x, size, endpoint=False, dtype=np.float32)
    y0 = np.floor(cy).astype(np.int32) % grid_y
    y1 = (y0 + 1) % grid_y
    x0 = np.floor(cx).astype(np.int32) % grid_x
    x1 = (x0 + 1) % grid_x
    fy = cy - np.floor(cy)
    fx = cx - np.floor(cx)
    vy = fy * fy * (3.0 - 2.0 * fy)
    vx = fx * fx * (3.0 - 2.0 * fx)
    c00 = g[np.ix_(y0, x0)]
    c10 = g[np.ix_(y0, x1)]
    c01 = g[np.ix_(y1, x0)]
    c11 = g[np.ix_(y1, x1)]
    top = c00 * (1.0 - vx[None, :]) + c10 * vx[None, :]
    bot = c01 * (1.0 - vx[None, :]) + c11 * vx[None, :]
    return top * (1.0 - vy[:, None]) + bot * vy[:, None]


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


def _voronoi_pebble(size: int, cells: int = 24, seed: int = 77) -> np.ndarray:
    rng = np.random.default_rng(seed)
    pts_x = np.arange(cells, dtype=np.float32)[None, :] + rng.uniform(0.16, 0.84, (cells, cells)).astype(np.float32)
    pts_y = np.arange(cells, dtype=np.float32)[:, None] + rng.uniform(0.16, 0.84, (cells, cells)).astype(np.float32)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    gx = xx * cells
    gy = yy * cells
    ix = np.floor(gx).astype(np.int32) % cells
    iy = np.floor(gy).astype(np.int32) % cells
    d1 = np.full((size, size), 1e9, dtype=np.float32)
    d2 = np.full((size, size), 1e9, dtype=np.float32)
    for dy in (-1, 0, 1):
        ny = (iy + dy) % cells
        for dx in (-1, 0, 1):
            nx = (ix + dx) % cells
            ddx = gx - pts_x[ny, nx]
            ddx -= np.round(ddx / cells) * cells
            ddy = gy - pts_y[ny, nx]
            ddy -= np.round(ddy / cells) * cells
            dist = np.sqrt(ddx * ddx + ddy * ddy)
            closer = dist < d1
            d2 = np.where(closer, d1, np.minimum(d2, dist))
            d1 = np.where(closer, dist, d1)
    edge = np.clip((d2 - d1) * 2.8, 0.0, 1.0)
    return np.power(edge, 0.65)


def _height_to_normal(height: np.ndarray, strength: float = 2.0) -> np.ndarray:
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * strength
    nx = -dx
    ny = dy  # OpenGL +Y up
    nz = np.ones_like(height)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    out = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=-1)
    return np.clip(out * 255.0, 0, 255).astype(np.uint8)


def _save_png(arr: np.ndarray, path: Path, mode: str, quant_step: int = 4):
    if quant_step > 1:
        arr = ((arr.astype(np.uint16) + quant_step // 2) // quant_step * quant_step).clip(0, 255).astype(np.uint8)
    Image.fromarray(arr, mode=mode).save(path, format="PNG", optimize=True, compress_level=9)


def generate_shared_pbr_textures(size: int = 1024):
    """Generate and save 4 tileable 1024px CNC macro normal/roughness detail sets into assets/weapons/saber_parts/."""
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)

    # 1. Brushed Machined Metal (razor-sharp 1024px CNC lathe-turned micro-brushing + micro-chamfer tooling grain)
    rng_m = np.random.default_rng(101)
    streak1 = _tileable_aniso_noise(size, min(size, 512), 16, rng_m)
    streak2 = _tileable_aniso_noise(size, size, 32, rng_m)
    # Fine concentric CNC lathe micro-turnings along the circumferential axis
    lathe_micro = 0.5 + 0.5 * np.sin(yy * (size * 0.45) * math.pi * 2.0 + streak1 * 1.4)
    wear = _fbm(size, (4, 8, 16, 32, 64), seed=107)
    fine_m = _fbm(size, (64, 128, 256), seed=113)
    h_metal = 0.38 * streak1 + 0.30 * streak2 + 0.14 * lathe_micro + 0.11 * wear + 0.07 * fine_m
    r_metal = np.clip(0.155 + 0.115 * streak1 + 0.085 * wear + 0.045 * (1.0 - streak2) + 0.020 * lathe_micro, 0.12, 0.38)
    n_metal = _height_to_normal(h_metal, strength=0.82)
    p_mn = PARTS_DIR / "tex_metal_brushed_normal.png"
    p_mr = PARTS_DIR / "tex_metal_brushed_roughness.png"
    _save_png(n_metal, p_mn, "RGB", quant_step=1)
    _save_png(np.clip(r_metal * 255.0, 0, 255).astype(np.uint8), p_mr, "L", quant_step=2)

    # 2. Woven Jakku Linen Cloth (1024px interlocking warp & weft basketweave + fine spun yarn fibers)
    threads = 64.0
    u_ph = xx * threads * math.pi * 2.0
    v_ph = yy * threads * math.pi * 2.0
    warp_wave = 0.5 + 0.5 * np.sin(u_ph)
    weft_wave = 0.5 + 0.5 * np.sin(v_ph)
    # Fine multi-ply yarn twist fibers inside each woven thread
    yarn_u = 0.5 + 0.5 * np.sin((xx * threads * 4.0 + yy * threads * 1.5) * math.pi * 2.0)
    yarn_v = 0.5 + 0.5 * np.sin((yy * threads * 4.0 - xx * threads * 1.5) * math.pi * 2.0)
    checker = ((np.floor(xx * threads).astype(np.int32) + np.floor(yy * threads).astype(np.int32)) % 2).astype(np.float32)
    weave = checker * (0.58 * warp_wave + 0.30 * (1.0 - weft_wave) + 0.12 * yarn_u) + (1.0 - checker) * (0.58 * weft_wave + 0.30 * (1.0 - warp_wave) + 0.12 * yarn_v)
    slub = _fbm(size, (8, 16, 32, 64, 128), seed=209)
    wrinkle = 0.5 + 0.5 * np.sin((yy * 12.0 + slub * 2.6) * math.pi)
    h_cloth = 0.62 * weave + 0.24 * slub + 0.14 * wrinkle
    r_cloth = np.clip(0.74 + 0.18 * (1.0 - weave) + 0.08 * slub, 0.68, 0.96)
    n_cloth = _height_to_normal(h_cloth, strength=3.8)
    p_cn = PARTS_DIR / "tex_cloth_woven_normal.png"
    p_cr = PARTS_DIR / "tex_cloth_woven_roughness.png"
    _save_png(n_cloth, p_cn, "RGB", quant_step=2)
    _save_png(np.clip(r_cloth * 255.0, 0, 255).astype(np.uint8), p_cr, "L", quant_step=2)

    # 3. Stitched Bantha Saddle Leather (1024px multi-scale Voronoi pebble hide + micro-pores + saddle-stitch tracks)
    pebble = _voronoi_pebble(size, cells=40, seed=307)
    micro_pore = _voronoi_pebble(size, cells=96, seed=319)
    crease = _fbm(size, (4, 8, 16, 32, 64), seed=311)
    # Recessed stitch channel near V=0.14 and V=0.86 with crisp periodic waxed-thread stitches along U
    ch_dist = np.minimum(np.abs(yy - 0.14), np.abs(yy - 0.86))
    stitch_groove = np.clip(1.0 - ch_dist / 0.020, 0.0, 1.0)
    dash = np.power(np.clip(np.sin(xx * 28.0 * math.pi), 0.0, 1.0), 0.55)
    stitch_thread = np.clip(1.0 - ch_dist / 0.010, 0.0, 1.0) * dash
    h_leather = 0.46 * pebble + 0.14 * micro_pore + 0.22 * crease - 0.36 * stitch_groove + 0.44 * stitch_thread
    r_leather = np.clip(0.41 + 0.22 * (1.0 - pebble) + 0.05 * (1.0 - micro_pore) + 0.14 * stitch_groove - 0.10 * stitch_thread + 0.08 * crease, 0.34, 0.82)
    n_leather = _height_to_normal(h_leather, strength=3.6)
    p_ln = PARTS_DIR / "tex_leather_stitched_normal.png"
    p_lr = PARTS_DIR / "tex_leather_stitched_roughness.png"
    _save_png(n_leather, p_ln, "RGB", quant_step=2)
    _save_png(np.clip(r_leather * 255.0, 0, 255).astype(np.uint8), p_lr, "L", quant_step=2)

    # 4. Carved Brylark Hardwood Grain (1024px flowing cathedral wood rings + crisp vascular micro-pores)
    w_n1 = _fbm(size, (4, 8, 16, 32, 64), seed=401)
    w_fine = _tileable_aniso_noise(size, 24, 256, np.random.default_rng(409))
    w_ultra = _tileable_aniso_noise(size, 48, 512, np.random.default_rng(419))
    ring_wave = 0.5 + 0.5 * np.sin((xx * 22.0 + w_n1 * 5.2 + np.sin(yy * math.pi * 2.0) * 0.65) * math.pi)
    pores = 0.65 * np.power(w_fine, 2.2) + 0.35 * np.power(w_ultra, 2.6)
    h_wood = 0.54 * ring_wave + 0.30 * (1.0 - pores) + 0.16 * w_n1
    r_wood = np.clip(0.31 + 0.18 * (1.0 - ring_wave) + 0.15 * pores, 0.25, 0.66)
    n_wood = _height_to_normal(h_wood, strength=3.0)
    p_wn = PARTS_DIR / "tex_wood_brylark_normal.png"
    p_wr = PARTS_DIR / "tex_wood_brylark_roughness.png"
    _save_png(n_wood, p_wn, "RGB", quant_step=2)
    _save_png(np.clip(r_wood * 255.0, 0, 255).astype(np.uint8), p_wr, "L", quant_step=2)

    TEX_PATHS.update({
        "metal_n": p_mn, "metal_r": p_mr,
        "cloth_n": p_cn, "cloth_r": p_cr,
        "leather_n": p_ln, "leather_r": p_lr,
        "wood_n": p_wn, "wood_r": p_wr,
    })
    print(f"[TEX] Generated 8 shared {size}px PBR detail textures in assets/weapons/saber_parts/:")
    for k, p in sorted(TEX_PATHS.items()):
        print(f"  - {p.name}: {os.path.getsize(p) / 1024.0:.1f} KB")


# ---------------------------------------------------------------------------
# Scene, Material & UV Utilities
# ---------------------------------------------------------------------------
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def _load_img(path: Path, colorspace: str = "Non-Color"):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def make_pbr_mat(
    name: str,
    base_color=(0.76, 0.78, 0.81, 1.0),
    metallic=0.95,
    roughness=0.25,
    normal_path: Path = None,
    roughness_path: Path = None,
    normal_strength=0.65,
    emission_color=(0.0, 0.0, 0.0, 1.0),
    emission_strength=0.0,
    coat_weight=0.0,
    uv_scale=(2.0, 2.0),
):
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (650, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (280, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat_weight

    mapping = None
    if (normal_path and normal_path.exists()) or (roughness_path and roughness_path.exists()):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        tc.location = (-860, -120)
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (-660, -120)
        mapping.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
        nt.links.new(tc.outputs["UV"], mapping.inputs["Vector"])

    if roughness_path and roughness_path.exists():
        n_r = nt.nodes.new("ShaderNodeTexImage")
        n_r.location = (-360, -80)
        n_r.image = _load_img(roughness_path, "Non-Color")
        nt.links.new(mapping.outputs["Vector"], n_r.inputs["Vector"])
        # Modulate roughness cleanly around requested target roughness via Multiply/Add clamp
        # Keep direct texture link for glTF PBR roughnessFactor * texture.g cleanly!
        # Setting bsdf Roughness isn't needed when linked, so we use MapRange -> Roughness?
        # IMPORTANT: glTF exporter exports direct TexImage -> Roughness cleanly!
        # Let's link TexImage directly to Roughness so glTF packs it natively as metallicRoughnessTexture!
        nt.links.new(n_r.outputs["Color"], bsdf.inputs["Roughness"])

    if normal_path and normal_path.exists():
        n_n = nt.nodes.new("ShaderNodeTexImage")
        n_n.location = (-360, -340)
        n_n.image = _load_img(normal_path, "Non-Color")
        nt.links.new(mapping.outputs["Vector"], n_n.inputs["Vector"])
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-40, -340)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(n_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    return mat


def create_saber_materials(theme="chrome"):
    """Build the canonical semantic materials tailored to each iconic part's authentic default look.

    All slot names are strictly canonical:
      Saber_Primary, Saber_Secondary, Saber_Grip, Saber_Accent, Saber_Emissive, Saber_Wire
    """
    mn = TEX_PATHS.get("metal_n")
    mr = TEX_PATHS.get("metal_r")

    # Theme presets so unmodified exported GLBs look film-accurate right out of the box
    # while still exposing canonical slots for live Fallen Order material swaps in Godot.
    themes = {
        "chrome": {
            "pri": ((0.84, 0.86, 0.90, 1.0), 0.98, 0.18, 0.22),
            "sec": ((0.85, 0.65, 0.30, 1.0), 0.96, 0.20, 0.24),
            "grp": ((0.018, 0.020, 0.024, 1.0), 0.0, 0.82, None, None, 0.0),
            "acc": ((0.026, 0.029, 0.036, 1.0), 0.52, 0.52, 0.26),
            "emi": ((0.92, 0.05, 0.05, 1.0), (1.0, 0.08, 0.06, 1.0), 3.6),
        },
        "copper_hero": {  # Obi-Wan / Luke thin-neck (bright CNC chrome + rich lathe-turned copper)
            "pri": ((0.82, 0.84, 0.88, 1.0), 0.97, 0.19, 0.24),
            "sec": ((0.84, 0.44, 0.19, 1.0), 0.96, 0.21, 0.26),
            "grp": ((0.018, 0.019, 0.023, 1.0), 0.0, 0.82, None, None, 0.0),
            "acc": ((0.024, 0.026, 0.032, 1.0), 0.48, 0.54, 0.25),
            "emi": ((0.14, 0.96, 0.26, 1.0), (0.18, 1.0, 0.30, 1.0), 5.0),
        },
        "mace_electrum": {  # Mace Windu mirror-polished chrome + royal electrum gold + deep black comfort bars
            "pri": ((0.87, 0.89, 0.92, 1.0), 0.98, 0.15, 0.18),
            "sec": ((0.93, 0.72, 0.24, 1.0), 0.97, 0.17, 0.20),
            "grp": ((0.016, 0.017, 0.021, 1.0), 0.0, 0.80, None, None, 0.0),
            "acc": ((0.022, 0.024, 0.030, 1.0), 0.48, 0.52, 0.22),
            "emi": ((0.70, 0.30, 1.0, 1.0), (0.76, 0.36, 1.0, 1.0), 4.2),
        },
        "rey_scavenger": {  # Dark weathered gunmetal-titanium + tarnished brass + woven Jakku flax linen
            "pri": ((0.15, 0.16, 0.185, 1.0), 0.91, 0.36, 0.42),
            "sec": ((0.56, 0.44, 0.26, 1.0), 0.90, 0.32, 0.36),
            "grp": ((0.46, 0.39, 0.29, 1.0), 0.0, 0.90, TEX_PATHS.get("cloth_n"), TEX_PATHS.get("cloth_r"), 1.35),
            "acc": ((0.024, 0.026, 0.032, 1.0), 0.50, 0.56, 0.30),
            "emi": ((1.0, 0.74, 0.16, 1.0), (1.0, 0.78, 0.18, 1.0), 4.8),
        },
        "kylo_forged": {  # Blackened forged raw iron + brushed steel hardware + molten crimson vent slit
            "pri": ((0.10, 0.105, 0.12, 1.0), 0.92, 0.38, 0.46),
            "sec": ((0.40, 0.42, 0.46, 1.0), 0.93, 0.30, 0.34),
            "grp": ((0.020, 0.022, 0.026, 1.0), 0.05, 0.82, None, None, 0.0),
            "acc": ((0.018, 0.020, 0.025, 1.0), 0.46, 0.58, 0.32),
            "emi": ((1.0, 0.09, 0.03, 1.0), (1.0, 0.12, 0.03, 1.0), 7.5),
        },
        "kanan_rebel": {  # Brushed satin durasteel + warm bronze-copper guard rim + crisp cyan status pin
            "pri": ((0.74, 0.77, 0.81, 1.0), 0.96, 0.23, 0.28),
            "sec": ((0.76, 0.49, 0.24, 1.0), 0.95, 0.24, 0.28),
            "grp": ((0.022, 0.025, 0.030, 1.0), 0.0, 0.80, None, None, 0.0),
            "acc": ((0.028, 0.031, 0.038, 1.0), 0.50, 0.52, 0.25),
            "emi": ((0.14, 0.86, 1.0, 1.0), (0.16, 0.90, 1.0, 1.0), 5.2),
        },
        "ahsoka_fulcrum": {  # Sleek polished silver-white beskar alloy + warm champagne trim
            "pri": ((0.88, 0.90, 0.93, 1.0), 0.98, 0.15, 0.18),
            "sec": ((0.68, 0.65, 0.58, 1.0), 0.95, 0.22, 0.24),
            "grp": ((0.025, 0.028, 0.032, 1.0), 0.0, 0.78, None, None, 0.0),
            "acc": ((0.030, 0.033, 0.040, 1.0), 0.52, 0.46, 0.24),
            "emi": ((0.88, 0.96, 1.0, 1.0), (0.90, 0.96, 1.0, 1.0), 4.5),
        },
        "temple_gold": {  # Temple Guard / High Republic: brushed white-gold ivory alloy + burnished gold
            "pri": ((0.86, 0.84, 0.78, 1.0), 0.95, 0.20, 0.22),
            "sec": ((0.92, 0.71, 0.26, 1.0), 0.97, 0.18, 0.22),
            "grp": ((0.22, 0.11, 0.06, 1.0), 0.0, 0.62, TEX_PATHS.get("leather_n"), TEX_PATHS.get("leather_r"), 1.05),
            "acc": ((0.032, 0.030, 0.028, 1.0), 0.48, 0.50, 0.24),
            "emi": ((1.0, 0.82, 0.22, 1.0), (1.0, 0.86, 0.26, 1.0), 5.6),
        },
        "leather_bantha": {
            "pri": ((0.78, 0.80, 0.83, 1.0), 0.96, 0.22, 0.25),
            "sec": ((0.80, 0.58, 0.26, 1.0), 0.95, 0.23, 0.25),
            "grp": ((0.26, 0.125, 0.062, 1.0), 0.0, 0.58, TEX_PATHS.get("leather_n"), TEX_PATHS.get("leather_r"), 1.25),
            "acc": ((0.028, 0.030, 0.036, 1.0), 0.50, 0.52, 0.24),
            "emi": ((0.22, 0.86, 1.0, 1.0), (0.24, 0.88, 1.0, 1.0), 4.0),
        },
        "wood_brylark": {
            "pri": ((0.78, 0.77, 0.74, 1.0), 0.95, 0.22, 0.24),
            "sec": ((0.84, 0.62, 0.26, 1.0), 0.96, 0.21, 0.24),
            "grp": ((0.27, 0.135, 0.058, 1.0), 0.0, 0.46, TEX_PATHS.get("wood_n"), TEX_PATHS.get("wood_r"), 1.15),
            "acc": ((0.028, 0.028, 0.030, 1.0), 0.48, 0.52, 0.24),
            "emi": ((0.98, 0.78, 0.24, 1.0), (1.0, 0.84, 0.28, 1.0), 4.4),
        },
    }
    t = themes[theme]
    pri_col, pri_m, pri_r, pri_ns = t["pri"]
    sec_col, sec_m, sec_r, sec_ns = t["sec"]
    grp_col, grp_m, grp_r, grp_n, grp_rp, grp_ns = t["grp"]
    acc_col, acc_m, acc_r, acc_ns = t["acc"]
    emi_col, emi_ec, emi_st = t["emi"]

    mats = {
        M_PRI: make_pbr_mat("Saber_Primary", pri_col, pri_m, pri_r, mn, mr, pri_ns, uv_scale=(2.0, 2.0)),
        M_SEC: make_pbr_mat("Saber_Secondary", sec_col, sec_m, sec_r, mn, mr, sec_ns, uv_scale=(2.0, 2.0)),
        M_GRP: make_pbr_mat(
            "Saber_Grip",
            grp_col,
            grp_m,
            grp_r,
            grp_n if grp_n else None,
            grp_rp if grp_rp else None,
            grp_ns if grp_n else 0.0,
            coat_weight=0.14 if theme == "wood_brylark" else 0.0,
            uv_scale=(4.5, 4.5) if theme == "rey_scavenger" else ((3.2, 3.2) if grp_n else (2.0, 2.0)),
        ),
        M_ACC: make_pbr_mat("Saber_Accent", acc_col, acc_m, acc_r, mn, None, acc_ns, uv_scale=(2.0, 2.0)),
        M_EMI: make_pbr_mat(
            "Saber_Emissive",
            emi_col,
            metallic=0.05,
            roughness=0.14,
            emission_color=emi_ec,
            emission_strength=emi_st,
            coat_weight=0.5,
        ),
        M_WIR: make_pbr_mat(
            "Saber_Wire",
            base_color=(0.64, 0.09, 0.06, 1.0),
            metallic=0.58,
            roughness=0.34,
            normal_path=TEX_PATHS.get("cloth_n"),
            normal_strength=1.1,
            emission_color=(0.75, 0.10, 0.04, 1.0),
            emission_strength=0.45,
            uv_scale=(4.0, 4.0),
        ),
    }
    return mats


def assign_cylindrical_uvs(bm, z_scale=12.0, u_repeats=2.0):
    """Assign clean, distortion-free cylindrical UVs around the Z hilt axis (preserving pre-authored UVs if marked)."""
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        # If face already has non-zero authored UVs (e.g., helical wrap strip), keep them!
        if any(loop[uv_layer].uv.length_squared > 1e-8 for loop in f.loops):
            continue
        if abs(f.normal.z) > 0.78:
            for loop in f.loops:
                co = loop.vert.co
                loop[uv_layer].uv = (co.x * z_scale + 0.5, co.y * z_scale + 0.5)
        else:
            angs = [math.atan2(l.vert.co.y, l.vert.co.x) for l in f.loops]
            has_pos = any(a > 2.0 for a in angs)
            has_neg = any(a < -2.0 for a in angs)
            for loop, a in zip(f.loops, angs):
                if has_pos and has_neg and a < 0:
                    a += 2.0 * math.pi
                u = (a / (2.0 * math.pi) + 0.5) * u_repeats
                v = loop.vert.co.z * z_scale
                loop[uv_layer].uv = (u, v)


def finalize_mesh(name: str, bm, mats_dict: dict, edge_split_deg: float = 34.0):
    """Recalc normals, compact material slots to ONLY used canonical slots, assign UVs & shading."""
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    assign_cylindrical_uvs(bm)

    # Compact material indices so only actually-used canonical materials exist on this GLB
    used_old_idxs = sorted({f.material_index for f in bm.faces})
    remap = {old: new for new, old in enumerate(used_old_idxs)}
    for f in bm.faces:
        f.material_index = remap[f.material_index]

    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()

    for old_idx in used_old_idxs:
        me.materials.append(mats_dict[old_idx])

    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))

    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if edge_split_deg is not None:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_sharp = True
    return obj


def add_empty(name: str, location, rotation_euler=(0.0, 0.0, 0.0)):
    emp = bpy.data.objects.new(name, None)
    emp.empty_display_type = "PLAIN_AXES"
    emp.empty_display_size = 0.025
    emp.location = Vector(location)
    emp.rotation_mode = "XYZ"
    emp.rotation_euler = Euler(rotation_euler, "XYZ")
    bpy.context.scene.collection.objects.link(emp)
    return emp


# ---------------------------------------------------------------------------
# High-Precision CAD / Lathe / Sculpt BMesh Primitives
# ---------------------------------------------------------------------------
def _safe_face(bm, verts, mat_idx=0):
    try:
        f = bm.faces.new(verts)
        f.material_index = mat_idx
        return f
    except ValueError:
        return None


def bm_lathe(
    bm,
    profile,
    segs=36,
    mat_idx=0,
    cap_bot=False,
    cap_top=False,
    arc_start=0.0,
    arc_end=2.0 * math.pi,
    mat_per_seg=None,
    oval=(1.0, 1.0),
):
    """Sweep a list of (r, z) points around Z.
    Supports full 360° closed revolutions or partial arcs with clean end-caps.
    mat_per_seg: optional list of length len(profile)-1 assigning material per band.
    """
    full = abs((arc_end - arc_start) - 2.0 * math.pi) < 1e-4
    n_ang = segs if full else segs + 1
    rings = []
    for r, z in profile:
        ring = []
        for i in range(n_ang):
            t = i / float(segs)
            a = arc_start + t * (arc_end - arc_start)
            v = bm.verts.new((r * math.cos(a) * oval[0], r * math.sin(a) * oval[1], z))
            ring.append(v)
        rings.append(ring)

    n_quads = segs if full else segs
    for pi in range(len(profile) - 1):
        m = mat_per_seg[pi] if mat_per_seg is not None else mat_idx
        r0 = rings[pi]
        r1 = rings[pi + 1]
        for i in range(n_quads):
            ni = (i + 1) % n_ang if full else i + 1
            _safe_face(bm, (r0[i], r0[ni], r1[ni], r1[i]), m)

    if full and cap_bot and profile[0][0] > 1e-5:
        c = bm.verts.new((0.0, 0.0, profile[0][1]))
        for i in range(segs):
            _safe_face(bm, (rings[0][(i + 1) % segs], rings[0][i], c), mat_idx)
    if full and cap_top and profile[-1][0] > 1e-5:
        c = bm.verts.new((0.0, 0.0, profile[-1][1]))
        for i in range(segs):
            _safe_face(bm, (rings[-1][i], rings[-1][(i + 1) % segs], c), mat_idx)
    return rings


def bm_solid_arc_wall(
    bm,
    r_in_z_fn,
    r_out_z_fn,
    z_samples,
    arc_start,
    arc_end,
    segs=28,
    mat_out=0,
    mat_in=3,
    mat_rim=1,
):
    """Build a watertight thick curved shroud wall spanning arc_start..arc_end and z_samples."""
    n_z = len(z_samples)
    out_grid = []
    in_grid = []
    for zi, z in enumerate(z_samples):
        ro = r_out_z_fn(z, zi)
        ri = r_in_z_fn(z, zi)
        row_o = []
        row_i = []
        for si in range(segs + 1):
            a = arc_start + (si / float(segs)) * (arc_end - arc_start)
            ca, sa = math.cos(a), math.sin(a)
            row_o.append(bm.verts.new((ro * ca, ro * sa, z)))
            row_i.append(bm.verts.new((ri * ca, ri * sa, z)))
        out_grid.append(row_o)
        in_grid.append(row_i)

    # Outer & inner walls
    for zi in range(n_z - 1):
        for si in range(segs):
            _safe_face(bm, (out_grid[zi][si], out_grid[zi][si + 1], out_grid[zi + 1][si + 1], out_grid[zi + 1][si]), mat_out)
            _safe_face(bm, (in_grid[zi][si + 1], in_grid[zi][si], in_grid[zi + 1][si], in_grid[zi + 1][si + 1]), mat_in)

    # Top and bottom rims
    for si in range(segs):
        _safe_face(bm, (out_grid[-1][si], out_grid[-1][si + 1], in_grid[-1][si + 1], in_grid[-1][si]), mat_rim)
        _safe_face(bm, (in_grid[0][si], in_grid[0][si + 1], out_grid[0][si + 1], out_grid[0][si]), mat_rim)

    # Start and end angular caps
    for zi in range(n_z - 1):
        _safe_face(bm, (in_grid[zi][0], out_grid[zi][0], out_grid[zi + 1][0], in_grid[zi + 1][0]), mat_rim)
        _safe_face(bm, (out_grid[zi][-1], in_grid[zi][-1], in_grid[zi + 1][-1], out_grid[zi + 1][-1]), mat_rim)


def bm_slanted_shroud(
    bm,
    r_out,
    r_in,
    z_bot,
    z_top_fn,
    segs=40,
    bevel=0.0008,
    mat_out=0,
    mat_in=3,
    mat_rim=0,
    oval_top=(1.0, 1.0),
):
    """Build a hollow beveled cylindrical/oval shroud whose top rim follows z_top_fn(angle)."""
    # 5 ring strips around the cross-section: bot-out -> top-out-bev -> top-mid -> top-in-bev -> bot-in
    r_mid = 0.5 * (r_out + r_in)
    b = min(bevel, (r_out - r_in) * 0.35)
    rings = [[] for _ in range(7)]
    for i in range(segs):
        a = (i / float(segs)) * 2.0 * math.pi
        ca, sa = math.cos(a), math.sin(a)
        zt = z_top_fn(a)
        ox, oy = oval_top
        # Bottom outer, bottom bevel
        rings[0].append(bm.verts.new((r_in * ca, r_in * sa, z_bot)))
        rings[1].append(bm.verts.new((r_out * ca, r_out * sa, z_bot)))
        rings[2].append(bm.verts.new((r_out * ox * ca, r_out * oy * sa, zt - b)))
        rings[3].append(bm.verts.new(((r_out - b) * ox * ca, (r_out - b) * oy * sa, zt)))
        rings[4].append(bm.verts.new(((r_in + b) * ox * ca, (r_in + b) * oy * sa, zt)))
        rings[5].append(bm.verts.new((r_in * ox * ca, r_in * oy * sa, zt - b)))
        rings[6].append(bm.verts.new((r_mid * ca, r_mid * sa, z_bot)))

    # Connect rings around loop: 0->1 (bot), 1->2 (outer), 2->3 (outer bevel), 3->4 (top rim), 4->5 (inner bevel), 5->0 (inner)
    pairs = [
        (0, 1, mat_out),
        (1, 2, mat_out),
        (2, 3, mat_rim),
        (3, 4, mat_rim),
        (4, 5, mat_rim),
        (5, 0, mat_in),
    ]
    for a_idx, b_idx, m in pairs:
        ra, rb = rings[a_idx], rings[b_idx]
        for i in range(segs):
            ni = (i + 1) % segs
            _safe_face(bm, (ra[i], ra[ni], rb[ni], rb[i]), m)


def bm_add_box(bm, dims, center=(0, 0, 0), rot=(0, 0, 0), bevel=0.0007, segs=2, mat_idx=0):
    """Create a beveled box merged into bm with exact world transform."""
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    bmesh.ops.scale(tmp, vec=Vector(dims), verts=tmp.verts)
    if bevel > 0.0:
        max_b = min(dims) * 0.42
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=min(bevel, max_b),
            segments=segs,
            affect="EDGES",
            clamp_overlap=True,
        )
    xform = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
    for f in tmp.faces:
        f.material_index = mat_idx
    _merge_bm(bm, tmp)
    tmp.free()


def bm_add_cyl(bm, radius, height, segs=24, bevel=0.0006, center=(0, 0, 0), rot=(0, 0, 0), mat_idx=0, r_top=None):
    """Create a beveled cylinder/frustum merged into bm."""
    rt = radius if r_top is None else r_top
    tmp = bmesh.new()
    b = min(bevel, height * 0.35, min(radius, rt) * 0.4) if bevel > 0 else 0.0
    hz = height * 0.5
    if b > 1e-5:
        prof = [
            (max(1e-4, radius - b), -hz),
            (radius, -hz + b),
            (rt, hz - b),
            (max(1e-4, rt - b), hz),
        ]
    else:
        prof = [(radius, -hz), (rt, hz)]
    bm_lathe(tmp, prof, segs=segs, mat_idx=mat_idx, cap_bot=True, cap_top=True)
    xform = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
    _merge_bm(bm, tmp)
    tmp.free()


def bm_add_torus(
    bm,
    major_r,
    minor_r,
    major_segs=32,
    minor_segs=12,
    center=(0, 0, 0),
    rot=(0, 0, 0),
    arc_start=0.0,
    arc_end=2.0 * math.pi,
    mat_idx=0,
):
    """Create a smooth torus or partial curved ring merged into bm."""
    tmp = bmesh.new()
    full = abs((arc_end - arc_start) - 2.0 * math.pi) < 1e-4
    n_maj = major_segs if full else major_segs + 1
    rings = []
    for i in range(n_maj):
        a = arc_start + (i / float(major_segs)) * (arc_end - arc_start)
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(minor_segs):
            b = (j / float(minor_segs)) * 2.0 * math.pi
            cb, sb = math.cos(b), math.sin(b)
            rr = major_r + minor_r * cb
            ring.append(tmp.verts.new((rr * ca, rr * sa, minor_r * sb)))
        rings.append(ring)
    for i in range(major_segs):
        ni = (i + 1) % n_maj if full else i + 1
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            _safe_face(tmp, (rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]), mat_idx)
    if not full:
        _safe_face(tmp, list(reversed(rings[0])), mat_idx)
        _safe_face(tmp, list(rings[-1]), mat_idx)
    xform = Matrix.Translation(Vector(center)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
    _merge_bm(bm, tmp)
    tmp.free()


def bm_add_tube_curve(bm, pts, radius, segs=14, mat_idx=0, braid_strands=1, braid_twist=6.0, cap_ends=True):
    """Sweep a circular or multi-strand braided cable tube along a 3D polyline."""
    vecs = [Vector(p) for p in pts]
    if len(vecs) < 2:
        return
    # Compute smooth parallel-transport frames
    tangents = []
    for i in range(len(vecs)):
        if i == 0:
            t = (vecs[1] - vecs[0]).normalized()
        elif i == len(vecs) - 1:
            t = (vecs[-1] - vecs[-2]).normalized()
        else:
            t = (vecs[i + 1] - vecs[i - 1]).normalized()
        tangents.append(t)

    up_ref = Vector((1.0, 0.0, 0.0)) if abs(tangents[0].x) < 0.85 else Vector((0.0, 1.0, 0.0))
    n0 = tangents[0].cross(up_ref).normalized()
    normals = [n0]
    for i in range(1, len(vecs)):
        t_prev = tangents[i - 1]
        t_cur = tangents[i]
        rot_q = t_prev.rotation_difference(t_cur)
        n_cur = (rot_q @ normals[-1]).normalized()
        # Re-orthogonalize
        n_cur = (n_cur - t_cur * n_cur.dot(t_cur)).normalized()
        normals.append(n_cur)

    # Cumulative arc lengths for twist/UVs
    cum_s = [0.0]
    for i in range(1, len(vecs)):
        cum_s.append(cum_s[-1] + (vecs[i] - vecs[i - 1]).length)
    total_len = max(cum_s[-1], 1e-5)

    for s_idx in range(braid_strands):
        strand_r = radius if braid_strands == 1 else radius * 0.58
        offset_r = 0.0 if braid_strands == 1 else radius * 0.48
        phase0 = (s_idx / float(braid_strands)) * 2.0 * math.pi
        rings = []
        for i, p in enumerate(vecs):
            t = tangents[i]
            n = normals[i]
            b = t.cross(n).normalized()
            ang_tw = phase0 + (cum_s[i] / total_len) * braid_twist * 2.0 * math.pi
            center_p = p + (n * math.cos(ang_tw) + b * math.sin(ang_tw)) * offset_r
            ring = []
            for j in range(segs):
                a = (j / float(segs)) * 2.0 * math.pi
                pt = center_p + (n * math.cos(a) + b * math.sin(a)) * strand_r
                ring.append(bm.verts.new(pt))
            rings.append(ring)
        for i in range(len(rings) - 1):
            for j in range(segs):
                nj = (j + 1) % segs
                _safe_face(bm, (rings[i][j], rings[i][nj], rings[i + 1][nj], rings[i + 1][j]), mat_idx)
        if cap_ends:
            _safe_face(bm, list(reversed(rings[0])), mat_idx)
            _safe_face(bm, list(rings[-1]), mat_idx)


def bm_add_gear_ring(bm, r_root, r_tip, z0, z1, num_teeth, duty=0.46, bevel=0.0006, mat_idx=0, mat_valley=None):
    """Build a crisp beveled toothed gear / knurl / cog ring around Z."""
    mv = mat_idx if mat_valley is None else mat_valley
    step = (2.0 * math.pi) / num_teeth
    b = min(bevel, (z1 - z0) * 0.28, abs(r_tip - r_root) * 0.35)
    # Angular pattern per tooth: 6 points (root -> slope -> tip -> tip -> slope -> root)
    ang_pts = []
    rad_pts = []
    band_mats = []
    for t in range(num_teeth):
        a0 = t * step
        slope = step * 0.08
        tw = step * duty
        pts = [
            (a0, r_root, mv),
            (a0 + slope, r_tip, mat_idx),
            (a0 + slope + tw, r_tip, mat_idx),
            (a0 + 2 * slope + tw, r_root, mv),
        ]
        for ang, rad, pm in pts:
            ang_pts.append(ang)
            rad_pts.append(rad)
            band_mats.append(pm)

    n = len(ang_pts)
    z_levels = [z0, z0 + b, z1 - b, z1]
    r_shrink = [b * 0.85, 0.0, 0.0, b * 0.85]
    rings = []
    for zl, rs in zip(z_levels, r_shrink):
        ring = []
        for ang, rad in zip(ang_pts, rad_pts):
            rr = max(r_root - 0.001, rad - rs)
            ring.append(bm.verts.new((rr * math.cos(ang), rr * math.sin(ang), zl)))
        rings.append(ring)

    # Inner closure cylinder at r_root - 0.0015 so gear is solid
    r_in = max(0.003, r_root - 0.0018)
    in_bot = [bm.verts.new((r_in * math.cos(a), r_in * math.sin(a), z0)) for a in ang_pts]
    in_top = [bm.verts.new((r_in * math.cos(a), r_in * math.sin(a), z1)) for a in ang_pts]

    for li in range(3):
        for i in range(n):
            ni = (i + 1) % n
            m = mat_idx if (rad_pts[i] > r_root + 1e-4 or rad_pts[ni] > r_root + 1e-4) else mv
            _safe_face(bm, (rings[li][i], rings[li][ni], rings[li + 1][ni], rings[li + 1][i]), m)

    for i in range(n):
        ni = (i + 1) % n
        _safe_face(bm, (in_bot[i], in_bot[ni], rings[0][ni], rings[0][i]), mat_idx)
        _safe_face(bm, (rings[-1][i], rings[-1][ni], in_top[ni], in_top[i]), mat_idx)
        _safe_face(bm, (in_top[i], in_top[ni], in_bot[ni], in_bot[i]), mat_idx)


def bm_add_fluted_barrel(bm, r_outer, r_groove, z0, z1, num_flutes, mat_ridge=0, mat_groove=3, bevel=0.0005, flare_top=0.0):
    """Build a precision machined fluted cylinder with distinct ridge & recessed groove materials."""
    step = (2.0 * math.pi) / num_flutes
    ang_pts = []
    r_ratios = []  # 0.0 = groove, 1.0 = ridge
    for i in range(num_flutes):
        a0 = i * step
        ang_pts.extend([a0, a0 + step * 0.14, a0 + step * 0.44, a0 + step * 0.58, a0 + step * 0.88])
        r_ratios.extend([0.0, 1.0, 1.0, 0.0, 0.0])

    n = len(ang_pts)
    z_lvls = [z0, z0 + bevel, z1 - bevel, z1]
    rings = []
    for li, zl in enumerate(z_lvls):
        tz = (zl - z0) / max(z1 - z0, 1e-5)
        fl = flare_top * tz
        shr = bevel * 0.75 if li in (0, 3) else 0.0
        ring = []
        for ang, rr in zip(ang_pts, r_ratios):
            rad = (r_groove + (r_outer - r_groove) * rr) + fl - shr * rr
            ring.append(bm.verts.new((rad * math.cos(ang), rad * math.sin(ang), zl)))
        rings.append(ring)

    for li in range(3):
        for i in range(n):
            ni = (i + 1) % n
            is_ridge = (r_ratios[i] > 0.5 and r_ratios[ni] > 0.5)
            m = mat_ridge if is_ridge else mat_groove
            _safe_face(bm, (rings[li][i], rings[li][ni], rings[li + 1][ni], rings[li + 1][i]), m)

    # Cap rings inward slightly so watertight
    r_in = r_groove - 0.002
    in0 = [bm.verts.new((r_in * math.cos(a), r_in * math.sin(a), z0)) for a in ang_pts]
    in1 = [bm.verts.new(((r_in + flare_top) * math.cos(a), (r_in + flare_top) * math.sin(a), z1)) for a in ang_pts]
    for i in range(n):
        ni = (i + 1) % n
        _safe_face(bm, (in0[i], in0[ni], rings[0][ni], rings[0][i]), mat_ridge)
        _safe_face(bm, (rings[-1][i], rings[-1][ni], in1[ni], in1[i]), mat_ridge)


def bm_add_helical_wrap(
    bm,
    z0,
    z1,
    r_core,
    turns=7.5,
    strip_thick=0.0022,
    segs_per_turn=32,
    mat_idx=M_GRP,
    waviness=0.0,
    stitch_profile=False,
    seed=11,
):
    """Sculpt true 3D overlapping helical cloth or leather wrap strips with authored strip-aligned UVs!"""
    rng = np.random.default_rng(seed)
    uv_layer = bm.loops.layers.uv.verify()
    span = z1 - z0
    pitch = span / turns
    strip_w = pitch * 1.18  # 18% physical overlap between adjacent helical wraps!
    total_steps = int(turns * segs_per_turn)

    # Cross-section profile across strip width s in [-0.5, +0.5]:
    # Upper overlapping edge rides slightly higher than tucked lower edge!
    if stitch_profile:
        # Plump saddle-leather cord with beveled edges & recessed stitch channel
        cs = [
            (-0.50, 0.0000),
            (-0.42, strip_thick * 0.55),
            (-0.32, strip_thick * 0.92),
            (-0.22, strip_thick * 0.78),  # subtle lower stitch groove
            (0.00, strip_thick * 1.06),
            (0.22, strip_thick * 0.80),   # subtle upper stitch groove
            (0.36, strip_thick * 1.00),
            (0.46, strip_thick * 0.65),
            (0.50, strip_thick * 0.22),
        ]
    else:
        # Organic woven Jakku linen cloth bandage with tucked fold & soft crown
        cs = [
            (-0.50, 0.0000),
            (-0.38, strip_thick * 0.42),
            (-0.15, strip_thick * 0.88),
            (0.10, strip_thick * 1.02),
            (0.32, strip_thick * 0.96),
            (0.45, strip_thick * 0.64),
            (0.50, strip_thick * 0.28),
        ]

    n_cs = len(cs)
    rows = []
    u_vals = []
    # Smooth low-frequency organic wave for cloth realism
    ph1, ph2 = rng.uniform(0, 6.28, 2)
    for st in range(total_steps + 1):
        t = st / float(total_steps)
        ang = t * turns * 2.0 * math.pi
        z_mid = z0 + t * span
        # Taper thickness cleanly at very ends so wraps tuck neatly inside end collars
        end_taper = min(1.0, min(t * 14.0, (1.0 - t) * 14.0))
        wave_r = waviness * (0.6 * math.sin(ang * 2.3 + ph1) + 0.4 * math.cos(ang * 4.7 + ph2)) * end_taper
        wave_z = waviness * 0.55 * math.sin(ang * 1.7 + ph2) * end_taper

        row = []
        ca, sa = math.cos(ang), math.sin(ang)
        for s_frac, h_off in cs:
            z_pt = max(z0, min(z1, z_mid + s_frac * strip_w + wave_z))
            # Slight progressive radial tilt so upper edge overlaps cleanly over the next turn
            overlap_lift = (s_frac + 0.5) * 0.00055 * end_taper
            r_pt = r_core + (h_off + overlap_lift) * end_taper + wave_r
            row.append(bm.verts.new((r_pt * ca, r_pt * sa, z_pt)))
        rows.append(row)
        u_vals.append(t * turns * 2.4)

    v_vals = [0.5 + s for s, _ in cs]
    for i in range(total_steps):
        r0 = rows[i]
        r1 = rows[i + 1]
        u0, u1 = u_vals[i], u_vals[i + 1]
        for j in range(n_cs - 1):
            f = _safe_face(bm, (r0[j], r1[j], r1[j + 1], r0[j + 1]), mat_idx)
            if f is not None:
                uvs = [(u0, v_vals[j]), (u1, v_vals[j]), (u1, v_vals[j + 1]), (u0, v_vals[j + 1])]
                for lp, uv in zip(f.loops, uvs):
                    lp[uv_layer].uv = uv


def _merge_bm(dst: bmesh.types.BMesh, src: bmesh.types.BMesh):
    """Merge all geometry (and UVs/materials) from src into dst."""
    uv_src = src.loops.layers.uv.active
    uv_dst = dst.loops.layers.uv.verify() if uv_src else None
    vmap = {}
    for v in src.verts:
        vmap[v.index] = dst.verts.new(v.co)
    for f in src.faces:
        nf = _safe_face(dst, [vmap[v.index] for v in f.verts], f.material_index)
        if nf is not None and uv_src is not None:
            for l_old, l_new in zip(f.loops, nf.loops):
                l_new[uv_dst].uv = l_old[uv_src].uv


# ---------------------------------------------------------------------------
# Watertight Coaxial Joinery Primitives (Exact Z = -0.095, +0.025, +0.085)
# ---------------------------------------------------------------------------
def add_pommel_mating_top(bm, z_body_top=-0.0975, r_body=MATING_R, mat_collar=M_PRI):
    """Exact pommel top collar flush at Z = -0.095 (R = 0.0175 m) + male tenon to Z = -0.091 (R = 0.0145 m)."""
    prof = [
        (r_body, z_body_top),
        (MATING_R, Z_POMMEL_TOP - 0.0008),
        (MATING_R - 0.0004, Z_POMMEL_TOP),
        (TENON_R, Z_POMMEL_TOP),
        (TENON_R, Z_POMMEL_TOP + TENON_LEN - 0.0008),
        (TENON_R - 0.0009, Z_POMMEL_TOP + TENON_LEN),
    ]
    bm_lathe(bm, prof, segs=40, mat_idx=mat_collar, cap_top=True)


def add_sleeve_mating_collars(bm, r_inner=0.0168, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0065):
    """Exact sleeve end collars flush at Z = -0.095 and Z = +0.025 (R = 0.0175 m) with recessed female sockets."""
    # Bottom collar: Z = -0.095 .. -0.095 + collar_h
    zb0 = Z_SLEEVE_BOT
    zb1 = zb0 + collar_h
    prof_bot = [
        (SOCKET_R, zb0 + 0.0055),
        (SOCKET_R, zb0),
        (MATING_R - 0.0004, zb0),
        (MATING_R, zb0 + 0.0008),
        (MATING_R, zb1 - 0.0008),
        (r_inner, zb1),
    ]
    bm_lathe(bm, prof_bot, segs=40, mat_idx=mat_bot, cap_bot=True)

    # Top collar: Z = +0.025 - collar_h .. +0.025
    zt1 = Z_SLEEVE_TOP
    zt0 = zt1 - collar_h
    prof_top = [
        (r_inner, zt0),
        (MATING_R, zt0 + 0.0008),
        (MATING_R, zt1 - 0.0008),
        (MATING_R - 0.0004, zt1),
        (SOCKET_R, zt1),
        (SOCKET_R, zt1 - 0.0045),
    ]
    bm_lathe(bm, prof_top, segs=40, mat_idx=mat_top, cap_top=True)


def add_switch_mating_collars(bm, r_mid=0.0175, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0045):
    """Exact switch end collars flush at Z = +0.025 and Z = +0.085 (R = 0.0175 m) + top female emitter socket."""
    zb0 = Z_SWITCH_BOT
    zb1 = zb0 + collar_h
    prof_bot = [
        (TENON_R - 0.0008, zb0 - 0.0028),
        (TENON_R, zb0 - 0.0020),
        (TENON_R, zb0),
        (MATING_R - 0.0004, zb0),
        (MATING_R, zb0 + 0.0007),
        (r_mid, zb1),
    ]
    bm_lathe(bm, prof_bot, segs=40, mat_idx=mat_bot, cap_bot=True)

    zt1 = Z_SWITCH_TOP
    zt0 = zt1 - collar_h
    prof_top = [
        (r_mid, zt0),
        (MATING_R, zt1 - 0.0007),
        (MATING_R - 0.0004, zt1),
        (SOCKET_R, zt1),
        (SOCKET_R, zt1 - 0.0055),
    ]
    bm_lathe(bm, prof_top, segs=40, mat_idx=mat_top, cap_top=True)


def add_emitter_mating_base(bm, r_top=MATING_R, z_top=0.090, mat_base=M_PRI):
    """Exact emitter bottom flange flush at Z = +0.085 (R = 0.0175 m) + inner male tenon to Z = +0.081."""
    prof = [
        (TENON_R - 0.0009, Z_EMITTER_BOT - TENON_LEN),
        (TENON_R, Z_EMITTER_BOT - TENON_LEN + 0.0008),
        (TENON_R, Z_EMITTER_BOT),
        (MATING_R - 0.0004, Z_EMITTER_BOT),
        (MATING_R, Z_EMITTER_BOT + 0.0008),
        (r_top, z_top),
    ]
    bm_lathe(bm, prof, segs=40, mat_idx=mat_base, cap_bot=True)


def add_emitter_aperture_well(bm, z_rim, z_floor, r_well=0.0115, r_lip=0.0145, mat_lip=M_SEC, mat_well=M_ACC):
    """Machined recessed plasma aperture funnel with stepped concentrator ring."""
    prof = [
        (r_lip, z_rim),
        (r_well + 0.0014, z_rim - 0.0012),
        (r_well + 0.0014, z_rim - 0.0045),
        (r_well, z_rim - 0.0060),
        (r_well, z_floor + 0.0015),
        (r_well * 0.55, z_floor),
    ]
    bm_lathe(bm, prof, segs=36, mat_per_seg=[mat_lip, mat_lip, mat_well, mat_well, mat_well], cap_top=True)
    # Central dark emitter focal lens disc
    bm_add_cyl(bm, r_well * 0.46, 0.0025, segs=24, bevel=0.0005, center=(0, 0, z_floor + 0.001), mat_idx=mat_well)


def add_dring_assembly(bm, z_mount, drop=0.012, width=0.018, triangular=False, tilt_deg=18.0, mat_ring=M_SEC, mat_lug=M_ACC):
    """Sculpted riveted saddle lug + hinged metal D-ring or triangular ROTJ belt loop."""
    # Saddle lug block
    bm_add_box(bm, (0.009, 0.0055, 0.005), center=(0.0, 0.0, z_mount - 0.002), bevel=0.0008, segs=2, mat_idx=mat_lug)
    # Hinge pin
    bm_add_cyl(bm, 0.0016, 0.0115, segs=16, bevel=0.0003, center=(0.0, 0.0, z_mount - 0.0032), rot=(0, math.pi * 0.5, 0), mat_idx=mat_ring)

    # Ring points in local XZ plane hanging down from (0, 0, z_mount - 0.0032), tilted around X
    pivot = Vector((0.0, 0.0, z_mount - 0.0032))
    tilt_m = Matrix.Rotation(math.radians(tilt_deg), 4, "X")
    pts = []
    hw = width * 0.5
    if triangular:
        raw = [
            Vector((-0.004, 0, 0.0)),
            Vector((-hw, 0, -drop * 0.72)),
            Vector((-hw * 0.75, 0, -drop)),
            Vector((0.0, 0, -drop * 1.05)),
            Vector((hw * 0.75, 0, -drop)),
            Vector((hw, 0, -drop * 0.72)),
            Vector((0.004, 0, 0.0)),
        ]
    else:
        # True D-ring: straight upper hinge bar + smooth semicircular lower bail
        raw = [Vector((-hw * 0.65, 0, 0.0))]
        n_arc = 14
        for i in range(n_arc + 1):
            a = math.pi + (i / float(n_arc)) * math.pi
            raw.append(Vector((hw * math.cos(a), 0.0, -drop * 0.18 + drop * 0.85 * math.sin(a))))
        raw.append(Vector((hw * 0.65, 0, 0.0)))
    for v in raw:
        pts.append(pivot + (tilt_m @ v))
    bm_add_tube_curve(bm, pts, radius=0.00145, segs=12, mat_idx=mat_ring, cap_ends=True)


def add_covertec_wheel(bm, pos, axis="-X", mat_body=M_PRI, mat_groove=M_ACC, mat_bolt=M_SEC):
    """Authentic Star Wars Covertec belt-clip wheel with recessed T-waist and center hex bolt."""
    rot = (0, -math.pi * 0.5, 0) if axis == "-X" else ((0, math.pi * 0.5, 0) if axis == "+X" else (math.pi * 0.5, 0, 0))
    tmp = bmesh.new()
    prof = [
        (0.0068, 0.0),
        (0.0074, 0.0012),
        (0.0046, 0.0022),
        (0.0046, 0.0044),
        (0.0076, 0.0054),
        (0.0076, 0.0074),
        (0.0064, 0.0084),
        (0.0030, 0.0084),
    ]
    bm_lathe(tmp, prof, segs=24, mat_per_seg=[mat_body, mat_groove, mat_groove, mat_body, mat_body, mat_body, mat_bolt], cap_top=True, cap_bot=True)
    # Recessed hex screw head
    bm_add_cyl(tmp, 0.0024, 0.0012, segs=6, bevel=0.0002, center=(0, 0, 0.0086), mat_idx=mat_bolt)
    xform = Matrix.Translation(Vector(pos)) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
    _merge_bm(bm, tmp)
    tmp.free()


# ===========================================================================
# 10 EMITTERS (Z_base = +0.085 m -> Z_top ~ 0.165..0.195 m, BladeOrigin Empty)
# ===========================================================================

def build_emitter_anakin_graflex():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0178, z_top=0.090, mat_base=M_PRI)

    # Lower machined collar with twin micro-grooves
    prof = [
        (0.0178, 0.090), (0.0185, 0.091), (0.0185, 0.0965),
        (0.0168, 0.0972), (0.0168, 0.0992), (0.0187, 0.1000),
        (0.0187, 0.118), (0.0178, 0.120),
    ]
    bm_lathe(bm, prof, segs=40, mat_per_seg=[M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI])

    # Iconic 45-degree diagonal-cut chrome shroud (high at -X = 0.172, low at +X = 0.126)
    def z_diag(a):
        return 0.149 - 0.023 * math.cos(a)

    bm_slanted_shroud(bm, r_out=0.0190, r_in=0.0162, z_bot=0.116, z_top_fn=z_diag, segs=44, bevel=0.0008, mat_out=M_PRI, mat_in=M_ACC, mat_rim=M_PRI)

    # Inner recessed emitter core & stepped turbine aperture
    bm_lathe(
        bm,
        [
            (0.0160, 0.116), (0.0160, 0.133), (0.0148, 0.135), (0.0148, 0.145),
            (0.0135, 0.147), (0.0112, 0.146), (0.0112, 0.130), (0.006, 0.126),
        ],
        segs=36,
        mat_per_seg=[M_ACC, M_ACC, M_SEC, M_SEC, M_ACC, M_ACC, M_ACC],
        cap_top=True,
    )
    # Concentric turbine emitter ring inside bore
    bm_add_torus(bm, 0.0124, 0.0011, major_segs=32, minor_segs=10, center=(0, 0, 0.144), mat_idx=M_SEC)

    # Iconic beveled RED GLASS-EYE thumbscrew on +Y side (and matching ROTS copper-red button on -Y side)
    for sign_y, is_glasseye in ((+1.0, True), (-1.0, False)):
        rot_y = (math.pi * 0.5, 0.0, 0.0) if sign_y > 0 else (-math.pi * 0.5, 0.0, 0.0)
        # Stepped brass collar bezel
        bm_add_cyl(bm, 0.0058, 0.0055, segs=24, bevel=0.0007, center=(0.0, sign_y * 0.0195, 0.111), rot=rot_y, mat_idx=M_SEC)
        bm_add_cyl(bm, 0.0046, 0.0045, segs=24, bevel=0.0006, center=(0.0, sign_y * 0.0226, 0.111), rot=rot_y, mat_idx=M_PRI if is_glasseye else M_SEC)
        # Beveled glowing ruby glass eye lens
        bm_add_cyl(bm, 0.0033, 0.0024, segs=20, bevel=0.0009, center=(0.0, sign_y * 0.0246, 0.111), rot=rot_y, mat_idx=M_EMI)
        # Tiny knurled collar teeth around button
        bm_add_cyl(bm, 0.0051, 0.0020, segs=16, bevel=0.0003, center=(0.0, sign_y * 0.0218, 0.111), rot=rot_y, mat_idx=M_SEC)

    # Twin brass contact pins flanking lower collar (-X front/back)
    for sy in (-1.0, 1.0):
        ang = math.pi + sy * 0.55
        px, py = 0.0185 * math.cos(ang), 0.0185 * math.sin(ang)
        bm_add_cyl(bm, 0.0026, 0.0048, segs=16, bevel=0.0005, center=(px, py, 0.105), rot=(0, math.pi * 0.5, ang), mat_idx=M_SEC)
        bm_add_cyl(bm, 0.0017, 0.0028, segs=16, bevel=0.0005, center=(px * 1.12, py * 1.12, 0.105), rot=(0, math.pi * 0.5, ang), mat_idx=M_SEC)

    # Twin iconic Graflex BUNNY-EAR emitter clamp tabs flanking top diagonal aperture
    for sy in (-1.0, 1.0):
        # Sculpted dual-step bunny ear lug
        bm_add_box(bm, (0.0105, 0.0024, 0.018), center=(-0.004, sy * 0.0172, 0.161), rot=(0, 0.22, 0), bevel=0.0006, segs=2, mat_idx=M_SEC)
        bm_add_box(bm, (0.0072, 0.0032, 0.0085), center=(-0.002, sy * 0.0178, 0.171), rot=(0, -0.15, 0), bevel=0.0006, segs=2, mat_idx=M_PRI)
        # Cross-pin rivet on each bunny ear
        bm_add_cyl(bm, 0.0015, 0.0044, segs=12, bevel=0.0003, center=(-0.003, sy * 0.0178, 0.165), rot=(math.pi * 0.5, 0, 0), mat_idx=M_SEC)

    # Upper blade-retention thumb knob on -X ridge
    bm_add_cyl(bm, 0.0036, 0.0052, segs=18, bevel=0.0006, center=(-0.0205, 0.0, 0.154), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)

    return bm, "chrome", {"BladeOrigin": ((0.0, 0.0, 0.146), (0.0, 0.0, 0.0))}


def build_emitter_obiwan_thinneck():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0175, z_top=0.089, mat_base=M_PRI)

    # Iconic 5-fin stepped lower radiator neck (Z = 0.089 .. 0.125)
    prof = [(0.0175, 0.089)]
    mats = []
    z = 0.089
    for i in range(5):
        r_fin = 0.0190 - i * 0.00045
        prof.extend([
            (r_fin, z + 0.0006),
            (r_fin, z + 0.0036),
            (0.0138, z + 0.0042),
            (0.0138, z + 0.0064),
        ])
        mats.extend([M_PRI, M_PRI, M_ACC, M_ACC])
        z += 0.0070
        if i < 4:
            prof.append((r_fin - 0.00045, z))
            mats.append(M_PRI)
    # Tapered chrome neck shoulder transitioning into copper thin-neck choke
    prof.extend([
        (0.0162, 0.1255), (0.0155, 0.1285), (0.0112, 0.1325),
        # Narrow lathe-turned COPPER thin-neck choke (R = 0.0085 m!)
        (0.0085, 0.1335), (0.0085, 0.1465),
        (0.0098, 0.1475), (0.0098, 0.1505),
        (0.0085, 0.1515), (0.0085, 0.1630),
        # Multi-stepped flared bell emitter dish (R = 0.0244 m!)
        (0.0112, 0.1645), (0.0118, 0.1685),
        (0.0176, 0.1715), (0.0180, 0.1765),
        (0.0238, 0.1815), (0.0244, 0.1845),
        (0.0244, 0.1915), (0.0232, 0.1940),
        (0.0185, 0.1940), (0.0175, 0.1915),
    ])
    mats.extend([
        M_PRI, M_PRI, M_PRI,
        M_SEC, M_SEC, M_SEC, M_SEC, M_SEC, M_SEC,
        M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_ACC,
    ])
    bm_lathe(bm, prof, segs=44, mat_per_seg=mats)

    # Recessed brass emitter turbine ring & dark plasma well
    add_emitter_aperture_well(bm, z_rim=0.1915, z_floor=0.175, r_well=0.0112, r_lip=0.0175, mat_lip=M_SEC, mat_well=M_ACC)
    # 12 delicate machined turbine radial vanes inside emitter dish
    for i in range(12):
        a = (i / 12.0) * 2.0 * math.pi
        bm_add_box(bm, (0.0042, 0.0011, 0.0032), center=(0.0142 * math.cos(a), 0.0142 * math.sin(a), 0.1885), rot=(0, 0, a), bevel=0.0002, segs=1, mat_idx=M_SEC)

    return bm, "copper_hero", {"BladeOrigin": ((0.0, 0.0, 0.184), (0.0, 0.0, 0.0))}


def build_emitter_luke_v2():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0175, z_top=0.0885, mat_base=M_PRI)

    # Iconic 7-fin heavy concentric radiator shroud (Luke ROTJ Hero!)
    prof = [(0.0175, 0.0885)]
    mats = []
    z = 0.0885
    for i in range(7):
        r_fin = 0.0198 if i < 6 else 0.0186
        prof.extend([
            (r_fin, z + 0.0005),
            (r_fin, z + 0.0036),
            (0.0132, z + 0.0041),
            (0.0132, z + 0.0062),
        ])
        mats.extend([M_PRI, M_PRI, M_ACC, M_ACC])
        z += 0.0067
        if i < 6:
            prof.append((0.0198, z))
            mats.append(M_PRI)

    # Copper-brass thin-neck choke (R = 0.0090 m) + flared wide machined saucer emitter crown (R = 0.0252 m)
    prof.extend([
        (0.0148, 0.1365), (0.0110, 0.1385),
        (0.0090, 0.1395), (0.0090, 0.1635),
        (0.0116, 0.1650), (0.0116, 0.1695),
        # Wide flat-rimmed ROTJ saucer dish
        (0.0168, 0.1725), (0.0246, 0.1765),
        (0.0254, 0.1785), (0.0254, 0.1845),
        (0.0244, 0.1865), (0.0182, 0.1865),
        # Raised central machined emitter nozzle
        (0.0172, 0.1880), (0.0138, 0.1880),
        (0.0132, 0.1942), (0.0118, 0.1950),
    ])
    mats.extend([
        M_PRI, M_SEC,
        M_SEC, M_SEC,
        M_SEC, M_SEC,
        M_PRI, M_PRI,
        M_PRI, M_PRI,
        M_PRI, M_SEC,
        M_SEC, M_PRI,
        M_PRI, M_PRI,
    ])
    bm_lathe(bm, prof, segs=44, mat_per_seg=mats)
    add_emitter_aperture_well(bm, z_rim=0.1950, z_floor=0.177, r_well=0.0092, r_lip=0.0118, mat_lip=M_SEC, mat_well=M_ACC)

    # Stepped brass ring accent on upper saucer ledge
    bm_add_torus(bm, 0.0212, 0.0010, major_segs=40, minor_segs=10, center=(0, 0, 0.1865), mat_idx=M_SEC)
    return bm, "copper_hero", {"BladeOrigin": ((0.0, 0.0, 0.185), (0.0, 0.0, 0.0))}


def build_emitter_mace_electrum():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0178, z_top=0.090, mat_base=M_PRI)

    # Lower beveled chrome & electrum collar
    bm_lathe(
        bm,
        [
            (0.0178, 0.090), (0.0186, 0.0915), (0.0186, 0.0965),
            (0.0192, 0.0975), (0.0192, 0.1020), (0.0180, 0.1030),
        ],
        segs=40,
        mat_per_seg=[M_PRI, M_PRI, M_SEC, M_SEC, M_SEC],
    )

    # Iconic fluted scalloped emitter crown with 12 beveled alternating gold/black channels
    bm_add_fluted_barrel(
        bm, r_outer=0.0194, r_groove=0.0168, z0=0.1025, z1=0.156,
        num_flutes=12, mat_ridge=M_SEC, mat_groove=M_ACC, bevel=0.0007, flare_top=0.0016,
    )

    # Stepped electrum gold top bezel ring + chrome inner collar + dark turbine bore
    bm_lathe(
        bm,
        [
            (0.0182, 0.155), (0.0214, 0.1575), (0.0218, 0.1625),
            (0.0210, 0.1655), (0.0196, 0.1678), (0.0156, 0.1678),
        ],
        segs=44,
        mat_per_seg=[M_SEC, M_SEC, M_SEC, M_PRI, M_SEC],
    )
    add_emitter_aperture_well(bm, z_rim=0.1678, z_floor=0.146, r_well=0.0115, r_lip=0.0156, mat_lip=M_SEC, mat_well=M_ACC)

    # 12 polished chrome scalloped vertical crown ribs sitting cleanly over the gold flutes
    for i in range(12):
        a = (i / 12.0) * 2.0 * math.pi + (math.pi / 12.0)
        bm_add_box(bm, (0.0018, 0.0022, 0.044), center=(0.0194 * math.cos(a), 0.0194 * math.sin(a), 0.130), rot=(0, 0, a), bevel=0.0004, segs=1, mat_idx=M_PRI)

    # 4 radial side locking studs in beveled electrum bosses
    for i in range(4):
        a = i * (math.pi * 0.5) + math.pi * 0.25
        px, py = 0.0196 * math.cos(a), 0.0196 * math.sin(a)
        bm_add_cyl(bm, 0.0028, 0.0044, segs=16, bevel=0.0006, center=(px, py, 0.109), rot=(0, math.pi * 0.5, a), mat_idx=M_SEC)
        bm_add_cyl(bm, 0.0016, 0.0022, segs=14, bevel=0.0004, center=(px * 1.12, py * 1.12, 0.109), rot=(0, math.pi * 0.5, a), mat_idx=M_PRI)

    return bm, "mace_electrum", {"BladeOrigin": ((0.0, 0.0, 0.156), (0.0, 0.0, 0.0))}


def build_emitter_rey_scavenger():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0182, z_top=0.090, mat_base=M_PRI)

    # Heavy dark industrial quarterstaff collar with recessed vent slots
    bm_lathe(
        bm,
        [
            (0.0182, 0.090), (0.0194, 0.092), (0.0194, 0.101),
            (0.0172, 0.1025), (0.0172, 0.1165), (0.0198, 0.1185),
            (0.0198, 0.1255), (0.0180, 0.1280),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI],
    )
    # 6 industrial truss ribs framing the side collar vents
    for i in range(6):
        a = (i / 6.0) * 2.0 * math.pi
        bm_add_box(bm, (0.0042, 0.0044, 0.022), center=(0.0184 * math.cos(a), 0.0184 * math.sin(a), 0.109), rot=(0, 0, a), bevel=0.0006, segs=2, mat_idx=M_PRI)
        # Side vent brass rivet
        bm_add_cyl(bm, 0.0014, 0.0022, segs=12, bevel=0.0003, center=(0.0205 * math.cos(a), 0.0205 * math.sin(a), 0.121), rot=(0, math.pi * 0.5, a), mat_idx=M_SEC)

    # Iconic 6-PETAL BEVELED NOTCHED COG/GEAR-WHEEL ROTATING CROWN (Z = 0.125 .. 0.168)
    bm_add_gear_ring(bm, r_root=0.0172, r_tip=0.0228, z0=0.124, z1=0.144, num_teeth=6, duty=0.58, bevel=0.0010, mat_idx=M_PRI, mat_valley=M_ACC)
    for i in range(6):
        a = (i / 6.0) * 2.0 * math.pi + (math.pi / 6.0)
        # Sculpted angled armored cog petal flaring outward to R = 0.0245 m
        p_mid = (0.0202 * math.cos(a), 0.0202 * math.sin(a), 0.153)
        tmp = bmesh.new()
        bm_add_box(tmp, (0.0078, 0.0112, 0.028), center=(0, 0, 0), bevel=0.0012, segs=2, mat_idx=M_PRI)
        # Inner machined brass tooth plate on each petal
        bm_add_box(tmp, (0.0032, 0.0074, 0.022), center=(-0.0034, 0, 0.001), bevel=0.0006, segs=1, mat_idx=M_SEC)
        # Outer radial socket bolt on petal back
        bm_add_cyl(tmp, 0.0018, 0.0022, segs=6, bevel=0.0003, center=(0.0042, 0, -0.003), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
        xform = Matrix.Translation(Vector(p_mid)) @ Matrix.Rotation(a, 4, "Z") @ Matrix.Rotation(math.radians(11.0), 4, "Y")
        bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
        _merge_bm(bm, tmp)
        tmp.free()

    # Nested recessed brass/steel emitter funnel + faint amber inner plasma glow ring
    bm_lathe(
        bm,
        [
            (0.0168, 0.128), (0.0168, 0.154), (0.0146, 0.161),
            (0.0124, 0.161), (0.0108, 0.155), (0.0108, 0.140), (0.0065, 0.136),
        ],
        segs=36,
        mat_per_seg=[M_ACC, M_SEC, M_SEC, M_ACC, M_ACC, M_ACC],
        cap_top=True,
    )
    bm_add_torus(bm, 0.0112, 0.0008, major_segs=28, minor_segs=8, center=(0, 0, 0.152), mat_idx=M_EMI)
    return bm, "rey_scavenger", {"BladeOrigin": ((0.0, 0.0, 0.155), (0.0, 0.0, 0.0))}


def build_emitter_kylo_crossguard():
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0182, z_top=0.090, mat_base=M_PRI)

    # Heavy forged dark iron emitter body (Z = 0.090 .. 0.171)
    bm_lathe(
        bm,
        [
            (0.0182, 0.090), (0.0196, 0.092), (0.0196, 0.104),
            (0.0184, 0.106), (0.0184, 0.118), (0.0205, 0.120),
            (0.0205, 0.154), (0.0192, 0.157), (0.0192, 0.170),
            (0.0176, 0.1715), (0.0138, 0.1715),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_PRI, M_SEC],
    )
    add_emitter_aperture_well(bm, z_rim=0.1715, z_floor=0.146, r_well=0.0115, r_lip=0.0138, mat_lip=M_SEC, mat_well=M_ACC)

    # 4 vertical scorched iron reinforcement ribs + molten red heat-vent slits near top
    for i in range(4):
        a = i * (math.pi * 0.5) + math.pi * 0.25
        bm_add_box(bm, (0.0046, 0.0052, 0.048), center=(0.0194 * math.cos(a), 0.0194 * math.sin(a), 0.142), rot=(0, 0, a), bevel=0.0008, segs=2, mat_idx=M_PRI)
    for sy in (-1.0, 1.0):
        # Scorched vertical heat-slit housing revealing hot crimson inner crystal glow!
        bm_add_box(bm, (0.0075, 0.0040, 0.020), center=(0.0, sy * 0.0192, 0.158), bevel=0.0006, segs=1, mat_idx=M_ACC)
        bm_add_box(bm, (0.0032, 0.0018, 0.015), center=(0.0, sy * 0.0204, 0.158), bevel=0.0003, segs=1, mat_idx=M_EMI)

    # TWIN HORIZONTAL HOODED CROSSGUARD SIDE-VENT SHROUDS along -X and +X at Z = 0.140
    for sx in (-1.0, 1.0):
        # Heavy welded square-chamfered mounting collar
        bm_add_box(bm, (0.012, 0.024, 0.026), center=(sx * 0.022, 0.0, 0.140), bevel=0.0014, segs=2, mat_idx=M_PRI)
        # Stepped steel mounting flange ring + 4 rivets
        bm_add_cyl(bm, 0.0118, 0.006, segs=28, bevel=0.0007, center=(sx * 0.0295, 0.0, 0.140), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
        # Hollow side-vent exhaust tube extending from X = ±0.030 out to X = ±0.052 (Quillon empty recessed inside at ±0.044!)
        tmp_q = bmesh.new()
        q_prof = [
            (0.0108, 0.0), (0.0108, 0.014), (0.0098, 0.0155), (0.0098, 0.022),
            (0.0086, 0.023), (0.0070, 0.023), (0.0070, 0.004), (0.0035, 0.002),
        ]
        bm_lathe(tmp_q, q_prof, segs=32, mat_per_seg=[M_PRI, M_PRI, M_SEC, M_PRI, M_ACC, M_ACC, M_ACC], cap_top=True)
        # Inner crimson exhaust glow collar deep inside side-vent bore
        bm_add_torus(tmp_q, 0.0068, 0.0008, major_segs=24, minor_segs=8, center=(0, 0, 0.011), mat_idx=M_EMI)
        rot_q = (0, math.pi * 0.5, 0) if sx > 0 else (0, -math.pi * 0.5, 0)
        xform_q = Matrix.Translation(Vector((sx * 0.030, 0.0, 0.140))) @ Euler(rot_q, "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(tmp_q, matrix=xform_q, verts=tmp_q.verts)
        _merge_bm(bm, tmp_q)
        tmp_q.free()

        # Iconic BEVELED UPPER PROTECTIVE HOOD overhanging each side vent out to X = ±0.058
        bm_add_box(bm, (0.030, 0.0165, 0.0046), center=(sx * 0.043, 0.0, 0.1518), rot=(0, sx * 0.10, 0), bevel=0.0009, segs=2, mat_idx=M_PRI)
        # Angled protective side-cheeks flanking the hood
        for sy in (-1.0, 1.0):
            bm_add_box(bm, (0.024, 0.0026, 0.0088), center=(sx * 0.041, sy * 0.0096, 0.1468), rot=(sy * 0.18, sx * 0.08, 0), bevel=0.0005, segs=1, mat_idx=M_PRI)
        # Lower charred exhaust strut + bolt rivets
        bm_add_box(bm, (0.019, 0.0095, 0.0036), center=(sx * 0.038, 0.0, 0.1292), bevel=0.0006, segs=1, mat_idx=M_SEC)
        for sy in (-1.0, 1.0):
            bm_add_cyl(bm, 0.0014, 0.0026, segs=10, bevel=0.0002, center=(sx * 0.024, sy * 0.0124, 0.148), rot=(math.pi * 0.5, 0, 0), mat_idx=M_SEC)

    # Signature CURVED EXPOSED BRAIDED RED POWER CONDUIT (Saber_Wire)
    # Starts cleanly at (0.0, -0.0195, 0.085) to align 100% flush with switch_kylo_vented!
    wire_pts = [
        (0.0, -0.0195, 0.0850),
        (0.0, -0.0222, 0.0920),
        (0.0, -0.0255, 0.1025),
        (0.0, -0.0258, 0.1140),
        (0.0, -0.0235, 0.1245),
        (0.0, -0.0185, 0.1315),
    ]
    bm_add_tube_curve(bm, wire_pts, radius=0.0024, segs=10, mat_idx=M_WIR, braid_strands=3, braid_twist=4.5, cap_ends=True)
    # Bolted steel conduit manifold boss & hose clamp rings
    bm_add_box(bm, (0.0092, 0.0080, 0.0092), center=(0.0, -0.0195, 0.132), bevel=0.0010, segs=2, mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0034, 0.0040, segs=16, bevel=0.0004, center=(0.0, -0.0256, 0.108), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0033, 0.0035, segs=16, bevel=0.0004, center=(0.0, -0.0205, 0.088), mat_idx=M_SEC)

    empties = {
        "BladeOrigin": ((0.0, 0.0, 0.158), (0.0, 0.0, 0.0)),
        "QuillonLeft": ((-0.044, 0.0, 0.140), (0.0, -math.pi * 0.5, 0.0)),
        "QuillonRight": ((0.044, 0.0, 0.140), (0.0, math.pi * 0.5, 0.0)),
    }
    return bm, "kylo_forged", empties


def build_emitter_kanan_shroud():
    """Rebel Guard (Kanan Jarrus — Ezra Bridger's Master!): asymmetric 200° flared tsuba dish + radiator rings."""
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0175, z_top=0.090, mat_base=M_PRI)

    # Lower brushed barrel -> stepped copper choke -> twin radiator cooling rings -> inner emitter crown
    bm_lathe(
        bm,
        [
            (0.0175, 0.090), (0.0182, 0.092), (0.0182, 0.102),
            # Stepped copper choke collar
            (0.0148, 0.104), (0.0142, 0.114), (0.0156, 0.116), (0.0156, 0.121),
            # Twin recessed radiator cooling rings exposed inside the open window!
            (0.0124, 0.122), (0.0124, 0.1255),
            (0.0168, 0.1265), (0.0168, 0.1305),
            (0.0124, 0.1315), (0.0124, 0.1355),
            (0.0168, 0.1365), (0.0168, 0.1405),
            (0.0136, 0.1420),
            # Clean cylindrical inner emitter crown
            (0.0158, 0.1445), (0.0158, 0.1655),
            (0.0168, 0.1670), (0.0168, 0.1710), (0.0152, 0.1720),
        ],
        segs=40,
        mat_per_seg=[
            M_PRI, M_PRI, M_SEC,
            M_SEC, M_SEC, M_SEC, M_ACC,
            M_ACC, M_PRI, M_PRI, M_ACC,
            M_ACC, M_PRI, M_PRI, M_ACC,
            M_PRI, M_PRI, M_SEC, M_SEC, M_SEC,
        ],
    )
    add_emitter_aperture_well(bm, z_rim=0.1720, z_floor=0.150, r_well=0.0112, r_lip=0.0152, mat_lip=M_SEC, mat_well=M_ACC)

    # Iconic SPLIT-LEVEL FLARED ASYMMETRIC TSUBA / HAND-GUARD DISH (200° shield with dramatic 160° cutout window!)
    # Sweeps from angle +44° around back (-X/+Y) to +244°, leaving front-right (+X/-Y) dramatically open!
    arc_s = math.radians(44.0)
    arc_e = math.radians(244.0)
    z_samp = [0.116, 0.120, 0.126, 0.133, 0.146, 0.160, 0.169, 0.173]
    r_outs = [0.0185, 0.0265, 0.0305, 0.0305, 0.0252, 0.0230, 0.0224, 0.0210]
    r_ins  = [0.0156, 0.0226, 0.0262, 0.0262, 0.0212, 0.0194, 0.0190, 0.0184]
    bm_solid_arc_wall(
        bm,
        lambda z, i: r_ins[i],
        lambda z, i: r_outs[i],
        z_samp,
        arc_s,
        arc_e,
        segs=32,
        mat_out=M_PRI,
        mat_in=M_ACC,
        mat_rim=M_SEC,
    )
    # Sculpted bronze outer tsuba rim flange accent hugging the flared hand-guard lip
    bm_add_torus(bm, 0.0301, 0.0015, major_segs=30, minor_segs=10, center=(0, 0, 0.1295), arc_start=arc_s, arc_end=arc_e, mat_idx=M_SEC)
    # Lower forward mini-tsuba lip on the open side (completing Kanan's iconic stepped split-level guard dish!)
    bm_solid_arc_wall(
        bm,
        lambda z, i: [0.0152, 0.0182, 0.0194, 0.0180][i],
        lambda z, i: [0.0180, 0.0228, 0.0236, 0.0218][i],
        [0.116, 0.119, 0.123, 0.126],
        arc_e,
        arc_s + 2.0 * math.pi,
        segs=20,
        mat_out=M_PRI,
        mat_in=M_ACC,
        mat_rim=M_SEC,
    )
    # 3 recessed structural struts anchoring the upper tsuba shield cleanly to the emitter body
    for deg in (80.0, 148.0, 216.0):
        a = math.radians(deg)
        bm_add_box(bm, (0.0085, 0.0028, 0.014), center=(0.019 * math.cos(a), 0.019 * math.sin(a), 0.148), rot=(0, 0, a), bevel=0.0005, segs=1, mat_idx=M_SEC)

    return bm, "kanan_rebel", {"BladeOrigin": ((0.0, 0.0, 0.160), (0.0, 0.0, 0.0))}


def build_emitter_ahsoka_fluted():
    """Fulcrum Curved Shroud (Ahsoka): sleek slanted oval shroud + twin angled diamond side vents."""
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0175, z_top=0.090, mat_base=M_PRI)

    # Sleek tapered collar transitioning smoothly to gentle oval
    bm_lathe(
        bm,
        [(0.0175, 0.090), (0.0182, 0.094), (0.0178, 0.106), (0.0188, 0.112)],
        segs=40,
        mat_per_seg=[M_PRI, M_SEC, M_PRI],
    )

    # Sweeping organic slanted curved oval emitter shroud
    def z_curve(a):
        return 0.152 - 0.020 * math.cos(a) + 0.005 * math.cos(2.0 * a)

    bm_slanted_shroud(
        bm, r_out=0.0188, r_in=0.0156, z_bot=0.110, z_top_fn=z_curve,
        segs=44, bevel=0.0009, mat_out=M_PRI, mat_in=M_ACC, mat_rim=M_SEC, oval_top=(0.98, 1.07),
    )

    # Refined layered inner bezel & plasma aperture
    bm_lathe(
        bm,
        [(0.0152, 0.110), (0.0152, 0.142), (0.0138, 0.148), (0.0124, 0.148)],
        segs=36,
        mat_per_seg=[M_ACC, M_SEC, M_SEC],
    )
    add_emitter_aperture_well(bm, z_rim=0.148, z_floor=0.128, r_well=0.0105, r_lip=0.0124, mat_lip=M_SEC, mat_well=M_ACC)

    # Twin angled diamond side vents on ±Y flanks with layered trim frames
    for sy in (-1.0, 1.0):
        for off_x, off_z in ((-0.004, 0.130), (0.0045, 0.122)):
            bm_add_box(bm, (0.0068, 0.0028, 0.0068), center=(off_x, sy * 0.0195, off_z), rot=(0, math.pi * 0.25, 0), bevel=0.0005, segs=1, mat_idx=M_SEC)
            bm_add_box(bm, (0.0042, 0.0032, 0.0042), center=(off_x, sy * 0.0198, off_z), rot=(0, math.pi * 0.25, 0), bevel=0.0003, segs=1, mat_idx=M_ACC)

    return bm, "ahsoka_fulcrum", {"BladeOrigin": ((0.0, 0.0, 0.152), (0.0, 0.0, 0.0))}


def build_emitter_sentinel_temple():
    """Temple Guard Crest: ornate twin-wing gilded shroud + stepped bronze crown + crystal slits."""
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0178, z_top=0.090, mat_base=M_PRI)

    # Stepped gilded Temple collar & inner octagonal-stepped crown
    bm_lathe(
        bm,
        [
            (0.0178, 0.090), (0.0194, 0.093), (0.0194, 0.101),
            (0.0176, 0.103), (0.0176, 0.114), (0.0190, 0.117),
            (0.0170, 0.122), (0.0170, 0.156), (0.0184, 0.159),
            (0.0184, 0.165), (0.0154, 0.167),
        ],
        segs=40,
        mat_per_seg=[M_SEC, M_SEC, M_ACC, M_PRI, M_SEC, M_PRI, M_PRI, M_SEC, M_SEC, M_SEC],
    )
    add_emitter_aperture_well(bm, z_rim=0.167, z_floor=0.145, r_well=0.0112, r_lip=0.0154, mat_lip=M_SEC, mat_well=M_ACC)

    # Ornate beveled TWIN-WING GILDED TEMPLE GUARD SHROUD along ±X
    for sx in (-1.0, 1.0):
        # Sweeping sculpted bronze wing frame + inlaid ivory-alloy armor core
        pts = [
            (sx * 0.0178, 0.0, 0.112),
            (sx * 0.0235, 0.0, 0.132),
            (sx * 0.0260, 0.0, 0.156),
            (sx * 0.0215, 0.0, 0.175),
        ]
        bm_add_tube_curve(bm, pts, radius=0.0024, segs=12, mat_idx=M_SEC, cap_ends=True)
        # Wing web blade plate
        bm_add_box(bm, (0.0095, 0.0125, 0.044), center=(sx * 0.0202, 0.0, 0.144), rot=(0, -sx * 0.14, 0), bevel=0.0012, segs=2, mat_idx=M_PRI)
        bm_add_box(bm, (0.0065, 0.0142, 0.016), center=(sx * 0.0222, 0.0, 0.166), rot=(0, sx * 0.24, 0), bevel=0.0010, segs=2, mat_idx=M_SEC)
        # Wing filigree cross-bars
        for zf in (0.128, 0.146):
            bm_add_box(bm, (0.011, 0.0145, 0.0028), center=(sx * 0.0205, 0.0, zf), bevel=0.0005, segs=1, mat_idx=M_SEC)

    # Recessed luminous golden kyber crystal slits on ±Y
    for sy in (-1.0, 1.0):
        bm_add_box(bm, (0.0085, 0.0036, 0.026), center=(0.0, sy * 0.0175, 0.138), bevel=0.0007, segs=1, mat_idx=M_SEC)
        bm_add_box(bm, (0.0032, 0.0024, 0.020), center=(0.0, sy * 0.0188, 0.138), bevel=0.0003, segs=1, mat_idx=M_EMI)

    return bm, "temple_gold", {"BladeOrigin": ((0.0, 0.0, 0.158), (0.0, 0.0, 0.0))}


def build_emitter_high_republic():
    """High Republic Cross-Vane: flared curved filigree cross-vanes + fluted gold crown arches + kyber vents."""
    bm = bmesh.new()
    add_emitter_mating_base(bm, r_top=0.0178, z_top=0.090, mat_base=M_PRI)

    # Fluted chalice lower neck + upper crystal chamber emitter body
    bm_add_fluted_barrel(bm, r_outer=0.0186, r_groove=0.0162, z0=0.090, z1=0.122, num_flutes=10, mat_ridge=M_SEC, mat_groove=M_PRI, bevel=0.0006)
    bm_lathe(
        bm,
        [
            (0.0178, 0.121), (0.0196, 0.124), (0.0196, 0.132),
            (0.0168, 0.136), (0.0168, 0.156), (0.0192, 0.161),
            (0.0192, 0.168), (0.0156, 0.171),
        ],
        segs=40,
        mat_per_seg=[M_SEC, M_SEC, M_PRI, M_PRI, M_SEC, M_SEC, M_SEC],
    )
    add_emitter_aperture_well(bm, z_rim=0.171, z_floor=0.148, r_well=0.0112, r_lip=0.0156, mat_lip=M_SEC, mat_well=M_ACC)

    # Elegant FLARED TWIN CURVED FILIGREE CROSS-VANES (High Republic aesthetic!)
    for sx in (-1.0, 1.0):
        # Upper sweeping gold arch vane
        upper_pts = [
            (sx * 0.0175, 0.0, 0.130),
            (sx * 0.0285, 0.0, 0.135),
            (sx * 0.0395, 0.0, 0.146),
            (sx * 0.0425, 0.0, 0.158),
            (sx * 0.0365, 0.0, 0.164),
        ]
        # Lower counter-curve gold filigree brace
        lower_pts = [
            (sx * 0.0180, 0.0, 0.122),
            (sx * 0.0310, 0.0, 0.128),
            (sx * 0.0410, 0.0, 0.145),
        ]
        bm_add_tube_curve(bm, upper_pts, radius=0.0023, segs=12, mat_idx=M_SEC, cap_ends=True)
        bm_add_tube_curve(bm, lower_pts, radius=0.0017, segs=10, mat_idx=M_SEC, cap_ends=True)
        # Sculpted pierced vane web plate between arches
        bm_add_box(bm, (0.018, 0.0038, 0.011), center=(sx * 0.028, 0.0, 0.138), rot=(0, -sx * 0.36, 0), bevel=0.0008, segs=2, mat_idx=M_PRI)

    # 4 Fluted gold cathedral crown arches curving around the top emitter rim up to Z = 0.180
    for i in range(4):
        a = i * (math.pi * 0.5) + math.pi * 0.25
        ca, sa = math.cos(a), math.sin(a)
        arch_pts = [
            (0.0182 * ca, 0.0182 * sa, 0.156),
            (0.0210 * ca, 0.0210 * sa, 0.168),
            (0.0186 * ca, 0.0186 * sa, 0.178),
            (0.0156 * ca, 0.0156 * sa, 0.175),
        ]
        bm_add_tube_curve(bm, arch_pts, radius=0.0017, segs=10, mat_idx=M_SEC, cap_ends=True)

    # Luminous recessed kyber peep-vents on ±Y
    for sy in (-1.0, 1.0):
        bm_add_box(bm, (0.0075, 0.0032, 0.018), center=(0.0, sy * 0.0172, 0.146), bevel=0.0006, segs=1, mat_idx=M_SEC)
        bm_add_box(bm, (0.0034, 0.0024, 0.013), center=(0.0, sy * 0.0182, 0.146), bevel=0.0003, segs=1, mat_idx=M_EMI)

    return bm, "temple_gold", {"BladeOrigin": ((0.0, 0.0, 0.164), (0.0, 0.0, 0.0))}


# ===========================================================================
# 8 SWITCHES (Z in [+0.025, +0.085], flush collars at both ends R = 0.0175 m)
# ===========================================================================

def build_switch_graflex_clamp():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0175, mat_bot=M_PRI, mat_top=M_PRI)

    # Core barrel + wrap-around Graflex clamp collar
    bm_lathe(
        bm,
        [
            (0.0175, 0.0295), (0.0168, 0.0315), (0.0168, 0.0355),
            (0.0189, 0.0365), (0.0189, 0.0725),
            (0.0168, 0.0735), (0.0168, 0.0785), (0.0175, 0.0805),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_ACC, M_PRI, M_PRI, M_ACC, M_ACC, M_PRI],
    )
    # Iconic side rectangular Graflex clamp box on +X
    bm_add_box(bm, (0.0095, 0.0162, 0.0385), center=(0.0205, 0.0, 0.0545), bevel=0.0010, segs=2, mat_idx=M_PRI)
    # Recessed dark tray + sculpted gold circuit-board card strip (10 tiny gold pads!)
    bm_add_box(bm, (0.0022, 0.0112, 0.0325), center=(0.0248, 0.0, 0.0545), bevel=0.0003, segs=1, mat_idx=M_ACC)
    for ci in range(9):
        zc = 0.0410 + ci * 0.00335
        bm_add_box(bm, (0.0018, 0.0086, 0.0018), center=(0.0256, 0.0, zc), bevel=0.0002, segs=1, mat_idx=M_SEC)
    # Hinged beveled clamp tension lever on -Y flank of clamp box
    bm_add_box(bm, (0.0046, 0.0042, 0.0185), center=(0.0205, -0.0098, 0.0545), rot=(0.14, 0, 0), bevel=0.0006, segs=2, mat_idx=M_SEC)
    # Bold side thumb activator stud on -Y
    bm_add_cyl(bm, 0.0046, 0.0052, segs=20, bevel=0.0007, center=(0.0, -0.0195, 0.0545), rot=(math.pi * 0.5, 0, 0), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0028, 0.0026, segs=18, bevel=0.0005, center=(0.0, -0.0222, 0.0545), rot=(math.pi * 0.5, 0, 0), mat_idx=M_PRI)
    return bm, "chrome"


def build_switch_obiwan_clamp():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0174, mat_bot=M_PRI, mat_top=M_PRI)

    # Lower knurled collar ring (24 fine teeth) + central stepped barrel
    bm_add_gear_ring(bm, r_root=0.0172, r_tip=0.0188, z0=0.0285, z1=0.0385, num_teeth=24, duty=0.48, bevel=0.0004, mat_idx=M_PRI, mat_valley=M_ACC)
    bm_lathe(
        bm,
        [
            (0.0174, 0.0385), (0.0182, 0.040), (0.0182, 0.053),
            (0.0164, 0.054), (0.0164, 0.0575),
            (0.0184, 0.0585), (0.0184, 0.078), (0.0175, 0.0805),
        ],
        segs=40,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI],
    )
    # Chamfered vertical activation clamp box on +X with inlaid gold circuit matrix plate
    bm_add_box(bm, (0.0092, 0.0152, 0.0410), center=(0.0202, 0.0, 0.0565), bevel=0.0011, segs=2, mat_idx=M_PRI)
    bm_add_box(bm, (0.0020, 0.0108, 0.0345), center=(0.0244, 0.0, 0.0565), bevel=0.0003, segs=1, mat_idx=M_ACC)
    # 2x7 textured gold circuit matrix pads
    for row in range(7):
        zr = 0.0430 + row * 0.0044
        for col_y in (-0.0026, 0.0026):
            bm_add_box(bm, (0.0018, 0.0038, 0.0026), center=(0.0252, col_y, zr), bevel=0.0002, segs=1, mat_idx=M_SEC)
    # Twin copper/red dome studs on -Y (iconic Ep. III Obi-Wan activation buttons!)
    for zb in (0.045, 0.068):
        bm_add_cyl(bm, 0.0044, 0.0048, segs=20, bevel=0.0007, center=(0.0, -0.0192, zb), rot=(math.pi * 0.5, 0, 0), mat_idx=M_SEC)
        bm_add_cyl(bm, 0.0024, 0.0024, segs=16, bevel=0.0006, center=(0.0, -0.0218, zb), rot=(math.pi * 0.5, 0, 0), mat_idx=M_EMI)
    return bm, "copper_hero"


def build_switch_luke_control():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0175, mat_bot=M_PRI, mat_top=M_PRI)

    # Classic ROTJ tri-ring stepped clamp body
    bm_lathe(
        bm,
        [
            (0.0175, 0.0295), (0.0188, 0.031), (0.0188, 0.0355), (0.0166, 0.0365),
            (0.0184, 0.0385), (0.0184, 0.0715),
            (0.0166, 0.0735), (0.0188, 0.0745), (0.0188, 0.0790), (0.0175, 0.0805),
        ],
        segs=40,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_PRI, M_PRI, M_ACC, M_PRI, M_PRI, M_PRI],
    )
    # Iconic ROTJ beveled side activation box on +X
    bm_add_box(bm, (0.0108, 0.0168, 0.0405), center=(0.0206, 0.0, 0.055), bevel=0.0012, segs=2, mat_idx=M_PRI)
    # Recessed dark bevel & sculpted brass slide plate on +X outer spine
    bm_add_box(bm, (0.0022, 0.0114, 0.0330), center=(0.0255, 0.0, 0.055), bevel=0.0003, segs=1, mat_idx=M_ACC)
    bm_add_box(bm, (0.0024, 0.0078, 0.0290), center=(0.0262, 0.0, 0.055), bevel=0.0004, segs=1, mat_idx=M_SEC)

    # DUAL RECESSED GLOWING TRIANGULAR INDICATOR ARROWS on the front (-Y) face of the control box!
    bm_add_box(bm, (0.0068, 0.0018, 0.0280), center=(0.0216, -0.0082, 0.055), bevel=0.0003, segs=1, mat_idx=M_ACC)
    for z_tri, flip in ((0.0625, 1.0), (0.0475, -1.0)):
        # Crisp 3D triangular emissive prism pointing up / down
        tmp = bmesh.new()
        bm_add_cyl(tmp, 0.0036, 0.0020, segs=3, bevel=0.0002, center=(0, 0, 0), mat_idx=M_EMI)
        rot_t = (math.pi * 0.5, 0.0 if flip > 0 else math.pi, 0.0)
        xform = Matrix.Translation(Vector((0.0218, -0.0090, z_tri))) @ Euler(rot_t, "XYZ").to_matrix().to_4x4()
        bmesh.ops.transform(tmp, matrix=xform, verts=tmp.verts)
        _merge_bm(bm, tmp)
        tmp.free()
        # Subtle brass micro-frame around indicator arrow
        bm_add_box(bm, (0.0064, 0.0012, 0.0010), center=(0.0218, -0.0088, z_tri - flip * 0.0044), bevel=0.0002, segs=1, mat_idx=M_SEC)
    return bm, "copper_hero"


def build_switch_mace_gold_band():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0176, mat_bot=M_PRI, mat_top=M_PRI)

    # Sculpted wide chamfered electrum-gold band with 5 fluted horizontal ribs
    prof = [(0.0176, 0.0295), (0.0192, 0.032)]
    mats = [M_SEC]
    for i in range(5):
        zb = 0.034 + i * 0.0088
        prof.extend([
            (0.0192, zb), (0.0176, zb + 0.0012), (0.0176, zb + 0.0030),
            (0.0194, zb + 0.0042), (0.0194, zb + 0.0080),
        ])
        mats.extend([M_SEC, M_ACC, M_ACC, M_SEC, M_SEC])
    prof.extend([(0.0176, 0.0805)])
    mats.append(M_SEC)
    bm_lathe(bm, prof, segs=44, mat_per_seg=mats)

    # Recessed matte-black switch plate with beveled electrum frame + twin metallic activator buttons on +X
    bm_add_box(bm, (0.0064, 0.0148, 0.0365), center=(0.0194, 0.0, 0.055), bevel=0.0010, segs=2, mat_idx=M_SEC)
    bm_add_box(bm, (0.0032, 0.0108, 0.0305), center=(0.0218, 0.0, 0.055), bevel=0.0004, segs=1, mat_idx=M_ACC)
    for zb in (0.047, 0.063):
        bm_add_cyl(bm, 0.0036, 0.0034, segs=20, bevel=0.0006, center=(0.0235, 0.0, zb), rot=(0, math.pi * 0.5, 0), mat_idx=M_PRI)
        bm_add_torus(bm, 0.0038, 0.0006, major_segs=20, minor_segs=8, center=(0.0232, 0.0, zb), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
    # Subtle royal-violet status micro-slit on -Y
    bm_add_box(bm, (0.0052, 0.0032, 0.012), center=(0.0, -0.0192, 0.055), bevel=0.0005, segs=1, mat_idx=M_SEC)
    bm_add_box(bm, (0.0020, 0.0018, 0.0075), center=(0.0, -0.0204, 0.055), bevel=0.0002, segs=1, mat_idx=M_EMI)
    return bm, "mace_electrum"


def build_switch_rey_twist_gear():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0176, mat_bot=M_PRI, mat_top=M_PRI)

    # Industrial dark iron barrel with recessed groove tracks
    bm_lathe(
        bm,
        [
            (0.0176, 0.0295), (0.0188, 0.032), (0.0188, 0.039),
            (0.0164, 0.0405), (0.0164, 0.0695),
            (0.0188, 0.071), (0.0188, 0.078), (0.0176, 0.0805),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI],
    )
    # Knurled rotating 18-tooth gear switch ring (Z = 0.042 .. 0.068)
    bm_add_gear_ring(bm, r_root=0.0174, r_tip=0.0206, z0=0.042, z1=0.068, num_teeth=18, duty=0.45, bevel=0.0007, mat_idx=M_PRI, mat_valley=M_ACC)
    # Brass beveled retaining trim rings above & below twist gear
    for zt in (0.0412, 0.0688):
        bm_add_torus(bm, 0.0190, 0.0009, major_segs=36, minor_segs=10, center=(0, 0, zt), mat_idx=M_SEC)
    # Beveled notch gate on -Y with warm amber indicator slit
    bm_add_box(bm, (0.0110, 0.0065, 0.022), center=(0.0, -0.0195, 0.055), bevel=0.0009, segs=2, mat_idx=M_PRI)
    bm_add_box(bm, (0.0052, 0.0032, 0.015), center=(0.0, -0.0220, 0.055), bevel=0.0004, segs=1, mat_idx=M_ACC)
    bm_add_box(bm, (0.0022, 0.0018, 0.0095), center=(0.0, -0.0230, 0.055), bevel=0.0002, segs=1, mat_idx=M_EMI)
    # Twin industrial hex bolts in counterbored bosses on ±X
    for sx in (-1.0, 1.0):
        bm_add_cyl(bm, 0.0044, 0.0040, segs=18, bevel=0.0005, center=(sx * 0.0196, 0.0, 0.055), rot=(0, math.pi * 0.5, 0), mat_idx=M_ACC)
        bm_add_cyl(bm, 0.0030, 0.0036, segs=6, bevel=0.0004, center=(sx * 0.0214, 0.0, 0.055), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
    return bm, "rey_scavenger"


def build_switch_kylo_vented():
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0176, mat_bot=M_PRI, mat_top=M_PRI)

    # Raw welded dark iron switch housing
    bm_lathe(
        bm,
        [
            (0.0176, 0.0295), (0.0188, 0.032), (0.0188, 0.044),
            (0.0174, 0.0455), (0.0174, 0.068),
            (0.0192, 0.070), (0.0192, 0.079), (0.0176, 0.0805),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_PRI, M_PRI, M_PRI, M_PRI],
    )
    # Recessed rectangular toggle guard on +X (U-shaped welded cage + dark crimson toggle!)
    bm_add_box(bm, (0.0072, 0.0148, 0.034), center=(0.0198, 0.0, 0.056), bevel=0.0010, segs=2, mat_idx=M_PRI)
    bm_add_box(bm, (0.0038, 0.0096, 0.026), center=(0.0222, 0.0, 0.056), bevel=0.0004, segs=1, mat_idx=M_ACC)
    # Toggle lever + tiny crimson activation slit
    bm_add_box(bm, (0.0046, 0.0052, 0.012), center=(0.0238, 0.0, 0.059), rot=(0, 0.24, 0), bevel=0.0005, segs=1, mat_idx=M_SEC)
    bm_add_box(bm, (0.0018, 0.0050, 0.0042), center=(0.0242, 0.0, 0.048), bevel=0.0002, segs=1, mat_idx=M_EMI)

    # Riveted side vent plates on -X and +Y
    for ang in (math.pi, math.pi * 0.5):
        px, py = 0.0188 * math.cos(ang), 0.0188 * math.sin(ang)
        bm_add_box(bm, (0.0036, 0.0135, 0.030), center=(px, py, 0.056), rot=(0, 0, ang), bevel=0.0006, segs=1, mat_idx=M_PRI)
        for vz in (0.048, 0.056, 0.064):
            bm_add_box(bm, (0.0018, 0.0092, 0.0024), center=(px * 1.07, py * 1.07, vz), rot=(0, 0, ang), bevel=0.0002, segs=1, mat_idx=M_ACC)
        for rz in (0.044, 0.068):
            bm_add_cyl(bm, 0.0012, 0.0024, segs=10, bevel=0.0002, center=(px * 1.08, py * 1.08, rz), rot=(0, math.pi * 0.5, ang), mat_idx=M_SEC)

    # SIDE BRAIDED RED CONDUIT FEED (Saber_Wire) aligning DIRECTLY to (0.0, -0.0195, 0.085) into emitter_kylo_crossguard!
    bm_add_box(bm, (0.0092, 0.0076, 0.0095), center=(0.0, -0.0192, 0.040), bevel=0.0010, segs=2, mat_idx=M_SEC)
    wire_pts = [
        (0.0, -0.0190, 0.040),
        (0.0, -0.0235, 0.050),
        (0.0, -0.0240, 0.064),
        (0.0, -0.0218, 0.076),
        (0.0, -0.0195, 0.0846),
    ]
    bm_add_tube_curve(bm, wire_pts, radius=0.0024, segs=10, mat_idx=M_WIR, braid_strands=3, braid_twist=4.2, cap_ends=True)
    # 2 steel hose-clamp saddle collars
    bm_add_cyl(bm, 0.0034, 0.0036, segs=16, bevel=0.0004, center=(0.0, -0.0240, 0.060), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0033, 0.0032, segs=16, bevel=0.0004, center=(0.0, -0.0205, 0.081), mat_idx=M_SEC)
    return bm, "kylo_forged"


def build_switch_kanan_emitter_lock():
    """Rebel Bayonet Lock (Kanan Jarrus): iconic two-piece twist-lock coupling ring + twin brass latches + cyan pin."""
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0175, mat_bot=M_PRI, mat_top=M_PRI)

    # Lower brushed silver half -> stepped split bayonet coupling seam at Z = 0.055 -> upper bronze/steel lock ring
    bm_lathe(
        bm,
        [
            (0.0175, 0.0295), (0.0186, 0.032), (0.0186, 0.0505),
            (0.0196, 0.052), (0.0196, 0.0545),
            # Deep split bayonet coupling groove
            (0.0156, 0.0555), (0.0156, 0.0585),
            # Upper twist-lock collar
            (0.0194, 0.0595), (0.0194, 0.0665),
            (0.0182, 0.0685), (0.0182, 0.0785), (0.0175, 0.0805),
        ],
        segs=40,
        mat_per_seg=[
            M_PRI, M_PRI, M_SEC, M_SEC,
            M_ACC, M_ACC,
            M_SEC, M_SEC, M_PRI, M_PRI, M_PRI,
        ],
    )
    # 4 bayonet interlock cam lugs bridging the twist-lock seam
    for i in range(4):
        a = i * (math.pi * 0.5) + math.pi * 0.25
        bm_add_box(bm, (0.0038, 0.0068, 0.0065), center=(0.0184 * math.cos(a), 0.0184 * math.sin(a), 0.057), rot=(0, 0, a), bevel=0.0005, segs=1, mat_idx=M_SEC)

    # Twin brass detent latches at +X and -Y + crisp cyan status pin
    bm_add_box(bm, (0.0056, 0.0105, 0.024), center=(0.0198, 0.0, 0.057), bevel=0.0009, segs=2, mat_idx=M_SEC)
    bm_add_box(bm, (0.0024, 0.0064, 0.015), center=(0.0222, 0.0, 0.057), bevel=0.0004, segs=1, mat_idx=M_PRI)
    bm_add_box(bm, (0.0095, 0.0052, 0.016), center=(0.0, -0.0196, 0.044), bevel=0.0008, segs=2, mat_idx=M_SEC)
    # Crisp cyan Jedi status pin on -Y upper collar
    bm_add_cyl(bm, 0.0032, 0.0036, segs=18, bevel=0.0005, center=(0.0, -0.0188, 0.071), rot=(math.pi * 0.5, 0, 0), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0018, 0.0022, segs=16, bevel=0.0004, center=(0.0, -0.0204, 0.071), rot=(math.pi * 0.5, 0, 0), mat_idx=M_EMI)
    return bm, "kanan_rebel"


def build_switch_consular_plate():
    """Consular Contoured Plate: ergonomic low-profile curved activation bezel + bronze inlay trim."""
    bm = bmesh.new()
    add_switch_mating_collars(bm, r_mid=0.0174, mat_bot=M_PRI, mat_top=M_PRI)

    # Gently waisted ergonomic contoured barrel with gold accent rings
    bm_lathe(
        bm,
        [
            (0.0174, 0.0295), (0.0184, 0.033), (0.0176, 0.042),
            (0.0169, 0.055), (0.0176, 0.068),
            (0.0184, 0.077), (0.0174, 0.0805),
        ],
        segs=40,
        mat_per_seg=[M_SEC, M_PRI, M_PRI, M_PRI, M_PRI, M_SEC],
    )
    # Contoured curved activation bezel wrapping +X/-Y
    bm_solid_arc_wall(
        bm,
        lambda z, i: 0.0164,
        lambda z, i: [0.0196, 0.0206, 0.0206, 0.0196][i],
        [0.036, 0.042, 0.068, 0.074],
        math.radians(-42.0),
        math.radians(32.0),
        segs=18,
        mat_out=M_SEC,
        mat_in=M_ACC,
        mat_rim=M_SEC,
    )
    # Inner dark contoured touch plate & twin tactile metallic ridge bars
    bm_solid_arc_wall(
        bm,
        lambda z, i: 0.0192,
        lambda z, i: 0.0212,
        [0.040, 0.070],
        math.radians(-32.0),
        math.radians(22.0),
        segs=14,
        mat_out=M_ACC,
        mat_in=M_ACC,
        mat_rim=M_ACC,
    )
    for zb in (0.049, 0.061):
        bm_add_torus(bm, 0.0212, 0.0012, major_segs=14, minor_segs=8, center=(0, 0, zb), arc_start=math.radians(-26.0), arc_end=math.radians(16.0), mat_idx=M_PRI)
    # Subtle activation status pip
    ang_p = math.radians(-5.0)
    bm_add_cyl(bm, 0.0019, 0.0022, segs=16, bevel=0.0004, center=(0.0212 * math.cos(ang_p), 0.0212 * math.sin(ang_p), 0.055), rot=(0, math.pi * 0.5, ang_p), mat_idx=M_EMI)
    return bm, "temple_gold"


# ===========================================================================
# 8 SLEEVES / GRIPS (Z in [-0.095, +0.025], flush collars R = 0.0175 m)
# ===========================================================================

def build_sleeve_t_track_grips():
    """7x Black T-Track Grips (Anakin/Classic): machined chrome barrel + 7 true T-section rubber fins + rivets."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0170, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0065)

    # Core polished chrome barrel with fine turned upper/lower trim grooves
    bm_lathe(
        bm,
        [
            (0.0170, -0.0885), (0.0174, -0.0875), (0.0174, 0.0175), (0.0170, 0.0185),
        ],
        segs=40,
        mat_idx=M_PRI,
    )
    # 7 sculpted beveled T-profile rubber traction fins (exact windshield-wiper T-section!)
    for i in range(7):
        a = (i / 7.0) * 2.0 * math.pi
        tmp = bmesh.new()
        # Base stem of T-track
        bm_add_box(tmp, (0.0030, 0.0028, 0.098), center=(0.0178, 0.0, -0.035), bevel=0.0004, segs=1, mat_idx=M_GRP)
        # Wide proud top crossbar of T-track (reaching R = 0.0204 m!) with tapered ends
        bm_add_box(tmp, (0.0022, 0.0056, 0.092), center=(0.0194, 0.0, -0.035), bevel=0.0006, segs=2, mat_idx=M_GRP)
        # Angled end ramps at bottom & top of each T-track
        bm_add_box(tmp, (0.0028, 0.0052, 0.0055), center=(0.0185, 0.0, -0.083), rot=(0, -0.45, 0), bevel=0.0005, segs=1, mat_idx=M_GRP)
        bm_add_box(tmp, (0.0028, 0.0052, 0.0055), center=(0.0185, 0.0, +0.013), rot=(0, +0.45, 0), bevel=0.0005, segs=1, mat_idx=M_GRP)
        # Tiny chrome retaining rivet pinning the lower end of every T-track!
        bm_add_cyl(tmp, 0.0013, 0.0020, segs=12, bevel=0.0003, center=(0.0202, 0.0, -0.079), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
        bmesh.ops.transform(tmp, matrix=Matrix.Rotation(a, 4, "Z"), verts=tmp.verts)
        _merge_bm(bm, tmp)
        tmp.free()
    return bm, "chrome"


def build_sleeve_grenade_ribbed():
    """Machined Grenade Grooves (Obi-Wan / Luke): 8 deeply lathe-turned beveled horizontal cooling ribs."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0172, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0075)

    # 8 deeply turned beveled ribs spanning Z = -0.0875 .. +0.0175
    prof = [(0.0172, -0.0875), (0.0184, -0.0860), (0.0184, -0.0835)]
    mats = [M_SEC, M_SEC]
    z = -0.0835
    step = 0.098 / 8.0  # 0.01225 m per rib cycle
    for i in range(8):
        # Deep dark valley (Saber_Grip) -> beveled proud machined metal rib (Saber_Primary)
        prof.extend([
            (0.0156, z + 0.0010),
            (0.0156, z + 0.0044),
            (0.0196, z + 0.0058),
            (0.0196, z + 0.0108),
        ])
        mats.extend([M_GRP, M_GRP, M_PRI, M_PRI])
        z += step
    prof.extend([(0.0156, z + 0.0010), (0.0156, z + 0.0032), (0.0184, z + 0.0044), (0.0172, 0.0175)])
    mats.extend([M_GRP, M_GRP, M_SEC, M_SEC])
    bm_lathe(bm, prof, segs=44, mat_per_seg=mats)

    # Subtle machined longitudinal grip-check flutes cutting cleanly across the 8 grenade ribs (classic Ep. III/IV grenade detail!)
    for i in range(12):
        a = (i / 12.0) * 2.0 * math.pi
        bm_add_box(bm, (0.0016, 0.0015, 0.096), center=(0.0192 * math.cos(a), 0.0192 * math.sin(a), -0.035), rot=(0, 0, a), bevel=0.0002, segs=1, mat_idx=M_ACC)
    return bm, "copper_hero"


def build_sleeve_mace_rubber_bars():
    """Electrum Fluted Bars (Mace Windu): 8 sculpted black comfort-grip bars framed by twin electrum gold collars."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0174, mat_bot=M_SEC, mat_top=M_SEC, collar_h=0.0060)

    # Twin fluted electrum-gold decorative end collars + polished chrome core barrel
    bm_lathe(
        bm,
        [
            (0.0174, -0.0890), (0.0190, -0.0875), (0.0190, -0.0785), (0.0176, -0.0770),
            (0.0176, +0.0070),
            (0.0190, +0.0085), (0.0190, +0.0175), (0.0174, +0.0190),
        ],
        segs=44,
        mat_per_seg=[M_SEC, M_SEC, M_SEC, M_PRI, M_SEC, M_SEC, M_SEC],
    )
    # Decorative delicate gold micro-rings bordering the grip bars
    for z_ring in (-0.0762, 0.0062):
        bm_add_torus(bm, 0.0185, 0.0011, major_segs=40, minor_segs=10, center=(0, 0, z_ring), mat_idx=M_SEC)

    # 8 sculpted pillowed recessed black comfort-grip bars + gold retaining rivets
    for i in range(8):
        a = (i / 8.0) * 2.0 * math.pi
        tmp = bmesh.new()
        bm_add_box(tmp, (0.0038, 0.0084, 0.079), center=(0.0180, 0.0, -0.035), bevel=0.0014, segs=2, mat_idx=M_GRP)
        # Polished chrome side divider rail
        a_mid = (math.pi / 8.0)
        bmesh.ops.transform(tmp, matrix=Matrix.Rotation(a, 4, "Z"), verts=tmp.verts)
        _merge_bm(bm, tmp)
        tmp.free()

        # Electrum divider flute & end rivets between grip bars
        am = a + math.pi / 8.0
        bm_add_box(bm, (0.0024, 0.0022, 0.080), center=(0.0181 * math.cos(am), 0.0181 * math.sin(am), -0.035), rot=(0, 0, am), bevel=0.0004, segs=1, mat_idx=M_SEC)
        for zr in (-0.083, 0.013):
            bm_add_cyl(bm, 0.0013, 0.0020, segs=12, bevel=0.0003, center=(0.0192 * math.cos(a), 0.0192 * math.sin(a), zr), rot=(0, math.pi * 0.5, a), mat_idx=M_PRI)
    return bm, "mace_electrum"


def build_sleeve_rey_cloth_wrap():
    """Jakku Linen Cloth Wrap (Rey Skywalker): overlapping sculpted diagonal woven cloth bandage strips."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0166, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0070)

    # Weathered dark iron core barrel + subtle stepped end-collar lips
    bm_lathe(
        bm,
        [
            (0.0166, -0.0880), (0.0182, -0.0865), (0.0182, -0.0830), (0.0165, -0.0820),
            (0.0165, +0.0120), (0.0182, +0.0130), (0.0182, +0.0165), (0.0166, +0.0180),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_SEC, M_PRI, M_SEC, M_PRI, M_PRI],
    )
    # Multi-layered helical overlapping woven Jakku linen bandage strips (true 3D overlap & organic wave!)
    bm_add_helical_wrap(
        bm, z0=-0.0835, z1=0.0135, r_core=0.0166, turns=6.8,
        strip_thick=0.0025, segs_per_turn=34, mat_idx=M_GRP, waviness=0.00045, stitch_profile=False, seed=42,
    )
    # Second counter-angled crossing accent wrap band tucked tightly near top & bottom (authentic TROS Rey wrap!)
    bm_add_helical_wrap(
        bm, z0=-0.072, z1=-0.044, r_core=0.0176, turns=-1.4,
        strip_thick=0.0016, segs_per_turn=32, mat_idx=M_GRP, waviness=0.00035, stitch_profile=False, seed=99,
    )
    return bm, "rey_scavenger"


def build_sleeve_kylo_scarred_steel():
    """Scorched Welded Sleeve (Kylo Ren): rugged dark iron tube + asymmetrical beveled ribs + rivets + slotted vents."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0170, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0065)

    # Core forged iron tube with stepped industrial weld seams
    bm_lathe(
        bm,
        [
            (0.0170, -0.0885), (0.0180, -0.086), (0.0180, -0.056),
            (0.0164, -0.055), (0.0164, -0.052),
            (0.0180, -0.051), (0.0180, -0.016),
            (0.0164, -0.015), (0.0164, -0.012),
            (0.0180, -0.011), (0.0180, 0.016), (0.0170, 0.0185),
        ],
        segs=36,
        mat_per_seg=[M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI],
    )
    # 6 heavy asymmetrical beveled longitudinal iron armor ribs + dark slotted grip inlays between them
    rib_specs = [
        (0.0, -0.084, 0.014, 0.0046),
        (1.05, -0.082, 0.012, 0.0054),
        (2.10, -0.085, 0.015, 0.0044),
        (3.14, -0.083, 0.011, 0.0052),
        (4.18, -0.085, 0.014, 0.0048),
        (5.24, -0.080, 0.015, 0.0044),
    ]
    for a, zb, zt, w in rib_specs:
        zc = 0.5 * (zb + zt)
        bm_add_box(bm, (0.0036, w, zt - zb), center=(0.0184 * math.cos(a), 0.0184 * math.sin(a), zc), rot=(0, 0, a), bevel=0.0007, segs=2, mat_idx=M_PRI)
        # Socket-head bolts pinning top & bottom of each armor spline
        for zr in (zb + 0.008, zt - 0.008):
            bm_add_cyl(bm, 0.0014, 0.0022, segs=6, bevel=0.0002, center=(0.0200 * math.cos(a), 0.0200 * math.sin(a), zr), rot=(0, math.pi * 0.5, a), mat_idx=M_SEC)
        # Slotted dark grip inlay panel in the valley between ribs
        am = a + 0.52
        bm_add_box(bm, (0.0026, 0.0056, 0.086), center=(0.0176 * math.cos(am), 0.0176 * math.sin(am), -0.035), rot=(0, 0, am), bevel=0.0005, segs=1, mat_idx=M_GRP)

    # Raised industrial weld-seam ring beads
    for zw in (-0.0535, -0.0135):
        bm_add_torus(bm, 0.0186, 0.0009, major_segs=32, minor_segs=8, center=(0, 0, zw), mat_idx=M_SEC)
    return bm, "kylo_forged"


def build_sleeve_kanan_ridged():
    """Rebel Machined Grip (Kanan Jarrus): 11 ergonomic horizontal grip bands + twin longitudinal metallic rails."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0172, mat_bot=M_PRI, mat_top=M_PRI, collar_h=0.0065)

    # 11 clean segmented ergonomic horizontal grip rings (Saber_Grip + Saber_Accent grooves)
    prof = [(0.0172, -0.0885), (0.0182, -0.0865)]
    mats = [M_SEC]
    z = -0.0850
    step = 0.099 / 11.0
    for i in range(11):
        prof.extend([
            (0.0168, z + 0.0006),
            (0.0168, z + 0.0024),
            (0.0191, z + 0.0034),
            (0.0191, z + 0.0078),
        ])
        mats.extend([M_ACC, M_ACC, M_GRP, M_GRP])
        z += step
    prof.extend([(0.0182, 0.0165), (0.0172, 0.0185)])
    mats.extend([M_SEC, M_SEC])
    bm_lathe(bm, prof, segs=40, mat_per_seg=mats)

    # Twin iconic longitudinal machined metallic side flats / rails on ±X (exact Kanan Jarrus grip!)
    for sx in (-1.0, 1.0):
        bm_add_box(bm, (0.0046, 0.0112, 0.110), center=(sx * 0.0178, 0.0, -0.035), bevel=0.0010, segs=2, mat_idx=M_PRI)
        # Bronze recessed inlay strip running cleanly down each metallic rail
        bm_add_box(bm, (0.0016, 0.0042, 0.094), center=(sx * 0.0199, 0.0, -0.035), bevel=0.0003, segs=1, mat_idx=M_SEC)
        for zr in (-0.083, 0.013):
            bm_add_cyl(bm, 0.0014, 0.0020, segs=12, bevel=0.0003, center=(sx * 0.0202, 0.0, zr), rot=(0, math.pi * 0.5, 0), mat_idx=M_SEC)
    return bm, "kanan_rebel"


def build_sleeve_leather_wrap():
    """Bantha Leather Coil: sculpted overlapping helical stitched saddle-leather wrap + bronze end-ferrules."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0166, mat_bot=M_SEC, mat_top=M_SEC, collar_h=0.0065)

    # Core barrel + sculpted beveled bronze end-ferrules
    bm_lathe(
        bm,
        [
            (0.0166, -0.0885), (0.0188, -0.0870), (0.0188, -0.0815), (0.0166, -0.0805),
            (0.0166, +0.0105), (0.0188, +0.0115), (0.0188, +0.0170), (0.0166, +0.0185),
        ],
        segs=40,
        mat_per_seg=[M_SEC, M_SEC, M_ACC, M_PRI, M_ACC, M_SEC, M_SEC],
    )
    # 6 tiny brass ferrule pins at both collars
    for zf in (-0.0842, 0.0142):
        for i in range(6):
            a = (i / 6.0) * 2.0 * math.pi
            bm_add_cyl(bm, 0.0012, 0.0020, segs=10, bevel=0.0003, center=(0.0190 * math.cos(a), 0.0190 * math.sin(a), zf), rot=(0, math.pi * 0.5, a), mat_idx=M_PRI)

    # 10 plump overlapping stitched Bantha leather coils!
    bm_add_helical_wrap(
        bm, z0=-0.0815, z1=0.0115, r_core=0.0167, turns=9.5,
        strip_thick=0.0028, segs_per_turn=34, mat_idx=M_GRP, waviness=0.00015, stitch_profile=True, seed=77,
    )
    return bm, "leather_bantha"


def build_sleeve_wood_brylark():
    """Brylark Wood Inlay: 6 curved carved hardwood grip staves inside sculpted bronze longitudinal rib cages."""
    bm = bmesh.new()
    add_sleeve_mating_collars(bm, r_inner=0.0168, mat_bot=M_SEC, mat_top=M_SEC, collar_h=0.0065)

    # Ornate bronze end crowns & inner structural tube
    bm_lathe(
        bm,
        [
            (0.0168, -0.0885), (0.0190, -0.0865), (0.0190, -0.0800), (0.0164, -0.0785),
            (0.0164, +0.0085), (0.0190, +0.0100), (0.0190, +0.0165), (0.0168, +0.0185),
        ],
        segs=40,
        mat_per_seg=[M_SEC, M_SEC, M_SEC, M_PRI, M_SEC, M_SEC, M_SEC],
    )
    # 6 sculpted curved Brylark hardwood staves (subtle ergonomic palm swell!) + 6 bronze cage ribs
    for i in range(6):
        a0 = (i / 6.0) * 2.0 * math.pi
        a_span = (2.0 * math.pi) / 6.0
        # Carved wooden stave spanning 46° of each 60° sector
        z_pts = [-0.080, -0.068, -0.035, -0.002, 0.010]
        r_out_pts = [0.0184, 0.0194, 0.0199, 0.0194, 0.0184]
        bm_solid_arc_wall(
            bm,
            lambda z, idx: 0.0162,
            lambda z, idx: r_out_pts[idx],
            z_pts,
            a0 + a_span * 0.11,
            a0 + a_span * 0.89,
            segs=8,
            mat_out=M_GRP,
            mat_in=M_GRP,
            mat_rim=M_GRP,
        )
        # Sculpted bronze longitudinal rib cage separating staves + decorative rivets
        bm_add_box(bm, (0.0040, 0.0032, 0.094), center=(0.0186 * math.cos(a0), 0.0186 * math.sin(a0), -0.035), rot=(0, 0, a0), bevel=0.0007, segs=2, mat_idx=M_SEC)
        for zr in (-0.083, -0.035, 0.013):
            bm_add_cyl(bm, 0.0014, 0.0022, segs=12, bevel=0.0003, center=(0.0200 * math.cos(a0), 0.0200 * math.sin(a0), zr), rot=(0, math.pi * 0.5, a0), mat_idx=M_PRI)
    return bm, "wood_brylark"


# ===========================================================================
# 8 POMMELS (Z in [-0.145, -0.095], flush top collar R = 0.0175 m + male tenon)
# ===========================================================================

def build_pommel_graflex_dring():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0178, mat_collar=M_PRI)

    # Machined stepped endcap with 8 radial acoustic vents + recessed bottom mesh dome
    bm_lathe(
        bm,
        [
            (0.0110, -0.1305), (0.0142, -0.1290), (0.0176, -0.1290),
            (0.0186, -0.1265), (0.0186, -0.1120),
            (0.0172, -0.1105), (0.0172, -0.1065),
            (0.0184, -0.1050), (0.0184, -0.0990), (0.0178, -0.0980),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_ACC, M_PRI, M_PRI, M_ACC, M_ACC, M_PRI, M_PRI, M_PRI],
        cap_bot=True,
    )
    # 8 radial acoustic vent slots around lower skirt
    for i in range(8):
        a = (i / 8.0) * 2.0 * math.pi
        bm_add_box(bm, (0.0026, 0.0038, 0.0095), center=(0.0182 * math.cos(a), 0.0182 * math.sin(a), -0.1195), rot=(0, 0, a), bevel=0.0004, segs=1, mat_idx=M_ACC)
    # Recessed concentric acoustic speaker ring
    bm_add_torus(bm, 0.0085, 0.0009, major_segs=28, minor_segs=8, center=(0, 0, -0.1298), mat_idx=M_SEC)
    # Riveted saddle lug + hinged sculpted metal D-ring loop hanging cleanly to Z = -0.145
    add_dring_assembly(bm, z_mount=-0.1295, drop=0.0125, width=0.019, triangular=False, tilt_deg=18.0, mat_ring=M_SEC, mat_lug=M_ACC)
    return bm, "chrome"


def build_pommel_obiwan_gear_cube():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0175, mat_collar=M_PRI)

    # Stepped upper collar -> 8-spoke toothed cast GEAR-CUBE POMMEL -> recessed acoustic dome
    bm_lathe(
        bm,
        [
            (0.0115, -0.1395), (0.0156, -0.1375), (0.0184, -0.1365),
            (0.0184, -0.1065), (0.0168, -0.1050), (0.0168, -0.1010),
            (0.0178, -0.0995), (0.0175, -0.0980),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_SEC, M_ACC, M_PRI, M_ACC, M_ACC, M_PRI],
        cap_bot=True,
    )
    # 8 bold chamfered radial gear-cube blocks (outer R = 0.0224 m!)
    bm_add_gear_ring(bm, r_root=0.0176, r_tip=0.0224, z0=-0.1365, z1=-0.1105, num_teeth=8, duty=0.48, bevel=0.0012, mat_idx=M_PRI, mat_valley=M_ACC)
    # Bottom acoustic speaker grid ring
    bm_add_torus(bm, 0.0115, 0.0011, major_segs=28, minor_segs=8, center=(0, 0, -0.1388), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0055, 0.0022, segs=20, bevel=0.0005, center=(0, 0, -0.1392), mat_idx=M_ACC)
    # Iconic side Covertec belt-clip wheel on -X
    add_covertec_wheel(bm, (-0.0185, 0.0, -0.114), axis="-X", mat_body=M_PRI, mat_groove=M_ACC, mat_bolt=M_SEC)
    return bm, "copper_hero"


def build_pommel_luke_beveled_cap():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0175, mat_collar=M_PRI)

    # Stepped flared acoustic-grid ROTJ pommel with 8 chamfered cube flutes + triangular D-ring
    bm_lathe(
        bm,
        [
            (0.0112, -0.1325), (0.0168, -0.1310), (0.0205, -0.1290),
            (0.0208, -0.1110), (0.0178, -0.1060),
            (0.0168, -0.1045), (0.0168, -0.1005), (0.0175, -0.0980),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_SEC, M_PRI, M_PRI, M_PRI, M_ACC, M_PRI],
        cap_bot=True,
    )
    bm_add_gear_ring(bm, r_root=0.0182, r_tip=0.0216, z0=-0.1290, z1=-0.1120, num_teeth=8, duty=0.52, bevel=0.0011, mat_idx=M_PRI, mat_valley=M_ACC)
    # Iconic ROTJ triangular belt D-ring
    add_dring_assembly(bm, z_mount=-0.1315, drop=0.0115, width=0.021, triangular=True, tilt_deg=16.0, mat_ring=M_SEC, mat_lug=M_ACC)
    return bm, "copper_hero"


def build_pommel_mace_electrum_cap():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0176, mat_collar=M_PRI)

    # Polished silver transition collar -> 12-flute scalloped electrum-gold pommel -> acoustic grill
    bm_lathe(
        bm,
        [
            (0.0118, -0.1385), (0.0155, -0.1370), (0.0182, -0.1345),
            (0.0182, -0.1305), (0.0176, -0.1295),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_SEC, M_SEC, M_PRI],
        cap_bot=True,
    )
    bm_add_fluted_barrel(
        bm, r_outer=0.0198, r_groove=0.0170, z0=-0.1315, z1=-0.1025,
        num_flutes=12, mat_ridge=M_SEC, mat_groove=M_ACC, bevel=0.0007,
    )
    bm_lathe(bm, [(0.0188, -0.103), (0.0188, -0.099), (0.0176, -0.098)], segs=40, mat_idx=M_PRI)
    # Perforated acoustic ring detail
    bm_add_torus(bm, 0.0115, 0.0010, major_segs=32, minor_segs=8, center=(0, 0, -0.1380), mat_idx=M_SEC)
    # Machined electrum Covertec knob on -X
    add_covertec_wheel(bm, (-0.0184, 0.0, -0.114), axis="-X", mat_body=M_SEC, mat_groove=M_ACC, mat_bolt=M_PRI)
    return bm, "mace_electrum"


def build_pommel_rey_lug_cap():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0176, mat_collar=M_PRI)

    # Heavy chamfered dark iron quarterstaff endcap + slotted collar ring
    bm_lathe(
        bm,
        [
            (0.0120, -0.1400), (0.0174, -0.1385), (0.0190, -0.1355),
            (0.0190, -0.1120), (0.0170, -0.1100), (0.0170, -0.1040),
            (0.0188, -0.1025), (0.0176, -0.0980),
        ],
        segs=36,
        mat_per_seg=[M_ACC, M_PRI, M_PRI, M_PRI, M_SEC, M_ACC, M_PRI],
        cap_bot=True,
    )
    # 4 heavy chamfered quarterstaff armor lugs protruding to R = 0.0220 m
    for i in range(4):
        a = i * (math.pi * 0.5) + math.pi * 0.25
        bm_add_box(bm, (0.0062, 0.0118, 0.025), center=(0.0186 * math.cos(a), 0.0186 * math.sin(a), -0.1245), rot=(0, 0, a), bevel=0.0012, segs=2, mat_idx=M_PRI)
        bm_add_cyl(bm, 0.0016, 0.0024, segs=6, bevel=0.0003, center=(0.0218 * math.cos(a), 0.0218 * math.sin(a), -0.1245), rot=(0, math.pi * 0.5, a), mat_idx=M_SEC)
    # Recessed heavy industrial hex bolt dead-center on bottom cap
    bm_add_torus(bm, 0.0105, 0.0012, major_segs=24, minor_segs=8, center=(0, 0, -0.1398), mat_idx=M_SEC)
    bm_add_cyl(bm, 0.0052, 0.0044, segs=6, bevel=0.0005, center=(0, 0, -0.1412), mat_idx=M_SEC)
    return bm, "rey_scavenger"


def build_pommel_kylo_jagged_vent():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0176, mat_collar=M_PRI)

    # Heavy dark forged iron bolted pommel body + deep recessed exhaust vent core
    bm_lathe(
        bm,
        [
            (0.0100, -0.1360), (0.0142, -0.1395), (0.0184, -0.1395),
            (0.0188, -0.1100), (0.0170, -0.1080), (0.0170, -0.1030),
            (0.0186, -0.1015), (0.0176, -0.0980),
        ],
        segs=36,
        mat_per_seg=[M_ACC, M_ACC, M_PRI, M_PRI, M_ACC, M_ACC, M_PRI],
        cap_bot=True,
    )
    # 6 angular chamfered exhaust blocks stepping downward aggressively to Z = -0.1425
    for i in range(6):
        a = (i / 6.0) * 2.0 * math.pi
        bm_add_box(bm, (0.0062, 0.0086, 0.030), center=(0.0182 * math.cos(a), 0.0182 * math.sin(a), -0.1265), rot=(0, 0, a), bevel=0.0011, segs=2, mat_idx=M_PRI)
        # Tapered lower exhaust tooth tip
        bm_add_box(bm, (0.0048, 0.0066, 0.008), center=(0.0176 * math.cos(a), 0.0176 * math.sin(a), -0.1400), rot=(0, 0, a), bevel=0.0009, segs=1, mat_idx=M_SEC)
        # Upper collar bolt rivet
        bm_add_cyl(bm, 0.0014, 0.0022, segs=6, bevel=0.0002, center=(0.0194 * math.cos(a), 0.0194 * math.sin(a), -0.1015), rot=(0, math.pi * 0.5, a), mat_idx=M_SEC)
    # Subtle ember exhaust ring inside dark vent core
    bm_add_torus(bm, 0.0078, 0.0008, major_segs=24, minor_segs=8, center=(0, 0, -0.1375), mat_idx=M_EMI)
    return bm, "kylo_forged"


def build_pommel_kanan_flat_cap():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0175, mat_collar=M_PRI)

    # Sleek tapered beveled endcap + recessed bayonet latch ring
    bm_lathe(
        bm,
        [
            (0.0095, -0.1335), (0.0145, -0.1325), (0.0156, -0.1305),
            (0.0168, -0.1200), (0.0168, -0.1145),
            # Recessed bronze bayonet latch ring
            (0.0158, -0.1135), (0.0158, -0.1085),
            (0.0182, -0.1070), (0.0182, -0.1005), (0.0175, -0.0980),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_PRI, M_PRI, M_PRI, M_SEC, M_SEC, M_SEC, M_PRI, M_PRI],
        cap_bot=True,
    )
    # 4 recessed detent latch slots around bayonet collar
    for i in range(4):
        a = i * (math.pi * 0.5)
        bm_add_box(bm, (0.0032, 0.0054, 0.0052), center=(0.0174 * math.cos(a), 0.0174 * math.sin(a), -0.111), rot=(0, 0, a), bevel=0.0004, segs=1, mat_idx=M_SEC)
    # Compact Rebel D-ring loop
    add_dring_assembly(bm, z_mount=-0.1328, drop=0.0105, width=0.016, triangular=False, tilt_deg=16.0, mat_ring=M_SEC, mat_lug=M_ACC)
    return bm, "kanan_rebel"


def build_pommel_spiked_crown():
    bm = bmesh.new()
    add_pommel_mating_top(bm, z_body_top=-0.098, r_body=0.0176, mat_collar=M_PRI)

    # Recessed bronze inner acoustic core + gilded collar
    bm_lathe(
        bm,
        [
            (0.0088, -0.1380), (0.0138, -0.1355), (0.0154, -0.1315),
            (0.0162, -0.1120), (0.0186, -0.1075), (0.0186, -0.1000), (0.0176, -0.0980),
        ],
        segs=40,
        mat_per_seg=[M_ACC, M_SEC, M_SEC, M_PRI, M_SEC, M_SEC],
        cap_bot=True,
    )
    # 4-fin beveled Temple ceremonial crown pommel fins tapering down to crisp points at Z = -0.144
    for i in range(4):
        a = i * (math.pi * 0.5)
        ca, sa = math.cos(a), math.sin(a)
        # Main sweeping ceremonial blade fin
        bm_add_box(bm, (0.0068, 0.0044, 0.032), center=(0.0176 * ca, 0.0176 * sa, -0.120), rot=(0, 0, a), bevel=0.0009, segs=2, mat_idx=M_PRI)
        # Tapered gilded lower crown point
        tmp = bmesh.new()
        bm_add_box(tmp, (0.0056, 0.0038, 0.016), center=(0.0156, 0.0, -0.136), rot=(0, 0.24, 0), bevel=0.0008, segs=2, mat_idx=M_SEC)
        bmesh.ops.transform(tmp, matrix=Matrix.Rotation(a, 4, "Z"), verts=tmp.verts)
        _merge_bm(bm, tmp)
        tmp.free()
    # Ceremonial gold end finial sphere/dome inside the 4 crown points
    bm_add_cyl(bm, 0.0072, 0.0055, segs=24, bevel=0.0022, center=(0, 0, -0.1380), mat_idx=M_SEC)
    return bm, "temple_gold"


# ---------------------------------------------------------------------------
# Catalog Registry (ALL 34 Components!)
# ---------------------------------------------------------------------------
EMITTERS = [
    ("emitter_anakin_graflex", build_emitter_anakin_graflex),
    ("emitter_obiwan_thinneck", build_emitter_obiwan_thinneck),
    ("emitter_luke_v2", build_emitter_luke_v2),
    ("emitter_mace_electrum", build_emitter_mace_electrum),
    ("emitter_rey_scavenger", build_emitter_rey_scavenger),
    ("emitter_kylo_crossguard", build_emitter_kylo_crossguard),
    ("emitter_kanan_shroud", build_emitter_kanan_shroud),
    ("emitter_ahsoka_fluted", build_emitter_ahsoka_fluted),
    ("emitter_sentinel_temple", build_emitter_sentinel_temple),
    ("emitter_high_republic", build_emitter_high_republic),
]

SWITCHES = [
    ("switch_graflex_clamp", build_switch_graflex_clamp),
    ("switch_obiwan_clamp", build_switch_obiwan_clamp),
    ("switch_luke_control", build_switch_luke_control),
    ("switch_mace_gold_band", build_switch_mace_gold_band),
    ("switch_rey_twist_gear", build_switch_rey_twist_gear),
    ("switch_kylo_vented", build_switch_kylo_vented),
    ("switch_kanan_emitter_lock", build_switch_kanan_emitter_lock),
    ("switch_consular_plate", build_switch_consular_plate),
]

SLEEVES = [
    ("sleeve_t_track_grips", build_sleeve_t_track_grips),
    ("sleeve_grenade_ribbed", build_sleeve_grenade_ribbed),
    ("sleeve_mace_rubber_bars", build_sleeve_mace_rubber_bars),
    ("sleeve_rey_cloth_wrap", build_sleeve_rey_cloth_wrap),
    ("sleeve_kylo_scarred_steel", build_sleeve_kylo_scarred_steel),
    ("sleeve_kanan_ridged", build_sleeve_kanan_ridged),
    ("sleeve_leather_wrap", build_sleeve_leather_wrap),
    ("sleeve_wood_brylark", build_sleeve_wood_brylark),
]

POMMELS = [
    ("pommel_graflex_dring", build_pommel_graflex_dring),
    ("pommel_obiwan_gear_cube", build_pommel_obiwan_gear_cube),
    ("pommel_luke_beveled_cap", build_pommel_luke_beveled_cap),
    ("pommel_mace_electrum_cap", build_pommel_mace_electrum_cap),
    ("pommel_rey_lug_cap", build_pommel_rey_lug_cap),
    ("pommel_kylo_jagged_vent", build_pommel_kylo_jagged_vent),
    ("pommel_kanan_flat_cap", build_pommel_kanan_flat_cap),
    ("pommel_spiked_crown", build_pommel_spiked_crown),
]


# ---------------------------------------------------------------------------
# Export & Automated glTF 2.0 Verification
# ---------------------------------------------------------------------------
def inspect_glb(glb_path: Path):
    """Parse GLB JSON chunk and return file size, node map, material names, and mesh bounds."""
    size_mb = os.path.getsize(glb_path) / (1024.0 * 1024.0)
    with open(glb_path, "rb") as f:
        header = f.read(12)
        if len(header) != 12 or header[:4] != b"glTF":
            raise RuntimeError(f"Invalid glTF header in {glb_path}")
        chunk_len, chunk_type = struct.unpack("<II", f.read(8))
        if chunk_type != 0x4E4F534A:
            raise RuntimeError(f"Missing JSON chunk in {glb_path}")
        data = json.loads(f.read(chunk_len).decode("utf-8"))

    nodes = {n.get("name", f"node_{i}"): n for i, n in enumerate(data.get("nodes", []))}
    mats = [m.get("name", "") for m in data.get("materials", [])]

    # Compute overall Y (Blender Z) bounds from POSITION accessors
    min_y, max_y = 1e9, -1e9
    total_tris = 0
    accessors = data.get("accessors", [])
    for mesh in data.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is not None:
                acc = accessors[pos_idx]
                if "min" in acc and "max" in acc:
                    min_y = min(min_y, acc["min"][1])
                    max_y = max(max_y, acc["max"][1])
            idx_acc = prim.get("indices")
            if idx_acc is not None:
                total_tris += accessors[idx_acc]["count"] // 3
    return {
        "size_mb": round(size_mb, 3),
        "tris": int(total_tris),
        "nodes": nodes,
        "materials": mats,
        "y_min_godot": round(min_y, 5),
        "y_max_godot": round(max_y, 5),
    }


def export_part_glb(name: str, bm: bmesh.types.BMesh, theme: str, empties: dict = None):
    reset_scene()
    mats = create_saber_materials(theme)
    mesh_obj = finalize_mesh(name, bm, mats, edge_split_deg=34.0)
    export_objs = [mesh_obj]
    if empties:
        for ename, (loc, rot) in empties.items():
            export_objs.append(add_empty(ename, loc, rot))

    out_path = PARTS_DIR / f"{name}.glb"
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in export_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=90,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_animations=False,
    )
    info = inspect_glb(out_path)
    print(
        f"  [GLB] {out_path.name:32s} | {info['tris']:5,d} tris | {info['size_mb']:.3f} MB "
        f"| Y=[{info['y_min_godot']:+.4f}, {info['y_max_godot']:+.4f}] | mats={info['materials']}"
    )
    return info


def build_all_parts():
    stats = {}
    print("\n=== BUILDING 10 EMITTERS ===")
    for name, fn in EMITTERS:
        bm, theme, empties = fn()
        stats[name] = export_part_glb(name, bm, theme, empties)

    print("\n=== BUILDING 8 SWITCHES ===")
    for name, fn in SWITCHES:
        bm, theme = fn()
        stats[name] = export_part_glb(name, bm, theme)

    print("\n=== BUILDING 8 SLEEVES / GRIPS ===")
    for name, fn in SLEEVES:
        bm, theme = fn()
        stats[name] = export_part_glb(name, bm, theme)

    print("\n=== BUILDING 8 POMMELS ===")
    for name, fn in POMMELS:
        bm, theme = fn()
        stats[name] = export_part_glb(name, bm, theme)
    return stats


def verify_all_parts():
    """Strict programmatic validation of all 34 GLBs, material names, file caps, empties & Z-mating planes."""
    print("\n=== AUTOMATED CONTRACT VERIFICATION (34 PARTS) ===")
    allowed_mats = set(CANONICAL_MAT_NAMES.values())
    all_names = (
        [n for n, _ in EMITTERS]
        + [n for n, _ in SWITCHES]
        + [n for n, _ in SLEEVES]
        + [n for n, _ in POMMELS]
    )
    assert len(all_names) == 34, f"Expected 34 parts, got {len(all_names)}"
    errors = []
    report = {}

    for name in all_names:
        p = PARTS_DIR / f"{name}.glb"
        if not p.exists():
            errors.append(f"MISSING: {p.name}")
            continue
        info = inspect_glb(p)
        report[name] = info

        if info["size_mb"] > MAX_PART_MB:
            errors.append(f"SIZE EXCEEDED: {p.name} = {info['size_mb']:.3f} MB > {MAX_PART_MB} MB")
        bad_mats = [m for m in info["materials"] if m not in allowed_mats]
        if bad_mats:
            errors.append(f"NON-CANONICAL MATS in {p.name}: {bad_mats}")

        ymin, ymax = info["y_min_godot"], info["y_max_godot"]
        if name.startswith("pommel_"):
            # Top tenon extends to -0.091; bottom cap within [-0.147, -0.095]
            if not (-0.148 <= ymin <= -0.125 and abs(ymax - (-0.091)) < 0.0015):
                errors.append(f"POMMEL BOUNDS {p.name}: Y=[{ymin}, {ymax}]")
        elif name.startswith("sleeve_"):
            if not (abs(ymin - (-0.095)) < 0.001 and abs(ymax - 0.025) < 0.001):
                errors.append(f"SLEEVE BOUNDS {p.name}: Y=[{ymin}, {ymax}]")
        elif name.startswith("switch_"):
            # Bottom micro-tenon extends to +0.0222, top flush at +0.085
            if not (0.021 <= ymin <= 0.0255 and abs(ymax - 0.085) < 0.001):
                errors.append(f"SWITCH BOUNDS {p.name}: Y=[{ymin}, {ymax}]")
        elif name.startswith("emitter_"):
            # Bottom male tenon extends to +0.081, top in [0.165, 0.200]
            if not (abs(ymin - 0.081) < 0.0015 and 0.164 <= ymax <= 0.202):
                errors.append(f"EMITTER BOUNDS {p.name}: Y=[{ymin}, {ymax}]")
            if "BladeOrigin" not in info["nodes"]:
                errors.append(f"MISSING BladeOrigin in {p.name}")
            else:
                tr = info["nodes"]["BladeOrigin"].get("translation", [0, 0, 0])
                if abs(tr[0]) > 1e-4 or abs(tr[2]) > 1e-4 or not (0.140 <= tr[1] <= 0.190):
                    errors.append(f"BAD BladeOrigin in {p.name}: {tr}")
            if name == "emitter_kylo_crossguard":
                for qn, exp_pos, exp_axis in (
                    ("QuillonLeft", (-0.044, 0.140, 0.0), Vector((-1.0, 0.0, 0.0))),
                    ("QuillonRight", (0.044, 0.140, 0.0), Vector((1.0, 0.0, 0.0))),
                ):
                    if qn not in info["nodes"]:
                        errors.append(f"MISSING {qn} in {p.name}")
                        continue
                    nd = info["nodes"][qn]
                    tr = nd.get("translation", [0, 0, 0])
                    if (Vector(tr) - Vector(exp_pos)).length > 1e-4:
                        errors.append(f"BAD {qn} pos: {tr} != {exp_pos}")
                    # glTF rotation quaternion is [x, y, z, w]
                    rx, ry, rz, rw = nd.get("rotation", [0.0, 0.0, 0.0, 1.0])
                    q = Quaternion((rw, rx, ry, rz))
                    local_up = q @ Vector((0.0, 1.0, 0.0))
                    if (local_up - exp_axis).length > 1e-3:
                        errors.append(f"BAD {qn} axis: local +Y -> {tuple(round(c, 4) for c in local_up)} != {tuple(exp_axis)}")
                    else:
                        print(f"  [PASS] {qn}: pos={tr}, local +Y -> {tuple(round(c, 4) for c in local_up)}")

    if errors:
        for e in errors:
            print(f"  [FAIL] {e}")
        raise RuntimeError(f"Verification failed with {len(errors)} error(s)!")

    total_mb = sum(r["size_mb"] for r in report.values())
    total_tris = sum(r["tris"] for r in report.values())
    print(f"  [PASS] ALL 34 GLBs VERIFIED! Total={total_tris:,} tris | {total_mb:.2f} MB | Max={max(r['size_mb'] for r in report.values()):.3f} MB <= 1.200 MB")
    return report


# ---------------------------------------------------------------------------
# 2400x1600 EEVEE Macro Studio Audit Sheet (_renders/saber_parts_sheet.png)
# ---------------------------------------------------------------------------
ICONIC_BUILDS = [
    ("ANAKIN SKYWALKER", "Graflex / Ep. III", "emitter_anakin_graflex", "switch_graflex_clamp", "sleeve_t_track_grips", "pommel_graflex_dring"),
    ("OBI-WAN KENOBI", "Thin-Neck / Ep. III", "emitter_obiwan_thinneck", "switch_obiwan_clamp", "sleeve_grenade_ribbed", "pommel_obiwan_gear_cube"),
    ("LUKE SKYWALKER", "Hero V2 / ROTJ", "emitter_luke_v2", "switch_luke_control", "sleeve_grenade_ribbed", "pommel_luke_beveled_cap"),
    ("MACE WINDU", "Electrum / Master", "emitter_mace_electrum", "switch_mace_gold_band", "sleeve_mace_rubber_bars", "pommel_mace_electrum_cap"),
    ("REY SKYWALKER", "Scavenger / TROS", "emitter_rey_scavenger", "switch_rey_twist_gear", "sleeve_rey_cloth_wrap", "pommel_rey_lug_cap"),
    ("KYLO REN", "Cracked Crossguard", "emitter_kylo_crossguard", "switch_kylo_vented", "sleeve_kylo_scarred_steel", "pommel_kylo_jagged_vent"),
    ("KANAN JARRUS", "Rebel Guard / Rebels", "emitter_kanan_shroud", "switch_kanan_emitter_lock", "sleeve_kanan_ridged", "pommel_kanan_flat_cap"),
]

BONUS_BUILDS = [
    ("AHSOKA FULCRUM", "emitter_ahsoka_fluted", "switch_consular_plate", "sleeve_leather_wrap", "pommel_kanan_flat_cap"),
    ("TEMPLE GUARD", "emitter_sentinel_temple", "switch_consular_plate", "sleeve_wood_brylark", "pommel_spiked_crown"),
    ("HIGH REPUBLIC", "emitter_high_republic", "switch_mace_gold_band", "sleeve_wood_brylark", "pommel_spiked_crown"),
]


def _setup_eevee_studio(res_x, res_y, exposure=0.22):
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

    # Dual-ray studio World:
    # - Reflection/lighting rays see bright HDRI softbox reflection bands (makes chrome & gold dazzle!)
    # - Camera background rays see a sleek dark Fallen-Order obsidian-navy studio gradient!
    world = bpy.data.worlds.new("SaberStudioWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    wnt = world.node_tree
    wnt.nodes.clear()
    w_out = wnt.nodes.new("ShaderNodeOutputWorld")
    w_mix = wnt.nodes.new("ShaderNodeMixShader")
    w_lp = wnt.nodes.new("ShaderNodeLightPath")

    # Reflection / lighting studio environment
    w_bg_env = wnt.nodes.new("ShaderNodeBackground")
    w_bg_env.inputs["Strength"].default_value = 1.65
    w_tc = wnt.nodes.new("ShaderNodeTexCoord")
    w_sep = wnt.nodes.new("ShaderNodeSeparateXYZ")
    w_ramp = wnt.nodes.new("ShaderNodeValToRGB")
    cr = w_ramp.color_ramp
    cr.elements[0].position = 0.0
    cr.elements[0].color = (0.04, 0.05, 0.07, 1.0)
    cr.elements[1].position = 1.0
    cr.elements[1].color = (0.34, 0.42, 0.56, 1.0)
    e1 = cr.elements.new(0.24)
    e1.color = (0.10, 0.13, 0.18, 1.0)
    e2 = cr.elements.new(0.45)
    e2.color = (0.72, 0.66, 0.54, 1.0)  # Warm studio softbox reflection horizon strip
    e3 = cr.elements.new(0.55)
    e3.color = (0.12, 0.16, 0.24, 1.0)
    e4 = cr.elements.new(0.75)
    e4.color = (0.58, 0.70, 0.88, 1.0)  # Cool upper studio softbox reflection strip
    wnt.links.new(w_tc.outputs["Generated"], w_sep.inputs["Vector"])
    wnt.links.new(w_sep.outputs["Z"], w_ramp.inputs["Fac"])
    wnt.links.new(w_ramp.outputs["Color"], w_bg_env.inputs["Color"])

    # Sleek dark camera backdrop gradient
    w_bg_cam = wnt.nodes.new("ShaderNodeBackground")
    w_bg_cam.inputs["Strength"].default_value = 1.0
    w_ramp_c = wnt.nodes.new("ShaderNodeValToRGB")
    crc = w_ramp_c.color_ramp
    crc.elements[0].position = 0.0
    crc.elements[0].color = (0.016, 0.020, 0.032, 1.0)
    crc.elements[1].position = 1.0
    crc.elements[1].color = (0.044, 0.056, 0.082, 1.0)
    ec_m = crc.elements.new(0.5)
    ec_m.color = (0.028, 0.036, 0.054, 1.0)
    wnt.links.new(w_sep.outputs["Z"], w_ramp_c.inputs["Fac"])
    wnt.links.new(w_ramp_c.outputs["Color"], w_bg_cam.inputs["Color"])

    wnt.links.new(w_lp.outputs["Is Camera Ray"], w_mix.inputs["Fac"])
    wnt.links.new(w_bg_env.outputs["Background"], w_mix.inputs[1])
    wnt.links.new(w_bg_cam.outputs["Background"], w_mix.inputs[2])
    wnt.links.new(w_mix.outputs["Shader"], w_out.inputs["Surface"])
    return scene


def _add_macro_lights(center: Vector, span: float = 0.35):
    specs = [
        ("KeySoft", (1.3, -1.6, 1.1), (1.0, 0.94, 0.86), 44.0 * (span * 2.6), 0.85 * span),
        ("FillCool", (-1.7, -1.3, 0.4), (0.72, 0.86, 1.0), 26.0 * (span * 2.6), 1.25 * span),
        ("RimGold", (-0.8, 1.8, 1.2), (1.0, 0.86, 0.66), 46.0 * (span * 2.6), 0.70 * span),
        ("RimCyan", (1.5, 1.5, -0.3), (0.60, 0.84, 1.0), 28.0 * (span * 2.6), 0.85 * span),
        ("TopStrip", (0.0, -0.4, 2.2), (0.98, 0.98, 1.0), 22.0 * (span * 2.6), 1.30 * span),
    ]
    for name, off, col, energy, sz in specs:
        ld = bpy.data.lights.new(name, type="AREA")
        ld.color = col
        ld.energy = energy
        ld.size = max(0.16, sz)
        lo = bpy.data.objects.new(name, ld)
        bpy.context.scene.collection.objects.link(lo)
        lo.location = center + Vector(off) * max(0.35, span * 2.2)
        lo.rotation_euler = (center - lo.location).to_track_quat("-Z", "Y").to_euler()


def _import_assembled_saber(part_names, offset=(0.0, 0.0, 0.0), rot_z_deg=-22.0, tilt_x_deg=0.0):
    """Re-import ACTUAL exported GLBs at identical origin (proving zero-gap modular joinery!)."""
    root = bpy.data.objects.new(f"Saber_{part_names[0]}", None)
    bpy.context.scene.collection.objects.link(root)
    root.location = Vector(offset)
    root.rotation_euler = Euler((math.radians(tilt_x_deg), 0.0, math.radians(rot_z_deg)), "XYZ")

    for pname in part_names:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(PARTS_DIR / f"{pname}.glb"))
        added = [o for o in bpy.data.objects if o not in before]
        for o in added:
            if o.parent is None:
                o.parent = root
    return root


def _render_scene_camera(scene, target: Vector, cam_pos: Vector, lens: float, out_png: Path, sensor_height: float = 24.0):
    cam_d = bpy.data.cameras.new("StudioCam")
    cam_d.sensor_fit = "VERTICAL"
    cam_d.sensor_height = sensor_height
    cam_d.lens = lens
    cam_d.clip_start = 0.005
    cam_d.clip_end = 50.0
    cam_o = bpy.data.objects.new("StudioCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o
    cam_o.location = cam_pos
    cam_o.rotation_euler = (target - cam_pos).to_track_quat("-Z", "Y").to_euler()
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def _calc_fit_dist(view_height_m: float, view_width_m: float, res_x: int, res_y: int, lens: float = 68.0, sensor_h: float = 24.0, margin: float = 1.15):
    """Exact camera distance fitting BOTH requested world height and width cleanly inside frame."""
    aspect = res_x / float(res_y)
    tan_v = (sensor_h * 0.5) / lens
    tan_h = tan_v * aspect
    dv = (view_height_m * 0.5 * margin) / tan_v
    dh = (view_width_m * 0.5 * margin) / tan_h
    return max(dv, dh)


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


def render_audit_sheet(report: dict):
    """Render 2400x1600 EEVEE macro studio audit sheet showcasing ALL 7 iconic sabers + close-ups + bonus parts."""
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    font_hdr = _load_font(28)
    font_title = _load_font(20)
    font_sub = _load_font(14)
    font_tiny = _load_font(12)

    W, H = 2400, 1600
    HDR_H = 70
    TOP_H = 860
    BOT_H = H - HDR_H - TOP_H  # 670

    sheet = Image.new("RGB", (W, H), (11, 14, 21))
    draw = ImageDraw.Draw(sheet)

    # Header bar
    draw.rectangle([0, 0, W, HDR_H], fill=(8, 11, 18))
    draw.line([(0, HDR_H - 1), (W, HDR_H - 1)], fill=(78, 92, 118), width=2)
    draw.text(
        (24, 18),
        "ORDER 66: FALL OF THE TEMPLE  |  MODULAR LIGHTSABER FORGE  (34 Sculpted GLBs  •  5,120 Seamless Combinations)",
        fill=(244, 224, 174),
        font=font_hdr,
    )

    # --- TOP ROW: ALL 7 ICONIC ASSEMBLED LIGHTSABERS FULL-LENGTH SIDE-BY-SIDE (7 x 342 x 860 px) ---
    print("\n[RENDER] Rendering 7 iconic assembled lightsabers (full emitter-to-pommel portraits)...")
    tile_w = 342
    x_pad = (W - tile_w * 7) // 2  # 3px
    render_h_top = TOP_H - 68  # Keep bottom 68px cleanly reserved for typography banner (ZERO pommel overlap!)
    for idx, (hero, sub, em, sw, sl, pm) in enumerate(ICONIC_BUILDS):
        scene = _setup_eevee_studio(tile_w, render_h_top, exposure=0.22)
        rot_z = -22.0
        if hero == "ANAKIN SKYWALKER":
            rot_z = -26.0
        elif hero == "KYLO REN":
            rot_z = -10.0
        elif hero == "KANAN JARRUS":
            rot_z = -34.0
        _import_assembled_saber([em, sw, sl, pm], offset=(0, 0, 0), rot_z_deg=rot_z)
        bpy.context.view_layer.update()

        # Full saber spans Z in [-0.148, +0.196] -> total height 0.344m, center Z = +0.024m
        ctr = Vector((0.0, 0.0, 0.024))
        _add_macro_lights(ctr, span=0.36)
        need_w = 0.132 if hero == "KYLO REN" else 0.072
        cam_dist = _calc_fit_dist(0.365, need_w, tile_w, render_h_top, lens=68.0, margin=1.12)
        tmp = TEMP_DIR / f"hero_{idx}.png"
        _render_scene_camera(scene, ctr, Vector((0.0, -cam_dist, 0.048)), lens=68.0, out_png=tmp)
        im = Image.open(tmp).convert("RGB")
        x = x_pad + idx * tile_w
        y = HDR_H
        sheet.paste(im, (x, y))

        # Clean bottom typography banner below rendered portrait
        draw.rectangle([x, y + render_h_top, x + tile_w, y + TOP_H], fill=(9, 12, 19))
        draw.rectangle([x, y, x + tile_w - 1, y + TOP_H - 1], outline=(46, 56, 76), width=1)
        draw.text((x + 12, y + TOP_H - 60), hero, fill=(246, 226, 176), font=font_title)
        draw.text((x + 12, y + TOP_H - 34), sub, fill=(158, 194, 228), font=font_sub)
        tot_t = sum(report[p]["tris"] for p in (em, sw, sl, pm))
        draw.text((x + 12, y + TOP_H - 17), f"{tot_t:,} tris  |  4 modular GLBs", fill=(120, 148, 178), font=font_tiny)

    # --- BOTTOM ROW: 4 MACRO AUDIT PANELS (4 x 600 x 670 px) ---
    pw, ph = 600, BOT_H
    p_ren_h = ph - 58
    by = HDR_H + TOP_H

    # Panel 1: Macro Close-Up of Emitters & Switches (Anakin Graflex + Kylo Crossguard & Wire + Kanan Tsuba)
    print("[RENDER] Rendering Panel 1: Macro Emitters & Switches...")
    sc1 = _setup_eevee_studio(pw, p_ren_h, exposure=0.22)
    _import_assembled_saber(
        ["emitter_anakin_graflex", "switch_graflex_clamp", "sleeve_t_track_grips"],
        offset=(-0.106, 0.0, 0.0), rot_z_deg=-26.0,
    )
    _import_assembled_saber(
        ["emitter_kylo_crossguard", "switch_kylo_vented", "sleeve_kylo_scarred_steel"],
        offset=(0.0, 0.0, 0.0), rot_z_deg=-10.0,
    )
    _import_assembled_saber(
        ["emitter_kanan_shroud", "switch_kanan_emitter_lock", "sleeve_kanan_ridged"],
        offset=(0.106, 0.0, 0.0), rot_z_deg=-36.0,
    )
    bpy.context.view_layer.update()
    c1 = Vector((0.0, 0.0, 0.108))
    _add_macro_lights(c1, span=0.36)
    d1 = _calc_fit_dist(0.185, 0.285, pw, p_ren_h, lens=65.0, margin=1.10)
    p1_png = TEMP_DIR / "panel1_macro_emitters.png"
    _render_scene_camera(sc1, c1, Vector((0.0, -d1, 0.130)), lens=65.0, out_png=p1_png)
    sheet.paste(Image.open(p1_png).convert("RGB"), (0, by))
    draw.rectangle([0, by + p_ren_h, pw, by + ph], fill=(9, 12, 19))
    draw.rectangle([0, by, pw - 1, by + ph - 1], outline=(58, 70, 94), width=2)
    draw.text((14, by + ph - 52), "MACRO CLOSE-UP: EMITTERS & SWITCH SEAMS", fill=(246, 226, 176), font=font_title)
    draw.text((14, by + ph - 26), "Anakin 45° Cut + Glass Eye  |  Kylo Quillons & Braided Wire  |  Kanan 200° Tsuba", fill=(162, 198, 232), font=font_sub)

    # Panel 2: Bonus Custom Sabers (Ahsoka Fulcrum + Temple Guard + High Republic — covers ALL remaining parts!)
    print("[RENDER] Rendering Panel 2: Bonus Custom Sabers (Ahsoka / Temple Guard / High Republic)...")
    sc2 = _setup_eevee_studio(pw, p_ren_h, exposure=0.22)
    for bi, (bname, em, sw, sl, pm) in enumerate(BONUS_BUILDS):
        bx = (bi - 1) * 0.095
        _import_assembled_saber([em, sw, sl, pm], offset=(bx, 0.0, 0.0), rot_z_deg=-18.0)
    bpy.context.view_layer.update()
    c2 = Vector((0.0, 0.0, 0.020))
    _add_macro_lights(c2, span=0.42)
    d2 = _calc_fit_dist(0.355, 0.300, pw, p_ren_h, lens=65.0, margin=1.10)
    p2_png = TEMP_DIR / "panel2_bonus.png"
    _render_scene_camera(sc2, c2, Vector((0.0, -d2, 0.048)), lens=65.0, out_png=p2_png)
    sheet.paste(Image.open(p2_png).convert("RGB"), (pw, by))
    draw.rectangle([pw, by + p_ren_h, pw * 2, by + ph], fill=(9, 12, 19))
    draw.rectangle([pw, by, pw * 2 - 1, by + ph - 1], outline=(58, 70, 94), width=2)
    draw.text((pw + 14, by + ph - 52), "BONUS CUSTOM BUILDS (ALL REMAINING PARTS)", fill=(246, 226, 176), font=font_title)
    draw.text((pw + 14, by + ph - 26), "Ahsoka + Consular + Leather  |  Temple Guard + Brylark Wood  |  High Republic", fill=(162, 198, 232), font=font_sub)

    # Panel 3: Macro Close-Up of Grip PBR Textures & Iconic Pommels
    print("[RENDER] Rendering Panel 3: Macro Grip PBR Textures & Pommels...")
    sc3 = _setup_eevee_studio(pw, p_ren_h, exposure=0.22)
    grip_pommel_pairs = [
        ("sleeve_rey_cloth_wrap", "pommel_rey_lug_cap", -0.090),
        ("sleeve_leather_wrap", "pommel_graflex_dring", -0.030),
        ("sleeve_wood_brylark", "pommel_obiwan_gear_cube", 0.030),
        ("sleeve_mace_rubber_bars", "pommel_mace_electrum_cap", 0.090),
    ]
    for sl, pm, ox in grip_pommel_pairs:
        _import_assembled_saber([sl, pm], offset=(ox, 0.0, 0.0), rot_z_deg=-22.0)
    bpy.context.view_layer.update()
    c3 = Vector((0.0, 0.0, -0.064))
    _add_macro_lights(c3, span=0.34)
    d3 = _calc_fit_dist(0.195, 0.245, pw, p_ren_h, lens=65.0, margin=1.10)
    p3_png = TEMP_DIR / "panel3_grips_pommels.png"
    _render_scene_camera(sc3, c3, Vector((0.0, -d3, -0.042)), lens=65.0, out_png=p3_png)
    sheet.paste(Image.open(p3_png).convert("RGB"), (pw * 2, by))
    draw.rectangle([pw * 2, by + p_ren_h, pw * 3, by + ph], fill=(9, 12, 19))
    draw.rectangle([pw * 2, by, pw * 3 - 1, by + ph - 1], outline=(58, 70, 94), width=2)
    draw.text((pw * 2 + 14, by + ph - 52), "MACRO CLOSE-UP: PBR GRIP WRAPS & POMMELS", fill=(246, 226, 176), font=font_title)
    draw.text((pw * 2 + 14, by + ph - 26), "Jakku Linen + Lug  |  Bantha Leather + D-Ring  |  Brylark Wood + Cog  |  Mace Bars", fill=(162, 198, 232), font=font_sub)

    # Panel 4: Technical Joinery, Empties & Size Audit Card
    x4, y4 = pw * 3, by
    draw.rectangle([x4, y4, W, H], fill=(12, 16, 24))
    draw.rectangle([x4, y4, W - 1, H - 1], outline=(58, 70, 94), width=2)
    draw.text((x4 + 16, y4 + 14), "JOINERY & GLB AUDIT SUMMARY (34 PARTS)", fill=(248, 218, 146), font=font_title)
    draw.text((x4 + 16, y4 + 42), "Mating Z: Pommel -0.095 | Sleeve +0.025 | Switch +0.085 (R=17.5mm)", fill=(158, 198, 232), font=font_sub)
    draw.text((x4 + 16, y4 + 62), "Canonical Slots: Saber_Primary/Secondary/Grip/Accent/Emissive/Wire", fill=(158, 198, 232), font=font_sub)
    draw.line([(x4 + 16, y4 + 86), (W - 16, y4 + 86)], fill=(70, 86, 114), width=1)

    # Compact 2-column listing of all 34 parts with tri count + MB
    all_keys = list(report.keys())
    col_w = (pw - 28) // 2
    for idx, k in enumerate(all_keys):
        col = idx // 17
        row = idx % 17
        tx = x4 + 14 + col * col_w
        ty = y4 + 94 + row * 28
        info = report[k]
        short = k.replace("emitter_", "E:").replace("switch_", "W:").replace("sleeve_", "S:").replace("pommel_", "P:")
        if len(short) > 19:
            short = short[:19]
        col_txt = (142, 236, 175) if info["size_mb"] <= MAX_PART_MB else (255, 110, 110)
        draw.text((tx, ty), f"{short:19s} {info['tris']:4d}t {info['size_mb']:.2f}M", fill=col_txt, font=font_tiny)

    tot_mb = sum(r["size_mb"] for r in report.values())
    tot_t = sum(r["tris"] for r in report.values())
    draw.line([(x4 + 16, y4 + 576), (W - 16, y4 + 576)], fill=(70, 86, 114), width=1)
    draw.text((x4 + 16, y4 + 586), f"ALL 34 GLBs VERIFIED: {tot_t:,} tris | {tot_mb:.2f} MB total", fill=(132, 240, 168), font=font_title)
    draw.text((x4 + 16, y4 + 616), "BladeOrigin (10/10 Emitters) + QuillonLeft/Right (Kylo) PASS", fill=(182, 212, 238), font=font_sub)
    draw.text((x4 + 16, y4 + 638), "8 Shared 512px PBR Textures: Metal / Cloth / Leather / Wood", fill=(182, 212, 238), font=font_sub)

    out_path = RENDERS_DIR / "saber_parts_sheet.png"
    sheet.save(out_path, optimize=True)
    print(f"\n[SAVED] {out_path} ({W}x{H} px, {os.path.getsize(out_path) / (1024 * 1024):.2f} MB)")


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------
def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    parser = argparse.ArgumentParser(description="Build Order 66 Modular Lightsaber Forge Library (34 Parts)")
    parser.add_argument("--only", choices=["all", "textures", "parts", "verify", "render"], default="all")
    args = parser.parse_args(argv)

    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    try:
        if args.only in ("all", "textures", "parts"):
            generate_shared_pbr_textures(size=1024)
        if args.only in ("all", "parts"):
            build_all_parts()
        report = None
        if args.only in ("all", "parts", "verify", "render"):
            report = verify_all_parts()
        if args.only in ("all", "render"):
            render_audit_sheet(report)
    finally:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)

    print("\n[SUCCESS] Modular Lightsaber Forge pipeline finished cleanly.")


if __name__ == "__main__":
    main()
