"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_idle_r (trooper)
Tactical Tom Clancy's The Division / Star Wars Battlefront II 501st Clone Trooper
low-cover pressed idle facing the RIGHT cover edge (-X):
  - Wide, grounded athletic low-cover crouch keeping helmet tucked tightly below waist-high
    cover lip: lead right boot planted 100% flat toward the right edge with vertical
    load-bearing shin, rear left boot braced solidly wide-behind with grounded heavy sole,
    aligned knee-over-toe tracking, steep downward shins on both legs, and crisp open
    negative space between thighs/shins
  - Hip-led weight transfer with progressive lumbar-to-thoracic vertebral phase lag and
    counter-torque across Spine -> Spine1 -> Spine2
  - Asymmetric combat breathing with clavicle bracing and clean pauldron clearance
  - Disciplined cover-edge helmet check & tuck cycle with horizon-stabilized neck tracking
  - Two-handed DC-15S carbine low-cover cradle (rifle_fore_dist = 0.27 m, grip_rifle_r/l)
    safely clear of chestplate, helmet, pauldrons, and knees with body-aligned elbow poles
  - Grounded foot soles (min_toe_z = 0.019 m), zero foot skating, zero frozen frames,
    and exact 0.0 deg loop seam.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    DOWN,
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

CLIP_NAME = "trooper_cover_low_idle_r"
VARIANT = "trooper"

# 96 frames @ 60 FPS = 1.60 s (+6.7% vs 90f / 1.50 s baseline: tense combat breath tempo)
TOTAL_FRAMES = 96
RIFLE_FORE_DIST = 0.270


def _combat_breath(ph: float) -> float:
    """Strictly 2*pi-periodic C-infinity asymmetric combat breathing wave in ~[-1, +1].

    Controlled tactical inhale (~42% of cycle), poised readiness crest, grounded exhale (~58%).
    """
    return (
        -0.84 * math.cos(ph)
        + 0.21 * math.sin(2.0 * ph - 0.18)
        - 0.05 * math.cos(3.0 * ph + 0.10)
    )


def _weight_shift(ph: float) -> float:
    """Strictly 2*pi-periodic coiled weight transfer toward/away from the right cover edge."""
    return 0.86 * math.sin(ph - 0.42) + 0.14 * math.sin(2.0 * ph + 0.35)


def _edge_scan(ph: float) -> float:
    """Strictly 2*pi-periodic cover-edge threat check pulse (check right corner -> tuck low)."""
    return (
        0.74 * math.sin(ph - 0.50)
        - 0.24 * math.cos(2.0 * ph - 0.80)
        + 0.07 * math.sin(3.0 * ph + 0.18)
    )


def _solve_cover_low_r_frame(
    rig: RigInfo,
    ph: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the pressed right-edge low-cover tactical stance."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed biomechanical kinetic waves (hip -> spine -> chest -> arms -> rifle) ---
    b_hip = _combat_breath(ph)
    w_hip = _weight_shift(ph)

    b_sp0 = _combat_breath(ph - 0.18)
    w_sp0 = _weight_shift(ph - 0.16)
    b_sp1 = _combat_breath(ph - 0.36)
    w_sp1 = _weight_shift(ph - 0.32)
    b_sp2 = _combat_breath(ph - 0.54)
    w_sp2 = _weight_shift(ph - 0.48)

    b_shrug = _combat_breath(ph - 0.62)
    b_hand = _combat_breath(ph - 0.74)
    w_hand = _weight_shift(ph - 0.68)
    b_muzzle = _combat_breath(ph - 0.90)
    w_muzzle = _weight_shift(ph - 0.86)

    scan_head = _edge_scan(ph - 0.20)
    b_head = _combat_breath(ph - 0.64)

    # Subtle 2x micro-figure-eight so no bone stalls in a 1D piston
    micro_a = math.sin(2.0 * ph - 0.90)
    micro_b = math.cos(2.0 * ph - 0.45)

    # --- 1. Hips / Pelvis (tightly compressed low-cover base facing RIGHT edge -X) ---
    # Positive w_hip loads forward-right toward right corner (-X); negative settles back (+X)
    hips_x = -0.014 - 0.032 * w_hip + 0.004 * micro_a
    hips_y = 0.118 - 0.014 * w_hip + 0.008 * b_hip
    hips_z = 0.606 + 0.020 * b_hip - 0.008 * w_hip - 0.004 * micro_b
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 23.0 - 2.0 * b_hip + 1.8 * w_hip
    hips_yaw = -64.0 - 3.8 * w_hip + 1.3 * b_hip
    hips_roll = 4.6 + 1.8 * w_hip - 0.7 * b_hip
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (diaphragmatic rib expansion + counter-torque) ---
    # Smooth ~42.5 deg S-curve forward crouch keeping helmet low behind cover without chest crunch
    sp0_pitch = 6.3 - 0.95 * b_sp0 + 0.45 * w_sp0
    sp0_yaw = -2.4 + 1.05 * w_sp0 - 0.30 * b_sp0
    sp0_roll = 1.1 - 0.52 * w_sp0

    sp1_pitch = 7.1 - 1.85 * b_sp1 + 0.30 * w_sp1
    sp1_yaw = -3.0 + 1.25 * w_sp1 - 0.40 * b_sp1
    sp1_roll = 1.3 - 0.62 * w_sp1

    sp2_pitch = 6.5 - 2.25 * b_sp2 - 0.20 * w_sp2
    sp2_yaw = -2.8 + 1.15 * w_sp2 - 0.45 * b_sp2
    sp2_roll = 1.0 - 0.52 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Tracked Cover-Edge Helmet Check ---
    # Disciplined right-corner visual check on inhale crest, tucking visor down behind cover on exhale
    head_pitch = 2.6 - 5.0 * scan_head - 1.4 * b_head + 0.5 * micro_b
    head_yaw = -75.0 - 11.8 * scan_head - 2.2 * w_sp2
    head_roll = 0.8 + 3.4 * scan_head - 1.0 * b_head
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact armored shoulder/weapon anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Wide Grounded Division Low-Cover Lunge Legs (ZERO skating, heroic silhouette) ---
    # Lead RIGHT foot: wide forward-right toward cover edge, 100% flat boot, vertical shin column
    r_foot_pos = v3(-0.36, -0.05, FOOT_SOLE_Z)
    r_foot_yaw = -68.0
    r_foot_pitch = 0.0
    r_foot_roll = -0.9 * w_hip

    # Rear LEFT foot: planted solidly wide-behind with heavy grounded boot (0..5 deg subtle
    # weight-shift heel spring), knee-over-toe aligned (-30 deg), steep downward shin slope
    l_foot_pos = v3(0.20, 0.00, FOOT_SOLE_Z)
    l_foot_yaw = -30.0
    l_foot_pitch = clamp(2.2 + 2.4 * w_hip - 0.8 * b_hip, 0.0, 5.5)
    l_foot_roll = 0.7 * w_hip

    # Anatomical knee-over-toe poles creating a crisp open triangle between both armored legs
    r_knee_pole = safe_norm(v3(-0.90 - 0.03 * w_hip, -0.41, 0.16 + 0.03 * b_hip))
    l_knee_pole = safe_norm(v3(-0.34 - 0.04 * w_hip, -0.92, 0.26 + 0.04 * b_hip))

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

    # --- 5. Live Body-Aligned Frame & Two-Handed DC-15S Carbine Cradle ---
    chest_yaw_rad = math.radians(hips_yaw + sp0_yaw + sp1_yaw + sp2_yaw)
    body_fwd = safe_norm(v3(math.sin(chest_yaw_rad), -math.cos(chest_yaw_rad), 0.0))
    body_left = safe_norm(v3(math.cos(chest_yaw_rad), math.sin(chest_yaw_rad), 0.0))
    body_right = -body_left
    body_back = -body_fwd

    # Anchor RightHand (DC-15S pistol grip) cleanly clear of chestplate, helmet, and knees
    rifle_pos = (
        p_spine2
        + body_fwd * (0.222 + 0.022 * w_hand + 0.005 * micro_a)
        + body_right * (0.038 - 0.012 * w_hand)
        + UP * (-0.044 + 0.024 * b_hand + 0.010 * scan_head + 0.004 * micro_b)
    )

    # Compact low-cover ready carbine angle pointing toward right cover edge, subtly lifting
    # muzzle on corner check while staying strictly below helmet & low-cover lip
    rifle_dir = safe_norm(
        body_fwd * 0.93
        + body_left * (0.31 - 0.042 * w_muzzle + 0.018 * micro_a)
        + UP * (0.012 + 0.068 * b_muzzle + 0.055 * scan_head + 0.014 * micro_b)
    )

    # Subtle tactical carbine cant into the cover-pressed stance
    rifle_up_hint = safe_norm(
        UP * 0.96 + body_left * (0.16 + 0.04 * w_muzzle)
    )
    r_left = safe_norm(rifle_up_hint.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Exact rifle_2h hand orientation & forend alignment (zero hand separation, zero wrist flips)
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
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

    # Body-aligned elbow poles: right elbow packed tight beside right ribs, left elbow tucked
    # cleanly beneath DC-15S forend for crisp silhouette and zero armor clipping
    r_elbow_pole = safe_norm(
        body_right * 0.56
        + body_back * 0.42
        + DOWN * (0.71 - 0.06 * b_hand)
    )
    l_elbow_pole = safe_norm(
        body_left * 0.30
        + body_back * 0.28
        + DOWN * (0.91 - 0.05 * b_hand)
    )
    shrug = 0.20 + 0.052 * b_shrug + 0.018 * scan_head

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug)

    # Crisp tactical rifle grip with subtle organic tension modulation
    grip_relax = 0.015 * (1.0 - b_muzzle)
    apply_finger_preset(rig, world_R, "R", ("grip_rifle_r", "relaxed", grip_relax))
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "relaxed", grip_relax))

    # Neutral robe bones (trooper armor has no Jedi robes)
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
    """Build 60 FPS looping trooper_cover_low_idle_r animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from final cycle step so frame 0 palm continuity matches frame N
    _, prev_wr = _solve_cover_low_r_frame(
        rig, 2.0 * math.pi * ((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    )
    for fr in range(TOTAL_FRAMES + 1):
        ph = 2.0 * math.pi * (fr / float(TOTAL_FRAMES))
        hp, wr = _solve_cover_low_r_frame(rig, ph, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Trooper armor has no cloth robe simulation
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce exact grounded foot contact (min_toe_z == 0.019 m, zero floor penetration)
    ground_clip_feet(rig, frames, mode="cycle_shift")

    # Guarantee exact 0.0 deg loop seam (eliminating float32 1-ULP dot drift)
    _ensure_exact_float32_loop_seam(rig, frames)

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
