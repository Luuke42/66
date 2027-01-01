"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_run (trooper)
Real human optical motion-capture ('Run Forward.fbx') retargeted onto Order66Rig with
heavy-armor vertical bounce damping (eliminating cartoonish flight-phase hopping),
Battlefront II two-handed DC-15S combat carry, zero-hover stance foot grounding,
and dead-straight forward visor (44 frames / 0.7333 s @ 60 FPS).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    UP,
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

CLIP_NAME = "trooper_run"
VARIANT = "trooper"

TOTAL_FRAMES = 44  # 0.7333 s @ 60 FPS (matches TrooperController.RUN_SPEED = 3.75 m/s)
TARGET_GROUND_SPEED_MPS = 3.92


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_retargeted(
        "Run Forward.fbx",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    damp_locomotion_bounce(rig, mc, hip_bob_scale=0.50, max_double_air_z=0.040, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.068)
    calibrate_stride_to_speed(rig, mc, TARGET_GROUND_SPEED_MPS, loop=True)
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.068)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.35
        return {
            "target_spine2_rot": (11.0, -3.5, 0.0),
            "spine_blend": 0.48,
            "head_rot": (1.5, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(
                -0.155 + 0.016 * math.sin(ph_a),
                -0.232 - 0.010 * math.sin(2.0 * ph_a),
                1.168 + 0.006 * math.sin(2.0 * ph_a),
            ),
            "rifle_dir": safe_norm(v3(
                0.63 + 0.032 * math.sin(ph_a),
                -0.732,
                -0.25 + 0.020 * math.cos(2.0 * ph_a),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.74, 0.20, -0.64)),
            "l_elbow_pole": safe_norm(v3(0.70, -0.16, -0.69)),
            "shrug": 0.16,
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
