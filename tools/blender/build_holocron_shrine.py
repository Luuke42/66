"""
Build film-reference Episode III Jedi Temple Holocron Shrine GLB (v1.31.0 I2).
Pass 2 — Film-reference perfection:
  - True organic fBm dark veined Temple marble + brushed antique bronze PBR textures
  - Stepped octagonal beveled marble plinth + tapered architectural shaft with bronze corner buttresses & cyan Aurebesh runes
  - 4 sleek swept single-piece golden lotus cradle prongs around glowing cyan repulsor emitter lens
  - Clean levitation gap beneath 'HolocronCubePivot' (z=1.42m) holding an authentic Episode III Jedi Holocron:
    chamfered antique-gold open lattice cube + 8 corner clasps + exact tangent-plane circular/cross filigree
    medallions on all 6 faces enclosing a faceted glowing cyan kyber core!
"""
import math
import os
import bpy
import bmesh
import numpy as np
from mathutils import Vector, Euler, Matrix

OUT_GLB = r"C:\Users\roese\Documents\Modding\order66\assets\environment\props\temple_holocron_shrine.glb"
AUDIT_PNG = r"C:\Users\roese\.t3\userdata\providers\antigravity\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch\v1310_holocron_shrine_audit.png"


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_image_from_np(name, arr_rgba):
    h, w, _ = arr_rgba.shape
    img = bpy.data.images.new(name, width=w, height=h, alpha=True)
    img.pixels.foreach_set(np.flipud(arr_rgba).astype(np.float32).ravel())
    img.pack()
    return img


def value_noise_2d(sz, freq, seed):
    rng = np.random.default_rng(seed)
    grid = rng.random((freq, freq)).astype(np.float32)
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32) * (float(freq) / float(sz))
    x0 = np.floor(xx).astype(np.int32) % freq
    y0 = np.floor(yy).astype(np.int32) % freq
    x1 = (x0 + 1) % freq
    y1 = (y0 + 1) % freq
    fx = xx - np.floor(xx)
    fy = yy - np.floor(yy)
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    v00 = grid[y0, x0]
    v10 = grid[y0, x1]
    v01 = grid[y1, x0]
    v11 = grid[y1, x1]
    return (v00 * (1 - ux) + v10 * ux) * (1 - uy) + (v01 * (1 - ux) + v11 * ux) * uy


def fbm_2d(sz, base_freq=4, octaves=5, seed=42):
    out = np.zeros((sz, sz), dtype=np.float32)
    amp = 0.5
    tot = 0.0
    freq = base_freq
    for o in range(octaves):
        out += amp * value_noise_2d(sz, freq, seed + o * 17)
        tot += amp
        amp *= 0.5
        freq *= 2
    return out / max(tot, 1e-5)


def build_pbr_textures():
    sz = 512
    yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32) / float(sz)

    # 1. Authentic dark-obsidian & warm-slate Jedi Temple veined marble (organic domain-warped fBm!)
    n1 = fbm_2d(sz, 4, 5, seed=101)
    n2 = fbm_2d(sz, 8, 4, seed=202)
    warp = xx * 3.0 + yy * 2.2 + 1.8 * n1 + 0.65 * n2
    vein = np.clip(1.0 - np.abs(np.sin(warp * math.pi)) * 7.5, 0.0, 1.0) ** 2.4
    fine_vein = np.clip(1.0 - np.abs(np.sin((xx * 6.0 - yy * 5.0 + 2.4 * n2) * math.pi)) * 10.0, 0.0, 1.0) ** 3.0
    v_mix = np.clip(vein * 0.8 + fine_vein * 0.45, 0.0, 1.0)
    base_r = 0.14 + 0.08 * n1 + 0.34 * v_mix
    base_g = 0.135 + 0.075 * n1 + 0.29 * v_mix
    base_b = 0.13 + 0.07 * n1 + 0.21 * v_mix
    marble_bc = np.stack([np.clip(base_r, 0, 1), np.clip(base_g, 0, 1), np.clip(base_b, 0, 1), np.ones_like(xx)], axis=-1)
    marble_rgh = np.clip(0.24 + 0.18 * (1.0 - v_mix) + 0.06 * n2, 0.16, 0.48)
    marble_orm = np.stack([np.ones_like(xx), marble_rgh, np.full_like(xx, 0.05), np.ones_like(xx)], axis=-1)

    # 2. Brushed Antique Jedi Temple Bronze / Gold
    b_noise = fbm_2d(sz, 6, 4, seed=303)
    streak = 0.5 + 0.5 * np.sin(yy * 240.0 + b_noise * 4.0)
    br_r = 0.66 - 0.14 * b_noise + 0.05 * streak
    br_g = 0.50 - 0.12 * b_noise + 0.04 * streak
    br_b = 0.24 - 0.07 * b_noise + 0.02 * streak
    bronze_bc = np.stack([np.clip(br_r, 0, 1), np.clip(br_g, 0, 1), np.clip(br_b, 0, 1), np.ones_like(xx)], axis=-1)
    bronze_rgh = np.clip(0.20 + 0.18 * b_noise - 0.04 * streak, 0.14, 0.42)
    bronze_orm = np.stack([np.ones_like(xx), bronze_rgh, np.full_like(xx, 0.90), np.ones_like(xx)], axis=-1)

    return {
        "marble_bc": make_image_from_np("ShrineMarbleBC", marble_bc),
        "marble_orm": make_image_from_np("ShrineMarbleORM", marble_orm),
        "bronze_bc": make_image_from_np("ShrineBronzeBC", bronze_bc),
        "bronze_orm": make_image_from_np("ShrineBronzeORM", bronze_orm),
    }


def make_mat_from_tex(name, bc_img, orm_img, metallic_override=None, rough_override=None):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]

    t_bc = nt.nodes.new("ShaderNodeTexImage")
    t_bc.image = bc_img
    nt.links.new(t_bc.outputs["Color"], bsdf.inputs["Base Color"])

    t_orm = nt.nodes.new("ShaderNodeTexImage")
    t_orm.image = orm_img
    t_orm.image.colorspace_settings.name = "Non-Color"
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
    if rough_override is None:
        nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
    else:
        bsdf.inputs["Roughness"].default_value = rough_override
    if metallic_override is None:
        nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
    else:
        bsdf.inputs["Metallic"].default_value = metallic_override
    return mat


def make_emissive_mat(name, color, strength=5.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs["Roughness"].default_value = 0.10
    bsdf.inputs["Metallic"].default_value = 0.12
    bsdf.inputs["Emission Color"].default_value = (color[0], color[1], color[2], 1.0)
    bsdf.inputs["Emission Strength"].default_value = strength
    return mat


def apply_bevel_and_uv(obj, width=0.008, segments=2):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    if width > 0.0:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=width, segments=segments, affect="EDGES", clamp_overlap=True)
    uv_layer = bm.loops.layers.uv.verify()
    for f in bm.faces:
        n = f.normal
        ax = max(range(3), key=lambda k: abs(n[k]))
        for loop in f.loops:
            co = loop.vert.co
            if ax == 0:
                u, v = co.y, co.z
            elif ax == 1:
                u, v = co.x, co.z
            else:
                u, v = co.x, co.y
            loop[uv_layer].uv = (u * 1.15 + 0.5, v * 1.15 + 0.5)
    bm.to_mesh(obj.data)
    bm.free()
    for p in obj.data.polygons:
        p.use_smooth = False


def add_octagonal_frustum(name, r_bot, r_top, z_bot, z_top, mat, parent, segs=8, rot_z=math.pi / 8.0, bevel_w=0.010):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bot_v, top_v = [], []
    for i in range(segs):
        a = rot_z + i * (2.0 * math.pi / segs)
        bot_v.append(bm.verts.new((math.cos(a) * r_bot, math.sin(a) * r_bot, z_bot)))
        top_v.append(bm.verts.new((math.cos(a) * r_top, math.sin(a) * r_top, z_top)))
    bm.faces.new(list(reversed(bot_v)))
    bm.faces.new(top_v)
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new([bot_v[i], bot_v[j], top_v[j], top_v[i]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    apply_bevel_and_uv(obj, width=bevel_w, segments=2)
    obj.parent = parent
    return obj


def add_beveled_box_mtx(name, size, mtx, mat, parent, bevel_w=0.004):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= size[0]
        v.co.y *= size[1]
        v.co.z *= size[2]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.matrix_basis = mtx
    obj.data.materials.append(mat)
    apply_bevel_and_uv(obj, width=bevel_w, segments=2)
    obj.parent = parent
    return obj


def add_swept_cradle_petal(name, ang, mat, parent):
    """Sculpted single-piece inward-swept antique-gold cradle prong seated cleanly on the capital collar."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    # Profile stations: (radial_dist, z_height, half_width, half_thick)
    stations = [
        (0.325, 1.015, 0.036, 0.024),
        (0.305, 1.075, 0.032, 0.020),
        (0.265, 1.135, 0.024, 0.016),
        (0.220, 1.185, 0.016, 0.012),
        (0.195, 1.215, 0.008, 0.008),
    ]
    r_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
    t_dir = Vector((-math.sin(ang), math.cos(ang), 0.0))
    rings = []
    for r, z, hw, ht in stations:
        c = r_dir * r + Vector((0.0, 0.0, z))
        v0 = bm.verts.new(c - t_dir * hw - r_dir * ht)
        v1 = bm.verts.new(c + t_dir * hw - r_dir * ht)
        v2 = bm.verts.new(c + t_dir * hw + r_dir * ht)
        v3 = bm.verts.new(c - t_dir * hw + r_dir * ht)
        rings.append([v0, v1, v2, v3])
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    for i in range(len(rings) - 1):
        a, b = rings[i], rings[i + 1]
        for k in range(4):
            kn = (k + 1) % 4
            bm.faces.new([a[k], a[kn], b[kn], b[k]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    apply_bevel_and_uv(obj, width=0.003, segments=1)
    obj.parent = parent
    return obj


def add_holocron_face_ring(name, center, u_ax, v_ax, n_ax, r_outer, r_inner, depth, mat, parent, segs=16):
    """Builds a precision circular/faceted filigree medallion flat on one face of the Jedi Holocron."""
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    f_out, f_in, b_out, b_in = [], [], [], []
    for i in range(segs):
        a = i * (2.0 * math.pi / segs)
        d = u_ax * math.cos(a) + v_ax * math.sin(a)
        f_out.append(bm.verts.new(center + d * r_outer + n_ax * (depth * 0.5)))
        f_in.append(bm.verts.new(center + d * r_inner + n_ax * (depth * 0.5)))
        b_out.append(bm.verts.new(center + d * r_outer - n_ax * (depth * 0.5)))
        b_in.append(bm.verts.new(center + d * r_inner - n_ax * (depth * 0.5)))
    for i in range(segs):
        j = (i + 1) % segs
        bm.faces.new([f_in[i], f_out[i], f_out[j], f_in[j]])
        bm.faces.new([b_out[i], b_in[i], b_in[j], b_out[j]])
        bm.faces.new([b_out[i], b_out[j], f_out[j], f_out[i]])
        bm.faces.new([f_in[i], f_in[j], b_in[j], b_in[i]])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    apply_bevel_and_uv(obj, width=0.0015, segments=1)
    obj.parent = parent
    return obj


def build_shrine():
    clear_scene()
    tex = build_pbr_textures()
    mat_marble = make_mat_from_tex("ShrineDarkMarble", tex["marble_bc"], tex["marble_orm"])
    mat_bronze = make_mat_from_tex("ShrineAntiqueBronze", tex["bronze_bc"], tex["bronze_orm"])
    mat_gold = make_mat_from_tex("HolocronFiligreeGold", tex["bronze_bc"], tex["bronze_orm"], metallic_override=0.94, rough_override=0.18)
    mat_kyber = make_emissive_mat("HolocronKyberCore", (0.18, 0.84, 1.0), strength=5.2)
    mat_rune = make_emissive_mat("ShrineRuneGlow", (0.20, 0.80, 1.0), strength=3.0)

    root = bpy.data.objects.new("HolocronShrineRoot", None)
    bpy.context.collection.objects.link(root)

    # --- 1. Multi-tiered Stepped Octagonal Temple Pedestal ---
    add_octagonal_frustum("PlinthFoot", 0.48, 0.45, 0.00, 0.11, mat_marble, root, segs=8, bevel_w=0.012)
    add_octagonal_frustum("PlinthBronzeTrim", 0.445, 0.435, 0.105, 0.145, mat_bronze, root, segs=8, bevel_w=0.007)
    add_octagonal_frustum("PlinthStep2", 0.41, 0.37, 0.14, 0.25, mat_marble, root, segs=8, bevel_w=0.010)
    add_octagonal_frustum("PedestalShaft", 0.33, 0.275, 0.24, 0.89, mat_marble, root, segs=8, bevel_w=0.010)
    add_octagonal_frustum("CapitalRingLow", 0.295, 0.345, 0.88, 0.94, mat_bronze, root, segs=8, bevel_w=0.008)
    add_octagonal_frustum("CapitalCrown", 0.365, 0.395, 0.935, 1.02, mat_marble, root, segs=8, bevel_w=0.010)
    add_octagonal_frustum("CapitalEmitterDeck", 0.34, 0.31, 1.015, 1.055, mat_bronze, root, segs=24, rot_z=0.0, bevel_w=0.006)
    add_octagonal_frustum("EmitterLens", 0.17, 0.14, 1.050, 1.064, mat_rune, root, segs=24, rot_z=0.0, bevel_w=0.003)

    for k in range(4):
        ang = k * (math.pi * 0.5)
        ca, sa = math.cos(ang), math.sin(ang)
        m_rib = Matrix.Translation((ca * 0.312, sa * 0.312, 0.565)) @ Matrix.Rotation(ang + math.pi * 0.5, 4, "Z")
        add_beveled_box_mtx(f"ButtressRib_{k}", (0.052, 0.075, 0.65), m_rib, mat_bronze, root, bevel_w=0.006)

        ang_r = ang + math.pi * 0.25
        cr, sr = math.cos(ang_r), math.sin(ang_r)
        m_rune = Matrix.Translation((cr * 0.282, sr * 0.282, 0.565)) @ Matrix.Rotation(ang_r + math.pi * 0.5, 4, "Z")
        add_beveled_box_mtx(f"RuneStrip_{k}", (0.022, 0.014, 0.42), m_rune, mat_rune, root, bevel_w=0.002)

        # Sleek swept lotus cradle petal!
        add_swept_cradle_petal(f"CradlePetal_{k}", ang, mat_gold, root)

    # --- 2. Floating Episode III Jedi Holocron Cube (clean levitation gap above cradle!) ---
    pivot = bpy.data.objects.new("HolocronCubePivot", None)
    pivot.location = (0.0, 0.0, 1.44)
    bpy.context.collection.objects.link(pivot)
    pivot.parent = root

    add_beveled_box_mtx("HolocronKyberCube", (0.200, 0.200, 0.200), Matrix.Identity(4), mat_kyber, pivot, bevel_w=0.018)

    s = 0.118
    t = 0.022
    idx = 0
    for a in (-s, s):
        for b in (-s, s):
            add_beveled_box_mtx(f"HoloRailX_{idx}", (s * 2.0 + t, t, t), Matrix.Translation((0, a, b)), mat_gold, pivot, bevel_w=0.003)
            add_beveled_box_mtx(f"HoloRailY_{idx}", (t, s * 2.0 + t, t), Matrix.Translation((a, 0, b)), mat_gold, pivot, bevel_w=0.003)
            add_beveled_box_mtx(f"HoloRailZ_{idx}", (t, t, s * 2.0 + t), Matrix.Translation((a, b, 0)), mat_gold, pivot, bevel_w=0.003)
            idx += 1

    c_idx = 0
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                add_beveled_box_mtx(
                    f"HoloCorner_{c_idx}",
                    (0.050, 0.050, 0.050),
                    Matrix.Translation((sx * (s - 0.003), sy * (s - 0.003), sz * (s - 0.003))),
                    mat_bronze,
                    pivot,
                    bevel_w=0.006,
                )
                c_idx += 1

    # Exact tangent-plane Jedi Holocron circular filigree rings + 4 radial spokes on ALL 6 cube faces!
    faces = [
        (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))),
        (Vector((-1, 0, 0)), Vector((0, -1, 0)), Vector((0, 0, 1))),
        (Vector((0, 1, 0)), Vector((-1, 0, 0)), Vector((0, 0, 1))),
        (Vector((0, -1, 0)), Vector((1, 0, 0)), Vector((0, 0, 1))),
        (Vector((0, 0, 1)), Vector((1, 0, 0)), Vector((0, 1, 0))),
        (Vector((0, 0, -1)), Vector((1, 0, 0)), Vector((0, -1, 0))),
    ]
    for fi, (n_ax, u_ax, v_ax) in enumerate(faces):
        fc = n_ax * (s + 0.002)
        add_holocron_face_ring(f"HoloRingOuter_{fi}", fc, u_ax, v_ax, n_ax, 0.088, 0.068, 0.012, mat_gold, pivot, segs=16)
        add_holocron_face_ring(f"HoloRingInner_{fi}", fc + n_ax * 0.002, u_ax, v_ax, n_ax, 0.040, 0.024, 0.012, mat_bronze, pivot, segs=12)
        # 2 crisp diagonal bars in the EXACT (u_ax, v_ax, n_ax) tangent basis!
        basis3 = Matrix((u_ax, v_ax, n_ax)).transposed().to_4x4()
        for di, ang_d in enumerate((math.pi * 0.25, -math.pi * 0.25)):
            m_bar = Matrix.Translation(fc) @ basis3 @ Matrix.Rotation(ang_d, 4, "Z")
            add_beveled_box_mtx(f"HoloCross_{fi}_{di}", (0.205, 0.014, 0.010), m_bar, mat_gold, pivot, bevel_w=0.002)

    os.makedirs(os.path.dirname(OUT_GLB), exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format="GLB",
        export_yup=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
    )
    print("EXPORTED:", OUT_GLB)

    # Render full-height + Holocron close-up audit preview
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 960
    scene.render.resolution_y = 720
    scene.world = bpy.data.worlds.new("AuditWorld")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes["Background"].inputs[0].default_value = (0.04, 0.05, 0.08, 1.0)
    scene.world.node_tree.nodes["Background"].inputs[1].default_value = 0.9

    cam_d = bpy.data.cameras.new("Cam")
    cam = bpy.data.objects.new("Cam", cam_d)
    bpy.context.collection.objects.link(cam)
    cam.location = (1.65, -2.15, 1.25)
    direction = Vector((0.0, 0.0, 0.85)) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    for lname, lloc, lener, lcol in [
        ("Key", (2.4, -2.2, 2.5), 240.0, (1.0, 0.94, 0.85)),
        ("Fill", (-2.0, -1.6, 1.6), 110.0, (0.58, 0.80, 1.0)),
        ("HoloGlow", (0.0, 0.0, 1.44), 28.0, (0.22, 0.86, 1.0)),
    ]:
        ld = bpy.data.lights.new(lname, "POINT")
        ld.energy = lener
        ld.color = lcol
        lo = bpy.data.objects.new(lname, ld)
        lo.location = lloc
        bpy.context.collection.objects.link(lo)

    os.makedirs(os.path.dirname(AUDIT_PNG), exist_ok=True)
    scene.render.filepath = AUDIT_PNG
    bpy.ops.render.render(write_still=True)
    print("RENDERED AUDIT:", AUDIT_PNG)


if __name__ == "__main__":
    build_shrine()
