"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_strafe_l (jedi)
60 FPS combat strafe-left footwork from 'Sword And Shield Strafe.fbx' paired
with a locked-on two-handed Chudan lightsaber guard.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    LOCO_MIN_STEP_SPACING,
    MixamoCache,
    RigInfo,
    calibrate_stride_to_speed,
    ensure_exact_loop_seam,
    ground_clip_feet,
    layer_upper_body_on_mocap,
    phase_align_loop_to_left_contact,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_strafe_l"
VARIANT = "jedi"
TARGET_GROUND_SPEED_MPS = 1.25


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_retargeted(
        "Sword And Shield Strafe.fbx",
        target_frames=66,  # v2.2.0: matches jedi_strafe_r (66 f) -> ~1.25 m/s, L/R within 0.06 m/s
        yaw_offset_deg=0.0,
        in_place=True,
        loop=True,
        mirror_x=False,
    )

    def _upper(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        return {
            "arm_mode": "saber_2h",
            "target_spine2_rot": (10.0, -4.0 + 3.0 * math.sin(phase), -2.0),
            "spine_blend": 0.78,
            "head_rot": (2.0, 0.0, 0.0),
            "hilt_pos": v3(-0.08 + 0.015 * math.sin(phase), -0.36, 1.12),
            "blade_dir": safe_norm(v3(0.32, -0.82, 0.48)),
            "hilt_palm_hint": safe_norm(v3(0.65, 0.35, -0.45)),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        raw,
        _upper,
        enable_robe=True,
        ground_mode="cycle_shift",
        loop=True,
    )
    phase_align_loop_to_left_contact(rig, frames, min_spacing=LOCO_MIN_STEP_SPACING)
    calibrate_stride_to_speed(rig, frames, TARGET_GROUND_SPEED_MPS, loop=True, iterations=5, axis="XY")
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
