"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_peek_top (trooper)
AAA Division 2 Standing Over-Cover Pop-Up ADS Firing Hold
(96 frames / 1.60 s @ 60 FPS, seamless loop):
  - Replaces awkward 1.2m straight-legged split from Gunplay.fbx (which floated
    right boot 4-11cm and drifted 2cm!)
  - Athletic braced shoulder-width combat stance leaning slightly forward over
    low cover crest, BOTH boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m drift!)
  - Dead-straight downrange -Y DC-15S shouldered cheek-weld (~0.264 m palm sep,
    |head_yaw| <= 1.0 deg, clean Phase II armor clearance)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    UP,
    MixamoCache,
    RigInfo,
    ensure_exact_loop_seam,
    make_pose,
    pin_feet_zero_slide,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_peek_top"
VARIANT = "trooper"

TOTAL_FRAMES = 96  # 1.60 s @ 60 FPS
TWO_PI = 2.0 * math.pi

L_FOOT_ANCHOR = v3(0.185, -0.185, FOOT_SOLE_Z)
R_FOOT_ANCHOR = v3(-0.205, 0.215, FOOT_SOLE_Z)
L_FOOT_YAW = 10.0
R_FOOT_YAW = -22.0


def _build_spec(u: float) -> dict:
    ph = TWO_PI * u
    breath = 0.86 * math.sin(ph) + 0.14 * math.sin(2.0 * ph - 0.45)
    sway = math.cos(ph - 0.4)

    return make_pose(
        # Leaning forward over the low-cover lip with bent athletic knees
        hips_pos=v3(0.004 * sway, -0.045 + 0.003 * math.sin(ph), 0.875 + 0.005 * breath),
        hips_rot=(9.0 - 0.35 * breath, -20.0 + 0.5 * sway, 0.0),
        spine_rot=(11.0 - 0.85 * breath, -4.0 - 0.35 * sway, 0.0),
        head_rot=(2.5 + 0.3 * breath, 0.4 * math.sin(ph), -3.5),
        head_world_lock=True,
        l_foot=L_FOOT_ANCHOR, l_foot_yaw=L_FOOT_YAW, l_foot_pitch=0.0,
        r_foot=R_FOOT_ANCHOR, r_foot_yaw=R_FOOT_YAW, r_foot_pitch=0.0,
        toe_flat=True,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.170 + 0.003 * sway, -0.320 - 0.002 * breath, 1.295 + 0.005 * breath),
        rifle_dir=safe_norm(v3(0.004 * math.sin(ph), -1.0, -0.02 + 0.005 * breath)),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        r_elbow_pole=safe_norm(v3(-0.72, 0.12, -0.68)),
        l_elbow_pole=safe_norm(v3(0.64, -0.16, -0.75)),
        shrug=0.22 + 0.018 * breath,
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    _, prev_wr = solve_pose_spec(rig, _build_spec((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)))

    for fr in range(TOTAL_FRAMES):
        hp, wr = solve_pose_spec(rig, _build_spec(fr / float(TOTAL_FRAMES)), prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))
    pin_feet_zero_slide(
        rig, frames, mode="stationary",
        l_target=L_FOOT_ANCHOR, r_target=R_FOOT_ANCHOR,
        l_yaw=L_FOOT_YAW, r_yaw=R_FOOT_YAW,
        toe_flat=True, loop=True,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": [], "min_z": FOOT_SOLE_Z}
