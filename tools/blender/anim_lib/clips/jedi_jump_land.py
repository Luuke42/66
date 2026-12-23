"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_land (jedi)
Weighty shock-absorbing Force landing into composed Chudan combat guard:
  - f00 -> f05 (0.00s -> 0.08s): Asymmetric forefoot-to-heel touchdown with real
                                 downward fall momentum; lead heel rolls cleanly flat
                                 while rear forefoot stamps in at 0.05s.
  - f05 -> f11 (0.08s -> 0.18s): Deep athletic knee/hip compression (hip nadir f09 at
                                 0.555m, progressive spine/head/arm follow-through at
                                 f10-f11); torso hinges forward with left-dipping roll
                                 and counter-torque yaw so open left palm skims low
                                 outside the lead knee for Force balance while right
                                 saber sweeps cleanly out-right-up clearing floor/robe.
  - f11 -> f27 (0.18s -> 0.45s): Hip-led elastic rebound with vertebral counter-torque
                                 uncoil; saber arcs smoothly forward-around right flank
                                 while left hand rises in an unbroken curve onto the
                                 exact collinear lower-hilt socket (PALM_AXIS_OFFSET).
  - f27 -> f36 (0.45s -> 0.60s): Elastic buoyant crest (f30) and composed martial settle
                                 into canonical Chudan ready stance matching jedi_idle_ready.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    ROBE_BONES,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    lerp,
    safe_norm,
    slerp_mat3,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_jump_land"
VARIANT = "jedi"

# 36 frames @ 60 FPS = 0.6000 s (+12.5% vs 32f baseline, within +/-15% budget)
TOTAL_FRAMES = 36

# Exact collinear two-handed lightsaber grip geometry (matches hilt_guardian on RightHand +X)
HILT_GRIP_SEP = 0.132
PALM_AXIS_OFFSET = 0.050  # Compensates opposing RightHand/LeftHand +Z palm offsets (2 * 0.025 m)


def _eval_hermite(knots: Sequence[Tuple[float, float, float]], fr: float) -> float:
    """Evaluate a C1-smooth cubic Hermite spline from (frame, value, slope_per_frame) knots."""
    if fr <= knots[0][0]:
        return knots[0][1]
    if fr >= knots[-1][0]:
        return knots[-1][1]
    for i in range(len(knots) - 1):
        t0, p0, m0 = knots[i]
        t1, p1, m1 = knots[i + 1]
        if fr <= t1:
            dt = max(1e-6, t1 - t0)
            u = (fr - t0) / dt
            u2 = u * u
            u3 = u2 * u
            h00 = 2.0 * u3 - 3.0 * u2 + 1.0
            h10 = u3 - 2.0 * u2 + u
            h01 = -2.0 * u3 + 3.0 * u2
            h11 = u3 - u2
            return h00 * p0 + h10 * (m0 * dt) + h01 * p1 + h11 * (m1 * dt)
    return knots[-1][1]


def _eval_vec3(
    kx: Sequence[Tuple[float, float, float]],
    ky: Sequence[Tuple[float, float, float]],
    kz: Sequence[Tuple[float, float, float]],
    fr: float,
) -> Vector:
    return v3(_eval_hermite(kx, fr), _eval_hermite(ky, fr), _eval_hermite(kz, fr))


def _smootherstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _lag_time(fr: float, lag_frames: float) -> float:
    """Strictly monotonic C-infinity kinetic-chain phase lag peaking near impact/rebound (f12).

    Maps 0 -> 0 and TOTAL_FRAMES -> TOTAL_FRAMES with positive derivative everywhere so
    no bone ever freezes on duplicate boundary frames while upper segments trail the
    pelvis organically through shock absorption and elastic uncoil.
    """
    u = clamp(fr / float(TOTAL_FRAMES), 0.0, 1.0)
    bump = 6.75 * u * (1.0 - u) * (1.0 - u)  # Exact peak = 1.0 at u = 1/3 (frame 12)
    return clamp(fr - lag_frames * bump, 0.0, float(TOTAL_FRAMES))


def _soft_reach_target(
    sh_pos: Vector, target: Vector, max_len: float, soft_frac: float = 0.86, hard_frac: float = 0.92
) -> Vector:
    """C-infinity radial cushion preventing full-extension IK elbow lock & pop spikes."""
    vec = target - sh_pos
    dist = vec.length
    soft_d = max_len * soft_frac
    if dist <= soft_d or dist < 1e-6:
        return target
    headroom = max_len * (hard_frac - soft_frac)
    clamped_d = soft_d + headroom * math.tanh((dist - soft_d) / max(1e-5, headroom))
    return sh_pos + (vec / dist) * clamped_d


# ---------------------------------------------------------------------------
# Biomechanical Spline Tracks (frame, value, slope_per_frame)
# ---------------------------------------------------------------------------

# 1. Hips position: enters with downward fall velocity, plunges 36cm into deep athletic
#    shock absorption at f09 (0.555m), drives elastically to buoyant crest at f30 (0.955m),
#    and exhales calmly into canonical Chudan ready (0.942m) at f36.
_HIPS_X = (
    (0.0,  0.008,  0.0005),
    (5.0,  0.012,  0.0008),
    (9.0,  0.014,  0.0000),
    (18.0, 0.012, -0.0004),
    (28.0, 0.012, -0.0008),
    (36.0, 0.004, -0.0004),
)
_HIPS_Y = (
    (0.0, -0.022,  0.0065),
    (5.0,  0.006,  0.0040),
    (9.0,  0.016,  0.0000),
    (18.0,-0.018, -0.0030),
    (28.0,-0.016,  0.0012),
    (36.0,-0.004,  0.0005),
)
_HIPS_Z = (
    (0.0,  0.915, -0.0520),
    (4.0,  0.702, -0.0445),
    (9.0,  0.555,  0.0000),
    (16.0, 0.715,  0.0305),
    (25.0, 0.912,  0.0125),
    (30.0, 0.955,  0.0000),
    (36.0, 0.942, -0.0010),
)

# 2. Hips rotation (pitch_fwd, yaw_left, roll) in degrees
#    Note: in core.py char_rot_matrix, negative roll banks the torso toward +X (LEFT shoulder dips low!).
_HIPS_PITCH = (
    (0.0,  13.0,  3.10),
    (5.0,  27.0,  2.10),
    (9.0,  32.5,  0.00),
    (17.0, 17.5, -1.85),
    (28.0,  5.6, -0.35),
    (36.0,  4.4, -0.06),
)
_HIPS_YAW = (
    (0.0, -12.0, -1.25),
    (5.0, -18.5, -0.95),
    (9.0, -21.5,  0.00),
    (17.0,-16.5,  0.85),
    (28.0,-11.8, -0.18),
    (36.0,-13.5, -0.08),
)
_HIPS_ROLL = (
    (0.0,  -0.6, -0.42),
    (5.0,  -2.6, -0.30),
    (9.0,  -3.6,  0.00),
    (17.0, -1.8,  0.22),
    (28.0, -0.6, -0.02),
    (36.0, -0.8,  0.00),
)

# 3. Spine chain rotation relative to Hips (distributed progressively across Spine/1/2)
#    Deep forward hinge + strong left counter-torque yaw against right-coiling pelvis,
#    plus gentle left-dipping roll so the left shoulder lowers naturally toward the floor!
_SPINE_PITCH = (
    (0.0,  13.5,  2.45),
    (5.0,  25.5,  1.80),
    (9.5,  31.5,  0.00),
    (17.0, 17.5, -1.55),
    (28.0,  8.0, -0.22),
    (36.0,  7.3, -0.04),
)
_SPINE_YAW = (
    (0.0,   4.5,  1.45),
    (5.0,  13.0,  1.35),
    (9.5,  18.0,  0.00),
    (17.0, 11.8, -0.75),
    (28.0,  6.8,  0.10),
    (36.0,  7.7,  0.04),
)
_SPINE_ROLL = (
    (0.0,  -0.4, -0.55),
    (5.0,  -3.2, -0.40),
    (9.5,  -4.6,  0.00),
    (17.0, -1.6,  0.34),
    (28.0,  0.6,  0.03),
    (36.0,  0.8,  0.01),
)

# 4. World-horizon-locked Head tracking (subtle shock bob with ~2.2f lag, eyes level on threat)
_HEAD_PITCH = (
    (0.0,   6.0,  0.80),
    (5.0,   9.4,  0.48),
    (10.0, 11.0,  0.00),
    (18.0,  5.5, -0.68),
    (29.0,  1.1,  0.04),
    (36.0,  1.4,  0.02),
)
_HEAD_YAW = (
    (0.0,   0.2,  0.25),
    (9.5,   2.2,  0.00),
    (20.0,  0.8, -0.10),
    (36.0,  0.5,  0.00),
)
_HEAD_ROLL = (
    (0.0,   0.2,  0.22),
    (9.5,   1.8,  0.00),
    (20.0,  0.4, -0.10),
    (36.0, -0.25, 0.00),
)

# 5. Forefoot-to-heel grounded foot articulation (zero horizontal sliding!)
#    Lead Left foot contacts on ball at f00 (pitch 24 deg), rolls heel cleanly flat by f05.
_L_FOOT_PITCH = (
    (0.0,  24.0, -6.50),
    (2.5,   8.0, -5.00),
    (5.0,   0.0,  0.00),
    (36.0,  0.0,  0.00),
)
_L_FOOT_ROLL = (
    (0.0,   0.4,  0.28),
    (9.0,   2.4,  0.00),
    (22.0,  0.8, -0.08),
    (36.0,  0.0,  0.00),
)

#    Rear Right foot starts 2.3cm above floor (within toe_flat band -> zero toe snap!),
#    stamps ball firmly onto floor at f03 (0.05s), absorbs with coiled Achilles, pushes off
#    on rebound at f16, then settles rear heel smoothly into Chudan poise.
_R_FOOT_Z_OFF = (
    (0.0,   0.023, -0.0105),
    (2.0,   0.004, -0.0060),
    (3.2,   0.000,  0.0000),
    (36.0,  0.000,  0.0000),
)
_R_FOOT_PITCH = (
    (0.0,  28.0, -0.60),
    (3.5,  25.5, -1.35),
    (9.5,  17.5,  0.00),
    (16.0, 21.5,  0.00),
    (25.0,  7.2, -1.15),
    (32.0,  1.8, -0.14),
    (36.0,  1.3, -0.03),
)
_R_FOOT_ROLL = (
    (0.0,  -0.6, -0.32),
    (9.5,  -2.5,  0.00),
    (22.0, -0.6,  0.10),
    (36.0,  0.0,  0.00),
)

# 6. Right Arm & Lightsaber Arc (100% floor/robe clearing, wide outward sweep to Chudan!)
_HILT_X = (
    (0.0,  -0.405, -0.0100),
    (5.0,  -0.445, -0.0055),
    (10.0, -0.460,  0.0000),
    (17.0, -0.360,  0.0245),
    (25.0, -0.132,  0.0210),
    (31.0, -0.044,  0.0000),
    (36.0, -0.048, -0.0006),
)
_HILT_Y = (
    (0.0,  -0.075,  0.0220),
    (5.0,   0.025,  0.0120),
    (10.0,  0.056,  0.0000),
    (17.0, -0.180, -0.0400),
    (25.0, -0.402, -0.0120),
    (31.0, -0.422,  0.0020),
    (36.0, -0.405,  0.0010),
)
_HILT_Z = (
    (0.0,   1.135, -0.0640),
    (5.0,   0.820, -0.0440),
    (10.0,  0.650,  0.0000),
    (17.0,  0.870,  0.0390),
    (25.0,  1.105,  0.0135),
    (30.5,  1.148,  0.0000),
    (36.0,  1.128, -0.0015),
)

#    Blade direction: crisp diagonal right-back-up on touchdown -> wide right counter-balance
#    wing at crouch apex -> fluid wide outer arc forward-right -> exact Chudan diagonal!
#    Spread smoothly across f10..f26 to keep RightHand angular step well below 15 deg/frame.
_BLADE_X = (
    (0.0,  -0.70, -0.036),
    (5.0,  -0.82, -0.016),
    (10.0, -0.86,  0.005),
    (17.0, -0.50,  0.064),
    (25.0,  0.02,  0.048),
    (31.0,  0.25,  0.004),
    (36.0,  0.24, -0.002),
)
_BLADE_Y = (
    (0.0,   0.42, -0.020),
    (5.0,   0.32, -0.024),
    (10.0,  0.16, -0.062),
    (17.0, -0.56, -0.066),
    (25.0, -0.84,  0.002),
    (31.0, -0.79,  0.004),
    (36.0, -0.78,  0.001),
)
_BLADE_Z = (
    (0.0,   0.57, -0.022),
    (5.0,   0.48, -0.008),
    (10.0,  0.46,  0.004),
    (17.0,  0.54,  0.010),
    (25.0,  0.58,  0.005),
    (31.0,  0.60, -0.002),
    (36.0,  0.58, -0.002),
)

#    Singularity-free anatomical RightHand palm normal (+Z, ~90-108 deg from blade_dir)
_PALM_X = (
    (0.0,   0.20,  0.014),
    (10.0,  0.34,  0.032),
    (17.0,  0.66,  0.034),
    (25.0,  0.75, -0.004),
    (36.0,  0.70,  0.000),
)
_PALM_Y = (
    (0.0,  -0.94,  0.004),
    (10.0, -0.88,  0.026),
    (17.0, -0.56,  0.060),
    (25.0,  0.06,  0.046),
    (31.0,  0.26,  0.008),
    (36.0,  0.28,  0.002),
)
_PALM_Z = (
    (0.0,   0.24,  0.000),
    (10.0,  0.18, -0.032),
    (17.0, -0.24, -0.042),
    (25.0, -0.45, -0.004),
    (36.0, -0.44,  0.000),
)

# 7. Independent Left Arm Trajectory:
#    Wide athletic midair balance on touchdown -> low Force balance skim cleanly outside &
#    below the lead knee (with healthy ~84-88% arm extension, ZERO elbow lock!) -> unbroken
#    curved upward sweep tracking smoothly with rising shoulder onto lower saber hilt f13..f27.
_LHAND_X = (
    (0.0,   0.435, -0.0140),
    (5.0,   0.370, -0.0120),
    (10.0,  0.325,  0.0000),
    (15.0,  0.305, -0.0140),
    (21.0,  0.165, -0.0260),
    (27.0,  0.010, -0.0140),
    (36.0, -0.040,  0.0000),
)
_LHAND_Y = (
    (0.0,  -0.380, -0.0180),
    (5.0,  -0.455, -0.0100),
    (10.0, -0.480,  0.0000),
    (15.0, -0.455,  0.0100),
    (21.0, -0.390,  0.0120),
    (27.0, -0.335,  0.0080),
    (36.0, -0.300,  0.0000),
)
_LHAND_Z = (
    (0.0,   1.095, -0.0780),
    (5.0,   0.655, -0.0720),
    (10.0,  0.345,  0.0000),
    (15.0,  0.585,  0.0680),
    (21.0,  0.905,  0.0420),
    (27.0,  1.045,  0.0100),
    (36.0,  1.040,  0.0000),
)

#    Left hand free orientation: smooth forearm pronation-to-supination roll spread across
#    f00..f27 so LeftHand and LeftForeArm never spike at any frame!
_LGRIP_X = (
    (0.0,  -0.48, -0.022),
    (10.0, -0.66,  0.014),
    (16.0, -0.34,  0.064),
    (22.0,  0.04,  0.044),
    (28.0,  0.22,  0.008),
    (36.0,  0.24,  0.000),
)
_LGRIP_Y = (
    (0.0,  -0.78,  0.004),
    (10.0, -0.74, -0.004),
    (18.0, -0.82, -0.004),
    (27.0, -0.80,  0.004),
    (36.0, -0.78,  0.000),
)
_LGRIP_Z = (
    (0.0,  -0.38,  0.022),
    (10.0, -0.14,  0.056),
    (17.0,  0.34,  0.062),
    (23.0,  0.56,  0.016),
    (36.0,  0.58,  0.000),
)

_LPALM_X = (
    (0.0,  -0.28,  0.016),
    (10.0, -0.14, -0.032),
    (16.0, -0.46, -0.052),
    (22.0, -0.70, -0.018),
    (28.0, -0.72,  0.003),
    (36.0, -0.70,  0.000),
)
_LPALM_Y = (
    (0.0,  -0.18,  0.008),
    (10.0, -0.12,  0.004),
    (18.0, -0.14, -0.014),
    (27.0, -0.26, -0.004),
    (36.0, -0.28,  0.000),
)
_LPALM_Z = (
    (0.0,  -0.94, -0.005),
    (10.0, -0.98,  0.046),
    (16.0, -0.44,  0.105),
    (21.5,  0.16,  0.075),
    (27.5,  0.43,  0.008),
    (36.0,  0.44,  0.000),
)

#    Smooth dedicated elbow pole tracks (decoupled from steep hips_z rise -> zero forearm spike!)
_R_ELBOW_Z = (
    (0.0,  -0.16,  0.045),
    (10.0,  0.20,  0.000),
    (20.0, -0.18, -0.042),
    (30.0, -0.44, -0.004),
    (36.0, -0.44,  0.000),
)
_L_ELBOW_Z = (
    (0.0,   0.04,  0.038),
    (10.0,  0.34,  0.000),
    (19.0, -0.08, -0.050),
    (28.0, -0.44, -0.008),
    (36.0, -0.46,  0.000),
)

#    Clavicle follow-through elevation factor
_SHRUG = (
    (0.0,  0.28,  0.007),
    (10.0, 0.34,  0.000),
    (22.0, 0.24, -0.008),
    (31.0, 0.21, -0.002),
    (36.0, 0.20,  0.000),
)


def _solve_land_frame(
    rig: RigInfo,
    fr: int,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Evaluate one 60 FPS frame of the Jedi shock-absorbing Force landing kinetic chain."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}
    f = float(fr)

    # Progressive hip-led kinetic chain times (smooth C-infinity phase lags)
    t_hip = f
    t_sp0 = _lag_time(f, 0.55)
    t_sp1 = _lag_time(f, 1.15)
    t_sp2 = _lag_time(f, 1.75)
    t_head = _lag_time(f, 2.20)
    t_rarm = _lag_time(f, 1.15)
    t_blade = _lag_time(f, 1.75)
    t_larm = _lag_time(f, 0.65)  # Subtle follow-through without over-stretching rising shoulder

    # --- 1. Hips / Pelvis ---
    hips_pos = _eval_vec3(_HIPS_X, _HIPS_Y, _HIPS_Z, t_hip)
    hips_pitch = _eval_hermite(_HIPS_PITCH, t_hip)
    hips_yaw = _eval_hermite(_HIPS_YAW, t_hip)
    hips_roll = _eval_hermite(_HIPS_ROLL, t_hip)
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Spine Chain (counter-torque & wave follow-through) ---
    spine_segments = (
        ("Spine",  0.28, t_sp0),
        ("Spine1", 0.34, t_sp1),
        ("Spine2", 0.38, t_sp2),
    )
    R_cum = R_hips
    for sname, w, ts in spine_segments:
        sp = _eval_hermite(_SPINE_PITCH, ts) * w
        sy = _eval_hermite(_SPINE_YAW, ts) * w
        sr = _eval_hermite(_SPINE_ROLL, ts) * w
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Head Tracking ---
    head_pitch = _eval_hermite(_HEAD_PITCH, t_head)
    head_yaw = _eval_hermite(_HEAD_YAW, t_head)
    head_roll = _eval_hermite(_HEAD_ROLL, t_head)
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.46).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Grounded Forefoot-to-Heel Legs (strictly anchored balls of feet, zero slide) ---
    l_foot_pos = v3(0.185, -0.185, FOOT_SOLE_Z)
    r_foot_pos = v3(-0.215, 0.150, FOOT_SOLE_Z + _eval_hermite(_R_FOOT_Z_OFF, t_hip))

    l_foot_yaw = 14.0
    r_foot_yaw = -26.0
    l_foot_pitch = _eval_hermite(_L_FOOT_PITCH, t_hip)
    r_foot_pitch = _eval_hermite(_R_FOOT_PITCH, t_hip)
    l_foot_roll = _eval_hermite(_L_FOOT_ROLL, t_hip)
    r_foot_roll = _eval_hermite(_R_FOOT_ROLL, t_hip)

    # Athletic outward knee tracking over toes deepens smoothly in crouch (zero valgus!)
    crouch_t = clamp((0.942 - hips_pos.z) / 0.387, 0.0, 1.0)
    l_knee_pole = safe_norm(v3(lerp(0.32, 0.42, crouch_t), -0.92, lerp(0.10, 0.16, crouch_t)))
    r_knee_pole = safe_norm(v3(lerp(-0.54, -0.62, crouch_t), -0.82, lerp(0.10, 0.16, crouch_t)))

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

    # --- 5. Clavicle Follow-Through, Lightsaber Sweep & Left Balance-to-Grip Catch ---
    hilt_pos = _eval_vec3(_HILT_X, _HILT_Y, _HILT_Z, t_rarm)
    blade_dir = safe_norm(_eval_vec3(_BLADE_X, _BLADE_Y, _BLADE_Z, t_blade))
    hilt_palm_hint = safe_norm(_eval_vec3(_PALM_X, _PALM_Y, _PALM_Z, t_blade))

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    R_rh = build_hand_world_R("R", blade_dir, hilt_palm_hint, prev_palm=prev_r_palm)
    R_lh_hilt = build_hand_world_R("L", blade_dir, -hilt_palm_hint, prev_palm=prev_l_palm)

    # Exact collinear lower-hilt socket (0.00 mm separation off RightHand +X saber shaft)
    lh_hilt_pos = hilt_pos - blade_dir * HILT_GRIP_SEP + R_rh.col[2] * PALM_AXIS_OFFSET

    # Independent low-balance left hand target before sweeping smoothly onto lower hilt
    lh_free_pos = _eval_vec3(_LHAND_X, _LHAND_Y, _LHAND_Z, t_larm)
    lh_free_grip = safe_norm(_eval_vec3(_LGRIP_X, _LGRIP_Y, _LGRIP_Z, t_larm))
    lh_free_palm = safe_norm(_eval_vec3(_LPALM_X, _LPALM_Y, _LPALM_Z, t_larm))
    R_lh_free = build_hand_world_R("L", lh_free_grip, lh_free_palm, prev_palm=prev_l_palm)

    # Soft-reach anatomical cushion on free left arm so elbow stays organically bent (<91% ext)
    l_sh_head = p_spine2 + world_R["Spine2"] @ rig.local_head_offset["LeftShoulder"]
    l_sh_base = world_R["Spine2"] @ rig.local_rest_R["LeftShoulder"]
    l_arm_approx = l_sh_head + l_sh_base @ rig.local_head_offset["LeftArm"]
    l_arm_tot = rig.rest_len["LeftArm"] + rig.rest_len["LeftForeArm"]
    lh_free_pos = _soft_reach_target(l_arm_approx, lh_free_pos, l_arm_tot, soft_frac=0.85, hard_frac=0.91)

    # Wide C2 quintic blend from free balance hand (f00..f13) into locked collinear 2H grip (f27..f36)
    grip_w = _smootherstep(13.0, 27.0, f)
    # Subtle outward curved arc bow as left hand rises onto the pommel (avoids chest/tunic clip)
    catch_arc = math.sin(math.pi * grip_w)
    lh_pos = lh_free_pos.lerp(lh_hilt_pos, grip_w) + v3(0.036 * catch_arc, -0.042 * catch_arc, -0.010 * catch_arc)
    R_lh = slerp_mat3(R_lh_free, R_lh_hilt, grip_w)

    r_el_z = _eval_hermite(_R_ELBOW_Z, t_rarm)
    l_el_z = _eval_hermite(_L_ELBOW_Z, t_larm)
    r_elbow_pole = safe_norm(v3(lerp(-0.78, -0.72, crouch_t), lerp(0.44, 0.60, crouch_t), r_el_z))
    l_elbow_pole = safe_norm(v3(lerp(0.76, 0.86, crouch_t), lerp(0.44, 0.36, crouch_t), l_el_z))
    shrug = _eval_hermite(_SHRUG, t_sp2)

    solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_elbow_pole, R_rh, shrug)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug)

    # Continuous finger articulation: right hand locked on saber; left hand enters partially
    # spread from midair balance, opens fully for low Force skim, relaxes on rise, and curls
    # crisply around the lower hilt with gentle angular steps (<10 deg/frame on all digits).
    apply_finger_preset(rig, world_R, "R", "grip_saber")
    if f <= 8.0:
        l_finger_state = ("relaxed", "force_open", lerp(0.35, 1.0, _smootherstep(0.0, 8.0, f)))
    elif f <= 13.0:
        l_finger_state = "force_open"
    elif f <= 20.0:
        l_finger_state = ("force_open", "relaxed", _smootherstep(13.0, 20.0, f))
    elif f <= 28.0:
        l_finger_state = ("relaxed", "grip_saber", _smootherstep(20.0, 28.0, f))
    else:
        l_finger_state = "grip_saber"
    apply_finger_preset(rig, world_R, "L", l_finger_state)

    # Robe rest baseline (thigh- and impact-aware secondary cloth solver runs across full clip)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _refine_land_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Physically grounded secondary cloth drape & shock-wave billow with zero thigh clipping.

    Uses Z @ X @ Y local order (outward splay -> forward/back pitch -> thigh-wrap Y twist)
    matching jedi_idle_ready, guaranteeing generous front-left thigh clearance across BOTH
    deep crouch compression AND rapid upward rebound (never letting upward velocity pull
    the front skirt back into the beige inner tunic).
    """
    n = len(frames)
    if n < 2:
        return

    hips_yaws: List[float] = []
    for _, wr in frames:
        hf = wr["Hips"].col[2]
        hips_yaws.append(math.atan2(hf.x, -hf.y))
    for i in range(1, n):
        d = hips_yaws[i] - hips_yaws[i - 1]
        while d > math.pi:
            d -= 2.0 * math.pi
        while d < -math.pi:
            d += 2.0 * math.pi
        hips_yaws[i] = hips_yaws[i - 1] + d

    raw_targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        # Entry downward momentum at f00 ensures realistic landing air-updraft from frame 0
        if i == 0:
            vz = -2.8
        else:
            vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh directions & hip-to-ankle chords in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.94)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.94)))
        l_back_leg_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.92)))
        r_back_leg_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.82)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.82)))

        crouch_t = clamp((0.942 - hp.z) / 0.387, 0.0, 1.0)
        # Strictly non-negative flare on front panels so rising velocity NEVER pulls wool into thighs!
        front_flare = clamp(-vz * 4.5 + abs(vyaw) * 1.2, 0.0, 15.0)
        back_flare = clamp(-vz * 4.5 + abs(vyaw) * 1.4, -2.0, 16.0)
        twist_sway = clamp(-vyaw * 1.8, -8.0, 8.0)

        # Front-left panel: generous forward clearance + wrap twist (zero tunic poke-through!)
        fl_pitch = clamp(-(l_fwd_deg + 23.0 + 4.0 * crouch_t) - front_flare * 0.35, -74.0, -20.0)
        fl_roll = clamp(-(l_out_deg + 2.0 + 3.5 * crouch_t) - front_flare * 0.18, -26.0, -8.0)
        fl_twist = lerp(15.0, 20.0, crouch_t)

        # Front-right panel: clears forward-flexed right thigh cleanly throughout crouch & rise
        fr_pitch = clamp(-(r_fwd_deg + 13.0 + 5.0 * crouch_t) - front_flare * 0.30, -60.0, -9.0)
        fr_roll = clamp((r_out_deg + 8.5 + 3.5 * crouch_t) + front_flare * 0.22, 8.0, 28.0)
        fr_twist = lerp(-6.5, -10.0, crouch_t)

        # Rear-left panel: drapes cleanly over lead hip with organic shockwave billow
        bl_pitch = clamp(l_back_leg_deg + 4.5 - l_fwd_deg * 0.38 + back_flare * 0.50 + 8.0 * crouch_t, -16.0, 32.0)
        bl_roll = clamp(-(l_out_deg + 8.5 + 3.5 * crouch_t) - back_flare * 0.24 + twist_sway * 0.45, -32.0, -13.0)
        bl_twist = 0.0

        # Rear-right panel: sweeps cleanly behind trailing boot & settles into Chudan drape
        br_pitch = clamp(r_back_leg_deg + 14.5 + back_flare * 0.58 + 9.0 * crouch_t, 16.0, 40.0)
        br_roll = clamp((r_out_deg + 10.5 + 3.5 * crouch_t) + back_flare * 0.24 + twist_sway * 0.45, 10.0, 32.0)
        br_twist = 0.0

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        raw_targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Asymmetric damped cloth follow-through: responsive push-out, weighty wool settle
    alpha_push = 0.72
    alpha_trail = 0.24
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r, cur_y = src[0]
        for i, (_, wr) in enumerate(frames):
            tp, tr, ty = src[i]
            pushing = (tp < cur_p) if is_front else (tp > cur_p)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.38 if abs(tr) > abs(cur_r) else alpha_trail
            cur_p = lerp(cur_p, tp, ap)
            cur_r = lerp(cur_r, tr, ar)
            cur_y = lerp(cur_y, ty, 0.36)
            R_sway = (
                Matrix.Rotation(math.radians(cur_r), 3, "Z")
                @ Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS jedi_jump_land animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    prev_wr = None
    for fr in range(TOTAL_FRAMES + 1):
        hp, wr = _solve_land_frame(rig, fr, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    _refine_land_robe_clearance(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.15,
        "footsteps": [0.05],
    }
    return frames, meta
