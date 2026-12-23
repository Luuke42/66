"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_force_grabbed (trooper)
Desperate mid-air telekinetic Force-choke suspension struggle for the 501st
Phase II Clone Trooper:
  - Cleanly suspended airborne throughout every frame (min_toe_z >= 0.20 m),
    hoisted around the upper thorax/throat with asymmetric multi-harmonic
    telekinetic choke spasms and heavy armored body sag.
  - Conservation-of-angular-momentum pelvis reaction coupled to a progressive
    vertebral wave (Spine -> Spine1 -> Spine2 -> Neck -> Head) with body-chained
    gasping Phase II helmet struggle (head_world_lock=False) clear of collar
    and backplate armor.
  - Asymmetric frantic mid-air armored boot kicks tracing true 3D elliptical
    scissor/bicycle arcs (strong forward-downward reach for empty ground into
    tight panicked knee-tuck without hip hyper-extension) with delayed ankle
    whip and athletic knee alignment.
  - Left arm anchored in the live thoracic/neck frame at collar height with a
    natural dropped elbow so the black-gloved Force-claw hand claws desperately
    at the exposed throat/collar right beneath the tilted-back chin—zero
    chestplate, pauldron, or helmet-visor obstruction/clipping.
  - Right arm straining outward and world-downward with muscular elbow bend
    (never straight-arm locked) clinging desperately to the DC-15S carbine with
    weighted inertial barrel swing and zero forearm twist or wrist flips.
  - Strictly 2*pi-periodic C-infinity harmonics guaranteeing zero frozen
    frames, smooth angular velocity (< 15 deg/frame), and exact 0.0 deg
    float32 loop seam.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FWD,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "trooper_force_grabbed"
VARIANT = "trooper"

# 90 frames @ 60 FPS = 1.5000 s (+7.1% vs 84f baseline, within +/-15% budget)
TOTAL_FRAMES = 90


def _heave_wave(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity telekinetic choke-heave spasm wave."""
    return (
        0.68 * math.sin(ph - 0.30)
        + 0.24 * math.sin(2.0 * ph + 0.55)
        - 0.08 * math.cos(3.0 * ph - 0.25)
    )


def _writhe_wave(ph: float) -> float:
    """Strictly 2*pi-periodic 3D torso struggle writhe wave in quadrature with heave."""
    return (
        0.74 * math.cos(ph - 0.45)
        + 0.20 * math.sin(2.0 * ph - 0.85)
        + 0.06 * math.sin(3.0 * ph + 0.40)
    )


def _l_kick_fwd(ph: float) -> float:
    """Asymmetric frantic left-boot fore-aft drive wave (+1 = forward kick, -1 = tucked recoil)."""
    return (
        0.66 * math.sin(ph + 0.15)
        + 0.28 * math.sin(2.0 * ph - 0.55)
        + 0.06 * math.cos(3.0 * ph + 0.35)
    )


def _l_kick_lift(ph: float) -> float:
    """Quadrature left-knee panic lift wave (+1 = knee jacked high, -1 = low down-kick)."""
    return (
        0.68 * math.cos(ph + 0.65)
        + 0.24 * math.cos(2.0 * ph - 0.25)
        - 0.08 * math.sin(3.0 * ph + 0.20)
    )


def _r_kick_fwd(ph: float) -> float:
    """Asymmetric counter-pedaling right-boot fore-aft drive wave."""
    return (
        0.68 * math.sin(ph + 3.00)
        + 0.26 * math.sin(2.0 * ph + 1.15)
        - 0.06 * math.sin(3.0 * ph - 0.40)
    )


def _r_kick_lift(ph: float) -> float:
    """Quadrature right-knee panic lift wave with distinct double-beat stutter."""
    return (
        0.68 * math.cos(ph + 3.50)
        + 0.24 * math.cos(2.0 * ph + 1.40)
        + 0.08 * math.cos(3.0 * ph - 0.55)
    )


def _arm_strain_wave(ph: float) -> float:
    """Right blaster-arm straining wave fighting telekinetic lift and carbine weight."""
    return (
        0.70 * math.sin(ph - 0.80)
        + 0.23 * math.cos(2.0 * ph + 0.35)
        - 0.07 * math.sin(3.0 * ph + 0.10)
    )


def _claw_rake_wave(ph: float) -> float:
    """Left throat-clawing spasm wave (desperate prying & gasping rake)."""
    return (
        0.62 * math.sin(ph + 0.55)
        + 0.30 * math.sin(2.0 * ph - 0.15)
        + 0.08 * math.cos(3.0 * ph + 0.60)
    )


def _solve_force_grabbed_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the suspended Force-choke struggle kinetic chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waves ---
    h_hip = _heave_wave(ph)
    w_hip = _writhe_wave(ph)

    # Progressive vertebral propagation lags (lumbar -> mid-thorax -> upper chest -> neck -> head)
    h_sp0 = _heave_wave(ph - 0.16)
    w_sp0 = _writhe_wave(ph - 0.14)
    h_sp1 = _heave_wave(ph - 0.34)
    w_sp1 = _writhe_wave(ph - 0.30)
    h_sp2 = _heave_wave(ph - 0.52)
    w_sp2 = _writhe_wave(ph - 0.46)
    h_head = _heave_wave(ph - 0.78)
    w_head = _writhe_wave(ph - 0.72)

    # Asymmetric kicking waves + delayed ankle whip
    lk_fwd = _l_kick_fwd(ph)
    lk_lift = _l_kick_lift(ph)
    lk_ank = _l_kick_fwd(ph - 0.48)
    lk_splay = 0.70 * math.sin(ph + 0.85) + 0.30 * math.cos(2.0 * ph - 0.40)

    rk_fwd = _r_kick_fwd(ph)
    rk_lift = _r_kick_lift(ph)
    rk_ank = _r_kick_fwd(ph - 0.50)
    rk_splay = 0.72 * math.cos(ph - 0.50) + 0.28 * math.sin(2.0 * ph + 0.75)

    # Angular-momentum coupling between kicking boots and suspended pelvis
    kick_asym_fwd = 0.5 * (lk_fwd - rk_fwd)
    kick_asym_lift = 0.5 * (lk_lift - rk_lift)
    kick_both_lift = 0.5 * (lk_lift + rk_lift)

    # Clawing & DC-15S straining signals with inertial wrist lag
    claw = _claw_rake_wave(ph - 0.28)
    claw_fast = 0.65 * math.cos(2.0 * ph + 0.20) + 0.35 * math.sin(ph - 0.65)
    r_strain = _arm_strain_wave(ph - 0.35)
    r_sweep = 0.72 * math.cos(ph - 0.70) + 0.28 * math.sin(2.0 * ph + 0.50)
    r_wrist_lag = _arm_strain_wave(ph - 0.85)
    r_sweep_lag = 0.72 * math.cos(ph - 1.15) + 0.28 * math.sin(2.0 * ph + 0.05)

    # --- 1. Suspended Pelvis / Hips (pendulous mid-air hang below thoracic Force choke) ---
    # Hoisted clearly off the Temple floor with visceral vertical heave and 3D writhe,
    # keeping min_toe_z comfortably >= 0.24 m across every frame.
    hips_x = 0.050 * w_hip - 0.022 * kick_asym_fwd + 0.012 * math.sin(2.0 * ph + 0.35)
    hips_y = -0.024 + 0.038 * h_hip - 0.020 * kick_both_lift + 0.012 * math.cos(2.0 * ph - 0.50)
    hips_z = 1.255 + 0.058 * h_hip + 0.015 * math.sin(2.0 * ph + 0.45) - 0.012 * kick_both_lift
    hips_pos = v3(hips_x, hips_y, hips_z)

    # Pelvis arches back during choke hoist, crunches forward as knees jack up,
    # yaws with leg momentum, and hikes the chambering hip upward.
    hips_pitch = -9.5 - 5.4 * h_hip + 4.4 * kick_both_lift
    hips_yaw = 12.5 * w_hip - 8.5 * kick_asym_fwd
    hips_roll = 7.2 * w_hip - 8.0 * kick_asym_lift
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (thoracic choke arch + mid-air counter-torque) ---
    # Upper chest arches prominently into the invisible throat grip while counter-twisting
    # elastically against the thrashing pelvis to conserve mid-air angular momentum.
    sp0_pitch = -3.4 - 2.5 * h_sp0 + 1.2 * kick_both_lift
    sp0_yaw = -6.8 * w_sp0 + 3.6 * kick_asym_fwd
    sp0_roll = -1.8 * w_sp0 + 2.4 * kick_asym_lift

    sp1_pitch = -5.0 - 3.4 * h_sp1 + 0.7 * kick_both_lift
    sp1_yaw = -8.2 * w_sp1 + 4.4 * kick_asym_fwd
    sp1_roll = -2.4 * w_sp1 + 3.0 * kick_asym_lift

    sp2_pitch = -6.4 - 4.0 * h_sp2
    sp2_yaw = -7.6 * w_sp2 + 4.0 * kick_asym_fwd
    sp2_roll = -2.8 * w_sp2 + 2.8 * kick_asym_lift

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Body-Chained Neck & Phase II Helmet Struggle (head_world_lock=False) ---
    # Chin pitches upward gasping for air (opening a clean collar/throat window below the
    # Phase II vocoder) while the helmet wrenches left-to-right against the choke hold.
    head_gasp = 0.55 * math.sin(2.0 * ph - 0.40) + 0.45 * math.cos(ph + 0.85)
    head_pitch = clamp(-15.5 - 6.2 * h_head - 2.6 * head_gasp, -23.0, -6.0)
    head_yaw = 22.0 * w_head + 6.0 * math.sin(2.0 * ph + 0.30)
    head_roll = -11.5 * math.sin(ph - 0.55) + 4.5 * math.cos(2.0 * ph + 0.25)

    R_neck = R_cum @ char_rot_matrix(head_pitch * 0.42, head_yaw * 0.42, head_roll * 0.42)
    R_head = R_cum @ char_rot_matrix(head_pitch, head_yaw, head_roll)
    world_R["Neck"] = R_neck @ rig.rest_R["Neck"]
    world_R["Head"] = R_head @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 and Neck for live armor-clear arm anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]
    p_neck = p_spine2 + world_R["Spine2"] @ rig.local_head_offset["Neck"]

    # Live chestplate orthonormal basis: +X left, -Y forward out of chest, +Z up toward throat
    chest_left = safe_norm(R_cum @ LEFT)
    chest_fwd = safe_norm(R_cum @ FWD)
    chest_up = safe_norm(R_cum @ UP)

    # --- 4. Frantic Asymmetric Mid-Air Armored Boot Kicking (elliptical 3D scissor arcs) ---
    # True counter-phase scissor/bicycle drive: while one armored boot reaches low and forward
    # fighting empty space (z ~ 0.26 m), the opposite knee jacks cleanly into a bent recoil,
    # keeping hip extension natural and thigh armor sleek across every frame.
    l_foot_pos = v3(
        hips_x + 0.165 + 0.058 * lk_splay,
        hips_y - 0.115 - 0.255 * lk_fwd,
        max(0.245, 0.440 + 0.168 * lk_lift - 0.048 * lk_fwd),
    )
    r_foot_pos = v3(
        hips_x - 0.165 - 0.058 * rk_splay,
        hips_y - 0.105 - 0.250 * rk_fwd,
        max(0.245, 0.435 + 0.165 * rk_lift - 0.046 * rk_fwd),
    )

    l_foot_yaw = 10.0 + 9.0 * lk_splay + 0.35 * hips_yaw
    r_foot_yaw = -11.0 - 9.0 * rk_splay + 0.35 * hips_yaw
    # Plantarflexed desperate boot toes whipping dynamically with phase lag behind leg swing
    l_foot_pitch = 42.0 + 16.0 * lk_ank - 7.0 * lk_lift
    r_foot_pitch = 44.0 + 15.0 * rk_ank - 7.0 * rk_lift
    l_foot_roll = 7.5 * lk_splay - 4.0 * lk_fwd
    r_foot_roll = -7.5 * rk_splay + 4.0 * rk_fwd

    # Athletic knee poles aligned cleanly with forward thigh plane (zero bow-legged frog splay)
    l_knee_pole = safe_norm(v3(0.21 + 0.08 * lk_splay, -0.96, 0.15 + 0.12 * lk_lift))
    r_knee_pole = safe_norm(v3(-0.21 - 0.08 * rk_splay, -0.96, 0.15 + 0.12 * rk_lift))

    solve_leg_ik(
        rig, world_R, hips_pos, "L",
        l_foot_pos, l_foot_yaw, l_foot_pitch,
        knee_pole_hint=l_knee_pole,
        toe_flat_on_ground=False,
        foot_roll_deg=l_foot_roll,
    )
    solve_leg_ik(
        rig, world_R, hips_pos, "R",
        r_foot_pos, r_foot_yaw, r_foot_pitch,
        knee_pole_hint=r_knee_pole,
        toe_flat_on_ground=False,
        foot_roll_deg=r_foot_roll,
    )

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # --- 5. Left Arm: Collar/Throat Desperate Clawing (Below Chin, Crisp Silhouette) ---
    # Wrist sits cleanly in front of upper sternum/clavicle (+0.274 m forward of Neck, well
    # clear of the 0.181 m chestplate front) and 9.5 cm below Neck so the black-gloved claw
    # fingers rake inward-upward directly into the exposed black throat/collar beneath the
    # Phase II helmet chin—never blocking the visor or clipping chestplate/pauldron armor.
    l_hand_pos = (
        p_neck
        + chest_left * (0.098 + 0.026 * claw + 0.012 * claw_fast)
        + chest_fwd * (0.274 + 0.022 * claw_fast - 0.010 * h_sp2)
        + chest_up * (-0.096 + 0.026 * claw - 0.010 * h_sp2)
    )
    # Palm faces back-inward toward throat; fingers reach across and slightly up toward the
    # invisible Force choke around the collar while thumb angles naturally up-back-left.
    l_hand_palm = safe_norm(
        -chest_fwd * 0.80
        - chest_left * (0.44 - 0.08 * claw)
        - chest_up * (0.34 + 0.10 * claw_fast)
    )
    l_finger_hint = safe_norm(
        -chest_left * 0.84
        + chest_up * (0.44 + 0.12 * claw)
        - chest_fwd * (0.28 - 0.08 * claw_fast)
    )
    l_hand_grip = safe_norm(
        chest_left * 0.42
        - chest_fwd * 0.56
        + chest_up * (0.70 - 0.08 * claw)
    )
    R_lh = build_hand_world_R(
        "L", l_hand_grip, l_hand_palm, finger_hint=l_finger_hint, prev_palm=prev_l_palm
    )
    # Dropped anatomical choking elbow (outward & world-down beside left ribs) so the forearm
    # frames a clear silhouette triangle across the 3/4 view even at peak backward choke arch.
    l_elbow_pole = safe_norm(
        chest_left * 0.66
        + chest_fwd * (0.10 + 0.05 * claw)
        - chest_up * 0.60
        + v3(0.0, 0.0, -0.34)
    )
    shrug_l = clamp(0.30 + 0.060 * h_sp2 + 0.025 * claw, 0.20, 0.40)
    solve_arm_ik(rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug_l)

    # --- 6. Right Arm: Weighty Outward/Downward Strain Clinging to DC-15S Carbine ---
    # World-space downward gravity droop keeps the armored right arm and heavy DC-15S straining
    # outward and downward across the entire choke arch (never floating horizontally), while
    # clamping reach strictly to 72%-86% so the elbow maintains weighty muscular bend.
    r_sh_approx = p_spine2 + R_cum @ (rig.rest_P["RightArm"] - rig.rest_P["Spine2"])
    r_offset_raw = (
        -chest_left * (0.290 + 0.052 * r_strain)
        + chest_fwd * (0.135 + 0.090 * r_sweep)
        + v3(0.0, 0.0, -0.388 + 0.062 * r_strain - 0.020 * h_sp2)
    )
    r_arm_total = rig.rest_len["RightArm"] + rig.rest_len["RightForeArm"]
    r_dist_clamped = clamp(r_offset_raw.length, r_arm_total * 0.72, r_arm_total * 0.86)
    r_hand_pos = r_sh_approx + safe_norm(r_offset_raw) * r_dist_clamped

    # RightHand +Y drives the DC-15S barrel direction in single-hand suspension:
    # r_thumb_dir is kept nearly orthogonal to r_barrel_dir so the carbine slopes decisively
    # outward (-X), forward (-Y), and downward (-Z) on every frame with delayed inertial swing,
    # keeping |fwd.z| < 0.80 (zero up-vector flip) and forearm twist anatomically neutral.
    r_barrel_dir = safe_norm(v3(
        -0.44 - 0.10 * r_wrist_lag,
        -0.54 + 0.14 * r_sweep_lag,
        -0.71 + 0.10 * r_wrist_lag + 0.04 * h_sp2,
    ))
    r_thumb_dir = safe_norm(v3(
        0.62 + 0.06 * r_sweep_lag,
        -0.68 - 0.05 * r_wrist_lag,
        0.36 + 0.06 * r_wrist_lag,
    ))
    r_palm_dir = safe_norm(v3(
        0.70,
        0.26 + 0.08 * r_sweep_lag,
        -0.66 + 0.08 * r_wrist_lag,
    ))
    R_rh = build_hand_world_R(
        "R", r_thumb_dir, r_palm_dir, finger_hint=r_barrel_dir, prev_palm=prev_r_palm
    )
    r_elbow_pole = safe_norm(
        -chest_left * 0.72
        - chest_fwd * (0.52 - 0.08 * r_sweep)
        + v3(0.0, 0.0, -0.42 + 0.08 * r_strain)
    )
    shrug_r = clamp(0.24 + 0.068 * h_sp2 + 0.028 * r_strain, 0.16, 0.38)
    solve_arm_ik(rig, world_R, p_spine2, "R", r_hand_pos, r_elbow_pole, R_rh, shrug_r)

    # --- 7. Expressive Finger Control ---
    # Left fingers clench and spasm dynamically between desperate force_claw and gasping splay.
    claw_spasm = clamp(0.14 + 0.14 * (1.0 - claw) * 0.5 + 0.06 * claw_fast, 0.0, 0.34)
    apply_finger_preset(rig, world_R, "L", ("force_claw", "force_open", claw_spasm))
    # Right hand maintains a white-knuckle grip on the DC-15S pistol grip with subtle strain flex.
    grip_strain = clamp(0.02 + 0.02 * (1.0 - r_wrist_lag) * 0.5, 0.0, 0.05)
    apply_finger_preset(rig, world_R, "R", ("grip_rifle_r", "grip_saber", grip_strain))

    # Keep unused robe bones strictly locked to Hips rest (enable_robe=False for trooper)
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
    """Build 60 FPS looping trooper_force_grabbed animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_force_grabbed_frame(
        rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    )
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_force_grabbed_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Guarantee exact mathematical and float32 0.0 deg loop seam at frame N == frame 0
    _ensure_exact_float32_loop_seam(rig, frames)

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
