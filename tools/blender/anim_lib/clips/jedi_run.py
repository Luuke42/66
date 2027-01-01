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
    calibrate_stride_to_speed,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_run"
VARIANT = "jedi"

TOTAL_FRAMES = 42  # 0.700 s @ 60 FPS
TARGET_GROUND_SPEED_MPS = 4.60  # v2.2.0: true planted-foot speed (JediController run band 3.1..5.1 m/s)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Jog_Fwd_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.075)
    # v2.2.0: raw UAL jog plants at ~7.9 m/s; balance the stride to the controller run band.
    calibrate_stride_to_speed(rig, mc, TARGET_GROUND_SPEED_MPS, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.075)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.35
        # Episode III / Battlefront II dynamic Jedi run: blade sweeps cleanly back-and-outward beside right hip.
        return {
            "head_rot": (2.5, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(
                -0.320 + 0.022 * math.sin(ph_a),
                -0.090 - 0.082 * math.cos(ph_a),
                0.990 - 0.016 * math.cos(2.0 * ph_a),
            ),
            "blade_dir": safe_norm(v3(
                -0.56 - 0.05 * math.sin(ph_a),
                0.81 - 0.06 * math.cos(ph_a),
                -0.16 + 0.06 * math.cos(ph_a),
            )),
            "hilt_palm_hint": safe_norm(v3(0.52, 0.38, -0.76)),
            "r_elbow_pole": safe_norm(v3(-0.50, 0.56, -0.66)),
            "shrug": 0.12,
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
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
