"""Build a film-reference sculpted Ilum Kyber Crystal GLB for the Order 66 Lightsaber Forge.

Produces:
  - assets/weapons/saber_parts/kyber_crystal.glb  (doubly-terminated hexagonal crystal + crystalline side shards)
  - _renders/wpn_kyber_crystal.png                (studio multi-color close-up audit sheet)

Run with Blender 5.3:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python tools/blender/build_kyber_crystal.py
"""

from __future__ import annotations

import math
import os
import random
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

REPO_ROOT = Path(__file__).resolve().parents[2]
OUT_GLB = REPO_ROOT / "assets" / "weapons" / "saber_parts" / "kyber_crystal.glb"
OUT_RENDER = REPO_ROOT / "_renders" / "wpn_kyber_crystal.png"


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _generate_crystal_textures(size: int = 512) -> tuple[bpy.types.Image, bpy.types.Image]:
    """Generate crisp procedural mineral striation normal & roughness maps for realistic faceted quartz."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / float(size)
    # Horizontal natural quartz growth striations + subtle internal crystalline cleavage planes
    striations = (
        np.sin(y * math.tau * 34.0) * 0.35
        + np.sin(y * math.tau * 78.0 + x * 3.1) * 0.22
        + np.sin((x * 11.0 + y * 19.0) * math.tau) * 0.14
        + np.sin((x * 23.0 - y * 29.0) * math.tau) * 0.10
    )
    # Fine mineral micro-grain
    rng = np.random.default_rng(1170)
    grain = rng.normal(0.0, 0.08, (size, size)).astype(np.float32)
    h = striations * 0.65 + grain * 0.35

    # Sobel-style height -> tangent normal map
    dx = np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)
    dy = np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)
    strength = 1.65
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    n_rgba = np.ones((size, size, 4), dtype=np.float32)
    n_rgba[..., 0] = np.clip(nx * inv_len * 0.5 + 0.5, 0.0, 1.0)
    n_rgba[..., 1] = np.clip(ny * inv_len * 0.5 + 0.5, 0.0, 1.0)
    n_rgba[..., 2] = np.clip(nz * inv_len * 0.5 + 0.5, 0.0, 1.0)

    nrm_img = bpy.data.images.new("KyberNormal", width=size, height=size, alpha=False)
    nrm_img.colorspace_settings.name = "Non-Color"
    nrm_img.pixels.foreach_set(n_rgba.ravel())
    nrm_img.pack()

    # Glossy crystal facets (0.09..0.24 roughness) with slightly rougher frosted striation micro-grooves
    rgh_val = np.clip(0.14 + (0.5 - np.clip(striations * 0.5 + 0.5, 0.0, 1.0)) * 0.14 + np.abs(grain) * 0.18, 0.07, 0.34)
    r_rgba = np.ones((size, size, 4), dtype=np.float32)
    r_rgba[..., 0] = rgh_val
    r_rgba[..., 1] = rgh_val
    r_rgba[..., 2] = rgh_val

    rgh_img = bpy.data.images.new("KyberRoughness", width=size, height=size, alpha=False)
    rgh_img.colorspace_settings.name = "Non-Color"
    rgh_img.pixels.foreach_set(r_rgba.ravel())
    rgh_img.pack()

    return nrm_img, rgh_img


def _add_hex_crystal_shard(
    bm: bmesh.types.BMesh,
    length: float,
    radius: float,
    top_tip_h: float,
    bot_tip_h: float,
    sides: int = 6,
    taper: float = 0.88,
    asym_seed: int = 1,
    xform: Matrix = Matrix.Identity(4),
) -> None:
    """Create a naturally asymmetrical doubly-terminated quartz/Kyber crystal prism with beveled ridges."""
    rng = random.Random(asym_seed)
    half_body = max(0.002, (length - top_tip_h - bot_tip_h) * 0.5)

    # Slight organic face-width asymmetry (real Ilum Kyber crystals are never sterile regular prisms!)
    radii_bot = [radius * rng.uniform(0.86, 1.14) for _ in range(sides)]
    radii_mid = [r * rng.uniform(0.95, 1.05) for r in radii_bot]
    radii_top = [r * taper * rng.uniform(0.90, 1.08) for r in radii_bot]
    angles = [
        (math.tau * i / sides) + rng.uniform(-0.07, 0.07)
        for i in range(sides)
    ]

    ring_specs = [
        (-half_body, radii_bot, 0.18),
        (0.0, radii_mid, 0.50),
        (half_body, radii_top, 0.82),
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for z_val, r_list, _v_coord in ring_specs:
        ring_v = []
        for i in range(sides):
            ang = angles[i]
            # Slight micro-twist along height for natural mineral growth
            twist = (z_val / max(length, 1e-4)) * 0.08
            r = r_list[i]
            p = Vector((math.cos(ang + twist) * r, math.sin(ang + twist) * r, z_val))
            ring_v.append(bm.verts.new(xform @ p))
        rings.append(ring_v)

    top_apex = bm.verts.new(xform @ Vector((rng.uniform(-0.0018, 0.0018), rng.uniform(-0.0018, 0.0018), half_body + top_tip_h)))
    bot_apex = bm.verts.new(xform @ Vector((rng.uniform(-0.0018, 0.0018), rng.uniform(-0.0018, 0.0018), -half_body - bot_tip_h)))

    # Side prism faces
    for r_idx in range(len(rings) - 1):
        r0 = rings[r_idx]
        r1 = rings[r_idx + 1]
        for i in range(sides):
            j = (i + 1) % sides
            bm.faces.new((r0[i], r0[j], r1[j], r1[i]))

    # Top and bottom pyramidal terminations
    top_ring = rings[-1]
    bot_ring = rings[0]
    for i in range(sides):
        j = (i + 1) % sides
        bm.faces.new((top_ring[i], top_ring[j], top_apex))
        bm.faces.new((bot_ring[j], bot_ring[i], bot_apex))


def _assign_cylindrical_uvs(bm: bmesh.types.BMesh) -> None:
    uv_layer = bm.loops.layers.uv.verify()
    xs = [v.co.x for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    z_min, z_max = min(zs), max(zs)
    z_span = max(z_max - z_min, 1e-4)
    for face in bm.faces:
        for loop in face.loops:
            co = loop.vert.co
            u = (math.atan2(co.y, co.x) / math.tau) + 0.5
            v = (co.z - z_min) / z_span
            loop[uv_layer].uv = (u, v)


def build_kyber_crystal() -> tuple[bpy.types.Object, bpy.types.Object, bpy.types.Material, bpy.types.Material]:
    nrm_img, rgh_img = _generate_crystal_textures(512)

    # Outer sculpted crystal prism cluster (main central crystal + 2 smaller natural flanking mineral shards)
    bm_outer = bmesh.new()
    # Main hero doubly-terminated hexagonal Ilum Kyber crystal (~9.2 cm tall)
    _add_hex_crystal_shard(
        bm_outer,
        length=0.094,
        radius=0.0175,
        top_tip_h=0.024,
        bot_tip_h=0.019,
        sides=6,
        taper=0.86,
        asym_seed=42,
        xform=Matrix.Identity(4),
    )
    # Flanking secondary crystalline growth shard A (angled out from lower-right shoulder)
    xf_a = (
        Matrix.Translation(Vector((0.0135, 0.004, -0.010)))
        @ Euler((math.radians(8.0), math.radians(17.0), math.radians(24.0))).to_matrix().to_4x4()
    )
    _add_hex_crystal_shard(
        bm_outer,
        length=0.052,
        radius=0.0085,
        top_tip_h=0.014,
        bot_tip_h=0.010,
        sides=6,
        taper=0.82,
        asym_seed=77,
        xform=xf_a,
    )
    # Flanking secondary crystalline growth shard B (smaller opposing growth on lower-left rear)
    xf_b = (
        Matrix.Translation(Vector((-0.0125, -0.0055, -0.014)))
        @ Euler((math.radians(-11.0), math.radians(-19.0), math.radians(-38.0))).to_matrix().to_4x4()
    )
    _add_hex_crystal_shard(
        bm_outer,
        length=0.041,
        radius=0.0072,
        top_tip_h=0.011,
        bot_tip_h=0.008,
        sides=6,
        taper=0.80,
        asym_seed=109,
        xform=xf_b,
    )

    bmesh.ops.recalc_face_normals(bm_outer, faces=bm_outer.faces)
    # Crisp micro-bevel on all facet ridges so specular highlights catch every edge like real quartz!
    sharp_edges = [e for e in bm_outer.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > math.radians(18.0)]
    if sharp_edges:
        bmesh.ops.bevel(
            bm_outer,
            geom=sharp_edges,
            offset=0.00075,
            segments=2,
            profile=0.55,
            affect="EDGES",
            clamp_overlap=True,
        )
    bmesh.ops.recalc_face_normals(bm_outer, faces=bm_outer.faces)
    _assign_cylindrical_uvs(bm_outer)

    mesh_outer = bpy.data.meshes.new("KyberCrystalOuterMesh")
    bm_outer.to_mesh(mesh_outer)
    bm_outer.free()
    # Keep flat-faceted look on broad planes while beveled edge strips catch silky specular highlights
    for poly in mesh_outer.polygons:
        poly.use_smooth = poly.area < 0.000045

    # Inner incandescent Kyber heart core (nested inside main prism so core radiates through the gem)
    bm_core = bmesh.new()
    _add_hex_crystal_shard(
        bm_core,
        length=0.068,
        radius=0.0082,
        top_tip_h=0.017,
        bot_tip_h=0.014,
        sides=6,
        taper=0.84,
        asym_seed=42,
        xform=Matrix.Identity(4),
    )
    bmesh.ops.recalc_face_normals(bm_core, faces=bm_core.faces)
    _assign_cylindrical_uvs(bm_core)
    mesh_core = bpy.data.meshes.new("KyberCrystalCoreMesh")
    bm_core.to_mesh(mesh_core)
    bm_core.free()
    for poly in mesh_core.polygons:
        poly.use_smooth = True

    # Outer Faceted Crystal Material (name contains "crystal_outer" for runtime color tinting)
    mat_outer = bpy.data.materials.new(name="Kyber_Crystal_Outer")
    mat_outer.use_nodes = True
    nt = mat_outer.node_tree
    nt.nodes.clear()
    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.08, 0.34, 0.92, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.06
    bsdf.inputs["IOR"].default_value = 1.64
    bsdf.inputs["Alpha"].default_value = 0.64
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 1.0
        bsdf.inputs["Coat Roughness"].default_value = 0.04
    bsdf.inputs["Emission Color"].default_value = (0.14, 0.52, 1.0, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.65

    tex_rgh = nt.nodes.new("ShaderNodeTexImage")
    tex_rgh.image = rgh_img
    nt.links.new(tex_rgh.outputs["Color"], bsdf.inputs["Roughness"])

    tex_nrm = nt.nodes.new("ShaderNodeTexImage")
    tex_nrm.image = nrm_img
    nrm_map = nt.nodes.new("ShaderNodeNormalMap")
    nrm_map.inputs["Strength"].default_value = 0.55
    nt.links.new(tex_nrm.outputs["Color"], nrm_map.inputs["Color"])
    nt.links.new(nrm_map.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    # Inner Radiant Core Material (name contains "crystal_core")
    mat_core = bpy.data.materials.new(name="Kyber_Crystal_Core")
    mat_core.use_nodes = True
    ntc = mat_core.node_tree
    ntc.nodes.clear()
    out_c = ntc.nodes.new("ShaderNodeOutputMaterial")
    bsdf_c = ntc.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf_c.inputs["Base Color"].default_value = (0.92, 0.98, 1.0, 1.0)
    bsdf_c.inputs["Roughness"].default_value = 0.12
    bsdf_c.inputs["Emission Color"].default_value = (0.88, 0.96, 1.0, 1.0)
    bsdf_c.inputs["Emission Strength"].default_value = 8.5
    ntc.links.new(bsdf_c.outputs["BSDF"], out_c.inputs["Surface"])

    mesh_outer.materials.append(mat_outer)
    mesh_core.materials.append(mat_core)

    root = bpy.data.objects.new("KyberCrystal", None)
    bpy.context.collection.objects.link(root)

    obj_outer = bpy.data.objects.new("KyberCrystalOuter", mesh_outer)
    obj_outer.parent = root
    bpy.context.collection.objects.link(obj_outer)

    obj_core = bpy.data.objects.new("KyberCrystalCore", mesh_core)
    obj_core.parent = root
    bpy.context.collection.objects.link(obj_core)

    return root, obj_outer, mat_outer, mat_core


def export_glb(root: bpy.types.Object) -> None:
    OUT_GLB.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    root.select_set(True)
    for ch in root.children_recursive:
        ch.select_set(True)
    bpy.ops.export_scene.gltf(
        filepath=str(OUT_GLB),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_image_format="WEBP",
        export_image_quality=88,
    )
    kb = OUT_GLB.stat().st_size / 1024.0
    tris = sum(len(ch.data.loop_triangles) for ch in root.children_recursive if ch.type == "MESH" and (ch.data.calc_loop_triangles() or True))
    print(f"Exported {OUT_GLB} ({kb:.1f} KB, {tris} tris)")


def render_audit_sheet(root: bpy.types.Object) -> None:
    """Render a 5-crystal studio close-up lineup (Blue, Green, Purple, Yellow, Red) for visual QA."""
    OUT_RENDER.parent.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 480
    scene.render.filepath = str(OUT_RENDER)
    scene.view_settings.view_transform = "AgX"

    world = bpy.data.worlds.new("KyberStudio")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.012, 0.015, 0.024, 1.0)
        bg.inputs["Strength"].default_value = 0.65
    scene.world = world

    # Clone crystal into 5 iconic Kyber colors for the audit sheet
    palette = [
        ("Blue",   (0.18, 0.56, 1.00)),
        ("Green",  (0.16, 0.96, 0.30)),
        ("Purple", (0.62, 0.16, 1.00)),
        ("Yellow", (1.00, 0.86, 0.14)),
        ("Red",    (0.98, 0.08, 0.08)),
    ]
    base_outer = [c for c in root.children if c.name == "KyberCrystalOuter"][0]
    base_core = [c for c in root.children if c.name == "KyberCrystalCore"][0]
    root.hide_render = True
    for ch in root.children:
        ch.hide_render = True

    for i, (label, col) in enumerate(palette):
        x_pos = (i - 2) * 0.072
        mo = base_outer.data.materials[0].copy()
        bsdf = next(n for n in mo.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (col[0] * 0.45, col[1] * 0.45, col[2] * 0.45, 1.0)
        bsdf.inputs["Emission Color"].default_value = (col[0], col[1], col[2], 1.0)
        bsdf.inputs["Emission Strength"].default_value = 0.62
        bsdf.inputs["Alpha"].default_value = 0.62

        mc = base_core.data.materials[0].copy()
        bsdf_c = next(n for n in mc.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf_c.inputs["Emission Color"].default_value = (min(1.0, col[0] * 0.4 + 0.6), min(1.0, col[1] * 0.4 + 0.6), min(1.0, col[2] * 0.4 + 0.6), 1.0)
        bsdf_c.inputs["Emission Strength"].default_value = 6.5

        o_mesh = base_outer.data.copy()
        o_mesh.materials[0] = mo
        o_obj = bpy.data.objects.new(f"Preview_{label}_Outer", o_mesh)
        o_obj.location = (x_pos, 0.0, 0.0)
        o_obj.rotation_euler = (math.radians(8.0), math.radians(-14.0), math.radians(i * 38.0))
        bpy.context.collection.objects.link(o_obj)

        c_mesh = base_core.data.copy()
        c_mesh.materials[0] = mc
        c_obj = bpy.data.objects.new(f"Preview_{label}_Core", c_mesh)
        c_obj.location = (x_pos, 0.0, 0.0)
        c_obj.rotation_euler = o_obj.rotation_euler
        bpy.context.collection.objects.link(c_obj)

        lt_data = bpy.data.lights.new(f"KeyGlow_{label}", type="POINT")
        lt_data.energy = 0.08
        lt_data.color = col
        lt = bpy.data.objects.new(f"KeyGlow_{label}", lt_data)
        lt.location = (x_pos, -0.05, 0.02)
        bpy.context.collection.objects.link(lt)

    # Studio rim key light
    sun_d = bpy.data.lights.new("Rim", type="AREA")
    sun_d.energy = 12.0
    sun_d.size = 0.45
    sun = bpy.data.objects.new("Rim", sun_d)
    sun.location = (0.15, -0.35, 0.30)
    sun.rotation_euler = (math.radians(52.0), 0.0, math.radians(22.0))
    bpy.context.collection.objects.link(sun)

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 58.0
    cam = bpy.data.objects.new("Cam", cam_d)
    cam.location = (0.0, -0.54, 0.01)
    cam.rotation_euler = (math.radians(89.0), 0.0, 0.0)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    bpy.ops.render.render(write_still=True)
    print(f"Rendered audit sheet: {OUT_RENDER}")


def main() -> int:
    clear_scene()
    root, _outer, _mo, _mc = build_kyber_crystal()
    export_glb(root)
    render_audit_sheet(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
