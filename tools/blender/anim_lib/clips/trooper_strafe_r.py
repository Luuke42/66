"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_strafe_r (trooper)
Real 60 FPS tactical right-strafe loop from 'Strafe.fbx' with DC-15S
shouldered forward aim and exact grounded boots.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FWD,
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    ground_clip_feet,
    simulate_robe_bones,
)

CLIP_NAME = "trooper_strafe_r"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Strafe.fbx",
        target_frames=69,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    align_mocap_rifle_hands(rig, frames, aim_target_dir=FWD, aim_blend=0.72, fore_dist=0.270)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
