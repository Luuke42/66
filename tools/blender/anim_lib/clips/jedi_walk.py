"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_walk (jedi)
Quaternius UAL 1 (CC0) 'Walk_Formal_Loop' dignified Episode III Jedi Master stride
(50 frames / 0.8333 s @ 60 FPS, seamless loop) with calm one-handed lightsaber carry
in RightHand, natural UAL1 counter-swinging LeftArm, and zero-hover stance foot grounding.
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

CLIP_NAME = "jedi_walk"
VARIANT = "jedi"

TOTAL_FRAMES = 50  # 0.8333 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Walk_Formal_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.060)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.38
        return {
            "head_rot": (0.5, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(
                -0.240 + 0.014 * math.sin(ph_a),
                -0.085 - 0.075 * math.cos(ph_a),
                0.910 - 0.012 * math.cos(2.0 * ph_a),
            ),
            "blade_dir": safe_norm(v3(
                -0.36 - 0.04 * math.sin(ph_a),
                -0.76 - 0.05 * math.cos(ph_a),
                -0.54 + 0.06 * math.cos(ph_a),
            )),
            "hilt_palm_hint": safe_norm(v3(0.84, 0.20, 0.48)),
            "r_elbow_pole": safe_norm(v3(-0.26, 0.62, -0.74)),
            "shrug": 0.05,
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=1.5,
        enable_robe=True,
        ground_mode="cycle_shift",
        wind_back=4.5,
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
