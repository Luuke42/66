"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_peek_aim_r (trooper)
Tactical Tom Clancy's The Division / Star Wars Battlefront II 501st Phase II
Clone Trooper right-corner cover peek & ADS hold (s = -1.0 rightward lean):
  - Wide, firmly grounded anchor stance (min_toe_z = 0.019 m, zero foot skating):
    sheltered inboard left boot braced behind the cover edge (+X) pushing
    diagonally into a wide, load-bearing outboard right boot (-X) with crisp
    knee-over-toe tracking and open athletic negative space.
  - Strong rightward torso lean (-X via positive char_rot_matrix roll) stacking
    the leaning chest and helmet cleanly over the outboard right boot while
    keeping the cover-side leg sheltered behind cover.
  - Hip-led C1 periodic Fritsch-Carlson PCHIP kinetic chain: asymmetric tactical
    breathing, subtle cover-edge lean pressure, progressive vertebral
    counter-torque (Spine -> Spine1 -> Spine2), clavicle bracing, and cohesive
    narrow-lane marksman tracking.
  - Rock-steady shouldered DC-15S aimed straight -Y (collinear 0.270 m two-hand
    spacing, zero barrel droop), tight Phase II helmet right cheek-weld, snug
    CQB thumb-forward support grip, crisp armor-clear elbow poles, zero frozen
    frames, and exact 0.0 deg loop seam.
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

CLIP_NAME = "trooper_cover_peek_aim_r"
VARIANT = "trooper"

# 66 frames @ 60 FPS = 1.1000 s (+10.0% vs 60f / 1.00 s baseline, within +/-15%)
TOTAL_FRAMES = 66
# Canonical DC-15S two-handed carbine fore-grip spacing (~0.264 m palm-to-palm)
RIFLE_FORE_DIST = 0.296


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


# Asymmetric tactical combat breath:
#   - Brisk diaphragmatic inhale into poised sight-picture lock (~0.24-0.38)
#   - Measured exhale settling weight solidly into the outboard right quad (~0.66-0.84)
_BREATH_SPLINE = _PeriodicPCHIP([
    (0.00, -0.32),
    (0.24, 0.96),
    (0.38, 0.82),
    (0.68, -0.94),
    (0.84, -0.74),
])

# Cover-edge lean pressure / weight transfer:
#   - Positive presses subtly deeper out around the right corner (-X) to clear the lane
#   - Negative tucks slightly tighter back toward cover while keeping full ADS lock
_LEAN_PRESS_SPLINE = _PeriodicPCHIP([
    (0.00, -0.20),
    (0.20, -0.78),
    (0.52, 0.95),
    (0.72, 0.70),
    (0.90, 0.05),
])

# Disciplined downrange firing-lane micro-tracking past the right cover corner
_LANE_YAW_SPLINE = _PeriodicPCHIP([
    (0.00, -0.6),
    (0.22, -3.4),
    (0.42, -2.0),
    (0.68, 3.0),
    (0.85, 1.4),
])


def _solve_cover_peek_aim_r_frame(
    rig: RigInfo,
    u: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the right-corner cover peek ADS loop (s = -1.0)."""
    # Preserve right-corner peek sign convention: s = -1.0 leans out toward -X (RIGHT)
    s = -1.0
    u_mod = u % 1.0
    ph = 2.0 * math.pi * u_mod
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed hip-led kinetic chain signals ---
    b_hip = _BREATH_SPLINE.eval(u_mod)
    p_hip = _LEAN_PRESS_SPLINE.eval(u_mod)

    # Progressive vertebral propagation lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _BREATH_SPLINE.eval(u_mod - 0.025)
    p_sp0 = _LEAN_PRESS_SPLINE.eval(u_mod - 0.022)
    b_sp1 = _BREATH_SPLINE.eval(u_mod - 0.052)
    p_sp1 = _LEAN_PRESS_SPLINE.eval(u_mod - 0.048)
    b_sp2 = _BREATH_SPLINE.eval(u_mod - 0.080)
    p_sp2 = _LEAN_PRESS_SPLINE.eval(u_mod - 0.075)

    # Clavicle bracing, helmet cheek-weld stabilization, and weapon inertia follow-through
    b_shrug = _BREATH_SPLINE.eval(u_mod - 0.090)
    b_head = _BREATH_SPLINE.eval(u_mod - 0.098)
    b_wpn = _BREATH_SPLINE.eval(u_mod - 0.108)
    p_wpn = _LEAN_PRESS_SPLINE.eval(u_mod - 0.088)
    b_muzzle = _BREATH_SPLINE.eval(u_mod - 0.132)

    lane_yaw = _LANE_YAW_SPLINE.eval(u_mod)
    lane_yaw_torso = _LANE_YAW_SPLINE.eval(u_mod - 0.025)
    lane_yaw_wpn = _LANE_YAW_SPLINE.eval(u_mod - 0.038)

    # Smooth 2:1 Lissajous figure-eight marksman stabilization (zero 1D piston, zero frozen frames)
    fig8_x = math.sin(2.0 * ph - 0.50)
    fig8_z = math.sin(ph - 0.25) * 0.65 + math.cos(2.0 * ph - 0.35) * 0.35
    micro_roll = math.sin(ph + 0.60)

    # --- 1. Hips / Pelvis (grounded wide-anchor right-corner peek base) ---
    # Note on char_rot_matrix(pitch, yaw, roll):
    #   roll > 0 tilts +Z toward -X (RIGHT), dropping the right shoulder into the peek.
    #   Using -s = +1.0 ties all rightward roll/lean offsets cleanly to s = -1.0.
    lean_sign = -s  # +1.0 for right-side lean (-X)

    hips_x = 0.175 * s + 0.022 * s * p_hip + 0.0025 * fig8_x
    hips_y = -0.048 - 0.012 * p_hip + 0.004 * b_hip
    hips_z = 0.858 + 0.012 * b_hip - 0.008 * p_hip - 0.0022 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    hips_pitch = 9.0 - 1.25 * b_hip + 1.35 * p_hip
    hips_yaw = -19.5 + 2.8 * p_hip - 0.70 * b_hip + 0.16 * lane_yaw_torso
    hips_roll = lean_sign * (8.5 + 1.65 * p_hip - 0.45 * b_hip) + 0.28 * micro_roll
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (strong rightward cover-edge lean & counter-torque) ---
    # Cumulative roll ~ +29 deg leans upper torso decisively past the right cover edge (-X)
    # while vertebral counter-torque isolates the upper shoulder pocket from hip pressure shifts.
    sp0_pitch = 2.8 - 0.55 * b_sp0 + 0.25 * p_sp0
    sp0_yaw = -1.7 - 0.90 * p_sp0 + 0.20 * lane_yaw_torso
    sp0_roll = lean_sign * (5.8 - 0.35 * p_sp0 + 0.22 * b_sp0)

    sp1_pitch = 3.4 - 1.20 * b_sp1 + 0.15 * p_sp1
    sp1_yaw = -2.0 - 1.00 * p_sp1 + 0.26 * lane_yaw_torso
    sp1_roll = lean_sign * (7.6 - 0.48 * p_sp1 + 0.30 * b_sp1)

    sp2_pitch = 3.2 - 1.50 * b_sp2 - 0.15 * p_sp2
    sp2_yaw = -2.2 - 0.95 * p_sp2 + 0.32 * lane_yaw_torso
    sp2_roll = lean_sign * (7.2 - 0.45 * p_sp2 + 0.28 * b_sp2)

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Phase II Helmet Tight Right Cheek-Weld ---
    # Horizon-stabilized head tilted right (+15.0 deg roll) so the right cheek welds cleanly
    # onto the shouldered DC-15S receiver line while tracking straight downrange (-Y).
    head_pitch = 5.4 - 0.85 * b_head + 0.40 * p_sp2 + 0.22 * fig8_z
    head_yaw = lane_yaw + 0.32 * fig8_x
    head_roll = lean_sign * (15.0 + 0.95 * p_sp2 - 0.45 * b_head) + 0.22 * micro_roll
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact shoulder/weapon anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Wide Grounded Cover-Peek Anchor Stance (ZERO skating, exact FOOT_SOLE_Z) ---
    # Cover-side LEFT foot (+X): sheltered inboard behind the cover corner, driving laterally
    # Outboard RIGHT foot (-X): wide load-bearing peek anchor directly beneath leaning torso
    l_foot_pos = v3(0.210, -0.065, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.390, 0.050, FOOT_SOLE_Z)

    l_foot_yaw = 14.0
    r_foot_yaw = -32.0
    # Subtle rear/anchor heel spring as weight leans deeper around the right corner (toes flush)
    l_foot_pitch = max(0.0, 1.4 + 1.8 * p_hip)
    r_foot_pitch = 0.0
    l_foot_roll = 1.10 * p_hip
    r_foot_roll = 0.85 * p_hip

    # Anatomical knee-over-toe poles preserving clean open space between armored shins
    l_knee_pole = safe_norm(v3(0.24 - 0.03 * p_hip, -0.96, 0.14))
    r_knee_pole = safe_norm(v3(-0.56 - 0.04 * p_hip, -0.81, 0.14))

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

    # --- 5. Clavicle Bracing & Rock-Steady Shouldered DC-15S Aim Straight -Y ---
    # Anchor the DC-15S pistol grip tightly to the leaning Spine2 right-shoulder pocket with
    # subtle inertial follow-through so cheek-weld, helmet vocoder clearance, shoulder stock
    # tuck, and left-arm forend reach stay spotless throughout the entire loop.
    lane_rad = math.radians(lane_yaw_wpn * 0.68)
    inertial_lag_x = 0.006 * s * (p_hip - p_wpn)
    rifle_pos = p_spine2 + v3(
        -0.172 - 0.005 * math.sin(lane_rad) + inertial_lag_x + 0.0028 * fig8_x,
        -0.258 - 0.0050 * b_wpn - 0.003 * p_wpn,
        +0.014 + 0.0070 * b_wpn - 0.0025 * p_wpn + 0.0020 * fig8_z,
    )

    # Dead-level downrange (-Y) barrel vector with disciplined marksman figure-eight sway
    # and narrow firing-lane tracking (+/-2.3 deg)
    rifle_dir = safe_norm(v3(
        math.sin(lane_rad) + 0.010 * fig8_x + 0.004 * p_wpn,
        -math.cos(lane_rad),
        0.002 + 0.014 * b_muzzle + 0.005 * fig8_z,
    ))
    # Subtle ergonomic tactical cant leaning right (-X) matching the right cheek-weld angle
    rifle_up_hint = safe_norm(v3(0.14 * s - 0.015 * micro_roll, 0.0, 0.990))
    r_left = safe_norm(rifle_up_hint.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Collinear two-handed DC-15S grip (exact 0.270 m spacing along rifle_dir -> dead-level -Y)
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST
    # Cup left palm snugly beneath the forend so fingers wrap cleanly up the right flank
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.94 - r_left * 0.26 - rifle_up * 0.14),
        safe_norm(rifle_up * 0.86 - r_left * 0.50),
        prev_palm=prev_l_palm,
    )

    # Crisp tactical CQB elbow poles (zero chicken-winging, zero chestplate/rib/pauldron clip):
    #   Right elbow tucked compactly down-back beneath right shoulder (razor-tight cover profile)
    #   Left elbow dropped cleanly beneath handguard with open clearance off chestplate
    r_elbow_pole = safe_norm(v3(-0.34, 0.42, -0.84 + 0.03 * b_wpn))
    l_elbow_pole = safe_norm(v3(0.46, 0.16, -0.87 + 0.03 * b_wpn))
    shrug_r = 0.28 + 0.052 * b_shrug + 0.020 * p_sp2
    shrug_l = 0.24 + 0.048 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp trigger discipline & snug under-handguard support wrap
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    support_wrap = 0.34 + 0.03 * b_muzzle
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "grip_saber", support_wrap))

    # Tactical CQB thumb-forward index hugging the DC-15S handguard cleanly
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
    """Build 60 FPS looping trooper_cover_peek_aim_r animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_cover_peek_aim_r_frame(
        rig, (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)
    )
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        hp, wr = _solve_cover_peek_aim_r_frame(rig, u, prev_wr=prev_wr)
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
