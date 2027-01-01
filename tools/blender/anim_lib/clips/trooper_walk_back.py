"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_walk_back (trooper) -- v2.2.0 Phase 1A
Looping tactical backward aiming walk (54 frames / 0.90 s @ 60 FPS, ~1.40 m/s):
  - zero-slide analytic toe-first combat backpedal along +Y (BACK)
  - shouldered DC-15S locked steady downrange (-Y) with cheek-weld visor tracking
  - counter-rotated chest absorbs hip oscillation so sights never bob off target
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    BACK,
    UP,
    MixamoCache,
    RigInfo,
    build_tactical_gait_clip,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_walk_back"
VARIANT = "trooper"

TOTAL_FRAMES = 54  # 0.900 s @ 60 FPS
TARGET_SPEED_MPS = 1.40


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    def _rifle_fn(_u: float, phi: float, hips_pos: Vector) -> dict:
        phi2 = 2.0 * phi
        z_delta = hips_pos.z - 0.912
        return {
            "rifle_pos": v3(
                -0.146 + 0.007 * math.sin(phi),
                -0.275 - 0.005 * math.cos(phi2),
                1.368 + z_delta * 0.65,
            ),
            "rifle_dir": safe_norm(v3(
                0.006 * math.sin(phi),
                -1.0,
                0.008 * math.cos(phi2),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.70, 0.20, -0.68)),
            "l_elbow_pole": safe_norm(v3(0.60, -0.10, -0.79)),
            "shrug": 0.22,
        }

    frames, min_z, footsteps = build_tactical_gait_clip(
        rig=rig,
        total_frames=TOTAL_FRAMES,
        ground_speed_mps=TARGET_SPEED_MPS,
        travel_dir=BACK,
        s_plant=0.06,
        s_push=0.60,
        swing_lift_z=0.088,
        heel_strike_pitch=-9.0,  # toe-first controlled combat retreat
        pushoff_pitch=8.0,
        l_base_xy=(0.160, -0.145),
        r_base_xy=(-0.168, 0.135),
        l_base_yaw=9.0,
        r_base_yaw=-14.0,
        hips_z_base=0.912,
        hips_bob_amp=0.013,
        hips_sway_amp=0.018,
        hips_y_bias=0.012,
        hips_pitch_base=7.5,
        hips_yaw_base=-19.0,
        hips_yaw_amp=3.5,
        hips_roll_amp=2.2,
        spine_pitch_base=11.0,
        spine_yaw_base=-3.5,
        spine_counter_yaw=0.94,
        spine_counter_roll=0.90,
        head_rot_base=(2.8, 0.0, -3.2),
        rifle_fn=_rifle_fn,
        swing_lat_arc_l=0.010,
        swing_lat_arc_r=-0.010,
        lateral_mode=False,
        l_phase_offset=0.0,
        r_phase_offset=0.5,
        hips_bob_phase=-0.35,
        enable_robe=False,
    )
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
