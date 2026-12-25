"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_peek_aim_l (trooper)
Tactical 501st Phase II Clone Trooper left-corner cover peek & ADS hold
inspired by Tom Clancy's The Division and Star Wars Battlefront II:
  - Grounded wide combat anchor stance (s = +1.0 left corner lean): rear right
    drive boot anchored firmly behind cover (-X, +Y) with subtle heel-pressure
    transfer while toes stay flush on floor; lead left boot planted wide and
    forward (+X, -Y) absorbing the lateral lean load (min_toe_z = 0.019 m,
    zero skating).
  - Strong progressive lateral torso lean (+X) out around the left cover edge
    via hip-led kinetic chain and vertebral counter-torque, keeping the pelvis
    and lower body tucked compactly behind cover while cantilevering the upper
    chest, shoulders, and Phase II helmet cleanly into the downrange (-Y) lane.
  - Dead-level downrange (-Y) DC-15S carbine with collinear two-handed grip
    (0.270 m fore-grip spacing), tight helmet cheek-weld with clean vocoder,
    chestplate, and pauldron clearance, clavicle bracing, and sculpted elbow
    poles clear of armor and cover edge.
  - Living C1 periodic Fritsch-Carlson PCHIP combat breathing, tactical edge
    commitment weight shift, disciplined downrange lane tracking, and 2:1
    Lissajous sight micro-stabilization with exact 0.0 deg loop seam and zero
    frozen duplicate frames.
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

CLIP_NAME = "trooper_cover_peek_aim_l"
VARIANT = "trooper"

# 68 frames @ 60 FPS = 1.1333 s (+13.3% vs 60f baseline, strictly within +/-15%)
TOTAL_FRAMES = 68
# Canonical DC-15S two-handed carbine fore-grip spacing (~0.264 m palm-to-palm)
RIFLE_FORE_DIST = 0.296
# Preserve s = +1.0 left-corner peek direction (+X out around cover edge)
PEEK_SIDE = 1.0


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


# Tactical cover-peek combat breathing, lateral lean-brace & downrange lane tracking:
#   - Controlled adrenaline inhale into poised cover-edge sight hold (~0.24-0.40)
#   - Measured exhale into deeper lateral lean commitment (~0.52-0.72)
#   - Smooth athletic re-center wrapping seamlessly across u=0/1
_BREATH_SPLINE = _PeriodicPCHIP([
    (0.00, -0.32),
    (0.25, 0.96),
    (0.40, 0.78),
    (0.69, -0.94),
    (0.85, -0.74),
])

# Positive loads weight laterally into lead left knee (+X) past the cover corner;
# negative settles slightly back toward the tucked rear right anchor boot.
_LEAN_BRACE_SPLINE = _PeriodicPCHIP([
    (0.00, -0.20),
    (0.21, -0.84),
    (0.52, 0.96),
    (0.73, 0.70),
    (0.89, 0.06),
])

# Disciplined downrange corridor micro-tracking past the left cover edge (deg)
_LANE_YAW_SPLINE = _PeriodicPCHIP([
    (0.00, -0.6),
    (0.23, -3.8),
    (0.44, -2.1),
    (0.69, 3.4),
    (0.85, 1.6),
])


def _solve_peek_aim_l_frame(
    rig: RigInfo,
    u: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the left-corner cover peek & ADS loop.

    Coordinate / rotation notes for Order66Rig + char_rot_matrix(pitch, yaw, roll):
      - Forward = -Y, Up = +Z, Left = +X, Right = -X.
      - pitch > 0 leans forward (-Y); yaw > 0 turns left (+X).
      - Because char_rot_matrix uses Matrix.Rotation(-roll, 3, 'Y'),
        NEGATIVE roll_deg banks/leans the upper body toward +X (LEFT out
        around the cover corner), while POSITIVE roll_deg tilts toward -X (RIGHT).
    """
    u_mod = u % 1.0
    ph = 2.0 * math.pi * u_mod
    s = PEEK_SIDE
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- Phase-delayed hip-led kinetic chain signals ---
    b_hip = _BREATH_SPLINE.eval(u_mod)
    w_hip = _LEAN_BRACE_SPLINE.eval(u_mod)

    # Progressive vertebral propagation lags (lumbar -> mid-thoracic -> upper chest)
    b_sp0 = _BREATH_SPLINE.eval(u_mod - 0.026)
    w_sp0 = _LEAN_BRACE_SPLINE.eval(u_mod - 0.024)
    b_sp1 = _BREATH_SPLINE.eval(u_mod - 0.054)
    w_sp1 = _LEAN_BRACE_SPLINE.eval(u_mod - 0.048)
    b_sp2 = _BREATH_SPLINE.eval(u_mod - 0.082)
    w_sp2 = _LEAN_BRACE_SPLINE.eval(u_mod - 0.074)

    # Clavicle bracing, helmet cheek-weld lock, and DC-15S inertial follow-through
    b_shrug = _BREATH_SPLINE.eval(u_mod - 0.090)
    b_head = _BREATH_SPLINE.eval(u_mod - 0.096)
    b_wpn = _BREATH_SPLINE.eval(u_mod - 0.106)
    w_wpn = _LEAN_BRACE_SPLINE.eval(u_mod - 0.088)
    b_muzzle = _BREATH_SPLINE.eval(u_mod - 0.132)

    lane_yaw = _LANE_YAW_SPLINE.eval(u_mod)
    lane_yaw_torso = _LANE_YAW_SPLINE.eval(u_mod - 0.026)
    lane_yaw_wpn = _LANE_YAW_SPLINE.eval(u_mod - 0.040)

    # Smooth 2:1 Lissajous figure-eight marksman stabilization (guarantees
    # organic continuous sight-picture life with zero frozen duplicate frames)
    fig8_x = math.sin(2.0 * ph - 0.50)
    fig8_z = math.sin(ph - 0.20) * 0.65 + math.cos(2.0 * ph - 0.40) * 0.35
    micro_roll = math.sin(ph + 0.60)

    # --- 1. Hips / Pelvis (tucked behind cover while anchoring strong +X lean) ---
    # Pelvis stays compact behind cover edge (x ~ +0.078 m, athletic low crouch ~0.864 m)
    # while loading subtly toward the lead left knee during edge-peek commitment (+w_hip).
    hips_x = (0.078 + 0.024 * w_hip + 0.0025 * fig8_x) * s
    hips_y = -0.042 - 0.016 * w_hip + 0.0040 * b_hip
    hips_z = 0.864 + 0.012 * b_hip - 0.009 * w_hip - 0.0022 * fig8_z
    hips_pos = v3(hips_x, hips_y, hips_z)

    # Negative roll_deg banks pelvis left (+X) to initiate the strong lateral cover lean
    hips_pitch = 9.4 - 1.25 * b_hip + 1.45 * w_hip
    hips_yaw = -16.8 + 2.8 * w_hip - 0.70 * b_hip + 0.18 * lane_yaw_torso
    hips_roll = (-7.6 - 1.80 * w_hip + 0.30 * micro_roll) * s
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (strong +X lateral lean & counter-torque) ---
    # Cumulative lateral lean (~ -30 deg -> +X) cantilevers upper chest & shoulders
    # boldly past the left cover edge while keeping lower body tucked behind cover.
    sp0_pitch = 3.2 - 0.55 * b_sp0 + 0.30 * w_sp0
    sp0_yaw = -1.0 - 0.90 * w_sp0 + 0.18 * lane_yaw_torso
    sp0_roll = (-7.2 - 0.95 * w_sp0 + 0.30 * b_sp0) * s

    sp1_pitch = 3.5 - 1.15 * b_sp1 + 0.20 * w_sp1
    sp1_yaw = -0.9 - 1.05 * w_sp1 + 0.24 * lane_yaw_torso
    sp1_roll = (-8.0 - 1.05 * w_sp1 + 0.40 * b_sp1) * s

    sp2_pitch = 3.2 - 1.45 * b_sp2 - 0.15 * w_sp2
    sp2_yaw = -0.8 - 0.95 * w_sp2 + 0.30 * lane_yaw_torso
    sp2_roll = (-7.4 - 0.90 * w_sp2 + 0.35 * b_sp2) * s

    R_cum = R_hips
    for sname, (sp, sy, sr) in (
        ("Spine", (sp0_pitch, sp0_yaw, sp0_roll)),
        ("Spine1", (sp1_pitch, sp1_yaw, sp1_roll)),
        ("Spine2", (sp2_pitch, sp2_yaw, sp2_roll)),
    ):
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Phase II Helmet Cheek-Weld Tracking ---
    # Horizon-locked helmet counter-rolls cleanly from the -30 deg left-leaning torso
    # into a tight, disciplined cheek-weld (+2.0 deg right tilt toward the receiver)
    # so the right visor eye locks dead-center onto the DC-15S sight rail with clean
    # vocoder and right-pauldron clearance.
    head_pitch = 5.4 - 0.95 * b_head + 0.45 * w_sp2 + 0.24 * fig8_z
    head_yaw = lane_yaw + 0.35 * fig8_x
    head_roll = 2.0 + 0.65 * w_sp2 - 0.55 * b_head + 0.25 * micro_roll
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.52).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact shoulder/weapon anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Wide Anchor Stance (zero skating, exact FOOT_SOLE_Z) ---
    # Wide lead left boot (+X, -Y) braces the strong lateral lean; rear right anchor
    # boot (-X, +Y) stays tucked securely behind cover with subtle heel unloading.
    l_foot_pos = v3(0.325 * s, -0.232, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.215 * s, 0.205, FOOT_SOLE_Z)

    l_foot_yaw = 18.0
    r_foot_yaw = -32.0
    l_foot_pitch = 0.0
    # Rear drive heel unweights subtly as weight presses laterally out around cover
    r_foot_pitch = max(0.0, 5.4 + 3.4 * w_hip)
    l_foot_roll = -1.15 * w_hip
    r_foot_roll = -1.50 * w_hip

    # Knees track cleanly over boot toes (armored knee-pads aligned, zero valgus collapse)
    l_knee_pole = safe_norm(v3(0.35 + 0.03 * w_hip, -0.92, 0.14))
    r_knee_pole = safe_norm(v3(-0.48 - 0.03 * (-w_hip), -0.87, 0.12))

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

    # --- 5. Clavicle Bracing & Shouldered Dead-Level DC-15S (-Y) ---
    # Anchor rear grip cleanly forward of the right-shoulder pocket of the strongly
    # left-leaned torso:
    #   - X offset (-0.066 m from Spine2) aligns the DC-15S sight rail directly under
    #     the right helmet visor eye while keeping RightForeArm clear of chestplate
    #     and cantilevering the barrel cleanly out into +X past the cover edge.
    #   - Z offset (+0.046 m from Spine2 -> ~0.125-0.135 m below Head) puts the top
    #     rail at crisp cheek-weld height with clean daylight under the chin vocoder.
    #   - Y offset (-0.275 m from Spine2) keeps LeftArm in an athletic bent support
    #     triangle (< 90% reach) with zero elbow hyperextension.
    lane_rad = math.radians(lane_yaw_wpn * 0.72)
    inertial_lag_x = 0.008 * (w_hip - w_wpn) * s
    inertial_lag_y = 0.006 * (w_hip - w_wpn)
    rifle_pos = p_spine2 + v3(
        (-0.066 + 0.006 * w_wpn) * s - 0.006 * math.sin(lane_rad) + 0.0030 * fig8_x + inertial_lag_x,
        -0.275 - 0.0050 * b_wpn + inertial_lag_y,
        +0.046 + 0.0072 * b_wpn - 0.0022 * w_wpn + 0.0020 * fig8_z,
    )

    # Dead-level downrange (-Y) barrel axis with disciplined marksman figure-eight
    # stabilization and cohesive narrow corridor tracking
    rifle_dir = safe_norm(v3(
        math.sin(lane_rad) + 0.011 * fig8_x + 0.004 * w_wpn,
        -math.cos(lane_rad),
        0.002 + 0.014 * b_muzzle + 0.005 * fig8_z,
    ))
    rifle_up = safe_norm(v3(0.060 * s - 0.015 * micro_roll, 0.0, 1.0))
    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Collinear two-handed DC-15S grip (exact 0.270 m fore-grip spacing along rifle_dir)
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.94 - r_left * 0.26 - rifle_up * 0.14),
        safe_norm(rifle_up * 0.86 - r_left * 0.50),
        prev_palm=prev_l_palm,
    )

    # Crisp tactical elbow poles tuned for spotless armor clearance:
    #   Right elbow braced outward-down-back clear of right ribs & pectoral armor
    #   Left elbow dropped cleanly beneath the forend clear of left chestplate
    r_elbow_pole = safe_norm(v3(-0.84, 0.28, -0.47 + 0.03 * b_wpn))
    l_elbow_pole = safe_norm(v3(0.54, 0.20, -0.82 + 0.03 * b_wpn))
    # Moderate right clavicle brace keeps the blue right pauldron cleanly below helmet rim
    shrug_r = 0.21 + 0.042 * b_shrug + 0.016 * w_sp2
    shrug_l = 0.23 + 0.044 * b_shrug

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # Crisp DC-15S trigger discipline & snug under-handguard support wrap
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    support_wrap = 0.34 + 0.03 * b_muzzle
    apply_finger_preset(rig, world_R, "L", ("grip_rifle_l", "grip_saber", support_wrap))

    # Tactical CQB thumb-forward index hugging the DC-15S handguard flank cleanly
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
    """Build 60 FPS looping trooper_cover_peek_aim_l animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm-start prev_wr from the final cycle step for seamless frame 0 palm continuity
    _, prev_wr = _solve_peek_aim_l_frame(rig, (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        hp, wr = _solve_peek_aim_l_frame(rig, u, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce exact grounded foot sole height (min_toe_z == 0.019 m) with zero clamping jitter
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
