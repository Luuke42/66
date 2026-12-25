"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_run (jedi)
Quaternius UAL 1 (CC0) 'Jog_Fwd_Loop' athletic Jedi combat run (42 frames / 0.70 s
@ 60 FPS, seamless loop) with one-handed angled lightsaber carry in RightHand,
natural UAL1 pumping LeftArm, and zero-hover stance foot grounding.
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

CLIP_NAME = "jedi_run"
VARIANT = "jedi"

TOTAL_FRAMES = 42  # 0.700 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Jog_Fwd_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.075)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.35
        return {
            "head_rot": (2.5, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(
                -0.310 + 0.025 * math.sin(ph_a),
                -0.060 - 0.090 * math.cos(ph_a),
                0.980 - 0.018 * math.cos(2.0 * ph_a),
            ),
            "blade_dir": safe_norm(v3(
                -0.62 - 0.06 * math.sin(ph_a),
                0.56 - 0.08 * math.cos(ph_a),
                -0.55 + 0.08 * math.cos(ph_a),
            )),
            "hilt_palm_hint": safe_norm(v3(0.50, 0.35, -0.79)),
            "r_elbow_pole": safe_norm(v3(-0.48, 0.58, -0.65)),
            "shrug": 0.14,
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=3.5,
        enable_robe=True,
        ground_mode="cycle_shift",
        wind_back=14.0,
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z, "ground_speed_mps": 4.05}
