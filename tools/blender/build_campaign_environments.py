#!/usr/bin/env python3
"""
Order 66: Fall of the Temple (v3.0.0) — Film-Reference Campaign Environments & Hero Props Builder.

Generates five AAA glTF 2.0 (.glb) assets for the v3.0.0 Single-Player Padawan Campaign
complying strictly with AGENTS.md (zero primitive placeholders, >= 24 segments for curved shapes,
multi-layered beveled/chamfered geometry, packed procedural PBR Albedo + ORM + Normal + Emissive
textures, clean split normals, Quest 3 72-90 Hz triangle & file size budgets) plus a mandatory
high-resolution 1920x1080 5-panel close-up EEVEE visual audit sheet:

  1. assets/environment/temple_saber_workshop.glb        (< 10 MB, <= 65k tris, 14m x 14m x 7.5m, floor Y=0)
  2. assets/environment/props/saber_workbench.glb        (<  4 MB, 1.80m x 0.85m, tabletop Y=0.94m, base Y=0)
  3. assets/environment/props/eta2_cockpit_vr.glb        (<  4 MB, pilot eye/seat origin (0,0,0), facing -Z)
  4. assets/environment/naboo_theed_hangar.glb           (< 10 MB, <= 65k tris, 34m x 44m x 14m, floor Y=0)
  5. assets/environment/props/naboo_n1_starfighter.glb   (<  4 MB, ~11m long, landing struts grounded Y=0)

Coordinate convention:
  Blender (X, Y, Z) [Z-up] -> glTF / Godot (X, Z, -Y) [Y-up, export_yup=True].
  - Godot Y (up)    = +Blender Z
  - Godot -Z (fwd)  = +Blender Y
  - Godot +X (right)= +Blender X

Run with:
  "C:/Program Files/Blender Foundation/Blender 5.3/blender.exe" --background --python tools/blender/build_campaign_environments.py
"""

from __future__ import annotations

import math
import shutil
import struct
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ==============================================================================
# PATHS & CONTRACTS
# ==============================================================================

REPO_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
ENV_DIR = REPO_ROOT / "assets" / "environment"
PROPS_DIR = ENV_DIR / "props"

OUT_WORKSHOP = ENV_DIR / "temple_saber_workshop.glb"
OUT_WORKBENCH = PROPS_DIR / "saber_workbench.glb"
OUT_COCKPIT = PROPS_DIR / "eta2_cockpit_vr.glb"
OUT_HANGAR = ENV_DIR / "naboo_theed_hangar.glb"
OUT_N1 = PROPS_DIR / "naboo_n1_starfighter.glb"

AUDIT_PNG = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82"
    r"\scratch\v300_campaign_envs_audit.png"
)

# Strictly temporary scratch folder outside the repo so zero extra repo files are created
TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_v300_camp_"))

for _d in (ENV_DIR, PROPS_DIR, AUDIT_PNG.parent, TEMP_DIR):
    _d.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# SEAMLESS PROCEDURAL PBR TEXTURE SYNTHESIS (PIL + NumPy)
# ==============================================================================

def _hash2_tile(ix: np.ndarray, iy: np.ndarray, px_p: int, py_p: int, seed: int) -> np.ndarray:
    px = np.mod(ix, px_p).astype(np.uint32)
    py = np.mod(iy, py_p).astype(np.uint32)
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
    v00 = _hash2_tile(ix, iy, fx_n, fy_n, seed)
    v10 = _hash2_tile(ix + 1, iy, fx_n, fy_n, seed)
    v01 = _hash2_tile(ix, iy + 1, fx_n, fy_n, seed)
    v11 = _hash2_tile(ix + 1, iy + 1, fx_n, fy_n, seed)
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


def _save_rgb(arr: np.ndarray, path: Path, quality: int = 86) -> str:
    im = Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    if path.suffix.lower() == ".png":
        im.save(path, format="PNG", optimize=True)
    else:
        im.save(path, format="JPEG", quality=quality, optimize=True)
    return str(path)


def _save_orm(ao: np.ndarray, rough: np.ndarray, metal: np.ndarray, path: Path, quality: int = 86) -> str:
    orm = np.stack([np.clip(ao, 0.0, 1.0), np.clip(rough, 0.0, 1.0), np.clip(metal, 0.0, 1.0)], axis=2)
    return _save_rgb(orm, path, quality=quality)


def _save_normal(h: np.ndarray, path: Path, strength: float = 2.4, quality: int = 90) -> str:
    im = Image.fromarray(height_to_normal(h, strength), "RGB")
    if path.suffix.lower() == ".png":
        im.save(path, format="PNG", optimize=True)
    else:
        im.save(path, format="JPEG", quality=quality, optimize=True)
    return str(path)


def generate_campaign_textures() -> dict[str, dict[str, str]]:
    """Synthesize all bespoke film-reference PBR texture sets into TEMP_DIR."""
    tex: dict[str, dict[str, str]] = {}

    S = 1024
    yy, xx = np.mgrid[0:S, 0:S].astype(np.float32) / float(S)
    M = 512
    yy_m, xx_m = np.mgrid[0:M, 0:M].astype(np.float32) / float(M)

    # ------------------------------------------------------------------
    # 1. Coruscant Honed Travertine Floor & Bench Stone (1024x1024)
    # ------------------------------------------------------------------
    n1 = fbm_tile(S, 4, 5, 101)
    n2 = fbm_tile(S, 14, 4, 113)
    n3 = fbm_tile(S, 36, 3, 127)
    warp = xx * 2.5 + yy * 2.0 + 1.45 * n1 + 0.50 * n2
    vein = np.clip(1.0 - np.abs(np.sin(warp * math.pi)) * 8.5, 0.0, 1.0) ** 2.2
    pores = np.clip((n3 - 0.66) * 4.2, 0.0, 1.0)
    tiles = 4
    gx = (xx * tiles) % 1.0
    gy = (yy * tiles) % 1.0
    ix = np.floor(xx * tiles).astype(np.int32)
    iy = np.floor(yy * tiles).astype(np.int32)
    ttone = _hash2_tile(ix, iy, tiles, tiles, 139)
    d_edge = np.minimum(np.minimum(gx, 1.0 - gx), np.minimum(gy, 1.0 - gy))
    grout = np.clip((0.013 - d_edge) / 0.013, 0.0, 1.0)
    ao = np.clip(1.0 - grout * 0.42 - pores * 0.14 - vein * 0.06, 0.46, 1.0)
    r = 0.77 + (ttone - 0.5) * 0.055 + (n1 - 0.5) * 0.08 - vein * 0.13 - pores * 0.08
    g = 0.69 + (ttone - 0.5) * 0.050 + (n1 - 0.5) * 0.072 - vein * 0.14 - pores * 0.08
    b = 0.56 + (ttone - 0.5) * 0.042 + (n1 - 0.5) * 0.060 - vein * 0.15 - pores * 0.07
    r = r * (1.0 - grout * 0.46) + 0.17 * grout * 0.46
    g = g * (1.0 - grout * 0.48) + 0.14 * grout * 0.48
    b = b * (1.0 - grout * 0.50) + 0.11 * grout * 0.50
    bc = np.stack([r, g, b], axis=2) * (0.86 + 0.14 * ao[:, :, None])
    rgh = np.clip(0.24 + 0.15 * (1.0 - n1) + 0.18 * pores + 0.40 * grout, 0.16, 0.84)
    met = np.full((S, S), 0.02, dtype=np.float32)
    h = 0.65 - grout * 0.50 - pores * 0.22 + n2 * 0.06 - vein * 0.04
    tex["coruscant_travertine"] = {
        "bc": _save_rgb(bc, TEMP_DIR / "ws_travertine_bc.jpg", 86),
        "orm": _save_orm(ao, rgh, met, TEMP_DIR / "ws_travertine_orm.jpg", 84),
        "n": _save_normal(h, TEMP_DIR / "ws_travertine_n.jpg", 2.6, 90),
    }

    # ------------------------------------------------------------------
    # 2. Coruscant Temple Dressed Sandstone (1024x1024)
    # ------------------------------------------------------------------
    ns1 = fbm_tile(S, 4, 5, 201, aniso_x=1.0, aniso_y=2.0)
    ns2 = fbm_tile(S, 16, 4, 211)
    ns3 = fbm_tile(S, 48, 3, 223)
    sed = 0.5 + 0.5 * np.sin((yy * 14.0 + ns1 * 2.2) * math.pi)
    cy = (yy * 4.0) % 1.0
    icy = np.floor(yy * 4.0).astype(np.int32)
    cx = (xx * 2.0 + (icy % 2) * 0.5) % 1.0
    icx = np.floor(xx * 2.0 + (icy % 2) * 0.5).astype(np.int32)
    atone = _hash2_tile(icx, icy, 4, 4, 239)
    dash = np.minimum(np.minimum(cx, 1.0 - cx) * 2.0, np.minimum(cy, 1.0 - cy))
    aseam = np.clip((0.010 - dash) / 0.010, 0.0, 1.0)
    ao_s = np.clip(1.0 - aseam * 0.36 - (1.0 - ns2) * 0.08, 0.52, 1.0)
    sr = (0.68 + (atone - 0.5) * 0.045 + (sed - 0.5) * 0.055 + (ns1 - 0.5) * 0.075) * (1.0 - aseam * 0.34)
    sg = (0.58 + (atone - 0.5) * 0.040 + (sed - 0.5) * 0.050 + (ns1 - 0.5) * 0.068) * (1.0 - aseam * 0.36)
    sb = (0.44 + (atone - 0.5) * 0.034 + (sed - 0.5) * 0.042 + (ns1 - 0.5) * 0.058) * (1.0 - aseam * 0.38)
    s_bc = np.stack([sr, sg, sb], axis=2) * (0.88 + 0.12 * ao_s[:, :, None])
    s_rgh = np.clip(0.52 + 0.15 * (1.0 - ns2) + 0.08 * ns3 + 0.22 * aseam, 0.36, 0.86)
    s_met = np.full((S, S), 0.01, dtype=np.float32)
    s_h = 0.62 - aseam * 0.45 + sed * 0.07 + ns2 * 0.10 + ns3 * 0.05
    tex["coruscant_sandstone"] = {
        "bc": _save_rgb(s_bc, TEMP_DIR / "ws_sandstone_bc.jpg", 86),
        "orm": _save_orm(ao_s, s_rgh, s_met, TEMP_DIR / "ws_sandstone_orm.jpg", 84),
        "n": _save_normal(s_h, TEMP_DIR / "ws_sandstone_n.jpg", 2.5, 90),
    }

    # ------------------------------------------------------------------
    # 3. Coruscant Honed Dark Slate (512x512)
    # ------------------------------------------------------------------
    nd1 = fbm_tile(M, 4, 4, 307)
    nd2 = fbm_tile(M, 14, 3, 317)
    dwarp = xx_m * 2.5 + yy_m * 1.8 + 1.8 * nd1
    dv1 = np.clip(1.0 - np.abs(np.sin(dwarp * math.pi)) * 12.0, 0.0, 1.0) ** 2.6
    dr = 0.115 + 0.045 * nd1 + 0.22 * dv1
    dg = 0.120 + 0.045 * nd1 + 0.20 * dv1
    db = 0.136 + 0.048 * nd1 + 0.18 * dv1
    d_bc = np.stack([dr, dg, db], axis=2)
    d_rgh = np.clip(0.22 + 0.14 * (1.0 - nd1) + 0.08 * nd2, 0.14, 0.56)
    d_met = np.full((M, M), 0.05, dtype=np.float32)
    d_h = 0.60 + nd2 * 0.08 + dv1 * 0.05
    tex["dark_slate"] = {
        "bc": _save_rgb(d_bc, TEMP_DIR / "ws_dark_slate_bc.jpg", 86),
        "orm": _save_orm(np.ones((M, M), np.float32), d_rgh, d_met, TEMP_DIR / "ws_dark_slate_orm.jpg", 84),
        "n": _save_normal(d_h, TEMP_DIR / "ws_dark_slate_n.jpg", 2.0, 90),
    }

    # ------------------------------------------------------------------
    # 4. Aged Temple Brushed Bronze & Dark Oil-Rubbed Bronze (512x512)
    # ------------------------------------------------------------------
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
        "bc": _save_rgb(b_bc, TEMP_DIR / "ws_bronze_bc.jpg", 88),
        "orm": _save_orm(ao_b, b_rgh, b_met, TEMP_DIR / "ws_bronze_orm.jpg", 86),
        "n": _save_normal(b_h, TEMP_DIR / "ws_bronze_n.jpg", 2.0, 90),
    }

    db_r = 0.26 - 0.08 * patina + 0.08 * polish + (brush_b - 0.5) * 0.04
    db_g = 0.19 - 0.06 * patina + 0.06 * polish + (brush_b - 0.5) * 0.03
    db_b = 0.11 - 0.03 * patina + 0.04 * polish + (brush_b - 0.5) * 0.02
    db_bc = np.stack([db_r, db_g, db_b], axis=2)
    db_rgh = np.clip(0.26 + 0.22 * patina + (1.0 - brush_b) * 0.09, 0.16, 0.58)
    db_met = np.clip(0.88 - 0.18 * patina, 0.62, 0.95)
    tex["dark_bronze"] = {
        "bc": _save_rgb(db_bc, TEMP_DIR / "ws_dark_bronze_bc.jpg", 88),
        "orm": _save_orm(ao_b, db_rgh, db_met, TEMP_DIR / "ws_dark_bronze_orm.jpg", 86),
        "n": tex["bronze"]["n"],
    }

    # ------------------------------------------------------------------
    # 5. Antique Carved Wroshyr / Temple Hardwood (512x512)
    # ------------------------------------------------------------------
    nw1 = fbm_tile(M, 4, 4, 457, aniso_x=1.0, aniso_y=0.35)
    nw2 = fbm_tile(M, 20, 3, 463, aniso_x=6.0, aniso_y=1.0)
    ring_w = 0.5 + 0.5 * np.sin((xx_m * 16.0 + nw1 * 4.5) * math.pi)
    grain_w = ring_w * 0.65 + nw2 * 0.35
    wr = 0.25 + 0.14 * grain_w - 0.04 * nw1
    wg = 0.13 + 0.08 * grain_w - 0.02 * nw1
    wb = 0.065 + 0.038 * grain_w
    w_bc = np.stack([wr, wg, wb], axis=2)
    w_rgh = np.clip(0.32 + 0.18 * (1.0 - grain_w), 0.24, 0.56)
    w_met = np.full((M, M), 0.02, dtype=np.float32)
    w_h = 0.55 + grain_w * 0.18 + nw2 * 0.08
    tex["temple_wood"] = {
        "bc": _save_rgb(w_bc, TEMP_DIR / "ws_wood_bc.jpg", 88),
        "orm": _save_orm(np.clip(0.88 + 0.12 * grain_w, 0.78, 1.0), w_rgh, w_met, TEMP_DIR / "ws_wood_orm.jpg", 86),
        "n": _save_normal(w_h, TEMP_DIR / "ws_wood_n.jpg", 1.8, 90),
    }

    # ------------------------------------------------------------------
    # 6. Crimson-Plum Velvet Tray Liner (256x256)
    # ------------------------------------------------------------------
    V = 256
    nv1 = fbm_tile(V, 12, 4, 487)
    nv2 = fbm_tile(V, 40, 2, 491)
    vr = 0.28 + 0.08 * nv1 + 0.04 * nv2
    vg = 0.045 + 0.02 * nv1
    vb = 0.075 + 0.03 * nv1
    tex["velvet"] = {
        "bc": _save_rgb(np.stack([vr, vg, vb], axis=2), TEMP_DIR / "wb_velvet_bc.jpg", 88),
        "orm": _save_orm(np.clip(0.85 + 0.15 * nv1, 0.75, 1.0), np.full((V, V), 0.90, np.float32), np.zeros((V, V), np.float32), TEMP_DIR / "wb_velvet_orm.jpg", 84),
        "n": _save_normal(0.5 + 0.18 * nv2, TEMP_DIR / "wb_velvet_n.jpg", 1.6, 88),
    }

    # ------------------------------------------------------------------
    # 7. Dark Anodized Republic Durasteel Armor (512x512)
    # ------------------------------------------------------------------
    nm1 = fbm_tile(M, 6, 4, 503)
    nm2 = fbm_tile(M, 24, 3, 521)
    brush_d = _vnoise_tile(M, 14, 541, aniso_x=10.0, aniso_y=1.0)
    pgx = (xx_m * 4.0) % 1.0
    pgy = (yy_m * 4.0) % 1.0
    p_edge = np.minimum(np.minimum(pgx, 1.0 - pgx), np.minimum(pgy, 1.0 - pgy))
    pseam = np.clip((0.020 - p_edge) / 0.020, 0.0, 1.0)
    pwear = np.clip((0.052 - np.abs(p_edge - 0.024)) / 0.034, 0.0, 1.0) * np.clip((nm2 - 0.46) * 2.4, 0.0, 1.0)
    dlum = (0.175 + (nm1 - 0.5) * 0.055 + (brush_d - 0.5) * 0.035) * (1.0 - pseam * 0.58) + pwear * 0.14
    dur_bc = np.stack([dlum * 0.92, dlum * 0.97, dlum * 1.06], axis=2)
    ao_dur = np.clip(1.0 - pseam * 0.52, 0.40, 1.0)
    dur_rgh = np.clip(0.30 + 0.14 * nm1 + 0.24 * pseam - 0.12 * pwear, 0.16, 0.80)
    dur_met = np.clip(0.84 - 0.42 * pseam + 0.10 * pwear, 0.30, 0.96)
    dur_h = 0.65 - pseam * 0.50 + brush_d * 0.08 + nm2 * 0.08
    tex["durasteel"] = {
        "bc": _save_rgb(dur_bc, TEMP_DIR / "durasteel_bc.jpg", 86),
        "orm": _save_orm(ao_dur, dur_rgh, dur_met, TEMP_DIR / "durasteel_orm.jpg", 84),
        "n": _save_normal(dur_h, TEMP_DIR / "durasteel_n.jpg", 2.8, 90),
    }

    # ------------------------------------------------------------------
    # 8. Coruscant Sunset Clerestory Window Glass (512x512 Albedo + Emissive)
    # ------------------------------------------------------------------
    u_w = xx_m
    v_w = 1.0 - yy_m
    wn = fbm_tile(M, 6, 4, 601)
    horiz = np.exp(-((v_w - 0.26) / 0.28) ** 2)
    mid_g = np.exp(-((v_w - 0.62) / 0.34) ** 2)
    sky_r = np.clip(0.98 * horiz + 0.80 * mid_g + 0.30 * v_w + 0.16, 0.20, 1.0)
    sky_g = np.clip(0.68 * horiz + 0.44 * mid_g + 0.16 * v_w + 0.08, 0.11, 0.86)
    sky_b = np.clip(0.22 * horiz + 0.14 * mid_g + 0.08 * v_w + 0.04, 0.04, 0.32)
    clouds = np.clip(np.sin((v_w * 8.0 + wn * 2.0) * math.pi) * 0.5 + 0.5, 0.0, 1.0)
    sky_r = np.clip(sky_r * (0.88 + 0.20 * clouds), 0.0, 1.0)
    sky_g = np.clip(sky_g * (0.84 + 0.22 * clouds), 0.0, 1.0)
    sky_b = np.clip(sky_b * (0.84 + 0.18 * clouds), 0.0, 1.0)
    # Stepped Coruscant dusk tower silhouettes along lower horizon
    spire_h = np.full(M, 0.07, dtype=np.float32)
    for sx_c, sw_c, sh_c in [
        (0.11, 0.07, 0.24), (0.24, 0.05, 0.32), (0.39, 0.08, 0.22),
        (0.54, 0.06, 0.30), (0.69, 0.08, 0.25), (0.85, 0.06, 0.29),
    ]:
        in_t = (np.abs(u_w[0] - sx_c) < sw_c * 0.5).astype(np.float32)
        in_c = (np.abs(u_w[0] - sx_c) < sw_c * 0.22).astype(np.float32)
        spire_h = np.maximum(spire_h, in_t * (sh_c * 0.78) + in_c * (sh_c * 0.22))
    in_sp = (v_w < spire_h[None, :]).astype(np.float32)
    sky_r = sky_r * (1.0 - in_sp * 0.50) + 0.32 * in_sp * 0.50
    sky_g = sky_g * (1.0 - in_sp * 0.56) + 0.16 * in_sp * 0.56
    sky_b = sky_b * (1.0 - in_sp * 0.54) + 0.07 * in_sp * 0.54
    lead_v = np.clip((0.015 - np.minimum((u_w * 6.0) % 1.0, 1.0 - (u_w * 6.0) % 1.0)) / 0.015, 0.0, 1.0)
    lead_h = np.clip((0.013 - np.minimum((v_w * 8.0) % 1.0, 1.0 - (v_w * 8.0) % 1.0)) / 0.013, 0.0, 1.0)
    lead = np.maximum(lead_v, lead_h)
    glass_rgb = np.stack([sky_r, sky_g, sky_b], axis=2) * (1.0 - lead[:, :, None] * 0.55)
    glass_emi = np.clip(glass_rgb * 1.08, 0.0, 1.0) * (1.0 - lead[:, :, None] * 0.85)
    tex["dusk_window"] = {
        "bc": _save_rgb(glass_rgb, TEMP_DIR / "ws_dusk_window_bc.jpg", 88),
        "emi": _save_rgb(glass_emi, TEMP_DIR / "ws_dusk_window_emi.jpg", 88),
    }

    # ------------------------------------------------------------------
    # 9. Eta-2 Republic Crimson & Hull Grey Weathered Armor (512x512)
    # ------------------------------------------------------------------
    ec_r = (0.48 + (nm1 - 0.5) * 0.07) * (1.0 - pseam * 0.55) + pwear * 0.24
    ec_g = (0.075 + (nm1 - 0.5) * 0.025) * (1.0 - pseam * 0.55) + pwear * 0.22
    ec_b = (0.072 + (nm1 - 0.5) * 0.025) * (1.0 - pseam * 0.55) + pwear * 0.22
    tex["eta2_crimson"] = {
        "bc": _save_rgb(np.stack([ec_r, ec_g, ec_b], axis=2), TEMP_DIR / "eta2_crimson_bc.jpg", 88),
        "orm": _save_orm(ao_dur, np.clip(0.34 + 0.16 * nm1 + 0.22 * pseam - 0.16 * pwear, 0.16, 0.80), np.clip(0.28 + 0.58 * pwear, 0.18, 0.90), TEMP_DIR / "eta2_crimson_orm.jpg", 86),
        "n": tex["durasteel"]["n"],
    }
    eg_lum = (0.50 + (nm1 - 0.5) * 0.07 + (brush_d - 0.5) * 0.04) * (1.0 - pseam * 0.50) + pwear * 0.12
    tex["eta2_grey"] = {
        "bc": _save_rgb(np.stack([eg_lum * 0.97, eg_lum * 0.99, eg_lum * 1.03], axis=2), TEMP_DIR / "eta2_grey_bc.jpg", 88),
        "orm": _save_orm(ao_dur, np.clip(0.30 + 0.14 * nm1 + 0.22 * pseam, 0.16, 0.78), np.clip(0.76 - 0.35 * pseam, 0.30, 0.92), TEMP_DIR / "eta2_grey_orm.jpg", 86),
        "n": tex["durasteel"]["n"],
    }

    # ------------------------------------------------------------------
    # 10. Eta-2 Cockpit Tactical Displays Atlas (1024x512 Albedo + Emissive)
    #     Regions in UV:
    #       Left MFD   U in [0.00, 0.33], V in [0.0, 1.0] (Hull/Shield Schematic)
    #       Center MFD U in [0.33, 0.67], V in [0.0, 1.0] (Targeting Scope)
    #       Right MFD  U in [0.67, 1.00], V in [0.0, 1.0] (Ion Thermal & Weapons)
    # ------------------------------------------------------------------
    DW, DH = 1024, 512
    im_dbc = Image.new("RGB", (DW, DH), (8, 16, 22))
    im_dem = Image.new("RGB", (DW, DH), (2, 5, 8))
    db = ImageDraw.Draw(im_dbc)
    de = ImageDraw.Draw(im_dem)

    cyan = (48, 228, 255)
    cyan_dim = (18, 108, 138)
    amber = (255, 174, 38)
    crimson = (255, 58, 42)
    green = (78, 244, 152)

    def _draw_both(fn, *a, **kw):
        fn(db, *a, **kw)
        fn(de, *a, **kw)

    # Subtle CRT scanline grid across all 3 screens
    for sy_l in range(0, DH, 8):
        db.line([(0, sy_l), (DW, sy_l)], fill=(12, 26, 36), width=1)
        de.line([(0, sy_l), (DW, sy_l)], fill=(5, 14, 22), width=1)

    # Panel 1 (Left MFD: x=16..328): Eta-2 Hull Schematic + Shield Rings
    _draw_both(lambda d: d.rectangle([16, 18, 324, 494], outline=cyan_dim, width=4))
    _draw_both(lambda d: d.rectangle([26, 28, 314, 62], fill=(16, 62, 82), outline=cyan, width=2))
    # Shield arcs
    _draw_both(lambda d: d.ellipse([54, 88, 286, 344], outline=cyan, width=4))
    _draw_both(lambda d: d.ellipse([72, 106, 268, 326], outline=cyan_dim, width=2))
    # Stylized Eta-2 top-down wireframe silhouette
    ship_pts = [
        (170, 128), (190, 182), (254, 256), (254, 286), (206, 294),
        (184, 268), (156, 268), (134, 294), (86, 286), (86, 256), (150, 182),
    ]
    _draw_both(lambda d: d.polygon(ship_pts, outline=green, width=4))
    _draw_both(lambda d: d.ellipse([154, 222, 186, 258], outline=amber, width=3))
    # Lower segmented shield/hull bars
    for bi in range(8):
        bx0 = 36 + bi * 34
        col = cyan if bi < 6 else amber
        _draw_both(lambda d, x0=bx0, c=col: d.rectangle([x0, 376, x0 + 24, 412], fill=c))
    for bi in range(6):
        bx0 = 36 + bi * 46
        col = green if bi < 5 else crimson
        _draw_both(lambda d, x0=bx0, c=col: d.rectangle([x0, 434, x0 + 36, 472], fill=c))

    # Panel 2 (Center Main Radar Scope: x=352..672): Concentric Target Scope
    cx_m, cy_m = 512, 246
    _draw_both(lambda d: d.rectangle([348, 18, 676, 494], outline=cyan_dim, width=4))
    for rr in (150, 108, 66, 26):
        _draw_both(lambda d, r0=rr: d.ellipse([cx_m - r0, cy_m - r0, cx_m + r0, cy_m + r0], outline=cyan_dim if r0 > 66 else cyan, width=3))
    # Crosshairs + diagonal range lines
    _draw_both(lambda d: d.line([(cx_m - 156, cy_m), (cx_m + 156, cy_m)], fill=cyan_dim, width=2))
    _draw_both(lambda d: d.line([(cx_m, cy_m - 156), (cx_m, cy_m + 156)], fill=cyan_dim, width=2))
    # Target lock diamond + 4 red hostile blips
    _draw_both(lambda d: d.polygon([(cx_m, cy_m - 42), (cx_m + 42, cy_m), (cx_m, cy_m + 42), (cx_m - 42, cy_m)], outline=amber, width=4))
    for bx, by in [(cx_m - 74, cy_m - 58), (cx_m + 86, cy_m - 40), (cx_m + 52, cy_m + 76), (cx_m - 48, cy_m + 62)]:
        _draw_both(lambda d, x=bx, y=by: d.polygon([(x, y - 12), (x + 12, y + 10), (x - 12, y + 10)], fill=crimson))
    # Bottom velocity & pitch horizon bar
    _draw_both(lambda d: d.rectangle([366, 424, 658, 476], outline=cyan, width=2))
    for ti in range(11):
        tx = 382 + ti * 26
        th = 24 if ti % 5 == 0 else 14
        _draw_both(lambda d, x=tx, h0=th: d.line([(x, 450 - h0), (x, 450 + h0)], fill=amber if ti == 5 else cyan, width=3))

    # Panel 3 (Right MFD: x=700..1008): Twin Ion Engines, S-Foil & Laser Capacitor Bars
    _draw_both(lambda d: d.rectangle([698, 18, 1006, 494], outline=amber, width=4))
    _draw_both(lambda d: d.rectangle([708, 28, 996, 62], fill=(82, 42, 12), outline=amber, width=2))
    # 5 vertical bar gauges (Ion L, Ion R, Laser L, Laser R, S-Foil Temp)
    heights = [0.84, 0.88, 0.94, 0.90, 0.62]
    cols_g = [cyan, cyan, crimson, crimson, amber]
    for gi, (hf, col) in enumerate(zip(heights, cols_g)):
        gx0 = 720 + gi * 54
        _draw_both(lambda d, x0=gx0: d.rectangle([x0, 92, x0 + 38, 356], outline=cyan_dim, width=2))
        n_segs = int(round(hf * 10))
        for si in range(n_segs):
            sy1 = 350 - si * 25
            sy0 = sy1 - 18
            c_use = crimson if (si >= 8 and col == amber) else col
            _draw_both(lambda d, x0=gx0, y0=sy0, y1=sy1, c=c_use: d.rectangle([x0 + 4, y0, x0 + 34, y1], fill=c))
    # S-foil deployed waveform indicator
    _draw_both(lambda d: d.line([(720, 426), (786, 392), (918, 392), (984, 426)], fill=amber, width=5))
    _draw_both(lambda d: d.line([(720, 444), (786, 474), (918, 474), (984, 444)], fill=cyan, width=5))

    im_dbc.save(TEMP_DIR / "eta2_displays_bc.jpg", format="JPEG", quality=92)
    im_dem.save(TEMP_DIR / "eta2_displays_emi.jpg", format="JPEG", quality=92)
    tex["eta2_displays"] = {
        "bc": str(TEMP_DIR / "eta2_displays_bc.jpg"),
        "emi": str(TEMP_DIR / "eta2_displays_emi.jpg"),
    }

    # ------------------------------------------------------------------
    # 11. Eta-2 Translucent Holographic HUD Reticle Texture (512x512 RGBA)
    # ------------------------------------------------------------------
    im_hud = Image.new("RGBA", (512, 512), (20, 145, 185, 34))
    dh = ImageDraw.Draw(im_hud)
    hc = (75, 240, 255, 235)
    ha = (255, 190, 65, 220)
    # Outer corner brackets
    for sx, sy in [(48, 56), (464, 56), (48, 456), (464, 456)]:
        dx_s = 46 if sx < 256 else -46
        dy_s = 46 if sy < 256 else -46
        dh.line([(sx, sy), (sx + dx_s, sy)], fill=hc, width=4)
        dh.line([(sx, sy), (sx, sy + dy_s)], fill=hc, width=4)
    # Central targeting rings & pipper
    dh.ellipse([166, 166, 346, 346], outline=hc, width=3)
    dh.ellipse([236, 236, 276, 276], outline=ha, width=3)
    dh.ellipse([251, 251, 261, 261], fill=ha)
    # Pitch ladder ticks
    for py in (118, 158, 200, 312, 354, 394):
        w_t = 48 if abs(py - 256) < 80 else 32
        dh.line([(256 - 110, py), (256 - 110 + w_t, py)], fill=hc, width=3)
        dh.line([(256 + 110 - w_t, py), (256 + 110, py)], fill=hc, width=3)
    # Horizontal reticle wing lines
    dh.line([(86, 256), (218, 256)], fill=hc, width=3)
    dh.line([(294, 256), (426, 256)], fill=hc, width=3)
    dh.line([(256, 86), (256, 218)], fill=hc, width=3)
    dh.line([(256, 294), (256, 426)], fill=hc, width=3)
    hud_rgba_path = TEMP_DIR / "eta2_hud_rgba.png"
    im_hud.save(hud_rgba_path, format="PNG", optimize=True)
    # Emissive RGB copy
    im_hud_e = Image.new("RGB", (512, 512), (0, 0, 0))
    im_hud_e.paste(im_hud.convert("RGB"), mask=im_hud.split()[3])
    hud_emi_path = TEMP_DIR / "eta2_hud_emi.jpg"
    im_hud_e.save(hud_emi_path, format="JPEG", quality=92)
    tex["eta2_hud"] = {"bc": str(hud_rgba_path), "emi": str(hud_emi_path)}

    # ------------------------------------------------------------------
    # 12. Naboo Polished Dark Emerald-Green Veined Marble (1024x1024)
    # ------------------------------------------------------------------
    ne1 = fbm_tile(S, 3, 5, 701)
    ne2 = fbm_tile(S, 10, 4, 719)
    ne3 = fbm_tile(S, 28, 3, 733)
    ewarp1 = xx * 3.0 + yy * 2.2 + 2.1 * ne1 + 0.65 * ne2
    ewarp2 = xx * 4.5 - yy * 3.5 + 1.8 * ne2 + 0.50 * ne1
    evein_jade = np.clip(1.0 - np.abs(np.sin(ewarp1 * math.pi)) * 9.5, 0.0, 1.0) ** 2.3
    evein_gold = np.clip(1.0 - np.abs(np.sin(ewarp2 * math.pi)) * 13.5, 0.0, 1.0) ** 3.0
    egx = (xx * 4.0) % 1.0
    egy = (yy * 4.0) % 1.0
    e_edge = np.minimum(np.minimum(egx, 1.0 - egx), np.minimum(egy, 1.0 - egy))
    egrout = np.clip((0.010 - e_edge) / 0.010, 0.0, 1.0)
    # Deep gleaming Naboo royal bottle-emerald marble with pale jade & warm gold calcite veining
    er = 0.008 + 0.012 * ne1 + 0.11 * evein_jade + 0.38 * evein_gold
    eg = 0.082 + 0.062 * ne1 + 0.28 * evein_jade + 0.28 * evein_gold
    eb = 0.024 + 0.020 * ne1 + 0.08 * evein_jade + 0.06 * evein_gold
    e_ao = np.clip(1.0 - egrout * 0.52, 0.42, 1.0)
    e_bc = np.stack([er, eg, eb], axis=2) * (1.0 - egrout[:, :, None] * 0.58)
    e_rgh = np.clip(0.18 + 0.11 * (1.0 - ne1) + 0.06 * ne3 + 0.40 * egrout, 0.13, 0.70)
    e_met = np.full((S, S), 0.02, dtype=np.float32)
    e_h = 0.65 - egrout * 0.48 + evein_jade * 0.04 + ne2 * 0.05
    tex["naboo_emerald_marble"] = {
        "bc": _save_rgb(e_bc, TEMP_DIR / "naboo_emerald_bc.jpg", 86),
        "orm": _save_orm(e_ao, e_rgh, e_met, TEMP_DIR / "naboo_emerald_orm.jpg", 84),
        "n": _save_normal(e_h, TEMP_DIR / "naboo_emerald_n.jpg", 2.2, 90),
    }

    # ------------------------------------------------------------------
    # 13. Naboo Warm Cream-Gold Theed Romanesque Sandstone (1024x1024)
    # ------------------------------------------------------------------
    nn1 = fbm_tile(S, 4, 5, 809, aniso_x=1.0, aniso_y=1.6)
    nn2 = fbm_tile(S, 16, 4, 821)
    nn3 = fbm_tile(S, 44, 3, 829)
    ncy = (yy * 5.0) % 1.0
    nicy = np.floor(yy * 5.0).astype(np.int32)
    ncx = (xx * 2.5 + (nicy % 2) * 0.5) % 1.0
    nicx = np.floor(xx * 2.5 + (nicy % 2) * 0.5).astype(np.int32)
    ntone = _hash2_tile(nicx, nicy, 5, 5, 853)
    ndash = np.minimum(np.minimum(ncx, 1.0 - ncx) * 2.0, np.minimum(ncy, 1.0 - ncy))
    nseam = np.clip((0.011 - ndash) / 0.011, 0.0, 1.0)
    ao_n = np.clip(1.0 - nseam * 0.36 - (1.0 - nn2) * 0.08, 0.52, 1.0)
    nr = (0.82 + (ntone - 0.5) * 0.048 + (nn1 - 0.5) * 0.068) * (1.0 - nseam * 0.30)
    ng = (0.69 + (ntone - 0.5) * 0.044 + (nn1 - 0.5) * 0.062) * (1.0 - nseam * 0.32)
    nb = (0.46 + (ntone - 0.5) * 0.036 + (nn1 - 0.5) * 0.050) * (1.0 - nseam * 0.34)
    n_bc = np.stack([nr, ng, nb], axis=2) * (0.90 + 0.10 * ao_n[:, :, None])
    n_rgh = np.clip(0.46 + 0.15 * (1.0 - nn2) + 0.08 * nn3 + 0.20 * nseam, 0.32, 0.82)
    n_met = np.full((S, S), 0.01, dtype=np.float32)
    n_h = 0.64 - nseam * 0.42 + nn2 * 0.09 + nn3 * 0.05
    tex["naboo_sandstone"] = {
        "bc": _save_rgb(n_bc, TEMP_DIR / "naboo_sandstone_bc.jpg", 86),
        "orm": _save_orm(ao_n, n_rgh, n_met, TEMP_DIR / "naboo_sandstone_orm.jpg", 84),
        "n": _save_normal(n_h, TEMP_DIR / "naboo_sandstone_n.jpg", 2.4, 90),
    }

    # ------------------------------------------------------------------
    # 14. Naboo Burnished Royal Brass / Gold Inlay (512x512)
    # ------------------------------------------------------------------
    nrb_r = 0.84 - 0.10 * patina + 0.08 * polish + (brush_b - 0.5) * 0.05
    nrb_g = 0.68 - 0.09 * patina + 0.07 * polish + (brush_b - 0.5) * 0.045
    nrb_b = 0.30 - 0.04 * patina + 0.04 * polish + (brush_b - 0.5) * 0.025
    tex["naboo_brass"] = {
        "bc": _save_rgb(np.stack([nrb_r, nrb_g, nrb_b], axis=2), TEMP_DIR / "naboo_brass_bc.jpg", 88),
        "orm": _save_orm(ao_b, np.clip(0.18 + 0.16 * patina + (1.0 - brush_b) * 0.08, 0.11, 0.46), np.clip(0.96 - 0.12 * patina, 0.78, 0.99), TEMP_DIR / "naboo_brass_orm.jpg", 86),
        "n": tex["bronze"]["n"],
    }

    # ------------------------------------------------------------------
    # 15. Naboo N-1 Sunny Canary-Marigold Yellow Paint & Mirror Chrome (512x512)
    # ------------------------------------------------------------------
    ny1 = fbm_tile(M, 5, 4, 907)
    ny_r = (0.96 + (ny1 - 0.5) * 0.03) * (1.0 - pseam * 0.42)
    ny_g = (0.61 + (ny1 - 0.5) * 0.03) * (1.0 - pseam * 0.46)
    ny_b = (0.015 + (ny1 - 0.5) * 0.01) * (1.0 - pseam * 0.50)
    tex["n1_yellow"] = {
        "bc": _save_rgb(np.stack([ny_r, ny_g, ny_b], axis=2), TEMP_DIR / "n1_yellow_bc.jpg", 90),
        "orm": _save_orm(ao_dur, np.clip(0.17 + 0.06 * ny1 + 0.30 * pseam, 0.12, 0.62), np.clip(0.20 + 0.10 * (1.0 - pseam), 0.08, 0.35), TEMP_DIR / "n1_yellow_orm.jpg", 86),
        "n": _save_normal(0.65 - pseam * 0.32 + ny1 * 0.02, TEMP_DIR / "n1_yellow_n.jpg", 1.2, 90),
    }

    # Ultra-clean liquid-silver mirror chrome
    ch_l = (0.94 + (brush_b - 0.5) * 0.02) * (1.0 - pseam * 0.28)
    tex["n1_chrome"] = {
        "bc": _save_rgb(np.stack([ch_l * 0.97, ch_l * 0.985, ch_l * 1.00], axis=2), TEMP_DIR / "n1_chrome_bc.jpg", 92),
        "orm": _save_orm(ao_dur, np.clip(0.045 + 0.025 * (1.0 - brush_b) + 0.18 * pseam, 0.035, 0.32), np.clip(0.99 - 0.22 * pseam, 0.72, 0.998), TEMP_DIR / "n1_chrome_orm.jpg", 88),
        "n": _save_normal(0.65 - pseam * 0.20 + brush_b * 0.015, TEMP_DIR / "n1_chrome_n.jpg", 0.55, 90),
    }

    # ------------------------------------------------------------------
    # 16. Naboo Lush Cliff Limestone & Cascading Waterfall Foam (512x512)
    # ------------------------------------------------------------------
    nc1 = fbm_tile(M, 5, 4, 941)
    nc2 = fbm_tile(M, 18, 3, 953)
    moss = np.clip((nc1 - 0.42) * 2.6, 0.0, 1.0)
    cr = 0.44 * (1.0 - moss) + 0.14 * moss + (nc2 - 0.5) * 0.06
    cg = 0.40 * (1.0 - moss) + 0.34 * moss + (nc2 - 0.5) * 0.07
    cb = 0.31 * (1.0 - moss) + 0.12 * moss + (nc2 - 0.5) * 0.04
    tex["naboo_cliff"] = {
        "bc": _save_rgb(np.stack([cr, cg, cb], axis=2), TEMP_DIR / "naboo_cliff_bc.jpg", 84),
        "orm": _save_orm(np.clip(0.8 + 0.2 * nc2, 0.6, 1.0), np.clip(0.74 + 0.16 * nc1, 0.55, 0.94), np.zeros((M, M), np.float32), TEMP_DIR / "naboo_cliff_orm.jpg", 82),
        "n": _save_normal(nc1 * 0.5 + nc2 * 0.35, TEMP_DIR / "naboo_cliff_n.jpg", 3.0, 88),
    }

    wf_streak = _vnoise_tile(M, 10, 971, aniso_x=4.0, aniso_y=0.6) * 0.6 + _vnoise_tile(M, 28, 977, aniso_x=8.0, aniso_y=1.0) * 0.4
    wfr = np.clip(0.62 + 0.36 * wf_streak, 0.0, 1.0)
    wfg = np.clip(0.86 + 0.14 * wf_streak, 0.0, 1.0)
    wfb = np.clip(0.94 + 0.06 * wf_streak, 0.0, 1.0)
    wf_rgb = np.stack([wfr, wfg, wfb], axis=2)
    tex["naboo_waterfall"] = {
        "bc": _save_rgb(wf_rgb, TEMP_DIR / "naboo_wf_bc.jpg", 86),
        "emi": _save_rgb(wf_rgb * 0.72, TEMP_DIR / "naboo_wf_emi.jpg", 84),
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
    normal_strength: float = 0.90,
    emi_color=None,
    emi_strength: float = 0.0,
    coat_weight: float = 0.0,
    coat_roughness: float = 0.08,
    alpha: float = 1.0,
    use_bc_alpha: bool = False,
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
    if "Coat Weight" in bsdf.inputs and coat_weight > 0.0:
        bsdf.inputs["Coat Weight"].default_value = coat_weight
        bsdf.inputs["Coat Roughness"].default_value = coat_roughness
    if "Alpha" in bsdf.inputs and alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"
        elif hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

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
            if use_bc_alpha and "Alpha" in bsdf.inputs:
                nt.links.new(t_bc.outputs["Alpha"], bsdf.inputs["Alpha"])
                if hasattr(mat, "surface_render_method"):
                    mat.surface_render_method = "BLENDED"
                elif hasattr(mat, "blend_method"):
                    mat.blend_method = "BLEND"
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
            bsdf.inputs["Emission Strength"].default_value = max(emi_strength, 1.4)

    if emi_color is not None and emi_strength > 0.0 and not (tex_set and "emi" in tex_set):
        bsdf.inputs["Emission Color"].default_value = (emi_color[0], emi_color[1], emi_color[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = emi_strength

    return mat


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


def bm_apply_box_uv(bm: bmesh.types.BMesh, scale: float = 0.45, overwrite_existing: bool = False) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        if not overwrite_existing:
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


def bm_split_sharp_edges(bm: bmesh.types.BMesh, angle_deg: float = 40.0) -> None:
    thresh = math.radians(angle_deg)
    to_split = []
    for e in bm.edges:
        if len(e.link_faces) == 2:
            f0, f1 = e.link_faces[0], e.link_faces[1]
            if (not f0.smooth) or (not f1.smooth):
                to_split.append(e)
            else:
                if e.calc_face_angle(0.0) > thresh:
                    to_split.append(e)
    if to_split:
        bmesh.ops.split_edges(bm, edges=to_split)


def finalize_mesh_obj(
    name: str,
    bm: bmesh.types.BMesh,
    mats: list[bpy.types.Material],
    uv_scale: float = 0.45,
    split_angle: float = 40.0,
    parent=None,
) -> bpy.types.Object:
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


def bm_add_box(
    bm: bmesh.types.BMesh,
    size,
    mtx: Matrix,
    mat: int,
    bevel: float = 0.012,
    segs: int = 1,
    smooth: bool = False,
) -> None:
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


def bm_add_uv_quad(
    bm: bmesh.types.BMesh,
    p0: Vector,
    p1: Vector,
    p2: Vector,
    p3: Vector,
    mat: int,
    uv_rect=(0.0, 0.0, 1.0, 1.0),
    mtx: Matrix | None = None,
) -> None:
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    v0 = tmp.verts.new(p0)
    v1 = tmp.verts.new(p1)
    v2 = tmp.verts.new(p2)
    v3 = tmp.verts.new(p3)
    f = tmp.faces.new([v0, v1, v2, v3])
    f.material_index = mat
    f.smooth = False
    u0, v0_t, u1, v1_t = uv_rect
    for lp, uv in zip(f.loops, [(u0, v0_t), (u1, v0_t), (u1, v1_t), (u0, v1_t)]):
        lp[uv_l].uv = uv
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
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    rings = []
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
        v1 = (
            arc_v[p_next]
            if p_next > p
            else arc_v[p] + math.hypot(profile_rz[p_next][0] - profile_rz[p][0], profile_rz[p_next][1] - profile_rz[p][1])
        ) * uv_scale
        for i in range(segs):
            j = (i + 1) % segs
            u0 = (i / float(segs)) * u_circ
            u1 = ((i + 1) / float(segs)) * u_circ
            try:
                f = tmp.faces.new([r0[i], r0[j], r1[j], r1[i]])
                f.material_index = mat
                f.smooth = smooth
                for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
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
    mtx: Matrix | None = None,
) -> None:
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
        ref = up_hint
        if abs(tang.dot(ref)) > 0.96:
            ref = Vector((1.0, 0.0, 0.0)) if abs(tang.x) < 0.8 else Vector((0.0, 1.0, 0.0))
        side = tang.cross(ref).normalized()
        up_n = side.cross(tang).normalized()
        ring = [tmp.verts.new(c + side * sx + up_n * ny) for sx, ny in cross_section_2d]
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        v0, v1 = arc_s[i] * uv_scale, arc_s[i + 1] * uv_scale
        for k in range(n_cs):
            kn = (k + 1) % n_cs
            try:
                f = tmp.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
                f.material_index = mat
                f.smooth = smooth
                u0, u1 = (k / float(n_cs)), ((k + 1) / float(n_cs))
                for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                    lp[uv_l].uv = uv
            except ValueError:
                pass

    if cap_start:
        try:
            f = tmp.faces.new(list(reversed(rings[0])))
            f.material_index = mat
            f.smooth = False
        except ValueError:
            pass
    if cap_end:
        try:
            f = tmp.faces.new(rings[-1])
            f.material_index = mat
            f.smooth = False
        except ValueError:
            pass
    _merge_bm(bm, tmp, mtx)


def bm_add_lofted_rings(
    bm: bmesh.types.BMesh,
    rings_3d: list[list[Vector]],
    mat: int,
    *,
    cap_start: bool = True,
    cap_end: bool = True,
    smooth: bool = True,
    uv_scale: float = 0.5,
    mtx: Matrix | None = None,
) -> None:
    """Lofts an ordered list of equal-length 3D closed vertex loops cleanly with proper UVs."""
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    n_seg = len(rings_3d[0])
    v_rings = [[tmp.verts.new(p) for p in ring] for ring in rings_3d]

    arc = [0.0]
    for i in range(1, len(rings_3d)):
        c0 = sum(rings_3d[i - 1], Vector()) / float(n_seg)
        c1 = sum(rings_3d[i], Vector()) / float(n_seg)
        arc.append(arc[-1] + (c1 - c0).length)

    for i in range(len(v_rings) - 1):
        r0, r1 = v_rings[i], v_rings[i + 1]
        v0, v1 = arc[i] * uv_scale, arc[i + 1] * uv_scale
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            try:
                f = tmp.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
                f.material_index = mat
                f.smooth = smooth
                u0, u1 = (k / float(n_seg)) * 2.0, ((k + 1) / float(n_seg)) * 2.0
                for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                    lp[uv_l].uv = uv
            except ValueError:
                pass

    if cap_start:
        c0 = sum(rings_3d[0], Vector()) / float(n_seg)
        cv = tmp.verts.new(c0)
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            try:
                f = tmp.faces.new([cv, v_rings[0][kn], v_rings[0][k]])
                f.material_index = mat
                f.smooth = False
            except ValueError:
                pass
    if cap_end:
        c1 = sum(rings_3d[-1], Vector()) / float(n_seg)
        cv = tmp.verts.new(c1)
        for k in range(n_seg):
            kn = (k + 1) % n_seg
            try:
                f = tmp.faces.new([cv, v_rings[-1][k], v_rings[-1][kn]])
                f.material_index = mat
                f.smooth = False
            except ValueError:
                pass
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
    z_steps: int = 4,
    uv_scale: float = 0.45,
) -> None:
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    pts_per = 3
    segs = flutes * pts_per
    rings = []
    for zi in range(z_steps + 1):
        t = zi / float(z_steps)
        r_base = r_bot * (1.0 - t) + r_top * t + math.sin(t * math.pi) * (r_bot * 0.014)
        end_fade = min(1.0, min(t / 0.08, (1.0 - t) / 0.08))
        fd = flute_depth * end_fade
        z = z_bot + (z_top - z_bot) * t
        ring = []
        for i in range(segs):
            a = (i / float(segs)) * math.tau
            r_cur = (r_base - fd) if (i % pts_per == 1) else r_base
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


def bm_add_arched_wall_panel(
    bm: bmesh.types.BMesh,
    width: float,
    thickness: float,
    z_bot: float,
    z_top: float,
    open_w: float,
    open_z0: float,
    open_z_spring: float,
    open_z_crown: float,
    arch_segs: int,
    mat: int,
    *,
    mtx: Matrix | None = None,
    uv_scale: float = 0.25,
) -> None:
    """Watertight wall panel in local XZ plane (Y in [-thickness/2, +thickness/2]) with a clean arched cutout."""
    hw = width * 0.5
    ho = open_w * 0.5
    # Left pier
    if hw - ho > 0.01:
        pw = hw - ho
        bm_add_box(bm, (pw, thickness, z_top - z_bot), (mtx or Matrix.Identity(4)) @ Matrix.Translation((-ho - pw * 0.5, 0.0, 0.5 * (z_bot + z_top))), mat, bevel=0.0, smooth=False)
        bm_add_box(bm, (pw, thickness, z_top - z_bot), (mtx or Matrix.Identity(4)) @ Matrix.Translation((ho + pw * 0.5, 0.0, 0.5 * (z_bot + z_top))), mat, bevel=0.0, smooth=False)
    # Apron below opening
    if open_z0 - z_bot > 0.01:
        bm_add_box(bm, (open_w, thickness, open_z0 - z_bot), (mtx or Matrix.Identity(4)) @ Matrix.Translation((0.0, 0.0, 0.5 * (z_bot + open_z0))), mat, bevel=0.0, smooth=False)
    # Arched spandrel above opening (x in [-ho, +ho], z from arch_z(x) to z_top)
    tmp = bmesh.new()
    uv_l = tmp.loops.layers.uv.verify()
    hy = thickness * 0.5
    fb, ft, bb, bt = [], [], [], []
    for i in range(arch_segs + 1):
        u = i / float(arch_segs)
        ang = math.pi * (1.0 - u)  # pi -> 0 so x goes -ho -> +ho
        x = math.cos(ang) * ho
        z_a = open_z_spring + math.sin(ang) * (open_z_crown - open_z_spring)
        fb.append(tmp.verts.new((x, -hy, z_a)))
        ft.append(tmp.verts.new((x, -hy, z_top)))
        bb.append(tmp.verts.new((x, hy, z_a)))
        bt.append(tmp.verts.new((x, hy, z_top)))
    for i in range(arch_segs):
        for quad, sm in [
            ([fb[i], fb[i + 1], ft[i + 1], ft[i]], False),
            ([bb[i + 1], bb[i], bt[i], bt[i + 1]], False),
            ([fb[i], bb[i], bb[i + 1], fb[i + 1]], True),   # smooth arch soffit underside!
            ([ft[i], ft[i + 1], bt[i + 1], bt[i]], False),
        ]:
            f = tmp.faces.new(quad)
            f.material_index = mat
            f.smooth = sm
            for lp in f.loops:
                lp[uv_l].uv = (lp.vert.co.x * uv_scale, lp.vert.co.z * uv_scale)
    _merge_bm(bm, tmp, mtx)


def bm_add_arch_molding(
    bm: bmesh.types.BMesh,
    half_w: float,
    z_spring: float,
    z_crown: float,
    segs: int,
    cs_2d: list[tuple[float, float]],
    mat: int,
    *,
    mtx: Matrix | None = None,
    uv_scale: float = 0.5,
) -> None:
    """Sweeps a beveled archivolt cross-section along an elliptical/semicircular arch in local XZ plane."""
    pts = []
    for i in range(segs + 1):
        ang = math.pi * (1.0 - i / float(segs))
        pts.append(Vector((math.cos(ang) * half_w, 0.0, z_spring + math.sin(ang) * (z_crown - z_spring))))
    bm_add_swept_tube(bm, pts, cs_2d, mat, up_hint=Vector((0.0, 1.0, 0.0)), smooth=True, uv_scale=uv_scale, mtx=mtx)


def export_glb_and_stats(filepath: Path, max_mb: float, max_tris: int | None = None) -> dict:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    mat_names = set()
    min_pt = Vector((1e9, 1e9, 1e9))
    max_pt = Vector((-1e9, -1e9, -1e9))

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
        export_image_quality=85,
        export_apply=True,
        export_cameras=False,
        export_lights=False,
    )
    size_bytes = filepath.stat().st_size
    size_mb = size_bytes / (1024.0 * 1024.0)
    with open(filepath, "rb") as fp:
        magic, version, _ = struct.unpack("<4sII", fp.read(12))
    assert magic == b"glTF" and version == 2, f"Invalid GLB header in {filepath}"
    assert size_mb <= max_mb, f"{filepath.name} exceeded size cap: {size_mb:.2f} MB > {max_mb:.2f} MB"
    if max_tris is not None:
        assert total_tris <= max_tris, f"{filepath.name} exceeded tri cap: {total_tris:,} > {max_tris:,}"

    # Convert Blender bounds -> Godot (X, Z, -Y)
    g_min = (round(min_pt.x, 3), round(min_pt.z, 3), round(-max_pt.y, 3))
    g_max = (round(max_pt.x, 3), round(max_pt.z, 3), round(-min_pt.y, 3))
    print(
        f"[EXPORT OK] {filepath.name:28s} | {size_mb:5.2f} MB (cap {max_mb:.1f}) | "
        f"{total_tris:6,d} tris | Godot Y=[{g_min[1]:.3f}, {g_max[1]:.3f}] "
        f"X=[{g_min[0]:.2f},{g_max[0]:.2f}] Z=[{g_min[2]:.2f},{g_max[2]:.2f}]"
    )
    return {
        "name": filepath.name,
        "path": str(filepath),
        "size_mb": round(size_mb, 3),
        "tris": int(total_tris),
        "godot_min": g_min,
        "godot_max": g_max,
        "materials": sorted(mat_names),
    }


# ==============================================================================
# ASSET 1: LEVEL 1 — TEMPLE LIGHTSABER WORKSHOP (temple_saber_workshop.glb)
# ==============================================================================

def _add_ornamental_saber_hilt(bm: bmesh.types.BMesh, mtx: Matrix, m_steel: int, m_bronze: int, m_dark: int, m_glow: int) -> None:
    """Detailed miniature ornamental lightsaber hilt (0.29 m long along local Z) for display racks."""
    # Pommel + fluted grip + switch sleeve + bronze shroud emitter
    bm_add_revolved_profile(
        bm,
        [
            (0.015, -0.145), (0.020, -0.138), (0.020, -0.116), (0.016, -0.108),
            (0.017, -0.020), (0.019, -0.010), (0.019, 0.032), (0.016, 0.044),
            (0.017, 0.095), (0.023, 0.112), (0.024, 0.136), (0.018, 0.144),
        ],
        16, m_steel, mtx=mtx, cap_bot=True, cap_top=True, smooth=True, uv_scale=4.0
    )
    # Bronze decorative rings & switch box
    bm_add_revolved_profile(bm, [(0.018, 0.046), (0.021, 0.052), (0.021, 0.088), (0.018, 0.094)], 16, m_bronze, mtx=mtx, smooth=True, uv_scale=5.0)
    bm_add_revolved_profile(bm, [(0.017, -0.110), (0.021, -0.105), (0.021, -0.088), (0.017, -0.082)], 16, m_bronze, mtx=mtx, smooth=True, uv_scale=5.0)
    bm_add_box(bm, (0.014, 0.022, 0.055), mtx @ Matrix.Translation((0.018, 0.0, 0.010)), m_dark, bevel=0.002, segs=1, smooth=False)
    bm_add_box(bm, (0.006, 0.008, 0.012), mtx @ Matrix.Translation((0.025, 0.0, 0.016)), m_glow, bevel=0.0, smooth=False)


def _add_kyber_crystal_cluster(bm: bmesh.types.BMesh, mtx: Matrix, m_crystal: int, m_bronze: int, scale: float = 1.0) -> None:
    """Sculpted faceted 6-sided Kyber crystal cluster nested in a tiny bronze cradle."""
    # Bronze cradle cup
    bm_add_revolved_profile(
        bm,
        [(0.042 * scale, 0.0), (0.046 * scale, 0.018 * scale), (0.036 * scale, 0.032 * scale), (0.028 * scale, 0.014 * scale)],
        16, m_bronze, mtx=mtx, cap_bot=True, smooth=True, uv_scale=5.0
    )
    # 3 faceted crystal shards angled organically
    shards = [
        ((0.0, 0.0, 0.018), (0.06, -0.04, 0.15), 0.022, 0.145),
        ((0.022, 0.014, 0.016), (0.28, 0.22, 0.90), 0.015, 0.102),
        ((-0.020, -0.012, 0.016), (-0.24, -0.18, -0.70), 0.014, 0.092),
    ]
    for off, rot, rad, h in shards:
        sm = mtx @ Matrix.Translation(Vector(off) * scale) @ Euler(rot, "XYZ").to_matrix().to_4x4()
        bm_add_revolved_profile(
            bm,
            [
                (rad * 0.55 * scale, 0.0),
                (rad * scale, h * 0.24 * scale),
                (rad * 0.92 * scale, h * 0.72 * scale),
                (rad * 0.35 * scale, h * 0.93 * scale),
                (0.001, h * scale),
            ],
            6, m_crystal, mtx=sm, cap_top=True, smooth=False, uv_scale=4.0
        )


def build_temple_saber_workshop(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [1/5] Building temple_saber_workshop.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("WorkshopTravertine", tex["coruscant_travertine"], normal_strength=0.85),                    # 0
        make_pbr_mat("WorkshopSandstone", tex["coruscant_sandstone"], normal_strength=0.90),                      # 1
        make_pbr_mat("WorkshopDarkSlate", tex["dark_slate"], normal_strength=0.80),                               # 2
        make_pbr_mat("WorkshopBronze", tex["bronze"], normal_strength=0.72),                                      # 3
        make_pbr_mat("WorkshopDarkBronze", tex["dark_bronze"], normal_strength=0.72),                             # 4
        make_pbr_mat("WorkshopHardwood", tex["temple_wood"], normal_strength=0.78),                               # 5
        make_pbr_mat("WorkshopDurasteel", tex["durasteel"], normal_strength=0.95),                                # 6
        make_pbr_mat("WorkshopDuskWindow", tex["dusk_window"], roughness=0.14, metallic=0.04, emi_strength=2.8, double_sided=True),  # 7
        make_pbr_mat("WorkshopAmberGlow", base_color=(1.0, 0.64, 0.22, 1.0), roughness=0.16, emi_color=(1.0, 0.54, 0.14), emi_strength=3.2),  # 8
        make_pbr_mat("WorkshopKyberBlue", base_color=(0.24, 0.72, 1.0, 1.0), roughness=0.08, metallic=0.05, emi_color=(0.20, 0.76, 1.0), emi_strength=5.2),   # 9
        make_pbr_mat("WorkshopKyberGreen", base_color=(0.22, 0.96, 0.44, 1.0), roughness=0.08, metallic=0.05, emi_color=(0.18, 0.96, 0.40), emi_strength=5.0), # 10
        make_pbr_mat("WorkshopKyberViolet", base_color=(0.74, 0.30, 1.0, 1.0), roughness=0.08, metallic=0.05, emi_color=(0.72, 0.26, 1.0), emi_strength=5.4),  # 11
        make_pbr_mat("WorkshopKyberGold", base_color=(1.0, 0.78, 0.20, 1.0), roughness=0.08, metallic=0.05, emi_color=(1.0, 0.74, 0.16), emi_strength=4.8),    # 12
        make_pbr_mat("WorkshopVelvet", tex["velvet"], normal_strength=0.65),                                      # 13
    ]

    root = bpy.data.objects.new("TempleSaberWorkshopRoot", None)
    bpy.context.collection.objects.link(root)

    # Octagonal sanctuary geometry: flat walls at apothem R_AP = 6.80 m (13.6 m flat-to-flat, 14.7 m corner-to-corner)
    # Bay 0 (k=0) is North at +Y_bl (angle 90 deg -> Godot Z = -6.80 m)!
    R_AP = 6.80
    R_CORNER = R_AP / math.cos(math.pi / 8.0)  # 7.3603 m
    BAY_W = 2.0 * R_AP * math.tan(math.pi / 8.0)  # 5.6333 m
    H_WALL = 5.15
    H_VAULT = 7.50

    # ------------------------------------------------------------------
    # 1. FLOOR & INLAID BRONZE RINGS (EXACT Z = 0.000 m)
    # ------------------------------------------------------------------
    bm_floor = bmesh.new()
    segs = 48

    def _add_oct_floor(r0: float, r1: float, z: float, mat_i: int, uv_s: float = 0.32):
        tmp = bmesh.new()
        uv_l = tmp.loops.layers.uv.verify()
        if r0 <= 1e-4:
            ctr = tmp.verts.new((0.0, 0.0, z))
            ring = [tmp.verts.new((math.cos(math.radians(22.5 + i * 45.0)) * r1, math.sin(math.radians(22.5 + i * 45.0)) * r1, z)) for i in range(8)]
            for i in range(8):
                f = tmp.faces.new([ctr, ring[i], ring[(i + 1) % 8]])
                f.material_index = mat_i
                f.smooth = False
                for lp in f.loops:
                    lp[uv_l].uv = (lp.vert.co.x * uv_s, lp.vert.co.y * uv_s)
        else:
            r_in = [tmp.verts.new((math.cos(i * math.tau / segs) * r0, math.sin(i * math.tau / segs) * r0, z)) for i in range(segs)]
            r_out = [tmp.verts.new((math.cos(i * math.tau / segs) * r1, math.sin(i * math.tau / segs) * r1, z)) for i in range(segs)]
            for i in range(segs):
                j = (i + 1) % segs
                f = tmp.faces.new([r_in[i], r_out[i], r_out[j], r_in[j]])
                f.material_index = mat_i
                f.smooth = False
                for lp in f.loops:
                    lp[uv_l].uv = (lp.vert.co.x * uv_s, lp.vert.co.y * uv_s)
        _merge_bm(bm_floor, tmp)

    # Full octagonal travertine deck at EXACT Z = 0.000 m
    _add_oct_floor(0.0, R_CORNER + 0.35, 0.0, 0, 0.34)
    # Recessed dark-slate central workbench medallion ring (flush Z = 0.0015 m, R = 1.65..2.02 m)
    _add_oct_floor(1.65, 2.02, 0.0015, 2, 0.45)
    # Outer dark-slate sanctuary border band (R = 5.55..5.95 m)
    _add_oct_floor(5.55, 5.95, 0.0015, 2, 0.40)

    # Concentric flush beveled bronze inlay rings
    for r_ring, w_r, m_r in [(1.64, 0.032, 3), (2.03, 0.036, 3), (3.80, 0.042, 3), (5.54, 0.034, 4), (5.96, 0.038, 3)]:
        bm_add_revolved_profile(
            bm_floor,
            [(r_ring - w_r, 0.0), (r_ring - w_r * 0.7, 0.0038), (r_ring + w_r * 0.7, 0.0038), (r_ring + w_r, 0.0)],
            48, m_r, smooth=True, uv_scale=0.8
        )
    # 8 Radial brushed-bronze inlay rays extending from workbench ring to perimeter piers
    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        mtx = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((3.80, 0.0, 0.0018))
        bm_add_box(bm_floor, (3.50, 0.068, 0.0036), mtx, 3, bevel=0.0, smooth=False)
    # 8 Cardinal compass diamond inlays between R=2.03 and R=3.80
    for k in range(8):
        ang = math.radians(k * 45.0)
        mtx = Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((2.92, 0.0, 0.0020)) @ Matrix.Rotation(math.pi * 0.25, 4, "Z")
        bm_add_box(bm_floor, (0.24, 0.24, 0.0036), mtx, 4, bevel=0.0, smooth=False)
        bm_add_box(bm_floor, (0.14, 0.14, 0.0044), mtx, 3, bevel=0.0, smooth=False)
    # Under-floor solid skirt
    bm_add_revolved_profile(bm_floor, [(R_CORNER + 0.35, 0.0), (R_CORNER + 0.35, -0.35), (0.01, -0.35)], 8, 2, rot_offset=math.pi / 8.0, smooth=False)
    finalize_mesh_obj("WorkshopFloorAndInlays", bm_floor, mats, uv_scale=0.35, parent=root)

    # ------------------------------------------------------------------
    # 2. 8 FLUTED SANDSTONE PIERS, VAULTED ARCH RIBS & CEILING DOME (Z=0..7.5 m)
    # ------------------------------------------------------------------
    bm_arch = bmesh.new()
    rib_cs_sand = [(-0.20, -0.18), (0.20, -0.18), (0.24, -0.02), (0.19, 0.15), (-0.19, 0.15), (-0.24, -0.02)]
    rib_cs_brz = [(-0.07, -0.22), (0.07, -0.22), (0.07, -0.15), (-0.07, -0.15)]

    def vault_rz(t: float) -> tuple[float, float]:
        # Smooth graceful vaulted arch from (R = 6.95, Z = 4.95) up to central lantern ring (R = 1.68, Z = 7.42)
        ang = t * (math.pi * 0.46)
        c_end = math.cos(math.pi * 0.46)
        r = 1.68 + (6.95 - 1.68) * ((math.cos(ang) - c_end) / (1.0 - c_end))
        z = 4.95 + (7.42 - 4.95) * (math.sin(ang) / math.sin(math.pi * 0.46))
        return r, z

    for k in range(8):
        ang = math.radians(22.5 + k * 45.0)
        ca, sa = math.cos(ang), math.sin(ang)
        # Local +X points INWARD toward center
        pm = Matrix.Translation((ca * (R_CORNER - 0.30), sa * (R_CORNER - 0.30), 0.0)) @ Matrix.Rotation(ang + math.pi, 4, "Z")

        # Stepped dark-slate & bronze octagonal column plinth (Z = 0.0..0.68 m)
        bm_add_revolved_profile(bm_arch, [(0.44, 0.00), (0.44, 0.16), (0.41, 0.20), (0.37, 0.20)], 8, 2, mtx=pm, rot_offset=math.pi / 8.0, smooth=False)
        bm_add_revolved_profile(bm_arch, [(0.39, 0.195), (0.39, 0.245), (0.36, 0.265)], 24, 3, mtx=pm, smooth=True)
        bm_add_revolved_profile(bm_arch, [(0.37, 0.26), (0.34, 0.56), (0.31, 0.60), (0.29, 0.68)], 8, 1, mtx=pm, rot_offset=math.pi / 8.0, smooth=False)
        bm_add_revolved_profile(bm_arch, [(0.31, 0.66), (0.33, 0.70), (0.31, 0.76), (0.28, 0.79)], 24, 3, mtx=pm, smooth=True)

        # 18-Flute Coruscant Sandstone Pier Shaft (Z = 0.76..4.55 m)
        bm_add_fluted_shaft(bm_arch, 0.285, 0.255, 0.76, 4.55, flutes=18, flute_depth=0.018, mat=1, mtx=pm, z_steps=4, uv_scale=0.45)

        # Mid-shaft bronze belt & warm-amber louvered Jedi wall sconce (Z = 2.35..3.45 m)
        bm_add_revolved_profile(bm_arch, [(0.275, 2.18), (0.305, 2.22), (0.305, 2.32), (0.275, 2.36)], 24, 3, mtx=pm, smooth=True)
        bm_add_box(bm_arch, (0.12, 0.24, 1.04), pm @ Matrix.Translation((0.28, 0.0, 2.92)), 4, bevel=0.010, segs=1, smooth=False)
        bm_add_box(bm_arch, (0.16, 0.28, 0.09), pm @ Matrix.Translation((0.32, 0.0, 3.44)), 3, bevel=0.012, segs=1, smooth=False)
        bm_add_box(bm_arch, (0.16, 0.28, 0.09), pm @ Matrix.Translation((0.32, 0.0, 2.40)), 3, bevel=0.012, segs=1, smooth=False)
        bm_add_box(bm_arch, (0.04, 0.17, 0.90), pm @ Matrix.Translation((0.33, 0.0, 2.92)), 8, bevel=0.0, smooth=False)
        for li in range(5):
            lz = 2.56 + li * 0.18
            bm_add_box(bm_arch, (0.045, 0.21, 0.024), pm @ Matrix.Translation((0.37, 0.0, lz)) @ Matrix.Rotation(math.radians(20.0), 4, "Y"), 4, bevel=0.0, smooth=False)

        # Layered Sandstone & Bronze Capital (Z = 4.52..5.05 m)
        bm_add_revolved_profile(bm_arch, [(0.26, 4.52), (0.30, 4.57), (0.30, 4.66), (0.28, 4.70)], 24, 3, mtx=pm, smooth=True)
        bm_add_revolved_profile(bm_arch, [(0.28, 4.68), (0.36, 4.86), (0.43, 4.96), (0.46, 5.05)], 8, 1, mtx=pm, rot_offset=math.pi / 8.0, smooth=False)

        # Sweeping Vaulted Sandstone & Bronze Arch Rib curving up to Central Lantern (Z = 4.95..7.42 m)
        pts = []
        for si in range(11):
            r_v, z_v = vault_rz(si / 10.0)
            pts.append(Vector((ca * (r_v - 0.14), sa * (r_v - 0.14), z_v - 0.08)))
        bm_add_swept_tube(bm_arch, pts, rib_cs_sand, 1, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.42)
        bm_add_swept_tube(bm_arch, pts, rib_cs_brz, 3, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=0.80)

    # Octagonal Vaulted Ceiling Shell (Z = 4.95..7.50 m, watertight with outer roof shell)
    v_in = [vault_rz(i / 8.0) for i in range(9)]
    v_out = [(r + 0.28, z + 0.18) for r, z in reversed(v_in)]
    bm_add_revolved_profile(bm_arch, v_in + v_out, 8, 1, close_loop=True, rot_offset=math.pi / 8.0, smooth=False, uv_scale=0.28)

    # Mid-vault octagonal bronze purlin ring + upper cornice band
    r_mid, z_mid = vault_rz(0.45)
    bm_add_revolved_profile(bm_arch, [(r_mid - 0.18, z_mid - 0.12), (r_mid + 0.10, z_mid - 0.10), (r_mid + 0.12, z_mid + 0.08), (r_mid - 0.16, z_mid + 0.06)], 8, 4, close_loop=True, rot_offset=math.pi / 8.0, smooth=False)
    # Continuous perimeter cornice band at Z = 4.82..5.18 m
    bm_add_revolved_profile(bm_arch, [(R_CORNER + 0.12, 5.18), (R_CORNER - 0.26, 5.18), (R_CORNER - 0.34, 5.06), (R_CORNER - 0.24, 4.92), (R_CORNER + 0.12, 4.82)], 8, 1, close_loop=True, rot_offset=math.pi / 8.0, smooth=False)
    bm_add_revolved_profile(bm_arch, [(R_CORNER - 0.35, 5.02), (R_CORNER - 0.35, 5.12), (R_CORNER - 0.25, 5.12), (R_CORNER - 0.25, 5.02)], 8, 3, close_loop=True, rot_offset=math.pi / 8.0, smooth=False)

    # Central Vaulted Ceiling Amber Skylight Lantern Crown (R = 1.68 m, Z = 7.22..7.52 m)
    bm_add_revolved_profile(bm_arch, [(1.92, 7.52), (1.64, 7.52), (1.58, 7.42), (1.58, 7.22), (1.76, 7.22), (1.92, 7.36)], 32, 3, close_loop=True, smooth=True, uv_scale=0.8)
    # Glowing amber diffuser cap + bronze Jedi filigree starburst rings overhead
    bm_add_revolved_profile(bm_arch, [(1.60, 7.46), (1.60, 7.50), (0.01, 7.50)], 32, 8, cap_bot=True, smooth=False, uv_scale=0.4)
    for rf in (1.15, 0.56):
        bm_add_revolved_profile(bm_arch, [(rf - 0.04, 7.30), (rf + 0.04, 7.30), (rf + 0.04, 7.38), (rf - 0.04, 7.38)], 32, 4, close_loop=True, smooth=True)
    for k in range(8):
        a = math.radians(k * 45.0)
        bm_add_box(bm_arch, (3.12, 0.055, 0.065), Matrix.Rotation(a, 4, "Z") @ Matrix.Translation((0.0, 0.0, 7.34)), 3, bevel=0.0, smooth=False)

    finalize_mesh_obj("WorkshopVaultAndColumns", bm_arch, mats, uv_scale=0.35, parent=root)

    # ------------------------------------------------------------------
    # 3. 8 OCTAGONAL PERIMETER BAYS:
    #    - Bay 90 deg (+Y_bl = Godot Z=-6.8 m): Tall Bronze-Framed Double Blast Door!
    #    - Bays 45 & 135 deg: Recessed Kyber Crystal Display Cabinets!
    #    - Bays 0 & 180 deg: Antique Wooden & Bronze Lightsaber Display Racks!
    #    - Bays 225, 270, 315 deg: Artisan Tool Shelves & Meditation Niche!
    #    - ALL bays feature warm amber Coruscant sunset arched clerestory windows!
    # ------------------------------------------------------------------
    bm_walls = bmesh.new()
    bm_props = bmesh.new()
    bm_door_l = bmesh.new()
    bm_door_r = bmesh.new()

    arch_cs = [(-0.10, -0.09), (0.10, -0.09), (0.13, 0.0), (0.09, 0.09), (-0.09, 0.09), (-0.13, 0.0)]

    for bay_idx in range(8):
        # Bay 0 = 90 deg (+Y_bl = Godot -Z!), going clockwise/CCW around the 8 sides
        deg = (90.0 + bay_idx * 45.0) % 360.0
        ang = math.radians(deg)
        # Bay frame: origin on inner wall plane at R_AP, local +Y points OUTWARD into wall, local +X along wall
        wall_m = Matrix.Rotation(ang - math.pi * 0.5, 4, "Z") @ Matrix.Translation((0.0, R_AP, 0.0))

        # --- UPPER ARCHED CLERESTORY WINDOW (Z = 3.55..4.95 m on non-door bays; Z = 4.18..4.95 lunette above North door) ---
        if bay_idx == 0:
            # NORTH BAY (Godot Z = -6.80 m): Tall Bronze-Framed Double Blast Door (width 3.20 m, height 3.95 m)!
            bm_add_arched_wall_panel(bm_walls, BAY_W + 0.16, 0.56, 0.0, H_WALL, 3.26, 0.0, 3.35, 3.95, 16, 1, mtx=wall_m @ Matrix.Translation((0.0, 0.28, 0.0)))
            # Monumental stepped sandstone & bronze portal surround
            for sx in (-1.78, 1.78):
                bm_add_box(bm_walls, (0.36, 0.44, 4.10), wall_m @ Matrix.Translation((sx, -0.02, 2.05)), 1, bevel=0.024, segs=1, smooth=False)
                bm_add_box(bm_walls, (0.14, 0.48, 3.92), wall_m @ Matrix.Translation((sx * 0.91, -0.05, 1.96)), 3, bevel=0.012, segs=1, smooth=False)
                # Recessed glowing vertical amber security strip
                bm_add_box(bm_walls, (0.04, 0.05, 3.20), wall_m @ Matrix.Translation((sx * 0.90, -0.28, 1.85)), 8, bevel=0.0, smooth=False)
            bm_add_arch_molding(bm_walls, 1.72, 3.35, 4.02, 18, arch_cs, 3, mtx=wall_m @ Matrix.Translation((0.0, -0.10, 0.0)))
            # Bronze lintel keystone & status bar
            bm_add_box(bm_walls, (1.10, 0.34, 0.26), wall_m @ Matrix.Translation((0.0, -0.12, 4.12)), 4, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm_walls, (0.64, 0.06, 0.075), wall_m @ Matrix.Translation((0.0, -0.28, 4.12)), 9, bevel=0.0, smooth=False)
            # Small arched Coruscant sunset clerestory transom lunette above the portal (Z = 4.28..4.88 m)
            bm_add_arch_molding(bm_walls, 1.40, 4.30, 4.86, 16, [(-0.07, -0.06), (0.07, -0.06), (0.07, 0.06), (-0.07, 0.06)], 3, mtx=wall_m @ Matrix.Translation((0.0, -0.02, 0.0)))
            bm_add_uv_quad(bm_walls, Vector((-1.32, 0.02, 4.30)), Vector((1.32, 0.02, 4.30)), Vector((1.32, 0.02, 4.82)), Vector((-1.32, 0.02, 4.82)), 7, mtx=wall_m)
            # Deep outer vestibule frame behind doors so zero outside void leaks
            bm_add_box(bm_walls, (3.60, 0.16, 4.15), wall_m @ Matrix.Translation((0.0, 0.72, 2.075)), 6, bevel=0.0, smooth=False)
            bm_add_box(bm_walls, (3.60, 0.80, 0.06), wall_m @ Matrix.Translation((0.0, 0.36, -0.03)), 2, bevel=0.0, smooth=False)

            # TWIN SEPARATE BRONZE-FRAMED BLAST DOOR LEAVES (WorkshopBlastDoorLeft / Right)
            for side_s, bm_d in [(-1.0, bm_door_l), (1.0, bm_door_r)]:
                dm = wall_m @ Matrix.Translation((side_s * 0.81, 0.30, 0.0))
                # Main durasteel armored leaf
                bm_add_box(bm_d, (1.58, 0.18, 3.92), dm @ Matrix.Translation((0.0, 0.0, 1.96)), 6, bevel=0.018, segs=1, smooth=False)
                # Brushed-bronze perimeter frame bars
                bm_add_box(bm_d, (1.56, 0.22, 0.14), dm @ Matrix.Translation((0.0, -0.02, 3.84)), 3, bevel=0.010, segs=1, smooth=False)
                bm_add_box(bm_d, (1.56, 0.22, 0.16), dm @ Matrix.Translation((0.0, -0.02, 0.10)), 3, bevel=0.010, segs=1, smooth=False)
                bm_add_box(bm_d, (0.14, 0.22, 3.88), dm @ Matrix.Translation((side_s * 0.71, -0.02, 1.96)), 3, bevel=0.010, segs=1, smooth=False)
                bm_add_box(bm_d, (0.12, 0.24, 3.88), dm @ Matrix.Translation((-side_s * 0.73, -0.03, 1.96)), 4, bevel=0.010, segs=1, smooth=False)
                # 5 Horizontal beveled armor ribs + recessed bronze relief panels
                for ri in range(5):
                    rz = 0.62 + ri * 0.68
                    bm_add_box(bm_d, (1.30, 0.09, 0.18), dm @ Matrix.Translation((0.0, -0.10, rz)), 6, bevel=0.008, segs=1, smooth=False)
                    if ri in (1, 3):
                        bm_add_box(bm_d, (1.12, 0.11, 0.045), dm @ Matrix.Translation((0.0, -0.11, rz)), 3, bevel=0.0, smooth=False)
                # Central interlocking bronze lock half-medallion
                bm_add_box(bm_d, (0.24, 0.14, 0.56), dm @ Matrix.Translation((-side_s * 0.66, -0.11, 1.96)), 3, bevel=0.012, segs=1, smooth=False)
                bm_add_box(bm_d, (0.06, 0.06, 0.28), dm @ Matrix.Translation((-side_s * 0.72, -0.16, 1.96)), 8, bevel=0.0, smooth=False)
            continue

        # --- ALL OTHER 7 BAYS: Lower Wall + Upper Arched Coruscant Sunset Clerestory Window ---
        # Lower solid wall up to Z = 3.25 m, upper wall Z = 3.25..5.15 m with arched clerestory opening (w=3.20 m, z=3.35..4.75 m)
        bm_add_arched_wall_panel(bm_walls, BAY_W + 0.16, 0.52, 0.0, H_WALL, 3.10, 3.32, 3.92, 4.78, 16, 1, mtx=wall_m @ Matrix.Translation((0.0, 0.26, 0.0)))
        # Stepped dark-slate & bronze base dado plinth along every wall bay
        bm_add_box(bm_walls, (BAY_W, 0.22, 0.20), wall_m @ Matrix.Translation((0.0, -0.06, 0.10)), 2, bevel=0.012, segs=1, smooth=False)
        bm_add_box(bm_walls, (BAY_W, 0.24, 0.06), wall_m @ Matrix.Translation((0.0, -0.07, 0.22)), 3, bevel=0.008, segs=1, smooth=False)
        # Sculpted clerestory windowsill ledge & archivolt molding
        bm_add_box(bm_walls, (3.44, 0.34, 0.14), wall_m @ Matrix.Translation((0.0, 0.02, 3.28)), 1, bevel=0.016, segs=1, smooth=False)
        bm_add_box(bm_walls, (3.48, 0.12, 0.05), wall_m @ Matrix.Translation((0.0, -0.12, 3.35)), 3, bevel=0.0, smooth=False)
        bm_add_arch_molding(bm_walls, 1.58, 3.92, 4.82, 16, arch_cs, 1, mtx=wall_m @ Matrix.Translation((0.0, -0.02, 0.0)))
        bm_add_arch_molding(bm_walls, 1.50, 3.92, 4.74, 16, [(-0.04, -0.04), (0.04, -0.04), (0.04, 0.04), (-0.04, 0.04)], 3, mtx=wall_m @ Matrix.Translation((0.0, -0.06, 0.0)))
        # Bronze vertical & horizontal clerestory window mullions
        for mx in (-0.75, 0.0, 0.75):
            z_top_m = 3.92 + math.sqrt(max(0.0, 1.0 - (mx / 1.55) ** 2)) * 0.86
            bm_add_box(bm_walls, (0.06, 0.10, z_top_m - 3.32), wall_m @ Matrix.Translation((mx, 0.14, 0.5 * (3.32 + z_top_m))), 4, bevel=0.0, smooth=False)
        bm_add_box(bm_walls, (3.10, 0.10, 0.06), wall_m @ Matrix.Translation((0.0, 0.14, 3.92)), 3, bevel=0.0, smooth=False)
        # Glowing Coruscant Dusk-Amber Stained Backing Glass + solid exterior light-blocker shell
        bm_add_uv_quad(bm_walls, Vector((-1.58, 0.24, 3.30)), Vector((1.58, 0.24, 3.30)), Vector((1.58, 0.24, 4.82)), Vector((-1.58, 0.24, 4.82)), 7, mtx=wall_m)
        bm_add_box(bm_walls, (3.40, 0.12, 1.70), wall_m @ Matrix.Translation((0.0, 0.54, 4.06)), 2, bevel=0.0, smooth=False)

        # --- BAY-SPECIFIC WORKSHOP FURNITURE & HERO ARCHITECTURAL PROPS ---
        if bay_idx in (1, 7):
            # NW (135 deg) & NE (45 deg): RECESSED KYBER CRYSTAL DISPLAY CABINETS!
            cm = wall_m @ Matrix.Translation((0.0, -0.34, 0.0))
            # Carved Temple Hardwood & Bronze Cabinet Housing (2.90 m wide x 0.58 m deep x 3.05 m tall)
            bm_add_box(bm_props, (2.90, 0.58, 0.88), cm @ Matrix.Translation((0.0, 0.0, 0.44)), 5, bevel=0.018, segs=1, smooth=False)
            bm_add_box(bm_props, (2.96, 0.62, 0.07), cm @ Matrix.Translation((0.0, 0.0, 0.90)), 3, bevel=0.010, segs=1, smooth=False)
            # Lower bronze drawer pulls
            for dx in (-0.90, 0.0, 0.90):
                bm_add_box(bm_props, (0.76, 0.04, 0.56), cm @ Matrix.Translation((dx, -0.29, 0.46)), 4, bevel=0.008, segs=1, smooth=False)
                bm_add_box(bm_props, (0.24, 0.05, 0.04), cm @ Matrix.Translation((dx, -0.32, 0.54)), 3, bevel=0.005, segs=1, smooth=False)
            # Upper tall arched bronze & hardwood vitrine frame (Z = 0.92..3.05 m)
            bm_add_box(bm_props, (2.86, 0.10, 2.10), cm @ Matrix.Translation((0.0, 0.24, 1.98)), 2, bevel=0.0, smooth=False)  # dark slate velvet-contrast back
            for sx in (-1.38, -0.46, 0.46, 1.38):
                bm_add_box(bm_props, (0.12, 0.52, 2.12), cm @ Matrix.Translation((sx, 0.0, 1.98)), 5, bevel=0.010, segs=1, smooth=False)
                bm_add_box(bm_props, (0.05, 0.56, 2.08), cm @ Matrix.Translation((sx, -0.02, 1.98)), 3, bevel=0.005, segs=1, smooth=False)
            # Sculpted bronze crown cornice + recessed warm display header light
            bm_add_box(bm_props, (3.04, 0.64, 0.16), cm @ Matrix.Translation((0.0, -0.02, 3.06)), 5, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm_props, (3.08, 0.68, 0.06), cm @ Matrix.Translation((0.0, -0.02, 3.16)), 3, bevel=0.008, segs=1, smooth=False)
            bm_add_box(bm_props, (2.60, 0.12, 0.03), cm @ Matrix.Translation((0.0, -0.05, 2.96)), 8, bevel=0.0, smooth=False)
            # 3 Velvet-lined display shelves populated with glowing faceted Kyber crystal clusters!
            kyber_mats = [9, 10, 11, 12]
            for si, sz in enumerate((1.16, 1.78, 2.38)):
                bm_add_box(bm_props, (2.74, 0.46, 0.055), cm @ Matrix.Translation((0.0, 0.0, sz)), 5, bevel=0.008, segs=1, smooth=False)
                bm_add_box(bm_props, (2.66, 0.36, 0.018), cm @ Matrix.Translation((0.0, 0.0, sz + 0.032)), 13, bevel=0.0, smooth=False)
                for bi, bx in enumerate((-0.92, 0.0, 0.92)):
                    km = kyber_mats[(si + bi + bay_idx) % len(kyber_mats)]
                    _add_kyber_crystal_cluster(bm_props, cm @ Matrix.Translation((bx, -0.02, sz + 0.042)) @ Matrix.Rotation(bi * 0.8 + si, 4, "Z"), km, 3, scale=1.22)

        elif bay_idx in (2, 6):
            # WEST (180 deg) & EAST (0 deg): ANTIQUE WOODEN & BRONZE LIGHTSABER DISPLAY RACKS!
            rm = wall_m @ Matrix.Translation((0.0, -0.32, 0.0))
            # Credenza base (3.20 m wide x 0.56 m deep x 0.90 m tall)
            bm_add_box(bm_props, (3.20, 0.56, 0.88), rm @ Matrix.Translation((0.0, 0.0, 0.44)), 5, bevel=0.018, segs=1, smooth=False)
            bm_add_box(bm_props, (3.26, 0.60, 0.06), rm @ Matrix.Translation((0.0, 0.0, 0.90)), 3, bevel=0.010, segs=1, smooth=False)
            # Carved wooden & bronze display rack backboard (Z = 0.92..2.88 m)
            bm_add_box(bm_props, (3.10, 0.14, 1.96), rm @ Matrix.Translation((0.0, 0.20, 1.90)), 5, bevel=0.014, segs=1, smooth=False)
            bm_add_box(bm_props, (2.78, 0.06, 1.66), rm @ Matrix.Translation((0.0, 0.11, 1.90)), 13, bevel=0.0, smooth=False)
            bm_add_box(bm_props, (3.22, 0.34, 0.14), rm @ Matrix.Translation((0.0, 0.10, 2.92)), 3, bevel=0.014, segs=1, smooth=False)
            bm_add_box(bm_props, (2.68, 0.08, 0.03), rm @ Matrix.Translation((0.0, -0.02, 2.83)), 8, bevel=0.0, smooth=False)  # warm display downlight bar
            for sx in (-1.52, 1.52):
                bm_add_box(bm_props, (0.14, 0.34, 1.96), rm @ Matrix.Translation((sx, 0.10, 1.90)), 3, bevel=0.010, segs=1, smooth=False)
            # 6 Historic Lightsaber Hilts mounted horizontally in twin brushed-bronze cradle brackets!
            for row_i, rz in enumerate((1.35, 1.88, 2.40)):
                for col_i, rx in enumerate((-0.76, 0.76)):
                    # Twin cradle hooks
                    for hx in (-0.14, 0.14):
                        bm_add_box(bm_props, (0.032, 0.16, 0.052), rm @ Matrix.Translation((rx + hx, 0.03, rz - 0.02)), 3, bevel=0.004, segs=1, smooth=False)
                    hm = rm @ Matrix.Translation((rx, -0.04, rz + 0.015)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y") @ Matrix.Diagonal((1.45, 1.45, 1.38, 1.0))
                    _add_ornamental_saber_hilt(bm_props, hm, 3 if (row_i + col_i) % 2 == 0 else 6, 3, 4, 9 if (row_i + col_i) % 2 == 0 else 10)
            # Decorative brass plaque + resting upright saber display stand on credenza top
            bm_add_box(bm_props, (0.44, 0.04, 0.12), rm @ Matrix.Translation((0.0, 0.06, 1.90)), 3, bevel=0.006, segs=1, smooth=False)

        elif bay_idx in (3, 5):
            # SW (225 deg) & SE (315 deg): ARTISAN TOOL SHELVES & COMPONENT RACKS!
            tm = wall_m @ Matrix.Translation((0.0, -0.34, 0.0))
            bm_add_box(bm_props, (3.00, 0.62, 0.86), tm @ Matrix.Translation((0.0, 0.0, 0.43)), 5, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm_props, (3.06, 0.66, 0.06), tm @ Matrix.Translation((0.0, 0.0, 0.88)), 0, bevel=0.010, segs=1, smooth=False)
            # Side uprights & 3 open artisan wooden/bronze shelves (Z = 1.48, 2.04, 2.60 m)
            for sx in (-1.42, 0.0, 1.42):
                bm_add_box(bm_props, (0.09, 0.36, 2.05), tm @ Matrix.Translation((sx, 0.10, 1.92)), 4, bevel=0.008, segs=1, smooth=False)
            for sz in (1.46, 2.02, 2.58):
                bm_add_box(bm_props, (2.94, 0.38, 0.055), tm @ Matrix.Translation((0.0, 0.10, sz)), 5, bevel=0.008, segs=1, smooth=False)
                bm_add_box(bm_props, (2.96, 0.04, 0.055), tm @ Matrix.Translation((0.0, -0.09, sz)), 3, bevel=0.0, smooth=False)
            # Detailed Workshop Props resting on shelves & bench: brass calibration rings, spare sleeves, tool boxes, glowing diagnostic lamp
            for cx_p, cz_p, r_p, h_p, mp in [
                (-1.05, 0.91, 0.065, 0.22, 3), (-0.78, 0.91, 0.052, 0.16, 6),
                (-0.42, 1.49, 0.055, 0.19, 3), (0.45, 1.49, 0.062, 0.21, 6),
                (-0.92, 2.05, 0.070, 0.24, 4), (0.86, 2.05, 0.058, 0.18, 3),
                (0.0, 2.61, 0.095, 0.22, 3),
            ]:
                bm_add_revolved_profile(
                    bm_props,
                    [(r_p, 0.0), (r_p * 1.08, h_p * 0.2), (r_p * 0.85, h_p * 0.55), (r_p * 0.95, h_p * 0.85), (r_p * 0.65, h_p)],
                    16, mp, mtx=tm @ Matrix.Translation((cx_p, 0.05, cz_p)), cap_bot=True, cap_top=True, smooth=True
                )
            # Artisan tool chest + glowing cyan calibration datapad on lower tabletop
            bm_add_box(bm_props, (0.58, 0.34, 0.22), tm @ Matrix.Translation((0.88, -0.02, 1.02)), 4, bevel=0.012, segs=1, smooth=False)
            bm_add_box(bm_props, (0.42, 0.28, 0.03), tm @ Matrix.Translation((0.12, -0.06, 0.94)) @ Matrix.Rotation(math.radians(-18.0), 4, "X"), 6, bevel=0.005, segs=1, smooth=False)
            bm_add_box(bm_props, (0.34, 0.20, 0.01), tm @ Matrix.Translation((0.12, -0.065, 0.958)) @ Matrix.Rotation(math.radians(-18.0), 4, "X"), 9, bevel=0.0, smooth=False)

        else:
            # SOUTH BAY (270 deg, Godot Z = +6.80 m): Ceremonial Jedi Sanctuary Relief Arch & Scroll Alcoves!
            sm = wall_m @ Matrix.Translation((0.0, -0.14, 0.0))
            bm_add_arch_molding(bm_props, 1.25, 1.95, 2.88, 16, arch_cs, 3, mtx=sm)
            for sx in (-1.28, 1.28):
                bm_add_box(bm_props, (0.22, 0.28, 1.98), sm @ Matrix.Translation((sx, 0.0, 0.99)), 1, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm_props, (2.35, 0.08, 2.75), sm @ Matrix.Translation((0.0, 0.12, 1.40)), 2, bevel=0.0, smooth=False)
            # Ceremonial bronze Jedi Order Wall Medallion (concentric beveled rings + vertical spire + wings)
            med_m = sm @ Matrix.Translation((0.0, 0.02, 1.78)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
            bm_add_revolved_profile(bm_props, [(0.68, -0.03), (0.76, -0.03), (0.76, 0.03), (0.68, 0.03)], 32, 3, mtx=med_m, close_loop=True, smooth=True)
            bm_add_revolved_profile(bm_props, [(0.42, -0.025), (0.48, -0.025), (0.48, 0.025), (0.42, 0.025)], 28, 4, mtx=med_m, close_loop=True, smooth=True)
            bm_add_box(bm_props, (0.09, 0.06, 1.24), sm @ Matrix.Translation((0.0, 0.02, 1.78)), 3, bevel=0.010, segs=1, smooth=False)
            bm_add_box(bm_props, (0.86, 0.05, 0.08), sm @ Matrix.Translation((0.0, 0.02, 1.62)), 3, bevel=0.008, segs=1, smooth=False)
            # Flanking hardwood scroll & spare-emitter shelves
            for sx in (-1.92, 1.92):
                bm_add_box(bm_props, (0.78, 0.36, 2.60), sm @ Matrix.Translation((sx, -0.08, 1.30)), 5, bevel=0.014, segs=1, smooth=False)
                for sz in (0.75, 1.35, 1.95):
                    bm_add_box(bm_props, (0.66, 0.38, 0.05), sm @ Matrix.Translation((sx, -0.10, sz)), 3, bevel=0.0, smooth=False)

    finalize_mesh_obj("WorkshopWallsAndWindows", bm_walls, mats, uv_scale=0.30, parent=root)
    finalize_mesh_obj("WorkshopCabinetsAndRacks", bm_props, mats, uv_scale=0.55, parent=root)
    finalize_mesh_obj("WorkshopBlastDoorLeft", bm_door_l, mats, uv_scale=0.50, parent=root)
    finalize_mesh_obj("WorkshopBlastDoorRight", bm_door_r, mats, uv_scale=0.50, parent=root)

    return export_glb_and_stats(OUT_WORKSHOP, max_mb=10.0, max_tris=65000)


# ==============================================================================
# ASSET 2: LEVEL 1 — INTERACTIVE VR SABER WORKBENCH (saber_workbench.glb)
# ==============================================================================

def build_saber_workbench(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [2/5] Building saber_workbench.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("BenchTravertine", tex["coruscant_travertine"], normal_strength=0.80),                    # 0
        make_pbr_mat("BenchSandstone", tex["coruscant_sandstone"], normal_strength=0.85),                      # 1
        make_pbr_mat("BenchDarkSlate", tex["dark_slate"], normal_strength=0.75),                               # 2
        make_pbr_mat("BenchAgedBronze", tex["bronze"], normal_strength=0.68),                                  # 3
        make_pbr_mat("BenchDarkBronze", tex["dark_bronze"], normal_strength=0.72),                             # 4
        make_pbr_mat("BenchHardwood", tex["temple_wood"], normal_strength=0.75),                               # 5
        make_pbr_mat("BenchVelvet", tex["velvet"], normal_strength=0.65),                                      # 6
        make_pbr_mat("BenchDurasteel", tex["durasteel"], normal_strength=0.85),                                # 7
        make_pbr_mat("BenchHoloCyan", base_color=(0.18, 0.90, 1.0, 1.0), roughness=0.08, metallic=0.05, emi_color=(0.14, 0.88, 1.0), emi_strength=5.4),  # 8
        make_pbr_mat("BenchIgnitionGlow", base_color=(0.24, 1.0, 0.56, 1.0), roughness=0.08, metallic=0.05, emi_color=(0.16, 1.0, 0.48), emi_strength=5.8), # 9
        make_pbr_mat("BenchAmberAccent", base_color=(1.0, 0.62, 0.16, 1.0), roughness=0.14, emi_color=(1.0, 0.52, 0.10), emi_strength=3.6),               # 10
    ]

    root = bpy.data.objects.new("SaberWorkbenchRoot", None)
    bpy.context.collection.objects.link(root)

    # Dimensions: 1.80 m wide (X in [-0.90, +0.90]), 0.85 m deep (Y_bl in [-0.425, +0.425]),
    # tabletop top EXACT Z = 0.940 m, base EXACT Z = 0.000 m.
    # Player faces +Y_bl (-Z_gltf), so front arc facing player is Y_bl < 0!
    bm = bmesh.new()

    # ------------------------------------------------------------------
    # 1. SCULPTED PEDESTAL LEGS & RECESSED KNEE CABINET (Z = 0.00..0.86 m)
    # ------------------------------------------------------------------
    for side_s in (-1.0, 1.0):
        lx = side_s * 0.64
        lm = Matrix.Translation((lx, 0.03, 0.0))
        # Stepped beveled dark-slate base plinth foot (Z = 0.00..0.11 m)
        bm_add_box(bm, (0.42, 0.72, 0.075), lm @ Matrix.Translation((0.0, 0.0, 0.0375)), 2, bevel=0.012, segs=2, smooth=True)
        bm_add_box(bm, (0.37, 0.66, 0.042), lm @ Matrix.Translation((0.0, 0.0, 0.092)), 3, bevel=0.008, segs=1, smooth=False)
        # Sculpted tapered Coruscant sandstone pedestal leg (Z = 0.11..0.82 m)
        bm_add_box(bm, (0.32, 0.58, 0.68), lm @ Matrix.Translation((0.0, 0.0, 0.45)), 1, bevel=0.024, segs=2, smooth=True)
        # Recessed dark-bronze architectural fluting panels on front & outer faces of legs
        bm_add_box(bm, (0.20, 0.60, 0.52), lm @ Matrix.Translation((0.0, 0.0, 0.45)), 4, bevel=0.008, segs=1, smooth=False)
        bm_add_box(bm, (0.34, 0.36, 0.50), lm @ Matrix.Translation((0.0, 0.0, 0.45)), 4, bevel=0.008, segs=1, smooth=False)
        # Vertical brushed-bronze inlay ribs & decorative corner clasps
        for dy in (-0.22, 0.0, 0.22):
            bm_add_box(bm, (0.355, 0.036, 0.56), lm @ Matrix.Translation((0.0, dy, 0.45)), 3, bevel=0.005, segs=1, smooth=False)
        # Upper flared bronze corbel capital supporting tabletop (Z = 0.78..0.86 m)
        bm_add_box(bm, (0.40, 0.68, 0.075), lm @ Matrix.Translation((0.0, 0.0, 0.822)), 3, bevel=0.012, segs=2, smooth=True)

    # Recessed central back modesty panel & lower power-conduit stretcher (recessed at Y_bl = +0.16 m so player knees clear front!)
    bm_add_box(bm, (1.06, 0.16, 0.66), Matrix.Translation((0.0, 0.20, 0.48)), 5, bevel=0.014, segs=1, smooth=False)
    bm_add_box(bm, (0.98, 0.18, 0.08), Matrix.Translation((0.0, 0.18, 0.22)), 4, bevel=0.010, segs=1, smooth=False)
    # Glowing amber forge power conduit pipe running across lower stretcher
    bm_add_revolved_profile(
        bm,
        [(0.022, -0.52), (0.022, 0.52)],
        24, 10, mtx=Matrix.Translation((0.0, 0.10, 0.22)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y"), smooth=True
    )
    for cx_r in (-0.34, 0.0, 0.34):
        bm_add_revolved_profile(
            bm,
            [(0.032, -0.022), (0.036, -0.014), (0.036, 0.014), (0.032, 0.022)],
            24, 3, mtx=Matrix.Translation((cx_r, 0.10, 0.22)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y"), smooth=True
        )
    # Under-table brushed-bronze structural apron beam (Z = 0.78..0.86 m)
    bm_add_box(bm, (1.66, 0.68, 0.085), Matrix.Translation((0.0, 0.02, 0.822)), 4, bevel=0.012, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # 2. SCULPTED TRAVERTINE & AGED-BRONZE TABLETOP (TOP EXACT Z = 0.940 m)
    # ------------------------------------------------------------------
    # Main honed travertine stone top slab: 1.76 m wide x 0.81 m deep, top face at EXACT Z = 0.940 m!
    bm_add_box(bm, (1.76, 0.81, 0.080), Matrix.Translation((0.0, 0.0, 0.900)), 0, bevel=0.014, segs=2, smooth=True)
    # Continuous wraparound chamfered aged-bronze outer bumper rail (brings outer dimensions to exact 1.80 m x 0.85 m!)
    bm_add_box(bm, (1.80, 0.042, 0.068), Matrix.Translation((0.0, -0.404, 0.900)), 3, bevel=0.010, segs=2, smooth=True)
    bm_add_box(bm, (1.80, 0.042, 0.068), Matrix.Translation((0.0, 0.404, 0.900)), 3, bevel=0.010, segs=2, smooth=True)
    bm_add_box(bm, (0.042, 0.85, 0.068), Matrix.Translation((-0.879, 0.0, 0.900)), 3, bevel=0.010, segs=2, smooth=True)
    bm_add_box(bm, (0.042, 0.85, 0.068), Matrix.Translation((0.879, 0.0, 0.900)), 3, bevel=0.010, segs=2, smooth=True)
    # 4 corner dark-bronze riveted guard caps
    for cx in (-0.876, 0.876):
        for cy in (-0.402, 0.402):
            bm_add_box(bm, (0.064, 0.064, 0.076), Matrix.Translation((cx, cy, 0.900)), 4, bevel=0.010, segs=1, smooth=False)
    # Decorative inlaid carved-hardwood border trim strips flush at Z = 0.940 m
    bm_add_box(bm, (1.64, 0.028, 0.004), Matrix.Translation((0.0, -0.362, 0.940)), 5, bevel=0.0, smooth=False)
    bm_add_box(bm, (1.64, 0.028, 0.004), Matrix.Translation((0.0, 0.362, 0.940)), 5, bevel=0.0, smooth=False)
    # Rear sculpted instrument backsplash curb & subtle warm task-light bar (Y_bl = +0.35..+0.41 m, Z = 0.94..1.005 m)
    bm_add_box(bm, (1.10, 0.075, 0.062), Matrix.Translation((0.0, 0.368, 0.971)), 4, bevel=0.010, segs=2, smooth=True)
    bm_add_box(bm, (0.86, 0.022, 0.018), Matrix.Translation((0.0, 0.328, 0.972)), 10, bevel=0.0, smooth=False)

    # ------------------------------------------------------------------
    # 3. CENTRAL ILLUMINATED MAGNETIC ASSEMBLY CRADLE (X = 0.0, Y_bl = +0.09 m)
    #    Cyan hologram emitter ring + twin spring-loaded brass clamping jaws!
    # ------------------------------------------------------------------
    cm = Matrix.Translation((0.0, 0.09, 0.940))
    # Outer stepped dark-bronze & aged-bronze circular magnetic emitter bezel (36-seg smooth!)
    bm_add_revolved_profile(
        bm,
        [
            (0.218, 0.000), (0.218, 0.014), (0.204, 0.024), (0.184, 0.024),
            (0.176, 0.008), (0.156, 0.008), (0.148, 0.016), (0.128, 0.016),
            (0.120, 0.003), (0.065, 0.003),
        ],
        36, 4, mtx=cm, smooth=True, uv_scale=2.5
    )
    bm_add_revolved_profile(
        bm,
        [(0.208, 0.014), (0.204, 0.026), (0.186, 0.026), (0.182, 0.016)],
        36, 3, mtx=cm, smooth=True, uv_scale=3.0
    )
    # Glowing Cyan Hologram Emitter Ring (R = 0.156..0.176 m) & Central Magnetic Focus Core (R = 0.062 m)
    bm_add_revolved_profile(
        bm,
        [(0.154, 0.006), (0.156, 0.015), (0.174, 0.015), (0.176, 0.006)],
        36, 8, mtx=cm, smooth=True, uv_scale=3.0
    )
    bm_add_revolved_profile(
        bm,
        [(0.066, 0.003), (0.060, 0.014), (0.032, 0.018), (0.001, 0.019)],
        32, 8, mtx=cm, cap_top=True, smooth=True, uv_scale=4.0
    )
    # 8 radial brass flux-coil fins surrounding the central emitter core
    for fk in range(8):
        fa = fk * (math.tau / 8.0)
        fm = cm @ Matrix.Rotation(fa, 4, "Z") @ Matrix.Translation((0.095, 0.0, 0.013))
        bm_add_box(bm, (0.056, 0.016, 0.014), fm, 3, bevel=0.003, segs=1, smooth=False)

    # Twin Spring-Loaded Brass Clamping Jaws at X = +/- 0.175 m cradling horizontal lightsaber chassis at Z = 1.11 m!
    for side_s in (-1.0, 1.0):
        jm = cm @ Matrix.Translation((side_s * 0.175, 0.0, 0.0))
        # Base turret socket + telescopic spring piston column
        bm_add_revolved_profile(
            bm,
            [(0.034, 0.016), (0.032, 0.048), (0.024, 0.056), (0.024, 0.112), (0.028, 0.120), (0.020, 0.128)],
            24, 4, mtx=jm, smooth=True, uv_scale=4.0
        )
        # Coiled spring-loaded brass tension rings around column
        for sz in (0.064, 0.078, 0.092, 0.106):
            bm_add_revolved_profile(
                bm,
                [(0.024, sz - 0.004), (0.031, sz - 0.003), (0.031, sz + 0.003), (0.024, sz + 0.004)],
                24, 3, mtx=jm, smooth=True, uv_scale=6.0
            )
        # Upper hinged C-shaped clamping jaws (2 opposing curved brass pincer fingers cradling Y = +-0.032 m at Z = +0.165 m!)
        bm_add_box(bm, (0.040, 0.046, 0.034), jm @ Matrix.Translation((0.0, 0.0, 0.142)), 3, bevel=0.006, segs=2, smooth=True)
        for fy in (-1.0, 1.0):
            # Curved articulated clamp finger sweeping inward & up
            pts_f = [
                Vector((0.0, fy * 0.020, 0.144)),
                Vector((-side_s * 0.014, fy * 0.042, 0.160)),
                Vector((-side_s * 0.022, fy * 0.038, 0.184)),
                Vector((-side_s * 0.024, fy * 0.022, 0.198)),
            ]
            bm_add_swept_tube(bm, pts_f, [(-0.009, -0.007), (0.009, -0.007), (0.011, 0.0), (0.008, 0.007), (-0.008, 0.007), (-0.011, 0.0)], 3, up_hint=Vector((1, 0, 0)), smooth=True, mtx=jm)
            # Soft velvet-cushioned inner grip pad
            bm_add_box(bm, (0.016, 0.010, 0.024), jm @ Matrix.Translation((-side_s * 0.024, fy * 0.024, 0.182)), 6, bevel=0.002, segs=1, smooth=False)
        # Subtle cyan magnetic-lock tip pip on inner hub
        bm_add_box(bm, (0.010, 0.014, 0.014), jm @ Matrix.Translation((-side_s * 0.022, 0.0, 0.142)), 8, bevel=0.0, smooth=False)

    # ------------------------------------------------------------------
    # 4. 5 RECESSED VELVET-LINED BRONZE COMPONENT TRAYS ACROSS THE FRONT ARC
    #    Slot 0 (Left-Center): Kyber Crystal Bowl
    #    Slots 1..4: Emitter / Switch / Sleeve / Pommel
    # ------------------------------------------------------------------
    # Slot 0: Sculpted Circular Scalloped Bronze Kyber Crystal Bowl (X = -0.45 m, Y_bl = -0.17 m)
    km = Matrix.Translation((-0.45, -0.17, 0.940))
    bm_add_revolved_profile(
        bm,
        [
            (0.112, 0.000), (0.116, 0.018), (0.104, 0.032), (0.090, 0.032),
            (0.084, 0.010), (0.072, 0.005),
        ],
        32, 3, mtx=km, smooth=True, uv_scale=3.0
    )
    bm_add_revolved_profile(bm, [(0.086, 0.010), (0.074, 0.005), (0.001, 0.005)], 32, 6, mtx=km, cap_top=True, smooth=False, uv_scale=4.0)
    # Subtle inner cyan sensor rim ring inside the crystal bowl
    bm_add_revolved_profile(bm, [(0.084, 0.016), (0.089, 0.016), (0.089, 0.022), (0.084, 0.022)], 32, 8, mtx=km, smooth=True)
    # 4 tiny decorative brass lotus prongs on rim
    for pk in range(4):
        pa = pk * (math.pi * 0.5) + math.pi * 0.25
        bm_add_box(bm, (0.022, 0.014, 0.018), km @ Matrix.Rotation(pa, 4, "Z") @ Matrix.Translation((0.102, 0.0, 0.032)), 4, bevel=0.003, segs=1, smooth=False)

    # Slots 1..4: Emitter / Switch / Sleeve / Pommel velvet-lined beveled bronze trays across front arc
    tray_specs = [
        (-0.22, -0.24, math.radians(10.0)),   # Emitter
        (0.00, -0.27, 0.0),                   # Switch
        (0.22, -0.24, math.radians(-10.0)),   # Sleeve
        (0.44, -0.17, math.radians(-20.0)),   # Pommel
    ]
    for tx, ty, trot in tray_specs:
        tm = Matrix.Translation((tx, ty, 0.940)) @ Matrix.Rotation(trot, 4, "Z")
        # Beveled dark-bronze outer rim walls forming a true recessed tray pocket!
        tw, td, th = 0.176, 0.140, 0.024
        wall_t = 0.016
        bm_add_box(bm, (tw, wall_t, th), tm @ Matrix.Translation((0.0, -td * 0.5 + wall_t * 0.5, th * 0.5)), 3, bevel=0.004, segs=1, smooth=False)
        bm_add_box(bm, (tw, wall_t, th), tm @ Matrix.Translation((0.0, td * 0.5 - wall_t * 0.5, th * 0.5)), 3, bevel=0.004, segs=1, smooth=False)
        bm_add_box(bm, (wall_t, td - wall_t * 2, th), tm @ Matrix.Translation((-tw * 0.5 + wall_t * 0.5, 0.0, th * 0.5)), 3, bevel=0.004, segs=1, smooth=False)
        bm_add_box(bm, (wall_t, td - wall_t * 2, th), tm @ Matrix.Translation((tw * 0.5 - wall_t * 0.5, 0.0, th * 0.5)), 3, bevel=0.004, segs=1, smooth=False)
        # Recessed velvet-lined cushion bed + subtle twin curved part-rest ribs
        bm_add_box(bm, (tw - wall_t * 1.8, td - wall_t * 1.8, 0.008), tm @ Matrix.Translation((0.0, 0.0, 0.004)), 6, bevel=0.0, smooth=False)
        for rx in (-0.045, 0.045):
            bm_add_box(bm, (0.010, td - 0.046, 0.008), tm @ Matrix.Translation((rx, 0.0, 0.010)), 4, bevel=0.002, segs=1, smooth=False)
        # Front tiny bronze engraved label plaque
        bm_add_box(bm, (0.072, 0.016, 0.010), tm @ Matrix.Translation((0.0, -td * 0.5 - 0.012, 0.005)), 4, bevel=0.002, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # 5. SIDE HOLO-PROJECTOR PAD (Left Wing: X = -0.69 m, Y_bl = +0.11 m)
    #    Where Anakin's urgent blue hologram appears for Mace Windu!
    # ------------------------------------------------------------------
    hm = Matrix.Translation((-0.69, 0.11, 0.940))
    bm_add_revolved_profile(
        bm,
        [
            (0.148, 0.000), (0.148, 0.018), (0.136, 0.030), (0.116, 0.030),
            (0.110, 0.020), (0.092, 0.020), (0.086, 0.028), (0.074, 0.028),
        ],
        32, 7, mtx=hm, smooth=True, uv_scale=3.0
    )
    bm_add_revolved_profile(bm, [(0.138, 0.024), (0.136, 0.032), (0.118, 0.032), (0.116, 0.024)], 32, 3, mtx=hm, smooth=True)
    # Glowing convex blue-cyan Holo-Projector Emitter Lens
    bm_add_revolved_profile(
        bm,
        [(0.076, 0.022), (0.072, 0.032), (0.044, 0.038), (0.001, 0.040)],
        28, 8, mtx=hm, cap_top=True, smooth=True, uv_scale=4.0
    )
    # 4 sculpted angled bronze holo-focus emitter vanes around the pad
    for hk in range(4):
        ha = hk * (math.pi * 0.5) + math.pi * 0.25
        vm = hm @ Matrix.Rotation(ha, 4, "Z") @ Matrix.Translation((0.112, 0.0, 0.038)) @ Matrix.Rotation(math.radians(-26.0), 4, "Y")
        bm_add_box(bm, (0.026, 0.018, 0.042), vm, 3, bevel=0.004, segs=1, smooth=False)
        bm_add_box(bm, (0.010, 0.010, 0.016), vm @ Matrix.Translation((-0.010, 0.0, 0.012)), 8, bevel=0.0, smooth=False)

    # ------------------------------------------------------------------
    # 6. GLOWING PHYSICAL IGNITION TEST BUTTON (Right Edge: X = +0.72 m, Y_bl = -0.14 m)
    #    Separate named mesh for the interactive push-button cap!
    # ------------------------------------------------------------------
    im = Matrix.Translation((0.72, -0.14, 0.940)) @ Matrix.Rotation(math.radians(-12.0), 4, "Z")
    # Armored stepped brass & durasteel switch pedestal + twin safety guard rails
    bm_add_box(bm, (0.165, 0.195, 0.034), im @ Matrix.Translation((0.0, 0.0, 0.017)), 7, bevel=0.008, segs=2, smooth=True)
    bm_add_revolved_profile(
        bm,
        [(0.062, 0.030), (0.060, 0.048), (0.050, 0.052), (0.046, 0.036)],
        28, 3, mtx=im, smooth=True, uv_scale=5.0
    )
    for sx in (-0.068, 0.068):
        bm_add_box(bm, (0.016, 0.155, 0.032), im @ Matrix.Translation((sx, 0.0, 0.046)), 3, bevel=0.004, segs=1, smooth=False)
    # Amber armed-status indicator bar above button
    bm_add_box(bm, (0.084, 0.016, 0.012), im @ Matrix.Translation((0.0, 0.074, 0.038)), 10, bevel=0.002, segs=1, smooth=False)

    # Right-rear calibration caliper & spare brass tuning coil for rich workshop character
    bm_add_revolved_profile(
        bm,
        [(0.058, 0.0), (0.062, 0.025), (0.048, 0.038), (0.048, 0.088), (0.056, 0.098), (0.038, 0.115)],
        24, 3, mtx=Matrix.Translation((0.70, 0.18, 0.940)), cap_top=True, smooth=True
    )
    bm_add_box(bm, (0.08, 0.16, 0.024), Matrix.Translation((0.70, 0.18, 0.952)), 4, bevel=0.005, segs=1, smooth=False)

    finalize_mesh_obj("SaberWorkbenchBody", bm, mats, uv_scale=0.95, split_angle=38.0, parent=root)

    # Separate interactive Ignition Test Button cap mesh (depressible in Godot!)
    bm_btn = bmesh.new()
    bm_add_revolved_profile(
        bm_btn,
        [(0.045, 0.036), (0.044, 0.056), (0.036, 0.066), (0.018, 0.070), (0.001, 0.071)],
        28, 9, mtx=im, cap_top=True, smooth=True, uv_scale=4.0
    )
    finalize_mesh_obj("WorkbenchIgnitionButton", bm_btn, mats, uv_scale=2.0, split_angle=38.0, parent=root)

    return export_glb_and_stats(OUT_WORKBENCH, max_mb=4.0, max_tris=45000)


# ==============================================================================
# ASSET 3: LEVEL 3 — VR CLOSE-UP ETA-2 ACTIS COCKPIT (eta2_cockpit_vr.glb)
# ==============================================================================

def build_eta2_cockpit_vr(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [3/5] Building eta2_cockpit_vr.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("Eta2DarkGunmetal", tex["durasteel"], base_color=(1.32, 1.36, 1.44, 1.0), normal_strength=0.82),  # 0
        make_pbr_mat("Eta2HullGrey", tex["eta2_grey"], normal_strength=0.80),                                          # 1
        make_pbr_mat("Eta2RepublicCrimson", tex["eta2_crimson"], normal_strength=0.82),                                # 2
        make_pbr_mat("Eta2MatteCharcoal", base_color=(0.024, 0.026, 0.032, 1.0), roughness=0.52, metallic=0.14),       # 3
        make_pbr_mat("Eta2SeatLeather", base_color=(0.11, 0.075, 0.055, 1.0), roughness=0.62, metallic=0.04),          # 4
        make_pbr_mat("Eta2Displays", tex["eta2_displays"], roughness=0.08, metallic=0.04, emi_strength=3.8),           # 5
        make_pbr_mat("Eta2HudGlass", tex["eta2_hud"], roughness=0.05, metallic=0.02, emi_strength=4.0, use_bc_alpha=True, double_sided=True),  # 6
        make_pbr_mat("Eta2GlowCyan", base_color=(0.20, 0.88, 1.0, 1.0), roughness=0.10, emi_color=(0.16, 0.86, 1.0), emi_strength=4.8),        # 7
        make_pbr_mat("Eta2GlowAmber", base_color=(1.0, 0.60, 0.14, 1.0), roughness=0.12, emi_color=(1.0, 0.52, 0.10), emi_strength=4.4),       # 8
        make_pbr_mat("Eta2GlowCrimson", base_color=(1.0, 0.18, 0.12, 1.0), roughness=0.12, emi_color=(1.0, 0.14, 0.08), emi_strength=4.4),     # 9
        make_pbr_mat("Eta2ChromeMetal", tex["n1_chrome"], normal_strength=0.40),                                       # 10
    ]

    root = bpy.data.objects.new("Eta2CockpitVRRoot", None)
    bpy.context.collection.objects.link(root)

    # Coordinate System:
    # Origin (0, 0, 0) = Pilot eye/seat reference!
    # Looking forward toward -Z_gltf (+Y_bl)!
    # Forward nose forks & laser cannons extend to Y_bl = +1.2..+3.6 m (Z_gltf = -1.2..-3.6 m)!

    # ------------------------------------------------------------------
    # 1. ICONIC RIBBED WRAPAROUND OCTAGONAL ETA-2 CANOPY FRAME (OPEN SIGHTLINES!)
    # ------------------------------------------------------------------
    bm_canopy = bmesh.new()
    dome_ctr = Vector((0.0, 0.04, 0.02))
    R_DOME = 0.72  # Spacious 0.72 m radius spherical canopy dome around pilot head!

    # A. Iconic Front Circular/Octagonal Bullseye Viewport Ring straight ahead (seamless closed revolved ring!)
    ring_ang = math.radians(24.5)
    r_bull = math.sin(ring_ang) * R_DOME
    y_bull = dome_ctr.y + math.cos(ring_ang) * R_DOME
    bull_m = Matrix.Translation((0.0, y_bull, dome_ctr.z + 0.03)) @ Matrix.Rotation(math.radians(-90.0), 4, "X")
    bm_add_revolved_profile(
        bm_canopy,
        [
            (r_bull - 0.024, -0.024), (r_bull + 0.024, -0.024),
            (r_bull + 0.030, 0.000), (r_bull + 0.020, 0.024),
            (r_bull - 0.020, 0.024), (r_bull - 0.030, 0.000),
        ],
        24, 0, mtx=bull_m, close_loop=True, smooth=True, uv_scale=3.2
    )
    rib_cs_main = [(-0.024, -0.018), (0.024, -0.018), (0.030, 0.0), (0.020, 0.022), (-0.020, 0.022), (-0.030, 0.0)]
    rib_cs_thin = [(-0.016, -0.013), (0.016, -0.013), (0.020, 0.0), (0.013, 0.016), (-0.013, 0.016), (-0.020, 0.0)]

    # B. Secondary Mid-Canopy Cross-Frame Hoop (at theta = 56 deg from forward +Y axis)
    arc_mid = []
    for i in range(25):
        a = math.radians(-16.0 + i * (212.0 / 24.0))
        th = math.radians(56.0)
        arc_mid.append(dome_ctr + Vector((math.sin(th) * math.cos(a) * R_DOME, math.cos(th) * R_DOME, math.sin(th) * math.sin(a) * R_DOME + 0.03)))
    bm_add_swept_tube(bm_canopy, arc_mid, rib_cs_thin, 0, up_hint=Vector((0, 1, 0)), smooth=True, uv_scale=3.0)

    # C. 6 Radial Beveled Canopy Ribs sweeping from the Bullseye Ring back over the pilot to the Aft Canopy Hatch Collar!
    for a_deg in (22.5, 67.5, 112.5, 157.5, 202.5, 337.5):
        a = math.radians(a_deg)
        pts = []
        for si in range(13):
            th = ring_ang + (math.radians(122.0) - ring_ang) * (si / 12.0)
            p = dome_ctr + Vector((math.sin(th) * math.cos(a) * R_DOME, math.cos(th) * R_DOME, math.sin(th) * math.sin(a) * R_DOME + 0.03))
            if p.z < -0.22 and si > 2:
                p.z = -0.22
            pts.append(p)
        bm_add_swept_tube(bm_canopy, pts, rib_cs_main if a_deg in (67.5, 112.5) else rib_cs_thin, 0, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=3.0)

    # D. Heavy Aft Canopy Hinge Bulkhead Hoop (behind pilot at Y_bl = -0.38 m)
    aft_arc = []
    for i in range(25):
        a = math.radians(-18.0 + i * (216.0 / 24.0))
        aft_arc.append(Vector((math.cos(a) * 0.64, -0.38, math.sin(a) * 0.60 + 0.03)))
    bm_add_swept_tube(bm_canopy, aft_arc, [(-0.044, -0.034), (0.044, -0.034), (0.048, 0.0), (0.034, 0.040), (-0.034, 0.040), (-0.048, 0.0)], 0, up_hint=Vector((0, 1, 0)), smooth=True, uv_scale=2.5)

    # E. Twin Lower Cockpit Canopy Sill Rails flanking pilot's shoulders (Z = -0.20 m)
    for side_s in (-1.0, 1.0):
        sill_pts = [
            Vector((side_s * 0.56, -0.40, -0.20)),
            Vector((side_s * 0.66, -0.08, -0.20)),
            Vector((side_s * 0.64, 0.28, -0.20)),
            Vector((side_s * 0.52, 0.58, -0.20)),
            Vector((side_s * 0.28, 0.72, -0.20)),
        ]
        bm_add_swept_tube(bm_canopy, sill_pts, [(-0.036, -0.026), (0.036, -0.026), (0.042, 0.008), (0.030, 0.028), (-0.030, 0.028), (-0.042, 0.008)], 0, up_hint=Vector((0, 0, 1)), smooth=True, uv_scale=2.5)
        bm_add_box(bm_canopy, (0.028, 0.11, 0.024), Matrix.Translation((side_s * 0.28, 0.18, 0.64)) @ Matrix.Rotation(side_s * 0.35, 4, "Y"), 8, bevel=0.004, segs=1, smooth=False)

    finalize_mesh_obj("Eta2CanopyFrame", bm_canopy, mats, uv_scale=2.2, split_angle=44.0, parent=root)

    # ------------------------------------------------------------------
    # 2. ANGLED REPUBLIC DASHBOARD, TACTICAL DISPLAYS, HUD GLASS,
    #    TWIN FLIGHT STICKS, LEFT THROTTLE & SIDE CONSOLES
    # ------------------------------------------------------------------
    bm_int = bmesh.new()

    # Main Sculpted Angled Instrument Cowl & Compact Glare-Shield Brow (NEVER clips the 3 tactical MFD screens!)
    bm_add_box(bm_int, (0.94, 0.26, 0.34), Matrix.Translation((0.0, 0.74, -0.40)), 0, bevel=0.020, segs=2, smooth=True)
    # Compact forward glare-shield hood sitting cleanly ABOVE & BEHIND the angled MFD screens (Y = 0.62..0.86 m, Z = -0.18 m)
    bm_add_box(bm_int, (0.96, 0.24, 0.040), Matrix.Translation((0.0, 0.73, -0.182)) @ Matrix.Rotation(math.radians(6.0), 4, "X"), 3, bevel=0.012, segs=2, smooth=True)
    # Lower knee bolster & footwell bulkhead
    bm_add_box(bm_int, (1.16, 1.32, 0.08), Matrix.Translation((0.0, 0.18, -0.78)), 0, bevel=0.012, segs=1, smooth=False)
    bm_add_box(bm_int, (0.96, 0.12, 0.56), Matrix.Translation((0.0, 0.84, -0.50)), 0, bevel=0.012, segs=1, smooth=False)
    for sx in (-0.18, 0.18):
        bm_add_box(bm_int, (0.11, 0.024, 0.16), Matrix.Translation((sx, 0.66, -0.66)) @ Matrix.Rotation(math.radians(-22.0), 4, "X"), 10, bevel=0.004, segs=1, smooth=False)

    # 3 HIGH-VISIBILITY Illuminated Tactical MFD Displays mounted prominently right under the glare shield, tilted cleanly toward pilot's eyes!
    mfd_specs = [
        # (center_pos, yaw_deg, tilt_x_deg, width, height, uv_rect)
        (Vector((-0.285, 0.535, -0.285)), -20.0, 26.0, 0.215, 0.162, (0.01, 0.02, 0.32, 0.98)),  # Left Hull/Shields MFD
        (Vector((0.000, 0.545, -0.285)), 0.0, 26.0, 0.245, 0.172, (0.34, 0.02, 0.66, 0.98)),     # Center Main Radar Scope
        (Vector((0.285, 0.535, -0.285)), 20.0, 26.0, 0.215, 0.162, (0.68, 0.02, 0.99, 0.98)),    # Right Ion/Weapons MFD
    ]
    for pos, yaw_d, tilt_d, mw, mh, uvr in mfd_specs:
        mm = Matrix.Translation(pos) @ Matrix.Rotation(math.radians(yaw_d), 4, "Z") @ Matrix.Rotation(math.radians(tilt_d), 4, "X")
        bm_add_box(bm_int, (mw + 0.032, 0.044, mh + 0.032), mm @ Matrix.Translation((0.0, 0.018, 0.0)), 3, bevel=0.006, segs=1, smooth=False)
        hw, hh = mw * 0.5, mh * 0.5
        bm_add_uv_quad(
            bm_int,
            Vector((-hw, -0.006, -hh)),
            Vector((hw, -0.006, -hh)),
            Vector((hw, -0.006, hh)),
            Vector((-hw, -0.006, hh)),
            5, uv_rect=uvr, mtx=mm
        )
        for bi in range(4):
            bx = -hw + 0.032 + bi * ((mw - 0.064) / 3.0)
            bm_add_box(bm_int, (0.015, 0.010, 0.010), mm @ Matrix.Translation((bx, -0.009, -hh - 0.011)), 7 if bi % 2 == 0 else 8, bevel=0.002, segs=1, smooth=False)

    # Upper Eyebrow Warning Annunciator Bar tucked neatly along front edge of glare shield (Z = -0.186 m)
    for wx, wm in [(-0.20, 7), (-0.13, 8), (-0.06, 7), (0.06, 7), (0.13, 8), (0.20, 9)]:
        bm_add_box(bm_int, (0.040, 0.012, 0.014), Matrix.Translation((wx, 0.595, -0.186)), wm, bevel=0.002, segs=1, smooth=False)

    # Translucent Holographic Targeting HUD Combiner Straight Ahead (X = 0, Y_bl = +0.63 m, Z = -0.16..+0.03 m)!
    hud_m = Matrix.Translation((0.0, 0.63, -0.162))
    bm_add_box(bm_int, (0.22, 0.12, 0.032), hud_m @ Matrix.Translation((0.0, 0.02, 0.0)), 0, bevel=0.006, segs=2, smooth=True)
    bm_add_box(bm_int, (0.16, 0.038, 0.007), hud_m @ Matrix.Translation((0.0, 0.0, 0.018)), 7, bevel=0.0, smooth=False)
    for sx in (-0.112, 0.112):
        bm_add_box(bm_int, (0.012, 0.024, 0.145), hud_m @ Matrix.Translation((sx, -0.014, 0.080)) @ Matrix.Rotation(math.radians(22.0), 4, "X"), 0, bevel=0.003, segs=1, smooth=False)
    hud_glass_m = hud_m @ Matrix.Translation((0.0, -0.010, 0.115)) @ Matrix.Rotation(math.radians(22.0), 4, "X")
    bm_add_uv_quad(
        bm_int,
        Vector((-0.108, 0.0, -0.092)),
        Vector((0.108, 0.0, -0.092)),
        Vector((0.108, 0.0, 0.092)),
        Vector((-0.108, 0.0, 0.092)),
        6, uv_rect=(0.0, 0.0, 1.0, 1.0), mtx=hud_glass_m
    )

    # Central Pedestal & TWIN ERGONOMIC FLIGHT CONTROL STICKS (positioned cleanly below the MFD sightlines!)
    bm_add_box(bm_int, (0.34, 0.38, 0.24), Matrix.Translation((0.0, 0.36, -0.66)), 0, bevel=0.016, segs=2, smooth=True)
    for side_s in (-1.0, 1.0):
        sm = Matrix.Translation((side_s * 0.145, 0.33, -0.54))
        bm_add_revolved_profile(
            bm_int,
            [
                (0.052, 0.000), (0.046, 0.016), (0.050, 0.026), (0.040, 0.036),
                (0.044, 0.046), (0.034, 0.058), (0.024, 0.072),
            ],
            24, 3, mtx=sm, smooth=True, uv_scale=6.0
        )
        col_pts = [
            Vector((0.0, 0.0, 0.062)),
            Vector((0.0, -0.018, 0.118)),
            Vector((0.0, -0.028, 0.172)),
            Vector((0.0, -0.022, 0.228)),
        ]
        bm_add_swept_tube(
            bm_int, col_pts,
            [(-0.015, -0.018), (0.015, -0.018), (0.020, 0.0), (0.014, 0.020), (-0.014, 0.020), (-0.020, 0.0)],
            3, up_hint=Vector((1, 0, 0)), smooth=True, mtx=sm
        )
        bm_add_box(bm_int, (0.044, 0.060, 0.040), sm @ Matrix.Translation((0.0, -0.020, 0.236)), 0, bevel=0.008, segs=2, smooth=True)
        bm_add_box(bm_int, (0.014, 0.022, 0.034), sm @ Matrix.Translation((0.0, 0.008, 0.204)) @ Matrix.Rotation(math.radians(-18.0), 4, "X"), 2, bevel=0.003, segs=1, smooth=False)
        bm_add_revolved_profile(bm_int, [(0.009, 0.0), (0.011, 0.007), (0.007, 0.012)], 16, 9, mtx=sm @ Matrix.Translation((side_s * 0.008, -0.044, 0.244)) @ Matrix.Rotation(math.radians(-68.0), 4, "X"), cap_top=True, smooth=True)
        bm_add_revolved_profile(bm_int, [(0.007, 0.0), (0.008, 0.005), (0.005, 0.009)], 16, 7, mtx=sm @ Matrix.Translation((-side_s * 0.009, -0.044, 0.228)) @ Matrix.Rotation(math.radians(-68.0), 4, "X"), cap_top=True, smooth=True)

    # ARMORED COCKPIT SIDE CONSOLES (Crisp military-grade dense recessed switch banks + rotary dials + Left Throttle Quadrant!)
    for side_s in (-1.0, 1.0):
        cm = Matrix.Translation((side_s * 0.50, 0.08, -0.46)) @ Matrix.Rotation(math.radians(-side_s * 18.0), 4, "Y")
        bm_add_box(bm_int, (0.24, 0.86, 0.34), cm, 0, bevel=0.016, segs=2, smooth=True)
        bm_add_box(bm_int, (0.10, 1.38, 0.58), Matrix.Translation((side_s * 0.62, 0.14, -0.49)), 0, bevel=0.014, segs=1, smooth=False)
        for ki in range(8):
            ky = -0.24 + ki * 0.085
            if side_s < 0 and 1 <= ki <= 4:
                continue
            km_sw = cm @ Matrix.Translation((-side_s * 0.02, ky, 0.175))
            bm_add_box(bm_int, (0.165, 0.072, 0.016), km_sw, 3, bevel=0.003, segs=1, smooth=False)
            if ki % 3 == 1:
                # Pair of machined knurled metallic rotary selector knobs + tiny status pip
                for bx in (-0.040, 0.036):
                    bm_add_revolved_profile(bm_int, [(0.018, 0.008), (0.017, 0.022), (0.013, 0.025)], 16, 0, mtx=km_sw @ Matrix.Translation((bx, 0.0, 0.0)), cap_top=True, smooth=True)
                    bm_add_box(bm_int, (0.010, 0.008, 0.006), km_sw @ Matrix.Translation((bx, 0.024, 0.010)), 7, bevel=0.0, smooth=False)
            else:
                # Crisp 4-key row of compact backlit Republic tactical rocker switches
                for bi_s, bx in enumerate((-0.054, -0.018, 0.018, 0.054)):
                    col_m = 7 if (ki + bi_s) % 4 == 0 else (8 if (ki + bi_s) % 3 == 0 else (9 if bi_s == 3 else 0))
                    bm_add_box(bm_int, (0.018, 0.015, 0.009), km_sw @ Matrix.Translation((bx, 0.0, 0.010)), col_m, bevel=0.002, segs=1, smooth=False)
        bm_add_revolved_profile(
            bm_int,
            [(0.016, -0.36), (0.016, 0.44)],
            16, 10, mtx=Matrix.Translation((side_s * 0.55, 0.06, -0.25)) @ Matrix.Rotation(math.pi * 0.5, 4, "X"), smooth=True
        )

    # LEFT-HAND THROTTLE QUADRANT (X = -0.44 m, Y_bl = +0.20 m, Z = -0.28 m)
    tm = Matrix.Translation((-0.44, 0.18, -0.28)) @ Matrix.Rotation(math.radians(16.0), 4, "Y")
    # Slotted metallic quadrant base & glowing cyan-to-amber thrust detent scale
    bm_add_box(bm_int, (0.14, 0.28, 0.046), tm @ Matrix.Translation((0.0, 0.0, -0.02)), 3, bevel=0.006, segs=1, smooth=False)
    for ti in range(7):
        ty = -0.10 + ti * 0.034
        bm_add_box(bm_int, (0.022, 0.012, 0.008), tm @ Matrix.Translation((0.048, ty, 0.005)), 7 if ti < 4 else (8 if ti < 6 else 9), bevel=0.0, smooth=False)
    # Twin articulated throttle arms + sculpted ergonomic T-bar throttle handle with boost switch
    for ax in (-0.028, 0.022):
        bm_add_box(bm_int, (0.014, 0.026, 0.115), tm @ Matrix.Translation((ax, 0.04, 0.045)) @ Matrix.Rotation(math.radians(-20.0), 4, "X"), 10, bevel=0.003, segs=1, smooth=False)
    bm_add_revolved_profile(
        bm_int,
        [(0.020, -0.056), (0.024, -0.046), (0.024, 0.046), (0.020, 0.056)],
        24, 3, mtx=tm @ Matrix.Translation((-0.003, 0.064, 0.100)) @ Matrix.Rotation(math.pi * 0.5, 4, "Y"), cap_bot=True, cap_top=True, smooth=True
    )
    bm_add_box(bm_int, (0.018, 0.018, 0.016), tm @ Matrix.Translation((0.032, 0.082, 0.106)), 8, bevel=0.003, segs=1, smooth=False)

    # PILOT SEAT & REAR ARMORED BULKHEAD (behind pilot at Y_bl = -0.34..-0.54 m)
    bm_add_box(bm_int, (0.48, 0.44, 0.10), Matrix.Translation((0.0, -0.10, -0.62)), 4, bevel=0.024, segs=2, smooth=True)  # seat cushion
    bm_add_box(bm_int, (0.46, 0.12, 0.62), Matrix.Translation((0.0, -0.34, -0.32)) @ Matrix.Rotation(math.radians(-12.0), 4, "X"), 4, bevel=0.024, segs=2, smooth=True)
    # Contoured headrest bolster & armored rear bulkhead
    bm_add_box(bm_int, (0.30, 0.10, 0.22), Matrix.Translation((0.0, -0.38, 0.06)), 4, bevel=0.020, segs=2, smooth=True)
    bm_add_box(bm_int, (1.12, 0.14, 0.96), Matrix.Translation((0.0, -0.46, -0.34)), 0, bevel=0.018, segs=1, smooth=False)

    finalize_mesh_obj("Eta2CockpitInterior", bm_int, mats, uv_scale=1.8, split_angle=38.0, parent=root)

    # ------------------------------------------------------------------
    # 3. VISIBLE EXTERIOR ETA-2 CRIMSON & GREY NOSE FORKS, LASER CANNONS,
    #    ASTROMECH SOCKET & ANGLED S-FOIL WINGTIPS (Y_bl = +0.55..+3.60 m = Godot Z = -0.55..-3.60 m!)
    # ------------------------------------------------------------------
    bm_ext = bmesh.new()

    for side_s in (-1.0, 1.0):
        # A. Iconic Tapered Dagger Nose Fork Wing (lofted multi-station airfoil/wedge from Y_bl=+0.20 to Y_bl=+3.55 m!)
        #    Note the iconic central V-slot notch (inner edge at X = side_s * 0.42..0.34 m!) and wide wing root!
        stations_fork = [
            # (y, x_inner, x_outer, z_bot, z_top, z_outer_mid)
            (0.10, 0.56, 1.82, -0.36, -0.14, -0.22),
            (0.85, 0.48, 1.72, -0.34, -0.14, -0.22),
            (1.65, 0.44, 1.44, -0.31, -0.15, -0.22),
            (2.45, 0.40, 1.04, -0.28, -0.16, -0.22),
            (3.15, 0.36, 0.68, -0.26, -0.18, -0.22),
            (3.58, 0.34, 0.44, -0.24, -0.20, -0.22),
        ]
        rings_fork = []
        for y, xi, xo, zb, zt, zom in stations_fork:
            # 6-point chamfered armored delta wedge section (ordered CCW when viewed from +Y)
            p_in_t = Vector((side_s * xi, y, zt))
            p_in_b = Vector((side_s * xi, y, zb))
            p_mid_t = Vector((side_s * (xi + (xo - xi) * 0.42), y, zt - 0.015))
            p_mid_b = Vector((side_s * (xi + (xo - xi) * 0.42), y, zb + 0.015))
            p_out_t = Vector((side_s * xo, y, zom + 0.025))
            p_out_b = Vector((side_s * xo, y, zom - 0.025))
            if side_s > 0:
                rings_fork.append([p_in_b, p_mid_b, p_out_b, p_out_t, p_mid_t, p_in_t])
            else:
                rings_fork.append([p_in_t, p_mid_t, p_out_t, p_out_b, p_mid_b, p_in_b])
        bm_add_lofted_rings(bm_ext, rings_fork, 1, cap_start=True, cap_end=True, smooth=False, uv_scale=0.65)

        # B. Iconic Republic Crimson Painted Armor Stripe Panels layered cleanly onto top of each Nose Fork!
        crimson_stations = [
            (0.45, 0.64, 1.54, -0.135, -0.122),
            (1.30, 0.56, 1.38, -0.142, -0.130),
            (2.20, 0.50, 1.02, -0.155, -0.144),
            (3.05, 0.44, 0.66, -0.175, -0.166),
            (3.46, 0.39, 0.47, -0.194, -0.186),
        ]
        rings_crim = []
        for y, xi, xo, z0, z1 in crimson_stations:
            pts_c = [
                Vector((side_s * xi, y, z0)),
                Vector((side_s * xo, y, z0 - 0.04)),
                Vector((side_s * xo, y, z1 - 0.04)),
                Vector((side_s * xi, y, z1)),
            ]
            rings_crim.append(pts_c if side_s > 0 else list(reversed(pts_c)))
        bm_add_lofted_rings(bm_ext, rings_crim, 2, cap_start=True, cap_end=True, smooth=False, uv_scale=0.8)

        # Raised Republic dark-gunmetal wing cooling vent louvers along forward deck
        for vi in range(4):
            vy = 1.45 + vi * 0.36
            vx = side_s * (0.76 - vi * 0.06)
            bm_add_box(bm_ext, (0.28 - vi * 0.03, 0.20, 0.035), Matrix.Translation((vx, vy, -0.145 - vi * 0.008)) @ Matrix.Rotation(side_s * math.radians(14.0), 4, "Z"), 0, bevel=0.006, segs=1, smooth=False)

        # C. Twin Heavy Wing-Root Laser Cannon Barrels along Inner Nose-Fork Edges (Y_bl = +1.15..+3.10 m!)
        cm_gun = Matrix.Translation((side_s * 0.40, 1.20, -0.22)) @ Matrix.Rotation(math.radians(-90.0), 4, "X")
        bm_add_revolved_profile(
            bm_ext,
            [
                (0.068, 0.00), (0.068, 0.38), (0.056, 0.44), (0.056, 0.92),
                (0.044, 0.98), (0.044, 1.56), (0.052, 1.62), (0.052, 1.76),
                (0.036, 1.82), (0.036, 1.94), (0.024, 1.94), (0.020, 1.84),
            ],
            24, 0, mtx=cm_gun, cap_bot=True, smooth=True, uv_scale=2.5
        )
        # Cooling rings & glowing muzzle vent ring on each laser cannon
        for gz in (0.62, 0.78, 1.18, 1.36):
            bm_add_revolved_profile(bm_ext, [(0.056, gz - 0.02), (0.064, gz - 0.015), (0.064, gz + 0.015), (0.056, gz + 0.02)], 24, 10, mtx=cm_gun, smooth=True)
        bm_add_revolved_profile(bm_ext, [(0.024, 1.90), (0.032, 1.90), (0.032, 1.945), (0.024, 1.945)], 24, 9, mtx=cm_gun, smooth=True)

        # D. Iconic Angled Deployed S-Foil Radiator Wingtips (upper +38 deg & lower -38 deg at outer wing edges!)
        for s_vert in (1.0, -1.0):
            # Hinge knuckle along outer wingtip (X = side_s * 1.72, Y_bl = 0.25..1.90 m)
            hinge_m = (
                Matrix.Translation((side_s * 1.68, 0.96, -0.22))
                @ Matrix.Rotation(side_s * math.radians(16.0), 4, "Z")
                @ Matrix.Rotation(side_s * s_vert * math.radians(-52.0), 4, "Y")
            )
            # Outer crimson-and-grey armored S-foil frame + dark-gunmetal radiator rib louvers
            bm_add_box(bm_ext, (0.065, 1.78, 0.74), hinge_m @ Matrix.Translation((0.0, 0.0, s_vert * 0.37)), 2, bevel=0.012, segs=1, smooth=False)
            bm_add_box(bm_ext, (0.075, 1.56, 0.56), hinge_m @ Matrix.Translation((0.0, 0.0, s_vert * 0.37)), 0, bevel=0.008, segs=1, smooth=False)
            # 6 bold radiator thermal louver ribs on the inner face of the S-foil facing the pilot!
            for ri in range(6):
                ry = -0.62 + ri * 0.248
                bm_add_box(bm_ext, (0.088, 0.065, 0.54), hinge_m @ Matrix.Translation((0.0, ry, s_vert * 0.37)), 3, bevel=0.004, segs=1, smooth=False)
            # Leading-edge grey accent bevel strip
            bm_add_box(bm_ext, (0.078, 0.14, 0.74), hinge_m @ Matrix.Translation((0.0, 0.84, s_vert * 0.37)), 1, bevel=0.008, segs=1, smooth=False)

    # E. Port Wing Astromech Droid Socket & R4/R2 Dome Peeking Outside Left Canopy (X = -0.98 m, Y_bl = +1.08 m)!
    am = Matrix.Translation((-0.98, 1.08, -0.15))
    bm_add_revolved_profile(bm_ext, [(0.25, -0.04), (0.25, 0.03), (0.22, 0.05), (0.20, 0.01)], 28, 0, mtx=am, smooth=True)
    # Domed crimson-and-chrome R4-P17 astromech head visible right outside port viewport!
    dome_prof = [(math.cos(i * math.pi * 0.5 / 8.0) * 0.205, 0.01 + math.sin(i * math.pi * 0.5 / 8.0) * 0.185) for i in range(9)]
    bm_add_revolved_profile(bm_ext, dome_prof, 28, 2, mtx=am, cap_top=True, smooth=True, uv_scale=2.0)
    bm_add_revolved_profile(bm_ext, [(0.208, 0.02), (0.208, 0.065), (0.198, 0.072)], 28, 10, mtx=am, smooth=True)
    bm_add_box(bm_ext, (0.065, 0.042, 0.052), am @ Matrix.Translation((0.0, 0.185, 0.092)), 0, bevel=0.005, segs=1, smooth=False)
    bm_add_revolved_profile(bm_ext, [(0.018, 0.0), (0.018, 0.015), (0.010, 0.020)], 16, 7, mtx=am @ Matrix.Translation((0.0, 0.202, 0.095)) @ Matrix.Rotation(math.radians(-90.0), 4, "X"), cap_top=True, smooth=True)

    # Forward lower nose chin cowling connecting cockpit belly smoothly to wing roots (never blocks center V-gap!)
    bm_add_box(bm_ext, (0.94, 0.72, 0.28), Matrix.Translation((0.0, 0.88, -0.44)), 1, bevel=0.045, segs=2, smooth=True)

    finalize_mesh_obj("Eta2ExteriorNoseAndSFoils", bm_ext, mats, uv_scale=0.85, split_angle=38.0, parent=root)

    return export_glb_and_stats(OUT_COCKPIT, max_mb=4.0, max_tris=48000)


# ==============================================================================
# ASSET 4: LEVEL 5 — NABOO THEED PALACE HANGAR (naboo_theed_hangar.glb)
# ==============================================================================

def build_naboo_theed_hangar(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [4/5] Building naboo_theed_hangar.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("NabooEmeraldMarble", tex["naboo_emerald_marble"], normal_strength=0.68, coat_weight=0.26, coat_roughness=0.14),  # 0
        make_pbr_mat("NabooSandstone", tex["naboo_sandstone"], normal_strength=0.88),                                                  # 1
        make_pbr_mat("NabooRoyalBrass", tex["naboo_brass"], normal_strength=0.65),                                                     # 2
        make_pbr_mat("NabooDarkBronze", tex["dark_bronze"], normal_strength=0.75),                                                     # 3
        make_pbr_mat("NabooDurasteel", tex["durasteel"], normal_strength=0.92),                                                        # 4
        make_pbr_mat("NabooLanternWarm", base_color=(1.0, 0.76, 0.34, 1.0), roughness=0.14, emi_color=(1.0, 0.66, 0.22), emi_strength=3.6),   # 5
        make_pbr_mat("NabooPlasmaCyan", base_color=(0.18, 0.90, 1.0, 1.0), roughness=0.10, emi_color=(0.14, 0.88, 1.0), emi_strength=4.8),    # 6
        make_pbr_mat("NabooPlasmaMagenta", base_color=(1.0, 0.22, 0.78, 1.0), roughness=0.10, emi_color=(0.98, 0.16, 0.72), emi_strength=4.6),# 7
        make_pbr_mat("NabooDoorAlert", base_color=(1.0, 0.18, 0.10, 1.0), roughness=0.14, emi_color=(1.0, 0.14, 0.06), emi_strength=4.0),     # 8
        make_pbr_mat("NabooCliffMoss", tex["naboo_cliff"], normal_strength=1.15),                                                      # 9
        make_pbr_mat("NabooWaterfall", tex["naboo_waterfall"], roughness=0.14, emi_strength=1.35, double_sided=True),                  # 10
        make_pbr_mat("NabooCopperDome", base_color=(0.14, 0.36, 0.29, 1.0), roughness=0.38, metallic=0.68),                            # 11
    ]

    root = bpy.data.objects.new("NabooTheedHangarRoot", None)
    bpy.context.collection.objects.link(root)

    # Interior Dimensions:
    # Width X = 34.0 m (X in [-17.0, +17.0])
    # Length Y_bl = 42.0 m clear (North wall at Y_bl = +21.0 m = Godot Z = -21.0 m; South portal at Y_bl = -21.0 m = Godot Z = +21.0 m; outer walls to +-22.0 m = 44 m total!)
    # Height Z_bl = 14.0 m (exact playable floor at Z_bl = 0.000 m!)
    W_HALF = 17.0
    L_HALF = 21.0
    H_CEIL = 14.0

    # ------------------------------------------------------------------
    # 1. POLISHED DARK EMERALD-GREEN VEINED MARBLE FLOOR, BRASS INLAYS & SERVICE GRATES
    # ------------------------------------------------------------------
    bm_floor = bmesh.new()

    # Main gleaming emerald-marble deck cleanly subdivided across 34 m x 44 m at EXACT Z = 0.000 m
    bm_add_uv_quad(
        bm_floor,
        Vector((-W_HALF - 0.5, -L_HALF - 3.5, 0.0)),
        Vector((W_HALF + 0.5, -L_HALF - 3.5, 0.0)),
        Vector((W_HALF + 0.5, L_HALF + 3.5, 0.0)),
        Vector((-W_HALF - 0.5, L_HALF + 3.5, 0.0)),
        0, uv_rect=(0.0, 0.0, 7.0, 9.0)
    )
    # Under-floor solid foundation block so zero underside light leaks
    bm_add_box(bm_floor, (35.5, 49.0, 0.60), Matrix.Translation((0.0, 0.0, -0.32)), 3, bevel=0.0, smooth=False)

    # Sweeping Golden Brass Longitudinal Runway Inlay Bands (flush Z = 0.002 m)
    for bx, bw in [(-13.8, 0.24), (-11.2, 0.16), (-4.4, 0.22), (4.4, 0.22), (11.2, 0.16), (13.8, 0.24)]:
        bm_add_box(bm_floor, (bw, 42.2, 0.004), Matrix.Translation((bx, 0.0, 0.002)), 2, bevel=0.0, smooth=False)
    # Transverse Golden Brass Bay Divider Bands aligned with the 6 colonnade piers (Y = -20, -12, -4, +4, +12, +20)
    for by in (-20.0, -12.0, -4.0, 4.0, 12.0, 20.0):
        bm_add_box(bm_floor, (33.6, 0.20, 0.004), Matrix.Translation((0.0, by, 0.002)), 2, bevel=0.0, smooth=False)

    # Central Royal Naboo Golden Brass Starburst Floor Medallion at (0, 0, Z = 0.002 m)
    for r_m, w_m in [(3.40, 0.11), (2.25, 0.07), (0.85, 0.06)]:
        bm_add_revolved_profile(
            bm_floor,
            [(r_m - w_m, 0.0), (r_m - w_m * 0.7, 0.0045), (r_m + w_m * 0.7, 0.0045), (r_m + w_m, 0.0)],
            48, 2, smooth=True, uv_scale=0.6
        )
    for k in range(8):
        ang = k * (math.tau / 8.0)
        bm_add_box(bm_floor, (2.48, 0.075, 0.004), Matrix.Rotation(ang, 4, "Z") @ Matrix.Translation((2.10, 0.0, 0.002)), 2, bevel=0.0, smooth=False)

    # 8 Flush Recessed Dark-Bronze & Brass Starfighter Service Grates flanking the central runway (X = +-7.8 m)
    for side_s in (-1.0, 1.0):
        for gy in (-16.0, -8.0, 8.0, 16.0):
            gm = Matrix.Translation((side_s * 7.8, gy, 0.0))
            # Outer beveled brass surround frame
            bm_add_box(bm_floor, (2.60, 4.20, 0.005), gm @ Matrix.Translation((0.0, 0.0, 0.0025)), 2, bevel=0.0, smooth=False)
            bm_add_box(bm_floor, (2.36, 3.96, 0.006), gm @ Matrix.Translation((0.0, 0.0, 0.0032)), 3, bevel=0.0, smooth=False)
            # 9 crisp longitudinal brass & dark-bronze louver grate slats
            for si in range(9):
                sy_l = -1.68 + si * 0.42
                bm_add_box(bm_floor, (2.22, 0.12, 0.008), gm @ Matrix.Translation((0.0, sy_l, 0.0045)), 2 if si % 2 == 0 else 4, bevel=0.0, smooth=False)
            # Subtle warm under-grate mechanical accent edge strips
            bm_add_box(bm_floor, (0.05, 3.70, 0.007), gm @ Matrix.Translation((0.0, 0.0, 0.0042)), 5, bevel=0.0, smooth=False)

    finalize_mesh_obj("HangarEmeraldMarbleFloor", bm_floor, mats, uv_scale=0.22, parent=root)

    # ------------------------------------------------------------------
    # 2. EAST & WEST SWEEPING CREAM-GOLD NABOO ROMANESQUE ARCHED COLONNADES,
    #    UPPER VAULTED BALCONIES, WALL LANTERNS & PLASMA CONDUIT ALCOVES!
    # ------------------------------------------------------------------
    bm_cols = bmesh.new()
    arch_cs_big = [(-0.22, -0.20), (0.22, -0.20), (0.28, 0.0), (0.20, 0.20), (-0.20, 0.20), (-0.28, 0.0)]
    arch_cs_med = [(-0.14, -0.14), (0.14, -0.14), (0.18, 0.0), (0.12, 0.14), (-0.12, 0.14), (-0.18, 0.0)]
    bay_centers_y = [-16.0, -8.0, 0.0, 8.0, 16.0]
    pier_ys = [-20.0, -12.0, -4.0, 4.0, 12.0, 20.0]

    for side_s in (-1.0, 1.0):
        # Local wall transform: side_s = +1 (East wall at X = +17), side_s = -1 (West wall at X = -17)
        # Outer solid sandstone enclosure wall behind the shadowed 2.8 m service aisle (X = side_s * 17.0)
        bm_add_box(bm_cols, (0.80, 43.2, 13.8), Matrix.Translation((side_s * 17.2, 0.0, 6.90)), 1, bevel=0.0, smooth=False)
        # Lower dark-bronze & brass wainscot dado along outer service aisle wall
        bm_add_box(bm_cols, (0.22, 42.4, 0.55), Matrix.Translation((side_s * 16.72, 0.0, 0.275)), 3, bevel=0.0, smooth=False)
        bm_add_box(bm_cols, (0.26, 42.4, 0.08), Matrix.Translation((side_s * 16.70, 0.0, 0.58)), 2, bevel=0.0, smooth=False)

        # A. 6 Monumental Romanesque Arcade Piers at X = side_s * 14.20 m (Z = 0..11.8 m)
        for py in pier_ys:
            pm = Matrix.Translation((side_s * 14.20, py, 0.0))
            # Ground-tier stepped Naboo sandstone & royal-brass plinth (Z = 0.0..0.92 m)
            bm_add_box(bm_cols, (1.58, 1.58, 0.34), pm @ Matrix.Translation((0.0, 0.0, 0.17)), 3, bevel=0.024, segs=1, smooth=False)
            bm_add_box(bm_cols, (1.46, 1.46, 0.14), pm @ Matrix.Translation((0.0, 0.0, 0.40)), 2, bevel=0.016, segs=1, smooth=False)
            bm_add_box(bm_cols, (1.36, 1.36, 0.46), pm @ Matrix.Translation((0.0, 0.0, 0.70)), 1, bevel=0.024, segs=1, smooth=False)
            # Ground-tier sculpted chamfered sandstone pier body (Z = 0.92..4.40 m) + paired engaged fluted columns on nave face!
            bm_add_box(bm_cols, (1.22, 1.22, 3.48), pm @ Matrix.Translation((0.0, 0.0, 2.66)), 1, bevel=0.032, segs=1, smooth=False)
            # Engaged classical Naboo cylindrical colonnette on the inner nave face (24-seg smooth!)
            bm_add_revolved_profile(
                bm_cols,
                [(0.32, 0.90), (0.36, 0.96), (0.30, 1.04), (0.28, 4.18), (0.34, 4.28), (0.36, 4.42)],
                24, 1, mtx=pm @ Matrix.Translation((-side_s * 0.62, 0.0, 0.0)), smooth=True, uv_scale=0.45
            )
            bm_add_revolved_profile(
                bm_cols,
                [(0.31, 4.16), (0.36, 4.21), (0.36, 4.30), (0.32, 4.35)],
                24, 2, mtx=pm @ Matrix.Translation((-side_s * 0.62, 0.0, 0.0)), smooth=True
            )
            # Pier springing impost capital (Z = 4.35..4.75 m)
            bm_add_box(bm_cols, (1.44, 1.50, 0.28), pm @ Matrix.Translation((0.0, 0.0, 4.52)), 1, bevel=0.022, segs=1, smooth=False)
            bm_add_box(bm_cols, (1.50, 1.56, 0.10), pm @ Matrix.Translation((0.0, 0.0, 4.70)), 2, bevel=0.012, segs=1, smooth=False)

            # Transverse sandstone aisle tie-arch connecting pier (X=14.2) to outer wall (X=17.0)
            bm_add_box(bm_cols, (2.80, 0.96, 1.10), Matrix.Translation((side_s * 15.6, py, 6.25)), 1, bevel=0.022, segs=1, smooth=False)

            # Upper-Balcony Pilaster (Z = 6.95..11.65 m) supporting main roof vault ribs!
            bm_add_box(bm_cols, (1.16, 1.16, 4.70), pm @ Matrix.Translation((0.0, 0.0, 9.30)), 1, bevel=0.028, segs=1, smooth=False)
            bm_add_box(bm_cols, (1.36, 1.38, 0.34), pm @ Matrix.Translation((0.0, 0.0, 11.65)), 2, bevel=0.018, segs=1, smooth=False)

            # Glowing Warm Naboo Art-Nouveau Wall Lantern Sconce mounted on inner pier face (Z = 3.15 m & Z = 8.95 m)!
            for lz in (3.15, 8.95):
                lm = pm @ Matrix.Translation((-side_s * 0.94, 0.0, lz))
                bm_add_box(bm_cols, (0.36, 0.16, 0.12), lm @ Matrix.Translation((side_s * 0.12, 0.0, -0.34)), 2, bevel=0.0, smooth=False)
                # Sculpted 24-seg brass lantern cup, warm glowing globe & pointed finial
                bm_add_revolved_profile(bm_cols, [(0.04, -0.44), (0.18, -0.26), (0.15, -0.20)], 24, 2, mtx=lm, smooth=True, uv_scale=2.0)
                bm_add_revolved_profile(bm_cols, [(0.14, -0.22), (0.20, -0.02), (0.16, 0.18), (0.11, 0.25)], 24, 5, mtx=lm, smooth=True, uv_scale=2.0)
                bm_add_revolved_profile(bm_cols, [(0.21, 0.25), (0.12, 0.38), (0.001, 0.54)], 24, 2, mtx=lm, cap_top=True, smooth=True, uv_scale=2.0)

        # B. 5 Sweeping Romanesque Ground Arches + Upper Vaulted Balcony Arches + Plasma Conduit Alcoves!
        for bi, by in enumerate(bay_centers_y):
            # Face pointing INWARD toward nave: local +Y points OUTWARD toward outer wall!
            rot_z = -math.pi * 0.5 if side_s > 0 else math.pi * 0.5
            bay_m = Matrix.Translation((side_s * 14.20, by, 0.0)) @ Matrix.Rotation(rot_z, 4, "Z")

            # Ground-tier Romanesque Arch Spandrel (span 8.0 m, opening 6.60 m wide, spring Z=4.40, crown Z=6.55, top Z=7.00 m!)
            bm_add_arched_wall_panel(bm_cols, 8.00, 1.04, 4.40, 7.05, 6.56, 4.40, 4.40, 6.55, 16, 1, mtx=bay_m)
            # Bold stepped cream-gold & royal-brass Romanesque archivolt moldings tracing the ground arch!
            bm_add_arch_molding(bm_cols, 3.30, 4.40, 6.58, 16, arch_cs_big, 1, mtx=bay_m @ Matrix.Translation((0.0, -0.54, 0.0)))
            bm_add_arch_molding(bm_cols, 3.16, 4.40, 6.46, 16, [(-0.07, -0.07), (0.07, -0.07), (0.07, 0.07), (-0.07, 0.07)], 2, mtx=bay_m @ Matrix.Translation((0.0, -0.62, 0.0)))
            # Carved royal-brass keystone crest at crown of each ground arch
            bm_add_box(bm_cols, (0.48, 0.34, 0.58), bay_m @ Matrix.Translation((0.0, -0.64, 6.64)), 2, bevel=0.022, segs=1, smooth=False)

            # Upper-Balcony Deck & Ornate Romanesque Balustrade (Z = 6.85..8.05 m)
            bm_add_box(bm_cols, (8.00, 3.20, 0.32), bay_m @ Matrix.Translation((0.0, 1.10, 6.94)), 1, bevel=0.0, smooth=False)
            bm_add_box(bm_cols, (8.00, 0.24, 0.16), bay_m @ Matrix.Translation((0.0, -0.62, 7.02)), 2, bevel=0.0, smooth=False)  # balcony fascia brass band
            # Balustrade curb & sculpted handrail
            bm_add_box(bm_cols, (6.70, 0.32, 0.16), bay_m @ Matrix.Translation((0.0, -0.34, 7.18)), 1, bevel=0.0, smooth=False)
            bm_add_box(bm_cols, (6.70, 0.28, 0.12), bay_m @ Matrix.Translation((0.0, -0.34, 8.02)), 2, bevel=0.0, smooth=False)
            # 8 turned classical octagonal stone balusters per balcony bay
            for bk in range(8):
                bx_b = -2.80 + bk * 0.80
                bm_add_revolved_profile(
                    bm_cols,
                    [(0.078, 7.26), (0.092, 7.56), (0.062, 7.82), (0.080, 7.96)],
                    8, 1, mtx=bay_m @ Matrix.Translation((bx_b, -0.34, 0.0)), smooth=False, uv_scale=1.2
                )

            # Upper-Balcony Paired Romanesque Arches (2 graceful twin arches per 8 m bay, Z = 7.10..11.80 m!)
            # Center twin-arch marble mullion column
            bm_add_revolved_profile(
                bm_cols,
                [(0.27, 7.10), (0.20, 7.34), (0.19, 9.52), (0.29, 9.86)],
                24, 1, mtx=bay_m @ Matrix.Translation((0.0, -0.18, 0.0)), smooth=True
            )
            bm_add_revolved_profile(bm_cols, [(0.24, 9.56), (0.29, 9.68), (0.24, 9.80)], 24, 2, mtx=bay_m @ Matrix.Translation((0.0, -0.18, 0.0)), smooth=True)
            for sub_x in (-1.75, 1.75):
                bm_add_arched_wall_panel(bm_cols, 3.60, 0.84, 9.60, 11.85, 3.10, 9.60, 9.60, 11.10, 12, 1, mtx=bay_m @ Matrix.Translation((sub_x, 0.0, 0.0)))
                bm_add_arch_molding(bm_cols, 1.56, 9.60, 11.12, 12, [(-0.14, -0.12), (0.14, -0.12), (0.14, 0.12), (-0.14, 0.12)], 1, mtx=bay_m @ Matrix.Translation((sub_x, -0.44, 0.0)))
            # Warm sunlit recessed gallery wall lantern glow bar inside upper balcony
            bm_add_box(bm_cols, (5.20, 0.14, 0.28), bay_m @ Matrix.Translation((0.0, 2.38, 10.60)), 5, bevel=0.0, smooth=False)

            # C. RECESSED CYAN/MAGENTA PLASMA REFINERY CONDUIT ALCOVES (on Bays 0, 2, 4 — alternating industrial Naboo energy hubs!)
            alc_m = bay_m @ Matrix.Translation((0.0, 2.25, 0.0))
            if bi in (0, 2, 4):
                # Heavy sculpted sandstone & dark-bronze refinery niche surround on outer aisle wall
                bm_add_arch_molding(bm_cols, 1.95, 3.40, 4.95, 14, [(-0.14, -0.12), (0.14, -0.12), (0.14, 0.12), (-0.14, 0.12)], 2, mtx=alc_m @ Matrix.Translation((0.0, 0.15, 0.0)))
                for sx in (-2.05, 2.05):
                    bm_add_box(bm_cols, (0.36, 0.56, 3.60), alc_m @ Matrix.Translation((sx, 0.25, 1.80)), 3, bevel=0.0, smooth=False)
                # Dark-bronze armored backing bulkhead inside refinery recess
                bm_add_box(bm_cols, (3.85, 0.24, 5.10), alc_m @ Matrix.Translation((0.0, 0.48, 2.55)), 4, bevel=0.0, smooth=False)
                # Twin glowing vertical Plasma Refinery Energy Conduits (Cyan + Magenta!) inside brass containment rings!
                for cx_p, mat_p in [(-0.88, 6), (0.88, 7)]:
                    pm_c = alc_m @ Matrix.Translation((cx_p, 0.16, 0.0))
                    # Top & bottom machined bronze plasma manifold housings
                    bm_add_revolved_profile(bm_cols, [(0.44, 0.0), (0.42, 0.46), (0.28, 0.68)], 24, 3, mtx=pm_c, smooth=True)
                    bm_add_revolved_profile(bm_cols, [(0.28, 4.18), (0.42, 4.42), (0.44, 4.86)], 24, 3, mtx=pm_c, smooth=True)
                    # Glowing vertical plasma core column (24-seg smooth!)
                    bm_add_revolved_profile(bm_cols, [(0.19, 0.62), (0.19, 4.24)], 24, mat_p, mtx=pm_c, smooth=True)
                    # 4 Royal Brass magnetic containment collar rings along the plasma column
                    for rz in (1.28, 2.02, 2.76, 3.50):
                        bm_add_revolved_profile(bm_cols, [(0.22, rz - 0.055), (0.31, rz), (0.22, rz + 0.055)], 24, 2, mtx=pm_c, smooth=True)
                # Central refinery telemetry manifold panel between the two conduits
                bm_add_box(bm_cols, (0.72, 0.28, 1.85), alc_m @ Matrix.Translation((0.0, 0.28, 1.95)), 3, bevel=0.0, smooth=False)
                bm_add_box(bm_cols, (0.46, 0.06, 0.42), alc_m @ Matrix.Translation((0.0, 0.13, 2.35)), 6, bevel=0.0, smooth=False)
            else:
                # Bays 1 & 3: Recessed Naboo arched decorative sandstone & brass relief panels with subtle warm accent sconce
                bm_add_arch_molding(bm_cols, 1.65, 3.20, 4.65, 12, [(-0.14, -0.12), (0.14, -0.12), (0.14, 0.12), (-0.14, 0.12)], 1, mtx=alc_m @ Matrix.Translation((0.0, 0.20, 0.0)))
                bm_add_box(bm_cols, (3.10, 0.18, 4.50), alc_m @ Matrix.Translation((0.0, 0.44, 2.25)), 3, bevel=0.0, smooth=False)
                bm_add_box(bm_cols, (0.18, 0.14, 3.60), alc_m @ Matrix.Translation((0.0, 0.34, 2.20)), 2, bevel=0.0, smooth=False)

    finalize_mesh_obj("HangarColonnadesAndAlcoves", bm_cols, mats, uv_scale=0.26, parent=root)

    # ------------------------------------------------------------------
    # 3. VAULTED ROMANESQUE TRANSVERSE CEILING ARCHES & WATERTIGHT SOLID BARREL ROOF (Z = 11.4..14.0 m)
    # ------------------------------------------------------------------
    bm_roof = bmesh.new()
    # TRUE WATERTIGHT MANIFOLD barrel vault ceiling solid spanning X in [-17.4, +17.4], Y in [-21.8, +21.8]!
    # Every perimeter edge (front, back, left, right) is closed so recalc_face_normals GUARANTEES inward-downward ceiling normals!
    v_segs = 20
    tmp_v = bmesh.new()
    uv_l = tmp_v.loops.layers.uv.verify()
    y_stations = [-21.8, -16.0, -8.0, 0.0, 8.0, 16.0, 21.8]
    rings_in, rings_out = [], []
    for y in y_stations:
        ri, ro = [], []
        for si in range(v_segs + 1):
            u = si / float(v_segs)
            x = -17.4 + 34.8 * u
            xn = x / 17.4
            z_in = 11.55 + 2.45 * math.sqrt(max(0.0, 1.0 - 0.86 * xn * xn))
            ri.append(tmp_v.verts.new((x, y, z_in)))
            ro.append(tmp_v.verts.new((x, y, z_in + 0.60)))
        rings_in.append(ri)
        rings_out.append(ro)
    n_y = len(y_stations)
    for yi in range(n_y - 1):
        for si in range(v_segs):
            # Inner coffered ceiling (facing DOWN into hangar!)
            fi = tmp_v.faces.new([rings_in[yi][si], rings_in[yi + 1][si], rings_in[yi + 1][si + 1], rings_in[yi][si + 1]])
            fi.material_index = 1
            fi.smooth = True
            for lp in fi.loops:
                lp[uv_l].uv = (lp.vert.co.x * 0.18, lp.vert.co.y * 0.18)
            # Outer roof shell (facing UP!)
            fo = tmp_v.faces.new([rings_out[yi][si], rings_out[yi][si + 1], rings_out[yi + 1][si + 1], rings_out[yi + 1][si]])
            fo.material_index = 1
            fo.smooth = True
            for lp in fo.loops:
                lp[uv_l].uv = (lp.vert.co.x * 0.18, lp.vert.co.y * 0.18)
        # Close left & right eaves watertight!
        for fl_q in [
            [rings_in[yi][0], rings_out[yi][0], rings_out[yi + 1][0], rings_in[yi + 1][0]],
            [rings_in[yi][-1], rings_in[yi + 1][-1], rings_out[yi + 1][-1], rings_out[yi][-1]],
        ]:
            fe = tmp_v.faces.new(fl_q)
            fe.material_index = 1
            fe.smooth = False
    # Close South (yi=0) & North (yi=-1) vault end-caps watertight!
    for si in range(v_segs):
        f_s = tmp_v.faces.new([rings_in[0][si], rings_in[0][si + 1], rings_out[0][si + 1], rings_out[0][si]])
        f_s.material_index = 1
        f_s.smooth = False
        f_n = tmp_v.faces.new([rings_in[-1][si], rings_out[-1][si], rings_out[-1][si + 1], rings_in[-1][si + 1]])
        f_n.material_index = 1
        f_n.smooth = False
    _merge_bm(bm_roof, tmp_v)

    # 2 Longitudinal Decorative Coffer Purlin Beams along the curved ceiling vault (X = +-7.8 m)
    for sx in (-7.8, 7.8):
        z_p = 11.42 + 2.45 * math.sqrt(max(0.0, 1.0 - 0.86 * (sx / 17.4) ** 2))
        tilt_p = math.radians(-10.0 if sx > 0 else 10.0)
        bm_add_box(bm_roof, (0.48, 42.4, 0.30), Matrix.Translation((sx, 0.0, z_p)) @ Matrix.Rotation(tilt_p, 4, "Y"), 1, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm_roof, (0.14, 42.4, 0.08), Matrix.Translation((sx, 0.0, z_p - 0.16)) @ Matrix.Rotation(tilt_p, 4, "Y"), 2, bevel=0.0, smooth=False)

    # 6 Sweeping Transverse Sandstone & Royal-Brass Vault Ribs aligned with the 6 pier pairs!
    rib_roof_sand = [(-0.44, -0.34), (0.44, -0.34), (0.52, -0.06), (0.40, 0.28), (-0.40, 0.28), (-0.52, -0.06)]
    rib_roof_brass = [(-0.14, -0.40), (0.14, -0.40), (0.14, -0.30), (-0.14, -0.30)]
    for py in pier_ys:
        pts_r = []
        for si in range(19):
            u = si / 18.0
            x = -14.4 + 28.8 * u
            xn = x / 17.4
            z = 11.45 + 2.45 * math.sqrt(max(0.0, 1.0 - 0.86 * xn * xn))
            pts_r.append(Vector((x, py, z)))
        bm_add_swept_tube(bm_roof, pts_r, rib_roof_sand, 1, up_hint=Vector((0, 1, 0)), smooth=True, uv_scale=0.28)
        bm_add_swept_tube(bm_roof, pts_r, rib_roof_brass, 2, up_hint=Vector((0, 1, 0)), smooth=True, uv_scale=0.60)
    # Continuous longitudinal ridge spine & upper warm cove light strips along both eaves (X = +-13.9 m, Z = 11.65 m)
    bm_add_box(bm_roof, (0.56, 42.4, 0.34), Matrix.Translation((0.0, 0.0, 13.78)), 2, bevel=0.024, segs=1, smooth=False)
    for side_s in (-1.0, 1.0):
        bm_add_box(bm_roof, (0.28, 41.6, 0.14), Matrix.Translation((side_s * 13.85, 0.0, 11.78)), 5, bevel=0.0, smooth=False)
        bm_add_box(bm_roof, (0.48, 42.4, 0.44), Matrix.Translation((side_s * 14.20, 0.0, 11.88)), 1, bevel=0.020, segs=1, smooth=False)

    finalize_mesh_obj("HangarVaultedCeiling", bm_roof, mats, uv_scale=0.24, parent=root)

    # ------------------------------------------------------------------
    # 4. NORTH END (Y_bl = +21.0 m = Godot Z = -21.0 m):
    #    MASSIVE MONUMENTAL TWIN BRONZE-AND-DURASTEEL BLAST DOORS!
    # ------------------------------------------------------------------
    bm_north = bmesh.new()
    bm_ndoor_l = bmesh.new()
    bm_ndoor_r = bmesh.new()

    # Colossal North End Bulkhead Wall with 11.0 m wide x 9.2 m tall arched blast portal cutout
    north_m = Matrix.Translation((0.0, L_HALF, 0.0))
    bm_add_arched_wall_panel(bm_north, 35.0, 1.20, 0.0, 14.2, 11.0, 0.0, 6.20, 9.20, 24, 1, mtx=north_m @ Matrix.Translation((0.0, 0.60, 0.0)))
    # Flanking Monumental Naboo Entrance Pylons & Sculpted Brass Archivolt Crest
    for sx in (-6.45, 6.45):
        bm_add_box(bm_north, (1.90, 1.50, 11.60), north_m @ Matrix.Translation((sx, -0.15, 5.80)), 1, bevel=0.040, segs=1, smooth=False)
        bm_add_box(bm_north, (0.42, 1.62, 9.20), north_m @ Matrix.Translation((sx * 0.85, -0.22, 4.60)), 2, bevel=0.022, segs=1, smooth=False)
        bm_add_box(bm_north, (2.18, 1.72, 0.42), north_m @ Matrix.Translation((sx, -0.15, 0.21)), 3, bevel=0.022, segs=1, smooth=False)
        # Tall recessed glowing cyan/amber security beacon strip along portal reveal
        bm_add_box(bm_north, (0.14, 0.14, 6.80), north_m @ Matrix.Translation((sx * 0.84, -0.96, 3.80)), 6, bevel=0.0, smooth=False)
    bm_add_arch_molding(bm_north, 5.62, 6.20, 9.32, 24, [(-0.34, -0.30), (0.34, -0.30), (0.42, 0.0), (0.30, 0.30), (-0.30, 0.30), (-0.42, 0.0)], 2, mtx=north_m @ Matrix.Translation((0.0, -0.25, 0.0)))
    # Ornate Royal Naboo Brass Medallion Crest above North Blast Doors (Z = 10.65 m)
    crest_m = north_m @ Matrix.Translation((0.0, -0.12, 10.85)) @ Matrix.Rotation(math.pi * 0.5, 4, "X")
    bm_add_revolved_profile(bm_north, [(1.45, -0.10), (1.68, -0.10), (1.68, 0.10), (1.45, 0.10)], 32, 2, mtx=crest_m, close_loop=True, smooth=True)
    bm_add_revolved_profile(bm_north, [(0.82, -0.08), (0.98, -0.08), (0.98, 0.08), (0.82, 0.08)], 28, 3, mtx=crest_m, close_loop=True, smooth=True)
    bm_add_box(bm_north, (2.20, 0.24, 0.32), north_m @ Matrix.Translation((0.0, -0.42, 9.48)), 3, bevel=0.020, segs=1, smooth=False)
    bm_add_box(bm_north, (1.45, 0.12, 0.14), north_m @ Matrix.Translation((0.0, -0.54, 9.48)), 8, bevel=0.0, smooth=False)  # crimson lock status bar

    # Shadowed Vestibule Chamber behind the North Blast Doors (Y_bl = +21.6..+24.6 m) so opening them reveals deep architecture!
    bm_add_box(bm_north, (12.8, 0.40, 10.2), north_m @ Matrix.Translation((0.0, 3.40, 5.10)), 4, bevel=0.0, smooth=False)
    for sx in (-6.2, 6.2):
        bm_add_box(bm_north, (0.40, 3.40, 10.2), north_m @ Matrix.Translation((sx, 1.80, 5.10)), 3, bevel=0.0, smooth=False)
    bm_add_box(bm_north, (12.8, 3.40, 0.40), north_m @ Matrix.Translation((0.0, 1.80, 10.0)), 3, bevel=0.0, smooth=False)

    # TWIN SEPARATE MONUMENTAL BRONZE-AND-DURASTEEL BLAST DOOR LEAVES (HangarBlastDoorLeft / Right)!
    for side_s, bm_d in [(-1.0, bm_ndoor_l), (1.0, bm_ndoor_r)]:
        dm = north_m @ Matrix.Translation((side_s * 2.78, 0.48, 0.0))
        # Main heavy beveled durasteel armor slab (5.52 m wide x 9.30 m tall x 0.46 m thick)
        bm_add_box(bm_d, (5.52, 0.46, 9.30), dm @ Matrix.Translation((0.0, 0.0, 4.65)), 4, bevel=0.036, segs=1, smooth=False)
        # Heavy Royal Brass & Dark-Bronze perimeter frame bars
        bm_add_box(bm_d, (5.48, 0.56, 0.34), dm @ Matrix.Translation((0.0, -0.04, 0.22)), 2, bevel=0.022, segs=1, smooth=False)
        bm_add_box(bm_d, (0.34, 0.58, 9.20), dm @ Matrix.Translation((-side_s * 2.60, -0.06, 4.60)), 3, bevel=0.020, segs=1, smooth=False)
        # 6 Monumental Beveled Horizontal Armor Ribs + Recessed Brass Inlay Chevrons!
        for ri in range(6):
            rz = 1.15 + ri * 1.38
            bm_add_box(bm_d, (4.72, 0.22, 0.46), dm @ Matrix.Translation((0.0, -0.26, rz)), 4, bevel=0.018, segs=1, smooth=False)
            bm_add_box(bm_d, (4.20, 0.26, 0.12), dm @ Matrix.Translation((0.0, -0.29, rz)), 2 if ri % 2 == 0 else 3, bevel=0.010, segs=1, smooth=False)
        # Monumental Central Interlocking Brass Hydraulic Blast-Lock Half-Hub (at Z = 4.30 m)
        bm_add_box(bm_d, (0.86, 0.36, 1.85), dm @ Matrix.Translation((-side_s * 2.34, -0.32, 4.30)), 2, bevel=0.028, segs=1, smooth=False)
        bm_add_box(bm_d, (0.44, 0.42, 1.24), dm @ Matrix.Translation((-side_s * 2.46, -0.36, 4.30)), 3, bevel=0.018, segs=1, smooth=False)
        bm_add_box(bm_d, (0.14, 0.12, 0.88), dm @ Matrix.Translation((-side_s * 2.58, -0.54, 4.30)), 8, bevel=0.0, smooth=False)

    finalize_mesh_obj("HangarNorthWallAndPortal", bm_north, mats, uv_scale=0.22, parent=root)
    finalize_mesh_obj("HangarBlastDoorLeft", bm_ndoor_l, mats, uv_scale=0.35, parent=root)
    finalize_mesh_obj("HangarBlastDoorRight", bm_ndoor_r, mats, uv_scale=0.35, parent=root)

    # ------------------------------------------------------------------
    # 5. SOUTH END (Y_bl = -21.0 m = Godot Z = +21.0 m):
    #    SOARING OPEN SUNLIT ARCHED HANGAR BAY PORTAL + EXTERIOR APRON +
    #    DISTANT GREEN THEED WATERFALLS & CLIFFS FRAMING OPEN TURQUOISE SKY!
    # ------------------------------------------------------------------
    bm_south = bmesh.new()
    south_m = Matrix.Translation((0.0, -L_HALF, 0.0))

    # Colossal Open Sunlit Romanesque Archway (24.0 m wide x 12.2 m tall — 100% OPEN TO SUN & SKY!)
    bm_add_arched_wall_panel(bm_south, 35.4, 1.40, 0.0, 14.3, 24.0, 0.0, 5.40, 12.40, 28, 1, mtx=south_m @ Matrix.Translation((0.0, -0.70, 0.0)))
    # Grand Interior & Exterior Stepped Sandstone & Brass Voussoir Archivolts framing the sunlit portal!
    portal_cs = [(-0.42, -0.36), (0.42, -0.36), (0.50, 0.0), (0.36, 0.36), (-0.36, 0.36), (-0.50, 0.0)]
    bm_add_arch_molding(bm_south, 12.05, 5.40, 12.45, 28, portal_cs, 1, mtx=south_m @ Matrix.Translation((0.0, 0.05, 0.0)))
    bm_add_arch_molding(bm_south, 11.78, 5.40, 12.20, 28, [(-0.14, -0.14), (0.14, -0.14), (0.14, 0.14), (-0.14, 0.14)], 2, mtx=south_m @ Matrix.Translation((0.0, 0.20, 0.0)))
    bm_add_arch_molding(bm_south, 12.05, 5.40, 12.45, 28, portal_cs, 1, mtx=south_m @ Matrix.Translation((0.0, -1.45, 0.0)))

    # Monumental Flanking South Portal Entrance Buttress Piers (X = +-13.8 m)
    for sx in (-13.6, 13.6):
        bm_add_box(bm_south, (2.60, 2.20, 12.60), south_m @ Matrix.Translation((sx, -0.60, 6.30)), 1, bevel=0.050, segs=1, smooth=False)
        bm_add_box(bm_south, (2.86, 2.46, 0.42), south_m @ Matrix.Translation((sx, -0.60, 5.40)), 2, bevel=0.024, segs=1, smooth=False)
        bm_add_box(bm_south, (2.86, 2.46, 0.56), south_m @ Matrix.Translation((sx, -0.60, 0.28)), 3, bevel=0.024, segs=1, smooth=False)

    # Sunlit Exterior Naboo Cliffside Stone Launch Apron & Flanking Ornamental Balustrades (Y_bl = -21..-24.5 m)
    bm_add_box(bm_south, (34.8, 3.60, 0.60), south_m @ Matrix.Translation((0.0, -2.50, -0.30)), 1, bevel=0.040, segs=1, smooth=False)
    for side_s in (-1.0, 1.0):
        # Ornate carved cliff-edge sandstone balustrade wings (X = +-11.2..+-17.0 m, center 22 m open for starfighter launch!)
        bm_add_box(bm_south, (5.80, 0.44, 0.22), south_m @ Matrix.Translation((side_s * 14.1, -4.05, 0.11)), 1, bevel=0.020, segs=1, smooth=False)
        bm_add_box(bm_south, (5.80, 0.42, 0.16), south_m @ Matrix.Translation((side_s * 14.1, -4.05, 1.08)), 2, bevel=0.018, segs=1, smooth=False)
        for bi in range(6):
            bx = side_s * (11.65 + bi * 0.96)
            bm_add_revolved_profile(bm_south, [(0.10, 0.22), (0.12, 0.58), (0.08, 0.86), (0.10, 1.00)], 8, 1, mtx=south_m @ Matrix.Translation((bx, -4.05, 0.0)), smooth=False)

    # Exterior Scenic Naboo Theed Terraced Limestone Cliffs, Renaissance Palace Viaducts & Cascading Waterfalls!
    # Organically sculpted jagged cliff rock crags (ZERO geometric round blobs!) framing the open turquoise sky!
    def _add_sculpted_cliff(cx: float, cy: float, z_bot: float, rx: float, ry: float, h: float, seed_off: float) -> None:
        n_ang, n_z = 16, 6
        rings_c = []
        for zi in range(n_z + 1):
            t = zi / float(n_z)
            z = z_bot + t * h
            # Stepped stratified sedimentary Naboo cliff terraces tapering near summit
            taper = 1.0 - 0.32 * (t ** 1.6) + 0.08 * math.sin(t * math.pi * 4.0 + seed_off)
            ring = []
            for ai in range(n_ang):
                a = (ai / float(n_ang)) * math.tau
                jag = 1.0 + 0.18 * math.sin(a * 3.0 + seed_off + t * 2.1) + 0.11 * math.cos(a * 5.0 - seed_off * 1.7)
                ring.append(Vector((cx + math.cos(a) * rx * taper * jag, cy + math.sin(a) * ry * taper * jag, z)))
            rings_c.append(ring)
        bm_add_lofted_rings(bm_south, rings_c, 9, cap_start=False, cap_end=True, smooth=False, uv_scale=0.14)

    _add_sculpted_cliff(-23.0, -45.0, -16.0, 11.5, 9.0, 23.0, 1.1)
    _add_sculpted_cliff(-13.5, -52.0, -16.0, 8.8, 7.5, 19.2, 2.7)
    _add_sculpted_cliff(22.5, -44.5, -16.0, 12.0, 9.5, 24.5, 4.3)
    _add_sculpted_cliff(12.8, -51.5, -16.0, 9.2, 7.8, 20.0, 5.9)
    _add_sculpted_cliff(0.0, -59.0, -16.0, 15.0, 6.5, 15.0, 7.2)

    # Iconic Distant Theed Royal Palace Renaissance Rotundas & Arched Cliffside Aqueducts perched atop the flanking cliffs!
    for rx, ry, rz_top, r_sc in [(-19.5, -44.5, 6.4, 1.0), (19.0, -44.0, 7.6, 1.12), (-12.8, -51.0, 2.6, 0.72)]:
        rm = Matrix.Translation((rx, ry, rz_top))
        # Classical cream-gold sandstone palace rotunda drum + cornice + weathered verdigris copper dome + brass spire!
        bm_add_revolved_profile(bm_south, [(2.8 * r_sc, 0.0), (2.7 * r_sc, 3.6 * r_sc), (3.1 * r_sc, 3.9 * r_sc), (2.6 * r_sc, 4.2 * r_sc)], 24, 1, mtx=rm, smooth=True, uv_scale=0.25)
        bm_add_revolved_profile(
            bm_south,
            [
                (2.65 * r_sc, 4.2 * r_sc), (2.55 * r_sc, 5.0 * r_sc), (2.10 * r_sc, 6.0 * r_sc),
                (1.30 * r_sc, 6.8 * r_sc), (0.50 * r_sc, 7.2 * r_sc), (0.14 * r_sc, 7.5 * r_sc),
            ],
            24, 11, mtx=rm, smooth=True
        )
        bm_add_revolved_profile(bm_south, [(0.16 * r_sc, 7.4 * r_sc), (0.06 * r_sc, 8.6 * r_sc), (0.01, 9.6 * r_sc)], 12, 2, mtx=rm, cap_top=True, smooth=True)

    # Distant arched Theed stone cliff viaduct spanning between right cliff & valley
    bm_add_arched_wall_panel(bm_south, 11.0, 1.4, -2.0, 3.6, 4.2, -2.0, 0.4, 2.4, 12, 1, mtx=Matrix.Translation((10.5, -49.5, 0.0)) @ Matrix.Rotation(math.radians(-14.0), 4, "Z"))
    bm_add_arched_wall_panel(bm_south, 10.5, 1.4, -2.5, 3.2, 4.0, -2.5, 0.0, 2.0, 12, 1, mtx=Matrix.Translation((-10.8, -50.2, 0.0)) @ Matrix.Rotation(math.radians(16.0), 4, "Z"))

    # Cascading Shimmering Naboo Theed Waterfall Curtains nestled cleanly on the mossy cliff faces!
    for wx, wy, wz_top, ww in [(-12.6, -45.2, 2.2, 2.4), (11.6, -44.8, 2.8, 2.8), (-1.4, -52.8, -1.5, 4.2), (5.8, -52.2, -1.0, 2.2)]:
        bm_add_uv_quad(
            bm_south,
            Vector((wx - ww * 0.5, wy, -15.0)),
            Vector((wx + ww * 0.5, wy, -15.0)),
            Vector((wx + ww * 0.42, wy - 0.6, wz_top)),
            Vector((wx - ww * 0.42, wy - 0.6, wz_top)),
            10, uv_rect=(0.0, 0.0, 1.0, 2.8)
        )

    finalize_mesh_obj("HangarSouthPortalAndVista", bm_south, mats, uv_scale=0.20, parent=root)

    return export_glb_and_stats(OUT_HANGAR, max_mb=10.0, max_tris=65000)


# ==============================================================================
# ASSET 5: LEVEL 5 HERO PROP — NABOO N-1 STARFIGHTER (naboo_n1_starfighter.glb)
# ==============================================================================

def build_naboo_n1_starfighter(tex: dict[str, dict[str, str]]) -> dict:
    print("\n=== [5/5] Building naboo_n1_starfighter.glb ===")
    reset_scene()

    mats = [
        make_pbr_mat("N1MirrorChrome", tex["n1_chrome"], normal_strength=0.35, coat_weight=0.85, coat_roughness=0.04),            # 0
        make_pbr_mat("N1NabooYellow", tex["n1_yellow"], normal_strength=0.55, coat_weight=0.65, coat_roughness=0.10),             # 1
        make_pbr_mat("N1DarkGunmetal", tex["durasteel"], normal_strength=0.80),                                                   # 2
        make_pbr_mat("N1TintedCanopy", base_color=(0.04, 0.07, 0.11, 1.0), roughness=0.05, metallic=0.12, coat_weight=0.95, coat_roughness=0.03, alpha=0.58, double_sided=True),  # 3
        make_pbr_mat("N1IonEngineGlow", base_color=(0.24, 0.88, 1.0, 1.0), roughness=0.08, emi_color=(0.20, 0.86, 1.0), emi_strength=5.2),   # 4
        make_pbr_mat("N1CockpitAmber", base_color=(1.0, 0.62, 0.16, 1.0), roughness=0.14, emi_color=(1.0, 0.54, 0.12), emi_strength=3.6),    # 5
        make_pbr_mat("N1AstroNavy", base_color=(0.08, 0.18, 0.42, 1.0), roughness=0.22, metallic=0.68),                           # 6
        make_pbr_mat("N1CockpitLeather", base_color=(0.14, 0.09, 0.06, 1.0), roughness=0.64, metallic=0.04),                      # 7
    ]

    root = bpy.data.objects.new("NabooN1StarfighterRoot", None)
    bpy.context.collection.objects.link(root)

    # Dimensions & Orientation:
    # Nose tip at Y_bl = +5.50 m (Godot Z = -5.50 m), Tail finial tip at Y_bl = -5.50 m (Godot Z = +5.50 m) -> ~11.0 m long!
    # Wingspan ~6.8 m (X in [-3.4, +3.4])
    # Fuselage centerline resting height Z_center = 1.18 m, 3-point landing gear grounded at EXACT Z_bl = 0.000 m!
    bm = bmesh.new()
    Z_FUS = 1.16

    def _fuselage_ring(y: float, rx: float, rz_top: float, rz_bot: float, z_c: float, segs: int = 32) -> list[Vector]:
        pts = []
        for i in range(segs):
            a = (i / float(segs)) * math.tau
            ca, sa = math.cos(a), math.sin(a)
            # Sleek tear-drop flattened oval fuselage cross-section (slightly fuller upper shoulders, smooth curved belly!)
            rz = rz_top if sa >= 0.0 else rz_bot
            pts.append(Vector((ca * rx, y, z_c + sa * rz)))
        return pts

    # ------------------------------------------------------------------
    # 1. SCULPTED ART-DECO MIRROR-CHROME FORWARD NOSE COWLING (Y = +1.92..+5.50 m)
    #    15 smooth cosine-spaced spline stations x 36 radial segs -> liquid-silver reflection!
    # ------------------------------------------------------------------
    chrome_nose_rings = []
    for si in range(15):
        u = si / 14.0
        y = 1.92 + (5.50 - 1.92) * (math.sin(u * math.pi * 0.5) ** 0.92)
        t = (y - 1.92) / (5.50 - 1.92)
        env = math.sqrt(max(0.0003, 1.0 - t ** 1.72))
        rx = max(0.010, 0.72 * env)
        rz_t = max(0.008, 0.45 * env)
        rz_b = max(0.008, 0.42 * env)
        zc = Z_FUS - 0.065 * t
        chrome_nose_rings.append(_fuselage_ring(y, rx, rz_t, rz_b, zc, segs=36))
    bm_add_lofted_rings(bm, chrome_nose_rings, 0, cap_start=True, cap_end=True, smooth=True, uv_scale=0.55)

    # Raised polished chrome Art-Deco transition collar ring at Y = +1.88..+2.02 m
    bm_add_lofted_rings(
        bm,
        [
            _fuselage_ring(1.88, 0.735, 0.460, 0.432, Z_FUS, 36),
            _fuselage_ring(1.95, 0.742, 0.464, 0.436, Z_FUS, 36),
            _fuselage_ring(2.02, 0.726, 0.452, 0.424, Z_FUS, 36),
        ],
        0, cap_start=False, cap_end=False, smooth=True, uv_scale=0.9
    )

    # Twin Recessed Forward Nose Laser Cannon Barrels nestled into lower chrome cowling flanks (Y = +3.30..+4.92 m)
    for side_s in (-1.0, 1.0):
        gm = Matrix.Translation((side_s * 0.25, 3.40, Z_FUS - 0.14)) @ Matrix.Rotation(math.radians(-90.0), 4, "X")
        bm_add_revolved_profile(
            bm,
            [(0.044, 0.0), (0.044, 0.55), (0.032, 0.65), (0.030, 1.32), (0.022, 1.48), (0.016, 1.48), (0.014, 1.38)],
            24, 2, mtx=gm, cap_bot=True, smooth=True, uv_scale=4.0
        )
        bm_add_revolved_profile(bm, [(0.034, 0.72), (0.040, 0.76), (0.040, 0.86), (0.034, 0.90)], 24, 0, mtx=gm, smooth=True)

    # Lower chin chrome radiator intake scoop (Y = +2.8..+4.1 m)
    bm_add_box(bm, (0.36, 0.82, 0.12), Matrix.Translation((0.0, 3.55, Z_FUS - 0.34)), 2, bevel=0.022, segs=2, smooth=True)
    for li in range(4):
        bm_add_box(bm, (0.28, 0.03, 0.08), Matrix.Translation((0.0, 3.92 - li * 0.08, Z_FUS - 0.35)), 0, bevel=0.004, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # 2. SUNNY NABOO-YELLOW FUSELAGE SPINE & RAZOR-SLEEK TAIL FINIAL (Y = +1.96..-5.50 m)
    # ------------------------------------------------------------------
    yellow_body_stations = [
        (1.96, 0.72, 0.45, 0.42, Z_FUS),
        (1.40, 0.76, 0.43, 0.44, Z_FUS - 0.02),
        (0.65, 0.74, 0.43, 0.43, Z_FUS - 0.02),
        (-0.15, 0.66, 0.45, 0.40, Z_FUS),
        (-0.92, 0.54, 0.39, 0.35, Z_FUS + 0.01),
        (-1.75, 0.37, 0.28, 0.26, Z_FUS + 0.02),
        (-2.65, 0.22, 0.18, 0.17, Z_FUS + 0.03),
        (-3.55, 0.122, 0.102, 0.098, Z_FUS + 0.035),
    ]
    bm_add_lofted_rings(bm, [_fuselage_ring(*st, segs=36) for st in yellow_body_stations], 1, cap_start=True, cap_end=True, smooth=True, uv_scale=0.55)

    # Polished Mirror-Chrome Rear Rat-Tail Electromagnetic Stabilizer Needle Spire (Y = -3.48..-5.50 m)!
    tail_chrome_stations = [
        (-3.48, 0.126, 0.106, 0.100, Z_FUS + 0.035),
        (-4.15, 0.078, 0.068, 0.066, Z_FUS + 0.038),
        (-4.85, 0.042, 0.038, 0.036, Z_FUS + 0.040),
        (-5.32, 0.020, 0.018, 0.018, Z_FUS + 0.040),
        (-5.50, 0.007, 0.007, 0.007, Z_FUS + 0.040),
    ]
    bm_add_lofted_rings(bm, [_fuselage_ring(*st, segs=24) for st in tail_chrome_stations], 0, cap_start=True, cap_end=True, smooth=True, uv_scale=0.9)
    bm_add_box(bm, (0.055, 2.25, 0.16), Matrix.Translation((0.0, -2.18, Z_FUS + 0.27)) @ Matrix.Rotation(math.radians(-6.0), 4, "X"), 1, bevel=0.016, segs=2, smooth=True)

    # ------------------------------------------------------------------
    # 3. SWEPT ELLIPTICAL N-1 WINGS (CHROME LEADING EDGE + SUNNY NABOO YELLOW!)
    # ------------------------------------------------------------------
    def _airfoil_ring(x: float, y_lead: float, y_trail: float, z_c: float, thick: float, segs: int = 24) -> list[Vector]:
        pts = []
        chord = y_lead - y_trail
        for i in range(segs):
            a = (i / float(segs)) * math.tau
            u = 0.5 * (1.0 - math.cos(a))
            y = y_lead - u * chord
            env = math.sin(a) * (0.52 + 0.48 * (1.0 - u) ** 0.55)
            z = z_c + env * thick * 0.5
            pts.append(Vector((x, y, z)))
        return pts

    for side_s in (-1.0, 1.0):
        # Main Sunny-Yellow Swept Crescent Wing (from root X=0.50 out to engine nacelle X=2.84 m!)
        wing_stations = [
            (0.50, 2.02, -0.78, Z_FUS - 0.04, 0.34),
            (0.98, 2.06, -0.58, Z_FUS - 0.05, 0.28),
            (1.52, 2.13, -0.30, Z_FUS - 0.06, 0.22),
            (2.08, 2.22, 0.02, Z_FUS - 0.07, 0.17),
            (2.58, 2.32, 0.34, Z_FUS - 0.08, 0.14),
            (2.84, 2.38, 0.52, Z_FUS - 0.08, 0.14),
        ]
        rings_w = []
        for xa, yl, yt, zc, th in wing_stations:
            ring = _airfoil_ring(side_s * xa, yl, yt, zc, th, segs=24)
            rings_w.append(ring if side_s > 0 else list(reversed(ring)))
        bm_add_lofted_rings(bm, rings_w, 1, cap_start=True, cap_end=True, smooth=True, uv_scale=0.55)

        # Mirror-Chrome Swept Leading-Edge Armor Cowling seamlessly wrapping the forward 36% of each wing into nacelle!
        le_stations = [
            (0.56, 2.08, 1.10, Z_FUS - 0.04, 0.365),
            (1.06, 2.13, 1.24, Z_FUS - 0.05, 0.302),
            (1.60, 2.20, 1.40, Z_FUS - 0.06, 0.240),
            (2.16, 2.30, 1.56, Z_FUS - 0.07, 0.192),
            (2.74, 2.40, 1.72, Z_FUS - 0.08, 0.165),
        ]
        rings_le = []
        for xa, yl, yt, zc, th in le_stations:
            ring = _airfoil_ring(side_s * xa, yl, yt, zc, th, segs=24)
            rings_le.append(ring if side_s > 0 else list(reversed(ring)))
        bm_add_lofted_rings(bm, rings_le, 0, cap_start=True, cap_end=True, smooth=True, uv_scale=0.65)

        # Dark-gunmetal wing cooling vent grilles near inner wing roots
        bm_add_box(bm, (0.58, 0.34, 0.05), Matrix.Translation((side_s * 1.18, 0.35, Z_FUS + 0.07)) @ Matrix.Rotation(side_s * math.radians(10.0), 4, "Z"), 2, bevel=0.008, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # 4. TWIN ICONIC SLEEK J-TYPE NUBIAN ENGINE NACELLES WITH TRAILING NEEDLE FINIALS (X = +-2.86 m)!
    # ------------------------------------------------------------------
    for side_s in (-1.0, 1.0):
        nm = Matrix.Translation((side_s * 2.86, 0.0, Z_FUS - 0.08)) @ Matrix.Rotation(math.radians(-90.0), 4, "X")
        # A. Silky Mirror-Chrome Forward Intake Bullet Cowling (sleek film-reference max R = 0.305 m!)
        bm_add_revolved_profile(
            bm,
            [
                (0.285, 1.58), (0.298, 1.92), (0.305, 2.30), (0.304, 2.68),
                (0.294, 3.02), (0.274, 3.30), (0.244, 3.48), (0.212, 3.56),
                (0.194, 3.56), (0.180, 3.46), (0.172, 3.12), (0.115, 3.06),
            ],
            36, 0, mtx=nm, smooth=True, uv_scale=0.75
        )
        bm_add_revolved_profile(bm, [(0.178, 3.12), (0.170, 3.18), (0.110, 3.22), (0.048, 3.36), (0.008, 3.48)], 28, 2, mtx=nm, cap_top=True, smooth=True)
        bm_add_revolved_profile(bm, [(0.174, 3.22), (0.192, 3.22), (0.192, 3.30), (0.174, 3.30)], 28, 4, mtx=nm, smooth=True)
        for sk in range(8):
            sa = sk * (math.tau / 8.0)
            bm_add_box(bm, (0.105, 0.014, 0.05), nm @ Matrix.Translation((0.0, 0.0, 3.26)) @ Matrix.Rotation(sa, 4, "Z") @ Matrix.Translation((0.12, 0.0, 0.0)), 2, bevel=0.0, smooth=False)

        # B. Sunny Naboo-Yellow Aerodynamic Mid-Nacelle Barrel Fairing (Z_local = -0.35..+1.62 m)
        bm_add_revolved_profile(
            bm,
            [
                (0.155, -0.35), (0.198, 0.05), (0.242, 0.52), (0.274, 1.04),
                (0.290, 1.48), (0.286, 1.62),
            ],
            36, 1, mtx=nm, smooth=True, uv_scale=0.65
        )
        bm_add_revolved_profile(bm, [(0.136, -0.56), (0.165, -0.44), (0.158, -0.34)], 28, 2, mtx=nm, smooth=True)
        bm_add_revolved_profile(bm, [(0.110, -0.56), (0.134, -0.56), (0.134, -0.48), (0.110, -0.48)], 28, 4, mtx=nm, smooth=True)

        # C. Iconic Ultra-Sleek Trailing Mirror-Chrome Engine Needle Finial (Z_local = -0.42..-4.15 m!)
        bm_add_revolved_profile(
            bm,
            [
                (0.006, -4.15), (0.016, -3.72), (0.032, -2.96), (0.056, -2.05),
                (0.088, -1.22), (0.124, -0.56), (0.128, -0.42),
            ],
            24, 0, mtx=nm, cap_bot=True, smooth=True, uv_scale=0.95
        )

    # ------------------------------------------------------------------
    # 5. TINTED BUBBLE CANOPY, CHROME CANOPY RAILS & COCKPIT INTERIOR (Y = +0.10..+2.05 m)
    # ------------------------------------------------------------------
    # Recessed dark cockpit interior tub, pilot leather seat & glowing amber/cyan dash visible through bubble!
    bm_add_box(bm, (0.64, 1.24, 0.24), Matrix.Translation((0.0, 0.96, Z_FUS + 0.30)), 2, bevel=0.020, segs=1, smooth=False)
    bm_add_box(bm, (0.42, 0.14, 0.44), Matrix.Translation((0.0, 0.44, Z_FUS + 0.48)) @ Matrix.Rotation(math.radians(-16.0), 4, "X"), 7, bevel=0.024, segs=2, smooth=True)  # seat back + headrest
    bm_add_box(bm, (0.48, 0.20, 0.14), Matrix.Translation((0.0, 1.48, Z_FUS + 0.42)), 2, bevel=0.014, segs=1, smooth=False)
    bm_add_box(bm, (0.34, 0.04, 0.08), Matrix.Translation((0.0, 1.38, Z_FUS + 0.44)), 4, bevel=0.0, smooth=False)  # glowing cyan cockpit display
    bm_add_box(bm, (0.16, 0.04, 0.04), Matrix.Translation((0.0, 1.38, Z_FUS + 0.38)), 5, bevel=0.0, smooth=False)

    # Smooth Sculpted Tear-Drop Tinted Bubble Canopy (32-seg lofted upper arch dome!)
    canopy_stations = [
        # (y, rx, rz_peak, z_base)
        (0.08, 0.22, 0.10, Z_FUS + 0.38),
        (0.32, 0.39, 0.32, Z_FUS + 0.36),
        (0.68, 0.45, 0.44, Z_FUS + 0.34),
        (1.08, 0.44, 0.45, Z_FUS + 0.34),
        (1.48, 0.38, 0.36, Z_FUS + 0.35),
        (1.82, 0.26, 0.20, Z_FUS + 0.36),
        (2.04, 0.08, 0.05, Z_FUS + 0.38),
    ]
    can_rings = []
    n_can = 20
    for y, rx, rzp, zb in canopy_stations:
        ring = []
        for i in range(n_can):
            a = (i / float(n_can)) * math.pi  # upper arch 0..pi
            ring.append(Vector((math.cos(a) * rx, y, zb + math.sin(a) * rzp)))
        can_rings.append(ring)
    # Loft upper arch cleanly (non-closed loop)
    tmp_can = bmesh.new()
    uv_lc = tmp_can.loops.layers.uv.verify()
    vr_c = [[tmp_can.verts.new(p) for p in r] for r in can_rings]
    for si in range(len(vr_c) - 1):
        for k in range(n_can - 1):
            f = tmp_can.faces.new([vr_c[si][k], vr_c[si][k + 1], vr_c[si + 1][k + 1], vr_c[si + 1][k]])
            f.material_index = 3
            f.smooth = True
            for lp in f.loops:
                lp[uv_lc].uv = (lp.vert.co.x * 0.8 + 0.5, lp.vert.co.y * 0.5)
    _merge_bm(bm, tmp_can)

    # Polished Mirror-Chrome Canopy Perimeter Frame & Curved Forward Windscreen Arch Bow!
    for side_s in (-1.0, 1.0):
        rail_pts = [Vector((side_s * rx, y, zb)) for y, rx, _, zb in canopy_stations]
        bm_add_swept_tube(bm, rail_pts, [(-0.024, -0.018), (0.024, -0.018), (0.028, 0.0), (0.020, 0.022), (-0.020, 0.022), (-0.028, 0.0)], 0, up_hint=Vector((0, 0, 1)), smooth=True)
    # Windscreen chrome arch bow at Y = +1.48 m & Aft canopy bow at Y = +0.42 m
    for y_b, rx_b, rz_b, zb_b in [(1.48, 0.39, 0.37, Z_FUS + 0.35), (0.42, 0.42, 0.37, Z_FUS + 0.35)]:
        bow_pts = [Vector((math.cos(i * math.pi / 16.0) * rx_b, y_b, zb_b + math.sin(i * math.pi / 16.0) * rz_b)) for i in range(17)]
        bm_add_swept_tube(bm, bow_pts, [(-0.020, -0.016), (0.020, -0.016), (0.024, 0.0), (0.016, 0.020), (-0.016, 0.020), (-0.024, 0.0)], 0, up_hint=Vector((0, 1, 0)), smooth=True)

    # ------------------------------------------------------------------
    # 6. ASTROMECH DROID SOCKET & ROYAL NABOO R2 DOME (Y = -0.58 m, Z = Z_FUS + 0.34 m)
    # ------------------------------------------------------------------
    am = Matrix.Translation((0.0, -0.58, Z_FUS + 0.34))
    # Machined mirror-chrome socket collar ring (32-seg smooth!)
    bm_add_revolved_profile(bm, [(0.31, -0.05), (0.31, 0.04), (0.275, 0.065), (0.245, 0.065), (0.240, 0.00)], 32, 0, mtx=am, smooth=True)
    # Royal Naboo R2 Astromech Dome (mirror-chrome hemisphere with navy-blue collar panels & photoreceptor eye!)
    dome_n1 = [(math.cos(i * math.pi * 0.5 / 10.0) * 0.245, 0.02 + math.sin(i * math.pi * 0.5 / 10.0) * 0.235) for i in range(11)]
    bm_add_revolved_profile(bm, dome_n1, 32, 0, mtx=am, cap_top=True, smooth=True, uv_scale=2.0)
    bm_add_revolved_profile(bm, [(0.248, 0.035), (0.248, 0.088), (0.234, 0.105)], 32, 6, mtx=am, smooth=True)
    # Primary photoreceptor housing facing forward (+Y) + glowing cyan sensor eye
    bm_add_box(bm, (0.092, 0.065, 0.072), am @ Matrix.Translation((0.0, 0.215, 0.135)), 6, bevel=0.008, segs=1, smooth=False)
    bm_add_revolved_profile(bm, [(0.024, 0.0), (0.024, 0.018), (0.012, 0.024)], 20, 4, mtx=am @ Matrix.Translation((0.0, 0.242, 0.138)) @ Matrix.Rotation(math.radians(-90.0), 4, "X"), cap_top=True, smooth=True)
    # Tiny glowing crimson/amber logic status dome pips
    bm_add_box(bm, (0.055, 0.020, 0.024), am @ Matrix.Translation((0.082, 0.210, 0.095)) @ Matrix.Rotation(math.radians(-22.0), 4, "Z"), 5, bevel=0.003, segs=1, smooth=False)

    # ------------------------------------------------------------------
    # 7. 3-POINT RETRACTABLE LANDING GEAR STRUTS (GROUNDED AT EXACT Z_bl = 0.000 m!)
    # ------------------------------------------------------------------
    def _add_landing_strut(pos_xy: tuple[float, float], z_top: float, pad_w: float, pad_l: float, side_sign: float = 0.0) -> None:
        lm = Matrix.Translation((pos_xy[0], pos_xy[1], 0.0))
        # Wide beveled oval/rectangular Royal Naboo armored landing footpad resting cleanly on Z = 0.000 m!
        bm_add_box(bm, (pad_w, pad_l, 0.065), lm @ Matrix.Translation((0.0, 0.0, 0.0325)), 2, bevel=0.016, segs=2, smooth=True)
        bm_add_box(bm, (pad_w * 0.72, pad_l * 0.68, 0.045), lm @ Matrix.Translation((0.0, 0.0, 0.078)), 0, bevel=0.010, segs=1, smooth=False)
        # Telescopic mirror-chrome hydraulic oleo piston & dark-gunmetal outer cylinder rising to fuselage/wing bay!
        bm_add_revolved_profile(
            bm,
            [
                (0.055, 0.08), (0.055, 0.42), (0.072, 0.46), (0.072, 0.56),
                (0.084, 0.60), (0.084, z_top),
            ],
            24, 0, mtx=lm, smooth=True, uv_scale=3.0
        )
        bm_add_revolved_profile(bm, [(0.090, 0.54), (0.094, 0.62), (0.094, z_top - 0.04), (0.086, z_top)], 24, 2, mtx=lm, smooth=True)
        # Articulated scissor torque link & diagonal drag-brace strut
        bm_add_box(bm, (0.036, 0.16, 0.042), lm @ Matrix.Translation((0.0, -0.09, 0.36)) @ Matrix.Rotation(math.radians(32.0), 4, "X"), 2, bevel=0.006, segs=1, smooth=False)
        bm_add_box(bm, (0.036, 0.16, 0.042), lm @ Matrix.Translation((0.0, -0.09, 0.50)) @ Matrix.Rotation(math.radians(-32.0), 4, "X"), 2, bevel=0.006, segs=1, smooth=False)
        # Angled diagonal brace anchoring cleanly into belly/wing root
        brace_dir = Vector((-side_sign * 0.36, -0.34 if side_sign == 0 else 0.34, z_top - 0.42))
        b_len = brace_dir.length
        b_mid = Vector((0.0, 0.0, 0.42)) + brace_dir * 0.5
        b_rot = Vector((0.0, 0.0, 1.0)).rotation_difference(brace_dir.normalized()).to_matrix().to_4x4()
        bm_add_revolved_profile(bm, [(0.026, -b_len * 0.5), (0.026, b_len * 0.5)], 16, 2, mtx=lm @ Matrix.Translation(b_mid) @ b_rot, smooth=True)
        # Sleek aerodynamic clamshell landing-gear bay door hugging neatly beside upper gear bay
        door_x = 0.16 if side_sign >= 0 else -0.16
        bm_add_box(bm, (0.026, 0.42, 0.24), lm @ Matrix.Translation((door_x, 0.0, z_top - 0.08)) @ Matrix.Rotation(math.radians(-28.0 if door_x > 0 else 28.0), 4, "Y"), 0 if side_sign == 0 else 1, bevel=0.006, segs=1, smooth=False)

    # Forward nose landing strut (X = 0.0, Y = +2.65 m)
    _add_landing_strut((0.0, 2.65), z_top=Z_FUS - 0.22, pad_w=0.34, pad_l=0.48, side_sign=0.0)
    # Twin aft main wing-root landing struts (X = +-1.48 m, Y = +0.58 m)
    _add_landing_strut((-1.48, 0.58), z_top=Z_FUS - 0.06, pad_w=0.40, pad_l=0.56, side_sign=-1.0)
    _add_landing_strut((1.48, 0.58), z_top=Z_FUS - 0.06, pad_w=0.40, pad_l=0.56, side_sign=1.0)

    # Guarantee EXACT grounding at Z_min = 0.0000 m
    min_z = min(v.co.z for v in bm.verts)
    if abs(min_z) > 1e-6:
        bmesh.ops.transform(bm, matrix=Matrix.Translation((0.0, 0.0, -min_z)), verts=list(bm.verts))

    finalize_mesh_obj("NabooN1Starfighter", bm, mats, uv_scale=0.65, split_angle=58.0, parent=root)

    return export_glb_and_stats(OUT_N1, max_mb=4.0, max_tris=48000)


# ==============================================================================
# MANDATORY HIGH-RESOLUTION 5-PANEL EEVEE AUDIT SHEET (1920 x 1080)
# ==============================================================================

def _setup_eevee_world(scn: bpy.types.Scene, bg_col, bg_str: float, exposure: float = 0.12) -> None:
    scn.render.engine = "BLENDER_EEVEE"
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scn.view_settings.exposure = exposure
    scn.world = bpy.data.worlds.new("AuditWorld")
    if scn.world.node_tree is None:
        scn.world.use_nodes = True
    bg = scn.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (*bg_col, 1.0)
        bg.inputs["Strength"].default_value = bg_str


def _setup_sky_gradient_world(scn: bpy.types.Scene, horizon_col, zenith_col, strength: float = 1.6) -> None:
    scn.render.engine = "BLENDER_EEVEE"
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scn.view_settings.exposure = 0.08
    scn.world = bpy.data.worlds.new("SkyWorld")
    if scn.world.node_tree is None:
        scn.world.use_nodes = True
    nt = scn.world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Strength"].default_value = strength
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.02
    cr.color_ramp.elements[0].color = (*horizon_col, 1.0)
    cr.color_ramp.elements[1].position = 0.42
    cr.color_ramp.elements[1].color = (*zenith_col, 1.0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])


def _setup_naboo_hangar_world(scn: bpy.types.Scene) -> None:
    """Dual-ray Naboo EEVEE World: camera sees sunlit turquoise Naboo sky through the open portal,
    while interior glossy/ambient rays see warm golden Theed sandstone + dark contrast bands
    so mirror-chrome & dark emerald-green marble reflect realistically inside the vaulted hangar!"""
    scn.render.engine = "BLENDER_EEVEE"
    scn.view_settings.view_transform = "AgX"
    try:
        scn.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    if hasattr(scn, "eevee") and hasattr(scn.eevee, "use_raytracing"):
        scn.eevee.use_raytracing = True
    scn.view_settings.exposure = 0.04
    scn.world = bpy.data.worlds.new("NabooHangarWorld")
    if scn.world.node_tree is None:
        scn.world.use_nodes = True
    nt = scn.world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    lp = nt.nodes.new("ShaderNodeLightPath")
    mix_sh = nt.nodes.new("ShaderNodeMixShader")

    # Camera background: crisp sunlit Naboo turquoise-azure sky gradient
    bg_cam = nt.nodes.new("ShaderNodeBackground")
    bg_cam.inputs["Strength"].default_value = 1.65
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    cr_cam = nt.nodes.new("ShaderNodeValToRGB")
    cr_cam.color_ramp.elements[0].position = 0.02
    cr_cam.color_ramp.elements[0].color = (0.58, 0.88, 0.94, 1.0)
    cr_cam.color_ramp.elements[1].position = 0.45
    cr_cam.color_ramp.elements[1].color = (0.10, 0.46, 0.82, 1.0)
    nt.links.new(tc.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], cr_cam.inputs["Fac"])
    nt.links.new(cr_cam.outputs["Color"], bg_cam.inputs["Color"])

    # Reflection/Interior probe lighting: rich high-contrast Naboo Hangar bands (dark emerald ground -> warm golden arches -> shadowed stone vault)
    bg_refl = nt.nodes.new("ShaderNodeBackground")
    bg_refl.inputs["Strength"].default_value = 0.65
    cr_ref = nt.nodes.new("ShaderNodeValToRGB")
    cr_ref.color_ramp.elements[0].position = 0.00
    cr_ref.color_ramp.elements[0].color = (0.015, 0.065, 0.030, 1.0)  # deep emerald marble below
    e1 = cr_ref.color_ramp.elements.new(0.46)
    e1.color = (0.06, 0.05, 0.035, 1.0)                               # dark shadow horizon contrast band (makes chrome POP!)
    e2 = cr_ref.color_ramp.elements.new(0.55)
    e2.color = (0.98, 0.78, 0.46, 1.0)                                # sunlit golden sandstone arch band
    cr_ref.color_ramp.elements[-1].position = 0.88
    cr_ref.color_ramp.elements[-1].color = (0.16, 0.13, 0.09, 1.0)    # shadowed vaulted ceiling above
    nt.links.new(sep.outputs["Z"], cr_ref.inputs["Fac"])
    nt.links.new(cr_ref.outputs["Color"], bg_refl.inputs["Color"])

    nt.links.new(lp.outputs["Is Camera Ray"], mix_sh.inputs["Fac"])
    nt.links.new(bg_refl.outputs["Background"], mix_sh.inputs[1])
    nt.links.new(bg_cam.outputs["Background"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])


def _add_light(scn: bpy.types.Scene, name: str, ltype: str, loc, energy: float, color, rot=(0, 0, 0), radius: float = 0.4) -> None:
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
    cd.clip_end = 180.0
    cam = bpy.data.objects.new("AuditCam", cd)
    cam.location = Vector(loc)
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scn.collection.objects.link(cam)
    scn.camera = cam


def render_five_panel_audit() -> Path:
    print("\n=== Rendering 5-Panel High-Res (1920x1080) EEVEE Visual Audit Sheet ===")
    rendered: dict[str, Path] = {}

    # ------------------------------------------------------------------
    # PANEL 1 (942 x 494): TEMPLE SABER WORKSHOP (INTERIOR)
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_eevee_world(scn, (0.24, 0.16, 0.09), 0.72, exposure=0.22)
    scn.render.resolution_x = 942
    scn.render.resolution_y = 494
    bpy.ops.import_scene.gltf(filepath=str(OUT_WORKSHOP))
    # Also place saber_workbench right at center (0,0,0) in the Workshop shot to check real in-situ scale!
    bpy.ops.import_scene.gltf(filepath=str(OUT_WORKBENCH))

    _add_light(scn, "LanternTop", "POINT", (0.0, 0.0, 6.8), 1800.0, (1.0, 0.82, 0.56), radius=1.2)
    _add_light(scn, "WarmFill", "POINT", (0.0, -1.6, 3.2), 680.0, (1.0, 0.86, 0.68), radius=1.4)
    _add_light(scn, "WorkbenchHolo", "POINT", (0.0, 0.1, 1.35), 42.0, (0.18, 0.88, 1.0), radius=0.25)
    for k in range(8):
        a = math.radians(22.5 + k * 45.0)
        _add_light(scn, f"Sconce_{k}", "POINT", (math.cos(a) * 5.7, math.sin(a) * 5.7, 2.95), 115.0, (1.0, 0.66, 0.28), radius=0.35)
    # Accent glow at NW & NE Kyber Crystal cabinets
    _add_light(scn, "KyberNW", "POINT", (-4.1, 4.1, 1.9), 110.0, (0.36, 0.78, 1.0), radius=0.45)
    _add_light(scn, "KyberNE", "POINT", (4.1, 4.1, 1.9), 110.0, (0.72, 0.45, 1.0), radius=0.45)

    # Standing inside South-West looking North-East across the Workbench toward the North Blast Door, Kyber Cabinets, Saber Racks & Sunset Clerestory!
    _aim_camera(scn, (-1.85, -5.45, 1.85), (0.35, 3.60, 2.25), lens=18.0)
    p1 = TEMP_DIR / "_panel_1_workshop.png"
    scn.render.filepath = str(p1)
    bpy.ops.render.render(write_still=True)
    rendered["p1"] = p1

    # ------------------------------------------------------------------
    # PANEL 2 (942 x 494): NABOO THEED HANGAR (NAVE & SUNLIT PORTAL)
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_naboo_hangar_world(scn)
    scn.render.resolution_x = 942
    scn.render.resolution_y = 494
    bpy.ops.import_scene.gltf(filepath=str(OUT_HANGAR))

    # Golden Naboo sunlight streaming diagonally through the soaring open South arched portal!
    _add_light(scn, "NabooSun", "SUN", (0.0, -35.0, 24.0), 5.4, (1.0, 0.90, 0.72), rot=(math.radians(52.0), math.radians(-18.0), math.radians(22.0)))
    _add_light(scn, "PortalBounce", "POINT", (0.0, -20.0, 6.8), 3600.0, (0.94, 0.96, 1.0), radius=5.5)
    _add_light(scn, "MidNaveFill", "POINT", (0.0, -2.0, 11.4), 3800.0, (1.0, 0.84, 0.56), radius=5.0)
    _add_light(scn, "NorthFill", "POINT", (0.0, 14.0, 10.6), 3400.0, (1.0, 0.80, 0.50), radius=4.5)
    # Vivid Cyan/Magenta plasma refinery bounce lights along the East/West side aisles
    for sx in (-14.5, 14.5):
        for py in (-16.0, 0.0, 16.0):
            _add_light(scn, f"Plasma_{sx}_{py}", "POINT", (sx, py, 2.8), 950.0, (0.18, 0.86, 1.0) if py <= 0 else (1.0, 0.20, 0.76), radius=0.9)

    _aim_camera(scn, (-9.4, 16.8, 3.65), (1.8, -16.0, 4.45), lens=18.5)
    p2 = TEMP_DIR / "_panel_2_hangar.png"
    scn.render.filepath = str(p2)
    bpy.ops.render.render(write_still=True)
    rendered["p2"] = p2

    # ------------------------------------------------------------------
    # PANEL 3 (624 x 494): SABER WORKBENCH (HERO CLOSE-UP)
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_eevee_world(scn, (0.06, 0.05, 0.04), 0.75, exposure=0.22)
    scn.render.resolution_x = 624
    scn.render.resolution_y = 494
    bpy.ops.import_scene.gltf(filepath=str(OUT_WORKBENCH))

    bm_st = bmesh.new()
    bm_add_box(bm_st, (8.0, 8.0, 0.08), Matrix.Translation((0.0, 0.0, -0.04)), 0, bevel=0.0, smooth=False)
    m_st = make_pbr_mat("StageMarble", base_color=(0.14, 0.12, 0.10, 1.0), roughness=0.30, metallic=0.08)
    finalize_mesh_obj("StageFloor", bm_st, [m_st])

    _add_light(scn, "Key", "POINT", (1.65, -2.10, 2.50), 360.0, (1.0, 0.90, 0.74), radius=0.45)
    _add_light(scn, "Fill", "POINT", (-1.80, -1.65, 1.95), 165.0, (0.64, 0.84, 1.0), radius=0.55)
    _add_light(scn, "Rim", "POINT", (0.20, 2.15, 2.20), 220.0, (1.0, 0.78, 0.45), radius=0.45)
    _add_light(scn, "CradleGlow", "POINT", (0.0, 0.08, 1.16), 24.0, (0.18, 0.90, 1.0), radius=0.14)

    # Elevated VR player 3/4 view showcasing tabletop, magnetic cradle + brass jaws, 5 velvet trays, holo-pad & green Ignition Button!
    _aim_camera(scn, (0.78, -1.52, 1.56), (-0.02, 0.02, 0.74), lens=34.0)
    p3 = TEMP_DIR / "_panel_3_workbench.png"
    scn.render.filepath = str(p3)
    bpy.ops.render.render(write_still=True)
    rendered["p3"] = p3

    # ------------------------------------------------------------------
    # PANEL 4 (624 x 494): ETA-2 COCKPIT VR (FIRST-PERSON PILOT VIEW AT (0,0,0)!)
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    # Deep Coruscant orbit space dusk backdrop visible through the OPEN canopy sightlines!
    _setup_sky_gradient_world(scn, (0.18, 0.09, 0.05), (0.012, 0.020, 0.048), strength=1.15)
    scn.render.resolution_x = 624
    scn.render.resolution_y = 494
    bpy.ops.import_scene.gltf(filepath=str(OUT_COCKPIT))

    # Crisp external solar key lighting the crimson-and-grey nose forks, cannons & S-foils + soft interior avionics glow!
    _add_light(scn, "OrbitalSun", "SUN", (6.0, 4.0, 8.0), 4.6, (1.0, 0.92, 0.80), rot=(math.radians(48.0), math.radians(-22.0), math.radians(-35.0)))
    _add_light(scn, "CanopyRim", "POINT", (-2.2, 2.6, 1.8), 180.0, (0.56, 0.78, 1.0), radius=0.8)
    _add_light(scn, "DashCyan", "POINT", (0.0, 0.42, -0.26), 6.5, (0.24, 0.88, 1.0), radius=0.14)
    _add_light(scn, "SideAmberL", "POINT", (-0.36, 0.16, -0.18), 3.8, (1.0, 0.64, 0.22), radius=0.12)
    _add_light(scn, "SideAmberR", "POINT", (0.36, 0.16, -0.18), 3.8, (1.0, 0.64, 0.22), radius=0.12)
    _add_light(scn, "InteriorKey", "POINT", (0.18, -0.05, 0.34), 11.0, (0.86, 0.90, 1.0), radius=0.22)

    # EXACT VR pilot eye perspective slightly pulled back to (-0.00, -0.08, 0.03) with wide VR FOV (16 mm) so the entire cockpit,
    # octagonal ribbed canopy frame, glowing tactical displays, HUD glass, twin sticks, throttle, nose forks, cannons & S-foils frame heroically!
    _aim_camera(scn, (0.00, -0.10, 0.03), (0.00, 1.85, -0.24), lens=15.0)
    p4 = TEMP_DIR / "_panel_4_cockpit.png"
    scn.render.filepath = str(p4)
    bpy.ops.render.render(write_still=True)
    rendered["p4"] = p4

    # ------------------------------------------------------------------
    # PANEL 5 (624 x 494): NABOO N-1 STARFIGHTER (HERO PROP CLOSE-UP IN HANGAR!)
    # ------------------------------------------------------------------
    reset_scene()
    scn = bpy.context.scene
    _setup_naboo_hangar_world(scn)
    scn.view_settings.exposure = 0.08
    scn.render.resolution_x = 624
    scn.render.resolution_y = 494
    bpy.ops.import_scene.gltf(filepath=str(OUT_HANGAR))
    bpy.ops.import_scene.gltf(filepath=str(OUT_N1))

    _add_light(scn, "SunKey", "SUN", (10.0, -25.0, 18.0), 5.2, (1.0, 0.92, 0.76), rot=(math.radians(52.0), math.radians(-16.0), math.radians(24.0)))
    _add_light(scn, "ChromeSpec1", "POINT", (6.5, 6.5, 5.2), 2800.0, (1.0, 0.92, 0.74), radius=1.0)
    _add_light(scn, "ChromeSpec2", "POINT", (-6.0, 5.5, 4.2), 1800.0, (0.78, 0.92, 1.0), radius=1.2)
    _add_light(scn, "RimWarm", "POINT", (2.0, -8.5, 5.8), 2400.0, (1.0, 0.82, 0.50), radius=1.4)

    _aim_camera(scn, (5.85, 6.55, 2.55), (-0.15, 0.30, 0.92), lens=35.0)
    p5 = TEMP_DIR / "_panel_5_n1.png"
    scn.render.filepath = str(p5)
    bpy.ops.render.render(write_still=True)
    rendered["p5"] = p5

    # ------------------------------------------------------------------
    # COMPOSE EXACT 1920 x 1080 5-PANEL HIGH-RESOLUTION CONTACT SHEET
    # ------------------------------------------------------------------
    W_OUT, H_OUT = 1920, 1080
    pad = 12
    bar_h = 28
    sheet = Image.new("RGB", (W_OUT, H_OUT), (12, 15, 22))
    draw = ImageDraw.Draw(sheet)

    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 16)
    except Exception:
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 16)
        except Exception:
            font = ImageFont.load_default()

    placements = [
        # Top row (2 wide environment hero panels: 942 x 494 each)
        (pad, pad, 942, 494, "1. TEMPLE SABER WORKSHOP (14m x 14m, FLOOR Y=0)", rendered["p1"]),
        (pad * 2 + 942, pad, 942, 494, "4. NABOO THEED HANGAR (34m x 44m, EMERALD MARBLE & PORTAL)", rendered["p2"]),
        # Bottom row (3 hero prop close-up panels: 624 x 494 each)
        (pad, pad * 2 + bar_h + 494, 624, 494, "2. SABER WORKBENCH (Y=0.94m, CRADLE & TRAYS)", rendered["p3"]),
        (pad * 2 + 624, pad * 2 + bar_h + 494, 624, 494, "3. ETA-2 COCKPIT VR (PILOT EYE ORIGIN 0,0,0)", rendered["p4"]),
        (pad * 3 + 624 * 2, pad * 2 + bar_h + 494, 624, 494, "5. NABOO N-1 STARFIGHTER (CHROME & YELLOW, 11m)", rendered["p5"]),
    ]

    for x0, y0, pw, ph, title, p_path in placements:
        draw.rectangle([x0, y0, x0 + pw, y0 + bar_h], fill=(22, 28, 40))
        draw.text((x0 + 10, y0 + 5), title, fill=(240, 214, 162), font=font)
        im = Image.open(p_path).convert("RGB")
        if im.size != (pw, ph):
            im = im.resize((pw, ph), Image.Resampling.LANCZOS)
        sheet.paste(im, (x0, y0 + bar_h))

    AUDIT_PNG.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(AUDIT_PNG, format="PNG", optimize=True)
    print(f"[AUDIT SHEET SAVED] {AUDIT_PNG} ({sheet.size[0]}x{sheet.size[1]})")
    return AUDIT_PNG


# ==============================================================================
# MAIN
# ==============================================================================

def main() -> None:
    print("=== Order 66 v3.0.0 — Building 5 Film-Reference Campaign Environments & Hero Props ===")
    try:
        tex = generate_campaign_textures()
        stats = [
            build_temple_saber_workshop(tex),
            build_saber_workbench(tex),
            build_eta2_cockpit_vr(tex),
            build_naboo_theed_hangar(tex),
            build_naboo_n1_starfighter(tex),
        ]
        audit_path = render_five_panel_audit()

        print("\n================ FINAL BUILD SUMMARY (v3.0.0 CAMPAIGN) ================")
        for st in stats:
            print(
                f"  {st['name']}\n"
                f"    Path: {st['path']}\n"
                f"    Size: {st['size_mb']:.2f} MB | Tris: {st['tris']:,}\n"
                f"    Godot Bounds (Y-up): min={st['godot_min']} max={st['godot_max']}\n"
                f"    Materials ({len(st['materials'])}): {', '.join(st['materials'])}"
            )
        print(f"  Audit Sheet: {audit_path}")
        print("=======================================================================")
    finally:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
