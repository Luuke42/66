"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_run (trooper)
Real 60 FPS armored rifle run loop from 'Run Forward.fbx' with DC-15S
two-handed low-ready carry and grounded strides.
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
    smooth_clip_quats,
    v3,
)

CLIP_NAME = "trooper_run"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Run Forward.fbx",
        target_frames=42,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )
    # Upright athletic run posture polish (reduces forward shoulder hunch).
    for _, wr in frames:
        wr["Spine2"] = char_rot_matrix(-5.0, 0.0, 0.0) @ wr["Spine2"]
        wr["Head"] = char_rot_matrix(3.0, 0.0, 0.0) @ wr["Head"]
    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(0.18, -0.94, -0.22)),
        aim_blend=0.55,
        fore_dist=0.270,
    )
    smooth_clip_quats(
        rig,
        frames,
        loop=True,
        strength=0.55,
        passes=2,
        bone_filter={"RightArm", "RightForeArm", "RightHand", "LeftArm", "LeftForeArm", "LeftHand"},
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
