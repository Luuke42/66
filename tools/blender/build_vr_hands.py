"""Order 66: Fall of the Temple (v1.4.0) — Film-Reference AAA VR Hands Pipeline.

Builds 6 bespoke film-reference, 22-bone rigged VR forearm + gauntlet + 5-finger hand GLBs
aligned cleanly to the OpenXR "grip" pose origin (0, 0, 0) so BOTH the DC-15S blaster pistol
grip and Lightsaber hilts sit naturally in the cupped palm at identity (ZERO -24 deg hacks!):
  - assets/characters/vr_hands/vr_hand_trooper_r.glb     (501st Phase II vambrace + articulated black glove)
  - assets/characters/vr_hands/vr_hand_trooper_l.glb
  - assets/characters/vr_hands/vr_hand_jedi_r.glb        (Cream woven Jedi tunic cuff + matte espresso leather glove)
  - assets/characters/vr_hands/vr_hand_jedi_l.glb
  - assets/characters/vr_hands/vr_hand_jedi_robed_r.glb  (Dark-brown wool outer robe sleeve + inner tunic cuff + leather glove)
  - assets/characters/vr_hands/vr_hand_jedi_robed_l.glb

Canonical exported coordinate convention (Blender (x,y,z)_B -> glTF/Godot (x,z,-y)_G):
  - Origin (0, 0, 0) : Cupped palm grip centerline (DC-15S pistol grip & saber hilt attach at identity)
  - Godot -Z (B +Y)  : Fingers & forearm pointing forward toward target
  - Godot +Y (B +Z)  : Radial / thumb edge pointing up (vertical saber hilt / pistol grip axis)
  - Godot +X (B +X)  : Dorsal (back) of Right Hand / Palm (inner face) of Left Hand

Replaces flat octagonal cut-off caps with tapered inner cuff linings + smooth vertex-alpha
fade-out sleeves at the proximal end. Renders _renders/char_vr_hands_audit.png for visual sign-off.
"""

from __future__ import annotations

import argparse
import math
import shutil
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from PIL import Image, ImageDraw, ImageEnhance

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
DC15S_GLB = ROOT / "assets" / "weapons" / "dc15s_blaster.glb"
HILT_GLB = ROOT / "assets" / "weapons" / "hilt_guardian.glb"
OUT_DIR = ROOT / "assets" / "characters" / "vr_hands"
OUT_RENDER = ROOT / "_renders" / "char_vr_hands_audit.png"

MAX_HAND_MB = 3.5
FINGER_NAMES = ("Thumb", "Index", "Middle", "Ring", "Pinky")
TMP_DIR = Path(tempfile.mkdtemp(prefix="order66_vr_hands_"))


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def smoothstep(e0: float, e1: float, x: float) -> float:
    if e1 == e0:
        return 1.0 if x >= e1 else 0.0
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3.0 - 2.0 * t)


def set_smooth_shading(obj: bpy.types.Object) -> None:
    mesh = obj.data
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


# ==============================================================================
# PROCEDURAL + SOURCE-DERIVED AAA PBR TEXTURES
# ==============================================================================


def _sobel_normal_from_height(height: np.ndarray, strength: float, out_path: Path) -> Path:
    tl = np.roll(np.roll(height, 1, axis=0), 1, axis=1)
    tc = np.roll(height, 1, axis=0)
    tr = np.roll(np.roll(height, 1, axis=0), -1, axis=1)
    ml = np.roll(height, 1, axis=1)
    mr = np.roll(height, -1, axis=1)
    bl = np.roll(np.roll(height, -1, axis=0), 1, axis=1)
    bc = np.roll(height, -1, axis=0)
    br = np.roll(np.roll(height, -1, axis=0), -1, axis=1)
    dx = ((tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl)) / 8.0
    dy = ((bl + 2.0 * bc + br) - (tl + 2.0 * tc + tr)) / 8.0
    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(nx)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    arr = np.empty((height.shape[0], height.shape[1], 3), dtype=np.uint8)
    arr[:, :, 0] = np.clip((nx * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip((ny * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip((nz * inv_l * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr, mode="RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def _load_packed(path: Path, colorspace: str, name: str) -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=False)
    img.name = name
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def make_pbr_mat(
    name: str,
    bc_path: Path | None = None,
    n_path: Path | None = None,
    r_path: Path | None = None,
    bc_fallback=(0.5, 0.5, 0.5, 1.0),
    rough_val: float = 0.65,
    metal_val: float = 0.0,
    normal_strength: float = 1.0,
    use_vertex_alpha_fade: bool = False,
    double_sided: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (520, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (160, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = bc_fallback
    bsdf.inputs["Roughness"].default_value = rough_val
    bsdf.inputs["Metallic"].default_value = metal_val

    bc_tex_node = None
    if bc_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-380, 280)
        tex.image = _load_packed(bc_path, "sRGB", f"{name}_BC")
        bc_tex_node = tex
        if not use_vertex_alpha_fade:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if r_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-380, 0)
        tex.image = _load_packed(r_path, "Non-Color", f"{name}_R")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

    if n_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-560, -280)
        tex.image = _load_packed(n_path, "Non-Color", f"{name}_N")
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-160, -280)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if use_vertex_alpha_fade:
        # Link BOTH Color (via Multiply with RGB=1.0) AND Alpha so Blender glTF 2.0 exporter writes COLOR_0 RGBA cleanly!
        vcol = nt.nodes.new("ShaderNodeVertexColor")
        vcol.location = (-380, -480)
        vcol.layer_name = "Col"
        mix_mul = nt.nodes.new("ShaderNodeMix")
        mix_mul.data_type = "RGBA"
        mix_mul.blend_type = "MULTIPLY"
        mix_mul.location = (-100, 220)
        mix_mul.inputs["Factor"].default_value = 1.0
        if bc_tex_node is not None:
            nt.links.new(bc_tex_node.outputs["Color"], mix_mul.inputs["A"])
        else:
            mix_mul.inputs["A"].default_value = bc_fallback
        nt.links.new(vcol.outputs["Color"], mix_mul.inputs["B"])
        nt.links.new(mix_mul.outputs["Result"], bsdf.inputs["Base Color"])
        nt.links.new(vcol.outputs["Alpha"], bsdf.inputs["Alpha"])
        mat.blend_method = "BLEND" if hasattr(mat, "blend_method") else "BLEND"
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"

    if double_sided:
        mat.use_backface_culling = False
    else:
        mat.use_backface_culling = True

    return mat


def gen_jedi_leather_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate matte full-grain espresso leather PBR maps (roughness ~0.65, metallic 0.0)."""
    bc_p = TMP_DIR / "vr_jedi_leather_bc.png"
    n_p = TMP_DIR / "vr_jedi_leather_n.png"
    r_p = TMP_DIR / "vr_jedi_leather_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6641)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy

    pebble = np.fft.irfft2(fft * np.exp(-f2 / (0.14 ** 2)), s=(size, size)).astype(np.float32)
    pebble /= max(float(pebble.std()), 1e-5)
    dome = 1.0 - np.clip(np.abs(pebble) * 0.65, 0.0, 1.0)
    crease = np.fft.irfft2(fft * np.exp(-f2 / (0.020 ** 2)), s=(size, size)).astype(np.float32)
    crease /= max(float(crease.std()), 1e-5)
    pores = np.fft.irfft2(fft * np.exp(-f2 / (0.30 ** 2)), s=(size, size)).astype(np.float32)
    pores /= max(float(pores.std()), 1e-5)

    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    seam = np.exp(-((v - 0.12) / 0.005) ** 2) + np.exp(-((v - 0.88) / 0.005) ** 2)
    stitch = np.clip(np.sin(u * 2.0 * math.pi * 48.0), 0.0, 1.0)
    h = np.clip(0.50 + dome * 0.28 + crease * 0.07 + pores * 0.04 + seam * (0.32 * stitch - 0.22) * 0.22, 0.0, 1.0)

    # Rich warm dark espresso leather (zero glossy blue-plastic tint)
    r = np.clip((0.165 + (h - 0.5) * 0.080 + crease * 0.015) * 255.0, 18, 108)
    g = np.clip((0.115 + (h - 0.5) * 0.060 + crease * 0.011) * 255.0, 12, 80)
    b = np.clip((0.082 + (h - 0.5) * 0.042 + crease * 0.008) * 255.0, 9, 58)
    tm = np.clip(seam * stitch, 0.0, 1.0)
    r = r * (1.0 - 0.42 * tm) + 115.0 * 0.42 * tm
    g = g * (1.0 - 0.42 * tm) + 88.0 * 0.42 * tm
    b = b * (1.0 - 0.42 * tm) + 64.0 * 0.42 * tm

    Image.fromarray(np.stack([r, g, b], axis=-1).astype(np.uint8), mode="RGB").save(bc_p, optimize=True)
    _sobel_normal_from_height(h, 3.4, n_p)
    # Matte leather roughness ~0.65 (range [0.58, 0.76], metallic 0.0)
    r_arr = np.clip(0.73 - 0.14 * dome - 0.03 * crease + 0.05 * seam, 0.58, 0.78)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def gen_jedi_tunic_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate woven oatmeal/cream Episode III Jedi tunic linen PBR textures."""
    bc_p = TMP_DIR / "vr_jedi_tunic_bc.png"
    n_p = TMP_DIR / "vr_jedi_tunic_n.png"
    r_p = TMP_DIR / "vr_jedi_tunic_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6642)
    u = np.arange(size, dtype=np.float32)[None, :] * (96.0 / size)
    v = np.arange(size, dtype=np.float32)[:, None] * (96.0 / size)
    warp = np.sin((u - np.floor(u)) * math.pi) ** 0.75
    weft = np.sin((v - np.floor(v)) * math.pi) ** 0.75
    checker = 0.5 + 0.5 * np.sin((u + v) * math.pi)
    weave = checker * warp + (1.0 - checker) * weft

    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    slub = np.fft.irfft2(fft * np.exp(-f2 / (0.04 ** 2)), s=(size, size)).astype(np.float32)
    slub /= max(float(slub.std()), 1e-5)
    h = np.clip(0.50 + (weave - 0.5) * 0.48 + slub * 0.09, 0.0, 1.0)

    ao = np.clip(0.86 + 0.24 * h, 0.76, 1.08)
    r = np.clip((0.76 + slub * 0.025) * ao * 255.0, 90, 226)
    g = np.clip((0.70 + slub * 0.022) * ao * 255.0, 82, 214)
    b = np.clip((0.60 + slub * 0.018) * ao * 255.0, 70, 192)
    Image.fromarray(np.stack([r, g, b], axis=-1).astype(np.uint8), mode="RGB").save(bc_p, optimize=True)
    _sobel_normal_from_height(h, 3.0, n_p)
    r_arr = np.clip(0.90 - 0.08 * h, 0.80, 0.94)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def gen_jedi_wool_robe_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate dark-brown 2/2 diagonal twill wool PBR maps matching jedi_body_male.glb Outer rove."""
    bc_p = TMP_DIR / "vr_jedi_wool_bc.png"
    n_p = TMP_DIR / "vr_jedi_wool_n.png"
    r_p = TMP_DIR / "vr_jedi_wool_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6643)
    cells = 112
    u = np.arange(size, dtype=np.float32)[None, :] * (cells / float(size))
    v = np.arange(size, dtype=np.float32)[:, None] * (cells / float(size))
    wp = np.sin((u - np.floor(u)) * math.pi) ** 0.72
    wf = np.sin((v - np.floor(v)) * math.pi) ** 0.72
    ph = (u + v) * (2.0 * math.pi / 4.0)
    over = 0.5 + 0.5 * np.tanh(2.4 * np.sin(ph))
    yarn = over * (wp * (0.55 + 0.45 * np.sin(ph))) + (1.0 - over) * (wf * (0.55 - 0.45 * np.sin(ph)))

    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    slub = np.fft.irfft2(fft * np.exp(-f2 / (0.035 ** 2)), s=(size, size)).astype(np.float32)
    slub /= max(float(slub.std()), 1e-5)
    h = np.clip(0.50 + (yarn - 0.52) * 0.48 + slub * 0.08, 0.0, 1.0)

    ao = np.clip(0.86 + 0.24 * h, 0.74, 1.08)
    # Episode III Temple Jedi dark umber wool matching jedi_body_male.glb
    r = np.clip((0.235 + slub * 0.018) * ao * 255.0, 18, 96)
    g = np.clip((0.168 + slub * 0.014) * ao * 255.0, 12, 74)
    b = np.clip((0.122 + slub * 0.011) * ao * 255.0, 8, 56)
    Image.fromarray(np.stack([r, g, b], axis=-1).astype(np.uint8), mode="RGB").save(bc_p, optimize=True)
    _sobel_normal_from_height(h, 3.0, n_p)
    r_arr = np.clip(0.95 - 0.09 * h, 0.85, 0.97)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def gen_clone_armor_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate weathered Episode III 501st Legion Phase II vambrace plastoid PBR maps (roughness >= 0.42)."""
    bc_p = TMP_DIR / "vr_clone_armor_bc.png"
    n_p = TMP_DIR / "vr_clone_armor_n.png"
    r_p = TMP_DIR / "vr_clone_armor_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6644)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    scuff = np.fft.irfft2(fft * np.exp(-f2 / (0.04 ** 2)), s=(size, size)).astype(np.float32)
    scuff /= max(float(scuff.std()), 1e-5)
    fine = np.fft.irfft2(fft * np.exp(-f2 / (0.16 ** 2)), s=(size, size)).astype(np.float32)
    fine /= max(float(fine.std()), 1e-5)

    # UV layout: v in [0, 1] runs proximal (0) -> distal wrist cuff (1); outer wrist band sits at v in [0.56, 0.68]
    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]

    blue_band = ((v > 0.56) & (v < 0.68)).astype(np.float32)
    # Authentic battle chipping along the painted 501st blue stripe
    chip = np.clip((scuff * 0.7 + fine * 0.5) - 0.65, 0.0, 1.0)
    blue_mask = np.clip(blue_band * (1.0 - chip * 1.4), 0.0, 1.0)

    # Subtle recessed vambrace side seam lines at u = 0.25 & u = 0.75 + wrist groove at v = 0.72
    seam_u = np.exp(-((u - 0.25) / 0.004) ** 2) + np.exp(-((u - 0.75) / 0.004) ** 2)
    seam_v = np.exp(-((v - 0.72) / 0.005) ** 2)
    seam = np.clip(seam_u + seam_v, 0.0, 1.0)

    # Controlled off-white plastoid (max ~0.82 so never blown-out/emissive) + 501st royal cobalt blue
    grime = np.clip(scuff * 0.045 + fine * 0.022, -0.07, 0.06)
    wr = np.clip(0.79 - grime - seam * 0.30, 0.22, 0.84)
    wg = np.clip(0.79 - grime - seam * 0.30, 0.22, 0.84)
    wb = np.clip(0.80 - grime - seam * 0.28, 0.24, 0.85)

    br, bg, bb = 0.14, 0.34, 0.72  # Authentic Episode III 501st cobalt blue
    r = wr * (1.0 - blue_mask) + (br - grime * 0.5) * blue_mask
    g = wg * (1.0 - blue_mask) + (bg - grime * 0.5) * blue_mask
    b = wb * (1.0 - blue_mask) + (bb - grime * 0.5) * blue_mask

    bc_arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(bc_arr, mode="RGB").save(bc_p, optimize=True)

    h = np.clip(0.55 - seam * 0.38 - np.clip(scuff - 0.8, 0.0, 1.0) * 0.10 + fine * 0.02, 0.0, 1.0)
    _sobel_normal_from_height(h, 2.8, n_p)

    # Strictly >= 0.42 roughness on white plastoid (R1 P2-27), rougher on battle scuffs & blue paint
    r_arr = np.clip(0.45 + blue_mask * 0.14 + np.clip(scuff, 0.0, 1.5) * 0.10 + seam * 0.24, 0.42, 0.82)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def gen_clone_glove_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate articulated charcoal-black matte tactical Clone glove & ribbed undersuit PBR maps."""
    bc_p = TMP_DIR / "vr_clone_glove_bc.png"
    n_p = TMP_DIR / "vr_clone_glove_n.png"
    r_p = TMP_DIR / "vr_clone_glove_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6645)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    grain = np.fft.irfft2(fft * np.exp(-f2 / (0.16 ** 2)), s=(size, size)).astype(np.float32)
    grain /= max(float(grain.std()), 1e-5)

    # Subtle tactical ribbed weave so Clone glove is visibly crisp and readable against dark backgrounds!
    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    ribs = 0.5 + 0.5 * np.sin(v * 2.0 * math.pi * 42.0)
    hex_grip = 0.5 + 0.5 * np.sin(u * 2.0 * math.pi * 32.0) * np.sin(v * 2.0 * math.pi * 32.0)
    h = np.clip(0.50 + (ribs - 0.5) * 0.24 + (hex_grip - 0.5) * 0.14 + grain * 0.08, 0.0, 1.0)

    # Tactical charcoal-black (~0.11..0.17 instead of crushed 0.04 void-black so silhouette & fingers read clearly!)
    lum = np.clip(0.125 + (h - 0.5) * 0.075, 0.06, 0.22)
    bc_arr = np.clip(np.stack([lum * 0.98, lum * 1.00, lum * 1.06], axis=-1) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(bc_arr, mode="RGB").save(bc_p, optimize=True)
    _sobel_normal_from_height(h, 3.2, n_p)
    r_arr = np.clip(0.72 - (h - 0.5) * 0.16, 0.58, 0.84)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def gen_clone_bodyglove_textures(size: int = 512) -> tuple[Path, Path, Path]:
    """Generate woven matte-satin rubberized tactical Clone bodyglove PBR maps for FPV corrugated sleeves."""
    bc_p = TMP_DIR / "vr_clone_bodyglove_bc.png"
    n_p = TMP_DIR / "vr_clone_bodyglove_n.png"
    r_p = TMP_DIR / "vr_clone_bodyglove_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6646)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    rubber = np.fft.irfft2(fft * np.exp(-f2 / (0.18 ** 2)), s=(size, size)).astype(np.float32)
    rubber /= max(float(rubber.std()), 1e-5)
    scuff = np.fft.irfft2(fft * np.exp(-f2 / (0.045 ** 2)), s=(size, size)).astype(np.float32)
    scuff /= max(float(scuff.std()), 1e-5)

    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    # Subtle woven neoprene/elastomer diagonal twill micro-pattern + fine circumferential micro-ribs
    twill = 0.5 + 0.5 * np.sin((u * 96.0 + v * 96.0) * math.pi) * np.sin((u * 96.0 - v * 96.0) * math.pi)
    micro_rib = 0.5 + 0.5 * np.sin(v * 2.0 * math.pi * 64.0)
    h = np.clip(0.50 + (twill - 0.5) * 0.20 + (micro_rib - 0.5) * 0.22 + rubber * 0.08, 0.0, 1.0)

    # Readable tactical slate-charcoal bodyglove (~0.095..0.155) so 3D sculpted ribs catch rim highlights crisply
    lum = np.clip(0.115 + (h - 0.5) * 0.055 + scuff * 0.012, 0.06, 0.19)
    bc_arr = np.clip(np.stack([lum * 0.97, lum * 1.00, lum * 1.05], axis=-1) * 255.0, 0, 255).astype(np.uint8)
    Image.fromarray(bc_arr, mode="RGB").save(bc_p, optimize=True)
    _sobel_normal_from_height(h, 3.0, n_p)
    r_arr = np.clip(0.66 - (micro_rib - 0.5) * 0.14 - scuff * 0.04, 0.50, 0.78)
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), mode="L").save(r_p, optimize=True)
    return bc_p, n_p, r_p


def _loft_axial_tube(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radii: list[tuple[float, float]],
    segments: int,
    axis_dir: Vector,
    up_hint: Vector,
    cap_start: bool = False,
    cap_end: bool = False,
    shape_fn=None,
    uv_v_list: list[float] | None = None,
    uv_v_range: tuple[float, float] = (0.0, 1.0),
    mat_index: int = 0,
    axial_shift_fn=None,
) -> tuple[list[list[bmesh.types.BMVert]], list[bmesh.types.BMVert]]:
    """Loft a twist-free tube using a fixed axis_dir tangent frame (safe for inward-returning armor collar rims!)."""
    uv_layer = bm.loops.layers.uv.verify()
    tangent = axis_dir.normalized()
    side = tangent.cross(up_hint)
    if side.length < 1e-4:
        side = tangent.cross(Vector((0.0, 1.0, 0.0)))
    side.normalize()
    up = side.cross(tangent).normalized()

    rings: list[list[bmesh.types.BMVert]] = []
    all_verts: list[bmesh.types.BMVert] = []
    n_pts = len(points)
    for i, pt in enumerate(points):
        rx, ry = radii[i]
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            lx = math.cos(ang) * rx
            ly = math.sin(ang) * ry
            if shape_fn is not None:
                lx, ly = shape_fn(i, ang, lx, ly, rx, ry)
            shift = axial_shift_fn(i, ang) if axial_shift_fn is not None else 0.0
            v = bm.verts.new(pt + side * lx + up * ly + tangent * shift)
            ring.append(v)
            all_verts.append(v)
        rings.append(ring)

    v0_uv, v1_uv = uv_v_range
    for i in range(n_pts - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        va = uv_v_list[i] if uv_v_list is not None else (v0_uv + (v1_uv - v0_uv) * (i / float(n_pts - 1)))
        vb = uv_v_list[i + 1] if uv_v_list is not None else (v0_uv + (v1_uv - v0_uv) * ((i + 1) / float(n_pts - 1)))
        for s in range(segments):
            sn = (s + 1) % segments
            ua = s / float(segments)
            ub = (s + 1) / float(segments)
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = (ua, va)
            f.loops[1][uv_layer].uv = (ub, va)
            f.loops[2][uv_layer].uv = (ub, vb)
            f.loops[3][uv_layer].uv = (ua, vb)

    if cap_start:
        c0 = bm.verts.new(points[0])
        all_verts.append(c0)
        va = uv_v_list[0] if uv_v_list is not None else v0_uv
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[0][sn], rings[0][s], c0))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = ((s + 1) / float(segments), va)
            f.loops[1][uv_layer].uv = (s / float(segments), va)
            f.loops[2][uv_layer].uv = (0.5, va)

    if cap_end:
        c1 = bm.verts.new(points[-1])
        all_verts.append(c1)
        vb = uv_v_list[-1] if uv_v_list is not None else v1_uv
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[-1][s], rings[-1][sn], c1))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = (s / float(segments), vb)
            f.loops[1][uv_layer].uv = ((s + 1) / float(segments), vb)
            f.loops[2][uv_layer].uv = (0.5, vb)

    return rings, all_verts


# ==============================================================================
# CANONICAL 22-BONE VR HAND RIG (EXACT OPENXR GRIP POSE ORIGIN)
# ==============================================================================


def build_vr_hand_armature(side: str, style: str) -> bpy.types.Object:
    """Build exact 22-bone VRHandRig_{side} aligned to OpenXR grip pose origin (0, 0, 0).

    Right hand coordinates (mirrored across X for Left hand):
      - Origin (0,0,0) sits dead-center inside the cupped palm grip cylinder.
      - DC-15S pistol grip (x in [-0.014, 0.015], y in [-0.034, 0.025], z in [-0.044, 0.030])
        and Lightsaber hilt (r = 0.018m along +Z, z in [-0.14, 0.14]) BOTH seat naturally at IDENTITY!
    """
    m = 1.0 if side == "Right" else -1.0
    is_trooper = (style == "trooper")

    def pt(x: float, y: float, z: float) -> Vector:
        return Vector((x * m, y, z))

    arm_data = bpy.data.armatures.new(f"VRHandRig_{side}")
    arm_obj = bpy.data.objects.new(f"VRHandRig_{side}", arm_data)
    bpy.context.scene.collection.objects.link(arm_obj)
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    # Natural slight downward forearm pitch on Jedi (~12 deg) so holding an identity +Z lightsaber feels like a
    # natural saber grip without -24 deg weapon hacks, while Trooper stays horizontal along the DC-15S bore axis!
    fa_head = pt(0.018, -0.320, -0.022 if is_trooper else -0.052)
    wrist_p = pt(0.020, -0.084, -0.014)
    palm_tail = pt(0.023, -0.014, -0.008)

    b_fa = eb.new(f"{side}ForeArm")
    b_fa.head = fa_head
    b_fa.tail = wrist_p

    b_hand = eb.new(f"{side}Hand")
    b_hand.parent = b_fa
    b_hand.head = wrist_p
    b_hand.tail = palm_tail

    # 5 anatomical fingers tuned so VRHandVisual._apply_finger_curls() wraps concentrically around (0,0,z)!
    # Thumb sits high along upper radial edge (+Z) so when curled it locks cleanly ABOVE Index onto the upper hilt/grip
    # without ever crossing through the middle finger. Trooper Index aligns cleanly inside the DC-15S trigger guard!
    finger_defs = {
        "Thumb": [
            pt(0.020, -0.024, 0.028 if is_trooper else 0.032),
            pt(0.015, 0.002, 0.044 if is_trooper else 0.049),
            pt(0.007, 0.026, 0.056 if is_trooper else 0.062),
            pt(-0.002, 0.046, 0.064 if is_trooper else 0.070),
            pt(-0.010, 0.061, 0.069 if is_trooper else 0.075),
        ],
        "Index": [
            pt(0.023, 0.020 if is_trooper else 0.008, 0.028 if is_trooper else 0.030),
            pt(0.017, 0.056 if is_trooper else 0.043, 0.029 if is_trooper else 0.030),
            pt(0.011, 0.081 if is_trooper else 0.068, 0.029 if is_trooper else 0.029),
            pt(0.005, 0.100 if is_trooper else 0.087, 0.028 if is_trooper else 0.028),
            pt(0.000, 0.115 if is_trooper else 0.102, 0.027 if is_trooper else 0.027),
        ],
        "Middle": [
            pt(0.024, 0.007, 0.004 if is_trooper else 0.009),
            pt(0.017, 0.044, 0.003 if is_trooper else 0.008),
            pt(0.009, 0.070, 0.002 if is_trooper else 0.007),
            pt(0.003, 0.091, 0.001 if is_trooper else 0.006),
            pt(-0.002, 0.107, 0.000 if is_trooper else 0.005),
        ],
        "Ring": [
            pt(0.024, 0.002, -0.016 if is_trooper else -0.012),
            pt(0.017, 0.036, -0.017 if is_trooper else -0.013),
            pt(0.010, 0.060, -0.018 if is_trooper else -0.014),
            pt(0.004, 0.079, -0.019 if is_trooper else -0.015),
            pt(-0.001, 0.093, -0.020 if is_trooper else -0.016),
        ],
        "Pinky": [
            pt(0.022, -0.004, -0.036 if is_trooper else -0.032),
            pt(0.016, 0.024, -0.037 if is_trooper else -0.033),
            pt(0.010, 0.044, -0.038 if is_trooper else -0.034),
            pt(0.005, 0.059, -0.039 if is_trooper else -0.035),
            pt(0.000, 0.072, -0.040 if is_trooper else -0.036),
        ],
    }

    for fname in FINGER_NAMES:
        pts = finger_defs[fname]
        parent_b = b_hand
        for i in range(4):
            bn = eb.new(f"{side}Hand{fname}{i + 1}")
            bn.parent = parent_b
            bn.head = pts[i]
            bn.tail = pts[i + 1]
            parent_b = bn

    # Align bone rolls cleanly
    for bn in eb:
        bn.align_roll(Vector((0.0, 0.0, 1.0)))

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    return arm_obj


# ==============================================================================
# SCULPTED GEOMETRY BUILDERS (>= 24 SEGMENTS, BEVELED, TAPERED FADE CUFFS)
# ==============================================================================


def _loft_sculpted_tube(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radii: list[tuple[float, float]],
    segments: int,
    up_hint: Vector,
    cap_start: bool = False,
    cap_end: bool = False,
    shape_fn=None,
    uv_v_range: tuple[float, float] = (0.0, 1.0),
    mat_index: int = 0,
) -> tuple[list[list[bmesh.types.BMVert]], list[bmesh.types.BMVert]]:
    """Loft a smooth sculpted anatomical tube and assign clean cylindrical UVs via loop layer."""
    uv_layer = bm.loops.layers.uv.verify()
    rings: list[list[bmesh.types.BMVert]] = []
    all_verts: list[bmesh.types.BMVert] = []
    n_pts = len(points)

    for i, pt in enumerate(points):
        if i == 0:
            tangent = (points[1] - points[0]).normalized()
        elif i == n_pts - 1:
            tangent = (points[-1] - points[-2]).normalized()
        else:
            tangent = (points[i + 1] - points[i - 1]).normalized()

        side = tangent.cross(up_hint)
        if side.length < 1e-4:
            side = tangent.cross(Vector((0.0, 1.0, 0.0)))
        side.normalize()
        up = side.cross(tangent).normalized()

        rx, ry = radii[i]
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments
            lx = math.cos(ang) * rx
            ly = math.sin(ang) * ry
            if shape_fn is not None:
                lx, ly = shape_fn(i, ang, lx, ly, rx, ry)
            v = bm.verts.new(pt + side * lx + up * ly)
            ring.append(v)
            all_verts.append(v)
        rings.append(ring)

    v0_uv, v1_uv = uv_v_range
    for i in range(n_pts - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        va = v0_uv + (v1_uv - v0_uv) * (i / float(n_pts - 1))
        vb = v0_uv + (v1_uv - v0_uv) * ((i + 1) / float(n_pts - 1))
        for s in range(segments):
            sn = (s + 1) % segments
            ua = s / float(segments)
            ub = (s + 1) / float(segments)
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = (ua, va)
            f.loops[1][uv_layer].uv = (ub, va)
            f.loops[2][uv_layer].uv = (ub, vb)
            f.loops[3][uv_layer].uv = (ua, vb)

    if cap_start:
        t0 = (points[1] - points[0]).normalized()
        c0 = bm.verts.new(points[0] - t0 * (min(radii[0]) * 0.35))
        all_verts.append(c0)
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[0][sn], rings[0][s], c0))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = ((s + 1) / float(segments), v0_uv)
            f.loops[1][uv_layer].uv = (s / float(segments), v0_uv)
            f.loops[2][uv_layer].uv = (0.5, v0_uv)

    if cap_end:
        t1 = (points[-1] - points[-2]).normalized()
        c1 = bm.verts.new(points[-1] + t1 * (min(radii[-1]) * 0.55))
        all_verts.append(c1)
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[-1][s], rings[-1][sn], c1))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = (s / float(segments), v1_uv)
            f.loops[1][uv_layer].uv = ((s + 1) / float(segments), v1_uv)
            f.loops[2][uv_layer].uv = (0.5, v1_uv)

    return rings, all_verts


def _assign_weights_from_hints(
    obj: bpy.types.Object,
    arm: bpy.types.Object,
    side: str,
    hints: list[tuple[int, dict[str, float]]],
) -> None:
    vg_cache: dict[str, bpy.types.VertexGroup] = {}

    def get_vg(name: str) -> bpy.types.VertexGroup:
        if name not in vg_cache:
            vg_cache[name] = obj.vertex_groups.new(name=name)
        return vg_cache[name]

    for v_idx, wdict in hints:
        items = [(k, w) for k, w in wdict.items() if w > 1e-4]
        if not items:
            items = [(f"{side}ForeArm", 1.0)]
        items.sort(key=lambda kv: kv[1], reverse=True)
        items = items[:4]
        tot = sum(w for _, w in items) or 1.0
        for bn, w in items:
            get_vg(bn).add([v_idx], w / tot, "REPLACE")


def _bake_sleeve_alpha_fade(obj: bpy.types.Object, y_solid: float, y_zero: float) -> None:
    """Bake smooth vertex-alpha fade-out (1.0 -> 0.0) along proximal forearm sleeve (replaces flat cap!)."""
    mesh = obj.data
    while len(mesh.color_attributes) > 0:
        mesh.color_attributes.remove(mesh.color_attributes[0])
    ca = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color = ca
    mesh.color_attributes.render_color_index = 0
    verts = mesh.vertices
    loops = mesh.loops
    for li in range(len(loops)):
        y = verts[loops[li].vertex_index].co.y
        alpha = smoothstep(y_zero, y_solid, y)
        ca.data[li].color = (1.0, 1.0, 1.0, alpha)
    mesh.update()


def build_sculpted_glove_mesh(
    name: str,
    arm: bpy.types.Object,
    side: str,
    mat_glove: bpy.types.Material,
    is_trooper: bool,
) -> bpy.types.Object:
    """Build AAA sculpted anatomical glove (>= 24 segments, beveled knuckles, joint creases, palm cup)."""
    m = 1.0 if side == "Right" else -1.0
    bm = bmesh.new()
    hints_raw: list[tuple[bmesh.types.BMVert, dict[str, float]]] = []

    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    palm_p = b_h.tail_local.copy()
    fore_dir = (wrist_p - b_fa.head_local).normalized()
    hand_dir = (palm_p - wrist_p).normalized()

    # Dorsal normal (+X for Right, -X for Left)
    dorsal = Vector((m, 0.0, 0.0))

    # 1. Wrist gauntlet cuff (extending cleanly inside forearm sleeve) -> sculpted anatomical palm -> MCP knuckles
    cuff_pts = [
        wrist_p - fore_dir * 0.068,                        # 0: recessed sleeve overlap
        wrist_p - fore_dir * 0.052,                        # 1: flared leather cuff rim (Jedi) / wrist seal (Clone)
        wrist_p - fore_dir * 0.036,                        # 2: gauntlet wrist strap 1
        wrist_p - fore_dir * 0.020,                        # 3: gauntlet wrist strap 2
        wrist_p - fore_dir * 0.004,                        # 4: wrist crease
        wrist_p + hand_dir * 0.020,                        # 5: palm heel
        wrist_p + hand_dir * 0.048,                        # 6: mid-metacarpal palm
        wrist_p + hand_dir * 0.074,                        # 7: dorsal knuckle bar
        wrist_p + hand_dir * 0.092,                        # 8: MCP knuckle arch
        wrist_p + hand_dir * 0.102,                        # 9: distal knuckle bevel
    ]
    # Note: with up_hint = dorsal (+X on Right), side = tangent x dorsal -> along -Z (pinky->index), up = dorsal!
    # So rx = palm width (Z-span, index-to-pinky), ry = palm thickness (X-span, dorsal-to-palm)!
    if is_trooper:
        cuff_radii = [
            (0.033, 0.029),
            (0.033, 0.028),
            (0.032, 0.027),
            (0.031, 0.025),
            (0.031, 0.023),
            (0.036, 0.021),
            (0.043, 0.0185),
            (0.045, 0.0170),
            (0.041, 0.0145),
            (0.032, 0.0105),
        ]
    else:
        cuff_radii = [
            (0.035, 0.031),
            (0.040, 0.035),   # Flared leather cuff rim
            (0.037, 0.032),   # Raised leather wrist strap 1
            (0.036, 0.030),   # Raised leather wrist strap 2
            (0.032, 0.024),   # Wrist taper
            (0.037, 0.021),   # Palm heel
            (0.044, 0.0185),  # Sculpted palm
            (0.046, 0.0175),  # Dorsal knuckle bar
            (0.042, 0.0145),  # MCP web
            (0.033, 0.0105),  # Knuckle bevel cap
        ]

    def _palm_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        if ri >= 5:
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.84) * rx
            ly = sy * (abs(sa) ** 0.88) * ry
            if sa < 0.0:
                # Subtle natural cupped palm recess so grip/hilt nests snugly without clipping
                cup = 0.22 * (1.0 - min(1.0, abs(ca) * 1.35)) * (-sa)
                ly += ry * cup
            else:
                # Raised dorsal knuckle guard ridge + metacarpal tendon sculpting
                if ri == 7:
                    ly += ry * (0.16 + 0.06 * math.cos(ca * math.pi * 4.0)) * sa
                elif ri == 6:
                    ly += ry * (0.05 * math.cos(ca * math.pi * 4.0)) * sa
        elif (not is_trooper) and ri in (2, 3):
            # Subtle raised leather gauntlet cuff strap ridge
            ly *= 1.06
            lx *= 1.05
        return lx, ly

    _, palm_verts = _loft_sculpted_tube(
        bm,
        cuff_pts,
        cuff_radii,
        segments=28,
        up_hint=dorsal,
        cap_start=True,
        cap_end=True,
        shape_fn=_palm_shape,
        uv_v_range=(0.0, 1.0),
    )
    for v in palm_verts:
        proj = (v.co - wrist_p).dot(fore_dir)
        w_h = smoothstep(-0.036, 0.016, proj)
        hints_raw.append((v, {f"{side}Hand": w_h, f"{side}ForeArm": 1.0 - w_h}))

    # 2. Sculpted beveled MCP knuckle domes on Index/Middle/Ring/Pinky metacarpal heads
    for fname, kr in (("Index", 0.0112), ("Middle", 0.0118), ("Ring", 0.0108), ("Pinky", 0.0096)):
        k_p = arm.data.bones[f"{side}Hand{fname}1"].head_local.copy()
        k_center = k_p - hand_dir * 0.006 + dorsal * 0.0068
        k_pts = [k_center - hand_dir * 0.009, k_center, k_center + hand_dir * 0.008]
        k_rads = [(kr * 0.72, kr * 0.45), (kr * 0.96, kr * 0.62), (kr * 0.68, kr * 0.42)]
        _, kv = _loft_sculpted_tube(bm, k_pts, k_rads, segments=24, up_hint=dorsal, cap_start=True, cap_end=True)
        for v in kv:
            hints_raw.append((v, {f"{side}Hand": 1.0}))

    # 3. Five AAA beveled 24-segment articulated fingers (joint creases, dorsal knuckle bevels, flat grip pads)
    finger_rads = {
        "Thumb":  (0.0140, 0.0122, 0.0108, 0.0088),
        "Index":  (0.0112, 0.0098, 0.0085, 0.0070),
        "Middle": (0.0116, 0.0102, 0.0088, 0.0072),
        "Ring":   (0.0108, 0.0094, 0.0081, 0.0066),
        "Pinky":  (0.0094, 0.0082, 0.0071, 0.0058),
    }
    for fname in FINGER_NAMES:
        rads = finger_rads[fname]
        b1 = arm.data.bones[f"{side}Hand{fname}1"]
        b2 = arm.data.bones[f"{side}Hand{fname}2"]
        b3 = arm.data.bones[f"{side}Hand{fname}3"]
        b4 = arm.data.bones[f"{side}Hand{fname}4"]
        p0 = b1.head_local.copy()
        p1 = b2.head_local.copy()
        p2 = b3.head_local.copy()
        p3 = b4.head_local.copy()
        p4 = b4.tail_local.copy()
        d0 = (p1 - p0).normalized()

        pts = [
            p0 - d0 * 0.013,           # 0: palm root meld
            p0,                        # 1: MCP knuckle
            p0.lerp(p1, 0.46),         # 2: proximal phalanx shaft
            p0.lerp(p1, 0.85),         # 3: pre-PIP crease
            p1,                        # 4: PIP knuckle bevel
            p1.lerp(p2, 0.22),         # 5: post-PIP crease
            p1.lerp(p2, 0.62),         # 6: middle phalanx shaft
            p2,                        # 7: DIP knuckle bevel
            p2.lerp(p3, 0.58),         # 8: distal grip pad
            p3.lerp(p4, 0.55),         # 9: fingertip
        ]
        r_list = [
            (rads[0] * 1.16, rads[0] * 1.04),
            (rads[0] * 1.04, rads[0] * 1.00),
            (rads[1] * 0.98, rads[1] * 0.92),
            (rads[1] * 0.93, rads[1] * 0.87),
            (rads[1] * 1.06, rads[1] * 1.02),
            (rads[2] * 0.95, rads[2] * 0.89),
            (rads[2] * 0.94, rads[2] * 0.89),
            (rads[2] * 1.00, rads[2] * 0.95),
            (rads[3] * 0.98, rads[3] * 0.86),
            (rads[3] * 0.72, rads[3] * 0.60),
        ]
        f_up = Vector((m * 0.65, -0.25, 0.72)).normalized() if fname == "Thumb" else dorsal

        def _f_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            ca, sa = math.cos(ang), math.sin(ang)
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.86) * rx
            ly = sy * (abs(sa) ** 0.90) * ry
            if sa < 0.0 and ri in (2, 6, 8, 9):
                ly *= 0.84  # Tactile flat palmar grip pad
            elif sa > 0.0 and ri in (1, 4, 7):
                ly *= 1.12  # Sculpted dorsal knuckle bevel ridge
            return lx, ly

        _, f_verts = _loft_sculpted_tube(
            bm, pts, r_list, segments=24, up_hint=f_up, cap_start=True, cap_end=True, shape_fn=_f_shape
        )
        dir1 = (p1 - p0).normalized()
        len1 = max(1e-4, (p1 - p0).length)
        dir2 = (p2 - p1).normalized()
        len2 = max(1e-4, (p2 - p1).length)
        dir3 = (p3 - p2).normalized()
        for v in f_verts:
            t1 = (v.co - p0).dot(dir1)
            t2 = (v.co - p1).dot(dir2)
            t3 = (v.co - p2).dot(dir3)
            if t1 <= 0.010:
                w1 = smoothstep(-0.010, 0.010, t1)
                hints_raw.append((v, {f"{side}Hand": 1.0 - w1, f"{side}Hand{fname}1": w1}))
            elif t1 <= len1 - 0.008:
                hints_raw.append((v, {f"{side}Hand{fname}1": 1.0}))
            elif t2 <= 0.008:
                w2 = smoothstep(-0.008, 0.008, t2)
                hints_raw.append((v, {f"{side}Hand{fname}1": 1.0 - w2, f"{side}Hand{fname}2": w2}))
            elif t2 <= len2 - 0.007:
                hints_raw.append((v, {f"{side}Hand{fname}2": 1.0}))
            else:
                w3 = smoothstep(-0.007, 0.007, t3)
                hints_raw.append((v, {f"{side}Hand{fname}2": 1.0 - w3, f"{side}Hand{fname}3": w3}))

    # 4. Sculpted thenar web pad bridging palm cleanly into Thumb1
    th1 = arm.data.bones[f"{side}HandThumb1"].head_local.copy()
    th2 = arm.data.bones[f"{side}HandThumb2"].head_local.copy()
    thenar_pts = [
        wrist_p + hand_dir * 0.014 + (th1 - wrist_p) * 0.25,
        wrist_p + hand_dir * 0.036 + (th1 - wrist_p) * 0.62,
        th1.lerp(th2, 0.28),
    ]
    thenar_r = [(0.021, 0.015), (0.020, 0.014), (0.015, 0.012)]
    _, th_verts = _loft_sculpted_tube(bm, thenar_pts, thenar_r, segments=24, up_hint=dorsal, cap_start=True, cap_end=True)
    for v in th_verts:
        w_th = (1.0 - smoothstep(0.0, 0.034, (v.co - th1).length)) * 0.65
        hints_raw.append((v, {f"{side}Hand": 1.0 - w_th, f"{side}HandThumb1": w_th}))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    idx_hints = [(v.index, wd) for v, wd in hints_raw]

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_glove)
    set_smooth_shading(obj)
    _assign_weights_from_hints(obj, arm, side, idx_hints)
    return obj


def build_trooper_vambrace_meshes(
    arm: bpy.types.Object,
    side: str,
    mat_armor: bpy.types.Material,
    mat_armor_fade: bpy.types.Material,
    mat_us_fade: bpy.types.Material,
    mat_comm_dark: bpy.types.Material,
    mat_bodyglove: bpy.types.Material,
    mat_glove: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build AAA 501st Phase II forearm vambrace + dorsal hand-back plate + VR alpha-fade cuff +
    seamless desktop FPV forearm continuation meshes (FPV_CorrugatedSleeve, FPV_ElbowGuard, FPV_BicepCuff)."""
    m = 1.0 if side == "Right" else -1.0
    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    palm_p = b_h.tail_local.copy()
    fa_dir = (wrist_p - b_fa.head_local).normalized()
    hand_dir = (palm_p - wrist_p).normalized()
    dorsal = Vector((m, 0.0, 0.0))

    # --- 1. Opaque main 501st Phase II vambrace + beveled 3 mm inward-returning proximal collar + dorsal hand plate ---
    bm = bmesh.new()
    hints_raw: list[tuple[bmesh.types.BMVert, dict[str, float]]] = []

    # Twist-free axial loft from recessed proximal inner wall -> beveled 3 mm proximal collar rim ->
    # main Episode III Phase II forearm vambrace (y = -0.214 .. -0.086) -> distal beveled wrist cuff -> inner lining.
    # Sized so Left inner forearm (+X) at y=-0.115 sits at x ~ +0.056 (flush with WristHUD at x=0.060!).
    vam_pts = [
        wrist_p - fa_dir * 0.112,   # 0: deep proximal inner collar return (zero hollow gap at any angle!)
        wrist_p - fa_dir * 0.1295,  # 1: proximal inner collar bevel transition
        wrist_p - fa_dir * 0.1322,  # 2: proximal inner bevel corner (3.2 mm wall thickness!)
        wrist_p - fa_dir * 0.1332,  # 3: proximal beveled collar crown
        wrist_p - fa_dir * 0.1300,  # 4: proximal outer vambrace rim (meets VR FadeCuff seamlessly)
        wrist_p - fa_dir * 0.105,   # 5: upper forearm
        wrist_p - fa_dir * 0.075,   # 6: mid forearm
        wrist_p - fa_dir * 0.042,   # 7: lower forearm (where WristHUD mounts on Left at y~-0.115)
        wrist_p - fa_dir * 0.015,   # 8: distal 501st blue-stripe wrist band
        wrist_p - fa_dir * 0.002,   # 9: beveled distal armor edge
        wrist_p - fa_dir * 0.006,   # 10: recessed inner armor cuff lip (real wall thickness!)
        wrist_p - fa_dir * 0.022,   # 11: deep inner cuff lining
    ]
    vam_rads = [
        (0.0472, 0.0442),
        (0.0480, 0.0450),
        (0.0490, 0.0460),
        (0.0508, 0.0478),
        (0.0520, 0.0490),
        (0.0500, 0.0470),
        (0.0460, 0.0430),
        (0.0420, 0.0390),
        (0.0390, 0.0360),
        (0.0380, 0.0350),
        (0.0340, 0.0310),
        (0.0330, 0.0300),
    ]
    # Keep outer vambrace UV V mapping exact so 501st blue stripe stays locked on the distal wrist band [0.56..0.68]!
    vam_uv_v = [0.06, 0.10, 0.14, 0.16, 0.18, 0.30, 0.42, 0.54, 0.66, 0.78, 0.88, 1.00]

    def _vam_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        # Subtle sculpted armored ridge on dorsal & radial edges (Episode III Phase II silhouette)
        if 2 <= ri <= 9:
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.90) * rx
            ly = sy * (abs(sa) ** 0.90) * ry
            # Crisp longitudinal armor ridge along top/radial (+Z -> ca ~ -1)
            if abs(ca) > 0.88:
                lx *= 1.045
        return lx, ly

    _, vam_verts = _loft_axial_tube(
        bm, vam_pts, vam_rads, segments=32, axis_dir=fa_dir, up_hint=dorsal,
        cap_start=False, cap_end=False, shape_fn=_vam_shape, uv_v_list=vam_uv_v, mat_index=0,
    )
    for v in vam_verts:
        hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    # Raised beveled Clone Trooper comm-pad / data-panel on the outer/dorsal forearm
    comm_center = wrist_p - fa_dir * 0.068 + dorsal * 0.041
    comm_pts = [
        comm_center - fa_dir * 0.030,
        comm_center - fa_dir * 0.026,
        comm_center + fa_dir * 0.026,
        comm_center + fa_dir * 0.030,
    ]
    comm_rads = [
        (0.014, 0.004),
        (0.017, 0.0085),
        (0.017, 0.0085),
        (0.014, 0.004),
    ]
    _, comm_verts = _loft_sculpted_tube(
        bm, comm_pts, comm_rads, segments=24, up_hint=dorsal, cap_start=True, cap_end=True, mat_index=0
    )
    for v in comm_verts:
        hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    # 3 recessed dark tactical comm buttons along the comm-pad
    for b_off in (-0.014, 0.0, 0.014):
        bp = comm_center + fa_dir * b_off + dorsal * 0.0075
        b_pts = [bp - fa_dir * 0.0045, bp, bp + fa_dir * 0.0045]
        b_rads = [(0.006, 0.002), (0.008, 0.0032), (0.006, 0.002)]
        _, bv = _loft_sculpted_tube(
            bm, b_pts, b_rads, segments=24, up_hint=dorsal, cap_start=True, cap_end=True, mat_index=1
        )
        for v in bv:
            hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    # Authentic Episode III Phase II pentagonal beveled dorsal hand-back armor plate!
    # Strictly hugs dorsal (+X on Right) side of metacarpals, NEVER obscuring or clipping fingers!
    hp_pts = [
        wrist_p + hand_dir * 0.014 + dorsal * 0.019,   # 0: wrist bevel edge
        wrist_p + hand_dir * 0.024 + dorsal * 0.023,   # 1: proximal plate flare
        wrist_p + hand_dir * 0.056 + dorsal * 0.0235,  # 2: broad central shield
        wrist_p + hand_dir * 0.076 + dorsal * 0.0215,  # 3: knuckle ridge chamfer
        wrist_p + hand_dir * 0.086 + dorsal * 0.0180,  # 4: distal beveled tip
    ]
    hp_rads = [
        (0.020, 0.0025),
        (0.032, 0.0052),
        (0.037, 0.0060),
        (0.034, 0.0050),
        (0.022, 0.0025),
    ]

    def _handplate_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        sx = 1.0 if ca >= 0.0 else -1.0
        sy = 1.0 if sa >= 0.0 else -1.0
        # Crisp chamfered hexagonal armor plate profile
        lx = sx * (abs(ca) ** 0.72) * rx
        ly = sy * (abs(sa) ** 0.78) * ry
        if sa > 0.0:
            # Slight central longitudinal spine facet on dorsal armor shield
            ly += ry * 0.25 * (1.0 - abs(ca)) * sa
        return lx, ly

    _, hp_verts = _loft_sculpted_tube(
        bm, hp_pts, hp_rads, segments=24, up_hint=dorsal, cap_start=True, cap_end=True,
        shape_fn=_handplate_shape, uv_v_range=(0.25, 0.65), mat_index=0,
    )
    for v in hp_verts:
        hints_raw.append((v, {f"{side}Hand": 1.0}))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    idx_hints = [(v.index, wd) for v, wd in hints_raw]

    mesh = bpy.data.meshes.new("Clone_P2_Armor_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    armor_obj = bpy.data.objects.new("Clone_P2_Armor", mesh)
    bpy.context.scene.collection.objects.link(armor_obj)
    armor_obj.data.materials.append(mat_armor)
    armor_obj.data.materials.append(mat_comm_dark)
    set_smooth_shading(armor_obj)
    _assign_weights_from_hints(armor_obj, arm, side, idx_hints)

    # --- 2. Tapered proximal armor + undersuit inner cuff lining with smooth vertex-alpha fade-out ---
    # Replaces ugly flat octagonal cut-off caps cleanly!
    bm_f = bmesh.new()
    fade_pts = [
        wrist_p - fa_dir * 0.195,   # 0: soft alpha=0.0 tapered end
        wrist_p - fa_dir * 0.172,   # 1: mid fade
        wrist_p - fa_dir * 0.148,   # 2: near solid
        wrist_p - fa_dir * 0.128,   # 3: seamless overlap with main vambrace
    ]
    fade_rads = [
        (0.044, 0.041),
        (0.048, 0.045),
        (0.051, 0.048),
        (0.052, 0.049),
    ]
    _loft_sculpted_tube(
        bm_f, fade_pts, fade_rads, segments=32, up_hint=dorsal, cap_start=False, cap_end=False,
        shape_fn=lambda ri, a, lx, ly, rx, ry: _vam_shape(4, a, lx, ly, rx, ry),
        uv_v_range=(0.0, 0.20), mat_index=0,
    )
    # Tapered dark inner ribbed undersuit lining sleeve fading out inside the vambrace rim
    inner_pts = [
        wrist_p - fa_dir * 0.190,
        wrist_p - fa_dir * 0.155,
        wrist_p - fa_dir * 0.125,
        wrist_p - fa_dir * 0.085,
    ]
    inner_rads = [
        (0.036, 0.034),
        (0.042, 0.039),
        (0.045, 0.042),
        (0.042, 0.039),
    ]
    _loft_sculpted_tube(
        bm_f, inner_pts, inner_rads, segments=32, up_hint=dorsal, cap_start=False, cap_end=False,
        uv_v_range=(0.0, 0.40), mat_index=1,
    )
    bmesh.ops.recalc_face_normals(bm_f, faces=bm_f.faces)
    fade_mesh = bpy.data.meshes.new("Clone_Forearm_FadeCuff_Mesh")
    bm_f.to_mesh(fade_mesh)
    bm_f.free()

    fade_obj = bpy.data.objects.new("Clone_Forearm_FadeCuff", fade_mesh)
    bpy.context.scene.collection.objects.link(fade_obj)
    fade_obj.data.materials.append(mat_armor_fade)
    fade_obj.data.materials.append(mat_us_fade)
    set_smooth_shading(fade_obj)
    _bake_sleeve_alpha_fade(fade_obj, y_solid=wrist_p.y - 0.132, y_zero=wrist_p.y - 0.192)
    vg_fa = fade_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg_fa.add(list(range(len(fade_obj.data.vertices))), 1.0, "REPLACE")

    # ==========================================================================
    # --- 3. SEAMLESS SCULPTED DESKTOP FPV FOREARM CONTINUATION MESHES (FPV_*) -
    # All prefixed with "FPV_" and skinned 100% to {side}ForeArm!
    # ==========================================================================
    def _arm_center_at_y(y_val: float) -> Vector:
        """Continuous anatomical arm centerline coaxial with gauntlet from Y=-0.17m through elbow into lower bicep."""
        d = (wrist_p.y - y_val) / max(abs(fa_dir.y), 1e-4)
        base = wrist_p - fa_dir * d
        # Gentle organic elbow dip (-4 mm at elbow Y=-0.385m) tapering smoothly to zero inside gauntlet
        elbow_bump = math.exp(-((y_val + 0.385) / 0.105) ** 2) * smoothstep(-0.22, -0.29, y_val)
        return base + Vector((0.0, 0.0, -0.0045 * elbow_bump))

    def _sleeve_base_radii(y_val: float) -> tuple[float, float]:
        """Anatomical black bodyglove radius profile (rx = Z/ulnar-radial span, ry = X/dorsal-palmar span)."""
        # Control knots: (y, rx, ry) from deep inside gauntlet (-0.17) -> elbow (-0.38) -> lower bicep (-0.56)
        knots = [
            (-0.560, 0.0535, 0.0505),
            (-0.500, 0.0525, 0.0495),
            (-0.445, 0.0492, 0.0465),
            (-0.385, 0.0458, 0.0434),
            (-0.320, 0.0472, 0.0445),
            (-0.255, 0.0485, 0.0455),
            (-0.214, 0.0458, 0.0428),
            (-0.195, 0.0435, 0.0405),
            (-0.170, 0.0408, 0.0378),
        ]
        if y_val <= knots[0][0]:
            return knots[0][1], knots[0][2]
        if y_val >= knots[-1][0]:
            return knots[-1][1], knots[-1][2]
        for ki in range(len(knots) - 1):
            y0, rx0, ry0 = knots[ki]
            y1, rx1, ry1 = knots[ki + 1]
            if y0 <= y_val <= y1:
                t = smoothstep(y0, y1, y_val)
                return rx0 + (rx1 - rx0) * t, ry0 + (ry1 - ry0) * t
        return 0.046, 0.043

    # --- 3A. FPV_CorrugatedSleeve (Y = -0.170m to -0.560m, starting 4.4 cm INSIDE gauntlet rim!) ---
    bm_slv = bmesh.new()
    # Build axial station Y samples: smooth bicep insertion -> 19 sculpted 3D circumferential ribs -> smooth inner gauntlet anchor
    y_samples: list[float] = [-0.560, -0.530, -0.500, -0.472]
    n_ribs = 19
    y_rib_start = -0.462
    y_rib_end = -0.204
    for ri_idx in range(n_ribs):
        t0 = ri_idx / float(n_ribs)
        t1 = (ri_idx + 1) / float(n_ribs)
        ya = y_rib_start + (y_rib_end - y_rib_start) * t0
        yb = y_rib_start + (y_rib_end - y_rib_start) * t1
        # 4 axial stations per rib cycle: deep trough -> rising shoulder -> plump rounded crest -> falling shoulder
        y_samples.append(ya)
        y_samples.append(ya + (yb - ya) * 0.24)
        y_samples.append(ya + (yb - ya) * 0.50)
        y_samples.append(ya + (yb - ya) * 0.76)
    y_samples.extend([-0.204, -0.192, -0.180, -0.170])

    slv_pts: list[Vector] = []
    slv_rads: list[tuple[float, float]] = []
    slv_uvs: list[float] = []
    for yv in y_samples:
        slv_pts.append(_arm_center_at_y(yv))
        rx, ry = _sleeve_base_radii(yv)
        # True 3D sculpted circumferential bellows/ribbing between Y = -0.462m and -0.204m
        if y_rib_start <= yv <= y_rib_end:
            u_rib = (yv - y_rib_start) / (y_rib_end - y_rib_start)
            fade_in = smoothstep(0.0, 0.05, u_rib)
            fade_out = 1.0 - smoothstep(0.93, 1.0, u_rib)
            env = fade_in * fade_out
            phase = (u_rib * n_ribs) * 2.0 * math.pi
            # Rounded convex rib crests + tight crisp recessed V-valleys
            wave = ((0.5 - 0.5 * math.cos(phase)) ** 0.72) - 0.5
            rib_amp = 0.0044 * env
            rx += rib_amp * wave
            ry += rib_amp * wave
        slv_rads.append((rx, ry))
        slv_uvs.append((yv + 0.560) / 0.390 * 2.2)

    def _corrugated_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        # Subtle longitudinal stitched armor-undersuit seam piping at inner & outer arm midline
        seam = math.exp(-((math.sin(ang)) / 0.12) ** 2) * 0.0012
        r_scale = 1.0 - (seam / max(rx, 0.02))
        return lx * r_scale, ly * r_scale

    _loft_axial_tube(
        bm_slv, slv_pts, slv_rads, segments=32, axis_dir=fa_dir, up_hint=dorsal,
        cap_start=True, cap_end=True, shape_fn=_corrugated_shape, uv_v_list=slv_uvs, mat_index=0,
    )
    bmesh.ops.recalc_face_normals(bm_slv, faces=bm_slv.faces)
    slv_mesh = bpy.data.meshes.new("FPV_CorrugatedSleeve_Mesh")
    bm_slv.to_mesh(slv_mesh)
    bm_slv.free()
    fpv_sleeve_obj = bpy.data.objects.new("FPV_CorrugatedSleeve", slv_mesh)
    bpy.context.scene.collection.objects.link(fpv_sleeve_obj)
    fpv_sleeve_obj.data.materials.append(mat_bodyglove)
    set_smooth_shading(fpv_sleeve_obj)
    vg_slv = fpv_sleeve_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg_slv.add(list(range(len(fpv_sleeve_obj.data.vertices))), 1.0, "REPLACE")

    # --- 3B. FPV_ElbowGuard (Contoured Phase II white plastoid elbow cop + beveled strap shell, 32-seg loft) ---
    bm_elb = bmesh.new()
    uv_elb = bm_elb.loops.layers.uv.verify()

    # Build axis frame matching _loft_axial_tube: tangent = fa_dir, side = fa_dir x dorsal, up = side x fa_dir (= dorsal)
    # On Right: side = (+Y) x (+X) = -Z (ulnar/down), up = +X (dorsal/outward) -> outer-lower elbow is ang = +42 deg!
    # On Left : side = (+Y) x (-X) = +Z (radial/up),  up = -X (dorsal/outward) -> outer-lower elbow is ang = +138 deg!
    e_tang = fa_dir.normalized()
    e_side = e_tang.cross(dorsal).normalized()
    e_up = e_side.cross(e_tang).normalized()
    elbow_center_ang = math.radians(42.0) if side == "Right" else math.radians(138.0)

    # Thick-walled contoured Phase II kidney/shield elbow cop shell (32 arc segs x 9 axial stations, outer + inner wall + beveled rim!)
    n_arc = 32
    n_ax = 9
    half_arc_max = math.radians(102.0)  # wraps cleanly ~204 deg around outer elbow curvature
    y_elb_lo, y_elb_hi = -0.436, -0.334
    shell_thick = 0.0046

    outer_grid: list[list[bmesh.types.BMVert]] = []
    inner_grid: list[list[bmesh.types.BMVert]] = []
    for ia in range(n_ax):
        ty = ia / float(n_ax - 1)  # 0 = proximal (-0.436), 1 = distal (-0.334)
        # Smooth axial spacing concentrated slightly near beveled ends
        ty_s = 0.5 - 0.5 * math.cos(ty * math.pi)
        yv = y_elb_lo + (y_elb_hi - y_elb_lo) * ty_s
        ctr = _arm_center_at_y(yv)
        rx_b, ry_b = _sleeve_base_radii(yv)

        # Kidney/shield axial contour: broad across center, gracefully narrowed near proximal/distal tips
        ax_env = math.sin(ty_s * math.pi) ** 0.58
        cur_half_arc = half_arc_max * (0.42 + 0.58 * ax_env)
        # Sculpted Phase II outer dome lift (pronounced smooth olecranon crest at center, beveled down at ends)
        edge_bevel_y = math.sin(ty_s * math.pi) ** 0.35

        o_row: list[bmesh.types.BMVert] = []
        i_row: list[bmesh.types.BMVert] = []
        for ic in range(n_arc + 1):
            tu = ic / float(n_arc)  # 0..1 across arc
            du = (tu - 0.5) * 2.0  # -1..+1
            ang = elbow_center_ang + du * cur_half_arc
            ca, sa = math.cos(ang), math.sin(ang)

            # Edge bevel taper along arc sides too so the perimeter forms a crisp chamfered plastoid shield!
            arc_env = max(0.0, 1.0 - (abs(du) ** 3.2)) ** 0.42
            # Subtle Episode III central vertical/longitudinal ridge crest along outer elbow
            crest = math.exp(-((du / 0.42) ** 2)) * (math.sin(ty_s * math.pi) ** 1.1) * 0.0052
            # Inner shell sits just outside corrugated sleeve ribs (+0.0028m)
            r_in_x = rx_b + 0.0028
            r_in_y = ry_b + 0.0028
            # Outer shell adds plastoid thickness + contoured bevel + olecranon dome crest
            t_local = shell_thick * (0.38 + 0.62 * edge_bevel_y * arc_env) + crest
            r_out_x = r_in_x + t_local
            r_out_y = r_in_y + t_local

            # Slight axial scallop: center extends 4 mm further along elbow spine than side wings
            ax_flare = (0.0045 if ty_s > 0.5 else -0.0045) * (1.0 - du * du) * (abs(ty_s - 0.5) * 2.0)

            p_out = ctr + e_side * (ca * r_out_x) + e_up * (sa * r_out_y) + e_tang * ax_flare
            p_in = ctr + e_side * (ca * r_in_x) + e_up * (sa * r_in_y) + e_tang * (ax_flare * 0.85)
            o_row.append(bm_elb.verts.new(p_out))
            i_row.append(bm_elb.verts.new(p_in))
        outer_grid.append(o_row)
        inner_grid.append(i_row)

    # Map UVs strictly into v_blender in [0.58, 0.94] (PIL rows [0.06, 0.42] = pure weathered white Phase II plastoid, ZERO blue band!)
    def _elb_uv(tu: float, tv: float) -> tuple[float, float]:
        return (0.30 + tu * 0.40, 0.58 + tv * 0.36)

    # Outer & inner faces
    for ia in range(n_ax - 1):
        v0 = ia / float(n_ax - 1)
        v1 = (ia + 1) / float(n_ax - 1)
        for ic in range(n_arc):
            u0 = ic / float(n_arc)
            u1 = (ic + 1) / float(n_arc)
            fo = bm_elb.faces.new((outer_grid[ia][ic], outer_grid[ia][ic + 1], outer_grid[ia + 1][ic + 1], outer_grid[ia + 1][ic]))
            fo.material_index = 0
            fo.smooth = True
            fo.loops[0][uv_elb].uv = _elb_uv(u0, v0)
            fo.loops[1][uv_elb].uv = _elb_uv(u1, v0)
            fo.loops[2][uv_elb].uv = _elb_uv(u1, v1)
            fo.loops[3][uv_elb].uv = _elb_uv(u0, v1)

            fi = bm_elb.faces.new((inner_grid[ia][ic + 1], inner_grid[ia][ic], inner_grid[ia + 1][ic], inner_grid[ia + 1][ic + 1]))
            fi.material_index = 0
            fi.smooth = True
            fi.loops[0][uv_elb].uv = _elb_uv(u1, v0)
            fi.loops[1][uv_elb].uv = _elb_uv(u0, v0)
            fi.loops[2][uv_elb].uv = _elb_uv(u0, v1)
            fi.loops[3][uv_elb].uv = _elb_uv(u1, v1)

    # Beveled perimeter border walls closing all 4 edges watertight!
    for ic in range(n_arc):
        u0, u1 = ic / float(n_arc), (ic + 1) / float(n_arc)
        # Proximal edge (ia=0)
        fp = bm_elb.faces.new((inner_grid[0][ic], inner_grid[0][ic + 1], outer_grid[0][ic + 1], outer_grid[0][ic]))
        fp.material_index = 0
        fp.smooth = True
        for lp, uv in zip(fp.loops, (_elb_uv(u0, 0.0), _elb_uv(u1, 0.0), _elb_uv(u1, 0.02), _elb_uv(u0, 0.02))):
            lp[uv_elb].uv = uv
        # Distal edge (ia=n_ax-1)
        fd = bm_elb.faces.new((outer_grid[-1][ic], outer_grid[-1][ic + 1], inner_grid[-1][ic + 1], inner_grid[-1][ic]))
        fd.material_index = 0
        fd.smooth = True
        for lp, uv in zip(fd.loops, (_elb_uv(u0, 1.0), _elb_uv(u1, 1.0), _elb_uv(u1, 0.98), _elb_uv(u0, 0.98))):
            lp[uv_elb].uv = uv
    for ia in range(n_ax - 1):
        v0, v1 = ia / float(n_ax - 1), (ia + 1) / float(n_ax - 1)
        # Left arc edge (ic=0)
        fl = bm_elb.faces.new((outer_grid[ia][0], outer_grid[ia + 1][0], inner_grid[ia + 1][0], inner_grid[ia][0]))
        fl.material_index = 0
        fl.smooth = True
        for lp, uv in zip(fl.loops, (_elb_uv(0.0, v0), _elb_uv(0.0, v1), _elb_uv(0.02, v1), _elb_uv(0.02, v0))):
            lp[uv_elb].uv = uv
        # Right arc edge (ic=n_arc)
        fr = bm_elb.faces.new((inner_grid[ia][-1], inner_grid[ia + 1][-1], outer_grid[ia + 1][-1], outer_grid[ia][-1]))
        fr.material_index = 0
        fr.smooth = True
        for lp, uv in zip(fr.loops, (_elb_uv(1.0, v0), _elb_uv(1.0, v1), _elb_uv(0.98, v1), _elb_uv(0.98, v0))):
            lp[uv_elb].uv = uv

    # Contoured 32-seg dark tactical retaining strap band hugging the elbow crease beneath the cop wings
    strap_y = [-0.400, -0.397, -0.373, -0.370]
    strap_pts = [_arm_center_at_y(yv) for yv in strap_y]
    srx, sry = _sleeve_base_radii(-0.385)
    strap_rads = [
        (srx + 0.0018, sry + 0.0018),
        (srx + 0.0044, sry + 0.0044),
        (srx + 0.0044, sry + 0.0044),
        (srx + 0.0018, sry + 0.0018),
    ]
    _loft_axial_tube(
        bm_elb, strap_pts, strap_rads, segments=32, axis_dir=fa_dir, up_hint=dorsal,
        cap_start=False, cap_end=False, uv_v_range=(0.15, 0.35), mat_index=1,
    )

    bmesh.ops.recalc_face_normals(bm_elb, faces=bm_elb.faces)
    elb_mesh = bpy.data.meshes.new("FPV_ElbowGuard_Mesh")
    bm_elb.to_mesh(elb_mesh)
    bm_elb.free()
    fpv_elbow_obj = bpy.data.objects.new("FPV_ElbowGuard", elb_mesh)
    bpy.context.scene.collection.objects.link(fpv_elbow_obj)
    fpv_elbow_obj.data.materials.append(mat_armor)
    fpv_elbow_obj.data.materials.append(mat_glove)
    set_smooth_shading(fpv_elbow_obj)
    vg_elb = fpv_elbow_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg_elb.add(list(range(len(fpv_elbow_obj.data.vertices))), 1.0, "REPLACE")

    # --- 3C. FPV_BicepCuff (Flared Phase II white plastoid bicep armor cuff, Y = -0.440m to -0.580m) ---
    bm_bic = bmesh.new()
    # Closed proximal end (-0.580m) -> flared contoured bicep shell -> recessed trim groove ->
    # crisp beveled 4 mm inward-returning distal cuff lip (-0.440m -> -0.458m inside!)
    bic_y = [
        -0.580,   # 0: proximal back cap closing FPV frame cleanly
        -0.576,   # 1: proximal bevel corner
        -0.550,   # 2: upper-mid flared bicep cuff
        -0.518,   # 3: recessed Phase II bicep panel groove outer
        -0.514,   # 4: recessed Phase II bicep panel groove floor
        -0.510,   # 5: recessed Phase II bicep panel groove distal
        -0.476,   # 6: lower bicep contour
        -0.446,   # 7: distal flare lip
        -0.440,   # 8: beveled distal armor rim outer edge
        -0.439,   # 9: beveled distal armor rim crown
        -0.441,   # 10: inward-returning 4 mm armor lip inner bevel
        -0.458,   # 11: deep inner bicep cuff return (zero gap around sleeve!)
    ]
    bic_pts = [_arm_center_at_y(yv) for yv in bic_y]
    bic_rads = [
        (0.0620, 0.0585),
        (0.0648, 0.0610),
        (0.0642, 0.0604),
        (0.0624, 0.0586),
        (0.0604, 0.0568),
        (0.0618, 0.0580),
        (0.0596, 0.0560),
        (0.0574, 0.0540),
        (0.0562, 0.0528),
        (0.0544, 0.0512),
        (0.0522, 0.0492),
        (0.0512, 0.0482),
    ]
    # Pure weathered white plastoid UVs strictly in v_blender in [0.56, 0.94] (PIL rows [0.06, 0.44], zero stray blue stripe!)
    bic_uv_v = [0.56, 0.59, 0.65, 0.72, 0.74, 0.76, 0.82, 0.88, 0.92, 0.94, 0.90, 0.84]

    def _bic_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        if 1 <= ri <= 9:
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.90) * rx
            ly = sy * (abs(sa) ** 0.90) * ry
            # Crisp Phase II sculpted bicep ridge along dorsal/outer crest (sa > 0.7)
            if sa > 0.65:
                ly *= 1.0 + 0.045 * ((sa - 0.65) / 0.35)
        return lx, ly

    def _bic_scoop(ri: int, ang: float) -> float:
        # Authentic Phase II bicep cut: dips +6 mm toward outer elbow, scoops -5 mm over inner elbow crease!
        if ri >= 7:
            w = 1.0 if ri <= 10 else 0.5
            return 0.0055 * math.cos(ang - elbow_center_ang) * w
        return 0.0

    _loft_axial_tube(
        bm_bic, bic_pts, bic_rads, segments=32, axis_dir=fa_dir, up_hint=dorsal,
        cap_start=True, cap_end=False, shape_fn=_bic_shape, uv_v_list=bic_uv_v,
        mat_index=0, axial_shift_fn=_bic_scoop,
    )
    bmesh.ops.recalc_face_normals(bm_bic, faces=bm_bic.faces)
    bic_mesh = bpy.data.meshes.new("FPV_BicepCuff_Mesh")
    bm_bic.to_mesh(bic_mesh)
    bm_bic.free()
    fpv_bicep_obj = bpy.data.objects.new("FPV_BicepCuff", bic_mesh)
    bpy.context.scene.collection.objects.link(fpv_bicep_obj)
    fpv_bicep_obj.data.materials.append(mat_armor)
    set_smooth_shading(fpv_bicep_obj)
    vg_bic = fpv_bicep_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg_bic.add(list(range(len(fpv_bicep_obj.data.vertices))), 1.0, "REPLACE")

    return [armor_obj, fade_obj, fpv_sleeve_obj, fpv_elbow_obj, fpv_bicep_obj]


def build_jedi_sleeve_meshes(
    arm: bpy.types.Object,
    side: str,
    robed: bool,
    mat_tunic: bpy.types.Material,
    mat_tunic_fade: bpy.types.Material,
    mat_wool: bpy.types.Material | None = None,
    mat_wool_fade: bpy.types.Material | None = None,
    mat_lining: bpy.types.Material | None = None,
) -> list[bpy.types.Object]:
    """Build AAA Jedi tunic or robed outer-wool forearm sleeve with folded cuff, inner lining & smooth alpha fade."""
    m = 1.0 if side == "Right" else -1.0
    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    fa_dir = (wrist_p - b_fa.head_local).normalized()
    dorsal = Vector((m, 0.0, 0.0))

    objs: list[bpy.types.Object] = []

    # --- 1. Main Opaque Sleeve (Cream Tunic OR Dark-Brown Wool Robe over recessed inner tunic cuff) ---
    bm = bmesh.new()
    if not robed:
        # Tailored Episode III cream woven tunic sleeve with natural fabric drape folds & folded hem cuff!
        # Sized so Left inner forearm (+X) at y=-0.115 sits at x ~ +0.049 (flush with WristHUD at x=0.052).
        slv_pts = [
            wrist_p - fa_dir * 0.132,   # 0: proximal seam into alpha-fade extension
            wrist_p - fa_dir * 0.105,   # 1: upper forearm
            wrist_p - fa_dir * 0.072,   # 2: mid forearm drape fold
            wrist_p - fa_dir * 0.040,   # 3: lower forearm taper
            wrist_p - fa_dir * 0.016,   # 4: folded stitched cuff band
            wrist_p - fa_dir * 0.008,   # 5: rounded cuff hem lip
            wrist_p - fa_dir * 0.012,   # 6: turned-in cuff thickness
            wrist_p - fa_dir * 0.036,   # 7: deep inner cuff lining (tucks cleanly around leather gauntlet!)
        ]
        slv_rads = [
            (0.054, 0.048),
            (0.051, 0.046),
            (0.048, 0.044),
            (0.046, 0.042),
            (0.045, 0.041),
            (0.043, 0.039),
            (0.039, 0.035),
            (0.036, 0.032),
        ]

        def _tunic_fold(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            if ri <= 5:
                # Subtle organic cloth folds (stronger underneath along -Z gravity hang)
                fold = 1.0 + 0.035 * math.sin(ang * 4.0 + ri * 0.7) + 0.020 * math.cos(ang * 7.0 - ri * 0.5)
                lx *= fold
                ly *= fold
                # Gentle gravity drape sag toward -Z (ang near pi/2 or -pi/2 -> ca ~ +1 is -Z on Right)
                if math.cos(ang) > 0.2:
                    lx += rx * 0.06 * math.cos(ang)
            return lx, ly

        _loft_sculpted_tube(
            bm, slv_pts, slv_rads, segments=32, up_hint=dorsal, shape_fn=_tunic_fold,
            uv_v_range=(0.20, 1.0), mat_index=0,
        )
        mesh_name = "Jedi_Tunic_Sleeve"
        main_mats = [mat_tunic]
    else:
        # Episode III dark-brown woven wool draped outer-robe sleeve with layered inner lining + cream tunic cuff peeking!
        # Keep inner (+X on Left) profile slimmed cleanly near WristHUD while letting bottom (-Z) drape gracefully!
        wool_pts = [
            wrist_p - fa_dir * 0.132,   # 0: proximal seam into alpha-fade extension
            wrist_p - fa_dir * 0.102,   # 1: draped upper bell sleeve
            wrist_p - fa_dir * 0.068,   # 2: draped mid sleeve
            wrist_p - fa_dir * 0.038,   # 3: flared Episode III wool cuff
            wrist_p - fa_dir * 0.024,   # 4: thick rounded wool cuff hem
            wrist_p - fa_dir * 0.028,   # 5: turned-in wool hem edge
            wrist_p - fa_dir * 0.072,   # 6: deep dark-wool inner sleeve lining (visible inside cuff!)
        ]
        wool_rads = [
            (0.062, 0.052),
            (0.060, 0.050),
            (0.058, 0.048),
            (0.059, 0.048),
            (0.056, 0.045),
            (0.050, 0.040),
            (0.045, 0.037),
        ]

        def _wool_drape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            ca, sa = math.cos(ang), math.sin(ang)
            if ri <= 4:
                fold = 1.0 + 0.055 * math.sin(ang * 3.0 + ri * 0.55) + 0.025 * math.cos(ang * 6.0 - ri * 0.4)
                lx *= fold
                ly *= fold
                # Authentic bell-sleeve gravity hang below forearm (-Z side!)
                # For Right hand: tangent=+Y, dorsal=+X -> side = (+Y)x(+X) = -Z! So ca > 0 is -Z (down).
                # For Left hand : tangent=+Y, dorsal=-X -> side = (+Y)x(-X) = +Z! So ca < 0 is -Z (down).
                down_dot = ca if side == "Right" else -ca
                if down_dot > 0.0:
                    bell = (0.14 + 0.10 * (ri / 4.0)) * (down_dot ** 1.3)
                    lx += (1.0 if side == "Right" else -1.0) * rx * bell
                # Keep inner Left forearm (+X -> sa < 0 on Left) sleek so Left WristHUD sits flush!
                if side == "Left" and sa < -0.2:
                    ly *= 0.90
            return lx, ly

        _loft_sculpted_tube(
            bm, wool_pts[:5], wool_rads[:5], segments=32, up_hint=dorsal, shape_fn=_wool_drape,
            uv_v_range=(0.20, 1.0), mat_index=0,
        )
        # Turned-in thick hem + dark-wool inner lining (material slot 1: dark wool lining, zero orange shards!)
        _loft_sculpted_tube(
            bm, wool_pts[4:], wool_rads[4:], segments=32, up_hint=dorsal, shape_fn=_wool_drape,
            uv_v_range=(0.0, 0.50), mat_index=1,
        )
        # Cream woven inner tunic cuff peeking cleanly 1.6 cm out from inside the dark wool sleeve!
        in_tunic_pts = [
            wrist_p - fa_dir * 0.068,
            wrist_p - fa_dir * 0.036,
            wrist_p - fa_dir * 0.012,
            wrist_p - fa_dir * 0.006,
            wrist_p - fa_dir * 0.010,
            wrist_p - fa_dir * 0.030,
        ]
        in_tunic_rads = [
            (0.044, 0.040),
            (0.043, 0.039),
            (0.042, 0.038),
            (0.040, 0.036),
            (0.036, 0.032),
            (0.034, 0.030),
        ]
        _loft_sculpted_tube(
            bm, in_tunic_pts, in_tunic_rads, segments=32, up_hint=dorsal,
            uv_v_range=(0.55, 1.0), mat_index=2,
        )
        mesh_name = "Jedi_Robe_Sleeve"
        main_mats = [mat_wool, mat_lining, mat_tunic]

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    slv_mesh = bpy.data.meshes.new(f"{mesh_name}_Mesh")
    bm.to_mesh(slv_mesh)
    bm.free()

    slv_obj = bpy.data.objects.new(mesh_name, slv_mesh)
    bpy.context.scene.collection.objects.link(slv_obj)
    for mt in main_mats:
        slv_obj.data.materials.append(mt)
    set_smooth_shading(slv_obj)
    vg = slv_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg.add(list(range(len(slv_obj.data.vertices))), 1.0, "REPLACE")
    objs.append(slv_obj)

    # --- 2. Tapered Proximal Sleeve Extension + Inner Cuff Lining with Smooth Vertex-Alpha Fade-Out ---
    bm_f = bmesh.new()
    if not robed:
        f_pts = [
            wrist_p - fa_dir * 0.198,
            wrist_p - fa_dir * 0.175,
            wrist_p - fa_dir * 0.152,
            wrist_p - fa_dir * 0.130,
        ]
        f_rads = [
            (0.045, 0.040),
            (0.049, 0.044),
            (0.052, 0.047),
            (0.054, 0.048),
        ]
        _loft_sculpted_tube(
            bm_f, f_pts, f_rads, segments=32, up_hint=dorsal, shape_fn=lambda ri, a, lx, ly, rx, ry: _tunic_fold(0, a, lx, ly, rx, ry),
            uv_v_range=(0.0, 0.22), mat_index=0,
        )
        fade_mat = mat_tunic_fade
    else:
        f_pts = [
            wrist_p - fa_dir * 0.200,
            wrist_p - fa_dir * 0.176,
            wrist_p - fa_dir * 0.152,
            wrist_p - fa_dir * 0.130,
        ]
        f_rads = [
            (0.050, 0.042),
            (0.056, 0.047),
            (0.060, 0.050),
            (0.062, 0.052),
        ]
        _loft_sculpted_tube(
            bm_f, f_pts, f_rads, segments=32, up_hint=dorsal, shape_fn=lambda ri, a, lx, ly, rx, ry: _wool_drape(0, a, lx, ly, rx, ry),
            uv_v_range=(0.0, 0.22), mat_index=0,
        )
        fade_mat = mat_wool_fade

    bmesh.ops.recalc_face_normals(bm_f, faces=bm_f.faces)
    f_mesh = bpy.data.meshes.new(f"{mesh_name}_FadeCuff_Mesh")
    bm_f.to_mesh(f_mesh)
    bm_f.free()

    f_obj = bpy.data.objects.new(f"{mesh_name}_FadeCuff", f_mesh)
    bpy.context.scene.collection.objects.link(f_obj)
    f_obj.data.materials.append(fade_mat)
    set_smooth_shading(f_obj)
    _bake_sleeve_alpha_fade(f_obj, y_solid=wrist_p.y - 0.134, y_zero=wrist_p.y - 0.194)
    vg_f = f_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg_f.add(list(range(len(f_obj.data.vertices))), 1.0, "REPLACE")
    objs.append(f_obj)

    return objs


def build_and_export_vr_hand(style: str, side: str, out_glb: Path) -> dict:
    """Build and export one complete AAA 22-bone rigged VR hand GLB."""
    reset_scene()
    arm = build_vr_hand_armature(side, style)
    meshes: list[bpy.types.Object] = []

    if style == "trooper":
        a_bc, a_n, a_r = gen_clone_armor_textures(512)
        g_bc, g_n, g_r = gen_clone_glove_textures(512)
        bg_bc, bg_n, bg_r = gen_clone_bodyglove_textures(512)
        mat_armor = make_pbr_mat("Clone_501st_Armor", a_bc, a_n, a_r, rough_val=0.46, metal_val=0.04, normal_strength=0.90)
        mat_armor_fade = make_pbr_mat("Clone_501st_Armor_Fade", a_bc, a_n, a_r, rough_val=0.48, metal_val=0.04, normal_strength=0.80, use_vertex_alpha_fade=True, double_sided=True)
        mat_glove = make_pbr_mat("Clone_501st_Undersuit", g_bc, g_n, g_r, rough_val=0.68, metal_val=0.0, normal_strength=0.95)
        mat_bodyglove = make_pbr_mat("Clone_501st_Bodyglove", bg_bc, bg_n, bg_r, rough_val=0.62, metal_val=0.02, normal_strength=1.05)
        mat_us_fade = make_pbr_mat("Clone_501st_Undersuit_Fade", g_bc, g_n, g_r, rough_val=0.72, metal_val=0.0, normal_strength=0.75, use_vertex_alpha_fade=True, double_sided=True)
        mat_comm_dark = make_pbr_mat("Clone_Comm_Buttons", bc_fallback=(0.06, 0.07, 0.08, 1.0), rough_val=0.38, metal_val=0.25)

        glove_obj = build_sculpted_glove_mesh("Undersuit", arm, side, mat_glove, is_trooper=True)
        vam_objs = build_trooper_vambrace_meshes(
            arm, side, mat_armor, mat_armor_fade, mat_us_fade, mat_comm_dark, mat_bodyglove, mat_glove
        )
        meshes = [glove_obj] + vam_objs
    else:
        robed = (style == "jedi_robed")
        l_bc, l_n, l_r = gen_jedi_leather_textures(512)
        t_bc, t_n, t_r = gen_jedi_tunic_textures(512)
        mat_glove = make_pbr_mat("Jedi_Leather_Glove", l_bc, l_n, l_r, rough_val=0.65, metal_val=0.0, normal_strength=0.95)
        mat_tunic = make_pbr_mat("Jedi_Outer_tunic", t_bc, t_n, t_r, rough_val=0.84, metal_val=0.0, normal_strength=0.85)
        mat_tunic_fade = make_pbr_mat("Jedi_Outer_tunic_Fade", t_bc, t_n, t_r, rough_val=0.86, metal_val=0.0, normal_strength=0.70, use_vertex_alpha_fade=True, double_sided=True)

        mat_wool = None
        mat_wool_fade = None
        mat_lining = None
        if robed:
            w_bc, w_n, w_r = gen_jedi_wool_robe_textures(512)
            mat_wool = make_pbr_mat("Jedi_Outer_Robe_Wool", w_bc, w_n, w_r, rough_val=0.89, metal_val=0.0, normal_strength=0.68)
            mat_wool_fade = make_pbr_mat("Jedi_Outer_Robe_Wool_Fade", w_bc, w_n, w_r, rough_val=0.90, metal_val=0.0, normal_strength=0.55, use_vertex_alpha_fade=True, double_sided=True)
            mat_lining = make_pbr_mat("Jedi_Outer_Robe_Lining", bc_fallback=(0.065, 0.048, 0.036, 1.0), rough_val=0.95, metal_val=0.0, double_sided=True)

        glove_obj = build_sculpted_glove_mesh("Jedi_Gloves", arm, side, mat_glove, is_trooper=False)
        slv_objs = build_jedi_sleeve_meshes(arm, side, robed, mat_tunic, mat_tunic_fade, mat_wool, mat_wool_fade, mat_lining)
        meshes = [glove_obj] + slv_objs

    for obj in meshes:
        obj.parent = arm
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = arm
        mod.use_vertex_groups = True

    bpy.context.view_layer.update()
    total_verts = sum(len(o.data.vertices) for o in meshes)
    total_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in meshes)
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        for v in o.data.vertices:
            mn.x, mn.y, mn.z = min(mn.x, v.co.x), min(mn.y, v.co.y), min(mn.z, v.co.z)
            mx.x, mx.y, mx.z = max(mx.x, v.co.x), max(mx.y, v.co.y), max(mx.z, v.co.z)

    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_yup=True,
        export_skins=True,
        export_all_influences=False,
        export_normals=True,
        export_texcoords=True,
        export_materials="EXPORT",
        export_animations=False,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=True,
        export_attributes=True,
    )
    size_mb = out_glb.stat().st_size / (1024.0 * 1024.0)
    info = {
        "file": out_glb.name,
        "bones": len(arm.data.bones),
        "meshes": [o.name for o in meshes],
        "verts": total_verts,
        "tris": total_tris,
        "size_mb": round(size_mb, 3),
        "bbox_min": [round(c, 4) for c in mn],
        "bbox_max": [round(c, 4) for c in mx],
    }
    print(f"[VR HAND] {info}")
    if size_mb > MAX_HAND_MB:
        raise RuntimeError(f"{out_glb.name} exceeds {MAX_HAND_MB} MB: {size_mb:.3f} MB")
    return info


# ==============================================================================
# CLOSE-UP MULTI-VIEW STUDIO AUDIT RENDER (_renders/char_vr_hands_audit.png)
# ==============================================================================


def pose_hand_grip_blender(arm: bpy.types.Object, side: str, trigger_curl: float, grip_curl: float, is_trooper: bool = False) -> None:
    """Mirror exact VRHandVisual._apply_finger_curls() math in Blender space for 1:1 audit."""
    palm_in = Vector((-1.0, 0.0, 0.0)) if side == "Right" else Vector((1.0, 0.0, 0.0))
    mirror = -1.0 if side == "Left" else 1.0
    pbones = arm.pose.bones
    bones = arm.data.bones
    for fn in FINGER_NAMES:
        for i in range(1, 4):
            bn = f"{side}Hand{fn}{i}"
            cn = f"{side}Hand{fn}{i + 1}"
            if bn not in pbones or cn not in bones:
                continue
            pb = pbones[bn]
            bone_dir = (bones[cn].head_local - bones[bn].head_local).normalized()
            if fn == "Thumb":
                t_in = Vector((-0.78 * mirror, 0.35, -0.52)).normalized()
                w_axis = bone_dir.cross(t_in).normalized()
                ang = (0.42 if i == 1 else 0.55 if i == 2 else 0.35) * grip_curl
            else:
                w_axis = bone_dir.cross(palm_in).normalized()
                c_val = trigger_curl if fn == "Index" else grip_curl
                ang = (0.95 if i == 1 else 1.15 if i == 2 else 0.85) * c_val
            local_axis = (bones[bn].matrix_local.to_3x3().inverted() @ w_axis).normalized()
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion(local_axis, ang)
    bpy.context.view_layer.update()


def render_audit_sheet() -> None:
    """Render 2x2 studio close-up audit proving identity weapon grip alignment & fade-out cuffs."""
    panels = []

    def setup_env():
        reset_scene()
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = 800
        scene.render.resolution_y = 600
        scene.view_settings.view_transform = "AgX"
        world = bpy.data.worlds.new("VRHandAuditWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.045, 0.055, 0.082, 1.0)
            bg.inputs["Strength"].default_value = 0.85

        lights = [
            ("Key", (-0.55, 0.75, 0.85), 32.0, (1.0, 0.96, 0.90), 0.9),
            ("Fill", (0.85, 0.50, 0.35), 18.0, (0.78, 0.88, 1.0), 1.1),
            ("Rim", (0.10, -0.80, 0.55), 16.0, (0.65, 0.82, 1.0), 0.8),
        ]
        for nm, loc, en, col, sz in lights:
            ld = bpy.data.lights.new(nm, type="AREA")
            ld.energy = en
            ld.color = col
            ld.size = sz
            lo = bpy.data.objects.new(nm, ld)
            scene.collection.objects.link(lo)
            lo.location = Vector(loc)
            lo.rotation_euler = (Vector((0.0, 0.0, 0.0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        return scene

    def render_cam(scene, loc: Vector, tgt: Vector, lens: float, out_p: Path):
        cd = bpy.data.cameras.new("Cam")
        cd.lens = lens
        cd.clip_start = 0.01
        cam = bpy.data.objects.new("Cam", cd)
        scene.collection.objects.link(cam)
        cam.location = loc
        cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam
        scene.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)

    def set_trooper_mode(fpv_mode: bool):
        for o in bpy.data.objects:
            if o.type != "MESH":
                continue
            if o.name.startswith("FPV_"):
                o.hide_render = not fpv_mode
                o.hide_viewport = not fpv_mode
            elif "FadeCuff" in o.name:
                o.hide_render = fpv_mode
                o.hide_viewport = fpv_mode

    # Panel 1: Clone Trooper Right FPV Full Arm + DC-15S (Palmar/Side view: Grip -> Gauntlet -> Sleeve -> Elbow -> Bicep!)
    sc = setup_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_grip_blender(c_arm, "Right", trigger_curl=0.42, grip_curl=0.95, is_trooper=True)
    set_trooper_mode(fpv_mode=True)
    bpy.ops.import_scene.gltf(filepath=str(DC15S_GLB))  # EXACT IDENTITY!
    p1 = TMP_DIR / "vr_p1_trooper_r_fpv.png"
    render_cam(sc, Vector((-0.62, -0.06, 0.16)), Vector((0.0, -0.22, 0.00)), 42.0, p1)
    panels.append(("1. 501st Trooper Right FPV Full Arm + DC-15S (Seamless Sleeve, Elbow & Bicep)", p1))

    # Panel 2: Clone Trooper Left FPV Full Arm (Outer/Dorsal 3/4 Forend-Cradle View — Zero Seam Gap Audit!)
    sc = setup_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_l.glb"))
    l_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_grip_blender(l_arm, "Left", trigger_curl=0.62, grip_curl=0.72, is_trooper=True)
    set_trooper_mode(fpv_mode=True)
    p2 = TMP_DIR / "vr_p2_trooper_l_fpv.png"
    render_cam(sc, Vector((-0.52, 0.06, -0.14)), Vector((-0.02, -0.26, -0.02)), 44.0, p2)
    panels.append(("2. 501st Trooper Left FPV Forearm (Outer Elbow Cop, Ribbed Sleeve & Bicep Cuff)", p2))

    # Panel 3: Macro Seam Audit — Beveled 3mm Proximal Gauntlet Collar + Corrugated Sleeve + Elbow Cop
    sc = setup_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_arm3 = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_grip_blender(c_arm3, "Right", trigger_curl=0.42, grip_curl=0.95, is_trooper=True)
    set_trooper_mode(fpv_mode=True)
    p3 = TMP_DIR / "vr_p3_trooper_seam_macro.png"
    render_cam(sc, Vector((0.38, -0.10, -0.12)), Vector((0.02, -0.30, -0.02)), 52.0, p3)
    panels.append(("3. Macro Seam Audit: 3mm Beveled Collar -> Ribbed Sleeve -> Contoured Elbow Cop", p3))

    # Panel 4: VR Mode Compatibility Audit (FPV_* hidden, FadeCuff visible + DC-15S Identity Grip!)
    sc = setup_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_arm4 = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_grip_blender(c_arm4, "Right", trigger_curl=0.42, grip_curl=0.95, is_trooper=True)
    set_trooper_mode(fpv_mode=False)
    bpy.ops.import_scene.gltf(filepath=str(DC15S_GLB))  # EXACT IDENTITY!
    p4 = TMP_DIR / "vr_p4_trooper_vr_fadecuff.png"
    render_cam(sc, Vector((0.52, 0.06, 0.16)), Vector((0.0, -0.05, 0.02)), 44.0, p4)
    panels.append(("4. 501st Trooper VR Mode Check (FPV_* Hidden, Smooth Alpha FadeCuff Intact)", p4))

    # Assemble crisp 2x2 studio sheet
    pad = 14
    lbl_h = 34
    hdr_h = 44
    im0 = Image.open(panels[0][1]).convert("RGB")
    cw, ch = im0.size
    w_tot = 2 * cw + 3 * pad
    h_tot = hdr_h + 2 * (ch + lbl_h) + 3 * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 13),
        "Order 66: Fall of the Temple (v1.22.0) — AAA Trooper FPV & VR Hands Audit (Seamless Corrugated Sleeve, Elbow Cop, Bicep Cuff & VR FadeCuff)",
        fill=(232, 238, 250),
    )
    for idx, (label, path) in enumerate(panels):
        r, c = idx // 2, idx % 2
        x = pad + c * (cw + pad)
        y = hdr_h + pad + r * (ch + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + cw + 1, y + lbl_h + ch + 1], outline=(64, 82, 114), width=1)
        draw.rectangle([x, y, x + cw, y + lbl_h], fill=(22, 28, 40))
        draw.text((x + 10, y + 10), label, fill=(235, 240, 252))
        sheet.paste(Image.open(path).convert("RGB"), (x, y + lbl_h))

    OUT_RENDER.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT_RENDER)
    print(f"[VR HAND AUDIT] Saved {OUT_RENDER}")


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Build Order 66 AAA VR & FPV Hands")
    parser.add_argument("--only", choices=["all", "trooper", "jedi", "render"], default="all")
    args = parser.parse_args(argv)
    try:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        all_specs = [
            ("trooper",    "Right", OUT_DIR / "vr_hand_trooper_r.glb"),
            ("trooper",    "Left",  OUT_DIR / "vr_hand_trooper_l.glb"),
            ("jedi",       "Right", OUT_DIR / "vr_hand_jedi_r.glb"),
            ("jedi",       "Left",  OUT_DIR / "vr_hand_jedi_l.glb"),
            ("jedi_robed", "Right", OUT_DIR / "vr_hand_jedi_robed_r.glb"),
            ("jedi_robed", "Left",  OUT_DIR / "vr_hand_jedi_robed_l.glb"),
        ]
        if args.only == "trooper":
            specs = [s for s in all_specs if s[0] == "trooper"]
        elif args.only == "jedi":
            specs = [s for s in all_specs if s[0] != "trooper"]
        elif args.only == "render":
            specs = []
        else:
            specs = all_specs

        for style, side, out_glb in specs:
            build_and_export_vr_hand(style, side, out_glb)
        render_audit_sheet()
        print(f"[VR HANDS] Completed --only={args.only} ({len(specs)} GLBs exported + audit sheet).")
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
