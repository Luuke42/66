"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_walk (trooper)
Real 60 FPS tactical rifle advance loop from 'Firing Rifle.fbx' with exact
root-motion stripping, DC-15S rifle_2h alignment, and grounded boots.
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
    v3,
)

CLIP_NAME = "trooper_walk"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Firing Rifle.fbx",
        target_frames=70,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(0.06, -0.98, -0.14)),
        aim_blend=0.60,
        fore_dist=0.270,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
