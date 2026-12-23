"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_crouch_idle (trooper)
Deep tactical combat crouch / knee-ready hold behind waist-high Temple plinths:
hip-led weight transfer across a balanced wide stance (flat lead left boot,
slightly lifted rear right heel on forefoot ball), progressive vertebral
counter-torque, diaphragmatic breathing, clavicle bracing, horizon-locked
helmet vigilance scan, and crisp two-handed DC-15S forward-low-ready brace
clear of the lead knee and chestplate armor.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "trooper_crouch_idle"
VARIANT = "trooper"

# 102 frames @ 60 FPS = 1.70 s (+13.3% vs 90f baseline, poised tactical tempo)
TOTAL_FRAMES = 102
RIFLE_FORE_DIST = 0.27


def _breath_wave(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity asymmetric combat breathing in roughly [-1, +1].

    Controlled inhale (~42% of cycle), brief poised crest, steady exhale (~58%).
    """
    return (
        -0.84 * math.cos(ph)
        + 0.21 * math.sin(2.0 * ph - 0.18)
        - 0.045 * math.cos(3.0 * ph)
    )


def _weight_wave(ph: float) -> float:
    """Strictly 2*pi-periodic hip weight transfer in quadrature with breathing."""
    return 0.86 * math.sin(ph - 0.38) + 0.14 * math.sin(2.0 * ph + 0.35)


def _scan_wave(ph: float) -> float:
    """Strictly 2*pi-periodic tactical sector scan with natural left/right check dwells."""
    return (
        0.78 * math.sin(ph + 0.42)
        + 0.24 * math.sin(2.0 * ph - 0.35)
        - 0.06 * math.cos(3.0 * ph + 0.20)
    )


def _solve_crouch_idle_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the 501st Clone Trooper tactical combat crouch."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waves (hip-led kinetic chain) ---
    b_hip = _breath_wave(ph)
    w_hip = _weight_wave(ph)
    s_head = _scan_wave(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _breath_wave(ph - 0.16)
    w_sp0 = _weight_wave(ph - 0.14)
    b_sp1 = _breath_wave(ph - 0.34)
    w_sp1 = _weight_wave(ph - 0.30)
    b_sp2 = _breath_wave(ph - 0.52)
    w_sp2 = _weight_wave(ph - 0.46)
    s_torso = _scan_wave(ph - 0.18)

    # Upper-body & weapon follow-through lags
    b_head = _breath_wave(ph - 0.64)
    b_shrug = _breath_wave(ph - 0.56)
    b_hand = _breath_wave(ph - 0.72)
    w_hand = _weight_wave(ph - 0.66)
    s_weapon = _scan_wave(ph - 0.32)
    b_wrist = _breath_wave(ph - 0.88)

    # Subtle 2x micro-figure-eight drift so posture stays alive at every 60 FPS sample
    fig8_x = math.sin(2.0 * ph - 0.90)
    fig8_z = math.cos(2.0 * ph - 0.45)

    # --- 1. Hips / Pelvis (balanced athletic combat crouch: hips_z ~0.61-0.645 m) ---
    # Pelvis sits slightly back (+Y) to counterbalance the forward-braced torso and DC-15S.
    # Positive w_hip loads the flat lead (left, +X/-Y) boot; negative coils onto rear ball.
    hips_x = -0.008 + 0.030 * w_hip + 0.005 * fig8_x
    hips_y = 0.052 - 0.024 * w_hip + 0.006 * b_hip
    hips_z = 0.628 + 0.015 * b_hip - 0.008 * w_hip - 0.003 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 18.0 - 1.6 * b_hip + 1.5 * w_hip
    hips_yaw = -20.0 + 3.6 * w_hip + 1.8 * s_torso - 0.8 * b_hip
    hips_roll = -1.2 - 2.4 * w_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Spine Chain (counter-torque + diaphragmatic expansion) ---
    sp0_pitch = 6.0 - 0.85 * b_sp0 + 0.40 * w_sp0
    sp0_yaw = -1.5 - 0.85 * w_sp0 + 0.85 * s_torso
    sp0_roll = 0.35 + 0.68 * w_sp0

    sp1_pitch = 6.6 - 1.85 * b_sp1 + 0.25 * w_sp1
    sp1_yaw = -1.9 - 1.05 * w_sp1 + 1.25 * s_torso
    sp1_roll = 0.45 + 0.80 * w_sp1

    sp2_pitch = 6.0 - 2.05 * b_sp2 - 0.15 * w_sp2
    sp2_yaw = -2.1 - 1.05 * w_sp2 + 1.75 * s_torso
    sp2_roll = 0.35 + 0.68 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Phase II Helmet Vigilance Scan ---
    head_pitch = 2.0 - 1.35 * b_head + 1.15 * (s_head * s_head) - 0.50
    head_yaw = 1.5 + 15.5 * s_head
    head_roll = -1.0 + 2.8 * s_head - 0.75 * w_sp2
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.46).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact clavicle/arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Balanced Wide Stance (flat lead left foot, lifted rear right heel) ---
    l_foot_pos = v3(0.235, -0.285, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.255, 0.105, FOOT_SOLE_Z)

    l_foot_yaw = 16.0
    r_foot_yaw = -24.0
    l_foot_pitch = 0.0
    # Rear heel subtly lifted on forefoot ball (11-16.5 deg), lightening on forward weight shift
    r_foot_pitch = 13.5 + 2.6 * w_hip + 0.5 * b_hip
    l_foot_roll = 0.85 * w_hip
    r_foot_roll = 0.95 * w_hip

    # Explicit forward-upward knee poles keep knees aligned over toes and well clear of the floor
    l_knee_pole = safe_norm(v3(0.36 + 0.04 * w_hip, -0.90, 0.24))
    r_knee_pole = safe_norm(v3(-0.30 - 0.03 * (-w_hip), -0.84, 0.44))

    solve_leg_ik(
        rig, world_R, hips_pos, "L",
        l_foot_pos, l_foot_yaw, l_foot_pitch,
        knee_pole_hint=l_knee_pole,
        toe_flat_on_ground=True,
        foot_roll_deg=l_foot_roll,
    )
    solve_leg_ik(
        rig, world_R, hips_pos, "R",
        r_foot_pos, r_foot_yaw, r_foot_pitch,
        knee_pole_hint=r_knee_pole,
        toe_flat_on_ground=True,
        foot_roll_deg=r_foot_roll,
    )

    # --- 5. Clavicle Bracing & Crisp Two-Handed DC-15S Forward-Low-Ready ---
    # Positioned cleanly forward of the right pectoral for open right elbow & zero chest clipping
    rifle_pos = v3(
        -0.148 + 0.018 * w_hand + 0.011 * s_weapon + 0.004 * fig8_x,
        -0.362 - 0.014 * w_hand - 0.010 * b_hand,
        0.956 + 0.022 * b_hand - 0.007 * w_hand + 0.004 * fig8_z,
    )

    # Forward-low-ready barrel vector clearing the lead knee and sweeping subtly with sector scan
    rifle_dir = safe_norm(v3(
        0.155 + 0.080 * s_weapon + 0.016 * w_hand,
        -0.968,
        -0.155 + 0.028 * b_wrist - 0.012 * fig8_z,
    ))
    rifle_up = safe_norm(v3(-0.050 * s_weapon - 0.022 * w_hand, 0.0, 1.0))

    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Anatomical pistol-grip wrist angle: thumb (+X) angled up-forward along receiver web so
    # curled trigger/grip fingers (+Y) wrap cleanly forward onto the DC-15S pistol grip
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.56 + rifle_up * 0.83),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST - rifle_up * 0.025 + r_left * 0.015
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.88 - r_left * 0.32),
        rifle_up,
        prev_palm=prev_l_palm,
    )

    # Crisp tactical elbow poles: right elbow braced close-down, left elbow outside chest & cupping upward
    r_elbow_pole = safe_norm(v3(-0.76, 0.38, -0.53 + 0.04 * b_hand))
    l_elbow_pole = safe_norm(v3(0.46, 0.32, -0.83 + 0.04 * b_hand))
    shrug = 0.18 + 0.045 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug)

    # Crisp DC-15S trigger discipline & under-barrel support grip
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    support_relax = 0.012 * (1.0 - b_wrist)
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "relaxed", support_relax))

    # Keep unused robe bones locked to Hips rest (enable_robe=False for Clone Trooper)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _ensure_exact_float32_loop_seam(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Eliminate 1-ULP float32 Quaternion.dot(q, q) < 1.0 rounding on frame 0/N."""
    if len(frames) < 2:
        return
    hp0, wr0 = frames[0]
    _, q0 = rig.world_to_pose_basis(wr0, hp0)
    for bn in rig.bones_order:
        if abs(q0[bn].dot(q0[bn])) < 1.0:
            base_mat = wr0[bn].copy()
            for step in range(1, 12):
                wr0[bn] = base_mat @ Matrix.Rotation(step * 1.0e-5, 3, "Y")
                _, q_test = rig.world_to_pose_basis(wr0, hp0)
                if abs(q_test[bn].dot(q_test[bn])) >= 1.0:
                    q0 = q_test
                    break
    frames[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping trooper_crouch_idle animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_crouch_idle_frame(
        rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    )
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_crouch_idle_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe simulation on armored 501st Clone Trooper
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce exact grounded foot sole contact (min_toe_z == 0.019 m)
    ground_clip_feet(rig, frames, mode="cycle_shift")

    # Guarantee exact mathematical & float32 0.0 deg loop seam at frame N == frame 0
    _ensure_exact_float32_loop_seam(rig, frames)

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
