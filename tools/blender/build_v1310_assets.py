"""
Order 66: Fall of the Temple (v1.31.0) — Film-Reference 3D Asset Pipeline (P2, P3, I1, I2).

Builds 11 AAA PBR GLB assets with >=24-seg smooth curves, beveled multi-layered geometry,
real 512px/1024px procedural PBR maps (Albedo, Normal, Roughness, Metallic, Emissive),
and exact BVH-conformed anatomical fitting against existing MakeHuman heads & clone_501st.glb:

  Jedi Alien Species Heads (assets/characters/jedi_heads/):
    1. head_togruta.glb           (Shaak Ti / Ahsoka inspired Togruta w/ Montrals, 3 striped Lekku & Akul circlet)
    2. head_zabrak.glb            (Iridonian Zabrak Jedi w/ facial tattoos & 11-horn bone cranial crown)
    3. head_keldor.glb            (Episode III Plo Koon inspired Kel Dor w/ Antiox mask, bronze tubes & goggles)

  Modular Jedi Facial Details (assets/characters/jedi_facial/):
    4. beard_obiwan.glb           (Episode III Obi-Wan sculpted full beard + mustache, Hair_Facial tintable)
    5. beard_quigon.glb           (Jedi Master goatee + mustache + sideburns, Hair_Facial tintable)
    6. beard_short.glb            (Close-cropped Jedi Knight short beard + mustache, Hair_Facial tintable)
    7. padawan_braid.glb          (3-strand woven Padawan braid w/ bronze & colored ring clasps)

  Phase II Clone Veteran / ARC Gear (assets/characters/clone_gear/):
    8. clone_gear_chest_rig.glb   (BVH-conformed Tactical Chest Pouch Rig + Cross-Bandolier + ammo cells)
    9. clone_gear_pauldron_arc.glb (BVH-conformed ARC Trooper Dual Pauldron + Chest Trauma Plate, LegionAccent)

  Interactive Episode III Temple Props (assets/environment/props/):
   10. temple_holobook_cassette.glb (Glowing Jedi Archives holobook data cassette for Force-Push swarms)
   11. temple_security_console.glb  (Temple Wing Power / Hangar Control Console w/ glowing Aurebesh deck)

Renders a multi-panel EEVEE studio close-up audit sheet to scratch/v1310_assets_blender_audit.png.
"""

from __future__ import annotations

import math
import os
import shutil
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageFilter

REPO = Path(r"C:\Users\roese\Documents\Modding\order66")
HEADS_DIR = REPO / "assets" / "characters" / "jedi_heads"
FACIAL_DIR = REPO / "assets" / "characters" / "jedi_facial"
GEAR_DIR = REPO / "assets" / "characters" / "clone_gear"
PROPS_DIR = REPO / "assets" / "environment" / "props"
CLONE_GLB = REPO / "assets" / "characters" / "clone_501st.glb"
TEX_CACHE = REPO / "tools" / "blender" / "_v1310_tex_cache"
AUDIT_OUT = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch\v1310_assets_blender_audit.png"
)

for d in (HEADS_DIR, FACIAL_DIR, GEAR_DIR, PROPS_DIR, TEX_CACHE, AUDIT_OUT.parent):
    d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Procedural PBR Texture Utilities (NumPy + PIL)
# ---------------------------------------------------------------------------

def _hash2(ix: np.ndarray, iy: np.ndarray, seed: int = 0) -> np.ndarray:
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263) + s
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def _vnoise(x: np.ndarray, y: np.ndarray, seed: int = 0) -> np.ndarray:
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm2(res: int, freq: float = 10.0, octaves: int = 5, seed: int = 7) -> np.ndarray:
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    f = freq
    for o in range(octaves):
        acc += amp * _vnoise(xx * f, yy * f, seed + o * 31)
        norm += amp
        amp *= 0.5
        f *= 2.02
    return acc / max(norm, 1e-6)


def height_to_normal(h: np.ndarray, strength: float = 2.0) -> np.ndarray:
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv_l * 0.5 + 0.5, ny * inv_l * 0.5 + 0.5, nz * inv_l * 0.5 + 0.5], axis=2)
    return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def save_rgb(arr: np.ndarray, path: Path, quality: int = 88) -> str:
    img = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    if path.suffix.lower() == ".png":
        img.save(path, optimize=True)
    else:
        img.save(path, quality=quality)
    return str(path)


def save_gray(arr: np.ndarray, path: Path, quality: int = 85) -> str:
    img = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "L")
    if path.suffix.lower() == ".png":
        img.save(path, optimize=True)
    else:
        img.save(path, quality=quality)
    return str(path)


def generate_textures() -> dict[str, str]:
    """Generate crisp 512px PBR textures for all v1.31.0 film-reference assets."""
    r = 512
    yy, xx = np.mgrid[0:r, 0:r].astype(np.float32) / float(r)
    tex: dict[str, str] = {}

    # 1. Togruta Lekku & Montral striped ivory + deep cobalt-indigo bands (organic wavy stripes)
    n1 = fbm2(r, 8.0, 4, 101)
    n2 = fbm2(r, 42.0, 3, 107)
    stripe_phase = yy * 14.0 + np.sin(xx * math.pi * 4.0) * 0.45 + (n1 - 0.5) * 0.85
    band = np.clip(0.5 + 0.5 * np.sin(stripe_phase * math.pi), 0.0, 1.0)
    band_mask = np.clip((band - 0.38) * 5.0, 0.0, 1.0)
    ivory = np.array([0.90, 0.87, 0.82], dtype=np.float32)
    indigo = np.array([0.14, 0.24, 0.44], dtype=np.float32)
    lekku_col = ivory * (1.0 - band_mask[:, :, None]) + indigo * band_mask[:, :, None]
    lekku_col *= (0.90 + 0.14 * n1[:, :, None] + 0.05 * n2[:, :, None])
    tex["lekku_bc"] = save_rgb(lekku_col, TEX_CACHE / "togruta_lekku_bc.jpg")
    tex["lekku_r"] = save_gray(0.46 + n2 * 0.14 - band_mask * 0.06, TEX_CACHE / "togruta_lekku_r.jpg")
    Image.fromarray(height_to_normal(n2 * 0.45 + n1 * 0.25, 1.6), "RGB").save(TEX_CACHE / "togruta_lekku_n.png", optimize=True)
    tex["lekku_n"] = str(TEX_CACHE / "togruta_lekku_n.png")

    # 2. Bone Horn (Zabrak horns & Togruta Akul teeth) — keratin ridges along V
    nb = fbm2(r, 12.0, 4, 211)
    ridges = 0.5 + 0.5 * np.sin(yy * 56.0 + nb * 3.2)
    tip_grad = np.clip(yy, 0.0, 1.0)
    horn_col = np.zeros((r, r, 3), dtype=np.float32)
    horn_col[:, :, 0] = 0.34 + tip_grad * 0.48 - ridges * 0.06 + nb * 0.06
    horn_col[:, :, 1] = 0.28 + tip_grad * 0.44 - ridges * 0.06 + nb * 0.05
    horn_col[:, :, 2] = 0.22 + tip_grad * 0.36 - ridges * 0.05 + nb * 0.04
    tex["horn_bc"] = save_rgb(horn_col, TEX_CACHE / "bone_horn_bc.jpg")
    tex["horn_r"] = save_gray(0.56 - tip_grad * 0.16 + ridges * 0.10, TEX_CACHE / "bone_horn_r.jpg")
    Image.fromarray(height_to_normal(ridges * 0.55 + nb * 0.35, 2.4), "RGB").save(TEX_CACHE / "bone_horn_n.png", optimize=True)
    tex["horn_n"] = str(TEX_CACHE / "bone_horn_n.png")

    # 3. Kel Dor Leathery Ochre Skin (organic pores & brow wrinkles)
    nk1 = fbm2(r, 10.0, 5, 307)
    nk2 = fbm2(r, 56.0, 3, 313)
    wrink = 0.5 + 0.5 * np.sin(yy * 28.0 + nk1 * 4.0)
    kd_col = np.zeros((r, r, 3), dtype=np.float32)
    kd_col[:, :, 0] = 0.58 + nk1 * 0.18 - wrink * 0.07
    kd_col[:, :, 1] = 0.36 + nk1 * 0.13 - wrink * 0.06
    kd_col[:, :, 2] = 0.18 + nk1 * 0.08 - wrink * 0.04
    tex["keldor_bc"] = save_rgb(kd_col, TEX_CACHE / "keldor_skin_bc.jpg")
    tex["keldor_r"] = save_gray(0.58 + nk2 * 0.18, TEX_CACHE / "keldor_skin_r.jpg")
    Image.fromarray(height_to_normal(nk2 * 0.55 + wrink * 0.35, 2.3), "RGB").save(TEX_CACHE / "keldor_skin_n.png", optimize=True)
    tex["keldor_n"] = str(TEX_CACHE / "keldor_skin_n.png")

    # 4. Sculpted Facial Hair / Beard / Padawan Braid anisotropic hair strands
    nh1 = fbm2(r, 14.0, 4, 401)
    strands = _vnoise(xx * 95.0, yy * 8.0, 409) * 0.65 + _vnoise(xx * 180.0, yy * 16.0, 419) * 0.35
    h_lum = np.clip(0.58 + strands * 0.36 + (nh1 - 0.5) * 0.16, 0.25, 1.0)
    hair_rgb = np.stack([h_lum * 0.98, h_lum * 0.96, h_lum * 0.93], axis=2)
    tex["hair_bc"] = save_rgb(hair_rgb, TEX_CACHE / "facial_hair_bc.jpg")
    tex["hair_r"] = save_gray(0.54 + (1.0 - strands) * 0.26, TEX_CACHE / "facial_hair_r.jpg")
    Image.fromarray(height_to_normal(strands * 0.78 + nh1 * 0.22, 2.8), "RGB").save(TEX_CACHE / "facial_hair_n.png", optimize=True)
    tex["hair_n"] = str(TEX_CACHE / "facial_hair_n.png")

    # 5. Antique Brushed Bronze / Gunmetal / Tactical Leather / Weathered Plastoid
    nm = fbm2(r, 18.0, 4, 503)
    brush = _vnoise(xx * 120.0, yy * 10.0, 509)
    bronze = np.zeros((r, r, 3), dtype=np.float32)
    bronze[:, :, 0] = 0.52 + nm * 0.12 + brush * 0.05
    bronze[:, :, 1] = 0.39 + nm * 0.10 + brush * 0.04
    bronze[:, :, 2] = 0.22 + nm * 0.07 + brush * 0.03
    tex["bronze_bc"] = save_rgb(bronze, TEX_CACHE / "v1310_bronze_bc.jpg")
    tex["bronze_r"] = save_gray(0.30 + nm * 0.16 + brush * 0.08, TEX_CACHE / "v1310_bronze_r.jpg")
    Image.fromarray(height_to_normal(brush * 0.45 + nm * 0.35, 1.9), "RGB").save(TEX_CACHE / "v1310_bronze_n.png", optimize=True)
    tex["bronze_n"] = str(TEX_CACHE / "v1310_bronze_n.png")

    gun = np.stack([0.16 + nm * 0.08 + brush * 0.04] * 3, axis=2)
    tex["gun_bc"] = save_rgb(gun, TEX_CACHE / "v1310_gun_bc.jpg")
    tex["gun_r"] = save_gray(0.32 + nm * 0.18, TEX_CACHE / "v1310_gun_r.jpg")

    nl1 = fbm2(r, 24.0, 5, 601)
    nl2 = fbm2(r, 86.0, 3, 607)
    leather = np.zeros((r, r, 3), dtype=np.float32)
    leather[:, :, 0] = 0.095 + nl1 * 0.042 + nl2 * 0.020
    leather[:, :, 1] = 0.098 + nl1 * 0.040 + nl2 * 0.019
    leather[:, :, 2] = 0.108 + nl1 * 0.042 + nl2 * 0.022
    tex["leather_bc"] = save_rgb(leather, TEX_CACHE / "v1310_leather_bc.jpg")
    tex["leather_r"] = save_gray(0.56 + nl1 * 0.20 + nl2 * 0.12, TEX_CACHE / "v1310_leather_r.jpg")
    Image.fromarray(height_to_normal(nl2 * 0.52 + nl1 * 0.28, 2.2), "RGB").save(TEX_CACHE / "v1310_leather_n.png", optimize=True)
    tex["leather_n"] = str(TEX_CACHE / "v1310_leather_n.png")

    np1 = fbm2(r, 10.0, 5, 701)
    np2 = fbm2(r, 44.0, 4, 709)
    scuff = np.clip((np2 - 0.64) * 3.2, 0.0, 1.0)
    plast = np.zeros((r, r, 3), dtype=np.float32)
    plast[:, :, 0] = (0.86 - np1 * 0.12) * (1.0 - scuff * 0.52) + 0.14 * scuff * 0.52
    plast[:, :, 1] = (0.85 - np1 * 0.13) * (1.0 - scuff * 0.52) + 0.13 * scuff * 0.52
    plast[:, :, 2] = (0.82 - np1 * 0.14) * (1.0 - scuff * 0.52) + 0.12 * scuff * 0.52
    tex["plastoid_bc"] = save_rgb(plast, TEX_CACHE / "v1310_plastoid_bc.jpg")
    tex["plastoid_r"] = save_gray(0.32 + np1 * 0.22 + scuff * 0.34, TEX_CACHE / "v1310_plastoid_r.jpg")
    Image.fromarray(height_to_normal(np2 * 0.22 - scuff * 0.45 + np1 * 0.12, 1.7), "RGB").save(TEX_CACHE / "v1310_plastoid_n.png", optimize=True)
    tex["plastoid_n"] = str(TEX_CACHE / "v1310_plastoid_n.png")

    # 6. Nero Marquina Gold-Veined Dark Marble & Aurebesh Security Console Screen
    nm1 = fbm2(r, 7.0, 5, 809)
    vein = np.exp(-np.abs(np.sin((xx * 2.8 + yy * 1.9 + nm1 * 1.6) * math.pi)) * 18.0)
    dmarb = np.zeros((r, r, 3), dtype=np.float32)
    dmarb[:, :, 0] = 0.055 + nm1 * 0.032 + vein * 0.46
    dmarb[:, :, 1] = 0.060 + nm1 * 0.034 + vein * 0.38
    dmarb[:, :, 2] = 0.072 + nm1 * 0.038 + vein * 0.22
    tex["dmarble_bc"] = save_rgb(dmarb, TEX_CACHE / "v1310_dmarble_bc.jpg")
    tex["dmarble_r"] = save_gray(0.18 + nm1 * 0.14 + vein * 0.10, TEX_CACHE / "v1310_dmarble_r.jpg")
    Image.fromarray(height_to_normal(nm1 * 0.35 - vein * 0.25, 1.4), "RGB").save(TEX_CACHE / "v1310_dmarble_n.png", optimize=True)
    tex["dmarble_n"] = str(TEX_CACHE / "v1310_dmarble_n.png")

    # Aurebesh Console Screen (emissive cyan/amber diagnostic panels)
    scr = Image.new("RGB", (512, 512), (8, 16, 26))
    dr = ImageDraw.Draw(scr)
    dr.rectangle([18, 18, 494, 494], outline=(62, 198, 255), width=4)
    dr.rectangle([34, 34, 240, 210], outline=(48, 165, 225), width=2)
    dr.ellipse([54, 52, 220, 192], outline=(96, 232, 255), width=3)
    dr.ellipse([86, 80, 188, 164], outline=(48, 190, 240), width=2)
    dr.line([137, 46, 137, 198], fill=(80, 220, 255), width=2)
    dr.line([48, 122, 226, 122], fill=(80, 220, 255), width=2)
    for row in range(6):
        ry = 44 + row * 28
        w1 = 90 + (row * 37) % 110
        col = (255, 182, 74) if row in (1, 4) else (76, 218, 255)
        dr.rectangle([264, ry, 264 + w1, ry + 14], fill=col)
    for bi in range(8):
        bx = 38 + bi * 56
        bh = 48 + (bi * 43) % 120
        col = (255, 140, 62) if bi == 5 else (60, 212, 255)
        dr.rectangle([bx, 456 - bh, bx + 38, 456], fill=col)
    scr_p = TEX_CACHE / "v1310_console_emi.jpg"
    scr.save(scr_p, quality=90)
    tex["console_emi"] = str(scr_p)

    # Holobook Crystal Data Bars Texture
    hb = Image.new("RGB", (512, 512), (18, 92, 148))
    dh = ImageDraw.Draw(hb)
    for col_i in range(28):
        cx = 10 + col_i * 18
        for seg in range(10):
            sy = 14 + seg * 48 + ((col_i * 19) % 18)
            sh = 18 + ((col_i * 7 + seg * 13) % 24)
            bright = 180 + ((col_i * 31 + seg * 17) % 75)
            dh.rectangle([cx, sy, cx + 10, min(504, sy + sh)], fill=(int(bright * 0.42), int(bright * 0.90), bright))
    hb_p = TEX_CACHE / "v1310_holobook_emi.jpg"
    hb.save(hb_p, quality=90)
    tex["holobook_emi"] = str(hb_p)

    return tex


# ---------------------------------------------------------------------------
# Blender Scene & Geometry Helpers
# ---------------------------------------------------------------------------

def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_pbr_mat(
    name: str,
    bc_path: str | None = None,
    r_path: str | None = None,
    n_path: str | None = None,
    emi_path: str | None = None,
    base_color=(0.8, 0.8, 0.8, 1.0),
    metallic: float = 0.0,
    roughness: float = 0.5,
    coat: float = 0.0,
    emi_color=(0.0, 0.0, 0.0, 1.0),
    emi_strength: float = 0.0,
    alpha: float = 1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if bc_path and os.path.exists(bc_path):
        img = bpy.data.images.load(bc_path, check_existing=True)
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        if base_color[:3] != (1.0, 1.0, 1.0):
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs["B"].default_value = base_color
            nt.links.new(tn.outputs["Color"], mix.inputs["A"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
    if r_path and os.path.exists(r_path):
        img_r = bpy.data.images.load(r_path, check_existing=True)
        img_r.colorspace_settings.name = "Non-Color"
        tn_r = nt.nodes.new("ShaderNodeTexImage")
        tn_r.image = img_r
        nt.links.new(tn_r.outputs["Color"], bsdf.inputs["Roughness"])
    if n_path and os.path.exists(n_path):
        img_n = bpy.data.images.load(n_path, check_existing=True)
        img_n.colorspace_settings.name = "Non-Color"
        tn_n = nt.nodes.new("ShaderNodeTexImage")
        tn_n.image = img_n
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = 0.85
        nt.links.new(tn_n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if emi_path and os.path.exists(emi_path):
        img_e = bpy.data.images.load(emi_path, check_existing=True)
        tn_e = nt.nodes.new("ShaderNodeTexImage")
        tn_e.image = img_e
        nt.links.new(tn_e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emi_strength
    elif emi_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emi_color
        bsdf.inputs["Emission Strength"].default_value = emi_strength
    return mat


def set_smooth_and_uv(obj: bpy.types.Object, uv_scale: float = 2.0, box_uv: bool = True) -> None:
    me = obj.data
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    if box_uv:
        bm = bmesh.new()
        bm.from_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        for f in bm.faces:
            n = f.normal
            ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
            for l in f.loops:
                co = l.vert.co
                if az >= ax and az >= ay:
                    u, v = co.x * uv_scale, co.y * uv_scale
                elif ax >= ay:
                    u, v = co.y * uv_scale, co.z * uv_scale
                else:
                    u, v = co.x * uv_scale, co.z * uv_scale
                l[uv_layer].uv = (u, v)
        bm.to_mesh(me)
        bm.free()
    me.update()


def add_beveled_box(bm: bmesh.types.BMesh, center, size, bevel: float = 0.004, segs: int = 2, rot_euler=(0, 0, 0)) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    bmesh.ops.scale(tmp, vec=Vector(size), verts=tmp.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(tmp, geom=list(tmp.edges), offset=bevel, segments=segs, affect="EDGES", clamp_overlap=True)
    m = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=m, verts=tmp.verts)
    vmap = [bm.verts.new(v.co) for v in tmp.verts]
    for f in tmp.faces:
        try:
            bm.faces.new([vmap[v.index] for v in f.verts])
        except ValueError:
            pass
    tmp.free()


def add_cylinder(bm: bmesh.types.BMesh, center, r1: float, r2: float, depth: float, segs: int = 28, rot_euler=(0, 0, 0)) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cone(tmp, cap_ends=True, cap_tris=False, segments=segs, radius1=r1, radius2=r2, depth=depth)
    m = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(tmp, matrix=m, verts=tmp.verts)
    vmap = [bm.verts.new(v.co) for v in tmp.verts]
    for f in tmp.faces:
        try:
            bm.faces.new([vmap[v.index] for v in f.verts])
        except ValueError:
            pass
    tmp.free()


def add_lofted_tube(
    bm: bmesh.types.BMesh,
    centers: list[Vector],
    radii_x: list[float],
    radii_y: list[float],
    segs: int = 32,
    cap_start: bool = True,
    cap_end: bool = True,
    uv_v_scale: float = 1.0,
) -> None:
    """Builds a smooth lofted elliptical tube along a 3D spline with clean cylindrical UVs."""
    uv_layer = bm.loops.layers.uv.verify()
    rings: list[list[bmesh.types.BMVert]] = []
    n_pts = len(centers)
    prev_n = Vector((0.0, 0.0, 1.0))
    for i, c in enumerate(centers):
        if i == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif i == n_pts - 1:
            tang = (centers[-1] - centers[-2]).normalized()
        else:
            tang = (centers[i + 1] - centers[i - 1]).normalized()
        ref = prev_n if abs(tang.dot(prev_n)) < 0.92 else Vector((1.0, 0.0, 0.0))
        b_vec = tang.cross(ref).normalized()
        n_vec = b_vec.cross(tang).normalized()
        prev_n = n_vec
        rx, ry = radii_x[i], radii_y[i]
        ring = []
        for s in range(segs):
            a = (2.0 * math.pi * s) / segs
            pt = c + b_vec * (math.cos(a) * rx) + n_vec * (math.sin(a) * ry)
            ring.append(bm.verts.new(pt))
        rings.append(ring)

    for i in range(n_pts - 1):
        v0 = (i / max(1, n_pts - 1)) * uv_v_scale
        v1 = ((i + 1) / max(1, n_pts - 1)) * uv_v_scale
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            u0 = s / segs
            u1 = (s + 1) / segs
            try:
                f = bm.faces.new([r0[s], r0[sn], r1[sn], r1[s]])
                f.loops[0][uv_layer].uv = (u0, v0)
                f.loops[1][uv_layer].uv = (u1, v0)
                f.loops[2][uv_layer].uv = (u1, v1)
                f.loops[3][uv_layer].uv = (u0, v1)
            except ValueError:
                pass

    if cap_start and len(rings[0]) >= 3:
        c_v = bm.verts.new(centers[0])
        for s in range(segs):
            sn = (s + 1) % segs
            try:
                bm.faces.new([rings[0][sn], rings[0][s], c_v])
            except ValueError:
                pass
    if cap_end and len(rings[-1]) >= 3:
        c_v = bm.verts.new(centers[-1])
        for s in range(segs):
            sn = (s + 1) % segs
            try:
                bm.faces.new([rings[-1][s], rings[-1][sn], c_v])
            except ValueError:
                pass


def finalize_bm(name: str, bm: bmesh.types.BMesh, mat: bpy.types.Material, box_uv: bool = True, uv_scale: float = 3.0) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name + "_Mesh")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    set_smooth_and_uv(obj, uv_scale=uv_scale, box_uv=box_uv)
    return obj


def export_glb(objs: list[bpy.types.Object], out_path: Path) -> float:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_texcoords=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=86,
    )
    mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {out_path.name} ({mb:.2f} MB)")
    return mb


def import_glb_objects(glb_path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    return [o for o in bpy.data.objects if o not in before]


def build_bvh_from_meshes(mesh_objs: list[bpy.types.Object], x_filter: float | None = None) -> BVHTree:
    bm = bmesh.new()
    deps = bpy.context.evaluated_depsgraph_get()
    for o in mesh_objs:
        if o.type != "MESH":
            continue
        eo = o.evaluated_get(deps)
        me = eo.to_mesh()
        me.transform(o.matrix_world)
        bm.from_mesh(me)
        eo.to_mesh_clear()
    if x_filter is not None:
        del_v = [v for v in bm.verts if abs(v.co.x) > x_filter]
        if del_v:
            bmesh.ops.delete(bm, geom=del_v, context="VERTS")
    bvh = BVHTree.FromBMesh(bm)
    bm.free()
    return bvh


def surface_outside_bvh(bvh: BVHTree, origin: Vector, direction: Vector, clearance: float = 0.008, fallback_r: float = 0.14):
    d = direction.normalized()
    best_p = None
    best_n = d
    # Raycast outward from torso interior to find exact outer skin/armor hit
    hit_loc, hit_n, _, hit_d = bvh.ray_cast(origin, d, 0.55)
    if hit_loc is not None and hit_d < 0.45:
        best_p = hit_loc + d * clearance
        best_n = hit_n if hit_n.dot(d) > 0 else d
    if best_p is None:
        best_p = origin + d * fallback_r
    return best_p, best_n


def repaint_head_skin_image(
    mesh_objs: list[bpy.types.Object],
    tint_rgb: tuple[float, float, float],
    species_mode: str,
    out_file: Path,
) -> None:
    """Repaints ONLY the Base Color diffuse skin texture of an imported MakeHuman head (never ORM/Normal!)."""
    bc_nodes = []
    for o in mesh_objs:
        if o.type != "MESH":
            continue
        for mat in o.data.materials:
            if mat is None or not mat.use_nodes:
                continue
            mn = mat.name.lower()
            if any(k in mn for k in ("eye", "lash", "brow", "teeth", "tongue")):
                continue
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            bsdf.inputs["Metallic"].default_value = 0.0
            bc_in = bsdf.inputs.get("Base Color")
            if bc_in is not None and bc_in.is_linked:
                src = bc_in.links[0].from_node
                if src.type == "TEX_IMAGE" and src.image is not None:
                    bc_nodes.append(src)
                elif src.type in ("MIX", "MIX_RGB"):
                    for inp in src.inputs:
                        if inp.is_linked and inp.links[0].from_node.type == "TEX_IMAGE" and inp.links[0].from_node.image is not None:
                            bc_nodes.append(inp.links[0].from_node)
            else:
                # Neck cap / untextured skin sub-material: tint its Base Color directly!
                if bc_in is not None:
                    bc_in.default_value = (tint_rgb[0] * 0.85, tint_rgb[1] * 0.85, tint_rgb[2] * 0.85, 1.0)

    seen_imgs = {}
    for idx_n, node in enumerate(bc_nodes):
        img = node.image
        if img in seen_imgs:
            node.image = seen_imgs[img]
            continue
        w, h = img.size[0], img.size[1]
        if w <= 0 or h <= 0:
            continue
        px = np.array(img.pixels[:], dtype=np.float32).reshape((h, w, 4))
        px = np.flipud(px)
        rgb = px[:, :, :3]
        luma = np.clip(rgb[:, :, 0] * 0.299 + rgb[:, :, 1] * 0.587 + rgb[:, :, 2] * 0.114, 0.002, 1.0)
        luma_srgb = np.power(luma, 1.0 / 2.2)
        valid = luma_srgb[luma_srgb > 0.12]
        med = float(np.percentile(valid, 62)) if valid.size > 64 else 0.58
        detail = np.clip(luma_srgb / max(med, 0.18), 0.44, 1.24)
        out = np.zeros_like(rgb)
        out[:, :, 0] = tint_rgb[0] * detail
        out[:, :, 1] = tint_rgb[1] * detail
        out[:, :, 2] = tint_rgb[2] * detail

        pil_arr = np.clip(out, 0.0, 1.0)
        if species_mode == "togruta":
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            yn = yy / float(h)
            xn = xx / float(w)
            # Authentic Shaak Ti / Ahsoka warm terracotta glow + subtle ivory brow/cheek facial markings!
            brow_l = np.exp(-(((xn - 0.43) * 28.0) ** 2 + ((yn - 0.36) * 34.0) ** 2))
            brow_r = np.exp(-(((xn - 0.57) * 28.0) ** 2 + ((yn - 0.36) * 34.0) ** 2))
            cheek_l = np.exp(-(((xn - 0.37) * 22.0) ** 2 + ((yn - 0.48) * 18.0) ** 2))
            cheek_r = np.exp(-(((xn - 0.63) * 22.0) ** 2 + ((yn - 0.48) * 18.0) ** 2))
            iv_m = np.clip((brow_l + brow_r) * 0.85 + (cheek_l + cheek_r) * 0.55, 0.0, 0.88)
            pil_arr = pil_arr * (1.0 - iv_m[:, :, None]) + np.array([0.94, 0.91, 0.86])[None, None, :] * iv_m[:, :, None]
        elif species_mode == "zabrak":
            yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
            yn = yy / float(h)
            xn = xx / float(w)
            stripe = np.exp(-(((xn - 0.50) * 38.0) ** 2)) * ((yn > 0.24) & (yn < 0.42)).astype(np.float32)
            cheek_l = np.exp(-(((xn - 0.38) * 26.0) ** 2 + ((yn - 0.48) * 18.0) ** 2))
            cheek_r = np.exp(-(((xn - 0.62) * 26.0) ** 2 + ((yn - 0.48) * 18.0) ** 2))
            tat = np.clip(stripe * 0.72 + (cheek_l + cheek_r) * 0.60, 0.0, 0.78)
            pil_arr = pil_arr * (1.0 - tat[:, :, None]) + np.array([0.11, 0.08, 0.06])[None, None, :] * tat[:, :, None]

        dst_file = out_file.with_stem(f"{out_file.stem}_{idx_n}")
        Image.fromarray((np.clip(pil_arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(dst_file, quality=90)
        new_img = bpy.data.images.load(str(dst_file), check_existing=False)
        seen_imgs[img] = new_img
        node.image = new_img


# ---------------------------------------------------------------------------
# 1. Togruta Jedi Head (head_togruta.glb)
# ---------------------------------------------------------------------------

def build_head_togruta(tex: dict[str, str]) -> Path:
    clear_scene()
    base_objs = import_glb_objects(HEADS_DIR / "head_mh_female_caucasian.glb")
    mesh_objs = [o for o in base_objs if o.type == "MESH"]
    repaint_head_skin_image(mesh_objs, (0.86, 0.42, 0.20), "togruta", TEX_CACHE / "togruta_face_bc.jpg")

    mat_lekku = make_pbr_mat(
        "Togruta_Lekku", tex["lekku_bc"], tex["lekku_r"], tex["lekku_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.0, roughness=0.46, coat=0.10,
    )
    mat_circlet = make_pbr_mat(
        "Togruta_AkulCirclet", tex["bronze_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.82, 0.66, 0.38, 1.0), metallic=0.88, roughness=0.28,
    )
    mat_teeth = make_pbr_mat(
        "Togruta_AkulTeeth", tex["horn_bc"], tex["horn_r"], tex["horn_n"],
        base_color=(1.0, 0.96, 0.88, 1.0), metallic=0.04, roughness=0.38,
    )

    bm_lekku = bmesh.new()
    # Smooth cranial crown cap connecting Montrals seamlessly onto head (facing -Y in Blender head space)
    cap_pts = [
        Vector((0.0, 0.008, 0.068)),
        Vector((0.0, 0.005, 0.118)),
        Vector((0.0, 0.010, 0.162)),
        Vector((0.0, 0.020, 0.195)),
    ]
    add_lofted_tube(bm_lekku, cap_pts, [0.088, 0.095, 0.084, 0.046], [0.098, 0.102, 0.092, 0.052], segs=36, uv_v_scale=1.2)

    # Twin majestic curved Montrals sweeping upward & slightly back (+Y = back, -Y = front!)
    for sx in (-1.0, 1.0):
        m_pts = [
            Vector((sx * 0.058, 0.008, 0.118)),
            Vector((sx * 0.080, 0.012, 0.162)),
            Vector((sx * 0.092, 0.022, 0.214)),
            Vector((sx * 0.088, 0.036, 0.264)),
            Vector((sx * 0.072, 0.050, 0.304)),
            Vector((sx * 0.056, 0.060, 0.332)),
        ]
        add_lofted_tube(
            bm_lekku, m_pts,
            [0.054, 0.050, 0.042, 0.032, 0.020, 0.007],
            [0.064, 0.058, 0.048, 0.036, 0.022, 0.008],
            segs=32, uv_v_scale=1.6,
        )
        # Twin anterior striped Lekku flowing gracefully forward & down past the collarbones
        l_pts = [
            Vector((sx * 0.076, 0.008, 0.105)),
            Vector((sx * 0.092, -0.006, 0.055)),
            Vector((sx * 0.098, -0.024, 0.000)),
            Vector((sx * 0.094, -0.048, -0.062)),
            Vector((sx * 0.084, -0.064, -0.125)),
            Vector((sx * 0.074, -0.070, -0.185)),
            Vector((sx * 0.068, -0.066, -0.236)),
        ]
        add_lofted_tube(
            bm_lekku, l_pts,
            [0.048, 0.046, 0.042, 0.036, 0.028, 0.019, 0.008],
            [0.054, 0.050, 0.045, 0.038, 0.030, 0.020, 0.008],
            segs=32, uv_v_scale=2.4,
        )

    # Central dorsal Lekku flowing smoothly down the nape of the neck (+Y = back)
    d_pts = [
        Vector((0.0, 0.055, 0.115)),
        Vector((0.0, 0.096, 0.058)),
        Vector((0.0, 0.116, -0.008)),
        Vector((0.0, 0.118, -0.078)),
        Vector((0.0, 0.110, -0.148)),
        Vector((0.0, 0.102, -0.210)),
    ]
    add_lofted_tube(
        bm_lekku, d_pts,
        [0.062, 0.056, 0.048, 0.038, 0.026, 0.011],
        [0.044, 0.040, 0.035, 0.028, 0.020, 0.009],
        segs=32, uv_v_scale=2.2,
    )
    obj_lekku = finalize_bm("Togruta_MontralsLekku", bm_lekku, mat_lekku, box_uv=False)

    # Brushed-bronze Akul-tooth forehead circlet hugging brow cleanly
    bm_circ = bmesh.new()
    circ_pts = []
    for k in range(25):
        ang = math.radians(-105.0 + k * (210.0 / 24.0))
        cx = math.sin(ang) * 0.094
        cy = -math.cos(ang) * 0.096 - 0.004
        cz = 0.140 - abs(ang) * 0.012
        circ_pts.append(Vector((cx, cy, cz)))
    add_lofted_tube(bm_circ, circ_pts, [0.0055] * len(circ_pts), [0.0115] * len(circ_pts), segs=24, uv_v_scale=1.0)
    obj_circ = finalize_bm("Togruta_Circlet", bm_circ, mat_circlet, box_uv=True, uv_scale=8.0)

    # Sculpted ivory Akul teeth pendant array across forehead brow
    bm_teeth = bmesh.new()
    for ti in range(-3, 4):
        ang = math.radians(ti * 15.5)
        tx = math.sin(ang) * 0.099
        ty = -math.cos(ang) * 0.101 - 0.004
        tz = 0.130 - abs(ti) * 0.002
        t_len = 0.026 if ti == 0 else (0.021 if abs(ti) == 1 else 0.016)
        add_cylinder(bm_teeth, (tx, ty, tz - t_len * 0.35), 0.0012, 0.0052, t_len, segs=24, rot_euler=(0.14, 0.0, ang))
    obj_teeth = finalize_bm("Togruta_AkulTeeth", bm_teeth, mat_teeth, box_uv=True, uv_scale=12.0)

    out_path = HEADS_DIR / "head_togruta.glb"
    export_glb(mesh_objs + [obj_lekku, obj_circ, obj_teeth], out_path)
    return out_path


# ---------------------------------------------------------------------------
# 2. Iridonian Zabrak Jedi Head (head_zabrak.glb)
# ---------------------------------------------------------------------------

def build_head_zabrak(tex: dict[str, str]) -> Path:
    clear_scene()
    base_objs = import_glb_objects(HEADS_DIR / "head_mh_male_young.glb")
    mesh_objs = [o for o in base_objs if o.type == "MESH"]
    repaint_head_skin_image(mesh_objs, (0.76, 0.52, 0.34), "zabrak", TEX_CACHE / "zabrak_face_bc.jpg")

    bvh = build_bvh_from_meshes(mesh_objs)
    mat_horn = make_pbr_mat(
        "Zabrak_Horns", tex["horn_bc"], tex["horn_r"], tex["horn_n"],
        base_color=(1.0, 0.96, 0.90, 1.0), metallic=0.02, roughness=0.44,
    )
    mat_socket = make_pbr_mat(
        "Zabrak_HornSockets", tex["keldor_bc"], tex["keldor_r"], tex["keldor_n"],
        base_color=(0.30, 0.22, 0.17, 1.0), metallic=0.0, roughness=0.72,
    )

    bm_horns = bmesh.new()
    bm_socks = bmesh.new()
    skull_center = Vector((0.0, 0.005, 0.115))

    # 11-horn authentic Iridonian Zabrak crown (center brow horn + symmetrical halo + dorsal crest pair)
    horn_specs = [
        # (azimuth_deg from -Y front, elev_deg above horizontal, length, base_r, curve_back)
        (0.0,   42.0, 0.036, 0.0115, 0.008),
        (-28.0, 40.0, 0.034, 0.0110, 0.007),
        (28.0,  40.0, 0.034, 0.0110, 0.007),
        (-58.0, 38.0, 0.032, 0.0105, 0.007),
        (58.0,  38.0, 0.032, 0.0105, 0.007),
        (-90.0, 42.0, 0.030, 0.0100, 0.006),
        (90.0,  42.0, 0.030, 0.0100, 0.006),
        (-125.0, 45.0, 0.028, 0.0095, 0.005),
        (125.0,  45.0, 0.028, 0.0095, 0.005),
        (-22.0, 74.0, 0.033, 0.0105, 0.008),
        (22.0,  74.0, 0.033, 0.0105, 0.008),
    ]
    for az_deg, el_deg, h_len, r0, curve_b in horn_specs:
        az = math.radians(az_deg)
        el = math.radians(el_deg)
        d = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))).normalized()
        surf_p, _ = surface_outside_bvh(bvh, skull_center, d, clearance=-0.004, fallback_r=0.095)
        # Slightly raised dark keratin socket collar
        sock_pts = [surf_p - d * 0.003, surf_p + d * 0.006, surf_p + d * 0.011]
        add_lofted_tube(bm_socks, sock_pts, [r0 * 1.32, r0 * 1.24, r0 * 1.02], [r0 * 1.32, r0 * 1.24, r0 * 1.02], segs=24, uv_v_scale=0.5)
        # Tapered curved bone horn
        h_pts = []
        rads = []
        for s in range(6):
            t = s / 5.0
            p = surf_p + d * (h_len * t) + Vector((0.0, curve_b * t * t, 0.004 * t * t))
            h_pts.append(p)
            rads.append(max(0.0014, r0 * (1.0 - 0.88 * (t ** 1.15))))
        add_lofted_tube(bm_horns, h_pts, rads, rads, segs=24, uv_v_scale=1.0)

    obj_socks = finalize_bm("Zabrak_Sockets", bm_socks, mat_socket, box_uv=False)
    obj_horns = finalize_bm("Zabrak_CrownHorns", bm_horns, mat_horn, box_uv=False)

    out_path = HEADS_DIR / "head_zabrak.glb"
    export_glb(mesh_objs + [obj_socks, obj_horns], out_path)
    return out_path


# ---------------------------------------------------------------------------
# 3. Kel Dor Jedi Master Head — Plo Koon Inspired (head_keldor.glb)
# ---------------------------------------------------------------------------

def build_head_keldor(tex: dict[str, str]) -> Path:
    clear_scene()
    base_objs = import_glb_objects(HEADS_DIR / "head_mh_male_elder.glb")
    mesh_objs = [o for o in base_objs if o.type == "MESH"]
    repaint_head_skin_image(mesh_objs, (0.74, 0.49, 0.27), "keldor", TEX_CACHE / "keldor_face_bc.jpg")

    mat_skin = make_pbr_mat(
        "KelDor_Ridges", tex["keldor_bc"], tex["keldor_r"], tex["keldor_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.0, roughness=0.58,
    )
    mat_mask = make_pbr_mat(
        "KelDor_AntioxGunmetal", tex["gun_bc"], tex["gun_r"], tex["bronze_n"],
        base_color=(0.30, 0.32, 0.35, 1.0), metallic=0.86, roughness=0.34, coat=0.20,
    )
    mat_bronze = make_pbr_mat(
        "KelDor_AntioxBronze", tex["bronze_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.86, 0.68, 0.42, 1.0), metallic=0.90, roughness=0.26,
    )
    mat_goggle = make_pbr_mat(
        "KelDor_OpticalLens", None, None, None,
        base_color=(0.025, 0.030, 0.042, 1.0), metallic=0.24, roughness=0.06, coat=0.95,
    )

    # Sculpted Plo Koon cranial occipital ridges & temple folds
    bm_ridge = bmesh.new()
    for sx in (-1.0, 1.0):
        for r_i, (dz, dy) in enumerate(((0.032, 0.008), (0.008, 0.014), (-0.016, 0.018))):
            pts = [
                Vector((sx * 0.068, -0.026 + dy, 0.148 + dz)),
                Vector((sx * 0.088,  0.006 + dy, 0.144 + dz)),
                Vector((sx * 0.086,  0.044 + dy, 0.138 + dz)),
                Vector((sx * 0.062,  0.076 + dy, 0.130 + dz)),
            ]
            add_lofted_tube(bm_ridge, pts, [0.008, 0.013, 0.012, 0.007], [0.007, 0.011, 0.010, 0.006], segs=24)
    # Central sagittal brow crest
    crest_pts = [
        Vector((0.0, -0.084, 0.155)),
        Vector((0.0, -0.056, 0.188)),
        Vector((0.0,  0.002, 0.208)),
        Vector((0.0,  0.062, 0.194)),
        Vector((0.0,  0.094, 0.142)),
    ]
    add_lofted_tube(bm_ridge, crest_pts, [0.010, 0.015, 0.017, 0.014, 0.009], [0.009, 0.013, 0.015, 0.012, 0.008], segs=24)
    obj_ridge = finalize_bm("KelDor_CranialRidges", bm_ridge, mat_skin, box_uv=False)

    # Episode III Antiox Breath-Mask (central nasal/mouth armored respirator + twin cheek filter pods)
    bm_mask = bmesh.new()
    bm_bronze = bmesh.new()
    bm_lens = bmesh.new()

    # Main contoured Antiox mouthpiece snout (centered on lower face Y≈-0.095..-0.128, Z≈0.025..0.092)
    snout_pts = [
        Vector((0.0, -0.078, 0.064)),
        Vector((0.0, -0.104, 0.056)),
        Vector((0.0, -0.126, 0.044)),
        Vector((0.0, -0.132, 0.034)),
    ]
    add_lofted_tube(bm_mask, snout_pts, [0.044, 0.038, 0.028, 0.018], [0.040, 0.034, 0.026, 0.016], segs=28)
    # Beveled vertical nasal bridge shield rising between goggles
    add_beveled_box(bm_mask, (0.0, -0.104, 0.096), (0.024, 0.028, 0.052), bevel=0.004, segs=2, rot_euler=(-0.18, 0.0, 0.0))
    # Bronze central filter grill & ventral exhaust valve
    add_cylinder(bm_bronze, (0.0, -0.132, 0.036), 0.016, 0.018, 0.014, segs=28, rot_euler=(math.pi * 0.5 + 0.32, 0.0, 0.0))
    for gi in range(3):
        add_beveled_box(bm_bronze, (0.0, -0.136, 0.044 - gi * 0.008), (0.024, 0.006, 0.003), bevel=0.0008, segs=1)

    for sx in (-1.0, 1.0):
        # Polarized black optical goggle lens + chamfered bronze ocular bezel ring (eye Z≈0.106, X≈±0.034)
        g_pos = Vector((sx * 0.036, -0.096, 0.106))
        g_rot = (math.pi * 0.5, 0.0, sx * -0.22)
        add_cylinder(bm_mask,   g_pos + Vector((0, 0.005, 0)), 0.024, 0.026, 0.020, segs=28, rot_euler=g_rot)
        add_cylinder(bm_bronze, g_pos + Vector((0, -0.004, 0)), 0.023, 0.024, 0.008, segs=28, rot_euler=g_rot)
        add_cylinder(bm_lens,   g_pos + Vector((0, -0.007, 0)), 0.019, 0.019, 0.005, segs=28, rot_euler=g_rot)

        # Twin cheek Antiox canister filter pods + sweeping corrugated bronze respirator conduits wrapping to jaw!
        pod_p = Vector((sx * 0.056, -0.088, 0.044))
        add_cylinder(bm_mask, pod_p, 0.018, 0.020, 0.034, segs=24, rot_euler=(math.pi * 0.5 + 0.25, 0.0, sx * -0.58))
        add_cylinder(bm_bronze, pod_p + Vector((sx * 0.008, -0.014, -0.004)), 0.014, 0.015, 0.010, segs=24, rot_euler=(math.pi * 0.5 + 0.25, 0.0, sx * -0.58))
        tube_pts = [
            Vector((sx * 0.062, -0.072, 0.046)),
            Vector((sx * 0.082, -0.034, 0.042)),
            Vector((sx * 0.084,  0.012, 0.048)),
            Vector((sx * 0.068,  0.048, 0.064)),
        ]
        add_lofted_tube(bm_bronze, tube_pts, [0.0085] * 4, [0.0085] * 4, segs=24)
        # Side goggle temple retention strap wrapping around cranium
        strap_pts = [
            Vector((sx * 0.054, -0.086, 0.108)),
            Vector((sx * 0.084, -0.040, 0.110)),
            Vector((sx * 0.092,  0.014, 0.112)),
            Vector((sx * 0.078,  0.064, 0.108)),
        ]
        add_lofted_tube(bm_mask, strap_pts, [0.005] * 4, [0.011] * 4, segs=24)

    obj_mask = finalize_bm("KelDor_MaskBody", bm_mask, mat_mask, box_uv=True, uv_scale=6.0)
    obj_bronze = finalize_bm("KelDor_MaskBronze", bm_bronze, mat_bronze, box_uv=True, uv_scale=6.0)
    obj_lens = finalize_bm("KelDor_GoggleLenses", bm_lens, mat_goggle, box_uv=True, uv_scale=8.0)

    out_path = HEADS_DIR / "head_keldor.glb"
    export_glb(mesh_objs + [obj_ridge, obj_mask, obj_bronze, obj_lens], out_path)
    return out_path


# ---------------------------------------------------------------------------
# 4-7. Modular Episode III Jedi Beards & Padawan Braid (assets/characters/jedi_facial/)
# ---------------------------------------------------------------------------

def build_jedi_facial_assets(tex: dict[str, str]) -> list[Path]:
    """Builds 3 BVH-conformed sculpted Jedi beards + 3-strand woven Padawan braid."""
    clear_scene()
    ref_objs = import_glb_objects(HEADS_DIR / "head_mh_male_young.glb")
    ref_meshes = [o for o in ref_objs if o.type == "MESH"]
    bvh = build_bvh_from_meshes(ref_meshes)

    mat_hair = make_pbr_mat(
        "Hair_Facial", tex["hair_bc"], tex["hair_r"], tex["hair_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.0, roughness=0.64,
    )
    mat_clasp = make_pbr_mat(
        "Padawan_BronzeClasp", tex["bronze_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.86, 0.68, 0.36, 1.0), metallic=0.90, roughness=0.25,
    )
    mat_band = make_pbr_mat(
        "Padawan_RedBand", None, None, None,
        base_color=(0.68, 0.14, 0.10, 1.0), metallic=0.10, roughness=0.45,
    )

    jaw_origin = Vector((0.0, -0.012, 0.048))
    outputs: list[Path] = []

    def build_beard_mesh(style: str, out_name: str) -> Path:
        """Sculpts an anatomical jawline-conformed Jedi beard shell directly from the MakeHuman head topology!"""
        head_mesh_obj = None
        for o in ref_meshes:
            if "head" in o.name.lower() and "eye" not in o.name.lower() and "brow" not in o.name.lower() and "lash" not in o.name.lower():
                head_mesh_obj = o
                break
        if head_mesh_obj is None:
            head_mesh_obj = max(ref_meshes, key=lambda o: len(o.data.vertices))

        bm = bmesh.new()
        bm.from_mesh(head_mesh_obj.data)
        bmesh.ops.transform(bm, matrix=head_mesh_obj.matrix_world, verts=bm.verts)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()

        def beard_weight(co: Vector) -> float:
            # MakeHuman head space: -Y is front face, Z≈0.106 eyes, Z≈0.072 nose tip, Z≈0.044 lips, Z≈0.008 chin bottom.
            ax = abs(co.x)
            y = co.y
            z = co.z
            if y > 0.015 or z > 0.105 or z < -0.025:
                return 0.0
            # Carve clean anatomical mouth opening so BOTH upper & lower lips remain cleanly visible!
            mouth_d = ((ax / 0.032) ** 2) + (((z - 0.041) / 0.0155) ** 2)
            if mouth_d < 1.0 and y < -0.056:
                return 0.0
            # Mustache zone neatly above upper lip (Z in 0.052..0.065, |X| <= 0.039, front face Y < -0.064)
            stache = 0.0
            if y < -0.062 and 0.052 <= z <= 0.065 and ax <= 0.039:
                st_u = max(0.0, 1.0 - (ax / 0.039) ** 2)
                st_v = math.sin(min(1.0, max(0.0, (z - 0.052) / 0.013)) * math.pi)
                stache = st_u * st_v

            # Chin & lower-jaw contour
            if style == "quigon":
                # Sculpted goatee + soul patch + chin fullness + sideburns
                chin_w = max(0.0, 1.0 - (ax / 0.042) ** 2.2) if (y < -0.048 and -0.008 <= z <= 0.036) else 0.0
                sb_w = max(0.0, 1.0 - ((ax - 0.068) / 0.014) ** 2) if (-0.028 <= y <= 0.004 and 0.045 <= z <= 0.098) else 0.0
                return max(stache, chin_w, sb_w * 0.60)
            elif style == "short":
                # Close-cropped tactical Jedi Knight jawline beard & mustache
                jaw_top = 0.034 + ax * 0.36
                if y < -0.012 and -0.010 <= z <= jaw_top and ax <= 0.075:
                    u = max(0.0, 1.0 - (ax / 0.075) ** 2.6)
                    v = math.sin(min(1.0, max(0.0, (z + 0.010) / max(0.02, jaw_top + 0.010))) * math.pi)
                    return max(stache * 0.85, u * v * 0.72)
                return stache * 0.85
            else:
                # Episode III Obi-Wan Kenobi full sculpted beard, clean cheek slope & neat mustache!
                jaw_top = 0.036 + ax * 0.44
                if y < 0.004 and -0.014 <= z <= jaw_top and ax <= 0.080:
                    u = max(0.0, 1.0 - (ax / 0.080) ** 2.8)
                    v = min(1.0, max(0.0, (jaw_top - z) / 0.016)) * min(1.0, max(0.0, (z + 0.014) / 0.020))
                    return max(stache, u * v)
                return stache

        # Keep only faces belonging to the beard region
        del_faces = []
        for f in bm.faces:
            fc = f.calc_center_median()
            if beard_weight(fc) < 0.14:
                del_faces.append(f)
        if del_faces:
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")

        # Subdivide once for ultra-smooth organic beard silhouette
        if len(bm.edges) > 0:
            bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=1, use_grid_fill=True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

        # Inflate smoothly along outward normals + sculpt Episode III tapered chin fullness & subtle hair-lock ripples
        max_thick = 0.0088 if style == "obiwan" else (0.0105 if style == "quigon" else 0.0046)
        for v in bm.verts:
            w = beard_weight(v.co)
            flute = 0.90 + 0.10 * math.sin(v.co.x * 280.0 + v.co.z * 28.0)
            out_n = v.normal.normalized() if v.normal.length > 0.01 else Vector((v.co.x, v.co.y, -0.2)).normalized()
            disp = out_n * (0.0014 + max_thick * (w ** 0.75) * flute)
            # Natural chin drop taper for Obi-Wan / Qui-Gon
            if v.co.z < 0.022 and abs(v.co.x) < 0.048 and v.co.y < -0.045:
                chin_k = (1.0 - abs(v.co.x) / 0.048) * max(0.0, (0.022 - v.co.z) / 0.032)
                drop = (0.014 if style == "quigon" else (0.010 if style == "obiwan" else 0.0025)) * chin_k
                disp.z -= drop
                disp.y -= drop * 0.22
            v.co += disp

        # Smooth perimeter gently & build spike-free closed inner shell + stitched border walls!
        bmesh.ops.smooth_vert(bm, verts=list(bm.verts), factor=0.58, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bmesh.ops.smooth_vert(bm, verts=list(bm.verts), factor=0.45, use_axis_x=True, use_axis_y=True, use_axis_z=True)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        orig_verts = list(bm.verts)
        orig_faces = list(bm.faces)
        orig_edges = list(bm.edges)
        inner_map: dict[int, bmesh.types.BMVert] = {}
        for v in orig_verts:
            n_out = v.normal.normalized() if v.normal.length > 0.01 else Vector((0.0, -1.0, 0.0))
            inner_map[v.index] = bm.verts.new(v.co - n_out * 0.0065)
        for f in orig_faces:
            try:
                bm.faces.new([inner_map[v.index] for v in reversed(f.verts)])
            except ValueError:
                pass
        for e in orig_edges:
            if len(e.link_faces) == 1:
                v0, v1 = e.verts[0], e.verts[1]
                try:
                    bm.faces.new([v0, v1, inner_map[v1.index], inner_map[v0.index]])
                except ValueError:
                    pass
        # Assign clean cylindrical vertical UVs for downward hair strand flow
        uv_layer = bm.loops.layers.uv.verify()
        for f in bm.faces:
            for l in f.loops:
                co = l.vert.co
                u = math.atan2(co.x, max(0.01, -co.y)) * 1.8 + 0.5
                v_coord = co.z * 9.5
                l[uv_layer].uv = (u, v_coord)

        obj = finalize_bm(f"Beard_{style}", bm, mat_hair, box_uv=False)
        out_p = FACIAL_DIR / out_name
        export_glb([obj], out_p)
        bpy.data.objects.remove(obj, do_unlink=True)
        return out_p

    outputs.append(build_beard_mesh("obiwan", "beard_obiwan.glb"))
    outputs.append(build_beard_mesh("quigon", "beard_quigon.glb"))
    outputs.append(build_beard_mesh("short", "beard_short.glb"))

    # 7. Episode II/III Woven Padawan Braid behind right ear (-X in Blender, draping down to chest!)
    bm_braid = bmesh.new()
    bm_clasp = bmesh.new()
    bm_band = bmesh.new()
    spine_pts = [
        Vector((-0.076,  0.012,  0.088)),
        Vector((-0.082,  0.002,  0.042)),
        Vector((-0.084, -0.014, -0.012)),
        Vector((-0.082, -0.032, -0.072)),
        Vector((-0.078, -0.044, -0.132)),
        Vector((-0.075, -0.048, -0.188)),
        Vector((-0.073, -0.046, -0.232)),
    ]
    # 3 helical interwoven strands forming an authentic braided cord
    for phase_i in range(3):
        ph0 = phase_i * (2.0 * math.pi / 3.0)
        s_pts = []
        rads = []
        n_samp = 28
        for k in range(n_samp):
            u = k / float(n_samp - 1)
            seg_f = u * (len(spine_pts) - 1)
            idx = min(int(seg_f), len(spine_pts) - 2)
            frac = seg_f - idx
            base_p = spine_pts[idx].lerp(spine_pts[idx + 1], frac)
            ang = ph0 + u * 11.0 * math.pi
            off = Vector((math.cos(ang) * 0.0036, math.sin(ang) * 0.0036, 0.0))
            s_pts.append(base_p + off)
            rads.append(0.0038 if u < 0.88 else 0.0038 * (1.0 - (u - 0.88) / 0.14))
        add_lofted_tube(bm_braid, s_pts, rads, rads, segs=16, uv_v_scale=3.0)

    # Metallic Padawan clasp rings + crimson honor band near tip
    for u_ring, is_red in ((0.22, False), (0.64, True), (0.86, False)):
        seg_f = u_ring * (len(spine_pts) - 1)
        idx = min(int(seg_f), len(spine_pts) - 2)
        rp = spine_pts[idx].lerp(spine_pts[idx + 1], seg_f - idx)
        add_cylinder(bm_band if is_red else bm_clasp, rp, 0.0076, 0.0076, 0.014, segs=24, rot_euler=(0.12, 0.0, 0.0))

    obj_braid = finalize_bm("Padawan_Braid", bm_braid, mat_hair, box_uv=False)
    obj_clasp = finalize_bm("Padawan_Clasps", bm_clasp, mat_clasp, box_uv=True, uv_scale=12.0)
    obj_band = finalize_bm("Padawan_Band", bm_band, mat_band, box_uv=True, uv_scale=12.0)
    braid_out = FACIAL_DIR / "padawan_braid.glb"
    export_glb([obj_braid, obj_clasp, obj_band], braid_out)
    outputs.append(braid_out)
    return outputs


# ---------------------------------------------------------------------------
# 8 & 9. Phase II Clone Tactical Chest Rig & ARC Dual Pauldron (assets/characters/clone_gear/)
# ---------------------------------------------------------------------------

def build_clone_v1310_gear(tex: dict[str, str]) -> list[Path]:
    clear_scene()
    clone_objs = import_glb_objects(CLONE_GLB)
    clone_meshes = [o for o in clone_objs if o.type == "MESH"]
    # Restrict BVH to torso (|X| <= 0.22 m) so arms don't distort chest/shoulder fitting!
    torso_bvh = build_bvh_from_meshes(clone_meshes, x_filter=0.22)

    mat_leather = make_pbr_mat(
        "Gear_Leather", tex["leather_bc"], tex["leather_r"], tex["leather_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.04, roughness=0.62,
    )
    mat_plast = make_pbr_mat(
        "Gear_WhitePlastoid", tex["plastoid_bc"], tex["plastoid_r"], tex["plastoid_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.04, roughness=0.34, coat=0.32,
    )
    mat_legion = make_pbr_mat(
        "Gear_LegionAccent", tex["plastoid_bc"], tex["plastoid_r"], tex["plastoid_n"],
        base_color=(0.11, 0.30, 0.68, 1.0), metallic=0.05, roughness=0.38, coat=0.28,
    )
    mat_metal = make_pbr_mat(
        "Gear_Gunmetal", tex["gun_bc"], tex["gun_r"], tex["bronze_n"],
        base_color=(0.32, 0.34, 0.38, 1.0), metallic=0.88, roughness=0.32,
    )
    mat_silver = make_pbr_mat(
        "Gear_Silver", tex["plastoid_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.82, 0.84, 0.88, 1.0), metallic=0.94, roughness=0.20,
    )

    def conform_strap(raw_pts: list[Vector], clearance: float = 0.008) -> list[Vector]:
        out = []
        for p in raw_pts:
            cref = Vector((0.0, 0.012, p.z))
            sp, _ = surface_outside_bvh(torso_bvh, cref, p - cref, clearance=clearance, fallback_r=(p - cref).length)
            out.append(sp)
        return out

    def sweep_flat_strap(bm: bmesh.types.BMesh, pts: list[Vector], width: float = 0.036, thick: float = 0.008) -> None:
        n = len(pts)
        rings = []
        for i, p in enumerate(pts):
            t = (pts[min(n - 1, i + 1)] - pts[max(0, i - 1)]).normalized()
            out_n = (p - Vector((0.0, 0.012, p.z))).normalized()
            out_n = (out_n - t * out_n.dot(t)).normalized()
            side = t.cross(out_n).normalized()
            hw, ht = width * 0.5, thick * 0.5
            ring = [
                bm.verts.new(p - side * hw - out_n * ht),
                bm.verts.new(p + side * hw - out_n * ht),
                bm.verts.new(p + side * hw + out_n * ht),
                bm.verts.new(p - side * hw + out_n * ht),
            ]
            rings.append(ring)
        for i in range(n - 1):
            r0, r1 = rings[i], rings[i + 1]
            for k in range(4):
                kn = (k + 1) % 4
                try:
                    bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
                except ValueError:
                    pass

    # --- Asset 8: Tactical Chest Pouch Rig & Cross-Bandolier (clone_gear_chest_rig.glb) ---
    bm_lth = bmesh.new()
    bm_met = bmesh.new()
    bm_sil = bmesh.new()
    bm_leg = bmesh.new()

    # Cross-chest bandolier straps (densely sampled & BVH-conformed cleanly outside Phase II breastplate!)
    for sx in (-1.0, 1.0):
        ctrl = [
            Vector((sx * 0.108, -0.105, 1.452)),
            Vector((sx * 0.086, -0.132, 1.422)),
            Vector((sx * 0.056, -0.156, 1.388)),
            Vector((sx * 0.024, -0.168, 1.352)),
            Vector((-sx * 0.014, -0.172, 1.314)),
            Vector((-sx * 0.056, -0.170, 1.276)),
            Vector((-sx * 0.102, -0.156, 1.240)),
            Vector((-sx * 0.146, -0.122, 1.206)),
            Vector((-sx * 0.178, -0.062, 1.186)),
            Vector((-sx * 0.186,  0.022, 1.182)),
            Vector((-sx * 0.154,  0.126, 1.212)),
            Vector((-sx * 0.072,  0.200, 1.292)),
            Vector((sx * 0.036,   0.208, 1.378)),
            Vector((sx * 0.106,   0.148, 1.448)),
        ]
        spts = conform_strap(ctrl, clearance=0.0155)
        sweep_flat_strap(bm_lth, spts, width=0.036, thick=0.009)

    # Central sternum metallic harness lock ring & 3-cell beveled tactical ammo pouch bank!
    p_stern, _ = surface_outside_bvh(torso_bvh, Vector((0.0, 0.012, 1.335)), Vector((0.0, -1.0, 0.0)), clearance=0.020, fallback_r=0.150)
    add_beveled_box(bm_met, p_stern + Vector((0, -0.005, 0.008)), (0.064, 0.018, 0.044), bevel=0.003, segs=2)
    add_cylinder(bm_sil, p_stern + Vector((0, -0.014, 0.008)), 0.014, 0.014, 0.008, segs=24, rot_euler=(math.pi * 0.5, 0.0, 0.0))

    # Three lower-chest ammo pouches snugly mounted outside the curved abdominal plate (X = -0.080, 0.0, +0.080, Z = 1.224)
    for px in (-0.080, 0.0, 0.080):
        d_p = Vector((px * 4.2, -0.96, 0.0)).normalized()
        sp, _ = surface_outside_bvh(torso_bvh, Vector((0.0, 0.012, 1.224)), d_p, clearance=0.024, fallback_r=0.155)
        yaw = math.atan2(px, 0.16) * 0.55
        out_dir = Vector((math.sin(yaw), -math.cos(yaw), 0.0))
        add_beveled_box(bm_lth, sp + out_dir * 0.014, (0.056, 0.036, 0.082), bevel=0.005, segs=2, rot_euler=(0.06, 0.0, yaw))
        # Beveled LegionAccent pouch flap cap + brushed silver snap stud!
        add_beveled_box(bm_leg, sp + out_dir * 0.019 + Vector((0, 0, 0.024)), (0.058, 0.034, 0.032), bevel=0.004, segs=2, rot_euler=(0.06, 0.0, yaw))
        add_cylinder(bm_sil, sp + out_dir * 0.037 + Vector((0, 0, 0.014)), 0.0055, 0.0055, 0.005, segs=24, rot_euler=(math.pi * 0.5, 0.0, yaw))

    # Left pectoral radio comm-mic clip + twin silver energy canisters on right clavicle
    p_mic, _ = surface_outside_bvh(torso_bvh, Vector((0.0, 0.012, 1.388)), Vector((0.52, -0.86, 0.0)), clearance=0.013, fallback_r=0.142)
    add_beveled_box(bm_met, p_mic + Vector((0, -0.010, 0)), (0.034, 0.022, 0.050), bevel=0.003, segs=2, rot_euler=(-0.12, 0.0, 0.25))
    add_cylinder(bm_sil, p_mic + Vector((0.008, -0.016, 0.038)), 0.0022, 0.0014, 0.056, segs=24)

    for ci, cx_off in enumerate((-0.072, -0.098)):
        p_can, _ = surface_outside_bvh(torso_bvh, Vector((0.0, 0.012, 1.386)), Vector((cx_off * 6.0, -0.92, 0.0)), clearance=0.014, fallback_r=0.142)
        add_cylinder(bm_sil, p_can + Vector((0, -0.010, 0)), 0.0105, 0.0105, 0.064, segs=24, rot_euler=(-0.16, 0.14, 0.0))
        add_cylinder(bm_met, p_can + Vector((0, -0.014, 0.026)), 0.0115, 0.0115, 0.010, segs=24, rot_euler=(-0.16, 0.14, 0.0))

    rig_objs = [
        finalize_bm("ChestRig_Leather", bm_lth, mat_leather, box_uv=True, uv_scale=6.0),
        finalize_bm("ChestRig_Metal", bm_met, mat_metal, box_uv=True, uv_scale=8.0),
        finalize_bm("ChestRig_Silver", bm_sil, mat_silver, box_uv=True, uv_scale=8.0),
        finalize_bm("ChestRig_LegionAccent", bm_leg, mat_legion, box_uv=True, uv_scale=6.0),
    ]
    rig_out = GEAR_DIR / "clone_gear_chest_rig.glb"
    export_glb(rig_objs, rig_out)
    for o in rig_objs:
        bpy.data.objects.remove(o, do_unlink=True)

    # --- Asset 9: ARC Trooper Dual Pauldron + Chest Trauma Plate (clone_gear_pauldron_arc.glb) ---
    bm_arc_lth = bmesh.new()
    bm_arc_wht = bmesh.new()
    bm_arc_leg = bmesh.new()
    bm_arc_sil = bmesh.new()

    # Ribbed armored gorget collar wrapping cleanly around neck base (Z≈1.462..1.490)
    gorget_pts = []
    for k in range(33):
        ang = (2.0 * math.pi * k) / 32.0
        gx = math.sin(ang) * 0.106
        gy = -math.cos(ang) * 0.104 + 0.010
        gz = 1.468 + (0.012 if math.cos(ang) < 0 else -0.008)
        gorget_pts.append(Vector((gx, gy, gz)))
    add_lofted_tube(bm_arc_lth, gorget_pts, [0.018] * len(gorget_pts), [0.022] * len(gorget_pts), segs=24)

    # Symmetrical ARC Trooper Dual Curved Shoulder Wings centered cleanly OVER TOP of both shoulder bells!
    for sx in (-1.0, 1.0):
        for layer_idx, (bm_dst, z_off, w_scale, thick) in enumerate((
            (bm_arc_lth, 0.000, 1.04, 0.011),
            (bm_arc_wht, 0.009, 0.95, 0.009),
            (bm_arc_leg, 0.016, 0.84, 0.008),
        )):
            w_pts = []
            rxs = []
            rys = []
            for s in range(7):
                u = s / 6.0  # 0=collar -> 1=outer shoulder overhang
                wx = sx * (0.092 + u * 0.175 * w_scale)
                wy = -0.010 + (u - 0.25) * 0.010
                wz = 1.498 + z_off - (u ** 1.55) * 0.058
                w_pts.append(Vector((wx, wy, wz)))
                # Note: along +-X tangent, rxs spans front-back width (Y) and rys spans vertical thickness (Z)!
                rxs.append((0.106 - u * 0.024) * w_scale)
                rys.append(thick)
            add_lofted_tube(bm_dst, w_pts, rxs, rys, segs=24, uv_v_scale=1.0)
        # Beveled metallic rank rivets along wing crease
        for ry in (-0.044, 0.0, 0.044):
            add_cylinder(bm_arc_sil, (sx * 0.148, -0.012 + ry, 1.504), 0.0055, 0.0055, 0.006, segs=24)

    # Iconic ARC Trooper angled Chest Trauma Plate (BVH-fitted over sternum!) + Twin drop straps & ammo pouch
    p_tr, _ = surface_outside_bvh(torso_bvh, Vector((0.0, 0.012, 1.356)), Vector((0.0, -1.0, 0.0)), clearance=0.016, fallback_r=0.148)
    add_beveled_box(bm_arc_wht, p_tr + Vector((0.0, -0.008, 0.0)), (0.146, 0.022, 0.118), bevel=0.008, segs=3, rot_euler=(-0.10, 0.0, 0.0))
    add_beveled_box(bm_arc_leg, p_tr + Vector((0.0, -0.016, 0.006)), (0.116, 0.012, 0.088), bevel=0.005, segs=2, rot_euler=(-0.10, 0.0, 0.0))
    # Brushed silver ARC Trooper rank bars on trauma plate
    for bi in range(4):
        add_beveled_box(bm_arc_sil, p_tr + Vector((-0.036 + bi * 0.024, -0.023, 0.028)), (0.014, 0.005, 0.022), bevel=0.001, segs=1, rot_euler=(-0.10, 0.0, 0.0))
    # Twin vertical leather straps connecting gorget cleanly over upper breastplate down to trauma plate
    for sx in (-1.0, 1.0):
        st_pts = conform_strap([
            Vector((sx * 0.056, -0.108, 1.466)),
            Vector((sx * 0.052, -0.142, 1.422)),
            Vector((sx * 0.048, -0.158, 1.376)),
        ], clearance=0.015)
        sweep_flat_strap(bm_arc_lth, st_pts, width=0.026, thick=0.008)

    arc_objs = [
        finalize_bm("ARCPauldron_Leather", bm_arc_lth, mat_leather, box_uv=True, uv_scale=6.0),
        finalize_bm("ARCPauldron_WhiteTrim", bm_arc_wht, mat_plast, box_uv=True, uv_scale=6.0),
        finalize_bm("ARCPauldron_LegionAccent", bm_arc_leg, mat_legion, box_uv=True, uv_scale=6.0),
        finalize_bm("ARCPauldron_Silver", bm_arc_sil, mat_silver, box_uv=True, uv_scale=8.0),
    ]
    arc_out = GEAR_DIR / "clone_gear_pauldron_arc.glb"
    export_glb(arc_objs, arc_out)
    return [rig_out, arc_out]


# ---------------------------------------------------------------------------
# 10 & 11. Interactive Temple Props: Holobook Cassette & Security Console
# ---------------------------------------------------------------------------

def build_temple_v1310_props(tex: dict[str, str]) -> list[Path]:
    outputs: list[Path] = []

    # --- Asset 10: Jedi Archives Holobook Cassette (temple_holobook_cassette.glb) ---
    clear_scene()
    mat_bronze = make_pbr_mat(
        "Holobook_BronzeSpine", tex["bronze_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.76, 0.58, 0.34, 1.0), metallic=0.88, roughness=0.28,
    )
    mat_crystal = make_pbr_mat(
        "Holobook_CyanCrystal", tex["holobook_emi"], None, None, emi_path=tex["holobook_emi"],
        base_color=(0.35, 0.84, 1.0, 1.0), metallic=0.08, roughness=0.14, coat=0.80, emi_strength=2.8,
    )
    bm_frame = bmesh.new()
    bm_crys = bmesh.new()
    # Chamfered outer spine & bronze top/bottom end-caps (0.22 x 0.044 x 0.28 m)
    add_beveled_box(bm_frame, (0.0, 0.0,  0.132), (0.228, 0.048, 0.022), bevel=0.004, segs=2)
    add_beveled_box(bm_frame, (0.0, 0.0, -0.132), (0.228, 0.048, 0.022), bevel=0.004, segs=2)
    add_beveled_box(bm_frame, (-0.106, 0.0, 0.0), (0.024, 0.050, 0.278), bevel=0.004, segs=2)
    # Recessed grip ridge bars along the antique bronze spine
    for k in range(5):
        add_beveled_box(bm_frame, (-0.118, 0.0, -0.072 + k * 0.036), (0.008, 0.034, 0.012), bevel=0.0018, segs=1)
    # Luminous beveled turquoise data crystal slab
    add_beveled_box(bm_crys, (0.010, 0.0, 0.0), (0.204, 0.034, 0.242), bevel=0.005, segs=2)

    o_fr = finalize_bm("Holobook_Spine", bm_frame, mat_bronze, box_uv=True, uv_scale=4.0)
    o_cr = finalize_bm("Holobook_Core", bm_crys, mat_crystal, box_uv=True, uv_scale=3.6)
    hb_out = PROPS_DIR / "temple_holobook_cassette.glb"
    export_glb([o_fr, o_cr], hb_out)
    outputs.append(hb_out)

    # --- Asset 11: Episode III Temple Security / Hangar Control Console (temple_security_console.glb) ---
    clear_scene()
    mat_dmarble = make_pbr_mat(
        "Console_DarkMarble", tex["dmarble_bc"], tex["dmarble_r"], tex["dmarble_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.05, roughness=0.22, coat=0.45,
    )
    mat_bronze = make_pbr_mat(
        "Console_Bronze", tex["bronze_bc"], tex["bronze_r"], tex["bronze_n"],
        base_color=(0.78, 0.60, 0.34, 1.0), metallic=0.88, roughness=0.28,
    )
    mat_gun = make_pbr_mat(
        "Console_Gunmetal", tex["gun_bc"], tex["gun_r"], tex["bronze_n"],
        base_color=(0.24, 0.26, 0.30, 1.0), metallic=0.84, roughness=0.34,
    )
    mat_screen = make_pbr_mat(
        "Console_AurebeshScreen", tex["console_emi"], None, None, emi_path=tex["console_emi"],
        base_color=(0.12, 0.28, 0.42, 1.0), metallic=0.10, roughness=0.12, coat=0.85, emi_strength=2.6,
    )
    mat_status = make_pbr_mat(
        "Console_StatusBeacon", None, None, None,
        base_color=(0.15, 0.92, 0.68, 1.0), metallic=0.1, roughness=0.18,
        emi_color=(0.15, 0.95, 0.72, 1.0), emi_strength=4.2,
    )

    bm_m = bmesh.new()
    bm_b = bmesh.new()
    bm_g = bmesh.new()
    bm_s = bmesh.new()
    bm_st = bmesh.new()

    # Stepped Nero Marquina dark-marble octagonal/beveled plinth (Z = 0.00..0.16)
    add_beveled_box(bm_m, (0.0, 0.0, 0.04), (0.76, 0.60, 0.08), bevel=0.015, segs=3)
    add_beveled_box(bm_b, (0.0, 0.0, 0.10), (0.68, 0.52, 0.04), bevel=0.010, segs=2)
    # Tapered sculptural pedestal column with fluted bronze corner ribs (Z = 0.12..0.96)
    add_beveled_box(bm_m, (0.0, 0.02, 0.54), (0.54, 0.38, 0.84), bevel=0.028, segs=3)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            add_cylinder(bm_b, (sx * 0.255, 0.02 + sy * 0.175, 0.54), 0.022, 0.018, 0.82, segs=24)
        # Side cooling louver banks
        for lk in range(6):
            add_beveled_box(bm_g, (sx * 0.274, 0.02, 0.32 + lk * 0.075), (0.016, 0.22, 0.024), bevel=0.004, segs=2)

    # Angled upper command housing & recessed Aurebesh touch deck (+0.52 rad tilts top surface cleanly TOWARD -Y user!)
    deck_mat = Matrix.Translation(Vector((0.0, -0.02, 1.04))) @ Euler((0.52, 0.0, 0.0), "XYZ").to_matrix().to_4x4()

    def add_deck_box(bm_dst: bmesh.types.BMesh, local_c, size, bevel: float = 0.004, segs: int = 2) -> None:
        tmp = bmesh.new()
        bmesh.ops.create_cube(tmp, size=1.0)
        bmesh.ops.scale(tmp, vec=Vector(size), verts=tmp.verts)
        if bevel > 0.0:
            bmesh.ops.bevel(tmp, geom=list(tmp.edges), offset=bevel, segments=segs, affect="EDGES", clamp_overlap=True)
        bmesh.ops.transform(tmp, matrix=deck_mat @ Matrix.Translation(Vector(local_c)), verts=tmp.verts)
        vm = [bm_dst.verts.new(v.co) for v in tmp.verts]
        for f in tmp.faces:
            try:
                bm_dst.faces.new([vm[v.index] for v in f.verts])
            except ValueError:
                pass
        tmp.free()

    add_deck_box(bm_g, (0.0, 0.0, 0.0), (0.70, 0.50, 0.14), bevel=0.018, segs=3)
    add_deck_box(bm_b, (0.0, 0.0, 0.005), (0.73, 0.52, 0.055), bevel=0.012, segs=2)
    # Dual illuminated Aurebesh glass screens proudly seated on top deck face (+0.074 local Z)
    add_deck_box(bm_s, (-0.155, 0.035, 0.074), (0.27, 0.25, 0.014), bevel=0.003, segs=1)
    add_deck_box(bm_s, ( 0.155, 0.035, 0.074), (0.27, 0.25, 0.014), bevel=0.003, segs=1)
    # Tactile bronze key row cleanly below screens along lower front lip
    for ki in range(7):
        add_deck_box(bm_b, (-0.24 + ki * 0.08, -0.165, 0.076), (0.052, 0.038, 0.020), bevel=0.003, segs=2)
    # Elevated status holo-beacon ring at rear crest (changes color live on Blackout / Hangar Trigger!)
    add_cylinder(bm_b, (0.0, 0.20, 1.24), 0.078, 0.068, 0.06, segs=32)
    add_cylinder(bm_st, (0.0, 0.20, 1.295), 0.058, 0.058, 0.055, segs=32)

    o_m = finalize_bm("Console_Marble", bm_m, mat_dmarble, box_uv=True, uv_scale=1.6)
    o_b = finalize_bm("Console_Bronze", bm_b, mat_bronze, box_uv=True, uv_scale=3.0)
    o_g = finalize_bm("Console_Gunmetal", bm_g, mat_gun, box_uv=True, uv_scale=3.0)
    o_s = finalize_bm("Console_Screens", bm_s, mat_screen, box_uv=True, uv_scale=3.4)
    o_st = finalize_bm("Console_StatusRing", bm_st, mat_status, box_uv=True, uv_scale=4.0)
    con_out = PROPS_DIR / "temple_security_console.glb"
    export_glb([o_m, o_b, o_g, o_s, o_st], con_out)
    outputs.append(con_out)
    return outputs


# ---------------------------------------------------------------------------
# EEVEE Multi-Panel Close-Up Audit Sheet Renderer
# ---------------------------------------------------------------------------

def render_audit_sheet() -> None:
    """Renders 6 EEVEE close-ups to scratch/v1310_assets_blender_audit.png for visual verification."""
    panels = [
        ("TOGRUTA + ZABRAK + KEL DOR HEADS", [
            (HEADS_DIR / "head_togruta.glb", (-0.28, 0.0, 0.0), (0, 0, 0.20)),
            (HEADS_DIR / "head_zabrak.glb",  ( 0.00, 0.0, 0.0), (0, 0, 0.0)),
            (HEADS_DIR / "head_keldor.glb",  ( 0.28, 0.0, 0.0), (0, 0, -0.20)),
        ], (0.0, -1.16, 0.14), (0.0, 0.0, 0.07)),
        ("OBI-WAN BEARD + PADAWAN BRAID ON HEAD", [
            (HEADS_DIR / "head_mh_male_young.glb", (0.0, 0.0, 0.0), (0, 0, 0.28)),
            (FACIAL_DIR / "beard_obiwan.glb",      (0.0, 0.0, 0.0), (0, 0, 0.28)),
            (FACIAL_DIR / "padawan_braid.glb",     (0.0, 0.0, 0.0), (0, 0, 0.28)),
        ], (0.0, -0.46, 0.08), (0.0, 0.0, 0.03)),
        ("CLONE CHEST POUCH RIG ON PHASE II ARMOR", [
            (CLONE_GLB, (0.0, 0.0, 0.0), (0, 0, 0.30)),
            (GEAR_DIR / "clone_gear_chest_rig.glb", (0.0, 0.0, 0.0), (0, 0, 0.30)),
        ], (0.0, -0.88, 1.34), (0.0, 0.0, 1.30)),
        ("ARC TROOPER DUAL PAULDRON ON PHASE II ARMOR", [
            (CLONE_GLB, (0.0, 0.0, 0.0), (0, 0, -0.30)),
            (GEAR_DIR / "clone_gear_pauldron_arc.glb", (0.0, 0.0, 0.0), (0, 0, -0.30)),
        ], (0.0, -0.96, 1.48), (0.0, 0.0, 1.39)),
        ("JEDI ARCHIVES HOLOBOOK CASSETTE", [
            (PROPS_DIR / "temple_holobook_cassette.glb", (0.0, 0.0, 0.0), (0.18, -0.14, 0.55)),
        ], (0.0, -0.46, 0.06), (0.0, 0.0, 0.0)),
        ("TEMPLE WING SECURITY / HANGAR CONSOLE", [
            (PROPS_DIR / "temple_security_console.glb", (0.0, 0.0, 0.0), (0, 0, 0.38)),
        ], (0.0, -1.68, 1.38), (0.0, 0.0, 0.72)),
    ]

    imgs = []
    for idx, (label, items, cam_pos, tgt_pos) in enumerate(panels):
        clear_scene()
        sc = bpy.context.scene
        sc.render.engine = "BLENDER_EEVEE"
        sc.render.resolution_x = 560
        sc.render.resolution_y = 420
        sc.render.image_settings.file_format = "PNG"
        sc.view_settings.view_transform = "AgX"
        world = bpy.data.worlds.new("AuditW")
        sc.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.032, 0.042, 0.064, 1.0)
            bg.inputs["Strength"].default_value = 0.7

        for path, loc, rot in items:
            objs = import_glb_objects(path)
            root = bpy.data.objects.new(f"Root_{path.stem}", None)
            sc.collection.objects.link(root)
            for o in objs:
                if o.parent is None:
                    o.parent = root
            root.location = Vector(loc)
            root.rotation_euler = Euler(rot, "XYZ")

        # 3-point studio lighting
        for lname, lloc, energy, col in (
            ("Key", (1.6, -2.2, 2.5), 110.0, (1.0, 0.94, 0.86)),
            ("Fill", (-1.8, -1.8, 1.6), 48.0, (0.65, 0.82, 1.0)),
            ("Rim", (0.0, 2.0, 2.6), 85.0, (0.78, 0.88, 1.0)),
        ):
            ld = bpy.data.lights.new(lname, type="AREA")
            ld.energy = energy
            ld.color = col
            ld.size = 1.2
            lo = bpy.data.objects.new(lname, ld)
            sc.collection.objects.link(lo)
            lo.location = Vector(lloc)
            lo.rotation_euler = (Vector(tgt_pos) - lo.location).to_track_quat("-Z", "Y").to_euler()

        cam_d = bpy.data.cameras.new("Cam")
        cam_d.lens = 50.0
        cam_o = bpy.data.objects.new("Cam", cam_d)
        sc.collection.objects.link(cam_o)
        cam_o.location = Vector(cam_pos)
        cam_o.rotation_euler = (Vector(tgt_pos) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        sc.camera = cam_o

        tmp_png = TEX_CACHE / f"audit_p{idx}.png"
        sc.render.filepath = str(tmp_png)
        bpy.ops.render.render(write_still=True)
        imgs.append((label, Image.open(tmp_png).convert("RGB")))

    cw, ch = 560, 420
    pad = 8
    sheet = Image.new("RGB", (cw * 3 + pad * 4, ch * 2 + pad * 3), (12, 15, 22))
    dr = ImageDraw.Draw(sheet)
    for idx, (label, im) in enumerate(imgs):
        c, r = idx % 3, idx // 3
        x = pad + c * (cw + pad)
        y = pad + r * (ch + pad)
        sheet.paste(im, (x, y))
        dr.rectangle([x, y + ch - 26, x + cw, y + ch], fill=(8, 10, 16))
        dr.text((x + 10, y + ch - 20), label, fill=(238, 240, 246))
    sheet.save(AUDIT_OUT, optimize=True)
    print(f"[AUDIT] Saved {AUDIT_OUT}")


def main() -> None:
    print("=== Building Order 66 v1.31.0 Film-Reference 3D Assets ===")
    tex = generate_textures()
    build_head_togruta(tex)
    build_head_zabrak(tex)
    build_head_keldor(tex)
    build_jedi_facial_assets(tex)
    build_clone_v1310_gear(tex)
    build_temple_v1310_props(tex)
    render_audit_sheet()
    if TEX_CACHE.exists():
        shutil.rmtree(TEX_CACHE, ignore_errors=True)
    print("V1310_ASSETS_DONE")


if __name__ == "__main__":
    main()
