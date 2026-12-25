"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_crouch_idle (trooper)
Quaternius UAL 1 (CC0) 'Crouch_Idle_Loop' organic crouched stance & breathing
retargeted onto Order66Rig with bolted zero-drift boots, Battlefront II crouched
DC-15S aim-ready carriage, and dead-straight forward visor (144 frames / 2.40 s).
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    UP,
    MixamoCache,
    RigInfo,
    enforce_foot_lock_ik,
    ensure_exact_loop_seam,
    ground_mocap_stance_feet_ik,
    layer_upper_body_on_mocap,
    safe_norm,
    v3,
)

CLIP_NAME = "trooper_crouch_idle"
VARIANT = "trooper"

TOTAL_FRAMES = 144  # 2.40 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    mc = mixamo.load_quaternius(
        "Crouch_Idle_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    ground_mocap_stance_feet_ik(rig, mc, loop=True, contact_band=0.075)
    # Bolt both crouched boots rock-solid on the floor (0.000m idle drift!)
    enforce_foot_lock_ik(rig, mc, toe_flat=True, lock_l=True, lock_r=True)

    def _upper_fn(phase: float, _hp: Vector, _wr: Dict[str, Matrix]) -> dict:
        breath = math.sin(phase)
        return {
            "target_spine2_rot": (12.0 - 0.8 * breath, -6.0, 0.0),
            "spine_blend": 0.55,
            "head_rot": (2.0 + 0.3 * breath, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.175, -0.265, 1.245 + 0.005 * breath),
            "rifle_dir": safe_norm(v3(0.42, -0.900, -0.08 + 0.008 * breath)),
            "rifle_up": UP.copy(),
            "rifle_fore_dist": 0.304,
            "r_elbow_pole": safe_norm(v3(-0.74, 0.16, -0.65)),
            "l_elbow_pole": safe_norm(v3(0.68, -0.16, -0.71)),
            "shrug": 0.18,
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        }

    frames, min_z, _ = layer_upper_body_on_mocap(
        rig,
        mc,
        _upper_fn,
        spine_lean_pitch=0.0,
        enable_robe=False,
        ground_mode="cycle_shift",
        loop=True,
    )
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
