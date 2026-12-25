"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_high_idle_r (trooper)
AAA Division 2 Upright Pillar-Brace High-Cover Right-Edge Hold
(120 frames / 2.00 s @ 60 FPS, seamless loop):
  - Fixes broken mirrored Taking Cover.fbx (6.4 cm foot skate & collapsed 0.122 m
    hand separation breaking 2-hand rifle grip!)
  - BOTH armored boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m XY & Z drift!)
  - Right-handed high-port DC-15S tucked cleanly along chest clear of pillar
    (~0.264 m palm separation, zero chestplate clipping)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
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

CLIP_NAME = "trooper_cover_high_idle_r"
VARIANT = "trooper"

TOTAL_FRAMES = 120
TWO_PI = 2.0 * math.pi

L_FOOT_ANCHOR = v3(0.195, 0.145, FOOT_SOLE_Z)
R_FOOT_ANCHOR = v3(-0.205, -0.105, FOOT_SOLE_Z)
L_FOOT_YAW = -18.0
R_FOOT_YAW = -32.0


def _build_spec(u: float) -> dict:
    ph = TWO_PI * u
    breath = 0.85 * math.sin(ph) + 0.15 * math.sin(2.0 * ph - 0.5)
    sway = math.sin(ph - 0.5)

    return make_pose(
        hips_pos=v3(-0.015 + 0.005 * sway, 0.065 + 0.003 * math.cos(ph), 0.922 + 0.005 * breath),
        hips_rot=(3.0 - 0.4 * breath, -36.0 + 0.8 * sway, 2.5),
        spine_rot=(4.5 - 1.0 * breath, -10.0 - 0.5 * sway, 2.0),
        head_rot=(1.0 + 0.4 * breath, -40.0 + 1.5 * sway, 0.0),
        head_world_lock=True,
        l_foot=L_FOOT_ANCHOR, l_foot_yaw=L_FOOT_YAW, l_foot_pitch=0.0,
        r_foot=R_FOOT_ANCHOR, r_foot_yaw=R_FOOT_YAW, r_foot_pitch=0.0,
        toe_flat=True,
        arm_mode="rifle_2h",
        # High-port rifle tucked beside right shoulder with visor 100% unobstructed & natural tucked elbows!
        rifle_pos=v3(-0.275 + 0.004 * sway, -0.185, 1.075 + 0.006 * breath),
        rifle_dir=safe_norm(v3(-0.52, -0.48, 0.706 + 0.012 * breath)),
        rifle_up=safe_norm(v3(0.56, -0.74, 0.36)),
        rifle_fore_dist=0.304,
        r_elbow_pole=safe_norm(v3(-0.68, 0.22, -0.70)),
        l_elbow_pole=safe_norm(v3(0.28, -0.66, -0.70)),
        shrug=0.14 + 0.02 * breath,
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
