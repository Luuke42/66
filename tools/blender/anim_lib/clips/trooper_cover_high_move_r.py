"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_high_move_r (trooper) -- v2.2.0 Phase 1A
Looping shoulder-to-wall high-cover RIGHT sidestep (44 frames / 0.7333 s @ 60 FPS, ~1.35 m/s):
  - upright braced pillar/wall shuffle along -X (RIGHT) matching trooper_cover_high_idle_r
  - high-port DC-15S tucked cleanly beside right shoulder clear of wall (-Y) & helmet visor
  - 100% zero-slide grounded boots with clean alternating lateral cadence
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    RIGHT,
    MixamoCache,
    RigInfo,
    build_tactical_gait_clip,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_cover_high_move_r"
VARIANT = "trooper"

TOTAL_FRAMES = 44  # 0.7333 s @ 60 FPS
TARGET_SPEED_MPS = 1.35


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    def _rifle_fn(_u: float, phi: float, hips_pos: Vector) -> dict:
        phi2 = 2.0 * phi
        z_delta = hips_pos.z - 0.905
        return {
            "rifle_pos": v3(
                -0.275 - 0.008 * math.sin(phi),
                -0.185 - 0.005 * math.cos(phi2),
                1.072 + z_delta * 0.72,
            ),
            "rifle_dir": safe_norm(v3(
                -0.52 - 0.014 * math.sin(phi),
                -0.48,
                0.706 + 0.014 * math.cos(phi2),
            )),
            "rifle_up": safe_norm(v3(0.56, -0.74, 0.36)),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.68, 0.22, -0.70)),
            "l_elbow_pole": safe_norm(v3(0.28, -0.66, -0.70)),
            "shrug": 0.16,
        }

    frames, min_z, footsteps = build_tactical_gait_clip(
        rig=rig,
        total_frames=TOTAL_FRAMES,
        ground_speed_mps=TARGET_SPEED_MPS,
        travel_dir=RIGHT,
        s_plant=0.05,
        s_push=0.55,
        swing_lift_z=0.095,
        heel_strike_pitch=6.0,
        pushoff_pitch=14.0,
        l_base_xy=(0.185, 0.145),
        r_base_xy=(-0.185, -0.115),
        l_base_yaw=-14.0,
        r_base_yaw=-28.0,
        hips_z_base=0.905,
        hips_bob_amp=0.014,
        hips_sway_amp=0.020,
        hips_y_bias=0.055,
        hips_pitch_base=3.5,
        hips_yaw_base=-32.0,
        hips_yaw_amp=3.5,
        hips_roll_amp=2.2,
        spine_pitch_base=4.5,
        spine_yaw_base=-10.0,
        spine_counter_yaw=0.90,
        spine_counter_roll=0.85,
        head_rot_base=(1.5, -38.0, 0.0),
        rifle_fn=_rifle_fn,
        swing_lat_arc_l=0.022,
        swing_lat_arc_r=-0.022,
        lateral_mode=True,
        l_phase_offset=0.5,
        r_phase_offset=0.0,
        hips_bob_phase=-0.35,
        enable_robe=False,
    )
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
