"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_walk (trooper)
Quaternius UAL 1 (CC0) 'Walk_Loop' human lower-body & spine locomotion retargeted
onto Order66Rig with Battlefront II two-handed DC-15S tactical low-ready carriage,
zero-hover stance foot grounding, and horizon-locked forward visor (46 frames / 0.7667 s).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    UP,
    MixamoCache,
    RigInfo,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_walk"
VARIANT = "trooper"

TOTAL_FRAMES = 46  # 0.7667 s @ 60 FPS (~1.95..2.25 m/s armored combat advance)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Walk_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.060)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.40
        return {
            "target_spine2_rot": (5.5, -5.0, 0.0),
            "spine_blend": 0.45,
            "head_rot": (1.0, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(
                -0.155 + 0.012 * math.sin(ph_a),
                -0.215 - 0.008 * math.sin(2.0 * ph_a),
                1.175 - 0.005 * math.cos(2.0 * ph_a),
            ),
            "rifle_dir": safe_norm(v3(
                0.62 + 0.022 * math.sin(ph_a),
                -0.735,
                -0.27 + 0.016 * math.cos(2.0 * ph_a),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.74, 0.18, -0.65)),
            "l_elbow_pole": safe_norm(v3(0.70, -0.18, -0.69)),
            "shrug": 0.15,
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=2.5,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
