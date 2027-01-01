"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_walk_back (jedi) -- v2.2.0 Phase 1A
Looping defensive combat retreat (60 frames / 1.00 s, ~1.30 m/s planted-foot speed):
  - zero-slide analytic back-pedal (toe-first contacts, constant-velocity stance)
  - blade RAISED defensively across the centreline (two-handed Soresu high guard)
  - counter-rotated chest stays square to the threat, head locked on target
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import nv
from anim_lib.core import BACK, MixamoCache, RigInfo, build_tactical_gait_clip, safe_norm, v3

CLIP_NAME = "jedi_walk_back"
VARIANT = "jedi"

TOTAL_FRAMES = 60
TARGET_SPEED_MPS = 1.30


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    def _upper(_u: float, phi: float, hips_pos: Vector) -> dict:
        z_d = hips_pos.z - 0.930
        return {
            "arm_mode": "saber_2h",
            "hilt_pos": v3(
                -0.070 + 0.010 * math.sin(phi),
                -0.360 - 0.006 * math.cos(2.0 * phi),
                1.205 + z_d * 0.70,
            ),
            "blade_dir": safe_norm(v3(0.22 + 0.015 * math.sin(phi), -0.50, 0.84)),
            "hilt_palm_hint": nv(0.78, 0.30, -0.26),
            "hilt_grip_sep": 0.124,
            "r_elbow_pole": nv(-0.64, 0.38, -0.66),
            "l_elbow_pole": nv(0.62, 0.32, -0.72),
            "shrug": 0.12,
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        }

    frames, min_z, footsteps = build_tactical_gait_clip(
        rig=rig,
        total_frames=TOTAL_FRAMES,
        ground_speed_mps=TARGET_SPEED_MPS,
        travel_dir=BACK,
        s_plant=0.06,
        s_push=0.60,
        swing_lift_z=0.082,
        heel_strike_pitch=-9.0,   # toe-first backward contact
        pushoff_pitch=7.0,
        l_base_xy=(0.140, -0.130),
        r_base_xy=(-0.155, 0.140),
        l_base_yaw=10.0,
        r_base_yaw=-26.0,
        hips_z_base=0.930,
        hips_bob_amp=0.011,
        hips_sway_amp=0.016,
        hips_y_bias=0.010,
        hips_pitch_base=2.5,
        hips_yaw_base=-22.0,
        hips_yaw_amp=3.0,
        hips_roll_amp=1.8,
        spine_pitch_base=3.5,
        spine_yaw_base=12.0,
        spine_counter_yaw=0.90,
        spine_counter_roll=0.85,
        head_rot_base=(-0.5, 2.0, 0.0),
        rifle_fn=_upper,
        swing_lat_arc_l=0.010,
        swing_lat_arc_r=-0.010,
        lateral_mode=False,
        l_phase_offset=0.0,
        r_phase_offset=0.5,
        hips_bob_phase=-0.35,
        enable_robe=True,
    )
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
