"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_force_push_charge (jedi)
Coiled Force Unleashed / Jedi: Survivor telekinetic gather loop with a deep wide
martial stance, hip-led kinetic chain, progressive vertebral counter-torque,
horizon-locked target gaze, right hand drawing the lightsaber back-right clear
of the body on the RightHand +X blade axis, left open palm (force_open) coiling
beside the chest with living diaphragmatic compression and telekinetic
micro-tremor, zero-clip thigh/boot robe drape with subtle Force-swirl flutter,
and an exact 0.0 deg loop seam.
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

CLIP_NAME = "jedi_force_push_charge"
VARIANT = "jedi"

# 54 frames @ 60 FPS = 0.90 s (+12.5% vs 48f baseline, cleanly within +/-15% budget)
TOTAL_FRAMES = 54


def _gather_breath(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity pressurized breath wave in roughly [-1, +1].

    Positive crest = deep coiled inhale compression into the core;
    negative trough = taut pressurized telekinetic swell ready to unleash.
    """
    return (
        -0.84 * math.cos(ph)
        + 0.22 * math.sin(2.0 * ph - 0.18)
        - 0.05 * math.cos(3.0 * ph + 0.10)
    )


def _coil_drive(ph: float) -> float:
    """Strictly 2*pi-periodic hip-led weight transfer & coil wave in quadrature with breath."""
    return 0.86 * math.sin(ph - 0.30) + 0.14 * math.sin(2.0 * ph + 0.35)


def _telekinetic_tremor(ph: float, phase_shift: float = 0.0) -> float:
    """Strictly 2*pi-periodic high-frequency Force strain micro-tremor in roughly [-1, +1].

    Uses integer harmonics (3x, 4x, 5x) so the loop seam remains mathematically exact
    while giving the coiled open palm living telekinetic tension on every frame.
    """
    return (
        0.52 * math.sin(3.0 * ph + phase_shift)
        + 0.34 * math.cos(4.0 * ph - 0.65 + phase_shift * 1.3)
        + 0.14 * math.sin(5.0 * ph + 0.40 - phase_shift * 0.7)
    )


def _solve_charge_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the coiled Force Push telekinetic gather chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed organic waveforms (hip-led kinetic chain) ---
    b_hip = _gather_breath(ph)
    w_hip = _coil_drive(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _gather_breath(ph - 0.18)
    w_sp0 = _coil_drive(ph - 0.16)
    b_sp1 = _gather_breath(ph - 0.36)
    w_sp1 = _coil_drive(ph - 0.32)
    b_sp2 = _gather_breath(ph - 0.54)
    w_sp2 = _coil_drive(ph - 0.48)

    # Head stabilization & upper-limb follow-through lags
    b_head = _gather_breath(ph - 0.68)
    b_shrug = _gather_breath(ph - 0.60)
    b_lhand = _gather_breath(ph - 0.74)
    w_lhand = _coil_drive(ph - 0.68)
    b_lwrist = _gather_breath(ph - 0.90)
    w_lwrist = _coil_drive(ph - 0.84)

    b_rhand = _gather_breath(ph - 0.82)
    w_rhand = _coil_drive(ph - 0.76)
    b_rwrist = _gather_breath(ph - 1.00)
    w_rwrist = _coil_drive(ph - 0.94)

    # Figure-eight organic readiness & pressure-modulated telekinetic micro-tremor
    fig8_x = math.sin(2.0 * ph - 0.95)
    fig8_z = math.cos(2.0 * ph - 0.55)
    # Tremor stays alive throughout the loop and intensifies at the pressurized swell
    pressure_env = 0.62 + 0.38 * clamp(0.5 - 0.5 * b_lhand, 0.0, 1.0)
    trem_x = pressure_env * _telekinetic_tremor(ph, 0.0)
    trem_y = pressure_env * _telekinetic_tremor(ph, 1.15)
    trem_z = pressure_env * _telekinetic_tremor(ph, 2.35)
    trem_rot = pressure_env * _telekinetic_tremor(ph, 0.60)

    # --- 1. Hips / Pelvis (deep wide coiled base, dynamic diagonal weight transfer) ---
    # Positive w_hip loads into the forward lead left leg (+X/-Y);
    # positive b_hip compresses deeper back into the rear right anchor hip (-X/+Y/-Z).
    hips_x = 0.014 + 0.030 * w_hip - 0.012 * b_hip + 0.005 * fig8_x
    hips_y = 0.026 - 0.030 * w_hip + 0.016 * b_hip
    hips_z = 0.876 - 0.021 * b_hip - 0.011 * w_hip - 0.005 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 9.8 + 2.6 * b_hip + 1.8 * w_hip
    hips_yaw = 15.5 + 5.0 * b_hip - 3.6 * w_hip
    hips_roll = 1.4 + 1.5 * b_hip - 2.4 * w_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Spine Chain (coiled counter-torque + ribcage compression) ---
    # Lumbar carries the coiled hip lean; mid-thoracic amplifies left-side draw torque;
    # upper chest counter-torques hip sway and expands/compresses visibly with breath.
    sp0_pitch = 3.2 + 1.05 * b_sp0 + 0.40 * w_sp0
    sp0_yaw = 3.6 + 1.35 * b_sp0 - 1.05 * w_sp0
    sp0_roll = 0.25 + 0.70 * w_sp0

    sp1_pitch = 3.4 - 1.25 * b_sp1 + 0.30 * w_sp1
    sp1_yaw = 4.2 + 1.65 * b_sp1 - 1.30 * w_sp1
    sp1_roll = 0.15 + 0.88 * w_sp1 - 0.40 * b_sp1

    sp2_pitch = 2.6 - 2.15 * b_sp2 - 0.30 * w_sp2
    sp2_yaw = 3.8 + 1.55 * b_sp2 - 1.45 * w_sp2
    sp2_roll = -0.35 + 0.80 * w_sp2 - 0.65 * b_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Level Head Tracking ---
    # Razor-focused predatory gaze locked straight down the target line (-Y).
    head_pitch = 3.4 - 1.30 * b_head + 0.40 * math.sin(ph - 0.68)
    head_yaw = -0.4 + 1.85 * math.sin(ph - 0.85) + 0.40 * math.sin(2.0 * ph - 0.30)
    head_roll = -0.4 + 1.10 * math.cos(ph - 0.72)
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

    # --- 4. Deep Wide Grounded Martial Stance Legs ---
    # Wide 0.52m x 0.54m athletic base bracing against the gathering Force pressure
    # while keeping thigh flexion inside the outer wool robe's clean zero-clip envelope.
    l_foot_pos = v3(0.255, -0.285, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.265, 0.255, FOOT_SOLE_Z)

    l_foot_yaw = 14.0
    r_foot_yaw = -34.0
    # Subtle rear-heel pressure release as weight drives forward into the lead knee;
    # toes remain planted flat on Z=0 throughout the loop.
    r_foot_pitch = max(0.0, 2.4 + 3.4 * w_hip - 1.2 * b_hip)
    l_foot_pitch = 0.0
    l_foot_roll = 1.35 * w_hip
    r_foot_roll = 1.55 * w_hip

    # Knees track cleanly over toes with athletic outward martial torque
    l_knee_pole = safe_norm(v3(0.36 + 0.05 * w_hip, -0.92, 0.14))
    r_knee_pole = safe_norm(v3(-0.62 - 0.05 * (-w_hip), -0.78, 0.12))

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

    # --- 5. Right Arm: Lightsaber Drawn Back-Right Clear of Body (RightHand +X Blade Axis) ---
    # Counterbalances the coiled left Force hand cleanly outside the right hip/cloak with
    # natural forearm alignment and zero wrist distortion or blade separation.
    hilt_pos = v3(
        -0.460 - 0.028 * b_rhand + 0.022 * w_rhand + 0.006 * fig8_x,
        0.120 + 0.036 * b_rhand - 0.028 * w_rhand,
        0.995 - 0.026 * b_rhand - 0.012 * w_rhand + 0.006 * fig8_z,
    )

    # Blade cuts a dramatic outward-back-right diagonal clearly framing the silhouette
    blade_dir = safe_norm(v3(
        -0.80 - 0.036 * b_rwrist + 0.028 * w_rwrist,
        0.12 + 0.062 * b_rwrist - 0.042 * w_rwrist + 0.018 * fig8_x,
        0.58 - 0.060 * b_rwrist + 0.036 * fig8_z + 0.010 * trem_z,
    ))

    # Singularity-free palm hint (~88 deg from blade_dir across entire cycle) keeping
    # RightHand +Y aligned with RightForeArm +Y (zero wrist flipping or cuff twist).
    hilt_palm_hint = safe_norm(v3(
        0.20 + 0.04 * b_rwrist,
        -0.97,
        0.06 + 0.05 * w_rwrist,
    ))

    # --- 6. Left Arm: Coiled Open Palm (force_open) Beside Chest + Telekinetic Tremor ---
    # Sculptural coiled martial bend keeps LeftArm aligned cleanly with the outer robe
    # sleeve while framing the splayed open palm cleanly beside the left chest (below
    # the collar) with living oval gather motion and telekinetic micro-tremor.
    l_hand_pos = v3(
        0.285 - 0.018 * b_lhand + 0.016 * w_lhand + 0.005 * fig8_x + 0.0046 * trem_x,
        -0.388 + 0.032 * b_lhand - 0.022 * w_lhand + 0.0050 * trem_y,
        1.170 - 0.025 * b_lhand + 0.014 * w_lhand + 0.004 * fig8_z + 0.0046 * trem_z,
    )

    # Open left palm aimed squarely forward (-Y) with slight inward cup & micro-tremor rock
    l_hand_grip = safe_norm(v3(
        -0.96,
        0.15 + 0.04 * b_lwrist + 0.026 * trem_rot,
        0.24 - 0.05 * w_lwrist + 0.030 * trem_x,
    ))
    l_hand_palm = safe_norm(v3(
        -0.18 - 0.04 * b_lwrist + 0.026 * trem_x,
        -0.91,
        -0.36 + 0.06 * b_lwrist - 0.04 * w_lwrist + 0.028 * trem_z,
    ))

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    R_rh = build_hand_world_R("R", blade_dir, hilt_palm_hint, prev_palm=prev_r_palm)
    R_lh = build_hand_world_R("L", l_hand_grip, l_hand_palm, prev_palm=prev_l_palm)

    # Natural martial elbow poles aligned cleanly with sleeve drape (back-out-down)
    r_elbow_pole = safe_norm(v3(-0.48, 0.76, -0.44 + 0.04 * b_rhand))
    l_elbow_pole = safe_norm(v3(0.42 + 0.04 * b_lhand, 0.78 + 0.03 * b_lhand, -0.46 - 0.03 * w_lhand))

    # Clavicle follow-through: left shoulder coils taut under Force pressure, right anchors saber
    shrug_r = 0.22 + 0.055 * b_shrug
    shrug_l = 0.25 + 0.075 * (-b_shrug) + 0.018 * trem_rot

    solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp saber grip on right hand; wide-open splayed force_open left palm with living
    # telekinetic micro-tension quiver (stays 90%-100% pure force_open across entire cycle).
    r_grip_relax = 0.012 * (1.0 - b_rwrist)
    l_open_strain = clamp(0.040 + 0.032 * (-b_lwrist) + 0.028 * trem_rot, 0.0, 0.10)
    apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", r_grip_relax))
    apply_finger_preset(rig, world_R, "L", ("force_open", "force_claw", l_open_strain))

    # Robe rest baseline (thigh-aware cloth & Force-swirl pass runs over full timeline below)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _refine_charge_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Drape the outer wool robe cleanly over both wide-stance thighs with Force-swirl flutter.

    Uses clean X @ Z local rotation order (zero Y-twist) matching the rig's canonical skirt
    skinning so there is zero hip-seam pinching and zero beige trouser penetration over the
    deeply bent forward left thigh and anchored rear right leg.
    """
    n = len(frames)
    if n < 2:
        return

    targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        ph = 2.0 * math.pi * (i / float(n - 1))
        # Telekinetic backwash & temple air swirl rippling the lower cloak hems
        swirl_r = (
            3.6 * math.sin(ph - 1.05)
            + 1.35 * math.sin(2.0 * ph - 0.45)
            + 0.60 * math.cos(3.0 * ph + 0.25)
        )
        swirl_l = (
            3.2 * math.sin(ph - 0.72)
            + 1.20 * math.cos(2.0 * ph - 0.20)
            + 0.50 * math.sin(3.0 * ph + 0.45)
        )

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh directions in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Hip-to-ankle chord vectors in Hips local (captures rear-extended boots cleanly)
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.92)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.92)))
        l_back_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        # Front panels: generous forward pitch with restrained lateral roll so RobeFrontL
        # drapes seamlessly over the outer left thigh & knee with zero trouser/tunic clipping.
        fl_pitch = clamp(-(l_fwd_deg + 10.0) + 0.50 * swirl_l, -64.0, -48.0)
        fl_roll = clamp(-(l_out_deg * 0.45 + 6.0) - 0.35 * swirl_l, -14.0, -5.0)

        fr_pitch = clamp(-(r_fwd_deg + 11.0) + 0.55 * swirl_r, -38.0, -6.0)
        fr_roll = clamp((r_out_deg + 9.0) + 0.45 * swirl_r, 8.0, 32.0)

        # Rear panels: continuous left hip drape + generous clearance behind rear right boot
        bl_pitch = clamp(max(l_back_deg + 5.0, 4.0) - l_fwd_deg * 0.22 + 0.95 * swirl_l, -10.0, 30.0)
        bl_roll = clamp(-(l_out_deg + 8.0) - 0.65 * swirl_l, -32.0, -10.0)

        br_pitch = clamp(r_back_deg + 14.0 + 1.05 * swirl_r, 12.0, 44.0)
        br_roll = clamp((r_out_deg + 10.0) + 0.65 * swirl_r, 10.0, 34.0)

        targets["RobeFrontL"].append((fl_pitch, fl_roll))
        targets["RobeFrontR"].append((fr_pitch, fr_roll))
        targets["RobeBackL"].append((bl_pitch, bl_roll))
        targets["RobeBackR"].append((br_pitch, br_roll))

    # Periodic damped cloth follow-through (3 warmup cycles -> exact loop continuity)
    alpha = 0.24
    for rb in ROBE_BONES:
        src = targets[rb]
        cur_p, cur_r = src[0]
        for _ in range(3):
            for p, r in src[:-1]:
                cur_p = lerp(cur_p, p, alpha)
                cur_r = lerp(cur_r, r, alpha)
        smoothed: List[Tuple[float, float]] = []
        for p, r in src:
            cur_p = lerp(cur_p, p, alpha)
            cur_r = lerp(cur_r, r, alpha)
            smoothed.append((cur_p, cur_r))
        smoothed[-1] = smoothed[0]

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ang_p), 3, "X") @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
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
    """Build 60 FPS looping jedi_force_push_charge animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_charge_frame(rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)))
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_charge_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Run core robe pass then apply deep-stance thigh clearance & telekinetic Force flutter
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, wind_back=3.0)
    _refine_charge_robe_clearance(rig, frames)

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
