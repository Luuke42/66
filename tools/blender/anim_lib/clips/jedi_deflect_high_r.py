"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_high_r (jedi)
Episode III crisp high-right blaster intercept (32 frames / 0.533 s @ 60 FPS):
weight drives into right flank, torso opens right, two-handed high-right diagonal
blade ward with explosive return-flick and smooth settle into ready stance.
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

CLIP_NAME = "jedi_deflect_high_r"
VARIANT = "jedi"


def _ready_pose() -> dict:
    return make_pose(
        hips_pos=v3(0.006, -0.006, 0.968),
        hips_rot=(2.4, -24.0, -0.6),
        spine_rot=(1.6, 12.4, 0.55),
        head_rot=(-0.6, 1.5, -0.15),
        l_foot=v3(0.145, -0.175, FOOT_SOLE_Z),
        l_foot_yaw=10.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-32.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.105, -0.355, 1.155),
        blade_dir=safe_norm(v3(0.24, -0.66, 0.71)),
        hilt_palm_hint=safe_norm(v3(0.74, 0.28, -0.30)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.66, 0.40, -0.63)),
        l_elbow_pole=safe_norm(v3(0.62, 0.34, -0.71)),
        shrug=0.08,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    p_ready = _ready_pose()

    # Frame 7 (0.12 s): Bold high-right strong-side diagonal blade intercept shielding upper-right quadrant
    p_intercept = make_pose(
        hips_pos=v3(-0.056, -0.032, 0.926),
        hips_rot=(6.0, -38.0, 3.6),
        spine_rot=(5.6, -16.0, 4.6),
        head_rot=(-2.5, -10.0, 2.0),
        l_foot=v3(0.140, -0.185, FOOT_SOLE_Z),
        l_foot_yaw=6.0,
        r_foot=v3(-0.195, 0.155, FOOT_SOLE_Z),
        r_foot_yaw=-38.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.275, -0.435, 1.375),
        blade_dir=safe_norm(v3(0.72, -0.36, 0.59)),
        hilt_palm_hint=safe_norm(v3(0.64, 0.58, -0.50)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.86, 0.26, -0.44)),
        l_elbow_pole=safe_norm(v3(0.54, 0.28, -0.79)),
        shrug=0.24,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 13 (0.22 s): Explosive counter-flick redirecting blaster bolt straight back right-forward
    p_flick = make_pose(
        hips_pos=v3(-0.064, -0.048, 0.932),
        hips_rot=(5.4, -34.0, 2.8),
        spine_rot=(5.0, -10.0, 3.4),
        head_rot=(-2.0, -9.0, 1.2),
        l_foot=v3(0.140, -0.185, FOOT_SOLE_Z),
        l_foot_yaw=6.0,
        r_foot=v3(-0.195, 0.155, FOOT_SOLE_Z),
        r_foot_yaw=-38.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.245, -0.490, 1.335),
        blade_dir=safe_norm(v3(0.60, -0.60, 0.52)),
        hilt_palm_hint=safe_norm(v3(0.60, 0.56, -0.57)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.84, 0.24, -0.49)),
        l_elbow_pole=safe_norm(v3(0.56, 0.26, -0.78)),
        shrug=0.19,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 22 (0.37 s): Controlled recoil settle returning to guard
    p_settle = make_pose(
        hips_pos=v3(-0.018, -0.014, 0.960),
        hips_rot=(3.2, -28.0, 0.8),
        spine_rot=(2.6, 5.0, 1.4),
        head_rot=(-0.8, -2.0, 0.3),
        l_foot=v3(0.145, -0.175, FOOT_SOLE_Z),
        l_foot_yaw=10.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-32.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.160, -0.390, 1.215),
        blade_dir=safe_norm(v3(0.36, -0.62, 0.69)),
        hilt_palm_hint=safe_norm(v3(0.70, 0.36, -0.40)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.74, 0.34, -0.58)),
        l_elbow_pole=safe_norm(v3(0.60, 0.32, -0.73)),
        shrug=0.11,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    keyframes = [
        (0, p_ready, "linear", 0.0),
        (7, p_intercept, "snap_attack", 0.08),
        (13, p_flick, "overshoot", 0.06),
        (22, p_settle, "smooth", 0.04),
        (32, p_ready, "smoother", 0.0),
    ]
    frames, min_z, footsteps = build_keyframed_clip(
        rig,
        keyframes,
        loop=False,
        enable_robe=True,
        ground_mode="min_floor",
        wind_back=5.0,
    )
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.13,
        "footsteps": footsteps,
        "min_z": min_z,
    }
