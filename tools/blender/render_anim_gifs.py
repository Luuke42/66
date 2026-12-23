"""Render 4 looping animation showcase GIFs on the real Order 66 Jedi & 501st Clone Trooper models,
regenerate the clean 1x3 Obi-Wan/Anakin/Mace head contact sheet, and write a 4x3 GIF audit strip.

Outputs:
  _renders/gifs/jedi_combat_combo.gif
  _renders/gifs/jedi_force_and_jump.gif
  _renders/gifs/trooper_division_cover.gif
  _renders/gifs/trooper_battlefront_mobility.gif
  _renders/gifs/gif_frames_audit.png
  _renders/char_jedi_heads_sheet.png

Run with:
  blender --background --python tools/blender/render_anim_gifs.py --python-exit-code 1
"""

import json
import math
import os
import shutil
import tempfile
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Quaternion, Vector
from PIL import Image, ImageChops, ImageDraw, ImageFont

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
CHAR_DIR = ROOT / "assets" / "characters"
HEADS_DIR = CHAR_DIR / "jedi_heads"
WPN_DIR = ROOT / "assets" / "weapons"
ANIM_DIR = ROOT / "assets" / "animations"
RENDERS_DIR = ROOT / "_renders"
GIF_DIR = RENDERS_DIR / "gifs"
GIF_DIR.mkdir(parents=True, exist_ok=True)

RES_X = 640
RES_Y = 360
SOURCE_FPS = 60
FRAME_STEP = 3       # 60 FPS source / 3 = exact 20.0 FPS real-time playback
GIF_FRAME_MS = 50    # Exact GIF 10ms centisecond step -> 1.00x real-time (0.0% drift)
TRANSITION_FRAMES = 7  # 0.35s smooth SLERP pose crossfade between consecutive clips


def get_font(size: int = 16):
    for candidate in (
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\consola.ttf",
    ):
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except Exception:
                pass
    return ImageFont.load_default()


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def configure_eevee(res_x: int, res_y: int, bg_rgb=(0.045, 0.055, 0.082)) -> bpy.types.Scene:
    scene = bpy.context.scene
    # Critical: set 60 FPS BEFORE importing any .glb so glTF animations keep their exact 60 FPS frame ranges!
    scene.render.fps = SOURCE_FPS
    scene.render.fps_base = 1.0
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.15
    scene.eevee.taa_render_samples = 8

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (bg_rgb[0], bg_rgb[1], bg_rgb[2], 1.0)
        bg.inputs["Strength"].default_value = 0.75
    return scene


def add_studio_floor(size: float = 16.0) -> None:
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    mat = bpy.data.materials.new("StudioFloorMat")
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    checker = nt.nodes.new("ShaderNodeTexChecker")
    checker.inputs["Color1"].default_value = (0.085, 0.095, 0.125, 1.0)
    checker.inputs["Color2"].default_value = (0.045, 0.052, 0.072, 1.0)
    checker.inputs["Scale"].default_value = 16.0
    nt.links.new(checker.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Metallic"].default_value = 0.12
    floor.data.materials.append(mat)


def add_three_point_lights(target: Vector, energy_scale: float = 1.0) -> None:
    specs = [
        ("KeyLight", "AREA", (2.8, -3.2, 3.0), 190.0 * energy_scale, (1.0, 0.96, 0.90), 2.2),
        ("FillLight", "AREA", (-3.2, -2.2, 1.8), 75.0 * energy_scale, (0.64, 0.78, 1.0), 2.6),
        ("RimLight", "AREA", (-1.4, 3.2, 2.8), 145.0 * energy_scale, (0.58, 0.80, 1.0), 2.0),
    ]
    for name, ltype, loc, energy, col, size in specs:
        ldata = bpy.data.lights.new(name=name, type=ltype)
        ldata.energy = energy
        ldata.color = col
        ldata.size = size
        lobj = bpy.data.objects.new(name, ldata)
        bpy.context.scene.collection.objects.link(lobj)
        lobj.location = Vector(loc)
        direction = target - lobj.location
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def make_camera(loc: tuple[float, float, float], target: tuple[float, float, float], lens: float = 42.0) -> bpy.types.Object:
    cdata = bpy.data.cameras.new("Cam")
    cdata.lens = lens
    cdata.clip_start = 0.05
    cdata.clip_end = 100.0
    cobj = bpy.data.objects.new("Cam", cdata)
    bpy.context.scene.collection.objects.link(cobj)
    cobj.location = Vector(loc)
    direction = Vector(target) - cobj.location
    cobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cobj
    return cobj


def import_glb_objects(path: Path) -> list[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    return [o for o in bpy.data.objects if o not in before]


def find_armature(objs: list[bpy.types.Object]) -> bpy.types.Object | None:
    for o in objs:
        if o.type == "ARMATURE":
            return o
    return None


def cleanup_helper_icospheres(objs: list[bpy.types.Object]) -> None:
    for o in list(objs):
        if o.type == "MESH" and o.parent is None and o.name.startswith("Icosphere") and len(o.data.materials) == 0:
            objs.remove(o)
            bpy.data.objects.remove(o, do_unlink=True)


HEAD_PIVOT_BLENDER = Vector((-0.00043, 0.05095, 1.57852))


def parent_to_bone_world(
    child_objs: list[bpy.types.Object],
    arm: bpy.types.Object,
    bone_name: str,
    world_pos: Vector,
) -> bpy.types.Object:
    """Attach objects authored at local origin directly to a bone at `world_pos` in rest pose."""
    pivot = bpy.data.objects.new(f"Attach_{bone_name}_{len(bpy.data.objects)}", None)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.location = world_pos
    pivot.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()

    bone = arm.data.bones[bone_name]
    bone_tail_world = arm.matrix_world @ bone.matrix_local @ Matrix.Translation((0.0, bone.length, 0.0))
    pivot.parent = arm
    pivot.parent_type = "BONE"
    pivot.parent_bone = bone_name
    pivot.matrix_parent_inverse = bone_tail_world.inverted()
    bpy.context.view_layer.update()

    roots = [o for o in child_objs if o.parent is None and o.type == "MESH"]
    if not roots:
        roots = [o for o in child_objs if o.parent is None]
    for r in roots:
        r.parent = pivot
        r.matrix_parent_inverse = Matrix.Identity(4)
    return pivot


def build_lightsaber_mesh(arm: bpy.types.Object, bone_name: str = "RightHand") -> bpy.types.Object:
    """Attach the Guardian lightsaber rigidly to RightHand +X (exact animated blade axis on Order66Rig)."""
    hilt_objs = import_glb_objects(WPN_DIR / "hilt_guardian.glb")
    cleanup_helper_icospheres(hilt_objs)
    # Create glowing white-core blue plasma blade aligned with hilt +Z
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.015, depth=1.02, location=(0.0, 0.0, 0.136 + 0.51))
    core = bpy.context.active_object
    core.name = "SaberCore"
    cmat = bpy.data.materials.new("SaberCoreMat")
    cmat.use_nodes = True
    bsdf = cmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.75, 0.90, 1.0, 1.0)
    bsdf.inputs["Emission Color"].default_value = (0.28, 0.68, 1.0, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 14.0
    core.data.materials.append(cmat)

    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.032, depth=1.05, location=(0.0, 0.0, 0.136 + 0.51))
    glow = bpy.context.active_object
    glow.name = "SaberGlow"
    gmat = bpy.data.materials.new("SaberGlowMat")
    gmat.use_nodes = True
    gmat.blend_method = "BLEND" if hasattr(gmat, "blend_method") else "HASHED"
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    gbsdf.inputs["Base Color"].default_value = (0.14, 0.54, 1.0, 1.0)
    gbsdf.inputs["Alpha"].default_value = 0.28
    gbsdf.inputs["Emission Color"].default_value = (0.14, 0.54, 1.0, 1.0)
    gbsdf.inputs["Emission Strength"].default_value = 6.5
    glow.data.materials.append(gmat)

    # Small blue point light attached to blade mid-point for crisp robe bounce light
    ldata = bpy.data.lights.new("SaberBounce", type="POINT")
    ldata.color = (0.22, 0.62, 1.0)
    ldata.energy = 28.0
    ldata.shadow_soft_size = 0.25
    lobj = bpy.data.objects.new("SaberBounce", ldata)
    bpy.context.scene.collection.objects.link(lobj)
    lobj.location = Vector((0.0, 0.0, 0.65))

    saber_group = bpy.data.objects.new("SaberPivot", None)
    bpy.context.scene.collection.objects.link(saber_group)
    for o in [o for o in hilt_objs if o.parent is None] + [core, glow, lobj]:
        o.parent = saber_group
        o.matrix_parent_inverse = Matrix.Identity(4)

    # Rigidly parent SaberPivot to RightHand bone aligned along RightHand +X (matching build_animations.py):
    # Rotate hilt +Z by +90 deg around local Y -> RightHand +X, seated snugly in the right palm.
    b_rh = arm.data.bones[bone_name]
    saber_group.parent = arm
    saber_group.parent_type = "BONE"
    saber_group.parent_bone = bone_name
    saber_group.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))
    saber_group.matrix_basis = (
        Matrix.Translation((-0.05, 0.045, 0.025))
        @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    )
    bpy.context.view_layer.update()
    return saber_group


def load_actions_from_lib(lib_glb: Path) -> dict[str, bpy.types.Action]:
    before_objs = set(bpy.data.objects)
    before_actions = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(lib_glb))
    new_objs = [o for o in bpy.data.objects if o not in before_objs]
    new_actions = [a for a in bpy.data.actions if a not in before_actions]
    actions_map: dict[str, bpy.types.Action] = {}
    for a in new_actions:
        a.use_fake_user = True
        actions_map[a.name] = a
    # Remove imported helper armature/meshes so only the real character remains in scene
    for o in new_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    return actions_map


def find_action(actions_map: dict[str, bpy.types.Action], clip_name: str) -> bpy.types.Action | None:
    if clip_name in actions_map:
        return actions_map[clip_name]
    low = clip_name.lower()
    for k, a in actions_map.items():
        if k.lower() == low or k.lower().startswith(low + ".") or low in k.lower():
            return a
    return None


def assign_action(arm: bpy.types.Object, action: bpy.types.Action) -> None:
    if arm.animation_data is None:
        arm.animation_data_create()
    # Reset pose transforms cleanly before switching actions
    for pb in arm.pose.bones:
        pb.location = Vector((0.0, 0.0, 0.0))
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
        pb.scale = Vector((1.0, 1.0, 1.0))
    arm.animation_data.action = action
    # Blender 5.3 slotted actions: bind the first matching object slot explicitly.
    if hasattr(action, "slots") and len(action.slots) > 0:
        slot = action.slots[0]
        try:
            arm.animation_data.action_slot = slot
        except Exception:
            pass


def align_rifle_to_hands(rifle_root: bpy.types.Object, arm: bpy.types.Object, clip_name: str) -> None:
    rh = arm.pose.bones.get("RightHand")
    lh = arm.pose.bones.get("LeftHand")
    if rh is None or lh is None:
        return
    rh_pos = arm.matrix_world @ rh.head
    lh_pos = arm.matrix_world @ lh.head
    hand_sep = (lh_pos - rh_pos).length
    # For single-hand, force-grabbed, vault, or wide-spread 2m ledge climb frames, follow right hand cleanly
    if "force_grabbed" in clip_name or "vault" in clip_name or ("climb" in clip_name and hand_sep > 0.40):
        fwd = (arm.matrix_world.to_3x3() @ rh.y_axis).normalized()
        up_hint = Vector((0.0, 0.0, 1.0))
    else:
        fwd = lh_pos - rh_pos
        if fwd.length < 0.08:
            fwd = (arm.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
        else:
            fwd.normalize()
        up_hint = Vector((0.0, 0.0, 1.0))
    if abs(fwd.dot(up_hint)) > 0.92:
        up_hint = Vector((1.0, 0.0, 0.0))
    # DC-15S muzzle in Blender is +Y, up is +Z.
    right_x = fwd.cross(up_hint).normalized()
    true_up = right_x.cross(fwd).normalized()
    rot_mat = Matrix((
        (right_x.x, fwd.x, true_up.x, 0.0),
        (right_x.y, fwd.y, true_up.y, 0.0),
        (right_x.z, fwd.z, true_up.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    pos = rh_pos + fwd * 0.14 + Vector((0.0, 0.0, -0.02))
    rifle_root.matrix_world = Matrix.Translation(pos) @ rot_mat


def capture_pose(arm: bpy.types.Object) -> dict[str, tuple[Vector, Quaternion]]:
    """Snapshot local bone locations and normalized quaternions for smooth SLERP crossfades."""
    snap: dict[str, tuple[Vector, Quaternion]] = {}
    for pb in arm.pose.bones:
        if pb.rotation_mode == "QUATERNION":
            q = pb.rotation_quaternion.copy().normalized()
        else:
            q = pb.rotation_euler.to_quaternion().normalized()
        snap[pb.name] = (pb.location.copy(), q)
    return snap


def apply_blended_pose(
    arm: bpy.types.Object,
    pose_a: dict[str, tuple[Vector, Quaternion]],
    pose_b: dict[str, tuple[Vector, Quaternion]],
    t: float,
) -> None:
    """Apply shortest-arc quaternion SLERP across all pose bones + linear Hips location lerp."""
    if arm.animation_data is not None:
        arm.animation_data.action = None
    st = t * t * (3.0 - 2.0 * t)
    for pb in arm.pose.bones:
        loc_a, qa = pose_a[pb.name]
        loc_b, qb = pose_b[pb.name]
        if qa.dot(qb) < 0.0:
            qb = -qb
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = qa.slerp(qb, st).normalized()
        pb.location = loc_a.lerp(loc_b, st)


def annotate_frame(img_path: Path, title_text: str, clip_label: str) -> Image.Image:
    im = Image.open(img_path).convert("RGB")
    draw = ImageDraw.Draw(im, "RGBA")
    bar_h = 34
    draw.rectangle([(0, RES_Y - bar_h), (RES_X, RES_Y)], fill=(10, 14, 24, 215))
    draw.line([(0, RES_Y - bar_h), (RES_X, RES_Y - bar_h)], fill=(235, 198, 108, 160), width=1)
    f_title = get_font(13)
    f_clip = get_font(13)
    draw.text((14, RES_Y - bar_h + 10), title_text, fill=(235, 198, 108, 255), font=f_title)
    bbox = draw.textbbox((0, 0), clip_label, font=f_clip)
    cw = bbox[2] - bbox[0]
    draw.text((RES_X - cw - 14, RES_Y - bar_h + 10), clip_label, fill=(130, 208, 255, 255), font=f_clip)
    return im


def save_gif(frames: list[Image.Image], out_path: Path) -> float:
    if not frames:
        raise RuntimeError(f"No frames rendered for {out_path}")
    # Build one shared 192-color global palette from up to 16 evenly spaced frames so static
    # studio pixels stay identical across frames (3-4x smaller GIFs, zero background flicker).
    step = max(1, len(frames) // 16)
    samples = frames[::step][:16]
    sw, sh = samples[0].size
    mosaic = Image.new("RGB", (sw, sh * len(samples)))
    for i, s in enumerate(samples):
        mosaic.paste(s, (0, i * sh))
    num_colors = 192
    master_pal = mosaic.quantize(colors=num_colors, method=Image.Quantize.MEDIANCUT)
    pal_frames = [f.quantize(palette=master_pal, dither=Image.Dither.NONE) for f in frames]

    # Guard against Pillow optimize=True merging identical consecutive frames (which doubles
    # duration to 100ms): toggle a single bottom-right dark-bar corner pixel ONLY when two
    # consecutive frames are pixel-identical, preserving exact 50ms uniform frame cadence.
    pal_rgb = master_pal.getpalette()[: num_colors * 3]
    lums = sorted(range(num_colors), key=lambda idx: pal_rgb[3 * idx] + pal_rgb[3 * idx + 1] + pal_rgb[3 * idx + 2])
    c0, c1 = lums[0], lums[1]
    for i in range(1, len(pal_frames)):
        if ImageChops.difference(pal_frames[i - 1], pal_frames[i]).getbbox() is None:
            px = pal_frames[i].load()
            px[sw - 1, sh - 1] = c1 if px[sw - 1, sh - 1] == c0 else c0

    pal_frames[0].save(
        out_path,
        format="GIF",
        save_all=True,
        append_images=pal_frames[1:],
        duration=GIF_FRAME_MS,
        loop=0,
        optimize=True,
        disposal=1,
    )
    mb = out_path.stat().st_size / (1024 * 1024)
    total_sec = len(frames) * GIF_FRAME_MS / 1000.0
    print(f"[GIF] {out_path.name}: {len(frames)} frames ({total_sec:.2f}s @ {1000 // GIF_FRAME_MS} FPS), {mb:.2f} MB")
    return mb


def build_clip_sample_frames(clip_name: str, f0: int, f1: int) -> list[int]:
    """Select exact 60 FPS source frames at FRAME_STEP intervals with readable pacing for looping idles/runs."""
    span = max(1, f1 - f0)
    # Keep looping idles clearly readable (~1.5-1.6s) and short run/grab/air loops rhythmic (~1.0-1.4s)
    if "idle" in clip_name:
        target_end = min(f1, f0 + 96)
        return list(range(f0, target_end + 1, FRAME_STEP))
    if "grab_hold" in clip_name or clip_name.endswith("_run"):
        total_src = 84  # 1.40s readable showcase loop
        return [f0 + (offset % span) for offset in range(0, total_src + 1, FRAME_STEP)]
    if "jump_air" in clip_name:
        total_src = 60  # 1.00s midair showcase loop
        return [f0 + (offset % span) for offset in range(0, total_src + 1, FRAME_STEP)]
    sampled = list(range(f0, f1 + 1, FRAME_STEP))
    return sampled if sampled else [f0]


def render_sequence(
    scene: bpy.types.Scene,
    arm: bpy.types.Object,
    actions_map: dict[str, bpy.types.Action],
    clips: list[tuple[str, str]],
    title: str,
    out_gif: Path,
    tmp_dir: Path,
    rifle_root: bpy.types.Object | None = None,
) -> list[Image.Image]:
    # Pre-resolve clips and snapshot start/end poses for seamless 0.35s (7-frame) crossfades
    resolved: list[tuple[str, str, bpy.types.Action, list[int], dict, dict]] = []
    for clip_name, display_label in clips:
        act = find_action(actions_map, clip_name)
        if act is None:
            print(f"[WARN] Clip not found: {clip_name}")
            continue
        f0 = int(math.floor(act.frame_range[0]))
        f1 = int(math.ceil(act.frame_range[1]))
        sampled = build_clip_sample_frames(clip_name, f0, f1)
        assign_action(arm, act)
        scene.frame_set(sampled[0])
        bpy.context.view_layer.update()
        start_pose = capture_pose(arm)
        scene.frame_set(sampled[-1])
        bpy.context.view_layer.update()
        end_pose = capture_pose(arm)
        resolved.append((clip_name, display_label, act, sampled, start_pose, end_pose))

    frames: list[Image.Image] = []
    tmp_png = tmp_dir / "frame.png"
    n_clips = len(resolved)
    for idx, (clip_name, display_label, act, sampled, _, end_pose) in enumerate(resolved):
        assign_action(arm, act)
        for fr in sampled:
            scene.frame_set(fr)
            bpy.context.view_layer.update()
            if rifle_root is not None:
                align_rifle_to_hands(rifle_root, arm, clip_name)
                bpy.context.view_layer.update()
            scene.render.filepath = str(tmp_png)
            bpy.ops.render.render(write_still=True)
            frames.append(annotate_frame(tmp_png, title, display_label))

        # Smooth 0.35s (7-frame) SLERP crossfade into the next clip (and loop return to clip 0)
        if n_clips > 1:
            next_name, next_label, _, _, next_start_pose, _ = resolved[(idx + 1) % n_clips]
            for step in range(1, TRANSITION_FRAMES + 1):
                t = step / float(TRANSITION_FRAMES + 1)
                apply_blended_pose(arm, end_pose, next_start_pose, t)
                bpy.context.view_layer.update()
                if rifle_root is not None:
                    active_clip_hint = next_name if t >= 0.5 else clip_name
                    align_rifle_to_hands(rifle_root, arm, active_clip_hint)
                    bpy.context.view_layer.update()
                scene.render.filepath = str(tmp_png)
                bpy.ops.render.render(write_still=True)
                lbl = next_label if t >= 0.5 else display_label
                frames.append(annotate_frame(tmp_png, title, lbl))

    save_gif(frames, out_gif)
    return frames


def render_jedi_gifs(tmp_dir: Path) -> dict[str, list[Image.Image]]:
    reset_scene()
    scene = configure_eevee(RES_X, RES_Y, bg_rgb=(0.042, 0.050, 0.076))
    add_studio_floor(14.0)
    add_three_point_lights(Vector((0.0, 0.0, 1.05)), energy_scale=1.15)
    make_camera((1.85, -3.55, 1.55), (0.0, 0.0, 1.02), lens=40.0)

    body_objs = import_glb_objects(CHAR_DIR / "jedi_body_male.glb")
    cleanup_helper_icospheres(body_objs)
    arm = find_armature(body_objs)
    if arm is None:
        raise RuntimeError("No armature in jedi_body_male.glb")

    head_objs = import_glb_objects(HEADS_DIR / "head_human_male_a.glb")
    cleanup_helper_icospheres(head_objs)
    parent_to_bone_world(head_objs, arm, "Head", HEAD_PIVOT_BLENDER)

    hood_objs = import_glb_objects(CHAR_DIR / "jedi_hood_down.glb")
    cleanup_helper_icospheres(hood_objs)
    parent_to_bone_world(hood_objs, arm, "Head", HEAD_PIVOT_BLENDER)

    build_lightsaber_mesh(arm, "RightHand")
    actions_map = load_actions_from_lib(ANIM_DIR / "jedi_anim_lib.glb")
    idle_act = find_action(actions_map, "jedi_idle_ready")
    if idle_act is None or round(idle_act.frame_range[1]) < 100:
        raise RuntimeError(
            f"60 FPS glTF import guard failed for jedi_idle_ready: "
            f"frame_range={idle_act.frame_range if idle_act else None} (scene.fps={scene.render.fps})"
        )
    print(f"[JEDI] Loaded {len(actions_map)} actions @ {scene.render.fps} FPS (idle end={idle_act.frame_range[1]:.1f})")

    results = {}
    results["jedi_combat_combo"] = render_sequence(
        scene,
        arm,
        actions_map,
        [
            ("jedi_idle_ready", "Ready Stance"),
            ("jedi_attack_light_1", "Light Slash 1"),
            ("jedi_attack_light_2", "Light Slash 2"),
            ("jedi_attack_heavy", "Heavy Cleave (1-Hit Kill)"),
            ("jedi_deflect_mid", "Deflect / Perfect Parry"),
            ("jedi_dodge_r", "Directional Dodge"),
        ],
        "JEDI COMBAT  |  1.0x REAL-TIME (20 FPS)",
        GIF_DIR / "jedi_combat_combo.gif",
        tmp_dir,
    )
    results["jedi_force_and_jump"] = render_sequence(
        scene,
        arm,
        actions_map,
        [
            ("jedi_force_push_charge", "Force Push Charge"),
            ("jedi_force_push_release", "Force Push Release"),
            ("jedi_force_pull", "Force Pull"),
            ("jedi_attack_stab", "Force Hold Stab"),
            ("jedi_force_grab_hold", "Force Grab Hold"),
            ("jedi_jump_launch", "Force Jump Launch"),
            ("jedi_jump_air", "Force Jump Air"),
            ("jedi_jump_land", "Force Jump Land"),
        ],
        "JEDI FORCE & JUMP  |  1.0x REAL-TIME (20 FPS)",
        GIF_DIR / "jedi_force_and_jump.gif",
        tmp_dir,
    )
    return results


def render_trooper_gifs(tmp_dir: Path) -> dict[str, list[Image.Image]]:
    reset_scene()
    scene = configure_eevee(RES_X, RES_Y, bg_rgb=(0.042, 0.052, 0.080))
    add_studio_floor(14.0)
    add_three_point_lights(Vector((0.0, 0.0, 1.00)), energy_scale=1.10)
    make_camera((1.95, -3.45, 1.48), (0.0, 0.0, 0.96), lens=40.0)

    clone_objs = import_glb_objects(CHAR_DIR / "clone_501st.glb")
    cleanup_helper_icospheres(clone_objs)
    arm = find_armature(clone_objs)
    if arm is None:
        raise RuntimeError("No armature in clone_501st.glb")

    dc15_objs = import_glb_objects(WPN_DIR / "dc15s_blaster.glb")
    cleanup_helper_icospheres(dc15_objs)
    rifle_root = bpy.data.objects.new("DC15SRoot", None)
    bpy.context.scene.collection.objects.link(rifle_root)
    for o in [o for o in dc15_objs if o.parent is None]:
        o.parent = rifle_root
        o.matrix_parent_inverse = Matrix.Identity(4)

    actions_map = load_actions_from_lib(ANIM_DIR / "trooper_anim_lib.glb")
    tr_idle = find_action(actions_map, "trooper_idle_rifle")
    if tr_idle is None or round(tr_idle.frame_range[1]) < 100:
        raise RuntimeError(
            f"60 FPS glTF import guard failed for trooper_idle_rifle: "
            f"frame_range={tr_idle.frame_range if tr_idle else None} (scene.fps={scene.render.fps})"
        )
    print(f"[TROOPER] Loaded {len(actions_map)} actions @ {scene.render.fps} FPS (idle end={tr_idle.frame_range[1]:.1f})")

    results = {}
    results["trooper_division_cover"] = render_sequence(
        scene,
        arm,
        actions_map,
        [
            ("trooper_aim_idle", "ADS Aim Idle"),
            ("trooper_cover_low_idle_l", "Low Cover Idle"),
            ("trooper_cover_peek_top", "Low Cover Top Peek"),
            ("trooper_cover_high_idle_r", "High Cover Idle"),
            ("trooper_cover_peek_aim_r", "High Cover Peek Aim"),
            ("trooper_run", "Tactical Run"),
        ],
        "501ST COVER  |  1.0x REAL-TIME (20 FPS)",
        GIF_DIR / "trooper_division_cover.gif",
        tmp_dir,
        rifle_root=rifle_root,
    )
    results["trooper_battlefront_mobility"] = render_sequence(
        scene,
        arm,
        actions_map,
        [
            ("trooper_vault_low", "Vault Low (1m)"),
            ("trooper_climb_high", "Climb High (2m)"),
            ("trooper_dodge_roll_f", "Battlefront Combat Roll"),
            ("trooper_melee_bash", "Melee Bash"),
            ("trooper_force_grabbed", "Force Grabbed"),
        ],
        "501ST MOBILITY  |  1.0x REAL-TIME (20 FPS)",
        GIF_DIR / "trooper_battlefront_mobility.gif",
        tmp_dir,
        rifle_root=rifle_root,
    )
    return results


def render_heads_sheet_1x3(tmp_dir: Path) -> None:
    entries = [
        ("head_human_male_a.glb", "Obi-Wan Kenobi", "human_male_a | Hood Up OK"),
        ("head_human_male_b.glb", "Anakin Skywalker", "human_male_b | Hood Up OK"),
        ("head_human_male_c.glb", "Mace Windu", "human_male_c | Hood Up OK"),
    ]
    cw, ch = 540, 620
    panels: list[Image.Image] = []
    manifest = json.loads((CHAR_DIR / "heads_manifest.json").read_text(encoding="utf-8"))
    meta_by_id = {h["id"]: h for h in manifest.get("heads", [])}

    for fname, label, sub in entries:
        reset_scene()
        scene = configure_eevee(cw, ch, bg_rgb=(0.14, 0.17, 0.22))
        add_three_point_lights(Vector((0.0, 0.0, 0.06)), energy_scale=0.55)
        make_camera((0.28, -0.78, 0.12), (0.0, 0.0, 0.055), lens=72.0)

        p = HEADS_DIR / fname
        objs = import_glb_objects(p)
        cleanup_helper_icospheres(objs)
        png_path = tmp_dir / f"{p.stem}.png"
        scene.render.filepath = str(png_path)
        bpy.ops.render.render(write_still=True)

        im = Image.open(png_path).convert("RGB")
        draw = ImageDraw.Draw(im, "RGBA")
        draw.rectangle([(0, ch - 62), (cw, ch)], fill=(12, 16, 26, 228))
        draw.line([(0, ch - 62), (cw, ch - 62)], fill=(235, 198, 108, 180), width=1)
        hid = p.stem.replace("head_", "")
        m = meta_by_id.get(hid, {})
        stats = f"{m.get('tris', '?')} tris  |  {m.get('size_mb', '?')} MB  |  {sub}"
        draw.text((16, ch - 52), label, fill=(242, 246, 252, 255), font=get_font(20))
        draw.text((16, ch - 26), stats, fill=(140, 206, 255, 255), font=get_font(13))
        panels.append(im)

    pad = 16
    hdr = 52
    sheet = Image.new("RGB", (cw * 3 + pad * 4, ch + hdr + pad * 2), (16, 20, 28))
    sdraw = ImageDraw.Draw(sheet)
    sdraw.text((pad, 14), "ORDER 66  |  CURATED JEDI HEADS (v1.2.0 — Obi-Wan, Anakin, Mace Windu)", fill=(235, 198, 108), font=get_font(20))
    for i, pan in enumerate(panels):
        sheet.paste(pan, (pad + i * (cw + pad), hdr + pad))
    out_sheet = RENDERS_DIR / "char_jedi_heads_sheet.png"
    sheet.save(out_sheet)
    print(f"[HEADS] Saved 1x3 sheet: {out_sheet} ({sheet.size[0]}x{sheet.size[1]})")


def build_gif_audit_strip(all_results: dict[str, list[Image.Image]]) -> None:
    keys = [
        "jedi_combat_combo",
        "jedi_force_and_jump",
        "trooper_division_cover",
        "trooper_battlefront_mobility",
    ]
    tw, th = 426, 240
    strip = Image.new("RGB", (tw * 3, th * len(keys)), (12, 16, 24))
    for row_idx, k in enumerate(keys):
        frames = all_results.get(k, [])
        if not frames:
            continue
        idxs = [int(len(frames) * f) for f in (0.14, 0.48, 0.80)]
        for col_idx, fi in enumerate(idxs):
            fi = max(0, min(len(frames) - 1, fi))
            thumb = frames[fi].resize((tw, th), Image.Resampling.LANCZOS)
            strip.paste(thumb, (col_idx * tw, row_idx * th))
    out_audit = GIF_DIR / "gif_frames_audit.png"
    strip.save(out_audit)
    print(f"[AUDIT] Saved GIF audit strip: {out_audit} ({strip.size[0]}x{strip.size[1]})")


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="order66_gifs_"))
    try:
        render_heads_sheet_1x3(tmp_dir)
        all_results = {}
        all_results.update(render_jedi_gifs(tmp_dir))
        all_results.update(render_trooper_gifs(tmp_dir))
        build_gif_audit_strip(all_results)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
