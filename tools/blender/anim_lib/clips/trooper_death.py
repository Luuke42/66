"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_death (trooper)
Full-body rifleman blast-back collapse from 'Fall Over.fbx' (0.06..0.88)
with right-hand DC-15S orientation cleanup, left forend grip, and body_floor grounding.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    apply_finger_preset,
    ground_clip_feet,
    simulate_robe_bones,
    smooth_clip_quats,
)

CLIP_NAME = "trooper_death"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Fall Over.fbx",
        target_frames=78,
        yaw_offset_deg=15.0,
        in_place=True,
        loop=False,
        frame_frac=(0.06, 0.88),
    )
    align_mocap_rifle_hands(rig, frames, mode="right_orient_only")
    for _, wr in frames:
        apply_finger_preset(rig, wr, "L", "grip_rifle_l")
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.45,
        passes=2,
        bone_filter={"LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="body_floor")
    return frames, {"loop": False, "apex_sec": 0.68, "footsteps": footsteps, "min_z": min_z}
