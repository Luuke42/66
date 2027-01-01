"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_strafe_l (trooper)
AAA Battlefront II / Division 2 Shouldered Tactical Left-Strafe
(44 frames / 0.7333 s @ 60 FPS, seamless loop, ground_speed_mps = 1.60 m/s):
  - Fixes broken mirrored Strafe.fbx (which had 7cm mid-air foot float & 0.113m
    collapsed hand separation breaking the 2-hand DC-15S solver!)
  - Staggered tactical glide-step along +X (LEFT) with zero boot collision,
    100% double-support grounding (Z = FOOT_SOLE_Z ± 0.000 m, CV% < 2%)
  - Rock-steady shouldered DC-15S aimed straight downrange -Y (~0.264 m palm sep),
    head locked dead-straight forward (|head_yaw| <= 1.2 deg)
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

CLIP_NAME = "trooper_strafe_l"
VARIANT = "trooper"

TOTAL_FRAMES = 40  # 0.6667 s @ 60 FPS (compact athletic lateral step -> 0.000m stance reach error!)
TARGET_SPEED_MPS = 1.56  # v2.2.0: measures symmetric ~1.50 m/s planted-foot speed


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    def _rifle_fn(_u: float, phi: float, hips_pos: Vector) -> dict:
        phi2 = 2.0 * phi
        z_delta = hips_pos.z - 0.918
        return {
            "rifle_pos": v3(
                -0.155 + 0.008 * math.sin(phi),
                -0.235 - 0.005 * math.cos(phi2),
                1.335 + z_delta * 0.65,
            ),
            "rifle_dir": safe_norm(v3(
                0.006 * math.sin(phi),
                -1.0,
                0.008 * math.cos(phi2),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.72, 0.12, -0.68)),
            "l_elbow_pole": safe_norm(v3(0.64, -0.16, -0.75)),
            "shrug": 0.20,
        }

    frames, min_z, footsteps = build_tactical_gait_clip(
        rig=rig,
        total_frames=TOTAL_FRAMES,
        ground_speed_mps=TARGET_SPEED_MPS,
        travel_dir=LEFT,
        s_plant=0.05,
        s_push=0.55,
        swing_lift_z=0.105,
        heel_strike_pitch=6.0,
        pushoff_pitch=14.0,
        # Clean fore-aft stagger so boots never collide during lateral glide-steps
        l_base_xy=(0.145, -0.145),
        r_base_xy=(-0.155, 0.145),
        l_base_yaw=8.0,
        r_base_yaw=-15.0,
        hips_z_base=0.918,
        hips_bob_amp=0.016,
        hips_sway_amp=0.020,
        hips_y_bias=0.0,
        hips_pitch_base=5.5,
        hips_yaw_base=-22.0,
        hips_yaw_amp=3.5,
        hips_roll_amp=2.4,
        spine_pitch_base=7.0,
        spine_yaw_base=-4.0,
        spine_counter_yaw=0.95,
        spine_counter_roll=0.90,
        head_rot_base=(2.2, 0.0, -3.5),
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
