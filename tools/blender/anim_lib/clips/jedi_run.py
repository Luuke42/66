"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_run (jedi)
Artistic direction: Purposeful agile Ghost of Tsushima / Jedi: Survivor combat run
with athletic forward lean, hip-led kinetic chain, spine counter-torque, horizon-locked
head tracking, arm-carried diagonal saber guard, grounded heel-to-toe stride push-off,
and clean flowing robe clearance.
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
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_run"
VARIANT = "jedi"

# 42 frames at 60 FPS = 0.700s (0.350s per half-stride, ~171 SPM athletic combat run)
TOTAL_FRAMES = 42
STRIDE_PHASE_OFFSET = 0.14  # Left foot strike at ~f06, right at ~f27


def _eval_periodic_hermite(knots: Sequence[Tuple[float, float]], s: float) -> float:
    """Evaluate a C1-continuous periodic monotone-safe cubic Hermite curve on s in [0, 1)."""
    s = s % 1.0
    n = len(knots)
    xs = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs: List[float] = []
    ds: List[float] = []
    for i in range(n):
        j = (i + 1) % n
        h = (xs[j] - xs[i]) if j > i else (xs[j] + 1.0 - xs[i])
        hs.append(h)
        ds.append((ys[j] - ys[i]) / h)

    # Fritsch-Carlson monotone tangents preserve flat floor contact with zero overshoot
    ms: List[float] = []
    for i in range(n):
        d_prev = ds[(i - 1) % n]
        d_next = ds[i]
        if d_prev * d_next <= 0.0:
            ms.append(0.0)
        else:
            h_prev = hs[(i - 1) % n]
            h_next = hs[i]
            w1 = 2.0 * h_next + h_prev
            w2 = h_next + 2.0 * h_prev
            ms.append((w1 + w2) / (w1 / d_prev + w2 / d_next))

    seg = n - 1
    for i in range(n - 1):
        if xs[i] <= s < xs[i + 1]:
            seg = i
            break
    if s < xs[0]:
        seg = n - 1

    x0 = xs[seg]
    h = hs[seg]
    dt = (s - x0) if s >= x0 else (s + 1.0 - x0)
    t = clamp(dt / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t

    y0 = ys[seg]
    y1 = ys[(seg + 1) % n]
    m0 = ms[seg] * h
    m1 = ms[(seg + 1) % n] * h

    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * y0
        + (t3 - 2.0 * t2 + t) * m0
        + (-2.0 * t3 + 3.0 * t2) * y1
        + (t3 - t2) * m1
    )


# Single-leg biomechanical running gait knots (s=0.0 contact, 0.16 midstance, 0.35 toe-off, 0.64 mid-swing)
_FOOT_Y_KNOTS = (
    (0.00, -0.305),  # Athletic midfoot/heel contact ahead of COM
    (0.06, -0.170),  # Foot flat & shock absorption loading
    (0.16, +0.050),  # Midstance passing cleanly beneath pelvis
    (0.27, +0.285),  # Late stance propulsion drive
    (0.35, +0.425),  # Long explosive toe-off push-off
    (0.48, +0.468),  # Early flight trailing extension peak
    (0.64, +0.185),  # Compact mid-swing fold clearing rear robe
    (0.80, -0.175),  # Athletic forward knee drive
    (0.91, -0.340),  # Pre-contact reach before active pawback
)

_FOOT_Z_KNOTS = (
    (0.00, FOOT_SOLE_Z + 0.014),  # Initial heel/midfoot touch
    (0.05, FOOT_SOLE_Z),          # Planted flat on sole
    (0.16, FOOT_SOLE_Z),          # Grounded midstance
    (0.27, FOOT_SOLE_Z),          # Grounded ball-of-foot push-off
    (0.35, FOOT_SOLE_Z + 0.036),  # Smooth toe-off liftoff
    (0.48, FOOT_SOLE_Z + 0.195),  # Progressive trailing knee-fold rise
    (0.64, FOOT_SOLE_Z + 0.265),  # Peak swing foot clearance
    (0.80, FOOT_SOLE_Z + 0.185),  # Forward drive descent
    (0.91, FOOT_SOLE_Z + 0.078),  # Controlled pre-landing descent
)

_FOOT_PITCH_KNOTS = (
    (0.00, -11.5),  # Crisp dorsiflexion at strike
    (0.06, -0.5),   # Sole flat on floor
    (0.16, +9.0),   # Rolling smoothly forward over ball
    (0.27, +27.5),  # Progressive heel rise during propulsion
    (0.35, +39.0),  # Full plantarflexion toe-off
    (0.48, +36.0),  # Follow-through plantarflexion matching shin fold
    (0.64, +15.5),  # Recovering smoothly toward neutral
    (0.80, -3.5),   # Early dorsiflexion prep
    (0.91, -10.5),  # Poised for contact
)

# Smooth 8-frame toe unbend across liftoff keeps ToeBase angular step ultra-smooth at 60 FPS
_TOE_FLAT_WEIGHT_KNOTS = (
    (0.00, 0.25),
    (0.05, 1.00),
    (0.24, 1.00),
    (0.35, 0.45),
    (0.45, 0.00),
    (0.92, 0.00),
)


def _sample_leg_state(s: float, side: str) -> Tuple[Vector, float, float, float, Vector, float]:
    """Return (ball_pos, yaw_deg, pitch_deg, roll_deg, knee_pole, toe_flat_weight) for one leg."""
    sign = 1.0 if side == "L" else -1.0
    th = 2.0 * math.pi * s

    y = _eval_periodic_hermite(_FOOT_Y_KNOTS, s)
    z = _eval_periodic_hermite(_FOOT_Z_KNOTS, s)
    pitch = _eval_periodic_hermite(_FOOT_PITCH_KNOTS, s)
    toe_w = clamp(_eval_periodic_hermite(_TOE_FLAT_WEIGHT_KNOTS, s), 0.0, 1.0)

    # Athletic running track width with natural slight external toe-out
    x = sign * (0.145 + 0.018 * math.sin(th - 1.2))
    yaw = sign * (7.5 + 2.5 * math.sin(th - 0.8))
    roll = sign * (2.0 * math.sin(th + 0.4))

    # Forward-aligned anatomical knee tracking (prevents valgus collapse)
    knee_out_x = sign * (0.19 + 0.05 * math.sin(th - 1.4))
    knee_pole = safe_norm(v3(knee_out_x, -1.0, 0.14))

    return v3(x, y, z), yaw, pitch, roll, knee_pole, toe_w


def _apply_smooth_toe_contact(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    foot_roll_deg: float,
    toe_flat_weight: float,
) -> None:
    """Continuously articulate ToeBase flat on the floor during stance/push-off with zero snap."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    effective_pitch = foot_pitch_deg * (1.0 - toe_flat_weight) if foot_pitch_deg > 0.0 else foot_pitch_deg
    effective_roll = foot_roll_deg * (1.0 - 0.5 * toe_flat_weight)
    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-effective_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(effective_pitch), 3, "X")
    )
    world_R[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def _refine_robe_run_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Part front robe panels cleanly outward around striding thighs/tunic and stream rear panels back."""
    n = len(frames)
    for i in range(n):
        u = (i % (n - 1)) / float(max(1, n - 1))
        s_l = (u - STRIDE_PHASE_OFFSET) % 1.0
        s_r = (s_l + 0.5) % 1.0
        th_l = 2.0 * math.pi * s_l
        th_r = 2.0 * math.pi * s_r
        _, wr = frames[i]

        # Smooth thigh-drive weighting (peaks as each knee drives forward through contact)
        l_drive = 0.5 * (1.0 + math.cos(th_l + 0.30))
        r_drive = 0.5 * (1.0 + math.cos(th_r + 0.30))

        # Part RobeFrontL/R cleanly outward & forward so inner beige tunic and striding boots stay unclipped
        fl_extra = (
            Matrix.Rotation(math.radians(-10.0 - 6.0 * l_drive), 3, "X")
            @ Matrix.Rotation(math.radians(-17.0 - 5.5 * l_drive), 3, "Z")
        )
        fr_extra = (
            Matrix.Rotation(math.radians(-10.0 - 6.0 * r_drive), 3, "X")
            @ Matrix.Rotation(math.radians(+17.0 + 5.5 * r_drive), 3, "Z")
        )
        # Stream rear panels dynamically back and wide away from trailing boots
        bl_extra = (
            Matrix.Rotation(math.radians(+10.5 + 4.5 * r_drive), 3, "X")
            @ Matrix.Rotation(math.radians(-5.5), 3, "Z")
        )
        br_extra = (
            Matrix.Rotation(math.radians(+10.5 + 4.5 * l_drive), 3, "X")
            @ Matrix.Rotation(math.radians(+5.5), 3, "Z")
        )

        wr["RobeFrontL"] = wr["RobeFrontL"] @ fl_extra
        wr["RobeFrontR"] = wr["RobeFrontR"] @ fr_extra
        wr["RobeBackL"] = wr["RobeBackL"] @ bl_extra
        wr["RobeBackR"] = wr["RobeBackR"] @ br_extra

    # 1-pass circular 3-tap quaternion smoothing on robe panels removes asymmetric cloth push steps
    period = n - 1
    if period >= 3:
        for rb in ("RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR"):
            qs = [frames[i][1][rb].to_quaternion().normalized() for i in range(period)]
            smoothed_r: List[Matrix] = []
            for i in range(period):
                q_prev = qs[(i - 1) % period]
                q_cur = qs[i]
                q_next = qs[(i + 1) % period]
                if q_prev.dot(q_cur) < 0.0:
                    q_prev = -q_prev
                if q_next.dot(q_cur) < 0.0:
                    q_next = -q_next
                q_mid = q_prev.slerp(q_next, 0.5)
                if q_mid.dot(q_cur) < 0.0:
                    q_mid = -q_mid
                smoothed_r.append(q_cur.slerp(q_mid, 0.35).to_matrix())
            for i in range(period):
                frames[i][1][rb] = smoothed_r[i]
            frames[-1][1][rb] = smoothed_r[0].copy()


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for idx in range(TOTAL_FRAMES + 1):
        u = (idx % TOTAL_FRAMES) / float(TOTAL_FRAMES)
        s_l = (u - STRIDE_PHASE_OFFSET) % 1.0
        s_r = (s_l + 0.5) % 1.0
        theta = 2.0 * math.pi * s_l  # 0 at L strike, pi at R strike

        # 1. Grounded hip-led pelvis trajectory (springy midstance compression -> flight lift)
        hips_x = 0.028 * math.sin(theta + 0.62)  # +X (left) over L midstance
        hips_y = -0.015 + 0.022 * math.cos(2.0 * theta - 0.85)  # Subtle loading recoil / push-off surge
        hips_z = 0.904 - 0.036 * math.cos(2.0 * theta - 1.80)   # Lowest 0.868 at midstance, apex 0.940 at flight

        # 2. Fluid hip yaw, anterior athletic tilt, and Trendelenburg pelvis roll
        hips_pitch = 11.5 + 2.5 * math.cos(2.0 * theta - 3.70)
        hips_yaw = -11.0 * math.cos(theta + 0.25)               # L hip drives forward (-yaw) at L strike
        hips_roll = -5.0 * math.sin(theta + 0.62)               # Unsupported swing hip drops cleanly

        # 3. Spine forward combat lean (~23.5 deg total) + phase-lagged counter-torque
        spine_pitch = 12.0 + 2.2 * math.cos(2.0 * theta - 1.20)
        target_chest_yaw = -3.5 + 8.5 * math.cos(theta - 0.20)  # R shoulder drives forward with L stride
        spine_yaw = target_chest_yaw - hips_yaw
        spine_roll = -hips_roll * 1.15

        # 4. Horizon-locked head tracking with subtle organic stabilization
        head_pitch = 2.2 + 1.2 * math.cos(2.0 * theta - 1.50)
        head_yaw = 1.5 * math.cos(theta - 0.50)
        head_roll = -1.0 * math.sin(theta + 0.45)

        # 5. Symmetric athletic running legs
        l_ball, l_yaw, l_pitch, l_roll, l_kpole, l_toew = _sample_leg_state(s_l, "L")
        r_ball, r_yaw, r_pitch, r_roll, r_kpole, r_toew = _sample_leg_state(s_r, "R")

        # 6. Right arm: agile arm-carried diagonal saber guard with weighted wrist follow-through
        arm_bob_z = -0.026 * math.cos(2.0 * theta - 2.35)
        hilt_pos = v3(
            -0.285 + 0.030 * math.cos(theta - 0.22),
            -0.295 - 0.080 * math.cos(theta - 0.22),
            1.020 + 0.032 * math.cos(theta - 0.34) + arm_bob_z,
        )
        blade_dir = safe_norm(v3(
            -0.60 - 0.07 * math.cos(theta - 0.68),
            -0.46 - 0.14 * math.cos(theta - 0.68),
            +0.64 + 0.075 * math.cos(2.0 * theta - 2.95) - 0.05 * math.cos(theta - 0.68),
        ))
        hilt_palm_hint = safe_norm(v3(
            0.84,
            -0.24 + 0.08 * math.cos(theta - 0.68),
            0.48,
        ))
        r_elbow_pole = safe_norm(v3(
            -0.48,
            0.64 - 0.08 * math.cos(theta - 0.28),
            -0.60,
        ))

        # 7. Left arm: compact tucked athletic counter-pump (clean shoulder/sleeve drape across full cycle)
        l_hand_pos = v3(
            0.295 - 0.018 * math.cos(theta - 0.22),
            -0.185 + 0.125 * math.cos(theta - 0.22),
            0.975 - 0.045 * math.cos(theta - 0.36) + arm_bob_z,
        )
        l_hand_grip = safe_norm(v3(
            -0.14,
            -0.46 - 0.14 * math.cos(theta - 0.55),
            0.88,
        ))
        l_hand_palm = safe_norm(v3(-0.92, -0.18, -0.34))
        l_elbow_pole = safe_norm(v3(
            0.38,
            0.68 + 0.06 * math.cos(theta - 0.25),
            -0.62,
        ))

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
            l_knee_pole=l_kpole,
            r_foot=r_ball,
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=r_kpole,
            toe_flat=False,  # Handled continuously below for snap-free toe-off roll
            arm_mode="saber_1h",
            hilt_pos=hilt_pos,
            blade_dir=blade_dir,
            hilt_palm_hint=hilt_palm_hint,
            r_elbow_pole=r_elbow_pole,
            l_hand_pos=l_hand_pos,
            l_hand_grip=l_hand_grip,
            l_hand_palm=l_hand_palm,
            l_elbow_pole=l_elbow_pole,
            shrug=0.17,
            r_fingers="grip_saber",
            l_fingers="relaxed",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_contact(rig, wr, "L", l_yaw, l_pitch, l_roll, l_toew)
        _apply_smooth_toe_contact(rig, wr, "R", r_yaw, r_pitch, r_roll, r_toew)
        prev_wr = wr
        frames.append((hp, wr))

    # Dynamic secondary cloth + clean outward parting around striding thighs/tunic
    simulate_robe_bones(rig, frames, loop=True, enable_robe=True, air_updraft=2.5, wind_back=26.0)
    _refine_robe_run_clearance(rig, frames)

    # Guarantee bit-exact loop closure across all 69 bones after cloth pass
    if len(frames) > 1:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Uniform cycle grounding guarantees exact FOOT_SOLE_Z contact & symmetric footstep timestamps
    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
