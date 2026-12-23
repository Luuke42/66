"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_heavy (jedi)
In-frame spinning two-handed Force-leap overhead cleave from
'Great Sword Jump Attack.fbx' (0.06..0.96) keeping both hands locked on the hilt.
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

CLIP_NAME = "jedi_attack_heavy"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Great Sword Jump Attack.fbx",
        target_frames=72,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.06, 0.96),
    )
    align_mocap_saber_2h(rig, frames, hilt_sep=0.135, shrug=0.24)
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.55,
        passes=4,
        bone_filter={
            "LeftArm", "LeftForeArm", "LeftHand",
            "RightArm", "RightForeArm", "RightHand",
            "LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase",
        },
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, air_updraft=10.0)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="min_floor")
    return frames, {
        "loop": False,
        "hit_window": [0.38, 0.55],
        "apex_sec": 0.50,
        "footsteps": footsteps or [0.45],
        "min_z": min_z,
    }
