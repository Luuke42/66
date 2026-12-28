"""Order 66: Fall of the Temple (v1.30.0) — Blender 5.3 AAA Episode III Temple Landmark Pack.

Generates 4 film-reference, multi-layered beveled/sculpted PBR GLB landmarks (<= 4.0 MB each,
>= 24 radial segments, real 512px Albedo/Normal/Roughness/Metallic/Emissive textures) +
a 2x2 close-up EEVEE verification audit sheet rendered to scratch for mandatory visual review:

  1. temple_archive_bust.glb    — Jocasta Nu's Sculpted Bronze Jedi Master Bust (cast from real anatomical
                                   MakeHuman elder head + master hair over sculpted Jedi mantle & marble pedestal)
  2. temple_holo_starmap.glb    — Interactive Rotating Holographic Galaxy Star-Map Pedestal (Map Room)
  3. temple_recall_beacon.glb   — Episode III Jedi Temple Recall Beacon Terminal (High Council Sanctuary)
  4. temple_crashed_speeder.glb — Smoking Battle-Damaged 501st BARC Recon Speeder Wreckage (Exterior Steps)

Run with:
  blender --background --python tools/blender/build_temple_v1300_assets.py
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
PROPS_DIR = ROOT / "assets" / "environment" / "props"
HEAD_GLB = ROOT / "assets" / "characters" / "jedi_heads" / "head_mh_male_elder.glb"
HAIR_GLB = ROOT / "assets" / "characters" / "jedi_hair" / "hair_long_master.glb"
BODY_GLB = ROOT / "assets" / "characters" / "jedi_body_male.glb"
TEX_DIR = ROOT / "tools" / "blender" / "_v1300_tex_cache"
SCRATCH_DIR = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch"
)
TEX_DIR.mkdir(parents=True, exist_ok=True)
PROPS_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)


# ==============================================================================
# PROCEDURAL PBR TEXTURE SYNTHESIS (PIL + NumPy)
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
        im = Image.fromarray((grid * 255.0).astype(np.uint8), mode="L").resize(
            (w, h), Image.Resampling.BICUBIC
        )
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


def _save(name: str, im: Image.Image, fmt: str = "JPEG", quality: int = 89) -> Path:
    ext = ".png" if fmt == "PNG" else ".jpg"
    p = TEX_DIR / f"{name}{ext}"
    if fmt == "PNG":
        im.save(p, format="PNG", optimize=True)
    else:
        im.convert("RGB").save(p, format="JPEG", quality=quality, optimize=True)
    return p


def build_tex_bank() -> dict[str, dict[str, Path]]:
    bank: dict[str, dict[str, Path]] = {}
    S = 512
    yy, xx = np.mgrid[0:S, 0:S]

    # 1. Cast Sculpted Museum Bronze (Archive Bust + Beacon Pylons + Star-Map Gimbal)
    n1 = _fbm(S, S, 701, 5, 8)
    n2 = _fbm(S, S, 702, 4, 24)
    patina = np.clip((n1 - 0.58) * 2.6, 0.0, 1.0)
    polish = np.clip((0.52 - n2) * 2.4, 0.0, 1.0)
    r = 0.46 - 0.14 * patina + 0.14 * polish
    g = 0.35 - 0.04 * patina + 0.10 * polish
    b = 0.19 + 0.06 * patina + 0.05 * polish
    rgh = np.clip(0.26 + 0.34 * patina - 0.12 * polish + 0.08 * n2, 0.15, 0.72)
    met = np.clip(0.93 - 0.34 * patina, 0.48, 0.97)
    bank["sculpted_bronze"] = {
        "albedo": _save("sbronze_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("sbronze_rgh", Image.fromarray((rgh * 255).astype(np.uint8), mode="L")),
        "metallic": _save("sbronze_met", Image.fromarray((met * 255).astype(np.uint8), mode="L")),
        "normal": _save("sbronze_nrm", _height_to_normal(0.5 + 0.14 * n1 + 0.10 * n2, 2.0)),
    }

    # 2. Polished Nero Marquina Dark Temple Marble (Archive Bust Pedestal & Beacon Base)
    nm = _fbm(S, S, 711, 5, 6)
    nm2 = _fbm(S, S, 712, 4, 16)
    vein = np.exp(-np.abs(np.sin(xx * 0.022 + yy * 0.014 + nm * 6.2)) * 18.0)
    vein_gold = np.exp(-np.abs(np.sin(xx * 0.015 - yy * 0.024 + nm2 * 5.0)) * 22.0) * 0.58
    r = 0.075 + 0.03 * nm + 0.48 * vein + 0.56 * vein_gold
    g = 0.080 + 0.03 * nm + 0.45 * vein + 0.43 * vein_gold
    b = 0.095 + 0.035 * nm + 0.42 * vein + 0.22 * vein_gold
    rgh_m = np.clip(0.16 + 0.18 * (1.0 - nm) + 0.15 * vein, 0.11, 0.46)
    bank["dark_marble"] = {
        "albedo": _save("dmarble_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("dmarble_rgh", Image.fromarray((rgh_m * 255).astype(np.uint8), mode="L")),
        "normal": _save("dmarble_nrm", _height_to_normal(0.5 + 0.08 * nm + 0.12 * vein, 1.8)),
    }

    # 3. Warm Ivory Temple Travertine (Star-Map Dais & Recall Beacon Podium)
    nt = _fbm(S, S, 721, 5, 6)
    tvein = np.abs(np.sin(xx * 0.02 + nt * 5.8)) ** 0.4
    r = 0.75 * (0.88 + 0.12 * tvein) - 0.05 * (1.0 - nt)
    g = 0.68 * (0.88 + 0.12 * tvein) - 0.05 * (1.0 - nt)
    b = 0.57 * (0.88 + 0.12 * tvein) - 0.04 * (1.0 - nt)
    rgh_t = np.clip(0.30 + 0.22 * (1.0 - tvein) + 0.08 * nt, 0.20, 0.66)
    bank["ivory_travertine"] = {
        "albedo": _save("itrav_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("itrav_rgh", Image.fromarray((rgh_t * 255).astype(np.uint8), mode="L")),
        "normal": _save("itrav_nrm", _height_to_normal(0.5 + 0.15 * nt + 0.10 * tvein, 2.0)),
    }

    # 4. 501st Battle-Scarred BARC Speeder Hull (Republic White Alloy + 501st Cobalt Stripe + Charring)
    ns1 = _fbm(S, S, 731, 4, 8)
    ns2 = _fbm(S, S, 732, 4, 24)
    seam = ((xx % 128) < 3) | ((yy % 128) < 3)
    scorch = np.clip((ns1 - 0.56) * 2.8, 0.0, 1.0)
    chip = np.clip((ns2 - 0.69) * 4.5, 0.0, 1.0)
    stripe = (xx > 180) & (xx < 332)
    r = np.where(stripe, 0.10 + 0.05 * ns1, 0.78 + 0.07 * ns1)
    g = np.where(stripe, 0.26 + 0.06 * ns1, 0.79 + 0.07 * ns1)
    b = np.where(stripe, 0.64 + 0.08 * ns1, 0.82 + 0.06 * ns1)
    r = r * (1.0 - 0.72 * scorch) + 0.06 * scorch + 0.18 * chip
    g = g * (1.0 - 0.74 * scorch) + 0.05 * scorch + 0.19 * chip
    b = b * (1.0 - 0.76 * scorch) + 0.05 * scorch + 0.21 * chip
    r[seam] *= 0.42; g[seam] *= 0.42; b[seam] *= 0.42
    rgh_s = np.clip(0.32 + 0.40 * scorch - 0.16 * chip + 0.16 * seam, 0.16, 0.88)
    met_s = np.clip(0.28 + 0.58 * chip - 0.18 * scorch, 0.10, 0.90)
    bank["speeder_hull_501"] = {
        "albedo": _save("barc501_alb", Image.fromarray((np.clip(np.stack([r, g, b], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("barc501_rgh", Image.fromarray((rgh_s * 255).astype(np.uint8), mode="L")),
        "metallic": _save("barc501_met", Image.fromarray((met_s * 255).astype(np.uint8), mode="L")),
        "normal": _save("barc501_nrm", _height_to_normal(0.5 + 0.14 * ns2 - 0.28 * seam.astype(np.float32) - 0.12 * scorch, 2.8)),
    }

    # 5. Scorched Gunmetal Chassis / Engine Steel
    rg = 0.20 + 0.08 * ns1 + 0.12 * chip - 0.07 * scorch
    gg = 0.21 + 0.08 * ns1 + 0.12 * chip - 0.07 * scorch
    bg = 0.24 + 0.08 * ns1 + 0.13 * chip - 0.08 * scorch
    rg[seam] *= 0.45; gg[seam] *= 0.45; bg[seam] *= 0.45
    bank["charred_gunmetal"] = {
        "albedo": _save("cgun_alb", Image.fromarray((np.clip(np.stack([rg, gg, bg], -1), 0, 1) * 255).astype(np.uint8))),
        "roughness": _save("cgun_rgh", Image.fromarray((np.clip(0.32 + 0.36 * scorch - 0.14 * chip, 0.18, 0.86) * 255).astype(np.uint8), mode="L")),
        "metallic": _save("cgun_met", Image.fromarray((np.clip(0.82 - 0.24 * scorch, 0.40, 0.94) * 255).astype(np.uint8), mode="L")),
        "normal": bank["speeder_hull_501"]["normal"],
    }

    # 6. Illuminated Console Glyph Panel (Aurebesh-style Republic tactical keys)
    im_c = Image.new("RGB", (512, 512), (16, 20, 28))
    em_c = Image.new("RGB", (512, 512), (0, 0, 0))
    dc = ImageDraw.Draw(im_c)
    de = ImageDraw.Draw(em_c)
    dc.rectangle([16, 16, 496, 496], outline=(112, 92, 56), width=8)
    for row in range(6):
        y0 = 46 + row * 72
        for col_i in range(6):
            x0 = 42 + col_i * 74
            is_accent = ((row + col_i) % 5 == 0)
            key_c = (48, 175, 240) if not is_accent else (255, 138, 42)
            dc.rounded_rectangle([x0, y0, x0 + 58, y0 + 48], radius=6, fill=(28, 36, 48), outline=(92, 108, 130), width=2)
            de.rounded_rectangle([x0 + 8, y0 + 12, x0 + 50, y0 + 36], radius=4, fill=key_c)
            dc.rounded_rectangle([x0 + 8, y0 + 12, x0 + 50, y0 + 36], radius=4, fill=key_c)
    bank["console_panel"] = {
        "albedo": _save("console_alb", im_c),
        "emissive": _save("console_emi", em_c),
    }

    return bank


# ==============================================================================
# BLENDER SCENE / BMESH HELPERS
# ==============================================================================

def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for col in list(bpy.data.collections):
        bpy.data.collections.remove(col)


def _load_image(path: Path, colorspace: str = "sRGB") -> bpy.types.Image:
    im = bpy.data.images.load(str(path), check_existing=True)
    im.colorspace_settings.name = colorspace
    try:
        im.pack()
    except Exception:
        pass
    return im


def make_mat(
    name: str,
    maps: dict[str, Path] | None = None,
    *,
    base_color=(0.5, 0.5, 0.5, 1.0),
    roughness=0.45,
    metallic=0.0,
    emission_color=None,
    emission_strength=0.0,
    normal_strength=1.0,
    alpha=1.0,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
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
        if hasattr(mat, "blend_method"):
            mat.blend_method = "BLEND"

    if maps:
        if "albedo" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = _load_image(maps["albedo"], "sRGB")
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        if "roughness" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = _load_image(maps["roughness"], "Non-Color")
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])
        if "metallic" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = _load_image(maps["metallic"], "Non-Color")
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])
        if "normal" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = _load_image(maps["normal"], "Non-Color")
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_strength
            nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
        if "emissive" in maps:
            tex = nt.nodes.new("ShaderNodeTexImage")
            tex.image = _load_image(maps["emissive"], "sRGB")
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
            bsdf.inputs["Emission Strength"].default_value = max(emission_strength, 2.8)
    if emission_color is not None and emission_strength > 0.0:
        bsdf.inputs["Emission Color"].default_value = emission_color
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def _xform(loc=(0, 0, 0), rot=(0, 0, 0), scale=(1, 1, 1)) -> Matrix:
    return (
        Matrix.Translation(Vector(loc))
        @ Euler(rot, "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((scale[0], scale[1], scale[2], 1.0))
    )


def _merge_bm(dst: bmesh.types.BMesh, src: bmesh.types.BMesh) -> None:
    vmap = {v: dst.verts.new(v.co) for v in src.verts}
    for f in src.faces:
        try:
            nf = dst.faces.new([vmap[v] for v in f.verts])
            nf.material_index = f.material_index
            nf.smooth = f.smooth
        except ValueError:
            pass
    src.free()


def bm_box(bm: bmesh.types.BMesh, loc, size, *, rot=(0, 0, 0), bevel=0.0, segs=2, mat=0) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cube(tmp, size=1.0)
    for v in tmp.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    if bevel > 0.0:
        bmesh.ops.bevel(
            tmp,
            geom=list(tmp.edges),
            offset=bevel,
            segments=segs,
            affect="EDGES",
            clamp_overlap=True,
        )
    bmesh.ops.transform(tmp, matrix=_xform(loc, rot), verts=tmp.verts)
    for f in tmp.faces:
        f.material_index = mat
        f.smooth = bevel > 0.0
    _merge_bm(bm, tmp)


def bm_cyl(bm: bmesh.types.BMesh, loc, r_bot, r_top, depth, *, segs=32, rot=(0, 0, 0), mat=0, cap=True) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_cone(
        tmp,
        cap_ends=cap,
        cap_tris=False,
        segments=max(24, segs),
        radius1=r_bot,
        radius2=r_top,
        depth=depth,
    )
    bmesh.ops.transform(tmp, matrix=_xform(loc, rot), verts=tmp.verts)
    for f in tmp.faces:
        f.material_index = mat
        f.smooth = True
    _merge_bm(bm, tmp)


def bm_sphere(bm: bmesh.types.BMesh, loc, radii, *, u_segs=32, v_segs=24, rot=(0, 0, 0), mat=0) -> None:
    tmp = bmesh.new()
    bmesh.ops.create_uvsphere(tmp, u_segments=max(24, u_segs), v_segments=max(16, v_segs), radius=1.0)
    rx, ry, rz = radii if isinstance(radii, (tuple, list)) else (radii, radii, radii)
    for v in tmp.verts:
        v.co.x *= rx
        v.co.y *= ry
        v.co.z *= rz
    bmesh.ops.transform(tmp, matrix=_xform(loc, rot), verts=tmp.verts)
    for f in tmp.faces:
        f.material_index = mat
        f.smooth = True
    _merge_bm(bm, tmp)


def bm_torus(bm: bmesh.types.BMesh, loc, major_r, minor_r, *, major_segs=36, minor_segs=16, rot=(0, 0, 0), mat=0) -> None:
    tmp = bmesh.new()
    ms = max(24, major_segs)
    ns = max(12, minor_segs)
    rings = []
    for i in range(ms):
        a = (i / ms) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        ring = []
        for j in range(ns):
            b = (j / ns) * math.tau
            r = major_r + minor_r * math.cos(b)
            z = minor_r * math.sin(b)
            ring.append(tmp.verts.new((r * ca, r * sa, z)))
        rings.append(ring)
    for i in range(ms):
        r0 = rings[i]
        r1 = rings[(i + 1) % ms]
        for j in range(ns):
            jn = (j + 1) % ns
            f = tmp.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
            f.material_index = mat
            f.smooth = True
    bmesh.ops.transform(tmp, matrix=_xform(loc, rot), verts=tmp.verts)
    _merge_bm(bm, tmp)


def bm_loft_rings(
    bm: bmesh.types.BMesh,
    rings_xyz: list[list[tuple[float, float, float]]],
    *,
    mat=0,
    cap_bottom=True,
    cap_top=True,
    rot=(0, 0, 0),
    loc=(0, 0, 0),
) -> None:
    tmp = bmesh.new()
    v_rings = [[tmp.verts.new(p) for p in ring] for ring in rings_xyz]
    n = len(v_rings[0])
    for ri in range(len(v_rings) - 1):
        r0 = v_rings[ri]
        r1 = v_rings[ri + 1]
        for j in range(n):
            jn = (j + 1) % n
            f = tmp.faces.new((r0[j], r0[jn], r1[jn], r1[j]))
            f.material_index = mat
            f.smooth = True
    if cap_bottom and n >= 3:
        center = sum((v.co for v in v_rings[0]), Vector()) / float(n)
        vc = tmp.verts.new(center)
        for j in range(n):
            jn = (j + 1) % n
            f = tmp.faces.new((v_rings[0][jn], v_rings[0][j], vc))
            f.material_index = mat
            f.smooth = True
    if cap_top and n >= 3:
        center = sum((v.co for v in v_rings[-1]), Vector()) / float(n)
        vc = tmp.verts.new(center)
        for j in range(n):
            jn = (j + 1) % n
            f = tmp.faces.new((v_rings[-1][j], v_rings[-1][jn], vc))
            f.material_index = mat
            f.smooth = True
    bmesh.ops.recalc_face_normals(tmp, faces=tmp.faces)
    bmesh.ops.transform(tmp, matrix=_xform(loc, rot), verts=tmp.verts)
    _merge_bm(bm, tmp)


def finalize_mesh(
    name: str,
    bm: bmesh.types.BMesh,
    mats: list[bpy.types.Material],
    uv_scale: float = 0.85,
    parent: bpy.types.Object | None = None,
    location=(0.0, 0.0, 0.0),
) -> bpy.types.Object:
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            if az >= ax and az >= ay:
                lp[uv_layer].uv = (co.x * uv_scale, co.y * uv_scale)
            elif ax >= ay and ax >= az:
                lp[uv_layer].uv = (co.y * uv_scale, co.z * uv_scale)
            else:
                lp[uv_layer].uv = (co.x * uv_scale, co.z * uv_scale)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in mats:
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    if parent is not None:
        obj.parent = parent
    return obj


def export_glb(objs: list[bpy.types.Object], out_path: Path) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="JPEG",
        export_jpeg_quality=88,
        export_yup=True,
    )
    sz_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORTED] {out_path.name} ({sz_mb:.2f} MB)")


# ==============================================================================
# 1. TEMPLE ARCHIVE BUST — Real Anatomical Cast-Bronze Jedi Master Bust!
# ==============================================================================

def _sculpt_ring(z: float, rx: float, ry: float, segs: int, fn=None) -> list[tuple[float, float, float]]:
    pts = []
    for i in range(segs):
        a = (i / segs) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        x = rx * ca
        y = ry * sa
        dz = 0.0
        if fn is not None:
            x, y, dz = fn(a, x, y)
        pts.append((x, y, z + dz))
    return pts


def _import_bronze_cast_meshes(glb_path: Path, mat_bronze: bpy.types.Material, skip_keywords: tuple[str, ...] = ()) -> list[bpy.types.Object]:
    """Imports a sculpted character head/hair GLB and converts its meshes into solid cast museum bronze."""
    if not glb_path.exists():
        return []
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    added = [o for o in bpy.data.objects if o not in before]
    kept: list[bpy.types.Object] = []
    bpy.context.view_layer.update()
    for o in added:
        low = o.name.lower()
        if o.type != "MESH" or any(k in low for k in skip_keywords):
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        # Bake world transform into mesh vertices & detach from any GLTF empty/armature
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        o.data.transform(mw)
        o.modifiers.clear()
        o.vertex_groups.clear()
        # Clean decimate to crisp museum-sculpture budget & smooth shade
        if len(o.data.polygons) > 3500:
            dec = o.modifiers.new("CastDecimate", "DECIMATE")
            dec.ratio = min(1.0, 3200.0 / float(len(o.data.polygons)))
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier=dec.name)
        for p in o.data.polygons:
            p.use_smooth = True
        o.data.materials.clear()
        o.data.materials.append(mat_bronze)
        kept.append(o)
    return kept


def build_archive_bust(tex: dict) -> Path:
    reset_scene()
    m_marble = make_mat("Mat_ArchiveDarkMarble", tex["dark_marble"], normal_strength=1.15)
    m_bronze = make_mat("Mat_ArchiveSculptBronze", tex["sculpted_bronze"], normal_strength=1.10)
    m_gold = make_mat(
        "Mat_ArchiveGildedTrim",
        tex["sculpted_bronze"],
        roughness=0.22,
        metallic=0.95,
        normal_strength=0.85,
    )
    m_glow = make_mat(
        "Mat_ArchivePedestalGlow",
        base_color=(0.38, 0.84, 1.0, 1.0),
        roughness=0.18,
        emission_color=(0.30, 0.80, 1.0, 1.0),
        emission_strength=4.2,
    )
    mats = [m_marble, m_bronze, m_gold, m_glow]

    root = bpy.data.objects.new("TempleArchiveBustRoot", None)
    bpy.context.scene.collection.objects.link(root)

    # --- Stepped Illuminated Dark-Marble Pedestal + Classical Jedi Robe Mantle ---
    bm = bmesh.new()
    bm_box(bm, (0, 0, 0.06), (0.72, 0.72, 0.12), bevel=0.02, mat=0)
    bm_box(bm, (0, 0, 0.15), (0.64, 0.64, 0.08), bevel=0.016, mat=2)
    bm_box(bm, (0, 0, 0.62), (0.52, 0.52, 0.88), bevel=0.02, mat=0)
    for sx in (-0.25, 0.25):
        for sy in (-0.25, 0.25):
            bm_cyl(bm, (sx, sy, 0.62), 0.038, 0.034, 0.86, segs=24, mat=2)
    bm_box(bm, (0, 0, 0.23), (0.545, 0.545, 0.026), bevel=0.005, mat=3)
    bm_box(bm, (0, 0, 1.01), (0.545, 0.545, 0.028), bevel=0.005, mat=3)
    bm_box(bm, (0, -0.268, 0.78), (0.28, 0.025, 0.14), bevel=0.008, mat=2)
    bm_box(bm, (0, -0.278, 0.78), (0.22, 0.012, 0.08), bevel=0.004, mat=3)
    # Turned classical museum bronze pedestal socle (sits directly under real sculpted Jedi bust shoulders!)
    bm_box(bm, (0, 0, 1.10), (0.62, 0.62, 0.09), bevel=0.02, mat=0)
    bm_box(bm, (0, 0, 1.165), (0.54, 0.54, 0.05), bevel=0.012, mat=2)
    bm_cyl(bm, (0, 0, 1.24), 0.165, 0.118, 0.11, segs=36, mat=1)
    bm_torus(bm, (0, 0, 1.20), 0.158, 0.022, major_segs=36, minor_segs=14, mat=2)
    bm_cyl(bm, (0, 0, 1.32), 0.118, 0.142, 0.08, segs=36, mat=1)

    o_ped = finalize_mesh("ArchiveBustPedestalAndMantle", bm, mats, uv_scale=0.85, parent=root)

    # --- Cast Real Sculpted Jedi Shoulders + MakeHuman Elder Head & Hair into Solid Museum Bronze ---
    cast_objs: list[bpy.types.Object] = []
    # 1. Build a seamless classical museum-cast bronze shoulder & Jedi V-tunic bust (continuous smooth loft, zero jagged cuts!)
    SEGS = 48
    bm_bust = bmesh.new()
    def _museum_bust_ring(z: float, rx: float, ry: float, v_depth: float = 0.0, slope_y: float = 0.0):
        pts = []
        for i in range(SEGS):
            a = (i / SEGS) * math.tau
            ca, sa = math.cos(a), math.sin(a)
            front = max(0.0, -sa)
            # Subtle classical V-shaped Jedi tunic crossover fold on front chest + organic trapezius slope
            lapel = math.exp(-((abs(ca) - 0.34) / 0.16) ** 2) * front * v_depth
            v_cut = math.exp(-(ca / 0.15) ** 2) * front * v_depth * 0.75
            x = rx * ca
            y = ry * sa - lapel + v_cut + slope_y
            # Classical anatomical shoulder curvature (slightly lower at outer deltoid tips)
            dz = -0.018 * (ca * ca) if z >= 1.54 else 0.0
            pts.append((x, y, z + dz))
        return pts

    bust_rings = [
        _museum_bust_ring(1.30, 0.082, 0.072),
        _museum_bust_ring(1.36, 0.128, 0.088, 0.004),
        _museum_bust_ring(1.42, 0.188, 0.104, 0.008),
        _museum_bust_ring(1.48, 0.242, 0.114, 0.012),
        _museum_bust_ring(1.54, 0.268, 0.114, 0.014),
        _museum_bust_ring(1.585, 0.236, 0.104, 0.012),
        _museum_bust_ring(1.620, 0.158, 0.092, 0.008),
        _museum_bust_ring(1.650, 0.092, 0.084, 0.002),
    ]
    bm_loft_rings(bm_bust, bust_rings, mat=0, cap_bottom=True, cap_top=True)
    # Apply continuous spherical-cylindrical UVs (zero planar seam down the nose/chest!)
    bmesh.ops.recalc_face_normals(bm_bust, faces=bm_bust.faces)
    uv_b = bm_bust.loops.layers.uv.verify()
    for f in bm_bust.faces:
        f.smooth = True
        for lp in f.loops:
            co = lp.vert.co
            u = (math.atan2(co.x, -co.y) / math.tau + 0.5) * 1.4
            v = (co.z - 1.25) * 1.6
            lp[uv_b].uv = (u, v)
    mesh_bust = bpy.data.meshes.new("ArchiveBustTorso")
    bm_bust.to_mesh(mesh_bust)
    bm_bust.free()
    mesh_bust.materials.append(m_bronze)
    o_bust = bpy.data.objects.new("ArchiveBustTorso", mesh_bust)
    bpy.context.scene.collection.objects.link(o_bust)
    o_bust.parent = root
    cast_objs.append(o_bust)

    # 2. Cast real anatomical MakeHuman Elder Head & Flowing Master Hair seated seamlessly into the bronze collar (Z=1.622m)!
    head_objs = _import_bronze_cast_meshes(HEAD_GLB, m_bronze, skip_keywords=("eyelash", "teeth", "tongue"))
    hair_objs = _import_bronze_cast_meshes(HAIR_GLB, m_bronze)
    if head_objs:
        all_pts = [Vector(co) for ho in head_objs for co in ho.bound_box]
        min_z = min(p.z for p in all_pts)
        max_z = max(p.z for p in all_pts)
        cx = 0.5 * (min(p.x for p in all_pts) + max(p.x for p in all_pts))
        cy = 0.5 * (min(p.y for p in all_pts) + max(p.y for p in all_pts))
        h_span = max(max_z - min_z, 0.10)
        scale_f = 0.355 / h_span
        for o in head_objs + hair_objs:
            M = (
                Matrix.Translation((0.0, -0.036, 1.565))
                @ Matrix.Diagonal((scale_f, scale_f, scale_f, 1.0))
                @ Matrix.Translation((-cx, -cy, -min_z))
            )
            o.data.transform(M)
            # Continuous cylindrical UV unwrap (zero vertical seam down center of face!)
            bm_uv = bmesh.new()
            bm_uv.from_mesh(o.data)
            uv_l = bm_uv.loops.layers.uv.verify()
            for f in bm_uv.faces:
                f.smooth = True
                for lp in f.loops:
                    co = lp.vert.co
                    u = (math.atan2(co.x, co.y) / math.tau + 0.5) * 1.4
                    v = (co.z - 1.65) * 2.2
                    lp[uv_l].uv = (u, v)
            bm_uv.to_mesh(o.data)
            bm_uv.free()
            o.parent = root
            cast_objs.append(o)

    out = PROPS_DIR / "temple_archive_bust.glb"
    export_glb([root, o_ped] + cast_objs, out)
    return out


# ==============================================================================
# 2. TEMPLE HOLO STARMAP — Ethereal Galaxy Star-Map (Zero Solid Bucket Cone!)
# ==============================================================================

def build_holo_starmap(tex: dict) -> Path:
    reset_scene()
    m_trav = make_mat("Mat_StarMapTravertine", tex["ivory_travertine"], normal_strength=1.05)
    m_marble = make_mat("Mat_StarMapDarkMarble", tex["dark_marble"], normal_strength=1.10)
    m_bronze = make_mat("Mat_StarMapBronze", tex["sculpted_bronze"], normal_strength=1.20)
    m_console = make_mat("Mat_StarMapConsole", tex["console_panel"], emission_strength=3.2)
    m_holo = make_mat(
        "Mat_StarMapHoloBlue",
        base_color=(0.18, 0.78, 1.0, 0.68),
        roughness=0.10,
        emission_color=(0.22, 0.84, 1.0, 1.0),
        emission_strength=5.6,
        alpha=0.68,
    )
    m_holo_core = make_mat(
        "Mat_StarMapHoloGold",
        base_color=(0.88, 0.96, 1.0, 0.90),
        roughness=0.05,
        emission_color=(0.56, 0.94, 1.0, 1.0),
        emission_strength=7.8,
        alpha=0.90,
    )

    root = bpy.data.objects.new("TempleHoloStarmapRoot", None)
    bpy.context.scene.collection.objects.link(root)

    # --- Static Ornate Pedestal & Precision Optical Emitter Base ---
    bm_base = bmesh.new()
    base_mats = [m_trav, m_marble, m_bronze, m_console, m_holo_core]
    bm_cyl(bm_base, (0, 0, 0.08), 1.18, 1.08, 0.16, segs=36, mat=1)
    bm_cyl(bm_base, (0, 0, 0.22), 0.98, 0.86, 0.14, segs=36, mat=0)
    bm_torus(bm_base, (0, 0, 0.29), 0.88, 0.032, major_segs=36, minor_segs=14, mat=2)
    bm_cyl(bm_base, (0, 0, 0.62), 0.64, 0.56, 0.64, segs=36, mat=1)
    for i in range(8):
        a = (i / 8.0) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        bm_box(bm_base, (ca * 0.68, sa * 0.68, 0.58), (0.14, 0.24, 0.68), rot=(0, math.radians(-10), a), bevel=0.018, mat=2)
        if i % 2 == 0:
            bm_box(bm_base, (ca * 0.86, sa * 0.86, 0.82), (0.34, 0.22, 0.10), rot=(0, math.radians(32), a), bevel=0.014, mat=2)
            bm_box(bm_base, (ca * 0.89, sa * 0.89, 0.86), (0.26, 0.16, 0.03), rot=(0, math.radians(32), a), bevel=0.005, mat=3)
    bm_cyl(bm_base, (0, 0, 0.99), 0.84, 0.90, 0.12, segs=36, mat=0)
    bm_torus(bm_base, (0, 0, 1.06), 0.78, 0.038, major_segs=36, minor_segs=16, mat=2)
    bm_torus(bm_base, (0, 0, 1.07), 0.44, 0.026, major_segs=36, minor_segs=14, mat=2)
    bm_cyl(bm_base, (0, 0, 1.04), 0.34, 0.40, 0.06, segs=32, mat=4)
    for i in range(6):
        a = (i / 6.0) * math.tau
        bm_box(bm_base, (math.cos(a) * 0.50, math.sin(a) * 0.50, 1.15), (0.09, 0.18, 0.22), rot=(0, math.radians(26), a), bevel=0.012, mat=2)
    o_base = finalize_mesh("StarMapPedestal", bm_base, base_mats, uv_scale=0.75, parent=root)

    # --- Ethereal Holographic Galaxy Hierarchy (NO solid cone! Delicate projection filaments + star clusters!) ---
    holo_mats = [m_holo, m_holo_core]

    bm_gal = bmesh.new()
    # Luminous Coruscant Galactic Core + concentric hyperspace sector rings
    bm_sphere(bm_gal, (0, 0, 0), (0.14, 0.14, 0.07), u_segs=28, v_segs=18, mat=1)
    for rr, mr in ((0.28, 0.010), (0.52, 0.009), (0.76, 0.008), (0.98, 0.007)):
        bm_torus(bm_gal, (0, 0, 0), rr, mr, major_segs=48, minor_segs=10, mat=0)
    # 5 dense logarithmic spiral arms of sculpted star systems & glowing planet nodes
    for arm in range(5):
        base_a = arm * (math.tau / 5.0)
        for step in range(14):
            t = (step + 1) / 14.0
            r = 0.15 + t * 0.86
            ang = base_a + t * 2.55
            z_off = math.sin(t * math.pi * 2.4 + arm) * 0.055
            rad = 0.028 * (1.0 - 0.55 * t) + 0.007
            bm_sphere(
                bm_gal,
                (r * math.cos(ang), r * math.sin(ang), z_off),
                (rad, rad, rad),
                u_segs=16,
                v_segs=12,
                mat=(1 if step % 3 == 0 else 0),
            )
    # Delicate holographic projection light rays (6 slender angled emitter filaments + 2 floating aperture rings)
    bm_torus(bm_gal, (0, 0, -0.58), 0.36, 0.010, major_segs=36, minor_segs=10, mat=1)
    bm_torus(bm_gal, (0, 0, -0.32), 0.52, 0.008, major_segs=36, minor_segs=10, mat=0)
    for i in range(6):
        a = (i / 6.0) * math.tau
        bm_cyl(
            bm_gal,
            (math.cos(a) * 0.40, math.sin(a) * 0.40, -0.38),
            0.005,
            0.008,
            0.76,
            segs=16,
            rot=(math.sin(a) * math.radians(-22), math.cos(a) * math.radians(22), 0.0),
            mat=0,
        )
    o_gal = finalize_mesh("HoloSpiralArms", bm_gal, holo_mats, uv_scale=1.0, parent=root, location=(0.0, 0.0, 1.84))

    bm_r1 = bmesh.new()
    bm_torus(bm_r1, (0, 0, 0), 1.02, 0.014, major_segs=48, minor_segs=12, rot=(math.radians(24), math.radians(12), 0), mat=0)
    for i in range(8):
        a = (i / 8.0) * math.tau
        bm_box(bm_r1, (math.cos(a) * 1.02, math.sin(a) * 1.02, 0.0), (0.04, 0.04, 0.04), rot=(0, 0, a), bevel=0.005, mat=1)
    o_r1 = finalize_mesh("HoloRingInner", bm_r1, holo_mats, uv_scale=1.0, parent=root, location=(0.0, 0.0, 1.84))

    bm_r2 = bmesh.new()
    bm_torus(bm_r2, (0, 0, 0), 1.15, 0.012, major_segs=48, minor_segs=12, rot=(math.radians(-32), math.radians(-18), 0), mat=0)
    bm_torus(bm_r2, (0, 0, 0), 1.20, 0.007, major_segs=48, minor_segs=12, rot=(math.radians(58), math.radians(14), 0), mat=1)
    o_r2 = finalize_mesh("HoloRingOuter", bm_r2, holo_mats, uv_scale=1.0, parent=root, location=(0.0, 0.0, 1.84))

    out = PROPS_DIR / "temple_holo_starmap.glb"
    export_glb([root, o_base, o_gal, o_r1, o_r2], out)
    return out


# ==============================================================================
# 3. TEMPLE RECALL BEACON — Episode III Beacon Console + Jedi Starbird Holo Core
# ==============================================================================

def build_recall_beacon(tex: dict) -> Path:
    reset_scene()
    m_trav = make_mat("Mat_BeaconTravertine", tex["ivory_travertine"], normal_strength=1.05)
    m_marble = make_mat("Mat_BeaconDarkMarble", tex["dark_marble"], normal_strength=1.10)
    m_bronze = make_mat("Mat_BeaconBronze", tex["sculpted_bronze"], normal_strength=1.22)
    m_console = make_mat("Mat_BeaconConsole", tex["console_panel"], emission_strength=3.4)
    m_holo_red = make_mat(
        "Mat_BeaconHoloSignal",
        base_color=(1.0, 0.20, 0.12, 0.72),
        roughness=0.10,
        emission_color=(1.0, 0.22, 0.12, 1.0),
        emission_strength=6.4,
        alpha=0.72,
    )
    m_holo_core = make_mat(
        "Mat_BeaconHoloCore",
        base_color=(1.0, 0.76, 0.54, 0.90),
        roughness=0.05,
        emission_color=(1.0, 0.44, 0.20, 1.0),
        emission_strength=8.2,
        alpha=0.90,
    )

    root = bpy.data.objects.new("TempleRecallBeaconRoot", None)
    bpy.context.scene.collection.objects.link(root)

    bm_body = bmesh.new()
    body_mats = [m_trav, m_marble, m_bronze, m_console]
    bm_cyl(bm_body, (0, 0, 0.07), 1.05, 0.96, 0.14, segs=36, mat=1)
    bm_cyl(bm_body, (0, 0, 0.19), 0.88, 0.80, 0.10, segs=36, mat=0)
    bm_box(bm_body, (0, 0.05, 0.68), (1.10, 0.68, 0.92), bevel=0.032, mat=0)
    bm_box(bm_body, (0, -0.38, 0.86), (1.28, 0.48, 0.24), rot=(math.radians(26), 0, 0), bevel=0.024, mat=2)
    bm_box(bm_body, (0, -0.44, 0.95), (1.06, 0.34, 0.05), rot=(math.radians(26), 0, 0), bevel=0.008, mat=3)
    for sx in (-0.64, 0.64):
        bm_box(bm_body, (sx, -0.18, 0.58), (0.18, 0.72, 0.84), bevel=0.022, mat=1)
        bm_cyl(bm_body, (sx * 1.05, -0.45, 0.48), 0.036, 0.036, 0.64, segs=24, rot=(math.radians(18), 0, 0), mat=2)
        bm_box(bm_body, (sx * 0.92, 0.16, 1.54), (0.20, 0.30, 2.24), bevel=0.025, mat=0)
        bm_box(bm_body, (sx * 0.92, 0.16, 1.54), (0.24, 0.14, 2.08), bevel=0.016, mat=2)
        for fz in (1.35, 1.72, 2.08, 2.44):
            bm_box(bm_body, (sx * 0.76, 0.16, fz), (0.22, 0.20, 0.055), bevel=0.010, mat=2)
        bm_cyl(bm_body, (sx * 0.92, 0.16, 2.74), 0.08, 0.032, 0.22, segs=24, mat=2)
    bm_box(bm_body, (0, 0.16, 2.62), (1.36, 0.26, 0.18), bevel=0.028, mat=2)
    bm_cyl(bm_body, (0, 0.16, 2.48), 0.20, 0.12, 0.16, segs=32, mat=1)
    bm_cyl(bm_body, (0, 0.16, 1.18), 0.34, 0.26, 0.16, segs=32, mat=2)
    bm_torus(bm_body, (0, 0.16, 1.26), 0.26, 0.024, major_segs=32, minor_segs=14, mat=2)
    o_body = finalize_mesh("RecallBeaconBody", bm_body, body_mats, uv_scale=0.75, parent=root)

    # --- Sculpted Holographic Jedi Order Beacon Spire + Data Lattice (zero blocky pink cylinder!) ---
    holo_mats = [m_holo_red, m_holo_core]
    bm_hcore = bmesh.new()
    # Slender vertical signal spire + floating Jedi Order crystal octahedron + sculpted holographic wings
    bm_cyl(bm_hcore, (0, 0, 0.0), 0.026, 0.026, 1.08, segs=24, mat=1)
    bm_cyl(bm_hcore, (0, 0,  0.18), 0.15, 0.01, 0.24, segs=24, mat=1)
    bm_cyl(bm_hcore, (0, 0, -0.06), 0.01, 0.15, 0.24, segs=24, mat=1)
    # 3 curved Jedi Starbird crest wing ribs flanking the central spire
    for side in (-1.0, 1.0):
        for k in range(3):
            wz = -0.04 + k * 0.10
            wx = side * (0.14 + k * 0.055)
            bm_box(
                bm_hcore,
                (wx, 0.0, wz),
                (0.18, 0.022, 0.036),
                rot=(0.0, math.radians(side * (-28 - k * 8)), 0.0),
                bevel=0.006,
                mat=0,
            )
    o_hcore = finalize_mesh("BeaconHoloCore", bm_hcore, holo_mats, uv_scale=1.0, parent=root, location=(0.0, 0.16, 1.84))

    bm_hring = bmesh.new()
    for rz, rr, rx in ((-0.32, 0.26, 0), (-0.12, 0.36, 12), (0.10, 0.42, -16), (0.32, 0.28, 10)):
        bm_torus(bm_hring, (0, 0, rz), rr, 0.013, major_segs=40, minor_segs=12, rot=(math.radians(rx), 0, 0), mat=0)
    # 4 vertical holographic data column filaments
    for i in range(4):
        a = (i / 4.0) * math.tau + math.pi * 0.25
        bm_cyl(bm_hring, (math.cos(a) * 0.30, math.sin(a) * 0.30, 0.0), 0.008, 0.008, 0.78, segs=16, mat=1)
    o_hring = finalize_mesh("BeaconHoloRings", bm_hring, holo_mats, uv_scale=1.0, parent=root, location=(0.0, 0.16, 1.84))

    out = PROPS_DIR / "temple_recall_beacon.glb"
    export_glb([root, o_body, o_hcore, o_hring], out)
    return out


# ==============================================================================
# 4. TEMPLE CRASHED SPEEDER — Sleek Film-Reference 501st BARC Speeder Wreckage
# ==============================================================================

def build_crashed_speeder(tex: dict) -> Path:
    reset_scene()
    m_hull = make_mat("Mat_BARC501Hull", tex["speeder_hull_501"], normal_strength=1.25)
    m_gun = make_mat("Mat_BARCGunmetal", tex["charred_gunmetal"], normal_strength=1.20)
    m_bronze = make_mat("Mat_BARCCopperCoil", tex["sculpted_bronze"], normal_strength=1.10)
    m_seat = make_mat("Mat_BARCSeatLeather", base_color=(0.08, 0.075, 0.075, 1.0), roughness=0.72, metallic=0.05)
    m_ember = make_mat(
        "Mat_BARCTurbineEmber",
        base_color=(1.0, 0.38, 0.10, 1.0),
        roughness=0.22,
        emission_color=(1.0, 0.42, 0.08, 1.0),
        emission_strength=7.5,
    )
    m_dash = make_mat("Mat_BARCInstrument", tex["console_panel"], emission_strength=2.6)
    mats = [m_hull, m_gun, m_bronze, m_seat, m_ember, m_dash]

    bm_bike = bmesh.new()
    # Sleek elongated 3.85m Episode III 501st BARC Speeder (nose at -Y, exhaust at +Y)

    # Sculpted lofted streamlined forward cowling & sleek tapered fuselage (zero stubby boxes!)
    SEGS = 28
    def _barc_ring(y_pos: float, rx: float, rz_top: float, rz_bot: float, zc: float):
        pts = []
        for i in range(SEGS):
            a = (i / SEGS) * math.tau
            ca, sa = math.cos(a), math.sin(a)
            x = rx * ca
            z = zc + (rz_top * sa if sa >= 0.0 else rz_bot * sa)
            pts.append((x, y_pos, z))
        return pts

    cowl_rings = [
        _barc_ring(-1.85, 0.07, 0.05, 0.04, 0.46),
        _barc_ring(-1.45, 0.16, 0.11, 0.08, 0.52),
        _barc_ring(-0.92, 0.25, 0.17, 0.11, 0.60),
        _barc_ring(-0.35, 0.30, 0.22, 0.14, 0.66),
        _barc_ring( 0.15, 0.28, 0.20, 0.14, 0.68),
        _barc_ring( 0.72, 0.24, 0.15, 0.13, 0.64),
        _barc_ring( 1.25, 0.20, 0.14, 0.12, 0.62),
        _barc_ring( 1.62, 0.14, 0.11, 0.10, 0.60),
    ]
    bm_loft_rings(bm_bike, cowl_rings, mat=0, cap_bottom=True, cap_top=True)

    # Heavy under-chassis repulsor spine + cooling intake vents
    bm_cyl(bm_bike, (0, 0.05, 0.46), 0.18, 0.14, 2.35, segs=32, rot=(math.pi * 0.5, 0, 0), mat=1)
    for sx in (-0.28, 0.28):
        bm_cyl(bm_bike, (sx, -0.08, 0.50), 0.095, 0.115, 1.05, segs=24, rot=(math.pi * 0.5, 0, 0), mat=1)
        bm_torus(bm_bike, (sx, -0.60, 0.50), 0.115, 0.018, major_segs=24, minor_segs=12, rot=(math.pi * 0.5, 0, 0), mat=2)
        bm_torus(bm_bike, (sx,  0.42, 0.50), 0.100, 0.016, major_segs=24, minor_segs=12, rot=(math.pi * 0.5, 0, 0), mat=2)

    # Iconic BARC Speeder long twin forward fork booms & curved steering vanes (right boom battle-fractured!)
    # Left intact boom + twin steering vane blades
    bm_cyl(bm_bike, (-0.34, -1.30, 0.48), 0.036, 0.028, 1.75, segs=24, rot=(math.radians(88), 0, math.radians(-8)), mat=1)
    bm_box(bm_bike, (-0.48, -2.08, 0.44), (0.18, 0.72, 0.042), rot=(math.radians(-6), math.radians(-16), math.radians(-8)), bevel=0.010, mat=0)
    bm_box(bm_bike, (-0.52, -2.05, 0.48), (0.04, 0.58, 0.14), rot=(0, 0, math.radians(-8)), bevel=0.008, mat=1)
    # Right battle-bent / snapped fork boom
    bm_cyl(bm_bike, (0.36, -1.16, 0.44), 0.036, 0.028, 1.38, segs=24, rot=(math.radians(76), math.radians(16), math.radians(26)), mat=1)
    bm_box(bm_bike, (0.62, -1.68, 0.34), (0.18, 0.64, 0.042), rot=(math.radians(20), math.radians(28), math.radians(30)), bevel=0.010, mat=0)

    # Twin forward underslung laser cannons
    for sx in (-0.17, 0.17):
        bm_cyl(bm_bike, (sx, -1.48, 0.34), 0.026, 0.020, 0.92, segs=24, rot=(math.pi * 0.5, 0, 0), mat=1)
        bm_cyl(bm_bike, (sx, -1.96, 0.34), 0.034, 0.026, 0.09, segs=24, rot=(math.pi * 0.5, 0, 0), mat=2)

    # Ruptured glowing repulsor turbine core visible through torn mid-hull armor bay
    bm_cyl(bm_bike, (0.0, -0.26, 0.54), 0.25, 0.25, 0.48, segs=32, rot=(math.pi * 0.5, 0, 0), mat=4)
    for ry in (-0.42, -0.30, -0.18, -0.06):
        bm_torus(bm_bike, (0.0, ry, 0.54), 0.275, 0.022, major_segs=32, minor_segs=12, rot=(math.pi * 0.5, 0, 0), mat=1)

    # Cockpit leather saddle, armored backrest, glowing cracked console & swept handlebars
    bm_box(bm_bike, (0, 0.54, 0.84), (0.34, 0.68, 0.14), rot=(math.radians(6), 0, 0), bevel=0.042, mat=3)
    bm_box(bm_bike, (0, 0.94, 0.98), (0.38, 0.16, 0.28), rot=(math.radians(-24), 0, 0), bevel=0.032, mat=0)
    bm_box(bm_bike, (0, -0.04, 0.92), (0.30, 0.20, 0.06), rot=(math.radians(36), 0, 0), bevel=0.012, mat=5)
    for sx in (-1.0, 1.0):
        bm_cyl(bm_bike, (sx * 0.24, 0.08, 0.98), 0.022, 0.018, 0.42, segs=24, rot=(math.radians(14), math.radians(sx * 72), math.radians(sx * 18)), mat=1)
        bm_box(bm_bike, (sx * 0.34, 0.46, 0.32), (0.18, 0.10, 0.042), bevel=0.008, mat=1)

    # Rear afterburner thruster + glowing inner cone + twin swept 501st stabilizer tail fins
    bm_cyl(bm_bike, (0, 1.66, 0.60), 0.22, 0.16, 0.42, segs=32, rot=(math.pi * 0.5, 0, 0), mat=1)
    bm_cyl(bm_bike, (0, 1.80, 0.60), 0.14, 0.12, 0.14, segs=28, rot=(math.pi * 0.5, 0, 0), mat=4)
    for sx, tilt in ((-1.0, -32.0), (1.0, 38.0)):
        bm_box(bm_bike, (sx * 0.32, 1.48, 0.86), (0.045, 0.66, 0.42), rot=(math.radians(-14), math.radians(tilt), 0), bevel=0.012, mat=0)

    # Authentic crash cant onto its front-right nose & side, normalized cleanly onto Z = 0.0
    crash_M = Matrix.Translation((0.0, 0.0, 0.08)) @ Euler((math.radians(-9.0), math.radians(22.0), 0.0), "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(bm_bike, matrix=crash_M, verts=bm_bike.verts)
    min_z = min(v.co.z for v in bm_bike.verts)
    bmesh.ops.transform(bm_bike, matrix=Matrix.Translation((0.0, 0.0, -min_z)), verts=bm_bike.verts)

    # Detached battle-scarred 501st nose plate & sheared hydraulic strut resting cleanly on stone floor
    bm_box(bm_bike, (0.98, -0.78, 0.042), (0.56, 0.36, 0.052), rot=(math.radians(5), math.radians(-6), math.radians(36)), bevel=0.012, mat=0)
    bm_box(bm_bike, (-0.86, 0.56, 0.036), (0.42, 0.30, 0.045), rot=(math.radians(-4), math.radians(6), math.radians(-48)), bevel=0.010, mat=1)
    bm_cyl(bm_bike, (0.74, 0.42, 0.052), 0.048, 0.042, 0.62, segs=24, rot=(math.radians(84), 0, math.radians(40)), mat=2)

    obj = finalize_mesh("TempleCrashedSpeeder", bm_bike, mats, uv_scale=0.62)
    out = PROPS_DIR / "temple_crashed_speeder.glb"
    export_glb([obj], out)
    return out


# ==============================================================================
# CLOSE-UP 2x2 BLENDER EEVEE VISUAL AUDIT SHEET (each asset framed close-up!)
# ==============================================================================

def render_closeup_audit_grid(paths: list[tuple[str, Path]]) -> Path:
    panel_paths: list[Path] = []
    cam_presets = {
        "archive_bust":    ((0.42, -2.55, 1.52), (0.0, 0.0, 1.38), 52.0, math.radians(14)),
        "holo_starmap":    ((1.15, -3.45, 2.05), (0.0, 0.0, 1.42), 38.0, math.radians(-16)),
        "recall_beacon":   ((0.95, -3.55, 1.85), (0.0, 0.0, 1.45), 38.0, math.radians(18)),
        "crashed_speeder": ((2.45, -3.20, 1.55), (0.0, -0.15, 0.52), 38.0, math.radians(-38)),
    }
    for label, glb_p in paths:
        reset_scene()
        scn = bpy.context.scene
        scn.render.engine = "BLENDER_EEVEE"
        scn.render.resolution_x = 800
        scn.render.resolution_y = 600
        scn.world = bpy.data.worlds.new("AuditWorld")
        bg = scn.world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs["Color"].default_value = (0.018, 0.024, 0.038, 1.0)
            bg.inputs["Strength"].default_value = 0.72

        for loc, rot, eng, col in [
            ((5, -7, 8), (0.72, 0, 0.45), 3.6, (1.0, 0.90, 0.76)),
            ((-6, -5, 6), (0.80, 0, -0.68), 2.4, (0.50, 0.76, 1.0)),
            ((0, 6, 4), (-0.75, 0, 0.0), 1.8, (0.85, 0.68, 0.48)),
        ]:
            ld = bpy.data.lights.new("Sun", type="SUN")
            ld.energy = eng
            ld.color = col
            lo = bpy.data.objects.new("SunObj", ld)
            lo.location = loc
            lo.rotation_euler = rot
            scn.collection.objects.link(lo)

        bm_fl = bmesh.new()
        bm_box(bm_fl, (0, 0, -0.05), (20, 20, 0.10), bevel=0.0, mat=0)
        m_fl = make_mat("AuditFloor", base_color=(0.05, 0.055, 0.072, 1.0), roughness=0.34, metallic=0.14)
        finalize_mesh("AuditFloor", bm_fl, [m_fl])

        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(glb_p))
        added = [o for o in bpy.data.objects if o not in before]
        root_e = bpy.data.objects.new(f"Stage_{label}", None)
        scn.collection.objects.link(root_e)
        cam_loc, look_at, lens, rz = cam_presets[label]
        root_e.rotation_euler = (0.0, 0.0, rz)
        for o in added:
            if o.parent is None:
                o.parent = root_e

        cd = bpy.data.cameras.new("Cam")
        cd.lens = lens
        cam = bpy.data.objects.new("Cam", cd)
        cam.location = Vector(cam_loc)
        direction = Vector(look_at) - cam.location
        cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        scn.collection.objects.link(cam)
        scn.camera = cam

        pp = SCRATCH_DIR / f"_audit_panel_{label}.png"
        scn.render.filepath = str(pp)
        bpy.ops.render.render(write_still=True)
        panel_paths.append(pp)

    # Compose crisp 1600x1200 2x2 close-up contact sheet
    sheet = Image.new("RGB", (1600, 1200), (14, 18, 28))
    coords = [(0, 0), (800, 0), (0, 600), (800, 600)]
    for pp, (ox, oy) in zip(panel_paths, coords):
        im = Image.open(pp).convert("RGB")
        sheet.paste(im, (ox, oy))
    out_sheet = SCRATCH_DIR / "v1300_landmarks_blender_audit.png"
    sheet.save(out_sheet, format="PNG")
    print(f"[CLOSE-UP 2x2 AUDIT RENDERED] {out_sheet}")
    return out_sheet


def main() -> None:
    print("=== BUILDING v1.30.0 AAA EPISODE III TEMPLE LANDMARKS (REFINED) ===")
    tex = build_tex_bank()
    built = [
        ("archive_bust", build_archive_bust(tex)),
        ("holo_starmap", build_holo_starmap(tex)),
        ("recall_beacon", build_recall_beacon(tex)),
        ("crashed_speeder", build_crashed_speeder(tex)),
    ]
    render_closeup_audit_grid(built)
    print("=== v1.30.0 REFINED LANDMARKS COMPLETE ===")


if __name__ == "__main__":
    main()
