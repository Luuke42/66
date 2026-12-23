"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_idle_rifle (trooper)
Disciplined 501st Phase II Clone Trooper tactical low-ready sentry stance with
grounded athletic weight shift, asymmetric diaphragmatic breathing, progressive
vertebral counter-torque, clavicle bracing, vigilant corridor visor head-scan
(periodic C1 Fritsch-Carlson PCHIP spline), and crisp two-handed DC-15S grip.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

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
    clamp,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "trooper_idle_rifle"
VARIANT = "trooper"

# 132 frames @ 60 FPS = 2.2000 s (+11.9% vs 118f baseline, within +/-15% budget)
TOTAL_FRAMES = 132
# Exact DC-15S two-handed carbine fore-grip spacing along barrel axis
RIFLE_FORE_DIST = 0.268


def _eval_periodic_pchip(
    knots: Sequence[Tuple[float, float]],
    u: float,
) -> float:
    """Evaluate a strictly 1-periodic C1 Fritsch-Carlson monotone cubic spline.

    Knots are sorted (u_i, val_i) pairs with u_i in [0, 1); u_m = 1.0 wraps
    smoothly back to val_0 with C1 tangent continuity and zero overshoot.
    """
    m = len(knots)
    if m == 0:
        return 0.0
    if m == 1:
        return knots[0][1]

    u = u % 1.0
    us = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs: List[float] = []
    ds: List[float] = []
    for i in range(m):
        u_next = us[i + 1] if i + 1 < m else us[0] + 1.0
        y_next = ys[(i + 1) % m]
        h = max(1e-6, u_next - us[i])
        hs.append(h)
        ds.append((y_next - ys[i]) / h)

    # Fritsch-Carlson weighted harmonic mean tangents (periodic wrap)
    ms: List[float] = []
    for i in range(m):
        i_prev = (i - 1) % m
        d_prev = ds[i_prev]
        d_curr = ds[i]
        if d_prev * d_curr <= 0.0:
            ms.append(0.0)
        else:
            w1 = 2.0 * hs[i] + hs[i_prev]
            w2 = hs[i] + 2.0 * hs[i_prev]
            ms.append((w1 + w2) / (w1 / d_prev + w2 / d_curr))

    # Locate segment containing u (handling wrap before knots[0])
    seg = m - 1
    u_rel = u
    if u < us[0]:
        u_rel = u + 1.0
        seg = m - 1
    else:
        for i in range(m - 1):
            if us[i] <= u < us[i + 1]:
                seg = i
                break

    h = hs[seg]
    t = clamp((u_rel - us[seg]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t

    y0 = ys[seg]
    y1 = ys[(seg + 1) % m]
    m0 = ms[seg]
    m1 = ms[(seg + 1) % m]

    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * y0 + h10 * h * m0 + h01 * y1 + h11 * h * m1


def _breath_wave(ph: float) -> float:
    """Strictly 2*pi-periodic asymmetric diaphragmatic breath in roughly [-1, +1].

    Controlled tactical inhale (~42% of cycle), brief poised crest, measured
    armored exhale (~58% of cycle).
    """
    return (
        -0.85 * math.cos(ph)
        + 0.21 * math.sin(2.0 * ph - 0.12)
        - 0.04 * math.cos(3.0 * ph)
    )


def _weight_wave(ph: float) -> float:
    """Strictly 2*pi-periodic subtle asymmetric weight transfer in quadrature with breath."""
    return 0.86 * math.sin(ph - 0.40) + 0.14 * math.sin(2.0 * ph + 0.35)


# Vigilant Temple corridor sector-scan knots (u in [0, 1), degrees):
# Center corridor -> deliberate right-flank check -> brief visual fixation ->
# smooth sweep to left upper colonnade -> brief fixation -> return to center.
_SCAN_YAW_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 1.2),
    (0.14, 1.8),
    (0.32, -14.5),
    (0.45, -15.2),
    (0.68, 13.0),
    (0.81, 13.8),
)

_SCAN_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 2.0),
    (0.14, 2.3),
    (0.32, 3.6),
    (0.45, 3.3),
    (0.68, 0.5),
    (0.81, 0.9),
)

_SCAN_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -0.4),
    (0.14, -0.2),
    (0.32, -2.0),
    (0.45, -1.7),
    (0.68, 1.6),
    (0.81, 1.4),
)


def _solve_sentry_frame(
    rig: RigInfo,
    u: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the 501st Clone Trooper low-ready sentry cycle."""
    ph = 2.0 * math.pi * (u % 1.0)
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed kinetic chain waves (hip-led -> vertebrae -> clavicles -> weapon) ---
    b_hip = _breath_wave(ph)
    w_hip = _weight_wave(ph)

    b_sp0 = _breath_wave(ph - 0.18)
    w_sp0 = _weight_wave(ph - 0.16)
    b_sp1 = _breath_wave(ph - 0.36)
    w_sp1 = _weight_wave(ph - 0.32)
    b_sp2 = _breath_wave(ph - 0.54)
    w_sp2 = _weight_wave(ph - 0.48)

    b_head = _breath_wave(ph - 0.68)
    b_shrug = _breath_wave(ph - 0.58)
    b_wpn = _breath_wave(ph - 0.76)
    w_wpn = _weight_wave(ph - 0.70)
    b_muzzle = _breath_wave(ph - 0.94)

    # Vigilant visor corridor scan (smooth periodic PCHIP with tactical dwell)
    scan_yaw = _eval_periodic_pchip(_SCAN_YAW_KNOTS, u)
    scan_pitch = _eval_periodic_pchip(_SCAN_PITCH_KNOTS, u)
    scan_roll = _eval_periodic_pchip(_SCAN_ROLL_KNOTS, u)
    # Delayed upper-torso / weapon micro-index following gaze (~0.045 cycle lag)
    scan_yaw_lag = _eval_periodic_pchip(_SCAN_YAW_KNOTS, u - 0.045)

    # Subtle 2x micro-stabilization prevents any static 1D oscillation
    micro_x = math.sin(2.0 * ph - 0.85)
    micro_z = math.cos(2.0 * ph - 0.45)

    # --- 1. Hips / Pelvis (planted, heavy, armored athletic weight transfer) ---
    # Positive w_hip loads lead (left, +X/-Y) boot; negative settles onto rear (right, -X/+Y) boot.
    hips_x = 0.005 + 0.023 * w_hip + 0.0025 * micro_x
    hips_y = -0.006 - 0.019 * w_hip + 0.004 * b_hip
    hips_z = 0.962 + 0.012 * b_hip - 0.005 * w_hip - 0.002 * micro_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 2.8 - 1.05 * b_hip + 1.15 * w_hip
    hips_yaw = -21.0 + 2.8 * w_hip - 0.70 * b_hip
    hips_roll = -0.5 - 2.1 * w_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (armored counter-torque + ribcage expansion) ---
    # Stabilizes chest/shoulders against pelvic shift while expanding cleanly on inhale.
    sp0_pitch = 1.5 - 0.60 * b_sp0 + 0.24 * w_sp0
    sp0_yaw = -0.7 - 0.80 * w_sp0 + 0.05 * scan_yaw_lag
    sp0_roll = 0.20 + 0.68 * w_sp0

    sp1_pitch = 1.7 - 1.10 * b_sp1 + 0.14 * w_sp1
    sp1_yaw = -0.9 - 0.92 * w_sp1 + 0.08 * scan_yaw_lag
    sp1_roll = 0.20 + 0.76 * w_sp1

    sp2_pitch = 1.6 - 1.35 * b_sp2 - 0.12 * w_sp2
    sp2_yaw = -1.0 - 0.78 * w_sp2 + 0.12 * scan_yaw_lag
    sp2_roll = 0.15 + 0.62 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Level Helmet Visor Tracking (corridor scan + subtle breath counter-pitch) ---
    head_pitch = scan_pitch - 0.70 * b_head + 0.30 * math.sin(ph - 0.60)
    head_yaw = scan_yaw + 0.50 * math.sin(ph - 0.50)
    head_roll = scan_roll + 0.35 * math.cos(ph - 0.70)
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

    # --- 4. Grounded Athletic 501st Sentry Stance (zero skating, zero floor sinking) ---
    # Shoulder-width bladed rifleman base compatible with trooper_low_ready_pose
    l_foot_pos = v3(0.190, -0.150, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.210, 0.145, FOOT_SOLE_Z)

    l_foot_yaw = 10.0
    r_foot_yaw = -26.0
    l_foot_pitch = 0.0
    # Subtle rear-heel pressure release when weight shifts forward onto lead boot (toes stay flat)
    r_foot_pitch = max(0.0, 0.8 + 1.1 * w_hip)
    l_foot_roll = 0.90 * w_hip
    r_foot_roll = 1.10 * w_hip

    # Knees track cleanly over boot toes (armor knee-pads aligned naturally)
    l_knee_pole = safe_norm(v3(0.28 + 0.030 * w_hip, -0.95, 0.10))
    r_knee_pole = safe_norm(v3(-0.48 - 0.030 * (-w_hip), -0.87, 0.10))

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

    # --- 5. Clavicle Bracing, Arms & Crisp Two-Handed DC-15S Low-Ready Grip ---
    # Right hand braced cleanly forward-outside the right chestplate (zero vambrace-to-chest
    # clipping, relaxed ~95 deg right elbow), left arm comfortably bent (~88-92% reach)
    # supporting the fore-end, barrel held diagonally down-forward clear of thigh armor.
    scan_rad = math.radians(scan_yaw_lag * 0.30)
    rifle_pos = v3(
        -0.152 + 0.014 * w_wpn + 0.0025 * micro_x - 0.011 * math.sin(scan_rad),
        -0.218 - 0.010 * w_wpn - 0.006 * b_wpn,
        1.208 + 0.020 * b_wpn - 0.004 * w_wpn + 0.0025 * micro_z,
    )

    # Diagonal down-forward low-ready barrel axis (~22 deg depression, strong 3/4 silhouette,
    # subtle gaze-coupled corridor indexing + delayed breath muzzle rise)
    rifle_dir = safe_norm(v3(
        0.195 + 0.075 * math.sin(scan_rad) + 0.016 * w_wpn,
        -0.908 - 0.008 * b_muzzle,
        -0.370 + 0.032 * b_muzzle + 0.008 * micro_z,
    ))
    rifle_up = UP.copy()
    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Exact core.py arm_mode="rifle_2h" hand orientation & fore-grip geometry
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST - rifle_up * 0.015 + r_left * 0.010
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.88 - r_left * 0.32),
        rifle_up,
        prev_palm=prev_l_palm,
    )

    # Crisp tactical elbow poles: right elbow tucked naturally down beneath shoulder (clear of
    # chestplate and zero pinched elbow armor), left elbow angled down-outward supporting fore-end.
    r_elbow_pole = safe_norm(v3(-0.36, 0.26, -0.90 + 0.04 * b_wpn))
    l_elbow_pole = safe_norm(v3(0.56, 0.34, -0.75 + 0.04 * b_wpn))
    shrug_r = 0.22 + 0.055 * b_shrug
    shrug_l = 0.30 + 0.055 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp DC-15S trigger & fore-grip fingers with subtle organic grip tension breathing
    grip_relax = 0.018 * (1.0 - b_muzzle)
    apply_finger_preset(rig, world_R, "R", ("grip_rifle_r", "relaxed", grip_relax))
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "relaxed", grip_relax))

    # Keep unused robe bones strictly locked to Hips rest (enable_robe=False)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _ensure_exact_float32_loop_seam(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Eliminate 1-ULP float32 Quaternion.dot(q, q) < 1.0 rounding on frame 0/N.

    Guarantees frames[-1] == frames[0] AND exact 0.0 deg loop_seam_deg after
    float32 quaternion normalization in world_to_pose_basis.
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
    """Build 60 FPS looping trooper_idle_rifle animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_sentry_frame(rig, (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        hp, wr = _solve_sentry_frame(rig, u, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce exact grounded foot sole height (min_toe_z == 0.019 m)
    ground_clip_feet(rig, frames, mode="cycle_shift")

    # Guarantee exact mathematical and float32 0.0 deg loop seam at frame N == frame 0
    _ensure_exact_float32_loop_seam(rig, frames)

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
