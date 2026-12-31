#!/usr/bin/env python3
"""
Order 66: Fall of the Temple (v2.1.0) — Film-Reference Jedi Temple Dojo 3D Asset Builder.

Generates three AAA glTF 2.0 (.glb) assets complying strictly with AGENTS.md
(zero primitive placeholders, >= 24 segments for curved shapes, multi-layered
beveled/chamfered geometry, packed procedural PBR Albedo + ORM + Normal + Emissive
textures, clean split normals, Quest 3 / 3S 90 Hz friendly triangle budgets)
plus a mandatory 3-panel close-up EEVEE audit sheet:

  1. assets/environment/temple_lightsaber_dojo.glb        (<= 11 MB, ~35k-65k tris)
  2. assets/environment/props/dojo_training_remote.glb    (<= 2.0 MB, R = 0.135 m)
  3. assets/environment/props/dojo_holocron_pedestal.glb  (<= 2.0 MB, H = 1.02 m, R_base = 0.48 m)

Coordinate convention:
  Blender (X, Y, Z) [Z-up] -> glTF / Godot (X, Z, -Y) [Y-up, export_yup=True].

Run with:
  "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" --background --python tools/blender/build_dojo_assets.py
"""

from __future__ import annotations

import math
import os
import struct
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ==============================================================================
# PATHS & CONTRACTS
# ==============================================================================

REPO_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
ENV_DIR = REPO_ROOT / "assets" / "environment"
PROPS_DIR = ENV_DIR / "props"
TEX_CACHE = REPO_ROOT / "tools" / "blender" / "_dojo_tex_cache"
AUDIT_PNG = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82"
    r"\scratch\dojo_assets_blender_audit.png"
)

OUT_DOJO = ENV_DIR / "temple_lightsaber_dojo.glb"
OUT_REMOTE = PROPS_DIR / "dojo_training_remote.glb"
OUT_PEDESTAL = PROPS_DIR / "dojo_holocron_pedestal.glb"

for _d in (ENV_DIR, PROPS_DIR, TEX_CACHE, AUDIT_PNG.parent):
    _d.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# SEAMLESS PROCEDURAL PBR TEXTURE SYNTHESIS (PIL + NumPy)
# ==============================================================================

def _hash2_tile(ix: np.ndarray, iy: np.ndarray, period: int, seed: int) -> np.ndarray:
    px = np.mod(ix, period).astype(np.uint32)
    py = np.mod(iy, period).astype(np.uint32)
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = px * np.uint32(374761393) + py * np.uint32(668265263) + s
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def _vnoise_tile(res: int, freq: int, seed: int, aniso_x: float = 1.0, aniso_y: float = 1.0) -> np.ndarray:
    fx_n = max(2, int(round(freq * aniso_x)))
    fy_n = max(2, int(round(freq * aniso_y)))
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    sx = xx * fx_n
    sy = yy * fy_n
    ix = np.floor(sx).astype(np.int32)
    iy = np.floor(sy).astype(np.int32)
    tx = sx - ix
    ty = sy - iy
    ux = tx * tx * (3.0 - 2.0 * tx)
    uy = ty * ty * (3.0 - 2.0 * ty)
    v00 = _hash2_tile(ix, iy, fx_n, seed)
    v10 = _hash2_tile(ix + 1, iy, fx_n, seed)
    v01 = _hash2_tile(ix, iy + 1, fx_n, seed)
    v11 = _hash2_tile(ix + 1, iy + 1, fx_n, seed)
    # Note: period for y should use fy_n when non-square
    if fx_n != fy_n:
        def _h(a, b):
            px = np.mod(a, fx_n).astype(np.uint32)
            py = np.mod(b, fy_n).astype(np.uint32)
            s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
            h = px * np.uint32(374761393) + py * np.uint32(668265263) + s
            h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
            h = h ^ (h >> np.uint32(16))
            return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)
        v00, v10, v01, v11 = _h(ix, iy), _h(ix + 1, iy), _h(ix, iy + 1), _h(ix + 1, iy + 1)
    return (v00 * (1.0 - ux) + v10 * ux) * (1.0 - uy) + (v01 * (1.0 - ux) + v11 * ux) * uy


def fbm_tile(res: int, base_freq: int = 6, octaves: int = 5, seed: int = 42, aniso_x: float = 1.0, aniso_y: float = 1.0) -> np.ndarray:
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    f = base_freq
    for o in range(octaves):
        acc += amp * _vnoise_tile(res, f, seed + o * 37, aniso_x, aniso_y)
        norm += amp
        amp *= 0.5
        f *= 2
    return acc / max(norm, 1e-6)


def height_to_normal(h: np.ndarray, strength: float = 2.4) -> np.ndarray:
    gx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * strength
    gy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * strength
    nx = -gx
    ny = gy
    nz = np.ones_like(h)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv_l * 0.5 + 0.5, ny * inv_l * 0.5 + 0.5, nz * inv_l * 0.5 + 0.5], axis=2)
    return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def _save_rgb(arr: np.ndarray, path: Path, quality: int = 88) -> str:
    im = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    if path.suffix.lower() == ".png":
        im.save(path, format="PNG", optimize=True)
    else:
        im.save(path, format="JPEG", quality=quality, optimize=True)
    return str(path)


def _save_orm(ao: np.ndarray, rough: np.ndarray, metal: np.ndarray, path: Path, quality: int = 88) -> str:
    orm = np.stack([np.clip(ao, 0.0, 1.0), np.clip(rough, 0.0, 1.0), np.clip(metal, 0.0, 1.0)], axis=2)
    return _save_rgb(orm, path, quality=quality)


def _save_normal(h: np.ndarray, path: Path, strength: float = 2.4, quality: int = 92) -> str:
    im = Image.fromarray(height_to_normal(h, strength), "RGB")
    if path.suffix.lower() == ".png":
        im.save(path, format="PNG", optimize=True)
    else:
        im.save(path, format="JPEG", quality=quality, optimize=True)
    return str(path)


def generate_dojo_textures() -> dict[str, dict[str, str]]:
    """Build seamless Coruscant Jedi Temple PBR maps (1024px primary, 512px trims/props)."""
    tex: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------------
    # 1. Honed Warm-Ivory Coruscant Marble Floor Tiles (1024x1024)
    # ------------------------------------------------------------------
    S = 1024
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / float(S)
    n1 = fbm_tile(S, 4, 5, 101)
    n2 = fbm_tile(S, 12, 4, 113)
    n3 = fbm_tile(S, 32, 3, 127)
    warp = xx * 3.0 + yy * 2.0 + 1.55 * n1 + 0.55 * n2
    vein1 = np.clip(1.0 - np.abs(np.sin(warp * math.pi)) * 8.0, 0.0, 1.0) ** 2.1
    vein2 = np.clip(1.0 - np.abs(np.sin((xx * 5.0 - yy * 4.0 + 2.1 * n2) * math.pi)) * 11.0, 0.0, 1.0) ** 2.6

    # 4x4 honed architectural stone slab grout joints with subtle per-tile variation
    tiles = 4
    gx = (xx * tiles) % 1.0
    gy = (yy * tiles) % 1.0
    ix = np.floor(xx * tiles).astype(np.int32)
    iy = np.floor(yy * tiles).astype(np.int32)
    tile_tone = _hash2_tile(ix, iy, tiles, 139)
    dx = np.minimum(gx, 1.0 - gx)
    dy = np.minimum(gy, 1.0 - gy)
    d_edge = np.minimum(dx, dy)
    grout = np.clip((0.014 - d_edge) / 0.014, 0.0, 1.0)
    chamfer = np.clip((0.028 - d_edge) / 0.016, 0.0, 1.0) * (1.0 - grout)

    ao = np.clip(1.0 - grout * 0.42 - chamfer * 0.08 - vein1 * 0.05, 0.45, 1.0)
    r = 0.78 + (tile_tone - 0.5) * 0.055 + (n1 - 0.5) * 0.08 - vein1 * 0.14 - vein2 * 0.08 + n3 * 0.02
    g = 0.71 + (tile_tone - 0.5) * 0.050 + (n1 - 0.5) * 0.075 - vein1 * 0.15 - vein2 * 0.09 + n3 * 0.018
    b = 0.59 + (tile_tone - 0.5) * 0.042 + (n1 - 0.5) * 0.065 - vein1 * 0.16 - vein2 * 0.09 + n3 * 0.015
    # Darken grout nicely
    r = r * (1.0 - grout * 0.46) + 0.18 * grout * 0.46
    g = g * (1.0 - grout * 0.48) + 0.15 * grout * 0.48
    b = b * (1.0 - grout * 0.50) + 0.12 * grout * 0.50
    bc = np.stack([r, g, b], axis=2) * (0.86 + 0.14 * ao[:, :, None])
    rgh = np.clip(0.20 + 0.14 * (1.0 - n1) + 0.08 * vein1 + 0.42 * grout + 0.06 * n3, 0.13, 0.78)
    met = np.full((S, S), 0.02, dtype=np.float32)
    h = 0.65 - grout * 0.52 - chamfer * 0.12 + n2 * 0.06 - vein1 * 0.05 + n3 * 0.03
    tex["marble_ivory"] = {
        "bc": _save_rgb(bc, TEX_CACHE / "dojo_marble_ivory_bc.jpg", 88),
        "orm": _save_orm(ao, rgh, met, TEX_CACHE / "dojo_marble_ivory_orm.jpg", 86),
        "n": _save_normal(h, TEX_CACHE / "dojo_marble_ivory_n.jpg", 2.8, 92),
    }

    # ------------------------------------------------------------------
    # 2. Monumental Coruscant Sandstone / Travertine Wall & Columns (1024x1024)
    # ------------------------------------------------------------------
    ns1 = fbm_tile(S, 4, 5, 201, aniso_x=1.0, aniso_y=2.0)
    ns2 = fbm_tile(S, 16, 4, 211)
    ns3 = fbm_tile(S, 48, 3, 223)
    sediment = 0.5 + 0.5 * np.sin((yy * 14.0 + ns1 * 2.2) * math.pi)
    # Large dressed ashlar monolithic courses (2x4 subtle architectural seams, NOT small bricks)
    cy = (yy * 4.0) % 1.0
    ic_y = np.floor(yy * 4.0).astype(np.int32)
    cx = (xx * 2.0 + (ic_y % 2) * 0.5) % 1.0
    ic_x = np.floor(xx * 2.0 + (ic_y % 2) * 0.5).astype(np.int32)
    ashlar_tone = _hash2_tile(ic_x, ic_y, 4, 239)
    d_ash = np.minimum(np.minimum(cx, 1.0 - cx) * 2.0, np.minimum(cy, 1.0 - cy))
    aseam = np.clip((0.010 - d_ash) / 0.010, 0.0, 1.0)
    ao_s = np.clip(1.0 - aseam * 0.36 - (1.0 - ns2) * 0.08, 0.52, 1.0)
    sr = 0.68 + (ashlar_tone - 0.5) * 0.045 + (sediment - 0.5) * 0.055 + (ns1 - 0.5) * 0.075 - (1.0 - ns3) * 0.03
    sg = 0.59 + (ashlar_tone - 0.5) * 0.040 + (sediment - 0.5) * 0.050 + (ns1 - 0.5) * 0.068 - (1.0 - ns3) * 0.03
    sb = 0.46 + (ashlar_tone - 0.5) * 0.034 + (sediment - 0.5) * 0.042 + (ns1 - 0.5) * 0.058 - (1.0 - ns3) * 0.025
    sr *= (1.0 - aseam * 0.34)
    sg *= (1.0 - aseam * 0.36)
    sb *= (1.0 - aseam * 0.38)
    s_bc = np.stack([sr, sg, sb], axis=2) * (0.88 + 0.12 * ao_s[:, :, None])
    s_rgh = np.clip(0.50 + 0.16 * (1.0 - ns2) + 0.08 * ns3 + 0.24 * aseam, 0.34, 0.86)
    s_met = np.full((S, S), 0.01, dtype=np.float32)
    s_h = 0.62 - aseam * 0.45 + sediment * 0.07 + ns2 * 0.10 + ns3 * 0.06
    tex["sandstone"] = {
        "bc": _save_rgb(s_bc, TEX_CACHE / "dojo_sandstone_bc.jpg", 88),
        "orm": _save_orm(ao_s, s_rgh, s_met, TEX_CACHE / "dojo_sandstone_orm.jpg", 86),
        "n": _save_normal(s_h, TEX_CACHE / "dojo_sandstone_n.jpg", 2.6, 92),
    }

    # ------------------------------------------------------------------
    # 3. Honed Dark Coruscant Slate / Nero Marquina Marble (1024x1024)
    # ------------------------------------------------------------------
    nd1 = fbm_tile(S, 4, 5, 307)
    nd2 = fbm_tile(S, 12, 4, 317)
    nd3 = fbm_tile(S, 36, 3, 331)
    dwarp = xx * 2.5 + yy * 1.8 + 1.9 * nd1 + 0.55 * nd2
    dvein_s = np.clip(1.0 - np.abs(np.sin(dwarp * math.pi)) * 12.0, 0.0, 1.0) ** 2.6
    dvein_g = np.clip(1.0 - np.abs(np.sin((xx * 3.5 - yy * 3.0 + 2.2 * nd2) * math.pi)) * 14.0, 0.0, 1.0) ** 3.0
    dgx = (xx * 4.0) % 1.0
    dgy = (yy * 4.0) % 1.0
    d_se = np.minimum(np.minimum(dgx, 1.0 - dgx), np.minimum(dgy, 1.0 - dgy))
    dgrout = np.clip((0.011 - d_se) / 0.011, 0.0, 1.0)
    ao_d = np.clip(1.0 - dgrout * 0.45, 0.45, 1.0)
    dr = 0.115 + 0.045 * nd1 + 0.24 * dvein_s + 0.34 * dvein_g
    dg = 0.120 + 0.045 * nd1 + 0.23 * dvein_s + 0.26 * dvein_g
    db = 0.138 + 0.050 * nd1 + 0.24 * dvein_s + 0.14 * dvein_g
    d_bc = np.stack([dr, dg, db], axis=2) * (1.0 - dgrout[:, :, None] * 0.52)
    d_rgh = np.clip(0.20 + 0.16 * (1.0 - nd1) + 0.10 * nd3 + 0.36 * dgrout, 0.13, 0.72)
    d_met = np.full((S, S), 0.06, dtype=np.float32)
    d_h = 0.62 - dgrout * 0.48 + nd2 * 0.08 + dvein_s * 0.05 + nd3 * 0.04
    tex["dark_slate"] = {
        "bc": _save_rgb(d_bc, TEX_CACHE / "dojo_dark_slate_bc.jpg", 88),
        "orm": _save_orm(ao_d, d_rgh, d_met, TEX_CACHE / "dojo_dark_slate_orm.jpg", 86),
        "n": _save_normal(d_h, TEX_CACHE / "dojo_dark_slate_n.jpg", 2.5, 92),
    }

    # ------------------------------------------------------------------
    # 4. Brushed Coruscant Jedi Temple Antique Bronze (512x512)
    # ------------------------------------------------------------------
    M = 512
    yy_m, xx_m = np.mgrid[0:M, 0:M].astype(np.float32) / float(M)
    nb1 = fbm_tile(M, 6, 4, 401)
    nb2 = fbm_tile(M, 24, 3, 419)
    brush_b = _vnoise_tile(M, 16, 431, aniso_x=1.0, aniso_y=12.0) * 0.65 + _vnoise_tile(M, 32, 439, aniso_x=1.0, aniso_y=14.0) * 0.35
    patina = np.clip((nb1 - 0.58) * 2.5, 0.0, 1.0)
    polish = np.clip((0.52 - nb2) * 2.2, 0.0, 1.0)
    br_r = 0.66 - 0.18 * patina + 0.11 * polish + (brush_b - 0.5) * 0.07
    br_g = 0.50 - 0.13 * patina + 0.09 * polish + (brush_b - 0.5) * 0.055
    br_b = 0.24 - 0.05 * patina + 0.05 * polish + (brush_b - 0.5) * 0.03
    ao_b = np.clip(1.0 - patina * 0.22, 0.72, 1.0)
    b_bc = np.stack([br_r, br_g, br_b], axis=2)
    b_rgh = np.clip(0.22 + 0.24 * patina - 0.08 * polish + (1.0 - brush_b) * 0.10, 0.14, 0.56)
    b_met = np.clip(0.94 - 0.22 * patina, 0.66, 0.98)
    b_h = 0.50 + brush_b * 0.20 + nb2 * 0.12 - patina * 0.10
    tex["bronze"] = {
        "bc": _save_rgb(b_bc, TEX_CACHE / "dojo_bronze_bc.jpg", 90),
        "orm": _save_orm(ao_b, b_rgh, b_met, TEX_CACHE / "dojo_bronze_orm.jpg", 88),
        "n": _save_normal(b_h, TEX_CACHE / "dojo_bronze_n.png", 2.0),
    }

    # ------------------------------------------------------------------
    # 5. Dark Oil-Rubbed Temple Bronze (512x512)
    # ------------------------------------------------------------------
    db_r = 0.28 - 0.08 * patina + 0.08 * polish + (brush_b - 0.5) * 0.04
    db_g = 0.21 - 0.06 * patina + 0.06 * polish + (brush_b - 0.5) * 0.03
    db_b = 0.12 - 0.03 * patina + 0.04 * polish + (brush_b - 0.5) * 0.02
    db_bc = np.stack([db_r, db_g, db_b], axis=2)
    db_rgh = np.clip(0.26 + 0.22 * patina + (1.0 - brush_b) * 0.09, 0.16, 0.58)
    db_met = np.clip(0.88 - 0.18 * patina, 0.62, 0.95)
    tex["dark_bronze"] = {
        "bc": _save_rgb(db_bc, TEX_CACHE / "dojo_dark_bronze_bc.jpg", 90),
        "orm": _save_orm(ao_b, db_rgh, db_met, TEX_CACHE / "dojo_dark_bronze_orm.jpg", 88),
        "n": tex["bronze"]["n"],
    }

    # ------------------------------------------------------------------
    # 6. Dark Anodized Republic Durasteel Blast-Shutter Armor (512x512)
    # ------------------------------------------------------------------
    nm1 = fbm_tile(M, 6, 4, 503)
    nm2 = fbm_tile(M, 24, 3, 521)
    brush_d = _vnoise_tile(M, 14, 541, aniso_x=10.0, aniso_y=1.0)
    pgx = (xx_m * 4.0) % 1.0
    pgy = (yy_m * 4.0) % 1.0
    p_edge = np.minimum(np.minimum(pgx, 1.0 - pgx), np.minimum(pgy, 1.0 - pgy))
    pseam = np.clip((0.022 - p_edge) / 0.022, 0.0, 1.0)
    pwear = np.clip((0.055 - np.abs(p_edge - 0.026)) / 0.036, 0.0, 1.0) * np.clip((nm2 - 0.48) * 2.4, 0.0, 1.0)
    rivets = np.zeros((M, M), dtype=np.float32)
    for rx, ry in [(0.08, 0.08), (0.92, 0.08), (0.08, 0.92), (0.92, 0.92)]:
        dist = np.sqrt((pgx - rx) ** 2 + (pgy - ry) ** 2)
        rivets = np.maximum(rivets, np.clip((0.024 - dist) / 0.012, 0.0, 1.0))
    dlum = (0.165 + (nm1 - 0.5) * 0.055 + (brush_d - 0.5) * 0.035) * (1.0 - pseam * 0.58) + pwear * 0.14
    dur_bc = np.stack([dlum * 0.92, dlum * 0.97, dlum * 1.06], axis=2)
    ao_dur = np.clip(1.0 - pseam * 0.52 - rivets * 0.25, 0.35, 1.0)
    dur_rgh = np.clip(0.32 + 0.14 * nm1 + 0.26 * pseam - 0.14 * pwear, 0.16, 0.82)
    dur_met = np.clip(0.84 - 0.45 * pseam + 0.10 * pwear, 0.28, 0.96)
    dur_h = 0.65 - pseam * 0.52 - rivets * 0.22 + brush_d * 0.08 + nm2 * 0.08
    tex["durasteel"] = {
        "bc": _save_rgb(dur_bc, TEX_CACHE / "dojo_durasteel_bc.jpg", 88),
        "orm": _save_orm(ao_dur, dur_rgh, dur_met, TEX_CACHE / "dojo_durasteel_orm.jpg", 86),
        "n": _save_normal(dur_h, TEX_CACHE / "dojo_durasteel_n.png", 3.0),
    }

    # ------------------------------------------------------------------
    # 7. Coruscant Dusk-Amber Stained Window Glass (512x1024 Albedo + Emissive)
    # ------------------------------------------------------------------
    W_w, H_w = 512, 1024
    wy, wx = np.mgrid[0:H_w, 0:W_w].astype(np.float32)
    u_w = wx / float(W_w)
    v_w = 1.0 - wy / float(H_w)  # 0 at bottom sill, 1 at top arch
    wn = fbm_tile(W_w, 6, 4, 601)
    wn_tall = np.vstack([wn, np.flipud(wn)])

    # Iconic Episode III Coruscant sunset sky: luminous honey-gold horizon -> burnished amber-copper mid -> warm twilight umber-gold arch (ZERO pink/magenta!)
    horiz = np.exp(-((v_w - 0.28) / 0.30) ** 2)
    mid_g = np.exp(-((v_w - 0.58) / 0.32) ** 2)
    sky_r = np.clip(0.96 * horiz + 0.78 * mid_g + 0.32 * v_w + 0.16, 0.20, 1.0)
    sky_g = np.clip(0.66 * horiz + 0.44 * mid_g + 0.17 * v_w + 0.08, 0.11, 0.86)
    sky_b = np.clip(0.22 * horiz + 0.14 * mid_g + 0.09 * v_w + 0.04, 0.04, 0.32)
    # Soft Coruscant high-altitude dusk cloud bands
    clouds = np.clip(np.sin((v_w * 9.0 + wn_tall * 2.0) * math.pi) * 0.5 + 0.5, 0.0, 1.0)
    sky_r = np.clip(sky_r * (0.88 + 0.20 * clouds), 0.0, 1.0)
    sky_g = np.clip(sky_g * (0.84 + 0.22 * clouds), 0.0, 1.0)
    sky_b = np.clip(sky_b * (0.84 + 0.18 * clouds), 0.0, 1.0)

    # Subtle distant Coruscant stepped architectural skyscraper silhouettes hazy in the golden dusk (v < 0.28)
    spire_h = np.full(W_w, 0.06, dtype=np.float32)
    for sx_c, sw_c, sh_c in [
        (0.09, 0.065, 0.20), (0.19, 0.042, 0.26), (0.31, 0.075, 0.17),
        (0.43, 0.048, 0.24), (0.55, 0.078, 0.21), (0.67, 0.044, 0.27),
        (0.79, 0.068, 0.19), (0.91, 0.052, 0.24),
    ]:
        in_tower = (np.abs(u_w[0] - sx_c) < sw_c * 0.5).astype(np.float32)
        in_crown = (np.abs(u_w[0] - sx_c) < sw_c * 0.22).astype(np.float32)
        spire_h = np.maximum(spire_h, in_tower * (sh_c * 0.78) + in_crown * (sh_c * 0.22))
    in_spire = (v_w < spire_h[None, :]).astype(np.float32)
    # Soft atmospheric dusk haze blend (silhouetted warm bronze-umber skyscrapers, not harsh black triangles)
    sky_r = sky_r * (1.0 - in_spire * 0.48) + 0.34 * in_spire * 0.48
    sky_g = sky_g * (1.0 - in_spire * 0.54) + 0.17 * in_spire * 0.54
    sky_b = sky_b * (1.0 - in_spire * 0.52) + 0.08 * in_spire * 0.52

    # Delicate frosted stained-glass leaded mullion bevels
    lead_v = np.clip((0.012 - np.minimum((u_w * 8.0) % 1.0, 1.0 - (u_w * 8.0) % 1.0)) / 0.012, 0.0, 1.0)
    lead_h = np.clip((0.009 - np.minimum((v_w * 14.0) % 1.0, 1.0 - (v_w * 14.0) % 1.0)) / 0.009, 0.0, 1.0)
    lead = np.maximum(lead_v, lead_h)
    glass_rgb = np.stack([sky_r, sky_g, sky_b], axis=2) * (1.0 - lead[:, :, None] * 0.55)
    glass_emi = np.clip(glass_rgb * 1.05, 0.0, 1.0) * (1.0 - lead[:, :, None] * 0.85)
    tex["dusk_window"] = {
        "bc": _save_rgb(glass_rgb, TEX_CACHE / "dojo_dusk_window_bc.jpg", 90),
        "emi": _save_rgb(glass_emi, TEX_CACHE / "dojo_dusk_window_emi.jpg", 90),
    }

    # ------------------------------------------------------------------
    # 8. Precision-Machined Satin Brushed Titanium (Training Remote, 512x512)
    # ------------------------------------------------------------------
    nt1 = fbm_tile(M, 6, 4, 701)
    nt2 = fbm_tile(M, 24, 3, 719)
    # Fine circumferential satin lathe-turn micro-grain along U (xx_m)
    lathe = (
        _vnoise_tile(M, 12, 733, aniso_x=1.0, aniso_y=8.0) * 0.55
        + _vnoise_tile(M, 32, 743, aniso_x=1.0, aniso_y=12.0) * 0.45
    )
    # Clean continuous machined panel seam lines (fine crisp grooves, NO broken dashes!)
    tgx = (xx_m * 4.0) % 1.0
    tgy = (yy_m * 4.0) % 1.0
    dx_t = np.minimum(tgx, 1.0 - tgx)
    dy_t = np.minimum(tgy, 1.0 - tgy)
    tseam = np.clip((0.008 - np.minimum(dx_t, dy_t)) / 0.008, 0.0, 1.0)
    twear = np.clip((0.024 - np.abs(np.minimum(dx_t, dy_t) - 0.012)) / 0.018, 0.0, 1.0)
    tlum = (0.64 + (lathe - 0.5) * 0.055 + (nt1 - 0.5) * 0.045) * (1.0 - tseam * 0.50) + twear * 0.055
    ti_bc = np.stack([tlum * 0.94, tlum * 0.97, tlum * 1.02], axis=2)
    ao_ti = np.clip(1.0 - tseam * 0.45, 0.50, 1.0)
    ti_rgh = np.clip(0.20 + (1.0 - lathe) * 0.09 + nt2 * 0.06 + tseam * 0.34 - twear * 0.06, 0.12, 0.72)
    ti_met = np.clip(0.92 - tseam * 0.42 - nt1 * 0.04, 0.40, 0.97)
    # Very restrained normal height so satin titanium looks sleek & machined, NOT corrugated!
    ti_h = 0.65 - tseam * 0.42 + lathe * 0.035 + nt2 * 0.025
    tex["remote_titanium"] = {
        "bc": _save_rgb(ti_bc, TEX_CACHE / "remote_titanium_bc.jpg", 92),
        "orm": _save_orm(ao_ti, ti_rgh, ti_met, TEX_CACHE / "remote_titanium_orm.jpg", 90),
        "n": _save_normal(ti_h, TEX_CACHE / "remote_titanium_n.png", 1.15),
    }

    # ------------------------------------------------------------------
    # 9. Holocron Pedestal Golden-Cyan Force Rune Strip Texture (256x512)
    # ------------------------------------------------------------------
    rw, rh = 256, 512
    im_rbc = Image.new("RGB", (rw, rh), (16, 26, 30))
    im_remi = Image.new("RGB", (rw, rh), (0, 0, 0))
    dr_b = ImageDraw.Draw(im_rbc)
    dr_e = ImageDraw.Draw(im_remi)
    # Outer golden-cyan glowing conduit border + stylized Jedi Force rune glyphs
    gold_cyan = (118, 232, 214)
    warm_gold = (248, 212, 118)
    dr_b.rectangle([28, 12, rw - 28, rh - 12], outline=warm_gold, width=6)
    dr_e.rectangle([28, 12, rw - 28, rh - 12], outline=warm_gold, width=6)
    # Vertical center power line
    dr_b.line([(rw // 2, 26), (rw // 2, rh - 26)], fill=(60, 190, 215), width=6)
    dr_e.line([(rw // 2, 26), (rw // 2, rh - 26)], fill=(60, 190, 215), width=6)
    # 7 distinct geometric Jedi Force glyphs along the vertical channel
    for idx in range(7):
        cy_g = 56 + idx * 66
        col = gold_cyan if idx % 2 == 0 else warm_gold
        # Diamond medallion + angled wing strokes
        pts = [(rw // 2, cy_g - 20), (rw // 2 + 38, cy_g), (rw // 2, cy_g + 20), (rw // 2 - 38, cy_g)]
        dr_b.polygon(pts, outline=col, width=7)
        dr_e.polygon(pts, outline=col, width=7)
        if idx % 3 != 1:
            dr_b.line([(rw // 2 - 58, cy_g - 14), (rw // 2 - 32, cy_g), (rw // 2 - 58, cy_g + 14)], fill=warm_gold, width=6)
            dr_e.line([(rw // 2 - 58, cy_g - 14), (rw // 2 - 32, cy_g), (rw // 2 - 58, cy_g + 14)], fill=warm_gold, width=6)
            dr_b.line([(rw // 2 + 58, cy_g - 14), (rw // 2 + 32, cy_g), (rw // 2 + 58, cy_g + 14)], fill=warm_gold, width=6)
            dr_e.line([(rw // 2 + 58, cy_g - 14), (rw // 2 + 32, cy_g), (rw // 2 + 58, cy_g + 14)], fill=warm_gold, width=6)
        else:
            dr_b.ellipse([rw // 2 - 14, cy_g - 14, rw // 2 + 14, cy_g + 14], fill=gold_cyan)
            dr_e.ellipse([rw // 2 - 14, cy_g - 14, rw // 2 + 14, cy_g + 14], fill=gold_cyan)
    im_rbc.save(TEX_CACHE / "pedestal_rune_bc.jpg", format="JPEG", quality=92)
    im_remi.save(TEX_CACHE / "pedestal_rune_emi.jpg", format="JPEG", quality=92)
    tex["pedestal_rune"] = {
        "bc": str(TEX_CACHE / "pedestal_rune_bc.jpg"),
        "emi": str(TEX_CACHE / "pedestal_rune_emi.jpg"),
    }

    return tex


# ==============================================================================
# BLENDER SCENE, PBR MATERIAL & BMESH MODELING HELPERS
# ==============================================================================

def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def _get_or_create_gltf_ao_group() -> bpy.types.NodeTree:
    name = "glTF Material Output"
    ng = bpy.data.node_groups.get(name)
    if ng is None:
        ng = bpy.data.node_groups.new(name, "ShaderNodeTree")
        if hasattr(ng, "interface"):
            ng.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    return ng


def _load_packed(path: str, colorspace: str = "sRGB") -> bpy.types.Image:
    im = bpy.data.images.load(path, check_existing=True)
    im.colorspace_settings.name = colorspace
    try:
        im.pack()
    except Exception:
        pass
    return im


def make_pbr_mat(
    name: str,
    tex_set: dict[str, str] | None = None,
    *,
    base_color=(1.0, 1.0, 1.0, 1.0),
    roughness: float = 0.42,
    metallic: float = 0.0,
    normal_strength: float = 0.95,
    emi_color=None,
    emi_strength: float = 0.0,
    double_sided: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    if mat.node_tree is None:
        mat.use_nodes = True
    if hasattr(mat, "use_backface_culling"):
        mat.use_backface_culling = not double_sided
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic

    if tex_set:
        if "bc" in tex_set:
            t_bc = nt.nodes.new("ShaderNodeTexImage")
            t_bc.image = _load_packed(tex_set["bc"], "sRGB")
            if base_color[:3] != (1.0, 1.0, 1.0):
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = "RGBA"
                mix.blend_type = "MULTIPLY"
                mix.inputs["Factor"].default_value = 1.0
                mix.inputs["B"].default_value = base_color
                nt.links.new(t_bc.outputs["Color"], mix.inputs["A"])
                nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
            else:
                nt.links.new(t_bc.outputs["Color"], bsdf.inputs["Base Color"])
        if "orm" in tex_set:
            t_orm = nt.nodes.new("ShaderNodeTexImage")
            t_orm.image = _load_packed(tex_set["orm"], "Non-Color")
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
            gltf_ng = _get_or_create_gltf_ao_group()
            gltf_node = nt.nodes.new("ShaderNodeGroup")
            gltf_node.node_tree = gltf_ng
            if "Occlusion" in gltf_node.inputs:
                nt.links.new(sep.outputs["Red"], gltf_node.inputs["Occlusion"])
        if "n" in tex_set:
            t_n = nt.nodes.new("ShaderNodeTexImage")
            t_n.image = _load_packed(tex_set["n"], "Non-Color")
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_strength
            nt.links.new(t_n.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        if "emi" in tex_set:
            t_e = nt.nodes.new("ShaderNodeTexImage")
            t_e.image = _load_packed(tex_set["emi"], "sRGB")
            nt.links.new(t_e.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = max(emi_strength, 1.5)

    if emi_color is not None and emi_strength > 0.0 and not (tex_set and "emi" in tex_set):
        bsdf.inputs["Emission Color"].default_value = (emi_color[0], emi_color[1], emi_color[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emi_strength

    return mat


def _xform(loc=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0), scale=(1.0, 1.0, 1.0)) -> Matrix:
    return (
        Matrix.Translation(Vector(loc))
        @ Euler(rot, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
    )


def _merge_bm(dst: bmesh.types.BMesh, src: bmesh.types.BMesh, matrix: Matrix | None = None) -> None:
    if matrix is not None:
        bmesh.ops.transform(src, matrix=matrix, verts=list(src.verts))
    bmesh.ops.recalc_face_normals(src, faces=list(src.faces))
    uv_src = src.loops.layers.uv.active
    uv_dst = dst.loops.layers.uv.verify()
    vmap = {v: dst.verts.new(v.co) for v in src.verts}
    for f in src.faces:
        try:
            nf = dst.faces.new([vmap[v] for v in f.verts])
            nf.material_index = f.material_index
            nf.smooth = f.smooth
            if uv_src is not None:
                for l_src, l_dst in zip(f.loops, nf.loops):
                    l_dst[uv_dst].uv = l_src[uv_src].uv.copy()
        except ValueError:
            pass
    src.free()


def bm_apply_box_uv(bm: bmesh.types.BMesh, scale: float = 0.5, overwrite_existing: bool = False) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        if not overwrite_existing:
            # Skip faces that already carry explicit non-zero UVs
            has_uv = any(abs(lp[uv_layer].uv.x) > 1e-6 or abs(lp[uv_layer].uv.y) > 1e-6 for lp in f.loops)
            if has_uv:
                continue
        n = f.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        for lp in f.loops:
            co = lp.vert.co
            if ax == 0:
                u, v = co.y * scale, co.z * scale
            elif ax == 1:
                u, v = co.x * scale, co.z * scale
            else:
                u, v = co.x * scale, co.y * scale
            lp[uv_layer].uv = (u, v)


def bm_split_sharp_edges(bm: bmesh.types.BMesh, angle_deg: float = 42.0) -> None:
    """Split sharp edges & flat-to-smooth boundaries so glTF normals stay crisp without mushy shading."""
    thresh = math.radians(angle_deg)
    to_split = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            f0, f1 = e.link_faces[0], e.link_faces[1]
            if (not f0.smooth) or (not f1.smooth):
                to_split.append(e)
            else:
                ang = e.calc_face_angle(0.0)
                if ang > thresh:
                    to_split.append(e)
    if to_split:
        bmesh.ops.split_edges(bm, edges=to_split)


def finalize_mesh_obj(name: str, bm: bmesh.types.BMesh, mats: list[bpy.types.Material], uv_scale: float = 0.45, split_angle: float = 42.0, parent=None) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm_apply_box_uv(bm, scale=uv_scale, overwrite_existing=False)
    bm_split_sharp_edges(bm, angle_deg=split_angle)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    for m in mats:
        obj.data.materials.append(m)
    if parent is not None:
        obj.parent = parent
    return obj


def bm_add_box(bm: bmesh.types.BMesh, size, mtx: Matrix, mat: int, bevel: float = 0.012, segs: int = 2, smooth: bool = True) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    for v in tmp.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel > 0.0:
        bmesh.ops.bevel(tmp, geom=list(tmp.edges), offset=bevel, segments=segs, affect="EDGES", clamp_overlap=True)
    for f in tmp.faces:
        f.material_index = mat
        f.smooth = smooth and (bevel > 0.0)
    _merge_bm(bm, tmp, mtx)


def bm_add_revolved_profile(
    bm: bmesh.types.BMesh,
    profile_rz: list[tuple[float, float]],
    segs: int,
    mat: int,
    *,
    mtx: Matrix | None = None,
    close_loop: bool = False,
    cap_bot: bool = False,
    cap_top: bool = False,
    smooth: bool = True,
    rot_offset: float = 0.0,
    uv_scale: float = 0.5,
    fixed_u_repeats: float | None = None,
) -> None:
    """Revolve an ordered list of (radius, z) profile points cleanly around Z axis."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    rings = []
    # Compute cumulative arc length along profile for seamless V mapping
    arc_v = [0.0]
    for i in range(1, len(profile_rz)):
        dr = profile_rz[i][0] - profile_rz[i - 1][0]
        dz = profile_rz[i][1] - profile_rz[i - 1][1]
        arc_v.append(arc_v[-1] + math.hypot(dr, dz))

    for r, z in profile_rz:
        ring = []
        for i in range(segs):
            a = rot_offset + (i / float(segs)) * math.tau
            ring.append(tmp.verts.new((math.cos(a) * r, math.sin(a) * r, z)))
        rings.append(ring)

    n_pairs = len(rings) if close_loop else len(rings) - 1
    for p in range(n_pairs):
        p_next = (p + 1) % len(rings)
        r0, r1 = rings[p], rings[p_next]
        rad_avg = 0.5 * (profile_rz[p][0] + profile_rz[p_next][0])
        u_circ = fixed_u_repeats if fixed_u_repeats is not None else max(1.0, math.tau * rad_avg * uv_scale)
        v0 = arc_v[p] * uv_scale
        v1 = (arc_v[p_next] if p_next > p else arc_v[p] + math.hypot(profile_rz[p_next][0] - profile_rz[p][0], profile_rz[p_next][1] - profile_rz[p][1])) * uv_scale
        for i in range(segs):
            j = (i + 1) % segs
            u0 = (i / float(segs)) * u_circ
            u1 = ((i + 1) / float(segs)) * u_circ
            try:
                f = tmp.faces.new([r0[i], r0[j], r1[j], r1[i]])
                f.material_index = mat
                f.smooth = smooth
                uvs = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
                for lp, uv in zip(f.loops, uvs):
                    lp[uv_l].uv = uv
            except ValueError:
                pass

    if cap_bot and profile_rz[0][0] > 1e-5:
        c_v = tmp.verts.new((0.0, 0.0, profile_rz[0][1]))
        r0 = rings[0]
        for i in range(segs):
            j = (i + 1) % segs
            f = tmp.faces.new([c_v, r0[j], r0[i]])
            f.material_index = mat
            f.smooth = False
            for lp in f.loops:
                lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)
    if cap_top and profile_rz[-1][0] > 1e-5:
        c_v = tmp.verts.new((0.0, 0.0, profile_rz[-1][1]))
        r1 = rings[-1]
        for i in range(segs):
            j = (i + 1) % segs
            f = tmp.faces.new([c_v, r1[i], r1[j]])
            f.material_index = mat
            f.smooth = False
            for lp in f.loops:
                lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)

    _merge_bm(bm, tmp, mtx)


def bm_add_fluted_shaft(
    bm: bmesh.types.BMesh,
    r_bot: float,
    r_top: float,
    z_bot: float,
    z_top: float,
    flutes: int,
    flute_depth: float,
    mat: int,
    *,
    mtx: Matrix | None = None,
    z_steps: int = 6,
    uv_scale: float = 0.45,
) -> None:
    """True 3D concave-fluted classical Jedi Temple sandstone shaft (3 verts per flute: fillet-trough-fillet)."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    pts_per_flute = 3
    segs = flutes * pts_per_flute
    rings = []
    for zi in range(z_steps + 1):
        t = zi / float(z_steps)
        # Subtle classical entasis bulge
        entasis = math.sin(t * math.pi) * (r_bot * 0.018)
        r_base = r_bot * (1.0 - t) + r_top * t + entasis
        # Taper flutes smoothly to flush at very top and bottom ends
        end_fade = min(1.0, min(t / 0.08, (1.0 - t) / 0.08))
        fd = flute_depth * end_fade
        z = z_bot + (z_top - z_bot) * t
        ring = []
        for i in range(segs):
            a = (i / float(segs)) * math.tau
            sub = i % pts_per_flute
            # 0 = crisp ridge fillet, 1 = deep concave trough, 2 = ridge fillet
            r_cur = (r_base - fd) if sub == 1 else r_base
            ring.append(tmp.verts.new((math.cos(a) * r_cur, math.sin(a) * r_cur, z)))
        rings.append(ring)

    u_circ = max(1.0, math.tau * 0.5 * (r_bot + r_top) * uv_scale)
    for zi in range(z_steps):
        r0, r1 = rings[zi], rings[zi + 1]
        v0 = (z_bot + (z_top - z_bot) * (zi / float(z_steps))) * uv_scale
        v1 = (z_bot + (z_top - z_bot) * ((zi + 1) / float(z_steps))) * uv_scale
        for i in range(segs):
            j = (i + 1) % segs
            u0 = (i / float(segs)) * u_circ
            u1 = ((i + 1) / float(segs)) * u_circ
            f = tmp.faces.new([r0[i], r0[j], r1[j], r1[i]])
            f.material_index = mat
            f.smooth = True
            for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                lp[uv_l].uv = uv
    _merge_bm(bm, tmp, mtx)


def bm_add_extruded_poly_2d(
    bm: bmesh.types.BMesh,
    pts_xy: list[tuple[float, float]],
    z_bot: float,
    z_top: float,
    mat: int,
    *,
    bevel_inset: float = 0.0,
    bevel_dz: float = 0.0,
    uv_scale: float = 0.5,
) -> None:
    """Extrude a clean 2D contour polygon (handles concave shapes via ear-clipping / Blender tessellation)."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    bot_v = [tmp.verts.new((x, y, z_bot)) for x, y in pts_xy]
    z_mid = z_top - bevel_dz if bevel_dz > 0.0 else z_top
    mid_v = [tmp.verts.new((x, y, z_mid)) for x, y in pts_xy]

    n = len(pts_xy)
    for i in range(n):
        j = (i + 1) % n
        f = tmp.faces.new([bot_v[i], bot_v[j], mid_v[j], mid_v[i]])
        f.material_index = mat
        f.smooth = False

    if bevel_inset > 0.0 and bevel_dz > 0.0:
        # Compute inward vertex offset along averaged edge normals
        top_v = []
        for i in range(n):
            p_prev = Vector((pts_xy[(i - 1) % n][0], pts_xy[(i - 1) % n][1]))
            p_cur = Vector((pts_xy[i][0], pts_xy[i][1]))
            p_next = Vector((pts_xy[(i + 1) % n][0], pts_xy[(i + 1) % n][1]))
            e0 = (p_cur - p_prev)
            e1 = (p_next - p_cur)
            if e0.length > 1e-6:
                e0.normalize()
            if e1.length > 1e-6:
                e1.normalize()
            n0 = Vector((-e0.y, e0.x))
            n1 = Vector((-e1.y, e1.x))
            nb = n0 + n1
            if nb.length > 1e-6:
                nb.normalize()
            top_v.append(tmp.verts.new((p_cur.x + nb.x * bevel_inset, p_cur.y + nb.y * bevel_inset, z_top)))
        for i in range(n):
            j = (i + 1) % n
            f = tmp.faces.new([mid_v[i], mid_v[j], top_v[j], top_v[i]])
            f.material_index = mat
            f.smooth = True
        cap_ring = top_v
    else:
        cap_ring = mid_v

    try:
        top_f = tmp.faces.new(cap_ring)
        top_f.material_index = mat
        top_f.smooth = False
        bmesh.ops.triangulate(tmp, faces=[top_f], quad_method="BEAUTY", ngon_method="EAR_CLIP")
    except ValueError:
        pass

    for f in tmp.faces:
        f.material_index = mat
        for lp in f.loops:
            lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)
    _merge_bm(bm, tmp)


def bm_add_curved_ribbon_2d(
    bm: bmesh.types.BMesh,
    outer_pts: list[tuple[float, float]],
    inner_pts: list[tuple[float, float]],
    z_bot: float,
    z_top: float,
    mat: int,
    *,
    uv_scale: float = 0.65,
) -> None:
    """Extrudes a crisp, zero-artifact curved 2D wing ribbon defined by paired outer/inner stations with top bevel."""
    assert len(outer_pts) == len(inner_pts) and len(outer_pts) >= 3
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    n = len(outer_pts)
    z_bevel = z_bot + (z_top - z_bot) * 0.65

    ob, om, ot = [], [], []
    ib, im_, it = [], [], []
    for k in range(n):
        ox, oy = outer_pts[k]
        ix, iy = inner_pts[k]
        ob.append(tmp.verts.new((ox, oy, z_bot)))
        om.append(tmp.verts.new((ox, oy, z_bevel)))
        ib.append(tmp.verts.new((ix, iy, z_bot)))
        im_.append(tmp.verts.new((ix, iy, z_bevel)))
        # Subtle inward chamfer toward ribbon centerline for crisp top highlight
        dx, dy = ix - ox, iy - oy
        d_len = math.hypot(dx, dy)
        if d_len > 0.012:
            f_in = min(0.18, 0.008 / d_len)
        else:
            f_in = 0.0
        ot.append(tmp.verts.new((ox + dx * f_in, oy + dy * f_in, z_top)))
        it.append(tmp.verts.new((ix - dx * f_in, iy - dy * f_in, z_top)))

    for k in range(n - 1):
        # Top flat face, outer & inner chamfer slopes, outer & inner vertical sides
        for quad, sm in [
            ([ot[k], ot[k + 1], it[k + 1], it[k]], False),
            ([om[k], om[k + 1], ot[k + 1], ot[k]], True),
            ([it[k], it[k + 1], im_[k + 1], im_[k]], True),
            ([ob[k], ob[k + 1], om[k + 1], om[k]], False),
            ([im_[k], im_[k + 1], ib[k + 1], ib[k]], False),
        ]:
            try:
                f = tmp.faces.new(quad)
                f.material_index = mat
                f.smooth = sm
            except ValueError:
                pass
    # End caps (root and tip)
    for cap_q in [
        [ib[0], ob[0], om[0], im_[0]],
        [im_[0], om[0], ot[0], it[0]],
        [ob[-1], ib[-1], im_[-1], om[-1]],
        [om[-1], im_[-1], it[-1], ot[-1]],
    ]:
        try:
            f = tmp.faces.new(cap_q)
            f.material_index = mat
            f.smooth = False
        except ValueError:
            pass

    for f in tmp.faces:
        for lp in f.loops:
            lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)
    _merge_bm(bm, tmp)


def bm_add_curved_wall_arc(
    bm: bmesh.types.BMesh,
    r_in: float,
    r_out: float,
    a0: float,
    a1: float,
    z0_fn,
    z1_fn,
    segs: int,
    mat: int,
    *,
    cap_a0: bool = True,
    cap_a1: bool = True,
    cap_bot: bool = True,
    cap_top: bool = True,
    uv_scale: float = 0.28,
    explicit_uv_01: bool = False,
    uv_z_range: tuple[float, float] | None = None,
) -> None:
    """Builds a watertight curved cylindrical wall block with arbitrary Z_bot(u)/Z_top(u) arch profiles."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    in_b, in_t, out_b, out_t = [], [], [], []
    us = [i / float(segs) for i in range(segs + 1)]
    for u in us:
        a = a0 + (a1 - a0) * u
        ca, sa = math.cos(a), math.sin(a)
        zb = z0_fn(u) if callable(z0_fn) else float(z0_fn)
        zt = z1_fn(u) if callable(z1_fn) else float(z1_fn)
        if zt <= zb + 1e-4:
            zt = zb + 1e-4
        in_b.append(tmp.verts.new((ca * r_in, sa * r_in, zb)))
        in_t.append(tmp.verts.new((ca * r_in, sa * r_in, zt)))
        out_b.append(tmp.verts.new((ca * r_out, sa * r_out, zb)))
        out_t.append(tmp.verts.new((ca * r_out, sa * r_out, zt)))

    arc_len = abs(a1 - a0) * r_in
    for i in range(segs):
        u0, u1 = us[i], us[i + 1]
        uu0 = u0 if explicit_uv_01 else u0 * arc_len * uv_scale
        uu1 = u1 if explicit_uv_01 else u1 * arc_len * uv_scale
        zb0, zt0 = in_b[i].co.z, in_t[i].co.z
        zb1, zt1 = in_b[i + 1].co.z, in_t[i + 1].co.z

        if explicit_uv_01 and uv_z_range is not None:
            zr0, zr1 = uv_z_range
            dzr = max(zr1 - zr0, 1e-4)
            vb0, vt0 = (zb0 - zr0) / dzr, (zt0 - zr0) / dzr
            vb1, vt1 = (zb1 - zr0) / dzr, (zt1 - zr0) / dzr
        elif explicit_uv_01:
            vb0, vt0, vb1, vt1 = 0.0, 1.0, 0.0, 1.0
        else:
            vb0, vt0, vb1, vt1 = zb0 * uv_scale, zt0 * uv_scale, zb1 * uv_scale, zt1 * uv_scale

        # Inner face (facing arena center)
        fi = tmp.faces.new([in_b[i], in_t[i], in_t[i + 1], in_b[i + 1]])
        fi.material_index = mat
        fi.smooth = True
        for lp, uv in zip(fi.loops, [(uu0, vb0), (uu0, vt0), (uu1, vt1), (uu1, vb1)]):
            lp[uv_l].uv = uv

        # Outer face
        fo = tmp.faces.new([out_b[i], out_b[i + 1], out_t[i + 1], out_t[i]])
        fo.material_index = mat
        fo.smooth = True
        for lp, uv in zip(fo.loops, [(uu0, vb0), (uu1, vb1), (uu1, vt1), (uu0, vt0)]):
            lp[uv_l].uv = uv

        if cap_top:
            ft = tmp.faces.new([in_t[i], out_t[i], out_t[i + 1], in_t[i + 1]])
            ft.material_index = mat
            ft.smooth = False
            for lp in ft.loops:
                lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)
        if cap_bot:
            fb = tmp.faces.new([in_b[i], in_b[i + 1], out_b[i + 1], out_b[i]])
            fb.material_index = mat
            fb.smooth = False
            for lp in fb.loops:
                lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.y * uv_scale)

    if cap_a0:
        f0 = tmp.faces.new([in_b[0], out_b[0], out_t[0], in_t[0]])
        f0.material_index = mat
        f0.smooth = False
        for lp in f0.loops:
            lp[uv_l].uv = (math.hypot(lp.vert.co.x, lp.vert.co.y) * uv_scale, lp.vert.co.z * uv_scale)
    if cap_a1:
        f1 = tmp.faces.new([in_b[-1], in_t[-1], out_t[-1], out_b[-1]])
        f1.material_index = mat
        f1.smooth = False
        for lp in f1.loops:
            lp[uv_l].uv = (math.hypot(lp.vert.co.x, lp.vert.co.y) * uv_scale, lp.vert.co.z * uv_scale)

    _merge_bm(bm, tmp)


def bm_add_swept_tube(
    bm: bmesh.types.BMesh,
    centers: list[Vector],
    cross_section_2d: list[tuple[float, float]],
    mat: int,
    *,
    up_hint: Vector = Vector((0.0, 0.0, 1.0)),
    cap_start: bool = True,
    cap_end: bool = True,
    smooth: bool = True,
    uv_scale: float = 0.5,
) -> None:
    """Sweeps a multi-point 2D profile (side, normal) along a 3D spine curve."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    rings = []
    arc_s = [0.0]
    for i in range(1, len(centers)):
        arc_s.append(arc_s[-1] + (centers[i] - centers[i - 1]).length)

    n_cs = len(cross_section_2d)
    for idx, c in enumerate(centers):
        if idx == 0:
            tang = (centers[1] - centers[0]).normalized()
        elif idx == len(centers) - 1:
            tang = (centers[-1] - centers[-2]).normalized()
        else:
            tang = (centers[idx + 1] - centers[idx - 1]).normalized()

        # Construct orthonormal frame (side, up_n, tang)
        ref = up_hint
        if abs(tang.dot(ref)) > 0.96:
            ref = Vector((1.0, 0.0, 0.0))
        side = tang.cross(ref).normalized()
        up_n = side.cross(tang).normalized()

        ring = []
        for sx, ny in cross_section_2d:
            ring.append(tmp.verts.new(c + side * sx + up_n * ny))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        v0, v1 = arc_s[i] * uv_scale, arc_s[i + 1] * uv_scale
        for k in range(n_cs):
            kn = (k + 1) % n_cs
            f = tmp.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
            f.material_index = mat
            f.smooth = smooth
            u0, u1 = (k / float(n_cs)), ((k + 1) / float(n_cs))
            for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                lp[uv_l].uv = uv

    if cap_start:
        f = tmp.faces.new(list(reversed(rings[0])))
        f.material_index = mat
        f.smooth = False
    if cap_end:
        f = tmp.faces.new(rings[-1])
        f.material_index = mat
        f.smooth = False
    _merge_bm(bm, tmp)


def export_glb_and_stats(filepath: Path) -> dict:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    mat_names = set()
    min_pt = Vector((1e9, 1e9, 1e9))
    max_pt = Vector((-1e9, -1e9, -1e9))
    max_r_3d = 0.0
    max_r_xy = 0.0

    for obj in bpy.data.objects:
        if obj.type == "MESH":
            for slot in obj.material_slots:
                if slot.material:
                    mat_names.add(slot.material.name)
            ev = obj.evaluated_get(depsgraph)
            m = ev.to_mesh()
            m.calc_loop_triangles()
            total_tris += len(m.loop_triangles)
            mw = obj.matrix_world
            for v in m.vertices:
                w = mw @ v.co
                min_pt.x = min(min_pt.x, w.x); max_pt.x = max(max_pt.x, w.x)
                min_pt.y = min(min_pt.y, w.y); max_pt.y = max(max_pt.y, w.y)
                min_pt.z = min(min_pt.z, w.z); max_pt.z = max(max_pt.z, w.z)
                max_r_3d = max(max_r_3d, w.length)
                max_r_xy = max(max_r_xy, math.hypot(w.x, w.y))
            ev.to_mesh_clear()

    filepath.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(filepath),
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
        export_image_format="AUTO",
        export_image_quality=86,
        export_apply=True,
        export_cameras=False,
        export_lights=False,
    )
    size_bytes = filepath.stat().st_size
    size_mb = size_bytes / (1024.0 * 1024.0)
    with open(filepath, "rb") as fp:
        magic, version, glb_len = struct.unpack("<4sII", fp.read(12))
    assert magic == b"glTF" and version == 2, f"Invalid GLB header in {filepath}"

    info = {
        "path": str(filepath),
        "size_mb": size_mb,
        "tris": total_tris,
        "materials": sorted(mat_names),
        "blender_bounds_min": (round(min_pt.x, 4), round(min_pt.y, 4), round(min_pt.z, 4)),
        "blender_bounds_max": (round(max_pt.x, 4), round(max_pt.y, 4), round(max_pt.z, 4)),
        "max_r_3d": round(max_r_3d, 4),
        "max_r_xy": round(max_r_xy, 4),
    }
    print(
        f"[EXPORT OK] {filepath.name} | {size_mb:.2f} MB | {total_tris:,} tris | "
        f"Z=[{min_pt.z:.3f}, {max_pt.z:.3f}] | R_xy={max_r_xy:.3f} | R_3d={max_r_3d:.3f} | mats={len(mat_names)}"
    )
    return info


# ==============================================================================
# ASSET 1: TEMPLE LIGHTSABER DOJO ARENA (temple_lightsaber_dojo.glb)
# ==============================================================================

def _build_jedi_crest_inlay(bm: bmesh.types.BMesh, m_bronze: int, m_dark_bronze: int, m_slate: int) -> None:
    """Deeply detailed inlaid bronze Jedi Order Crest centerpiece (R = 2.15 m, flush at Z = 0.004 m)."""
    segs = 48
    # 1. Dark honed slate contrast medallion bed (R = 1.92 m, Z = 0.0012 m)
    tmp_c = bmesh.new()
    uv_l = tmp_c.loops.layers.uv.verify()
    ring = [tmp_c.verts.new((math.cos(i * math.tau / segs) * 1.94, math.sin(i * math.tau / segs) * 1.94, 0.0012)) for i in range(segs)]
    ctr = tmp_c.verts.new((0.0, 0.0, 0.0012))
    for i in range(segs):
        f = tmp_c.faces.new([ctr, ring[i], ring[(i + 1) % segs]])
        f.material_index = m_slate
        f.smooth = False
        for lp in f.loops:
            lp[uv_l].uv = (lp.vert.co.x * 0.35, lp.vert.co.y * 0.35)
    _merge_bm(bm, tmp_c)

    # 2. Concentric beveled bronze & dark-bronze outer medallion frame rings (R = 1.82..2.15 m)
    bm_add_revolved_profile(
        bm,
        [(1.82, 0.001), (1.83, 0.0045), (1.89, 0.0045), (1.90, 0.001)],
        segs, m_dark_bronze, smooth=True, uv_scale=0.7
    )
    bm_add_revolved_profile(
        bm,
        [(1.96, 0.0005), (1.98, 0.0052), (2.13, 0.0052), (2.15, 0.0005)],
        segs, m_bronze, smooth=True, uv_scale=0.7
    )
    # 16 compass inlay ticks nestled cleanly between R = 1.90 and R = 1.96
    for k in range(16):
        ang = k * (math.tau / 16.0)
        w = 0.052 if k % 2 == 0 else 0.024
        mtx = Matrix.Translation((math.cos(ang) * 1.93, math.sin(ang) * 1.93, 0.0028)) @ Matrix.Rotation(ang, 4, "Z")
        bm_add_box(bm, (0.068, w, 0.0040), mtx, m_bronze, bevel=0.0, smooth=False)

    # 3. Iconic Central Jedi Lightsaber-Star Spire (razor-sharp symmetrical quad ribbons, pointing along +Y Blender = -Z Godot)
    # Tall slender blade spine from (0, -1.48) to (0, +1.68)
    blade_r = [(0.002, -1.48), (0.055, -0.96), (0.092, -0.44), (0.115, -0.18), (0.092, 0.16), (0.068, 0.72), (0.036, 1.24), (0.002, 1.68)]
    blade_l = [(-x, y) for x, y in blade_r]
    bm_add_curved_ribbon_2d(bm, blade_r, blade_l, 0.0012, 0.0054, m_bronze, uv_scale=0.7)
    # Crisp horizontal 4-point star crossguard flare at y = -0.34
    cross_top = [(-0.46, -0.34), (-0.18, -0.24), (0.0, -0.16), (0.18, -0.24), (0.46, -0.34)]
    cross_bot = [(-0.46, -0.34), (-0.18, -0.44), (0.0, -0.52), (0.18, -0.44), (0.46, -0.34)]
    bm_add_curved_ribbon_2d(bm, cross_top, cross_bot, 0.0012, 0.0054, m_bronze, uv_scale=0.7)
    # Dark-bronze star jewel centerpiece inset
    bm_add_curved_ribbon_2d(
        bm,
        [(-0.12, -0.34), (0.0, -0.22), (0.12, -0.34)],
        [(-0.12, -0.34), (0.0, -0.46), (0.12, -0.34)],
        0.0046, 0.0060, m_dark_bronze, uv_scale=0.8
    )

    # 4. Authentic 3-Tiered Swept Symmetrical Jedi Wings (crisp separated curved crescent feathers with dark slate breathing room!)
    wing_specs = [
        # (center_radius_start, center_radius_mid, angle_start_deg, angle_end_deg, width_root, width_mid, y_shift)
        # Outer sweeping wing arc
        (
            [(0.18, -1.24), (0.62, -1.16), (1.06, -0.88), (1.42, -0.44), (1.60, 0.08), (1.56, 0.58), (1.30, 1.04), (0.86, 1.38)],
            [(0.22, -1.10), (0.58, -1.00), (0.94, -0.74), (1.24, -0.36), (1.40, 0.08), (1.38, 0.52), (1.16, 0.94), (0.86, 1.38)],
        ),
        # Middle sweeping wing feather (clear dark slate gap from outer & inner!)
        (
            [(0.18, -0.96), (0.52, -0.84), (0.86, -0.54), (1.12, -0.10), (1.20, 0.36), (1.06, 0.78), (0.66, 1.14)],
            [(0.20, -0.84), (0.48, -0.70), (0.76, -0.44), (0.96, -0.06), (1.04, 0.34), (0.94, 0.72), (0.66, 1.14)],
        ),
        # Inner upturned wing feather (clear dark slate gap around central blade!)
        (
            [(0.18, -0.68), (0.44, -0.54), (0.70, -0.24), (0.84, 0.14), (0.78, 0.52), (0.46, 0.88)],
            [(0.20, -0.56), (0.40, -0.42), (0.60, -0.16), (0.70, 0.14), (0.66, 0.48), (0.46, 0.88)],
        ),
    ]
    for outer_r, inner_r in wing_specs:
        # Right wing (+X)
        bm_add_curved_ribbon_2d(bm, outer_r, inner_r, 0.0012, 0.0052, m_bronze, uv_scale=0.7)
        # Left wing (-X)
        outer_l = [(-x, y) for x, y in outer_r]
        inner_l = [(-x, y) for x, y in inner_r]
        bm_add_curved_ribbon_2d(bm, inner_l, outer_l, 0.0012, 0.0052, m_bronze, uv_scale=0.7)


def _build_dojo_floor(bm: bmesh.types.BMesh, m_ivory: int, m_slate: int, m_bronze: int, m_dark_bronze: int) -> None:
    """Flat playable floor at EXACT Z = 0.0 (R = 0..11.8 m), recessed channel rim R = 5.15..5.45 m."""
    segs = 48

    def add_flat_annulus(r0: float, r1: float, z: float, mat: int, uv_s: float = 0.25) -> None:
        tmp = bmesh.new()
        uv_l = tmp.loops.layers.uv.verify()
        if r0 <= 1e-4:
            ctr = tmp.verts.new((0.0, 0.0, z))
            ring = [tmp.verts.new((math.cos(i * math.tau / segs) * r1, math.sin(i * math.tau / segs) * r1, z)) for i in range(segs)]
            for i in range(segs):
                f = tmp.faces.new([ctr, ring[i], ring[(i + 1) % segs]])
                f.material_index = mat
                f.smooth = False
                for lp in f.loops:
                    lp[uv_l].uv = (lp.vert.co.x * uv_s, lp.vert.co.y * uv_s)
        else:
            ring0 = [tmp.verts.new((math.cos(i * math.tau / segs) * r0, math.sin(i * math.tau / segs) * r0, z)) for i in range(segs)]
            ring1 = [tmp.verts.new((math.cos(i * math.tau / segs) * r1, math.sin(i * math.tau / segs) * r1, z)) for i in range(segs)]
            for i in range(segs):
                j = (i + 1) % segs
                f = tmp.faces.new([ring0[i], ring1[i], ring1[j], ring0[j]])
                f.material_index = mat
                f.smooth = False
                for lp in f.loops:
                    lp[uv_l].uv = (lp.vert.co.x * uv_s, lp.vert.co.y * uv_s)
        _merge_bm(bm, tmp)

    # Inner Sparring Dais warm-ivory Coruscant marble floor (R = 0.0..5.15 m, exact Z = 0.0)
    add_flat_annulus(0.0, 2.20, 0.0, m_ivory, 0.28)
    add_flat_annulus(2.20, 3.68, 0.0, m_ivory, 0.28)
    add_flat_annulus(3.68, 5.15, 0.0, m_ivory, 0.28)

    # Inlaid Jedi Order Crest centerpiece (R = 2.15 m, flush Z = 0.004 m)
    _build_jedi_crest_inlay(bm, m_bronze, m_dark_bronze, m_slate)

    # 8 Inlaid brushed-bronze radial divider strips on the Inner Sparring Dais (R = 2.15..5.15 m)
    for k in range(8):
        ang = k * (math.tau / 8.0)
        mtx = Matrix.Translation((math.cos(ang) * 3.65, math.sin(ang) * 3.65, 0.0018)) @ Matrix.Rotation(ang, 4, "Z")
        bm_add_box(bm, (3.00, 0.072, 0.0036), mtx, m_bronze, bevel=0.0012, segs=1, smooth=False)
    # Mid-dais subtle inlaid bronze circle at R = 3.65 m
    bm_add_revolved_profile(bm, [(3.62, 0.0), (3.63, 0.0032), (3.67, 0.0032), (3.68, 0.0)], segs, m_bronze, smooth=True, uv_scale=0.6)

    # Beveled Dark-Bronze Recessed Channel Rim at R = 5.15..5.45 m (for runtime diegetic glow rings!)
    bm_add_revolved_profile(
        bm,
        [
            (5.150, 0.000),
            (5.162, 0.005),
            (5.195, 0.005),
            (5.210, -0.015),
            (5.390, -0.015),
            (5.405, 0.005),
            (5.438, 0.005),
            (5.450, 0.000),
        ],
        segs, m_dark_bronze, smooth=True, uv_scale=0.65
    )
    # 24 machined bronze transverse cross-ribs nestled inside the recessed channel bed
    for k in range(24):
        ang = k * (math.tau / 24.0)
        mtx = Matrix.Translation((math.cos(ang) * 5.30, math.sin(ang) * 5.30, -0.0115)) @ Matrix.Rotation(ang, 4, "Z")
        bm_add_box(bm, (0.175, 0.026, 0.006), mtx, m_bronze, bevel=0.0, smooth=False)

    # Outer Promenade Floor (R = 5.45..11.85 m, EXACT Z = 0.0): concentric dark slate & warm marble inlaid rings
    add_flat_annulus(5.45, 6.40, 0.0, m_slate, 0.24)
    add_flat_annulus(6.40, 9.25, 0.0, m_ivory, 0.22)
    add_flat_annulus(9.25, 11.05, 0.0, m_slate, 0.24)
    add_flat_annulus(11.05, 12.65, 0.0, m_ivory, 0.25)

    # Flush beveled bronze divider rings between promenade concentric bands
    for r_div in (6.40, 9.25, 11.05):
        bm_add_revolved_profile(
            bm,
            [(r_div - 0.032, 0.0), (r_div - 0.024, 0.003), (r_div + 0.024, 0.003), (r_div + 0.032, 0.0)],
            segs, m_bronze, smooth=True, uv_scale=0.6
        )
    # 16 subtle inlaid bronze radial promenade joint lines across R = 6.42..9.23
    for k in range(16):
        ang = k * (math.tau / 16.0)
        mtx = Matrix.Translation((math.cos(ang) * 7.825, math.sin(ang) * 7.825, 0.0015)) @ Matrix.Rotation(ang, 4, "Z")
        bm_add_box(bm, (2.78, 0.036, 0.003), mtx, m_dark_bronze, bevel=0.0, smooth=False)

    # Under-floor structural dark skirt so zero underside gaps exist
    bm_add_revolved_profile(bm, [(12.65, 0.0), (12.65, -0.35), (0.01, -0.35)], 32, m_slate, smooth=False, uv_scale=0.2)


def _build_prop_plinths(bm: bmesh.types.BMesh, m_sand: int, m_slate: int, m_bronze: int, m_dark_bronze: int) -> None:
    """4 Low Beveled Prop Plinths at R = 7.8 m, diagonal angles 45/135/225/315 deg, Z = 0..0.42 m, top D = 1.1 m."""
    for deg in (45.0, 135.0, 225.0, 315.0):
        ang = math.radians(deg)
        cx, cy = math.cos(ang) * 7.80, math.sin(ang) * 7.80
        base_m = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(ang, 4, "Z")

        # Tier 1: Octagonal beveled dark-marble foot (Z = 0.0..0.11 m)
        bm_add_revolved_profile(
            bm,
            [(0.66, 0.00), (0.66, 0.092), (0.64, 0.110), (0.58, 0.110)],
            8, m_slate, mtx=base_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.6
        )
        # Tier 2: Recessed brushed-bronze collar band (Z = 0.105..0.165 m, 24-seg smooth)
        bm_add_revolved_profile(
            bm,
            [(0.59, 0.105), (0.605, 0.120), (0.605, 0.150), (0.585, 0.165)],
            24, m_bronze, mtx=base_m, smooth=True, uv_scale=0.8
        )
        # Tier 3: Tapered octagonal warm-sandstone architectural plinth body (Z = 0.16..0.36 m)
        bm_add_revolved_profile(
            bm,
            [(0.615, 0.160), (0.580, 0.345), (0.562, 0.362), (0.520, 0.362)],
            8, m_sand, mtx=base_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.6
        )
        # Tier 4: Beveled brushed-bronze crown bezel framing exact flat Z = 0.42 m top deck (top diameter 1.10 m => R = 0.55 m)
        bm_add_revolved_profile(
            bm,
            [(0.575, 0.355), (0.575, 0.404), (0.550, 0.420), (0.505, 0.420), (0.500, 0.417)],
            24, m_bronze, mtx=base_m, smooth=True, uv_scale=0.8
        )
        # Flat honed dark-slate top resting deck at EXACT Z = 0.420 m
        bm_add_revolved_profile(
            bm,
            [(0.506, 0.417), (0.502, 0.420)],
            24, m_slate, mtx=base_m, cap_top=True, smooth=False, uv_scale=0.65
        )
        # 4 decorative dark-bronze structural clasp ribs around the plinth sides
        for ck in range(4):
            ca = ck * (math.pi * 0.5)
            cm = base_m @ Matrix.Rotation(ca, 4, "Z") @ Matrix.Translation((0.575, 0.0, 0.26))
            bm_add_box(bm, (0.048, 0.085, 0.20), cm, m_dark_bronze, bevel=0.008, segs=1, smooth=False)


def _build_monumental_columns(bm: bmesh.types.BMesh, m_sand: int, m_slate: int, m_bronze: int, m_dark_bronze: int, m_sconce_glow: int) -> None:
    """8 Monumental 24-Flute Coruscant Temple Columns at R = 10.4 m, angles 22.5 + k*45 deg."""
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        cx, cy = math.cos(ang) * 10.40, math.sin(ang) * 10.40
        # Local +X points INWARD toward arena center (0, 0) for sconce mounting!
        inward_ang = ang + math.pi
        col_m = Matrix.Translation((cx, cy, 0.0)) @ Matrix.Rotation(inward_ang, 4, "Z")

        # 1. Beveled Octagonal Plinth (Z = 0.0..0.75 m, outer R = 0.68 m)
        bm_add_revolved_profile(
            bm,
            [
                (0.68, 0.00), (0.68, 0.20), (0.655, 0.23), (0.62, 0.23),
            ],
            8, m_slate, mtx=col_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.55
        )
        bm_add_revolved_profile(
            bm,
            [(0.64, 0.225), (0.64, 0.275), (0.615, 0.295)],
            8, m_bronze, mtx=col_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.7
        )
        bm_add_revolved_profile(
            bm,
            [(0.62, 0.29), (0.59, 0.59), (0.56, 0.63), (0.52, 0.63)],
            8, m_sand, mtx=col_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.5
        )
        bm_add_revolved_profile(
            bm,
            [(0.555, 0.62), (0.565, 0.66), (0.545, 0.70), (0.525, 0.75)],
            24, m_slate, mtx=col_m, smooth=True, uv_scale=0.6
        )

        # 2. Layered Brushed-Bronze Base Collar (Z = 0.74..0.92 m, 24 segs)
        bm_add_revolved_profile(
            bm,
            [(0.528, 0.74), (0.540, 0.77), (0.535, 0.83), (0.510, 0.87), (0.518, 0.895), (0.488, 0.92)],
            24, m_bronze, mtx=col_m, smooth=True, uv_scale=0.8
        )

        # 3. 24-Flute Tapered Sandstone Shaft (R = 0.48 -> 0.42 m, Z = 0.88..10.60 m)
        bm_add_fluted_shaft(bm, 0.482, 0.422, 0.88, 10.60, flutes=24, flute_depth=0.026, mat=m_sand, mtx=col_m, z_steps=4, uv_scale=0.38)

        # Mid-height bronze gallery tie collar (Z = 5.58..5.94 m)
        bm_add_revolved_profile(
            bm,
            [(0.455, 5.58), (0.495, 5.62), (0.495, 5.72), (0.475, 5.76), (0.495, 5.80), (0.495, 5.90), (0.452, 5.94)],
            24, m_bronze, mtx=col_m, smooth=True, uv_scale=0.8
        )

        # 4. Layered Bronze & Sandstone Capital Rings (Z = 10.60..11.65 m)
        bm_add_revolved_profile(
            bm,
            [(0.425, 10.56), (0.468, 10.61), (0.472, 10.71), (0.452, 10.76)],
            24, m_bronze, mtx=col_m, smooth=True, uv_scale=0.8
        )
        bm_add_revolved_profile(
            bm,
            [(0.455, 10.75), (0.510, 10.95), (0.610, 11.16), (0.665, 11.24)],
            24, m_sand, mtx=col_m, smooth=True, uv_scale=0.55
        )
        bm_add_revolved_profile(
            bm,
            [(0.655, 11.22), (0.715, 11.27), (0.720, 11.36), (0.680, 11.40)],
            24, m_bronze, mtx=col_m, smooth=True, uv_scale=0.8
        )
        bm_add_revolved_profile(
            bm,
            [(0.72, 11.38), (0.76, 11.44), (0.76, 11.62), (0.73, 11.66), (0.01, 11.66)],
            8, m_sand, mtx=col_m, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.5
        )
        # 8 sculpted bronze capital flute ribs
        for rk in range(8):
            ra = rk * (math.tau / 8.0)
            rm = col_m @ Matrix.Rotation(ra, 4, "Z") @ Matrix.Translation((0.55, 0.0, 11.00)) @ Matrix.Rotation(math.radians(-22.0), 4, "Y")
            bm_add_box(bm, (0.06, 0.055, 0.50), rm, m_dark_bronze, bevel=0.0, smooth=False)

        # 5. Recessed Slatted Bronze Warm-Amber Wall Sconce on inner face (local +X, Z = 2.0..4.2 m)
        bm_add_box(bm, (0.14, 0.34, 2.24), col_m @ Matrix.Translation((0.47, 0.0, 3.10)), m_dark_bronze, bevel=0.014, segs=1, smooth=False)
        bm_add_box(bm, (0.22, 0.38, 0.14), col_m @ Matrix.Translation((0.53, 0.0, 4.17)), m_bronze, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm, (0.15, 0.28, 0.10), col_m @ Matrix.Translation((0.51, 0.0, 4.28)), m_bronze, bevel=0.014, segs=1, smooth=False)
        bm_add_box(bm, (0.22, 0.38, 0.14), col_m @ Matrix.Translation((0.53, 0.0, 2.03)), m_bronze, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm, (0.15, 0.28, 0.10), col_m @ Matrix.Translation((0.51, 0.0, 1.92)), m_bronze, bevel=0.014, segs=1, smooth=False)
        # Twin vertical beveled bronze side cheek-fins
        for sy in (-0.158, 0.158):
            bm_add_box(bm, (0.18, 0.044, 2.04), col_m @ Matrix.Translation((0.55, sy, 3.10)), m_bronze, bevel=0.008, segs=1, smooth=False)
        # Glowing warm-amber recessed diffuser core inside sconce
        bm_add_box(bm, (0.05, 0.25, 1.96), col_m @ Matrix.Translation((0.545, 0.0, 3.10)), m_sconce_glow, bevel=0.0, smooth=False)
        # 9 bold angled dark-bronze & brushed-bronze horizontal louver slats protruding clearly in front of the amber core!
        for si in range(9):
            sz = 2.26 + si * (1.68 / 8.0)
            sm = col_m @ Matrix.Translation((0.618, 0.0, sz)) @ Matrix.Rotation(math.radians(22.0), 4, "Y")
            bm_add_box(bm, (0.058, 0.285, 0.036), sm, m_dark_bronze, bevel=0.0, smooth=False)


def _build_perimeter_walls_alcoves_windows(
    bm: bmesh.types.BMesh,
    m_sand: int,
    m_slate: int,
    m_bronze: int,
    m_dark_bronze: int,
    m_durasteel: int,
    m_window_glass: int,
    m_cyan: int,
    m_amber: int,
) -> None:
    """Perimeter Curved Sanctuary Wall (R = 12.6 m, Z = 0..12.2 m) with 4 Cardinal Alcoves & 4 Diagonal Windows."""
    R_WALL = 12.60
    R_OUT = 13.20
    H_WALL = 12.20

    def add_dado_span(a0: float, a1: float, segs: int) -> None:
        # 3-stepped beveled marble & bronze dado plinth (R = 11.80..12.62, Z = 0.0..0.45 m)
        bm_add_curved_wall_arc(bm, 11.80, 12.62, a0, a1, 0.0, 0.18, segs, m_slate, uv_scale=0.35)
        bm_add_curved_wall_arc(bm, 11.94, 12.62, a0, a1, 0.18, 0.24, segs, m_bronze, uv_scale=0.55)
        bm_add_curved_wall_arc(bm, 12.00, 12.62, a0, a1, 0.24, 0.45, segs, m_sand, uv_scale=0.35)

    # ------------------------------------------------------------------
    # A. 4 CARDINAL RECESSED DROID / COMBATANT DEPLOYMENT ALCOVES
    #    (0, 90, 180, 270 deg; width ~4.2 m, height ~4.6 m)
    # ------------------------------------------------------------------
    half_bay = math.radians(22.5)
    half_door = math.radians(9.6)  # chord width = 2 * 12.6 * sin(9.6 deg) = 4.203 m!
    for deg in (0.0, 90.0, 180.0, 270.0):
        tc = math.radians(deg)
        # Flanking solid wall piers & dado plinth
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, tc - half_bay, tc - half_door, 0.0, H_WALL, 4, m_sand, cap_a0=False, cap_a1=True)
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, tc + half_door, tc + half_bay, 0.0, H_WALL, 4, m_sand, cap_a0=True, cap_a1=False)
        add_dado_span(tc - half_bay, tc - half_door - math.radians(0.4), 4)
        add_dado_span(tc + half_door + math.radians(0.4), tc + half_bay, 4)

        # Solid curved upper wall above doorway (Z = 4.60..12.20 m)
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, tc - half_door, tc + half_door, 4.60, H_WALL, 6, m_sand, cap_a0=False, cap_a1=False, cap_bot=True)

        # Local frame at alcove threshold (R = 12.60, local +X = deeper into recess, local +Y = lateral across door)
        alc_m = Matrix.Rotation(tc, 4, "Z") @ Matrix.Translation((R_WALL, 0.0, 0.0))

        # Deep recessed alcove pocket (X = 0..1.45 m, Y = -2.15..+2.15 m, Z = 0..4.60 m)
        # Recessed flat dark-slate threshold floor at Z = 0.0
        bm_add_box(bm, (1.55, 4.45, 0.06), alc_m @ Matrix.Translation((0.72, 0.0, -0.03)), m_slate, bevel=0.0, smooth=False)
        # Recessed side walls & ceiling
        for sy in (-2.18, 2.18):
            bm_add_box(bm, (1.50, 0.24, 4.70), alc_m @ Matrix.Translation((0.75, sy, 2.35)), m_sand, bevel=0.015, segs=1, smooth=False)
        bm_add_box(bm, (1.55, 4.60, 0.26), alc_m @ Matrix.Translation((0.75, 0.0, 4.72)), m_sand, bevel=0.018, segs=1, smooth=False)
        # Rear backing bulkhead behind blast shutter
        bm_add_box(bm, (0.20, 4.60, 4.80), alc_m @ Matrix.Translation((1.48, 0.0, 2.40)), m_durasteel, bevel=0.0, smooth=False)

        # Beveled Sandstone Arch Portal Frame & Corbeled Keystone Lintel (projecting cleanly to R ~ 12.18 m)
        for sy in (-2.26, 2.26):
            # Stepped monumental jamb pier
            bm_add_box(bm, (0.58, 0.44, 4.72), alc_m @ Matrix.Translation((-0.10, sy, 2.36)), m_sand, bevel=0.032, segs=2, smooth=True)
            bm_add_box(bm, (0.42, 0.20, 4.54), alc_m @ Matrix.Translation((-0.26, sy * 0.96, 2.27)), m_bronze, bevel=0.016, segs=1, smooth=False)
            # Corner diagonal corbel brackets forming Jedi Temple trapezoid arch shoulder
            cm = alc_m @ Matrix.Translation((-0.12, sy * 0.84, 4.18)) @ Matrix.Rotation(math.radians(38.0 if sy > 0 else -38.0), 4, "X")
            bm_add_box(bm, (0.52, 0.34, 0.88), cm, m_sand, bevel=0.024, segs=1, smooth=False)
        # Heavy stepped portal architrave lintel & bronze crown
        bm_add_box(bm, (0.66, 5.10, 0.42), alc_m @ Matrix.Translation((-0.14, 0.0, 4.78)), m_sand, bevel=0.032, segs=2, smooth=True)
        bm_add_box(bm, (0.74, 5.26, 0.14), alc_m @ Matrix.Translation((-0.16, 0.0, 5.04)), m_bronze, bevel=0.018, segs=1, smooth=False)
        # Sculpted bronze keystone header housing
        bm_add_box(bm, (0.46, 1.38, 0.34), alc_m @ Matrix.Translation((-0.34, 0.0, 4.78)), m_dark_bronze, bevel=0.020, segs=2, smooth=True)
        # Glowing Amber Bay Status Bar + flanking Cyan indicator pips on header
        bm_add_box(bm, (0.08, 0.82, 0.095), alc_m @ Matrix.Translation((-0.55, 0.0, 4.78)), m_amber, bevel=0.008, segs=1, smooth=False)
        for sy in (-0.54, 0.54):
            bm_add_box(bm, (0.08, 0.12, 0.095), alc_m @ Matrix.Translation((-0.55, sy, 4.78)), m_cyan, bevel=0.008, segs=1, smooth=False)

        # Twin Dark Anodized Durasteel Blast-Shutter Leaves inside the recess (X = 1.05..1.35 m)
        for side_s in (-1.0, 1.0):
            # Main armored blast door leaf
            bm_add_box(bm, (0.24, 1.98, 4.48), alc_m @ Matrix.Translation((1.18, side_s * 1.03, 2.24)), m_durasteel, bevel=0.022, segs=1, smooth=False)
            # Outer bronze door perimeter bezel frame
            bm_add_box(bm, (0.12, 1.82, 0.14), alc_m @ Matrix.Translation((1.04, side_s * 1.03, 4.34)), m_dark_bronze, bevel=0.0, smooth=False)
            bm_add_box(bm, (0.12, 1.82, 0.16), alc_m @ Matrix.Translation((1.04, side_s * 1.03, 0.14)), m_dark_bronze, bevel=0.0, smooth=False)
            # 6 beveled horizontal interlocking shutter armor ribs per leaf
            for ri in range(6):
                rz = 0.62 + ri * 0.64
                bm_add_box(bm, (0.11, 1.78, 0.22), alc_m @ Matrix.Translation((1.03, side_s * 1.03, rz)), m_durasteel, bevel=0.0, smooth=False)
                if ri in (1, 4):
                    bm_add_box(bm, (0.13, 1.44, 0.045), alc_m @ Matrix.Translation((1.01, side_s * 1.03, rz)), m_dark_bronze, bevel=0.0, smooth=False)
        # Central vertical blast-lock seam spine & mechanical lock hub
        bm_add_box(bm, (0.14, 0.16, 4.42), alc_m @ Matrix.Translation((1.02, 0.0, 2.21)), m_dark_bronze, bevel=0.0, smooth=False)
        bm_add_box(bm, (0.18, 0.34, 0.56), alc_m @ Matrix.Translation((0.99, 0.0, 2.20)), m_bronze, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm, (0.06, 0.14, 0.26), alc_m @ Matrix.Translation((0.90, 0.0, 2.20)), m_amber, bevel=0.0, smooth=False)

        # Recessed vertical hydraulic conduit ribs & glowing Cyan bay indicator strips along side reveals!
        for side_s in (-1.0, 1.0):
            for ci, cx_c in enumerate((0.28, 0.52, 0.76)):
                bm_add_box(bm, (0.07, 0.075, 4.40), alc_m @ Matrix.Translation((cx_c, side_s * 2.02, 2.22)), m_dark_bronze, bevel=0.0, smooth=False)
            # Glowing vertical Cyan bay indicator trim recessed in bezel
            bm_add_box(bm, (0.12, 0.055, 3.88), alc_m @ Matrix.Translation((0.08, side_s * 2.03, 2.20)), m_dark_bronze, bevel=0.0, smooth=False)
            bm_add_box(bm, (0.055, 0.045, 3.74), alc_m @ Matrix.Translation((0.05, side_s * 2.01, 2.20)), m_cyan, bevel=0.0, smooth=False)

        # Upper Mezzanine Meditation Wall Ribs & Bronze Jedi Relief Medallion above each cardinal bay (Z = 6.0..11.6 m)
        for ry_deg in (-16.0, -8.5, 0.0, 8.5, 16.0):
            ra = tc + math.radians(ry_deg)
            rm = Matrix.Rotation(ra, 4, "Z") @ Matrix.Translation((R_WALL - 0.12, 0.0, 8.85))
            bm_add_box(bm, (0.28, 0.30, 5.45), rm, m_sand, bevel=0.0, smooth=False)
            bm_add_box(bm, (0.32, 0.08, 5.20), rm @ Matrix.Translation((-0.04, 0.0, 0.0)), m_bronze, bevel=0.0, smooth=False)
        # Central bronze diamond meditation frieze plaque at Z = 9.0 m
        pm = Matrix.Rotation(tc, 4, "Z") @ Matrix.Translation((R_WALL - 0.16, 0.0, 9.05)) @ Matrix.Rotation(math.pi * 0.25, 4, "X")
        bm_add_box(bm, (0.14, 1.05, 1.05), pm, m_dark_bronze, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm, (0.18, 0.72, 0.72), pm @ Matrix.Translation((-0.02, 0.0, 0.0)), m_bronze, bevel=0.014, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # B. 4 DIAGONAL TALL ARCHED JEDI TEMPLE WINDOWS
    #    (45, 135, 225, 315 deg; Z = 1.4..8.8 m)
    # ------------------------------------------------------------------
    half_win = math.radians(11.2)  # arc width ~4.93 m at R = 12.6
    Z_SILL = 1.40
    Z_SPRING = 6.40
    Z_CROWN = 8.80

    def arch_z(u_norm: float) -> float:
        # u_norm in [0, 1] -> s in [-1, 1]
        s = u_norm * 2.0 - 1.0
        return Z_SPRING + (Z_CROWN - Z_SPRING) * math.sqrt(max(0.0, 1.0 - s * s))

    for deg in (45.0, 135.0, 225.0, 315.0):
        td = math.radians(deg)
        # Full dado plinth across entire diagonal bay
        add_dado_span(td - half_bay, td + half_bay, 8)
        # Flanking solid wall piers
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, td - half_bay, td - half_win, 0.0, H_WALL, 4, m_sand, cap_a0=False, cap_a1=True)
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, td + half_win, td + half_bay, 0.0, H_WALL, 4, m_sand, cap_a0=True, cap_a1=False)
        # Wall apron below window sill (Z = 0.0..1.40 m)
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, td - half_win, td + half_win, 0.0, Z_SILL, 8, m_sand, cap_a0=False, cap_a1=False, cap_top=True)
        # Wall spandrel cleanly arched above window (Z = arch_z(u)..12.20 m)
        bm_add_curved_wall_arc(bm, R_WALL, R_OUT, td - half_win, td + half_win, arch_z, H_WALL, 16, m_sand, cap_a0=False, cap_a1=False, cap_bot=True)

        # Recessed sculpted sandstone & bronze windowsill ledge (Z = 1.24..1.44 m)
        bm_add_curved_wall_arc(bm, R_WALL - 0.24, R_OUT - 0.12, td - half_win - 0.015, td + half_win + 0.015, 1.26, 1.43, 8, m_sand)
        bm_add_curved_wall_arc(bm, R_WALL - 0.28, R_WALL - 0.16, td - half_win - 0.012, td + half_win + 0.012, 1.38, 1.45, 8, m_bronze)

        # Projecting chamfered sandstone archivolt molding tracing the exact arched top!
        arch_pts = []
        for i in range(17):
            u = i / 16.0
            a = (td - half_win) + (2.0 * half_win) * u
            arch_pts.append(Vector((math.cos(a) * (R_WALL - 0.08), math.sin(a) * (R_WALL - 0.08), arch_z(u))))
        arch_cs = [(-0.18, -0.14), (0.18, -0.14), (0.22, 0.0), (0.16, 0.14), (-0.16, 0.14), (-0.22, 0.0)]
        bm_add_swept_tube(bm, arch_pts, arch_cs, m_sand, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.45)
        # Inner bronze accent trim following the arch curve
        arch_pts_in = [Vector((p.x * 0.996, p.y * 0.996, p.z - 0.10)) for p in arch_pts]
        bm_add_swept_tube(bm, arch_pts_in, [(-0.05, -0.04), (0.05, -0.04), (0.05, 0.04), (-0.05, 0.04)], m_bronze, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.8)

        # Flanking chamfered vertical window jamb moldings + upper meditation ribs
        for side_s in (-1.0, 1.0):
            aj = td + side_s * (half_win + 0.008)
            jm = Matrix.Rotation(aj, 4, "Z") @ Matrix.Translation((R_WALL - 0.10, 0.0, 3.92))
            bm_add_box(bm, (0.34, 0.24, 5.10), jm, m_sand, bevel=0.020, segs=1, smooth=False)
            # Flanking meditation ribs above mezzanine beside the windows
            arib = td + side_s * math.radians(16.8)
            rm = Matrix.Rotation(arib, 4, "Z") @ Matrix.Translation((R_WALL - 0.12, 0.0, 8.85))
            bm_add_box(bm, (0.28, 0.30, 5.45), rm, m_sand, bevel=0.0, smooth=False)
            bm_add_box(bm, (0.32, 0.08, 5.20), rm @ Matrix.Translation((-0.04, 0.0, 0.0)), m_bronze, bevel=0.0, smooth=False)

        # 3 Vertical Beveled Sandstone Mullions trimmed cleanly to arch curve!
        for u_m in (0.25, 0.50, 0.75):
            am = (td - half_win) + (2.0 * half_win) * u_m
            z_top_m = arch_z(u_m)
            h_m = z_top_m - Z_SILL
            mm = Matrix.Rotation(am, 4, "Z") @ Matrix.Translation((R_WALL + 0.14, 0.0, Z_SILL + h_m * 0.5))
            bm_add_box(bm, (0.28, 0.16, h_m), mm, m_sand, bevel=0.0, smooth=False)
            bm_add_box(bm, (0.32, 0.05, h_m - 0.06), mm, m_bronze, bevel=0.0, smooth=False)

        # 2 Horizontal Beveled Sandstone Transoms (Z = 3.90 m and Z = 6.40 m)
        for z_tr in (3.90, 6.40):
            bm_add_curved_wall_arc(bm, R_WALL + 0.02, R_WALL + 0.32, td - half_win, td + half_win, z_tr - 0.09, z_tr + 0.09, 8, m_sand)
            bm_add_curved_wall_arc(bm, R_WALL - 0.02, R_WALL + 0.04, td - half_win, td + half_win, z_tr - 0.04, z_tr + 0.04, 8, m_bronze)

        # Intricate Curved Lattice Bronze Filigree across lancet bays + Circular Jedi Rose Medallion in upper arch!
        win_m = Matrix.Rotation(td, 4, "Z") @ Matrix.Translation((R_WALL + 0.22, 0.0, 0.0))
        # Fine vertical bronze sub-mullions + authentic curved lancet cross-bars strictly on R_WALL + 0.22!
        for u_sub in (0.125, 0.375, 0.625, 0.875):
            asub = (td - half_win) + (2.0 * half_win) * u_sub
            z_top_s = arch_z(u_sub) - 0.05
            h_s = z_top_s - Z_SILL
            sm = Matrix.Rotation(asub, 4, "Z") @ Matrix.Translation((R_WALL + 0.22, 0.0, Z_SILL + h_s * 0.5))
            bm_add_box(bm, (0.045, 0.038, h_s), sm, m_dark_bronze, bevel=0.0, smooth=False)
            # Paired crisp curved-aligned bronze diamond filigree chevrons in lower & middle bays
            for z_band in (2.65, 5.15):
                for tilt in (26.0, -26.0):
                    lm = Matrix.Rotation(asub, 4, "Z") @ Matrix.Translation((R_WALL + 0.20, 0.0, z_band)) @ Matrix.Rotation(math.radians(tilt), 4, "X")
                    bm_add_box(bm, (0.040, 0.034, 1.32), lm, m_bronze, bevel=0.0, smooth=False)
        # Additional subtle horizontal bronze lattice sub-transoms at Z = 2.65 m and Z = 5.15 m
        for z_sub in (2.65, 5.15):
            bm_add_curved_wall_arc(bm, R_WALL + 0.17, R_WALL + 0.24, td - half_win, td + half_win, z_sub - 0.024, z_sub + 0.024, 8, m_dark_bronze)
        # Iconic Concentric Jedi Sunburst Bronze Filigree Rose Ring in upper arch lunette (Z = 7.48 m)
        rose_m = win_m @ Matrix.Translation((0.0, 0.0, 7.48)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y")
        bm_add_revolved_profile(
            bm,
            [(0.96, -0.028), (1.06, -0.028), (1.06, 0.028), (0.96, 0.028)],
            28, m_bronze, mtx=rose_m, close_loop=True, smooth=True, uv_scale=1.0
        )
        bm_add_revolved_profile(
            bm,
            [(0.46, -0.024), (0.54, -0.024), (0.54, 0.024), (0.46, 0.024)],
            24, m_bronze, mtx=rose_m, close_loop=True, smooth=True, uv_scale=1.0
        )
        for sp_k in range(8):
            sa = sp_k * (math.tau / 8.0)
            spm = win_m @ Matrix.Translation((0.0, 0.0, 7.48)) @ Matrix.Rotation(sa, 4, "X")
            bm_add_box(bm, (0.036, 0.032, 2.02), spm, m_bronze, bevel=0.0, smooth=False)

        # Watertight Translucent Warm Coruscant Dusk-Amber Stained Backing Pane (ALL CAPS CLOSED -> outward/inward normals guaranteed!)
        bm_add_curved_wall_arc(
            bm, R_WALL + 0.34, R_WALL + 0.40,
            td - half_win - 0.008, td + half_win + 0.008,
            Z_SILL - 0.02, lambda u: arch_z(u) + 0.04,
            16, m_window_glass, cap_a0=True, cap_a1=True, cap_bot=True, cap_top=True,
            explicit_uv_01=True, uv_z_range=(Z_SILL, Z_CROWN)
        )
        # Watertight exterior opaque stone back shell behind window glass so zero outside void leaks
        bm_add_curved_wall_arc(
            bm, R_OUT - 0.04, R_OUT + 0.12,
            td - half_win - 0.02, td + half_win + 0.02,
            Z_SILL - 0.10, Z_CROWN + 0.20,
            8, m_slate, cap_a0=True, cap_a1=True, cap_bot=True, cap_top=True
        )


def _build_mezzanine_gallery(bm: bmesh.types.BMesh, m_sand: int, m_bronze: int, m_dark_bronze: int, m_sconce_glow: int) -> None:
    """Tiered Upper Mezzanine Gallery Ring (Z = 5.8 m, R = 11.2..12.6 m) with bronze balustrade."""
    segs = 48
    # Cantilevered sculpted sandstone cornice deck (R = 11.20..12.65, Z = 5.28..5.82 m)
    bm_add_revolved_profile(
        bm,
        [
            (12.65, 5.82),
            (11.20, 5.82),
            (11.18, 5.78),
            (11.18, 5.56),
            (11.26, 5.50),
            (11.36, 5.46),
            (11.46, 5.34),
            (11.65, 5.28),
            (12.65, 5.28),
        ],
        segs, m_sand, close_loop=True, smooth=True, uv_scale=0.35
    )
    # Dark-bronze fascia trim band & subtle recessed warm cove glow strip under gallery lip
    bm_add_revolved_profile(
        bm,
        [(11.16, 5.60), (11.16, 5.74), (11.20, 5.74), (11.20, 5.60)],
        segs, m_dark_bronze, close_loop=True, smooth=True, uv_scale=0.7
    )
    bm_add_revolved_profile(
        bm,
        [(11.34, 5.44), (11.42, 5.44), (11.42, 5.47), (11.34, 5.47)],
        segs, m_sconce_glow, close_loop=True, smooth=True, uv_scale=0.5
    )
    # Beveled sandstone balustrade curb (R = 11.22..11.40, Z = 5.82..6.04 m)
    bm_add_revolved_profile(
        bm,
        [(11.40, 5.82), (11.40, 6.01), (11.37, 6.04), (11.25, 6.04), (11.22, 6.01), (11.22, 5.82)],
        segs, m_sand, close_loop=True, smooth=True, uv_scale=0.5
    )

    # 16 Sculpted sandstone cantilever corbel brackets under the mezzanine deck
    for k in range(16):
        ang = math.radians(11.25 + k * 22.5)
        cm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((11.95, 0.0, 5.10))
        bm_add_box(bm, (1.15, 0.24, 0.36), cm, m_sand, bevel=0.020, segs=1, smooth=False)
        bm_add_box(bm, (0.88, 0.14, 0.24), cm @ Matrix.Translation((0.14, 0.0, -0.22)), m_dark_bronze, bevel=0.0, smooth=False)

    # Continuous Chamfered Brushed-Bronze Balustrade Top Rail (Z = 6.86 m) & Mid-Rail (Z = 6.44 m)
    bm_add_revolved_profile(
        bm,
        [(11.24, 6.83), (11.24, 6.90), (11.26, 6.92), (11.36, 6.92), (11.38, 6.90), (11.38, 6.83)],
        segs, m_bronze, close_loop=True, smooth=True, uv_scale=0.8
    )
    bm_add_revolved_profile(
        bm,
        [(11.28, 6.41), (11.28, 6.46), (11.34, 6.46), (11.34, 6.41)],
        segs, m_dark_bronze, close_loop=True, smooth=True, uv_scale=0.8
    )

    # 32 Beveled Bronze Balustrade Posts + 8 Heavier Column-Aligned Newel Stanchions
    for k in range(32):
        ang = math.radians(22.5 + k * (360.0 / 32.0))
        is_major = (k % 4 == 0)
        pm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((11.31, 0.0, 6.44))
        if is_major:
            bm_add_box(bm, (0.14, 0.14, 0.88), pm, m_bronze, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm, (0.16, 0.16, 0.09), pm @ Matrix.Translation((0.0, 0.0, 0.50)), m_dark_bronze, bevel=0.0, smooth=False)
        else:
            bm_add_box(bm, (0.058, 0.058, 0.82), pm, m_bronze, bevel=0.0, smooth=False)


def _build_dome_and_skylight_oculus(
    bm: bmesh.types.BMesh,
    m_sand: int,
    m_bronze: int,
    m_dark_bronze: int,
    m_sconce_glow: int,
) -> None:
    """Grand Domed Skylight Oculus (Z = 11.8..15.4 m), 8 Arched Dome Ribs, and Open Jedi Sun-Ring Filigree."""
    segs = 48
    # 1. Monumental Circular Entablature Drum uniting columns (R=10.4) & outer wall (R=12.6) at Z = 11.6..12.25 m
    bm_add_revolved_profile(
        bm,
        [
            (13.20, 12.25),
            (10.18, 12.25),
            (10.12, 12.16),
            (10.12, 11.98),
            (10.28, 11.92),
            (10.34, 11.74),
            (10.26, 11.66),
            (10.26, 11.58),
            (12.62, 11.58),
            (13.20, 11.58),
        ],
        segs, m_sand, close_loop=True, smooth=True, uv_scale=0.32
    )
    # Recessed dark-bronze entablature frieze band & 32 bronze triglyph bosses
    bm_add_revolved_profile(
        bm,
        [(10.26, 11.74), (10.26, 11.92), (10.35, 11.92), (10.35, 11.74)],
        segs, m_dark_bronze, close_loop=True, smooth=True, uv_scale=0.7
    )
    for k in range(32):
        a = math.radians(k * (360.0 / 32.0))
        tm = Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((10.24, 0.0, 11.83))
        bm_add_box(bm, (0.09, 0.14, 0.16), tm, m_bronze, bevel=0.0, smooth=False)

    # 2. Domed Coffered Vault Shell curving from (R=12.6, Z=12.0) up to Oculus Ring (R=4.8, Z=14.8)
    def dome_rz(t: float) -> tuple[float, float]:
        # Smooth graceful elliptical Jedi Temple dome profile (t=0 at base -> t=1 at oculus R=4.8)
        ang_d = t * (math.pi * 0.44)
        # Map cos(ang_d) from [1.0 .. cos(0.44*pi)] onto [12.40 .. 4.85]
        c_end = math.cos(math.pi * 0.44)
        r = 4.85 + (12.40 - 4.85) * ((math.cos(ang_d) - c_end) / (1.0 - c_end))
        z = 11.98 + (14.82 - 11.98) * (math.sin(ang_d) / math.sin(math.pi * 0.44))
        return r, z

    # Inner vault shell + outer structural thickness (so it's solid from outside too)
    dome_in = [dome_rz(i / 8.0) for i in range(9)]
    dome_out = [(r + 0.35, z + 0.25) for r, z in reversed(dome_in)]
    bm_add_revolved_profile(bm, dome_in + dome_out, segs, m_sand, close_loop=True, smooth=True, uv_scale=0.26)

    # 2 Concentric Beveled Bronze & Sandstone Coffer Purlin Rings inside the dome
    for t_ring in (0.35, 0.68):
        rr, zz = dome_rz(t_ring)
        bm_add_revolved_profile(
            bm,
            [(rr - 0.18, zz - 0.16), (rr + 0.18, zz - 0.12), (rr + 0.20, zz + 0.08), (rr - 0.16, zz + 0.06)],
            segs, m_dark_bronze, close_loop=True, smooth=True, uv_scale=0.6
        )
        bm_add_revolved_profile(
            bm,
            [(rr - 0.20, zz - 0.12), (rr - 0.14, zz - 0.16), (rr - 0.14, zz + 0.04), (rr - 0.20, zz + 0.02)],
            segs, m_bronze, close_loop=True, smooth=True, uv_scale=0.8
        )

    # 3. 8 Arched Structural Bronze-Trimmed Sandstone Dome Ribs (springing from columns 22.5 + k*45 deg -> Oculus R=4.8)
    rib_cs_sand = [(-0.23, -0.22), (0.23, -0.22), (0.28, -0.06), (0.24, 0.14), (-0.24, 0.14), (-0.28, -0.06)]
    rib_cs_brz_l = [(-0.30, -0.25), (-0.20, -0.25), (-0.20, -0.14), (-0.30, -0.14)]
    rib_cs_brz_r = [(0.20, -0.25), (0.30, -0.25), (0.30, -0.14), (0.20, -0.14)]
    rib_cs_spine = [(-0.06, -0.27), (0.06, -0.27), (0.06, -0.20), (-0.06, -0.20)]

    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        ca, sa = math.cos(ang), math.sin(ang)
        pts = []
        # Start squarely atop column abacus at R=10.4, Z=11.65 and arch gracefully to Oculus R=4.85, Z=14.80
        for si in range(11):
            t = si / 10.0
            if si == 0:
                r, z = 10.55, 11.62
            else:
                r, z = dome_rz(t)
                r -= 0.16 * (1.0 - t * 0.5)
                z -= 0.10
            pts.append(Vector((ca * r, sa * r, z)))
        bm_add_swept_tube(bm, pts, rib_cs_sand, m_sand, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.38)
        bm_add_swept_tube(bm, pts, rib_cs_brz_l, m_bronze, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.7)
        bm_add_swept_tube(bm, pts, rib_cs_brz_r, m_bronze, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.7)
        bm_add_swept_tube(bm, pts, rib_cs_spine, m_dark_bronze, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.7)

    # 4. Sculpted Circular Skylight Oculus Ring (R = 4.8 m, Z = 14.55..15.40 m, OPEN TO THE SKY!)
    bm_add_revolved_profile(
        bm,
        [
            (5.45, 15.40),
            (4.78, 15.40),
            (4.70, 15.32),
            (4.70, 14.74),
            (4.82, 14.62),
            (5.20, 14.62),
            (5.45, 14.85),
        ],
        segs, m_sand, close_loop=True, smooth=True, uv_scale=0.45
    )
    # Inner stepped brushed-bronze oculus collar + recessed warm skylight cove ring
    bm_add_revolved_profile(
        bm,
        [(4.66, 14.78), (4.66, 14.96), (4.74, 14.96), (4.74, 14.78)],
        segs, m_bronze, close_loop=True, smooth=True, uv_scale=0.8
    )
    bm_add_revolved_profile(
        bm,
        [(4.69, 14.98), (4.69, 15.08), (4.74, 15.08), (4.74, 14.98)],
        segs, m_sconce_glow, close_loop=True, smooth=True, uv_scale=0.5
    )

    # 5. Intricate Jedi Sun-Ring Filigree overhead inside the Open Oculus (R = 0..4.8 m, Z = 15.08..15.26 m)
    # 3 Concentric beveled bronze sun-rings
    for r_f, dr_f, dz_f, mat_f in [
        (4.56, 0.08, 0.09, m_dark_bronze),
        (3.15, 0.08, 0.08, m_bronze),
        (1.52, 0.075, 0.075, m_bronze),
        (0.56, 0.09, 0.09, m_bronze),
    ]:
        bm_add_revolved_profile(
            bm,
            [
                (r_f - dr_f, 15.16 - dz_f),
                (r_f + dr_f, 15.16 - dz_f),
                (r_f + dr_f * 0.8, 15.16 + dz_f),
                (r_f - dr_f * 0.8, 15.16 + dz_f),
            ],
            48, mat_f, close_loop=True, smooth=True, uv_scale=0.9
        )
    # 8 Primary radial tapered bronze spear-ribs (aligned with the 8 dome ribs)
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        rm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((2.64, 0.0, 15.16))
        bm_add_box(bm, (4.20, 0.11, 0.14), rm, m_bronze, bevel=0.0, smooth=False)
    # 8 Secondary radial finial ribs + chevron struts in outer filigree ring
    for k in range(8):
        ang = math.radians(k * 45.0)
        rm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((3.12, 0.0, 15.16))
        bm_add_box(bm, (3.24, 0.075, 0.11), rm, m_dark_bronze, bevel=0.0, smooth=False)
        # Paired diagonal chevron filigree bars between R=3.15 and R=4.56
        for d_ang in (-11.25, 11.25):
            ac = ang + math.radians(d_ang)
            cm = Matrix.Rotation(ac, 4, "Z") @ Matrix.Translation((3.86, 0.0, 15.16)) @ Matrix.Rotation(math.radians(32.0 if d_ang > 0 else -32.0), 4, "Z")
            bm_add_box(bm, (1.58, 0.055, 0.08), cm, m_bronze, bevel=0.0, smooth=False)


def build_temple_lightsaber_dojo(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [1/3] Building temple_lightsaber_dojo.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("DojoMarbleIvory", tex["marble_ivory"], normal_strength=0.85),               # 0
        make_pbr_mat("DojoSandstone", tex["sandstone"], normal_strength=0.95),                    # 1
        make_pbr_mat("DojoDarkSlate", tex["dark_slate"], normal_strength=0.85),                   # 2
        make_pbr_mat("DojoBronze", tex["bronze"], normal_strength=0.75),                          # 3
        make_pbr_mat("DojoDarkBronze", tex["dark_bronze"], normal_strength=0.75),                 # 4
        make_pbr_mat("DojoDurasteel", tex["durasteel"], normal_strength=1.05),                    # 5
        make_pbr_mat("DojoDuskWindowGlass", tex["dusk_window"], roughness=0.14, metallic=0.04, emi_strength=2.65, double_sided=True),  # 6
        make_pbr_mat("DojoSconceAmber", base_color=(1.0, 0.62, 0.20, 1.0), roughness=0.18, emi_color=(1.0, 0.50, 0.12), emi_strength=2.8),  # 7
        make_pbr_mat("DojoBayCyan", base_color=(0.24, 0.88, 1.0, 1.0), roughness=0.12, emi_color=(0.18, 0.84, 1.0), emi_strength=4.2),      # 8
        make_pbr_mat("DojoBayAmber", base_color=(1.0, 0.56, 0.16, 1.0), roughness=0.14, emi_color=(1.0, 0.48, 0.10), emi_strength=3.6),     # 9
    ]

    root = bpy.data.objects.new("TempleLightsaberDojoRoot", None)
    bpy.context.collection.objects.link(root)

    # Split into logical architectural mesh groups for clean Godot frustum culling & readability
    bm_floor = bmesh.new()
    _build_dojo_floor(bm_floor, 0, 2, 3, 4)
    finalize_mesh_obj("DojoFloorAndDais", bm_floor, mats, uv_scale=0.28, parent=root)

    bm_plinths = bmesh.new()
    _build_prop_plinths(bm_plinths, 1, 2, 3, 4)
    finalize_mesh_obj("DojoPropPlinths", bm_plinths, mats, uv_scale=0.55, parent=root)

    bm_cols = bmesh.new()
    _build_monumental_columns(bm_cols, 1, 2, 3, 4, 7)
    finalize_mesh_obj("DojoMonumentalColumns", bm_cols, mats, uv_scale=0.40, parent=root)

    bm_walls = bmesh.new()
    _build_perimeter_walls_alcoves_windows(bm_walls, 1, 2, 3, 4, 5, 6, 8, 9)
    finalize_mesh_obj("DojoPerimeterWallsAndBays", bm_walls, mats, uv_scale=0.30, parent=root)

    bm_mezz = bmesh.new()
    _build_mezzanine_gallery(bm_mezz, 1, 3, 4, 7)
    finalize_mesh_obj("DojoMezzanineGallery", bm_mezz, mats, uv_scale=0.35, parent=root)

    bm_dome = bmesh.new()
    _build_dome_and_skylight_oculus(bm_dome, 1, 3, 4, 7)
    finalize_mesh_obj("DojoDomeAndSkylightOculus", bm_dome, mats, uv_scale=0.30, parent=root)

    return export_glb_and_stats(OUT_DOJO)


# ==============================================================================
# ASSET 2: MARKSMAN-H JEDI TRAINING REMOTE (dojo_training_remote.glb)
# ==============================================================================

def _surface_frame_on_sphere(lat_deg: float, lon_deg: float, radius: float) -> Matrix:
    """Returns a transform Matrix positioned on sphere of given radius with local +Z = outward surface normal."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    n = Vector((math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))).normalized()
    up_ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.98 else Vector((1.0, 0.0, 0.0))
    t_x = up_ref.cross(n).normalized()
    t_y = n.cross(t_x).normalized()
    rot3 = Matrix((t_x, t_y, n)).transposed().to_4x4()
    return Matrix.Translation(n * radius) @ rot3


def build_dojo_training_remote(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [2/3] Building dojo_training_remote.glb ===")
    reset_scene()

    # Exact material name contract: RemoteEmitterCore
    mats = [
        make_pbr_mat("RemoteBrushedTitanium", tex["remote_titanium"], normal_strength=0.45),     # 0
        make_pbr_mat("RemoteDarkGunmetal", tex["durasteel"], base_color=(1.35, 1.40, 1.50, 1.0), normal_strength=0.75),  # 1
        make_pbr_mat("RemoteBrassAccent", tex["bronze"], base_color=(1.08, 1.04, 0.96, 1.0), normal_strength=0.55),      # 2
        make_pbr_mat("RemoteEmitterCore", base_color=(1.0, 0.18, 0.02, 1.0), roughness=0.08, metallic=0.08, emi_color=(1.0, 0.16, 0.015), emi_strength=2.5),  # 3
        make_pbr_mat("RemoteStatusCyan", base_color=(0.18, 0.86, 1.0, 1.0), roughness=0.12, emi_color=(0.14, 0.86, 1.0), emi_strength=3.2),   # 4
        make_pbr_mat("RemoteStatusAmber", base_color=(1.0, 0.56, 0.10, 1.0), roughness=0.12, emi_color=(1.0, 0.48, 0.08), emi_strength=3.2),  # 5
    ]

    # Exact outer radius = 0.135 m (diameter 0.27 m):
    # Base hemisphere outer shell R_HULL = 0.1328 m so raised emitter bezels reach EXACT R = 0.1350 m!
    R_HULL = 0.1328
    HALF_EQ = 0.0140  # Equatorial recessed channel height = 0.028 m (Z in [-0.014, +0.014])
    R_EQ_INNER = 0.1205
    R_POLE_HOLE = 0.0330

    bm = bmesh.new()
    segs = 48

    # 1. Machined Upper & Lower Hemispheres with Chamfered Equatorial Lips & Polar Thruster Pockets
    for sign in (1.0, -1.0):
        lat_start = math.asin(HALF_EQ / R_HULL) + math.radians(1.6)
        lat_end = math.acos(R_POLE_HOLE / R_HULL)
        prof: list[tuple[float, float]] = []
        # Inner stepped equatorial chamfer lip
        prof.append((R_EQ_INNER, sign * HALF_EQ))
        prof.append((R_HULL - 0.0042, sign * HALF_EQ))
        prof.append((R_HULL - 0.0010, sign * (HALF_EQ + 0.0022)))
        # Smooth spherical outer contour (14 rings -> silky curve)
        for i in range(15):
            t = i / 14.0
            lat = lat_start + (lat_end - lat_start) * t
            r = math.cos(lat) * R_HULL
            z = math.sin(lat) * R_HULL * sign
            prof.append((r, z))
        # Chamfered polar repulsor pocket lip stepping inward
        z_p = math.sin(lat_end) * R_HULL * sign
        prof.append((R_POLE_HOLE - 0.0025, z_p - sign * 0.0025))
        prof.append((R_POLE_HOLE - 0.0025, z_p - sign * 0.010))
        if sign < 0.0:
            prof.reverse()
        bm_add_revolved_profile(bm, prof, segs, 0, smooth=True, uv_scale=2.2, fixed_u_repeats=2.0)

    # 2. Deeply Recessed Dark-Gunmetal Equatorial Sensor Channel (height = 0.028 m, Z = -0.014..+0.014)
    eq_prof = [
        (R_EQ_INNER, -HALF_EQ),
        (R_EQ_INNER, -0.0085),
        (R_EQ_INNER + 0.0038, -0.0070),
        (R_EQ_INNER + 0.0038, -0.0038),
        (R_EQ_INNER + 0.0012, -0.0026),
        (R_EQ_INNER + 0.0012, 0.0026),
        (R_EQ_INNER + 0.0038, 0.0038),
        (R_EQ_INNER + 0.0038, 0.0070),
        (R_EQ_INNER, 0.0085),
        (R_EQ_INNER, HALF_EQ),
    ]
    bm_add_revolved_profile(bm, eq_prof, segs, 1, smooth=True, uv_scale=5.0)

    # 24 Micro-Ribs + 8 Recessed Indicator Pips lining the equatorial channel
    for k in range(24):
        ang = k * (math.tau / 24.0)
        rm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((R_EQ_INNER + 0.0046, 0.0, 0.0))
        bm_add_box(bm, (0.0085, 0.0052, 0.0255), rm, 1, bevel=0.0012, segs=1, smooth=False)
        if k % 3 == 0:
            # Tiny glowing telemetry indicator pip nestled between ribs
            pa = ang + (math.tau / 48.0)
            pm = Matrix.Rotation(pa, 4, "Z") @ Matrix.Translation((R_EQ_INNER + 0.0040, 0.0, 0.0))
            bm_add_box(bm, (0.0055, 0.0090, 0.0095), pm, 1, bevel=0.0012, segs=1, smooth=False)
            pip_mat = 4 if (k // 3) % 2 == 0 else 5
            bm_add_box(bm, (0.0035, 0.0055, 0.0050), pm @ Matrix.Translation((0.0022, 0.0, 0.0)), pip_mat, bevel=0.0008, segs=1, smooth=False)

    # 3. 8 Raised Multi-Layered Circular Beveled Emitter / Sensor Ports
    #    4 upper (+28 deg, az 0/90/180/270) + 4 lower (-28 deg, az 45/135/225/315)
    emitter_specs = (
        [(28.0, az) for az in (0.0, 90.0, 180.0, 270.0)]
        + [(-28.0, az) for az in (45.0, 135.0, 225.0, 315.0)]
    )
    # Seat port base slightly inside R_HULL so flange wraps cleanly; peak sits at exact R = 0.1350 m!
    for lat_d, lon_d in emitter_specs:
        fm = _surface_frame_on_sphere(lat_d, lon_d, R_HULL - 0.0034)
        # Layer A: Outer chamfered brushed-titanium mounting flange (28 segs)
        bm_add_revolved_profile(
            bm,
            [
                (0.0300, -0.0032),
                (0.0294, 0.0022),
                (0.0264, 0.0042),
                (0.0220, 0.0042),
                (0.0204, 0.0018),
            ],
            28, 0, mtx=fm, smooth=True, uv_scale=4.0
        )
        # Layer B: Dark anodized recessed collar ring
        bm_add_revolved_profile(
            bm,
            [
                (0.0208, 0.0022),
                (0.0200, -0.0028),
                (0.0156, -0.0028),
                (0.0153, 0.0026),
            ],
            28, 1, mtx=fm, smooth=True, uv_scale=6.0
        )
        # Layer C: Stepped machined brass/gunmetal emitter muzzle barrel (peaking cleanly at +0.0048 -> R = 0.1342..0.1350)
        bm_add_revolved_profile(
            bm,
            [
                (0.0154, -0.0022),
                (0.0150, 0.0036),
                (0.0130, 0.0048),
                (0.0108, 0.0048),
                (0.0100, 0.0008),
            ],
            28, 2, mtx=fm, smooth=True, uv_scale=6.0
        )
        # Layer D: Glowing convex inner emitter lens core -> EXACT material 'RemoteEmitterCore' (index 3)
        lens_prof = [
            (0.0102, 0.0004),
            (0.0096, 0.0024),
            (0.0066, 0.0038),
            (0.0024, 0.0043),
            (0.0001, 0.0044),
        ]
        bm_add_revolved_profile(bm, lens_prof, 24, 3, mtx=fm, cap_top=True, smooth=True, uv_scale=10.0)

    # 4. 8 Recessed Square & Hexagonal Access Panel Greebles (flush-seated cleanly between the 8 emitter ports!)
    #    4 beveled rectangular maintenance panels at (+28 deg, az 45/135/225/315)
    for az in (45.0, 135.0, 225.0, 315.0):
        gm = _surface_frame_on_sphere(28.0, az, R_HULL - 0.0026)
        bm_add_box(bm, (0.034, 0.026, 0.0052), gm, 1, bevel=0.0014, segs=1, smooth=False)
        bm_add_box(bm, (0.027, 0.019, 0.0034), gm @ Matrix.Translation((0.0, 0.0, 0.0014)), 0, bevel=0.0010, segs=1, smooth=False)
        for sx in (-0.0065, 0.0065):
            bm_add_box(bm, (0.0044, 0.0125, 0.0022), gm @ Matrix.Translation((sx, 0.0, 0.0024)), 1, bevel=0.0005, segs=1, smooth=False)

    #    4 beveled hexagonal sensor/access greeble plates at (-28 deg, az 0/90/180/270)
    for az in (0.0, 90.0, 180.0, 270.0):
        hm = _surface_frame_on_sphere(-28.0, az, R_HULL - 0.0015)
        bm_add_revolved_profile(
            bm,
            [(0.022, -0.002), (0.021, 0.0025), (0.0185, 0.0040), (0.014, 0.0040), (0.013, 0.0015)],
            6, 1, mtx=hm, smooth=False, uv_scale=8.0
        )
        bm_add_revolved_profile(
            bm,
            [(0.0135, 0.0010), (0.0125, 0.0032), (0.0001, 0.0032)],
            6, 2, mtx=hm, cap_top=True, smooth=False, uv_scale=10.0
        )

    #    4 small precision dorsal/ventral micro-sensor studs at +/- 60 deg
    for sign, az_off in ((1.0, 45.0), (-1.0, 0.0)):
        for k in range(4):
            sm = _surface_frame_on_sphere(sign * 58.0, az_off + k * 90.0, R_HULL - 0.0018)
            bm_add_revolved_profile(
                bm,
                [(0.0115, -0.002), (0.0110, 0.0028), (0.0085, 0.0044), (0.0055, 0.0044), (0.0050, 0.0020)],
                24, 1, mtx=sm, cap_top=True, smooth=True, uv_scale=10.0
            )

    # 5. Top & Bottom Beveled Micro-Repulsor Thruster Grilles (+/- Z poles, outer peak <= 0.1348 m)
    for sign in (1.0, -1.0):
        z_ring = math.sqrt(R_HULL * R_HULL - R_POLE_HOLE * R_POLE_HOLE) * sign
        pm = Matrix.Translation((0.0, 0.0, z_ring)) @ (Matrix.Identity(4) if sign > 0 else Matrix.Rotation(math.pi, 4, "X"))
        # Outer beveled gunmetal thruster bezel ring (28 segs)
        bm_add_revolved_profile(
            bm,
            [
                (R_POLE_HOLE + 0.0035, -0.0035),
                (R_POLE_HOLE + 0.0025, 0.0025),
                (R_POLE_HOLE - 0.0020, 0.0050),
                (R_POLE_HOLE - 0.0065, 0.0050),
                (R_POLE_HOLE - 0.0075, -0.0055),
                (0.0001, -0.0055),
            ],
            28, 1, mtx=pm, smooth=True, uv_scale=8.0
        )
        # Recessed faint cyan repulsor core disk at base of polar throat
        bm_add_revolved_profile(bm, [(0.022, -0.0050), (0.020, -0.0035)], 24, 4, mtx=pm, cap_top=True, smooth=False, uv_scale=10.0)
        # 5 parallel beveled thruster louver grille vanes across aperture
        for gi in range(-2, 3):
            gy = gi * 0.0085
            vane_len = 2.0 * math.sqrt(max(0.0001, (R_POLE_HOLE - 0.0055) ** 2 - gy * gy))
            vm = pm @ Matrix.Translation((0.0, gy, 0.0012)) @ Matrix.Rotation(math.radians(16.0), 4, "X")
            bm_add_box(bm, (vane_len, 0.0026, 0.0055), vm, 0, bevel=0.0006, segs=1, smooth=False)

    # Fine-scale normalize so max 3D radius is EXACTLY 0.1350 m (diameter = 0.270 m)
    cur_max_r = max(v.co.length for v in bm.verts)
    if cur_max_r > 1e-6:
        s_fix = 0.1350 / cur_max_r
        bmesh.ops.transform(bm, matrix=Matrix.Diagonal((s_fix, s_fix, s_fix, 1.0)), verts=list(bm.verts))

    finalize_mesh_obj("DojoTrainingRemote", bm, mats, uv_scale=4.5, split_angle=38.0)
    return export_glb_and_stats(OUT_REMOTE)


# ==============================================================================
# ASSET 3: JEDI TEMPLE HOLOCRON / TRIAL ACTIVATOR PEDESTAL (dojo_holocron_pedestal.glb)
# ==============================================================================

def build_dojo_holocron_pedestal(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [3/3] Building dojo_holocron_pedestal.glb ===")
    reset_scene()

    # Exact required material names: PedestalRuneGlow, PedestalEmitterGlow
    mats = [
        make_pbr_mat("PedestalDarkMarble", tex["dark_slate"], normal_strength=0.85),                                      # 0
        make_pbr_mat("PedestalSandstone", tex["sandstone"], base_color=(1.04, 1.01, 0.96, 1.0), normal_strength=0.85),    # 1
        make_pbr_mat("PedestalBronze", tex["bronze"], base_color=(1.14, 1.08, 1.00, 1.0), normal_strength=0.70),          # 2
        make_pbr_mat("PedestalDarkBronze", tex["dark_bronze"], base_color=(1.18, 1.12, 1.04, 1.0), normal_strength=0.70), # 3
        make_pbr_mat(
            "PedestalRuneGlow",
            tex["pedestal_rune"],
            roughness=0.14,
            metallic=0.12,
            emi_color=(0.45, 0.92, 0.86),
            emi_strength=4.6,
        ),  # 4
        make_pbr_mat(
            "PedestalEmitterGlow",
            base_color=(0.18, 0.90, 1.0, 1.0),
            roughness=0.08,
            metallic=0.08,
            emi_color=(0.14, 0.88, 1.0),
            emi_strength=5.6,
        ),  # 5
    ]

    bm = bmesh.new()

    # 1. Two-Tier Beveled Octagonal Dark-Marble & Brushed-Bronze Base Plinth (Z = 0.0..0.22 m, outer R = 0.48 m)
    bm_add_revolved_profile(
        bm,
        [(0.480, 0.000), (0.480, 0.086), (0.464, 0.104), (0.430, 0.104)],
        8, 0, cap_bot=True, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.9
    )
    bm_add_revolved_profile(
        bm,
        [(0.448, 0.100), (0.452, 0.118), (0.444, 0.136), (0.422, 0.142)],
        8, 2, rot_offset=math.pi / 8.0, smooth=False, uv_scale=1.1
    )
    bm_add_revolved_profile(
        bm,
        [(0.425, 0.138), (0.398, 0.205), (0.382, 0.220), (0.330, 0.220)],
        8, 0, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.9
    )
    for k in range(8):
        a = math.pi / 8.0 + k * (math.tau / 8.0)
        cm = Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((0.456, 0.0, 0.056))
        bm_add_box(bm, (0.044, 0.046, 0.102), cm, 3, bevel=0.006, segs=1, smooth=False)

    # Smooth 32-seg brushed-bronze collar base ring transitioning into fluted shaft (Z = 0.215..0.265 m)
    bm_add_revolved_profile(
        bm,
        [(0.352, 0.215), (0.362, 0.232), (0.348, 0.252), (0.312, 0.265)],
        32, 2, smooth=True, uv_scale=1.2
    )

    # 2. Tapered Deep-Fluted Sandstone & Bronze Pedestal Column (Z = 0.24..0.84 m, crisp uninterrupted 20 flutes!)
    bm_add_fluted_shaft(bm, 0.292, 0.236, 0.245, 0.840, flutes=20, flute_depth=0.020, mat=1, z_steps=5, uv_scale=0.35)

    # Upper sculpted bronze necking torus (Z = 0.798..0.846 m)
    bm_add_revolved_profile(
        bm,
        [(0.238, 0.798), (0.265, 0.812), (0.268, 0.832), (0.250, 0.846)],
        32, 2, smooth=True, uv_scale=1.4
    )

    # 4 Sculpted Chamfered Brushed-Bronze Vertical Buttress Ribs (0/90/180/270 deg)
    for k in range(4):
        ang = k * (math.pi * 0.5)
        bm_butt = Matrix.Rotation(ang, 4, "Z")
        pts_b = [
            Vector((0.335, 0.0, 0.220)),
            Vector((0.312, 0.0, 0.420)),
            Vector((0.288, 0.0, 0.640)),
            Vector((0.278, 0.0, 0.830)),
            Vector((0.342, 0.0, 0.892)),
        ]
        pts_w = [bm_butt @ p for p in pts_b]
        cs_b = [(-0.028, -0.036), (0.028, -0.036), (0.036, 0.0), (0.022, 0.034), (-0.022, 0.034), (-0.036, 0.0)]
        bm_add_swept_tube(bm, pts_w, cs_b, 2, up_hint=bm_butt @ Vector((1.0, 0.0, 0.0)), smooth=False, uv_scale=1.2)
        bm_add_box(bm, (0.068, 0.082, 0.072), bm_butt @ Matrix.Translation((0.295, 0.0, 0.541)), 3, bevel=0.008, segs=1, smooth=False)

    # 4 Recessed Glowing Golden-Cyan Force Rune Vertical Channels (45/135/225/315 deg, Z = 0.29..0.78 m — ZERO mid-ring clipping!)
    for k in range(4):
        ang = math.pi * 0.25 + k * (math.pi * 0.5)
        tilt = math.atan2(0.292 - 0.236, 0.840 - 0.245)
        rm = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((0.278, 0.0, 0.535)) @ Matrix.Rotation(-tilt, 4, "Y")
        # Outer stepped dark-bronze vertical rune bezel protruding cleanly clear of mid-shaft belt ring!
        bm_add_box(bm, (0.042, 0.104, 0.500), rm, 3, bevel=0.006, segs=1, smooth=False)
        bm_add_box(bm, (0.026, 0.116, 0.460), rm @ Matrix.Translation((-0.008, 0.0, 0.0)), 2, bevel=0.005, segs=1, smooth=False)
        for sz in (-0.254, 0.254):
            bm_add_box(bm, (0.052, 0.118, 0.028), rm @ Matrix.Translation((0.004, 0.0, sz)), 2, bevel=0.005, segs=1, smooth=False)
        # Dedicated UV-mapped glowing Force Rune strip (EXACT material 'PedestalRuneGlow' = index 4!)
        tmp_r = bmesh.new()
        uv_l = tmp_r.loops.layers.uv.verify()
        hw, hh = 0.040, 0.232
        x_face = 0.0225
        v0 = tmp_r.verts.new((x_face, -hw, -hh))
        v1 = tmp_r.verts.new((x_face, hw, -hh))
        v2 = tmp_r.verts.new((x_face, hw, hh))
        v3 = tmp_r.verts.new((x_face, -hw, hh))
        f = tmp_r.faces.new([v0, v1, v2, v3])
        f.material_index = 4
        f.smooth = False
        for lp, uv in zip(f.loops, [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]):
            lp[uv_l].uv = uv
        _merge_bm(bm, tmp_r, rm)

    # 3. Flared Octagonal Bronze Emitter Bowl Crown (Z = 0.84..0.945 m so 4 sweeping prongs rise dramatically to Z = 1.020 m!)
    bm_add_revolved_profile(
        bm,
        [
            (0.252, 0.838),
            (0.328, 0.878),
            (0.376, 0.916),
            (0.366, 0.930),
            (0.335, 0.930),
        ],
        8, 0, rot_offset=math.pi / 8.0, smooth=False, uv_scale=1.0
    )
    # Beveled brushed-bronze crown rim & concave machined interior emitter dish (32-seg smooth!)
    bm_add_revolved_profile(
        bm,
        [
            (0.370, 0.912),
            (0.382, 0.928),
            (0.368, 0.944),
            (0.324, 0.944),
            (0.302, 0.928),
            (0.232, 0.900),
            (0.175, 0.890),
        ],
        32, 2, smooth=True, uv_scale=1.3
    )
    # Dark-bronze focus aperture bezel collar surrounding the cyan emitter lens
    bm_add_revolved_profile(
        bm,
        [(0.184, 0.888), (0.176, 0.908), (0.154, 0.908), (0.148, 0.892)],
        32, 3, smooth=True, uv_scale=1.6
    )
    # Recessed Domed Glowing Cyan Emitter Lens -> EXACT material 'PedestalEmitterGlow' (index 5)
    bm_add_revolved_profile(
        bm,
        [
            (0.150, 0.890),
            (0.144, 0.906),
            (0.108, 0.918),
            (0.055, 0.925),
            (0.001, 0.928),
        ],
        32, 5, cap_top=True, smooth=True, uv_scale=2.0
    )

    # 4. 4 Dramatic Angled Chamfered Bronze Focus Prongs cradling the emitter lens (top tips at EXACT Z = 1.020 m!)
    for k in range(4):
        ang = k * (math.pi * 0.5)
        r_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
        t_dir = Vector((-math.sin(ang), math.cos(ang), 0.0))
        stations = [
            (0.362, 0.895, 0.046, 0.026),
            (0.352, 0.938, 0.042, 0.024),
            (0.312, 0.978, 0.032, 0.020),
            (0.264, 1.008, 0.022, 0.014),
            (0.228, 1.020, 0.011, 0.008),
        ]
        tmp_p = bmesh.new()
        rings = []
        for rad, zz, hw, ht in stations:
            c = r_dir * rad + Vector((0.0, 0.0, zz))
            ch_w = hw * 0.65
            ch_t = ht * 0.65
            ring = [
                tmp_p.verts.new(c - t_dir * ch_w - r_dir * ht),
                tmp_p.verts.new(c + t_dir * ch_w - r_dir * ht),
                tmp_p.verts.new(c + t_dir * hw - r_dir * ch_t),
                tmp_p.verts.new(c + t_dir * hw + r_dir * ch_t),
                tmp_p.verts.new(c + t_dir * ch_w + r_dir * ht),
                tmp_p.verts.new(c - t_dir * ch_w + r_dir * ht),
                tmp_p.verts.new(c - t_dir * hw + r_dir * ch_t),
                tmp_p.verts.new(c - t_dir * hw - r_dir * ch_t),
            ]
            rings.append(ring)
        f_b = tmp_p.faces.new(list(reversed(rings[0]))); f_b.material_index = 2; f_b.smooth = False
        f_t = tmp_p.faces.new(rings[-1]); f_t.material_index = 2; f_t.smooth = False
        for si in range(len(rings) - 1):
            a_r, b_r = rings[si], rings[si + 1]
            for j in range(8):
                jn = (j + 1) % 8
                f = tmp_p.faces.new([a_r[j], a_r[jn], b_r[jn], b_r[j]])
                f.material_index = 2
                f.smooth = True
        _merge_bm(bm, tmp_p)

        # Inner dark-bronze energy conduit spine + glowing cyan focus emitter strip on the inward face of each prong
        pm_in = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((0.288, 0.0, 0.966)) @ Matrix.Rotation(math.radians(-46.0), 4, "Y")
        bm_add_box(bm, (0.016, 0.024, 0.130), pm_in, 3, bevel=0.003, segs=1, smooth=False)
        bm_add_box(bm, (0.010, 0.014, 0.044), pm_in @ Matrix.Translation((-0.006, 0.0, 0.036)), 5, bevel=0.002, segs=1, smooth=False)

    # Guarantee EXACT base at Z = 0.000 m and top cradle tips at Z = 1.020 m
    min_z = min(v.co.z for v in bm.verts)
    if abs(min_z) > 1e-6:
        bmesh.ops.transform(bm, matrix=Matrix.Translation((0.0, 0.0, -min_z)), verts=list(bm.verts))

    finalize_mesh_obj("DojoHolocronPedestal", bm, mats, uv_scale=1.1, split_angle=40.0)
    return export_glb_and_stats(OUT_PEDESTAL)


# ==============================================================================
# MANDATORY 3-PANEL CLOSE-UP EEVEE VISUAL AUDIT CONTACT SHEET
# ==============================================================================

def _setup_eevee_world(scn: bpy.types.Scene, bg_col, bg_str: float) -> None:
    scn.render.engine = "BLENDER_EEVEE"
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scn.view_settings.exposure = 0.15
    scn.world = bpy.data.worlds.new("AuditWorld")
    if scn.world.node_tree is None:
        scn.world.use_nodes = True
    bg = scn.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (*bg_col, 1.0)
        bg.inputs["Strength"].default_value = bg_str


def _add_light(scn: bpy.types.Scene, name: str, ltype: str, loc, energy: float, color, rot=(0, 0, 0), radius: float = 0.35) -> None:
    ld = bpy.data.lights.new(name, type=ltype)
    ld.energy = energy
    ld.color = color
    if hasattr(ld, "shadow_soft_size"):
        ld.shadow_soft_size = radius
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc
    lo.rotation_euler = rot
    scn.collection.objects.link(lo)


def _aim_camera(scn: bpy.types.Scene, loc, target, lens: float) -> None:
    cd = bpy.data.cameras.new("AuditCam")
    cd.lens = lens
    cd.clip_start = 0.02
    cd.clip_end = 120.0
    cam = bpy.data.objects.new("AuditCam", cd)
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scn.collection.objects.link(cam)
    scn.camera = cam


def render_three_panel_audit() -> Path:
    print("\n=== Rendering 3-Panel EEVEE Visual Audit Contact Sheet ===")
    panels: list[tuple[str, Path]] = []

    # ------------------------------------------------------------------
    # PANEL 1: Wide Interior View of temple_lightsaber_dojo.glb
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_eevee_world(scn, (0.26, 0.17, 0.11), 1.35)  # Warm Coruscant dusk skylight streaming through open oculus!
    scn.render.resolution_x = 1200
    scn.render.resolution_y = 820
    bpy.ops.import_scene.gltf(filepath=str(OUT_DOJO))

    # Golden Coruscant sunlight pouring diagonally down through the open skylight oculus onto the Jedi Crest
    _add_light(scn, "OculusSun", "SUN", (0, 0, 22), 5.2, (1.0, 0.84, 0.62), rot=(math.radians(26), math.radians(-18), math.radians(20)))
    # Soft warm skylight area/point fill directly under the oculus + subtle interior bounce
    _add_light(scn, "OculusGlow", "POINT", (0.0, 0.0, 14.0), 4800.0, (1.0, 0.84, 0.62), radius=2.6)
    _add_light(scn, "DaisFill", "POINT", (0.0, 0.0, 4.5), 1400.0, (0.98, 0.86, 0.72), radius=2.2)
    # Warm amber sconce bounce lights at 4 columns visible in frame
    for k in range(8):
        a = math.radians(22.5 + k * 45.0)
        _add_light(scn, f"SconcePt_{k}", "POINT", (math.cos(a) * 9.5, math.sin(a) * 9.5, 3.2), 240.0, (1.0, 0.68, 0.30), radius=0.4)
    # Subtle cyan alcove bounce at the far cardinal alcove
    _add_light(scn, "AlcoveCyan", "POINT", (0.0, 11.4, 2.4), 220.0, (0.22, 0.82, 1.0), radius=0.6)

    # Eye-height VR camera standing near south promenade capturing Jedi Crest floor, blazing dusk windows, blast alcove, mezzanine & full Skylight Oculus!
    _aim_camera(scn, (1.55, -9.85, 2.05), (0.0, 1.80, 4.95), lens=15.8)
    p1 = TEX_CACHE / "_audit_panel_1_dojo.png"
    scn.render.filepath = str(p1)
    bpy.ops.render.render(write_still=True)
    panels.append(("1. TEMPLE LIGHTSABER DOJO (INTERIOR)", p1))

    # ------------------------------------------------------------------
    # PANEL 2: Macro Close-Up of dojo_training_remote.glb
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_eevee_world(scn, (0.025, 0.032, 0.048), 0.78)
    scn.render.resolution_x = 820
    scn.render.resolution_y = 820
    bpy.ops.import_scene.gltf(filepath=str(OUT_REMOTE))

    # Dramatic studio key + cool fill + warm golden rim lighting to showcase machined titanium bevels, emitter ports & equatorial micro-ribs
    _add_light(scn, "Key", "POINT", (0.55, -0.62, 0.50), 34.0, (1.0, 0.94, 0.86), radius=0.18)
    _add_light(scn, "Fill", "POINT", (-0.65, -0.45, 0.16), 18.0, (0.52, 0.78, 1.0), radius=0.22)
    _add_light(scn, "EqHighlight", "POINT", (0.18, -0.46, 0.0), 8.5, (0.88, 0.92, 1.0), radius=0.14)
    _add_light(scn, "Rim", "POINT", (-0.25, 0.72, 0.44), 30.0, (1.0, 0.74, 0.38), radius=0.14)
    _add_light(scn, "UnderBounce", "POINT", (0.15, -0.35, -0.58), 10.0, (0.72, 0.78, 0.92), radius=0.20)

    _aim_camera(scn, (0.26, -0.40, 0.21), (0.0, 0.0, 0.0), lens=57.0)
    p2 = TEX_CACHE / "_audit_panel_2_remote.png"
    scn.render.filepath = str(p2)
    bpy.ops.render.render(write_still=True)
    panels.append(("2. MARKSMAN-H TRAINING REMOTE (MACRO)", p2))

    # ------------------------------------------------------------------
    # PANEL 3: Close-Up of dojo_holocron_pedestal.glb
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_eevee_world(scn, (0.028, 0.034, 0.048), 0.82)
    scn.render.resolution_x = 820
    scn.render.resolution_y = 820
    bpy.ops.import_scene.gltf(filepath=str(OUT_PEDESTAL))

    # Ground dark marble stage floor for clean shadow grounding
    bm_st = bmesh.new()
    bm_add_box(bm_st, (6.0, 6.0, 0.08), Matrix.Translation((0.0, 0.0, -0.04)), 0, bevel=0.0, smooth=False)
    m_st = make_pbr_mat("StageFloor", base_color=(0.048, 0.052, 0.064, 1.0), roughness=0.28, metallic=0.12)
    finalize_mesh_obj("StageFloor", bm_st, [m_st])

    _add_light(scn, "Key", "POINT", (1.85, -2.05, 2.35), 340.0, (1.0, 0.91, 0.78), radius=0.45)
    _add_light(scn, "Fill", "POINT", (-1.85, -1.55, 1.50), 145.0, (0.54, 0.82, 1.0), radius=0.55)
    _add_light(scn, "Rim", "POINT", (-0.65, 2.20, 2.00), 210.0, (1.0, 0.80, 0.48), radius=0.40)
    _add_light(scn, "EmitterBounce", "POINT", (0.0, 0.0, 1.08), 26.0, (0.18, 0.90, 1.0), radius=0.14)

    # Elevated 3/4 view showcasing the dark marble plinth, fluted column, runes, 4 chamfered prongs & glowing cyan emitter bowl!
    _aim_camera(scn, (1.02, -1.48, 1.38), (0.0, 0.0, 0.56), lens=44.0)
    p3 = TEX_CACHE / "_audit_panel_3_pedestal.png"
    scn.render.filepath = str(p3)
    bpy.ops.render.render(write_still=True)
    panels.append(("3. HOLOCRON TRIAL PEDESTAL (CLOSE-UP)", p3))

    # ------------------------------------------------------------------
    # COMPOSE 3-PANEL CONTACT SHEET (2840 x 870)
    # ------------------------------------------------------------------
    pad = 12
    bar_h = 38
    ims = [Image.open(p).convert("RGB") for _, p in panels]
    total_w = sum(im.width for im in ims) + pad * (len(ims) + 1)
    total_h = max(im.height for im in ims) + bar_h + pad * 2
    sheet = Image.new("RGB", (total_w, total_h), (14, 17, 24))
    draw = ImageDraw.Draw(sheet)

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 20)
    except Exception:
        font = ImageFont.load_default()

    cur_x = pad
    for (title, _), im in zip(panels, ims):
        draw.rectangle([cur_x, pad, cur_x + im.width, pad + bar_h], fill=(24, 30, 42))
        draw.text((cur_x + 14, pad + 7), title, fill=(235, 212, 165), font=font)
        sheet.paste(im, (cur_x, pad + bar_h))
        cur_x += im.width + pad

    AUDIT_PNG.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(AUDIT_PNG, format="PNG", optimize=True)
    print(f"[AUDIT SHEET SAVED] {AUDIT_PNG} ({total_w}x{total_h})")
    return AUDIT_PNG


# ==============================================================================
# MAIN
# ==============================================================================

def main() -> None:
    print("=== Order 66 v2.1.0 — Building Film-Reference Jedi Temple Dojo Assets ===")
    tex = generate_dojo_textures()
    s1 = build_temple_lightsaber_dojo(tex)
    s2 = build_dojo_training_remote(tex)
    s3 = build_dojo_holocron_pedestal(tex)
    audit_path = render_three_panel_audit()

    print("\n================ FINAL BUILD SUMMARY ================")
    for st in (s1, s2, s3):
        print(
            f"  {st['path']}\n"
            f"    Size: {st['size_mb']:.2f} MB | Tris: {st['tris']:,}\n"
            f"    Blender Bounds: min={st['blender_bounds_min']} max={st['blender_bounds_max']} "
            f"| max_r_xy={st['max_r_xy']} | max_r_3d={st['max_r_3d']}\n"
            f"    Materials ({len(st['materials'])}): {', '.join(st['materials'])}"
        )
    print(f"  Audit Sheet: {audit_path}")
    print("=====================================================")


if __name__ == "__main__":
    main()
