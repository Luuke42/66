"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_idle_rifle (trooper)
Standing low-ready sentry over-shoulder scan from 'Look Over Shoulder.fbx'
(160 frames @ 60 FPS, seamless loop) with canonical DC-15S grip alignment.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    smooth_clip_quats,
    v3,
)

CLIP_NAME = "trooper_idle_rifle"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Look Over Shoulder.fbx",
        target_frames=160,
        yaw_offset_deg=18.0,
        in_place=True,
        loop=True,
        frame_frac=(0.0, 1.0),
    )
    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(0.32, -0.84, -0.44)),
        aim_blend=0.45,
        fore_dist=0.270,
    )
    smooth_clip_quats(
        rig,
        frames,
        loop=True,
        strength=0.45,
        passes=2,
        bone_filter={"LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
