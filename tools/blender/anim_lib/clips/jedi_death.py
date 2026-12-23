"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_death (jedi)
Stagger, drop to knees, and final collapse from 'Sword And Shield Death.fbx'
(0.22..0.96) with relaxed saber hand orientation and body_floor grounding.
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

CLIP_NAME = "jedi_death"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Sword And Shield Death.fbx",
        target_frames=84,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.22, 0.96),
    )
    align_mocap_saber_2h(
        rig,
        frames,
        mode="right_orient_only",
        r_finger_preset="relaxed",
        l_release_preset="relaxed",
    )
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.55,
        passes=3,
        bone_filter={"LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase", "RightHand", "LeftHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="body_floor")
    return frames, {"loop": False, "apex_sec": 0.95, "footsteps": footsteps, "min_z": min_z}
