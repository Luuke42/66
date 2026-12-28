"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_mid (jedi)
Episode III crisp center-line diagonal blaster parry (30 frames / 0.50 s @ 60 FPS):
snappy forward-diagonal blade intercept, explosive counter-flick return, and smooth
recovery into the film-canon two-handed ready stance.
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

CLIP_NAME = "jedi_deflect_mid"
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

    # Frame 6 (0.10 s): Bold Episode III diagonal center-body blaster ward — wide sweeping blade plane across torso!
    p_intercept = make_pose(
        hips_pos=v3(0.014, -0.042, 0.922),
        hips_rot=(7.0, -10.0, -1.8),
        spine_rot=(7.5, 14.0, 2.2),
        head_rot=(1.0, 0.0, 0.0),
        l_foot=v3(0.165, -0.210, FOOT_SOLE_Z),
        l_foot_yaw=8.0,
        r_foot=v3(-0.175, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-28.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.185, -0.455, 1.135),
        blade_dir=safe_norm(v3(0.76, -0.34, 0.55)),
        hilt_palm_hint=safe_norm(v3(0.46, 0.56, -0.68)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.80, 0.32, -0.50)),
        l_elbow_pole=safe_norm(v3(0.64, 0.30, -0.70)),
        shrug=0.18,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 12 (0.20 s): Explosive wrist counter-flick driving the deflected bolt straight back!
    p_flick = make_pose(
        hips_pos=v3(0.024, -0.056, 0.930),
        hips_rot=(6.0, -4.0, -1.2),
        spine_rot=(6.2, 20.0, 2.5),
        head_rot=(0.5, 0.0, 0.0),
        l_foot=v3(0.165, -0.210, FOOT_SOLE_Z),
        l_foot_yaw=8.0,
        r_foot=v3(-0.175, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-28.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.115, -0.495, 1.185),
        blade_dir=safe_norm(v3(0.80, -0.48, 0.36)),
        hilt_palm_hint=safe_norm(v3(0.40, 0.58, -0.70)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.82, 0.28, -0.50)),
        l_elbow_pole=safe_norm(v3(0.68, 0.26, -0.68)),
        shrug=0.15,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    # Frame 20 (0.33 s): Poised recoil settle before smoothly returning to ready guard
    p_settle = make_pose(
        hips_pos=v3(0.010, -0.018, 0.960),
        hips_rot=(3.2, -19.0, -0.6),
        spine_rot=(2.8, 11.0, 0.8),
        head_rot=(-0.2, 1.0, 0.0),
        l_foot=v3(0.145, -0.175, FOOT_SOLE_Z),
        l_foot_yaw=10.0,
        r_foot=v3(-0.165, 0.160, FOOT_SOLE_Z),
        r_foot_yaw=-32.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.090, -0.390, 1.170),
        blade_dir=safe_norm(v3(0.36, -0.62, 0.69)),
        hilt_palm_hint=safe_norm(v3(0.70, 0.32, -0.36)),
        hilt_grip_sep=0.124,
        r_elbow_pole=safe_norm(v3(-0.68, 0.38, -0.62)),
        l_elbow_pole=safe_norm(v3(0.64, 0.32, -0.70)),
        shrug=0.10,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )

    keyframes = [
        (0, p_ready, "linear", 0.0),
        (6, p_intercept, "snap_attack", 0.08),
        (12, p_flick, "overshoot", 0.06),
        (20, p_settle, "smooth", 0.04),
        (30, p_ready, "smoother", 0.0),
    ]
    frames, min_z, footsteps = build_keyframed_clip(
        rig,
        keyframes,
        loop=False,
        enable_robe=True,
        ground_mode="min_floor",
        wind_back=4.0,
    )
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.13,
        "footsteps": footsteps,
        "min_z": min_z,
    }
