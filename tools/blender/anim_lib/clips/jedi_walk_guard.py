"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_walk_guard (jedi)
Quaternius UAL 1 (CC0) 'Walk_Loop' purposeful combat advance lower-body retargeted
onto Order66Rig with Episode III two-handed Chudan lightsaber guard upper-body
and zero-hover stance foot grounding (50 frames / 0.8333 s @ 60 FPS, seamless loop).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_walk_guard"
VARIANT = "jedi"

TOTAL_FRAMES = 50  # 0.8333 s @ 60 FPS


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
        ph_a = phase - 0.45
        return {
            "target_spine2_rot": (9.5, -5.0, 0.0),
            "spine_blend": 0.48,
            "head_rot": (2.0, 0.0, 0.0),
            "arm_mode": "saber_2h",
            "hilt_pos": v3(
                -0.060 + 0.015 * math.sin(ph_a),
                -0.380 - 0.010 * math.sin(2.0 * ph_a),
                1.125 - 0.008 * math.cos(2.0 * ph_a),
            ),
            "blade_dir": safe_norm(v3(
                0.28 - 0.028 * math.sin(ph_a),
                -0.845,
                0.455 + 0.018 * math.cos(2.0 * ph_a),
            )),
            "hilt_palm_hint": safe_norm(v3(0.66, 0.34, -0.44)),
            "hilt_grip_sep": 0.135,
            "r_elbow_pole": safe_norm(v3(-0.72, 0.48, -0.50)),
            "l_elbow_pole": safe_norm(v3(0.58, 0.34, -0.74)),
            "shrug": 0.20,
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=3.0,
        enable_robe=True,
        ground_mode="cycle_shift",
        wind_back=5.5,
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
