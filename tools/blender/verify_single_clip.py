"""Single-clip 60 FPS animation audit & GPU-safe 8-frame visual strip renderer.

Builds ONLY the requested clip from tools/blender/anim_lib/clips/<clip_name>.py,
prints exact kinematic/grounding/continuity metrics, acquires a cross-process
GPU render lockfile so parallel agents never overload a 4 GB VRAM GPU, and saves
an 8-frame (2x4) progression strip rendered on the real Obi-Wan Jedi or 501st Clone
Trooper model at _renders/clip_audits/<clip_name>.png.

Run with:
  blender --background --python tools/blender/verify_single_clip.py -- <clip_name>
"""

from __future__ import annotations

import importlib
import math
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from anim_lib.core import (
    CANONICAL_BLEND,
    FPS,
    ROOT,
    MixamoCache,
    RigInfo,
    clamp,
)

CHAR_DIR = ROOT / "assets" / "characters"
HEADS_DIR = CHAR_DIR / "jedi_heads"
WPN_DIR = ROOT / "assets" / "weapons"
AUDIT_DIR = ROOT / "_renders" / "clip_audits"
AUDIT_DIR.mkdir(parents=True, exist_ok=True)
LOCK_FILE = AUDIT_DIR / ".gpu_render.lock"
HEAD_PIVOT_BLENDER = Vector((-0.00043, 0.05095, 1.57852))


def get_font(size: int = 14):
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


def acquire_gpu_lock(timeout_sec: float = 240.0) -> int:
    start = time.time()
    while True:
        try:
            fd = os.open(str(LOCK_FILE), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time():.3f}".encode("ascii"))
            return fd
        except FileExistsError:
            try:
                age = time.time() - LOCK_FILE.stat().st_mtime
                if age > 60.0:
                    LOCK_FILE.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.time() - start > timeout_sec:
                raise TimeoutError(f"Timed out waiting for GPU render lock {LOCK_FILE}")
            time.sleep(0.35)


def release_gpu_lock(fd: int) -> None:
    try:
        os.close(fd)
    except OSError:
        pass
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except OSError:
        pass


def compute_metrics(rig: RigInfo, frames, info: dict) -> dict:
    n = len(frames)
    fc = max(0, n - 1)
    min_toe_z = 1e9
    max_step_deg = 0.0
    max_step_bone = ""
    max_step_frame = 0
    prev_q = None
    first_q = None
    for idx, (hp, wr) in enumerate(frames):
        pos = rig.fk_positions(wr, hp)
        for bn in ("LeftToeBase", "RightToeBase", "LeftFoot", "RightFoot"):
            min_toe_z = min(min_toe_z, pos[bn].z)
        _, qs = rig.world_to_pose_basis(wr, hp)
        if first_q is None:
            first_q = qs
        if prev_q is not None:
            for bn in rig.bones_order:
                d = clamp(abs(qs[bn].dot(prev_q[bn])), 0.0, 1.0)
                ang = math.degrees(2.0 * math.acos(d))
                if ang > max_step_deg:
                    max_step_deg = ang
                    max_step_bone = bn
                    max_step_frame = idx
        prev_q = qs

    loop_seam_deg = 0.0
    if info.get("loop") and first_q is not None and prev_q is not None:
        for bn in rig.bones_order:
            d = clamp(abs(prev_q[bn].dot(first_q[bn])), 0.0, 1.0)
            loop_seam_deg = max(loop_seam_deg, math.degrees(2.0 * math.acos(d)))

    return {
        "frame_count": fc,
        "duration_sec": round(fc / FPS, 4),
        "loop": bool(info.get("loop", False)),
        "hit_window": info.get("hit_window"),
        "apex_sec": info.get("apex_sec"),
        "footsteps": info.get("footsteps", []) or [],
        "min_toe_z": round(min_toe_z, 4),
        "max_bone_step_deg": round(max_step_deg, 2),
        "max_step_bone": max_step_bone,
        "max_step_frame": max_step_frame,
        "loop_seam_deg": round(loop_seam_deg, 2),
    }


def cleanup_helper_icospheres(objs) -> None:
    for o in list(objs):
        if o.type == "MESH" and o.parent is None and o.name.startswith("Icosphere") and len(o.data.materials) == 0:
            objs.remove(o)
            bpy.data.objects.remove(o, do_unlink=True)


def import_glb_objects(path: Path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    return [o for o in bpy.data.objects if o not in before]


def parent_to_bone_world(child_objs, arm, bone_name: str, world_pos: Vector):
    pivot = bpy.data.objects.new(f"Attach_{bone_name}", None)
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
    roots = [o for o in child_objs if o.parent is None and o.type == "MESH"] or [o for o in child_objs if o.parent is None]
    for r in roots:
        r.parent = pivot
        r.matrix_parent_inverse = Matrix.Identity(4)
    return pivot


def attach_rigid_saber(arm) -> None:
    hilt_objs = import_glb_objects(WPN_DIR / "hilt_guardian.glb")
    cleanup_helper_icospheres(hilt_objs)
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.014, depth=1.02, location=(0.0, 0.0, 0.136 + 0.51))
    core = bpy.context.active_object
    cmat = bpy.data.materials.new("SaberCoreMat")
    cmat.use_nodes = True
    bsdf = cmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.78, 0.92, 1.0, 1.0)
    bsdf.inputs["Emission Color"].default_value = (0.28, 0.68, 1.0, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 12.0
    core.data.materials.append(cmat)

    saber_group = bpy.data.objects.new("SaberPivot", None)
    bpy.context.scene.collection.objects.link(saber_group)
    local_xf = Matrix.Translation((-0.05, 0.045, 0.025)) @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    for o in [o for o in hilt_objs if o.parent is None] + [core]:
        o.parent = saber_group
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.matrix_basis = local_xf @ o.matrix_basis
    b_rh = arm.data.bones["RightHand"]
    saber_group.parent = arm
    saber_group.parent_type = "BONE"
    saber_group.parent_bone = "RightHand"
    saber_group.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))


def align_rifle_to_hands(rifle_root, arm, clip_name: str) -> None:
    rh = arm.pose.bones.get("RightHand")
    lh = arm.pose.bones.get("LeftHand")
    if rh is None or lh is None:
        return
    rh_pos = arm.matrix_world @ rh.head
    lh_pos = arm.matrix_world @ lh.head
    if "force_grabbed" in clip_name or "vault" in clip_name:
        fwd = (arm.matrix_world.to_3x3() @ rh.y_axis).normalized()
    else:
        fwd = lh_pos - rh_pos
        fwd = fwd.normalized() if fwd.length >= 0.08 else (arm.matrix_world.to_3x3() @ Vector((0.0, -1.0, 0.0))).normalized()
    up_hint = Vector((0.0, 0.0, 1.0))
    if abs(fwd.dot(up_hint)) > 0.92:
        up_hint = Vector((1.0, 0.0, 0.0))
    right_x = fwd.cross(up_hint).normalized()
    true_up = right_x.cross(fwd).normalized()
    rot_mat = Matrix((
        (right_x.x, fwd.x, true_up.x, 0.0),
        (right_x.y, fwd.y, true_up.y, 0.0),
        (right_x.z, fwd.z, true_up.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    rifle_root.matrix_world = Matrix.Translation(rh_pos + fwd * 0.14 + Vector((0.0, 0.0, -0.02))) @ rot_mat


def render_strip(clip_name: str, variant: str, rig: RigInfo, frames, metrics: dict) -> Path:
    cell_w, cell_h = 384, 384
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"o66_audit_{clip_name}_"))
    out_png = AUDIT_DIR / f"{clip_name}.png"
    fd = acquire_gpu_lock()
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        scene.render.engine = "BLENDER_EEVEE"
        scene.render.fps = FPS
        scene.render.fps_base = 1.0
        scene.render.resolution_x = cell_w
        scene.render.resolution_y = cell_h
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.view_settings.view_transform = "AgX"
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 6

        world = bpy.data.worlds.new("AuditWorld")
        scene.world = world
        world.use_nodes = True
        bg = world.node_tree.nodes.get("Background")
        bg.inputs["Color"].default_value = (0.048, 0.058, 0.085, 1.0)
        bg.inputs["Strength"].default_value = 0.72

        bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, 0.0))
        floor = bpy.context.active_object
        fmat = bpy.data.materials.new("AuditFloor")
        fmat.use_nodes = True
        nt = fmat.node_tree
        bsdf = nt.nodes.get("Principled BSDF")
        chk = nt.nodes.new("ShaderNodeTexChecker")
        chk.inputs["Color1"].default_value = (0.10, 0.11, 0.14, 1.0)
        chk.inputs["Color2"].default_value = (0.05, 0.06, 0.08, 1.0)
        chk.inputs["Scale"].default_value = 18.0
        nt.links.new(chk.outputs["Color"], bsdf.inputs["Base Color"])
        bsdf.inputs["Roughness"].default_value = 0.48
        floor.data.materials.append(fmat)

        for name, loc, energy, col, sz in [
            ("Key", (2.5, -3.1, 3.0), 210.0, (1.0, 0.96, 0.90), 2.2),
            ("Fill", (-3.0, -2.2, 1.9), 85.0, (0.66, 0.80, 1.0), 2.6),
            ("Rim", (-1.0, 3.1, 2.7), 150.0, (0.62, 0.82, 1.0), 2.0),
        ]:
            ld = bpy.data.lights.new(name, type="AREA")
            ld.energy = energy
            ld.color = col
            ld.size = sz
            lo = bpy.data.objects.new(name, ld)
            scene.collection.objects.link(lo)
            lo.location = Vector(loc)
            lo.rotation_euler = (Vector((0.0, 0.0, 0.98)) - lo.location).to_track_quat("-Z", "Y").to_euler()

        cd = bpy.data.cameras.new("Cam")
        cd.lens = 40.0
        cam = bpy.data.objects.new("Cam", cd)
        scene.collection.objects.link(cam)
        cam_loc = (1.95, -3.25, 1.48) if variant == "jedi" else (1.90, -3.15, 1.42)
        cam.location = Vector(cam_loc)
        cam.rotation_euler = (Vector((0.0, 0.0, 0.95)) - cam.location).to_track_quat("-Z", "Y").to_euler()
        scene.camera = cam

        rifle_root = None
        if variant == "jedi":
            objs = import_glb_objects(CHAR_DIR / "jedi_body_male.glb")
            cleanup_helper_icospheres(objs)
            arm = next(o for o in objs if o.type == "ARMATURE")
            head_objs = import_glb_objects(HEADS_DIR / "head_human_male_a.glb")
            cleanup_helper_icospheres(head_objs)
            parent_to_bone_world(head_objs, arm, "Head", HEAD_PIVOT_BLENDER)
            hood_objs = import_glb_objects(CHAR_DIR / "jedi_hood_down.glb")
            cleanup_helper_icospheres(hood_objs)
            parent_to_bone_world(hood_objs, arm, "Head", HEAD_PIVOT_BLENDER)
            attach_rigid_saber(arm)
        else:
            objs = import_glb_objects(CHAR_DIR / "clone_501st.glb")
            cleanup_helper_icospheres(objs)
            arm = next(o for o in objs if o.type == "ARMATURE")
            dc_objs = import_glb_objects(WPN_DIR / "dc15s_blaster.glb")
            cleanup_helper_icospheres(dc_objs)
            rifle_root = bpy.data.objects.new("DC15SRoot", None)
            scene.collection.objects.link(rifle_root)
            for o in [o for o in dc_objs if o.parent is None]:
                o.parent = rifle_root
                o.matrix_parent_inverse = Matrix.Identity(4)

        fracs = [0.0, 0.14, 0.28, 0.42, 0.57, 0.71, 0.85, 1.0]
        panels = []
        tmp_png = tmp_dir / "f.png"
        n = len(frames)
        for frac in fracs:
            fi = min(n - 1, int(round(frac * (n - 1))))
            hp, wr = frames[fi]
            h_loc, qs = rig.world_to_pose_basis(wr, hp)
            for bn in rig.bones_order:
                pb = arm.pose.bones.get(bn)
                if pb is None:
                    continue
                pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = qs[bn]
                pb.location = h_loc if bn == "Hips" else Vector((0.0, 0.0, 0.0))
                pb.scale = Vector((1.0, 1.0, 1.0))
            bpy.context.view_layer.update()
            if rifle_root is not None:
                align_rifle_to_hands(rifle_root, arm, clip_name)
                bpy.context.view_layer.update()
            scene.render.filepath = str(tmp_png)
            bpy.ops.render.render(write_still=True)
            im = Image.open(tmp_png).convert("RGB")
            draw = ImageDraw.Draw(im, "RGBA")
            draw.rectangle([(0, cell_h - 24), (cell_w, cell_h)], fill=(10, 14, 24, 215))
            draw.text((8, cell_h - 20), f"f{fi:02d}/{n - 1} ({fi / FPS:.2f}s | {int(frac * 100)}%)", fill=(160, 215, 255, 255), font=get_font(12))
            panels.append(im)

        pad = 8
        hdr = 42
        sheet = Image.new("RGB", (4 * cell_w + 5 * pad, hdr + 2 * cell_h + 3 * pad), (16, 20, 28))
        sd = ImageDraw.Draw(sheet)
        title = (
            f"{clip_name}  |  {metrics['frame_count']}f ({metrics['duration_sec']}s)  |  "
            f"min_toe_z={metrics['min_toe_z']}m  |  max_step={metrics['max_bone_step_deg']}deg ({metrics['max_step_bone']}@f{metrics['max_step_frame']})  |  "
            f"seam={metrics['loop_seam_deg']}deg"
        )
        sd.text((pad + 4, 12), title, fill=(235, 198, 108), font=get_font(13))
        for i, pan in enumerate(panels):
            r, c = divmod(i, 4)
            sheet.paste(pan, (pad + c * (cell_w + pad), hdr + pad + r * (cell_h + pad)))
        sheet.save(out_png)
        return out_png
    finally:
        release_gpu_lock(fd)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main() -> None:
    if "--" not in sys.argv:
        raise SystemExit("Usage: blender --background --python verify_single_clip.py -- <clip_name>")
    clip_name = sys.argv[sys.argv.index("--") + 1].strip()
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    rig = RigInfo(bpy.data.objects["Order66Rig"])
    mixamo = MixamoCache(rig)
    mod = importlib.import_module(f"anim_lib.clips.{clip_name}")
    frames, info = mod.build(rig, mixamo)
    metrics = compute_metrics(rig, frames, info)
    out_png = render_strip(clip_name, getattr(mod, "VARIANT", "jedi"), rig, frames, metrics)
    print(f"[CLIP_AUDIT] {clip_name} -> {metrics}")
    print(f"[STRIP] {out_png}")


if __name__ == "__main__":
    main()
