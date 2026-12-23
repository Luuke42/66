"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_peek_top (trooper)
Real 60 FPS standing over-cover ADS firing hold sliced from 'Gunplay.fbx'
(0.28..0.46) with smooth cosine ping-pong looping and DC-15S alignment.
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
    ping_pong_loop,
    simulate_robe_bones,
    slerp_mat3,
)

CLIP_NAME = "trooper_cover_peek_top"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_retargeted(
        "Gunplay.fbx",
        target_frames=36,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.28, 0.46),
    )
    frames = ping_pong_loop(raw, target_frames=60)
    R_head_ads = char_rot_matrix(2.0, 0.0, -5.0) @ rig.rest_R["Head"]
    R_neck_ads = char_rot_matrix(2.0, 0.0, -2.0) @ rig.rest_R["Neck"]
    for _, wr in frames:
        wr["Neck"] = slerp_mat3(wr["Neck"], R_neck_ads, 0.40)
        wr["Head"] = slerp_mat3(wr["Head"], R_head_ads, 0.72)
        wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]
    align_mocap_rifle_hands(rig, frames, aim_target_dir=FWD, aim_blend=0.80, fore_dist=0.270)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
