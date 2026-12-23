"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_launch (jedi)
Real 60 FPS explosive vertical leap from 'Jump Up.fbx' with layered Jedi
two-handed saber guard, updraft cloth sweep, and grounded takeoff toes.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    layer_upper_body_on_mocap,
    safe_norm,
    smooth_clip_quats,
    v3,
)

CLIP_NAME = "jedi_jump_launch"
VARIANT = "jedi"


def _frame_min_foot_z(rig: RigInfo, hp: Vector, wr: Dict[str, Matrix]) -> float:
    pos = rig.fk_positions(wr, hp)
    return min(pos["LeftToeBase"].z, pos["RightToeBase"].z, pos["LeftFoot"].z, pos["RightFoot"].z)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mocap = mixamo.load_retargeted(
        "Jump Up.fbx",
        target_frames=32,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.0, 1.0),
    )

    def _upper(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        u = phase / (2.0 * math.pi)
        lift = max(0.0, (u - 0.25) / 0.75)
        return {
            "arm_mode": "saber_2h",
            "head_rot": (-6.0 * lift, 0.0, 0.0),
            "hilt_pos": v3(-0.10 - 0.04 * lift, -0.32 + 0.06 * lift, 1.12 + 0.14 * lift),
            "blade_dir": safe_norm(v3(0.42 + 0.12 * lift, -0.74 + 0.18 * lift, 0.52 + 0.10 * lift)),
            "hilt_palm_hint": safe_norm(v3(0.65, 0.35, -0.45)),
            "r_elbow_pole": v3(-0.76, 0.54, -0.36),
            "l_elbow_pole": v3(0.76, 0.54, -0.36),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
            "shrug": 0.28,
        }

    frames, _, footsteps = layer_upper_body_on_mocap(
        rig,
        mocap,
        _upper,
        enable_robe=True,
        ground_mode="airborne",
        air_updraft=0.6,
        loop=False,
    )
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.50,
        passes=2,
        bone_filter={"LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"},
    )
    # Shift uniformly so minimum foot during takeoff rests cleanly at FOOT_SOLE_Z = 0.019 m
    min_all = min(_frame_min_foot_z(rig, hp, wr) for hp, wr in frames)
    dz = FOOT_SOLE_Z - min_all
    for hp, _ in frames:
        hp.z += dz
    return frames, {"loop": False, "apex_sec": 0.25, "footsteps": footsteps or [0.18], "min_z": FOOT_SOLE_Z}
