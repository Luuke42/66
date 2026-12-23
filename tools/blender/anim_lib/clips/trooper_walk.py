"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_walk (trooper)
501st Phase II Clone Trooper methodical tactical patrol/clearing walk
("March on the Jedi Temple" armored advance, forward-low-ready DC-15S).
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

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

CLIP_NAME = "trooper_walk"
VARIANT = "trooper"

# 64 frames @ 60 FPS = 1.0667s (~112.5 steps/min purposeful armored patrol march)
# Exact quarter-phase symmetry (0, 16, 32, 48, 64), +3.2% vs 62f baseline.
CYCLE_FRAMES = 64
STANCE_DUTY = 0.60
Y_STRIKE = -0.415
Y_TOEOFF = 0.305
HEEL_PIVOT_LEN = 0.152


def _eval_periodic_pchip(
    knots: Sequence[Tuple[float, float]],
    x: float,
    tangent_overrides: Optional[Dict[int, float]] = None,
) -> float:
    """Evaluate a C1 periodic Fritsch-Carlson PCHIP spline over [0, 1)."""
    u = x % 1.0
    m = len(knots)
    xs = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs: List[float] = []
    deltas: List[float] = []
    for i in range(m):
        x_next = xs[i + 1] if i + 1 < m else xs[0] + 1.0
        y_next = ys[i + 1] if i + 1 < m else ys[0]
        h = x_next - xs[i]
        hs.append(h)
        deltas.append((y_next - ys[i]) / h)

    tangents: List[float] = []
    for i in range(m):
        if tangent_overrides and i in tangent_overrides:
            tangents.append(tangent_overrides[i])
            continue
        i_prev = (i - 1) % m
        d0 = deltas[i_prev]
        d1 = deltas[i]
        if d0 * d1 <= 0.0:
            tangents.append(0.0)
        else:
            w1 = 2.0 * hs[i] + hs[i_prev]
            w2 = hs[i] + 2.0 * hs[i_prev]
            tangents.append((w1 + w2) / (w1 / d0 + w2 / d1))

    seg = m - 1
    for i in range(m - 1):
        if xs[i] <= u < xs[i + 1]:
            seg = i
            break
    if u < xs[0]:
        u += 1.0
        seg = m - 1

    x0 = xs[seg]
    y0 = ys[seg]
    y1 = ys[(seg + 1) % m]
    h = hs[seg]
    t = clamp((u - x0) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    m0 = tangents[seg]
    m1 = tangents[(seg + 1) % m]
    return h00 * y0 + h10 * h * m0 + h01 * y1 + h11 * h * m1


def _eval_hermite(
    x0: float, y0: float, m0: float,
    x1: float, y1: float, m1: float,
    x: float,
) -> float:
    """Evaluate a C1 cubic Hermite segment on [x0, x1]."""
    h = x1 - x0
    t = clamp((x - x0) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * y0 + h10 * h * m0 + h01 * y1 + h11 * h * m1


# Periodic C1 PCHIP knot tables for one armored boot over local phase s in [0, 1)
# s = 0.00: heel strike | 0.09..0.42: flat stance | 0.60: toe-off | 0.78: mid-swing
_FOOT_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -14.2),
    (0.09, 0.0),
    (0.42, 0.0),
    (0.51, 10.5),
    (0.60, 23.5),
    (0.66, 20.5),
    (0.77, 1.5),
    (0.89, -10.5),
    (0.96, -14.5),
)

# Smooth C1 forefoot/toe-box pitch: flat on floor through stance & push-off,
# subtle armored sole flex after liftoff, tracking dorsiflexion before heel-strike.
_TOE_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -14.2),
    (0.09, 0.0),
    (0.58, 0.0),
    (0.62, 1.8),
    (0.69, 6.5),
    (0.78, 0.5),
    (0.89, -10.5),
    (0.96, -14.5),
)

_SWING_LIFT_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.000),
    (0.58, 0.000),
    (0.60, 0.000),
    (0.68, 0.066),
    (0.78, 0.084),
    (0.89, 0.056),
    (0.95, 0.026),
    (0.985, 0.005),
)

_FOOT_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -2.0),   # Subtle lateral heel strike
    (0.10, 0.0),    # Flat sole weight acceptance
    (0.42, 0.0),    # Solid flat mid-stance
    (0.56, 1.8),    # Subtle medial forefoot push-off
    (0.77, -1.0),   # Neutral swing clearance
)


def _eval_foot_state(
    local_s: float, side_sign: float
) -> Tuple[Vector, float, float, float, float, Vector]:
    """Compute exact grounded zero-skate boot kinematics for one leg.

    Args:
        local_s: Normalized leg phase in [0, 1), where 0.0 is heel-strike.
        side_sign: +1.0 for Left leg (+X), -1.0 for Right leg (-X).
    """
    s = local_s % 1.0
    pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s)
    toe_pitch = _eval_periodic_pchip(_TOE_PITCH_KNOTS, s)
    v_ground = (Y_TOEOFF - Y_STRIKE) / STANCE_DUTY

    # Zero-skating constant-speed stance travel + C1 Hermite swing with retraction
    if s <= STANCE_DUTY:
        foot_y = Y_STRIKE + v_ground * s
        if pitch < 0.0:
            foot_y -= HEEL_PIVOT_LEN * (1.0 - math.cos(math.radians(-pitch)))
    else:
        foot_y = _eval_hermite(
            STANCE_DUTY, Y_TOEOFF, v_ground,
            1.0, Y_STRIKE, v_ground,
            s,
        )

    # Exact heel clearance on dorsiflexion + crisp armored boot swing lift
    heel_clear_z = HEEL_PIVOT_LEN * math.sin(math.radians(-pitch)) if pitch < 0.0 else 0.0
    swing_lift = _eval_periodic_pchip(_SWING_LIFT_KNOTS, s)
    foot_z = FOOT_SOLE_Z + heel_clear_z + swing_lift

    # Hip-width armored track with gentle outward mid-swing shin clearance
    swing_flare = 0.0
    if s > STANCE_DUTY:
        st = (s - STANCE_DUTY) / (1.0 - STANCE_DUTY)
        swing_flare = math.sin(math.pi * st) ** 2
    foot_x = side_sign * (0.146 + 0.015 * swing_flare)

    foot_yaw = side_sign * (8.5 + 1.8 * swing_flare)
    foot_roll = side_sign * _eval_periodic_pchip(_FOOT_ROLL_KNOTS, s)
    knee_pole = safe_norm(v3(side_sign * (0.19 + 0.04 * swing_flare), -0.97, 0.14))

    return v3(foot_x, foot_y, foot_z), foot_yaw, pitch, toe_pitch, foot_roll, knee_pole


def _apply_smooth_toe_pitch(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    toe_pitch: float,
    foot_roll: float,
) -> None:
    """Apply C1-continuous toe-box pitch so forefoot push-off has zero snap spikes."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    eff_roll = foot_roll * 0.5 if abs(toe_pitch) < 2.0 else foot_roll
    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-eff_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    world_R[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping 501st Clone Trooper tactical patrol walk."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(CYCLE_FRAMES + 1):
        u = (fr % CYCLE_FRAMES) / float(CYCLE_FRAMES)
        ph = 2.0 * math.pi * u

        # Symmetric gait phasing:
        #   u = 0.00: R mid-stance / L mid-swing (clean blend from idle)
        #   u = 0.25: L heel-strike (0.267s)
        #   u = 0.50: L mid-stance / R mid-swing
        #   u = 0.75: R heel-strike (0.800s)
        s_l = (u - 0.25) % 1.0
        s_r = (u - 0.75) % 1.0

        l_foot, l_yaw, l_pitch, l_toe_pitch, l_roll, l_knee = _eval_foot_state(s_l, +1.0)
        r_foot, r_yaw, r_pitch, r_toe_pitch, r_roll, r_knee = _eval_foot_state(s_r, -1.0)

        # --- Hip-led armored center-of-mass trajectory ---
        # Authoritative, tall armored stance (0.950m..0.986m, 3.6cm vertical transfer):
        # cushioned dip through loading response (u~0.29, 0.79), strong vault at mid-stance (u~0.04, 0.54).
        ph_bob = 2.0 * (ph - 2.0 * math.pi * 0.04)
        hips_z = 0.968 + 0.0175 * math.cos(ph_bob) - 0.0020 * math.sin(2.0 * ph_bob)

        # Symmetric lateral weight transfer over the planted stance foot
        hips_x = -0.036 * math.cos(ph - 2.0 * math.pi * 0.03)

        # Subtle double-frequency fore-aft momentum surge
        hips_y = -0.011 * math.sin(ph_bob + 0.35)

        # Pelvic rotations: purposeful forward drive + hip-led yaw + weighted obliquity roll
        hips_pitch = 4.6 + 1.0 * math.cos(ph_bob - 0.40)
        hips_yaw = -4.5 - 5.8 * math.sin(ph)
        hips_roll = 3.1 * math.cos(ph - 2.0 * math.pi * 0.04)

        # --- Progressive vertebral counter-torque ---
        # Bladed 501st armored chest (~-16.5 deg shooting stance) squares the shoulders
        # and brings the support shoulder cleanly forward for a crisp forward-low-ready grip,
        # progressively counter-rotating against hip yaw & roll with realistic inertial lag.
        target_chest_yaw = -16.5 + 1.6 * math.sin(ph - 0.28)
        target_chest_roll = -0.75 * math.cos(ph - 2.0 * math.pi * 0.07)
        spine_pitch = 5.4 + 0.85 * math.cos(ph_bob - 0.80) + 0.45 * math.sin(ph)
        spine_yaw = target_chest_yaw - hips_yaw
        spine_roll = target_chest_roll - hips_roll

        # --- Level helmet tracking & alert corridor sector scan ---
        head_pitch = 2.2 - 0.85 * math.cos(ph_bob - 0.60)
        head_yaw = 3.2 * math.sin(ph - 0.36)
        head_roll = -1.8 + 0.65 * math.cos(ph - 0.42)

        # --- Gimbal-stabilized DC-15S forward-low-ready carriage ---
        # Muzzle sweeps cleanly forward down the patrol lane (~7 deg across, ~16 deg low-ready)
        # projecting a crisp full-length carbine profile with generous chestplate clearance.
        ph_bob_lag = 2.0 * (ph - 2.0 * math.pi * 0.09)
        rifle_z_bob = 0.0095 * math.cos(ph_bob_lag) + 0.0025 * math.sin(ph)
        rifle_x_sway = -0.014 * math.cos(ph - 2.0 * math.pi * 0.06)
        rifle_y_surge = -0.006 * math.sin(ph_bob_lag + 0.25) - 0.005 * math.sin(ph - 0.25)

        rifle_pos = v3(
            -0.118 + rifle_x_sway,
            -0.212 + rifle_y_surge,
            1.258 + rifle_z_bob,
        )
        rifle_dir = safe_norm(v3(
            0.125 + 0.028 * math.sin(ph - 0.30),
            -0.952,
            -0.278 - 0.018 * math.cos(ph_bob_lag),
        ))
        rifle_up = safe_norm(v3(
            -0.055 + 0.018 * math.cos(ph - 0.35),
            0.0,
            1.0,
        ))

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
            l_knee_pole=l_knee,
            r_foot=r_foot,
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=r_knee,
            toe_flat=False,  # Driven by C1 _TOE_PITCH_KNOTS below
            arm_mode="rifle_2h",
            rifle_pos=rifle_pos,
            rifle_dir=rifle_dir,
            rifle_up=rifle_up,
            rifle_fore_dist=0.27,
            r_elbow_pole=v3(-0.64, 0.48, -0.60),
            l_elbow_pole=v3(0.38, 0.32, -0.87),
            shrug=0.22,
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_pitch(rig, wr, "L", l_yaw, l_toe_pitch, l_roll)
        _apply_smooth_toe_pitch(rig, wr, "R", r_yaw, r_toe_pitch, r_roll)
        prev_wr = wr
        frames.append((hp, wr))

    # Guarantee exact mathematical loop closure (0.0 deg loop seam)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    # Exact symmetric physical footstep contacts matching heel-strike / plant
    footsteps = [
        round((0.25 * CYCLE_FRAMES) / FPS, 3),
        round((0.75 * CYCLE_FRAMES) / FPS, 3),
    ]
    if len(detected_fs) == 2 and abs((detected_fs[1] - detected_fs[0]) - 0.5 * (CYCLE_FRAMES / FPS)) < 0.025:
        if abs(detected_fs[0] - footsteps[0]) <= 0.035:
            footsteps = detected_fs

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
    return frames, meta
