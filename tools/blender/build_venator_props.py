"""Order 66: Fall of the Temple — Venator Hero Props AAA Pipeline (Blender 5.3).

Builds and exports 4 film-reference Star Wars Republic Venator-class Star Destroyer
hero props with multi-layered chamfered/beveled hard-surface geometry, >=24-segment
curved/cylindrical forms, clean outward normals, EdgeSplit crisp hard edges, and real
procedural PBR texture maps (Albedo, Normal, Roughness, Metallic, Emissive) generated
with NumPy + Pillow and packed cleanly into each GLB:

  1. assets/environment/props/venator_hyperdrive_core.glb  (H=18.50m, Base R=4.50m, Mid-Deck R=6.20m, <= 5.0 MB)
  2. assets/environment/props/venator_medical_pod.glb      (H=3.20m,  1.50m x 1.50m, <= 3.0 MB)
  3. assets/environment/props/venator_holo_bridge_table.glb (H=1.08m, 2.80m x 2.20m, <= 3.0 MB)
  4. assets/environment/props/venator_control_console.glb  (H=1.45m,  3.20m x 1.35m, <= 2.5 MB)

Also renders a 2x2 studio EEVEE close-up verification sheet:
  _renders/venator_props_sheet.png (1600x1200)

All GLBs are grounded at Z_min = 0.0000, centered at X=0, Y=0, facing -Y in Blender.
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
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Paths & Budgets
# ---------------------------------------------------------------------------
REPO_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
PROPS_DIR = REPO_ROOT / "assets" / "environment" / "props"
RENDERS_DIR = REPO_ROOT / "_renders"
SHEET_PATH = RENDERS_DIR / "venator_props_sheet.png"

PROPS_DIR.mkdir(parents=True, exist_ok=True)
RENDERS_DIR.mkdir(parents=True, exist_ok=True)

TEX_TMP = Path(tempfile.mkdtemp(prefix="order66_venator_props_tex_"))


# ---------------------------------------------------------------------------
# Procedural PBR Texture Generation (NumPy + Pillow)
# ---------------------------------------------------------------------------
def _hash2(ix: np.ndarray, iy: np.ndarray, seed: int = 0) -> np.ndarray:
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = (
        ix.astype(np.uint32) * np.uint32(374761393)
        + iy.astype(np.uint32) * np.uint32(668265263)
        + s
    )
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def _vnoise_tile(x: np.ndarray, y: np.ndarray, px: int, py: int, seed: int = 0) -> np.ndarray:
    """Tileable 2D value noise with integer periods px, py."""
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    ix0 = ix % px
    iy0 = iy % py
    ix1 = (ix + 1) % px
    iy1 = (iy + 1) % py
    a = _hash2(ix0, iy0, seed)
    b = _hash2(ix1, iy0, seed)
    c = _hash2(ix0, iy1, seed)
    d = _hash2(ix1, iy1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm_tile(res: int, base_freq: int = 8, octaves: int = 5, seed: int = 11) -> np.ndarray:
    """Seamless tileable 2D fractal Brownian motion."""
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    freq = int(base_freq)
    for o in range(octaves):
        acc += amp * _vnoise_tile(xx * freq, yy * freq, freq, freq, seed + o * 37)
        norm += amp
        amp *= 0.5
        freq *= 2
    return acc / max(norm, 1e-6)


def brushed_noise_tile(res: int, fx: int = 96, fy: int = 8, seed: int = 41) -> np.ndarray:
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    n1 = _vnoise_tile(xx * fx, yy * fy, fx, fy, seed)
    n2 = _vnoise_tile(xx * (fx * 2), yy * (fy * 2), fx * 2, fy * 2, seed + 19)
    return n1 * 0.65 + n2 * 0.35


def height_to_normal(h: np.ndarray, strength: float = 2.4) -> np.ndarray:
    gx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5
    gy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack(
        [nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5],
        axis=2,
    )
    return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def save_rgb(arr: np.ndarray, path: Path, quality: int = 90) -> str:
    img = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    if path.suffix.lower() == ".png":
        img.save(path, optimize=True)
    else:
        img.save(path, quality=quality, subsampling=0)
    return str(path)


def save_gray(arr: np.ndarray, path: Path, quality: int = 88) -> str:
    img = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "L")
    if path.suffix.lower() == ".png":
        img.save(path, optimize=True)
    else:
        img.save(path, quality=quality)
    return str(path)


def save_orm(r_arr: np.ndarray, m_arr: np.ndarray, path: Path, quality: int = 88) -> str:
    """Packs Occlusion (1.0), Roughness (G), Metallic (B) into a single glTF-native ORM texture."""
    ao = np.ones_like(r_arr, dtype=np.float32)
    orm = np.stack([ao, np.clip(r_arr, 0.0, 1.0), np.clip(m_arr, 0.0, 1.0)], axis=2)
    return save_rgb(orm, path, quality=quality)


def save_normal(h: np.ndarray, path: Path, strength: float = 2.4) -> str:
    img = Image.fromarray(height_to_normal(h, strength), "RGB")
    img.save(path, optimize=True)
    return str(path)


def _panel_grid_height(res: int, cols: int = 4, rows: int = 4) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Creates recessed beveled armor panel seams, edge wear mask, rivet bumps, and per-panel tint variation."""
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    gx = (xx * cols) % 1.0
    gy = (yy * rows) % 1.0
    ix = np.floor(xx * cols).astype(np.int32)
    iy = np.floor(yy * rows).astype(np.int32)

    # Stagger alternate rows subtly for authentic starship hull plating
    gx_stagger = ((xx * cols + (iy % 2) * 0.5) % 1.0)
    ix_stagger = np.floor(xx * cols + (iy % 2) * 0.5).astype(np.int32) % cols

    dx = np.minimum(gx_stagger, 1.0 - gx_stagger)
    dy = np.minimum(gy, 1.0 - gy)
    d_edge = np.minimum(dx, dy)

    # Sharp recessed seam groove + beveled chamfer rim
    seam = np.clip((0.022 - d_edge) / 0.022, 0.0, 1.0)
    edge_wear = np.clip((0.055 - np.abs(d_edge - 0.028)) / 0.040, 0.0, 1.0)

    # Corner bolt/rivet indentations inside each armor panel
    rivet_pts = [(0.075, 0.085), (0.925, 0.085), (0.075, 0.915), (0.925, 0.915), (0.50, 0.085), (0.50, 0.915)]
    rivets = np.zeros((res, res), dtype=np.float32)
    for rx, ry in rivet_pts:
        dist = np.sqrt((gx_stagger - rx) ** 2 + (gy - ry) ** 2)
        rivets = np.maximum(rivets, np.clip((0.022 - dist) / 0.012, 0.0, 1.0))

    # Subtle per-panel tone shift
    panel_val = _hash2(ix_stagger, iy, 777)

    height = 0.65 - seam * 0.55 - rivets * 0.22 + (panel_val - 0.5) * 0.06
    return height, seam, edge_wear, panel_val


def generate_all_textures() -> dict[str, str]:
    """Generate the full Venator PBR texture suite using NumPy + Pillow."""
    tex: dict[str, str] = {}
    r = 512
    yy, xx = np.mgrid[0:r, 0:r].astype(np.float32) / float(r)

    # 1. Republic Naval Gunmetal Durasteel Hull Plating
    ph, seam, wear, pval = _panel_grid_height(r, cols=4, rows=4)
    n_macro = fbm_tile(r, 6, 5, 101)
    n_micro = fbm_tile(r, 32, 4, 109)
    brush = brushed_noise_tile(r, 128, 12, 113)
    scuff = np.clip((n_micro - 0.58) * 2.8, 0.0, 1.0) * wear

    # Cool dark gunmetal-slate with weathered light titanium edges & dark oil crevices
    base_lum = 0.24 + (pval - 0.5) * 0.05 + (n_macro - 0.5) * 0.07 + (brush - 0.5) * 0.035
    base_lum = base_lum * (1.0 - seam * 0.62) + scuff * 0.22
    durasteel_bc = np.stack(
        [base_lum * 0.90, base_lum * 0.96, base_lum * 1.06], axis=2
    )
    durasteel_r = np.clip(0.38 + (1.0 - brush) * 0.12 + n_macro * 0.14 + seam * 0.34 - scuff * 0.22, 0.12, 0.92)
    durasteel_m = np.clip(0.78 - seam * 0.58 - (1.0 - n_macro) * 0.12 + scuff * 0.18, 0.10, 0.96)
    durasteel_h = ph + brush * 0.06 + n_micro * 0.07 - scuff * 0.04

    tex["durasteel_bc"] = save_rgb(durasteel_bc, TEX_TMP / "venator_durasteel_bc.jpg")
    tex["durasteel_orm"] = save_orm(durasteel_r, durasteel_m, TEX_TMP / "venator_durasteel_orm.jpg")
    tex["durasteel_n"] = save_normal(durasteel_h, TEX_TMP / "venator_durasteel_n.png", 3.2)

    # 2. Dark Structural Machinery / Charcoal-Graphite Industrial Steel
    nm1 = fbm_tile(r, 8, 5, 201)
    nm2 = fbm_tile(r, 48, 3, 211)
    rib_micro = 0.5 + 0.5 * np.sin(yy * math.pi * 64.0)
    b2 = brushed_noise_tile(r, 96, 16, 223)
    oil = np.clip((nm1 - 0.55) * 2.5, 0.0, 1.0)

    dm_lum = 0.12 + nm1 * 0.055 + b2 * 0.030 - oil * 0.035 + rib_micro * 0.015
    dark_bc = np.stack([dm_lum * 0.92, dm_lum * 0.98, dm_lum * 1.08], axis=2)
    dark_r = np.clip(0.32 + nm2 * 0.18 + (1.0 - oil) * 0.14, 0.14, 0.85)
    dark_m = np.clip(0.84 - oil * 0.26 + b2 * 0.08, 0.35, 0.96)
    dark_h = nm2 * 0.18 + b2 * 0.14 + rib_micro * 0.10 + nm1 * 0.12

    tex["dark_bc"] = save_rgb(dark_bc, TEX_TMP / "venator_dark_bc.jpg")
    tex["dark_orm"] = save_orm(dark_r, dark_m, TEX_TMP / "venator_dark_orm.jpg")
    tex["dark_n"] = save_normal(dark_h, TEX_TMP / "venator_dark_n.png", 2.4)

    # 3. Brushed Titanium / Surgical Naval Steel
    ph_s, seam_s, wear_s, pval_s = _panel_grid_height(r, cols=2, rows=4)
    bs_grain = brushed_noise_tile(r, 160, 10, 307)
    ns1 = fbm_tile(r, 10, 4, 313)
    bs_lum = 0.54 + (pval_s - 0.5) * 0.05 + (bs_grain - 0.5) * 0.075 + (ns1 - 0.5) * 0.05
    bs_lum = bs_lum * (1.0 - seam_s * 0.48) + wear_s * 0.06
    steel_bc = np.stack([bs_lum * 0.94, bs_lum * 0.98, bs_lum * 1.03], axis=2)
    steel_r = np.clip(0.24 + bs_grain * 0.13 + ns1 * 0.09 + seam_s * 0.35, 0.10, 0.82)
    steel_m = np.clip(0.90 - seam_s * 0.50 - ns1 * 0.08, 0.25, 0.98)
    steel_h = ph_s * 0.7 + bs_grain * 0.12 + ns1 * 0.06

    tex["steel_bc"] = save_rgb(steel_bc, TEX_TMP / "venator_steel_bc.jpg")
    tex["steel_orm"] = save_orm(steel_r, steel_m, TEX_TMP / "venator_steel_orm.jpg")
    tex["steel_n"] = save_normal(steel_h, TEX_TMP / "venator_steel_n.png", 2.5)

    # 4. Republic Naval Crimson Painted Armor Enamel (chipped bare-metal edges!)
    nc1 = fbm_tile(r, 8, 5, 401)
    nc2 = fbm_tile(r, 36, 4, 409)
    chip = np.clip((nc2 - 0.62) * 3.5, 0.0, 1.0) * (wear * 0.85 + 0.15)
    enamel = np.zeros((r, r, 3), dtype=np.float32)
    enamel[:, :, 0] = 0.42 + (nc1 - 0.5) * 0.08 + (pval - 0.5) * 0.05
    enamel[:, :, 1] = 0.075 + (nc1 - 0.5) * 0.025
    enamel[:, :, 2] = 0.085 + (nc1 - 0.5) * 0.025
    bare_metal = np.array([0.48, 0.51, 0.56], dtype=np.float32)
    crimson_bc = enamel * (1.0 - chip[:, :, None]) + bare_metal * chip[:, :, None]
    crimson_bc *= (1.0 - seam[:, :, None] * 0.65)
    crimson_r = np.clip(0.42 + nc1 * 0.14 - chip * 0.20 + seam * 0.30, 0.16, 0.88)
    crimson_m = np.clip(0.22 + chip * 0.68 - seam * 0.15, 0.05, 0.94)
    crimson_h = ph * 0.85 - chip * 0.18 + nc2 * 0.06

    tex["crimson_bc"] = save_rgb(crimson_bc, TEX_TMP / "venator_crimson_bc.jpg")
    tex["crimson_orm"] = save_orm(crimson_r, crimson_m, TEX_TMP / "venator_crimson_orm.jpg")
    tex["crimson_n"] = save_normal(crimson_h, TEX_TMP / "venator_crimson_n.png", 2.8)

    # 5. Republic Medical Teal Trim Enamel
    teal_enamel = np.zeros((r, r, 3), dtype=np.float32)
    teal_enamel[:, :, 0] = 0.11 + (nc1 - 0.5) * 0.03
    teal_enamel[:, :, 1] = 0.44 + (nc1 - 0.5) * 0.06
    teal_enamel[:, :, 2] = 0.50 + (nc1 - 0.5) * 0.06
    teal_bc = teal_enamel * (1.0 - chip[:, :, None] * 0.5) + bare_metal * (chip[:, :, None] * 0.5)
    teal_bc *= (1.0 - seam_s[:, :, None] * 0.5)
    teal_r = np.clip(0.32 + nc1 * 0.12 - chip * 0.12, 0.14, 0.78)
    teal_m = np.clip(0.28 + chip * 0.55, 0.10, 0.92)
    tex["teal_bc"] = save_rgb(teal_bc, TEX_TMP / "venator_teal_bc.jpg")
    tex["teal_orm"] = save_orm(teal_r, teal_m, TEX_TMP / "venator_teal_orm.jpg")

    # 6. Industrial Catwalk Grating (Mid-deck reactor maintenance platform)
    gx_g = (xx * 16.0) % 1.0
    gy_g = (yy * 16.0) % 1.0
    bar_x = np.clip((0.14 - np.minimum(gx_g, 1.0 - gx_g)) / 0.04, 0.0, 1.0)
    bar_y = np.clip((0.14 - np.minimum(gy_g, 1.0 - gy_g)) / 0.04, 0.0, 1.0)
    diag1 = np.abs(((xx * 32.0 + yy * 32.0) % 1.0) - 0.5)
    diag2 = np.abs(((xx * 32.0 - yy * 32.0) % 1.0) - 0.5)
    mesh_bar = np.maximum(
        np.clip((0.09 - diag1) / 0.03, 0.0, 1.0),
        np.clip((0.09 - diag2) / 0.03, 0.0, 1.0),
    )
    grate_mask = np.maximum(np.maximum(bar_x, bar_y), mesh_bar * 0.75)
    ng = fbm_tile(r, 12, 4, 503)
    grate_lum = 0.05 + grate_mask * (0.30 + ng * 0.10)
    grate_bc = np.stack([grate_lum * 0.92, grate_lum * 0.96, grate_lum * 1.04], axis=2)
    grate_r = np.clip(0.75 - grate_mask * 0.36 + ng * 0.10, 0.18, 0.92)
    grate_m = np.clip(0.15 + grate_mask * 0.76, 0.10, 0.95)
    grate_h = grate_mask * 0.85 + ng * 0.08

    tex["grate_bc"] = save_rgb(grate_bc, TEX_TMP / "venator_grate_bc.jpg")
    tex["grate_orm"] = save_orm(grate_r, grate_m, TEX_TMP / "venator_grate_orm.jpg")
    tex["grate_n"] = save_normal(grate_h, TEX_TMP / "venator_grate_n.png", 4.0)

    # 7. Machined Naval Brass / Precision Optics Collar
    nb = fbm_tile(r, 14, 4, 601)
    lathe = 0.5 + 0.5 * np.sin(yy * math.pi * 110.0)
    brass_bc = np.zeros((r, r, 3), dtype=np.float32)
    brass_bc[:, :, 0] = 0.72 + (nb - 0.5) * 0.10 + (lathe - 0.5) * 0.04
    brass_bc[:, :, 1] = 0.56 + (nb - 0.5) * 0.08 + (lathe - 0.5) * 0.035
    brass_bc[:, :, 2] = 0.28 + (nb - 0.5) * 0.06 + (lathe - 0.5) * 0.02
    brass_r = np.clip(0.22 + nb * 0.14 + lathe * 0.06, 0.10, 0.65)
    brass_m = np.clip(0.92 - nb * 0.08, 0.75, 0.99)
    tex["brass_bc"] = save_rgb(brass_bc, TEX_TMP / "venator_brass_bc.jpg")
    tex["brass_orm"] = save_orm(brass_r, brass_m, TEX_TMP / "venator_brass_orm.jpg")
    tex["brass_n"] = save_normal(lathe * 0.28 + nb * 0.22, TEX_TMP / "venator_brass_n.png", 1.8)

    # 8. Quilted Dark Naval Officer Chair Synth-Leather
    nl1 = fbm_tile(r, 20, 4, 701)
    nl2 = fbm_tile(r, 96, 3, 709)
    quilt_band = np.abs(((yy * 10.0) % 1.0) - 0.5)
    stitch_groove = np.clip((0.045 - np.minimum(quilt_band, 0.5 - quilt_band)) / 0.045, 0.0, 1.0)
    puff = np.sin(np.clip((yy * 10.0) % 1.0, 0.0, 1.0) * math.pi)
    leath_lum = 0.095 + nl1 * 0.032 + nl2 * 0.018 + puff * 0.015 - stitch_groove * 0.045
    leath_bc = np.stack([leath_lum * 0.95, leath_lum * 0.98, leath_lum * 1.08], axis=2)
    leath_r = np.clip(0.46 + nl2 * 0.18 + stitch_groove * 0.22, 0.25, 0.88)
    leath_m = np.full((r, r), 0.04, dtype=np.float32)
    tex["leather_bc"] = save_rgb(leath_bc, TEX_TMP / "venator_leather_bc.jpg")
    tex["leather_orm"] = save_orm(leath_r, leath_m, TEX_TMP / "venator_leather_orm.jpg")
    tex["leather_n"] = save_normal(puff * 0.55 - stitch_groove * 0.45 + nl2 * 0.18, TEX_TMP / "venator_leather_n.png", 2.4)

    # 9. Cherenkov Hyperdrive Plasma Core Texture (deep sapphire-cyan ionized energy + hot electric core)
    np1 = fbm_tile(r, 8, 5, 809)
    streaks = _vnoise_tile(xx * 48.0, yy * 6.0, 48, 6, 811) * 0.6 + _vnoise_tile(xx * 96.0, yy * 12.0, 96, 12, 821) * 0.4
    flux_bands = 0.5 + 0.5 * np.sin((yy * 14.0 + np1 * 0.65) * math.pi * 2.0)
    hot = np.clip(0.32 + streaks * 0.46 + flux_bands * 0.30 + (np1 - 0.5) * 0.24, 0.0, 1.0)
    plasma = np.zeros((r, r, 3), dtype=np.float32)
    plasma[:, :, 0] = np.clip(0.015 + (hot ** 3.2) * 0.55, 0.0, 1.0)
    plasma[:, :, 1] = np.clip(0.34 + (hot ** 1.35) * 0.62, 0.0, 1.0)
    plasma[:, :, 2] = np.clip(0.84 + hot * 0.16, 0.0, 1.0)
    tex["plasma_emi"] = save_rgb(plasma, TEX_TMP / "venator_plasma_emi.jpg", quality=92)

    # 10. Luminous Bacta Tank Fluid Caustic Texture (rich translucent aquamarine-turquoise depth)
    nb1 = fbm_tile(r, 6, 4, 907)
    nb2 = fbm_tile(r, 24, 4, 911)
    caustic = np.exp(-np.abs(np.sin((xx * 6.0 + nb1 * 2.4) * math.pi)) * 5.0) * 0.48
    depth_grad = 0.52 + 0.48 * (1.0 - np.abs(yy - 0.50) * 1.3)
    bacta = np.zeros((r, r, 3), dtype=np.float32)
    bacta[:, :, 0] = np.clip((0.02 + caustic * 0.24 + nb2 * 0.05) * depth_grad, 0.0, 1.0)
    bacta[:, :, 1] = np.clip((0.58 + caustic * 0.34 + nb2 * 0.08) * depth_grad, 0.0, 1.0)
    bacta[:, :, 2] = np.clip((0.68 + caustic * 0.28 + nb2 * 0.08) * depth_grad, 0.0, 1.0)
    tex["bacta_emi"] = save_rgb(bacta, TEX_TMP / "venator_bacta_emi.jpg", quality=92)

    # 11. Venator Bridge Crew Console Tactical Display (1024x512 crisp Republic UI)
    tex["bridge_screen"] = _draw_bridge_tactical_screen(TEX_TMP / "venator_bridge_screen.jpg")

    # 12. Holo Table Perimeter Tactical Display (512x512 cyan/amber radar & sector readouts)
    tex["holo_screen"] = _draw_holo_perimeter_screen(TEX_TMP / "venator_holo_screen.jpg")

    # 13. Medbay Bacta Pod Vitals Monitor Screen (512x512 clone biometric ECG & telemetry)
    tex["medbay_screen"] = _draw_medbay_vitals_screen(TEX_TMP / "venator_medbay_screen.jpg")

    # 14. Republic Backlit Tactical Keypad Deck (bc, n, r, emi)
    k_bc, k_emi, k_h = _draw_keypad_maps(512)
    tex["keypad_bc"] = save_rgb(k_bc, TEX_TMP / "venator_keypad_bc.jpg")
    tex["keypad_emi"] = save_rgb(k_emi, TEX_TMP / "venator_keypad_emi.jpg")
    tex["keypad_n"] = save_normal(k_h, TEX_TMP / "venator_keypad_n.png", 3.0)

    return tex


def _draw_bridge_tactical_screen(out_path: Path) -> str:
    """Draws a crisp 1024x512 Star Wars Republic Venator bridge tactical display."""
    w, h = 1024, 512
    img = Image.new("RGB", (w, h), (5, 14, 24))
    dr = ImageDraw.Draw(img)

    cyan = (64, 224, 255)
    cyan_dim = (24, 112, 152)
    cyan_hi = (176, 246, 255)
    amber = (255, 162, 48)
    crimson = (240, 68, 56)

    # Subtle background grid
    for gx in range(24, w - 24, 32):
        dr.line([(gx, 24), (gx, h - 24)], fill=(10, 32, 48), width=1)
    for gy in range(24, h - 24, 32):
        dr.line([(24, gy), (w - 24, gy)], fill=(10, 32, 48), width=1)

    # Outer Republic HUD frame
    dr.rectangle([14, 14, w - 14, h - 14], outline=cyan, width=4)
    dr.rectangle([26, 26, w - 26, 62], fill=(12, 42, 64), outline=cyan_dim, width=2)
    for bi in range(18):
        bx = 40 + bi * 22
        col = amber if bi in (14, 15, 16) else cyan_hi
        dr.rectangle([bx, 36, bx + 14, 52], fill=col)
    dr.rectangle([w - 210, 34, w - 42, 54], fill=amber)

    # Left panel: Top-down Venator-Class Star Destroyer Wireframe Schematic
    dr.rectangle([30, 78, 370, 482], outline=cyan_dim, width=2)
    cx, cy = 200, 280
    venator_hull = [
        (cx, 108),          # sharp bow tip
        (cx + 46, 210),
        (cx + 128, 365),    # starboard wing tip
        (cx + 88, 382),     # starboard stern notch
        (cx + 96, 434),
        (cx + 42, 452),
        (cx - 42, 452),
        (cx - 96, 434),
        (cx - 88, 382),     # port stern notch
        (cx - 128, 365),    # port wing tip
        (cx - 46, 210),
    ]
    dr.polygon(venator_hull, fill=(14, 54, 78), outline=cyan_hi)
    dr.line(venator_hull + [venator_hull[0]], fill=cyan_hi, width=3)
    # Central dorsal hangar flight-deck stripe & twin bridge towers
    dr.rectangle([cx - 14, 142, cx + 14, 345], fill=(195, 58, 48), outline=amber, width=2)
    dr.rectangle([cx - 42, 362, cx - 18, 405], fill=cyan, outline=cyan_hi, width=2)
    dr.rectangle([cx + 18, 362, cx + 42, 405], fill=cyan, outline=cyan_hi, width=2)
    # Shield perimeter rings around hull
    dr.ellipse([54, 96, 346, 466], outline=(38, 158, 204), width=2)
    # Hyperdrive core pulse dot
    dr.ellipse([cx - 16, 312, cx + 16, 344], fill=cyan_hi, outline=cyan, width=2)

    # Center panel: Circular Orbital Fleet Radar Scope
    dr.rectangle([386, 78, 738, 482], outline=cyan_dim, width=2)
    rcx, rcy = 562, 266
    for rad in (148, 110, 72, 34):
        dr.ellipse([rcx - rad, rcy - rad, rcx + rad, rcy + rad], outline=cyan_dim, width=2)
    dr.ellipse([rcx - 148, rcy - 148, rcx + 148, rcy + 148], outline=cyan, width=3)
    dr.line([(rcx - 156, rcy), (rcx + 156, rcy)], fill=cyan_dim, width=2)
    dr.line([(rcx, rcy - 156), (rcx, rcy + 156)], fill=cyan_dim, width=2)
    # Radar sweep wedge line
    dr.line([(rcx, rcy), (rcx + 110, rcy - 98)], fill=cyan_hi, width=3)
    # Fleet markers (Republic cyan triangles, Separatist amber/red blips)
    for mx, my, col in [
        (rcx - 54, rcy - 68, cyan_hi),
        (rcx - 24, rcy - 92, cyan_hi),
        (rcx + 44, rcy - 44, amber),
        (rcx + 88, rcy - 76, crimson),
        (rcx + 76, rcy + 52, amber),
        (rcx - 84, rcy + 36, cyan),
    ]:
        dr.polygon([(mx, my - 9), (mx + 8, my + 7), (mx - 8, my + 7)], fill=col)
    # Bottom radar status bar
    for i in range(10):
        bx = 404 + i * 32
        bh = 16 + ((i * 23) % 34)
        col = amber if i in (7, 8) else cyan
        dr.rectangle([bx, 466 - bh, bx + 22, 466], fill=col)

    # Right panel: Reactor Output, Shield Telemetry & Aurebesh Glyph Blocks
    dr.rectangle([754, 78, 994, 482], outline=cyan_dim, width=2)
    # Horizontal telemetry gauges
    for row in range(7):
        ry = 96 + row * 34
        fill_w = 72 + ((row * 53) % 136)
        col = crimson if row == 2 else (amber if row in (4, 6) else cyan)
        dr.rectangle([770, ry, 978, ry + 20], outline=cyan_dim, width=1)
        dr.rectangle([772, ry + 2, 772 + fill_w, ry + 18], fill=col)
    # Sine waveform box at bottom right
    dr.rectangle([770, 344, 978, 466], fill=(8, 24, 38), outline=cyan, width=2)
    pts_c = []
    pts_a = []
    for px in range(776, 972, 4):
        t = (px - 776) / 196.0
        yc = int(405 + math.sin(t * math.pi * 6.0) * 34 * math.sin(t * math.pi))
        ya = int(405 + math.cos(t * math.pi * 9.0) * 20)
        pts_c.append((px, yc))
        pts_a.append((px, ya))
    dr.line(pts_c, fill=cyan_hi, width=3)
    dr.line(pts_a, fill=amber, width=2)

    # Subtle scanlines
    arr = np.array(img, dtype=np.float32) / 255.0
    arr[::2, :, :] *= 0.86
    return save_rgb(arr, out_path, quality=92)


def _draw_holo_perimeter_screen(out_path: Path) -> str:
    """Draws a crisp 512x512 cyan/amber fleet tactical perimeter bay display."""
    s = 512
    img = Image.new("RGB", (s, s), (6, 16, 26))
    dr = ImageDraw.Draw(img)
    cyan = (62, 222, 255)
    cyan_hi = (170, 245, 255)
    amber = (255, 166, 52)
    dim = (22, 98, 138)

    dr.rectangle([12, 12, s - 12, s - 12], outline=cyan, width=4)
    # Top sector header
    dr.rectangle([26, 26, s - 26, 78], fill=(12, 40, 62), outline=dim, width=2)
    for i in range(9):
        dr.rectangle([38 + i * 32, 40, 58 + i * 32, 64], fill=amber if i > 6 else cyan_hi)
    # Left tactical orbit plot
    cx, cy = 175, 242
    for rad in (122, 86, 50):
        dr.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=dim, width=2)
    dr.ellipse([cx - 122, cy - 122, cx + 122, cy + 122], outline=cyan, width=3)
    dr.line([(cx - 128, cy), (cx + 128, cy)], fill=dim, width=2)
    dr.line([(cx, cy - 128), (cx, cy + 128)], fill=dim, width=2)
    dr.line([(cx - 80, cy + 60), (cx + 22, cy - 12), (cx + 92, cy - 78)], fill=amber, width=3)
    for px, py, col in [(cx - 80, cy + 60, cyan_hi), (cx + 22, cy - 12, amber), (cx + 92, cy - 78, (245, 76, 58))]:
        dr.ellipse([px - 8, py - 8, px + 8, py + 8], fill=col)

    # Right fleet status columns
    for r_i in range(6):
        ry = 104 + r_i * 46
        bw = 68 + ((r_i * 41) % 102)
        col = amber if r_i in (1, 4) else cyan
        dr.rectangle([320, ry, 482, ry + 30], outline=dim, width=2)
        dr.rectangle([324, ry + 4, 324 + bw, ry + 26], fill=col)

    # Bottom energy spectrum bars
    dr.rectangle([26, 386, s - 26, s - 26], fill=(8, 22, 36), outline=dim, width=2)
    for bi in range(14):
        bx = 38 + bi * 31
        bh = 20 + ((bi * 37) % 68)
        col = amber if bi in (9, 10, 11) else cyan_hi
        dr.rectangle([bx, s - 34 - bh, bx + 20, s - 34], fill=col)

    arr = np.array(img, dtype=np.float32) / 255.0
    arr[::2, :, :] *= 0.87
    return save_rgb(arr, out_path, quality=92)


def _draw_medbay_vitals_screen(out_path: Path) -> str:
    """Draws a crisp 512x512 Clone Wars Venator Medbay vitals & bacta monitor display."""
    s = 512
    img = Image.new("RGB", (s, s), (6, 20, 28))
    dr = ImageDraw.Draw(img)
    teal = (54, 238, 224)
    teal_hi = (178, 255, 248)
    dim = (18, 104, 114)
    amber = (255, 178, 56)
    emerald = (64, 242, 142)

    dr.rectangle([12, 12, s - 12, s - 12], outline=teal, width=4)
    # Header
    dr.rectangle([26, 26, s - 26, 72], fill=(12, 46, 56), outline=dim, width=2)
    dr.rectangle([40, 38, 220, 60], fill=teal_hi)
    dr.rectangle([360, 38, 472, 60], fill=emerald)

    # Left: Stylized Clone Trooper anatomical scan silhouette
    dr.rectangle([26, 86, 224, 356], fill=(8, 28, 38), outline=dim, width=2)
    cx = 125
    dr.ellipse([cx - 28, 104, cx + 28, 162], fill=(22, 122, 134), outline=teal_hi, width=2)
    dr.polygon(
        [(cx - 52, 172), (cx + 52, 172), (cx + 38, 272), (cx - 38, 272)],
        fill=(22, 122, 134),
        outline=teal_hi,
    )
    dr.rectangle([cx - 34, 276, cx - 6, 342], fill=(18, 106, 118), outline=teal, width=2)
    dr.rectangle([cx + 6, 276, cx + 34, 342], fill=(18, 106, 118), outline=teal, width=2)
    # Heart/biometric focus crosshairs
    dr.ellipse([cx - 22, 194, cx + 10, 226], outline=emerald, width=3)
    dr.line([(cx - 48, 210), (cx + 48, 210)], fill=teal, width=1)

    # Right: Bacta saturation & vitals readouts
    for i in range(6):
        ry = 94 + i * 44
        bw = 90 + ((i * 47) % 130)
        col = emerald if i < 2 else (amber if i == 4 else teal)
        dr.rectangle([240, ry, 482, ry + 28], outline=dim, width=2)
        dr.rectangle([244, ry + 4, 244 + bw, ry + 24], fill=col)

    # Bottom: ECG Heartbeat Waveform
    dr.rectangle([26, 372, s - 26, s - 26], fill=(6, 24, 34), outline=teal, width=2)
    pts = []
    for px in range(34, s - 34, 3):
        t = ((px - 34) / 140.0) % 1.0
        val = 0.0
        if 0.20 < t < 0.28:
            val = 0.22 * math.sin((t - 0.20) / 0.08 * math.pi)
        elif 0.36 < t < 0.40:
            val = -0.25
        elif 0.40 <= t < 0.45:
            val = 1.0
        elif 0.45 <= t < 0.50:
            val = -0.42
        elif 0.60 < t < 0.74:
            val = 0.32 * math.sin((t - 0.60) / 0.14 * math.pi)
        py = int(434 - val * 44)
        pts.append((px, py))
    dr.line(pts, fill=emerald, width=4)

    arr = np.array(img, dtype=np.float32) / 255.0
    arr[::2, :, :] *= 0.88
    return save_rgb(arr, out_path, quality=92)


def _draw_keypad_maps(res: int = 512) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Draws Republic backlit console tactile keypad array (albedo, emissive, height)."""
    bc = np.full((res, res, 3), [0.14, 0.16, 0.19], dtype=np.float32)
    emi = np.zeros((res, res, 3), dtype=np.float32)
    h = np.full((res, res), 0.25, dtype=np.float32)

    cols, rows = 8, 4
    pad_x, pad_y = 10, 14
    cw = res // cols
    rh = res // rows

    palette = [
        (0.18, 0.84, 1.00),  # cyan
        (0.18, 0.84, 1.00),  # cyan
        (1.00, 0.62, 0.18),  # amber
        (0.88, 0.94, 1.00),  # cool white
        (0.92, 0.20, 0.18),  # republic red
        (0.24, 0.92, 0.56),  # emerald
    ]

    for r_i in range(rows):
        for c_i in range(cols):
            x0 = c_i * cw + pad_x
            x1 = (c_i + 1) * cw - pad_x
            y0 = r_i * rh + pad_y
            y1 = (r_i + 1) * rh - pad_y
            # Raised keycap housing
            h[y0:y1, x0:x1] = 0.85
            bc[y0:y1, x0:x1] = [0.24, 0.27, 0.31]
            # Lit inset window on ~68% of keys
            sel = (r_i * 11 + c_i * 7) % 13
            if sel < 9:
                col = palette[(r_i * 5 + c_i * 3) % len(palette)]
                ix0, ix1 = x0 + 6, x1 - 6
                iy0, iy1 = y0 + 10, y1 - 10
                bc[iy0:iy1, ix0:ix1] = [c * 0.85 for c in col]
                emi[iy0:iy1, ix0:ix1] = col
                h[iy0:iy1, ix0:ix1] = 0.96
    return bc, emi, h


# ---------------------------------------------------------------------------
# Blender Scene, Material & BMesh Hard-Surface Modeling Utilities
# ---------------------------------------------------------------------------
def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in (bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.cameras, bpy.data.lights):
        for item in list(col):
            if item.users == 0:
                col.remove(item)


def load_image_packed(path: str, colorspace: str = "sRGB") -> bpy.types.Image:
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def make_pbr_mat(
    name: str,
    bc_path: str | None = None,
    orm_path: str | None = None,
    n_path: str | None = None,
    emi_path: str | None = None,
    base_color=(1.0, 1.0, 1.0, 1.0),
    metallic: float = 0.0,
    roughness: float = 0.45,
    normal_strength: float = 0.9,
    coat: float = 0.0,
    coat_roughness: float = 0.08,
    emi_color=(0.0, 0.0, 0.0, 1.0),
    emi_strength: float = 0.0,
    alpha: float = 1.0,
    ior: float = 1.45,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    if nt is None:
        mat.use_nodes = True
        nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "IOR" in bsdf.inputs:
        bsdf.inputs["IOR"].default_value = ior
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
    if "Coat Roughness" in bsdf.inputs:
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if "Alpha" in bsdf.inputs:
        bsdf.inputs["Alpha"].default_value = alpha
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if alpha < 0.999:
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        if hasattr(mat, "use_backface_culling"):
            mat.use_backface_culling = False

    if bc_path and os.path.exists(bc_path):
        img = load_image_packed(bc_path, "sRGB")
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

    if orm_path and os.path.exists(orm_path):
        img_orm = load_image_packed(orm_path, "Non-Color")
        tn_orm = nt.nodes.new("ShaderNodeTexImage")
        tn_orm.image = img_orm
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tn_orm.outputs["Color"], sep.inputs["Color"])
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])

    if n_path and os.path.exists(n_path):
        img_n = load_image_packed(n_path, "Non-Color")
        tn_n = nt.nodes.new("ShaderNodeTexImage")
        tn_n.image = img_n
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nt.links.new(tn_n.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])

    if emi_path and os.path.exists(emi_path):
        img_e = load_image_packed(emi_path, "sRGB")
        tn_e = nt.nodes.new("ShaderNodeTexImage")
        tn_e.image = img_e
        nt.links.new(tn_e.outputs["Color"], bsdf.inputs["Emission Color"])
        bsdf.inputs["Emission Strength"].default_value = emi_strength
    elif emi_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emi_color
        bsdf.inputs["Emission Strength"].default_value = emi_strength

    return mat


def _copy_tmp_into(bm: bmesh.types.BMesh, tmp: bmesh.types.BMesh, mat4: Matrix | None = None) -> None:
    if mat4 is not None:
        bmesh.ops.transform(tmp, matrix=mat4, verts=tmp.verts)
    uv_src = tmp.loops.layers.uv.active
    uv_dst = bm.loops.layers.uv.verify() if uv_src is not None else None
    vmap = [bm.verts.new(v.co) for v in tmp.verts]
    for f in tmp.faces:
        try:
            nf = bm.faces.new([vmap[v.index] for v in f.verts])
            if uv_src is not None and uv_dst is not None:
                for l_src, l_dst in zip(f.loops, nf.loops):
                    l_dst[uv_dst].uv = l_src[uv_src].uv
        except ValueError:
            pass
    tmp.free()


def add_beveled_box(
    bm: bmesh.types.BMesh,
    center,
    size,
    bevel: float = 0.012,
    segs: int = 1,
    rot_euler=(0.0, 0.0, 0.0),
    matrix: Matrix | None = None,
) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    bmesh.ops.scale(tmp, vec=Vector(size), verts=tmp.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=bevel,
            segments=segs,
            affect="EDGES",
            clamp_overlap=True,
        )
    m = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    if matrix is not None:
        m = matrix @ m
    _copy_tmp_into(bm, tmp, m)


def add_beveled_prism(
    bm: bmesh.types.BMesh,
    z0: float,
    z1: float,
    r0: float,
    r1: float,
    sides: int = 8,
    angle_offset: float = math.pi / 8.0,
    bevel: float = 0.03,
    bevel_segs: int = 1,
    scale_xy=(1.0, 1.0),
    center_xy=(0.0, 0.0),
    cap_bottom: bool = True,
    cap_top: bool = True,
) -> None:
    """Adds a beveled octagonal/polygonal frustum prism with flat sides aligned via angle_offset."""
    tmp = bmesh.new()
    cx, cy = center_xy
    sx, sy = scale_xy
    bot = []
    top = []
    for i in range(sides):
        a = angle_offset + (2.0 * math.pi * i) / sides
        ca, sa = math.cos(a), math.sin(a)
        bot.append(tmp.verts.new((cx + ca * r0 * sx, cy + sa * r0 * sy, z0)))
        top.append(tmp.verts.new((cx + ca * r1 * sx, cy + sa * r1 * sy, z1)))
    for i in range(sides):
        ni = (i + 1) % sides
        tmp.faces.new([bot[i], bot[ni], top[ni], top[i]])
    if cap_bottom:
        tmp.faces.new(list(reversed(bot)))
    if cap_top:
        tmp.faces.new(top)
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    if bevel > 0.0:
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=bevel,
            segments=bevel_segs,
            affect="EDGES",
            clamp_overlap=True,
        )
    _copy_tmp_into(bm, tmp, None)


def add_beveled_cylinder(
    bm: bmesh.types.BMesh,
    center,
    r1: float,
    r2: float,
    depth: float,
    segs: int = 32,
    bevel: float = 0.008,
    bevel_segs: int = 1,
    rot_euler=(0.0, 0.0, 0.0),
    matrix: Matrix | None = None,
    cap_ends: bool = True,
) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cone(
        tmp,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segs,
        radius1=r1,
        radius2=r2,
        depth=depth,
    )
    if bevel > 0.0 and cap_ends:
        # Bevel only the top/bottom cap perimeter edges for crisp machined rings
        cap_edges = [e for e in tmp.edges if len(e.link_faces) == 2 and abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-4]
        if cap_edges:
            bmesh.ops.bevel(
                tmp,
                geom=cap_edges,
                offset=bevel,
                segments=bevel_segs,
                affect="EDGES",
                clamp_overlap=True,
            )
    m = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    if matrix is not None:
        m = matrix @ m
    _copy_tmp_into(bm, tmp, m)


def add_cylinder_uv(
    bm: bmesh.types.BMesh,
    center,
    radius: float,
    depth: float,
    segs: int = 32,
    v_repeat: float = 1.0,
    cap_ends: bool = False,
) -> None:
    """Adds a clean cylindrical mesh with seamless cylindrical UVs (ideal for plasma/bacta/glass)."""
    tmp = bmesh.new()
    uv_layer = tmp.loops.layers.uv.verify()
    cx, cy, cz = center
    z0 = cz - depth * 0.5
    z1 = cz + depth * 0.5
    n_rings = 2
    rings = []
    for ri in range(n_rings + 1):
        t = ri / float(n_rings)
        z = z0 + (z1 - z0) * t
        ring = []
        for s in range(segs):
            a = (2.0 * math.pi * s) / segs
            ring.append(tmp.verts.new((cx + math.cos(a) * radius, cy + math.sin(a) * radius, z)))
        rings.append(ring)

    for ri in range(n_rings):
        v0 = (ri / float(n_rings)) * v_repeat
        v1 = ((ri + 1) / float(n_rings)) * v_repeat
        r0, r1 = rings[ri], rings[ri + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            u0 = s / float(segs)
            u1 = (s + 1) / float(segs)
            f = tmp.faces.new([r0[s], r0[sn], r1[sn], r1[s]])
            f.loops[0][uv_layer].uv = (u0, v0)
            f.loops[1][uv_layer].uv = (u1, v0)
            f.loops[2][uv_layer].uv = (u1, v1)
            f.loops[3][uv_layer].uv = (u0, v1)

    if cap_ends:
        f_b = tmp.faces.new(list(reversed(rings[0])))
        for l in f_b.loops:
            l[uv_layer].uv = (0.5, 0.0)
        f_t = tmp.faces.new(rings[-1])
        for l in f_t.loops:
            l[uv_layer].uv = (0.5, 1.0)

    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    _copy_tmp_into(bm, tmp, None)


def add_torus_ring(
    bm: bmesh.types.BMesh,
    center,
    major_r: float,
    minor_r: float,
    major_segs: int = 32,
    minor_segs: int = 16,
    rot_euler=(0.0, 0.0, 0.0),
    matrix: Matrix | None = None,
    scale_z: float = 1.0,
) -> None:
    tmp = bmesh.new()
    rings = []
    for i in range(major_segs):
        theta = (2.0 * math.pi * i) / major_segs
        ct, st = math.cos(theta), math.sin(theta)
        ring = []
        for j in range(minor_segs):
            phi = (2.0 * math.pi * j) / minor_segs
            r_cur = major_r + math.cos(phi) * minor_r
            z_cur = math.sin(phi) * minor_r * scale_z
            ring.append(tmp.verts.new((ct * r_cur, st * r_cur, z_cur)))
        rings.append(ring)
    for i in range(major_segs):
        ni = (i + 1) % major_segs
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            tmp.faces.new([rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]])
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    m = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    if matrix is not None:
        m = matrix @ m
    _copy_tmp_into(bm, tmp, m)


def add_hollow_ring(
    bm: bmesh.types.BMesh,
    z0: float,
    z1: float,
    r_inner: float,
    r_outer: float,
    segs: int = 32,
    bevel: float = 0.008,
    center_xy=(0.0, 0.0),
    angle_offset: float = 0.0,
) -> None:
    """Adds a beveled hollow cylindrical or octagonal collar/flange ring."""
    tmp = bmesh.new()
    cx, cy = center_xy
    ob, ot, ib, it = [], [], [], []
    for s in range(segs):
        a = angle_offset + (2.0 * math.pi * s) / segs
        ca, sa = math.cos(a), math.sin(a)
        ob.append(tmp.verts.new((cx + ca * r_outer, cy + sa * r_outer, z0)))
        ot.append(tmp.verts.new((cx + ca * r_outer, cy + sa * r_outer, z1)))
        ib.append(tmp.verts.new((cx + ca * r_inner, cy + sa * r_inner, z0)))
        it.append(tmp.verts.new((cx + ca * r_inner, cy + sa * r_inner, z1)))
    for s in range(segs):
        ns = (s + 1) % segs
        tmp.faces.new([ob[s], ob[ns], ot[ns], ot[s]])
        tmp.faces.new([ib[ns], ib[s], it[s], it[ns]])
        tmp.faces.new([ot[s], ot[ns], it[ns], it[s]])
        tmp.faces.new([ib[s], ib[ns], ob[ns], ob[s]])
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    if bevel > 0.0:
        ring_edges = [e for e in tmp.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-4]
        if ring_edges:
            bmesh.ops.bevel(
                tmp,
                geom=ring_edges,
                offset=bevel,
                segments=1,
                affect="EDGES",
                clamp_overlap=True,
            )
    _copy_tmp_into(bm, tmp, None)


def add_extruded_profile(
    bm: bmesh.types.BMesh,
    pts_2d: list[tuple[float, float]],
    thickness: float,
    matrix: Matrix,
    bevel: float = 0.015,
    bevel_segs: int = 1,
) -> None:
    """Extrudes a 2D polygon in local XZ (thickness along local Y) with beveled edges."""
    tmp = bmesh.new()
    hy = thickness * 0.5
    front = [tmp.verts.new((x, -hy, z)) for (x, z) in pts_2d]
    back = [tmp.verts.new((x, hy, z)) for (x, z) in pts_2d]
    n = len(pts_2d)
    for i in range(n):
        ni = (i + 1) % n
        tmp.faces.new([front[i], front[ni], back[ni], back[i]])
    tmp.faces.new(list(reversed(front)))
    tmp.faces.new(back)
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    if bevel > 0.0:
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=bevel,
            segments=bevel_segs,
            affect="EDGES",
            clamp_overlap=True,
        )
    _copy_tmp_into(bm, tmp, matrix)


def add_lofted_pipe(
    bm: bmesh.types.BMesh,
    pts: list[Vector],
    radius: float,
    segs: int = 24,
    corrugate_amp: float = 0.0,
    corrugate_freq: float = 0.0,
    cap_ends: bool = True,
) -> None:
    """Smoothly lofts a >=24-seg circular pipe along a 3D polyline with optional hose corrugation."""
    tmp = bmesh.new()
    # Subdivide long segments lightly around bends for crisp elbows
    n = len(pts)
    rings = []
    prev_n = Vector((0.0, 0.0, 1.0))
    for i, p in enumerate(pts):
        if i == 0:
            t = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            t = (pts[-1] - pts[-2]).normalized()
        else:
            t = (pts[i + 1] - pts[i - 1]).normalized()
            if t.length < 1e-6:
                t = (pts[i] - pts[i - 1]).normalized()
        ref = prev_n if abs(t.dot(prev_n)) < 0.90 else Vector((1.0, 0.0, 0.0))
        if abs(t.dot(ref)) > 0.95:
            ref = Vector((0.0, 1.0, 0.0))
        b_vec = t.cross(ref).normalized()
        n_vec = b_vec.cross(t).normalized()
        prev_n = n_vec

        r_cur = radius
        if corrugate_amp > 0.0 and corrugate_freq > 0.0:
            r_cur = radius + corrugate_amp * math.sin((i / max(1, n - 1)) * corrugate_freq * math.pi * 2.0)

        ring = []
        for s in range(segs):
            a = (2.0 * math.pi * s) / segs
            v_pos = p + b_vec * (math.cos(a) * r_cur) + n_vec * (math.sin(a) * r_cur)
            ring.append(tmp.verts.new(v_pos))
        rings.append(ring)

    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        for s in range(segs):
            sn = (s + 1) % segs
            tmp.faces.new([r0[s], r0[sn], r1[sn], r1[s]])

    if cap_ends:
        tmp.faces.new(list(reversed(rings[0])))
        tmp.faces.new(rings[-1])

    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    _copy_tmp_into(bm, tmp, None)


def add_uv_panel(
    bm: bmesh.types.BMesh,
    width: float,
    height: float,
    thickness: float,
    matrix: Matrix,
    uv_rect: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0),
) -> None:
    """Adds a crisp UV-mapped display/keypad plate facing local +Z (width along X, height along Y)."""
    tmp = bmesh.new()
    uv_layer = tmp.loops.layers.uv.verify()
    u0, v0, u1, v1 = uv_rect
    hx, hy, hz = width * 0.5, height * 0.5, thickness * 0.5
    v_top = [
        tmp.verts.new((-hx, -hy, hz)),
        tmp.verts.new((hx, -hy, hz)),
        tmp.verts.new((hx, hy, hz)),
        tmp.verts.new((-hx, hy, hz)),
    ]
    v_bot = [
        tmp.verts.new((-hx, -hy, -hz)),
        tmp.verts.new((hx, -hy, -hz)),
        tmp.verts.new((hx, hy, -hz)),
        tmp.verts.new((-hx, hy, -hz)),
    ]
    f_top = tmp.faces.new(v_top)
    uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
    for lp, uv in zip(f_top.loops, uvs):
        lp[uv_layer].uv = uv
    f_bot = tmp.faces.new(list(reversed(v_bot)))
    for lp in f_bot.loops:
        lp[uv_layer].uv = (u0, v0)
    for i in range(4):
        ni = (i + 1) % 4
        fs = tmp.faces.new([v_bot[i], v_bot[ni], v_top[ni], v_top[i]])
        for lp in fs.loops:
            lp[uv_layer].uv = (u0, v0)
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    _copy_tmp_into(bm, tmp, matrix)


def add_uv_sphere(
    bm: bmesh.types.BMesh,
    center,
    radius: float,
    segs: int = 24,
    rings: int = 16,
    scale_vec=(1.0, 1.0, 1.0),
) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_uvsphere(tmp, u_segments=segs, v_segments=rings, radius=radius)
    m = Matrix.Translation(Vector(center)) @ Matrix.Diagonal((scale_vec[0], scale_vec[1], scale_vec[2], 1.0))
    _copy_tmp_into(bm, tmp, m)


def box_uv_project(me: bpy.types.Mesh, scale: float = 1.0) -> None:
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


def finalize_bm(
    name: str,
    bm: bmesh.types.BMesh,
    mat: bpy.types.Material,
    box_uv: bool = True,
    uv_scale: float = 1.0,
    edge_split_deg: float | None = 36.0,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if box_uv:
        box_uv_project(me, scale=uv_scale)
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(mat)
    me.update()

    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    if edge_split_deg is not None:
        mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(edge_split_deg)
        mod.use_edge_sharp = True
    return obj


def world_bbox(objs: list[bpy.types.Object]) -> tuple[Vector, Vector, Vector]:
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for obj in objs:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        for v in obj.data.vertices:
            wc = mw @ v.co
            mn.x = min(mn.x, wc.x)
            mn.y = min(mn.y, wc.y)
            mn.z = min(mn.z, wc.z)
            mx.x = max(mx.x, wc.x)
            mx.y = max(mx.y, wc.y)
            mx.z = max(mx.z, wc.z)
    return mn, mx, mx - mn


def ground_and_center(objs: list[bpy.types.Object], exact_height: float | None = None) -> tuple[Vector, Vector, Vector]:
    bpy.context.view_layer.update()
    mn, mx, sz = world_bbox(objs)
    scale = 1.0
    if exact_height is not None and sz.z > 1e-6:
        scale = exact_height / sz.z
    cx = (mn.x + mx.x) * 0.5
    cy = (mn.y + mx.y) * 0.5
    min_z = mn.z
    for o in objs:
        if o.type != "MESH":
            continue
        for v in o.data.vertices:
            v.co.x = (v.co.x - cx) * scale
            v.co.y = (v.co.y - cy) * scale
            v.co.z = (v.co.z - min_z) * scale
        o.data.update()
    bpy.context.view_layer.update()
    return world_bbox(objs)


def count_tris_evaluated(objs: list[bpy.types.Object]) -> int:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total = 0
    for o in objs:
        if o.type != "MESH":
            continue
        ev = o.evaluated_get(depsgraph)
        me = ev.to_mesh()
        me.calc_loop_triangles()
        total += len(me.loop_triangles)
        ev.to_mesh_clear()
    return total


def export_glb(objs: list[bpy.types.Object], out_path: Path, max_mb: float) -> dict:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]

    tris = count_tris_evaluated(objs)
    mn, mx, sz = world_bbox(objs)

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
    size_mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
    print(
        f"[EXPORT] {out_path.name:30s} | {size_mb:.2f} MB (cap {max_mb:.1f} MB) | "
        f"{tris:7,d} tris | {sz.x:.2f} x {sz.y:.2f} x {sz.z:.2f} m | Z_min={mn.z:.4f}"
    )
    if size_mb > max_mb:
        raise RuntimeError(f"{out_path.name} exceeded cap: {size_mb:.2f} MB > {max_mb:.1f} MB")
    return {
        "name": out_path.name,
        "path": str(out_path),
        "size_mb": round(size_mb, 3),
        "tris": int(tris),
        "dims": (round(sz.x, 3), round(sz.y, 3), round(sz.z, 3)),
    }


def make_smooth_elbow_pts(waypoints: list[tuple[float, float, float]], corner_r: float = 0.22, arc_steps: int = 5) -> list[Vector]:
    """Converts a sharp polyline into a smoothly filleted pipe centerline."""
    vecs = [Vector(p) for p in waypoints]
    if len(vecs) <= 2:
        return vecs
    out = [vecs[0]]
    for i in range(1, len(vecs) - 1):
        p_prev, p_cur, p_next = vecs[i - 1], vecs[i], vecs[i + 1]
        d1 = p_cur - p_prev
        d2 = p_next - p_cur
        l1, l2 = d1.length, d2.length
        if l1 < 1e-4 or l2 < 1e-4:
            out.append(p_cur)
            continue
        r = min(corner_r, l1 * 0.42, l2 * 0.42)
        p_a = p_cur - d1.normalized() * r
        p_b = p_cur + d2.normalized() * r
        for s in range(arc_steps + 1):
            t = s / float(arc_steps)
            # Quadratic Bezier fillet
            pt = (1 - t) ** 2 * p_a + 2 * (1 - t) * t * p_cur + t ** 2 * p_b
            out.append(pt)
    out.append(vecs[-1])
    return out


# ---------------------------------------------------------------------------
# PROP 1: Venator Hyperdrive Reactor Core (18.5 m tall, Base R=4.5 m, Mid-Deck R=6.2 m)
# ---------------------------------------------------------------------------
def build_venator_hyperdrive_core(tex: dict[str, str]) -> dict:
    """Monumental Battlefront II / Clone Wars S7 Venator Hyperdrive Reactor Core."""
    clear_scene()

    mat_hull = make_pbr_mat(
        "Reactor_DurasteelHull",
        tex["durasteel_bc"], tex["durasteel_orm"], tex["durasteel_n"],
        base_color=(0.94, 0.96, 1.0, 1.0), normal_strength=1.0,
    )
    mat_dark = make_pbr_mat(
        "Reactor_DarkMachinery",
        tex["dark_bc"], tex["dark_orm"], tex["dark_n"],
        base_color=(0.92, 0.95, 1.0, 1.0), normal_strength=0.95,
    )
    mat_steel = make_pbr_mat(
        "Reactor_MachinedSteel",
        tex["steel_bc"], tex["steel_orm"], tex["steel_n"],
        base_color=(0.86, 0.90, 0.95, 1.0), normal_strength=0.85,
    )
    mat_crimson = make_pbr_mat(
        "Reactor_RepublicCrimson",
        tex["crimson_bc"], tex["crimson_orm"], tex["crimson_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.9,
    )
    mat_grate = make_pbr_mat(
        "Reactor_DeckGrating",
        tex["grate_bc"], tex["grate_orm"], tex["grate_n"],
        base_color=(0.96, 0.98, 1.0, 1.0), normal_strength=1.15,
    )
    mat_plasma = make_pbr_mat(
        "Reactor_CherenkovPlasma",
        tex["plasma_emi"], None, None, emi_path=tex["plasma_emi"],
        base_color=(0.06, 0.48, 0.92, 1.0), metallic=0.0, roughness=0.08,
        emi_strength=4.2,
    )
    mat_flux = make_pbr_mat(
        "Reactor_PlasmaFluxCoils",
        None, None, None,
        base_color=(0.14, 0.72, 1.0, 1.0), metallic=0.05, roughness=0.10,
        emi_color=(0.10, 0.76, 1.0, 1.0), emi_strength=5.8,
    )
    mat_nav_cyan = make_pbr_mat(
        "Reactor_NavCyanLED",
        None, None, None,
        base_color=(0.35, 0.92, 1.0, 1.0), metallic=0.1, roughness=0.15,
        emi_color=(0.22, 0.86, 1.0, 1.0), emi_strength=5.0,
    )
    mat_nav_amber = make_pbr_mat(
        "Reactor_AmberWarningLED",
        None, None, None,
        base_color=(1.0, 0.64, 0.16, 1.0), metallic=0.1, roughness=0.15,
        emi_color=(1.0, 0.56, 0.12, 1.0), emi_strength=5.2,
    )

    bm_hull = bmesh.new()
    bm_dark = bmesh.new()
    bm_steel = bmesh.new()
    bm_crim = bmesh.new()
    bm_grate = bmesh.new()
    bm_plasma = bmesh.new()
    bm_flux = bmesh.new()
    bm_cyan = bmesh.new()
    bm_amber = bmesh.new()

    oct_off = math.pi / 8.0  # Flat octagonal faces aligned with +/-X and +/-Y

    # ------------------------------------------------------------------
    # 1. Lower Octagonal Armored Base Pedestal (Z = 0.00 .. 1.60 m, R = 4.50 m)
    # ------------------------------------------------------------------
    add_beveled_prism(bm_dark, 0.00, 0.24, 4.50, 4.44, sides=8, angle_offset=oct_off, bevel=0.05)
    add_beveled_prism(bm_hull, 0.22, 1.44, 4.30, 3.38, sides=8, angle_offset=oct_off, bevel=0.07)
    add_beveled_prism(bm_steel, 1.40, 1.56, 3.54, 3.44, sides=8, angle_offset=oct_off, bevel=0.03)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 1.58), 2.98, 2.98, 0.14, segs=32, bevel=0.02)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 1.63), 2.68, 2.68, 0.10, segs=32, bevel=0.015)

    # 8 Heavy sloped corner buttresses + anchor foot-pads + 8 recessed louvered side bays
    for i in range(8):
        ang_corner = oct_off + i * (math.pi / 4.0)
        m_c = Euler((0.0, 0.0, ang_corner), "XYZ").to_matrix().to_4x4()
        # Stepped sloped buttress fin along each octagonal corner
        buttress_pts = [
            (3.95, 0.02),
            (4.46, 0.02),
            (4.44, 0.36),
            (4.15, 0.42),
            (3.64, 1.44),
            (3.48, 1.54),
            (3.15, 1.54),
        ]
        add_extruded_profile(bm_dark, buttress_pts, 0.46, m_c, bevel=0.035)
        # Brushed steel spine strip on buttress
        spine_pts = [(4.28, 0.36), (4.40, 0.36), (3.68, 1.46), (3.55, 1.46)]
        add_extruded_profile(bm_steel, spine_pts, 0.16, m_c, bevel=0.018)

        # Flat octagonal face detailing (louvers, trim, diagnostic lights)
        ang_face = i * (math.pi / 4.0)
        m_f = Euler((0.0, 0.0, ang_face), "XYZ").to_matrix().to_4x4()
        # Sloped face pitch angle: dR = (4.30-3.38)*cos(22.5°) = 0.85 over dZ = 1.22 -> ~34.8 deg
        r_mid = 3.55
        m_bay = m_f @ Matrix.Translation(Vector((r_mid, 0.0, 0.84))) @ Euler((0.0, -0.58, 0.0), "XYZ").to_matrix().to_4x4()
        # Dark louver alcove frame
        add_beveled_box(bm_dark, (0.0, 0.0, 0.0), (0.16, 1.48, 0.84), bevel=0.02, matrix=m_bay)
        for li in range(5):
            lz = -0.28 + li * 0.14
            add_beveled_box(bm_steel, (0.05, 0.0, lz), (0.12, 1.32, 0.045), bevel=0.0, rot_euler=(0.0, 0.35, 0.0), matrix=m_bay)
        # Flanking armor pilasters on face
        for sy in (-0.82, 0.82):
            add_beveled_box(bm_hull, (0.03, sy, 0.0), (0.20, 0.22, 0.96), bevel=0.025, matrix=m_bay)
        # Republic crimson trim stripe at top of each lower face
        add_beveled_box(bm_crim, (0.04, 0.0, 0.48), (0.14, 1.56, 0.11), bevel=0.012, matrix=m_bay)
        # Subtle cyan diagnostic slit
        add_beveled_box(bm_cyan, (0.09, 0.0, -0.45), (0.05, 0.92, 0.045), bevel=0.006, matrix=m_bay)

    # 16 perimeter hex bolts on the lower containment collar
    for bi in range(16):
        a = (2.0 * math.pi * bi) / 16.0
        add_beveled_cylinder(
            bm_steel,
            (math.cos(a) * 2.86, math.sin(a) * 2.86, 1.66),
            0.052, 0.048, 0.07, segs=6, bevel=0.004,
        )

    # ------------------------------------------------------------------
    # 2. Lower Glowing Cyan-Blue Cherenkov Plasma Core Chamber (Z = 1.60 .. 4.80 m)
    # ------------------------------------------------------------------
    add_cylinder_uv(bm_plasma, (0.0, 0.0, 3.20), 1.84, 3.16, segs=32, v_repeat=1.5)
    # 5 glowing magnetic flux coils hugging the plasma column
    for fi in range(5):
        fz = 1.92 + fi * 0.64
        add_torus_ring(bm_flux, (0.0, 0.0, fz), 1.92, 0.065, major_segs=32, minor_segs=8)

    # 2 Heavy dark gunmetal horizontal stabilizer rings inside the rib cage
    for sz in (2.56, 3.84):
        add_hollow_ring(bm_dark, sz - 0.11, sz + 0.11, 2.02, 2.58, segs=32, bevel=0.022)
        add_hollow_ring(bm_steel, sz - 0.045, sz + 0.045, 2.54, 2.66, segs=32, bevel=0.012)

    # 16 radial beveled vertical containment ribs/slats (Z = 1.60 .. 4.80 m)
    for ri in range(16):
        a = (2.0 * math.pi * ri) / 16.0
        m_r = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        # Sculpted fin profile in local XZ: inner edge facing plasma, tapered outer spine, top/bottom anchor feet
        fin_pts = [
            (2.08, 1.58),
            (2.96, 1.58),
            (2.96, 1.86),
            (2.78, 1.98),
            (2.78, 4.42),
            (2.96, 4.54),
            (2.96, 4.82),
            (2.08, 4.82),
            (2.08, 4.52),
            (2.22, 4.38),
            (2.22, 2.02),
            (2.08, 1.88),
        ]
        add_extruded_profile(bm_dark, fin_pts, 0.19, m_r, bevel=0.022)
        # Beveled outer titanium armor spine cap on every rib
        cap_pts = [(2.74, 1.96), (2.88, 2.02), (2.88, 4.38), (2.74, 4.44)]
        add_extruded_profile(bm_hull, cap_pts, 0.13, m_r, bevel=0.014)
        # Bolted clamp block at mid-height of each fin
        add_beveled_box(bm_steel, (2.82, 0.0, 3.20), (0.20, 0.24, 0.34), bevel=0.018, matrix=m_r)

    # Upper containment ring capping lower plasma chamber (Z = 4.74 .. 5.14 m)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 4.82), 3.04, 3.04, 0.18, segs=32, bevel=0.02)
    add_beveled_prism(bm_hull, 4.86, 5.16, 3.36, 4.38, sides=8, angle_offset=oct_off, bevel=0.05)

    # ------------------------------------------------------------------
    # 3. Flared Stepped Octagonal Mid-Deck Maintenance Collar (Z = 5.10 .. 6.00 m, R = 6.20 m)
    # ------------------------------------------------------------------
    # Lower cantilevered sloped hull skirt (Z = 5.10 .. 5.58 m)
    add_beveled_prism(bm_dark, 5.10, 5.58, 4.35, 6.02, sides=8, angle_offset=oct_off, bevel=0.06)
    # Main thick octagonal platform rim (circumradius = 6.20 m, Z = 5.54 .. 5.94 m)
    add_beveled_prism(bm_hull, 5.54, 5.94, 6.18, 6.20, sides=8, angle_offset=oct_off, bevel=0.055)
    # Recessed grated walkway deck top surface (Z = 5.93 .. 5.97 m)
    add_beveled_prism(bm_grate, 5.91, 5.96, 5.96, 5.96, sides=8, angle_offset=oct_off, bevel=0.015)
    # Raised perimeter bevel lip collar (Z = 5.93 .. 6.02 m)
    add_hollow_ring(bm_dark, 5.92, 6.02, 5.88, 6.20, segs=8, bevel=0.018, angle_offset=oct_off)

    # 16 Heavy radial cantilevered underside structural gusset ribs carrying the 6.2 m gallery!
    for gi in range(16):
        a = (2.0 * math.pi * gi) / 16.0
        # Compute radius to octagon edge at this angle so gussets terminate cleanly flush with rim
        rel_a = ((a - oct_off) % (math.pi / 4.0)) - (math.pi / 8.0)
        r_oct = 6.08 * math.cos(math.pi / 8.0) / max(0.7, math.cos(rel_a))
        m_g = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        gusset_pts = [
            (3.22, 4.86),
            (3.52, 4.86),
            (r_oct, 5.56),
            (r_oct, 5.86),
            (4.10, 5.86),
            (3.22, 5.18),
        ]
        add_extruded_profile(bm_dark, gusset_pts, 0.24, m_g, bevel=0.024)
        # Machined steel lower diagonal flange plate on gusset
        fl_pts = [(3.44, 4.84), (3.58, 4.84), (r_oct - 0.06, 5.54), (r_oct - 0.20, 5.54)]
        add_extruded_profile(bm_steel, fl_pts, 0.30, m_g, bevel=0.015)

    # Perimeter fascia panels, nav lights & diagonal-only safety stanchions (cardinal +/-X, +/-Y left clear for catwalk bridges!)
    apothem_deck = 6.20 * math.cos(math.pi / 8.0)  # 5.728 m
    for i in range(8):
        ang_face = i * (math.pi / 4.0)
        m_f = Euler((0.0, 0.0, ang_face), "XYZ").to_matrix().to_4x4()
        # Recessed fascia panel + glowing edge guide strip on outer vertical rim
        add_beveled_box(bm_dark, (apothem_deck - 0.02, 0.0, 5.74), (0.14, 3.60, 0.26), bevel=0.015, matrix=m_f)
        add_beveled_box(bm_cyan if i % 2 == 0 else bm_amber, (apothem_deck + 0.04, 0.0, 5.74), (0.04, 2.10, 0.06), bevel=0.008, matrix=m_f)
        # Corner bumper blocks at each vertex
        ang_c = oct_off + i * (math.pi / 4.0)
        m_c = Euler((0.0, 0.0, ang_c), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_steel, (6.10, 0.0, 5.76), (0.28, 0.42, 0.42), bevel=0.025, matrix=m_c)

        # Industrial safety handrail along the 4 diagonal faces (i = 1, 3, 5, 7), leaving cardinal bridge landings open!
        if i % 2 == 1:
            rail_r = apothem_deck - 0.14
            for ry in (-1.65, -0.55, 0.55, 1.65):
                add_beveled_box(bm_dark, (rail_r, ry, 6.46), (0.08, 0.08, 0.96), bevel=0.01, matrix=m_f)
            add_beveled_box(bm_steel, (rail_r, 0.0, 6.94), (0.09, 3.60, 0.07), bevel=0.012, matrix=m_f)
            add_beveled_box(bm_dark, (rail_r, 0.0, 6.46), (0.06, 3.55, 0.05), bevel=0.008, matrix=m_f)

    # Mid-deck central stepped octagonal armor jacket rising to upper plasma chamber (Z = 5.96 .. 7.42 m)
    add_beveled_prism(bm_hull, 5.94, 7.26, 3.92, 3.24, sides=8, angle_offset=oct_off, bevel=0.06)
    add_beveled_prism(bm_crim, 6.50, 6.74, 3.74, 3.62, sides=8, angle_offset=oct_off, bevel=0.02)
    add_beveled_prism(bm_steel, 7.22, 7.38, 3.44, 3.36, sides=8, angle_offset=oct_off, bevel=0.025)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 7.40), 2.94, 2.94, 0.14, segs=32, bevel=0.02)
    for i in range(8):
        ang_c = oct_off + i * (math.pi / 4.0)
        m_c = Euler((0.0, 0.0, ang_c), "XYZ").to_matrix().to_4x4()
        b_pts = [(3.45, 5.96), (4.06, 5.96), (3.52, 7.36), (3.12, 7.36)]
        add_extruded_profile(bm_dark, b_pts, 0.42, m_c, bevel=0.03)
        # Side louver grates on mid-deck collar faces
        ang_f = i * (math.pi / 4.0)
        m_f = Euler((0.0, 0.0, ang_f), "XYZ").to_matrix().to_4x4()
        m_bay = m_f @ Matrix.Translation(Vector((3.34, 0.0, 6.62))) @ Euler((0.0, -0.46, 0.0), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_dark, (0.0, 0.0, 0.0), (0.14, 1.32, 0.72), bevel=0.018, matrix=m_bay)
        for li in range(4):
            add_beveled_box(bm_steel, (0.04, 0.0, -0.22 + li * 0.145), (0.10, 1.18, 0.04), bevel=0.0, rot_euler=(0.0, 0.32, 0.0), matrix=m_bay)

    # ------------------------------------------------------------------
    # 4. Upper Glowing Cyan-Blue Cherenkov Plasma Core Chamber (Z = 7.40 .. 11.20 m)
    # ------------------------------------------------------------------
    add_cylinder_uv(bm_plasma, (0.0, 0.0, 9.30), 1.78, 3.76, segs=32, v_repeat=1.8)
    for fi in range(6):
        fz = 7.72 + fi * 0.63
        add_torus_ring(bm_flux, (0.0, 0.0, fz), 1.86, 0.062, major_segs=32, minor_segs=8)

    for sz in (8.36, 9.30, 10.24):
        add_hollow_ring(bm_dark, sz - 0.10, sz + 0.10, 1.96, 2.52, segs=32, bevel=0.02)
        add_hollow_ring(bm_steel, sz - 0.04, sz + 0.04, 2.48, 2.60, segs=32, bevel=0.012)

    # 16 radial beveled vertical containment ribs/slats (Z = 7.40 .. 11.20 m)
    for ri in range(16):
        a = (2.0 * math.pi * ri) / 16.0
        m_r = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        fin_pts = [
            (2.02, 7.38),
            (2.90, 7.38),
            (2.90, 7.68),
            (2.72, 7.82),
            (2.72, 10.78),
            (2.90, 10.92),
            (2.90, 11.22),
            (2.02, 11.22),
            (2.02, 10.90),
            (2.16, 10.76),
            (2.16, 7.84),
            (2.02, 7.70),
        ]
        add_extruded_profile(bm_dark, fin_pts, 0.185, m_r, bevel=0.022)
        cap_pts = [(2.68, 7.80), (2.82, 7.86), (2.82, 10.74), (2.68, 10.80)]
        add_extruded_profile(bm_hull, cap_pts, 0.125, m_r, bevel=0.014)
        for cz in (8.65, 9.95):
            add_beveled_box(bm_steel, (2.76, 0.0, cz), (0.19, 0.23, 0.28), bevel=0.016, matrix=m_r)

    # ------------------------------------------------------------------
    # 5. Upper Armored Turbine Dome & Fluted Housing (Z = 11.20 .. 18.50 m)
    # ------------------------------------------------------------------
    # Flared expansion collar matching the iconic massive upper drum in the concept sheet
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 11.24), 2.98, 2.98, 0.18, segs=32, bevel=0.02)
    add_beveled_prism(bm_steel, 11.26, 11.48, 3.24, 3.46, sides=8, angle_offset=oct_off, bevel=0.03)
    add_beveled_prism(bm_hull, 11.44, 12.28, 3.40, 4.46, sides=8, angle_offset=oct_off, bevel=0.07)

    # Core octagonal turbine drum body (Z = 12.24 .. 16.45 m)
    add_beveled_prism(bm_dark, 12.24, 16.42, 4.18, 3.92, sides=8, angle_offset=oct_off, bevel=0.06)
    # Horizontal armored clamping collar bands around turbine drum
    for bz, br in ((12.36, 4.44), (14.28, 4.30), (16.24, 4.18)):
        add_beveled_prism(bm_steel, bz - 0.16, bz + 0.16, br, br, sides=8, angle_offset=oct_off, bevel=0.03)
    # Bold Republic Naval Crimson naval band around upper turbine housing
    add_beveled_prism(bm_crim, 14.52, 14.92, 4.24, 4.20, sides=8, angle_offset=oct_off, bevel=0.025)

    # 8 Monumental fluted armored buttress shells + recessed vertical louver bays around turbine drum
    for i in range(8):
        ang_c = oct_off + i * (math.pi / 4.0)
        m_c = Euler((0.0, 0.0, ang_c), "XYZ").to_matrix().to_4x4()
        shell_pts = [
            (3.38, 11.48),
            (3.72, 11.48),
            (4.66, 12.38),
            (4.62, 16.24),
            (4.22, 16.68),
            (3.82, 16.68),
            (3.82, 12.30),
        ]
        add_extruded_profile(bm_hull, shell_pts, 0.78, m_c, bevel=0.05)
        # Inner dark chamfered armor spine groove on each corner buttress
        rib_pts = [(4.56, 12.50), (4.74, 12.64), (4.70, 16.12), (4.52, 16.22)]
        add_extruded_profile(bm_dark, rib_pts, 0.28, m_c, bevel=0.022)

        # Flat octagonal face recessed turbine exhaust louver stacks + glowing vertical energy slits
        ang_f = i * (math.pi / 4.0)
        m_f = Euler((0.0, 0.0, ang_f), "XYZ").to_matrix().to_4x4()
        face_r = 3.84
        # Upper and lower louver bays on each face
        for bay_z in (13.30, 15.48):
            add_beveled_box(bm_dark, (face_r, 0.0, bay_z), (0.28, 1.88, 1.32), bevel=0.03, matrix=m_f)
            for li in range(6):
                lz = bay_z - 0.50 + li * 0.20
                add_beveled_box(bm_hull, (face_r + 0.09, 0.0, lz), (0.16, 1.66, 0.07), bevel=0.0, rot_euler=(0.0, 0.34, 0.0), matrix=m_f)
        # Vertical glowing cyan thermal monitor slits flanking the bays
        for sy in (-1.04, 1.04):
            add_beveled_box(bm_cyan, (face_r + 0.06, sy, 14.32), (0.06, 0.075, 2.80), bevel=0.01, matrix=m_f)

    # Upper Stepped Pressure Turbine Dome & Crown Manifold (Z = 16.40 .. 18.50 m)
    add_beveled_prism(bm_hull, 16.38, 17.28, 3.96, 3.16, sides=8, angle_offset=oct_off, bevel=0.07)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 17.52), 2.86, 2.38, 0.58, segs=32, bevel=0.03)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 17.96), 2.26, 1.98, 0.36, segs=32, bevel=0.025)
    add_beveled_cylinder(bm_hull, (0.0, 0.0, 18.28), 1.68, 1.48, 0.44, segs=32, bevel=0.03)
    # 16 radial turbine crown exhaust vanes around dome shoulder
    for vi in range(16):
        a = (2.0 * math.pi * vi) / 16.0
        m_v = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        vane_pts = [(1.80, 17.16), (3.32, 16.66), (3.24, 17.18), (1.96, 18.06), (1.76, 18.06)]
        add_extruded_profile(bm_dark, vane_pts, 0.14, m_v, bevel=0.016)
    # Crown glowing cyan containment beacon ring + central axial coupler hex bolts
    add_torus_ring(bm_cyan, (0.0, 0.0, 18.14), 1.72, 0.055, major_segs=32, minor_segs=10)
    for bi in range(12):
        a = (2.0 * math.pi * bi) / 12.0
        add_beveled_cylinder(bm_steel, (math.cos(a) * 1.24, math.sin(a) * 1.24, 18.47), 0.068, 0.062, 0.08, segs=6, bevel=0.0)

    # ------------------------------------------------------------------
    # 6. 8 Heavy Bolted Vertical Coolant Manifolds Running Top-to-Bottom (Z = 0.18 .. 17.75 m)
    # ------------------------------------------------------------------
    # Positioned symmetrically along the 8 octagonal facets slightly offset to frame the plasma chambers!
    for i in range(8):
        ang = oct_off + i * (math.pi / 4.0) + 0.135  # hugged neatly beside each buttress rib
        ca, sa = math.cos(ang), math.sin(ang)
        # Main heavy coolant manifold path (contouring around pedestal, plasma cages, mid-deck & turbine drum)
        raw_pts = [
            (ca * 3.85, sa * 3.85, 0.16),
            (ca * 3.85, sa * 3.85, 1.32),
            (ca * 3.24, sa * 3.24, 1.82),
            (ca * 3.24, sa * 3.24, 11.34),
            (ca * 4.46, sa * 4.46, 12.26),
            (ca * 4.46, sa * 4.46, 16.22),
            (ca * 3.18, sa * 3.18, 17.36),
            (ca * 2.48, sa * 2.48, 17.64),
        ]
        smooth_pts = make_smooth_elbow_pts(raw_pts, corner_r=0.34, arc_steps=2)
        add_lofted_pipe(bm_dark, smooth_pts, radius=0.20, segs=24, cap_ends=True)

        # Parallel secondary auxiliary pressurized hydraulic pipe (clean 24-seg vertical contour)
        ang2 = oct_off + i * (math.pi / 4.0) - 0.135
        ca2, sa2 = math.cos(ang2), math.sin(ang2)
        raw_pts2 = [(ca2 * (math.hypot(x, y) - 0.04), sa2 * (math.hypot(x, y) - 0.04), z) for (x, y, z) in raw_pts]
        smooth_pts2 = make_smooth_elbow_pts(raw_pts2, corner_r=0.28, arc_steps=2)
        add_lofted_pipe(bm_steel, smooth_pts2, radius=0.095, segs=24, cap_ends=True)

        # Machined bolted flange collar rings along every vertical run of each coolant manifold!
        flange_stations = [
            (3.85, 0.72),
            (3.24, 2.40), (3.24, 4.15),
            (3.24, 6.20),
            (3.24, 8.35), (3.24, 10.35),
            (4.46, 13.10), (4.46, 15.45),
        ]
        m_ang = Euler((0.0, 0.0, ang), "XYZ").to_matrix().to_4x4()
        m_ang2 = Euler((0.0, 0.0, ang2), "XYZ").to_matrix().to_4x4()
        for fr, fz in flange_stations:
            # Machined steel bolted flange collar on primary manifold (24-seg)
            add_beveled_cylinder(bm_steel, (ca * fr, sa * fr, fz), 0.285, 0.285, 0.14, segs=24, bevel=0.015)
            # 4 crisp hex bolt heads around each flange ring
            for bi in range(4):
                ba = (2.0 * math.pi * bi) / 4.0 + ang
                bx = ca * fr + math.cos(ba) * 0.242
                by = sa * fr + math.sin(ba) * 0.242
                add_beveled_cylinder(bm_dark, (bx, by, fz + 0.082), 0.030, 0.030, 0.036, segs=6, bevel=0.0)
            # Structural wall clamp anchor tying pipe cleanly into reactor hull
            add_beveled_box(bm_dark, (fr - 0.26, 0.0, fz), (0.34, 0.20, 0.14), bevel=0.0, matrix=m_ang)
            # Collar on secondary auxiliary pipe
            add_beveled_cylinder(bm_dark, (ca2 * (fr - 0.04), sa2 * (fr - 0.04), fz), 0.145, 0.145, 0.10, segs=24, bevel=0.0)
            add_beveled_box(bm_dark, (fr - 0.24, 0.0, fz), (0.28, 0.14, 0.10), bevel=0.0, matrix=m_ang2)

    objs = [
        finalize_bm("Hyperdrive_Hull", bm_hull, mat_hull, box_uv=True, uv_scale=0.35),
        finalize_bm("Hyperdrive_DarkMachinery", bm_dark, mat_dark, box_uv=True, uv_scale=0.45),
        finalize_bm("Hyperdrive_MachinedSteel", bm_steel, mat_steel, box_uv=True, uv_scale=0.60),
        finalize_bm("Hyperdrive_CrimsonTrim", bm_crim, mat_crimson, box_uv=True, uv_scale=0.45),
        finalize_bm("Hyperdrive_DeckGrating", bm_grate, mat_grate, box_uv=True, uv_scale=0.65),
        finalize_bm("Hyperdrive_PlasmaCore", bm_plasma, mat_plasma, box_uv=False, edge_split_deg=None),
        finalize_bm("Hyperdrive_FluxCoils", bm_flux, mat_flux, box_uv=True, uv_scale=0.8, edge_split_deg=None),
        finalize_bm("Hyperdrive_NavCyan", bm_cyan, mat_nav_cyan, box_uv=True, uv_scale=1.0),
        finalize_bm("Hyperdrive_NavAmber", bm_amber, mat_nav_amber, box_uv=True, uv_scale=1.0),
    ]

    ground_and_center(objs, exact_height=18.50)
    return export_glb(objs, PROPS_DIR / "venator_hyperdrive_core.glb", max_mb=5.0)


# ---------------------------------------------------------------------------
# PROP 2: Venator Medical Bacta Pod (3.20 m tall, 1.50 x 1.50 m)
# ---------------------------------------------------------------------------
def build_venator_medical_pod(tex: dict[str, str]) -> dict:
    """Clone Wars S7 Venator Medbay Bacta Tank & Surgical Pod."""
    clear_scene()

    mat_steel = make_pbr_mat(
        "MedPod_BrushedSteel",
        tex["steel_bc"], tex["steel_orm"], tex["steel_n"],
        base_color=(0.94, 0.96, 0.99, 1.0), normal_strength=0.85,
    )
    mat_dark = make_pbr_mat(
        "MedPod_DarkSteel",
        tex["dark_bc"], tex["dark_orm"], tex["dark_n"],
        base_color=(0.95, 0.97, 1.0, 1.0), normal_strength=0.85,
    )
    mat_crimson = make_pbr_mat(
        "MedPod_RepublicCrimson",
        tex["crimson_bc"], tex["crimson_orm"], tex["crimson_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.75,
    )
    mat_teal = make_pbr_mat(
        "MedPod_MedicalTeal",
        tex["teal_bc"], tex["teal_orm"], tex["steel_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.65,
    )
    mat_glass = make_pbr_mat(
        "MedPod_BactaGlass",
        None, None, None,
        base_color=(0.32, 0.88, 0.94, 1.0),
        metallic=0.05, roughness=0.05, coat=1.0, coat_roughness=0.02,
        alpha=0.16, ior=1.48,
    )
    mat_bacta = make_pbr_mat(
        "MedPod_BactaFluid",
        tex["bacta_emi"], None, None, emi_path=tex["bacta_emi"],
        base_color=(0.06, 0.68, 0.78, 1.0),
        metallic=0.0, roughness=0.12,
        emi_strength=1.95, alpha=0.24, ior=1.34,
    )
    mat_bubbles = make_pbr_mat(
        "MedPod_MicroBubbles",
        None, None, None,
        base_color=(0.72, 0.98, 1.0, 1.0),
        metallic=0.0, roughness=0.05,
        emi_color=(0.45, 0.95, 1.0, 1.0), emi_strength=3.6,
    )
    mat_screen = make_pbr_mat(
        "MedPod_VitalsScreen",
        tex["medbay_screen"], None, None, emi_path=tex["medbay_screen"],
        base_color=(0.08, 0.16, 0.20, 1.0), metallic=0.04, roughness=0.14,
        coat=0.35, coat_roughness=0.06, emi_strength=3.4,
    )
    mat_keypad = make_pbr_mat(
        "MedPod_Keypad",
        tex["keypad_bc"], None, tex["keypad_n"], emi_path=tex["keypad_emi"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.25, roughness=0.32,
        emi_strength=2.6,
    )
    mat_led_green = make_pbr_mat(
        "MedPod_StatusGreen",
        None, None, None,
        base_color=(0.24, 0.98, 0.56, 1.0), roughness=0.12,
        emi_color=(0.20, 1.0, 0.55, 1.0), emi_strength=6.5,
    )
    mat_led_amber = make_pbr_mat(
        "MedPod_StatusAmber",
        None, None, None,
        base_color=(1.0, 0.72, 0.18, 1.0), roughness=0.12,
        emi_color=(1.0, 0.64, 0.14, 1.0), emi_strength=6.5,
    )
    mat_led_cyan = make_pbr_mat(
        "MedPod_StatusCyan",
        None, None, None,
        base_color=(0.30, 0.94, 1.0, 1.0), roughness=0.12,
        emi_color=(0.26, 0.92, 1.0, 1.0), emi_strength=6.5,
    )

    bm_steel = bmesh.new()
    bm_dark = bmesh.new()
    bm_crim = bmesh.new()
    bm_teal = bmesh.new()
    bm_glass = bmesh.new()
    bm_bacta = bmesh.new()
    bm_bub = bmesh.new()
    bm_scr = bmesh.new()
    bm_key = bmesh.new()
    bm_led_g = bmesh.new()
    bm_led_a = bmesh.new()
    bm_led_c = bmesh.new()

    oct_off = math.pi / 8.0

    # ------------------------------------------------------------------
    # 1. Octagonal Beveled Brushed-Steel Base Plinth (Z = 0.00 .. 0.64 m)
    # ------------------------------------------------------------------
    add_beveled_prism(bm_dark, 0.00, 0.08, 0.72, 0.70, sides=8, angle_offset=oct_off, bevel=0.015)
    add_beveled_prism(bm_steel, 0.07, 0.52, 0.67, 0.61, sides=8, angle_offset=oct_off, bevel=0.025)
    # Inlaid Republic crimson & medical teal trim belts around the octagonal plinth
    add_beveled_prism(bm_crim, 0.16, 0.22, 0.665, 0.658, sides=8, angle_offset=oct_off, bevel=0.008)
    add_beveled_prism(bm_teal, 0.36, 0.43, 0.640, 0.630, sides=8, angle_offset=oct_off, bevel=0.008)
    # Upper stepped circular seating collar & bolted gasket flange (32-seg)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.56), 0.55, 0.53, 0.10, segs=32, bevel=0.012)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 0.61), 0.50, 0.48, 0.08, segs=32, bevel=0.010)
    # Internal patient step grate & bottom aqua diffuser light ring
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.66), 0.38, 0.36, 0.06, segs=32, bevel=0.008)
    add_torus_ring(bm_led_c, (0.0, 0.0, 0.645), 0.405, 0.020, major_segs=32, minor_segs=16)

    # Plinth corner anchor pads, bolts, side cooling louvers & curved bacta pump hoses
    for i in range(8):
        ang_c = oct_off + i * (math.pi / 4.0)
        m_c = Euler((0.0, 0.0, ang_c), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_dark, (0.66, 0.0, 0.06), (0.14, 0.14, 0.12), bevel=0.012, matrix=m_c)
        add_beveled_box(bm_steel, (0.62, 0.0, 0.30), (0.08, 0.10, 0.40), bevel=0.010, matrix=m_c)
    for bi in range(16):
        a = (2.0 * math.pi * bi) / 16.0
        add_beveled_cylinder(bm_steel, (math.cos(a) * 0.505, math.sin(a) * 0.505, 0.63), 0.014, 0.014, 0.03, segs=24, bevel=0.002)
    # Side and rear recessed louvers on plinth
    for ang_f in (0.0, math.pi * 0.5, math.pi):
        m_f = Euler((0.0, 0.0, ang_f), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_dark, (0.59, 0.0, 0.29), (0.05, 0.30, 0.18), bevel=0.006, matrix=m_f)
        for li in range(4):
            add_beveled_box(bm_steel, (0.605, 0.0, 0.23 + li * 0.04), (0.03, 0.26, 0.014), bevel=0.003, rot_euler=(0.0, 0.3, 0.0), matrix=m_f)

    # Rear vertical life-support umbilical column & twin curved pressure pipes
    add_beveled_box(bm_steel, (0.0, 0.56, 1.56), (0.28, 0.18, 2.24), bevel=0.022)
    add_beveled_box(bm_dark, (0.0, 0.52, 1.56), (0.20, 0.12, 2.04), bevel=0.015)
    add_beveled_box(bm_crim, (0.0, 0.65, 1.56), (0.12, 0.04, 1.72), bevel=0.008)
    for sx in (-1.0, 1.0):
        # Twin rear-flank compression rods with machined clamping rings
        rod_x, rod_y = sx * 0.36, 0.36
        add_beveled_cylinder(bm_steel, (rod_x, rod_y, 1.56), 0.026, 0.026, 1.94, segs=24, bevel=0.004)
        for cz in (1.05, 1.58, 2.10):
            add_beveled_cylinder(bm_dark, (rod_x, rod_y, cz), 0.046, 0.046, 0.075, segs=24, bevel=0.006)
        # Curved rear coolant hose running from plinth to upper dome
        hose_pts = make_smooth_elbow_pts(
            [(sx * 0.20, 0.60, 0.36), (sx * 0.22, 0.69, 0.60), (sx * 0.22, 0.69, 2.52), (sx * 0.18, 0.50, 2.86)],
            corner_r=0.14, arc_steps=5,
        )
        add_lofted_pipe(bm_dark, hose_pts, radius=0.036, segs=24, corrugate_amp=0.004, corrugate_freq=34.0)

    # ------------------------------------------------------------------
    # 2. Translucent Aqua-Cyan Bacta Glass Cylinder (32-seg, Z = 0.62 .. 2.52 m)
    # ------------------------------------------------------------------
    add_cylinder_uv(bm_glass, (0.0, 0.0, 1.57), 0.455, 1.90, segs=32, v_repeat=1.0, cap_ends=False)
    # Delicate machined top & bottom steel glass-seal rings
    add_hollow_ring(bm_steel, 0.63, 0.69, 0.445, 0.478, segs=32, bevel=0.006)
    add_hollow_ring(bm_steel, 2.45, 2.51, 0.445, 0.478, segs=32, bevel=0.006)

    # ------------------------------------------------------------------
    # 3. Glowing Aqua Internal Fluid Column + Suspended Micro-Bubbles + Respirator Rig
    # ------------------------------------------------------------------
    add_cylinder_uv(bm_bacta, (0.0, 0.0, 1.55), 0.415, 1.80, segs=32, v_repeat=1.2, cap_ends=True)

    # Suspended micro-bubble rings & organic helical bubble streams rising from floor diffuser (24-seg spheres!)
    for ring_idx, rz in enumerate((0.86, 1.22, 1.58, 1.98, 2.28)):
        n_b = 7 + (ring_idx % 2)
        for bi in range(n_b):
            a = (2.0 * math.pi * bi) / n_b + ring_idx * 0.55
            rad_xy = 0.20 + 0.14 * ((bi * 7 + ring_idx * 3) % 5) / 4.0
            z_jit = rz + (((bi * 13 + ring_idx * 5) % 9) - 4) * 0.030
            b_r = 0.008 + ((bi * 11 + ring_idx * 7) % 4) * 0.0042
            add_uv_sphere(
                bm_bub,
                (math.cos(a) * rad_xy, math.sin(a) * rad_xy, z_jit),
                radius=b_r, segs=24, rings=8,
            )

    # Internal Respirator Feed Tube, Dorsal Support Spine & Contoured Republic Rebreather Mask Rig
    resp_pts = make_smooth_elbow_pts(
        [(0.0, 0.14, 2.48), (0.0, 0.14, 2.18), (0.0, -0.04, 1.98), (0.0, -0.08, 1.82)],
        corner_r=0.08, arc_steps=5,
    )
    add_lofted_pipe(bm_dark, resp_pts, radius=0.032, segs=24, corrugate_amp=0.005, corrugate_freq=18.0)
    # Sculpted contoured Republic rebreather mask + twin machined oxygen regulator canisters + glowing LED
    add_beveled_box(bm_steel, (0.0, -0.10, 1.78), (0.16, 0.12, 0.14), bevel=0.024)
    add_beveled_box(bm_dark, (0.0, -0.16, 1.78), (0.11, 0.04, 0.09), bevel=0.010)
    add_beveled_box(bm_led_c, (0.0, -0.18, 1.80), (0.06, 0.018, 0.024), bevel=0.004)
    # Internal vertical dorsal immersion harness column & circular chest stabilization hoop
    add_beveled_box(bm_dark, (0.0, 0.24, 1.56), (0.10, 0.06, 1.72), bevel=0.012)
    add_torus_ring(bm_steel, (0.0, 0.06, 1.52), 0.22, 0.016, major_segs=24, minor_segs=10)
    for sx in (-1.0, 1.0):
        add_beveled_cylinder(bm_steel, (sx * 0.10, -0.09, 1.77), 0.032, 0.026, 0.13, segs=24, bevel=0.004, rot_euler=(0.0, sx * 0.42, 0.0))
        # Twin bio-sensor umbilical hoses curving cleanly inside the bacta chamber
        lead_pts = make_smooth_elbow_pts(
            [(sx * 0.15, 0.18, 2.48), (sx * 0.24, 0.12, 1.95), (sx * 0.20, 0.06, 1.42), (sx * 0.15, 0.14, 0.72)],
            corner_r=0.10, arc_steps=4,
        )
        add_lofted_pipe(bm_dark, lead_pts, radius=0.014, segs=24)

    # ------------------------------------------------------------------
    # 4. Ribbed Upper Cap Collar with Status LEDs & Life-Support Crown (Z = 2.50 .. 3.20 m)
    # ------------------------------------------------------------------
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 2.56), 0.52, 0.55, 0.12, segs=32, bevel=0.012)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 2.68), 0.56, 0.52, 0.16, segs=32, bevel=0.016)
    add_beveled_cylinder(bm_teal, (0.0, 0.0, 2.64), 0.568, 0.560, 0.042, segs=32, bevel=0.005)
    add_beveled_cylinder(bm_crim, (0.0, 0.0, 2.71), 0.552, 0.542, 0.032, segs=32, bevel=0.004)

    # 12 radial beveled cooling ribs around the upper cap collar
    for ri in range(12):
        a = (2.0 * math.pi * ri) / 12.0
        m_r = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        rib_pts = [(0.44, 2.50), (0.60, 2.52), (0.60, 2.74), (0.48, 2.84), (0.36, 2.84)]
        add_extruded_profile(bm_dark, rib_pts, 0.045, m_r, bevel=0.008)

    # 8 Crisp Status LEDs recessed in beveled bezels around upper cap (front & sides!)
    led_specs = [
        (-0.55, bm_led_g), (-0.30, bm_led_c), (-0.08, bm_led_g), (0.08, bm_led_c),
        (0.30, bm_led_a), (0.55, bm_led_g), (1.10, bm_led_c), (-1.10, bm_led_c),
    ]
    for off_ang, bm_led in led_specs:
        ang = -math.pi * 0.5 + off_ang  # centered around -Y front!
        m_l = Euler((0.0, 0.0, ang), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_dark, (0.555, 0.0, 2.65), (0.055, 0.068, 0.042), bevel=0.006, matrix=m_l)
        add_beveled_box(bm_led, (0.578, 0.0, 2.65), (0.022, 0.044, 0.022), bevel=0.004, matrix=m_l)

    # Upper octagonal/circular life-support pump dome & ceiling coupler (Z = 2.76 .. 3.20 m)
    add_beveled_prism(bm_steel, 2.76, 3.04, 0.49, 0.38, sides=8, angle_offset=oct_off, bevel=0.022)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 3.12), 0.34, 0.31, 0.16, segs=32, bevel=0.015)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 3.18), 0.24, 0.24, 0.04, segs=32, bevel=0.005)
    # Top arched oxygen return manifolds
    for sx in (-1.0, 1.0):
        arch_pts = make_smooth_elbow_pts(
            [(sx * 0.42, 0.0, 2.74), (sx * 0.48, 0.0, 3.02), (sx * 0.26, 0.0, 3.10)],
            corner_r=0.09, arc_steps=5,
        )
        add_lofted_pipe(bm_steel, arch_pts, radius=0.032, segs=24)
        add_beveled_cylinder(bm_dark, (sx * 0.42, 0.0, 2.76), 0.052, 0.052, 0.06, segs=24, bevel=0.006)

    # ------------------------------------------------------------------
    # 5. Twin Articulated Side Diagnostic & Surgical Clamp Arms (+/-X sides, compact 1.50 m footprint)
    # ------------------------------------------------------------------
    for sx in (-1.0, 1.0):
        # Heavy rotating shoulder pedestal bracket mounted on side of plinth + upper guide rail
        add_beveled_box(bm_dark, (sx * 0.58, 0.0, 0.44), (0.14, 0.22, 0.28), bevel=0.015)
        add_beveled_cylinder(bm_steel, (sx * 0.60, 0.0, 0.56), 0.068, 0.068, 0.12, segs=24, bevel=0.008)
        # Vertical articulated rail strut + servo joint at mid-height
        add_beveled_box(bm_steel, (sx * 0.60, 0.04, 1.24), (0.072, 0.105, 1.32), bevel=0.012)
        add_beveled_box(bm_dark, (sx * 0.60, 0.04, 1.24), (0.092, 0.048, 1.12), bevel=0.008)
        # Servo knuckle housing at Z = 1.88 m
        add_beveled_cylinder(bm_dark, (sx * 0.60, 0.02, 1.88), 0.074, 0.074, 0.13, segs=24, bevel=0.010, rot_euler=(math.pi * 0.5, 0.0, 0.0))
        add_beveled_cylinder(bm_teal, (sx * 0.60, -0.052, 1.88), 0.046, 0.046, 0.03, segs=24, bevel=0.004, rot_euler=(math.pi * 0.5, 0.0, 0.0))

        # Articulated upper forearm boom angling gently forward & inward toward the tank!
        m_arm1 = (
            Matrix.Translation(Vector((sx * 0.59, -0.05, 1.94)))
            @ Euler((0.28, -sx * 0.34, sx * 0.22), "XYZ").to_matrix().to_4x4()
        )
        add_beveled_box(bm_steel, (0.0, -0.14, 0.06), (0.068, 0.34, 0.075), bevel=0.010, matrix=m_arm1)
        # Hydraulic actuator piston beside boom
        add_beveled_cylinder(bm_dark, (sx * 0.03, -0.14, 0.11), 0.018, 0.018, 0.28, segs=24, bevel=0.003, rot_euler=(math.pi * 0.5, 0.0, 0.0), matrix=m_arm1)
        # Elbow knuckle
        add_beveled_cylinder(bm_dark, (0.0, -0.32, 0.06), 0.048, 0.048, 0.09, segs=24, bevel=0.006, rot_euler=(0.0, math.pi * 0.5, 0.0), matrix=m_arm1)

        if sx < 0.0:
            # Left Arm: Bio-Diagnostic Optical Scanner Head + glowing cyan laser emitter
            m_head = m_arm1 @ Matrix.Translation(Vector((0.04, -0.38, 0.03))) @ Euler((0.0, 0.0, -0.65), "XYZ").to_matrix().to_4x4()
            add_beveled_box(bm_steel, (0.0, 0.0, 0.0), (0.14, 0.16, 0.11), bevel=0.016, matrix=m_head)
            add_beveled_cylinder(bm_dark, (0.08, 0.0, 0.0), 0.044, 0.036, 0.06, segs=24, bevel=0.005, rot_euler=(0.0, math.pi * 0.5, 0.0), matrix=m_head)
            add_beveled_cylinder(bm_led_c, (0.112, 0.0, 0.0), 0.028, 0.028, 0.018, segs=24, bevel=0.003, rot_euler=(0.0, math.pi * 0.5, 0.0), matrix=m_head)
            add_beveled_box(bm_crim, (0.0, -0.075, 0.03), (0.10, 0.025, 0.025), bevel=0.004, matrix=m_head)
        else:
            # Right Arm: Dual-Jaw Surgical Clamp & Glowing Serum Injector Manifold
            m_head = m_arm1 @ Matrix.Translation(Vector((-0.04, -0.38, 0.03))) @ Euler((0.0, 0.0, 0.65), "XYZ").to_matrix().to_4x4()
            add_beveled_box(bm_steel, (0.0, 0.0, 0.0), (0.13, 0.15, 0.11), bevel=0.014, matrix=m_head)
            # Twin articulated surgical clamp fingers
            for sz in (-0.042, 0.042):
                add_beveled_box(bm_dark, (-0.11, 0.0, sz), (0.12, 0.035, 0.024), bevel=0.005, rot_euler=(0.0, sz * 3.5, 0.0), matrix=m_head)
            # Glowing amber bacta-serum injector vial mounted on top of surgical wrist
            add_beveled_cylinder(bm_led_a, (0.0, 0.0, 0.095), 0.024, 0.024, 0.095, segs=24, bevel=0.004, matrix=m_head)
            add_beveled_cylinder(bm_steel, (0.0, 0.0, 0.145), 0.028, 0.028, 0.022, segs=24, bevel=0.003, matrix=m_head)

    # ------------------------------------------------------------------
    # 6. Angled Front Vitals Monitor Console (-Y front face)
    # ------------------------------------------------------------------
    # Cantilevered pedestal arm rising cleanly into the underside of the console housing
    arm_pts = make_smooth_elbow_pts(
        [(0.0, -0.54, 0.36), (0.0, -0.64, 0.44), (0.0, -0.64, 0.94), (0.0, -0.58, 1.05)],
        corner_r=0.06, arc_steps=4,
    )
    add_lofted_pipe(bm_dark, arm_pts, radius=0.048, segs=24)
    add_beveled_box(bm_steel, (0.0, -0.60, 0.36), (0.24, 0.14, 0.18), bevel=0.015)

    # Angled terminal housing tilted cleanly toward -Y medic (+0.66 rad around X tilts +Z top toward -Y!)
    m_con = Matrix.Translation(Vector((0.0, -0.62, 1.12))) @ Euler((0.66, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
    add_beveled_box(bm_steel, (0.0, 0.0, 0.0), (0.56, 0.42, 0.095), bevel=0.016, matrix=m_con)
    add_beveled_box(bm_dark, (0.0, 0.02, 0.024), (0.50, 0.36, 0.065), bevel=0.010, matrix=m_con)
    add_beveled_box(bm_teal, (0.0, 0.195, 0.03), (0.48, 0.03, 0.035), bevel=0.005, matrix=m_con)
    # Crisp glowing vitals monitor screen cleanly inset on upper console face
    add_uv_panel(bm_scr, 0.42, 0.21, 0.012, m_con @ Matrix.Translation(Vector((0.0, 0.055, 0.058))))
    # Backlit tactile keypad strip below screen
    add_uv_panel(bm_key, 0.42, 0.095, 0.014, m_con @ Matrix.Translation(Vector((0.0, -0.115, 0.056))))
    # Protective brushed-steel grab rails flanking the monitor console
    for sx in (-0.30, 0.30):
        add_beveled_box(bm_steel, (sx, 0.0, 0.03), (0.026, 0.38, 0.048), bevel=0.006, matrix=m_con)
    # Status LEDs beside screen
    add_beveled_box(bm_led_g, (-0.23, 0.14, 0.058), (0.022, 0.022, 0.012), bevel=0.003, matrix=m_con)
    add_beveled_box(bm_led_a, (-0.23, 0.10, 0.058), (0.022, 0.022, 0.012), bevel=0.003, matrix=m_con)

    objs = [
        finalize_bm("MedPod_BrushedSteel", bm_steel, mat_steel, box_uv=True, uv_scale=1.2),
        finalize_bm("MedPod_DarkSteel", bm_dark, mat_dark, box_uv=True, uv_scale=1.5),
        finalize_bm("MedPod_CrimsonTrim", bm_crim, mat_crimson, box_uv=True, uv_scale=1.6),
        finalize_bm("MedPod_TealTrim", bm_teal, mat_teal, box_uv=True, uv_scale=1.6),
        finalize_bm("MedPod_BactaFluid", bm_bacta, mat_bacta, box_uv=False, edge_split_deg=None),
        finalize_bm("MedPod_MicroBubbles", bm_bub, mat_bubbles, box_uv=True, uv_scale=4.0, edge_split_deg=None),
        finalize_bm("MedPod_BactaGlass", bm_glass, mat_glass, box_uv=False, edge_split_deg=None),
        finalize_bm("MedPod_VitalsScreen", bm_scr, mat_screen, box_uv=False, edge_split_deg=30.0),
        finalize_bm("MedPod_Keypad", bm_key, mat_keypad, box_uv=False, edge_split_deg=30.0),
        finalize_bm("MedPod_LEDGreen", bm_led_g, mat_led_green, box_uv=True, uv_scale=4.0),
        finalize_bm("MedPod_LEDAmber", bm_led_a, mat_led_amber, box_uv=True, uv_scale=4.0),
        finalize_bm("MedPod_LEDCyan", bm_led_c, mat_led_cyan, box_uv=True, uv_scale=4.0),
    ]

    ground_and_center(objs, exact_height=3.20)
    return export_glb(objs, PROPS_DIR / "venator_medical_pod.glb", max_mb=3.0)


# ---------------------------------------------------------------------------
# PROP 3: Venator Holo Bridge Table (H=1.08 m, W=2.80 m, D=2.20 m)
# ---------------------------------------------------------------------------
def build_venator_holo_bridge_table(tex: dict[str, str]) -> dict:
    """Republic Star Destroyer Fleet Command Tactical Holographic Table."""
    clear_scene()

    mat_hull = make_pbr_mat(
        "HoloTable_Durasteel",
        tex["durasteel_bc"], tex["durasteel_orm"], tex["durasteel_n"],
        base_color=(0.94, 0.96, 1.0, 1.0), normal_strength=0.95,
    )
    mat_dark = make_pbr_mat(
        "HoloTable_DarkGunmetal",
        tex["dark_bc"], tex["dark_orm"], tex["dark_n"],
        base_color=(0.92, 0.95, 1.0, 1.0), normal_strength=0.90,
    )
    mat_chrome = make_pbr_mat(
        "HoloTable_MachinedChrome",
        tex["steel_bc"], tex["steel_orm"], tex["steel_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.75, coat=0.4,
    )
    mat_brass = make_pbr_mat(
        "HoloTable_OpticsBrass",
        tex["brass_bc"], tex["brass_orm"], tex["brass_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.80,
    )
    mat_crimson = make_pbr_mat(
        "HoloTable_RepublicCrimson",
        tex["crimson_bc"], tex["crimson_orm"], tex["crimson_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.85,
    )
    mat_screen = make_pbr_mat(
        "HoloTable_TacticalScreen",
        tex["holo_screen"], None, None, emi_path=tex["holo_screen"],
        base_color=(0.08, 0.15, 0.22, 1.0), metallic=0.04, roughness=0.12,
        coat=0.40, coat_roughness=0.05, emi_strength=3.4,
    )
    mat_keypad = make_pbr_mat(
        "HoloTable_Keypad",
        tex["keypad_bc"], None, tex["keypad_n"], emi_path=tex["keypad_emi"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.25, roughness=0.30,
        emi_strength=2.5,
    )
    mat_emitter = make_pbr_mat(
        "HoloTable_CyanEmitter",
        None, None, None,
        base_color=(0.14, 0.86, 1.0, 1.0), metallic=0.05, roughness=0.08,
        emi_color=(0.12, 0.84, 1.0, 1.0), emi_strength=6.8,
    )
    mat_amber = make_pbr_mat(
        "HoloTable_AmberIndicator",
        None, None, None,
        base_color=(1.0, 0.68, 0.18, 1.0), roughness=0.14,
        emi_color=(1.0, 0.58, 0.14, 1.0), emi_strength=5.8,
    )
    mat_lens = make_pbr_mat(
        "HoloTable_OpticLens",
        None, None, None,
        base_color=(0.04, 0.24, 0.38, 1.0),
        metallic=0.08, roughness=0.03, coat=1.0, coat_roughness=0.02,
        emi_color=(0.06, 0.52, 0.78, 1.0), emi_strength=0.95,
        alpha=0.26, ior=1.54,
    )

    bm_hull = bmesh.new()
    bm_dark = bmesh.new()
    bm_chrome = bmesh.new()
    bm_brass = bmesh.new()
    bm_crim = bmesh.new()
    bm_scr = bmesh.new()
    bm_key = bmesh.new()
    bm_emi = bmesh.new()
    bm_amb = bmesh.new()
    bm_lens = bmesh.new()

    oct_off = math.pi / 8.0
    # Table aspect ratio: width 2.80 m (X), depth 2.20 m (Y) -> scale_xy = (1.40, 1.10) divided by cos(22.5°)
    # For an octagon with angle_offset = pi/8, max extent along X/Y is R * cos(pi/8) = R * 0.92388!
    inv_c = 1.0 / math.cos(oct_off)

    # ------------------------------------------------------------------
    # 1. Beveled Trapezoidal / Octagonal Gunmetal Durasteel Base (Z = 0.00 .. 0.78 m)
    # ------------------------------------------------------------------
    # Heavy chamfered floor foundation plinth
    add_beveled_prism(bm_dark, 0.00, 0.12, 1.0, 0.96, sides=8, angle_offset=oct_off, bevel=0.022, scale_xy=(1.14 * inv_c, 0.86 * inv_c))
    # Lower flared pedestal base tapering cleanly inward toward waist
    add_beveled_prism(bm_hull, 0.11, 0.34, 1.0, 0.90, sides=8, angle_offset=oct_off, bevel=0.03, scale_xy=(1.06 * inv_c, 0.79 * inv_c))
    # Recessed Republic Crimson Naval Trim Inset Band wrapping the waist!
    add_beveled_prism(bm_crim, 0.33, 0.46, 0.91, 0.93, sides=8, angle_offset=oct_off, bevel=0.015, scale_xy=(1.05 * inv_c, 0.78 * inv_c))
    # Upper & lower machined chrome bezel lips framing the crimson naval trim band
    add_beveled_prism(bm_chrome, 0.31, 0.345, 0.925, 0.925, sides=8, angle_offset=oct_off, bevel=0.008, scale_xy=(1.06 * inv_c, 0.79 * inv_c))
    add_beveled_prism(bm_chrome, 0.455, 0.49, 0.945, 0.945, sides=8, angle_offset=oct_off, bevel=0.008, scale_xy=(1.06 * inv_c, 0.79 * inv_c))
    # Upper flaring trapezoidal hull body expanding up to cantilevered tabletop overhang
    add_beveled_prism(bm_hull, 0.48, 0.78, 0.94, 1.18, sides=8, angle_offset=oct_off, bevel=0.032, scale_xy=(1.06 * inv_c, 0.79 * inv_c))

    # 8 Heavy beveled vertical corner buttress fins & underside cantilevered brackets
    for i in range(8):
        ang = oct_off + i * (math.pi / 4.0)
        ca, sa = math.cos(ang), math.sin(ang)
        # Project corner distance smoothly onto elliptical aspect
        rx = 1.12 * inv_c
        ry = 0.84 * inv_c
        px = ca * rx * 0.88
        py = sa * ry * 0.88
        m_c = Matrix.Translation(Vector((px, py, 0.0))) @ Euler((0.0, 0.0, math.atan2(py, px)), "XYZ").to_matrix().to_4x4()
        fin_pts = [(-0.08, 0.04), (0.14, 0.04), (0.04, 0.40), (0.34, 0.78), (0.34, 0.86), (-0.08, 0.82)]
        add_extruded_profile(bm_dark, fin_pts, 0.11, m_c, bevel=0.014)

    # Recessed louvered cooling grilles on front/back (+/-Y) and port/starboard (+/-X) pedestal faces
    for sy in (-1.0, 1.0):
        add_beveled_box(bm_dark, (0.0, sy * 0.74, 0.22), (1.02, 0.08, 0.16), bevel=0.012)
        for li in range(4):
            add_beveled_box(bm_chrome, (0.0, sy * 0.775, 0.175 + li * 0.030), (0.94, 0.035, 0.012), bevel=0.003)
    for sx in (-1.0, 1.0):
        add_beveled_box(bm_dark, (sx * 0.99, 0.0, 0.22), (0.08, 0.68, 0.16), bevel=0.012)
        for li in range(4):
            add_beveled_box(bm_chrome, (sx * 1.025, 0.0, 0.175 + li * 0.030), (0.035, 0.60, 0.012), bevel=0.003)

    # ------------------------------------------------------------------
    # 2. Main Octagonal Tabletop Deck (2.80 m x 2.20 m, Z = 0.76 .. 0.96 m)
    # ------------------------------------------------------------------
    add_beveled_prism(bm_dark, 0.76, 0.86, 1.0, 1.0, sides=8, angle_offset=oct_off, bevel=0.025, scale_xy=(1.40 * inv_c, 1.10 * inv_c))
    add_beveled_prism(bm_hull, 0.84, 0.95, 0.985, 0.945, sides=8, angle_offset=oct_off, bevel=0.022, scale_xy=(1.40 * inv_c, 1.10 * inv_c))
    # Recessed dark tabletop optical deck well (Z = 0.935 m)
    add_beveled_prism(bm_dark, 0.91, 0.942, 0.78, 0.78, sides=8, angle_offset=oct_off, bevel=0.012, scale_xy=(1.36 * inv_c, 1.06 * inv_c))
    # Flush Republic crimson & chrome bumper plates on the 4 diagonal beveled facets (exact edge tangent!)
    sx_oct, sy_oct = 1.40 * inv_c, 1.10 * inv_c
    for i in (0, 2, 4, 6):
        a0 = oct_off + i * (math.pi / 4.0)
        a1 = oct_off + (i + 1) * (math.pi / 4.0)
        p0 = Vector((math.cos(a0) * sx_oct * 0.96, math.sin(a0) * sy_oct * 0.96, 0.0))
        p1 = Vector((math.cos(a1) * sx_oct * 0.96, math.sin(a1) * sy_oct * 0.96, 0.0))
        mid = (p0 + p1) * 0.5
        edge_v = p1 - p0
        edge_len = edge_v.length
        yaw_edge = math.atan2(edge_v.y, edge_v.x)
        # Outward unit normal in XY
        out_n = Vector((edge_v.y, -edge_v.x, 0.0)).normalized()
        if out_n.dot(mid) < 0.0:
            out_n = -out_n
        m_d = Matrix.Translation(Vector((mid.x, mid.y, 0.89)) - out_n * 0.05) @ Euler((0.0, 0.0, yaw_edge), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_crim, (0.0, 0.0, 0.048), (edge_len * 0.66, 0.095, 0.032), bevel=0.008, matrix=m_d)
        add_beveled_box(bm_chrome, (0.0, 0.0, -0.028), (edge_len * 0.72, 0.085, 0.055), bevel=0.008, matrix=m_d)

    # ------------------------------------------------------------------
    # 3. 4 Slanted Perimeter Tactical Control Bays (+/-Y wide bays, +/-X side bays)
    # ------------------------------------------------------------------
    bay_defs = [
        # (center, rot_z, bay_width, scr_w, scr_h)
        ((0.0, -0.90, 0.92), 0.0, 1.38, 0.44, 0.22),            # -Y Commander Front Bay
        ((0.0,  0.90, 0.92), math.pi, 1.38, 0.44, 0.22),        # +Y Admiral Rear Bay
        ((-1.20, 0.0, 0.92), -math.pi * 0.5, 1.04, 0.42, 0.22), # -X Port Tactical Bay
        (( 1.20, 0.0, 0.92),  math.pi * 0.5, 1.04, 0.42, 0.22), # +X Starboard Tactical Bay
    ]
    for b_pos, rz, bw, sw, sh in bay_defs:
        # Tilt local +Z face outward toward the operator standing outside the table
        m_bay = (
            Matrix.Translation(Vector(b_pos))
            @ Euler((0.0, 0.0, rz), "XYZ").to_matrix().to_4x4()
            @ Euler((0.40, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        )
        # Beveled durasteel bay housing + recessed dark bezel
        add_beveled_box(bm_hull, (0.0, 0.0, 0.0), (bw, 0.36, 0.085), bevel=0.016, matrix=m_bay)
        add_beveled_box(bm_dark, (0.0, 0.01, 0.026), (bw - 0.09, 0.29, 0.052), bevel=0.008, matrix=m_bay)
        # Brushed chrome ergonomic wrist bolster along outer lip
        add_beveled_box(bm_chrome, (0.0, -0.175, 0.015), (bw - 0.04, 0.045, 0.048), bevel=0.010, matrix=m_bay)
        # Center tactical display screen pane (glowing cyan & amber!)
        add_uv_panel(bm_scr, sw, sh, 0.010, m_bay @ Matrix.Translation(Vector((0.0, 0.02, 0.055))))
        # Flanking backlit Republic command keypad decks left & right of screen
        kp_w = (bw - sw - 0.22) * 0.5
        kp_x = sw * 0.5 + 0.05 + kp_w * 0.5
        for sx in (-1.0, 1.0):
            add_uv_panel(bm_key, kp_w, 0.19, 0.012, m_bay @ Matrix.Translation(Vector((sx * kp_x, 0.01, 0.054))))
            # Precision rotary brass/chrome vernier dial next to keypad
            add_beveled_cylinder(bm_brass, (sx * (kp_x + kp_w * 0.35), -0.105, 0.056), 0.022, 0.018, 0.024, segs=24, bevel=0.003, matrix=m_bay)
            # Amber tactical readiness LED strip
            add_beveled_box(bm_amb, (sx * (sw * 0.5 + 0.025), 0.115, 0.055), (0.024, 0.045, 0.010), bevel=0.002, matrix=m_bay)

    # ------------------------------------------------------------------
    # 4. Raised Recessed Circular Brass/Chrome Holoprojector Lens Bezel (32-seg, Z = 0.93 .. 1.08 m)
    # ------------------------------------------------------------------
    # Outer raised stepped chrome mounting ring
    add_hollow_ring(bm_chrome, 0.935, 1.025, 0.62, 0.74, segs=32, bevel=0.012)
    # Primary precision machined brass optical bezel collar (rising cleanly to Z = 1.08 m!)
    add_hollow_ring(bm_brass, 0.985, 1.080, 0.54, 0.65, segs=32, bevel=0.014)
    # Inner stepped dark optical baffle rings descending into recessed projector well
    add_hollow_ring(bm_dark, 0.905, 1.010, 0.44, 0.55, segs=32, bevel=0.010)
    add_hollow_ring(bm_chrome, 0.895, 0.960, 0.34, 0.45, segs=32, bevel=0.008)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.895), 0.36, 0.36, 0.04, segs=32, bevel=0.005)

    # 16 Radial precision calibration lugs & 8 bolted optical clamps around the brass bezel!
    for i in range(16):
        a = (2.0 * math.pi * i) / 16.0
        m_r = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        if i % 2 == 0:
            add_beveled_box(bm_dark, (0.67, 0.0, 1.025), (0.14, 0.075, 0.095), bevel=0.010, matrix=m_r)
            add_beveled_cylinder(bm_chrome, (0.70, 0.0, 1.072), 0.018, 0.018, 0.022, segs=24, bevel=0.003, matrix=m_r)
        else:
            add_beveled_box(bm_brass, (0.60, 0.0, 1.068), (0.075, 0.032, 0.028), bevel=0.005, matrix=m_r)

    # 4 Diagonal secondary auxiliary micro-holoprojector emitters aimed at center!
    for i in range(4):
        a = math.pi * 0.25 + i * (math.pi * 0.5)
        m_p = Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4() @ Matrix.Translation(Vector((0.83, 0.0, 0.985))) @ Euler((0.0, -0.45, 0.0), "XYZ").to_matrix().to_4x4()
        add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.0), 0.068, 0.056, 0.09, segs=24, bevel=0.008, matrix=m_p)
        add_beveled_cylinder(bm_brass, (0.0, 0.0, 0.045), 0.054, 0.046, 0.035, segs=24, bevel=0.005, matrix=m_p)
        add_beveled_cylinder(bm_emi, (0.0, 0.0, 0.062), 0.034, 0.034, 0.016, segs=24, bevel=0.003, matrix=m_p)

    # 3 Concentric Glowing Cyan Emitter Rings inside the recessed holoprojector well!
    add_torus_ring(bm_emi, (0.0, 0.0, 1.012), 0.535, 0.015, major_segs=32, minor_segs=16)
    add_torus_ring(bm_emi, (0.0, 0.0, 0.962), 0.365, 0.014, major_segs=32, minor_segs=16)
    add_torus_ring(bm_emi, (0.0, 0.0, 0.928), 0.175, 0.013, major_segs=32, minor_segs=16)
    # Central luminous core aperture beneath optical glass dome
    add_beveled_cylinder(bm_emi, (0.0, 0.0, 0.920), 0.095, 0.075, 0.025, segs=32, bevel=0.004)
    # Convex curved glass optical projector lens dome (32-seg)
    add_uv_sphere(bm_lens, (0.0, 0.0, 0.915), radius=0.33, segs=32, rings=16, scale_vec=(1.0, 1.0, 0.28))

    objs = [
        finalize_bm("HoloTable_Durasteel", bm_hull, mat_hull, box_uv=True, uv_scale=0.9),
        finalize_bm("HoloTable_DarkGunmetal", bm_dark, mat_dark, box_uv=True, uv_scale=1.1),
        finalize_bm("HoloTable_Chrome", bm_chrome, mat_chrome, box_uv=True, uv_scale=1.5),
        finalize_bm("HoloTable_OpticsBrass", bm_brass, mat_brass, box_uv=True, uv_scale=1.8),
        finalize_bm("HoloTable_CrimsonTrim", bm_crim, mat_crimson, box_uv=True, uv_scale=1.2),
        finalize_bm("HoloTable_Screens", bm_scr, mat_screen, box_uv=False, edge_split_deg=30.0),
        finalize_bm("HoloTable_Keypads", bm_key, mat_keypad, box_uv=False, edge_split_deg=30.0),
        finalize_bm("HoloTable_CyanEmitters", bm_emi, mat_emitter, box_uv=True, uv_scale=2.0, edge_split_deg=None),
        finalize_bm("HoloTable_AmberLEDs", bm_amb, mat_amber, box_uv=True, uv_scale=3.0),
        finalize_bm("HoloTable_OpticLens", bm_lens, mat_lens, box_uv=True, uv_scale=2.0, edge_split_deg=None),
    ]

    ground_and_center(objs, exact_height=1.08)
    return export_glb(objs, PROPS_DIR / "venator_holo_bridge_table.glb", max_mb=3.0)


# ---------------------------------------------------------------------------
# PROP 4: Venator Bridge Crew Control Console Bank (W=3.20 m, D=1.35 m, H=1.45 m)
# ---------------------------------------------------------------------------
def _add_officer_swivel_chair(
    bm_hull: bmesh.types.BMesh,
    bm_dark: bmesh.types.BMesh,
    bm_steel: bmesh.types.BMesh,
    bm_crim: bmesh.types.BMesh,
    bm_leather: bmesh.types.BMesh,
    origin: Vector,
    rot_z: float = 0.0,
) -> None:
    """Adds a sleek contoured Star Wars Republic Naval officer swivel chair."""
    m0 = Matrix.Translation(origin) @ Euler((0.0, 0.0, rot_z), "XYZ").to_matrix().to_4x4()

    # 1. Heavy 5-spoke naval swivel pedestal base (Z = 0.00 .. 0.44 m)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.06), 0.11, 0.085, 0.12, segs=24, bevel=0.010, matrix=m0)
    add_beveled_cylinder(bm_steel, (0.0, 0.0, 0.24), 0.044, 0.040, 0.36, segs=24, bevel=0.005, matrix=m0)
    add_beveled_cylinder(bm_dark, (0.0, 0.0, 0.38), 0.075, 0.095, 0.09, segs=24, bevel=0.008, matrix=m0)
    # Brushed steel footrest ring
    add_torus_ring(bm_steel, (0.0, 0.0, 0.16), 0.185, 0.012, major_segs=24, minor_segs=12, matrix=m0)

    for si in range(5):
        a = (2.0 * math.pi * si) / 5.0 + 0.314
        m_leg = m0 @ Euler((0.0, 0.0, a), "XYZ").to_matrix().to_4x4()
        leg_pts = [(0.05, 0.03), (0.27, 0.015), (0.285, 0.042), (0.08, 0.105)]
        add_extruded_profile(bm_dark, leg_pts, 0.044, m_leg, bevel=0.008)
        # Floor anchor pad / caster housing
        add_beveled_cylinder(bm_steel, (0.265, 0.0, 0.018), 0.032, 0.028, 0.036, segs=24, bevel=0.004, matrix=m_leg)

    # 2. Contoured bucket seat pan (outer armored shell + quilted charcoal synth-leather cushion)
    add_beveled_box(bm_hull, (0.0, 0.01, 0.445), (0.50, 0.46, 0.065), bevel=0.020, segs=3, matrix=m0)
    add_beveled_box(bm_leather, (0.0, 0.02, 0.485), (0.45, 0.42, 0.055), bevel=0.022, segs=3, matrix=m0)
    # Raised thigh side bolsters
    for sx in (-0.215, 0.215):
        add_beveled_box(bm_leather, (sx, 0.02, 0.508), (0.075, 0.40, 0.048), bevel=0.018, rot_euler=(0.0, sx * 0.45, 0.0), matrix=m0)

    # 3. Sculpted Swept Ergonomic Winged Backrest & Integrated Headrest (facing +Y toward console!)
    # Chair faces +Y (toward console bank at +Y), so backrest sits on -Y side of chair!
    back_segments = [
        # (y_off, z_off, pitch_x, width, height, shell_thick)
        (-0.21, 0.62, -0.18, 0.46, 0.22, 0.058),
        (-0.245, 0.80, -0.14, 0.48, 0.22, 0.056),
        (-0.268, 0.97, -0.06, 0.40, 0.18, 0.052),
        (-0.272, 1.10,  0.04, 0.29, 0.14, 0.048),  # contoured headrest
    ]
    for y_o, z_o, px, bw, bh, st in back_segments:
        mb = m0 @ Matrix.Translation(Vector((0.0, y_o, z_o))) @ Euler((px, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        # Armored gunmetal rear bucket shell
        add_beveled_box(bm_hull, (0.0, -0.015, 0.0), (bw, st, bh), bevel=0.018, segs=2, matrix=mb)
        # Quilted contoured leather front pad facing +Y
        add_beveled_box(bm_leather, (0.0, 0.024, 0.0), (bw - 0.055, 0.045, bh - 0.028), bevel=0.016, segs=2, matrix=mb)

    # Rear spine armor rib + Republic crimson officer headrest badge
    m_sp = m0 @ Matrix.Translation(Vector((0.0, -0.272, 0.82))) @ Euler((-0.13, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
    add_beveled_box(bm_dark, (0.0, -0.025, 0.0), (0.12, 0.045, 0.56), bevel=0.012, matrix=m_sp)
    add_beveled_box(bm_crim, (0.0, -0.042, 0.24), (0.14, 0.022, 0.085), bevel=0.005, matrix=m_sp)

    # Side winged shoulder bolsters curving gently forward around officer torso
    for sx in (-1.0, 1.0):
        mw = m0 @ Matrix.Translation(Vector((sx * 0.235, -0.185, 0.78))) @ Euler((-0.14, 0.0, sx * 0.36), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_hull, (0.0, -0.01, 0.0), (0.065, 0.14, 0.38), bevel=0.016, matrix=mw)
        add_beveled_box(bm_leather, (-sx * 0.012, 0.015, 0.0), (0.048, 0.12, 0.34), bevel=0.014, matrix=mw)

        # Sleek cantilevered metallic armrest with padded top (tucked cleanly under desk overhang!)
        add_beveled_box(bm_steel, (sx * 0.265, -0.06, 0.54), (0.032, 0.065, 0.18), bevel=0.006, matrix=m0)
        add_beveled_box(bm_dark, (sx * 0.265, 0.00, 0.635), (0.052, 0.28, 0.032), bevel=0.008, matrix=m0)
        add_beveled_box(bm_leather, (sx * 0.265, 0.00, 0.652), (0.048, 0.25, 0.020), bevel=0.007, matrix=m0)


def build_venator_control_console(tex: dict[str, str]) -> dict:
    """Twin-Pit Venator Bridge Crew Console Bank with 3 displays, keypads, conduits & 2 swivel chairs."""
    clear_scene()

    mat_hull = make_pbr_mat(
        "Console_Durasteel",
        tex["durasteel_bc"], tex["durasteel_orm"], tex["durasteel_n"],
        base_color=(0.94, 0.96, 1.0, 1.0), normal_strength=0.95,
    )
    mat_dark = make_pbr_mat(
        "Console_DarkGunmetal",
        tex["dark_bc"], tex["dark_orm"], tex["dark_n"],
        base_color=(0.92, 0.95, 1.0, 1.0), normal_strength=0.90,
    )
    mat_steel = make_pbr_mat(
        "Console_BrushedSteel",
        tex["steel_bc"], tex["steel_orm"], tex["steel_n"],
        base_color=(0.90, 0.93, 0.98, 1.0), normal_strength=0.80,
    )
    mat_crimson = make_pbr_mat(
        "Console_RepublicCrimson",
        tex["crimson_bc"], tex["crimson_orm"], tex["crimson_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.85,
    )
    mat_leather = make_pbr_mat(
        "Console_ChairLeather",
        tex["leather_bc"], tex["leather_orm"], tex["leather_n"],
        base_color=(1.0, 1.0, 1.0, 1.0), normal_strength=0.90,
    )
    mat_screen = make_pbr_mat(
        "Console_BridgeScreen",
        tex["bridge_screen"], None, None, emi_path=tex["bridge_screen"],
        base_color=(0.06, 0.13, 0.20, 1.0), metallic=0.04, roughness=0.14,
        coat=0.35, coat_roughness=0.06, emi_strength=3.8,
    )
    mat_keypad = make_pbr_mat(
        "Console_TactileKeypad",
        tex["keypad_bc"], None, tex["keypad_n"], emi_path=tex["keypad_emi"],
        base_color=(1.0, 1.0, 1.0, 1.0), metallic=0.22, roughness=0.30,
        emi_strength=2.8,
    )
    mat_led_cyan = make_pbr_mat(
        "Console_CyanLED",
        None, None, None,
        base_color=(0.32, 0.94, 1.0, 1.0), roughness=0.14,
        emi_color=(0.24, 0.88, 1.0, 1.0), emi_strength=6.2,
    )
    mat_led_amber = make_pbr_mat(
        "Console_AmberLED",
        None, None, None,
        base_color=(1.0, 0.65, 0.16, 1.0), roughness=0.14,
        emi_color=(1.0, 0.56, 0.12, 1.0), emi_strength=6.2,
    )

    bm_hull = bmesh.new()
    bm_dark = bmesh.new()
    bm_steel = bmesh.new()
    bm_crim = bmesh.new()
    bm_leath = bmesh.new()
    bm_scr = bmesh.new()
    bm_key = bmesh.new()
    bm_cyan = bmesh.new()
    bm_amb = bmesh.new()

    # ------------------------------------------------------------------
    # 1. Multi-Bay Console Bank Layout (Y = +0.02 .. +0.675 m; Chairs at Y = -0.35 m)
    #    Total width X = 3.20 m, Total depth Y = 1.35 m, Total height Z = 1.45 m
    # ------------------------------------------------------------------
    # 3 sculpted crew bays: Left wing (canted +10 deg), Center primary, Right wing (canted -10 deg)
    bays = [
        # (x_center, y_center, yaw_z, bay_w, uv_rect)
        (-1.02, 0.24,  0.14, 1.04, (0.00, 0.0, 0.725, 1.0)),  # Port wing bay (Venator schematic + radar)
        ( 0.00, 0.31,  0.00, 1.06, (0.00, 0.0, 1.000, 1.0)),  # Center tactical bay (full command HUD)
        ( 1.02, 0.24, -0.14, 1.04, (0.37, 0.0, 1.000, 1.0)),  # Starboard wing bay (radar + telemetry + waveform)
    ]

    # Heavy beveled floor plinth rail tying all 3 bays cleanly together
    add_beveled_box(bm_dark, (0.0, 0.39, 0.045), (3.12, 0.54, 0.09), bevel=0.016)
    # Rear continuous armored bulkhead backing wall (Z = 0.08 .. 1.38 m)
    add_beveled_box(bm_hull, (0.0, 0.56, 0.73), (3.08, 0.20, 1.30), bevel=0.028)
    # Rear Republic crimson naval accent stripe & maintenance louver bays (360-deg AAA detail!)
    add_beveled_box(bm_crim, (0.0, 0.655, 0.96), (2.94, 0.032, 0.13), bevel=0.008)
    for rx in (-0.98, 0.0, 0.98):
        add_beveled_box(bm_dark, (rx, 0.648, 0.44), (0.72, 0.06, 0.46), bevel=0.012)
        for li in range(5):
            add_beveled_box(bm_steel, (rx, 0.672, 0.28 + li * 0.08), (0.64, 0.025, 0.024), bevel=0.004)

    # Heavy beveled side armor end-cheeks enclosing outer width at X = +/-1.57 m
    for sx in (-1.0, 1.0):
        cheek_pts = [
            (-0.18, 0.00),
            ( 0.66, 0.00),
            ( 0.66, 1.44),
            ( 0.12, 1.44),
            (-0.08, 1.28),
            (-0.08, 0.96),
            (-0.26, 0.82),
            (-0.24, 0.68),
            ( 0.02, 0.62),
            ( 0.08, 0.08),
        ]
        # Extrude side cheek in local YZ plane -> map (local_y -> Y, local_z -> Z) by rotating +90° around Z
        m_cheek = Matrix.Translation(Vector((sx * 1.56, 0.0, 0.0))) @ Euler((0.0, 0.0, math.pi * 0.5), "XYZ").to_matrix().to_4x4()
        add_extruded_profile(bm_hull, cheek_pts, 0.095, m_cheek, bevel=0.018)
        # Crimson trim accent & brushed steel edge plate on outer side cheek
        add_beveled_box(bm_crim, (sx * 1.605, 0.34, 0.94), (0.022, 0.46, 0.09), bevel=0.005)
        add_beveled_box(bm_dark, (sx * 1.602, 0.36, 0.42), (0.028, 0.38, 0.34), bevel=0.008)

    # Build each of the 3 faceted operator bays
    for bi, (bx, by, yaw, bw, uv_rect) in enumerate(bays):
        mb = Matrix.Translation(Vector((bx, by, 0.0))) @ Euler((0.0, 0.0, yaw), "XYZ").to_matrix().to_4x4()

        # Lower cabinet column (recessed knee-wells on outer bays for operator legs, solid vent pedestal in center)
        if bi == 1:
            add_beveled_box(bm_dark, (0.0, 0.12, 0.38), (bw - 0.06, 0.44, 0.72), bevel=0.018, matrix=mb)
            add_beveled_box(bm_crim, (0.0, -0.10, 0.56), (bw - 0.16, 0.03, 0.08), bevel=0.006, matrix=mb)
            for li in range(5):
                add_beveled_box(bm_steel, (0.0, -0.105, 0.20 + li * 0.06), (0.68, 0.025, 0.020), bevel=0.003, matrix=mb)
        else:
            # Recessed back knee-panel so tucked officer chairs fit comfortably under the console desk!
            add_beveled_box(bm_dark, (0.0, 0.22, 0.38), (bw - 0.04, 0.26, 0.72), bevel=0.016, matrix=mb)
            # Subtle under-desk cyan footwell strip
            add_beveled_box(bm_cyan, (0.0, 0.085, 0.67), (bw - 0.24, 0.02, 0.022), bevel=0.003, matrix=mb)

        # Cantilevered Angled Tactile Keypad Control Deck (Z = 0.72 .. 0.94 m, sloping cleanly toward -Y user!)
        m_deck = mb @ Matrix.Translation(Vector((0.0, -0.14, 0.80))) @ Euler((0.34, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        add_beveled_box(bm_hull, (0.0, 0.0, 0.0), (bw, 0.50, 0.105), bevel=0.018, matrix=m_deck)
        add_beveled_box(bm_dark, (0.0, 0.01, 0.028), (bw - 0.08, 0.40, 0.065), bevel=0.010, matrix=m_deck)
        # Brushed steel front wrist bolster rail
        add_beveled_box(bm_steel, (0.0, -0.238, 0.018), (bw - 0.03, 0.045, 0.048), bevel=0.010, matrix=m_deck)

        # Backlit Republic tactile keypad panels + 3D throttle sliders & rotary dials on deck
        add_uv_panel(bm_key, bw * 0.44, 0.28, 0.012, m_deck @ Matrix.Translation(Vector((-bw * 0.20, 0.02, 0.062))))
        add_uv_panel(bm_key, bw * 0.28, 0.20, 0.012, m_deck @ Matrix.Translation(Vector(( bw * 0.26, 0.06, 0.062))))
        # Dual physical 3D throttle/thrust vector levers in beveled slots
        for ti, tx in enumerate((0.06, 0.12)):
            add_beveled_box(bm_dark, (tx, -0.02, 0.062), (0.032, 0.22, 0.016), bevel=0.003, matrix=m_deck)
            add_beveled_box(bm_steel, (tx, -0.03 + ti * 0.05, 0.095), (0.042, 0.030, 0.058), bevel=0.006, matrix=m_deck)
            add_beveled_box(bm_amb if ti == 0 else bm_cyan, (tx, -0.03 + ti * 0.05, 0.126), (0.034, 0.014, 0.008), bevel=0.002, matrix=m_deck)
        # Rotary nav-dials & tactile button cluster on right corner of each deck
        for di in range(3):
            add_beveled_cylinder(bm_steel, (bw * 0.16 + di * 0.08, -0.105, 0.068), 0.022, 0.018, 0.024, segs=24, bevel=0.003, matrix=m_deck)

        # Slanted Upper Display Bay with Recessed Glowing Cyan/Orange Tactical Screen (Z = 0.94 .. 1.38 m)
        m_scr = mb @ Matrix.Translation(Vector((0.0, 0.14, 1.15))) @ Euler((1.22, 0.0, 0.0), "XYZ").to_matrix().to_4x4()
        # Stepped armored screen housing
        add_beveled_box(bm_hull, (0.0, 0.0, -0.04), (bw, 0.44, 0.14), bevel=0.018, matrix=m_scr)
        # Recessed inner dark screen bezel frame (top, bottom, left, right strips framing the recessed glass)
        add_beveled_box(bm_dark, (0.0,  0.195, 0.032), (bw - 0.06, 0.045, 0.045), bevel=0.006, matrix=m_scr)
        add_beveled_box(bm_dark, (0.0, -0.195, 0.032), (bw - 0.06, 0.045, 0.045), bevel=0.006, matrix=m_scr)
        for sx in (-1.0, 1.0):
            add_beveled_box(bm_dark, (sx * (bw * 0.5 - 0.055), 0.0, 0.032), (0.055, 0.36, 0.045), bevel=0.006, matrix=m_scr)
        # Glowing cyan/orange Republic tactical display glass seated cleanly inside bezel!
        add_uv_panel(bm_scr, bw - 0.17, 0.345, 0.010, m_scr @ Matrix.Translation(Vector((0.0, 0.0, 0.028))), uv_rect=uv_rect)

        # Iconic Overhanging Beveled Star Wars Bridge Visor Hood (Z = 1.35 .. 1.45 m)
        add_beveled_box(bm_hull, (0.0, 0.16, 1.40), (bw + 0.02, 0.54, 0.095), bevel=0.020, matrix=mb)
        add_beveled_box(bm_dark, (0.0, 0.24, 1.438), (bw - 0.18, 0.26, 0.030), bevel=0.006, matrix=mb)
        # Subtle under-hood status indicator bar
        add_beveled_box(bm_cyan if bi == 1 else bm_amb, (0.0, -0.09, 1.358), (0.36, 0.025, 0.016), bevel=0.004, matrix=mb)

    # Vertical beveled bay-divider fins with micro-status LED stacks between the 3 bays
    for dx in (-0.525, 0.525):
        add_beveled_box(bm_dark, (dx, 0.12, 1.12), (0.055, 0.42, 0.62), bevel=0.010)
        add_beveled_box(bm_steel, (dx, -0.085, 1.14), (0.035, 0.035, 0.44), bevel=0.006)
        for li in range(5):
            bm_l = bm_amb if li in (1, 3) else bm_cyan
            add_beveled_box(bm_l, (dx, -0.105, 0.99 + li * 0.07), (0.024, 0.016, 0.022), bevel=0.003)

    # ------------------------------------------------------------------
    # 2. Heavy Ribbed Cable Conduits & Floor Junction Couplings (Rear & Under-Deck)
    # ------------------------------------------------------------------
    for ci, (cx, r_pipe) in enumerate(((-1.24, 0.042), (-1.12, 0.030), (-0.12, 0.044), (0.12, 0.044), (1.12, 0.030), (1.24, 0.042))):
        c_pts = make_smooth_elbow_pts(
            [(cx, 0.58, 0.02), (cx, 0.68, 0.10), (cx, 0.68, 0.62), (cx, 0.56, 0.78)],
            corner_r=0.07, arc_steps=4,
        )
        add_lofted_pipe(bm_dark, c_pts, radius=r_pipe, segs=24, corrugate_amp=0.0045, corrugate_freq=22.0)
        # Machined steel floor coupling flange
        add_beveled_cylinder(bm_steel, (cx, 0.68, 0.14), r_pipe + 0.020, r_pipe + 0.020, 0.05, segs=24, bevel=0.005)
        add_beveled_cylinder(bm_steel, (cx, 0.68, 0.52), r_pipe + 0.018, r_pipe + 0.018, 0.045, segs=24, bevel=0.005)

    # Side power umbilical cable conduits curving cleanly into outer lower console cheeks
    for sx in (-1.0, 1.0):
        s_pts = make_smooth_elbow_pts(
            [(sx * 1.48, 0.42, 0.02), (sx * 1.62, 0.36, 0.10), (sx * 1.62, 0.36, 0.48), (sx * 1.54, 0.36, 0.58)],
            corner_r=0.05, arc_steps=4,
        )
        add_lofted_pipe(bm_dark, s_pts, radius=0.032, segs=24, corrugate_amp=0.004, corrugate_freq=18.0)
        add_beveled_cylinder(bm_steel, (sx * 1.62, 0.36, 0.28), 0.048, 0.048, 0.04, segs=24, bevel=0.004)

    # ------------------------------------------------------------------
    # 3. 2 Sleek Contoured Swivel Officer Chairs Tucked Cleanly in Front (-Y)
    # ------------------------------------------------------------------
    # Positioned neatly aligned with left & right crew bays, facing +Y console screens, tucked cleanly inside D=1.35 m!
    _add_officer_swivel_chair(bm_hull, bm_dark, bm_steel, bm_crim, bm_leath, Vector((-0.82, -0.27, 0.0)), rot_z=-0.10)
    _add_officer_swivel_chair(bm_hull, bm_dark, bm_steel, bm_crim, bm_leath, Vector(( 0.82, -0.27, 0.0)), rot_z= 0.10)

    objs = [
        finalize_bm("Console_Durasteel", bm_hull, mat_hull, box_uv=True, uv_scale=0.95),
        finalize_bm("Console_DarkGunmetal", bm_dark, mat_dark, box_uv=True, uv_scale=1.15),
        finalize_bm("Console_BrushedSteel", bm_steel, mat_steel, box_uv=True, uv_scale=1.5),
        finalize_bm("Console_CrimsonTrim", bm_crim, mat_crimson, box_uv=True, uv_scale=1.2),
        finalize_bm("Console_ChairLeather", bm_leath, mat_leather, box_uv=True, uv_scale=2.2),
        finalize_bm("Console_Screens", bm_scr, mat_screen, box_uv=False, edge_split_deg=30.0),
        finalize_bm("Console_Keypads", bm_key, mat_keypad, box_uv=False, edge_split_deg=30.0),
        finalize_bm("Console_CyanLEDs", bm_cyan, mat_led_cyan, box_uv=True, uv_scale=3.0),
        finalize_bm("Console_AmberLEDs", bm_amb, mat_led_amber, box_uv=True, uv_scale=3.0),
    ]

    ground_and_center(objs, exact_height=1.45)
    return export_glb(objs, PROPS_DIR / "venator_control_console.glb", max_mb=2.5)


# ---------------------------------------------------------------------------
# 2x2 Dramatic EEVEE Studio Close-Up Verification Sheet (1600x1200)
# ---------------------------------------------------------------------------
def import_glb_objects(glb_path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    return [o for o in bpy.data.objects if o not in before]


def render_verification_sheet(stats: list[dict]) -> None:
    """Renders a crisp 1600x1200 2x2 EEVEE studio contact sheet directly from exported GLBs."""
    by_name = {s["name"]: s for s in stats}

    panels = [
        {
            "glb": PROPS_DIR / "venator_hyperdrive_core.glb",
            "title": "VENATOR HYPERDRIVE REACTOR CORE",
            "cam_pos": (14.2, -26.8, 9.6),
            "tgt_pos": (0.0, 0.0, 9.0),
            "lens": 34.0,
            "rot_z": 0.24,
            "floor_r": 26.0,
            "lights": [
                ("Key", (14.0, -18.0, 22.0), 18000.0, (1.0, 0.95, 0.90), 9.0),
                ("Fill", (-18.0, -12.0, 12.0), 9500.0, (0.52, 0.80, 1.0), 10.0),
                ("Rim", (-6.0, 18.0, 19.0), 16000.0, (0.72, 0.88, 1.0), 9.0),
                ("PlasmaBounceLow", (0.0, -5.2, 3.2), 2600.0, (0.14, 0.72, 1.0), 3.5),
                ("PlasmaBounceHigh", (0.0, -5.0, 9.3), 2600.0, (0.14, 0.72, 1.0), 3.5),
            ],
        },
        {
            "glb": PROPS_DIR / "venator_medical_pod.glb",
            "title": "VENATOR MEDBAY BACTA & SURGICAL POD",
            "cam_pos": (2.10, -4.45, 1.80),
            "tgt_pos": (0.0, 0.0, 1.56),
            "lens": 40.0,
            "rot_z": 0.28,
            "floor_r": 7.0,
            "lights": [
                ("Key", (2.8, -3.4, 4.0), 360.0, (1.0, 0.96, 0.92), 2.0),
                ("Fill", (-3.0, -2.5, 2.2), 165.0, (0.56, 0.88, 1.0), 2.4),
                ("Rim", (-0.8, 3.2, 3.6), 310.0, (0.78, 0.92, 1.0), 2.0),
                ("BactaGlow", (0.0, -0.8, 1.5), 48.0, (0.16, 0.90, 0.96), 1.2),
            ],
        },
        {
            "glb": PROPS_DIR / "venator_holo_bridge_table.glb",
            "title": "REPUBLIC FLEET COMMAND HOLO TABLE",
            "cam_pos": (2.25, -2.85, 2.15),
            "tgt_pos": (0.0, 0.0, 0.56),
            "lens": 45.0,
            "rot_z": 0.0,
            "floor_r": 8.0,
            "lights": [
                ("Key", (3.2, -3.6, 4.2), 420.0, (1.0, 0.94, 0.88), 2.4),
                ("Fill", (-3.4, -2.2, 2.5), 180.0, (0.58, 0.80, 1.0), 2.6),
                ("Rim", (-0.6, 3.4, 3.4), 340.0, (0.76, 0.88, 1.0), 2.4),
                ("HoloUp", (0.0, 0.0, 1.65), 55.0, (0.18, 0.84, 1.0), 1.0),
            ],
        },
        {
            "glb": PROPS_DIR / "venator_control_console.glb",
            "title": "VENATOR BRIDGE CREW CONSOLE BANK",
            "cam_pos": (1.80, -3.25, 2.05),
            "tgt_pos": (0.0, 0.06, 0.72),
            "lens": 43.0,
            "rot_z": 0.0,
            "floor_r": 8.0,
            "lights": [
                ("Key", (3.0, -3.5, 4.0), 390.0, (1.0, 0.94, 0.88), 2.4),
                ("Fill", (-3.2, -2.4, 2.2), 185.0, (0.56, 0.80, 1.0), 2.6),
                ("Rim", (0.0, 3.5, 3.6), 340.0, (0.78, 0.88, 1.0), 2.4),
                ("ScreenGlow", (0.0, -0.5, 1.2), 38.0, (0.28, 0.86, 1.0), 1.6),
            ],
        },
    ]

    pw, ph = 786, 586
    rendered: list[tuple[dict, Image.Image]] = []

    for idx, p in enumerate(panels):
        clear_scene()
        sc = bpy.context.scene
        sc.render.engine = "BLENDER_EEVEE"
        sc.render.resolution_x = pw
        sc.render.resolution_y = ph
        sc.render.resolution_percentage = 100
        sc.render.image_settings.file_format = "PNG"
        if hasattr(sc.eevee, "taa_render_samples"):
            sc.eevee.taa_render_samples = 48
        if hasattr(sc.eevee, "use_raytracing"):
            sc.eevee.use_raytracing = True
        sc.view_settings.view_transform = "AgX"
        try:
            sc.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            pass

        # Dark Republic naval studio world backdrop
        world = bpy.data.worlds.new("StudioWorld")
        sc.world = world
        if world.node_tree is None:
            world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.020, 0.028, 0.042, 1.0)
            bg.inputs["Strength"].default_value = 0.75

        # Subtle dark brushed metallic studio floor plane to ground each prop with reflections
        bm_fl = bmesh.new()
        bmesh.ops.create_circle(bm_fl, cap_ends=True, radius=p["floor_r"], segments=48)
        me_fl = bpy.data.meshes.new("StudioFloor")
        bm_fl.to_mesh(me_fl)
        bm_fl.free()
        mat_fl = make_pbr_mat(
            "StudioFloorMat",
            base_color=(0.032, 0.038, 0.048, 1.0),
            metallic=0.35, roughness=0.28,
        )
        me_fl.materials.append(mat_fl)
        fl_obj = bpy.data.objects.new("StudioFloor", me_fl)
        sc.collection.objects.link(fl_obj)
        fl_obj.location = Vector((0.0, 0.0, -0.002))

        # Import actual exported GLB from disk
        objs = import_glb_objects(p["glb"])
        root = bpy.data.objects.new(f"Root_{idx}", None)
        sc.collection.objects.link(root)
        for o in objs:
            if o.parent is None:
                o.parent = root
        root.rotation_euler = Euler((0.0, 0.0, p["rot_z"]), "XYZ")

        tgt = Vector(p["tgt_pos"])
        for lname, lloc, energy, col, lsize in p["lights"]:
            ld = bpy.data.lights.new(lname, type="AREA")
            ld.energy = energy
            ld.color = col
            ld.size = lsize
            lo = bpy.data.objects.new(lname, ld)
            sc.collection.objects.link(lo)
            lo.location = Vector(lloc)
            lo.rotation_euler = (tgt - lo.location).to_track_quat("-Z", "Y").to_euler()

        cam_d = bpy.data.cameras.new("Cam")
        cam_d.lens = p["lens"]
        cam_d.clip_start = 0.05
        cam_d.clip_end = 200.0
        cam_o = bpy.data.objects.new("Cam", cam_d)
        sc.collection.objects.link(cam_o)
        cam_o.location = Vector(p["cam_pos"])
        cam_o.rotation_euler = (tgt - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        sc.camera = cam_o

        tmp_png = TEX_TMP / f"panel_{idx}.png"
        sc.render.filepath = str(tmp_png)
        bpy.ops.render.render(write_still=True)
        rendered.append((p, Image.open(tmp_png).convert("RGB")))

    # Compose exact 1600x1200 2x2 verification sheet
    sheet = Image.new("RGB", (1600, 1200), (10, 14, 22))
    dr = ImageDraw.Draw(sheet)
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 16)
        font_meta = ImageFont.truetype("arial.ttf", 13)
    except Exception:
        font_title = ImageFont.load_default()
        font_meta = ImageFont.load_default()

    positions = [(10, 10), (804, 10), (10, 604), (804, 604)]
    for (p, im), (x, y) in zip(rendered, positions):
        sheet.paste(im, (x, y))
        # Subtle border & dark translucent-style footer bar
        dr.rectangle([x, y, x + pw - 1, y + ph - 1], outline=(52, 74, 98), width=2)
        bar_h = 44
        dr.rectangle([x + 1, y + ph - bar_h, x + pw - 2, y + ph - 2], fill=(8, 12, 19))
        dr.line([(x + 1, y + ph - bar_h), (x + pw - 2, y + ph - bar_h)], fill=(48, 178, 224), width=2)

        st = by_name[p["glb"].name]
        dx, dy, dz = st["dims"]
        dr.text((x + 12, y + ph - bar_h + 6), p["title"], fill=(236, 244, 252), font=font_title)
        meta = f"{st['name']}  |  {dx:.2f} x {dy:.2f} x {dz:.2f} m  |  {st['tris']:,} tris  |  {st['size_mb']:.2f} MB"
        dr.text((x + 12, y + ph - bar_h + 25), meta, fill=(116, 212, 242), font=font_meta)

    sheet.save(SHEET_PATH, optimize=True)
    print(f"[SHEET] Saved 1600x1200 verification sheet -> {SHEET_PATH}")


def main() -> None:
    print("=== Building Order 66 Venator Hero Props (AAA Film-Reference Pipeline) ===")
    try:
        tex = generate_all_textures()
        stats = [
            build_venator_hyperdrive_core(tex),
            build_venator_medical_pod(tex),
            build_venator_holo_bridge_table(tex),
            build_venator_control_console(tex),
        ]
        render_verification_sheet(stats)
        print("=== SUMMARY ===")
        print(json.dumps(stats, indent=2))
    finally:
        shutil.rmtree(TEX_TMP, ignore_errors=True)
    print("VENATOR_PROPS_DONE")


if __name__ == "__main__":
    main()
