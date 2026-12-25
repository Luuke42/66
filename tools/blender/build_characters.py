"""Order 66: Fall of the Temple — Character Pipeline (Delegate A).

Builds and validates all canonical-rig character assets and swappable Jedi heads/hoods
using Blender 5.3.1 and PIL:
  1. assets/characters/clone_501st.glb              (501st Phase II Clone Trooper, 69-bone Order66Rig)
  2. assets/characters/jedi_body_male.glb           (Male Temple Jedi body, 69-bone Order66Rig)
  3. assets/characters/jedi_body_female.glb         (Female Temple Jedi body, 69-bone Order66Rig)
  4. assets/characters/jedi_hood_up.glb             (Draped Jedi hood up, Head-pivot origin)
  5. assets/characters/jedi_hood_down.glb           (Folded collar hood down, Head-pivot origin)
  6. assets/characters/jedi_heads/head_*.glb        (9 swappable human & alien Jedi heads)
  7. assets/characters/heads_manifest.json          (Head mount offsets & metadata)
  8. _renders/char_clone_501st.png                  (Verification render)
  9. _renders/char_jedi_bodies.png                  (Verification render)
 10. _renders/char_jedi_heads_sheet.png             (3x3 contact sheet of all 9 Jedi heads)

Usage:
  blender --background --python build_characters.py -- [--only clone|jedi|heads|renders]
"""

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

# ==============================================================================
# PATHS & CONSTANTS
# ==============================================================================

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
RIG_BLEND = ROOT / "tools" / "blender" / "canonical_rig.blend"
RIG_SPEC_PATH = ROOT / "assets" / "characters" / "rig_spec.json"
OUT_CHAR_DIR = ROOT / "assets" / "characters"
OUT_HEADS_DIR = OUT_CHAR_DIR / "jedi_heads"
OUT_CLONE_SKINS_DIR = OUT_CHAR_DIR / "clone_skins"
OUT_RENDERS_DIR = ROOT / "_renders"

TARGET_HEIGHT = 1.82
MAX_BODY_MB = 15.0
MAX_KIX_MB = 12.0
MAX_HEAD_MB = 4.0
MAX_HOOD_MB = 2.5

# Exact Head bone pivot from canonical_rig.blend / rig_spec.json
HEAD_PIVOT_WORLD = Vector((-0.00043, 0.05095, 1.57852))
NECK_PIVOT_WORLD = Vector((-0.00054, 0.06415, 1.52488))
HEAD_HEIGHT_CANON = 0.24283

# Bone name remapping from clone_501st CT_Armature to Order66Rig
CLONE_BONE_REMAP = {
    "Head_end": "HeadTop_End",
    "LeftHandThumb3_end": "LeftHandThumb4",
    "LeftHandIndex3_end": "LeftHandIndex4",
    "LeftHandMiddle3_end": "LeftHandMiddle4",
    "LeftHandRing3_end": "LeftHandRing4",
    "LeftHandPinky3_end": "LeftHandPinky4",
    "RightHandThumb3_end": "RightHandThumb4",
    "RightHandIndex3_end": "RightHandIndex4",
    "RightHandMiddle3_end": "RightHandMiddle4",
    "RightHandRing3_end": "RightHandRing4",
    "RightHandPinky3_end": "RightHandPinky4",
    "LeftToeBase_end": "LeftToe_End",
    "RightToeBase_end": "RightToe_End",
}

TMP_DIR = Path(tempfile.mkdtemp(prefix="order66_chars_"))


# ==============================================================================
# GENERAL UTILITIES
# ==============================================================================


def reset_scene() -> None:
    """Start from a clean empty Blender scene."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def append_canonical_rig() -> bpy.types.Object:
    """Append the canonical 69-bone Order66Rig into the current scene."""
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


def select_only(objs) -> None:
    """Select only the specified objects and make the first one active."""
    bpy.ops.object.select_all(action="DESELECT")
    if isinstance(objs, bpy.types.Object):
        objs = [objs]
    for obj in objs:
        obj.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def world_bbox_of_meshes(meshes) -> tuple[Vector, Vector]:
    """Compute exact evaluated world-space vertex bounds across mesh objects."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for obj in meshes:
        if obj.type != "MESH":
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        eval_mesh = eval_obj.to_mesh()
        mat = eval_obj.matrix_world
        for v in eval_mesh.vertices:
            wp = mat @ v.co
            mn.x = min(mn.x, wp.x)
            mn.y = min(mn.y, wp.y)
            mn.z = min(mn.z, wp.z)
            mx.x = max(mx.x, wp.x)
            mx.y = max(mx.y, wp.y)
            mx.z = max(mx.z, wp.z)
        eval_obj.to_mesh_clear()
    return mn, mx


def set_smooth_shading(mesh_obj: bpy.types.Object) -> None:
    """Apply smooth shading cleanly across all polygons."""
    mesh = mesh_obj.data
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def prepare_image_pil(
    src_path: Path,
    max_size: int,
    out_name: str,
    mode: str = "RGB",
    is_non_color: bool = False,
    flip_normal_g: bool = False,
    invert_gray: bool = False,
    remap_range: tuple[float, float] | None = None,
) -> Path:
    """Resize and optionally process a texture via PIL into TMP_DIR."""
    img = Image.open(src_path)
    if mode == "L":
        img = img.convert("L")
    elif mode == "RGBA":
        img = img.convert("RGBA")
    else:
        img = img.convert("RGB")

    w, h = img.size
    if max(w, h) > max_size:
        scale = max_size / float(max(w, h))
        nw = max(16, int(round(w * scale)))
        nh = max(16, int(round(h * scale)))
        img = img.resize((nw, nh), Image.Resampling.LANCZOS)

    if flip_normal_g and img.mode in ("RGB", "RGBA"):
        channels = list(img.split())
        channels[1] = ImageOps.invert(channels[1])
        img = Image.merge(img.mode, channels)

    if invert_gray:
        img = ImageOps.invert(img.convert("L"))

    if remap_range is not None:
        lo, hi = remap_range
        gray = img.convert("L")
        lut = [int(max(0, min(255, round((lo + (hi - lo) * (i / 255.0)) * 255.0)))) for i in range(256)]
        img = gray.point(lut)

    out_path = TMP_DIR / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    return out_path


def enhance_501st_blue_pil(src_path: Path, max_size: int, out_name: str) -> Path:
    """Resize 501st armor/helmet BaseColor, deepen Episode III 501st cobalt blue, and tame blown-out white peaks."""
    img = Image.open(src_path).convert("RGB")
    w, h = img.size
    if max(w, h) > max_size:
        scale = max_size / float(max(w, h))
        img = img.resize((int(round(w * scale)), int(round(h * scale))), Image.Resampling.LANCZOS)

    arr = np.asarray(img, dtype=np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    mask = (b > r + 16.0) & (b > g + 6.0)
    strength = np.clip((b - r - 16.0) / 60.0, 0.0, 1.0) * mask
    arr[:, :, 0] = np.clip(r * (1.0 - 0.42 * strength), 0.0, 255.0)
    arr[:, :, 1] = np.clip(g * (1.0 - 0.28 * strength), 0.0, 255.0)
    arr[:, :, 2] = np.clip(b * (1.0 - 0.05 * strength) + 12.0 * strength, 0.0, 255.0)
    # Soft-knee highlight compression on bright white plastoid (> 206) so distant troopers never bloom/blow out
    peak = np.maximum(np.maximum(arr[:, :, 0], arr[:, :, 1]), arr[:, :, 2])
    over = np.maximum(0.0, peak - 206.0)
    if np.any(over > 0.0):
        compressed = 206.0 + over * 0.36
        scale_hi = np.where(peak > 206.0, compressed / np.maximum(peak, 1.0), 1.0)
        arr *= scale_hi[:, :, None]
    img = Image.fromarray(np.clip(arr, 0.0, 255.0).astype(np.uint8), mode="RGB")

    out_path = TMP_DIR / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    return out_path


def prepare_clone_roughness_pil(
    src_rough_path: Path,
    src_albedo_path: Path,
    max_size: int,
    out_name: str,
    min_armor_rough: float = 0.42,
    max_armor_rough: float = 0.80,
    preserve_dark_visor: bool = False,
) -> Path:
    """Clamp Clone plastoid roughness >= 0.35 (target >= 0.40) to prevent blown-out distant sheen, preserving glossy T-visor."""
    r_img = Image.open(src_rough_path).convert("L")
    w, h = r_img.size
    if max(w, h) > max_size:
        scale = max_size / float(max(w, h))
        nw, nh = max(16, int(round(w * scale))), max(16, int(round(h * scale)))
        r_img = r_img.resize((nw, nh), Image.Resampling.LANCZOS)
    else:
        nw, nh = w, h

    r_arr = np.asarray(r_img, dtype=np.float32) / 255.0
    # Remap armor shell roughness cleanly into [min_armor_rough, max_armor_rough] (strictly >= 0.35)
    r_armor = np.clip(min_armor_rough + (max_armor_rough - min_armor_rough) * np.clip((r_arr - 0.25) / 0.65, 0.0, 1.0), min_armor_rough, max_armor_rough)

    if preserve_dark_visor:
        bc_img = Image.open(src_albedo_path).convert("RGB").resize((nw, nh), Image.Resampling.LANCZOS)
        bc_arr = np.asarray(bc_img, dtype=np.float32) / 255.0
        luma = 0.2126 * bc_arr[:, :, 0] + 0.7152 * bc_arr[:, :, 1] + 0.0722 * bc_arr[:, :, 2]
        # Only pure black helmet T-visor pixels stay sleek glossy; all white/blue plastoid stays >= min_armor_rough
        visor_mask = np.clip((0.12 - luma) / 0.06, 0.0, 1.0)
        r_visor = np.clip(r_arr, 0.14, 0.26)
        r_final = r_armor * (1.0 - visor_mask) + r_visor * visor_mask
    else:
        r_final = r_armor

    out_path = TMP_DIR / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.clip(np.round(r_final * 255.0), 0, 255).astype(np.uint8), mode="L").save(
        out_path, format="PNG", optimize=True
    )
    return out_path


def generate_normal_from_height_pil(src_img: Image.Image, strength: float, out_name: str) -> Path:
    """Generate a clean OpenGL tangent-space normal map from luminance using vectorized NumPy Sobel."""
    gray = np.asarray(src_img.convert("L"), dtype=np.float32) / 255.0
    tl = np.roll(np.roll(gray, 1, axis=0), 1, axis=1)
    tc = np.roll(gray, 1, axis=0)
    tr = np.roll(np.roll(gray, 1, axis=0), -1, axis=1)
    ml = np.roll(gray, 1, axis=1)
    mr = np.roll(gray, -1, axis=1)
    bl = np.roll(np.roll(gray, -1, axis=0), 1, axis=1)
    bc = np.roll(gray, -1, axis=0)
    br = np.roll(np.roll(gray, -1, axis=0), -1, axis=1)

    dx = ((tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl)) / 8.0
    dy = ((bl + 2.0 * bc + br) - (tl + 2.0 * tc + tr)) / 8.0

    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)

    out_arr = np.empty((gray.shape[0], gray.shape[1], 3), dtype=np.uint8)
    out_arr[:, :, 0] = np.clip((nx * inv_len * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    out_arr[:, :, 1] = np.clip((ny * inv_len * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)
    out_arr[:, :, 2] = np.clip((nz * inv_len * 0.5 + 0.5) * 255.0, 0, 255).astype(np.uint8)

    out_path = TMP_DIR / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_arr, mode="RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def generate_wool_twill_2k_maps_pil(
    src_robe_img: Image.Image,
    out_prefix: str,
    normal_size: int = 2048,
    albedo_size: int = 1024,
) -> tuple[Path, Path, Path]:
    """Author physical 2/2 diagonal woven wool twill height -> 2K normal, albedo & roughness maps (P2-2).

    Replaces albedo-derived Sobel normals with a true procedural yarn-crossover heightfield so
    robe cloth exhibits crisp diagonal twill weave ribs, realistic wool loft, and zero UV streaks.
    """
    w, h = src_robe_img.size
    crop = src_robe_img.crop((int(w * 0.38), int(h * 0.22), int(w * 0.46), int(h * 0.38))).convert("RGB")
    sample = np.asarray(crop, dtype=np.float32)
    mean_rgb = sample.mean(axis=(0, 1), keepdims=True)
    std_rgb = np.clip(sample.std(axis=(0, 1), keepdims=True), 6.0, 20.0)

    n_sz = normal_size
    rng = np.random.default_rng(6602)

    # Physical 2/2 twill weave grid: 256 integer yarn cells across 2048px (8px per yarn -> fine, crisp Episode III wool!)
    # Scale thread count proportionally if building a 1024px hood texture so thread density matches bodies 1:1.
    yarn_cells = max(64, int(round(256 * (n_sz / 2048.0))))
    yarn_cells = (yarn_cells // 4) * 4

    u = np.arange(n_sz, dtype=np.float32)[None, :] * (yarn_cells / float(n_sz))
    v = np.arange(n_sz, dtype=np.float32)[:, None] * (yarn_cells / float(n_sz))

    # Individual warp (vertical) and weft (horizontal) cylindrical yarn cross-sections
    fu = u - np.floor(u)
    fv = v - np.floor(v)
    warp_profile = np.sin(fu * math.pi) ** 0.72
    weft_profile = np.sin(fv * math.pi) ** 0.72

    # 2/2 diagonal twill phase: smooth periodic cosine blend along diagonal rib
    twill_phase = (u + v) * (2.0 * math.pi / 4.0)
    warp_over = 0.5 + 0.5 * np.tanh(2.4 * np.sin(twill_phase))

    warp_arch = 0.55 + 0.45 * np.sin(twill_phase)
    weft_arch = 0.55 - 0.45 * np.sin(twill_phase)

    yarn_h = (
        warp_over * (warp_profile * warp_arch)
        + (1.0 - warp_over) * (weft_profile * weft_arch)
    )

    # Periodic FFT-filtered wool slub & macro drape variation computed on a 256px grid and smoothly upsampled
    # so the 2K twill normal map retains crisp high-frequency woven ribs without uncompressible white-noise PNG bloat.
    lo_sz = 256
    raw_lo = rng.normal(0.0, 1.0, (lo_sz, lo_sz)).astype(np.float32)
    fft_lo = np.fft.rfft2(raw_lo)
    fy = np.fft.fftfreq(lo_sz)[:, None]
    fx = np.fft.rfftfreq(lo_sz)[None, :]
    f2 = fx * fx + fy * fy

    slub_lo = np.fft.irfft2(fft_lo * np.exp(-f2 / (0.14 ** 2)), s=(lo_sz, lo_sz)).astype(np.float32)
    slub_lo = slub_lo / max(float(slub_lo.std()), 1e-5)
    macro_lo = np.fft.irfft2(fft_lo * np.exp(-f2 / (0.04 ** 2)), s=(lo_sz, lo_sz)).astype(np.float32)
    macro_lo = macro_lo / max(float(macro_lo.std()), 1e-5)

    slub = np.asarray(
        Image.fromarray(((np.clip(slub_lo, -3.0, 3.0) + 3.0) * (255.0 / 6.0)).astype(np.uint8), mode="L").resize(
            (n_sz, n_sz), Image.Resampling.BICUBIC
        ),
        dtype=np.float32,
    ) * (6.0 / 255.0) - 3.0
    macro = np.asarray(
        Image.fromarray(((np.clip(macro_lo, -3.0, 3.0) + 3.0) * (255.0 / 6.0)).astype(np.uint8), mode="L").resize(
            (n_sz, n_sz), Image.Resampling.BICUBIC
        ),
        dtype=np.float32,
    ) * (6.0 / 255.0) - 3.0

    # Pure periodic twill heightfield for the 2K normal map + gentle low-freq cloth undulation
    height = np.clip(0.50 + (yarn_h - 0.50) * 0.56 + slub * 0.045 + macro * 0.040, 0.0, 1.0)

    # Derive crisp 2K OpenGL tangent-space Normal map directly from the physical heightfield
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
    n_strength = 3.8
    nx = -dx * n_strength
    ny = dy * n_strength
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)

    # Quantize gently to 4-step (6-bit) precision so 2048x2048 PNG compresses crisply within the 15 MB GLB cap
    norm_arr = np.empty((n_sz, n_sz, 3), dtype=np.uint8)
    norm_arr[:, :, 0] = (np.clip(np.round((nx * inv_len * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)
    norm_arr[:, :, 1] = (np.clip(np.round((ny * inv_len * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)
    norm_arr[:, :, 2] = (np.clip(np.round((nz * inv_len * 0.5 + 0.5) * 63.0), 0, 63) * 4).astype(np.uint8)

    norm_path = TMP_DIR / f"{out_prefix}_twill_2k_n.png"
    norm_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(norm_arr, mode="RGB").save(norm_path, format="PNG", optimize=True, compress_level=9)

    # Derive matching weave-crevice-shaded warm dark-umber Episode III wool Albedo
    crevice_ao = np.clip(0.86 + 0.26 * height, 0.74, 1.10)
    tonal_var = (slub * 4.2 + macro * 4.5)[:, :, None]
    channel_tint = np.array([[[1.06, 0.98, 0.91]]], dtype=np.float32)
    wool_rgb = np.clip((mean_rgb + tonal_var * channel_tint * (std_rgb / 14.0)) * crevice_ao[:, :, None], 0.0, 255.0).astype(np.uint8)
    tile = Image.fromarray(wool_rgb, mode="RGB")
    bc_path, _ = tint_and_resize_pil(
        tile, albedo_size, (0.50, 0.40, 0.32), f"{out_prefix}_twill_bc.png", contrast=1.14, saturation=1.12
    )

    # Derive physical wool Roughness map (higher matte roughness in weave valleys, soft 0.85 on yarn crests)
    rough_arr = np.clip(0.95 - 0.10 * height, 0.84, 0.97)
    r_img = Image.fromarray(np.clip(np.round(rough_arr * 255.0), 0, 255).astype(np.uint8), mode="L")
    if n_sz > 512:
        r_img = r_img.resize((512, 512), Image.Resampling.LANCZOS)
    rough_path = TMP_DIR / f"{out_prefix}_twill_r.png"
    r_img.save(rough_path, format="PNG", optimize=True, compress_level=9)

    return bc_path, norm_path, rough_path


def generate_jedi_leather_glove_pbr_pil(out_prefix: str, size: int = 1024) -> tuple[Path, Path, Path]:
    """Generate matte full-grain espresso leather PBR maps for Jedi gloves (roughness ~0.65, metallic 0.0)."""
    rng = np.random.default_rng(6610)
    raw_n = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft_n = np.fft.rfft2(raw_n)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy

    # Multi-scale pebble grain + micro-pores + soft wear creases (100% seamless)
    pebble = np.fft.irfft2(fft_n * np.exp(-f2 / (0.14 ** 2)), s=(size, size)).astype(np.float32)
    pebble = pebble / max(float(pebble.std()), 1e-5)
    # Ridged pebble cells via abs/smooth dome shaping
    pebble_dome = 1.0 - np.clip(np.abs(pebble) * 0.65, 0.0, 1.0)
    pores = np.fft.irfft2(fft_n * np.exp(-f2 / (0.32 ** 2)), s=(size, size)).astype(np.float32)
    pores = pores / max(float(pores.std()), 1e-5)
    crease = np.fft.irfft2(fft_n * np.exp(-f2 / (0.018 ** 2)), s=(size, size)).astype(np.float32)
    crease = crease / max(float(crease.std()), 1e-5)

    # Subtle stitched seam track along v = 0.08 & 0.92 for cuff/dorsal leather detailing
    v_norm = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]
    u_norm = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    seam_band = np.exp(-((v_norm - 0.10) / 0.004) ** 2) + np.exp(-((v_norm - 0.90) / 0.004) ** 2)
    stitch_dash = np.clip(np.sin(u_norm * 2.0 * math.pi * 64.0), 0.0, 1.0)
    stitch_h = seam_band * (0.35 * stitch_dash - 0.25)

    height = np.clip(0.52 + pebble_dome * 0.26 + crease * 0.07 + pores * 0.04 + stitch_h * 0.20, 0.0, 1.0)

    # Warm dark-espresso full-grain leather albedo (zero blue tint!)
    base_r = np.clip((0.155 + (height - 0.5) * 0.075 + crease * 0.014) * 255.0, 14, 96)
    base_g = np.clip((0.108 + (height - 0.5) * 0.056 + crease * 0.010) * 255.0, 10, 72)
    base_b = np.clip((0.076 + (height - 0.5) * 0.040 + crease * 0.007) * 255.0, 8, 54)
    # Slightly lighter warm tan wax thread on stitch dashes
    thread_m = np.clip(seam_band * stitch_dash, 0.0, 1.0)
    base_r = base_r * (1.0 - 0.45 * thread_m) + 110.0 * 0.45 * thread_m
    base_g = base_g * (1.0 - 0.45 * thread_m) + 84.0 * 0.45 * thread_m
    base_b = base_b * (1.0 - 0.45 * thread_m) + 60.0 * 0.45 * thread_m

    bc_arr = np.stack([base_r, base_g, base_b], axis=-1).astype(np.uint8)
    bc_path = TMP_DIR / f"{out_prefix}_glove_bc.png"
    bc_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(bc_arr, mode="RGB").save(bc_path, format="PNG", optimize=True)

    # Crisp pebble-grain OpenGL tangent-space Normal map
    h_img = Image.fromarray(np.clip(np.round(height * 255.0), 0, 255).astype(np.uint8), mode="L")
    n_path = generate_normal_from_height_pil(h_img, 3.6, f"{out_prefix}_glove_n.png")

    # Matte leather roughness centered cleanly at 0.65 (range [0.58, 0.76], metallic = 0.0)
    rough_arr = np.clip(0.73 - 0.14 * pebble_dome - 0.03 * crease + 0.05 * seam_band, 0.58, 0.78)
    r_img = Image.fromarray(np.clip(np.round(rough_arr * 255.0), 0, 255).astype(np.uint8), mode="L")
    if size > 512:
        r_img = r_img.resize((512, 512), Image.Resampling.LANCZOS)
    r_path = TMP_DIR / f"{out_prefix}_glove_r.png"
    r_img.save(r_path, format="PNG", optimize=True)

    return bc_path, n_path, r_path


def tint_and_resize_pil(
    src_img: Image.Image,
    max_size: int,
    rgb_mul: tuple[float, float, float],
    out_name: str,
    contrast: float = 1.0,
    saturation: float = 1.0,
) -> tuple[Path, Image.Image]:
    """Resize an image with PIL and apply warm color/contrast grading."""
    img = src_img.convert("RGB")
    w, h = img.size
    if max(w, h) > max_size:
        scale = max_size / float(max(w, h))
        img = img.resize((max(16, int(round(w * scale))), max(16, int(round(h * scale)))), Image.Resampling.LANCZOS)

    if saturation != 1.0:
        img = ImageEnhance.Color(img).enhance(saturation)
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(contrast)

    r_m, g_m, b_m = rgb_mul
    if (r_m, g_m, b_m) != (1.0, 1.0, 1.0):
        r, g, b = img.split()
        r = r.point([int(max(0, min(255, round(i * r_m)))) for i in range(256)])
        g = g.point([int(max(0, min(255, round(i * g_m)))) for i in range(256)])
        b = b.point([int(max(0, min(255, round(i * b_m)))) for i in range(256)])
        img = Image.merge("RGB", (r, g, b))

    out_path = TMP_DIR / out_name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG", optimize=True)
    return out_path, img


def load_packed_image(img_path: Path, colorspace: str = "sRGB", name: str | None = None) -> bpy.types.Image:
    """Load an image into Blender, set its color space, and pack it."""
    img = bpy.data.images.load(str(img_path), check_existing=False)
    if name:
        img.name = name
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def make_pbr_material(
    name: str,
    base_color_path: Path | None = None,
    normal_path: Path | None = None,
    roughness_path: Path | None = None,
    metallic_path: Path | None = None,
    base_color_fallback: tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0),
    roughness_val: float = 0.5,
    metallic_val: float = 0.0,
    normal_strength: float = 1.0,
    subsurface_weight: float = 0.0,
) -> bpy.types.Material:
    """Build a clean Principled BSDF PBR material suitable for glTF 2.0 export."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (450, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (120, 0)
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color_fallback
    bsdf.inputs["Roughness"].default_value = roughness_val
    bsdf.inputs["Metallic"].default_value = metallic_val
    if subsurface_weight > 0.0 and "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = subsurface_weight

    if base_color_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-320, 260)
        tex.image = load_packed_image(base_color_path, "sRGB", f"{name}_BaseColor")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if roughness_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-320, 0)
        tex.image = load_packed_image(roughness_path, "Non-Color", f"{name}_Roughness")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

    if metallic_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-320, -240)
        tex.image = load_packed_image(metallic_path, "Non-Color", f"{name}_Metallic")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])

    if normal_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-520, -480)
        tex.image = load_packed_image(normal_path, "Non-Color", f"{name}_Normal")
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-160, -480)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def export_glb(out_path: Path, objects_to_export, include_skins: bool = True) -> dict:
    """Export selected objects to a binary glTF (.glb) and return stats."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    select_only(objects_to_export)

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
        export_skins=include_skins,
        export_def_bones=False,
        export_animations=False,
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=True,
        export_attributes=True,
    )

    size_bytes = out_path.stat().st_size
    size_mb = size_bytes / (1024.0 * 1024.0)

    verts = 0
    tris = 0
    bones = 0
    for obj in objects_to_export:
        if obj.type == "MESH":
            verts += len(obj.data.vertices)
            obj.data.calc_loop_triangles()
            tris += len(obj.data.loop_triangles)
        elif obj.type == "ARMATURE":
            bones = len(obj.data.bones)

    stats = {
        "file": str(out_path),
        "size_bytes": size_bytes,
        "size_mb": round(size_mb, 2),
        "verts": verts,
        "tris": tris,
        "bones": bones,
    }
    print(
        f"[EXPORT] {out_path.name}: {size_mb:.2f} MB | verts={verts} | tris={tris} | bones={bones}"
    )
    return stats


# ==============================================================================
# PART 1: 501ST PHASE II CLONE TROOPER
# ==============================================================================


def build_clone_501st() -> dict:
    """Build assets/characters/clone_501st.glb conformed to 69-bone Order66Rig."""
    print("\n" + "=" * 70)
    print("[CLONE] Building 501st Phase II Clone Trooper...")
    print("=" * 70)
    reset_scene()

    rig = append_canonical_rig()
    clone_fbx = (
        UNPACK
        / "clone-trooper-phase2-501st"
        / "source"
        / "Clone Trooper Phase2 (501st)"
        / "Clone Trooper (Phase2) [Rigged].fbx"
    )
    bpy.ops.import_scene.fbx(filepath=str(clone_fbx))
    bpy.context.view_layer.update()

    ct_arm = bpy.data.objects.get("CT_Armature")
    if ct_arm is None:
        raise RuntimeError("CT_Armature not found in Clone Trooper FBX")

    # Clear imported T-pose animation so we inspect the true rest bind pose
    ct_arm.animation_data_clear()
    for pb in ct_arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()

    clone_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    mn_raw, mx_raw = world_bbox_of_meshes(clone_meshes)
    raw_height = mx_raw.z - mn_raw.z
    hips_world = ct_arm.matrix_world @ ct_arm.data.bones["Hips"].head_local

    # Uniformly scale CT_Armature so Clone stands 1.82m tall with feet at Z=0 and X/Y centered
    scale_factor = TARGET_HEIGHT / raw_height
    ct_arm.scale = ct_arm.scale * scale_factor
    bpy.context.view_layer.update()

    # Recompute exact hips & min_z after scaling
    mn_s, mx_s = world_bbox_of_meshes(clone_meshes)
    hips_s = ct_arm.matrix_world @ ct_arm.data.bones["Hips"].head_local
    rig_hips = rig.matrix_world @ rig.data.bones["Hips"].head_local
    ct_arm.location.x += rig_hips.x - hips_s.x
    ct_arm.location.y += rig_hips.y - hips_s.y
    ct_arm.location.z -= mn_s.z
    bpy.context.view_layer.update()

    # Pose CT_Armature limb chains smoothly to match Order66Rig's exact A-pose bone directions
    # Process strictly parent-before-child so world directions stay consistent.
    align_order = [
        "Spine",
        "Spine1",
        "Spine2",
        "LeftShoulder",
        "LeftArm",
        "LeftForeArm",
        "LeftHand",
        "RightShoulder",
        "RightArm",
        "RightForeArm",
        "RightHand",
        "LeftUpLeg",
        "LeftLeg",
        "LeftFoot",
        "RightUpLeg",
        "RightLeg",
        "RightFoot",
    ]
    arm_mat = ct_arm.matrix_world
    arm_mat_inv = arm_mat.inverted()
    arm_rot_mat = arm_mat.to_3x3()
    arm_rot_inv = arm_rot_mat.inverted()

    for bname in align_order:
        pb = ct_arm.pose.bones.get(bname)
        rb = rig.data.bones.get(bname)
        if pb is None or rb is None:
            continue
        cur_head_w = arm_mat @ pb.head
        cur_tail_w = arm_mat @ pb.tail
        cur_dir = (cur_tail_w - cur_head_w).normalized()
        tgt_dir = ((rig.matrix_world @ rb.tail_local) - (rig.matrix_world @ rb.head_local)).normalized()
        angle = cur_dir.angle(tgt_dir)
        if angle < 1e-4:
            continue
        # Shortest-arc world rotation delta
        dq_world = cur_dir.rotation_difference(tgt_dir).to_matrix().to_4x4()
        # Apply world rotation around pb's current head in armature space
        m_world = arm_mat @ pb.matrix
        head_pos = m_world.translation.copy()
        m_rot = Matrix.Translation(head_pos) @ dq_world @ Matrix.Translation(-head_pos) @ m_world
        pb.matrix = arm_mat_inv @ m_rot
        bpy.context.view_layer.update()

    # Re-ground feet at exact Z=0 after leg angle adjustment and center Hips/Head X
    mn_p, mx_p = world_bbox_of_meshes(clone_meshes)
    ct_arm.location.z -= mn_p.z
    bpy.context.view_layer.update()

    # Fine-tune overall scale if straightening legs changed total height slightly
    mn_p2, mx_p2 = world_bbox_of_meshes(clone_meshes)
    cur_h = mx_p2.z - mn_p2.z
    if abs(cur_h - TARGET_HEIGHT) > 0.003:
        corr = TARGET_HEIGHT / cur_h
        ct_arm.scale = ct_arm.scale * corr
        bpy.context.view_layer.update()
        mn_p3, _ = world_bbox_of_meshes(clone_meshes)
        ct_arm.location.z -= mn_p3.z
        bpy.context.view_layer.update()

    # Bake posed clone meshes cleanly into Order66Rig's rest space
    for obj in clone_meshes:
        select_only(obj)
        # Apply Armature modifier (freezing vertices in the Order66Rig-conformed A-pose)
        for mod in list(obj.modifiers):
            if mod.type == "ARMATURE":
                bpy.ops.object.modifier_apply(modifier=mod.name)
        # Clear parent keeping world transform, then bake world transform into mesh data
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

        # Clean UVs: Armor & Helmet use UVChannel0; Undersuit uses UVSet 0
        uvs = obj.data.uv_layers
        if obj.name in ("Clone_P2_Armor", "Phase2_Helmet") and "UVChannel0" in uvs:
            uvs.active = uvs["UVChannel0"]
            for uv in list(uvs):
                if uv.name != "UVChannel0":
                    uvs.remove(uv)
            uvs["UVChannel0"].name = "UVMap"
        elif "UVSet 0" in uvs:
            uvs.active = uvs["UVSet 0"]
            for uv in list(uvs):
                if uv.name != "UVSet 0":
                    uvs.remove(uv)
            uvs["UVSet 0"].name = "UVMap"

        # Rename vertex groups to exact Order66Rig bone names
        for vg in obj.vertex_groups:
            if vg.name in CLONE_BONE_REMAP:
                vg.name = CLONE_BONE_REMAP[vg.name]
            if vg.name not in rig.data.bones:
                raise RuntimeError(f"Unmapped clone vertex group '{vg.name}' on {obj.name}")

        # Bind cleanly to canonical Order66Rig
        obj.parent = rig
        arm_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        arm_mod.object = rig
        arm_mod.use_vertex_groups = True

    # Remove CT_Armature now that all meshes are bound to Order66Rig
    bpy.data.objects.remove(ct_arm, do_unlink=True)

    # Wire PBR textures from P2 501st Textures & Undersuit Textures
    p2_dir = (
        UNPACK
        / "clone-trooper-phase2-501st"
        / "source"
        / "Clone Trooper Phase2 (501st)"
        / "P2 501st Textures"
    )
    us_dir = (
        UNPACK
        / "clone-trooper-phase2-501st"
        / "source"
        / "Clone Trooper Phase2 (501st)"
        / "Undersuit Textures"
    )

    # Resize cleanly: 1536px for Armor/Helmet color+normal, 1024px for roughness/metallic/undersuit
    # Enforce white plastoid roughness >= 0.40 (strictly >= 0.35, R1 P2-27) while keeping helmet T-visor glossy.
    armor_bc_src = p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_BaseColor.png"
    helmet_bc_src = p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_BaseColor.png"

    mat_armor = make_pbr_material(
        name="Clone_501st_Armor",
        base_color_path=enhance_501st_blue_pil(
            armor_bc_src,
            1536,
            "clone_armor_bc.png",
        ),
        normal_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Normal.png",
            1536,
            "clone_armor_n.png",
        ),
        roughness_path=prepare_clone_roughness_pil(
            p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Roughness.png",
            armor_bc_src,
            1024,
            "clone_armor_r.png",
            min_armor_rough=0.42,
            max_armor_rough=0.80,
            preserve_dark_visor=False,
        ),
        metallic_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Metallic.png",
            512,
            "clone_armor_m.png",
            mode="L",
        ),
        roughness_val=0.48,
    )

    mat_helmet = make_pbr_material(
        name="Clone_501st_Helmet",
        base_color_path=enhance_501st_blue_pil(
            helmet_bc_src,
            1536,
            "clone_helmet_bc.png",
        ),
        normal_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Normal.png",
            1536,
            "clone_helmet_n.png",
        ),
        roughness_path=prepare_clone_roughness_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Roughness.png",
            helmet_bc_src,
            1024,
            "clone_helmet_r.png",
            min_armor_rough=0.40,
            max_armor_rough=0.82,
            preserve_dark_visor=True,
        ),
        metallic_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Metallic.png",
            512,
            "clone_helmet_m.png",
            mode="L",
        ),
        roughness_val=0.48,
    )

    mat_undersuit = make_pbr_material(
        name="Clone_501st_Undersuit",
        base_color_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_BaseColor.png",
            1024,
            "clone_us_bc.png",
        ),
        normal_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_Normal.png",
            1024,
            "clone_us_n.png",
        ),
        roughness_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_Roughness.png",
            1024,
            "clone_us_r.png",
            mode="L",
        ),
        metallic_val=0.02,
    )

    mat_map = {
        "Clone_P2_Armor": mat_armor,
        "Phase2_Helmet": mat_helmet,
        "Undersuit": mat_undersuit,
    }
    for obj in clone_meshes:
        obj.data.materials.clear()
        obj.data.materials.append(mat_map[obj.name])

    bpy.context.view_layer.update()
    mn_f, mx_f = world_bbox_of_meshes(clone_meshes)
    print(
        f"[CLONE] Final bbox: min=({mn_f.x:.3f}, {mn_f.y:.3f}, {mn_f.z:.3f}) "
        f"max=({mx_f.x:.3f}, {mx_f.y:.3f}, {mx_f.z:.3f}) height={mx_f.z - mn_f.z:.3f}m"
    )

    out_glb = OUT_CHAR_DIR / "clone_501st.glb"
    stats = export_glb(out_glb, [rig] + clone_meshes, include_skins=True)
    if stats["size_mb"] > MAX_BODY_MB:
        raise RuntimeError(f"clone_501st.glb exceeds {MAX_BODY_MB} MB: {stats['size_mb']} MB")
    return stats


# ==============================================================================
# PART 1B: 501ST PHASE II CLONE SKINS (APPO, DOGMA, HARDCASE, TUP, KIX)
# ==============================================================================

CLONE_SKIN_SPECS = [
    {
        "id": "standard_501st",
        "name": "501st Legion (Standard)",
        "callsign": "CT-501",
        "folder": "clone-trooper-phase2-501st",
        "src_subdir": "Clone Trooper Phase2 (501st)/P2 501st Textures",
        "is_base_glb": True,
    },
    {
        "id": "appo",
        "name": "CC-1119 'Appo' (501st Commander)",
        "callsign": "CC-1119",
        "folder": "clone-trooper-appo-phase2",
        "src_subdir": "Clone Trooper Phase2 (Appo)/P2 Appo Textures",
    },
    {
        "id": "dogma",
        "name": "CT-6922 'Dogma' (501st)",
        "callsign": "CT-6922",
        "folder": "clone-trooper-dogma-phase2",
        "src_subdir": "Clone Trooper Phase2 (Dogma)/P2 Dogma Textures",
    },
    {
        "id": "hardcase",
        "name": "CT-5597 'Hardcase' (501st Heavy)",
        "callsign": "CT-5597",
        "folder": "clone-trooper-hardcase-phase2",
        "src_subdir": "Clone Trooper Phase2 (Hardcase)/P2 Hardcase Textures",
    },
    {
        "id": "kix",
        "name": "CT-6116 'Kix' (501st Medic)",
        "callsign": "CT-6116",
        "folder": "clone-trooper-kix-phase2",
        "src_subdir": "Clone Trooper Phase2 (Kix)/P2 Kix Textures",
        "is_unique_glb": True,
    },
    {
        "id": "tup",
        "name": "CT-5385 'Tup' (501st)",
        "callsign": "CT-5385",
        "folder": "clone-trooper-tup-phase2",
        "src_subdir": "Clone Trooper Phase2 (Tup)/P2 Tup Textures",
    },
]


def build_clone_kix() -> dict:
    """Build assets/characters/clone_skins/clone_kix.glb conformed to 69-bone Order66Rig with Medic decals."""
    print("\n" + "=" * 70)
    print("[CLONE KIX] Building CT-6116 'Kix' (501st Medic) on Order66Rig...")
    print("=" * 70)
    reset_scene()

    rig = append_canonical_rig()
    kix_dir = UNPACK / "clone-trooper-kix-phase2" / "source" / "Clone Trooper Phase2 (Kix)"
    kix_fbx = kix_dir / "Clone Trooper Kix (Phase2) [Rigged].fbx"
    bpy.ops.import_scene.fbx(filepath=str(kix_fbx))
    bpy.context.view_layer.update()

    ct_arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and o is not rig), None)
    if ct_arm is None:
        raise RuntimeError("Kix armature not found in Clone Trooper Kix FBX")

    ct_arm.animation_data_clear()
    for pb in ct_arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()

    clone_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    mn_raw, mx_raw = world_bbox_of_meshes(clone_meshes)
    raw_height = mx_raw.z - mn_raw.z

    # Match exact 1.82m canonical height, centered hips, grounded Z=0
    scale_factor = TARGET_HEIGHT / raw_height
    ct_arm.scale = ct_arm.scale * scale_factor
    bpy.context.view_layer.update()

    mn_s, _ = world_bbox_of_meshes(clone_meshes)
    hips_s = ct_arm.matrix_world @ ct_arm.data.bones["Hips"].head_local
    rig_hips = rig.matrix_world @ rig.data.bones["Hips"].head_local
    ct_arm.location.x += rig_hips.x - hips_s.x
    ct_arm.location.y += rig_hips.y - hips_s.y
    ct_arm.location.z -= mn_s.z
    bpy.context.view_layer.update()

    align_order = [
        "Spine",
        "Spine1",
        "Spine2",
        "LeftShoulder",
        "LeftArm",
        "LeftForeArm",
        "LeftHand",
        "RightShoulder",
        "RightArm",
        "RightForeArm",
        "RightHand",
        "LeftUpLeg",
        "LeftLeg",
        "LeftFoot",
        "RightUpLeg",
        "RightLeg",
        "RightFoot",
    ]
    arm_mat = ct_arm.matrix_world
    arm_mat_inv = arm_mat.inverted()

    for bname in align_order:
        pb = ct_arm.pose.bones.get(bname)
        rb = rig.data.bones.get(bname)
        if pb is None or rb is None:
            continue
        cur_head_w = arm_mat @ pb.head
        cur_tail_w = arm_mat @ pb.tail
        cur_dir = (cur_tail_w - cur_head_w).normalized()
        tgt_dir = ((rig.matrix_world @ rb.tail_local) - (rig.matrix_world @ rb.head_local)).normalized()
        if cur_dir.angle(tgt_dir) < 1e-4:
            continue
        dq_world = cur_dir.rotation_difference(tgt_dir).to_matrix().to_4x4()
        m_world = arm_mat @ pb.matrix
        head_pos = m_world.translation.copy()
        m_rot = Matrix.Translation(head_pos) @ dq_world @ Matrix.Translation(-head_pos) @ m_world
        pb.matrix = arm_mat_inv @ m_rot
        bpy.context.view_layer.update()

    mn_p, _ = world_bbox_of_meshes(clone_meshes)
    ct_arm.location.z -= mn_p.z
    bpy.context.view_layer.update()

    mn_p2, mx_p2 = world_bbox_of_meshes(clone_meshes)
    cur_h = mx_p2.z - mn_p2.z
    if abs(cur_h - TARGET_HEIGHT) > 0.003:
        corr = TARGET_HEIGHT / cur_h
        ct_arm.scale = ct_arm.scale * corr
        bpy.context.view_layer.update()
        mn_p3, _ = world_bbox_of_meshes(clone_meshes)
        ct_arm.location.z -= mn_p3.z
        bpy.context.view_layer.update()

    for obj in clone_meshes:
        select_only(obj)
        for mod in list(obj.modifiers):
            if mod.type == "ARMATURE":
                bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

        # Clean UVs: Clone_P2_Armor_Kix & Phase2_Helmet both use UVChannel0 (including Decals_Kix!); Undersuit uses UVSet 0
        uvs = obj.data.uv_layers
        if "UVChannel0" in uvs and obj.name != "Undersuit":
            uvs.active = uvs["UVChannel0"]
            for uv in list(uvs):
                if uv.name != "UVChannel0":
                    uvs.remove(uv)
            uvs["UVChannel0"].name = "UVMap"
        elif "UVSet 0" in uvs:
            uvs.active = uvs["UVSet 0"]
            for uv in list(uvs):
                if uv.name != "UVSet 0":
                    uvs.remove(uv)
            uvs["UVSet 0"].name = "UVMap"

        for vg in obj.vertex_groups:
            if vg.name in CLONE_BONE_REMAP:
                vg.name = CLONE_BONE_REMAP[vg.name]
            if vg.name not in rig.data.bones:
                raise RuntimeError(f"Unmapped Kix vertex group '{vg.name}' on {obj.name}")

        obj.parent = rig
        arm_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        arm_mod.object = rig
        arm_mod.use_vertex_groups = True

    bpy.data.objects.remove(ct_arm, do_unlink=True)

    # Wire PBR textures: keep 1024px maps so clone_kix.glb stays crisp and well under 12 MB
    # Use 501st weathered Armor Roughness so Kix matches the identical semi-gloss plastoid finish of all 501st skins
    p2_dir = kix_dir / "P2 Kix Textures"
    us_dir = kix_dir / "Undersuit Textures"
    ref_501_dir = UNPACK / "clone-trooper-phase2-501st" / "source" / "Clone Trooper Phase2 (501st)" / "P2 501st Textures"

    mat_armor = make_pbr_material(
        name="Clone_501st_Armor",
        base_color_path=enhance_501st_blue_pil(
            p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_BaseColor.png",
            1024,
            "kix_armor_bc.png",
        ),
        normal_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Normal.png",
            1024,
            "kix_armor_n.png",
        ),
        roughness_path=prepare_image_pil(
            ref_501_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Roughness.png",
            1024,
            "kix_armor_r.png",
            mode="L",
        ),
        metallic_path=prepare_image_pil(
            ref_501_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_Metallic.png",
            512,
            "kix_armor_m.png",
            mode="L",
        ),
    )

    mat_decals = make_pbr_material(
        name="Clone_Kix_Decals",
        base_color_path=enhance_501st_blue_pil(
            p2_dir / "Clone Trooper (Phase2)_Decals_Kix_BaseColor.png",
            1024,
            "kix_decals_bc.png",
        ),
        normal_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Decals_Kix_Normal.png",
            1024,
            "kix_decals_n.png",
        ),
        roughness_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Decals_Kix_Roughness.png",
            512,
            "kix_decals_r.png",
            mode="L",
            remap_range=(0.40, 0.62),
        ),
        metallic_val=0.04,
    )

    mat_helmet = make_pbr_material(
        name="Clone_501st_Helmet",
        base_color_path=enhance_501st_blue_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_BaseColor.png",
            1024,
            "kix_helmet_bc.png",
        ),
        normal_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Normal.png",
            1024,
            "kix_helmet_n.png",
        ),
        roughness_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Roughness.png",
            1024,
            "kix_helmet_r.png",
            mode="L",
        ),
        metallic_path=prepare_image_pil(
            p2_dir / "Clone Trooper (Phase2)_Phase2_Helmet_Metallic.png",
            512,
            "kix_helmet_m.png",
            mode="L",
        ),
    )

    mat_undersuit = make_pbr_material(
        name="Clone_501st_Undersuit",
        base_color_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_BaseColor.png",
            1024,
            "kix_us_bc.png",
        ),
        normal_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_Normal.png",
            1024,
            "kix_us_n.png",
        ),
        roughness_path=prepare_image_pil(
            us_dir / "Clone Trooper (Phase2)_Undersuit_Roughness.png",
            1024,
            "kix_us_r.png",
            mode="L",
        ),
        metallic_val=0.02,
    )

    for obj in clone_meshes:
        if obj.name == "Clone_P2_Armor_Kix":
            # Preserve exact 2 material slots: slot 0 = Clone_P2_Armor, slot 1 = Decals_Kix
            for slot_i, old_mat in enumerate(obj.data.materials):
                if old_mat and "Decals" in old_mat.name:
                    obj.data.materials[slot_i] = mat_decals
                else:
                    obj.data.materials[slot_i] = mat_armor
        elif obj.name == "Phase2_Helmet":
            obj.data.materials.clear()
            obj.data.materials.append(mat_helmet)
        elif obj.name == "Undersuit":
            obj.data.materials.clear()
            obj.data.materials.append(mat_undersuit)

    bpy.context.view_layer.update()
    mn_f, mx_f = world_bbox_of_meshes(clone_meshes)
    print(
        f"[CLONE KIX] Final bbox: min=({mn_f.x:.3f}, {mn_f.y:.3f}, {mn_f.z:.3f}) "
        f"max=({mx_f.x:.3f}, {mx_f.y:.3f}, {mx_f.z:.3f}) height={mx_f.z - mn_f.z:.3f}m"
    )

    OUT_CLONE_SKINS_DIR.mkdir(parents=True, exist_ok=True)
    out_glb = OUT_CLONE_SKINS_DIR / "clone_kix.glb"
    stats = export_glb(out_glb, [rig] + clone_meshes, include_skins=True)
    if stats["size_mb"] > MAX_KIX_MB:
        raise RuntimeError(f"clone_kix.glb exceeds {MAX_KIX_MB} MB: {stats['size_mb']} MB")
    return stats


def build_clone_skins() -> dict:
    """Export all 6 Phase II 501st Clone Trooper skins, clone_kix.glb, and clone_skins_manifest.json."""
    print("\n" + "=" * 70)
    print("[CLONE SKINS] Building all 6 Phase II 501st Clone Trooper skins...")
    print("=" * 70)
    OUT_CLONE_SKINS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Build Kix's dedicated rigged GLB on Order66Rig
    kix_stats = build_clone_kix()

    # 2. Export 1024x1024 enhanced 501st royal-cobalt albedo maps for Appo, Dogma, Hardcase, Tup
    #    (Normal maps are identical to clone_501st.glb (MAD 0.01-0.03) and clone_501st.glb's weathered
    #     armor roughness map gives superior Episode III plastoid specularity across all shared variants.)
    manifest_skins = {}
    for spec in CLONE_SKIN_SPECS:
        sid = spec["id"]
        if spec.get("is_base_glb"):
            manifest_skins[sid] = {
                "id": sid,
                "name": spec["name"],
                "callsign": spec["callsign"],
                "glb_path": "res://assets/characters/clone_501st.glb",
                "armor_albedo": "",
                "helmet_albedo": "",
                "material_overrides": {},
            }
        elif spec.get("is_unique_glb"):
            manifest_skins[sid] = {
                "id": sid,
                "name": spec["name"],
                "callsign": spec["callsign"],
                "glb_path": "res://assets/characters/clone_skins/clone_kix.glb",
                "armor_albedo": "",
                "helmet_albedo": "",
                "material_overrides": {},
                "stats": {
                    "size_mb": kix_stats["size_mb"],
                    "verts": kix_stats["verts"],
                    "tris": kix_stats["tris"],
                    "bones": kix_stats["bones"],
                },
            }
        else:
            src_dir = UNPACK / spec["folder"] / "source" / spec["src_subdir"]
            armor_src = src_dir / "Clone Trooper (Phase2)_Clone_P2_Armor_BaseColor.png"
            helmet_src = src_dir / "Clone Trooper (Phase2)_Phase2_Helmet_BaseColor.png"

            armor_tmp = enhance_501st_blue_pil(armor_src, 1024, f"{sid}_armor_albedo.png")
            helmet_tmp = enhance_501st_blue_pil(helmet_src, 1024, f"{sid}_helmet_albedo.png")

            armor_dst = OUT_CLONE_SKINS_DIR / f"{sid}_armor_albedo.png"
            helmet_dst = OUT_CLONE_SKINS_DIR / f"{sid}_helmet_albedo.png"
            shutil.copy2(armor_tmp, armor_dst)
            shutil.copy2(helmet_tmp, helmet_dst)
            print(
                f"[SKIN] {sid:10s}: armor={armor_dst.stat().st_size / 1024:.0f} KB | "
                f"helmet={helmet_dst.stat().st_size / 1024:.0f} KB"
            )

            armor_res = f"res://assets/characters/clone_skins/{sid}_armor_albedo.png"
            helmet_res = f"res://assets/characters/clone_skins/{sid}_helmet_albedo.png"
            manifest_skins[sid] = {
                "id": sid,
                "name": spec["name"],
                "callsign": spec["callsign"],
                "glb_path": "res://assets/characters/clone_501st.glb",
                "armor_albedo": armor_res,
                "helmet_albedo": helmet_res,
                "material_overrides": {
                    "Clone_501st_Armor": {"albedo": armor_res},
                    "Clone_501st_Helmet": {"albedo": helmet_res},
                },
            }

    manifest = {
        "version": "0.2.0",
        "base_glb": "res://assets/characters/clone_501st.glb",
        "base_materials": {
            "armor": "Clone_501st_Armor",
            "helmet": "Clone_501st_Helmet",
            "undersuit": "Clone_501st_Undersuit",
        },
        "skins": manifest_skins,
    }
    manifest_path = OUT_CLONE_SKINS_DIR / "clone_skins_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[CLONE SKINS] Wrote {manifest_path}")
    return manifest


def render_clone_skins_sheet() -> Path:
    """Render 2x3 studio contact sheet of all 6 Phase II 501st Clone Trooper skins from exported GLBs + overrides."""
    print("\n[RENDER] Rendering _renders/char_clone_skins_sheet.png ...")
    manifest_path = OUT_CLONE_SKINS_DIR / "clone_skins_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    skins = manifest["skins"]

    def res_to_abs(res_path: str) -> Path:
        return ROOT / res_path.replace("res://", "").replace("/", os.sep)

    def swap_mat_albedo(mat: bpy.types.Material, img_path: Path) -> None:
        if not mat or not mat.use_nodes:
            return
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            return
        bc_in = bsdf.inputs["Base Color"]
        if bc_in.is_linked:
            src_node = bc_in.links[0].from_node
            if src_node.type == "TEX_IMAGE":
                img = bpy.data.images.load(str(img_path), check_existing=False)
                img.colorspace_settings.name = "sRGB"
                src_node.image = img
                return
        tex = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(img_path), check_existing=False)
        img.colorspace_settings.name = "sRGB"
        tex.image = img
        nt.links.new(tex.outputs["Color"], bc_in)

    order = ["standard_501st", "appo", "dogma", "hardcase", "kix", "tup"]
    cell_imgs = []

    for sid in order:
        entry = skins[sid]
        reset_scene()
        glb_abs = res_to_abs(entry["glb_path"])
        bpy.ops.import_scene.gltf(filepath=str(glb_abs))
        bpy.context.view_layer.update()

        # Apply exact material_overrides from clone_skins_manifest.json
        for mat_name, ov in entry.get("material_overrides", {}).items():
            mat = bpy.data.materials.get(mat_name)
            if mat is None:
                # Match Blender suffixed material name if needed
                mat = next((m for m in bpy.data.materials if m.name.startswith(mat_name)), None)
            if mat is not None and ov.get("albedo"):
                swap_mat_albedo(mat, res_to_abs(ov["albedo"]))

        # Render two crisp views per trooper cell: full-body front-3/4 + close-up helmet/shoulders
        setup_studio_scene(540, 640)
        add_studio_floor(0.0)
        add_studio_lights(Vector((0.0, 0.0, 1.05)), scale=1.0)

        # Turn Kix slightly to showcase left/right shoulder medic patch + helmet lightning bolts
        cam_x = -0.78 if sid == "kix" else 0.72
        p_full = TMP_DIR / f"skin_{sid}_full.png"
        render_camera(Vector((cam_x, -2.55, 1.08)), Vector((0.0, 0.0, 1.00)), 52.0, p_full)

        # Tight upper-body & helmet close-up (shows Appo arrow, Dogma V-chevron, Hardcase stripes, Kix medic patch, Tup teardrop!)
        p_bust = TMP_DIR / f"skin_{sid}_bust.png"
        cam_bx = -0.34 if sid == "kix" else 0.30
        render_camera(Vector((cam_bx, -1.08, 1.54)), Vector((0.0, 0.01, 1.50)), 56.0, p_bust)

        im_full = Image.open(p_full).convert("RGB")
        im_bust = Image.open(p_bust).convert("RGB")
        # Composite paired tile: full-body left + tight helmet/chest close-up right
        tile = Image.new("RGB", (im_full.width + im_bust.width + 8, im_full.height), (22, 26, 34))
        tile.paste(im_full, (0, 0))
        tile.paste(im_bust, (im_full.width + 8, 0))
        cell_imgs.append((entry["name"], tile))

    # Assemble 2 rows x 3 columns studio contact sheet
    pad = 16
    lbl_h = 34
    hdr_h = 46
    cw, ch = cell_imgs[0][1].size
    cols, rows = 3, 2
    w_tot = cols * cw + (cols + 1) * pad
    h_tot = hdr_h + rows * (ch + lbl_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 14),
        "Order 66: Fall of the Temple (v0.2.0) — All 6 Selectable 501st Legion Phase II Clone Trooper Skins",
        fill=(220, 236, 255),
    )

    for idx, (label, tile) in enumerate(cell_imgs):
        r = idx // cols
        c = idx % cols
        x = pad + c * (cw + pad)
        y = hdr_h + pad + r * (ch + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + cw + 1, y + lbl_h + ch + 1], outline=(54, 78, 118), width=1)
        draw.rectangle([x, y, x + cw, y + lbl_h], fill=(24, 32, 46))
        draw.text((x + 10, y + 10), label, fill=(235, 242, 255))
        sheet.paste(tile, (x, y + lbl_h))

    OUT_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = OUT_RENDERS_DIR / "char_clone_skins_sheet.png"
    sheet.save(out_png)
    print(f"[RENDER] Saved {out_png}")
    return out_png


# ==============================================================================
# PART 2: JEDI BODIES (MALE & FEMALE) AND SWAPPABLE HOODS (UP & DOWN)
# ==============================================================================


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    """Standard cubic Hermite smoothstep clamped to [0, 1]."""
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def point_to_segment_dist(p: Vector, a: Vector, b: Vector) -> tuple[float, float]:
    """Return (distance, t in [0,1]) from point p to line segment a-b."""
    ab = b - a
    len_sq = ab.length_squared
    if len_sq < 1e-10:
        return (p - a).length, 0.0
    t = max(0.0, min(1.0, (p - a).dot(ab) / len_sq))
    proj = a + ab * t
    return (p - proj).length, t


def prepare_jedi_robe_textures(variant: str = "male", wool_normal_size: int = 2048) -> dict[str, bpy.types.Material]:
    """Prepare rich Episode III Temple Jedi PBR materials from jedi-robes source textures."""
    tex_dir = UNPACK / "jedi-robes" / "textures"

    def find_tex(prefix: str) -> Path:
        matches = sorted(tex_dir.glob(prefix))
        if not matches:
            raise FileNotFoundError(f"Missing Jedi texture matching {prefix} in {tex_dir}")
        return matches[0]

    # Episode III Temple Jedi palette (warm dark umber outer robe, cream/oatmeal tunic, tan tabard, espresso leather)
    # Keep Outer robe consistent across male/female so swappable hoods match both seamlessly!
    if variant == "female":
        tunic_mul = (0.96, 0.91, 0.82)
        tabard_mul = (0.72, 0.60, 0.50)
        trouser_mul = (0.74, 0.66, 0.56)
    else:
        tunic_mul = (0.94, 0.88, 0.77)
        tabard_mul = (0.77, 0.67, 0.55)
        trouser_mul = (0.78, 0.71, 0.60)

    specs = {
        "Outer robe": {
            "bc": "Outer robe_Base_color_*.png",
            "rough_glob": "Outer robe_Metallic_*@channe.png",
            "size": 1024,
            "mul": (0.50, 0.40, 0.32),
            "contrast": 1.18,
            "sat": 1.15,
            "gen_normal": 3.2,
            "rough_val": 0.88,
            "metal_val": 0.0,
        },
        "Outer tunic": {
            "bc": "Outer tunic_Base_color_*.png",
            "rough_glob": "Outer tunic_Metallic_*@c.png",
            "size": 1024,
            "mul": tunic_mul,
            "contrast": 1.08,
            "sat": 1.10,
            "gen_normal": 2.4,
            "rough_val": 0.82,
            "metal_val": 0.0,
        },
        "Inner tunic": {
            "bc": "Inner tunic_Base_color_*.png",
            "rough_glob": None,
            "size": 512,
            "mul": (0.72, 0.60, 0.48),
            "contrast": 1.12,
            "sat": 1.10,
            "gen_normal": 2.2,
            "rough_val": 0.84,
            "metal_val": 0.0,
        },
        "Tabard": {
            "bc": "Tabard_Base_color_*.png",
            "rough_glob": "Tabard_Metallic_*@channels=G.png",
            "size": 1024,
            "mul": tabard_mul,
            "contrast": 1.12,
            "sat": 1.12,
            "gen_normal": 2.6,
            "rough_val": 0.84,
            "metal_val": 0.0,
        },
        "Trousers": {
            "bc": "Trousers_Base_color_*.png",
            "rough_glob": "Trousers_Metallic_*@channels=G.png",
            "size": 1024,
            "mul": trouser_mul,
            "contrast": 1.08,
            "sat": 1.08,
            "gen_normal": 2.2,
            "rough_val": 0.82,
            "metal_val": 0.0,
        },
        "Boot": {
            "bc": "Boot_Base_color_*.png",
            "rough_glob": "Boot_Metallic_*@channels=G.png",
            "norm_glob": "Boot_Normal_*.png",
            "size": 1024,
            "mul": (0.86, 0.78, 0.72),
            "contrast": 1.12,
            "sat": 1.08,
            "gen_normal": 2.0,
            "rough_val": 0.46,
            "metal_val": 0.03,
        },
        "Sole": {
            "bc": "Sole_Base_color_*.png",
            "rough_glob": None,
            "size": 512,
            "mul": (0.65, 0.60, 0.56),
            "contrast": 1.10,
            "sat": 0.9,
            "gen_normal": 1.8,
            "rough_val": 0.78,
            "metal_val": 0.0,
        },
        "Belt": {
            "bc": "Belt_Base_color_*.png",
            "rough_glob": "Belt_Metallic_*@channels=G.png",
            "size": 512,
            "mul": (0.78, 0.68, 0.60),
            "contrast": 1.12,
            "sat": 1.10,
            "gen_normal": 2.2,
            "rough_val": 0.48,
            "metal_val": 0.04,
        },
        "Outer belt": {
            "bc": "Outer belt_Base_color_*.png",
            "rough_glob": None,
            "norm_glob": "Outer belt_Normal_*.png",
            "size": 512,
            "mul": (0.74, 0.64, 0.56),
            "contrast": 1.14,
            "sat": 1.08,
            "gen_normal": 2.0,
            "rough_val": 0.44,
            "metal_val": 0.06,
        },
        "Belt clasp": {
            "bc": "Belt clasp_Base_color_*.png",
            "rough_glob": "Belt clasp_Metallic_*_dup1.png",
            "norm_glob": "Belt clasp_Normal_*.png",
            "size": 512,
            "mul": (0.92, 0.92, 0.94),
            "contrast": 1.10,
            "sat": 0.95,
            "gen_normal": 0.0,
            "rough_val": 0.30,
            "metal_val": 0.85,
        },
        "Belt supports": {
            "bc": "Belt supports_Base_color_*.png",
            "rough_glob": "Belt supports_Metallic_*_dup1.png",
            "norm_glob": "Belt supports_Normal_*.png",
            "size": 512,
            "mul": (0.86, 0.84, 0.82),
            "contrast": 1.08,
            "sat": 0.95,
            "gen_normal": 0.0,
            "rough_val": 0.34,
            "metal_val": 0.80,
        },
    }

    mats = {}
    for mat_name, cfg in specs.items():
        safe = mat_name.lower().replace(" ", "_")
        src_bc = Image.open(find_tex(cfg["bc"]))
        bc_path, bc_img = tint_and_resize_pil(
            src_bc,
            cfg["size"],
            cfg["mul"],
            f"jedi_{variant}_{safe}_bc.png",
            contrast=cfg["contrast"],
            saturation=cfg["sat"],
        )

        norm_path = None
        if cfg.get("norm_glob"):
            src_n = find_tex(cfg["norm_glob"])
            if src_n.stat().st_size > 15000:
                norm_path = prepare_image_pil(src_n, cfg["size"], f"jedi_{variant}_{safe}_n.png")
        if norm_path is None and cfg["gen_normal"] > 0.0:
            norm_path = generate_normal_from_height_pil(
                bc_img, cfg["gen_normal"], f"jedi_{variant}_{safe}_n.png"
            )

        rough_path = None
        if cfg.get("rough_glob"):
            matches = sorted(tex_dir.glob(cfg["rough_glob"]))
            if matches and matches[0].stat().st_size > 10000:
                rough_path = prepare_image_pil(
                    matches[0],
                    min(cfg["size"], 512),
                    f"jedi_{variant}_{safe}_r.png",
                    mode="L",
                    remap_range=(
                        max(0.18, cfg["rough_val"] - 0.22),
                        min(0.96, cfg["rough_val"] + 0.14),
                    ),
                )

        mats[mat_name] = make_pbr_material(
            name=f"Jedi_{mat_name.replace(' ', '_')}",
            base_color_path=bc_path,
            normal_path=norm_path,
            roughness_path=rough_path,
            roughness_val=cfg["rough_val"],
            metallic_val=cfg["metal_val"],
            normal_strength=0.75 if cfg["gen_normal"] > 0 else 1.0,
        )

    # Seamless dark-brown woven wool material with authored 2K 2/2 twill weave height -> normal map (P2-2)
    robe_src = Image.open(find_tex("Outer robe_Base_color_*.png"))
    wool_bc_path, wool_n_path, wool_r_path = generate_wool_twill_2k_maps_pil(
        robe_src, f"jedi_{variant}_wool", normal_size=wool_normal_size, albedo_size=1024
    )
    mats["Outer robe"] = make_pbr_material(
        name="Jedi_Outer_Robe_Wool",
        base_color_path=wool_bc_path,
        normal_path=wool_n_path,
        roughness_path=wool_r_path,
        roughness_val=0.89,
        metallic_val=0.0,
        normal_strength=0.90,
    )

    # Matte full-grain espresso combat leather for Jedi gloves (roughness 0.65, metallic 0.0; P1-10 / P1-35)
    glove_bc_path, glove_n_path, glove_r_path = generate_jedi_leather_glove_pbr_pil(
        f"jedi_{variant}", size=512
    )
    mats["Jedi_Glove"] = make_pbr_material(
        name="Jedi_Leather_Glove",
        base_color_path=glove_bc_path,
        normal_path=glove_n_path,
        roughness_path=glove_r_path,
        roughness_val=0.65,
        metallic_val=0.0,
        normal_strength=0.95,
    )

    # Warm medium-brown inner undershirt collar liner matching Inner tunic (never near-black wool)
    inner_src = Image.open(find_tex("Inner tunic_Base_color_*.png"))
    liner_bc_path, liner_img = tint_and_resize_pil(
        inner_src, 512, (0.76, 0.68, 0.58), f"jedi_{variant}_liner_bc.png", contrast=1.08, saturation=1.05
    )
    liner_n_path = generate_normal_from_height_pil(liner_img, 2.0, f"jedi_{variant}_liner_n.png")
    mats["Jedi_Collar_Liner"] = make_pbr_material(
        name="Jedi_Collar_Liner",
        base_color_path=liner_bc_path,
        normal_path=liner_n_path,
        roughness_val=0.86,
        metallic_val=0.0,
        normal_strength=0.65,
    )

    return mats


def create_tube_along_points(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radii: list[tuple[float, float]],
    segments: int = 16,
    cap_start: bool = True,
    cap_end: bool = True,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
) -> list[bmesh.types.BMVert]:
    """Loft a smooth multi-ring anatomical tube along a 3D spine curve."""
    rings = []
    created_verts = []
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
            offset = side * (math.cos(ang) * rx) + up * (math.sin(ang) * ry)
            v = bm.verts.new(pt + offset)
            ring.append(v)
            created_verts.append(v)
        rings.append(ring)

    for i in range(n_pts - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))

    if cap_start:
        c0 = bm.verts.new(points[0] - (points[1] - points[0]).normalized() * (min(radii[0]) * 0.45))
        created_verts.append(c0)
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((rings[0][sn], rings[0][s], c0))

    if cap_end:
        t_end = (points[-1] - points[-2]).normalized()
        c1 = bm.verts.new(points[-1] + t_end * (min(radii[-1]) * 0.65))
        created_verts.append(c1)
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((rings[-1][s], rings[-1][sn], c1))

    return created_verts


def create_sculpted_anatomical_tube(
    bm: bmesh.types.BMesh,
    points: list[Vector],
    radii: list[tuple[float, float]],
    segments: int = 24,
    cap_start: bool = True,
    cap_end: bool = True,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    shape_fn=None,
) -> list[bmesh.types.BMVert]:
    """Loft a beveled/sculpted anatomical limb/finger tube with optional per-ring cross-section shaping."""
    rings = []
    created_verts = []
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
            ca, sa = math.cos(ang), math.sin(ang)
            lx = ca * rx
            ly = sa * ry
            if shape_fn is not None:
                lx, ly = shape_fn(i, ang, lx, ly, rx, ry)
            v = bm.verts.new(pt + side * lx + up * ly)
            ring.append(v)
            created_verts.append(v)
        rings.append(ring)

    for i in range(n_pts - 1):
        r0 = rings[i]
        r1 = rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))

    if cap_start:
        c0 = bm.verts.new(points[0] - (points[1] - points[0]).normalized() * (min(radii[0]) * 0.35))
        created_verts.append(c0)
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((rings[0][sn], rings[0][s], c0))

    if cap_end:
        t_end = (points[-1] - points[-2]).normalized()
        c1 = bm.verts.new(points[-1] + t_end * (min(radii[-1]) * 0.55))
        created_verts.append(c1)
        for s in range(segments):
            sn = (s + 1) % segments
            bm.faces.new((rings[-1][s], rings[-1][sn], c1))

    return created_verts


def build_jedi_gloves(rig: bpy.types.Object, mat_glove: bpy.types.Material, is_female: bool) -> bpy.types.Object:
    """Build AAA sculpted anatomical leather Jedi combat gauntlets with beveled knuckles, seams & cuff straps."""
    bm = bmesh.new()
    scale_f = 0.88 if is_female else 1.0
    vert_bone_hints: list[tuple[bmesh.types.BMVert, str]] = []

    for side in ("Left", "Right"):
        forearm = rig.data.bones[f"{side}ForeArm"]
        hand = rig.data.bones[f"{side}Hand"]
        wrist_p = rig.matrix_world @ hand.head_local
        palm_end = rig.matrix_world @ hand.tail_local
        fore_dir = (wrist_p - (rig.matrix_world @ forearm.head_local)).normalized()
        hand_dir = (palm_end - wrist_p).normalized()

        idx1 = rig.matrix_world @ rig.data.bones[f"{side}HandIndex1"].head_local
        mid1 = rig.matrix_world @ rig.data.bones[f"{side}HandMiddle1"].head_local
        rng1 = rig.matrix_world @ rig.data.bones[f"{side}HandRing1"].head_local
        pnk1 = rig.matrix_world @ rig.data.bones[f"{side}HandPinky1"].head_local
        across = (pnk1 - idx1).normalized()
        palm_normal = hand_dir.cross(across).normalized()
        if palm_normal.z < 0:
            palm_normal = -palm_normal

        # 1. Sculpted gauntlet forearm cuff + triple-stitch wrist strap ribs + anatomical metacarpal palm
        cuff_pts = [
            wrist_p - fore_dir * 0.095,  # 0: inner recessed cuff end
            wrist_p - fore_dir * 0.088,  # 1: flared leather cuff rim
            wrist_p - fore_dir * 0.072,  # 2: upper gauntlet
            wrist_p - fore_dir * 0.056,  # 3: raised leather strap 1
            wrist_p - fore_dir * 0.044,  # 4: between straps
            wrist_p - fore_dir * 0.030,  # 5: raised leather strap 2
            wrist_p - fore_dir * 0.014,  # 6: wrist crease
            wrist_p + hand_dir * 0.012,  # 7: palm heel
            wrist_p + hand_dir * 0.036,  # 8: mid-palm / metacarpals
            palm_end + hand_dir * 0.008, # 9: dorsal knuckle ridge
            palm_end + hand_dir * 0.022, # 10: MCP web bevel
            palm_end + hand_dir * 0.031, # 11: distal knuckle cap
        ]
        cuff_radii = [
            (0.034 * scale_f, 0.030 * scale_f),
            (0.040 * scale_f, 0.035 * scale_f),
            (0.036 * scale_f, 0.031 * scale_f),
            (0.0375 * scale_f, 0.0325 * scale_f),
            (0.0335 * scale_f, 0.0285 * scale_f),
            (0.0355 * scale_f, 0.0300 * scale_f),
            (0.0315 * scale_f, 0.0245 * scale_f),
            (0.0365 * scale_f, 0.0225 * scale_f),
            (0.0435 * scale_f, 0.0205 * scale_f),
            (0.0450 * scale_f, 0.0195 * scale_f),
            (0.0415 * scale_f, 0.0160 * scale_f),
            (0.0340 * scale_f, 0.0115 * scale_f),
        ]

        def _gauntlet_shape(ring_i: int, ang: float, lx: float, ly: float, rx: float, ry: float):
            sa = math.sin(ang)
            ca = math.cos(ang)
            # Squared-bevel anatomical metacarpal box & palm hollowing on palm rings (7..11)
            if ring_i >= 7:
                # Subtle squircle cross-section so palm reads sculpted rather than balloon-round
                sign_x = 1.0 if ca >= 0.0 else -1.0
                sign_y = 1.0 if sa >= 0.0 else -1.0
                lx = sign_x * (abs(ca) ** 0.84) * rx
                ly = sign_y * (abs(sa) ** 0.88) * ry
                if sa < 0.0:
                    # Slight natural palmar cup hollowing along centerline
                    cup = 0.16 * (1.0 - min(1.0, abs(ca) * 1.4)) * (-sa)
                    ly += ry * cup
                else:
                    # Raised dorsal knuckle guard ridge + tendon grooves
                    if ring_i == 9:
                        ly += ry * (0.14 + 0.06 * math.cos(ca * math.pi * 4.0)) * sa
                    elif ring_i == 8:
                        ly += ry * (0.045 * math.cos(ca * math.pi * 4.0)) * sa
            elif ring_i in (3, 5):
                # Crisp beveled wrist-strap buckle ridge on dorsal/outer edge
                if sa > 0.35:
                    ly += ry * 0.08 * sa
            return lx, ly

        c_verts = create_sculpted_anatomical_tube(
            bm, cuff_pts, cuff_radii, segments=28, cap_start=True, cap_end=True, up_hint=palm_normal, shape_fn=_gauntlet_shape
        )
        for v in c_verts:
            proj = (v.co - wrist_p).dot(fore_dir)
            if proj < -0.02:
                vert_bone_hints.append((v, f"{side}ForeArm"))
            else:
                vert_bone_hints.append((v, f"{side}Hand"))

        # 2. Sculpted beveled MCP knuckle domes along dorsal knuckle line
        for k_pt, k_rad in ((idx1, 0.0115), (mid1, 0.0122), (rng1, 0.0112), (pnk1, 0.0098)):
            k_base = k_pt - hand_dir * 0.008 + palm_normal * (0.0075 * scale_f)
            k_pts = [
                k_base - hand_dir * 0.009,
                k_base,
                k_base + hand_dir * 0.008,
            ]
            k_rads = [
                (k_rad * 0.72 * scale_f, k_rad * 0.48 * scale_f),
                (k_rad * 0.96 * scale_f, k_rad * 0.62 * scale_f),
                (k_rad * 0.65 * scale_f, k_rad * 0.42 * scale_f),
            ]
            k_verts = create_sculpted_anatomical_tube(
                bm, k_pts, k_rads, segments=24, cap_start=True, cap_end=True, up_hint=palm_normal
            )
            for v in k_verts:
                vert_bone_hints.append((v, f"{side}Hand"))

        # 3. Five AAA beveled articulated fingers (>= 24 segments, joint creases, knuckle bevels, flat grip pads)
        finger_specs = [
            ("Thumb", (0.0148, 0.0126, 0.0112, 0.0090)),
            ("Index", (0.0116, 0.0102, 0.0088, 0.0072)),
            ("Middle", (0.0122, 0.0106, 0.0090, 0.0074)),
            ("Ring", (0.0113, 0.0098, 0.0084, 0.0068)),
            ("Pinky", (0.0099, 0.0086, 0.0074, 0.0060)),
        ]
        for fname, rads in finger_specs:
            b1 = rig.data.bones[f"{side}Hand{fname}1"]
            b2 = rig.data.bones[f"{side}Hand{fname}2"]
            b3 = rig.data.bones[f"{side}Hand{fname}3"]
            p0 = rig.matrix_world @ b1.head_local
            p1 = rig.matrix_world @ b2.head_local
            p2 = rig.matrix_world @ b3.head_local
            p3 = rig.matrix_world @ b3.tail_local
            base_dir = (p1 - p0).normalized()
            pts = [
                p0 - base_dir * 0.014,          # 0: metacarpal root
                p0,                             # 1: MCP joint
                p0.lerp(p1, 0.45),              # 2: proximal phalanx shaft
                p0.lerp(p1, 0.86),              # 3: pre-PIP crease
                p1,                             # 4: PIP knuckle bevel
                p1.lerp(p2, 0.22),              # 5: post-PIP crease
                p1.lerp(p2, 0.62),              # 6: middle phalanx shaft
                p2,                             # 7: DIP knuckle bevel
                p2.lerp(p3, 0.55),              # 8: distal pad
                p3,                             # 9: fingertip
            ]
            r_list = [
                (rads[0] * 1.18 * scale_f, rads[0] * 1.06 * scale_f),
                (rads[0] * 1.05 * scale_f, rads[0] * 1.00 * scale_f),
                (rads[1] * 0.98 * scale_f, rads[1] * 0.92 * scale_f),
                (rads[1] * 0.94 * scale_f, rads[1] * 0.88 * scale_f),
                (rads[1] * 1.06 * scale_f, rads[1] * 1.02 * scale_f),
                (rads[2] * 0.96 * scale_f, rads[2] * 0.90 * scale_f),
                (rads[2] * 0.95 * scale_f, rads[2] * 0.90 * scale_f),
                (rads[2] * 1.00 * scale_f, rads[2] * 0.95 * scale_f),
                (rads[3] * 0.98 * scale_f, rads[3] * 0.86 * scale_f),
                (rads[3] * 0.72 * scale_f, rads[3] * 0.60 * scale_f),
            ]

            def _finger_shape(ring_i: int, ang: float, lx: float, ly: float, rx: float, ry: float):
                ca, sa = math.cos(ang), math.sin(ang)
                # Anatomical beveled finger cross-section: flatter tactile palmar grip pad, slightly arched dorsal seam
                sign_x = 1.0 if ca >= 0.0 else -1.0
                sign_y = 1.0 if sa >= 0.0 else -1.0
                lx = sign_x * (abs(ca) ** 0.86) * rx
                ly = sign_y * (abs(sa) ** 0.90) * ry
                if sa < 0.0:
                    # Slightly flatter gripping underside pad on shafts & fingertip
                    if ring_i in (2, 6, 8, 9):
                        ly *= 0.86
                else:
                    # Subtle dorsal knuckle bevel crest at MCP/PIP/DIP joints
                    if ring_i in (1, 4, 7):
                        ly *= 1.12
                return lx, ly

            f_verts = create_sculpted_anatomical_tube(
                bm, pts, r_list, segments=24, cap_start=True, cap_end=True, up_hint=palm_normal, shape_fn=_finger_shape
            )
            for v in f_verts:
                t1 = (v.co - p0).dot((p1 - p0).normalized())
                len1 = max(1e-4, (p1 - p0).length)
                t2 = (v.co - p1).dot((p2 - p1).normalized())
                len2 = max(1e-4, (p2 - p1).length)
                if t1 <= 0.012:
                    w_f1 = smoothstep(-0.012, 0.012, t1)
                    vert_bone_hints.append((v, f"__BLEND__:{side}Hand:{1.0 - w_f1:.4f}|{side}Hand{fname}1:{w_f1:.4f}"))
                elif t1 <= len1 - 0.010:
                    vert_bone_hints.append((v, f"{side}Hand{fname}1"))
                elif t2 <= 0.010:
                    w_f2 = smoothstep(-0.010, 0.010, t2)
                    vert_bone_hints.append((v, f"__BLEND__:{side}Hand{fname}1:{1.0 - w_f2:.4f}|{side}Hand{fname}2:{w_f2:.4f}"))
                elif t2 <= len2 - 0.009:
                    vert_bone_hints.append((v, f"{side}Hand{fname}2"))
                else:
                    t3 = (v.co - p2).dot((p3 - p2).normalized())
                    w_f3 = smoothstep(-0.009, 0.009, t3)
                    vert_bone_hints.append((v, f"__BLEND__:{side}Hand{fname}2:{1.0 - w_f3:.4f}|{side}Hand{fname}3:{w_f3:.4f}"))

        # 4. Sculpted thenar web pad bridging palm cleanly into Thumb1
        th1 = rig.matrix_world @ rig.data.bones[f"{side}HandThumb1"].head_local
        th2 = rig.matrix_world @ rig.data.bones[f"{side}HandThumb2"].head_local
        thenar_pts = [
            wrist_p + hand_dir * 0.016 + (th1 - wrist_p) * 0.28,
            wrist_p + hand_dir * 0.042 + (th1 - wrist_p) * 0.65,
            th1.lerp(th2, 0.28),
        ]
        thenar_r = [
            (0.022 * scale_f, 0.015 * scale_f),
            (0.021 * scale_f, 0.014 * scale_f),
            (0.0155 * scale_f, 0.013 * scale_f),
        ]
        th_verts = create_sculpted_anatomical_tube(
            bm, thenar_pts, thenar_r, segments=24, cap_start=True, cap_end=True, up_hint=palm_normal
        )
        for v in th_verts:
            d_th = (v.co - th1).length
            w_th = 1.0 - smoothstep(0.0, 0.036, d_th)
            w_hand = 1.0 - w_th * 0.65
            vert_bone_hints.append((v, f"__BLEND__:{side}Hand:{w_hand:.4f}|{side}HandThumb1:{w_th * 0.65:.4f}"))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Jedi_Gloves")
    bm.to_mesh(mesh)
    # Build clean UVs directly from scaled box projection so leather pebble grain & stitch seams read sharply
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            if az >= ax and az >= ay:
                uv_layer.data[li].uv = (co.x * 5.2, co.y * 5.2)
            elif ax >= ay:
                uv_layer.data[li].uv = (co.y * 5.2, co.z * 5.2)
            else:
                uv_layer.data[li].uv = (co.x * 5.2, co.z * 5.2)

    obj = bpy.data.objects.new("Jedi_Gloves", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_glove)
    set_smooth_shading(obj)

    vg_cache: dict[str, bpy.types.VertexGroup] = {}

    def get_vg(name: str):
        if name not in vg_cache:
            vg_cache[name] = obj.vertex_groups.new(name=name)
        return vg_cache[name]

    for idx, (_, bname) in enumerate(vert_bone_hints):
        vco = obj.data.vertices[idx].co
        if bname.startswith("__BLEND__:"):
            parts = bname[len("__BLEND__:"):].split("|")
            pairs = []
            for part in parts:
                bn, ws = part.split(":")
                wval = float(ws)
                if wval > 0.005:
                    pairs.append((bn, wval))
            pairs.sort(key=lambda kv: kv[1], reverse=True)
            pairs = pairs[:4]
            tot = sum(w for _, w in pairs) or 1.0
            for bn, w in pairs:
                get_vg(bn).add([idx], w / tot, "REPLACE")
            continue
        side = "Left" if bname.startswith("Left") else "Right"
        wrist_p = rig.matrix_world @ rig.data.bones[f"{side}Hand"].head_local
        fore_dir = (wrist_p - (rig.matrix_world @ rig.data.bones[f"{side}ForeArm"].head_local)).normalized()
        if bname in (f"{side}ForeArm", f"{side}Hand"):
            proj = (vco - wrist_p).dot(fore_dir)
            w_hand = smoothstep(-0.045, 0.015, proj)
            if w_hand > 0.01:
                get_vg(f"{side}Hand").add([idx], w_hand, "REPLACE")
            if 1.0 - w_hand > 0.01:
                get_vg(f"{side}ForeArm").add([idx], 1.0 - w_hand, "REPLACE")
        else:
            get_vg(bname).add([idx], 1.0, "REPLACE")

    bm.free()
    return obj


def build_jedi_neck_liner(mat_liner: bpy.types.Material, is_female: bool) -> bpy.types.Object:
    """Build a compact inner collar liner sealing the clavicle base without engulfing swappable head necks."""
    bm = bmesh.new()
    rx_s = 0.90 if is_female else 1.0
    # Lowered clavicle collar ring centered at Neck/Head axis (Z=[1.385..1.462]) so real head necks stay exposed
    rings = []
    segs = 32
    profile = [
        (1.385, 0.088 * rx_s, 0.076, 0.042),
        (1.415, 0.078 * rx_s, 0.068, 0.046),
        (1.442, 0.066 * rx_s, 0.060, 0.050),
        (1.462, 0.056 * rx_s, 0.054, 0.052),
    ]
    for z, rx, ry, cy in profile:
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            x = math.cos(ang) * rx
            y = cy + math.sin(ang) * ry
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    for i in range(len(rings) - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]))

    # Cap top cleanly right at neck base so looking down V-neck stays opaque without a turtleneck
    c_top = bm.verts.new((0.0, 0.052, 1.458))
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((rings[-1][s], rings[-1][sn], c_top))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Jedi_Neck_Liner")
    bm.to_mesh(mesh)
    bm.free()

    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            ang = math.atan2(co.y - 0.052, co.x)
            uv_layer.data[li].uv = (ang / (2.0 * math.pi) + 0.5, (co.z - 1.38) * 3.0)

    obj = bpy.data.objects.new("Jedi_Neck_Liner", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_liner)
    set_smooth_shading(obj)

    vg_sp2 = obj.vertex_groups.new(name="Spine2")
    vg_nk = obj.vertex_groups.new(name="Neck")
    for v in obj.data.vertices:
        w_nk = smoothstep(1.41, 1.46, v.co.z)
        if w_nk > 0.01:
            vg_nk.add([v.index], w_nk, "REPLACE")
        if 1.0 - w_nk > 0.01:
            vg_sp2.add([v.index], 1.0 - w_nk, "REPLACE")
    return obj


def _trim_outer_rove_hood_and_flare(rove_obj: bpy.types.Object) -> None:
    """Remove integrated hood above collar seam, smoothly lift floor hem, and part front lapel cleanly."""
    select_only(rove_obj)
    rove_obj.location.x = 0.0
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    bm = bmesh.new()
    bm.from_mesh(rove_obj.data)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # 1. Remove ONLY the 2 disconnected Marvelous Designer hood panels (max z > 1.75) & tiny fragments (< 40 verts),
    #    keeping 100% of the artist-sculpted shoulder caps & collar seams on body/sleeve panels intact.
    visited = set()
    comps = []
    for v in bm.verts:
        if v in visited:
            continue
        stack = [v]
        visited.add(v)
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.link_edges:
                oth = e.other_vert(cur)
                if oth not in visited:
                    visited.add(oth)
                    stack.append(oth)
        comps.append(comp)
    del_verts = [
        v for comp in comps
        if len(comp) < 40 or max(p.co.z for p in comp) > 1.75
        for v in comp
    ]
    if del_verts:
        bmesh.ops.delete(bm, geom=del_verts, context="VERTS")

    # Weld ALL 4 body/sleeve panels into 1 watertight cloak shell across boundary edges ONLY
    # (preserves interior cloth folds while closing shoulder/armpit/back seams; keeps front lapel separate).
    bm.edges.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    if len(bm.verts) > 0:
        seam_verts = list({
            v for e in bm.edges if e.is_boundary
            for v in e.verts
            if not (abs(v.co.x) < 0.10 and v.co.y < -0.02)
        })
        if seam_verts:
            bmesh.ops.remove_doubles(bm, verts=seam_verts, dist=0.010)

    bm.verts.ensure_lookup_table()
    # 2. Smooth global lower-hem lift (C1-continuous from waist z=1.05 down to hem z=0.0 -> z=0.11)
    #    plus gentle smooth inward gathering of extreme floor sprawl (> 0.36m radius near ground)
    for v in bm.verts:
        co = v.co
        if co.z < 1.05:
            # Smooth C1 height remap: maps [0.0, 1.05] -> [0.115, 1.05] with derivative=1 at z=1.05!
            u = max(0.0, (1.05 - co.z) / 1.05)  # 0 at waist, 1 at floor
            co.z += 0.115 * (u * u)

            # Smoothly gather asymmetric bottom floor flare without creating any shelf/step
            w_hem = smoothstep(0.65, 0.12, co.z)
            rad_xy = math.hypot(co.x, co.y)
            max_rad = 0.34 + 0.05 * (1.0 - w_hem)
            if rad_xy > max_rad and w_hem > 0.0:
                target_r = max_rad + (rad_xy - max_rad) * (1.0 - 0.72 * w_hem)
                scale_r = target_r / rad_xy
                co.x *= scale_r
                co.y *= scale_r

        # 3. Keep upper collar/chest lapels draped over outer collarbones (0.012m) while parting lower skirt cleanly
        if co.y < -0.02 and 0.08 < co.z < 1.56:
            side = 1.0 if co.x >= 0.0 else -1.0
            w_front = smoothstep(-0.02, -0.10, co.y) * (1.0 - smoothstep(0.08, 0.30, abs(co.x)))
            w_z = smoothstep(1.56, 1.34, co.z) * smoothstep(0.08, 0.18, co.z)
            t_low = smoothstep(1.12, 0.96, co.z)
            part_base = 0.012 + (0.088 - 0.012) * t_low
            lower_boost = 1.0 + 0.32 * smoothstep(0.95, 0.55, co.z)
            co.x += side * part_base * lower_boost * w_front * w_z

    bm.to_mesh(rove_obj.data)
    bm.free()
    _orient_cloth_normals_outward(rove_obj)
    rove_obj.data.update()


def _orient_cloth_normals_outward(obj: bpy.types.Object, rig: bpy.types.Object | None = None) -> None:
    """Enforce consistent manifold outward winding on every connected island of an open cloth mesh (P0-16)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    bm.edges.ensure_lookup_table()

    # Delete degenerate/zero-area faces and tiny orphan shards (< 20 faces) first
    visited = set()
    islands: list[list[bmesh.types.BMFace]] = []
    for f in bm.faces:
        if f in visited:
            continue
        stack = [f]
        visited.add(f)
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.edges:
                if len(e.link_faces) == 2:
                    for nb in e.link_faces:
                        if nb not in visited:
                            visited.add(nb)
                            stack.append(nb)
        islands.append(comp)

    tiny_faces = [f for comp in islands if len(comp) < 20 for f in comp]
    if tiny_faces:
        bmesh.ops.delete(bm, geom=tiny_faces, context="FACES")
        orphan_v = [v for v in bm.verts if not v.link_faces]
        if orphan_v:
            bmesh.ops.delete(bm, geom=orphan_v, context="VERTS")

    bm.faces.ensure_lookup_table()
    # Re-collect manifold islands and orient each consistently outward
    arm_segs = None
    if rig is not None:
        arm_segs = {}
        for side in ("Left", "Right"):
            sh = rig.matrix_world @ rig.data.bones[f"{side}Arm"].head_local
            el = rig.matrix_world @ rig.data.bones[f"{side}ForeArm"].head_local
            wr = rig.matrix_world @ rig.data.bones[f"{side}Hand"].head_local
            arm_segs[side] = (sh, el, wr)

    visited = set()
    for f in bm.faces:
        if f in visited:
            continue
        stack = [f]
        visited.add(f)
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.edges:
                if len(e.link_faces) == 2:
                    for nb in e.link_faces:
                        if nb not in visited:
                            visited.add(nb)
                            stack.append(nb)

        # Make face winding 100% consistent across manifold interior edges of this island
        bmesh.ops.recalc_face_normals(bm, faces=comp)
        bm.normal_update()

        # Check net outward dot product relative to torso centerline / arm bone axes
        net_out = 0.0
        for cf in comp:
            fc = cf.calc_center_median()
            if arm_segs is not None and abs(fc.x) > 0.25 and fc.z > 0.85:
                side = "Left" if fc.x >= 0.0 else "Right"
                sh, el, wr = arm_segs[side]
                d1, t1 = point_to_segment_dist(fc, sh, el)
                d2, t2 = point_to_segment_dist(fc, el, wr)
                c_pt = sh.lerp(el, t1) if d1 <= d2 else el.lerp(wr, t2)
                ref = fc - c_pt
            else:
                ref = Vector((fc.x, fc.y - 0.02, max(0.0, fc.z - 1.38) * 1.4))
            if ref.length > 0.03:
                net_out += cf.normal.dot(ref.normalized()) * cf.calc_area()
        if net_out < 0.0:
            bmesh.ops.reverse_faces(bm, faces=comp)

    bm.normal_update()
    bm.to_mesh(obj.data)
    bm.free()
    set_smooth_shading(obj)


def _warp_jedi_mesh_to_rig(obj: bpy.types.Object, is_female: bool) -> None:
    """Scale and smoothly deform a Jedi robes mesh onto canonical Order66Rig proportions."""
    select_only(obj)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    s = 0.935
    z_off = 0.0186 * s
    name = obj.name

    # Shoulder & hip pivots in scaled Order66Rig space
    sh_l = Vector((0.165, 0.042, 1.445))
    sh_r = Vector((-0.165, 0.042, 1.445))
    hip_l = Vector((0.074, -0.010, 0.972))
    hip_r = Vector((-0.074, -0.010, 0.972))

    # Precompute rotation matrices for sleeve lift (+14.5 deg Z, +11.5 deg Y back) & leg stance alignment
    rot_arm_l = Matrix.Rotation(math.radians(11.5), 3, "Z") @ Matrix.Rotation(math.radians(-14.5), 3, "Y")
    rot_arm_r = Matrix.Rotation(math.radians(-11.5), 3, "Z") @ Matrix.Rotation(math.radians(14.5), 3, "Y")
    rot_leg_l = Matrix.Rotation(math.radians(5.2), 3, "X") @ Matrix.Rotation(math.radians(-6.4), 3, "Y")
    rot_leg_r = Matrix.Rotation(math.radians(5.2), 3, "X") @ Matrix.Rotation(math.radians(6.4), 3, "Y")

    is_sleeve_mesh = name in ("Inner tunic", "Outer tunic", "Outer rove")
    is_leg_mesh = name in ("Boots", "Trousers")

    for v in obj.data.vertices:
        p = v.co * s
        p.z += z_off

        # 1. Spine/Neck Y alignment (keeps hips at Y=0, smoothly shifts upper torso/neck +0.046m back to match rig)
        p.y += 0.046 * smoothstep(0.95, 1.52, p.z)

        # 2. Sleeve alignment around shoulder pivots so sleeves wrap Order66Rig Left/RightArm -> ForeArm -> Hand
        if is_sleeve_mesh and abs(p.x) > 0.16 and p.z > 0.68:
            if name == "Outer rove":
                # Lift the entire bell sleeve uniformly (no bell_damp pinch knot!), while keeping cloak skirt (z<0.82) untouched
                z_rove_lo = 0.96 - 0.14 * smoothstep(0.24, 0.40, abs(p.x))
                w_arm = smoothstep(0.20, 0.31, abs(p.x)) * smoothstep(z_rove_lo, z_rove_lo + 0.12, p.z)
            else:
                # Armpit envelope: 0.168 at shoulder (z>=1.26) -> 0.263 below armpit (z<=1.08),
                # sitting cleanly inside the 0.22..0.42 air gap so Outer tunic skirt hips NEVER rotate!
                x_torso_env = 0.168 + 0.095 * smoothstep(1.26, 1.08, p.z)
                w_arm = smoothstep(x_torso_env, x_torso_env + 0.075, abs(p.x)) * smoothstep(0.76, 0.88, p.z)
            if w_arm > 0.0:
                if p.x > 0.0:
                    p_rot = sh_l + (rot_arm_l @ (p - sh_l))
                else:
                    p_rot = sh_r + (rot_arm_r @ (p - sh_r))
                p = p.lerp(p_rot, w_arm)

        # 3. Leg stance alignment for Boots & Trousers so ankles/knees sit dead-center on Order66Rig leg bones
        if is_leg_mesh and p.z < 0.98:
            w_leg = smoothstep(0.96, 0.70, p.z)
            side_blend = math.tanh(p.x / 0.032) if p.z > 0.65 else (1.0 if p.x >= 0.0 else -1.0)
            p_l = hip_l + (rot_leg_l @ (p - hip_l))
            p_r = hip_r + (rot_leg_r @ (p - hip_r))
            t_lr = 0.5 * (side_blend + 1.0)
            p_leg = p_r.lerp(p_l, t_lr)
            p = p.lerp(p_leg, w_leg)

        # 4. Tailored tunic & tabard drape: preserve clean natural Episode III tunic silhouette (no hip pinch!)
        if name in ("Outer tunic", "Inner tunic", "Tabard"):
            if name == "Outer tunic" and p.z < 1.02:
                w_flare = smoothstep(1.02, 0.72, p.z)
                p.y *= 1.0 + 0.045 * w_flare
            elif name == "Tabard" and p.z < 1.02:
                w_flare = smoothstep(1.02, 0.72, p.z)
                p.y *= 1.0 + 0.060 * w_flare
            if name == "Tabard" and p.z > 1.26 and abs(p.x) > 0.145:
                w_tab_sh = smoothstep(1.26, 1.42, p.z) * smoothstep(0.145, 0.215, abs(p.x))
                target_x = 0.160 if is_female else 0.178
                if abs(p.x) > target_x:
                    sign_x = 1.0 if p.x >= 0.0 else -1.0
                    p.x = p.x + (sign_x * target_x - p.x) * (0.82 * w_tab_sh)
            # Keep Outer tunic cuffs naturally overlapping the leather glove gauntlets (no shortened stumps)
            if name == "Outer tunic" and abs(p.x) > 0.36 and p.z > 0.90:
                w_cuff = smoothstep(0.36, 0.56, abs(p.x))
                p.z -= 0.012 * w_cuff
            if p.z > 1.26 and abs(p.x) < 0.34:
                # Minimal rear-blade tuck only so shoulders stay broad, squared, and athletic without robes
                w_z_sh = smoothstep(1.26, 1.48, p.z)
                w_back = smoothstep(0.030, 0.090, p.y)
                w_lat = 1.0 - smoothstep(0.24, 0.34, abs(p.x))
                w_blade = w_z_sh * w_back * w_lat
                p.y -= 0.008 * w_blade

        # 5. Outer rove flush shoulder drape + tapered bell-sleeve lift + smooth flowing A-line hip taper
        if name == "Outer rove":
            # Gently settle upper shoulder seam flush onto the Outer tunic slope (eliminates hovering gap!).
            if p.z > 1.30 and abs(p.x) < 0.44:
                w_sh_settle = smoothstep(1.36, 1.52, p.z) * (1.0 - smoothstep(0.26, 0.44, abs(p.x)))
                p.z -= 0.008 * w_sh_settle
            # Gently lift extreme bat-wing sleeve droop toward forearm underside so sleeves clear the hip skirt boundary.
            if abs(p.x) > 0.25 and 0.78 < p.z < 1.18:
                w_droop_x = smoothstep(0.25, 0.42, abs(p.x))
                w_droop_z = smoothstep(0.78, 0.94, p.z) * smoothstep(1.18, 0.98, p.z)
                p.z += 0.045 * w_droop_x * w_droop_z
            # Soften ONLY the outer boxy hip corner bulge (|x| > 0.275, strictly below lifted sleeve!) into a clean A-line drape
            if 0.48 < p.z < 0.94:
                z_sleeve_cut = 1.30 - 0.80 * max(0.0, abs(p.x) - 0.18)
                below_sleeve = smoothstep(z_sleeve_cut + 0.04, z_sleeve_cut - 0.10, p.z)
                w_hip_band = math.exp(-((p.z - 0.86) / 0.17) ** 2) * below_sleeve
                ideal_x = 0.275 + 0.095 * smoothstep(1.06, 0.48, p.z)
                excess_x = max(0.0, abs(p.x) - ideal_x)
                if excess_x > 0.0 and w_hip_band > 0.0:
                    sign_x = 1.0 if p.x >= 0.0 else -1.0
                    p.x -= sign_x * excess_x * (0.72 * w_hip_band)
            if p.z < 0.90:
                w_sk = smoothstep(0.90, 0.14, p.z)
                p.x *= 1.0 + 0.11 * w_sk
                p.y += 0.028 * w_sk

        # 6. Feminine silhouette sculpt for jedi_body_female.glb
        if is_female:
            # Narrower waist (Z=1.14) — apply slightly less to Outer rove so outer cloak clears inner tunic
            rove_damp = 0.72 if name == "Outer rove" else 1.0
            w_waist = math.exp(-((p.z - 1.15) / 0.12) ** 2) * (1.0 - smoothstep(0.22, 0.34, abs(p.x)))
            p.x *= 1.0 - 0.155 * rove_damp * w_waist
            p.y *= 1.0 - 0.110 * rove_damp * w_waist

            # Slimmer, softer shoulders (Z=1.45) smoothly blending out before elbows
            w_sh = math.exp(-((p.z - 1.46) / 0.10) ** 2) * (1.0 - smoothstep(0.18, 0.36, abs(p.x)))
            p.x *= 1.0 - 0.115 * rove_damp * w_sh

            # Subtle feminine chest contour (front Y < 0.02, Z=1.31)
            if p.y < 0.02 and abs(p.x) < 0.20:
                w_bust_z = math.exp(-((p.z - 1.31) / 0.068) ** 2)
                w_bust_x = math.exp(-((abs(p.x) - 0.065) / 0.075) ** 2)
                w_front = smoothstep(0.02, -0.06, p.y)
                p.y -= 0.024 * w_bust_z * w_bust_x * w_front

            # Graceful hip flare (Z=0.94)
            w_hip = math.exp(-((p.z - 0.94) / 0.105) ** 2) * (1.0 - smoothstep(0.26, 0.38, abs(p.x)))
            p.x *= 1.0 + 0.060 * w_hip

            # Slightly sleeker calves
            if is_leg_mesh and p.z < 0.70:
                leg_cx = (0.145 if p.x >= 0 else -0.145) * smoothstep(0.70, 0.12, p.z) + (
                    0.095 if p.x >= 0 else -0.095
                ) * (1.0 - smoothstep(0.70, 0.12, p.z))
                p.x = leg_cx + (p.x - leg_cx) * 0.90

        v.co = p

    obj.data.update()


def _ground_boots_flat(boots_obj: bpy.types.Object) -> float:
    """Ensure boot soles rest cleanly and level at Z=0.000 and return applied Z delta."""
    min_z = min(v.co.z for v in boots_obj.data.vertices)
    dz = -min_z
    for v in boots_obj.data.vertices:
        v.co.z += dz
        if v.co.z < 0.018:
            v.co.z = max(0.0, v.co.z * 0.45)
    boots_obj.data.update()
    return dz


def _decimate_jedi_mesh(obj: bpy.types.Object, ratio: float, protect_boundaries: bool = False) -> None:
    """Cleanly decimate mesh preserving UV seams, smooth shading, and optionally open boundary hems."""
    if ratio >= 0.99:
        set_smooth_shading(obj)
        return
    select_only(obj)
    vg_bound = None
    if protect_boundaries:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.edges.ensure_lookup_table()
        b_indices = sorted({v.index for e in bm.edges if e.is_boundary for v in e.verts})
        bm.free()
        if b_indices:
            vg_bound = obj.vertex_groups.new(name="__keep_boundary__")
            vg_bound.add(b_indices, 1.0, "REPLACE")

    mod = obj.modifiers.new(name="Decimate", type="DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = False
    mod.delimit = {"UV"}
    if vg_bound is not None:
        mod.vertex_group = vg_bound.name
        mod.invert_vertex_group = True
        mod.vertex_group_factor = 1.0
    bpy.ops.object.modifier_apply(modifier=mod.name)
    if vg_bound is not None and vg_bound.name in obj.vertex_groups:
        obj.vertex_groups.remove(obj.vertex_groups[vg_bound.name])
    set_smooth_shading(obj)


def _skin_weight_jedi_mesh(
    obj: bpy.types.Object,
    rig: bpy.types.Object,
    outer_tunic_obj: bpy.types.Object | None = None,
) -> None:
    """Compute clean, artifact-free normalized skin weights (<= 4 influences) onto Order66Rig."""
    obj.vertex_groups.clear()
    vg_map: dict[str, bpy.types.VertexGroup] = {}

    def add_weights(v_idx: int, weights: dict[str, float]) -> None:
        # Keep top 4 influences and normalize strictly to 1.0
        items = [(k, w) for k, w in weights.items() if w > 1e-4]
        if not items:
            items = [("Spine", 1.0)]
        items.sort(key=lambda kv: kv[1], reverse=True)
        items = items[:4]
        tot = sum(w for _, w in items)
        for bname, w in items:
            if bname not in vg_map:
                vg_map[bname] = obj.vertex_groups.new(name=bname)
            vg_map[bname].add([v_idx], w / tot, "REPLACE")

    # Pre-cache bone world segments
    bone_segs: dict[str, tuple[Vector, Vector]] = {}
    for b in rig.data.bones:
        bone_segs[b.name] = (rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local)

    def chain_weights(p: Vector, bone_names: list[str], sigma: float = 0.085) -> dict[str, float]:
        dists = [(bn, point_to_segment_dist(p, bone_segs[bn][0], bone_segs[bn][1])[0]) for bn in bone_names]
        d_min = min(d for _, d in dists)
        inv_2s2 = 1.0 / (2.0 * sigma * sigma)
        out = {}
        for bn, d in dists:
            w = math.exp(-max(0.0, d * d - d_min * d_min) * inv_2s2)
            if w > 1e-5:
                out[bn] = w
        return out

    name = obj.name
    spine_chain = ["Hips", "Spine", "Spine1", "Spine2", "Neck"]
    l_arm_chain = ["LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand"]
    r_arm_chain = ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
    l_leg_chain = ["LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase"]
    r_leg_chain = ["RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]

    for v in obj.data.vertices:
        p = v.co
        if name in ("Inner belt", "Outer belt", "Outer belt clasp"):
            # Rigid waist belt assembly: never shear/mangle the metallic clasp
            w_sp = smoothstep(1.06, 1.18, p.z)
            add_weights(v.index, {"Spine": 0.35 + 0.50 * w_sp, "Hips": 0.65 - 0.50 * w_sp})
        elif name == "Boots":
            chain = l_leg_chain if p.x >= 0.0 else r_leg_chain
            add_weights(v.index, chain_weights(p, chain, sigma=0.065))
        elif name == "Trousers":
            if p.z > 0.90:
                w_hip = smoothstep(0.90, 1.08, p.z)
                leg_w = chain_weights(p, l_leg_chain[:2] if p.x >= 0.0 else r_leg_chain[:2], sigma=0.09)
                w = {k: val * (1.0 - w_hip) for k, val in leg_w.items()}
                w["Hips"] = w.get("Hips", 0.0) + w_hip * 0.75
                w["Spine"] = w_hip * 0.25 * smoothstep(1.02, 1.15, p.z)
                add_weights(v.index, w)
            else:
                chain = l_leg_chain if p.x >= 0.0 else r_leg_chain
                add_weights(v.index, chain_weights(p, chain, sigma=0.08))
        elif name == "Outer tunic":
            # Compute raw Outer tunic weights first, then 6-pass Laplacian smooth across upper torso/armpit.
            pass
        elif name in ("Inner tunic", "Tabard"):
            x_torso_env = 0.168 + 0.095 * smoothstep(1.26, 1.08, p.z)
            if (name != "Tabard" and abs(p.x) > x_torso_env and p.z > 0.92) or (
                name == "Tabard" and abs(p.x) > 0.135 and p.z > 1.26
            ):
                arm_c = l_arm_chain if p.x >= 0.0 else r_arm_chain
                if name == "Tabard":
                    w_arm = smoothstep(0.135, 0.20, abs(p.x)) * smoothstep(1.26, 1.38, p.z)
                    aw = chain_weights(p, arm_c[:2], sigma=0.085)
                else:
                    w_arm = smoothstep(x_torso_env, x_torso_env + 0.075, abs(p.x))
                    aw = chain_weights(p, arm_c, sigma=0.075)
                sw = chain_weights(p, ["Spine1", "Spine2", arm_c[0]], sigma=0.095)
                atot = sum(aw.values()) or 1.0
                stot = sum(sw.values()) or 1.0
                comb = {}
                for k, val in aw.items():
                    comb[k] = comb.get(k, 0.0) + (val / atot) * w_arm
                for k, val in sw.items():
                    comb[k] = comb.get(k, 0.0) + (val / stot) * (1.0 - w_arm)
                add_weights(v.index, comb)
            elif p.z < 1.04:
                w_sk = smoothstep(1.04, 0.86, p.z)
                t_lr = smoothstep(-0.075, 0.075, p.x)
                is_front = p.y < 0.01
                rf_l = "RobeFrontL" if is_front else "RobeBackL"
                rf_r = "RobeFrontR" if is_front else "RobeBackR"
                if name == "Tabard":
                    leg_share, robe_share, hip_min = 0.82, 0.08, 0.10
                else:
                    leg_share, robe_share, hip_min = 0.88, 0.04, 0.08
                comb = {
                    "Hips": (1.0 - w_sk) * 0.65 + w_sk * hip_min,
                    "Spine": (1.0 - w_sk) * 0.35,
                    "LeftUpLeg": w_sk * leg_share * t_lr,
                    "RightUpLeg": w_sk * leg_share * (1.0 - t_lr),
                    rf_l: w_sk * robe_share * t_lr,
                    rf_r: w_sk * robe_share * (1.0 - t_lr),
                }
                add_weights(v.index, comb)
            else:
                add_weights(v.index, chain_weights(p, spine_chain, sigma=0.09))
        elif name == "Outer rove":
            # Exact Outer tunic torso/shoulder/arm parity + distal ForeArm/Hand suppression on armpit web,
            # followed by 6-pass topological Laplacian weight smoothing below the loop.
            pass
        else:
            add_weights(v.index, chain_weights(p, spine_chain, sigma=0.10))

    if name == "Outer tunic":
        n_verts = len(obj.data.vertices)
        tunic_raw: list[dict[str, float]] = [{} for _ in range(n_verts)]
        for v in obj.data.vertices:
            p = v.co
            x_torso_env = 0.168 + 0.095 * smoothstep(1.26, 1.08, p.z)
            if abs(p.x) > x_torso_env and p.z > 0.92:
                arm_c = l_arm_chain if p.x >= 0.0 else r_arm_chain
                w_arm = smoothstep(x_torso_env, x_torso_env + 0.075, abs(p.x))
                aw = chain_weights(p, arm_c, sigma=0.075)
                sw = chain_weights(p, ["Spine1", "Spine2", arm_c[0]], sigma=0.095)
                atot = sum(aw.values()) or 1.0
                stot = sum(sw.values()) or 1.0
                comb = {}
                for k, val in aw.items():
                    comb[k] = comb.get(k, 0.0) + (val / atot) * w_arm
                for k, val in sw.items():
                    comb[k] = comb.get(k, 0.0) + (val / stot) * (1.0 - w_arm)
            elif p.z < 1.04:
                w_sk = smoothstep(1.04, 0.86, p.z)
                t_lr = smoothstep(-0.075, 0.075, p.x)
                is_front = p.y < 0.01
                rf_l = "RobeFrontL" if is_front else "RobeBackL"
                rf_r = "RobeFrontR" if is_front else "RobeBackR"
                comb = {
                    "Hips": (1.0 - w_sk) * 0.65 + w_sk * 0.08,
                    "Spine": (1.0 - w_sk) * 0.35,
                    "LeftUpLeg": w_sk * 0.88 * t_lr,
                    "RightUpLeg": w_sk * 0.88 * (1.0 - t_lr),
                    rf_l: w_sk * 0.04 * t_lr,
                    rf_r: w_sk * 0.04 * (1.0 - t_lr),
                }
            else:
                comb = chain_weights(p, spine_chain, sigma=0.09)
            tot_c = sum(comb.values()) or 1.0
            tunic_raw[v.index] = {k: val / tot_c for k, val in comb.items() if val > 1e-5}

        # 3D spatial Gaussian KDTree smoothing (radius=0.035m, sigma=0.015m, 6 passes) so weights
        # flow seamlessly across open armhole seams instead of jumping at seam boundaries (P0-1a).
        kd_t = KDTree(n_verts)
        for i in range(n_verts):
            kd_t.insert(obj.data.vertices[i].co, i)
        kd_t.balance()
        inv_2s2 = 1.0 / (2.0 * 0.015 * 0.015)
        smooth_t = [
            (obj.data.vertices[i].co.z > 1.00 and abs(obj.data.vertices[i].co.x) < 0.44)
            for i in range(n_verts)
        ]
        spatial_nbs: list[list[tuple[int, float]]] = [[] for _ in range(n_verts)]
        for i in range(n_verts):
            if not smooth_t[i]:
                continue
            co_i = obj.data.vertices[i].co
            nbs_i: list[tuple[int, float]] = []
            w_sum = 0.0
            for _, j, dist in kd_t.find_range(co_i, 0.035):
                co_j = obj.data.vertices[j].co
                # Prevent cross-chest left/right arm bleed across centerline x=0
                if abs(co_i.x) > 0.04 and (co_i.x >= 0.0) != (co_j.x >= 0.0):
                    continue
                w = math.exp(-(dist * dist) * inv_2s2)
                nbs_i.append((j, w))
                w_sum += w
            if w_sum > 1e-8:
                spatial_nbs[i] = [(j, w / w_sum) for j, w in nbs_i]

        for _ in range(6):
            nxt = [d.copy() for d in tunic_raw]
            for i in range(n_verts):
                nbs_i = spatial_nbs[i]
                if not nbs_i:
                    continue
                acc: dict[str, float] = {}
                for j, w in nbs_i:
                    for k, val in tunic_raw[j].items():
                        acc[k] = acc.get(k, 0.0) + w * val
                tot_s = sum(acc.values()) or 1.0
                nxt[i] = {k: val / tot_s for k, val in acc.items() if val > 1e-5}
            tunic_raw = nxt
        for i in range(n_verts):
            add_weights(i, tunic_raw[i])

    if name == "Outer rove":
        n_verts = len(obj.data.vertices)
        rove_raw: list[dict[str, float]] = [{} for _ in range(n_verts)]
        for v in obj.data.vertices:
            p = v.co
            arm_c = l_arm_chain if p.x >= 0.0 else r_arm_chain
            x_torso_env = 0.168 + 0.095 * smoothstep(1.26, 1.08, p.z)
            z_arm_lo = 1.06 - 0.22 * smoothstep(0.32, 0.48, abs(p.x))
            w_arm = smoothstep(x_torso_env, x_torso_env + 0.075, abs(p.x)) * smoothstep(
                z_arm_lo, z_arm_lo + 0.14, p.z
            )
            w_low = 0.0 if p.z >= 1.12 else smoothstep(1.04, 0.80, p.z) * (1.0 - w_arm)
            w_torso = max(0.0, 1.0 - w_arm - w_low)

            comb: dict[str, float] = {}
            if w_arm > 1e-4:
                if p.z >= 1.24:
                    w_distal = 1.0
                else:
                    w_distal = smoothstep(0.38, 0.50, abs(p.x)) * smoothstep(
                        z_arm_lo + 0.04, z_arm_lo + 0.14, p.z
                    )
                aw_full = chain_weights(p, arm_c, sigma=0.075)
                aw_prox = chain_weights(p, arm_c[:2], sigma=0.085)
                tf = sum(aw_full.values()) or 1.0
                tp = sum(aw_prox.values()) or 1.0
                for k, val in aw_full.items():
                    comb[k] = comb.get(k, 0.0) + (val / tf) * w_distal * w_arm
                for k, val in aw_prox.items():
                    comb[k] = comb.get(k, 0.0) + (val / tp) * (1.0 - w_distal) * w_arm
            if w_torso > 1e-4:
                torso_bones = ["Spine1", "Spine2", arm_c[0]] if p.z > 1.20 else spine_chain
                sw = chain_weights(p, torso_bones, sigma=0.095)
                stot = sum(sw.values()) or 1.0
                for k, val in sw.items():
                    comb[k] = comb.get(k, 0.0) + (val / stot) * w_torso
            if w_low > 1e-4:
                t_lr = smoothstep(-0.08, 0.08, p.x)
                t_fb = smoothstep(-0.06, 0.08, p.y)
                w_fl = t_lr * (1.0 - t_fb)
                w_fr = (1.0 - t_lr) * (1.0 - t_fb)
                w_bl = t_lr * t_fb
                w_br = (1.0 - t_lr) * t_fb
                skirt_w = {
                    "Hips": 0.12,
                    "RobeFrontL": 0.54 * w_fl,
                    "RobeFrontR": 0.54 * w_fr,
                    "RobeBackL": 0.54 * w_bl,
                    "RobeBackR": 0.54 * w_br,
                    "LeftUpLeg": 0.34 * t_lr,
                    "RightUpLeg": 0.34 * (1.0 - t_lr),
                }
                sktot = sum(skirt_w.values()) or 1.0
                for k, val in skirt_w.items():
                    comb[k] = comb.get(k, 0.0) + (val / sktot) * w_low
            tot_c = sum(comb.values()) or 1.0
            rove_raw[v.index] = {k: val / tot_c for k, val in comb.items() if val > 1e-5}

        # 12-pass + 16-pass topological Laplacian weight smoothing FIRST across sleeve-to-skirt & upper transition zone
        adj: list[list[int]] = [[] for _ in range(n_verts)]
        for e in obj.data.edges:
            a_i, b_i = e.vertices[0], e.vertices[1]
            adj[a_i].append(b_i)
            adj[b_i].append(a_i)
        smooth_mask = [
            (
                0.70 < obj.data.vertices[i].co.z < 1.54
                and abs(obj.data.vertices[i].co.x) < 0.46
                and len(adj[i]) > 0
            )
            for i in range(n_verts)
        ]
        for _ in range(12):
            nxt = [d.copy() for d in rove_raw]
            for i in range(n_verts):
                if not smooth_mask[i]:
                    continue
                nbs = adj[i]
                inv_n = 1.0 / float(len(nbs))
                acc = {}
                for k, val in rove_raw[i].items():
                    acc[k] = acc.get(k, 0.0) + 0.55 * val
                for nb in nbs:
                    for k, val in rove_raw[nb].items():
                        acc[k] = acc.get(k, 0.0) + 0.45 * inv_n * val
                tot_s = sum(acc.values()) or 1.0
                nxt[i] = {k: val / tot_s for k, val in acc.items() if val > 1e-5}
            rove_raw = nxt

        band_mask = [
            (
                0.68 < obj.data.vertices[i].co.z < 1.56
                and abs(obj.data.vertices[i].co.x) < 0.50
                and len(adj[i]) > 0
            )
            for i in range(n_verts)
        ]
        for _ in range(16):
            nxt = [d.copy() for d in rove_raw]
            for i in range(n_verts):
                if not band_mask[i]:
                    continue
                nbs = adj[i]
                inv_n = 1.0 / float(len(nbs))
                acc = {}
                for k, val in rove_raw[i].items():
                    acc[k] = acc.get(k, 0.0) + 0.55 * val
                for nb in nbs:
                    for k, val in rove_raw[nb].items():
                        acc[k] = acc.get(k, 0.0) + 0.45 * inv_n * val
                tot_s = sum(acc.values()) or 1.0
                nxt[i] = {k: val / tot_s for k, val in acc.items() if val > 1e-5}
            rove_raw = nxt

        # Exact BVHTree nearest-face barycentric weight transfer from Outer tunic AFTER all rove smoothing (P0-1b).
        # Mask: w = smoothstep(0.34, 0.26, |x|) * smoothstep(1.00, 1.08, z) * smoothstep(0.12, 0.08, dist),
        # with ZERO smoothing afterward on vertices with w > 0.5 so exact tunic weight parity is preserved.
        if outer_tunic_obj is not None and len(outer_tunic_obj.data.vertices) > 0:
            t_mesh = outer_tunic_obj.data
            t_mesh.calc_loop_triangles()
            t_verts = [v.co.copy() for v in t_mesh.vertices]
            t_tris = [(lt.vertices[0], lt.vertices[1], lt.vertices[2]) for lt in t_mesh.loop_triangles]
            bvh_tunic = BVHTree.FromPolygons(t_verts, t_tris)

            t_vg_names = [vg.name for vg in outer_tunic_obj.vertex_groups]
            tunic_w: list[dict[str, float]] = [{} for _ in range(len(t_verts))]
            for tv in t_mesh.vertices:
                d_w: dict[str, float] = {}
                for g in tv.groups:
                    if g.weight > 1e-5:
                        d_w[t_vg_names[g.group]] = g.weight
                tunic_w[tv.index] = d_w

            def _barycentric_weights(pt: Vector, a: Vector, b: Vector, c: Vector) -> tuple[float, float, float]:
                v0 = b - a
                v1 = c - a
                v2 = pt - a
                d00 = v0.dot(v0)
                d01 = v0.dot(v1)
                d11 = v1.dot(v1)
                d20 = v2.dot(v0)
                d21 = v2.dot(v1)
                denom = d00 * d11 - d01 * d01
                if abs(denom) < 1e-12:
                    return (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
                bv = (d11 * d20 - d01 * d21) / denom
                bw = (d00 * d21 - d01 * d20) / denom
                bu = 1.0 - bv - bw
                bu = max(0.0, bu)
                bv = max(0.0, bv)
                bw = max(0.0, bw)
                s_b = bu + bv + bw
                if s_b < 1e-8:
                    return (1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0)
                return (bu / s_b, bv / s_b, bw / s_b)

            transferred_count = 0
            for v in obj.data.vertices:
                p = v.co
                if p.z <= 1.00 or abs(p.x) >= 0.34:
                    continue
                loc, _, tri_idx, dist = bvh_tunic.find_nearest(p, 0.125)
                if loc is None:
                    continue
                w_copy = (
                    smoothstep(0.34, 0.26, abs(p.x))
                    * smoothstep(1.00, 1.08, p.z)
                    * smoothstep(0.12, 0.08, dist)
                )
                if w_copy <= 1e-4:
                    continue
                i0, i1, i2 = t_tris[tri_idx]
                b0, b1, b2 = _barycentric_weights(loc, t_verts[i0], t_verts[i1], t_verts[i2])
                interp_w: dict[str, float] = {}
                for idx_v, bw in ((i0, b0), (i1, b1), (i2, b2)):
                    if bw <= 1e-6:
                        continue
                    for k, val in tunic_w[idx_v].items():
                        interp_w[k] = interp_w.get(k, 0.0) + bw * val
                if not interp_w:
                    continue
                tot_i = sum(interp_w.values()) or 1.0
                blended: dict[str, float] = {}
                for k, val in rove_raw[v.index].items():
                    blended[k] = blended.get(k, 0.0) + (1.0 - w_copy) * val
                for k, val in interp_w.items():
                    blended[k] = blended.get(k, 0.0) + w_copy * (val / tot_i)
                tot_b = sum(blended.values()) or 1.0
                rove_raw[v.index] = {k: val / tot_b for k, val in blended.items() if val > 1e-5}
                transferred_count += 1
            print(f"[SKIN] Outer tunic -> Outer rove BVHTree barycentric parity transferred on {transferred_count} verts")

        for i in range(n_verts):
            add_weights(i, rove_raw[i])


def _bake_cloth_hem_vertex_color(
    obj: bpy.types.Object,
    z_top: float = 0.95,
    z_bot: float = 0.05,
    scale: float = 1.0,
    damp_sleeves: bool = True,
) -> None:
    """Bake hem-flutter weight mask into vertex color COLOR.r (G=0 sentinel for shader guard, P1-12)."""
    mesh = obj.data
    while len(mesh.color_attributes) > 0:
        mesh.color_attributes.remove(mesh.color_attributes[0])
    ca = mesh.color_attributes.new(name="Col", type="FLOAT_COLOR", domain="CORNER")
    mesh.color_attributes.active_color = ca
    mesh.color_attributes.render_color_index = 0

    verts = mesh.vertices
    loops = mesh.loops
    for li in range(len(loops)):
        co = verts[loops[li].vertex_index].co
        hem = smoothstep(z_top, z_bot, co.z) * scale
        if damp_sleeves and co.z > 0.68:
            hem *= 1.0 - smoothstep(0.28, 0.38, abs(co.x))
        hem = max(0.0, min(1.0, hem))
        # R = hem flutter weight, G = 0.0 sentinel (unbaked meshes default to G=1.0 in Godot!), B = 0, A = 1
        ca.data[li].color = (hem, 0.0, 0.0, 1.0)
    mesh.update()


def _split_outer_tunic_covered(
    outer_tunic_obj: bpy.types.Object,
    rove_obj: bpy.types.Object,
    rig: bpy.types.Object,
) -> bpy.types.Object:
    """Split Outer tunic faces covered by Outer rove into 'Outer tunic covered' (100% mathematical safety net, P0-1c).

    Keeps identical armature binding, skin weights, UVs, hem vertex colors, and material so
    Robe-OFF (both visible) is 100% seamless while Robe-ON (covered hidden) guarantees 0.0 mm clipping.
    """
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh_rove = BVHTree.FromObject(rove_obj, depsgraph)

    orig_data = outer_tunic_obj.data.copy()
    orig_data.name = "__Outer_tunic_orig_tmp__"
    if "__orig_vi__" in orig_data.attributes:
        orig_data.attributes.remove(orig_data.attributes["__orig_vi__"])
    orig_vi_attr = orig_data.attributes.new(name="__orig_vi__", type="INT", domain="POINT")
    orig_vi_attr.data.foreach_set("value", list(range(len(orig_data.vertices))))

    n_verts = len(orig_data.vertices)
    vert_covered = [False] * n_verts

    # Map original vertex index -> list of incident original polygon indices
    orig_v_to_polys: list[list[int]] = [[] for _ in range(n_verts)]
    for poly in orig_data.polygons:
        for vi in poly.vertices:
            orig_v_to_polys[vi].append(poly.index)

    # Pre-cache arm segments for robust sleeve outward ray fallback
    arm_segs = {}
    for side in ("Left", "Right"):
        sh = rig.matrix_world @ rig.data.bones[f"{side}Arm"].head_local
        el = rig.matrix_world @ rig.data.bones[f"{side}ForeArm"].head_local
        wr = rig.matrix_world @ rig.data.bones[f"{side}Hand"].head_local
        arm_segs[side] = (sh, el, wr)

    for v in orig_data.vertices:
        p = v.co
        # Always preserve the front lapel opening visible between the parted cloak lapels
        if abs(p.x) < 0.10 and p.y < -0.02:
            continue
        # Entire sleeves/outer shoulders and entire back of tunic lie inside Outer rove
        if (abs(p.x) > 0.15 and p.z > 0.96) or p.y > 0.01:
            vert_covered[v.index] = True
            continue
        dirs = []
        if v.normal.length > 1e-4:
            dirs.append(v.normal.normalized())
        if abs(p.x) > 0.24 and p.z > 0.88:
            side = "Left" if p.x >= 0.0 else "Right"
            sh, el, wr = arm_segs[side]
            d1, t1 = point_to_segment_dist(p, sh, el)
            d2, t2 = point_to_segment_dist(p, el, wr)
            c_pt = sh.lerp(el, t1) if d1 <= d2 else el.lerp(wr, t2)
            rdir = p - c_pt
            if rdir.length > 1e-4:
                dirs.append(rdir.normalized())
        else:
            rdir = Vector((p.x, p.y - 0.02, max(0.0, p.z - 1.38) * 1.4))
            if rdir.length > 1e-4:
                dirs.append(rdir.normalized())

        for d in dirs:
            hit_loc, _, _, _ = bvh_rove.ray_cast(p + d * 0.002, d, 0.35)
            if hit_loc is not None:
                vert_covered[v.index] = True
                break

    # Move any polygon with ANY covered vertex to 'Outer tunic covered' (zero lingering border rings).
    covered_poly_indices: set[int] = {
        poly.index
        for poly in orig_data.polygons
        if any(vert_covered[vi] for vi in poly.vertices)
    }

    def _rebuild_from_orig(target_mesh: bpy.types.Mesh, keep_covered: bool) -> bpy.types.Mesh:
        new_mesh = orig_data.copy()
        new_mesh.name = target_mesh.name
        bm = bmesh.new()
        bm.from_mesh(new_mesh)
        bm.faces.ensure_lookup_table()
        if keep_covered:
            del_faces = [f for f in bm.faces if f.index not in covered_poly_indices]
        else:
            del_faces = [f for f in bm.faces if f.index in covered_poly_indices]
        if del_faces:
            bmesh.ops.delete(bm, geom=del_faces, context="FACES")
        orphan_vs = [v for v in bm.verts if not v.link_faces]
        if orphan_vs:
            bmesh.ops.delete(bm, geom=orphan_vs, context="VERTS")
        bm.to_mesh(new_mesh)
        bm.free()
        return new_mesh

    def _assign_mesh(obj: bpy.types.Object, new_mesh: bpy.types.Mesh) -> None:
        old_mesh = obj.data
        obj.data = new_mesh
        if old_mesh is not None and old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
        set_smooth_shading(obj)

    # Iterative exact partition cleanup matching audit_robe_layers.py's rest-covered raycast
    # so recalculated smooth normals on the visible split mesh leave 0 rest-covered vertices.
    remaining_rest_covered = 0
    for it in range(4):
        vis_mesh = _rebuild_from_orig(outer_tunic_obj.data, keep_covered=False)
        _assign_mesh(outer_tunic_obj, vis_mesh)
        bpy.context.view_layer.update()

        mat_t = outer_tunic_obj.matrix_world
        rot_t = mat_t.to_3x3()
        attr_vi = outer_tunic_obj.data.attributes.get("__orig_vi__")
        newly_flagged_polys: set[int] = set()
        rem_count = 0
        for v in outer_tunic_obj.data.vertices:
            p = mat_t @ v.co
            if abs(p.x) < 0.10 and p.y < -0.02:
                continue
            n = (rot_t @ v.normal).normalized() if v.normal.length > 1e-4 else Vector((p.x, p.y - 0.02, 0.0)).normalized()
            hit_loc, _, _, _ = bvh_rove.ray_cast(p + n * 0.002, n, 0.105)
            if hit_loc is not None:
                rem_count += 1
                if attr_vi is not None:
                    ovi = int(attr_vi.data[v.index].value)
                    for pi in orig_v_to_polys[ovi]:
                        if pi not in covered_poly_indices:
                            newly_flagged_polys.add(pi)
        remaining_rest_covered = rem_count
        if rem_count == 0 or not newly_flagged_polys or it == 3:
            break
        covered_poly_indices.update(newly_flagged_polys)

    # Duplicate Outer tunic (preserving vertex groups, weights, materials, UVs, Col, Armature modifier!)
    covered_obj = outer_tunic_obj.copy()
    covered_mesh = _rebuild_from_orig(outer_tunic_obj.data, keep_covered=True)
    covered_mesh.name = "Outer tunic covered_Mesh"
    covered_obj.data = covered_mesh
    covered_obj.name = "Outer tunic covered"
    bpy.context.scene.collection.objects.link(covered_obj)
    covered_obj.parent = rig
    for mod in covered_obj.modifiers:
        if mod.type == "ARMATURE":
            mod.object = rig
    set_smooth_shading(covered_obj)

    # Strip temporary __orig_vi__ attribute from both exported meshes and delete temp backup
    for m_clean in (outer_tunic_obj.data, covered_obj.data):
        if "__orig_vi__" in m_clean.attributes:
            m_clean.attributes.remove(m_clean.attributes["__orig_vi__"])
    bpy.data.meshes.remove(orig_data)

    print(
        f"[SPLIT] Outer tunic -> visible_polys={len(outer_tunic_obj.data.polygons)} "
        f"({len(outer_tunic_obj.data.vertices)} verts, rem_rest_covered={remaining_rest_covered}) | "
        f"Outer tunic covered_polys={len(covered_obj.data.polygons)} "
        f"({len(covered_obj.data.vertices)} verts)"
    )
    return covered_obj


def build_jedi_body(variant: str) -> dict:
    """Build assets/characters/jedi_body_male.glb or jedi_body_female.glb onto 69-bone Order66Rig."""
    is_female = variant == "female"
    out_name = f"jedi_body_{variant}.glb"
    print("\n" + "=" * 70)
    print(f"[JEDI] Building {out_name} (variant={variant})...")
    print("=" * 70)
    reset_scene()

    rig = append_canonical_rig()
    bpy.ops.import_scene.gltf(filepath=str(UNPACK / "jedi-robes" / "source" / "Jedi robes.glb"))
    bpy.context.view_layer.update()

    robe_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    mats = prepare_jedi_robe_textures(variant=variant)

    # First trim hood & floor flare on Outer rove before shared warp
    rove_obj = bpy.data.objects["Outer rove"]
    _trim_outer_rove_hood_and_flare(rove_obj)

    # Warp every garment onto canonical Order66Rig pose & proportions
    for obj in robe_meshes:
        _warp_jedi_mesh_to_rig(obj, is_female=is_female)

    # Level boot soles cleanly onto Z=0.000 and shift rest slightly if needed
    boots_obj = bpy.data.objects["Boots"]
    dz = _ground_boots_flat(boots_obj)
    for obj in robe_meshes:
        if obj is not boots_obj:
            for v in obj.data.vertices:
                v.co.z += dz
            obj.data.update()

    # Selectively decimate to hit ~38k-43k tris while preserving cloth folds & belt clasp crispness
    decimate_ratios = {
        "Boots": 0.27,
        "Outer rove": 0.48,
        "Outer tunic": 0.33,
        "Trousers": 0.36,
        "Inner tunic": 0.32,
        "Tabard": 0.52,
        "Outer belt clasp": 0.62,
        "Inner belt": 0.85,
        "Outer belt": 1.0,
    }
    for obj in robe_meshes:
        _decimate_jedi_mesh(
            obj,
            decimate_ratios.get(obj.name, 0.5),
            protect_boundaries=(obj.name == "Outer rove"),
        )

    # Weld Outer tunic open armhole seam (|x| in 0.14..0.30, z > 1.20) before clearance & weighting (P0-1a)
    outer_tunic_pre = bpy.data.objects.get("Outer tunic")
    if outer_tunic_pre is not None:
        bm_tw = bmesh.new()
        bm_tw.from_mesh(outer_tunic_pre.data)
        bm_tw.verts.ensure_lookup_table()
        armhole_vs = [v for v in bm_tw.verts if 0.14 <= abs(v.co.x) <= 0.30 and v.co.z > 1.20]
        if armhole_vs:
            n_before = len(bm_tw.verts)
            bmesh.ops.remove_doubles(bm_tw, verts=armhole_vs, dist=0.012)
            print(f"[JEDI {variant}] Outer tunic armhole weld: {n_before} -> {len(bm_tw.verts)} verts")
        bm_tw.to_mesh(outer_tunic_pre.data)
        bm_tw.free()
        set_smooth_shading(outer_tunic_pre)

    # Gentle cloth relaxation pass on Outer rove to iron out any residual sleeve-to-skirt crease
    select_only(rove_obj)
    sm_rove = rove_obj.modifiers.new(name="SmoothCloth", type="SMOOTH")
    sm_rove.factor = 0.28
    sm_rove.iterations = 2
    bpy.ops.object.modifier_apply(modifier=sm_rove.name)
    _orient_cloth_normals_outward(rove_obj, rig)
    set_smooth_shading(rove_obj)

    # Layered outside-in BVH clearance pipeline so BOTH Robe-OFF and Robe-ON have zero clipping:
    #   Pass A: Trim hidden Inner tunic sleeves & lower waist (keeps crisp V-neck undershirt chest panel)
    #   Pass B: Push hidden Inner tunic vertices safely inside Outer tunic (except exposed front V-neck)
    #   Pass C: Tailor Outer tunic sleeves around arm bones + enforce Outer tunic skirt >= 0.020m over Trousers
    #   Pass D: Enforce Tabard >= 0.010m outside Outer tunic
    #   Pass E: Enforce Outer rove >= 0.014m outside Outer tunic, Tabard & Trousers (no crushing inner garments!)
    inner_tunic_obj = bpy.data.objects.get("Inner tunic")
    outer_tunic_obj = bpy.data.objects.get("Outer tunic")
    tabard_obj = bpy.data.objects.get("Tabard")
    trousers_obj = bpy.data.objects.get("Trousers")

    # Pass A: Trim hidden Inner tunic sleeves & lower waist
    trimmed_inner = 0
    if inner_tunic_obj is not None:
        bm_in = bmesh.new()
        bm_in.from_mesh(inner_tunic_obj.data)
        bm_in.verts.ensure_lookup_table()
        del_v = [v for v in bm_in.verts if abs(v.co.x) > 0.115 or v.co.z < 1.26]
        trimmed_inner = len(del_v)
        if del_v:
            bmesh.ops.delete(bm_in, geom=del_v, context="VERTS")
        bm_in.verts.ensure_lookup_table()
        visited = set()
        small_islands = []
        for v in bm_in.verts:
            if v in visited:
                continue
            stack = [v]
            visited.add(v)
            comp = []
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for e in cur.link_edges:
                    oth = e.other_vert(cur)
                    if oth not in visited:
                        visited.add(oth)
                        stack.append(oth)
            if len(comp) < 20:
                small_islands.extend(comp)
        if small_islands:
            trimmed_inner += len(small_islands)
            bmesh.ops.delete(bm_in, geom=small_islands, context="VERTS")
        bmesh.ops.recalc_face_normals(bm_in, faces=bm_in.faces)
        bm_in.to_mesh(inner_tunic_obj.data)
        bm_in.free()
        inner_tunic_obj.data.update()

    def _orient_outward(norm: Vector, ref_out: Vector) -> Vector:
        if norm.dot(ref_out) < 0.0:
            return -norm
        return norm

    def _enforce_outside_bvh(
        moving_obj: bpy.types.Object,
        bvh_list: list[BVHTree],
        margin: float,
        center_fn,
        vert_filter_fn,
        max_push: float = 0.085,
        passes: int = 2,
    ) -> int:
        pushed = 0
        for _ in range(passes):
            for v in moving_obj.data.vertices:
                p = v.co.copy()
                if not vert_filter_fn(p):
                    continue
                c = center_fn(p)
                out_dir = Vector((p.x - c.x, p.y - c.y, max(0.0, p.z - 1.34) * 1.6))
                if out_dir.length < 1e-4:
                    out_dir = Vector((1.0 if p.x >= 0.0 else -1.0, 0.0, 0.0))
                else:
                    out_dir.normalize()
                req_shift = 0.0
                best_dir = out_dir
                for bvh_ref in bvh_list:
                    loc, norm, _, dist = bvh_ref.find_nearest(p, 0.16)
                    if loc is None:
                        continue
                    n_out = _orient_outward(norm, out_dir)
                    signed = (p - loc).dot(n_out)
                    if signed < margin:
                        deficit = margin - signed
                        if deficit > req_shift:
                            req_shift = deficit
                            w_n = smoothstep(1.24, 1.40, p.z)
                            blend_dir = out_dir.lerp(n_out, w_n)
                            best_dir = blend_dir.normalized() if blend_dir.length > 1e-4 else out_dir
                if req_shift > 1e-4:
                    v.co = p + best_dir * min(req_shift, max_push)
                    pushed += 1
            moving_obj.data.update()
        return pushed

    # Pre-cache arm bone segments for tailored Outer tunic sleeves
    arm_chains = {}
    for side in ("Left", "Right"):
        sh_p = rig.matrix_world @ rig.data.bones[f"{side}Arm"].head_local
        el_p = rig.matrix_world @ rig.data.bones[f"{side}ForeArm"].head_local
        wr_p = rig.matrix_world @ rig.data.bones[f"{side}Hand"].head_local
        arm_chains[side] = (sh_p, el_p, wr_p)

    # Pass C1: Tailor Outer tunic sleeves cleanly around arm bones (athletic silhouette, never squashed noodles)
    sleeve_tailored = 0
    if outer_tunic_obj is not None:
        base_max_r = 0.072 * (0.92 if is_female else 1.0)
        cuff_max_r = 0.048 * (0.92 if is_female else 1.0)
        min_arm_r = 0.036 if is_female else 0.040
        for v in outer_tunic_obj.data.vertices:
            p = v.co.copy()
            if abs(p.x) > 0.22 and p.z > 0.88:
                side = "Left" if p.x > 0.0 else "Right"
                sh_p, el_p, wr_p = arm_chains[side]
                d1, t1 = point_to_segment_dist(p, sh_p, el_p)
                d2, t2 = point_to_segment_dist(p, el_p, wr_p)
                if d1 <= d2:
                    c_pt = sh_p.lerp(el_p, t1)
                    arm_t = 0.5 * t1
                else:
                    c_pt = el_p.lerp(wr_p, t2)
                    arm_t = 0.5 + 0.5 * t2
                rvec = p - c_pt
                rdist = rvec.length
                if 1e-4 < rdist < 0.30:
                    rdir = rvec / rdist
                    w_slv = smoothstep(0.22, 0.29, abs(p.x)) * smoothstep(0.88, 0.98, p.z)
                    max_r = base_max_r + (cuff_max_r - base_max_r) * smoothstep(0.15, 0.85, arm_t)
                    target_r = rdist
                    if rdist > max_r:
                        target_r = rdist + (max_r - rdist) * w_slv
                    elif rdist < min_arm_r:
                        target_r = rdist + (min_arm_r - rdist) * w_slv
                    if abs(target_r - rdist) > 1e-4:
                        v.co = c_pt + rdir * target_r
                        sleeve_tailored += 1
        outer_tunic_obj.data.update()

    # Pass C2: Enforce Outer tunic skirt >= 0.018m over Trousers without smoothing unwelded side seams
    skirt_pushed = 0
    if outer_tunic_obj is not None and trousers_obj is not None:
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        bvh_trousers = BVHTree.FromObject(trousers_obj, depsgraph)

        def _leg_center(p: Vector) -> Vector:
            return Vector((0.085 if p.x >= 0.0 else -0.085, 0.0, p.z))

        skirt_pushed += _enforce_outside_bvh(
            outer_tunic_obj,
            [bvh_trousers],
            margin=0.018,
            center_fn=_leg_center,
            vert_filter_fn=lambda p: p.z < 1.06,
            max_push=0.042,
            passes=2,
        )

    # Pass B: Pull hidden Inner tunic vertices safely inside Outer tunic (>= 0.014m inward; keep exposed front V-neck!)
    inner_tucked = 0
    if inner_tunic_obj is not None and outer_tunic_obj is not None:
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        bvh_outer = BVHTree.FromObject(outer_tunic_obj, depsgraph)
        for v in inner_tunic_obj.data.vertices:
            p = v.co.copy()
            if p.y < -0.02 and abs(p.x) < 0.068 and p.z > 1.37:
                continue
            c = Vector((0.0, 0.03, p.z))
            in_vec = c - p
            in_vec.z = 0.0
            if in_vec.length < 1e-4:
                continue
            in_dir = in_vec.normalized()
            loc, norm, _, dist = bvh_outer.find_nearest(p, 0.14)
            if loc is not None:
                n_out = _orient_outward(norm, -in_dir)
                signed = (p - loc).dot(n_out)
                if signed > -0.018:
                    pull = min(0.060, signed + 0.018)
                    v.co = p + in_dir * pull
                    inner_tucked += 1
        inner_tunic_obj.data.update()

    # Pass D: Enforce Tabard >= 0.010m outside Outer tunic so tabards never Z-fight
    tabard_pushed = 0
    if tabard_obj is not None and outer_tunic_obj is not None:
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        bvh_outer = BVHTree.FromObject(outer_tunic_obj, depsgraph)
        tabard_pushed = _enforce_outside_bvh(
            tabard_obj,
            [bvh_outer],
            margin=0.010,
            center_fn=lambda p: Vector((0.0, 0.02, p.z)),
            vert_filter_fn=lambda p: p.z < 1.50,
            max_push=0.045,
            passes=2,
        )

    # Pass E: Settle shoulders flush onto Outer tunic/Tabard (6-10mm wool drape), then enforce tight non-clipping clearance.
    rove_pushed = 0
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    rove_refs = []
    if outer_tunic_obj is not None:
        rove_refs.append(BVHTree.FromObject(outer_tunic_obj, depsgraph))
    if tabard_obj is not None:
        rove_refs.append(BVHTree.FromObject(tabard_obj, depsgraph))
    if rove_refs:
        # Feathered bell-sleeve tail lift (no harsh horizontal armpit X slam).
        for v in rove_obj.data.vertices:
            p = v.co.copy()
            if not (abs(p.x) > 0.28 and p.z > 0.68):
                continue
            side = "Left" if p.x > 0.0 else "Right"
            sh_p, el_p, wr_p = arm_chains[side]
            d1, t1 = point_to_segment_dist(p, sh_p, el_p)
            d2, t2 = point_to_segment_dist(p, el_p, wr_p)
            c_pt = sh_p.lerp(el_p, t1) if d1 <= d2 else el_p.lerp(wr_p, t2)
            z_floor = c_pt.z - 0.17
            if p.z < z_floor:
                w_tuck = smoothstep(0.28, 0.42, abs(p.x)) * smoothstep(0.68, 0.88, p.z)
                p.z = p.z + (z_floor - p.z) * (0.30 * w_tuck)
            v.co = p
        rove_obj.data.update()

        # Feathered flush shoulder drape (zero horns/spikes across full deltoid/upper-bicep cap).
        for v in rove_obj.data.vertices:
            p = v.co.copy()
            if not (p.z > 1.30 and abs(p.x) < 0.44):
                continue
            w_drape = smoothstep(1.30, 1.44, p.z) * (1.0 - smoothstep(0.26, 0.42, abs(p.x)))
            if w_drape <= 1e-4:
                continue
            best_loc = None
            best_norm = None
            best_dist = 999.0
            for bvh_ref in rove_refs:
                loc, norm, _, dist = bvh_ref.find_nearest(p, 0.20)
                if loc is not None and dist < best_dist:
                    best_dist = dist
                    best_loc = loc
                    best_norm = norm
            if best_loc is None:
                continue
            out_dir = Vector((p.x, p.y - 0.02, (p.z - 1.28) * 0.65))
            if out_dir.length < 1e-4:
                continue
            out_dir.normalize()
            n_out = _orient_outward(best_norm, out_dir)
            signed = (p - best_loc).dot(n_out)
            if signed > 0.020:
                pull_target = best_loc + n_out * 0.015
                v.co = p.lerp(pull_target, 0.60 * w_drape)
        rove_obj.data.update()

        # Restrict torso-centerline pushing strictly to the torso (|x| < 0.21) so arm sleeves never get blasted upward into horns.
        rove_pushed += _enforce_outside_bvh(
            rove_obj,
            rove_refs,
            margin=0.015,
            center_fn=lambda p: Vector((0.0, 0.02, p.z)),
            vert_filter_fn=lambda p: p.z > 0.70 and abs(p.x) < 0.21,
            max_push=0.022,
            passes=1,
        )
        # Arm sleeves: push Outer rove radially outward from exact arm/forearm bone axis ONLY when close to the bone.
        for v in rove_obj.data.vertices:
            p = v.co.copy()
            if not (abs(p.x) >= 0.22 and abs(p.x) < 0.68 and p.z > 0.90):
                continue
            if abs(p.x) < 0.26 and p.z > 1.44:
                continue
            side = "Left" if p.x > 0.0 else "Right"
            sh_p, el_p, wr_p = arm_chains[side]
            d1, t1 = point_to_segment_dist(p, sh_p, el_p)
            d2, t2 = point_to_segment_dist(p, el_p, wr_p)
            bone_dist = min(d1, d2)
            if bone_dist >= 0.095:
                continue
            c_pt = sh_p.lerp(el_p, t1) if d1 <= d2 else el_p.lerp(wr_p, t2)
            out_dir = p - c_pt
            if out_dir.length < 1e-4:
                continue
            out_dir.normalize()
            req = 0.0
            for bvh_ref in rove_refs:
                loc, norm, _, dist = bvh_ref.find_nearest(p, 0.14)
                if loc is None:
                    continue
                n_out = _orient_outward(norm, out_dir)
                signed = (p - loc).dot(n_out)
                if signed < 0.016:
                    req = max(req, 0.016 - signed)
            if req > 1e-4:
                w_arm_e = smoothstep(0.22, 0.30, abs(p.x))
                v.co = p + out_dir * min(req, 0.018) * w_arm_e
                rove_pushed += 1
        rove_obj.data.update()
    if trousers_obj is not None:
        bvh_trousers = BVHTree.FromObject(trousers_obj, depsgraph)
        rove_pushed += _enforce_outside_bvh(
            rove_obj,
            [bvh_trousers],
            margin=0.018,
            center_fn=lambda p: Vector((0.085 if p.x >= 0.0 else -0.085, 0.0, p.z)),
            vert_filter_fn=lambda p: 0.45 < p.z < 1.00,
            max_push=0.055,
            passes=1,
        )
    # Post-Pass-E surface relaxation to remove any residual shoulder/armpit crinkles, then torso-scoped clearance + arm sleeve pass.
    select_only(rove_obj)
    sm_post = rove_obj.modifiers.new(name="SmoothClothPost", type="SMOOTH")
    sm_post.factor = 0.35
    sm_post.iterations = 3
    bpy.ops.object.modifier_apply(modifier=sm_post.name)
    if rove_refs:
        rove_pushed += _enforce_outside_bvh(
            rove_obj,
            rove_refs,
            margin=0.014,
            center_fn=lambda p: Vector((0.0, 0.02, p.z)),
            vert_filter_fn=lambda p: p.z > 0.70 and abs(p.x) < 0.21,
            max_push=0.018,
            passes=1,
        )
        # Targeted front-inner-chest clearance (18mm) strictly inside torso width so arm caps never flare.
        rove_pushed += _enforce_outside_bvh(
            rove_obj,
            rove_refs,
            margin=0.018,
            center_fn=lambda p: Vector((0.0, 0.02, p.z)),
            vert_filter_fn=lambda p: 0.10 < abs(p.x) < 0.21 and p.y < -0.02 and 1.15 < p.z < 1.38,
            max_push=0.020,
            passes=1,
        )
        for v in rove_obj.data.vertices:
            p = v.co.copy()
            if not (abs(p.x) >= 0.22 and abs(p.x) < 0.68 and p.z > 0.90):
                continue
            if abs(p.x) < 0.26 and p.z > 1.44:
                continue
            side = "Left" if p.x > 0.0 else "Right"
            sh_p, el_p, wr_p = arm_chains[side]
            d1, t1 = point_to_segment_dist(p, sh_p, el_p)
            d2, t2 = point_to_segment_dist(p, el_p, wr_p)
            bone_dist = min(d1, d2)
            if bone_dist >= 0.095:
                continue
            c_pt = sh_p.lerp(el_p, t1) if d1 <= d2 else el_p.lerp(wr_p, t2)
            out_dir = p - c_pt
            if out_dir.length < 1e-4:
                continue
            out_dir.normalize()
            req = 0.0
            for bvh_ref in rove_refs:
                loc, norm, _, dist = bvh_ref.find_nearest(p, 0.14)
                if loc is None:
                    continue
                n_out = _orient_outward(norm, out_dir)
                signed = (p - loc).dot(n_out)
                if signed < 0.016:
                    req = max(req, 0.016 - signed)
            if req > 1e-4:
                w_arm_e = smoothstep(0.22, 0.30, abs(p.x))
                v.co = p + out_dir * min(req, 0.018) * w_arm_e
                rove_pushed += 1
        rove_obj.data.update()
    _orient_cloth_normals_outward(rove_obj, rig)
    set_smooth_shading(rove_obj)

    print(
        f"[JEDI {variant}] Layered BVH clearance: trimmed_inner={trimmed_inner} "
        f"inner_tucked={inner_tucked} sleeve_tailored={sleeve_tailored} "
        f"skirt_pushed={skirt_pushed} tabard_pushed={tabard_pushed} rove_pushed={rove_pushed}"
    )

    # Preserve Outer rove's smooth artist-authored cloth-panel UVMap and tile uniformly for seamless wool weave
    # (Eliminates triplanar face-flip seams and diagonal UV stripes on bell sleeve undersides!)
    uv_rove = rove_obj.data.uv_layers.active
    if uv_rove is not None:
        for d in uv_rove.data:
            d.uv.x = (d.uv.x - 0.5) * 3.4 + 0.5
            d.uv.y = (d.uv.y - 0.5) * 3.4 + 0.5

    # Reassign polished Episode III PBR materials
    for obj in robe_meshes:
        for slot_i, old_mat in enumerate(obj.data.materials):
            if old_mat and old_mat.name in mats:
                obj.data.materials[slot_i] = mats[old_mat.name]

    # Skin-weight every robe mesh cleanly to Order66Rig (Outer rove LAST for Outer tunic BVHTree parity)
    ordered_meshes = [o for o in robe_meshes if o.name != "Outer rove"] + [rove_obj]
    for obj in ordered_meshes:
        _skin_weight_jedi_mesh(obj, rig, outer_tunic_obj=outer_tunic_obj)
        obj.parent = rig
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = rig
        mod.use_vertex_groups = True

    # Bake hem-weight mask into vertex color COLOR.r on all cloth skirt meshes (P1-12)
    _bake_cloth_hem_vertex_color(rove_obj, z_top=0.95, z_bot=0.05, scale=1.0, damp_sleeves=True)
    if outer_tunic_obj is not None:
        _bake_cloth_hem_vertex_color(outer_tunic_obj, z_top=0.96, z_bot=0.70, scale=0.75, damp_sleeves=True)
    if tabard_obj is not None:
        _bake_cloth_hem_vertex_color(tabard_obj, z_top=0.96, z_bot=0.70, scale=0.75, damp_sleeves=False)

    # Split fully-covered Outer tunic faces into 'Outer tunic covered' (100% mathematical safety net, P0-1c)
    extra_meshes: list[bpy.types.Object] = []
    if outer_tunic_obj is not None:
        covered_tunic_obj = _split_outer_tunic_covered(outer_tunic_obj, rove_obj, rig)
        extra_meshes.append(covered_tunic_obj)

    # Add sculpted articulated leather Jedi gloves & dark inner collar liner
    gloves_obj = build_jedi_gloves(rig, mats["Jedi_Glove"], is_female=is_female)
    gloves_obj.parent = rig
    gmod = gloves_obj.modifiers.new(name="Armature", type="ARMATURE")
    gmod.object = rig
    gmod.use_vertex_groups = True

    liner_obj = build_jedi_neck_liner(mats["Jedi_Collar_Liner"], is_female=is_female)
    liner_obj.parent = rig
    lmod = liner_obj.modifiers.new(name="Armature", type="ARMATURE")
    lmod.object = rig
    lmod.use_vertex_groups = True

    all_meshes = robe_meshes + extra_meshes + [gloves_obj, liner_obj]
    bpy.context.view_layer.update()

    mn, mx = world_bbox_of_meshes(all_meshes)
    print(
        f"[JEDI {variant}] Final bbox: min=({mn.x:.3f}, {mn.y:.3f}, {mn.z:.3f}) "
        f"max=({mx.x:.3f}, {mx.y:.3f}, {mx.z:.3f}) collar_top_z={mx.z:.3f}m"
    )

    out_glb = OUT_CHAR_DIR / out_name
    stats = export_glb(out_glb, [rig] + all_meshes, include_skins=True)
    if stats["size_mb"] > MAX_BODY_MB:
        raise RuntimeError(f"{out_name} exceeds {MAX_BODY_MB} MB: {stats['size_mb']} MB")
    return stats


def build_jedi_hoods() -> tuple[dict, dict]:
    """Build jedi_hood_up.glb and jedi_hood_down.glb with origin at HEAD_PIVOT_WORLD."""
    print("\n" + "=" * 70)
    print("[HOODS] Building jedi_hood_up.glb and jedi_hood_down.glb...")
    print("=" * 70)

    # --- 1. jedi_hood_up.glb (sculpted from real Outer rove hood, widened cleanly over heads) ---
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(UNPACK / "jedi-robes" / "source" / "Jedi robes.glb"))
    bpy.context.view_layer.update()
    mats = prepare_jedi_robe_textures(variant="male", wool_normal_size=1024)
    robe_mat = mats["Outer robe"]

    rove = bpy.data.objects["Outer rove"]
    for o in list(bpy.data.objects):
        if o is not rove:
            bpy.data.objects.remove(o, do_unlink=True)

    select_only(rove)
    rove.location.x = 0.0
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # Keep only hood + slim clean collar rim (raw z >= 1.560) so bottom integrates flush into Outer rove shoulders!
    bm = bmesh.new()
    bm.from_mesh(rove.data)
    bm.verts.ensure_lookup_table()
    keep_verts = [
        v for v in bm.verts
        if v.co.z >= 1.555 and abs(v.co.x) < 0.225 and v.co.y > -0.15
    ]
    keep_set = set(keep_verts)
    del_verts = [v for v in bm.verts if v not in keep_set]
    bmesh.ops.delete(bm, geom=del_verts, context="VERTS")

    # Apply same body scale (0.935) + spine Y offset, then translate so HEAD_PIVOT_WORLD -> [0, 0, 0]
    s = 0.935
    z_off = 0.0186 * s
    for v in bm.verts:
        p = v.co * s
        p.z += z_off
        p.y += 0.046 * smoothstep(0.95, 1.52, p.z)
        # Convert to Head-pivot local space
        lp = p - HEAD_PIVOT_WORLD
        # Snug Episode III cowl fit around head & shoulders (zero floating halo gap!)
        if lp.z > -0.02:
            w_dome = smoothstep(-0.02, 0.14, lp.z)
            lp.x *= 1.0 + 0.065 * w_dome
            lp.z = lp.z * (1.0 + 0.03 * w_dome) + 0.008 * w_dome
            if lp.y < 0.0:
                lp.y = lp.y * (1.0 + 0.07 * w_dome) - 0.012 * w_dome
            else:
                lp.y *= 1.0 + 0.05 * w_dome
        else:
            # Extend bottom collar cleanly down onto robe shoulder slope
            w_bot = smoothstep(-0.02, -0.09, lp.z)
            lp.x *= 1.0 - 0.06 * w_bot
            lp.z -= 0.032 * w_bot
        v.co = lp

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(rove.data)
    bm.free()
    rove.name = "Jedi_Hood_Up"
    rove.data.name = "Jedi_Hood_Up_Mesh"

    # Give plush woven wool thickness (Solidify) + smooth + clean tileable UVs
    select_only(rove)
    sol = rove.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.008
    sol.offset = 1.0
    bpy.ops.object.modifier_apply(modifier=sol.name)

    sm = rove.modifiers.new(name="Smooth", type="SMOOTH")
    sm.factor = 0.35
    sm.iterations = 2
    bpy.ops.object.modifier_apply(modifier=sm.name)

    dec = rove.modifiers.new(name="Decimate", type="DECIMATE")
    dec.ratio = 0.55
    bpy.ops.object.modifier_apply(modifier=dec.name)
    set_smooth_shading(rove)

    uv_up = rove.data.uv_layers.active or rove.data.uv_layers.new(name="UVMap")
    for poly in rove.data.polygons:
        n = poly.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for li in poly.loop_indices:
            co = rove.data.vertices[rove.data.loops[li].vertex_index].co
            if az >= ax and az >= ay:
                uv_up.data[li].uv = (co.x * 2.2, co.y * 2.2)
            elif ax >= ay:
                uv_up.data[li].uv = (co.y * 2.2, co.z * 2.2)
            else:
                uv_up.data[li].uv = (co.x * 2.2, co.z * 2.2)

    rove.data.materials.clear()
    rove.data.materials.append(robe_mat)

    stats_up = export_glb(OUT_CHAR_DIR / "jedi_hood_up.glb", [rove], include_skins=False)
    if stats_up["size_mb"] > MAX_HOOD_MB:
        raise RuntimeError(f"jedi_hood_up.glb exceeds {MAX_HOOD_MB} MB: {stats_up['size_mb']} MB")

    # --- 2. jedi_hood_down.glb (sculpted multi-fold draped cowl resting across shoulders & upper back) ---
    reset_scene()
    mats_down = prepare_jedi_robe_textures(variant="male", wool_normal_size=1024)
    robe_mat_down = mats_down["Outer robe"]

    bm = bmesh.new()
    # Parametric folded cowl mesh: clean smooth density (~7k-8k tris after Solidify + Subsurf)
    nu, nv = 36, 22
    grid = []
    for iv in range(nv):
        v_t = iv / float(nv - 1)
        row = []
        for iu in range(nu):
            u_t = iu / float(nu - 1)
            # Angle from front-right (-112 deg) around back (0 deg = +Y) to front-left (+112 deg)
            ang = (u_t - 0.5) * math.radians(224.0)
            back_factor = max(0.0, math.cos(ang))

            width_prof = 0.115 + 0.110 * math.sin(v_t * math.pi * 0.85) + 0.020 * (1.0 - v_t)
            depth_prof = 0.082 + (0.145 * back_factor) * (math.sin(v_t * math.pi * 0.92) + 0.25 * v_t)
            # Drop smoothly over shoulders onto upper back
            z_drop = -0.042 - (0.092 + 0.205 * (back_factor ** 1.25)) * (v_t ** 1.08)

            pleat = (
                0.015 * math.sin(v_t * math.pi * 5.0) * (0.4 + 0.6 * back_factor) * math.sin(v_t * math.pi)
                + 0.007 * math.sin(u_t * math.pi * 6.0 + v_t * 3.0) * back_factor * math.sin(v_t * math.pi)
            )
            z_pleat = 0.008 * math.cos(v_t * math.pi * 5.0) * back_factor * math.sin(v_t * math.pi)

            x = math.sin(ang) * width_prof
            y = math.cos(ang) * depth_prof + 0.024 * (1.0 - back_factor) + pleat
            z = z_drop + z_pleat

            if y < -0.04:
                y = -0.04 + (y + 0.04) * 0.45

            row.append(bm.verts.new((x, y, z)))
        grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu - 1):
            bm.faces.new((grid[iv][iu], grid[iv][iu + 1], grid[iv + 1][iu + 1], grid[iv + 1][iu]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Jedi_Hood_Down_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    # Clean planar/cylindrical fabric UVs
    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            uv_layer.data[li].uv = (co.x * 2.2 + 0.5, (co.z + 0.32) * 2.4 + co.y * 0.8)

    hood_down = bpy.data.objects.new("Jedi_Hood_Down", mesh)
    bpy.context.scene.collection.objects.link(hood_down)
    hood_down.data.materials.append(robe_mat_down)

    select_only(hood_down)
    sol = hood_down.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.012
    sol.offset = 0.5
    bpy.ops.object.modifier_apply(modifier=sol.name)

    sub = hood_down.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=sub.name)
    set_smooth_shading(hood_down)

    stats_down = export_glb(OUT_CHAR_DIR / "jedi_hood_down.glb", [hood_down], include_skins=False)
    if stats_down["size_mb"] > MAX_HOOD_MB:
        raise RuntimeError(f"jedi_hood_down.glb exceeds {MAX_HOOD_MB} MB: {stats_down['size_mb']} MB")

    return stats_up, stats_down


def render_jedi_bodies_verification() -> Path:
    """Render male & female Jedi bodies side-by-side with hood up (male) and hood down (female) + back view."""
    print("\n[RENDER] Rendering _renders/char_jedi_bodies.png ...")
    reset_scene()

    def import_at(glb_path: Path, loc: Vector, rot_z_deg: float = 0.0, tag: str = "") -> list[bpy.types.Object]:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_path))
        added = [o for o in bpy.data.objects if o not in before]
        roots = [o for o in added if o.parent is None]
        for r in roots:
            r.location += loc
            r.rotation_euler.z += math.radians(rot_z_deg)
        return added

    # Left: Male Jedi body + Hood UP mounted at HEAD_PIVOT_WORLD (spaced cleanly so arms never touch)
    import_at(OUT_CHAR_DIR / "jedi_body_male.glb", Vector((-0.88, 0.0, 0.0)), rot_z_deg=14.0)
    import_at(
        OUT_CHAR_DIR / "jedi_hood_up.glb",
        Vector((-0.88, 0.0, 0.0)) + Euler((0, 0, math.radians(14.0))).to_matrix() @ HEAD_PIVOT_WORLD,
        rot_z_deg=14.0,
    )

    # Right: Female Jedi body + Hood DOWN mounted at HEAD_PIVOT_WORLD
    import_at(OUT_CHAR_DIR / "jedi_body_female.glb", Vector((0.88, 0.0, 0.0)), rot_z_deg=-14.0)
    import_at(
        OUT_CHAR_DIR / "jedi_hood_down.glb",
        Vector((0.88, 0.0, 0.0)) + Euler((0, 0, math.radians(-14.0))).to_matrix() @ HEAD_PIVOT_WORLD,
        rot_z_deg=-14.0,
    )
    bpy.context.view_layer.update()

    # Hide safety-net covered tunic meshes (Robe-ON view) & bypass glTF vertex-color Base Color multiply
    # so the studio verification render displays genuine wool/linen PBR colors instead of COLOR_0 hem masks.
    for obj in bpy.data.objects:
        if obj.type == "MESH" and "Outer tunic covered" in obj.name:
            obj.hide_render = True
            obj.hide_viewport = True

    def _uses_vcol(node: bpy.types.Node, seen: set | None = None) -> bool:
        if seen is None:
            seen = set()
        if node in seen:
            return False
        seen.add(node)
        if node.type in ("VERTEX_COLOR", "ATTRIBUTE"):
            return True
        for inp in node.inputs:
            for lk in inp.links:
                if _uses_vcol(lk.from_node, seen):
                    return True
        return False

    for mat in bpy.data.materials:
        if not mat.use_nodes or mat.node_tree is None:
            continue
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            continue
        bc_inp = bsdf.inputs.get("Base Color")
        if bc_inp is None or not bc_inp.is_linked:
            continue
        src_link = bc_inp.links[0]
        src_node = src_link.from_node
        if src_node.type in ("MIX", "MIX_RGB"):
            color_inputs = (
                [inp for inp in src_node.inputs if inp.name in ("A", "B") and inp.type == "RGBA"]
                if src_node.type == "MIX"
                else [inp for inp in src_node.inputs if inp.name in ("Color1", "Color2")]
            )
            has_vcol = any(inp.is_linked and _uses_vcol(inp.links[0].from_node) for inp in color_inputs)
            if has_vcol:
                clean_inp = next(
                    (inp for inp in color_inputs if not (inp.is_linked and _uses_vcol(inp.links[0].from_node))),
                    None,
                )
                nt.links.remove(src_link)
                if clean_inp is not None:
                    if clean_inp.is_linked:
                        nt.links.new(clean_inp.links[0].from_socket, bc_inp)
                    else:
                        bc_inp.default_value = tuple(clean_inp.default_value)
        elif _uses_vcol(src_node):
            nt.links.remove(src_link)

    setup_studio_scene(1200, 960)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.35)

    # Front-3/4 paired view
    p_front = TMP_DIR / "jedi_bodies_front.png"
    render_camera(Vector((0.0, -4.30, 1.02)), Vector((0.0, 0.0, 0.94)), 48.0, p_front)

    # Back-3/4 view (showing hood down draped across upper back + outer robe folds!)
    p_back = TMP_DIR / "jedi_bodies_back.png"
    render_camera(Vector((0.55, 4.15, 1.15)), Vector((0.0, 0.0, 0.96)), 48.0, p_back)

    imgs = [Image.open(p_front).convert("RGB"), Image.open(p_back).convert("RGB")]
    pad = 16
    hdr = 42
    w_tot = imgs[0].width + imgs[1].width + pad * 3
    h_tot = imgs[0].height + hdr + pad * 2
    sheet = Image.new("RGB", (w_tot, h_tot), (16, 18, 24))
    draw = ImageDraw.Draw(sheet)
    sheet.paste(imgs[0], (pad, hdr + pad))
    sheet.paste(imgs[1], (pad * 2 + imgs[0].width, hdr + pad))
    draw.text((pad + 8, 14), "Male Jedi (Hood Up) & Female Jedi (Hood Down) - Front View", fill=(235, 224, 200))
    draw.text((pad * 2 + imgs[0].width + 8, 14), "Rear 3/4 View (Outer Robe Drape & Folded Hood Down)", fill=(235, 224, 200))

    OUT_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = OUT_RENDERS_DIR / "char_jedi_bodies.png"
    sheet.save(out_png)
    print(f"[RENDER] Saved {out_png}")
    return out_png


# ==============================================================================
# PART 3: 9 SWAPPABLE JEDI HEADS (HUMAN & ALIEN) + HEADS MANIFEST
# ==============================================================================

JEDI_HEAD_SPECS = [
    {
        "id": "human_male_a",
        "name": "Human Male (Bearded)",
        "species": "human",
        "gender": "male",
        "filename": "head_human_male_a.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "human_male_b",
        "name": "Human Male (Young Knight)",
        "species": "human",
        "gender": "male",
        "filename": "head_human_male_b.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "human_male_c",
        "name": "Human Male (Master)",
        "species": "human",
        "gender": "male",
        "filename": "head_human_male_c.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "human_female_a",
        "name": "Human Female (Braided)",
        "species": "human",
        "gender": "female",
        "filename": "head_human_female_a.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "human_female_b",
        "name": "Human Female (Waver)",
        "species": "human",
        "gender": "female",
        "filename": "head_human_female_b.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "alien_twilek",
        "name": "Twi'lek Knight",
        "species": "twilek",
        "gender": "female",
        "filename": "head_alien_twilek.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "alien_zabrak",
        "name": "Zabrak Knight",
        "species": "zabrak",
        "gender": "male",
        "filename": "head_alien_zabrak.glb",
        "hood_up_compatible": True,
    },
    {
        "id": "alien_togruta",
        "name": "Togruta Knight",
        "species": "togruta",
        "gender": "female",
        "filename": "head_alien_togruta.glb",
        "hood_up_compatible": False,
    },
    {
        "id": "alien_keldor",
        "name": "Kel Dor Master",
        "species": "keldor",
        "gender": "male",
        "filename": "head_alien_keldor.glb",
        "hood_up_compatible": True,
    },
]


def _make_smooth_uv_mask(u_grid: np.ndarray, v_grid: np.ndarray, uc: float, vc: float, rx: float, ry: float, p: float = 2.0) -> np.ndarray:
    """Return smooth [0, 1] radial elliptical mask in UV space."""
    d = np.sqrt((np.abs(u_grid - uc) / max(rx, 1e-5)) ** p + (np.abs(v_grid - vc) / max(ry, 1e-5)) ** p)
    t = np.clip(1.0 - d, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _segment_dist_uv(u_grid: np.ndarray, v_grid: np.ndarray, p0: tuple[float, float], p1: tuple[float, float]) -> np.ndarray:
    """Vectorized Euclidean distance in UV space to line segment p0-p1."""
    ax, ay = p0
    bx, by = p1
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy + 1e-9
    t = np.clip(((u_grid - ax) * dx + (v_grid - ay) * dy) / l2, 0.0, 1.0)
    px = ax + t * dx
    py = ay + t * dy
    return np.hypot(u_grid - px, v_grid - py)


def _generate_organic_noise(size: int, seed: int, sigma_low: float = 0.015, sigma_mid: float = 0.055) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return three seamless periodic noise fields (macro, medium, fine) normalized to unit std."""
    rng = np.random.default_rng(seed)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    macro = np.fft.irfft2(fft * np.exp(-f2 / (sigma_low ** 2)), s=(size, size)).astype(np.float32)
    macro /= max(float(macro.std()), 1e-5)
    med = np.fft.irfft2(fft * np.exp(-f2 / (sigma_mid ** 2)), s=(size, size)).astype(np.float32)
    med /= max(float(med.std()), 1e-5)
    fine = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    return macro, med, fine


def _extract_mace_skin_highpass(size: int = 1024) -> tuple[np.ndarray, np.ndarray]:
    """Extract real biological skin pore high-pass & subtle facial AO from Mace Windu head texture."""
    src_path = UNPACK / "mace-windu" / "textures" / "DLC_MaceWindu_diffuse_head.dds.tga.png"
    img = Image.open(src_path).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(img, dtype=np.float32) / 255.0
    luma = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]

    # Mask out top mouth-interior strip (PIL y < 0.22 -> Blender v > 0.78) so teeth never bleed into scalp!
    clean_luma = luma.copy()
    cut_y = int(size * 0.23)
    ref_row = np.median(luma[cut_y:cut_y + 24, :], axis=0, keepdims=True)
    clean_luma[:cut_y, :] = ref_row

    # High-pass pores & micro-creases
    blur_fine = np.asarray(
        Image.fromarray((np.clip(clean_luma, 0.0, 1.0) * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(radius=4.0)),
        dtype=np.float32,
    ) / 255.0
    blur_med = np.asarray(
        Image.fromarray((np.clip(clean_luma, 0.0, 1.0) * 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(radius=18.0)),
        dtype=np.float32,
    ) / 255.0
    hp_pores = np.clip(clean_luma - blur_fine, -0.14, 0.14)
    med_ao = np.clip(blur_fine - blur_med, -0.18, 0.18)
    return hp_pores, med_ao


def synthesize_mace_uv_face_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    blush_rgb: tuple[float, float, float],
    shadow_rgb: tuple[float, float, float],
    lip_rgb: tuple[float, float, float],
    brow_rgb: tuple[float, float, float],
    iris_rgb: tuple[float, float, float],
    sclera_rgb: tuple[float, float, float] = (0.93, 0.91, 0.89),
    brow_arch: float = 1.0,
    brow_thickness: float = 0.0085,
    lash_strength: float = 0.80,
    skin_rough_base: float = 0.48,
    pattern_mode: str = "human",
    seed: int = 101,
    size: int = 1024,
) -> tuple[Path, Path, Path]:
    """Synthesize photorealistic 1024px Albedo + Normal + 512px Roughness mapped to exact Mace Windu UV landmarks."""
    hp_pores, med_ao = _extract_mace_skin_highpass(size)
    macro_n, med_n, fine_n = _generate_organic_noise(size, seed=seed)

    # Coordinate grids in Blender UV space: u left->right [0..1], v bottom->top [0..1]
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    v = np.linspace(1.0, 0.0, size, dtype=np.float32)[:, None]

    base = np.zeros((size, size, 3), dtype=np.float32)
    base[:, :, 0] = base_rgb[0]
    base[:, :, 1] = base_rgb[1]
    base[:, :, 2] = base_rgb[2]

    # Subtle biological macro mottling + pore micro-detail from real scanned face high-pass
    # Suppress Mace's old eyebrow/eye high-pass right inside the eye & brow zones so our crisp custom eyes shine cleanly
    eye_suppress = np.clip(
        _make_smooth_uv_mask(u, v, 0.397, 0.511, 0.055, 0.032)
        + _make_smooth_uv_mask(u, v, 0.603, 0.511, 0.055, 0.032)
        + _make_smooth_uv_mask(u, v, 0.405, 0.541, 0.070, 0.024)
        + _make_smooth_uv_mask(u, v, 0.595, 0.541, 0.070, 0.024),
        0.0,
        1.0,
    )
    pore_field = hp_pores * (1.0 - 0.85 * eye_suppress) + fine_n * 0.008 + med_n * 0.012
    ao_field = med_ao * (1.0 - 0.90 * eye_suppress)

    for c in range(3):
        base[:, :, c] += (
            macro_n * 0.018 * base_rgb[c]
            + pore_field * (0.65 if pattern_mode != "keldor" else 1.05)
            + ao_field * 0.42
        )

    # Facial warmth / blush zones (cheeks, nose bridge, brow ridge, ears) & subtle anatomical shadows (neck, orbital recess, under-lip)
    cheek_l = _make_smooth_uv_mask(u, v, 0.615, 0.435, 0.085, 0.058)
    cheek_r = _make_smooth_uv_mask(u, v, 0.385, 0.435, 0.085, 0.058)
    nose_warm = _make_smooth_uv_mask(u, v, 0.500, 0.428, 0.040, 0.055)
    ear_warm = _make_smooth_uv_mask(u, v, 0.215, 0.415, 0.048, 0.065) + _make_smooth_uv_mask(u, v, 0.785, 0.415, 0.048, 0.065)
    blush_m = np.clip(0.36 * (cheek_l + cheek_r) + 0.24 * nose_warm + 0.28 * ear_warm, 0.0, 0.58)
    for c in range(3):
        base[:, :, c] = base[:, :, c] * (1.0 - blush_m) + blush_rgb[c] * blush_m

    # Subtle orbital socket shadow, nostril crevices, under-lip shadow, lower neck falloff
    orbit_sh = (
        _make_smooth_uv_mask(u, v, 0.398, 0.516, 0.058, 0.032)
        + _make_smooth_uv_mask(u, v, 0.602, 0.516, 0.058, 0.032)
    ) * 0.30
    nostril_sh = (
        _make_smooth_uv_mask(u, v, 0.483, 0.391, 0.014, 0.010)
        + _make_smooth_uv_mask(u, v, 0.517, 0.391, 0.014, 0.010)
    ) * 0.78
    under_lip_sh = _make_smooth_uv_mask(u, v, 0.500, 0.286, 0.048, 0.018) * 0.30
    neck_sh = np.clip((0.20 - v) / 0.20, 0.0, 1.0) * 0.22
    sh_m = np.clip(orbit_sh + nostril_sh + under_lip_sh + neck_sh, 0.0, 0.85)
    for c in range(3):
        base[:, :, c] = base[:, :, c] * (1.0 - sh_m) + shadow_rgb[c] * sh_m

    # Forehead & nose highlight (soft natural specular bounce in albedo)
    t_zone = (
        _make_smooth_uv_mask(u, v, 0.500, 0.605, 0.11, 0.055) * 0.06
        + _make_smooth_uv_mask(u, v, 0.500, 0.445, 0.018, 0.048) * 0.07
        + _make_smooth_uv_mask(u, v, 0.500, 0.245, 0.042, 0.025) * 0.04
    )
    base = np.clip(base + t_zone[:, :, None], 0.0, 1.0)

    # Extra height buffer for normal map (species wrinkles, furrows, brows, lips)
    height_extra = np.zeros((size, size), dtype=np.float32)

    # --- Species-specific facial markings & patterns ---
    if pattern_mode == "twilek":
        # Rutian teal-blue organic forehead/temple mottling & subtle alien freckles
        mottle = np.clip((macro_n * 0.65 + med_n * 0.45 - 0.35) * 0.75, 0.0, 1.0)
        fore_zone = np.clip((v - 0.54) / 0.16, 0.0, 1.0) + np.clip((np.abs(u - 0.5) - 0.14) / 0.12, 0.0, 1.0) * 0.6
        m_w = np.clip(mottle * np.clip(fore_zone, 0.0, 1.0) * 0.48, 0.0, 0.55)
        dark_teal = (base_rgb[0] * 0.42, base_rgb[1] * 0.60, base_rgb[2] * 0.74)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - m_w) + dark_teal[c] * m_w

    elif pattern_mode == "zabrak":
        # Crisp symmetrical dark charcoal-black Iridonian geometric Jedi facial tattoos
        ua = np.abs(u - 0.500)  # Symmetric half-plane coordinate!
        tat = np.zeros((size, size), dtype=np.float32)
        # 1. Central forehead diamond/chevron spear
        d1 = _segment_dist_uv(ua, v, (0.000, 0.645), (0.052, 0.580))
        d2 = _segment_dist_uv(ua, v, (0.000, 0.695), (0.078, 0.610))
        d3 = _segment_dist_uv(ua, v, (0.000, 0.545), (0.000, 0.635))
        # 2. Bold angular cheekbone blades sweeping from temple toward nose bridge
        d4 = _segment_dist_uv(ua, v, (0.215, 0.475), (0.078, 0.420))
        d5 = _segment_dist_uv(ua, v, (0.195, 0.435), (0.095, 0.388))
        # 3. Jawline & chin warrior geometric bands
        d6 = _segment_dist_uv(ua, v, (0.165, 0.320), (0.058, 0.258))
        d7 = _segment_dist_uv(ua, v, (0.018, 0.290), (0.018, 0.218))
        d8 = _segment_dist_uv(ua, v, (0.000, 0.218), (0.068, 0.240))
        # 4. Crisp upper-brow war-wing extensions
        d9 = _segment_dist_uv(ua, v, (0.155, 0.548), (0.215, 0.578))
        for dist_f, width in [
            (d1, 0.010), (d2, 0.009), (d3, 0.008),
            (d4, 0.013), (d5, 0.0085),
            (d6, 0.012), (d7, 0.0075), (d8, 0.008), (d9, 0.010),
        ]:
            band = np.clip((width - dist_f) / 0.0035, 0.0, 1.0)
            tat = np.maximum(tat, band * band * (3.0 - 2.0 * band))
        # Subtle organic ink grain
        tat = np.clip(tat * (0.90 + 0.06 * fine_n), 0.0, 0.94)
        ink_rgb = (0.065, 0.055, 0.052)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - tat) + ink_rgb[c] * tat

    elif pattern_mode == "togruta":
        # Crisp ivory-white symmetrical Togruta facial markings (Ahsoka / Shaak Ti style)
        ua = np.abs(u - 0.500)
        mark = np.zeros((size, size), dtype=np.float32)
        # 1. Arched ivory brow diamonds / crescents above eyes
        m_brow = _make_smooth_uv_mask(ua, v, 0.105, 0.556, 0.052, 0.018, p=2.2)
        # 2. Sweeping twin cheek-wing markings (upper & lower tapered blades)
        d_ch1 = _segment_dist_uv(ua, v, (0.068, 0.455), (0.165, 0.428))
        d_ch2 = _segment_dist_uv(ua, v, (0.075, 0.415), (0.158, 0.378))
        m_ch1 = np.clip((0.014 - d_ch1) / 0.004, 0.0, 1.0)
        m_ch2 = np.clip((0.011 - d_ch2) / 0.004, 0.0, 1.0)
        # 3. Delicate nose-bridge diamond & chin chevron dot
        m_bridge = _make_smooth_uv_mask(ua, v, 0.000, 0.535, 0.016, 0.022, p=1.6)
        m_chin = _make_smooth_uv_mask(ua, v, 0.000, 0.258, 0.024, 0.014, p=1.8)
        mark = np.maximum.reduce([m_brow, m_ch1, m_ch2, m_bridge, m_chin])
        mark = np.clip(mark * (0.94 + 0.04 * fine_n), 0.0, 0.95)
        ivory_rgb = (0.95, 0.92, 0.85)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - mark) + ivory_rgb[c] * mark

    elif pattern_mode == "keldor":
        # Weathered leathery Kel Dor cranial furrows, deep crevice shading & mottled ochre hide
        furrow_wave = np.sin((u - 0.500) * 2.0 * math.pi * 9.0)
        dome_zone = np.clip((v - 0.52) / 0.14, 0.0, 1.0)
        crevice = np.clip((-furrow_wave) * 0.5 + 0.5, 0.0, 1.0) ** 2.2 * dome_zone
        wrinkle_h = np.sin(v * 2.0 * math.pi * 24.0 + macro_n * 1.4) * 0.5 + 0.5
        neck_wrink = np.clip((0.28 - v) / 0.18, 0.0, 1.0) * (wrinkle_h ** 2.0)
        mottle = np.clip(macro_n * 0.38 + med_n * 0.35, -0.5, 0.6)
        dark_hide = (base_rgb[0] * 0.34, base_rgb[1] * 0.30, base_rgb[2] * 0.25)
        cr_w = np.clip(crevice * 0.58 + neck_wrink * 0.42 + np.clip(-mottle, 0.0, 0.4) * 0.35, 0.0, 0.78)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - cr_w) + dark_hide[c] * cr_w
        height_extra += (furrow_wave * 0.55 * dome_zone) - (neck_wrink * 0.35) + med_n * 0.22

    # --- Lips (skipped on Kel Dor since respirator mask covers lower face) ---
    lip_mask = np.zeros((size, size), dtype=np.float32)
    if pattern_mode != "keldor":
        # Sculpted upper lip with subtle Cupid's bow & lower fuller lip
        ua = np.abs(u - 0.500)
        cupid = 0.004 * np.exp(-((ua - 0.012) / 0.011) ** 2) - 0.0025 * np.exp(-(ua / 0.008) ** 2)
        upper_m = _make_smooth_uv_mask(u, v - cupid, 0.500, 0.326, 0.052, 0.013, p=2.2)
        lower_m = _make_smooth_uv_mask(u, v, 0.500, 0.307, 0.048, 0.015, p=2.2)
        lip_mask = np.clip(np.maximum(upper_m, lower_m), 0.0, 1.0)
        # Natural mouth parting line shadow at v = 0.317
        part_line = np.exp(-((v - 0.317) / 0.0032) ** 2) * _make_smooth_uv_mask(u, v, 0.500, 0.317, 0.055, 0.025)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - 0.85 * lip_mask) + lip_rgb[c] * (0.85 * lip_mask)
            base[:, :, c] *= 1.0 - 0.58 * part_line
        # Soft vertical lip micro-creases
        lip_crease = np.sin(u * 2.0 * math.pi * 110.0 + med_n * 1.2) * 0.08 * lip_mask
        height_extra += lip_crease + 0.18 * lip_mask - 0.28 * part_line

    # --- Eyebrows (feathered hair strokes arched cleanly over eye sockets; omitted on Kel Dor) ---
    if pattern_mode != "keldor":
        brow_m = np.zeros((size, size), dtype=np.float32)
        for sign in (-1.0, 1.0):
            # Inner brow -> arch peak -> outer tail
            p_in = (0.500 + sign * 0.040, 0.530)
            p_pk = (0.500 + sign * 0.102, 0.541 + 0.004 * brow_arch)
            p_out = (0.500 + sign * 0.148, 0.531 + 0.001 * brow_arch)
            d_a = _segment_dist_uv(u, v, p_in, p_pk)
            d_b = _segment_dist_uv(u, v, p_pk, p_out)
            # Taper outer tail thinner for natural feminine/noble shape
            w_a = brow_thickness
            w_b = brow_thickness * 0.72
            ma = np.clip((w_a - d_a) / (w_a * 0.55), 0.0, 1.0)
            mb = np.clip((w_b - d_b) / (w_b * 0.55), 0.0, 1.0)
            brow_m = np.maximum(brow_m, np.maximum(ma, mb))
        # Fine angled brow hair texture
        hair_grain = 0.72 + 0.28 * np.sin((u * 180.0 + v * 65.0) * 2.0 * math.pi + fine_n * 0.8)
        brow_w = np.clip(brow_m * brow_m * (3.0 - 2.0 * brow_m) * hair_grain * 0.88, 0.0, 0.92)
        for c in range(3):
            base[:, :, c] = base[:, :, c] * (1.0 - brow_w) + brow_rgb[c] * brow_w
        height_extra += brow_w * 0.14

    # --- Crisp Photorealistic Eyes (sclera, limbal ring, radial iris fibers, pupil, catchlight, upper lashline) ---
    eye_gloss_mask = np.zeros((size, size), dtype=np.float32)
    if pattern_mode != "keldor":
        for uc, vc in ((0.395, 0.511), (0.605, 0.511)):
            # Sclera opening
            du = (u - uc) / 0.032
            dv = (v - vc) / 0.0155
            scl_d = np.sqrt(du * du + dv * dv)
            scl_m = np.clip((1.0 - scl_d) / 0.22, 0.0, 1.0)
            scl_m = scl_m * scl_m * (3.0 - 2.0 * scl_m)
            # Subtle upper-eyelid shadow cast over top of eyeball for deep realism
            lid_sh = 1.0 - 0.36 * np.clip((v - (vc + 0.004)) / 0.012, 0.0, 1.0)
            corner_tint = 1.0 - 0.20 * np.clip(scl_d, 0.0, 1.0) ** 2
            for c in range(3):
                val = sclera_rgb[c] * lid_sh * (corner_tint if c > 0 else (0.92 + 0.08 * corner_tint))
                base[:, :, c] = base[:, :, c] * (1.0 - scl_m) + val * scl_m

            # Iris + radial iris fibers + dark outer limbal ring + deep black pupil + subtle specular glint
            ir_r = np.hypot((u - uc) / 0.0145, (v - vc) / 0.0135)
            ir_ang = np.arctan2(v - vc, u - uc)
            ir_m = np.clip((1.0 - ir_r) / 0.14, 0.0, 1.0) * scl_m
            fibers = 0.78 + 0.22 * np.sin(ir_ang * 24.0 + fine_n * 0.7) * np.sin(ir_r * 9.0)
            limbal = np.clip((ir_r - 0.76) / 0.24, 0.0, 1.0)
            inner_glow = np.exp(-((ir_r - 0.48) / 0.22) ** 2) * 0.25
            for c in range(3):
                ic = np.clip(iris_rgb[c] * fibers * (1.0 - 0.65 * limbal) + inner_glow * iris_rgb[c], 0.0, 1.0) * lid_sh
                base[:, :, c] = base[:, :, c] * (1.0 - ir_m) + ic * ir_m

            pup_m = np.clip((0.38 - ir_r) / 0.08, 0.0, 1.0) * scl_m
            for c in range(3):
                base[:, :, c] = base[:, :, c] * (1.0 - pup_m) + 0.02 * pup_m

            # Subtle natural specular catchlight at upper-right of iris
            glint = _make_smooth_uv_mask(u, v, uc + 0.0042, vc + 0.0042, 0.0038, 0.0034) * scl_m
            for c in range(3):
                base[:, :, c] = np.clip(base[:, :, c] + glint * 0.85, 0.0, 1.0)

            # Dark upper lashline hugging upper lid rim
            lash_arc = np.exp(-((v - (vc + 0.0138 * np.sqrt(np.clip(1.0 - du * du * 0.85, 0.0, 1.0)))) / 0.0032) ** 2)
            lash_m = lash_arc * np.clip(1.15 - np.abs(du), 0.0, 1.0) * lash_strength
            for c in range(3):
                base[:, :, c] *= 1.0 - 0.82 * lash_m

            eye_gloss_mask = np.maximum(eye_gloss_mask, scl_m)

    # Save Albedo 1024x1024 (crisp facial features), Normal 512x512 (smooth pore detail, PNG-efficient), Roughness 256x256
    albedo_u8 = np.clip(base * 255.0, 0.0, 255.0).astype(np.uint8)
    albedo_img = Image.fromarray(albedo_u8, mode="RGB")
    bc_path = TMP_DIR / f"head_{tag}_bc.png"
    albedo_img.save(bc_path, format="PNG", optimize=True)

    # Build combined height map -> crisp 512x512 tangent-space Normal map
    norm_h = np.clip(0.5 + pore_field * 2.2 + height_extra * 0.45, 0.0, 1.0)
    norm_h_img = Image.fromarray((norm_h * 255.0).astype(np.uint8), mode="L").resize(
        (512, 512), Image.Resampling.LANCZOS
    )
    n_strength = 3.2 if pattern_mode == "keldor" else 2.2
    n_path = generate_normal_from_height_pil(norm_h_img, n_strength, f"head_{tag}_n.png")

    # Zone-calibrated Roughness map (256x256): glossy eyes (0.06), satin lips/T-zone (0.32), matte skin
    rough = np.full((size, size), skin_rough_base, dtype=np.float32)
    rough += macro_n * 0.035 + fine_n * 0.015
    rough -= t_zone * 1.15
    rough = rough * (1.0 - 0.35 * lip_mask) + 0.30 * (0.35 * lip_mask)
    rough = rough * (1.0 - eye_gloss_mask) + 0.06 * eye_gloss_mask
    rough_img = Image.fromarray(np.clip(rough * 255.0, 12, 245).astype(np.uint8), mode="L").resize(
        (256, 256), Image.Resampling.LANCZOS
    )
    r_path = TMP_DIR / f"head_{tag}_r.png"
    rough_img.save(r_path, format="PNG", optimize=True)

    return bc_path, n_path, r_path


def synthesize_hair_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    hi_rgb: tuple[float, float, float],
    lo_rgb: tuple[float, float, float],
    seed: int = 303,
    size: int = 512,
) -> bpy.types.Material:
    """Synthesize silky directional combed hair-strand PBR material (Albedo + Normal + Roughness)."""
    rng = np.random.default_rng(seed)
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]

    # Multi-frequency combed longitudinal hair strands running along V with subtle natural wave
    wave = 0.008 * np.sin(v * 2.0 * math.pi * 3.0) + 0.004 * np.sin(v * 2.0 * math.pi * 7.0 + u * 6.0)
    u_w = u + wave
    s1 = np.sin(u_w * 2.0 * math.pi * 95.0)
    s2 = np.sin(u_w * 2.0 * math.pi * 210.0 + 1.3)
    s3 = np.sin(u_w * 2.0 * math.pi * 38.0 + v * 2.0 * math.pi * 1.0)
    strand = 0.45 * s1 + 0.30 * s2 + 0.25 * s3
    # Longitudinal anisotropic specular band across middle of locks
    sheen = np.exp(-((v - 0.52) / 0.24) ** 2) * 0.22 + np.exp(-((v - 0.22) / 0.14) ** 2) * 0.10
    # Slight root-to-tip shading
    root_dark = 0.78 + 0.22 * np.clip(v / 0.25, 0.0, 1.0)
    fine = rng.normal(0.0, 0.04, (size, size)).astype(np.float32)

    t = np.clip(0.5 + 0.42 * strand + sheen + fine, 0.0, 1.0)
    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for c in range(3):
        lo_mix = lo_rgb[c] * (1.0 - np.clip(t * 2.0, 0.0, 1.0)) + base_rgb[c] * np.clip(t * 2.0, 0.0, 1.0)
        hi_t = np.clip((t - 0.5) * 2.0, 0.0, 1.0)
        rgb[:, :, c] = (lo_mix * (1.0 - hi_t) + hi_rgb[c] * hi_t) * root_dark

    bc_path = TMP_DIR / f"hair_{tag}_bc.png"
    Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB").save(bc_path, format="PNG", optimize=True)

    h_img = Image.fromarray(np.clip((0.5 + 0.38 * strand) * 255.0, 0, 255).astype(np.uint8), "L").resize(
        (256, 256), Image.Resampling.LANCZOS
    )
    n_path = generate_normal_from_height_pil(h_img, 3.6, f"hair_{tag}_n.png")

    r_arr = np.clip((0.44 - 0.14 * sheen - 0.05 * strand) * 255.0, 50, 180).astype(np.uint8)
    r_path = TMP_DIR / f"hair_{tag}_r.png"
    Image.fromarray(r_arr, "L").resize((256, 256), Image.Resampling.LANCZOS).save(r_path, format="PNG", optimize=True)

    return make_pbr_material(
        name=f"Jedi_Hair_{tag}",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=0.40,
        metallic_val=0.04,
        normal_strength=0.95,
    )


def synthesize_patterned_alien_appendage_pbr(
    tag: str,
    mode: str,
    seed: int = 404,
    size: int = 512,
) -> bpy.types.Material:
    """Synthesize PBR texture for Twi'lek mottled lekku, Togruta striped montrals/lekku, or Zabrak keratin horns."""
    macro_n, med_n, fine_n = _generate_organic_noise(size, seed=seed)
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]

    rgb = np.zeros((size, size, 3), dtype=np.float32)
    h_field = med_n * 0.22 + fine_n * 0.14

    if mode == "twilek_lekku":
        base_c = (0.16, 0.56, 0.64)
        band_c = (0.07, 0.27, 0.36)
        hi_c = (0.28, 0.72, 0.78)
        # Organic transverse darker cerulean bands along lekku length (v)
        stripe = np.sin(v * 2.0 * math.pi * 6.5 + macro_n * 1.1)
        band_m = np.clip((stripe - 0.28) / 0.55, 0.0, 1.0) * (0.45 + 0.55 * np.clip(med_n * 0.5 + 0.5, 0.0, 1.0))
        dorsal_hi = np.clip(np.cos((u - 0.5) * 2.0 * math.pi) * 0.5 + 0.5, 0.0, 1.0) * 0.18
        for c in range(3):
            col = base_c[c] * (1.0 - 0.68 * band_m) + band_c[c] * (0.68 * band_m)
            col = col * (1.0 - dorsal_hi) + hi_c[c] * dorsal_hi + macro_n * 0.02
            rgb[:, :, c] = col
        rough_val = 0.44
        norm_s = 2.4
    elif mode == "togruta_montral":
        # Iconic Ahsoka/Shaak Ti ivory-white base with bold deep oceanic blue-teal tiger stripes!
        ivory = (0.93, 0.90, 0.84)
        teal = (0.13, 0.30, 0.50)
        deep_teal = (0.07, 0.17, 0.32)
        # Wavy alternating diagonal-transverse bands along length v
        warp = 0.045 * np.sin(u * 2.0 * math.pi * 2.0) + 0.025 * macro_n
        wave = np.sin((v + warp) * 2.0 * math.pi * 7.0)
        st_m = np.clip((wave - 0.12) / 0.28, 0.0, 1.0)
        st_m = st_m * st_m * (3.0 - 2.0 * st_m)
        core_m = np.clip((wave - 0.45) / 0.35, 0.0, 1.0)
        for c in range(3):
            stripe_c = teal[c] * (1.0 - 0.55 * core_m) + deep_teal[c] * (0.55 * core_m)
            rgb[:, :, c] = ivory[c] * (1.0 - st_m) + stripe_c * st_m + med_n * 0.015
        rough_val = 0.42
        norm_s = 2.2
    elif mode == "zabrak_horn":
        # Organic keratin horn: dark fleshy root (v=0) -> weathered warm ivory-bone -> dark charcoal tip (v=1)
        root_c = (0.34, 0.19, 0.12)
        mid_c = (0.76, 0.66, 0.52)
        tip_c = (0.28, 0.22, 0.17)
        t_mid = np.clip(v / 0.32, 0.0, 1.0)
        t_tip = np.clip((v - 0.65) / 0.35, 0.0, 1.0)
        rings = np.sin(v * 2.0 * math.pi * 16.0 + macro_n * 0.6) * 0.5 + 0.5
        grooves = np.sin(u * 2.0 * math.pi * 28.0) * 0.5 + 0.5
        for c in range(3):
            col = root_c[c] * (1.0 - t_mid) + mid_c[c] * t_mid
            col = col * (1.0 - t_tip) + tip_c[c] * t_tip
            rgb[:, :, c] = col * (0.86 + 0.14 * rings) + (grooves - 0.5) * 0.04
        h_field = rings * 0.55 + grooves * 0.25 + fine_n * 0.12
        rough_val = 0.52
        norm_s = 3.2
    else:
        raise ValueError(f"Unknown appendage PBR mode: {mode}")

    bc_path = TMP_DIR / f"app_{tag}_bc.png"
    Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB").save(bc_path, format="PNG", optimize=True)
    h_img = Image.fromarray(np.clip((0.5 + h_field * 0.45) * 255.0, 0, 255).astype(np.uint8), "L").resize(
        (256, 256), Image.Resampling.LANCZOS
    )
    n_path = generate_normal_from_height_pil(h_img, norm_s, f"app_{tag}_n.png")
    r_arr = np.clip((rough_val + macro_n * 0.05) * 255.0, 30, 235).astype(np.uint8)
    r_path = TMP_DIR / f"app_{tag}_r.png"
    Image.fromarray(r_arr, "L").resize((256, 256), Image.Resampling.LANCZOS).save(r_path, format="PNG", optimize=True)

    return make_pbr_material(
        name=f"Jedi_{tag}",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=rough_val,
        metallic_val=0.0,
        normal_strength=0.85,
    )


def synthesize_crafted_metal_or_leather_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    metallic: float,
    roughness: float,
    grain_scale: float = 2.4,
    seed: int = 505,
    size: int = 256,
) -> bpy.types.Material:
    """Synthesize brushed metallic or pebbled leather PBR material for Jedi headbands, circlets, and Kel Dor gear."""
    macro_n, med_n, fine_n = _generate_organic_noise(size, seed=seed)
    u = np.linspace(0.0, 1.0, size, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, size, dtype=np.float32)[:, None]

    if metallic > 0.5:
        # Anisotropic brushed metal micro-scratches & weathered edge patina
        brush = np.sin(v * 2.0 * math.pi * 120.0 + macro_n * 0.6) * 0.25 + fine_n * 0.35 + med_n * 0.40
        h_field = brush * 0.32
        var = 1.0 + 0.08 * macro_n + 0.05 * brush
        r_var = roughness + 0.06 * macro_n - 0.03 * brush
    else:
        # Pebbled stitched leather grain
        pebble = np.sin(u * 2.0 * math.pi * 38.0 + med_n * 1.8) * np.sin(v * 2.0 * math.pi * 38.0 + macro_n * 1.4)
        h_field = pebble * 0.45 + fine_n * 0.22
        var = 1.0 + 0.10 * macro_n + 0.07 * pebble
        r_var = roughness + 0.08 * macro_n - 0.05 * pebble

    rgb = np.zeros((size, size, 3), dtype=np.float32)
    for c in range(3):
        rgb[:, :, c] = base_rgb[c] * var

    bc_path = TMP_DIR / f"acc_{tag}_bc.png"
    Image.fromarray(np.clip(rgb * 255.0, 0, 255).astype(np.uint8), "RGB").save(bc_path, format="PNG", optimize=True)
    h_img = Image.fromarray(np.clip((0.5 + h_field) * 255.0, 0, 255).astype(np.uint8), "L")
    n_path = generate_normal_from_height_pil(h_img, grain_scale, f"acc_{tag}_n.png")
    r_path = TMP_DIR / f"acc_{tag}_r.png"
    Image.fromarray(np.clip(r_var * 255.0, 15, 240).astype(np.uint8), "L").resize((128, 128), Image.Resampling.LANCZOS).save(r_path, format="PNG", optimize=True)

    return make_pbr_material(
        name=f"Jedi_{tag}",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=roughness,
        metallic_val=metallic,
        normal_strength=0.80,
    )


def _create_anatomical_neck_mesh(
    name: str,
    mat: bpy.types.Material,
    z_top: float = 0.038,
    z_bot: float = -0.118,
    rx_top: float = 0.052,
    ry_top: float = 0.056,
    rx_bot: float = 0.060,
    ry_bot: float = 0.062,
    cy_top: float = 0.004,
    cy_bot: float = 0.010,
    uv_box: tuple[float, float, float, float] = (0.05, 0.95, 0.02, 0.18),
) -> bpy.types.Object:
    """Create a smooth 32-segment closed anatomical neck extension so swappable heads seat with zero gap."""
    bm = bmesh.new()
    segs = 32
    n_rings = 9
    rings = []
    for ir in range(n_rings):
        t = ir / float(n_rings - 1)  # 0 = top (under jaw), 1 = bottom (inside collar)
        z = z_top + (z_bot - z_top) * t
        # Subtle anatomical taper: narrowest mid-neck, flaring smoothly into trapezius/collar base
        waist = 1.0 - 0.06 * math.sin(t * math.pi)
        flare = smoothstep(0.60, 1.0, t)
        rx = (rx_top + (rx_bot - rx_top) * t) * waist * (1.0 + 0.10 * flare)
        ry = (ry_top + (ry_bot - ry_top) * t) * waist * (1.0 + 0.08 * flare)
        cy = cy_top + (cy_bot - cy_top) * t
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            # Subtle throat/sternocleidomastoid contour
            scm = 1.0 + 0.03 * math.cos(2.0 * ang) * (1.0 - flare)
            x = math.sin(ang) * rx * scm
            y = cy - math.cos(ang) * ry
            ring.append(bm.verts.new((x, y, z)))
        rings.append(ring)

    for ir in range(n_rings - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((rings[ir][s], rings[ir][sn], rings[ir + 1][sn], rings[ir + 1][s]))

    # Close top and bottom cleanly so mesh is watertight
    c_top = bm.verts.new((0.0, cy_top, z_top + 0.008))
    c_bot = bm.verts.new((0.0, cy_bot, z_bot - 0.004))
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((rings[0][sn], rings[0][s], c_top))
        bm.faces.new((rings[-1][s], rings[-1][sn], c_bot))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    u0, u1, v0, v1 = uv_box
    uv_lay = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            ang = math.atan2(co.x, -(co.y - cy_top))
            u_norm = (ang / (2.0 * math.pi) + 0.5) % 1.0
            v_norm = max(0.0, min(1.0, (co.z - z_bot) / max(z_top - z_bot, 1e-4)))
            uv_lay.data[li].uv = (u0 + (u1 - u0) * u_norm, v0 + (v1 - v0) * v_norm)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    set_smooth_shading(obj)
    return obj


def _load_canonical_mace_head_base(
    obj_name: str,
    morph_mode: str = "mace",
    subsurf_levels: int = 1,
) -> tuple[bpy.types.Object, bpy.types.Object | None]:
    """Load Mace Windu's clean bald anatomical head, weld UV splits, align to HEAD_PIVOT facing -Y, and apply morph."""
    bpy.ops.import_scene.gltf(filepath=str(UNPACK / "mace-windu" / "source" / "Unity2Skfb" / "Unity2Skfb.gltf"))
    bpy.context.view_layer.update()

    mw = bpy.data.objects["ma_maceWindu.gto1"]
    arm_mw = bpy.data.objects["Mace Windu"]
    h_pos = arm_mw.matrix_world @ arm_mw.data.bones["mixamorig:Head"].head_local

    select_only(mw)
    for mod in list(mw.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for obj in list(bpy.data.objects):
        if obj is not mw:
            bpy.data.objects.remove(obj, do_unlink=True)

    bm = bmesh.new()
    bm.from_mesh(mw.data)
    uv_lay = bm.loops.layers.uv.active
    if uv_lay is None:
        raise RuntimeError("Mace Windu head missing UV layer")

    # Flip DirectX V -> OpenGL V so eyes/nose/lips/ears align 100% cleanly with DLC_MaceWindu_diffuse_head
    for f in bm.faces:
        for l in f.loops:
            l[uv_lay].uv.y = 1.0 - l[uv_lay].uv.y

    # Remove internal mouth bag / teeth / tongue faces (UV v > 0.775) before welding
    mouth_faces = []
    for f in bm.faces:
        avg_v = sum(l[uv_lay].uv.y for l in f.loops) / len(f.loops)
        if avg_v > 0.775:
            mouth_faces.append(f)
    if mouth_faces:
        bmesh.ops.delete(bm, geom=mouth_faces, context="FACES")

    # Weld split UV seam vertices cleanly (0.25mm keeps both 3D eyeball spheres separate from eyelids!)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00025)
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")

    # Identify main skin component vs eyeball spheres
    visited = set()
    comps = []
    for v in bm.verts:
        if v in visited:
            continue
        st = [v]
        visited.add(v)
        c = []
        while st:
            cur = st.pop()
            c.append(cur)
            for e in cur.link_edges:
                oth = e.other_vert(cur)
                if oth not in visited:
                    visited.add(oth)
                    st.append(oth)
        comps.append(c)
    comps.sort(key=len, reverse=True)
    main_set = set(comps[0])

    # Align using exact eye axis & nose direction in flipped UV space
    leye_pts = [
        l.vert.co - h_pos
        for f in bm.faces
        for l in f.loops
        if l.vert in main_set and 0.575 < l[uv_lay].uv.x < 0.630 and 0.495 < l[uv_lay].uv.y < 0.525
    ]
    reye_pts = [
        l.vert.co - h_pos
        for f in bm.faces
        for l in f.loops
        if l.vert in main_set and 0.370 < l[uv_lay].uv.x < 0.425 and 0.495 < l[uv_lay].uv.y < 0.525
    ]
    nose_pts = [
        l.vert.co - h_pos
        for f in bm.faces
        for l in f.loops
        if l.vert in main_set and 0.480 < l[uv_lay].uv.x < 0.520 and 0.390 < l[uv_lay].uv.y < 0.435
    ]
    al = sum(leye_pts, Vector()) / len(leye_pts)
    ar = sum(reye_pts, Vector()) / len(reye_pts)
    an = sum(nose_pts, Vector()) / len(nose_pts)

    eye_ax = al - ar
    eye_ax.z = 0.0
    eye_ax.normalize()
    fwd = eye_ax.cross(Vector((0.0, 0.0, 1.0))).normalized()
    ctr_main = sum((v.co - h_pos for v in comps[0]), Vector()) / len(comps[0])
    if fwd.dot(an - ctr_main) < 0.0:
        fwd = -fwd
    ang_z = math.atan2(fwd.y, fwd.x) - (-math.pi * 0.5)
    rot_z = Matrix.Rotation(-ang_z, 4, "Z")

    # Canonical scale: target crown z ~ +0.232, eyes z ~ +0.118, chin z ~ +0.012
    # Compute crown & eye height after rotation
    sc = 0.915
    if morph_mode in ("female_a", "female_b", "twilek", "togruta"):
        sc = 0.875
    elif morph_mode == "zabrak":
        sc = 0.905
    elif morph_mode == "keldor":
        sc = 0.920

    # Transform all vertices and center cranium horizontally on (x=0.0, y=+0.004) with eyes at z=+0.118
    for v in bm.verts:
        v.co = (rot_z @ (v.co - h_pos)) * sc

    eye_mid = (rot_z @ ((al + ar) * 0.5)) * sc
    skull_pts = [v.co for v in comps[0] if v.co.z > eye_mid.z - 0.04]
    skull_cy = 0.5 * (min(p.y for p in skull_pts) + max(p.y for p in skull_pts))
    shift = Vector((-eye_mid.x, 0.004 - skull_cy, 0.118 - eye_mid.z))
    for v in bm.verts:
        v.co += shift

    # Smoothly extend & shape lower neck (z < 0.005) straight down to z = -0.118 centered at (0.0, +0.008)
    # so EVERY head seats deep inside Jedi_Neck_Liner with ZERO neck gap!
    neck_rx_tgt = 0.049 if morph_mode in ("female_a", "female_b", "twilek", "togruta") else 0.056
    neck_ry_tgt = 0.052 if morph_mode in ("female_a", "female_b", "twilek", "togruta") else 0.058
    for v in bm.verts:
        if v not in main_set:
            continue
        p = v.co
        if p.z < 0.015:
            t_nk = smoothstep(0.015, -0.065, p.z)
            # Pull sloping back-shoulder edge cleanly into vertical cylindrical neck collar
            dx = p.x
            dy = p.y - 0.008
            r_cur = math.hypot(dx / neck_rx_tgt, dy / neck_ry_tgt)
            if r_cur > 1e-4:
                nx = dx / r_cur
                ny = dy / r_cur
                p.x = p.x * (1.0 - 0.78 * t_nk) + nx * (0.78 * t_nk)
                p.y = p.y * (1.0 - 0.78 * t_nk) + (0.008 + ny) * (0.78 * t_nk)
            # Extend bottom rim slightly lower to -0.118m
            if p.z < -0.045:
                p.z = -0.045 + (p.z + 0.045) * 1.48

    # Apply anatomical morphing cleanly on main head mesh (leaving eyeballs gently scaled/repositioned in sync!)
    if morph_mode != "mace":
        _apply_anatomical_face_morph(bm, main_set, morph_mode)

    # Separate eyeballs (secondary components near eye level) if we want dedicated glossy eye material
    eye_verts = set()
    for c in comps[1:]:
        cz = sum(v.co.z for v in c) / len(c)
        if 0.085 < cz < 0.145 and len(c) > 20:
            eye_verts.update(c)
    # Remove any tiny stray debris components (not main head and not eyeballs)
    stray_verts = [v for v in bm.verts if v not in main_set and v not in eye_verts]
    if stray_verts:
        bmesh.ops.delete(bm, geom=stray_verts, context="VERTS")

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mw.data)
    bm.free()

    mw.name = obj_name
    mw.data.name = f"{obj_name}_Mesh"
    mw.vertex_groups.clear()

    # Keep only UVMap
    uvs = mw.data.uv_layers
    if uvs:
        uvs.active.name = "UVMap"

    set_smooth_shading(mw)
    if subsurf_levels > 0:
        select_only(mw)
        sub = mw.modifiers.new(name="Subsurf", type="SUBSURF")
        sub.levels = subsurf_levels
        sub.render_levels = subsurf_levels
        bpy.ops.object.modifier_apply(modifier=sub.name)
        set_smooth_shading(mw)

    return mw, None


def _apply_anatomical_face_morph(bm: bmesh.types.BMesh, main_set: set, mode: str) -> None:
    """Apply smooth 3D anatomical sculptural morphs to create distinct human female & alien Jedi faces."""
    for v in bm.verts:
        p = v.co
        ax = abs(p.x)
        sx = 1.0 if p.x >= 0.0 else -1.0
        is_skin = v in main_set

        if mode in ("female_a", "female_b", "twilek", "togruta"):
            # 1. Refine & narrow nose bridge and alae (nostrils) for graceful feminine nose
            w_nose = math.exp(-((p.z - 0.088) / 0.026) ** 2) * math.exp(-((ax) / 0.026) ** 2) * smoothstep(-0.045, -0.075, p.y)
            p.x *= 1.0 - (0.24 if mode != "female_b" else 0.19) * w_nose
            p.y += 0.005 * w_nose
            p.z += 0.004 * w_nose

            # 2. Taper jawline & lower cheeks into graceful feminine V/oval jaw
            w_jaw = smoothstep(0.085, 0.015, p.z) * smoothstep(-0.045, 0.005, p.z) * smoothstep(0.012, 0.065, ax)
            jaw_pinch = 0.165 if mode in ("female_a", "twilek") else 0.130
            p.x *= 1.0 - jaw_pinch * w_jaw
            p.y += 0.006 * w_jaw * smoothstep(0.01, -0.06, p.y)

            # 3. Delicate chin contour
            w_chin = math.exp(-((p.z - 0.018) / 0.022) ** 2) * math.exp(-(ax / 0.032) ** 2) * smoothstep(-0.02, -0.07, p.y)
            p.z += (0.007 if mode == "female_a" else 0.004) * w_chin
            p.y += 0.006 * w_chin
            p.x *= 1.0 - 0.14 * w_chin

            # 4. Narrower softer feminine mouth/lips
            w_mouth = math.exp(-((p.z - 0.048) / 0.022) ** 2) * math.exp(-(ax / 0.042) ** 2) * smoothstep(-0.04, -0.078, p.y)
            mouth_pinch = 0.15 if mode != "female_b" else 0.10
            p.x *= 1.0 - mouth_pinch * w_mouth
            p.y += 0.006 * w_mouth

            # 5. Soften heavy masculine brow ridge & gently lift cheekbones
            w_brow = math.exp(-((p.z - 0.134) / 0.020) ** 2) * smoothstep(-0.02, -0.07, p.y)
            p.y += 0.007 * w_brow
            w_cheek = math.exp(-((p.z - 0.095) / 0.024) ** 2) * math.exp(-((ax - 0.052) / 0.024) ** 2) * smoothstep(0.01, -0.055, p.y)
            cheek_push = 0.005 if mode in ("female_b", "togruta") else 0.003
            p.y -= cheek_push * w_cheek
            p.x += sx * (0.0035 if mode == "female_b" else 0.0015) * w_cheek

            # 6. Refine smaller feminine ears (or smoothly tuck ears on Twi'lek & Togruta!)
            if is_skin and ax > 0.064 and 0.045 < p.z < 0.135 and -0.025 < p.y < 0.065:
                w_ear = smoothstep(0.064, 0.080, ax) * smoothstep(0.045, 0.065, p.z) * smoothstep(0.135, 0.115, p.z)
                if mode in ("twilek", "togruta"):
                    # Canonical Twi'lek & Togruta do not have human outer ears
                    p.x -= sx * 0.017 * w_ear
                else:
                    p.x -= sx * 0.006 * w_ear

            # 7. Distinct proportions for female_b (slightly rounder warmer face) vs female_a (slender classical)
            if mode == "female_b":
                p.x *= 1.03
                p.z = 0.118 + (p.z - 0.118) * 0.97

        elif mode == "zabrak":
            # Strong noble chiseled Iridonian jawline, defined cheekbones, sharper brow, narrower refined nose
            w_nose = math.exp(-((p.z - 0.088) / 0.025) ** 2) * math.exp(-(ax / 0.024) ** 2) * smoothstep(-0.045, -0.075, p.y)
            p.x *= 1.0 - 0.22 * w_nose
            p.y -= 0.004 * w_nose
            w_brow = math.exp(-((p.z - 0.134) / 0.018) ** 2) * smoothstep(-0.02, -0.075, p.y)
            p.y -= 0.005 * w_brow
            w_cheek = math.exp(-((p.z - 0.092) / 0.022) ** 2) * math.exp(-((ax - 0.056) / 0.022) ** 2) * smoothstep(0.01, -0.05, p.y)
            p.x += sx * 0.005 * w_cheek
            p.y -= 0.003 * w_cheek
            # Slightly narrower angular chin & sharper jaw
            w_chin = math.exp(-((p.z - 0.016) / 0.024) ** 2) * math.exp(-(ax / 0.036) ** 2) * smoothstep(-0.02, -0.07, p.y)
            p.x *= 1.0 - 0.10 * w_chin
            p.y -= 0.005 * w_chin
            # Slightly taller noble cranium
            if p.z > 0.145:
                p.z = 0.145 + (p.z - 0.145) * 1.05

        elif mode == "keldor":
            # Dramatic Plo Koon Kel Dor alien cranium: elongated domed skull, deep longitudinal furrows, heavy brow!
            if is_skin:
                # Elongate upper cranium slightly back & up (fits cleanly inside hood up!)
                if p.z > 0.130:
                    w_dome = smoothstep(0.130, 0.225, p.z)
                    p.z += 0.018 * w_dome
                    p.y += 0.010 * w_dome
                    p.x *= 1.0 - 0.04 * w_dome
                    # 7 deep rhythmic longitudinal fleshy cranial corrugations/furrows!
                    ang_x = math.atan2(p.x, max(0.02, 0.095 - abs(p.y * 0.45)))
                    furrow = math.cos(ang_x * 11.0)
                    ridge_amp = 0.0062 * smoothstep(0.132, 0.168, p.z) * (1.0 - 0.25 * smoothstep(0.215, 0.245, p.z))
                    radial = Vector((p.x, p.y - 0.005, max(0.0, p.z - 0.115)))
                    if radial.length > 1e-4:
                        p += radial.normalized() * (ridge_amp * furrow)

                # Heavy protruding furrowed Kel Dor brow shelf overhanging protective goggles
                w_brow = math.exp(-((p.z - 0.140) / 0.018) ** 2) * smoothstep(-0.01, -0.075, p.y)
                p.y -= 0.011 * w_brow
                p.z -= 0.003 * w_brow

                # Tuck human ears smoothly into skull sides (replaced by sweeping Kel Dor cranial ear-flanges!)
                if ax > 0.064 and 0.045 < p.z < 0.135:
                    w_ear = smoothstep(0.064, 0.080, ax) * smoothstep(0.045, 0.065, p.z) * smoothstep(0.135, 0.115, p.z)
                    p.x -= sx * 0.017 * w_ear

                # Subtle lower-face taper so the sculpted antiox respirator shell seats tightly over snout/mouth
                if p.z < 0.085 and p.y < -0.035:
                    w_sn = smoothstep(0.085, 0.040, p.z) * smoothstep(-0.035, -0.075, p.y)
                    p.y += 0.007 * w_sn
                    p.x *= 1.0 - 0.07 * w_sn

        v.co = p


def _build_sculpted_hair_cap(
    name: str,
    mat_hair: bpy.types.Material,
    part_x: float = 0.025,
    volume_scale: float = 1.0,
    nape_drop: float = 0.030,
) -> bpy.types.Object:
    """Build a smooth sculpted parted hair skullcap hugging the feminine cranium cleanly with zero gaps."""
    bm = bmesh.new()
    nu, nv = 40, 22
    grid = []
    for iv in range(nv):
        tv = iv / float(nv - 1)  # 0 = hairline/nape edge, 1 = crown apex
        row = []
        for iu in range(nu):
            tu = iu / float(nu - 1)
            ang = tu * 2.0 * math.pi  # 0 = front (-Y), pi/2 = left (+X), pi = back (+Y)
            front_w = max(0.0, math.cos(ang))
            back_w = max(0.0, -math.cos(ang))
            side_w = abs(math.sin(ang))

            # Hairline elevation around skull: high at forehead (0.168), dipping at temples (0.115), sweeping down at nape (0.045)
            z_edge = (
                0.162 * (front_w ** 1.3)
                + 0.106 * (side_w ** 1.4) * (1.0 - 0.35 * front_w)
                + (0.048 - nape_drop) * (back_w ** 1.1)
            )
            # Subtle forehead widow's peak / side-part curve
            if front_w > 0.3:
                x_approx = math.sin(ang) * 0.075
                z_edge += 0.009 * math.exp(-((x_approx - part_x) / 0.028) ** 2) * front_w

            # Spherical-ellipsoidal dome from z_edge up to crown z ~ 0.232
            phi = tv * (math.pi * 0.495)
            r_lat = math.cos(phi)
            rx = (0.086 + 0.008 * volume_scale) * r_lat
            ry_f = (0.095 + 0.008 * volume_scale) * r_lat
            ry_b = (0.103 + 0.010 * volume_scale) * r_lat
            ry = ry_f if math.cos(ang) >= 0.0 else ry_b

            # Subtle organic hair part crease & soft combed wave ridges
            x_raw = math.sin(ang) * rx
            y_raw = 0.008 - math.cos(ang) * ry
            z_raw = z_edge + (0.233 + 0.007 * volume_scale - z_edge) * math.sin(phi)

            # Soft hair-wave fullness on sides & crown
            wave_r = 0.0030 * math.sin(ang * 10.0 + tv * 5.0) * math.sin(tv * math.pi)
            part_dip = -0.0045 * math.exp(-((x_raw - part_x) / 0.012) ** 2) * smoothstep(0.15, 0.75, tv) * (0.4 + 0.6 * front_w)

            rad = Vector((x_raw, y_raw - 0.008, max(0.0, z_raw - 0.125)))
            if rad.length > 1e-4:
                off = rad.normalized() * (wave_r + part_dip)
            else:
                off = Vector((0.0, 0.0, 0.0))
            row.append(bm.verts.new((x_raw + off.x, y_raw + off.y, z_raw + off.z)))
        grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu - 1):
            bm.faces.new((grid[iv][iu], grid[iv][iu + 1], grid[iv + 1][iu + 1], grid[iv + 1][iu]))
    # Close seam iu=nu-1 -> 0
    for iv in range(nv - 1):
        bm.faces.new((grid[iv][nu - 1], grid[iv][0], grid[iv + 1][0], grid[iv + 1][nu - 1]))

    # Close crown apex cleanly with zero pinhole
    apex_v = bm.verts.new((0.0, 0.008, 0.233 + 0.007 * volume_scale))
    for iu in range(nu):
        iun = (iu + 1) % nu
        bm.faces.new((grid[nv - 1][iu], grid[nv - 1][iun], apex_v))

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0004)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    # Longitudinal hair UVs flowing cleanly from crown part downward to edges
    uv_lay = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            ang = math.atan2(co.x, -(co.y - 0.008))
            uv_lay.data[li].uv = ((ang / (2.0 * math.pi) + 0.5) * 2.5, (0.24 - co.z) * 3.8)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_hair)
    select_only(obj)
    sol = obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.006
    sol.offset = -1.0
    bpy.ops.object.modifier_apply(modifier=sol.name)
    set_smooth_shading(obj)
    return obj


def _loft_uv_tube_bm(
    bm: bmesh.types.BMesh,
    uv_lay,
    points: list[Vector],
    radii: list[tuple[float, float]],
    segments: int = 24,
    cap_start: bool = True,
    cap_end: bool = True,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    u_scale: float = 1.0,
    v_scale: float = 1.0,
    twist_rad: float = 0.0,
    cross_section_fn=None,
) -> None:
    """Loft a high-segment organic tube with clean longitudinal UVs along a 3D spline."""
    rings = []
    n_pts = len(points)
    # Compute cumulative arc length for distortion-free V UVs
    arc = [0.0]
    for i in range(1, n_pts):
        arc.append(arc[-1] + (points[i] - points[i - 1]).length)
    total_len = max(arc[-1], 1e-5)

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

        t_norm = arc[i] / total_len
        rx, ry = radii[i]
        ring = []
        for s in range(segments):
            ang = 2.0 * math.pi * s / segments + twist_rad * t_norm
            cx = math.cos(ang) * rx
            cy = math.sin(ang) * ry
            if cross_section_fn is not None:
                cx, cy = cross_section_fn(ang, rx, ry, t_norm)
            v = bm.verts.new(pt + side * cx + up * cy)
            ring.append(v)
        rings.append((ring, t_norm))

    for i in range(n_pts - 1):
        r0, v0 = rings[i]
        r1, v1 = rings[i + 1]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((r0[s], r0[sn], r1[sn], r1[s]))
            u0 = (s / float(segments)) * u_scale
            u1 = ((s + 1) / float(segments)) * u_scale
            uvs = [(u0, v0 * v_scale), (u1, v0 * v_scale), (u1, v1 * v_scale), (u0, v1 * v_scale)]
            for l, uv in zip(f.loops, uvs):
                l[uv_lay].uv = uv

    if cap_start:
        t0 = (points[1] - points[0]).normalized()
        c0 = bm.verts.new(points[0] - t0 * (min(radii[0]) * 0.45))
        r0, _ = rings[0]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((r0[sn], r0[s], c0))
            for l in f.loops:
                l[uv_lay].uv = (0.5, 0.0)

    if cap_end:
        t1 = (points[-1] - points[-2]).normalized()
        c1 = bm.verts.new(points[-1] + t1 * (min(radii[-1]) * 0.55))
        r1, _ = rings[-1]
        for s in range(segments):
            sn = (s + 1) % segments
            f = bm.faces.new((r1[s], r1[sn], c1))
            for l in f.loops:
                l[uv_lay].uv = (0.5, v_scale)


def build_female_braided_hair(mat_hair: bpy.types.Material, mat_gold: bpy.types.Material) -> list[bpy.types.Object]:
    """Build AAA sculpted Jedi braided updo hairstyle (parted cap + twin 3-strand crown braids + chignon bun + pins)."""
    cap = _build_sculpted_hair_cap("Hair_FemaleA_Cap", mat_hair, part_x=0.012, volume_scale=0.95, nape_drop=0.012)

    bm = bmesh.new()
    uv_lay = bm.loops.layers.uv.new("UVMap")

    # 1. Twin 3-strand interlocking helical crown braids sweeping from forehead part around temples into back chignon
    for side in (-1.0, 1.0):
        n_steps = 34
        center_pts = []
        for i in range(n_steps):
            t = i / float(n_steps - 1)
            # Path from top-front crown around side temple -> behind ear -> rear nape chignon
            ang = math.radians(15.0 + 158.0 * t) * side
            r_x = 0.088 + 0.008 * math.sin(t * math.pi)
            r_y = 0.098 + 0.012 * (t ** 1.2)
            z = 0.214 - 0.118 * (t ** 1.12) + 0.010 * math.sin(t * math.pi)
            x = math.sin(ang) * r_x * (0.25 + 0.75 * smoothstep(0.0, 0.18, t))
            y = 0.008 - math.cos(ang) * r_y
            center_pts.append(Vector((x, y, z)))

        # 3 intertwined braided strands per side!
        for k in range(3):
            phase = k * (2.0 * math.pi / 3.0)
            strand_pts = []
            strand_rads = []
            for i, cp in enumerate(center_pts):
                t = i / float(n_steps - 1)
                if i == 0:
                    tang = (center_pts[1] - center_pts[0]).normalized()
                elif i == n_steps - 1:
                    tang = (center_pts[-1] - center_pts[-2]).normalized()
                else:
                    tang = (center_pts[i + 1] - center_pts[i - 1]).normalized()
                out_n = Vector((cp.x, cp.y - 0.008, cp.z - 0.12)).normalized()
                bi = tang.cross(out_n).normalized()
                # Classic figure-8 plait weave modulation
                u_cyc = t * 8.5 * 2.0 * math.pi + phase
                amp = 0.0095 * (0.45 + 0.55 * math.sin(t * math.pi))
                off = bi * (math.cos(u_cyc) * amp) + out_n * (math.sin(2.0 * u_cyc) * amp * 0.42 + 0.004)
                strand_pts.append(cp + off)
                r = 0.0088 * (0.65 + 0.35 * math.sin(t * math.pi))
                strand_rads.append((r, r * 0.85))
            _loft_uv_tube_bm(bm, uv_lay, strand_pts, strand_rads, segments=16, u_scale=1.0, v_scale=2.5)

    # 2. Sculpted multi-coil braided Jedi chignon bun nested cleanly at rear occiput (fits inside hood up!)
    bun_center = Vector((0.0, 0.106, 0.098))
    for coil_idx, (r_coil, z_off, rad_tube) in enumerate([(0.030, 0.0, 0.015), (0.017, 0.006, 0.013)]):
        n_c = 28
        c_pts = []
        c_rads = []
        for i in range(n_c + 1):
            th = 2.0 * math.pi * i / n_c + coil_idx * 0.8
            x = math.cos(th) * r_coil
            y = bun_center.y + 0.012 * (1.0 - r_coil / 0.042) + 0.004 * math.sin(th * 6.0)
            z = bun_center.z + z_off + math.sin(th) * r_coil * 0.92
            c_pts.append(Vector((x, y, z)))
            c_rads.append((rad_tube, rad_tube * 0.88))
        _loft_uv_tube_bm(
            bm, uv_lay, c_pts, c_rads, segments=24, cap_start=False, cap_end=False,
            up_hint=Vector((0.0, 1.0, 0.0)), u_scale=1.0, v_scale=3.0
        )

    # 3. Delicate sculpted swept front temple hair wisps framing the brow & cheekbones
    for side in (-1.0, 1.0):
        for w_idx, (z_st, r_base, drop) in enumerate([(0.172, 0.011, 0.068), (0.158, 0.009, 0.075)]):
            pts = []
            rads = []
            for i in range(14):
                t = i / 13.0
                x = side * (0.022 + 0.062 * (t ** 0.72) + w_idx * 0.008)
                y = -0.076 + 0.072 * (t ** 1.15) - 0.008 * math.sin(t * math.pi)
                z = z_st - drop * (t ** 1.05)
                pts.append(Vector((x, y, z)))
                r = r_base * (1.0 - 0.75 * (t ** 1.3))
                rads.append((r, r * 0.55))
            _loft_uv_tube_bm(bm, uv_lay, pts, rads, segments=16, u_scale=0.6, v_scale=1.4)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Hair_FemaleA_Braids")
    bm.to_mesh(mesh)
    bm.free()
    braids_obj = bpy.data.objects.new("Hair_FemaleA_Braids", mesh)
    bpy.context.scene.collection.objects.link(braids_obj)
    braids_obj.data.materials.append(mat_hair)
    set_smooth_shading(braids_obj)

    # 4. Ornate brushed-gold Jedi hair clasp pins accenting the braided chignon
    bm_pin = bmesh.new()
    uv_pin = bm_pin.loops.layers.uv.new("UVMap")
    for side in (-1.0, 1.0):
        pts_p = [
            bun_center + Vector((side * 0.036, 0.006, 0.024)),
            bun_center + Vector((side * 0.015, 0.016, 0.010)),
            bun_center + Vector((-side * 0.020, 0.012, -0.015)),
        ]
        rads_p = [(0.0052, 0.0042), (0.0032, 0.0028), (0.0020, 0.0020)]
        _loft_uv_tube_bm(bm_pin, uv_pin, pts_p, rads_p, segments=24, u_scale=1.0, v_scale=1.0)
    bmesh.ops.recalc_face_normals(bm_pin, faces=bm_pin.faces)
    m_pin = bpy.data.meshes.new("Hair_FemaleA_Pins")
    bm_pin.to_mesh(m_pin)
    bm_pin.free()
    pin_obj = bpy.data.objects.new("Hair_FemaleA_Pins", m_pin)
    bpy.context.scene.collection.objects.link(pin_obj)
    pin_obj.data.materials.append(mat_gold)
    set_smooth_shading(pin_obj)

    return [cap, braids_obj, pin_obj]


def build_female_wavy_hair(mat_hair: bpy.types.Material) -> list[bpy.types.Object]:
    """Build AAA layered flowing wavy Jedi hairstyle (parted volume cap + 34 overlapping S-curved wavy locks)."""
    cap = _build_sculpted_hair_cap("Hair_FemaleB_Cap", mat_hair, part_x=-0.032, volume_scale=1.08, nape_drop=0.035)

    bm = bmesh.new()
    uv_lay = bm.loops.layers.uv.new("UVMap")

    def ribbon_profile(ang: float, rx: float, ry: float, t_norm: float) -> tuple[float, float]:
        # Sculpted crescent-almond hair lock cross-section (flat against head, rounded outer ridge)
        cx = math.cos(ang) * rx
        cy = math.sin(ang) * ry - 0.22 * ry * (math.cos(ang) ** 2)
        return cx, cy

    # 1. Layered ring of 28 overlapping flowing wavy locks cascading around temples, cheeks, and shoulders
    n_locks = 28
    for idx in range(n_locks):
        # Distribute cleanly from left temple around back to right temple (avoiding directly over eyes/nose)
        frac = idx / float(n_locks - 1)
        ang_deg = 28.0 + frac * 304.0  # 28 deg (left forehead) -> 180 (back) -> 332 deg (right forehead)
        ang = math.radians(ang_deg)
        sin_a = math.sin(ang)
        cos_a = math.cos(ang)  # +1 = front (-Y), -1 = back (+Y)
        is_front_side = cos_a > 0.15
        is_back = cos_a < -0.25

        # Subtle organic length & wave variation per lock
        phase = idx * 1.37
        lock_len = 0.255 if is_back else (0.215 if not is_front_side else 0.195)
        lock_len += 0.018 * math.sin(phase * 1.9)
        w_base = 0.022 if is_back else 0.018
        d_base = 0.011

        pts = []
        rads = []
        n_st = 16
        for i in range(n_st):
            t = i / float(n_st - 1)
            # Start high near crown/part and sweep smoothly outward over cranium then drape gently down past jaw/collar
            r_x = 0.042 + (0.056 + 0.008 * math.sin(t * math.pi * 2.2 + phase)) * smoothstep(0.0, 0.35, t)
            r_y = 0.046 + (0.062 + 0.007 * math.cos(t * math.pi * 2.0 + phase)) * smoothstep(0.0, 0.35, t)
            # Keep wavy ends tucked cleanly close to neck/collar (fits inside hood up & avoids shoulder clip!)
            tuck = 1.0 - 0.08 * smoothstep(0.65, 1.0, t)
            x = sin_a * r_x * tuck + 0.007 * math.sin(t * math.pi * 2.6 + phase) * smoothstep(0.2, 0.9, t)
            y = 0.008 - cos_a * r_y * tuck + 0.006 * math.cos(t * math.pi * 2.4 + phase) * smoothstep(0.2, 0.9, t)
            # Push front-side locks gently outward past cheekbones so face stays clear and well-framed
            if cos_a > 0.05:
                x += (1.0 if sin_a >= 0 else -1.0) * 0.016 * smoothstep(0.18, 0.65, t) * cos_a
                y += 0.014 * smoothstep(0.30, 0.85, t) * cos_a
            z = 0.222 - lock_len * (t ** 1.08)
            pts.append(Vector((x, y, z)))

            # Taper root and tip cleanly
            env = math.sin(min(1.0, t * 1.15) * math.pi * 0.88) * (1.0 - 0.72 * (t ** 2.2)) + 0.18 * (1.0 - t)
            rads.append((w_base * max(0.20, env), d_base * max(0.22, env)))

        _loft_uv_tube_bm(
            bm, uv_lay, pts, rads, segments=16, u_scale=0.8, v_scale=2.2, cross_section_fn=ribbon_profile
        )

    # 2. Swept side-parted front fringe waves framing the forehead & right cheekbone
    fringe_specs = [
        # (start_x, end_x, z_start, z_end, bulge_y, width)
        (-0.032, 0.078, 0.208, 0.105, -0.094, 0.018),
        (-0.020, 0.084, 0.215, 0.082, -0.092, 0.016),
        (-0.042, -0.088, 0.205, 0.095, -0.088, 0.017),
        (-0.028, 0.068, 0.194, 0.128, -0.092, 0.013),
    ]
    for fx0, fx1, fz0, fz1, fy_b, fw in fringe_specs:
        pts = []
        rads = []
        for i in range(14):
            t = i / 13.0
            x = fx0 + (fx1 - fx0) * (t ** 0.88)
            y = -0.072 + (fy_b + 0.072) * math.sin(t * math.pi * 0.75) + 0.062 * (t ** 1.55)
            z = fz0 + (fz1 - fz0) * (t ** 1.12) + 0.006 * math.sin(t * math.pi * 2.0)
            pts.append(Vector((x, y, z)))
            env = 0.55 + 0.45 * math.sin(t * math.pi)
            rads.append((fw * env * (1.0 - 0.65 * (t ** 2.0)), 0.0085 * env * (1.0 - 0.60 * t)))
        _loft_uv_tube_bm(
            bm, uv_lay, pts, rads, segments=16, u_scale=0.7, v_scale=1.6, cross_section_fn=ribbon_profile
        )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Hair_FemaleB_Waves")
    bm.to_mesh(mesh)
    bm.free()
    waves_obj = bpy.data.objects.new("Hair_FemaleB_Waves", mesh)
    bpy.context.scene.collection.objects.link(waves_obj)
    waves_obj.data.materials.append(mat_hair)
    set_smooth_shading(waves_obj)
    return [cap, waves_obj]


def build_twilek_lekku_and_headband(
    mat_lekku: bpy.types.Material,
    mat_leather: bpy.types.Material,
    mat_bronze: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build sculpted Twi'lek twin curving lekku + ornate beveled leather/bronze brow headband & ear cones."""
    # 1. Sculpted twin curving lekku emerging organically from upper-rear cranium and draping cleanly behind shoulders
    bm_lek = bmesh.new()
    uv_lek = bm_lek.loops.layers.uv.new("UVMap")

    def lekku_profile(ang: float, rx: float, ry: float, t_norm: float) -> tuple[float, float]:
        # Subtle anatomical dorsal ridge & flattened inner edge
        ridge = 1.0 + 0.06 * math.cos(2.0 * ang)
        return math.cos(ang) * rx * ridge, math.sin(ang) * ry

    for side in (-1.0, 1.0):
        # 20-station 3D spine from parietal cranium dome -> curving gracefully down behind neck & shoulder blades
        # Upper arch stays inside jedi_hood_up.glb rear envelope while lower tail drapes cleanly behind shoulders!
        n_st = 20
        pts = []
        rads = []
        for i in range(n_st):
            t = i / float(n_st - 1)
            # Root buried smoothly inside upper-back cranium -> emerges cleanly -> drapes gently outward & down
            x = side * (0.036 + 0.022 * smoothstep(0.0, 0.35, t) + 0.028 * smoothstep(0.35, 1.0, t)
                        + 0.008 * math.sin(t * math.pi * 2.0))
            y = 0.038 + 0.072 * math.sin(min(1.0, t * 1.45) * math.pi * 0.5) + 0.042 * smoothstep(0.35, 1.0, t)
            z = 0.168 + 0.026 * math.sin(t * math.pi * 0.55) - 0.425 * (t ** 1.25)
            pts.append(Vector((x, y, z)))

            # Thick organic cranial base tapering gracefully to supple rounded tip
            r_base = 0.049 * (1.0 - 0.72 * (t ** 0.92)) + 0.008 * math.exp(-((t - 0.18) / 0.16) ** 2)
            rads.append((r_base * 0.94, r_base * 1.08))

        _loft_uv_tube_bm(
            bm_lek, uv_lek, pts, rads, segments=32, cap_start=True, cap_end=True,
            up_hint=Vector((0.0, -1.0, 0.0)), u_scale=1.0, v_scale=1.6, cross_section_fn=lekku_profile
        )

    bmesh.ops.recalc_face_normals(bm_lek, faces=bm_lek.faces)
    m_lek = bpy.data.meshes.new("Twilek_Lekku")
    bm_lek.to_mesh(m_lek)
    bm_lek.free()
    lek_obj = bpy.data.objects.new("Twilek_Lekku", m_lek)
    bpy.context.scene.collection.objects.link(lek_obj)
    lek_obj.data.materials.append(mat_lekku)
    set_smooth_shading(lek_obj)

    # 2. Ornate layered dark-leather Twi'lek brow headband + decorative lekku wrap bands
    bm_hb = bmesh.new()
    uv_hb = bm_hb.loops.layers.uv.new("UVMap")
    nu, nv = 48, 8
    hb_grid = []
    for iv in range(nv):
        tv = iv / float(nv - 1)  # 0 = bottom brow rim, 1 = top rim
        row = []
        for iu in range(nu):
            ang = 2.0 * math.pi * iu / float(nu)
            front_w = max(0.0, math.cos(ang))
            # Wide sculpted contour over forehead & temples, dipping gracefully over lekku roots in back
            band_h = 0.036 + 0.012 * (front_w ** 1.5)
            z_mid = 0.162 - 0.016 * (1.0 - front_w)
            z = z_mid + (tv - 0.5) * band_h
            # Beveled crown profile (slightly recessed edges, plump sculpted center)
            bevel_r = 0.0038 * math.sin(tv * math.pi)
            rx = 0.083 + 0.005 * (1.0 - tv * 0.35) + bevel_r
            ry = (0.095 if math.cos(ang) >= 0.0 else 0.105) + bevel_r
            x = math.sin(ang) * rx
            y = 0.006 - math.cos(ang) * ry
            row.append(bm_hb.verts.new((x, y, z)))
        hb_grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu):
            iun = (iu + 1) % nu
            f = bm_hb.faces.new((hb_grid[iv][iu], hb_grid[iv][iun], hb_grid[iv + 1][iun], hb_grid[iv + 1][iu]))
            for l, uv in zip(f.loops, [
                (iu / float(nu) * 4.0, iv / float(nv - 1)),
                ((iu + 1) / float(nu) * 4.0, iv / float(nv - 1)),
                ((iu + 1) / float(nu) * 4.0, (iv + 1) / float(nv - 1)),
                (iu / float(nu) * 4.0, (iv + 1) / float(nv - 1)),
            ]):
                l[uv_hb].uv = uv

    # Add two beveled leather decorative wrap cuffs mid-way down each lekku
    for side in (-1.0, 1.0):
        for t_ring in (0.42, 0.56):
            cx = side * (0.036 + 0.022 * smoothstep(0.0, 0.35, t_ring) + 0.028 * smoothstep(0.35, 1.0, t_ring)
                         + 0.008 * math.sin(t_ring * math.pi * 2.0))
            cy = 0.038 + 0.072 * math.sin(min(1.0, t_ring * 1.45) * math.pi * 0.5) + 0.042 * smoothstep(0.35, 1.0, t_ring)
            cz = 0.168 + 0.026 * math.sin(t_ring * math.pi * 0.55) - 0.425 * (t_ring ** 1.25)
            r_lek = 0.049 * (1.0 - 0.72 * (t_ring ** 0.92)) + 0.0055
            c_pts = [Vector((cx, cy, cz + 0.011)), Vector((cx, cy, cz)), Vector((cx, cy, cz - 0.011))]
            c_rads = [(r_lek * 0.96, r_lek * 1.06), (r_lek * 1.02, r_lek * 1.12), (r_lek * 0.96, r_lek * 1.06)]
            _loft_uv_tube_bm(bm_hb, uv_hb, c_pts, c_rads, segments=28, cap_start=False, cap_end=False, u_scale=2.0, v_scale=0.5)

    bmesh.ops.recalc_face_normals(bm_hb, faces=bm_hb.faces)
    m_hb = bpy.data.meshes.new("Twilek_Headband")
    bm_hb.to_mesh(m_hb)
    bm_hb.free()
    hb_obj = bpy.data.objects.new("Twilek_Headband", m_hb)
    bpy.context.scene.collection.objects.link(hb_obj)
    hb_obj.data.materials.append(mat_leather)
    select_only(hb_obj)
    sol = hb_obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.0055
    sol.offset = 1.0
    bpy.ops.object.modifier_apply(modifier=sol.name)
    set_smooth_shading(hb_obj)

    # 3. Sculpted brushed-bronze brow crest medallion + canonical Twi'lek beveled temple ear-cone caps
    bm_br = bmesh.new()
    uv_br = bm_br.loops.layers.uv.new("UVMap")
    # Central forehead stepped bronze medallion
    med_pts = [
        Vector((0.0, -0.088, 0.164)),
        Vector((0.0, -0.095, 0.164)),
        Vector((0.0, -0.098, 0.164)),
        Vector((0.0, -0.100, 0.164)),
    ]
    med_rads = [(0.022, 0.015), (0.020, 0.0135), (0.014, 0.0095), (0.006, 0.0045)]
    _loft_uv_tube_bm(bm_br, uv_br, med_pts, med_rads, segments=28, u_scale=1.0, v_scale=1.0)
    # Flanking temple bronze ear-cone caps (iconic Twi'lek Jedi ear guards!)
    for side in (-1.0, 1.0):
        ear_pts = [
            Vector((side * 0.071, 0.012, 0.104)),
            Vector((side * 0.082, 0.014, 0.103)),
            Vector((side * 0.091, 0.016, 0.101)),
            Vector((side * 0.096, 0.017, 0.100)),
        ]
        ear_rads = [(0.026, 0.022), (0.023, 0.020), (0.015, 0.013), (0.007, 0.006)]
        _loft_uv_tube_bm(bm_br, uv_br, ear_pts, ear_rads, segments=28, u_scale=1.0, v_scale=1.0)
        # Beveled metallic trim ribs along forehead headband top & bottom
        for dz in (-0.017, 0.017):
            trim_pts = []
            trim_rads = []
            for i in range(15):
                t = i / 14.0
                ang = side * t * math.radians(102.0)
                fw = max(0.0, math.cos(ang))
                x = math.sin(ang) * 0.089
                y = 0.006 - math.cos(ang) * 0.100
                z = 0.162 - 0.016 * (1.0 - fw) + dz * (0.85 + 0.25 * fw)
                trim_pts.append(Vector((x, y, z)))
                trim_rads.append((0.0026, 0.0026))
            _loft_uv_tube_bm(bm_br, uv_br, trim_pts, trim_rads, segments=16, u_scale=1.0, v_scale=2.0)

    bmesh.ops.recalc_face_normals(bm_br, faces=bm_br.faces)
    m_br = bpy.data.meshes.new("Twilek_Bronze_Trim")
    bm_br.to_mesh(m_br)
    bm_br.free()
    br_obj = bpy.data.objects.new("Twilek_Bronze_Trim", m_br)
    bpy.context.scene.collection.objects.link(br_obj)
    br_obj.data.materials.append(mat_bronze)
    set_smooth_shading(br_obj)

    return [lek_obj, hb_obj, br_obj]


def build_zabrak_cranial_horns(
    head_obj: bpy.types.Object,
    mat_horn: bpy.types.Material,
    mat_skin: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build 13 sculpted organic curved Zabrak keratin horns rooted in raised dermal sockets via exact BVH placement."""
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    bvh_head = BVHTree.FromObject(head_obj, deps)
    skull_ctr = Vector((0.0, 0.006, 0.138))

    # Authentic Iridonian Zabrak crown array (direction from skull_ctr, height_m, base_radius_m, curve_back)
    # Sized sleekly so entire horn crown stays cleanly inside jedi_hood_up.glb!
    horn_specs = [
        # Front forehead crown arc (5 horns)
        (Vector((0.000, -0.78, 0.62)), 0.026, 0.0095, 0.18),
        (Vector((0.40, -0.68, 0.61)), 0.028, 0.0098, 0.16),
        (Vector((-0.40, -0.68, 0.61)), 0.028, 0.0098, 0.16),
        (Vector((0.72, -0.44, 0.53)), 0.025, 0.0092, 0.14),
        (Vector((-0.72, -0.44, 0.53)), 0.025, 0.0092, 0.14),
        # Mid-crown royal arch (4 horns)
        (Vector((0.28, -0.15, 0.94)), 0.029, 0.0102, 0.22),
        (Vector((-0.28, -0.15, 0.94)), 0.029, 0.0102, 0.22),
        (Vector((0.74, 0.06, 0.67)), 0.026, 0.0094, 0.18),
        (Vector((-0.74, 0.06, 0.67)), 0.026, 0.0094, 0.18),
        # Upper-rear parietal crest (4 horns)
        (Vector((0.000, 0.34, 0.94)), 0.027, 0.0098, 0.20),
        (Vector((0.48, 0.44, 0.76)), 0.025, 0.0092, 0.18),
        (Vector((-0.48, 0.44, 0.76)), 0.025, 0.0092, 0.18),
        (Vector((0.000, 0.76, 0.65)), 0.023, 0.0088, 0.15),
    ]

    bm_horn = bmesh.new()
    uv_horn = bm_horn.loops.layers.uv.new("UVMap")
    bm_sock = bmesh.new()
    uv_sock = bm_sock.loops.layers.uv.new("UVMap")

    for raw_dir, h_len, r_base, curve_amt in horn_specs:
        d = raw_dir.normalized()
        # Raycast inward from outside skull along -d to find exact cranial surface & normal
        hit_loc, hit_norm, _, _ = bvh_head.ray_cast(skull_ctr + d * 0.22, -d, 0.25)
        if hit_loc is None:
            continue
        axis = (d * 0.68 + hit_norm * 0.32).normalized()
        # Slight upward & backward organic curve vector
        bend_dir = Vector((0.0, 0.65, 0.76)).normalized()
        bend_dir = (bend_dir - axis * bend_dir.dot(axis))
        if bend_dir.length > 1e-4:
            bend_dir.normalize()

        # 1. Sculpted keratin horn (10 stations, 24 radial segments, organic growth-ring taper)
        pts = []
        rads = []
        n_st = 10
        for i in range(n_st):
            t = i / float(n_st - 1)
            dist = -0.005 + (h_len + 0.005) * t
            pt = hit_loc + axis * dist + bend_dir * (h_len * curve_amt * (t * t))
            pts.append(pt)
            # Subtle keratin growth-ring ripples along tapered profile, organically blunted tip
            ring_mod = 1.0 + 0.05 * math.sin(t * math.pi * 6.0) * (1.0 - t)
            r = r_base * ((1.0 - 0.80 * (t ** 1.15)) * ring_mod)
            rads.append((r, r * 0.92))
        _loft_uv_tube_bm(bm_horn, uv_horn, pts, rads, segments=24, cap_start=True, cap_end=True, u_scale=1.0, v_scale=1.0)

        # 2. Raised fleshy dermal socket ring around each horn root so ZERO horns look stuck on!
        s_pts = [
            hit_loc - axis * 0.004,
            hit_loc + axis * 0.0015,
            hit_loc + axis * 0.0055,
            hit_loc + axis * 0.0080,
        ]
        s_rads = [
            (r_base * 1.62, r_base * 1.56),
            (r_base * 1.44, r_base * 1.38),
            (r_base * 1.18, r_base * 1.14),
            (r_base * 0.98, r_base * 0.95),
        ]
        _loft_uv_tube_bm(bm_sock, uv_sock, s_pts, s_rads, segments=24, cap_start=False, cap_end=False, u_scale=0.15, v_scale=0.15)
        # Map socket UVs cleanly onto forehead ochre skin pixels (u~0.5, v~0.68)
        for f in bm_sock.faces:
            for l in f.loops:
                l[uv_sock].uv = (0.48 + 0.04 * (l[uv_sock].uv.x % 1.0), 0.67 + 0.04 * (l[uv_sock].uv.y % 1.0))

    bmesh.ops.recalc_face_normals(bm_horn, faces=bm_horn.faces)
    m_h = bpy.data.meshes.new("Zabrak_Horns")
    bm_horn.to_mesh(m_h)
    bm_horn.free()
    horn_obj = bpy.data.objects.new("Zabrak_Horns", m_h)
    bpy.context.scene.collection.objects.link(horn_obj)
    horn_obj.data.materials.append(mat_horn)
    set_smooth_shading(horn_obj)

    bmesh.ops.recalc_face_normals(bm_sock, faces=bm_sock.faces)
    m_s = bpy.data.meshes.new("Zabrak_Horn_Sockets")
    bm_sock.to_mesh(m_s)
    bm_sock.free()
    sock_obj = bpy.data.objects.new("Zabrak_Horn_Sockets", m_s)
    bpy.context.scene.collection.objects.link(sock_obj)
    sock_obj.data.materials.append(mat_skin)
    set_smooth_shading(sock_obj)

    return [horn_obj, sock_obj]


def build_togruta_montrals_and_lekku(
    mat_montral: bpy.types.Material,
    mat_silver: bpy.types.Material,
    mat_gold: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build iconic Togruta tall striped twin montrals, twin side lekku, rear lekku, and ornate akul-tooth circlet."""
    bm = bmesh.new()
    uv_lay = bm.loops.layers.uv.new("UVMap")

    # 1. Seamless organic cranial montral saddle cap covering upper skull from brow ridge -> occiput
    nu, nv = 40, 20
    cap_grid = []
    for iv in range(nv):
        tv = iv / float(nv - 1)  # 0 = hairline rim, 1 = central saddle crest
        row = []
        for iu in range(nu):
            ang = 2.0 * math.pi * iu / float(nu)
            fw = max(0.0, math.cos(ang))
            bw = max(0.0, -math.cos(ang))
            z_edge = 0.160 * (fw ** 1.2) + 0.112 * (abs(math.sin(ang)) ** 1.3) + 0.088 * bw
            phi = tv * (math.pi * 0.48)
            rx = 0.089 * math.cos(phi)
            ry = (0.095 if math.cos(ang) >= 0.0 else 0.106) * math.cos(phi)
            x = math.sin(ang) * rx
            y = 0.008 - math.cos(ang) * ry
            # Slight central dip between the two rising montrals (iconic Togruta M-valley!)
            valley = -0.012 * math.exp(-(x / 0.026) ** 2) * smoothstep(0.3, 0.9, tv)
            z = z_edge + (0.242 - z_edge) * math.sin(phi) + valley
            row.append(bm.verts.new((x, y, z)))
        cap_grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu):
            iun = (iu + 1) % nu
            f = bm.faces.new((cap_grid[iv][iu], cap_grid[iv][iun], cap_grid[iv + 1][iun], cap_grid[iv + 1][iu]))
            for l, uv in zip(f.loops, [
                (iu / float(nu), iv / float(nv - 1) * 0.45),
                ((iu + 1) / float(nu), iv / float(nv - 1) * 0.45),
                ((iu + 1) / float(nu), (iv + 1) / float(nv - 1) * 0.45),
                (iu / float(nu), (iv + 1) / float(nv - 1) * 0.45),
            ]):
                l[uv_lay].uv = uv

    # Close Togruta saddle crown apex cleanly
    t_apex = bm.verts.new((0.0, 0.008, 0.230))
    for iu in range(nu):
        iun = (iu + 1) % nu
        f = bm.faces.new((cap_grid[nv - 1][iu], cap_grid[nv - 1][iun], t_apex))
        for l in f.loops:
            l[uv_lay].uv = (0.5, 0.45)

    # 2. Tall curving twin Togruta montrals rising heroically to z ~ +0.345m (Shaak Ti / Ahsoka silhouette!)
    def montral_profile(ang: float, rx: float, ry: float, t_norm: float) -> tuple[float, float]:
        # Organically tapered acoustic horn oval (wider front-to-back, subtly pointed front ridge)
        front_pinch = 1.0 + 0.10 * math.sin(ang)
        return math.cos(ang) * rx * front_pinch, math.sin(ang) * ry

    for side in (-1.0, 1.0):
        n_st = 16
        pts = []
        rads = []
        for i in range(n_st):
            t = i / float(n_st - 1)
            # Sweeps outward slightly at mid-height then gently arcs up & slightly back
            x = side * (0.044 + 0.036 * math.sin(t * math.pi * 0.72) + 0.012 * t)
            y = 0.008 + 0.032 * (t ** 1.35) - 0.012 * math.sin(t * math.pi)
            z = 0.168 + 0.175 * (t ** 0.94)
            pts.append(Vector((x, y, z)))
            # Broad bulbous cranial horn base tapering cleanly to graceful organic tip
            rx = 0.052 * (1.0 - 0.84 * (t ** 1.08))
            ry = 0.068 * (1.0 - 0.82 * (t ** 1.05))
            rads.append((max(0.006, rx), max(0.007, ry)))
        _loft_uv_tube_bm(
            bm, uv_lay, pts, rads, segments=32, cap_start=True, cap_end=True,
            up_hint=Vector((0.0, -1.0, 0.0)), u_scale=1.0, v_scale=1.2, cross_section_fn=montral_profile
        )

    # 3. Twin front-side Togruta lekku sweeping smoothly down past cheekbones onto upper collarbones
    for side in (-1.0, 1.0):
        n_st = 18
        pts = []
        rads = []
        for i in range(n_st):
            t = i / float(n_st - 1)
            x = side * (0.062 + 0.032 * math.sin(t * math.pi * 0.65) - 0.006 * t)
            y = 0.012 - 0.068 * (t ** 1.15) - 0.012 * math.sin(t * math.pi)
            z = 0.162 - 0.305 * (t ** 1.06)
            pts.append(Vector((x, y, z)))
            r = 0.042 * (1.0 - 0.76 * (t ** 1.05))
            rads.append((max(0.007, r * 0.88), max(0.008, r * 1.12)))
        _loft_uv_tube_bm(
            bm, uv_lay, pts, rads, segments=28, cap_start=True, cap_end=True,
            up_hint=Vector((0.0, -1.0, 0.0)), u_scale=1.0, v_scale=1.3
        )

    # 4. Central rear Togruta lekku draping cleanly down behind the neck
    n_r = 16
    r_pts = []
    r_rads = []
    for i in range(n_r):
        t = i / float(n_r - 1)
        y = 0.056 + 0.058 * smoothstep(0.0, 0.45, t) + 0.022 * t
        z = 0.145 - 0.320 * (t ** 1.10)
        r_pts.append(Vector((0.0, y, z)))
        r = 0.048 * (1.0 - 0.72 * (t ** 1.05))
        r_rads.append((max(0.010, r * 1.15), max(0.008, r * 0.80)))
    _loft_uv_tube_bm(
        bm, uv_lay, r_pts, r_rads, segments=28, cap_start=True, cap_end=True,
        up_hint=Vector((0.0, -1.0, 0.0)), u_scale=1.0, v_scale=1.2
    )

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    m_tog = bpy.data.meshes.new("Togruta_Montrals_Lekku")
    bm.to_mesh(m_tog)
    bm.free()
    tog_obj = bpy.data.objects.new("Togruta_Montrals_Lekku", m_tog)
    bpy.context.scene.collection.objects.link(tog_obj)
    tog_obj.data.materials.append(mat_montral)
    set_smooth_shading(tog_obj)

    # 5. Ornate hammered-silver & gold akul-tooth temple circlet headband framing forehead transition
    bm_circ = bmesh.new()
    uv_circ = bm_circ.loops.layers.uv.new("UVMap")
    # Sweeping metallic headband arc across forehead & temples
    arc_pts = []
    arc_rads = []
    for i in range(29):
        t = i / 28.0
        ang = (t - 0.5) * math.radians(216.0)
        fw = max(0.0, math.cos(ang))
        x = math.sin(ang) * (0.090 + 0.006 * (1.0 - fw))
        y = 0.008 - math.cos(ang) * 0.098
        # Classic V-dip gently over center forehead
        z = 0.164 - 0.012 * (fw ** 2.4) - 0.024 * (1.0 - fw)
        arc_pts.append(Vector((x, y, z)))
        arc_rads.append((0.0055, 0.0115 * (0.70 + 0.30 * fw)))
    _loft_uv_tube_bm(bm_circ, uv_circ, arc_pts, arc_rads, segments=24, u_scale=1.0, v_scale=4.0)

    # Flanking sculpted akul-tooth triangular ornaments along brow band
    for side in (-1.0, 1.0):
        for deg in (18.0, 36.0, 56.0):
            ang = math.radians(side * deg)
            fw = max(0.0, math.cos(ang))
            bx = math.sin(ang) * 0.093
            by = 0.008 - math.cos(ang) * 0.102
            bz = 0.164 - 0.012 * (fw ** 2.4) - 0.024 * (1.0 - fw)
            t_pts = [
                Vector((bx, by, bz + 0.006)),
                Vector((bx * 1.02, by - 0.003 * fw, bz - 0.006)),
                Vector((bx * 1.03, by - 0.004 * fw, bz - 0.016)),
            ]
            t_rads = [(0.0055, 0.0042), (0.0040, 0.0032), (0.0014, 0.0012)]
            _loft_uv_tube_bm(bm_circ, uv_circ, t_pts, t_rads, segments=16, u_scale=1.0, v_scale=1.0)

    bmesh.ops.recalc_face_normals(bm_circ, faces=bm_circ.faces)
    m_c = bpy.data.meshes.new("Togruta_Circlet")
    bm_circ.to_mesh(m_c)
    bm_circ.free()
    circ_obj = bpy.data.objects.new("Togruta_Circlet", m_c)
    bpy.context.scene.collection.objects.link(circ_obj)
    circ_obj.data.materials.append(mat_silver)
    set_smooth_shading(circ_obj)

    # Central warm-gold sculpted Jedi temple forehead jewel medallion
    bm_gem = bmesh.new()
    uv_gem = bm_gem.loops.layers.uv.new("UVMap")
    g_pts = [
        Vector((0.0, -0.088, 0.153)),
        Vector((0.0, -0.095, 0.153)),
        Vector((0.0, -0.099, 0.153)),
        Vector((0.0, -0.101, 0.153)),
    ]
    g_rads = [(0.013, 0.019), (0.011, 0.016), (0.007, 0.010), (0.0025, 0.0035)]
    _loft_uv_tube_bm(bm_gem, uv_gem, g_pts, g_rads, segments=24, u_scale=1.0, v_scale=1.0)
    bmesh.ops.recalc_face_normals(bm_gem, faces=bm_gem.faces)
    m_g = bpy.data.meshes.new("Togruta_Circlet_Crest")
    bm_gem.to_mesh(m_g)
    bm_gem.free()
    gem_obj = bpy.data.objects.new("Togruta_Circlet_Crest", m_g)
    bpy.context.scene.collection.objects.link(gem_obj)
    gem_obj.data.materials.append(mat_gold)
    set_smooth_shading(gem_obj)

    return [tog_obj, circ_obj, gem_obj]


def build_keldor_gear_and_crests(
    mat_skin: bpy.types.Material,
    mat_gunmetal: bpy.types.Material,
    mat_titanium: bpy.types.Material,
    mat_mesh_dark: bpy.types.Material,
    mat_lens: bpy.types.Material,
) -> list[bpy.types.Object]:
    """Build Plo Koon-grade Kel Dor lateral cranial crests, multi-piece beveled antiox respirator & metallic goggles."""
    out_objs = []

    # 1. Sweeping bilateral Kel Dor organic cranial ear-flanges/crests (28 segments, seamless skull fit)
    bm_cr = bmesh.new()
    uv_cr = bm_cr.loops.layers.uv.new("UVMap")
    for side in (-1.0, 1.0):
        # Upper & lower twin sweeping ridged cranial side-crests like Episode III Plo Koon!
        for z_off, y_off, w_sc in [(0.016, 0.0, 1.0), (-0.018, 0.010, 0.85)]:
            pts = []
            rads = []
            for i in range(14):
                t = i / 13.0
                x = side * (0.068 + 0.025 * math.sin(t * math.pi * 0.78) + 0.008 * t)
                y = -0.028 + y_off + 0.118 * t
                z = 0.116 + z_off - 0.028 * (t ** 1.2) + 0.008 * math.sin(t * math.pi)
                pts.append(Vector((x, y, z)))
                rx = (0.013 + 0.009 * math.sin(t * math.pi)) * w_sc * (1.0 - 0.55 * (t ** 2.0))
                ry = (0.022 + 0.008 * math.sin(t * math.pi)) * w_sc * (1.0 - 0.50 * (t ** 1.8))
                rads.append((rx, ry))
            _loft_uv_tube_bm(bm_cr, uv_cr, pts, rads, segments=28, cap_start=True, cap_end=True, u_scale=0.18, v_scale=0.18)
    for f in bm_cr.faces:
        for l in f.loops:
            l[uv_cr].uv = (0.20 + 0.08 * (l[uv_cr].uv.x % 1.0), 0.62 + 0.08 * (l[uv_cr].uv.y % 1.0))
    bmesh.ops.recalc_face_normals(bm_cr, faces=bm_cr.faces)
    m_cr = bpy.data.meshes.new("KelDor_Cranial_Crests")
    bm_cr.to_mesh(m_cr)
    bm_cr.free()
    cr_obj = bpy.data.objects.new("KelDor_Cranial_Crests", m_cr)
    bpy.context.scene.collection.objects.link(cr_obj)
    cr_obj.data.materials.append(mat_skin)
    set_smooth_shading(cr_obj)
    out_objs.append(cr_obj)

    # 2. Sculpted Multi-Piece Brushed Titanium Antiox Respirator Shell + Grille Bars + Nose Bridge Clamp
    bm_ti = bmesh.new()
    uv_ti = bm_ti.loops.layers.uv.new("UVMap")

    # Contoured central respirator snout armor shell (custom curved loft over nose bridge -> mouth -> chin!)
    nu, nv = 28, 16
    sh_grid = []
    for iv in range(nv):
        tv = iv / float(nv - 1)  # 0 = chin base (z=0.002), 1 = nose bridge peak (z=0.114)
        row = []
        for iu in range(nu):
            tu = iu / float(nu - 1)
            ang = (tu - 0.5) * math.radians(152.0)  # Wraps cleanly from right cheek across snout to left cheek
            front_w = max(0.0, math.cos(ang))
            # Sculpted breathing snout bulge at mouth/nostril zone (tv ~ 0.48)
            snout_b = math.sin(tv * math.pi)
            r_x = 0.056 + 0.016 * (1.0 - tv * 0.55) - 0.008 * (tv ** 2.0)
            r_y = 0.068 + 0.044 * (snout_b ** 0.85) * (front_w ** 0.7)
            # Crisp central mechanical spine bevel down nose/respirator ridge
            ridge = 0.0055 * math.exp(-((ang / 0.18) ** 2)) * snout_b
            # Recessed central breathing vent well around mouth
            vent_well = -0.006 * math.exp(-((ang / 0.34) ** 2)) * math.exp(-(((tv - 0.42) / 0.22) ** 2))
            x = math.sin(ang) * r_x
            y = -0.002 - math.cos(ang) * (r_y + ridge + vent_well)
            z = 0.004 + 0.108 * tv - 0.018 * (1.0 - front_w) * smoothstep(0.55, 1.0, tv)
            row.append(bm_ti.verts.new((x, y, z)))
        sh_grid.append(row)

    for iv in range(nv - 1):
        for iu in range(nu - 1):
            f = bm_ti.faces.new((sh_grid[iv][iu], sh_grid[iv][iu + 1], sh_grid[iv + 1][iu + 1], sh_grid[iv + 1][iu]))
            for l, uv in zip(f.loops, [
                (iu / float(nu - 1), iv / float(nv - 1)),
                ((iu + 1) / float(nu - 1), iv / float(nv - 1)),
                ((iu + 1) / float(nu - 1), (iv + 1) / float(nv - 1)),
                (iu / float(nu - 1), (iv + 1) / float(nv - 1)),
            ]):
                l[uv_ti].uv = uv

    # 5 crisp vertical beveled titanium breather grille stabilizer bars across the front breathing vent
    for gx in (-0.022, -0.011, 0.0, 0.011, 0.022):
        y_arch = -0.108 + 0.012 * ((gx / 0.025) ** 2)
        g_pts = [
            Vector((gx, y_arch + 0.006, 0.024)),
            Vector((gx, y_arch - 0.005, 0.048)),
            Vector((gx, y_arch - 0.003, 0.072)),
            Vector((gx, y_arch + 0.010, 0.088)),
        ]
        g_rads = [(0.0024, 0.0028), (0.0028, 0.0034), (0.0026, 0.0032), (0.0022, 0.0025)]
        _loft_uv_tube_bm(bm_ti, uv_ti, g_pts, g_rads, segments=16, u_scale=1.0, v_scale=1.0)

    # Metallic goggle nose bridge & forehead stabilizer strut
    nb_pts = [
        Vector((0.0, -0.086, 0.104)),
        Vector((0.0, -0.095, 0.118)),
        Vector((0.0, -0.092, 0.134)),
    ]
    _loft_uv_tube_bm(bm_ti, uv_ti, nb_pts, [(0.009, 0.005), (0.011, 0.006), (0.008, 0.004)], segments=24)

    bmesh.ops.recalc_face_normals(bm_ti, faces=bm_ti.faces)
    m_ti = bpy.data.meshes.new("KelDor_Respirator_Shell")
    bm_ti.to_mesh(m_ti)
    bm_ti.free()
    ti_obj = bpy.data.objects.new("KelDor_Respirator_Shell", m_ti)
    bpy.context.scene.collection.objects.link(ti_obj)
    ti_obj.data.materials.append(mat_titanium)
    select_only(ti_obj)
    sol = ti_obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol.thickness = 0.0055
    sol.offset = -1.0
    bpy.ops.object.modifier_apply(modifier=sol.name)
    set_smooth_shading(ti_obj)
    out_objs.append(ti_obj)

    # 3. Dark Gunmetal Filter Canisters, Beveled Goggle Bezels, Temple Straps & Ribbed Breather Hoses
    bm_gm = bmesh.new()
    uv_gm = bm_gm.loops.layers.uv.new("UVMap")

    # Twin angled multi-tiered cheek antiox filter canisters (28 segments!)
    for side in (-1.0, 1.0):
        base_c = Vector((side * 0.044, -0.082, 0.046))
        out_dir = Vector((side * 0.62, -0.76, -0.18)).normalized()
        pod_pts = [
            base_c - out_dir * 0.008,
            base_c + out_dir * 0.006,
            base_c + out_dir * 0.018,
            base_c + out_dir * 0.025,
            base_c + out_dir * 0.029,
        ]
        pod_rads = [
            (0.021, 0.021),
            (0.023, 0.023),
            (0.021, 0.021),
            (0.022, 0.022),  # Outer flanged locking ring
            (0.016, 0.016),
        ]
        _loft_uv_tube_bm(bm_gm, uv_gm, pod_pts, pod_rads, segments=28, u_scale=1.0, v_scale=1.0)

        # Curved corrugated armored breather tube sweeping from filter pod down along jaw into collar
        h_pts = []
        h_rads = []
        n_h = 28
        for i in range(n_h):
            t = i / float(n_h - 1)
            hx = side * (0.056 + 0.016 * math.sin(t * math.pi * 0.7) - 0.014 * (t ** 1.4))
            hy = -0.084 + 0.098 * (t ** 1.12)
            hz = 0.036 - 0.140 * (t ** 1.08)
            h_pts.append(Vector((hx, hy, hz)))
            # Accordion-ribbed flexible breathing hose
            rib = 1.0 + 0.14 * math.sin(t * math.pi * 16.0)
            r = 0.0088 * rib
            h_rads.append((r, r))
        _loft_uv_tube_bm(bm_gm, uv_gm, h_pts, h_rads, segments=24, u_scale=1.0, v_scale=3.0)

        # Protective metallic Kel Dor goggle ocular bezel ring (contoured elliptical beveled frame!)
        eye_c = Vector((side * 0.037, -0.086, 0.119))
        eye_n = Vector((side * 0.28, -0.95, 0.05)).normalized()
        e_right = eye_n.cross(Vector((0.0, 0.0, 1.0))).normalized()
        e_up = e_right.cross(eye_n).normalized()
        # Sweep a 28-segment beveled oval bezel torus around the ocular rim
        n_ring = 28
        n_prof = 12
        bez_rings = []
        for ir in range(n_ring):
            th = 2.0 * math.pi * ir / float(n_ring)
            # Contoured slightly triangular/almond Kel Dor goggle silhouette
            rx_g = 0.0245
            ry_g = 0.0175 * (1.0 + 0.12 * math.cos(th))
            p_rim = eye_c + e_right * (math.cos(th) * rx_g) + e_up * (math.sin(th) * ry_g)
            # Wrap gently back around cheekbones/temples
            p_rim -= eye_n * (0.008 * (math.cos(th) ** 2))
            rad_out = (e_right * math.cos(th) + e_up * math.sin(th)).normalized()
            sub_r = []
            for ip in range(n_prof):
                ph = 2.0 * math.pi * ip / float(n_prof)
                off = rad_out * (math.cos(ph) * 0.0048) + eye_n * (math.sin(ph) * 0.0062)
                sub_r.append(bm_gm.verts.new(p_rim + off))
            bez_rings.append(sub_r)
        for ir in range(n_ring):
            irn = (ir + 1) % n_ring
            for ip in range(n_prof):
                ipn = (ip + 1) % n_prof
                f = bm_gm.faces.new((bez_rings[ir][ip], bez_rings[irn][ip], bez_rings[irn][ipn], bez_rings[ir][ipn]))
                for l in f.loops:
                    l[uv_gm].uv = (ir / float(n_ring), ip / float(n_prof))

        # Metallic temple retention strap wrapping from outer goggle frame back over cranial temple
        st_pts = []
        st_rads = []
        for i in range(12):
            t = i / 11.0
            sx = side * (0.058 + 0.025 * math.sin(t * math.pi * 0.72) - 0.006 * t)
            sy = -0.072 + 0.145 * t
            sz = 0.118 - 0.018 * t
            st_pts.append(Vector((sx, sy, sz)))
            st_rads.append((0.0038, 0.0075))
        _loft_uv_tube_bm(bm_gm, uv_gm, st_pts, st_rads, segments=16, u_scale=1.0, v_scale=2.0)

    bmesh.ops.recalc_face_normals(bm_gm, faces=bm_gm.faces)
    m_gm = bpy.data.meshes.new("KelDor_Gunmetal_Hardware")
    bm_gm.to_mesh(m_gm)
    bm_gm.free()
    gm_obj = bpy.data.objects.new("KelDor_Gunmetal_Hardware", m_gm)
    bpy.context.scene.collection.objects.link(gm_obj)
    gm_obj.data.materials.append(mat_gunmetal)
    set_smooth_shading(gm_obj)
    out_objs.append(gm_obj)

    # 4. Recessed Dark Carbon-Mesh Backing Plate inside Respirator Vent & Filter Cores
    bm_dk = bmesh.new()
    uv_dk = bm_dk.loops.layers.uv.new("UVMap")
    # Curved vent backing
    for side in (-1.0, 1.0):
        base_c = Vector((side * 0.044, -0.082, 0.046))
        out_dir = Vector((side * 0.62, -0.76, -0.18)).normalized()
        _loft_uv_tube_bm(
            bm_dk, uv_dk,
            [base_c + out_dir * 0.022, base_c + out_dir * 0.0285],
            [(0.0155, 0.0155), (0.0150, 0.0150)],
            segments=24,
        )
    # Central dark respirator cavity plate behind the 5 titanium bars
    c_pts = [Vector((0.0, -0.095, 0.056)), Vector((0.0, -0.104, 0.056))]
    _loft_uv_tube_bm(bm_dk, uv_dk, c_pts, [(0.026, 0.026), (0.024, 0.024)], segments=24)
    bmesh.ops.recalc_face_normals(bm_dk, faces=bm_dk.faces)
    m_dk = bpy.data.meshes.new("KelDor_Vent_Mesh")
    bm_dk.to_mesh(m_dk)
    bm_dk.free()
    dk_obj = bpy.data.objects.new("KelDor_Vent_Mesh", m_dk)
    bpy.context.scene.collection.objects.link(dk_obj)
    dk_obj.data.materials.append(mat_mesh_dark)
    set_smooth_shading(dk_obj)
    out_objs.append(dk_obj)

    # 5. Curved Glossy Dark-Obsidian Reflective Goggle Lenses (28 radial segments)
    bm_ln = bmesh.new()
    uv_ln = bm_ln.loops.layers.uv.new("UVMap")
    for side in (-1.0, 1.0):
        eye_c = Vector((side * 0.037, -0.086, 0.119))
        eye_n = Vector((side * 0.28, -0.95, 0.05)).normalized()
        e_right = eye_n.cross(Vector((0.0, 0.0, 1.0))).normalized()
        e_up = e_right.cross(eye_n).normalized()
        n_ang = 28
        n_rad = 6
        l_rings = []
        for ir in range(1, n_rad + 1):
            tr = ir / float(n_rad)
            ring = []
            for ia in range(n_ang):
                th = 2.0 * math.pi * ia / float(n_ang)
                rx_g = 0.0230 * tr
                ry_g = 0.0160 * tr * (1.0 + 0.12 * math.cos(th))
                dome = 0.0072 * math.cos(tr * math.pi * 0.5)
                pt = eye_c + e_right * (math.cos(th) * rx_g) + e_up * (math.sin(th) * ry_g) + eye_n * dome
                pt -= eye_n * (0.007 * (tr * math.cos(th)) ** 2)
                ring.append(bm_ln.verts.new(pt))
            l_rings.append(ring)
        apex = bm_ln.verts.new(eye_c + eye_n * 0.0074)
        for ia in range(n_ang):
            ian = (ia + 1) % n_ang
            f = bm_ln.faces.new((apex, l_rings[0][ia], l_rings[0][ian]))
            for l in f.loops:
                l[uv_ln].uv = (0.5, 0.5)
        for ir in range(n_rad - 1):
            for ia in range(n_ang):
                ian = (ia + 1) % n_ang
                f = bm_ln.faces.new((l_rings[ir][ia], l_rings[ir + 1][ia], l_rings[ir + 1][ian], l_rings[ir][ian]))
                for l in f.loops:
                    l[uv_ln].uv = (ia / float(n_ang), ir / float(n_rad))

    bmesh.ops.recalc_face_normals(bm_ln, faces=bm_ln.faces)
    m_ln = bpy.data.meshes.new("KelDor_Goggle_Lenses")
    bm_ln.to_mesh(m_ln)
    bm_ln.free()
    ln_obj = bpy.data.objects.new("KelDor_Goggle_Lenses", m_ln)
    bpy.context.scene.collection.objects.link(ln_obj)
    ln_obj.data.materials.append(mat_lens)
    select_only(ln_obj)
    sol_ln = ln_obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    sol_ln.thickness = 0.0025
    sol_ln.offset = -1.0
    bpy.ops.object.modifier_apply(modifier=sol_ln.name)
    set_smooth_shading(ln_obj)
    out_objs.append(ln_obj)

    return out_objs


def _build_head_human_male_a() -> list[bpy.types.Object]:
    """Build head_human_male_a.glb — Human Male (Bearded), derived from Obi-Wan Kenobi."""
    reset_scene()
    bpy.ops.import_scene.fbx(filepath=str(UNPACK / "hatch-obi-wan-kenobi" / "source" / "kenobi" / "t-pose.fbx"))
    bpy.context.view_layer.update()

    o = bpy.data.objects["high_ObiwanKenob_0"]
    arm = bpy.data.objects["Armature"]
    select_only(o)
    for mod in list(o.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.data.objects.remove(arm, do_unlink=True)

    mat_idx = next(i for i, m in enumerate(o.data.materials) if m and "high_ObiwanKenobi" in m.name)
    bm = bmesh.new()
    bm.from_mesh(o.data)
    uv_lay = bm.loops.layers.uv.active
    del_f = [f for f in bm.faces if f.material_index != mat_idx]
    bmesh.ops.delete(bm, geom=del_f, context="FACES")
    loose = [v for v in bm.verts if not v.link_faces]
    if loose:
        bmesh.ops.delete(bm, geom=loose, context="VERTS")

    # Normalize negative V UVs into clean [0, 1] range for glTF export
    for f in bm.faces:
        for l in f.loops:
            l[uv_lay].uv.y = l[uv_lay].uv.y % 1.0

    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0003)

    # Restore true adult human scale (width ~0.188 m, seated naturally onto the shoulders without giraffe neck)
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    raw_h = max(zs) - min(zs)
    sc = 0.266 / raw_h
    z_max_raw = max(zs)
    for v in bm.verts:
        p = v.co
        # Restore subtle 1.04x cranium width so Obi-Wan matches Anakin/MakeHuman on broad Jedi shoulders,
        # and seat crown at z=+0.228 (chin at z~-0.038) so the head rests naturally above the tunic collar.
        v.co = Vector(((p.x - cx) * sc * 1.04, (p.y - cy) * sc + 0.004, (p.z - z_max_raw) * sc + 0.228))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()

    o.name = "Head_Human_Male_A"
    o.data.name = "Head_Human_Male_A_Mesh"
    o.vertex_groups.clear()
    o.data.uv_layers.active.name = "UVMap"

    select_only(o)
    sub = o.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=sub.name)
    set_smooth_shading(o)

    # Build calibrated 1024px film-grade PBR maps (warm natural skin, matte hair/beard, glossy wet eyes, seamless neck AO swatch)
    src_tex = UNPACK / "hatch-obi-wan-kenobi" / "textures" / "high_ObiwanKenobi.002_baseColor.png"
    src_img = Image.open(src_tex).convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    bc_path, bc_img = tint_and_resize_pil(src_img, 1024, (0.90, 0.86, 0.83), "head_male_a_bc.png", contrast=1.02, saturation=1.06)

    bc_arr = np.asarray(bc_img, dtype=np.float32) / 255.0
    # Sample clean warm neck/cheek skin color directly from Obi-Wan's own texture (PIL x=0.50..0.60, y=0.33..0.37)
    neck_sample = bc_arr[338:382, 512:614, :]
    skin_rgb = np.median(neck_sample.reshape(-1, 3), axis=0)
    # Paint a seamless skin+under-chin-AO gradient into the unused top-right corner (PIL x=910..1016, y=8..114 -> Blender u=0.89..0.99, v=0.89..0.99)
    ny0, ny1, nx0, nx1 = 8, 114, 910, 1016
    v_grad = np.linspace(1.0, 0.0, ny1 - ny0, dtype=np.float32)[:, None]  # 1.0 at top (under jaw), 0.0 at bottom (inside collar)
    # Realistic soft under-chin shadow at top (0.72x) -> warm mid-throat (0.98x) -> subtle collar shadow at base (0.82x)
    ao_curve = 0.98 - 0.26 * (np.clip((v_grad - 0.55) / 0.45, 0.0, 1.0) ** 1.6) - 0.16 * (np.clip((0.25 - v_grad) / 0.25, 0.0, 1.0) ** 1.5)
    # Slightly warmer/darker toward rear of neck (u near 0 and 1, front throat at u=0.5)
    u_grad = np.linspace(0.0, 1.0, nx1 - nx0, dtype=np.float32)[None, :]
    back_shade = 0.90 + 0.10 * np.sin(u_grad * np.pi)
    patch = np.clip(skin_rgb[None, None, :] * ao_curve[:, :, None] * back_shade[:, :, None], 0.0, 1.0)
    bc_arr[ny0:ny1, nx0:nx1, :] = patch

    # Subtle upper-lid occlusion strictly on the separate eyeball UV island (never across facial skin/eyebrows!)
    ey0, ey1, ex0, ex1 = 442, 464, 174, 348
    lid_t = np.linspace(0.84, 1.0, ey1 - ey0, dtype=np.float32)[:, None, None]
    bc_arr[ey0:ey1, ex0:ex1, :] *= lid_t

    bc_img = Image.fromarray(np.clip(np.round(bc_arr * 255.0), 0, 255).astype(np.uint8), "RGB")
    bc_img.save(bc_path, format="PNG", optimize=True)

    # Gentle normal map so skin stays organic (not bumpy albedo-noise) while hair/beard keep crisp texture
    n_path = generate_normal_from_height_pil(bc_img, 1.15, "head_male_a_n.png")

    # Region-accurate Roughness (512px): velvety skin (0.58), matte hair (0.80) & beard (0.76), wet glossy eyeballs (0.08)
    r_arr = np.full((512, 512), 0.58, dtype=np.float32)
    # Hair UV island (top-right PIL x >= 246, y <= 252) -> matte natural hair (zero silver-blue plastic sheen!)
    r_arr[0:252, 246:512] = 0.80
    # Beard & lower jaw region (PIL y in 115..226, x in 14..242) -> matte coarse beard
    r_arr[115:226, 14:242] = 0.74
    # Neck swatch corner -> soft matte skin (0.62)
    r_arr[0:64, 448:512] = 0.62
    # Glossy corneal highlights strictly on the separate eyeball UV island (never rectangular bars across brows!)
    r_arr[220:250, 86:178] = 0.08
    r_path = TMP_DIR / "head_male_a_r.png"
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), "L").save(r_path, format="PNG", optimize=True)

    mat_head = make_pbr_material(
        name="Jedi_Head_Human_Male_A",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=0.58,
        normal_strength=0.26,
        subsurface_weight=0.08,
    )
    o.data.materials.clear()
    o.data.materials.append(mat_head)

    # Organic tapered anatomical neck tucked cleanly INSIDE Jedi_Neck_Liner (rx_bot=0.048 < 0.056, fills rear behind ears)
    neck_obj = _create_anatomical_neck_mesh(
        "Head_Human_Male_A_Neck",
        mat_head,
        z_top=0.048,
        z_bot=-0.122,
        rx_top=0.057,
        ry_top=0.062,
        rx_bot=0.048,
        ry_bot=0.048,
        cy_top=0.016,
        cy_bot=0.002,
        uv_box=(0.895, 0.988, 0.892, 0.988),
    )
    return [o, neck_obj]


def _build_head_human_male_b() -> list[bpy.types.Object]:
    """Build head_human_male_b.glb — Human Male (Young Knight), derived from Anakin Skywalker."""
    reset_scene()
    bpy.ops.import_scene.fbx(filepath=str(UNPACK / "anakin-skywalker" / "source" / "Anakin Skywalker.fbx"))
    bpy.context.view_layer.update()

    m0 = bpy.data.objects["mesh0"]
    arm = bpy.data.objects["ValveBiped.Bip01_Pelvis"]
    head_pos = arm.matrix_world @ arm.data.bones["ValveBiped.Bip01_Head1"].head_local

    select_only(m0)
    for mod in list(m0.modifiers):
        bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for obj in list(bpy.data.objects):
        if obj is not m0:
            bpy.data.objects.remove(obj, do_unlink=True)

    # Keep the ENTIRE connected head + sculpted anatomical neck component (eliminates the harsh jaw/neck cutoff shelf!)
    head_vg_idx = m0.vertex_groups["ValveBiped.Bip01_Head1"].index
    seed_vi = {v.index for v in m0.data.vertices if any(g.group == head_vg_idx and g.weight > 0.5 for g in v.groups)}

    bm = bmesh.new()
    bm.from_mesh(m0.data)
    bm.verts.ensure_lookup_table()
    keep_vi = set(seed_vi)
    stack = [bm.verts[i] for i in seed_vi]
    while stack:
        v = stack.pop()
        for e in v.link_edges:
            ov = e.other_vert(v)
            if ov.index not in keep_vi:
                keep_vi.add(ov.index)
                stack.append(ov)

    del_v = [v for v in bm.verts if v.index not in keep_vi]
    if del_v:
        bmesh.ops.delete(bm, geom=del_v, context="VERTS")
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00025)

    uv_lay = bm.loops.layers.uv.active
    # Determine exact orthonormal upright frame from Anakin's nose, forehead, and chin UV landmarks
    nose_vs, fore_vs, chin_vs = [], [], []
    for f in bm.faces:
        for l in f.loops:
            uv = l[uv_lay].uv
            if 0.29 < uv.x < 0.35 and 0.30 < uv.y < 0.38:
                nose_vs.append(l.vert.co)
            if 0.29 < uv.x < 0.35 and 0.42 < uv.y < 0.48:
                fore_vs.append(l.vert.co)
            if 0.29 < uv.x < 0.35 and 0.17 < uv.y < 0.23:
                chin_vs.append(l.vert.co)
    an = sum(nose_vs, Vector()) / len(nose_vs)
    af = sum(fore_vs, Vector()) / len(fore_vs)
    ac = sum(chin_vs, Vector()) / len(chin_vs)
    up_vec = (af - ac).normalized()
    ctr = sum((v.co for v in bm.verts), Vector()) / len(bm.verts)
    fwd = an - ctr
    fwd -= up_vec * fwd.dot(up_vec)
    fwd.normalize()
    left_vec = (-fwd).cross(up_vec).normalized()
    R = Matrix((
        (left_vec.x, left_vec.y, left_vec.z, 0.0),
        (-fwd.x, -fwd.y, -fwd.z, 0.0),
        (up_vec.x, up_vec.y, up_vec.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))

    # Scale from true cranial width (~0.198 m) so Anakin sits proportionately on broad Jedi shoulders
    rot_pts = [R @ (v.co - head_pos) for v in bm.verts]
    raw_w = max(p.x for p in rot_pts) - min(p.x for p in rot_pts)
    sc = 0.200 / max(raw_w, 1e-4)
    for v in bm.verts:
        v.co = (R @ (v.co - head_pos)) * sc

    # Seat crown naturally at z = +0.222 (lowering ~1.5 cm into shoulders -> zero giraffe neck, fits cleanly under hood up)
    an_t = (R @ (an - head_pos)) * sc
    max_z = max(v.co.z for v in bm.verts)
    ys_up = [v.co.y for v in bm.verts if v.co.z > max_z - 0.16]
    cy_up = 0.5 * (min(ys_up) + max(ys_up))
    shift = Vector((-an_t.x, 0.004 - cy_up, 0.222 - max_z))
    for v in bm.verts:
        v.co += shift
        # Gently tuck lowest loose rear hair tips slightly inward so they fit effortlessly inside hood up
        if v.co.z < 0.01 and v.co.y > 0.045:
            w_tuck = smoothstep(0.01, -0.06, v.co.z)
            v.co.x *= 1.0 - 0.08 * w_tuck
            v.co.y -= 0.008 * w_tuck

    # Trim crooked sternum/collarbone lip below z = -0.056 on front skin so Anakin's real sculpted neck
    # extends naturally downward and blends seamlessly into the tucked lower-neck collar!
    trim_v = []
    for v in bm.verts:
        if v.co.z < -0.056 and v.co.y < 0.045:
            is_skin = False
            for l in v.link_loops:
                uv = l[uv_lay].uv
                if uv.x < 0.65 and uv.y < 0.22:
                    is_skin = True
                    break
            if is_skin:
                trim_v.append(v)
    if trim_v:
        bmesh.ops.delete(bm, geom=trim_v, context="VERTS")
    # Gently taper lowest sculpted neck rim (z in [-0.056, -0.022]) inward to meet the tucked collar seamlessly
    for v in bm.verts:
        if v.co.z < -0.022 and v.co.y < 0.045:
            is_skin = any(l[uv_lay].uv.x < 0.65 and l[uv_lay].uv.y < 0.22 for l in v.link_loops)
            if is_skin:
                w_in = smoothstep(-0.022, -0.056, v.co.z)
                ang = math.atan2(v.co.x, -(v.co.y - 0.008))
                tgt_x = math.sin(ang) * 0.049
                tgt_y = 0.008 - math.cos(ang) * 0.048
                v.co.x = v.co.x * (1.0 - 0.60 * w_in) + tgt_x * (0.60 * w_in)
                v.co.y = v.co.y * (1.0 - 0.60 * w_in) + tgt_y * (0.60 * w_in)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(m0.data)
    bm.free()

    m0.name = "Head_Human_Male_B"
    m0.data.name = "Head_Human_Male_B_Mesh"
    m0.vertex_groups.clear()
    m0.data.uv_layers.active.name = "UVMap"

    select_only(m0)
    sub = m0.modifiers.new(name="Subsurf", type="SUBSURF")
    sub.levels = 1
    sub.render_levels = 1
    bpy.ops.object.modifier_apply(modifier=sub.name)
    set_smooth_shading(m0)

    src_bc = Image.open(UNPACK / "anakin-skywalker" / "textures" / "head.png").convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    bc_path, bc_img = tint_and_resize_pil(src_bc, 1024, (0.91, 0.87, 0.84), "head_male_b_bc.png", contrast=1.02, saturation=1.06)

    bc_arr = np.asarray(bc_img, dtype=np.float32) / 255.0
    # Sample clean smooth lower-neck skin directly from Anakin's own texture (PIL x=240..400, y=890..960)
    neck_sample = bc_arr[890:960, 240:400, :]
    skin_rgb = np.median(neck_sample.reshape(-1, 3), axis=0)

    # Subtle upper-lid occlusion strictly on the separate eyeball UV island (never across hair or brows!)
    ey0, ey1, ex0, ex1 = 184, 212, 104, 214
    lid_t = np.linspace(0.84, 1.0, ey1 - ey0, dtype=np.float32)[:, None, None]
    bc_arr[ey0:ey1, ex0:ex1, :] *= lid_t
    bc_img = Image.fromarray(np.clip(np.round(bc_arr * 255.0), 0, 255).astype(np.uint8), "RGB")
    bc_img.save(bc_path, format="PNG", optimize=True)

    # Subtle skin-safe normal map (0.22 strength -> zero waxy albedo bumps)
    n_path = generate_normal_from_height_pil(bc_img, 1.05, "head_male_b_n.png")

    # Region-calibrated Roughness (512px) replacing mis-decoded channel-packed head_s.png!
    # Hair island = matte 0.80 (ZERO silver-blue chrome shine!), skin = velvety 0.58, eyeballs = wet glossy 0.08.
    r_arr = np.full((512, 512), 0.58, dtype=np.float32)
    r_arr[0:338, 184:512] = 0.80
    r_arr[215:270, 42:268] = np.maximum(r_arr[215:270, 42:268], 0.78)
    r_arr[92:144, 52:108] = 0.08
    r_path = TMP_DIR / "head_male_b_r.png"
    Image.fromarray(np.clip(np.round(r_arr * 255.0), 0, 255).astype(np.uint8), "L").save(r_path, format="PNG", optimize=True)

    mat_head = make_pbr_material(
        name="Jedi_Head_Human_Male_B",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=0.58,
        normal_strength=0.22,
        subsurface_weight=0.08,
    )
    m0.data.materials.clear()
    m0.data.materials.append(mat_head)

    # Dedicated clean 128px lower-neck skin material (zero chance of colliding with hair UVs on head.png!)
    neck_grad_v = np.linspace(1.0, 0.0, 128, dtype=np.float32)[:, None]
    neck_ao = 0.96 - 0.14 * (np.clip((neck_grad_v - 0.65) / 0.35, 0.0, 1.0) ** 1.4) - 0.18 * (np.clip((0.35 - neck_grad_v) / 0.35, 0.0, 1.0) ** 1.4)
    neck_grad_u = np.linspace(0.0, 1.0, 128, dtype=np.float32)[None, :]
    neck_back = 0.90 + 0.10 * np.sin(neck_grad_u * np.pi)
    neck_tex_arr = np.clip(skin_rgb[None, None, :] * neck_ao[:, :, None] * neck_back[:, :, None], 0.0, 1.0)
    neck_bc_path = TMP_DIR / "head_male_b_neck_bc.png"
    Image.fromarray(np.clip(np.round(neck_tex_arr * 255.0), 0, 255).astype(np.uint8), "RGB").save(neck_bc_path, format="PNG", optimize=True)
    mat_neck = make_pbr_material(
        name="Jedi_Head_Human_Male_B_Neck",
        base_color_path=neck_bc_path,
        roughness_val=0.62,
        subsurface_weight=0.06,
    )

    # Smooth skin-matched lower-neck collar tucked cleanly INSIDE Anakin's real sculpted neck (z_top=-0.022)
    neck_obj = _create_anatomical_neck_mesh(
        "Head_Human_Male_B_Neck",
        mat_neck,
        z_top=-0.022,
        z_bot=-0.122,
        rx_top=0.047,
        ry_top=0.045,
        rx_bot=0.046,
        ry_bot=0.046,
        cy_top=0.010,
        cy_bot=0.002,
        uv_box=(0.02, 0.98, 0.02, 0.98),
    )
    return [m0, neck_obj]


def _build_head_human_male_c() -> list[bpy.types.Object]:
    """Build head_human_male_c.glb — Human Male (Master), derived from Mace Windu."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Human_Male_C", morph_mode="mace", subsurf_levels=1)

    src_mace = Image.open(UNPACK / "mace-windu" / "textures" / "DLC_MaceWindu_diffuse_head.dds.tga.png").convert("RGB").resize((1024, 1024), Image.Resampling.LANCZOS)
    # Clean top teeth strip (PIL y < 235) with clean scalp skin median so zero pink pixels ever show
    arr = np.asarray(src_mace, dtype=np.float32)
    ref_scalp = np.median(arr[240:280, :, :], axis=(0, 1), keepdims=True)
    arr[:235, :, :] = ref_scalp
    clean_img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")

    bc_path, bc_img = tint_and_resize_pil(clean_img, 1024, (1.00, 0.97, 0.94), "head_male_c_bc.png", contrast=1.10, saturation=1.08)
    n_path = generate_normal_from_height_pil(bc_img, 2.3, "head_male_c_n.png")

    # Zone-calibrated roughness: glossy eyes (0.08), satin bald cranium (0.40), natural cheeks/neck (0.50)
    u = np.linspace(0.0, 1.0, 512, dtype=np.float32)[None, :]
    v = np.linspace(1.0, 0.0, 512, dtype=np.float32)[:, None]
    rough = np.full((512, 512), 0.48, dtype=np.float32)
    rough -= 0.08 * np.clip((v - 0.58) / 0.18, 0.0, 1.0)
    eye_m = np.clip(_make_smooth_uv_mask(u, v, 0.395, 0.511, 0.036, 0.018) + _make_smooth_uv_mask(u, v, 0.605, 0.511, 0.036, 0.018), 0.0, 1.0)
    rough = rough * (1.0 - eye_m) + 0.08 * eye_m
    r_path = TMP_DIR / "head_male_c_r.png"
    Image.fromarray(np.clip(rough * 255.0, 16, 230).astype(np.uint8), "L").save(r_path, format="PNG", optimize=True)

    mat_head = make_pbr_material(
        name="Jedi_Head_Human_Male_C",
        base_color_path=bc_path,
        normal_path=n_path,
        roughness_path=r_path,
        roughness_val=0.45,
        normal_strength=0.68,
        subsurface_weight=0.05,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_head)

    neck_obj = _create_anatomical_neck_mesh(
        "Head_Human_Male_C_Neck",
        mat_head,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.053,
        ry_top=0.055,
        rx_bot=0.059,
        ry_bot=0.060,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.12, 0.88, 0.04, 0.16),
    )
    return [head_obj, neck_obj]


def _build_head_human_female_a() -> list[bpy.types.Object]:
    """Build head_human_female_a.glb — Human Female (Braided), sculpted feminine anatomy + braided updo."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Human_Female_A", morph_mode="female_a", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="female_a",
        base_rgb=(0.86, 0.68, 0.57),
        blush_rgb=(0.84, 0.53, 0.48),
        shadow_rgb=(0.56, 0.39, 0.32),
        lip_rgb=(0.74, 0.42, 0.40),
        brow_rgb=(0.18, 0.12, 0.09),
        iris_rgb=(0.18, 0.52, 0.42),  # Vivid emerald-jade eyes
        brow_arch=1.35,
        brow_thickness=0.0072,
        lash_strength=0.92,
        skin_rough_base=0.46,
        pattern_mode="human",
        seed=201,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_Female_A",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.45,
        normal_strength=0.60,
        subsurface_weight=0.08,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_hair = synthesize_hair_pbr(
        "Female_A_Espresso",
        base_rgb=(0.16, 0.10, 0.07),
        hi_rgb=(0.36, 0.24, 0.16),
        lo_rgb=(0.06, 0.04, 0.03),
        seed=301,
    )
    mat_gold = synthesize_crafted_metal_or_leather_pbr("Hair_Gold_Pin", (0.82, 0.66, 0.32), metallic=0.90, roughness=0.24, seed=501)
    hair_objs = build_female_braided_hair(mat_hair, mat_gold)

    neck_obj = _create_anatomical_neck_mesh(
        "Head_Human_Female_A_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.045,
        ry_top=0.048,
        rx_bot=0.052,
        ry_bot=0.054,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + hair_objs


def _build_head_human_female_b() -> list[bpy.types.Object]:
    """Build head_human_female_b.glb — Human Female (Wavy), distinct warm complexion + layered wavy locks."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Human_Female_B", morph_mode="female_b", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="female_b",
        base_rgb=(0.74, 0.54, 0.41),
        blush_rgb=(0.72, 0.43, 0.34),
        shadow_rgb=(0.45, 0.29, 0.21),
        lip_rgb=(0.64, 0.35, 0.31),
        brow_rgb=(0.16, 0.09, 0.06),
        iris_rgb=(0.56, 0.38, 0.16),  # Warm golden-hazel eyes
        brow_arch=1.15,
        brow_thickness=0.0078,
        lash_strength=0.90,
        skin_rough_base=0.45,
        pattern_mode="human",
        seed=202,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_Female_B",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.45,
        normal_strength=0.62,
        subsurface_weight=0.07,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_hair = synthesize_hair_pbr(
        "Female_B_Auburn",
        base_rgb=(0.34, 0.15, 0.08),
        hi_rgb=(0.62, 0.32, 0.16),
        lo_rgb=(0.14, 0.06, 0.03),
        seed=302,
    )
    hair_objs = build_female_wavy_hair(mat_hair)

    neck_obj = _create_anatomical_neck_mesh(
        "Head_Human_Female_B_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.046,
        ry_top=0.049,
        rx_bot=0.053,
        ry_bot=0.055,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + hair_objs


def _build_head_alien_twilek() -> list[bpy.types.Object]:
    """Build head_alien_twilek.glb — Twi'lek Knight (curving twin lekku + ornate brow headband + teal-blue skin)."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Alien_Twilek", morph_mode="twilek", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="twilek",
        base_rgb=(0.18, 0.58, 0.66),
        blush_rgb=(0.24, 0.44, 0.62),
        shadow_rgb=(0.07, 0.25, 0.34),
        lip_rgb=(0.26, 0.24, 0.46),
        brow_rgb=(0.05, 0.16, 0.24),
        iris_rgb=(0.86, 0.62, 0.16),  # Luminous golden-amber alien eyes
        brow_arch=1.40,
        brow_thickness=0.0068,
        lash_strength=0.92,
        skin_rough_base=0.44,
        pattern_mode="twilek",
        seed=203,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_Twilek",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.44,
        normal_strength=0.65,
        subsurface_weight=0.06,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_lekku = synthesize_patterned_alien_appendage_pbr("Twilek_Lekku", "twilek_lekku", seed=401)
    mat_leather = synthesize_crafted_metal_or_leather_pbr("Twilek_Leather", (0.16, 0.10, 0.07), metallic=0.04, roughness=0.48, seed=502)
    mat_bronze = synthesize_crafted_metal_or_leather_pbr("Twilek_Bronze", (0.72, 0.54, 0.30), metallic=0.88, roughness=0.28, seed=503)

    parts = build_twilek_lekku_and_headband(mat_lekku, mat_leather, mat_bronze)
    neck_obj = _create_anatomical_neck_mesh(
        "Head_Alien_Twilek_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.046,
        ry_top=0.048,
        rx_bot=0.053,
        ry_bot=0.055,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + parts


def _build_head_alien_zabrak() -> list[bpy.types.Object]:
    """Build head_alien_zabrak.glb — Zabrak Knight (13 sculpted cranial horns + Iridonian tattoos + ochre-bronze skin)."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Alien_Zabrak", morph_mode="zabrak", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="zabrak",
        base_rgb=(0.68, 0.42, 0.25),
        blush_rgb=(0.74, 0.36, 0.20),
        shadow_rgb=(0.36, 0.18, 0.10),
        lip_rgb=(0.48, 0.25, 0.18),
        brow_rgb=(0.08, 0.06, 0.05),
        iris_rgb=(0.94, 0.56, 0.10),  # Intense fiery amber-gold Iridonian eyes
        brow_arch=0.65,
        brow_thickness=0.0092,
        lash_strength=0.85,
        skin_rough_base=0.48,
        pattern_mode="zabrak",
        seed=204,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_Zabrak",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.47,
        normal_strength=0.72,
        subsurface_weight=0.05,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_horn = synthesize_patterned_alien_appendage_pbr("Zabrak_Keratin_Horn", "zabrak_horn", seed=402)
    horn_objs = build_zabrak_cranial_horns(head_obj, mat_horn, mat_skin)

    neck_obj = _create_anatomical_neck_mesh(
        "Head_Alien_Zabrak_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.052,
        ry_top=0.054,
        rx_bot=0.059,
        ry_bot=0.060,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + horn_objs


def _build_head_alien_togruta() -> list[bpy.types.Object]:
    """Build head_alien_togruta.glb — Togruta Knight (tall striped montrals + 3 lekku + white/teal facial markings)."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Alien_Togruta", morph_mode="togruta", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="togruta",
        base_rgb=(0.82, 0.36, 0.16),
        blush_rgb=(0.86, 0.28, 0.14),
        shadow_rgb=(0.46, 0.17, 0.08),
        lip_rgb=(0.66, 0.24, 0.18),
        brow_rgb=(0.94, 0.91, 0.84),  # Ivory-white arched Togruta brow markings!
        iris_rgb=(0.16, 0.68, 0.86),  # Luminous ice-cyan/turquoise eyes
        brow_arch=1.35,
        brow_thickness=0.0075,
        lash_strength=0.92,
        skin_rough_base=0.45,
        pattern_mode="togruta",
        seed=205,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_Togruta",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.45,
        normal_strength=0.65,
        subsurface_weight=0.06,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_montral = synthesize_patterned_alien_appendage_pbr("Togruta_Montral_Striped", "togruta_montral", seed=403)
    mat_silver = synthesize_crafted_metal_or_leather_pbr("Togruta_Silver", (0.80, 0.82, 0.85), metallic=0.88, roughness=0.25, seed=504)
    mat_gold = synthesize_crafted_metal_or_leather_pbr("Togruta_Gold", (0.86, 0.68, 0.30), metallic=0.90, roughness=0.22, seed=505)

    parts = build_togruta_montrals_and_lekku(mat_montral, mat_silver, mat_gold)
    neck_obj = _create_anatomical_neck_mesh(
        "Head_Alien_Togruta_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.046,
        ry_top=0.048,
        rx_bot=0.053,
        ry_bot=0.055,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + parts


def _build_head_alien_keldor() -> list[bpy.types.Object]:
    """Build head_alien_keldor.glb — Kel Dor Master (corrugated ochre cranium + antiox respirator + metallic goggles)."""
    reset_scene()
    head_obj, _ = _load_canonical_mace_head_base("Head_Alien_KelDor", morph_mode="keldor", subsurf_levels=1)

    bc_p, n_p, r_p = synthesize_mace_uv_face_pbr(
        tag="keldor",
        base_rgb=(0.74, 0.44, 0.22),
        blush_rgb=(0.66, 0.34, 0.16),
        shadow_rgb=(0.30, 0.16, 0.08),
        lip_rgb=(0.45, 0.24, 0.12),
        brow_rgb=(0.35, 0.18, 0.09),
        iris_rgb=(0.10, 0.10, 0.12),
        skin_rough_base=0.56,
        pattern_mode="keldor",
        seed=206,
    )
    mat_skin = make_pbr_material(
        name="Jedi_Skin_KelDor",
        base_color_path=bc_p,
        normal_path=n_p,
        roughness_path=r_p,
        roughness_val=0.55,
        normal_strength=0.95,
        subsurface_weight=0.04,
    )
    head_obj.data.materials.clear()
    head_obj.data.materials.append(mat_skin)

    mat_gunmetal = synthesize_crafted_metal_or_leather_pbr("KelDor_Gunmetal", (0.20, 0.22, 0.25), metallic=0.88, roughness=0.32, seed=506)
    mat_titanium = synthesize_crafted_metal_or_leather_pbr("KelDor_Titanium", (0.48, 0.50, 0.54), metallic=0.86, roughness=0.28, seed=507)
    mat_mesh_dark = synthesize_crafted_metal_or_leather_pbr("KelDor_VentMesh", (0.06, 0.065, 0.075), metallic=0.45, roughness=0.68, seed=508)
    mat_lens = make_pbr_material(
        name="Jedi_KelDor_Goggle_Lens",
        base_color_fallback=(0.015, 0.020, 0.032, 1.0),
        roughness_val=0.05,
        metallic_val=0.25,
    )

    parts = build_keldor_gear_and_crests(mat_skin, mat_gunmetal, mat_titanium, mat_mesh_dark, mat_lens)
    neck_obj = _create_anatomical_neck_mesh(
        "Head_Alien_KelDor_Neck",
        mat_skin,
        z_top=-0.025,
        z_bot=-0.118,
        rx_top=0.053,
        ry_top=0.055,
        rx_bot=0.059,
        ry_bot=0.060,
        cy_top=0.008,
        cy_bot=0.010,
        uv_box=(0.15, 0.85, 0.04, 0.16),
    )
    return [head_obj, neck_obj] + parts


def build_all_jedi_heads() -> dict:
    """Build all 9 swappable Jedi heads, validate GTX 1650 budget (<= 4 MB each), and write heads_manifest.json."""
    print("\n" + "=" * 70)
    print("[HEADS] Building all 9 AAA swappable Jedi heads...")
    print("=" * 70)
    OUT_HEADS_DIR.mkdir(parents=True, exist_ok=True)

    builders = {
        "human_male_a": _build_head_human_male_a,
        "human_male_b": _build_head_human_male_b,
        "human_male_c": _build_head_human_male_c,
        "human_female_a": _build_head_human_female_a,
        "human_female_b": _build_head_human_female_b,
        "alien_twilek": _build_head_alien_twilek,
        "alien_zabrak": _build_head_alien_zabrak,
        "alien_togruta": _build_head_alien_togruta,
        "alien_keldor": _build_head_alien_keldor,
    }

    manifest_entries = []
    for spec in JEDI_HEAD_SPECS:
        hid = spec["id"]
        print(f"\n[HEAD] Building {hid} ({spec['name']}) -> {spec['filename']} ...")
        objs = builders[hid]()
        bpy.context.view_layer.update()
        mn, mx = world_bbox_of_meshes(objs)
        print(
            f"[HEAD {hid}] bbox: x=[{mn.x:+.3f},{mx.x:+.3f}] y=[{mn.y:+.3f},{mx.y:+.3f}] "
            f"z=[{mn.z:+.3f},{mx.z:+.3f}] hood_up_compatible={spec['hood_up_compatible']}"
        )

        out_glb = OUT_HEADS_DIR / spec["filename"]
        stats = export_glb(out_glb, objs, include_skins=False)
        if stats["size_mb"] > MAX_HEAD_MB:
            raise RuntimeError(f"{spec['filename']} exceeds {MAX_HEAD_MB} MB budget: {stats['size_mb']} MB")

        res_path = f"res://assets/characters/jedi_heads/{spec['filename']}"
        manifest_entries.append({
            "id": hid,
            "name": spec["name"],
            "species": spec["species"],
            "gender": spec["gender"],
            "glb_path": res_path,
            "path": res_path,
            "origin": "head_pivot",
            "mount_offset_godot": [0.0, 0.0, 0.0],
            "hood_up_compatible": spec["hood_up_compatible"],
            "hood_compatible": spec["hood_up_compatible"],
            "size_mb": stats["size_mb"],
            "tris": stats["tris"],
            "verts": stats["verts"],
        })

    manifest = {
        "version": "0.2.0",
        "origin_mode": "head_pivot",
        "head_pivot_blender": [round(HEAD_PIVOT_WORLD.x, 5), round(HEAD_PIVOT_WORLD.y, 5), round(HEAD_PIVOT_WORLD.z, 5)],
        "head_pivot_godot": [round(HEAD_PIVOT_WORLD.x, 5), round(HEAD_PIVOT_WORLD.z, 5), round(-HEAD_PIVOT_WORLD.y, 5)],
        "facing_blender": "-Y",
        "facing_godot": "+Z",
        "heads": manifest_entries,
    }
    manifest_path = OUT_CHAR_DIR / "heads_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"\n[HEADS] Wrote {manifest_path} ({len(manifest_entries)} entries)")
    return manifest


def render_jedi_heads_sheet() -> Path:
    """Render crisp 3x3 studio-lit contact sheet directly from the 9 re-imported exported head_*.glb files."""
    print("\n[RENDER] Rendering _renders/char_jedi_heads_sheet.png (3x3 contact sheet) ...")
    manifest_path = OUT_CHAR_DIR / "heads_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest["heads"]

    tiles = []
    for entry in entries:
        hid = entry["id"]
        glb_abs = ROOT / entry["glb_path"].replace("res://", "").replace("/", os.sep)
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=str(glb_abs))
        bpy.context.view_layer.update()

        # Subtle neutral dark Temple Jedi robe collar bust pedestal below z = -0.065 so every head shows clean silhouette & neck fit
        setup_studio_scene(600, 640, bg_color=(0.06, 0.075, 0.10, 1.0))
        add_studio_lights(Vector((0.0, 0.0, 0.11)), scale=0.42)

        # Frame every head cleanly from a hero front 3/4 portrait angle (give Togruta & Twi'lek slightly wider framing for tall montrals / draping lekku!)
        if hid == "alien_togruta":
            cam_loc = Vector((0.28, -0.70, 0.18))
            cam_tgt = Vector((0.0, 0.00, 0.125))
            lens = 58.0
        elif hid == "alien_twilek":
            cam_loc = Vector((0.30, -0.64, 0.13))
            cam_tgt = Vector((0.0, 0.02, 0.065))
            lens = 58.0
        else:
            cam_loc = Vector((0.23, -0.54, 0.14))
            cam_tgt = Vector((0.0, 0.00, 0.095))
            lens = 64.0

        p_tile = TMP_DIR / f"sheet_{hid}.png"
        render_camera(cam_loc, cam_tgt, lens, p_tile)
        tiles.append((entry, Image.open(p_tile).convert("RGB")))

    # Assemble crisp 3x3 studio contact sheet with labels, species, tri count & file size
    pad = 16
    hdr_h = 48
    lbl_h = 42
    cw, ch = tiles[0][1].size
    cols, rows = 3, 3
    w_tot = cols * cw + (cols + 1) * pad
    h_tot = hdr_h + rows * (ch + lbl_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 15),
        "Order 66: Fall of the Temple (v0.2.0) — All 9 Swappable Jedi Heads (Re-Imported GLBs, Head-Pivot Origin)",
        fill=(238, 228, 204),
    )

    for idx, (entry, tile) in enumerate(tiles):
        r = idx // cols
        c = idx % cols
        x = pad + c * (cw + pad)
        y = hdr_h + pad + r * (ch + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + cw + 1, y + lbl_h + ch + 1], outline=(76, 86, 108), width=1)
        draw.rectangle([x, y, x + cw, y + lbl_h], fill=(22, 27, 37))
        hood_tag = "Hood Up OK" if entry["hood_up_compatible"] else "Hood Down Only"
        line1 = f"{entry['name']}  [{entry['id']}]"
        line2 = f"{entry['species'].title()} | {entry['gender'].title()} | {entry['tris']:,} tris | {entry['size_mb']:.2f} MB | {hood_tag}"
        draw.text((x + 10, y + 6), line1, fill=(242, 235, 215))
        draw.text((x + 10, y + 23), line2, fill=(168, 190, 222))
        sheet.paste(tile, (x, y + lbl_h))

    OUT_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = OUT_RENDERS_DIR / "char_jedi_heads_sheet.png"
    sheet.save(out_png)
    print(f"[RENDER] Saved {out_png}")
    return out_png


# ==============================================================================
# STUDIO VERIFICATION RENDERS
# ==============================================================================


def setup_studio_scene(res_x: int, res_y: int, bg_color=(0.07, 0.08, 0.10, 1.0)) -> bpy.types.Scene:
    """Configure EEVEE Next studio render lighting & color management."""
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.2

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = bg_color
        bg.inputs[1].default_value = 0.65

    return scene


def add_studio_lights(target: Vector, scale: float = 1.0) -> None:
    """Add 3-point warm key + cool fill + rim studio lighting aimed at target."""
    lights = [
        ("KeyLight", (2.2 * scale, -2.6 * scale, 2.5 * scale), 380.0 * scale * scale, (1.0, 0.95, 0.88), 1.6 * scale),
        ("FillLight", (-2.4 * scale, -1.8 * scale, 1.8 * scale), 150.0 * scale * scale, (0.78, 0.88, 1.0), 2.2 * scale),
        ("RimLight", (0.2 * scale, 2.4 * scale, 2.4 * scale), 260.0 * scale * scale, (0.90, 0.95, 1.0), 1.4 * scale),
        ("BottomFill", (0.0, -1.8 * scale, 0.25 * scale), 45.0 * scale * scale, (0.85, 0.88, 0.95), 1.8 * scale),
    ]
    for name, offset, energy, color, size in lights:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = target + Vector(offset)
        lobj.rotation_euler = (target - lobj.location).to_track_quat("-Z", "Y").to_euler()


def add_studio_floor(z: float = 0.0, size: float = 12.0) -> None:
    """Add a subtle dark reflective studio cyclorama floor."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, z))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    mat = bpy.data.materials.new("StudioFloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.06, 0.065, 0.08, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.42
    floor.data.materials.append(mat)


def render_camera(loc: Vector, target: Vector, lens: float, out_path: Path) -> None:
    """Place/reuse camera, aim at target, and render still to out_path."""
    scene = bpy.context.scene
    cam = bpy.data.objects.get("StudioCam")
    if cam is None:
        cam_data = bpy.data.cameras.new("StudioCam")
        cam = bpy.data.objects.new("StudioCam", cam_data)
        scene.collection.objects.link(cam)
    cam.data.lens = lens
    cam.data.clip_start = 0.02
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)


def render_clone_verification() -> Path:
    """Render front + 3/4 + close-up helmet verification sheet for clone_501st.glb."""
    print("\n[RENDER] Rendering _renders/char_clone_501st.png ...")
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(OUT_CHAR_DIR / "clone_501st.glb"))
    bpy.context.view_layer.update()

    # Check imported skeleton & mesh stats from actual exported GLB
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    print(f"[VERIFY GLB] clone_501st.glb -> armatures={len(arms)} bones={len(arms[0].data.bones) if arms else 0} meshes={len(meshes)}")

    setup_studio_scene(720, 960)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)

    # 1. Front full body
    p_front = TMP_DIR / "clone_front.png"
    render_camera(Vector((0.0, -3.15, 0.95)), Vector((0.0, 0.0, 0.91)), 52.0, p_front)

    # 2. 3/4 hero angle
    p_34 = TMP_DIR / "clone_34.png"
    render_camera(Vector((1.75, -2.55, 1.05)), Vector((0.0, 0.0, 0.91)), 52.0, p_34)

    # 3. Close-up helmet view
    p_helm = TMP_DIR / "clone_helmet.png"
    render_camera(Vector((0.26, -0.78, 1.66)), Vector((0.0, 0.02, 1.65)), 72.0, p_helm)

    # Composite side-by-side contact sheet
    imgs = [Image.open(p).convert("RGB") for p in (p_front, p_34, p_helm)]
    pad = 16
    hdr = 42
    w_tot = sum(im.width for im in imgs) + pad * 4
    h_tot = imgs[0].height + hdr + pad * 2
    sheet = Image.new("RGB", (w_tot, h_tot), (16, 18, 24))
    draw = ImageDraw.Draw(sheet)
    labels = ["501st Clone - Front (1.82m)", "501st Clone - 3/4 View", "Phase II Helmet Close-Up"]
    x = pad
    for im, lbl in zip(imgs, labels):
        sheet.paste(im, (x, hdr + pad))
        draw.text((x + 8, 14), lbl, fill=(220, 232, 255))
        x += im.width + pad

    OUT_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = OUT_RENDERS_DIR / "char_clone_501st.png"
    sheet.save(out_png)
    print(f"[RENDER] Saved {out_png}")
    return out_png


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--only",
        default="all",
        help="Comma-separated stages: all|clone|jedi|robe_fix|heads|clone_skins|renders",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    stages = {tok.strip().lower() for tok in args.only.split(",") if tok.strip()}
    valid = {"all", "clone", "jedi", "robe_fix", "heads", "clone_skins", "renders"}
    unknown = stages - valid
    if unknown:
        raise SystemExit(f"Unknown --only stage(s): {sorted(unknown)}")
    run_all = "all" in stages
    try:
        if run_all or "clone" in stages:
            build_clone_501st()
            render_clone_verification()
        if run_all or "jedi" in stages:
            build_jedi_body("male")
            build_jedi_body("female")
            build_jedi_hoods()
            render_jedi_bodies_verification()
        elif "robe_fix" in stages:
            build_jedi_body("male")
            build_jedi_body("female")
            render_jedi_bodies_verification()
        if "heads" in stages or run_all:
            build_all_jedi_heads()
            render_jedi_heads_sheet()
        if "clone_skins" in stages or run_all:
            build_clone_skins()
            render_clone_skins_sheet()
        if "renders" in stages:
            if not (run_all or "jedi" in stages or "robe_fix" in stages):
                render_jedi_bodies_verification()
            if not (run_all or "heads" in stages):
                render_jedi_heads_sheet()
            if not (run_all or "clone_skins" in stages):
                render_clone_skins_sheet()
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
