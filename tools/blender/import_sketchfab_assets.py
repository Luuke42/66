"""Normalize, optimize, tint liveries, and export all 10 CC-BY 4.0 Sketchfab Top Recommendations
into `order66/assets/environment/props/` for Order 66 v1.38.0.

Also renders a 4x3 studio verification contact sheet to scratch/v1380_blender_contact_sheet.png
so every asset's orientation, scale, PBR texture fidelity, and grounding can be audited visually.
"""

import colorsys
import math
import os
import sys
import tempfile
from collections import deque

import bmesh
import bpy
import mathutils
from PIL import Image, ImageDraw, ImageFont

RAW_DIR = r"C:\Users\roese\.t3\userdata\providers\antigravity\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch\sketchfab_raw"
PROPS_DIR = r"C:\Users\roese\Documents\Modding\order66\assets\environment\props"
SCRATCH_DIR = r"C:\Users\roese\.t3\userdata\providers\antigravity\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch"


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def delete_empty_meshes():
    for o in list(bpy.context.scene.objects):
        if o.type == "MESH" and (o.data is None or len(o.data.polygons) == 0):
            bpy.data.objects.remove(o, do_unlink=True)


def get_scene_world_bounds():
    bpy.context.view_layer.update()
    xs, ys, zs = [], [], []
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or not o.data or len(o.data.vertices) == 0:
            continue
        mw = o.matrix_world
        # Sample exact vertices (exact even after rotations!)
        for v in o.data.vertices:
            w = mw @ v.co
            xs.append(w.x)
            ys.append(w.y)
            zs.append(w.z)
    if not xs:
        return (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    return (min(xs), max(xs), min(ys), max(ys), min(zs), max(zs))


def normalize_scene(
    rot_z_deg=0.0,
    pitch_x_deg=0.0,
    roll_y_deg=0.0,
    target_axis="Z",
    target_size=1.0,
    center_z=False,
    ground_z=0.0,
):
    delete_empty_meshes()
    roots = [o for o in bpy.context.scene.objects if o.parent is None]
    norm = bpy.data.objects.new("NormRoot", None)
    bpy.context.scene.collection.objects.link(norm)
    for r in roots:
        mw = r.matrix_world.copy()
        r.parent = norm
        r.matrix_world = mw

    # 1. Apply rotations
    norm.rotation_euler = (
        math.radians(pitch_x_deg),
        math.radians(roll_y_deg),
        math.radians(rot_z_deg),
    )
    bpy.context.view_layer.update()

    # 2. Compute bounds & uniform scale
    x0, x1, y0, y1, z0, z1 = get_scene_world_bounds()
    dims = {"X": x1 - x0, "Y": y1 - y0, "Z": z1 - z0}
    cur = max(1e-6, dims[target_axis])
    s = target_size / cur
    norm.scale = (s, s, s)
    bpy.context.view_layer.update()

    # 3. Center XY and ground (or center Z)
    x0, x1, y0, y1, z0, z1 = get_scene_world_bounds()
    dx = -0.5 * (x0 + x1)
    dy = -0.5 * (y0 + y1)
    dz = (-0.5 * (z0 + z1)) if center_z else (ground_z - z0)
    norm.location = (norm.location.x + dx, norm.location.y + dy, norm.location.z + dz)
    bpy.context.view_layer.update()

    # 4. Bake world transforms cleanly into mesh data & flatten hierarchy for spotless Godot import
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    for o in meshes:
        mw = o.matrix_world.copy()
        # Ensure single-user mesh before transforming
        if o.data.users > 1:
            o.data = o.data.copy()
        o.parent = None
        o.matrix_world = mathutils.Matrix.Identity(4)
        o.data.transform(mw)
        o.data.update()

    # Remove empties/lights/cameras left over from raw Sketchfab hierarchy
    for o in list(bpy.context.scene.objects):
        if o.type != "MESH":
            bpy.data.objects.remove(o, do_unlink=True)

    bpy.context.view_layer.update()
    return get_scene_world_bounds()


def find_image_roles():
    """Classify each image in bpy.data.images as 'normal', 'orm', or 'color'."""
    roles = {}
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type != "TEX_IMAGE" or not node.image:
                continue
            img = node.image
            role = "color"
            if img.colorspace_settings.name == "Non-Color":
                role = "orm"
            for out in node.outputs:
                for lnk in out.links:
                    to_n = lnk.to_node
                    to_s = lnk.to_socket.name.lower()
                    if to_n.type == "NORMAL_MAP" or "normal" in to_s:
                        role = "normal"
                    elif any(k in to_s for k in ("rough", "metal", "specular", "occlusion", "alpha")):
                        if role != "normal":
                            role = "orm"
            # Priority: normal > orm > color
            prev = roles.get(img.name, "color")
            if prev == "normal" or role == "normal":
                roles[img.name] = "normal"
            elif prev == "orm" or role == "orm":
                roles[img.name] = "orm"
            else:
                roles[img.name] = "color"
    return roles


def replace_image_in_materials(old_img, new_img):
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        for node in mat.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image == old_img:
                node.image = new_img


def optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=84, max_orm_dim=512):
    """Resize oversized textures and compress opaque BaseColor/Emissive maps to JPEG."""
    roles = find_image_roles()
    tmp_dir = tempfile.mkdtemp(prefix="o66_tex_")
    for img in list(bpy.data.images):
        if img.users == 0:
            bpy.data.images.remove(img)
            continue
        w, h = img.size[0], img.size[1]
        if w <= 0 or h <= 0:
            continue
        role = roles.get(img.name, "color")
        lim = max_dim if role == "color" else max_orm_dim

        raw_png = os.path.join(tmp_dir, f"{abs(hash(img.name))}_raw.png")
        orig_cs = img.colorspace_settings.name
        try:
            img.filepath_raw = raw_png
            img.file_format = "PNG"
            img.save()
        except Exception:
            continue
        if not os.path.exists(raw_png):
            continue

        pil_im = Image.open(raw_png)
        changed = False
        if max(pil_im.size) > lim:
            scale = lim / float(max(pil_im.size))
            nw = max(4, int(round(pil_im.size[0] * scale)))
            nh = max(4, int(round(pil_im.size[1] * scale)))
            pil_im = pil_im.resize((nw, nh), Image.Resampling.LANCZOS)
            changed = True

        has_alpha = False
        if pil_im.mode in ("RGBA", "LA"):
            a_ext = pil_im.getchannel("A").getextrema()
            if a_ext and a_ext[0] < 250:
                has_alpha = True

        use_jpg = jpeg_color and (role == "color") and (not has_alpha)
        if use_jpg:
            out_path = os.path.join(tmp_dir, f"{abs(hash(img.name))}_opt.jpg")
            pil_im.convert("RGB").save(out_path, format="JPEG", quality=jpeg_quality, optimize=True)
            new_img = bpy.data.images.load(out_path, check_existing=False)
            new_img.colorspace_settings.name = orig_cs
            new_img.pack()
            replace_image_in_materials(img, new_img)
            bpy.data.images.remove(img)
        elif changed:
            out_path = os.path.join(tmp_dir, f"{abs(hash(img.name))}_opt.png")
            pil_im.save(out_path, format="PNG", optimize=True)
            new_img = bpy.data.images.load(out_path, check_existing=False)
            new_img.colorspace_settings.name = orig_cs
            new_img.pack()
            replace_image_in_materials(img, new_img)
            bpy.data.images.remove(img)


def boost_emissive_materials(keywords, strength=2.6, fallback_color=None):
    """Ensure glowing lights/windows/engines pop cleanly in Godot Forward+ AGX."""
    for mat in bpy.data.materials:
        nm = mat.name.lower()
        if not any(k in nm for k in keywords):
            continue
        if not mat.use_nodes or not mat.node_tree:
            continue
        bsdf = None
        for n in mat.node_tree.nodes:
            if n.type == "BSDF_PRINCIPLED":
                bsdf = n
                break
        if bsdf is None:
            continue
        es = bsdf.inputs.get("Emission Strength")
        ec = bsdf.inputs.get("Emission Color")
        bc = bsdf.inputs.get("Base Color")
        if es is not None and es.default_value < strength:
            es.default_value = strength
        if ec is not None and not ec.is_linked:
            cur = tuple(ec.default_value[:3])
            if max(cur) < 0.05:
                if bc is not None and not bc.is_linked:
                    ec.default_value = (bc.default_value[0], bc.default_value[1], bc.default_value[2], 1.0)
                elif fallback_color is not None:
                    ec.default_value = (*fallback_color, 1.0)
                elif bc is not None and bc.is_linked:
                    mat.node_tree.links.new(bc.links[0].from_socket, ec)


def export_glb(filename):
    out_path = os.path.join(PROPS_DIR, filename)
    bpy.ops.export_scene.gltf(
        filepath=out_path,
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_normals=True,
        export_tangents=False,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_jpeg_quality=86,
        export_lights=False,
        export_cameras=False,
    )
    mb = os.path.getsize(out_path) / (1024.0 * 1024.0)
    polys = sum(len(o.data.polygons) for o in bpy.context.scene.objects if o.type == "MESH")
    b = get_scene_world_bounds()
    print(
        f"EXPORTED {filename:32s} | {mb:5.2f} MB | {polys:6d} polys | "
        f"dims=({b[1]-b[0]:.2f}, {b[3]-b[2]:.2f}, {b[5]-b[4]:.2f}) z=[{b[4]:.2f},{b[5]:.2f}]"
    )
    return out_path, mb


def recolor_yellow_paint(pil_img, target_hue_deg, sat_scale=1.0, val_scale=0.80):
    """Selectively recolor Anakin's weathered yellow Eta-2 paint panels to another Jedi livery
    while preserving 100% of grey durasteel panels, carbon scoring, dark cockpit trim & Republic markings."""
    im = pil_img.convert("RGB")
    px = im.load()
    w, h = im.size
    th = (target_hue_deg % 360.0) / 360.0
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
            hh, ss, vv = colorsys.rgb_to_hsv(rf, gf, bf)
            hdeg = hh * 360.0
            # Anakin yellow paint lives cleanly around H in [16..70] deg with noticeable saturation
            if 14.0 <= hdeg <= 74.0 and ss >= 0.18 and vv >= 0.14:
                # Smooth mask weight so edges against weathered grey don't alias
                hw = 1.0
                if hdeg < 24.0:
                    hw = (hdeg - 14.0) / 10.0
                elif hdeg > 62.0:
                    hw = (74.0 - hdeg) / 12.0
                sw = min(1.0, (ss - 0.18) / 0.16)
                wt = max(0.0, min(1.0, hw * sw))
                ns = max(0.0, min(1.0, ss * sat_scale))
                nv = max(0.0, min(1.0, vv * val_scale))
                nr, ng, nb = colorsys.hsv_to_rgb(th, ns, nv)
                or_ = int(round((rf * (1.0 - wt) + nr * wt) * 255.0))
                og_ = int(round((gf * (1.0 - wt) + ng * wt) * 255.0))
                ob_ = int(round((bf * (1.0 - wt) + nb * wt) * 255.0))
                px[x, y] = (max(0, min(255, or_)), max(0, min(255, og_)), max(0, min(255, ob_)))
    return im


def build_eta2_family():
    """Import SWBF2 Anakin Eta-2, optimize textures, export eta2_anakin.glb + 6 Jedi livery variants."""
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "06_eta2_swbf2", "06_eta2_swbf2.glb"))
    # Matches existing eta2_anakin.glb orientation (-Y nose in Blender = +Z in Godot, length 5.47 m)
    normalize_scene(rot_z_deg=0.0, target_axis="Y", target_size=5.47, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=85, max_orm_dim=1024)
    boost_emissive_materials(["engine"], strength=2.2, fallback_color=(0.35, 0.85, 1.0))
    export_glb("eta2_anakin.glb")

    # Find Skin base color image
    skin_img = None
    for mat in bpy.data.materials:
        if mat.name.lower() == "skin" and mat.use_nodes:
            for n in mat.node_tree.nodes:
                if n.type == "BSDF_PRINCIPLED":
                    bc = n.inputs.get("Base Color")
                    if bc and bc.is_linked and bc.links[0].from_node.type == "TEX_IMAGE":
                        skin_img = bc.links[0].from_node.image
                        break
    if skin_img is None:
        print("WARNING: Could not find Skin Base Color texture on 06_eta2_swbf2!")
        return

    tmp_dir = tempfile.mkdtemp(prefix="o66_eta2_")
    orig_path = os.path.join(tmp_dir, "skin_anakin.png")
    skin_img.filepath_raw = orig_path
    skin_img.file_format = "PNG"
    skin_img.save()
    base_pil = Image.open(orig_path).convert("RGB")

    variants = [
        ("eta2_obiwan.glb", 4.0, 1.08, 0.72),      # Obi-Wan Crimson Red
        ("eta2_ahsoka.glb", 344.0, 0.96, 0.66),    # Ahsoka Deep Burgundy
        ("eta2_mace.glb", 278.0, 0.90, 0.72),      # Mace Windu Amethyst Purple
        ("eta2_utapau.glb", 214.0, 1.08, 0.78),    # Republic Cobalt Blue
        ("eta2_mustafar.glb", 136.0, 0.96, 0.72),  # Consular Emerald Green
        ("eta2_yoda.glb", 88.0, 0.88, 0.78),       # Yoda Olive-Sage Green
    ]
    cur_skin_img = skin_img
    for fn, hue_deg, s_sc, v_sc in variants:
        recolored = recolor_yellow_paint(base_pil, hue_deg, s_sc, v_sc)
        out_jpg = os.path.join(tmp_dir, fn.replace(".glb", ".jpg"))
        recolored.save(out_jpg, format="JPEG", quality=84, optimize=True)
        new_img = bpy.data.images.load(out_jpg, check_existing=False)
        new_img.colorspace_settings.name = "sRGB"
        new_img.pack()
        replace_image_in_materials(cur_skin_img, new_img)
        bpy.data.images.remove(cur_skin_img)
        cur_skin_img = new_img
        export_glb(fn)


def extract_console_clusters_from_pack():
    """Find all 15 individual consoles inside 15_consoles.glb using fast pure-Python bmesh BFS,
    auto-detect front display direction, and export:
      - temple_security_console.glb (single-bay high-detail standing terminal, H=1.34 m)
      - venator_control_console.glb (seamless 3-bay Command Bridge console bank, W=3.24 m)
    """
    src_glb = os.path.join(RAW_DIR, "15_consoles", "15_consoles.glb")
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=src_glb)
    mesh_objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]

    comps = []
    for o in mesh_objs:
        bm = bmesh.new()
        bm.from_mesh(o.data)
        bm.verts.ensure_lookup_table()
        mw = o.matrix_world
        vis = [False] * len(bm.verts)
        for v in bm.verts:
            if vis[v.index]:
                continue
            q = deque([v])
            vis[v.index] = True
            xs, ys, zs = [], [], []
            fc = 0
            while q:
                cur = q.popleft()
                w = mw @ cur.co
                xs.append(w.x)
                ys.append(w.y)
                zs.append(w.z)
                fc += len(cur.link_faces)
                for e in cur.link_edges:
                    nb = e.other_vert(cur)
                    if not vis[nb.index]:
                        vis[nb.index] = True
                        q.append(nb)
            if fc > 0:
                comps.append([min(xs), max(xs), min(ys), max(ys), min(zs), max(zs), fc // 3])
        bm.free()

    margin = 0.025
    groups = []
    for c in comps:
        merged = False
        for g in groups:
            if not (c[1] + margin < g[0] or c[0] - margin > g[1] or c[3] + margin < g[2] or c[2] - margin > g[3]):
                g[0] = min(g[0], c[0]); g[1] = max(g[1], c[1])
                g[2] = min(g[2], c[2]); g[3] = max(g[3], c[3])
                g[4] = min(g[4], c[4]); g[5] = max(g[5], c[5])
                g[6] += c[6]
                merged = True
                break
        if not merged:
            groups.append(list(c))
    changed = True
    while changed:
        changed = False
        out = []
        for g in groups:
            did = False
            for o in out:
                if not (g[1] + margin < o[0] or g[0] - margin > o[1] or g[3] + margin < o[2] or g[2] - margin > o[3]):
                    o[0] = min(o[0], g[0]); o[1] = max(o[1], g[1])
                    o[2] = min(o[2], g[2]); o[3] = max(o[3], g[3])
                    o[4] = min(o[4], g[4]); o[5] = max(o[5], g[5])
                    o[6] += g[6]
                    did = True
                    changed = True
                    break
            if not did:
                out.append(g)
        groups = out

    groups.sort(key=lambda g: (round(g[2], 1), g[0]))
    print("=== 15_CONSOLES FULL CLUSTER TABLE ===")
    for i, g in enumerate(groups):
        print(
            f"  C{i:02d}: X=[{g[0]:+.3f},{g[1]:+.3f}] w={g[1]-g[0]:.3f} "
            f"Y=[{g[2]:+.3f},{g[3]:+.3f}] d={g[3]-g[2]:.3f} "
            f"Z=[{g[4]:+.3f},{g[5]:+.3f}] h={g[5]-g[4]:.3f} polys~={g[6]}"
        )

    def crop_and_export(x_min, x_max, y_min, y_max, out_fn, target_axis, target_size):
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=src_glb)
        pad = 0.015
        for o in list(bpy.context.scene.objects):
            if o.type != "MESH":
                continue
            mw = o.matrix_world
            bm = bmesh.new()
            bm.from_mesh(o.data)
            del_faces = []
            for f in bm.faces:
                wc = mw @ f.calc_center_median()
                if not (x_min - pad <= wc.x <= x_max + pad and y_min - pad <= wc.y <= y_max + pad):
                    del_faces.append(f)
            if del_faces:
                bmesh.ops.delete(bm, geom=del_faces, context="FACES")
            # Remove orphaned vertices
            orphan_v = [v for v in bm.verts if len(v.link_faces) == 0]
            if orphan_v:
                bmesh.ops.delete(bm, geom=orphan_v, context="VERTS")
            if len(bm.faces) == 0:
                bm.free()
                bpy.data.objects.remove(o, do_unlink=True)
            else:
                bm.to_mesh(o.data)
                bm.free()
                o.data.update()

        # Auto-detect front screen direction (front keyboard edge is lower Z than back screen top!)
        bpy.context.view_layer.update()
        b0 = get_scene_world_bounds()
        ymid = 0.5 * (b0[2] + b0[3])
        z_neg, z_pos = [], []
        for o in bpy.context.scene.objects:
            if o.type != "MESH":
                continue
            mw = o.matrix_world
            for v in o.data.vertices:
                w = mw @ v.co
                if w.z > b0[4] + 0.55 * (b0[5] - b0[4]):
                    if w.y < ymid:
                        z_neg.append(w.z)
                    else:
                        z_pos.append(w.z)
        avg_neg = sum(z_neg) / max(1, len(z_neg))
        avg_pos = sum(z_pos) / max(1, len(z_pos))
        # We want the tall display bezel on +Y (back) and sloped keyboard facing -Y Blender (= +Z Godot!)
        rot_z = 0.0 if avg_pos >= avg_neg else 180.0
        print(f"  {out_fn}: upper avg_z(-Y)={avg_neg:.3f}, avg_z(+Y)={avg_pos:.3f} -> rot_z={rot_z}")

        normalize_scene(rot_z_deg=rot_z, target_axis=target_axis, target_size=target_size, ground_z=0.0)
        optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=82, max_orm_dim=512)
        export_glb(out_fn)

    # Pick Row 0 tall standing consoles (height >= 0.55 m, y around -0.2..+0.2)
    tall_row = [g for g in groups if (g[5] - g[4]) >= 0.55 and g[2] < 0.4]
    tall_row.sort(key=lambda g: g[0])
    if len(tall_row) >= 4:
        # Single-bay standing tactical security console: richest console in tall_row (C00)
        c0 = tall_row[0]
        crop_and_export(c0[0], c0[1], c0[2], c0[3], "temple_security_console.glb", "Z", 1.32)
        # Wide 3-bay Command Bridge console bank: 3 adjacent standing consoles (C01, C02, C03)
        c1, c3 = tall_row[1], tall_row[3]
        crop_and_export(c1[0], c3[1], min(c1[2], c3[2]), max(c1[3], c3[3]), "venator_control_console.glb", "X", 3.56)
    else:
        print("ERROR: Expected >= 4 tall consoles in row 0, found:", len(tall_row))


def build_all_assets():
    # 1. ARC-170 Starfighter (nose -Y -> rotate 180 deg -> +Y Blender = -Z Godot, wingspan 13.6 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "01_arc170", "01_arc170.glb"))
    normalize_scene(rot_z_deg=180.0, target_axis="X", target_size=13.6, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    boost_emissive_materials(["glow"], strength=3.0)
    export_glb("arc170_starfighter.glb")

    # 2. LAAT/i Gunship Escort (nose -Y -> rotate 180 deg -> +Y Blender = -Z Godot, wingspan 17.4 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "03_laat", "03_laat.glb"))
    normalize_scene(rot_z_deg=180.0, target_axis="X", target_size=17.4, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    boost_emissive_materials(["slit", "turbine"], strength=1.8)
    export_glb("laat_gunship_escort.glb")

    # 3. Munificent-Class CIS Star Frigate (bow -Y -> rotate 180 deg -> +Y Blender = -Z Godot, length 100 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "04_munificent", "04_munificent.glb"))
    normalize_scene(rot_z_deg=180.0, target_axis="Y", target_size=100.0, center_z=True)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=82, max_orm_dim=512)
    boost_emissive_materials(["window", "bridge_window"], strength=2.6, fallback_color=(0.75, 0.90, 1.0))
    boost_emissive_materials(["engine", "thruster"], strength=4.2, fallback_color=(1.0, 0.42, 0.16))
    export_glb("munificent_frigate.glb")

    # 4. SWBF2 Eta-2 Actis Interceptor + 6 Jedi Livery Variants
    build_eta2_family()

    # 5a. Clean Flying XJ-6 Coruscant Airspeeder (nose -Y -> rotate 180 -> -Z Godot, length 5.5 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "09_xj6_speeder", "09_xj6_speeder.glb"))
    normalize_scene(rot_z_deg=180.0, target_axis="Y", target_size=5.50, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    boost_emissive_materials(["headlight"], strength=5.0, fallback_color=(1.0, 0.94, 0.72))
    boost_emissive_materials(["taillight"], strength=5.0, fallback_color=(1.0, 0.22, 0.12))
    export_glb("coruscant_xj6_speeder.glb")

    # 5b. Crashed XJ-6 Airspeeder Wreckage on Coruscant Temple Terrace
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "09_xj6_speeder", "09_xj6_speeder.glb"))
    normalize_scene(rot_z_deg=180.0, pitch_x_deg=-9.5, roll_y_deg=8.5, target_axis="Y", target_size=4.55, ground_z=-0.04)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=85, max_orm_dim=1024)
    boost_emissive_materials(["headlight"], strength=2.2, fallback_color=(1.0, 0.72, 0.32))
    boost_emissive_materials(["taillight"], strength=2.4, fallback_color=(1.0, 0.24, 0.08))
    export_glb("temple_crashed_speeder.glb")

    # 6. GNK Gonk Power Droid (front indicator panel already +Y = -Z Godot, height 1.14 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "11_gonk_droid", "11_gonk_droid.glb"))
    normalize_scene(rot_z_deg=0.0, target_axis="Z", target_size=1.14, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    boost_emissive_materials(["red_emissive"], strength=4.2, fallback_color=(1.0, 0.16, 0.10))
    boost_emissive_materials(["yellow_emissive"], strength=3.8, fallback_color=(1.0, 0.80, 0.18))
    export_glb("droid_gonk.glb")

    # 7. MSE-6 Mouse Droid (raw length along X -> rotate 90 deg -> length along Y, 0.46 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "12_mouse_droid", "12_mouse_droid.glb"))
    normalize_scene(rot_z_deg=90.0, target_axis="Y", target_size=0.46, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    export_glb("droid_mouse.glb")

    # 8. JN-66 Jedi Archives Analysis Droid (head optics -Y -> rotate 180 -> +Y = -Z Godot, height 1.12 m)
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "13_jn66_droid", "13_jn66_droid.glb"))
    normalize_scene(rot_z_deg=180.0, target_axis="Z", target_size=1.12, ground_z=0.0)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=1024)
    export_glb("droid_jn66_archive.glb")

    # 9. Hero Open Jedi Holocron (extract ONLY holocron_opened_*, diameter 0.34 m, centered)
    # Keep Decronn's authored PBR bronze filigree + glowing blue core textures intact!
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "14_holocron", "14_holocron.glb"))
    for o in list(bpy.context.scene.objects):
        if o.type == "MESH" and "opened" not in o.name.lower():
            bpy.data.objects.remove(o, do_unlink=True)
    normalize_scene(rot_z_deg=0.0, target_axis="Z", target_size=0.34, center_z=True)
    optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=512)
    export_glb("jedi_holocron_hero.glb")

    # 10. Imperial / Republic Consoles Pack -> Single-bay Tactical + Wide 3-bay Bridge Bank
    extract_console_clusters_from_pack()


def render_contact_sheet():
    """Render a crisp 4x3 studio preview contact sheet of all exported Sketchfab GLBs."""
    items = [
        ("arc170_starfighter.glb", "1. ARC-170 Starfighter"),
        ("laat_gunship_escort.glb", "2. LAAT/i Gunship Escort"),
        ("munificent_frigate.glb", "3. Munificent CIS Frigate"),
        ("eta2_anakin.glb", "4a. SWBF2 Eta-2 (Anakin)"),
        ("eta2_obiwan.glb", "4b. SWBF2 Eta-2 (Obi-Wan)"),
        ("eta2_mace.glb", "4c. SWBF2 Eta-2 (Mace)"),
        ("coruscant_xj6_speeder.glb", "5. XJ-6 Airspeeder"),
        ("droid_gonk.glb", "6. GNK Gonk Droid"),
        ("droid_mouse.glb", "7. MSE-6 Mouse Droid"),
        ("droid_jn66_archive.glb", "8. JN-66 Archive Droid"),
        ("jedi_holocron_hero.glb", "9. Hero Jedi Holocron"),
        ("venator_control_console.glb", "10. Bridge 3-Bay Console"),
    ]
    tmp_dir = tempfile.mkdtemp(prefix="o66_sheet_")
    tiles = []
    for fn, label in items:
        reset_scene()
        p = os.path.join(PROPS_DIR, fn)
        bpy.ops.import_scene.gltf(filepath=p)
        b = get_scene_world_bounds()
        cx = 0.5 * (b[0] + b[1])
        cy = 0.5 * (b[2] + b[3])
        cz = 0.5 * (b[4] + b[5])
        rad = max(0.25, 0.5 * math.sqrt((b[1]-b[0])**2 + (b[3]-b[2])**2 + (b[5]-b[4])**2))

        # Studio 3-point light + dark slate world
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = 480
        scene.render.resolution_y = 320
        scene.render.film_transparent = False
        world = bpy.data.worlds.new("StudioWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs[0].default_value = (0.045, 0.055, 0.075, 1.0)
            bg.inputs[1].default_value = 0.9

        # Key, Fill, Rim Sun/Area lights
        for lname, rot_deg, energy, col in [
            ("Key", (55, 0, -35), 4.0, (1.0, 0.96, 0.90)),
            ("Fill", (40, 0, 140), 1.8, (0.68, 0.84, 1.0)),
            ("Rim", (70, 0, 210), 2.5, (0.85, 0.92, 1.0)),
        ]:
            ld = bpy.data.lights.new(lname, type="SUN")
            ld.energy = energy
            ld.color = col
            lo = bpy.data.objects.new(lname, ld)
            lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
            scene.collection.objects.link(lo)

        # Camera from front-right 3/4 (+Y is forward for ships/droids, -Y is front for consoles/eta2)
        cam_d = bpy.data.cameras.new("Cam")
        cam_d.lens = 42.0
        cam_o = bpy.data.objects.new("Cam", cam_d)
        scene.collection.objects.link(cam_o)
        scene.camera = cam_o

        # Position camera on the front-3/4 side so noses/fronts face toward viewer
        y_sign = -1.0 if ("console" in fn or "eta2" in fn) else 1.0
        cam_pos = mathutils.Vector((cx + rad * 1.45, cy + y_sign * rad * 1.85, cz + rad * 0.78))
        target = mathutils.Vector((cx, cy, cz))
        cam_o.location = cam_pos
        direction = target - cam_pos
        cam_o.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        tile_path = os.path.join(tmp_dir, fn.replace(".glb", ".png"))
        scene.render.filepath = tile_path
        bpy.ops.render.render(write_still=True)
        tiles.append((tile_path, label))

    # Also render temple_security_console.glb separately for sanity check
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=os.path.join(PROPS_DIR, "temple_security_console.glb"))
    b = get_scene_world_bounds()
    cx, cy, cz = 0.5*(b[0]+b[1]), 0.5*(b[2]+b[3]), 0.5*(b[4]+b[5])
    rad = max(0.25, 0.5*math.sqrt((b[1]-b[0])**2+(b[3]-b[2])**2+(b[5]-b[4])**2))
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 480
    scene.render.resolution_y = 320
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes.get("Background").inputs[0].default_value = (0.045, 0.055, 0.075, 1.0)
    ld = bpy.data.lights.new("Key", type="SUN"); ld.energy = 4.0
    lo = bpy.data.objects.new("Key", ld); lo.rotation_euler = (math.radians(55), 0, math.radians(-35))
    scene.collection.objects.link(lo)
    cam_d = bpy.data.cameras.new("Cam"); cam_d.lens = 42.0
    cam_o = bpy.data.objects.new("Cam", cam_d); scene.collection.objects.link(cam_o); scene.camera = cam_o
    cam_o.location = mathutils.Vector((cx + rad * 1.45, cy - rad * 1.85, cz + rad * 0.72))
    cam_o.rotation_euler = (mathutils.Vector((cx, cy, cz)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
    sec_path = os.path.join(tmp_dir, "temple_security_console.png")
    scene.render.filepath = sec_path
    bpy.ops.render.render(write_still=True)

    # Stitch 4x3 grid + strip for security console
    tw, th = 480, 320
    sheet = Image.new("RGB", (tw * 4, th * 3), (12, 15, 22))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 18)
    except Exception:
        font = ImageFont.load_default()
    for idx, (tp, label) in enumerate(tiles):
        r, c = idx // 4, idx % 4
        im = Image.open(tp).convert("RGB")
        sheet.paste(im, (c * tw, r * th))
        draw.rectangle([c * tw + 6, r * th + 6, c * tw + 290, r * th + 34], fill=(10, 12, 18))
        draw.text((c * tw + 12, r * th + 10), label, fill=(235, 212, 178), font=font)

    out_sheet = os.path.join(SCRATCH_DIR, "v1380_blender_contact_sheet.png")
    sheet.save(out_sheet)
    # Also save security console inset check
    Image.open(sec_path).save(os.path.join(SCRATCH_DIR, "v1380_security_console_check.png"))
    print("CONTACT SHEET SAVED:", out_sheet)


def render_fix_strip():
    """Fast 4-tile studio check for recolored Eta-2 liveries, fixed Jedi Holocron & resized Bridge Console."""
    items = [
        ("eta2_obiwan.glb", "Obi-Wan Eta-2 (Crimson)"),
        ("eta2_mace.glb", "Mace Eta-2 (Amethyst)"),
        ("eta2_utapau.glb", "Utapau Eta-2 (Cobalt)"),
        ("jedi_holocron_hero.glb", "Hero Jedi Holocron (Fixed)"),
    ]
    tmp_dir = tempfile.mkdtemp(prefix="o66_fix_")
    tw, th = 480, 320
    sheet = Image.new("RGB", (tw * 2, th * 2), (12, 15, 22))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 18)
    except Exception:
        font = ImageFont.load_default()
    for idx, (fn, label) in enumerate(items):
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=os.path.join(PROPS_DIR, fn))
        b = get_scene_world_bounds()
        cx, cy, cz = 0.5*(b[0]+b[1]), 0.5*(b[2]+b[3]), 0.5*(b[4]+b[5])
        rad = max(0.18, 0.5*math.sqrt((b[1]-b[0])**2+(b[3]-b[2])**2+(b[5]-b[4])**2))
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.resolution_x = tw
        scene.render.resolution_y = th
        world = bpy.data.worlds.new("StudioWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        if bg:
            bg.inputs[0].default_value = (0.045, 0.055, 0.075, 1.0)
            bg.inputs[1].default_value = 0.9
        for lname, rot_deg, energy, col in [
            ("Key", (55, 0, -35), 4.0, (1.0, 0.96, 0.90)),
            ("Fill", (40, 0, 140), 1.8, (0.68, 0.84, 1.0)),
        ]:
            ld = bpy.data.lights.new(lname, type="SUN"); ld.energy = energy; ld.color = col
            lo = bpy.data.objects.new(lname, ld); lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
            scene.collection.objects.link(lo)
        cam_d = bpy.data.cameras.new("Cam"); cam_d.lens = 42.0
        cam_o = bpy.data.objects.new("Cam", cam_d); scene.collection.objects.link(cam_o); scene.camera = cam_o
        y_sign = -1.0 if "eta2" in fn else 1.0
        cam_o.location = mathutils.Vector((cx + rad * 1.45, cy + y_sign * rad * 1.85, cz + rad * 0.78))
        cam_o.rotation_euler = (mathutils.Vector((cx, cy, cz)) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        tp = os.path.join(tmp_dir, f"fix_{idx}.png")
        scene.render.filepath = tp
        bpy.ops.render.render(write_still=True)
        r, c = idx // 2, idx % 2
        sheet.paste(Image.open(tp).convert("RGB"), (c * tw, r * th))
        draw.rectangle([c * tw + 6, r * th + 6, c * tw + 290, r * th + 34], fill=(10, 12, 18))
        draw.text((c * tw + 12, r * th + 10), label, fill=(235, 212, 178), font=font)
    out = os.path.join(SCRATCH_DIR, "v1380_blender_fix_strip.png")
    sheet.save(out)
    print("FIX STRIP SAVED:", out)


if __name__ == "__main__":
    if "--fast-fix" in sys.argv:
        # Re-export the texture-optimized / recolored / holocron / console assets cleanly
        reset_scene()
        bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "04_munificent", "04_munificent.glb"))
        normalize_scene(rot_z_deg=180.0, target_axis="Y", target_size=100.0, center_z=True)
        optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=80, max_orm_dim=512)
        boost_emissive_materials(["window", "bridge_window"], strength=2.6, fallback_color=(0.75, 0.90, 1.0))
        boost_emissive_materials(["engine", "thruster"], strength=4.2, fallback_color=(1.0, 0.42, 0.16))
        export_glb("munificent_frigate.glb")

        build_eta2_family()

        reset_scene()
        bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "11_gonk_droid", "11_gonk_droid.glb"))
        normalize_scene(rot_z_deg=0.0, target_axis="Z", target_size=1.14, ground_z=0.0)
        optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=84, max_orm_dim=512)
        boost_emissive_materials(["red_emissive"], strength=4.2, fallback_color=(1.0, 0.16, 0.10))
        boost_emissive_materials(["yellow_emissive"], strength=3.8, fallback_color=(1.0, 0.80, 0.18))
        export_glb("droid_gonk.glb")

        reset_scene()
        bpy.ops.import_scene.gltf(filepath=os.path.join(RAW_DIR, "14_holocron", "14_holocron.glb"))
        for o in list(bpy.context.scene.objects):
            if o.type == "MESH" and "opened" not in o.name.lower():
                bpy.data.objects.remove(o, do_unlink=True)
        normalize_scene(rot_z_deg=0.0, target_axis="Z", target_size=0.34, center_z=True)
        optimize_images(max_dim=1024, jpeg_color=True, jpeg_quality=86, max_orm_dim=512)
        export_glb("jedi_holocron_hero.glb")

        extract_console_clusters_from_pack()
        render_fix_strip()
    else:
        build_all_assets()
        render_contact_sheet()
