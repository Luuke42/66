"""Headless Blender 5.3 asset inspection script for Order 66.

Inspects all unpacked source 3D assets under _tmp_unpack/ and writes:
  - _tmp_unpack/asset_inventory.json  (full mesh/material/armature/bbox report)
  - assets/characters/rig_spec.json   (canonical Mixamo-compatible humanoid rig spec)
"""

import json
import os
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
INVENTORY_PATH = UNPACK / "asset_inventory.json"
RIG_SPEC_PATH = ROOT / "assets" / "characters" / "rig_spec.json"


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def world_bbox(objs):
    min_v = Vector((1e9, 1e9, 1e9))
    max_v = Vector((-1e9, -1e9, -1e9))
    found = False
    for obj in objs:
        if obj.type not in ("MESH", "ARMATURE"):
            continue
        for corner in obj.bound_box:
            wc = obj.matrix_world @ Vector(corner)
            min_v.x = min(min_v.x, wc.x)
            min_v.y = min(min_v.y, wc.y)
            min_v.z = min(min_v.z, wc.z)
            max_v.x = max(max_v.x, wc.x)
            max_v.y = max(max_v.y, wc.y)
            max_v.z = max(max_v.z, wc.z)
            found = True
    if not found:
        return None
    size = max_v - min_v
    return {
        "min": [round(min_v.x, 4), round(min_v.y, 4), round(min_v.z, 4)],
        "max": [round(max_v.x, 4), round(max_v.y, 4), round(max_v.z, 4)],
        "size": [round(size.x, 4), round(size.y, 4), round(size.z, 4)],
    }


def load_asset(path: Path):
    ext = path.suffix.lower()
    if ext == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(path))
    else:
        reset_scene()
        if ext == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(path))
        elif ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=str(path))
        elif ext == ".obj":
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            raise ValueError(f"Unsupported extension: {ext}")


def inspect_file(rel_path: str):
    path = UNPACK / rel_path
    if not path.exists():
        return {"error": f"File not found: {path}"}
    try:
        load_asset(path)
    except Exception as exc:
        return {"error": repr(exc), "path": str(path)}

    bpy.context.view_layer.update()
    meshes = []
    armatures = []
    materials = sorted({m.name for m in bpy.data.materials})
    images = sorted({img.name for img in bpy.data.images})
    actions = sorted({a.name for a in bpy.data.actions})
    total_verts = 0
    total_tris = 0

    for obj in bpy.data.objects:
        if obj.type == "MESH":
            me = obj.data
            me.calc_loop_triangles()
            nv = len(me.vertices)
            nt = len(me.loop_triangles)
            total_verts += nv
            total_tris += nt
            meshes.append({
                "name": obj.name,
                "verts": nv,
                "tris": nt,
                "uv_layers": [u.name for u in me.uv_layers],
                "materials": [m.name if m else None for m in me.materials],
                "vertex_groups": len(obj.vertex_groups),
                "has_armature_mod": any(mod.type == "ARMATURE" for mod in obj.modifiers),
                "bbox": world_bbox([obj]),
            })
        elif obj.type == "ARMATURE":
            arm = obj.data
            bones = []
            for b in arm.bones:
                hw = obj.matrix_world @ b.head_local
                tw = obj.matrix_world @ b.tail_local
                bones.append({
                    "name": b.name,
                    "parent": b.parent.name if b.parent else None,
                    "head": [round(hw.x, 4), round(hw.y, 4), round(hw.z, 4)],
                    "tail": [round(tw.x, 4), round(tw.y, 4), round(tw.z, 4)],
                })
            armatures.append({
                "name": obj.name,
                "bone_count": len(bones),
                "scale": [round(obj.scale.x, 5), round(obj.scale.y, 5), round(obj.scale.z, 5)],
                "rotation_euler": [round(obj.rotation_euler.x, 4), round(obj.rotation_euler.y, 4), round(obj.rotation_euler.z, 4)],
                "bones": bones,
            })

    return {
        "path": str(path),
        "total_verts": total_verts,
        "total_tris": total_tris,
        "overall_bbox": world_bbox(list(bpy.data.objects)),
        "mesh_count": len(meshes),
        "meshes": meshes[:40],
        "armatures": armatures,
        "materials": materials[:40],
        "images_count": len(images),
        "images_sample": images[:20],
        "actions": actions[:20],
    }


def find_first(folder: str, exts):
    base = UNPACK / folder
    if not base.exists():
        return None
    for ext in exts:
        hits = sorted(base.rglob(f"*{ext}"))
        # Prefer t-pose or main model over animation clips
        if hits:
            for h in hits:
                low = h.name.lower()
                if "animation" not in str(h).lower() and "t-pose" in low:
                    return str(h.relative_to(UNPACK))
            for h in hits:
                if "animation" not in str(h).lower():
                    return str(h.relative_to(UNPACK))
            return str(hits[0].relative_to(UNPACK))
    return None


def main():
    targets = {
        "clone_501st": find_first("clone-trooper-phase2-501st", [".fbx", ".glb", ".gltf"]),
        "dc15s": find_first("dc-15s-blaster-rifle-with-markings", [".fbx", ".glb", ".obj"]),
        "dc17": find_first("dc-17-side-arm", [".fbx", ".glb", ".obj"]),
        "jedi_robes": find_first("jedi-robes", [".glb", ".gltf", ".fbx"]),
        "obi_wan": find_first("hatch-obi-wan-kenobi", [".fbx", ".glb"]),
        "anakin": find_first("anakin-skywalker", [".fbx", ".glb"]),
        "mace_windu": find_first("mace-windu", [".gltf", ".glb", ".fbx"]),
        "hilt_guardian": find_first("jedi-knight-lightsaber", [".fbx", ".glb", ".obj"]),
        "hilt_sentinel": find_first("jedi-knight-lightsaber-hilt", [".fbx", ".glb", ".obj", ".blend"]),
        "hilt_consular": find_first("luke-skywalkers-lightsaber-return-of-the-jedi", [".obj", ".fbx", ".glb"]),
        "hilt_master": find_first("obi-wan-kenobis-lightsaber", [".obj", ".fbx", ".glb"]),
        "jedi_council": find_first("jedi-council-baked", [".blend", ".fbx", ".glb"]),
        "venator": find_first("venator-class-star-destroyer", [".blend", ".fbx", ".glb"]),
        "jedi_keychain": find_first("jedi-keychain", [".blend", ".fbx", ".glb"]),
        "r2d2": find_first("r2-d2-low-poly", [".fbx", ".obj", ".blend", ".glb"]),
    }

    # Also list kenobi Mixamo animations
    obi_anims = []
    obi_dir = UNPACK / "hatch-obi-wan-kenobi"
    if obi_dir.exists():
        for p in sorted(obi_dir.rglob("*.fbx")):
            if "animations" in str(p).lower():
                obi_anims.append(str(p.relative_to(UNPACK)))

    inventory = {"targets": targets, "obi_wan_animations": obi_anims, "assets": {}}
    for key, rel in targets.items():
        if not rel:
            inventory["assets"][key] = {"error": "No 3D file found"}
            continue
        print(f"[INSPECT] {key}: {rel}")
        inventory["assets"][key] = inspect_file(rel)

    INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(INVENTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(inventory, f, indent=2)

    # Derive canonical humanoid rig spec (Mixamo-compatible clean bone names, 1.82m tall,
    # feet grounded at Z=0 in Blender -> Y=0 in Godot, facing -Y in Blender -> +Z in Godot)
    canonical_bones = [
        {"name": "Hips", "parent": None, "head": [0.0, 0.0, 0.96], "tail": [0.0, 0.0, 1.07]},
        {"name": "Spine", "parent": "Hips", "head": [0.0, 0.0, 1.07], "tail": [0.0, 0.0, 1.21]},
        {"name": "Spine1", "parent": "Spine", "head": [0.0, 0.0, 1.21], "tail": [0.0, 0.0, 1.35]},
        {"name": "Spine2", "parent": "Spine1", "head": [0.0, 0.0, 1.35], "tail": [0.0, 0.0, 1.50]},
        {"name": "Neck", "parent": "Spine2", "head": [0.0, 0.0, 1.50], "tail": [0.0, 0.0, 1.58]},
        {"name": "Head", "parent": "Neck", "head": [0.0, 0.0, 1.58], "tail": [0.0, 0.0, 1.82]},
        # Left arm (+X in Blender when character faces -Y)
        {"name": "LeftShoulder", "parent": "Spine2", "head": [0.04, 0.0, 1.46], "tail": [0.18, 0.0, 1.45]},
        {"name": "LeftArm", "parent": "LeftShoulder", "head": [0.18, 0.0, 1.45], "tail": [0.45, 0.0, 1.45]},
        {"name": "LeftForeArm", "parent": "LeftArm", "head": [0.45, 0.0, 1.45], "tail": [0.71, 0.0, 1.45]},
        {"name": "LeftHand", "parent": "LeftForeArm", "head": [0.71, 0.0, 1.45], "tail": [0.80, 0.0, 1.45]},
        # Right arm (-X in Blender when character faces -Y)
        {"name": "RightShoulder", "parent": "Spine2", "head": [-0.04, 0.0, 1.46], "tail": [-0.18, 0.0, 1.45]},
        {"name": "RightArm", "parent": "RightShoulder", "head": [-0.18, 0.0, 1.45], "tail": [-0.45, 0.0, 1.45]},
        {"name": "RightForeArm", "parent": "RightArm", "head": [-0.45, 0.0, 1.45], "tail": [-0.71, 0.0, 1.45]},
        {"name": "RightHand", "parent": "RightForeArm", "head": [-0.71, 0.0, 1.45], "tail": [-0.80, 0.0, 1.45]},
        # Left leg
        {"name": "LeftUpLeg", "parent": "Hips", "head": [0.10, 0.0, 0.94], "tail": [0.10, 0.0, 0.50]},
        {"name": "LeftLeg", "parent": "LeftUpLeg", "head": [0.10, 0.0, 0.50], "tail": [0.10, 0.02, 0.09]},
        {"name": "LeftFoot", "parent": "LeftLeg", "head": [0.10, 0.02, 0.09], "tail": [0.10, -0.11, 0.02]},
        {"name": "LeftToeBase", "parent": "LeftFoot", "head": [0.10, -0.11, 0.02], "tail": [0.10, -0.19, 0.02]},
        # Right leg
        {"name": "RightUpLeg", "parent": "Hips", "head": [-0.10, 0.0, 0.94], "tail": [-0.10, 0.0, 0.50]},
        {"name": "RightLeg", "parent": "RightUpLeg", "head": [-0.10, 0.0, 0.50], "tail": [-0.10, 0.02, 0.09]},
        {"name": "RightFoot", "parent": "RightLeg", "head": [-0.10, 0.02, 0.09], "tail": [-0.10, -0.11, 0.02]},
        {"name": "RightToeBase", "parent": "RightFoot", "head": [-0.10, -0.11, 0.02], "tail": [-0.10, -0.19, 0.02]},
        # Optional robe skirt secondary bones (parented to Hips)
        {"name": "RobeFrontL", "parent": "Hips", "head": [0.11, -0.12, 0.92], "tail": [0.13, -0.16, 0.35]},
        {"name": "RobeFrontR", "parent": "Hips", "head": [-0.11, -0.12, 0.92], "tail": [-0.13, -0.16, 0.35]},
        {"name": "RobeBackL", "parent": "Hips", "head": [0.12, 0.13, 0.92], "tail": [0.16, 0.18, 0.28]},
        {"name": "RobeBackR", "parent": "Hips", "head": [-0.12, 0.13, 0.92], "tail": [-0.16, 0.18, 0.28]},
    ]

    rig_spec = {
        "schema_version": 1,
        "height_meters": 1.82,
        "armature_name": "Order66Rig",
        "blender_space": {
            "up": "+Z",
            "forward": "-Y",
            "character_left": "+X",
            "feet_z": 0.0,
            "neck_socket_head": [0.0, 0.0, 1.56],
        },
        "godot_space_after_gltf_export": {
            "up": "+Y",
            "forward": "+Z",
            "character_left": "+X",
            "feet_y": 0.0,
            "note": "Rotate VisualRoot by 180 deg around Y if CharacterBody3D forward is -Z.",
        },
        "weapon_sockets": {
            "right_hand_bone": "RightHand",
            "left_hand_bone": "LeftHand",
            "head_socket_bone": "Head",
        },
        "rest_pose": "T-pose (arms horizontal along +/-X, legs straight down along -Z, toes along -Y)",
        "bones": canonical_bones,
        "source_armatures_detected": {
            k: [a["name"] for a in v.get("armatures", [])]
            for k, v in inventory["assets"].items()
            if v.get("armatures")
        },
    }

    RIG_SPEC_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RIG_SPEC_PATH, "w", encoding="utf-8") as f:
        json.dump(rig_spec, f, indent=2)

    print(f"[DONE] Saved inventory -> {INVENTORY_PATH}")
    print(f"[DONE] Saved rig spec  -> {RIG_SPEC_PATH}")


if __name__ == "__main__":
    main()
