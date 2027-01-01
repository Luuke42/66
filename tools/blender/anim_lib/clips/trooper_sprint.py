"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_sprint (trooper)
Quaternius UAL 1 (CC0) 'Sprint_Loop' aggressive human sprint drive retargeted onto
Order66Rig with Battlefront II cross-chest DC-15S sprint retention, zero-hover foot
grounding, and dead-straight forward visor (36 frames / 0.600 s @ 60 FPS).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    calibrate_stride_to_speed,
    damp_locomotion_bounce,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    smooth_clip_quats,
    v3,
)

CLIP_NAME = "trooper_sprint"
VARIANT = "trooper"

TOTAL_FRAMES = 36  # 0.600 s @ 60 FPS
TARGET_GROUND_SPEED_MPS = 4.45  # v2.2.0: true planted-foot speed (TrooperController.SPRINT_SPEED = 4.05 m/s)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    # v2.2.0: re-sourced from the grounded Mixamo 'Run Forward' drive (the UAL sprint planted at
    # ~9.8 m/s with a bouncing 3-contact cycle). Armored 501st sprint: heavy, grounded, 2 clean contacts.
    mc = mixamo.load_retargeted(
        "Run Forward.fbx",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    damp_locomotion_bounce(rig, mc, hip_bob_scale=0.55, max_double_air_z=0.045, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.070)
    calibrate_stride_to_speed(rig, mc, TARGET_GROUND_SPEED_MPS, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.070)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.30
        return {
            "target_spine2_rot": (14.0, -3.0, 0.0),
            "spine_blend": 0.40,
            "head_rot": (2.5, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(
                -0.162 + 0.026 * math.sin(ph_a),
                -0.250 - 0.018 * math.sin(2.0 * ph_a),
                1.158 + 0.012 * math.sin(2.0 * ph_a),
            ),
            "rifle_dir": safe_norm(v3(
                0.64 + 0.055 * math.sin(ph_a),
                -0.730,
                -0.23 + 0.032 * math.cos(2.0 * ph_a),
            )),
            "rifle_up": safe_norm(v3(0.06 * math.sin(ph_a), 0.14, 0.988)),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.74, 0.22, -0.64)),
            "l_elbow_pole": safe_norm(v3(0.72, -0.14, -0.68)),
            "shrug": 0.20,
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=3.5,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    smooth_clip_quats(rig, frames, loop=True, strength=0.45, passes=2, bone_filter={"LeftFoot", "RightFoot"})
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
