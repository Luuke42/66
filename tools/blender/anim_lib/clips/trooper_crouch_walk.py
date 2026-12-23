"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_crouch_walk (trooper)
AAA tactical low crouch-walk advancing under blaster fire for the 501st Phase II
Clone Trooper carrying a shouldered DC-15S blaster carbine.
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

CLIP_NAME = "trooper_crouch_walk"
VARIANT = "trooper"


def _build_periodic_pchip(
    knots: Sequence[Tuple[float, float]],
) -> Tuple[List[float], List[float], List[float]]:
    """Build periodic Fritsch-Carlson monotone cubic Hermite (C1 PCHIP) tangents on [0, 1)."""
    ts = [float(k[0]) for k in knots]
    ys = [float(k[1]) for k in knots]
    m = len(ts)
    hs = [
        (ts[i + 1] - ts[i]) if i + 1 < m else (ts[0] + 1.0 - ts[i])
        for i in range(m)
    ]
    deltas = [(ys[(i + 1) % m] - ys[i]) / hs[i] for i in range(m)]
    tangents = [0.0] * m
    for i in range(m):
        p = (i - 1) % m
        dp = deltas[p]
        di = deltas[i]
        if dp * di <= 0.0:
            tangents[i] = 0.0
        else:
            w1 = 2.0 * hs[i] + hs[p]
            w2 = hs[i] + 2.0 * hs[p]
            tangents[i] = (w1 + w2) / (w1 / dp + w2 / di)
    return ts, ys, tangents


def _eval_periodic_pchip(
    curve: Tuple[List[float], List[float], List[float]], s: float
) -> float:
    """Evaluate a periodic Fritsch-Carlson PCHIP curve at normalized phase s in [0, 1)."""
    ts, ys, ds = curve
    m = len(ts)
    s_mod = s % 1.0
    if s_mod < ts[0]:
        i = m - 1
        t0 = ts[i] - 1.0
        t1 = ts[0]
    else:
        i = m - 1
        for k in range(m - 1):
            if ts[k] <= s_mod < ts[k + 1]:
                i = k
                break
        t0 = ts[i]
        t1 = ts[i + 1] if i + 1 < m else ts[0] + 1.0
    h = t1 - t0
    u = clamp((s_mod - t0) / h, 0.0, 1.0)
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = (u3 - 2.0 * u2 + u) * h
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = (u3 - u2) * h
    j = (i + 1) % m
    return h00 * ys[i] + h10 * ds[i] + h01 * ys[j] + h11 * ds[j]


# Single-foot normalized gait cycle curves (s = 0.00 is forward heel-strike,
# stance spans s in [0.00, 0.60] with ~20% double-support overlap, swing spans [0.60, 1.00]).
# Forward direction in canonical armature space is -Y; planted stance moves from -Y to +Y
# at constant linear ground velocity to eliminate foot skating.
_FOOT_Y_CURVE = _build_periodic_pchip([
    (0.00, -0.305),  # Forward heel strike
    (0.11, -0.217),  # Loading response -> flat boot sole (constant ground velocity)
    (0.28, -0.081),  # Mid-stance directly under center of mass
    (0.44, +0.047),  # Terminal stance (heel peel begins)
    (0.57, +0.151),  # Driven push-off peak on ball of boot
    (0.66, +0.165),  # Toe-off release & smooth reversal into forward swing
    (0.79, -0.048),  # Mid-swing advancing forward
    (0.91, -0.240),  # Terminal swing forward reach
])

# Ball-of-foot vertical clearance above grounded sole baseline.
# Stays strictly 0.0 across planted stance [0.00, 0.57], lifts smoothly to 0.019m at s=0.66
# so foot pitch unwinds cleanly to 0 deg before crossing the toe_flat threshold (+0.025m).
_FOOT_LIFT_CURVE = _build_periodic_pchip([
    (0.00, 0.000),  # Heel contact (heel compensation elevates ball automatically)
    (0.11, 0.000),  # Flat sole locked on floor
    (0.28, 0.000),  # Mid-stance planted
    (0.44, 0.000),  # Heel rise, ball planted
    (0.57, 0.000),  # Push-off peak, ball planted
    (0.66, 0.019),  # Toe-off crossover (still <= 0.025m threshold while pitch hits 0 deg)
    (0.79, 0.092),  # Low stealthy mid-swing floor clearance
    (0.89, 0.054),  # Decisive forward carry before strike
    (0.95, 0.018),  # Crisp controlled descent into heel-strike
])

# Foot pitch in degrees (>0 lifts heel for push-off; <0 lifts toe for heel-strike/clearance).
# Crosses 0.0 deg at s=0.66 while lift <= 0.025m -> mathematically seamless ToeBase transition!
_FOOT_PITCH_CURVE = _build_periodic_pchip([
    (0.00, -13.0),  # Deliberate heel-first contact (dorsiflexed)
    (0.11,   0.0),  # Full flat boot contact (controlled heel-to-ball roll)
    (0.28,   0.0),  # Stable flat mid-stance
    (0.44, +10.0),  # Controlled heel peel
    (0.57, +24.5),  # Driven ball-of-foot push-off
    (0.66,   0.0),  # Smooth ankle dorsiflexion unwinding at toe-off
    (0.79,  -8.0),  # Dorsiflexed low swing clearance
    (0.91, -13.5),  # Cocked heel preparing for silent placement
])

# Subtle outward lateral swing clearance (meters, >0 pushes foot outward away from midline)
_FOOT_OUT_CURVE = _build_periodic_pchip([
    (0.00, -0.010),  # Focused stride line on heel-strike
    (0.28, -0.004),  # Stable mid-stance base
    (0.57, +0.006),  # Braced rear push-off
    (0.79, +0.034),  # Outward swing arc so knee/thigh track cleanly outside torso
    (0.91, +0.008),  # Pulling back onto stride track before contact
])

# Subtle foot yaw modulation around base turnout (degrees, >0 turns outward)
_FOOT_YAW_MOD_CURVE = _build_periodic_pchip([
    (0.00, -2.0),
    (0.28,  0.0),
    (0.57, +4.0),
    (0.79, +4.5),
    (0.91, -1.0),
])


def _heel_ground_comp(ball_to_ankle: Vector, pitch_deg: float) -> float:
    """Extra ball height needed when dorsiflexed (pitch < 0) so heel touches Z=0 without sinking."""
    if pitch_deg >= 0.0:
        return 0.0
    rad = math.radians(pitch_deg)
    ankle_dz = ball_to_ankle.y * math.sin(rad) + ball_to_ankle.z * math.cos(rad)
    return max(0.0, ball_to_ankle.z - ankle_dz)


def build(
    rig: RigInfo, mixamo: MixamoCache
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping tactical crouch-walk clip for the 501st Clone Trooper."""
    n_frames = 60  # 1.000s deliberate armored stealth-advance cadence (30f per stride)
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Offset phase origin so frame 0 starts at Left mid-stance / Right mid-swing:
    # Right heel-strike occurs at u=0.25 (0.25s), Left heel-strike at u=0.75 (0.75s).
    # Both physical contacts fire cleanly inside ground_clip_feet's detection window.
    left_phase_offset = 0.25
    right_phase_offset = 0.75

    prev_wr = None
    for fr in range(n_frames + 1):
        u = (fr % n_frames) / float(n_frames)
        s_l = (u + left_phase_offset) % 1.0
        s_r = (u + right_phase_offset) % 1.0

        # Fundamental gait harmonics aligned to Left mid-stance at u=0.00, Right at u=0.50.
        ph = 2.0 * math.pi * u

        # Evaluate Left & Right foot trajectories from periodic C1 PCHIP curves.
        # Apply subtle anatomical bladed-pelvis fore-aft compensation (-2.4cm L, +1.4cm R)
        # so both strides display equally powerful silhouettes and balanced knee clearance.
        l_y = _eval_periodic_pchip(_FOOT_Y_CURVE, s_l) - 0.024
        l_lift = _eval_periodic_pchip(_FOOT_LIFT_CURVE, s_l)
        l_pitch = _eval_periodic_pchip(_FOOT_PITCH_CURVE, s_l)
        l_out = _eval_periodic_pchip(_FOOT_OUT_CURVE, s_l)
        l_yaw_mod = _eval_periodic_pchip(_FOOT_YAW_MOD_CURVE, s_l)
        l_z = FOOT_SOLE_Z + l_lift + _heel_ground_comp(rig.l_ball_to_ankle, l_pitch)

        r_y = _eval_periodic_pchip(_FOOT_Y_CURVE, s_r) + 0.014
        r_lift = _eval_periodic_pchip(_FOOT_LIFT_CURVE, s_r)
        r_pitch = _eval_periodic_pchip(_FOOT_PITCH_CURVE, s_r)
        r_out = _eval_periodic_pchip(_FOOT_OUT_CURVE, s_r)
        r_yaw_mod = _eval_periodic_pchip(_FOOT_YAW_MOD_CURVE, s_r)
        r_z = FOOT_SOLE_Z + r_lift + _heel_ground_comp(rig.r_ball_to_ankle, r_pitch)

        # Wide armored tactical stance base keeping knees tracking cleanly outside torso
        l_x = +0.208 + l_out
        r_x = -0.208 - r_out
        l_yaw = +12.0 + l_yaw_mod
        r_yaw = -16.0 - r_yaw_mod

        # Normalized swing factor (0 on ground, 1 at peak mid-swing) for dynamic knee splay
        l_swing = clamp(l_lift / 0.092, 0.0, 1.0)
        r_swing = clamp(r_lift / 0.092, 0.0, 1.0)

        # Outward tactical knee poles so thighs track cleanly outside ribcage, chestplate & rifle
        l_knee_pole = safe_norm(v3(+0.48 + 0.10 * l_swing, -0.94, 0.14))
        r_knee_pole = safe_norm(v3(-0.50 - 0.10 * r_swing, -0.93, 0.14))

        # Compact low stealth pelvis: minimal 2.4cm gliding vertical bob so sightline stays locked.
        # Lowest dip absorbs weight right after each heel strike (u=0.31, 0.81);
        # subtle crest at mid-stance passing (u=0.06, 0.56).
        bob_phase = 2.0 * ph - 0.38
        h_z = 0.644 + 0.012 * math.cos(bob_phase)
        # Lateral weight transfer OVER the supporting foot (+X when Left supports at u=0.0,
        # -X when Right supports at u=0.5), slightly phase-leading into loading response.
        h_x = +0.045 * math.cos(ph - 0.18)
        # Subtle forward pelvic surge driven by rear push-off
        h_y = 0.032 - 0.013 * math.sin(bob_phase)

        # Hip-led kinetic chain: pelvis drives each forward step & lists slightly on swing side.
        # Right leg advancing (u=0.0->0.25) turns Right hip forward -> yaw increases (+).
        # Left leg advancing (u=0.5->0.75) turns Left hip forward -> yaw decreases (-).
        hip_pitch = 19.0 - 1.8 * math.cos(bob_phase)
        hip_yaw = -17.0 + 7.2 * math.sin(ph + 0.22)
        hip_roll = -3.8 * math.cos(ph - 0.10)

        # Progressive vertebral counter-torque (Spine/Spine1/Spine2) isolates upper torso & rifle
        # smoothly downrange with natural kinematic lag (~0.22 rad) for weighty armor inertia.
        spine_pitch = 16.0 + 1.2 * math.cos(bob_phase - 0.25)
        spine_yaw = -7.5 - 6.4 * math.sin(ph + 0.02)
        spine_roll = +3.4 * math.cos(ph - 0.28)

        # Horizon-locked helmet tracking downrange with crisp cheek-weld tilt onto stock
        head_pitch = 3.5 + 0.9 * math.cos(bob_phase - 0.35)
        head_yaw = -1.5 + 1.5 * math.sin(ph - 0.22)
        head_roll = -4.8 - 0.8 * math.cos(ph - 0.22)

        # Stabilized DC-15S blaster carbine tucked firmly in shoulder pocket:
        # clears helmet chin above, chestplate behind, and pumping thighs below.
        # rifle_dir includes exact (-0.042 X, +0.052 Z) compensation for rifle_2h hand offset
        # so the barrel aims clean and level downrange in 3/4 view.
        rifle_pos = v3(
            -0.152 + h_x * 0.50 + 0.005 * math.sin(ph),
            -0.338 - 0.008 * math.sin(bob_phase - 0.32),
            h_z + 0.354 - 0.007 * math.cos(bob_phase - 0.35),
        )
        rifle_dir = safe_norm(v3(
            -0.042 + 0.015 * math.sin(ph - 0.20),
            -0.996,
            +0.052 + 0.010 * math.cos(bob_phase - 0.42),
        ))
        rifle_up = safe_norm(v3(0.055, 0.0, 1.0))

        # Disciplined CQB elbow poles opening clean silhouette clearance around chestplate & thighs
        r_elbow_pole = safe_norm(v3(-0.54, 0.36, -0.76))
        l_elbow_pole = safe_norm(v3(0.42, 0.20, -0.88))

        spec = make_pose(
            hips_pos=v3(h_x, h_y, h_z),
            hips_rot=(hip_pitch, hip_yaw, hip_roll),
            spine_rot=(spine_pitch, spine_yaw, spine_roll),
            head_rot=(head_pitch, head_yaw, head_roll),
            head_world_lock=True,
            l_foot=v3(l_x, l_y, l_z),
            l_foot_yaw=l_yaw,
            l_foot_pitch=l_pitch,
            l_foot_roll=0.0,
            l_knee_pole=l_knee_pole,
            r_foot=v3(r_x, r_y, r_z),
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=0.0,
            r_knee_pole=r_knee_pole,
            toe_flat=True,
            arm_mode="rifle_2h",
            rifle_pos=rifle_pos,
            rifle_dir=rifle_dir,
            rifle_up=rifle_up,
            rifle_fore_dist=0.27,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=0.26 + 0.025 * math.cos(bob_phase - 0.20),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Exact 0.0 deg periodic seam lock
    frames[-1] = (
        frames[0][0].copy(),
        {k: v.copy() for k, v in frames[0][1].items()},
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    _, footsteps = ground_clip_feet(rig, frames, mode="min_floor")
    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
    return frames, meta
