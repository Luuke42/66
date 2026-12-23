"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_sprint (jedi)
AAA biomechanical full-speed Jedi sprint (Ghost of Tsushima / Jedi: Survivor style):
  - Deep aerodynamic forward drive lean (~36 deg) with hip-led pelvic yaw/roll chain
  - Counter-rotating thoracic spine with kinetic phase lag & horizon-locked gaze
  - Explosive sprint gait: active paw-back strike, elastic mid-stance load,
    full triple-extension toe-off with continuous metatarsal bend, high heel-kick
    recovery fold, and high-power front-side knee drive
  - Iconic trailing one-handed lightsaber sweep (RightHand +X blade axis) angled
    outward, rearward, and diagonally up — 100% clear of legs and billowing robes
    with anatomically neutral wrist/forearm twist alignment
  - Compact full-IK left-arm athletic sprint counter-pump with clavicle follow-through
  - Contoured periodic wind-swept robe clearance with zero thigh/tunic clipping
  - Exact 0.0 deg loop seam, zero frozen frames, silky 60 FPS angular continuity
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    ROBE_BONES,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    build_hand_world_R,
    clamp,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_sprint"
VARIANT = "jedi"

# 36 frames @ 60 FPS = 0.6000s (+5.9% vs 34f baseline; 200 spm explosive sprint cadence)
TOTAL_FRAMES = 36
# Phase offset places frame 0 in airborne knee-drive transition so both footsteps trigger cleanly
CYCLE_PHASE_OFFSET = -0.22


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_periodic_pchip(knots: Sequence[Tuple[float, float]], u: float) -> float:
    """Evaluate a C1-continuous, overshoot-free periodic monotone Hermite spline on u in [0, 1)."""
    u = u % 1.0
    n = len(knots)
    xs = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs = []
    ds = []
    for i in range(n):
        j = (i + 1) % n
        h = (xs[j] - xs[i]) if j > i else (1.0 - xs[i] + xs[0])
        hs.append(h)
        ds.append((ys[j] - ys[i]) / max(1e-6, h))

    # Fritsch-Carlson monotone tangents preserve flat floor stance without ringing
    ms = [0.0] * n
    for i in range(n):
        im1 = (i - 1) % n
        d0 = ds[im1]
        d1 = ds[i]
        if d0 * d1 <= 0.0:
            ms[i] = 0.0
        else:
            w0 = 2.0 * hs[i] + hs[im1]
            w1 = hs[i] + 2.0 * hs[im1]
            ms[i] = (w0 + w1) / (w0 / d0 + w1 / d1)

    seg = n - 1
    for i in range(n - 1):
        if xs[i] <= u < xs[i + 1]:
            seg = i
            break
    if u < xs[0]:
        seg = n - 1

    j = (seg + 1) % n
    h = hs[seg]
    du = (u - xs[seg]) if u >= xs[seg] else (u + 1.0 - xs[seg])
    t = clamp(du / max(1e-6, h), 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[seg] + h10 * h * ms[seg] + h01 * ys[j] + h11 * h * ms[j]


# Periodic single-leg explosive sprint gait knots:
#   0.00 = active paw-back forefoot strike beneath forward-leaning CoM
#   0.13 = mid-stance elastic compression under hips
#   0.28 = full triple-extension toe-off behind pelvis
#   0.43 = airborne high heel-kick fold
#   0.59 = tight shin tuck beneath pelvis
#   0.74 = peak front-side high knee drive
#   0.89 = rapid shin extension into downward paw-back
_FOOT_Y_KNOTS = (
    (0.00, -0.25),
    (0.13,  0.07),
    (0.28,  0.46),
    (0.43,  0.51),
    (0.59,  0.13),
    (0.74, -0.20),
    (0.89, -0.33),
)

_FOOT_Z_KNOTS = (
    (0.00, FOOT_SOLE_Z),
    (0.13, FOOT_SOLE_Z),
    (0.27, FOOT_SOLE_Z),
    (0.37, FOOT_SOLE_Z + 0.088),
    (0.49, FOOT_SOLE_Z + 0.285),
    (0.62, FOOT_SOLE_Z + 0.340),
    (0.76, FOOT_SOLE_Z + 0.285),
    (0.89, FOOT_SOLE_Z + 0.118),
)

_FOOT_PITCH_KNOTS = (
    (0.00, -4.0),
    (0.11,  4.0),
    (0.23, 23.0),
    (0.32, 40.0),
    (0.47, 48.0),
    (0.64, 21.0),
    (0.77, -7.0),
    (0.90, -8.0),
)


def _eval_leg(u_leg: float, side: str) -> Tuple[Vector, float, float, float, Vector]:
    """Compute (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, knee_pole) for one leg."""
    s = 1.0 if side == "L" else -1.0
    u = u_leg % 1.0
    ph = 2.0 * math.pi * u

    fy = _eval_periodic_pchip(_FOOT_Y_KNOTS, u)
    fz = max(FOOT_SOLE_Z, _eval_periodic_pchip(_FOOT_Z_KNOTS, u))
    fpitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, u)

    # Athletic narrow sprint track with subtle swing-phase clearance
    swing_w = 0.018 * (0.5 - 0.5 * math.cos(ph - 0.9))
    fx = s * (0.142 + swing_w)

    fyaw = s * (5.5 + 2.5 * math.sin(ph - 0.5))
    froll = s * (-2.8 * math.sin(ph))

    knee_out = s * (0.18 + 0.10 * max(0.0, -math.cos(ph - 1.55)))
    knee_pole = safe_norm(v3(knee_out, -1.0, 0.14))
    return v3(fx, fy, fz), fyaw, fpitch, froll, knee_pole


def _apply_continuous_toe_bend(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_ball_z: float,
    foot_yaw_deg: float,
    foot_roll_deg: float,
) -> None:
    """Smoothly blend ToeBase from flat ground push-off into plantarflexed flight (zero pop)."""
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Wide smooth unbend transition eliminates single-frame toe velocity spikes
    ground_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.265, foot_ball_z)

    R_foot_delta = world_R[ft_name] @ rig.rest_R[ft_name].transposed()
    R_toe_air = R_foot_delta @ rig.rest_R[toe_name]
    R_toe_flat = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll_deg * 0.5), 3, "Y")
        @ rig.rest_R[toe_name]
    )

    q_air = R_toe_air.to_quaternion().normalized()
    q_flat = R_toe_flat.to_quaternion().normalized()
    if q_air.dot(q_flat) < 0.0:
        q_flat = -q_flat

    world_R[toe_name] = q_air.slerp(q_flat, ground_w).to_matrix()
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def _refine_arms_anatomical(
    rig: RigInfo,
    hips_pos: Vector,
    world_R: Dict[str, Matrix],
    blade_dir: Vector,
    hilt_pos: Vector,
    r_elbow_pole: Vector,
    l_hand_pos: Vector,
    l_elbow_pole: Vector,
    shrug: float,
) -> None:
    """Align both wrists and forearms cleanly to eliminate forearm twist pinch and wrist snaps."""
    pos = rig.fk_positions(world_R, hips_pos)
    p_sp2 = pos["Spine2"]

    # --- Right Arm: trailing lightsaber grip (RightHand +X = blade_dir) ---
    f_r = safe_norm(pos["RightHand"] - pos["RightForeArm"], v3(-0.55, 0.15, -0.82))
    b_dir = safe_norm(blade_dir)
    # Anatomical palm Z = X (blade) x Y (forearm) ensures neutral wrist plane
    palm_r = safe_norm(b_dir.cross(f_r), v3(-0.35, -0.88, -0.32))
    R_rh = build_hand_world_R("R", b_dir, palm_r)
    solve_arm_ik(rig, world_R, p_sp2, "R", hilt_pos, r_elbow_pole, R_rh, shrug)

    # Re-solve RightForeArm twist smoothly (distributed half-way to RightHand for zero pinch)
    pos2 = rig.fk_positions(world_R, hips_pos)
    f_r2 = safe_norm(pos2["RightHand"] - pos2["RightForeArm"], f_r)
    palm_r2 = safe_norm(b_dir.cross(f_r2), palm_r)
    R_rh2 = build_hand_world_R("R", b_dir, palm_r2)
    world_R["RightHand"] = R_rh2

    arm_head_r = pos2["RightArm"]
    elbow_r = pos2["RightForeArm"]
    end_r = pos2["RightHand"]
    line_r = safe_norm(end_r - arm_head_r, f_r2)
    eo_r = safe_norm((elbow_r - arm_head_r) - line_r * (elbow_r - arm_head_r).dot(line_r), r_elbow_pole)
    R_fa_r_base = basis_from_y_and_x(f_r2, -eo_r)
    # Twist forearm smoothly 65% toward RightHand +X (clamped anatomically to +/-75 deg)
    hx = R_rh2.col[0] - f_r2 * R_rh2.col[0].dot(f_r2)
    if hx.length > 0.15:
        hx = safe_norm(hx)
        fax = R_fa_r_base.col[0]
        raw_tw = math.atan2(fax.cross(hx).dot(f_r2), clamp(fax.dot(hx), -1.0, 1.0))
        tw = clamp(raw_tw * 0.65, -math.radians(75.0), math.radians(75.0))
        world_R["RightForeArm"] = Matrix.Rotation(tw, 3, f_r2) @ R_fa_r_base
    else:
        world_R["RightForeArm"] = R_fa_r_base

    # --- Left Arm: compact athletic sprint counter-pump with neutral hammer wrist ---
    f_l = safe_norm(pos2["LeftHand"] - pos2["LeftForeArm"], v3(-0.15, -0.75, 0.64))
    # Runner's palm faces smoothly inward (-X) perpendicular to forearm axis f_l
    inward_hint = v3(-1.0, -0.15, -0.18)
    palm_l = inward_hint - f_l * inward_hint.dot(f_l)
    palm_l = safe_norm(palm_l, v3(-1.0, 0.0, 0.0))
    # LeftHand: +Y = f_l, +Z = palm_l -> +X = Y x Z, thumb = -X = Z x Y
    thumb_l = safe_norm(palm_l.cross(f_l), v3(0.0, -0.35, 0.94))
    R_lh = build_hand_world_R("L", thumb_l, palm_l)
    solve_arm_ik(rig, world_R, p_sp2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug)

    # Second pass locks LeftHand exactly to solved LeftForeArm direction (zero wrist kink!)
    pos3 = rig.fk_positions(world_R, hips_pos)
    f_l2 = safe_norm(pos3["LeftHand"] - pos3["LeftForeArm"], f_l)
    palm_l2 = safe_norm(inward_hint - f_l2 * inward_hint.dot(f_l2), palm_l)
    thumb_l2 = safe_norm(palm_l2.cross(f_l2), thumb_l)
    world_R["LeftHand"] = build_hand_world_R("L", thumb_l2, palm_l2)


def _enforce_sprint_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Sculpt contoured wind-swept robe cloth that clears pumping knees without stiff flaps."""
    n = len(frames)
    raw: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}

    for i, (hp, wr) in enumerate(frames):
        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_fwd = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.94)))
        r_fwd = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.94)))
        l_back = math.degrees(math.asin(clamp(-l_th.z, 0.0, 0.94)))
        r_back = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.94)))
        l_out = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        ph = (i / max(1, n - 1)) * 2.0 * math.pi
        flutter = 2.8 * math.sin(2.0 * ph - 0.6)

        # Front skirt stays sleekly contoured and parts outward-forward cleanly over pumping knees
        fl_pitch = clamp(-(l_fwd + 6.5) if l_fwd > 2.0 else -4.0, -40.0, -4.0)
        fr_pitch = clamp(-(r_fwd + 6.5) if r_fwd > 2.0 else -4.0, -40.0, -4.0)
        fl_roll = clamp(-(l_out + 12.5) - l_fwd * 0.24 - 1.5 * math.sin(ph), -36.0, -10.0)
        fr_roll = clamp((r_out + 12.5) + r_fwd * 0.24 - 1.5 * math.sin(ph), 10.0, 36.0)

        # Rear cloak streams dynamically back in sprint slipstream
        bl_pitch = clamp(max(l_back + 10.0, 28.0 + l_back * 0.50 + flutter), 22.0, 48.0)
        br_pitch = clamp(max(r_back + 10.0, 28.0 + r_back * 0.50 - flutter), 22.0, 48.0)
        bl_roll = clamp(-(l_out + 8.0) - 2.5 * math.sin(ph), -24.0, -5.0)
        br_roll = clamp((r_out + 8.0) - 2.5 * math.sin(ph), 5.0, 24.0)

        raw["RobeFrontL"].append((fl_pitch, fl_roll))
        raw["RobeFrontR"].append((fr_pitch, fr_roll))
        raw["RobeBackL"].append((bl_pitch, bl_roll))
        raw["RobeBackR"].append((br_pitch, br_roll))

    m = n - 1
    weights = ((-2, 0.10), (-1, 0.22), (0, 0.36), (1, 0.22), (2, 0.10))
    for rb in ROBE_BONES:
        src = raw[rb]
        is_front = rb.startswith("RobeFront")
        sm: List[Tuple[float, float]] = []
        for i in range(m):
            p_acc = 0.0
            r_acc = 0.0
            for dk, w in weights:
                pk, rk = src[(i + dk) % m]
                p_acc += pk * w
                r_acc += rk * w
            p_inst, _ = src[i]
            if is_front:
                p_acc = min(p_acc, p_inst + 1.5)
            else:
                p_acc = max(p_acc, p_inst - 1.5)
            sm.append((p_acc, r_acc))
        sm.append(sm[0])

        for i, (_, wr) in enumerate(frames):
            ap, ar = sm[i]
            R_sway = Matrix.Rotation(math.radians(ap), 3, "X") @ Matrix.Rotation(math.radians(ar), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA full-speed Jedi sprint clip with iconic trailing saber sweep."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for fi in range(TOTAL_FRAMES + 1):
        u_raw = (fi % TOTAL_FRAMES) / float(TOTAL_FRAMES)
        u_L = (u_raw + CYCLE_PHASE_OFFSET) % 1.0
        u_R = (u_L + 0.5) % 1.0
        ph = 2.0 * math.pi * u_L  # Primary stride phase (0 = Left strike, pi = Right strike)

        # ------------------------------------------------------------------
        # 1. Hip-Led Kinetic Chain (predatory forward drive + elastic bounce)
        # ------------------------------------------------------------------
        bounce = -math.sin(2.0 * ph - 0.18)
        hips_z = 0.858 + 0.040 * bounce
        hips_x = 0.025 * math.sin(ph - 0.15)
        hips_y = -0.020 * math.sin(2.0 * ph - 1.10) - 0.015

        hips_pitch = 21.5 + 2.4 * math.sin(2.0 * ph - 0.85)
        hips_yaw = -11.5 * math.cos(ph + 0.35)
        hips_roll = -4.6 * math.sin(ph + 0.12)

        # ------------------------------------------------------------------
        # 2. Spine Counter-Torque & Horizon-Locked Head Tracking
        # ------------------------------------------------------------------
        spine_pitch = 15.0 + 2.2 * math.sin(2.0 * ph - 1.15)
        spine_yaw = 16.5 * math.cos(ph + 0.12) - 5.5
        spine_roll = 4.0 * math.sin(ph - 0.12)

        head_pitch = 3.5 + 1.2 * math.sin(2.0 * ph - 1.40)
        head_yaw = -1.2 * math.cos(ph - 0.20)
        head_roll = -0.9 * math.sin(ph - 0.20)

        # ------------------------------------------------------------------
        # 3. Explosive Leg Stride (High Knee Drive + Triple-Extension Toe-Off)
        # ------------------------------------------------------------------
        l_foot, l_yaw, l_pitch, l_roll, l_kp = _eval_leg(u_L, "L")
        r_foot, r_yaw, r_pitch, r_roll, r_kp = _eval_leg(u_R, "R")

        # ------------------------------------------------------------------
        # 4. Right Arm: Iconic Trailing Lightsaber Sweep (Clear of Body/Robe)
        # ------------------------------------------------------------------
        arm_wave = math.cos(ph - 0.25)
        hilt_pos = v3(
            -0.45 - 0.028 * (-arm_wave),
            -0.02 - 0.085 * arm_wave + hips_y * 0.5,
            hips_z + 0.050 + 0.032 * math.sin(ph - 0.45),
        )
        # Sweeps decisively outward (-X), back (+Y), and diagonally up (+Z) — completely clear!
        blade_dir = safe_norm(v3(
            -0.73 - 0.05 * (-arm_wave),
            0.47 + 0.08 * (-arm_wave),
            0.44 + 0.12 * math.sin(ph - 0.40),
        ))
        r_elbow_pole = safe_norm(v3(-0.28, 0.42, -0.86))

        # ------------------------------------------------------------------
        # 5. Left Arm: Compact Athletic Sprint Counter-Pump
        # ------------------------------------------------------------------
        l_pump = math.sin(ph - 0.28)
        l_hand_pos = v3(
            0.30 - 0.048 * l_pump + hips_x * 0.4,
            -0.14 - 0.19 * l_pump + hips_y * 0.5,
            hips_z + 0.12 + 0.085 * l_pump + 0.018 * bounce,
        )
        l_elbow_pole = safe_norm(v3(0.62, 0.68 - 0.14 * l_pump, -0.34 - 0.24 * l_pump))

        spec = make_pose(
            hips_pos=v3(hips_x, hips_y, hips_z),
            hips_rot=(hips_pitch, hips_yaw, hips_roll),
            spine_rot=(spine_pitch, spine_yaw, spine_roll),
            head_rot=(head_pitch, head_yaw, head_roll),
            head_world_lock=True,
            l_foot=l_foot,
            l_foot_yaw=l_yaw,
            l_foot_pitch=l_pitch,
            l_foot_roll=l_roll,
            l_knee_pole=l_kp,
            r_foot=r_foot,
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=r_kp,
            toe_flat=False,
            arm_mode="saber_1h",
            hilt_pos=hilt_pos,
            blade_dir=blade_dir,
            hilt_palm_hint=safe_norm(v3(-0.35, -0.88, -0.32)),
            l_hand_pos=l_hand_pos,
            l_hand_grip=safe_norm(v3(0.05, -0.45, 0.89)),
            l_hand_palm=safe_norm(v3(-0.96, -0.15, -0.20)),
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=0.28 + 0.04 * abs(l_pump),
            r_fingers="grip_saber",
            l_fingers=("relaxed", "grip_saber", 0.38),
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)

        _apply_continuous_toe_bend(rig, wr, "L", l_foot.z, l_yaw, l_roll)
        _apply_continuous_toe_bend(rig, wr, "R", r_foot.z, r_yaw, r_roll)

        _refine_arms_anatomical(
            rig, hp, wr, blade_dir, hilt_pos, r_elbow_pole,
            l_hand_pos, l_elbow_pole, spec["shrug"],
        )

        # Re-apply fingers cleanly onto refined RightHand / LeftHand orientations
        apply_finger_preset(rig, wr, "R", "grip_saber")
        apply_finger_preset(rig, wr, "L", ("relaxed", "grip_saber", 0.38))

        prev_wr = wr
        frames.append((hp, wr))

    # Enforce exact loop closure before robe and grounding passes
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, wind_back=42.0)
    _enforce_sprint_robe_clearance(rig, frames)

    # Re-pin frame N identically to frame 0 for 0.0 deg seam
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
