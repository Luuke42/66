"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_high_l (jedi)
Episode III crisp high-left blaster intercept (32 frames / 0.533 s @ 60 FPS):
athletic shift onto lead left leg, torso opens left, two-handed high-left diagonal
blade ward with sharp wrist return-flick and smooth settle into ready stance.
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

CLIP_NAME = "jedi_deflect_high_l"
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

    # Frame 7 (0.12 s): Bold high-left Episode III diagonal cross-ward shielding head & left flank
    p_intercept = make_pose(
        hips_pos=v3(0.056, -0.036, 0.928),
        hips_rot=(5.8, -4.0, -3.5),
        spine_rot=(5.2, 24.0, -4.5),
        head_rot=(-2.5, 12.0, -2.0),
        l_foot=v3(0.175, -0.205, FOOT_SOLE_Z),
        l_foot_yaw=14.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-26.0,
        arm_mode="saber_2h",
        hilt_pos=v3(0.215, -0.440, 1.385),
        blade_dir=safe_norm(v3(-0.72, -0.36, 0.59)),
        hilt_palm_hint=safe_norm(v3(-0.34, 0.68, -0.64)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.56, 0.28, -0.78)),
        l_elbow_pole=safe_norm(v3(0.86, 0.24, -0.45)),
        shrug=0.24,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 13 (0.22 s): Sharp wrist counter-flick driving the deflected bolt back left-forward
    p_flick = make_pose(
        hips_pos=v3(0.064, -0.050, 0.934),
        hips_rot=(5.0, 2.0, -2.8),
        spine_rot=(4.6, 28.0, -3.2),
        head_rot=(-2.0, 13.0, -1.2),
        l_foot=v3(0.175, -0.205, FOOT_SOLE_Z),
        l_foot_yaw=14.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-26.0,
        arm_mode="saber_2h",
        hilt_pos=v3(0.185, -0.490, 1.345),
        blade_dir=safe_norm(v3(-0.62, -0.60, 0.50)),
        hilt_palm_hint=safe_norm(v3(-0.28, 0.62, -0.73)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.58, 0.26, -0.77)),
        l_elbow_pole=safe_norm(v3(0.84, 0.22, -0.49)),
        shrug=0.19,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 22 (0.37 s): Smooth controlled transition back through center
    p_settle = make_pose(
        hips_pos=v3(0.022, -0.016, 0.960),
        hips_rot=(3.0, -18.0, -1.2),
        spine_rot=(2.4, 15.0, -0.8),
        head_rot=(-0.8, 4.0, -0.3),
        l_foot=v3(0.145, -0.175, FOOT_SOLE_Z),
        l_foot_yaw=10.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-32.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.020, -0.395, 1.225),
        blade_dir=safe_norm(v3(-0.04, -0.64, 0.76)),
        hilt_palm_hint=safe_norm(v3(0.45, 0.55, -0.48)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.62, 0.36, -0.70)),
        l_elbow_pole=safe_norm(v3(0.70, 0.30, -0.65)),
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
