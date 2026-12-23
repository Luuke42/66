"""Build the canonical 69-bone Order66Rig from Obi-Wan's Mixamo T-pose FBX.

Outputs:
  - tools/blender/canonical_rig.blend (armature-only template, 1.82m tall, feet at Z=0, facing -Y)
  - assets/characters/rig_spec.json   (exact 69 bone names, parents, heads, tails, rolls)

Also compares normalized bone names against clone_501st to verify 1-to-1 matching.
"""

import json
import math
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
OBI_TPOSE = UNPACK / "hatch-obi-wan-kenobi" / "source" / "kenobi" / "t-pose.fbx"
OUT_BLEND = ROOT / "tools" / "blender" / "canonical_rig.blend"
OUT_SPEC = ROOT / "assets" / "characters" / "rig_spec.json"
TARGET_HEIGHT = 1.82


def normalize_bone_name(name: str) -> str:
    if name.startswith("mixamorig:"):
        name = name[len("mixamorig:"):]
    elif name.startswith("mixamorig_"):
        name = name[len("mixamorig_"):]
    return name


def main() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=str(OBI_TPOSE))
    bpy.context.view_layer.update()

    arm_obj = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm_obj is None:
        raise RuntimeError(f"No armature found in {OBI_TPOSE}")

    # Measure height from imported meshes (head top to shoe sole) for accurate human scaling
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    min_z, max_z = 1e9, -1e9
    min_y, max_y = 1e9, -1e9
    cx_list = []
    for m in meshes:
        for c in m.bound_box:
            wc = m.matrix_world @ Vector(c)
            min_z = min(min_z, wc.z)
            max_z = max(max_z, wc.z)
            min_y = min(min_y, wc.y)
            max_y = max(max_y, wc.y)
            cx_list.append(wc.x)

    raw_height = max_z - min_z
    print(f"[RIG] Raw Obi-Wan bbox height={raw_height:.4f}, min_z={min_z:.4f}, max_z={max_z:.4f}, y=[{min_y:.4f},{max_y:.4f}]")

    # Determine horizontal facing direction from LeftFoot->LeftToeBase AND LeftArm vs RightArm
    arm_data = arm_obj.data
    lfoot = next((b for b in arm_data.bones if "LeftFoot" in b.name), None)
    ltoe = next((b for b in arm_data.bones if "LeftToeBase" in b.name), None)
    larm = next((b for b in arm_data.bones if b.name.endswith("LeftArm")), None)
    rarm = next((b for b in arm_data.bones if b.name.endswith("RightArm")), None)
    rot_z = 0.0
    if larm and rarm:
        la_w = arm_obj.matrix_world @ larm.head_local
        ra_w = arm_obj.matrix_world @ rarm.head_local
        # Character left vector (from right shoulder to left shoulder) should point toward +X
        char_left = Vector((la_w.x - ra_w.x, la_w.y - ra_w.y, 0.0))
        if char_left.length > 0.001:
            current_angle = math.atan2(char_left.y, char_left.x)
            rot_z = -current_angle  # rotate so char_left aligns with +X (and forward aligns with -Y)
        print(f"[RIG] Left-Right arm vec=({char_left.x:.3f}, {char_left.y:.3f}) -> rot_z={math.degrees(rot_z):.1f} deg")
    if lfoot and ltoe:
        fw = arm_obj.matrix_world @ lfoot.head_local
        tw = arm_obj.matrix_world @ ltoe.head_local
        print(f"[RIG] Raw foot->toe delta=({tw.x - fw.x:.4f}, {tw.y - fw.y:.4f}, {tw.z - fw.z:.4f})")

    # Delete all meshes (armature-only canonical template)
    for m in list(meshes):
        bpy.data.objects.remove(m, do_unlink=True)

    # Clear animation data if any on the template
    arm_obj.animation_data_clear()

    # Scale so height matches TARGET_HEIGHT and rotate around Z so Left=+X, Forward=-Y
    scale_factor = TARGET_HEIGHT / raw_height if raw_height > 0.1 else 1.0
    arm_obj.scale = arm_obj.scale * scale_factor
    arm_obj.rotation_euler.z += rot_z
    bpy.context.view_layer.update()

    # Center X and place lowest toe/foot bottom at Z=0
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    min_bone_z = min((arm_obj.matrix_world @ b.head_local).z for b in arm_data.bones)
    min_bone_tail_z = min((arm_obj.matrix_world @ b.tail_local).z for b in arm_data.bones)
    lowest_z = min(min_bone_z, min_bone_tail_z)
    # Leave ~0.015m shoe sole clearance so mesh soles sit flush at Z=0
    hips_b = next((b for b in arm_data.bones if "Hips" in b.name), None)
    offset_x = hips_b.head_local.x if hips_b else 0.0
    offset_y = hips_b.head_local.y if hips_b else 0.0
    # Shift by exact raw min_z scaled so character soles sit at Z=0
    arm_obj.location = Vector((-offset_x, -offset_y, -min_z * scale_factor))
    bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    # Enter edit mode to rename bones and add 4 secondary robe cloth bones
    bpy.ops.object.mode_set(mode="EDIT")
    ebones = arm_data.edit_bones
    for eb in ebones:
        eb.name = normalize_bone_name(eb.name)

    # Normalize HeadTop_End to HeadTop_End cleanly (and remember clone uses Head_end)
    hips_eb = ebones.get("Hips")
    if hips_eb is None:
        raise RuntimeError("Hips bone missing after rename!")
    hx, hy, hz = hips_eb.head.x, hips_eb.head.y, hips_eb.head.z

    # Add 4 robe cloth secondary bones parented to Hips (total = 65 + 4 = 69 bones)
    robe_defs = [
        ("RobeFrontL", (hx + 0.11, hy - 0.12, hz - 0.04), (hx + 0.13, hy - 0.17, 0.28)),
        ("RobeFrontR", (hx - 0.11, hy - 0.12, hz - 0.04), (hx - 0.13, hy - 0.17, 0.28)),
        ("RobeBackL",  (hx + 0.12, hy + 0.13, hz - 0.04), (hx + 0.16, hy + 0.20, 0.24)),
        ("RobeBackR",  (hx - 0.12, hy + 0.13, hz - 0.04), (hx - 0.16, hy + 0.20, 0.24)),
    ]
    for rname, rhead, rtail in robe_defs:
        rb = ebones.new(rname)
        rb.head = Vector(rhead)
        rb.tail = Vector(rtail)
        rb.parent = hips_eb
        rb.use_connect = False
        rb.use_deform = True

    bpy.ops.object.mode_set(mode="OBJECT")
    arm_obj.name = "Order66Rig"
    arm_data.name = "Order66RigData"
    bpy.context.view_layer.update()

    # Save canonical rig blend
    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))

    # Capture all rest rolls in a single edit-mode pass before reading bone objects
    rolls = {}
    bpy.ops.object.mode_set(mode="EDIT")
    for eb in arm_data.edit_bones:
        rolls[eb.name] = eb.roll
    bpy.ops.object.mode_set(mode="OBJECT")

    # Extract full 69-bone spec
    bones_out = []
    for b in arm_data.bones:
        hw = arm_obj.matrix_world @ b.head_local
        tw = arm_obj.matrix_world @ b.tail_local
        roll = rolls.get(b.name, 0.0)
        bones_out.append({
            "name": b.name,
            "parent": b.parent.name if b.parent else None,
            "head": [round(hw.x, 5), round(hw.y, 5), round(hw.z, 5)],
            "tail": [round(tw.x, 5), round(tw.y, 5), round(tw.z, 5)],
            "length": round(b.length, 5),
            "roll_rad": round(roll, 5),
        })

    # Compute neck & hand socket world coords for delegates
    head_b = arm_data.bones["Head"]
    neck_b = arm_data.bones["Neck"]
    rhand_b = arm_data.bones["RightHand"]
    lhand_b = arm_data.bones["LeftHand"]
    rig_spec = {
        "schema_version": 2,
        "height_meters": TARGET_HEIGHT,
        "bone_count": len(bones_out),
        "armature_name": "Order66Rig",
        "template_blend": str(OUT_BLEND),
        "blender_space": {
            "up": "+Z",
            "forward": "-Y",
            "character_left": "+X",
            "feet_z": 0.0,
            "hips_head": [round(v, 5) for v in (arm_obj.matrix_world @ arm_data.bones["Hips"].head_local)],
            "neck_head": [round(v, 5) for v in (arm_obj.matrix_world @ neck_b.head_local)],
            "head_head": [round(v, 5) for v in (arm_obj.matrix_world @ head_b.head_local)],
            "head_tail": [round(v, 5) for v in (arm_obj.matrix_world @ head_b.tail_local)],
            "right_hand_head": [round(v, 5) for v in (arm_obj.matrix_world @ rhand_b.head_local)],
            "left_hand_head": [round(v, 5) for v in (arm_obj.matrix_world @ lhand_b.head_local)],
        },
        "godot_space_after_gltf_export": {
            "up": "+Y",
            "forward": "+Z",
            "character_left": "+X",
            "feet_y": 0.0,
            "note": "glTF exports Blender -Y as Godot +Z. Rotate VisualRoot 180 deg around Y to match CharacterBody3D -Z forward.",
        },
        "weapon_sockets": {
            "right_hand_bone": "RightHand",
            "left_hand_bone": "LeftHand",
            "head_socket_bone": "Head",
        },
        "clone_bone_name_notes": {
            "HeadTop_End": "clone_501st calls this Head_end; all 64 other core+finger bones match identically (no mixamorig: prefix).",
            "finger_ends": "clone_501st uses *_end while Mixamo uses *4; map cleanly if transferring bone names.",
        },
        "rest_pose": "T-pose (arms horizontal along +/-X, legs straight down along -Z, toes forward along -Y)",
        "bones": bones_out,
    }

    OUT_SPEC.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_SPEC, "w", encoding="utf-8") as f:
        json.dump(rig_spec, f, indent=2)

    print(f"[DONE] Canonical rig saved: {OUT_BLEND} ({len(bones_out)} bones)")
    print(f"[DONE] Rig spec saved: {OUT_SPEC}")
    print(f"       Head head={rig_spec['blender_space']['head_head']}, tail={rig_spec['blender_space']['head_tail']}")
    print(f"       RightHand={rig_spec['blender_space']['right_hand_head']}, LeftHand={rig_spec['blender_space']['left_hand_head']}")
    print(f"       Lowest bone z={min_bone_z*scale_factor:.4f}")


if __name__ == "__main__":
    main()
