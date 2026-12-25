"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_launch (jedi)
AAA Jedi: Survivor / Force Unleashed Instantaneous Force-Jump Takeoff
(30 frames / 0.50 s @ 60 FPS, non-looping, apex_sec = 0.22 s):
  - Synchronized EXACTLY with JediController._try_start_jump() (which applies
    velocity.y = JUMP_VELOCITY immediately at t=0.00 s and locks 0.22 s!):
      * ZERO pre-jump squatting while already rising in mid-air (fixes delayed
        Jump Up.fbx crouch!)
      * f00: Loaded instantaneous spring-off from grounded toes (Z = FOOT_SOLE_Z)
      * f00 -> f06 (0.00..0.10 s): Explosive triple-extension toe-off push
      * f06 -> f20 (0.10..0.33 s): Agile forward-ready Force-leap drive with
        staggered lead left knee & poised right-hand lightsaber diagonal sweep
      * f20 -> f30 (0.33..0.50 s): Seamless trajectory handoff matching
        jedi_jump_air.py's EXACT hips_z (~1.02 m) and staggered airborne pose
        with ZERO vertical pop and ZERO unintended horizontal root drift!
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    build_keyframed_clip,
    make_pose,
    safe_norm,
    v3,
)

CLIP_NAME = "jedi_jump_launch"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    # f00: Instant explosive coiled spring-off from grounded boots (Z = FOOT_SOLE_Z = 0.019 m!)
    p_spring = make_pose(
        hips_pos=v3(0.00, 0.01, 0.85),
        hips_rot=(12.0, -16.0, -1.5),
        spine_rot=(10.0, 8.0, 1.0),
        head_rot=(-2.0, 0.0, 0.0),
        l_foot=v3(0.15, -0.14, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=16.0,
        r_foot=v3(-0.16, 0.14, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=20.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.24, -0.22, 0.98),
        blade_dir=safe_norm(v3(-0.56, -0.44, 0.70)),
        hilt_palm_hint=safe_norm(v3(0.56, -0.48, 0.67)),
        r_elbow_pole=safe_norm(v3(-0.62, 0.42, -0.66)),
        l_hand_pos=v3(0.28, -0.32, 1.06),
        l_hand_grip=safe_norm(v3(-0.78, -0.52, 0.35)),
        l_hand_palm=safe_norm(v3(-0.25, -0.35, -0.90)),
        l_elbow_pole=safe_norm(v3(0.68, 0.38, -0.62)),
        r_fingers="grip_saber",
        l_fingers="force_open",
        shrug=0.22,
    )

    # f05 (0.083s): Explosive triple-extension toe-off — trailing toes still kissing floor, lead knee driving UP!
    p_toeoff = make_pose(
        hips_pos=v3(0.00, -0.01, 0.98),
        hips_rot=(7.0, -18.0, -2.5),
        spine_rot=(7.0, 10.0, 1.5),
        head_rot=(-4.0, 0.5, 0.0),
        l_foot=v3(0.19, -0.24, 0.17), l_foot_yaw=11.0, l_foot_pitch=24.0, toe_flat=False,
        r_foot=v3(-0.18, 0.16, FOOT_SOLE_Z), r_foot_yaw=-22.0, r_foot_pitch=46.0,
        l_knee_pole=safe_norm(v3(0.20, -0.96, 0.18)),
        r_knee_pole=safe_norm(v3(-0.34, -0.92, 0.12)),
        arm_mode="saber_1h",
        hilt_pos=v3(-0.36, -0.18, 1.12),
        blade_dir=safe_norm(v3(-0.68, -0.10, 0.73)),
        hilt_palm_hint=safe_norm(v3(0.48, -0.60, 0.64)),
        r_elbow_pole=safe_norm(v3(-0.62, 0.38, -0.68)),
        l_hand_pos=v3(0.38, -0.38, 1.32),
        l_hand_grip=safe_norm(v3(-0.82, -0.48, 0.31)),
        l_hand_palm=safe_norm(v3(-0.28, -0.38, -0.88)),
        l_elbow_pole=safe_norm(v3(0.70, 0.36, -0.62)),
        r_fingers="grip_saber",
        l_fingers="force_open",
        shrug=0.28,
    )

    # f13 (0.22s — apex_sec / end of _anim_lock_timer): Agile upward Force-leap posture!
    p_ascent = make_pose(
        hips_pos=v3(0.004, -0.025, 1.035),
        hips_rot=(9.0, -18.5, -3.0),
        spine_rot=(9.5, 12.0, 2.5),
        head_rot=(2.0, 1.5, -0.4),
        l_foot=v3(0.235, -0.305, 0.325), l_foot_yaw=12.0, l_foot_pitch=28.0, toe_flat=False,
        r_foot=v3(-0.250, 0.195, 0.165), r_foot_yaw=-24.0, r_foot_pitch=42.0,
        l_knee_pole=safe_norm(v3(0.20, -0.96, 0.16)),
        r_knee_pole=safe_norm(v3(-0.40, -0.91, 0.10)),
        arm_mode="saber_1h",
        hilt_pos=v3(-0.42, -0.18, 1.18),
        blade_dir=safe_norm(v3(-0.74, 0.12, 0.66)),
        hilt_palm_hint=safe_norm(v3(0.44, -0.66, 0.61)),
        r_elbow_pole=safe_norm(v3(-0.60, 0.36, -0.71)),
        l_hand_pos=v3(0.45, -0.38, 1.39),
        l_hand_grip=safe_norm(v3(-0.84, -0.46, 0.28)),
        l_hand_palm=safe_norm(v3(-0.28, -0.38, -0.88)),
        l_elbow_pole=safe_norm(v3(0.70, 0.36, -0.62)),
        r_fingers="grip_saber",
        l_fingers="force_open",
        shrug=0.20,
    )

    # f30 (0.50s): Exact seamless handoff matching jedi_jump_air.py frame 0 (ZERO pop!)
    p_handoff = make_pose(
        hips_pos=v3(0.004, -0.025, 1.020),
        hips_rot=(10.2, -18.5, -3.2),
        spine_rot=(11.1, 12.9, 2.95),
        head_rot=(7.0, 1.5, -0.4),
        l_foot=v3(0.245, -0.315, 0.315), l_foot_yaw=12.0, l_foot_pitch=28.0, toe_flat=False,
        r_foot=v3(-0.265, 0.185, 0.195), r_foot_yaw=-24.0, r_foot_pitch=40.0,
        l_knee_pole=safe_norm(v3(0.20, -0.96, 0.16)),
        r_knee_pole=safe_norm(v3(-0.40, -0.91, 0.10)),
        arm_mode="saber_1h",
        hilt_pos=v3(-0.425, -0.175, 1.16),
        blade_dir=safe_norm(v3(-0.74, 0.16, 0.65)),
        hilt_palm_hint=safe_norm(v3(0.44, -0.66, 0.61)),
        r_elbow_pole=safe_norm(v3(-0.60, 0.36, -0.71)),
        l_hand_pos=v3(0.46, -0.37, 1.37),
        l_hand_grip=safe_norm(v3(-0.84, -0.46, 0.28)),
        l_hand_palm=safe_norm(v3(-0.28, -0.38, -0.88)),
        l_elbow_pole=safe_norm(v3(0.70, 0.36, -0.62)),
        r_fingers="grip_saber",
        l_fingers="force_open",
        shrug=0.16,
    )

    frames, _, footsteps = build_keyframed_clip(
        rig,
        [
            (0, p_spring, "linear", 0.0),
            (5, p_toeoff, "ease_out", 0.0),
            (13, p_ascent, "smooth", 0.0),
            (30, p_handoff, "smoother", 0.0),
        ],
        loop=False,
        enable_robe=True,
        ground_mode="airborne",
        air_updraft=14.0,
        wind_back=8.0,
    )
    return frames, {
        "loop": False,
        "apex_sec": 0.22,
        "footsteps": footsteps or [0.02],
        "min_z": FOOT_SOLE_Z,
    }
