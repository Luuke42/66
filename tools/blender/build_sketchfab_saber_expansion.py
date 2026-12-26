"""Headless Blender 5.3.1 Modular Lightsaber Forge Expansion (12 Film-Reference GLBs).

Adds 4 iconic Star Wars hilt archetypes inspired by the user's Sketchfab references cleanly into
Order 66's Jedi: Fallen Order Coaxial Modular Lightsaber Forge:
  1. Mandalorian Darksaber (Ref: DarthIron):
       emitter_darksaber, switch_darksaber, sleeve_darksaber, pommel_darksaber
  2. Skywalker Hero Graflex Knurled (Ref: foon.):
       emitter_graflex_hero, switch_graflex_knurled
  3. Weathered ROTJ Grenade Master (Ref: mellydeeis):
       sleeve_rotj_grenade, pommel_rotj_lug_cap
  4. Sovereign Electrum-Chrome Master (Ref: Yanez-Designs):
       emitter_sovereign, switch_sovereign, sleeve_sovereign, pommel_sovereign

Follows the EXACT Coaxial Joinery Contract of build_modular_sabers.py:
  - Pommels:  Z in [-0.145, -0.095], top collar flush at Z = -0.095 (R = 0.0175m) + tenon to -0.091
  - Sleeves:  Z in [-0.095, +0.025], collars at Z = -0.095 & +0.025 (R = 0.0175m)
  - Switches: Z in [+0.025, +0.085], collars at Z = +0.025 & +0.085 (R = 0.0175m)
  - Emitters: bottom flange at Z = +0.085 (R = 0.0175m) + tenon to +0.081, exports `BladeOrigin` Empty.
  - Canonical Material Slots: Saber_Primary, Saber_Secondary, Saber_Grip, Saber_Accent, Saber_Emissive.

Run with Blender 5.3:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python tools/blender/build_sketchfab_saber_expansion.py
"""

from __future__ import annotations

import math
import os
import shutil
import tempfile
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
PARTS_DIR = ROOT / "assets" / "weapons" / "saber_parts"
RENDERS_DIR = ROOT / "_renders"
TEMP_DIR = Path(tempfile.mkdtemp(prefix="order66_saber_exp_"))

MATING_R = 0.0175
TENON_R = 0.0145
TENON_LEN = 0.004

Z_POMMEL_MIN = -0.145
Z_POMMEL_TOP = -0.095
Z_SLEEVE_BOT = -0.095
Z_SLEEVE_TOP = 0.025
Z_SWITCH_BOT = 0.025
Z_SWITCH_TOP = 0.085
Z_EMITTER_BOT = 0.085

M_PRI = 0  # Saber_Primary
M_SEC = 1  # Saber_Secondary
M_GRP = 2  # Saber_Grip
M_ACC = 3  # Saber_Accent
M_EMI = 4  # Saber_Emissive

CANONICAL_MAT_NAMES = {
    M_PRI: "Saber_Primary",
    M_SEC: "Saber_Secondary",
    M_GRP: "Saber_Grip",
    M_ACC: "Saber_Accent",
    M_EMI: "Saber_Emissive",
}


# ---------------------------------------------------------------------------
# Clean BMesh Builders (High-Seg >= 48, Beveled, Smooth Normals + Auto-UVs)
# ---------------------------------------------------------------------------

def _reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _create_materials(palette: dict) -> list[bpy.types.Material]:
    """Create canonical 5-slot Principled PBR materials for preview & glTF export."""
    mats = []
    # Reuse shared brushed-metal normal/roughness detail maps built by build_modular_sabers.py if available
    brushed_n = PARTS_DIR / "tex_metal_brushed_normal.png"
    brushed_r = PARTS_DIR / "tex_metal_brushed_rough.png"
    img_n = bpy.data.images.load(str(brushed_n), check_existing=True) if brushed_n.exists() else None
    img_r = bpy.data.images.load(str(brushed_r), check_existing=True) if brushed_r.exists() else None
    if img_n:
        img_n.colorspace_settings.name = "Non-Color"
    if img_r:
        img_r.colorspace_settings.name = "Non-Color"

    defaults = {
        M_PRI: ((0.76, 0.79, 0.84, 1.0), 0.95, 0.18, (0.0, 0.0, 0.0), 0.0),
        M_SEC: ((0.22, 0.24, 0.28, 1.0), 0.88, 0.34, (0.0, 0.0, 0.0), 0.0),
        M_GRP: ((0.032, 0.034, 0.038, 1.0), 0.06, 0.78, (0.0, 0.0, 0.0), 0.0),
        M_ACC: ((0.88, 0.68, 0.26, 1.0), 0.96, 0.20, (0.0, 0.0, 0.0), 0.0),
        M_EMI: ((0.95, 0.98, 1.0, 1.0), 0.0, 0.10, (0.95, 0.98, 1.0), 7.5),
    }
    for slot in range(5):
        col, met, rgh, emi, emi_str = palette.get(slot, defaults[slot])
        m = bpy.data.materials.new(name=CANONICAL_MAT_NAMES[slot])
        m.use_nodes = True
        nt = m.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = col
        bsdf.inputs["Metallic"].default_value = met
        bsdf.inputs["Roughness"].default_value = rgh
        if emi_str > 0.0:
            bsdf.inputs["Emission Color"].default_value = (emi[0], emi[1], emi[2], 1.0)
            bsdf.inputs["Emission Strength"].default_value = emi_str
        elif img_n is not None and met > 0.4:
            tc = nt.nodes.new("ShaderNodeTexCoord")
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (4.0, 4.0, 4.0)
            nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
            tn = nt.nodes.new("ShaderNodeTexImage")
            tn.image = img_n
            nt.links.new(mp.outputs["Vector"], tn.inputs["Vector"])
            nm = nt.nodes.new("ShaderNodeNormalMap")
            nm.inputs["Strength"].default_value = 0.22
            nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
            nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
        mats.append(m)
    return mats


def bm_lathe(bm: bmesh.types.BMesh, profile: list[tuple[float, float]], segs: int = 48, mat: int = M_PRI, cap_bot: bool = True, cap_top: bool = True):
    """Build a smooth-shaded surface of revolution around +Z from [(r, z), ...]."""
    rings = []
    for r, z in profile:
        if r <= 1e-6:
            rings.append([bm.verts.new((0.0, 0.0, z))])
        else:
            ring = []
            for i in range(segs):
                a = 2.0 * math.pi * i / segs
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
            rings.append(ring)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        if len(r0) == 1 and len(r1) == segs:
            for i in range(segs):
                ni = (i + 1) % segs
                f = bm.faces.new((r0[0], r1[ni], r1[i]))
                f.material_index = mat
                f.smooth = True
        elif len(r0) == segs and len(r1) == 1:
            for i in range(segs):
                ni = (i + 1) % segs
                f = bm.faces.new((r0[i], r0[ni], r1[0]))
                f.material_index = mat
                f.smooth = True
        elif len(r0) == segs and len(r1) == segs:
            for i in range(segs):
                ni = (i + 1) % segs
                f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
                f.material_index = mat
                f.smooth = True

    if cap_bot and len(rings[0]) == segs:
        c = bm.verts.new((0.0, 0.0, profile[0][1]))
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((c, rings[0][ni], rings[0][i]))
            f.material_index = mat
            f.smooth = False
    if cap_top and len(rings[-1]) == segs:
        c = bm.verts.new((0.0, 0.0, profile[-1][1]))
        for i in range(segs):
            ni = (i + 1) % segs
            f = bm.faces.new((c, rings[-1][i], rings[-1][ni]))
            f.material_index = mat
            f.smooth = False


def bm_add_box(bm: bmesh.types.BMesh, center: tuple, size: tuple, rot_euler: tuple = (0, 0, 0), bevel: float = 0.0, bevel_segs: int = 2, mat: int = M_PRI):
    """Create a cleanly beveled box transformed into place."""
    sub = bmesh.new()
    bmesh.ops.create_cube(sub, size=1.0)
    bmesh.ops.scale(sub, vec=Vector(size), verts=sub.verts)
    if bevel > 0.0:
        bmesh.ops.bevel(sub, geom=list(sub.edges), offset=bevel, segments=bevel_segs, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
    vmap = {}
    for v in sub.verts:
        vmap[v] = bm.verts.new(v.co)
    for f in sub.faces:
        nf = bm.faces.new([vmap[v] for v in f.verts])
        nf.material_index = mat
        nf.smooth = bevel > 0.0
    sub.free()


def bm_add_cyl(bm: bmesh.types.BMesh, center: tuple, radius: float, height: float, segs: int = 32, rot_euler: tuple = (0, 0, 0), bevel: float = 0.0, mat: int = M_PRI):
    sub = bmesh.new()
    bmesh.ops.create_cone(sub, cap_ends=True, cap_tris=False, segments=segs, radius1=radius, radius2=radius, depth=height)
    if bevel > 0.0:
        cap_edges = [e for e in sub.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-5]
        bmesh.ops.bevel(sub, geom=cap_edges, offset=bevel, segments=2, affect="EDGES", clamp_overlap=True)
    xf = Matrix.Translation(Vector(center)) @ Euler(rot_euler, "XYZ").to_matrix().to_4x4()
    bmesh.ops.transform(sub, matrix=xf, verts=sub.verts)
    vmap = {v: bm.verts.new(v.co) for v in sub.verts}
    for f in sub.faces:
        nf = bm.faces.new([vmap[v] for v in f.verts])
        nf.material_index = mat
        nf.smooth = True
    sub.free()


def bm_add_chamfered_loft(bm: bmesh.types.BMesh, slices: list[tuple[float, float, float, float, float]], mat: int = M_PRI, cap_bot: bool = True, cap_top: bool = True):
    """Loft a beveled octagonal/flat-rectangular beskar section along Z:
    slices = [(z, half_x, half_y, chamfer_xy, shift_y), ...]
    """
    rings = []
    for z, hx, hy, ch, sy in slices:
        ch_x = min(ch, hx * 0.48)
        ch_y = min(ch, hy * 0.48)
        pts = [
            ( hx - ch_x,  hy + sy),
            ( hx,         hy - ch_y + sy),
            ( hx,        -hy + ch_y + sy),
            ( hx - ch_x, -hy + sy),
            (-hx + ch_x, -hy + sy),
            (-hx,        -hy + ch_y + sy),
            (-hx,         hy - ch_y + sy),
            (-hx + ch_x,  hy + sy),
        ]
        # Subdivide chamfer corners slightly for crisp specular catches
        ring = [bm.verts.new((px, py, z)) for px, py in pts]
        rings.append(ring)
    m = len(rings[0])
    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(m):
            ni = (i + 1) % m
            f = bm.faces.new((r0[i], r0[ni], r1[ni], r1[i]))
            f.material_index = mat
            f.smooth = False
    if cap_bot:
        f = bm.faces.new(list(reversed(rings[0])))
        f.material_index = mat
        f.smooth = False
    if cap_top:
        f = bm.faces.new(rings[-1])
        f.material_index = mat
        f.smooth = False


def bm_add_oblique_shroud(bm: bmesh.types.BMesh, z_bot: float, z_top_back: float, z_top_front: float, r_in: float, r_out: float, segs: int = 48, arc_start: float = 0.0, arc_end: float = 2.0 * math.pi, mat: int = M_PRI):
    """Build a crisp oblique-cut hollow shroud tube (Graflex / Sovereign hooded emitter!)."""
    full = abs((arc_end - arc_start) - 2.0 * math.pi) < 1e-4
    n_pts = segs if full else segs + 1
    out_b, out_t, in_b, in_t = [], [], [], []
    for i in range(n_pts):
        u = float(i) / float(segs)
        ang = arc_start + (arc_end - arc_start) * u
        ca, sa = math.cos(ang), math.sin(ang)
        # Front is +Y (sa = +1), Back is -Y (sa = -1)
        k_slope = 0.5 * (sa + 1.0)
        zt = z_top_back + (z_top_front - z_top_back) * k_slope
        out_b.append(bm.verts.new((r_out * ca, r_out * sa, z_bot)))
        out_t.append(bm.verts.new((r_out * ca, r_out * sa, zt)))
        in_b.append(bm.verts.new((r_in * ca, r_in * sa, z_bot)))
        in_t.append(bm.verts.new((r_in * ca, r_in * sa, zt)))

    n_quads = segs
    for i in range(n_quads):
        ni = (i + 1) % n_pts
        for quad, sm in (
            ((out_b[i], out_b[ni], out_t[ni], out_t[i]), True),
            ((in_b[ni], in_b[i], in_t[i], in_t[ni]), True),
            ((out_t[i], out_t[ni], in_t[ni], in_t[i]), False),
            ((in_b[i], in_b[ni], out_b[ni], out_b[i]), False),
        ):
            f = bm.faces.new(quad)
            f.material_index = mat
            f.smooth = sm
    if not full:
        for quad in (
            (in_b[0], out_b[0], out_t[0], in_t[0]),
            (out_b[-1], in_b[-1], in_t[-1], out_t[-1]),
        ):
            f = bm.faces.new(quad)
            f.material_index = mat
            f.smooth = False


def bm_add_coaxial_tenon(bm: bmesh.types.BMesh, z_joint: float, upward: bool, mat: int = M_SEC):
    """Add precision mating collar + chamfered male tenon per build_modular_sabers.py contract."""
    if upward:
        bm_lathe(bm, [
            (MATING_R, z_joint - 0.002),
            (MATING_R, z_joint),
            (TENON_R, z_joint + 0.0005),
            (TENON_R, z_joint + TENON_LEN - 0.0008),
            (TENON_R - 0.0012, z_joint + TENON_LEN),
        ], segs=48, mat=mat, cap_bot=True, cap_top=True)
    else:
        bm_lathe(bm, [
            (TENON_R - 0.0012, z_joint - TENON_LEN),
            (TENON_R, z_joint - TENON_LEN + 0.0008),
            (TENON_R, z_joint - 0.0005),
            (MATING_R, z_joint),
            (MATING_R, z_joint + 0.002),
        ], segs=48, mat=mat, cap_bot=True, cap_top=True)


def finalize_and_export(name: str, bm: bmesh.types.BMesh, palette: dict, empties: dict[str, tuple[float, float, float]] | None = None) -> dict:
    """Apply clean normals + cylindrical/box UVs, attach empties, export glTF 2.0 GLB."""
    _reset_scene()
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))

    # Generate clean cylindrical/triplanar UVs directly in BMesh so PBR detail maps tile crisply!
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        anx, any_, anz = abs(n.x), abs(n.y), abs(n.z)
        for lp in f.loops:
            co = lp.vert.co
            if anz > 0.72:
                lp[uv_layer].uv = (co.x * 16.0 + 0.5, co.y * 16.0 + 0.5)
            else:
                ang = math.atan2(co.y, co.x)
                lp[uv_layer].uv = ((ang / (2.0 * math.pi)) * 2.0 + 0.5, co.z * 12.0 + 0.5)

    # Triangulate cleanly before glTF export so Mikktspace tangents generate with zero warnings!
    bmesh.ops.triangulate(bm, faces=list(bm.faces))
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)

    mats = _create_materials(palette)
    for m in mats:
        obj.data.materials.append(m)

    # Apply weighted crisp normals via autosmooth angle (Blender 5.3 smooth-by-angle modifier / edge split)
    mod = obj.modifiers.new(name="EdgeSplit", type="EDGE_SPLIT")
    mod.split_angle = math.radians(38.0)
    mod.use_edge_angle = True
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)

    if empties:
        for ename, pos in empties.items():
            emp = bpy.data.objects.new(ename, None)
            emp.empty_display_type = "PLAIN_AXES"
            emp.empty_display_size = 0.015
            emp.location = Vector(pos)
            bpy.context.collection.objects.link(emp)

    out_path = PARTS_DIR / f"{name}.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=False,
        export_apply=True,
        export_normals=True,
        export_tangents=True,
        export_texcoords=True,
        export_materials="EXPORT",
        export_image_format="WEBP",
        export_image_quality=85,
    )
    tris = sum(max(0, len(p.vertices) - 2) for p in obj.data.polygons)
    sz_mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] {out_path.name:30s} | {tris:5d} tris | {sz_mb:.3f} MB")
    return {"tris": tris, "size_mb": sz_mb, "path": str(out_path)}


# ---------------------------------------------------------------------------
# PALETTES (Used for EEVEE Audit Sheet; overridden live in Godot by Fallen Order metals!)
# ---------------------------------------------------------------------------

PAL_DARKSABER = {
    M_PRI: ((0.048, 0.054, 0.064, 1.0), 0.92, 0.28, (0, 0, 0), 0.0),      # Dark Mandalorian Beskar
    M_SEC: ((0.44, 0.48, 0.54, 1.0),    0.96, 0.18, (0, 0, 0), 0.0),      # Brushed silver beskar guard
    M_GRP: ((0.065, 0.026, 0.012, 1.0), 0.20, 0.62, (0, 0, 0), 0.0),      # Deep oiled walnut-bronze grip
    M_ACC: ((0.42, 0.28, 0.11, 1.0),    0.92, 0.26, (0, 0, 0), 0.0),      # Aged Mandalorian bronze
    M_EMI: ((0.98, 0.99, 1.0, 1.0),     0.00, 0.06, (0.98, 0.99, 1.0), 10.0),
}

PAL_GRAFLEX = {
    M_PRI: ((0.82, 0.85, 0.90, 1.0),    0.98, 0.10, (0, 0, 0), 0.0),      # Mirror chrome
    M_SEC: ((0.52, 0.56, 0.62, 1.0),    0.94, 0.22, (0, 0, 0), 0.0),      # Machined steel
    M_GRP: ((0.008, 0.009, 0.011, 1.0), 0.04, 0.78, (0, 0, 0), 0.0),      # Matte obsidian black rubber
    M_ACC: ((0.86, 0.52, 0.08, 1.0),    0.96, 0.18, (0, 0, 0), 0.0),      # Etched gold PCB / copper button
    M_EMI: ((0.92, 0.20, 0.08, 1.0),    0.00, 0.12, (0.95, 0.24, 0.10), 4.0),
}

PAL_ROTJ = {
    M_PRI: ((0.48, 0.50, 0.54, 1.0),    0.90, 0.34, (0, 0, 0), 0.0),      # Weathered brushed steel
    M_SEC: ((0.22, 0.24, 0.28, 1.0),    0.86, 0.40, (0, 0, 0), 0.0),      # Dark gunmetal valleys
    M_GRP: ((0.010, 0.011, 0.013, 1.0), 0.28, 0.54, (0, 0, 0), 0.0),      # Deep black anodized grenade ribs
    M_ACC: ((0.64, 0.34, 0.10, 1.0),    0.92, 0.26, (0, 0, 0), 0.0),      # Aged copper neck/stud
    M_EMI: ((0.25, 1.0, 0.40, 1.0),     0.00, 0.10, (0.25, 1.0, 0.40), 6.0),
}

PAL_SOVEREIGN = {
    M_PRI: ((0.86, 0.80, 0.58, 1.0),    0.98, 0.09, (0, 0, 0), 0.0),      # High-polish electrum chrome
    M_SEC: ((0.68, 0.72, 0.78, 1.0),    0.96, 0.15, (0, 0, 0), 0.0),      # Polished silver pins
    M_GRP: ((0.008, 0.009, 0.011, 1.0), 0.10, 0.66, (0, 0, 0), 0.0),      # Matte black neck band & rail
    M_ACC: ((0.90, 0.62, 0.14, 1.0),    0.98, 0.14, (0, 0, 0), 0.0),      # Electrum gold studs
    M_EMI: ((1.0, 0.18, 0.12, 1.0),     0.00, 0.10, (1.0, 0.18, 0.12), 6.0),
}


# ---------------------------------------------------------------------------
# SET A: MANDALORIAN DARKSABER (4 Modular Parts — Ref: DarthIron)
# ---------------------------------------------------------------------------

def build_emitter_darksaber() -> dict:
    bm = bmesh.new()
    # Coaxial mating base + male tenon
    bm_add_coaxial_tenon(bm, Z_EMITTER_BOT, upward=False, mat=M_SEC)
    # Transition collar blending round R=17.5mm joint into angular beskar emitter housing
    bm_lathe(bm, [(MATING_R, 0.085), (0.0172, 0.091)], segs=48, mat=M_PRI)

    # Flat beveled Mandalorian beskar emitter shroud (narrow X, wide angled katana chord along Y)
    bm_add_chamfered_loft(bm, [
        (0.088, 0.0145, 0.0205, 0.0040, 0.000),
        (0.098, 0.0140, 0.0235, 0.0038, 0.001),
        (0.145, 0.0118, 0.0215, 0.0032, 0.002),
        (0.162, 0.0098, 0.0185, 0.0028, 0.003),
    ], mat=M_PRI)

    # Dark recessed narrow katana blade emission slot on top face
    bm_add_box(bm, (0.0, 0.003, 0.161), (0.0072, 0.030, 0.006), bevel=0.0010, mat=M_GRP)
    bm_add_box(bm, (0.0, 0.003, 0.1635), (0.0045, 0.026, 0.0025), bevel=0.0004, mat=M_EMI)

    # Iconic sweeping Mandalorian katana TSUBA handguard collar (bright brushed beskar Saber_Secondary!)
    bm_add_chamfered_loft(bm, [
        (0.088, 0.0172, 0.0255, 0.0045, 0.000),
        (0.096, 0.0188, 0.0290, 0.0045, 0.002),
        (0.108, 0.0170, 0.0275, 0.0042, 0.002),
    ], mat=M_SEC)
    # Bold sweeping forward handguard cowl overhanging the spine (+Y) and crisp lower guard spur (-Y) — exact DarthIron silhouette!
    bm_add_box(bm, (0.0, 0.035, 0.104), (0.0155, 0.028, 0.0115), rot_euler=(math.radians(22.0), 0.0, 0.0), bevel=0.0022, mat=M_SEC)
    bm_add_box(bm, (0.0, 0.044, 0.124), (0.0135, 0.016, 0.034), rot_euler=(math.radians(-12.0), 0.0, 0.0), bevel=0.0022, mat=M_SEC)
    bm_add_box(bm, (0.0, 0.034, 0.144), (0.0118, 0.026, 0.0095), rot_euler=(math.radians(-38.0), 0.0, 0.0), bevel=0.0018, mat=M_SEC)
    # Prominent lower beskar cross-spur (-Y)
    bm_add_box(bm, (0.0, -0.031, 0.098), (0.0148, 0.024, 0.0110), rot_euler=(math.radians(-16.0), 0.0, 0.0), bevel=0.0022, mat=M_SEC)

    # 4 recessed glowing white vertical plasma emitter vent slits on BOTH flanks (signature Darksaber look!)
    for side in (-1.0, 1.0):
        # Dark recessed vent housing frame
        bm_add_box(bm, (side * 0.0126, -0.001, 0.125), (0.0028, 0.024, 0.024), bevel=0.0006, mat=M_GRP)
        for vi in range(4):
            vy = -0.0075 + vi * 0.0052
            bm_add_box(bm, (side * 0.0138, vy, 0.125), (0.0016, 0.0024, 0.0175), bevel=0.0003, mat=M_EMI)
        # Beveled metallic side trim bar along spine edge
        bm_add_box(bm, (side * 0.0122, 0.0155, 0.132), (0.0032, 0.0065, 0.044), rot_euler=(math.radians(-4.0), 0.0, 0.0), bevel=0.0008, mat=M_SEC)

    return finalize_and_export("emitter_darksaber", bm, PAL_DARKSABER, empties={"BladeOrigin": (0.0, 0.003, 0.164)})


def build_switch_darksaber() -> dict:
    bm = bmesh.new()
    # Coaxial mating collars at Z=0.025 and Z=0.085
    bm_lathe(bm, [(MATING_R, Z_SWITCH_BOT), (MATING_R, Z_SWITCH_BOT + 0.004)], segs=48, mat=M_SEC)
    bm_lathe(bm, [(MATING_R, Z_SWITCH_TOP - 0.004), (MATING_R, Z_SWITCH_TOP)], segs=48, mat=M_SEC)

    # Flat beveled Mandalorian rectangular beskar switch casing
    bm_add_chamfered_loft(bm, [
        (Z_SWITCH_BOT + 0.001, 0.0148, 0.0210, 0.0042, 0.0),
        (Z_SWITCH_BOT + 0.008, 0.0156, 0.0222, 0.0042, 0.0),
        (Z_SWITCH_TOP - 0.008, 0.0156, 0.0222, 0.0042, 0.0),
        (Z_SWITCH_TOP - 0.001, 0.0148, 0.0210, 0.0042, 0.0),
    ], mat=M_PRI)

    # Stepped recessed angular geometric grooves on both faces (signature Mandalorian panel work)
    for side in (-1.0, 1.0):
        bm_add_box(bm, (side * 0.0154, 0.0, 0.055), (0.0024, 0.028, 0.044), bevel=0.0007, mat=M_SEC)
        bm_add_box(bm, (side * 0.0164, 0.0, 0.055), (0.0018, 0.016, 0.032), bevel=0.0005, mat=M_GRP)
        # Dual horizontal beskar clamp bars
        for zb in (0.037, 0.073):
            bm_add_box(bm, (side * 0.0168, 0.0, zb), (0.0022, 0.030, 0.0045), bevel=0.0006, mat=M_ACC)

    # Front spine recessed tactile activation plate + glowing status indicator
    bm_add_box(bm, (0.0, 0.0222, 0.055), (0.0115, 0.0042, 0.030), bevel=0.0010, mat=M_ACC)
    bm_add_box(bm, (0.0, 0.0242, 0.064), (0.0045, 0.0018, 0.0065), bevel=0.0003, mat=M_EMI)
    # Rear spine beveled rail
    bm_add_box(bm, (0.0, -0.0218, 0.055), (0.0105, 0.0032, 0.048), bevel=0.0008, mat=M_SEC)

    return finalize_and_export("switch_darksaber", bm, PAL_DARKSABER)


def build_sleeve_darksaber() -> dict:
    bm = bmesh.new()
    # Coaxial mating collars at Z=-0.095 & +0.025
    bm_lathe(bm, [(MATING_R, Z_SLEEVE_BOT), (MATING_R, Z_SLEEVE_BOT + 0.004)], segs=48, mat=M_SEC)
    bm_lathe(bm, [(MATING_R, Z_SLEEVE_TOP - 0.004), (MATING_R, Z_SLEEVE_TOP)], segs=48, mat=M_SEC)

    # Main flat-sided Mandalorian beskar grip body
    bm_add_chamfered_loft(bm, [
        (Z_SLEEVE_BOT + 0.001, 0.0146, 0.0206, 0.0040, 0.0),
        (Z_SLEEVE_BOT + 0.008, 0.0154, 0.0218, 0.0040, 0.0),
        (Z_SLEEVE_TOP - 0.008, 0.0154, 0.0218, 0.0040, 0.0),
        (Z_SLEEVE_TOP - 0.001, 0.0146, 0.0206, 0.0040, 0.0),
    ], mat=M_PRI)

    # Signature stepped nested geometric inlay ribs (upper grip half Z=-0.035..+0.020)
    for side in (-1.0, 1.0):
        for ri in range(3):
            w_y = 0.028 - ri * 0.0065
            h_z = 0.048 - ri * 0.010
            bm_add_box(bm, (side * (0.0152 + ri * 0.0007), 0.0, -0.005 + ri * 0.003), (0.0020, w_y, h_z), bevel=0.0006, mat=M_SEC if ri % 2 == 0 else M_ACC)

    # Lower half horizontal grooved warm-grip wrap ribs (Z=-0.088..-0.034 — iconic DarthIron/Rebels grip!)
    for gi in range(7):
        zg = -0.086 + gi * 0.0082
        bm_add_chamfered_loft(bm, [
            (zg - 0.0026, 0.0166, 0.0230, 0.0042, 0.0),
            (zg + 0.0026, 0.0166, 0.0230, 0.0042, 0.0),
        ], mat=M_GRP)
        # Thin bronze divider groove highlight
        bm_add_chamfered_loft(bm, [
            (zg + 0.0028, 0.0158, 0.0222, 0.0040, 0.0),
            (zg + 0.0044, 0.0158, 0.0222, 0.0040, 0.0),
        ], mat=M_ACC)

    # Continuous front & rear spine beskar framing rails
    bm_add_box(bm, (0.0,  0.0222, -0.035), (0.0085, 0.0026, 0.112), bevel=0.0006, mat=M_SEC)
    bm_add_box(bm, (0.0, -0.0222, -0.035), (0.0085, 0.0026, 0.112), bevel=0.0006, mat=M_SEC)

    return finalize_and_export("sleeve_darksaber", bm, PAL_DARKSABER)


def build_pommel_darksaber() -> dict:
    bm = bmesh.new()
    bm_add_coaxial_tenon(bm, Z_POMMEL_TOP, upward=True, mat=M_SEC)
    bm_lathe(bm, [(MATING_R, Z_POMMEL_TOP - 0.004), (MATING_R, Z_POMMEL_TOP)], segs=48, mat=M_SEC)

    # Tapered angular Mandalorian beskar end-cap with diagonal tail bevel
    bm_add_chamfered_loft(bm, [
        (Z_POMMEL_MIN + 0.008, 0.0115, 0.0165, 0.0036, 0.002),
        (Z_POMMEL_MIN + 0.018, 0.0148, 0.0210, 0.0040, 0.001),
        (Z_POMMEL_TOP - 0.006, 0.0156, 0.0220, 0.0040, 0.000),
        (Z_POMMEL_TOP - 0.001, 0.0148, 0.0208, 0.0040, 0.000),
    ], mat=M_PRI)

    # Beveled metallic tail cap shoe & recessed gold/bronze lanyard ring stud
    bm_add_box(bm, (0.0, 0.002, Z_POMMEL_MIN + 0.005), (0.018, 0.026, 0.009), bevel=0.0022, mat=M_SEC)
    bm_add_box(bm, (0.0, 0.002, Z_POMMEL_MIN + 0.001), (0.009, 0.013, 0.006), bevel=0.0012, mat=M_ACC)
    for side in (-1.0, 1.0):
        bm_add_box(bm, (side * 0.0158, 0.0, -0.116), (0.0024, 0.024, 0.016), bevel=0.0006, mat=M_GRP)

    return finalize_and_export("pommel_darksaber", bm, PAL_DARKSABER)


# ---------------------------------------------------------------------------
# SET B: SKYWALKER HERO GRAFLEX KNURLED (2 Modular Parts — Ref: foon.)
# ---------------------------------------------------------------------------

def build_emitter_graflex_hero() -> dict:
    bm = bmesh.new()
    bm_add_coaxial_tenon(bm, Z_EMITTER_BOT, upward=False, mat=M_SEC)

    # Mirror-chrome main Graflex upper tube (48-seg) with razor-crisp 45° oblique shroud cut!
    bm_lathe(bm, [
        (MATING_R, 0.085),
        (0.0184, 0.087),
        (0.0184, 0.132),
        (0.0160, 0.132),
    ], segs=48, mat=M_PRI, cap_top=True)

    # Iconic diagonal oblique Graflex shroud (front +Y high to 0.184, back -Y cut low to 0.146!)
    bm_add_oblique_shroud(bm, z_bot=0.130, z_top_back=0.146, z_top_front=0.184, r_in=0.0156, r_out=0.0186, segs=48, mat=M_PRI)

    # Deep recessed machined plasma emitter plug + inner ring
    bm_lathe(bm, [
        (0.0154, 0.130),
        (0.0154, 0.146),
        (0.0128, 0.150),
        (0.0095, 0.149),
        (0.0082, 0.142),
    ], segs=48, mat=M_SEC, cap_top=True)
    # Recessed dark blade aperture + subtle silver core pin
    bm_add_cyl(bm, (0.0, 0.0, 0.145), 0.0080, 0.004, segs=32, mat=M_GRP)

    # Iconic twin Graflex "Bunny Ears" emitter jaws at the high crest (+Y)!
    for side in (-1.0, 1.0):
        bm_add_box(bm, (side * 0.0072, 0.0195, 0.172), (0.0032, 0.0095, 0.022), bevel=0.0008, mat=M_SEC)
    # Center blade-retention bridge tab
    bm_add_box(bm, (0.0, 0.0235, 0.174), (0.0155, 0.0035, 0.011), bevel=0.0007, mat=M_PRI)

    # Iconic copper-red knurled activation thumb button on stepped chrome boss (+X side, matching foon. ref!)
    bm_add_cyl(bm, (0.0205, 0.003, 0.156), 0.0052, 0.0085, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0008, mat=M_SEC)
    bm_add_cyl(bm, (0.0252, 0.003, 0.156), 0.0042, 0.0048, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0006, mat=M_ACC)

    # Recessed brass/dark "Glass Eye" optical lens boss on opposite flank (-X)
    bm_add_cyl(bm, (-0.0198, -0.003, 0.145), 0.0054, 0.0065, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0008, mat=M_SEC)
    bm_add_cyl(bm, (-0.0232, -0.003, 0.145), 0.0038, 0.0028, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0005, mat=M_GRP)

    # Pair of crisp recessed chrome socket screws on upper barrel (matching foon. photo!)
    for sy in (-0.0184, 0.0184):
        bm_add_cyl(bm, (0.0, sy, 0.122), 0.0028, 0.0032, segs=16, rot_euler=(math.pi * 0.5, 0.0, 0.0), mat=M_GRP)

    return finalize_and_export("emitter_graflex_hero", bm, PAL_GRAFLEX, empties={"BladeOrigin": (0.0, 0.0, 0.156)})


def build_switch_graflex_knurled() -> dict:
    bm = bmesh.new()
    # Mirror-chrome clamp sleeve matching foon. Graflex reference!
    bm_lathe(bm, [
        (MATING_R, Z_SWITCH_BOT),
        (0.0185, Z_SWITCH_BOT + 0.002),
        (0.0185, Z_SWITCH_TOP - 0.002),
        (MATING_R, Z_SWITCH_TOP),
    ], segs=48, mat=M_PRI)

    # Sculpted 3D diamond-knurled band wrapping the lower switch collar (Z=0.030..0.056)!
    n_knurl_cols = 28
    n_knurl_rows = 6
    for r in range(n_knurl_rows):
        zk = 0.0325 + r * 0.0040
        phase = (0.5 if r % 2 == 1 else 0.0)
        for c in range(n_knurl_cols):
            ang = 2.0 * math.pi * (c + phase) / n_knurl_cols
            # Leave clean space where the clamp box sits (+Y)
            if abs(ang - math.pi * 0.5) < 0.42:
                continue
            kx = 0.0189 * math.cos(ang)
            ky = 0.0189 * math.sin(ang)
            bm_add_box(bm, (kx, ky, zk), (0.0018, 0.0024, 0.0024), rot_euler=(math.radians(45.0), 0.0, ang), mat=M_SEC)

    # Stepped clamp collar ring borders above & below knurling
    for zc in (0.0295, 0.0575):
        bm_lathe(bm, [(0.0185, zc - 0.0012), (0.0196, zc - 0.0005), (0.0196, zc + 0.0005), (0.0185, zc + 0.0012)], segs=48, mat=M_SEC)

    # Iconic raised Graflex activation clamp box (+Y face) with etched GOLDEN circuit card!
    bm_add_box(bm, (0.0, 0.0218, 0.056), (0.0142, 0.0072, 0.044), bevel=0.0010, mat=M_PRI)
    # Recessed dark bezel frame
    bm_add_box(bm, (0.0, 0.0252, 0.056), (0.0112, 0.0016, 0.039), bevel=0.0003, mat=M_GRP)
    # Golden Graflex PCB circuit card plate (`Saber_Accent`)
    bm_add_box(bm, (0.0, 0.0258, 0.056), (0.0098, 0.0014, 0.0365), bevel=0.0002, mat=M_ACC)
    # Precision dark circuit trace stripes across the gold card (iconic Graflex detail!)
    for ti in range(9):
        zt = 0.0415 + ti * 0.0036
        tw = 0.0078 if ti % 3 != 1 else 0.0054
        bm_add_box(bm, (0.0, 0.0266, zt), (tw, 0.0006, 0.0011), mat=M_GRP)

    # Side tensioning lever bar on clamp box (+X)
    bm_add_box(bm, (0.0088, 0.0205, 0.056), (0.0032, 0.0046, 0.018), bevel=0.0007, mat=M_ACC)

    return finalize_and_export("switch_graflex_knurled", bm, PAL_GRAFLEX)


# ---------------------------------------------------------------------------
# SET C: WEATHERED ROTJ GRENADE MASTER (2 Modular Parts — Ref: mellydeeis)
# ---------------------------------------------------------------------------

def build_sleeve_rotj_grenade() -> dict:
    bm = bmesh.new()
    # Lower half: brushed weathered steel smooth barrel with machined panel grooves (Z=-0.095..-0.032)
    bm_lathe(bm, [
        (MATING_R, Z_SLEEVE_BOT),
        (0.0182, -0.093),
        (0.0182, -0.072),
        (0.0172, -0.071),
        (0.0172, -0.069),
        (0.0182, -0.068),
        (0.0182, -0.035),
        (0.0176, -0.033),
        (0.0148, -0.032),
        (0.0148, Z_SLEEVE_TOP - 0.003),
        (MATING_R, Z_SLEEVE_TOP - 0.002),
        (MATING_R, Z_SLEEVE_TOP),
    ], segs=48, mat=M_PRI)

    # Upper half: 10 bold sharp-finned matte-black machined grenade cooling rings (Z=-0.030..+0.021)
    for fi in range(10):
        zf = -0.028 + fi * 0.0052
        bm_lathe(bm, [
            (0.0146, zf - 0.0016),
            (0.0196, zf - 0.0010),
            (0.0196, zf + 0.0010),
            (0.0146, zf + 0.0016),
        ], segs=48, mat=M_GRP, cap_bot=False, cap_top=False)
        # Subtle recessed brushed steel valley ring between matte-black grenade fins
        bm_lathe(bm, [
            (0.0154, zf + 0.0016),
            (0.0154, zf + 0.0036),
        ], segs=48, mat=M_PRI, cap_bot=False, cap_top=False)

    # Subtle Covertec-style flush side knob on lower brushed barrel (-X)
    bm_add_cyl(bm, (-0.0196, 0.0, -0.056), 0.0046, 0.0042, segs=24, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0007, mat=M_SEC)

    return finalize_and_export("sleeve_rotj_grenade", bm, PAL_ROTJ)


def build_pommel_rotj_lug_cap() -> dict:
    bm = bmesh.new()
    bm_add_coaxial_tenon(bm, Z_POMMEL_TOP, upward=True, mat=M_SEC)
    # Chunky stepped weathered steel pommel core
    bm_lathe(bm, [
        (0.0125, Z_POMMEL_MIN),
        (0.0156, Z_POMMEL_MIN + 0.003),
        (0.0156, -0.106),
        (0.0184, -0.103),
        (0.0184, Z_POMMEL_TOP - 0.002),
        (MATING_R, Z_POMMEL_TOP),
    ], segs=48, mat=M_PRI)

    # 6 bold radial trapezoidal beveled gear-lug blocks around the pommel (matching mellydeeis ref!)
    for li in range(6):
        ang = 2.0 * math.pi * li / 6.0
        lx = 0.0168 * math.cos(ang)
        ly = 0.0168 * math.sin(ang)
        bm_add_box(bm, (lx, ly, -0.123), (0.0068, 0.0088, 0.032), rot_euler=(0.0, 0.0, ang), bevel=0.0012, mat=M_PRI)

    # Recessed dark sound-vent grille + brushed D-ring mount stud on bottom cap
    bm_add_cyl(bm, (0.0, 0.0, Z_POMMEL_MIN + 0.0015), 0.0108, 0.0032, segs=32, mat=M_GRP)
    bm_add_cyl(bm, (0.0, 0.0, Z_POMMEL_MIN - 0.0005), 0.0055, 0.0040, segs=24, bevel=0.0007, mat=M_ACC)

    return finalize_and_export("pommel_rotj_lug_cap", bm, PAL_ROTJ)


# ---------------------------------------------------------------------------
# SET D: SOVEREIGN ELECTRUM-CHROME MASTER HILT (4 Modular Parts — Ref: Yanez-Designs)
# ---------------------------------------------------------------------------

def build_emitter_sovereign() -> dict:
    bm = bmesh.new()
    bm_add_coaxial_tenon(bm, Z_EMITTER_BOT, upward=False, mat=M_SEC)

    # Flared sleek mirror-electrum base collar transitioning smoothly into the diagonal hooded shroud
    bm_lathe(bm, [
        (MATING_R, 0.085),
        (0.0205, 0.092),
        (0.0196, 0.104),
        (0.0188, 0.118),
        (0.0162, 0.118),
    ], segs=48, mat=M_PRI)

    # High-angle sweeping diagonal hooded shroud (front +Y towering to 0.178, rear -Y swooping down to 0.136!)
    bm_add_oblique_shroud(bm, z_bot=0.116, z_top_back=0.136, z_top_front=0.178, r_in=0.0156, r_out=0.0192, segs=48, mat=M_PRI)

    # Signature raised machined dorsal spine rib running straight up the high crest (+Y) (Yanez-Designs hero detail!)
    bm_add_box(bm, (0.0, 0.0196, 0.149), (0.0046, 0.0062, 0.064), bevel=0.0012, mat=M_SEC)
    # Matching small side stabilization fin tab at mid-shroud
    bm_add_box(bm, (0.0, 0.0228, 0.132), (0.0072, 0.0045, 0.014), bevel=0.0009, mat=M_ACC)

    # Recessed stepped plasma focusing emitter chamber inside shroud
    bm_lathe(bm, [
        (0.0154, 0.118),
        (0.0154, 0.135),
        (0.0124, 0.139),
        (0.0086, 0.139),
        (0.0078, 0.132),
    ], segs=48, mat=M_SEC)
    bm_add_cyl(bm, (0.0, 0.0, 0.136), 0.0076, 0.004, segs=32, mat=M_GRP)

    return finalize_and_export("emitter_sovereign", bm, PAL_SOVEREIGN, empties={"BladeOrigin": (0.0, 0.0, 0.145)})


def build_switch_sovereign() -> dict:
    bm = bmesh.new()
    # Sculpted flared chrome-electrum neck collar with recessed matte-black O-ring band (matching Yanez-Designs!)
    bm_lathe(bm, [
        (MATING_R, Z_SWITCH_BOT),
        (0.0184, 0.028),
        (0.0186, 0.056),
        (0.0208, 0.064),
        (0.0208, 0.068),
        (0.0190, 0.069),
        (0.0190, 0.079),
        (0.0202, 0.081),
        (MATING_R, Z_SWITCH_TOP),
    ], segs=48, mat=M_PRI)

    # Matte-black recessed accent collar band right below the crown flare (Z=0.069..0.079)
    bm_lathe(bm, [
        (0.0194, 0.0695),
        (0.0204, 0.0710),
        (0.0204, 0.0775),
        (0.0194, 0.0790),
    ], segs=48, mat=M_GRP, cap_bot=False, cap_top=False)

    # Twin protruding chamfered silver retention tuning pins on left & right flanks (Yanez-Designs detail!)
    for side in (-1.0, 1.0):
        bm_add_cyl(bm, (side * 0.0225, 0.0, 0.063), 0.0024, 0.0085, segs=20, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0005, mat=M_SEC)
        bm_add_cyl(bm, (side * 0.0268, 0.0, 0.063), 0.0036, 0.0026, segs=20, rot_euler=(0.0, math.pi * 0.5, 0.0), bevel=0.0005, mat=M_ACC)

    # Sleek elongated matte-black dorsal activation rail running along -Y spine
    bm_add_box(bm, (0.0, -0.0218, 0.044), (0.0072, 0.0068, 0.040), bevel=0.0014, mat=M_GRP)
    bm_add_box(bm, (0.0, -0.0252, 0.050), (0.0032, 0.0018, 0.008), bevel=0.0004, mat=M_EMI)

    return finalize_and_export("switch_sovereign", bm, PAL_SOVEREIGN)


def build_sleeve_sovereign() -> dict:
    bm = bmesh.new()
    # Sleek mirror-polished lower waist transitioning into 16 precision machined rings!
    bm_lathe(bm, [
        (MATING_R, Z_SLEEVE_BOT),
        (0.0184, -0.092),
        (0.0184, -0.052),
        (0.0162, -0.049),
        (0.0162, Z_SLEEVE_TOP - 0.003),
        (MATING_R, Z_SLEEVE_TOP),
    ], segs=48, mat=M_PRI)

    # 16 precision-machined chrome/electrum fluted bevel rings (Z=-0.048..+0.020 — signature Yanez-Designs barrel!)
    for ri in range(16):
        zr = -0.046 + ri * 0.0044
        bm_lathe(bm, [
            (0.0162, zr - 0.0014),
            (0.0188, zr - 0.0008),
            (0.0188, zr + 0.0008),
            (0.0162, zr + 0.0014),
        ], segs=48, mat=M_PRI, cap_bot=False, cap_top=False)
        bm_lathe(bm, [
            (0.0166, zr + 0.0014),
            (0.0166, zr + 0.0030),
        ], segs=48, mat=M_GRP, cap_bot=False, cap_top=False)

    # Smooth polished vertical dorsal inlay strip (+Y) with 6 recessed metallic control studs!
    bm_add_box(bm, (0.0, 0.0178, -0.013), (0.0076, 0.0034, 0.072), bevel=0.0008, mat=M_PRI)
    for si in range(6):
        zs = -0.002 + si * 0.0042
        bm_add_cyl(bm, (0.0, 0.0196, zs), 0.0015, 0.0014, segs=16, rot_euler=(math.pi * 0.5, 0.0, 0.0), mat=M_ACC)

    # Continuation of the matte-black rear activation bar (-Y) across the upper sleeve
    bm_add_box(bm, (0.0, -0.0215, -0.004), (0.0072, 0.0064, 0.058), bevel=0.0014, mat=M_GRP)

    # Subtle circumferential panel seam on polished lower barrel
    for zp in (-0.076, -0.060):
        bm_lathe(bm, [(0.0184, zp - 0.0008), (0.0176, zp), (0.0184, zp + 0.0008)], segs=48, mat=M_SEC, cap_bot=False, cap_top=False)

    return finalize_and_export("sleeve_sovereign", bm, PAL_SOVEREIGN)


def build_pommel_sovereign() -> dict:
    bm = bmesh.new()
    bm_add_coaxial_tenon(bm, Z_POMMEL_TOP, upward=True, mat=M_SEC)

    # High-polish smooth cylinder tapering cleanly into a rounded beveled dome cap!
    bm_lathe(bm, [
        (0.0000, Z_POMMEL_MIN),
        (0.0085, Z_POMMEL_MIN + 0.0015),
        (0.0145, Z_POMMEL_MIN + 0.005),
        (0.0178, Z_POMMEL_MIN + 0.011),
        (0.0186, -0.125),
        (0.0186, Z_POMMEL_TOP - 0.002),
        (MATING_R, Z_POMMEL_TOP),
    ], segs=48, mat=M_PRI, cap_bot=False, cap_top=True)

    # 4 vertical matte-black bolted retaining straps with tiny chrome rivets (matching Yanez-Designs pommel!)
    for si in range(4):
        ang = math.pi * 0.25 + si * math.pi * 0.5
        sx = 0.0186 * math.cos(ang)
        sy = 0.0186 * math.sin(ang)
        bm_add_box(bm, (sx, sy, -0.114), (0.0024, 0.0042, 0.036), rot_euler=(0.0, 0.0, ang), bevel=0.0006, mat=M_GRP)
        for zr in (-0.127, -0.102):
            rx = 0.0198 * math.cos(ang)
            ry = 0.0198 * math.sin(ang)
            bm_add_cyl(bm, (rx, ry, zr), 0.0014, 0.0016, segs=12, rot_euler=(0.0, math.pi * 0.5, ang), mat=M_ACC)

    # Precision chamfered chrome end ring
    bm_lathe(bm, [(0.0142, -0.139), (0.0160, -0.137), (0.0160, -0.134), (0.0178, -0.133)], segs=48, mat=M_SEC, cap_bot=False, cap_top=False)

    return finalize_and_export("pommel_sovereign", bm, PAL_SOVEREIGN)


# ---------------------------------------------------------------------------
# EEVEE MACRO STUDIO AUDIT SHEET (All 4 Assembled Hero Builds Side-by-Side!)
# ---------------------------------------------------------------------------

def render_expansion_audit_sheet(report: dict):
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    builds = [
        ("MANDALORIAN DARKSABER", "Beskar Guard + Stepped Grip", ["emitter_darksaber", "switch_darksaber", "sleeve_darksaber", "pommel_darksaber"], 74.0),
        ("SKYWALKER HERO GRAFLEX", "Bunny Ears + Knurled PCB", ["emitter_graflex_hero", "switch_graflex_knurled", "sleeve_t_track_grips", "pommel_graflex_dring"], 148.0),
        ("WEATHERED ROTJ MASTER", "10-Fin Grenade + 6-Lug Cap", ["emitter_luke_v2", "switch_luke_control", "sleeve_rotj_grenade", "pommel_rotj_lug_cap"], -22.0),
        ("SOVEREIGN ELECTRUM", "Hooded Shroud + 16-Ring Grip", ["emitter_sovereign", "switch_sovereign", "sleeve_sovereign", "pommel_sovereign"], 136.0),
    ]

    tw, th = 600, 960
    sheet = Image.new("RGB", (tw * 4, th), (10, 13, 20))
    draw = ImageDraw.Draw(sheet)
    try:
        f_title = ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf", 26)
        f_sub = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 18)
    except Exception:
        f_title = ImageFont.load_default()
        f_sub = f_title

    for idx, (title, sub, parts, rot_z) in enumerate(builds):
        _reset_scene()
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = tw
        scene.render.resolution_y = th - 90
        scene.render.film_transparent = False
        world = bpy.data.worlds.new("StudioWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        bg.inputs["Color"].default_value = (0.020, 0.026, 0.040, 1.0)
        bg.inputs["Strength"].default_value = 1.15
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.exposure = 0.25

        # Import all 4 modular GLBs stacked cleanly at (0,0,0)!
        for pname in parts:
            glb = PARTS_DIR / f"{pname}.glb"
            if glb.exists():
                bpy.ops.import_scene.gltf(filepath=str(glb))
        # Rotate imported roots around Z for heroic 3/4 portrait view
        for obj in list(bpy.context.scene.objects):
            if obj.parent is None and obj.type in ("MESH", "EMPTY"):
                obj.rotation_euler = Euler((0.0, 0.0, math.radians(rot_z)), "XYZ")

        # 3-point macro studio lighting
        for lname, ltype, loc, rot_deg, energy, color, sz in (
            ("Key", "AREA", (0.28, -0.42, 0.28), (58, 0, 32), 26.0, (1.0, 0.96, 0.90), 0.35),
            ("Fill", "AREA", (-0.34, -0.30, 0.08), (78, 0, -48), 11.0, (0.68, 0.84, 1.0), 0.45),
            ("Rim", "AREA", (0.05, 0.36, 0.22), (112, 0, 180), 18.0, (1.0, 0.80, 0.56), 0.38),
        ):
            ld = bpy.data.lights.new(lname, type=ltype)
            ld.energy = energy
            ld.color = color
            ld.size = sz
            lo = bpy.data.objects.new(lname, ld)
            lo.location = Vector(loc)
            lo.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ")
            bpy.context.collection.objects.link(lo)

        cd = bpy.data.cameras.new("Cam")
        cd.lens = 68.0
        co = bpy.data.objects.new("Cam", cd)
        co.location = Vector((0.0, -0.72, 0.036))
        direction = Vector((0.0, 0.0, 0.022)) - co.location
        co.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        bpy.context.collection.objects.link(co)
        scene.camera = co

        tmp_png = TEMP_DIR / f"exp_{idx}.png"
        scene.render.filepath = str(tmp_png)
        bpy.ops.render.render(write_still=True)

        im = Image.open(tmp_png).convert("RGB")
        x0 = idx * tw
        sheet.paste(im, (x0, 0))
        draw.rectangle([x0, th - 90, x0 + tw, th], fill=(8, 11, 18))
        draw.rectangle([x0, 0, x0 + tw - 1, th - 1], outline=(54, 68, 92), width=2)
        draw.text((x0 + 18, th - 78), title, fill=(246, 224, 170), font=f_title)
        draw.text((x0 + 18, th - 42), sub, fill=(156, 194, 232), font=f_sub)

    out_png = RENDERS_DIR / "wpn_saber_expansion_sheet.png"
    sheet.save(out_png, optimize=True)
    print(f"[SAVED] Studio audit sheet: {out_png} ({sheet.size[0]}x{sheet.size[1]})")


def main():
    PARTS_DIR.mkdir(parents=True, exist_ok=True)
    report = {}
    try:
        # Set A: Mandalorian Darksaber (4 parts)
        report["emitter_darksaber"] = build_emitter_darksaber()
        report["switch_darksaber"] = build_switch_darksaber()
        report["sleeve_darksaber"] = build_sleeve_darksaber()
        report["pommel_darksaber"] = build_pommel_darksaber()

        # Set B: Skywalker Hero Graflex Knurled (2 parts)
        report["emitter_graflex_hero"] = build_emitter_graflex_hero()
        report["switch_graflex_knurled"] = build_switch_graflex_knurled()

        # Set C: Weathered ROTJ Grenade Master (2 parts)
        report["sleeve_rotj_grenade"] = build_sleeve_rotj_grenade()
        report["pommel_rotj_lug_cap"] = build_pommel_rotj_lug_cap()

        # Set D: Sovereign Electrum-Chrome Master (4 parts)
        report["emitter_sovereign"] = build_emitter_sovereign()
        report["switch_sovereign"] = build_switch_sovereign()
        report["sleeve_sovereign"] = build_sleeve_sovereign()
        report["pommel_sovereign"] = build_pommel_sovereign()

        render_expansion_audit_sheet(report)
    finally:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    tot_t = sum(r["tris"] for r in report.values())
    tot_mb = sum(r["size_mb"] for r in report.values())
    print(f"[SUCCESS] Exported 12 new modular saber GLBs ({tot_t:,} tris, {tot_mb:.2f} MB total).")


if __name__ == "__main__":
    main()
