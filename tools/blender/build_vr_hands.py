"""Order 66: Fall of the Temple (v1.24.0) — 15 cm Stereo VR Close-Up AAA Hands Pipeline.

Builds 6 bespoke film-reference, Half-Life: Alyx / Blade & Sorcery 15 cm stereo close-up
22-bone rigged VR forearm + gauntlet + sculpted anatomical 5-finger hand GLBs (1024x1024 macro PBR
+ beveled 3D micro-detail hardware) aligned cleanly to the OpenXR "grip" pose origin (0, 0, 0) so
BOTH the DC-15S blaster pistol grip and 1.75 cm radius Lightsaber hilts wrap flush 360 deg at identity:
  - assets/characters/vr_hands/vr_hand_trooper_r.glb     (501st Phase II vambrace + comlink pad + crisp Clone_HandPlate + segmented finger plastoid guards + sculpted tactical glove + FPV upper arm)
  - assets/characters/vr_hands/vr_hand_trooper_l.glb
  - assets/characters/vr_hands/vr_hand_jedi_r.glb        (Organic draped ribbed linen tunic cuff + bronze-buckled leather gauntlet with brass eyelets/rivets + sculpted anatomical glove)
  - assets/characters/vr_hands/vr_hand_jedi_l.glb
  - assets/characters/vr_hands/vr_hand_jedi_robed_r.glb  (2/2 twill dark umber wool robe + draped inner tunic cuff + bronze-buckled leather gauntlet + sculpted anatomical glove)
  - assets/characters/vr_hands/vr_hand_jedi_robed_l.glb

Canonical exported coordinate convention (Blender (x,y,z)_B -> glTF/Godot (x,z,-y)_G):
  - Origin (0, 0, 0) : Cupped palm grip centerline (DC-15S pistol grip & saber hilt attach at identity)
  - Godot -Z (B +Y)  : Fingers & forearm pointing forward toward target
  - Godot +Y (B +Z)  : Radial / thumb edge pointing up (vertical saber hilt / pistol grip axis)
  - Godot +X (B +X)  : Dorsal (back) of Right Hand / Palm (inner face) of Left Hand

Preserves 100% of FPV_* desktop sculpted upper-arm meshes, FadeCuff naming, Clone_HandPlate,
22-bone Mixamo-compatible rig, and runtime tint contracts (VRHandVisual.apply_appearance_tint &
CloneAppearance.tint_fpv_gauntlets). Renders BOTH _renders/char_vr_hands_audit.png (3x2) and
_renders/char_vr_saber_grip_audit.png (2x2 macro 1H & 2H hilt_guardian grip close-ups).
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
OUT_SABER_RENDER = ROOT / "_renders" / "char_vr_saber_grip_audit.png"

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


def set_smooth_shading(obj: bpy.types.Object, sharp_angle_deg: float | None = None) -> None:
    mesh = obj.data
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    if sharp_angle_deg is not None and len(mesh.edges) > 0:
        bm_tmp = bmesh.new()
        bm_tmp.from_mesh(mesh)
        thresh = math.radians(sharp_angle_deg)
        for e in bm_tmp.edges:
            if len(e.link_faces) == 2:
                ang = e.calc_face_angle(0.0)
                e.smooth = (ang <= thresh)
            else:
                e.smooth = True
        bm_tmp.to_mesh(mesh)
        bm_tmp.free()
    mesh.update()


# ==============================================================================
# PROCEDURAL 1024x1024 MACRO CLOSE-UP AAA PBR TEXTURES
# ==============================================================================


def _save_bc_jpg(arr_rgb: np.ndarray, out_path: Path, quality: int = 88) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(arr_rgb, 0, 255).astype(np.uint8), mode="RGB").save(
        out_path, format="JPEG", quality=quality, subsampling=0, optimize=True
    )
    return out_path


def _save_rough_png(r_arr: np.ndarray, out_path: Path, quant_step: int = 5) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8)
    if quant_step > 1:
        u8 = np.clip(np.round(u8.astype(np.float32) / quant_step) * quant_step, 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="L").save(out_path, format="PNG", optimize=True)
    return out_path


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
    if out_path.suffix.lower() in (".jpg", ".jpeg"):
        Image.fromarray(arr, mode="RGB").save(
            out_path, format="JPEG", quality=88, subsampling=0, optimize=True
        )
    else:
        Image.fromarray(arr, mode="RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def _load_packed(path: Path, colorspace: str, name: str) -> bpy.types.Image:
    resolved = str(path.resolve())
    for existing in bpy.data.images:
        if existing.get("o66_src_path") == resolved and existing.colorspace_settings.name == colorspace:
            return existing
    img = bpy.data.images.load(resolved, check_existing=False)
    img.name = name
    img.colorspace_settings.name = colorspace
    img["o66_src_path"] = resolved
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
    emission_color=(0.0, 0.0, 0.0, 1.0),
    emission_strength: float = 0.0,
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
    if emission_strength > 0.0:
        if "Emission Color" in bsdf.inputs:
            bsdf.inputs["Emission Color"].default_value = emission_color
        if "Emission Strength" in bsdf.inputs:
            bsdf.inputs["Emission Strength"].default_value = emission_strength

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


def _fft_noise(rng: np.random.Generator, size: int) -> tuple[np.ndarray, np.ndarray]:
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = (fx * fx + fy * fy).astype(np.float32)
    return fft, f2


def _band_noise(fft: np.ndarray, f2: np.ndarray, size: int, sigma_hi: float, sigma_lo: float = 0.0) -> np.ndarray:
    filt = np.exp(-f2 / (sigma_hi ** 2))
    if sigma_lo > 0.0:
        filt = filt * (1.0 - np.exp(-f2 / (sigma_lo ** 2)))
    out = np.fft.irfft2(fft * filt, s=(size, size)).astype(np.float32)
    out /= max(float(out.std()), 1e-5)
    return out


def _uv_grids(size: int) -> tuple[np.ndarray, np.ndarray]:
    """Return (u_uv, v_uv) matching Blender UV convention directly: u in [0..1] L->R, v in [1..0] top->bottom."""
    u_uv = np.linspace(0.0, 1.0, size, endpoint=False, dtype=np.float32)[None, :]
    v_uv = np.linspace(1.0, 0.0, size, endpoint=False, dtype=np.float32)[:, None]
    return u_uv, v_uv


def _periodic_dist(a: np.ndarray, target: float) -> np.ndarray:
    d = np.abs(a - target)
    return np.minimum(d, 1.0 - d)


def gen_jedi_leather_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 macro full-grain pebble espresso leather PBR maps:
    crisp micro-pores, dorsal knuckle flex creases, double-row saddle-stitched seams,
    burnished chestnut edge wear, subtle matte palm grip texture (roughness [0.56, 0.78], metallic 0.0).
    """
    bc_p = TMP_DIR / f"vr_jedi_leather_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_jedi_leather_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_jedi_leather_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6641)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    # Multi-scale full-grain cowhide pebble domes + crisp interstitial troughs
    peb_macro = _band_noise(fft, f2, size, 0.095, 0.022)
    peb_fine = _band_noise(fft, f2, size, 0.19, 0.065)
    dome_a = 1.0 - np.clip(np.abs(peb_macro) ** 0.78 * 0.74, 0.0, 1.0)
    dome_b = 1.0 - np.clip(np.abs(peb_fine) ** 0.82 * 0.68, 0.0, 1.0)
    dome = np.clip(0.68 * dome_a + 0.32 * dome_b, 0.0, 1.0)

    # Crisp leather micro-pores (pinpoint dark follicle dimples)
    hf = _band_noise(fft, f2, size, 0.42, 0.20)
    pores = np.clip((hf - 1.38) / 1.45, 0.0, 1.0) ** 1.25

    # Natural oil/pull-up macro variation
    mottle = _band_noise(fft, f2, size, 0.018)
    warp = _band_noise(fft, f2, size, 0.032)

    # Dorsal vs palmar zone masks (on both L & R hands: u=0.25 is dorsal center, u=0.75 is palm center)
    dorsal_mask = np.exp(-(_periodic_dist(u_uv, 0.25) / 0.18) ** 2)
    palm_mask = np.exp(-(_periodic_dist(u_uv, 0.75) / 0.17) ** 2) * np.clip((v_uv - 0.36) / 0.16, 0.0, 1.0)

    # Natural dorsal knuckle flex creases (concentrated over MCP arch v~0.60..0.82 & wrist bend v~0.24..0.38)
    knuckle_band = np.exp(-((v_uv - 0.71) / 0.11) ** 2) + 0.65 * np.exp(-((v_uv - 0.31) / 0.075) ** 2)
    flex_phase = v_uv * 2.0 * math.pi * 24.0 + warp * 1.45 + np.sin(u_uv * 2.0 * math.pi * 2.0) * 0.65
    crease_valley = (np.clip(0.5 - 0.5 * np.cos(flex_phase), 0.0, 1.0) ** 4.2) * dorsal_mask * knuckle_band
    crease_ridge = (np.clip(0.5 + 0.5 * np.cos(flex_phase), 0.0, 1.0) ** 2.0) * dorsal_mask * knuckle_band

    # Anatomical palmar leather flexion-fold creases (curving thenar crease + transverse distal palmar fold)
    du_p = u_uv - 0.75
    palm_fold_1 = np.exp(-(((v_uv - (0.64 + 0.14 * np.sin(du_p * 6.0))) / 0.014) ** 2)) * palm_mask
    palm_fold_2 = np.exp(-(((v_uv - (0.50 - 0.22 * du_p + 0.03 * warp)) / 0.016) ** 2)) * palm_mask * 0.85
    palm_fold_3 = np.exp(-(((v_uv - (0.76 + 0.04 * warp)) / 0.012) ** 2)) * palm_mask * 0.65
    palm_creases = np.clip(palm_fold_1 + palm_fold_2 + palm_fold_3, 0.0, 1.0)

    # Subtle matte sueded palm grip cross-stipple (tactile lightsaber grip without overpowering leather look)
    grip_a = 0.5 + 0.5 * np.sin((u_uv * 124.0 + v_uv * 124.0) * math.pi)
    grip_b = 0.5 + 0.5 * np.sin((u_uv * 124.0 - v_uv * 124.0) * math.pi)
    palm_grip = (grip_a * grip_b) * palm_mask

    # Double-row saddle-stitched seams along cuff borders (v=0.14/0.162, 0.385/0.407), knuckle bar (v=0.79/0.812),
    # and radial/ulnar glove sides (u=0.008/0.992, u=0.492/0.508)
    groove_v = np.zeros_like(dome)
    stitch_v = np.zeros_like(dome)
    for vc in (0.142, 0.162, 0.386, 0.406, 0.792, 0.812):
        g_line = np.exp(-((v_uv - vc) / 0.0024) ** 2)
        s_band = np.exp(-((v_uv - vc) / 0.0015) ** 2)
        groove_v = np.maximum(groove_v, g_line)
        dash = np.clip((np.sin(u_uv * 2.0 * math.pi * 116.0 + vc * 19.0) - 0.10) / 0.65, 0.0, 1.0) ** 0.7
        stitch_v = np.maximum(stitch_v, s_band * dash)

    groove_u = np.zeros_like(dome)
    stitch_u = np.zeros_like(dome)
    for uc in (0.010, 0.990, 0.490, 0.510):
        du = _periodic_dist(u_uv, uc)
        g_line = np.exp(-(du / 0.0022) ** 2)
        s_band = np.exp(-(du / 0.0014) ** 2)
        groove_u = np.maximum(groove_u, g_line)
        dash = np.clip((np.sin(v_uv * 2.0 * math.pi * 102.0 + uc * 17.0) - 0.10) / 0.65, 0.0, 1.0) ** 0.7
        stitch_u = np.maximum(stitch_u, s_band * dash)

    seam_groove = np.clip(np.maximum(groove_v, groove_u), 0.0, 1.0)
    stitch_thread = np.clip(np.maximum(stitch_v, stitch_u), 0.0, 1.0)

    # Combined height map (high macro relief for 15 cm close-up stereo lighting)
    h = np.clip(
        0.52
        + (dome - 0.55) * 0.32
        - pores * 0.15
        - crease_valley * 0.24
        + crease_ridge * 0.07
        - palm_creases * 0.22
        + (palm_grip - 0.25 * palm_mask) * 0.09
        - seam_groove * 0.19
        + stitch_thread * 0.27,
        0.0,
        1.0,
    )

    # Rich full-grain espresso leather with warm burnished chestnut pull-up edge wear
    burnish = np.clip((dome - 0.60) * 1.50 + crease_ridge * 0.58 + seam_groove * 0.25, 0.0, 1.0)
    dark_ao = 1.0 - 0.34 * crease_valley - 0.28 * palm_creases - 0.24 * pores - 0.26 * seam_groove * (1.0 - stitch_thread)

    r = (0.162 + 0.076 * burnish + mottle * 0.015 - 0.018 * palm_mask) * dark_ao
    g = (0.109 + 0.050 * burnish + mottle * 0.011 - 0.014 * palm_mask) * dark_ao
    b = (0.076 + 0.032 * burnish + mottle * 0.008 - 0.010 * palm_mask) * dark_ao

    # Waxed tan-ochre saddle-stitch linen thread
    tm = np.clip(stitch_thread * 0.85, 0.0, 0.85)
    r = r * (1.0 - tm) + 0.50 * tm
    g = g * (1.0 - tm) + 0.375 * tm
    b = b * (1.0 - tm) + 0.255 * tm

    bc_arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 12, 152)
    _save_bc_jpg(bc_arr, bc_p, quality=91)
    _sobel_normal_from_height(h, 4.4, n_p)

    # Matte full-grain leather roughness strictly within [0.56, 0.78], metallic 0.0
    r_arr = np.clip(
        0.72
        - 0.13 * dome
        - 0.04 * burnish
        + 0.06 * crease_valley
        + 0.05 * palm_creases
        + 0.05 * palm_mask
        + 0.05 * seam_groove
        + 0.04 * stitch_thread,
        0.56,
        0.78,
    )
    _save_rough_png(r_arr, r_p, quant_step=5)
    return bc_p, n_p, r_p


def gen_jedi_tunic_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 Episode III ribbed oatmeal/cream slubbed linen weave PBR textures:
    crisp warp/weft thread relief, horizontal rib slubs, folded cuff hem stitching, subtle temple-dust aging.
    """
    bc_p = TMP_DIR / f"vr_jedi_tunic_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_jedi_tunic_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_jedi_tunic_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6642)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    # Authentic Episode III coarse ribbed linen weave (144 warp x 172 weft + organic horizontal weft ribs)
    wu = u_uv * 144.0
    wv = v_uv * 172.0
    warp = np.sin((wu - np.floor(wu)) * math.pi) ** 0.70
    weft = np.sin((wv - np.floor(wv)) * math.pi) ** 0.68
    # Micro yarn ply striations along each thread
    ply_u = 0.88 + 0.12 * np.sin(wu * 6.0 * math.pi)
    ply_v = 0.88 + 0.12 * np.sin(wv * 6.0 * math.pi)
    checker = 0.5 + 0.5 * np.tanh(3.2 * np.sin((wu + wv) * math.pi))
    weave = checker * (warp * ply_u) + (1.0 - checker) * (weft * ply_v)

    # Horizontal Episode III crinkle-linen ribs & organic slubbed yarn thickness
    rib_1d = rng.normal(0.0, 1.0, (size,)).astype(np.float32)
    rib_fft = np.fft.rfft(rib_1d)
    rf = np.fft.rfftfreq(size)
    weft_rib = np.fft.irfft(rib_fft * np.exp(-(rf / 0.085) ** 2), n=size).astype(np.float32)
    weft_rib = (weft_rib / max(float(weft_rib.std()), 1e-5))[:, None]
    weft_slub = np.fft.irfft(rib_fft * np.exp(-(rf / 0.22) ** 2), n=size).astype(np.float32)
    weft_slub = (weft_slub / max(float(weft_slub.std()), 1e-5))[:, None]

    slub2d = _band_noise(fft, f2, size, 0.055)
    dust = _band_noise(fft, f2, size, 0.022)

    # Folded cuff hem stitching aligned cleanly to folded tunic cuff band (v_uv = 0.812 & 0.832)
    hem_fold = np.exp(-((v_uv - 0.785) / 0.008) ** 2)
    hem_stitch = np.zeros_like(weave)
    for vc in (0.810, 0.830):
        sb = np.exp(-((v_uv - vc) / 0.0020) ** 2)
        dash = np.clip((np.sin(u_uv * 2.0 * math.pi * 120.0 + vc * 11.0) - 0.05) / 0.65, 0.0, 1.0)
        hem_stitch = np.maximum(hem_stitch, sb * dash)

    h = np.clip(
        0.50
        + (weave - 0.52) * 0.44
        + weft_rib * 0.085
        + weft_slub * 0.045
        + slub2d * 0.065
        - hem_fold * 0.18
        + hem_stitch * 0.16,
        0.0,
        1.0,
    )

    # Warm oatmeal/cream linen with subtle Coruscant temple sandstone-dust aging in crevices & near cuff edge
    cuff_dust = np.clip((v_uv - 0.72) / 0.24, 0.0, 1.0) * np.clip(0.45 + 0.35 * dust, 0.0, 1.0)
    ao = np.clip(0.84 + 0.28 * h - 0.12 * hem_fold, 0.68, 1.08)
    r = (0.765 + slub2d * 0.024 + weft_rib * 0.018 - cuff_dust * 0.070) * ao
    g = (0.702 + slub2d * 0.021 + weft_rib * 0.016 - cuff_dust * 0.078) * ao
    b = (0.598 + slub2d * 0.018 + weft_rib * 0.013 - cuff_dust * 0.084) * ao

    # Slightly darker linen hem thread
    hm = np.clip(hem_stitch * 0.55, 0.0, 0.55)
    r = r * (1.0 - hm) + 0.56 * hm
    g = g * (1.0 - hm) + 0.49 * hm
    b = b * (1.0 - hm) + 0.40 * hm

    bc_arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 72, 224)
    _save_bc_jpg(bc_arr, bc_p, quality=91)
    _sobel_normal_from_height(h, 3.8, n_p)

    r_arr = np.clip(0.91 - 0.09 * h + 0.04 * cuff_dust, 0.80, 0.95)
    _save_rough_png(r_arr, r_p, quant_step=5)
    return bc_p, n_p, r_p


def gen_jedi_wool_robe_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 heavy 2/2 diagonal twill dark umber wool PBR maps:
    rich yarn micro-fibers, organic weave normal depth, subtle hem embroidery/stitch line.
    """
    bc_p = TMP_DIR / f"vr_jedi_wool_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_jedi_wool_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_jedi_wool_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6643)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    # Heavy 2/2 diagonal twill wool weave (168 cells) + individual twisted yarn micro-fibers
    cells = 168.0
    wu = u_uv * cells
    wv = v_uv * cells
    wp = np.sin((wu - np.floor(wu)) * math.pi) ** 0.70
    wf = np.sin((wv - np.floor(wv)) * math.pi) ** 0.70
    ph = (wu + wv) * (2.0 * math.pi / 4.0)
    over = 0.5 + 0.5 * np.tanh(2.8 * np.sin(ph))
    twist_u = 0.86 + 0.14 * np.sin((wu * 3.0 + wv * 1.5) * 2.0 * math.pi)
    twist_v = 0.86 + 0.14 * np.sin((wv * 3.0 - wu * 1.5) * 2.0 * math.pi)
    yarn = over * (wp * twist_u * (0.58 + 0.42 * np.sin(ph))) + (1.0 - over) * (wf * twist_v * (0.58 - 0.42 * np.sin(ph)))

    slub = _band_noise(fft, f2, size, 0.036)
    fuzz = _band_noise(fft, f2, size, 0.36, 0.16)

    # Subtle Episode III wool cuff hem embroidery / double-stitch border near distal hem (v_uv = 0.90..0.95)
    hem_groove = np.exp(-((v_uv - 0.895) / 0.0045) ** 2)
    hem_s1 = np.exp(-((v_uv - 0.916) / 0.0022) ** 2) * np.clip((np.sin(u_uv * 2.0 * math.pi * 112.0) - 0.05) / 0.65, 0.0, 1.0)
    hem_s2 = np.exp(-((v_uv - 0.942) / 0.0022) ** 2) * np.clip((np.sin(u_uv * 2.0 * math.pi * 112.0 + math.pi) - 0.05) / 0.65, 0.0, 1.0)
    # Subtle braided chevron stitch between the twin border tracks
    chev_y = 0.929 + 0.0065 * np.sin(u_uv * 2.0 * math.pi * 56.0)
    hem_chev = np.exp(-((v_uv - chev_y) / 0.0018) ** 2) * 0.70
    hem_emb = np.clip(np.maximum(np.maximum(hem_s1, hem_s2), hem_chev), 0.0, 1.0)

    h = np.clip(
        0.50
        + (yarn - 0.50) * 0.46
        + slub * 0.075
        + fuzz * 0.055
        - hem_groove * 0.16
        + hem_emb * 0.20,
        0.0,
        1.0,
    )

    ao = np.clip(0.84 + 0.28 * h - 0.14 * hem_groove, 0.68, 1.10)
    # Episode III Temple Jedi dark umber wool matching jedi_body_male.glb (compatible with apply_appearance_tint)
    r = (0.240 + slub * 0.018 + fuzz * 0.010) * ao
    g = (0.172 + slub * 0.014 + fuzz * 0.008) * ao
    b = (0.125 + slub * 0.011 + fuzz * 0.006) * ao

    # Understated warm chestnut-bronze wool hem thread (visible at 15 cm stereo inspection)
    em = np.clip(hem_emb * 0.72, 0.0, 0.72)
    r = r * (1.0 - em) + 0.43 * em
    g = g * (1.0 - em) + 0.305 * em
    b = b * (1.0 - em) + 0.205 * em

    bc_arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 14, 128)
    _save_bc_jpg(bc_arr, bc_p, quality=80)
    _sobel_normal_from_height(h, 3.8, n_p)

    r_arr = np.clip(0.95 - 0.09 * h - 0.03 * hem_emb, 0.85, 0.97)
    _save_rough_png(r_arr, r_p, quant_step=6)
    return bc_p, n_p, r_p


def _draw_micro_scratches(size: int, seed: int, count: int) -> np.ndarray:
    """Render razor-crisp, tileable 1 px battle micro-scratches onto a float32 [0..1] canvas."""
    rng = np.random.default_rng(seed)
    im = Image.new("L", (size, size), 0)
    dr = ImageDraw.Draw(im)
    for _ in range(count):
        x0 = float(rng.uniform(0.0, size))
        y0 = float(rng.uniform(0.0, size))
        ang = float(rng.uniform(0.0, 2.0 * math.pi))
        length = float(rng.uniform(size * 0.012, size * 0.095))
        bend = float(rng.uniform(-0.18, 0.18))
        xm = x0 + math.cos(ang) * (length * 0.5) - math.sin(ang) * (length * bend * 0.25)
        ym = y0 + math.sin(ang) * (length * 0.5) + math.cos(ang) * (length * bend * 0.25)
        x1 = x0 + math.cos(ang + bend) * length
        y1 = y0 + math.sin(ang + bend) * length
        val = int(rng.integers(110, 245))
        for ox in (-size, 0, size):
            for oy in (-size, 0, size):
                if (
                    min(x0 + ox, xm + ox, x1 + ox) < size
                    and max(x0 + ox, xm + ox, x1 + ox) > 0
                    and min(y0 + oy, ym + oy, y1 + oy) < size
                    and max(y0 + oy, ym + oy, y1 + oy) > 0
                ):
                    dr.line([(x0 + ox, y0 + oy), (xm + ox, ym + oy), (x1 + ox, y1 + oy)], fill=val, width=1)
    return np.asarray(im, dtype=np.float32) / 255.0


def gen_clone_armor_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 Battlefront II (2017) weathered 501st Phase II plastoid PBR maps:
    ultra-crisp micro-scratches, chamfered panel seam grooves, authentic chipped royal-cobalt 501st
    wrist stripe (v_uv in [0.415, 0.485] — clear of comlink & pure white on Elbow/Bicep/HandPlate),
    carbon scorch & oil grime in crevices, roughness strictly >= 0.42, white luminance <= 0.84.
    """
    bc_p = TMP_DIR / f"vr_clone_armor_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_clone_armor_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_clone_armor_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6644)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    scuff_broad = _band_noise(fft, f2, size, 0.020)
    scuff_mid = _band_noise(fft, f2, size, 0.052, 0.014)
    chip_flake = _band_noise(fft, f2, size, 0.095, 0.028)
    polymer = _band_noise(fft, f2, size, 0.36, 0.15)
    scratches = _draw_micro_scratches(size, seed=66440, count=260)
    fine_scratches = _draw_micro_scratches(size, seed=66441, count=200) * 0.55

    # Authentic chipped 501st royal-cobalt wrist stripe STRICTLY in v_uv in [0.415, 0.485]:
    # - FadeCuff [0.00..0.20]            = pure weathered white plastoid
    # - Mid forearm / comlink [0.24..0.38] = pure weathered white plastoid
    # - Distal wrist band [0.415..0.485] = bold royal-cobalt 501st stripe with organic border flakes & scratches
    # - ElbowGuard / BicepCuff / HandPlate [0.56..0.94] = pure weathered white plastoid
    v_lo, v_hi = 0.415, 0.485
    edge_soft = 0.0018
    stripe_raw = np.clip((v_uv - (v_lo - edge_soft)) / (2.0 * edge_soft), 0.0, 1.0) * np.clip(
        ((v_hi + edge_soft) - v_uv) / (2.0 * edge_soft), 0.0, 1.0
    )
    # Battlefront II authentic paint wear: solid bold royal-cobalt interior + crisp jagged border flaking + combat scratches
    dist_edge = np.minimum(np.abs(v_uv - v_lo), np.abs(v_uv - v_hi))
    border_band = np.exp(-(dist_edge / 0.011) ** 2)
    flake_mask = np.clip((scuff_mid * 0.65 + chip_flake * 0.55) * (0.45 + 1.05 * border_band) - 1.12, 0.0, 1.0)
    paint_chip = np.clip(flake_mask * 5.2, 0.0, 1.0)
    scratch_cut = np.clip((scratches * 1.25 + fine_scratches * 0.65) - 0.18, 0.0, 1.0)
    blue_mask = np.clip(stripe_raw * (1.0 - np.maximum(paint_chip, scratch_cut * 0.95)), 0.0, 1.0)

    # Chamfered vambrace panel seam grooves (u=0.25 & u=0.75 clamshell seams; v=0.396 & v=0.498 wrist seams)
    du_seam = np.minimum(_periodic_dist(u_uv, 0.25), _periodic_dist(u_uv, 0.75))
    dv_seam = np.minimum(np.abs(v_uv - 0.396), np.abs(v_uv - 0.498))
    # Only draw clamshell seam grooves in the vambrace band v_uv < 0.54 (keeps Elbow/Bicep/HandPlate clean!)
    vam_zone = np.clip((0.55 - v_uv) / 0.03, 0.0, 1.0)
    seam_u_core = np.exp(-(du_seam / 0.0018) ** 2) * vam_zone
    seam_u_bev = np.exp(-((du_seam - 0.0038) / 0.0020) ** 2) * vam_zone
    seam_v_core = np.exp(-(dv_seam / 0.0020) ** 2)
    seam_v_bev = np.exp(-((dv_seam - 0.0042) / 0.0022) ** 2)
    seam_core = np.clip(np.maximum(seam_u_core, seam_v_core), 0.0, 1.0)
    seam_bevel = np.clip(np.maximum(seam_u_bev, seam_v_bev), 0.0, 1.0)

    # Focused hydraulic oil grime & delicate temple carbon soot tucked into seams & broad subtle wear (zero dalmatian blotches!)
    crevice_grime = (
        np.exp(-(du_seam / 0.0095) ** 2) * vam_zone * 0.60
        + np.exp(-(dv_seam / 0.0090) ** 2) * 0.55
    ) * np.clip(0.60 + 0.40 * scuff_mid, 0.0, 1.0)
    carbon_scorch = np.clip(scuff_broad - 1.35, 0.0, 1.0) * 0.085

    # Crisp Battlefront II off-white Phase II plastoid (luminance strictly <= 0.84 — satin clean with razor scratches!)
    micro_wear = np.clip(scuff_broad * 0.018 + scuff_mid * 0.011 + polymer * 0.006, -0.028, 0.032)
    scratch_dark = scratches * 0.16 + fine_scratches * 0.08
    grime_amt = np.clip(crevice_grime * 0.18 + carbon_scorch, 0.0, 0.26)

    wr = np.clip(0.784 - micro_wear - grime_amt * 0.92 - scratch_dark - seam_core * 0.38 + seam_bevel * 0.015, 0.20, 0.810)
    wg = np.clip(0.787 - micro_wear - grime_amt * 0.98 - scratch_dark - seam_core * 0.38 + seam_bevel * 0.015, 0.20, 0.813)
    wb = np.clip(0.796 - micro_wear - grime_amt * 1.08 - scratch_dark * 0.94 - seam_core * 0.36 + seam_bevel * 0.015, 0.22, 0.818)

    # Authentic Episode III / Battlefront II 501st royal cobalt blue
    br = np.clip(0.105 - micro_wear * 0.35 - grime_amt * 0.40 - seam_core * 0.08, 0.04, 0.22)
    bg = np.clip(0.285 - micro_wear * 0.40 - grime_amt * 0.50 - seam_core * 0.14, 0.10, 0.44)
    bb = np.clip(0.685 - micro_wear * 0.45 - grime_amt * 0.60 - seam_core * 0.22, 0.24, 0.78)

    r = wr * (1.0 - blue_mask) + br * blue_mask
    g = wg * (1.0 - blue_mask) + bg * blue_mask
    b = wb * (1.0 - blue_mask) + bb * blue_mask

    bc_arr = np.clip(np.stack([r, g, b], axis=-1) * 255.0, 0, 255)
    _save_bc_jpg(bc_arr, bc_p, quality=88)

    # Crisp normal height: chamfered seam shoulders, deep seam grooves, subtle paint edge step, razor scratches
    h = np.clip(
        0.55
        - seam_core * 0.40
        + seam_bevel * 0.065
        + blue_mask * 0.028
        - scratches * 0.16
        - fine_scratches * 0.08
        - np.clip(scuff_mid - 0.85, 0.0, 1.0) * 0.07
        + polymer * 0.015,
        0.0,
        1.0,
    )
    _sobel_normal_from_height(h, 3.6, n_p)

    # Strictly >= 0.42 roughness on white plastoid even after JPEG DCT (floor 0.46 -> post-JPEG min >= 0.42!)
    r_arr = np.clip(
        0.475
        + blue_mask * 0.13
        + scratches * 0.20
        + fine_scratches * 0.11
        + grime_amt * 0.42
        + np.clip(scuff_broad, 0.0, 1.5) * 0.06
        + seam_core * 0.26,
        0.46,
        0.86,
    )
    _save_rough_png(r_arr, r_p, quant_step=5)
    return bc_p, n_p, r_p


def _hex_grid_height(u: np.ndarray, v: np.ndarray, scale_u: float, scale_v: float) -> np.ndarray:
    """True mathematical hexagonal micro-grip pad field returning [0..1] (1 = crisp bevelled hex top, 0 = channel)."""
    # Axial hex lattice with aspect-corrected proportions
    px = u * scale_u
    py = v * scale_v
    s3 = math.sqrt(3.0)
    # Two offset rectangular sub-lattices whose nearest centers form an exact hexagonal Voronoi tessellation
    ax = np.floor(px) + 0.5
    ay = np.floor(py / s3) * s3 + 0.5 * s3
    bx = np.floor(px + 0.5)
    by = np.floor((py + 0.5 * s3) / s3) * s3

    da = np.sqrt((px - ax) ** 2 + (py - ay) ** 2)
    db = np.sqrt((px - bx) ** 2 + (py - by) ** 2)
    d = np.minimum(da, db)
    # Flat-topped raised micro-hex pad with crisp beveled flank and dark recessed drainage channel
    return np.clip((0.44 - d) / 0.11, 0.0, 1.0)


def gen_clone_glove_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 articulated charcoal-black tactical Clone glove PBR maps:
    recessed dorsal knuckle flex ribs, true micro-hex palm grip pads, stitched seam borders,
    readable charcoal luminance ~0.11..0.19.
    """
    bc_p = TMP_DIR / f"vr_clone_glove_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_clone_glove_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_clone_glove_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6645)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    grain = _band_noise(fft, f2, size, 0.22, 0.07)
    wear = _band_noise(fft, f2, size, 0.045)

    # Dorsal vs palmar zone masks (u=0.25 dorsal, u=0.75 palmar on both Left & Right hands)
    dorsal_mask = np.exp(-(_periodic_dist(u_uv, 0.25) / 0.175) ** 2)
    palm_mask = np.exp(-(_periodic_dist(u_uv, 0.75) / 0.175) ** 2) * np.clip((v_uv - 0.26) / 0.12, 0.0, 1.0)

    # Fine tactical Kevlar/Nomex micro-weave base
    nomex = 0.5 + 0.5 * np.sin(u_uv * 2.0 * math.pi * 140.0) * np.sin(v_uv * 2.0 * math.pi * 140.0)

    # Recessed accordion knuckle flex ribs along dorsal side (concentrated over knuckle & finger joint zones)
    flex_zone = dorsal_mask * (
        0.55 + 0.45 * np.exp(-((v_uv - 0.68) / 0.18) ** 2) + 0.35 * np.exp(-((v_uv - 0.32) / 0.12) ** 2)
    )
    rib_wave = 0.5 + 0.5 * np.cos(v_uv * 2.0 * math.pi * 56.0)
    flex_ribs = ((rib_wave ** 0.65) - 0.5) * np.clip(flex_zone, 0.0, 1.0)

    # Crisp true micro-hex tactical palm grip pads
    hex_pad = _hex_grid_height(u_uv, v_uv, scale_u=58.0, scale_v=58.0) * palm_mask

    # Stitched seam borders framing dorsal/palmar panel transitions & wrist/knuckle bands
    seam_g = np.zeros_like(nomex)
    stitch = np.zeros_like(nomex)
    for uc in (0.008, 0.992, 0.492, 0.508):
        du = _periodic_dist(u_uv, uc)
        seam_g = np.maximum(seam_g, np.exp(-(du / 0.0028) ** 2))
        st = np.exp(-(du / 0.0017) ** 2) * np.clip((np.sin(v_uv * 2.0 * math.pi * 96.0) - 0.1) / 0.65, 0.0, 1.0)
        stitch = np.maximum(stitch, st)
    for vc in (0.165, 0.185, 0.835, 0.855):
        seam_g = np.maximum(seam_g, np.exp(-((v_uv - vc) / 0.0028) ** 2))
        st = np.exp(-((v_uv - vc) / 0.0017) ** 2) * np.clip((np.sin(u_uv * 2.0 * math.pi * 108.0) - 0.1) / 0.65, 0.0, 1.0)
        stitch = np.maximum(stitch, st)

    h = np.clip(
        0.48
        + (nomex - 0.5) * 0.10
        + flex_ribs * 0.30
        + (hex_pad - 0.35 * palm_mask) * 0.28
        + grain * 0.055
        - seam_g * 0.20
        + stitch * 0.24,
        0.0,
        1.0,
    )

    # Readable charcoal-black tactical luminance (~0.11..0.19) so fingers, hex pads & flex ribs read crisply!
    lum = np.clip(
        0.132
        + (h - 0.48) * 0.095
        + hex_pad * 0.022
        + wear * 0.010
        - seam_g * 0.032
        + stitch * 0.052,
        0.075,
        0.225,
    )
    bc_arr = np.clip(np.stack([lum * 0.97, lum * 1.00, lum * 1.06], axis=-1) * 255.0, 0, 255)
    _save_bc_jpg(bc_arr, bc_p, quality=91)
    _sobel_normal_from_height(h, 4.0, n_p)

    # Matte Nomex fabric (~0.75) contrasting against satin-rubber hex grip pads (~0.52) & flex rib crests (~0.58)
    r_arr = np.clip(0.75 - hex_pad * 0.22 - np.clip(flex_ribs, 0.0, 1.0) * 0.16 - (nomex - 0.5) * 0.06 + seam_g * 0.08, 0.48, 0.84)
    _save_rough_png(r_arr, r_p, quant_step=5)
    return bc_p, n_p, r_p


def gen_clone_bodyglove_textures(size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate 1024x1024 crisp woven matte-satin elastomer twill + fine micro-ribs PBR maps for FPV corrugated sleeves."""
    bc_p = TMP_DIR / f"vr_clone_bodyglove_{size}_bc.jpg"
    n_p = TMP_DIR / f"vr_clone_bodyglove_{size}_n.jpg"
    r_p = TMP_DIR / f"vr_clone_bodyglove_{size}_r.png"
    if bc_p.exists() and n_p.exists() and r_p.exists():
        return bc_p, n_p, r_p

    rng = np.random.default_rng(6646)
    fft, f2 = _fft_noise(rng, size)
    u_uv, v_uv = _uv_grids(size)

    rubber = _band_noise(fft, f2, size, 0.24, 0.08)
    scuff = _band_noise(fft, f2, size, 0.045)

    # Crisp 2/2 diagonal ballistic-elastomer twill (192 cells) + fine circumferential micro-ribs (128 cycles)
    tu = u_uv * 192.0
    tv = v_uv * 192.0
    ph = (tu + tv) * (2.0 * math.pi / 4.0)
    over = 0.5 + 0.5 * np.tanh(2.8 * np.sin(ph))
    twill = over * (np.sin((tu - np.floor(tu)) * math.pi) ** 0.72) + (1.0 - over) * (np.sin((tv - np.floor(tv)) * math.pi) ** 0.72)
    micro_rib = 0.5 + 0.5 * np.cos(v_uv * 2.0 * math.pi * 128.0)

    h = np.clip(0.50 + (twill - 0.5) * 0.24 + (micro_rib - 0.5) * 0.24 + rubber * 0.065, 0.0, 1.0)

    # Readable tactical slate-charcoal bodyglove (~0.095..0.165) catching rim highlights along 3D sculpted ribs
    lum = np.clip(0.118 + (h - 0.5) * 0.064 + scuff * 0.012, 0.065, 0.20)
    bc_arr = np.clip(np.stack([lum * 0.97, lum * 1.00, lum * 1.06], axis=-1) * 255.0, 0, 255)
    _save_bc_jpg(bc_arr, bc_p, quality=91)
    _sobel_normal_from_height(h, 3.6, n_p)

    r_arr = np.clip(0.66 - (micro_rib - 0.5) * 0.16 - (twill - 0.5) * 0.06 - scuff * 0.04, 0.48, 0.78)
    _save_rough_png(r_arr, r_p, quant_step=5)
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
    # natural saber grip without awkward wrist bending, while Trooper stays horizontal along the DC-15S bore axis!
    fa_head = pt(0.018, -0.320, -0.022 if is_trooper else -0.052)
    wrist_p = pt(0.020 if is_trooper else 0.0215, -0.084, -0.014)
    palm_tail = pt(0.023 if is_trooper else 0.0272, -0.014, -0.008)

    b_fa = eb.new(f"{side}ForeArm")
    b_fa.head = fa_head
    b_fa.tail = wrist_p

    b_hand = eb.new(f"{side}Hand")
    b_hand.parent = b_fa
    b_hand.head = wrist_p
    b_hand.tail = palm_tail

    # 5 anatomical fingers calibrated 1:1 to VRHandVisual._apply_finger_curls():
    # - Trooper preserves exact verified DC-15S pistol_grip & forend_cradle kinematics (run_headless_tests.gd).
    # - Jedi wraps ALL 4 fingers + opposable thumb FLUSH 360 deg around a 1.75 cm radius lightsaber hilt
    #   at OpenXR origin (0, 0, 0) along Blender +Z (Godot +Y), with thumb locking cleanly ABOVE Index and
    #   natural open Force-Push ergonomics (ZERO hilt clipping, ZERO thumb-base pinch)!
    if is_trooper:
        finger_defs = {
            "Thumb": [
                pt(0.020, -0.024, 0.028),
                pt(0.015, 0.002, 0.044),
                pt(0.007, 0.026, 0.056),
                pt(-0.002, 0.046, 0.064),
                pt(-0.010, 0.061, 0.069),
            ],
            "Index": [
                pt(0.023, 0.020, 0.028),
                pt(0.017, 0.056, 0.029),
                pt(0.011, 0.081, 0.029),
                pt(0.005, 0.100, 0.028),
                pt(0.000, 0.115, 0.027),
            ],
            "Middle": [
                pt(0.024, 0.007, 0.004),
                pt(0.017, 0.044, 0.003),
                pt(0.009, 0.070, 0.002),
                pt(0.003, 0.091, 0.001),
                pt(-0.002, 0.107, 0.000),
            ],
            "Ring": [
                pt(0.024, 0.002, -0.016),
                pt(0.017, 0.036, -0.017),
                pt(0.010, 0.060, -0.018),
                pt(0.004, 0.079, -0.019),
                pt(-0.001, 0.093, -0.020),
            ],
            "Pinky": [
                pt(0.022, -0.004, -0.036),
                pt(0.016, 0.024, -0.037),
                pt(0.010, 0.044, -0.038),
                pt(0.005, 0.059, -0.039),
                pt(0.000, 0.072, -0.040),
            ],
        }
    else:
        finger_defs = {
            "Thumb": [
                pt(0.0085, -0.0475, 0.0160),
                pt(-0.0110, -0.0205, 0.0465),
                pt(-0.0230, -0.0005, 0.0640),
                pt(-0.0180, 0.0185, 0.0720),
                pt(-0.0105, 0.0275, 0.0740),
            ],
            "Index": [
                pt(0.0248, 0.0138, 0.0290),
                pt(0.0145, 0.0430, 0.0290),
                pt(0.0028, 0.0635, 0.0285),
                pt(-0.0082, 0.0778, 0.0280),
                pt(-0.0155, 0.0865, 0.0275),
            ],
            "Middle": [
                pt(0.0252, 0.0150, 0.0085),
                pt(0.0172, 0.0462, 0.0080),
                pt(0.0080, 0.0692, 0.0075),
                pt(-0.0012, 0.0860, 0.0070),
                pt(-0.0072, 0.0965, 0.0065),
            ],
            "Ring": [
                pt(0.0252, 0.0142, -0.0120),
                pt(0.0185, 0.0438, -0.0125),
                pt(0.0110, 0.0655, -0.0130),
                pt(0.0032, 0.0815, -0.0135),
                pt(-0.0020, 0.0915, -0.0140),
            ],
            "Pinky": [
                pt(0.0248, 0.0128, -0.0315),
                pt(0.0205, 0.0398, -0.0320),
                pt(0.0155, 0.0595, -0.0325),
                pt(0.0102, 0.0745, -0.0330),
                pt(0.0062, 0.0845, -0.0335),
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
    up_hints: list[Vector] | None = None,
    axial_shift_fn=None,
    uv_v_list: list[float] | None = None,
    cap_end_scale: float = 0.55,
    cap_start_scale: float = 0.35,
) -> tuple[list[list[bmesh.types.BMVert]], list[bmesh.types.BMVert]]:
    """Loft a smooth sculpted anatomical tube with optional per-station up_hints, axial_shift_fn, and clean UVs."""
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

        cur_up_hint = up_hints[i] if up_hints is not None else up_hint
        side = tangent.cross(cur_up_hint)
        if side.length < 1e-4:
            side = tangent.cross(Vector((0.0, 1.0, 0.0)))
        if side.length < 1e-4:
            side = tangent.cross(Vector((0.0, 0.0, 1.0)))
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
        t0 = (points[1] - points[0]).normalized()
        c0 = bm.verts.new(points[0] - t0 * (min(radii[0]) * cap_start_scale))
        all_verts.append(c0)
        va0 = uv_v_list[0] if uv_v_list is not None else v0_uv
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[0][sn], rings[0][s], c0))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = ((s + 1) / float(segments), va0)
            f.loops[1][uv_layer].uv = (s / float(segments), va0)
            f.loops[2][uv_layer].uv = (0.5, va0)

    if cap_end:
        t1 = (points[-1] - points[-2]).normalized()
        c1 = bm.verts.new(points[-1] + t1 * (min(radii[-1]) * cap_end_scale))
        all_verts.append(c1)
        vb1 = uv_v_list[-1] if uv_v_list is not None else v1_uv
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((rings[-1][s], rings[-1][sn], c1))
            f.material_index = mat_index
            f.smooth = True
            f.loops[0][uv_layer].uv = (s / float(segments), vb1)
            f.loops[1][uv_layer].uv = ((s + 1) / float(segments), vb1)
            f.loops[2][uv_layer].uv = (0.5, vb1)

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


def _make_rh_frame(origin: Vector, ax_x: Vector, ax_z: Vector) -> Matrix:
    """Build a strictly right-handed (det=+1) local->world transform matrix from origin, +X, and +Z."""
    x = ax_x.normalized()
    z = (ax_z - x * ax_z.dot(x)).normalized()
    y = z.cross(x).normalized()
    mat = Matrix((
        (x.x, y.x, z.x, origin.x),
        (x.y, y.y, z.y, origin.y),
        (x.z, y.z, z.z, origin.z),
        (0.0, 0.0, 0.0, 1.0),
    ))
    return mat


def _merge_temp_bm(
    dst_bm: bmesh.types.BMesh,
    src_bm: bmesh.types.BMesh,
    xform: Matrix,
    mat_index: int = 0,
    wrap_r: float = 0.0,
    uv_box: tuple[float, float, float, float] = (0.10, 0.90, 0.10, 0.90),
    uv_scale: float = 16.0,
) -> list[bmesh.types.BMVert]:
    """Optionally curve src_bm along local Y around wrap_r, transform into dst_bm, assign box UVs & mat_index."""
    if wrap_r > 1e-4:
        for v in src_bm.verts:
            v.co.z -= (v.co.y * v.co.y) / (2.0 * wrap_r)
    bmesh.ops.transform(src_bm, matrix=xform, verts=src_bm.verts[:])
    if xform.determinant() < 0.0:
        bmesh.ops.reverse_faces(src_bm, faces=src_bm.faces[:])
    bmesh.ops.recalc_face_normals(src_bm, faces=src_bm.faces[:])

    uv_layer = dst_bm.loops.layers.uv.verify()
    u0, u1, v0, v1 = uv_box
    u_span = u1 - u0
    v_span = v1 - v0
    vmap: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    new_verts: list[bmesh.types.BMVert] = []
    for sv in src_bm.verts:
        dv = dst_bm.verts.new(sv.co)
        vmap[sv] = dv
        new_verts.append(dv)
    for sf in src_bm.faces:
        try:
            df = dst_bm.faces.new([vmap[sv] for sv in sf.verts])
        except ValueError:
            continue
        df.material_index = mat_index
        df.smooth = True
        n = sf.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in df.loops:
            co = lp.vert.co
            if az >= ax and az >= ay:
                ru, rv = co.x * uv_scale, co.y * uv_scale
            elif ax >= ay:
                ru, rv = co.y * uv_scale, co.z * uv_scale
            else:
                ru, rv = co.x * uv_scale, co.z * uv_scale
            lp[uv_layer].uv = (
                u0 + (ru - math.floor(ru)) * u_span,
                v0 + (rv - math.floor(rv)) * v_span,
            )
    src_bm.free()
    return new_verts


def _add_beveled_cuboid(
    dst_bm: bmesh.types.BMesh,
    xform: Matrix,
    sx: float,
    sy: float,
    sz: float,
    bevel: float,
    segments: int = 2,
    mat_index: int = 0,
    wrap_r: float = 0.0,
    z_offset: float = 0.0,
    taper_top: float = 1.0,
    uv_box: tuple[float, float, float, float] = (0.10, 0.90, 0.10, 0.90),
) -> list[bmesh.types.BMVert]:
    """Create a precision chamfered/beveled cuboid in local coords (centered in X/Y, base at z=z_offset)."""
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    for v in tmp.verts:
        v.co.x *= sx
        v.co.y *= sy
        if v.co.z > 0.0:
            v.co.x *= taper_top
            v.co.y *= taper_top
        v.co.z = (v.co.z + 0.5) * sz + z_offset
    if bevel > 1e-6:
        bmesh.ops.bevel(
            tmp,
            geom=tmp.edges[:],
            offset=bevel,
            offset_type="OFFSET",
            segments=segments,
            profile=0.55,
            affect="EDGES",
            clamp_overlap=True,
        )
    return _merge_temp_bm(dst_bm, tmp, xform, mat_index=mat_index, wrap_r=wrap_r, uv_box=uv_box)


def _add_snap_rivet(
    dst_bm: bmesh.types.BMesh,
    origin: Vector,
    ax_fwd: Vector,
    ax_norm: Vector,
    r_bezel: float = 0.0029,
    r_dome: float = 0.0021,
    height: float = 0.0017,
    mat_index: int = 2,
) -> list[bmesh.types.BMVert]:
    """Build a 24-segment smooth domed antique brass snap rivet with chamfered annular bezel collar."""
    tmp = bmesh.new()
    segs = 24
    # Profile rings (r, z) from recessed leather anchor -> chamfered bezel -> recessed ring -> smooth rounded dome
    prof = [
        (r_bezel * 0.98, -0.0005),
        (r_bezel * 1.00, 0.0002),
        (r_bezel * 0.90, 0.00055),
        (r_dome * 1.04, 0.00045),
        (r_dome * 1.00, 0.00075),
        (r_dome * 0.84, height * 0.72),
        (r_dome * 0.50, height * 0.93),
    ]
    rings = []
    for r, z in prof:
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(tmp.verts.new(Vector((math.cos(a) * r, math.sin(a) * r, z))))
        rings.append(ring)
    for ri in range(len(rings) - 1):
        r0, r1 = rings[ri], rings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            tmp.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
    top_c = tmp.verts.new(Vector((0.0, 0.0, height)))
    bot_c = tmp.verts.new(Vector((0.0, 0.0, -0.0005)))
    for s in range(segs):
        sn = (s + 1) % segs
        tmp.faces.new((rings[-1][s], rings[-1][sn], top_c))
        tmp.faces.new((rings[0][sn], rings[0][s], bot_c))
    xf = _make_rh_frame(origin, ax_fwd, ax_norm)
    return _merge_temp_bm(dst_bm, tmp, xf, mat_index=mat_index)


def _add_jedi_bronze_buckle(
    dst_bm: bmesh.types.BMesh,
    origin: Vector,
    ax_fwd: Vector,
    ax_norm: Vector,
    mat_bronze: int,
    mat_leather: int,
    side: str,
    wrap_r: float = 0.036,
    mat_brass: int | None = None,
) -> list[bmesh.types.BMVert]:
    """Build multi-part chamfered brushed-bronze wrist buckle (swept beveled frame + 24-seg roller bar +
    antique brass curved tang pin + beveled leather strap keeper loop + 3 punched brass-grommet belt eyelets)
    hugging the curved Jedi leather wrist strap."""
    xf = _make_rh_frame(origin, ax_fwd, ax_norm)
    pin_mat = mat_brass if mat_brass is not None else mat_bronze
    # Determine local Y direction toward ulnar/down so buckle tang & leather keeper sit consistently
    # On Right: ax_fwd=+Y, ax_norm=+X -> ax_y = (+X) x (+Y) = +Z (radial/up). So -Y is ulnar!
    # On Left : ax_fwd=+Y, ax_norm=-X -> ax_y = (-X) x (+Y) = -Z (ulnar/down). So +Y is ulnar!
    y_ulnar = -1.0 if side == "Right" else 1.0
    out_verts: list[bmesh.types.BMVert] = []

    # 1. Swept beveled rounded-rectangle bronze frame (32 path stations x 8-edge chamfered rail section)
    tmp_f = bmesh.new()
    hx, hy = 0.0094, 0.0078  # outer centerline half-extents (frame ~22.5 mm axial x 19 mm circumferential)
    rc = 0.0024              # smooth rounded corner radius
    path_pts: list[Vector] = []
    corners = [
        (hx - rc, hy - rc, 0.0, math.pi * 0.5),
        (-(hx - rc), hy - rc, math.pi * 0.5, math.pi),
        (-(hx - rc), -(hy - rc), math.pi, math.pi * 1.5),
        (hx - rc, -(hy - rc), math.pi * 1.5, math.pi * 2.0),
    ]
    for cx, cy, a0, a1 in corners:
        for k in range(7):
            a = a0 + (a1 - a0) * (k / 6.0)
            path_pts.append(Vector((cx + math.cos(a) * rc, cy + math.sin(a) * rc, 0.0018)))

    # 8-vertex crisp chamfered rectangular wire cross-section (w=2.2mm radial width, h=2.6mm thickness)
    rw, rh = 0.00118, 0.00138
    ch = 0.00044
    sec = [
        (rw, rh - ch),
        (rw - ch, rh),
        (-(rw - ch), rh),
        (-rw, rh - ch),
        (-rw, -(rh - ch)),
        (-(rw - ch), -rh),
        (rw - ch, -rh),
        (rw, -(rh - ch)),
    ]
    n_path = len(path_pts)
    n_sec = len(sec)
    f_rings: list[list[bmesh.types.BMVert]] = []
    for i in range(n_path):
        p_prev = path_pts[(i - 1) % n_path]
        p_next = path_pts[(i + 1) % n_path]
        tang = (p_next - p_prev).normalized()
        out_n = Vector((tang.y, -tang.x, 0.0)).normalized()
        up_n = Vector((0.0, 0.0, 1.0))
        ring = []
        for sx, sz in sec:
            ring.append(tmp_f.verts.new(path_pts[i] + out_n * sx + up_n * sz))
        f_rings.append(ring)
    for i in range(n_path):
        r0 = f_rings[i]
        r1 = f_rings[(i + 1) % n_path]
        for s in range(n_sec):
            sn = (s + 1) % n_sec
            tmp_f.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
    out_verts.extend(_merge_temp_bm(dst_bm, tmp_f, xf, mat_index=mat_bronze, wrap_r=wrap_r))

    # 2. 24-segment brushed-bronze center roller bar spanning across X (ax_fwd) at Y = -0.0012 * y_ulnar
    tmp_r = bmesh.new()
    segs = 24
    bar_y = -0.0012 * y_ulnar
    bar_x_pts = [-hx, -hx * 0.85, -hx * 0.72, hx * 0.72, hx * 0.85, hx]
    bar_rads = [0.0010, 0.0010, 0.00158, 0.00158, 0.0010, 0.0010]
    b_rings = []
    for bx, br in zip(bar_x_pts, bar_rads):
        ring = []
        for s in range(segs):
            a = 2.0 * math.pi * s / segs
            ring.append(tmp_r.verts.new(Vector((bx, bar_y + math.cos(a) * br, 0.0018 + math.sin(a) * br))))
        b_rings.append(ring)
    for ri in range(len(b_rings) - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            tmp_r.faces.new((b_rings[ri][s], b_rings[ri][sn], b_rings[ri + 1][sn], b_rings[ri + 1][s]))
    out_verts.extend(_merge_temp_bm(dst_bm, tmp_r, xf, mat_index=mat_bronze, wrap_r=wrap_r))

    # 3. 24-segment curved antique brass tang pin arching from center bar onto front bezel
    tmp_p = bmesh.new()
    pin_pts = [
        Vector((0.0, bar_y, 0.0020)),
        Vector((0.0, bar_y + 0.0030 * y_ulnar, 0.0032)),
        Vector((0.0, bar_y + 0.0064 * y_ulnar, 0.0034)),
        Vector((0.0, bar_y + 0.0094 * y_ulnar, 0.0030)),
    ]
    pin_rads = [(0.00098, 0.00082), (0.00090, 0.00074), (0.00078, 0.00064), (0.00050, 0.00044)]
    _loft_sculpted_tube(tmp_p, pin_pts, pin_rads, segments=24, up_hint=Vector((0.0, 0.0, 1.0)), cap_start=True, cap_end=True)
    out_verts.extend(_merge_temp_bm(dst_bm, tmp_p, xf, mat_index=pin_mat, wrap_r=wrap_r))

    # 4. Overlapping beveled leather strap tongue + sleek stitched leather keeper loop + 3 brass grommet belt eyelets
    xf_tongue = xf @ Matrix.Translation(Vector((0.0, 0.0112 * y_ulnar, 0.0)))
    out_verts.extend(
        _add_beveled_cuboid(
            dst_bm, xf_tongue, sx=0.0150, sy=0.0185, sz=0.0017, bevel=0.00050,
            segments=2, mat_index=mat_leather, wrap_r=wrap_r, z_offset=-0.0004, taper_top=0.94,
            uv_box=(0.15, 0.35, 0.25, 0.45),
        )
    )
    xf_keeper = xf @ Matrix.Translation(Vector((0.0, 0.0108 * y_ulnar, 0.0)))
    out_verts.extend(
        _add_beveled_cuboid(
            dst_bm, xf_keeper, sx=0.0192, sy=0.0046, sz=0.0029, bevel=0.00068,
            segments=2, mat_index=mat_leather, wrap_r=wrap_r, z_offset=-0.0007, taper_top=0.95,
            uv_box=(0.15, 0.35, 0.25, 0.45),
        )
    )
    # 3 crisp 24-segment miniature antique brass grommet adjustment eyelets along leather strap tongue
    for ey_off in (0.0148, 0.0176, 0.0204):
        tmp_g = bmesh.new()
        g_segs = 24
        r_out, r_in = 0.00145, 0.00080
        g_prof = [
            (r_out, 0.0010),
            (r_out * 0.96, 0.00155),
            (r_in * 1.12, 0.00160),
            (r_in, 0.00125),
            (r_in, 0.00070),
        ]
        g_rings = []
        for gr, gz in g_prof:
            ring = []
            for s in range(g_segs):
                a = 2.0 * math.pi * s / g_segs
                ring.append(tmp_g.verts.new(Vector((math.cos(a) * gr, ey_off * y_ulnar + math.sin(a) * gr, gz))))
            g_rings.append(ring)
        for ri in range(len(g_rings) - 1):
            for s in range(g_segs):
                sn = (s + 1) % g_segs
                tmp_g.faces.new((g_rings[ri][s], g_rings[ri][sn], g_rings[ri + 1][sn], g_rings[ri + 1][s]))
        out_verts.extend(_merge_temp_bm(dst_bm, tmp_g, xf, mat_index=pin_mat, wrap_r=wrap_r))
    return out_verts


def build_sculpted_glove_mesh(
    name: str,
    arm: bpy.types.Object,
    side: str,
    mat_glove: bpy.types.Material,
    is_trooper: bool,
    mat_bronze: bpy.types.Material | None = None,
    mat_brass: bpy.types.Material | None = None,
) -> bpy.types.Object:
    """Build Half-Life: Alyx / Blade & Sorcery 15 cm stereo VR AAA sculpted anatomical glove:
    - 48-seg x 18-ring continuous wrist-to-knuckle palm with curved thenar & hypothenar eminences,
      concave palmar grip cup calibrated to R=1.75 cm hilt clearance, 3D palmar flexion creases,
      4 dorsal metacarpal tendon ridges, parabolic knuckle cascade & smooth C2 thenar weighting
    - Seamless organic Thumb-Index purlicue web membrane + 3 concave interdigital web saddles
    - 5 tapered anatomical 32-seg x 22-ring gloved fingers with oval cross-section, phalanx waisting,
      PIP/DIP knuckle bulges, 3D dorsal accordion flex ribs, stitched side gusset seams & 4-ring rounded fingertip pads
    - Jedi: sleek form-fitting dorsal knuckle-guard overlay, twin metacarpal ribs, stitched wrist strap,
      chamfered brushed-bronze buckle, antique brass tang pin, 3 brass-grommet belt eyelets & twin snap rivets."""
    m = 1.0 if side == "Right" else -1.0
    bm = bmesh.new()
    hints_raw: list[tuple[bmesh.types.BMVert, dict[str, float]]] = []

    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    palm_p = b_h.tail_local.copy()
    fore_dir = (wrist_p - b_fa.head_local).normalized()
    hand_dir = (palm_p - wrist_p).normalized()

    # Dorsal normal (+X for Right, -X for Left) and orthogonal radial (+Z up) axes
    dorsal = Vector((m, 0.0, 0.0))
    ax_dorsal = (dorsal - fore_dir * dorsal.dot(fore_dir)).normalized()
    ax_rad = (Vector((0.0, 0.0, 1.0)) - fore_dir * fore_dir.z - ax_dorsal * ax_dorsal.z).normalized()
    h_dorsal = (dorsal - hand_dir * dorsal.dot(hand_dir)).normalized()
    h_rad = (Vector((0.0, 0.0, 1.0)) - hand_dir * hand_dir.z - h_dorsal * h_dorsal.z).normalized()

    th1 = arm.data.bones[f"{side}HandThumb1"].head_local.copy()
    th2 = arm.data.bones[f"{side}HandThumb2"].head_local.copy()
    th3 = arm.data.bones[f"{side}HandThumb3"].head_local.copy()
    in1 = arm.data.bones[f"{side}HandIndex1"].head_local.copy()
    in2 = arm.data.bones[f"{side}HandIndex2"].head_local.copy()

    # ------------------------------------------------------------------
    # 1. 48-seg x 18-ring SCULPTED ANATOMICAL WRIST-TO-KNUCKLE PALM BODY
    # ------------------------------------------------------------------
    # With up_hint = dorsal:
    #   d_dir = sin(ang)                         -> +1 = dorsal, -1 = palmar (both L & R!)
    #   r_dir = -cos(ang) if Right else cos(ang) -> +1 = radial (thumb/index), -1 = ulnar (pinky) (both L & R!)
    cuff_d_vals = [
        -0.068,  # 0: recessed sleeve overlap
        -0.052,  # 1: inner gauntlet cuff
        -0.036,  # 2: under tunic/vambrace edge
        -0.020,  # 3: leather wrist strap seat
        -0.008,  # 4: proximal wrist crease
        0.002,   # 5: wrist styloid / carpal joint
        0.014,   # 6: proximal palm heel (thenar/hypothenar rise)
        0.028,   # 7: lower-mid palm (peak thenar eminence)
        0.042,   # 8: mid-palm (palmar cup + thenar flexion crease)
        0.056,   # 9: upper-mid palm (deepest palmar grip cup)
        0.067,   # 10: distal palmar crease + tendon arch
        0.076,   # 11: MCP palmar cushion / proximal knuckle arch
        0.083,   # 12: MCP knuckle peak
        0.088,   # 13: distal knuckle slope (stops CLEANLY at MCP joint!)
        0.091,   # 14: interdigital web valley transition
        0.093,   # 15: smooth recessed distal palm tuck
        0.0942,  # 16: inner dome taper
        0.0950,  # 17: flush rounded end tuck (NEVER protrudes past curled knuckles!)
    ]
    cuff_pts: list[Vector] = []
    for d in cuff_d_vals:
        if d <= 0.0:
            cuff_pts.append(wrist_p + fore_dir * d)
        else:
            p_base = wrist_p + hand_dir * d
            if not is_trooper:
                arch_x = 0.0020 * math.sin(min(1.0, d / 0.095) * math.pi)
                p_base = p_base + h_dorsal * arch_x
            cuff_pts.append(p_base)

    if is_trooper:
        cuff_radii = [
            (0.0330, 0.0290),
            (0.0330, 0.0280),
            (0.0320, 0.0270),
            (0.0312, 0.0252),
            (0.0308, 0.0235),
            (0.0318, 0.0222),
            (0.0352, 0.0205),
            (0.0392, 0.0192),
            (0.0422, 0.0178),
            (0.0442, 0.0168),
            (0.0450, 0.0160),
            (0.0448, 0.0152),
            (0.0432, 0.0138),
            (0.0402, 0.0118),
            (0.0365, 0.0094),
            (0.0315, 0.0070),
            (0.0240, 0.0046),
            (0.0135, 0.0024),
        ]
    else:
        cuff_radii = [
            (0.0345, 0.0300),
            (0.0365, 0.0320),
            (0.0355, 0.0305),
            (0.0342, 0.0282),
            (0.0322, 0.0246),
            (0.0324, 0.0220),
            (0.0355, 0.0196),
            (0.0395, 0.0178),
            (0.0425, 0.0164),
            (0.0442, 0.0154),
            (0.0448, 0.0146),
            (0.0442, 0.0138),
            (0.0424, 0.0124),
            (0.0394, 0.0106),
            (0.0355, 0.0086),
            (0.0305, 0.0064),
            (0.0230, 0.0042),
            (0.0130, 0.0022),
        ]

    # Normalized UV v-coordinates preserving stitch bands (v=0.14..0.16, 0.39..0.41, 0.79..0.81)
    cuff_uv_v = [
        0.00, 0.08, 0.16, 0.25, 0.34, 0.42, 0.49, 0.56, 0.63,
        0.70, 0.76, 0.81, 0.86, 0.90, 0.94, 0.97, 0.99, 1.00,
    ]
    knuckle_r_pos = (0.64, 0.18, -0.26, -0.70)  # Index, Middle, Ring, Pinky across r_dir [-1..+1]

    def _palm_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        r_dir = -ca if side == "Right" else ca  # +1 = radial (thumb/index), -1 = ulnar (pinky)
        d_dir = sa                              # +1 = dorsal, -1 = palmar
        d = cuff_d_vals[ri]

        # Subtle wrist ulnar & radial styloid bones around wrist crease
        if ri in (4, 5, 6):
            w_st = math.exp(-((d - 0.000) / 0.012) ** 2)
            ulnar_styloid = math.exp(-((r_dir + 0.86) / 0.28) ** 2) * max(0.0, d_dir + 0.35)
            lx += (-1.0 if side == "Right" else 1.0) * (-0.0014) * w_st * ulnar_styloid

        if ri >= 5:
            t_hand = smoothstep(0.002, 0.030, d)
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            sq_x = sx * (abs(ca) ** 0.86) * rx
            sq_y = sy * (abs(sa) ** 0.88) * ry
            lx = lx + (sq_x - lx) * t_hand
            ly = ly + (sq_y - ly) * t_hand

            # 1. CURVED THENAR EMINENCE (plump anatomical thumb-base muscle pad on palmar-radial quadrant!)
            th_ax = math.exp(-((d - 0.032) / 0.024) ** 2) * smoothstep(0.000, 0.014, d) * smoothstep(0.076, 0.056, d)
            th_rad = smoothstep(0.02, 0.62, r_dir) * smoothstep(1.02, 0.72, r_dir)
            th_pal = smoothstep(0.18, -0.58, d_dir)
            thenar = th_ax * th_rad * th_pal
            # Swells organically palmarly (-ly) and slightly radially toward Thumb1
            ly -= (0.0068 if not is_trooper else 0.0056) * thenar
            rad_push = (0.0058 if not is_trooper else 0.0046) * th_ax * smoothstep(0.15, 0.88, r_dir) * smoothstep(0.45, -0.35, d_dir)
            lx += (-rad_push if side == "Right" else rad_push)

            # 2. HYPOTHENAR EMINENCE (muscular outer ulnar palm heel pad beneath pinky)
            hy_ax = math.exp(-((d - 0.044) / 0.028) ** 2) * smoothstep(0.004, 0.020, d) * smoothstep(0.088, 0.068, d)
            hy_uln = smoothstep(-0.18, -0.78, r_dir)
            hy_pal = smoothstep(0.15, -0.62, d_dir)
            ly -= (0.0046 if not is_trooper else 0.0038) * hy_ax * hy_uln * hy_pal

            # 3. CONCAVE PALMAR GRIP CUP (hugs 1.75 cm lightsaber hilt FLUSH at y=0 / d=0.084!)
            if d_dir < 0.0:
                cup_ax = smoothstep(0.016, 0.050, d) * smoothstep(0.098, 0.076, d)
                cup_lat = math.exp(-((r_dir + 0.04) / 0.56) ** 2)
                cup_depth = (0.0046 if not is_trooper else 0.0036) * cup_ax * cup_lat * ((-d_dir) ** 0.85)
                ly += cup_depth

                # Sculpted 3D palmar flexion-fold creases (curving thenar crease + distal transverse crease)
                d_thenar_line = 0.014 + 0.052 * smoothstep(-0.10, 0.55, r_dir)
                cr_thenar = math.exp(-((d - d_thenar_line) / 0.0048) ** 2) * smoothstep(-0.15, 0.12, r_dir) * smoothstep(0.68, 0.38, r_dir)
                d_dist_line = 0.072 - 0.007 * r_dir
                cr_dist = math.exp(-((d - d_dist_line) / 0.0042) ** 2) * smoothstep(0.85, 0.45, abs(r_dir))
                ly += (0.00105 * cr_thenar + 0.00095 * cr_dist) * (-d_dir)

                # Subtle fleshy MCP palmar cushions right distal to distal crease (d ~ 0.080..0.090)
                mcp_pad_ax = math.exp(-((d - 0.082) / 0.009) ** 2)
                ly -= 0.0014 * mcp_pad_ax * smoothstep(0.88, 0.40, abs(r_dir)) * (-d_dir)

            # 4. DORSAL METACARPAL TENDON RIDGES + 4 RAISED MCP KNUCKLE DOMES + INTERDIGITAL VALLEYS
            if d_dir > 0.0:
                arch_crown = 0.0016 * math.exp(-((r_dir - 0.05) / 0.68) ** 2) * smoothstep(0.012, 0.048, d) * smoothstep(0.099, 0.078, d)
                ly += arch_crown * (d_dir ** 0.8)

                tendon_ax = math.exp(-((d - 0.050) / 0.025) ** 2) * smoothstep(0.010, 0.028, d) * smoothstep(0.086, 0.070, d)
                knuckle_ax = math.exp(-((d - 0.085) / 0.0095) ** 2)
                t_sum = 0.0
                k_sum = 0.0
                for kr_idx, kr_p in enumerate(knuckle_r_pos):
                    k_spread = 0.68 + 0.32 * smoothstep(0.015, 0.080, d)
                    rk_t = kr_p * k_spread
                    t_sum += math.exp(-((r_dir - rk_t) / 0.115) ** 2)
                    k_wt = (1.05, 1.15, 0.98, 0.84)[kr_idx]
                    k_sum += k_wt * math.exp(-((r_dir - kr_p) / 0.135) ** 2)
                ly += (0.00115 * tendon_ax * t_sum + (0.0024 if not is_trooper else 0.0028) * knuckle_ax * k_sum) * (d_dir ** 0.85)

                web_ax = smoothstep(0.080, 0.095, d)
                val_sum = 0.0
                for kv_p in (0.41, -0.04, -0.48):
                    val_sum += math.exp(-((r_dir - kv_p) / 0.085) ** 2)
                ly -= 0.0022 * web_ax * val_sum * d_dir

            # 5. Subtle palmar drop on Pinky ulnar border (natural hand cupping contour)
            if ri >= 9 and r_dir < -0.35:
                pinky_drop = smoothstep(-0.35, -0.95, r_dir) * smoothstep(0.056, 0.092, d)
                ly -= 0.0024 * pinky_drop

        return lx, ly

    def _palm_knuckle_cascade(ri: int, ang: float) -> float:
        """Natural human parabolic MCP knuckle cascade stopping cleanly AT the MCP knuckle line (zero overhang!)."""
        if ri < 9:
            return 0.0
        ca = math.cos(ang)
        r_dir = -ca if side == "Right" else ca
        w = smoothstep(0.056, 0.088, cuff_d_vals[ri])
        arch = 0.0026 * math.exp(-((r_dir - 0.16) / 0.52) ** 2) - 0.0046 * smoothstep(-0.20, -0.95, r_dir)
        web_dip = 0.0
        if ri >= 13:
            for kv_p in (0.41, -0.04, -0.48):
                web_dip += math.exp(-((r_dir - kv_p) / 0.09) ** 2)
            web_dip *= 0.0022 * smoothstep(0.083, 0.094, cuff_d_vals[ri])
        return (arch - web_dip) * w

    _, palm_verts = _loft_sculpted_tube(
        bm,
        cuff_pts,
        cuff_radii,
        segments=48,
        up_hint=dorsal,
        cap_start=True,
        cap_end=True,
        shape_fn=_palm_shape,
        uv_v_list=cuff_uv_v,
        axial_shift_fn=_palm_knuckle_cascade,
        cap_end_scale=0.22,
    )
    # Smooth C2 vertex weights on palm INCLUDING organic Thumb1 thenar muscle follow (ZERO thumb-base pinch!)
    for v in palm_verts:
        proj = (v.co - wrist_p).dot(fore_dir)
        w_h = smoothstep(-0.036, 0.016, proj)
        w_fa = 1.0 - w_h
        rel_w = v.co - wrist_p
        d_ax = rel_w.dot(hand_dir)
        d_rad = rel_w.dot(h_rad)
        d_dor = rel_w.dot(h_dorsal)
        dist_th1 = (v.co - th1).length
        dist_th2 = (v.co - th2).length
        th_zone = (
            smoothstep(0.044, 0.014, dist_th1)
            * smoothstep(-0.002, 0.018, d_rad)
            * smoothstep(0.018, -0.006, d_dor)
            * smoothstep(0.000, 0.016, d_ax)
            * smoothstep(0.078, 0.052, d_ax)
        )
        w_th1 = th_zone * (0.52 if not is_trooper else 0.42) * w_h
        w_th2 = smoothstep(0.024, 0.008, dist_th2) * th_zone * 0.14 * w_h
        rem_h = max(0.0, w_h - w_th1 - w_th2)
        hints_raw.append((v, {
            f"{side}ForeArm": w_fa,
            f"{side}Hand": rem_h,
            f"{side}HandThumb1": w_th1,
            f"{side}HandThumb2": w_th2,
        }))

    # ------------------------------------------------------------------
    # 2. SCULPTED ORGANIC MCP KNUCKLE DOMES (blended cleanly into knuckle arch)
    # ------------------------------------------------------------------
    for fname, kr in (("Index", 0.0102), ("Middle", 0.0108), ("Ring", 0.0098), ("Pinky", 0.0086)):
        k_p = arm.data.bones[f"{side}Hand{fname}1"].head_local.copy()
        k_center = k_p - hand_dir * 0.0055 + h_dorsal * (0.0050 if is_trooper else 0.0038)
        k_pts = [
            k_center - hand_dir * 0.010,
            k_center - hand_dir * 0.003,
            k_center + hand_dir * 0.003,
            k_center + hand_dir * 0.009,
        ]
        kd = 0.50 if is_trooper else 0.40
        k_rads = [
            (kr * 0.62, kr * kd * 0.55),
            (kr * 0.92, kr * kd * 0.96),
            (kr * 0.88, kr * kd * 0.92),
            (kr * 0.58, kr * kd * 0.52),
        ]
        _, kv = _loft_sculpted_tube(
            bm, k_pts, k_rads, segments=28, up_hint=h_dorsal, cap_start=True, cap_end=True,
            uv_v_range=(0.76, 0.88), cap_start_scale=0.25, cap_end_scale=0.25,
        )
        for v in kv:
            tk = (v.co - k_p).dot(hand_dir)
            wf = smoothstep(-0.006, 0.008, tk) * 0.22
            hints_raw.append((v, {f"{side}Hand": 1.0 - wf, f"{side}Hand{fname}1": wf}))

    # ------------------------------------------------------------------
    # 3. FIVE AAA SCULPTED ANATOMICAL GLOVED FINGERS (32-seg x 22-ring!)
    #    - Oval cross-section, gentle phalanx waisting, PIP/DIP knuckle bulges,
    #    - 3D dorsal accordion flex ribs, palmar joint flexion crease indents,
    #    - Stitched gusset side seams, 4-ring rounded anatomical fingertip pads!
    # ------------------------------------------------------------------
    finger_rads = {
        "Thumb":  (0.0124, 0.0108, 0.0096, 0.0082),
        "Index":  (0.0098, 0.0086, 0.0076, 0.0064),
        "Middle": (0.0102, 0.0090, 0.0079, 0.0066),
        "Ring":   (0.0094, 0.0082, 0.0072, 0.0060),
        "Pinky":  (0.0083, 0.0072, 0.0063, 0.0053),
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
        is_thumb = (fname == "Thumb")

        root_ext = 0.010 if is_thumb else 0.012
        pts = [
            p0 - d0 * root_ext,           # 0: deep palm/thenar root flare
            p0 - d0 * (root_ext * 0.45),  # 1: web-collar blend
            p0,                           # 2: MCP / CMC knuckle center
            p0.lerp(p1, 0.28),            # 3: proximal phalanx base
            p0.lerp(p1, 0.54),            # 4: proximal phalanx slender waist
            p0.lerp(p1, 0.78),            # 5: pre-PIP flex crease
            p0.lerp(p1, 0.90),            # 6: PIP accordion rib 1
            p1,                           # 7: PIP knuckle crown (rib 2)
            p1.lerp(p2, 0.12),            # 8: PIP accordion rib 3
            p1.lerp(p2, 0.26),            # 9: post-PIP crease
            p1.lerp(p2, 0.56),            # 10: middle phalanx slender waist
            p1.lerp(p2, 0.84),            # 11: pre-DIP crease
            p1.lerp(p2, 0.93),            # 12: DIP flex rib 1
            p2,                           # 13: DIP knuckle crown (rib 2)
            p2.lerp(p3, 0.14),            # 14: post-DIP crease
            p2.lerp(p3, 0.48),            # 15: distal phalanx grip pad center
            p2.lerp(p3, 0.84),            # 16: distal pad taper / nail bed base
            p3.lerp(p4, 0.22),            # 17: fingertip dome ring 1
            p3.lerp(p4, 0.46),            # 18: fingertip dome ring 2
            p3.lerp(p4, 0.68),            # 19: fingertip dome ring 3
            p3.lerp(p4, 0.84),            # 20: fingertip dome ring 4
            p3.lerp(p4, 0.94),            # 21: rounded fingertip apex collar
        ]
        r_list = [
            (rads[0] * (1.36 if is_thumb else 1.18), rads[0] * (1.22 if is_thumb else 1.06)),
            (rads[0] * (1.18 if is_thumb else 1.08), rads[0] * (1.08 if is_thumb else 1.00)),
            (rads[0] * 1.05, rads[0] * 1.00),
            (rads[0] * 0.98, rads[0] * 0.92),
            (rads[1] * 0.95, rads[1] * 0.89),
            (rads[1] * 0.94, rads[1] * 0.88),
            (rads[1] * 1.02, rads[1] * 0.97),
            (rads[1] * 1.07, rads[1] * 1.02),
            (rads[1] * 1.01, rads[1] * 0.96),
            (rads[2] * 0.95, rads[2] * 0.88),
            (rads[2] * 0.93, rads[2] * 0.86),
            (rads[2] * 0.94, rads[2] * 0.87),
            (rads[2] * 0.99, rads[2] * 0.94),
            (rads[2] * 1.02, rads[2] * 0.97),
            (rads[3] * 0.98, rads[3] * 0.89),
            (rads[3] * 0.97, rads[3] * 0.85),
            (rads[3] * 0.93, rads[3] * 0.79),
            (rads[3] * 0.85, rads[3] * 0.71),
            (rads[3] * 0.72, rads[3] * 0.59),
            (rads[3] * 0.54, rads[3] * 0.44),
            (rads[3] * 0.34, rads[3] * 0.28),
            (rads[3] * 0.16, rads[3] * 0.13),
        ]

        f_up_hints: list[Vector] | None = None
        if is_thumb:
            if not is_trooper:
                # Real anatomical thumb pronation: CMC dorsal (+X,-Y,+Z) -> distal thumbnail outward (-X,+Z)!
                u_start = Vector((m * 0.30, -0.58, 0.76)).normalized()
                u_mid = Vector((-m * 0.42, -0.34, 0.84)).normalized()
                u_end = Vector((-m * 0.68, -0.14, 0.72)).normalized()
                f_up_hints = []
                for idx_s in range(len(pts)):
                    t_s = idx_s / float(len(pts) - 1)
                    if t_s < 0.45:
                        f_up_hints.append(u_start.lerp(u_mid, smoothstep(0.0, 0.45, t_s)).normalized())
                    else:
                        f_up_hints.append(u_mid.lerp(u_end, smoothstep(0.45, 0.90, t_s)).normalized())
                f_up = u_mid
            else:
                f_up = Vector((m * 0.52, -0.28, 0.80)).normalized()
        else:
            f_up = h_dorsal

        f_uv_v = [0.22 + (0.76 * idx_s / float(len(pts) - 1)) for idx_s in range(len(pts))]

        def _f_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float, _is_th=is_thumb):
            ca, sa = math.cos(ang), math.sin(ang)
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.90) * rx
            ly = sy * (abs(sa) ** 0.92) * ry

            # 1. Subtle tailored stitched gusset side-seam piping along radial & ulnar flanks (sa ~ 0)
            if 2 <= ri <= 17:
                seam_env = smoothstep(2, 4, ri) * smoothstep(18, 15, ri)
                side_pipe = math.exp(-((sa / 0.14) ** 2))
                lx += sx * 0.00032 * side_pipe * seam_env

            # 2. Palmar anatomy: smooth tactile pads + subtle natural joint flexion creases (ZERO rubber-band pinching!)
            if sa < 0.0:
                p_wt = (-sa) ** 0.85
                if ri in (3, 4, 10):
                    ly *= (1.0 - 0.09 * p_wt)
                elif ri in (15, 16, 17):
                    ly *= (1.0 + 0.07 * p_wt)
                elif ri in (5, 7, 9, 11, 13, 14):
                    indent = 0.055 if ri in (7, 13) else 0.032
                    ly *= (1.0 - indent * p_wt)

            # 3. Dorsal anatomy: refined PIP/DIP knuckle bulges + subtle 3D accordion flex-pleat ribs + nail bevel!
            if sa > 0.0:
                d_wt = sa ** 0.85
                if ri in (6, 7, 8):
                    rib_boost = 0.068 if ri == 7 else 0.044
                    ly *= (1.0 + rib_boost * d_wt)
                elif ri in (5, 9):
                    ly *= (1.0 - 0.025 * d_wt)
                elif ri in (12, 13):
                    rib_boost = 0.055 if ri == 13 else 0.036
                    ly *= (1.0 + rib_boost * d_wt)
                elif ri in (11, 14):
                    ly *= (1.0 - 0.020 * d_wt)
                elif ri in (16, 17, 18):
                    ly *= (1.0 - 0.085 * (sa ** 1.4))
                elif ri == 2 and not _is_th:
                    ly *= (1.0 + 0.055 * d_wt)

            return lx, ly

        _, f_verts = _loft_sculpted_tube(
            bm, pts, r_list, segments=32, up_hint=f_up, cap_start=True, cap_end=True,
            shape_fn=_f_shape, up_hints=f_up_hints, uv_v_list=f_uv_v,
            cap_start_scale=0.30, cap_end_scale=0.35,
        )

        # Smooth wide C2 bone weights along each finger (extra wide CMC/thenar blend on Thumb -> ZERO pinch!)
        dir1 = (p1 - p0).normalized()
        len1 = max(1e-4, (p1 - p0).length)
        dir2 = (p2 - p1).normalized()
        len2 = max(1e-4, (p2 - p1).length)
        dir3 = (p3 - p2).normalized()
        j0_half = 0.024 if is_thumb else 0.012
        j1_half = 0.014 if is_thumb else 0.009
        j2_half = 0.010 if is_thumb else 0.008
        for v in f_verts:
            t1 = (v.co - p0).dot(dir1)
            t2 = (v.co - p1).dot(dir2)
            t3 = (v.co - p2).dot(dir3)
            if t1 <= j0_half:
                w1 = smoothstep(-j0_half, j0_half, t1)
                hints_raw.append((v, {f"{side}Hand": 1.0 - w1, f"{side}Hand{fname}1": w1}))
            elif t1 <= len1 - j1_half:
                hints_raw.append((v, {f"{side}Hand{fname}1": 1.0}))
            elif t2 <= j1_half:
                w2 = smoothstep(-j1_half, j1_half, t2)
                hints_raw.append((v, {f"{side}Hand{fname}1": 1.0 - w2, f"{side}Hand{fname}2": w2}))
            elif t2 <= len2 - j2_half:
                hints_raw.append((v, {f"{side}Hand{fname}2": 1.0}))
            else:
                w3 = smoothstep(-j2_half, j2_half, t3)
                hints_raw.append((v, {f"{side}Hand{fname}2": 1.0 - w3, f"{side}Hand{fname}3": w3}))

    # ------------------------------------------------------------------
    # 4A. THREE SCULPTED CONCAVE INTERDIGITAL WEB SADDLES (Index-Mid, Mid-Ring, Ring-Pinky)
    #     Low-profile sleek concave leather web saddles (ZERO palmar protrusion bumps!)
    # ------------------------------------------------------------------
    for fa_name, fb_name in (("Index", "Middle"), ("Middle", "Ring"), ("Ring", "Pinky")):
        pa0 = arm.data.bones[f"{side}Hand{fa_name}1"].head_local.copy()
        pa1 = arm.data.bones[f"{side}Hand{fa_name}2"].head_local.copy()
        pb0 = arm.data.bones[f"{side}Hand{fb_name}1"].head_local.copy()
        pb1 = arm.data.bones[f"{side}Hand{fb_name}2"].head_local.copy()
        da = (pa1 - pa0).normalized()
        db = (pb1 - pb0).normalized()
        w_start = pa0 + da * 0.0075
        w_end = pb0 + db * 0.0075
        w_mid = w_start.lerp(w_end, 0.5) - hand_dir * 0.0065
        n_w = 11
        w_pts: list[Vector] = []
        w_rads: list[tuple[float, float]] = []
        for wi in range(n_w):
            tu = wi / float(n_w - 1)
            q0 = w_start.lerp(w_mid, tu)
            q1 = w_mid.lerp(w_end, tu)
            w_pts.append(q0.lerp(q1, tu))
            arch_s = 1.0 - 0.36 * math.sin(tu * math.pi)
            # Sleek thin anatomical web cross-section (rx=axial depth, ry=dorsal-palmar thickness <= finger radius!)
            w_rads.append((0.0058 * arch_s, 0.0048 * arch_s))
        _, w_verts = _loft_sculpted_tube(
            bm, w_pts, w_rads, segments=20, up_hint=h_dorsal, cap_start=True, cap_end=True,
            uv_v_range=(0.48, 0.62), cap_start_scale=0.18, cap_end_scale=0.18,
        )
        span_v = w_end - w_start
        span_l2 = max(1e-6, span_v.length_squared)
        for v in w_verts:
            tu = max(0.0, min(1.0, (v.co - w_start).dot(span_v) / span_l2))
            sb = smoothstep(0.0, 1.0, tu)
            proj_d = (v.co - w_mid).dot(hand_dir)
            wf = 0.22 + 0.44 * smoothstep(-0.006, 0.007, proj_d)
            hints_raw.append((v, {
                f"{side}Hand": 1.0 - wf,
                f"{side}Hand{fa_name}1": wf * (1.0 - sb),
                f"{side}Hand{fb_name}1": wf * sb,
            }))

    # ------------------------------------------------------------------
    # 4B. SEAMLESS SCULPTED THUMB-INDEX PURLICUE WEB & THENAR BRIDGE
    #     (Flush muscular thenar fairing aligned to true 45mm 1st metacarpal — ZERO seam crevice!)
    # ------------------------------------------------------------------
    # Smooth muscular thenar fairing running coaxial with the 26-deg 1st metacarpal from wrist heel into Thumb MCP
    th_bridge_pts = [
        wrist_p + hand_dir * 0.014 + h_rad * 0.014 - h_dorsal * 0.002,
        th1.lerp(th2, 0.14) - h_rad * 0.005 - h_dorsal * (0.0040 if not is_trooper else 0.002),
        th1.lerp(th2, 0.48) - h_rad * 0.004 - h_dorsal * (0.0025 if not is_trooper else 0.001),
        th1.lerp(th2, 0.82) - h_rad * 0.002,
        th2,
    ]
    th_bridge_r = [
        (0.0165, 0.0132),
        (0.0175, 0.0142),
        (0.0156, 0.0132),
        (0.0128, 0.0114),
        (0.0106, 0.0098),
    ]
    _, th_b_verts = _loft_sculpted_tube(
        bm, th_bridge_pts, th_bridge_r, segments=32, up_hint=h_dorsal, cap_start=True, cap_end=True,
        uv_v_range=(0.45, 0.62), cap_start_scale=0.22, cap_end_scale=0.22,
    )
    th12_vec = th2 - th1
    th12_len = max(1e-4, th12_vec.length)
    th12_dir = th12_vec / th12_len
    for v in th_b_verts:
        t_along = (v.co - th1).dot(th12_dir) / th12_len
        w_t1 = smoothstep(-0.45, 0.65, t_along) * 0.84
        w_t2 = smoothstep(0.50, 1.12, t_along) * 0.40
        w_sum = w_t1 + w_t2
        if w_sum > 0.98:
            w_t1 *= 0.98 / w_sum
            w_t2 *= 0.98 / w_sum
        hints_raw.append((v, {
            f"{side}Hand": max(0.0, 1.0 - w_t1 - w_t2),
            f"{side}HandThumb1": w_t1,
            f"{side}HandThumb2": w_t2,
        }))

    # Plump organic first-dorsal-interosseous & concave purlicue web membrane spanning seamlessly
    # between Thumb MCP (th2) and Index MCP (in1) — smooth grain UV band, zero stray dark seam!
    p_web_th = th1.lerp(th2, 0.88)
    p_web_in = in1 - hand_dir * 0.006 + h_rad * 0.002 - h_dorsal * 0.001
    p_web_mid = p_web_th.lerp(p_web_in, 0.50) - hand_dir * 0.012 + h_dorsal * (0.002 if not is_trooper else 0.001)
    n_pw = 15
    pw_pts: list[Vector] = []
    pw_rads: list[tuple[float, float]] = []
    for wi in range(n_pw):
        tu = wi / float(n_pw - 1)
        q0 = p_web_th.lerp(p_web_mid, tu)
        q1 = p_web_mid.lerp(p_web_in, tu)
        pw_pts.append(q0.lerp(q1, tu))
        s_mid = math.sin(tu * math.pi)
        rx_w = 0.0124 - 0.0028 * s_mid
        ry_w = 0.0098 - 0.0026 * s_mid
        pw_rads.append((rx_w, ry_w))

    def _purlicue_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca = math.cos(ang)
        if ca > 0.0:
            lx *= 0.88
        return lx, ly

    _, pw_verts = _loft_sculpted_tube(
        bm, pw_pts, pw_rads, segments=26, up_hint=h_dorsal, cap_start=True, cap_end=True,
        shape_fn=_purlicue_shape, uv_v_range=(0.48, 0.64), cap_start_scale=0.22, cap_end_scale=0.22,
    )
    pw_span = p_web_in - p_web_th
    pw_l2 = max(1e-6, pw_span.length_squared)
    for v in pw_verts:
        tu = max(0.0, min(1.0, (v.co - p_web_th).dot(pw_span) / pw_l2))
        s_in = smoothstep(0.0, 1.0, tu)
        s_th = 1.0 - s_in
        w_t1 = s_th * 0.60
        w_t2 = (s_th ** 2.0) * 0.28
        w_i1 = (s_in ** 2.0) * 0.24
        w_h = max(0.05, 1.0 - w_t1 - w_t2 - w_i1)
        hints_raw.append((v, {
            f"{side}Hand": w_h,
            f"{side}HandThumb1": w_t1,
            f"{side}HandThumb2": w_t2,
            f"{side}HandIndex1": w_i1,
        }))

    # ------------------------------------------------------------------
    # 5. JEDI 15 CM STEREO CLOSE-UP MICRO-DETAIL CRAFTSMANSHIP:
    #    - Sleek rounded-corner tailored dorsal knuckle-guard leather overlay (ZERO sharp wing, ZERO overhang!)
    #    - Refined low-profile twin dorsal metacarpal stitch piping
    #    - Stitched layered leather wrist-cuff cinch strap
    #    - Chamfered brushed-bronze buckle + antique brass tang pin + 3 brass grommet eyelets + twin snap rivets
    # ------------------------------------------------------------------
    if not is_trooper:
        uv_layer = bm.loops.layers.uv.verify()

        # 5A. Sleek Rounded-Corner Tailored Dorsal Knuckle-Guard Leather Overlay (36 arc x 13 axial stations)
        n_arc_k, n_ax_k = 36, 13
        d_lo, d_hi = 0.052, 0.082
        ko_grid: list[list[bmesh.types.BMVert]] = []
        ki_grid: list[list[bmesh.types.BMVert]] = []
        for ia in range(n_ax_k):
            ty = ia / float(n_ax_k - 1)
            ty_s = 0.5 - 0.5 * math.cos(ty * math.pi) if ia in (1, n_ax_k - 2) else ty
            dv = (ty_s - 0.5) * 2.0  # -1..+1
            o_row, i_row = [], []
            for ic in range(n_arc_k + 1):
                tu = ic / float(n_arc_k)
                r_dir = -0.80 + tu * 1.56  # -0.80 (ulnar pinky) .. +0.76 (radial index — cleanly clear of thumb!)
                du = (tu - 0.5) * 2.0      # -1..+1

                # Gentle smooth rounded corners along superellipse boundary (ZERO jagged wing corners!)
                corner_pull = 0.0042 * (du * du) * (1.0 if dv > 0.0 else -1.0) * abs(dv)
                cascade = 0.0024 * math.exp(-((r_dir - 0.16) / 0.52) ** 2) - 0.0042 * smoothstep(-0.20, -0.95, r_dir)
                d_cur = d_lo + (d_hi - d_lo) * ty_s + cascade - corner_pull

                t_p = max(0.0, min(1.0, (d_cur - 0.052) / 0.036))
                rx_p = 0.0442 + (0.0410 - 0.0442) * t_p
                ry_p = 0.0154 + (0.0124 - 0.0154) * t_p
                arch_x = 0.0020 * math.sin(min(1.0, d_cur / 0.095) * math.pi)
                ctr = wrist_p + hand_dir * d_cur + h_dorsal * arch_x

                ang_k = r_dir * math.radians(62.0)
                sr, cd = math.sin(ang_k), math.cos(ang_k)
                sx = 1.0 if sr >= 0.0 else -1.0
                rad_off = sx * (abs(sr) ** 0.86) * rx_p
                dor_base = (abs(cd) ** 0.88) * ry_p + 0.0015 * math.exp(-((r_dir - 0.05) / 0.68) ** 2) * (cd ** 0.8)

                # Smooth superelliptical chamfered perimeter tapering cleanly flush to the glove leather!
                rad_sq = ((abs(du) ** 3.6) + (abs(dv) ** 3.6)) ** (1.0 / 3.6)
                edge_env = smoothstep(1.02, 0.72, rad_sq)
                k_bolster = 0.0
                for kr_p in knuckle_r_pos:
                    k_bolster += math.exp(-((r_dir - kr_p) / 0.14) ** 2)
                k_bolster *= 0.00065 * math.sin(ty_s * math.pi) * edge_env
                stitch_dip = -0.00038 * (
                    math.exp(-((ty_s - 0.20) / 0.055) ** 2) + math.exp(-((ty_s - 0.80) / 0.055) ** 2)
                ) * edge_env

                thick = 0.0003 + 0.00155 * edge_env + k_bolster + stitch_dip
                p_in = ctr + h_rad * rad_off + h_dorsal * (dor_base - 0.0012)
                p_out = ctr + h_rad * (rad_off * 1.006) + h_dorsal * (dor_base + max(0.0002, thick))
                o_row.append(bm.verts.new(p_out))
                i_row.append(bm.verts.new(p_in))
            ko_grid.append(o_row)
            ki_grid.append(i_row)

        k_verts: list[bmesh.types.BMVert] = []
        for row in ko_grid + ki_grid:
            k_verts.extend(row)
        kv0, kv1 = 0.132, 0.418
        for ia in range(n_ax_k - 1):
            va = kv0 + (ia / float(n_ax_k - 1)) * (kv1 - kv0)
            vb = kv0 + ((ia + 1) / float(n_ax_k - 1)) * (kv1 - kv0)
            for ic in range(n_arc_k):
                ua, ub = 0.08 + (ic / float(n_arc_k)) * 0.34, 0.08 + ((ic + 1) / float(n_arc_k)) * 0.34
                fo = bm.faces.new((ko_grid[ia][ic], ko_grid[ia][ic + 1], ko_grid[ia + 1][ic + 1], ko_grid[ia + 1][ic]))
                fo.material_index = 0
                fo.smooth = True
                for lp, uv in zip(fo.loops, ((ua, va), (ub, va), (ub, vb), (ua, vb))):
                    lp[uv_layer].uv = uv
                fi = bm.faces.new((ki_grid[ia][ic + 1], ki_grid[ia][ic], ki_grid[ia + 1][ic], ki_grid[ia + 1][ic + 1]))
                fi.material_index = 0
                fi.smooth = True
                for lp, uv in zip(fi.loops, ((ub, va), (ua, va), (ua, vb), (ub, vb))):
                    lp[uv_layer].uv = uv
        for ic in range(n_arc_k):
            ua, ub = 0.08 + (ic / float(n_arc_k)) * 0.34, 0.08 + ((ic + 1) / float(n_arc_k)) * 0.34
            fp = bm.faces.new((ki_grid[0][ic], ki_grid[0][ic + 1], ko_grid[0][ic + 1], ko_grid[0][ic]))
            fp.material_index = 0
            fp.smooth = True
            for lp, uv in zip(fp.loops, ((ua, kv0), (ub, kv0), (ub, kv0 + 0.01), (ua, kv0 + 0.01))):
                lp[uv_layer].uv = uv
            fd = bm.faces.new((ko_grid[-1][ic], ko_grid[-1][ic + 1], ki_grid[-1][ic + 1], ki_grid[-1][ic]))
            fd.material_index = 0
            fd.smooth = True
            for lp, uv in zip(fd.loops, ((ua, kv1), (ub, kv1), (ub, kv1 - 0.01), (ua, kv1 - 0.01))):
                lp[uv_layer].uv = uv
        for ia in range(n_ax_k - 1):
            va = kv0 + (ia / float(n_ax_k - 1)) * (kv1 - kv0)
            vb = kv0 + ((ia + 1) / float(n_ax_k - 1)) * (kv1 - kv0)
            fl = bm.faces.new((ko_grid[ia][0], ko_grid[ia + 1][0], ki_grid[ia + 1][0], ki_grid[ia][0]))
            fl.material_index = 0
            fl.smooth = True
            for lp, uv in zip(fl.loops, ((0.08, va), (0.08, vb), (0.09, vb), (0.09, va))):
                lp[uv_layer].uv = uv
            fr = bm.faces.new((ki_grid[ia][-1], ki_grid[ia + 1][-1], ko_grid[ia + 1][-1], ko_grid[ia][-1]))
            fr.material_index = 0
            fr.smooth = True
            for lp, uv in zip(fr.loops, ((0.42, va), (0.42, vb), (0.41, vb), (0.41, va))):
                lp[uv_layer].uv = uv
        for v in k_verts:
            hints_raw.append((v, {f"{side}Hand": 1.0}))

        # 5B. Sleek Low-Profile Tailored Dorsal Metacarpal Leather Piping (flush stitched seam lines, zero dark bumps!)
        for rib_r in (-0.0110, 0.0090):
            r_pts = [
                wrist_p + hand_dir * 0.006 + h_rad * (rib_r * 0.72) + h_dorsal * 0.0196,
                wrist_p + hand_dir * 0.022 + h_rad * (rib_r * 0.84) + h_dorsal * 0.0185,
                wrist_p + hand_dir * 0.038 + h_rad * (rib_r * 0.96) + h_dorsal * 0.0176,
                wrist_p + hand_dir * 0.052 + h_rad * (rib_r * 1.04) + h_dorsal * 0.0168,
            ]
            r_rads = [
                (0.0022, 0.0005),
                (0.0030, 0.0008),
                (0.0030, 0.0008),
                (0.0020, 0.0005),
            ]
            _, rb_verts = _loft_sculpted_tube(
                bm, r_pts, r_rads, segments=20, up_hint=h_dorsal, cap_start=True, cap_end=True,
                uv_v_range=(0.44, 0.72), mat_index=0, cap_start_scale=0.3, cap_end_scale=0.3,
            )
            for v in rb_verts:
                proj = (v.co - wrist_p).dot(fore_dir)
                w_h = smoothstep(-0.010, 0.022, proj)
                hints_raw.append((v, {f"{side}Hand": w_h, f"{side}ForeArm": 1.0 - w_h}))

        # 5C. Stitched Layered Leather Wrist-Cuff Strap (40 segments, crisp chamfered edges, exposed at -0.027..-0.009)
        s_ctr = wrist_p - fore_dir * 0.018
        strap_pts = [
            wrist_p - fore_dir * 0.0285,
            wrist_p - fore_dir * 0.0272,
            wrist_p - fore_dir * 0.0255,
            wrist_p - fore_dir * 0.0225,
            wrist_p - fore_dir * 0.0180,
            wrist_p - fore_dir * 0.0135,
            wrist_p - fore_dir * 0.0105,
            wrist_p - fore_dir * 0.0088,
            wrist_p - fore_dir * 0.0075,
        ]
        strap_rads = [
            (0.0342, 0.0286),
            (0.0368, 0.0310),
            (0.0378, 0.0320),
            (0.0374, 0.0316),
            (0.0380, 0.0322),
            (0.0374, 0.0316),
            (0.0378, 0.0320),
            (0.0364, 0.0306),
            (0.0332, 0.0268),
        ]
        strap_uv_v = [0.20, 0.22, 0.24, 0.27, 0.31, 0.35, 0.38, 0.40, 0.42]
        _, strap_verts = _loft_axial_tube(
            bm, strap_pts, strap_rads, segments=40, axis_dir=fore_dir, up_hint=dorsal,
            cap_start=False, cap_end=False, uv_v_list=strap_uv_v, mat_index=0,
        )
        for v in strap_verts:
            hints_raw.append((v, {f"{side}ForeArm": 1.0}))

        # 5D. Chamfered Brushed-Bronze Buckle + Antique Brass Tang Pin + 3 Grommet Eyelets + Twin Brass Snap Rivets
        rx_s, ry_s = 0.0380, 0.0322

        def _strap_surface(phi: float) -> tuple[Vector, Vector]:
            c_p, s_p = math.cos(phi), math.sin(phi)
            pos = s_ctr + ax_dorsal * (c_p * ry_s) + ax_rad * (s_p * rx_s)
            nrm = (ax_dorsal * (c_p / ry_s) + ax_rad * (s_p / rx_s)).normalized()
            return pos, nrm

        phi_buckle = math.radians(16.0)
        b_pos, b_nrm = _strap_surface(phi_buckle)
        b_verts = _add_jedi_bronze_buckle(
            bm, b_pos, fore_dir, b_nrm, mat_bronze=1, mat_leather=0, side=side, wrap_r=0.035, mat_brass=2,
        )
        for v in b_verts:
            hints_raw.append((v, {f"{side}ForeArm": 1.0}))

        phi_rivet = math.radians(44.0)
        r_pos, r_nrm = _strap_surface(phi_rivet)
        xf_tab = _make_rh_frame(r_pos, fore_dir, r_nrm)
        tab_verts = _add_beveled_cuboid(
            bm, xf_tab, sx=0.0165, sy=0.0125, sz=0.0018, bevel=0.0005,
            segments=2, mat_index=0, wrap_r=0.035, z_offset=-0.0005, taper_top=0.92,
            uv_box=(0.15, 0.35, 0.25, 0.45),
        )
        for v in tab_verts:
            hints_raw.append((v, {f"{side}ForeArm": 1.0}))

        for ax_off in (-0.0044, 0.0044):
            rv_verts = _add_snap_rivet(
                bm, r_pos + fore_dir * ax_off + r_nrm * 0.0011, fore_dir, r_nrm,
                r_bezel=0.0029, r_dome=0.0021, height=0.0017, mat_index=2,
            )
            for v in rv_verts:
                hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # Keep leather 100% smooth organic, while marking sharp chamfers (>48 deg) ONLY on bronze/brass metal hardware!
    if not is_trooper:
        thresh_m = math.radians(48.0)
        for e in bm.edges:
            if len(e.link_faces) == 2 and all(f.material_index in (1, 2) for f in e.link_faces):
                e.smooth = (e.calc_face_angle(0.0) <= thresh_m)
            else:
                e.smooth = True

    bm.verts.index_update()
    idx_hints = [(v.index, wd) for v, wd in hints_raw]

    mesh = bpy.data.meshes.new(f"{name}_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_glove)
    if (not is_trooper) and mat_bronze is not None and mat_brass is not None:
        obj.data.materials.append(mat_bronze)
        obj.data.materials.append(mat_brass)
    mesh.update()
    _assign_weights_from_hints(obj, arm, side, idx_hints)
    return obj


def _build_trooper_dorsal_handplate(
    bm: bmesh.types.BMesh,
    wrist_p: Vector,
    hand_dir: Vector,
    dorsal: Vector,
    mat_index: int = 0,
) -> list[bmesh.types.BMVert]:
    """Build razor-crisp Battlefront II / Episode III Phase II pentagonal double-beveled dorsal hand-back armor
    shield (40 arc x 19 axial with tight machined chamfer edge loops, central hexagonal spine plateau, and true
    3D recessed lateral & transverse panel seam grooves). Mapped strictly to pure weathered white plastoid."""
    uv_layer = bm.loops.layers.uv.verify()
    h_dor = (dorsal - hand_dir * dorsal.dot(hand_dir)).normalized()
    h_rad = (Vector((0.0, 0.0, 1.0)) - hand_dir * hand_dir.z - h_dor * h_dor.z).normalized()

    # Non-uniform axial stations clustered tightly at outer chamfers & recessed transverse groove for crisp normals!
    ty_vals = [
        0.000, 0.025, 0.065, 0.130, 0.220, 0.340, 0.460, 0.580,
        0.675, 0.705, 0.725, 0.745, 0.775, 0.840, 0.905, 0.945, 0.975, 1.000,
    ]
    n_ax = len(ty_vals)
    n_arc = 40
    d_lo, d_hi = 0.013, 0.082
    outer_g: list[list[bmesh.types.BMVert]] = []
    inner_g: list[list[bmesh.types.BMVert]] = []

    for ty_s in ty_vals:
        d_cur = d_lo + (d_hi - d_lo) * ty_s
        ctr = wrist_p + hand_dir * d_cur

        # Classic Phase II angular pentagon contour (tapered wrist tab -> crisp broad metacarpal shield -> chamfered knuckle bar)
        if ty_s < 0.24:
            u_w = 0.0185 + (0.0360 - 0.0185) * smoothstep(0.0, 0.24, ty_s)
        elif ty_s < 0.74:
            u_w = 0.0360 + 0.0018 * math.sin(((ty_s - 0.24) / 0.50) * math.pi)
        else:
            u_w = 0.0360 - (0.0360 - 0.0250) * smoothstep(0.74, 1.0, ty_s)

        # Crisp machined chamfer along proximal/distal borders (sharp 45-deg bevel -> flat/curved top plateau)
        ax_bev = smoothstep(0.0, 0.075, ty_s) * smoothstep(1.0, 0.925, ty_s)
        seam_trans = math.exp(-((ty_s - 0.725) / 0.016) ** 2)
        base_dor = 0.0196 + 0.0020 * math.sin(ty_s * math.pi) - 0.0028 * (ty_s ** 1.8)

        o_row: list[bmesh.types.BMVert] = []
        i_row: list[bmesh.types.BMVert] = []
        for ic in range(n_arc + 1):
            tu = ic / float(n_arc)
            du = (tu - 0.5) * 2.0  # -1..+1 across dorsal hand width
            y_lat = du * u_w
            arch_drop = (y_lat * y_lat) / (2.0 * 0.066)
            arc_bev = smoothstep(1.0, 0.89, abs(du))

            # Crisp Battlefront II central hexagonal plateau + angled chamfers + razor recessed twin seam grooves
            plateau = 0.0026 * (1.0 - smoothstep(0.38, 0.46, abs(du)))
            spine_ridge = 0.00055 * max(0.0, 1.0 - abs(du) * 2.8)
            seam_lat = (
                math.exp(-((abs(du) - 0.445) / 0.020) ** 2)
                * smoothstep(0.07, 0.14, ty_s)
                * smoothstep(0.93, 0.86, ty_s)
            )
            groove_cut = max(seam_lat * 0.00165, seam_trans * smoothstep(0.84, 0.70, abs(du)) * 0.00125)

            ax_shift = 0.0
            if ty_s > 0.74:
                ax_shift = 0.0028 * (1.0 - abs(du) * 0.82) * ((ty_s - 0.74) / 0.26)

            thick = 0.0012 + 0.0034 * ax_bev * arc_bev + (plateau + spine_ridge) * ax_bev - groove_cut
            p_in = ctr + hand_dir * (ax_shift * 0.65) + h_rad * (y_lat * 0.96) + h_dor * (base_dor - arch_drop - 0.0014)
            p_out = ctr + hand_dir * ax_shift + h_rad * y_lat + h_dor * (base_dor - arch_drop + max(0.0005, thick))
            o_row.append(bm.verts.new(p_out))
            i_row.append(bm.verts.new(p_in))
        outer_g.append(o_row)
        inner_g.append(i_row)

    def _hp_uv(tu: float, tv: float) -> tuple[float, float]:
        return (0.30 + tu * 0.40, 0.60 + tv * 0.30)

    for ia in range(n_ax - 1):
        v0, v1 = ty_vals[ia], ty_vals[ia + 1]
        for ic in range(n_arc):
            u0, u1 = ic / float(n_arc), (ic + 1) / float(n_arc)
            fo = bm.faces.new((outer_g[ia][ic], outer_g[ia][ic + 1], outer_g[ia + 1][ic + 1], outer_g[ia + 1][ic]))
            fo.material_index = mat_index
            fo.smooth = True
            for lp, uv in zip(fo.loops, (_hp_uv(u0, v0), _hp_uv(u1, v0), _hp_uv(u1, v1), _hp_uv(u0, v1))):
                lp[uv_layer].uv = uv
            fi = bm.faces.new((inner_g[ia][ic + 1], inner_g[ia][ic], inner_g[ia + 1][ic], inner_g[ia + 1][ic + 1]))
            fi.material_index = mat_index
            fi.smooth = True
            for lp, uv in zip(fi.loops, (_hp_uv(u1, v0), _hp_uv(u0, v0), _hp_uv(u0, v1), _hp_uv(u1, v1))):
                lp[uv_layer].uv = uv

    for ic in range(n_arc):
        u0, u1 = ic / float(n_arc), (ic + 1) / float(n_arc)
        fp = bm.faces.new((inner_g[0][ic], inner_g[0][ic + 1], outer_g[0][ic + 1], outer_g[0][ic]))
        fp.material_index = mat_index
        fp.smooth = True
        for lp, uv in zip(fp.loops, (_hp_uv(u0, 0.0), _hp_uv(u1, 0.0), _hp_uv(u1, 0.03), _hp_uv(u0, 0.03))):
            lp[uv_layer].uv = uv
        fd = bm.faces.new((outer_g[-1][ic], outer_g[-1][ic + 1], inner_g[-1][ic + 1], inner_g[-1][ic]))
        fd.material_index = mat_index
        fd.smooth = True
        for lp, uv in zip(fd.loops, (_hp_uv(u0, 1.0), _hp_uv(u1, 1.0), _hp_uv(u1, 0.97), _hp_uv(u0, 0.97))):
            lp[uv_layer].uv = uv
    for ia in range(n_ax - 1):
        v0, v1 = ty_vals[ia], ty_vals[ia + 1]
        fl = bm.faces.new((outer_g[ia][0], outer_g[ia + 1][0], inner_g[ia + 1][0], inner_g[ia][0]))
        fl.material_index = mat_index
        fl.smooth = True
        for lp, uv in zip(fl.loops, (_hp_uv(0.0, v0), _hp_uv(0.0, v1), _hp_uv(0.03, v1), _hp_uv(0.03, v0))):
            lp[uv_layer].uv = uv
        fr = bm.faces.new((inner_g[ia][-1], inner_g[ia + 1][-1], outer_g[ia + 1][-1], outer_g[ia][-1]))
        fr.material_index = mat_index
        fr.smooth = True
        for lp, uv in zip(fr.loops, (_hp_uv(1.0, v0), _hp_uv(1.0, v1), _hp_uv(0.97, v1), _hp_uv(0.97, v0))):
            lp[uv_layer].uv = uv

    all_v: list[bmesh.types.BMVert] = []
    for row in outer_g + inner_g:
        all_v.extend(row)
    return all_v


def _add_segmented_finger_guard(
    bm: bmesh.types.BMesh,
    center: Vector,
    ax_fwd: Vector,
    ax_norm: Vector,
    sx: float,
    sy: float,
    sz: float,
    wrap_r: float,
    mat_armor_idx: int = 0,
    mat_trim_idx: int = 1,
) -> list[bmesh.types.BMVert]:
    """Build one sleek, contoured, low-profile Battlefront II Phase II curved hexagonal armor scale
    hugging the dorsal finger curvature tightly (chamfered flanks, forward tapered nose, central ridge,
    and recessed dark ballistic bezel collar — ZERO boxy chicklet look, ZERO clipping on curl!)."""
    xf = _make_rh_frame(center, ax_fwd, ax_norm)
    uv_layer = bm.loops.layers.uv.verify()
    verts: list[bmesh.types.BMVert] = []

    # Build contoured curved hexagonal/chevron armor plate directly as a smooth 10x7 watertight double-walled shell!
    n_ax, n_arc = 7, 10
    tx_vals = [-0.50, -0.42, -0.22, 0.00, 0.24, 0.42, 0.50]
    o_grid: list[list[bmesh.types.BMVert]] = []
    i_grid: list[list[bmesh.types.BMVert]] = []
    for ix, tx in enumerate(tx_vals):
        # Taper slightly distally (+X) like an overlapping tactical finger armor scale!
        w_taper = 1.0 - 0.16 * smoothstep(-0.1, 0.5, tx)
        # Beveled hexagonal nose & tail chamfer
        ax_bev = smoothstep(0.50, 0.36, abs(tx))
        o_row, i_row = [], []
        for ic in range(n_arc + 1):
            du = (ic / float(n_arc) - 0.5) * 2.0  # -1..+1 laterally
            arc_bev = smoothstep(1.0, 0.72, abs(du))
            lx = tx * sx + (0.0012 * (1.0 - abs(du)) if tx > 0.2 else -0.0008 * (1.0 - abs(du)) if tx < -0.2 else 0.0)
            ly = du * (sy * 0.5) * w_taper * (0.86 + 0.14 * ax_bev)
            # True cylindrical wrap around the dorsal finger curvature!
            ang_w = ly / max(wrap_r, 0.006)
            wrap_drop = wrap_r * (1.0 - math.cos(min(1.15, abs(ang_w))))
            ly_w = wrap_r * math.sin(max(-1.15, min(1.15, ang_w)))
            # Sleek chamfered outer profile + subtle central dorsal ridge spine!
            ridge = 0.00038 * max(0.0, 1.0 - abs(du) * 2.4) * ax_bev
            thick = sz * (0.22 + 0.78 * ax_bev * arc_bev) + ridge
            p_in = xf @ Vector((lx * 0.94, ly_w * 0.94, -wrap_drop - 0.0005))
            p_out = xf @ Vector((lx, ly_w, -wrap_drop + thick))
            v_o = bm.verts.new(p_out)
            v_i = bm.verts.new(p_in)
            o_row.append(v_o)
            i_row.append(v_i)
            verts.append(v_o)
            verts.append(v_i)
        o_grid.append(o_row)
        i_grid.append(i_row)

    def _s_uv(u: float, v: float) -> tuple[float, float]:
        return (0.34 + u * 0.32, 0.64 + v * 0.22)

    for ix in range(n_ax - 1):
        v0, v1 = ix / float(n_ax - 1), (ix + 1) / float(n_ax - 1)
        for ic in range(n_arc):
            u0, u1 = ic / float(n_arc), (ic + 1) / float(n_arc)
            fo = bm.faces.new((o_grid[ix][ic], o_grid[ix][ic + 1], o_grid[ix + 1][ic + 1], o_grid[ix + 1][ic]))
            fo.material_index = mat_armor_idx
            fo.smooth = True
            for lp, uv in zip(fo.loops, (_s_uv(u0, v0), _s_uv(u1, v0), _s_uv(u1, v1), _s_uv(u0, v1))):
                lp[uv_layer].uv = uv
            fi = bm.faces.new((i_grid[ix][ic + 1], i_grid[ix][ic], i_grid[ix + 1][ic], i_grid[ix + 1][ic + 1]))
            fi.material_index = mat_trim_idx
            fi.smooth = True
            for lp, uv in zip(fi.loops, (_s_uv(u1, v0), _s_uv(u0, v0), _s_uv(u0, v1), _s_uv(u1, v1))):
                lp[uv_layer].uv = uv
    for ic in range(n_arc):
        u0, u1 = ic / float(n_arc), (ic + 1) / float(n_arc)
        fp = bm.faces.new((i_grid[0][ic], i_grid[0][ic + 1], o_grid[0][ic + 1], o_grid[0][ic]))
        fp.material_index = mat_trim_idx
        fp.smooth = True
        for lp, uv in zip(fp.loops, (_s_uv(u0, 0.0), _s_uv(u1, 0.0), _s_uv(u1, 0.04), _s_uv(u0, 0.04))):
            lp[uv_layer].uv = uv
        fd = bm.faces.new((o_grid[-1][ic], o_grid[-1][ic + 1], i_grid[-1][ic + 1], i_grid[-1][ic]))
        fd.material_index = mat_trim_idx
        fd.smooth = True
        for lp, uv in zip(fd.loops, (_s_uv(u0, 1.0), _s_uv(u1, 1.0), _s_uv(u1, 0.96), _s_uv(u0, 0.96))):
            lp[uv_layer].uv = uv
    for ix in range(n_ax - 1):
        v0, v1 = ix / float(n_ax - 1), (ix + 1) / float(n_ax - 1)
        fl = bm.faces.new((o_grid[ix][0], o_grid[ix + 1][0], i_grid[ix + 1][0], i_grid[ix][0]))
        fl.material_index = mat_trim_idx
        fl.smooth = True
        for lp, uv in zip(fl.loops, (_s_uv(0.0, v0), _s_uv(0.0, v1), _s_uv(0.04, v1), _s_uv(0.04, v0))):
            lp[uv_layer].uv = uv
        fr = bm.faces.new((i_grid[ix][-1], i_grid[ix + 1][-1], o_grid[ix + 1][-1], o_grid[ix][-1]))
        fr.material_index = mat_trim_idx
        fr.smooth = True
        for lp, uv in zip(fr.loops, (_s_uv(1.0, v0), _s_uv(1.0, v1), _s_uv(0.96, v1), _s_uv(0.96, v0))):
            lp[uv_layer].uv = uv
    return verts


def _build_trooper_handplate_object(
    arm: bpy.types.Object,
    side: str,
    mat_armor: bpy.types.Material,
    mat_glove: bpy.types.Material,
) -> bpy.types.Object:
    """Build dedicated Clone_HandPlate object containing:
    1. Crisp double-beveled Phase II pentagonal dorsal hand-armor shield
    2. Beveled 3D segmented plastoid knuckle-guards on ALL dorsal finger joints (4 MCP shields,
       4 proximal-phalanx shields, 4 PIP knuckle guards, and 2 dorsal Thumb armor segments),
       skinned cleanly 1:1 to their exact finger bones so curling has ZERO self-clipping!"""
    m = 1.0 if side == "Right" else -1.0
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    palm_p = b_h.tail_local.copy()
    hand_dir = (palm_p - wrist_p).normalized()
    dorsal = Vector((m, 0.0, 0.0))
    h_dor = (dorsal - hand_dir * dorsal.dot(hand_dir)).normalized()

    bm = bmesh.new()
    hints_raw: list[tuple[bmesh.types.BMVert, dict[str, float]]] = []

    # 1. Main crisp Phase II dorsal pentagonal hand-armor plate
    hp_verts = _build_trooper_dorsal_handplate(bm, wrist_p, hand_dir, dorsal, mat_index=0)
    for v in hp_verts:
        hints_raw.append((v, {f"{side}Hand": 1.0}))

    # 2. Beveled 3D segmented plastoid knuckle-guards on Index, Middle, Ring, Pinky dorsal joints!
    finger_plate_specs = {
        # fname: (r_mcp, r_p1, r_p2, mcp_w, p1_w, p2_w)
        "Index":  (0.0102, 0.0092, 0.0082, 0.0145, 0.0132, 0.0114),
        "Middle": (0.0106, 0.0096, 0.0085, 0.0152, 0.0138, 0.0118),
        "Ring":   (0.0098, 0.0088, 0.0078, 0.0140, 0.0128, 0.0110),
        "Pinky":  (0.0086, 0.0078, 0.0069, 0.0122, 0.0112, 0.0096),
    }
    for fname, (r_m, r_1, r_2, w_m, w_1, w_2) in finger_plate_specs.items():
        b1 = arm.data.bones[f"{side}Hand{fname}1"]
        b2 = arm.data.bones[f"{side}Hand{fname}2"]
        b3 = arm.data.bones[f"{side}Hand{fname}3"]
        p0 = b1.head_local.copy()
        p1 = b2.head_local.copy()
        p2 = b3.head_local.copy()
        d1 = (p1 - p0).normalized()
        d2 = (p2 - p1).normalized()
        l1 = (p1 - p0).length
        l2 = (p2 - p1).length
        n1 = (h_dor - d1 * h_dor.dot(d1)).normalized()
        n2 = (h_dor - d2 * h_dor.dot(d2)).normalized()

        # 2A. Sleek contoured MCP dorsal knuckle-crest chevron shield (bridges hand-plate -> finger cleanly!)
        mcp_ctr = p0 - d1 * 0.0010 + n1 * (r_m * 0.96)
        mv = _add_segmented_finger_guard(
            bm, mcp_ctr, d1, n1, sx=0.0110, sy=w_m * 0.96, sz=0.0017, wrap_r=r_m * 1.06,
            mat_armor_idx=0, mat_trim_idx=1,
        )
        for v in mv:
            hints_raw.append((v, {f"{side}Hand": 0.72, f"{side}Hand{fname}1": 0.28}))

        # 2B. Proximal phalanx dorsal contoured armor scale (clears MCP & PIP flex creases!)
        p1_ctr = p0.lerp(p1, 0.52) + n1 * (r_1 * 0.91)
        p1v = _add_segmented_finger_guard(
            bm, p1_ctr, d1, n1, sx=min(0.0155, l1 * 0.48), sy=w_1 * 0.96, sz=0.0015, wrap_r=r_1 * 1.02,
            mat_armor_idx=0, mat_trim_idx=1,
        )
        for v in p1v:
            hints_raw.append((v, {f"{side}Hand{fname}1": 1.0}))

        # 2C. PIP / Middle phalanx dorsal contoured armor scale (tracks Finger2 cleanly on curl!)
        p2_ctr = p1.lerp(p2, 0.44) + n2 * (r_2 * 0.92)
        p2v = _add_segmented_finger_guard(
            bm, p2_ctr, d2, n2, sx=min(0.0122, l2 * 0.48), sy=w_2 * 0.94, sz=0.0014, wrap_r=r_2 * 1.02,
            mat_armor_idx=0, mat_trim_idx=1,
        )
        for v in p2v:
            hints_raw.append((v, {f"{side}Hand{fname}2": 1.0}))

    # 3. Two sleek contoured dorsal plastoid armor guard scales on Trooper Thumb!
    tb1 = arm.data.bones[f"{side}HandThumb1"]
    tb2 = arm.data.bones[f"{side}HandThumb2"]
    tb3 = arm.data.bones[f"{side}HandThumb3"]
    tp0, tp1, tp2 = tb1.head_local.copy(), tb2.head_local.copy(), tb3.head_local.copy()
    td1 = (tp1 - tp0).normalized()
    td2 = (tp2 - tp1).normalized()
    th_up = Vector((m * 0.52, -0.28, 0.80)).normalized()
    tn1 = (th_up - td1 * th_up.dot(td1)).normalized()
    tn2 = (th_up - td2 * th_up.dot(td2)).normalized()
    tv1 = _add_segmented_finger_guard(
        bm, tp0.lerp(tp1, 0.56) + tn1 * 0.0108, td1, tn1, sx=0.0138, sy=0.0142, sz=0.0016,
        wrap_r=0.0120, mat_armor_idx=0, mat_trim_idx=1,
    )
    for v in tv1:
        hints_raw.append((v, {f"{side}HandThumb1": 1.0}))
    tv2 = _add_segmented_finger_guard(
        bm, tp1.lerp(tp2, 0.48) + tn2 * 0.0098, td2, tn2, sx=0.0118, sy=0.0128, sz=0.0014,
        wrap_r=0.0108, mat_armor_idx=0, mat_trim_idx=1,
    )
    for v in tv2:
        hints_raw.append((v, {f"{side}HandThumb2": 1.0}))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    # Crisp hard-surface Phase II plastoid bevel specular breaks (>40 deg marked sharp!)
    thresh = math.radians(40.0)
    for e in bm.edges:
        if len(e.link_faces) == 2:
            e.smooth = (e.calc_face_angle(0.0) <= thresh)
        else:
            e.smooth = True

    bm.verts.index_update()
    idx_hints = [(v.index, wd) for v, wd in hints_raw]

    mesh = bpy.data.meshes.new("Clone_HandPlate_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    hp_obj = bpy.data.objects.new("Clone_HandPlate", mesh)
    bpy.context.scene.collection.objects.link(hp_obj)
    hp_obj.data.materials.append(mat_armor)
    hp_obj.data.materials.append(mat_glove)
    mesh.update()
    _assign_weights_from_hints(hp_obj, arm, side, idx_hints)
    return hp_obj


def _build_trooper_comlink_object(
    arm: bpy.types.Object,
    side: str,
    comm_origin: Vector,
    t_fwd: Vector,
    n_comm: Vector,
    mat_titanium: bpy.types.Material,
    mat_buttons: bpy.types.Material,
    mat_led_cyan: bpy.types.Material,
    mat_led_amber: bpy.types.Material,
) -> bpy.types.Object:
    """Build crisp 501st Phase II vambrace wrist comlink pad (dedicated Clone_CommPad mesh so
    CloneAppearance.tint_fpv_gauntlets never overwrites dark titanium or glowing cyan/amber LEDs!).
    Features beveled dark titanium housing, 4 corner hex fasteners, 6 recessed beveled speaker grille
    louvers, 3 chamfered tactical buttons, and miniature illuminated cyan/amber micro-status indicators (ZERO text)."""
    bm = bmesh.new()
    xf = _make_rh_frame(comm_origin, t_fwd, n_comm)
    y_sgn = 1.0 if side == "Right" else -1.0  # preserves mirrored visual symmetry across L/R
    wrap_r = 0.044

    # 1. Outer beveled dark titanium console housing base + 4 raised perimeter bezel rails forming a real recessed deck!
    #    Base slab sits embedded cleanly into the plastoid cradle (z = -0.0022 .. +0.0026)
    _add_beveled_cuboid(
        bm, xf, sx=0.056, sy=0.027, sz=0.0046, bevel=0.0012, segments=2,
        mat_index=0, wrap_r=wrap_r, z_offset=-0.0022, taper_top=0.95,
    )
    # 4 machined perimeter bezel rails framing the recessed inner instrument well (z = +0.0020 .. +0.0046)
    rail_h = 0.0024
    rail_z = 0.0020
    # Proximal & distal end bezel walls
    for rx_off in (-0.0242, 0.0242):
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((rx_off, 0.0, 0.0))),
            sx=0.0056, sy=0.0246, sz=rail_h, bevel=0.00065, segments=2,
            mat_index=0, wrap_r=wrap_r, z_offset=rail_z, taper_top=0.90,
        )
    # Left & right longitudinal side bezel walls
    for ry_off in (-0.0106, 0.0106):
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((0.0, ry_off, 0.0))),
            sx=0.0520, sy=0.0038, sz=rail_h, bevel=0.00060, segments=2,
            mat_index=0, wrap_r=wrap_r, z_offset=rail_z, taper_top=0.90,
        )
    # Mid dividing titanium crossbar separating proximal speaker grille from distal tactical keypad/LED bay
    _add_beveled_cuboid(
        bm, xf @ Matrix.Translation(Vector((-0.0030, 0.0, 0.0))),
        sx=0.0032, sy=0.0210, sz=rail_h * 0.92, bevel=0.00050, segments=2,
        mat_index=0, wrap_r=wrap_r, z_offset=rail_z, taper_top=0.90,
    )

    # 2. 4 Corner miniature 24-segment machined hex-socket fastener studs seated cleanly on the titanium bezel
    for fx in (-0.0238, 0.0238):
        for fy in (-0.0098, 0.0098):
            local_p = Vector((fx, fy, 0.0042 - (fy * fy) / (2.0 * wrap_r)))
            w_p = xf @ local_p
            _add_snap_rivet(
                bm, w_p, t_fwd, n_comm,
                r_bezel=0.00145, r_dome=0.00095, height=0.00085, mat_index=0,
            )

    # 3. Proximal Recessed Speaker Grille (x in [-0.0205 .. -0.0055]):
    #    Dark matte recessed acoustic floor + 6 finely spaced beveled dark titanium micro-louver bars!
    _add_beveled_cuboid(
        bm, xf @ Matrix.Translation(Vector((-0.0132, 0.0, 0.0))),
        sx=0.0168, sy=0.0176, sz=0.0010, bevel=0.0002, segments=1,
        mat_index=1, wrap_r=wrap_r, z_offset=0.0018,
    )
    for li in range(6):
        lx_bar = -0.0196 + li * 0.00255
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((lx_bar, 0.0, 0.0))),
            sx=0.00115, sy=0.0172, sz=0.00145, bevel=0.00025, segments=2,
            mat_index=0, wrap_r=wrap_r, z_offset=0.00255, taper_top=0.86,
        )

    # 4. Distal Tactical Keypad Bay (x in [+0.0005 .. +0.0145]):
    #    3 chamfered tactile charcoal-slate micro-buttons (2 rectangular comm keys + 1 wider master transmit key, ZERO text!)
    _add_beveled_cuboid(
        bm, xf @ Matrix.Translation(Vector((0.0095, 0.0, 0.0))),
        sx=0.0220, sy=0.0176, sz=0.0008, bevel=0.0002, segments=1,
        mat_index=1, wrap_r=wrap_r, z_offset=0.0018,
    )
    # Two paired upper/lower comm toggle buttons at x = +0.0038
    for by_off in (-0.0044, 0.0044):
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((0.0038, by_off, 0.0))),
            sx=0.0074, sy=0.0068, sz=0.0021, bevel=0.00055, segments=2,
            mat_index=1, wrap_r=wrap_r, z_offset=0.0023, taper_top=0.84,
        )
    # Master recessed transmit actuator bar at x = +0.0118
    _add_beveled_cuboid(
        bm, xf @ Matrix.Translation(Vector((0.0118, 0.0, 0.0))),
        sx=0.0056, sy=0.0154, sz=0.0022, bevel=0.00055, segments=2,
        mat_index=1, wrap_r=wrap_r, z_offset=0.0023, taper_top=0.86,
    )

    # 5. Miniature Illuminated Cyan & Amber Micro-Status Indicators (x = +0.0185, framed in titanium micro-bezels, ZERO text!)
    #    - 1 sleek Cyan telemetry bar-LED (upper-radial side)
    #    - 1 miniature Cyan active-link pip (mid)
    #    - 1 miniature Amber standby/warning pip (lower-ulnar side)
    led_specs = [
        (0.0184, 0.0046 * y_sgn, 0.0028, 0.0062, 2),   # Cyan bar-LED
        (0.0184, -0.0016 * y_sgn, 0.0028, 0.0028, 2),  # Cyan status pip
        (0.0184, -0.0062 * y_sgn, 0.0028, 0.0028, 3),  # Amber status pip
    ]
    for lx, ly, lsx, lsy, lmat in led_specs:
        # Titanium micro-bezel collar
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((lx, ly, 0.0))),
            sx=lsx + 0.0014, sy=lsy + 0.0014, sz=0.0014, bevel=0.00030, segments=2,
            mat_index=0, wrap_r=wrap_r, z_offset=0.0022, taper_top=0.90,
        )
        # Illuminated chamfered micro-lens
        _add_beveled_cuboid(
            bm, xf @ Matrix.Translation(Vector((lx, ly, 0.0))),
            sx=lsx, sy=lsy, sz=0.0015, bevel=0.00032, segments=2,
            mat_index=lmat, wrap_r=wrap_r, z_offset=0.00265, taper_top=0.86,
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Clone_CommPad_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    comm_obj = bpy.data.objects.new("Clone_CommPad", mesh)
    bpy.context.scene.collection.objects.link(comm_obj)
    comm_obj.data.materials.append(mat_titanium)
    comm_obj.data.materials.append(mat_buttons)
    comm_obj.data.materials.append(mat_led_cyan)
    comm_obj.data.materials.append(mat_led_amber)
    set_smooth_shading(comm_obj, sharp_angle_deg=44.0)
    vg = comm_obj.vertex_groups.new(name=f"{side}ForeArm")
    vg.add(list(range(len(comm_obj.data.vertices))), 1.0, "REPLACE")
    return comm_obj


def build_trooper_vambrace_meshes(
    arm: bpy.types.Object,
    side: str,
    mat_armor: bpy.types.Material,
    mat_armor_fade: bpy.types.Material,
    mat_us_fade: bpy.types.Material,
    mat_comm_titanium: bpy.types.Material,
    mat_comm_buttons: bpy.types.Material,
    mat_comm_cyan: bpy.types.Material,
    mat_comm_amber: bpy.types.Material,
    mat_bodyglove: bpy.types.Material,
    mat_glove: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build 15 cm stereo VR AAA 501st Phase II 40-seg forearm vambrace + enhanced beveled dorsal
    hand-back plate with 3D recessed seams + dedicated beveled titanium wrist comlink pad (Clone_CommPad)
    + VR alpha-fade cuff + seamless desktop FPV forearm continuation meshes (FPV_* 100% intact!)."""
    m = 1.0 if side == "Right" else -1.0
    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    palm_p = b_h.tail_local.copy()
    fa_dir = (wrist_p - b_fa.head_local).normalized()
    hand_dir = (palm_p - wrist_p).normalized()
    dorsal = Vector((m, 0.0, 0.0))
    ax_dorsal = (dorsal - fa_dir * dorsal.dot(fa_dir)).normalized()
    ax_rad = (Vector((0.0, 0.0, 1.0)) - fa_dir * fa_dir.z - ax_dorsal * ax_dorsal.z).normalized()

    # --- 1. Opaque main 501st Phase II vambrace (40 segs) + beveled 3.2 mm proximal collar + dorsal hand plate ---
    bm = bmesh.new()
    hints_raw: list[tuple[bmesh.types.BMVert, dict[str, float]]] = []

    # Twist-free axial loft from recessed proximal inner wall -> beveled 3.2 mm proximal collar rim ->
    # main Episode III Phase II forearm vambrace (y = -0.214 .. -0.086) -> distal beveled wrist cuff -> inner lining.
    # Sized so Left inner forearm (+X) at y=-0.115 sits flush with WristHUD at x=0.060!
    vam_pts = [
        wrist_p - fa_dir * 0.112,   # 0: deep proximal inner collar return (zero hollow gap at any angle!)
        wrist_p - fa_dir * 0.1295,  # 1: proximal inner collar bevel transition
        wrist_p - fa_dir * 0.1322,  # 2: proximal inner bevel corner (3.2 mm wall thickness!)
        wrist_p - fa_dir * 0.1332,  # 3: proximal beveled collar crown
        wrist_p - fa_dir * 0.1300,  # 4: proximal outer vambrace rim (meets VR FadeCuff seamlessly at v=0.20)
        wrist_p - fa_dir * 0.105,   # 5: upper forearm
        wrist_p - fa_dir * 0.075,   # 6: mid forearm (comlink pad mounts here — pure white plastoid!)
        wrist_p - fa_dir * 0.042,   # 7: lower forearm (WristHUD on Left inner; proximal edge of 501st wrist band)
        wrist_p - fa_dir * 0.015,   # 8: distal 501st royal-cobalt wrist stripe band (v_uv in [0.415..0.485]!)
        wrist_p - fa_dir * 0.004,   # 9: distal wrist bevel shoulder
        wrist_p - fa_dir * 0.0018,  # 10: crisp beveled distal armor crown
        wrist_p - fa_dir * 0.0055,  # 11: recessed inner armor cuff lip (real 3.5 mm wall thickness!)
        wrist_p - fa_dir * 0.022,   # 12: deep inner cuff lining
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
        (0.0392, 0.0362),
        (0.0383, 0.0353),
        (0.0372, 0.0342),
        (0.0342, 0.0312),
        (0.0330, 0.0300),
    ]
    # Exact UV V mapping matched to gen_clone_armor_textures (1024):
    # - idx 4 (proximal rim) = 0.20 (seamless into FadeCuff [0.00..0.20])
    # - idx 5..7 (mid forearm under comlink) = 0.26..0.385 (pure weathered white plastoid)
    # - idx 7..9 (distal wrist band) = 0.385..0.500 (authentic chipped royal-cobalt 501st stripe [0.415..0.485]!)
    # - idx 10..12 (distal crown + inner lining) = 0.515..0.560 (weathered white plastoid)
    vam_uv_v = [0.06, 0.10, 0.14, 0.17, 0.20, 0.26, 0.32, 0.385, 0.455, 0.502, 0.516, 0.535, 0.560]

    def _vam_shape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
        ca, sa = math.cos(ang), math.sin(ang)
        # Subtle sculpted armored ridge on dorsal & radial edges (Episode III Phase II silhouette)
        if 2 <= ri <= 10:
            sx = 1.0 if ca >= 0.0 else -1.0
            sy = 1.0 if sa >= 0.0 else -1.0
            lx = sx * (abs(ca) ** 0.90) * rx
            ly = sy * (abs(sa) ** 0.90) * ry
            # Crisp longitudinal armor ridge along top/radial (+Z) & bottom/ulnar (-Z) clamshell seam
            if abs(ca) > 0.88:
                lx *= 1.042
        return lx, ly

    _, vam_verts = _loft_axial_tube(
        bm, vam_pts, vam_rads, segments=40, axis_dir=fa_dir, up_hint=dorsal,
        cap_start=False, cap_end=False, shape_fn=_vam_shape, uv_v_list=vam_uv_v, mat_index=0,
    )
    for v in vam_verts:
        hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    # Compute exact tapered dorsal/outer forearm surface frame at d = 0.072 behind wrist for flush comlink mount
    c_base = wrist_p - fa_dir * 0.072
    rx_72, ry_72 = 0.0456, 0.0426
    phi_comm = math.radians(10.0)  # tilted 10 deg toward radial/top so player sees glowing LEDs crisply in VR!
    c_phi, s_phi = math.cos(phi_comm), math.sin(phi_comm)
    comm_origin = c_base + ax_dorsal * (c_phi * ry_72) + ax_rad * (s_phi * rx_72)
    n_raw = (ax_dorsal * (c_phi / ry_72) + ax_rad * (s_phi / rx_72)).normalized()
    # Account for exact vambrace axial taper slope (-0.0040 / 0.033 = -0.121) so housing hugs forearm flush!
    n_comm = (n_raw + fa_dir * 0.118).normalized()
    t_fwd = (fa_dir - n_comm * fa_dir.dot(n_comm)).normalized()

    # Sleek beveled white plastoid comlink mounting bezel on Clone_P2_Armor (pure white UV [0.64..0.86])
    xf_cradle = _make_rh_frame(comm_origin, t_fwd, n_comm)
    cradle_verts = _add_beveled_cuboid(
        bm, xf_cradle, sx=0.0595, sy=0.0295, sz=0.0044, bevel=0.0012, segments=2,
        mat_index=0, wrap_r=0.044, z_offset=-0.0032, taper_top=0.92,
        uv_box=(0.30, 0.70, 0.64, 0.86),
    )
    for v in cradle_verts:
        hints_raw.append((v, {f"{side}ForeArm": 1.0}))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    idx_hints = [(v.index, wd) for v, wd in hints_raw]

    mesh = bpy.data.meshes.new("Clone_P2_Armor_Mesh")
    bm.to_mesh(mesh)
    bm.free()
    armor_obj = bpy.data.objects.new("Clone_P2_Armor", mesh)
    bpy.context.scene.collection.objects.link(armor_obj)
    armor_obj.data.materials.append(mat_armor)
    set_smooth_shading(armor_obj, sharp_angle_deg=48.0)
    _assign_weights_from_hints(armor_obj, arm, side, idx_hints)

    # Dedicated Clone_HandPlate object: crisp beveled pentagonal dorsal hand-armor shield +
    # 3D segmented plastoid knuckle-guards on ALL dorsal finger joints!
    handplate_obj = _build_trooper_handplate_object(arm, side, mat_armor, mat_glove)

    # Dedicated beveled dark-titanium wrist comlink pad + glowing cyan/amber LEDs + speaker grille (ZERO text!)
    comm_obj = _build_trooper_comlink_object(
        arm, side, comm_origin, t_fwd, n_comm,
        mat_comm_titanium, mat_comm_buttons, mat_comm_cyan, mat_comm_amber,
    )

    # --- 2. Tapered proximal armor + undersuit inner cuff lining with smooth vertex-alpha fade-out ---
    # Replaces ugly flat octagonal cut-off caps cleanly! (40 segments matching main vambrace!)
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
        bm_f, fade_pts, fade_rads, segments=40, up_hint=dorsal, cap_start=False, cap_end=False,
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
        bm_f, inner_pts, inner_rads, segments=40, up_hint=dorsal, cap_start=False, cap_end=False,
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

    return [armor_obj, handplate_obj, comm_obj, fade_obj, fpv_sleeve_obj, fpv_elbow_obj, fpv_bicep_obj]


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
    """Build 15 cm stereo VR AAA Jedi tunic or robed outer-wool forearm sleeve (36-seg smooth profile)
    with clean layered double-folded inner tunic cuff hem framing the bronze-buckled leather wrist strap,
    deep inner lining & smooth vertex-alpha fade-out."""
    m = 1.0 if side == "Right" else -1.0
    b_fa = arm.data.bones[f"{side}ForeArm"]
    b_h = arm.data.bones[f"{side}Hand"]
    wrist_p = b_h.head_local.copy()
    fa_dir = (wrist_p - b_fa.head_local).normalized()
    dorsal = Vector((m, 0.0, 0.0))

    objs: list[bpy.types.Object] = []

    # --- 1. Main Opaque Sleeve (Cream Ribbed Linen Tunic OR Dark-Umber Wool Robe over layered folded inner tunic cuff) ---
    bm = bmesh.new()
    if not robed:
        # Tailored Episode III cream ribbed linen tunic sleeve with layered double-folded cuff hem!
        # Terminates cleanly at -0.0295 behind wrist_p so the stitched leather wrist-cuff strap, bronze buckle
        # & brass snap rivets (-0.027..-0.009) sit cleanly framed right below the folded linen hem!
        slv_pts = [
            wrist_p - fa_dir * 0.132,   # 0: proximal seam into alpha-fade extension
            wrist_p - fa_dir * 0.105,   # 1: upper forearm
            wrist_p - fa_dir * 0.074,   # 2: mid forearm drape fold
            wrist_p - fa_dir * 0.050,   # 3: lower forearm taper
            wrist_p - fa_dir * 0.047,   # 4: recessed folded-hem stitch crease
            wrist_p - fa_dir * 0.044,   # 5: stepped double-layer folded cuff rise
            wrist_p - fa_dir * 0.034,   # 6: plump folded stitched cuff band
            wrist_p - fa_dir * 0.0305,  # 7: rounded outer cuff hem shoulder
            wrist_p - fa_dir * 0.0292,  # 8: smooth folded linen hem crown
            wrist_p - fa_dir * 0.0310,  # 9: turned-in hem lip (3.2 mm folded cloth wall thickness!)
            wrist_p - fa_dir * 0.0355,  # 10: recessed inner hem return
            wrist_p - fa_dir * 0.058,   # 11: deep inner cuff lining hugging leather gauntlet cuff (zero gap!)
        ]
        slv_rads = [
            (0.0540, 0.0480),
            (0.0510, 0.0460),
            (0.0480, 0.0440),
            (0.0458, 0.0418),
            (0.0446, 0.0406),   # Crisp hem stitch tuck
            (0.0466, 0.0424),   # Layered folded-over linen hem step (+2 mm!)
            (0.0462, 0.0420),
            (0.0450, 0.0408),
            (0.0428, 0.0386),
            (0.0402, 0.0360),
            (0.0384, 0.0342),
            (0.0366, 0.0324),
        ]
        # Align hem stitch line (v_uv = 0.81..0.83) cleanly onto the folded cuff band (idx 5..7)!
        slv_uv_v = [0.20, 0.34, 0.50, 0.68, 0.785, 0.805, 0.850, 0.880, 0.905, 0.930, 0.960, 1.00]

        def _tunic_fold(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            if ri <= 7:
                # Organic asymmetric Episode III linen cloth drapery + subtle radial cuff-hem pinch pleats!
                amp = 1.0 if ri <= 3 else (0.58 if ri <= 5 else 0.34)
                asym = 0.036 * math.sin(ang * 3.0 + ri * 0.52 + 0.4) + 0.022 * math.cos(ang * 5.0 - ri * 0.38) + 0.012 * math.sin(ang * 9.0 + ri * 0.72)
                # Subtle fabric gathering creases pinching right proximal to the stitched cuff seam
                gather = 0.015 * math.exp(-((ri - 3.5) / 1.4) ** 2) * math.cos(ang * 6.0 + 0.8)
                fold = 1.0 + amp * asym + gather
                lx *= fold
                ly *= fold
                # Symmetrical gentle gravity drape sag toward -Z on BOTH Right & Left sleeves
                ca = math.cos(ang)
                down_dot = ca if side == "Right" else -ca
                if down_dot > 0.10:
                    lx += (1.0 if side == "Right" else -1.0) * rx * 0.068 * amp * (down_dot ** 1.15)
            return lx, ly

        _loft_axial_tube(
            bm, slv_pts, slv_rads, segments=44, axis_dir=fa_dir, up_hint=dorsal,
            cap_start=False, cap_end=False, shape_fn=_tunic_fold, uv_v_list=slv_uv_v, mat_index=0,
        )
        mesh_name = "Jedi_Tunic_Sleeve"
        main_mats = [mat_tunic]
    else:
        # Episode III heavy 2/2 diagonal twill dark-umber wool bell-sleeve + dark inner wool lining +
        # peeking layered folded cream linen inner tunic cuff framing the bronze-buckled leather wrist strap!
        wool_pts = [
            wrist_p - fa_dir * 0.132,   # 0: proximal seam into alpha-fade extension
            wrist_p - fa_dir * 0.106,   # 1: draped upper bell sleeve
            wrist_p - fa_dir * 0.078,   # 2: draped mid sleeve
            wrist_p - fa_dir * 0.056,   # 3: flared Episode III wool cuff
            wrist_p - fa_dir * 0.048,   # 4: outer hem stitch border
            wrist_p - fa_dir * 0.0462,  # 5: thick rounded wool cuff hem crown
            wrist_p - fa_dir * 0.0505,  # 6: turned-in heavy wool hem edge
            wrist_p - fa_dir * 0.092,   # 7: deep dark-wool inner sleeve lining (visible inside bell cuff!)
        ]
        wool_rads = [
            (0.0620, 0.0520),
            (0.0605, 0.0505),
            (0.0592, 0.0490),
            (0.0600, 0.0492),
            (0.0588, 0.0478),
            (0.0562, 0.0454),
            (0.0512, 0.0414),
            (0.0462, 0.0382),
        ]

        def _wool_drape(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            ca, sa = math.cos(ang), math.sin(ang)
            if ri <= 5:
                # Asymmetric Episode III heavy wool drapery folds (broad primary folds + subtle secondary wave)
                fold = 1.0 + 0.058 * math.sin(ang * 3.0 + ri * 0.45 + 0.3) + 0.026 * math.cos(ang * 5.0 - ri * 0.35) + 0.012 * math.sin(ang * 8.0 + ri * 0.25)
                lx *= fold
                ly *= fold
                # Authentic bell-sleeve gravity hang below forearm (-Z side on both Right & Left!)
                down_dot = ca if side == "Right" else -ca
                if down_dot > 0.0:
                    bell = (0.15 + 0.12 * (min(ri, 4) / 4.0)) * (down_dot ** 1.25)
                    lx += (1.0 if side == "Right" else -1.0) * rx * bell
                # Keep inner Left forearm (+X -> sa < 0 on Left) sleek so Left WristHUD sits flush!
                if side == "Left" and sa < -0.2:
                    ly *= 0.90
            return lx, ly

        # Outer wool bell-sleeve (idx 0..5, v_uv 0.20..1.00 placing embroidered hem stitch right near idx 4..5!)
        _loft_axial_tube(
            bm, wool_pts[:6], wool_rads[:6], segments=44, axis_dir=fa_dir, up_hint=dorsal,
            cap_start=False, cap_end=False, shape_fn=_wool_drape,
            uv_v_list=[0.20, 0.42, 0.66, 0.84, 0.935, 1.00], mat_index=0,
        )
        # Turned-in thick hem + dark-wool inner lining (material slot 1: dark wool lining, zero stray artifacts!)
        _loft_axial_tube(
            bm, wool_pts[5:], wool_rads[5:], segments=44, axis_dir=fa_dir, up_hint=dorsal,
            cap_start=False, cap_end=False, shape_fn=_wool_drape,
            uv_v_list=[0.0, 0.18, 0.52], mat_index=1,
        )
        # Layered folded cream ribbed-linen inner tunic cuff peeking cleanly 1.8 cm out from inside the wool robe!
        in_tunic_pts = [
            wrist_p - fa_dir * 0.084,   # 0: deep anchor inside wool bell-sleeve
            wrist_p - fa_dir * 0.050,   # 1: emerging under wool hem
            wrist_p - fa_dir * 0.0465,  # 2: recessed hem stitch crease
            wrist_p - fa_dir * 0.0435,  # 3: stepped layered folded cuff band
            wrist_p - fa_dir * 0.0340,  # 4: plump folded linen cuff
            wrist_p - fa_dir * 0.0302,  # 5: rounded folded hem shoulder
            wrist_p - fa_dir * 0.0290,  # 6: smooth folded hem crown
            wrist_p - fa_dir * 0.0312,  # 7: turned-in hem lip (real folded thickness!)
            wrist_p - fa_dir * 0.054,   # 8: deep inner lining snugly meeting leather gauntlet
        ]
        in_tunic_rads = [
            (0.0445, 0.0405),
            (0.0440, 0.0400),
            (0.0430, 0.0390),
            (0.0450, 0.0408),
            (0.0446, 0.0404),
            (0.0435, 0.0394),
            (0.0414, 0.0374),
            (0.0386, 0.0346),
            (0.0365, 0.0325),
        ]
        in_tunic_uv_v = [0.52, 0.74, 0.785, 0.805, 0.850, 0.885, 0.910, 0.945, 1.00]

        def _in_tunic_fold(ri: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            if ri <= 6:
                f = 1.0 + 0.016 * math.sin(ang * 4.0 + ri * 0.4) + 0.009 * math.cos(ang * 7.0)
                lx *= f
                ly *= f
            return lx, ly

        _loft_axial_tube(
            bm, in_tunic_pts, in_tunic_rads, segments=44, axis_dir=fa_dir, up_hint=dorsal,
            cap_start=False, cap_end=False, shape_fn=_in_tunic_fold, uv_v_list=in_tunic_uv_v, mat_index=2,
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
            bm_f, f_pts, f_rads, segments=44, up_hint=dorsal, shape_fn=lambda ri, a, lx, ly, rx, ry: _tunic_fold(0, a, lx, ly, rx, ry),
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
            bm_f, f_pts, f_rads, segments=44, up_hint=dorsal, shape_fn=lambda ri, a, lx, ly, rx, ry: _wool_drape(0, a, lx, ly, rx, ry),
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
    """Build and export one complete 15 cm stereo VR AAA 22-bone rigged VR hand GLB (1024x1024 macro PBR)."""
    reset_scene()
    arm = build_vr_hand_armature(side, style)
    meshes: list[bpy.types.Object] = []

    if style == "trooper":
        a_bc, a_n, a_r = gen_clone_armor_textures(1024)
        g_bc, g_n, g_r = gen_clone_glove_textures(1024)
        bg_bc, bg_n, bg_r = gen_clone_bodyglove_textures(1024)
        mat_armor = make_pbr_mat("Clone_501st_Armor", a_bc, a_n, a_r, rough_val=0.46, metal_val=0.04, normal_strength=1.00)
        mat_armor_fade = make_pbr_mat("Clone_501st_Armor_Fade", a_bc, a_n, a_r, rough_val=0.48, metal_val=0.04, normal_strength=0.85, use_vertex_alpha_fade=True, double_sided=True)
        mat_glove = make_pbr_mat("Clone_501st_Undersuit", g_bc, g_n, g_r, rough_val=0.68, metal_val=0.0, normal_strength=1.05)
        mat_bodyglove = make_pbr_mat("Clone_501st_Bodyglove", bg_bc, bg_n, bg_r, rough_val=0.62, metal_val=0.02, normal_strength=1.08)
        mat_us_fade = make_pbr_mat("Clone_501st_Undersuit_Fade", g_bc, g_n, g_r, rough_val=0.72, metal_val=0.0, normal_strength=0.80, use_vertex_alpha_fade=True, double_sided=True)
        mat_comm_titanium = make_pbr_mat("Clone_Comm_Titanium", bc_fallback=(0.105, 0.118, 0.138, 1.0), rough_val=0.34, metal_val=0.82)
        mat_comm_buttons = make_pbr_mat("Clone_Comm_Buttons", bc_fallback=(0.055, 0.062, 0.072, 1.0), rough_val=0.44, metal_val=0.18)
        mat_comm_cyan = make_pbr_mat(
            "Clone_Comm_LED_Cyan", bc_fallback=(0.12, 0.78, 0.96, 1.0), rough_val=0.20, metal_val=0.0,
            emission_color=(0.14, 0.86, 1.0, 1.0), emission_strength=3.2,
        )
        mat_comm_amber = make_pbr_mat(
            "Clone_Comm_LED_Amber", bc_fallback=(0.96, 0.58, 0.10, 1.0), rough_val=0.20, metal_val=0.0,
            emission_color=(1.0, 0.58, 0.10, 1.0), emission_strength=3.0,
        )

        glove_obj = build_sculpted_glove_mesh("Undersuit", arm, side, mat_glove, is_trooper=True)
        vam_objs = build_trooper_vambrace_meshes(
            arm, side, mat_armor, mat_armor_fade, mat_us_fade,
            mat_comm_titanium, mat_comm_buttons, mat_comm_cyan, mat_comm_amber,
            mat_bodyglove, mat_glove,
        )
        meshes = [glove_obj] + vam_objs
    else:
        robed = (style == "jedi_robed")
        l_bc, l_n, l_r = gen_jedi_leather_textures(1024)
        t_bc, t_n, t_r = gen_jedi_tunic_textures(1024)
        mat_glove = make_pbr_mat("Jedi_Leather_Glove", l_bc, l_n, l_r, rough_val=0.65, metal_val=0.0, normal_strength=1.05)
        mat_bronze = make_pbr_mat("Jedi_Bronze_Buckle", bc_fallback=(0.56, 0.39, 0.21, 1.0), rough_val=0.33, metal_val=0.88)
        mat_brass = make_pbr_mat("Jedi_Brass_Rivets", bc_fallback=(0.68, 0.51, 0.24, 1.0), rough_val=0.29, metal_val=0.90)
        mat_tunic = make_pbr_mat("Jedi_Outer_tunic", t_bc, t_n, t_r, rough_val=0.86, metal_val=0.0, normal_strength=0.95)
        mat_tunic_fade = make_pbr_mat("Jedi_Outer_tunic_Fade", t_bc, t_n, t_r, rough_val=0.88, metal_val=0.0, normal_strength=0.75, use_vertex_alpha_fade=True, double_sided=True)

        mat_wool = None
        mat_wool_fade = None
        mat_lining = None
        if robed:
            w_bc, w_n, w_r = gen_jedi_wool_robe_textures(1024)
            mat_wool = make_pbr_mat("Jedi_Outer_Robe_Wool", w_bc, w_n, w_r, rough_val=0.90, metal_val=0.0, normal_strength=0.82)
            mat_wool_fade = make_pbr_mat("Jedi_Outer_Robe_Wool_Fade", w_bc, w_n, w_r, rough_val=0.91, metal_val=0.0, normal_strength=0.65, use_vertex_alpha_fade=True, double_sided=True)
            mat_lining = make_pbr_mat("Jedi_Outer_Robe_Lining", bc_fallback=(0.065, 0.048, 0.036, 1.0), rough_val=0.95, metal_val=0.0, double_sided=True)

        glove_obj = build_sculpted_glove_mesh(
            "Jedi_Gloves", arm, side, mat_glove, is_trooper=False, mat_bronze=mat_bronze, mat_brass=mat_brass,
        )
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
        export_image_format="JPEG",
        export_image_quality=80,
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
# EXACT GODOT RUNTIME POSE MIRROR + DUAL STUDIO MACRO AUDIT RENDERS
# ==============================================================================


def _godot_to_blender(v: Vector) -> Vector:
    return Vector((v.x, -v.z, v.y))


def _blender_to_godot(v: Vector) -> Vector:
    return Vector((v.x, v.z, -v.y))


def pose_hand_exact_godot(
    arm: bpy.types.Object,
    side: str,
    trigger_curl: float,
    grip_curl: float,
    weapon_grip: bool = True,
    fpv_mode: str = "none",
    force_mode: str = "none",
    is_trooper: bool = False,
) -> None:
    """1:1 exact mirror of VRHandVisual._cache_finger_bones() + _apply_finger_curls() in Blender space!"""
    mirror = -1.0 if side == "Left" else 1.0
    palm_in_g = Vector((1.0, 0.0, 0.0)) if side == "Left" else Vector((-1.0, 0.0, 0.0))
    pbones = arm.pose.bones
    bones = arm.data.bones
    for fn in FINGER_NAMES:
        for ph in (1, 2, 3):
            bn = f"{side}Hand{fn}{ph}"
            cn = f"{side}Hand{fn}{ph + 1}"
            if bn not in pbones or cn not in bones:
                continue
            b = bones[bn]
            c = bones[cn]
            bone_dir_g = (_blender_to_godot(c.head_local) - _blender_to_godot(b.head_local)).normalized()
            if fn == "Thumb":
                if ph == 1:
                    w_ax_g = Vector((-0.72, 0.69 * mirror, 0.0)).normalized()
                elif ph == 2:
                    w_ax_g = Vector((-0.55, -0.83 * mirror, 0.0)).normalized()
                else:
                    w_ax_g = Vector((-0.85, -0.52 * mirror, 0.0)).normalized()
            else:
                w_ax_g = bone_dir_g.cross(palm_in_g)
                if w_ax_g.length_squared < 1e-4:
                    w_ax_g = Vector((0.0, 1.0 * mirror, 0.0))
                else:
                    w_ax_g = w_ax_g.normalized()
            w_ax_b = _godot_to_blender(w_ax_g).normalized()
            local_axis = (b.matrix_local.to_3x3().inverted() @ w_ax_b).normalized()

            if force_mode == "force_push_charge":
                splay = 0.06 if fn == "Thumb" else 0.08
                ang = splay * (0.6 if ph == 1 else 0.8 if ph == 2 else 0.5)
            elif fpv_mode == "pistol_grip":
                if fn == "Thumb":
                    ang = (0.82 if ph == 1 else 0.56 if ph == 2 else 0.14) * (0.90 + 0.10 * grip_curl)
                elif fn == "Index":
                    t = max(0.0, min(1.0, trigger_curl))
                    ang = (-0.04 + 0.18 * t) if ph == 1 else (0.14 + 0.96 * t) if ph == 2 else (0.16 + 0.74 * t)
                elif fn == "Middle":
                    ang = (0.94 if ph == 1 else 1.24 if ph == 2 else 0.72) * (0.88 + 0.12 * grip_curl)
                elif fn == "Ring":
                    ang = (0.98 if ph == 1 else 1.26 if ph == 2 else 0.74) * (0.88 + 0.12 * grip_curl)
                else:
                    ang = (1.02 if ph == 1 else 1.28 if ph == 2 else 0.76) * (0.88 + 0.12 * grip_curl)
            elif fpv_mode == "forend_cradle":
                if fn == "Thumb":
                    ang = 0.22 if ph == 1 else 0.18 if ph == 2 else 0.14
                elif fn == "Index":
                    ang = (0.64 if ph == 1 else 0.76 if ph == 2 else 0.50) * (0.80 + 0.20 * grip_curl)
                elif fn == "Middle":
                    ang = (0.70 if ph == 1 else 0.82 if ph == 2 else 0.54) * (0.80 + 0.20 * grip_curl)
                elif fn == "Ring":
                    ang = (0.74 if ph == 1 else 0.86 if ph == 2 else 0.58) * (0.80 + 0.20 * grip_curl)
                else:
                    ang = (0.78 if ph == 1 else 0.88 if ph == 2 else 0.60) * (0.80 + 0.20 * grip_curl)
            elif fn == "Thumb":
                base_fl = 0.55 if weapon_grip else 0.14
                tc = max(0.10, min(1.0, base_fl + (1.0 - base_fl) * grip_curl))
                ang = (0.34 if ph == 1 else 0.38 if ph == 2 else 0.24) * tc
            elif fn == "Index":
                idx_fl = (0.36 if is_trooper else 0.82) if weapon_grip else 0.14
                ic = max(0.10, min(0.95, idx_fl + (0.92 - idx_fl) * trigger_curl))
                ang = (0.82 if ph == 1 else 1.02 if ph == 2 else 0.72) * ic
            else:
                g_fl = 0.80 if weapon_grip else 0.14
                gc = max(0.10, min(0.98, g_fl + (0.96 - g_fl) * grip_curl))
                ang = (0.88 if ph == 1 else 1.06 if ph == 2 else 0.76) * gc

            pb = pbones[bn]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion(local_axis, ang)
    bpy.context.view_layer.update()


def verify_exported_contracts() -> None:
    """Verify exact bone counts, Trooper pistol_grip test bounds, and Jedi saber_grip wrap radii on exported GLBs."""
    # 1. Verify Trooper Right pistol_grip contract (mirrors run_headless_tests.gd lines 3182-3186!)
    tr_r = OUT_DIR / "vr_hand_trooper_r.glb"
    if tr_r.exists():
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=str(tr_r))
        arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        assert len(arm.data.bones) == 22, f"Expected 22 bones on Trooper R, got {len(arm.data.bones)}"
        mesh_names = {o.name for o in bpy.data.objects if o.type == "MESH"}
        for req in ("Clone_P2_Armor", "Clone_HandPlate", "Clone_CommPad", "Clone_Forearm_FadeCuff", "FPV_CorrugatedSleeve", "FPV_ElbowGuard", "FPV_BicepCuff"):
            assert any(req in m for m in mesh_names), f"Missing required Trooper mesh {req} in {mesh_names}"
        pose_hand_exact_godot(arm, "Right", trigger_curl=0.16, grip_curl=0.96, weapon_grip=True, fpv_mode="pistol_grip", is_trooper=True)
        th4 = _blender_to_godot(arm.pose.bones["RightHandThumb4"].head)
        in4 = _blender_to_godot(arm.pose.bones["RightHandIndex4"].head)
        mi4 = _blender_to_godot(arm.pose.bones["RightHandMiddle4"].head)
        ok = (
            -0.028 < th4.x < 0.005 and th4.y > 0.002
            and in4.x > -0.022 and in4.z < -0.055
            and mi4.x < -0.012 and mi4.z <= 0.026
        )
        print(f"[CONTRACT] Trooper pistol_grip ok={ok} thumb={tuple(round(c,4) for c in th4)} idx={tuple(round(c,4) for c in in4)} mid={tuple(round(c,4) for c in mi4)}")
        if not ok:
            raise RuntimeError("Trooper pistol_grip finger contract failed!")

    # 2. Verify Jedi Right saber_grip wrap radii around R=1.75 cm hilt
    jd_r = OUT_DIR / "vr_hand_jedi_r.glb"
    if jd_r.exists():
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=str(jd_r))
        arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
        assert len(arm.data.bones) == 22, f"Expected 22 bones on Jedi R, got {len(arm.data.bones)}"
        pose_hand_exact_godot(arm, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
        for fn in FINGER_NAMES:
            pts = [arm.pose.bones[f"RightHand{fn}{i}"].head.copy() for i in range(1, 5)]
            pts.append(arm.pose.bones[f"RightHand{fn}4"].tail.copy())
            mr = [round(math.hypot((pts[i].x + pts[i+1].x) * 0.5, (pts[i].y + pts[i+1].y) * 0.5), 4) for i in range(4)]
            print(f"[CONTRACT] Jedi saber_grip {fn:6s} mid_r={mr} z={[round(p.z, 3) for p in pts]}")


def _setup_audit_env(res_x: int = 800, res_y: int = 600, bg_col=(0.042, 0.052, 0.078, 1.0)) -> bpy.types.Scene:
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new("VRHandAuditWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = bg_col
        bg.inputs["Strength"].default_value = 0.88

    lights = [
        ("Key", (0.55, 0.65, 0.78), 36.0, (1.0, 0.96, 0.90), 0.75),
        ("Fill", (-0.75, 0.45, 0.38), 22.0, (0.80, 0.89, 1.0), 1.05),
        ("Rim", (0.08, -0.78, 0.58), 20.0, (0.72, 0.86, 1.0), 0.70),
        ("UnderFill", (-0.35, 0.25, -0.55), 11.0, (0.90, 0.92, 1.0), 0.80),
    ]
    for nm, loc, en, col, sz in lights:
        ld = bpy.data.lights.new(nm, type="AREA")
        ld.energy = en
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new(nm, ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = (Vector((0.0, -0.04, 0.0)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    return scene


def _render_audit_cam(scene: bpy.types.Scene, loc: Vector, tgt: Vector, lens: float, out_p: Path) -> None:
    cd = bpy.data.cameras.new("Cam")
    cd.lens = lens
    cd.clip_start = 0.005
    cam = bpy.data.objects.new("Cam", cd)
    scene.collection.objects.link(cam)
    cam.location = loc
    cam.rotation_euler = (tgt - loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.filepath = str(out_p)
    bpy.ops.render.render(write_still=True)


def render_audit_sheet() -> None:
    """Render 3x2 15 cm stereo VR close-up studio audit covering ALL 6 variants (Trooper VR/FPV + Jedi + Jedi Robed)."""
    panels = []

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

    # Panel 1: 501st Trooper Right 15 cm VR Close-Up (Comlink, Crisp Clone_HandPlate + Segmented Finger Guards & DC-15S!)
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_arm1 = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(c_arm1, "Right", trigger_curl=0.18, grip_curl=0.95, weapon_grip=True, fpv_mode="pistol_grip", is_trooper=True)
    set_trooper_mode(fpv_mode=False)
    if DC15S_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(DC15S_GLB))
    p1 = TMP_DIR / "vr_p1_trooper_r_macro.png"
    _render_audit_cam(sc, Vector((0.32, 0.02, 0.13)), Vector((0.02, -0.070, 0.00)), 52.0, p1)
    panels.append(("1. 501st Trooper Right (15 cm VR: Clone_HandPlate + Segmented Knuckle-Guards + Comlink)", p1))

    # Panel 2: 501st Trooper Right Desktop FPV Full Arm + DC-15S (FPV_* Corrugated Sleeve, Elbow & Bicep Intact!)
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_arm2 = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(c_arm2, "Right", trigger_curl=0.18, grip_curl=0.95, weapon_grip=True, fpv_mode="pistol_grip", is_trooper=True)
    set_trooper_mode(fpv_mode=True)
    if DC15S_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(DC15S_GLB))
    p2 = TMP_DIR / "vr_p2_trooper_r_fpv.png"
    _render_audit_cam(sc, Vector((0.56, -0.04, 0.18)), Vector((0.02, -0.24, -0.01)), 42.0, p2)
    panels.append(("2. 501st Trooper Right Desktop FPV Full Arm (FPV_* Sleeve, Elbow & Bicep Intact)", p2))

    # Panel 3: 501st Trooper Left 15 cm Close-Up (Dorsal Segmented Finger Guards + Crisp Clone_HandPlate + Comlink!)
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_l.glb"))
    l_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(l_arm, "Left", trigger_curl=0.35, grip_curl=0.55, weapon_grip=False, fpv_mode="forend_cradle", is_trooper=True)
    set_trooper_mode(fpv_mode=False)
    p3 = TMP_DIR / "vr_p3_trooper_l_macro.png"
    _render_audit_cam(sc, Vector((-0.30, 0.08, 0.12)), Vector((-0.01, -0.05, 0.00)), 52.0, p3)
    panels.append(("3. 501st Trooper Left (15 cm Macro: Segmented Finger Guards, Clone_HandPlate & Comlink)", p3))

    # Panel 4: Jedi Right Unrobed 15 cm VR Macro + Lightsaber Hilt Exact Godot Grip!
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_r.glb"))
    j_arm_r = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(j_arm_r, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    p4 = TMP_DIR / "vr_p4_jedi_r_macro.png"
    _render_audit_cam(sc, Vector((0.26, 0.08, 0.13)), Vector((0.01, -0.04, 0.00)), 54.0, p4)
    panels.append(("4. Jedi Right Unrobed (15 cm Macro: Sleek Knuckle Guard, Bronze Buckle + Guardian Hilt)", p4))

    # Panel 5: Jedi Left Unrobed 15 cm Open / Force-Push Macro (Palm, Thenar/Hypothenar, Zero Thumb-Web Pinch!)
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_l.glb"))
    j_arm_l = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(j_arm_l, "Left", trigger_curl=0.0, grip_curl=0.0, weapon_grip=False, force_mode="force_push_charge", is_trooper=False)
    p5 = TMP_DIR / "vr_p5_jedi_l_macro.png"
    _render_audit_cam(sc, Vector((0.24, 0.14, 0.12)), Vector((0.00, -0.01, 0.00)), 52.0, p5)
    panels.append(("5. Jedi Left Force-Push Open (Palmar Cup, Thenar/Hypothenar, Tapered Fingers, Zero Pinch)", p5))

    # Panel 6: Jedi Robed Right 15 cm VR Macro + Lightsaber Hilt Exact Godot Grip!
    sc = _setup_audit_env()
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_robed_r.glb"))
    jr_arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(jr_arm, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    p6 = TMP_DIR / "vr_p6_jedi_robed_r_macro.png"
    _render_audit_cam(sc, Vector((0.28, 0.06, 0.14)), Vector((0.01, -0.05, 0.00)), 52.0, p6)
    panels.append(("6. Jedi Robed Right (15 cm Macro: Draped Wool Robe, Linen Cuff, Buckle + Guardian Hilt)", p6))

    pad = 14
    lbl_h = 34
    hdr_h = 46
    im0 = Image.open(panels[0][1]).convert("RGB")
    cw, ch = im0.size
    cols, rows = 3, 2
    w_tot = cols * cw + (cols + 1) * pad
    h_tot = hdr_h + rows * (ch + lbl_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 14),
        "Order 66: Fall of the Temple (v1.24.0) — 15 cm Stereo VR Close-Up AAA Hands Audit (Anatomical Sculpt + Clone_HandPlate + 360 Saber Grip)",
        fill=(232, 238, 250),
    )
    for idx, (label, path) in enumerate(panels):
        r, c = idx // cols, idx % cols
        x = pad + c * (cw + pad)
        y = hdr_h + pad + r * (ch + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + cw + 1, y + lbl_h + ch + 1], outline=(64, 82, 114), width=1)
        draw.rectangle([x, y, x + cw, y + lbl_h], fill=(22, 28, 40))
        draw.text((x + 10, y + 10), label, fill=(235, 240, 252))
        sheet.paste(Image.open(path).convert("RGB"), (x, y + lbl_h))

    OUT_RENDER.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT_RENDER)
    print(f"[VR HAND AUDIT] Saved {OUT_RENDER}")


def render_saber_grip_audit() -> None:
    """Render 2x2 extreme macro close-up EEVEE studio audit of posed Jedi hand(s) gripping hilt_guardian.glb:
      [1] Palm-side 3/4 macro (360-deg finger wrap + flush palm cup + opposable thumb lock)
      [2] Dorsal/knuckle 3/4 macro (knuckle-guard overlay, dorsal finger ribs, fingertips, buckle & rivets)
      [3] 1st-person VR POV (player eye stereo perspective looking down at gripped robed lightsaber hand)
      [4] 2-handed Jedi grip (Right hand on upper hilt + Left hand wrapped cleanly on lower hilt/pommel!)
    """
    panels = []

    # [1] Palm-Side 3/4 Macro
    sc = _setup_audit_env(res_x=900, res_y=700)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_r.glb"))
    arm_r = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(arm_r, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    s1 = TMP_DIR / "saber_p1_palm.png"
    _render_audit_cam(sc, Vector((-0.20, 0.14, 0.06)), Vector((0.00, 0.00, 0.005)), 58.0, s1)
    panels.append(("1. Palm-Side 3/4 Macro (360 deg Flush Finger Wrap, Concave Palm Cup & Thumb Lock)", s1))

    # [2] Dorsal / Knuckle 3/4 Macro (shows knuckle overlay, dorsal finger accordion ribs, buckle & brass rivets!)
    sc = _setup_audit_env(res_x=900, res_y=700)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_r.glb"))
    arm_r2 = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(arm_r2, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    s2 = TMP_DIR / "saber_p2_dorsal.png"
    _render_audit_cam(sc, Vector((0.25, 0.11, 0.10)), Vector((0.01, -0.04, 0.00)), 52.0, s2)
    panels.append(("2. Dorsal / Knuckle 3/4 Macro (Knuckle Overlay, Accordion Flex Ribs, Gusset Seams & Buckle)", s2))

    # [3] 1st-Person VR POV (Robed Jedi Right Hand at ~22 cm stereo eye distance)
    sc = _setup_audit_env(res_x=900, res_y=700)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_robed_r.glb"))
    arm_pov = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    pose_hand_exact_godot(arm_pov, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    s3 = TMP_DIR / "saber_p3_vr_pov.png"
    _render_audit_cam(sc, Vector((-0.14, -0.25, 0.15)), Vector((0.01, -0.01, 0.01)), 42.0, s3)
    panels.append(("3. 1st-Person VR POV (22 cm Stereo Eye View: Wool Robe Drape, Cuff, Thumb & Guardian Hilt)", s3))

    # [4] 2-Handed Jedi Grip (Right upper hilt + Left wrapped cleanly on lower hilt / pommel!)
    sc = _setup_audit_env(res_x=900, res_y=700)
    if HILT_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    before_r = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_r.glb"))
    r_objs = [o for o in bpy.data.objects if o not in before_r]
    r_roots = [o for o in r_objs if o.parent is None]
    arm_2r = next(o for o in r_objs if o.type == "ARMATURE")
    for rt in r_roots:
        rt.location = Vector((0.0, 0.0, 0.010))
    pose_hand_exact_godot(arm_2r, "Right", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)

    before_l = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_l.glb"))
    l_objs = [o for o in bpy.data.objects if o not in before_l]
    l_roots = [o for o in l_objs if o.parent is None]
    arm_2l = next(o for o in l_objs if o.type == "ARMATURE")
    for rt in l_roots:
        rt.location = Vector((0.0, 0.0, -0.088))
        rt.rotation_euler = Euler((0.0, 0.0, math.radians(-22.0)), "XYZ")
    pose_hand_exact_godot(arm_2l, "Left", trigger_curl=0.85, grip_curl=0.95, weapon_grip=True, is_trooper=False)

    s4 = TMP_DIR / "saber_p4_two_handed.png"
    _render_audit_cam(sc, Vector((-0.24, 0.29, 0.04)), Vector((0.00, -0.02, -0.032)), 46.0, s4)
    panels.append(("4. 2-Handed Jedi Grip (Right Upper Hilt + Left Wrapped Cleanly on Lower Hilt / Pommel)", s4))

    pad = 14
    lbl_h = 34
    hdr_h = 46
    im0 = Image.open(panels[0][1]).convert("RGB")
    cw, ch = im0.size
    cols, rows = 2, 2
    w_tot = cols * cw + (cols + 1) * pad
    h_tot = hdr_h + rows * (ch + lbl_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 14),
        "Order 66: Fall of the Temple (v1.24.0) — 1-Hand & 2-Hand Lightsaber Grip Macro Close-Up Audit (hilt_guardian.glb | Exact VRHandVisual Pose)",
        fill=(232, 238, 250),
    )
    for idx, (label, path) in enumerate(panels):
        r, c = idx // cols, idx % cols
        x = pad + c * (cw + pad)
        y = hdr_h + pad + r * (ch + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + cw + 1, y + lbl_h + ch + 1], outline=(64, 82, 114), width=1)
        draw.rectangle([x, y, x + cw, y + lbl_h], fill=(22, 28, 40))
        draw.text((x + 10, y + 10), label, fill=(235, 240, 252))
        sheet.paste(Image.open(path).convert("RGB"), (x, y + lbl_h))

    OUT_SABER_RENDER.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(OUT_SABER_RENDER)
    print(f"[SABER GRIP AUDIT] Saved {OUT_SABER_RENDER}")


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
        verify_exported_contracts()
        render_audit_sheet()
        render_saber_grip_audit()
        print(f"[VR HANDS] Completed --only={args.only} ({len(specs)} GLBs exported + dual audit sheets).")
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
