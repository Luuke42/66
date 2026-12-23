"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_run (jedi)
Athletic one-handed Episode III Jedi combat run from 'Sword And Shield Run.fbx'
(42 frames @ 60 FPS, seamless loop) with billowing cloak dynamics.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_saber_2h,
    ground_clip_feet,
    simulate_robe_bones,
    smooth_clip_quats,
)

CLIP_NAME = "jedi_run"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Sword And Shield Run.fbx",
        target_frames=42,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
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
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, wind_back=14.0)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
