"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_aim_idle (trooper)
Real 60 FPS optical motion capture from 'Firing Rifle (1).fbx' with DC-15S
rifle_2h hand alignment and exact grounded Phase II stance.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FWD,
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    char_rot_matrix,
    ground_clip_feet,
    simulate_robe_bones,
    slerp_mat3,
)

CLIP_NAME = "trooper_aim_idle"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Firing Rifle (1).fbx",
        target_frames=70,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    R_head_ads = char_rot_matrix(2.0, 0.0, -5.0) @ rig.rest_R["Head"]
    R_neck_ads = char_rot_matrix(2.0, 0.0, -2.0) @ rig.rest_R["Neck"]
    for _, wr in frames:
        wr["Neck"] = slerp_mat3(wr["Neck"], R_neck_ads, 0.40)
        wr["Head"] = slerp_mat3(wr["Head"], R_head_ads, 0.72)
        wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]
    align_mocap_rifle_hands(rig, frames, aim_target_dir=FWD, aim_blend=0.75, fore_dist=0.270)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
