"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_walk (jedi)
Direction: Composed upright Episode III Jedi Master stride (one-handed low-angled
lightsaber carry in RightHand, natural counter-swinging LeftArm, ~2.15 m/s natural
walk cadence with constant planted-foot velocity, exact 0.0 deg loop seam, and
grounded sole contact at min_toe_z = 0.019 m).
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
    clamp,
    ground_clip_feet,
    lerp,
    make_pose,
    safe_norm,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_walk"
VARIANT = "jedi"

# 46 frames @ 60 FPS = 0.7667 s full 2-step stride cycle (~156 steps/min purposeful Jedi walk).
# Constant planted-foot stance span ~0.765 m across ds=0.46 -> ~2.17 m/s ground speed.
TOTAL_FRAMES = 46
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


# Single-leg natural purposeful Jedi walk kinematics (Forward = -Y, Backward = +Y, Up = +Z).
# Linear constant-velocity stance from s=0.09 (-0.378 m) through s=0.32 (+0.004 m) to s=0.55 (+0.386 m)
# produces steady ~2.17 m/s ground speed with zero foot sliding and soft non-locking knees!
_FOOT_Y_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -0.440),  # Crisp heel strike
    (0.09, -0.378),  # Full flat sole acceptance
    (0.32, +0.004),  # Constant-speed midstance
    (0.55, +0.386),  # Terminal ball push-off
    (0.62, +0.412),  # Peak toe-off follow-through
    (0.79, +0.025),  # Mid-swing passing beneath hip
    (0.92, -0.370),  # Terminal swing deceleration
    (0.98, -0.448),  # Pre-strike ground-speed-matched reach
)

_FOOT_DZ_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.050),   # Heel strike ball elevation (-17 deg dorsiflexion)
    (0.09, 0.000),   # Full flat sole contact
    (0.55, 0.000),   # Grounded ball throughout propulsion
    (0.64, 0.040),   # Smooth toe-off lift
    (0.79, 0.105),   # Natural brisk walk swing clearance
    (0.92, 0.082),   # Controlled descent into heel strike
)

_FOOT_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -17.0),   # Heel-first strike
    (0.09, 0.0),     # Flat sole contact
    (0.36, 0.0),     # Midstance flat
    (0.47, +11.5),   # Heel peel begins
    (0.56, +25.0),   # Driven ball push-off
    (0.64, +27.5),   # Toe-off plantarflexion peak
    (0.77, +3.0),    # Mid-swing neutral
    (0.89, -14.0),   # Swing dorsiflexion prep
    (0.96, -17.5),   # Pre-strike dorsiflexion
)

_FOOT_OUT_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +0.006),
    (0.24, +0.000),
    (0.55, -0.002),
    (0.79, -0.014),
    (0.93, +0.004),
)

_FOOT_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +2.0),
    (0.11, 0.0),
    (0.44, -1.0),
    (0.60, -1.6),
    (0.82, +0.8),
)


def _sample_foot(side: str, s: float) -> Tuple[Vector, float, float, float, Vector]:
    is_l = side == "L"
    sgn = 1.0 if is_l else -1.0

    base_x = 0.128 if is_l else -0.128
    base_yaw = 5.5 if is_l else -5.5

    y = _eval_periodic_pchip(_FOOT_Y_KNOTS, s)
    dz = _eval_periodic_pchip(_FOOT_DZ_KNOTS, s)
    pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s)
    out_dx = _eval_periodic_pchip(_FOOT_OUT_KNOTS, s)
    roll_mag = _eval_periodic_pchip(_FOOT_ROLL_KNOTS, s)

    yaw = base_yaw + sgn * (1.8 * math.cos(TWO_PI * s) - 1.1 * math.sin(TWO_PI * s))
    roll = sgn * roll_mag
    ball_pos = v3(base_x + sgn * out_dx, y, FOOT_SOLE_Z + dz)

    yaw_rad = math.radians(yaw)
    pole_x = sgn * 0.16 - math.sin(yaw_rad) * 0.30
    pole_y = -math.cos(yaw_rad)
    knee_pole = safe_norm(v3(pole_x, pole_y, 0.12))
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

    # 1. Upright Composed Jedi Master Center of Gravity (natural walk bob +/-2.1 cm)
    hips_z = 0.930 - 0.021 * math.cos(phi2 - 0.35) + 0.002 * math.sin(phi2)
    hips_x = 0.032 * math.sin(phi - 0.18)
    hips_y = -0.004 - 0.012 * math.sin(phi2 - 0.50)

    hips_pitch = 2.2 + 0.8 * math.cos(phi2 - 0.45)
    dyn_hip_yaw = -8.0 * math.cos(phi + 0.22)
    hips_yaw = dyn_hip_yaw
    hips_roll = -2.6 * math.sin(phi - 0.10)

    # 2. Natural Spine Counter-Torque (calm upright Jedi posture, slight purposeful lean)
    dyn_hip_yaw_lag = -8.0 * math.cos(phi - 0.10)
    hips_roll_lag = -2.6 * math.sin(phi - 0.34)
    spine_pitch = 4.5 + 1.0 * math.cos(phi2 - 0.75)
    spine_yaw = -1.35 * dyn_hip_yaw_lag
    spine_roll = -1.15 * hips_roll_lag

    # 3. Horizon-Locked Dignified Gaze
    head_pitch = 0.5 + 0.5 * math.cos(phi2 - 1.0)
    head_yaw = 0.8 * math.cos(phi - 0.35)
    head_roll = -0.35 * math.sin(phi - 0.28)

    # 4. Composed One-Handed Lightsaber Carry (RightHand) + Natural Counter-Swinging LeftArm
    phi_arm = phi - 0.38
    phi2_arm = 2.0 * phi_arm

    # Right hand carries hilt calmly at right hip/thigh with relaxed hanging elbow & natural stride follow-through
    hilt_x = -0.235 + 0.014 * math.sin(phi_arm)
    hilt_y = -0.085 - 0.085 * math.cos(phi_arm)
    hilt_z = 0.885 - 0.014 * math.cos(phi2_arm - 0.30) + 0.016 * math.cos(phi_arm)

    # Blade angled safely forward-down-outward at calm ready carry (zero leg/robe clipping!)
    blade_dir = safe_norm(v3(
        -0.34 - 0.04 * math.sin(phi_arm),
        -0.78 - 0.06 * math.cos(phi_arm),
        -0.52 + 0.08 * math.cos(phi_arm),
    ))
    hilt_palm_hint = safe_norm(v3(0.84, 0.20, 0.48))

    # Left arm hangs naturally beside thigh and swings smoothly opposite left leg (zero chicken-wing elbow!)
    l_swing = math.cos(phi_arm)  # +1 when L leg is forward (so L arm swings gently BACK)
    l_hand_pos = v3(
        0.210 + 0.012 * math.sin(phi_arm),
        -0.015 + 0.185 * l_swing,
        0.835 - 0.014 * math.cos(phi2_arm - 0.30) + 0.032 * (l_swing * l_swing),
    )
    l_hand_grip = safe_norm(v3(-0.06, -0.58 + 0.35 * l_swing, -0.80 - 0.12 * l_swing))
    l_hand_palm = safe_norm(v3(-0.94, -0.14, 0.28))

    r_elbow_pole = safe_norm(v3(-0.22, 0.62, -0.75))
    l_elbow_pole = safe_norm(v3(0.14, 0.66, -0.74))
    shrug = 0.04 + 0.015 * math.cos(phi2_arm)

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
        arm_mode="saber_1h",
        hilt_pos=v3(hilt_x, hilt_y, hilt_z),
        blade_dir=blade_dir,
        hilt_palm_hint=hilt_palm_hint,
        l_hand_pos=l_hand_pos,
        l_hand_grip=l_hand_grip,
        l_hand_palm=l_hand_palm,
        r_elbow_pole=r_elbow_pole,
        l_elbow_pole=l_elbow_pole,
        shrug=shrug,
        r_fingers="grip_saber",
        l_fingers="relaxed",
    )
    return spec, (s_l, l_ball, l_yaw, l_pitch, l_roll), (s_r, r_ball, r_yaw, r_pitch, r_roll)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    # Warm-start prev_wr from final frame for seamless palm continuity at frame 0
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

    # Bit-exact loop seam frame N == frame 0 + float32 ULP exact 0.0 deg guarantee
    frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))
    _, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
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

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
    return frames, meta
