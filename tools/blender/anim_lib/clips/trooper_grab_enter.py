"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_grab_enter (trooper) -- v2.2.0 Phase 1A
0.30 s abrupt telekinetic Force-grip choke-clutch lift shock (18 frames):
  - starts grounded in exact trooper_aim_pose(), snaps violently upward as the invisible
    Force grip clamps around the throat, ripping the left hand off the DC-15S forend to
    claw at the collar while boots drag off the floor and swing airborne
  - ends seamlessly on the EXACT frame-0 pose of trooper_force_grabbed (0.0 deg handoff!)
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, keyframed, nv, trooper_aim
from anim_lib.clips.trooper_force_grabbed import _solve_force_grabbed_frame
from anim_lib.core import (
    MixamoCache,
    RigInfo,
    blend_clip_tail_to_frame,
    simulate_robe_bones,
    v3,
)

CLIP_NAME = "trooper_grab_enter"
VARIANT = "trooper"

TOTAL_FRAMES = 18  # 0.300 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    A = trooper_aim()

    # f05: Sudden telekinetic throat-yank shock (toes peeling off floor, left hand ripping to collar)
    p_shock = P(
        A,
        hips_pos=v3(0.008, -0.025, 1.075),
        hips_rot=(-4.0, -10.0, 2.0),
        spine_rot=(-10.0, -6.0, 0.0),
        head_rot=(-15.0, 6.0, -4.0),
        head_world_lock=False,
        l_foot=v3(0.185, -0.220, 0.085), l_foot_yaw=10.0, l_foot_pitch=34.0, toe_flat=False,
        r_foot=v3(-0.185, -0.045, 0.060), r_foot_yaw=-12.0, r_foot_pitch=38.0,
        arm_mode="free",
        r_hand_pos=v3(-0.335, -0.205, 1.245),
        r_hand_grip=nv(0.55, -0.78, 0.28),
        r_hand_palm=nv(0.76, 0.28, -0.58),
        l_hand_pos=v3(0.160, -0.340, 1.475),
        l_hand_grip=nv(0.42, -0.58, 0.70),
        l_hand_palm=nv(-0.44, 0.80, -0.38),
        r_elbow_pole=nv(-0.76, 0.38, -0.52),
        l_elbow_pole=nv(0.72, -0.08, -0.68),
        r_fingers="grip_rifle_r",
        l_fingers="force_claw",
        shrug=0.34,
    )

    # f11: Hoisted cleanly airborne; left claw raking collar, right arm dropping outward clutching DC-15S
    p_hoist = P(
        p_shock,
        hips_pos=v3(0.018, -0.024, 1.220),
        hips_rot=(-8.5, 4.0, 3.0),
        spine_rot=(-15.0, -10.0, -2.0),
        head_rot=(-17.0, 12.0, -6.0),
        head_world_lock=False,
        l_foot=v3(0.195, -0.175, 0.420), l_foot_yaw=14.0, l_foot_pitch=44.0, toe_flat=False,
        r_foot=v3(-0.180, -0.085, 0.275), r_foot_yaw=-14.0, r_foot_pitch=46.0,
        r_hand_pos=v3(-0.405, -0.155, 1.130),
        r_hand_grip=nv(0.62, -0.68, 0.36),
        r_hand_palm=nv(0.70, 0.26, -0.66),
        l_hand_pos=v3(0.115, -0.285, 1.575),
        l_hand_grip=nv(0.42, -0.56, 0.70),
        l_hand_palm=nv(-0.44, 0.80, -0.38),
        r_elbow_pole=nv(-0.72, 0.48, -0.50),
        l_elbow_pole=nv(0.66, -0.08, -0.74),
        shrug=0.36,
    )

    keys = [
        (0, A, "linear", 0.0),
        (5, p_shock, "snap_attack", 0.0),
        (11, p_hoist, "ease_out", 0.0),
        (TOTAL_FRAMES, p_hoist, "smooth", 0.0),
    ]
    frames = keyframed(rig, keys, robe=False, ground="airborne")

    # Geodesically lock tail [f11..f18] onto the EXACT frame-0 pose of trooper_force_grabbed!
    _, prev_wr = _solve_force_grabbed_frame(rig, -2.0 * 3.141592653589793 / 90.0)
    grab_f0 = _solve_force_grabbed_frame(rig, 0.0, prev_wr=prev_wr)
    blend_clip_tail_to_frame(rig, frames, grab_f0, start_idx=10)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(5 / 60.0, 3),
        "footsteps": [],
    }
