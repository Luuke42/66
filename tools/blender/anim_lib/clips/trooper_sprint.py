"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_sprint (trooper)
Real 60 FPS high-cadence armored rifle sprint from 'Run Forward.fbx' with
forward combat lean and DC-15S high-retention carry across the chest.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    char_rot_matrix,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    v3,
)

CLIP_NAME = "trooper_sprint"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Run Forward.fbx",
        target_frames=34,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    for _, wr in frames:
        wr["Spine"] = char_rot_matrix(0.8, 0.0, 0.0) @ wr["Spine"]
        wr["Spine1"] = char_rot_matrix(1.4, 0.0, 0.0) @ wr["Spine1"]
        wr["Spine2"] = char_rot_matrix(1.8, 0.0, 0.0) @ wr["Spine2"]
        wr["Head"] = char_rot_matrix(-2.0, 0.0, 0.0) @ wr["Head"]

    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(0.32, -0.88, -0.26)),
        aim_blend=0.60,
        fore_dist=0.270,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
