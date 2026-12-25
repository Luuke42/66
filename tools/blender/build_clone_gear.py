"""
Order 66: Fall of the Temple — Film-Reference Battlefront II (2017) Modular Clone Trooper Gear Pipeline.

Imports clone_501st.glb as the exact anatomical fit reference and builds 8 AAA PBR modular attachments:
  1. clone_gear_backpack.glb          (Spine2 — exact Phase II Field Backpack: weathered white plastoid shell,
                                       draped olive-khaki stitched canvas top flap + snap rivet, stepped side bolsters,
                                       stenciled black Galactic Republic Cog + Aurebesh ring, bottom bedroll canister,
                                       corrugated black nylon shoulder/rib harness straps + buckles)
  2. clone_gear_comms_pack.glb        (Spine2 — Republic Heavy/Officer Tactical Comms Pack: louvered vent housing,
                                       side utility pods, twin antennas, subtle status LEDs, legion accent plate)
  3. clone_gear_sun_visor.glb         (Head   — Phase II Commander/Officer Armored Sun Visor with beveled brim,
                                       underside shadow baffle, ear-cap pivot hinges & legion-paintable brow)
  4. clone_gear_macrobinoculars.glb   (Head   — EA DICE Battlefront II Flip-Down Macrobinocular Visor: charcoal
                                       armored housing, recessed dual-aperture tinted optics, brow strap, side arms)
  5. clone_gear_rangefinder.glb       (Head   — ARC/Commander right ear-cap mounting block, tapered antenna stalk,
                                       beveled optical targeting viewfinder with recessed sensor lens)
  6. clone_gear_kama.glb              (RIGGED to clone_501st.glb Skeleton! Phase II Clone Commander/ARC armored
                                       leather/canvas waist half-cape ("kleines Cape") with pleated rear & side drapes,
                                       belt hangers, stitched hem & customizable legion-colored trim border)
  7. clone_gear_pauldron_officer.glb  (Spine2 — Asymmetric right-shoulder Officer/Captain padded ballistic leather
                                       pauldron, dark gorget collar, diagonal chest retention strap & legion panel)
  8. clone_gear_pauldron_heavy.glb    (Spine2 — Symmetric Battlefront II Heavy Trooper wide-wing corrugated black
                                       padded leather double-shoulder pauldron with raised collar & legion trim)

Exports all 8 GLBs to assets/characters/clone_gear/ (each <= 3.0 MB, >= 24 seg curves, 1024px PBR maps)
and renders a 4x2 multi-angle EEVEE studio audit sheet (_renders/clone_gear_sheet.png) fitted on clone_501st.glb.
"""

import os
import sys
import math
import numpy as np
import bpy
import bmesh
from mathutils import Vector, Matrix, Euler
from PIL import Image, ImageDraw, ImageFilter

REPO = r"C:\Users\roese\Documents\Modding\order66"
CLONE_GLB = os.path.join(REPO, "assets", "characters", "clone_501st.glb")
OUT_DIR = os.path.join(REPO, "assets", "characters", "clone_gear")
TEX_TMP_DIR = os.path.join(REPO, "tools", "blender", "_tmp_gear_tex")
RENDER_OUT = os.path.join(REPO, "_renders", "clone_gear_sheet.png")

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(TEX_TMP_DIR, exist_ok=True)
os.makedirs(os.path.dirname(RENDER_OUT), exist_ok=True)


# ---------------------------------------------------------------------------
# Procedural 1024px Film-Grade PBR Texture Generators (NumPy + PIL)
# ---------------------------------------------------------------------------

def _hash2(ix, iy, seed=0):
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = (ix.astype(np.uint32) * np.uint32(374761393)
         + iy.astype(np.uint32) * np.uint32(668265263) + s)
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def _vnoise(x, y, seed=0):
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def fbm2(res, freq=12.0, octaves=5, seed=11):
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    f = freq
    for o in range(octaves):
        acc += amp * _vnoise(xx * f, yy * f, seed + o * 23)
        norm += amp
        amp *= 0.5
        f *= 2.03
    return acc / max(norm, 1e-6)


def height_to_normal_rgb(h, strength=2.2):
    gx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    gy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    nx = -gx * strength
    ny = gy * strength  # OpenGL +Y up
    nz = np.ones_like(h)
    inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([(nx * inv_l) * 0.5 + 0.5, (ny * inv_l) * 0.5 + 0.5, (nz * inv_l) * 0.5 + 0.5], axis=2)
    return (np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)


def generate_gear_textures():
    """Generates crisp Battlefront II PBR textures (1024px hero albedo + 512px normal/roughness for compact GLBs)."""
    res = 1024
    res_sec = 512
    paths = {}

    # 1. Weathered White Plastoid (Backpack Shell + Canister) with Stenciled Galactic Republic 8-Spoke Cog!
    n_grime = fbm2(res, freq=9.0, octaves=5, seed=31)
    n_chip = fbm2(res, freq=42.0, octaves=4, seed=47)
    n_micro = fbm2(res, freq=96.0, octaves=3, seed=59)

    base = np.ones((res, res, 3), dtype=np.float32)
    base[:, :, 0] = 0.85 - n_grime * 0.14
    base[:, :, 1] = 0.84 - n_grime * 0.15
    base[:, :, 2] = 0.80 - n_grime * 0.16
    scuff = np.clip((n_chip - 0.64) * 3.4, 0.0, 1.0)
    base = base * (1.0 - scuff[:, :, None] * 0.58) + np.array([0.14, 0.13, 0.12])[None, None, :] * (scuff[:, :, None] * 0.58)

    rough_p = np.clip(0.32 + n_grime * 0.24 + scuff * 0.36 + n_micro * 0.06, 0.20, 0.92)
    h_p = n_micro * 0.18 - scuff * 0.45 + n_grime * 0.12
    paths["plastoid_bc"] = os.path.join(TEX_TMP_DIR, "gear_plastoid_bc.jpg")
    paths["plastoid_r"] = os.path.join(TEX_TMP_DIR, "gear_plastoid_r.jpg")
    paths["plastoid_n"] = os.path.join(TEX_TMP_DIR, "gear_plastoid_n.png")
    Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8), "RGB").resize((res_sec, res_sec), Image.LANCZOS).save(paths["plastoid_bc"], quality=88)
    Image.fromarray((rough_p * 255).astype(np.uint8), "L").resize((res_sec, res_sec), Image.LANCZOS).save(paths["plastoid_r"], quality=85)
    Image.fromarray(height_to_normal_rgb(h_p, 1.8), "RGB").resize((res_sec, res_sec), Image.LANCZOS).save(paths["plastoid_n"], optimize=True)

    # 1b. Republic Cog Stencil Panel (exact Images 5 & 7 — crisp weathered 8-spoke Galactic Republic roundel!)
    cog_img = Image.fromarray((np.clip(base, 0, 1) * 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(cog_img)
    cx, cy = res // 2, int(res * 0.52)
    ink = (22, 24, 28)
    r_out = int(res * 0.31)
    r_in = int(res * 0.235)
    r_hub = int(res * 0.100)
    draw.ellipse([cx - r_out, cy - r_out, cx + r_out, cy + r_out], fill=ink)
    draw.ellipse([cx - r_in, cy - r_in, cx + r_in, cy + r_in], fill=(215, 212, 202))
    for k in range(8):
        ang = k * (math.pi / 4.0)
        a0, a1 = ang - 0.105, ang + 0.105
        p_notch = [
            (cx + math.cos(a0) * (r_in - 6), cy + math.sin(a0) * (r_in - 6)),
            (cx + math.cos(a0) * (r_out + 8), cy + math.sin(a0) * (r_out + 8)),
            (cx + math.cos(a1) * (r_out + 8), cy + math.sin(a1) * (r_out + 8)),
            (cx + math.cos(a1) * (r_in - 6), cy + math.sin(a1) * (r_in - 6)),
        ]
        draw.polygon(p_notch, fill=(215, 212, 202))
        sa = ang + math.pi / 8.0
        sa0, sa1 = sa - 0.085, sa + 0.085
        p_spoke = [
            (cx + math.cos(sa0) * (r_hub - 4), cy + math.sin(sa0) * (r_hub - 4)),
            (cx + math.cos(sa0) * (r_in + 8), cy + math.sin(sa0) * (r_in + 8)),
            (cx + math.cos(sa1) * (r_in + 8), cy + math.sin(sa1) * (r_in + 8)),
            (cx + math.cos(sa1) * (r_hub - 4), cy + math.sin(sa1) * (r_hub - 4)),
        ]
        draw.polygon(p_spoke, fill=ink)
    draw.ellipse([cx - r_hub, cy - r_hub, cx + r_hub, cy + r_hub], fill=ink)
    r_aur_in = int(res * 0.34)
    r_aur_out = int(res * 0.382)
    for k in range(32):
        if k % 8 in (0, 4):
            continue
        a = k * (2.0 * math.pi / 32.0)
        p_t = [
            (cx + math.cos(a - 0.05) * r_aur_in, cy + math.sin(a - 0.05) * r_aur_in),
            (cx + math.cos(a - 0.05) * r_aur_out, cy + math.sin(a - 0.05) * r_aur_out),
            (cx + math.cos(a + 0.05) * r_aur_out, cy + math.sin(a + 0.05) * r_aur_out),
            (cx + math.cos(a + 0.05) * r_aur_in, cy + math.sin(a + 0.05) * r_aur_in),
        ]
        draw.polygon(p_t, fill=ink)

    cog_arr = np.asarray(cog_img, dtype=np.float32) / 255.0
    is_ink = (cog_arr[:, :, 0] < 0.25).astype(np.float32)
    cog_wear = np.clip((n_chip - 0.58) * 3.0, 0.0, 1.0)
    final_ink = is_ink * (1.0 - cog_wear * 0.45)
    cog_comp = base * (1.0 - final_ink[:, :, None]) + np.array([0.075, 0.080, 0.090])[None, None, :] * final_ink[:, :, None]
    paths["plastoid_cog_bc"] = os.path.join(TEX_TMP_DIR, "gear_plastoid_cog_bc.jpg")
    Image.fromarray((np.clip(cog_comp, 0, 1) * 255).astype(np.uint8), "RGB").save(paths["plastoid_cog_bc"], quality=90)

    # 2. Weathered Olive-Khaki Heavy Canvas Flap (Images 5, 6, 7)
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32)
    weave = (np.sin(xx * 0.95) * 0.5 + 0.5) * 0.5 + (np.sin(yy * 0.95) * 0.5 + 0.5) * 0.5
    n_c = fbm2(res, freq=11.0, octaves=5, seed=71)
    n_cd = fbm2(res, freq=28.0, octaves=4, seed=83)
    canvas = np.zeros((res, res, 3), dtype=np.float32)
    canvas[:, :, 0] = 0.50 - n_c * 0.16 + weave * 0.05 - n_cd * 0.07
    canvas[:, :, 1] = 0.45 - n_c * 0.15 + weave * 0.045 - n_cd * 0.06
    canvas[:, :, 2] = 0.36 - n_c * 0.13 + weave * 0.035 - n_cd * 0.05
    edge_d = np.minimum(np.minimum(xx, res - 1 - xx), np.minimum(yy, res - 1 - yy)) / float(res)
    canvas *= (0.78 + 0.22 * np.clip(edge_d / 0.12, 0.0, 1.0))[:, :, None]
    stitch_band = ((edge_d > 0.028) & (edge_d < 0.036)).astype(np.float32)
    stitch_dash = ((np.sin((xx + yy) * 0.28) > 0.15)).astype(np.float32) * stitch_band
    canvas = canvas * (1.0 - stitch_dash[:, :, None] * 0.35) + np.array([0.72, 0.66, 0.54])[None, None, :] * (stitch_dash[:, :, None] * 0.35)
    rough_c = np.clip(0.84 + weave * 0.08 + n_cd * 0.08, 0.72, 0.98)
    h_c = weave * 0.35 + n_cd * 0.30 + stitch_dash * 0.55
    paths["canvas_bc"] = os.path.join(TEX_TMP_DIR, "gear_canvas_bc.jpg")
    paths["canvas_r"] = os.path.join(TEX_TMP_DIR, "gear_canvas_r.jpg")
    paths["canvas_n"] = os.path.join(TEX_TMP_DIR, "gear_canvas_n.png")
    Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGB").resize((res_sec, res_sec), Image.LANCZOS).save(paths["canvas_bc"], quality=88)
    Image.fromarray((rough_c * 255).astype(np.uint8), "L").resize((res_sec, res_sec), Image.LANCZOS).save(paths["canvas_r"], quality=85)
    Image.fromarray(height_to_normal_rgb(h_c, 2.8), "RGB").resize((res_sec, res_sec), Image.LANCZOS).save(paths["canvas_n"], optimize=True)

    # 3. Corrugated Ballistic Tactical Leather / Heavy Kama & Pauldron Fabric (Images 2, 3, 4)
    n_l1 = fbm2(res_sec, freq=22.0, octaves=5, seed=97)
    n_l2 = fbm2(res_sec, freq=78.0, octaves=3, seed=109)
    leather = np.zeros((res_sec, res_sec, 3), dtype=np.float32)
    leather[:, :, 0] = 0.105 + n_l1 * 0.040 + n_l2 * 0.022
    leather[:, :, 1] = 0.108 + n_l1 * 0.040 + n_l2 * 0.022
    leather[:, :, 2] = 0.115 + n_l1 * 0.044 + n_l2 * 0.024
    rough_l = np.clip(0.56 + n_l1 * 0.18 + n_l2 * 0.12, 0.42, 0.88)
    h_l = n_l2 * 0.52 + n_l1 * 0.25
    paths["leather_bc"] = os.path.join(TEX_TMP_DIR, "gear_leather_bc.jpg")
    paths["leather_r"] = os.path.join(TEX_TMP_DIR, "gear_leather_r.jpg")
    paths["leather_n"] = os.path.join(TEX_TMP_DIR, "gear_leather_n.png")
    Image.fromarray((np.clip(leather, 0, 1) * 255).astype(np.uint8), "RGB").save(paths["leather_bc"], quality=88)
    Image.fromarray((rough_l * 255).astype(np.uint8), "L").save(paths["leather_r"], quality=85)
    Image.fromarray(height_to_normal_rgb(h_l, 2.4), "RGB").save(paths["leather_n"], optimize=True)

    # 4. Weathered Tactical Gunmetal (Macrobinoculars, Rangefinder, Hardware)
    n_m1 = fbm2(res_sec, freq=16.0, octaves=4, seed=131)
    n_m2 = fbm2(res_sec, freq=64.0, octaves=3, seed=149)
    gun = np.zeros((res_sec, res_sec, 3), dtype=np.float32)
    gun[:, :, 0] = 0.15 + n_m1 * 0.055 + n_m2 * 0.028
    gun[:, :, 1] = 0.158 + n_m1 * 0.055 + n_m2 * 0.028
    gun[:, :, 2] = 0.172 + n_m1 * 0.060 + n_m2 * 0.030
    rough_m = np.clip(0.34 + n_m1 * 0.22 + n_m2 * 0.10, 0.22, 0.72)
    paths["gunmetal_bc"] = os.path.join(TEX_TMP_DIR, "gear_gunmetal_bc.jpg")
    paths["gunmetal_r"] = os.path.join(TEX_TMP_DIR, "gear_gunmetal_r.jpg")
    paths["gunmetal_n"] = os.path.join(TEX_TMP_DIR, "gear_gunmetal_n.png")
    Image.fromarray((np.clip(gun, 0, 1) * 255).astype(np.uint8), "RGB").save(paths["gunmetal_bc"], quality=88)
    Image.fromarray((rough_m * 255).astype(np.uint8), "L").save(paths["gunmetal_r"], quality=85)
    Image.fromarray(height_to_normal_rgb(n_m2 * 0.35 + n_m1 * 0.2, 1.5), "RGB").save(paths["gunmetal_n"], optimize=True)

    return paths


# ---------------------------------------------------------------------------
# Blender Material & BMesh Utilities
# ---------------------------------------------------------------------------

def make_pbr_mat(name, bc_path=None, r_path=None, n_path=None,
                 base_color=(0.8, 0.8, 0.8, 1.0), metallic=0.0, roughness=0.45,
                 coat=0.0, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = base_color
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if coat > 0.0 and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.22
    if emission is not None and "Emission Color" in bsdf.inputs:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    if bc_path and os.path.exists(bc_path):
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = bpy.data.images.load(bc_path, check_existing=True)
        # If a non-white tint was requested (e.g. Legion Accent), multiply texture * tint cleanly (glTF exports both!).
        if base_color[0] < 0.79 or base_color[1] < 0.79 or base_color[2] < 0.79:
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs["B"].default_value = base_color
            nt.links.new(tex.outputs["Color"], mix.inputs["A"])
            nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    if r_path and os.path.exists(r_path):
        tex_r = nt.nodes.new("ShaderNodeTexImage")
        tex_r.image = bpy.data.images.load(r_path, check_existing=True)
        tex_r.image.colorspace_settings.name = "Non-Color"
        nt.links.new(tex_r.outputs["Color"], bsdf.inputs["Roughness"])
    if n_path and os.path.exists(n_path):
        tex_n = nt.nodes.new("ShaderNodeTexImage")
        tex_n.image = bpy.data.images.load(n_path, check_existing=True)
        tex_n.image.colorspace_settings.name = "Non-Color"
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 0.85
        nt.links.new(tex_n.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def create_material_library(tex):
    mats = {}
    mats["plastoid"] = make_pbr_mat(
        "Gear_Plastoid", tex["plastoid_bc"], tex["plastoid_r"], tex["plastoid_n"],
        metallic=0.04, roughness=0.35, coat=0.38
    )
    mats["plastoid_cog"] = make_pbr_mat(
        "Gear_Plastoid_Cog", tex["plastoid_cog_bc"], tex["plastoid_r"], tex["plastoid_n"],
        metallic=0.04, roughness=0.36, coat=0.36
    )
    mats["canvas"] = make_pbr_mat(
        "Gear_Canvas", tex["canvas_bc"], tex["canvas_r"], tex["canvas_n"],
        metallic=0.0, roughness=0.88
    )
    mats["leather"] = make_pbr_mat(
        "Gear_Leather", tex["leather_bc"], tex["leather_r"], tex["leather_n"],
        metallic=0.05, roughness=0.62
    )
    mats["gunmetal"] = make_pbr_mat(
        "Gear_Gunmetal", tex["gunmetal_bc"], tex["gunmetal_r"], tex["gunmetal_n"],
        metallic=0.72, roughness=0.38
    )
    mats["nylon"] = make_pbr_mat(
        "Gear_NylonStrap", tex["leather_bc"], tex["leather_r"], tex["leather_n"],
        base_color=(0.06, 0.065, 0.072, 1.0), metallic=0.02, roughness=0.82
    )
    mats["optic_glass"] = make_pbr_mat(
        "Gear_OpticGlass", base_color=(0.03, 0.05, 0.08, 1.0),
        metallic=0.92, roughness=0.08, coat=0.85
    )
    mats["sensor_led"] = make_pbr_mat(
        "Gear_SensorLED", base_color=(0.15, 0.82, 1.0, 1.0),
        metallic=0.2, roughness=0.2, emission=(0.24, 0.85, 1.0), emission_strength=3.2
    )
    # Named "Gear_LegionAccent" so Godot runtime dynamically tints it to the player's Helmet/Torso/Legs Legion color!
    mats["legion_accent"] = make_pbr_mat(
        "Gear_LegionAccent", tex["plastoid_bc"], tex["plastoid_r"], tex["plastoid_n"],
        base_color=(0.11, 0.30, 0.68, 1.0), metallic=0.05, roughness=0.40, coat=0.28
    )
    mats["kama_trim"] = make_pbr_mat(
        "Gear_LegionAccent_Trim", tex["plastoid_bc"], tex["leather_r"], tex["leather_n"],
        base_color=(0.11, 0.30, 0.68, 1.0), metallic=0.04, roughness=0.58
    )
    return mats


def finalize_mesh(bm, name, mat, smooth=True, auto_uv_scale=2.0):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    uv_layer = bm.loops.layers.uv.verify()
    # Tri-planar box UV projection if no explicit UVs were written
    for f in bm.faces:
        n = f.normal
        ax, ay, az = abs(n.x), abs(n.y), abs(n.z)
        for loop in f.loops:
            uv = loop[uv_layer].uv
            if uv.length_squared < 1e-8:
                co = loop.vert.co
                if az >= ax and az >= ay:
                    loop[uv_layer].uv = (co.x * auto_uv_scale + 0.5, co.y * auto_uv_scale + 0.5)
                elif ay >= ax and ay >= az:
                    loop[uv_layer].uv = (co.x * auto_uv_scale + 0.5, co.z * auto_uv_scale + 0.5)
                else:
                    loop[uv_layer].uv = (co.y * auto_uv_scale + 0.5, co.z * auto_uv_scale + 0.5)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    obj = bpy.data.objects.new(name, me)
    if mat is not None:
        obj.data.materials.append(mat)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def add_beveled_box(bm, center, size, bevel=0.006, segs=3, rot_euler=(0, 0, 0)):
    ret = bmesh.ops.create_cube(bm, size=1.0)
    verts = ret["verts"]
    mat_s = Matrix.Diagonal((size[0], size[1], size[2], 1.0))
    mat_r = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    mat_t = Matrix.Translation(Vector(center))
    bmesh.ops.transform(bm, matrix=mat_t @ mat_r @ mat_s, verts=verts)
    edges = list({e for v in verts for e in v.link_edges})
    if bevel > 0.0:
        bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=segs, affect="EDGES", clamp_overlap=True)
    return verts


def add_cylinder(bm, center, radius_top, radius_bot, depth, segs=28, rot_euler=(0, 0, 0)):
    ret = bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=segs,
        radius1=radius_bot, radius2=radius_top, depth=depth
    )
    verts = ret["verts"]
    mat_r = Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    mat_t = Matrix.Translation(Vector(center))
    bmesh.ops.transform(bm, matrix=mat_t @ mat_r, verts=verts)
    return verts


def export_objects_glb(objs, out_path, include_armature=None):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    if include_armature is not None:
        include_armature.select_set(True)
        bpy.context.view_layer.objects.active = include_armature
    else:
        bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLB",
        use_selection=True,
        export_apply=False if include_armature is not None else True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_yup=True,
        export_skins=include_armature is not None,
        export_all_influences=False,
        export_animations=False,
    )
    sz_kb = os.path.getsize(out_path) / 1024.0
    tris = sum(len(o.data.polygons) * 2 for o in objs if o.type == "MESH")
    print(f"  [EXPORT] {os.path.basename(out_path):34s} {sz_kb:7.1f} KB  (~{tris} tris)")


# ---------------------------------------------------------------------------
# Note on Blender Coordinate System matching imported clone_501st.glb:
#   X = +Left / -Right
#   Y = -Forward (chest/face at Y=-0.14) / +Back (backplate at Y=+0.197)
#   Z = +Up (feet 0.0, hips 1.027, spine2 1.376, head 1.579, crown 1.820)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# 1. PHASE II CLONE FIELD BACKPACK (Exact Images 5, 6, 7!)
# ---------------------------------------------------------------------------

def build_field_backpack(mats):
    objs = []
    # Backplate surface sits at Y_back ≈ +0.180..+0.197 for Z in [1.14, 1.44].
    # Pack front hugs Y = +0.165..+0.185 (nested snugly on backplate), extending back to Y = +0.345!

    # 1A. Main Beveled Trapezoidal White Plastoid Shell + Stepped Side Bolsters
    bm = bmesh.new()
    # Build tapered trapezoidal hull (wider at top, slightly tapered & angled inward toward bottom like Image 6!)
    # Cross-section stations along Z from Z=1.125 (bottom) to Z=1.455 (top)
    z_rings = [
        (1.125, 0.115, 0.165, 0.295),  # z, half_w, y_front, y_back
        (1.155, 0.128, 0.170, 0.320),
        (1.260, 0.136, 0.180, 0.342),
        (1.375, 0.142, 0.182, 0.348),
        (1.435, 0.138, 0.168, 0.332),
        (1.458, 0.120, 0.155, 0.298),
    ]
    rings = []
    for z, hw, yf, yb in z_rings:
        # 8-point chamfered octagon perimeter for crisp Battlefront II beveled vertical corners!
        ch = 0.018
        pts = [
            (-hw + ch, yf, z), (hw - ch, yf, z),
            (hw, yf + ch, z), (hw, yb - ch, z),
            (hw - ch, yb, z), (-hw + ch, yb, z),
            (-hw, yb - ch, z), (-hw, yf + ch, z),
        ]
        rings.append([bm.verts.new(Vector(p)) for p in pts])
    for r_i in range(len(rings) - 1):
        r0, r1 = rings[r_i], rings[r_i + 1]
        for k in range(8):
            kn = (k + 1) % 8
            bm.faces.new([r0[k], r0[kn], r1[kn], r1[k]])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    # Stepped Sculpted Side Bolster Pods (Image 5 & 6 iconic trapezoidal side armor blocks!)
    for sx in (-1.0, 1.0):
        # Lower bulky stepped pod
        add_beveled_box(bm, (sx * 0.144, 0.242, 1.212), (0.042, 0.108, 0.115), bevel=0.008, segs=3, rot_euler=(0.08, sx * -0.10, 0.0))
        # Upper tapered bolster rib
        add_beveled_box(bm, (sx * 0.140, 0.245, 1.325), (0.036, 0.095, 0.105), bevel=0.007, segs=3, rot_euler=(-0.06, sx * 0.06, 0.0))
        # Side recess ridge / clip bar
        add_beveled_box(bm, (sx * 0.156, 0.278, 1.285), (0.014, 0.036, 0.024), bevel=0.003, segs=2)

    # Bottom Cylindrical Bedroll / Equipment Canister (mounted horizontally right under the pack, Images 5, 6, 7!)
    add_cylinder(bm, (0.0, 0.252, 1.095), 0.030, 0.030, 0.228, segs=28, rot_euler=(0.0, math.pi * 0.5, 0.0))
    # End-cap rings & center clamp bands on the canister
    for cx in (-0.108, 0.108):
        add_cylinder(bm, (cx, 0.252, 1.095), 0.033, 0.033, 0.014, segs=28, rot_euler=(0.0, math.pi * 0.5, 0.0))
    for cx in (-0.068, 0.068):
        add_cylinder(bm, (cx, 0.252, 1.095), 0.0325, 0.0325, 0.016, segs=28, rot_euler=(0.0, math.pi * 0.5, 0.0))

    shell_obj = finalize_mesh(bm, "Backpack_PlastoidShell", mats["plastoid"], smooth=True, auto_uv_scale=2.2)
    objs.append(shell_obj)

    # 1B. Dedicated Rear Faceplate with Exact UV-Mapped Galactic Republic Cog Emblem (Images 5 & 7 — cleanly BELOW flap!)
    bm_cog = bmesh.new()
    uv_l = bm_cog.loops.layers.uv.verify()
    pw, ph_lo, ph_hi = 0.088, 1.138, 1.298
    y_lo, y_hi = 0.326, 0.347
    v0 = bm_cog.verts.new(Vector((-pw, y_lo, ph_lo)))
    v1 = bm_cog.verts.new(Vector((pw, y_lo, ph_lo)))
    v2 = bm_cog.verts.new(Vector((pw, y_hi, ph_hi)))
    v3 = bm_cog.verts.new(Vector((-pw, y_hi, ph_hi)))
    f_cog = bm_cog.faces.new([v0, v1, v2, v3])
    uvs = [(0.06, 0.06), (0.94, 0.06), (0.94, 0.94), (0.06, 0.94)]
    for loop, uv in zip(f_cog.loops, uvs):
        loop[uv_l].uv = uv
    ret_e = bmesh.ops.extrude_face_region(bm_cog, geom=[f_cog])
    e_verts = [g for g in ret_e["geom"] if isinstance(g, bmesh.types.BMVert)]
    bmesh.ops.translate(bm_cog, verts=e_verts, vec=Vector((0.0, -0.0025, 0.0)))
    cog_obj = finalize_mesh(bm_cog, "Backpack_RepublicCogPanel", mats["plastoid_cog"], smooth=False)
    objs.append(cog_obj)

    # 1C. Draped Weathered Olive-Khaki Canvas Top Flap (Images 5, 6, 7 — curved over crown down to centered V-tip!)
    bm_fl = bmesh.new()
    uv_fl = bm_fl.loops.layers.uv.verify()
    # Build smooth 18x14 curved cloth surface draping over top edge (Y=0.170 -> Y=0.355) and hanging down rear to V-tip!
    nx, ny = 18, 14
    grid_v = []
    for j in range(ny + 1):
        v = j / float(ny)  # 0 = front-top anchor, 0.40 = rear top crest, 1.0 = lower V-tip hem
        row = []
        for i in range(nx + 1):
            u = i / float(nx)  # 0..1 left-to-right
            xu = (u - 0.5) * 2.0  # -1..+1
            # Width tapers subtly at corners and curves into an authentic flap silhouette
            half_w = 0.146 * (1.0 - 0.06 * (v ** 1.4))
            x = xu * half_w
            # Natural gentle canvas folds
            fold = math.sin(xu * math.pi * 2.5) * 0.0035 * (v ** 1.3) + math.cos(xu * math.pi * 4.0) * 0.0018 * v
            if v < 0.38:
                # Top crown drape from front (Y=0.160, Z=1.455) over rounded top edge (Y=0.345, Z=1.468)
                t = v / 0.38
                y = 0.158 + t * 0.190
                z = 1.454 + math.sin(t * math.pi * 0.85) * 0.020 - (abs(xu) ** 2.2) * 0.012
            else:
                # Hanging rear flap with signature centered V-dip (Images 5 & 7!)
                t = (v - 0.38) / 0.62
                v_dip = (1.0 - abs(xu)) * 0.048 * (t ** 1.15)  # center drops 4.8cm lower to the snap-button point!
                z_top = 1.462 - (abs(xu) ** 2.2) * 0.012
                z = z_top - t * 0.125 - v_dip
                # Follows rear pack slope smoothly + slight outward billow
                y = 0.348 + math.sin(t * math.pi) * 0.010 - t * 0.004 + fold
            vert = bm_fl.verts.new(Vector((x, y, z)))
            row.append(vert)
        grid_v.append(row)

    for j in range(ny):
        for i in range(nx):
            f = bm_fl.faces.new([grid_v[j][i], grid_v[j][i + 1], grid_v[j + 1][i + 1], grid_v[j + 1][i]])
            u0, u1 = i / float(nx), (i + 1) / float(nx)
            v0, v1 = j / float(ny), (j + 1) / float(ny)
            for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                lp[uv_fl].uv = uv
    # Solidify canvas flap to authentic 6mm heavy double-stitched thickness
    geom_all = list(bm_fl.faces)
    res_s = bmesh.ops.solidify(bm_fl, geom=geom_all, thickness=0.0065)
    flap_obj = finalize_mesh(bm_fl, "Backpack_CanvasFlap", mats["canvas"], smooth=True)
    objs.append(flap_obj)

    # 1D. Brushed Metal Snap Rivets, Corner Grommets & Buckle Hardware (Images 5, 6, 7!)
    bm_hw = bmesh.new()
    # Center brass/gunmetal snap rivet at bottom V-tip of canvas flap
    add_cylinder(bm_hw, (0.0, 0.354, 1.304), 0.0075, 0.0085, 0.006, segs=24, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    add_cylinder(bm_hw, (0.0, 0.357, 1.304), 0.0040, 0.0040, 0.003, segs=24, rot_euler=(math.pi * 0.5, 0.0, 0.0))
    # Upper-corner grommet rivets holding the flap to the side bolsters
    for sx in (-1.0, 1.0):
        add_cylinder(bm_hw, (sx * 0.136, 0.322, 1.425), 0.006, 0.006, 0.008, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
        # Lower waist buckle clasps (Image 6 side profile!)
        add_beveled_box(bm_hw, (sx * 0.174, 0.068, 1.135), (0.016, 0.044, 0.034), bevel=0.003, segs=2, rot_euler=(0.28, 0.0, sx * -0.18))
        # Upper chest shoulder-strap buckle clips
        add_beveled_box(bm_hw, (sx * 0.138, -0.105, 1.382), (0.032, 0.016, 0.026), bevel=0.003, segs=2, rot_euler=(-0.38, 0.0, 0.0))
    hw_obj = finalize_mesh(bm_hw, "Backpack_Hardware", mats["gunmetal"], smooth=True)
    objs.append(hw_obj)

    # 1E. Dark Corrugated Nylon Harness Straps hugging the chest & ribs snugly (Image 6!)
    bm_st = bmesh.new()
    for sx in (-1.0, 1.0):
        pts = [
            Vector((sx * 0.105, 0.180, 1.438)),  # Pack upper anchor
            Vector((sx * 0.118, 0.095, 1.490)),  # Over trapezius
            Vector((sx * 0.130, 0.005, 1.498)),  # Top of shoulder
            Vector((sx * 0.140, -0.068, 1.452)), # Front clavicle (flush!)
            Vector((sx * 0.152, -0.098, 1.360)), # Upper chest edge (flush to chestplate!)
            Vector((sx * 0.168, -0.072, 1.245)), # Side rib curve (flush!)
            Vector((sx * 0.178, 0.005, 1.170)),  # Under-arm rib wrap
            Vector((sx * 0.168, 0.098, 1.140)),  # Lower side waist strap
            Vector((sx * 0.130, 0.178, 1.148)),  # Lower pack anchor
        ]
        strap_w = 0.024
        strap_t = 0.007
        rings_s = []
        for idx_p, p in enumerate(pts):
            if idx_p == 0:
                tang = (pts[1] - pts[0]).normalized()
            elif idx_p == len(pts) - 1:
                tang = (pts[-1] - pts[-2]).normalized()
            else:
                tang = (pts[idx_p + 1] - pts[idx_p - 1]).normalized()
            # Outward radial direction from torso centerline (0, 0, z)
            out_d = Vector((p.x, p.y, 0.0))
            if out_d.length < 1e-4:
                out_d = Vector((sx, 0.0, 0.0))
            out_d.normalize()
            # Keep strap normal perpendicular to tangent
            nrm = (out_d - tang * out_d.dot(tang)).normalized()
            side = tang.cross(nrm).normalized()
            rverts = [
                bm_st.verts.new(p - side * (strap_w * 0.5) - nrm * (strap_t * 0.5)),
                bm_st.verts.new(p + side * (strap_w * 0.5) - nrm * (strap_t * 0.5)),
                bm_st.verts.new(p + side * (strap_w * 0.5) + nrm * (strap_t * 0.5)),
                bm_st.verts.new(p - side * (strap_w * 0.5) + nrm * (strap_t * 0.5)),
            ]
            rings_s.append(rverts)
        for k in range(len(rings_s) - 1):
            a, b_r = rings_s[k], rings_s[k + 1]
            for j in range(4):
                jn = (j + 1) % 4
                bm_st.faces.new([a[j], a[jn], b_r[jn], b_r[j]])
        bm_st.faces.new(list(reversed(rings_s[0])))
        bm_st.faces.new(rings_s[-1])
    strap_obj = finalize_mesh(bm_st, "Backpack_HarnessStraps", mats["nylon"], smooth=True, auto_uv_scale=4.0)
    objs.append(strap_obj)

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_backpack.glb"))
    return objs


# ---------------------------------------------------------------------------
# 2. REPUBLIC HEAVY / OFFICER TACTICAL COMMS PACK (Spine2)
# ---------------------------------------------------------------------------

def build_comms_pack(mats):
    objs = []
    bm_w = bmesh.new()
    # Sleek armored main chassis contoured flush against backplate
    add_beveled_box(bm_w, (0.0, 0.242, 1.310), (0.248, 0.115, 0.285), bevel=0.012, segs=3)
    # Angled upper hood cowl
    add_beveled_box(bm_w, (0.0, 0.232, 1.448), (0.215, 0.095, 0.068), bevel=0.008, segs=3, rot_euler=(0.35, 0.0, 0.0))
    # Twin side battery/thruster canisters
    for sx in (-1.0, 1.0):
        add_cylinder(bm_w, (sx * 0.132, 0.248, 1.295), 0.034, 0.038, 0.245, segs=28)
        add_cylinder(bm_w, (sx * 0.132, 0.248, 1.168), 0.026, 0.032, 0.032, segs=28)
    objs.append(finalize_mesh(bm_w, "CommsPack_PlastoidHull", mats["plastoid"], smooth=True))

    # Gunmetal radiator louver vents, transceiver module & dual whip antennas!
    bm_m = bmesh.new()
    add_beveled_box(bm_m, (0.0, 0.302, 1.290), (0.145, 0.028, 0.185), bevel=0.004, segs=2)
    for k in range(6):
        add_beveled_box(bm_m, (0.0, 0.314, 1.225 + k * 0.025), (0.120, 0.014, 0.010), bevel=0.002, segs=2, rot_euler=(0.35, 0.0, 0.0))
    # Left tall flexible comms whip antenna + right short telemetry rod
    add_cylinder(bm_m, (0.085, 0.258, 1.500), 0.014, 0.018, 0.065, segs=24)
    add_cylinder(bm_m, (0.085, 0.264, 1.715), 0.003, 0.007, 0.390, segs=24, rot_euler=(0.08, 0.0, 0.0))
    add_cylinder(bm_m, (-0.088, 0.258, 1.490), 0.012, 0.015, 0.048, segs=24)
    add_cylinder(bm_m, (-0.088, 0.260, 1.585), 0.004, 0.006, 0.155, segs=24)
    objs.append(finalize_mesh(bm_m, "CommsPack_MetalAndAntennas", mats["gunmetal"], smooth=True))

    # Legion-paintable top chevron plate
    bm_a = bmesh.new()
    add_beveled_box(bm_a, (0.0, 0.302, 1.418), (0.165, 0.022, 0.048), bevel=0.004, segs=2, rot_euler=(0.22, 0.0, 0.0))
    objs.append(finalize_mesh(bm_a, "CommsPack_LegionPlate", mats["legion_accent"], smooth=True))

    # Subtle glowing telemetry status LEDs
    bm_l = bmesh.new()
    for lx in (-0.036, 0.0, 0.036):
        add_beveled_box(bm_l, (lx, 0.317, 1.375), (0.016, 0.006, 0.007), bevel=0.001, segs=2)
    objs.append(finalize_mesh(bm_l, "CommsPack_LEDs", mats["sensor_led"], smooth=False))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_comms_pack.glb"))
    return objs


# ---------------------------------------------------------------------------
# 3. PHASE II COMMANDER / OFFICER SUN VISOR (Head — exact Image 2!)
# ---------------------------------------------------------------------------

def build_sun_visor(mats):
    objs = []
    # Exact Phase II Commander/Officer Sun Visor (Image 2!):
    # Tall sculpted armored brow hood wrapping snugly above the black T-visor, angling down at the outer eye temples!
    bm = bmesh.new()
    segs = 36
    rings = []
    for i in range(segs + 1):
        u = i / float(segs)
        ang = math.pi * (1.0 - u)  # pi -> 0
        front_k = math.sin(ang) ** 1.10
        temple_k = math.sin(ang * 2.0) ** 2  # peaks at outer brow corners (45° & 135°)!
        ear_k = 1.0 - front_k

        rx_in = 0.123
        ry_in = 0.111
        x_in = -math.cos(ang) * rx_in
        y_in = -math.sin(ang) * ry_in + 0.003 * ear_k

        brim_ext = 0.042 * (front_k ** 1.25) + 0.014 * ear_k
        x_out = -math.cos(ang) * (rx_in + 0.014 + 0.009 * front_k)
        y_out = y_in - brim_ext * math.sin(ang)

        # Signature Image 2 silhouette: bold brow ridge dipping down cleanly at temple cheeks around eye corners!
        z_top_in = 1.728 - 0.036 * ear_k - 0.004 * front_k
        z_top_out = 1.720 - 0.038 * ear_k - 0.014 * front_k
        z_bot_out = 1.690 - 0.042 * ear_k - 0.018 * temple_k - 0.004 * front_k
        z_bot_in = 1.696 - 0.038 * ear_k - 0.016 * temple_k

        ring = [
            bm.verts.new(Vector((x_in, y_in, z_top_in))),
            bm.verts.new(Vector((x_out, y_out, z_top_out))),
            bm.verts.new(Vector((x_out, y_out, z_bot_out))),
            bm.verts.new(Vector((x_in, y_in, z_bot_in))),
        ]
        rings.append(ring)

    for i in range(segs):
        a, b_r = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new([a[k], b_r[k], b_r[kn], a[kn]])
    bm.faces.new(rings[0])
    bm.faces.new(list(reversed(rings[-1])))

    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.003, segments=2, affect="EDGES", clamp_overlap=True)
    objs.append(finalize_mesh(bm, "SunVisor_ArmoredBrim", mats["legion_accent"], smooth=True, auto_uv_scale=4.0))

    bm_h = bmesh.new()
    for sx in (-1.0, 1.0):
        add_cylinder(bm_h, (sx * 0.130, 0.004, 1.674), 0.017, 0.019, 0.018, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
        add_cylinder(bm_h, (sx * 0.139, 0.004, 1.674), 0.009, 0.009, 0.006, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
    objs.append(finalize_mesh(bm_h, "SunVisor_EarPivots", mats["gunmetal"], smooth=True))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_sun_visor.glb"))
    return objs


# ---------------------------------------------------------------------------
# 4. BATTLEFRONT II MACROBINOCULARS VISOR (Head — exact Image 3, EA DICE!)
# ---------------------------------------------------------------------------

def build_macrobinoculars(mats):
    objs = []
    # Horizontal flip-down macrobinocular unit resting cleanly across the Phase II brow (Z ≈ 1.682..1.724, Y ≈ -0.115..-0.155)!
    bm_body = bmesh.new()
    # Main wide beveled matte-charcoal armored visor housing
    add_beveled_box(bm_body, (0.0, -0.136, 1.702), (0.194, 0.052, 0.044), bevel=0.006, segs=3)
    # Upper protective overhanging brow hood
    add_beveled_box(bm_body, (0.0, -0.145, 1.721), (0.198, 0.062, 0.014), bevel=0.004, segs=2, rot_euler=(0.08, 0.0, 0.0))
    # Lower recessed optic chin bezel
    add_beveled_box(bm_body, (0.0, -0.140, 1.684), (0.186, 0.050, 0.012), bevel=0.003, segs=2)
    # Center nose-bridge reinforcement divider
    add_beveled_box(bm_body, (0.0, -0.158, 1.702), (0.022, 0.022, 0.036), bevel=0.003, segs=2)
    # Side rangefinder knobs + articulated temple arms extending back to both helmet ear-caps!
    for sx in (-1.0, 1.0):
        add_cylinder(bm_body, (sx * 0.102, -0.132, 1.702), 0.013, 0.013, 0.014, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
        # Curved temple arm hugging helmet side from brow back to ear cap (X = ±0.128)
        arm_pts = [
            Vector((sx * 0.098, -0.125, 1.702)),
            Vector((sx * 0.124, -0.082, 1.696)),
            Vector((sx * 0.132, -0.035, 1.685)),
            Vector((sx * 0.131, 0.006, 1.674)),
        ]
        for k in range(len(arm_pts) - 1):
            p0, p1 = arm_pts[k], arm_pts[k + 1]
            mid = (p0 + p1) * 0.5
            d = p1 - p0
            yaw = math.atan2(-d.x, d.y)
            pitch = math.atan2(d.z, math.hypot(d.x, d.y))
            add_beveled_box(bm_body, mid, (0.012, d.length + 0.010, 0.016), bevel=0.002, segs=2, rot_euler=(pitch, 0.0, yaw))
        # Ear-cap pivot disc
        add_cylinder(bm_body, (sx * 0.132, 0.006, 1.674), 0.018, 0.020, 0.016, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
    objs.append(finalize_mesh(bm_body, "MacroBinocs_Housing", mats["gunmetal"], smooth=True))

    # Recessed dual metallic optical slit lenses (Image 3 signature dark mirror-glass slit!)
    bm_gl = bmesh.new()
    for sx in (-1.0, 1.0):
        add_beveled_box(bm_gl, (sx * 0.048, -0.161, 1.702), (0.068, 0.010, 0.020), bevel=0.002, segs=2)
    objs.append(finalize_mesh(bm_gl, "MacroBinocs_OpticLenses", mats["optic_glass"], smooth=False))

    # Subtle cyan micro-telemetry status dot on side housing
    bm_led = bmesh.new()
    add_beveled_box(bm_led, (-0.088, -0.162, 1.713), (0.012, 0.004, 0.004), bevel=0.0008, segs=1)
    objs.append(finalize_mesh(bm_led, "MacroBinocs_SensorLED", mats["sensor_led"], smooth=False))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_macrobinoculars.glb"))
    return objs


# ---------------------------------------------------------------------------
# 5. ARC / COMMANDER HELMET RANGEFINDER (Head — Image 4!)
# ---------------------------------------------------------------------------

def build_rangefinder(mats):
    objs = []
    # Mounted cleanly to the Clone's RIGHT ear-cap (X = -0.128, Y = 0.005, Z = 1.662)
    bm = bmesh.new()
    # Sculpted ear-cap mounting block + hinge cylinder
    add_beveled_box(bm, (-0.132, 0.004, 1.662), (0.022, 0.042, 0.048), bevel=0.004, segs=2)
    add_cylinder(bm, (-0.144, 0.004, 1.666), 0.014, 0.015, 0.014, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0))
    # Tapered vertical antenna stalk rising cleanly beside helmet crown
    add_beveled_box(bm, (-0.148, 0.004, 1.775), (0.009, 0.013, 0.210), bevel=0.002, segs=2, rot_euler=(0.0, -0.05, 0.0))
    # Beveled trapezoidal optical viewfinder head at top of stalk (Z = 1.885)
    add_beveled_box(bm, (-0.122, -0.002, 1.882), (0.068, 0.032, 0.026), bevel=0.004, segs=2)
    add_beveled_box(bm, (-0.104, -0.016, 1.882), (0.028, 0.016, 0.020), bevel=0.002, segs=2)
    objs.append(finalize_mesh(bm, "Rangefinder_StalkAndHead", mats["gunmetal"], smooth=True))

    bm_l = bmesh.new()
    add_beveled_box(bm_l, (-0.104, -0.025, 1.882), (0.020, 0.004, 0.010), bevel=0.001, segs=1)
    objs.append(finalize_mesh(bm_l, "Rangefinder_SensorLens", mats["sensor_led"], smooth=False))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_rangefinder.glb"))
    return objs


# ---------------------------------------------------------------------------
# 6. RIGGED PHASE II CLONE KAMA WAIST-CAPE ("das kleine Cape" — Image 4!)
#    Skinned directly to clone_501st.glb's Hips / UpLeg / Leg bones for ZERO animation clipping!
# ---------------------------------------------------------------------------

def build_rigged_kama(mats, clone_armature):
    # Create curved armored Kama wrapping from front-outer-right around the back to front-outer-left:
    # Angle phi = 0 at pure back (+Y), sweeping ±118 deg around the hips so the front legs stay cleanly open!
    # Vertical span: Z = 0.992 (tucked snugly under utility belt) down to Z = 0.375 (mid-calf, Image 4!).
    bm_main = bmesh.new()
    bm_trim = bmesh.new()

    n_u = 36   # around perimeter
    n_v = 14   # vertical rings (dense for silky deformation with legs!)
    max_phi = math.radians(116.0)
    z_top = 0.992
    z_bot = 0.375

    def kama_pt(u, v):
        phi = (u - 0.5) * 2.0 * max_phi  # -116 deg (right side) .. 0 (back) .. +116 deg (left side)
        z = z_top - v * (z_top - z_bot)
        # Elliptical waist contour flaring gracefully outward past glutes, thighs & calves (zero combat crouch clip!)
        glute_arc = math.sin(min(v / 0.45, 1.0) * math.pi) * 0.018
        rx = 0.232 + v * 0.088 + (v * v) * 0.030 + glute_arc * 0.55
        ry_back = 0.198 + v * 0.082 + (v * v) * 0.028 + glute_arc
        ry_front = 0.184 + v * 0.072
        s_phi = math.sin(phi)
        c_phi = math.cos(phi)  # +1 at back (+Y), negative toward front (-Y)
        ry = ry_back if c_phi >= 0.0 else ry_front
        # Subtle armored cloth pleat wave (stronger toward bottom hem)
        pleat = math.sin(phi * 5.0) * 0.008 * (v ** 1.35) + math.cos(phi * 3.0) * 0.005 * v
        # Front-edge subtle taper slightly higher near front slit (authentic Star Wars ARC/Commander Kama cut!)
        edge_lift = max(0.0, (abs(u - 0.5) * 2.0 - 0.72) / 0.28) * 0.045 * v
        x = s_phi * (rx + pleat)
        y = c_phi * (ry + pleat)
        return Vector((x, y, z + edge_lift))

    def build_panel_mesh(bm, u_range, v_range, nu, nv, thick=0.008):
        uv_l = bm.loops.layers.uv.verify()
        grid = []
        for j in range(nv + 1):
            v = v_range[0] + (v_range[1] - v_range[0]) * (j / float(nv))
            row = []
            for i in range(nu + 1):
                u = u_range[0] + (u_range[1] - u_range[0]) * (i / float(nu))
                row.append(bm.verts.new(kama_pt(u, v)))
            grid.append(row)
        for j in range(nv):
            for i in range(nu):
                f = bm.faces.new([grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]])
                u0, u1 = i / float(nu), (i + 1) / float(nu)
                v0, v1 = j / float(nv), (j + 1) / float(nv)
                for lp, uv in zip(f.loops, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]):
                    lp[uv_l].uv = uv
        bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=thick)

    # Main heavy charcoal ballistic leather Kama body (inner region up to the trim border)
    build_panel_mesh(bm_main, (0.035, 0.965), (0.0, 0.925), n_u, n_v, thick=0.008)
    # Thick stitched Legion-colored border trim along the bottom hem + both front-side vertical edges!
    build_panel_mesh(bm_trim, (0.0, 1.0), (0.918, 1.0), n_u, 2, thick=0.0105)
    build_panel_mesh(bm_trim, (0.0, 0.042), (0.0, 0.925), 2, n_v, thick=0.0105)
    build_panel_mesh(bm_trim, (0.958, 1.0), (0.0, 0.925), 2, n_v, thick=0.0105)

    kama_body_obj = finalize_mesh(bm_main, "Kama_BallisticCloth", mats["leather"], smooth=True)
    kama_trim_obj = finalize_mesh(bm_trim, "Kama_LegionTrim", mats["kama_trim"], smooth=True)

    # Skin BOTH Kama meshes smoothly onto clone_501st.glb's exact Armature!
    def weight_paint_kama(obj, arm):
        obj.parent = arm
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
        vg_hips = obj.vertex_groups.new(name="Hips")
        vg_lu = obj.vertex_groups.new(name="LeftUpLeg")
        vg_ru = obj.vertex_groups.new(name="RightUpLeg")
        vg_ll = obj.vertex_groups.new(name="LeftLeg")
        vg_rl = obj.vertex_groups.new(name="RightLeg")
        for v in obj.data.vertices:
            co = v.co
            # Height fraction 0 at belt (Z=0.992), 1 at calf hem (Z=0.375)
            hv = max(0.0, min(1.0, (z_top - co.z) / max(z_top - z_bot, 0.01)))
            # Smooth L/R blend across the back centerline (|X| < 0.08 shares both legs smoothly!)
            lr_t = max(0.0, min(1.0, (co.x + 0.09) / 0.18))  # 0 = pure right (-X), 1 = pure left (+X)
            # Top belt rim stays 100% locked to Hips; lower drape follows UpLeg + subtle Leg swing
            w_hips = max(0.0, 1.0 - (hv / 0.34)) ** 1.3
            w_rem = 1.0 - w_hips
            w_lower = max(0.0, (hv - 0.52) / 0.48) * 0.42  # gentle calf follow on lower hem
            w_up = w_rem * (1.0 - w_lower)
            w_leg = w_rem * w_lower
            if w_hips > 0.001:
                vg_hips.add([v.index], w_hips, "REPLACE")
            if w_up * lr_t > 0.001:
                vg_lu.add([v.index], w_up * lr_t, "REPLACE")
            if w_up * (1.0 - lr_t) > 0.001:
                vg_ru.add([v.index], w_up * (1.0 - lr_t), "REPLACE")
            if w_leg * lr_t > 0.001:
                vg_ll.add([v.index], w_leg * lr_t, "REPLACE")
            if w_leg * (1.0 - lr_t) > 0.001:
                vg_rl.add([v.index], w_leg * (1.0 - lr_t), "REPLACE")

    if clone_armature is not None:
        weight_paint_kama(kama_body_obj, clone_armature)
        weight_paint_kama(kama_trim_obj, clone_armature)

    export_objects_glb([kama_body_obj, kama_trim_obj], os.path.join(OUT_DIR, "clone_gear_kama.glb"), include_armature=clone_armature)
    return [kama_body_obj, kama_trim_obj]


# ---------------------------------------------------------------------------
# 7. OFFICER / CAPTAIN ASYMMETRIC SHOULDER PAULDRON (Spine2 — Image 2!)
# ---------------------------------------------------------------------------

def build_officer_pauldron(mats):
    objs = []
    # Exact Image 2 Clone Officer Asymmetric Pauldron:
    # Tight anatomical dark ballistic leather gorget + contoured RIGHT shoulder flap draping DOWN over the chest & shoulder bell!
    bm_l = bmesh.new()
    bm_p = bmesh.new()
    uv_l = bm_l.loops.layers.uv.verify()
    uv_p = bm_p.loops.layers.uv.verify()

    def officer_pt(u, v):
        # Sweeps cleanly around the RIGHT shoulder (-X, ang=180°): from front-center (-65°) -> right shoulder (-180°) -> back-center (-295°)!
        ang = math.radians(-65.0) - u * math.radians(235.0)
        ca, sa = math.cos(ang), math.sin(ang)  # ca=-1 right shoulder (-X), sa=-1 front chest (-Y), sa=+1 back (+Y)
        right_k = max(0.0, -ca) ** 1.15
        front_k = max(0.0, -sa) ** 1.1
        back_k = max(0.0, sa) ** 1.1
        r_in_x = 0.094
        r_in_y = 0.088
        r_out_x = 0.145 + right_k * 0.158
        r_out_y = 0.148 + front_k * 0.028 + back_k * 0.040
        x = ca * (r_in_x + v * (r_out_x - r_in_x))
        y = sa * (r_in_y + v * (r_out_y - r_in_y)) + 0.008
        z_collar = 1.504 - 0.010 * front_k
        drop = (v ** 1.32) * (0.086 + right_k * 0.078 + front_k * 0.068 + back_k * 0.034)
        shoulder_arch = math.sin(v * math.pi) * (0.036 * right_k + 0.016 * front_k)
        return Vector((x, y, z_collar - drop + shoulder_arch))

    nu, nv = 28, 10
    grid_l = [[bm_l.verts.new(officer_pt(i / float(nu), j / float(nv))) for i in range(nu + 1)] for j in range(nv + 1)]
    for j in range(nv):
        for i in range(nu):
            f = bm_l.faces.new([grid_l[j][i], grid_l[j][i + 1], grid_l[j + 1][i + 1], grid_l[j + 1][i]])
            for lp, uv in zip(f.loops, [(i / nu, j / nv), ((i + 1) / nu, j / nv), ((i + 1) / nu, (j + 1) / nv), (i / nu, (j + 1) / nv)]):
                lp[uv_l].uv = uv
    bmesh.ops.solidify(bm_l, geom=list(bm_l.faces), thickness=0.012)
    objs.append(finalize_mesh(bm_l, "OfficerPauldron_LeatherBase", mats["leather"], smooth=True))

    # Raised Legion-colored armored plate nested cleanly atop the right shoulder drape (u in [0.28..0.72] = right shoulder)!
    nu_p, nv_p = 14, 6
    grid_p = []
    for j in range(nv_p + 1):
        v = 0.24 + (j / float(nv_p)) * 0.68
        row = []
        for i in range(nu_p + 1):
            u = 0.26 + (i / float(nu_p)) * 0.44
            p = officer_pt(u, v)
            row.append(bm_p.verts.new(p + Vector((-0.004, 0.0, 0.008))))
        grid_p.append(row)
    for j in range(nv_p):
        for i in range(nu_p):
            f = bm_p.faces.new([grid_p[j][i], grid_p[j][i + 1], grid_p[j + 1][i + 1], grid_p[j + 1][i]])
            for lp, uv in zip(f.loops, [(i / nu_p, j / nv_p), ((i + 1) / nu_p, j / nv_p), ((i + 1) / nu_p, (j + 1) / nv_p), (i / nu_p, (j + 1) / nv_p)]):
                lp[uv_p].uv = uv
    bmesh.ops.solidify(bm_p, geom=list(bm_p.faces), thickness=0.008)
    objs.append(finalize_mesh(bm_p, "OfficerPauldron_LegionPanel", mats["legion_accent"], smooth=True))

    # Contoured chest retention strap hugging the right pectoral armor flush!
    bm_s = bmesh.new()
    add_beveled_box(bm_s, (-0.128, -0.136, 1.320), (0.022, 0.010, 0.135), bevel=0.002, segs=2, rot_euler=(-0.10, 0.0, 0.06))
    objs.append(finalize_mesh(bm_s, "OfficerPauldron_Strap", mats["gunmetal"], smooth=True))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_pauldron_officer.glb"))
    return objs


# ---------------------------------------------------------------------------
# 8. BATTLEFRONT II HEAVY DOUBLE-SHOULDER PAULDRON (Spine2 — exact Image 3!)
# ---------------------------------------------------------------------------

def build_heavy_pauldron(mats):
    objs = []
    # Exact EA DICE Battlefront II (2017) Heavy Trooper symmetric double-shoulder padded leather mantle (Image 3!):
    # Hugs neck collar tightly, sits FLUSH over upper pectoral plate, and drapes tightly DOWN over both shoulder domes!
    bm_l = bmesh.new()
    bm_t = bmesh.new()
    uv_l = bm_l.loops.layers.uv.verify()
    uv_t = bm_t.loops.layers.uv.verify()

    def heavy_pt(ang, v):
        ca, sa = math.cos(ang), math.sin(ang)
        side_k = abs(ca) ** 1.25
        front_k = max(0.0, -sa) ** 1.1
        back_k = max(0.0, sa) ** 1.1
        # Snug anatomical fit: shoulders top out around |X|=0.285, chest front at Y=-0.145, back at Y=+0.185!
        r_in_x = 0.094
        r_in_y = 0.088
        r_out_x = 0.150 + side_k * 0.148
        r_out_y = 0.148 + front_k * 0.030 + back_k * 0.042
        x = ca * (r_in_x + v * (r_out_x - r_in_x))
        y = sa * (r_in_y + v * (r_out_y - r_in_y)) + 0.008
        z_collar = 1.508 - 0.008 * front_k
        drop = (v ** 1.30) * (0.082 + side_k * 0.072 + front_k * 0.070 + back_k * 0.036)
        arch = math.sin(v * math.pi) * (0.034 * side_k + 0.018 * front_k)
        return Vector((x, y, z_collar - drop + arch))

    nu, nv = 40, 10
    grid_l = [[bm_l.verts.new(heavy_pt((i / float(nu)) * math.tau, j / float(nv))) for i in range(nu + 1)] for j in range(nv + 1)]
    for j in range(nv):
        for i in range(nu):
            f = bm_l.faces.new([grid_l[j][i], grid_l[j][i + 1], grid_l[j + 1][i + 1], grid_l[j + 1][i]])
            for lp, uv in zip(f.loops, [(i / nu, j / nv), ((i + 1) / nu, j / nv), ((i + 1) / nu, (j + 1) / nv), (i / nu, (j + 1) / nv)]):
                lp[uv_l].uv = uv
    bmesh.ops.solidify(bm_l, geom=list(bm_l.faces), thickness=0.013)
    objs.append(finalize_mesh(bm_l, "HeavyPauldron_LeatherMantle", mats["leather"], smooth=True))

    # Crisp raised armored shoulder wing plates (Legion-tintable!) nested snugly over both shoulder bells
    for sx in (-1.0, 1.0):
        base_a = 0.0 if sx > 0 else math.pi
        grid_t = []
        for j in range(4):
            v = 0.52 + (j / 3.0) * 0.45
            row = []
            for i in range(11):
                ang = base_a + ((i / 10.0) - 0.5) * math.radians(66.0)
                p = heavy_pt(ang, v)
                row.append(bm_t.verts.new(p + Vector((sx * 0.004, 0.0, 0.007))))
            grid_t.append(row)
        for j in range(3):
            for i in range(10):
                f = bm_t.faces.new([grid_t[j][i], grid_t[j][i + 1], grid_t[j + 1][i + 1], grid_t[j + 1][i]])
                for lp, uv in zip(f.loops, [(i / 10.0, j / 3.0), ((i + 1) / 10.0, j / 3.0), ((i + 1) / 10.0, (j + 1) / 3.0), (i / 10.0, (j + 1) / 3.0)]):
                    lp[uv_t].uv = uv
    bmesh.ops.solidify(bm_t, geom=list(bm_t.faces), thickness=0.008)
    objs.append(finalize_mesh(bm_t, "HeavyPauldron_LegionTrim", mats["kama_trim"], smooth=True))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_pauldron_heavy.glb"))
    return objs


# ---------------------------------------------------------------------------
# Multi-Angle EEVEE Film-Reference Studio Audit Sheet (4x2 fitted on clone_501st.glb)
# ---------------------------------------------------------------------------

def render_gear_audit_sheet(gear_groups):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 720
    scene.render.resolution_y = 720
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.30

    world = bpy.data.worlds.new("GearAuditWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.032, 0.038, 0.052, 1.0)
        bg.inputs[1].default_value = 0.65

    def add_area(name, loc, rot_deg, energy, col, sz):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.color = col
        ld.size = sz
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        scene.collection.objects.link(lo)

    add_area("KeyFront", (1.8, -2.2, 2.2), (62, 0, 38), 260, (1.0, 0.97, 0.94), 1.6)
    add_area("KeyBack", (-1.8, 2.4, 2.1), (62, 0, -142), 260, (1.0, 0.96, 0.90), 1.6)
    add_area("RimBlue", (2.0, 1.6, 1.8), (72, 0, 130), 140, (0.55, 0.78, 1.0), 1.5)

    cam_d = bpy.data.cameras.new("AuditCam")
    cam_d.lens = 58.0
    cam_o = bpy.data.objects.new("AuditCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    def aim_cam(loc, target):
        cam_o.location = Vector(loc)
        d = Vector(target) - Vector(loc)
        cam_o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()

    def show_only(keys):
        for k, objs in gear_groups.items():
            vis = (k in keys)
            for o in objs:
                o.hide_render = not vis
                o.hide_viewport = not vis

    shots = [
        ("1. FIELD BACKPACK (REAR 3/4)", ["backpack"], (0.65, 1.15, 1.44), (0.0, 0.22, 1.28)),
        ("2. FIELD BACKPACK (SIDE PROFILE)", ["backpack"], (1.22, 0.16, 1.34), (0.0, 0.12, 1.30)),
        ("3. SUN VISOR + OFFICER PAULDRON", ["sun_visor", "pauldron_officer"], (-0.65, -0.92, 1.66), (-0.04, -0.02, 1.56)),
        ("4. MACROBINOCULARS + HEAVY PAULDRON", ["macrobinoculars", "pauldron_heavy"], (0.52, -0.95, 1.68), (0.0, -0.04, 1.58)),
        ("5. RANGEFINDER + COMMS PACK", ["rangefinder", "comms_pack"], (-0.85, 0.95, 1.55), (-0.02, 0.12, 1.46)),
        ("6. RIGGED KAMA CAPE (SIDE/REAR)", ["kama", "backpack"], (-1.18, 1.12, 0.98), (0.0, 0.05, 0.78)),
        ("7. FULL COMMANDER LOADOUT (FRONT)", ["sun_visor", "pauldron_officer", "kama", "backpack"], (0.88, -2.55, 1.18), (0.0, 0.0, 1.00)),
        ("8. FULL HEAVY LOADOUT (FRONT)", ["macrobinoculars", "pauldron_heavy", "kama", "comms_pack"], (-0.82, -2.55, 1.18), (0.0, 0.0, 1.00)),
    ]

    tiles = []
    for idx, (title, keys, cloc, ctgt) in enumerate(shots):
        show_only(keys)
        aim_cam(cloc, ctgt)
        tp = os.path.join(TEX_TMP_DIR, f"_tile_{idx}.png")
        scene.render.filepath = tp
        bpy.ops.render.render(write_still=True)
        tiles.append((title, Image.open(tp).convert("RGB")))

    w, h = tiles[0][1].size
    sheet = Image.new("RGB", (w * 4, h * 2), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)
    for idx, (title, im) in enumerate(tiles):
        cx = (idx % 4) * w
        cy = (idx // 4) * h
        sheet.paste(im, (cx, cy))
        draw.rectangle([cx + 14, cy + 14, cx + 410, cy + 48], fill=(10, 14, 24))
        draw.text((cx + 24, cy + 23), title, fill=(238, 224, 198))
    sheet.save(RENDER_OUT, optimize=True)
    print("[Gear] Saved 4x2 film-reference gear audit sheet:", RENDER_OUT)


def main():
    print("[Gear] Generating 1024px Battlefront II PBR textures ...")
    tex = generate_gear_textures()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    print("[Gear] Importing clone_501st.glb anatomical fit reference ...")
    bpy.ops.import_scene.gltf(filepath=CLONE_GLB)
    clone_arm = None
    for o in bpy.data.objects:
        if o.type == "ARMATURE":
            clone_arm = o
            break

    mats = create_material_library(tex)
    gear_groups = {}
    gear_groups["backpack"] = build_field_backpack(mats)
    gear_groups["comms_pack"] = build_comms_pack(mats)
    gear_groups["sun_visor"] = build_sun_visor(mats)
    gear_groups["macrobinoculars"] = build_macrobinoculars(mats)
    gear_groups["rangefinder"] = build_rangefinder(mats)
    gear_groups["kama"] = build_rigged_kama(mats, clone_arm)
    gear_groups["pauldron_officer"] = build_officer_pauldron(mats)
    gear_groups["pauldron_heavy"] = build_heavy_pauldron(mats)

    if "--render" in sys.argv:
        render_gear_audit_sheet(gear_groups)

    # Clean up temporary intermediate PNGs (already packed inside the GLBs)
    import shutil
    if os.path.exists(TEX_TMP_DIR):
        shutil.rmtree(TEX_TMP_DIR, ignore_errors=True)
    print("[Gear] Completed all 8 film-grade Clone Trooper modular gear GLBs.")


if __name__ == "__main__":
    main()
