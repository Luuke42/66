"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_walk (trooper)
Quaternius UAL 1 (CC0) 'Walk_Loop' human lower-body & spine locomotion retargeted
onto Order66Rig with Episode III 501st two-handed DC-15S diagonal low-ready patrol
carriage matching trooper_idle_rifle (0.266 m palm sep, u >= 1.05 chestplate clearance),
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
            "target_spine2_rot": (9.0, -2.5, 0.0),
            "spine_blend": 0.48,
            "head_rot": (0.8, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(
                -0.118 + 0.010 * math.sin(ph_a),
                -0.273 - 0.007 * math.sin(2.0 * ph_a),
                1.200 - 0.005 * math.cos(2.0 * ph_a),
            ),
            "rifle_dir": safe_norm(v3(
                0.84 + 0.018 * math.sin(ph_a),
                -0.50,
                -0.20 + 0.014 * math.cos(2.0 * ph_a),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.82, 0.20, -0.54)),
            "l_elbow_pole": safe_norm(v3(0.93, -0.16, -0.33)),
            "shrug": 0.16,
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
