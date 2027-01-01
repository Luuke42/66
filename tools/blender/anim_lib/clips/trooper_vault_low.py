"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_vault_low (trooper)
AAA The Division 2 / Battlefront II Athletic One-Hand 1.0m Barrier Vault
(v2.2.0: 30 frames / 0.50 s @ 60 FPS, non-looping, apex_sec = 0.217 s):
  - Replaces awkward twisted Vault Over Box.fbx (which flipped torso & clipped
    DC-15S into thighs!)
  - f00 -> f08: Athletic pre-vault spring-coil from exact trooper_low_ready_pose(),
                left hand reaching forward to plant firmly on 1.0 m barrier crest
  - f08 -> f23: Explosive left-hand speed-vault push-off (apex @ f23 / 0.38 s),
                right arm carrying DC-15S cleanly out & clear on right hip while
                both armored legs swing smoothly right-side over the barrier
  - f23 -> f38: Controlled athletic descent with staggered boots reaching toward
                floor, left hand releasing barrier cleanly to re-index on forend
  - f38 -> f46: Crisp cushioned two-boot landing at FOOT_SOLE_Z (zero floor sink!)
  - f46 -> f56: Smooth tactical recovery back into exact trooper_low_ready_pose()
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    UP,
    MixamoCache,
    RigInfo,
    build_keyframed_clip,
    make_pose,
    safe_norm,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_vault_low"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = trooper_low_ready_pose()

    # f08: Spring coil + left hand planting on 1.0m low barrier in front-left
    p_plant = make_pose(
        hips_pos=v3(0.02, -0.04, 0.80),
        hips_rot=(18.0, -14.0, 4.0),
        spine_rot=(18.0, -4.0, 4.0),
        head_rot=(6.0, 0.0, 0.0),
        l_foot=v3(0.16, -0.24, FOOT_SOLE_Z), l_foot_yaw=8.0, l_foot_pitch=14.0,
        r_foot=v3(-0.18, 0.22, FOOT_SOLE_Z), r_foot_yaw=-16.0, r_foot_pitch=24.0,
        arm_mode="free",
        r_hand_pos=v3(-0.28, -0.22, 1.04),
        r_hand_grip=safe_norm(v3(0.05, -0.92, -0.38)),
        r_hand_palm=safe_norm(v3(0.95, 0.10, -0.28)),
        l_hand_pos=v3(0.24, -0.44, 1.02),
        l_hand_grip=safe_norm(v3(-0.85, -0.52, 0.0)),
        l_hand_palm=safe_norm(v3(0.0, 0.0, -1.0)),
        r_elbow_pole=safe_norm(v3(-0.84, 0.42, -0.34)),
        l_elbow_pole=safe_norm(v3(0.75, 0.45, 0.48)),
        r_fingers="grip_rifle_r",
        l_fingers="grab_ledge",
        shrug=0.28,
    )

    # f15: Explosive launch off boots, hips rising over left-hand support pillar
    p_launch = make_pose(
        hips_pos=v3(0.06, -0.02, 1.10),
        hips_rot=(24.0, -24.0, 14.0),
        spine_rot=(14.0, 8.0, 10.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(-0.04, 0.14, 0.46), l_foot_yaw=-14.0, l_foot_pitch=36.0, toe_flat=False,
        r_foot=v3(-0.34, 0.04, 0.56), r_foot_yaw=-26.0, r_foot_pitch=30.0,
        l_knee_pole=safe_norm(v3(-0.45, -0.85, 0.26)),
        r_knee_pole=safe_norm(v3(-0.68, -0.70, 0.22)),
        arm_mode="free",
        r_hand_pos=v3(-0.34, -0.26, 1.24),
        r_hand_grip=safe_norm(v3(-0.08, -0.94, -0.32)),
        r_hand_palm=safe_norm(v3(0.94, 0.08, -0.32)),
        l_hand_pos=v3(0.32, -0.22, 1.02),
        l_hand_grip=safe_norm(v3(-0.85, -0.52, 0.0)),
        l_hand_palm=safe_norm(v3(0.0, 0.0, -1.0)),
        r_elbow_pole=safe_norm(v3(-0.82, 0.44, -0.36)),
        l_elbow_pole=safe_norm(v3(0.80, 0.42, 0.42)),
        r_fingers="grip_rifle_r",
        l_fingers="grab_ledge",
        shrug=0.34,
    )

    # f23 (0.38s APEX!): Heroic Division 2 sideways speed-vault clearing 1.0m barrier cleanly!
    p_apex = make_pose(
        hips_pos=v3(0.02, 0.00, 1.24),
        hips_rot=(18.0, -34.0, 22.0),
        spine_rot=(10.0, 18.0, 12.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(-0.18, -0.18, 0.78), l_foot_yaw=-24.0, l_foot_pitch=24.0, toe_flat=False,
        r_foot=v3(-0.44, -0.28, 0.86), r_foot_yaw=-32.0, r_foot_pitch=20.0,
        l_knee_pole=safe_norm(v3(-0.55, -0.78, 0.28)),
        r_knee_pole=safe_norm(v3(-0.72, -0.66, 0.22)),
        arm_mode="free",
        r_hand_pos=v3(-0.32, -0.32, 1.38),
        r_hand_grip=safe_norm(v3(0.02, -0.96, -0.28)),
        r_hand_palm=safe_norm(v3(0.95, 0.06, -0.30)),
        l_hand_pos=v3(0.34, 0.04, 1.04),
        l_hand_grip=safe_norm(v3(-0.82, -0.55, 0.14)),
        l_hand_palm=safe_norm(v3(0.05, 0.15, -0.98)),
        r_elbow_pole=safe_norm(v3(-0.85, 0.36, -0.38)),
        l_elbow_pole=safe_norm(v3(0.84, 0.36, 0.40)),
        r_fingers="grip_rifle_r",
        l_fingers="grab_ledge",
        shrug=0.32,
    )

    # f33: Push-off release & descent, legs dropping cleanly toward landing zone
    p_descend = make_pose(
        hips_pos=v3(0.00, -0.02, 1.02),
        hips_rot=(12.0, -16.0, 6.0),
        spine_rot=(10.0, 6.0, 2.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.14, -0.24, 0.22), l_foot_yaw=8.0, l_foot_pitch=16.0, toe_flat=False,
        r_foot=v3(-0.20, 0.10, 0.32), r_foot_yaw=-18.0, r_foot_pitch=24.0,
        arm_mode="free",
        r_hand_pos=v3(-0.22, -0.28, 1.22),
        r_hand_grip=safe_norm(v3(0.22, -0.92, -0.32)),
        r_hand_palm=safe_norm(v3(0.94, 0.18, -0.28)),
        l_hand_pos=v3(0.16, -0.36, 1.14),
        l_hand_grip=safe_norm(v3(-0.22, -0.92, -0.30)),
        l_hand_palm=safe_norm(v3(-0.82, 0.35, -0.45)),
        r_elbow_pole=safe_norm(v3(-0.85, 0.30, -0.44)),
        l_elbow_pole=safe_norm(v3(0.78, 0.26, -0.56)),
        r_fingers="grip_rifle_r",
        l_fingers="relaxed",
        shrug=0.22,
    )

    # f42: Cushioned grounded two-boot landing & DC-15S re-index into two hands
    p_land = make_pose(
        hips_pos=v3(0.0, -0.03, 0.77),
        hips_rot=(13.0, -12.0, 0.0),
        spine_rot=(12.0, 4.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.175, -0.185, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=0.0,
        r_foot=v3(-0.185, 0.155, FOOT_SOLE_Z), r_foot_yaw=-16.0, r_foot_pitch=6.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.185, -0.285, 1.055),
        rifle_dir=safe_norm(v3(0.58, -0.76, -0.29)),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        r_elbow_pole=safe_norm(v3(-0.92, -0.10, -0.38)),
        l_elbow_pole=safe_norm(v3(0.92, -0.26, -0.29)),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
        shrug=0.24,
    )

    frames, min_z, footsteps = build_keyframed_clip(
        rig,
        [
            # v2.2.0 re-pace: 30 frames / 0.50 s so ClimbVaultSystem (0.30..0.48 s) no longer squashes it 2.1x
            (0, ready, "linear", 0.0),
            (4, p_plant, "smooth", 0.0),
            (8, p_launch, "ease_out", 0.0),
            (13, p_apex, "smooth", 0.0),
            (18, p_descend, "ease_in", 0.0),
            (23, p_land, "smooth", 0.0),
            (30, ready, "smoother", 0.0),
        ],
        loop=False,
        enable_robe=False,
        ground_mode="min_floor",
    )
    return frames, {
        "loop": False,
        "apex_sec": 0.217,
        "footsteps": footsteps or [0.12, 0.70],
        "min_z": min_z,
    }
