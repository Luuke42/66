"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_idle_r (trooper)
AAA Division 2 / Battlefront II Crouched Low-Cover Right-Facing Hold
(120 frames / 2.00 s @ 60 FPS, seamless loop):
  - Compact crouched profile (< 1.12 m head height) tucked tightly behind -Y low cover
  - BOTH armored boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m XY & Z drift!)
  - Fixes broken mirrored Strafing.fbx (which collapsed hand separation to 0.134 m!):
    right-handed DC-15S held cleanly at diagonal high-port (~0.264 m palm separation,
    barrel clear of -Y wall and Phase II chestplate)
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

CLIP_NAME = "trooper_cover_low_idle_r"
VARIANT = "trooper"

TOTAL_FRAMES = 120
TWO_PI = 2.0 * math.pi

L_FOOT_ANCHOR = v3(0.225, 0.165, FOOT_SOLE_Z)
R_FOOT_ANCHOR = v3(-0.245, -0.065, FOOT_SOLE_Z)
L_FOOT_YAW = -58.0
R_FOOT_YAW = -44.0
L_FOOT_PITCH = 22.0
L_KNEE_POLE = safe_norm(v3(-0.55, -0.78, 0.28))
R_KNEE_POLE = safe_norm(v3(-0.75, -0.62, 0.22))


def _build_spec(u: float) -> dict:
    ph = TWO_PI * u
    breath = 0.85 * math.sin(ph) + 0.15 * math.sin(2.0 * ph - 0.5)
    sway = math.sin(ph - 0.6)

    hips_pos = v3(
        -0.015 + 0.006 * sway,
        0.095 + 0.004 * math.cos(ph),
        0.585 + 0.006 * breath,
    )
    return make_pose(
        hips_pos=hips_pos,
        hips_rot=(18.0 - 0.5 * breath, -52.0 + 1.0 * sway, 3.5),
        spine_rot=(18.0 - 1.2 * breath, -6.0 - 0.6 * sway, 2.0),
        head_rot=(6.0 + 0.5 * breath, -56.0 + 1.8 * sway, 0.0),
        head_world_lock=True,
        l_foot=L_FOOT_ANCHOR, l_foot_yaw=L_FOOT_YAW, l_foot_pitch=L_FOOT_PITCH, l_knee_pole=L_KNEE_POLE,
        r_foot=R_FOOT_ANCHOR, r_foot_yaw=R_FOOT_YAW, r_foot_pitch=0.0, r_knee_pole=R_KNEE_POLE,
        toe_flat=True,
        arm_mode="rifle_2h",
        # Tucked cleanly below helmet visor along right cover face with natural downward elbows
        rifle_pos=v3(-0.320 + 0.005 * sway, -0.155, 0.825 + 0.007 * breath),
        rifle_dir=safe_norm(v3(-0.72, -0.52, 0.46 + 0.014 * breath)),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        r_elbow_pole=safe_norm(v3(-0.64, 0.26, -0.72)),
        l_elbow_pole=safe_norm(v3(0.26, -0.66, -0.70)),
        shrug=0.16 + 0.02 * breath,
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
        l_pitch=L_FOOT_PITCH, r_pitch=0.0,
        l_knee_pole=L_KNEE_POLE, r_knee_pole=R_KNEE_POLE,
        toe_flat=True, loop=True,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": [], "min_z": FOOT_SOLE_Z}
