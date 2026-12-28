#!/usr/bin/env python3
"""
Order 66: Fall of the Temple — Film-Reference Episode III Togruta Jedi Head Sculptor (v2).

Builds `assets/characters/jedi_heads/head_togruta.glb` matching the approved turnaround
reference (`ref_togruta_turnaround_1798450286172.jpg`) using Blender 5.3:
  1. Imports MakeHuman `head_mh_female_caucasian.glb`, keeps `Head_togruta`, SINGLE combined
     `Eyes_togruta` (warm hazel-brown iris), `Eyelashes_togruta`, and dark `MH_NeckCap_togruta`;
     deletes human `Eyebrows_mh_female_caucasian`.
  2. Sculpts ONE seamless, watertight organic `Togruta_HeadCrown` (Cranial Mantle + Twin
     Swept-Back Montrals + Twin Anterior Chest Lekku + Central Dorsal Back Lekku) via
     multi-volume Blender Voxel Remesh fusion + exact facial-window boolean carving +
     tip-preserving Laplacian smoothing + BVH anatomical safety polish + Decimate (~13.5k tris)
     + Weighted Normals + harmonic-relaxed seam-free analytical `(U, V)` mapping
     (`V: 0 brow -> 1 tips`, zero blocky Voronoi jumps!).
  3. Sculpts a bold, regal multi-layered beveled antique-bronze & carved-ivory Akul-tooth
     brow circlet (`Togruta_Circlet` + `Togruta_AkulTeeth`) BVH-conformed tightly along the
     high pointed Gothic forehead hairline with a prominent faceted teardrop ivory centerpiece,
     6 sculpted curved predator Akul fangs (all strictly Z >= +0.145m), continuous strip-UV
     engraved bronze filigree rails, and sleek beveled ivory/bronze temple side-clasps.
  4. Automatically wires `scratch/v1320_togruta_tex/*.png` PBR maps (preserving crisp 1024px
     Base Color maps and lossless 512px PNG normal/roughness maps so GLB stays cleanly <= 4.0 MB
     with `export_image_format="AUTO"`), and saves `scratch/togruta_sculpt_base.blend`.
  5. Verifies ALL hard geometric invariants via `BVHTree` (0 face/eye/brow intrusions,
     100% scalp coverage, 100% ear enclosure, tight circlet fit, 0 female chest clip) and
     renders a full-frame 4-panel EEVEE studio close-up audit (`Front`, `3/4 Left`,
     `Side Profile`, `Rear 3/4`).
"""

from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageFilter

# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

REPO = Path(r"C:\Users\roese\Documents\Modding\order66")
HEADS_DIR = REPO / "assets" / "characters" / "jedi_heads"
BASE_HEAD_GLB = HEADS_DIR / "head_mh_female_caucasian.glb"
OUT_GLB = HEADS_DIR / "head_togruta.glb"
BODY_FEMALE_GLB = REPO / "assets" / "characters" / "jedi_body_female.glb"

BRAIN_DIR = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82"
)
SCRATCH_DIR = BRAIN_DIR / "scratch"
PAINTER_TEX_DIR = SCRATCH_DIR / "v1320_togruta_tex"
SCULPT_BLEND_OUT = SCRATCH_DIR / "togruta_sculpt_base.blend"
AUDIT_IMG_OUT = SCRATCH_DIR / "togruta_sculpt_audit.png"
LOCAL_TEX_CACHE = SCRATCH_DIR / "_togruta_sculpt_tex_cache"

HEAD_PIVOT_BLENDER = Vector((-0.00043, 0.05095, 1.57852))
MAX_GLB_MB = 4.0
TARGET_CROWN_TRIS = 13600

for _d in (HEADS_DIR, SCRATCH_DIR, LOCAL_TEX_CACHE):
    _d.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# General Blender Scene & Mesh Helpers
# ---------------------------------------------------------------------------

def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_active(obj: bpy.types.Object) -> None:
    for o in bpy.data.objects:
        o.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def apply_modifiers_eval(obj: bpy.types.Object) -> bpy.types.Object:
    """Evaluate all modifiers cleanly in background mode and bake into obj.data."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(depsgraph)
    new_mesh = bpy.data.meshes.new_from_object(eo, preserve_all_data_layers=True, depsgraph=depsgraph)
    old_mesh = obj.data
    obj.modifiers.clear()
    obj.data = new_mesh
    if old_mesh.users == 0:
        bpy.data.meshes.remove(old_mesh)
    return obj


def set_smooth_shading(obj: bpy.types.Object) -> None:
    me = obj.data
    if len(me.polygons) > 0:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()


def build_bvh(obj: bpy.types.Object) -> BVHTree:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.transform(bm, matrix=obj.matrix_world, verts=bm.verts)
    bvh = BVHTree.FromBMesh(bm)
    bm.free()
    return bvh


def mesh_tri_count(obj: bpy.types.Object) -> int:
    me = obj.data
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def catmull_rom_chain(pts: list[Vector], samples_per_seg: int = 8) -> list[Vector]:
    n = len(pts)
    if n < 2:
        return list(pts)
    ext = [pts[0] + (pts[0] - pts[1])] + list(pts) + [pts[-1] + (pts[-1] - pts[-2])]
    out: list[Vector] = []
    for i in range(n - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        steps = samples_per_seg if i < n - 2 else samples_per_seg + 1
        for k in range(steps):
            t = k / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            p = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(p)
    return out


def catmull_rom_scalar(vals: list[float], samples_per_seg: int = 8) -> list[float]:
    n = len(vals)
    if n < 2:
        return list(vals)
    ext = [vals[0] + (vals[0] - vals[1])] + list(vals) + [vals[-1] + (vals[-1] - vals[-2])]
    out: list[float] = []
    for i in range(n - 1):
        v0, v1, v2, v3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        steps = samples_per_seg if i < n - 2 else samples_per_seg + 1
        for k in range(steps):
            t = k / float(samples_per_seg)
            t2 = t * t
            t3 = t2 * t
            v = 0.5 * (
                (2.0 * v1)
                + (-v0 + v2) * t
                + (2.0 * v0 - 5.0 * v1 + 4.0 * v2 - v3) * t2
                + (-v0 + 3.0 * v1 - 3.0 * v2 + v3) * t3
            )
            out.append(max(0.0012, v))
    return out


def compute_transport_frames(
    pts: list[Vector], init_side: Vector
) -> list[tuple[Vector, Vector, Vector]]:
    n = len(pts)
    frames: list[tuple[Vector, Vector, Vector]] = []
    prev_t: Vector | None = None
    prev_n: Vector | None = None
    for i in range(n):
        if i == 0:
            tang = (pts[1] - pts[0]).normalized()
        elif i == n - 1:
            tang = (pts[-1] - pts[-2]).normalized()
        else:
            tang = (pts[i + 1] - pts[i - 1]).normalized()
        if prev_t is None:
            side = init_side - tang * init_side.dot(tang)
            if side.length < 1e-5:
                side = Vector((1.0, 0.0, 0.0))
                side = side - tang * side.dot(tang)
            side.normalize()
        else:
            rot_q = prev_t.rotation_difference(tang)
            side = rot_q @ prev_n
            side = (side - tang * side.dot(tang)).normalized()
        fwd = tang.cross(side).normalized()
        side = fwd.cross(tang).normalized()
        frames.append((tang, side, fwd))
        prev_t, prev_n = tang, side
    return frames


def add_closed_organic_loft(
    bm: bmesh.types.BMesh,
    ctrl_pts: list[Vector],
    ctrl_rx: list[float],
    ctrl_ry: list[float],
    init_side: Vector,
    segs: int = 36,
    samples_per_seg: int = 7,
    cap_start_dome: bool = True,
    cap_end_tip: bool = True,
    egg_bias: float = 0.0,
    write_axial_uvs: bool = False,
) -> tuple[list[Vector], list[float], list[tuple[Vector, Vector, Vector]]]:
    """
    Create a watertight closed organic spline-tube with smooth rounded start/tip caps.
    Optionally writes clean (U=circumferential, V=0 root -> 1 tip) UVs directly into bm.
    """
    pts = catmull_rom_chain(ctrl_pts, samples_per_seg)
    rxs = catmull_rom_scalar(ctrl_rx, samples_per_seg)
    rys = catmull_rom_scalar(ctrl_ry, samples_per_seg)
    frames = compute_transport_frames(pts, init_side)

    ring_pts: list[Vector] = []
    ring_rx: list[float] = []
    ring_ry: list[float] = []
    ring_fr: list[tuple[Vector, Vector, Vector]] = []

    if cap_start_dome:
        t0, _, _ = frames[0]
        r_dome = 0.50 * min(rxs[0], rys[0])
        for k in (0.85, 0.45):
            ang = k * (math.pi * 0.5)
            ring_pts.append(pts[0] - t0 * (r_dome * math.sin(ang)))
            c = math.cos(ang)
            ring_rx.append(max(0.002, rxs[0] * c))
            ring_ry.append(max(0.002, rys[0] * c))
            ring_fr.append(frames[0])

    ring_pts.extend(pts)
    ring_rx.extend(rxs)
    ring_ry.extend(rys)
    ring_fr.extend(frames)

    if cap_end_tip:
        tn, _, _ = frames[-1]
        r_tip = max(0.0022, 0.5 * (rxs[-1] + rys[-1]))
        for frac, scale in ((0.45, 0.68), (0.82, 0.30)):
            ring_pts.append(pts[-1] + tn * (r_tip * 2.2 * frac))
            ring_rx.append(max(0.0008, rxs[-1] * scale))
            ring_ry.append(max(0.0008, rys[-1] * scale))
            ring_fr.append(frames[-1])

    rings: list[list[bmesh.types.BMVert]] = []
    for p, rx, ry, (t, s, f) in zip(ring_pts, ring_rx, ring_ry, ring_fr):
        ring: list[bmesh.types.BMVert] = []
        for j in range(segs):
            a = (j / float(segs)) * math.tau
            ca = math.cos(a)
            sa = math.sin(a)
            r_mod = 1.0 + egg_bias * sa * (0.25 + 0.75 * ca * ca)
            co = p + s * (ca * rx * r_mod) + f * (sa * ry)
            ring.append(bm.verts.new(co))
        rings.append(ring)

    uv_layer = bm.loops.layers.uv.verify() if write_axial_uvs else None
    n_r = len(rings)

    for i in range(n_r - 1):
        r0, r1 = rings[i], rings[i + 1]
        v0 = i / float(max(n_r - 1, 1))
        v1 = (i + 1) / float(max(n_r - 1, 1))
        for j in range(segs):
            jn = (j + 1) % segs
            try:
                bf = bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                if uv_layer is not None:
                    u0 = j / float(segs)
                    u1 = (j + 1) / float(segs)
                    for lp, uv_c in zip(bf.loops, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                        lp[uv_layer].uv = uv_c
            except ValueError:
                pass

    t0, _, _ = ring_fr[0]
    p_start = ring_pts[0] - t0 * (0.30 * min(ring_rx[0], ring_ry[0]))
    v_start = bm.verts.new(p_start)
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bf = bm.faces.new((v_start, rings[0][jn], rings[0][j]))
            if uv_layer is not None:
                u0 = j / float(segs)
                u1 = (j + 1) / float(segs)
                for lp, uv_c in zip(bf.loops, ((0.5 * (u0 + u1), 0.0), (u1, 0.0), (u0, 0.0))):
                    lp[uv_layer].uv = uv_c
        except ValueError:
            pass

    tn, _, _ = ring_fr[-1]
    p_end = ring_pts[-1] + tn * (0.70 * max(0.0014, min(ring_rx[-1], ring_ry[-1])))
    v_end = bm.verts.new(p_end)
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bf = bm.faces.new((rings[-1][j], rings[-1][jn], v_end))
            if uv_layer is not None:
                u0 = j / float(segs)
                u1 = (j + 1) / float(segs)
                for lp, uv_c in zip(bf.loops, ((u0, 1.0), (u1, 1.0), (0.5 * (u0 + u1), 1.0))):
                    lp[uv_layer].uv = uv_c
        except ValueError:
            pass

    avg_r = [0.5 * (a + b) for a, b in zip(rxs, rys)]
    return pts, avg_r, frames


# ---------------------------------------------------------------------------
# Procedural Texture Utilities & Painter Texture Resolver (Sized for <= 4 MB GLB!)
# ---------------------------------------------------------------------------

def _hash2(ix: np.ndarray, iy: np.ndarray, seed: int = 0) -> np.ndarray:
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = ix.astype(np.uint32) * np.uint32(374761393) + iy.astype(np.uint32) * np.uint32(668265263) + s
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def fbm2_tileable(res: int, freq: int = 8, octaves: int = 5, seed: int = 11) -> np.ndarray:
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    f = float(freq)
    for o in range(octaves):
        p = int(round(f))
        x = xx * p
        y = yy * p
        ix = np.floor(x).astype(np.int32) % p
        iy = np.floor(y).astype(np.int32) % p
        ix1 = (ix + 1) % p
        iy1 = (iy + 1) % p
        fx = x - np.floor(x)
        fy = y - np.floor(y)
        ux = fx * fx * (3.0 - 2.0 * fx)
        uy = fy * fy * (3.0 - 2.0 * fy)
        a = _hash2(ix, iy, seed + o * 37)
        b = _hash2(ix1, iy, seed + o * 37)
        c = _hash2(ix, iy1, seed + o * 37)
        d = _hash2(ix1, iy1, seed + o * 37)
        n = (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy
        acc += amp * n
        norm += amp
        amp *= 0.5
        f *= 2.0
    return acc / max(norm, 1e-6)


def height_to_normal_png(h: np.ndarray, strength: float, out_path: Path) -> Path:
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    nx = -gx * strength
    ny = gy * strength
    nz = np.ones_like(h)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([nx * inv * 0.5 + 0.5, ny * inv * 0.5 + 0.5, nz * inv * 0.5 + 0.5], axis=2)
    Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(out_path, optimize=True)
    return out_path


def save_rgb_png(arr: np.ndarray, path: Path) -> Path:
    Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(path, optimize=True)
    return path


def save_gray_png(arr: np.ndarray, path: Path) -> Path:
    Image.fromarray((np.clip(arr, 0.0, 1.0) * 255.0).astype(np.uint8), "L").save(path, optimize=True)
    return path


def _find_tex(stem: str) -> Path | None:
    for ext in (".png", ".jpg", ".jpeg"):
        p = PAINTER_TEX_DIR / f"{stem}{ext}"
        if p.exists() and p.stat().st_size > 1024:
            return p
    return None


def _prepare_tex_for_glb(src: Path | None, max_res: int, tag: str, as_jpeg: bool = False) -> Path | None:
    """
    Prepare a texture cleanly into LOCAL_TEX_CACHE without modifying the painter's originals:
      - Normal maps & roughness maps stay 100% lossless PNG (never JPEG-compressed normals!).
      - Base Color maps can stay crisp 1024px PNG (or high-quality JPEG if needed to stay < 4 MB).
    """
    if src is None or not src.exists():
        return None
    im = Image.open(src)
    w, h = im.size
    if max(w, h) > max_res:
        scale = max_res / float(max(w, h))
        im = im.resize((max(4, int(round(w * scale))), max(4, int(round(h * scale)))), Image.Resampling.LANCZOS)
    if as_jpeg:
        out = LOCAL_TEX_CACHE / f"glb_{tag}.jpg"
        im.convert("RGB").save(out, format="JPEG", quality=92, optimize=True)
        return out
    out = LOCAL_TEX_CACHE / f"glb_{tag}.png"
    im.save(out, format="PNG", optimize=True, compress_level=9)
    return out


def generate_fallback_lekku_textures() -> dict[str, Path]:
    res = 1024
    yy_img, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    v = 1.0 - yy_img
    u = xx

    n_macro = fbm2_tileable(res, 6, 4, 401)
    n_med = fbm2_tileable(res, 16, 4, 419)
    n_fine = fbm2_tileable(res, 64, 3, 433)
    n_warp = fbm2_tileable(res, 8, 4, 457)

    phase = v * 7.8 + 0.24 * np.cos(u * math.tau) + (n_warp - 0.5) * 0.95 + (n_med - 0.5) * 0.35
    wave = 0.5 + 0.5 * np.sin(phase * math.tau)
    thresh = 0.56 - 0.08 * np.clip(v * 1.4, 0.0, 1.0) + (n_macro - 0.5) * 0.14
    stripe_mask = np.clip((wave - thresh) * 6.5, 0.0, 1.0)
    tip_fade = np.clip((v - 0.78) / 0.20, 0.0, 1.0) ** 1.45

    ivory_col = np.array([0.85, 0.77, 0.68], dtype=np.float32)[None, None, :] * (0.88 + 0.18 * n_macro[:, :, None])
    slate_col = np.array([0.24, 0.29, 0.39], dtype=np.float32)[None, None, :] * (0.85 + 0.25 * n_med[:, :, None])
    tip_col = np.array([0.21, 0.24, 0.31], dtype=np.float32)[None, None, :]

    col = ivory_col * (1.0 - stripe_mask[:, :, None]) + slate_col * stripe_mask[:, :, None]
    col = col * (1.0 - tip_fade[:, :, None]) + tip_col * tip_fade[:, :, None]

    bc_path = save_rgb_png(col, LOCAL_TEX_CACHE / "placeholder_lekku_bc.png")
    r_path = save_gray_png(np.clip(0.58 + 0.12 * n_fine, 0.38, 0.76), LOCAL_TEX_CACHE / "placeholder_lekku_r.png")
    n_512 = fbm2_tileable(512, 32, 3, 433)
    n_path = height_to_normal_png(n_512, 1.6, LOCAL_TEX_CACHE / "placeholder_lekku_n.png")
    return {"bc": bc_path, "r": r_path, "n": n_path}


def generate_fallback_bronze_and_ivory_textures() -> dict[str, Path]:
    """Compact 512px fallback bronze & 256px ivory maps (used only when painter maps missing)."""
    res = 512
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    out: dict[str, Path] = {}

    nb1 = fbm2_tileable(res, 8, 4, 601)
    nb2 = fbm2_tileable(res, 32, 3, 617)
    patina = np.clip((nb1 - 0.42) * 2.2, 0.0, 1.0)
    b_col = np.array([0.58, 0.48, 0.30], dtype=np.float32)[None, None, :] * (1.0 - patina[:, :, None] * 0.45) + \
            np.array([0.26, 0.22, 0.15], dtype=np.float32)[None, None, :] * (patina[:, :, None] * 0.45)
    out["bronze_bc"] = save_rgb_png(b_col, LOCAL_TEX_CACHE / "fb_bronze_bc.png")
    out["bronze_r"] = save_gray_png(np.clip(0.30 + 0.24 * patina, 0.20, 0.64), LOCAL_TEX_CACHE / "fb_bronze_r.png")
    out["bronze_n"] = height_to_normal_png(0.6 * nb2 + 0.4 * nb1, 1.8, LOCAL_TEX_CACHE / "fb_bronze_n.png")

    r_iv = 256
    yy_i, xx_i = np.mgrid[0:r_iv, 0:r_iv].astype(np.float32) / float(r_iv)
    ni1 = fbm2_tileable(r_iv, 8, 4, 701)
    striations = 0.5 + 0.5 * np.sin(xx_i * math.tau * 28.0 + ni1 * 2.5)
    v = 1.0 - yy_i
    root_tint = np.clip(1.0 - v * 1.5, 0.0, 1.0)
    i_col = np.array([0.93, 0.89, 0.79], dtype=np.float32)[None, None, :] * (1.0 - root_tint[:, :, None] * 0.45) + \
            np.array([0.62, 0.53, 0.38], dtype=np.float32)[None, None, :] * (root_tint[:, :, None] * 0.45)
    out["ivory_bc"] = save_rgb_png(i_col, LOCAL_TEX_CACHE / "fb_ivory_bc.png")
    out["ivory_r"] = save_gray_png(np.clip(0.32 + 0.16 * root_tint, 0.22, 0.56), LOCAL_TEX_CACHE / "fb_ivory_r.png")
    out["ivory_n"] = height_to_normal_png(0.55 * ni1 + 0.45 * striations, 1.1, LOCAL_TEX_CACHE / "fb_ivory_n.png")
    return out


def generate_fallback_face_texture(head_obj: bpy.types.Object) -> dict[str, Path]:
    skin_img = None
    if head_obj.data.materials and head_obj.data.materials[0].node_tree:
        for nd in head_obj.data.materials[0].node_tree.nodes:
            if nd.type == "TEX_IMAGE" and nd.image is not None and "_n" not in nd.image.name.lower():
                skin_img = nd.image
                break
    if skin_img is not None:
        w, h = skin_img.size[0], skin_img.size[1]
        rgb = np.array(skin_img.pixels[:], dtype=np.float32).reshape((h, w, 4))[:, :, :3]
    else:
        w, h = 1024, 1024
        rgb = np.full((h, w, 3), 0.72, dtype=np.float32)

    lum = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    shade = np.clip(lum / max(float(np.percentile(lum, 82)), 0.35), 0.18, 1.25)
    out_rgb = np.stack([
        np.clip(0.76 * (shade ** 0.88), 0.0, 1.0),
        np.clip(0.35 * (shade ** 1.05), 0.0, 1.0),
        np.clip(0.20 * (shade ** 1.18), 0.0, 1.0),
    ], axis=2)
    bc_path = save_rgb_png(np.flipud(out_rgb), LOCAL_TEX_CACHE / "placeholder_face_bc.png")
    n_skin = fbm2_tileable(512, 48, 3, 509)
    r_path = save_gray_png(np.clip(0.48 + 0.10 * n_skin, 0.36, 0.62), LOCAL_TEX_CACHE / "placeholder_face_r.png")
    n_path = height_to_normal_png(n_skin, 0.75, LOCAL_TEX_CACHE / "placeholder_face_n.png")
    return {"bc": bc_path, "r": r_path, "n": n_path}


def warm_recolor_eye_texture(eye_obj: bpy.types.Object) -> Path | None:
    """
    Transform MakeHuman bright blue iris into soulful deep warm dark-brown / hazel-amber eyes
    matching `ref_togruta_turnaround_1798450286172.jpg` while keeping crisp bright white sclera!
    """
    custom_eye = _find_tex("togruta_eye_bc")
    if custom_eye is not None:
        return _prepare_tex_for_glb(custom_eye, 256, "eye_bc")

    eye_img = None
    if eye_obj.data.materials and eye_obj.data.materials[0].node_tree:
        for nd in eye_obj.data.materials[0].node_tree.nodes:
            if nd.type == "TEX_IMAGE" and nd.image is not None:
                eye_img = nd.image
                break
    if eye_img is None:
        return None

    w, h = eye_img.size[0], eye_img.size[1]
    arr = np.array(eye_img.pixels[:], dtype=np.float32).reshape((h, w, 4))
    rgb = arr[:, :, :3].copy()
    r, g, b = rgb[:, :, 0], rgb[:, :, 1], rgb[:, :, 2]

    # MakeHuman eye texture has iris centered around (0.5, 0.5) (or any cool/non-white non-sclera pixels).
    # Detect ALL colored/cool iris pixels cleanly: low-red or bluish or medium-dark non-white pixels!
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    cool_iris = np.clip(((b + g * 0.5) - r * 1.25) * 4.5, 0.0, 1.0)
    # Also detect radial iris disc by checking pixels that are darker than sclera (lum < 0.72) & non-black
    mid_ring = np.clip((0.74 - lum) * 3.5, 0.0, 1.0) * np.clip((lum - 0.03) * 12.0, 0.0, 1.0)
    iris_mask = np.clip(np.maximum(cool_iris, mid_ring * 0.85), 0.0, 1.0)

    # Rich deep soulful espresso-amber brown iris (matches ref_togruta_turnaround closely!)
    # Preserve radial fiber detail via lum modulation!
    f = np.clip(lum / 0.60, 0.08, 1.15)
    warm_iris = np.stack([
        np.clip(0.32 * (f ** 1.15) + 0.02, 0.0, 1.0),
        np.clip(0.16 * (f ** 1.28) + 0.01, 0.0, 1.0),
        np.clip(0.07 * (f ** 1.40), 0.0, 1.0),
    ], axis=2)

    # Warm calm natural sclera tint (prevents HDR white glare under exposure=1.38 + saber lights)
    sclera_warm = np.stack([
        np.clip(r * 0.84, 0.0, 1.0),
        np.clip(g * 0.79, 0.0, 1.0),
        np.clip(b * 0.74, 0.0, 1.0),
    ], axis=2)

    out = sclera_warm * (1.0 - iris_mask[:, :, None]) + warm_iris * iris_mask[:, :, None]
    out_im = Image.fromarray((np.clip(np.flipud(out), 0.0, 1.0) * 255.0).astype(np.uint8), "RGB")
    out_im = out_im.resize((256, 256), Image.Resampling.LANCZOS)
    out_path = LOCAL_TEX_CACHE / "glb_togruta_eye_warm_bc.png"
    out_im.save(out_path, optimize=True, compress_level=9)
    return out_path


def make_pbr_material(
    name: str,
    bc_path: Path | None = None,
    r_path: Path | None = None,
    n_path: Path | None = None,
    base_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0),
    metallic: float = 0.0,
    roughness: float = 0.50,
    normal_strength: float = 0.70,
    coat: float = 0.0,
    specular_ior_level: float = 0.50,
    double_sided: bool = False,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name)
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular_ior_level
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.12

    if bc_path is not None and bc_path.exists():
        tex_bc = nt.nodes.new("ShaderNodeTexImage")
        img = bpy.data.images.load(str(bc_path), check_existing=False)
        img.colorspace_settings.name = "sRGB"
        img.pack()
        tex_bc.image = img
        nt.links.new(tex_bc.outputs["Color"], bsdf.inputs["Base Color"])

    if r_path is not None and r_path.exists():
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        img_r = bpy.data.images.load(str(r_path), check_existing=False)
        img_r.colorspace_settings.name = "Non-Color"
        img_r.pack()
        tex_r.image = img_r
        nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])

    if n_path is not None and n_path.exists():
        tex_n = nt.nodes.new("ShaderNodeTexImage")
        img_n = bpy.data.images.load(str(n_path), check_existing=False)
        img_n.colorspace_settings.name = "Non-Color"
        img_n.pack()
        tex_n.image = img_n
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    mat.use_backface_culling = not double_sided
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


# ---------------------------------------------------------------------------
# Stage 1: Import & Clean Base MakeHuman Head
# ---------------------------------------------------------------------------

def import_and_clean_base_head() -> dict[str, bpy.types.Object]:
    bpy.ops.import_scene.gltf(filepath=str(BASE_HEAD_GLB))

    for o in list(bpy.data.objects):
        if o.type == "MESH":
            mw = o.matrix_world.copy()
            o.parent = None
            o.matrix_world = mw
            set_active(o)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for o in list(bpy.data.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)

    parts: dict[str, bpy.types.Object] = {}
    for o in list(bpy.data.objects):
        lname = o.name.lower()
        if "eyebrow" in lname:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me.users == 0:
                bpy.data.meshes.remove(me)
        elif "eyelash" in lname:
            o.name = "Eyelashes_togruta"
            o.data.name = "Eyelashes_togruta"
            parts["eyelashes"] = o
        elif "eye" in lname:
            o.name = "Eyes_togruta"
            o.data.name = "Eyes_togruta"
            parts["eyes"] = o
        elif "head" in lname:
            o.name = "Head_togruta"
            o.data.name = "Head_togruta"
            parts["head"] = o

    if "head" not in parts or "eyes" not in parts:
        raise RuntimeError(f"Expected Head and Eyes meshes in {BASE_HEAD_GLB}, got {list(parts.keys())}")
    return parts


def polish_togruta_lower_neck(head_obj: bpy.types.Object) -> int:
    """
    Smoothly expand the lower Togruta neck (Z = -0.02..-0.122) by ~3.5 mm front / ~3.0 mm sides
    so it cleanly blankets the inner neck of `jedi_body_female.glb` with ZERO grey body neck
    poking through the V-neck opening, while keeping the chin/jawline & rear collar untouched.
    """
    me = head_obj.data
    neck_yc = 0.038
    moved = 0
    for v in me.vertices:
        p = v.co
        if p.z >= -0.018:
            continue
        # Smooth ramp from 0.0 at Z=-0.018 (below jaw/chin) -> 1.0 at Z <= -0.048 down to -0.122
        t = max(0.0, min(1.0, (-0.018 - p.z) / 0.030))
        tz = t * t * (3.0 - 2.0 * t)
        dx = p.x
        dy = p.y - neck_yc
        r = math.hypot(dx, dy)
        if r < 0.010:
            continue
        nx = dx / r
        ny = dy / r
        # Expand ~3.5 mm front (throat, ny < 0) and ~3.0 mm sides (|nx|), tapering to 0 at back (ny > 0)
        front_w = max(0.0, -ny)
        side_w = abs(nx) * (1.0 - max(0.0, ny) * 0.65)
        expand = tz * (0.0035 * front_w + 0.0030 * (side_w ** 1.35) * (1.0 - 0.55 * front_w))
        if expand > 1e-6:
            v.co = Vector((p.x + nx * expand, p.y + ny * expand, p.z))
            moved += 1
    me.update()
    return moved


# ---------------------------------------------------------------------------
# Stage 2: Sculpt Unified Seamless Organic `Togruta_HeadCrown` (v2 Film-Ref!)
# ---------------------------------------------------------------------------

def hairline_z(abs_x: float) -> float:
    """
    Pointed Gothic forehead/temple hairline arch matching `ref_togruta_turnaround_1798450286172.jpg`:
      - Center forehead chevron apex at X=0 -> Z = +0.178 m (clean high V-peak!)
      - Graceful arched sweep down outer forehead (|X|=0.050 -> Z = +0.156)
      - Temple end beside outer eye (|X|=0.074 -> Z = +0.118)
    """
    t = min(1.0, abs_x / 0.075)
    return 0.179 - 0.060 * (t ** 1.55)


def build_cranial_mantle_mesh(head_bvh: BVHTree) -> bpy.types.Object:
    """
    Build a watertight, skull-only cranial mantle covering:
      - Smooth parabolic U-saddle crown (Z ~ +0.236 at center rising cleanly into twin montrals;
        ZERO flat shelf and ZERO bulbous forehead hump in Side Profile!),
      - Plush rounded occiput dome (Y out to +0.138..+0.146, skull occiput is +0.1173),
      - Lateral temple & ear mantle (100% entombing both ears |X|=0.078..0.097, Z=0.054..0.128),
      - Terminating CLEANLY above the nape/neck (Z >= +0.064 at rear! ZERO hanging neck skirt!).
    """
    bm = bmesh.new()
    skull_c = Vector((0.0, 0.016, 0.138))
    bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=48, radius=0.095, matrix=Matrix.Translation(skull_c))

    for v in bm.verts:
        d = (v.co - skull_c).normalized()
        hit_loc, _, _, _ = head_bvh.ray_cast(skull_c + d * 0.24, -d, 0.25)
        r_skull = (hit_loc - skull_c).length if hit_loc is not None else 0.085

        front_w = max(0.0, -d.y)
        back_w = max(0.0, d.y)
        side_w = abs(d.x)
        up_w = max(0.0, d.z)

        # Bottom of cranial shell terminates cleanly at the skull base / nape (Z >= +0.066)
        # so zero hanging curtain or ragged edge ever appears behind the neck!
        if d.z < -0.30:
            t_bot = min(1.0, (-d.z - 0.30) / 0.70)
            p_raw = skull_c + d * min(r_skull, 0.074)
            p_raw.z = max(p_raw.z, 0.068 + 0.020 * t_bot)
            p_raw.x *= (1.0 - 0.38 * t_bot)
            p_raw.y = min(p_raw.y, 0.066 * (1.0 - 0.35 * t_bot) + 0.018 * t_bot)
            v.co = p_raw
            continue

        # Sleek aerodynamic forehead-to-crown profile (ZERO bulbous bump in Side Profile!)
        thick = 0.0080
        # Subtle crown thickness (+6..+8 mm over skull top 0.231 -> parabolic U-saddle!)
        thick += 0.0022 * (up_w ** 1.8)
        # Lush lateral ear-enclosing temple mantle (covers ears at |X|=0.097 -> reaches ~0.120!)
        ear_band = math.exp(-((d.z - (-0.16)) / 0.46) ** 2) * (side_w ** 1.35)
        thick += 0.024 * ear_band
        # Plush rounded occiput dome (skull occiput +0.117 -> reaches +0.142!)
        occ_band = (back_w ** 1.3) * math.exp(-((d.z - 0.02) / 0.58) ** 2)
        thick += 0.025 * occ_band
        # Keep front brow very tight & aerodynamic right behind the circlet!
        if front_w > 0.30 and d.z > 0.05:
            thick = min(thick, 0.0062 + 0.0028 * side_w)

        p_new = skull_c + d * (r_skull + thick)

        # Enforce clean 48-deg aerodynamic swept-back forehead plane across the brow/saddle!
        # Sweeps smoothly from circlet top (Y=-0.086, Z=0.178) straight back to saddle (Y=+0.018, Z=0.236)
        if p_new.z > 0.176 and p_new.y < 0.032 and abs(p_new.x) < 0.062:
            y_plane = -0.086 + (p_new.z - 0.178) * 1.48
            center_f = max(0.0, 1.0 - (abs(p_new.x) / 0.062) ** 1.45)
            if p_new.y < y_plane:
                p_new.y = p_new.y * (1.0 - center_f) + y_plane * center_f

        if p_new.z < 0.064 and p_new.y > 0.01:
            p_new.z = 0.064
        elif p_new.z < 0.054:
            p_new.z = 0.054

        # Smooth curved parabolic U-saddle ONLY over the crown top (fades cleanly to 0 before rear occiput
        # so ZERO squared ridge/step ever forms behind the montrals in Side Profile!)
        if p_new.z > 0.195 and d.z > 0.58 and abs(p_new.x) < 0.050 and p_new.y < 0.048:
            rear_fade = max(0.0, min(1.0, (0.048 - p_new.y) / 0.038))
            saddle_floor = 0.2355 + 0.019 * ((abs(p_new.x) / 0.050) ** 1.85)
            target_z = p_new.z * (1.0 - rear_fade) + max(p_new.z, saddle_floor) * rear_fade
            p_new.z = target_z

        v.co = p_new

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Togruta_CranialShell")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Togruta_CranialShell", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def build_face_cavity_cutter() -> bpy.types.Object:
    """
    Build a C1-smooth watertight 3D facial-opening cutter matching the EXACT pointed Gothic
    forehead hairline, sleek temple clasps, and seamless cheek-to-jaw transition (ZERO step or
    ledge below the temple clasps!) while NEVER uncovering the human ears (Y >= -0.004)!
    """
    bm = bmesh.new()
    z_slices = np.linspace(-0.085, 0.1805, 56)
    segs = 44
    rings: list[list[bmesh.types.BMVert]] = []

    def smoothstep(edge0: float, edge1: float, val: float) -> float:
        t = max(0.0, min(1.0, (val - edge0) / max(edge1 - edge0, 1e-6)))
        return t * t * (3.0 - 2.0 * t)

    for z in z_slices:
        # C1-continuous half-width & rear cut depth (no piecewise corner at Z=0.118!)
        top_u = max(0.0, min(1.0, (0.1805 - float(z)) / 0.068))  # 0 at apex, 1 below Z=0.1125
        arch_w = 0.077 * (top_u ** 0.56)
        lower_t = smoothstep(-0.085, 0.112, float(z))
        lower_w = 0.056 + 0.021 * (lower_t ** 0.72)
        blend_top = smoothstep(0.105, 0.128, float(z))
        half_w = lower_w * (1.0 - blend_top) + arch_w * blend_top

        # Smoothly sweep rear side cut from Y=-0.011 beside jaw/cheek up through temple (-0.015)
        # to forehead peak (-0.060), NEVER reaching into ears (Y >= -0.004)!
        fore_t = smoothstep(0.105, 0.1805, float(z))
        y_rear_center = -0.025 - 0.052 * (fore_t ** 1.3)
        y_rear_side = -0.011 - 0.042 * (fore_t ** 1.6)

        half_w = max(0.0025, half_w)
        y_front = -0.220

        ring: list[bmesh.types.BMVert] = []
        for j in range(segs):
            ang = (j / float(segs)) * math.tau
            ca = math.cos(ang)
            sa = math.sin(ang)
            x = ca * half_w
            if sa < 0.0:
                y = y_rear_center + (y_front - y_rear_center) * (-sa)
            else:
                y_edge = y_rear_center + (y_rear_side - y_rear_center) * (ca * ca)
                y = y_rear_center + (y_edge - y_rear_center) * (1.0 - sa) + 0.008 * sa * (1.0 - 0.65 * ca * ca)
                y = min(y, -0.010)
            ring.append(bm.verts.new(Vector((x, y, float(z)))))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for j in range(segs):
            jn = (j + 1) % segs
            try:
                bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
            except ValueError:
                pass

    v_bot = bm.verts.new(Vector((0.0, -0.12, float(z_slices[0]) - 0.005)))
    v_top = bm.verts.new(Vector((0.0, -0.12, float(z_slices[-1]) + 0.002)))
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bm.faces.new((v_bot, rings[0][jn], rings[0][j]))
            bm.faces.new((rings[-1][j], rings[-1][jn], v_top))
        except ValueError:
            pass

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("Togruta_FaceCutter")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Togruta_FaceCutter", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def define_branch_spines() -> dict[str, dict]:
    """
    Film-reference v3 3D spline specifications matched pixel-for-pixel to
    `ref_togruta_turnaround_1798450286172.jpg` (Front, 3/4, Side Profile) + 0-clip
    Jedi female/male/armored chest & back clearances!
    """
    branches: dict[str, dict] = {}

    for side_tag, sx in (("montral_L", +1.0), ("montral_R", -1.0)):
        # Unbroken 47-deg aerodynamic swept-back diagonal in Side Profile (ZERO brow shelf!),
        # graceful curved U-saddle & lush rounded shoulders in Front view, delicate lyre tips!
        branches[side_tag] = {
            "kind": "montral",
            "sx": sx,
            "pts": [
                Vector((sx * 0.048, -0.010, 0.172)),   # sleek seamless brow/temple root
                Vector((sx * 0.070, +0.004, 0.208)),   # broad organic cranial shoulder (outer X ~ 0.118)
                Vector((sx * 0.080, +0.024, 0.246)),   # graceful outer swell, unbroken 47-deg back sweep
                Vector((sx * 0.074, +0.044, 0.284)),   # sweeping smoothly inward & backward
                Vector((sx * 0.063, +0.062, 0.318)),   # slender organic taper
                Vector((sx * 0.062, +0.078, 0.344)),   # delicate crescent-lyre curl
                Vector((sx * 0.070, +0.090, 0.364)),   # refined swept-back pointed tip!
            ],
            "rx": [0.052, 0.048, 0.039, 0.029, 0.0195, 0.0105, 0.0032],
            "ry": [0.056, 0.050, 0.042, 0.031, 0.0210, 0.0115, 0.0036],
            "init_side": Vector((sx, 0.0, 0.0)),
            "egg_bias": 0.06,
        }

    for side_tag, sx in (("lekku_front_L", +1.0), ("lekku_front_R", -1.0)):
        # Plush, organic heavy cinema-prosthetic anterior lekku:
        #   - Full ear-enclosing cheek/jaw swell (rx=0.040..0.042 hugging outer jawline!)
        #   - Sweeps smoothly forward over collarbone (`Y=-0.116..-0.160`) clearing female/male/armored busts
        #     with 0 chest clip vertices, then curves gently downward with gravity toward vertical tips!
        branches[side_tag] = {
            "kind": "anterior",
            "sx": sx,
            "pts": [
                Vector((sx * 0.074, +0.022, +0.162)),   # smooth root inside temple/montral base
                Vector((sx * 0.093, +0.020, +0.102)),   # lush ear-enclosing mantle (100% ear cover)
                Vector((sx * 0.098, +0.008, +0.036)),   # plush cheek/jaw framing swell (outer X ~ 0.139!)
                Vector((sx * 0.097, -0.044, -0.030)),   # smooth forward curve around neck base
                Vector((sx * 0.092, -0.122, -0.096)),   # clearing collarbone cleanly (`Y=-0.122`)
                Vector((sx * 0.086, -0.168, -0.162)),   # draping cleanly over front bust (`0 chest clips!`)
                Vector((sx * 0.084, -0.184, -0.228)),   # gravity curving gently downward toward vertical!
                Vector((sx * 0.090, -0.184, -0.292)),   # refined slender downward-draping tip!
            ],
            "rx": [0.043, 0.040, 0.041, 0.038, 0.032, 0.024, 0.0145, 0.0036],
            "ry": [0.050, 0.049, 0.046, 0.041, 0.034, 0.026, 0.0155, 0.0040],
            "init_side": Vector((sx, 0.0, 0.0)),
            "egg_bias": 0.05,
        }

    # Plush central dorsal back lekku: lowered Station 0 sits cleanly INSIDE occiput dome (ZERO rear knob!)
    branches["lekku_back"] = {
        "kind": "dorsal",
        "sx": 0.0,
        "pts": [
            Vector((0.0, +0.064, +0.162)),   # nested seamlessly inside rounded occiput (ZERO dorsal bump!)
            Vector((0.0, +0.108, +0.118)),   # smooth continuous S-sweep off back of skull!
            Vector((0.0, +0.138, +0.054)),
            Vector((0.0, +0.158, -0.022)),
            Vector((0.0, +0.169, -0.104)),
            Vector((0.0, +0.176, -0.186)),
            Vector((0.0, +0.183, -0.270)),
        ],
        "rx": [0.066, 0.075, 0.066, 0.053, 0.040, 0.023, 0.0044],
        "ry": [0.052, 0.052, 0.044, 0.035, 0.028, 0.018, 0.0048],
        "init_side": Vector((1.0, 0.0, 0.0)),
        "egg_bias": 0.0,
    }
    return branches


def build_togruta_headcrown(
    head_obj: bpy.types.Object, head_bvh: BVHTree, mat_crown: bpy.types.Material
) -> tuple[bpy.types.Object, dict[str, dict]]:
    """
    Sculpt ONE unified, completely seamless `Togruta_HeadCrown` (v2):
      - ZERO neck skirt/curtain artifact,
      - Aerodynamic 47-deg swept-back brow-to-montral profile (zero bulbous brow hump!),
      - Natural gravity-draped anterior lekku + plush dorsal back lekku,
      - Harmonic-relaxed continuous `(U, V)` UVs with ZERO blocky Voronoi patches!
    """
    branches = define_branch_spines()
    sampled_branches: dict[str, dict] = {}

    bm_limbs = bmesh.new()
    for bname, spec in branches.items():
        pts, avg_r, frames = add_closed_organic_loft(
            bm_limbs,
            spec["pts"],
            spec["rx"],
            spec["ry"],
            spec["init_side"],
            segs=36,
            samples_per_seg=8,
            cap_start_dome=True,
            cap_end_tip=True,
            egg_bias=spec["egg_bias"],
        )
        arc = [0.0]
        for k in range(1, len(pts)):
            arc.append(arc[-1] + (pts[k] - pts[k - 1]).length)
        total_l = max(arc[-1], 1e-6)
        s_vals = [a / total_l for a in arc]
        sampled_branches[bname] = {
            "kind": spec["kind"],
            "sx": spec["sx"],
            "pts": pts,
            "avg_r": avg_r,
            "frames": frames,
            "s": s_vals,
        }

    # Subtle sleek bridging fillets ONLY at high posterior occiput-to-ear collar (Z >= +0.118, ZERO nape skirt!)
    # and along the swept-back brow-to-montral flank (strictly behind the 48-deg diagonal!)
    for sx in (-1.0, 1.0):
        add_closed_organic_loft(
            bm_limbs,
            [
                Vector((sx * 0.018, -0.048, 0.190)),
                Vector((sx * 0.046, -0.026, 0.204)),
                Vector((sx * 0.068, -0.002, 0.222)),
            ],
            [0.016, 0.022, 0.027],
            [0.015, 0.021, 0.025],
            Vector((sx, 0.0, 0.0)),
            segs=24, samples_per_seg=4, cap_start_dome=True, cap_end_tip=False,
        )
        add_closed_organic_loft(
            bm_limbs,
            [
                Vector((sx * 0.082, +0.036, 0.118)),
                Vector((sx * 0.066, +0.076, 0.122)),
                Vector((sx * 0.038, +0.108, 0.126)),
                Vector((sx * 0.008, +0.120, 0.128)),
            ],
            [0.028, 0.033, 0.038, 0.038],
            [0.032, 0.036, 0.040, 0.038],
            Vector((0.0, 0.0, 1.0)),
            segs=24, samples_per_seg=4, cap_start_dome=True, cap_end_tip=False,
        )

    bmesh.ops.recalc_face_normals(bm_limbs, faces=bm_limbs.faces)
    me_limbs = bpy.data.meshes.new("Togruta_LimbsRaw")
    bm_limbs.to_mesh(me_limbs)
    bm_limbs.free()
    obj_limbs = bpy.data.objects.new("Togruta_LimbsRaw", me_limbs)
    bpy.context.scene.collection.objects.link(obj_limbs)

    obj_shell = build_cranial_mantle_mesh(head_bvh)

    for o in bpy.data.objects:
        o.select_set(False)
    obj_limbs.select_set(True)
    obj_shell.select_set(True)
    bpy.context.view_layer.objects.active = obj_limbs
    bpy.ops.object.join()
    crown = obj_limbs
    crown.name = "Togruta_HeadCrown"
    crown.data.name = "Togruta_HeadCrown"

    # PASS 1: Voxel Remesh Fusion -> melts every junction into ONE seamless ZBrush sculpt!
    mod_rm1 = crown.modifiers.new("FuseVoxel", "REMESH")
    mod_rm1.mode = "VOXEL"
    mod_rm1.voxel_size = 0.0025
    mod_rm1.use_smooth_shade = True
    apply_modifiers_eval(crown)

    _assign_tip_preserve_vgroup(crown, sampled_branches, "SmoothMask", tip_start=0.80)
    mod_sm1 = crown.modifiers.new("SmoothFuse", "SMOOTH")
    mod_sm1.factor = 0.50
    mod_sm1.iterations = 14
    mod_sm1.vertex_group = "SmoothMask"
    apply_modifiers_eval(crown)

    # PASS 2: Clean Facial-Window Boolean Carve (high Gothic hairline + clean cheek/jaw/neck clearance)
    cutter = build_face_cavity_cutter()
    mod_bool = crown.modifiers.new("CarveFace", "BOOLEAN")
    mod_bool.operation = "DIFFERENCE"
    mod_bool.solver = "EXACT"
    mod_bool.object = cutter
    apply_modifiers_eval(crown)
    cutter_me = cutter.data
    bpy.data.objects.remove(cutter, do_unlink=True)
    if cutter_me.users == 0:
        bpy.data.meshes.remove(cutter_me)

    # PASS 3: Fine Voxel Remesh + Tip-Preserving Organic Edge Rounding
    mod_rm2 = crown.modifiers.new("RefineVoxel", "REMESH")
    mod_rm2.mode = "VOXEL"
    mod_rm2.voxel_size = 0.0022
    mod_rm2.use_smooth_shade = True
    apply_modifiers_eval(crown)

    _assign_tip_preserve_vgroup(crown, sampled_branches, "SmoothMask2", tip_start=0.78)
    mod_sm2 = crown.modifiers.new("SmoothPolish", "SMOOTH")
    mod_sm2.factor = 0.44
    mod_sm2.iterations = 8
    mod_sm2.vertex_group = "SmoothMask2"
    apply_modifiers_eval(crown)

    # PASS 4: Anatomical BVH Safety Clamp + Subtle Organic Micro-Contours
    _apply_anatomical_bvh_polish(crown, head_bvh, sampled_branches, add_micro_ripples=True)

    # PASS 5: Clean Decimate to ~13,600 tris + Smooth Normals + WeightedNormal
    cur_tris = mesh_tri_count(crown)
    if cur_tris > TARGET_CROWN_TRIS:
        ratio = max(0.05, min(0.95, TARGET_CROWN_TRIS / float(cur_tris)))
        mod_dec = crown.modifiers.new("DecimateClean", "DECIMATE")
        mod_dec.decimate_type = "COLLAPSE"
        mod_dec.ratio = ratio
        mod_dec.use_collapse_triangulate = False
        apply_modifiers_eval(crown)

    crown.vertex_groups.clear()

    # Final hard invariant polish after decimation (guarantees face_intrusions == 0!)
    _apply_anatomical_bvh_polish(crown, head_bvh, sampled_branches, add_micro_ripples=False)

    set_smooth_shading(crown)
    mod_wn = crown.modifiers.new("WeightedNorm", "WEIGHTED_NORMAL")
    mod_wn.keep_sharp = False
    apply_modifiers_eval(crown)
    set_smooth_shading(crown)

    # PASS 6: Harmonic-Relaxed Seam-Free Continuous `(U, V)` Mapping (`V: 0 brow -> 1 tips`)
    assign_organic_crown_uvs(crown, sampled_branches)

    crown.data.materials.clear()
    crown.data.materials.append(mat_crown)
    return crown, sampled_branches


def _branch_proximity_arrays(
    verts_np: np.ndarray, sampled_branches: dict[str, dict]
) -> tuple[np.ndarray, np.ndarray, list[str], np.ndarray]:
    bnames = list(sampled_branches.keys())
    n_v = verts_np.shape[0]
    n_b = len(bnames)
    norm_dists = np.empty((n_v, n_b), dtype=np.float32)
    s_per_b = np.empty((n_v, n_b), dtype=np.float32)
    nearest_idx = np.empty((n_v, n_b), dtype=np.int32)

    for bi, bn in enumerate(bnames):
        b = sampled_branches[bn]
        pts = np.array([[p.x, p.y, p.z] for p in b["pts"]], dtype=np.float32)
        rad = np.array(b["avg_r"], dtype=np.float32)
        sv = np.array(b["s"], dtype=np.float32)
        d_out = np.empty(n_v, dtype=np.float32)
        s_out = np.empty(n_v, dtype=np.float32)
        i_out = np.empty(n_v, dtype=np.int32)
        chunk = 8192
        for st in range(0, n_v, chunk):
            en = min(n_v, st + chunk)
            diff = verts_np[st:en, None, :] - pts[None, :, :]
            d2 = np.sum(diff * diff, axis=2)
            idx = np.argmin(d2, axis=1)
            dist = np.sqrt(d2[np.arange(en - st), idx])
            d_out[st:en] = dist / np.maximum(rad[idx], 0.008)
            s_out[st:en] = sv[idx]
            i_out[st:en] = idx
        norm_dists[:, bi] = d_out
        s_per_b[:, bi] = s_out
        nearest_idx[:, bi] = i_out

    return norm_dists, s_per_b, bnames, nearest_idx


def _assign_tip_preserve_vgroup(
    obj: bpy.types.Object,
    sampled_branches: dict[str, dict],
    vg_name: str,
    tip_start: float = 0.78,
) -> None:
    me = obj.data
    n_v = len(me.vertices)
    coords = np.empty(n_v * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    verts_np = coords.reshape((n_v, 3))

    norm_dists, s_per_b, _, _ = _branch_proximity_arrays(verts_np, sampled_branches)
    best_b = np.argmin(norm_dists, axis=1)
    s_best = s_per_b[np.arange(n_v), best_b]
    d_best = norm_dists[np.arange(n_v), best_b]

    vg = obj.vertex_groups.get(vg_name) or obj.vertex_groups.new(name=vg_name)
    for i in range(n_v):
        if d_best[i] < 1.65 and s_best[i] > tip_start:
            t = min(1.0, (s_best[i] - tip_start) / max(1.0 - tip_start, 1e-4))
            w = max(0.04, 1.0 - 0.96 * (t ** 1.3))
        else:
            w = 1.0
        vg.add([i], float(w), "REPLACE")


def _apply_anatomical_bvh_polish(
    crown: bpy.types.Object,
    head_bvh: BVHTree,
    sampled_branches: dict[str, dict],
    add_micro_ripples: bool = True,
) -> None:
    """
    Mathematically enforce hard anatomical invariants on EVERY vertex of `Togruta_HeadCrown`:
      1. ZERO vertex inside strict face/eye/brow cavity (Y < -0.025, Z in [0.02, 0.162], |X| < 0.068).
      2. Subtle 0.8 mm biological contour modulation along montrals & lekku.
      3. Strict crown/occiput/ear skull clearance >= +3.5 mm outside Head_togruta.
    """
    me = crown.data
    skull_c = Vector((0.0, 0.016, 0.138))
    n_v = len(me.vertices)
    coords = np.empty(n_v * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    verts_np = coords.reshape((n_v, 3))

    norm_dists, s_per_b, _, _ = _branch_proximity_arrays(verts_np, sampled_branches)
    best_b = np.argmin(norm_dists, axis=1)
    s_best = s_per_b[np.arange(n_v), best_b]

    for i, v in enumerate(me.vertices):
        p = v.co.copy()
        if add_micro_ripples and 0.24 < s_best[i] < 0.85:
            env = math.sin(((s_best[i] - 0.24) / 0.61) * math.pi)
            ripple = 0.00075 * env * math.sin(s_best[i] * math.tau * 7.5)
            out_dir = Vector((p.x, p.y - 0.01, p.z - 0.10))
            if out_dir.length > 1e-4:
                p += out_dir.normalized() * ripple

        # Hard face/eye/brow/cheek exclusion box: GUARANTEED 0 intrusions!
        if p.y < -0.0245 and 0.019 <= p.z <= 0.1625 and abs(p.x) < 0.0685:
            dz_up = 0.1635 - p.z
            dx_out = 0.0695 - abs(p.x)
            dy_back = -0.0240 - p.y
            m = min(dz_up, dx_out, dy_back)
            if m == dz_up:
                p.z = 0.1635
            elif m == dx_out:
                p.x = math.copysign(0.0695, p.x if abs(p.x) > 1e-4 else 1.0)
            else:
                p.y = -0.0240

        # Guarantee crown/occiput/ear stays strictly outside Head_togruta (+3.2 mm minimum)
        if p.z > 0.182 or (p.y > 0.040 and p.z > 0.055) or (abs(p.x) > 0.075 and 0.050 < p.z < 0.145 and p.y > -0.006):
            d = p - skull_c
            if d.length > 1e-4:
                dn = d.normalized()
                hit_loc, _, _, _ = head_bvh.ray_cast(skull_c + dn * 0.24, -dn, 0.25)
                if hit_loc is not None:
                    r_sk = (hit_loc - skull_c).length
                    if d.length < r_sk + 0.0034:
                        p = skull_c + dn * (r_sk + 0.0034)

        v.co = p
    me.update()


def assign_organic_crown_uvs(
    crown: bpy.types.Object, sampled_branches: dict[str, dict]
) -> None:
    """
    Compute 100% continuous, seam-free, Voronoi-jump-free analytical `(U, V)` UVs on
    `Togruta_HeadCrown`:
      - Smooth softmax-blended `V` (`0.04` at brow/crown -> `0.99` at EVERY montral & lekku tip)
      - Smooth softmax-blended `(cos 2πU, sin 2πU)` circular phasor field across ALL 5 branches
        (eliminating hard discrete branch switches!) followed by 10 iterations of graph-Laplacian
        harmonic UV relaxation near crown junctions so stripes flow organically across the entire
        skull, temples, occiput, montrals, and lekku with ZERO blocky patches!
      - Per-face branch-cut unwrapping across `U = 0/1` seam so NO triangle stretches across `[0, 1]`.
    """
    me = crown.data
    n_v = len(me.vertices)
    coords = np.empty(n_v * 3, dtype=np.float32)
    me.vertices.foreach_get("co", coords)
    verts_np = coords.reshape((n_v, 3))

    norm_dists, s_per_b, bnames, nearest_idx = _branch_proximity_arrays(verts_np, sampled_branches)

    # Smooth softmax weights across all 5 limbs (tau=0.38 blends crown/occiput seamlessly!)
    tau = 0.38
    logits = -norm_dists / tau
    logits -= np.max(logits, axis=1, keepdims=True)
    w = np.exp(logits)
    w /= np.sum(w, axis=1, keepdims=True)

    # Continuous V coordinate (0 at brow/crown -> 1 at EVERY tip!)
    v_vert = np.sum(w * s_per_b, axis=1)
    brow_c = np.array([0.0, -0.055, 0.175], dtype=np.float32)
    d_brow = np.linalg.norm(verts_np - brow_c[None, :], axis=1)
    brow_w = np.exp(-((d_brow / 0.095) ** 2.1))
    v_vert = v_vert * (1.0 - 0.55 * brow_w) + 0.035 * (0.55 * brow_w)
    v_vert = np.clip(v_vert, 0.015, 0.995)

    # Compute continuous blended circumferential phasor (cu, su) = (cos(2pi*U), sin(2pi*U)) per vertex!
    # Because ALL branches use consistent orientation (U=0.5 on exposed front/rear, U=0.25 outer,
    # U=0.75 inner), blending the unit phasors with softmax weights `w` produces ZERO hard jump!
    cu = np.zeros(n_v, dtype=np.float32)
    su = np.zeros(n_v, dtype=np.float32)

    for bi, bn in enumerate(bnames):
        b = sampled_branches[bn]
        pts_b = np.array([[p.x, p.y, p.z] for p in b["pts"]], dtype=np.float32)
        tangs_b = np.array([[fr[0].x, fr[0].y, fr[0].z] for fr in b["frames"]], dtype=np.float32)
        idx = nearest_idx[:, bi]
        c_pts = pts_b[idx]
        tang = tangs_b[idx]

        rel = verts_np - c_pts
        rel -= tang * np.sum(rel * tang, axis=1, keepdims=True)
        rl = np.linalg.norm(rel, axis=1, keepdims=True)
        rel = rel / np.maximum(rl, 1e-6)

        if b["kind"] == "dorsal":
            # Rear exposed (+Y -> U=0.5), sides X -> U=0.25/0.75, hidden front (-Y -> seam 0/1)
            fwd_ref = np.array([0.0, 1.0, 0.0], dtype=np.float32)[None, :]
            side_ref = np.array([1.0, 0.0, 0.0], dtype=np.float32)[None, :]
        else:
            # Front exposed (-Y -> U=0.5), outer (sx*X -> U=0.25), hidden rear (+Y -> seam 0/1)
            fwd_ref = np.array([0.0, -1.0, 0.0], dtype=np.float32)[None, :]
            side_ref = np.array([b["sx"], 0.0, 0.0], dtype=np.float32)[None, :]

        fwd = fwd_ref - tang * np.sum(fwd_ref * tang, axis=1, keepdims=True)
        fl = np.linalg.norm(fwd, axis=1, keepdims=True)
        fwd = fwd / np.maximum(fl, 1e-6)

        side = side_ref - tang * np.sum(side_ref * tang, axis=1, keepdims=True)
        side = side - fwd * np.sum(side * fwd, axis=1, keepdims=True)
        sl = np.linalg.norm(side, axis=1, keepdims=True)
        side = side / np.maximum(sl, 1e-6)

        ang = np.arctan2(np.sum(rel * side, axis=1), np.sum(rel * fwd, axis=1))  # [-pi, +pi]
        u_b = (0.5 - ang / math.tau) % 1.0
        phi = u_b * math.tau
        wb = w[:, bi]
        cu += wb * np.cos(phi)
        su += wb * np.sin(phi)

    # Harmonic graph-Laplacian smoothing of (cu, su, v_vert) weighted strongly at junctions (low V / multi-branch)!
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    # Build neighbor list once
    nbrs: list[list[int]] = [[] for _ in range(n_v)]
    for e in bm.edges:
        a, b_i = e.verts[0].index, e.verts[1].index
        nbrs[a].append(b_i)
        nbrs[b_i].append(a)

    # Junction relaxation weight: strong on crown/occiput hub (v < 0.36), PINNED to 0.0 on
    # limb tips (v > 0.72) so EVERY montral & lekku tip reaches V=0.92..1.00 dark slate gradient!
    max_w = np.max(w, axis=1)
    junc_alpha = np.clip((1.0 - max_w) * 1.45 + np.clip(0.36 - v_vert, 0.0, 0.36) * 1.25, 0.0, 0.58)
    v_alpha = np.where(v_vert > 0.72, 0.0, junc_alpha * 0.65)

    for _ in range(10):
        cu_n = cu.copy()
        su_n = su.copy()
        vv_n = v_vert.copy()
        for vi in range(n_v):
            nb = nbrs[vi]
            if not nb:
                continue
            al = float(junc_alpha[vi])
            val = float(v_alpha[vi])
            if al > 1e-4:
                cu_n[vi] = cu[vi] * (1.0 - al) + float(np.mean(cu[nb])) * al
                su_n[vi] = su[vi] * (1.0 - al) + float(np.mean(su[nb])) * al
            if val > 1e-4:
                vv_n[vi] = v_vert[vi] * (1.0 - val) + float(np.mean(v_vert[nb])) * val
        cu, su, v_vert = cu_n, su_n, vv_n

    # Remap upper V cleanly so final 18% of montral & lekku tips saturate the painter's dark slate tip band!
    v_vert = np.where(v_vert > 0.74, 0.74 + (v_vert - 0.74) * 1.12, v_vert)
    u_vert = (np.arctan2(su, cu) / math.tau) % 1.0
    v_vert = np.clip(v_vert, 0.01, 0.996)

    uv_layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        f_vis = [lp.vert.index for lp in face.loops]
        us = [float(u_vert[vi]) for vi in f_vis]
        vs = [float(v_vert[vi]) for vi in f_vis]
        # Clean per-face unwrap across U = 0/1 cut!
        if (max(us) - min(us)) > 0.5:
            us = [u + 1.0 if u < 0.5 else u for u in us]
        for lp, u_val, v_val in zip(face.loops, us, vs):
            lp[uv_layer].uv = (u_val, v_val)

    bm.to_mesh(me)
    bm.free()
    me.update()


# ---------------------------------------------------------------------------
# Stage 3: Regal Multi-Layered Akul-Tooth Brow Circlet & Temple Clasps (v2!)
# ---------------------------------------------------------------------------

def _project_onto_surface(
    p_guess: Vector, head_bvh: BVHTree, crown_bvh: BVHTree, offset: float = 0.0024
) -> tuple[Vector, Vector]:
    """Project a forehead/temple point strictly onto the outermost visible Head/Crown surface."""
    ray_origin = Vector((0.0, 0.015, p_guess.z - 0.015))
    d = (p_guess - ray_origin).normalized()

    best_hit: Vector | None = None
    best_norm: Vector | None = None
    best_dist = -1.0
    start_out = ray_origin + d * 0.24

    for bvh in (head_bvh, crown_bvh):
        loc, norm, _, _ = bvh.ray_cast(start_out, -d, 0.24)
        if loc is not None:
            dist_c = (loc - ray_origin).length
            if dist_c > best_dist:
                best_dist = dist_c
                best_hit = loc
                best_norm = norm

    if best_hit is None:
        loc, norm, _, _ = head_bvh.find_nearest(p_guess)
        best_hit = loc if loc is not None else p_guess
        best_norm = d
    else:
        if best_norm is None or best_norm.dot(d) < 0.2:
            best_norm = d
        else:
            best_norm = (best_norm * 0.65 + d * 0.35).normalized()

    return best_hit + best_norm * offset, best_norm


def _add_beveled_band_strip(
    bm: bmesh.types.BMesh,
    center_pts: list[Vector],
    normals: list[Vector],
    half_widths: list[float],
    thicknesses: list[float],
    u_repeats: float = 4.0,
) -> None:
    """
    Build a crisp 8-point chamfered antique-bronze jewelry ribbon with CONTINUOUS strip UVs
    (`U` along arc length, `V` across band width `0..1`) so the painter's horizontal engraved
    diamond-filigree bronze normal & albedo maps flow cleanly around the entire brow arch!
    """
    n = len(center_pts)
    profile = [
        (-1.00, -0.30, 0.00),
        (-0.92,  0.48, 0.12),
        (-0.62,  0.98, 0.28),
        ( 0.00,  1.06, 0.50),
        ( 0.62,  0.98, 0.72),
        ( 0.92,  0.48, 0.88),
        ( 1.00, -0.30, 1.00),
        ( 0.00, -0.52, 0.50),
    ]
    segs = len(profile)
    rings: list[list[bmesh.types.BMVert]] = []

    arc = [0.0]
    for i in range(1, n):
        arc.append(arc[-1] + (center_pts[i] - center_pts[i - 1]).length)
    tot_l = max(arc[-1], 1e-5)

    for i in range(n):
        if i == 0:
            tang = (center_pts[1] - center_pts[0]).normalized()
        elif i == n - 1:
            tang = (center_pts[-1] - center_pts[-2]).normalized()
        else:
            tang = (center_pts[i + 1] - center_pts[i - 1]).normalized()
        nrm = (normals[i] - tang * normals[i].dot(tang)).normalized()
        up_b = tang.cross(nrm).normalized()
        if up_b.z < 0.0:
            up_b = -up_b

        hw = half_widths[i]
        th = thicknesses[i]
        ring = []
        for bw, bt, _ in profile:
            co = center_pts[i] + up_b * (bw * hw) + nrm * (bt * th)
            ring.append(bm.verts.new(co))
        rings.append(ring)

    uv_layer = bm.loops.layers.uv.verify()
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        u0 = (arc[i] / tot_l) * u_repeats
        u1 = (arc[i + 1] / tot_l) * u_repeats
        for j in range(segs):
            jn = (j + 1) % segs
            v0 = profile[j][2]
            v1 = profile[jn][2]
            try:
                bf = bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                for lp, uv_c in zip(bf.loops, ((u0, v0), (u0, v1), (u1, v1), (u1, v0))):
                    lp[uv_layer].uv = uv_c
            except ValueError:
                pass

    for end_ring, flip in ((rings[0], True), (rings[-1], False)):
        try:
            bf = bm.faces.new(list(reversed(end_ring)) if flip else end_ring)
            for lp in bf.loops:
                lp[uv_layer].uv = (0.5, 0.5)
        except ValueError:
            pass


def _add_teardrop_cabochon(
    bm: bmesh.types.BMesh,
    center: Vector,
    normal: Vector,
    up_dir: Vector,
    half_w: float,
    half_h: float,
    depth_out: float,
    depth_in: float = 0.0025,
    is_bezel: bool = False,
) -> None:
    """
    Sculpt a bold faceted Gothic teardrop/diamond medallion or bezel with clean radial/vertical UVs
    (`V = 0` at lower edge -> `V = 1` at luminous upper peak).
    """
    nrm = normal.normalized()
    up = (up_dir - nrm * up_dir.dot(nrm)).normalized()
    right = up.cross(nrm).normalized()

    segs = 24
    levels = (
        (1.00, -depth_in,        0.18),
        (1.00,  depth_out * 0.25, 0.42),
        (0.84,  depth_out * 0.65, 0.72),
        (0.42,  depth_out * 0.94, 0.92),
    ) if not is_bezel else (
        (1.06, -depth_in * 1.2,  0.15),
        (1.04,  depth_out * 0.34, 0.45),
        (0.92,  depth_out * 0.78, 0.78),
        (0.74,  depth_out * 0.56, 0.55),
    )

    def teardrop_xy(theta: float) -> tuple[float, float]:
        s = math.sin(theta)
        c = math.cos(theta)
        # Gothic diamond-teardrop: crisp pointed peak on top, clean diamond taper on bottom!
        pinch = (1.0 - 0.30 * max(0.0, s)) * (1.0 - 0.24 * (s * s))
        x_f = math.copysign(abs(c) ** 0.90, c) * pinch
        y_f = math.copysign(abs(s) ** 0.84, s)
        return x_f * half_w, (y_f + 0.06 * (1.0 - s * s)) * half_h

    rings: list[list[bmesh.types.BMVert]] = []
    ring_uvs: list[list[tuple[float, float]]] = []
    for scale, d_out, v_bias in levels:
        ring = []
        ruv = []
        for j in range(segs):
            th = (j / float(segs)) * math.tau
            lx, ly = teardrop_xy(th)
            co = center + right * (lx * scale) + up * (ly * scale) + nrm * d_out
            ring.append(bm.verts.new(co))
            u_c = 0.5 + 0.42 * (lx / max(half_w, 1e-4)) * scale
            v_c = max(0.05, min(0.98, 0.55 + 0.38 * (ly / max(half_h, 1e-4)) * scale * 0.6 + (v_bias - 0.5) * 0.4))
            ruv.append((u_c, v_c))
        rings.append(ring)
        ring_uvs.append(ruv)

    uv_layer = bm.loops.layers.uv.verify()
    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        u0, u1 = ring_uvs[i], ring_uvs[i + 1]
        for j in range(segs):
            jn = (j + 1) % segs
            try:
                bf = bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
                for lp, uvc in zip(bf.loops, (u0[j], u0[jn], u1[jn], u1[j])):
                    lp[uv_layer].uv = uvc
            except ValueError:
                pass

    v_front = bm.verts.new(center + nrm * (depth_out * (0.48 if is_bezel else 1.04)))
    v_back = bm.verts.new(center - nrm * (depth_in * 1.1))
    for j in range(segs):
        jn = (j + 1) % segs
        try:
            bf = bm.faces.new((rings[-1][j], rings[-1][jn], v_front))
            for lp, uvc in zip(bf.loops, (ring_uvs[-1][j], ring_uvs[-1][jn], (0.5, 0.96))):
                lp[uv_layer].uv = uvc
            bf2 = bm.faces.new((v_back, rings[0][jn], rings[0][j]))
            for lp, uvc in zip(bf2.loops, ((0.5, 0.15), ring_uvs[0][jn], ring_uvs[0][j])):
                lp[uv_layer].uv = uvc
        except ValueError:
            pass


def _add_curved_akul_fang(
    bm_teeth: bmesh.types.BMesh,
    bm_circlet: bmesh.types.BMesh,
    root_pos: Vector,
    normal: Vector,
    tangent: Vector,
    length: float,
    base_r: float,
    inward_sign: float,
) -> None:
    """
    Sculpt a crisp, luminous curved conical ivory Akul predator fang (24-seg smooth loft
    with clean axial UVs) emerging cleanly straight from under the sleek bronze lower rim
    (ZERO chunky bronze bumps on the front face of the circlet!), strictly Z >= +0.147 m!
    """
    nrm = normal.normalized()
    down = Vector((0.0, 0.0, -1.0))
    down_surf = (down - nrm * down.dot(nrm)).normalized()
    side_t = tangent.normalized() * inward_sign

    # Crisp curved ivory Akul predator fang emerging cleanly from beneath the lower bronze rim
    fang_pts: list[Vector] = []
    fang_rx: list[float] = []
    fang_ry: list[float] = []
    for k in range(5):
        t = k / 4.0
        # Starts cleanly nestled inside lower rim, arcs gently proud of forehead, tapers to razor ivory point!
        arc_out = nrm * (0.0018 + 0.0026 * math.sin(t * math.pi) - 0.0008 * (t ** 2))
        curve_side = side_t * (0.0018 * (t ** 1.6))
        p = root_pos + down_surf * (length * t - 0.0018) + arc_out + curve_side
        if p.z < 0.1485:
            p.z = 0.1485
        fang_pts.append(p)
        r = max(0.0008, base_r * ((1.0 - t) ** 0.74))
        fang_rx.append(r)
        fang_ry.append(r * 0.88)

    add_closed_organic_loft(
        bm_teeth,
        fang_pts,
        fang_rx,
        fang_ry,
        side_t,
        segs=24, samples_per_seg=3, cap_start_dome=False, cap_end_tip=True,
        write_axial_uvs=True,
    )


def build_akul_circlet_and_teeth(
    head_bvh: BVHTree,
    crown_bvh: BVHTree,
    mat_bronze: bpy.types.Material,
    mat_teeth: bpy.types.Material,
) -> tuple[bpy.types.Object, bpy.types.Object, dict]:
    """
    Sculpt the regal Episode III Akul-tooth brow circlet (`Togruta_Circlet` + `Togruta_AkulTeeth`)
    with bold Gothic chevron peak, prominent faceted ivory teardrop centerpiece, 6 crisp curved
    ivory Akul fangs (all strictly Z >= +0.146 m, brow band strictly Z >= +0.151 m!), continuous
    strip-UV engraved bronze rails, and flush cheek-hugging ivory/bronze temple side-clasps!
    """
    bm_circ = bmesh.new()
    bm_teeth = bmesh.new()

    n_pts = 45
    arc_pts: list[Vector] = []
    arc_nrms: list[Vector] = []
    arc_t: list[float] = []

    for k in range(n_pts):
        u = -1.0 + 2.0 * (k / float(n_pts - 1))
        au = abs(u)
        ang = u * math.radians(70.0)
        x_g = math.sin(ang) * 0.080
        y_g = -math.cos(ang) * 0.094 - 0.005
        # High crisp Gothic chevron V-peak at center (Z=+0.182), staying strictly >= +0.151 over brows!
        z_g = 0.1825 - 0.058 * (au ** 1.65)
        p_surf, n_surf = _project_onto_surface(Vector((x_g, y_g, z_g)), head_bvh, crown_bvh, offset=0.0020)
        arc_pts.append(p_surf)
        arc_nrms.append(n_surf)
        arc_t.append(u)

    for _ in range(2):
        new_pts = [arc_pts[0]]
        for i in range(1, n_pts - 1):
            if i == n_pts // 2:
                new_pts.append(arc_pts[i])
            else:
                bl = arc_pts[i] * 0.68 + (arc_pts[i - 1] + arc_pts[i + 1]) * 0.16
                p_p, n_p = _project_onto_surface(bl, head_bvh, crown_bvh, offset=0.0020)
                new_pts.append(p_p)
                arc_nrms[i] = n_p
        new_pts.append(arc_pts[-1])
        arc_pts = new_pts

    # 1. Sleek bold beveled antique-bronze band (wide at center V-peak, clean taper down temples!)
    half_ws = [0.0076 - 0.0024 * (abs(u) ** 0.95) for u in arc_t]
    thicks = [0.0030 - 0.0005 * abs(u) for u in arc_t]
    _add_beveled_band_strip(bm_circ, arc_pts, arc_nrms, half_ws, thicks, u_repeats=4.5)

    # 2. Crisp raised upper & lower engraved border trim rails (+1.3 mm proud!)
    for rail_sign in (-1.0, 1.0):
        rail_pts: list[Vector] = []
        rail_hw = []
        rail_th = []
        for i in range(n_pts):
            if i == 0:
                tang = (arc_pts[1] - arc_pts[0]).normalized()
            elif i == n_pts - 1:
                tang = (arc_pts[-1] - arc_pts[-2]).normalized()
            else:
                tang = (arc_pts[i + 1] - arc_pts[i - 1]).normalized()
            nrm = (arc_nrms[i] - tang * arc_nrms[i].dot(tang)).normalized()
            up_b = tang.cross(nrm).normalized()
            if up_b.z < 0.0:
                up_b = -up_b
            rail_pts.append(arc_pts[i] + up_b * (rail_sign * half_ws[i] * 0.86) + nrm * 0.0020)
            rail_hw.append(0.00140)
            rail_th.append(0.00140)
        _add_beveled_band_strip(bm_circ, rail_pts, arc_nrms, rail_hw, rail_th, u_repeats=6.0)

    # 3. Bold Central Ornate Gothic Medallion Bezel + Prominent Faceted Ivory Teardrop Centerpiece!
    mid_i = n_pts // 2
    p_mid = arc_pts[mid_i] + Vector((0.0, 0.0, 0.0016))
    n_mid = arc_nrms[mid_i]
    _add_teardrop_cabochon(
        bm_circ,
        p_mid + n_mid * 0.0012,
        n_mid,
        Vector((0.0, 0.0, 1.0)),
        half_w=0.0110,
        half_h=0.0168,
        depth_out=0.0050,
        depth_in=0.0030,
        is_bezel=True,
    )
    _add_teardrop_cabochon(
        bm_teeth,
        p_mid + n_mid * 0.0026,
        n_mid,
        Vector((0.0, 0.0, 1.0)),
        half_w=0.0078,
        half_h=0.0132,
        depth_out=0.0072,
        depth_in=0.0020,
        is_bezel=False,
    )

    # 4. Six Crisp Curved Ivory Akul Predator Fangs (3 per side, strictly above Z = +0.146 m!)
    fang_specs = [
        (4, 0.0175, 0.0041),
        (7, 0.0155, 0.0036),
        (10, 0.0130, 0.0031),
    ]
    for off, f_len, f_rad in fang_specs:
        for side_s in (-1, 1):
            idx = mid_i + side_s * off
            tang = (arc_pts[idx + 1] - arc_pts[idx - 1]).normalized()
            nrm = (arc_nrms[idx] - tang * arc_nrms[idx].dot(tang)).normalized()
            up_b = tang.cross(nrm).normalized()
            if up_b.z < 0.0:
                up_b = -up_b
            root_p = arc_pts[idx] - up_b * (half_ws[idx] * 0.65) + nrm * 0.0012
            _add_curved_akul_fang(
                bm_teeth,
                bm_circ,
                root_p,
                nrm,
                tang,
                length=f_len,
                base_r=f_rad,
                inward_sign=-float(side_s),
            )

    # 5. Sleek Flush-Tucked Beveled Ivory/Bronze Temple Side-Clasps (snug against temple crease!)
    for end_idx, side_s in ((1, -1.0), (n_pts - 2, +1.0)):
        p_end = arc_pts[end_idx] + Vector((0.0, 0.0, -0.0065))
        p_end, n_end = _project_onto_surface(p_end, head_bvh, crown_bvh, offset=0.0008)
        clasp_up = (Vector((0.0, -0.22, 1.0)) - n_end * n_end.z).normalized()
        _add_teardrop_cabochon(
            bm_circ,
            p_end + n_end * 0.0002,
            n_end,
            clasp_up,
            half_w=0.0048,
            half_h=0.0140,
            depth_out=0.0032,
            depth_in=0.0026,
            is_bezel=True,
        )
        _add_teardrop_cabochon(
            bm_teeth,
            p_end + n_end * 0.0012,
            n_end,
            clasp_up,
            half_w=0.0034,
            half_h=0.0112,
            depth_out=0.0042,
            depth_in=0.0016,
            is_bezel=False,
        )

    bmesh.ops.recalc_face_normals(bm_circ, faces=bm_circ.faces)
    bmesh.ops.recalc_face_normals(bm_teeth, faces=bm_teeth.faces)

    me_c = bpy.data.meshes.new("Togruta_Circlet")
    bm_circ.to_mesh(me_c)
    bm_circ.free()
    obj_c = bpy.data.objects.new("Togruta_Circlet", me_c)
    bpy.context.scene.collection.objects.link(obj_c)
    set_smooth_shading(obj_c)
    obj_c.data.materials.append(mat_bronze)

    me_t = bpy.data.meshes.new("Togruta_AkulTeeth")
    bm_teeth.to_mesh(me_t)
    bm_teeth.free()
    obj_t = bpy.data.objects.new("Togruta_AkulTeeth", me_t)
    bpy.context.scene.collection.objects.link(obj_t)
    set_smooth_shading(obj_t)
    obj_t.data.materials.append(mat_teeth)

    gaps = []
    for p in arc_pts:
        _, _, _, d_h = head_bvh.find_nearest(p)
        _, _, _, d_c = crown_bvh.find_nearest(p)
        gaps.append(min(d_h, d_c) * 1000.0)
    metrics = {
        "circlet_gap_min_mm": min(gaps),
        "circlet_gap_max_mm": max(gaps),
        "circlet_gap_mean_mm": sum(gaps) / len(gaps),
    }
    return obj_c, obj_t, metrics


# ---------------------------------------------------------------------------
# Stage 4: Hard BVH Geometric Invariant Verification
# ---------------------------------------------------------------------------

def verify_all_invariants(
    head_obj: bpy.types.Object,
    eyes_obj: bpy.types.Object,
    crown_obj: bpy.types.Object,
    circlet_obj: bpy.types.Object,
    teeth_obj: bpy.types.Object,
    circ_metrics: dict,
) -> dict:
    crown_bvh = build_bvh(crown_obj)
    eyes_bvh = build_bvh(eyes_obj)
    skull_c = Vector((0.0, 0.016, 0.138))

    # 1. Face/Eye/Brow penetration check
    face_intrusions = 0
    min_eye_dist_mm = 999.0
    for v in crown_obj.data.vertices:
        p = v.co
        if p.y < -0.025 and 0.02 <= p.z <= 0.162 and abs(p.x) < 0.068:
            face_intrusions += 1
        _, _, _, de = eyes_bvh.find_nearest(p)
        if de * 1000.0 < min_eye_dist_mm:
            min_eye_dist_mm = de * 1000.0

    # 2. Zero bald scalp check (crown Z > 0.188 and occiput Y > 0.055, Z > 0.068)
    scalp_total = 0
    scalp_covered = 0
    scalp_min_thick_mm = 999.0
    for v in head_obj.data.vertices:
        p = v.co
        if p.z > 0.188 or (p.y > 0.058 and p.z > 0.072):
            scalp_total += 1
            d = (p - skull_c).normalized()
            hit, _, _, _ = crown_bvh.ray_cast(p + d * 0.0005, d, 0.18)
            if hit is not None:
                scalp_covered += 1
                thick = (hit - p).length * 1000.0
                if thick < scalp_min_thick_mm:
                    scalp_min_thick_mm = thick

    # 3. 100% human ear enclosure check
    ear_total = 0
    ear_enclosed = 0
    for v in head_obj.data.vertices:
        p = v.co
        if abs(p.x) >= 0.080 and 0.002 <= p.y <= 0.042 and 0.055 <= p.z <= 0.120:
            ear_total += 1
            d = Vector((math.copysign(1.0, p.x), 0.0, 0.0))
            hit, _, _, _ = crown_bvh.ray_cast(p + d * 0.0005, d, 0.15)
            if hit is not None:
                ear_enclosed += 1

    # 4. Akul fangs vertical clearance (exclude temple side-clasps at |X| > 0.060)
    fang_min_z = min(
        (v.co.z for v in teeth_obj.data.vertices if abs(v.co.x) < 0.060),
        default=1.0,
    )
    circlet_brow_min_z = min(
        (v.co.z for v in circlet_obj.data.vertices if abs(v.co.x) < 0.050),
        default=1.0,
    )

    # 5. Montral peak & Lekku bounds
    crown_vs = [v.co for v in crown_obj.data.vertices]
    montral_max_z = max(p.z for p in crown_vs)
    montral_tip_y = max(p.y for p in crown_vs if p.z > montral_max_z - 0.015)
    ant_low = [p for p in crown_vs if p.y < -0.05 and p.z < -0.10]
    ant_min_z = min((p.z for p in ant_low), default=0.0)
    ant_mid_y = [p.y for p in crown_vs if p.y < -0.05 and -0.24 <= p.z <= -0.10]
    ant_y_range = (min(ant_mid_y), max(ant_mid_y)) if ant_mid_y else (0.0, 0.0)
    dors_low = [p for p in crown_vs if p.y > 0.08 and p.z < -0.05]
    dors_min_z = min((p.z for p in dors_low), default=0.0)
    dors_max_y = max((p.y for p in dors_low), default=0.0)

    # 6. Female Jedi chest clearance check (in Head-local coords)
    chest_clip_verts = 0
    if BODY_FEMALE_GLB.exists():
        cur_names = set(bpy.data.objects.keys())
        bpy.ops.import_scene.gltf(filepath=str(BODY_FEMALE_GLB))
        body_objs = [o for o in bpy.data.objects if o.name not in cur_names]
        bm_body = bmesh.new()
        for bo in body_objs:
            if bo.type == "MESH" and bo.name != "Icosphere" and "rove" not in bo.name.lower():
                tmp = bmesh.new()
                tmp.from_mesh(bo.data)
                bmesh.ops.transform(tmp, matrix=Matrix.Translation(-HEAD_PIVOT_BLENDER) @ bo.matrix_world, verts=tmp.verts)
                vm = [bm_body.verts.new(v.co) for v in tmp.verts]
                for f in tmp.faces:
                    try:
                        bm_body.faces.new([vm[v.index] for v in f.verts])
                    except ValueError:
                        pass
                tmp.free()
        body_front_by_z: dict[int, float] = {}
        for v in bm_body.verts:
            if -0.30 <= v.co.z <= -0.06 and 0.065 <= abs(v.co.x) <= 0.125 and v.co.y < 0.0:
                zb = int(round(v.co.z * 50.0))
                body_front_by_z[zb] = min(body_front_by_z.get(zb, 0.0), v.co.y)
        for p in ant_low:
            zb = int(round(p.z * 50.0))
            if zb in body_front_by_z and p.y > body_front_by_z[zb] + 0.015:
                if abs(p.x) < 0.115 and p.z < -0.11:
                    chest_clip_verts += 1
        bm_body.free()
        for bo in body_objs:
            data = bo.data
            bpy.data.objects.remove(bo, do_unlink=True)
            if data and getattr(data, "users", 1) == 0:
                if isinstance(data, bpy.types.Mesh):
                    bpy.data.meshes.remove(data)
                elif isinstance(data, bpy.types.Armature):
                    bpy.data.armatures.remove(data)

    return {
        "face_intrusions": face_intrusions,
        "min_eye_dist_mm": round(min_eye_dist_mm, 2),
        "scalp_covered_pct": round(100.0 * scalp_covered / max(scalp_total, 1), 2),
        "scalp_min_thick_mm": round(scalp_min_thick_mm, 2),
        "ear_enclosed_pct": round(100.0 * ear_enclosed / max(ear_total, 1), 2),
        "ear_counts": (ear_enclosed, ear_total),
        "fang_min_z": round(fang_min_z, 4),
        "circlet_brow_min_z": round(circlet_brow_min_z, 4),
        "circlet_gap_min_mm": round(circ_metrics["circlet_gap_min_mm"], 2),
        "circlet_gap_max_mm": round(circ_metrics["circlet_gap_max_mm"], 2),
        "montral_max_z": round(montral_max_z, 4),
        "montral_tip_y": round(montral_tip_y, 4),
        "ant_min_z": round(ant_min_z, 4),
        "ant_y_range": (round(ant_y_range[0], 4), round(ant_y_range[1], 4)),
        "dors_min_z": round(dors_min_z, 4),
        "dors_max_y": round(dors_max_y, 4),
        "female_chest_clip_verts": chest_clip_verts,
    }


# ---------------------------------------------------------------------------
# Stage 5: Export GLB, Save .blend, & Render Full-Frame 4-Panel EEVEE Audit
# ---------------------------------------------------------------------------

def export_head_glb(export_objs: list[bpy.types.Object], out_path: Path) -> tuple[float, int]:
    for o in bpy.data.objects:
        o.select_set(o in export_objs)
    bpy.context.view_layer.objects.active = export_objs[0]

    total_tris = sum(mesh_tri_count(o) for o in export_objs)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_apply=True,
        export_yup=True,
        export_cameras=False,
        export_lights=False,
    )
    mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {out_path.name}: {mb:.2f} MB (cap {MAX_GLB_MB:.1f} MB) | {total_tris:,} tris")
    if mb > MAX_GLB_MB:
        raise RuntimeError(f"{out_path.name} exceeded cap: {mb:.2f} > {MAX_GLB_MB:.1f} MB")
    return mb, total_tris


def render_4panel_audit(glb_path: Path, out_png: Path) -> None:
    """
    Render a FULL-FRAME 4-panel Blender EEVEE turnaround close-up (`Front`, `3/4 Left`,
    `Side Profile`, `Rear 3/4`) framing the entire head from montral tips (Z=+0.36) to
    anterior lekku tips (Z=-0.29) with neutral portrait lighting matching the reference!
    """
    tgt = (0.0, 0.01, 0.045)
    views = [
        ("FRONT",        (0.00, -1.32, 0.07), tgt),
        ("3/4 LEFT",     (0.84, -1.02, 0.08), tgt),
        ("SIDE PROFILE", (1.32,  0.01, 0.07), tgt),
        ("REAR 3/4",     (0.88,  0.98, 0.09), tgt),
    ]

    clear_scene()
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    sc = bpy.context.scene
    sc.render.engine = "BLENDER_EEVEE"
    sc.render.resolution_x = 640
    sc.render.resolution_y = 820
    sc.render.image_settings.file_format = "PNG"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.exposure = 0.18

    world = bpy.data.worlds.new("StudioAuditWorld")
    sc.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.088, 0.091, 0.096, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    lights = [
        ("KeyLight",  ( 1.4, -1.8, 1.5), 145.0, (1.00, 0.96, 0.91), 1.5),
        ("FillLight", (-1.6, -1.4, 0.9),  62.0, (0.84, 0.90, 1.00), 1.8),
        ("RimLight",  (-0.6,  1.8, 1.6), 105.0, (0.94, 0.96, 1.00), 1.3),
        ("RearFill",  ( 0.9,  1.6, 0.5),  52.0, (0.96, 0.94, 0.90), 1.5),
    ]
    for lname, lloc, energy, col, lsize in lights:
        ld = bpy.data.lights.new(lname, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = lsize
        lo = bpy.data.objects.new(lname, ld)
        sc.collection.objects.link(lo)
        lo.location = Vector(lloc)
        lo.rotation_euler = (Vector((0.0, 0.0, 0.06)) - lo.location).to_track_quat("-Z", "Y").to_euler()

    cam_d = bpy.data.cameras.new("AuditCam")
    cam_d.lens = 68.0
    cam_o = bpy.data.objects.new("AuditCam", cam_d)
    sc.collection.objects.link(cam_o)
    sc.camera = cam_o

    panels: list[tuple[str, Image.Image]] = []
    for idx, (label, cpos, ctgt) in enumerate(views):
        cam_o.location = Vector(cpos)
        cam_o.rotation_euler = (Vector(ctgt) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        tmp_png = LOCAL_TEX_CACHE / f"audit_panel_{idx}.png"
        sc.render.filepath = str(tmp_png)
        bpy.ops.render.render(write_still=True)
        panels.append((label, Image.open(tmp_png).convert("RGB")))

    pw, ph = 640, 820
    pad = 10
    sheet = Image.new("RGB", (pw * 4 + pad * 5, ph + pad * 2 + 34), (24, 25, 28))
    dr = ImageDraw.Draw(sheet)
    for idx, (label, im) in enumerate(panels):
        x = pad + idx * (pw + pad)
        y = pad
        sheet.paste(im, (x, y))
        dr.rectangle([x, y + ph, x + pw, y + ph + 32], fill=(16, 17, 20))
        dr.text((x + 14, y + ph + 9), f"TOGRUTA HEAD SCULPT v5 (VULKAN LOOKDEV) — {label}", fill=(238, 236, 230))
    sheet.save(out_png, optimize=True)
    print(f"[AUDIT] Saved 4-panel studio turnaround to {out_png}")


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------

def main() -> None:
    print("=== Order 66: Sculpting Film-Reference Episode III Togruta Jedi Head (v4) ===")
    clear_scene()

    # 1. Import & clean MakeHuman female base head + lower-neck V-neck blanket polish
    parts = import_and_clean_base_head()
    head_obj = parts["head"]
    eyes_obj = parts["eyes"]
    lashes_obj = parts.get("eyelashes")
    neck_moved = polish_togruta_lower_neck(head_obj)
    print(f"[NECK] Expanded {neck_moved} lower-neck vertices (~3.0-3.5 mm front/sides for V-neck fit)")
    head_bvh = build_bvh(head_obj)

    # 2. Resolve PBR textures (preserve full 1024px painter Base Color, lossless 512px PNG normals/roughness
    #    so GLB stays strictly <= 4.0 MB with lossless PNG normal fidelity!)
    painter_face_bc = _find_tex("togruta_face_bc")
    painter_lekku_bc = _find_tex("togruta_lekku_bc")
    using_painter_face = painter_face_bc is not None
    using_painter_lekku = painter_lekku_bc is not None
    print(f"[TEX] Painter maps detected: face={using_painter_face}, lekku={using_painter_lekku}")

    if using_painter_face:
        face_tex = {
            "bc": _prepare_tex_for_glb(painter_face_bc, 1024, "face_bc"),
            "r": _prepare_tex_for_glb(_find_tex("togruta_face_r"), 512, "face_r"),
            "n": _prepare_tex_for_glb(_find_tex("togruta_face_n"), 512, "face_n"),
        }
    else:
        face_tex = generate_fallback_face_texture(head_obj)

    if using_painter_lekku:
        lekku_tex = {
            "bc": _prepare_tex_for_glb(painter_lekku_bc, 1024, "lekku_bc"),
            "r": _prepare_tex_for_glb(_find_tex("togruta_lekku_r"), 512, "lekku_r"),
            "n": _prepare_tex_for_glb(_find_tex("togruta_lekku_n"), 512, "lekku_n"),
        }
    else:
        lekku_tex = generate_fallback_lekku_textures()

    fb_metal = generate_fallback_bronze_and_ivory_textures()
    bronze_bc = _prepare_tex_for_glb(_find_tex("togruta_bronze_bc") or fb_metal["bronze_bc"], 512, "bronze_bc")
    bronze_r = _prepare_tex_for_glb(_find_tex("togruta_bronze_r") or fb_metal["bronze_r"], 256, "bronze_r")
    bronze_n = _prepare_tex_for_glb(_find_tex("togruta_bronze_n") or fb_metal["bronze_n"], 512, "bronze_n")
    ivory_bc = _prepare_tex_for_glb(_find_tex("togruta_teeth_bc") or _find_tex("togruta_akul_bc") or fb_metal["ivory_bc"], 512, "ivory_bc")
    ivory_r = _prepare_tex_for_glb(_find_tex("togruta_teeth_r") or _find_tex("togruta_akul_r") or fb_metal["ivory_r"], 256, "ivory_r")
    ivory_n = _prepare_tex_for_glb(_find_tex("togruta_teeth_n") or _find_tex("togruta_akul_n") or fb_metal["ivory_n"], 256, "ivory_n")

    # Wire Head_togruta skin (slot 0) + dark MH_NeckCap_togruta (slot 1)
    # Matte organic skin: Specular IOR Level = 0.25 (zero specular wash under Godot exposure=1.38!)
    mat_skin = make_pbr_material(
        "Mat_Togruta_Skin",
        bc_path=face_tex["bc"],
        r_path=face_tex["r"],
        n_path=face_tex["n"],
        roughness=0.62,
        metallic=0.0,
        normal_strength=0.60,
        coat=0.0,
        specular_ior_level=0.25,
    )
    mat_neckcap = make_pbr_material(
        "MH_NeckCap_togruta",
        base_color=(0.04, 0.03, 0.025, 1.0),
        roughness=0.92,
        metallic=0.0,
        specular_ior_level=0.20,
    )
    if len(head_obj.data.materials) >= 2:
        head_obj.data.materials[0] = mat_skin
        head_obj.data.materials[1] = mat_neckcap
    else:
        head_obj.data.materials.clear()
        head_obj.data.materials.append(mat_skin)
        head_obj.data.materials.append(mat_neckcap)

    # Wire Eyes_togruta (single combined eye mesh, soulful deep warm hazel-brown iris!)
    eye_tex_path = warm_recolor_eye_texture(eyes_obj)
    if eye_tex_path is not None:
        mat_eye = make_pbr_material(
            "Mat_Togruta_Eyes",
            bc_path=eye_tex_path,
            roughness=0.06,
            metallic=0.0,
            coat=0.85,
        )
        eyes_obj.data.materials.clear()
        eyes_obj.data.materials.append(mat_eye)

    # Strictly matte organic montral/lekku hide: Specular IOR Level = 0.22, coat = 0.0!
    mat_crown = make_pbr_material(
        "Mat_Togruta_HeadCrown",
        bc_path=lekku_tex["bc"],
        r_path=lekku_tex["r"],
        n_path=lekku_tex["n"],
        roughness=0.76,
        metallic=0.0,
        normal_strength=0.72,
        coat=0.0,
        specular_ior_level=0.22,
    )
    mat_bronze = make_pbr_material(
        "Mat_Togruta_BronzeMetal",
        bc_path=bronze_bc,
        r_path=bronze_r,
        n_path=bronze_n,
        metallic=0.86,
        roughness=0.38,
        normal_strength=0.85,
        coat=0.0,
        specular_ior_level=0.50,
    )
    mat_teeth = make_pbr_material(
        "Mat_Togruta_AkulTeeth",
        bc_path=ivory_bc,
        r_path=ivory_r,
        n_path=ivory_n,
        metallic=0.02,
        roughness=0.42,
        normal_strength=0.45,
        coat=0.0,
        specular_ior_level=0.35,
    )

    # 3. Sculpt unified seamless `Togruta_HeadCrown`
    crown_obj, _ = build_togruta_headcrown(head_obj, head_bvh, mat_crown)
    crown_bvh = build_bvh(crown_obj)

    # 4. Sculpt BVH-conformed regal Akul-tooth brow circlet & temple clasps
    circlet_obj, teeth_obj, circ_metrics = build_akul_circlet_and_teeth(
        head_bvh, crown_bvh, mat_bronze, mat_teeth
    )

    export_objs = [head_obj, eyes_obj, crown_obj, circlet_obj, teeth_obj]
    if lashes_obj is not None:
        export_objs.insert(2, lashes_obj)

    # 5. Verify ALL hard geometric & clearance invariants via BVHTree
    report = verify_all_invariants(head_obj, eyes_obj, crown_obj, circlet_obj, teeth_obj, circ_metrics)
    print("=== BVH GEOMETRIC INVARIANT REPORT ===")
    for k, v in report.items():
        print(f"  {k:26s}: {v}")
    print("=== MESH TRIANGLE COUNTS ===")
    for o in export_objs:
        print(f"  {o.name:24s}: {mesh_tri_count(o):6,d} tris | mats={[m.name for m in o.data.materials]}")

    # 6. Save sculpted base .blend (packed textures)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(SCULPT_BLEND_OUT))
    print(f"[BLEND] Saved sculpted scene to {SCULPT_BLEND_OUT}")

    # 7. Export final `head_togruta.glb`
    export_head_glb(export_objs, OUT_GLB)

    # 8. Render mandatory full-frame 4-panel EEVEE studio turnaround audit
    render_4panel_audit(OUT_GLB, AUDIT_IMG_OUT)

    print("TOGRUTA_HEAD_SCULPT_DONE")


if __name__ == "__main__":
    main()
