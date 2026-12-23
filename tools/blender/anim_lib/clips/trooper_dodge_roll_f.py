"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_dodge_roll_f (trooper)
AAA Battlefront II / The Division diagonal forward right-shoulder combat roll:
  - Starts and ends in exact canonical trooper_low_ready_pose() with full
    360-degree forward roll progression (body_roll_pitch: 0 -> +360 deg).
  - Explosive hip-led crouch coil and rear-ball launch into a diagonal
    right-shoulder entry (body_roll_side > 0 drops right pauldron cleanly
    into floor contact while elevating the left flank and DC-15S safely high).
  - Physically grounded center-of-mass arc rolling diagonally across right
    shoulder -> upper back -> left hip (body_roll_side +26 -> 0 -> -14 -> 0)
    with clean armor/helmet clearance above Z=0 and compact staggered tuck.
  - Spine2-chest-locked two-handed DC-15S cradle (arm_mode="rifle_2h",
    rifle_fore_dist=0.27m) with bend-plane-invariant C1 forearm pronation
    blend eliminating wrist/forearm flips and chestplate/pauldron/floor clipping.
  - Dynamic staggered leg kick-out (right foot tucking tightly underneath near
    the floor while lead left leg whips explosively forward-down into a
    grounded crouched combat lunge) followed by early horizon threat
    re-acquisition, barrel lift, and snappy hip-led low-ready rise.
  - Pure C1 Fritsch-Carlson monotone cubic Hermite (PCHIP) splines across all
    channels with zero frozen duplicate frames and smooth sub-20 deg/frame steps.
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
    basis_from_y_and_z,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_2bone_ik,
    solve_pose_spec,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_dodge_roll_f"
VARIANT = "trooper"

TOTAL_FRAMES = 46  # 0.7667s at 60 FPS (exact baseline duration)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Fritsch-Carlson monotone cubic Hermite slopes (C1 smooth, zero overshoot)."""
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
    """Evaluate a 3-tuple curve component-wise with PCHIP splines."""
    return (
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], f),
    )


def _eval_pchip_vec(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a 3D Vector curve component-wise with PCHIP splines."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1].x) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].y) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].z) for k in keys], f),
    )


def _eval_pchip_dir(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a C1 smooth unit-direction arc passing cleanly through each key."""
    norm_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(norm_keys, f))


def _slerp_mat3(ma: Matrix, mb: Matrix, alpha: float) -> Matrix:
    """Shortest-arc SO(3) geodesic SLERP between two 3x3 rotation matrices."""
    qa = ma.to_quaternion().normalized()
    qb = mb.to_quaternion().normalized()
    if qa.dot(qb) < 0.0:
        qb = -qb
    return qa.slerp(qb, clamp(alpha, 0.0, 1.0)).to_matrix()


def _compute_spine2_frame(
    rig: RigInfo,
    hips_pos: Vector,
    R_body: Matrix,
    hips_rot: Tuple[float, float, float],
    spine_rot: Tuple[float, float, float],
) -> Tuple[Vector, Matrix]:
    """Compute exact Spine2 world position and cumulative delta rotation R_cum."""
    R_hips_local = char_rot_matrix(*hips_rot)
    R_hips_w = R_body @ R_hips_local @ rig.rest_R["Hips"]

    sp, sy, sr = spine_rot
    R_cum = R_body @ R_hips_local
    spine_R: Dict[str, Matrix] = {}
    for sname, w in (("Spine", 0.28), ("Spine1", 0.34), ("Spine2", 0.38)):
        R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
        spine_R[sname] = R_cum @ rig.rest_R[sname]

    p_spine = hips_pos + R_hips_w @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + spine_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + spine_R["Spine1"] @ rig.local_head_offset["Spine2"]
    return p_spine2, R_cum


def _apply_continuous_head(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    R_cum: Matrix,
    head_world_rot: Tuple[float, float, float],
    head_local_rot: Tuple[float, float, float],
    tuck_weight: float,
) -> None:
    """Blend smoothly between world-locked tactical gaze and body-tucked helmet."""
    R_world_target = char_rot_matrix(*head_world_rot)
    R_tuck_target = R_cum @ char_rot_matrix(*head_local_rot)
    R_head_delta = _slerp_mat3(R_world_target, R_tuck_target, tuck_weight)
    R_neck_delta = _slerp_mat3(R_cum, R_head_delta, 0.45)

    world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]


def _apply_smooth_forearm_twist(
    world_R: Dict[str, Matrix],
    side: str,
) -> None:
    """Replace hard 0.20 projection cutoff in solve_arm_ik with exact bend-plane C1 ramp."""
    arm_name = "LeftArm" if side == "L" else "RightArm"
    fa_name = "LeftForeArm" if side == "L" else "RightForeArm"
    hand_name = "LeftHand" if side == "L" else "RightHand"

    # R_arm.col[2] is orthogonal to the upper-arm/forearm bend plane at all elbow flexion angles
    f_dir = safe_norm(world_R[fa_name].col[1])
    z_plane = safe_norm(world_R[arm_name].col[2])
    R_fa_base = basis_from_y_and_z(f_dir, z_plane)
    x_base = R_fa_base.col[0]

    hand_x = world_R[hand_name].col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    proj_len = hand_x_proj.length
    # Smoothly ramps from 0 at proj<=0.14 (exact match to trooper_low_ready_pose where proj=0.13)
    # up to 1.0 at proj>=0.38 so crossing 0.20 never triggers a single-frame pronation snap.
    blend_w = _smoothstep(0.14, 0.38, proj_len)
    if blend_w > 1e-5 and proj_len > 1e-4:
        hand_x_unit = hand_x_proj / proj_len
        dot_x = clamp(x_base.dot(hand_x_unit), -1.0, 1.0)
        cross_x = x_base.cross(hand_x_unit)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = blend_w * math.radians(48.0) * math.sin(raw_twist)
        world_R[fa_name] = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        world_R[fa_name] = R_fa_base


def _apply_blended_leg_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    R_body: Matrix,
    side: str,
    foot_ball_w: Vector,
    knee_pole_w: Vector,
    gnd_yaw: float,
    gnd_pitch: float,
    gnd_roll: float,
    tuck_yaw: float,
    tuck_pitch: float,
    tuck_weight: float,
) -> None:
    """Exact 2-bone leg IK with unified blended ankle rotation and smooth metatarsal toe bend."""
    up_name = "LeftUpLeg" if side == "L" else "RightUpLeg"
    lo_name = "LeftLeg" if side == "L" else "RightLeg"
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"
    b2a = rig.l_ball_to_ankle if side == "L" else rig.r_ball_to_ankle

    R_gnd_delta = (
        Matrix.Rotation(math.radians(gnd_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-gnd_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(gnd_pitch), 3, "X")
    )
    R_tuck_delta = (
        R_body
        @ Matrix.Rotation(math.radians(tuck_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(tuck_pitch), 3, "X")
    )
    R_ft_delta = _slerp_mat3(R_gnd_delta, R_tuck_delta, tuck_weight)

    ankle_target = foot_ball_w + R_ft_delta @ b2a
    hip_head = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_name]
    knee_pos, ankle_pos = solve_2bone_ik(
        hip_head, ankle_target, rig.rest_len[up_name], rig.rest_len[lo_name], knee_pole_w
    )
    u_dir = safe_norm(knee_pos - hip_head)
    l_dir = safe_norm(ankle_pos - knee_pos)
    leg_line = safe_norm(ankle_pos - hip_head, u_dir)
    knee_out = (knee_pos - hip_head) - leg_line * (knee_pos - hip_head).dot(leg_line)
    knee_out = safe_norm(knee_out, knee_pole_w)

    world_R[up_name] = basis_from_y_and_z(u_dir, knee_out)
    world_R[lo_name] = basis_from_y_and_z(l_dir, knee_out)
    world_R[ft_name] = R_ft_delta @ rig.rest_R[ft_name]

    # Wide smooth metatarsal unbend keeps toe flat on floor during launch/catch with zero pops
    pitch_w = _smoothstep(0.0, 8.0, gnd_pitch)
    height_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.220, foot_ball_w.z)
    flat_w = pitch_w * height_w * (1.0 - tuck_weight)

    R_toe_free = R_ft_delta @ rig.rest_R[toe_name]
    R_toe_flat = (
        Matrix.Rotation(math.radians(gnd_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-gnd_roll * 0.5), 3, "Y")
        @ rig.rest_R[toe_name]
    )
    world_R[toe_name] = _slerp_mat3(R_toe_free, R_toe_flat, flat_w)
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA diagonal forward right-shoulder combat roll for 501st Clone Trooper."""
    idle = trooper_low_ready_pose()

    # Exact canonical Spine2-local rifle coordinates at f00 / f46 for seamless entry & exit
    p_sp2_idle, R_cum_idle = _compute_spine2_frame(
        rig, idle["hips_pos"], Matrix.Identity(3), idle["hips_rot"], idle["spine_rot"]
    )
    R_cum_idle_T = R_cum_idle.transposed()
    idle_rifle_pos_chest = R_cum_idle_T @ (idle["rifle_pos"] - p_sp2_idle)
    idle_rifle_dir_chest = safe_norm(R_cum_idle_T @ idle["rifle_dir"])
    idle_rifle_up_chest = safe_norm(R_cum_idle_T @ idle["rifle_up"])
    idle_r_elbow_chest = safe_norm(R_cum_idle_T @ idle["r_elbow_pole"])
    idle_l_elbow_chest = safe_norm(R_cum_idle_T @ idle["l_elbow_pole"])

    # -------------------------------------------------------------------------
    # Stage 1: Full-Body Diagonal Roll Angles (0 -> +360 deg forward somersault)
    #   - Positive body_roll_side drops the RIGHT shoulder down into dive contact
    #     while lifting the LEFT shoulder, helmet, and DC-15S above the ground.
    #   - Sash progression (+26 -> 0 -> -14 -> 0) rolls diagonally across right
    #     shoulder blade -> mid-back -> left hip -> upright catch-step.
    #   - Reaches ~288 deg by f26 so the trooper drives explosively onto his feet
    #     with zero passive turtle-on-back hover.
    # -------------------------------------------------------------------------
    roll_pitch_keys = [
        (0.0, 0.0),
        (4.0, 5.5),
        (8.0, 30.0),
        (13.0, 89.0),
        (19.0, 168.0),
        (22.0, 214.0),
        (26.0, 282.0),
        (30.0, 333.0),
        (34.0, 352.5),
        (39.0, 359.0),
        (46.0, 360.0),
    ]
    roll_side_keys = [
        (0.0, 0.0),
        (5.0, 11.0),
        (11.0, 26.0),
        (16.0, 25.0),
        (21.0, 4.0),
        (25.5, -14.0),
        (29.5, -8.0),
        (34.5, -2.0),
        (40.5, 0.0),
        (46.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Grounded Center-of-Mass Trajectory
    #   - Tighter ground-contact curve through right-shoulder entry (f13: 0.490m),
    #     upper-back inversion (f19: 0.518m), and dynamic roll-up onto catching
    #     feet (f26: 0.435m) with zero helmet clipping and zero silhouette artifacts.
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, idle["hips_pos"]),
        (4.0, v3(-0.014, 0.024, 0.785)),
        (8.0, v3(-0.028, -0.055, 0.595)),
        (11.0, v3(-0.036, -0.080, 0.545)),
        (13.5, v3(-0.036, -0.072, 0.514)),
        (16.5, v3(-0.024, -0.040, 0.542)),
        (19.5, v3(-0.006, -0.008, 0.530)),
        (22.5, v3(0.014, 0.015, 0.485)),
        (26.0, v3(0.024, -0.018, 0.445)),
        (29.5, v3(0.016, -0.048, 0.488)),
        (33.0, v3(0.008, -0.055, 0.585)),
        (37.5, v3(0.003, -0.024, 0.785)),
        (42.0, v3(0.001, -0.005, 0.924)),
        (46.0, idle["hips_pos"]),
    ]
    hips_rot_keys = [
        (0.0, idle["hips_rot"]),
        (5.0, (24.0, 6.0, -4.0)),
        (10.0, (32.0, 14.0, -3.0)),
        (16.0, (32.0, 10.0, 0.0)),
        (21.5, (28.0, 2.0, 2.0)),
        (26.5, (26.0, -8.0, 3.0)),
        (32.5, (23.0, -14.0, 1.5)),
        (39.0, (9.5, -16.0, 0.4)),
        (46.0, idle["hips_rot"]),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Deep Spherical Spine Curl & Counter-Torque (Trails Hips ~1.5f)
    # -------------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, idle["spine_rot"]),
        (6.0, (30.0, 12.0, -4.0)),
        (12.0, (48.0, 16.0, -2.0)),
        (18.0, (50.0, 8.0, 2.0)),
        (23.0, (44.0, -2.0, 3.0)),
        (27.5, (34.0, -8.0, 2.0)),
        (33.5, (22.0, -8.0, 0.8)),
        (40.0, (9.0, -5.0, 0.2)),
        (46.0, idle["spine_rot"]),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Helmet Tuck & Early Horizon Threat Re-Acquisition
    # -------------------------------------------------------------------------
    head_tuck_w_keys = [
        (0.0, 0.0),
        (3.5, 0.28),
        (8.5, 0.90),
        (12.0, 1.0),
        (22.5, 1.0),
        (27.0, 0.40),
        (31.5, 0.08),
        (36.0, 0.0),
        (46.0, 0.0),
    ]
    head_world_rot_keys = [
        (0.0, idle["head_rot"]),
        (5.0, (10.0, 8.0, 4.0)),
        (27.5, (12.0, -4.0, 0.0)),
        (32.5, (6.5, -2.0, 0.0)),
        (38.5, (2.2, 0.0, 0.0)),
        (46.0, idle["head_rot"]),
    ]
    head_local_rot_keys = [
        (0.0, (16.0, 14.0, 6.0)),
        (8.0, (30.0, 30.0, 14.0)),
        (15.0, (44.0, 34.0, 22.0)),
        (20.5, (38.0, 24.0, 14.0)),
        (26.0, (18.0, 8.0, 3.0)),
        (34.0, (5.0, 1.5, 0.0)),
        (46.0, (0.0, 0.0, 0.0)),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Grounded Launch -> Asymmetric Tuck -> Dynamic Catch-Step Kick-Out
    #   - Staggered athletic leg tuck through inversion (no mirror-symmetric ears).
    #   - Right foot sweeps swiftly underneath to kiss near the floor at f26..f29
    #     while lead left leg whips forward-down to stomp solidly at f30.5 (0.51s)
    #     and right foot anchors at f31.5 (0.53s) — zero hovering at f26!
    # -------------------------------------------------------------------------
    l_tuck_w_keys = [
        (0.0, 0.0),
        (4.0, 0.0),
        (9.0, 0.52),
        (13.5, 1.0),
        (20.0, 1.0),
        (24.5, 0.46),
        (29.5, 0.0),
        (46.0, 0.0),
    ]
    r_tuck_w_keys = [
        (0.0, 0.0),
        (3.5, 0.0),
        (8.5, 0.52),
        (13.0, 1.0),
        (21.5, 1.0),
        (26.0, 0.42),
        (30.5, 0.0),
        (46.0, 0.0),
    ]

    l_foot_gnd_keys = [
        (0.0, idle["l_foot"]),
        (5.5, v3(0.185, -0.175, FOOT_SOLE_Z)),
        (9.5, v3(0.180, -0.055, FOOT_SOLE_Z + 0.140)),
        (23.5, v3(0.202, -0.340, FOOT_SOLE_Z + 0.160)),
        (26.5, v3(0.205, -0.320, FOOT_SOLE_Z + 0.055)),
        (30.5, v3(0.198, -0.250, FOOT_SOLE_Z)),
        (36.5, v3(0.190, -0.200, FOOT_SOLE_Z)),
        (42.0, v3(0.183, -0.155, FOOT_SOLE_Z)),
        (46.0, idle["l_foot"]),
    ]
    l_gnd_yaw_keys = [
        (0.0, 12.0),
        (6.0, 8.0),
        (27.0, 14.0),
        (30.5, 14.0),
        (40.0, 12.5),
        (46.0, 12.0),
    ]
    l_gnd_pitch_keys = [
        (0.0, 0.0),
        (5.5, 14.0),
        (9.5, 34.0),
        (24.5, -5.0),
        (28.0, -2.0),
        (30.5, 0.0),
        (37.5, 0.0),
        (46.0, 0.0),
    ]
    l_gnd_roll_keys = [
        (0.0, 0.0),
        (6.0, 2.5),
        (30.5, 1.5),
        (41.0, 0.0),
        (46.0, 0.0),
    ]

    r_foot_gnd_keys = [
        (0.0, idle["r_foot"]),
        (5.5, v3(-0.205, 0.225, FOOT_SOLE_Z)),
        (9.0, v3(-0.195, 0.265, FOOT_SOLE_Z + 0.105)),
        (21.5, v3(-0.220, -0.220, FOOT_SOLE_Z + 0.420)),
        (24.5, v3(-0.255, -0.090, FOOT_SOLE_Z + 0.135)),
        (27.5, v3(-0.222, 0.145, FOOT_SOLE_Z + 0.042)),
        (31.5, v3(-0.212, 0.220, FOOT_SOLE_Z)),
        (38.0, v3(-0.206, 0.180, FOOT_SOLE_Z)),
        (43.0, v3(-0.201, 0.148, FOOT_SOLE_Z)),
        (46.0, idle["r_foot"]),
    ]
    r_gnd_yaw_keys = [
        (0.0, -24.0),
        (6.0, -14.0),
        (28.0, -18.0),
        (31.5, -20.0),
        (41.0, -23.0),
        (46.0, -24.0),
    ]
    r_gnd_pitch_keys = [
        (0.0, 0.0),
        (5.5, 32.0),
        (9.0, 44.0),
        (26.0, 38.0),
        (31.5, 30.0),
        (38.5, 10.0),
        (43.5, 0.0),
        (46.0, 0.0),
    ]
    r_gnd_roll_keys = [
        (0.0, 0.0),
        (6.0, -2.5),
        (31.5, -1.5),
        (42.0, 0.0),
        (46.0, 0.0),
    ]

    # Body-local tucked foot offsets relative to hips_pos (rotated by R_body)
    # Asymmetric stagger through inversion (left knee leading, right heel tighter),
    # flowing seamlessly into right-foot under-tuck and left-foot forward kick-out.
    l_foot_tuck_off_keys = [
        (0.0, v3(0.18, -0.14, -0.46)),
        (9.5, v3(0.17, 0.02, -0.37)),
        (16.0, v3(0.17, 0.04, -0.36)),
        (20.5, v3(0.18, -0.06, -0.38)),
        (25.0, v3(0.20, -0.22, -0.44)),
        (30.5, v3(0.20, -0.25, -0.50)),
        (46.0, v3(0.18, -0.14, -0.94)),
    ]
    r_foot_tuck_off_keys = [
        (0.0, v3(-0.18, 0.14, -0.46)),
        (9.5, v3(-0.17, 0.14, -0.37)),
        (16.0, v3(-0.17, 0.18, -0.35)),
        (20.5, v3(-0.20, 0.14, -0.38)),
        (25.5, v3(-0.22, 0.10, -0.47)),
        (31.5, v3(-0.21, 0.22, -0.50)),
        (46.0, v3(-0.20, 0.14, -0.94)),
    ]
    l_tuck_pitch_keys = [
        (0.0, 20.0),
        (10.5, 40.0),
        (19.5, 38.0),
        (25.0, 12.0),
        (30.5, 0.0),
        (46.0, 0.0),
    ]
    r_tuck_pitch_keys = [
        (0.0, 26.0),
        (10.5, 44.0),
        (20.0, 46.0),
        (26.0, 36.0),
        (31.5, 30.0),
        (46.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 6: Spine2-Chest-Locked DC-15S Two-Handed Combat Cradle
    #   - Authored in live Spine2 chest coordinates (+X left, -Y front, +Z up).
    #   - Clears left knee cleanly during f06 dive coil (rifleMinZ >= 0.28m),
    #     hugs outside lower chestplate through shoulder roll & inversion, and
    #     lifts briskly onto a forward threat line in the f33 catch-step lunge.
    # -------------------------------------------------------------------------
    rifle_pos_chest_keys = [
        (0.0, idle_rifle_pos_chest),
        (5.5, v3(-0.142, -0.278, -0.102)),
        (11.5, v3(-0.095, -0.272, -0.118)),
        (19.0, v3(-0.080, -0.275, -0.112)),
        (25.0, v3(-0.115, -0.288, -0.115)),
        (32.5, v3(-0.165, -0.292, -0.105)),
        (38.5, v3(-0.176, -0.276, -0.128)),
        (46.0, idle_rifle_pos_chest),
    ]
    rifle_dir_chest_keys = [
        (0.0, idle_rifle_dir_chest),
        (5.5, safe_norm(v3(0.56, -0.82, 0.08))),
        (12.0, safe_norm(v3(0.84, -0.49, 0.24))),
        (19.0, safe_norm(v3(0.84, -0.49, 0.24))),
        (25.5, safe_norm(v3(0.64, -0.76, -0.02))),
        (32.5, safe_norm(v3(0.38, -0.92, -0.04))),
        (39.0, safe_norm(v3(0.45, -0.82, -0.35))),
        (46.0, idle_rifle_dir_chest),
    ]
    rifle_up_chest_keys = [
        (0.0, idle_rifle_up_chest),
        (6.0, safe_norm(v3(0.08, 0.16, 0.98))),
        (13.0, safe_norm(v3(-0.14, 0.36, 0.92))),
        (21.0, safe_norm(v3(-0.14, 0.38, 0.91))),
        (27.5, safe_norm(v3(0.08, 0.20, 0.97))),
        (35.0, safe_norm(v3(0.20, 0.12, 0.97))),
        (46.0, idle_rifle_up_chest),
    ]
    r_elbow_chest_keys = [
        (0.0, idle_r_elbow_chest),
        (7.0, safe_norm(v3(-0.64, 0.36, -0.68))),
        (15.0, safe_norm(v3(-0.58, 0.30, -0.76))),
        (24.0, safe_norm(v3(-0.60, 0.34, -0.72))),
        (33.0, safe_norm(v3(-0.68, 0.44, -0.58))),
        (46.0, idle_r_elbow_chest),
    ]
    l_elbow_chest_keys = [
        (0.0, idle_l_elbow_chest),
        (7.0, safe_norm(v3(0.48, 0.36, -0.80))),
        (15.0, safe_norm(v3(0.42, 0.30, -0.86))),
        (24.0, safe_norm(v3(0.46, 0.34, -0.82))),
        (33.0, safe_norm(v3(0.50, 0.38, -0.78))),
        (46.0, idle_l_elbow_chest),
    ]
    shrug_keys = [
        (0.0, idle["shrug"]),
        (6.0, 0.28),
        (13.0, 0.35),
        (22.0, 0.35),
        (29.5, 0.29),
        (35.0, 0.24),
        (46.0, idle["shrug"]),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            hp, wr = solve_pose_spec(rig, idle, prev_wr=prev_wr)
            prev_wr = wr
            frames.append((hp, wr))
            continue

        f = float(fr)
        roll_pitch = _eval_pchip_scalar(roll_pitch_keys, f)
        roll_side = _eval_pchip_scalar(roll_side_keys, f)
        R_body = (
            Matrix.Rotation(math.radians(-roll_side), 3, "Y")
            @ Matrix.Rotation(math.radians(roll_pitch), 3, "X")
        )
        R_body_T = R_body.transposed()

        hips_pos = _eval_pchip_vec(hips_pos_keys, f)
        hips_rot = _eval_pchip_tuple3(hips_rot_keys, f)
        spine_rot = _eval_pchip_tuple3(spine_rot_keys, f)
        pivot = hips_pos

        # Live Spine2 world frame for collision-free rifle placement
        p_sp2, R_cum = _compute_spine2_frame(rig, hips_pos, R_body, hips_rot, spine_rot)

        rifle_pos_w = p_sp2 + R_cum @ _eval_pchip_vec(rifle_pos_chest_keys, f)
        rifle_dir_w = safe_norm(R_cum @ _eval_pchip_dir(rifle_dir_chest_keys, f))
        rifle_up_w = safe_norm(R_cum @ _eval_pchip_dir(rifle_up_chest_keys, f))
        r_elbow_w = safe_norm(R_cum @ _eval_pchip_dir(r_elbow_chest_keys, f))
        l_elbow_w = safe_norm(R_cum @ _eval_pchip_dir(l_elbow_chest_keys, f))

        # Blend world-grounded feet and body-local tucked feet seamlessly in world space
        l_tw = clamp(_eval_pchip_scalar(l_tuck_w_keys, f), 0.0, 1.0)
        r_tw = clamp(_eval_pchip_scalar(r_tuck_w_keys, f), 0.0, 1.0)

        l_gnd_w = _eval_pchip_vec(l_foot_gnd_keys, f)
        r_gnd_w = _eval_pchip_vec(r_foot_gnd_keys, f)
        l_tuck_w = pivot + R_body @ _eval_pchip_vec(l_foot_tuck_off_keys, f)
        r_tuck_w = pivot + R_body @ _eval_pchip_vec(r_foot_tuck_off_keys, f)

        l_foot_w = l_gnd_w.lerp(l_tuck_w, l_tw)
        r_foot_w = r_gnd_w.lerp(r_tuck_w, r_tw)

        if l_foot_w.z < FOOT_SOLE_Z:
            l_foot_w = v3(l_foot_w.x, l_foot_w.y, FOOT_SOLE_Z)
        if r_foot_w.z < FOOT_SOLE_Z:
            r_foot_w = v3(r_foot_w.x, r_foot_w.y, FOOT_SOLE_Z)

        l_gnd_yaw = _eval_pchip_scalar(l_gnd_yaw_keys, f)
        l_gnd_pitch = _eval_pchip_scalar(l_gnd_pitch_keys, f)
        l_gnd_roll = _eval_pchip_scalar(l_gnd_roll_keys, f)
        r_gnd_yaw = _eval_pchip_scalar(r_gnd_yaw_keys, f)
        r_gnd_pitch = _eval_pchip_scalar(r_gnd_pitch_keys, f)
        r_gnd_roll = _eval_pchip_scalar(r_gnd_roll_keys, f)

        l_tuck_pitch = _eval_pchip_scalar(l_tuck_pitch_keys, f)
        r_tuck_pitch = _eval_pchip_scalar(r_tuck_pitch_keys, f)

        l_kp_gnd = safe_norm(Matrix.Rotation(math.radians(l_gnd_yaw), 3, "Z") @ v3(0.22, -1.0, 0.14))
        r_kp_gnd = safe_norm(Matrix.Rotation(math.radians(r_gnd_yaw), 3, "Z") @ v3(-0.22, -1.0, 0.14))
        l_kp_tuck = safe_norm(R_body @ v3(0.24, -0.95, 0.22))
        r_kp_tuck = safe_norm(R_body @ v3(-0.24, -0.95, 0.22))
        l_kp_w = safe_norm(l_kp_gnd.lerp(l_kp_tuck, l_tw))
        r_kp_w = safe_norm(r_kp_gnd.lerp(r_kp_tuck, r_tw))

        # Convert world arm targets into solve_pose_spec pre-R_body local frame
        rifle_pos_spec = pivot + R_body_T @ (rifle_pos_w - pivot)
        rifle_dir_spec = safe_norm(R_body_T @ rifle_dir_w)
        rifle_up_spec = safe_norm(R_body_T @ rifle_up_w)
        r_elbow_spec = safe_norm(R_body_T @ r_elbow_w)
        l_elbow_spec = safe_norm(R_body_T @ l_elbow_w)

        spec = make_pose(
            hips_pos=hips_pos,
            hips_rot=hips_rot,
            body_roll_pitch=roll_pitch,
            body_roll_side=roll_side,
            body_roll_pivot=pivot,
            spine_rot=spine_rot,
            head_rot=(0.0, 0.0, 0.0),
            head_world_lock=False,
            arm_mode="rifle_2h",
            rifle_pos=rifle_pos_spec,
            rifle_dir=rifle_dir_spec,
            rifle_up=rifle_up_spec,
            rifle_fore_dist=0.27,
            r_elbow_pole=r_elbow_spec,
            l_elbow_pole=l_elbow_spec,
            shrug=_eval_pchip_scalar(shrug_keys, f),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)

        # Bend-plane-invariant smooth C1 forearm pronation (zero snap at 0.20 cutoff)
        _apply_smooth_forearm_twist(wr, "R")
        _apply_smooth_forearm_twist(wr, "L")

        # Smooth zero-pop head/neck orientation across world-locked <-> tucked phases
        head_tw = clamp(_eval_pchip_scalar(head_tuck_w_keys, f), 0.0, 1.0)
        _apply_continuous_head(
            rig,
            wr,
            R_cum,
            _eval_pchip_tuple3(head_world_rot_keys, f),
            _eval_pchip_tuple3(head_local_rot_keys, f),
            head_tw,
        )

        # Unified exact 2-bone leg IK with smooth ankle & metatarsal toe bend
        _apply_blended_leg_ik(
            rig, wr, hp, R_body, "L", l_foot_w, l_kp_w,
            l_gnd_yaw, l_gnd_pitch, l_gnd_roll, 6.0, l_tuck_pitch, l_tw,
        )
        _apply_blended_leg_ik(
            rig, wr, hp, R_body, "R", r_foot_w, r_kp_w,
            r_gnd_yaw, r_gnd_pitch, r_gnd_roll, -6.0, r_tuck_pitch, r_tw,
        )

        prev_wr = wr
        frames.append((hp, wr))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    ground_clip_feet(rig, frames, mode="body_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(21.5 / FPS, 2),
        "footsteps": [round(30.5 / FPS, 2), round(31.5 / FPS, 2)],
    }
    return frames, meta
