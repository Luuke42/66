"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_3 (jedi)
360-degree spinning two-handed lightsaber combo finisher from
'Great Sword Slash (1).fbx' (0.06..0.94) with canonical saber grip alignment.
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

CLIP_NAME = "jedi_attack_light_3"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Great Sword Slash (1).fbx",
        target_frames=64,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.06, 0.94),
    )
    align_mocap_saber_2h(rig, frames, hilt_sep=0.135, shrug=0.22)
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.50,
        passes=2,
        bone_filter={"LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="min_floor")
    return frames, {
        "loop": False,
        "hit_window": [0.33, 0.56],
        "apex_sec": 0.48,
        "footsteps": footsteps or [0.30, 0.95],
        "min_z": min_z,
    }
