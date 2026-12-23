"""Order 66: Fall of the Temple (v1.3.0) — Film-Reference VR Hands Pipeline.

Extracts 4 rigged, 22-bone forearm + gauntlet + 5-finger VR hand GLBs directly from
our AAA character assets:
  - assets/characters/vr_hands/vr_hand_trooper_r.glb  (from clone_501st.glb)
  - assets/characters/vr_hands/vr_hand_trooper_l.glb  (from clone_501st.glb)
  - assets/characters/vr_hands/vr_hand_jedi_r.glb     (from jedi_body_male.glb)
  - assets/characters/vr_hands/vr_hand_jedi_l.glb     (from jedi_body_male.glb)

Canonical exported coordinate convention (after Blender glTF export (x,y,z)_B -> (x,z,-y)_G):
  - Origin (0, 0, 0) : Grip center inside the cupped palm (weapons attach at identity)
  - Godot -Z (B +Y)  : Fingers & forearm pointing forward toward target
  - Godot +Y (B +Z)  : Radial / thumb edge pointing up (authentic pistol/hilt grip)
  - Godot +X (B +X)  : Dorsal (back) of Right Hand / Palm (inner face) of Left Hand

Also renders _renders/vr_hands_audit.png showing curled Right Clone + DC-15S and
curled Right Jedi + Guardian Lightsaber hilt for visual sign-off before Godot.
"""

from __future__ import annotations

import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
CLONE_GLB = ROOT / "assets" / "characters" / "clone_501st.glb"
JEDI_GLB = ROOT / "assets" / "characters" / "jedi_body_male.glb"
DC15S_GLB = ROOT / "assets" / "weapons" / "dc15s_blaster.glb"
HILT_GLB = ROOT / "assets" / "weapons" / "hilt_guardian.glb"
OUT_DIR = ROOT / "assets" / "characters" / "vr_hands"
OUT_RENDER = ROOT / "_renders" / "vr_hands_audit.png"

MAX_HAND_MB = 3.5
FINGER_NAMES = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def keep_bone_names(side: str) -> set[str]:
    names = {f"{side}ForeArm", f"{side}Hand"}
    for fn in FINGER_NAMES:
        for i in range(1, 5):
            names.add(f"{side}Hand{fn}{i}")
    return names


def make_inner_cap_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="VR_Forearm_InnerCap")
    mat.use_nodes = True
    bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (0.010, 0.011, 0.014, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.98
        bsdf.inputs["Metallic"].default_value = 0.0
    return mat


def compute_canonical_transform(arm: bpy.types.Object, side: str) -> tuple[Matrix, Vector, Vector, Vector]:
    """Compute rigid transform mapping the arm/hand into canonical grip-center space.

    Returns (M_to_canonical, fa_head_world, hand_head_world, arm_fwd_world).
    """
    mw = arm.matrix_world
    b = arm.data.bones
    fa_h = mw @ b[f"{side}ForeArm"].head_local
    h_h = mw @ b[f"{side}Hand"].head_local
    idx1 = mw @ b[f"{side}HandIndex1"].head_local
    pnk1 = mw @ b[f"{side}HandPinky1"].head_local
    mid1 = mw @ b[f"{side}HandMiddle1"].head_local

    fwd_hand = (mid1 - h_h).normalized()
    fwd_arm = (h_h - fa_h).normalized()
    fwd_y = (fwd_hand * 0.72 + fwd_arm * 0.28).normalized()

    raw_up = (idx1 - pnk1).normalized()
    up_z = (raw_up - fwd_y * raw_up.dot(fwd_y)).normalized()

    # Right-handed frame: det([x_axis, fwd_y, up_z]) == +1
    # Right hand: x_axis = dorsal (+X), palm = -X
    # Left hand : x_axis = palm (+X), dorsal = -X
    x_axis = fwd_y.cross(up_z).normalized()
    up_z = x_axis.cross(fwd_y).normalized()

    palm_dir = -x_axis if side == "Right" else x_axis
    # Place origin at the center of the cupped palm (where pistol grip / hilt centerline sits).
    grip_center = h_h + fwd_hand * 0.044 + palm_dir * 0.032 + up_z * 0.008

    rot_cols = Matrix((
        (x_axis.x, fwd_y.x, up_z.x, 0.0),
        (x_axis.y, fwd_y.y, up_z.y, 0.0),
        (x_axis.z, fwd_y.z, up_z.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    rot_inv = rot_cols.transposed()
    m_canon = rot_inv @ Matrix.Translation(-grip_center)
    return m_canon, fa_h, h_h, fwd_arm


def trim_and_cap_mesh(
    obj: bpy.types.Object,
    arm: bpy.types.Object,
    keep_bones: set[str],
    hand_head_w: Vector,
    arm_fwd_w: Vector,
    cut_dist_behind_wrist: float,
    cap_mat: bpy.types.Material,
    arm_radius_guard: float = 0.14,
) -> int:
    """Keep only faces belonging to the forearm/hand/fingers and close the open cuff edge."""
    # Ensure mesh is in world space before slicing
    obj_mw = obj.matrix_world.copy()
    if obj_mw != Matrix.Identity(4):
        obj.data.transform(obj_mw)
        obj.matrix_world = Matrix.Identity(4)

    vg_names = [vg.name for vg in obj.vertex_groups]
    keep_vg_indices = {i for i, n in enumerate(vg_names) if n in keep_bones}
    if not keep_vg_indices:
        return 0

    # Identify vertices weighted predominantly to the kept arm bones AND within cut distance
    fa_head_w = arm.matrix_world @ arm.data.bones[f"{'Right' if 'RightForeArm' in keep_bones else 'Left'}ForeArm"].head_local
    fa_len = (hand_head_w - fa_head_w).length
    keep_vert_flags = [False] * len(obj.data.vertices)
    for v in obj.data.vertices:
        w_keep = 0.0
        w_total = 0.0
        for g in v.groups:
            w_total += g.weight
            if g.group in keep_vg_indices:
                w_keep += g.weight
        if w_total > 1e-4 and (w_keep / w_total) >= 0.45:
            proj = (v.co - hand_head_w).dot(arm_fwd_w)
            # Distance from forearm axis segment to prevent keeping stray chest/hip cloth fragments
            t_seg = max(-fa_len - 0.06, min(0.20, proj))
            c_pt = hand_head_w + arm_fwd_w * t_seg
            if proj >= -(cut_dist_behind_wrist + 0.08) and (v.co - c_pt).length <= arm_radius_guard:
                keep_vert_flags[v.index] = True

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    # Keep faces where ALL vertices pass keep_vert_flags (clean seam with no stretched shoulder triangles)
    del_faces = [f for f in bm.faces if not all(keep_vert_flags[v.index] for v in f.verts)]
    if del_faces:
        bmesh.ops.delete(bm, geom=del_faces, context="FACES")

    # Delete isolated orphan vertices
    orphan_verts = [v for v in bm.verts if not v.link_faces]
    if orphan_verts:
        bmesh.ops.delete(bm, geom=orphan_verts, context="VERTS")

    if len(bm.faces) == 0:
        bm.free()
        return 0

    # Clean planar bisection cut at exact cut_dist_behind_wrist (eliminates sawtooth cuff triangles)
    plane_co = hand_head_w - arm_fwd_w * cut_dist_behind_wrist
    bmesh.ops.bisect_plane(
        bm,
        geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
        plane_co=plane_co,
        plane_no=arm_fwd_w,
        clear_inner=True,
        use_snap_center=False,
    )
    orphan_verts = [v for v in bm.verts if not v.link_faces]
    if orphan_verts:
        bmesh.ops.delete(bm, geom=orphan_verts, context="VERTS")
    if len(bm.faces) == 0:
        bm.free()
        return 0

    # Keep only the largest connected arm/hand component (plus hand plates/gloves close to palm)
    bm.verts.ensure_lookup_table()
    visited = set()
    comps: list[list[bmesh.types.BMVert]] = []
    for v in bm.verts:
        if v in visited:
            continue
        stack = [v]
        visited.add(v)
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for e in cur.link_edges:
                nb = e.other_vert(cur)
                if nb not in visited:
                    visited.add(nb)
                    stack.append(nb)
        comps.append(comp)
    tiny = [v for comp in comps if len(comp) < 25 for v in comp]
    if tiny:
        bmesh.ops.delete(bm, geom=tiny, context="VERTS")

    # Cap any open proximal forearm boundary loops (verts near cut plane) with a recessed dark cap
    bm.edges.ensure_lookup_table()
    bm.verts.ensure_lookup_table()
    boundary_edges = [e for e in bm.edges if e.is_boundary]
    prox_edges = []
    for e in boundary_edges:
        p0 = (e.verts[0].co - hand_head_w).dot(arm_fwd_w)
        p1 = (e.verts[1].co - hand_head_w).dot(arm_fwd_w)
        if p0 < -cut_dist_behind_wrist + 0.065 and p1 < -cut_dist_behind_wrist + 0.065:
            prox_edges.append(e)

    # Group connected proximal boundary edges into loops and cap each closed/mostly-closed loop
    cap_slot = len(obj.data.materials)
    if prox_edges:
        adj_e: dict[bmesh.types.BMVert, list[bmesh.types.BMEdge]] = {}
        for e in prox_edges:
            adj_e.setdefault(e.verts[0], []).append(e)
            adj_e.setdefault(e.verts[1], []).append(e)
        seen_e = set()
        capped_any = False
        forearm_vg_name = "RightForeArm" if "RightForeArm" in keep_bones else "LeftForeArm"
        d_layer = bm.verts.layers.deform.verify()
        fa_vg_idx = obj.vertex_groups[forearm_vg_name].index if forearm_vg_name in obj.vertex_groups else -1
        for start_e in prox_edges:
            if start_e in seen_e:
                continue
            loop_verts = set()
            loop_edges = []
            stack = [start_e]
            seen_e.add(start_e)
            while stack:
                ce = stack.pop()
                loop_edges.append(ce)
                for cv in ce.verts:
                    loop_verts.add(cv)
                    for ne in adj_e.get(cv, []):
                        if ne not in seen_e:
                            seen_e.add(ne)
                            stack.append(ne)
            if len(loop_verts) >= 6:
                center = sum((v.co for v in loop_verts), Vector((0.0, 0.0, 0.0))) / float(len(loop_verts))
                # Slightly recess inward toward wrist so cap never Z-fights the cuff rim
                c_vert = bm.verts.new(center + arm_fwd_w * 0.012)
                if fa_vg_idx >= 0:
                    c_vert[d_layer][fa_vg_idx] = 1.0
                for ce in loop_edges:
                    try:
                        f = bm.faces.new((ce.verts[1], ce.verts[0], c_vert))
                        f.material_index = cap_slot
                        f.smooth = False
                        capped_any = True
                    except ValueError:
                        pass
        if capped_any:
            obj.data.materials.append(cap_mat)

    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()

    # Remove vertex groups outside keep_bones and renormalize every vertex to sum=1.0
    for vg in list(obj.vertex_groups):
        if vg.name not in keep_bones:
            obj.vertex_groups.remove(vg)

    keep_map = {vg.name: vg for vg in obj.vertex_groups}
    for v in obj.data.vertices:
        pairs = [(keep_map[obj.vertex_groups[g.group].name], g.weight) for g in v.groups if g.weight > 1e-5]
        if not pairs:
            continue
        pairs.sort(key=lambda kv: kv[1], reverse=True)
        pairs = pairs[:4]
        tot = sum(w for _, w in pairs) or 1.0
        for vg, w in pairs:
            vg.add([v.index], w / tot, "REPLACE")

    return len(obj.data.faces) if hasattr(obj.data, "faces") else len(obj.data.polygons)


def extract_vr_hand(
    src_glb: Path,
    out_glb: Path,
    side: str,
    allowed_mesh_prefixes: tuple[str, ...],
    cut_dist_behind_wrist: float,
    arm_radius_guard: float = 0.14,
) -> dict:
    reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(src_glb))
    bpy.context.view_layer.update()

    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError(f"No armature found in {src_glb}")
    arm = arms[0]
    m_canon, _, hand_head_w, arm_fwd_w = compute_canonical_transform(arm, side)
    keep_bones = keep_bone_names(side)
    cap_mat = make_inner_cap_material()

    # Remove unrelated meshes (helmet, torso, legs, outer bell-sleeve robe, helper icosphere)
    kept_meshes: list[bpy.types.Object] = []
    for obj in list(bpy.data.objects):
        if obj.type != "MESH":
            continue
        if not any(obj.name.startswith(pref) for pref in allowed_mesh_prefixes):
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        n_polys = trim_and_cap_mesh(
            obj,
            arm,
            keep_bones,
            hand_head_w,
            arm_fwd_w,
            cut_dist_behind_wrist=cut_dist_behind_wrist,
            cap_mat=cap_mat,
            arm_radius_guard=arm_radius_guard,
        )
        if n_polys == 0:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        kept_meshes.append(obj)

    if not kept_meshes:
        raise RuntimeError(f"No hand/forearm geometry survived for {out_glb.name}")

    # Apply canonical grip transform to meshes (pure rigid transform preserves normals!)
    for obj in kept_meshes:
        obj.data.transform(m_canon)
        obj.matrix_world = Matrix.Identity(4)
        obj.data.update()
        # Drop any unused material slots (e.g. if Clone armor decals aren't on forearm)
        used_slots = {p.material_index for p in obj.data.polygons}
        for si in range(len(obj.data.materials) - 1, -1, -1):
            if si not in used_slots:
                obj.data.materials.pop(index=si)

    # Clear arm world transform, prune to exact 22 bones, and transform EditBones by m_canon
    arm_mw = arm.matrix_world.copy()
    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    ebones = arm.data.edit_bones
    for eb in list(ebones):
        if eb.name not in keep_bones:
            ebones.remove(eb)
    forearm_eb = ebones[f"{side}ForeArm"]
    forearm_eb.parent = None
    full_m = m_canon @ arm_mw
    for eb in ebones:
        eb.transform(full_m, scale=True, roll=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.matrix_world = Matrix.Identity(4)
    arm.name = f"VRHandRig_{side}"
    arm.data.name = f"VRHandRig_{side}"

    # Re-bind parent & armature modifier cleanly
    for obj in kept_meshes:
        obj.parent = arm
        for mod in list(obj.modifiers):
            if mod.type == "ARMATURE":
                mod.object = arm
                mod.use_vertex_groups = True

    # Purge orphaned materials, images, meshes before exporting so GLB is lean
    for _ in range(3):
        bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)

    # Downscale embedded textures slightly (<= 512px) on VR hand GLBs so each hand stays tiny on Quest 3
    for img in bpy.data.images:
        if img.source == "FILE" and (img.size[0] > 512 or img.size[1] > 512):
            max_dim = max(img.size[0], img.size[1])
            scale = 512.0 / float(max_dim)
            nw = max(16, int(round(img.size[0] * scale)))
            nh = max(16, int(round(img.size[1] * scale)))
            img.scale(nw, nh)
            img.pack()

    bpy.context.view_layer.update()
    total_verts = sum(len(o.data.vertices) for o in kept_meshes)
    total_tris = sum(sum(max(0, len(p.vertices) - 2) for p in o.data.polygons) for o in kept_meshes)
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in kept_meshes:
        for v in o.data.vertices:
            mn.x, mn.y, mn.z = min(mn.x, v.co.x), min(mn.y, v.co.y), min(mn.z, v.co.z)
            mx.x, mx.y, mx.z = max(mx.x, v.co.x), max(mx.y, v.co.y), max(mx.z, v.co.z)

    bpy.ops.object.select_all(action="DESELECT")
    arm.select_set(True)
    for o in kept_meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = arm

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=False,
        export_yup=True,
        export_skins=True,
        export_all_influences=False,
        export_normals=True,
        export_texcoords=True,
        export_materials="EXPORT",
        export_animations=False,
    )
    size_mb = out_glb.stat().st_size / (1024.0 * 1024.0)
    info = {
        "file": out_glb.name,
        "bones": len(arm.data.bones),
        "meshes": [o.name for o in kept_meshes],
        "verts": total_verts,
        "tris": total_tris,
        "size_mb": round(size_mb, 3),
        "bbox_min": [round(c, 4) for c in mn],
        "bbox_max": [round(c, 4) for c in mx],
    }
    print(f"[VR HAND] {info}")
    if size_mb > MAX_HAND_MB:
        raise RuntimeError(f"{out_glb.name} exceeds {MAX_HAND_MB} MB: {size_mb:.3f} MB")
    return info


def pose_hand_grip_blender(arm: bpy.types.Object, side: str, trigger_curl: float, grip_curl: float) -> None:
    """Pose fingers wrapped cleanly around a weapon grip/hilt centered at (0,0,0)."""
    palm_in = Vector((-1.0, 0.0, 0.0)) if side == "Right" else Vector((1.0, 0.0, 0.0))
    mirror = -1.0 if side == "Left" else 1.0
    pbones = arm.pose.bones
    bones = arm.data.bones
    for fn in FINGER_NAMES:
        for i in range(1, 4):
            bn = f"{side}Hand{fn}{i}"
            cn = f"{side}Hand{fn}{i + 1}"
            if bn not in pbones or cn not in bones:
                continue
            pb = pbones[bn]
            bone_dir = (bones[cn].head_local - bones[bn].head_local).normalized()
            if fn == "Thumb":
                t_in = Vector((-0.78 * mirror, 0.35, -0.52)).normalized()
                w_axis = bone_dir.cross(t_in).normalized()
                ang = (0.42 if i == 1 else 0.55 if i == 2 else 0.35) * grip_curl
            else:
                w_axis = bone_dir.cross(palm_in).normalized()
                c_val = trigger_curl if fn == "Index" else grip_curl
                ang = (0.98 if i == 1 else 1.18 if i == 2 else 0.85) * c_val
            local_axis = (bones[bn].matrix_local.to_3x3().inverted() @ w_axis).normalized()
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion(local_axis, ang)
    bpy.context.view_layer.update()


def render_audit_sheet() -> None:
    """Render side-by-side Blender EEVEE close-up audit of Right Clone + DC-15S and Right Jedi + Hilt."""
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 1600
    scene.render.resolution_y = 800
    scene.render.film_transparent = False
    world = bpy.data.worlds.new("AuditWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.035, 0.045, 0.072, 1.0)
        bg.inputs["Strength"].default_value = 0.8

    # Clone Right + DC-15S at X = -0.34 (angled cleanly toward viewer)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_trooper_r.glb"))
    c_objs = [o for o in bpy.data.objects if o not in before]
    c_arm = next(o for o in c_objs if o.type == "ARMATURE")
    c_root = bpy.data.objects.new("CloneRoot", None)
    scene.collection.objects.link(c_root)
    c_root.location = Vector((-0.34, 0.0, 0.0))
    c_root.rotation_euler = (0.0, 0.0, math.radians(-30.0))
    for o in c_objs:
        if o.parent is None:
            o.parent = c_root
    pose_hand_grip_blender(c_arm, "Right", trigger_curl=0.52, grip_curl=0.95)

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(DC15S_GLB))
    for o in bpy.data.objects:
        if o not in before and o.parent is None:
            o.parent = c_root

    # Jedi Right + Guardian Hilt (-24 deg X tilt) at X = +0.32 (angled cleanly toward viewer)
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(OUT_DIR / "vr_hand_jedi_r.glb"))
    j_objs = [o for o in bpy.data.objects if o not in before]
    j_arm = next(o for o in j_objs if o.type == "ARMATURE")
    j_root = bpy.data.objects.new("JediRoot", None)
    scene.collection.objects.link(j_root)
    j_root.location = Vector((0.32, 0.0, 0.0))
    j_root.rotation_euler = (0.0, 0.0, math.radians(30.0))
    for o in j_objs:
        if o.parent is None:
            o.parent = j_root
    pose_hand_grip_blender(j_arm, "Right", trigger_curl=0.95, grip_curl=0.98)

    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(HILT_GLB))
    for o in bpy.data.objects:
        if o not in before and o.parent is None:
            o.parent = j_root
            o.location = Vector((0.0, 0.012, 0.0))
            o.rotation_euler = (math.radians(-24.0), 0.0, 0.0)

    # Studio 3-point lighting
    def add_light(name: str, loc: tuple[float, float, float], rot_deg: tuple[float, float, float], energy: float, col):
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.size = 1.1
        ld.color = col
        lo = bpy.data.objects.new(name=name, object_data=ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)

    add_light("Key", (-0.6, 1.1, 1.0), (48, 0, -145), 16.0, (1.0, 0.95, 0.88))
    add_light("Fill", (1.0, 0.8, 0.5), (65, 0, 140), 10.0, (0.76, 0.85, 1.0))
    add_light("Rim", (0.0, -0.8, 0.6), (110, 0, 0), 9.0, (0.45, 0.72, 1.0))

    cam_d = bpy.data.cameras.new("Cam")
    cam_d.lens = 45.0
    cam = bpy.data.objects.new("Cam", cam_d)
    scene.collection.objects.link(cam)
    cam.location = Vector((0.0, 0.85, 0.22))
    tgt = Vector((0.0, 0.04, 0.03))
    direction = tgt - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    OUT_RENDER.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(OUT_RENDER)
    bpy.ops.render.render(write_still=True)
    print(f"[VR HAND AUDIT] Saved {OUT_RENDER}")


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    extract_vr_hand(CLONE_GLB, OUT_DIR / "vr_hand_trooper_r.glb", "Right", ("Clone_P2_Armor", "Undersuit"), 0.23, 0.12)
    extract_vr_hand(CLONE_GLB, OUT_DIR / "vr_hand_trooper_l.glb", "Left", ("Clone_P2_Armor", "Undersuit"), 0.23, 0.12)
    extract_vr_hand(JEDI_GLB, OUT_DIR / "vr_hand_jedi_r.glb", "Right", ("Jedi_Gloves", "Outer tunic"), 0.22, 0.115)
    extract_vr_hand(JEDI_GLB, OUT_DIR / "vr_hand_jedi_l.glb", "Left", ("Jedi_Gloves", "Outer tunic"), 0.22, 0.115)
    render_audit_sheet()
    print("[VR HANDS] All 4 film-reference VR hand GLBs exported and audited.")


if __name__ == "__main__":
    main()
