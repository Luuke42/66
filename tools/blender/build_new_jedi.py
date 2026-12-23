"""Order 66: Fall of the Temple (v1.1.0) — New Jedi Character Integration Pipeline.

Builds, validates, and renders verification sheets for the newly integrated Jedi
character assets conformed to the canonical 69-bone Order66Rig:

  1. assets/characters/jedi_body_armored.glb
       - Armored Jedi Knight body extracted from jedi-armor.zip (lukir.glb),
         re-rigged onto exact 69-bone Order66Rig with ValveBiped weight remapping,
         kama/skirt RobeFront/Back weighting, DXT5nm -> OpenGL tangent-space
         normal map reconstruction, and genuine PBR roughness/metallic maps.
  2. assets/characters/jedi_heads/head_jedi_armored_helmet.glb
       - Standalone Armored Jedi Helmet extracted from lukir.glb, centered and
         aligned to HEAD_PIVOT_BLENDER = (-0.00043, 0.05095, 1.57852), facing -Y,
         with a tucked dark neck seal for seamless cross-fit on all Jedi bodies.
  3. assets/characters/jedi_body_sentinel.glb
       - Jedi Temple Sentinel body extracted from star-wars-jedi-sentinel.zip
         (revanite.obj right long-coat character, baked lightsabers & broken
         kitbash face/open-brow helm cleanly stripped), upgraded with rich
         multi-layer film-reference PBR textures (woven charcoal & Temple
         burgundy wool, brushed antique bronze-gold trim, distressed saddle
         leather boots/gloves/pouches, gunmetal belt gear) and cleanly rigged
         onto exact 69-bone Order66Rig.
     Note: head_jedi_sentinel_mask.glb is intentionally skipped because the
     source helm (playergoodending_5) is an open-face brow crown with no mask
     and the kitbashed head (24_eyes) has missing textures and broken hair.
  4. assets/characters/heads_manifest.json
       - Preserves the 3 existing curated heads (Obi-Wan Kenobi, Anakin
         Skywalker, Mace Windu) untouched and appends jedi_armored_helmet.
  5. _renders/char_new_jedi_preview.png
       - Multi-angle studio verification contact sheet rendered directly from
         re-imported exported GLBs, including cross-body head fits, hood-up
         compatibility test, and 60 FPS jedi_idle_ready / jedi_attack_heavy
         deformation checks.

Usage:
  blender --background --python-exit-code 1 --python build_new_jedi.py -- [--only all|armored|sentinel|renders]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

# ==============================================================================
# PATHS & CANONICAL CONSTANTS
# ==============================================================================

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK_NEW = ROOT / "_tmp_unpack" / "new_jedi"
LUKIR_GLB = UNPACK_NEW / "jedi_armor" / "source" / "lukir.glb"
LUKIR_TEX_DIR = UNPACK_NEW / "jedi_armor" / "textures"
REVANITE_OBJ = UNPACK_NEW / "revanite" / "source" / "revanite.obj"

RIG_BLEND = ROOT / "tools" / "blender" / "canonical_rig.blend"
OUT_CHAR_DIR = ROOT / "assets" / "characters"
OUT_HEADS_DIR = OUT_CHAR_DIR / "jedi_heads"
OUT_RENDERS_DIR = ROOT / "_renders"
ANIM_LIB_GLB = ROOT / "assets" / "animations" / "jedi_anim_lib.glb"
MANIFEST_PATH = OUT_CHAR_DIR / "heads_manifest.json"

TARGET_HEIGHT = 1.82
MAX_BODY_MB = 12.0
MAX_HEAD_MB = 4.0

# Exact Head bone pivot from canonical_rig.blend / heads_manifest.json
HEAD_PIVOT_BLENDER = Vector((-0.00043, 0.05095, 1.57852))
NECK_PIVOT_BLENDER = Vector((-0.00054, 0.06415, 1.52488))

# Exact ValveBiped -> Order66Rig bone name mapping
VALVE_TO_ORDER66: dict[str, str] = {
    "ValveBiped.Bip01_Pelvis": "Hips",
    "ValveBiped.Bip01_Spine": "Spine",
    "ValveBiped.Bip01_Spine1": "Spine1",
    "ValveBiped.Bip01_Spine2": "Spine2",
    "ValveBiped.Bip01_Spine4": "Spine2",
    "ValveBiped.Bip01_Neck1": "Neck",
    "ValveBiped.Bip01_Head1": "Head",
    "ValveBiped.forward": "Neck",
    # Left arm & fingers
    "ValveBiped.Bip01_L_Clavicle": "LeftShoulder",
    "ValveBiped.Bip01_L_UpperArm": "LeftArm",
    "ValveBiped.Bip01_L_Forearm": "LeftForeArm",
    "ValveBiped.Bip01_L_Hand": "LeftHand",
    "ValveBiped.Anim_Attachment_LH": "LeftHand",
    "ValveBiped.Bip01_L_Finger0": "LeftHandThumb1",
    "ValveBiped.Bip01_L_Finger01": "LeftHandThumb2",
    "ValveBiped.Bip01_L_Finger02": "LeftHandThumb3",
    "ValveBiped.Bip01_L_Finger1": "LeftHandIndex1",
    "ValveBiped.Bip01_L_Finger11": "LeftHandIndex2",
    "ValveBiped.Bip01_L_Finger12": "LeftHandIndex3",
    "ValveBiped.Bip01_L_Finger2": "LeftHandMiddle1",
    "ValveBiped.Bip01_L_Finger21": "LeftHandMiddle2",
    "ValveBiped.Bip01_L_Finger22": "LeftHandMiddle3",
    "ValveBiped.Bip01_L_Finger3": "LeftHandRing1",
    "ValveBiped.Bip01_L_Finger31": "LeftHandRing2",
    "ValveBiped.Bip01_L_Finger32": "LeftHandRing3",
    "ValveBiped.Bip01_L_Finger4": "LeftHandPinky1",
    "ValveBiped.Bip01_L_Finger41": "LeftHandPinky2",
    "ValveBiped.Bip01_L_Finger42": "LeftHandPinky3",
    # Right arm & fingers
    "ValveBiped.Bip01_R_Clavicle": "RightShoulder",
    "ValveBiped.Bip01_R_UpperArm": "RightArm",
    "ValveBiped.Bip01_R_Forearm": "RightForeArm",
    "ValveBiped.Bip01_R_Hand": "RightHand",
    "ValveBiped.Anim_Attachment_RH": "RightHand",
    "ValveBiped.Bip01_R_Finger0": "RightHandThumb1",
    "ValveBiped.Bip01_R_Finger01": "RightHandThumb2",
    "ValveBiped.Bip01_R_Finger02": "RightHandThumb3",
    "ValveBiped.Bip01_R_Finger1": "RightHandIndex1",
    "ValveBiped.Bip01_R_Finger11": "RightHandIndex2",
    "ValveBiped.Bip01_R_Finger12": "RightHandIndex3",
    "ValveBiped.Bip01_R_Finger2": "RightHandMiddle1",
    "ValveBiped.Bip01_R_Finger21": "RightHandMiddle2",
    "ValveBiped.Bip01_R_Finger22": "RightHandMiddle3",
    "ValveBiped.Bip01_R_Finger3": "RightHandRing1",
    "ValveBiped.Bip01_R_Finger31": "RightHandRing2",
    "ValveBiped.Bip01_R_Finger32": "RightHandRing3",
    "ValveBiped.Bip01_R_Finger4": "RightHandPinky1",
    "ValveBiped.Bip01_R_Finger41": "RightHandPinky2",
    "ValveBiped.Bip01_R_Finger42": "RightHandPinky3",
    # Legs
    "ValveBiped.Bip01_L_Thigh": "LeftUpLeg",
    "ValveBiped.Bip01_L_Calf": "LeftLeg",
    "ValveBiped.Bip01_L_Foot": "LeftFoot",
    "ValveBiped.Bip01_L_Toe0": "LeftToeBase",
    "ValveBiped.Bip01_R_Thigh": "RightUpLeg",
    "ValveBiped.Bip01_R_Calf": "RightLeg",
    "ValveBiped.Bip01_R_Foot": "RightFoot",
    "ValveBiped.Bip01_R_Toe0": "RightToeBase",
}

# Right-side long-coat Jedi Sentinel body meshes in revanite.obj (baked sabers & broken head excluded)
SENTINEL_KEEP_OBJECTS = {
    "Playerjeditempleout.005",
    "Playerjeditempleout.006",
    "24_+part1-hooddown.part1-hooddown_0_0_0.003",
    "WraithMesh18.003",
    "EnoCordova_rig.mo.004_EnoCordova_rig.md.003",
    "0005_EN0007_01.011",
    "0005_EN0007_01.012",
    "0005_EN0007_01.013",
    "0005_EN0007_01.014",
    "0005_EN0007_01.015",
    "SW-RS_PC_CHARACTER_Kanan_Jarrus.014",
    "SW-RS_PC_CHARACTER_Kanan_Jarrus.015",
}

TMP_DIR = Path(tempfile.mkdtemp(prefix="order66_new_jedi_"))


# ==============================================================================
# GENERAL BLENDER & MATH UTILITIES
# ==============================================================================


def reset_scene() -> None:
    """Start from a clean empty Blender scene."""
    bpy.ops.wm.read_factory_settings(use_empty=True)


def append_canonical_rig() -> bpy.types.Object:
    """Append the canonical 69-bone Order66Rig into the current scene."""
    with bpy.data.libraries.load(str(RIG_BLEND), link=False) as (data_from, data_to):
        data_to.objects = [name for name in data_from.objects if name == "Order66Rig"]
    if not data_to.objects:
        raise RuntimeError(f"Order66Rig not found in {RIG_BLEND}")
    rig = data_to.objects[0]
    bpy.context.scene.collection.objects.link(rig)
    rig.location = Vector((0.0, 0.0, 0.0))
    rig.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    rig.scale = Vector((1.0, 1.0, 1.0))
    rig.animation_data_clear()
    for pb in rig.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()
    return rig


def select_only(objs) -> None:
    """Select only the specified objects and set the first as active."""
    bpy.ops.object.select_all(action="DESELECT")
    if isinstance(objs, bpy.types.Object):
        objs = [objs]
    for obj in objs:
        obj.select_set(True)
    if objs:
        bpy.context.view_layer.objects.active = objs[0]


def smoothstep(edge0: float, edge1: float, x: float) -> float:
    """Cubic Hermite smoothstep clamped to [0, 1]."""
    if edge1 == edge0:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def point_to_segment_dist(p: Vector, a: Vector, b: Vector) -> tuple[float, float]:
    """Return (distance, parameter t in [0, 1]) from point p to segment a-b."""
    ab = b - a
    len_sq = ab.length_squared
    if len_sq < 1e-10:
        return (p - a).length, 0.0
    t = max(0.0, min(1.0, (p - a).dot(ab) / len_sq))
    proj = a + ab * t
    return (p - proj).length, t


def set_smooth_shading(mesh_obj: bpy.types.Object) -> None:
    """Apply smooth shading cleanly across all polygons."""
    mesh = mesh_obj.data
    if len(mesh.polygons) > 0:
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
    mesh.update()


def world_bbox_of_meshes(meshes) -> tuple[Vector, Vector]:
    """Compute exact evaluated world-space vertex bounds across mesh objects."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for obj in meshes:
        if obj.type != "MESH":
            continue
        if obj.parent is None and obj.name.startswith("Icosphere") and len(obj.data.materials) == 0:
            continue
        eval_obj = obj.evaluated_get(depsgraph)
        eval_mesh = eval_obj.to_mesh()
        mat = eval_obj.matrix_world
        for v in eval_mesh.vertices:
            wp = mat @ v.co
            mn.x = min(mn.x, wp.x)
            mn.y = min(mn.y, wp.y)
            mn.z = min(mn.z, wp.z)
            mx.x = max(mx.x, wp.x)
            mx.y = max(mx.y, wp.y)
            mx.z = max(mx.z, wp.z)
        eval_obj.to_mesh_clear()
    return mn, mx


def load_packed_image(img_path: Path, colorspace: str = "sRGB", name: str | None = None) -> bpy.types.Image:
    """Load an image into Blender, set its color space, and pack it."""
    img = bpy.data.images.load(str(img_path), check_existing=False)
    if name:
        img.name = name
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def make_pbr_material(
    name: str,
    base_color_path: Path | None = None,
    normal_path: Path | None = None,
    roughness_path: Path | None = None,
    metallic_path: Path | None = None,
    emissive_path: Path | None = None,
    base_color_fallback: tuple[float, float, float, float] = (0.5, 0.5, 0.5, 1.0),
    roughness_val: float = 0.5,
    metallic_val: float = 0.0,
    normal_strength: float = 1.0,
    emissive_strength: float = 0.0,
) -> bpy.types.Material:
    """Build a clean Principled BSDF PBR material suitable for glTF 2.0 export."""
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (480, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (140, 0)
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    bsdf.inputs["Base Color"].default_value = base_color_fallback
    bsdf.inputs["Roughness"].default_value = roughness_val
    bsdf.inputs["Metallic"].default_value = metallic_val
    if "Emission Strength" in bsdf.inputs:
        bsdf.inputs["Emission Strength"].default_value = emissive_strength

    if base_color_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-340, 280)
        tex.image = load_packed_image(base_color_path, "sRGB", f"{name}_BaseColor")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])

    if roughness_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-340, 20)
        tex.image = load_packed_image(roughness_path, "Non-Color", f"{name}_Roughness")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Roughness"])

    if metallic_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-340, -220)
        tex.image = load_packed_image(metallic_path, "Non-Color", f"{name}_Metallic")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Metallic"])

    if normal_path is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-540, -480)
        tex.image = load_packed_image(normal_path, "Non-Color", f"{name}_Normal")
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-160, -480)
        nmap.inputs["Strength"].default_value = normal_strength
        nt.links.new(tex.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    if emissive_path is not None and emissive_strength > 0.0 and "Emission Color" in bsdf.inputs:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.location = (-340, -720)
        tex.image = load_packed_image(emissive_path, "sRGB", f"{name}_Emissive")
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])

    return mat


def export_glb(out_path: Path, objects_to_export, include_skins: bool = True) -> dict:
    """Export selected objects to binary glTF (.glb) and return file/mesh statistics."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    select_only(objects_to_export)

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_texcoords=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_skins=include_skins,
        export_def_bones=False,
        export_animations=False,
    )

    size_bytes = out_path.stat().st_size
    size_mb = size_bytes / (1024.0 * 1024.0)

    verts = 0
    tris = 0
    bones = 0
    for obj in objects_to_export:
        if obj.type == "MESH":
            verts += len(obj.data.vertices)
            obj.data.calc_loop_triangles()
            tris += len(obj.data.loop_triangles)
        elif obj.type == "ARMATURE":
            bones = len(obj.data.bones)

    stats = {
        "file": str(out_path),
        "size_bytes": size_bytes,
        "size_mb": round(size_mb, 2),
        "verts": verts,
        "tris": tris,
        "bones": bones,
    }
    print(f"[EXPORT] {out_path.name}: {size_mb:.2f} MB | verts={verts} | tris={tris} | bones={bones}")
    return stats


def create_neck_liner_mesh(
    name: str,
    mat_liner: bpy.types.Material,
    z_bot: float = 1.41,
    z_top: float = 1.552,
    rx_bot: float = 0.082,
    ry_bot: float = 0.072,
    rx_top: float = 0.056,
    ry_top: float = 0.058,
    cy_bot: float = 0.044,
    cy_top: float = 0.052,
    local_offset: Vector = Vector((0.0, 0.0, 0.0)),
    skin_to_rig: bool = True,
) -> bpy.types.Object:
    """Create a dark opaque inner collar liner tube so swapped heads never reveal neck gaps."""
    bm = bmesh.new()
    segs = 32
    n_rings = 5
    rings = []
    for i in range(n_rings):
        t = i / float(n_rings - 1)
        z = z_bot + (z_top - z_bot) * t
        rx = rx_bot + (rx_top - rx_bot) * t
        ry = ry_bot + (ry_top - ry_bot) * t
        cy = cy_bot + (cy_top - cy_bot) * t
        ring = []
        for s in range(segs):
            ang = 2.0 * math.pi * s / segs
            p = Vector((math.cos(ang) * rx, cy + math.sin(ang) * ry, z)) + local_offset
            ring.append(bm.verts.new(p))
        rings.append(ring)

    for i in range(n_rings - 1):
        for s in range(segs):
            sn = (s + 1) % segs
            bm.faces.new((rings[i][s], rings[i][sn], rings[i + 1][sn], rings[i + 1][s]))

    # Cap BOTH bottom and top so the mesh is a closed manifold and recalc_face_normals guarantees outward normals!
    c_bot = bm.verts.new(Vector((0.0, cy_bot, z_bot + 0.004)) + local_offset)
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((rings[0][sn], rings[0][s], c_bot))

    c_top = bm.verts.new(Vector((0.0, cy_top, z_top - 0.008)) + local_offset)
    for s in range(segs):
        sn = (s + 1) % segs
        bm.faces.new((rings[-1][s], rings[-1][sn], c_top))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co - local_offset
            ang = math.atan2(co.y - cy_top, co.x)
            uv_layer.data[li].uv = (ang / (2.0 * math.pi) + 0.5, (co.z - z_bot) * 3.0)

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat_liner)
    set_smooth_shading(obj)

    if skin_to_rig:
        vg_sp2 = obj.vertex_groups.new(name="Spine2")
        vg_nk = obj.vertex_groups.new(name="Neck")
        for v in obj.data.vertices:
            w_nk = smoothstep(z_bot + 0.04, z_top - 0.01, v.co.z)
            if w_nk > 0.01:
                vg_nk.add([v.index], w_nk, "REPLACE")
            if 1.0 - w_nk > 0.01:
                vg_sp2.add([v.index], 1.0 - w_nk, "REPLACE")
    return obj


# ==============================================================================
# PROCEDURAL & DXT5nm TEXTURE PROCESSING UTILITIES
# ==============================================================================


def generate_normal_from_height_arr(height: np.ndarray, strength: float) -> np.ndarray:
    """Compute OpenGL tangent-space normal map (H, W, 3) float32 in [-1, 1] from height [0, 1]."""
    tl = np.roll(np.roll(height, 1, axis=0), 1, axis=1)
    tc = np.roll(height, 1, axis=0)
    tr = np.roll(np.roll(height, 1, axis=0), -1, axis=1)
    ml = np.roll(height, 1, axis=1)
    mr = np.roll(height, -1, axis=1)
    bl = np.roll(np.roll(height, -1, axis=0), 1, axis=1)
    bc = np.roll(height, -1, axis=0)
    br = np.roll(np.roll(height, -1, axis=0), -1, axis=1)

    dx = ((tr + 2.0 * mr + br) - (tl + 2.0 * ml + bl)) / 8.0
    dy = ((bl + 2.0 * bc + br) - (tl + 2.0 * tc + tr)) / 8.0

    nx = -dx * strength
    ny = dy * strength  # OpenGL +Y up (bottom row has smaller V, top row has larger V)
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    return np.stack([nx * inv_len, ny * inv_len, nz * inv_len], axis=-1)


def save_normal_arr(norm_xyz: np.ndarray, out_path: Path) -> Path:
    """Encode float32 unit normals [-1, 1] into an 8-bit OpenGL RGB normal PNG."""
    out_arr = np.clip((norm_xyz * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_arr, mode="RGB").save(out_path, format="PNG", optimize=True)
    return out_path


def reconstruct_opengl_normal_from_dxt5nm(
    bump_path: Path,
    albedo_img: Image.Image,
    max_size: int,
    out_name: str,
    bump_strength: float = 1.0,
    micro_sobel_strength: float = 0.85,
    flip_y: bool = True,
) -> Path:
    """Reconstruct a mathematically unit-length OpenGL tangent-space Normal PNG from Source/SWTOR DXT5nm.

    Verified against lukir.glb embedded textures:
      - Loose PNGs in jedi-armor.zip/textures/ are vertically flipped (flipY = 0.00 diff)
        relative to lukir.glb's UV coordinates, so we apply ImageOps.flip first.
      - Alpha (c3) carries 8-bit tangent-space X (higher precision than 5-bit R).
      - Green (c1) was DirectX -Y in the unflipped file; after ImageOps.flip its vertical
        derivative reverses into native OpenGL +Y tangent space.
      - Blue  (c2) was constant 248 (unnormalized) -> reconstructed as sqrt(1 - nx^2 - ny^2).
      - Blended cleanly with subtle micro-detail Sobel gradients from albedo for AAA crispness.
    """
    src = Image.open(bump_path).convert("RGBA")
    if flip_y:
        src = ImageOps.flip(src)
    w, h = src.size
    if max(w, h) > max_size:
        scale = max_size / float(max(w, h))
        nw, nh = max(16, int(round(w * scale))), max(16, int(round(h * scale)))
        src = src.resize((nw, nh), Image.Resampling.LANCZOS)

    arr = np.asarray(src, dtype=np.float32) / 255.0
    nx = (arr[:, :, 3] * 2.0 - 1.0) * bump_strength
    # After vertical flip, DirectX -Y becomes OpenGL +Y (negate only if not flipped)
    ny = ((arr[:, :, 1] * 2.0 - 1.0) * bump_strength) if flip_y else -((arr[:, :, 1] * 2.0 - 1.0) * bump_strength)

    # Blend subtle micro-grain detail from albedo luminance (RNM-like derivative addition)
    if micro_sobel_strength > 0.0:
        alb = albedo_img.convert("L").resize(src.size, Image.Resampling.LANCZOS)
        # High-pass filter albedo slightly so large color shifts don't fake bevels
        alb_arr = np.asarray(alb, dtype=np.float32) / 255.0
        blur_arr = np.asarray(alb.filter(ImageFilter.GaussianBlur(radius=3.0)), dtype=np.float32) / 255.0
        hp = np.clip(0.5 + (alb_arr - blur_arr) * 1.8, 0.0, 1.0)
        micro_n = generate_normal_from_height_arr(hp, micro_sobel_strength)
        nx = nx + micro_n[:, :, 0] * 0.45
        ny = ny + micro_n[:, :, 1] * 0.45

    mag2 = nx * nx + ny * ny
    scale_xy = np.where(mag2 > 0.92, np.sqrt(0.92 / np.maximum(mag2, 1e-6)), 1.0)
    nx *= scale_xy
    ny *= scale_xy
    nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.04, 1.0))

    norm_xyz = np.stack([nx, ny, nz], axis=-1)
    return save_normal_arr(norm_xyz, TMP_DIR / out_name)


def build_armored_jedi_materials() -> dict[str, bpy.types.Material]:
    """Build genuine film-reference PBR materials for Armored Jedi body, gears, and helmet.

    Note: All loose PNGs in jedi-armor.zip/textures/ are vertically flipped relative to
    lukir.glb's UV layout (verified flipY diff == 0.00), so every texture is flipped with
    ImageOps.flip() to match lukir.glb's UVs pixel-for-pixel.
    """
    mats: dict[str, bpy.types.Material] = {}
    # Pixel grids in flipped image space; y_orig maps back to unflipped PNG coordinates for region masks
    yy, xx = np.mgrid[0:1024, 0:1024]
    y_orig = 1023 - yy

    # 1. BODY (woven taupe/khaki tactical tunic, trousers, leather gloves, belt clasp)
    body_src = ImageOps.flip(Image.open(LUKIR_TEX_DIR / "body_4.png").convert("RGB"))
    body_img = body_src.resize((1024, 1024), Image.Resampling.LANCZOS)
    # Grounded warm contrast/saturation grading (removes washed-out Source Engine grey look)
    body_img = ImageEnhance.Color(body_img).enhance(1.16)
    body_img = ImageEnhance.Contrast(body_img).enhance(1.12)
    b_arr = np.asarray(body_img, dtype=np.float32) / 255.0
    # Slight warm taupe balance matching Order 66 Episode III Temple lighting
    b_arr[:, :, 0] = np.clip(b_arr[:, :, 0] * 0.96, 0.0, 1.0)
    b_arr[:, :, 1] = np.clip(b_arr[:, :, 1] * 0.93, 0.0, 1.0)
    b_arr[:, :, 2] = np.clip(b_arr[:, :, 2] * 0.87, 0.0, 1.0)
    body_bc_img = Image.fromarray((b_arr * 255.0).astype(np.uint8), mode="RGB")
    body_bc_path = TMP_DIR / "armored_body_bc.png"
    body_bc_img.save(body_bc_path, format="PNG", optimize=True)

    # Derive roughness & metallic maps using original unflipped region coordinates (y_orig):
    # - Woven fabric trousers/tunic: matte roughness 0.78-0.90
    # - Gloves (right side xx > 790, y_orig < 570): distressed leather roughness 0.56-0.68
    # - Center metallic buckle island (xx in [435..605], y_orig in [420..565]): metallic 0.78, roughness 0.34
    luma_b = 0.299 * b_arr[:, :, 0] + 0.587 * b_arr[:, :, 1] + 0.114 * b_arr[:, :, 2]
    rough_b = np.clip(0.86 - 0.12 * (luma_b - 0.35), 0.72, 0.92)
    metal_b = np.zeros_like(rough_b)
    glove_mask = (xx > 790) & (y_orig < 570)
    rough_b = np.where(glove_mask, np.clip(0.62 - 0.10 * (luma_b - 0.4), 0.48, 0.70), rough_b)
    buckle_mask = (xx >= 435) & (xx <= 605) & (y_orig >= 420) & (y_orig <= 565) & (luma_b > 0.22)
    rough_b = np.where(buckle_mask, 0.34, rough_b)
    metal_b = np.where(buckle_mask, 0.78, metal_b)

    body_r_path = TMP_DIR / "armored_body_r.png"
    body_m_path = TMP_DIR / "armored_body_m.png"
    Image.fromarray((rough_b * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(body_r_path)
    Image.fromarray((metal_b * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(body_m_path)

    body_n_path = reconstruct_opengl_normal_from_dxt5nm(
        LUKIR_TEX_DIR / "BodyBumps_5.png", body_bc_img, 1024, "armored_body_n.png",
        bump_strength=0.95, micro_sobel_strength=1.0, flip_y=True,
    )
    mats["body"] = make_pbr_material(
        name="Jedi_Armored_Body",
        base_color_path=body_bc_path,
        normal_path=body_n_path,
        roughness_path=body_r_path,
        metallic_path=body_m_path,
        normal_strength=0.90,
    )

    # 2. GEARS (ivory-white satin duraplast armor plates, leather kama/skirt, charcoal straps, metallic buckles)
    gears_src = ImageOps.flip(Image.open(LUKIR_TEX_DIR / "gears_0.png").convert("RGB"))
    gears_img = gears_src.resize((1024, 1024), Image.Resampling.LANCZOS)
    gears_img = ImageEnhance.Contrast(gears_img).enhance(1.14)
    gears_img = ImageEnhance.Color(gears_img).enhance(1.10)
    g_arr = np.asarray(gears_img, dtype=np.float32) / 255.0
    # Warm ivory duraplast tone (matches Episode III Clone / Temple Guard aesthetic)
    g_arr[:, :, 0] = np.clip(g_arr[:, :, 0] * 1.01, 0.0, 1.0)
    g_arr[:, :, 1] = np.clip(g_arr[:, :, 1] * 0.99, 0.0, 1.0)
    g_arr[:, :, 2] = np.clip(g_arr[:, :, 2] * 0.94, 0.0, 1.0)
    gears_bc_img = Image.fromarray((g_arr * 255.0).astype(np.uint8), mode="RGB")
    gears_bc_path = TMP_DIR / "armored_gears_bc.png"
    gears_bc_img.save(gears_bc_path, format="PNG", optimize=True)

    luma_g = 0.299 * g_arr[:, :, 0] + 0.587 * g_arr[:, :, 1] + 0.114 * g_arr[:, :, 2]
    is_plate = np.clip((luma_g - 0.36) / 0.22, 0.0, 1.0)
    rough_g = 0.72 * (1.0 - is_plate) + 0.36 * is_plate
    metal_g = 0.08 * (1.0 - is_plate) + 0.20 * is_plate

    kama_mask = (xx > 590) & (y_orig < 585)
    rough_g = np.where(kama_mask, np.clip(0.62 - 0.12 * (luma_g - 0.4), 0.48, 0.74), rough_g)
    metal_g = np.where(kama_mask, 0.04, metal_g)

    tech_mask = (y_orig > 760) & (xx > 340) & (xx < 780) & (luma_g > 0.28)
    rough_g = np.where(tech_mask, 0.30, rough_g)
    metal_g = np.where(tech_mask, 0.68, metal_g)

    g_gray = np.asarray(gears_bc_img.convert("L"), dtype=np.float32) / 255.0
    g_blur = np.asarray(gears_bc_img.convert("L").filter(ImageFilter.GaussianBlur(radius=4.0)), dtype=np.float32) / 255.0
    rough_g = np.clip(rough_g + (g_blur - g_gray) * 0.45, 0.22, 0.88)

    gears_r_path = TMP_DIR / "armored_gears_r.png"
    gears_m_path = TMP_DIR / "armored_gears_m.png"
    Image.fromarray((rough_g * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(gears_r_path)
    Image.fromarray((metal_g * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(gears_m_path)

    gears_n_path = reconstruct_opengl_normal_from_dxt5nm(
        LUKIR_TEX_DIR / "GearsBumps_1.png", gears_bc_img, 1024, "armored_gears_n.png",
        bump_strength=1.0, micro_sobel_strength=0.90, flip_y=True,
    )
    mats["gears"] = make_pbr_material(
        name="Jedi_Armored_Gears",
        base_color_path=gears_bc_path,
        normal_path=gears_n_path,
        roughness_path=gears_r_path,
        metallic_path=gears_m_path,
        normal_strength=0.95,
    )

    # 3. HELMET (brushed ivory duraplast shell, gunmetal rear vents/earcaps, sleek reflective frosted-platinum visor)
    helm_src = ImageOps.flip(Image.open(LUKIR_TEX_DIR / "helmet_2.png").convert("RGB"))
    helm_img = helm_src.resize((1024, 1024), Image.Resampling.LANCZOS)
    helm_img = ImageEnhance.Contrast(helm_img).enhance(1.12)
    h_arr = np.asarray(helm_img, dtype=np.float32) / 255.0
    luma_h = 0.299 * h_arr[:, :, 0] + 0.587 * h_arr[:, :, 1] + 0.114 * h_arr[:, :, 2]

    # Visor faceplate (unflipped upper-right white shield: xx > 610, y_orig < 405, bright luma > 0.72)
    # Crest inlay (unflipped left vertical white oval: xx < 340, y_orig in [105..885], bright luma > 0.76)
    visor_mask = (xx > 610) & (y_orig < 405) & (luma_h > 0.72)
    crest_mask = (xx < 340) & (y_orig > 105) & (y_orig < 885) & (luma_h > 0.76)
    dark_vent_mask = luma_h < 0.34

    h_bc = h_arr.copy()
    h_bc[:, :, 0] = np.clip(h_bc[:, :, 0] * 1.00, 0.0, 1.0)
    h_bc[:, :, 1] = np.clip(h_bc[:, :, 1] * 0.99, 0.0, 1.0)
    h_bc[:, :, 2] = np.clip(h_bc[:, :, 2] * 0.95, 0.0, 1.0)
    # Sleek armored optical faceplate: smoky platinum-cyan optical visor with restrained glow
    h_bc[visor_mask, 0] = np.clip(h_arr[visor_mask, 0] * 0.76, 0.0, 1.0)
    h_bc[visor_mask, 1] = np.clip(h_arr[visor_mask, 1] * 0.85, 0.0, 1.0)
    h_bc[visor_mask, 2] = np.clip(h_arr[visor_mask, 2] * 0.96, 0.0, 1.0)
    h_em = np.zeros_like(h_bc)
    visor_core = (xx > 635) & (y_orig < 385) & (luma_h > 0.84)
    h_em[visor_core, 0] = 0.65
    h_em[visor_core, 1] = 0.82
    h_em[visor_core, 2] = 0.98

    helm_bc_img = Image.fromarray((h_bc * 255.0).astype(np.uint8), mode="RGB")
    helm_bc_path = TMP_DIR / "armored_helmet_bc.png"
    helm_bc_img.save(helm_bc_path, format="PNG", optimize=True)
    helm_em_path = TMP_DIR / "armored_helmet_em.png"
    Image.fromarray((h_em * 255.0).astype(np.uint8), mode="RGB").resize((512, 512), Image.Resampling.LANCZOS).save(helm_em_path)

    rough_h = np.full((1024, 1024), 0.36, dtype=np.float32)
    metal_h = np.full((1024, 1024), 0.22, dtype=np.float32)
    rough_h = np.where(dark_vent_mask, 0.34, rough_h)
    metal_h = np.where(dark_vent_mask, 0.72, metal_h)
    rough_h = np.where(crest_mask, 0.24, rough_h)
    metal_h = np.where(crest_mask, 0.38, metal_h)
    rough_h = np.where(visor_mask, 0.10, rough_h)
    metal_h = np.where(visor_mask, 0.55, metal_h)

    h_gray = np.asarray(helm_bc_img.convert("L"), dtype=np.float32) / 255.0
    h_blur = np.asarray(helm_bc_img.convert("L").filter(ImageFilter.GaussianBlur(radius=3.5)), dtype=np.float32) / 255.0
    rough_h = np.where(visor_mask, rough_h, np.clip(rough_h + (h_blur - h_gray) * 0.40, 0.22, 0.75))

    helm_r_path = TMP_DIR / "armored_helmet_r.png"
    helm_m_path = TMP_DIR / "armored_helmet_m.png"
    Image.fromarray((rough_h * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(helm_r_path)
    Image.fromarray((metal_h * 255.0).astype(np.uint8), mode="L").resize((512, 512), Image.Resampling.LANCZOS).save(helm_m_path)

    helm_n_path = reconstruct_opengl_normal_from_dxt5nm(
        LUKIR_TEX_DIR / "HelmetBumps_3.png", helm_bc_img, 1024, "armored_helmet_n.png",
        bump_strength=1.0, micro_sobel_strength=0.70, flip_y=True,
    )
    mats["helmet"] = make_pbr_material(
        name="Jedi_Armored_Helmet",
        base_color_path=helm_bc_path,
        normal_path=helm_n_path,
        roughness_path=helm_r_path,
        metallic_path=helm_m_path,
        emissive_path=helm_em_path,
        normal_strength=0.95,
        emissive_strength=0.18,
    )

    # 4. Dark woven tactical undersuit neck seal (for body liner & helmet lower seal)
    liner_bc, liner_n, liner_r = synthesize_woven_cloth_pbr(
        tag="armored_neck_seal",
        base_rgb=(0.14, 0.13, 0.12),
        weave_cycles=64,
        rough_base=0.78,
        size=512,
        seed=7101,
    )
    mats["neck_seal"] = make_pbr_material(
        name="Jedi_Armored_Neck_Seal",
        base_color_path=liner_bc,
        normal_path=liner_n,
        roughness_path=liner_r,
        metallic_val=0.05,
        normal_strength=0.75,
    )

    return mats


# ==============================================================================
# PROCEDURAL FILM-REFERENCE PBR GENERATORS (SENTINEL & SHARED TEXTILES)
# ==============================================================================


def _periodic_fft_noise(size: int, sigma_freq: float, seed: int) -> np.ndarray:
    """Generate 100% tileable normalized periodic Gaussian noise via FFT filtering."""
    rng = np.random.default_rng(seed)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft_n = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    f2 = fx * fx + fy * fy
    filtered = np.fft.irfft2(fft_n * np.exp(-f2 / (sigma_freq * sigma_freq)), s=(size, size)).astype(np.float32)
    std = max(float(filtered.std()), 1e-5)
    return filtered / std


def synthesize_woven_cloth_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    weave_cycles: int = 128,
    rough_base: float = 0.85,
    size: int = 1024,
    seed: int = 8001,
) -> tuple[Path, Path, Path]:
    """Synthesize seamless tileable heavy Star Wars woven wool twill PBR maps (Albedo, Normal, Roughness)."""
    y_idx = np.arange(size, dtype=np.float32)[:, None]
    x_idx = np.arange(size, dtype=np.float32)[None, :]

    # Crisp diagonal herringbone/twill weave + warp/weft thread ribs
    twill = np.sin((2.0 * x_idx + y_idx) * 2.0 * math.pi * (weave_cycles / 2.0) / size)
    warp = np.sin(x_idx * 2.0 * math.pi * weave_cycles / size)
    weft = np.sin(y_idx * 2.0 * math.pi * weave_cycles / size)
    weave_h = 0.45 * twill + 0.30 * warp + 0.25 * weft

    # Multi-scale organic wool slub & macro cloth tonal depth
    slub = _periodic_fft_noise(size, 0.055, seed)
    macro = _periodic_fft_noise(size, 0.012, seed + 1)
    fine = _periodic_fft_noise(size, 0.22, seed + 2)

    height = np.clip(0.5 + 0.14 * weave_h + 0.09 * slub + 0.05 * macro + 0.04 * fine, 0.0, 1.0)

    # Rich organic fiber color variation (warm-cool thread variance)
    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    luma_mod = (0.09 * weave_h + 0.08 * slub + 0.07 * macro + 0.03 * fine)[:, :, None]
    fiber_tint = np.array([[[1.08, 0.99, 0.92]]], dtype=np.float32)
    albedo = np.clip(base * (1.0 + luma_mod * fiber_tint), 0.015, 0.98)

    # Roughness: thread peaks slightly less rough, deep weave crevices fully matte
    rough = np.clip(rough_base - 0.06 * weave_h - 0.04 * slub + 0.04 * macro, 0.68, 0.96)

    bc_path = TMP_DIR / f"{tag}_bc.png"
    n_path = TMP_DIR / f"{tag}_n.png"
    r_path = TMP_DIR / f"{tag}_r.png"
    Image.fromarray((albedo * 255.0).astype(np.uint8), mode="RGB").save(bc_path, format="PNG", optimize=True)
    save_normal_arr(generate_normal_from_height_arr(height, strength=3.2), n_path)
    Image.fromarray((rough * 255.0).astype(np.uint8), mode="L").resize((256, 256), Image.Resampling.LANCZOS).save(r_path)
    return bc_path, n_path, r_path


def synthesize_leather_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    rough_base: float = 0.50,
    size: int = 1024,
    seed: int = 8101,
) -> tuple[Path, Path, Path]:
    """Synthesize seamless distressed saddle/tactical pebbled leather PBR maps."""
    # Layered organic pebble grain + creased wear folds + micro-pores
    pebble_a = np.abs(_periodic_fft_noise(size, 0.095, seed))
    pebble_b = _periodic_fft_noise(size, 0.16, seed + 1)
    creases = np.abs(_periodic_fft_noise(size, 0.025, seed + 2))
    macro = _periodic_fft_noise(size, 0.009, seed + 3)

    # Pebbled leather cells: rounded bumps separated by fine dark cracks
    grain = np.clip(1.0 - 0.55 * pebble_a, 0.0, 1.0)
    crease_grooves = np.clip(creases * 0.85, 0.0, 1.0)
    height = np.clip(0.50 + 0.24 * (grain - 0.5) + 0.14 * (crease_grooves - 0.5) + 0.06 * pebble_b, 0.0, 1.0)

    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    # Raised pebbles and worn patches slightly warmer/lighter; creases deeper espresso
    wear = np.clip(0.5 + 0.25 * macro, 0.0, 1.0)
    albedo = np.clip(
        base * (0.76 + 0.30 * grain[:, :, None] + 0.16 * crease_grooves[:, :, None] + 0.12 * wear[:, :, None]),
        0.012, 0.95,
    )
    # Polished leather grain crests, matte creases
    rough = np.clip(rough_base + 0.14 * (0.5 - grain) + 0.10 * (0.5 - crease_grooves) - 0.07 * macro, 0.28, 0.78)

    bc_path = TMP_DIR / f"{tag}_bc.png"
    n_path = TMP_DIR / f"{tag}_n.png"
    r_path = TMP_DIR / f"{tag}_r.png"
    Image.fromarray((albedo * 255.0).astype(np.uint8), mode="RGB").save(bc_path, format="PNG", optimize=True)
    save_normal_arr(generate_normal_from_height_arr(height, strength=3.4), n_path)
    Image.fromarray((rough * 255.0).astype(np.uint8), mode="L").resize((256, 256), Image.Resampling.LANCZOS).save(r_path)
    return bc_path, n_path, r_path


def synthesize_brushed_metal_pbr(
    tag: str,
    base_rgb: tuple[float, float, float],
    patina_rgb: tuple[float, float, float],
    rough_base: float = 0.30,
    metal_base: float = 0.88,
    size: int = 1024,
    seed: int = 8201,
) -> tuple[Path, Path, Path, Path]:
    """Synthesize weathered anisotropic brushed antique bronze-gold / gunmetal PBR maps."""
    rng = np.random.default_rng(seed)
    # Anisotropic brushed streaks (stretched horizontally via FFT)
    raw = rng.normal(0.0, 1.0, (size, size)).astype(np.float32)
    fft_n = np.fft.rfft2(raw)
    fy = np.fft.fftfreq(size)[:, None]
    fx = np.fft.rfftfreq(size)[None, :]
    brush = np.fft.irfft2(fft_n * np.exp(-(fx * fx / (0.018 ** 2) + fy * fy / (0.28 ** 2))), s=(size, size)).astype(np.float32)
    brush /= max(float(brush.std()), 1e-5)

    # Diagonal micro-scratches & weathered patina blotches
    scratch = np.fft.irfft2(
        np.fft.rfft2(rng.normal(0.0, 1.0, (size, size)).astype(np.float32))
        * np.exp(-(((fx + fy) ** 2) / (0.025 ** 2) + ((fx - fy) ** 2) / (0.26 ** 2))),
        s=(size, size),
    ).astype(np.float32)
    scratch /= max(float(scratch.std()), 1e-5)
    scratch_lines = np.clip(np.abs(scratch) - 1.4, 0.0, 2.5) / 2.5

    patina = np.clip(0.5 + 0.35 * _periodic_fft_noise(size, 0.022, seed + 5), 0.0, 1.0)
    micro_pit = _periodic_fft_noise(size, 0.14, seed + 6)

    base = np.array(base_rgb, dtype=np.float32)[None, None, :]
    pat = np.array(patina_rgb, dtype=np.float32)[None, None, :]
    pat_mix = np.clip((patina - 0.45) * 0.95, 0.0, 0.55)[:, :, None]
    albedo = base * (1.0 - pat_mix) + pat * pat_mix
    albedo = np.clip(albedo * (1.0 + 0.06 * brush[:, :, None] + 0.12 * scratch_lines[:, :, None]), 0.02, 0.98)

    height = np.clip(0.5 + 0.12 * brush - 0.22 * scratch_lines + 0.06 * micro_pit, 0.0, 1.0)
    rough = np.clip(rough_base + 0.16 * pat_mix[:, :, 0] - 0.08 * scratch_lines + 0.04 * brush, 0.16, 0.62)
    metal = np.clip(metal_base - 0.18 * pat_mix[:, :, 0] + 0.06 * scratch_lines, 0.55, 0.98)

    bc_path = TMP_DIR / f"{tag}_bc.png"
    n_path = TMP_DIR / f"{tag}_n.png"
    r_path = TMP_DIR / f"{tag}_r.png"
    m_path = TMP_DIR / f"{tag}_m.png"
    Image.fromarray((albedo * 255.0).astype(np.uint8), mode="RGB").save(bc_path, format="PNG", optimize=True)
    save_normal_arr(generate_normal_from_height_arr(height, strength=2.6), n_path)
    Image.fromarray((rough * 255.0).astype(np.uint8), mode="L").resize((256, 256), Image.Resampling.LANCZOS).save(r_path)
    Image.fromarray((metal * 255.0).astype(np.uint8), mode="L").resize((256, 256), Image.Resampling.LANCZOS).save(m_path)
    return bc_path, n_path, r_path, m_path


def build_sentinel_pbr_materials() -> dict[str, bpy.types.Material]:
    """Create rich multi-layer film-reference PBR material library for Jedi Sentinel.

    Uses crisp 512px 100% seamless tileable swatches paired with 2.0x UV tiling on
    the Sentinel meshes so weave/leather/brush micro-detail stays razor-sharp up
    close while keeping jedi_body_sentinel.glb cleanly under ~6 MB.
    """
    mats: dict[str, bpy.types.Material] = {}

    # 1. Heavy Dark Charcoal / Obsidian-Umber Woven Sentinel Coat & Cuirass Undershell
    bc, n, r = synthesize_woven_cloth_pbr(
        "sentinel_coat_wool", base_rgb=(0.085, 0.078, 0.075), weave_cycles=64, rough_base=0.84, size=512, seed=9001
    )
    mats["coat_wool"] = make_pbr_material(
        "Jedi_Sentinel_Coat_Wool", base_color_path=bc, normal_path=n, roughness_path=r, metallic_val=0.0, normal_strength=0.85
    )

    # 2. Deep Episode III Temple Burgundy-Umber Woven Tunic, Tabard & Folded Hood-Down
    bc, n, r = synthesize_woven_cloth_pbr(
        "sentinel_tunic_wool", base_rgb=(0.24, 0.072, 0.058), weave_cycles=64, rough_base=0.84, size=512, seed=9011
    )
    mats["tunic_wool"] = make_pbr_material(
        "Jedi_Sentinel_Tunic_Wool", base_color_path=bc, normal_path=n, roughness_path=r, metallic_val=0.0, normal_strength=0.85
    )

    # 3. Warm Dark Walnut / Espresso Woven Field Trousers
    bc, n, r = synthesize_woven_cloth_pbr(
        "sentinel_trousers", base_rgb=(0.18, 0.125, 0.095), weave_cycles=64, rough_base=0.82, size=512, seed=9021
    )
    mats["trousers"] = make_pbr_material(
        "Jedi_Sentinel_Trousers", base_color_path=bc, normal_path=n, roughness_path=r, metallic_val=0.0, normal_strength=0.80
    )

    # 4. Weathered Brushed Antique Temple Bronze-Gold Armor Trim, Pauldrons & Shin Bands
    bc, n, r, m = synthesize_brushed_metal_pbr(
        "sentinel_antique_gold",
        base_rgb=(0.68, 0.50, 0.21),
        patina_rgb=(0.26, 0.19, 0.10),
        rough_base=0.29,
        metal_base=0.88,
        size=512,
        seed=9031,
    )
    mats["antique_gold"] = make_pbr_material(
        "Jedi_Sentinel_Antique_Gold",
        base_color_path=bc,
        normal_path=n,
        roughness_path=r,
        metallic_path=m,
        normal_strength=0.85,
    )

    # 5. Distressed Dark Espresso/Charcoal Saddle Leather (Boots, Vambraces, Straps, Full-Finger Tactical Gloves)
    bc, n, r = synthesize_leather_pbr(
        "sentinel_dark_leather", base_rgb=(0.075, 0.062, 0.056), rough_base=0.46, size=512, seed=9041
    )
    mats["dark_leather"] = make_pbr_material(
        "Jedi_Sentinel_Dark_Leather", base_color_path=bc, normal_path=n, roughness_path=r, metallic_val=0.05, normal_strength=0.90
    )

    # 6. Warm Weathered Saddle Chestnut Leather (Utility Belt Pouches)
    bc, n, r = synthesize_leather_pbr(
        "sentinel_pouch_leather", base_rgb=(0.25, 0.13, 0.08), rough_base=0.50, size=512, seed=9051
    )
    mats["pouch_leather"] = make_pbr_material(
        "Jedi_Sentinel_Pouch_Leather", base_color_path=bc, normal_path=n, roughness_path=r, metallic_val=0.04, normal_strength=0.92
    )

    # 7. Weathered Dark Gunmetal Durasteel (Belt Capsules, Belt Clips, Pouch Buckles)
    bc, n, r, m = synthesize_brushed_metal_pbr(
        "sentinel_gunmetal",
        base_rgb=(0.26, 0.27, 0.29),
        patina_rgb=(0.10, 0.11, 0.12),
        rough_base=0.32,
        metal_base=0.86,
        size=512,
        seed=9061,
    )
    mats["gunmetal"] = make_pbr_material(
        "Jedi_Sentinel_Gunmetal",
        base_color_path=bc,
        normal_path=n,
        roughness_path=r,
        metallic_path=m,
        normal_strength=0.80,
    )

    return mats


# ==============================================================================
# PART 1: ARMORED JEDI BODY & STANDALONE ARMORED HELMET (jedi-armor.zip)
# ==============================================================================


def _pose_valve_armature_to_order66(valve_arm: bpy.types.Object, rig: bpy.types.Object) -> None:
    """Conform ValveBiped limb chains cleanly to Order66Rig rest directions using joint-to-joint vectors.

    Because glTF import of Source Engine skeletons leaves bone tails pointing along
    +Y rather than toward child joints, we compute every bone's true axis directly
    from (child_head_world - bone_head_world).
    """
    # List of (valve_bone, valve_child_for_dir, rig_bone, rig_child_for_dir) in strict parent-before-child order
    align_chain = [
        # Left arm chain
        ("ValveBiped.Bip01_L_Clavicle", "ValveBiped.Bip01_L_UpperArm", "LeftShoulder", "LeftArm"),
        ("ValveBiped.Bip01_L_UpperArm", "ValveBiped.Bip01_L_Forearm", "LeftArm", "LeftForeArm"),
        ("ValveBiped.Bip01_L_Forearm", "ValveBiped.Bip01_L_Hand", "LeftForeArm", "LeftHand"),
        ("ValveBiped.Bip01_L_Hand", "ValveBiped.Bip01_L_Finger2", "LeftHand", "LeftHandMiddle1"),
        # Right arm chain
        ("ValveBiped.Bip01_R_Clavicle", "ValveBiped.Bip01_R_UpperArm", "RightShoulder", "RightArm"),
        ("ValveBiped.Bip01_R_UpperArm", "ValveBiped.Bip01_R_Forearm", "RightArm", "RightForeArm"),
        ("ValveBiped.Bip01_R_Forearm", "ValveBiped.Bip01_R_Hand", "RightForeArm", "RightHand"),
        ("ValveBiped.Bip01_R_Hand", "ValveBiped.Bip01_R_Finger2", "RightHand", "RightHandMiddle1"),
        # Left leg chain
        ("ValveBiped.Bip01_L_Thigh", "ValveBiped.Bip01_L_Calf", "LeftUpLeg", "LeftLeg"),
        ("ValveBiped.Bip01_L_Calf", "ValveBiped.Bip01_L_Foot", "LeftLeg", "LeftFoot"),
        ("ValveBiped.Bip01_L_Foot", "ValveBiped.Bip01_L_Toe0", "LeftFoot", "LeftToeBase"),
        # Right leg chain
        ("ValveBiped.Bip01_R_Thigh", "ValveBiped.Bip01_R_Calf", "RightUpLeg", "RightLeg"),
        ("ValveBiped.Bip01_R_Calf", "ValveBiped.Bip01_R_Foot", "RightLeg", "RightFoot"),
        ("ValveBiped.Bip01_R_Foot", "ValveBiped.Bip01_R_Toe0", "RightFoot", "RightToeBase"),
    ]

    arm_mat = valve_arm.matrix_world
    arm_mat_inv = arm_mat.inverted()

    for vb_name, vc_name, rb_name, rc_name in align_chain:
        pb = valve_arm.pose.bones.get(vb_name)
        pc = valve_arm.pose.bones.get(vc_name)
        rb = rig.data.bones.get(rb_name)
        rc = rig.data.bones.get(rc_name)
        if not (pb and pc and rb and rc):
            continue

        cur_h = arm_mat @ pb.head
        cur_c = arm_mat @ pc.head
        cur_dir = (cur_c - cur_h)
        if cur_dir.length < 1e-4:
            continue
        cur_dir.normalize()

        tgt_h = rig.matrix_world @ rb.head_local
        tgt_c = rig.matrix_world @ rc.head_local
        tgt_dir = (tgt_c - tgt_h).normalized()

        angle = cur_dir.angle(tgt_dir)
        if angle < 1e-4:
            continue
        # Clamp clavicle rotation slightly so chest armor plates never warp asymmetrically
        if "Clavicle" in vb_name:
            angle_lim = math.radians(10.0)
            if angle > angle_lim:
                q_full = cur_dir.rotation_difference(tgt_dir)
                q_part = q_full.slerp(q_full.inverted() @ q_full, 1.0 - (angle_lim / angle))
                dq_world = q_part.to_matrix().to_4x4()
            else:
                dq_world = cur_dir.rotation_difference(tgt_dir).to_matrix().to_4x4()
        else:
            dq_world = cur_dir.rotation_difference(tgt_dir).to_matrix().to_4x4()

        m_world = arm_mat @ pb.matrix
        head_pos = m_world.translation.copy()
        m_rot = Matrix.Translation(head_pos) @ dq_world @ Matrix.Translation(-head_pos) @ m_world
        pb.matrix = arm_mat_inv @ m_rot
        bpy.context.view_layer.update()


def _remap_and_enhance_armored_weights(body_obj: bpy.types.Object, rig: bpy.types.Object) -> None:
    """Remap ValveBiped vertex groups onto Order66Rig, add RobeFront/Back kama weights, clamp & normalize."""
    mesh = body_obj.data
    n_verts = len(mesh.vertices)

    # Accumulate remapped weights per vertex into canonical Order66Rig bone names
    remapped: list[dict[str, float]] = [{} for _ in range(n_verts)]
    orig_names = [vg.name for vg in body_obj.vertex_groups]

    # Identify vertices belonging to the gears material (index 0) for kama/skirt detection
    gears_mat_idx = next((i for i, m in enumerate(mesh.materials) if m and "Gears" in m.name), 0)
    gears_vids = set()
    for poly in mesh.polygons:
        if poly.material_index == gears_mat_idx:
            gears_vids.update(poly.vertices)

    for v in mesh.vertices:
        wd: dict[str, float] = {}
        for g in v.groups:
            if g.weight <= 1e-5:
                continue
            src_name = orig_names[g.group]
            dst_name = VALVE_TO_ORDER66.get(src_name)
            if dst_name is None:
                raise RuntimeError(f"Unmapped ValveBiped vertex group: {src_name}")
            # On the headless body, prevent any stray upper collar vertex from rotating wildly with Head
            if dst_name == "Head":
                dst_name = "Neck"
            wd[dst_name] = wd.get(dst_name, 0.0) + g.weight

        # Blend ONLY upper/mid kama skirt panels (0.62 < Z < 0.98) onto RobeFront/Back;
        # strictly exclude any shin/knee/boot vertices (LeftLeg/RightLeg/Foot/Toe)!
        p = v.co
        has_lower_leg = any(k in wd for k in ("LeftLeg", "RightLeg", "LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"))
        if v.index in gears_vids and not has_lower_leg and 0.62 < p.z < 0.98:
            l_hip = rig.data.bones["LeftUpLeg"].head_local
            l_knee = rig.data.bones["LeftLeg"].head_local
            r_hip = rig.data.bones["RightUpLeg"].head_local
            r_knee = rig.data.bones["RightLeg"].head_local
            d_l, _ = point_to_segment_dist(p, l_hip, l_knee)
            d_r, _ = point_to_segment_dist(p, r_hip, r_knee)
            d_leg = min(d_l, d_r)
            if d_leg > 0.088 or (abs(p.x) > 0.155 and p.z < 0.95):
                w_robe = 0.36 * smoothstep(0.97, 0.78, p.z) * smoothstep(0.085, 0.120, max(d_leg, abs(p.x) * 0.65))
                if w_robe > 0.02:
                    t_lr = smoothstep(-0.04, 0.04, p.x)
                    t_fb = smoothstep(-0.04, 0.06, p.y)
                    for k in list(wd.keys()):
                        wd[k] *= (1.0 - w_robe)
                    wd["RobeFrontL"] = wd.get("RobeFrontL", 0.0) + w_robe * t_lr * (1.0 - t_fb)
                    wd["RobeFrontR"] = wd.get("RobeFrontR", 0.0) + w_robe * (1.0 - t_lr) * (1.0 - t_fb)
                    wd["RobeBackL"] = wd.get("RobeBackL", 0.0) + w_robe * t_lr * t_fb
                    wd["RobeBackR"] = wd.get("RobeBackR", 0.0) + w_robe * (1.0 - t_lr) * t_fb

        if not wd:
            wd = {"Spine": 1.0}
        remapped[v.index] = wd

    # Rebuild vertex groups cleanly with exact Order66Rig bone names
    body_obj.vertex_groups.clear()
    vg_cache: dict[str, bpy.types.VertexGroup] = {}
    rig_bones = set(rig.data.bones.keys())

    for v_idx, wd in enumerate(remapped):
        items = [(k, w) for k, w in wd.items() if w > 1e-4]
        items.sort(key=lambda kv: kv[1], reverse=True)
        items = items[:4]
        tot = sum(w for _, w in items)
        if tot <= 1e-6:
            items = [("Spine", 1.0)]
            tot = 1.0
        for bname, w in items:
            if bname not in rig_bones:
                raise RuntimeError(f"Target bone '{bname}' not in Order66Rig!")
            if bname not in vg_cache:
                vg_cache[bname] = body_obj.vertex_groups.new(name=bname)
            vg_cache[bname].add([v_idx], w / tot, "REPLACE")

    # Enforce Blender's limit_total(4) + normalize_all pass for strict glTF 4-joint compliance
    select_only(body_obj)
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)


def _check_helmet_hood_up_compatibility(helmet_glb_path: Path) -> bool:
    """Measure geometric clearance/clipping of exported helmet GLB inside jedi_hood_up.glb."""
    hood_path = OUT_CHAR_DIR / "jedi_hood_up.glb"
    if not hood_path.exists():
        return False

    reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(helmet_glb_path))
    helmet_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    bpy.ops.import_scene.gltf(filepath=str(hood_path))
    hood_meshes = [o for o in bpy.data.objects if o.type == "MESH" and o not in helmet_meshes]
    bpy.context.view_layer.update()

    h_mn, h_mx = world_bbox_of_meshes(helmet_meshes)
    u_mn, u_mx = world_bbox_of_meshes(hood_meshes)

    # Check if any upper/side/back helmet vertices poke outside the hood outer shell
    # Build BVH of hood mesh in world space
    bm_hood = bmesh.new()
    deps = bpy.context.evaluated_depsgraph_get()
    for hm in hood_meshes:
        ev = hm.evaluated_get(deps)
        me = ev.to_mesh()
        me.transform(ev.matrix_world)
        bm_hood.from_mesh(me)
        ev.to_mesh_clear()
    bvh_hood = BVHTree.FromBMesh(bm_hood)

    # Cast rays from head center (0, 0.01, 0.11) through every upper/back helmet vertex (Z > 0.02, Y > -0.06)
    center = Vector((0.0, 0.01, 0.10))
    protrude_count = 0
    tested_count = 0
    max_excess = 0.0
    for obj in helmet_meshes:
        ev = obj.evaluated_get(deps)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            wp = mw @ v.co
            # Only test cranium/sides/back region covered by the hood (not the open front face/visor opening!)
            if wp.z < 0.01 or wp.y < -0.055:
                continue
            tested_count += 1
            ray = wp - center
            dist = ray.length
            if dist < 1e-4:
                continue
            hit_loc, _, _, hit_dist = bvh_hood.ray_cast(center, ray.normalized(), 0.50)
            if hit_loc is not None:
                # Hood shell is thin cloth; if helmet vertex is further from center than hood shell -> clips through!
                excess = dist - hit_dist
                if excess > 0.002:
                    protrude_count += 1
                    max_excess = max(max_excess, excess)
        ev.to_mesh_clear()

    bm_hood.free()
    compatible = (protrude_count <= 5 and max_excess < 0.008)
    print(
        f"[HOOD CHECK] Helmet bbox: X=[{h_mn.x:+.3f},{h_mx.x:+.3f}] Y=[{h_mn.y:+.3f},{h_mx.y:+.3f}] Z=[{h_mn.z:+.3f},{h_mx.z:+.3f}] | "
        f"Hood bbox: X=[{u_mn.x:+.3f},{u_mx.x:+.3f}] Y=[{u_mn.y:+.3f},{u_mx.y:+.3f}] Z=[{u_mn.z:+.3f},{u_mx.z:+.3f}] | "
        f"protruding={protrude_count}/{tested_count} max_excess={max_excess:.4f}m -> hood_up_compatible={compatible}"
    )
    return compatible


def build_armored_jedi() -> dict:
    """Build assets/characters/jedi_body_armored.glb and jedi_heads/head_jedi_armored_helmet.glb."""
    print("\n" + "=" * 74)
    print("[ARMORED JEDI] Building jedi_body_armored.glb & head_jedi_armored_helmet.glb")
    print("=" * 74)
    reset_scene()
    rig = append_canonical_rig()

    bpy.ops.import_scene.gltf(filepath=str(LUKIR_GLB))
    bpy.context.view_layer.update()

    # Clean non-character helpers from lukir.glb
    for obj in list(bpy.data.objects):
        if obj == rig:
            continue
        if obj.type == "EMPTY":
            bpy.data.objects.remove(obj, do_unlink=True)
        elif obj.type == "MESH" and obj.name.startswith("Icosphere") and len(obj.data.materials) == 0:
            bpy.data.objects.remove(obj, do_unlink=True)

    valve_arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and o != rig), None)
    mesh_obj = next((o for o in bpy.data.objects if o.type == "MESH"), None)
    if valve_arm is None or mesh_obj is None:
        raise RuntimeError(f"Failed to locate armature/mesh in {LUKIR_GLB}")

    valve_arm.animation_data_clear()
    for pb in valve_arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()

    # 1. Scale uniformly so total Armored Jedi height (soles to helmet crown) == 1.820m
    mn_raw, mx_raw = world_bbox_of_meshes([mesh_obj])
    raw_h = mx_raw.z - mn_raw.z
    scale_f = TARGET_HEIGHT / raw_h
    valve_arm.scale = valve_arm.scale * scale_f
    bpy.context.view_layer.update()

    # Ground feet at Z=0, center X, align Pelvis Y to Order66Rig Hips Y
    mn_s, mx_s = world_bbox_of_meshes([mesh_obj])
    pelvis_w = valve_arm.matrix_world @ valve_arm.data.bones["ValveBiped.Bip01_Pelvis"].head_local
    rig_hips = rig.matrix_world @ rig.data.bones["Hips"].head_local
    valve_arm.location.x += rig_hips.x - pelvis_w.x
    valve_arm.location.y += rig_hips.y - pelvis_w.y
    valve_arm.location.z -= mn_s.z
    bpy.context.view_layer.update()

    # 2. Conform ValveBiped limbs smoothly to Order66Rig rest pose
    _pose_valve_armature_to_order66(valve_arm, rig)

    # Re-ground & fine-tune height cleanly to 1.820m after limb pose conformation
    mn_p, mx_p = world_bbox_of_meshes([mesh_obj])
    valve_arm.location.z -= mn_p.z
    bpy.context.view_layer.update()
    mn_p2, mx_p2 = world_bbox_of_meshes([mesh_obj])
    cur_h = mx_p2.z - mn_p2.z
    if abs(cur_h - TARGET_HEIGHT) > 0.002:
        valve_arm.scale = valve_arm.scale * (TARGET_HEIGHT / cur_h)
        bpy.context.view_layer.update()
        mn_p3, _ = world_bbox_of_meshes([mesh_obj])
        valve_arm.location.z -= mn_p3.z
        bpy.context.view_layer.update()

    # Measure ValveBiped Head position in conformed world space before removing valve_arm
    valve_head_w = valve_arm.matrix_world @ valve_arm.data.bones["ValveBiped.Bip01_Head1"].head_local
    valve_neck_w = valve_arm.matrix_world @ valve_arm.data.bones["ValveBiped.Bip01_Neck1"].head_local
    print(
        f"[ARMORED] Conformed ValveBiped Neck={tuple(round(v,4) for v in valve_neck_w)} "
        f"Head={tuple(round(v,4) for v in valve_head_w)} vs Canon Head={tuple(round(v,4) for v in HEAD_PIVOT_BLENDER)}"
    )

    # 3. Bake conformed pose into mesh geometry and remove ValveBiped armature
    select_only(mesh_obj)
    for mod in list(mesh_obj.modifiers):
        if mod.type == "ARMATURE":
            bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.data.objects.remove(valve_arm, do_unlink=True)

    # Gentle upper-spine Y alignment so Armored Jedi's neck/shoulders sit dead-center on Order66Rig Neck/Head
    # (ValveBiped head sits ~2.5cm further forward in -Y than Mixamo Order66Rig HEAD_PIVOT_BLENDER.y=+0.05095)
    dy_neck = HEAD_PIVOT_BLENDER.y - valve_head_w.y
    if abs(dy_neck) > 0.002:
        for v in mesh_obj.data.vertices:
            v.co.y += dy_neck * smoothstep(1.00, 1.54, v.co.z)
        mesh_obj.data.update()

    # Re-ground boot soles flush at Z = 0.000
    min_z_all = min(v.co.z for v in mesh_obj.data.vertices)
    if abs(min_z_all) > 1e-5:
        for v in mesh_obj.data.vertices:
            v.co.z -= min_z_all
        mesh_obj.data.update()

    # 4. Separate `helmet` material polygons cleanly into standalone Helmet object
    helmet_mat_idx = next((i for i, m in enumerate(mesh_obj.data.materials) if m and m.name == "helmet"), None)
    if helmet_mat_idx is None:
        raise RuntimeError("Material 'helmet' not found on lukir mesh")

    # Duplicate object cleanly -> delete non-helmet from helmet_obj, delete helmet from body_obj
    body_obj = mesh_obj
    body_obj.name = "Jedi_Armored_Body"

    helmet_mesh_copy = body_obj.data.copy()
    helmet_mesh_copy.name = "Jedi_Armored_Helmet_Mesh"
    helmet_obj = bpy.data.objects.new("Jedi_Armored_Helmet", helmet_mesh_copy)
    bpy.context.scene.collection.objects.link(helmet_obj)

    # Prune body_obj: remove helmet polygons AND trim protruding upper balaclava cloth lip above collar Z > 1.552m
    bm_b = bmesh.new()
    bm_b.from_mesh(body_obj.data)
    bm_b.faces.ensure_lookup_table()
    bm_b.verts.ensure_lookup_table()
    helm_faces_b = [f for f in bm_b.faces if f.material_index == helmet_mat_idx]
    bmesh.ops.delete(bm_b, geom=helm_faces_b, context="FACES")

    # Trim high cloth neck gaiter (body material index 2) cleanly at collar rim so Obi-Wan/Anakin/Mace never clip!
    body_mat_idx = next((i for i, m in enumerate(body_obj.data.materials) if m and m.name == "body"), 2)
    bm_b.verts.ensure_lookup_table()
    bm_b.faces.ensure_lookup_table()
    # Keep shoulders/pauldrons (|x| > 0.11) 100% untouched; only trim central cloth neck tube rising above Z=1.552
    body_only_verts = set()
    for f in bm_b.faces:
        if f.material_index == body_mat_idx:
            for v in f.verts:
                body_only_verts.add(v)
    trim_verts = [
        v for v in body_only_verts
        if abs(v.co.x) < 0.105 and v.co.z > (1.548 + 0.010 * smoothstep(-0.02, 0.08, v.co.y))
    ]
    if trim_verts:
        bmesh.ops.delete(bm_b, geom=trim_verts, context="VERTS")

    # Gently tuck upper neck collar rim vertices inward slightly if they flare past r > 0.060 near Z=1.53..1.56
    bm_b.verts.ensure_lookup_table()
    for v in bm_b.verts:
        if v.co.z > 1.50 and abs(v.co.x) < 0.095:
            t_col = smoothstep(1.50, 1.55, v.co.z)
            v.co.x *= (1.0 - 0.05 * t_col)

    bm_b.to_mesh(body_obj.data)
    bm_b.free()
    body_obj.data.update()

    # Remove unused helmet material slot from body_obj
    select_only(body_obj)
    for idx in reversed(range(len(body_obj.data.materials))):
        mat = body_obj.data.materials[idx]
        if mat and mat.name == "helmet":
            body_obj.active_material_index = idx
            bpy.ops.object.material_slot_remove()

    # Prune helmet_obj: keep ONLY helmet polygons
    bm_h = bmesh.new()
    bm_h.from_mesh(helmet_obj.data)
    bm_h.faces.ensure_lookup_table()
    non_helm_faces = [f for f in bm_h.faces if f.material_index != helmet_mat_idx]
    bmesh.ops.delete(bm_h, geom=non_helm_faces, context="FACES")
    bm_h.to_mesh(helmet_obj.data)
    bm_h.free()
    helmet_obj.data.update()
    helmet_obj.vertex_groups.clear()

    select_only(helmet_obj)
    for idx in reversed(range(len(helmet_obj.data.materials))):
        mat = helmet_obj.data.materials[idx]
        if not mat or mat.name != "helmet":
            helmet_obj.active_material_index = idx
            bpy.ops.object.material_slot_remove()

    # 5. Build and assign film-reference PBR materials (reconstructed OpenGL normal maps, no bogus emission!)
    pbr_mats = build_armored_jedi_materials()
    for idx, mat in enumerate(body_obj.data.materials):
        if mat and mat.name == "gears":
            body_obj.data.materials[idx] = pbr_mats["gears"]
        elif mat and mat.name == "body":
            body_obj.data.materials[idx] = pbr_mats["body"]
    helmet_obj.data.materials.clear()
    helmet_obj.data.materials.append(pbr_mats["helmet"])

    set_smooth_shading(body_obj)
    set_smooth_shading(helmet_obj)

    # 6. Add dark inner neck collar liner to body_obj so human heads & helmet never show hollow neck holes
    body_liner = create_neck_liner_mesh(
        "Jedi_Armored_Neck_Liner",
        pbr_mats["neck_seal"],
        z_bot=1.42,
        z_top=1.548,
        rx_bot=0.072,
        ry_bot=0.066,
        rx_top=0.055,
        ry_top=0.056,
        cy_bot=0.048,
        cy_top=0.052,
        skin_to_rig=True,
    )

    # 7. Remap ValveBiped weights -> Order66Rig, enhance kama with RobeFront/Back, bind to canonical 69-bone rig
    _remap_and_enhance_armored_weights(body_obj, rig)
    for mobj in (body_obj, body_liner):
        mobj.parent = rig
        mod = mobj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = rig
        mod.use_vertex_groups = True

    # Verify body bounds & export jedi_body_armored.glb
    b_mn, b_mx = world_bbox_of_meshes([body_obj, body_liner])
    print(
        f"[ARMORED BODY] World bbox: X=[{b_mn.x:+.4f},{b_mx.x:+.4f}] "
        f"Y=[{b_mn.y:+.4f},{b_mx.y:+.4f}] Z=[{b_mn.z:+.4f},{b_mx.z:+.4f}]"
    )
    body_out = OUT_CHAR_DIR / "jedi_body_armored.glb"
    body_stats = export_glb(body_out, [rig, body_obj, body_liner], include_skins=True)
    if body_stats["size_mb"] > MAX_BODY_MB:
        raise RuntimeError(f"jedi_body_armored.glb exceeds {MAX_BODY_MB} MB budget: {body_stats['size_mb']} MB")
    body_stats["z_min"] = round(b_mn.z, 4)
    body_stats["z_max"] = round(b_mx.z, 4)

    # 8. Center & align Helmet cleanly to HEAD_PIVOT_BLENDER = (-0.00043, 0.05095, 1.57852), facing -Y
    # Measure helmet bounds in world space before shifting into head_pivot local space
    h_mn_w, h_mx_w = world_bbox_of_meshes([helmet_obj])
    h_cx = 0.5 * (h_mn_w.x + h_mx_w.x)
    # Shift helmet vertices into exact head_pivot origin space (0, 0, 0) == HEAD_PIVOT_BLENDER
    # Target local Z top = +0.228m (matching Obi-Wan +0.234m while seating chin naturally down onto collars)
    cur_local_top_z = h_mx_w.z - HEAD_PIVOT_BLENDER.z
    dz_fine = 0.228 - cur_local_top_z
    # Fine-tune Y so helmet center sits right around local Y = -0.004 (matching head_human_male_a Y=[-0.103,+0.105])
    cur_local_cy = 0.5 * (h_mn_w.y + h_mx_w.y) - HEAD_PIVOT_BLENDER.y
    dy_fine = -0.004 - cur_local_cy
    for v in helmet_obj.data.vertices:
        v.co = Vector((
            v.co.x - h_cx,
            v.co.y - HEAD_PIVOT_BLENDER.y + dy_fine,
            v.co.z - HEAD_PIVOT_BLENDER.z + dz_fine,
        ))
    helmet_obj.data.update()

    # Add a solid closed dark tactical undersuit neck seal (local Z = -0.118..+0.024)
    # matching head_human_male_a's neck depth (-0.122) so jedi_body_male.glb has ZERO chin/collar gap!
    helm_seal = create_neck_liner_mesh(
        "Jedi_Armored_Helmet_NeckSeal",
        pbr_mats["neck_seal"],
        z_bot=-0.118,
        z_top=0.024,
        rx_bot=0.060,
        ry_bot=0.060,
        rx_top=0.054,
        ry_top=0.056,
        cy_bot=0.008,
        cy_top=0.004,
        skin_to_rig=False,
    )

    h_mn_l, h_mx_l = world_bbox_of_meshes([helmet_obj, helm_seal])
    print(
        f"[ARMORED HELMET] Local head-pivot bbox: X=[{h_mn_l.x:+.4f},{h_mx_l.x:+.4f}] "
        f"Y=[{h_mn_l.y:+.4f},{h_mx_l.y:+.4f}] Z=[{h_mn_l.z:+.4f},{h_mx_l.z:+.4f}]"
    )
    helmet_out = OUT_HEADS_DIR / "head_jedi_armored_helmet.glb"
    helmet_stats = export_glb(helmet_out, [helmet_obj, helm_seal], include_skins=False)
    if helmet_stats["size_mb"] > MAX_HEAD_MB:
        raise RuntimeError(f"head_jedi_armored_helmet.glb exceeds {MAX_HEAD_MB} MB budget: {helmet_stats['size_mb']} MB")

    # Verify hood_up compatibility geometrically against jedi_hood_up.glb
    hood_ok = _check_helmet_hood_up_compatibility(helmet_out)
    helmet_stats["hood_up_compatible"] = hood_ok
    helmet_stats["local_bbox"] = [
        [round(h_mn_l.x, 4), round(h_mn_l.y, 4), round(h_mn_l.z, 4)],
        [round(h_mx_l.x, 4), round(h_mx_l.y, 4), round(h_mx_l.z, 4)],
    ]

    return {"body": body_stats, "helmet": helmet_stats}


# ==============================================================================
# PART 2: JEDI SENTINEL BODY (star-wars-jedi-sentinel.zip / revanite.obj)
# ==============================================================================


def _assign_sentinel_materials(objs: list[bpy.types.Object], mats: dict[str, bpy.types.Material]) -> None:
    """Replace flat solid-color OBJ materials with film-reference multi-layer PBR materials."""
    # Map each source material slot on right-character Sentinel objects cleanly by role
    slot_map = {
        # Playerjeditempleout.005 (main body)
        "ma_playerJediTemple-materialShader1.004": "tunic_wool",    # Deep Temple burgundy tunic & front tabard
        "ma_playerJediTemple-materialShader2.002": "antique_gold",  # Brushed antique bronze-gold armor trim & bands
        "ma_playerJediTemple-materialShader4.002": "dark_leather",  # Forearm vambraces & glove backplates
        "ma_playerJediTemple-materialShader7.002": "dark_leather",  # Right wrist gauntlet cuff
        "Matériau.114": "trousers",                                 # Dark walnut woven trousers
        "Matériau.115": "dark_leather",                             # Tall combat boots
        "Matériau.116": "dark_leather",                             # Bicep & arm tactical leather straps
        "Matériau.117": "coat_wool",                                # Upper sleeve / shoulder undershell
        "Matériau.118": "dark_leather",                             # Full-finger dark leather combat gloves (matches all heads!)
        "Matériau.119": "coat_wool",                                # Long split dark charcoal woven wool Sentinel coat
        # Playerjeditempleout.006 (front tabard flap)
        "ma_playerJediTemple-materialShader1.005": "tunic_wool",
        "Matériau.120": "antique_gold",
        # Folded hood-down
        "24_+part1-hooddown.part1-hooddown_0_0_0.003": "tunic_wool",
        # Leather utility belt pouches
        "Matériau.106": "pouch_leather",   # WraithMesh18.003 main rear saddle leather pouch
        "Matériau.107": "gunmetal",        # Pouch metallic clasp/hardware
        "Matériau.108": "dark_leather",    # Pouch straps
        "Matériau.135": "pouch_leather",   # EnoCordova side leather pouch
        "Matériau.136": "gunmetal",        # EnoCordova pouch buckle
        # Belt survival capsules (0005_EN0007_01.011..015)
        "Matériau.148": "antique_gold",
        "Matériau.149": "gunmetal",
        "Matériau.150": "antique_gold",
        "Matériau.151": "gunmetal",
        "Matériau.152": "gunmetal",
        "Matériau.153": "antique_gold",
        "Matériau.154": "antique_gold",
        "Matériau.155": "gunmetal",
        "Matériau.156": "antique_gold",
        "Matériau.157": "gunmetal",
        # Belt metallic clips (Kanan)
        "Matériau.113": "gunmetal",
        "SRS_PC_CHR_KJA_REB_B.003": "gunmetal",
    }

    for obj in objs:
        me = obj.data
        for idx, mat in enumerate(me.materials):
            if mat is None:
                continue
            key = slot_map.get(mat.name)
            if key is None:
                # Fallback based on object name if Blender added a numeric suffix
                if "hooddown" in obj.name:
                    key = "tunic_wool"
                elif "0005_EN0007" in obj.name or "Kanan" in obj.name:
                    key = "gunmetal"
                elif "WraithMesh" in obj.name or "EnoCordova" in obj.name:
                    key = "pouch_leather"
                else:
                    key = "coat_wool"
            me.materials[idx] = mats[key]


def _warp_sentinel_meshes_to_rig(objs: list[bpy.types.Object], cx: float, min_z: float, scale: float) -> None:
    """Scale, center, and smoothly align Sentinel geometry directly onto canonical Order66Rig bones."""
    # Canonical joint pivots
    sh_l = Vector((0.165, 0.064, 1.456))
    sh_r = Vector((-0.165, 0.064, 1.456))
    hip_l = Vector((0.074, -0.011, 0.972))
    hip_r = Vector((-0.074, 0.018, 0.972))

    # Sentinel arms hang at ~50 deg below horizontal vs Order66Rig ~35.5 deg (+15.5 deg lift around shoulder!)
    # Plus slight +4 deg back-sweep along Z so forearms/hands sit right on Order66Rig Left/RightHand
    rot_arm_l = Matrix.Rotation(math.radians(2.5), 3, "Z") @ Matrix.Rotation(math.radians(-15.5), 3, "Y")
    rot_arm_r = Matrix.Rotation(math.radians(-2.5), 3, "Z") @ Matrix.Rotation(math.radians(15.5), 3, "Y")

    # Gentle leg stance match: Sentinel ankles sit at X=±0.168, Y=0.056 vs Order66Rig X=±0.196, Y=0.087 (~2.2 deg outward + back)
    rot_leg_l = Matrix.Rotation(math.radians(1.8), 3, "X") @ Matrix.Rotation(math.radians(-2.0), 3, "Y")
    rot_leg_r = Matrix.Rotation(math.radians(1.8), 3, "X") @ Matrix.Rotation(math.radians(2.0), 3, "Y")

    for obj in objs:
        select_only(obj)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        me = obj.data
        is_main = obj.name == "Playerjeditempleout.005"

        # Precompute material membership per vertex on main body so coat/skirt doesn't deform like tight legs
        leg_verts = set()
        if is_main:
            # Boots (mat 5), Trousers (mat 4), Gold shin bands on boots (mat 1 below Z_raw < 0.25)
            for poly in me.polygons:
                if poly.material_index in (4, 5):
                    leg_verts.update(poly.vertices)
                elif poly.material_index == 1:
                    # Gold shin bands live on the boots (low Z & narrow X around calves)
                    avg_z = sum(me.vertices[vi].co.z for vi in poly.vertices) / len(poly.vertices)
                    avg_x = sum(me.vertices[vi].co.x for vi in poly.vertices) / len(poly.vertices)
                    if avg_z < 0.26 and 0.04 < abs(avg_x - cx) < 0.14:
                        leg_verts.update(poly.vertices)

        for v in me.vertices:
            p = Vector((
                (v.co.x - cx) * scale,
                v.co.y * scale,
                (v.co.z - min_z) * scale,
            ))

            # 1. Spine/Neck Y alignment so neck & shoulders center cleanly on Order66Rig Neck/Head (Y=+0.051..+0.064)
            p.y += 0.040 * smoothstep(0.95, 1.50, p.z)

            # 2. Lift arms +15.5 deg around shoulder pivots to align elbows, wrists & hands with Order66Rig
            if is_main and abs(p.x) > 0.155 and p.z > 0.78:
                # Ensure skirt vertices below waist aren't caught (arms start above waist & outside torso)
                z_arm_floor = 1.15 - 0.85 * max(0.0, abs(p.x) - 0.16)
                if p.z > z_arm_floor - 0.12:
                    w_arm = smoothstep(0.158, 0.245, abs(p.x)) * smoothstep(z_arm_floor - 0.12, z_arm_floor + 0.04, p.z)
                    if w_arm > 0.0:
                        if p.x >= 0.0:
                            p_rot = sh_l + (rot_arm_l @ (p - sh_l))
                        else:
                            p_rot = sh_r + (rot_arm_r @ (p - sh_r))
                        p = p.lerp(p_rot, w_arm)

            # 3. Align boots & trousers gently to Order66Rig leg stance (while expanding lower coat slightly to clear boots!)
            if is_main and v.index in leg_verts and p.z < 0.96:
                w_leg = smoothstep(0.96, 0.65, p.z)
                if p.x >= 0.0:
                    p_leg = hip_l + (rot_leg_l @ (p - hip_l))
                else:
                    p_leg = hip_r + (rot_leg_r @ (p - hip_r))
                p = p.lerp(p_leg, w_leg)
            elif is_main and p.z < 0.85 and v.index not in leg_verts:
                # Gently widen outer Sentinel coat hem by ~2.5cm to maintain generous clearance over aligned boots
                w_hem = smoothstep(0.85, 0.25, p.z)
                p.x *= (1.0 + 0.065 * w_hem)
                p.y += 0.015 * w_hem

            v.co = p
        me.update()

    # Trim any jagged top collar tip spikes above Z = 1.562m on Playerjeditempleout.005
    main_obj = next((o for o in objs if o.name == "Playerjeditempleout.005"), None)
    if main_obj is not None:
        bm = bmesh.new()
        bm.from_mesh(main_obj.data)
        bm.verts.ensure_lookup_table()
        # Smoothly clamp central collar spikes above Z=1.556 down to a clean level standing collar rim
        for v in bm.verts:
            if abs(v.co.x) < 0.11 and v.co.z > 1.550:
                v.co.z = 1.550 + min(0.010, (v.co.z - 1.550) * 0.28)
        bm.to_mesh(main_obj.data)
        bm.free()
        main_obj.data.update()

    # Ground boot soles flush and level at Z = 0.000
    min_z_post = min(v.co.z for o in objs for v in o.data.vertices)
    for o in objs:
        for v in o.data.vertices:
            v.co.z -= min_z_post
            if o.name == "Playerjeditempleout.005" and v.co.z < 0.012:
                v.co.z = max(0.0, v.co.z * 0.55)
        o.data.update()


def _skin_weight_sentinel_mesh(obj: bpy.types.Object, rig: bpy.types.Object) -> None:
    """Compute clean, artifact-free normalized skin weights (<= 4 influences) onto 69-bone Order66Rig."""
    obj.vertex_groups.clear()
    vg_map: dict[str, bpy.types.VertexGroup] = {}

    def add_weights(v_idx: int, weights: dict[str, float]) -> None:
        items = [(k, w) for k, w in weights.items() if w > 1e-4]
        if not items:
            items = [("Spine", 1.0)]
        items.sort(key=lambda kv: kv[1], reverse=True)
        items = items[:4]
        tot = sum(w for _, w in items)
        for bname, w in items:
            if bname not in vg_map:
                vg_map[bname] = obj.vertex_groups.new(name=bname)
            vg_map[bname].add([v_idx], w / tot, "REPLACE")

    bone_segs: dict[str, tuple[Vector, Vector]] = {}
    for b in rig.data.bones:
        bone_segs[b.name] = (rig.matrix_world @ b.head_local, rig.matrix_world @ b.tail_local)

    def chain_weights(p: Vector, bone_names: list[str], sigma: float = 0.085) -> dict[str, float]:
        out = {}
        inv_2s2 = 1.0 / (2.0 * sigma * sigma)
        for bn in bone_names:
            d, _ = point_to_segment_dist(p, bone_segs[bn][0], bone_segs[bn][1])
            out[bn] = math.exp(-d * d * inv_2s2) + 1e-5
        return out

    name = obj.name
    spine_chain = ["Hips", "Spine", "Spine1", "Spine2", "Neck"]
    l_arm_chain = ["LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand"]
    r_arm_chain = ["RightShoulder", "RightArm", "RightForeArm", "RightHand"]
    l_leg_chain = ["LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase"]
    r_leg_chain = ["RightUpLeg", "RightLeg", "RightFoot", "RightToeBase"]
    l_fingers = [
        f"LeftHand{f}{k}"
        for f in ("Thumb", "Index", "Middle", "Ring", "Pinky")
        for k in (1, 2, 3)
    ]
    r_fingers = [
        f"RightHand{f}{k}"
        for f in ("Thumb", "Index", "Middle", "Ring", "Pinky")
        for k in (1, 2, 3)
    ]

    # Rigid waist accessories: belt pouches, capsules, clips -> never stretch!
    if any(tok in name for tok in ("WraithMesh", "EnoCordova", "0005_EN0007", "Kanan")):
        for v in obj.data.vertices:
            w_sp = smoothstep(1.04, 1.16, v.co.z)
            add_weights(v.index, {"Hips": 0.78 - 0.45 * w_sp, "Spine": 0.22 + 0.45 * w_sp})
        return

    # Folded hood-down on upper back/shoulders
    if "hooddown" in name:
        for v in obj.data.vertices:
            w_nk = smoothstep(1.48, 1.56, v.co.z)
            add_weights(v.index, {"Spine2": 1.0 - 0.35 * w_nk, "Neck": 0.35 * w_nk})
        return

    # Front tabard flap (Playerjeditempleout.006)
    if name == "Playerjeditempleout.006":
        for v in obj.data.vertices:
            p = v.co
            w_sk = smoothstep(1.04, 0.80, p.z)
            t_lr = smoothstep(-0.06, 0.06, p.x)
            comb = {
                "Hips": (1.0 - w_sk) * 0.72 + w_sk * 0.15,
                "Spine": (1.0 - w_sk) * 0.28,
                "RobeFrontL": w_sk * 0.55 * t_lr,
                "RobeFrontR": w_sk * 0.55 * (1.0 - t_lr),
                "LeftUpLeg": w_sk * 0.30 * t_lr,
                "RightUpLeg": w_sk * 0.30 * (1.0 - t_lr),
            }
            add_weights(v.index, comb)
        return

    # Main Sentinel body (Playerjeditempleout.005): segment cleanly by material & anatomy!
    me = obj.data
    mat_by_vert: dict[int, set[str]] = {v.index: set() for v in me.vertices}
    for poly in me.polygons:
        mname = me.materials[poly.material_index].name if poly.material_index < len(me.materials) and me.materials[poly.material_index] else ""
        for vi in poly.vertices:
            mat_by_vert[vi].add(mname)

    # Identify boot/trouser vertices vs outer coat vertices below waist
    leg_mat_vids = set()
    for poly in me.polygons:
        mi = poly.material_index
        if mi in (4, 5):  # trousers & boots
            leg_mat_vids.update(poly.vertices)
        elif mi == 1:  # gold shin bands on boots
            avg_z = sum(me.vertices[vi].co.z for vi in poly.vertices) / len(poly.vertices)
            avg_x = sum(me.vertices[vi].co.x for vi in poly.vertices) / len(poly.vertices)
            if avg_z < 0.55 and 0.05 < abs(avg_x) < 0.25:
                # Check radial proximity to calf bone vs outer coat skirt
                avg_p = sum((me.vertices[vi].co for vi in poly.vertices), Vector((0, 0, 0))) / len(poly.vertices)
                seg = bone_segs["LeftLeg"] if avg_x >= 0 else bone_segs["RightLeg"]
                d_calf, _ = point_to_segment_dist(avg_p, seg[0], seg[1])
                if d_calf < 0.105:
                    leg_mat_vids.update(poly.vertices)

    # Identify finger glove vertices (original material index 8 = Matériau.118)
    finger_vids = set()
    for poly in me.polygons:
        if poly.material_index == 8:
            finger_vids.update(poly.vertices)

    for v in me.vertices:
        p = v.co
        # 1. Fingers (articulated 5-finger combat gloves)
        if v.index in finger_vids:
            side = "Left" if p.x >= 0.0 else "Right"
            hand_head = bone_segs[f"{side}Hand"][0]
            f_chain = l_fingers if side == "Left" else r_fingers
            # Blend palm-adjacent vertices smoothly with Hand
            fw = chain_weights(p, [f"{side}Hand"] + f_chain, sigma=0.022)
            add_weights(v.index, fw)
            continue

        # 2. Arms, shoulders, vambraces, gauntlets (outside torso & above waist)
        if abs(p.x) > 0.165 and p.z > 0.92:
            arm_c = l_arm_chain if p.x >= 0.0 else r_arm_chain
            w_arm = smoothstep(0.165, 0.245, abs(p.x))
            aw = chain_weights(p, arm_c, sigma=0.072)
            sw = chain_weights(p, ["Spine1", "Spine2", arm_c[0]], sigma=0.095)
            comb = {}
            for k, val in aw.items():
                comb[k] = comb.get(k, 0.0) + val * w_arm
            for k, val in sw.items():
                comb[k] = comb.get(k, 0.0) + val * (1.0 - w_arm)
            add_weights(v.index, comb)
            continue

        # 3. Boots & Trousers (fitted legs)
        if v.index in leg_mat_vids and p.z < 1.05:
            if p.z > 0.90:
                w_hip = smoothstep(0.90, 1.06, p.z)
                leg_w = chain_weights(p, l_leg_chain[:2] if p.x >= 0.0 else r_leg_chain[:2], sigma=0.085)
                comb = {k: val * (1.0 - w_hip) for k, val in leg_w.items()}
                comb["Hips"] = comb.get("Hips", 0.0) + w_hip * 0.78
                comb["Spine"] = w_hip * 0.22 * smoothstep(1.00, 1.12, p.z)
                add_weights(v.index, comb)
            else:
                chain = l_leg_chain if p.x >= 0.0 else r_leg_chain
                add_weights(v.index, chain_weights(p, chain, sigma=0.072))
            continue

        # 4. Long Split Sentinel Coat & Lower Skirt (below waist Z < 1.02) -> RobeFrontL/R + RobeBackL/R + UpLegs!
        if p.z < 1.02:
            w_low = smoothstep(1.03, 0.74, p.z)
            t_lr = smoothstep(-0.07, 0.07, p.x)
            t_fb = smoothstep(-0.05, 0.07, p.y)
            w_fl = t_lr * (1.0 - t_fb)
            w_fr = (1.0 - t_lr) * (1.0 - t_fb)
            w_bl = t_lr * t_fb
            w_br = (1.0 - t_lr) * t_fb
            comb = {
                "Hips": (1.0 - w_low) * 0.68 + w_low * 0.08,
                "Spine": (1.0 - w_low) * 0.32,
                "RobeFrontL": w_low * 0.56 * w_fl,
                "RobeFrontR": w_low * 0.56 * w_fr,
                "RobeBackL": w_low * 0.56 * w_bl,
                "RobeBackR": w_low * 0.56 * w_br,
                "LeftUpLeg": w_low * 0.36 * t_lr,
                "RightUpLeg": w_low * 0.36 * (1.0 - t_lr),
            }
            add_weights(v.index, comb)
            continue

        # 5. Upper torso, cuirass, chest armor & standing collar
        add_weights(v.index, chain_weights(p, spine_chain, sigma=0.092))

    select_only(obj)
    bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)


def build_sentinel_jedi() -> dict:
    """Build assets/characters/jedi_body_sentinel.glb conformed onto exact 69-bone Order66Rig."""
    print("\n" + "=" * 74)
    print("[SENTINEL JEDI] Building jedi_body_sentinel.glb (AAA Body; skipping open-face helm/head)")
    print("=" * 74)
    reset_scene()
    rig = append_canonical_rig()

    bpy.ops.wm.obj_import(filepath=str(REVANITE_OBJ))
    bpy.context.view_layer.update()

    # Measure reference head height & torso center from right character before stripping head & sabers
    main_body = bpy.data.objects.get("Playerjeditempleout.005")
    ref_head = bpy.data.objects.get("24_eyes_0.1_0_0.003")
    if main_body is None or ref_head is None:
        raise RuntimeError(f"Expected right-character objects not found in {REVANITE_OBJ}")

    b_pts = [main_body.matrix_world @ v.co for v in main_body.data.vertices]
    torso = [p for p in b_pts if 0.65 < p.z < 0.85 and abs(p.x - 0.70) < 0.15]
    cx = 0.5 * (min(p.x for p in torso) + max(p.x for p in torso))
    min_z = min(p.z for p in b_pts)
    head_max_z = max((ref_head.matrix_world @ v.co).z for v in ref_head.data.vertices)
    scale = TARGET_HEIGHT / (head_max_z - min_z)
    print(f"[SENTINEL] Right-char landmarks: cx={cx:.4f}, min_z={min_z:.4f}, ref_head_top={head_max_z:.4f}, scale={scale:.4f}")

    # Strip left character, baked lightsabers/blades/handles, broken head/face, open-face helm, stray plane
    kept_objs: list[bpy.types.Object] = []
    for obj in list(bpy.data.objects):
        if obj == rig:
            continue
        if obj.type == "MESH" and obj.name in SENTINEL_KEEP_OBJECTS:
            kept_objs.append(obj)
        else:
            bpy.data.objects.remove(obj, do_unlink=True)

    # Smoothly align geometry to canonical Order66Rig proportions & pose
    _warp_sentinel_meshes_to_rig(kept_objs, cx, min_z, scale)

    # Upgrade all flat OBJ materials to multi-layer film-reference PBR textures
    pbr_mats = build_sentinel_pbr_materials()
    _assign_sentinel_materials(kept_objs, pbr_mats)

    for obj in kept_objs:
        set_smooth_shading(obj)
        # Ensure clean single UV layer named UVMap and tile 2.2x for crisp 512px seamless micro-weave/grain
        if not obj.data.uv_layers:
            uv_layer = obj.data.uv_layers.new(name="UVMap")
            for poly in obj.data.polygons:
                for li in poly.loop_indices:
                    co = obj.data.vertices[obj.data.loops[li].vertex_index].co
                    uv_layer.data[li].uv = (co.x * 3.0, co.z * 3.0)
        else:
            uv_layer = obj.data.uv_layers.active
            uv_layer.name = "UVMap"
            tile = 2.4 if "Playerjeditempleout" in obj.name else 1.5
            for d in uv_layer.data:
                d.uv = (d.uv.x * tile, d.uv.y * tile)

    # Add dark woven inner neck collar liner so swapped heads seat seamlessly with zero neck gaps
    neck_liner = create_neck_liner_mesh(
        "Jedi_Sentinel_Neck_Liner",
        pbr_mats["coat_wool"],
        z_bot=1.42,
        z_top=1.548,
        rx_bot=0.072,
        ry_bot=0.066,
        rx_top=0.055,
        ry_top=0.056,
        cy_bot=0.048,
        cy_top=0.052,
        skin_to_rig=True,
    )

    # Skin-weight every piece cleanly onto 69-bone Order66Rig
    for obj in kept_objs:
        _skin_weight_sentinel_mesh(obj, rig)

    all_meshes = kept_objs + [neck_liner]
    for obj in all_meshes:
        obj.parent = rig
        mod = obj.modifiers.new(name="Armature", type="ARMATURE")
        mod.object = rig
        mod.use_vertex_groups = True

    mn, mx = world_bbox_of_meshes(all_meshes)
    print(
        f"[SENTINEL BODY] World bbox: X=[{mn.x:+.4f},{mx.x:+.4f}] "
        f"Y=[{mn.y:+.4f},{mx.y:+.4f}] Z=[{mn.z:+.4f},{mx.z:+.4f}]"
    )
    out_path = OUT_CHAR_DIR / "jedi_body_sentinel.glb"
    stats = export_glb(out_path, [rig] + all_meshes, include_skins=True)
    if stats["size_mb"] > MAX_BODY_MB:
        raise RuntimeError(f"jedi_body_sentinel.glb exceeds {MAX_BODY_MB} MB budget: {stats['size_mb']} MB")
    stats["z_min"] = round(mn.z, 4)
    stats["z_max"] = round(mx.z, 4)
    return stats


# ==============================================================================
# PART 3: HEADS MANIFEST UPDATE (PRESERVING EXISTING 3 CURATED HEADS!)
# ==============================================================================


def update_heads_manifest(helmet_stats: dict) -> dict:
    """Append/update ONLY jedi_armored_helmet in heads_manifest.json while preserving existing 3 heads untouched."""
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    heads = list(manifest.get("heads", []))

    # Verify existing 3 curated heads are present and untouched
    preserved_ids = {"human_male_a", "human_male_b", "human_male_c"}
    existing_ids = {h["id"] for h in heads}
    missing = preserved_ids - existing_ids
    if missing:
        raise RuntimeError(f"Expected curated heads missing from {MANIFEST_PATH}: {sorted(missing)}")

    new_entry = {
        "id": "jedi_armored_helmet",
        "name": "Armored Jedi Helmet",
        "species": "helmet",
        "gender": "unisex",
        "glb_path": "res://assets/characters/jedi_heads/head_jedi_armored_helmet.glb",
        "path": "res://assets/characters/jedi_heads/head_jedi_armored_helmet.glb",
        "origin": "head_pivot",
        "mount_offset_godot": [0.0, 0.0, 0.0],
        "hood_up_compatible": bool(helmet_stats["hood_up_compatible"]),
        "hood_compatible": bool(helmet_stats["hood_up_compatible"]),
        "size_mb": helmet_stats["size_mb"],
        "tris": helmet_stats["tris"],
        "verts": helmet_stats["verts"],
    }

    # Replace in-place if re-running script, otherwise append cleanly after the 3 curated heads
    replaced = False
    for idx, entry in enumerate(heads):
        if entry.get("id") == "jedi_armored_helmet":
            heads[idx] = new_entry
            replaced = True
            break
    if not replaced:
        heads.append(new_entry)

    manifest["heads"] = heads
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[MANIFEST] Updated {MANIFEST_PATH}: {[h['id'] for h in heads]}")
    return manifest


# ==============================================================================
# PART 4: MULTI-ANGLE STUDIO VERIFICATION SHEET (_renders/char_new_jedi_preview.png)
# ==============================================================================


def setup_studio_scene(res_x: int, res_y: int, bg_color=(0.07, 0.08, 0.10, 1.0)) -> bpy.types.Scene:
    """Configure EEVEE studio render lighting & AgX color management."""
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.25

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = bg_color
        bg.inputs[1].default_value = 0.70
    return scene


def add_studio_lights(target: Vector, scale: float = 1.0) -> None:
    """Add 3-point warm key + cool fill + rim + low bounce studio lights aimed at target."""
    lights = [
        ("KeyLight", (2.2 * scale, -2.6 * scale, 2.5 * scale), 400.0 * scale * scale, (1.0, 0.95, 0.88), 1.6 * scale),
        ("FillLight", (-2.4 * scale, -1.8 * scale, 1.8 * scale), 170.0 * scale * scale, (0.78, 0.88, 1.0), 2.2 * scale),
        ("RimLight", (0.2 * scale, 2.5 * scale, 2.4 * scale), 280.0 * scale * scale, (0.90, 0.95, 1.0), 1.5 * scale),
        ("BottomFill", (0.0, -1.8 * scale, 0.25 * scale), 55.0 * scale * scale, (0.85, 0.88, 0.95), 1.8 * scale),
    ]
    for name, offset, energy, color, size in lights:
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.color = color
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = target + Vector(offset)
        lobj.rotation_euler = (target - lobj.location).to_track_quat("-Z", "Y").to_euler()


def add_studio_floor(z: float = 0.0, size: float = 12.0) -> None:
    """Add dark matte-satin studio cyclorama floor flush at Z=0."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, z))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    mat = bpy.data.materials.new("StudioFloorMat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.06, 0.065, 0.08, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.44
    floor.data.materials.append(mat)


def render_camera(loc: Vector, target: Vector, lens: float, out_path: Path) -> Image.Image:
    """Aim studio camera at target, render PNG, and return RGB PIL Image."""
    scene = bpy.context.scene
    cam = bpy.data.objects.get("StudioCam")
    if cam is None:
        cam_data = bpy.data.cameras.new("StudioCam")
        cam = bpy.data.objects.new("StudioCam", cam_data)
        scene.collection.objects.link(cam)
    cam.data.lens = lens
    cam.data.clip_start = 0.02
    cam.location = loc
    cam.rotation_euler = (target - loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    scene.render.filepath = str(out_path)
    bpy.ops.render.render(write_still=True)
    return Image.open(out_path).convert("RGB")


def _import_body_and_mount_head(
    body_glb: Path,
    head_glb: Path | None = None,
    hood_glb: Path | None = None,
    clip_name: str | None = None,
    clip_frame: int = 1,
) -> bpy.types.Object:
    """Re-import an exported body GLB, optionally mount a head & hood onto its Head bone, and apply a 60 FPS pose."""
    reset_scene()
    bpy.context.scene.render.fps = 60

    bpy.ops.import_scene.gltf(filepath=str(body_glb))
    bpy.context.view_layer.update()

    # Clean glTF bone-shape helper Icosphere
    for o in list(bpy.data.objects):
        if o.type == "MESH" and o.parent is None and o.name.startswith("Icosphere") and len(o.data.materials) == 0:
            bpy.data.objects.remove(o, do_unlink=True)

    rig = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if rig is None:
        raise RuntimeError(f"No armature in {body_glb}")

    def mount_attachment(att_path: Path) -> None:
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(att_path))
        new_objs = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
        for obj in new_objs:
            # Parent cleanly to rig's Head bone so attachment follows animations identically to Godot BoneAttachment3D!
            obj.parent = rig
            obj.parent_type = "BONE"
            obj.parent_bone = "Head"
            # In Blender, parenting to a bone places local origin at bone TAIL unless corrected by -bone.length along bone local Y.
            head_bone = rig.data.bones["Head"]
            # Use bone head matrix in armature space directly via matrix_parent_inverse!
            bone_head_mat = rig.matrix_world @ Matrix.Translation(head_bone.head_local)
            # Compute parent bone's current matrix_parent_inverse so object rests at exact HEAD_PIVOT_BLENDER with identity world rot!
            bpy.context.view_layer.update()
            # Simpler & rock-solid: apply world matrix = Translation(HEAD_PIVOT_BLENDER) BEFORE pose via parent_inverse!
            obj.matrix_world = Matrix.Translation(rig.matrix_world @ head_bone.head_local)
            bpy.context.view_layer.update()

    if head_glb is not None:
        mount_attachment(head_glb)
    if hood_glb is not None:
        mount_attachment(hood_glb)

    if clip_name is not None:
        # Import jedi_anim_lib.glb at 60 FPS, grab exact action, remove helper anim armature
        before_objs = set(bpy.data.objects)
        bpy.context.scene.render.fps = 60
        bpy.ops.import_scene.gltf(filepath=str(ANIM_LIB_GLB))
        action = bpy.data.actions.get(clip_name)
        if action is None:
            action = next((a for a in bpy.data.actions if clip_name in a.name), None)
        for o in list(bpy.data.objects):
            if o not in before_objs:
                bpy.data.objects.remove(o, do_unlink=True)
        if action is None:
            raise RuntimeError(f"Animation clip '{clip_name}' not found in {ANIM_LIB_GLB}")

        if rig.animation_data is None:
            rig.animation_data_create()
        rig.animation_data.action = action
        # Blender 5.x slotted action support: ensure compatible slot is active
        if hasattr(rig.animation_data, "action_slot") and hasattr(action, "slots") and len(action.slots) > 0:
            for slot in action.slots:
                try:
                    rig.animation_data.action_slot = slot
                    break
                except Exception:
                    pass
        bpy.context.scene.frame_set(clip_frame)
        bpy.context.view_layer.update()

        # Re-verify posed feet contact for diagnostics
        all_meshes = [o for o in bpy.data.objects if o.type == "MESH"]
        mn_p, mx_p = world_bbox_of_meshes(all_meshes)
        print(f"[POSE CHECK] {body_glb.name} @ {clip_name} f{clip_frame}: Z=[{mn_p.z:+.3f}, {mx_p.z:+.3f}]")

    return rig


def render_new_jedi_preview() -> Path:
    """Render 4x3 multi-angle studio verification sheet from re-imported exported GLBs."""
    print("\n" + "=" * 74)
    print("[RENDER] Rendering _renders/char_new_jedi_preview.png (4x3 verification sheet)")
    print("=" * 74)

    armored_body = OUT_CHAR_DIR / "jedi_body_armored.glb"
    sentinel_body = OUT_CHAR_DIR / "jedi_body_sentinel.glb"
    male_body = OUT_CHAR_DIR / "jedi_body_male.glb"
    hood_up = OUT_CHAR_DIR / "jedi_hood_up.glb"
    helmet_head = OUT_HEADS_DIR / "head_jedi_armored_helmet.glb"
    obi_head = OUT_HEADS_DIR / "head_human_male_a.glb"
    anakin_head = OUT_HEADS_DIR / "head_human_male_b.glb"
    mace_head = OUT_HEADS_DIR / "head_human_male_c.glb"

    W, H = 560, 700
    panels: list[tuple[str, Image.Image]] = []

    # --- ROW 1: Armored Jedi (Front, 3/4, Back, Helmet Close-Up) ---
    _import_body_and_mount_head(armored_body, helmet_head)
    setup_studio_scene(W, H)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
    panels.append((
        "1. Armored Jedi + Helmet — Front (1.82m)",
        render_camera(Vector((0.0, -3.05, 0.96)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p01.png"),
    ))
    panels.append((
        "2. Armored Jedi + Helmet — 3/4 Hero",
        render_camera(Vector((1.70, -2.50, 1.06)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p02.png"),
    ))
    panels.append((
        "3. Armored Jedi + Helmet — Back",
        render_camera(Vector((0.0, 3.05, 0.98)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p03.png"),
    ))
    panels.append((
        "4. Armored Helmet — Close-Up PBR",
        render_camera(Vector((0.26, -0.70, 1.67)), Vector((0.0, 0.03, 1.65)), 70.0, TMP_DIR / "p04.png"),
    ))

    # --- ROW 2: Cross-Fit & Animation Deformation Verification ---
    # 5. Armored Helmet mounted on jedi_body_male.glb (check fit & collar)
    _import_body_and_mount_head(male_body, helmet_head)
    setup_studio_scene(W, H)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 1.35)), scale=0.85)
    panels.append((
        "5. Armored Helmet on jedi_body_male",
        render_camera(Vector((0.55, -1.35, 1.48)), Vector((0.0, 0.03, 1.44)), 56.0, TMP_DIR / "p05.png"),
    ))

    # 6. Armored Helmet + jedi_hood_up.glb on jedi_body_male.glb (hood compatibility visual proof)
    _import_body_and_mount_head(male_body, helmet_head, hood_glb=hood_up)
    setup_studio_scene(W, H)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 1.55)), scale=0.75)
    panels.append((
        "6. Helmet + jedi_hood_up Fit Check",
        render_camera(Vector((0.40, -1.05, 1.64)), Vector((0.0, 0.04, 1.60)), 62.0, TMP_DIR / "p06.png"),
    ))

    # 7. Armored Jedi posed in jedi_idle_ready (60 FPS)
    _import_body_and_mount_head(armored_body, helmet_head, clip_name="jedi_idle_ready", clip_frame=30)
    setup_studio_scene(W, H)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
    panels.append((
        "7. Armored Jedi — jedi_idle_ready (60fps)",
        render_camera(Vector((1.55, -2.55, 1.05)), Vector((0.0, 0.0, 0.90)), 50.0, TMP_DIR / "p07.png"),
    ))

    # 8. Armored Jedi posed in jedi_attack_heavy (60 FPS, mid-strike)
    _import_body_and_mount_head(armored_body, obi_head, clip_name="jedi_attack_heavy", clip_frame=28)
    setup_studio_scene(W, H)
    add_studio_floor(0.0)
    add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
    panels.append((
        "8. Armored + Obi-Wan — jedi_attack_heavy",
        render_camera(Vector((1.75, -2.65, 1.08)), Vector((0.0, 0.0, 0.92)), 48.0, TMP_DIR / "p08.png"),
    ))

    # --- ROW 3: Jedi Sentinel AAA Verification (Front, 3/4, Back, Posed) ---
    if sentinel_body.exists():
        _import_body_and_mount_head(sentinel_body, obi_head)
        setup_studio_scene(W, H)
        add_studio_floor(0.0)
        add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
        panels.append((
            "9. Jedi Sentinel + Obi-Wan — Front",
            render_camera(Vector((0.0, -3.05, 0.96)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p09.png"),
        ))

        _import_body_and_mount_head(sentinel_body, helmet_head)
        setup_studio_scene(W, H)
        add_studio_floor(0.0)
        add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
        panels.append((
            "10. Jedi Sentinel + Helmet — 3/4 Hero",
            render_camera(Vector((1.65, -2.45, 1.06)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p10.png"),
        ))

        _import_body_and_mount_head(sentinel_body, mace_head)
        setup_studio_scene(W, H)
        add_studio_floor(0.0)
        add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
        panels.append((
            "11. Jedi Sentinel + Mace — Back & Pouches",
            render_camera(Vector((0.35, 3.00, 0.98)), Vector((0.0, 0.0, 0.92)), 52.0, TMP_DIR / "p11.png"),
        ))

        _import_body_and_mount_head(sentinel_body, anakin_head, clip_name="jedi_attack_heavy", clip_frame=28)
        setup_studio_scene(W, H)
        add_studio_floor(0.0)
        add_studio_lights(Vector((0.0, 0.0, 0.95)), scale=1.0)
        panels.append((
            "12. Sentinel + Anakin — jedi_attack_heavy",
            render_camera(Vector((1.75, -2.65, 1.08)), Vector((0.0, 0.0, 0.92)), 48.0, TMP_DIR / "p12.png"),
        ))

    # Assemble clean contact sheet
    cols = 4
    rows = (len(panels) + cols - 1) // cols
    pad = 14
    hdr_h = 48
    lbl_h = 34
    w_tot = cols * W + (cols + 1) * pad
    h_tot = hdr_h + rows * (H + lbl_h) + (rows + 1) * pad
    sheet = Image.new("RGB", (w_tot, h_tot), (14, 17, 23))
    draw = ImageDraw.Draw(sheet)
    draw.text(
        (pad + 6, 15),
        "Order 66: Fall of the Temple (v1.1.0) — New Jedi Characters Verification Sheet (Re-Imported Exported GLBs, 69-Bone Order66Rig)",
        fill=(238, 228, 204),
    )

    for idx, (label, img) in enumerate(panels):
        r = idx // cols
        c = idx % cols
        x = pad + c * (W + pad)
        y = hdr_h + pad + r * (H + lbl_h + pad)
        draw.rectangle([x - 1, y - 1, x + W + 1, y + lbl_h + H + 1], outline=(68, 82, 108), width=1)
        draw.rectangle([x, y, x + W, y + lbl_h], fill=(22, 27, 38))
        draw.text((x + 10, y + 10), label, fill=(235, 240, 250))
        sheet.paste(img, (x, y + lbl_h))

    OUT_RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    out_png = OUT_RENDERS_DIR / "char_new_jedi_preview.png"
    sheet.save(out_png)
    print(f"[RENDER] Saved {out_png} ({w_tot}x{h_tot}, {len(panels)} panels)")
    return out_png


# ==============================================================================
# CLI ENTRYPOINT
# ==============================================================================


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        argv = []
    parser = argparse.ArgumentParser(description="Build & verify new Order 66 Jedi characters (v1.1.0)")
    parser.add_argument(
        "--only",
        default="all",
        help="Comma-separated stages: all|armored|sentinel|renders",
    )
    return parser.parse_args(argv)


def main() -> None:
    args = parse_args()
    stages = {tok.strip().lower() for tok in args.only.split(",") if tok.strip()}
    valid = {"all", "armored", "sentinel", "renders"}
    unknown = stages - valid
    if unknown:
        raise SystemExit(f"Unknown --only stage(s): {sorted(unknown)}")
    run_all = "all" in stages

    summary: dict = {}
    try:
        if run_all or "armored" in stages:
            res_arm = build_armored_jedi()
            update_heads_manifest(res_arm["helmet"])
            summary["armored"] = res_arm
        if run_all or "sentinel" in stages:
            res_sen = build_sentinel_jedi()
            summary["sentinel"] = res_sen
            summary["sentinel_mask"] = "SKIPPED (open-face brow crown with hollow cutout; kitbash head has missing textures & hair clipping)"
        if run_all or "renders" in stages:
            preview = render_new_jedi_preview()
            summary["preview"] = str(preview)
    finally:
        shutil.rmtree(TMP_DIR, ignore_errors=True)

    print("\n=== BUILD NEW JEDI SUMMARY ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
