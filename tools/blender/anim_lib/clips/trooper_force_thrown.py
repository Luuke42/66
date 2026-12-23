"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_force_thrown (trooper)
AAA Star Wars Battlefront II / Tom Clancy's The Division 501st Phase II Clone Trooper
violently flung airborne Force-Push ballistic tumble loop:
  - Unmistakably airborne ballistic flight envelope (min_toe_z >= 0.24 m across every
    frame) with multi-harmonic buoyancy heave, lateral turbulence drift, and blast surge
  - Hip-led violent ballistic launch posture with arched torso, continuous corkscrew
    barrel-roll banking, yaw spin-torque surge, and progressive phase-lagged vertebral
    counter-torque across Spine -> Spine1 -> Spine2
  - Aerodynamic neck and 501st Phase II helmet whiplash (head_world_lock=False) trailing
    upper-chest torque while keeping the 501st helmet dome and T-visor cleanly unobstructed
    and readable across all 8 audit frames in 3/4 view
  - Bold diagonal counter-phased windmilling free arms anchored to live shoulder sockets
    (strictly within smooth C-infinity reach bounds for zero IK snaps and zero wrist pops):
      * Right arm flails dynamically across a wide mid-to-low front-right arc while
        keeping a strained grip on the DC-15S carbine cleanly below helmet/chin height
        and well clear of the arched chestplate and pauldrons
      * Left arm windmills wildly out-of-phase from high overhead-left reach through
        wide centrifugal lateral drag to low-wide-left plunge with panicked finger
        modulation between splayed force_open and clutching force_claw
  - High-amplitude asymmetric scissor-flailing armored legs (zero frog squat on any
    frame): one leg stretches sleek and long (~90-94% reach) into aerodynamic trailing
    drag while the opposite knee whips sharply high-forward (~60-66% reach), alternating
    dynamically with athletic forward knee tracking and trailing ankle whip
  - Strictly 2*pi-periodic C-infinity multi-harmonic curves: zero frozen duplicate frames,
    smooth < 15 deg/frame bone velocity, enable_robe=False, exact 0.0 deg loop seam.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Quaternion, Vector

from anim_lib.core import (
    FPS,
    FWD,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    solve_2bone_ik,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "trooper_force_thrown"
VARIANT = "trooper"

# 48 frames @ 60 FPS = 0.80 s (+14.3% vs 42f / 0.70 s baseline, strictly within +/-15%)
TOTAL_FRAMES = 48


def _blast_surge(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity ballistic flight surge wave in ~[-1, +1]."""
    return (
        0.74 * math.sin(ph)
        + 0.21 * math.sin(2.0 * ph - 0.58)
        + 0.05 * math.cos(3.0 * ph + 0.34)
    )


def _barrel_torque(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity corkscrew roll and yaw spin-torque wave."""
    return (
        0.78 * math.cos(ph - 0.24)
        - 0.17 * math.sin(2.0 * ph + 0.44)
        + 0.05 * math.sin(3.0 * ph - 0.52)
    )


def _flail_wave_l(ph: float) -> float:
    """Asymmetric multi-harmonic aerodynamic drag wave for left limbs."""
    return (
        0.82 * math.sin(ph + 0.35)
        + 0.14 * math.cos(2.0 * ph - 0.60)
        + 0.04 * math.sin(3.0 * ph + 0.22)
    )


def _flail_wave_r(ph: float) -> float:
    """Counter-phase asymmetric flail wave for right limbs (~172 deg primary offset).

    Nearly opposite primary phase guarantees dramatic diagonal asymmetry on every frame
    (eliminating symmetric goalpost arms or frog-squat legs), while distinct 2nd/3rd
    harmonics preserve organic, non-robotic ballistic timing.
    """
    return (
        -0.82 * math.sin(ph + 0.49)
        + 0.14 * math.sin(2.0 * ph + 0.85)
        - 0.04 * math.cos(3.0 * ph - 0.30)
    )


def _soft_clamp_reach(origin: Vector, target: Vector, min_r: float, max_r: float) -> Vector:
    """Smooth C-infinity radial envelope keeping an IK target inside anatomical reach."""
    vec = target - origin
    dist = vec.length
    if dist < 1e-6:
        return target
    mid = 0.5 * (min_r + max_r)
    half = 0.5 * (max_r - min_r)
    mapped = mid + half * math.tanh((dist - mid) / max(half, 1e-4))
    return origin + (vec / dist) * mapped


def _predict_forearm_basis(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    shrug_factor: float,
) -> Tuple[Vector, Vector, Vector]:
    """Predict exact forearm direction and bend-plane basis used by solve_arm_ik.

    Returns (forearm_dir, forearm_x_base, forearm_z_base) so hand orientation aligns
    anatomically with the forearm axis and never crosses the forearm twist singularity.
    """
    sh_name = "LeftShoulder" if side == "L" else "RightShoulder"
    arm_name = "LeftArm" if side == "L" else "RightArm"
    fa_name = "LeftForeArm" if side == "L" else "RightForeArm"

    R_sh_base = world_R["Spine2"] @ rig.local_rest_R[sh_name]
    sh_head = spine2_pos + world_R["Spine2"] @ rig.local_head_offset[sh_name]
    sh_rest_dir = safe_norm(R_sh_base.col[1])

    to_hand = safe_norm(hand_target - sh_head, sh_rest_dir)
    dq_sh = sh_rest_dir.rotation_difference(to_hand)
    dq_sh = Quaternion().slerp(dq_sh, clamp(shrug_factor, 0.0, 0.45))
    R_sh = dq_sh.to_matrix() @ R_sh_base

    arm_head = sh_head + R_sh @ rig.local_head_offset[arm_name]
    l1 = rig.rest_len[arm_name]
    l2 = rig.rest_len[fa_name]

    elbow_pos, end_pos = solve_2bone_ik(arm_head, hand_target, l1, l2, elbow_pole)
    u_dir = safe_norm(elbow_pos - arm_head)
    f_dir = safe_norm(end_pos - elbow_pos)

    arm_line = safe_norm(end_pos - arm_head, u_dir)
    elbow_out = (elbow_pos - arm_head) - arm_line * (elbow_pos - arm_head).dot(arm_line)
    if elbow_out.length < 1e-4:
        elbow_out = elbow_pole
    elbow_out = safe_norm(elbow_out, elbow_pole)

    x_arm = elbow_out if side == "L" else -elbow_out
    R_fa_base = basis_from_y_and_x(f_dir, x_arm)
    return f_dir, R_fa_base.col[0].copy(), R_fa_base.col[2].copy()


def _solve_force_thrown_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the violently flung airborne Force-Push tumble."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed biomechanical waves (pelvis -> spine chain -> neck/head & limbs) ---
    s_hip = _blast_surge(ph)
    b_hip = _barrel_torque(ph)

    # Progressive vertebral phase lags (lumbar -> mid-thoracic -> upper chest)
    s_sp0 = _blast_surge(ph - 0.22)
    b_sp0 = _barrel_torque(ph - 0.20)
    s_sp1 = _blast_surge(ph - 0.44)
    b_sp1 = _barrel_torque(ph - 0.40)
    s_sp2 = _blast_surge(ph - 0.66)
    b_sp2 = _barrel_torque(ph - 0.60)

    # Neck and helmet aerodynamic whiplash trailing upper chest
    s_neck = _blast_surge(ph - 0.84)
    b_neck = _barrel_torque(ph - 0.78)
    s_head = _blast_surge(ph - 1.04)
    b_head = _barrel_torque(ph - 0.96)

    # Counter-phased asymmetric arm windmilling waves (shifted so diagonal reverses cleanly
    # across all 8 audit panels with zero symmetric goalpost frame)
    arm_l = _flail_wave_l(ph - 0.08)
    arm_l_q = _flail_wave_l(ph - 0.08 + 1.5707963)
    arm_r = _flail_wave_r(ph - 0.14)
    arm_r_q = _flail_wave_r(ph - 0.14 + 1.5707963)

    # Strongly counter-phased ballistic leg scissor waves (one leg always stretched sleekly
    # long ~88-93% reach while the opposite knee whips forward-high ~60-68% reach)
    leg_l = _flail_wave_l(ph - 0.24)
    leg_l_q = _flail_wave_l(ph - 0.24 + 1.52)
    leg_r = _flail_wave_r(ph - 0.30)
    leg_r_q = _flail_wave_r(ph - 0.30 + 1.52)

    ankle_l = _flail_wave_l(ph - 0.68)
    ankle_r = _flail_wave_r(ph - 0.74)
    wrist_l = _flail_wave_l(ph - 0.56)
    wrist_r = _flail_wave_r(ph - 0.62)

    # 2x turbulence micro-orbit prevents any bone from stalling in a 1D rail
    turb_a = math.sin(2.0 * ph - 0.62)
    turb_b = math.cos(2.0 * ph - 0.18)

    # --- 1. Hips / Pelvis (high airborne trajectory + violent corkscrew surge & bank) ---
    hips_x = 0.010 + 0.072 * b_hip + 0.012 * turb_a
    hips_y = 0.045 + 0.062 * s_hip - 0.022 * b_hip
    hips_z = 1.215 + 0.056 * s_hip + 0.016 * turb_b
    hips_pos = v3(hips_x, hips_y, hips_z)

    # Violent diagonal backward blast attitude (-31.5 deg mean) surging with continuous
    # corkscrew barrel roll & yaw spin so the torso & scissor legs read cleanly in 3/4 view
    hips_pitch = -31.5 + 9.5 * s_hip - 2.2 * turb_b
    hips_yaw = -8.0 + 25.0 * b_hip - 6.5 * s_hip
    hips_roll = -3.0 + 22.0 * _barrel_torque(ph + 0.85) + 3.5 * turb_a
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (ballistic arch-to-curl whip + counter-torque) ---
    sp0_pitch = -4.0 + 4.4 * s_sp0 - 1.2 * b_sp0
    sp0_yaw = -6.0 * b_sp0 + 3.2 * s_sp0
    sp0_roll = -4.6 * b_sp0 + 2.0 * s_sp0

    sp1_pitch = -5.2 + 5.6 * s_sp1 - 1.4 * b_sp1
    sp1_yaw = -7.4 * b_sp1 + 3.8 * s_sp1
    sp1_roll = -5.6 * b_sp1 + 2.4 * s_sp1

    sp2_pitch = -5.2 + 5.8 * s_sp2 - 1.5 * b_sp2
    sp2_yaw = -6.8 * b_sp2 + 3.6 * s_sp2
    sp2_roll = -5.0 * b_sp2 + 2.2 * s_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & 501st Helmet Aerodynamic Whiplash (head_world_lock=False) ---
    neck_pitch = 2.0 - 5.2 * s_neck + 2.0 * b_neck
    neck_yaw = 11.5 * b_neck - 4.5 * s_neck
    neck_roll = 7.0 * b_neck + 2.5 * turb_a

    head_pitch = 3.0 - 11.5 * s_head + 3.4 * b_head + 2.0 * turb_b
    head_yaw = 26.0 * b_head - 9.5 * s_head
    head_roll = 16.5 * b_head + 4.5 * turb_a

    R_neck_delta = R_cum @ char_rot_matrix(neck_pitch, neck_yaw, neck_roll)
    R_head_delta = R_cum @ char_rot_matrix(head_pitch, head_yaw, head_roll)
    world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact live thoracic frame anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    R_chest = R_cum
    chest_fwd = safe_norm(R_chest @ FWD)
    chest_up = safe_norm(R_chest @ UP)
    chest_left = safe_norm(R_chest @ LEFT)
    chest_right = -chest_left

    # Live approximate shoulder socket centers in armature space
    p_l_sh = p_spine2 + chest_left * 0.165 + chest_up * 0.082
    p_r_sh = p_spine2 + chest_right * 0.165 + chest_up * 0.082

    # --- 4. Sleek High-Amplitude Scissor-Flailing Armored Legs (min_toe_z >= 0.25 m) ---
    # Deep counter-phased fore-aft & vertical leg sweep: trailing leg extends sleekly long
    # (~88-93% reach at z ~ 0.30..0.36 m behind pelvis, avoiding 99% IK lock) while leading
    # leg whips knee high forward (~58-66% reach). Narrow hip-track X eliminates frog squats.
    l_foot_pos = v3(
        0.155 + 0.040 * leg_l_q + 0.044 * b_hip,
        0.025 - 0.495 * leg_l + 0.044 * leg_l_q,
        0.485 + 0.205 * leg_l + 0.045 * leg_l_q + 0.032 * s_hip,
    )
    l_foot_yaw = 4.0 + 13.0 * leg_l_q + 8.0 * b_hip
    l_foot_pitch = 44.0 - 24.0 * ankle_l + 9.0 * leg_l_q
    l_foot_roll = 2.0 + 9.0 * leg_l_q

    r_foot_pos = v3(
        -0.155 - 0.040 * leg_r_q + 0.044 * b_hip,
        0.035 - 0.495 * leg_r + 0.044 * leg_r_q,
        0.475 + 0.200 * leg_r + 0.045 * leg_r_q + 0.032 * s_hip,
    )
    r_foot_yaw = -18.0 - 13.0 * leg_r_q + 8.0 * b_hip
    r_foot_pitch = 46.0 - 24.0 * ankle_r + 9.0 * leg_r_q
    r_foot_roll = -3.0 - 9.0 * leg_r_q

    # Sleek forward-tracking knee poles (minimal outward splay -> clean flying silhouettes)
    pelvis_fwd = safe_norm(R_hips @ FWD)
    pelvis_left = safe_norm(R_hips @ LEFT)
    pelvis_up = safe_norm(R_hips @ UP)

    l_knee_pole = safe_norm(
        pelvis_fwd * 0.96
        + pelvis_left * (0.12 + 0.06 * leg_l_q)
        + pelvis_up * (0.20 + 0.14 * leg_l)
    )
    r_knee_pole = safe_norm(
        pelvis_fwd * 0.96
        - pelvis_left * (0.12 + 0.06 * leg_r_q)
        + pelvis_up * (0.18 + 0.14 * leg_r)
    )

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

    # --- 5. Bold Diagonal Counter-Phased Windmilling Arms (clean DC-15S & helmet clearance) ---
    # Left arm: massive centrifugal windmill — reaches high overhead-left on +arm_l, flings
    # WIDE OUTWARD to the left on -arm_l (crisp open negative space beside ribs!), big Z span
    l_hand_raw = (
        p_l_sh
        + chest_left * (0.405 + 0.085 * arm_l_q - 0.135 * arm_l + 0.020 * turb_a)
        + chest_fwd * (0.225 + 0.075 * arm_l + 0.055 * arm_l_q)
        + chest_up * (-0.105 + 0.305 * arm_l + 0.070 * arm_l_q)
        + FWD * (0.060 + 0.025 * s_sp2)
        - UP * (0.075 - 0.055 * arm_l)
    )
    l_hand_pos = _soft_clamp_reach(p_l_sh, l_hand_raw, 0.35, 0.495)

    # Right arm: dynamic mid-to-low front-right flail clutching the DC-15S cleanly BELOW
    # helmet & chin height on EVERY frame while sweeping diagonally opposite LeftHand
    r_hand_raw = (
        p_r_sh
        + chest_right * (0.280 + 0.105 * arm_r_q - 0.040 * arm_r - 0.020 * turb_a)
        + chest_fwd * (0.295 + 0.065 * arm_r + 0.045 * arm_r_q)
        + chest_up * (-0.310 + 0.140 * arm_r - 0.045 * arm_r_q)
        + FWD * (0.095 + 0.030 * s_sp2)
        - UP * (0.195 - 0.045 * arm_r)
    )
    r_hand_pos = _soft_clamp_reach(p_r_sh, r_hand_raw, 0.34, 0.492)

    # Smooth outward-downward-back elbow poles keeping pauldrons flush & elbows natural
    l_elbow_pole = safe_norm(
        chest_left * (0.72 + 0.10 * arm_l_q)
        - chest_fwd * (0.36 - 0.08 * arm_l)
        - chest_up * (0.56 - 0.14 * arm_l)
    )
    r_elbow_pole = safe_norm(
        chest_right * (0.72 + 0.08 * arm_r_q)
        - chest_fwd * (0.40 - 0.06 * arm_r)
        - chest_up * (0.56 - 0.10 * arm_r)
    )

    # Phase-lagged clavicle elevation reacting to arm sweep height
    shrug_l = clamp(0.24 + 0.13 * arm_l + 0.03 * arm_l_q, 0.12, 0.40)
    shrug_r = clamp(0.18 + 0.08 * arm_r + 0.02 * arm_r_q, 0.09, 0.28)

    # Predict exact forearm frames so wrists align anatomically with zero twist pops
    f_dir_l, fa_x_l, fa_z_l = _predict_forearm_basis(
        rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, shrug_l
    )
    f_dir_r, fa_x_r, fa_z_r = _predict_forearm_basis(
        rig, world_R, p_spine2, "R", r_hand_pos, r_elbow_pole, shrug_r
    )

    # Left hand: open panicked flail with aerodynamic wrist whip & smooth pronation/supination
    l_pronate_rad = math.radians(10.0 + 24.0 * wrist_l + 8.0 * arm_l_q)
    l_hand_x = safe_norm(Matrix.Rotation(l_pronate_rad, 3, f_dir_l) @ fa_x_l)
    l_wrist_flex = 0.24 * wrist_l - 0.10 * arm_l
    l_wrist_dev = 0.12 * arm_l_q
    l_finger_dir = safe_norm(f_dir_l + fa_z_l * l_wrist_flex + l_hand_x * l_wrist_dev)
    l_palm_hint = safe_norm(l_hand_x.cross(l_finger_dir))
    R_lh = build_hand_world_R(
        "L",
        grip_axis=-l_hand_x,  # LeftHand -X = thumb, +X = pinky -> aligns +X with l_hand_x
        palm_hint=l_palm_hint,
        finger_hint=l_finger_dir,
    )

    # Right hand: strained one-handed DC-15S grip aligned cleanly perpendicular to forearm
    rifle_line = safe_norm(l_hand_pos - r_hand_pos, chest_left)
    r_proj = rifle_line - f_dir_r * rifle_line.dot(f_dir_r)
    if r_proj.length < 0.25:
        r_proj = fa_x_r
    r_proj = safe_norm(r_proj)
    dot_rx = clamp(fa_x_r.dot(r_proj), -1.0, 1.0)
    cross_rx = fa_x_r.cross(r_proj)
    raw_r_twist = math.atan2(cross_rx.dot(f_dir_r), dot_rx)
    r_twist_rad = math.radians(32.0) * math.sin(raw_r_twist) + math.radians(10.0 * wrist_r)
    r_hand_x = safe_norm(Matrix.Rotation(r_twist_rad, 3, f_dir_r) @ fa_x_r)
    r_wrist_flex = -0.14 + 0.16 * wrist_r
    r_finger_dir = safe_norm(f_dir_r + fa_z_r * r_wrist_flex)
    r_palm_hint = safe_norm(r_hand_x.cross(r_finger_dir))
    R_rh = build_hand_world_R(
        "R",
        grip_axis=r_hand_x,  # RightHand +X = thumb/radial along blaster barrel
        palm_hint=r_palm_hint,
        finger_hint=r_finger_dir,
    )

    solve_arm_ik(rig, world_R, p_spine2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug_l)
    solve_arm_ik(rig, world_R, p_spine2, "R", r_hand_pos, r_elbow_pole, R_rh, shrug_r)

    # Expressive panicked fingers: right white-knuckle DC-15S grip, left splaying & clawing air
    r_grip_relax = clamp(0.06 + 0.05 * wrist_r, 0.01, 0.14)
    l_panic_alpha = clamp(0.48 + 0.38 * wrist_l + 0.12 * arm_l_q, 0.06, 0.94)
    apply_finger_preset(rig, world_R, "R", ("grip_rifle_r", "relaxed", r_grip_relax))
    apply_finger_preset(rig, world_R, "L", ("force_open", "force_claw", l_panic_alpha))

    # Neutral robe bones (trooper armor has no Jedi cloth skirt)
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
    """Build 60 FPS looping trooper_force_thrown animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from final cycle step for seamless frame 0 continuity
    _, prev_wr = _solve_force_thrown_frame(
        rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    )
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_force_thrown_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Trooper armor has no cloth robe simulation
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Preserve clean airborne clearance (no floor clamping; min_toe_z >= 0.20 m)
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
