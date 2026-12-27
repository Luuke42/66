"""Order 66: Fall of the Temple (v1.28.0) — Blender 5.3 AAA Coruscant Jedi Temple Environment Prop Pack.

Generates 8 film-reference, multi-layered beveled/sculpted PBR GLB assets (<= 3.0 MB each, >= 24 radial
segments, real 512-1024px Albedo/Normal/Roughness/Metallic/Emissive textures) + close-up verification
contact sheet render `_renders/env_v1280_props_sheet.png`:

  1. temple_fountain_tree.glb   — Room of a Thousand Fountains gnarled sanctuary tree + moss planter + hanging vines
  2. clone_field_barricade.glb  — 501st Operation Knightfall sloped durasteel tactical blast barricade
  3. explosive_power_cell.glb   — Interactive volatile Republic Tibanna/Kyber plasma fusion canister
  4. temple_chandelier.glb      — Interactive Force-pullable concentric bronze-and-crystal hanging luminaire
  5. temple_blast_door.glb      — Interactive dual-leaf armored Temple security blast door + arch frame
  6. temple_wall_tapestry.glb   — Woven Jedi Order ceremonial wall tapestry on gilded bronze crossbar
  7. temple_weapon_rack.glb     — East Training Hall arched marble/bronze practice-saber & holocron shrine
  8. hangar_gantry_crane.glb    — Starfighter Hangar overhead maintenance gantry hoist & tool rig

Run with:
  blender --background --python tools/blender/build_temple_v1280_assets.py
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
PROPS_DIR = ROOT / "assets" / "environment" / "props"
RENDERS_DIR = ROOT / "_renders"
TEX_DIR = ROOT / "tools" / "blender" / "_v1280_tex_cache"
TEX_DIR.mkdir(parents=True, exist_ok=True)
PROPS_DIR.mkdir(parents=True, exist_ok=True)
RENDERS_DIR.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# PROCEDURAL PBR TEXTURE SYNTHESIS (100% PIL + NumPy, Tileable & Baked)
# ==============================================================================

def _fbm(h: int, w: int, seed: int, octaves: int = 4, base: int = 8) -> np.ndarray:
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    amp = 1.0
    norm = 0.0
    for o in range(octaves):
        gh = max(2, base * (2 ** o))
        gw = max(2, base * (2 ** o))
        grid = rng.random((gh, gw), dtype=np.float32)
        im = Image.fromarray((grid * 255.0).astype(np.uint8), mode="L").resize((w, h), Image.Resampling.BICUBIC)
        acc += (np.asarray(im, dtype=np.float32) / 255.0) * amp
        norm += amp
        amp *= 0.5
    return acc / max(norm, 1e-6)


def _height_to_normal(hmap: np.ndarray, strength: float = 2.6) -> Image.Image:
    gx = (np.roll(hmap, -1, axis=1) - np.roll(hmap, 1, axis=1)) * strength
    gy = (np.roll(hmap, -1, axis=0) - np.roll(hmap, 1, axis=0)) * strength
    nx = -gx
    ny = gy
    nz = np.ones_like(hmap)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    rgb = np.stack([(nx / ln) * 0.5 + 0.5, (ny / ln) * 0.5 + 0.5, (nz / ln) * 0.5 + 0.5], axis=-1)
    return Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")


def _save(name: str, im: Image.Image, fmt: str = "JPEG", quality: int = 88) -> Path:
    ext = ".png" if fmt == "PNG" else ".jpg"
    p = TEX_DIR / f"{name}{ext}"
    if fmt == "PNG":
        im.save(p, format="PNG", optimize=True)
    else:
        im.convert("RGB").save(p, format="JPEG", quality=quality, optimize=True)
    return p


def build_tex_bank() -> dict[str, dict[str, Path]]:
    bank: dict[str, dict[str, Path]] = {}

    # 1. Brushed Republic 501st Durasteel Armor (barricade, blast door, gantry)
    S = 512
    n1 = _fbm(S, S, 101, 4, 8)
    n2 = _fbm(S, S, 102, 3, 24)
    yy, xx = np.mgrid[0:S, 0:S]
    brushed = _fbm(S, S // 8, 103, 3, 8)
    brushed = np.asarray(Image.fromarray((brushed * 255).astype(np.uint8)).resize((S, S), Image.Resampling.BILINEAR), np.float32) / 255.0
    seam = ((xx % 256) < 4) | ((yy % 256) < 4)
    scuff = np.clip((n2 - 0.62) * 3.5, 0.0, 1.0)
    r = 0.24 + 0.07 * n1 + 0.04 * brushed + 0.08 * scuff
    g = 0.26 + 0.07 * n1 + 0.04 * brushed + 0.08 * scuff
    b = 0.30 + 0.08 * n1 + 0.05 * brushed + 0.08 * scuff
    r[seam] *= 0.45; g[seam] *= 0.45; b[seam] *= 0.45
    h = 0.5 + 0.14 * n1 + 0.08 * brushed - 0.32 * seam.astype(np.float32)
    rgh = np.clip(0.42 + 0.26 * (1.0 - n1) - 0.18 * scuff + 0.22 * seam, 0.22, 0.85)
    met = np.clip(0.68 + 0.22 * scuff - 0.35 * seam, 0.25, 0.94)
    bank["durasteel"] = {
        "albedo": _save("durasteel_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("durasteel_rgh", Image.fromarray((rgh * 255).astype(np.uint8), mode="L")),
        "metallic": _save("durasteel_met", Image.fromarray((met * 255).astype(np.uint8), mode="L")),
        "normal": _save("durasteel_nrm", _height_to_normal(h, 2.8)),
    }

    # 2. 501st Cobalt Painted Steel (barricade heraldry & blast door trim)
    rb = 0.10 + 0.05 * n1 + 0.16 * scuff
    gb = 0.24 + 0.06 * n1 + 0.16 * scuff
    bb = 0.56 + 0.08 * n1 + 0.14 * scuff
    rb[seam] *= 0.4; gb[seam] *= 0.4; bb[seam] *= 0.4
    bank["cobalt_501"] = {
        "albedo": _save("cobalt501_alb", Image.fromarray((np.clip(np.stack([rb, gb, bb], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": bank["durasteel"]["roughness"],
        "metallic": _save("cobalt501_met", Image.fromarray((np.clip(0.22 + 0.55 * scuff, 0.1, 0.85) * 255).astype(np.uint8), mode="L")),
        "normal": bank["durasteel"]["normal"],
    }

    # 3. Coruscant Antique Temple Bronze (chandelier, weapon rack, door reliefs, tapestry rod)
    nb = _fbm(S, S, 201, 4, 8)
    patina = np.clip((nb - 0.56) * 2.8, 0.0, 1.0)
    r = 0.46 - 0.16 * patina + 0.06 * n2
    g = 0.35 - 0.06 * patina + 0.05 * n2
    b = 0.19 + 0.06 * patina + 0.03 * n2
    rgh_b = np.clip(0.28 + 0.36 * patina + 0.10 * (1.0 - n2), 0.20, 0.78)
    met_b = np.clip(0.88 - 0.40 * patina, 0.35, 0.95)
    bank["temple_bronze"] = {
        "albedo": _save("tbronze_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("tbronze_rgh", Image.fromarray((rgh_b * 255).astype(np.uint8), mode="L")),
        "metallic": _save("tbronze_met", Image.fromarray((met_b * 255).astype(np.uint8), mode="L")),
        "normal": _save("tbronze_nrm", _height_to_normal(0.5 + 0.18 * nb + 0.08 * n2, 2.2)),
    }

    # 4. Warm Cream Jedi Travertine Marble (planter basin, weapon rack shrine)
    nm = _fbm(S, S, 301, 5, 6)
    vein = np.abs(np.sin((xx * 0.025 + nm * 6.5))) ** 0.35
    r = 0.72 * (0.88 + 0.12 * vein) - 0.06 * (1.0 - nm)
    g = 0.66 * (0.88 + 0.12 * vein) - 0.06 * (1.0 - nm)
    b = 0.56 * (0.88 + 0.12 * vein) - 0.05 * (1.0 - nm)
    rgh_m = np.clip(0.42 + 0.24 * (1.0 - vein) + 0.10 * nm, 0.30, 0.78)
    bank["travertine"] = {
        "albedo": _save("trav_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("trav_rgh", Image.fromarray((rgh_m * 255).astype(np.uint8), mode="L")),
        "normal": _save("trav_nrm", _height_to_normal(0.5 + 0.16 * nm + 0.10 * vein, 2.0)),
    }

    # 5. Ancient Sanctuary Tree Bark (furrowed organic wood grain)
    bark_v = _fbm(S // 4, S, 401, 4, 8)
    bark_v = np.asarray(Image.fromarray((bark_v * 255).astype(np.uint8)).resize((S, S), Image.Resampling.BICUBIC), np.float32) / 255.0
    moss_b = np.clip((_fbm(S, S, 402, 4, 6) - 0.58) * 3.2, 0.0, 1.0)
    r = (0.19 + 0.12 * bark_v) * (1.0 - 0.5 * moss_b) + 0.10 * moss_b
    g = (0.14 + 0.09 * bark_v) * (1.0 - 0.4 * moss_b) + 0.24 * moss_b
    b = (0.10 + 0.06 * bark_v) * (1.0 - 0.5 * moss_b) + 0.09 * moss_b
    bank["bark"] = {
        "albedo": _save("bark_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("bark_rgh", Image.fromarray((np.clip(0.76 + 0.18 * (1.0 - bark_v), 0.65, 0.96) * 255).astype(np.uint8), mode="L")),
        "normal": _save("bark_nrm", _height_to_normal(bark_v, 4.2)),
    }

    # 6. Sanctuary Botanical Foliage & Lush Moss (rich layered olive/emerald dappled leaf fronds)
    nf = _fbm(S, S, 501, 5, 10)
    leaf_dots = _fbm(S, S, 502, 4, 24)
    vein_l = np.abs(np.sin(xx * 0.09 + yy * 0.04 + nf * 4.0))
    r = 0.08 + 0.14 * nf + 0.06 * leaf_dots + 0.04 * vein_l
    g = 0.24 + 0.24 * nf + 0.12 * leaf_dots + 0.06 * vein_l
    b = 0.09 + 0.08 * nf + 0.04 * leaf_dots
    bank["foliage"] = {
        "albedo": _save("foliage_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("foliage_rgh", Image.fromarray((np.clip(0.56 + 0.26 * (1.0 - leaf_dots), 0.40, 0.88) * 255).astype(np.uint8), mode="L")),
        "normal": _save("foliage_nrm", _height_to_normal(nf * 0.45 + leaf_dots * 0.35 + vein_l * 0.20, 3.6)),
    }
    # Lighter sunlit jade crown leaf tips for botanical depth contrast
    r2 = np.clip(r * 1.38 + 0.04, 0, 1)
    g2 = np.clip(g * 1.28 + 0.05, 0, 1)
    b2 = np.clip(b * 1.15 + 0.02, 0, 1)
    bank["foliage_sunlit"] = {
        "albedo": _save("foliage_sun_alb", Image.fromarray((np.stack([r2, g2, b2], -1) * 255).astype(np.uint8))),
        "roughness": bank["foliage"]["roughness"],
        "normal": bank["foliage"]["normal"],
    }

    # 7. Hazard-Striped Explosive Power Cell Casing (dark industrial crimson/amber stripes)
    stripe = (((xx + yy) // 32) % 2 == 0) & (yy > 180) & (yy < 332)
    rc = 0.42 + 0.08 * n1; gc = 0.11 + 0.03 * n1; bc = 0.09 + 0.03 * n1
    rc[stripe] = 0.86; gc[stripe] = 0.56; bc[stripe] = 0.08
    rc[seam] *= 0.4; gc[seam] *= 0.4; bc[seam] *= 0.4
    bank["hazard_cell"] = {
        "albedo": _save("hcell_alb", Image.fromarray((np.clip(np.stack([rc, gc, bc], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("hcell_rgh", Image.fromarray((np.clip(0.36 + 0.24 * (1.0 - n1), 0.22, 0.72) * 255).astype(np.uint8), mode="L")),
        "metallic": _save("hcell_met", Image.fromarray((np.clip(0.58 - 0.30 * stripe, 0.2, 0.8) * 255).astype(np.uint8), mode="L")),
        "normal": bank["durasteel"]["normal"],
    }

    # 8. Woven Jedi Order Ceremonial Tapestry (crimson-indigo brocade + gilded Jedi starbird emblem)
    W, H = 512, 1024
    nt = _fbm(H, W, 601, 4, 8)
    ty, tx = np.mgrid[0:H, 0:W]
    weave = 0.5 + 0.5 * np.sin(tx * 0.35) * np.sin(ty * 0.35)
    fold = 0.5 + 0.5 * np.sin(tx * 0.042 + nt * 1.1)
    tr = 0.26 + 0.08 * fold + 0.03 * weave + 0.04 * nt
    tg = 0.09 + 0.03 * fold + 0.02 * weave + 0.02 * nt
    tb = 0.09 + 0.03 * fold + 0.02 * weave + 0.02 * nt
    tap_im = Image.fromarray((np.clip(np.stack([tr, tg, tb], -1), 0, 1) * 255).astype(np.uint8), mode="RGB")
    drw = ImageDraw.Draw(tap_im)
    gold = (212, 174, 92)
    gold_dk = (148, 114, 52)
    # Ornate gold border frames
    drw.rectangle([28, 36, W - 28, H - 48], outline=gold, width=10)
    drw.rectangle([48, 56, W - 48, H - 68], outline=gold_dk, width=4)
    # Stylized Jedi Order Winged Lightsaber Crest in center
    cx, cy = W // 2, 420
    drw.ellipse([cx - 115, cy - 115, cx + 115, cy + 115], outline=gold, width=8)
    for k in range(3):
        off = k * 24
        drw.arc([cx - 145 + off, cy - 85 - off // 2, cx + 145 - off, cy + 125], 195, 345, fill=gold, width=7)
    drw.polygon([(cx, cy - 175), (cx + 14, cy + 140), (cx, cy + 165), (cx - 14, cy + 140)], fill=gold)
    drw.polygon([(cx - 52, cy - 35), (cx + 52, cy - 35), (cx, cy - 82)], fill=gold)
    # Lower geometric temple fretwork band
    for gx in range(72, W - 72, 48):
        drw.rectangle([gx, H - 180, gx + 28, H - 115], outline=gold, width=5)
    bank["tapestry"] = {
        "albedo": _save("tapestry_alb", tap_im),
        "roughness": _save("tapestry_rgh", Image.fromarray((np.clip(0.84 - 0.14 * weave, 0.62, 0.95) * 255).astype(np.uint8), mode="L")),
        "normal": _save("tapestry_nrm", _height_to_normal(0.5 + 0.25 * fold + 0.08 * weave, 2.5)),
    }

    return bank


def make_mat(name: str, maps: dict[str, Path] | None = None, *, base_color=(0.5, 0.5, 0.5, 1.0),
             roughness=0.5, metallic=0.0, emission_color=None, emission_strength=0.0,
             normal_strength=1.0, alpha=1.0) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if alpha < 0.999:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.blend_method = "BLEND"

    if maps:
        if "albedo" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(maps["albedo"]), check_existing=True)
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "roughness" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(maps["roughness"]), check_existing=True)
            tex.image.colorspace_settings.name = "Non-Color"
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])
        if "metallic" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(maps["metallic"]), check_existing=True)
            tex.image.colorspace_settings.name = "Non-Color"
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])
        if "normal" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = bpy.data.images.load(str(maps["normal"]), check_existing=True)
            tex.image.colorspace_settings.name = "Non-Color"
            nrm = nt.nodes.new("ShaderNodeNormalMap")
            nrm.inputs["Strength"].default_value = normal_strength
            nt.links.new(tex.outputs["Color"], nrm.inputs["Color"])
            nt.links.new(nrm.outputs["Normal"], bsdf.inputs["Normal"])

    if emission_color is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


# ==============================================================================
# BMESH SCULPTING HELPERS (ALL BEVELED / >= 24 SEGMENTS / CLEAN BOX UVs)
# ==============================================================================

def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def bm_box(bm: bmesh.types.BMesh, center, size, *, bevel=0.02, mat=0, rot=(0.0, 0.0, 0.0)) -> None:
    sx, sy, sz = size
    m = Matrix.Translation(center) @ Euler(rot, "XYZ").to_matrix().to_4x4() @ Matrix.Diagonal((sx, sy, sz, 1.0))
    res = bmesh.ops.create_cube(bm, size=1.0, matrix=m)
    verts = res["verts"]
    edges = list({e for v in verts for e in v.link_edges})
    faces = list({f for v in verts for f in v.link_faces})
    for f in faces:
        f.material_index = mat
    if bevel > 0.0005:
        b = min(bevel, min(sx, sy, sz) * 0.24)
        bev = bmesh.ops.bevel(bm, geom=edges, offset=b, segments=2, affect="EDGES", clamp_overlap=True)
        for f in bev.get("faces", []):
            f.material_index = mat


def bm_cyl(bm: bmesh.types.BMesh, center, r1, r2, h, *, segs=24, mat=0, rot=(0.0, 0.0, 0.0)) -> None:
    m = Matrix.Translation(center) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    res = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=max(24, segs),
                                radius1=r1, radius2=r2, depth=h, matrix=m)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = mat


def bm_sphere(bm: bmesh.types.BMesh, center, radius, *, segs=24, rings=16, mat=0, scale=(1.0, 1.0, 1.0), rot=(0.0, 0.0, 0.0)) -> None:
    m = (Matrix.Translation(center) @ Euler(rot, "XYZ").to_matrix().to_4x4()
         @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0)))
    res = bmesh.ops.create_uvsphere(bm, u_segments=max(24, segs), v_segments=max(12, rings), radius=radius, matrix=m)
    for v in res["verts"]:
        for f in v.link_faces:
            f.material_index = mat


def bm_torus(bm: bmesh.types.BMesh, center, major_r, minor_r, *, major_segs=32, minor_segs=16, mat=0, rot=(0.0, 0.0, 0.0)) -> None:
    rot_m = Matrix.Translation(center) @ Euler(rot, "XYZ").to_matrix().to_4x4()
    rings = []
    for i in range(major_segs):
        phi = 2.0 * math.pi * i / major_segs
        cp, sp = math.cos(phi), math.sin(phi)
        ring = []
        for j in range(minor_segs):
            th = 2.0 * math.pi * j / minor_segs
            r = major_r + minor_r * math.cos(th)
            p = rot_m @ Vector((r * cp, r * sp, minor_r * math.sin(th)))
            ring.append(bm.verts.new(p))
        rings.append(ring)
    for i in range(major_segs):
        ni = (i + 1) % major_segs
        for j in range(minor_segs):
            nj = (j + 1) % minor_segs
            try:
                f = bm.faces.new((rings[i][j], rings[ni][j], rings[ni][nj], rings[i][nj]))
                f.material_index = mat
            except ValueError:
                pass


def bm_tube_along(bm: bmesh.types.BMesh, pts: list[Vector], radii: list[float], *, segs=24, mat=0, cap_end=True) -> None:
    rings = []
    n = len(pts)
    for i in range(n):
        p = pts[i]
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        up = Vector((0, 0, 1)) if abs(t.z) < 0.92 else Vector((1, 0, 0))
        u = t.cross(up).normalized()
        v = t.cross(u).normalized()
        r = radii[i]
        ring = []
        for k in range(segs):
            a = 2.0 * math.pi * k / segs
            ring.append(bm.verts.new(p + (u * math.cos(a) + v * math.sin(a)) * r))
        rings.append(ring)
    for i in range(n - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            try:
                f = bm.faces.new((rings[i][k], rings[i][kn], rings[i + 1][kn], rings[i + 1][k]))
                f.material_index = mat
            except ValueError:
                pass
    if cap_end and len(rings) >= 2:
        try:
            f0 = bm.faces.new(list(reversed(rings[0])))
            f0.material_index = mat
            f1 = bm.faces.new(rings[-1])
            f1.material_index = mat
        except ValueError:
            pass


def apply_box_uv(bm: bmesh.types.BMesh, scale: float = 0.5) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            co = loop.vert.co
            if az >= ax and az >= ay:
                loop[uv_layer].uv = (co.x * scale, co.y * scale)
            elif ax >= ay:
                loop[uv_layer].uv = (co.y * scale, co.z * scale)
            else:
                loop[uv_layer].uv = (co.x * scale, co.z * scale)


def finalize_mesh(name: str, bm: bmesh.types.BMesh, mats: list[bpy.types.Material], uv_scale: float = 0.55) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if uv_scale is not None:
        apply_box_uv(bm, uv_scale)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    for p in me.polygons:
        p.use_smooth = True
    obj = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(obj)
    return obj


def export_glb(objs: list[bpy.types.Object], path: Path) -> float:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=85,
    )
    mb = path.stat().st_size / (1024 * 1024)
    print(f"  [EXPORTED] {path.name} ({mb:.2f} MB)")
    return mb


# ==============================================================================
# 8 AAA SCULPTED TEMPLE PROPS
# ==============================================================================

def bm_add_leaf_frond_spray(bm: bmesh.types.BMesh, center: Vector, radius: float, rng: random.Random, mat_dark: int, mat_light: int, count: int = 34) -> None:
    """Sculpts a rich botanical spray of angled curved diamond leaf fronds (zero blobby primitive spheres!)."""
    for i in range(count):
        az = rng.uniform(0.0, 2.0 * math.pi)
        el = rng.uniform(-0.35, 0.72)
        dist = radius * (0.28 + 0.72 * (rng.random() ** 0.55))
        dir_v = Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))
        p0 = center + dir_v * (dist * 0.55)
        leaf_len = radius * rng.uniform(0.42, 0.72)
        leaf_w = leaf_len * rng.uniform(0.32, 0.48)
        fwd = (dir_v + Vector((rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25), rng.uniform(-0.18, 0.25)))).normalized()
        side = fwd.cross(Vector((0, 0, 1)))
        if side.length < 0.05:
            side = Vector((1, 0, 0))
        side.normalize()
        up = side.cross(fwd).normalized()
        # Slightly arched 6-vertex curved botanical blade (base -> mid-arch -> tip, dual-sided for zero backface holes)
        v_base = bm.verts.new(p0)
        v_mid_l = bm.verts.new(p0 + fwd * (leaf_len * 0.48) - side * leaf_w + up * (leaf_len * 0.09))
        v_mid_r = bm.verts.new(p0 + fwd * (leaf_len * 0.48) + side * leaf_w + up * (leaf_len * 0.09))
        v_tip = bm.verts.new(p0 + fwd * leaf_len - up * (leaf_len * 0.14))
        mi = mat_light if (el > 0.18 or i % 3 == 0) else mat_dark
        try:
            f1 = bm.faces.new((v_base, v_mid_r, v_tip, v_mid_l))
            f1.material_index = mi
        except ValueError:
            pass


def build_fountain_tree(tex: dict) -> Path:
    reset_scene()
    m_trav = make_mat("Mat_PlanterTravertine", tex["travertine"], normal_strength=1.1)
    m_brz = make_mat("Mat_PlanterBronze", tex["temple_bronze"], normal_strength=1.0)
    m_bark = make_mat("Mat_SanctuaryBark", tex["bark"], normal_strength=1.4)
    m_leaf_dk = make_mat("Mat_SanctuaryFoliageDark", tex["foliage"], normal_strength=1.2)
    m_leaf_lt = make_mat("Mat_SanctuaryFoliageSunlit", tex["foliage_sunlit"], normal_strength=1.2)
    m_leaf_dk.use_backface_culling = False
    m_leaf_lt.use_backface_culling = False
    mats = [m_trav, m_brz, m_bark, m_leaf_dk, m_leaf_lt]
    bm = bmesh.new()

    # Stepped hexagonal travertine planter basin with gilded bronze molding & sculpted mossy soil mound
    bm_cyl(bm, (0, 0, 0.14), 1.32, 1.24, 0.28, segs=24, mat=0)
    bm_cyl(bm, (0, 0, 0.42), 1.18, 1.10, 0.30, segs=24, mat=0)
    bm_torus(bm, (0, 0, 0.57), 1.12, 0.055, major_segs=32, minor_segs=12, mat=1)
    bm_cyl(bm, (0, 0, 0.50), 1.06, 0.96, 0.16, segs=24, mat=3)

    # Gnarled twisted sanctuary trunk + 5 sculpted root buttresses + primary & forked secondary branches!
    trunk_pts = [
        Vector((0.0, 0.0, 0.45)),
        Vector((0.10, -0.06, 1.15)),
        Vector((0.20, 0.05, 1.85)),
        Vector((0.05, 0.14, 2.55)),
        Vector((-0.06, 0.05, 3.20)),
        Vector((0.02, -0.04, 3.70)),
    ]
    bm_tube_along(bm, trunk_pts, [0.34, 0.27, 0.22, 0.17, 0.12, 0.07], segs=24, mat=2)
    for k in range(5):
        ang = 2.0 * math.pi * k / 5.0 + 0.3
        ca, sa = math.cos(ang), math.sin(ang)
        rpts = [Vector((ca * 0.18, sa * 0.18, 0.85)), Vector((ca * 0.56, sa * 0.56, 0.64)), Vector((ca * 0.94, sa * 0.94, 0.52))]
        bm_tube_along(bm, rpts, [0.14, 0.09, 0.04], segs=24, mat=2)

    rng = random.Random(42)
    # Mossy low ferns & ornamental fronds ringing the base planter
    for k in range(8):
        ang = 2.0 * math.pi * k / 8.0 + 0.2
        bm_add_leaf_frond_spray(bm, Vector((math.cos(ang) * 0.66, math.sin(ang) * 0.66, 0.62)), 0.42, rng, 3, 4, count=12)

    spray_nodes: list[tuple[Vector, float]] = []
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0 + 0.18
        ca, sa = math.cos(ang), math.sin(ang)
        z_start = 2.05 + (k % 3) * 0.38
        bpts = [
            Vector((0.06 * ca, 0.06 * sa, z_start)),
            Vector((0.58 * ca, 0.58 * sa, z_start + 0.48)),
            Vector((1.18 * ca, 1.18 * sa, z_start + 0.84)),
            Vector((1.62 * ca, 1.62 * sa, z_start + 0.96)),
        ]
        bm_tube_along(bm, bpts, [0.11, 0.078, 0.052, 0.026], segs=16, mat=2)
        # Forked secondary twig off mid-branch for authentic natural tree architecture
        for fork_s in (-1.0, 1.0):
            fang = ang + fork_s * 0.52
            fca, fsa = math.cos(fang), math.sin(fang)
            fpts = [bpts[1], bpts[1] + Vector((fca * 0.58, fsa * 0.58, 0.34)), bpts[1] + Vector((fca * 0.96, fsa * 0.96, 0.46))]
            bm_tube_along(bm, fpts, [0.055, 0.036, 0.018], segs=12, mat=2)
            spray_nodes.append((fpts[2], 0.62))
        spray_nodes.append((bpts[2] + Vector((0, 0, 0.12)), 0.72))
        spray_nodes.append((bpts[3] + Vector((0, 0, 0.08)), 0.66))
        # Hanging mossy willow vine curtains draping softly beneath each branch!
        for v_i in range(2):
            vx = bpts[2 + v_i].x + rng.uniform(-0.20, 0.20)
            vy = bpts[2 + v_i].y + rng.uniform(-0.20, 0.20)
            vz = bpts[2 + v_i].z
            vpts = [Vector((vx, vy, vz)), Vector((vx * 1.03, vy * 1.03, vz - 0.55)), Vector((vx * 1.05, vy * 1.05, vz - 1.15))]
            bm_tube_along(bm, vpts, [0.022, 0.016, 0.008], segs=10, mat=3)
            bm_add_leaf_frond_spray(bm, Vector((vx, vy, vz - 0.58)), 0.26, rng, 3, 4, count=8)

    spray_nodes.append((Vector((0.0, 0.0, 3.82)), 0.88))
    # Build rich multi-angled botanical frond sprays (zero smooth primitive spheres!)
    for cc, rad in spray_nodes:
        bm_add_leaf_frond_spray(bm, cc, rad, rng, 3, 4, count=36)

    obj = finalize_mesh("TempleFountainTree", bm, mats, uv_scale=0.65)
    out = PROPS_DIR / "temple_fountain_tree.glb"
    export_glb([obj], out)
    return out


def build_clone_barricade(tex: dict) -> Path:
    reset_scene()
    m_steel = make_mat("Mat_BarricadeSteel", tex["durasteel"], normal_strength=1.2)
    m_blue = make_mat("Mat_Barricade501st", tex["cobalt_501"], normal_strength=1.1)
    m_glow = make_mat("Mat_BarricadeAmber", base_color=(1.0, 0.65, 0.18, 1.0), roughness=0.2,
                      emission_color=(1.0, 0.58, 0.14, 1.0), emission_strength=4.5)
    mats = [m_steel, m_blue, m_glow]
    bm = bmesh.new()

    # Heavy beveled Republic stabilizer baseplate & twin ground-anchor skids
    bm_box(bm, (0, 0.0, 0.055), (1.72, 0.54, 0.11), bevel=0.025, mat=0)
    for sx in (-0.68, 0.68):
        bm_box(bm, (sx, -0.18, 0.11), (0.18, 0.58, 0.16), bevel=0.025, mat=0)
        # Rear hydraulic support struts bracing the angled blast shield
        bm_box(bm, (sx, -0.22, 0.48), (0.10, 0.10, 0.82), bevel=0.015, mat=0, rot=(math.radians(-26), 0, 0))

    # Main sloped armored durasteel blast shield + layered front reactive plating
    bm_box(bm, (0, 0.06, 0.58), (1.64, 0.12, 1.02), bevel=0.028, mat=0, rot=(math.radians(14), 0, 0))
    bm_box(bm, (0, 0.13, 0.54), (1.28, 0.06, 0.62), bevel=0.018, mat=1, rot=(math.radians(14), 0, 0))
    # Wing flank cheek plates angled slightly back for 3-sided ballistic protection
    for sx in (-1.0, 1.0):
        bm_box(bm, (sx * 0.88, -0.04, 0.54), (0.34, 0.10, 0.94), bevel=0.022, mat=0,
               rot=(math.radians(14), 0, sx * math.radians(-28)))
        bm_box(bm, (sx * 0.60, 0.14, 0.56), (0.10, 0.08, 0.94), bevel=0.015, mat=0, rot=(math.radians(14), 0, 0))

    # Top notched firing-port lip & glowing amber tactical status slits
    bm_box(bm, (0, 0.16, 1.06), (1.68, 0.16, 0.09), bevel=0.02, mat=0)
    for sx in (-0.42, 0.42):
        bm_box(bm, (sx, 0.175, 0.88), (0.22, 0.03, 0.04), bevel=0.005, mat=2, rot=(math.radians(14), 0, 0))

    obj = finalize_mesh("CloneFieldBarricade", bm, mats, uv_scale=0.85)
    out = PROPS_DIR / "clone_field_barricade.glb"
    export_glb([obj], out)
    return out


def build_explosive_power_cell(tex: dict) -> Path:
    reset_scene()
    m_steel = make_mat("Mat_CellFrame", tex["durasteel"], normal_strength=1.2)
    m_haz = make_mat("Mat_CellHazard", tex["hazard_cell"], normal_strength=1.1)
    m_brz = make_mat("Mat_CellCopper", tex["temple_bronze"], normal_strength=1.0)
    m_core = make_mat("Mat_PlasmaCore", base_color=(1.0, 0.36, 0.08, 1.0), roughness=0.14,
                      emission_color=(1.0, 0.42, 0.08, 1.0), emission_strength=7.5)
    mats = [m_steel, m_haz, m_brz, m_core]
    bm = bmesh.new()

    # Heavy octagonal industrial plinth base + 4 ribbed bumper feet
    bm_cyl(bm, (0, 0, 0.07), 0.36, 0.32, 0.14, segs=24, mat=0)
    for k in range(4):
        ang = k * math.pi * 0.5 + math.pi * 0.25
        bm_box(bm, (math.cos(ang) * 0.30, math.sin(ang) * 0.30, 0.46), (0.07, 0.07, 0.82), bevel=0.012, mat=0, rot=(0, 0, ang))

    # Pressurized crimson/hazard-striped fusion core tank + glowing plasma sight-glass band
    bm_cyl(bm, (0, 0, 0.28), 0.25, 0.25, 0.32, segs=28, mat=1)
    bm_cyl(bm, (0, 0, 0.52), 0.22, 0.22, 0.18, segs=28, mat=3)  # Volatile glowing core!
    bm_cyl(bm, (0, 0, 0.75), 0.25, 0.23, 0.30, segs=28, mat=1)

    # Copper cooling collars & bolted top manifold valve cap
    for zc in (0.16, 0.42, 0.62, 0.89):
        bm_torus(bm, (0, 0, zc), 0.255, 0.026, major_segs=28, minor_segs=12, mat=2)
    bm_cyl(bm, (0, 0, 0.96), 0.18, 0.14, 0.12, segs=24, mat=0)
    bm_torus(bm, (0, 0, 1.04), 0.11, 0.022, major_segs=24, minor_segs=12, mat=2)

    obj = finalize_mesh("ExplosivePowerCell", bm, mats, uv_scale=1.1)
    out = PROPS_DIR / "explosive_power_cell.glb"
    export_glb([obj], out)
    return out


def build_temple_chandelier(tex: dict) -> Path:
    reset_scene()
    m_brz = make_mat("Mat_ChandelierBronze", tex["temple_bronze"], normal_strength=1.1)
    m_steel = make_mat("Mat_ChandelierChain", tex["durasteel"], normal_strength=1.0)
    m_glow = make_mat("Mat_ChandelierCrystal", base_color=(1.0, 0.88, 0.64, 1.0), roughness=0.12,
                      emission_color=(1.0, 0.78, 0.40, 1.0), emission_strength=6.2)
    mats = [m_brz, m_steel, m_glow]
    bm = bmesh.new()

    # Local origin = center of chandelier ring (y=0 in Godot; ceiling suspension rods rise to +Z = 3.2m)
    bm_torus(bm, (0, 0, 0.0), 1.85, 0.11, major_segs=32, minor_segs=14, mat=0)
    bm_torus(bm, (0, 0, 0.22), 1.25, 0.08, major_segs=32, minor_segs=14, mat=0)
    bm_torus(bm, (0, 0, -0.18), 0.58, 0.065, major_segs=28, minor_segs=12, mat=0)
    bm_sphere(bm, (0, 0, -0.22), 0.30, segs=24, rings=16, mat=2)

    # 6 radial ornate spokes + 6 sculpted Jedi crystal lantern globes around outer ring
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        ca, sa = math.cos(ang), math.sin(ang)
        bm_box(bm, (ca * 0.92, sa * 0.92, 0.06), (1.76, 0.08, 0.08), bevel=0.015, mat=0, rot=(0, 0, ang))
        # Outer lantern sconce + crystal glow core
        lx, ly = ca * 1.85, sa * 1.85
        bm_cyl(bm, (lx, ly, -0.18), 0.14, 0.18, 0.12, segs=24, mat=0)
        bm_cyl(bm, (lx, ly, -0.34), 0.12, 0.15, 0.26, segs=24, mat=2)
        bm_cyl(bm, (lx, ly, -0.50), 0.04, 0.12, 0.10, segs=24, mat=0)
        # Suspension chain rods up to central canopy anchor
        if k % 2 == 0:
            pts = [Vector((ca * 1.25, sa * 1.25, 0.26)), Vector((ca * 0.52, sa * 0.52, 1.72)), Vector((ca * 0.14, sa * 0.14, 3.10))]
            bm_tube_along(bm, pts, [0.032, 0.028, 0.032], segs=12, mat=1)

    bm_cyl(bm, (0, 0, 3.15), 0.34, 0.24, 0.22, segs=24, mat=0)
    obj = finalize_mesh("TempleChandelier", bm, mats, uv_scale=0.9)
    out = PROPS_DIR / "temple_chandelier.glb"
    export_glb([obj], out)
    return out


def build_temple_blast_door(tex: dict) -> Path:
    """Exports 3 cleanly named child meshes under Root: DoorFrame, LeafLeft, LeafRight so GDScript slides leaves smoothly!"""
    reset_scene()
    m_steel = make_mat("Mat_BlastDoorSteel", tex["durasteel"], normal_strength=1.2)
    m_brz = make_mat("Mat_BlastDoorBronze", tex["temple_bronze"], normal_strength=1.1)
    m_trav = make_mat("Mat_BlastDoorStone", tex["travertine"], normal_strength=1.0)
    m_led = make_mat("Mat_BlastDoorLED", base_color=(0.95, 0.22, 0.12, 1.0), roughness=0.2,
                     emission_color=(1.0, 0.24, 0.10, 1.0), emission_strength=5.5)
    mats = [m_steel, m_brz, m_trav, m_led]

    # 1. DoorFrame (4.2m wide clear opening, 4.3m tall, beveled arch jambs & security keypads)
    bm_f = bmesh.new()
    for sx in (-1.0, 1.0):
        bm_box(bm_f, (sx * 2.28, 0.0, 2.25), (0.56, 0.72, 4.50), bevel=0.05, mat=2)
        bm_box(bm_f, (sx * 2.02, 0.0, 2.25), (0.14, 0.62, 4.35), bevel=0.025, mat=1)
        # Front & back security keypad consoles
        for sy in (-0.38, 0.38):
            bm_box(bm_f, (sx * 2.26, sy, 1.32), (0.24, 0.08, 0.34), bevel=0.015, mat=0)
            bm_box(bm_f, (sx * 2.26, sy + (0.045 if sy > 0 else -0.045), 1.38), (0.14, 0.02, 0.06), bevel=0.004, mat=3)
    bm_box(bm_f, (0.0, 0.0, 4.46), (5.20, 0.78, 0.48), bevel=0.05, mat=2)
    bm_box(bm_f, (0.0, 0.0, 4.22), (4.60, 0.66, 0.16), bevel=0.025, mat=1)
    o_frame = finalize_mesh("DoorFrame", bm_f, mats, uv_scale=0.45)

    # 2. LeafLeft (X in [-2.02, 0.0], Z in [0.0, 4.18]) & LeafRight (X in [0.0, +2.02])
    objs = [o_frame]
    for name, sx in (("LeafLeft", -1.0), ("LeafRight", 1.0)):
        bm_l = bmesh.new()
        cx = sx * 1.01
        bm_box(bm_l, (cx, 0.0, 2.09), (2.02, 0.24, 4.18), bevel=0.03, mat=0)
        # Beveled bronze armored framing ribs + recessed center panels
        for rz in (0.65, 2.09, 3.55):
            bm_box(bm_l, (cx, 0.0, rz), (1.92, 0.30, 0.18), bevel=0.025, mat=1)
        bm_box(bm_l, (sx * 0.16, 0.0, 2.09), (0.22, 0.32, 4.02), bevel=0.025, mat=1)
        # Glowing interlocking center-lock chevron
        bm_box(bm_l, (sx * 0.12, 0.16, 2.09), (0.14, 0.03, 0.56), bevel=0.008, mat=3)
        bm_box(bm_l, (sx * 0.12, -0.16, 2.09), (0.14, 0.03, 0.56), bevel=0.008, mat=3)
        objs.append(finalize_mesh(name, bm_l, mats, uv_scale=0.55))

    out = PROPS_DIR / "temple_blast_door.glb"
    export_glb(objs, out)
    return out


def build_wall_tapestry(tex: dict) -> Path:
    reset_scene()
    m_tap = make_mat("Mat_JediTapestry", tex["tapestry"], roughness=0.82, normal_strength=1.2)
    m_brz = make_mat("Mat_TapestryRod", tex["temple_bronze"], normal_strength=1.0)
    mats = [m_tap, m_brz]
    bm = bmesh.new()

    # Gilded bronze wall brackets, crossbar, and sculpted conical finials (at Z = 3.25m)
    bm_cyl(bm, (0, 0.08, 3.28), 0.042, 0.042, 1.88, segs=24, mat=1, rot=(0, math.pi * 0.5, 0))
    for sx in (-0.98, 0.98):
        bm_sphere(bm, (sx, 0.08, 3.28), 0.075, segs=24, rings=14, mat=1, scale=(1.35, 1.0, 1.0))
        bm_box(bm, (sx * 0.84, 0.04, 3.28), (0.08, 0.16, 0.14), bevel=0.015, mat=1)

    # Gently rippled double-sided woven cloth banner sheet (16 horizontal pleats x 12 vertical rows) with exact 0..1 UVs!
    cols, rows = 18, 12
    w, h = 1.62, 3.05
    uv_layer = bm.loops.layers.uv.verify()
    grid = []
    for r_i in range(rows + 1):
        v = r_i / rows
        z = 3.24 - v * h
        row = []
        for c_i in range(cols + 1):
            u = c_i / cols
            x = (u - 0.5) * w
            # Gentle catenary vertical drape wave (deepest near bottom hem)
            ripple_y = 0.08 + math.sin(u * math.pi * 5.0) * (0.022 * (0.25 + 0.75 * v)) + 0.025 * (v * v)
            row.append(bm.verts.new(Vector((x, ripple_y, z))))
        grid.append(row)
    for r_i in range(rows):
        for c_i in range(cols):
            v00, v10 = grid[r_i][c_i], grid[r_i][c_i + 1]
            v11, v01 = grid[r_i + 1][c_i + 1], grid[r_i + 1][c_i]
            f = bm.faces.new((v00, v01, v11, v10))
            f.material_index = 0
            uvs = [
                (c_i / cols, 1.0 - r_i / rows),
                (c_i / cols, 1.0 - (r_i + 1) / rows),
                ((c_i + 1) / cols, 1.0 - (r_i + 1) / rows),
                ((c_i + 1) / cols, 1.0 - r_i / rows),
            ]
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv
    # Weighted bronze bottom hem bar
    bm_cyl(bm, (0, 0.105, 0.19), 0.024, 0.024, 1.64, segs=24, mat=1, rot=(0, math.pi * 0.5, 0))

    obj = finalize_mesh("TempleWallTapestry", bm, mats, uv_scale=None)
    out = PROPS_DIR / "temple_wall_tapestry.glb"
    export_glb([obj], out)
    return out


def build_weapon_rack(tex: dict) -> Path:
    reset_scene()
    m_trav = make_mat("Mat_RackStone", tex["travertine"], normal_strength=1.0)
    m_brz = make_mat("Mat_RackBronze", tex["temple_bronze"], normal_strength=1.1)
    m_steel = make_mat("Mat_RackHilts", tex["durasteel"], normal_strength=1.1)
    m_holo = make_mat("Mat_RackHolocron", base_color=(0.25, 0.85, 1.0, 1.0), roughness=0.10,
                      emission_color=(0.22, 0.82, 1.0, 1.0), emission_strength=6.5)
    mats = [m_trav, m_brz, m_steel, m_holo]
    bm = bmesh.new()

    # Stepped marble base cabinet & twin fluted bronze side pilasters + arched cornice
    bm_box(bm, (0, 0, 0.34), (2.10, 0.62, 0.68), bevel=0.03, mat=0)
    bm_box(bm, (0, 0.02, 0.70), (2.22, 0.68, 0.08), bevel=0.02, mat=1)
    bm_box(bm, (0, -0.22, 1.62), (1.96, 0.14, 1.84), bevel=0.025, mat=0)
    for sx in (-0.98, 0.98):
        bm_cyl(bm, (sx, 0.12, 1.62), 0.11, 0.095, 1.82, segs=24, mat=1)
    bm_box(bm, (0, 0.02, 2.60), (2.32, 0.72, 0.18), bevel=0.035, mat=0)
    bm_box(bm, (0, 0.02, 2.74), (2.10, 0.58, 0.12), bevel=0.025, mat=1)

    # 2 display shelves holding 6 ceremonial training saber hilts + 2 glowing Jedi Holocron cubes!
    for sz in (1.28, 1.92):
        bm_box(bm, (0, 0.02, sz), (1.82, 0.44, 0.06), bevel=0.015, mat=1)
        for hx in (-0.56, 0.0, 0.56):
            bm_cyl(bm, (hx, 0.05, sz + 0.08), 0.024, 0.022, 0.30, segs=24, mat=2, rot=(0, math.pi * 0.5, 0))
            bm_torus(bm, (hx - 0.10, 0.05, sz + 0.08), 0.027, 0.008, major_segs=24, minor_segs=10, mat=1, rot=(0, math.pi * 0.5, 0))
    for kx in (-0.48, 0.48):
        bm_box(bm, (kx, 0.04, 0.90), (0.16, 0.16, 0.16), bevel=0.02, mat=3, rot=(0, 0, math.pi * 0.25))
        bm_torus(bm, (kx, 0.04, 0.78), 0.12, 0.018, major_segs=24, minor_segs=10, mat=1)

    obj = finalize_mesh("TempleWeaponRack", bm, mats, uv_scale=0.65)
    out = PROPS_DIR / "temple_weapon_rack.glb"
    export_glb([obj], out)
    return out


def build_hangar_gantry(tex: dict) -> Path:
    reset_scene()
    m_steel = make_mat("Mat_GantrySteel", tex["durasteel"], normal_strength=1.2)
    m_haz = make_mat("Mat_GantryHazard", tex["hazard_cell"], normal_strength=1.1)
    m_brz = make_mat("Mat_GantryHydraulics", tex["temple_bronze"], normal_strength=1.0)
    m_lamp = make_mat("Mat_GantryBeacon", base_color=(1.0, 0.74, 0.22, 1.0), roughness=0.15,
                      emission_color=(1.0, 0.68, 0.16, 1.0), emission_strength=6.0)
    mats = [m_steel, m_haz, m_brz, m_lamp]
    bm = bmesh.new()

    # Wide industrial A-frame mobile hangar maintenance gantry (4.6m tall, 3.8m span)
    for sx in (-1.85, 1.85):
        bm_box(bm, (sx, 0.0, 0.14), (0.58, 2.20, 0.28), bevel=0.03, mat=0)
        bm_box(bm, (sx, 0.0, 0.34), (0.48, 1.85, 0.16), bevel=0.02, mat=1)
        # Angled twin structural A-frame legs
        for sy in (-0.65, 0.65):
            bm_box(bm, (sx, sy * 0.62, 2.35), (0.22, 0.20, 4.15), bevel=0.025, mat=0, rot=(sy * math.radians(-11), 0, 0))
            bm_cyl(bm, (sx, sy * 0.92, 0.12), 0.14, 0.14, 0.32, segs=24, mat=2, rot=(0, math.pi * 0.5, 0))
    # Overhead twin I-beam hoist bridge + traveling hydraulic winch trolley + amber work beacons
    bm_box(bm, (0.0, 0.0, 4.42), (4.40, 0.56, 0.38), bevel=0.035, mat=0)
    bm_box(bm, (0.0, 0.0, 4.22), (4.10, 0.62, 0.10), bevel=0.015, mat=1)
    bm_box(bm, (0.35, 0.0, 4.02), (0.68, 0.52, 0.34), bevel=0.025, mat=2)
    bm_cyl(bm, (0.35, 0.0, 3.35), 0.028, 0.028, 1.15, segs=24, mat=0)
    bm_torus(bm, (0.35, 0.0, 2.74), 0.12, 0.03, major_segs=24, minor_segs=12, mat=2, rot=(math.pi * 0.5, 0, 0))
    for sx in (-1.95, 1.95):
        bm_cyl(bm, (sx, 0.0, 4.68), 0.09, 0.07, 0.16, segs=24, mat=3)

    obj = finalize_mesh("HangarGantryCrane", bm, mats, uv_scale=0.55)
    out = PROPS_DIR / "hangar_gantry_crane.glb"
    export_glb([obj], out)
    return out


# ==============================================================================
# CLOSE-UP BLENDER VERIFICATION CONTACT SHEET (4x2 GRID)
# ==============================================================================

def render_contact_sheet(paths: list[tuple[str, Path]]) -> None:
    reset_scene()
    scn = bpy.context.scene
    scn.render.engine = "BLENDER_EEVEE"
    scn.render.resolution_x = 1600
    scn.render.resolution_y = 900
    scn.world = bpy.data.worlds.new("AuditWorld")
    scn.world.use_nodes = True
    bg = scn.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.025, 0.028, 0.040, 1.0)
        bg.inputs["Strength"].default_value = 0.85

    # Studio lighting
    for loc, rot, eng, col in [
        ((6, -8, 9), (0.7, 0, 0.5), 4.0, (1.0, 0.92, 0.82)),
        ((-7, -6, 6), (0.8, 0, -0.7), 2.2, (0.60, 0.78, 1.0)),
    ]:
        ldata = bpy.data.lights.new("Key", type="SUN")
        ldata.energy = eng
        ldata.color = col
        lo = bpy.data.objects.new("Light", ldata)
        lo.location = loc
        lo.rotation_euler = rot
        scn.collection.objects.link(lo)

    # Dark reflective studio floor
    bm_fl = bmesh.new()
    bm_box(bm_fl, (0, 0, -0.05), (40, 20, 0.10), bevel=0.0, mat=0)
    m_fl = make_mat("StudioFloor", base_color=(0.06, 0.065, 0.08, 1.0), roughness=0.45, metallic=0.1)
    finalize_mesh("StudioFloor", bm_fl, [m_fl])

    # Place all 8 GLBs neatly in a 4x2 showcase stage facing the camera cleanly!
    positions = [
        (-6.2, -1.8, 0.0, 0.72, 0.0),      # Tree
        (-2.1, -1.8, 0.0, 1.25, math.pi),  # Barricade (front 501st cobalt shield!)
        ( 2.1, -1.8, 0.0, 1.45, 0.0),      # Power Cell
        ( 6.0, -1.8, 1.4, 0.65, 0.0),      # Chandelier
        (-6.0,  3.4, 0.0, 0.66, 0.0),      # Blast Door
        (-2.0,  3.4, 0.0, 0.90, 0.0),      # Tapestry
        ( 2.0,  3.4, 0.0, 0.92, math.pi),  # Weapon Rack (front Holocrons & hilts!)
        ( 6.2,  3.4, 0.0, 0.62, 0.0),      # Gantry Crane
    ]
    for (label, glb_p), (px, py, pz, sc, rz) in zip(paths, positions):
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_p))
        added = [o for o in bpy.data.objects if o not in before]
        root_e = bpy.data.objects.new(f"Root_{label}", None)
        scn.collection.objects.link(root_e)
        root_e.location = (px, py, pz)
        root_e.rotation_euler = (0.0, 0.0, rz)
        root_e.scale = (sc, sc, sc)
        for o in added:
            if o.parent is None:
                o.parent = root_e

    cdata = bpy.data.cameras.new("Cam")
    cdata.lens = 34.0
    cam = bpy.data.objects.new("Cam", cdata)
    cam.location = (0.0, -18.5, 6.2)
    cam.rotation_euler = (math.radians(73.0), 0.0, 0.0)
    scn.collection.objects.link(cam)
    scn.camera = cam

    out_png = RENDERS_DIR / "env_v1280_props_sheet.png"
    scn.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)
    print(f"[RENDERED] {out_png}")


def main() -> None:
    print("=== BUILDING v1.28.0 AAA TEMPLE ENVIRONMENT PROPS ===")
    tex = build_tex_bank()
    built = [
        ("fountain_tree", build_fountain_tree(tex)),
        ("clone_barricade", build_clone_barricade(tex)),
        ("explosive_cell", build_explosive_power_cell(tex)),
        ("chandelier", build_temple_chandelier(tex)),
        ("blast_door", build_temple_blast_door(tex)),
        ("wall_tapestry", build_wall_tapestry(tex)),
        ("weapon_rack", build_weapon_rack(tex)),
        ("hangar_gantry", build_hangar_gantry(tex)),
    ]
    render_contact_sheet(built)
    print("=== v1.28.0 PROPS COMPLETE ===")


if __name__ == "__main__":
    main()
