"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_2 (jedi)
Two-handed sweeping reverse lightsaber slash from 'Great Sword Slash.fbx'
(0.24..0.86) with canonical two-handed saber grip alignment, subtle forward
gaze stabilization, smooth arm transitions, and robe cloth follow-through.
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

CLIP_NAME = "jedi_attack_light_2"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Great Sword Slash.fbx",
        target_frames=50,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.24, 0.86),
    )

    R_head_target = char_rot_matrix(6.0, 0.0, 0.0) @ rig.rest_R["Head"]
    for _, wr in frames:
        wr["Head"] = slerp_mat3(wr["Head"], R_head_target, 0.25)
        if "HeadTop_End" in rig.local_rest_R:
            wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]

    align_mocap_saber_2h(rig, frames, hilt_sep=0.135, shrug=0.22)
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.55,
        passes=3,
        bone_filter={"LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="min_floor")
    return frames, {
        "loop": False,
        "hit_window": [0.20, 0.38],
        "apex_sec": 0.31,
        "footsteps": footsteps or [0.25, 0.75],
        "min_z": min_z,
    }
