"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_force_grab_hold (jedi)
Dominant telekinetic suspension hold loop with poised wide martial stance,
hip-led steering weight transfer, asymmetric diaphragmatic breathing,
progressive vertebral counter-torque, clavicle/arm/wrist follow-through,
horizon-locked target tracking, Force-claw left hand steering a levitated
target, low-right ready lightsaber counterweight, clean thigh/boot robe
clearance, and exact 0.0 deg float32 loop seam.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    ROBE_BONES,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    lerp,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_force_grab_hold"
VARIANT = "jedi"

# 68 frames @ 60 FPS = 1.1333 s (+13.3% vs 60f baseline, authoritative telekinetic cadence)
TOTAL_FRAMES = 68


def _effort_wave(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity telekinetic effort & breath wave in ~[-1, +1].

    Focused hoist/inhale (~42% of cycle), brief poised peak, controlled exhale/hold (~58%).
    """
    return (
        -0.86 * math.cos(ph)
        + 0.18 * math.sin(2.0 * ph - 0.18)
        - 0.03 * math.cos(3.0 * ph + 0.10)
    )


def _steer_wave(ph: float) -> float:
    """Strictly 2*pi-periodic lateral steering & weight-transfer wave in quadrature with breath."""
    return (
        0.90 * math.sin(ph - 0.30)
        + 0.10 * math.sin(2.0 * ph + 0.45)
    )


def _solve_force_hold_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the telekinetic suspension hold kinetic chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waves (hip-led kinetic chain) ---
    b_hip = _effort_wave(ph)
    w_hip = _steer_wave(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _effort_wave(ph - 0.16)
    w_sp0 = _steer_wave(ph - 0.14)
    b_sp1 = _effort_wave(ph - 0.32)
    w_sp1 = _steer_wave(ph - 0.28)
    b_sp2 = _effort_wave(ph - 0.48)
    w_sp2 = _steer_wave(ph - 0.42)

    # Clavicle, head tracking, and dual-arm follow-through lags
    b_shrug = _effort_wave(ph - 0.56)
    b_head = _effort_wave(ph - 0.62)

    b_lhand = _effort_wave(ph - 0.68)
    w_lhand = _steer_wave(ph - 0.64)
    b_lwrist = _effort_wave(ph - 0.88)
    w_lwrist = _steer_wave(ph - 0.84)

    b_rhand = _effort_wave(ph - 0.76)
    w_rhand = _steer_wave(ph - 0.72)
    b_rwrist = _effort_wave(ph - 0.96)
    w_rwrist = _steer_wave(ph - 0.92)

    # Subtle 2x figure-eight telekinetic weave (prevents 1D linear oscillation)
    fig8_x = math.sin(2.0 * ph - 1.10)
    fig8_z = math.cos(2.0 * ph - 0.55)

    # --- 1. Hips / Pelvis (poised wide telekinetic anchor with lateral weight shift) ---
    # Positive w_hip loads lead (left, +X/-Y) leg; negative w_hip braces into rear (right, -X/+Y) hip.
    hips_x = 0.012 + 0.034 * w_hip + 0.004 * fig8_x
    hips_y = -0.032 - 0.020 * w_hip + 0.009 * b_hip
    hips_z = 0.902 + 0.016 * b_hip - 0.006 * w_hip - 0.003 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 7.4 - 1.5 * b_hip + 1.8 * w_hip
    hips_yaw = -17.5 + 4.8 * w_hip - 1.2 * b_hip
    hips_roll = -1.2 - 2.6 * w_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Spine Chain (elastic counter-torque + ribcage expansion) ---
    # Left shoulder projects subtly forward toward the levitated target while counter-torquing
    # elastically against hip yaw transfer.
    sp0_pitch = 2.0 - 0.90 * b_sp0 + 0.35 * w_sp0
    sp0_yaw = -1.2 - 1.35 * w_sp0 + 0.35 * b_sp0
    sp0_roll = 0.35 + 0.75 * w_sp0

    sp1_pitch = 2.4 - 1.55 * b_sp1 + 0.20 * w_sp1
    sp1_yaw = -1.6 - 1.65 * w_sp1 + 0.45 * b_sp1
    sp1_roll = 0.40 + 0.85 * w_sp1

    sp2_pitch = 2.2 - 1.85 * b_sp2 - 0.20 * w_sp2
    sp2_yaw = -1.8 - 1.45 * w_sp2 + 0.55 * b_sp2
    sp2_roll = 0.30 + 0.70 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Target Tracking ---
    # Level, commanding gaze tracking the levitated target above the extended left claw.
    head_pitch = -2.6 - 1.25 * b_head + 0.60 * math.sin(ph - 0.62)
    head_yaw = 1.5 + 3.8 * math.sin(ph - 0.74) + 0.65 * math.sin(2.0 * ph - 0.30)
    head_roll = -0.4 + 1.45 * math.cos(ph - 0.66)
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Wide Martial Anchor Legs ---
    l_foot_pos = v3(0.225, -0.240, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.245, 0.215, FOOT_SOLE_Z)

    l_foot_yaw = 15.0
    r_foot_yaw = -29.0
    # Rear heel unweights subtly during forward weight transfer (toes stay flush on Z=0)
    r_foot_pitch = max(0.0, 2.0 + 2.4 * w_hip)
    l_foot_pitch = 0.0
    l_foot_roll = 1.15 * w_hip
    r_foot_roll = 1.35 * w_hip

    # Strong outward athletic knee alignment tracking cleanly over toes
    l_knee_pole = safe_norm(v3(0.35 + 0.04 * w_hip, -0.93, 0.12))
    r_knee_pole = safe_norm(v3(-0.55 - 0.04 * (-w_hip), -0.83, 0.12))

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

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # --- 5. Left Arm: Extended Forward-Upward Telekinetic Force Claw ---
    # Reaches forward-upward at poised ~79%-89% arm extension (clean negative space clear of face,
    # zero elbow-lock snap, shoulder-coupled depth) while steering the levitated target smoothly.
    l_hand_pos = v3(
        0.068 + 0.052 * w_lhand + 0.010 * fig8_x,
        -0.596 - 0.010 * b_lhand + 0.022 * w_lhand + 0.005 * fig8_z,
        1.422 + 0.044 * b_lhand + 0.010 * fig8_z,
    )
    # Natural Force-claw orientation: fingers reach forward-upward smoothly along forearm line,
    # palm faces forward-inward-slightly-down to commandingly grip & steer the levitated target.
    l_hand_grip = safe_norm(v3(
        -0.84,
        0.22 - 0.08 * w_lwrist,
        0.48 + 0.13 * w_lwrist + 0.05 * b_lwrist,
    ))
    l_hand_palm = safe_norm(v3(
        -0.46 + 0.10 * w_lwrist,
        -0.52,
        -0.72 + 0.16 * b_lwrist,
    ))
    l_finger_hint = safe_norm(v3(
        -0.16 + 0.10 * w_lwrist,
        -0.78,
        0.60 + 0.13 * b_lwrist,
    ))
    R_lh = build_hand_world_R(
        "L", l_hand_grip, l_hand_palm, finger_hint=l_finger_hint, prev_palm=prev_l_palm
    )
    l_elbow_pole = safe_norm(v3(
        0.76 + 0.04 * w_lhand,
        0.28 - 0.03 * w_lhand,
        -0.58 + 0.04 * b_lhand,
    ))
    shrug_l = 0.28 + 0.070 * b_shrug
    solve_arm_ik(rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug_l)

    # --- 6. Right Arm: Low-Right Ready Lightsaber Counterweight ---
    # Crisp RightHand +X blade axis angled low-right forward-downward with relaxed forearm twist
    # (clean outer sleeve drape, zero wrist flipping, delayed counterweight blade float).
    hilt_pos = v3(
        -0.370 + 0.024 * w_rhand - 0.008 * b_rhand,
        -0.140 + 0.024 * w_rhand + 0.014 * b_rhand,
        0.960 + 0.024 * b_rhand - 0.007 * w_rhand,
    )
    blade_dir = safe_norm(v3(
        -0.44 + 0.050 * w_rwrist - 0.014 * fig8_x,
        -0.80 + 0.026 * b_rwrist,
        -0.40 + 0.068 * b_rwrist + 0.014 * fig8_z,
    ))
    hilt_palm_hint = safe_norm(v3(
        0.86,
        -0.38 + 0.05 * w_rwrist,
        -0.28 + 0.06 * b_rwrist,
    ))
    R_rh = build_hand_world_R("R", blade_dir, hilt_palm_hint, prev_palm=prev_r_palm)
    r_elbow_pole = safe_norm(v3(-0.46, 0.82, -0.34 + 0.04 * b_rhand))
    shrug_r = 0.17 + 0.045 * b_shrug
    solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_elbow_pole, R_rh, shrug_r)

    # --- 7. Expressive Finger Control ---
    # Left Force claw clenches tighter on telekinetic hoist and opens subtly on exhale.
    claw_open = 0.05 + 0.10 * (1.0 - b_lwrist) * 0.5
    apply_finger_preset(rig, world_R, "L", ("force_claw", "force_open", claw_open))

    # Crisp right-hand saber grip with subtle organic tension modulation (97%-100% locked).
    grip_relax = 0.015 * (1.0 - b_rwrist)
    apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", grip_relax))

    # Robe rest baseline (refined cloth clearance pass runs over full timeline below)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _refine_force_hold_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Drape outer Jedi cloak cleanly over wide martial thighs and rear boot with Force-aura sway.

    Uses Z @ X @ Y local rotation order (outward splay -> forward/back pitch -> thigh-wrap
    twist) so RobeFrontL and RobeBackL wrap cleanly outside the forward-stepped left hip/thigh
    with zero inner tunic poke-through, while RobeBackR sweeps behind the wide rear right boot.
    """
    n = len(frames)
    if n < 2:
        return

    targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        ph = 2.0 * math.pi * (i / float(n - 1))
        aura = 2.2 * math.sin(ph - 1.05) + 0.75 * math.sin(2.0 * ph - 0.45)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh directions in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Hip-to-ankle chord vectors in Hips local (captures extended rear shin/boot)
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.90)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.90)))
        l_back_leg_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.90)))
        r_back_leg_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.90)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.80)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.80)))

        # Front skirt panels: generous forward clearance over left knee/thigh + thigh-wrap twist
        fl_pitch = clamp(-(l_fwd_deg + 26.0) - 0.55 * aura, -62.0, -30.0)
        fl_roll = clamp(-(l_out_deg * 0.65 + 3.0) - 0.35 * aura, -24.0, -12.0)
        fl_twist = 16.0

        fr_pitch = clamp(-(r_fwd_deg + 10.0) - 0.50 * aura, -30.0, -8.0)
        fr_roll = clamp((r_out_deg * 0.70 + 8.0) + 0.35 * aura, 10.0, 24.0)
        fr_twist = -6.0

        # Rear/side skirt panels: RobeBackL wraps smoothly around outer left hip without pinching
        # the hem; RobeBackR clears the wide rear right boot cleanly.
        bl_pitch = clamp(l_back_leg_deg - l_fwd_deg * 0.68 + 0.85 * aura, -26.0, 18.0)
        bl_roll = clamp(-(l_out_deg + 12.0) - 0.50 * aura, -38.0, -20.0)
        bl_twist = 0.0

        br_pitch = clamp(r_back_leg_deg + 16.0 + 0.95 * aura, 18.0, 34.0)
        br_roll = clamp((r_out_deg * 0.80 + 10.0) + 0.50 * aura, 12.0, 26.0)
        br_twist = 0.0

        targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Periodic damped cloth follow-through (3 warmup cycles -> exact loop continuity)
    alpha = 0.24
    for rb in ROBE_BONES:
        src = targets[rb]
        cur_p, cur_r, cur_y = src[0]
        for _ in range(3):
            for p, r, y in src[:-1]:
                cur_p = lerp(cur_p, p, alpha)
                cur_r = lerp(cur_r, r, alpha)
                cur_y = lerp(cur_y, y, alpha)
        smoothed: List[Tuple[float, float, float]] = []
        for p, r, y in src:
            cur_p = lerp(cur_p, p, alpha)
            cur_r = lerp(cur_r, r, alpha)
            cur_y = lerp(cur_y, y, alpha)
            smoothed.append((cur_p, cur_r, cur_y))
        smoothed[-1] = smoothed[0]

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r, ang_y = smoothed[i]
            R_sway = (
                Matrix.Rotation(math.radians(ang_r), 3, "Z")
                @ Matrix.Rotation(math.radians(ang_p), 3, "X")
                @ Matrix.Rotation(math.radians(ang_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def _ensure_exact_float32_loop_seam(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Eliminate 1-ULP float32 Quaternion.dot(q, q) < 1.0 rounding on frame 0/N.

    Guarantees frames[-1] == frames[0] AND exact 0.0 deg loop_seam_deg after float32
    quaternion normalization in world_to_pose_basis.
    """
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
    """Build 60 FPS looping jedi_force_grab_hold animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_force_hold_frame(rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)))
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_force_hold_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Run core robe solver then apply wide-stance thigh/boot clearance & Force-aura breeze
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, air_updraft=2.5, wind_back=2.0)
    _refine_force_hold_robe_clearance(rig, frames)

    # Enforce exact grounded foot contact (min_toe_z == 0.019 m)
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
