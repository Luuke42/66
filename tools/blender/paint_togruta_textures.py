"""
Order 66: Fall of the Temple — Museum-Grade Togruta PBR Texture Painter (v1.32.0)
================================================================================
Generates calibrated lossless PNG PBR texture sets for the film-reference Togruta
Jedi head (MakeHuman hm08 face + seamless montrals/lekku + antique Akul-tooth
temple bronze circlet + weathered Akul ivory teeth), plus a comprehensive visual
self-audit contact sheet including a 3D rasterized check on the real MakeHuman
head_mh_female_caucasian.glb mesh.

Run with Blender's bundled Python:
    "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" ^
        "C:\\Users\\roese\\Documents\\Modding\\order66\\tools\\blender\\paint_togruta_textures.py"

UV Orientation Contract (for Blender 5.3 Sculptor & Godot 4.8 Forward+):
- togruta_face_{bc,r,n}.png (1024x1024): Exact MakeHuman hm08 atlas alignment
  (face rotated 90 deg CW on U=0.64..0.99, midline V=0.5168).
- togruta_lekku_{bc,r,n}.png (1024x1024): Mathematically seamless in U (0..1 wraps
  circumferentially). Along Blender UV V (bottom=0 -> top=1):
    * Blender V = 0.0 (PNG bottom row) = crown/brow transition
    * Blender V = 1.0 (PNG top row)    = pointed montral & lekku dusky tips (V > 0.78)
- togruta_bronze_{bc,r,n}.png (512x512): Seamless tileable antique engraved temple
  bronze (works with both strip UVs along the circlet and box/triplanar UVs).
- togruta_teeth_{bc,r}.png (512x512): Seamless in U. Along Blender UV V (bottom=0 -> top=1):
    * Blender V = 0.0 (PNG bottom row) = darker weathered root/gum bone
    * Blender V = 1.0 (PNG top row)    = warm polished ivory blade/tip
- All normal maps use OpenGL tangent space (+X right, +Y green-up, +Z out).
"""

from __future__ import annotations

import io
import json
import math
import os
import struct
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
REPO_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
HEADS_DIR = REPO_ROOT / "assets" / "characters" / "jedi_heads"
SRC_SKIN_JPG = HEADS_DIR / "head_mh_female_caucasian_mh_female_caucasian_skin.jpg"
SRC_SKIN_N_PNG = HEADS_DIR / "head_mh_female_caucasian_mh_female_caucasian_skin_n.png"
SRC_HEAD_GLB = HEADS_DIR / "head_mh_female_caucasian.glb"

OUT_DIR = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82"
    r"\scratch\v1320_togruta_tex"
)

# MakeHuman hm08 exact vertical midline (top-down V = y / H)
V_MID = 0.5168


# ---------------------------------------------------------------------------
# Fast Vectorized Noise, Filtering & Normal Map Utilities (NumPy + PIL only)
# ---------------------------------------------------------------------------
def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def gaussian_blur_2d(arr: np.ndarray, radius: float) -> np.ndarray:
    """Fast 2D Gaussian blur on float32 [H,W] or [H,W,C] via PIL (high precision)."""
    if radius <= 0.05:
        return arr.copy()
    if arr.ndim == 2:
        mn, mx = float(arr.min()), float(arr.max())
        if mx - mn < 1e-7:
            return arr.copy()
        scaled = (arr - mn) / (mx - mn)
        im = Image.fromarray(np.clip(scaled * 255.0, 0, 255).astype(np.uint8), mode="L")
        im_b = im.filter(ImageFilter.GaussianBlur(radius=radius))
        return (np.asarray(im_b, dtype=np.float32) / 255.0) * (mx - mn) + mn
    # Multi-channel: blur each channel via float-scaled uint8 (or RGB directly for 3ch)
    out = np.empty_like(arr, dtype=np.float32)
    for c in range(arr.shape[2]):
        out[:, :, c] = gaussian_blur_2d(arr[:, :, c], radius)
    return out


def periodic_value_noise_2d(
    h: int,
    w: int,
    freq_x: int,
    freq_y: int,
    seed: int,
    tile_x: bool = True,
    tile_y: bool = True,
) -> np.ndarray:
    """Smooth bicubic/quintic value noise on a [h, w] grid, optionally seamless in X and/or Y."""
    rng = np.random.default_rng(seed)
    fx = max(1, int(freq_x))
    fy = max(1, int(freq_y))
    grid = rng.random((fy + (0 if tile_y else 2), fx + (0 if tile_x else 2)), dtype=np.float32)

    u = np.linspace(0.0, fx, w, endpoint=False, dtype=np.float32)
    v = np.linspace(0.0, fy, h, endpoint=False, dtype=np.float32)
    x0 = np.floor(u).astype(np.int32)
    y0 = np.floor(v).astype(np.int32)
    tx = u - x0
    ty = v - y0
    # Quintic fade for C2 smoothness
    sx = tx * tx * tx * (tx * (tx * 6.0 - 15.0) + 10.0)
    sy = ty * ty * ty * (ty * (ty * 6.0 - 15.0) + 10.0)

    if tile_x:
        x0 = x0 % fx
        x1 = (x0 + 1) % fx
    else:
        x1 = x0 + 1
    if tile_y:
        y0 = y0 % fy
        y1 = (y0 + 1) % fy
    else:
        y1 = y0 + 1

    c00 = grid[y0[:, None], x0[None, :]]
    c10 = grid[y0[:, None], x1[None, :]]
    c01 = grid[y1[:, None], x0[None, :]]
    c11 = grid[y1[:, None], x1[None, :]]

    nx0 = c00 + (c10 - c00) * sx[None, :]
    nx1 = c01 + (c11 - c01) * sx[None, :]
    return (nx0 + (nx1 - nx0) * sy[:, None]).astype(np.float32)


def fbm_periodic(
    h: int,
    w: int,
    base_fx: int,
    base_fy: int,
    octaves: int = 5,
    persistence: float = 0.52,
    seed: int = 42,
    tile_x: bool = True,
    tile_y: bool = True,
) -> np.ndarray:
    """Multi-octave periodic fBm normalized to [0, 1]."""
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    fx, fy = base_fx, base_fy
    for o in range(octaves):
        acc += amp * periodic_value_noise_2d(h, w, fx, fy, seed + o * 131, tile_x=tile_x, tile_y=tile_y)
        norm += amp
        amp *= persistence
        fx = min(w // 2, fx * 2)
        fy = min(h // 2, fy * 2)
    return (acc / max(norm, 1e-6)).astype(np.float32)


def cellular_pore_noise(
    h: int, w: int, freq: int, seed: int, tile_x: bool = True, tile_y: bool = True
) -> np.ndarray:
    """Fast tiled organic pore/pebble cellular height field in [0, 1] via high-freq ridged fBm + Voronoi-like peaks."""
    n1 = periodic_value_noise_2d(h, w, freq, freq, seed, tile_x=tile_x, tile_y=tile_y)
    n2 = periodic_value_noise_2d(h, w, freq * 2, freq * 2, seed + 57, tile_x=tile_x, tile_y=tile_y)
    n3 = periodic_value_noise_2d(h, w, min(w // 2, freq * 4), min(h // 2, freq * 4), seed + 113, tile_x=tile_x, tile_y=tile_y)
    # Create rounded skin pebble bumps separated by fine pore dimples
    ridge1 = 1.0 - np.abs(n1 * 2.0 - 1.0)
    ridge2 = 1.0 - np.abs(n2 * 2.0 - 1.0)
    pores = (ridge1 * 0.48 + ridge2 * 0.34 + n3 * 0.18)
    # Emphasize dimple pits slightly
    return np.clip(pores ** 1.15, 0.0, 1.0).astype(np.float32)


def height_to_normal_gl(
    height: np.ndarray,
    strength: float = 2.0,
    wrap_x: bool = True,
    wrap_y: bool = True,
) -> np.ndarray:
    """
    Convert [H, W] float heightmap to OpenGL tangent-space normal map (+X right, +Y green-up, +Z out).
    Returns float32 [H, W, 3] in [0, 1].
    Note: image row y increases DOWNWARD (-Y in OpenGL).
    Therefore:
      dh/dx = (h(x+1) - h(x-1)) * 0.5  -> nx = -dh/dx * strength
      dh/dY_up = -dh/dy = -(h(y+1) - h(y-1)) * 0.5 -> ny = -dh/dY_up * strength = +dh/dy * strength
    """
    if wrap_x:
        hx_p = np.roll(height, -1, axis=1)
        hx_m = np.roll(height, 1, axis=1)
    else:
        hx_p = np.pad(height[:, 1:], ((0, 0), (0, 1)), mode="edge")
        hx_m = np.pad(height[:, :-1], ((0, 0), (1, 0)), mode="edge")
    if wrap_y:
        hy_p = np.roll(height, -1, axis=0)
        hy_m = np.roll(height, 1, axis=0)
    else:
        hy_p = np.pad(height[1:, :], ((0, 1), (0, 0)), mode="edge")
        hy_m = np.pad(height[:-1, :], ((1, 0), (0, 0)), mode="edge")

    # 3x3 Sobel-weighted gradient for cleaner anti-aliased slopes
    dh_dx = (hx_p - hx_m) * 0.5
    dh_dy = (hy_p - hy_m) * 0.5

    nx = -dh_dx * strength
    ny = +dh_dy * strength
    nz = np.ones_like(height, dtype=np.float32)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-12)
    out = np.stack([nx * inv_len * 0.5 + 0.5, ny * inv_len * 0.5 + 0.5, nz * inv_len * 0.5 + 0.5], axis=-1)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


def blend_normals_rnm(base_n: np.ndarray, detail_n: np.ndarray, detail_weight: float = 1.0) -> np.ndarray:
    """Reoriented Normal Mapping (RNM) blending two [H,W,3] [0..1] OpenGL tangent-space normal maps."""
    t = base_n * 2.0 - 1.0
    t = np.stack([t[:, :, 0], t[:, :, 1], t[:, :, 2] + 1.0], axis=-1)
    u = detail_n * 2.0 - 1.0
    u_xy = u[:, :, :2] * detail_weight
    u_z = np.sqrt(np.clip(1.0 - np.sum(u_xy * u_xy, axis=-1), 0.01, 1.0))
    u = np.stack([-u_xy[:, :, 0], -u_xy[:, :, 1], u_z], axis=-1)
    dot_tu = np.sum(t * u, axis=-1, keepdims=True)
    tz = np.maximum(t[:, :, 2:3], 1e-5)
    r = t * (dot_tu / tz) - u
    r_len = np.sqrt(np.sum(r * r, axis=-1, keepdims=True) + 1e-12)
    r = r / r_len
    return np.clip(r * 0.5 + 0.5, 0.0, 1.0).astype(np.float32)


def save_png_rgb(arr: np.ndarray, path: Path) -> None:
    u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="RGB").save(path, format="PNG", compress_level=6)


def save_png_gray(arr: np.ndarray, path: Path) -> None:
    u8 = np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="L").save(path, format="PNG", compress_level=6)


# ---------------------------------------------------------------------------
# Source Extraction from MakeHuman Assets / GLB
# ---------------------------------------------------------------------------
def load_source_makehuman_skin() -> tuple[np.ndarray, np.ndarray]:
    """
    Loads the pixel-aligned 1024x1024 MakeHuman female caucasian base skin RGB
    and 1024x1024 upsampled normal map. Uses sidecar textures if present, with
    direct binary GLB extraction fallback.
    """
    skin_im = None
    norm_im = None

    if SRC_SKIN_JPG.exists():
        skin_im = Image.open(SRC_SKIN_JPG).convert("RGB")
    if SRC_SKIN_N_PNG.exists():
        norm_im = Image.open(SRC_SKIN_N_PNG).convert("RGB")

    if (skin_im is None or norm_im is None) and SRC_HEAD_GLB.exists():
        with open(SRC_HEAD_GLB, "rb") as f:
            f.read(12)
            jlen, _ = struct.unpack("<II", f.read(8))
            gltf = json.loads(f.read(jlen).decode("utf-8"))
            blen, _ = struct.unpack("<II", f.read(8))
            blob = f.read(blen)
        for im in gltf.get("images", []):
            name = im.get("name", "").lower()
            bv = gltf["bufferViews"][im["bufferView"]]
            raw = blob[bv.get("byteOffset", 0) : bv.get("byteOffset", 0) + bv["byteLength"]]
            if skin_im is None and "skin" in name and not name.endswith("_n"):
                skin_im = Image.open(io.BytesIO(raw)).convert("RGB")
            elif norm_im is None and "skin_n" in name:
                norm_im = Image.open(io.BytesIO(raw)).convert("RGB")

    if skin_im is None:
        raise FileNotFoundError(f"Could not locate MakeHuman source skin in {HEADS_DIR}")

    if skin_im.size != (1024, 1024):
        skin_im = skin_im.resize((1024, 1024), Image.Resampling.LANCZOS)
    skin_arr = np.asarray(skin_im, dtype=np.float32) / 255.0

    if norm_im is not None:
        if norm_im.size != (1024, 1024):
            norm_im = norm_im.resize((1024, 1024), Image.Resampling.BICUBIC)
        norm_arr = np.asarray(norm_im, dtype=np.float32) / 255.0
    else:
        norm_arr = np.full((1024, 1024, 3), [0.5, 0.5, 1.0], dtype=np.float32)

    return skin_arr, norm_arr


# ---------------------------------------------------------------------------
# Analytical 4x-Supersampled Geometric Marking Rasterizer
# ---------------------------------------------------------------------------
def rasterize_symmetric_polygons(
    w: int,
    h: int,
    polys_uv: list[list[tuple[float, float]]],
    v_mid: float = V_MID,
    ss: int = 4,
    feather_px: float = 1.5,
) -> np.ndarray:
    """
    Rasterizes symmetric facial marking polygons specified in (U, dV) coordinates
    where dV >= 0 is lateral distance from V_MID, mirrored cleanly across V_MID
    for left (V = v_mid - dV) and right (V = v_mid + dV) sides at 4x supersampling.
    """
    sw, sh = w * ss, h * ss
    canvas = Image.new("L", (sw, sh), 0)
    draw = ImageDraw.Draw(canvas)

    for poly in polys_uv:
        # Left side (V = v_mid - dV)
        pts_l = [(u * sw, (v_mid - dv) * sh) for (u, dv) in poly]
        draw.polygon(pts_l, fill=255)
        # Right side (V = v_mid + dV)
        pts_r = [(u * sw, (v_mid + dv) * sh) for (u, dv) in poly]
        draw.polygon(pts_r, fill=255)

    down = canvas.resize((w, h), Image.Resampling.LANCZOS)
    if feather_px > 0.05:
        down = down.filter(ImageFilter.GaussianBlur(radius=feather_px))
    return np.asarray(down, dtype=np.float32) / 255.0


def build_curved_ribbon_poly(
    center_pts: list[tuple[float, float, float]],
    side_axis: str = "u",
) -> list[tuple[float, float]]:
    """
    Builds a smooth closed polygon from (u, dv, half_width) control samples.
    Uses local perpendicular normals in (U, dV) space so curved ribbons have
    crisp tapered ends and smooth uniform curvature.
    """
    n = len(center_pts)
    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for i in range(n):
        u, dv, hw = center_pts[i]
        if i == 0:
            du = center_pts[1][0] - u
            ddv = center_pts[1][1] - dv
        elif i == n - 1:
            du = u - center_pts[i - 1][0]
            ddv = dv - center_pts[i - 1][1]
        else:
            du = center_pts[i + 1][0] - center_pts[i - 1][0]
            ddv = center_pts[i + 1][1] - center_pts[i - 1][1]
        length = math.hypot(du, ddv) + 1e-9
        nu, ndv = -ddv / length, du / length
        upper.append((u + nu * hw, dv + ndv * hw))
        lower.append((u - nu * hw, dv - ndv * hw))
    return upper + list(reversed(lower))


def catmull_rom_samples(
    ctrl: list[tuple[float, float, float]], steps_per_seg: int = 12
) -> list[tuple[float, float, float]]:
    """Smooth Catmull-Rom interpolation of (u, dv, half_width) points."""
    pts = [ctrl[0]] + list(ctrl) + [ctrl[-1]]
    out: list[tuple[float, float, float]] = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        n_steps = steps_per_seg if i < len(pts) - 3 else steps_per_seg + 1
        for s in range(n_steps):
            t = s / float(steps_per_seg)
            t2, t3 = t * t, t * t * t
            vals = []
            for k in range(3):
                v = 0.5 * (
                    (2.0 * p1[k])
                    + (-p0[k] + p2[k]) * t
                    + (2.0 * p0[k] - 5.0 * p1[k] + 4.0 * p2[k] - p3[k]) * t2
                    + (-p0[k] + 3.0 * p1[k] - 3.0 * p2[k] + p3[k]) * t3
                )
                vals.append(v)
            out.append((vals[0], vals[1], max(0.0, vals[2])))
    return out


# ---------------------------------------------------------------------------
# 1. Togruta Face PBR Generator (1024x1024)
# ---------------------------------------------------------------------------
def generate_togruta_face(out_dir: Path) -> dict[str, dict]:
    W = H = 1024
    src_rgb, src_n = load_source_makehuman_skin()

    # Top-down UV coordinates: U = x / W (horizontal), V = y / H (vertical)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    U = (xx + 0.5) / float(W)
    V = (yy + 0.5) / float(H)
    dV = np.abs(V - V_MID)

    # ------------------------------------------------------------------
    # Step A: Analyze source luminance, lip mask, eye mask & erase scalp stubble
    # ------------------------------------------------------------------
    src_lum = (0.2126 * src_rgb[:, :, 0] + 0.7152 * src_rgb[:, :, 1] + 0.0722 * src_rgb[:, :, 2]).astype(np.float32)

    # Multi-scale organic skin noise for clean scalp replacement & living pores
    n_macro = fbm_periodic(H, W, 10, 10, octaves=4, persistence=0.55, seed=701)
    n_meso = fbm_periodic(H, W, 36, 36, octaves=4, persistence=0.50, seed=709)
    n_pores = cellular_pore_noise(H, W, 96, seed=719)
    n_micro = fbm_periodic(H, W, 160, 160, octaves=3, persistence=0.50, seed=733)

    # Clean cheek reference luminance from source Caucasian skin
    cheek_ref_lum = float(src_lum[int(0.45 * H) : int(0.48 * H), int(0.855 * W) : int(0.880 * W)].mean())

    # Identify MakeHuman scalp hair-stubble zone cleanly:
    # - Crown to forehead hairline: U = 0.64..0.795 along midline, curving slightly forward at temples
    # - Behind ears / nape hair stubble: dV > 0.145, U < 0.91 (carefully sparing face & ears!)
    hairline_u = 0.798 + 0.022 * smoothstep(0.045, 0.115, dV)
    scalp_forehead_mask = (1.0 - smoothstep(hairline_u - 0.022, hairline_u + 0.012, U)) * smoothstep(0.60, 0.64, U)
    # Side/rear scalp stubble outside temples/behind ears (ears live at U=0.825..0.858, dV=0.130..0.168)
    ear_protect = np.exp(-(((U - 0.842) / 0.022) ** 2 + ((dV - 0.148) / 0.022) ** 2))
    scalp_rear_mask = (
        smoothstep(0.118, 0.155, dV)
        * (1.0 - smoothstep(0.895, 0.935, U))
        * smoothstep(0.60, 0.65, U)
        * (1.0 - np.clip(ear_protect * 1.4, 0.0, 1.0))
    )
    stubble_mask = np.clip(np.maximum(scalp_forehead_mask, scalp_rear_mask), 0.0, 1.0)
    stubble_mask = gaussian_blur_2d(stubble_mask, 3.0)

    # Clean forehead/scalp luminance (subtle organic shading + skin grain, ZERO grey hair-dot speckle!)
    clean_forehead_lum = (
        cheek_ref_lum * (0.985 + 0.025 * (n_macro - 0.5) + 0.014 * (n_meso - 0.5) + 0.012 * (n_pores - 0.5))
        - 0.035 * smoothstep(0.79, 0.67, U)  # gentle crown falloff
    ).astype(np.float32)

    # Also protect face island from torso/background contamination (U < 0.65)
    face_island_mask = smoothstep(0.635, 0.665, U) * (1.0 - smoothstep(0.36, 0.42, dV))
    # Exclude bottom-right inner mouth island (U=0.74..0.94, V=0.84..1.00) & watermark (U>0.955, V>0.78)
    inner_mouth_mask = smoothstep(0.74, 0.76, U) * (1.0 - smoothstep(0.93, 0.95, U)) * smoothstep(0.84, 0.87, V)
    eye_socket_island = (1.0 - smoothstep(0.155, 0.175, U)) * smoothstep(0.35, 0.37, V) * (1.0 - smoothstep(0.455, 0.475, V))
    watermark_mask = smoothstep(0.955, 0.968, U) * smoothstep(0.78, 0.81, V)

    # Replace scalp stubble & watermark cleanly in luminance
    lum_clean = src_lum * (1.0 - stubble_mask) + clean_forehead_lum * stubble_mask
    lum_clean = lum_clean * (1.0 - watermark_mask) + cheek_ref_lum * watermark_mask

    # Split clean luminance into macro anatomical shading + crisp photographic pores
    lum_blur = gaussian_blur_2d(lum_clean, 3.2)
    pore_detail = (lum_clean - lum_blur) * (1.0 - 0.75 * stubble_mask)
    rel_shade = np.clip(lum_blur / max(cheek_ref_lum, 1e-4), 0.32, 1.18)

    # ------------------------------------------------------------------
    # Step B: Subsurface-Calibrated Godot Forward+ Terracotta Albedo (v1.32.1 Vulkan-Tuned)
    # ------------------------------------------------------------------
    # Deepened burnt terracotta sRGB stops calibrated for Godot tonemap_exposure=1.38 + saber lights:
    # stays deeply warm saturated terracotta-orange (NEVER pale peach-yellow under HDR exposure!).
    COL_DEEP_SHADOW = np.array([0.19, 0.055, 0.025], dtype=np.float32)  # nostrils / deep creases
    COL_SHADOW = np.array([0.30, 0.095, 0.045], dtype=np.float32)       # orbital / cheekbone / jaw shade
    COL_MID = np.array([0.45, 0.155, 0.068], dtype=np.float32)          # rich burnt terracotta-orange
    COL_HIGH = np.array([0.505, 0.185, 0.082], dtype=np.float32)        # warm cheekbone / nose lift

    skin = np.zeros((H, W, 3), dtype=np.float32)
    # Piecewise smooth color ramp preserving warm SSS saturation in shadows
    t_deep = smoothstep(0.38, 0.76, rel_shade)
    t_mid = smoothstep(0.76, 1.00, rel_shade)
    t_hi = smoothstep(1.00, 1.14, rel_shade)

    base_ramp = COL_DEEP_SHADOW[None, None, :] * (1.0 - t_deep[:, :, None]) + COL_SHADOW[None, None, :] * t_deep[:, :, None]
    base_ramp = base_ramp * (1.0 - t_mid[:, :, None]) + COL_MID[None, None, :] * t_mid[:, :, None]
    skin = base_ramp * (1.0 - t_hi[:, :, None]) + COL_HIGH[None, None, :] * t_hi[:, :, None]

    # Inject preserved MakeHuman photographic pore micro-contrast + fine living skin grain
    pore_mod = 1.0 + pore_detail * 1.15 + (n_pores - 0.5) * 0.032 + (n_micro - 0.5) * 0.022
    # Subtle warm organic capillary/melanin hue micro-mottling (very natural close-up realism)
    mottle_r = (n_meso - 0.5) * 0.018 + (n_macro - 0.5) * 0.014
    mottle_g = (n_meso - 0.5) * 0.008 - (n_macro - 0.5) * 0.004
    mottle_b = -(n_meso - 0.5) * 0.005
    skin[:, :, 0] = skin[:, :, 0] * pore_mod + mottle_r
    skin[:, :, 1] = skin[:, :, 1] * pore_mod + mottle_g
    skin[:, :, 2] = skin[:, :, 2] * pore_mod + mottle_b

    # ------------------------------------------------------------------
    # Step C: Art-Directed Film-Reference Facial Contouring, Lash Line & Lips
    # ------------------------------------------------------------------
    # 1. Warm cheekbone, nose bridge/tip, forehead center & chin highlights -> COL_HIGH
    hl_cheek = np.exp(-(((U - 0.863) / 0.018) ** 2 + ((dV - 0.044) / 0.020) ** 2))
    hl_nose = np.exp(-(((U - 0.864) / 0.018) ** 2 + (dV / 0.0085) ** 2))
    hl_forehead = np.exp(-(((U - 0.806) / 0.018) ** 2 + (dV / 0.028) ** 2))
    hl_chin = np.exp(-(((U - 0.928) / 0.011) ** 2 + (dV / 0.014) ** 2))
    hl_mask = np.clip(hl_cheek * 0.45 + hl_nose * 0.50 + hl_forehead * 0.30 + hl_chin * 0.38, 0.0, 0.65)
    skin = skin * (1.0 - hl_mask[:, :, None]) + (COL_HIGH[None, None, :] * pore_mod[:, :, None]) * hl_mask[:, :, None]

    # 2. Deeper warm umber shading in orbital sockets, under-brows, cheekbones, nostrils & jaw contour
    sh_orbit_upper = np.exp(-(((U - 0.831) / 0.0090) ** 2 + ((dV - 0.032) / 0.021) ** 2))
    sh_inner_canthus = np.exp(-(((U - 0.840) / 0.0085) ** 2 + ((dV - 0.016) / 0.0085) ** 2))
    sh_under_eye = np.exp(-(((U - 0.848) / 0.0075) ** 2 + ((dV - 0.033) / 0.019) ** 2))
    sh_nostril = np.exp(-(((U - 0.878) / 0.006) ** 2 + ((dV - 0.010) / 0.007) ** 2))
    sh_nose_side = np.exp(-(((U - 0.862) / 0.014) ** 2 + ((dV - 0.014) / 0.007) ** 2))
    sh_sub_cheek = np.exp(-(((U - 0.896) / 0.021) ** 2 + ((dV - 0.056) / 0.021) ** 2))
    sh_under_lip = np.exp(-(((U - 0.916) / 0.005) ** 2 + (dV / 0.014) ** 2))
    sh_jaw = np.exp(-(((U - 0.952) / 0.022) ** 2 + (dV / 0.075) ** 2))
    sh_mask = np.clip(
        sh_orbit_upper * 0.56
        + sh_inner_canthus * 0.60
        + sh_under_eye * 0.32
        + sh_nostril * 0.65
        + sh_nose_side * 0.32
        + sh_sub_cheek * 0.35
        + sh_under_lip * 0.46
        + sh_jaw * 0.42,
        0.0,
        0.82,
    )
    skin = skin * (1.0 - sh_mask[:, :, None]) + (COL_SHADOW[None, None, :] * pore_mod[:, :, None]) * sh_mask[:, :, None]

    # 3. Grounded darker lash-line framing tightly hugging eye rims (U=0.833..0.845, V~0.483/0.551)
    # Combine pixel-aligned source eye-rim darkness with subtle feathered upper/outer lash curves
    eye_roi = np.exp(-(((U - 0.839) / 0.011) ** 2 + ((dV - 0.035) / 0.024) ** 2))
    src_eye_dark = smoothstep(0.54, 0.26, src_lum) * eye_roi
    # Upper lash line arch + subtle outer lower lash rim for expressive, grounded eyes
    u_upper_arch = 0.8342 + 0.0045 * ((dV - 0.035) / 0.018) ** 2
    u_lower_arch = 0.8438 - 0.0025 * ((dV - 0.035) / 0.018) ** 2
    eye_span = smoothstep(0.016, 0.021, dV) * (1.0 - smoothstep(0.049, 0.054, dV))
    upper_lash = np.exp(-(((U - u_upper_arch) / 0.0023) ** 2)) * eye_span
    lower_lash = np.exp(-(((U - u_lower_arch) / 0.0020) ** 2)) * eye_span * smoothstep(0.023, 0.042, dV) * 0.42
    lash_mask = np.clip(np.maximum(src_eye_dark * 0.68, upper_lash * 0.72 + lower_lash), 0.0, 0.80)
    lash_mask = gaussian_blur_2d(lash_mask, 1.15)
    COL_LASH = np.array([0.095, 0.034, 0.022], dtype=np.float32)
    skin = skin * (1.0 - lash_mask[:, :, None]) + COL_LASH[None, None, :] * lash_mask[:, :, None]

    # 4. Rich deep burgundy-terracotta lips (tightly aligned to MakeHuman vermilion border: U=0.892..0.912, dV<=0.022)
    src_redness = src_rgb[:, :, 0] - 0.5 * (src_rgb[:, :, 1] + src_rgb[:, :, 2])
    lip_roi = (
        smoothstep(0.889, 0.894, U)
        * (1.0 - smoothstep(0.911, 0.915, U))
        * (1.0 - smoothstep(0.017, 0.023, dV))
    )
    # Extract actual MakeHuman vermilion lip shape from redness + refined Cupid's bow cushion
    lip_from_src = smoothstep(0.225, 0.265, src_redness) * lip_roi
    u_lip_top = 0.8935 + 0.0036 * ((dV / 0.020) ** 2) + 0.0016 * np.exp(-((dV / 0.0032) ** 2))
    u_lip_bot = 0.9102 - 0.0068 * ((dV / 0.020) ** 2)
    lip_ana = (
        smoothstep(u_lip_top - 0.0018, u_lip_top + 0.0018, U)
        * (1.0 - smoothstep(u_lip_bot - 0.0018, u_lip_bot + 0.0018, U))
        * (1.0 - smoothstep(0.016, 0.022, dV))
    )
    lip_mask = gaussian_blur_2d(np.clip(lip_from_src * 0.55 + lip_ana * 0.72, 0.0, 1.0), 1.1)

    COL_LIP_BASE = np.array([0.275, 0.088, 0.072], dtype=np.float32)    # rich deep burgundy-terracotta lips
    COL_LIP_UPPER = np.array([0.225, 0.068, 0.058], dtype=np.float32)   # softly shaded upper lip
    COL_LIP_SHEEN = np.array([0.325, 0.108, 0.088], dtype=np.float32)   # subtle lower-lip warmth (zero glare)
    COL_LIP_SEAM = np.array([0.135, 0.040, 0.036], dtype=np.float32)    # crisp lip parting crease

    upper_lip_w = 1.0 - smoothstep(0.8975, 0.9010, U)
    lower_lip_hl = np.exp(-(((U - 0.9045) / 0.0036) ** 2 + (dV / 0.011) ** 2))
    lip_seam = np.exp(-(((U - 0.8994) / 0.0013) ** 2)) * (1.0 - smoothstep(0.015, 0.021, dV))
    lip_col = (
        COL_LIP_BASE[None, None, :] * (1.0 - upper_lip_w[:, :, None] * 0.50)
        + COL_LIP_UPPER[None, None, :] * (upper_lip_w[:, :, None] * 0.50)
    )
    lip_col = lip_col * (1.0 - lower_lip_hl[:, :, None] * 0.42) + COL_LIP_SHEEN[None, None, :] * (lower_lip_hl[:, :, None] * 0.42)
    lip_col = lip_col * (1.0 - lip_seam[:, :, None] * 0.60) + COL_LIP_SEAM[None, None, :] * (lip_seam[:, :, None] * 0.60)
    lip_col *= (0.94 + 0.09 * (src_lum[:, :, None] / max(cheek_ref_lum, 1e-4)) + (n_micro[:, :, None] - 0.5) * 0.03)
    skin = skin * (1.0 - lip_mask[:, :, None]) + lip_col * lip_mask[:, :, None]

    # ------------------------------------------------------------------
    # Step D: Clean Uniform Neck / Torso / Background (ZERO markings in U < 0.72!)
    # ------------------------------------------------------------------
    # Clean terracotta neck/torso fill with subtle organic pores & soft throat shadow
    neck_clean = np.empty((H, W, 3), dtype=np.float32)
    neck_grain = 1.0 + (n_pores - 0.5) * 0.028 + (n_meso - 0.5) * 0.020 + (n_macro - 0.5) * 0.016
    neck_clean[:, :, 0] = COL_MID[0] * 0.985 * neck_grain
    neck_clean[:, :, 1] = COL_MID[1] * 0.980 * neck_grain
    neck_clean[:, :, 2] = COL_MID[2] * 0.980 * neck_grain

    # Gentle anatomical throat hollow shading across the MakeHuman neck UV zone (U=0.27..0.52, V=0.03..0.28)
    throat_sh = np.exp(-(((U - 0.395) / 0.085) ** 2 + ((V - 0.12) / 0.095) ** 2))
    neck_clean = neck_clean * (1.0 - throat_sh[:, :, None] * 0.18) + COL_SHADOW[None, None, :] * (throat_sh[:, :, None] * 0.18)

    # Blend seamlessly: face island keeps photographic terracotta head, everything outside U<0.655 uses clean neck_clean
    # Keep inner mouth & eye socket islands as deep warm mucosal terracotta-crimson
    head_keep = smoothstep(0.640, 0.675, U) * (1.0 - inner_mouth_mask) * (1.0 - watermark_mask)
    skin = neck_clean * (1.0 - head_keep[:, :, None]) + skin * head_keep[:, :, None]

    COL_MUCOSA = np.array([0.25, 0.078, 0.065], dtype=np.float32)
    mucosa_mask = np.clip(inner_mouth_mask + eye_socket_island, 0.0, 1.0)
    skin = skin * (1.0 - mucosa_mask[:, :, None]) + (COL_MUCOSA[None, None, :] * (0.85 + 0.25 * rel_shade[:, :, None])) * mucosa_mask[:, :, None]

    # ------------------------------------------------------------------
    # Step E: Crisp Film-Reference Togruta Facial Markings (Matte Parchment-Ivory 0.62, 0.54, 0.45)
    # ------------------------------------------------------------------
    # Sleek, refined, high-precision symmetrical geometric shapes closely matching
    # ref_togruta_turnaround_1798450286172.jpg (verified directly on 3D MakeHuman mesh):
    #
    # 1. Twin symmetrical forehead geometric crown bands (U=0.782..0.822, dV=0.007..0.036)
    #    Cohesive sculpted geometric crown motif matching ref_togruta_turnaround:
    #    sweeps cleanly from under circlet hairline down to pointed inner-brow tips with
    #    a crisp geometric outer chevron-notch and clean vertical midline channel.
    poly_forehead_band = [
        (0.7820, 0.0072),   # top inner (tucks cleanly beneath Akul-tooth circlet apex)
        (0.7820, 0.0355),   # top outer crown flare
        (0.7885, 0.0340),   # upper outer temple shoulder
        (0.7955, 0.0245),   # clean diagonal taper into mid-notch
        (0.7990, 0.0168),   # crisp outer V-notch inner apex
        (0.8058, 0.0285),   # sleek lower geometric chevron wing!
        (0.8098, 0.0255),   # sharp lower wing bevel
        (0.8152, 0.0162),   # graceful lower taper toward glabella
        (0.8220, 0.0085),   # pointed tip above inner brow
        (0.8220, 0.0062),   # inner tip edge
        (0.8115, 0.0070),   # crisp inner vertical spine
        (0.8030, 0.0108),   # subtle inner diamond facet flanking center bridge
        (0.7945, 0.0068),   # upper inner spine
    ]
    # Negative terracotta diamond cutout inside upper forehead lobe for ultra-refined film silhouette
    poly_forehead_cutout = [
        (0.7862, 0.0178),
        (0.7905, 0.0255),
        (0.7948, 0.0175),
        (0.7902, 0.0128),
    ]

    # 2. Arched delicate brow markings (U=0.815..0.824, dV=0.018..0.054)
    #    Refined slender arch floating cleanly ABOVE the 3D eyebrows & eyes (ZERO overlap!)
    brow_ctrl = [
        (0.8218, 0.0180, 0.0005),  # delicate inner tip above inner brow
        (0.8172, 0.0255, 0.0014),  # sleek rising arch
        (0.8152, 0.0355, 0.0017),  # graceful apex cleanly above brow peak
        (0.8172, 0.0455, 0.0013),  # refined outer sweep
        (0.8218, 0.0535, 0.0005),  # razor-fine outer temple tail
    ]
    poly_brow_arch = build_curved_ribbon_poly(catmull_rom_samples(brow_ctrl, steps_per_seg=12))

    # 3. Sweeping angular cheekbone markings (U=0.845..0.896, dV=0.044..0.072)
    #    Sleek film-reference curved cheek blade sweeping from outer temple down cheek
    #    with a crisp inner geometric step notch!
    poly_cheek_blade = [
        (0.8445, 0.0725),   # high outer temple start (tucks right under circlet cheek tab!)
        (0.8535, 0.0685),   # sleek upper zygomatic sweep
        (0.8632, 0.0608),   # crisp outer cheekbone corner
        (0.8685, 0.0642),   # delicate subtle outer-rear spur (matches 3/4 & profile!)
        (0.8708, 0.0615),   # fine spur underside
        (0.8682, 0.0552),   # rejoin slender lower cheek blade
        (0.8825, 0.0512),   # long graceful mid-cheek taper
        (0.8965, 0.0468),   # razor-fine lower cheek needle tip
        (0.8965, 0.0458),   # inner tip edge
        (0.8818, 0.0484),   # slender blade inner spine
        (0.8692, 0.0510),   # crisp inner geometric step notch!
        (0.8632, 0.0455),   # clean forward cheekbone corner
        (0.8555, 0.0555),   # sleek upper inner edge (generous clearance below outer eye!)
        (0.8462, 0.0682),   # top inner temple taper
    ]

    # 4. Twin slender chin accent lines (U=0.925..0.941, dV=0.006..0.015)
    #    Cleanly seated on the lower chin boss with bare terracotta cleft below lower lip!
    chin_ctrl = [
        (0.9255, 0.0068, 0.0005),  # crisp upper point cleanly below mentolabial cleft
        (0.9302, 0.0086, 0.0012),  # sleek upper chin curve
        (0.9356, 0.0114, 0.0011),  # lower chin contour
        (0.9408, 0.0145, 0.0005),  # delicate tapered tip wrapping lower chin
    ]
    poly_chin_line = build_curved_ribbon_poly(catmull_rom_samples(chin_ctrl, steps_per_seg=12))

    mark_mask = rasterize_symmetric_polygons(
        W,
        H,
        [poly_forehead_band, poly_brow_arch, poly_cheek_blade, poly_chin_line],
        v_mid=V_MID,
        ss=4,
        feather_px=1.25,
    )
    # Carve refined negative terracotta diamond accent inside forehead crown band
    cutout_mask = rasterize_symmetric_polygons(W, H, [poly_forehead_cutout], v_mid=V_MID, ss=4, feather_px=1.15)
    mark_mask = np.clip(mark_mask * (1.0 - cutout_mask), 0.0, 1.0)
    # Hard safety guard: ZERO white markings anywhere in U < 0.72 or over eye opening!
    mark_mask *= smoothstep(0.76, 0.78, U)
    eye_exclude = np.exp(-(((U - 0.839) / 0.0075) ** 2 + ((dV - 0.035) / 0.019) ** 2))
    mark_mask *= (1.0 - smoothstep(0.35, 0.75, eye_exclude))

    # Subtle biological pigment modulation: skin pore micro-grain + organic skin translucency
    pigment_grain = 0.94 + 0.08 * (n_pores - 0.5) + 0.05 * pore_detail + 0.04 * (n_micro - 0.5)
    # Calm matte parchment-ivory (0.62, 0.54, 0.45) — crisp contrast against deep terracotta, ZERO HDR bloom!
    COL_IVORY = np.array([0.62, 0.54, 0.45], dtype=np.float32)
    ivory_shaded = (
        COL_IVORY[None, None, :]
        * (0.88 + 0.13 * np.clip(rel_shade, 0.62, 1.10))[:, :, None]
        * pigment_grain[:, :, None]
    )
    # Natural ~88% peak biological opacity so subtle living terracotta warmth breathes underneath
    mark_alpha = np.clip(mark_mask * 0.88, 0.0, 0.88)
    skin = skin * (1.0 - mark_alpha[:, :, None]) + ivory_shaded * mark_alpha[:, :, None]
    skin = np.clip(skin, 0.0, 1.0)

    # ------------------------------------------------------------------
    # Step F: Face Roughness Map (1024x1024) — Matte Organic Skin (0.58-0.68, lips 0.42)
    # ------------------------------------------------------------------
    # Strictly matte organic skin 0.58..0.68 across cheeks/forehead/nose/neck (ZERO wet nose glare!)
    rough = 0.625 + (n_pores - 0.5) * 0.055 + (n_meso - 0.5) * 0.045 + (n_macro - 0.5) * 0.035
    rough -= hl_cheek * 0.025
    rough += sh_jaw * 0.040
    rough += mark_alpha * 0.040
    rough = np.clip(rough, 0.58, 0.68)
    # Calm natural lips at 0.42 (zero shiny wet plastic lip glare!)
    rough = rough * (1.0 - lip_mask) + (0.42 + (n_micro - 0.5) * 0.025) * lip_mask
    rough = rough * (1.0 - lash_mask * 0.25) + 0.56 * (lash_mask * 0.25)
    rough = np.clip(rough, 0.40, 0.68).astype(np.float32)

    # ------------------------------------------------------------------
    # Step G: Face Normal Map (1024x1024, OpenGL +Y green-up)
    # ------------------------------------------------------------------
    # Clean source MakeHuman normal in scalp stubble & watermark zones (neutral [0.5, 0.5, 1.0])
    neutral_n = np.full((H, W, 3), [0.5, 0.5, 1.0], dtype=np.float32)
    clean_n_mask = np.clip(stubble_mask + watermark_mask + (1.0 - head_keep), 0.0, 1.0)
    base_n = src_n * (1.0 - clean_n_mask[:, :, None]) + neutral_n * clean_n_mask[:, :, None]

    # Fine organic facial skin pore micro-heightfield + subtle vertical lip micro-lines
    # Notice: lips are rotated 90 deg CW in UV, so vertical lip creases run along U!
    lip_creases = np.sin(V * 2.0 * math.pi * 165.0 + n_meso * 3.5) * 0.5 + 0.5
    pore_height = (
        n_pores * 0.52
        + n_micro * 0.28
        + n_meso * 0.20
    ) * (1.0 - 0.5 * lip_mask) + (lip_creases * 0.72 + n_micro * 0.28) * lip_mask
    # Subtler pores on eyelids/forehead, richer organic texture on cheeks/nose/chin
    pore_strength = 1.45 - 0.55 * eye_roi + 0.75 * lip_mask
    micro_n = height_to_normal_gl(pore_height, strength=1.55, wrap_x=False, wrap_y=False)
    # Modulate micro normal XY by local pore_strength
    micro_n_mod = micro_n.copy()
    micro_n_mod[:, :, 0] = 0.5 + (micro_n[:, :, 0] - 0.5) * (pore_strength / 1.55)
    micro_n_mod[:, :, 1] = 0.5 + (micro_n[:, :, 1] - 0.5) * (pore_strength / 1.55)

    face_n = blend_normals_rnm(base_n, micro_n_mod, detail_weight=0.85)

    # Save lossless PNGs
    save_png_rgb(skin, out_dir / "togruta_face_bc.png")
    save_png_gray(rough, out_dir / "togruta_face_r.png")
    save_png_rgb(face_n, out_dir / "togruta_face_n.png")

    # Compute verification metrics (clean unmarked cheek patch at U=0.862..0.882, V=0.478..0.495)
    cheek_sample = skin[int(0.478 * H) : int(0.495 * H), int(0.862 * W) : int(0.882 * W)]
    lip_sample = skin[lip_mask > 0.75]
    mark_sample = skin[mark_alpha > 0.70]
    neck_sample = skin[int(0.10 * H) : int(0.45 * H), int(0.28 * W) : int(0.50 * W)]
    left_max_white = float((skin[:, : int(0.72 * W)].min(axis=2) > 0.45).sum())
    eye_mark_max = float(mark_alpha[int(0.472 * H) : int(0.494 * H), int(0.835 * W) : int(0.844 * W)].max())

    return {
        "face": {
            "cheek_srgb_mean": [round(float(x), 3) for x in cheek_sample.mean((0, 1))],
            "lip_srgb_mean": [round(float(x), 3) for x in lip_sample.mean(0)] if len(lip_sample) else [],
            "marking_srgb_mean": [round(float(x), 3) for x in mark_sample.mean(0)] if len(mark_sample) else [],
            "marking_srgb_max": [round(float(x), 3) for x in mark_sample.max(0)] if len(mark_sample) else [],
            "neck_srgb_mean": [round(float(x), 3) for x in neck_sample.mean((0, 1))],
            "white_pixels_u_lt_072": int(left_max_white),
            "eye_marking_overlap_max": round(eye_mark_max, 4),
            "rough_cheek_mean": round(float(rough[int(0.478 * H) : int(0.495 * H), int(0.862 * W) : int(0.882 * W)].mean()), 3),
            "rough_lip_mean": round(float(rough[lip_mask > 0.75].mean()), 3),
            "normal_z_min": round(float(face_n[:, :, 2].min()), 3),
        }
    }


# ---------------------------------------------------------------------------
# 2. Montral & Lekku Skin PBR Generator (1024x1024, Seamless in U)
# ---------------------------------------------------------------------------
def generate_togruta_lekku(out_dir: Path) -> dict[str, dict]:
    W = H = 1024

    # U wraps circumferentially [0, 1) (mathematically seamless!)
    # V_bl = 0 at PNG bottom (crown/brow transition) -> V_bl = 1 at PNG top (pointed tips)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    U = (xx + 0.5) / float(W)
    V_bl = 1.0 - (yy + 0.5) / float(H)  # 0 = crown/brow (bottom), 1 = pointed tips (top)

    # Periodic multi-scale noises (100% seamless in U!)
    n_warp_lo = fbm_periodic(H, W, 3, 4, octaves=4, persistence=0.55, seed=1103, tile_x=True, tile_y=False)
    n_warp_md = fbm_periodic(H, W, 8, 10, octaves=4, persistence=0.52, seed=1117, tile_x=True, tile_y=False)
    n_fork_mask = fbm_periodic(H, W, 4, 6, octaves=3, persistence=0.55, seed=1129, tile_x=True, tile_y=False)
    n_mottle = fbm_periodic(H, W, 6, 8, octaves=5, persistence=0.58, seed=1151, tile_x=True, tile_y=False)
    n_dapple = fbm_periodic(H, W, 28, 32, octaves=4, persistence=0.56, seed=1171, tile_x=True, tile_y=False)
    n_pores = cellular_pore_noise(H, W, 80, seed=1193, tile_x=True, tile_y=False)
    n_micro = fbm_periodic(H, W, 160, 160, octaves=3, persistence=0.50, seed=1213, tile_x=True, tile_y=False)

    # ------------------------------------------------------------------
    # Organic Forking & Tapering Tiger-Stripe Pattern (NOT rigid sine waves!)
    # ------------------------------------------------------------------
    # Slight compression of stripe spacing toward tips (V_bl -> 1) like natural tapering montrals/lekku
    v_stretched = V_bl + 0.16 * (V_bl ** 2.2)

    # Organic undulating curvature around circumference (periodic in U!)
    ang_u = 2.0 * math.pi * U
    arch_wave = (
        0.042 * np.sin(ang_u * 2.0 + 0.4)
        + 0.022 * np.cos(ang_u * 3.0 - 0.9)
        + (n_warp_lo - 0.5) * 0.175
        + (n_warp_md - 0.5) * 0.058
    )

    # Primary band phase (~7.2 bold tiger stripes along length)
    band_freq = 7.2
    phase_main = (v_stretched + arch_wave) * band_freq

    # Variable band width & organic pinching/tapering along U
    width_mod = (n_mottle - 0.5) * 0.28 + 0.14 * np.sin(ang_u * 2.0 + V_bl * 4.5)
    raw_main = np.cos(2.0 * math.pi * phase_main) + width_mod + 0.06

    # Clean organic Y-forking tiger-stripe branches (attached cleanly to main stripes, zero floating smudges!)
    fork_shift = 0.26 * np.sin(ang_u * 2.0 + (n_warp_lo - 0.5) * 2.2)
    phase_fork = (v_stretched + arch_wave * 1.12) * band_freq + fork_shift
    fork_env = smoothstep(0.52, 0.76, n_fork_mask) * smoothstep(0.12, 0.28, V_bl)
    raw_fork = np.cos(2.0 * math.pi * phase_fork) + width_mod * 0.65 - 0.04

    # Combine primary + forked tiger stripes cleanly
    stripe_field = np.maximum(raw_main, raw_fork * (0.25 + 0.75 * fork_env) - (1.0 - fork_env) * 0.85)

    # Crown/brow base fade (V_bl < 0.08): softer warm parchment root transition above circlet
    base_fade = smoothstep(0.015, 0.115, V_bl)
    stripe_field = stripe_field * base_fade - (1.0 - base_fade) * 0.58

    # Soft dappled biological edges (crisp-yet-organic melanin diffusion)
    edge_dapple = (n_dapple - 0.5) * 0.32 + (n_pores - 0.5) * 0.12
    stripe_mask = smoothstep(0.12, 0.50, stripe_field + edge_dapple)
    # Extra soft halo for natural airbrushed skin pigmentation transition
    stripe_halo = smoothstep(-0.06, 0.36, stripe_field + edge_dapple * 0.75)

    # Dusky tip transition (V_bl > 0.78 blending smoothly into weathered slate-charcoal!)
    tip_warp = V_bl + (n_warp_lo - 0.5) * 0.070 + (n_dapple - 0.5) * 0.040
    tip_blend = smoothstep(0.76, 0.94, tip_warp)
    tip_dark_core = smoothstep(0.87, 0.995, tip_warp)

    # ------------------------------------------------------------------
    # Calibrated Film-Reference Palette (Vulkan-Tuned Aged Parchment (0.46,0.40,0.34), ZERO white bloom!)
    # ------------------------------------------------------------------
    COL_PARCHMENT = np.array([0.485, 0.422, 0.358], dtype=np.float32)   # warm aged parchment-cream (~0.46,0.40,0.34 after mottle+AO)
    COL_PARCH_HI = np.array([0.525, 0.460, 0.392], dtype=np.float32)    # subtle warm organic crest (never glowing white!)
    COL_TAN_MOTTLE = np.array([0.400, 0.340, 0.282], dtype=np.float32)  # warm dusty aged tan crevices
    COL_BROW_WARM = np.array([0.475, 0.385, 0.305], dtype=np.float32)   # subtle warm crown transition
    COL_STRIPE_HALO = np.array([0.23, 0.23, 0.28], dtype=np.float32)    # smoky charcoal-slate feather edge
    COL_STRIPE_CORE = np.array([0.132, 0.152, 0.228], dtype=np.float32) # deep dark slate-indigo tiger band
    COL_STRIPE_DEEP = np.array([0.105, 0.125, 0.195], dtype=np.float32) # rich charcoal-navy core (~0.12,0.14,0.21)
    COL_TIP_CHARCOAL = np.array([0.145, 0.155, 0.198], dtype=np.float32) # dusky charcoal-slate tip
    COL_TIP_APEX = np.array([0.115, 0.125, 0.165], dtype=np.float32)    # very tip charcoal darkening (~0.13,0.14,0.18)

    # Build mottled warm parchment skin base
    t_tan = smoothstep(0.36, 0.76, n_mottle * 0.68 + n_dapple * 0.32)
    t_hi = smoothstep(0.55, 0.86, 1.0 - n_mottle)
    base_skin = (
        COL_PARCHMENT[None, None, :] * (1.0 - t_tan[:, :, None] * 0.46)
        + COL_TAN_MOTTLE[None, None, :] * (t_tan[:, :, None] * 0.46)
    )
    base_skin = base_skin * (1.0 - t_hi[:, :, None] * 0.36) + COL_PARCH_HI[None, None, :] * (t_hi[:, :, None] * 0.36)

    # Subtle warm crown base tint near V_bl = 0.0..0.10
    crown_w = 1.0 - smoothstep(0.0, 0.10, V_bl)
    base_skin = base_skin * (1.0 - crown_w[:, :, None] * 0.42) + COL_BROW_WARM[None, None, :] * (crown_w[:, :, None] * 0.42)

    # Layer smoky halo + deep slate-indigo tiger bands
    stripe_deep_w = smoothstep(0.52, 0.90, stripe_mask)
    stripe_col = (
        COL_STRIPE_CORE[None, None, :] * (1.0 - stripe_deep_w[:, :, None] * 0.50)
        + COL_STRIPE_DEEP[None, None, :] * (stripe_deep_w[:, :, None] * 0.50)
    )
    # Add fine organic skin mottling inside the dark stripes so they never look flat
    stripe_col *= (0.91 + 0.16 * n_dapple[:, :, None] + 0.08 * (n_pores[:, :, None] - 0.5))

    col = base_skin * (1.0 - stripe_halo[:, :, None] * 0.38) + COL_STRIPE_HALO[None, None, :] * (stripe_halo[:, :, None] * 0.38)
    col = col * (1.0 - stripe_mask[:, :, None]) + stripe_col * stripe_mask[:, :, None]

    # Blend smoothly into dusky slate-charcoal tips (V_bl > 0.78)
    tip_col = (
        COL_TIP_CHARCOAL[None, None, :] * (1.0 - tip_dark_core[:, :, None])
        + COL_TIP_APEX[None, None, :] * tip_dark_core[:, :, None]
    ) * (0.92 + 0.16 * n_dapple[:, :, None] + 0.06 * (n_pores[:, :, None] - 0.5))
    col = col * (1.0 - tip_blend[:, :, None]) + tip_col * tip_blend[:, :, None]

    # ------------------------------------------------------------------
    # Curved Horizontal Growth-Crease Micro-Wrinkles & Leathery Skin Grain
    # ------------------------------------------------------------------
    crease_phase = (V_bl * 34.0 + (n_warp_lo - 0.5) * 2.2 + (n_warp_md - 0.5) * 0.85) * 2.0 * math.pi
    creases = (0.5 + 0.5 * np.sin(crease_phase)) ** 1.8
    crease_env = 0.45 + 0.55 * n_mottle
    crease_val = creases * crease_env

    # Subtle ambient-occlusion darkening inside horizontal leathery folds & fine pore grain
    col *= (0.960 + 0.062 * crease_val[:, :, None] + 0.048 * (n_pores[:, :, None] - 0.5) + 0.025 * (n_micro[:, :, None] - 0.5))
    col = np.clip(col, 0.0, 1.0)

    # ------------------------------------------------------------------
    # Strictly Matte Leathery Hide Roughness (0.68..0.84 — ZERO specular/latex shine!)
    # ------------------------------------------------------------------
    rough = (
        0.755
        - 0.048 * crease_val
        + 0.050 * (1.0 - n_pores)
        + 0.042 * stripe_mask
        + 0.040 * tip_blend
        + (n_dapple - 0.5) * 0.055
    )
    rough = np.clip(rough, 0.68, 0.84).astype(np.float32)

    # ------------------------------------------------------------------
    # Organic Skin-Grain + Growth-Crease Normal Map (OpenGL +Y, Seamless in U!)
    # ------------------------------------------------------------------
    height = (
        crease_val * 0.36
        + n_mottle * 0.14
        + n_pores * 0.35
        + n_micro * 0.15
    ).astype(np.float32)
    lekku_n = height_to_normal_gl(height, strength=2.85, wrap_x=True, wrap_y=False)

    save_png_rgb(col, out_dir / "togruta_lekku_bc.png")
    save_png_gray(rough, out_dir / "togruta_lekku_r.png")
    save_png_rgb(lekku_n, out_dir / "togruta_lekku_n.png")

    # Verify seamless horizontal wrap (column 0 vs column W-1)
    seam_err = float(np.abs(col[:, 0, :] - col[:, -1, :]).mean())
    light_zone = col[(V_bl > 0.15) & (V_bl < 0.70) & (stripe_mask < 0.15)]
    dark_zone = col[(V_bl > 0.15) & (V_bl < 0.70) & (stripe_mask > 0.85)]
    tip_zone = col[V_bl > 0.88]

    return {
        "lekku": {
            "parchment_srgb_mean": [round(float(x), 3) for x in light_zone.mean(0)],
            "stripe_srgb_mean": [round(float(x), 3) for x in dark_zone.mean(0)],
            "tip_srgb_mean": [round(float(x), 3) for x in tip_zone.mean(0)],
            "max_rgb": round(float(col.max()), 3),
            "rough_min_max": [round(float(rough.min()), 3), round(float(rough.max()), 3)],
            "u_seam_abs_err": round(seam_err, 5),
        }
    }


# ---------------------------------------------------------------------------
# 3. Aged Engraved Antique Temple Bronze PBR Generator (512x512, Seamless)
# ---------------------------------------------------------------------------
def generate_togruta_bronze(out_dir: Path) -> dict[str, dict]:
    W = H = 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    U = (xx + 0.5) / float(W)
    V = (yy + 0.5) / float(H)

    # Seamless metal noises
    n_patina = fbm_periodic(H, W, 6, 6, octaves=5, persistence=0.56, seed=2101, tile_x=True, tile_y=True)
    n_hammer = fbm_periodic(H, W, 16, 16, octaves=4, persistence=0.52, seed=2113, tile_x=True, tile_y=True)
    # Fine anisotropic horizontal brushed-metal micro-streaks (seamless!)
    n_brush = fbm_periodic(H, W, 10, 96, octaves=3, persistence=0.52, seed=2129, tile_x=True, tile_y=True)
    n_pits = fbm_periodic(H, W, 64, 64, octaves=3, persistence=0.50, seed=2141, tile_x=True, tile_y=True)

    # ------------------------------------------------------------------
    # Engraved Jedi / Togruta Temple Geometric Filigree Heightfield (Seamless!)
    # ------------------------------------------------------------------
    # 2 clean ornamental strips stacked along V (tiles cleanly for both strip UVs & box UVs)
    vs = (V * 2.0) % 1.0  # [0, 1) within each ornamental band
    us = (U * 4.0) % 1.0  # 4 repeating temple filigree cells across U

    # Raised beveled outer border rails at vs ~ 0.08 and vs ~ 0.92
    dist_rail = np.minimum(np.abs(vs - 0.09), np.abs(vs - 0.91))
    rail_bevel = 1.0 - smoothstep(0.032, 0.058, dist_rail)
    # Recessed inner trim groove right inside each rail
    dist_trim_groove = np.minimum(np.abs(vs - 0.165), np.abs(vs - 0.835))
    trim_groove = 1.0 - smoothstep(0.010, 0.026, dist_trim_groove)

    # Center decorative channel (vs in 0.18..0.82):
    # Interlocking temple geometric diamonds + nested chevrons + beveled center boss
    du = np.abs(us - 0.5) * 2.0        # 0 at cell center, 1 at cell edge
    dv = np.abs(vs - 0.5) * 2.0        # 0 at band center, 1 at band edge
    in_channel = smoothstep(0.17, 0.21, vs) * (1.0 - smoothstep(0.79, 0.83, vs))

    # Primary outer diamond frame (L1 metric stretched horizontally)
    diamond_d = du * 0.95 + dv * 1.15
    outer_diam_groove = (1.0 - smoothstep(0.032, 0.068, np.abs(diamond_d - 0.78))) * in_channel
    inner_diam_groove = (1.0 - smoothstep(0.028, 0.062, np.abs(diamond_d - 0.44))) * in_channel
    # Raised beveled central jewel/lozenge rib inside each diamond
    center_lozenge = (1.0 - smoothstep(0.18, 0.34, diamond_d)) * in_channel
    # Horizontal connecting temple flute line cleanly stopping at diamond edges (zero fade smudge!)
    horiz_groove = (1.0 - smoothstep(0.022, 0.046, dv)) * smoothstep(0.76, 0.80, diamond_d) * in_channel
    # Small corner chevron notches flanking diamonds
    corner_d = (1.0 - du) * 0.95 + dv * 1.15
    corner_groove = (1.0 - smoothstep(0.028, 0.058, np.abs(corner_d - 0.72))) * in_channel

    recess_mask = np.clip(
        trim_groove * 0.95
        + outer_diam_groove * 0.92
        + inner_diam_groove * 0.88
        + horiz_groove * 0.82
        + corner_groove * 0.82,
        0.0,
        1.0,
    )
    raised_mask = np.clip(rail_bevel * 0.92 + center_lozenge * 0.78, 0.0, 1.0)

    # Smooth heightfield for crisp engraved bevel normals
    height = (
        0.55
        + raised_mask * 0.28
        - recess_mask * 0.38
        + (n_hammer - 0.5) * 0.068
        + (n_brush - 0.5) * 0.042
        - smoothstep(0.76, 0.93, n_pits) * 0.055
    ).astype(np.float32)

    # Compute local edge highlight (curvature / ridge detection for burnished antique bronze wear!)
    height_blur = gaussian_blur_2d(height, 2.2)
    edge_wear = np.clip((height - height_blur) * 4.8 + raised_mask * 0.42, 0.0, 1.0)

    # ------------------------------------------------------------------
    # Calibrated Antique Temple Bronze Albedo (Vulkan-Tuned Base sRGB 0.44, 0.34, 0.20)
    # ------------------------------------------------------------------
    COL_BRONZE_BASE = np.array([0.45, 0.345, 0.205], dtype=np.float32)   # deep antique temple bronze
    COL_BRONZE_BURNISH = np.array([0.53, 0.42, 0.255], dtype=np.float32) # warm burnished bevel highlight (zero chrome blowout)
    COL_PATINA_DARK = np.array([0.16, 0.125, 0.072], dtype=np.float32)   # darker recessed filigree patina (~0.18,0.14,0.08)
    COL_TARNISH = np.array([0.32, 0.245, 0.145], dtype=np.float32)       # aged olive-umber tarnish

    t_tarn = smoothstep(0.36, 0.76, n_patina) * 0.38
    col = COL_BRONZE_BASE[None, None, :] * (1.0 - t_tarn[:, :, None]) + COL_TARNISH[None, None, :] * t_tarn[:, :, None]
    # Burnished raised edges & temple bezel crests
    col = col * (1.0 - edge_wear[:, :, None] * 0.54) + COL_BRONZE_BURNISH[None, None, :] * (edge_wear[:, :, None] * 0.54)
    # Dark oxidized patina nestled deep inside engraved filigree grooves & pits
    pit_mask = smoothstep(0.76, 0.93, n_pits)
    patina_w = np.clip(recess_mask * 0.88 + pit_mask * 0.32, 0.0, 0.92)
    col = col * (1.0 - patina_w[:, :, None]) + COL_PATINA_DARK[None, None, :] * patina_w[:, :, None]
    # Subtle brushed directional grain sheen
    col *= (0.96 + 0.10 * (n_brush[:, :, None] - 0.5) + 0.06 * (n_hammer[:, :, None] - 0.5))
    col = np.clip(col, 0.0, 1.0)

    # ------------------------------------------------------------------
    # Bronze Roughness (0.30..0.46) & Engraved Normal Map (OpenGL +Y)
    # ------------------------------------------------------------------
    rough = (
        0.375
        - edge_wear * 0.070          # burnished edges ~0.30..0.32
        + patina_w * 0.095           # recessed patina grooves ~0.44..0.46
        + (n_patina - 0.5) * 0.045
        + (n_brush - 0.5) * 0.025
    )
    rough = np.clip(rough, 0.30, 0.46).astype(np.float32)
    bronze_n = height_to_normal_gl(height, strength=5.2, wrap_x=True, wrap_y=True)

    save_png_rgb(col, out_dir / "togruta_bronze_bc.png")
    save_png_gray(rough, out_dir / "togruta_bronze_r.png")
    save_png_rgb(bronze_n, out_dir / "togruta_bronze_n.png")

    return {
        "bronze": {
            "flat_srgb_mean": [round(float(x), 3) for x in col[recess_mask < 0.15].mean(0)],
            "patina_srgb_mean": [round(float(x), 3) for x in col[recess_mask > 0.65].mean(0)],
            "rough_min_max": [round(float(rough.min()), 3), round(float(rough.max()), 3)],
            "u_seam_abs_err": round(float(np.abs(col[:, 0, :] - col[:, -1, :]).mean()), 5),
            "v_seam_abs_err": round(float(np.abs(col[0, :, :] - col[-1, :, :]).mean()), 5),
        }
    }


# ---------------------------------------------------------------------------
# 4. Weathered Akul Ivory Teeth PBR Generator (512x512, Seamless in U)
# ---------------------------------------------------------------------------
def generate_togruta_teeth(out_dir: Path) -> dict[str, dict]:
    W = H = 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    U = (xx + 0.5) / float(W)
    V_bl = 1.0 - (yy + 0.5) / float(H)  # 0 = root/gum (PNG bottom), 1 = polished ivory tip (PNG top)

    # Organic bone & enamel micro-textures (seamless in U!)
    n_mottle = fbm_periodic(H, W, 6, 6, octaves=4, persistence=0.55, seed=3109, tile_x=True, tile_y=False)
    # Longitudinal enamel/dentin growth striations running along tooth length V
    n_striate = fbm_periodic(H, W, 56, 6, octaves=3, persistence=0.55, seed=3121, tile_x=True, tile_y=False)
    # Faint horizontal growth rings (perikymata)
    n_rings = fbm_periodic(H, W, 6, 36, octaves=3, persistence=0.50, seed=3137, tile_x=True, tile_y=False)
    # Fine hairline bone craze / micro-grain
    n_craze = fbm_periodic(H, W, 42, 10, octaves=3, persistence=0.50, seed=3163, tile_x=True, tile_y=False)
    craze_lines = np.exp(-(((n_craze - 0.5) / 0.035) ** 2)) * smoothstep(0.20, 0.70, n_mottle)

    # Root-to-tip weathered ivory ramp (Vulkan-Tuned: warm aged ivory 0.62, 0.56, 0.47 — ZERO white glare!)
    v_warped = V_bl + (n_mottle - 0.5) * 0.14 + (n_striate - 0.5) * 0.05
    t_enamel = smoothstep(0.06, 0.52, v_warped)
    t_tip = smoothstep(0.68, 0.98, v_warped)

    COL_ROOT = np.array([0.42, 0.345, 0.265], dtype=np.float32)       # weathered aged root/gum bone
    COL_IVORY = np.array([0.615, 0.555, 0.465], dtype=np.float32)     # warm weathered Akul ivory
    COL_TIP_ENAMEL = np.array([0.65, 0.595, 0.505], dtype=np.float32) # subtle polished ivory tip

    col = COL_ROOT[None, None, :] * (1.0 - t_enamel[:, :, None]) + COL_IVORY[None, None, :] * t_enamel[:, :, None]
    col = col * (1.0 - t_tip[:, :, None] * 0.55) + COL_TIP_ENAMEL[None, None, :] * (t_tip[:, :, None] * 0.55)

    # Organic longitudinal striations, subtle horizontal dentin rings & hairline craze weathering
    grain = (
        1.0
        + (n_striate - 0.5) * 0.065
        + (n_rings - 0.5) * 0.032
        + (n_mottle - 0.5) * 0.045
    )
    col *= grain[:, :, None]
    # Subtle warm ochre mineral darkening in fine craze lines (stronger near root)
    craze_w = craze_lines * (0.14 + 0.16 * (1.0 - t_enamel))
    col = col * (1.0 - craze_w[:, :, None]) + (COL_ROOT * 0.75)[None, None, :] * craze_w[:, :, None]
    col = np.clip(col, 0.0, 1.0)

    # Roughness: 0.38..0.52 (warm satin enamel 0.38..0.42 on tip/blade, porous bone 0.48..0.52 near root)
    rough = (
        0.505 * (1.0 - t_enamel)
        + 0.402 * t_enamel
        - 0.015 * t_tip
        + (n_striate - 0.5) * 0.028
        + (n_mottle - 0.5) * 0.024
        + craze_w * 0.06
    )
    rough = np.clip(rough, 0.38, 0.52).astype(np.float32)

    save_png_rgb(col, out_dir / "togruta_teeth_bc.png")
    save_png_gray(rough, out_dir / "togruta_teeth_r.png")

    return {
        "teeth": {
            "root_srgb_mean": [round(float(x), 3) for x in col[V_bl < 0.14].mean(0)],
            "ivory_srgb_mean": [round(float(x), 3) for x in col[V_bl > 0.55].mean(0)],
            "rough_min_max": [round(float(rough.min()), 3), round(float(rough.max()), 3)],
            "u_seam_abs_err": round(float(np.abs(col[:, 0, :] - col[:, -1, :]).mean()), 5),
        }
    }


# ---------------------------------------------------------------------------
# 5. Fast 3D Software Preview of Real MakeHuman Head GLB + Self-Audit Sheet
# ---------------------------------------------------------------------------
def _read_glb_accessor(gltf: dict, blob: bytes, idx: int) -> np.ndarray:
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = acc["count"]
    ctype = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}[acc["componentType"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    arr = np.frombuffer(blob, dtype=ctype, count=cnt * ncomp, offset=off)
    return arr.reshape((cnt, ncomp)) if ncomp > 1 else arr


def render_3d_head_preview(
    face_bc_path: Path,
    size: int = 512,
    yaw_deg: float = 0.0,
) -> Image.Image:
    """
    Fast pure-NumPy z-buffered textured rasterizer rendering our newly painted
    togruta_face_bc.png directly onto the real head_mh_female_caucasian.glb mesh
    (including Eyes, Eyebrows & Eyelashes!) for instant 3D alignment verification.
    """
    bg = np.full((size, size, 3), [0.17, 0.18, 0.20], dtype=np.float32)
    if not SRC_HEAD_GLB.exists():
        return Image.fromarray((bg * 255).astype(np.uint8))

    with open(SRC_HEAD_GLB, "rb") as f:
        f.read(12)
        jlen, _ = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(jlen).decode("utf-8"))
        blen, _ = struct.unpack("<II", f.read(8))
        blob = f.read(blen)

    # Load textures: face_bc + embedded eye/brow/lash
    tex_face = np.asarray(Image.open(face_bc_path).convert("RGB"), dtype=np.float32) / 255.0
    emb_tex: dict[str, np.ndarray] = {}
    for im in gltf.get("images", []):
        name = im.get("name", "").lower()
        bv = gltf["bufferViews"][im["bufferView"]]
        raw = blob[bv.get("byteOffset", 0) : bv.get("byteOffset", 0) + bv["byteLength"]]
        pil = Image.open(io.BytesIO(raw)).convert("RGBA")
        emb_tex[name] = np.asarray(pil, dtype=np.float32) / 255.0

    zbuf = np.full((size, size), -1e9, dtype=np.float32)
    img = bg.copy()

    # Camera transform: yaw around Y axis, fit face head tightly
    rad = math.radians(yaw_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    rot_y = np.array([[ca, 0.0, sa], [0.0, 1.0, 0.0], [-sa, 0.0, ca]], dtype=np.float32)

    light_dir = np.array([0.38, 0.42, 0.82], dtype=np.float32)
    light_dir /= np.linalg.norm(light_dir)
    fill_dir = np.array([-0.55, 0.15, 0.55], dtype=np.float32)
    fill_dir /= np.linalg.norm(fill_dir)

    # Render skin first, then eyes, then alpha-blended brows & lashes
    render_order = []
    for mi, m in enumerate(gltf.get("meshes", [])):
        mname = m.get("name", "").lower()
        for p in m["primitives"]:
            mat_name = gltf["materials"][p["material"]]["name"].lower() if "material" in p else ""
            if "neckcap" in mat_name:
                continue
            if "head" in mname or "skin" in mat_name:
                prio, kind = 0, "skin"
            elif "eye" in mname and "brow" not in mname and "lash" not in mname:
                prio, kind = 1, "eye"
            elif "brow" in mname:
                prio, kind = 2, "brow"
            elif "lash" in mname:
                prio, kind = 3, "lash"
            else:
                continue
            render_order.append((prio, kind, p))
    render_order.sort(key=lambda x: x[0])

    cx, cy = size * 0.50, size * 0.53
    scale = size * 3.15  # tight portrait framing (head height ~0.26m)

    for _, kind, p in render_order:
        pos = _read_glb_accessor(gltf, blob, p["attributes"]["POSITION"]).astype(np.float32)
        nrm = _read_glb_accessor(gltf, blob, p["attributes"]["NORMAL"]).astype(np.float32)
        uv = _read_glb_accessor(gltf, blob, p["attributes"]["TEXCOORD_0"]).astype(np.float32)
        tris = _read_glb_accessor(gltf, blob, p["indices"]).reshape(-1, 3)

        # Center vertically on face midpoint (Y ~ 0.085m)
        p_rot = (pos - np.array([0.0, 0.082, 0.0], dtype=np.float32)) @ rot_y.T
        n_rot = nrm @ rot_y.T

        # Mild perspective projection
        z_cam = p_rot[:, 2] + 0.65
        sx = cx + (p_rot[:, 0] / z_cam) * (scale * 0.65)
        sy = cy - (p_rot[:, 1] / z_cam) * (scale * 0.65)

        # Select texture
        if kind == "skin":
            tex = np.concatenate([tex_face, np.ones((*tex_face.shape[:2], 1), dtype=np.float32)], axis=-1)
        else:
            tex = None
            for k, v in emb_tex.items():
                if kind in k:
                    tex = v
                    break
            if tex is None:
                continue
        th, tw = tex.shape[:2]

        # Backface cull & rasterize triangles
        p0, p1, p2 = sx[tris[:, 0]], sx[tris[:, 1]], sx[tris[:, 2]]
        q0, q1, q2 = sy[tris[:, 0]], sy[tris[:, 1]], sy[tris[:, 2]]
        area = (p1 - p0) * (q2 - q0) - (p2 - p0) * (q1 - q0)

        for ti in range(len(tris)):
            a = float(area[ti])
            if a >= -1e-4 and kind in ("skin", "eye"):
                continue  # backfacing in screen Y-down coords (CCW front has negative area)
            if abs(a) < 1e-4:
                continue
            i0, i1, i2 = int(tris[ti, 0]), int(tris[ti, 1]), int(tris[ti, 2])
            x_min = max(0, int(math.floor(min(p0[ti], p1[ti], p2[ti]))))
            x_max = min(size - 1, int(math.ceil(max(p0[ti], p1[ti], p2[ti]))))
            y_min = max(0, int(math.floor(min(q0[ti], q1[ti], q2[ti]))))
            y_max = min(size - 1, int(math.ceil(max(q0[ti], q1[ti], q2[ti]))))
            if x_min > x_max or y_min > y_max:
                continue

            xs = np.arange(x_min, x_max + 1, dtype=np.float32) + 0.5
            ys = np.arange(y_min, y_max + 1, dtype=np.float32) + 0.5
            gx, gy = np.meshgrid(xs, ys)

            inv_a = 1.0 / a
            w0 = ((p1[ti] - gx) * (q2[ti] - gy) - (p2[ti] - gx) * (q1[ti] - gy)) * inv_a
            w1 = ((p2[ti] - gx) * (q0[ti] - gy) - (p0[ti] - gx) * (q2[ti] - gy)) * inv_a
            w2 = 1.0 - w0 - w1
            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not np.any(inside):
                continue

            z_interp = w0 * p_rot[i0, 2] + w1 * p_rot[i1, 2] + w2 * p_rot[i2, 2]
            z_bias = 0.0015 if kind in ("brow", "lash") else 0.0
            sub_z = zbuf[y_min : y_max + 1, x_min : x_max + 1]
            vis = inside & ((z_interp + z_bias) > sub_z)
            if not np.any(vis):
                continue

            u_i = w0[vis] * uv[i0, 0] + w1[vis] * uv[i1, 0] + w2[vis] * uv[i2, 0]
            v_i = w0[vis] * uv[i0, 1] + w1[vis] * uv[i1, 1] + w2[vis] * uv[i2, 1]
            tx = np.clip((u_i * (tw - 1)).astype(np.int32), 0, tw - 1)
            ty = np.clip((v_i * (th - 1)).astype(np.int32), 0, th - 1)
            rgba = tex[ty, tx]

            # Soft studio shading
            nx = w0[vis] * n_rot[i0, 0] + w1[vis] * n_rot[i1, 0] + w2[vis] * n_rot[i2, 0]
            ny = w0[vis] * n_rot[i0, 1] + w1[vis] * n_rot[i1, 1] + w2[vis] * n_rot[i2, 1]
            nz = w0[vis] * n_rot[i0, 2] + w1[vis] * n_rot[i1, 2] + w2[vis] * n_rot[i2, 2]
            nlen = np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
            ndotl = np.clip(nx * light_dir[0] + ny * light_dir[1] + nz * light_dir[2], 0.0, 1.0)
            ndotf = np.clip(nx * fill_dir[0] + ny * fill_dir[1] + nz * fill_dir[2], 0.0, 1.0)
            shade = 0.34 + 0.68 * ndotl + 0.22 * ndotf

            rgb_lit = np.clip(rgba[:, :3] * shade[:, None], 0.0, 1.0)
            if kind in ("brow", "lash"):
                # Warm dark brown-umber brows/lashes over skin
                alpha = rgba[:, 3:4] * (0.65 if kind == "brow" else 0.88)
                rgb_lit = np.clip(rgb_lit * 0.45, 0.0, 1.0)
                sub_img = img[y_min : y_max + 1, x_min : x_max + 1]
                sub_img[vis] = sub_img[vis] * (1.0 - alpha) + rgb_lit * alpha
            else:
                sub_z[vis] = z_interp[vis]
                sub_img = img[y_min : y_max + 1, x_min : x_max + 1]
                sub_img[vis] = rgb_lit

    # Gentle filmic tone check (simulating subtle highlight rolloff)
    return Image.fromarray(np.clip(img * 255.0, 0, 255).astype(np.uint8), mode="RGB")


def build_visual_audit_sheet(out_dir: Path) -> Path:
    """
    Composes scratch/v1320_togruta_tex/togruta_textures_audit.png (2160x1440)
    showing all PBR maps, zoomed upright face landmarks, 3D front & 3/4 MakeHuman
    head checks, and lekku horizontal U-seam check.
    """
    face_bc = Image.open(out_dir / "togruta_face_bc.png").convert("RGB")
    face_r = Image.open(out_dir / "togruta_face_r.png").convert("RGB")
    face_n = Image.open(out_dir / "togruta_face_n.png").convert("RGB")
    lekku_bc = Image.open(out_dir / "togruta_lekku_bc.png").convert("RGB")
    lekku_r = Image.open(out_dir / "togruta_lekku_r.png").convert("RGB")
    lekku_n = Image.open(out_dir / "togruta_lekku_n.png").convert("RGB")
    bronze_bc = Image.open(out_dir / "togruta_bronze_bc.png").convert("RGB")
    bronze_r = Image.open(out_dir / "togruta_bronze_r.png").convert("RGB")
    bronze_n = Image.open(out_dir / "togruta_bronze_n.png").convert("RGB")
    teeth_bc = Image.open(out_dir / "togruta_teeth_bc.png").convert("RGB")
    teeth_r = Image.open(out_dir / "togruta_teeth_r.png").convert("RGB")

    # Zoomed upright crop of face: U=0.74..0.97, V=0.38..0.65 (rotate 90 CCW -> ROTATE_270 puts forehead at TOP!)
    W, H = face_bc.size
    face_crop = face_bc.crop((int(0.75 * W), int(0.39 * H), int(0.96 * W), int(0.645 * H)))
    # In top-down atlas: +U (left->right) goes Crown->Chin. Rotating 270 deg CCW (90 deg CW? wait:
    # ROTATE_90 is 90 CCW -> right edge (+U=chin) goes to TOP!
    # ROTATE_270 is 90 CW -> left edge (-U=crown) goes to TOP, right edge (+U=chin) goes to BOTTOM!
    face_upright = face_crop.transpose(Image.Transpose.ROTATE_270).resize((500, 500), Image.Resampling.LANCZOS)

    # 3D real-mesh verification renders (Front 0 deg + 3/4 30 deg!)
    head_front = render_3d_head_preview(out_dir / "togruta_face_bc.png", size=500, yaw_deg=0.0)
    head_3q = render_3d_head_preview(out_dir / "togruta_face_bc.png", size=500, yaw_deg=32.0)

    # Lekku U-seam wrap test: roll horizontally by W/2 so U=0/1 seam sits DEAD CENTER!
    lek_arr = np.asarray(lekku_bc)
    lek_seam = Image.fromarray(np.roll(lek_arr, lek_arr.shape[1] // 2, axis=1))

    # Build clean 2160 x 1460 dark studio audit board
    sheet = Image.new("RGB", (2160, 1460), (26, 28, 32))
    draw = ImageDraw.Draw(sheet)

    def place(im: Image.Image, x: int, y: int, tw: int, th: int, title: str) -> None:
        sheet.paste(im.resize((tw, th), Image.Resampling.LANCZOS), (x, y + 26))
        draw.rectangle([x, y, x + tw, y + 25], fill=(42, 46, 54))
        draw.text((x + 8, y + 6), title, fill=(235, 228, 210))
        draw.rectangle([x, y, x + tw, y + 26 + th], outline=(80, 86, 98), width=1)

    # Row 1: Face full atlas | Zoomed Upright Face | 3D Mesh Front | 3D Mesh 3/4
    place(face_bc, 20, 20, 500, 500, "1. FACE BC FULL ATLAS (1024px - ZERO markings U<0.72)")
    place(face_upright, 545, 20, 500, 500, "2. FACE BC ZOOM UPRIGHT (Forehead/Brow/Cheek/Chin)")
    place(head_front, 1070, 20, 500, 500, "3. 3D MAKEHUMAN MESH CHECK — FRONT")
    place(head_3q, 1595, 20, 500, 500, "4. 3D MAKEHUMAN MESH CHECK — 3/4 VIEW")

    # Row 2: Lekku BC | Lekku U-Seam Center Check | Bronze BC & Teeth BC | Normal Maps
    place(lekku_bc, 20, 565, 440, 440, "5. LEKKU BC (1024px: Top V=1 Tips -> Bot V=0 Crown)")
    place(lek_seam, 485, 565, 440, 440, "6. LEKKU U-SEAM CHECK (Rolled 50% — seam at center)")
    place(bronze_bc, 950, 565, 290, 290, "7. BRONZE BC (512px)")
    place(teeth_bc, 1260, 565, 290, 290, "8. TEETH BC (Top=Tip, Bot=Root)")
    place(bronze_n, 1570, 565, 260, 260, "9. BRONZE NORMAL (+Y GL)")
    place(lekku_n, 1850, 565, 260, 260, "10. LEKKU NORMAL (+Y GL)")

    # Row 3: Face Normal | Face Roughness | Lekku Roughness | Bronze Roughness | Teeth Roughness
    place(face_n, 20, 1050, 360, 360, "11. FACE NORMAL (1024px +Y GL)")
    place(face_r, 405, 1050, 360, 360, "12. FACE ROUGHNESS (0.42 lips / 0.58-0.68 skin)")
    place(lekku_r, 790, 1050, 360, 360, "13. LEKKU ROUGHNESS (0.68-0.84 matte)")
    place(bronze_r, 1175, 1050, 360, 360, "14. BRONZE ROUGHNESS (0.30-0.46)")
    place(teeth_r, 1560, 1050, 360, 360, "15. TEETH ROUGHNESS (0.38-0.52)")

    # Draw subtle vertical dashed guide at center of Panel 6 seam check
    cx_seam = 485 + 220
    for yy in range(595, 595 + 435, 14):
        draw.line([(cx_seam, yy), (cx_seam, min(yy + 6, 595 + 435))], fill=(255, 220, 80), width=1)

    audit_path = out_dir / "togruta_textures_audit.png"
    sheet.save(audit_path, format="PNG", compress_level=6)
    return audit_path


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"=== Painting Museum-Grade Togruta PBR Textures -> {OUT_DIR} ===")

    metrics: dict[str, dict] = {}
    metrics.update(generate_togruta_face(OUT_DIR))
    metrics.update(generate_togruta_lekku(OUT_DIR))
    metrics.update(generate_togruta_bronze(OUT_DIR))
    metrics.update(generate_togruta_teeth(OUT_DIR))
    audit_path = build_visual_audit_sheet(OUT_DIR)

    print("\n--- Generated Files ---")
    for fname in [
        "togruta_face_bc.png",
        "togruta_face_r.png",
        "togruta_face_n.png",
        "togruta_lekku_bc.png",
        "togruta_lekku_r.png",
        "togruta_lekku_n.png",
        "togruta_bronze_bc.png",
        "togruta_bronze_r.png",
        "togruta_bronze_n.png",
        "togruta_teeth_bc.png",
        "togruta_teeth_r.png",
        "togruta_textures_audit.png",
    ]:
        p = OUT_DIR / fname
        im = Image.open(p)
        print(f"  {fname:30s}  {im.size[0]:4d}x{im.size[1]:<4d}  {im.mode:4s}  {p.stat().st_size / 1024.0:7.1f} KB")

    print("\n--- Palette & PBR Metrics ---")
    print(json.dumps(metrics, indent=2))
    print(f"\nAudit sheet saved: {audit_path}")


if __name__ == "__main__":
    main()
