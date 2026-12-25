"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_land (jedi)
AAA Jedi: Survivor / Ghost of Tsushima Zero-Slide Athletic Force-Jump Landing
(36 frames / 0.60 s @ 60 FPS, non-looping, apex_sec = 0.13 s):
  - Replaces drifting Jumping Down.fbx (which had a 33.6 cm horizontal hips_y
    teleport/slide and hovered at f00!)
  - Synchronized EXACTLY with JediController touchdown (played on first frame
    of is_on_floor()):
      * f00 (0.00 s): Immediate staggered two-boot ground contact at Z = FOOT_SOLE_Z
        matching jedi_jump_air.py hips_y ≈ 0.00 m with ZERO teleport pop!
      * f00 -> f08 (0.00..0.13 s): Deep athletic elastic knee compression absorbing
        vertical impact while BOTH boots stay 100% locked at constant floor coords
        (0.0000 m foot skating!)
      * f08 -> f22 (0.13..0.37 s): Controlled Force-balanced rebound rise
      * f22 -> f36 (0.37..0.60 s): Crisp martial settle into exact jedi_ready_pose()
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    build_keyframed_clip,
    jedi_ready_pose,
    make_pose,
    pin_feet_zero_slide,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_jump_land"
VARIANT = "jedi"

L_LAND_FOOT = v3(0.185, -0.220, FOOT_SOLE_Z)
R_LAND_FOOT = v3(-0.195, 0.190, FOOT_SOLE_Z)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    # f00: Immediate touchdown balls-of-feet contact (zero horizontal teleport from jedi_jump_air!)
    p_touch = make_pose(
        hips_pos=v3(0.00, -0.02, 0.94),
        hips_rot=(11.0, -18.0, -2.0),
        spine_rot=(10.0, 10.0, 1.5),
        head_rot=(5.0, 1.0, 0.0),
        l_foot=L_LAND_FOOT, l_foot_yaw=11.0, l_foot_pitch=10.0,
        r_foot=R_LAND_FOOT, r_foot_yaw=-22.0, r_foot_pitch=14.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.14, -0.34, 1.08),
        blade_dir=safe_norm(v3(-0.46, -0.62, 0.63)),
        hilt_palm_hint=safe_norm(v3(0.68, 0.24, 0.22)),
        hilt_grip_sep=0.135,
        r_elbow_pole=safe_norm(v3(-0.48, 0.44, -0.76)),
        l_elbow_pole=safe_norm(v3(0.58, 0.30, -0.76)),
        shrug=0.22,
    )

    # f08 (0.133s — impact compression bottom): Deep elastic Jedi shock absorption!
    p_absorb = make_pose(
        hips_pos=v3(0.01, -0.04, 0.72),
        hips_rot=(20.0, -18.0, -1.5),
        spine_rot=(16.0, 8.0, 1.0),
        head_rot=(4.0, 1.0, 0.0),
        l_foot=L_LAND_FOOT, l_foot_yaw=11.0, l_foot_pitch=0.0,
        r_foot=R_LAND_FOOT, r_foot_yaw=-22.0, r_foot_pitch=8.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.16, -0.40, 0.88),
        blade_dir=safe_norm(v3(-0.54, -0.66, 0.52)),
        hilt_palm_hint=safe_norm(v3(0.70, 0.24, 0.24)),
        hilt_grip_sep=0.135,
        r_elbow_pole=safe_norm(v3(-0.52, 0.42, -0.74)),
        l_elbow_pole=safe_norm(v3(0.62, 0.28, -0.73)),
        shrug=0.28,
    )

    # f20 (0.333s): Athletic rebound rise while gathering rear boot cleanly
    p_rise = make_pose(
        hips_pos=v3(0.00, -0.01, 0.94),
        hips_rot=(5.0, -17.0, -0.8),
        spine_rot=(4.5, 8.0, 0.6),
        head_rot=(0.5, 1.2, 0.0),
        l_foot=v3(0.155, -0.165, FOOT_SOLE_Z), l_foot_yaw=10.5, l_foot_pitch=0.0,
        r_foot=v3(-0.165, 0.145, FOOT_SOLE_Z + 0.018), r_foot_yaw=-22.0, r_foot_pitch=6.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.08, -0.31, 1.04),
        blade_dir=safe_norm(v3(-0.38, -0.68, 0.62)),
        hilt_palm_hint=safe_norm(v3(0.68, 0.24, 0.20)),
        hilt_grip_sep=0.135,
        r_elbow_pole=safe_norm(v3(-0.38, 0.45, -0.80)),
        l_elbow_pole=safe_norm(v3(0.56, 0.30, -0.77)),
        shrug=0.22,
    )

    frames, min_z, footsteps = build_keyframed_clip(
        rig,
        [
            (0, p_touch, "linear", 0.0),
            (8, p_absorb, "ease_out", 0.0),
            (20, p_rise, "smooth", 0.0),
            (36, ready, "smoother", 0.0),
        ],
        loop=False,
        enable_robe=True,
        ground_mode="min_floor",
        air_updraft=4.0,
    )
    # Lock BOTH landing boots firmly during impact compression (f00..f14) -> ZERO landing foot skate!
    pin_feet_zero_slide(
        rig,
        frames[:14],
        mode="stationary",
        l_target=L_LAND_FOOT,
        r_target=R_LAND_FOOT,
        l_yaw=11.0,
        r_yaw=-22.0,
        l_pitch=0.0,
        r_pitch=4.0,
        toe_flat=True,
        loop=False,
    )
    return frames, {
        "loop": False,
        "apex_sec": 0.13,
        "footsteps": footsteps or [0.02],
        "min_z": min_z,
    }
