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
# 3. PHASE II COMMANDER / CODY ARMORED SUN VISOR (Head — Episode III / Battlefront II)
#    Sharp angular overhanging brow hood + matte-black inner glare baffle
#    + broad vertical cheek-blinder walls flanking the T-visor + ear-cap hubs.
#    Clean dome (NO bulky crown pads) so all Legion helmet markings stay 100% visible!
# ---------------------------------------------------------------------------

def build_sun_visor(mats):
    objs = []
    bm = bmesh.new()

    # Exact Phase2_Helmet profile reference (Blender Z-up, -Y forward):
    #   Forehead above brow (Z=1.735): front(x=0) Y=-0.104, mid(x=0.068) Y=-0.084
    #   Brow band (Z=1.700): front(x=0) Y=-0.109, mid(x=0.070) Y=-0.087, temple(|X|=0.114) Y=-0.055
    #   Cheek (Z=1.59..1.66): |X|=0.114..0.123, ear hub (±0.126, +0.004, 1.668)

    # A. Sharp Angular Trapezoidal Commander Cody Brow Hood (exact Ep. III / Battlefront II!)
    #    Single continuous sculpted armor hood: arched smoothly over the forehead, projecting ~4.2 cm
    #    proud into a razor-crisp horizontal front overhang lip, and wrapping seamlessly into ear-cap hubs.
    half_brow = [
        # x_in,   y_in,    x_out,  y_out,    z_ti,   z_to,   z_bo,   z_bi
        (0.000, -0.098,  0.000, -0.151,  1.746,  1.720,  1.707,  1.705),  # Center arched crown & razor front lip
        (0.036, -0.095,  0.044, -0.150,  1.744,  1.719,  1.707,  1.705),  # Flat front sun-shelf
        (0.072, -0.086,  0.086, -0.145,  1.737,  1.717,  1.706,  1.703),  # Outer front shelf
        (0.096, -0.070,  0.112, -0.130,  1.724,  1.714,  1.702,  1.698),  # Sharp mitered Cody brow corner!
        (0.108, -0.046,  0.122, -0.076,  1.708,  1.703,  1.685,  1.682),  # Sleek temple sweep
        (0.116, -0.016,  0.128, -0.022,  1.692,  1.689,  1.666,  1.665),  # Rear temple strap
        (0.121,  0.006,  0.131,  0.006,  1.682,  1.680,  1.656,  1.656),  # Ear-cap clamp hub
    ]
    brow_stations = []
    for st in reversed(half_brow[1:]):
        brow_stations.append((-st[0], st[1], -st[2], st[3], st[4], st[5], st[6], st[7]))
    brow_stations.extend(half_brow)

    rings = []
    for (xi, yi, xo, yo, zti, zto, zbo, zbi) in brow_stations:
        rings.append([
            bm.verts.new(Vector((xi, yi, zti))),
            bm.verts.new(Vector((xo, yo, zto))),
            bm.verts.new(Vector((xo, yo, zbo))),
            bm.verts.new(Vector((xi, yi, zbi))),
        ])
    for i in range(len(rings) - 1):
        a, b_r = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new([a[k], b_r[k], b_r[kn], a[kn]])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])

    # B. Sleek Monolithic Tapered Vertical Cheek-Blinder Side Walls (exact Cody / Battlefront II!)
    #    Continuous mitered side flaps sweeping straight down from the outer brow corners right to the
    #    top of the white cheek-vent tubes (Z=1.592), tapering gracefully into the cheek contour!
    for sx in (-1.0, 1.0):
        wing_slices = [
            # z,      x_in,   x_out,  y_front, y_back
            (1.714,  0.097,  0.113,  -0.130,  -0.056),
            (1.692,  0.100,  0.116,  -0.124,  -0.048),
            (1.664,  0.103,  0.119,  -0.118,  -0.046),
            (1.636,  0.106,  0.121,  -0.112,  -0.052),
            (1.610,  0.108,  0.121,  -0.106,  -0.062),
            (1.590,  0.109,  0.118,  -0.098,  -0.072),
        ]
        w_rings = []
        for (zw, xi, xo, yf, yb) in wing_slices:
            pts_w = [
                Vector((sx * xi, yf, zw)),
                Vector((sx * xo, yf + 0.005, zw)),
                Vector((sx * xo, yb, zw)),
                Vector((sx * xi, yb, zw)),
            ]
            if sx < 0.0:
                pts_w.reverse()
            w_rings.append([bm.verts.new(p) for p in pts_w])
        for i in range(len(w_rings) - 1):
            a, b_r = w_rings[i], w_rings[i + 1]
            for k in range(4):
                kn = (k + 1) % 4
                bm.faces.new([a[k], a[kn], b_r[kn], b_r[k]])
        bm.faces.new(list(reversed(w_rings[0])))
        bm.faces.new(w_rings[-1])

        # Flush rear temple cheek bridge linking the side cheek wall cleanly into the ear-cap hub
        add_beveled_box(
            bm, (sx * 0.122, -0.028, 1.662), (0.011, 0.058, 0.052),
            bevel=0.0022, segs=2, rot_euler=(0.0, 0.0, sx * -0.07)
        )

    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=0.0018, segments=2, affect="EDGES", clamp_overlap=True)
    objs.append(finalize_mesh(bm, "SunVisor_ArmoredBrim", mats["legion_accent"], smooth=True, auto_uv_scale=4.5))

    # C. Matte-Black Inner Sun-Brim Glare Baffle & Underside Lining (gives deep hooded shadow over T-visor!)
    bm_b = bmesh.new()
    baffle_half = [
        (0.000, -0.107,  0.000, -0.146,  1.707, 1.701),
        (0.042, -0.102,  0.044, -0.145,  1.707, 1.701),
        (0.080, -0.088,  0.085, -0.140,  1.705, 1.699),
        (0.097, -0.072,  0.105, -0.125,  1.701, 1.695),
    ]
    baf_st = []
    for st in reversed(baffle_half[1:]):
        baf_st.append((-st[0], st[1], -st[2], st[3], st[4], st[5]))
    baf_st.extend(baffle_half)
    b_rings = []
    for (xi, yi, xo, yo, zt, zb) in baf_st:
        b_rings.append([
            bm_b.verts.new(Vector((xi, yi, zt))),
            bm_b.verts.new(Vector((xo, yo, zt))),
            bm_b.verts.new(Vector((xo, yo, zb))),
            bm_b.verts.new(Vector((xi, yi, zb))),
        ])
    for i in range(len(b_rings) - 1):
        a, b_r = b_rings[i], b_rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            bm_b.faces.new([a[k], b_r[k], b_r[kn], a[kn]])
    bm_b.faces.new(list(reversed(b_rings[0])))
    bm_b.faces.new(b_rings[-1])
    # Dark inner cheek-wall shadow lining flush inside the cheek wings
    for sx in (-1.0, 1.0):
        add_beveled_box(
            bm_b, (sx * 0.102, -0.106, 1.652), (0.005, 0.032, 0.100),
            bevel=0.001, segs=1, rot_euler=(0.14, sx * -0.04, sx * 0.12)
        )
    objs.append(finalize_mesh(bm_b, "SunVisor_GlareBaffle", mats["leather"], smooth=True))

    # D. Dark Gunmetal Circular Ear-Cap Pivot Hubs & Recessed Fasteners
    bm_h = bmesh.new()
    for sx in (-1.0, 1.0):
        add_cylinder(bm_h, (sx * 0.130, 0.004, 1.668), 0.020, 0.022, 0.017, segs=28, rot_euler=(0.0, math.pi * 0.5, 0.0))
        add_cylinder(bm_h, (sx * 0.139, 0.004, 1.668), 0.010, 0.011, 0.007, segs=28, rot_euler=(0.0, math.pi * 0.5, 0.0))
        add_beveled_box(bm_h, (sx * 0.142, 0.004, 1.668), (0.004, 0.015, 0.005), bevel=0.001, segs=2)
    objs.append(finalize_mesh(bm_h, "SunVisor_EarPivots", mats["gunmetal"], smooth=True))

    export_objects_glb(objs, os.path.join(OUT_DIR, "clone_gear_sun_visor.glb"))
    return objs


# ---------------------------------------------------------------------------
# 4. PHASE II SNIPER / RECON MACROBINOCULARS ("Sniperbrille" — Images 2, 3 & 5!)
#    Shared movie-accurate angular white-plastoid armored binocular housing with:
#      - Deeply recessed horizontal black mirror optical canyon + center bridge
#      - Stepped dark upper cooling louver vent banks + right telemetry LED
#      - Broad faceted white plastoid side-pivot arms + ear-cap hinge hubs
#      - Weathered Legion-paintable front vertical accent stripe
#    Exported in BOTH canonical poses:
#      - clone_gear_sniper_visor.glb     (DOWN over T-visor — exact Image 5!)
#      - clone_gear_macrobinoculars.glb  (UP on forehead brow — exact Images 2 & 3!)
# ---------------------------------------------------------------------------

def _build_sniper_macrobinocs_variant(mats, pitch_up_deg, name_prefix, out_filename, post_offset=(0.0, 0.0, 0.0)):
    objs = []
    # Articulation hinge centered dead on the Phase II helmet ear-cap axis!
    pivot = Vector((0.0, 0.004, 1.666))
    rot_m = Matrix.Rotation(math.radians(-pitch_up_deg), 4, "X")  # negative X tilts front (-Y) UP (+Z)!
    off_m = Matrix.Translation(Vector(post_offset))

    def apply_pivot_rot(bm_target):
        if abs(pitch_up_deg) < 0.01 and Vector(post_offset).length < 1e-5:
            return
        t_to = Matrix.Translation(-pivot)
        t_back = Matrix.Translation(pivot)
        bmesh.ops.transform(bm_target, matrix=off_m @ t_back @ rot_m @ t_to, verts=bm_target.verts)

    # --- A. Weathered White Plastoid Angular Housing & Broad Side-Pivot Arms ---
    bm_hull = bmesh.new()

    # Build crisp beveled upper & lower housing shells framing a TRUE 1.4 cm recessed optical canyon!
    # 7 horizontal angular trapezoidal stations around the front (X = -0.118 .. +0.118)
    # Profile: wide chamfered trapezoidal nose projecting cleanly to Y = -0.184!
    def add_trapezoid_shell(bm_t, z_top, z_bot, y_nose_t, y_nose_b, y_back_t, y_back_b, w_nose=0.068, w_mid=0.108, w_side=0.120):
        # 6 stations from right (-X) to left (+X): (x_front, y_front_t, y_front_b, x_back, y_back_t, y_back_b)
        st = [
            (-w_side, -0.104, -0.104, -0.110, -0.084, -0.084),
            (-w_mid,  -0.148, -0.142, -0.098, -0.106, -0.104),
            (-w_nose, y_nose_t, y_nose_b, -0.064, y_back_t, y_back_b),
            ( w_nose, y_nose_t, y_nose_b,  0.064, y_back_t, y_back_b),
            ( w_mid,  -0.148, -0.142,  0.098, -0.106, -0.104),
            ( w_side, -0.104, -0.104,  0.110, -0.084, -0.084),
        ]
        s_rings = []
        for (xf, yft, yfb, xb, ybt, ybb) in st:
            s_rings.append([
                bm_t.verts.new(Vector((xb, ybt, z_top))),
                bm_t.verts.new(Vector((xf, yft, z_top))),
                bm_t.verts.new(Vector((xf, yfb, z_bot))),
                bm_t.verts.new(Vector((xb, ybb, z_bot))),
            ])
        for i in range(len(s_rings) - 1):
            a, b_r = s_rings[i], s_rings[i + 1]
            for k in range(4):
                kn = (k + 1) % 4
                bm_t.faces.new([a[k], b_r[k], b_r[kn], a[kn]])
        bm_t.faces.new(list(reversed(s_rings[0])))
        bm_t.faces.new(s_rings[-1])

    # 1. Upper overhanging visor brow deck (Z = 1.668..1.688, sharp trapezoidal nose at Y = -0.184!)
    add_trapezoid_shell(bm_hull, z_top=1.688, z_bot=1.667, y_nose_t=-0.178, y_nose_b=-0.186, y_back_t=-0.112, y_back_b=-0.114)
    # 2. Lower angular beveled optical chin deck (Z = 1.638..1.654, sharp 35° bottom chamfer clearing frown!)
    add_trapezoid_shell(bm_hull, z_top=1.654, z_bot=1.636, y_nose_t=-0.184, y_nose_b=-0.166, y_back_t=-0.116, y_back_b=-0.116)
    # 3. Inner recessed optical housing backing + crisp vertical side cheeks bridging upper & lower shells
    add_trapezoid_shell(bm_hull, z_top=1.670, z_bot=1.651, y_nose_t=-0.166, y_nose_b=-0.166, y_back_t=-0.114, y_back_b=-0.114,
                        w_nose=0.062, w_mid=0.102, w_side=0.118)
    # 4. Crisp outer temple side-walls enclosing the optical slit on left & right flanks + center bridge post (Image 3!)
    add_beveled_box(bm_hull, (0.0, -0.174, 1.661), (0.014, 0.016, 0.022), bevel=0.002, segs=2)
    for sx in (-1.0, 1.0):
        add_beveled_box(bm_hull, (sx * 0.114, -0.122, 1.662), (0.016, 0.044, 0.046), bevel=0.003, segs=2, rot_euler=(0.0, 0.0, sx * 0.42))
        # Raised stepped upper deck cheek fairing on top of visor (Image 5!)
        add_beveled_box(bm_hull, (sx * 0.056, -0.138, 1.691), (0.068, 0.046, 0.012), bevel=0.003, segs=2, rot_euler=(0.12, 0.0, sx * 0.10))

        # Broad faceted armored white-plastoid side-pivot arm sweeping seamlessly back to the ear-cap hub!
        arm_slices = [
            # y,      x_in,   x_out,  z_top,  z_bot
            (-0.106,  0.110,  0.124,  1.686,  1.644),
            (-0.072,  0.116,  0.130,  1.685,  1.647),
            (-0.032,  0.120,  0.133,  1.683,  1.650),
            ( 0.004,  0.120,  0.133,  1.682,  1.650),
        ]
        a_rings = []
        for (ya, xi, xo, zt, zb) in arm_slices:
            apts = [
                Vector((sx * xi, ya, zt)),
                Vector((sx * xo, ya, zt - 0.002)),
                Vector((sx * xo, ya, zb + 0.002)),
                Vector((sx * xi, ya, zb)),
            ]
            if sx < 0.0:
                apts.reverse()
            a_rings.append([bm_hull.verts.new(p) for p in apts])
        for i in range(len(a_rings) - 1):
            a, b_r = a_rings[i], a_rings[i + 1]
            for k in range(4):
                kn = (k + 1) % 4
                bm_hull.faces.new([a[k], b_r[k], b_r[kn], a[kn]])
        bm_hull.faces.new(list(reversed(a_rings[0])))
        bm_hull.faces.new(a_rings[-1])

        # Circular molded white plastoid ear-cap hinge collar (Image 2 & Image 5!)
        add_cylinder(bm_hull, (sx * 0.129, 0.004, 1.666), 0.023, 0.024, 0.016, segs=32, rot_euler=(0.0, math.pi * 0.5, 0.0))

    bmesh.ops.bevel(bm_hull, geom=list(bm_hull.edges), offset=0.0018, segments=2, affect="EDGES", clamp_overlap=True)
    apply_pivot_rot(bm_hull)
    objs.append(finalize_mesh(bm_hull, f"{name_prefix}_PlastoidHull", mats["plastoid"], smooth=False, auto_uv_scale=4.5))

    # --- B. Recessed Dark Gunmetal Optical Frame, Top Cooling Louvers & Ear Latch Hardware ---
    bm_hw = bmesh.new()
    # Recessed black inner visor frame + top vent banks (5 angled louver slats per side — Image 5!)
    add_beveled_box(bm_hw, (0.0, -0.172, 1.661), (0.146, 0.014, 0.018), bevel=0.0015, segs=2)
    for sx in (-1.0, 1.0):
        # Upper louver vent recess box + 5 cooling fin ribs
        add_beveled_box(bm_hw, (sx * 0.056, -0.144, 1.694), (0.052, 0.028, 0.010), bevel=0.002, segs=2, rot_euler=(0.14, 0.0, sx * 0.08))
        for k in range(5):
            add_beveled_box(bm_hw, (sx * (0.036 + k * 0.010), -0.146, 1.698), (0.004, 0.026, 0.005), bevel=0.0008, segs=1, rot_euler=(0.14, 0.0, 0.0))
        # Recessed dark side sensor notch & lower optic baffle lip
        add_beveled_box(bm_hw, (sx * 0.119, -0.118, 1.674), (0.008, 0.016, 0.010), bevel=0.001, segs=1)
        add_beveled_box(bm_hw, (sx * 0.072, -0.156, 1.638), (0.052, 0.022, 0.007), bevel=0.001, segs=1, rot_euler=(0.0, 0.0, sx * 0.30))
        # Iconic Phase II black rectangular latch block on ear-cap hub (Image 2 & Image 5!)
        add_beveled_box(bm_hw, (sx * 0.138, 0.004, 1.666), (0.007, 0.018, 0.022), bevel=0.0015, segs=2)
        for bi in (-0.005, 0.0, 0.005):
            add_beveled_box(bm_hw, (sx * 0.141, 0.004 + bi, 1.666), (0.004, 0.003, 0.014), bevel=0.0006, segs=1)
    apply_pivot_rot(bm_hw)
    objs.append(finalize_mesh(bm_hw, f"{name_prefix}_DarkHardware", mats["gunmetal"], smooth=True))

    # --- C. Glossy Dark Reflective Horizontal Optical Slit Glass ---
    bm_gl = bmesh.new()
    # Continuous front dark-mirror viewport recessed cleanly inside the upper/lower armored lips!
    add_beveled_box(bm_gl, (0.0, -0.178, 1.661), (0.134, 0.008, 0.012), bevel=0.001, segs=1)
    for sx in (-1.0, 1.0):
        add_beveled_box(bm_gl, (sx * 0.088, -0.160, 1.661), (0.044, 0.008, 0.012), bevel=0.001, segs=1, rot_euler=(0.0, 0.0, sx * 0.62))
    apply_pivot_rot(bm_gl)
    objs.append(finalize_mesh(bm_gl, f"{name_prefix}_OpticSlit", mats["optic_glass"], smooth=False))

    # --- D. Micro Green/Cyan Tactical Rangefinder LED (exact Image 5 front-right brow corner!) ---
    bm_led = bmesh.new()
    add_beveled_box(bm_led, (-0.062, -0.181, 1.682), (0.010, 0.005, 0.004), bevel=0.0006, segs=1)
    apply_pivot_rot(bm_led)
    objs.append(finalize_mesh(bm_led, f"{name_prefix}_SensorLED", mats["sensor_led"], smooth=False))

    # --- E. Weathered Legion-Colored Vertical Stripe Accent (Image 5 & Image 2/3 signature marking!) ---
    bm_leg = bmesh.new()
    # Flush vertical stripe running cleanly down the upper deck, front lip & angled chin on right-center!
    add_beveled_box(bm_leg, (0.022, -0.150, 1.689), (0.018, 0.062, 0.004), bevel=0.0008, segs=1)
    add_beveled_box(bm_leg, (0.022, -0.183, 1.678), (0.018, 0.007, 0.019), bevel=0.0008, segs=1, rot_euler=(0.35, 0.0, 0.0))
    add_beveled_box(bm_leg, (0.022, -0.177, 1.646), (0.018, 0.016, 0.018), bevel=0.0008, segs=1, rot_euler=(-0.72, 0.0, 0.0))
    apply_pivot_rot(bm_leg)
    objs.append(finalize_mesh(bm_leg, f"{name_prefix}_LegionAccent", mats["legion_accent"], smooth=False, auto_uv_scale=4.5))

    export_objects_glb(objs, os.path.join(OUT_DIR, out_filename))
    return objs


def build_macrobinoculars(mats):
    # Flipped-UP Sniper/Specialist Macrobinoculars (exact Images 2 & 3 — Commander Bly / Recon, snug on forehead!)
    return _build_sniper_macrobinocs_variant(
        mats, 28.0, "MacroBinocs", "clone_gear_macrobinoculars.glb", post_offset=(0.0, 0.008, -0.002)
    )


def build_sniper_visor_down(mats):
    # Flipped-DOWN Sniper Macrobinoculars ("Sniperbrille" — exact Image 5!)
    return _build_sniper_macrobinocs_variant(mats, 0.0, "SniperVisor", "clone_gear_sniper_visor.glb")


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
# 7 & 8. SEGMENTED STEPPED-BEZEL PHASE II PAULDRONS (Spine2 — Episode III / One Sixth Clones!)
#        5-segment radial paneled chest gorget + raised beveled lower rim molding
#        + matte-black ribbed inner neck collar & dark recessed seam backing
#        + crisp stepped-bezel trapezoidal shoulder wing plates!
#        - Officer Pauldron: Large Left (+X) wing + Compact Right (-X) cap (all plates Legion-tinted)
#        - Heavy Pauldron:   Symmetric Dual Large Wings (matte-black 5-seg gorget + Legion stepped wings)
# ---------------------------------------------------------------------------

def _build_segmented_pauldron(mats, mode, out_filename):
    objs = []
    bm_dark = bmesh.new()
    bm_leg = bmesh.new()
    is_officer = (mode == "officer")

    def gorget_pt(ang_rad, v, z_off=0.0, r_scale=1.0):
        # ang_rad = -pi/2 is dead-front (-Y chest), 0 is +X (wearer's left), pi is -X (wearer's right), +pi/2 is +Y (back)
        ca, sa = math.cos(ang_rad), math.sin(ang_rad)
        front_k = max(0.0, -sa)
        back_k = max(0.0, sa)
        side_k = abs(ca)
        # Hugs Phase II neck seal snugly & slopes crisply down over the top of the chestplate
        r_in_x = 0.088
        r_in_y = 0.082
        r_out_x = (0.168 + side_k * 0.018) * r_scale
        r_out_y = (0.160 + front_k * 0.022 + back_k * 0.026) * r_scale
        x = ca * (r_in_x + v * (r_out_x - r_in_x))
        y = sa * (r_in_y + v * (r_out_y - r_in_y)) + 0.008
        z_collar = 1.508 - 0.010 * front_k + 0.004 * back_k
        v_pos = max(0.0, v)
        z_neck_lip = max(0.0, -v) * 0.22
        drop = (v_pos ** 1.18) * (0.068 + front_k * 0.044 + back_k * 0.022)
        return Vector((x, y, z_collar - drop + z_neck_lip + z_off))

    def add_curved_slab(bm_t, ang0_deg, ang1_deg, v0, v1, nu, nv, z_bot, thick, bevel_w=0.0022):
        # Builds a crisp solid 3D curved beveled armor panel with watertight top, bottom & perimeter walls!
        top_g = []
        bot_g = []
        for j in range(nv + 1):
            v = v0 + (v1 - v0) * (j / float(nv))
            row_t = []
            row_b = []
            for i in range(nu + 1):
                a = math.radians(ang0_deg + (ang1_deg - ang0_deg) * (i / float(nu)))
                p0 = gorget_pt(a, v, z_off=z_bot)
                # Local outward surface normal points up + slightly radially out
                ca, sa = math.cos(a), math.sin(a)
                nrm = Vector((ca * 0.36, sa * 0.36, 0.93)).normalized()
                row_b.append(bm_t.verts.new(p0))
                row_t.append(bm_t.verts.new(p0 + nrm * thick))
            bot_g.append(row_b)
            top_g.append(row_t)
        created_edges = set()
        for j in range(nv):
            for i in range(nu):
                ft = bm_t.faces.new([top_g[j][i], top_g[j][i + 1], top_g[j + 1][i + 1], top_g[j + 1][i]])
                fb = bm_t.faces.new([bot_g[j][i], bot_g[j + 1][i], bot_g[j + 1][i + 1], bot_g[j][i + 1]])
                for f in (ft, fb):
                    for e in f.edges:
                        created_edges.add(e)
        # Perimeter side walls
        for i in range(nu):
            for (g0, g1) in [(0, 0), (nv, nv)]:
                pass
            # inner edge (j=0)
            bm_t.faces.new([bot_g[0][i], bot_g[0][i + 1], top_g[0][i + 1], top_g[0][i]])
            # outer edge (j=nv)
            bm_t.faces.new([bot_g[nv][i + 1], bot_g[nv][i], top_g[nv][i], top_g[nv][i + 1]])
        for j in range(nv):
            # ang0 side (i=0)
            bm_t.faces.new([bot_g[j + 1][0], bot_g[j][0], top_g[j][0], top_g[j + 1][0]])
            # ang1 side (i=nu)
            bm_t.faces.new([bot_g[j][nu], bot_g[j + 1][nu], top_g[j + 1][nu], top_g[j][nu]])
        if bevel_w > 0.0:
            # Bevel perimeter boundary edges of the top face for crisp light-catching machined bevels!
            perim_edges = []
            for i in range(nu):
                for e in top_g[0][i].link_edges:
                    if top_g[0][i + 1] in e.verts:
                        perim_edges.append(e)
                for e in top_g[nv][i].link_edges:
                    if top_g[nv][i + 1] in e.verts:
                        perim_edges.append(e)
            for j in range(nv):
                for e in top_g[j][0].link_edges:
                    if top_g[j + 1][0] in e.verts:
                        perim_edges.append(e)
                for e in top_g[j][nu].link_edges:
                    if top_g[j + 1][nu] in e.verts:
                        perim_edges.append(e)
            if perim_edges:
                bmesh.ops.bevel(bm_t, geom=list(set(perim_edges)), offset=bevel_w, segments=2, affect="EDGES", clamp_overlap=True)

    # 1. Matte-Black Inner Ribbed Neck Collar Gasket + Full Ballistic Under-Gorget Backing
    #    Shows cleanly inside every radial seam groove & outlines the outer perimeter!
    add_curved_slab(bm_dark, -180.0, 180.0, -0.06, 0.14, 36, 2, z_bot=0.004, thick=0.015, bevel_w=0.0020)
    add_curved_slab(bm_dark, -172.0, 172.0, 0.06, 1.03, 36, 5, z_bot=-0.003, thick=0.0085, bevel_w=0.0016)

    # 2. 5-Segment Radial-Paneled Front Gorget + 3-Segment Rear Yoke + Raised Lower Trim Rim!
    #    Officer Pauldron: plates & lower rim in Legion color (matches One Sixth Clones 1:1!)
    #    Heavy Pauldron:   5-segment gorget in matte dark charcoal armor (matches Ep.III / Photo 3!)
    bm_gorget = bm_leg if is_officer else bm_dark
    front_segments = [
        (-155.0, -131.5),   # Right side gorget slab
        (-128.5, -104.5),   # Right-front chest wedge
        (-101.5,  -78.5),   # Center sternum keystone wedge
        ( -75.5,  -51.5),   # Left-front chest wedge
        ( -48.5,  -25.0),   # Left side gorget slab
    ]
    for (a0, a1) in front_segments:
        add_curved_slab(bm_gorget, a0, a1, 0.12, 0.90, 6, 4, z_bot=0.0045, thick=0.0095, bevel_w=0.0024)

    # Crisp continuous raised beveled lower trim molding hugging the bottom curve of the 5 gorget slabs!
    add_curved_slab(bm_gorget, -156.0, -24.0, 0.87, 1.01, 28, 2, z_bot=0.0055, thick=0.0115, bevel_w=0.0028)

    # 3-segment contoured rear collar yoke (thin enough to stay flush in front of any backpack!)
    rear_segments = [
        (25.0,  64.0),
        (68.0, 112.0),
        (116.0, 155.0),
    ]
    for (a0, a1) in rear_segments:
        add_curved_slab(bm_gorget, a0, a1, 0.12, 0.88, 6, 3, z_bot=0.004, thick=0.0085, bevel_w=0.0022)
    add_curved_slab(bm_gorget, 24.0, 156.0, 0.85, 0.98, 22, 2, z_bot=0.0045, thick=0.010, bevel_w=0.0024)

    # 3. Crisp Stepped-Bezel Trapezoidal Shoulder Wing Plates!
    #    sx = +1.0 is wearer's LEFT shoulder (right side when viewed from front — exact canon side!)
    #    sx = -1.0 is wearer's RIGHT shoulder (left side when viewed from front)
    def add_stepped_wing(sx, length_out, half_w_in, half_w_out, droop_end, thick_base=0.014, thick_top=0.009):
        # Evaluates anatomical curved wing surface cleanly ABOVE the deltoid shoulder bell (ZERO bell clipping!)
        # Tilted gently forward toward the chest so the broad stepped trapezoidal face reads boldly from front!
        def wing_pt(u, w, z_extra=0.0):
            # u in [0, 1] from overlapping inner collar hinge (|X|=0.112) outward to wing tip
            # w in [-1, 1] from front edge (-Y) to rear edge (+Y)
            x = sx * (0.112 + u * length_out)
            hw = half_w_in + (half_w_out - half_w_in) * (u ** 0.85)
            # Sweeps slightly forward as it flares out over the deltoid (exact One Sixth Clones trapezoid!)
            y_center = -0.018 - 0.022 * u
            y = y_center + w * hw
            # Clears deltoid bell cleanly (Z_hinge=1.522 -> outer tip 1.462) + subtle forward-facing cant (+0.024 * w)
            z_arch = 1.522 - droop_end * (u ** 1.28) + math.sin(u * math.pi) * 0.015 + w * 0.024 - (w * w) * (0.010 + 0.008 * u)
            return Vector((x, y, z_arch + z_extra))

        def build_wing_layer(bm_t, u_range, w_range, z_base, thick, nu=10, nv=8, bevel_w=0.0030):
            top_g = []
            bot_g = []
            for j in range(nv + 1):
                w = w_range[0] + (w_range[1] - w_range[0]) * (j / float(nv))
                rt, rb = [], []
                for i in range(nu + 1):
                    u = u_range[0] + (u_range[1] - u_range[0]) * (i / float(nu))
                    p0 = wing_pt(u, w, z_base)
                    nrm = Vector((sx * (0.18 + 0.30 * u), w * 0.14, 0.94)).normalized()
                    rb.append(bm_t.verts.new(p0))
                    rt.append(bm_t.verts.new(p0 + nrm * thick))
                bot_g.append(rb)
                top_g.append(rt)
            for j in range(nv):
                for i in range(nu):
                    if sx > 0.0:
                        bm_t.faces.new([top_g[j][i], top_g[j][i + 1], top_g[j + 1][i + 1], top_g[j + 1][i]])
                        bm_t.faces.new([bot_g[j][i], bot_g[j + 1][i], bot_g[j + 1][i + 1], bot_g[j][i + 1]])
                    else:
                        bm_t.faces.new([top_g[j][i], top_g[j + 1][i], top_g[j + 1][i + 1], top_g[j][i + 1]])
                        bm_t.faces.new([bot_g[j][i], bot_g[j][i + 1], bot_g[j + 1][i + 1], bot_g[j + 1][i]])
            # Perimeter side walls
            for i in range(nu):
                if sx > 0.0:
                    bm_t.faces.new([bot_g[0][i], bot_g[0][i + 1], top_g[0][i + 1], top_g[0][i]])
                    bm_t.faces.new([bot_g[nv][i + 1], bot_g[nv][i], top_g[nv][i], top_g[nv][i + 1]])
                else:
                    bm_t.faces.new([bot_g[0][i + 1], bot_g[0][i], top_g[0][i], top_g[0][i + 1]])
                    bm_t.faces.new([bot_g[nv][i], bot_g[nv][i + 1], top_g[nv][i + 1], top_g[nv][i]])
            for j in range(nv):
                if sx > 0.0:
                    bm_t.faces.new([bot_g[j + 1][0], bot_g[j][0], top_g[j][0], top_g[j + 1][0]])
                    bm_t.faces.new([bot_g[j][nu], bot_g[j + 1][nu], top_g[j + 1][nu], top_g[j][nu]])
                else:
                    bm_t.faces.new([bot_g[j][0], bot_g[j + 1][0], top_g[j + 1][0], top_g[j][0]])
                    bm_t.faces.new([bot_g[j + 1][nu], bot_g[j][nu], top_g[j][nu], top_g[j + 1][nu]])
            if bevel_w > 0.0:
                perim_e = []
                for i in range(nu):
                    for e in top_g[0][i].link_edges:
                        if top_g[0][i + 1] in e.verts:
                            perim_e.append(e)
                    for e in top_g[nv][i].link_edges:
                        if top_g[nv][i + 1] in e.verts:
                            perim_e.append(e)
                for j in range(nv):
                    for e in top_g[j][0].link_edges:
                        if top_g[j + 1][0] in e.verts:
                            perim_e.append(e)
                    for e in top_g[j][nu].link_edges:
                        if top_g[j + 1][nu] in e.verts:
                            perim_e.append(e)
                if perim_e:
                    bmesh.ops.bevel(bm_t, geom=list(set(perim_e)), offset=bevel_w, segments=2, affect="EDGES", clamp_overlap=True)

        # Lower matte-black ballistic border bezel (forms crisp dark frame rim around the entire wing!)
        build_wing_layer(bm_dark, (0.00, 1.00), (-1.00, 1.00), z_base=0.000, thick=thick_base, nu=10, nv=8, bevel_w=0.0028)
        # Raised inner stepped Legion-colored armor plate (exact One Sixth Clones / Photo 3 stepped bezel!)
        # Officer: slightly wider inner inset border; Heavy: bold dark border framing the Legion wing slab!
        u_in0 = 0.06 if is_officer else 0.08
        u_in1 = 0.94 if is_officer else 0.91
        w_in = 0.88 if is_officer else 0.84
        # Inner stepped collar hinge strip + main stepped trapezoidal armor plate (separated by subtle 3% groove!)
        build_wing_layer(bm_leg, (u_in0, 0.22), (-w_in, w_in), z_base=thick_base * 0.78, thick=thick_top, nu=4, nv=8, bevel_w=0.0024)
        build_wing_layer(bm_leg, (0.25, u_in1), (-w_in, w_in), z_base=thick_base * 0.78, thick=thick_top, nu=8, nv=8, bevel_w=0.0026)

    if is_officer:
        # Exact One Sixth Clones / Hot Toys Commander Fox asymmetry:
        # LARGE stepped trapezoidal wing on wearer's LEFT shoulder (+X) + COMPACT stepped cap on RIGHT shoulder (-X)!
        add_stepped_wing(+1.0, length_out=0.228, half_w_in=0.088, half_w_out=0.122, droop_end=0.056)
        add_stepped_wing(-1.0, length_out=0.132, half_w_in=0.084, half_w_out=0.096, droop_end=0.030)
    else:
        # Symmetric Battlefront II Heavy / Commander Bly DUAL LARGE stepped-bezel shoulder wings!
        add_stepped_wing(+1.0, length_out=0.220, half_w_in=0.088, half_w_out=0.118, droop_end=0.052)
        add_stepped_wing(-1.0, length_out=0.220, half_w_in=0.088, half_w_out=0.118, droop_end=0.052)

    prefix = "OfficerPauldron" if is_officer else "HeavyPauldron"
    objs.append(finalize_mesh(bm_dark, f"{prefix}_BallisticBacking", mats["leather"], smooth=True, auto_uv_scale=3.8))
    objs.append(finalize_mesh(bm_leg, f"{prefix}_LegionPanels", mats["legion_accent"], smooth=True, auto_uv_scale=3.8))

    export_objects_glb(objs, os.path.join(OUT_DIR, out_filename))
    return objs


def build_officer_pauldron(mats):
    return _build_segmented_pauldron(mats, "officer", "clone_gear_pauldron_officer.glb")


def build_heavy_pauldron(mats):
    return _build_segmented_pauldron(mats, "heavy", "clone_gear_pauldron_heavy.glb")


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
        ("1. CODY COMMANDER VISOR (FRONT)", ["sun_visor"], (0.00, -0.76, 1.69), (0.0, -0.02, 1.66)),
        ("2. CODY COMMANDER VISOR (3/4)", ["sun_visor"], (-0.54, -0.58, 1.72), (0.0, -0.02, 1.66)),
        ("3. SNIPER VISOR DOWN (3/4)", ["sniper_visor"], (0.50, -0.58, 1.70), (0.0, -0.03, 1.66)),
        ("4. SNIPER VISOR UP (3/4)", ["macrobinoculars"], (-0.48, -0.58, 1.73), (0.0, -0.03, 1.68)),
        ("5. OFFICER PAULDRON (CLOSE-UP)", ["pauldron_officer"], (0.00, -0.98, 1.50), (0.0, -0.02, 1.44)),
        ("6. HEAVY PAULDRON (CLOSE-UP)", ["pauldron_heavy"], (0.00, -1.04, 1.50), (0.0, -0.02, 1.44)),
        ("7. COMMANDER LOADOUT (FRONT)", ["sun_visor", "pauldron_officer", "kama", "backpack"], (0.52, -2.55, 1.18), (0.0, 0.0, 1.00)),
        ("8. SNIPER LOADOUT (FRONT)", ["sniper_visor", "pauldron_heavy", "kama", "comms_pack"], (-0.48, -2.55, 1.18), (0.0, 0.0, 1.00)),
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
    gear_groups["sniper_visor"] = build_sniper_visor_down(mats)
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
    print("[Gear] Completed all 9 film-grade Clone Trooper modular gear GLBs.")


if __name__ == "__main__":
    main()
