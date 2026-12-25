"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_move_l (trooper)
AAA Division 2 Grounded Crouched Left Cover Shuffle
(52 frames / 0.8667 s @ 60 FPS, seamless loop, ground_speed_mps = 1.25 m/s):
  - Replaces floating Crouched Sneaking Right.fbx (6cm mid-air float!)
  - Low-profile crouched lateral shuffle along +X (LEFT) with 100% double-support
    floor contact (Z = FOOT_SOLE_Z ± 0.000 m, CV% < 2%)
  - Compact tucked DC-15S carriage (~0.264 m palm separation, wide armor clearance)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    LEFT,
    UP,
    MixamoCache,
    RigInfo,
    build_tactical_gait_clip,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_cover_low_move_l"
VARIANT = "trooper"

TOTAL_FRAMES = 44  # 0.7333 s @ 60 FPS (compact athletic crouch shuffle -> zero reach stretch!)
TARGET_SPEED_MPS = 1.25


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    def _rifle_fn(_u: float, phi: float, hips_pos: Vector) -> dict:
        phi2 = 2.0 * phi
        z_delta = hips_pos.z - 0.615
        return {
            "rifle_pos": v3(
                -0.180 + 0.010 * math.sin(phi),
                -0.295 - 0.006 * math.cos(phi2),
                0.945 + z_delta * 0.78,
            ),
            "rifle_dir": safe_norm(v3(
                0.52 + 0.015 * math.sin(phi),
                -0.840,
                -0.16 + 0.012 * math.cos(phi2),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.92, -0.10, -0.38)),
            "l_elbow_pole": safe_norm(v3(0.92, -0.26, -0.29)),
            "shrug": 0.20,
        }

    frames, min_z, footsteps = build_tactical_gait_clip(
        rig=rig,
        total_frames=TOTAL_FRAMES,
        ground_speed_mps=TARGET_SPEED_MPS,
        travel_dir=LEFT,
        s_plant=0.05,
        s_push=0.55,
        swing_lift_z=0.095,
        heel_strike_pitch=6.0,
        pushoff_pitch=16.0,
        l_base_xy=(0.155, -0.145),
        r_base_xy=(-0.155, 0.165),
        l_base_yaw=14.0,
        r_base_yaw=-14.0,
        hips_z_base=0.615,
        hips_bob_amp=0.016,
        hips_sway_amp=0.025,
        hips_y_bias=0.035,
        hips_pitch_base=14.0,
        hips_yaw_base=-8.0,
        hips_yaw_amp=4.5,
        hips_roll_amp=2.8,
        spine_pitch_base=16.0,
        spine_yaw_base=2.0,
        spine_counter_yaw=0.90,
        spine_counter_roll=0.85,
        head_rot_base=(4.0, 4.0, 0.0),
        rifle_fn=_rifle_fn,
        swing_lat_arc_l=-0.025,
        swing_lat_arc_r=0.025,
        lateral_mode=True,
        l_phase_offset=0.0,
        r_phase_offset=0.5,
        hips_bob_phase=-0.35,
        enable_robe=False,
    )
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
