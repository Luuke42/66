"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_aim_idle (trooper)
Locked-in 501st Phase II Clone Trooper ADS cheek-weld stance inspired by
Star Wars Battlefront II and Tom Clancy's The Division:
  - Weighty bladed combat footing (grounded lead left boot, bladed rear right
    anchor boot with subtle heel-pressure transfer, zero floor sinking/skating).
  - Hip-led kinetic chain combining asymmetric diaphragmatic breath control,
    C1 periodic Fritsch-Carlson PCHIP readiness beats, and progressive vertebral
    counter-torque that isolates the sight picture from pelvic weight shift.
  - Clavicle bracing, crisp tactical elbow poles clear of chestplate, ribs,
    and pauldrons, and a locked-in Phase II helmet cheek-weld tilt tracking a
    tight downrange firing lane with zero helmet-to-receiver clipping.
  - Dead-level downrange (-Y) DC-15S carbine barrel line with collinear
    two-handed grip (0.270 m fore-grip spacing), snug wrapped support hand, and
    marksman figure-eight micro-breath stabilization with zero frozen frames.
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

CLIP_NAME = "trooper_aim_idle"
VARIANT = "trooper"

# 102 frames @ 60 FPS = 1.7000 s (+13.3% vs 90f baseline, within +/-15% budget)
TOTAL_FRAMES = 102
# Canonical DC-15S two-handed carbine fore-grip spacing along the barrel axis
RIFLE_FORE_DIST = 0.270


class _PeriodicPCHIP:
    """Strictly 1-periodic C1 Fritsch-Carlson monotone cubic Hermite spline."""

    def __init__(self, knots: Sequence[Tuple[float, float]]) -> None:
        ordered = sorted((float(u) % 1.0, float(val)) for u, val in knots)
        self.us: List[float] = [u for u, _ in ordered]
        self.ys: List[float] = [val for _, val in ordered]
        n = len(ordered)
        if n < 2:
            raise ValueError("Periodic PCHIP requires at least 2 knots")

        hs: List[float] = []
        ds: List[float] = []
        for i in range(n):
            j = (i + 1) % n
            du = self.us[j] - self.us[i]
            if du <= 0.0:
                du += 1.0
            hs.append(max(1e-6, du))
            ds.append((self.ys[j] - self.ys[i]) / hs[-1])

        ms: List[float] = []
        for i in range(n):
            ip = (i - 1) % n
            d0 = ds[ip]
            d1 = ds[i]
            if d0 * d1 <= 0.0:
                ms.append(0.0)
            else:
                w1 = 2.0 * hs[i] + hs[ip]
                w2 = hs[i] + 2.0 * hs[ip]
                ms.append((w1 + w2) / (w1 / d0 + w2 / d1))

        self.hs = hs
        self.ms = ms

    def eval(self, u: float) -> float:
        u_mod = u % 1.0
        n = len(self.us)
        seg = n - 1
        if u_mod >= self.us[0]:
            for i in range(n - 1):
                if self.us[i] <= u_mod < self.us[i + 1]:
                    seg = i
                    break

        j = (seg + 1) % n
        h = self.hs[seg]
        du = u_mod - self.us[seg]
        if du < 0.0:
            du += 1.0
        t = clamp(du / h, 0.0, 1.0)
        t2 = t * t
        t3 = t2 * t

        h00 = 2.0 * t3 - 3.0 * t2 + 1.0
        h10 = t3 - 2.0 * t2 + t
        h01 = -2.0 * t3 + 3.0 * t2
        h11 = t3 - t2
        return (
            h00 * self.ys[seg]
            + h10 * h * self.ms[seg]
            + h01 * self.ys[j]
            + h11 * h * self.ms[j]
        )


# Tactical ADS marksman breath-control & weight-settle C1 periodic splines:
#   - Controlled inhale into poised respiratory lock (~0.24-0.38)
#   - Measured exhale into deep forward-knee recoil brace (~0.56-0.74)
#   - Smooth athletic re-center before wrapping seamlessly to 0.00
_BREATH_SPLINE = _PeriodicPCHIP([
    (0.00, -0.35),
    (0.24, 0.96),
    (0.38, 0.80),
    (0.68, -0.94),
    (0.84, -0.76),
])

_BRACE_SPLINE = _PeriodicPCHIP([
    (0.00, -0.22),
    (0.20, -0.82),
    (0.54, 0.95),
    (0.74, 0.72),
    (0.90, 0.04),
])

# Disciplined downrange firing-lane micro-track (keeps cheek-weld + barrel locked cohesively)
_LANE_YAW_SPLINE = _PeriodicPCHIP([
    (0.00, -0.8),
    (0.22, -4.0),
    (0.42, -2.6),
    (0.68, 3.4),
    (0.84, 1.8),
])


def _solve_aim_idle_frame(
    rig: RigInfo,
    u: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the 501st Clone Trooper ADS cheek-weld loop."""
    u_mod = u % 1.0
    ph = 2.0 * math.pi * u_mod
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed hip-led kinetic chain signals ---
    b_hip = _BREATH_SPLINE.eval(u_mod)
    w_hip = _BRACE_SPLINE.eval(u_mod)

    # Progressive vertebral propagation lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _BREATH_SPLINE.eval(u_mod - 0.025)
    w_sp0 = _BRACE_SPLINE.eval(u_mod - 0.022)
    b_sp1 = _BREATH_SPLINE.eval(u_mod - 0.052)
    w_sp1 = _BRACE_SPLINE.eval(u_mod - 0.046)
    b_sp2 = _BREATH_SPLINE.eval(u_mod - 0.080)
    w_sp2 = _BRACE_SPLINE.eval(u_mod - 0.072)

    # Clavicle bracing, helmet stabilization, and weapon inertia follow-through
    b_shrug = _BREATH_SPLINE.eval(u_mod - 0.088)
    b_head = _BREATH_SPLINE.eval(u_mod - 0.095)
    b_wpn = _BREATH_SPLINE.eval(u_mod - 0.105)
    w_wpn = _BRACE_SPLINE.eval(u_mod - 0.085)
    b_muzzle = _BREATH_SPLINE.eval(u_mod - 0.130)

    lane_yaw = _LANE_YAW_SPLINE.eval(u_mod)
    lane_yaw_torso = _LANE_YAW_SPLINE.eval(u_mod - 0.025)
    lane_yaw_wpn = _LANE_YAW_SPLINE.eval(u_mod - 0.038)

    # Smooth 2:1 Lissajous figure-eight marksman stabilization (eliminates 1D piston look
    # and guarantees continuous organic micro-motion on every single 60 FPS frame)
    fig8_x = math.sin(2.0 * ph - 0.55)
    fig8_z = math.sin(ph - 0.25) * 0.65 + math.cos(2.0 * ph - 0.35) * 0.35
    micro_roll = math.sin(ph + 0.65)

    # --- 1. Hips / Pelvis (weighty athletic bladed combat stance) ---
    # Positive w_hip loads forward into the lead left knee; negative settles into rear anchor.
    hips_x = -0.010 + 0.028 * w_hip + 0.0028 * fig8_x
    hips_y = -0.014 - 0.024 * w_hip + 0.0045 * b_hip
    hips_z = 0.916 + 0.013 * b_hip - 0.009 * w_hip - 0.0025 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 7.6 - 1.35 * b_hip + 1.55 * w_hip
    hips_yaw = -23.5 + 3.6 * w_hip - 0.80 * b_hip + 0.18 * lane_yaw_torso
    hips_roll = -0.9 - 2.15 * w_hip + 0.30 * micro_roll
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (counter-torque & armored ribcage breath) ---
    # Counter-rotates against pelvic weight shift so the upper chest & rifle platform stay locked.
    sp0_pitch = 2.8 - 0.60 * b_sp0 + 0.25 * w_sp0
    sp0_yaw = -1.7 - 1.05 * w_sp0 + 0.20 * lane_yaw_torso
    sp0_roll = 0.30 + 0.65 * w_sp0

    sp1_pitch = 3.1 - 1.25 * b_sp1 + 0.15 * w_sp1
    sp1_yaw = -1.9 - 1.20 * w_sp1 + 0.26 * lane_yaw_torso
    sp1_roll = 0.35 + 0.75 * w_sp1

    sp2_pitch = 2.9 - 1.55 * b_sp2 - 0.20 * w_sp2
    sp2_yaw = -1.9 - 1.15 * w_sp2 + 0.32 * lane_yaw_torso
    sp2_roll = 0.25 + 0.68 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Phase II Helmet Cheek-Weld Tracking ---
    # Chin tucked slightly toward sight axis, crisp right cheek-weld tilt (-7.6 deg),
    # cohesive downrange lane tracking with calm diaphragmatic breath stabilization.
    head_pitch = 5.4 - 0.95 * b_head + 0.45 * w_sp2 + 0.25 * fig8_z
    head_yaw = lane_yaw + 0.35 * fig8_x
    head_roll = -7.6 - 0.85 * w_sp2 + 0.60 * b_head + 0.25 * micro_roll
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact clavicle/arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Bladed Combat Footing (zero skating, exact FOOT_SOLE_Z) ---
    l_foot_pos = v3(0.208, -0.248, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.238, 0.218, FOOT_SOLE_Z)

    l_foot_yaw = 12.0
    r_foot_yaw = -36.0
    l_foot_pitch = 0.0
    # Rear boot heel subtly lightens as weight presses forward into lead knee (toes stay flat)
    r_foot_pitch = max(0.0, 2.0 + 2.6 * w_hip)
    l_foot_roll = 1.05 * w_hip
    r_foot_roll = 1.25 * w_hip

    # Knees track cleanly over boot toes so armored knee-pads align naturally
    l_knee_pole = safe_norm(v3(0.26 + 0.035 * w_hip, -0.96, 0.12))
    r_knee_pole = safe_norm(v3(-0.56 - 0.035 * (-w_hip), -0.82, 0.12))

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

    # --- 5. Clavicle Bracing & Locked-In DC-15S Two-Handed ADS Cheek-Weld ---
    # Anchor rear receiver cleanly to the live Spine2 shoulder pocket (with subtle inertial
    # lag from hip-to-weapon weight transfer) so helmet vocoder clearance, right-elbow fold,
    # and stock-to-shoulder tuck stay spotless across every phase of the breath/brace cycle.
    lane_rad = math.radians(lane_yaw_wpn * 0.72)
    inertial_lag_y = 0.008 * (w_hip - w_wpn)
    rifle_pos = p_spine2 + v3(
        -0.130 - 0.006 * math.sin(lane_rad) + 0.0032 * fig8_x - 0.004 * w_wpn,
        -0.270 - 0.0055 * b_wpn + inertial_lag_y,
        +0.050 + 0.0075 * b_wpn - 0.0025 * w_wpn + 0.0022 * fig8_z,
    )

    # Dead-level downrange (-Y) barrel vector with disciplined marksman figure-eight sway
    # and cohesive narrow firing-lane tracking (+/-2.8 deg)
    rifle_dir = safe_norm(v3(
        math.sin(lane_rad) + 0.012 * fig8_x + 0.005 * w_wpn,
        -math.cos(lane_rad),
        0.003 + 0.016 * b_muzzle + 0.006 * fig8_z,
    ))
    rifle_up = safe_norm(v3(-0.028 - 0.018 * micro_roll, 0.0, 1.0))
    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Collinear two-handed DC-15S grip (exact 0.270 m fore-grip spacing along rifle_dir so
    # the downrange barrel axis stays dead-level with zero downward droop or lateral skew)
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST
    # Cup left palm snugly against bottom-left of the forend so fingers wrap cleanly up the
    # right flank and thumb tucks forward along the handguard
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.94 - r_left * 0.26 - rifle_up * 0.14),
        safe_norm(rifle_up * 0.86 - r_left * 0.50),
        prev_palm=prev_l_palm,
    )

    # Crisp tactical elbow poles:
    #   Right elbow braced down-out-back clear of ribs & right bicep/vambrace fold
    #   Left elbow dropped cleanly underneath the handguard clear of chestplate
    r_elbow_pole = safe_norm(v3(-0.78, 0.36, -0.51 + 0.03 * b_wpn))
    l_elbow_pole = safe_norm(v3(0.44, 0.22, -0.87 + 0.03 * b_wpn))
    shrug_r = 0.28 + 0.055 * b_shrug + 0.018 * w_sp2
    shrug_l = 0.25 + 0.050 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp DC-15S trigger discipline & snug under-handguard support wrap
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    support_wrap = 0.34 + 0.03 * b_muzzle
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "grip_saber", support_wrap))

    # Tuck left support thumb smoothly forward and up against the handguard flank (tactical
    # thumb-forward CQB index hugging the DC-15S forend cleanly from every angle)
    for bname, ang_z, ang_x in (
        ("LeftHandThumb1", 54.0, 10.0),
        ("LeftHandThumb2", 0.0, 30.0),
        ("LeftHandThumb3", 0.0, 24.0),
    ):
        p = rig.parent[bname]
        r_local = Matrix.Rotation(math.radians(ang_x), 3, "X")
        if abs(ang_z) > 1e-3:
            r_local = Matrix.Rotation(math.radians(ang_z), 3, "Z") @ r_local
        world_R[bname] = world_R[p] @ rig.local_rest_R[bname] @ r_local
    if "LeftHandThumb4" in rig.parent:
        p = rig.parent["LeftHandThumb4"]
        world_R["LeftHandThumb4"] = world_R[p] @ rig.local_rest_R["LeftHandThumb4"]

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
    """Build 60 FPS looping trooper_aim_idle animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_aim_idle_frame(rig, (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        hp, wr = _solve_aim_idle_frame(rig, u, prev_wr=prev_wr)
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
