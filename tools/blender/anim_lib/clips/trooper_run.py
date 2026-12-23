"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_run (trooper)
Artistic direction: Weighty 501st Phase II Clone Trooper tactical combat jog
inspired by Tom Clancy's The Division and Star Wars Battlefront II. Features a
true 15-18 degree visual forward combat lean (compensating for the canonical
rig's rest spine curvature), hip-led armored stride cadence, progressive
vertebral counter-torque, horizon-locked helmet tracking, snappy heel-to-ball
drive with smooth ToeBase peel, and a crisp cross-chest two-handed DC-15S carry
with stride-coupled bob and forearm stabilization clear of the chestplate,
pauldrons, and helmet.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    UP,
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

CLIP_NAME = "trooper_run"
VARIANT = "trooper"

# 44 frames at 60 FPS = 0.7333s (0.367s per half-stride, ~164 SPM armored combat jog; +4.8% vs 42f baseline)
TOTAL_FRAMES = 44
STRIDE_PHASE_OFFSET = 0.12  # Frame 0 opens at dynamic R push-off / L forward reach; contacts near f05 & f27


def _eval_periodic_hermite(knots: Sequence[Tuple[float, float]], s: float) -> float:
    """Evaluate a C1-continuous periodic Fritsch-Carlson monotone cubic Hermite spline on s in [0, 1)."""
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


# Armored tactical combat jog gait knots (s=0.00 heel strike, 0.18 midstance, 0.37 toe-off, 0.65 mid-swing)
_FOOT_Y_KNOTS = (
    (0.00, -0.295),  # Snappy heel/midfoot strike beneath driving knee (zero locked-knee over-stride)
    (0.06, -0.170),  # Full armored sole flat & shock absorption loading
    (0.18, +0.045),  # Grounded midstance passing cleanly beneath pelvis
    (0.29, +0.275),  # Late stance ball-of-foot propulsion drive
    (0.37, +0.405),  # Crisp powerful toe-off release
    (0.49, +0.448),  # Athletic trailing extension peak
    (0.65, +0.175),  # Clean mid-swing fold clearing floor & stance calf
    (0.81, -0.175),  # Purposeful forward armored knee drive
    (0.91, -0.328),  # Pre-contact reach prior to active ground-matching pawback
)

_FOOT_Z_KNOTS = (
    (0.00, FOOT_SOLE_Z + 0.024),  # Elevated ball during -11 deg heel strike keeps heel flush on Z=0
    (0.06, FOOT_SOLE_Z),          # Armored boot sole planted flat on floor
    (0.18, FOOT_SOLE_Z),          # Grounded midstance
    (0.29, FOOT_SOLE_Z),          # Grounded ball-of-foot drive as heel lifts
    (0.37, FOOT_SOLE_Z + 0.036),  # Smooth toe-off liftoff
    (0.49, FOOT_SOLE_Z + 0.185),  # Athletic trailing boot fold
    (0.65, FOOT_SOLE_Z + 0.250),  # Peak swing boot clearance
    (0.81, FOOT_SOLE_Z + 0.170),  # Forward drive descent
    (0.91, FOOT_SOLE_Z + 0.078),  # Controlled pre-landing descent
)

_FOOT_PITCH_KNOTS = (
    (0.00, -11.0),  # Crisp dorsiflexion at heel contact
    (0.06, +0.0),   # Armored boot flat on Temple floor
    (0.18, +8.5),   # Rolling forward over ball of foot
    (0.29, +26.0),  # Progressive heel rise during heavy propulsion
    (0.37, +37.0),  # Snappy plantarflexion toe-off
    (0.49, +34.0),  # Follow-through trailing plantarflexion
    (0.65, +15.0),  # Smooth recovery through mid-swing
    (0.81, -3.5),   # Early dorsiflexion preparation
    (0.91, -10.0),  # Poised for next heel contact
)

# Continuous ToeBase peel curve eliminates hard ground-clamp snaps across liftoff
_TOE_FLAT_WEIGHT_KNOTS = (
    (0.00, 0.15),
    (0.06, 1.00),
    (0.27, 1.00),
    (0.37, 0.46),
    (0.48, 0.00),
    (0.92, 0.00),
)


def _sample_leg_state(s: float, side: str) -> Tuple[Vector, float, float, float, Vector, float]:
    """Return (ball_pos, yaw_deg, pitch_deg, roll_deg, knee_pole, toe_flat_weight) for one armored leg."""
    sign = 1.0 if side == "L" else -1.0
    th = 2.0 * math.pi * s

    y = _eval_periodic_hermite(_FOOT_Y_KNOTS, s)
    z = _eval_periodic_hermite(_FOOT_Z_KNOTS, s)
    pitch = _eval_periodic_hermite(_FOOT_PITCH_KNOTS, s)
    toe_w = clamp(_eval_periodic_hermite(_TOE_FLAT_WEIGHT_KNOTS, s), 0.0, 1.0)

    # Athletic armored track width clears thigh plates and knee guards cleanly
    x = sign * (0.160 + 0.015 * math.sin(th - 1.2))
    yaw = sign * (8.0 + 2.2 * math.sin(th - 0.8))
    roll = sign * (1.8 * math.sin(th + 0.4))

    # Forward-aligned anatomical knee tracking (prevents valgus knee collapse)
    knee_out_x = sign * (0.20 + 0.045 * math.sin(th - 1.4))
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
    """Continuously articulate ToeBase flat during stance and peel cleanly across toe-off."""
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


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for idx in range(TOTAL_FRAMES + 1):
        u = (idx % TOTAL_FRAMES) / float(TOTAL_FRAMES)
        s_l = (u - STRIDE_PHASE_OFFSET) % 1.0
        s_r = (s_l + 0.5) % 1.0
        theta = 2.0 * math.pi * s_l  # 0 at L strike, pi at R strike

        # 1. Authoritative hip-led pelvis trajectory (athletic height, weighty midstance absorption -> push-off lift)
        hips_x = 0.025 * math.sin(theta + 0.60)                   # Shifts laterally over stance leg
        hips_y = -0.014 + 0.020 * math.cos(2.0 * theta - 0.80)    # Recoil on strike / forward surge on drive
        hips_z = 0.924 - 0.032 * math.cos(2.0 * theta - 1.75)     # 0.892m midstance load -> 0.956m drive apex

        # 2. Pelvic anterior tilt, hip-led yaw drive, and Trendelenburg weight shift
        #    Compensates for the rig's -7.3 deg backward rest curvature to yield true ~16.3 deg visual lean.
        hips_pitch = 16.0 + 1.8 * math.cos(2.0 * theta - 3.60)
        hips_yaw = -6.0 - 9.5 * math.cos(theta + 0.25)            # L hip drives forward (-yaw) at L strike
        hips_roll = -4.2 * math.sin(theta + 0.60)                 # Unsupported swing hip dips naturally

        # 3. Progressive vertebral counter-torque + athletic ~16.3-degree visual forward combat lean
        spine_pitch = 14.8 + 1.8 * math.cos(2.0 * theta - 1.15)   # True Hips->Neck visual lean ~15.1-17.6 deg
        target_chest_yaw = -12.0 + 5.8 * math.cos(theta - 0.28)   # Bladed rifle platform opposing pelvic yaw
        spine_yaw = target_chest_yaw - hips_yaw
        spine_roll = -hips_roll * 1.12                            # Levels shoulders cleanly over shifting hips

        # 4. Horizon-locked Phase II helmet tracking with subtle vestibular stabilization
        head_pitch = 1.8 + 1.0 * math.cos(2.0 * theta - 1.55)
        head_yaw = 1.5 * math.cos(theta - 0.45)
        head_roll = -1.1 * math.sin(theta + 0.40)

        # 5. Symmetric grounded armored running legs
        l_ball, l_yaw, l_pitch, l_roll, l_kpole, l_toew = _sample_leg_state(s_l, "L")
        r_ball, r_yaw, r_pitch, r_roll, r_kpole, r_toew = _sample_leg_state(s_r, "R")

        # 6. Cross-chest two-handed DC-15S carry with phase-lagged forearm stabilization
        #    Braced compactly ahead of the forward-leaning chestplate and cleanly below the helmet chin.
        rifle_bob_z = -0.022 * math.cos(2.0 * theta - 2.25)       # Damped & phase-lagged vs hips_z
        rifle_pos = v3(
            -0.212 + 0.018 * math.cos(theta - 0.28),
            -0.355 - 0.024 * math.cos(theta - 0.28),
            1.148 + rifle_bob_z + 0.011 * math.cos(theta - 0.36),
        )
        rifle_dir = safe_norm(v3(
            0.87 + 0.045 * math.cos(theta - 0.42),
            -0.47 - 0.045 * math.cos(theta - 0.42),
            -0.13 + 0.048 * math.cos(2.0 * theta - 2.55),
        ))
        r_elbow_pole = safe_norm(v3(
            -0.78,
            0.42 - 0.06 * math.cos(theta - 0.25),
            -0.46,
        ))
        l_elbow_pole = safe_norm(v3(
            0.60,
            0.36 + 0.05 * math.cos(theta - 0.25),
            -0.71,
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
            toe_flat=False,  # Handled continuously below for snap-free ToeBase peel
            arm_mode="rifle_2h",
            rifle_pos=rifle_pos,
            rifle_dir=rifle_dir,
            rifle_up=UP.copy(),
            rifle_fore_dist=0.275,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=0.22,
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_contact(rig, wr, "L", l_yaw, l_pitch, l_roll, l_toew)
        _apply_smooth_toe_contact(rig, wr, "R", r_yaw, r_pitch, r_roll, r_toew)
        prev_wr = wr
        frames.append((hp, wr))

    # Keep robe bones neutral for armored Clone Trooper (no Jedi robe simulation)
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Guarantee bit-exact loop closure across all 69 bones
    if len(frames) > 1:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Uniform cycle grounding guarantees exact FOOT_SOLE_Z contact and physical footstep events
    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
