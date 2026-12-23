"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_sprint (trooper)
AAA biomechanical tactical combat sprint (Battlefront II / The Division 501st Clone Trooper):
  - Weighty armored 21-25.5 deg forward combat drive lean led from the pelvis
  - Hip-led kinetic chain with lateral stance shift, elastic load/flight bounce,
    and progressive vertebral counter-torque (Spine -> Spine1 -> Spine2 phase lag)
  - Horizon-locked Phase II helmet tracking with subtle downrange chin-tuck
  - Explosive sprint gait: under-CoM active paw-back strike, loaded mid-stance
    absorption, full triple-extension toe-off along the torso drive line,
    continuous metatarsal ToeBase articulation, armor-cleared heel-kick fold,
    and driving front-side knee punch
  - High-energy cross-chest / low-muzzle two-handed DC-15S tactical carry
    pumping dynamically with torso counter-torque while keeping both gauntlets
    rigidly locked onto pistol grip and forend (0.27m) with crisp armor clearance
  - Exact 0.0 deg loop seam, exact 0.019m floor grounding, zero frozen frames
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    LEFT,
    MixamoCache,
    ROBE_BONES,
    RigInfo,
    UP,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_sprint"
VARIANT = "trooper"

# 36 frames @ 60 FPS = 0.6000s (+5.9% vs 34f baseline; weighty 200 spm armored combat sprint)
TOTAL_FRAMES = 36
# Phase offset starts frame 0 in mid-transition flight so both foot plants trigger cleanly
CYCLE_PHASE_OFFSET = -0.20
RIFLE_FORE_DIST = 0.27


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_periodic_pchip(knots: Sequence[Tuple[float, float]], u: float) -> float:
    """Evaluate a C1-continuous, overshoot-free periodic monotone Hermite spline on u in [0, 1)."""
    u = u % 1.0
    n = len(knots)
    xs = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs: List[float] = []
    ds: List[float] = []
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


# Periodic single-leg armored tactical sprint gait knots:
#   0.00 = active paw-back strike directly beneath forward-leaning CoM (no braking overstride)
#   0.14 = loaded mid-stance armored weight absorption under pelvis
#   0.29 = explosive triple-extension toe-off along forward sprint power line
#   0.44 = airborne armor-cleared heel-kick recovery fold
#   0.60 = compact shin drive passing under hips
#   0.75 = peak front-side high knee punch
#   0.89 = rapid forward shin reach transitioning into downward paw-back
_FOOT_Y_KNOTS = (
    (0.00, -0.19),
    (0.14,  0.11),
    (0.29,  0.46),
    (0.44,  0.51),
    (0.60,  0.15),
    (0.75, -0.20),
    (0.89, -0.29),
)

_FOOT_Z_KNOTS = (
    (0.00, FOOT_SOLE_Z),
    (0.14, FOOT_SOLE_Z),
    (0.28, FOOT_SOLE_Z),
    (0.38, FOOT_SOLE_Z + 0.078),
    (0.50, FOOT_SOLE_Z + 0.215),
    (0.63, FOOT_SOLE_Z + 0.262),
    (0.76, FOOT_SOLE_Z + 0.220),
    (0.89, FOOT_SOLE_Z + 0.095),
)

_FOOT_PITCH_KNOTS = (
    (0.00, -4.5),
    (0.12,  4.0),
    (0.24, 24.0),
    (0.34, 40.0),
    (0.48, 44.0),
    (0.64, 15.0),
    (0.77, -7.5),
    (0.90, -8.5),
)


def _eval_leg(u_leg: float, side: str) -> Tuple[Vector, float, float, float, Vector]:
    """Compute (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, knee_pole) for one leg."""
    s = 1.0 if side == "L" else -1.0
    u = u_leg % 1.0
    ph = 2.0 * math.pi * u

    fy = _eval_periodic_pchip(_FOOT_Y_KNOTS, u)
    fz = max(FOOT_SOLE_Z, _eval_periodic_pchip(_FOOT_Z_KNOTS, u))
    fpitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, u)

    # Grounded armored track clears plastoid thigh/shin plates across the stride
    swing_w = 0.020 * (0.5 - 0.5 * math.cos(ph - 0.85))
    fx = s * (0.158 + swing_w)

    fyaw = s * (6.0 + 2.4 * math.sin(ph - 0.5))
    froll = s * (-2.5 * math.sin(ph))

    knee_out = s * (0.22 + 0.10 * max(0.0, -math.cos(ph - 1.55)))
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

    ground_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.225, foot_ball_z)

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


def _apply_progressive_spine_and_rifle(
    rig: RigInfo,
    hips_pos: Vector,
    world_R: Dict[str, Matrix],
    ph: float,
    head_rot: Tuple[float, float, float],
    prev_wr: Optional[Dict[str, Matrix]],
) -> None:
    """Apply progressive vertebral counter-torque, horizon-locked helmet, and live DC-15S carry."""
    R_hips_delta = world_R["Hips"] @ rig.rest_R["Hips"].transposed()

    # Progressive vertebral wave: Spine leads close to pelvis, Spine1/Spine2 follow with lag
    spine_chain = (
        ("Spine",  0.28, 0.00),
        ("Spine1", 0.34, 0.14),
        ("Spine2", 0.38, 0.28),
    )
    R_cum = R_hips_delta
    for sname, weight, lag in spine_chain:
        sp_p = (9.8 + 0.9 * math.sin(2.0 * ph - 1.05 - lag)) * weight
        sp_y = (21.0 * math.cos(ph - 0.06 - lag) - 6.0) * weight
        sp_r = (4.8 * math.sin(ph - 0.10 - lag)) * weight
        R_cum = R_cum @ char_rot_matrix(sp_p, sp_y, sp_r)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # Horizon-locked Phase II helmet with smooth cervical transition
    hdp, hdy, hdr = head_rot
    R_head_target = char_rot_matrix(hdp, hdy, hdr)
    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.50).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Recompute exact Spine2 world position after progressive vertebral articulation
    p_sp = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_sp1 = p_sp + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_sp2 = p_sp1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # High-energy cross-chest / low-muzzle DC-15S sprint carry anchored ahead of chestplate:
    #   pump > 0: Left leg driving forward -> right shoulder & pistol grip punch forward-left
    #   pump < 0: Right leg driving forward -> right shoulder draws back, forend drives forward-down
    pump = math.cos(ph - 0.24)
    vert_lag = math.sin(2.0 * ph - 0.55)

    rifle_pos = v3(
        p_sp2.x - 0.206 + 0.048 * pump,
        p_sp2.y - 0.305 - 0.030 * pump,
        p_sp2.z - 0.106 + 0.030 * vert_lag + 0.020 * pump,
    )
    # Cross-chest diagonal low-muzzle carry: broadside 3/4 silhouette & generous thigh clearance
    rifle_dir = safe_norm(v3(
        0.86 + 0.09 * pump,
        -0.31 + 0.11 * pump,
        -0.34 + 0.07 * vert_lag - 0.04 * pump,
    ))
    rifle_up = safe_norm(v3(0.08 * pump, -0.05, 1.0))
    r_left = safe_norm(rifle_up.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    R_rh = build_hand_world_R("R", safe_norm(rifle_dir * 0.92 + rifle_up * 0.38), r_left, prev_palm=prev_r_palm)
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST - rifle_up * 0.025 + r_left * 0.015
    R_lh = build_hand_world_R("L", safe_norm(rifle_dir * 0.88 - r_left * 0.32), rifle_up, prev_palm=prev_l_palm)

    # Disciplined tactical elbow poles prevent right-arm chicken-wing and clear chestplate/pauldrons
    r_elbow_pole = safe_norm(v3(-0.60 + 0.06 * pump, 0.46 - 0.10 * pump, -0.65 - 0.05 * pump))
    l_elbow_pole = safe_norm(v3(0.66 + 0.08 * pump, 0.44 + 0.12 * pump, -0.60 + 0.06 * pump))
    shrug = 0.24 + 0.05 * abs(pump)

    solve_arm_ik(rig, world_R, p_sp2, "R", rifle_pos, r_elbow_pole, R_rh, shrug)
    solve_arm_ik(rig, world_R, p_sp2, "L", lh_pos, l_elbow_pole, R_lh, shrug)

    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    apply_finger_preset(rig, world_R, "L", "grip_rifle_l")


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA 501st Clone Trooper tactical combat sprint clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for fi in range(TOTAL_FRAMES + 1):
        u_raw = (fi % TOTAL_FRAMES) / float(TOTAL_FRAMES)
        u_L = (u_raw + CYCLE_PHASE_OFFSET) % 1.0
        u_R = (u_L + 0.5) % 1.0
        ph = 2.0 * math.pi * u_L  # Stride phase: 0 = Left strike, pi = Right strike

        # ------------------------------------------------------------------
        # 1. Hip-Led Kinetic Chain (heavy armored drive + elastic bounce)
        # ------------------------------------------------------------------
        bounce = -math.sin(2.0 * ph - 0.16)
        hips_z = 0.880 + 0.032 * bounce
        hips_x = 0.026 * math.sin(ph - 0.18)
        hips_y = -0.018 * math.sin(2.0 * ph - 1.10) - 0.012

        # Pelvis leads forward drive (~13.2 deg) + ~9.8 deg spine = ~23.0 deg combat lean
        hips_pitch = 13.2 + 1.1 * math.sin(2.0 * ph - 0.85)
        hips_yaw = -11.5 * math.cos(ph + 0.30)
        hips_roll = -4.6 * math.sin(ph + 0.10)

        # Horizon-locked helmet tracking downrange
        head_rot = (
            2.8 + 1.0 * math.sin(2.0 * ph - 1.35),
            -1.6 * math.cos(ph - 0.25),
            -1.1 * math.sin(ph - 0.25),
        )

        # ------------------------------------------------------------------
        # 2. Explosive Tactical Leg Stride (High Knee Drive + Triple Extension)
        # ------------------------------------------------------------------
        l_foot, l_yaw, l_pitch, l_roll, l_kp = _eval_leg(u_L, "L")
        r_foot, r_yaw, r_pitch, r_roll, r_kp = _eval_leg(u_R, "R")

        spec = make_pose(
            hips_pos=v3(hips_x, hips_y, hips_z),
            hips_rot=(hips_pitch, hips_yaw, hips_roll),
            spine_rot=(9.8, -6.0, 0.0),
            head_rot=head_rot,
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
            arm_mode="rifle_2h",
            rifle_fore_dist=RIFLE_FORE_DIST,
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)

        # Continuous metatarsal bend (eliminates hard-threshold ToeBase snaps)
        _apply_continuous_toe_bend(rig, wr, "L", l_foot.z, l_yaw, l_roll)
        _apply_continuous_toe_bend(rig, wr, "R", r_foot.z, r_yaw, r_roll)

        # Progressive vertebral counter-torque + live chest-cleared DC-15S 2H tactical carry
        _apply_progressive_spine_and_rifle(rig, hp, wr, ph, head_rot, prev_wr)

        # Keep unused robe bones strictly at Hips rest orientation
        for rb in ROBE_BONES:
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb]

        prev_wr = wr
        frames.append((hp, wr))

    # Exact periodic seam closure before grounding
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
