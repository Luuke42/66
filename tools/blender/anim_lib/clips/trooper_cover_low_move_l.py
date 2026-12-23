"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_move_l (trooper)
Real 60 FPS mirrored crouched left sneak from 'Crouched Sneaking Right.fbx'
with layered right-handed DC-15S low-ready cover carry.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_cover_low_move_l"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mocap = mixamo.load_retargeted(
        "Crouched Sneaking Right.fbx",
        target_frames=66,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
        mirror_x=True,
    )

    def _upper(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        bob = math.sin(phase * 2.0) * 0.010
        return {
            "arm_mode": "rifle_2h",
            "head_rot": (6.0, 4.0, 0.0),
            "rifle_pos": v3(-0.16, -0.24, 1.24 + bob),
            "rifle_dir": safe_norm(v3(0.16, -0.96, -0.18)),
            "rifle_fore_dist": 0.270,
            "r_elbow_pole": v3(-0.74, 0.48, -0.46),
            "l_elbow_pole": v3(0.56, 0.34, -0.76),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
            "shrug": 0.22,
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mocap,
        _upper,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
