#!/usr/bin/env python3
"""
Order 66: Fall of the Temple -- Venator-Class Star Destroyer 5-Zone Map Builder (v1.34.0 Film-Reference Pass)
Builds all 5 connected Venator interior/exterior GLB zones, the Godot-space
venator_layout.json manifest, and 5 Blender 5.3 EEVEE verification renders.

Target runtime: Blender 5.3.1 (Python 3.13 + NumPy + Pillow) -> Godot 4.8 (Forward+).
Coordinate convention:
  Godot (gx, gy, gz) [Y-up, -Z North, +Z South, +X East, -X West]
  -> Blender (bx, by, bz) = (gx, -gz, gy) [Z-up].
  Standard glTF 2.0 export (export_yup=True) maps Blender (bx, by, bz) -> Godot (bx, bz, -by) = (gx, gy, gz).
  ALL 5 GLB zones share world origin (0, 0, 0) so every doorway, catwalk & stair aligns to 0.000 m.

Usage:
  blender --background --python tools/blender/build_venator_map.py
  blender --background --python tools/blender/build_venator_map.py -- --only hangar,bridge
  blender --background --python tools/blender/build_venator_map.py -- --skip-renders
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import bmesh
from mathutils import Euler, Matrix, Vector
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


# =============================================================================
# Paths & Budgets
# =============================================================================

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent.parent
ENV_DIR = PROJECT_ROOT / "assets" / "environment"
RENDERS_DIR = PROJECT_ROOT / "_renders"

MAX_ZONE_MB = 16.0
MAX_VISTA_MB = 12.0


# =============================================================================
# Godot <-> Blender Coordinate Helpers
# =============================================================================

def g2b(gx: float, gy: float, gz: float) -> Vector:
    """Convert Godot Y-up (gx, gy, gz) to Blender Z-up (bx, by, bz)."""
    return Vector((gx, -gz, gy))


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def link_object(obj: bpy.types.Object, collection_name: str | None = None) -> None:
    if collection_name:
        col = bpy.data.collections.get(collection_name)
        if col is None:
            col = bpy.data.collections.new(collection_name)
            bpy.context.scene.collection.children.link(col)
        col.objects.link(obj)
    else:
        bpy.context.scene.collection.objects.link(obj)


# =============================================================================
# Procedural PBR Texture Library (NumPy + Pillow -> Film-Reference Starship PBR)
# =============================================================================

def _height_to_normal(height: np.ndarray, strength: float = 2.4) -> Image.Image:
    h = height.astype(np.float32)
    gx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
    gy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5 * strength
    nx = -gx
    ny = gy
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack(
        [
            np.clip((nx * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((ny * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
            np.clip((nz * inv_len * 0.5 + 0.5) * 255.0, 0, 255),
        ],
        axis=-1,
    ).astype(np.uint8)
    return Image.fromarray(rgb, mode="RGB")


def _tileable_fbm(size: int, seed: int = 1, octaves: int = 4, base_freq: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((size, size), dtype=np.float32)
    amp = 0.55
    norm = 0.0
    for oc in range(octaves):
        freq = min(size, base_freq * (2 ** oc))
        grid = rng.random((freq, freq), dtype=np.float32)
        im = Image.fromarray((grid * 255.0).astype(np.uint8), mode="L").resize(
            (size, size), resample=Image.Resampling.BICUBIC
        )
        acc += (np.asarray(im, dtype=np.float32) / 255.0) * amp
        norm += amp
        amp *= 0.5
    return np.clip(acc / max(norm, 1e-6), 0.0, 1.0)


def _save_jpeg(img: Image.Image, path: Path, quality: int = 86) -> Path:
    img.convert("RGB").save(path, format="JPEG", quality=quality, optimize=True)
    return path


def _save_gray_jpeg(arr: np.ndarray, path: Path, quality: int = 84) -> Path:
    im = Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="L")
    im.save(path, format="JPEG", quality=quality, optimize=True)
    return path


class VenatorTextureLibrary:
    """Generates and caches all Republic Venator PBR texture sets."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.maps: dict[str, dict[str, Path]] = {}

    def generate_all(self) -> None:
        print("[TEX] Generating film-reference Republic Venator PBR texture library ...")
        self.maps["hull_gunmetal"] = self._gen_hull_plating(
            "hull_gunmetal",
            base_rgb=(84, 92, 104),
            dark_rgb=(44, 50, 58),
            rough_base=0.40,
            metal_base=0.72,
            seed=11,
            size=1024,
        )
        self.maps["hull_dark_rib"] = self._gen_hull_plating(
            "hull_dark_rib",
            base_rgb=(46, 52, 62),
            dark_rgb=(24, 28, 35),
            rough_base=0.34,
            metal_base=0.80,
            seed=23,
            size=1024,
        )
        self.maps["republic_crimson"] = self._gen_republic_crimson("republic_crimson", size=1024)
        self.maps["hangar_deck"] = self._gen_hangar_deck("hangar_deck", size=1024)
        self.maps["hazard_stripe"] = self._gen_hazard_stripe("hazard_stripe", size=512)
        self.maps["floor_grating"] = self._gen_floor_grating("floor_grating", size=512)
        self.maps["bridge_crimson_deck"] = self._gen_bridge_crimson_deck("bridge_crimson_deck", size=1024)
        self.maps["corridor_floor"] = self._gen_corridor_floor("corridor_floor", size=1024)
        self.maps["medbay_white"] = self._gen_medbay_white("medbay_white", size=1024)
        self.maps["console_screen"] = self._gen_console_screen("console_screen", red_mode=False)
        self.maps["console_red_screen"] = self._gen_console_screen("console_red_screen", red_mode=True)
        self.maps["control_pod_window"] = self._gen_control_pod_window("control_pod_window")
        self.maps["planet_surface"] = self._gen_planet_surface("planet_surface", size=1024)
        self.maps["magcon_film"] = self._gen_magcon_film("magcon_film", size=512)
        print(f"[TEX] Generated {len(self.maps)} Venator PBR texture sets.")

    def _gen_hull_plating(
        self,
        prefix: str,
        base_rgb: tuple[int, int, int],
        dark_rgb: tuple[int, int, int],
        rough_base: float,
        metal_base: float,
        seed: int,
        size: int = 1024,
    ) -> dict[str, Path]:
        """Large-scale asymmetric Star Wars starship bulkhead armor plates (NO bathroom-tile grid!)."""
        rng = np.random.default_rng(seed)
        fbm = _tileable_fbm(size, seed=seed, octaves=5, base_freq=5)
        fine = _tileable_fbm(size, seed=seed + 100, octaves=4, base_freq=28)
        # Directional brushed steel micro-grain + subtle vertical oil/weathering wash
        grain_row = _tileable_fbm(size, seed=seed + 200, octaves=3, base_freq=12)
        streak = np.asarray(
            Image.fromarray((np.mean(grain_row.reshape(size, size // 16, 16), axis=2) * 255).astype(np.uint8)).resize(
                (size, size), Image.Resampling.BILINEAR
            ),
            dtype=np.float32,
        ) / 255.0

        height = np.full((size, size), 0.74, dtype=np.float32)
        panel_tint = np.zeros((size, size), dtype=np.float32)

        # Asymmetric industrial bulkhead courses (wide structural bands instead of uniform small squares!)
        row_bounds = [0, 320, 560, 840, size]
        col_layouts = [
            [0, 512, size],
            [0, 340, 720, size],
            [0, 440, 880, size],
            [0, 560, size],
        ]
        for r_idx in range(len(row_bounds) - 1):
            y0, y1 = row_bounds[r_idx], row_bounds[r_idx + 1]
            cols = col_layouts[r_idx]
            for c_idx in range(len(cols) - 1):
                x0, x1 = cols[c_idx], cols[c_idx + 1]
                panel_tint[y0:y1, x0:x1] = float(rng.uniform(-0.11, 0.11))
                # Fine hairline recessed steel plate seam (2px crisp machined groove!)
                for dx in (-1, 0, 1):
                    sx = (x0 + dx) % size
                    height[y0:y1, sx] = np.minimum(height[y0:y1, sx], 0.34 + 0.16 * abs(dx))
                # Subtle recessed rectangular maintenance access sub-panel inside wide plates
                if (x1 - x0) > 360 and (y1 - y0) > 220:
                    px0, px1 = x0 + 42, x0 + 185
                    py0, py1 = y0 + 36, y1 - 36
                    height[py0:py1, px0:px1] -= 0.06
                    for d in (-1, 0, 1):
                        height[py0 + d, px0:px1] = 0.38
                        height[py1 + d, px0:px1] = 0.38
                        height[py0:py1, px0 + d] = 0.38
                        height[py0:py1, px1 + d] = 0.38
            # Horizontal machined armor course seam
            for dy in (-2, -1, 0, 1, 2):
                sy = (y0 + dy) % size
                height[sy, :] = np.minimum(height[sy, :], 0.28 + 0.14 * abs(dy))

        seam_mask = np.clip((0.68 - height) / 0.40, 0.0, 1.0)
        edge_wear = np.clip((height - 0.68) * 3.5, 0.0, 1.0) * (1.0 - seam_mask) * fine

        base = np.array(base_rgb, dtype=np.float32) / 255.0
        dark = np.array(dark_rgb, dtype=np.float32) / 255.0
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            c_val = base[ch] * (1.0 + panel_tint * 0.48 + (fbm - 0.5) * 0.22 + (fine - 0.5) * 0.07)
            c_val *= (1.0 - 0.16 * streak)
            c_val = c_val * (1.0 - 0.42 * seam_mask) + dark[ch] * (0.36 * seam_mask)
            c_val += edge_wear * 0.045
            alb[:, :, ch] = np.clip(c_val, 0.025, 0.90)

        rough = np.clip(
            rough_base + (fbm - 0.5) * 0.18 + seam_mask * 0.24 + streak * 0.12 - edge_wear * 0.10,
            0.14,
            0.86,
        )
        metal = np.clip(metal_base - seam_mask * 0.22 + (fine - 0.5) * 0.08 - streak * 0.06, 0.22, 0.94)
        height_d = np.clip(height + (fbm - 0.5) * 0.035 + (fine - 0.5) * 0.02, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height_d, 2.8), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_republic_crimson(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        fbm = _tileable_fbm(size, seed=37, octaves=5, base_freq=5)
        chip = _tileable_fbm(size, seed=137, octaves=4, base_freq=18)
        height = np.full((size, size), 0.74, dtype=np.float32)

        for pos in (0, 340, 680):
            for d in (-2, -1, 0, 1, 2):
                height[(pos + d) % size, :] = np.minimum(height[(pos + d) % size, :], 0.30 + 0.14 * abs(d))
        for pos in (0, 512):
            for d in (-1, 0, 1):
                height[:, (pos + d) % size] = np.minimum(height[:, (pos + d) % size], 0.36 + 0.15 * abs(d))

        seam = np.clip((0.70 - height) / 0.40, 0.0, 1.0)
        wear_mask = np.clip((seam * 1.1 + (chip - 0.70) * 3.6), 0.0, 1.0) * (chip > 0.60)

        crimson = np.array([0.46, 0.095, 0.088], dtype=np.float32)
        steel = np.array([0.22, 0.24, 0.28], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            paint = crimson[ch] * (0.85 + 0.28 * fbm) * (1.0 - 0.42 * seam)
            alb[:, :, ch] = np.clip(paint * (1.0 - wear_mask) + steel[ch] * wear_mask, 0.03, 0.85)

        rough = np.clip(0.42 + (fbm - 0.5) * 0.14 + seam * 0.20 - wear_mask * 0.14, 0.22, 0.84)
        metal = np.clip(0.20 + wear_mask * 0.62, 0.10, 0.88)
        height_d = np.clip(height - wear_mask * 0.04 + (fbm - 0.5) * 0.025, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height_d, 2.6), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_hangar_deck(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        rng = np.random.default_rng(55)
        fbm = _tileable_fbm(size, seed=55, octaves=5, base_freq=5)
        scuff = _tileable_fbm(size, seed=155, octaves=4, base_freq=22)
        height = np.full((size, size), 0.74, dtype=np.float32)
        tint = np.zeros((size, size), dtype=np.float32)

        tile = size // 4
        for r in range(4):
            for c in range(4):
                y0, y1 = r * tile, (r + 1) * tile
                x0, x1 = c * tile, (c + 1) * tile
                tint[y0:y1, x0:x1] = float(rng.uniform(-0.09, 0.09))
                for d in (-2, -1, 0, 1, 2):
                    height[(y0 + d) % size, x0:x1] = np.minimum(height[(y0 + d) % size, x0:x1], 0.30 + 0.14 * abs(d))
                    height[y0:y1, (x0 + d) % size] = np.minimum(height[y0:y1, (x0 + d) % size], 0.30 + 0.14 * abs(d))
                if (r + c) % 2 == 0:
                    cy, cx = y0 + tile // 2, x0 + tile // 2
                    height[cy - 12 : cy + 12, cx - 12 : cx + 12] = 0.44
                    height[cy - 6 : cy + 6, cx - 6 : cx + 6] = 0.64

        seam = np.clip((0.70 - height) / 0.40, 0.0, 1.0)
        base = np.array([0.135, 0.150, 0.175], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            v = base[ch] * (1.0 + tint + (fbm - 0.5) * 0.28 + (scuff - 0.5) * 0.14)
            v *= (1.0 - 0.50 * seam)
            alb[:, :, ch] = np.clip(v, 0.02, 0.60)

        rough = np.clip(0.22 + (fbm - 0.45) * 0.24 + scuff * 0.12 + seam * 0.34, 0.11, 0.82)
        metal = np.clip(0.70 - seam * 0.22 - scuff * 0.10, 0.25, 0.90)
        height_d = np.clip(height + (scuff - 0.5) * 0.03, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height_d, 2.6), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_hazard_stripe(self, prefix: str, size: int = 512) -> dict[str, Path]:
        fbm = _tileable_fbm(size, seed=71, octaves=4, base_freq=8)
        yy, xx = np.mgrid[0:size, 0:size]
        stripe = (((xx + yy) // 64) % 2 == 0).astype(np.float32)
        wear = np.clip((fbm - 0.54) * 2.6, 0.0, 1.0) * 0.48
        yellow = np.array([0.80, 0.56, 0.10], dtype=np.float32)
        charcoal = np.array([0.09, 0.10, 0.12], dtype=np.float32)

        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            c = yellow[ch] * stripe + charcoal[ch] * (1.0 - stripe)
            c = c * (1.0 - wear) + charcoal[ch] * wear
            alb[:, :, ch] = np.clip(c * (0.88 + 0.22 * fbm), 0.03, 0.90)

        rough = np.clip(0.38 + (1.0 - stripe) * 0.12 + wear * 0.22 + (fbm - 0.5) * 0.14, 0.18, 0.85)
        metal = np.clip(0.18 + (1.0 - stripe) * 0.35 + wear * 0.30, 0.10, 0.80)
        height = np.clip(0.55 + stripe * 0.06 - wear * 0.06 + (fbm - 0.5) * 0.04, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height, 2.2), self.out_dir / f"{prefix}_nrm.jpg", 86)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_floor_grating(self, prefix: str, size: int = 512) -> dict[str, Path]:
        fbm = _tileable_fbm(size, seed=89, octaves=4, base_freq=10)
        yy, xx = np.mgrid[0:size, 0:size]
        cell = 32
        bx = (xx % cell) < 6
        by = (yy % cell) < 6
        sub_x = ((xx + cell // 2) % cell) < 3
        frame = (xx < 12) | (xx > size - 12) | (yy < 12) | (yy > size - 12)
        bar = bx | by | sub_x | frame

        height = np.where(bar, 0.82, 0.12).astype(np.float32)
        height = np.asarray(
            Image.fromarray((height * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2)),
            dtype=np.float32,
        ) / 255.0

        steel = np.array([0.24, 0.27, 0.31], dtype=np.float32)
        pit = np.array([0.03, 0.04, 0.055], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        m = np.clip((height - 0.22) / 0.55, 0.0, 1.0)
        for ch in range(3):
            alb[:, :, ch] = np.clip((steel[ch] * m + pit[ch] * (1.0 - m)) * (0.85 + 0.25 * fbm), 0.02, 0.75)

        rough = np.clip(0.32 * m + 0.86 * (1.0 - m) + (fbm - 0.5) * 0.12, 0.18, 0.92)
        metal = np.clip(0.84 * m + 0.15 * (1.0 - m), 0.10, 0.94)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height, 4.2), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_bridge_crimson_deck(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        """Seamless Republic Naval Crimson command walkway runner (ZERO center seam artifact!)."""
        fbm = _tileable_fbm(size, seed=101, octaves=5, base_freq=8)
        yy, xx = np.mgrid[0:size, 0:size]
        rib = 0.5 + 0.5 * np.sin(yy * (math.tau / 14.0))
        seam_y = ((yy % 256) < 4).astype(np.float32)

        crimson = np.array([0.36, 0.068, 0.062], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            c = crimson[ch] * (0.86 + 0.24 * fbm + 0.06 * rib) * (1.0 - 0.38 * seam_y)
            alb[:, :, ch] = np.clip(c, 0.02, 0.60)

        rough = np.clip(0.30 + (fbm - 0.5) * 0.14 + seam_y * 0.22, 0.16, 0.72)
        metal = np.clip(0.24 - seam_y * 0.06, 0.10, 0.45)
        height = np.clip(0.66 + 0.05 * rib - 0.28 * seam_y, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height, 2.2), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_corridor_floor(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        rng = np.random.default_rng(119)
        fbm = _tileable_fbm(size, seed=119, octaves=4, base_freq=6)
        height = np.full((size, size), 0.75, dtype=np.float32)
        tint = np.zeros((size, size), dtype=np.float32)

        tile = size // 4
        for r in range(4):
            for c in range(4):
                y0, y1 = r * tile, (r + 1) * tile
                x0, x1 = c * tile, (c + 1) * tile
                tint[y0:y1, x0:x1] = float(rng.uniform(-0.07, 0.07))
                for d in (-2, -1, 0, 1, 2):
                    height[(y0 + d) % size, x0:x1] = np.minimum(height[(y0 + d) % size, x0:x1], 0.28 + 0.15 * abs(d))
                    height[y0:y1, (x0 + d) % size] = np.minimum(height[y0:y1, (x0 + d) % size], 0.28 + 0.15 * abs(d))

        seam = np.clip((0.70 - height) / 0.42, 0.0, 1.0)
        base = np.array([0.095, 0.105, 0.122], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            alb[:, :, ch] = np.clip(base[ch] * (1.0 + tint + (fbm - 0.5) * 0.22) * (1.0 - 0.52 * seam), 0.02, 0.38)

        rough = np.clip(0.16 + (fbm - 0.5) * 0.13 + seam * 0.42, 0.08, 0.75)
        metal = np.clip(0.76 - seam * 0.24, 0.30, 0.90)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height, 2.5), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_medbay_white(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        fbm = _tileable_fbm(size, seed=131, octaves=4, base_freq=8)
        height = np.full((size, size), 0.76, dtype=np.float32)
        step = size // 4
        for i in range(4):
            p = i * step
            for d in (-1, 0, 1):
                height[(p + d) % size, :] = np.minimum(height[(p + d) % size, :], 0.36 + 0.16 * abs(d))
                height[:, (p + d) % size] = np.minimum(height[:, (p + d) % size], 0.36 + 0.16 * abs(d))
        seam = np.clip((0.72 - height) / 0.36, 0.0, 1.0)
        yy = np.arange(size)[:, None]
        cyan_band = ((yy > size // 2 - 14) & (yy < size // 2 + 14)).astype(np.float32)

        white = np.array([0.80, 0.85, 0.89], dtype=np.float32)
        cyan = np.array([0.22, 0.66, 0.80], dtype=np.float32)
        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            c = white[ch] * (1.0 - cyan_band) + cyan[ch] * cyan_band
            c = c * (0.94 + 0.10 * fbm) * (1.0 - 0.32 * seam)
            alb[:, :, ch] = np.clip(c, 0.08, 0.96)

        rough = np.clip(0.30 + (fbm - 0.5) * 0.08 + seam * 0.24, 0.16, 0.70)
        metal = np.clip(0.14 + seam * 0.18, 0.05, 0.42)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 86)
        p_rgh = _save_gray_jpeg(rough, self.out_dir / f"{prefix}_rgh.jpg", 82)
        p_met = _save_gray_jpeg(metal, self.out_dir / f"{prefix}_met.jpg", 82)
        p_nrm = _save_jpeg(_height_to_normal(height, 2.0), self.out_dir / f"{prefix}_nrm.jpg", 88)
        return {"albedo": p_alb, "roughness": p_rgh, "metallic": p_met, "normal": p_nrm}

    def _gen_console_screen(self, prefix: str, red_mode: bool = False) -> dict[str, Path]:
        w, h = 1024, 512
        img = Image.new("RGB", (w, h), (6, 12, 20) if not red_mode else (18, 6, 8))
        dr = ImageDraw.Draw(img)

        pri = (36, 198, 255) if not red_mode else (255, 58, 48)
        sec = (18, 122, 192) if not red_mode else (196, 36, 30)
        acc = (255, 165, 55) if not red_mode else (255, 185, 65)
        dim = (12, 42, 68) if not red_mode else (64, 16, 18)

        dr.rectangle([14, 14, w - 14, h - 14], outline=sec, width=4)
        for gx in range(32, w - 32, 48):
            dr.line([(gx, 24), (gx, h - 24)], fill=dim, width=1)
        for gy in range(32, h - 32, 48):
            dr.line([(24, gy), (w - 24, gy)], fill=dim, width=1)

        cx, cy = 220, 256
        for rad, col in ((155, sec), (112, pri), (66, sec), (26, acc)):
            dr.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=col, width=3)
        dr.line([(cx - 165, cy), (cx + 165, cy)], fill=sec, width=2)
        dr.line([(cx, cy - 165), (cx, cy + 165)], fill=sec, width=2)
        dr.polygon([(cx, cy - 52), (cx - 28, cy + 36), (cx, cy + 18), (cx + 28, cy + 36)], outline=pri, width=3)

        dr.rectangle([420, 54, 740, 280], outline=pri, width=3)
        dr.polygon([(580, 78), (470, 252), (545, 252), (580, 232), (615, 252), (690, 252)], outline=pri, width=4)
        dr.line([(580, 82), (580, 234)], fill=acc, width=5)
        for k in range(10):
            bx = 425 + k * 31
            bh = 30 + ((k * 37 + 19) % 115)
            dr.rectangle([bx, 466 - bh, bx + 20, 466], fill=acc if k in (2, 7) else pri)

        for r in range(8):
            ry = 48 + r * 54
            dr.rectangle([774, ry, 976, ry + 34], outline=sec, width=2)
            fill_w = 55 + ((r * 47 + 23) % 130)
            dr.rectangle([782, ry + 8, 782 + fill_w, ry + 26], fill=acc if r % 3 == 0 else pri)

        arr = np.asarray(img, dtype=np.float32)
        arr[::2, :, :] *= 0.84
        img_out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        p_alb = _save_jpeg(img_out, self.out_dir / f"{prefix}_alb.jpg", 88)
        p_em = _save_jpeg(img_out, self.out_dir / f"{prefix}_em.jpg", 88)
        return {"albedo": p_alb, "emissive": p_em}

    def _gen_control_pod_window(self, prefix: str) -> dict[str, Path]:
        w, h = 512, 256
        img = Image.new("RGB", (w, h), (38, 24, 12))
        dr = ImageDraw.Draw(img)
        for y in range(h):
            t = y / float(h)
            r = int(np.clip(248 - 115 * t, 36, 255))
            g = int(np.clip(174 - 96 * t, 22, 212))
            b = int(np.clip(78 - 52 * t, 10, 115))
            dr.line([(0, y), (w, y)], fill=(r, g, b))
        # Dark backlit hangar control desks & seated clone crew silhouettes
        dr.rectangle([0, int(h * 0.68), w, h], fill=(28, 18, 12))
        for cx in range(44, w - 44, 88):
            dr.rectangle([cx, int(h * 0.54), cx + 48, int(h * 0.72)], fill=(38, 26, 16))
            dr.rectangle([cx + 6, int(h * 0.58), cx + 42, int(h * 0.66)], fill=(120, 215, 255))
        for lx in range(36, w - 36, 96):
            dr.rectangle([lx, 12, lx + 56, 24], fill=(255, 242, 205))
        img = img.filter(ImageFilter.GaussianBlur(0.6))
        p_alb = _save_jpeg(img, self.out_dir / f"{prefix}_alb.jpg", 86)
        p_em = _save_jpeg(img, self.out_dir / f"{prefix}_em.jpg", 86)
        return {"albedo": p_alb, "emissive": p_em}

    def _gen_planet_surface(self, prefix: str, size: int = 1024) -> dict[str, Path]:
        """Orbital Republic world: rich deep sapphire oceans, dramatic golden Coruscant/city terminator & crisp white cloud eddies."""
        cont = _tileable_fbm(size, seed=211, octaves=6, base_freq=3)
        clouds = _tileable_fbm(size, seed=317, octaves=5, base_freq=5)
        detail = _tileable_fbm(size, seed=419, octaves=4, base_freq=20)

        yy, xx = np.mgrid[0:size, 0:size]
        lat = yy / float(size)
        band = 0.5 + 0.5 * np.sin(lat * math.pi * 12.0 + clouds * 4.8)
        cloud_mask = np.clip((clouds * 0.68 + band * 0.38 - 0.54) * 3.0, 0.0, 1.0)
        land_mask = np.clip((cont - 0.48) * 5.0, 0.0, 1.0)

        ocean = np.array([0.045, 0.145, 0.34], dtype=np.float32)
        land = np.array([0.22, 0.24, 0.25], dtype=np.float32)
        cloud_col = np.array([0.88, 0.93, 0.98], dtype=np.float32)

        alb = np.zeros((size, size, 3), dtype=np.float32)
        for ch in range(3):
            surf = ocean[ch] * (1.0 - land_mask) + land[ch] * land_mask * (0.72 + 0.48 * detail)
            alb[:, :, ch] = np.clip(surf * (1.0 - cloud_mask) + cloud_col[ch] * cloud_mask, 0.02, 0.98)

        # Warm golden-amber urban cluster veins + crisp atmospheric cyan-blue cloud glow!
        city_pts = np.clip((detail - 0.58) * 4.8, 0.0, 1.0) * land_mask * (1.0 - 0.60 * cloud_mask)
        em = np.zeros((size, size, 3), dtype=np.float32)
        em[:, :, 0] = np.clip(alb[:, :, 0] * 0.32 + city_pts * 1.00, 0.0, 1.0)
        em[:, :, 1] = np.clip(alb[:, :, 1] * 0.42 + city_pts * 0.64, 0.0, 1.0)
        em[:, :, 2] = np.clip(alb[:, :, 2] * 0.58 + city_pts * 0.16 + cloud_mask * 0.14, 0.0, 1.0)

        p_alb = _save_jpeg(Image.fromarray((alb * 255).astype(np.uint8)), self.out_dir / f"{prefix}_alb.jpg", 88)
        p_em = _save_jpeg(Image.fromarray((em * 255).astype(np.uint8)), self.out_dir / f"{prefix}_em.jpg", 86)
        p_nrm = _save_jpeg(_height_to_normal(cloud_mask * 0.5 + land_mask * 0.3, 1.5), self.out_dir / f"{prefix}_nrm.jpg", 84)
        return {"albedo": p_alb, "emissive": p_em, "normal": p_nrm}

    def _gen_magcon_film(self, prefix: str, size: int = 512) -> dict[str, Path]:
        """Crystal-clear center (alpha=0!) with ONLY a crisp glowing cyan energy-field rim hugging the octagonal collar!"""
        yy, xx = np.mgrid[0:size, 0:size]
        u = (xx / float(size)) * 2.0 - 1.0
        v = (yy / float(size)) * 2.0 - 1.0
        # Octagonal distance metric matching the 3.6m chamfered portal!
        d_box = np.maximum(np.abs(u), np.abs(v))
        d_diag = (np.abs(u) + np.abs(v)) * 0.66
        edge = np.maximum(d_box, d_diag)
        rim = np.clip((edge - 0.84) / 0.16, 0.0, 1.0) ** 2.0
        scan = 0.78 + 0.22 * np.sin(yy * 0.75)
        # Keep interior 100% transparent so space, stars, planet & sister Venators shine razor-sharp!
        alpha = np.clip(rim * 0.58 * scan, 0.0, 0.62)

        rgba = np.zeros((size, size, 4), dtype=np.uint8)
        rgba[:, :, 0] = np.clip((0.20 + 0.65 * rim) * 255, 0, 255).astype(np.uint8)
        rgba[:, :, 1] = np.clip((0.78 + 0.20 * rim) * 255, 0, 255).astype(np.uint8)
        rgba[:, :, 2] = 255
        rgba[:, :, 3] = np.clip(alpha * 255, 0, 255).astype(np.uint8)

        p_alb = self.out_dir / f"{prefix}_rgba.png"
        Image.fromarray(rgba, mode="RGBA").save(p_alb, format="PNG", optimize=True)
        return {"albedo": p_alb, "emissive": p_alb}


# =============================================================================
# Blender PBR Material Factory
# =============================================================================

def make_pbr_material(
    name: str,
    tex_maps: dict[str, Path] | None = None,
    base_color: tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0),
    roughness: float = 0.42,
    metallic: float = 0.0,
    emission_color: tuple[float, float, float, float] | None = None,
    emission_strength: float = 0.0,
    normal_strength: float = 1.0,
    alpha_blend: bool = False,
    alpha_value: float = 1.0,
    double_sided: bool = False,
    invisible_collider: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (420, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (0, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Alpha"].default_value = alpha_value

    if invisible_collider:
        bsdf.inputs["Alpha"].default_value = 0.0
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        return mat

    if alpha_blend:
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"
        if hasattr(mat, "shadow_method"):
            mat.shadow_method = "NONE"
        if hasattr(mat, "surface_render_method"):
            mat.surface_render_method = "BLENDED"

    if tex_maps:
        if "albedo" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["albedo"]), check_existing=True)
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, 260)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
            if alpha_blend:
                nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])

        if "roughness" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["roughness"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, 20)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

        if "metallic" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["metallic"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, -200)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])

        if "normal" in tex_maps:
            img = bpy.data.images.load(str(tex_maps["normal"]), check_existing=True)
            img.colorspace_settings.name = "Non-Color"
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-480, -440)
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_strength
            nmap.location = (-200, -440)
            nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

        if "emissive" in tex_maps and emission_strength > 0.0:
            img = bpy.data.images.load(str(tex_maps["emissive"]), check_existing=True)
            img.pack()
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = img
            tex.location = (-380, -680)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = emission_strength
    elif emission_color is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength

    mat.use_backface_culling = not double_sided
    return mat


def build_venator_materials(tex: VenatorTextureLibrary) -> dict[str, bpy.types.Material]:
    return {
        "hull_gunmetal": make_pbr_material("Mat_VenHullGunmetal", tex.maps["hull_gunmetal"], normal_strength=0.95),
        "hull_dark_rib": make_pbr_material("Mat_VenHullDarkRib", tex.maps["hull_dark_rib"], normal_strength=1.05),
        "republic_crimson": make_pbr_material("Mat_VenRepublicCrimson", tex.maps["republic_crimson"], normal_strength=0.90),
        "hangar_deck": make_pbr_material("Mat_VenHangarDeck", tex.maps["hangar_deck"], normal_strength=0.88),
        "hazard_stripe": make_pbr_material("Mat_VenHazardStripe", tex.maps["hazard_stripe"], normal_strength=0.75),
        "floor_grating": make_pbr_material("Mat_VenFloorGrating", tex.maps["floor_grating"], normal_strength=1.15),
        "bridge_crimson_deck": make_pbr_material("Mat_VenBridgeCrimsonDeck", tex.maps["bridge_crimson_deck"], normal_strength=0.80),
        "corridor_floor": make_pbr_material("Mat_VenCorridorFloor", tex.maps["corridor_floor"], normal_strength=0.70),
        "medbay_white": make_pbr_material("Mat_VenMedbayWhite", tex.maps["medbay_white"], normal_strength=0.75),
        "console_screen": make_pbr_material(
            "Mat_VenConsoleScreen",
            tex.maps["console_screen"],
            roughness=0.16,
            metallic=0.10,
            emission_strength=3.4,
        ),
        "console_red_screen": make_pbr_material(
            "Mat_VenConsoleRedScreen",
            tex.maps["console_red_screen"],
            roughness=0.18,
            metallic=0.10,
            emission_strength=3.6,
        ),
        "control_pod_window": make_pbr_material(
            "Mat_VenControlPodWindow",
            tex.maps["control_pod_window"],
            roughness=0.14,
            metallic=0.05,
            emission_strength=4.5,
        ),
        "planet_surface": make_pbr_material(
            "Mat_VenPlanetSurface",
            tex.maps["planet_surface"],
            roughness=0.82,
            metallic=0.0,
            emission_strength=0.68,
            normal_strength=0.65,
        ),
        "planet_atmo_glow": make_pbr_material(
            "Mat_VenPlanetAtmoGlow",
            base_color=(0.24, 0.68, 1.0, 1.0),
            roughness=0.5,
            emission_color=(0.20, 0.64, 1.0, 1.0),
            emission_strength=2.2,
            alpha_blend=True,
            alpha_value=0.09,
            double_sided=True,
        ),
        "magcon_film": make_pbr_material(
            "Mat_VenMagconFilm",
            tex.maps["magcon_film"],
            roughness=0.10,
            emission_strength=2.6,
            alpha_blend=True,
            double_sided=True,
        ),
        "light_cold_white": make_pbr_material(
            "Mat_VenLightColdWhite",
            base_color=(0.94, 0.97, 1.0, 1.0),
            roughness=0.10,
            emission_color=(0.88, 0.95, 1.0, 1.0),
            emission_strength=7.5,
        ),
        "light_magcon_cyan": make_pbr_material(
            "Mat_VenLightMagconCyan",
            base_color=(0.24, 0.86, 1.0, 1.0),
            roughness=0.12,
            emission_color=(0.14, 0.78, 1.0, 1.0),
            emission_strength=9.5,
        ),
        "light_detention_red": make_pbr_material(
            "Mat_VenLightDetentionRed",
            base_color=(1.0, 0.14, 0.10, 1.0),
            roughness=0.10,
            emission_color=(1.0, 0.10, 0.08, 1.0),
            emission_strength=10.5,
        ),
        "light_aux_amber": make_pbr_material(
            "Mat_VenLightAuxAmber",
            base_color=(1.0, 0.60, 0.16, 1.0),
            roughness=0.18,
            emission_color=(1.0, 0.48, 0.10, 1.0),
            emission_strength=3.0,
        ),
        "light_engine_blue": make_pbr_material(
            "Mat_VenLightEngineBlue",
            base_color=(0.40, 0.82, 1.0, 1.0),
            roughness=0.10,
            emission_color=(0.24, 0.72, 1.0, 1.0),
            emission_strength=11.0,
        ),
        "bridge_glass": make_pbr_material(
            "Mat_VenBridgeGlass",
            base_color=(0.60, 0.80, 0.95, 1.0),
            roughness=0.04,
            metallic=0.0,
            alpha_blend=True,
            alpha_value=0.03,
            double_sided=True,
        ),
        "dark_conduit": make_pbr_material(
            "Mat_VenDarkConduit",
            base_color=(0.06, 0.068, 0.082, 1.0),
            roughness=0.34,
            metallic=0.84,
        ),
        "chrome_flange": make_pbr_material(
            "Mat_VenChromeFlange",
            base_color=(0.36, 0.39, 0.44, 1.0),
            roughness=0.25,
            metallic=0.90,
        ),
        "crane_yellow": make_pbr_material(
            "Mat_VenCraneYellow",
            base_color=(0.66, 0.46, 0.10, 1.0),
            roughness=0.42,
            metallic=0.32,
        ),
        "dark_pit_pool": make_pbr_material(
            "Mat_VenDarkPitPool",
            base_color=(0.015, 0.028, 0.048, 1.0),
            roughness=0.06,
            metallic=0.88,
        ),
        "medbay_frosted_glass": make_pbr_material(
            "Mat_VenMedbayFrostedGlass",
            base_color=(0.62, 0.84, 0.90, 1.0),
            roughness=0.22,
            metallic=0.04,
            emission_color=(0.36, 0.72, 0.82, 1.0),
            emission_strength=1.45,
        ),
        "detention_laser_field": make_pbr_material(
            "Mat_VenDetentionLaserField",
            base_color=(1.0, 0.14, 0.10, 1.0),
            roughness=0.10,
            metallic=0.0,
            emission_color=(1.0, 0.12, 0.08, 1.0),
            emission_strength=2.4,
            alpha_blend=True,
            alpha_value=0.16,
            double_sided=True,
        ),
        "collider": make_pbr_material("Mat_InvisibleCollider", invisible_collider=True),
    }


PALETTE_KEYS = [
    "hull_gunmetal",       # 0
    "hull_dark_rib",       # 1
    "republic_crimson",    # 2
    "hangar_deck",         # 3
    "hazard_stripe",       # 4
    "floor_grating",       # 5
    "bridge_crimson_deck", # 6
    "corridor_floor",      # 7
    "medbay_white",        # 8
    "console_screen",      # 9
    "console_red_screen",  # 10
    "control_pod_window",  # 11
    "light_cold_white",    # 12
    "light_magcon_cyan",   # 13
    "light_detention_red", # 14
    "light_aux_amber",     # 15
    "dark_conduit",        # 16
    "chrome_flange",       # 17
    "crane_yellow",        # 18
    "dark_pit_pool",       # 19
    "light_engine_blue",   # 20
    "medbay_frosted_glass", # 21
    "detention_laser_field", # 22
]

M_GUNMETAL = 0
M_DARK_RIB = 1
M_CRIMSON = 2
M_HDECK = 3
M_HAZARD = 4
M_GRATE = 5
M_BCRIMSON = 6
M_CFLOOR = 7
M_MEDWHITE = 8
M_SCREEN = 9
M_RSCREEN = 10
M_PODWIN = 11
M_LWHITE = 12
M_LCYAN = 13
M_LRED = 14
M_LAMBER = 15
M_CONDUIT = 16
M_CHROME = 17
M_CRANE = 18
M_PITPOOL = 19
M_LENGINE = 20
M_MEDGLASS = 21
M_DETFIELD = 22


def palette_list(mats: dict[str, bpy.types.Material]) -> list[bpy.types.Material]:
    return [mats[k] for k in PALETTE_KEYS]


# =============================================================================
# BMesh Geometry Helpers (Direct Godot-Coordinate Input!)
# =============================================================================

def apply_box_uv(bm: bmesh.types.BMesh, scale: float = 0.25) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        n = face.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in face.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                u, v = co.x * scale, co.y * scale
            elif ax >= ay:
                u, v = co.y * scale, co.z * scale
            else:
                u, v = co.x * scale, co.z * scale
            loop[uv_layer].uv = (u, v)


def apply_face_fit_uv(bm: bmesh.types.BMesh, faces: list[bmesh.types.BMFace]) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    for f in faces:
        verts = list(f.loops)
        if len(verts) == 4:
            n = f.normal
            up = Vector((0.0, 0.0, 1.0))
            if abs(n.dot(up)) > 0.92:
                up = Vector((0.0, 1.0, 0.0))
            right = up.cross(n).normalized()
            up_o = n.cross(right).normalized()
            us = [lp.vert.co.dot(right) for lp in verts]
            vs = [lp.vert.co.dot(up_o) for lp in verts]
            umin, umax = min(us), max(us)
            vmin, vmax = min(vs), max(vs)
            du = max(umax - umin, 1e-5)
            dv = max(vmax - vmin, 1e-5)
            for lp, u, v in zip(verts, us, vs):
                lp[uv_layer].uv = ((u - umin) / du, (v - vmin) / dv)


def finalize_bmesh_object(
    name: str,
    bm: bmesh.types.BMesh,
    material: bpy.types.Material | None = None,
    materials: list[bpy.types.Material] | None = None,
    smooth_angle_deg: float = 34.0,
    uv_scale: float | None = 0.25,
    hide_render: bool = False,
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    if uv_scale is not None and not bm.loops.layers.uv:
        apply_box_uv(bm, scale=uv_scale)

    compact_mats: list[bpy.types.Material] | None = None
    if materials is not None:
        used = sorted({f.material_index for f in bm.faces if 0 <= f.material_index < len(materials)})
        remap = {old: new for new, old in enumerate(used)}
        for f in bm.faces:
            f.material_index = remap.get(f.material_index, 0)
        compact_mats = [materials[i] for i in used]

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()

    obj = bpy.data.objects.new(name, mesh)
    link_object(obj)

    if compact_mats is not None:
        for m in compact_mats:
            obj.data.materials.append(m)
    elif material is not None:
        obj.data.materials.append(material)

    if smooth_angle_deg < 179.0 and len(mesh.polygons) > 0:
        mod = obj.modifiers.new("SharpEdges", "EDGE_SPLIT")
        mod.use_edge_angle = True
        mod.split_angle = math.radians(smooth_angle_deg)
        mod.use_edge_sharp = True

    obj.hide_render = hide_render
    return obj


def add_gbox(
    bm: bmesh.types.BMesh,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    mat_idx: int = 0,
    bevel: float = 0.0,
    bevel_segs: int = 1,
) -> list[bmesh.types.BMFace]:
    xa, xb = (x0, x1) if x0 <= x1 else (x1, x0)
    ya, yb = (y0, y1) if y0 <= y1 else (y1, y0)
    za, zb = (z0, z1) if z0 <= z1 else (z1, z0)
    sx, sy_g, sz_g = xb - xa, yb - ya, zb - za
    if sx < 1e-4 or sy_g < 1e-4 or sz_g < 1e-4:
        return []
    cx, cy_g, cz_g = (xa + xb) * 0.5, (ya + yb) * 0.5, (za + zb) * 0.5
    mat = Matrix.Translation(g2b(cx, cy_g, cz_g)) @ Matrix.Diagonal((sx, sz_g, sy_g, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    edges = list({e for v in verts for e in v.link_edges if e.verts[0] in vset and e.verts[1] in vset})
    for f in faces:
        f.material_index = mat_idx
    if bevel > 0.0 and edges:
        b = min(bevel, min(sx, sy_g, sz_g) * 0.34)
        bret = bmesh.ops.bevel(
            bm, geom=edges, offset=b, offset_type="OFFSET", segments=bevel_segs, profile=0.5, affect="EDGES", clamp_overlap=True
        )
        for bf in bret.get("faces", []):
            bf.material_index = mat_idx
        faces = list(set(faces) | set(bret.get("faces", [])))
    return faces


def add_gbox_rot(
    bm: bmesh.types.BMesh,
    center_g: tuple[float, float, float],
    size_g: tuple[float, float, float],
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    roll_deg: float = 0.0,
    mat_idx: int = 0,
    bevel: float = 0.0,
) -> list[bmesh.types.BMFace]:
    sx, sy_g, sz_g = size_g
    rot_b = Euler((math.radians(pitch_deg), math.radians(-roll_deg), math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
    mat = Matrix.Translation(g2b(*center_g)) @ rot_b @ Matrix.Diagonal((sx, sz_g, sy_g, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    edges = list({e for v in verts for e in v.link_edges if e.verts[0] in vset and e.verts[1] in vset})
    for f in faces:
        f.material_index = mat_idx
    if bevel > 0.0 and edges:
        b = min(bevel, min(sx, sy_g, sz_g) * 0.34)
        bret = bmesh.ops.bevel(
            bm, geom=edges, offset=b, offset_type="OFFSET", segments=1, profile=0.5, affect="EDGES", clamp_overlap=True
        )
        for bf in bret.get("faces", []):
            bf.material_index = mat_idx
        faces = list(set(faces) | set(bret.get("faces", [])))
    return faces


def add_gbeam(
    bm: bmesh.types.BMesh,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    width: float,
    depth: float,
    mat_idx: int = 0,
    bevel: float = 0.03,
) -> list[bmesh.types.BMFace]:
    a = g2b(*p0_g)
    b = g2b(*p1_g)
    vec = b - a
    length = vec.length
    if length < 1e-4:
        return []
    mid = (a + b) * 0.5
    z_axis = vec.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(z_axis.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    x_axis = ref.cross(z_axis).normalized()
    y_axis = z_axis.cross(x_axis).normalized()
    rot = Matrix((
        (x_axis.x, y_axis.x, z_axis.x, 0.0),
        (x_axis.y, y_axis.y, z_axis.y, 0.0),
        (x_axis.z, y_axis.z, z_axis.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    mat = Matrix.Translation(mid) @ rot @ Matrix.Diagonal((width, depth, length, 1.0))
    ret = bmesh.ops.create_cube(bm, size=1.0, matrix=mat)
    verts = ret["verts"]
    vset = set(verts)
    faces = list({f for v in verts for f in v.link_faces if all(fv in vset for fv in f.verts)})
    edges = list({e for v in verts for e in v.link_edges if e.verts[0] in vset and e.verts[1] in vset})
    for f in faces:
        f.material_index = mat_idx
    if bevel > 0.0 and edges:
        bv = min(bevel, min(width, depth, length) * 0.30)
        bret = bmesh.ops.bevel(
            bm, geom=edges, offset=bv, offset_type="OFFSET", segments=1, profile=0.5, affect="EDGES", clamp_overlap=True
        )
        for bf in bret.get("faces", []):
            bf.material_index = mat_idx
        faces = list(set(faces) | set(bret.get("faces", [])))
    return faces


def add_gcyl(
    bm: bmesh.types.BMesh,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    r0: float,
    r1: float | None = None,
    segments: int = 24,
    mat_idx: int = 0,
    cap_ends: bool = True,
) -> list[bmesh.types.BMFace]:
    if r1 is None:
        r1 = r0
    a = g2b(*p0_g)
    b = g2b(*p1_g)
    vec = b - a
    length = vec.length
    if length < 1e-4:
        return []
    mid = (a + b) * 0.5
    quat = Vector((0.0, 0.0, 1.0)).rotation_difference(vec.normalized())
    mat = Matrix.Translation(mid) @ quat.to_matrix().to_4x4()
    ret = bmesh.ops.create_cone(
        bm,
        cap_ends=cap_ends,
        cap_tris=False,
        segments=segments,
        radius1=r0,
        radius2=r1,
        depth=length,
        matrix=mat,
    )
    vset = set(ret["verts"])
    faces = list({f for v in vset for f in v.link_faces if all(fv in vset for fv in f.verts)})
    for f in faces:
        f.material_index = mat_idx
    return faces


def add_gprism_extrude(
    bm: bmesh.types.BMesh,
    poly_2d: list[tuple[float, float]],
    axis: str,
    c0: float,
    c1: float,
    mat_idx: int = 0,
) -> list[bmesh.types.BMFace]:
    if len(poly_2d) < 3 or abs(c1 - c0) < 1e-4:
        return []
    pts0, pts1 = [], []
    for u, v in poly_2d:
        if axis == "Z":
            pts0.append(g2b(u, v, c0))
            pts1.append(g2b(u, v, c1))
        elif axis == "X":
            pts0.append(g2b(c0, v, u))
            pts1.append(g2b(c1, v, u))
        else:
            pts0.append(g2b(u, c0, v))
            pts1.append(g2b(u, c1, v))
    v0 = [bm.verts.new(p) for p in pts0]
    v1 = [bm.verts.new(p) for p in pts1]
    faces = []
    try:
        f0 = bm.faces.new(v0)
        f0.material_index = mat_idx
        faces.append(f0)
    except ValueError:
        pass
    try:
        f1 = bm.faces.new(list(reversed(v1)))
        f1.material_index = mat_idx
        faces.append(f1)
    except ValueError:
        pass
    n = len(poly_2d)
    for i in range(n):
        ni = (i + 1) % n
        try:
            fs = bm.faces.new([v0[i], v0[ni], v1[ni], v1[i]])
            fs.material_index = mat_idx
            faces.append(fs)
        except ValueError:
            pass
    return faces


def add_gquad_panel(
    bm: bmesh.types.BMesh,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    p2_g: tuple[float, float, float],
    p3_g: tuple[float, float, float],
    mat_idx: int = 0,
) -> list[bmesh.types.BMFace]:
    """Create a clean 4-vertex quad face in Godot coordinates."""
    verts = [bm.verts.new(g2b(*p)) for p in (p0_g, p1_g, p2_g, p3_g)]
    try:
        f = bm.faces.new(verts)
        f.material_index = mat_idx
        return [f]
    except ValueError:
        return []


def add_gwall_with_openings(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh | None,
    axis: str,
    p0: float,
    p1: float,
    u0: float,
    u1: float,
    y0: float,
    y1: float,
    openings: list[tuple[float, float, float, float]] | None = None,
    mat_idx: int = M_GUNMETAL,
    bevel: float = 0.03,
) -> None:
    rects = [(min(u0, u1), max(u0, u1), min(y0, y1), max(y0, y1))]
    for ou0, ou1, oy0, oy1 in (openings or []):
        oa, ob = min(ou0, ou1), max(ou0, ou1)
        ya, yb = min(oy0, oy1), max(oy0, oy1)
        next_rects = []
        for ra, rb, rya, ryb in rects:
            if ob <= ra + 1e-4 or oa >= rb - 1e-4 or yb <= rya + 1e-4 or ya >= ryb - 1e-4:
                next_rects.append((ra, rb, rya, ryb))
                continue
            if oa > ra + 1e-3:
                next_rects.append((ra, oa, rya, ryb))
            if ob < rb - 1e-3:
                next_rects.append((ob, rb, rya, ryb))
            mid_a = max(ra, oa)
            mid_b = min(rb, ob)
            if mid_b > mid_a + 1e-3:
                if ya > rya + 1e-3:
                    next_rects.append((mid_a, mid_b, rya, ya))
                if yb < ryb - 1e-3:
                    next_rects.append((mid_a, mid_b, yb, ryb))
        rects = next_rects

    for ra, rb, rya, ryb in rects:
        if axis == "X":
            add_gbox(bm_vis, p0, p1, rya, ryb, ra, rb, mat_idx=mat_idx, bevel=bevel)
            if bm_col is not None:
                add_gbox(bm_col, p0, p1, rya, ryb, ra, rb, mat_idx=0, bevel=0.0)
        else:
            add_gbox(bm_vis, ra, rb, rya, ryb, p0, p1, mat_idx=mat_idx, bevel=bevel)
            if bm_col is not None:
                add_gbox(bm_col, ra, rb, rya, ryb, p0, p1, mat_idx=0, bevel=0.0)


def add_portal_frame(
    bm_vis: bmesh.types.BMesh,
    axis: str,
    plane: float,
    u0: float,
    u1: float,
    y0: float,
    y1: float,
    depth: float = 0.72,
    light_mat: int = M_LRED,
    crimson_header: bool = True,
) -> None:
    ua, ub = min(u0, u1), max(u0, u1)
    ya, yb = min(y0, y1), max(y0, y1)
    d0, d1 = plane - depth * 0.5, plane + depth * 0.5
    jamb_w = 0.44
    hdr_h = 0.54

    if axis == "X":
        add_gbox(bm_vis, d0, d1, ya, yb + hdr_h, ua - jamb_w, ua, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_vis, d0, d1, ya, yb + hdr_h, ub, ub + jamb_w, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_vis, d0 - 0.08, d1 + 0.08, yb, yb + hdr_h, ua - jamb_w, ub + jamb_w, mat_idx=M_DARK_RIB, bevel=0.07)
        if crimson_header:
            add_gbox(bm_vis, d0 - 0.11, d1 + 0.11, yb + hdr_h - 0.18, yb + hdr_h + 0.06, ua, ub, mat_idx=M_CRIMSON, bevel=0.03)
        mid_u = (ua + ub) * 0.5
        # Diegetic Republic Sector Signage Lintel Plaque (chrome brackets + segmented sector light pips)
        add_gbox(bm_vis, d0 - 0.13, d1 + 0.13, yb + 0.06, yb + 0.31, mid_u - 1.24, mid_u + 1.24, mat_idx=M_CONDUIT, bevel=0.025)
        add_gbox(bm_vis, d0 - 0.15, d1 + 0.15, yb + 0.04, yb + 0.33, mid_u - 1.32, mid_u - 1.20, mat_idx=M_CHROME, bevel=0.015)
        add_gbox(bm_vis, d0 - 0.15, d1 + 0.15, yb + 0.04, yb + 0.33, mid_u + 1.20, mid_u + 1.32, mat_idx=M_CHROME, bevel=0.015)
        add_gbox(bm_vis, d0 - 0.16, d1 + 0.16, yb + 0.12, yb + 0.25, mid_u - 0.72, mid_u + 0.72, mat_idx=light_mat)
        for pip_off in (-1.04, -0.88, +0.88, +1.04):
            add_gbox(bm_vis, d0 - 0.16, d1 + 0.16, yb + 0.13, yb + 0.24, mid_u + pip_off - 0.055, mid_u + pip_off + 0.055, mat_idx=light_mat)
        add_gbox(bm_vis, d0, d1, ya - 0.02, ya + 0.012, ua, ub, mat_idx=M_CHROME)
    else:
        add_gbox(bm_vis, ua - jamb_w, ua, ya, yb + hdr_h, d0, d1, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_vis, ub, ub + jamb_w, ya, yb + hdr_h, d0, d1, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_vis, ua - jamb_w, ub + jamb_w, yb, yb + hdr_h, d0 - 0.08, d1 + 0.08, mat_idx=M_DARK_RIB, bevel=0.07)
        if crimson_header:
            add_gbox(bm_vis, ua, ub, yb + hdr_h - 0.18, yb + hdr_h + 0.06, d0 - 0.11, d1 + 0.11, mat_idx=M_CRIMSON, bevel=0.03)
        mid_u = (ua + ub) * 0.5
        # Diegetic Republic Sector Signage Lintel Plaque (chrome brackets + segmented sector light pips)
        add_gbox(bm_vis, mid_u - 1.24, mid_u + 1.24, yb + 0.06, yb + 0.31, d0 - 0.13, d1 + 0.13, mat_idx=M_CONDUIT, bevel=0.025)
        add_gbox(bm_vis, mid_u - 1.32, mid_u - 1.20, yb + 0.04, yb + 0.33, d0 - 0.15, d1 + 0.15, mat_idx=M_CHROME, bevel=0.015)
        add_gbox(bm_vis, mid_u + 1.20, mid_u + 1.32, yb + 0.04, yb + 0.33, d0 - 0.15, d1 + 0.15, mat_idx=M_CHROME, bevel=0.015)
        add_gbox(bm_vis, mid_u - 0.72, mid_u + 0.72, yb + 0.12, yb + 0.25, d0 - 0.16, d1 + 0.16, mat_idx=light_mat)
        for pip_off in (-1.04, -0.88, +0.88, +1.04):
            add_gbox(bm_vis, mid_u + pip_off - 0.055, mid_u + pip_off + 0.055, yb + 0.13, yb + 0.24, d0 - 0.16, d1 + 0.16, mat_idx=light_mat)
        add_gbox(bm_vis, ua, ub, ya - 0.02, ya + 0.012, d0, d1, mat_idx=M_CHROME)


def add_grailing(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh | None,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    height: float = 1.05,
    post_spacing: float = 2.2,
) -> None:
    a = Vector(p0_g)
    b = Vector(p1_g)
    length = (b - a).length
    if length < 0.15:
        return
    for h_off, w, d, mat in (
        (height, 0.085, 0.065, M_CHROME),
        (height * 0.58, 0.045, 0.045, M_DARK_RIB),
        (height * 0.26, 0.045, 0.045, M_DARK_RIB),
        (0.08, 0.07, 0.15, M_DARK_RIB),
    ):
        add_gbeam(bm_vis, (a.x, a.y + h_off, a.z), (b.x, b.y + h_off, b.z), w, d, mat_idx=mat, bevel=0.012)

    n_posts = max(2, int(math.ceil(length / post_spacing)) + 1)
    for i in range(n_posts):
        t = i / float(n_posts - 1)
        px = a.x + (b.x - a.x) * t
        py = a.y + (b.y - a.y) * t
        pz = a.z + (b.z - a.z) * t
        add_gbox(bm_vis, px - 0.045, px + 0.045, py, py + height, pz - 0.045, pz + 0.045, mat_idx=M_DARK_RIB, bevel=0.012)

    if bm_col is not None:
        add_gbeam(
            bm_col,
            (a.x, a.y + height * 0.5, a.z),
            (b.x, b.y + height * 0.5, b.z),
            0.14,
            height,
            mat_idx=0,
            bevel=0.0,
        )


def add_grailing_with_gaps(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh | None,
    axis: str,
    fixed_coord: float,
    y: float,
    u0: float,
    u1: float,
    gaps: list[tuple[float, float]] | None = None,
    height: float = 1.05,
) -> None:
    segs = [(min(u0, u1), max(u0, u1))]
    for ga, gb in (gaps or []):
        lo, hi = min(ga, gb), max(ga, gb)
        nxt = []
        for sa, sb in segs:
            if hi <= sa + 0.02 or lo >= sb - 0.02:
                nxt.append((sa, sb))
            else:
                if lo > sa + 0.08:
                    nxt.append((sa, lo))
                if hi < sb - 0.08:
                    nxt.append((hi, sb))
        segs = nxt
    for sa, sb in segs:
        if axis == "X":
            add_grailing(bm_vis, bm_col, (sa, y, fixed_coord), (sb, y, fixed_coord), height=height)
        else:
            add_grailing(bm_vis, bm_col, (fixed_coord, y, sa), (fixed_coord, y, sb), height=height)


def add_gstair(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    bottom_center_g: tuple[float, float, float],
    top_center_g: tuple[float, float, float],
    width: float,
    n_steps: int = 20,
    left_rail: bool = True,
    right_rail: bool = True,
) -> None:
    p0 = Vector(bottom_center_g)
    p1 = Vector(top_center_g)
    horiz = Vector((p1.x - p0.x, 0.0, p1.z - p0.z))
    run = horiz.length
    rise = p1.y - p0.y
    if run < 0.2 or abs(rise) < 0.1:
        return
    fwd = horiz.normalized()
    right = Vector((-fwd.z, 0.0, fwd.x))
    hw = width * 0.5
    step_run = run / float(n_steps)
    step_rise = rise / float(n_steps)
    slab_thick = 0.36

    for i in range(n_steps):
        t0 = i / float(n_steps)
        t1 = (i + 1) / float(n_steps)
        ymid_top = p0.y + rise * t1
        ybot = max(p0.y - 0.05, ymid_top - step_rise - 0.24)
        c_xz = p0 + fwd * ((t0 + t1) * 0.5 * run)
        yaw_deg = math.degrees(math.atan2(fwd.x, fwd.z))
        add_gbox_rot(
            bm_vis,
            (c_xz.x, (ymid_top + ybot) * 0.5, c_xz.z),
            (width - 0.18, ymid_top - ybot, step_run + 0.04),
            yaw_deg=yaw_deg,
            mat_idx=M_GRATE,
            bevel=0.025,
        )
        nose_xz = p0 + fwd * (t0 * run + 0.05)
        add_gbox_rot(
            bm_vis,
            (nose_xz.x, ymid_top - 0.02, nose_xz.z),
            (width - 0.22, 0.045, 0.08),
            yaw_deg=yaw_deg,
            mat_idx=M_CHROME,
            bevel=0.01,
        )

    for side_sign, has_rail in ((-1.0, left_rail), (+1.0, right_rail)):
        off = right * (side_sign * (hw - 0.08))
        sb0 = p0 + off
        sb1 = p1 + off
        add_gbeam(bm_vis, (sb0.x, sb0.y + 0.10, sb0.z), (sb1.x, sb1.y - 0.06, sb1.z), 0.18, 0.44, mat_idx=M_DARK_RIB, bevel=0.025)
        if has_rail:
            add_grailing(bm_vis, bm_col, (sb0.x, sb0.y + 0.12, sb0.z), (sb1.x, sb1.y, sb1.z), height=1.05, post_spacing=2.1)

    for frac in (0.45, 0.85):
        cy = p0.y + rise * frac - 0.35
        if cy > p0.y + 0.5:
            for side_sign in (-1.0, +1.0):
                st = p0 + fwd * (run * frac) + right * (side_sign * (hw - 0.22))
                add_gbox(bm_vis, st.x - 0.14, st.x + 0.14, p0.y, cy, st.z - 0.14, st.z + 0.14, mat_idx=M_DARK_RIB, bevel=0.02)

    corners_g = [
        p0 - right * hw,
        p0 + right * hw,
        p0 + right * hw - Vector((0.0, slab_thick, 0.0)),
        p0 - right * hw - Vector((0.0, slab_thick, 0.0)),
        p1 - right * hw,
        p1 + right * hw,
        p1 + right * hw - Vector((0.0, slab_thick, 0.0)),
        p1 - right * hw - Vector((0.0, slab_thick, 0.0)),
    ]
    bv = [bm_col.verts.new(g2b(c.x, c.y, c.z)) for c in corners_g]
    for q in ((0, 1, 5, 4), (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5), (0, 3, 2, 1), (4, 5, 6, 7)):
        try:
            f = bm_col.faces.new([bv[i] for i in q])
            f.material_index = 0
        except ValueError:
            pass


def add_three_bar_light_slat(
    bm_vis: bmesh.types.BMesh,
    center_g: tuple[float, float, float],
    normal_axis: str,
    normal_sign: float,
    tilt_deg: float = 0.0,
    slat_h: float = 1.45,
) -> None:
    """
    Signature Venator 3-bar vertical recessed glowing white light slat (Ref Bottom-Right!).
    3 distinct parallel glowing vertical slats separated by crisp dark bevel mullions!
    """
    cx, cy, cz = center_g
    frame_w = 0.72
    frame_d = 0.14
    yaw = 0.0 if normal_axis == "Z" else 90.0
    pitch = tilt_deg * normal_sign if normal_axis == "Z" else 0.0
    roll = -tilt_deg * normal_sign if normal_axis == "X" else 0.0

    add_gbox_rot(bm_vis, (cx, cy, cz), (frame_w, slat_h + 0.22, frame_d), yaw_deg=yaw, pitch_deg=pitch, roll_deg=roll, mat_idx=M_DARK_RIB, bevel=0.025)
    # 3 clearly separated parallel glowing white slats with dark recessed dividers between them!
    for bar_off in (-0.21, 0.0, +0.21):
        if normal_axis == "X":
            bx = cx + normal_sign * 0.065
            by = cy
            bz = cz + bar_off
        else:
            bx = cx + bar_off
            by = cy
            bz = cz + normal_sign * 0.065
        add_gbox_rot(bm_vis, (bx, by, bz), (0.095, slat_h, 0.055), yaw_deg=yaw, pitch_deg=pitch, roll_deg=roll, mat_idx=M_LWHITE, bevel=0.01)


def add_angled_three_bar_rib_lights(
    bm_vis: bmesh.types.BMesh,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    inward_dir_g: tuple[float, float, float],
    axis_along_g: tuple[float, float, float],
    bar_len: float = 1.45,
) -> None:
    """
    Place 3 crisp parallel glowing white slats directly ON the inward-facing angled surface
    of a trapezoidal corridor rib (aligned exactly along p0_g -> p1_g so ALL 3 bars shine
    cleanly down the corridor, matching Bottom-Right of ref_venator_architecture!).
    """
    a = Vector(p0_g)
    b = Vector(p1_g)
    mid = (a + b) * 0.5
    u_along_rib = (b - a).normalized()
    v_in = Vector(inward_dir_g).normalized()
    w_corr = Vector(axis_along_g).normalized()

    # Dark chamfered recessed light housing flush on the inner rib face
    h0 = mid - u_along_rib * (bar_len * 0.5 + 0.12) + v_in * 0.16
    h1 = mid + u_along_rib * (bar_len * 0.5 + 0.12) + v_in * 0.16
    add_gbeam(bm_vis, (h0.x, h0.y, h0.z), (h1.x, h1.y, h1.z), 0.72, 0.12, mat_idx=M_DARK_RIB, bevel=0.02)

    # 3 distinct parallel white glowing bars offset along the corridor axis (w_corr)!
    for off in (-0.21, 0.0, +0.21):
        b0 = mid - u_along_rib * (bar_len * 0.5) + v_in * 0.22 + w_corr * off
        b1 = mid + u_along_rib * (bar_len * 0.5) + v_in * 0.22 + w_corr * off
        add_gbeam(bm_vis, (b0.x, b0.y, b0.z), (b1.x, b1.y, b1.z), 0.085, 0.06, mat_idx=M_LWHITE, bevel=0.008)


def add_flanged_pipe(
    bm_vis: bmesh.types.BMesh,
    p0_g: tuple[float, float, float],
    p1_g: tuple[float, float, float],
    radius: float,
    flange_spacing: float = 3.2,
    mat_pipe: int = M_CONDUIT,
    mat_flange: int = M_CHROME,
) -> None:
    add_gcyl(bm_vis, p0_g, p1_g, radius, radius, segments=24, mat_idx=mat_pipe)
    a = Vector(p0_g)
    b = Vector(p1_g)
    vec = b - a
    length = vec.length
    if length < 0.6:
        return
    d = vec.normalized()
    n_fl = max(1, int(length / flange_spacing))
    for k in range(1, n_fl):
        t = k / float(n_fl)
        mid = a + vec * t
        f0 = mid - d * 0.11
        f1 = mid + d * 0.11
        add_gcyl(bm_vis, (f0.x, f0.y, f0.z), (f1.x, f1.y, f1.z), radius * 1.28, radius * 1.28, segments=24, mat_idx=mat_flange)


# =============================================================================
# GLB Export Helper
# =============================================================================

def export_glb(filepath: Path) -> tuple[float, int]:
    filepath.parent.mkdir(parents=True, exist_ok=True)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total_tris = 0
    for obj in bpy.data.objects:
        if obj.type == "MESH":
            ev = obj.evaluated_get(depsgraph)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            total_tris += len(me.loop_triangles)
            ev.to_mesh_clear()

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
    size_mb = filepath.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {filepath.name:<34} {size_mb:6.2f} MB | {total_tris:8,} tris")
    return size_mb, total_tris


# =============================================================================
# ZONE 1: Main Starfighter Hangar Bay (venator_main_hangar.glb)
# Godot: X [-28, +28], Z [-26, +26], Y [0, 22]
# =============================================================================

def build_main_hangar(tex: VenatorTextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 1: Venator Main Starfighter Hangar Bay ===")
    clear_scene()
    mats = build_venator_materials(tex)
    plist = palette_list(mats)

    # 1. Main Hangar Floor Deck (-col) + Taxiway Hazard Markings + Floor Grates
    bm_floor = bmesh.new()
    add_gbox(bm_floor, -28.0, +28.0, -0.65, 0.0, -26.0, +26.0, mat_idx=M_HDECK)
    apply_box_uv(bm_floor, scale=0.16)
    finalize_bmesh_object("Hangar_Floor-col", bm_floor, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    bm_mark = bmesh.new()
    for sx in (-7.8, +7.8):
        add_gbox(bm_mark, sx - 0.42, sx + 0.42, 0.0, 0.012, -16.5, +24.4, mat_idx=M_HAZARD)
    add_gbox(bm_mark, -16.2, +16.2, 0.0, 0.012, +23.2, +24.1, mat_idx=M_HAZARD)
    add_gbox(bm_mark, -18.5, +18.5, 0.0, 0.012, -16.8, -16.0, mat_idx=M_HAZARD)
    for sx in (-15.0, +15.0):
        for pz in (-7.5, +4.5, +16.5):
            add_gbox(bm_mark, sx - 4.4, sx + 4.4, 0.0, 0.010, pz - 0.22, pz + 0.22, mat_idx=M_HAZARD)
    add_gbox(bm_mark, -0.95, +0.95, 0.0, 0.010, -15.6, +22.8, mat_idx=M_CRIMSON)
    for gx in (-19.2, -9.2, +9.2, +19.2):
        for gz in (-3.0, +10.5):
            add_gbox(bm_mark, gx - 1.5, gx + 1.5, 0.0, 0.025, gz - 1.5, gz + 1.5, mat_idx=M_DARK_RIB, bevel=0.015)
            add_gbox(bm_mark, gx - 1.25, gx + 1.25, 0.01, 0.032, gz - 1.25, gz + 1.25, mat_idx=M_GRATE)
            add_gbox(bm_mark, gx - 1.35, gx + 1.35, 0.01, 0.036, gz - 1.38, gz - 1.28, mat_idx=M_LAMBER)
            add_gbox(bm_mark, gx - 1.35, gx + 1.35, 0.01, 0.036, gz + 1.28, gz + 1.38, mat_idx=M_LAMBER)
    apply_box_uv(bm_mark, scale=0.45)
    finalize_bmesh_object("Hangar_DeckMarkings", bm_mark, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    # 2. Outer Bulkheads (100% EXACT open doorways!) + Trapezoidal Slanted Hull + Vaulted Ceiling
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()

    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", 27.55, 28.0, -26.0, +26.0, 0.0, 9.6,
        openings=[(-2.3, +2.3, 0.0, 4.4), (-2.2, +2.2, 5.4, 9.4)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", -28.0, -27.55, -26.0, +26.0, 0.0, 9.6,
        openings=[(-2.3, +2.3, 0.0, 4.4), (-14.1, -9.9, 5.4, 9.4)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "Z", -26.0, -25.55, -28.0, +28.0, 0.0, 22.0,
        openings=[(-2.3, +2.3, 0.0, 4.2), (-3.2, +3.2, 5.4, 10.0)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )

    # Slanted Upper Trapezoidal Hull Walls (Y = 9.6 at X = +/-28.0 -> Y = 22.0 at X = +/-21.5)
    for side in (-1.0, +1.0):
        x_bot_in = side * 27.55
        x_bot_out = side * 28.15
        x_top_in = side * 21.35
        x_top_out = side * 22.05
        poly = [(x_bot_in, 9.55), (x_bot_out, 9.55), (x_top_out, 22.15), (x_top_in, 22.15)]
        if side < 0:
            poly = list(reversed(poly))
        add_gprism_extrude(bm_walls, poly, "Z", -26.0, +26.4, mat_idx=M_GUNMETAL)
        add_gprism_extrude(bm_walls_col, poly, "Z", -26.0, +26.4, mat_idx=0)

    # Vaulted Ceiling Deck
    add_gbox(bm_walls, -22.1, +22.1, 21.6, 22.4, -26.0, +26.4, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -22.1, +22.1, 21.6, 22.4, -26.0, +26.4, mat_idx=0)

    # South Bulkhead around Giant Octagonal Mag-Con Containment Shield Portal (Z in [26.0, 26.75])
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "Z", 26.0, 26.75, -28.0, +28.0, 0.0, 22.0,
        openings=[(-16.0, +16.0, 0.6, 15.6)],
        mat_idx=M_GUNMETAL, bevel=0.03,
    )
    ch = 3.6
    oct_corners = [
        [(-16.2, 0.55), (-16.2 + ch, 0.55), (-16.2, 0.55 + ch)],
        [(+16.2, 0.55), (+16.2, 0.55 + ch), (+16.2 - ch, 0.55)],
        [(-16.2, 15.65), (-16.2, 15.65 - ch), (-16.2 + ch, 15.65)],
        [(+16.2, 15.65), (+16.2 - ch, 15.65), (+16.2, 15.65 - ch)],
    ]
    for tri in oct_corners:
        add_gprism_extrude(bm_walls, tri, "Z", 25.85, 26.85, mat_idx=M_DARK_RIB)
        add_gprism_extrude(bm_walls_col, tri, "Z", 25.85, 26.85, mat_idx=0)
    add_gbox(bm_walls, -16.2, +16.2, 0.0, 0.62, 25.65, 26.75, mat_idx=M_DARK_RIB, bevel=0.08)
    add_gbox(bm_walls, -12.6, +12.6, 0.56, 0.64, 25.70, 26.10, mat_idx=M_HAZARD)
    # Invisible Mag-Con containment barrier in collider only so players don't fall into space
    add_gbox(bm_walls_col, -16.2, +16.2, 0.6, 15.6, 26.45, 26.75, mat_idx=0)

    # Heavy Architectural South Bulkhead Ribbing, Diagonal Portal Braces, Republic Crimson Flank Bands & Conduits!
    for side in (-1.0, +1.0):
        # Massive armored vertical buttress piers framing the Mag-Con Portal on the South Bulkhead
        add_gbox(bm_walls, side * 16.4, side * 18.2, 0.0, 21.8, 25.25, 26.15, mat_idx=M_DARK_RIB, bevel=0.08)
        add_gbox(bm_walls, side * 21.4, side * 22.4, 0.0, 21.6, 25.45, 26.15, mat_idx=M_DARK_RIB, bevel=0.06)
        # Bold Republic Crimson accent stripes flanking the South Bulkhead!
        add_gbox(bm_walls, side * 18.6, side * 20.8, 1.5, 19.2, 25.86, 26.04, mat_idx=M_CRIMSON, bevel=0.02)
        # Horizontal structural header beams bracing South Bulkhead flanks
        for hy in (5.4, 10.6, 15.8):
            add_gbox(bm_walls, side * 16.4, side * 27.6, hy - 0.36, hy + 0.36, 25.35, 26.08, mat_idx=M_DARK_RIB, bevel=0.04)
        # Diagonal heavy steel collar gusset braces from top octagon corners up to vaulted ceiling!
        add_gbeam(bm_walls, (side * 15.8, 15.6, 25.5), (side * 20.8, 21.6, 25.5), 0.72, 0.85, mat_idx=M_DARK_RIB, bevel=0.05)
        add_gbeam(bm_walls, (side * 12.6, 15.8, 25.5), (side * 12.6, 21.6, 25.5), 0.72, 0.85, mat_idx=M_DARK_RIB, bevel=0.05)
        # Vertical flanged coolant pipes framing the outer South bulkhead corners
        add_flanged_pipe(bm_walls, (side * 22.9, 0.0, 25.4), (side * 22.9, 17.5, 25.4), radius=0.28, flange_spacing=3.4)
        # Glowing 3-bar safety light slats flanking the Mag-Con Portal!
        add_three_bar_light_slat(bm_walls, (side * 19.7, 7.8, 25.82), "Z", -1.0, slat_h=1.65)
        add_three_bar_light_slat(bm_walls, (side * 19.7, 13.0, 25.82), "Z", -1.0, slat_h=1.65)
    # Massive coffered header gantry above the Mag-Con Portal (X in [-16.5, +16.5], Y in [15.8, 21.6])
    add_gbox(bm_walls, -16.6, +16.6, 15.7, 16.7, 25.15, 26.10, mat_idx=M_DARK_RIB, bevel=0.07)
    add_gbox(bm_walls, -14.0, +14.0, 16.7, 17.4, 25.82, 26.04, mat_idx=M_CRIMSON, bevel=0.02)
    for hx in (-8.0, 0.0, +8.0):
        add_gbox(bm_walls, hx - 0.45, hx + 0.45, 16.5, 21.6, 25.35, 26.08, mat_idx=M_DARK_RIB, bevel=0.05)
    for hx in (-4.0, +4.0):
        add_gbox(bm_walls, hx - 2.2, hx + 2.2, 18.4, 19.4, 25.82, 26.02, mat_idx=M_LWHITE)

    # Beveled Giant Cyan Mag-Con Emitter Collar tracing all 8 edges of the Octagon!
    oct_pts = [
        (-16.0 + ch, 0.6),
        (+16.0 - ch, 0.6),
        (+16.0, 0.6 + ch),
        (+16.0, 15.6 - ch),
        (+16.0 - ch, 15.6),
        (-16.0 + ch, 15.6),
        (-16.0, 15.6 - ch),
        (-16.0, 0.6 + ch),
    ]
    for i in range(8):
        pA = oct_pts[i]
        pB = oct_pts[(i + 1) % 8]
        add_gbeam(bm_walls, (pA[0], pA[1], 25.72), (pB[0], pB[1], 25.72), 0.88, 1.02, mat_idx=M_DARK_RIB, bevel=0.08)
        mx, my = (pA[0] + pB[0]) * 0.5, (pA[1] + pB[1]) * 0.5
        in_v = Vector((-mx, 8.1 - my)).normalized() * 0.28
        add_gbeam(
            bm_walls,
            (pA[0] + in_v.x, pA[1] + in_v.y, 26.05),
            (pB[0] + in_v.x, pB[1] + in_v.y, 26.05),
            0.22,
            0.34,
            mat_idx=M_LCYAN,
            bevel=0.02,
        )

    # Portal Surrounds for ALL 6 Open Doorways!
    add_portal_frame(bm_walls, "X", +27.8, -2.3, +2.3, 0.0, 4.4, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "X", +27.8, -2.2, +2.2, 5.4, 9.4, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "X", -27.8, -2.3, +2.3, 0.0, 4.4, light_mat=M_LRED)
    add_portal_frame(bm_walls, "X", -27.8, -14.1, -9.9, 5.4, 9.4, light_mat=M_LRED)
    add_portal_frame(bm_walls, "Z", -25.8, -3.2, +3.2, 5.4, 10.0, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "Z", -25.8, -2.3, +2.3, 0.0, 4.2, light_mat=M_LAMBER)

    # 3. 8 Massive Chamfered Structural Hull Arches with BOLD PROUD Republic Crimson Stripes (Ref Top-Left!)
    arch_zs = [-22.0, -15.0, -8.0, -1.0, +6.0, +13.0, +20.0, +25.0]
    for idx_a, az in enumerate(arch_zs):
        for side in (-1.0, +1.0):
            p_mid = (side * 27.15, 9.75, az)
            p_top = (side * 21.05, 21.55, az)
            # Massive beveled dark structural hull arch beam
            add_gbeam(bm_walls, p_mid, p_top, 1.18, 1.38, mat_idx=M_DARK_RIB, bevel=0.10)
            # BOLD PROUD Republic Crimson Naval Stripe sitting cleanly ON the inner face of the arch (NEVER buried inside!)
            if idx_a in (0, 1, 2, 4, 5, 6):
                # Inward normal from slanted wall is (-side * 0.89, -0.45, 0) -> offset inward by 0.72 m so it sits proud of the 1.38m beam!
                p_c0 = (side * (27.15 - 0.68), 9.65, az)
                p_c1 = (side * (21.05 - 0.68), 21.35, az)
                add_gbeam(bm_walls, p_c0, p_c1, 0.74, 0.16, mat_idx=M_CRIMSON, bevel=0.02)
            # Lower vertical pilaster legs (skip Z=-1 which sits above E/W central portals!)
            if abs(az + 1.0) > 0.5:
                x0_p = 26.82 if side > 0 else -27.65
                x1_p = 27.65 if side > 0 else -26.82
                add_gbox(bm_walls, x0_p, x1_p, 0.0, 9.8, az - 0.54, az + 0.54, mat_idx=M_DARK_RIB, bevel=0.07)
                if idx_a in (1, 2, 4, 5, 6):
                    cx0 = 26.74 if side > 0 else -26.84
                    cx1 = 26.84 if side > 0 else -26.74
                    add_gbox(bm_walls, cx0, cx1, 0.8, 9.2, az - 0.34, az + 0.34, mat_idx=M_CRIMSON)
        # Overhead vaulted ceiling cross-girder + crimson trim band
        add_gbeam(bm_walls, (-21.2, 21.2, az), (+21.2, 21.2, az), 1.18, 1.12, mat_idx=M_DARK_RIB, bevel=0.08)

    # Extra bold painted Republic Crimson wall stripes between the slanted arches (exact Ref Top-Left!)
    for z_stripe in (-18.5, -11.5, +2.5, +16.5):
        for side in (-1.0, +1.0):
            # Flush on slanted upper wall inner face: X(Y) = side * (27.55 - (Y-9.55)/12.6 * 6.20)
            p_s0 = (side * 27.38, 9.8, z_stripe)
            p_s1 = (side * 21.35, 21.7, z_stripe)
            add_gbeam(bm_walls, p_s0, p_s1, 1.55, 0.14, mat_idx=M_CRIMSON, bevel=0.02)
            # Horizontal structural wall stringer ribs running along the slanted bay between arches
            for ry in (12.8, 16.4, 19.6):
                rx = side * (27.45 - (ry - 9.55) / 12.6 * 6.15)
                add_gbox(bm_walls, rx - 0.22, rx + 0.22, ry - 0.20, ry + 0.20, -25.4, +25.4, mat_idx=M_DARK_RIB, bevel=0.03)

    # Portal-flanking lower pilasters at Z = -3.1 and +3.1 carrying the Z=-1 arch cleanly
    for pz in (-3.1, +3.1):
        for side in (-1.0, +1.0):
            x0_p = 26.82 if side > 0 else -27.65
            x1_p = 27.65 if side > 0 else -26.82
            add_gbox(bm_walls, x0_p, x1_p, 0.0, 9.8, pz - 0.42, pz + 0.42, mat_idx=M_DARK_RIB, bevel=0.06)
    for side in (-1.0, +1.0):
        x0_b = 26.78 if side > 0 else -27.65
        x1_b = 27.65 if side > 0 else -26.78
        add_gbox(bm_walls, x0_b, x1_b, 9.42, 10.38, -3.5, +3.5, mat_idx=M_DARK_RIB, bevel=0.06)
        # Horizontal crimson stripe along East & West catwalk walls (skipping doorways!)
        sx0 = 27.45 if side > 0 else -27.58
        sx1 = 27.58 if side > 0 else -27.45
        add_gbox(bm_walls, sx0, sx1, 7.1, 7.65, +3.2, +24.8, mat_idx=M_CRIMSON)
        add_gbox(bm_walls, sx0, sx1, 7.1, 7.65, -25.0, -15.2, mat_idx=M_CRIMSON)
        # 3-bar light slats along catwalk walls
        for lz in (-18.5, -5.0, +9.5, +16.5):
            add_three_bar_light_slat(bm_walls, (side * 27.45, 7.4, lz), "X", -side, slat_h=1.45)

    # Recessed Ceiling Fluorescent Light Bays & Side Slanted Lights
    for k in range(len(arch_zs) - 1):
        z_mid = 0.5 * (arch_zs[k] + arch_zs[k + 1])
        for lx in (-12.5, 0.0, +12.5):
            add_gbox(bm_walls, lx - 3.6, lx + 3.6, 21.35, 21.68, z_mid - 1.15, z_mid + 1.15, mat_idx=M_DARK_RIB, bevel=0.04)
            add_gbox(bm_walls, lx - 3.2, lx + 3.2, 21.28, 21.40, z_mid - 0.85, z_mid + 0.85, mat_idx=M_LWHITE)
        for side in (-1.0, +1.0):
            add_gbeam(bm_walls, (side * 22.9, 17.6, z_mid - 1.6), (side * 22.9, 17.6, z_mid + 1.6), 0.25, 0.45, mat_idx=M_LWHITE, bevel=0.01)

    # Overhead Starfighter Hoist Crane Gantry Rails + Mobile Bridge Hoist
    for sx in (-12.5, +12.5):
        add_gbox(bm_walls, sx - 0.36, sx + 0.36, 18.4, 19.3, -25.4, +25.4, mat_idx=M_DARK_RIB, bevel=0.04)
        add_gbox(bm_walls, sx - 0.42, sx + 0.42, 18.38, 18.56, -25.4, +25.4, mat_idx=M_CRANE, bevel=0.02)
        for az in arch_zs:
            add_gbox(bm_walls, sx - 0.18, sx + 0.18, 19.3, 21.2, az - 0.22, az + 0.22, mat_idx=M_CHROME)
    add_gbox(bm_walls, -12.8, +12.8, 19.3, 20.1, +2.6, +4.4, mat_idx=M_DARK_RIB, bevel=0.05)
    add_gbox(bm_walls, -12.6, +12.6, 19.45, 19.85, +2.52, +2.64, mat_idx=M_HAZARD)
    add_gbox(bm_walls, -12.6, +12.6, 19.45, 19.85, +4.36, +4.48, mat_idx=M_HAZARD)
    add_gbox(bm_walls, +1.8, +4.6, 18.2, 19.3, +2.8, +4.2, mat_idx=M_CRANE, bevel=0.06)
    add_gcyl(bm_walls, (+3.2, 17.6, +3.5), (+3.2, 18.2, +3.5), 0.35, 0.45, segments=24, mat_idx=M_CHROME)

    # North Bulkhead Detail & Observation Gallery Window
    add_gbox(bm_walls, -25.0, +25.0, 10.6, 11.4, -25.6, -25.25, mat_idx=M_CRIMSON, bevel=0.03)
    for nx in (-18.0, -10.0, +10.0, +18.0):
        add_three_bar_light_slat(bm_walls, (nx, 2.7, -25.45), "Z", +1.0, slat_h=1.6)
        add_three_bar_light_slat(bm_walls, (nx, 7.6, -25.45), "Z", +1.0, slat_h=1.6)
    add_gbox(bm_walls, -9.6, +9.6, 12.0, 16.0, -25.6, -24.4, mat_idx=M_DARK_RIB, bevel=0.08)
    f_nwin = add_gbox(bm_walls, -8.8, +8.8, 12.6, 15.3, -24.45, -24.30, mat_idx=M_PODWIN)
    for mx in (-6.0, -3.0, 0.0, +3.0, +6.0):
        add_gbox(bm_walls, mx - 0.14, mx + 0.14, 12.4, 15.5, -24.50, -24.22, mat_idx=M_DARK_RIB, bevel=0.02)

    # 4. Cantilevered Hangar Traffic Control Pods (X = +/-24.2, Y = 9.8..13.6, Z = -6.0 & +10.0 — Ref Top-Left!)
    pod_win_faces: list[bmesh.types.BMFace] = []
    for side in (-1.0, +1.0):
        for pz in (-6.0, +10.0):
            for sz_off in (-2.5, 0.0, +2.5):
                add_gbeam(
                    bm_walls,
                    (side * 27.6, 8.0, pz + sz_off),
                    (side * 23.0, 10.0, pz + sz_off * 0.72),
                    0.34,
                    0.42,
                    mat_idx=M_DARK_RIB,
                    bevel=0.03,
                )
            x_in = side * 22.4
            x_out = side * 27.4
            # Tapered armored control pod lower keel + upper roof brow
            add_gbox(bm_walls, x_in + side * 0.35, x_out, 9.8, 10.85, pz - 3.8, pz + 3.8, mat_idx=M_DARK_RIB, bevel=0.14)
            add_gbox(bm_walls, x_in, x_out, 12.75, 13.75, pz - 3.9, pz + 3.9, mat_idx=M_DARK_RIB, bevel=0.15)
            # Crimson trim band on pod belly
            add_gbox(bm_walls, x_in + side * 0.25, x_in + side * 0.48, 10.05, 10.50, pz - 3.5, pz + 3.5, mat_idx=M_CRIMSON)
            # Warm golden-amber panoramic observation window band!
            wx0 = x_in + side * 0.18 if side > 0 else x_in - 0.34
            wx1 = x_in + side * 0.34 if side > 0 else x_in - 0.18
            wf = add_gbox(bm_walls, wx0, wx1, 10.85, 12.80, pz - 3.45, pz + 3.45, mat_idx=M_PODWIN)
            pod_win_faces.extend(wf)
            wf2 = add_gbox(bm_walls, x_in + side * 0.3, x_out - side * 1.4, 10.85, 12.80, pz - 3.72, pz - 3.52, mat_idx=M_PODWIN)
            wf3 = add_gbox(bm_walls, x_in + side * 0.3, x_out - side * 1.4, 10.85, 12.80, pz + 3.52, pz + 3.72, mat_idx=M_PODWIN)
            pod_win_faces.extend(wf2 + wf3)
            # Crisp dark angled window mullions
            for mz in (-3.48, -1.74, 0.0, +1.74, +3.48):
                add_gbeam(bm_walls, (x_in + side * 0.30, 10.8, pz + mz), (x_in + side * 0.04, 12.85, pz + mz), 0.16, 0.18, mat_idx=M_DARK_RIB, bevel=0.02)
            # Roof comms array & underside amber marker lamps
            add_gcyl(bm_walls, (side * 23.6, 13.75, pz - 1.2), (side * 23.6, 15.4, pz - 1.2), 0.07, 0.03, segments=16, mat_idx=M_CHROME)
            add_gcyl(bm_walls, (side * 23.6, 13.75, pz + 1.2), (side * 23.6, 14.9, pz + 1.2), 0.06, 0.03, segments=16, mat_idx=M_CHROME)
            add_gbox(bm_walls, side * 22.8 - 0.14, side * 22.8 + 0.14, 9.65, 9.82, pz - 0.14, pz + 0.14, mat_idx=M_LAMBER)

    apply_box_uv(bm_walls, scale=0.20)
    apply_face_fit_uv(bm_walls, f_nwin + pod_win_faces)
    finalize_bmesh_object("Hangar_Walls_Arches", bm_walls, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Hangar_Walls-colonly", bm_walls_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # Crystal-Clear Center Mag-Con Rim Shimmer Film (fx_ prefix, zero collision!)
    bm_mag = bmesh.new()
    v_oct = [bm_mag.verts.new(g2b(px, py, 26.20)) for px, py in oct_pts]
    f_oct = bm_mag.faces.new(v_oct)
    uv_layer = bm_mag.loops.layers.uv.verify()
    for lp, (px, py) in zip(f_oct.loops, oct_pts):
        lp[uv_layer].uv = ((px + 16.0) / 32.0, (py - 0.6) / 15.0)
    finalize_bmesh_object("fx_magcon_shield_film", bm_mag, material=mats["magcon_film"], smooth_angle_deg=180.0, uv_scale=None)

    # 5. Cantilevered Upper Hangar Control Catwalks (Y = 5.4 m) + Railings (1.05 m)
    bm_cat = bmesh.new()
    bm_cat_col = bmesh.new()
    add_gbox(bm_cat, 22.0, 28.0, 5.05, 5.40, -26.0, +14.0, mat_idx=M_GRATE, bevel=0.03)
    add_gbox(bm_cat, 22.0, 22.35, 4.90, 5.42, -26.0, +14.0, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat_col, 22.0, 28.0, 5.05, 5.40, -26.0, +14.0, mat_idx=0)

    add_gbox(bm_cat, -28.0, -22.0, 5.05, 5.40, -26.0, +14.0, mat_idx=M_GRATE, bevel=0.03)
    add_gbox(bm_cat, -22.35, -22.0, 4.90, 5.42, -26.0, +14.0, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat_col, -28.0, -22.0, 5.05, 5.40, -26.0, +14.0, mat_idx=0)

    add_gbox(bm_cat, -22.0, +22.0, 5.05, 5.40, -26.0, -19.5, mat_idx=M_GRATE, bevel=0.03)
    add_gbox(bm_cat, -22.0, +22.0, 4.90, 5.42, -19.85, -19.5, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat_col, -22.0, +22.0, 5.05, 5.40, -26.0, -19.5, mat_idx=0)
    add_gbox(bm_cat, -3.2, +3.2, 5.40, 5.418, -26.0, -19.8, mat_idx=M_BCRIMSON)

    for cz in (-22.0, -15.0, -8.0, +6.0, +13.0):
        for side in (-1.0, +1.0):
            add_gbeam(bm_cat, (side * 27.6, 2.2, cz), (side * 22.3, 5.05, cz), 0.34, 0.42, mat_idx=M_DARK_RIB, bevel=0.03)
            add_gbox(bm_cat, side * 24.5 - 0.8, side * 24.5 + 0.8, 4.98, 5.06, cz - 0.14, cz + 0.14, mat_idx=M_LWHITE)
    for cx in (-16.0, -8.0, +8.0, +16.0):
        add_gbeam(bm_cat, (cx, 2.2, -25.6), (cx, 5.05, -19.8), 0.34, 0.42, mat_idx=M_DARK_RIB, bevel=0.03)

    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", -19.55, 5.40, -22.0, +22.0, gaps=[(-21.9, -17.7), (+17.7, +21.9)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", +22.05, 5.40, -19.55, +14.0)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", -22.05, 5.40, -19.55, +14.0)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", +13.95, 5.40, 22.0, 27.55, gaps=[(22.5, 26.7)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", +13.95, 5.40, -27.55, -22.0, gaps=[(-26.7, -22.5)])

    apply_box_uv(bm_cat, scale=0.42)
    finalize_bmesh_object("Hangar_Catwalks", bm_cat, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Hangar_Catwalks-colonly", bm_cat_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 6. 4 Wide Walkable Stairs (width=4.0m, rise=5.4m, run=10.8m, slope=26.56 deg!)
    bm_st = bmesh.new()
    bm_st_col = bmesh.new()
    add_gstair(bm_st, bm_st_col, (+19.8, 0.0, -8.7), (+19.8, 5.4, -19.5), width=4.0, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (-19.8, 0.0, -8.7), (-19.8, 5.4, -19.5), width=4.0, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (+24.6, 0.0, +24.8), (+24.6, 5.4, +14.0), width=4.0, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (-24.6, 0.0, +24.8), (-24.6, 5.4, +14.0), width=4.0, n_steps=20, left_rail=True, right_rail=True)

    apply_box_uv(bm_st, scale=0.45)
    finalize_bmesh_object("Hangar_Stairs", bm_st, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Hangar_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], uv_scale=None, hide_render=True)

    return export_glb(ENV_DIR / "venator_main_hangar.glb")


# =============================================================================
# ZONE 2: Twin-Pit Command Bridge (venator_bridge_command.glb)
# Godot: X [-18, +18], Z [-64, -26], Y [0, 14.5]
# =============================================================================

def _add_bridge_pit_console_bank(
    bm_vis: bmesh.types.BMesh,
    bm_col: bmesh.types.BMesh,
    screen_faces: list[bmesh.types.BMFace],
    wall_x: float,
    face_dir: float,
    z_center: float,
    length_z: float = 3.2,
    y_floor: float = 4.2,
) -> None:
    """
    Build a grounded, multi-tiered Republic Venator crew pit tactical console desk
    built cleanly in Godot coordinates (ZERO sideways floating screens!).
    face_dir: +1 faces +X (East), -1 faces -X (West).
    """
    z0, z1 = z_center - length_z * 0.5, z_center + length_z * 0.5
    # Back of desk sits flush at wall_x - face_dir * 0.52; front lip at wall_x + face_dir * 0.52
    x_back = wall_x - face_dir * 0.55
    x_front = wall_x + face_dir * 0.50
    x_mid = wall_x + face_dir * 0.05

    # Lower armored pedestal base (Y = 4.20..4.95)
    add_gbox(bm_vis, x_back, x_front, y_floor, y_floor + 0.72, z0, z1, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_col, x_back, x_front, y_floor, y_floor + 0.90, z0, z1, mat_idx=0)
    # Upper recessed monitor hood (Y = 4.92..5.52, strictly tucked INSIDE the pit wall below Y=5.85 parapet!)
    add_gbox(bm_vis, x_back, x_mid, y_floor + 0.70, y_floor + 1.38, z0, z1, mat_idx=M_DARK_RIB, bevel=0.04)

    # Flush sloped keyboard control deck quad (between x_mid @ Y+0.88 and x_front @ Y+0.72)
    k_pts = [
        (x_mid + face_dir * 0.02,   y_floor + 0.90, z0 + 0.14),
        (x_mid + face_dir * 0.02,   y_floor + 0.90, z1 - 0.14),
        (x_front + face_dir * 0.02, y_floor + 0.74, z1 - 0.14),
        (x_front + face_dir * 0.02, y_floor + 0.74, z0 + 0.14),
    ]
    if face_dir < 0:
        k_pts = list(reversed(k_pts))
    screen_faces.extend(add_gquad_panel(bm_vis, *k_pts, mat_idx=M_SCREEN))

    # Flush angled upper tactical display monitor quad (recessed cleanly inside dark hood!)
    m_pts = [
        (x_mid - face_dir * 0.08, y_floor + 1.32, z0 + 0.16),
        (x_mid - face_dir * 0.08, y_floor + 1.32, z1 - 0.16),
        (x_mid + face_dir * 0.04, y_floor + 0.94, z1 - 0.16),
        (x_mid + face_dir * 0.04, y_floor + 0.94, z0 + 0.16),
    ]
    if face_dir < 0:
        m_pts = list(reversed(m_pts))
    screen_faces.extend(add_gquad_panel(bm_vis, *m_pts, mat_idx=M_SCREEN))


def build_bridge_command(tex: VenatorTextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 2: Venator Twin-Pit Command Bridge ===")
    clear_scene()
    mats = build_venator_materials(tex)
    plist = palette_list(mats)

    bm_floor = bmesh.new()
    bm_floor_col = bmesh.new()
    screen_faces: list[bmesh.types.BMFace] = []

    # 1. Lower Service Vestibule Floor (Y = 0.0, X in [-18, +18], Z in [-34, -26])
    add_gbox(bm_floor, -18.0, +18.0, -0.55, 0.0, -34.0, -26.0, mat_idx=M_CFLOOR)
    add_gbox(bm_floor_col, -18.0, +18.0, -0.55, 0.0, -34.0, -26.0, mat_idx=0)
    add_gbox(bm_floor, -18.0, +18.0, 0.0, 5.4, -34.4, -34.0, mat_idx=M_GUNMETAL, bevel=0.03)
    add_gbox(bm_floor_col, -18.0, +18.0, 0.0, 5.4, -34.4, -34.0, mat_idx=0)

    # 2. Upper Command Entry Deck in Vestibule (X in [-5.0, +5.0], Z in [-34.0, -26.0], Y = 5.4 m)
    add_gbox(bm_floor, -5.0, +5.0, 5.05, 5.40, -34.0, -26.0, mat_idx=M_HDECK, bevel=0.03)
    add_gbox(bm_floor, -2.2, +2.2, 5.40, 5.42, -34.0, -26.0, mat_idx=M_BCRIMSON)
    add_gbox(bm_floor_col, -5.0, +5.0, 5.05, 5.40, -34.0, -26.0, mat_idx=0)
    for sx in (-4.6, +4.6):
        add_gbox(bm_floor, sx - 0.35, sx + 0.35, 0.0, 5.05, -27.4, -26.6, mat_idx=M_DARK_RIB, bevel=0.04)
        add_gbox(bm_floor_col, sx - 0.35, sx + 0.35, 0.0, 5.05, -27.4, -26.6, mat_idx=0)

    # 3. Main Command Bridge Deck (Z in [-62.5, -34.0], Y = 5.4 m) with Twin Recessed Crew Pits (Y = 4.2 m)!
    add_gbox(bm_floor, -18.0, +18.0, 5.05, 5.40, -37.0, -34.0, mat_idx=M_CFLOOR, bevel=0.02)
    add_gbox(bm_floor_col, -18.0, +18.0, 5.05, 5.40, -37.0, -34.0, mat_idx=0)

    # Raised Central Command Walkway (X in [-3.6, +3.6], Z in [-55.0, -34.0], Y = 5.4 m)
    add_gbox(bm_floor, -3.6, +3.6, 4.15, 5.40, -55.0, -37.0, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_floor, -2.25, +2.25, 5.40, 5.422, -55.8, -34.0, mat_idx=M_BCRIMSON)
    # Crisp dark brushed metallic edge trim bordering the crimson walkway runner
    for sx in (-2.38, +2.38):
        add_gbox(bm_floor, sx - 0.14, sx + 0.14, 5.40, 5.43, -55.8, -34.0, mat_idx=M_DARK_RIB)
    add_gbox(bm_floor_col, -3.6, +3.6, 4.15, 5.40, -55.0, -37.0, mat_idx=0)

    # Forward Admiral Command Dais (Z in [-62.5, -54.5], full width X in [-18, +18], Y = 5.4 m)
    add_gbox(bm_floor, -18.0, +18.0, 4.90, 5.40, -62.5, -54.5, mat_idx=M_CFLOOR, bevel=0.02)
    add_gbox(bm_floor_col, -18.0, +18.0, 4.90, 5.40, -62.5, -54.5, mat_idx=0)
    add_gbox(bm_floor, -3.2, +3.2, 5.40, 5.424, -60.8, -54.5, mat_idx=M_BCRIMSON)
    # Refined beveled octagonal holo-table floor dais pad at (0, 5.4, -56.5)
    add_gcyl(bm_floor, (0.0, 5.40, -56.5), (0.0, 5.46, -56.5), 2.55, 2.40, segments=24, mat_idx=M_DARK_RIB)
    add_gcyl(bm_floor, (0.0, 5.45, -56.5), (0.0, 5.472, -56.5), 2.20, 2.20, segments=24, mat_idx=M_LCYAN)
    add_gcyl(bm_floor, (0.0, 5.46, -56.5), (0.0, 5.485, -56.5), 2.12, 2.12, segments=24, mat_idx=M_CFLOOR)

    # Outer Perimeter Bridge Walkways (X in [-18, -14] & [+14, +18], Z in [-54.5, -37.0], Y = 5.4 m)
    for sx0, sx1 in ((-18.0, -14.0), (+14.0, +18.0)):
        add_gbox(bm_floor, sx0, sx1, 4.15, 5.40, -54.5, -37.0, mat_idx=M_CFLOOR, bevel=0.03)
        add_gbox(bm_floor_col, sx0, sx1, 4.15, 5.40, -54.5, -37.0, mat_idx=0)

    # Twin Recessed Crew Pit Floors (Y = 4.2 m)
    for px0, px1 in ((-14.0, -3.6), (+3.6, +14.0)):
        add_gbox(bm_floor, px0, px1, 3.80, 4.20, -54.5, -37.0, mat_idx=M_CFLOOR)
        add_gbox(bm_floor_col, px0, px1, 3.80, 4.20, -54.5, -37.0, mat_idx=0)

    # Sleek Gunmetal Chamfered Pit Parapet Walls (Y = 5.4..6.02 — Ref Top-Right! NO chunky neon tubes!)
    for sx in (-3.80, +3.80):
        add_gbox(bm_floor, sx - 0.22, sx + 0.22, 5.35, 6.02, -54.6, -36.9, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_floor, sx - 0.16, sx + 0.16, 5.96, 6.06, -54.5, -37.0, mat_idx=M_CHROME, bevel=0.02)
        add_gbox(bm_floor_col, sx - 0.22, sx + 0.22, 5.35, 6.05, -54.6, -36.9, mat_idx=0)
    for sx in (-13.80, +13.80):
        add_gbox(bm_floor, sx - 0.22, sx + 0.22, 5.35, 6.02, -54.6, -36.9, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbox(bm_floor, sx - 0.16, sx + 0.16, 5.96, 6.06, -54.5, -37.0, mat_idx=M_CHROME, bevel=0.02)
        add_gbox(bm_floor_col, sx - 0.22, sx + 0.22, 5.35, 6.05, -54.6, -36.9, mat_idx=0)

    # Safety railings along Vestibule upper openings (OPEN at stairs Z in [-33.6, -29.6]!)
    add_grailing_with_gaps(bm_floor, bm_floor_col, "Z", -4.95, 5.40, -34.0, -26.0, gaps=[(-33.8, -29.4)])
    add_grailing_with_gaps(bm_floor, bm_floor_col, "Z", +4.95, 5.40, -34.0, -26.0, gaps=[(-33.8, -29.4)])
    add_grailing_with_gaps(bm_floor, bm_floor_col, "X", -34.05, 5.40, -17.6, -5.0)
    add_grailing_with_gaps(bm_floor, bm_floor_col, "X", -34.05, 5.40, +5.0, +17.6)

    # Grounded Multi-Tiered Crew Pit Console Banks lining Left & Right Pits (Ref Top-Right — ZERO floating screens!)
    for side in (-1.0, +1.0):
        for cz in (-50.5, -45.75, -41.0):
            # Inner pit wall consoles facing outward into pit, Outer pit wall consoles facing inward!
            _add_bridge_pit_console_bank(bm_floor, bm_floor_col, screen_faces, side * 4.55, +side, cz, length_z=3.3)
            _add_bridge_pit_console_bank(bm_floor, bm_floor_col, screen_faces, side * 13.05, -side, cz, length_z=3.3)
        # Forward recessed pit bulkhead display banks (Z = -54.0, clear of pit stairs X in [7.6, 10.0])
        for fx in (side * 5.8, side * 11.8):
            add_gbox(bm_floor, fx - 1.35, fx + 1.35, 4.20, 5.65, -54.45, -53.70, mat_idx=M_DARK_RIB, bevel=0.05)
            add_gbox(bm_floor_col, fx - 1.35, fx + 1.35, 4.20, 5.65, -54.45, -53.70, mat_idx=0)
            q_fwd = [
                (fx - 1.15, 5.52, -53.68),
                (fx + 1.15, 5.52, -53.68),
                (fx + 1.15, 4.86, -53.68),
                (fx - 1.15, 4.86, -53.68),
            ]
            screen_faces.extend(add_gquad_panel(bm_floor, *q_fwd, mat_idx=M_SCREEN))

    apply_box_uv(bm_floor, scale=0.25)
    apply_face_fit_uv(bm_floor, screen_faces)
    finalize_bmesh_object("Bridge_Decks_Pits", bm_floor, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Bridge_Decks_Pits-colonly", bm_floor_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 4. Walkable Stairs: Twin Vestibule Flanking Stairs (Y=0->5.4) + 4 Crew Pit Steps (Y=4.2->5.4)
    bm_st = bmesh.new()
    bm_st_col = bmesh.new()
    add_gstair(bm_st, bm_st_col, (-15.8, 0.0, -31.6), (-5.0, 5.4, -31.6), width=4.0, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (+15.8, 0.0, -31.6), (+5.0, 5.4, -31.6), width=4.0, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (-8.8, 4.2, -52.1), (-8.8, 5.4, -54.5), width=2.4, n_steps=5, left_rail=False, right_rail=False)
    add_gstair(bm_st, bm_st_col, (-8.8, 4.2, -39.4), (-8.8, 5.4, -37.0), width=2.4, n_steps=5, left_rail=False, right_rail=False)
    add_gstair(bm_st, bm_st_col, (+8.8, 4.2, -52.1), (+8.8, 5.4, -54.5), width=2.4, n_steps=5, left_rail=False, right_rail=False)
    add_gstair(bm_st, bm_st_col, (+8.8, 4.2, -39.4), (+8.8, 5.4, -37.0), width=2.4, n_steps=5, left_rail=False, right_rail=False)

    apply_box_uv(bm_st, scale=0.45)
    finalize_bmesh_object("Bridge_Stairs", bm_st, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Bridge_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 5. Outer Bridge Hull Walls, Curved 5-Bay Panoramic Viewport Mullions & Coffered Ceiling (Y = 14.5 m)
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()
    vp_screen_faces: list[bmesh.types.BMFace] = []

    add_gwall_with_openings(
        bm_walls, bm_walls_col, "Z", -26.45, -26.0, -18.0, +18.0, 0.0, 14.5,
        openings=[(-3.2, +3.2, 5.4, 10.0), (-2.3, +2.3, 0.0, 4.2)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_portal_frame(bm_walls, "Z", -26.25, -3.2, +3.2, 5.4, 10.0, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "Z", -26.25, -2.3, +2.3, 0.0, 4.2, light_mat=M_LAMBER)

    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", -18.45, -18.0, -60.5, -26.0, 0.0, 14.5,
        openings=[(-32.1, -27.9, 0.0, 4.4)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_portal_frame(bm_walls, "X", -18.2, -32.1, -27.9, 0.0, 4.4, light_mat=M_LRED)
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", +18.0, +18.45, -60.5, -26.0, 0.0, 14.5, mat_idx=M_GUNMETAL, bevel=0.02)

    for rz in (-58.0, -52.5, -47.0, -41.5, -36.0, -29.0):
        for side in (-1.0, +1.0):
            if side < 0 and abs(rz + 29.0) < 3.5:
                continue
            x0_r = 17.15 if side > 0 else -18.05
            x1_r = 18.05 if side > 0 else -17.15
            y_base = 5.4 if rz < -34.5 else 0.0
            add_gbox(bm_walls, x0_r, x1_r, y_base, 14.2, rz - 0.45, rz + 0.45, mat_idx=M_DARK_RIB, bevel=0.06)
            add_gbeam(bm_walls, (side * 17.5, 11.2, rz), (side * 13.8, 14.2, rz), 0.78, 0.88, mat_idx=M_DARK_RIB, bevel=0.06)
        add_gbeam(bm_walls, (-14.2, 14.0, rz), (+14.2, 14.0, rz), 0.85, 0.72, mat_idx=M_DARK_RIB, bevel=0.05)

    for side in (-1.0, +1.0):
        sx0 = 17.85 if side > 0 else -18.02
        sx1 = 18.02 if side > 0 else -17.85
        add_gbox(bm_walls, sx0, sx1, 7.6, 8.2, -59.8, -34.5, mat_idx=M_CRIMSON)
        for lz in (-55.2, -49.8, -44.2, -38.8):
            add_three_bar_light_slat(bm_walls, (side * 17.82, 9.6, lz), "X", -side, slat_h=1.55)
            add_three_bar_light_slat(bm_walls, (side * 17.82, 6.5, lz), "X", -side, slat_h=1.20)
    for vx in (-11.0, +11.0):
        add_three_bar_light_slat(bm_walls, (vx, 2.5, -26.55), "Z", -1.0, slat_h=1.5)
        add_three_bar_light_slat(bm_walls, (vx, 2.5, -33.85), "Z", +1.0, slat_h=1.5)

    add_gbox(bm_walls, -18.5, +18.5, 14.35, 14.95, -62.5, -26.0, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -18.5, +18.5, 14.35, 14.95, -62.5, -26.0, mat_idx=0)
    for lz in (-56.0, -50.0, -44.0, -38.5, -30.5):
        for lx in (-8.5, 0.0, +8.5):
            add_gbox(bm_walls, lx - 2.6, lx + 2.6, 14.20, 14.36, lz - 0.55, lz + 0.55, mat_idx=M_DARK_RIB, bevel=0.03)
            add_gbox(bm_walls, lx - 2.3, lx + 2.3, 14.15, 14.23, lz - 0.36, lz + 0.36, mat_idx=M_LWHITE)

    # Curved 5-Bay Angled Panoramic Transparisteel Viewport (Z = -62.5..-60.5, Y = 6.2..13.2 m — Ref Top-Right!)
    vp_pts = [
        (-18.0, -60.5),
        (-11.8, -61.6),
        (-5.6,  -62.45),
        (+5.6,  -62.45),
        (+11.8, -61.6),
        (+18.0, -60.5),
    ]
    lean_z = 1.95

    for i in range(5):
        x0, z0 = vp_pts[i]
        x1, z1 = vp_pts[i + 1]
        # Solid grounded beveled breastwork parapet (Y = 5.4..6.35) with recessed flush instrument displays!
        d_seg = Vector((x1 - x0, z1 - z0))
        seg_len = d_seg.length
        seg_dir = d_seg.normalized()
        # Inward normal toward bridge interior (+Z side)
        in_n = Vector((-seg_dir.y, seg_dir.x))
        if in_n.y < 0:
            in_n = -in_n
        # Solid trapezoidal breastwork prism from Y=5.4..6.35
        poly_bw = [
            (x0 - in_n.x * 0.25, z0 - in_n.y * 0.25),
            (x1 - in_n.x * 0.25, z1 - in_n.y * 0.25),
            (x1 + in_n.x * 0.72, z1 + in_n.y * 0.72),
            (x0 + in_n.x * 0.72, z0 + in_n.y * 0.72),
        ]
        add_gprism_extrude(bm_walls, poly_bw, "Y", 5.40, 6.32, mat_idx=M_DARK_RIB)
        add_gprism_extrude(bm_walls_col, poly_bw, "Y", 5.40, 6.32, mat_idx=0)
        # Flush angled tactical display strip recessed cleanly on top-inner bevel of breastwork (ZERO floating!)
        t0, t1 = 0.14, 0.86
        ax0, az0 = x0 + (x1 - x0) * t0, z0 + (z1 - z0) * t0
        ax1, az1 = x0 + (x1 - x0) * t1, z0 + (z1 - z0) * t1
        q_sill = [
            (ax0 + in_n.x * 0.20, 6.34, az0 + in_n.y * 0.20),
            (ax1 + in_n.x * 0.20, 6.34, az1 + in_n.y * 0.20),
            (ax1 + in_n.x * 0.64, 6.18, az1 + in_n.y * 0.64),
            (ax0 + in_n.x * 0.64, 6.18, az0 + in_n.y * 0.64),
        ]
        vp_screen_faces.extend(add_gquad_panel(bm_walls, *q_sill, mat_idx=M_SCREEN))

        # Heavy beveled overhead canopy brow soffit (Y = 13.0..14.45)
        add_gbeam(bm_walls, (x0, 13.70, z0 + lean_z), (x1, 13.70, z1 + lean_z), 1.45, 1.55, mat_idx=M_DARK_RIB, bevel=0.08)
        # Overhead angled bridge status console embedded flush into soffit
        q_top = [
            (ax0 + in_n.x * 0.85, 13.45, az0 + lean_z + in_n.y * 0.85),
            (ax1 + in_n.x * 0.85, 13.45, az1 + lean_z + in_n.y * 0.85),
            (ax1 + in_n.x * 0.32, 13.05, az1 + lean_z + in_n.y * 0.32),
            (ax0 + in_n.x * 0.32, 13.05, az0 + lean_z + in_n.y * 0.32),
        ]
        vp_screen_faces.extend(add_gquad_panel(bm_walls, *q_top, mat_idx=M_SCREEN))

        # Crystal-clear open viewport bay (invisible -colonly containment barrier so space & bow shine 100% razor-sharp!)
        p_bl = g2b(x0, 6.30, z0)
        p_br = g2b(x1, 6.30, z1)
        p_tr = g2b(x1, 13.15, z1 + lean_z)
        p_tl = g2b(x0, 13.15, z0 + lean_z)
        vc = [bm_walls_col.verts.new(p) for p in (p_bl, p_br, p_tr, p_tl)]
        bm_walls_col.faces.new(vc)

    # Heavy Inward-Sloping Chamfered Panoramic Viewport Mullions (6 pillars framing the 5 crisp open bays!)
    for x, z in vp_pts:
        add_gbeam(bm_walls, (x, 5.4, z), (x, 14.3, z + lean_z), 0.78, 1.00, mat_idx=M_DARK_RIB, bevel=0.08)
        add_gbeam(bm_walls, (x, 6.3, z + 0.42), (x, 13.1, z + lean_z + 0.42), 0.16, 0.22, mat_idx=M_CHROME, bevel=0.02)

    add_gbox(bm_walls, -18.5, +18.5, 4.9, 5.45, -62.7, -60.3, mat_idx=M_DARK_RIB)

    apply_box_uv(bm_walls, scale=0.22)
    apply_face_fit_uv(bm_walls, vp_screen_faces)
    finalize_bmesh_object("Bridge_Walls_Viewport", bm_walls, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Bridge_Walls-colonly", bm_walls_col, material=mats["collider"], uv_scale=None, hide_render=True)

    return export_glb(ENV_DIR / "venator_bridge_command.glb")


# =============================================================================
# ZONE 3: Hyperdrive Generator & Main Reactor Hall (venator_hyperdrive_reactor.glb)
# Godot: X [28, 64], Z [-22, +22], Y [0, 20], centered on (46, 0, 0)
# =============================================================================

def build_hyperdrive_reactor(tex: VenatorTextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 3: Venator Hyperdrive Generator & Main Reactor Hall ===")
    clear_scene()
    mats = build_venator_materials(tex)
    plist = palette_list(mats)

    cx, cz = 46.0, 0.0
    oct_xz = [
        (33.5, -22.0),
        (58.5, -22.0),
        (64.0, -16.5),
        (64.0, +16.5),
        (58.5, +22.0),
        (33.5, +22.0),
        (28.0, +16.5),
        (28.0, -16.5),
    ]

    # 1. Dark Industrial Reflective Floor + Central Octagonal Pedestal (Y = 0.0) + Refined Coolant Trenches (Ref Bottom-Left!)
    bm_floor = bmesh.new()
    bm_floor_col = bmesh.new()

    add_gprism_extrude(bm_floor, oct_xz, "Y", -0.55, 0.0, mat_idx=M_HDECK)
    add_gprism_extrude(bm_floor_col, oct_xz, "Y", -0.55, 0.0, mat_idx=0)

    # Dark mirror-like recessed coolant moat surrounding the reactor base (Ref Bottom-Left!)
    add_gcyl(bm_floor, (cx, 0.0, cz), (cx, 0.016, cz), 11.4, 11.4, segments=8, mat_idx=M_PITPOOL)
    # Beveled outer armored ring curbing + grated steel walkway ring
    add_gcyl(bm_floor, (cx, 0.0, cz), (cx, 0.032, cz), 11.9, 11.6, segments=8, mat_idx=M_DARK_RIB)
    add_gcyl(bm_floor, (cx, 0.016, cz), (cx, 0.026, cz), 10.6, 10.6, segments=24, mat_idx=M_GRATE)
    add_gcyl(bm_floor, (cx, 0.022, cz), (cx, 0.030, cz), 7.8, 7.8, segments=24, mat_idx=M_PITPOOL)
    # Refined slim glowing cyan energy ring recessed around the pedestal base (radius 4.55 m — sleek, NOT chunky!)
    add_gcyl(bm_floor, (cx, 0.026, cz), (cx, 0.038, cz), 4.62, 4.62, segments=8, mat_idx=M_LCYAN)
    # Central Octagonal Armored Reactor Pedestal (radius = 4.48 m, top flush at Y = 0.045 for venator_hyperdrive_core!)
    add_gcyl(bm_floor, (cx, 0.0, cz), (cx, 0.048, cz), 4.48, 4.38, segments=8, mat_idx=M_DARK_RIB)
    add_gcyl(bm_floor, (cx, 0.042, cz), (cx, 0.052, cz), 3.92, 3.92, segments=8, mat_idx=M_HDECK)

    # 4 Radial Grated Maintenance Trenches with thin dark bevel curbs & crisp narrow cyan energy slits
    for ang_deg in (0.0, 90.0, 180.0, 270.0):
        ang = math.radians(ang_deg)
        dx, dz = math.cos(ang), math.sin(ang)
        mid_x, mid_z = cx + dx * 10.6, cz + dz * 10.6
        add_gbox_rot(bm_floor, (mid_x, 0.022, mid_z), (12.0, 0.036, 3.2), yaw_deg=ang_deg, mat_idx=M_GRATE)
        for off in (-1.68, +1.68):
            ox, oz = mid_x - dz * off, mid_z + dx * off
            add_gbox_rot(bm_floor, (ox, 0.028, oz), (12.0, 0.04, 0.22), yaw_deg=ang_deg, mat_idx=M_DARK_RIB)
            add_gbox_rot(bm_floor, (ox, 0.044, oz), (12.0, 0.018, 0.065), yaw_deg=ang_deg, mat_idx=M_LCYAN)

    apply_box_uv(bm_floor, scale=0.22)
    finalize_bmesh_object("Reactor_Floor", bm_floor, materials=plist, smooth_angle_deg=35.0, uv_scale=None)
    finalize_bmesh_object("Reactor_Floor-colonly", bm_floor_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 2. Moody Dark Industrial Octagonal Buttress Shaft, Heavy Flanged Pipe Clusters & Louvered Lightwells (Ref Bottom-Left!)
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()

    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", 28.0, 28.45, -16.5, +16.5, 0.0, 20.0,
        openings=[(-2.3, +2.3, 0.0, 4.4), (-2.2, +2.2, 5.4, 9.4)],
        mat_idx=M_DARK_RIB, bevel=0.02,
    )
    add_portal_frame(bm_walls, "X", 28.22, -2.3, +2.3, 0.0, 4.4, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "X", 28.22, -2.2, +2.2, 5.4, 9.4, light_mat=M_LCYAN)

    add_gwall_with_openings(bm_walls, bm_walls_col, "X", 63.55, 64.0, -16.5, +16.5, 0.0, 20.0, mat_idx=M_DARK_RIB, bevel=0.02)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -22.0, -21.55, 33.5, 58.5, 0.0, 20.0, mat_idx=M_DARK_RIB, bevel=0.02)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +21.55, +22.0, 33.5, 58.5, 0.0, 20.0, mat_idx=M_DARK_RIB, bevel=0.02)

    diag_segs = [
        ((28.0, -16.5), (33.5, -22.0)),
        ((58.5, -22.0), (64.0, -16.5)),
        ((64.0, +16.5), (58.5, +22.0)),
        ((33.5, +22.0), (28.0, +16.5)),
    ]
    for (x0, z0), (x1, z1) in diag_segs:
        dvec = Vector((x1 - x0, z1 - z0)).normalized()
        out_n = Vector((dvec.y, -dvec.x))
        mid = Vector(((x0 + x1) * 0.5 - cx, (z0 + z1) * 0.5 - cz))
        if out_n.dot(mid) < 0:
            out_n = -out_n
        poly = [
            (x0 - out_n.x * 0.35, z0 - out_n.y * 0.35),
            (x1 - out_n.x * 0.35, z1 - out_n.y * 0.35),
            (x1 + out_n.x * 0.35, z1 + out_n.y * 0.35),
            (x0 + out_n.x * 0.35, z0 + out_n.y * 0.35),
        ]
        add_gprism_extrude(bm_walls, poly, "Y", 0.0, 20.0, mat_idx=M_DARK_RIB)
        add_gprism_extrude(bm_walls_col, poly, "Y", 0.0, 20.0, mat_idx=0)

    # Massive Multi-Layered Vertical Chamfered Buttresses + Dense Clustered Flanged Coolant Pipes + Horizontal Girders!
    for vx, vz in oct_xz:
        in_dir = Vector((cx - vx, cz - vz)).normalized()
        bx, bz = vx + in_dir.x * 0.85, vz + in_dir.y * 0.85
        # Heavy stepped armored pier column
        add_gbox(bm_walls, bx - 0.92, bx + 0.92, 0.0, 19.6, bz - 0.92, bz + 0.92, mat_idx=M_GUNMETAL, bevel=0.14)
        add_gbox(bm_walls, bx - 0.65, bx + 0.65, 0.0, 19.6, bz - 1.15, bz + 1.15, mat_idx=M_DARK_RIB, bevel=0.08)
        # Triple clustered 24-seg vertical coolant pipes flanking each buttress!
        perp = Vector((-in_dir.y, in_dir.x))
        for p_off, rad in ((-1.45, 0.38), (-2.15, 0.24), (+1.45, 0.38), (+2.15, 0.24)):
            px = vx + in_dir.x * 1.05 + perp.x * p_off
            pz = vz + in_dir.y * 1.05 + perp.y * p_off
            add_flanged_pipe(bm_walls, (px, 0.0, pz), (px, 19.6, pz), radius=rad, flange_spacing=3.0)
        # Sweeping diagonal ceiling arch strut meeting the central suspended reactor crown!
        add_gbeam(bm_walls, (bx, 13.0, bz), (cx + (-in_dir.x) * 6.5, 19.2, cz + (-in_dir.y) * 6.5), 1.15, 1.35, mat_idx=M_DARK_RIB, bevel=0.08)

    # Heavy Horizontal Architectural Wall Girder Bands (Y = 5.4, 10.6, 15.6 m) breaking up wall height dramatically!
    for gy in (10.6, 15.6):
        add_gbox(bm_walls, 33.0, 59.0, gy - 0.45, gy + 0.45, -21.65, -20.55, mat_idx=M_GUNMETAL, bevel=0.06)
        add_gbox(bm_walls, 33.0, 59.0, gy - 0.45, gy + 0.45, +20.55, +21.65, mat_idx=M_GUNMETAL, bevel=0.06)
        add_gbox(bm_walls, 62.55, 63.65, gy - 0.45, gy + 0.45, -16.8, +16.8, mat_idx=M_GUNMETAL, bevel=0.06)
        add_gbox(bm_walls, 28.35, 29.45, gy - 0.45, gy + 0.45, -16.8, +16.8, mat_idx=M_GUNMETAL, bevel=0.06)

    # Extra Mid-Wall Vertical Structural Ribs & Pipe Risers (Ref Bottom-Left industrial density!)
    for rx in (39.5, 46.0, 52.5):
        for rz, sgn in ((-21.1, +1.0), (+21.1, -1.0)):
            add_gbox(bm_walls, rx - 0.55, rx + 0.55, 0.0, 19.6, rz - 0.48, rz + 0.48, mat_idx=M_GUNMETAL, bevel=0.06)
            add_flanged_pipe(bm_walls, (rx + 0.95, 0.0, rz + sgn * 0.2), (rx + 0.95, 19.6, rz + sgn * 0.2), radius=0.34, flange_spacing=2.8)
    for rz in (-9.5, 0.0, +9.5):
        add_gbox(bm_walls, 62.6, 63.6, 0.0, 19.6, rz - 0.55, rz + 0.55, mat_idx=M_GUNMETAL, bevel=0.06)
        if abs(rz) > 1.0:
            add_flanged_pipe(bm_walls, (62.35, 0.0, rz + 1.0), (62.35, 19.6, rz + 1.0), radius=0.34, flange_spacing=2.8)
            add_gbox(bm_walls, 28.4, 29.4, 0.0, 19.6, rz - 0.55, rz + 0.55, mat_idx=M_GUNMETAL, bevel=0.06)

    # Deeply Recessed Louvered Upper Industrial Light Bays (Y = 11.4..15.0 & Y = 16.4..19.0 — NO flat office windows!)
    for lx, lz, n_ax in (
        (63.25, -5.0, "X"), (63.25, +5.0, "X"),
        (42.8, -21.25, "Z"), (49.2, -21.25, "Z"),
        (42.8, +21.25, "Z"), (49.2, +21.25, "Z"),
    ):
        if n_ax == "X":
            add_gbox(bm_walls, lx - 0.20, lx + 0.20, 11.4, 14.8, lz - 1.5, lz + 1.5, mat_idx=M_DARK_RIB, bevel=0.04)
            for ly in (12.0, 13.1, 14.2):
                add_gbox(bm_walls, lx - 0.28, lx + 0.10, ly - 0.22, ly + 0.22, lz - 1.15, lz + 1.15, mat_idx=M_LWHITE)
            for lbar in (12.55, 13.65):
                add_gbox(bm_walls, lx - 0.34, lx + 0.12, lbar - 0.14, lbar + 0.14, lz - 1.45, lz + 1.45, mat_idx=M_DARK_RIB, bevel=0.02)
        else:
            add_gbox(bm_walls, lx - 1.6, lx + 1.6, 11.4, 14.8, lz - 0.20, lz + 0.20, mat_idx=M_DARK_RIB, bevel=0.04)
            for ly in (12.0, 13.1, 14.2):
                add_gbox(bm_walls, lx - 1.25, lx + 1.25, ly - 0.22, ly + 0.22, lz - 0.28, lz + 0.28, mat_idx=M_LWHITE)
            for lbar in (12.55, 13.65):
                add_gbox(bm_walls, lx - 1.55, lx + 1.55, lbar - 0.14, lbar + 0.14, lz - 0.34, lz + 0.34, mat_idx=M_DARK_RIB, bevel=0.02)

    # Lower Wall Crimson Accent Band & 3-Bar Light Slats
    for lz in (-21.48, +21.48):
        add_gbox(bm_walls, 34.0, 58.0, 7.6, 8.15, lz - 0.08, lz + 0.08, mat_idx=M_CRIMSON)
    add_gbox(bm_walls, 63.42, 63.58, 7.6, 8.15, -16.0, +16.0, mat_idx=M_CRIMSON)
    for lz in (-13.0, -4.5, +4.5, +13.0):
        add_three_bar_light_slat(bm_walls, (63.42, 2.5, lz), "X", -1.0, slat_h=1.45)
    for lx in (36.5, 42.8, 49.2, 55.5):
        add_three_bar_light_slat(bm_walls, (lx, 2.5, -21.42), "Z", +1.0, slat_h=1.45)
        add_three_bar_light_slat(bm_walls, (lx, 2.5, +21.42), "Z", -1.0, slat_h=1.45)

    # Vaulted Ceiling + Multi-Tiered Suspended Upper Reactor Containment Crown & Recessed Skylight Wells (Ref Bottom-Left!)
    add_gprism_extrude(bm_walls, oct_xz, "Y", 19.6, 20.4, mat_idx=M_DARK_RIB)
    add_gprism_extrude(bm_walls_col, oct_xz, "Y", 19.6, 20.4, mat_idx=0)
    add_gcyl(bm_walls, (cx, 17.6, cz), (cx, 19.6, cz), 7.8, 8.6, segments=8, mat_idx=M_DARK_RIB)
    add_gcyl(bm_walls, (cx, 15.8, cz), (cx, 17.6, cz), 6.2, 7.5, segments=8, mat_idx=M_GUNMETAL)
    add_gcyl(bm_walls, (cx, 15.4, cz), (cx, 15.8, cz), 5.6, 6.2, segments=24, mat_idx=M_LCYAN)
    for k in range(8):
        ang = math.radians(k * 45.0 + 22.5)
        lx = cx + math.cos(ang) * 11.6
        lz = cz + math.sin(ang) * 11.6
        add_gbox_rot(bm_walls, (lx, 19.52, lz), (4.6, 0.30, 2.8), yaw_deg=math.degrees(ang), mat_idx=M_DARK_RIB, bevel=0.04)
        add_gbox_rot(bm_walls, (lx, 19.38, lz), (3.8, 0.14, 2.1), yaw_deg=math.degrees(ang), mat_idx=M_LWHITE)

    apply_box_uv(bm_walls, scale=0.20)
    finalize_bmesh_object("Reactor_Walls_Shaft", bm_walls, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Reactor_Walls-colonly", bm_walls_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 3. Wrap-Around Upper Maintenance Gallery (Y = 5.4 m) + 4 Radial Catwalk Bridges + Central Mid-Ring!
    bm_cat = bmesh.new()
    bm_cat_col = bmesh.new()

    for x0, x1, z0, z1 in (
        (32.2, 59.8, -21.6, -17.8),
        (32.2, 59.8, +17.8, +21.6),
        (28.4, 32.2, -17.8, +17.8),
        (59.8, 63.6, -17.8, +17.8),
    ):
        add_gbox(bm_cat, x0, x1, 5.05, 5.40, z0, z1, mat_idx=M_GRATE, bevel=0.03)
        add_gbox(bm_cat_col, x0, x1, 5.05, 5.40, z0, z1, mat_idx=0)
    # Armored fascia apron skirting along gallery inner edge
    add_gbox(bm_cat, 32.2, 59.8, 4.78, 5.38, -18.05, -17.75, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat, 32.2, 59.8, 4.78, 5.38, +17.75, +18.05, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat, 31.95, 32.25, 4.78, 5.38, -17.8, +17.8, mat_idx=M_DARK_RIB, bevel=0.03)
    add_gbox(bm_cat, 59.75, 60.05, 4.78, 5.38, -17.8, +17.8, mat_idx=M_DARK_RIB, bevel=0.03)

    for poly in (
        [(28.4, -16.2), (33.8, -21.6), (33.8, -17.8), (32.2, -16.2)],
        [(58.2, -21.6), (63.6, -16.2), (59.8, -16.2), (58.2, -17.8)],
        [(63.6, +16.2), (58.2, +21.6), (58.2, +17.8), (59.8, +16.2)],
        [(33.8, +21.6), (28.4, +16.2), (32.2, +16.2), (33.8, +17.8)],
    ):
        add_gprism_extrude(bm_cat, poly, "Y", 5.05, 5.40, mat_idx=M_GRATE)
        add_gprism_extrude(bm_cat_col, poly, "Y", 5.05, 5.40, mat_idx=0)

    # 4 Radial Grated Catwalk Bridges
    for x0, x1, z0, z1 in (
        (32.2, 40.2, -1.6, +1.6),
        (51.8, 59.8, -1.6, +1.6),
        (44.4, 47.6, -17.8, -5.8),
        (44.4, 47.6, +5.8, +17.8),
    ):
        add_gbox(bm_cat, x0, x1, 5.05, 5.40, z0, z1, mat_idx=M_GRATE, bevel=0.03)
        add_gbox(bm_cat_col, x0, x1, 5.05, 5.40, z0, z1, mat_idx=0)
        add_gbox(bm_cat, x0, x1, 4.65, 5.08, z0 + 0.08, z0 + 0.30, mat_idx=M_DARK_RIB, bevel=0.02)
        add_gbox(bm_cat, x0, x1, 4.65, 5.08, z1 - 0.30, z1 - 0.08, mat_idx=M_DARK_RIB, bevel=0.02)

    # Central Reactor Mid-Ring Annular Walkway (Y = 5.4 m, r_in = 4.2, r_out = 6.45) + Armored Underside Skirt!
    n_ring = 16
    r_in, r_out = 4.2, 6.45
    for k in range(n_ring):
        a0 = math.tau * k / n_ring
        a1 = math.tau * (k + 1) / n_ring
        poly_seg = [
            (cx + math.cos(a0) * r_in, cz + math.sin(a0) * r_in),
            (cx + math.cos(a0) * r_out, cz + math.sin(a0) * r_out),
            (cx + math.cos(a1) * r_out, cz + math.sin(a1) * r_out),
            (cx + math.cos(a1) * r_in, cz + math.sin(a1) * r_in),
        ]
        add_gprism_extrude(bm_cat, poly_seg, "Y", 5.05, 5.40, mat_idx=M_GRATE)
        add_gprism_extrude(bm_cat_col, poly_seg, "Y", 5.05, 5.40, mat_idx=0)
        # Heavy dark structural fascia ring around outer perimeter of central mid-ring
        add_gbeam(
            bm_cat,
            (cx + math.cos(a0) * r_out, 4.86, cz + math.sin(a0) * r_out),
            (cx + math.cos(a1) * r_out, 4.86, cz + math.sin(a1) * r_out),
            0.28,
            0.52,
            mat_idx=M_DARK_RIB,
            bevel=0.03,
        )
        p_i0 = (cx + math.cos(a0) * (r_in + 0.08), 5.40, cz + math.sin(a0) * (r_in + 0.08))
        p_i1 = (cx + math.cos(a1) * (r_in + 0.08), 5.40, cz + math.sin(a1) * (r_in + 0.08))
        add_grailing(bm_cat, bm_cat_col, p_i0, p_i1, height=1.05, post_spacing=2.2)
        mid_deg = math.degrees(0.5 * (a0 + a1)) % 360.0
        if all(min(abs(mid_deg - card), 360.0 - abs(mid_deg - card)) > 16.0 for card in (0.0, 90.0, 180.0, 270.0)):
            p_o0 = (cx + math.cos(a0) * (r_out - 0.08), 5.40, cz + math.sin(a0) * (r_out - 0.08))
            p_o1 = (cx + math.cos(a1) * (r_out - 0.08), 5.40, cz + math.sin(a1) * (r_out - 0.08))
            add_grailing(bm_cat, bm_cat_col, p_o0, p_o1, height=1.05, post_spacing=2.2)

    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", -17.75, 5.40, 32.2, 59.8, gaps=[(44.3, 47.7)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", +17.75, 5.40, 32.2, 59.8, gaps=[(44.3, 47.7)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 32.25, 5.40, -17.8, +17.8, gaps=[(-1.7, +1.7)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 59.75, 5.40, -17.8, +17.8, gaps=[(-1.7, +1.7)])

    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", -1.55, 5.40, 32.25, 39.8)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", +1.55, 5.40, 32.25, 39.8)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", -1.55, 5.40, 52.2, 59.75)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "X", +1.55, 5.40, 52.2, 59.75)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 47.55, 5.40, -17.75, -6.2)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 44.45, 5.40, -17.75, -6.2, gaps=[(-17.8, -13.9)])
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 47.55, 5.40, +6.2, +17.75)
    add_grailing_with_gaps(bm_cat, bm_cat_col, "Z", 44.45, 5.40, +6.2, +17.75, gaps=[(+13.9, +17.8)])

    for sx in (36.5, 46.0, 55.5):
        for sz, sdir in ((-21.4, +1.0), (+21.4, -1.0)):
            add_gbeam(bm_cat, (sx, 2.0, sz), (sx, 5.05, sz + sdir * 3.4), 0.34, 0.38, mat_idx=M_DARK_RIB, bevel=0.03)
    for sz in (-10.0, +10.0):
        for sx, sdir in ((28.6, +1.0), (63.4, -1.0)):
            add_gbeam(bm_cat, (sx, 2.0, sz), (sx + sdir * 3.4, 5.05, sz), 0.34, 0.38, mat_idx=M_DARK_RIB, bevel=0.03)

    apply_box_uv(bm_cat, scale=0.45)
    finalize_bmesh_object("Reactor_Catwalks", bm_cat, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Reactor_Catwalks-colonly", bm_cat_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 4. 2 Wide Walkable Stairs (North & South, West-to-East X=33.6->44.4, Y=0.0->5.4, slope=26.56 deg!)
    bm_st = bmesh.new()
    bm_st_col = bmesh.new()
    add_gstair(bm_st, bm_st_col, (33.6, 0.0, -15.8), (44.4, 5.4, -15.8), width=3.6, n_steps=20, left_rail=True, right_rail=True)
    add_gstair(bm_st, bm_st_col, (33.6, 0.0, +15.8), (44.4, 5.4, +15.8), width=3.6, n_steps=20, left_rail=True, right_rail=True)
    apply_box_uv(bm_st, scale=0.45)
    finalize_bmesh_object("Reactor_Stairs", bm_st, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Reactor_Stairs_ramp-colonly", bm_st_col, material=mats["collider"], uv_scale=None, hide_render=True)

    return export_glb(ENV_DIR / "venator_hyperdrive_reactor.glb")


# =============================================================================
# ZONE 4: Angled Gunmetal Corridors, Medbay, Detention Block & Aux Power
# (venator_corridors_medbay.glb)
# =============================================================================

def _add_trapezoidal_corridor_rib(
    bm_vis: bmesh.types.BMesh,
    axis: str,
    pos_along: float,
    c_perp: float,
    half_w: float,
    ceil_y: float,
    with_lights: bool = True,
    skip_neg: bool = False,
    skip_pos: bool = False,
) -> None:
    """
    Signature Venator angled trapezoidal corridor hull rib (EXACT Ref Bottom-Right!):
      - Continuous angled trapezoidal bulkhead chamfer + bold protruding hull rib.
      - Iconic 3-bar parallel recessed glowing white light slats mounted cleanly ON the rib face!
    """
    for side in (-1.0, +1.0):
        if side < 0 and skip_neg:
            continue
        if side > 0 and skip_pos:
            continue
        p_bot = c_perp + side * (half_w - 0.14)
        p_mid = c_perp + side * (half_w - 0.08)
        p_top = c_perp + side * (half_w - 0.78)
        if axis == "Z":
            pb = (p_bot, 0.0, pos_along)
            pm = (p_mid, 2.20, pos_along)
            pt = (p_top, ceil_y - 0.05, pos_along)
            add_gbeam(bm_vis, pb, pm, 0.42, 0.56, mat_idx=M_DARK_RIB, bevel=0.05)
            add_gbeam(bm_vis, pm, pt, 0.42, 0.56, mat_idx=M_DARK_RIB, bevel=0.05)
            if with_lights:
                # 3 distinct crisp parallel white light slats facing inward (-side X), spaced along Z!
                add_angled_three_bar_rib_lights(bm_vis, pb, pm, (-side, 0.0, 0.0), (0.0, 0.0, 1.0), bar_len=1.50)
                add_angled_three_bar_rib_lights(bm_vis, pm, pt, (-side, -0.25, 0.0), (0.0, 0.0, 1.0), bar_len=1.65)
        else:
            pb = (pos_along, 0.0, p_bot)
            pm = (pos_along, 2.20, p_mid)
            pt = (pos_along, ceil_y - 0.05, p_top)
            add_gbeam(bm_vis, pb, pm, 0.42, 0.56, mat_idx=M_DARK_RIB, bevel=0.05)
            add_gbeam(bm_vis, pm, pt, 0.42, 0.56, mat_idx=M_DARK_RIB, bevel=0.05)
            if with_lights:
                add_angled_three_bar_rib_lights(bm_vis, pb, pm, (0.0, 0.0, -side), (1.0, 0.0, 0.0), bar_len=1.50)
                add_angled_three_bar_rib_lights(bm_vis, pm, pt, (0.0, -0.25, -side), (1.0, 0.0, 0.0), bar_len=1.65)

    if axis == "Z":
        add_gbeam(bm_vis, (c_perp - (half_w - 0.76), ceil_y - 0.14, pos_along), (c_perp + (half_w - 0.76), ceil_y - 0.14, pos_along), 0.42, 0.36, mat_idx=M_DARK_RIB, bevel=0.04)
    else:
        add_gbeam(bm_vis, (pos_along, ceil_y - 0.14, c_perp - (half_w - 0.76)), (pos_along, ceil_y - 0.14, c_perp + (half_w - 0.76)), 0.42, 0.36, mat_idx=M_DARK_RIB, bevel=0.04)


def _add_trapezoidal_upper_wall_slant(
    bm_vis: bmesh.types.BMesh,
    axis: str,
    u0: float,
    u1: float,
    c_perp: float,
    half_w: float,
    ceil_y: float,
    side: float,
) -> None:
    """Continuous sloped dark gunmetal upper corridor bulkhead shell (Ref Bottom-Right trapezoidal silhouette!)."""
    if abs(u1 - u0) < 0.2:
        return
    p_mid_in = c_perp + side * (half_w - 0.02)
    p_mid_out = c_perp + side * (half_w + 0.38)
    p_top_in = c_perp + side * (half_w - 0.70)
    p_top_out = c_perp + side * (half_w + 0.38)
    poly = [(p_mid_in, 2.20), (p_mid_out, 2.20), (p_top_out, ceil_y), (p_top_in, ceil_y)]
    if side < 0:
        poly = list(reversed(poly))
    add_gprism_extrude(bm_vis, poly, axis, u0, u1, mat_idx=M_GUNMETAL)


def build_corridors_medbay(tex: VenatorTextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 4: Angled Corridors, Clone Medbay, Detention Block & Aux Power ===")
    clear_scene()
    mats = build_venator_materials(tex)
    plist = palette_list(mats)

    bm_floor = bmesh.new()
    bm_floor_col = bmesh.new()

    for x0, x1, z0, z1, m_idx in (
        (-49.0, -44.0, -32.5, +20.0, M_CFLOOR),
        (-44.0, -18.0, -32.5, -27.5, M_CFLOOR),
        (-44.0, -28.0, -2.5,  +2.5,  M_CFLOOR),
        (-44.0, -28.0, -14.5, -9.5,  M_CFLOOR),
        (-62.0, -49.0, -18.0, -2.0,  M_CFLOOR),
        (-62.0, -49.0, +4.0,  +20.0, M_CFLOOR),
        (-36.5, -32.5, +2.5,  +8.0,  M_GRATE),
        (-44.0, -42.0, +12.0, +16.0, M_GRATE),
        (-42.0, -29.0, +8.0,  +22.0, M_GRATE),
    ):
        add_gbox(bm_floor, x0, x1, -0.55, 0.0, z0, z1, mat_idx=m_idx)
        add_gbox(bm_floor_col, x0, x1, -0.55, 0.0, z0, z1, mat_idx=0)

    # Top Landing Pad of West Upper Overlook Stairwell (Y = 5.4 m)
    add_gbox(bm_floor, -29.8, -28.0, 5.05, 5.40, -14.5, -9.5, mat_idx=M_GRATE, bevel=0.03)
    add_gbox(bm_floor_col, -29.8, -28.0, 5.05, 5.40, -14.5, -9.5, mat_idx=0)
    add_gbox(bm_floor, -28.45, -28.0, 0.0, 5.05, -14.5, -9.5, mat_idx=M_GUNMETAL)
    add_gbox(bm_floor_col, -28.45, -28.0, 0.0, 5.05, -14.5, -9.5, mat_idx=0)

    # 3 Beveled Bacta Pod Floor Alcoves in Clone Medbay (X = -59.0, Z = -14.0, -10.0, -6.0)
    for bz in (-14.0, -10.0, -6.0):
        add_gcyl(bm_floor, (-59.0, 0.0, bz), (-59.0, 0.14, bz), 1.48, 1.38, segments=24, mat_idx=M_DARK_RIB)
        add_gcyl(bm_floor, (-59.0, 0.13, bz), (-59.0, 0.16, bz), 1.32, 1.32, segments=24, mat_idx=M_LCYAN)
        add_gcyl(bm_floor, (-59.0, 0.14, bz), (-59.0, 0.17, bz), 1.18, 1.18, segments=24, mat_idx=M_MEDWHITE)
        add_gcyl(bm_floor, (-59.0, 4.45, bz), (-59.0, 5.15, bz), 1.35, 1.50, segments=24, mat_idx=M_MEDWHITE)
        add_gcyl(bm_floor, (-59.0, 4.40, bz), (-59.0, 4.48, bz), 1.24, 1.24, segments=24, mat_idx=M_LCYAN)

    add_gbox(bm_floor, -61.5, -49.3, 0.0, 0.012, -17.6, -17.35, mat_idx=M_LCYAN)
    add_gbox(bm_floor, -61.5, -49.3, 0.0, 0.012, -2.65, -2.4, mat_idx=M_LCYAN)
    for az in (10.5, 19.5):
        add_gbox(bm_floor, -41.0, -30.0, 0.0, 0.015, az - 0.08, az + 0.08, mat_idx=M_LAMBER)
    add_gbox(bm_floor, -34.6, -34.4, 0.0, 0.015, +3.0, +19.5, mat_idx=M_LAMBER)

    apply_box_uv(bm_floor, scale=0.30)
    finalize_bmesh_object("Corridors_Floors", bm_floor, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Corridors_Floors-colonly", bm_floor_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 2. Internal Walkable Descending Stair from Hangar West Upper Portal (Y = 5.4 -> Y = 0.0)
    bm_st = bmesh.new()
    bm_st_col = bmesh.new()
    add_gstair(bm_st, bm_st_col, (-40.6, 0.0, -12.0), (-29.8, 5.4, -12.0), width=4.2, n_steps=20, left_rail=True, right_rail=True)
    apply_box_uv(bm_st, scale=0.45)
    finalize_bmesh_object("Corridors_WestStair", bm_st, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Corridors_WestStair_ramp-colonly", bm_st_col, material=mats["collider"], uv_scale=None, hide_render=True)

    # 3. Bulkhead Walls, Trapezoidal Angled Corridor Panels, Medbay, Detention Block & Aux Power!
    bm_walls = bmesh.new()
    bm_walls_col = bmesh.new()
    screen_faces: list[bmesh.types.BMFace] = []

    # --- A. Main West Corridor Spine (X in [-49.0, -44.0], Z in [-32.5, +20.0], ceiling Y = 4.8 m) ---
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", -49.45, -49.0, -32.5, +20.0, 0.0, 4.8,
        openings=[(-12.2, -7.8, 0.0, 4.0), (+9.8, +14.2, 0.0, 4.0)],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", -44.0, -43.55, -32.5, +20.0, 0.0, 4.8,
        openings=[
            (-32.5, -27.5, 0.0, 4.8),
            (-14.5, -9.5,  0.0, 4.8),
            (-2.5,  +2.5,  0.0, 4.8),
            (+12.0, +16.0, 0.0, 4.2),
        ],
        mat_idx=M_GUNMETAL, bevel=0.02,
    )
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -32.95, -32.5, -49.45, -43.55, 0.0, 4.8, mat_idx=M_GUNMETAL)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +20.0, +20.45, -49.45, -43.55, 0.0, 4.8, mat_idx=M_GUNMETAL)
    add_gbox(bm_walls, -49.45, -43.55, 4.80, 5.35, -32.95, +20.45, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -49.45, -43.55, 4.80, 5.35, -32.95, +20.45, mat_idx=0)

    # Continuous Sloped Trapezoidal Upper Wall Bulkheads along unobstructed West Spine bays (Ref Bottom-Right!)
    for z0_s, z1_s in ((-32.4, -12.6), (-7.4, +9.4), (+14.6, +19.9)):
        _add_trapezoidal_upper_wall_slant(bm_walls, "Z", z0_s, z1_s, -46.5, 2.5, 4.8, -1.0)
        # Flush horizontal Republic Crimson naval accent band framed by thin dark trim rails!
        add_gbox(bm_walls, -49.02, -48.90, 1.92, 2.38, z0_s, z1_s, mat_idx=M_CRIMSON)
        add_gbox(bm_walls, -49.02, -48.86, 1.84, 1.94, z0_s, z1_s, mat_idx=M_DARK_RIB)
        add_gbox(bm_walls, -49.02, -48.86, 2.36, 2.46, z0_s, z1_s, mat_idx=M_DARK_RIB)
    for z0_s, z1_s in ((-27.2, -14.8), (-9.2, -2.8), (+2.8, +11.6), (+16.4, +19.9)):
        _add_trapezoidal_upper_wall_slant(bm_walls, "Z", z0_s, z1_s, -46.5, 2.5, 4.8, +1.0)
        add_gbox(bm_walls, -44.10, -43.98, 1.92, 2.38, z0_s, z1_s, mat_idx=M_CRIMSON)
        add_gbox(bm_walls, -44.14, -43.98, 1.84, 1.94, z0_s, z1_s, mat_idx=M_DARK_RIB)
        add_gbox(bm_walls, -44.14, -43.98, 2.36, 2.46, z0_s, z1_s, mat_idx=M_DARK_RIB)

    # Iconic Glowing Crimson Laser-Barred Detention Alcove Bays right along the West Spine at Z in [-5.8, +6.6] (EXACT Ref Bottom-Right!)
    for d_z0, d_z1 in ((-5.4, -1.8), (+2.0, +6.2)):
        add_gbox(bm_walls, -49.35, -48.88, 0.0, 0.18, d_z0, d_z1, mat_idx=M_DARK_RIB, bevel=0.02)
        add_gbox(bm_walls, -49.35, -48.88, 3.35, 3.65, d_z0, d_z1, mat_idx=M_DARK_RIB, bevel=0.02)
        add_gbox(bm_walls, -49.30, -48.98, 0.18, 3.35, d_z0, d_z1, mat_idx=M_CONDUIT)
        for k in range(5):
            bz = d_z0 + 0.35 + (d_z1 - d_z0 - 0.70) * (k / 4.0)
            add_gcyl(bm_walls, (-48.92, 0.18, bz), (-48.92, 3.35, bz), 0.042, 0.042, segments=16, mat_idx=M_LRED)

    # Signature Trapezoidal Corridor Ribs with Crisp 3-Bar Light Slats!
    for rz in range(-28, +20, 4):
        skip_w = (-13.0 < rz < -7.0) or (9.0 < rz < 15.0)
        skip_e = (rz < -26.8) or (-15.2 < rz < -8.8) or (-3.2 < rz < 3.2) or (11.2 < rz < 16.8)
        _add_trapezoidal_corridor_rib(bm_walls, "Z", float(rz), -46.5, 2.5, 4.8, with_lights=True, skip_neg=skip_w, skip_pos=skip_e)

    # Twin-Track Overhead Segmented Fluorescent Ceiling Light Strips + Central Dark Spine Conduit (Ref Bottom-Right!)
    for lz in range(-30, +19, 3):
        add_gbox(bm_walls, -47.55, -46.85, 4.72, 4.81, lz - 0.95, lz + 0.95, mat_idx=M_LWHITE)
        add_gbox(bm_walls, -46.15, -45.45, 4.72, 4.81, lz - 0.95, lz + 0.95, mat_idx=M_LWHITE)
    add_gbox(bm_walls, -46.72, -46.28, 4.66, 4.82, -32.2, +19.8, mat_idx=M_DARK_RIB, bevel=0.02)

    # Armored Republic Blast-Door Terminus Detail at South End of Spine (Z = +20.0, NO bare flat end wall!)
    add_gbox(bm_walls, -48.6, -44.4, 0.0, 4.0, +19.65, +20.02, mat_idx=M_DARK_RIB, bevel=0.06)
    add_gbox(bm_walls, -48.0, -45.0, 0.2, 3.5, +19.58, +19.72, mat_idx=M_GUNMETAL, bevel=0.04)
    add_gbox(bm_walls, -48.0, -45.0, 1.92, 2.38, +19.54, +19.62, mat_idx=M_CRIMSON)
    add_gbox(bm_walls, -46.55, -46.45, 0.2, 3.5, +19.52, +19.65, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls, -47.3, -45.7, 3.68, 3.84, +19.52, +19.66, mat_idx=M_LRED)

    # Portal Frames along Spine junctions! (Red indicator bar above Medbay lintel matching Ref Bottom-Right!)
    add_portal_frame(bm_walls, "X", -49.2, -12.2, -7.8, 0.0, 4.0, light_mat=M_LCYAN)
    add_portal_frame(bm_walls, "X", -49.2, +9.8, +14.2, 0.0, 4.0, light_mat=M_LRED)
    add_portal_frame(bm_walls, "X", -43.8, +12.0, +16.0, 0.0, 4.2, light_mat=M_LAMBER)

    # --- B. North-West Loop Corridor (X in [-44.0, -18.0], Z in [-32.5, -27.5], ceiling Y = 4.8 m) ---
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -32.95, -32.5, -44.0, -18.0, 0.0, 4.8, mat_idx=M_GUNMETAL)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -27.5, -27.05, -44.0, -18.0, 0.0, 4.8, mat_idx=M_GUNMETAL)
    add_gbox(bm_walls, -44.0, -18.0, 4.80, 5.35, -32.95, -27.05, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -44.0, -18.0, 4.80, 5.35, -32.95, -27.05, mat_idx=0)
    _add_trapezoidal_upper_wall_slant(bm_walls, "X", -43.8, -18.2, -30.0, 2.5, 4.8, -1.0)
    _add_trapezoidal_upper_wall_slant(bm_walls, "X", -43.8, -18.2, -30.0, 2.5, 4.8, +1.0)
    for rx in range(-42, -19, 4):
        _add_trapezoidal_corridor_rib(bm_walls, "X", float(rx), -30.0, 2.5, 4.8, with_lights=True)
    for lx in range(-42, -19, 3):
        add_gbox(bm_walls, lx - 0.95, lx + 0.95, 4.72, 4.81, -31.05, -30.35, mat_idx=M_LWHITE)
        add_gbox(bm_walls, lx - 0.95, lx + 0.95, 4.72, 4.81, -29.65, -28.95, mat_idx=M_LWHITE)
    add_gbox(bm_walls, -43.8, -18.4, 1.92, 2.38, -32.52, -32.40, mat_idx=M_CRIMSON)
    add_gbox(bm_walls, -43.8, -18.4, 1.92, 2.38, -27.60, -27.48, mat_idx=M_CRIMSON)

    # --- C. Hangar West Lower Entry Corridor (X in [-44.0, -28.0], Z in [-2.5, +2.5], ceiling Y = 4.8 m) ---
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -2.95, -2.5, -44.0, -28.0, 0.0, 4.8, mat_idx=M_GUNMETAL)
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "Z", +2.5, +2.95, -44.0, -28.0, 0.0, 4.8,
        openings=[(-36.5, -32.5, 0.0, 4.2)],
        mat_idx=M_GUNMETAL,
    )
    add_portal_frame(bm_walls, "Z", +2.72, -36.5, -32.5, 0.0, 4.2, light_mat=M_LAMBER)
    add_gbox(bm_walls, -44.0, -28.0, 4.80, 5.35, -2.95, +2.95, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -44.0, -28.0, 4.80, 5.35, -2.95, +2.95, mat_idx=0)
    _add_trapezoidal_upper_wall_slant(bm_walls, "X", -43.8, -28.2, 0.0, 2.5, 4.8, -1.0)
    _add_trapezoidal_upper_wall_slant(bm_walls, "X", -43.8, -36.8, 0.0, 2.5, 4.8, +1.0)
    _add_trapezoidal_upper_wall_slant(bm_walls, "X", -32.2, -28.2, 0.0, 2.5, 4.8, +1.0)
    for rx in (-42, -38, -34, -30):
        skip_s = (-37.2 < rx < -31.8)
        _add_trapezoidal_corridor_rib(bm_walls, "X", float(rx), 0.0, 2.5, 4.8, with_lights=True, skip_pos=skip_s)
    for lx in range(-42, -28, 3):
        add_gbox(bm_walls, lx - 0.95, lx + 0.95, 4.72, 4.81, -1.05, -0.35, mat_idx=M_LWHITE)
        add_gbox(bm_walls, lx - 0.95, lx + 0.95, 4.72, 4.81, +0.35, +1.05, mat_idx=M_LWHITE)
    add_gbox(bm_walls, -43.8, -28.4, 1.92, 2.38, -2.52, -2.40, mat_idx=M_CRIMSON)
    add_gbox(bm_walls, -43.8, -36.8, 1.92, 2.38, +2.40, +2.52, mat_idx=M_CRIMSON)
    add_gbox(bm_walls, -32.2, -28.4, 1.92, 2.38, +2.40, +2.52, mat_idx=M_CRIMSON)

    # --- D. West Upper Overlook Descending Stairwell Chamber (X in [-44.0, -28.0], Z in [-14.5, -9.5], ceiling Y = 9.8 m) ---
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -14.95, -14.5, -44.0, -28.0, 0.0, 9.8, mat_idx=M_GUNMETAL)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -9.5, -9.05, -44.0, -28.0, 0.0, 9.8, mat_idx=M_GUNMETAL)
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -44.0, -43.55, -14.5, -9.5, 4.8, 9.8, mat_idx=M_GUNMETAL)
    add_gbox(bm_walls, -44.0, -28.0, 9.80, 10.35, -14.95, -9.05, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -44.0, -28.0, 9.80, 10.35, -14.95, -9.05, mat_idx=0)
    for rx in (-41.0, -37.0, -33.0, -29.5):
        add_gbox(bm_walls, rx - 0.25, rx + 0.25, 0.0, 9.8, -14.52, -14.18, mat_idx=M_DARK_RIB, bevel=0.03)
        add_gbox(bm_walls, rx - 0.25, rx + 0.25, 0.0, 9.8, -9.82, -9.48, mat_idx=M_DARK_RIB, bevel=0.03)
        add_gbox(bm_walls, rx - 0.9, rx + 0.9, 9.72, 9.81, -12.6, -11.4, mat_idx=M_LWHITE)

    # --- E. Clone Medbay (X in [-62.0, -49.0], Z in [-18.0, -2.0], ceiling Y = 5.2 m) ---
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -62.55, -62.0, -18.0, -2.0, 0.0, 5.2, mat_idx=M_MEDWHITE)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -18.55, -18.0, -62.55, -49.0, 0.0, 5.2, mat_idx=M_MEDWHITE)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", -2.0, -1.45, -62.55, -49.0, 0.0, 5.2, mat_idx=M_MEDWHITE)
    add_gwall_with_openings(
        bm_walls, None, "X", -49.56, -49.42, -18.0, -2.0, 0.0, 5.2,
        openings=[(-12.2, -7.8, 0.0, 4.0)],
        mat_idx=M_MEDWHITE,
    )
    add_gbox(bm_walls, -62.55, -49.0, 5.20, 5.75, -18.55, -1.45, mat_idx=M_MEDWHITE)
    add_gbox(bm_walls_col, -62.55, -49.0, 5.20, 5.75, -18.55, -1.45, mat_idx=0)
    for mx in (-58.5, -54.0, -50.2):
        add_gbox(bm_walls, mx - 1.4, mx + 1.4, 5.10, 5.22, -15.5, -4.5, mat_idx=M_DARK_RIB, bevel=0.02)
        add_gbox(bm_walls, mx - 1.1, mx + 1.1, 5.05, 5.13, -15.0, -5.0, mat_idx=M_LWHITE)
    for mz, fdir in ((-17.65, +1.0), (-2.35, -1.0)):
        add_gbox(bm_walls, -58.0, -51.0, 0.0, 1.05, mz - 0.35, mz + 0.35, mat_idx=M_MEDWHITE, bevel=0.04)
        add_gbox(bm_walls_col, -58.0, -51.0, 0.0, 1.05, mz - 0.35, mz + 0.35, mat_idx=0)
        for sx in (-56.5, -53.2):
            add_gbox(bm_walls, sx - 1.15, sx + 1.15, 1.55, 2.75, mz - 0.14, mz + 0.14, mat_idx=M_DARK_RIB, bevel=0.03)
            sf_m = add_gbox(bm_walls, sx - 1.02, sx + 1.02, 1.66, 2.64, mz + fdir * 0.12, mz + fdir * 0.18, mat_idx=M_SCREEN)
            screen_faces.extend(sf_m)
    # Segmented Frosted Clinical Aqua-Glass Medbay Backlit Alcoves behind the 3 Bacta Pods (zero white blowout!)
    for bz in (-14.0, -10.0, -6.0):
        add_gbox(bm_walls, -62.05, -61.82, 0.28, 4.22, bz - 1.44, bz + 1.44, mat_idx=M_DARK_RIB, bevel=0.035)
        add_gbox(bm_walls, -61.88, -61.78, 0.44, 4.06, bz - 1.16, bz + 1.16, mat_idx=M_MEDGLASS)
        # Brushed steel clinical grid mullions across frosted glass
        for mh in (1.42, 2.38, 3.30):
            add_gbox(bm_walls, -61.86, -61.73, mh - 0.035, mh + 0.035, bz - 1.18, bz + 1.18, mat_idx=M_CHROME, bevel=0.008)
        for mv in (-0.42, +0.42):
            add_gbox(bm_walls, -61.86, -61.74, 0.44, 4.06, bz + mv - 0.03, bz + mv + 0.03, mat_idx=M_DARK_RIB, bevel=0.008)
        # Subtle vertical aqua-cyan edge accent strips along left/right frame jambs
        for edge_z in (-1.26, +1.26):
            add_gbox(bm_walls, -61.84, -61.75, 0.52, 3.98, bz + edge_z - 0.04, bz + edge_z + 0.04, mat_idx=M_LCYAN)

    # Republic Medbay Surgical Exam Table & Overhead Bio-Scanner Arch (North-Center bay, clear of spawn & doorway!)
    tx_m, tz_m = -54.2, -15.35
    add_gcyl(bm_walls, (tx_m, 0.0, tz_m), (tx_m, 0.14, tz_m), 0.72, 0.66, segments=24, mat_idx=M_DARK_RIB)
    add_gcyl(bm_walls, (tx_m, 0.14, tz_m), (tx_m, 0.76, tz_m), 0.34, 0.28, segments=24, mat_idx=M_CHROME)
    add_gbox(bm_walls, tx_m - 1.15, tx_m + 1.15, 0.76, 0.94, tz_m - 0.48, tz_m + 0.48, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_walls, tx_m - 1.06, tx_m + 1.06, 0.93, 1.04, tz_m - 0.42, tz_m + 0.42, mat_idx=M_MEDWHITE, bevel=0.03)
    add_gbox(bm_walls, tx_m - 1.08, tx_m + 1.08, 0.84, 0.89, tz_m + 0.47, tz_m + 0.51, mat_idx=M_LCYAN)
    add_gbox(bm_walls_col, tx_m - 1.18, tx_m + 1.18, 0.0, 1.08, tz_m - 0.52, tz_m + 0.52, mat_idx=0)
    # Articulated overhead medical scanner ring arm
    add_gcyl(bm_walls, (tx_m - 0.92, 0.94, tz_m - 0.44), (tx_m - 0.92, 2.08, tz_m - 0.44), 0.08, 0.06, segments=16, mat_idx=M_CHROME)
    add_gbox(bm_walls, tx_m - 0.96, tx_m + 0.36, 2.02, 2.16, tz_m - 0.48, tz_m + 0.06, mat_idx=M_DARK_RIB, bevel=0.025)
    add_gcyl(bm_walls, (tx_m + 0.10, 1.94, tz_m), (tx_m + 0.10, 2.08, tz_m), 0.46, 0.40, segments=24, mat_idx=M_CHROME)
    add_gcyl(bm_walls, (tx_m + 0.10, 1.90, tz_m), (tx_m + 0.10, 1.96, tz_m), 0.34, 0.34, segments=24, mat_idx=M_MEDGLASS)

    # --- F. Detention Block / Brig (X in [-62.0, -49.0], Z in [+4.0, +20.0], ceiling Y = 5.2 m) ---
    bm_det_bars = bmesh.new()
    bm_det_field = bmesh.new()
    bm_det_col = bmesh.new()
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -62.55, -62.0, +4.0, +20.0, 0.0, 5.2, mat_idx=M_DARK_RIB)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +3.45, +4.0, -62.55, -49.0, 0.0, 5.2, mat_idx=M_DARK_RIB)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +20.0, +20.55, -62.55, -49.0, 0.0, 5.2, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls, -62.55, -49.0, 5.20, 5.75, +3.45, +20.55, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -62.55, -49.0, 5.20, 5.75, +3.45, +20.55, mat_idx=0)
    for z_div in (9.2, 14.4):
        add_gbox(bm_walls, -62.0, -58.0, 0.0, 5.2, z_div - 0.35, z_div + 0.35, mat_idx=M_DARK_RIB, bevel=0.04)
        add_gbox(bm_walls_col, -62.0, -58.0, 0.0, 5.2, z_div - 0.35, z_div + 0.35, mat_idx=0)
    for c_z0, c_z1 in ((4.3, 8.85), (9.55, 14.05), (14.75, 19.3)):
        # Sculpted interior detention cell bench + recessed back-wall status strip
        add_gbox(bm_walls, -61.85, -60.75, 0.0, 0.56, c_z0 + 0.45, c_z1 - 0.45, mat_idx=M_GUNMETAL, bevel=0.04)
        add_gbox(bm_walls, -61.82, -60.82, 0.55, 0.62, c_z0 + 0.52, c_z1 - 0.52, mat_idx=M_DARK_RIB, bevel=0.02)
        add_gbox(bm_walls_col, -61.85, -60.75, 0.0, 0.62, c_z0 + 0.45, c_z1 - 0.45, mat_idx=0)
        add_gbox(bm_walls, -61.98, -61.90, 2.35, 2.48, c_z0 + 0.9, c_z1 - 0.9, mat_idx=M_CRIMSON)
        # Floor sill & upper lintel housing
        add_gbox(bm_walls, -58.48, -57.92, 0.0, 0.22, c_z0, c_z1, mat_idx=M_DARK_RIB, bevel=0.025)
        add_gbox(bm_walls, -58.48, -57.92, 3.85, 5.20, c_z0, c_z1, mat_idx=M_DARK_RIB, bevel=0.04)
        add_gbox(bm_walls, -58.02, -57.88, 4.05, 4.35, c_z0 + 0.4, c_z1 - 0.4, mat_idx=M_CRIMSON)
        for k in range(6):
            bz = c_z0 + 0.45 + (c_z1 - c_z0 - 0.90) * (k / 5.0)
            # Beveled top & bottom emitter sockets (permanent housing)
            add_gcyl(bm_walls, (-58.2, 0.20, bz), (-58.2, 0.34, bz), 0.11, 0.08, segments=16, mat_idx=M_CHROME)
            add_gcyl(bm_walls, (-58.2, 3.73, bz), (-58.2, 3.87, bz), 0.08, 0.11, segments=16, mat_idx=M_CHROME)
            # Toggleable glowing crimson laser bar
            add_gcyl(bm_det_bars, (-58.2, 0.30, bz), (-58.2, 3.77, bz), 0.045, 0.045, segments=16, mat_idx=0)
        # Toggleable translucent shimmering red energy curtain & cell barrier collider
        add_gbox(bm_det_field, -58.22, -58.18, 0.28, 3.80, c_z0 + 0.10, c_z1 - 0.10, mat_idx=0)
        add_gbox(bm_det_col, -58.35, -58.05, 0.0, 5.2, c_z0, c_z1, mat_idx=0)
    add_gbox(bm_walls, -57.0, -56.4, 0.0, 5.2, +16.4, +20.0, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_walls, -51.6, -51.0, 0.0, 5.2, +16.4, +20.0, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_walls, -56.5, -51.5, 3.85, 5.2, +16.4, +16.9, mat_idx=M_DARK_RIB, bevel=0.04)
    add_gbox(bm_walls, -56.5, -51.5, 0.0, 0.22, +16.4, +16.9, mat_idx=M_DARK_RIB, bevel=0.025)
    add_gbox(bm_walls, -55.8, -52.2, 0.0, 0.56, +18.9, +19.85, mat_idx=M_GUNMETAL, bevel=0.04)
    add_gbox(bm_walls_col, -55.8, -52.2, 0.0, 0.58, +18.9, +19.85, mat_idx=0)
    for k in range(6):
        bx = -56.0 + 4.0 * (k / 5.0)
        add_gcyl(bm_walls, (bx, 0.20, +16.65), (bx, 0.34, +16.65), 0.11, 0.08, segments=16, mat_idx=M_CHROME)
        add_gcyl(bm_walls, (bx, 3.73, +16.65), (bx, 3.87, +16.65), 0.08, 0.11, segments=16, mat_idx=M_CHROME)
        add_gcyl(bm_det_bars, (bx, 0.30, +16.65), (bx, 3.77, +16.65), 0.045, 0.045, segments=16, mat_idx=0)
    add_gbox(bm_det_field, -56.35, -51.65, 0.28, 3.80, +16.63, +16.67, mat_idx=0)
    add_gbox(bm_det_col, -56.6, -51.4, 0.0, 5.2, +16.5, +16.8, mat_idx=0)

    add_gbox(bm_walls, -54.4, -52.6, 0.0, 1.12, +9.6, +13.4, mat_idx=M_DARK_RIB, bevel=0.06)
    add_gbox(bm_walls_col, -54.4, -52.6, 0.0, 1.12, +9.6, +13.4, mat_idx=0)
    q_det = [
        (-54.2, 1.24, +9.85),
        (-54.2, 1.24, +13.15),
        (-52.8, 1.14, +13.15),
        (-52.8, 1.14, +9.85),
    ]
    screen_faces.extend(add_gquad_panel(bm_walls, *q_det, mat_idx=M_RSCREEN))
    for dz in (6.5, 11.8, 14.8):
        add_gbox(bm_walls, -56.0, -51.0, 5.10, 5.21, dz - 0.32, dz + 0.32, mat_idx=M_LWHITE)
    add_gbox(bm_walls, -57.5, -50.0, 4.95, 5.15, +4.05, +4.25, mat_idx=M_LRED)

    # --- G. Dark Auxiliary Power Junction (X in [-42.0, -29.0], Z in [+8.0, +22.0], ceiling Y = 5.0 m) ---
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -36.95, -36.5, +2.5, +8.0, 0.0, 4.8, mat_idx=M_DARK_RIB)
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -32.5, -32.05, +2.5, +8.0, 0.0, 4.8, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls, -36.95, -32.05, 4.80, 5.35, +2.5, +8.0, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -36.95, -32.05, 4.80, 5.35, +2.5, +8.0, mat_idx=0)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +11.55, +12.0, -44.0, -42.0, 0.0, 4.8, mat_idx=M_DARK_RIB)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +16.0, +16.45, -44.0, -42.0, 0.0, 4.8, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls, -44.0, -42.0, 4.80, 5.35, +11.55, +16.45, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -44.0, -42.0, 4.80, 5.35, +11.55, +16.45, mat_idx=0)

    add_gwall_with_openings(
        bm_walls, bm_walls_col, "Z", +7.55, +8.0, -42.0, -29.0, 0.0, 5.0,
        openings=[(-36.5, -32.5, 0.0, 4.2)],
        mat_idx=M_DARK_RIB,
    )
    add_gwall_with_openings(
        bm_walls, bm_walls_col, "X", -42.45, -42.0, +8.0, +22.0, 0.0, 5.0,
        openings=[(+12.0, +16.0, 0.0, 4.2)],
        mat_idx=M_DARK_RIB,
    )
    add_gwall_with_openings(bm_walls, bm_walls_col, "X", -29.0, -28.55, +8.0, +22.0, 0.0, 5.0, mat_idx=M_DARK_RIB)
    add_gwall_with_openings(bm_walls, bm_walls_col, "Z", +22.0, +22.45, -42.45, -28.55, 0.0, 5.0, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls, -42.45, -28.55, 5.00, 5.55, +7.55, +22.45, mat_idx=M_DARK_RIB)
    add_gbox(bm_walls_col, -42.45, -28.55, 5.00, 5.55, +7.55, +22.45, mat_idx=0)

    for px, pz in ((-38.5, 11.5), (-32.0, 11.5), (-38.5, 18.0), (-32.0, 18.0)):
        add_gbox(bm_walls, px - 0.65, px + 0.65, 0.0, 5.0, pz - 0.65, pz + 0.65, mat_idx=M_CONDUIT, bevel=0.06)
        add_gbox(bm_walls_col, px - 0.68, px + 0.68, 0.0, 5.0, pz - 0.68, pz + 0.68, mat_idx=0)
        add_flanged_pipe(bm_walls, (px + 0.72, 0.0, pz), (px + 0.72, 4.9, pz), radius=0.18, flange_spacing=1.6)
        add_gbox(bm_walls, px - 0.68, px + 0.68, 1.3, 1.48, pz - 0.68, pz + 0.68, mat_idx=M_LAMBER)
    for pz in (11.5, 18.0):
        add_flanged_pipe(bm_walls, (-41.8, 4.25, pz), (-29.2, 4.25, pz), radius=0.22, flange_spacing=2.6)
        add_gbox(bm_walls, -41.8, -29.2, 4.55, 4.78, pz - 0.45, pz + 0.45, mat_idx=M_GRATE)

    apply_box_uv(bm_walls, scale=0.22)
    apply_face_fit_uv(bm_walls, screen_faces)
    finalize_bmesh_object("Corridors_Walls_Rooms", bm_walls, materials=plist, smooth_angle_deg=34.0, uv_scale=None)
    finalize_bmesh_object("Corridors_Walls-colonly", bm_walls_col, material=mats["collider"], uv_scale=None, hide_render=True)
    finalize_bmesh_object("Detention_Laser_Bars", bm_det_bars, material=mats["light_detention_red"], smooth_angle_deg=35.0, uv_scale=0.5)
    finalize_bmesh_object("Detention_Laser_Field", bm_det_field, material=mats["detention_laser_field"], smooth_angle_deg=35.0, uv_scale=0.5)
    finalize_bmesh_object("Detention_Laser-colonly", bm_det_col, material=mats["collider"], uv_scale=None, hide_render=True)

    return export_glb(ENV_DIR / "venator_corridors_medbay.glb")


# =============================================================================
# ZONE 5: Exterior Bow Hull & Orbital Armada (venator_space_vista.glb)
# ALL object names strictly prefixed with `distant_`!
# =============================================================================

def _build_sister_venator_mesh(
    bm: bmesh.types.BMesh,
    center_g: tuple[float, float, float],
    length: float = 76.0,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    roll_deg: float = 0.0,
) -> None:
    """
    Authentic sculpted Venator-Class Star Destroyer cruiser:
      - Tapered wedge hull with iconic lateral mid-hull waist notch & recessed side hangar trench
      - Bold full-length Republic Crimson dorsal centerline stripe
      - Clearly separated ICONIC TWIN Venator Bridge Towers (Port & Starboard!)
      - 6 glowing cyan-blue sublight ion engine nozzles!
    """
    tmp = bmesh.new()
    L = length
    hw_stern = L * 0.24
    hw_mid = L * 0.285
    hw_prow = L * 0.042

    stations = [
        (+0.48 * L, hw_stern * 0.72, -0.055 * L, +0.042 * L),
        (+0.30 * L, hw_mid,          -0.062 * L, +0.050 * L),
        (+0.18 * L, hw_mid * 0.78,   -0.058 * L, +0.048 * L),
        (+0.10 * L, hw_mid * 0.88,   -0.052 * L, +0.042 * L),
        (-0.48 * L, hw_prow,         -0.014 * L, +0.012 * L),
    ]
    rings = []
    for z, hw, ybot, ytop in stations:
        pts = [
            (-hw * 0.52, ytop, z),
            (+hw * 0.52, ytop, z),
            (+hw,        0.0,  z),
            (+hw * 0.48, ybot, z),
            (-hw * 0.48, ybot, z),
            (-hw,        0.0,  z),
        ]
        rings.append([tmp.verts.new(g2b(*p)) for p in pts])
    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        for i in range(6):
            ni = (i + 1) % 6
            f = tmp.faces.new([r0[i], r0[ni], r1[ni], r1[i]])
            f.material_index = M_GUNMETAL
    tmp.faces.new(list(reversed(rings[0]))).material_index = M_DARK_RIB
    tmp.faces.new(rings[-1]).material_index = M_DARK_RIB

    # Bold full-length Republic Crimson Dorsal Centerline Stripe raised cleanly above the sloped deck!
    v_top = [
        tmp.verts.new(g2b(-hw_stern * 0.25, 0.056 * L, +0.26 * L)),
        tmp.verts.new(g2b(+hw_stern * 0.25, 0.056 * L, +0.26 * L)),
        tmp.verts.new(g2b(+hw_prow * 0.65,  0.020 * L, -0.46 * L)),
        tmp.verts.new(g2b(-hw_prow * 0.65,  0.020 * L, -0.46 * L)),
    ]
    v_bot = [
        tmp.verts.new(g2b(-hw_stern * 0.27, 0.036 * L, +0.26 * L)),
        tmp.verts.new(g2b(+hw_stern * 0.27, 0.036 * L, +0.26 * L)),
        tmp.verts.new(g2b(+hw_prow * 0.70,  0.008 * L, -0.46 * L)),
        tmp.verts.new(g2b(-hw_prow * 0.70,  0.008 * L, -0.46 * L)),
    ]
    tmp.faces.new(v_top).material_index = M_CRIMSON
    for i in range(4):
        ni = (i + 1) % 4
        tmp.faces.new([v_bot[i], v_bot[ni], v_top[ni], v_top[i]]).material_index = M_DARK_RIB

    # Stepped Superstructure Deck + Distinctly Separated TWIN Venator Bridge Towers (Port & Starboard!)
    add_gbox(tmp, -0.105 * L, +0.105 * L, 0.040 * L, 0.072 * L, +0.12 * L, +0.43 * L, mat_idx=M_GUNMETAL, bevel=0.005 * L)
    add_gbox(tmp, -0.082 * L, +0.082 * L, 0.070 * L, 0.094 * L, +0.18 * L, +0.40 * L, mat_idx=M_DARK_RIB, bevel=0.004 * L)
    # Sleek recessed side trench & narrow hangar light slit along port & starboard flanks
    for side in (-1.0, +1.0):
        add_gbox(tmp, side * 0.145 * L, side * 0.168 * L, -0.008 * L, +0.008 * L, -0.24 * L, +0.06 * L, mat_idx=M_DARK_RIB)
        add_gbox(tmp, side * 0.165 * L, side * 0.172 * L, -0.002 * L, +0.002 * L, -0.20 * L, +0.02 * L, mat_idx=M_LAMBER)
        # Distinct wide-spaced Twin Bridge Towers (tx = +/-0.056 L so open space shows cleanly between both towers!)
        tx = side * 0.056 * L
        add_gbox(tmp, tx - 0.014 * L, tx + 0.014 * L, 0.090 * L, 0.162 * L, +0.24 * L, +0.34 * L, mat_idx=M_GUNMETAL, bevel=0.003 * L)
        add_gbox(tmp, tx - 0.025 * L, tx + 0.025 * L, 0.158 * L, 0.186 * L, +0.22 * L, +0.35 * L, mat_idx=M_DARK_RIB, bevel=0.004 * L)
        add_gbox(tmp, tx - 0.021 * L, tx + 0.021 * L, 0.184 * L, 0.194 * L, +0.23 * L, +0.34 * L, mat_idx=M_CRIMSON)
        add_gbox(tmp, tx - 0.020 * L, tx + 0.020 * L, 0.165 * L, 0.174 * L, +0.214 * L, +0.222 * L, mat_idx=M_LWHITE)

    # Stern Glowing Cyan-Blue Ion Engine Thruster Bank
    for ex, ey, er in (
        (-0.085 * L, +0.012 * L, 0.028 * L),
        (+0.085 * L, +0.012 * L, 0.028 * L),
        (-0.040 * L, -0.010 * L, 0.024 * L),
        (+0.040 * L, -0.010 * L, 0.024 * L),
        (-0.128 * L, -0.004 * L, 0.018 * L),
        (+0.128 * L, -0.004 * L, 0.018 * L),
    ):
        add_gcyl(tmp, (ex, ey, +0.46 * L), (ex, ey, +0.505 * L), er * 1.15, er * 0.92, segments=20, mat_idx=M_DARK_RIB)
        add_gcyl(tmp, (ex, ey, +0.500 * L), (ex, ey, +0.512 * L), er * 0.78, er * 0.78, segments=20, mat_idx=M_LENGINE)

    rot_b = Euler((math.radians(pitch_deg), math.radians(-roll_deg), math.radians(yaw_deg)), "XYZ").to_matrix().to_4x4()
    xform = Matrix.Translation(g2b(*center_g)) @ rot_b
    bmesh.ops.recalc_face_normals(tmp, faces=list(tmp.faces))
    vmap = {v: bm.verts.new(xform @ v.co) for v in tmp.verts}
    for f in tmp.faces:
        try:
            nf = bm.faces.new([vmap[v] for v in f.verts])
            nf.material_index = f.material_index
            nf.smooth = True
        except ValueError:
            pass
    tmp.free()


def build_space_vista(tex: VenatorTextureLibrary) -> tuple[float, int]:
    print("\n=== Building Zone 5: Venator Exterior Bow Hull & Orbital Armada (distant_*) ===")
    clear_scene()
    mats = build_venator_materials(tex)
    plist = palette_list(mats)

    # 1. `distant_venator_bow_hull`: Massive Sculpted Venator Forward Wedge Bow (Z = -63..-238!)
    # Sightline-verified so it rises majestically across the center-lower third of the 5-bay Bridge Viewport (Ref Top-Right!)
    bm_bow = bmesh.new()
    bow_stations = [
        # (z, half_w_outer, half_w_deck, y_bot, y_top)
        (-63.5,  54.0, 34.0, -8.0, +4.95),
        (-95.0,  44.5, 27.5, -7.4, +4.45),
        (-135.0, 32.0, 19.5, -6.5, +3.85),
        (-185.0, 19.0, 11.8, -5.4, +3.10),
        (-238.0,  8.5,  5.6, -4.2, +2.35),
    ]
    rings = []
    for z, hwo, hwd, ybot, ytop in bow_stations:
        pts = [
            (-hwd, ytop, z),
            (+hwd, ytop, z),
            (+hwo, ytop - 3.6, z),
            (+hwd * 0.85, ybot, z),
            (-hwd * 0.85, ybot, z),
            (-hwo, ytop - 3.6, z),
        ]
        rings.append([bm_bow.verts.new(g2b(*p)) for p in pts])
    for s in range(len(rings) - 1):
        r0, r1 = rings[s], rings[s + 1]
        for i in range(6):
            ni = (i + 1) % 6
            f = bm_bow.faces.new([r0[i], r0[ni], r1[ni], r1[i]])
            f.material_index = M_GUNMETAL if i in (0, 1, 5) else M_DARK_RIB
    bm_bow.faces.new(list(reversed(rings[0]))).material_index = M_DARK_RIB
    bm_bow.faces.new(rings[-1]).material_index = M_DARK_RIB

    def _bow_y(z: float) -> float:
        t = (-63.5 - z) / (238.0 - 63.5)
        return 4.95 * (1.0 - t) + 2.35 * t

    def _bow_hw(z: float) -> float:
        t = (-63.5 - z) / (238.0 - 63.5)
        return 34.0 * (1.0 - t) + 5.6 * t

    n_plates = 14
    for k in range(n_plates):
        z0 = -64.5 - k * (170.0 / n_plates)
        z1 = -64.5 - (k + 1) * (170.0 / n_plates) + 0.55
        zm = 0.5 * (z0 + z1)
        ym = _bow_y(zm)
        w_red = 1.0 - (k / float(n_plates)) * 0.64
        hw_red = 9.6 * w_red
        pitch = math.degrees(math.atan2(_bow_y(z1) - _bow_y(z0), z0 - z1))
        # Iconic wide Republic Crimson Dorsal Flight-Deck Blast Doors!
        add_gbox_rot(bm_bow, (-hw_red * 0.52, ym + 0.28, zm), (hw_red * 0.92, 0.42, abs(z1 - z0)), pitch_deg=-pitch, mat_idx=M_CRIMSON, bevel=0.06)
        add_gbox_rot(bm_bow, (+hw_red * 0.52, ym + 0.28, zm), (hw_red * 0.92, 0.42, abs(z1 - z0)), pitch_deg=-pitch, mat_idx=M_CRIMSON, bevel=0.06)
        add_gbox_rot(bm_bow, (0.0, ym + 0.14, zm), (0.65, 0.26, abs(z1 - z0)), pitch_deg=-pitch, mat_idx=M_DARK_RIB)
        if k % 2 == 0:
            add_gbox(bm_bow, -0.22, +0.22, ym + 0.26, ym + 0.36, zm - 0.8, zm + 0.8, mat_idx=M_LAMBER)
        hw_d = _bow_hw(zm)
        for side in (-1.0, +1.0):
            ax = side * (hw_red + (hw_d - hw_red) * 0.48)
            aw = max(1.8, (hw_d - hw_red) * 0.78)
            add_gbox_rot(bm_bow, (ax, ym + 0.18, zm), (aw, 0.36, abs(z1 - z0) * 0.94), pitch_deg=-pitch, mat_idx=M_GUNMETAL, bevel=0.05)
            add_gbox_rot(bm_bow, (side * (hw_d - 0.8), ym + 0.40, zm), (1.40, 0.72, abs(z1 - z0)), pitch_deg=-pitch, mat_idx=M_DARK_RIB, bevel=0.05)

    # 8 Sculpted Dual-Barrel DBY-827 Heavy Turbolaser Turrets (4 Port, 4 Starboard!)
    for tz in (-92.0, -122.0, -152.0, -182.0):
        ty = _bow_y(tz) + 0.35
        hw = _bow_hw(tz)
        for side in (-1.0, +1.0):
            tx = side * (hw * 0.72)
            add_gcyl(bm_bow, (tx, ty - 0.3, tz), (tx, ty + 1.05, tz), 2.35, 2.15, segments=24, mat_idx=M_DARK_RIB)
            add_gcyl(bm_bow, (tx, ty + 1.05, tz), (tx, ty + 1.35, tz), 2.18, 2.00, segments=24, mat_idx=M_CHROME)
            tyaw = -side * 16.0
            add_gbox_rot(bm_bow, (tx, ty + 2.05, tz), (3.1, 1.45, 4.1), yaw_deg=tyaw, mat_idx=M_GUNMETAL, bevel=0.18)
            add_gbox_rot(bm_bow, (tx, ty + 2.75, tz + 0.3), (2.4, 0.32, 3.0), yaw_deg=tyaw, mat_idx=M_CRIMSON, bevel=0.05)
            rad_y = math.radians(tyaw)
            fwd_x, fwd_z = math.sin(rad_y), -math.cos(rad_y)
            rgt_x, rgt_z = math.cos(rad_y), math.sin(rad_y)
            for b_off in (-0.72, +0.72):
                bx0 = tx + rgt_x * b_off + fwd_x * 1.4
                bz0 = tz + rgt_z * b_off + fwd_z * 1.4
                bx1 = bx0 + fwd_x * 6.4
                bz1 = bz0 + fwd_z * 6.4
                add_gcyl(bm_bow, (bx0, ty + 2.05, bz0), (bx1, ty + 2.65, bz1), 0.34, 0.22, segments=24, mat_idx=M_DARK_RIB)
                bx_b = bx0 + fwd_x * 2.2
                bz_b = bz0 + fwd_z * 2.2
                add_gcyl(bm_bow, (bx0, ty + 2.05, bz0), (bx_b, ty + 2.25, bz_b), 0.46, 0.40, segments=24, mat_idx=M_CHROME)
                bx_m = bx0 + fwd_x * 5.9
                bz_m = bz0 + fwd_z * 5.9
                add_gcyl(bm_bow, (bx_m, ty + 2.60, bz_m), (bx1, ty + 2.65, bz1), 0.30, 0.30, segments=24, mat_idx=M_CHROME)

    apply_box_uv(bm_bow, scale=0.08)
    finalize_bmesh_object("distant_venator_bow_hull", bm_bow, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    # 2. `distant_planet_limb` + `distant_planet_atmo`: Sweeping lower-right sunlit orbital planet outside Mag-Con Portal (Ref Top-Left!)
    # Note: Looking South (+Z) out of the Hangar Mag-Con Portal, -X is screen RIGHT and +X is screen LEFT!
    p_center = (-165.0, -230.0, +410.0)
    p_radius = 305.0
    bm_pl = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_pl,
        u_segments=48,
        v_segments=32,
        radius=p_radius,
        matrix=Matrix.Translation(g2b(*p_center)) @ Euler((math.radians(24), math.radians(-18), math.radians(38)), "XYZ").to_matrix().to_4x4(),
    )
    uv_pl = bm_pl.loops.layers.uv.verify()
    ctr_b = g2b(*p_center)
    for f in bm_pl.faces:
        us = []
        for lp in f.loops:
            d = (lp.vert.co - ctr_b).normalized()
            u = math.atan2(d.y, d.x) / math.tau + 0.5
            v = math.asin(max(-1.0, min(1.0, d.z))) / math.pi + 0.5
            us.append((u, v))
        u_vals = [x[0] for x in us]
        if max(u_vals) - min(u_vals) > 0.5:
            us = [(u + 1.0 if u < 0.5 else u, v) for u, v in us]
        for lp, (u, v) in zip(f.loops, us):
            lp[uv_pl].uv = (u, v)
    finalize_bmesh_object("distant_planet_limb", bm_pl, material=mats["planet_surface"], smooth_angle_deg=180.0, uv_scale=None)

    bm_atmo = bmesh.new()
    bmesh.ops.create_uvsphere(
        bm_atmo,
        u_segments=48,
        v_segments=32,
        radius=p_radius + 7.0,
        matrix=Matrix.Translation(g2b(*p_center)),
    )
    finalize_bmesh_object("distant_planet_atmo", bm_atmo, material=mats["planet_atmo_glow"], smooth_angle_deg=180.0, uv_scale=0.01)

    # 3. 3 Crisp Sculpted Sister Venator Cruisers framed cleanly INSIDE the Bridge Viewport & Mag-Con sightlines!
    # Sister 1: Port Forward of Bridge Viewport (-94, +27, -242) — full twin-tower silhouette framed inside Left mid-bay!
    bm_s1 = bmesh.new()
    _build_sister_venator_mesh(bm_s1, (-94.0, +27.0, -242.0), length=68.0, yaw_deg=-38.0, pitch_deg=5.0, roll_deg=-8.0)
    apply_box_uv(bm_s1, scale=0.06)
    finalize_bmesh_object("distant_sister_venator_1", bm_s1, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    # Sister 2: Starboard Forward of Bridge Viewport (+98, +29, -236) — full twin-tower silhouette framed inside Right mid-bay (Ref Top-Right!)
    bm_s2 = bmesh.new()
    _build_sister_venator_mesh(bm_s2, (+98.0, +29.0, -236.0), length=72.0, yaw_deg=+44.0, pitch_deg=6.0, roll_deg=+9.0)
    apply_box_uv(bm_s2, scale=0.06)
    finalize_bmesh_object("distant_sister_venator_2", bm_s2, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    # Sister 3: Outside Aft Mag-Con Shield Portal (+44, +32, +225) — upper-left of portal showing full Crimson hull & twin towers!
    bm_s3 = bmesh.new()
    _build_sister_venator_mesh(bm_s3, (+44.0, +32.0, +225.0), length=78.0, yaw_deg=-62.0, pitch_deg=-8.0, roll_deg=-10.0)
    apply_box_uv(bm_s3, scale=0.06)
    finalize_bmesh_object("distant_sister_venator_3", bm_s3, materials=plist, smooth_angle_deg=35.0, uv_scale=None)

    return export_glb(ENV_DIR / "venator_space_vista.glb")


# =============================================================================
# Layout Manifest Generator (assets/environment/venator_layout.json)
# =============================================================================

def build_venator_layout_manifest() -> dict:
    return {
        "version": "1.35.0",
        "map_name": "Venator-Class Star Destroyer — Main Hangar (Order 66)",
        "map_metrics": {
            "playable_area_m2": 7680,
            "main_hangar_m": [56.0, 52.0, 22.0],
            "upper_deck_y_m": 5.4,
            "zones_count": 5,
        },
        "coordinate_system": {
            "space": "Godot 4.8 Y-up right-handed",
            "conversion_from_blender": "godot(x, y, z) = blender(x, z, -y)",
            "shared_origin": [0.0, 0.0, 0.0],
            "note": "Instantiate all 5 venator_*.glb scenes at (0,0,0); every doorway, catwalk, and stair aligns to 0.000m.",
        },
        "zones": {
            "main_hangar": {
                "glb": "res://assets/environment/venator_main_hangar.glb",
                "aabb": {"min": [-28.0, 0.0, -26.0], "max": [28.0, 22.0, 26.8]},
            },
            "bridge_command": {
                "glb": "res://assets/environment/venator_bridge_command.glb",
                "aabb": {"min": [-18.5, 0.0, -63.0], "max": [18.5, 14.9, -26.0]},
            },
            "hyperdrive_reactor": {
                "glb": "res://assets/environment/venator_hyperdrive_reactor.glb",
                "aabb": {"min": [28.0, 0.0, -22.0], "max": [64.0, 20.4, 22.0]},
            },
            "corridors_medbay": {
                "glb": "res://assets/environment/venator_corridors_medbay.glb",
                "aabb": {"min": [-62.5, 0.0, -33.0], "max": [-18.0, 10.4, 22.5]},
            },
            "space_vista": {
                "glb": "res://assets/environment/venator_space_vista.glb",
                "aabb": {"min": [-520.0, -600.0, -280.0], "max": [260.0, 120.0, 740.0]},
                "non_collidable": True,
            },
        },
        "doorway_thresholds": [
            {"connects": ["main_hangar", "hyperdrive_reactor"], "center": [28.0, 0.0, 0.0], "width": 4.6, "height": 4.4},
            {"connects": ["main_hangar", "hyperdrive_reactor"], "center": [28.0, 5.4, 0.0], "width": 4.4, "height": 4.0},
            {"connects": ["main_hangar", "corridors_medbay"],   "center": [-28.0, 0.0, 0.0], "width": 4.6, "height": 4.4},
            {"connects": ["main_hangar", "corridors_medbay"],   "center": [-28.0, 5.4, -12.0], "width": 4.2, "height": 4.0},
            {"connects": ["main_hangar", "bridge_command"],     "center": [0.0, 5.4, -26.0], "width": 6.4, "height": 4.6},
            {"connects": ["main_hangar", "bridge_command"],     "center": [0.0, 0.0, -26.0], "width": 4.6, "height": 4.2},
            {"connects": ["corridors_medbay", "bridge_command"],"center": [-18.0, 0.0, -30.0], "width": 4.2, "height": 4.4},
            {"connects": ["corridors_spine", "medbay"],         "center": [-49.0, 0.0, -10.0], "width": 4.4, "height": 4.0},
            {"connects": ["corridors_spine", "detention"],      "center": [-49.0, 0.0, 12.0], "width": 4.4, "height": 4.0},
            {"connects": ["corridors_entry", "aux_power"],      "center": [-34.5, 0.0, 8.0], "width": 4.0, "height": 4.2},
            {"connects": ["corridors_spine", "aux_power"],      "center": [-42.0, 0.0, 14.0], "width": 4.0, "height": 4.2},
        ],
        "jedi_spawns": [
            {"id": "jedi_bridge_dais",        "zone": "bridge_command",     "pos": [0.0, 5.4, -52.5],  "yaw_deg": 180.0,  "note": "Command Bridge central walkway overlooking Twin Crew Pits"},
            {"id": "jedi_bridge_west_walk",   "zone": "bridge_command",     "pos": [-15.8, 5.4, -46.0],"yaw_deg": -135.0, "note": "Bridge West perimeter walkway"},
            {"id": "jedi_reactor_midring_e",  "zone": "hyperdrive_reactor", "pos": [55.5, 5.4, 0.0],   "yaw_deg": 90.0,   "note": "Reactor East radial catwalk bridge"},
            {"id": "jedi_reactor_gallery_n",  "zone": "hyperdrive_reactor", "pos": [46.0, 5.4, -19.6], "yaw_deg": 180.0,  "note": "Reactor North upper maintenance gallery"},
            {"id": "jedi_medbay_center",      "zone": "corridors_medbay",   "pos": [-54.0, 0.0, -10.0],"yaw_deg": -90.0,  "note": "Clone Medbay central bay facing spine door"},
            {"id": "jedi_detention_hall",     "zone": "corridors_medbay",   "pos": [-52.0, 0.0, 7.2],  "yaw_deg": -90.0,  "note": "Detention Block near laser cells"},
            {"id": "jedi_hangar_north_cat",   "zone": "main_hangar",        "pos": [0.0, 5.4, -22.5],  "yaw_deg": 180.0,  "note": "Main Hangar North Cross-Bridge Gallery overlooking deck"},
            {"id": "jedi_hangar_west_cat",    "zone": "main_hangar",        "pos": [-24.8, 5.4, -4.0], "yaw_deg": -90.0,  "note": "Main Hangar West upper catwalk"},
        ],
        "trooper_spawns": [
            {"id": "alpha_01", "zone": "main_hangar",        "pos": [-4.5, 0.0, 20.5],  "yaw_deg": 0.0},
            {"id": "alpha_02", "zone": "main_hangar",        "pos": [+4.5, 0.0, 20.5],  "yaw_deg": 0.0},
            {"id": "alpha_03", "zone": "main_hangar",        "pos": [-2.5, 0.0, 15.0],  "yaw_deg": 0.0},
            {"id": "alpha_04", "zone": "main_hangar",        "pos": [+2.5, 0.0, 15.0],  "yaw_deg": 0.0},
            {"id": "bravo_01", "zone": "main_hangar",        "pos": [-5.2, 0.0, 6.0],   "yaw_deg": 0.0},
            {"id": "bravo_02", "zone": "main_hangar",        "pos": [+5.2, 0.0, 6.0],   "yaw_deg": 0.0},
            {"id": "bravo_03", "zone": "main_hangar",        "pos": [-5.5, 0.0, -4.0],  "yaw_deg": -15.0},
            {"id": "bravo_04", "zone": "main_hangar",        "pos": [+5.5, 0.0, -4.0],  "yaw_deg": 15.0},
            {"id": "cat_e_01", "zone": "main_hangar",        "pos": [+24.6, 5.4, 8.0],  "yaw_deg": 55.0},
            {"id": "cat_e_02", "zone": "main_hangar",        "pos": [+24.6, 5.4, -8.0], "yaw_deg": 90.0},
            {"id": "cat_w_01", "zone": "main_hangar",        "pos": [-24.6, 5.4, 8.0],  "yaw_deg": -55.0},
            {"id": "reac_01",  "zone": "hyperdrive_reactor", "pos": [34.0, 0.0, 0.0],   "yaw_deg": -90.0},
            {"id": "reac_02",  "zone": "hyperdrive_reactor", "pos": [38.0, 0.0, 9.5],   "yaw_deg": -40.0},
            {"id": "corr_01",  "zone": "corridors_medbay",   "pos": [-36.0, 0.0, 0.0],  "yaw_deg": 90.0},
            {"id": "corr_02",  "zone": "corridors_medbay",   "pos": [-46.5, 0.0, -18.0],"yaw_deg": 180.0},
            {"id": "bridge_01","zone": "bridge_command",     "pos": [0.0, 0.0, -30.0],  "yaw_deg": 0.0},
        ],
        "hangar_ships": [
            {"id": "venator_laat_port",   "model": "laat_gunship", "name": "501st LAAT/i Gunship (Port)",      "zone": "main_hangar", "pos": [-14.2, 0.0, +4.5],  "yaw_deg": 24.0},
            {"id": "venator_laat_stbd",   "model": "laat_gunship", "name": "501st LAAT/i Gunship (Starboard)", "zone": "main_hangar", "pos": [+14.2, 0.0, +6.5],  "yaw_deg": -32.0},
            {"id": "venator_eta2_anakin", "model": "eta2_anakin",  "name": "Anakin's Eta-2 (Yellow)",          "zone": "main_hangar", "pos": [-13.5, 0.0, +16.8], "yaw_deg": 162.0},
            {"id": "venator_eta2_obiwan", "model": "eta2_obiwan",  "name": "Obi-Wan's Eta-2 (Crimson)",        "zone": "main_hangar", "pos": [+12.5, 0.0, -7.8],  "yaw_deg": -155.0},
            {"id": "venator_eta2_ahsoka", "model": "eta2_ahsoka",  "name": "Ahsoka's Eta-2 (Crimson-White)",   "zone": "main_hangar", "pos": [-12.5, 0.0, -7.8],  "yaw_deg": 155.0},
            {"id": "venator_eta2_mace",   "model": "eta2_mace",    "name": "Mace Windu's Eta-2 (Amethyst)",    "zone": "main_hangar", "pos": [+14.0, 0.0, +17.5], "yaw_deg": -165.0},
            {"id": "venator_arc170_stbd", "model": "arc170_starfighter", "name": "Republic ARC-170 Starfighter (Starboard)", "zone": "main_hangar", "pos": [+15.4, 0.0, -16.6], "yaw_deg": 158.0},
            {"id": "venator_arc170_port", "model": "arc170_starfighter", "name": "Republic ARC-170 Starfighter (Port)",      "zone": "main_hangar", "pos": [-17.5, 0.0, -14.2], "yaw_deg": -125.0},
        ],
        "prop_anchors": [
            {"type": "venator_hyperdrive_core", "zone": "hyperdrive_reactor", "pos": [46.0, 0.0, 0.0],    "yaw_deg": 0.0,   "scale": 1.0},
            {"type": "venator_medical_pod",     "zone": "corridors_medbay",   "pos": [-59.0, 0.16, -14.0],"yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_medical_pod",     "zone": "corridors_medbay",   "pos": [-59.0, 0.16, -10.0],"yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_medical_pod",     "zone": "corridors_medbay",   "pos": [-59.0, 0.16, -6.0], "yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_holo_bridge_table","zone": "bridge_command",    "pos": [0.0, 5.48, -56.5],  "yaw_deg": 0.0,   "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [-8.8, 4.2, -49.5],  "yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [-8.8, 4.2, -45.75], "yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [-8.8, 4.2, -42.0],  "yaw_deg": 90.0,  "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [+8.8, 4.2, -49.5],  "yaw_deg": -90.0, "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [+8.8, 4.2, -45.75], "yaw_deg": -90.0, "scale": 1.0},
            {"type": "venator_control_console", "zone": "bridge_command",     "pos": [+8.8, 4.2, -42.0],  "yaw_deg": -90.0, "scale": 1.0},
            {"type": "clone_field_barricade",   "zone": "main_hangar",        "pos": [-4.2, 0.0, -14.2],  "yaw_deg": 12.0},
            {"type": "clone_field_barricade",   "zone": "main_hangar",        "pos": [+4.2, 0.0, -14.2],  "yaw_deg": -12.0},
            {"type": "clone_field_barricade",   "zone": "main_hangar",        "pos": [-5.4, 0.0, +11.8],  "yaw_deg": 170.0},
            {"type": "clone_field_barricade",   "zone": "main_hangar",        "pos": [+5.4, 0.0, +11.8],  "yaw_deg": -170.0},
            {"type": "republic_crate_tall",     "zone": "main_hangar",        "pos": [-23.8, 0.0, -14.5], "yaw_deg": 15.0},
            {"type": "republic_crate_low",      "zone": "main_hangar",        "pos": [-22.4, 0.0, -12.8], "yaw_deg": -8.0},
            {"type": "republic_crate_tall",     "zone": "main_hangar",        "pos": [+23.8, 0.0, -14.5], "yaw_deg": -15.0},
            {"type": "republic_crate_low",      "zone": "main_hangar",        "pos": [+22.4, 0.0, -12.8], "yaw_deg": 10.0},
            {"type": "republic_crate_low",      "zone": "main_hangar",        "pos": [-8.8, 0.0, +1.5],   "yaw_deg": 4.0},
            {"type": "republic_crate_tall",     "zone": "main_hangar",        "pos": [+8.8, 0.0, +1.5],   "yaw_deg": -6.0},
            {"type": "republic_crate_low",      "zone": "main_hangar",        "pos": [-24.5, 5.4, +4.0],  "yaw_deg": 0.0},
            {"type": "republic_crate_low",      "zone": "main_hangar",        "pos": [+24.5, 5.4, +4.0],  "yaw_deg": 0.0},
            {"type": "explosive_power_cell",    "zone": "main_hangar",        "pos": [-8.6, 0.0, -1.8],   "yaw_deg": 0.0},
            {"type": "explosive_power_cell",    "zone": "main_hangar",        "pos": [+8.6, 0.0, +9.8],   "yaw_deg": 0.0},
            {"type": "explosive_power_cell",    "zone": "main_hangar",        "pos": [0.0, 5.4, -20.6],   "yaw_deg": 0.0},
            {"type": "astromech_r2",            "zone": "main_hangar",        "pos": [-9.6, 0.0, -8.5],   "yaw_deg": 35.0},
            {"type": "astromech_r2_red",        "zone": "main_hangar",        "pos": [+9.6, 0.0, +14.8],  "yaw_deg": -145.0},
            {"type": "astromech_r2_gold",       "zone": "bridge_command",     "pos": [-15.5, 5.4, -36.2], "yaw_deg": 20.0},
            {"type": "republic_crate_low",      "zone": "hyperdrive_reactor", "pos": [36.5, 0.0, -7.2],   "yaw_deg": 30.0},
            {"type": "republic_crate_tall",     "zone": "hyperdrive_reactor", "pos": [36.5, 0.0, +7.2],   "yaw_deg": -30.0},
            {"type": "republic_crate_low",      "zone": "hyperdrive_reactor", "pos": [55.5, 0.0, -7.2],   "yaw_deg": -25.0},
            {"type": "clone_field_barricade",   "zone": "hyperdrive_reactor", "pos": [55.5, 0.0, +7.2],   "yaw_deg": 150.0},
            {"type": "explosive_power_cell",    "zone": "hyperdrive_reactor", "pos": [46.0, 0.0, -11.5],  "yaw_deg": 0.0},
            {"type": "explosive_power_cell",    "zone": "hyperdrive_reactor", "pos": [46.0, 5.4, +11.2],  "yaw_deg": 0.0},
            {"type": "astromech_r2_gold",       "zone": "hyperdrive_reactor", "pos": [30.2, 5.4, -8.0],   "yaw_deg": 90.0},
            {"type": "clone_field_barricade",   "zone": "corridors_medbay",   "pos": [-46.5, 0.0, -4.5],  "yaw_deg": 0.0},
            {"type": "republic_crate_low",      "zone": "corridors_medbay",   "pos": [-35.2, 0.0, +14.8], "yaw_deg": 22.0},
            {"type": "explosive_power_cell",    "zone": "corridors_medbay",   "pos": [-37.2, 0.0, +16.4], "yaw_deg": 0.0},
            {"type": "republic_crate_tall",     "zone": "bridge_command",     "pos": [-9.2, 0.0, -27.6],  "yaw_deg": 8.0},
            {"type": "republic_crate_low",      "zone": "bridge_command",     "pos": [+9.2, 0.0, -27.6],  "yaw_deg": -10.0},
        ],
        "dark_stealth_zones": [
            {"id": "aux_power_junction", "zone": "corridors_medbay", "min": [-42.0, 0.0, 8.0], "max": [-29.0, 5.0, 22.0], "light_level": 0.05, "flashlight_required": True},
            {"id": "aux_power_north_passage", "zone": "corridors_medbay", "min": [-36.5, 0.0, 2.5], "max": [-32.5, 4.8, 8.0], "light_level": 0.09, "flashlight_required": True},
            {"id": "bridge_lower_vestibule_shadows", "zone": "bridge_command", "min": [-18.0, 0.0, -34.0], "max": [18.0, 5.0, -26.0], "light_level": 0.14, "flashlight_required": False},
        ],
        "cover_anchors": [
            [-4.2, 0.0, -12.8], [4.2, 0.0, -12.8], [-5.4, 0.0, 10.4], [5.4, 0.0, 10.4],
            [-8.8, 0.0, 3.0], [8.8, 0.0, 3.0], [-14.0, 0.0, -2.0], [14.0, 0.0, -2.0],
            [-23.0, 0.0, -11.0], [23.0, 0.0, -11.0],
            [-24.2, 5.4, -6.0], [-24.2, 5.4, 6.0], [24.2, 5.4, -6.0], [24.2, 5.4, 6.0],
            [-8.0, 5.4, -21.5], [8.0, 5.4, -21.5],
            [-2.2, 5.4, -44.0], [2.2, 5.4, -44.0], [-2.2, 5.4, -52.0], [2.2, 5.4, -52.0],
            [-6.5, 4.2, -45.75], [6.5, 4.2, -45.75], [-15.8, 5.4, -46.0], [15.8, 5.4, -46.0],
            [35.0, 0.0, -6.0], [35.0, 0.0, 6.0], [56.5, 0.0, -6.0], [56.5, 0.0, 6.0],
            [46.0, 0.0, -13.0], [46.0, 0.0, 13.0], [30.2, 5.4, -8.5], [61.8, 5.4, 8.5],
            [-46.5, 0.0, -6.0], [-46.5, 0.0, 6.0], [-54.5, 0.0, -10.0], [-51.5, 0.0, 11.5],
            [-38.5, 0.0, 13.0], [-32.0, 0.0, 13.0], [-38.5, 0.0, 16.5], [-32.0, 0.0, 16.5],
        ],
        "patrol_waypoints": [
            {"zone": "main_hangar",        "pos": [0.0, 0.0, 16.0]},
            {"zone": "main_hangar",        "pos": [0.0, 0.0, 0.0]},
            {"zone": "main_hangar",        "pos": [0.0, 0.0, -14.0]},
            {"zone": "main_hangar",        "pos": [24.6, 5.4, 0.0]},
            {"zone": "main_hangar",        "pos": [-24.6, 5.4, 0.0]},
            {"zone": "main_hangar",        "pos": [0.0, 5.4, -22.5]},
            {"zone": "bridge_command",     "pos": [0.0, 5.4, -36.0]},
            {"zone": "bridge_command",     "pos": [0.0, 5.4, -50.0]},
            {"zone": "bridge_command",     "pos": [-8.8, 4.2, -45.5]},
            {"zone": "bridge_command",     "pos": [+8.8, 4.2, -45.5]},
            {"zone": "bridge_command",     "pos": [0.0, 0.0, -29.0]},
            {"zone": "hyperdrive_reactor", "pos": [35.0, 0.0, 0.0]},
            {"zone": "hyperdrive_reactor", "pos": [46.0, 0.0, -12.0]},
            {"zone": "hyperdrive_reactor", "pos": [56.0, 0.0, 0.0]},
            {"zone": "hyperdrive_reactor", "pos": [46.0, 5.4, -19.5]},
            {"zone": "hyperdrive_reactor", "pos": [46.0, 5.4, +19.5]},
            {"zone": "corridors_medbay",   "pos": [-36.0, 0.0, 0.0]},
            {"zone": "corridors_medbay",   "pos": [-46.5, 0.0, -10.0]},
            {"zone": "corridors_medbay",   "pos": [-55.0, 0.0, -10.0]},
            {"zone": "corridors_medbay",   "pos": [-46.5, 0.0, +12.0]},
            {"zone": "corridors_medbay",   "pos": [-53.5, 0.0, +11.5]},
            {"zone": "corridors_medbay",   "pos": [-35.5, 0.0, +15.0]},
            {"zone": "corridors_medbay",   "pos": [-30.0, 0.0, -30.0]},
        ],
        "jedi_hiding_spots": [
            {"id": "aux_power_nw_pillar",     "zone": "corridors_medbay",   "pos": [-39.8, 0.0, 10.2],  "ambush_dir": [0.7, 0.0, 0.7]},
            {"id": "aux_power_se_corner",     "zone": "corridors_medbay",   "pos": [-30.6, 0.0, 20.0],  "ambush_dir": [-0.7, 0.0, -0.7]},
            {"id": "detention_guard_shadow",  "zone": "corridors_medbay",   "pos": [-55.8, 0.0, 6.2],   "ambush_dir": [0.8, 0.0, 0.6]},
            {"id": "medbay_bacta_alcove",     "zone": "corridors_medbay",   "pos": [-57.2, 0.0, -16.0], "ambush_dir": [0.9, 0.0, 0.4]},
            {"id": "bridge_vestibule_alcove", "zone": "bridge_command",     "pos": [-16.6, 0.0, -27.4], "ambush_dir": [0.9, 0.0, -0.4]},
            {"id": "reactor_east_pipe_niche", "zone": "hyperdrive_reactor", "pos": [60.2, 0.0, -12.0],  "ambush_dir": [-0.8, 0.0, 0.6]},
            {"id": "hangar_sw_hull_alcove",   "zone": "main_hangar",        "pos": [-25.2, 0.0, -16.5], "ambush_dir": [0.8, 0.0, 0.6]},
        ],
        "high_ground_perches": [
            {"id": "hangar_north_gallery_c",  "zone": "main_hangar",        "pos": [0.0, 5.4, -21.2],   "drop_dir": [0.0, 0.0, 1.0]},
            {"id": "hangar_east_catwalk_mid", "zone": "main_hangar",        "pos": [23.5, 5.4, 0.0],    "drop_dir": [-1.0, 0.0, 0.0]},
            {"id": "hangar_west_catwalk_mid", "zone": "main_hangar",        "pos": [-23.5, 5.4, 0.0],   "drop_dir": [1.0, 0.0, 0.0]},
            {"id": "bridge_central_walkway",  "zone": "bridge_command",     "pos": [0.0, 5.4, -46.0],   "drop_dir": [0.0, 0.0, 1.0]},
            {"id": "bridge_vestibule_deck",   "zone": "bridge_command",     "pos": [0.0, 5.4, -30.0],   "drop_dir": [1.0, 0.0, 0.0]},
            {"id": "reactor_midring_west",    "zone": "hyperdrive_reactor", "pos": [40.8, 5.4, 0.0],    "drop_dir": [-1.0, 0.0, 0.0]},
            {"id": "reactor_midring_east",    "zone": "hyperdrive_reactor", "pos": [51.2, 5.4, 0.0],    "drop_dir": [1.0, 0.0, 0.0]},
            {"id": "reactor_north_gallery",   "zone": "hyperdrive_reactor", "pos": [46.0, 5.4, -19.2],  "drop_dir": [0.0, 0.0, 1.0]},
        ],
        "holomap_center": {"zone": "bridge_command", "pos": [0.0, 6.4, -56.5]},
        "camera_views": {
            "hangar":    {"pos": [-7.5, 4.6, -17.5],  "target": [0.5, 6.2, 26.0],     "fov": 72.0},
            "bridge":    {"pos": [0.0, 9.0, -36.8],   "target": [0.0, 7.2, -110.0],   "fov": 68.0},
            "reactor":   {"pos": [30.8, 7.4, 14.5],   "target": [46.0, 6.2, -2.0],    "fov": 68.0},
            "corridors": {"pos": [-46.2, 2.25, -18.5],"target": [-47.4, 2.05, 12.5],  "fov": 64.0},
            "vista":     {"pos": [58.0, 38.0, -96.0], "target": [-22.0, 12.0, -206.0],"fov": 58.0},
        },
    }


# =============================================================================
# Cinema-Grade Blender 5.3 EEVEE Verification Renders (5 Shots)
# =============================================================================

def _add_light_g(
    name: str,
    ltype: str,
    loc_g: tuple[float, float, float],
    color: tuple[float, float, float],
    energy: float,
    size: float = 1.5,
    aim_g: tuple[float, float, float] | None = None,
    cast_shadow: bool = True,
) -> bpy.types.Object:
    ldata = bpy.data.lights.new(name, type=ltype)
    ldata.color = color
    ldata.energy = energy
    ldata.use_shadow = cast_shadow
    if ltype == "POINT":
        ldata.shadow_soft_size = size
    elif ltype == "AREA":
        ldata.size = size
    elif ltype == "SUN":
        ldata.angle = math.radians(1.2)
    lobj = bpy.data.objects.new(name, ldata)
    lobj.location = g2b(*loc_g)
    if aim_g is not None:
        lobj.rotation_euler = (g2b(*aim_g) - lobj.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(lobj)
    return lobj


def _setup_compositor_bloom(scene: bpy.types.Scene, threshold: float = 1.10, strength: float = 0.25, size: float = 0.65) -> None:
    try:
        ng = bpy.data.node_groups.new("Venator_BloomComp", "CompositorNodeTree")
        scene.compositing_node_group = ng
        ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl = ng.nodes.new("CompositorNodeRLayers")
        gl = ng.nodes.new("CompositorNodeGlare")
        out = ng.nodes.new("NodeGroupOutput")
        gl.inputs["Type"].default_value = "Bloom"
        gl.inputs["Threshold"].default_value = threshold
        gl.inputs["Strength"].default_value = strength
        gl.inputs["Size"].default_value = size
        ng.links.new(rl.outputs["Image"], gl.inputs["Image"])
        ng.links.new(gl.outputs["Image"], out.inputs["Image"])
    except Exception as exc:
        print(f"[RENDER] Bloom setup skipped: {exc}")


def _setup_space_world_and_cam(
    cam_g: tuple[float, float, float],
    target_g: tuple[float, float, float],
    fov_deg: float = 66.0,
    exposure: float = 0.14,
    vol_density: float = 0.0,
    vol_color: tuple[float, float, float] = (0.35, 0.58, 0.88),
    vol_end: float = 70.0,
    bloom_strength: float = 0.26,
    starry_bg: bool = True,
) -> None:
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 900
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"

    ee = scene.eevee
    ee.taa_render_samples = 48
    ee.use_raytracing = True
    ee.use_shadows = True
    ee.shadow_resolution_scale = 1.0
    if hasattr(ee, "clamp_surface_direct"):
        ee.clamp_surface_direct = 14.0
    if hasattr(ee, "clamp_surface_indirect"):
        ee.clamp_surface_indirect = 3.5
    if vol_density > 0.0:
        ee.volumetric_start = 0.5
        ee.volumetric_end = vol_end
        ee.volumetric_samples = 48
        ee.use_volumetric_shadows = False

    avail_vt = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in avail_vt else "Filmic"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = exposure
    _setup_compositor_bloom(scene, threshold=1.10, strength=bloom_strength, size=0.65)

    world = bpy.data.worlds.new("DeepSpaceWorld")
    scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    w_out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    nt.links.new(bg.outputs["Background"], w_out.inputs["Surface"])

    if starry_bg:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        vor = nt.nodes.new("ShaderNodeTexVoronoi")
        vor.inputs["Scale"].default_value = 380.0
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.0
        ramp.color_ramp.elements[0].color = (1.0, 0.96, 0.90, 1.0)
        ramp.color_ramp.elements[1].position = 0.052
        ramp.color_ramp.elements[1].color = (0.001, 0.002, 0.006, 1.0)
        nt.links.new(tc.outputs["Generated"], vor.inputs["Vector"])
        nt.links.new(vor.outputs["Distance"], ramp.inputs["Fac"])
        nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
        bg.inputs["Strength"].default_value = 1.9
    else:
        bg.inputs["Color"].default_value = (0.002, 0.003, 0.006, 1.0)
        bg.inputs["Strength"].default_value = 0.14

    if vol_density > 0.0:
        vscat = nt.nodes.new("ShaderNodeVolumeScatter")
        vscat.inputs["Color"].default_value = (*vol_color, 1.0)
        vscat.inputs["Density"].default_value = vol_density
        vscat.inputs["Anisotropy"].default_value = 0.60
        nt.links.new(vscat.outputs["Volume"], w_out.inputs["Volume"])

    cam_data = bpy.data.cameras.new("VerifyCam")
    cam_data.lens_unit = "FOV"
    cam_data.angle = math.radians(fov_deg)
    cam_data.clip_start = 0.1
    cam_data.clip_end = 1800.0
    cam_obj = bpy.data.objects.new("VerifyCam", cam_data)
    cam_obj.location = g2b(*cam_g)
    cam_obj.rotation_euler = (g2b(*target_g) - cam_obj.location).to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj


def _import_glb_for_render(glb_path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    added = [o for o in bpy.data.objects if o not in before]
    for o in added:
        ln = o.name.lower()
        if "-colonly" in ln:
            o.hide_render = True
            o.hide_viewport = True
        if ln.startswith("fx_") or ln.startswith("distant_"):
            if hasattr(o, "visible_shadow"):
                o.visible_shadow = False
        if o.type == "MESH" and o.data:
            for mat in o.data.materials:
                if mat is None:
                    continue
                ml = mat.name.lower()
                if any(k in ml for k in ("magconfilm", "bridgeglass", "atmoglow")):
                    if hasattr(mat, "surface_render_method"):
                        mat.surface_render_method = "BLENDED"
                    mat.use_backface_culling = False
                    # For Planet Atmosphere Glow, apply true Fresnel grazing-angle falloff so the planet face stays razor-sharp!
                    if "atmoglow" in ml and mat.node_tree:
                        nt = mat.node_tree
                        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
                        if bsdf is not None:
                            lw = nt.nodes.new("ShaderNodeLayerWeight")
                            lw.inputs["Blend"].default_value = 0.35
                            pwr = nt.nodes.new("ShaderNodeMath")
                            pwr.operation = "POWER"
                            pwr.inputs[1].default_value = 3.2
                            mul = nt.nodes.new("ShaderNodeMath")
                            mul.operation = "MULTIPLY"
                            mul.inputs[1].default_value = 0.65
                            nt.links.new(lw.outputs["Facing"], pwr.inputs[0])
                            nt.links.new(pwr.outputs[0], mul.inputs[0])
                            nt.links.new(mul.outputs[0], bsdf.inputs["Alpha"])
    return added


def render_verification_shots(selected: set[str] | None = None) -> None:
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    all_shots = {"hangar", "bridge", "reactor", "corridors", "vista"}
    shots = all_shots if not selected else (all_shots & selected)

    # 1. Main Hangar Bay + Crimson Arches + Traffic Control Pods + Crystal-Clear Mag-Con Space Vista!
    if "hangar" in shots and (ENV_DIR / "venator_main_hangar.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_venator_hangar.png ...")
        clear_scene()
        _import_glb_for_render(ENV_DIR / "venator_main_hangar.glb")
        if (ENV_DIR / "venator_space_vista.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_space_vista.glb")
        if (ENV_DIR / "venator_hyperdrive_reactor.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_hyperdrive_reactor.glb")
        _setup_space_world_and_cam(
            cam_g=(-7.5, 4.6, -17.5),
            target_g=(0.5, 6.2, +26.0),
            fov_deg=72.0,
            exposure=0.14,
            vol_density=0.0,  # Zero space fog so planet & sister Venator shine razor-sharp!
            bloom_strength=0.26,
            starry_bg=True,
        )
        for lz in (-16.0, -4.0, +8.0, +19.0):
            _add_light_g(f"HangKey_{lz}", "AREA", (0.0, 20.2, lz), (0.86, 0.93, 1.0), 7500.0, 7.5, (0.0, 0.0, lz), cast_shadow=(lz == -4.0))
        _add_light_g("MagConCyanRim", "AREA", (0.0, 8.2, 24.5), (0.18, 0.78, 1.0), 5200.0, 12.0, (0.0, 3.0, 0.0), cast_shadow=False)
        for sx in (-22.5, +22.5):
            for pz in (-6.0, +10.0):
                _add_light_g(f"PodWarm_{sx}_{pz}", "POINT", (sx, 11.4, pz), (1.0, 0.70, 0.30), 1600.0, 1.8, cast_shadow=False)
        _add_light_g("OrbitalSun", "SUN", (0, 200, 0), (1.0, 0.94, 0.85), 4.2, aim_g=(+120, -60, +320), cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_venator_hangar.png")
        bpy.ops.render.render(write_still=True)

    # 2. Twin-Pit Command Bridge + 5-Bay Crystal-Clear Viewport + Forward Crimson Venator Bow & Sister Cruisers!
    if "bridge" in shots and (ENV_DIR / "venator_bridge_command.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_venator_bridge.png ...")
        clear_scene()
        _import_glb_for_render(ENV_DIR / "venator_bridge_command.glb")
        if (ENV_DIR / "venator_space_vista.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_space_vista.glb")
        _setup_space_world_and_cam(
            cam_g=(0.0, 9.0, -36.8),
            target_g=(0.0, 7.2, -110.0),
            fov_deg=68.0,
            exposure=0.14,
            vol_density=0.0,  # Zero fog so Venator Bow & Sister Cruisers are crystal-clear!
            bloom_strength=0.25,
            starry_bg=True,
        )
        for lz in (-38.0, -47.0, -56.0):
            _add_light_g(f"BridgeCeil_{lz}", "AREA", (0.0, 13.5, lz), (0.82, 0.90, 1.0), 1850.0, 5.2, (0.0, 5.4, lz), cast_shadow=(lz == -47.0))
        for side in (-1.0, +1.0):
            for pz in (-50.0, -42.5):
                _add_light_g(f"PitGlow_{side}_{pz}", "POINT", (side * 8.8, 5.2, pz), (0.14, 0.72, 1.0), 520.0, 1.6, cast_shadow=False)
            _add_light_g(f"SideWalk_{side}", "POINT", (side * 15.8, 8.4, -46.0), (0.78, 0.86, 1.0), 460.0, 2.0, cast_shadow=False)
        _add_light_g("DaisHolo", "POINT", (0.0, 7.0, -56.5), (0.18, 0.78, 1.0), 680.0, 1.4, cast_shadow=False)
        _add_light_g("BowSun", "SUN", (0, 200, 0), (1.0, 0.95, 0.88), 3.8, aim_g=(-90, -110, -160), cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_venator_bridge.png")
        bpy.ops.render.render(write_still=True)

    # 3. Moody Industrial Hyperdrive Generator & Main Reactor Hall!
    if "reactor" in shots and (ENV_DIR / "venator_hyperdrive_reactor.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_venator_reactor.png ...")
        clear_scene()
        _import_glb_for_render(ENV_DIR / "venator_hyperdrive_reactor.glb")
        if (ENV_DIR / "venator_main_hangar.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_main_hangar.glb")
        _setup_space_world_and_cam(
            cam_g=(30.8, 7.4, +14.8),
            target_g=(46.5, 6.4, -1.5),
            fov_deg=68.0,
            exposure=0.14,
            vol_density=0.0020,
            vol_color=(0.24, 0.58, 0.92),
            vol_end=55.0,
            bloom_strength=0.28,
            starry_bg=False,
        )
        _add_light_g("CoreMid", "POINT", (46.0, 6.2, 0.0), (0.14, 0.76, 1.0), 5800.0, 2.4, cast_shadow=True)
        _add_light_g("CoreLow", "POINT", (46.0, 1.8, 0.0), (0.12, 0.72, 1.0), 2600.0, 1.8, cast_shadow=False)
        _add_light_g("CoreHigh", "POINT", (46.0, 14.5, 0.0), (0.28, 0.80, 1.0), 4200.0, 3.0, cast_shadow=False)
        for lx, lz in ((34.0, -14.0), (58.0, -14.0), (58.0, +14.0), (34.0, +14.0)):
            _add_light_g(f"ShaftTop_{lx}_{lz}", "AREA", (lx, 18.6, lz), (0.82, 0.90, 1.0), 2200.0, 4.2, (46.0, 2.0, 0.0), cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_venator_reactor.png")
        bpy.ops.render.render(write_still=True)

    # 4. Angled Gunmetal Corridors, Clone Medbay & Glowing Crimson Detention Bars!
    if "corridors" in shots and (ENV_DIR / "venator_corridors_medbay.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_venator_corridors.png ...")
        clear_scene()
        _import_glb_for_render(ENV_DIR / "venator_corridors_medbay.glb")
        if (ENV_DIR / "venator_main_hangar.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_main_hangar.glb")
        _setup_space_world_and_cam(
            cam_g=(-46.2, 2.25, -18.5),
            target_g=(-47.4, 2.05, +12.5),
            fov_deg=64.0,
            exposure=0.14,
            vol_density=0.0018,
            vol_color=(0.52, 0.58, 0.68),
            vol_end=45.0,
            bloom_strength=0.28,
            starry_bg=False,
        )
        for lz in (-16.0, -8.0, 0.0, +8.0, +15.0):
            _add_light_g(f"SpineCeil_{lz}", "POINT", (-46.5, 4.2, lz), (0.90, 0.95, 1.0), 380.0, 1.2, cast_shadow=(lz == -8.0))
        _add_light_g("MedbayBright1", "AREA", (-55.0, 4.6, -10.0), (0.76, 0.95, 1.0), 2800.0, 4.5, (-55.0, 0.0, -10.0), cast_shadow=True)
        _add_light_g("MedbayCyan", "POINT", (-58.0, 2.2, -10.0), (0.20, 0.85, 1.0), 950.0, 1.4, cast_shadow=False)
        _add_light_g("DetentionAlcove1", "POINT", (-47.8, 1.8, -3.5), (1.0, 0.12, 0.08), 520.0, 1.0, cast_shadow=False)
        _add_light_g("DetentionAlcove2", "POINT", (-47.8, 1.8, +4.0), (1.0, 0.12, 0.08), 580.0, 1.0, cast_shadow=False)
        _add_light_g("DetentionRed1", "POINT", (-55.0, 2.4, +12.0), (1.0, 0.14, 0.10), 1500.0, 1.8, cast_shadow=False)
        _add_light_g("EntryFill", "POINT", (-36.0, 3.6, 0.0), (0.85, 0.92, 1.0), 650.0, 1.5, cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_venator_corridors.png")
        bpy.ops.render.render(write_still=True)

    # 5. Exterior Venator Bow Hull, DBY-827 Turrets & Twin-Tower Sister Armada!
    if "vista" in shots and (ENV_DIR / "venator_space_vista.glb").exists():
        print("\n[RENDER] Rendering 1600x900 _renders/env_venator_vista.png ...")
        clear_scene()
        _import_glb_for_render(ENV_DIR / "venator_space_vista.glb")
        if (ENV_DIR / "venator_bridge_command.glb").exists():
            _import_glb_for_render(ENV_DIR / "venator_bridge_command.glb")
        _setup_space_world_and_cam(
            cam_g=(+58.0, 38.0, -96.0),
            target_g=(-22.0, 12.0, -206.0),
            fov_deg=58.0,
            exposure=0.14,
            vol_density=0.0,
            bloom_strength=0.28,
            starry_bg=True,
        )
        _add_light_g("OrbitalSunKey", "SUN", (0, 200, 0), (1.0, 0.95, 0.88), 4.2, aim_g=(-120, -90, -140), cast_shadow=True)
        _add_light_g("PlanetBounce", "SUN", (0, -200, 0), (0.28, 0.56, 0.95), 0.75, aim_g=(40, 100, -60), cast_shadow=False)
        bpy.context.scene.render.filepath = str(RENDERS_DIR / "env_venator_vista.png")
        bpy.ops.render.render(write_still=True)


# =============================================================================
# Main CLI Entrypoint
# =============================================================================

def parse_args() -> argparse.Namespace:
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Build Order 66 Venator-Class Star Destroyer 5-Zone Map")
    parser.add_argument("--only", type=str, default="", help="Comma-separated subset: hangar,bridge,reactor,corridors,vista,layout")
    parser.add_argument("--skip-renders", action="store_true", help="Skip Blender EEVEE verification renders")
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)

    all_targets = {"hangar", "bridge", "reactor", "corridors", "vista", "layout"}
    targets = {t.strip() for t in args.only.split(",") if t.strip()} if args.only else all_targets

    stats: dict[str, dict] = {}

    with tempfile.TemporaryDirectory(prefix="order66_venator_tex_") as tmp_str:
        tex = VenatorTextureLibrary(Path(tmp_str) / "pbr")
        if targets & {"hangar", "bridge", "reactor", "corridors", "vista"}:
            tex.generate_all()

        if "hangar" in targets:
            mb, tris = build_main_hangar(tex)
            stats["venator_main_hangar.glb"] = {"size_mb": round(mb, 2), "tris": tris, "cap": MAX_ZONE_MB}
        if "bridge" in targets:
            mb, tris = build_bridge_command(tex)
            stats["venator_bridge_command.glb"] = {"size_mb": round(mb, 2), "tris": tris, "cap": MAX_ZONE_MB}
        if "reactor" in targets:
            mb, tris = build_hyperdrive_reactor(tex)
            stats["venator_hyperdrive_reactor.glb"] = {"size_mb": round(mb, 2), "tris": tris, "cap": MAX_ZONE_MB}
        if "corridors" in targets:
            mb, tris = build_corridors_medbay(tex)
            stats["venator_corridors_medbay.glb"] = {"size_mb": round(mb, 2), "tris": tris, "cap": MAX_ZONE_MB}
        if "vista" in targets:
            mb, tris = build_space_vista(tex)
            stats["venator_space_vista.glb"] = {"size_mb": round(mb, 2), "tris": tris, "cap": MAX_VISTA_MB}

        if "layout" in targets:
            manifest = build_venator_layout_manifest()
            layout_path = ENV_DIR / "venator_layout.json"
            layout_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            print(
                f"\n[LAYOUT] Wrote {layout_path.name} (v{manifest['version']}): "
                f"{len(manifest['jedi_spawns'])} Jedi spawns, "
                f"{len(manifest['trooper_spawns'])} Trooper spawns, "
                f"{len(manifest['hangar_ships'])} Hangar ships, "
                f"{len(manifest['prop_anchors'])} Prop anchors, "
                f"{len(manifest['cover_anchors'])} Cover anchors, "
                f"{len(manifest['patrol_waypoints'])} Patrol waypoints."
            )

        if not args.skip_renders:
            sel = {t for t in targets if t in {"hangar", "bridge", "reactor", "corridors", "vista"}} if args.only else None
            render_verification_shots(sel)

    print("\n" + "=" * 78)
    print("ORDER 66 VENATOR-CLASS STAR DESTROYER 5-ZONE BUILD SUMMARY")
    print("=" * 78)
    budget_ok = True
    for fname, info in stats.items():
        status = "OK" if info["size_mb"] <= info["cap"] else "OVER CAP!"
        if info["size_mb"] > info["cap"]:
            budget_ok = False
        print(f"  {fname:<34} {info['size_mb']:6.2f} MB (cap {info['cap']:4.1f} MB) | {info['tris']:8,} tris | {status}")
    print("=" * 78)

    if not budget_ok:
        raise RuntimeError("One or more Venator GLBs exceeded the size cap!")


if __name__ == "__main__":
    main()
