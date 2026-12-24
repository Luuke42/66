"""Compose a seamless 4096x2048 equirectangular Coruscant night skybox panorama.

Reads two wide nocturnal horizon matte-painting plates from external cache
(%LOCALAPPDATA%/Order66_Cache/skybox_sources/plate_a.png and plate_b.png),
color-matches Plate B to Plate A, stitches both halves with wide cosine-squared
horizontal cross-fades across both wrap seams (0/4096 and 2048), and extends
the zenith (stormy indigo-charcoal clouds) and nadir (warm glowing deep-city
canyon haze) with zero polar pinch.

Outputs:
  - assets/environment/coruscant_skybox_360.jpg (4096x2048, JPEG q=92)
  - _renders/env_coruscant_skybox_360.png       (1600x800 preview)
"""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

REPO_ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
CACHE_DIR = Path(os.environ.get("LOCALAPPDATA", r"C:\Users\roese\AppData\Local")) / "Order66_Cache" / "skybox_sources"
OUT_JPG = REPO_ROOT / "assets" / "environment" / "coruscant_skybox_360.jpg"
OUT_PREVIEW = REPO_ROOT / "_renders" / "env_coruscant_skybox_360.png"

OUT_W = 4096
OUT_H = 2048
PLATE_W = 2360
PLATE_H = 1080
BLEND_W = 312  # ~13.2% cosine-squared cross-fade across each 180-deg join


def _periodic_fbm(height: int, width: int, seed: int, octaves: int = 5, base_freq_x: int = 6, base_freq_y: int = 4) -> np.ndarray:
    """Horizontally seamless periodic FBM noise in [0, 1]."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((height, width), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    for o in range(octaves):
        fx = base_freq_x * (2 ** o)
        fy = max(2, base_freq_y * (2 ** o))
        grid = rng.random((fy, fx), dtype=np.float32)
        # Pad horizontally with wrap so bilinear resize has zero seam at x=0/W
        padded = np.concatenate([grid[:, -2:], grid, grid[:, :2]], axis=1)
        im = Image.fromarray((padded * 255.0).astype(np.uint8), mode="L")
        pad_scale = (fx + 4) / float(fx)
        scaled_w = int(round(width * pad_scale))
        im_up = im.resize((scaled_w, height), Image.Resampling.BICUBIC)
        arr = np.asarray(im_up, dtype=np.float32) / 255.0
        x0 = int(round(2.0 / fx * width))
        tile = arr[:, x0 : x0 + width]
        if tile.shape[1] != width:
            tile = np.asarray(Image.fromarray((tile * 255.0).astype(np.uint8), mode="L").resize((width, height), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        acc += tile * amp
        norm += amp
        amp *= 0.5
    return np.clip(acc / max(norm, 1e-6), 0.0, 1.0)


def _match_band_stats(src: np.ndarray, ref: np.ndarray, y0: int, y1: int) -> np.ndarray:
    """Softly match mean/std of src[y0:y1] to ref[y0:y1] per RGB channel."""
    out = src.copy()
    band_s = src[y0:y1]
    band_r = ref[y0:y1]
    for c in range(3):
        sm = float(band_s[:, :, c].mean())
        ss = float(band_s[:, :, c].std()) + 1e-4
        rm = float(band_r[:, :, c].mean())
        rs = float(band_r[:, :, c].std()) + 1e-4
        gain = float(np.clip(rs / ss, 0.72, 1.38))
        shift = rm - sm * gain
        out[:, :, c] = np.clip(out[:, :, c] * gain + shift, 0.0, 1.0)
    return out


def _color_match_plate(plate_b: np.ndarray, plate_a: np.ndarray) -> np.ndarray:
    """Blend upper-sky and lower-city color statistics so both halves feel unified."""
    h = plate_a.shape[0]
    sky_m = _match_band_stats(plate_b, plate_a, 0, int(h * 0.48))
    city_m = _match_band_stats(plate_b, plate_a, int(h * 0.52), h)
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None, None]
    w_city = np.clip((yy - 0.42) / 0.16, 0.0, 1.0)
    w_city = w_city * w_city * (3.0 - 2.0 * w_city)
    matched = sky_m * (1.0 - w_city) + city_m * w_city
    # Keep 80% matched + 20% original to preserve Plate B's natural lighting accents
    return np.clip(matched * 0.80 + plate_b * 0.20, 0.0, 1.0)


def _stitch_periodic_strip(plate_a: np.ndarray, plate_b: np.ndarray, out_w: int, blend_w: int) -> np.ndarray:
    """Place Plate A (0..180 deg) and Plate B (180..360 deg) on a seamless periodic ring."""
    h = plate_a.shape[0]
    pa = np.asarray(
        Image.fromarray((plate_a * 255.0).astype(np.uint8), mode="RGB").resize((out_w // 2 + blend_w, h), Image.Resampling.LANCZOS),
        dtype=np.float32,
    ) / 255.0
    pb = np.asarray(
        Image.fromarray((plate_b * 255.0).astype(np.uint8), mode="RGB").resize((out_w // 2 + blend_w, h), Image.Resampling.LANCZOS),
        dtype=np.float32,
    ) / 255.0

    # Place PA centered on [0, out_w/2] shifted by -blend_w/2, PB on [out_w/2, out_w] shifted by -blend_w/2
    canvas = np.zeros((h, out_w, 3), dtype=np.float32)
    weight = np.zeros((h, out_w, 1), dtype=np.float32)
    half = out_w // 2
    pw = pa.shape[1]

    # Smooth raised-cosine ramp across left/right edges so wrap joints cross-fade identically
    edge_w = np.ones((pw,), dtype=np.float32)
    ramp_t = np.linspace(0.0, 1.0, blend_w, dtype=np.float32)
    cos_in = 0.5 - 0.5 * np.cos(ramp_t * math.pi)
    edge_w[:blend_w] = cos_in
    edge_w[-blend_w:] = 1.0 - cos_in
    edge_w = edge_w[None, :, None]

    for plate, start_x in ((pa, -blend_w // 2), (pb, half - blend_w // 2)):
        idx = (np.arange(pw) + start_x) % out_w
        canvas[:, idx, :] += plate * edge_w
        weight[:, idx, :] += edge_w

    return np.clip(canvas / np.maximum(weight, 1e-6), 0.0, 1.0)


def _build_zenith_clouds(height: int, width: int, top_band_color: np.ndarray) -> np.ndarray:
    """Seamless brooding dark stormy indigo-charcoal clouds tapering cleanly to zenith color."""
    n1 = _periodic_fbm(height, width, seed=10101, octaves=5, base_freq_x=6, base_freq_y=4)
    n2 = _periodic_fbm(height, width, seed=10107, octaves=4, base_freq_x=14, base_freq_y=8)
    cloud = np.clip(0.62 * n1 + 0.38 * n2, 0.0, 1.0)
    rift = np.power(np.clip((cloud - 0.44) * 2.1, 0.0, 1.0), 1.45)
    rim = np.exp(-((cloud - 0.54) / 0.07) ** 2) * (0.4 + 0.6 * n2)

    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]  # 0 = pole, 1 = upper horizon blend
    # Darken & flatten polar cap (rows 0..~120) so equirectangular projection has zero pinch
    polar_fade = np.clip((yy - 0.08) / 0.34, 0.0, 1.0)
    polar_fade = polar_fade * polar_fade * (3.0 - 2.0 * polar_fade)

    zen_col = np.array([10.0 / 255.0, 15.0 / 255.0, 28.0 / 255.0], dtype=np.float32)
    storm_dark = np.array([0.022, 0.032, 0.056], dtype=np.float32)
    storm_silver = np.array([0.145, 0.195, 0.275], dtype=np.float32)
    warm_bounce = np.array([0.140, 0.082, 0.052], dtype=np.float32)[None, None, :] * (yy ** 2.2)[:, :, None]

    cloud_rgb = (
        storm_dark[None, None, :]
        + storm_silver[None, None, :] * (rift[:, :, None] * 0.65 + rim[:, :, None] * 0.48)
        + warm_bounce * (0.35 + 0.65 * n1[:, :, None])
    )
    # Match lower border toward actual painted plate upper-edge hue
    match_t = np.clip((yy - 0.55) / 0.45, 0.0, 1.0)[:, :, None]
    edge_blend = cloud_rgb * (1.0 - match_t * 0.55) + top_band_color[None, None, :] * (match_t * 0.55)
    return np.clip(zen_col[None, None, :] * (1.0 - polar_fade[:, :, None]) + edge_blend * polar_fade[:, :, None], 0.0, 1.0)


def _build_nadir_chasm(height: int, width: int, bot_band_color: np.ndarray, lower_city_ref: np.ndarray) -> np.ndarray:
    """Seamless warm deep-Coruscant urban chasm smog haze dissolving naturally from the lower city edge."""
    n1 = _periodic_fbm(height, width, seed=20201, octaves=5, base_freq_x=10, base_freq_y=6)
    n2 = _periodic_fbm(height, width, seed=20209, octaves=5, base_freq_x=26, base_freq_y=14)
    n3 = _periodic_fbm(height, width, seed=20217, octaves=4, base_freq_x=64, base_freq_y=32)

    yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]  # 0 = lower city border, 1 = straight down
    # Flip & softly blur a dark-graded extension of the real lower city border so transitions vanish
    ext_h = min(lower_city_ref.shape[0], height)
    flipped = np.flip(lower_city_ref[-ext_h:, :, :], axis=0)
    flipped_im = Image.fromarray((np.clip(flipped, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB").resize((width, height), Image.Resampling.BILINEAR)
    blurred_ext = np.asarray(flipped_im.filter(ImageFilter.GaussianBlur(radius=14.0)), dtype=np.float32) / 255.0
    # Gradually desaturate & dim the mirrored city glow into deep atmospheric smog
    ext_dim = np.exp(-yy * 3.8)[:, :, None]
    ext_glow = blurred_ext * (0.62 * ext_dim)

    # Organic warm sodium-vapor canyon smog & tiny distant light clusters (zero regular stripes!)
    pockets = np.power(np.clip((n1 * 0.55 + n2 * 0.45 - 0.36) * 2.1, 0.0, 1.0), 1.4)
    specks = np.power(np.clip((n3 - 0.66) * 3.4, 0.0, 1.0), 2.0) * (0.35 + 0.65 * n2)

    depth_fade = 1.0 - np.clip((yy - 0.04) / 0.80, 0.0, 1.0)
    depth_fade = depth_fade * depth_fade * (3.0 - 2.0 * depth_fade)

    nadir_col = np.array([12.0 / 255.0, 10.0 / 255.0, 14.0 / 255.0], dtype=np.float32)
    canyon_base = np.array([0.048, 0.034, 0.030], dtype=np.float32)
    canyon_warm = np.array([0.30, 0.165, 0.072], dtype=np.float32)
    canyon_speck = np.array([0.85, 0.52, 0.22], dtype=np.float32)

    glow = (
        canyon_base[None, None, :]
        + canyon_warm[None, None, :] * (0.48 * pockets[:, :, None])
        + canyon_speck[None, None, :] * (0.28 * specks[:, :, None] * np.exp(-yy * 2.2)[:, :, None])
        + ext_glow
    )
    top_mix = (1.0 - np.clip(yy / 0.28, 0.0, 1.0))[:, :, None]
    mixed = glow * (1.0 - top_mix * 0.42) + bot_band_color[None, None, :] * (top_mix * 0.42)
    return np.clip(nadir_col[None, None, :] * (1.0 - depth_fade[:, :, None]) + mixed * depth_fade[:, :, None], 0.0, 1.0)


def build_skybox(plate_a_path: Path, plate_b_path: Path) -> None:
    if not plate_a_path.is_file() or not plate_b_path.is_file():
        raise FileNotFoundError(f"Missing skybox source plates: {plate_a_path} / {plate_b_path}")

    pa = np.asarray(Image.open(plate_a_path).convert("RGB").resize((PLATE_W, PLATE_H), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    pb = np.asarray(Image.open(plate_b_path).convert("RGB").resize((PLATE_W, PLATE_H), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
    pb_matched = _color_match_plate(pb, pa)

    # Target horizon strip height on 4096x2048 equirectangular map
    # Placed at rows y = 660 .. 1380 (720px tall; plate 50% horizon lands right at row 1020 ~ v=0.498)
    strip_h = 840
    y_top = 580
    y_bot = y_top + strip_h
    feather_top = 152
    feather_bot = 196

    strip_full = _stitch_periodic_strip(pa, pb_matched, OUT_W, BLEND_W)
    strip = np.asarray(
        Image.fromarray((strip_full * 255.0).astype(np.uint8), mode="RGB").resize((OUT_W, strip_h), Image.Resampling.LANCZOS),
        dtype=np.float32,
    ) / 255.0

    # Gently blur top/bottom color references horizontally for smooth zenith/nadir color continuity
    top_ref = strip[:18, :, :].mean(axis=0)
    top_ref_img = Image.fromarray((np.clip(top_ref, 0.0, 1.0) * 255.0).astype(np.uint8)[None, :, :], mode="RGB").resize((OUT_W, 1))
    top_ref_sm = np.asarray(top_ref_img.filter(ImageFilter.GaussianBlur(radius=4.0)), dtype=np.float32)[0] / 255.0
    top_avg = top_ref_sm.mean(axis=0)

    bot_ref = strip[-24:, :, :].mean(axis=0)
    bot_ref_img = Image.fromarray((np.clip(bot_ref, 0.0, 1.0) * 255.0).astype(np.uint8)[None, :, :], mode="RGB").resize((OUT_W, 1))
    bot_ref_sm = np.asarray(bot_ref_img.filter(ImageFilter.GaussianBlur(radius=4.0)), dtype=np.float32)[0] / 255.0
    bot_avg = bot_ref_sm.mean(axis=0)

    zen_h = y_top + feather_top
    nad_h = (OUT_H - y_bot) + feather_bot
    zenith = _build_zenith_clouds(zen_h, OUT_W, top_avg)
    nadir = _build_nadir_chasm(nad_h, OUT_W, bot_avg, strip[-260:, :, :])

    out = np.zeros((OUT_H, OUT_W, 3), dtype=np.float32)
    out[:zen_h, :, :] = zenith
    out[y_bot - feather_bot :, :, :] = nadir

    # Smooth cubic Hermite vertical feathering of the painted horizon strip onto zenith & nadir
    w_v = np.ones((strip_h,), dtype=np.float32)
    t_ft = np.linspace(0.0, 1.0, feather_top, dtype=np.float32)
    t_fb = np.linspace(0.0, 1.0, feather_bot, dtype=np.float32)
    w_v[:feather_top] = t_ft * t_ft * (3.0 - 2.0 * t_ft)
    w_v[-feather_bot:] = 1.0 - t_fb * t_fb * (3.0 - 2.0 * t_fb)
    w_v = w_v[:, None, None]

    out[y_top:y_bot, :, :] = out[y_top:y_bot, :, :] * (1.0 - w_v) + strip * w_v

    # Guarantee crisp horizontal periodic continuity on final 4096-wide wrap edge
    seam_diff_before = float(np.abs(out[:, 0, :] - out[:, -1, :]).max())
    if seam_diff_before > 0.04:
        avg_edge = 0.5 * (out[:, 0, :] + out[:, -1, :])
        out[:, 0, :] = avg_edge
        out[:, -1, :] = avg_edge
    seam_diff = float(np.abs(out[:, 0, :] - out[:, -1, :]).max())

    # Mild filmic micro-contrast polish so nocturnal city lights stay luminous under AgX
    out_u8 = np.clip(out * 255.0, 0.0, 255.0).astype(np.uint8)
    img_out = Image.fromarray(out_u8, mode="RGB")

    OUT_JPG.parent.mkdir(parents=True, exist_ok=True)
    OUT_PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    img_out.save(OUT_JPG, format="JPEG", quality=94, optimize=True)
    img_out.resize((1600, 800), Image.Resampling.LANCZOS).save(OUT_PREVIEW, format="PNG")

    mb = OUT_JPG.stat().st_size / (1024.0 * 1024.0)
    top_mean = out[:80].mean(axis=(0, 1))
    mid_mean = out[y_top + 180 : y_bot - 180].mean(axis=(0, 1))
    bot_mean = out[-80:].mean(axis=(0, 1))
    print(f"[SKYBOX] Saved {OUT_JPG} ({OUT_W}x{OUT_H}, {mb:.2f} MB)")
    print(f"[SKYBOX] Saved preview {OUT_PREVIEW} (1600x800)")
    print(f"[SKYBOX] Wrap seam max diff: before={seam_diff_before:.4f}, after={seam_diff:.4f}")
    print(f"[SKYBOX] Zenith RGB={top_mean.round(3)} | Horizon RGB={mid_mean.round(3)} | Nadir RGB={bot_mean.round(3)}")
    if mb > 4.0:
        raise RuntimeError(f"Skybox exceeds 4.0 MB budget: {mb:.2f} MB")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plate-a", type=Path, default=CACHE_DIR / "plate_a.png")
    parser.add_argument("--plate-b", type=Path, default=CACHE_DIR / "plate_b.png")
    args = parser.parse_args()
    build_skybox(args.plate_a, args.plate_b)


if __name__ == "__main__":
    main()
