"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_sprint (jedi)
Forward-leaning fast one-handed Jedi sprint from 'Sword And Shield Run.fbx'
(36 frames @ 60 FPS, seamless loop) with progressive torso lean and robe drag.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_saber_2h,
    char_rot_matrix,
    ground_clip_feet,
    simulate_robe_bones,
    slerp_mat3,
    smooth_clip_quats,
)

CLIP_NAME = "jedi_sprint"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Sword And Shield Run.fbx",
        target_frames=36,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    R_head_target = char_rot_matrix(2.0, 0.0, 0.0) @ rig.rest_R["Head"]
    for _, wr in frames:
        for bn, w in (("Spine", 0.35), ("Spine1", 0.70), ("Spine2", 1.0)):
            wr[bn] = char_rot_matrix(8.0 * w, 0.0, 0.0) @ wr[bn]
        wr["Head"] = slerp_mat3(wr["Head"], R_head_target, 0.45)
        if "HeadTop_End" in rig.local_rest_R:
            wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]

    align_mocap_saber_2h(
        rig,
        frames,
        mode="right_orient_only",
        r_finger_preset="grip_saber",
        l_release_preset="relaxed",
    )
    smooth_clip_quats(
        rig,
        frames,
        loop=True,
        strength=0.45,
        passes=2,
        bone_filter={"LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, wind_back=22.0)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
