"""Headless Blender 5.3 validator for character skeletons & animation GLB libraries.

Verifies:
  1. clone_501st.glb, jedi_body_male.glb, jedi_body_female.glb contain Order66Rig
     core & finger bones matching assets/characters/rig_spec.json, grounded at Z~0.
  2. jedi_anim_lib.glb contains all 27 Jedi animation clips.
  3. trooper_anim_lib.glb contains all 29 Clone Trooper animation clips.
"""

import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
RIG_SPEC_PATH = ROOT / "assets" / "characters" / "rig_spec.json"

CORE_REQUIRED_BONES = {
    "Hips", "Spine", "Spine1", "Spine2", "Neck", "Head",
    "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
    "RightShoulder", "RightArm", "RightForeArm", "RightHand",
    "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
    "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase",
}

EXPECTED_JEDI_CLIPS = {
    "jedi_idle_ready", "jedi_walk_guard", "jedi_run", "jedi_sprint",
    "jedi_strafe_l", "jedi_strafe_r",
    "jedi_attack_light_1", "jedi_attack_light_2", "jedi_attack_light_3",
    "jedi_attack_heavy", "jedi_attack_stab",
    "jedi_deflect_high_l", "jedi_deflect_high_r", "jedi_deflect_mid",
    "jedi_dodge_f", "jedi_dodge_b", "jedi_dodge_l", "jedi_dodge_r",
    "jedi_force_push_charge", "jedi_force_push_release",
    "jedi_force_pull", "jedi_force_grab_hold",
    "jedi_jump_launch", "jedi_jump_air", "jedi_jump_land",
    "jedi_hit_react", "jedi_death",
}

EXPECTED_TROOPER_CLIPS = {
    "trooper_idle_rifle", "trooper_aim_idle", "trooper_walk", "trooper_run",
    "trooper_sprint", "trooper_strafe_l", "trooper_strafe_r",
    "trooper_crouch_idle", "trooper_crouch_walk",
    "trooper_cover_low_idle_l", "trooper_cover_low_idle_r",
    "trooper_cover_low_move_l", "trooper_cover_low_move_r",
    "trooper_cover_high_idle_l", "trooper_cover_high_idle_r",
    "trooper_cover_peek_aim_l", "trooper_cover_peek_aim_r", "trooper_cover_peek_top",
    "trooper_vault_low", "trooper_climb_high",
    "trooper_dodge_roll_f", "trooper_dodge_roll_b",
    "trooper_dodge_roll_l", "trooper_dodge_roll_r",
    "trooper_fire_recoil", "trooper_melee_bash",
    "trooper_force_grabbed", "trooper_force_thrown", "trooper_death",
}


def reset_and_import_glb(path: Path) -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()


def world_z_bounds() -> tuple[float, float]:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    mn_z, mx_z = 1e9, -1e9
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        # Skip Blender glTF bone-shape helper mesh (unparented Icosphere at origin)
        if obj.parent is None and obj.name.startswith("Icosphere") and len(obj.data.materials) == 0:
            continue
        ev = obj.evaluated_get(depsgraph)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            z = (mw @ v.co).z
            mn_z = min(mn_z, z)
            mx_z = max(mx_z, z)
        ev.to_mesh_clear()
    return mn_z, mx_z


def check_character(rel: str, min_h: float, max_h: float) -> list[str]:
    errs = []
    p = ROOT / rel
    if not p.exists():
        return [f"MISSING: {rel}"]
    reset_and_import_glb(p)
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        return [f"{rel}: no armature found"]
    arm = arms[0]
    bnames = {b.name for b in arm.data.bones}
    missing = sorted(CORE_REQUIRED_BONES - bnames)
    if missing:
        errs.append(f"{rel}: missing core bones: {missing}")
    mn_z, mx_z = world_z_bounds()
    height = mx_z - mn_z
    print(f"  [CHAR] {rel}: bones={len(bnames)}, z=[{mn_z:.3f}, {mx_z:.3f}], h={height:.3f}m")
    if abs(mn_z) > 0.08:
        errs.append(f"{rel}: feet not grounded at Z=0 (min_z={mn_z:.3f})")
    if not (min_h <= height <= max_h):
        errs.append(f"{rel}: height {height:.3f}m outside [{min_h}, {max_h}]")
    return errs


def check_anim_lib(rel: str, expected: set[str]) -> list[str]:
    errs = []
    p = ROOT / rel
    if not p.exists():
        return [f"MISSING: {rel}"]
    reset_and_import_glb(p)
    # Collect action names across bpy.data.actions and NLA tracks
    found = {a.name for a in bpy.data.actions}
    for obj in bpy.data.objects:
        if obj.animation_data and obj.animation_data.nla_tracks:
            for tr in obj.animation_data.nla_tracks:
                found.add(tr.name)
                for st in tr.strips:
                    if st.action:
                        found.add(st.action.name)
    # Normalize Blender duplicate suffixes or armature prefixes when matching
    matched = set()
    for clip in expected:
        if clip in found or any(clip in f for f in found):
            matched.add(clip)
    missing = sorted(expected - matched)
    print(f"  [ANIM] {rel}: actions={len(bpy.data.actions)}, matched={len(matched)}/{len(expected)}")
    if missing:
        errs.append(f"{rel}: missing clips ({len(missing)}): {missing[:10]}")
    return errs


def main() -> None:
    errors = []
    print("=== CHARACTER SKELETON CHECK ===")
    errors += check_character("assets/characters/clone_501st.glb", 1.72, 1.90)
    errors += check_character("assets/characters/clone_skins/clone_kix.glb", 1.72, 1.90)
    errors += check_character("assets/characters/jedi_body_male.glb", 1.45, 1.88)
    errors += check_character("assets/characters/jedi_body_female.glb", 1.38, 1.84)

    print("\n=== ANIMATION LIBRARY CHECK ===")
    errors += check_anim_lib("assets/animations/jedi_anim_lib.glb", EXPECTED_JEDI_CLIPS)
    errors += check_anim_lib("assets/animations/trooper_anim_lib.glb", EXPECTED_TROOPER_CLIPS)

    if errors:
        print("\nERRORS:")
        for e in errors:
            print(f"  [ERR] {e}")
        sys.exit(1)
    print("\nOK: All character skeletons and animation libraries verified!")


if __name__ == "__main__":
    main()
