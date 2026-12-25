"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_crouch_walk (trooper)
Quaternius UAL 1 (CC0) 'Crouch_Fwd_Loop' creeping stealth crouch locomotion
retargeted onto Order66Rig with Battlefront II two-handed DC-15S carriage,
zero-hover dual-boot grounding, and dead-straight visor (64 frames / 1.0667 s).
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

CLIP_NAME = "trooper_crouch_walk"
VARIANT = "trooper"

TOTAL_FRAMES = 64  # 1.0667 s @ 60 FPS (~1.40 m/s matches TrooperController.CROUCH_SPEED!)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Crouch_Fwd_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.075)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        ph_a = phase - 0.35
        return {
            "target_spine2_rot": (14.5, -5.0, 0.0),
            "spine_blend": 0.50,
            "head_rot": (2.5, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(
                -0.175 + 0.012 * math.sin(ph_a),
                -0.285 - 0.008 * math.sin(2.0 * ph_a),
                1.240,
            ),
            "rifle_dir": safe_norm(v3(
                0.46 + 0.018 * math.sin(ph_a),
                -0.880,
                -0.11 + 0.012 * math.cos(2.0 * ph_a),
            )),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.74, 0.16, -0.65)),
            "l_elbow_pole": safe_norm(v3(0.68, -0.16, -0.71)),
            "shrug": 0.18,
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        }

    frames, min_z, footsteps = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=0.0,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
