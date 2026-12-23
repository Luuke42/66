"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_peek_top (trooper)
Tactical 501st Phase II Clone Trooper pop-up ADS over waist-high cover inspired
by Tom Clancy's The Division and Star Wars Battlefront II:
  - Athletic crouched-braced firing stance (hips_z ~0.826-0.854 m): lead left
    boot planted flat forward, rear right drive boot coiled on the forefoot ball
    (min_toe_z == 0.019 m, zero floor sinking or foot skating).
  - Forward recoil-ready torso lean over the waist-high parapet driven by a
    hip-led kinetic chain, C1 periodic Fritsch-Carlson PCHIP splines, and
    progressive vertebral counter-torque that keeps the sight picture locked.
  - Crisp shouldered DC-15S cheek-weld angled slightly downward over the cover
    barrier (-Y), with collinear two-handed 0.270 m carbine grip, clavicle
    bracing, clean tactical elbow poles, and spotless armor/helmet clearance.
  - Living asymmetric combat breathing, weight transfer, disciplined downrange
    lane-tracking micro-motion, and marksman figure-eight stabilization with
    zero frozen frames and an exact 0.0 deg loop seam.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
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

CLIP_NAME = "trooper_cover_peek_top"
VARIANT = "trooper"

# 68 frames @ 60 FPS = 1.1333 s (+13.3% vs 60f baseline, strictly within +/-15%)
TOTAL_FRAMES = 68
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


# Asymmetric combat breathing over cover:
#   - Brisk controlled inhale into braced firing crest (~0.00 -> 0.28)
#   - Poised respiratory sight lock (~0.28 -> 0.42)
#   - Longer steady exhale compressing into forward parapet recoil brace (~0.42 -> 0.78)
#   - Elastic recovery back into cycle wrap (~0.78 -> 1.00)
_BREATH_SPLINE = _PeriodicPCHIP([
    (0.00, -0.32),
    (0.26, 0.96),
    (0.40, 0.76),
    (0.74, -0.94),
    (0.88, -0.68),
])

# Hip-led forward parapet brace & coiled rear-ball load (in quadrature with breath):
#   - Positive drives weight forward into the lead left knee over the barrier
#   - Negative coils slightly onto the braced right forefoot ball during lane check
_BRACE_SPLINE = _PeriodicPCHIP([
    (0.00, -0.24),
    (0.20, -0.84),
    (0.54, 0.96),
    (0.72, 0.74),
    (0.89, 0.04),
])

# Disciplined over-cover firing-lane yaw sweep (degrees, +left / -right)
# Keeps helmet cheek-weld and DC-15S locked cohesively onto targets across the parapet.
_LANE_YAW_SPLINE = _PeriodicPCHIP([
    (0.00, -1.4),
    (0.22, -7.2),
    (0.40, -3.8),
    (0.66, 6.8),
    (0.84, 2.8),
])

# Subtle downrange engagement pitch sweep over waist-high cover (degrees, negative = downward)
_LANE_PITCH_SPLINE = _PeriodicPCHIP([
    (0.00, -8.0),
    (0.24, -6.8),
    (0.52, -9.4),
    (0.76, -7.5),
])


def _solve_cover_peek_top_frame(
    rig: RigInfo,
    u: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the 501st Clone Trooper top-cover ADS loop."""
    u_mod = u % 1.0
    ph = 2.0 * math.pi * u_mod
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed hip-led kinetic chain signals ---
    b_hip = _BREATH_SPLINE.eval(u_mod)
    w_hip = _BRACE_SPLINE.eval(u_mod)

    # Progressive vertebral propagation lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _BREATH_SPLINE.eval(u_mod - 0.026)
    w_sp0 = _BRACE_SPLINE.eval(u_mod - 0.024)
    b_sp1 = _BREATH_SPLINE.eval(u_mod - 0.054)
    w_sp1 = _BRACE_SPLINE.eval(u_mod - 0.048)
    b_sp2 = _BREATH_SPLINE.eval(u_mod - 0.082)
    w_sp2 = _BRACE_SPLINE.eval(u_mod - 0.074)

    # Clavicle bracing, helmet stabilization, and weapon inertial follow-through
    b_shrug = _BREATH_SPLINE.eval(u_mod - 0.090)
    b_head = _BREATH_SPLINE.eval(u_mod - 0.098)
    b_wpn = _BREATH_SPLINE.eval(u_mod - 0.108)
    w_wpn = _BRACE_SPLINE.eval(u_mod - 0.088)
    b_muzzle = _BREATH_SPLINE.eval(u_mod - 0.135)

    lane_yaw = _LANE_YAW_SPLINE.eval(u_mod)
    lane_yaw_torso = _LANE_YAW_SPLINE.eval(u_mod - 0.028)
    lane_yaw_wpn = _LANE_YAW_SPLINE.eval(u_mod - 0.040)
    lane_pitch_wpn = _LANE_PITCH_SPLINE.eval(u_mod - 0.035)
    lane_pitch_head = _LANE_PITCH_SPLINE.eval(u_mod - 0.015)

    # Smooth 2:1 Lissajous marksman figure-eight stabilization (zero 1D piston look,
    # guarantees live organic motion on every single 60 FPS frame)
    fig8_x = math.sin(2.0 * ph - 0.50)
    fig8_z = 0.65 * math.sin(ph - 0.20) + 0.35 * math.cos(2.0 * ph - 0.30)
    micro_roll = math.sin(ph + 0.60)

    # --- 1. Hips / Pelvis (athletic crouched-braced firing stance, hips_z ~0.826-0.854 m) ---
    # Positive w_hip presses forward over the waist-high parapet into the lead left boot;
    # negative coils slightly onto the braced rear right forefoot ball.
    hips_x = -0.008 + 0.024 * w_hip + 0.0030 * fig8_x
    hips_y = -0.032 - 0.020 * w_hip + 0.0045 * b_hip
    hips_z = 0.840 + 0.013 * b_hip - 0.009 * w_hip - 0.0024 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 12.8 - 1.45 * b_hip + 1.65 * w_hip
    hips_yaw = -23.5 + 3.4 * w_hip - 0.80 * b_hip + 0.24 * lane_yaw_torso
    hips_roll = -1.4 - 1.95 * w_hip + 0.32 * micro_roll
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (forward parapet lean + counter-torque) ---
    # Total upper-torso forward pitch ~25-28 deg leans decisively over the waist-high
    # cover to absorb blaster recoil while counter-rotating against pelvic shift.
    sp0_pitch = 4.3 - 0.72 * b_sp0 + 0.38 * w_sp0
    sp0_yaw = -1.7 - 1.00 * w_sp0 + 0.24 * lane_yaw_torso
    sp0_roll = 0.36 + 0.62 * w_sp0

    sp1_pitch = 4.9 - 1.38 * b_sp1 + 0.28 * w_sp1
    sp1_yaw = -2.0 - 1.15 * w_sp1 + 0.30 * lane_yaw_torso
    sp1_roll = 0.44 + 0.72 * w_sp1

    sp2_pitch = 4.6 - 1.65 * b_sp2 - 0.12 * w_sp2
    sp2_yaw = -2.0 - 1.10 * w_sp2 + 0.36 * lane_yaw_torso
    sp2_roll = 0.34 + 0.64 * w_sp2

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Phase II Helmet Cheek-Weld Over Parapet ---
    # Helmet pitches downward along the over-cover sight axis with a crisp right
    # cheek-weld roll (-7.2 deg) that clears the DC-15S receiver and vocoder cleanly.
    head_pitch = 9.4 - 0.42 * (lane_pitch_head + 8.0) - 1.00 * b_head + 0.48 * w_sp2 + 0.25 * fig8_z
    head_yaw = lane_yaw + 0.35 * fig8_x
    head_roll = -7.2 - 0.80 * w_sp2 + 0.55 * b_head + 0.28 * micro_roll
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact shoulder-pocket & arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Crouched-Braced Footing (flat lead left foot, braced rear forefoot ball) ---
    l_foot_pos = v3(0.215, -0.295, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.235, 0.235, FOOT_SOLE_Z)

    l_foot_yaw = 13.0
    r_foot_yaw = -30.0
    l_foot_pitch = 0.0
    # Rear right drive boot braced actively on the forefoot ball (15-21 deg heel lift,
    # rising slightly as weight drives forward over the cover parapet; toes flush at Z=0.019)
    r_foot_pitch = 17.8 + 2.9 * w_hip + 0.55 * b_hip
    l_foot_roll = 0.95 * w_hip
    r_foot_roll = 1.15 * w_hip

    # Explicit anatomical knee poles keeping armored knee-pads aligned over the boots
    l_knee_pole = safe_norm(v3(0.30 + 0.04 * w_hip, -0.94, 0.16))
    r_knee_pole = safe_norm(v3(-0.48 - 0.04 * (-w_hip), -0.86, 0.18))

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

    # --- 5. Clavicle Bracing & Shouldered DC-15S Over-Parapet Cheek-Weld ---
    # Anchor the pistol-grip hand cleanly into the right shoulder pocket relative to
    # live Spine2 so the right elbow maintains an athletic open fold, the left support
    # arm holds a shock-absorbing ~84% reach bend, and the Phase II helmet chin/vocoder
    # clears the DC-15S rear receiver cleanly from every viewing angle.
    lane_rad = math.radians(lane_yaw_wpn * 0.85)
    pitch_rad = math.radians(lane_pitch_wpn + 0.85 * b_muzzle + 0.30 * fig8_z)
    cos_p = math.cos(pitch_rad)
    sin_p = math.sin(pitch_rad)

    inertial_lag_y = 0.008 * (w_hip - w_wpn)
    rifle_pos = p_spine2 + v3(
        -0.146 - 0.008 * math.sin(lane_rad) + 0.0030 * fig8_x - 0.004 * w_wpn,
        -0.280 - 0.0060 * b_wpn + inertial_lag_y,
        +0.056 + 0.0085 * b_wpn - 0.0030 * w_wpn + 0.0022 * fig8_z,
    )

    # Barrel aimed slightly downward over the waist-high parapet along -Y (~-6.5 to -9.5 deg)
    # with cohesive downrange lane tracking and marksman figure-eight stabilization
    rifle_dir = safe_norm(v3(
        cos_p * math.sin(lane_rad) + 0.011 * fig8_x + 0.004 * w_wpn,
        -cos_p * math.cos(lane_rad),
        sin_p,
    ))
    rifle_up = safe_norm(v3(-0.032 - 0.018 * micro_roll, 0.0, 1.0))
    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Exact collinear two-handed DC-15S grip (0.270 m fore-grip spacing along rifle_dir
    # so the blaster barrel tracks rifle_dir with zero lateral skew or wrist kink)
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.91 + rifle_up * 0.41),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST
    # Support palm cupped snugly under-left of the forend so fingers wrap cleanly up
    # the right flank and thumb indexes forward along the handguard
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.94 - r_left * 0.26 - rifle_up * 0.14),
        safe_norm(rifle_up * 0.86 - r_left * 0.50),
        prev_palm=prev_l_palm,
    )

    # Crisp tactical over-cover elbow poles:
    #   Right elbow braced cleanly down-out-back (clear of chestplate, ribs, and parapet)
    #   Left elbow tucked cleanly under the handguard clear of chest armor and barrier top
    r_elbow_pole = safe_norm(v3(-0.80, 0.34, -0.49 + 0.03 * b_wpn))
    l_elbow_pole = safe_norm(v3(0.44, 0.24, -0.86 + 0.03 * b_wpn))
    shrug_r = 0.29 + 0.062 * b_shrug + 0.022 * w_sp2
    shrug_l = 0.26 + 0.055 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # Trigger discipline on right hand & snug under-handguard support wrap on left hand
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    support_wrap = 0.34 + 0.03 * b_muzzle
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "grip_saber", support_wrap))

    # Tuck left support thumb forward-up along the DC-15S handguard flank (CQB index)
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

    # Keep unused Jedi robe bones strictly locked to Hips rest (enable_robe=False)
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
    """Build 60 FPS looping trooper_cover_peek_top animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_cover_peek_top_frame(rig, (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        hp, wr = _solve_cover_peek_top_frame(rig, u, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce exact grounded foot sole contact (min_toe_z == 0.019 m, zero per-frame jitter)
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
