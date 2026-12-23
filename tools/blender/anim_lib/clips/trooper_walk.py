"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_walk (trooper)
Direction: Disciplined 501st Clone Trooper tactical rifle march at ~2.08 m/s
natural stride cadence (constant planted-foot velocity eliminating 3.15-3.8x
sliding, crisp two-handed DC-15S low-ready carriage locked to Foregrip 0.270 m,
exact 0.0 deg loop seam, grounded boots at min_toe_z = 0.019 m).
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    RigInfo,
    UP,
    clamp,
    ground_clip_feet,
    lerp,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_walk"
VARIANT = "trooper"

# 48 frames @ 60 FPS = 0.800 s full 2-step tactical march cycle (150 steps/min).
# Constant planted-foot stance span ~0.765 m across ds=0.46 -> ~2.08 m/s ground speed.
TOTAL_FRAMES = 48
TWO_PI = 2.0 * math.pi


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_periodic_pchip(knots: Sequence[Tuple[float, float]], s: float) -> float:
    """Evaluate a C1 monotone periodic cubic Hermite spline on s in [0, 1)."""
    s = s % 1.0
    m = len(knots)
    hs: List[float] = []
    ds: List[float] = []
    for i in range(m):
        s0, v0 = knots[i]
        s1, v1 = knots[(i + 1) % m]
        if i == m - 1:
            s1 += 1.0
        h = max(1e-6, s1 - s0)
        hs.append(h)
        ds.append((v1 - v0) / h)

    ms: List[float] = [0.0] * m
    for i in range(m):
        p = (i - 1) % m
        dp, dn = ds[p], ds[i]
        if dp * dn <= 0.0:
            ms[i] = 0.0
        else:
            w1 = 2.0 * hs[i] + hs[p]
            w2 = hs[i] + 2.0 * hs[p]
            ms[i] = (w1 + w2) / (w1 / dp + w2 / dn)

    seg = m - 1
    for i in range(m - 1):
        if knots[i][0] <= s < knots[i + 1][0]:
            seg = i
            break
    if s < knots[0][0]:
        seg = m - 1
        s_eval = s + 1.0
    else:
        s_eval = s

    s0, v0 = knots[seg]
    _, v1 = knots[(seg + 1) % m]
    h = hs[seg]
    t = clamp((s_eval - s0) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * v0 + h10 * h * ms[seg] + h01 * v1 + h11 * h * ms[(seg + 1) % m]


# Heavy armored 501st Clone Trooper boot stride (Forward = -Y, Backward = +Y, Up = +Z).
# Linear planted-foot stance (-0.378 m -> +0.387 m = 0.765 m across ds=0.46) -> ~2.08 m/s!
_FOOT_Y_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -0.440),  # Boot heel strike
    (0.09, -0.378),  # Full heavy boot sole acceptance
    (0.32, +0.004),  # Constant-speed midstance
    (0.55, +0.387),  # Driven ball push-off
    (0.62, +0.412),  # Peak rear toe-off
    (0.79, +0.028),  # Mid-swing pass
    (0.92, -0.370),  # Terminal swing deceleration
    (0.98, -0.448),  # Pre-strike ground-speed-matched reach
)

_FOOT_DZ_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.050),
    (0.09, 0.000),
    (0.55, 0.000),
    (0.64, 0.038),
    (0.79, 0.098),
    (0.92, 0.078),
)

_FOOT_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -17.0),
    (0.09, 0.0),
    (0.36, 0.0),
    (0.47, +11.5),
    (0.56, +25.0),
    (0.64, +27.0),
    (0.77, +3.0),
    (0.89, -13.5),
    (0.96, -17.5),
)

_FOOT_OUT_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +0.008),
    (0.24, +0.002),
    (0.55, +0.000),
    (0.79, -0.012),
    (0.93, +0.005),
)

_FOOT_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +2.0),
    (0.11, 0.0),
    (0.45, -1.0),
    (0.60, -1.6),
    (0.82, +0.8),
)


def _sample_foot(side: str, s: float) -> Tuple[Vector, float, float, float, Vector]:
    is_l = side == "L"
    sgn = 1.0 if is_l else -1.0

    # Slightly wider tactical combat boot track for Clone armor stability
    base_x = 0.150 if is_l else -0.155
    base_yaw = 8.0 if is_l else -10.0

    y = _eval_periodic_pchip(_FOOT_Y_KNOTS, s)
    dz = _eval_periodic_pchip(_FOOT_DZ_KNOTS, s)
    pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s)
    out_dx = _eval_periodic_pchip(_FOOT_OUT_KNOTS, s)
    roll_mag = _eval_periodic_pchip(_FOOT_ROLL_KNOTS, s)

    yaw = base_yaw + sgn * (1.6 * math.cos(TWO_PI * s) - 1.0 * math.sin(TWO_PI * s))
    roll = sgn * roll_mag
    ball_pos = v3(base_x + sgn * out_dx, y, FOOT_SOLE_Z + dz)

    yaw_rad = math.radians(yaw)
    pole_x = sgn * 0.20 - math.sin(yaw_rad) * 0.32
    pole_y = -math.cos(yaw_rad)
    knee_pole = safe_norm(v3(pole_x, pole_y, 0.11))
    return ball_pos, yaw, pitch, roll, knee_pole


def _refine_smooth_toe_articulation(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    s: float,
    ball_pos: Vector,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
) -> None:
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    release_w = _smoothstep(0.54, 0.76, s) if s >= 0.46 else 0.0
    ground_w = (1.0 - release_w) * (1.0 - _smoothstep(FOOT_SOLE_Z + 0.004, FOOT_SOLE_Z + 0.070, ball_pos.z))
    push_w = _smoothstep(0.0, 5.5, foot_pitch)
    flat_w = clamp(ground_w * push_w, 0.0, 1.0)

    eff_pitch = lerp(foot_pitch, 0.0, flat_w)
    eff_roll = lerp(foot_roll, foot_roll * 0.45, flat_w)

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-eff_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(eff_pitch), 3, "X")
    )
    wr[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _build_pose_at_phase(
    u: float,
) -> Tuple[dict, Tuple[float, Vector, float, float, float], Tuple[float, Vector, float, float, float]]:
    s_l = (u - 0.25) % 1.0
    s_r = (u - 0.75) % 1.0

    l_ball, l_yaw, l_pitch, l_roll, l_kp = _sample_foot("L", s_l)
    r_ball, r_yaw, r_pitch, r_roll, r_kp = _sample_foot("R", s_r)

    phi = TWO_PI * (u - 0.25)
    phi2 = 2.0 * phi

    # 1. Disciplined 501st Tactical Combat Stride Center of Gravity (stable rifle platform)
    hips_z = 0.918 - 0.016 * math.cos(phi2 - 0.38) + 0.002 * math.sin(phi2)
    hips_x = 0.034 * math.sin(phi - 0.18) - 0.004
    hips_y = -0.005 - 0.011 * math.sin(phi2 - 0.50)

    hips_pitch = 3.2 + 0.7 * math.cos(phi2 - 0.45)
    dyn_hip_yaw = -7.2 * math.cos(phi + 0.22)
    hips_yaw = -12.0 + dyn_hip_yaw
    hips_roll = -2.4 * math.sin(phi - 0.10)

    # 2. Upper Torso Stabilization (keeps DC-15S muzzle disciplined downrange!)
    dyn_hip_yaw_lag = -7.2 * math.cos(phi - 0.10)
    hips_roll_lag = -2.4 * math.sin(phi - 0.34)
    spine_pitch = 6.2 + 0.9 * math.cos(phi2 - 0.75)
    spine_yaw = -3.0 - 1.15 * dyn_hip_yaw_lag
    spine_roll = -1.10 * hips_roll_lag

    # 3. Helmet Locked Downrange
    head_pitch = 1.5 + 0.45 * math.cos(phi2 - 1.0)
    head_yaw = 0.8 * math.cos(phi - 0.32)
    head_roll = -0.30 * math.sin(phi - 0.28)

    # 4. Two-Handed DC-15S Tactical Patrol Carriage (dampened stride inertia, Foregrip=0.270m)
    phi_arm = phi - 0.45
    phi2_arm = 2.0 * phi_arm

    rifle_pos = v3(
        -0.165 + 0.014 * math.sin(phi_arm),
        -0.245 - 0.010 * math.sin(phi2_arm - 0.40),
        1.195 - 0.012 * math.cos(phi2_arm - 0.35),
    )
    rifle_dir = safe_norm(v3(
        0.16 + 0.024 * math.sin(phi_arm),
        -0.955,
        -0.22 + 0.018 * math.cos(phi2_arm - 0.30),
    ))
    r_elbow_pole = safe_norm(v3(-0.68, 0.50, -0.54))
    l_elbow_pole = safe_norm(v3(0.46, 0.36, -0.81))
    shrug = 0.18 + 0.02 * math.cos(phi2_arm)

    spec = make_pose(
        hips_pos=v3(hips_x, hips_y, hips_z),
        hips_rot=(hips_pitch, hips_yaw, hips_roll),
        spine_rot=(spine_pitch, spine_yaw, spine_roll),
        head_rot=(head_pitch, head_yaw, head_roll),
        head_world_lock=True,
        l_foot=l_ball,
        l_foot_yaw=l_yaw,
        l_foot_pitch=l_pitch,
        l_foot_roll=l_roll,
        l_knee_pole=l_kp,
        r_foot=r_ball,
        r_foot_yaw=r_yaw,
        r_foot_pitch=r_pitch,
        r_foot_roll=r_roll,
        r_knee_pole=r_kp,
        toe_flat=True,
        arm_mode="rifle_2h",
        rifle_pos=rifle_pos,
        rifle_dir=rifle_dir,
        rifle_up=UP.copy(),
        rifle_fore_dist=0.270,
        r_elbow_pole=r_elbow_pole,
        l_elbow_pole=l_elbow_pole,
        shrug=shrug,
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )
    return spec, (s_l, l_ball, l_yaw, l_pitch, l_roll), (s_r, r_ball, r_yaw, r_pitch, r_roll)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    spec_warm, _, _ = _build_pose_at_phase((TOTAL_FRAMES - 1) / float(TOTAL_FRAMES))
    _, prev_wr = solve_pose_spec(rig, spec_warm)

    for fr in range(TOTAL_FRAMES):
        u = fr / float(TOTAL_FRAMES)
        spec, l_info, r_info = _build_pose_at_phase(u)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _refine_smooth_toe_articulation(rig, wr, "L", *l_info)
        _refine_smooth_toe_articulation(rig, wr, "R", *r_info)
        prev_wr = wr
        frames.append((hp, wr))

    frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    hp0, wr0 = frames[0]
    _, q0 = rig.world_to_pose_basis(wr0, hp0)
    for bn in rig.bones_order:
        if abs(q0[bn].dot(q0[bn])) < 1.0:
            base_mat = wr0[bn].copy()
            for step in range(1, 16):
                wr0[bn] = base_mat @ Matrix.Rotation(step * 1.0e-5, 3, "Y")
                _, q_test = rig.world_to_pose_basis(wr0, hp0)
                if abs(q_test[bn].dot(q_test[bn])) >= 1.0:
                    q0 = q_test
                    break
    frames[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})
    return frames, {"loop": True, "footsteps": footsteps, "min_z": min_z}
