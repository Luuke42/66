#!/usr/bin/env python3
"""Build 6 CC0 MakeHuman heads + 7 modular CC0 hairstyles for Order 66: Fall of the Temple.

Sources (cached externally in %LOCALAPPDATA%\\Order66_Cache\\makehuman_cc0, never committed):
  - MakeHuman hm08 base.obj & macrodetails/*.target.gz (MPFB2 GitHub, CC0 1.0)
  - makehuman_system_assets_cc0.zip (MakeHuman Community, CC0 1.0)
  - hair01_cc0.zip (MakeHuman Community, CC0 1.0)

Exports:
  - assets/characters/jedi_heads/head_mh_*.glb (6 GLBs, <= 4.0 MB each)
  - assets/characters/jedi_hair/hair_*.glb (7 GLBs, <= 2.5 MB each)
  - updates assets/characters/heads_manifest.json (preserves existing 4 heads + adds hair_catalog)
  - _renders/char_jedi_heads_sheet.png (5x2 grid of ALL 10 heads)
  - _renders/char_jedi_hair_sheet.png (4x2 grid of modular hairstyles)
"""

from __future__ import annotations

import gzip
import json
import math
import os
import sys
import tempfile
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = Path(os.path.expandvars(r"%LOCALAPPDATA%\Order66_Cache\makehuman_cc0"))
EXTRACTED_DIR = CACHE_DIR / "extracted"
BASE_OBJ = CACHE_DIR / "base.obj"
TARGETS_DIR = CACHE_DIR / "targets"

HEADS_DIR = PROJECT_ROOT / "assets" / "characters" / "jedi_heads"
HAIR_DIR = PROJECT_ROOT / "assets" / "characters" / "jedi_hair"
MANIFEST_PATH = PROJECT_ROOT / "assets" / "characters" / "heads_manifest.json"
RENDERS_DIR = PROJECT_ROOT / "_renders"

MAX_HEAD_MB = 4.0
MAX_HAIR_MB = 2.5
HEAD_PIVOT_BLENDER = (-0.00043, 0.05095, 1.57852)
HEAD_PIVOT_GODOT = [-0.00043, 1.57852, -0.05095]

# Target eye-to-crown height in meters (matches existing head_human_male_a/b/c.glb)
TARGET_EYE_TO_CROWN_M = 0.125
TARGET_EYE_Z_BLENDER = 0.106
NECK_CAP_Z_BLENDER = -0.122
NECK_SLICE_MH_OFFSET = -1.32  # dm below eye_mid (y ~ 5.96 dm in base.obj, clean above shoulders)

HEAD_SPECS = [
    {
        "id": "mh_female_caucasian",
        "name": "Jedi Knight (Woman A)",
        "species": "human",
        "gender": "female",
        "target": "caucasian-female-young.target.gz",
        "skin": "skins/young_caucasian_female2/young_lightskinned_female_diffuse2.png",
        "eye_tex": "eyes/materials/blue_eye.png",
        "eyebrow": "eyebrows/eyebrow002",
        "eyelash": "eyelashes/eyelashes01",
        "brow_tint": (0.28, 0.19, 0.12),
        "default_hair": "braid_guardian",
        "default_hair_color_index": 2,
        "roughness": 0.54,
        "blend_base": 0.18,
    },
    {
        "id": "mh_female_asian",
        "name": "Jedi Consular (Woman B)",
        "species": "human",
        "gender": "female",
        "target": "asian-female-young.target.gz",
        "skin": "skins/young_asian_female/young_asian_female_diffuse.png",
        "eye_tex": "eyes/materials/brown_eye.png",
        "eyebrow": "eyebrows/eyebrow004",
        "eyelash": "eyelashes/eyelashes02",
        "brow_tint": (0.09, 0.08, 0.08),
        "default_hair": "bob_consular",
        "default_hair_color_index": 0,
        "roughness": 0.52,
        "blend_base": 0.18,
    },
    {
        "id": "mh_female_african",
        "name": "Jedi Sentinel (Woman C)",
        "species": "human",
        "gender": "female",
        "target": "african-female-young.target.gz",
        "skin": "skins/young_african_female/young_darkskinned_female_diffuse.png",
        "eye_tex": "eyes/materials/brown_eye.png",
        "eyebrow": "eyebrows/eyebrow003",
        "eyelash": "eyelashes/eyelashes01",
        "brow_tint": (0.06, 0.05, 0.05),
        "default_hair": "afro_knight",
        "default_hair_color_index": 0,
        "roughness": 0.50,
        "blend_base": 0.18,
    },
    {
        "id": "mh_male_young",
        "name": "Jedi Padawan (Man A)",
        "species": "human",
        "gender": "male",
        "target": "caucasian-male-young.target.gz",
        "skin": "skins/young_caucasian_male2/young_lightskinned_male_diffuse2.png",
        "eye_tex": "eyes/materials/green_eye.png",
        "eyebrow": "eyebrows/eyebrow001",
        "eyelash": "eyelashes/eyelashes01",
        "brow_tint": (0.24, 0.16, 0.10),
        "default_hair": "messy_padawan",
        "default_hair_color_index": 1,
        "roughness": 0.55,
        "blend_base": 0.15,
    },
    {
        "id": "mh_male_asian",
        "name": "Jedi Guardian (Man B)",
        "species": "human",
        "gender": "male",
        "target": "asian-male-young.target.gz",
        "skin": "skins/young_asian_male/young_asian_male_diffuse.png",
        "eye_tex": "eyes/materials/brownlight_eye.png",
        "eyebrow": "eyebrows/eyebrow005",
        "eyelash": "eyelashes/eyelashes01",
        "brow_tint": (0.08, 0.07, 0.07),
        "default_hair": "short_knight",
        "default_hair_color_index": 0,
        "roughness": 0.53,
        "blend_base": 0.15,
    },
    {
        "id": "mh_male_elder",
        "name": "Jedi Master (Elder)",
        "species": "human",
        "gender": "male",
        "target": "caucasian-male-old.target.gz",
        "skin": "skins/old_caucasian_male/old_lightskinned_male_diffuse.png",
        "eye_tex": "eyes/materials/grey_eye.png",
        "eyebrow": "eyebrows/eyebrow006",
        "eyelash": "eyelashes/eyelashes01",
        "brow_tint": (0.62, 0.62, 0.64),
        "default_hair": "long_master",
        "default_hair_color_index": 5,
        "roughness": 0.60,
        "blend_base": 0.15,
    },
]

HAIR_SPECS = [
    {
        "id": "short_knight",
        "name": "Short Jedi Crop",
        "folder": "hair/short02",
        "mhclo": "short02.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.022,
    },
    {
        "id": "messy_padawan",
        "name": "Messy Padawan Cut",
        "folder": "hair/culturalibre_hair_02",
        "mhclo": "culturalibre_hair_02.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.026,
    },
    {
        "id": "bob_consular",
        "name": "Consular Sleek Bob",
        "folder": "hair/bob02",
        "mhclo": "bob02.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.024,
    },
    {
        "id": "braid_guardian",
        "name": "Guardian Hair Bun",
        "folder": "hair/rehmanpolanski_hair_bun_brown",
        "mhclo": "rehmanpolanski_hair_bun_brown.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.022,
        "alpha_thresh": 0.42,
    },
    {
        "id": "ponytail_sentinel",
        "name": "Sentinel High Ponytail",
        "folder": "hair/ponytail01",
        "mhclo": "ponytail01.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.022,
        "alpha_thresh": 0.40,
    },
    {
        "id": "long_master",
        "name": "Master Long Flow",
        "folder": "hair/long01",
        "mhclo": "long01.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.028,
        "alpha_thresh": 0.40,
    },
    {
        "id": "afro_knight",
        "name": "Coiled Natural Afro",
        "folder": "hair/afro01",
        "mhclo": "afro01.mhclo",
        "opaque": False,
        "tex_size": 1024,
        "expand": 1.008,
        "alpha_thresh": 0.56,
        "lum_target": 0.62,
    },
]


# =============================================================================
# Parsing MakeHuman base.obj, .target.gz, .mhclo, .mhmat
# =============================================================================


def parse_obj(path: Path) -> tuple[list[tuple[float, float, float]], list[tuple[float, float]], list[tuple[str, list[list[tuple[int, int]]]]]]:
    """Parse OBJ preserving vertex positions, UVs, and grouped faces (v_idx, vt_idx)."""
    verts: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    groups: list[tuple[str, list[list[tuple[int, int]]]]] = []
    cur_name = "default"
    cur_faces: list[list[tuple[int, int]]] = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("vt "):
                p = line.split()
                uvs.append((float(p[1]), float(p[2])))
            elif line.startswith("g ") or line.startswith("o "):
                if cur_faces:
                    groups.append((cur_name, cur_faces))
                    cur_faces = []
                cur_name = line.split(None, 1)[1].strip()
            elif line.startswith("f "):
                face: list[tuple[int, int]] = []
                for tok in line.split()[1:]:
                    parts = tok.split("/")
                    vi = int(parts[0]) - 1
                    ti = int(parts[1]) - 1 if len(parts) > 1 and parts[1] else -1
                    face.append((vi, ti))
                if len(face) >= 3:
                    cur_faces.append(face)
    if cur_faces:
        groups.append((cur_name, cur_faces))
    return verts, uvs, groups


def load_morphed_base(base_verts: list[tuple[float, float, float]], target_path: Path | None, blend_base: float = 0.0) -> list[tuple[float, float, float]]:
    out = [[v[0], v[1], v[2]] for v in base_verts]
    if target_path is not None and target_path.exists():
        w = 1.0 - blend_base
        with gzip.open(target_path, "rt", encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                p = line.split()
                idx = int(p[0])
                out[idx][0] += float(p[1]) * w
                out[idx][1] += float(p[2]) * w
                out[idx][2] += float(p[3]) * w
    return [(v[0], v[1], v[2]) for v in out]


def parse_mhclo(mhclo_path: Path) -> dict:
    info: dict = {
        "obj_file": None,
        "material": None,
        "x_scale": None,
        "y_scale": None,
        "z_scale": None,
        "verts": [],
    }
    in_verts = False
    with open(mhclo_path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if in_verts:
                if line.startswith("delete_verts"):
                    break
                parts = line.split()
                if len(parts) == 1 and parts[0].isdigit():
                    info["verts"].append((int(parts[0]),))
                elif len(parts) >= 9:
                    info["verts"].append((
                        int(parts[0]), int(parts[1]), int(parts[2]),
                        float(parts[3]), float(parts[4]), float(parts[5]),
                        float(parts[6]), float(parts[7]), float(parts[8]),
                    ))
                continue
            if line.startswith("obj_file "):
                info["obj_file"] = line.split(None, 1)[1].strip()
            elif line.startswith("material "):
                info["material"] = line.split(None, 1)[1].strip()
            elif line.startswith("x_scale "):
                p = line.split()
                info["x_scale"] = (int(p[1]), int(p[2]), float(p[3]))
            elif line.startswith("y_scale "):
                p = line.split()
                info["y_scale"] = (int(p[1]), int(p[2]), float(p[3]))
            elif line.startswith("z_scale "):
                p = line.split()
                info["z_scale"] = (int(p[1]), int(p[2]), float(p[3]))
            elif line.startswith("verts "):
                in_verts = True
    return info


def parse_mhmat_textures(mhmat_path: Path) -> tuple[Path | None, Path | None]:
    if not mhmat_path.is_file():
        return None, None
    diff, norm = None, None
    base_dir = mhmat_path.parent
    with open(mhmat_path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("diffuseTexture "):
                cand = base_dir / line.split(None, 1)[1].strip()
                if cand.exists():
                    diff = cand
            elif line.startswith("normalmapTexture "):
                cand = base_dir / line.split(None, 1)[1].strip()
                if cand.exists():
                    norm = cand
    return diff, norm


def fit_mhclo_vertices(mhclo: dict, mh_verts: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    def axis_scale(spec, axis_idx: int) -> float:
        if not spec:
            return 1.0
        a, b, ref = spec
        if abs(ref) < 1e-6:
            return 1.0
        return abs(mh_verts[a][axis_idx] - mh_verts[b][axis_idx]) / ref

    sx = axis_scale(mhclo["x_scale"], 0)
    sy = axis_scale(mhclo["y_scale"], 1)
    sz = axis_scale(mhclo["z_scale"], 2)

    fitted: list[tuple[float, float, float]] = []
    for rec in mhclo["verts"]:
        if len(rec) == 1:
            fitted.append(mh_verts[rec[0]])
        else:
            v0, v1, v2, w0, w1, w2, dx, dy, dz = rec
            p0, p1, p2 = mh_verts[v0], mh_verts[v1], mh_verts[v2]
            x = w0 * p0[0] + w1 * p1[0] + w2 * p2[0] + dx * sx
            y = w0 * p0[1] + w1 * p1[1] + w2 * p2[1] + dy * sy
            z = w0 * p0[2] + w1 * p1[2] + w2 * p2[2] + dz * sz
            fitted.append((x, y, z))
    return fitted


def compute_head_frame(mh_verts: list[tuple[float, float, float]], groups) -> dict:
    eye_l_idx: set[int] = set()
    eye_r_idx: set[int] = set()
    body_idx: set[int] = set()
    for gname, gfaces in groups:
        if gname == "joint-l-eye":
            for f in gfaces:
                for vi, _ in f:
                    eye_l_idx.add(vi)
        elif gname == "joint-r-eye":
            for f in gfaces:
                for vi, _ in f:
                    eye_r_idx.add(vi)
        elif gname == "body":
            for f in gfaces:
                for vi, _ in f:
                    body_idx.add(vi)

    def avg_idx(idxs: set[int]) -> tuple[float, float, float]:
        n = max(1, len(idxs))
        return (
            sum(mh_verts[i][0] for i in idxs) / n,
            sum(mh_verts[i][1] for i in idxs) / n,
            sum(mh_verts[i][2] for i in idxs) / n,
        )

    eye_l = avg_idx(eye_l_idx)
    eye_r = avg_idx(eye_r_idx)
    eye_mid = (0.5 * (eye_l[0] + eye_r[0]), 0.5 * (eye_l[1] + eye_r[1]), 0.5 * (eye_l[2] + eye_r[2]))

    head_pts = [mh_verts[i] for i in body_idx if mh_verts[i][1] > eye_mid[1] - 0.5 and abs(mh_verts[i][0]) < 1.2]
    crown_y = max(p[1] for p in head_pts)
    width_dm = max(p[0] for p in head_pts) - min(p[0] for p in head_pts)
    depth_dm = max(p[2] for p in head_pts) - min(p[2] for p in head_pts)
    skull_mid_z = 0.5 * (min(p[2] for p in head_pts) + max(p[2] for p in head_pts))
    eye_to_crown_dm = max(0.75, crown_y - eye_mid[1])

    # Uniform scale so eye-to-crown matches canonical Obi-Wan / Anakin head proportions
    scale_m = min(0.118, max(0.098, TARGET_EYE_TO_CROWN_M / eye_to_crown_dm))

    # Neck center in X only (Y centers on skull_mid_z so every head spans [-0.10, +0.10])
    neck_pts = [mh_verts[i] for i in body_idx if abs(mh_verts[i][1] - (eye_mid[1] - 1.12)) < 0.20 and mh_verts[i][2] < eye_mid[2] - 0.35]
    if neck_pts:
        neck_cx = sum(p[0] for p in neck_pts) / len(neck_pts)
    else:
        neck_cx = 0.0

    # Upper skull cap bounding stats in Blender head-pivot space for exact hair alignment
    cap_pts_mh = [mh_verts[i] for i in body_idx if mh_verts[i][1] > eye_mid[1] + 0.10 and abs(mh_verts[i][0]) < 1.2]
    cap_xs = [(p[0] - neck_cx) * scale_m for p in cap_pts_mh]
    cap_ys = [-(p[2] - skull_mid_z) * scale_m for p in cap_pts_mh]
    cap_zs = [(p[1] - eye_mid[1]) * scale_m + TARGET_EYE_Z_BLENDER for p in cap_pts_mh]
    skull_cap_center = (
        0.5 * (min(cap_xs) + max(cap_xs)),
        0.5 * (min(cap_ys) + max(cap_ys)),
        0.5 * (min(cap_zs) + max(cap_zs)),
    )
    skull_cap_size = (
        max(0.08, max(cap_xs) - min(cap_xs)),
        max(0.08, max(cap_ys) - min(cap_ys)),
        max(0.06, max(cap_zs) - min(cap_zs)),
    )

    return {
        "eye_mid": eye_mid,
        "neck_cx": neck_cx,
        "skull_mid_z": skull_mid_z,
        "crown_y": crown_y,
        "width_m": width_dm * scale_m,
        "depth_m": depth_dm * scale_m,
        "scale_m": scale_m,
        "skull_cap_center": skull_cap_center,
        "skull_cap_size": skull_cap_size,
    }


def mh_to_blender(p: tuple[float, float, float], frame: dict) -> Vector:
    """Convert MakeHuman (dm, +Y up, +Z fwd) -> Blender head-pivot space (m, +Z up, -Y fwd)."""
    ey = frame["eye_mid"][1]
    sc = frame["scale_m"]
    nx = frame["neck_cx"]
    mz = frame["skull_mid_z"]
    bx = (p[0] - nx) * sc
    by = -(p[2] - mz) * sc
    bz = (p[1] - ey) * sc + TARGET_EYE_Z_BLENDER
    return Vector((bx, by, bz))


# =============================================================================
# Texture Processing (Resize, Subtle Micro-Bump Normal, Neutral Grayscale Hair)
# =============================================================================


def _find_skin_file(rel_path: str) -> Path:
    exact = EXTRACTED_DIR / rel_path
    if exact.exists():
        return exact
    folder = exact.parent
    if folder.exists():
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith(".png") and "diffuse" in fn.lower():
                return folder / fn
        for fn in sorted(os.listdir(folder)):
            if fn.lower().endswith(".png"):
                return folder / fn
    raise FileNotFoundError(f"Skin texture not found for {rel_path}")


def _save_resized(src: Path, dst: Path, size: int, fmt: str = "PNG") -> Path:
    im = Image.open(src)
    if im.size[0] > size or im.size[1] > size:
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
    if fmt == "JPEG":
        im = im.convert("RGB")
        im.save(dst, "JPEG", quality=88, optimize=True)
    else:
        im.save(dst, "PNG", optimize=True)
    return dst


def _derive_skin_normal(src_diff: Path, dst_norm: Path, size: int = 512, strength: float = 0.35) -> Path:
    im = Image.open(src_diff).convert("L")
    im = im.resize((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    dx = np.roll(arr, -1, axis=1) - np.roll(arr, 1, axis=1)
    dy = np.roll(arr, -1, axis=0) - np.roll(arr, 1, axis=0)
    nx = -dx * strength
    ny = dy * strength
    nz = np.ones_like(arr)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([(nx * inv_l * 0.5 + 0.5), (ny * inv_l * 0.5 + 0.5), (nz * inv_l * 0.5 + 0.5)], axis=-1)
    Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(dst_norm, "PNG", optimize=True)
    return dst_norm


def _prepare_brow_texture(
    src: Path, dst: Path, tint_rgb: tuple[float, float, float], is_elder: bool = False, size: int = 512
) -> Path:
    """Bake eyebrow tint directly in PIL (lifting elder brows to bright silver-grey) for clean GLB export."""
    im = Image.open(src).convert("RGBA")
    if im.size[0] > size or im.size[1] > size:
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    alpha = arr[:, :, 3]
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    if is_elder:
        mask = alpha > 0.20
        if np.any(mask):
            cur_mean = float(lum[mask].mean())
            lifted = np.clip(lum * (0.72 / max(0.08, cur_mean)) + 0.18, 0.0, 1.0)
        else:
            lifted = np.full_like(lum, 0.72)
        base_rgb = np.stack([lifted, lifted, lifted], axis=-1)
    else:
        mask = alpha > 0.20
        if np.any(mask):
            cur_mean = float(lum[mask].mean())
            if cur_mean < 0.35:
                lift = np.power(np.clip(lum, 0.0, 1.0), 0.55)
                m2 = float(lift[mask].mean())
                base_l = np.clip(lift * (0.78 / max(0.08, m2)), 0.0, 1.0)
                base_rgb = np.stack([base_l, base_l, base_l], axis=-1)
            else:
                base_rgb = arr[:, :, :3]
        else:
            base_rgb = arr[:, :, :3]
    out = np.zeros_like(arr)
    out[:, :, 0] = np.clip(base_rgb[:, :, 0] * tint_rgb[0] * 1.15, 0.0, 1.0)
    out[:, :, 1] = np.clip(base_rgb[:, :, 1] * tint_rgb[1] * 1.15, 0.0, 1.0)
    out[:, :, 2] = np.clip(base_rgb[:, :, 2] * tint_rgb[2] * 1.15, 0.0, 1.0)
    out[:, :, 3] = alpha
    Image.fromarray((out * 255.0).astype(np.uint8), "RGBA").save(dst, "PNG", optimize=True)
    return dst


def _prepare_tintable_hair_texture(src: Path, dst: Path, size: int = 1024, opaque: bool = False, lum_target: float = 0.78) -> Path:
    """Convert hair diffuse to neutral bright grayscale while preserving crisp alpha."""
    im = Image.open(src).convert("RGBA")
    if im.size[0] > size or im.size[1] > size:
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    alpha = arr[:, :, 3]
    if opaque:
        alpha = np.ones_like(alpha)
        mask = np.ones_like(alpha, dtype=bool)
    else:
        mask = alpha > 0.25
    if np.any(mask):
        cur_mean = float(lum[mask].mean())
        if cur_mean < 0.02:
            lum_out = np.clip(lum * 3.0 + (lum_target - 0.18), 0.0, 1.0)
        else:
            gamma = max(0.32, min(1.0, math.log(max(0.15, lum_target - 0.02)) / math.log(max(0.03, min(0.95, cur_mean)))))
            lum_norm = np.power(np.clip(lum, 0.0, 1.0), gamma)
            m2 = float(lum_norm[mask].mean())
            lum_out = np.clip(lum_norm * (lum_target / max(0.05, m2)), 0.0, 1.0)
    else:
        lum_out = np.full_like(lum, lum_target)
    out = np.zeros_like(arr)
    out[:, :, 0] = lum_out
    out[:, :, 1] = lum_out
    out[:, :, 2] = lum_out
    out[:, :, 3] = alpha
    Image.fromarray((np.clip(out, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(dst, "PNG", optimize=True)
    return dst


def _prepare_eye_texture(src: Path, dst: Path, size: int = 512) -> Path:
    """Slightly desaturate & balance warm eye iris textures so brown eyes never look red under studio key lights."""
    im = Image.open(src).convert("RGB")
    if im.size[0] > size or im.size[1] > size:
        im.thumbnail((size, size), Image.Resampling.LANCZOS)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    if "brown" in src.name.lower():
        # Gently pull excess red toward natural chestnut-hazel brown while keeping sclera pure neutral white
        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        sat = np.max(arr, axis=-1) - np.min(arr, axis=-1)
        iris_mask = np.clip((sat - 0.08) * 6.0, 0.0, 1.0)
        arr[:, :, 0] = arr[:, :, 0] * (1.0 - 0.30 * iris_mask) + (lum * 0.86) * (0.30 * iris_mask)
        arr[:, :, 1] = arr[:, :, 1] * (1.0 - 0.15 * iris_mask) + (lum * 0.72) * (0.15 * iris_mask)
        arr[:, :, 2] = arr[:, :, 2] * (1.0 - 0.08 * iris_mask) + (lum * 0.52) * (0.08 * iris_mask)
    Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(dst, "PNG", optimize=True)
    return dst


# =============================================================================
# Blender Mesh & Material Builders
# =============================================================================


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_image_material(
    name: str,
    diff_path: Path,
    norm_path: Path | None = None,
    roughness: float = 0.55,
    metallic: float = 0.0,
    alpha_mode: str = "OPAQUE",
    double_sided: bool = False,
    alpha_thresh: float = 0.38,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.42

    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(str(diff_path), check_existing=False)
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if alpha_mode == "MASK":
        thresh = nt.nodes.new("ShaderNodeMath")
        thresh.operation = "GREATER_THAN"
        thresh.inputs[1].default_value = alpha_thresh
        nt.links.new(tex.outputs["Alpha"], thresh.inputs[0])
        nt.links.new(thresh.outputs["Value"], bsdf.inputs["Alpha"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "DITHERED"
    elif alpha_mode == "BLEND":
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"

    if norm_path is not None and norm_path.exists():
        ntex = nt.nodes.new("ShaderNodeTexImage")
        nimg = bpy.data.images.load(str(norm_path), check_existing=False)
        nimg.colorspace_settings.name = "Non-Color"
        ntex.image = nimg
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.65
        nt.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    mat.use_backface_culling = not double_sided
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def create_mesh_object_from_faces(
    name: str,
    verts_b: list[Vector],
    uvs: list[tuple[float, float]],
    faces: list[list[tuple[int, int]]],
    material: bpy.types.Material,
    extend_neck_to_z: float | None = None,
    cap_dark_mat: bpy.types.Material | None = None,
) -> bpy.types.Object:
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.verify()

    vmap: dict[int, bmesh.types.BMVert] = {}
    for face in faces:
        bverts = []
        valid = True
        for vi, _ in face:
            if vi < 0 or vi >= len(verts_b):
                valid = False
                break
            bv = vmap.get(vi)
            if bv is None:
                bv = bm.verts.new(verts_b[vi])
                vmap[vi] = bv
            bverts.append(bv)
        if not valid or len(set(bverts)) < 3:
            continue
        try:
            bf = bm.faces.new(bverts)
            bf.material_index = 0
            for lp, (_, ti) in zip(bf.loops, face):
                if 0 <= ti < len(uvs):
                    lp[uv_layer].uv = uvs[ti]
        except ValueError:
            pass

    if extend_neck_to_z is not None:
        # Find open bottom neck boundary edges and extrude downward to seat cleanly inside Jedi collar
        bnd_edges = [
            e for e in bm.edges
            if e.is_boundary and e.verts[0].co.z < 0.02 and e.verts[1].co.z < 0.02
        ]
        if bnd_edges:
            ext_ret = bmesh.ops.extrude_edge_only(bm, edges=bnd_edges)
            new_verts = [g for g in ext_ret["geom"] if isinstance(g, bmesh.types.BMVert)]
            new_faces = [g for g in ext_ret["geom"] if isinstance(g, bmesh.types.BMFace)]
            if new_verts:
                cx = sum(v.co.x for v in new_verts) / len(new_verts)
                cy = sum(v.co.y for v in new_verts) / len(new_verts)
                for v in new_verts:
                    v.co.x = cx + (v.co.x - cx) * 0.94
                    v.co.y = cy + (v.co.y - cy) * 0.94
                    v.co.z = extend_neck_to_z
                for f in new_faces:
                    f.material_index = 0
                    for lp in f.loops:
                        lp[uv_layer].uv = (0.5, 0.5)
                try:
                    # Seal bottom hole with dark inner cap
                    cap_ret = bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary and all(v in new_verts for v in e.verts)])
                    for f in cap_ret.get("faces", []):
                        f.material_index = 1 if cap_dark_mat is not None else 0
                except Exception:
                    pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(material)
    if cap_dark_mat is not None:
        obj.data.materials.append(cap_dark_mat)
    return obj


def export_glb(filepath: Path, max_mb: float) -> tuple[float, int]:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    tris = 0
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            eo = obj.evaluated_get(depsgraph)
            m = eo.to_mesh()
            m.calc_loop_triangles()
            tris += len(m.loop_triangles)
            eo.to_mesh_clear()
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_image_quality=85,
        export_apply=True,
        export_yup=True,
        export_cameras=False,
        export_lights=False,
    )
    mb = filepath.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {filepath.name}: {mb:.2f} MB (cap {max_mb:.1f} MB) | {tris:,} tris")
    if mb > max_mb:
        raise RuntimeError(f"{filepath.name} exceeded cap: {mb:.2f} > {max_mb:.1f} MB")
    return mb, tris


# =============================================================================
# Build 6 CC0 Heads & 7 Modular CC0 Hairstyles
# =============================================================================


def build_head_glb(spec: dict, base_verts, base_uvs, base_groups, scratch: Path) -> dict:
    clear_scene()
    tgt_path = TARGETS_DIR / spec["target"]
    mh_verts = load_morphed_base(base_verts, tgt_path, blend_base=spec["blend_base"])
    frame = compute_head_frame(mh_verts, base_groups)

    # Extract clean head+neck body faces (strictly above neck slice & clear of shoulders)
    body_faces = []
    for gname, gfaces in base_groups:
        if gname == "body":
            body_faces.extend(gfaces)

    min_y_cut = frame["eye_mid"][1] + NECK_SLICE_MH_OFFSET
    head_faces = []
    for f in body_faces:
        if all(mh_verts[vi][1] >= min_y_cut and abs(mh_verts[vi][0]) < 1.15 for vi, _ in f):
            head_faces.append(f)

    verts_b = [mh_to_blender(v, frame) for v in mh_verts]

    skin_src = _find_skin_file(spec["skin"])
    skin_diff = _save_resized(skin_src, scratch / f"{spec['id']}_skin.jpg", 1024, "JPEG")
    skin_norm = _derive_skin_normal(skin_src, scratch / f"{spec['id']}_skin_n.png", 512, 0.35)
    mat_skin = make_image_material(f"MH_Skin_{spec['id']}", skin_diff, skin_norm, roughness=spec["roughness"], metallic=0.0)

    mat_cap = bpy.data.materials.new(f"MH_NeckCap_{spec['id']}")
    mat_cap.use_nodes = True
    bsdf_c = mat_cap.node_tree.nodes.get("Principled BSDF")
    if bsdf_c:
        bsdf_c.inputs["Base Color"].default_value = (0.04, 0.03, 0.025, 1.0)
        bsdf_c.inputs["Roughness"].default_value = 0.92

    create_mesh_object_from_faces(
        f"Head_{spec['id']}", verts_b, base_uvs, head_faces, mat_skin,
        extend_neck_to_z=NECK_CAP_Z_BLENDER, cap_dark_mat=mat_cap,
    )

    # Fit CC0 low-poly glossy eyes via .mhclo
    eye_clo = parse_mhclo(EXTRACTED_DIR / "eyes" / "low-poly" / "low-poly.mhclo")
    eye_v_raw, eye_uvs, eye_groups = parse_obj(EXTRACTED_DIR / "eyes" / "low-poly" / "low-poly.obj")
    eye_fitted = [mh_to_blender(v, frame) for v in fit_mhclo_vertices(eye_clo, mh_verts)]
    eye_faces = [f for _, gf in eye_groups for f in gf]
    eye_tex = _prepare_eye_texture(EXTRACTED_DIR / spec["eye_tex"], scratch / f"{spec['id']}_eye.png", 512)
    mat_eye = make_image_material(f"MH_Eye_{spec['id']}", eye_tex, roughness=0.08, metallic=0.0)
    create_mesh_object_from_faces(f"Eyes_{spec['id']}", eye_fitted, eye_uvs, eye_faces, mat_eye)

    # Fit CC0 eyebrows via .mhclo (MASK alpha)
    brow_dir = EXTRACTED_DIR / spec["eyebrow"]
    brow_clo_path = next(brow_dir.glob("*.mhclo"))
    brow_clo = parse_mhclo(brow_clo_path)
    brow_obj_path = brow_dir / brow_clo["obj_file"]
    _, brow_uvs, brow_groups = parse_obj(brow_obj_path)
    brow_fitted = [mh_to_blender(v, frame) for v in fit_mhclo_vertices(brow_clo, mh_verts)]
    brow_faces = [f for _, gf in brow_groups for f in gf]
    brow_diff, _ = parse_mhmat_textures(brow_dir / (brow_clo["material"] or ""))
    if brow_diff is None:
        brow_diff = next(p for p in brow_dir.glob("*.png"))
    brow_tex = _prepare_brow_texture(
        brow_diff,
        scratch / f"{spec['id']}_brow.png",
        tint_rgb=tuple(spec.get("brow_tint", (0.28, 0.19, 0.12))),
        is_elder=(spec["id"] == "mh_male_elder"),
        size=512,
    )
    mat_brow = make_image_material(f"MH_Brow_{spec['id']}", brow_tex, roughness=0.72, alpha_mode="MASK", double_sided=True)
    create_mesh_object_from_faces(f"Eyebrows_{spec['id']}", brow_fitted, brow_uvs, brow_faces, mat_brow)

    # Fit CC0 eyelashes via .mhclo (MASK alpha)
    lash_dir = EXTRACTED_DIR / spec["eyelash"]
    lash_clo_path = next(lash_dir.glob("*.mhclo"))
    lash_clo = parse_mhclo(lash_clo_path)
    _, lash_uvs, lash_groups = parse_obj(lash_dir / lash_clo["obj_file"])
    lash_fitted = [mh_to_blender(v, frame) for v in fit_mhclo_vertices(lash_clo, mh_verts)]
    lash_faces = [f for _, gf in lash_groups for f in gf]
    lash_diff, _ = parse_mhmat_textures(lash_dir / (lash_clo["material"] or ""))
    if lash_diff is None:
        lash_diff = next(p for p in lash_dir.glob("*.png"))
    lash_tex = _save_resized(lash_diff, scratch / f"{spec['id']}_lash.png", 512, "PNG")
    mat_lash = make_image_material(f"MH_Lash_{spec['id']}", lash_tex, roughness=0.70, alpha_mode="MASK", double_sided=True)
    create_mesh_object_from_faces(f"Eyelashes_{spec['id']}", lash_fitted, lash_uvs, lash_faces, mat_lash)

    glb_path = HEADS_DIR / f"head_{spec['id']}.glb"
    mb, tris = export_glb(glb_path, MAX_HEAD_MB)

    # Compute exact skull-cap scale & offset relative to neutral base.obj so modular hairs hug EVERY head tightly!
    base_frame = compute_head_frame(base_verts, base_groups)
    bcx, bcy, bcz = base_frame["skull_cap_center"]
    bsx, bsy, bsz = base_frame["skull_cap_size"]
    mcx, mcy, mcz = frame["skull_cap_center"]
    msx, msy, msz = frame["skull_cap_size"]
    s_bx = max(0.90, min(1.12, msx / bsx))
    s_by = max(0.90, min(1.12, msy / bsy))
    s_bz = max(0.92, min(1.10, msz / bsz))
    # Hair pivot is origin (0,0,0): after scaling base skull around origin, shift so skull centers match
    off_bx = mcx - bcx * s_bx
    off_by = mcy - bcy * s_by
    off_bz = mcz - bcz * s_bz
    # Convert Blender (X, Y, Z) -> Godot (X, Z, -Y)
    hair_scale_godot = [round(s_bx, 4), round(s_bz, 4), round(s_by, 4)]
    hair_offset_godot = [round(off_bx, 4), round(off_bz, 4), round(-off_by, 4)]
    return {
        "id": spec["id"],
        "name": spec["name"],
        "species": spec["species"],
        "gender": spec["gender"],
        "glb_path": f"res://assets/characters/jedi_heads/head_{spec['id']}.glb",
        "path": f"res://assets/characters/jedi_heads/head_{spec['id']}.glb",
        "origin": "head_pivot",
        "mount_offset_godot": [0.0, 0.0, 0.0],
        "hood_up_compatible": True,
        "hood_compatible": True,
        "supports_modular_hair": True,
        "default_hair": spec["default_hair"],
        "default_hair_color_index": spec["default_hair_color_index"],
        "hair_scale_godot": hair_scale_godot,
        "hair_offset_godot": hair_offset_godot,
        "source": "MakeHuman Community hm08 (CC0 1.0)",
        "size_mb": round(mb, 2),
        "tris": tris,
    }


def build_hair_glb(spec: dict, base_verts, base_groups, scratch: Path) -> dict:
    clear_scene()
    frame = compute_head_frame(base_verts, base_groups)
    hair_dir = EXTRACTED_DIR / spec["folder"]
    clo = parse_mhclo(hair_dir / spec["mhclo"])
    _, h_uvs, h_groups = parse_obj(hair_dir / clo["obj_file"])
    h_fitted_raw = fit_mhclo_vertices(clo, base_verts)
    h_faces = [f for _, gf in h_groups for f in gf]

    # Convert to Blender head-pivot space & add slight outward scalp clearance around skull center
    skull_center = Vector((0.0, 0.015, 0.125))
    expand = float(spec.get("expand", 1.022))
    verts_b: list[Vector] = []
    for p in h_fitted_raw:
        vb = mh_to_blender(p, frame)
        d = vb - skull_center
        # Only expand slightly above neck line so long hair shoulders stay grounded naturally
        if vb.z > 0.04:
            vb = skull_center + d * expand
        verts_b.append(vb)

    diff_src, norm_src = parse_mhmat_textures(hair_dir / (clo["material"] or ""))
    if diff_src is None:
        pngs = [p for p in sorted(hair_dir.glob("*.png")) if "norm" not in p.stem.lower() and "nrm" not in p.stem.lower()]
        diff_src = pngs[0]

    # Neutral bright grayscale for crisp Godot tinting across all 6 hair colors!
    diff_out = _prepare_tintable_hair_texture(
        diff_src, scratch / f"hair_{spec['id']}_diff.png",
        size=int(spec.get("tex_size", 1024)),
        opaque=bool(spec["opaque"]),
        lum_target=float(spec.get("lum_target", 0.78)),
    )
    norm_out = None
    if norm_src is not None and "objnorm" not in norm_src.name.lower():
        norm_out = _save_resized(norm_src, scratch / f"hair_{spec['id']}_norm.png", 512, "PNG")

    mat_hair = make_image_material(
        f"MH_Hair_{spec['id']}", diff_out, norm_out,
        roughness=0.58, metallic=0.0,
        alpha_mode="OPAQUE" if spec["opaque"] else "MASK",
        double_sided=True,
        alpha_thresh=float(spec.get("alpha_thresh", 0.38)),
    )
    create_mesh_object_from_faces(f"Hair_{spec['id']}", verts_b, h_uvs, h_faces, mat_hair)

    glb_path = HAIR_DIR / f"hair_{spec['id']}.glb"
    mb, tris = export_glb(glb_path, MAX_HAIR_MB)
    return {
        "id": spec["id"],
        "name": spec["name"],
        "glb_path": f"res://assets/characters/jedi_hair/hair_{spec['id']}.glb",
        "path": f"res://assets/characters/jedi_hair/hair_{spec['id']}.glb",
        "opaque": bool(spec["opaque"]),
        "source": "MakeHuman Community CC0 1.0",
        "size_mb": round(mb, 2),
        "tris": tris,
    }


# =============================================================================
# Mandatory Visual Audit Contact Sheets (AGENTS.md)
# =============================================================================


def _setup_studio_render(res_x: int = 512, res_y: int = 512) -> None:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.image_settings.file_format = "PNG"
    scene.eevee.taa_render_samples = 24
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = -0.35
    world = bpy.data.worlds.new("Studio")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.045, 0.052, 0.068, 1.0)
        bg.inputs["Strength"].default_value = 0.65

    def add_l(name, loc, col, energy, size=0.8):
        ld = bpy.data.lights.new(name, "AREA")
        ld.color = col
        ld.energy = energy
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lo.location = Vector(loc)
        lo.rotation_euler = (Vector((0.0, 0.0, 0.09)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(lo)

    add_l("Key", (-0.55, -0.85, 0.55), (1.0, 0.92, 0.82), 34.0, 0.7)
    add_l("Fill", (0.75, -0.65, 0.25), (0.68, 0.82, 1.0), 18.0, 0.9)
    add_l("Rim", (0.25, 0.95, 0.55), (1.0, 0.76, 0.48), 30.0, 0.8)

    cd = bpy.data.cameras.new("Cam")
    cd.lens = 68.0
    co = bpy.data.objects.new("Cam", cd)
    co.location = Vector((-0.24, -0.62, 0.14))
    co.rotation_euler = (Vector((0.0, 0.0, 0.085)) - co.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(co)
    scene.camera = co


def _stitch_sheet(tiles: list[tuple[str, Path]], cols: int, out_path: Path, title: str) -> None:
    tw, th = 420, 420
    rows = math.ceil(len(tiles) / cols)
    pad = 14
    hdr = 52
    canvas = Image.new("RGB", (cols * tw + (cols + 1) * pad, hdr + rows * th + (rows + 1) * pad), (12, 15, 22))
    draw = ImageDraw.Draw(canvas)
    try:
        font_t = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 26)
        font_l = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 17)
    except Exception:
        font_t = ImageFont.load_default()
        font_l = font_t
    draw.text((pad, 12), title, fill=(228, 200, 152), font=font_t)
    for i, (label, path) in enumerate(tiles):
        r, c = divmod(i, cols)
        x = pad + c * (tw + pad)
        y = hdr + pad + r * (th + pad)
        im = Image.open(path).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        canvas.paste(im, (x, y))
        draw.rectangle([x, y + th - 32, x + tw, y + th], fill=(10, 12, 18))
        draw.text((x + 10, y + th - 26), label, fill=(242, 232, 210), font=font_l)
    canvas.save(out_path, "PNG")
    print(f"[SHEET] Saved {out_path}")


def render_audit_sheets(all_heads: list[dict], hair_entries: list[dict], scratch: Path) -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    swatch_palette = [
        (0.11, 0.10, 0.10),  # 0 Obsidian Black
        (0.28, 0.19, 0.12),  # 1 Dark Brown
        (0.50, 0.25, 0.13),  # 2 Chestnut Auburn
        (0.80, 0.66, 0.38),  # 3 Warm Blonde
        (0.56, 0.42, 0.26),  # 4 Sandy Brown
        (0.76, 0.77, 0.80),  # 5 Elder Silver
    ]
    # 1. All 10 heads contact sheet (5x2)
    head_tiles: list[tuple[str, Path]] = []
    for h in all_heads:
        clear_scene()
        _setup_studio_render(460, 460)
        rel = h["glb_path"].replace("res://", "")
        bpy.ops.import_scene.gltf(filepath=str(PROJECT_ROOT / rel))
        if h.get("supports_modular_hair") and h.get("default_hair"):
            hp = HAIR_DIR / f"hair_{h['default_hair']}.glb"
            if hp.exists():
                before = set(bpy.data.objects)
                bpy.ops.import_scene.gltf(filepath=str(hp))
                hscale = h.get("hair_scale_godot", [1.0, 1.0, 1.0])
                hoff = h.get("hair_offset_godot", [0.0, 0.0, 0.0])
                hc = swatch_palette[int(h.get("default_hair_color_index", 1)) % len(swatch_palette)]
                for o in bpy.data.objects:
                    if o not in before:
                        if o.parent is None:
                            o.scale = Vector((hscale[0], hscale[2], hscale[1]))
                            o.location = Vector((hoff[0], -hoff[2], hoff[1]))
                        if o.type == "MESH" and o.data:
                            for mat in o.data.materials:
                                if mat and mat.use_nodes:
                                    nt = mat.node_tree
                                    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
                                    if bsdf and bsdf.inputs["Base Color"].is_linked:
                                        src = bsdf.inputs["Base Color"].links[0].from_socket
                                        mix = nt.nodes.new("ShaderNodeMix")
                                        mix.data_type = "RGBA"
                                        mix.blend_type = "MULTIPLY"
                                        mix.inputs["Factor"].default_value = 1.0
                                        mix.inputs[7].default_value = (*hc, 1.0)
                                        nt.links.new(src, mix.inputs[6])
                                        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        out = scratch / f"tile_head_{h['id']}.png"
        bpy.context.scene.render.filepath = str(out)
        bpy.ops.render.render(write_still=True)
        head_tiles.append((f"{h['name']}", out))
    _stitch_sheet(head_tiles, 5, RENDERS_DIR / "char_jedi_heads_sheet.png", "Order 66 v1.9.0 — All 10 Jedi Heads (4 Canon + 6 CC0 MakeHuman)")

    # 2. All 7 modular CC0 hairstyles sheet (4x2)
    hair_tiles: list[tuple[str, Path]] = []
    demo_colors = {
        "short_knight": (0.28, 0.18, 0.10),
        "messy_padawan": (0.48, 0.30, 0.14),
        "bob_consular": (0.10, 0.08, 0.07),
        "braid_guardian": (0.58, 0.25, 0.12),
        "ponytail_sentinel": (0.78, 0.62, 0.34),
        "long_master": (0.72, 0.72, 0.74),
        "afro_knight": (0.08, 0.06, 0.05),
    }
    for i, hr in enumerate(hair_entries):
        clear_scene()
        _setup_studio_render(460, 460)
        base_head_id = "mh_female_african" if hr["id"] == "afro_knight" else ("mh_female_caucasian" if i % 2 == 0 else "mh_male_young")
        head_meta = next(h for h in all_heads if h["id"] == base_head_id)
        bpy.ops.import_scene.gltf(filepath=str(PROJECT_ROOT / head_meta["glb_path"].replace("res://", "")))
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(PROJECT_ROOT / hr["glb_path"].replace("res://", "")))
        hscale = head_meta.get("hair_scale_godot", [1.0, 1.0, 1.0])
        hoff = head_meta.get("hair_offset_godot", [0.0, 0.0, 0.0])
        col = demo_colors.get(hr["id"], (0.35, 0.24, 0.14))
        for o in bpy.data.objects:
            if o not in before:
                if o.parent is None:
                    o.scale = Vector((hscale[0], hscale[2], hscale[1]))
                    o.location = Vector((hoff[0], -hoff[2], hoff[1]))
                if o.type == "MESH" and o.data:
                    for mat in o.data.materials:
                        if mat and mat.use_nodes:
                            nt = mat.node_tree
                            bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
                            if bsdf and bsdf.inputs["Base Color"].is_linked:
                                src = bsdf.inputs["Base Color"].links[0].from_socket
                                mix = nt.nodes.new("ShaderNodeMix")
                                mix.data_type = "RGBA"
                                mix.blend_type = "MULTIPLY"
                                mix.inputs["Factor"].default_value = 1.0
                                mix.inputs[7].default_value = (*col, 1.0)
                                nt.links.new(src, mix.inputs[6])
                                nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        out = scratch / f"tile_hair_{hr['id']}.png"
        bpy.context.scene.render.filepath = str(out)
        bpy.ops.render.render(write_still=True)
        hair_tiles.append((hr["name"], out))
    _stitch_sheet(hair_tiles, 4, RENDERS_DIR / "char_jedi_hair_sheet.png", "Order 66 v1.9.0 — 7 Modular CC0 Hairstyles (MakeHuman Community)")


def main() -> None:
    if not BASE_OBJ.exists() or not EXTRACTED_DIR.exists():
        raise FileNotFoundError(f"MakeHuman cache missing at {CACHE_DIR}")
    HEADS_DIR.mkdir(parents=True, exist_ok=True)
    HAIR_DIR.mkdir(parents=True, exist_ok=True)

    base_verts, base_uvs, base_groups = parse_obj(BASE_OBJ)
    print(f"[MH] Loaded base.obj: {len(base_verts)} verts, {len(base_uvs)} uvs, {len(base_groups)} groups")

    with tempfile.TemporaryDirectory(prefix="o66_mh_") as tmp:
        scratch = Path(tmp)
        new_heads = [build_head_glb(s, base_verts, base_uvs, base_groups, scratch) for s in HEAD_SPECS]
        hair_entries = [build_hair_glb(s, base_verts, base_groups, scratch) for s in HAIR_SPECS]

        # Update heads_manifest.json preserving existing 4 canonical heads
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        manifest["version"] = "1.9.0"
        existing = [h for h in manifest.get("heads", []) if not str(h.get("id", "")).startswith("mh_")]
        for h in existing:
            h.setdefault("supports_modular_hair", False)
        all_heads = existing + new_heads
        manifest["heads"] = all_heads
        manifest["hair_catalog"] = hair_entries
        manifest["sources"] = {
            "makehuman_cc0": "MakeHuman Community hm08 base mesh, System Assets & Hair01 — CC0 1.0 Universal",
        }
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"[MANIFEST] Updated {MANIFEST_PATH} ({len(all_heads)} heads, {len(hair_entries)} modular hairs)")

        render_audit_sheets(all_heads, hair_entries, scratch)


if __name__ == "__main__":
    main()
