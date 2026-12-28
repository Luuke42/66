#!/usr/bin/env python3
"""
Kel Dor (Plo Koon) PBR Texture Painter — Order 66: Fall of the Temple (Godot 4.8 Forward+ / Blender 5.3)

Generates museum-grade, 100% seamless lossless PNG PBR textures matching the approved
Episode III Plo Koon / Kel Dor film-reference turnaround sheet:

1. Kel Dor Leathery Alien Hide (1024x1024 lossless PNG):
   - keldor_skin_bc.png  (sRGB Base Color, deep weathered burnt-ochre/saddle-terracotta ~(0.45, 0.23, 0.105))
   - keldor_skin_r.png   (Non-Color Roughness, strictly matte weathered leather 0.64-0.84, zero waxy shine)
   - keldor_skin_n.png   (Non-Color OpenGL +Y Normal, multi-scale warped cellular hide + pores + tension lines)
   + Reusable mesh-aligned baking helper:
     apply_cavity_ao_to_skin(bc_path, ao_arr, curv_arr, out_bc_path, out_r_path, ...)
     bake_keldor_cavity_skin(...)

2. Kel Dor Antiox Respirator Gunmetal (1024x1024 lossless PNG):
   - keldor_gunmetal_bc.png  (sRGB Base Color, dark charcoal-gunmetal ~(0.24, 0.26, 0.29), subtle edge-wear, soot)
   - keldor_gunmetal_orm.png (Non-Color ORM: R=AO, G=Roughness 0.30-0.48, B=Metallic ~0.86 / 0.25 in grime)
   - keldor_gunmetal_n.png   (Non-Color OpenGL +Y Normal, anisotropic brushed metal + combat micro-scratches)

3. Kel Dor Secondary Weathered Steel Trim (512x512 lossless PNG):
   - keldor_steel_bc.png  (sRGB Base Color, muted weathered pewter ~(0.38, 0.39, 0.38))
   - keldor_steel_orm.png (Non-Color ORM: R=AO, G=Roughness 0.26-0.40, B=Metallic ~0.88)
   - keldor_steel_n.png   (Non-Color OpenGL +Y Normal, brushed satin metal + fine scuffs)

4. Kel Dor Slatted / Micro-Perforation Vent Grille (512x512 lossless PNG):
   - keldor_grille_bc.png  (sRGB Base Color, dark anodized carbon/mesh ~(0.12, 0.13, 0.15))
   - keldor_grille_n.png   (Non-Color OpenGL +Y Normal, beveled micro-perforation weave)
   - keldor_grille_orm.png (Non-Color ORM: R=AO, G=Roughness 0.48-0.65, B=Metallic ~0.65)

Run with Blender's bundled Python:
    "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" paint_keldor_textures.py
"""

from __future__ import annotations

import argparse
import math
import time
from pathlib import Path
from typing import Optional, Tuple, Union

import numpy as np
from PIL import Image, ImageDraw, ImageFont

DEFAULT_OUT_DIR = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82"
    r"\scratch\v1320_keldor_tex"
)


# =============================================================================
# Core Color-Space & Math Helpers
# =============================================================================

def srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * (c ** (1.0 / 2.4)) - 0.055)


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / max(edge1 - edge0, 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def quintic(t: np.ndarray) -> np.ndarray:
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def lerp(a, b, t):
    return a + (b - a) * t


def normalize01(arr: np.ndarray, p_low: float = 1.0, p_high: float = 99.0) -> np.ndarray:
    lo = float(np.percentile(arr, p_low))
    hi = float(np.percentile(arr, p_high))
    if hi - lo < 1e-8:
        return np.zeros_like(arr, dtype=np.float32)
    return np.clip((arr - lo) / (hi - lo), 0.0, 1.0).astype(np.float32)


def make_uv_grid(h: int, w: int) -> Tuple[np.ndarray, np.ndarray]:
    """Return (u, v) float32 grids in [0, 1) with shape (h, w)."""
    u = (np.arange(w, dtype=np.float32) / float(w))[None, :]
    v = (np.arange(h, dtype=np.float32) / float(h))[:, None]
    return np.broadcast_to(u, (h, w)).copy(), np.broadcast_to(v, (h, w)).copy()


# =============================================================================
# 100% Seamless Toroidal Procedural Noise Primitives (Pure NumPy)
# =============================================================================

def periodic_perlin_2d(
    u: np.ndarray,
    v: np.ndarray,
    gx: int,
    gy: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """
    Evaluate 100% seamless periodic 2D gradient (Perlin) noise at arbitrary
    continuous coordinates (u, v) in R^2 (wrapping modulo 1.0).
    Output lies roughly in [-1, 1], centered at 0.
    """
    angles = rng.uniform(0.0, 2.0 * math.pi, size=(gy, gx)).astype(np.float32)
    grad_x = np.cos(angles)
    grad_y = np.sin(angles)

    x = (u % 1.0) * float(gx)
    y = (v % 1.0) * float(gy)

    x0 = np.floor(x).astype(np.int32) % gx
    y0 = np.floor(y).astype(np.int32) % gy
    x1 = (x0 + 1) % gx
    y1 = (y0 + 1) % gy

    fx = x - np.floor(x)
    fy = y - np.floor(y)

    sx = quintic(fx)
    sy = quintic(fy)

    d00 = grad_x[y0, x0] * fx + grad_y[y0, x0] * fy
    d10 = grad_x[y0, x1] * (fx - 1.0) + grad_y[y0, x1] * fy
    d01 = grad_x[y1, x0] * fx + grad_y[y1, x0] * (fy - 1.0)
    d11 = grad_x[y1, x1] * (fx - 1.0) + grad_y[y1, x1] * (fy - 1.0)

    nx0 = d00 + sx * (d10 - d00)
    nx1 = d01 + sx * (d11 - d01)
    # Peak of unit-gradient 2D Perlin is sqrt(2)/2 ~= 0.7071; scale to ~[-1, 1]
    return ((nx0 + sy * (nx1 - nx0)) * 1.41421356).astype(np.float32)


def periodic_fbm(
    u: np.ndarray,
    v: np.ndarray,
    base_gx: int,
    base_gy: int,
    octaves: int,
    rng: np.random.Generator,
    persistence: float = 0.5,
    lacunarity: int = 2,
    ridged: bool = False,
) -> np.ndarray:
    """Seamless multi-octave periodic Perlin fBm (or ridged multifractal) in [0, 1]."""
    acc = np.zeros_like(u, dtype=np.float32)
    amp = 1.0
    amp_sum = 0.0
    gx, gy = int(base_gx), int(base_gy)
    for _ in range(octaves):
        n = periodic_perlin_2d(u, v, gx, gy, rng)
        if ridged:
            n = 1.0 - np.abs(n)
            n = n * n
        else:
            n = n * 0.5 + 0.5
        acc += n * amp
        amp_sum += amp
        amp *= persistence
        gx *= lacunarity
        gy *= lacunarity
    return np.clip(acc / max(amp_sum, 1e-8), 0.0, 1.0)


def periodic_voronoi_2d(
    u: np.ndarray,
    v: np.ndarray,
    nx: int,
    ny: int,
    rng: np.random.Generator,
    jitter: float = 0.88,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    100% seamless periodic 2D Worley/Voronoi noise on continuous (u, v) coordinates.
    Returns:
      f1      : Euclidean distance to nearest cell seed (in cell units)
      f2      : Euclidean distance to 2nd nearest cell seed
      edge    : (f2 - f1), exact 0 at cell boundaries, smooth domes on cell centers
      cell_id : deterministic per-cell random float in [0, 1]
    """
    half_j = 0.5 * jitter
    seed_ox = 0.5 + rng.uniform(-half_j, half_j, size=(ny, nx)).astype(np.float32)
    seed_oy = 0.5 + rng.uniform(-half_j, half_j, size=(ny, nx)).astype(np.float32)
    seed_val = rng.uniform(0.0, 1.0, size=(ny, nx)).astype(np.float32)

    x = (u % 1.0) * float(nx)
    y = (v % 1.0) * float(ny)

    cx = np.floor(x).astype(np.int32)
    cy = np.floor(y).astype(np.int32)
    fx = x - cx
    fy = y - cy

    f1_sq = np.full_like(x, 1e9, dtype=np.float32)
    f2_sq = np.full_like(x, 1e9, dtype=np.float32)
    best_id = np.zeros_like(x, dtype=np.float32)

    for dy in (-1, 0, 1):
        ny_idx = (cy + dy) % ny
        for dx in (-1, 0, 1):
            nx_idx = (cx + dx) % nx
            px = float(dx) + seed_ox[ny_idx, nx_idx] - fx
            py = float(dy) + seed_oy[ny_idx, nx_idx] - fy
            d_sq = px * px + py * py

            closer1 = d_sq < f1_sq
            closer2 = (~closer1) & (d_sq < f2_sq)

            f2_sq = np.where(closer1, f1_sq, np.where(closer2, d_sq, f2_sq))
            f1_sq = np.where(closer1, d_sq, f1_sq)
            best_id = np.where(closer1, seed_val[ny_idx, nx_idx], best_id)

    f1 = np.sqrt(np.maximum(f1_sq, 0.0))
    f2 = np.sqrt(np.maximum(f2_sq, 0.0))
    edge = np.maximum(f2 - f1, 0.0)
    return f1, f2, edge, best_id


def periodic_gaussian_blur(arr: np.ndarray, sigma_x: float, sigma_y: Optional[float] = None) -> np.ndarray:
    """Exact 100% seamless periodic Gaussian blur using 2D FFT."""
    if sigma_y is None:
        sigma_y = sigma_x
    h, w = arr.shape
    fx = np.fft.rfftfreq(w) * (2.0 * math.pi)
    fy = np.fft.fftfreq(h) * (2.0 * math.pi)
    kernel = np.exp(-0.5 * ((fy[:, None] * sigma_y) ** 2 + (fx[None, :] * sigma_x) ** 2))
    out = np.fft.irfft2(np.fft.rfft2(arr.astype(np.float32)) * kernel, s=(h, w))
    return out.astype(np.float32)


def periodic_anisotropic_noise(
    h: int,
    w: int,
    sigma_u: float,
    sigma_v: float,
    rng: np.random.Generator,
    angle_deg: float = 0.0,
) -> np.ndarray:
    """
    Seamless anisotropic brushed/streaked noise via frequency-domain elliptical filtering.
    sigma_u > sigma_v produces fine streaks aligned along U (horizontal); angle_deg rotates it.
    Output normalized to ~[0, 1].
    """
    white = rng.standard_normal((h, w)).astype(np.float32)
    spec = np.fft.rfft2(white)
    fx = np.fft.rfftfreq(w) * (2.0 * math.pi)
    fy = np.fft.fftfreq(h) * (2.0 * math.pi)
    fx_g, fy_g = np.meshgrid(fx, fy)

    th = math.radians(angle_deg)
    ct, st = math.cos(th), math.sin(th)
    rx = ct * fx_g + st * fy_g
    ry = -st * fx_g + ct * fy_g

    # Elliptical Gaussian low-pass + mild high-pass to remove DC drift
    low = np.exp(-0.5 * ((rx * sigma_u) ** 2 + (ry * sigma_v) ** 2))
    high = 1.0 - np.exp(-0.5 * ((fx_g * (w * 0.08)) ** 2 + (fy_g * (h * 0.08)) ** 2))
    filt = low * high
    out = np.fft.irfft2(spec * filt, s=(h, w)).astype(np.float32)
    return normalize01(out, 0.5, 99.5)


def scatter_periodic_scratches(
    h: int,
    w: int,
    num_scratches: int,
    rng: np.random.Generator,
    len_range: Tuple[float, float] = (0.04, 0.24),
    width_px_range: Tuple[float, float] = (0.65, 1.55),
    curve_amp: float = 0.025,
    angle_bias_deg: Optional[float] = None,
    angle_spread_deg: float = 180.0,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    Rasterize seamless wrapped curved hairline combat/wear scratches on a toroidal canvas.
    Returns:
      groove : [0, 1] recessed scratch depth mask
      burr   : [0, 1] subtle bright raised metal ridge alongside deeper scratches
    """
    groove = np.zeros((h, w), dtype=np.float32)
    burr = np.zeros((h, w), dtype=np.float32)

    for _ in range(num_scratches):
        x0 = rng.uniform(0.0, 1.0)
        y0 = rng.uniform(0.0, 1.0)
        length = rng.uniform(len_range[0], len_range[1])
        if angle_bias_deg is None:
            ang = rng.uniform(0.0, 2.0 * math.pi)
        else:
            ang = math.radians(angle_bias_deg + rng.normal(0.0, angle_spread_deg))

        dx = math.cos(ang)
        dy = math.sin(ang)
        # Perpendicular for subtle organic curve
        px_dir = -dy
        py_dir = dx
        bend = rng.uniform(-curve_amp, curve_amp) * length * 4.0
        strength = rng.uniform(0.30, 1.00) ** 1.3
        width_px = rng.uniform(width_px_range[0], width_px_range[1])

        n_steps = max(24, int(length * max(h, w) * 2.2))
        t = np.linspace(0.0, 1.0, n_steps, dtype=np.float32)
        # Tapered ends + micro-skipping pressure variation (clamp >= 0 to avoid float32 sin(pi)<0 NaN!)
        taper = np.maximum(np.sin(t * math.pi), 0.0) ** 0.75
        wobble_phase = rng.uniform(0.0, 2.0 * math.pi)
        pressure = np.clip(0.82 + 0.28 * np.sin(t * rng.uniform(5.0, 14.0) + wobble_phase), 0.15, 1.0)
        val = (taper * pressure * strength).astype(np.float32)

        arc = 4.0 * t * (1.0 - t) * bend
        xs = ((x0 + dx * length * t + px_dir * arc) % 1.0) * float(w)
        ys = ((y0 + dy * length * t + py_dir * arc) % 1.0) * float(h)

        # Sub-pixel splat onto 3x3 neighborhood for crisp anti-aliased hairline
        ix0 = np.floor(xs).astype(np.int32)
        iy0 = np.floor(ys).astype(np.int32)
        inv_2s2 = 1.0 / (2.0 * (width_px * 0.55) ** 2)

        for oy in (-1, 0, 1):
            ry = (iy0 + oy) % h
            dy_p = (iy0 + oy + 0.5) - ys
            for ox in (-1, 0, 1):
                rx = (ix0 + ox) % w
                dx_p = (ix0 + ox + 0.5) - xs
                w_g = np.exp(-(dx_p * dx_p + dy_p * dy_p) * inv_2s2) * val
                np.maximum.at(groove, (ry, rx), w_g)

        # Slight raised metallic burr shifted ~1.1px perpendicular to scratch
        if strength > 0.45:
            bx = ((xs + px_dir * (width_px * 1.15)) % float(w)).astype(np.int32)
            by = ((ys + py_dir * (width_px * 1.15)) % float(h)).astype(np.int32)
            np.maximum.at(burr, (by, bx), val * 0.55)

    burr = periodic_gaussian_blur(burr, 0.7)
    return np.clip(groove, 0.0, 1.0), np.clip(burr, 0.0, 1.0)


def height_to_normal_opengl(height: np.ndarray, strength: float) -> np.ndarray:
    """
    Convert a seamless periodic scalar heightfield (float32, shape HxW) into an
    OpenGL (+Y up) tangent-space normal map (uint8 RGB, shape HxWx3) using
    rotationally isotropic Scharr gradients with periodic wrapping.
    """
    g = height.astype(np.float32)
    tl = np.roll(np.roll(g, 1, axis=0), 1, axis=1)
    tc = np.roll(g, 1, axis=0)
    tr = np.roll(np.roll(g, 1, axis=0), -1, axis=1)
    ml = np.roll(g, 1, axis=1)
    mr = np.roll(g, -1, axis=1)
    bl = np.roll(np.roll(g, -1, axis=0), 1, axis=1)
    bc = np.roll(g, -1, axis=0)
    br = np.roll(np.roll(g, -1, axis=0), -1, axis=1)

    # Scharr kernel (3, 10, 3) / 32 — much more isotropic than Sobel
    dx = ((3.0 * tr + 10.0 * mr + 3.0 * br) - (3.0 * tl + 10.0 * ml + 3.0 * bl)) / 32.0
    dy = ((3.0 * bl + 10.0 * bc + 3.0 * br) - (3.0 * tl + 10.0 * tc + 3.0 * tr)) / 32.0

    # OpenGL +Y convention: row 0 is V=1 (top); increasing row = decreasing V.
    # For a raised dome: right side has dx < 0 -> nx > 0; top side has dy > 0 -> ny > 0.
    nx = -dx * float(strength)
    ny = dy * float(strength)
    nz = np.ones_like(nx, dtype=np.float32)

    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    out = np.empty((g.shape[0], g.shape[1], 3), dtype=np.uint8)
    out[:, :, 0] = np.clip((nx * 0.5 + 0.5) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 1] = np.clip((ny * 0.5 + 0.5) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out[:, :, 2] = np.clip((nz * 0.5 + 0.5) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    return out


def save_png_rgb(arr_f32: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(arr_f32 * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="RGB").save(path, format="PNG", optimize=True)
    return path


def save_png_u8_rgb(arr_u8: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(arr_u8, mode="RGB").save(path, format="PNG", optimize=True)
    return path


def save_png_gray(arr_f32: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(arr_f32 * 255.0 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="L").save(path, format="PNG", optimize=True)
    return path


# =============================================================================
# 1. Kel Dor Leathery Alien Hide (1024x1024)
# =============================================================================

def paint_keldor_skin(out_dir: Path, size: int = 1024, seed: int = 132001) -> dict:
    """
    Synthesize 100% seamless 1024x1024 Kel Dor leathery alien hide PBR textures:
      - keldor_skin_bc.png (deep weathered burnt-ochre / saddle-terracotta ~(0.45, 0.23, 0.105))
      - keldor_skin_r.png  (strictly matte weathered leather roughness 0.64-0.84)
      - keldor_skin_n.png  (OpenGL +Y multi-scale leathery hide normal)
    """
    rng = np.random.default_rng(seed)
    u, v = make_uv_grid(size, size)

    # --- Rich Organic Domain Warping (prevents ANY polygonal mud-crack or grid artifact) ---
    warp_macro_u = periodic_fbm(u, v, 4, 4, 3, rng, persistence=0.55) - 0.5
    warp_macro_v = periodic_fbm(u, v, 4, 4, 3, rng, persistence=0.55) - 0.5
    warp_med_u = periodic_fbm(u, v, 10, 10, 3, rng, persistence=0.52) - 0.5
    warp_med_v = periodic_fbm(u, v, 10, 10, 3, rng, persistence=0.52) - 0.5
    warp_fine_u = periodic_fbm(u, v, 24, 24, 2, rng, persistence=0.50) - 0.5
    warp_fine_v = periodic_fbm(u, v, 24, 24, 2, rng, persistence=0.50) - 0.5

    u_w1 = u + 0.085 * warp_macro_u + 0.026 * warp_med_u + 0.008 * warp_fine_u
    v_w1 = v + 0.085 * warp_macro_v + 0.026 * warp_med_v + 0.008 * warp_fine_v

    u_w2 = u + 0.055 * warp_macro_u + 0.024 * warp_med_u + 0.011 * warp_fine_u
    v_w2 = v + 0.055 * warp_macro_v + 0.024 * warp_med_v + 0.011 * warp_fine_v

    # Organic regional modulation: living hide has smoother stretched leather domes mixed with
    # denser fine-wrinkled weathered clusters (NEVER uniform cracked clay!)
    wrinkle_zone_a = smoothstep(0.26, 0.74, periodic_fbm(u_w1, v_w1, 4, 4, 3, rng, persistence=0.52))
    wrinkle_zone_b = smoothstep(0.30, 0.72, periodic_fbm(u_w2, v_w2, 7, 7, 3, rng, persistence=0.52))

    # --- Layer A: Broad Fleshy Sub-Dermal Undulation & Soft Leathery Cushions (~22x22) ---
    _, _, edge_macro, id_macro = periodic_voronoi_2d(u_w1, v_w1, 22, 22, rng, jitter=0.92)
    # Soft pillowed fleshy leather hills (blended gently, NOT hard dried-mud cracks)
    macro_dome = periodic_gaussian_blur(smoothstep(0.0, 0.34, edge_macro) ** 0.52, 1.4)
    macro_crease = (1.0 - smoothstep(0.0, 0.13, edge_macro)) * (0.28 + 0.72 * wrinkle_zone_a)

    # --- Layer B: Fine Leathery Dermal Grain Pebbles (~56x56 warped organic dermis) ---
    _, _, edge_meso, id_meso = periodic_voronoi_2d(u_w2, v_w2, 56, 56, rng, jitter=0.90)
    meso_dome = smoothstep(0.0, 0.28, edge_meso) ** 0.62
    meso_crease = (1.0 - smoothstep(0.0, 0.11, edge_meso)) * (0.35 + 0.65 * wrinkle_zone_b)

    # --- Layer C: Organic Directional Tension Micro-Wrinkles (non-periodic warped ridges) ---
    u_wr = u + 0.095 * warp_macro_u + 0.025 * warp_med_u + 0.008 * warp_fine_u
    v_wr = v + 0.105 * warp_macro_v + 0.028 * warp_med_v + 0.008 * warp_fine_v
    wrinkle_ridge1 = periodic_fbm(u_wr, v_wr, 7, 20, 3, rng, persistence=0.50, ridged=True)
    wrinkle_ridge2 = periodic_fbm(u_w2, v_w2, 18, 9, 2, rng, persistence=0.48, ridged=True)
    tension_crease = (
        smoothstep(0.64, 0.94, wrinkle_ridge1) * (0.32 + 0.68 * wrinkle_zone_a)
        + 0.42 * smoothstep(0.68, 0.95, wrinkle_ridge2) * wrinkle_zone_b
    )
    tension_crease = np.clip(tension_crease, 0.0, 1.0)

    # --- Layer D: Micro Dermal Grain & Scattered Sunken Pores (~128x128 + ~92x92) ---
    _, _, edge_micro, _ = periodic_voronoi_2d(u_w2, v_w2, 128, 128, rng, jitter=0.88)
    micro_grain = smoothstep(0.0, 0.30, edge_micro) ** 0.72
    f1_pore, _, _, id_pore = periodic_voronoi_2d(u_w1, v_w1, 92, 92, rng, jitter=0.92)
    pore_presence = smoothstep(0.36, 0.56, id_pore)
    pore_pit = (1.0 - smoothstep(0.03, 0.19, f1_pore)) * pore_presence

    # --- Layer E: Macro Fleshy Dermis Thickness Undulation ---
    macro_undul = periodic_fbm(u_w1, v_w1, 4, 4, 4, rng, persistence=0.54)
    med_undul = periodic_fbm(u_w2, v_w2, 12, 12, 3, rng, persistence=0.52)

    # --- Composite Multi-Scale Dermal Heightfield ---
    height = (
        0.30 * macro_undul
        + 0.16 * med_undul
        + 0.22 * macro_dome
        + 0.22 * meso_dome
        + 0.11 * micro_grain
        - 0.18 * tension_crease
        - 0.07 * pore_pit
        + 0.035 * (id_macro - 0.5) * macro_dome
        + 0.025 * (id_meso - 0.5) * meso_dome
    ).astype(np.float32)
    height = normalize01(height, 0.5, 99.5)

    # Local micro-curvature & micro-cavity directly from the dermal heightfield
    blur_macro = periodic_gaussian_blur(height, 10.0)
    blur_meso = periodic_gaussian_blur(height, 3.8)
    blur_fine = periodic_gaussian_blur(height, 1.4)
    curv_macro = height - blur_macro
    curv_meso = height - blur_meso
    curv_fine = height - blur_fine

    # Softened, organically modulated crease mask (natural fleshy skin creases, not harsh clay cracks)
    all_creases = np.clip(
        0.38 * macro_crease
        + 0.36 * meso_crease
        + 0.52 * tension_crease
        + 0.44 * pore_pit
        + smoothstep(0.018, 0.13, -curv_meso) * 0.42,
        0.0,
        1.0,
    )
    # Stretched-leather ridge/dome highlight mask (macro bumps + meso pebble crowns)
    ridge_crest = np.clip(
        smoothstep(0.015, 0.14, curv_macro) * 0.55
        + smoothstep(0.010, 0.11, curv_meso) * 0.55
        + smoothstep(0.008, 0.07, curv_fine) * 0.35,
        0.0,
        1.0,
    ) * (1.0 - 0.72 * all_creases)

    # --- Base Color Painting (Episode III Plo Koon Reference — Live Godot exposure=1.38 Calibrated) ---
    # Deep weathered burnt-ochre / saddle-terracotta midtone: target sRGB (0.450, 0.230, 0.105)
    # Stays unmistakably rich weathered burnt-orange under Godot exposure=1.38 + saber lights (NEVER peach!)
    col_mid = np.array([0.455, 0.232, 0.106], dtype=np.float32)
    # Rich multi-octave dark burnt-sienna / saddle-umber mottling
    col_sienna = np.array([0.280, 0.128, 0.055], dtype=np.float32)
    # Warm weathered terracotta dermal flush undertone (Plo Koon's cheek/gill hide)
    col_terra = np.array([0.425, 0.195, 0.088], dtype=np.float32)
    # Stretched-leather warm amber-ochre highlight (rich saddle highlight, NEVER pale peach!)
    col_ridge = np.array([0.555, 0.315, 0.155], dtype=np.float32)
    # Deep dark-umber dermal grain crease & sunken pore shadow
    col_crease = np.array([0.205, 0.090, 0.038], dtype=np.float32)
    # Weathered dermal spotting / age-freckle umber
    col_spot = np.array([0.235, 0.105, 0.045], dtype=np.float32)

    # Rich multi-octave organic pigmentation blotches (normalized to unlock full film-ref contrast!)
    mottle_broad = normalize01(periodic_fbm(u_w1, v_w1, 3, 3, 4, rng, persistence=0.56), 2.0, 98.0)
    mottle_med = normalize01(periodic_fbm(u_w2, v_w2, 8, 8, 4, rng, persistence=0.54), 2.0, 98.0)
    mottle_fine = normalize01(periodic_fbm(u_w2, v_w2, 20, 20, 3, rng, persistence=0.52), 2.0, 98.0)
    terra_mask = smoothstep(0.25, 0.78, normalize01(periodic_fbm(u_w1, v_w1, 4, 4, 3, rng), 2.0, 98.0))

    # Clustered organic weathered dermal spotting / sun-weathered freckles
    spot_cluster = smoothstep(0.32, 0.78, normalize01(periodic_fbm(u_w1, v_w1, 5, 5, 3, rng), 2.0, 98.0))
    spot_grain_lg = smoothstep(
        0.64, 0.90, normalize01(periodic_fbm(u_w2, v_w2, 22, 22, 3, rng, persistence=0.54), 1.0, 99.0)
    )
    spot_grain_sm = smoothstep(
        0.70, 0.94, normalize01(periodic_fbm(u, v, 52, 52, 2, rng, persistence=0.52), 1.0, 99.0)
    )
    dermal_spots = np.clip(0.68 * spot_grain_lg + 0.50 * spot_grain_sm, 0.0, 1.0) * spot_cluster

    # Build RGB albedo cleanly in sRGB
    bc = np.broadcast_to(col_mid[None, None, :], (size, size, 3)).copy()

    # Warm terracotta fleshy undertone variation
    bc = lerp(bc, col_terra[None, None, :], (terra_mask * 0.28)[:, :, None])

    # Rich organic burnt-sienna / umber blotching (broad + medium + fine)
    mottle_dark = smoothstep(0.45, 0.88, 0.52 * mottle_broad + 0.33 * mottle_med + 0.15 * mottle_fine)
    bc = lerp(bc, col_sienna[None, None, :], (mottle_dark * 0.64)[:, :, None])

    # Sun-warmed amber-ochre stretched-skin zones on high domes
    mottle_light = smoothstep(0.48, 0.88, 0.65 * (1.0 - mottle_broad) + 0.35 * normalize01(macro_undul, 2.0, 98.0))
    bc = lerp(bc, col_ridge[None, None, :], (mottle_light * 0.38)[:, :, None])

    # Subtle per-leather-island pigmentation variation
    cell_var = ((id_macro - 0.5) * 0.052 + (id_meso - 0.5) * 0.034)[:, :, None]
    bc = bc * (1.0 + cell_var)

    # Clustered weathered dermal spotting (authentic aged Kel Dor hide character)
    bc = lerp(bc, col_spot[None, None, :], (dermal_spots * 0.58)[:, :, None])

    # Stretched-leather warm highlight on dermal ridge crests & pebble crowns
    bc = lerp(bc, col_ridge[None, None, :], (ridge_crest * 0.42)[:, :, None])

    # Strong organic dark-umber darkening inside dermal grain creases, tension lines & sunken pores
    bc = lerp(bc, col_crease[None, None, :], (all_creases * 0.54)[:, :, None])

    # Soft global mean calibration to lock midtone cleanly at target sRGB (0.450, 0.230, 0.105)
    target_mean = np.array([0.450, 0.230, 0.105], dtype=np.float32)
    cur_mean = bc.mean(axis=(0, 1))
    gain = np.clip(target_mean / np.maximum(cur_mean, 1e-4), 0.82, 1.20)
    bc = np.clip(bc * gain[None, None, :], 0.0, 1.0)

    # --- Roughness Map (Non-Color, Strictly Matte Weathered Leather 0.64-0.84, ZERO waxy peach shine) ---
    oil_var = normalize01(periodic_fbm(u_w1, v_w1, 4, 4, 3, rng, persistence=0.52), 2.0, 98.0)
    oil_med = normalize01(periodic_fbm(u_w2, v_w2, 12, 12, 2, rng, persistence=0.50), 2.0, 98.0)
    rough = (
        0.735
        + (oil_var - 0.5) * 0.085          # organic weathered leather grain sheen variation
        + (oil_med - 0.5) * 0.030
        - ridge_crest * 0.075              # matte-satin stretched leather domes (~0.64-0.68)
        + all_creases * 0.090              # drier deep matte (~0.79-0.84) inside pores & micro-creases
        + dermal_spots * 0.040             # drier weathered spots
        + (id_meso - 0.5) * 0.020
    ).astype(np.float32)
    rough = np.clip(rough, 0.64, 0.84)

    # --- Normal Map (OpenGL +Y) ---
    # Balanced fleshy macro contours + crisp fine leathery pebbles + organic tension lines + micro pores
    height_for_normal = (
        0.62 * height
        + 0.14 * macro_dome
        + 0.18 * meso_dome
        + 0.11 * micro_grain
        - 0.14 * tension_crease
        - 0.06 * pore_pit
    ).astype(np.float32)
    normal_u8 = height_to_normal_opengl(height_for_normal, strength=5.0)

    assert np.isfinite(bc).all() and np.isfinite(rough).all(), "Non-finite value in skin maps!"
    bc_path = save_png_rgb(bc, out_dir / "keldor_skin_bc.png")
    r_path = save_png_gray(rough, out_dir / "keldor_skin_r.png")
    n_path = save_png_u8_rgb(normal_u8, out_dir / "keldor_skin_n.png")

    return {
        "bc": bc_path,
        "r": r_path,
        "n": n_path,
        "bc_arr": bc,
        "r_arr": rough,
        "n_arr": normal_u8,
    }


# =============================================================================
# Reusable Mesh-Aligned Cavity + Ambient Occlusion Baking Helper
# =============================================================================

def _coerce_scalar_map(
    src: Union[np.ndarray, Image.Image, str, Path],
    target_hw: Optional[Tuple[int, int]] = None,
) -> np.ndarray:
    """Load/coerce a scalar map (ndarray, PIL Image, or file path) into float32 (H, W) in [0, 1] or signed."""
    if isinstance(src, (str, Path)):
        img = Image.open(src).convert("L")
        if target_hw is not None and img.size != (target_hw[1], target_hw[0]):
            img = img.resize((target_hw[1], target_hw[0]), Image.Resampling.LANCZOS)
        return np.asarray(img, dtype=np.float32) / 255.0

    if isinstance(src, Image.Image):
        img = src.convert("L")
        if target_hw is not None and img.size != (target_hw[1], target_hw[0]):
            img = img.resize((target_hw[1], target_hw[0]), Image.Resampling.LANCZOS)
        return np.asarray(img, dtype=np.float32) / 255.0

    arr = np.asarray(src)
    if arr.ndim == 3:
        arr = arr[:, :, :3].mean(axis=2)
    if np.issubdtype(arr.dtype, np.integer):
        arr = arr.astype(np.float32) / 255.0
    else:
        arr = arr.astype(np.float32)

    if target_hw is not None and arr.shape != target_hw:
        # Preserve signed values if negative exist by mapping through float PIL mode "F"
        pil_f = Image.fromarray(arr, mode="F").resize(
            (target_hw[1], target_hw[0]), Image.Resampling.BILINEAR
        )
        arr = np.asarray(pil_f, dtype=np.float32)
    return arr


def _tile_or_resize_rgb(img: Image.Image, target_hw: Tuple[int, int], tile_scale: float = 1.0) -> np.ndarray:
    """Tile (when tile_scale > 1) and/or resize a seamless RGB image to (H, W, 3) float32 in [0, 1]."""
    th, tw = target_hw
    if tile_scale > 1.001:
        arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
        sh, sw = arr.shape[:2]
        u = ((np.arange(tw, dtype=np.float32) / float(tw)) * tile_scale) % 1.0
        v = ((np.arange(th, dtype=np.float32) / float(th)) * tile_scale) % 1.0
        x = u * sw
        y = v * sh
        x0 = np.floor(x).astype(np.int32) % sw
        y0 = np.floor(y).astype(np.int32) % sh
        x1 = (x0 + 1) % sw
        y1 = (y0 + 1) % sh
        fx = (x - np.floor(x))[None, :, None]
        fy = (y - np.floor(y))[:, None, None]
        c00 = arr[y0[:, None], x0[None, :]]
        c10 = arr[y0[:, None], x1[None, :]]
        c01 = arr[y1[:, None], x0[None, :]]
        c11 = arr[y1[:, None], x1[None, :]]
        return ((c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy).astype(np.float32)

    if img.size != (tw, th):
        img = img.resize((tw, th), Image.Resampling.LANCZOS)
    return np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0


def _tile_or_resize_gray(img: Image.Image, target_hw: Tuple[int, int], tile_scale: float = 1.0) -> np.ndarray:
    th, tw = target_hw
    if tile_scale > 1.001:
        arr = np.asarray(img.convert("L"), dtype=np.float32) / 255.0
        sh, sw = arr.shape[:2]
        u = ((np.arange(tw, dtype=np.float32) / float(tw)) * tile_scale) % 1.0
        v = ((np.arange(th, dtype=np.float32) / float(th)) * tile_scale) % 1.0
        x = u * sw
        y = v * sh
        x0 = np.floor(x).astype(np.int32) % sw
        y0 = np.floor(y).astype(np.int32) % sh
        x1 = (x0 + 1) % sw
        y1 = (y0 + 1) % sh
        fx = (x - np.floor(x))[None, :]
        fy = (y - np.floor(y))[:, None]
        c00 = arr[y0[:, None], x0[None, :]]
        c10 = arr[y0[:, None], x1[None, :]]
        c01 = arr[y1[:, None], x0[None, :]]
        c11 = arr[y1[:, None], x1[None, :]]
        return ((c00 * (1.0 - fx) + c10 * fx) * (1.0 - fy) + (c01 * (1.0 - fx) + c11 * fx) * fy).astype(np.float32)

    if img.size != (tw, th):
        img = img.resize((tw, th), Image.Resampling.LANCZOS)
    return np.asarray(img.convert("L"), dtype=np.float32) / 255.0


def apply_cavity_ao_to_skin(
    bc_path: Union[str, Path, Image.Image, np.ndarray],
    ao_arr: Union[np.ndarray, Image.Image, str, Path],
    curv_arr: Union[np.ndarray, Image.Image, str, Path],
    out_bc_path: Union[str, Path],
    out_r_path: Union[str, Path],
    r_path: Optional[Union[str, Path, Image.Image, np.ndarray]] = None,
    tile_scale: float = 1.0,
    cavity_darken: float = 0.64,
    ridge_lift: float = 0.22,
) -> Tuple[Path, Path]:
    """
    Bake mesh-aligned Ambient Occlusion + Curvature (Cavity/Ridge) onto the seamless
    Kel Dor leathery hide Base Color and Roughness maps.

    Parameters:
      bc_path       : Path (or PIL Image / ndarray) to base skin color (e.g. keldor_skin_bc.png)
      ao_arr        : Mesh-baked Ambient Occlusion map in [0, 1] (0 = deeply occluded folds /
                      respirator contact shadow, 1 = open exposed skin). Accepts ndarray, PIL, or Path.
      curv_arr      : Mesh-baked curvature/cavity map. Auto-detects convention:
                        - Signed [-1, 1]: <0 concave sulcus/furrow, 0 flat, >0 convex ridge crest
                        - Normalized [0, 1]: <0.5 concave sulcus, 0.5 flat, >0.5 convex ridge crest
      out_bc_path   : Destination lossless PNG path for baked Base Color (e.g. keldor_skin_baked_bc.png)
      out_r_path    : Destination lossless PNG path for baked Roughness (e.g. keldor_skin_baked_r.png)
      r_path        : Optional source Roughness map. If None and bc_path ends with '_bc.png',
                      automatically loads sibling '_r.png' if present; else uses matte 0.62 base.
      tile_scale    : Optional tiling repeat factor when baking seamless skin onto a UV-unwrapped head.
      cavity_darken : Max darkening factor in deepest cranial sulci/folds/contact shadows (0.45-0.55).
      ridge_lift    : Subtle warm stretched-leather highlight lift on convex ridge crests.

    Returns:
      (Path(out_bc_path), Path(out_r_path))
    """
    ao_raw = _coerce_scalar_map(ao_arr)
    target_hw = ao_raw.shape[:2]
    ao = np.clip(ao_raw, 0.0, 1.0)

    curv_raw = _coerce_scalar_map(curv_arr, target_hw=target_hw)
    # Auto-detect signed [-1, 1] vs normalized [0, 1] centered at 0.5
    if float(curv_raw.min()) < -0.02:
        curv_signed = np.clip(curv_raw, -1.0, 1.0)
    else:
        curv_signed = np.clip((curv_raw - 0.5) * 2.0, -1.0, 1.0)

    # Load Base Color
    bc_file_path: Optional[Path] = None
    if isinstance(bc_path, (str, Path)):
        bc_file_path = Path(bc_path)
        bc_img = Image.open(bc_file_path).convert("RGB")
        bc_srgb = _tile_or_resize_rgb(bc_img, target_hw, tile_scale=tile_scale)
    elif isinstance(bc_path, Image.Image):
        bc_srgb = _tile_or_resize_rgb(bc_path, target_hw, tile_scale=tile_scale)
    else:
        arr = np.asarray(bc_path, dtype=np.float32)
        if arr.max() > 1.5:
            arr = arr / 255.0
        bc_srgb = _tile_or_resize_rgb(
            Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="RGB"),
            target_hw,
            tile_scale=tile_scale,
        )

    # Load Roughness (or auto-discover sibling _r.png)
    if r_path is None and bc_file_path is not None:
        candidate = Path(str(bc_file_path).replace("_bc.png", "_r.png"))
        if candidate != bc_file_path and candidate.exists():
            r_path = candidate

    if r_path is None:
        base_r = np.full(target_hw, 0.735, dtype=np.float32)
    elif isinstance(r_path, (str, Path)):
        base_r = _tile_or_resize_gray(Image.open(r_path), target_hw, tile_scale=tile_scale)
    elif isinstance(r_path, Image.Image):
        base_r = _tile_or_resize_gray(r_path, target_hw, tile_scale=tile_scale)
    else:
        arr_r = np.asarray(r_path, dtype=np.float32)
        if arr_r.max() > 1.5:
            arr_r = arr_r / 255.0
        base_r = _tile_or_resize_gray(
            Image.fromarray(np.clip(arr_r * 255.0, 0, 255).astype(np.uint8), mode="L"),
            target_hw,
            tile_scale=tile_scale,
        )

    # Compute occlusion, concavity (cranial sulci / brow furrows / gill folds), and ridge crests
    occ = np.clip(1.0 - ao, 0.0, 1.0)
    concavity = np.clip(-curv_signed, 0.0, 1.0)
    convexity = np.clip(curv_signed, 0.0, 1.0)

    # Combined cavity + AO depth mask in [0, 1]
    # Deep folds (high occ + high concavity) reach ~1.0; respirator contact (high occ alone) ~0.88
    deep_mask = np.clip(1.0 - (1.0 - occ * 0.88) * (1.0 - concavity * 0.78), 0.0, 1.0)
    deep_mask = smoothstep(0.02, 0.96, deep_mask)

    # Warm subsurface-tinted dark-umber shadow darkening in sRGB space:
    # Darkens deeply into burnt-umber sulci ~(0.15, 0.065, 0.030) while preserving warm organic depth
    # (never dull grey shadows!)
    k = float(np.clip(cavity_darken, 0.35, 0.72))
    # Channel-weighted attenuation: blue drops slightly faster than red -> deep dark-umber crevices
    shadow_mult = np.stack(
        [
            1.0 - deep_mask * (k * 0.96),  # R stays richest (warm burnt umber)
            1.0 - deep_mask * (k * 1.12),  # G deepens strongly
            1.0 - deep_mask * (k * 1.22),  # B deepens most -> rich dark-umber crease
        ],
        axis=-1,
    )
    baked_bc = bc_srgb * np.clip(shadow_mult, 0.18, 1.0)

    # Highlight exposed ridge crests (brow ridges, cranial domes, sensory gill ridges)
    # toward warm stretched-leather saddle-ochre without blowing out under Godot exposure=1.38
    ridge_col = np.array([0.565, 0.328, 0.162], dtype=np.float32)[None, None, :]
    crest_mask = smoothstep(0.08, 0.85, convexity) * (0.35 + 0.65 * ao)
    baked_bc = lerp(baked_bc, np.maximum(baked_bc, ridge_col), (crest_mask * float(ridge_lift))[:, :, None])
    baked_bc = np.clip(baked_bc, 0.0, 1.0)

    # Bake Roughness: strictly matte weathered leather (0.64-0.84)
    baked_r = (
        base_r
        + deep_mask * 0.095                # creases & contact shadows -> matte ~0.80-0.84
        - crest_mask * 0.055               # exposed ridge crowns -> weathered matte-satin ~0.64-0.68
    ).astype(np.float32)
    baked_r = np.clip(baked_r, 0.64, 0.84)

    out_bc = save_png_rgb(baked_bc, Path(out_bc_path))
    out_r = save_png_gray(baked_r, Path(out_r_path))
    return out_bc, out_r


def bake_keldor_cavity_skin(
    bc_path: Union[str, Path],
    ao_arr: Union[np.ndarray, Image.Image, str, Path],
    curv_arr: Union[np.ndarray, Image.Image, str, Path],
    out_bc_path: Union[str, Path],
    out_r_path: Union[str, Path],
    r_path: Optional[Union[str, Path]] = None,
    tile_scale: float = 1.0,
    cavity_darken: float = 0.64,
    ridge_lift: float = 0.22,
) -> Tuple[Path, Path]:
    """Alias wrapper for apply_cavity_ao_to_skin for ergonomic imports in build_keldor_head.py."""
    return apply_cavity_ao_to_skin(
        bc_path=bc_path,
        ao_arr=ao_arr,
        curv_arr=curv_arr,
        out_bc_path=out_bc_path,
        out_r_path=out_r_path,
        r_path=r_path,
        tile_scale=tile_scale,
        cavity_darken=cavity_darken,
        ridge_lift=ridge_lift,
    )


# =============================================================================
# 2. Kel Dor Antiox Respirator Gunmetal (1024x1024)
# =============================================================================

def paint_keldor_gunmetal(out_dir: Path, size: int = 1024, seed: int = 132002) -> dict:
    """
    Synthesize 100% seamless 1024x1024 Kel Dor antiox respirator dark charcoal-gunmetal:
      - keldor_gunmetal_bc.png  (sRGB ~(0.24, 0.26, 0.29), subtle brushed edge-wear ~(0.38,0.39,0.42), soot ~(0.095))
      - keldor_gunmetal_orm.png (R=AO, G=Roughness 0.30-0.48, B=Metallic ~0.86 / 0.25 in grime)
      - keldor_gunmetal_n.png   (OpenGL +Y anisotropic brushed metal + combat micro-scratches)
    """
    rng = np.random.default_rng(seed)
    u, v = make_uv_grid(size, size)

    # --- Anisotropic Brushed Titanium Machining Grain (100% periodic FFT) ---
    brush_fine = periodic_anisotropic_noise(size, size, sigma_u=14.0, sigma_v=0.85, rng=rng, angle_deg=0.0)
    brush_med = periodic_anisotropic_noise(size, size, sigma_u=26.0, sigma_v=1.6, rng=rng, angle_deg=2.5)
    brush_cross = periodic_anisotropic_noise(size, size, sigma_u=9.0, sigma_v=1.2, rng=rng, angle_deg=-7.0)
    brush = np.clip(0.55 * brush_fine + 0.30 * brush_med + 0.15 * brush_cross, 0.0, 1.0)

    # --- Forged / Weathered Heat-Patina & Oxidation Mottling (normalized for real tonal depth) ---
    patina_broad = normalize01(periodic_fbm(u, v, 4, 4, 4, rng, persistence=0.55), 1.5, 98.5)
    patina_detail = normalize01(periodic_fbm(u, v, 14, 14, 3, rng, persistence=0.52), 1.5, 98.5)

    # --- Recessed Soot / Grime / Smoky Carbon Patina (soft feathered directional smudge, NO cow-spots!) ---
    warp_u = periodic_fbm(u, v, 5, 5, 2, rng) - 0.5
    warp_v = periodic_fbm(u, v, 5, 5, 2, rng) - 0.5
    grime_streak = periodic_anisotropic_noise(size, size, sigma_u=22.0, sigma_v=6.5, rng=rng, angle_deg=3.0)
    grime_macro = normalize01(
        periodic_fbm(u + 0.05 * warp_u, v + 0.05 * warp_v, 6, 6, 4, rng, persistence=0.58), 1.5, 98.5
    )
    grime_micro = normalize01(periodic_fbm(u, v, 24, 24, 3, rng, persistence=0.55), 1.5, 98.5)
    grime_raw = normalize01(0.45 * grime_streak + 0.35 * grime_macro + 0.20 * grime_micro, 1.0, 99.0)
    # Soft feathered smoky patina (broad weathered haze) + tighter gritty core
    grime_haze = smoothstep(0.46, 0.92, grime_raw) ** 1.35
    grime_core = smoothstep(0.76, 0.98, grime_raw) ** 1.5

    # --- Subtle Micro-Pitting (cast/machined dark titanium imperfections) ---
    f1_pit, _, _, id_pit = periodic_voronoi_2d(u, v, 72, 72, rng, jitter=0.92)
    micro_pits = (1.0 - smoothstep(0.03, 0.13, f1_pit)) * smoothstep(0.78, 0.90, id_pit)

    # --- Combat & Field-Wear Hairline Micro-Scratches + Worn Scuff Patches ---
    # Bright exposed bare-titanium scratches
    scratch_bright_g, scratch_bright_b = scatter_periodic_scratches(
        size, size, num_scratches=240, rng=rng,
        len_range=(0.03, 0.24), width_px_range=(0.65, 1.40), curve_amp=0.022,
    )
    # Deeper dark gritty gouges/scratches
    scratch_deep_g, scratch_deep_b = scatter_periodic_scratches(
        size, size, num_scratches=75, rng=rng,
        len_range=(0.025, 0.15), width_px_range=(0.9, 1.85), curve_amp=0.018,
    )
    # Subtle worn brushed-steel sheen patches (rubbed edges / handling wear)
    wear_raw = normalize01(0.55 * periodic_fbm(u, v, 8, 8, 3, rng) + 0.45 * brush_med, 1.5, 98.5)
    wear_scuff = smoothstep(0.55, 0.90, wear_raw) * (0.45 + 0.55 * brush_fine)

    # --- Base Color (Episode III Dark Battle-Worn Charcoal-Gunmetal — NEVER mirror chrome!) ---
    col_base = np.array([0.245, 0.265, 0.295], dtype=np.float32)       # rich weathered charcoal-gunmetal
    col_slate = np.array([0.195, 0.212, 0.240], dtype=np.float32)      # oxidized dark slate-titanium
    col_warm_ox = np.array([0.258, 0.256, 0.254], dtype=np.float32)    # subtle warm forged-titanium patina
    col_edge_wear = np.array([0.375, 0.390, 0.415], dtype=np.float32)  # refined brushed-steel edge-wear sheen
    col_soot = np.array([0.095, 0.098, 0.105], dtype=np.float32)       # recessed soot / grime

    bc = np.broadcast_to(col_base[None, None, :], (size, size, 3)).copy()
    # Broad cool/warm titanium patina modulation
    bc = lerp(bc, col_slate[None, None, :], (smoothstep(0.25, 0.78, patina_broad) * 0.45)[:, :, None])
    bc = lerp(bc, col_warm_ox[None, None, :], (smoothstep(0.35, 0.80, patina_detail) * 0.26)[:, :, None])

    # Subtle refined anisotropic brushed tonal variation (forged dark titanium, never loud zebra streaks!)
    bc = bc * (0.93 + 0.14 * brush)[:, :, None]

    # Refined worn brushed-steel sheen patches & hairline scratches
    bc = lerp(bc, col_edge_wear[None, None, :], (wear_scuff * 0.34)[:, :, None])
    bc = lerp(bc, col_edge_wear[None, None, :], (scratch_bright_g * 0.65)[:, :, None])
    bc = lerp(bc, col_edge_wear[None, None, :], (scratch_deep_b * 0.48)[:, :, None])

    # Soft smoky carbon haze + deep soot strictly inside gritty scratch grooves, pits & recessed cores
    soot_total = np.clip(
        grime_haze * 0.30 + grime_core * 0.40 + micro_pits * 0.68 + scratch_deep_g * 0.58,
        0.0,
        1.0,
    )
    bc = lerp(bc, col_soot[None, None, :], soot_total[:, :, None])

    # Lock mean cleanly at calibrated dark charcoal-gunmetal (0.24, 0.26, 0.29)
    target_mean = np.array([0.240, 0.260, 0.290], dtype=np.float32)
    cur_mean = bc.mean(axis=(0, 1))
    gain = np.clip(target_mean / np.maximum(cur_mean, 1e-4), 0.88, 1.15)
    bc = np.clip(bc * gain[None, None, :], 0.06, 0.65)

    # --- ORM Map (R=AO, G=Roughness, B=Metallic) ---
    # R: AO (0.74-1.00)
    ao = np.clip(
        1.0 - 0.12 * grime_haze - 0.10 * grime_core - 0.20 * micro_pits - 0.16 * scratch_deep_g - 0.05 * scratch_bright_g,
        0.74,
        1.0,
    ).astype(np.float32)

    # G: Roughness (battle-worn dark gunmetal 0.30-0.48; crisp highlights without mirror-chrome blowout!)
    rough = (
        0.385
        + (brush - 0.5) * 0.080             # brushed anisotropic sheen variation
        + (patina_broad - 0.5) * 0.075      # oxidized duller vs worn zones
        + (patina_detail - 0.5) * 0.030
        - wear_scuff * 0.065                # worn brushed highlights -> ~0.30-0.32
        - scratch_bright_g * 0.065          # exposed bare titanium hairline scratches -> ~0.30
        + grime_haze * 0.085                # smoky weathered zones -> ~0.44-0.46
        + grime_core * 0.050                # deepest soot -> ~0.48
        + scratch_deep_g * 0.080
        + micro_pits * 0.070
    ).astype(np.float32)
    rough = np.clip(rough, 0.30, 0.48)

    # B: Metallic (~0.86 on battle-worn gunmetal; dropping smoothly to 0.25 in gritty scratches/recessed grime)
    metal_clean = 0.870 + (brush - 0.5) * 0.025 + wear_scuff * 0.018
    metal_clean = np.clip(metal_clean, 0.84, 0.895)
    grime_nonmetal = np.clip(
        grime_haze * 0.14 + grime_core * 0.62 + scratch_deep_g * 0.80 + micro_pits * 0.76,
        0.0,
        1.0,
    )
    metallic = lerp(metal_clean, 0.25, grime_nonmetal).astype(np.float32)

    orm = np.stack([ao, rough, metallic], axis=-1)

    # --- Normal Map (OpenGL +Y) ---
    # Crisp anisotropic brushed machining grain + combat micro-scratches + faint machined micro-undulation
    machined_undul = normalize01(periodic_fbm(u, v, 8, 8, 3, rng, persistence=0.48), 2.0, 98.0)
    height_n = (
        0.16 * machined_undul
        + 0.38 * brush_fine
        + 0.18 * brush_med
        + 0.09 * brush_cross
        - 0.26 * scratch_bright_g
        - 0.48 * scratch_deep_g
        + 0.20 * scratch_bright_b
        + 0.26 * scratch_deep_b
        - 0.30 * micro_pits
        + 0.06 * grime_haze * patina_detail
    ).astype(np.float32)
    normal_u8 = height_to_normal_opengl(height_n, strength=3.6)

    assert np.isfinite(bc).all() and np.isfinite(orm).all() and np.isfinite(height_n).all(), "Non-finite in gunmetal!"
    bc_path = save_png_rgb(bc, out_dir / "keldor_gunmetal_bc.png")
    orm_path = save_png_rgb(orm, out_dir / "keldor_gunmetal_orm.png")
    n_path = save_png_u8_rgb(normal_u8, out_dir / "keldor_gunmetal_n.png")

    return {
        "bc": bc_path,
        "orm": orm_path,
        "n": n_path,
        "bc_arr": bc,
        "orm_arr": orm,
        "n_arr": normal_u8,
    }


# =============================================================================
# 3. Kel Dor Secondary Weathered Steel Trim (512x512)
# =============================================================================

def paint_keldor_steel(out_dir: Path, size: int = 512, seed: int = 132003) -> dict:
    """
    Synthesize 100% seamless 512x512 muted weathered pewter/steel trim:
      - keldor_steel_bc.png  (sRGB ~(0.38, 0.39, 0.38), brushed sheen + light scuffs)
      - keldor_steel_orm.png (R=AO, G=Roughness 0.26-0.40, B=Metallic ~0.88)
      - keldor_steel_n.png   (OpenGL +Y fine directional brushed grain)
    """
    rng = np.random.default_rng(seed)
    u, v = make_uv_grid(size, size)

    brush_fine = periodic_anisotropic_noise(size, size, sigma_u=11.0, sigma_v=0.75, rng=rng, angle_deg=0.0)
    brush_med = periodic_anisotropic_noise(size, size, sigma_u=20.0, sigma_v=1.5, rng=rng, angle_deg=1.8)
    brush = np.clip(0.62 * brush_fine + 0.38 * brush_med, 0.0, 1.0)

    patina = normalize01(periodic_fbm(u, v, 6, 6, 4, rng, persistence=0.52), 1.5, 98.5)
    # Streaked directional brushed oxidation instead of isolated dot blobs (prevents tile landmarks!)
    tarnish_streak = periodic_anisotropic_noise(size, size, sigma_u=16.0, sigma_v=4.5, rng=rng, angle_deg=0.0)
    tarnish_raw = normalize01(0.55 * patina + 0.45 * tarnish_streak, 1.5, 98.5)
    tarnish = smoothstep(0.66, 0.94, tarnish_raw)

    scuff_g, scuff_b = scatter_periodic_scratches(
        size, size, num_scratches=130, rng=rng,
        len_range=(0.04, 0.28), width_px_range=(0.6, 1.25), curve_amp=0.02,
        angle_bias_deg=0.0, angle_spread_deg=28.0,
    )

    col_pewter = np.array([0.380, 0.390, 0.380], dtype=np.float32)
    col_bright = np.array([0.475, 0.485, 0.475], dtype=np.float32)
    col_tarnish = np.array([0.270, 0.275, 0.268], dtype=np.float32)

    bc = np.broadcast_to(col_pewter[None, None, :], (size, size, 3)).copy()
    bc = bc * (0.93 + 0.14 * brush)[:, :, None]
    bc = bc * (0.94 + 0.12 * patina)[:, :, None]
    bc = lerp(bc, col_bright[None, None, :], (scuff_g * 0.45 + scuff_b * 0.35)[:, :, None])
    bc = lerp(bc, col_tarnish[None, None, :], (tarnish * 0.40)[:, :, None])

    target_mean = np.array([0.380, 0.390, 0.380], dtype=np.float32)
    cur_mean = bc.mean(axis=(0, 1))
    gain = np.clip(target_mean / np.maximum(cur_mean, 1e-4), 0.90, 1.12)
    bc = np.clip(bc * gain[None, None, :], 0.16, 0.68)

    # ORM: muted weathered pewter-steel (Roughness 0.26-0.40, Metallic ~0.88)
    ao = np.clip(1.0 - 0.08 * tarnish - 0.07 * scuff_g, 0.85, 1.0).astype(np.float32)
    rough = (
        0.330
        + (brush - 0.5) * 0.080
        + (patina - 0.5) * 0.060
        - scuff_g * 0.055
        + tarnish * 0.060
    ).astype(np.float32)
    rough = np.clip(rough, 0.26, 0.40)

    metallic = np.clip(0.885 + (brush - 0.5) * 0.02 - tarnish * 0.10, 0.78, 0.91).astype(np.float32)
    orm = np.stack([ao, rough, metallic], axis=-1)

    height_n = (
        0.12 * patina
        + 0.48 * brush_fine
        + 0.22 * brush_med
        - 0.26 * scuff_g
        + 0.18 * scuff_b
    ).astype(np.float32)
    normal_u8 = height_to_normal_opengl(height_n, strength=3.0)

    assert np.isfinite(bc).all() and np.isfinite(orm).all() and np.isfinite(height_n).all(), "Non-finite in steel!"
    bc_path = save_png_rgb(bc, out_dir / "keldor_steel_bc.png")
    orm_path = save_png_rgb(orm, out_dir / "keldor_steel_orm.png")
    n_path = save_png_u8_rgb(normal_u8, out_dir / "keldor_steel_n.png")

    return {
        "bc": bc_path,
        "orm": orm_path,
        "n": n_path,
        "bc_arr": bc,
        "orm_arr": orm,
        "n_arr": normal_u8,
    }


# =============================================================================
# 4. Kel Dor Dark Anodized Carbon / Mesh Vent Grille (512x512)
# =============================================================================

def paint_keldor_grille(out_dir: Path, size: int = 512, seed: int = 132004) -> dict:
    """
    Synthesize 100% seamless 512x512 dark anodized carbon/metal micro-perforation vent grille:
      - keldor_grille_bc.png  (sRGB ~(0.12, 0.13, 0.15) with crisp micro-perforation weave)
      - keldor_grille_n.png   (OpenGL +Y beveled micro-perforation weave + anodized grain)
      - keldor_grille_orm.png (R=AO, G=Roughness 0.48-0.65, B=Metallic ~0.65 on struts)
    """
    rng = np.random.default_rng(seed)
    u, v = make_uv_grid(size, size)

    # Staggered hexagonal / diamond micro-perforation mesh (100% integer-periodic!)
    # 32 columns x 32 rows of staggered acoustic-filter cells -> ~16px per cell (super crisp at 512x512)
    nx, ny = 32, 32
    x = u * float(nx)
    y = v * float(ny)

    # Two offset rectangular sub-lattices form a staggered hexagonal perforation pattern
    # Lattice A centered at (0.5, 0.5), Lattice B centered at (0.0, 0.0)
    dx_a = (x % 1.0) - 0.5
    dy_a = (y % 1.0) - 0.5
    d_a = np.sqrt(dx_a * dx_a + dy_a * dy_a)

    dx_b = ((x + 0.5) % 1.0) - 0.5
    dy_b = ((y + 0.5) % 1.0) - 0.5
    d_b = np.sqrt(dx_b * dx_b + dy_b * dy_b)

    d_hole = np.minimum(d_a, d_b)

    # Rounded beveled perforation profile:
    # d_hole < 0.22 = deep vent cavity; 0.22..0.33 = rounded anodized strut bevel; >0.33 = outer flat strut
    strut_height = smoothstep(0.19, 0.34, d_hole) ** 0.72
    hole_mask = 1.0 - smoothstep(0.18, 0.29, d_hole)

    # Subtle interlaced diagonal micro-weave modulation across the metal struts
    # (gives the fine carbon/wire-mesh sheen seen inside Plo Koon's breather core)
    diag1 = np.cos((u + v) * (2.0 * math.pi * nx))
    diag2 = np.cos((u - v) * (2.0 * math.pi * nx))
    weave_mod = 0.5 + 0.25 * (diag1 * diag2)  # periodic diamond weave crest

    # Subtle horizontal micro-louver accent + fine anodized bead-blast grain
    anodize_grain = periodic_fbm(u, v, 48, 48, 3, rng, persistence=0.55)
    dust_patina = periodic_fbm(u, v, 8, 8, 3, rng, persistence=0.52)

    height_grille = (
        0.74 * strut_height
        + 0.14 * strut_height * weave_mod
        + 0.07 * anodize_grain
        - 0.04 * dust_patina
    ).astype(np.float32)

    # Base Color: calibrated so overall mean is right around sRGB (0.12, 0.13, 0.15)
    col_hole = np.array([0.028, 0.032, 0.040], dtype=np.float32)      # deep vent aperture
    col_strut = np.array([0.165, 0.178, 0.202], dtype=np.float32)     # dark anodized gunmetal-carbon strut
    col_crest = np.array([0.235, 0.250, 0.280], dtype=np.float32)     # subtle metallic bevel rim highlight
    col_dust = np.array([0.115, 0.115, 0.122], dtype=np.float32)      # light carbon soot/dust

    bc = lerp(col_hole[None, None, :], col_strut[None, None, :], strut_height[:, :, None])
    crest_mask = smoothstep(0.68, 0.96, strut_height) * (0.45 + 0.55 * weave_mod)
    bc = lerp(bc, col_crest[None, None, :], (crest_mask * 0.42)[:, :, None])
    bc = bc * (0.90 + 0.20 * anodize_grain)[:, :, None]
    bc = lerp(bc, col_dust[None, None, :], (smoothstep(0.55, 0.85, dust_patina) * 0.25)[:, :, None])

    target_mean = np.array([0.120, 0.130, 0.150], dtype=np.float32)
    cur_mean = bc.mean(axis=(0, 1))
    gain = np.clip(target_mean / np.maximum(cur_mean, 1e-4), 0.82, 1.22)
    bc = np.clip(bc * gain[None, None, :], 0.015, 0.45)

    # ORM: R=AO, G=Roughness (0.48-0.65), B=Metallic (~0.65 on anodized mesh)
    ao = np.clip(0.28 + 0.72 * strut_height - 0.06 * dust_patina, 0.22, 1.0).astype(np.float32)
    rough = (
        0.510
        + hole_mask * 0.130                # recessed apertures matte ~0.64
        + (dust_patina - 0.5) * 0.05
        + (anodize_grain - 0.5) * 0.035
        - crest_mask * 0.030               # crisp anodized strut edge ~0.48
    ).astype(np.float32)
    rough = np.clip(rough, 0.48, 0.65)

    metallic = lerp(0.52, 0.74, strut_height).astype(np.float32)
    metallic = np.clip(metallic - smoothstep(0.58, 0.88, dust_patina) * 0.05, 0.48, 0.76)
    orm = np.stack([ao, rough, metallic], axis=-1)

    normal_u8 = height_to_normal_opengl(height_grille, strength=5.4)
    assert np.isfinite(bc).all() and np.isfinite(orm).all() and np.isfinite(height_grille).all(), "Non-finite in grille!"

    bc_path = save_png_rgb(bc, out_dir / "keldor_grille_bc.png")
    n_path = save_png_u8_rgb(normal_u8, out_dir / "keldor_grille_n.png")
    orm_path = save_png_rgb(orm, out_dir / "keldor_grille_orm.png")

    return {
        "bc": bc_path,
        "n": n_path,
        "orm": orm_path,
        "bc_arr": bc,
        "n_arr": normal_u8,
        "orm_arr": orm,
    }


# =============================================================================
# Metrics, Seamlessness Diagnostics & Contact Sheet Audit
# =============================================================================

def seam_continuity_ratio(arr: np.ndarray) -> float:
    """
    Compare mean absolute pixel difference across periodic edges (col 0 vs col -1, row 0 vs row -1)
    to mean interior 1-pixel neighbor difference.
    A ratio near 1.0 proves mathematical seamlessness (zero seam jump!).
    """
    a = arr.astype(np.float32)
    if a.ndim == 2:
        a = a[:, :, None]
    edge_h = float(np.abs(a[:, 0, :] - a[:, -1, :]).mean())
    edge_v = float(np.abs(a[0, :, :] - a[-1, :, :]).mean())
    int_h = float(np.abs(a[:, 1:, :] - a[:, :-1, :]).mean())
    int_v = float(np.abs(a[1:, :, :] - a[:-1, :, :]).mean())
    return (edge_h + edge_v) / max(int_h + int_v, 1e-8)


def test_cavity_ao_baker(skin_res: dict, out_dir: Path) -> Tuple[np.ndarray, np.ndarray, dict]:
    """
    Self-test apply_cavity_ao_to_skin() on a synthetic Kel Dor cranial sulcus + brow ridge +
    respirator contact shadow mask (returned in memory for the audit sheet; no stray extra files
    written to out_dir unless desired, using a temp path in memory/cleanup).
    """
    h, w = 512, 512
    u, v = make_uv_grid(h, w)
    # Synthetic Kel Dor cranial vertical sulci + curved brow furrows + lower respirator contact band
    sulcus1 = np.exp(-(((u - 0.30) + 0.04 * np.sin(v * 6.0)) / 0.045) ** 2)
    sulcus2 = np.exp(-(((u - 0.70) - 0.04 * np.sin(v * 6.0)) / 0.045) ** 2)
    brow_furrow = np.exp(-(((v - 0.55) + 0.05 * np.cos(u * 6.283)) / 0.04) ** 2)
    ridge_center = np.exp(-((u - 0.50) / 0.11) ** 2) * (1.0 - brow_furrow)
    ridge_flank = (
        np.exp(-((u - 0.15) / 0.09) ** 2) + np.exp(-((u - 0.85) / 0.09) ** 2)
    ) * (1.0 - brow_furrow)
    resp_contact = smoothstep(0.76, 0.96, v)

    curv = np.clip(
        0.85 * (ridge_center + 0.85 * ridge_flank) - 1.0 * np.maximum.reduce([sulcus1, sulcus2, brow_furrow]),
        -1.0,
        1.0,
    ).astype(np.float32)
    ao = np.clip(
        1.0 - 0.72 * np.maximum.reduce([sulcus1, sulcus2, brow_furrow]) - 0.88 * resp_contact,
        0.05,
        1.0,
    ).astype(np.float32)

    tmp_bc = out_dir / "_tmp_baked_test_bc.png"
    tmp_r = out_dir / "_tmp_baked_test_r.png"
    apply_cavity_ao_to_skin(
        bc_path=skin_res["bc"],
        ao_arr=ao,
        curv_arr=curv,
        out_bc_path=tmp_bc,
        out_r_path=tmp_r,
        tile_scale=1.5,
    )
    baked_bc = np.asarray(Image.open(tmp_bc).convert("RGB"), dtype=np.float32) / 255.0
    baked_r = np.asarray(Image.open(tmp_r).convert("L"), dtype=np.float32) / 255.0
    tmp_bc.unlink(missing_ok=True)
    tmp_r.unlink(missing_ok=True)

    # Measure darkening ratio in deepest sulci vs neutral flat skin
    flat_mask = (np.abs(curv) < 0.08) & (ao > 0.92)
    deep_mask = (curv < -0.75) & (ao < 0.35)
    ridge_mask = (curv > 0.65) & (ao > 0.90)

    lum = 0.2126 * baked_bc[:, :, 0] + 0.7152 * baked_bc[:, :, 1] + 0.0722 * baked_bc[:, :, 2]
    flat_lum = float(lum[flat_mask].mean()) if flat_mask.any() else 0.5
    deep_lum = float(lum[deep_mask].mean()) if deep_mask.any() else 0.25
    ridge_lum = float(lum[ridge_mask].mean()) if ridge_mask.any() else 0.6

    stats = {
        "sulcus_darken_pct": (1.0 - deep_lum / max(flat_lum, 1e-5)) * 100.0,
        "ridge_lift_pct": (ridge_lum / max(flat_lum, 1e-5) - 1.0) * 100.0,
        "deep_r_mean": float(baked_r[deep_mask].mean()) if deep_mask.any() else 0.0,
        "ridge_r_mean": float(baked_r[ridge_mask].mean()) if ridge_mask.any() else 0.0,
    }
    return baked_bc, baked_r, stats


def _make_2x2_tile_preview(arr_u8: np.ndarray, tile_px: int) -> Image.Image:
    """Tile a texture 2x2 and draw subtle tick marks at margins to inspect seam continuity."""
    im = Image.fromarray(arr_u8, mode="RGB")
    half = tile_px // 2
    im_s = im.resize((half, half), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", (tile_px, tile_px))
    canvas.paste(im_s, (0, 0))
    canvas.paste(im_s, (half, 0))
    canvas.paste(im_s, (0, half))
    canvas.paste(im_s, (half, half))
    draw = ImageDraw.Draw(canvas)
    # Short corner ticks showing exactly where the 2x2 seam falls (without hiding the seam!)
    col = (255, 220, 90)
    draw.line([(half, 0), (half, 14)], fill=col, width=2)
    draw.line([(half, tile_px - 15), (half, tile_px - 1)], fill=col, width=2)
    draw.line([(0, half), (14, half)], fill=col, width=2)
    draw.line([(tile_px - 15, half), (tile_px - 1, half)], fill=col, width=2)
    return canvas


def build_contact_sheet(
    skin: dict,
    gunmetal: dict,
    steel: dict,
    grille: dict,
    baked_test_bc: np.ndarray,
    baked_stats: dict,
    out_path: Path,
) -> Path:
    """
    Compose a 4x4 diagnostic audit contact sheet displaying EVERY generated texture + 2x2 tile
    checks + Cavity/AO bake verification + 1:1 unscaled macro detail crops:
      Row 0: Skin BC | Skin Roughness | Skin Normal | Skin 2x2 Tile (L) + Cavity/AO Bake (R)
      Row 1: Gunmetal BC | Gunmetal ORM (+ R/M split) | Gunmetal Normal | Gunmetal 2x2 Tile Check
      Row 2: Steel Trim BC | Steel Trim ORM (+ R/M split) | Steel Trim Normal | Steel 2x2 Tile Check
      Row 3: Vent Grille BC | Vent Grille ORM | Vent Grille Normal | 1:1 Unscaled Macro Crops
    """
    tile = 380
    pad = 16
    header_h = 52
    label_h = 44
    cols = 4
    rows = 4

    W = pad + cols * (tile + pad)
    H = header_h + pad + rows * (tile + label_h + pad)
    sheet = Image.new("RGB", (W, H), (22, 24, 28))
    draw = ImageDraw.Draw(sheet)

    try:
        font_title = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 21)
        font_lbl = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 13)
        font_sub = ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 11)
    except Exception:
        font_title = ImageFont.load_default()
        font_lbl = font_title
        font_sub = font_title

    draw.text(
        (pad, 13),
        "KEL DOR (PLO KOON) PBR TEXTURE AUDIT — Order 66 (Lossless PNG, OpenGL +Y Normals)",
        fill=(240, 232, 218),
        font=font_title,
    )

    def to_u8_rgb(arr: np.ndarray) -> np.ndarray:
        if arr.dtype == np.uint8:
            if arr.ndim == 2:
                return np.repeat(arr[:, :, None], 3, axis=2)
            return arr
        if arr.ndim == 2:
            g = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
            return np.repeat(g[:, :, None], 3, axis=2)
        return np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)

    def make_orm_diag(orm_f32: np.ndarray) -> Image.Image:
        half = tile // 2
        orm_im = Image.fromarray(to_u8_rgb(orm_f32), mode="RGB").resize((tile, tile), Image.Resampling.LANCZOS)
        r_im = Image.fromarray(to_u8_rgb(orm_f32[:, :, 1]), mode="RGB").resize((half, half), Image.Resampling.LANCZOS)
        m_im = Image.fromarray(to_u8_rgb(orm_f32[:, :, 2]), mode="RGB").resize((half, half), Image.Resampling.LANCZOS)
        diag = orm_im.copy()
        diag.paste(r_im, (0, half))
        diag.paste(m_im, (half, half))
        d = ImageDraw.Draw(diag)
        d.line([(0, half), (tile - 1, half)], fill=(255, 220, 90), width=2)
        d.line([(half, half), (half, tile - 1)], fill=(255, 220, 90), width=2)
        d.text((6, 6), "RGB: Packed ORM", fill=(255, 240, 140), font=font_sub)
        d.text((6, half + 6), "G: Roughness", fill=(255, 240, 140), font=font_sub)
        d.text((half + 6, half + 6), "B: Metallic", fill=(255, 240, 140), font=font_sub)
        return diag

    def place_panel(row: int, col: int, img: Image.Image, title: str, stats_txt: str):
        x = pad + col * (tile + pad)
        y = header_h + pad + row * (tile + label_h + pad)
        im_r = img.resize((tile, tile), Image.Resampling.LANCZOS) if img.size != (tile, tile) else img
        sheet.paste(im_r, (x, y))
        draw.rectangle([x, y, x + tile - 1, y + tile - 1], outline=(70, 74, 82), width=1)
        draw.text((x + 2, y + tile + 4), title, fill=(235, 235, 240), font=font_lbl)
        draw.text((x + 2, y + tile + 23), stats_txt, fill=(165, 178, 195), font=font_sub)

    # Skin split panel: Left half = 2x2 seamless tile check, Right half = Cavity+AO bake test
    skin_2x2 = _make_2x2_tile_preview(to_u8_rgb(skin["bc_arr"]), tile)
    baked_im = Image.fromarray(to_u8_rgb(baked_test_bc), mode="RGB").resize((tile, tile), Image.Resampling.LANCZOS)
    skin_split = skin_2x2.copy()
    skin_split.paste(baked_im.crop((tile // 2, 0, tile, tile)), (tile // 2, 0))
    d_sp = ImageDraw.Draw(skin_split)
    d_sp.line([(tile // 2, 0), (tile // 2, tile - 1)], fill=(255, 220, 90), width=2)

    # 1:1 unscaled macro detail quadrant (each quadrant is 190x190 raw pixels, zero downscaling!)
    half = tile // 2
    macro_quad = Image.new("RGB", (tile, tile))
    s_crop = Image.fromarray(to_u8_rgb(skin["bc_arr"]), mode="RGB").crop((200, 200, 200 + half, 200 + half))
    g_crop = Image.fromarray(to_u8_rgb(gunmetal["bc_arr"]), mode="RGB").crop((200, 200, 200 + half, 200 + half))
    st_crop = Image.fromarray(to_u8_rgb(steel["bc_arr"]), mode="RGB").crop((100, 100, 100 + half, 100 + half))
    gr_crop = Image.fromarray(to_u8_rgb(grille["bc_arr"]), mode="RGB").crop((100, 100, 100 + half, 100 + half))
    macro_quad.paste(s_crop, (0, 0))
    macro_quad.paste(g_crop, (half, 0))
    macro_quad.paste(st_crop, (0, half))
    macro_quad.paste(gr_crop, (half, half))
    d_mq = ImageDraw.Draw(macro_quad)
    d_mq.line([(half, 0), (half, tile - 1)], fill=(255, 220, 90), width=2)
    d_mq.line([(0, half), (tile - 1, half)], fill=(255, 220, 90), width=2)
    d_mq.text((6, 6), "Skin 1:1", fill=(255, 245, 180), font=font_sub)
    d_mq.text((half + 6, 6), "Gunmetal 1:1", fill=(255, 245, 180), font=font_sub)
    d_mq.text((6, half + 6), "Steel 1:1", fill=(255, 245, 180), font=font_sub)
    d_mq.text((half + 6, half + 6), "Grille 1:1", fill=(255, 245, 180), font=font_sub)

    # Stats arrays
    s_bc, s_r = skin["bc_arr"], skin["r_arr"]
    gm_bc, gm_orm = gunmetal["bc_arr"], gunmetal["orm_arr"]
    st_bc, st_orm = steel["bc_arr"], steel["orm_arr"]
    gr_bc, gr_orm = grille["bc_arr"], grille["orm_arr"]

    # Row 0: Kel Dor Skin
    place_panel(
        0, 0,
        Image.fromarray(to_u8_rgb(s_bc), mode="RGB"),
        "1A. Kel Dor Hide — Base Color (1024)",
        f"mean=({s_bc[:,:,0].mean():.2f},{s_bc[:,:,1].mean():.2f},{s_bc[:,:,2].mean():.2f}) seam={seam_continuity_ratio(s_bc):.2f}",
    )
    place_panel(
        0, 1,
        Image.fromarray(to_u8_rgb(s_r), mode="RGB"),
        "1B. Kel Dor Hide — Roughness (1024)",
        f"mean={s_r.mean():.2f} p05={np.percentile(s_r,5):.2f} p95={np.percentile(s_r,95):.2f}",
    )
    place_panel(
        0, 2,
        Image.fromarray(skin["n_arr"], mode="RGB"),
        "1C. Kel Dor Hide — Normal +Y (1024)",
        f"meanZ={skin['n_arr'][:,:,2].mean()/255.0:.2f} seam={seam_continuity_ratio(skin['n_arr']):.2f}",
    )
    place_panel(
        0, 3,
        skin_split,
        "1D. Skin 2x2 Tile (L) | Cavity+AO Bake (R)",
        f"sulcus=-{baked_stats['sulcus_darken_pct']:.0f}% crest=+{baked_stats['ridge_lift_pct']:.0f}% rDeep={baked_stats['deep_r_mean']:.2f}",
    )

    # Row 1: Antiox Respirator Gunmetal
    place_panel(
        1, 0,
        Image.fromarray(to_u8_rgb(gm_bc), mode="RGB"),
        "2A. Gunmetal — Base Color (1024)",
        f"mean=({gm_bc[:,:,0].mean():.2f},{gm_bc[:,:,1].mean():.2f},{gm_bc[:,:,2].mean():.2f}) seam={seam_continuity_ratio(gm_bc):.2f}",
    )
    place_panel(
        1, 1,
        make_orm_diag(gm_orm),
        "2B. Gunmetal — ORM (Top) | R & M (Bot)",
        f"R={gm_orm[:,:,1].mean():.2f}({np.percentile(gm_orm[:,:,1],5):.2f}-{np.percentile(gm_orm[:,:,1],95):.2f}) M={gm_orm[:,:,2].mean():.2f}",
    )
    place_panel(
        1, 2,
        Image.fromarray(gunmetal["n_arr"], mode="RGB"),
        "2C. Gunmetal — Normal +Y (1024)",
        f"meanZ={gunmetal['n_arr'][:,:,2].mean()/255.0:.2f} seam={seam_continuity_ratio(gunmetal['n_arr']):.2f}",
    )
    place_panel(
        1, 3,
        _make_2x2_tile_preview(to_u8_rgb(gm_bc), tile),
        "2D. Gunmetal — 2x2 Seamless Tile Check",
        f"AO={gm_orm[:,:,0].mean():.2f} M={gm_orm[:,:,2].min():.2f}..{gm_orm[:,:,2].max():.2f}",
    )

    # Row 2: Secondary Weathered Steel Trim
    place_panel(
        2, 0,
        Image.fromarray(to_u8_rgb(st_bc), mode="RGB"),
        "3A. Steel Trim — Base Color (512)",
        f"mean=({st_bc[:,:,0].mean():.2f},{st_bc[:,:,1].mean():.2f},{st_bc[:,:,2].mean():.2f}) seam={seam_continuity_ratio(st_bc):.2f}",
    )
    place_panel(
        2, 1,
        make_orm_diag(st_orm),
        "3B. Steel Trim — ORM (Top) | R & M (Bot)",
        f"R={st_orm[:,:,1].mean():.2f}({st_orm[:,:,1].min():.2f}-{st_orm[:,:,1].max():.2f}) M={st_orm[:,:,2].mean():.2f}",
    )
    place_panel(
        2, 2,
        Image.fromarray(steel["n_arr"], mode="RGB"),
        "3C. Steel Trim — Normal +Y (512)",
        f"meanZ={steel['n_arr'][:,:,2].mean()/255.0:.2f} seam={seam_continuity_ratio(steel['n_arr']):.2f}",
    )
    place_panel(
        2, 3,
        _make_2x2_tile_preview(to_u8_rgb(st_bc), tile),
        "3D. Steel Trim — 2x2 Seamless Tile Check",
        f"AO={st_orm[:,:,0].mean():.2f} M={st_orm[:,:,2].min():.2f}..{st_orm[:,:,2].max():.2f}",
    )

    # Row 3: Dark Anodized Carbon/Mesh Vent Grille + 1:1 Macro Crops
    place_panel(
        3, 0,
        Image.fromarray(to_u8_rgb(gr_bc), mode="RGB"),
        "4A. Vent Grille — Base Color (512)",
        f"mean=({gr_bc[:,:,0].mean():.2f},{gr_bc[:,:,1].mean():.2f},{gr_bc[:,:,2].mean():.2f}) seam={seam_continuity_ratio(gr_bc):.2f}",
    )
    place_panel(
        3, 1,
        make_orm_diag(gr_orm),
        "4B. Vent Grille — ORM (Top) | R & M (Bot)",
        f"R={gr_orm[:,:,1].mean():.2f}({gr_orm[:,:,1].min():.2f}-{gr_orm[:,:,1].max():.2f}) M={gr_orm[:,:,2].mean():.2f}",
    )
    place_panel(
        3, 2,
        Image.fromarray(grille["n_arr"], mode="RGB"),
        "4C. Vent Grille — Normal +Y (512)",
        f"meanZ={grille['n_arr'][:,:,2].mean()/255.0:.2f} seam={seam_continuity_ratio(grille['n_arr']):.2f}",
    )
    place_panel(
        3, 3,
        macro_quad,
        "4D. 1:1 Raw Pixel Macro Detail Crops",
        "100% pixel scale: Hide / Gunmetal / Steel / Grille",
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    return out_path


def paint_all_keldor_textures(out_dir: Path = DEFAULT_OUT_DIR) -> dict:
    t0 = time.perf_counter()
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"[paint_keldor_textures] Generating lossless PNG PBR set -> {out_dir}")
    skin = paint_keldor_skin(out_dir, size=1024)
    print(f"  + Skin (1024) done in {time.perf_counter() - t0:.2f}s")

    t1 = time.perf_counter()
    gunmetal = paint_keldor_gunmetal(out_dir, size=1024)
    print(f"  + Gunmetal (1024) done in {time.perf_counter() - t1:.2f}s")

    t2 = time.perf_counter()
    steel = paint_keldor_steel(out_dir, size=512)
    print(f"  + Steel Trim (512) done in {time.perf_counter() - t2:.2f}s")

    t3 = time.perf_counter()
    grille = paint_keldor_grille(out_dir, size=512)
    print(f"  + Vent Grille (512) done in {time.perf_counter() - t3:.2f}s")

    baked_test_bc, _, baked_stats = test_cavity_ao_baker(skin, out_dir)
    audit_path = build_contact_sheet(
        skin=skin,
        gunmetal=gunmetal,
        steel=steel,
        grille=grille,
        baked_test_bc=baked_test_bc,
        baked_stats=baked_stats,
        out_path=out_dir / "keldor_textures_audit.png",
    )

    print(f"\n[paint_keldor_textures] Complete in {time.perf_counter() - t0:.2f}s")
    print("=" * 78)
    print("PALETTE & PBR CHANNEL METRICS:")
    s_bc, s_r = skin["bc_arr"], skin["r_arr"]
    print(
        f"  Skin BC     : mean sRGB=({s_bc[:,:,0].mean():.3f}, {s_bc[:,:,1].mean():.3f}, {s_bc[:,:,2].mean():.3f}) "
        f"p05=({np.percentile(s_bc[:,:,0],5):.3f},{np.percentile(s_bc[:,:,1],5):.3f},{np.percentile(s_bc[:,:,2],5):.3f}) "
        f"p95=({np.percentile(s_bc[:,:,0],95):.3f},{np.percentile(s_bc[:,:,1],95):.3f},{np.percentile(s_bc[:,:,2],95):.3f}) "
        f"seam={seam_continuity_ratio(s_bc):.3f}"
    )
    print(
        f"  Skin R      : mean={s_r.mean():.3f} min={s_r.min():.3f} p05={np.percentile(s_r,5):.3f} "
        f"p95={np.percentile(s_r,95):.3f} max={s_r.max():.3f}"
    )
    print(
        f"  Skin Cavity : sulcus darkening={baked_stats['sulcus_darken_pct']:.1f}% "
        f"ridge lift=+{baked_stats['ridge_lift_pct']:.1f}% "
        f"r_deep={baked_stats['deep_r_mean']:.3f} r_ridge={baked_stats['ridge_r_mean']:.3f}"
    )
    gm_bc, gm_orm = gunmetal["bc_arr"], gunmetal["orm_arr"]
    print(
        f"  Gunmetal BC : mean sRGB=({gm_bc[:,:,0].mean():.3f}, {gm_bc[:,:,1].mean():.3f}, {gm_bc[:,:,2].mean():.3f}) "
        f"p05=({np.percentile(gm_bc[:,:,0],5):.3f},{np.percentile(gm_bc[:,:,1],5):.3f},{np.percentile(gm_bc[:,:,2],5):.3f}) "
        f"p95=({np.percentile(gm_bc[:,:,0],95):.3f},{np.percentile(gm_bc[:,:,1],95):.3f},{np.percentile(gm_bc[:,:,2],95):.3f}) "
        f"seam={seam_continuity_ratio(gm_bc):.3f}"
    )
    print(
        f"  Gunmetal ORM: AO={gm_orm[:,:,0].mean():.3f} ({gm_orm[:,:,0].min():.3f}-{gm_orm[:,:,0].max():.3f}) | "
        f"R={gm_orm[:,:,1].mean():.3f} (p05={np.percentile(gm_orm[:,:,1],5):.3f}, p95={np.percentile(gm_orm[:,:,1],95):.3f}) | "
        f"M={gm_orm[:,:,2].mean():.3f} (min={gm_orm[:,:,2].min():.3f}, p50={np.percentile(gm_orm[:,:,2],50):.3f}, max={gm_orm[:,:,2].max():.3f})"
    )
    st_bc, st_orm = steel["bc_arr"], steel["orm_arr"]
    print(
        f"  Steel BC    : mean sRGB=({st_bc[:,:,0].mean():.3f}, {st_bc[:,:,1].mean():.3f}, {st_bc[:,:,2].mean():.3f}) "
        f"seam={seam_continuity_ratio(st_bc):.3f}"
    )
    print(
        f"  Steel ORM   : AO={st_orm[:,:,0].mean():.3f} | "
        f"R={st_orm[:,:,1].mean():.3f} ({st_orm[:,:,1].min():.3f}-{st_orm[:,:,1].max():.3f}) | "
        f"M={st_orm[:,:,2].mean():.3f} ({st_orm[:,:,2].min():.3f}-{st_orm[:,:,2].max():.3f})"
    )
    gr_bc, gr_orm = grille["bc_arr"], grille["orm_arr"]
    print(
        f"  Grille BC   : mean sRGB=({gr_bc[:,:,0].mean():.3f}, {gr_bc[:,:,1].mean():.3f}, {gr_bc[:,:,2].mean():.3f}) "
        f"seam={seam_continuity_ratio(gr_bc):.3f}"
    )
    print(
        f"  Grille ORM  : AO={gr_orm[:,:,0].mean():.3f} | "
        f"R={gr_orm[:,:,1].mean():.3f} ({gr_orm[:,:,1].min():.3f}-{gr_orm[:,:,1].max():.3f}) | "
        f"M={gr_orm[:,:,2].mean():.3f} (struts p90={np.percentile(gr_orm[:,:,2],90):.3f})"
    )
    print(f"  Audit Sheet : {audit_path}")
    print("=" * 78)

    return {
        "skin": skin,
        "gunmetal": gunmetal,
        "steel": steel,
        "grille": grille,
        "audit": audit_path,
        "baked_stats": baked_stats,
    }


def main():
    parser = argparse.ArgumentParser(description="Paint Kel Dor PBR textures (lossless PNG).")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for PNG textures.")
    args = parser.parse_args()
    paint_all_keldor_textures(args.out_dir)


if __name__ == "__main__":
    main()
