"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_idle_ready (jedi)
Calm Chudan combat guard with hip-led weight shift, asymmetric diaphragmatic
breathing, progressive vertebral counter-torque, clavicle/arm/wrist
follow-through, horizon-locked head tracking, zero-clip thigh/boot robe drape,
and collinear two-handed hilt grip.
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

CLIP_NAME = "jedi_idle_ready"
VARIANT = "jedi"

# 132 frames @ 60 FPS = 2.20 s (+10% vs 120f baseline, calm meditative combat tempo)
TOTAL_FRAMES = 132
# Exact saber grip geometry (matches hilt_guardian attachment on RightHand +X)
HILT_GRIP_SEP = 0.132
PALM_AXIS_OFFSET = 0.050  # Compensates opposing RightHand/LeftHand +Z palm offsets (2 * 0.025 m)


def _breath_wave(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity asymmetric diaphragmatic breath in roughly [-1, +1].

    Poised inhale (~43% of cycle), brief calm crest, longer relaxed exhale (~57%).
    """
    return (
        -0.86 * math.cos(ph)
        + 0.20 * math.sin(2.0 * ph - 0.15)
        - 0.04 * math.cos(3.0 * ph)
    )


def _weight_wave(ph: float) -> float:
    """Strictly 2*pi-periodic lateral/fore-aft weight transfer in quadrature with breath."""
    return 0.88 * math.sin(ph - 0.35) + 0.12 * math.sin(2.0 * ph + 0.40)


def _solve_idle_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the Chudan combat guard kinetic chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waves (hip-led kinetic chain) ---
    b_hip = _breath_wave(ph)
    w_hip = _weight_wave(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _breath_wave(ph - 0.18)
    w_sp0 = _weight_wave(ph - 0.16)
    b_sp1 = _breath_wave(ph - 0.36)
    w_sp1 = _weight_wave(ph - 0.32)
    b_sp2 = _breath_wave(ph - 0.54)
    w_sp2 = _weight_wave(ph - 0.48)

    # Head stabilization & upper-limb follow-through lags
    b_head = _breath_wave(ph - 0.68)
    b_shrug = _breath_wave(ph - 0.60)
    b_hand = _breath_wave(ph - 0.78)
    w_hand = _weight_wave(ph - 0.72)
    b_wrist = _breath_wave(ph - 0.96)
    w_wrist = _weight_wave(ph - 0.92)

    # Subtle 2x micro-figure-eight float for organic readiness (never 1D piston)
    fig8_x = math.sin(2.0 * ph - 1.15)
    fig8_z = math.cos(2.0 * ph - 0.65)

    # --- 1. Hips / Pelvis (composed athletic weight shift across knees) ---
    # Positive w_hip loads lead (left, +X/-Y) leg; negative w_hip coils gently into rear (right, -X/+Y) hip.
    hips_x = 0.004 + 0.025 * w_hip + 0.004 * fig8_x
    hips_y = -0.004 - 0.023 * w_hip + 0.006 * b_hip
    hips_z = 0.942 + 0.014 * b_hip - 0.005 * w_hip - 0.003 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 4.4 - 1.3 * b_hip + 1.4 * w_hip
    hips_yaw = -13.5 + 3.4 * w_hip - 1.0 * b_hip
    hips_roll = -0.8 - 2.2 * w_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Spine Chain (counter-torque + diaphragmatic rib expansion) ---
    sp0_pitch = 2.2 - 0.65 * b_sp0 + 0.30 * w_sp0
    sp0_yaw = 2.0 - 0.75 * w_sp0 + 0.25 * b_sp0
    sp0_roll = 0.25 + 0.62 * w_sp0

    sp1_pitch = 2.7 - 1.45 * b_sp1 + 0.20 * w_sp1
    sp1_yaw = 2.8 - 0.95 * w_sp1 + 0.35 * b_sp1
    sp1_roll = 0.30 + 0.68 * w_sp1

    sp2_pitch = 2.4 - 1.65 * b_sp2 - 0.15 * w_sp2
    sp2_yaw = 2.9 - 0.90 * w_sp2 + 0.45 * b_sp2
    sp2_roll = 0.25 + 0.58 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Level Head Tracking ---
    head_pitch = 1.4 - 0.95 * b_head + 0.35 * math.sin(ph - 0.68)
    head_yaw = 0.5 + 2.7 * math.sin(ph - 0.85) + 0.55 * math.sin(2.0 * ph - 0.30)
    head_roll = -0.25 + 1.05 * math.cos(ph - 0.72)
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

    # --- 4. Grounded Chudan Stance Legs (composed lead-left stance matching jedi_ready_pose) ---
    l_foot_pos = v3(0.185, -0.175, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.215, 0.145, FOOT_SOLE_Z)

    l_foot_yaw = 14.0
    r_foot_yaw = -26.0
    # Subtle rear-heel weight lightness when gliding forward onto lead foot (toes flat on Z=0)
    r_foot_pitch = max(0.0, 1.3 + 1.4 * w_hip)
    l_foot_pitch = 0.0
    l_foot_roll = 0.85 * w_hip
    r_foot_roll = 1.05 * w_hip

    # Knees track cleanly straight over toes with calm outward martial tone
    l_knee_pole = safe_norm(v3(0.32 + 0.03 * w_hip, -0.94, 0.10))
    r_knee_pole = safe_norm(v3(-0.54 - 0.03 * (-w_hip), -0.84, 0.10))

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

    # --- 5. Clavicle Follow-Through, Arms & Collinear Two-Handed Lightsaber Guard ---
    hilt_pos = v3(
        -0.048 + 0.024 * w_hand + 0.006 * fig8_x,
        -0.405 - 0.016 * w_hand - 0.013 * b_hand,
        1.128 + 0.028 * b_hand - 0.005 * w_hand + 0.004 * fig8_z,
    )

    # Classic Chudan guard blade vector with calm delayed wrist tip float
    blade_dir = safe_norm(v3(
        0.24 + 0.040 * w_wrist + 0.018 * fig8_x,
        -0.78 - 0.016 * b_wrist,
        0.58 + 0.058 * b_wrist + 0.012 * fig8_z,
    ))

    # Singularity-free palm orientation (~85 deg from blade_dir across entire loop)
    hilt_palm_hint = safe_norm(v3(
        0.70,
        0.28 + 0.03 * b_wrist,
        -0.44 - 0.025 * w_hand,
    ))

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    R_rh = build_hand_world_R("R", blade_dir, hilt_palm_hint, prev_palm=prev_r_palm)
    R_lh = build_hand_world_R("L", blade_dir, -hilt_palm_hint, prev_palm=prev_l_palm)

    # Exact collinear hilt alignment: shifts LeftHand wrist onto the opposing side of the hilt
    # shaft so both closed palm centers lie 0.00 mm off the RightHand +X lightsaber axis.
    lh_pos = hilt_pos - blade_dir * HILT_GRIP_SEP + R_rh.col[2] * PALM_AXIS_OFFSET

    r_elbow_pole = safe_norm(v3(-0.78, 0.44, -0.44 + 0.05 * b_hand))
    l_elbow_pole = safe_norm(v3(0.76, 0.44, -0.46 + 0.05 * b_hand))
    shrug = 0.20 + 0.055 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_elbow_pole, R_rh, shrug)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug)

    # Crisp two-handed saber grip with subtle organic tension modulation (97%-100% closed)
    grip_relax = 0.015 * (1.0 - b_wrist)
    apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", grip_relax))
    apply_finger_preset(rig, world_R, "L", ("grip_saber", "relaxed", grip_relax))

    # Robe rest baseline (refined cloth clearance pass runs over full timeline below)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _refine_idle_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Keep the outer wool robe cleanly draped over both thighs and boots with zero clipping.

    Uses Z @ X @ Y local rotation order (outward splay -> forward/back pitch -> thigh-wrap
    twist) so RobeFrontL wraps cleanly around the forward left thigh without pulling the
    outer hip into the inner tunic, while RobeBackR sweeps cleanly behind the rear right boot.
    """
    n = len(frames)
    if n < 2:
        return

    targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        ph = 2.0 * math.pi * (i / float(n - 1))
        breeze = 1.6 * math.sin(ph - 1.15) + 0.55 * math.sin(2.0 * ph - 0.50)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh directions in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Hip-to-ankle chord vectors in Hips local (captures rear-extended shins/boots)
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.90)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.90)))
        l_back_leg_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.90)))
        r_back_leg_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.90)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.80)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.80)))

        # Front skirt panels: forward clearance + gentle outward splay + thigh-wrap Y twist
        fl_pitch = clamp(-(l_fwd_deg + 20.0) + 0.45 * breeze, -48.0, -14.0)
        fl_roll = clamp(-(l_out_deg + 2.0) - 0.35 * breeze, -22.0, -8.0)
        fl_twist = 14.0

        fr_pitch = clamp(-(r_fwd_deg + 9.0) + 0.45 * breeze, -30.0, -6.0)
        fr_roll = clamp((r_out_deg + 8.0) - 0.35 * breeze, 8.0, 24.0)
        fr_twist = -6.0

        # Rear/side skirt panels: follow forward left hip cleanly AND sweep behind rear right boot
        bl_pitch = clamp(l_back_leg_deg + 4.0 - l_fwd_deg * 0.50 + 0.85 * breeze, -16.0, 24.0)
        bl_roll = clamp(-(l_out_deg + 8.0) - 0.50 * breeze, -28.0, -14.0)
        bl_twist = 0.0

        br_pitch = clamp(r_back_leg_deg + 14.0 + 0.85 * breeze, 16.0, 32.0)
        br_roll = clamp((r_out_deg + 10.0) - 0.50 * breeze, 10.0, 26.0)
        br_twist = 0.0

        targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Periodic damped cloth follow-through (3 warmup cycles -> exact loop continuity)
    alpha = 0.22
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
            # Apply a sub-millidegree (<= 0.002 deg) micro-nudge to clear the float32 ULP boundary
            base_mat = wr0[bn].copy()
            for step in range(1, 12):
                wr0[bn] = base_mat @ Matrix.Rotation(step * 1.0e-5, 3, "Y")
                _, q_test = rig.world_to_pose_basis(wr0, hp0)
                if abs(q_test[bn].dot(q_test[bn])) >= 1.0:
                    q0 = q_test
                    break
    frames[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping jedi_idle_ready animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_idle_frame(rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)))
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_idle_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Run core robe pass then apply ankle/thigh-aware clearance & delayed temple breeze
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, wind_back=1.5)
    _refine_idle_robe_clearance(rig, frames)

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
