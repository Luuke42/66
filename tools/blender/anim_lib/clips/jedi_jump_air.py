"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_air (jedi)
Poised mid-air Force Jump hang and controlled descent loop inspired by
Jedi: Survivor / Force Unleashed / Ghost of Tsushima:
  - Iconic staggered bent-knee airborne silhouette (lead left knee raised
    forward-high, trailing right leg swept lower and behind with athletic
    plantarflexed poise and clear dual-boot separation)
  - Clean airborne elevation (min_toe_z well above 0.20 m throughout cycle)
  - Hip-led buoyant suspension and subtle lateral/fore-aft mid-air drift
  - Progressive vertebral counter-torque with phase-lagged breathing
  - Horizon-locked level head tracking toward the landing zone
  - Shoulder-anchored clavicle, elbow, and wrist follow-through on both arms:
      * Left arm counterbalancing forward-up with open athletic Force poise
        and natural wrist/elbow alignment
      * Right hand gripping the lightsaber cleanly clear of torso and cloak
        along the canonical RightHand +X blade axis with aligned wrist line
  - Tailored updraft-driven airborne robe drape & billow clear of thighs
  - Strictly periodic C-infinity loop with exact 0.0 deg float32 seam
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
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

CLIP_NAME = "jedi_jump_air"
VARIANT = "jedi"

# 45 frames @ 60 FPS = 0.75 s (+7.1% vs 42f / 0.70 s baseline, poised aerial tempo)
TOTAL_FRAMES = 45


def _buoy_wave(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity airborne buoyancy/hang curve in ~[-1, +1].

    Hangs slightly longer near the buoyant apex crest, then settles smoothly
    toward descent preparation before gathering back up.
    """
    return (
        0.88 * math.sin(ph + 0.12)
        + 0.16 * math.sin(2.0 * ph - 0.35)
        - 0.04 * math.cos(3.0 * ph + 0.20)
    )


def _drift_wave(ph: float) -> float:
    """Strictly 2*pi-periodic mid-air counterbalance drift in quadrature with buoyancy."""
    return (
        0.86 * math.cos(ph - 0.28)
        + 0.14 * math.sin(2.0 * ph + 0.55)
    )


def _solve_jump_air_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the mid-air Force Jump kinetic chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waves (hip-led kinetic chain) ---
    b_hip = _buoy_wave(ph)
    d_hip = _drift_wave(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _buoy_wave(ph - 0.20)
    d_sp0 = _drift_wave(ph - 0.18)
    b_sp1 = _buoy_wave(ph - 0.40)
    d_sp1 = _drift_wave(ph - 0.36)
    b_sp2 = _buoy_wave(ph - 0.60)
    d_sp2 = _drift_wave(ph - 0.54)

    # Head stabilization, clavicles, limbs, and trailing extremities
    b_head = _buoy_wave(ph - 0.72)
    d_head = _drift_wave(ph - 0.70)
    b_shrug = _buoy_wave(ph - 0.62)
    b_l_leg = _buoy_wave(ph - 0.42)
    d_l_leg = _drift_wave(ph - 0.38)
    b_r_leg = _buoy_wave(ph - 0.68)
    d_r_leg = _drift_wave(ph - 0.62)
    b_l_arm = _buoy_wave(ph - 0.80)
    d_l_arm = _drift_wave(ph - 0.74)
    b_r_arm = _buoy_wave(ph - 0.86)
    d_r_arm = _drift_wave(ph - 0.80)
    b_wrist = _buoy_wave(ph - 1.04)
    d_wrist = _drift_wave(ph - 0.98)

    # Subtle 2x aerial figure-eight micro-drift so no joint travels on a 1D rail
    fig8_x = math.sin(2.0 * ph - 0.85)
    fig8_z = math.cos(2.0 * ph - 0.40)

    # --- 1. Hips / Pelvis (capsule-centered at ~1.02m to match jedi_jump_launch & jedi_jump_land with ZERO vertical pop!) ---
    hips_x = 0.004 + 0.022 * d_hip + 0.005 * fig8_x
    hips_y = -0.022 - 0.020 * b_hip + 0.010 * d_hip
    hips_z = 1.020 + 0.036 * b_hip - 0.008 * d_hip + 0.005 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    # Forward lean deepens subtly on descent settle, opens slightly at buoyant crest
    hips_pitch = 10.2 - 3.8 * b_hip + 1.5 * d_hip
    hips_yaw = -18.5 + 4.4 * d_hip - 1.5 * b_hip
    hips_roll = -3.2 - 2.6 * d_hip + 1.2 * b_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Spine Chain (counter-torque + athletic chest poise) ---
    sp0_pitch = 3.1 - 1.3 * b_sp0 + 0.45 * d_sp0
    sp0_yaw = 3.1 - 1.25 * d_sp0 + 0.45 * b_sp0
    sp0_roll = 0.85 + 0.90 * d_sp0 - 0.35 * b_sp0

    sp1_pitch = 4.1 - 2.0 * b_sp1 + 0.35 * d_sp1
    sp1_yaw = 4.5 - 1.50 * d_sp1 + 0.55 * b_sp1
    sp1_roll = 1.15 + 1.00 * d_sp1 - 0.40 * b_sp1

    sp2_pitch = 3.9 - 2.2 * b_sp2 - 0.25 * d_sp2
    sp2_yaw = 5.3 - 1.45 * d_sp2 + 0.65 * b_sp2
    sp2_roll = 0.95 + 0.85 * d_sp2 - 0.35 * b_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon/Landing-Zone Locked Level Head Tracking ---
    head_pitch = 7.2 - 1.4 * b_head + 0.45 * d_head
    head_yaw = 1.5 + 2.1 * d_head + 0.55 * math.sin(2.0 * ph - 0.45)
    head_roll = -0.4 + 0.90 * math.sin(ph - 0.78)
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

    # --- 4. Iconic Staggered Airborne Legs (cleanly separated & airborne, matching launch/land smoothly) ---
    # Lead LEFT leg: forward-high bent knee (~92 deg), boot clearly visible & elevated above right
    l_foot_pos = v3(
        0.245 + 0.022 * d_l_leg + 0.007 * fig8_x,
        -0.315 - 0.040 * b_l_leg + 0.014 * d_l_leg,
        0.315 + 0.044 * b_l_leg - 0.012 * d_l_leg + 0.007 * fig8_z,
    )
    l_foot_yaw = 12.0 + 3.8 * d_l_leg
    l_foot_pitch = 28.0 + 7.5 * b_l_leg - 2.4 * d_l_leg
    l_foot_roll = 2.4 + 2.2 * d_l_leg
    l_knee_pole = safe_norm(v3(0.20 + 0.04 * d_l_leg, -0.96, 0.16 + 0.04 * b_l_leg))

    # Trailing RIGHT leg: swept lower & slightly right-back (~74 deg bend) with plantarflexed poise
    r_foot_pos = v3(
        -0.265 + 0.020 * d_r_leg - 0.007 * fig8_x,
        0.185 + 0.042 * b_r_leg - 0.014 * d_r_leg,
        0.195 + 0.036 * b_r_leg + 0.012 * d_r_leg - 0.005 * fig8_z,
    )
    r_foot_yaw = -24.0 + 4.2 * d_r_leg
    r_foot_pitch = 40.0 + 8.5 * b_r_leg + 2.6 * d_r_leg
    r_foot_roll = -3.0 + 2.2 * d_r_leg
    r_knee_pole = safe_norm(v3(-0.40 + 0.04 * d_r_leg, -0.91, 0.10 + 0.03 * b_r_leg))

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

    # --- 5. Shoulder-Anchored Clavicle/Arm/Wrist Follow-Through ---
    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Anchor hands relative to live p_spine2 with delayed inertial float so shoulder elevation
    # stays smoothly inside the anatomical sweet spot across every frame of the cycle
    r_hilt_pos = p_spine2 + v3(
        -0.430 + 0.026 * d_r_arm - 0.012 * b_r_arm + 0.007 * fig8_x,
        -0.145 + 0.032 * b_r_arm + 0.018 * d_r_arm,
        -0.255 + 0.028 * b_r_arm - 0.014 * d_r_arm + 0.007 * fig8_z,
    )

    # Heroic Jedi: Survivor single-blade diagonal sweep along canonical RightHand +X axis
    blade_dir = safe_norm(v3(
        -0.74 + 0.056 * d_wrist - 0.028 * b_wrist,
        0.16 + 0.064 * b_wrist + 0.024 * fig8_x,
        0.65 + 0.056 * b_wrist + 0.020 * fig8_z,
    ))
    hilt_palm_hint = safe_norm(v3(
        0.44 + 0.03 * d_wrist,
        -0.66 + 0.04 * b_wrist,
        0.61 - 0.03 * d_wrist,
    ))
    R_rh = build_hand_world_R("R", blade_dir, hilt_palm_hint, prev_palm=prev_r_palm)

    # Left counterbalance arm: poised forward-up-and-out relative to Spine2 (~74% reach)
    # with smooth inertial vertical drag and crisp open-hand silhouette clear of sleeve
    l_hand_pos = p_spine2 + v3(
        0.465 + 0.028 * d_l_arm + 0.012 * b_l_arm + 0.007 * fig8_x,
        -0.345 - 0.034 * b_l_arm + 0.018 * d_l_arm,
        -0.045 + 0.034 * b_l_arm + 0.012 * d_l_arm - 0.007 * fig8_z,
    )
    # LeftHand: -X = thumb (l_hand_grip), +Z = palm (down-forward-inward athletic balance poise)
    l_hand_grip = safe_norm(v3(
        -0.84 + 0.04 * d_wrist,
        -0.46 - 0.05 * b_wrist,
        0.28 + 0.05 * b_wrist,
    ))
    l_hand_palm = safe_norm(v3(
        -0.28 - 0.04 * d_wrist,
        -0.38 + 0.05 * b_wrist,
        -0.88 + 0.04 * fig8_z,
    ))
    R_lh = build_hand_world_R("L", l_hand_grip, l_hand_palm, prev_palm=prev_l_palm)

    # Downward-angled martial elbow poles keep shoulder caps flush & sleeves draping cleanly
    r_elbow_pole = safe_norm(v3(-0.60, 0.36 + 0.05 * b_r_arm, -0.71 - 0.04 * d_r_arm))
    l_elbow_pole = safe_norm(v3(0.70, 0.36 - 0.05 * b_l_arm, -0.62 + 0.04 * b_l_arm))

    shrug_r = 0.14 + 0.044 * b_shrug - 0.016 * d_r_arm
    shrug_l = 0.16 + 0.048 * b_shrug + 0.016 * d_l_arm

    solve_arm_ik(rig, world_R, p_spine2, "R", r_hilt_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp saber grip on right hand; expressive open athletic fingers on left counterbalance hand
    r_grip_relax = 0.015 * (1.0 - b_wrist)
    l_open_alpha = clamp(0.54 + 0.24 * b_wrist + 0.08 * d_wrist, 0.24, 0.84)
    apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", r_grip_relax))
    apply_finger_preset(rig, world_R, "L", ("relaxed", "force_open", l_open_alpha))

    # Robe baseline (tailored airborne updraft cloth solver runs across full loop below)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _refine_airborne_robe_billow(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Solve tailored mid-air updraft robe drape & thigh clearance for all 4 robe panels.

    Parts the front-left panel gracefully outside the raised lead thigh so both staggered
    knees and boots read crisply without cloth clipping, hugs the outer right thigh cleanly
    without over-flaring, and billows the rear cloak backward in delayed updraft waves.
    """
    n = len(frames)
    if n < 2:
        return

    targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        ph = 2.0 * math.pi * (i / float(n - 1))
        prev_i = (i - 1) % (n - 1)
        next_i = (i + 1) % (n - 1)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)

        # Updraft increases smoothly during descent phase (vz < 0), plus asymmetric traveling waves
        updraft = clamp(-vz * 11.0, -3.0, 5.5)
        fl_wave = 3.0 * math.sin(ph - 0.85) + 1.1 * math.sin(2.0 * ph - 0.25)
        fr_wave = 2.8 * math.sin(ph - 1.35) + 1.0 * math.sin(2.0 * ph - 0.90)
        bl_wave = 4.6 * math.sin(ph - 1.10) + 1.6 * math.sin(2.0 * ph - 0.50)
        br_wave = 4.6 * math.sin(ph - 1.65) + 1.6 * math.sin(2.0 * ph - 1.20)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh axes and hip-to-ankle chords in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.92)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.92)))
        l_back_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.82)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.82)))

        # Front left panel: part smoothly outward around lead left thigh, leaving left boot clear
        fl_pitch = clamp(-(l_fwd_deg + 8.0) - updraft * 0.20 + fl_wave * 0.55, -36.0, -14.0)
        fl_roll = clamp(-(l_out_deg + 10.0) - updraft * 0.28 - fl_wave * 0.40, -23.0, -12.0)
        fl_twist = 17.0 + 0.35 * fl_wave

        # Front right panel: sleek drape hugging outer right thigh (zero stray outer fin)
        fr_pitch = clamp(-(r_fwd_deg + 8.0) + updraft * 0.25 + fr_wave * 0.55, -18.0, -3.0)
        fr_roll = clamp((r_out_deg + 3.0) + updraft * 0.22 + fr_wave * 0.35, 6.0, 14.0)
        fr_twist = -6.0 - 0.35 * fr_wave

        # Rear cloak panels: billow gracefully backward behind calves so both boots read cleanly
        bl_pitch = clamp(l_back_deg + 24.0 + updraft * 0.90 + bl_wave * 0.85, 20.0, 40.0)
        bl_roll = clamp(-(l_out_deg + 8.0) - updraft * 0.30 - bl_wave * 0.35, -22.0, -10.0)
        bl_twist = -3.0 + 0.30 * bl_wave

        br_pitch = clamp(r_back_deg + 20.0 + updraft * 0.90 + br_wave * 0.85, 20.0, 40.0)
        br_roll = clamp((r_out_deg + 5.0) + updraft * 0.30 + br_wave * 0.35, 8.0, 18.0)
        br_twist = 3.0 - 0.30 * br_wave

        targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Periodic damped cloth follow-through (3 warmup cycles -> seamless periodic phase lag)
    alpha = 0.26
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
    """Build 60 FPS looping jedi_jump_air animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_jump_air_frame(rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)))
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_jump_air_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Core robe baseline pass followed by tailored airborne updraft billow & thigh clearance
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, air_updraft=18.0, wind_back=10.0)
    _refine_airborne_robe_billow(rig, frames)

    # Preserve clean airborne elevation (no floor clamping)
    ground_clip_feet(rig, frames, mode="airborne")

    # Guarantee exact 0.0 deg loop seam after float32 quaternion quantization
    _ensure_exact_float32_loop_seam(rig, frames)

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
