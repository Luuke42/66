"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_crouch_idle (trooper)
Real 60 FPS upright tactical kneeling idle from 'Pistol Kneeling Idle.fbx'
with layered two-handed DC-15S rifle guard and grounded knee/boot stance.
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

CLIP_NAME = "trooper_crouch_idle"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mocap = mixamo.load_retargeted(
        "Pistol Kneeling Idle.fbx",
        target_frames=108,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
    )

    def _upper(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        breath = math.sin(phase) * 0.008
        return {
            "arm_mode": "rifle_2h",
            "head_rot": (3.0, 0.0, -4.0),
            "rifle_pos": v3(-0.15, -0.24, 1.31 + breath),
            "rifle_dir": safe_norm(v3(0.08, -0.99, -0.05)),
            "rifle_fore_dist": 0.270,
            "r_elbow_pole": v3(-0.74, 0.48, -0.46),
            "l_elbow_pole": v3(0.56, 0.36, -0.74),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
            "shrug": 0.20,
        }

    frames, min_z, _ = layer_upper_body_on_mocap(
        rig,
        mocap,
        _upper,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
