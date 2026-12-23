"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_dodge_b (jedi)
Agile samurai evasive backstep (Ghost of Tsushima / Jedi: Survivor Form III Soresu):
  - f00 -> f06 (0.00s -> 0.10s): Athletic pre-load coil & explosive front-foot push-off
                                 driving hips rapidly backward while rear leg opens lane
  - f06 -> f12 (0.10s -> 0.20s): Low-profile skimming snap-back apex — front foot tucks
                                 clear of floor, pelvis blades open while progressive spine
                                 counter-torque keeps chest guarding -Y and saber angled
                                 defensively forward
  - f12 -> f16 (0.20s -> 0.27s): Firm rear-foot ball-to-flat catch absorbing backward
                                 inertia with delayed torso/blade follow-through
  - f16 -> f22 (0.27s -> 0.37s): Deep rear-leg momentum absorption & crisp front-foot
                                 stabilizing check locking a wide defensive stance
  - f22 -> f38 (0.37s -> 0.63s): Elastic hip-led upward rebound, smooth rear-foot
                                 suri-ashi gather, and composed recovery to Chudan ready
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
    jedi_ready_pose,
    lerp,
    safe_norm,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_dodge_b"
VARIANT = "jedi"

# 38 frames @ 60 FPS = 0.6333s (+5.6% vs 36f baseline; aligns with 0.26s dash + 0.38s recovery)
TOTAL_FRAMES = 38

# Exact two-handed lightsaber grip geometry (collinear with hilt_guardian on RightHand +X)
HILT_GRIP_SEP = 0.132
PALM_AXIS_OFFSET = 0.040  # Compensates opposing RightHand/LeftHand +Z palm offsets (2 * 0.020m)


# ---------------------------------------------------------------------------
# Fritsch-Carlson Monotone Cubic Hermite (PCHIP) Curve Evaluators
# ---------------------------------------------------------------------------
def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute C1-smooth monotone cubic Hermite slopes with zero-velocity boundaries."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip_scalar(keys: Sequence[Tuple[float, float]], f: float) -> float:
    """Evaluate a 1D Fritsch-Carlson monotone cubic Hermite spline at frame f."""
    if f <= keys[0][0]:
        return keys[0][1]
    if f >= keys[-1][0]:
        return keys[-1][1]
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_slopes(xs, ys)
    idx = 0
    for i in range(len(xs) - 1):
        if xs[i] <= f <= xs[i + 1]:
            idx = i
            break
    h = max(xs[idx + 1] - xs[idx], 1e-6)
    t = clamp((f - xs[idx]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_tuple3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], f: float
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple curve component-wise using monotone cubic Hermite splines."""
    return (
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], f),
    )


def _eval_pchip_vec(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a 3D Vector curve component-wise using monotone cubic Hermite splines."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1].x) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].y) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].z) for k in keys], f),
    )


def _eval_pchip_dir(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth C1 unit-direction arc through normalized key vectors."""
    norm_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(norm_keys, f))


def _lagged_frame(f: float, max_lag: float) -> float:
    """Return a phase-delayed frame index that smoothly vanishes at f=0 and f=TOTAL_FRAMES."""
    u = clamp(f / float(TOTAL_FRAMES), 0.0, 1.0)
    window = math.sin(math.pi * u) ** 1.4
    return clamp(f - max_lag * window, 0.0, float(TOTAL_FRAMES))


def _apply_smooth_toe_blend(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_ball_pos: Vector,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    foot_roll_deg: float,
) -> None:
    """Blend toe bone smoothly between flat-on-floor contact and airborne plantarflexion.

    Eliminates the binary floor-threshold jump on LeftToeBase/RightToeBase when lifting
    a plantarflexed foot off the ground during explosive push-off and agile recovery.
    """
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Smooth C1 transition over [FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.097]
    lift_u = clamp((foot_ball_pos.z - (FOOT_SOLE_Z + 0.002)) / 0.095, 0.0, 1.0)
    air_w = lift_u * lift_u * (3.0 - 2.0 * lift_u)

    if foot_pitch_deg > 0.0:
        toe_pitch = foot_pitch_deg * air_w * 0.78
    else:
        toe_pitch = foot_pitch_deg

    toe_roll = foot_roll_deg * lerp(0.45, 1.0, air_w)
    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    world_R[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


# ---------------------------------------------------------------------------
# Physically-Grounded Secondary Cloth Solver for Evasive Backstep
# ---------------------------------------------------------------------------
def _simulate_backstep_robe(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Drive outer wool robe panels with thigh/boot clearance and backward-dash inertia.

    Features:
      - Thigh-aligned RobeFrontL axial twist + positive-Z wrap so the beige inner tunic
        and left thigh never clip through the dark wool outer skirt even in deep crouches.
      - Hip-to-ankle chord tracking on RobeBackR/L so the trailing right boot clears the
        rear cloak cleanly during full backward reach and catch.
      - Inertial forward-wind drag when hips snap rapidly toward +Y, followed by delayed
        backward cloak swing when the rear foot brakes momentum.
    """
    n = len(frames)
    if n == 0:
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
        vy = (frames[next_i][0].y - frames[prev_i][0].y) * (FPS * 0.5)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh axes & hip-to-ankle chords in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_leg = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.92)))
        l_leg_fwd_deg = math.degrees(math.asin(clamp(l_leg.z, 0.0, 0.92)))
        l_clear_deg = max(l_fwd_deg, l_leg_fwd_deg * 1.15)
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.92)))
        l_back_deg = math.degrees(math.asin(clamp(-l_leg.z, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_leg.z, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        crouch_t = clamp((0.94 - hp.z) / 0.20, 0.0, 1.0)
        # Rapid backward retreat (+vy) creates forward inertial air drag (-Y);
        # braking/rebound (-vy) lets skirt hems swing gently rearward (+Y).
        back_drag = clamp(vy * 5.8, -6.5, 11.5)
        flare_vel = clamp(-vz * 6.0 + abs(vyaw) * 1.4, -3.5, 12.0)
        twist_sway = clamp(-vyaw * 2.0, -8.0, 8.0)

        # Front-left panel: counter-splay outward (-Z) when hips yaw right (-Y_yaw) so
        # the wool flap tracks cleanly in front of the left knee/shin instead of cutting across it
        hips_yaw_deg = math.degrees(hips_yaws[i])
        right_open_deg = max(0.0, -14.0 - hips_yaw_deg)
        fl_pitch = clamp(
            -(l_clear_deg + 24.0) - back_drag * 0.45 - flare_vel * 0.16,
            -70.0,
            -45.0,
        )
        fl_roll = clamp(
            7.5 - right_open_deg * 1.15 - crouch_t * 3.5 + twist_sway * 0.18,
            -22.0,
            10.0,
        )
        fl_twist = clamp(lerp(-23.0, -16.0, crouch_t), -25.0, -14.0)

        # Front-right panel: billows softly forward during backstep, draped cleanly with no stiff fin
        fr_pitch = clamp(
            -(r_fwd_deg + 10.0) - back_drag * 0.72 - flare_vel * 0.16,
            -38.0,
            -6.0,
        )
        fr_roll = clamp(r_out_deg * 0.36 + 5.5 + flare_vel * 0.12 + twist_sway * 0.35, 3.0, 16.5)
        fr_twist = clamp(lerp(2.0, 7.0, crouch_t), 0.0, 9.0)

        # Rear-left panel: follows front-left hip smoothly with organic inertia trail
        bl_pitch = clamp(
            l_back_deg - min(10.0, l_fwd_deg * 0.18) - back_drag * 0.35 + flare_vel * 0.26,
            -16.0,
            26.0,
        )
        bl_roll = clamp(-(l_out_deg * 0.42 + 6.0) - flare_vel * 0.12 + twist_sway * 0.48, -22.0, -3.0)
        bl_twist = 0.0

        # Rear-right panel: clears trailing right boot throughout reach & catch, settles softly
        br_pitch = clamp(
            max(r_back_deg + 11.0, 8.0) - back_drag * 0.28 + flare_vel * 0.32,
            4.0,
            40.0,
        )
        br_roll = clamp(r_out_deg * 0.38 + 6.0 + flare_vel * 0.14 + twist_sway * 0.50, 3.0, 18.0)
        br_twist = 0.0

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        raw_targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Asymmetric spring lag: fast clearance push when legs move into cloth, silky settle follow-through
    alpha_trail = 0.22
    alpha_push = 0.62
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r, cur_y = src[0]
        for i, (_, wr) in enumerate(frames):
            tp, tr, ty = src[i]
            pushing = (tp < cur_p) if is_front else (tp > cur_p)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.34 if abs(tr) > abs(cur_r) else alpha_trail
            cur_p = lerp(cur_p, tp, ap)
            cur_r = lerp(cur_r, tr, ar)
            cur_y = lerp(cur_y, ty, 0.34)
            R_sway = (
                Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_r), 3, "Z")
                @ Matrix.Rotation(math.radians(cur_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


# ---------------------------------------------------------------------------
# Main Clip Builder
# ---------------------------------------------------------------------------
def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA samurai evasive backstep clip (jedi_dodge_b)."""
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_re_pole = safe_norm(ready["r_elbow_pole"])
    r_le_pole = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # -------------------------------------------------------------------------
    # Stage 1: Hips / Pelvis (LEADS kinetic chain)
    #   f00.0 -> f03.0: explosive pre-load drop onto front ball
    #   f03.0 -> f06.0: forceful front-foot launch snapping hips rapidly backward (+Y)
    #   f06.0 -> f12.0: low-profile agile evasive snap-back apex (hips bladed -33 deg)
    #   f12.0 -> f19.0: firm rear-foot catch absorbing full momentum into deep crouch
    #   f19.0 -> f38.0: elastic upward/forward rebound returning cleanly to ready
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (3.5, v3(0.020, 0.024, 0.862)),
        (6.5, v3(-0.008, 0.132, 0.828)),
        (9.5, v3(-0.030, 0.208, 0.784)),
        (12.0, v3(-0.045, 0.245, 0.768)),
        (16.0, v3(-0.058, 0.270, 0.758)),
        (19.5, v3(-0.064, 0.276, 0.746)),
        (23.0, v3(-0.048, 0.232, 0.778)),
        (28.5, v3(-0.022, 0.114, 0.866)),
        (33.5, v3(-0.006, 0.028, 0.922)),
        (38.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (3.5, (10.0, -20.5, -2.0)),
        (6.5, (14.5, -28.0, -4.0)),
        (12.0, (17.5, -33.5, -5.4)),
        (16.0, (17.0, -31.5, -4.8)),
        (19.5, (15.8, -29.0, -4.2)),
        (23.5, (12.8, -24.8, -2.8)),
        (29.0, (8.8, -19.2, -1.3)),
        (34.0, (5.4, -15.4, -0.4)),
        (38.0, r_hips_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Spine Counter-Torque (progressively lagged across Spine/Spine1/Spine2)
    #   As pelvis opens right (-33.5 deg) to open the retreat lane, upper torso
    #   counter-torques left (+24 deg) and compresses forward-low so chest stays
    #   fiercely squared defensively toward -Y throughout the entire backstep.
    # -------------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (4.0, (11.2, 11.5, 1.8)),
        (7.0, (15.0, 18.8, 3.8)),
        (12.5, (17.8, 24.5, 5.2)),
        (16.5, (19.0, 23.2, 4.8)),
        (20.0, (19.8, 21.2, 4.2)),
        (24.0, (15.6, 16.5, 2.8)),
        (29.5, (11.4, 11.2, 1.2)),
        (34.5, (8.8, 7.2, 0.3)),
        (38.0, r_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Level Horizon-Locked Head Tracking
    #   Eyes stay razor-locked on the forward threat (-Y) with subtle chin tuck
    #   and vestibular roll compensation during low crouch and catch deceleration.
    # -------------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (6.0, (3.0, 1.2, 0.4)),
        (12.0, (3.8, 1.8, 0.9)),
        (19.5, (3.4, 1.2, 0.7)),
        (27.5, (2.5, 0.5, 0.3)),
        (34.0, (2.1, 0.1, 0.1)),
        (38.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Agile Samurai Footwork
    #   - Front left foot: firmly rooted through f06 explosive ball-of-foot push-off
    #     (pitch +34 deg), pops clear off ground into low evasive skim/tuck (f08..f19,
    #     peaking z=0.138m at f11.5), then plants solidly at f22 (0.37s) right at its
    #     canonical ready anchor so recovery has zero sliding.
    #   - Rear right foot: unloads rapidly at f02..f06, sweeps far back through air
    #     (f06..f14), plants firmly at f16 (0.27s) with braced -40 deg yaw and
    #     spring-loaded ball catch (+12 deg -> 0 deg), absorbs through f23, then
    #     performs a smooth low suri-ashi gather back to ready (f26..f34).
    # -------------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (3.5, v3(0.180, -0.220, FOOT_SOLE_Z)),
        (5.8, v3(0.180, -0.220, FOOT_SOLE_Z)),
        (6.8, v3(0.182, -0.208, FOOT_SOLE_Z + 0.014)),
        (9.2, v3(0.187, -0.145, FOOT_SOLE_Z + 0.064)),
        (12.0, v3(0.190, -0.095, FOOT_SOLE_Z + 0.086)),
        (15.5, v3(0.186, -0.148, FOOT_SOLE_Z + 0.056)),
        (19.0, v3(0.182, -0.200, FOOT_SOLE_Z + 0.020)),
        (22.0, r_l_foot),
        (38.0, r_l_foot),
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0),
        (6.0, 13.0),
        (12.0, 16.5),
        (16.0, 14.5),
        (22.0, 12.0),
        (38.0, 12.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (2.8, 11.5),
        (5.8, 29.5),
        (7.5, 30.5),
        (12.0, 21.5),
        (16.0, 14.0),
        (19.5, 6.5),
        (22.0, 2.0),
        (25.0, 0.0),
        (38.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (6.0, 2.0),
        (11.8, 2.6),
        (22.0, 0.6),
        (26.0, 0.0),
        (38.0, 0.0),
    ]
    l_knee_keys = [
        (0.0, safe_norm(v3(0.28, -0.95, 0.10))),
        (6.0, safe_norm(v3(0.30, -0.94, 0.12))),
        (11.8, safe_norm(v3(0.33, -0.93, 0.16))),
        (19.0, safe_norm(v3(0.30, -0.94, 0.12))),
        (28.0, safe_norm(v3(0.28, -0.95, 0.10))),
        (38.0, safe_norm(v3(0.28, -0.95, 0.10))),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (3.2, v3(-0.208, 0.228, FOOT_SOLE_Z + 0.012)),
        (6.5, v3(-0.236, 0.348, FOOT_SOLE_Z + 0.080)),
        (10.8, v3(-0.252, 0.448, FOOT_SOLE_Z + 0.068)),
        (13.8, v3(-0.258, 0.478, FOOT_SOLE_Z + 0.028)),
        (16.0, v3(-0.260, 0.485, FOOT_SOLE_Z)),
        (23.5, v3(-0.260, 0.485, FOOT_SOLE_Z)),
        (26.5, v3(-0.245, 0.425, FOOT_SOLE_Z + 0.044)),
        (29.5, v3(-0.225, 0.330, FOOT_SOLE_Z + 0.056)),
        (32.5, v3(-0.208, 0.240, FOOT_SOLE_Z + 0.024)),
        (34.5, r_r_foot),
        (38.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0),
        (6.5, -34.0),
        (11.8, -38.0),
        (16.0, -40.0),
        (23.5, -40.0),
        (29.5, -34.0),
        (34.5, -28.0),
        (38.0, -28.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (3.2, 10.5),
        (6.5, 20.5),
        (11.8, 17.0),
        (16.0, 11.5),
        (19.0, 3.0),
        (21.5, 0.0),
        (24.5, 13.0),
        (28.5, 15.0),
        (32.5, 6.0),
        (34.5, 0.0),
        (38.0, 0.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0),
        (6.5, -2.5),
        (16.0, -3.5),
        (21.5, -1.5),
        (29.5, -1.0),
        (34.5, 0.0),
        (38.0, 0.0),
    ]
    r_knee_keys = [
        (0.0, safe_norm(v3(-0.52, -0.84, 0.10))),
        (6.5, safe_norm(v3(-0.58, -0.80, 0.12))),
        (12.0, safe_norm(v3(-0.62, -0.77, 0.14))),
        (18.5, safe_norm(v3(-0.64, -0.75, 0.12))),
        (28.0, safe_norm(v3(-0.58, -0.80, 0.10))),
        (38.0, safe_norm(v3(-0.52, -0.84, 0.10))),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Clavicle, Arms & Defensive Forward-Angled Saber Guard
    #   Hilt & blade trail hip kinematics by ~1.5-2.0 frames (natural kinetic
    #   follow-through): as the body snaps backward to +0.28m, the hands reach
    #   defensively forward toward -Y, sweeping into a crisp low-forward ward
    #   during flight, then bracing higher/tighter as the rear foot catches
    #   inertia before flowing smoothly back to canonical Chudan ready.
    # -------------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (3.8, v3(-0.088, -0.342, 1.052)),
        (7.0, v3(-0.070, -0.278, 0.972)),
        (12.5, v3(-0.046, -0.215, 0.935)),
        (17.0, v3(-0.036, -0.180, 0.918)),
        (20.5, v3(-0.042, -0.172, 0.902)),
        (24.5, v3(-0.056, -0.222, 0.955)),
        (29.5, v3(-0.074, -0.298, 1.048)),
        (34.5, v3(-0.082, -0.348, 1.106)),
        (38.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (4.0, safe_norm(v3(0.18, -0.85, 0.49))),
        (7.5, safe_norm(v3(-0.02, -0.85, 0.52))),
        (13.0, safe_norm(v3(-0.24, -0.77, 0.59))),
        (17.5, safe_norm(v3(-0.29, -0.66, 0.69))),
        (21.0, safe_norm(v3(-0.30, -0.63, 0.72))),
        (25.5, safe_norm(v3(-0.06, -0.80, 0.59))),
        (30.5, safe_norm(v3(0.16, -0.83, 0.53))),
        (35.0, safe_norm(v3(0.28, -0.82, 0.50))),
        (38.0, r_blade_dir),
    ]
    # Singularity-free palm hint strictly orthogonal (~70-90 deg) to blade_dir everywhere
    palm_hint_keys = [
        (0.0, r_palm),
        (4.0, safe_norm(v3(0.72, 0.34, -0.38))),
        (7.5, safe_norm(v3(0.78, 0.32, -0.22))),
        (13.0, safe_norm(v3(0.84, 0.28, 0.08))),
        (17.5, safe_norm(v3(0.84, 0.26, 0.18))),
        (21.0, safe_norm(v3(0.84, 0.25, 0.22))),
        (25.5, safe_norm(v3(0.80, 0.32, -0.10))),
        (30.5, safe_norm(v3(0.74, 0.34, -0.30))),
        (35.0, safe_norm(v3(0.68, 0.35, -0.42))),
        (38.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (7.0, safe_norm(v3(-0.80, 0.45, -0.39))),
        (13.0, safe_norm(v3(-0.84, 0.36, -0.41))),
        (20.0, safe_norm(v3(-0.83, 0.38, -0.41))),
        (29.0, safe_norm(v3(-0.78, 0.48, -0.40))),
        (38.0, r_re_pole),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (7.0, safe_norm(v3(0.76, 0.42, -0.49))),
        (13.0, safe_norm(v3(0.74, 0.34, -0.58))),
        (20.0, safe_norm(v3(0.73, 0.34, -0.59))),
        (29.0, safe_norm(v3(0.75, 0.46, -0.47))),
        (38.0, r_le_pole),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (4.0, 0.27),
        (7.5, 0.31),
        (13.0, 0.33),
        (20.5, 0.34),
        (27.0, 0.28),
        (33.5, 0.25),
        (38.0, r_shrug),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # --- 1. Hips / Pelvis (leads the kinetic chain) ---
        hips_pos = _eval_pchip_vec(hips_pos_keys, f)
        hp, hy, hr = _eval_pchip_tuple3(hips_rot_keys, f)
        R_hips = char_rot_matrix(hp, hy, hr)
        world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

        # --- 2. Progressive Vertebral Counter-Torque Chain ---
        # Lumbar -> mid-thoracic -> upper-chest trail pelvis progressively (0.5f / 1.1f / 1.7f)
        # while smoothly returning to zero lag at frame 0 and TOTAL_FRAMES.
        sp0 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 0.50))
        sp1 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 1.10))
        sp2 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 1.70))

        R_cum = R_hips
        for sname, w, (sp, sy, sr) in (
            ("Spine", 0.28, sp0),
            ("Spine1", 0.34, sp1),
            ("Spine2", 0.38, sp2),
        ):
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # --- 3. Horizon-Locked Level Head & Smooth Neck Bridge ---
        hdp, hdy, hdr = _eval_pchip_tuple3(head_rot_keys, f)
        R_head_target = char_rot_matrix(hdp, hdy, hdr)
        q_sp2 = R_cum.to_quaternion().normalized()
        q_hd = R_head_target.to_quaternion().normalized()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        world_R["Neck"] = q_sp2.slerp(q_hd, 0.48).to_matrix() @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward-kinematics to Spine2 head for exact clavicle/arm IK anchoring
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # --- 4. Grounded & Airborne Leg IK with Smooth Toe Articulation ---
        l_foot = _eval_pchip_vec(l_foot_keys, f)
        l_yaw = _eval_pchip_scalar(l_foot_yaw_keys, f)
        l_pitch = _eval_pchip_scalar(l_foot_pitch_keys, f)
        l_roll = _eval_pchip_scalar(l_foot_roll_keys, f)
        l_kp = _eval_pchip_dir(l_knee_keys, f)

        r_foot = _eval_pchip_vec(r_foot_keys, f)
        r_yaw = _eval_pchip_scalar(r_foot_yaw_keys, f)
        r_pitch = _eval_pchip_scalar(r_foot_pitch_keys, f)
        r_roll = _eval_pchip_scalar(r_foot_roll_keys, f)
        r_kp = _eval_pchip_dir(r_knee_keys, f)

        solve_leg_ik(
            rig, world_R, hips_pos, "L",
            l_foot, l_yaw, l_pitch,
            knee_pole_hint=l_kp,
            toe_flat_on_ground=False,
            foot_roll_deg=l_roll,
        )
        _apply_smooth_toe_blend(rig, world_R, "L", l_foot, l_yaw, l_pitch, l_roll)

        solve_leg_ik(
            rig, world_R, hips_pos, "R",
            r_foot, r_yaw, r_pitch,
            knee_pole_hint=r_kp,
            toe_flat_on_ground=False,
            foot_roll_deg=r_roll,
        )
        _apply_smooth_toe_blend(rig, world_R, "R", r_foot, r_yaw, r_pitch, r_roll)

        # --- 5. Clavicle Follow-Through & Collinear Two-Handed Lightsaber Guard ---
        hilt_pos = _eval_pchip_vec(hilt_pos_keys, f)
        blade_dir = _eval_pchip_dir(blade_dir_keys, f)
        palm_hint = _eval_pchip_dir(palm_hint_keys, f)

        # Subtle C1-smooth outward elliptical guard arc during evade and recovery
        if 0 < fr < 18:
            arc_u = fr / 18.0
            arc_env = math.sin(math.pi * arc_u) ** 2
            hilt_pos = hilt_pos + v3(-0.012 * arc_env, -0.022 * arc_env, -0.008 * arc_env)
        elif 21 < fr < TOTAL_FRAMES:
            arc_u = (fr - 21.0) / float(TOTAL_FRAMES - 21)
            arc_env = math.sin(math.pi * arc_u) ** 2
            hilt_pos = hilt_pos + v3(0.010 * arc_env, -0.018 * arc_env, 0.012 * arc_env)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R("R", blade_dir, palm_hint, prev_palm=prev_r_palm)
        R_lh = build_hand_world_R("L", blade_dir, -palm_hint, prev_palm=prev_l_palm)

        # Exact collinear alignment of both gloved palms on the RightHand +X hilt shaft
        lh_pos = hilt_pos - blade_dir * HILT_GRIP_SEP + R_rh.col[2] * PALM_AXIS_OFFSET - R_rh.col[1] * 0.006

        r_ep = _eval_pchip_dir(r_elbow_keys, f)
        l_ep = _eval_pchip_dir(l_elbow_keys, f)
        shrug = _eval_pchip_scalar(shrug_keys, f)

        solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_ep, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, shrug)

        # Crisp two-handed saber grip (100% locked during push-off & catch, micro-ease on recovery)
        grip_relax = 0.015 * math.sin(math.pi * clamp((f - 22.0) / 16.0, 0.0, 1.0)) if fr > 22 else 0.0
        apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", grip_relax))
        apply_finger_preset(rig, world_R, "L", ("grip_saber", "relaxed", grip_relax))

        # Robe rest baseline (replaced by full-timeline secondary cloth solver below)
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Physically grounded secondary robe dynamics & floor-contact enforcement
    _simulate_backstep_robe(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.20,
        "footsteps": [0.10, 0.27, 0.37],
    }
    return frames, meta
