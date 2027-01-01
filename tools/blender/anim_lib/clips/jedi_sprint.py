"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_sprint (jedi)
Quaternius UAL 1 (CC0) 'Sprint_Loop' high-speed Jedi sprint (36 frames / 0.60 s
@ 60 FPS, seamless loop) with forward torso lean, streaming rear-angled lightsaber,
natural UAL1 pumping LeftArm, and zero-hover stance foot grounding.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    calibrate_stride_to_speed,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_sprint"
VARIANT = "jedi"

TOTAL_FRAMES = 38  # 0.633 s @ 60 FPS (v2.2.0: 190 spm athletic cadence)
TARGET_GROUND_SPEED_MPS = 6.60  # v2.2.0: true planted-foot speed within 6.2..7.0 m/s (JediController sprint 6.2..7.6)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Sprint_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.085, max_side_lift_fix=0.110)
    # v2.2.0: the raw UAL sprint plants at ~9.9 m/s (over-long elite stride -> heavy foot slip at 7.6 m/s).
    # Re-author the stride via exact leg IK so the measured planted-foot speed lands at 6.6 m/s.
    calibrate_stride_to_speed(rig, mc, TARGET_GROUND_SPEED_MPS, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.085, max_side_lift_fix=0.110)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.30
        # Episode III / Battlefront II high-speed Jedi sprint: saber trails sleekly back-and-outward clear of cloak.
        return {
            "head_rot": (3.0, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(
                -0.365 + 0.024 * math.sin(ph_a),
                0.045 - 0.075 * math.cos(ph_a),
                0.985 - 0.018 * math.cos(2.0 * ph_a),
            ),
            "blade_dir": safe_norm(v3(
                -0.48 - 0.05 * math.sin(ph_a),
                0.87 - 0.05 * math.cos(ph_a),
                0.08 + 0.06 * math.cos(ph_a),
            )),
            "hilt_palm_hint": safe_norm(v3(0.46, 0.42, -0.78)),
            "r_elbow_pole": safe_norm(v3(-0.54, 0.54, -0.65)),
            "shrug": 0.16,
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=6.5,
        enable_robe=True,
        ground_mode="cycle_shift",
        wind_back=22.0,
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
