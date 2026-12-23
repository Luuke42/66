"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_land (jedi)
Real 60 FPS cushioned athletic landing from 'Jumping Down.fbx' (0.48..0.92)
with layered Jedi two-handed saber guard recovery and updraft robe settle.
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

CLIP_NAME = "jedi_jump_land"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mocap = mixamo.load_retargeted(
        "Jumping Down.fbx",
        target_frames=42,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.48, 0.92),
    )

    def _upper(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        u = phase / (2.0 * math.pi)
        brace = math.sin(min(1.0, u * 1.4) * math.pi) * 0.6
        return {
            "arm_mode": "saber_2h",
            "head_rot": (5.0 * brace + 2.0 * (1.0 - brace), 0.0, 0.0),
            "hilt_pos": v3(-0.08 - 0.04 * brace, -0.36 + 0.04 * brace, 1.12 - 0.05 * brace),
            "blade_dir": safe_norm(v3(0.32 + 0.14 * brace, -0.82 + 0.06 * brace, 0.48 - 0.04 * brace)),
            "hilt_palm_hint": safe_norm(v3(0.65, 0.35, -0.45)),
            "r_elbow_pole": v3(-0.75, 0.55, -0.35),
            "l_elbow_pole": v3(0.75, 0.55, -0.35),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
            "shrug": 0.24,
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mocap,
        _upper,
        enable_robe=True,
        ground_mode="cycle_shift",
        air_updraft=0.4,
        loop=False,
    )
    return frames, {"loop": False, "apex_sec": 0.16, "footsteps": footsteps or [0.06], "min_z": min_z}
