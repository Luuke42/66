"""Modular 60 FPS animation library assembler for Order 66: Fall of the Temple.

Dynamically loads all standalone clip builders from tools/blender/anim_lib/clips/*.py,
applies v2.2.0 combo pose continuity, Left-contact locomotion phase alignment, spacing- &
alternation-aware footstep extraction, exports jedi_anim_lib.glb and trooper_anim_lib.glb
on Order66Rig, writes anim_metadata.json, and renders pose verification contact sheets.

Run with Blender 5.3.1:
  blender --background --python tools/blender/build_animations.py --python-exit-code 1
"""

from __future__ import annotations

import importlib
import json
import math
import struct
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from anim_lib.core import (
    ADDITIVE_CLIPS, AGILE_MIN_STEP_SPACING, CANONICAL_BLEND, FPS, FOOT_SOLE_Z,
    JEDI_GLB, JEDI_SHEET, LOCO_MIN_STEP_SPACING, LOCOMOTION_CLIPS, META_JSON,
    PHASE_SYNC_CLIPS, RENDER_DIR, REQUIRED_JEDI_CLIPS, REQUIRED_TROOPER_CLIPS,
    ROBE_BONES, TROOPER_GLB, TROOPER_SHEET, MixamoCache, RigInfo,
    blend_clip_tail_to_frame, clamp, detect_footsteps, ground_clip_feet,
    measure_ground_speed_mps, phase_align_loop_to_left_contact,
    simulate_robe_bones,
)

NO_FOOTSTEP_CLIPS = set(ADDITIVE_CLIPS.keys()) | {
    "jedi_idle_ready", "jedi_guard_idle",
    "jedi_jump_air", "jedi_air_slash", "jedi_death",
    "jedi_force_push_charge", "jedi_force_grab_hold",
    "trooper_idle_rifle", "trooper_aim_idle", "trooper_crouch_idle",
    "trooper_cover_low_idle_l", "trooper_cover_low_idle_r",
    "trooper_cover_high_idle_l", "trooper_cover_high_idle_r",
    "trooper_cover_peek_aim_l", "trooper_cover_peek_aim_r",
    "trooper_cover_peek_top", "trooper_fire_recoil",
    "trooper_force_grabbed", "trooper_force_thrown",
    "trooper_grab_enter", "trooper_death",
}


def build_clips_from_modules(
    clip_names: List[str], rig: RigInfo, mixamo: MixamoCache
) -> Tuple[Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]], Dict[str, dict]]:
    clips: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]] = {}
    raw_info: Dict[str, dict] = {}
    for name in clip_names:
        mod = importlib.import_module(f"anim_lib.clips.{name}")
        frames, info = mod.build(rig, mixamo)
        clips[name] = frames
        raw_info[name] = info

    # v2.2.0 Combo pose continuity: Light 1 follow-through -> Light 2 start; Light 2 -> Light 3 start
    if all(k in clips for k in ("jedi_attack_light_1", "jedi_attack_light_2", "jedi_attack_light_3")):
        blend_clip_tail_to_frame(rig, clips["jedi_attack_light_1"], clips["jedi_attack_light_2"][0], start_idx=30)
        ground_clip_feet(rig, clips["jedi_attack_light_1"], mode="min_floor")
        simulate_robe_bones(rig, clips["jedi_attack_light_1"], loop=False, enable_robe=True, wind_back=10.0)

        blend_clip_tail_to_frame(rig, clips["jedi_attack_light_2"], clips["jedi_attack_light_3"][0], start_idx=32)
        ground_clip_feet(rig, clips["jedi_attack_light_2"], mode="min_floor")
        simulate_robe_bones(rig, clips["jedi_attack_light_2"], loop=False, enable_robe=True, wind_back=12.0)

    # v2.2.0 Phase alignment: shift every locomotion loop so Left-foot contact sits at phase 0.0
    for name in clip_names:
        if name in PHASE_SYNC_CLIPS:
            phase_align_loop_to_left_contact(rig, clips[name], min_spacing=LOCO_MIN_STEP_SPACING)

    # Build normalized v2.2.0 metadata with unified spacing/alternation-aware footstep detection
    meta: Dict[str, dict] = {}
    for name in clip_names:
        frames = clips[name]
        info = raw_info[name]
        fc = len(frames) - 1
        dur = round(fc / FPS, 4)
        loop = bool(info.get("loop", False))
        is_add = bool(name in ADDITIVE_CLIPS or info.get("is_additive", False))

        if is_add or name in NO_FOOTSTEP_CLIPS:
            fs_times: List[float] = []
            fs_sides: List[str] = []
        else:
            min_sp = LOCO_MIN_STEP_SPACING if name in LOCOMOTION_CLIPS else AGILE_MIN_STEP_SPACING
            fs_times, fs_sides = detect_footsteps(rig, frames, loop=loop, min_spacing=min_sp)
            # Single-impact jump landing/launch fallback if clip starts/ends already in contact
            if not fs_times and name in ("jedi_jump_land", "jedi_jump_launch"):
                fs_times = [0.017]
                fs_sides = ["L"]

        cycle_phase_l: Optional[float] = None
        if loop and "L" in fs_sides and fc > 0:
            t_l = fs_times[fs_sides.index("L")]
            ph_l = round((t_l / (fc / float(FPS))) % 1.0, 4)
            cycle_phase_l = 0.0 if (ph_l <= 0.002 or ph_l >= 0.998) else ph_l

        entry: dict = {
            "duration_sec": dur,
            "frame_count": fc,
            "fps": FPS,
            "loop": loop,
            "is_additive": is_add,
            "hit_window": info.get("hit_window", None),
            "apex_sec": info.get("apex_sec", None),
            "footsteps_sec": fs_times,
            "footstep_sides": fs_sides,
            "cycle_phase_l_contact": cycle_phase_l,
        }
        if is_add and name in ADDITIVE_CLIPS:
            entry["additive_ref"] = ADDITIVE_CLIPS[name]
        if name in LOCOMOTION_CLIPS:
            entry["ground_speed_mps"] = info.get("ground_speed_mps") or measure_ground_speed_mps(rig, frames)
        if "turn_deg" in info:
            entry["turn_deg"] = info["turn_deg"]
        if "root_offset_m" in info:
            entry["root_offset_m"] = info["root_offset_m"]
        meta[name] = entry
    return clips, meta


# ---------------------------------------------------------------------------
# Blender 5.3.1 Slotted Action Writer, NLA Packer, GLB Exporter & Verifier
# ---------------------------------------------------------------------------
def write_action_to_armature(
    arm_obj: bpy.types.Object,
    rig: RigInfo,
    clip_name: str,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    skip_bones: Optional[set] = None,
) -> Tuple[bpy.types.Action, float]:
    """Write a 60 FPS clip as a Blender 5.3 Slotted Action + NLA Track with hemisphere-continuous quats."""
    act = bpy.data.actions.new(name=clip_name)
    act.use_fake_user = True
    layer = act.layers.new("Layer")
    strip = layer.strips.new(type="KEYFRAME")
    slot = act.slots.new(id_type="OBJECT", name=arm_obj.name)
    cbag = strip.channelbag(slot, ensure=True)

    skip = skip_bones or set()
    n_frames = len(frames)
    # Pre-convert all frames & enforce hemisphere continuity on EVERY bone!
    hips_locs: List[Vector] = []
    bone_quats: Dict[str, List[Quaternion]] = {bn: [] for bn in rig.bones_order}
    max_single_frame_deg = 0.0

    prev_q: Dict[str, Optional[Quaternion]] = {bn: None for bn in rig.bones_order}
    for fr_idx, (hp, wr) in enumerate(frames):
        h_loc, qs = rig.world_to_pose_basis(wr, hp)
        hips_locs.append(h_loc)
        for bn in rig.bones_order:
            q = qs[bn]
            pq = prev_q[bn]
            if pq is not None:
                if q.dot(pq) < 0.0:
                    q = -q
                # Track max frame-to-frame delta for gimbal-flip audit (excluding stripped bones)
                if bn not in skip:
                    ang = math.degrees(2.0 * math.acos(clamp(abs(q.dot(pq)), 0.0, 1.0)))
                    if ang > max_single_frame_deg:
                        max_single_frame_deg = ang
            prev_q[bn] = q
            bone_quats[bn].append(q)

    # Write Hips location curves (skip constant zero delta on additive clips so Add2 never touches pelvis)
    is_additive = clip_name in ADDITIVE_CLIPS
    fr_coords = np.arange(n_frames, dtype=np.float32)
    hips_loc_mag = max(abs(v.x) + abs(v.y) + abs(v.z) for v in hips_locs) if hips_locs else 0.0
    if not (is_additive and hips_loc_mag < 1e-4):
        for axis in range(3):
            fc = cbag.fcurves.new('pose.bones["Hips"].location', index=axis)
            fc.keyframe_points.add(n_frames)
            co = np.empty(n_frames * 2, dtype=np.float32)
            co[0::2] = fr_coords
            co[1::2] = [hips_locs[i][axis] for i in range(n_frames)]
            fc.keyframe_points.foreach_set("co", co)
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()

    # Write quaternion curves for all bones that move (excluding stripped runtime-driven bones like RobeFront*/RobeBack*)
    for bn in rig.bones_order:
        if bn in skip:
            continue
        qs = bone_quats[bn]
        # Skip completely identity static end-bones (and identity Hips on additive clips) to keep GLB compact
        if bn != "Hips" or is_additive:
            max_dev = max(abs(1.0 - abs(q.w)) + abs(q.x) + abs(q.y) + abs(q.z) for q in qs)
            if max_dev < 1e-4:
                continue
        dp = f'pose.bones["{bn}"].rotation_quaternion'
        for comp in range(4):
            fc = cbag.fcurves.new(dp, index=comp)
            fc.keyframe_points.add(n_frames)
            co = np.empty(n_frames * 2, dtype=np.float32)
            co[0::2] = fr_coords
            co[1::2] = [qs[i][comp] for i in range(n_frames)]
            fc.keyframe_points.foreach_set("co", co)
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()

    # Push onto NLA track so glTF exports ALL named animations on Order66Rig!
    trk = arm_obj.animation_data.nla_tracks.new()
    trk.name = clip_name
    nla_strip = trk.strips.new(name=clip_name, start=0, action=act)
    nla_strip.action_slot = slot
    trk.mute = False

    return act, max_single_frame_deg


def _strip_glb_bone_channels(glb_path: Path, skip_bones: set) -> int:
    """Remove any glTF 2.0 animation channels targeting skip_bones (e.g., runtime-driven RobeFront*/RobeBack*)."""
    if not skip_bones:
        return 0
    raw = glb_path.read_bytes()
    magic, version, total_len = struct.unpack_from("<III", raw, 0)
    if magic != 0x46546C67:
        raise RuntimeError(f"Not a valid GLB file: {glb_path}")
    json_len, json_type = struct.unpack_from("<II", raw, 12)
    if json_type != 0x4E4F534A:
        raise RuntimeError(f"Missing JSON chunk in GLB: {glb_path}")
    json_start = 20
    json_end = json_start + json_len
    gltf = json.loads(raw[json_start:json_end].decode("utf-8"))
    rest_chunks = raw[json_end:]

    nodes = gltf.get("nodes", [])
    skip_node_indices = {i for i, nd in enumerate(nodes) if nd.get("name") in skip_bones}
    if not skip_node_indices:
        return 0

    removed = 0
    for anim in gltf.get("animations", []):
        orig_chs = anim.get("channels", [])
        kept_chs = []
        for ch in orig_chs:
            tgt_node = ch.get("target", {}).get("node")
            if tgt_node in skip_node_indices:
                removed += 1
            else:
                kept_chs.append(ch)
        anim["channels"] = kept_chs

    if removed > 0:
        new_json = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        pad = (4 - (len(new_json) % 4)) % 4
        new_json_padded = new_json + (b" " * pad)
        new_total = 12 + 8 + len(new_json_padded) + len(rest_chunks)
        out = bytearray()
        out += struct.pack("<III", magic, version, new_total)
        out += struct.pack("<II", len(new_json_padded), 0x4E4F534A)
        out += new_json_padded
        out += rest_chunks
        glb_path.write_bytes(bytes(out))
    return removed


def export_library_glb(
    clips: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]],
    out_path: Path,
    rig: RigInfo,
    skip_bones: Optional[set] = None,
) -> Tuple[int, float]:
    """Open pristine canonical_rig.blend, write all clips as NLA tracks, export .glb."""
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    bpy.context.scene.render.fps = FPS
    bpy.context.scene.render.fps_base = 1.0

    arm_obj = bpy.data.objects["Order66Rig"]
    arm_obj.animation_data_clear()
    arm_obj.animation_data_create()
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    worst_jump = 0.0
    for cname, frames in clips.items():
        _, jump_deg = write_action_to_armature(arm_obj, rig, cname, frames, skip_bones=skip_bones)
        if jump_deg > worst_jump:
            worst_jump = jump_deg

    # Clear active action so ONLY the NLA tracks drive glTF animation export cleanly
    arm_obj.animation_data.action = None
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_animations=True,
        export_animation_mode="NLA_TRACKS",
        export_nla_strips=True,
        export_anim_single_armature=True,
        export_force_sampling=True,
        export_optimize_animation_size=True,
        export_rest_position_armature=True,
    )
    if skip_bones:
        stripped = _strip_glb_bone_channels(out_path, skip_bones)
        if stripped > 0:
            print(f"[EXPORT] Stripped {stripped} residual baked channels for {sorted(skip_bones)} in {out_path.name}")
    size_bytes = out_path.stat().st_size
    return size_bytes, worst_jump


def verify_reimport_glb(
    glb_path: Path,
    expected_clips: List[str],
    forbidden_channel_bones: Optional[set] = None,
) -> Dict[str, object]:
    """Re-import exported .glb into a fresh 60 FPS Blender scene and assert EVERY action survived!"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    bpy.context.scene.render.fps_base = 1.0
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"Re-import failed: no armature in {glb_path}")
    bone_count = len(arm.data.bones)
    found_actions = {a.name: (round(a.frame_range[0], 1), round(a.frame_range[1], 1)) for a in bpy.data.actions}
    nla_names = [t.name for t in arm.animation_data.nla_tracks] if arm.animation_data else []

    missing = [c for c in expected_clips if c not in found_actions]
    extra = [c for c in found_actions if c not in expected_clips]
    size_mb = glb_path.stat().st_size / (1024.0 * 1024.0)

    if bone_count != 69:
        raise RuntimeError(f"{glb_path.name}: expected 69 bones, got {bone_count}")
    if missing:
        raise RuntimeError(f"{glb_path.name}: MISSING animations after glTF re-import: {missing}")
    if size_mb > 10.0:
        raise RuntimeError(f"{glb_path.name}: exceeds 10 MB limit ({size_mb:.2f} MB)")

    if forbidden_channel_bones:
        leaked: List[str] = []
        for act in bpy.data.actions:
            fcs = []
            if hasattr(act, "layers") and act.layers:
                for lyr in act.layers:
                    for st in lyr.strips:
                        for sl in act.slots:
                            cb = st.channelbag(sl)
                            if cb is not None:
                                fcs.extend(cb.fcurves)
            elif hasattr(act, "fcurves"):
                fcs.extend(act.fcurves)
            for fc in fcs:
                for fb in forbidden_channel_bones:
                    if f'pose.bones["{fb}"]' in fc.data_path:
                        leaked.append(f"{act.name}:{fb}")
                        break
        if leaked:
            raise RuntimeError(f"{glb_path.name}: forbidden animation channels leaked: {leaked[:8]}")

    return {
        "file": glb_path.name,
        "size_mb": round(size_mb, 3),
        "bone_count": bone_count,
        "action_count": len(found_actions),
        "nla_count": len(nla_names),
        "missing": missing,
        "extra": extra,
    }


# ---------------------------------------------------------------------------
# Studio Articulated Mannequin + Weapon Prop Contact-Sheet Renderer
# ---------------------------------------------------------------------------
def make_pbr_mat(name: str, color: Tuple[float, float, float], rough: float = 0.45, metal: float = 0.0, emit: Tuple[float, float, float] = (0.0, 0.0, 0.0), emit_str: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit_str > 0.0:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return mat


def attach_capsule_to_bone(
    arm_obj: bpy.types.Object,
    bone_name: str,
    r_head: float,
    r_tail: float,
    mat: bpy.types.Material,
    scale_xyz: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    offset_local: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    length_override: Optional[float] = None,
) -> bpy.types.Object:
    """Attach a sleek beveled/smooth sculpted anatomical segment directly to a bone."""
    b = arm_obj.data.bones[bone_name]
    length = length_override if length_override is not None else max(0.03, b.length)
    bpy.ops.mesh.primitive_cone_add(
        vertices=24, radius1=r_head, radius2=r_tail, depth=length, location=(0, 0, 0)
    )
    obj = bpy.context.active_object
    obj.name = f"Proxy_{bone_name}"
    # Transform mesh vertices directly in bone local space: cone +Z -> bone +Y, then apply bone-space scale & shift!
    xform = (
        Matrix.Translation((offset_local[0], length * 0.5 + offset_local[1], offset_local[2]))
        @ Matrix.Diagonal((scale_xyz[0], scale_xyz[1], scale_xyz[2], 1.0))
        @ Matrix.Rotation(-math.pi / 2.0, 4, "X")
    )
    obj.data.transform(xform)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(mat)

    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def attach_box_to_bone(
    arm_obj: bpy.types.Object,
    bone_name: str,
    name: str,
    size_xyz: Tuple[float, float, float],
    loc_xyz: Tuple[float, float, float],
    mat: bpy.types.Material,
    rot_xyz_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    pre_rot_mat: Optional[Matrix] = None,
) -> bpy.types.Object:
    """Attach a mesh-transformed box directly in bone local space (immune to matrix_world sync bugs!)."""
    b = arm_obj.data.bones[bone_name]
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    m = (
        Matrix.Translation(loc_xyz)
        @ Euler(tuple(math.radians(a) for a in rot_xyz_deg), "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((size_xyz[0], size_xyz[1], size_xyz[2], 1.0))
    )
    if pre_rot_mat is not None:
        m = pre_rot_mat @ m
    obj.data.transform(m)
    obj.data.materials.append(mat)
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def attach_sphere_joint(arm_obj, bone_name, radius, mat, offset_y=0.0, scale_xyz=(1.0, 1.0, 1.0)):
    b = arm_obj.data.bones[bone_name]
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=radius, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = f"Joint_{bone_name}"
    obj.scale = Vector(scale_xyz)
    obj.location = Vector((0.0, offset_y, 0.0))
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(mat)
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def build_studio_mannequin(arm_obj: bpy.types.Object, variant: str = "jedi") -> None:
    """Attach an articulated AAA reference mannequin + weapon prop to Order66Rig for contact-sheet renders."""
    if variant == "jedi":
        m_main = make_pbr_mat("JediTunic", (0.28, 0.21, 0.15), rough=0.68)
        m_trim = make_pbr_mat("JediRobe", (0.16, 0.11, 0.08), rough=0.78)
        m_joint = make_pbr_mat("JediBelt", (0.10, 0.07, 0.05), rough=0.45, metal=0.25)
        m_skin = make_pbr_mat("JediSkin", (0.74, 0.56, 0.44), rough=0.52)
        m_boot = make_pbr_mat("JediBoot", (0.12, 0.08, 0.06), rough=0.40)
        m_visor = make_pbr_mat("JediHair", (0.18, 0.12, 0.08), rough=0.55)
    else:
        m_main = make_pbr_mat("CloneWhite", (0.86, 0.87, 0.89), rough=0.26, metal=0.05)
        m_trim = make_pbr_mat("Clone501Blue", (0.09, 0.24, 0.62), rough=0.28, metal=0.10)
        m_joint = make_pbr_mat("CloneUnder", (0.07, 0.07, 0.08), rough=0.60)
        m_skin = m_main
        m_boot = m_main
        m_visor = make_pbr_mat("CloneVisor", (0.02, 0.02, 0.03), rough=0.08, metal=0.4)

    # Torso & Pelvis
    attach_capsule_to_bone(arm_obj, "Hips", 0.145, 0.135, m_joint, scale_xyz=(1.15, 1.0, 0.85), length_override=0.14)
    attach_capsule_to_bone(arm_obj, "Spine", 0.132, 0.145, m_main, scale_xyz=(1.12, 1.0, 0.82), length_override=0.14)
    attach_capsule_to_bone(arm_obj, "Spine1", 0.145, 0.162, m_main, scale_xyz=(1.16, 1.0, 0.85), length_override=0.16)
    attach_capsule_to_bone(arm_obj, "Spine2", 0.165, 0.155, m_trim if variant == "trooper" else m_main, scale_xyz=(1.22, 1.0, 0.86), length_override=0.17)
    attach_capsule_to_bone(arm_obj, "Neck", 0.056, 0.054, m_joint if variant == "trooper" else m_skin, length_override=0.08)

    # Head + forward-facing visor/face contour so facing direction is 100% unmistakable!
    attach_sphere_joint(arm_obj, "Head", 0.108, m_skin, offset_y=0.115, scale_xyz=(0.92, 1.12, 1.0))
    # Visor / Brow band on front (+Z in Head local points forward -Y!)
    b_head = arm_obj.data.bones["Head"]
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    vis = bpy.context.active_object
    vis.scale = Vector((0.145, 0.036, 0.055))
    vis.location = Vector((0.0, 0.125, 0.088))
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    vis.data.materials.append(m_visor)
    vis.parent = arm_obj
    vis.parent_type = "BONE"
    vis.parent_bone = "Head"
    vis.matrix_parent_inverse = Matrix.Translation((0.0, -b_head.length, 0.0))

    # Shoulders, Arms, Forearms, Hands
    for side in ("Left", "Right"):
        attach_sphere_joint(arm_obj, f"{side}Arm", 0.072, m_trim, offset_y=0.01)
        attach_capsule_to_bone(arm_obj, f"{side}Arm", 0.058, 0.048, m_main)
        attach_sphere_joint(arm_obj, f"{side}ForeArm", 0.048, m_joint, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}ForeArm", 0.049, 0.036, m_trim if variant == "trooper" else m_main)
        attach_capsule_to_bone(arm_obj, f"{side}Hand", 0.036, 0.030, m_joint if variant == "trooper" else m_skin, scale_xyz=(1.1, 1.0, 0.65), length_override=0.095)

    # Legs & Boots
    for side in ("Left", "Right"):
        attach_sphere_joint(arm_obj, f"{side}UpLeg", 0.082, m_joint, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}UpLeg", 0.082, 0.062, m_main)
        attach_sphere_joint(arm_obj, f"{side}Leg", 0.060, m_trim, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}Leg", 0.062, 0.046, m_boot)
        attach_capsule_to_bone(arm_obj, f"{side}Foot", 0.048, 0.044, m_boot, scale_xyz=(1.05, 1.0, 0.72), length_override=0.16)
        attach_capsule_to_bone(arm_obj, f"{side}ToeBase", 0.044, 0.032, m_boot, scale_xyz=(1.05, 1.0, 0.52), length_override=0.08)

    # Sleek tapered Jedi robe skirt panels (hugging thighs cleanly along bone +Y, thin in bone Z!)
    if variant == "jedi":
        for rb in ROBE_BONES:
            attach_capsule_to_bone(
                arm_obj, rb, 0.068, 0.095, m_trim,
                scale_xyz=(1.45, 1.0, 0.22), offset_local=(0.0, 0.02, 0.0), length_override=0.58,
            )

    # Visible sculpted finger blades on LeftHand & RightHand so open Force palm vs fist grip reads clearly!
    for side_tag, fname in (("R", "RightHandIndex1"), ("R", "RightHandMiddle1"), ("L", "LeftHandIndex1"), ("L", "LeftHandMiddle1")):
        attach_capsule_to_bone(arm_obj, fname, 0.011, 0.008, m_skin if variant == "jedi" else m_joint, length_override=0.065)

    # Weapon Props attached directly to RightHand bone!
    b_rh = arm_obj.data.bones["RightHand"]
    if variant == "jedi":
        # Lightsaber Hilt + Glowing Guardian Blue Blade along RightHand +X (thumb = emitter)!
        m_hilt = make_pbr_mat("SaberHilt", (0.28, 0.30, 0.34), rough=0.25, metal=0.88)
        m_blade = make_pbr_mat("SaberBlade", (0.75, 0.94, 1.0), rough=0.05, emit=(0.18, 0.62, 1.0), emit_str=12.0)

        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.017, depth=0.28)
        hilt = bpy.context.active_object
        hilt.name = "Proxy_SaberHilt"
        hilt.data.transform(Matrix.Translation((-0.05, 0.045, 0.025)) @ Matrix.Rotation(math.pi / 2.0, 4, "Y"))
        hilt.data.materials.append(m_hilt)
        hilt.parent = arm_obj
        hilt.parent_type = "BONE"
        hilt.parent_bone = "RightHand"
        hilt.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))

        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.013, depth=1.02)
        blade = bpy.context.active_object
        blade.name = "Proxy_SaberBlade"
        blade.data.transform(Matrix.Translation((0.60, 0.045, 0.025)) @ Matrix.Rotation(math.pi / 2.0, 4, "Y"))
        blade.data.materials.append(m_blade)
        blade.parent = arm_obj
        blade.parent_type = "BONE"
        blade.parent_bone = "RightHand"
        blade.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))
    else:
        # Detailed DC-15S Blaster Carbine attached cleanly to RightHand (mesh-transformed in local space!)
        m_gun = make_pbr_mat("DC15S_Steel", (0.09, 0.10, 0.12), rough=0.30, metal=0.85)
        m_rail = make_pbr_mat("DC15S_Trim", (0.20, 0.22, 0.26), rough=0.38, metal=0.72)
        m_muzzle = make_pbr_mat("DC15S_Glow", (0.18, 0.60, 1.0), rough=0.18, emit=(0.18, 0.60, 1.0), emit_str=5.0)

        # In rifle_2h, RightHand +X aims along (0.92*rifle_dir + 0.38*rifle_up), +Y along (-0.92*rifle_up + 0.38*rifle_dir), +Z along r_left.
        # Rotating +22 deg around local +Z aligns barrel (+X) dead-straight along rifle_dir into LeftHand, with -Y pointing UP!
        gun_tilt = Matrix.Rotation(math.radians(22.0), 4, "Z")
        parts = [
            ("Receiver", (0.30, 0.056, 0.052), (0.12, -0.012, 0.022), m_gun),
            ("Shroud",   (0.26, 0.042, 0.040), (0.35, -0.014, 0.022), m_rail),
            ("Barrel",   (0.14, 0.024, 0.024), (0.50, -0.015, 0.022), m_gun),
            ("Stock",    (0.22, 0.048, 0.036), (-0.12, -0.002, 0.022), m_gun),
            ("Grip",     (0.036, 0.100, 0.032), (0.00, 0.042, 0.022), m_gun),
            ("Sight",    (0.12, 0.022, 0.022), (0.14, -0.048, 0.022), m_rail),
            ("Muzzle",   (0.030, 0.028, 0.028), (0.57, -0.015, 0.022), m_muzzle),
        ]
        for pname, sc, loc, mat in parts:
            attach_box_to_bone(
                arm_obj, "RightHand", f"Proxy_DC15S_{pname}",
                size_xyz=sc, loc_xyz=loc, mat=mat, pre_rot_mat=gun_tilt,
            )


def render_contact_sheet(
    glb_path: Path,
    rig: RigInfo,
    panels: List[Tuple[str, str, float, Tuple[float, float, float], Tuple[float, float, float]]],
    variant: str,
    out_png: Path,
    grid_cols: int,
    sheet_title: str,
) -> None:
    """Re-import the actual exported .glb, attach studio mannequin, render every key pose & composite sheet!"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    arm_obj = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    build_studio_mannequin(arm_obj, variant=variant)

    # Studio ground plane at EXACT Z=0.0 with crisp checkerboard grid so foot contact is unmistakable!
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    fmat = bpy.data.materials.new("FloorGrid")
    fmat.use_nodes = True
    nt = fmat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    chk = nt.nodes.new("ShaderNodeTexChecker")
    chk.inputs["Scale"].default_value = 24.0
    chk.inputs["Color1"].default_value = (0.14, 0.15, 0.18, 1.0)
    chk.inputs["Color2"].default_value = (0.20, 0.22, 0.26, 1.0)
    nt.links.new(chk.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.55
    floor.data.materials.append(fmat)

    # Three-point studio lighting + clean dark-slate background
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.055, 0.065, 0.085, 1.0)
    bg.inputs["Strength"].default_value = 0.65

    def add_light(name, ltype, loc, rot_deg, energy, color=(1.0, 1.0, 1.0), size=2.0):
        ld = bpy.data.lights.new(name=name, type=ltype)
        ld.energy = energy
        ld.color = color
        if ltype == "AREA":
            ld.size = size
        lo = bpy.data.objects.new(name=name, object_data=ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ")
        return lo

    add_light("KeyLight", "AREA", (2.4, -3.2, 3.4), (50.0, 0.0, 38.0), 420.0, (1.0, 0.96, 0.90), 2.2)
    add_light("FillLight", "AREA", (-2.8, -2.0, 2.0), (62.0, 0.0, -52.0), 180.0, (0.72, 0.84, 1.0), 2.8)
    add_light("RimLight", "AREA", (0.2, 3.2, 2.6), (118.0, 0.0, 180.0), 340.0, (0.85, 0.92, 1.0), 1.8)

    # Camera
    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = 52.0
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Fast, crisp EEVEE render engine (Blender 5.3 uses BLENDER_EEVEE)
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    cell_w, cell_h = 460, 460
    scene.render.resolution_x = cell_w
    scene.render.resolution_y = cell_h
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 16

    # Disable NLA strips temporarily so active action drives pose cleanly per panel!
    if arm_obj.animation_data:
        for trk in arm_obj.animation_data.nla_tracks:
            trk.mute = True

    rendered_imgs: List[Tuple[str, Image.Image]] = []
    tmp_cell = RENDER_DIR / f"_tmp_cell_{variant}.png"
    RENDER_DIR.mkdir(parents=True, exist_ok=True)

    for label, clip_name, frac, cam_loc, cam_target in panels:
        act = bpy.data.actions.get(clip_name)
        if act is None:
            raise RuntimeError(f"Contact sheet missing action '{clip_name}' in {glb_path.name}")
        arm_obj.animation_data.action = act
        if hasattr(act, "slots") and len(act.slots) > 0:
            arm_obj.animation_data.action_slot = act.slots[0]
        f0, f1 = act.frame_range
        eval_f = f0 + clamp(frac, 0.0, 1.0) * (f1 - f0)
        scene.frame_set(int(round(eval_f)))
        bpy.context.view_layer.update()

        # Aim camera cleanly at cam_target
        cam_obj.location = Vector(cam_loc)
        direction = Vector(cam_target) - cam_obj.location
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        scene.render.filepath = str(tmp_cell)
        bpy.ops.render.render(write_still=True)
        img = Image.open(tmp_cell).convert("RGB")
        rendered_imgs.append((f"{label}  ({clip_name} @{frac*100:.0f}%)", img))

    if tmp_cell.exists():
        tmp_cell.unlink()

    # Composite crisp contact sheet with header & cell captions
    n_panels = len(rendered_imgs)
    grid_rows = int(math.ceil(n_panels / float(grid_cols)))
    pad = 12
    header_h = 54
    caption_h = 30
    total_w = grid_cols * cell_w + (grid_cols + 1) * pad
    total_h = header_h + grid_rows * (cell_h + caption_h) + (grid_rows + 1) * pad

    sheet = Image.new("RGB", (total_w, total_h), (18, 21, 28))
    draw = ImageDraw.Draw(sheet)
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 24)
        font_cap = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font_title = ImageFont.load_default()
        font_cap = ImageFont.load_default()

    draw.rectangle([0, 0, total_w, header_h], fill=(28, 34, 46))
    draw.text((pad + 6, 14), sheet_title, fill=(235, 242, 255), font=font_title)

    for idx, (cap, im) in enumerate(rendered_imgs):
        r = idx // grid_cols
        c = idx % grid_cols
        x = pad + c * (cell_w + pad)
        y = header_h + pad + r * (cell_h + caption_h + pad)
        sheet.paste(im, (x, y))
        draw.rectangle([x, y + cell_h, x + cell_w, y + cell_h + caption_h], fill=(26, 31, 42))
        draw.rectangle([x, y, x + cell_w - 1, y + cell_h + caption_h - 1], outline=(70, 82, 106), width=1)
        draw.text((x + 8, y + cell_h + 7), cap, fill=(220, 232, 248), font=font_cap)

    sheet.save(out_png)
    print(f"[RENDER] Saved contact sheet: {out_png} ({total_w}x{total_h})")




def main() -> None:
    t_start = time.time()
    print("=" * 72)
    print(f"Order 66: Fall of the Temple — Modular {len(REQUIRED_JEDI_CLIPS) + len(REQUIRED_TROOPER_CLIPS)}-Clip Animation Build (v2.2.0)")
    print("=" * 72)

    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    arm_obj = bpy.data.objects["Order66Rig"]
    rig = RigInfo(arm_obj)
    print(f"[RIG] Loaded {rig.arm_name} ({len(rig.bones_order)} bones, height={rig.canon_span + FOOT_SOLE_Z:.3f}m)")

    mixamo = MixamoCache(rig)

    print(f"\n[BUILD] Loading & building {len(REQUIRED_JEDI_CLIPS)} Jedi clip modules (60 FPS)...")
    jedi_clips, jedi_meta = build_clips_from_modules(REQUIRED_JEDI_CLIPS, rig, mixamo)
    assert set(jedi_clips.keys()) == set(REQUIRED_JEDI_CLIPS)

    print(f"[BUILD] Loading & building {len(REQUIRED_TROOPER_CLIPS)} Clone Trooper clip modules (60 FPS)...")
    trooper_clips, trooper_meta = build_clips_from_modules(REQUIRED_TROOPER_CLIPS, rig, mixamo)
    assert set(trooper_clips.keys()) == set(REQUIRED_TROOPER_CLIPS)

    # Print locomotion ground_speed_mps, phase sync & footstep summary table
    print("\n[LOCOMOTION] Measured ground_speed_mps, L-contact phase & footsteps:")
    for cname in sorted(LOCOMOTION_CLIPS):
        cm = jedi_meta.get(cname) or trooper_meta.get(cname)
        if cm:
            print(
                f"  {cname:26s} dur={cm['duration_sec']:.3f}s  "
                f"spd={cm.get('ground_speed_mps', 0.0):.3f} m/s  "
                f"phL={cm.get('cycle_phase_l_contact')}  "
                f"fs={cm.get('footsteps_sec')} {cm.get('footstep_sides')}"
            )

    # 4. Export Jedi GLB (stripping unused baked RobeFront*/RobeBack* channels; RobeClothModifier drives them at runtime!)
    print(f"\n[EXPORT] Writing {JEDI_GLB} (stripping baked {list(ROBE_BONES)} channels)...")
    j_size, j_jump = export_library_glb(jedi_clips, JEDI_GLB, rig, skip_bones=set(ROBE_BONES))
    j_ver = verify_reimport_glb(JEDI_GLB, REQUIRED_JEDI_CLIPS, forbidden_channel_bones=set(ROBE_BONES))
    print(f"[VERIFY] {j_ver['file']}: {j_ver['action_count']} actions, {j_ver['bone_count']} bones, "
          f"{j_ver['size_mb']:.3f} MB, max_single_frame_delta={j_jump:.1f} deg, robe_channels=0")

    # 5. Export Trooper GLB & Re-import verify
    print(f"[EXPORT] Writing {TROOPER_GLB} ...")
    t_size, t_jump = export_library_glb(trooper_clips, TROOPER_GLB, rig, skip_bones=set(ROBE_BONES))
    t_ver = verify_reimport_glb(TROOPER_GLB, REQUIRED_TROOPER_CLIPS, forbidden_channel_bones=set(ROBE_BONES))
    print(f"[VERIFY] {t_ver['file']}: {t_ver['action_count']} actions, {t_ver['bone_count']} bones, "
          f"{t_ver['size_mb']:.3f} MB, max_single_frame_delta={t_jump:.1f} deg")

    # 6. Write anim_metadata.json
    all_meta = {
        "schema_version": 1,
        "fps": FPS,
        "armature_name": "Order66Rig",
        "libraries": {
            "jedi": {
                "path": "res://assets/animations/jedi_anim_lib.glb",
                "clip_count": len(jedi_meta),
                "size_bytes": j_size,
            },
            "trooper": {
                "path": "res://assets/animations/trooper_anim_lib.glb",
                "clip_count": len(trooper_meta),
                "size_bytes": t_size,
            },
        },
        "clips": {**jedi_meta, **trooper_meta},
    }
    META_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(META_JSON, "w", encoding="utf-8") as f:
        json.dump(all_meta, f, indent=2)
    print(f"[META] Saved {META_JSON} ({len(all_meta['clips'])} total clips)")

    # 7. Render Verification Contact Sheets from actual re-imported GLBs!
    print("\n[RENDER] Rendering Jedi 12-pose contact sheet...")
    jedi_panels = [
        ("Ready Stance",  "jedi_idle_ready",        0.15, (1.95, -2.75, 1.38), (0.0, -0.08, 0.96)),
        ("Jedi Walk",     "jedi_walk",              0.25, (2.35, -2.15, 1.32), (0.0, -0.05, 0.92)),
        ("Walk Guard",    "jedi_walk_guard",        0.25, (2.35, -2.15, 1.30), (0.0, -0.08, 0.92)),
        ("Light 1 Apex",  "jedi_attack_light_1",    0.36, (2.10, -2.85, 1.36), (0.08, -0.15, 0.94)),
        ("Light 2 Apex",  "jedi_attack_light_2",    0.38, (-2.05, -2.85, 1.44), (-0.06, -0.12, 1.00)),
        ("Heavy Cleave",  "jedi_attack_heavy",      0.44, (2.45, -2.55, 1.30), (0.0, -0.22, 0.86)),
        ("Lethal Stab",   "jedi_attack_stab",       0.40, (2.40, -2.25, 1.34), (0.0, -0.25, 0.96)),
        ("Deflect Mid",   "jedi_deflect_mid",       0.22, (1.80, -2.85, 1.44), (0.0, -0.10, 1.04)),
        ("Force Push",    "jedi_force_push_release",0.28, (2.25, -2.45, 1.38), (0.0, -0.18, 1.00)),
        ("Force Grab",    "jedi_force_grab_hold",   0.25, (2.05, -2.65, 1.42), (0.0, -0.12, 1.02)),
        ("Jump Launch",   "jedi_jump_launch",       0.95, (2.30, -2.55, 1.62), (0.0, -0.08, 1.15)),
        ("Dodge Right",   "jedi_dodge_r",           0.36, (1.80, -2.95, 1.32), (-0.12, -0.05, 0.88)),
    ]
    render_contact_sheet(
        JEDI_GLB, rig, jedi_panels, "jedi", JEDI_SHEET, grid_cols=4,
        sheet_title=f"ORDER 66 — JEDI COMBAT POSE VERIFICATION ({len(REQUIRED_JEDI_CLIPS)} Clips @ 60 FPS, Order66Rig)",
    )

    print("[RENDER] Rendering Clone Trooper 10-pose contact sheet...")
    trooper_panels = [
        ("Aim Idle (ADS)",  "trooper_aim_idle",        0.25, (1.80, -2.55, 1.40), (0.0, -0.10, 0.98)),
        ("Tactical Walk",   "trooper_walk",            0.25, (2.35, -2.15, 1.32), (0.0, -0.06, 0.92)),
        ("Crouch Idle",     "trooper_crouch_idle",     0.25, (1.85, -2.40, 1.18), (0.0, -0.08, 0.72)),
        ("Cover Low Idle",  "trooper_cover_low_idle_l",0.25, (1.85, -2.45, 1.15), (0.0, 0.0, 0.68)),
        ("Cover Peek Top",  "trooper_cover_peek_top",  0.25, (1.85, -2.50, 1.34), (0.0, -0.10, 0.92)),
        ("Vault Low",       "trooper_vault_low",       0.46, (2.30, -2.25, 1.52), (-0.10, -0.05, 1.08)),
        ("Climb High 2m",   "trooper_climb_high",      0.58, (2.35, -2.25, 1.56), (0.0, -0.10, 1.14)),
        ("Dodge Roll F",    "trooper_dodge_roll_f",    0.48, (2.15, -1.95, 1.12), (0.0, 0.0, 0.56)),
        ("Melee Bash",      "trooper_melee_bash",      0.42, (1.95, -2.55, 1.36), (0.02, -0.18, 0.96)),
        ("Force Grabbed",   "trooper_force_grabbed",   0.25, (1.95, -2.65, 1.45), (0.0, 0.0, 1.04)),
    ]
    render_contact_sheet(
        TROOPER_GLB, rig, trooper_panels, "trooper", TROOPER_SHEET, grid_cols=5,
        sheet_title=f"ORDER 66 — 501ST CLONE TROOPER TACTICAL POSES ({len(REQUIRED_TROOPER_CLIPS)} Clips @ 60 FPS, Order66Rig)",
    )

    elapsed = time.time() - t_start
    print("=" * 72)
    print(f"[DONE] All {len(REQUIRED_JEDI_CLIPS) + len(REQUIRED_TROOPER_CLIPS)} clips built, verified, and rendered in {elapsed:.1f}s!")
    print(f"       Jedi GLB:    {JEDI_GLB} ({j_ver['size_mb']:.3f} MB, {j_ver['action_count']} clips)")
    print(f"       Trooper GLB: {TROOPER_GLB} ({t_ver['size_mb']:.3f} MB, {t_ver['action_count']} clips)")
    print(f"       Metadata:    {META_JSON}")
    print(f"       Renders:     {JEDI_SHEET} & {TROOPER_SHEET}")
    print("=" * 72)


if __name__ == "__main__":
    main()
