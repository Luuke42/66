"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_dodge_roll_b (trooper)
Explosive Star Wars Battlefront II / The Division diagonal backward combat shoulder roll
for the 501st Legion Phase II Clone Trooper (48 frames / 0.80s @ 60 FPS):
  - f00 -> f08 (0.00s -> 0.13s): Reactive drop-back crouch & pre-load — lead (left) boot
                                 drives hips sharply down and rearward while rear foot
                                 gathers cleanly beneath the center of mass, torso rounds
                                 into a protective C-curve, and DC-15S tucks snug across
                                 the chest while visor tracks the forward threat.
  - f08 -> f16 (0.13s -> 0.27s): Grounded diagonal back roll — pelvis and rounded backplate
                                 roll flush across Z=0 toward the left scapula; upper spine
                                 curves slightly right (+roll) and chin tucks hard right
                                 toward the elevated right collarbone so the Phase II helmet
                                 clears the floor cleanly while thighs coil tightly overhead.
  - f16 -> f24 (0.27s -> 0.40s): Tight coiled inverted apex (~0.37s) over left shoulder
                                 blade — strong diagonal left-scapula bank (-46 deg) keeps
                                 left shoulder grounded while hips arc smoothly overhead
                                 and staggered tucked boots whip past the left shoulder,
                                 with the DC-15S cradled safely clear of helmet and floor.
  - f24 -> f34 (0.40s -> 0.57s): Explosive whip-over & staggered boot-plant catch — rear
                                 right boot drives down first (0.50s) followed by lead left
                                 boot (0.55s), lifting chest rapidly off the rolling shoulder,
                                 sweeping the DC-15S cleanly onto the forward threat line,
                                 and locking visor onto horizon.
  - f34 -> f48 (0.57s -> 0.80s): Weighty hip-led athletic recovery with progressive
                                 lumbar-to-thoracic uncurling, rear heel settling, and
                                 composed DC-15S return to exact tactical low-ready stance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Quaternion, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    basis_from_y_and_z,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    lerp,
    safe_norm,
    solve_2bone_ik,
    solve_leg_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_dodge_roll_b"
VARIANT = "trooper"

# 48 frames @ 60 FPS = 0.8000s (+4.3% vs 46f baseline; smooth C1 full 360-deg roll)
TOTAL_FRAMES = 48
RIFLE_FORE_DIST = 0.27


# ---------------------------------------------------------------------------
# Fritsch-Carlson Monotone Cubic Hermite (PCHIP) & Smooth Blending Utilities
# ---------------------------------------------------------------------------
def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute C1-smooth monotone cubic Hermite slopes with zero-velocity endpoints."""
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
    """Evaluate a 3-tuple curve component-wise using PCHIP splines."""
    return (
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], f),
    )


def _eval_pchip_vec(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a 3D Vector curve component-wise using PCHIP splines."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1].x) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].y) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].z) for k in keys], f),
    )


def _eval_pchip_dir(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth C1 unit-direction arc through normalized key vectors."""
    norm_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(norm_keys, f))


def _smootherstep(edge0: float, edge1: float, x: float) -> float:
    """C2-continuous quintic smoothstep from edge0 to edge1."""
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _window_envelope(f: float, in_a: float, in_b: float, out_a: float, out_b: float) -> float:
    """Smooth C2 plateau envelope: 0 before in_a, 1 on [in_b, out_a], 0 after out_b."""
    if f <= in_a or f >= out_b:
        return 0.0
    if f < in_b:
        return _smootherstep(in_a, in_b, f)
    if f > out_a:
        return 1.0 - _smootherstep(out_a, out_b, f)
    return 1.0


def _lagged_frame(f: float, max_lag: float) -> float:
    """Phase-delayed frame index that vanishes smoothly at clip boundaries."""
    u = clamp(f / float(TOTAL_FRAMES), 0.0, 1.0)
    window = math.sin(math.pi * u) ** 1.4
    return clamp(f - max_lag * window, 0.0, float(TOTAL_FRAMES))


def _slerp_mat3(ma: Matrix, mb: Matrix, t: float) -> Matrix:
    """Shortest-arc geodesic SLERP between two 3x3 rotation matrices."""
    qa = ma.to_quaternion().normalized()
    qb = mb.to_quaternion().normalized()
    if qa.dot(qb) < 0.0:
        qb = -qb
    return qa.slerp(qb, clamp(t, 0.0, 1.0)).to_matrix()


def _solve_arm_ik_smooth(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.25,
) -> None:
    """Solve clavicle follow-through + 2-bone arm IK with C2-smooth forearm twist taper.

    Matches core.solve_arm_ik identically at trooper_low_ready_pose() boundaries
    while eliminating the discontinuous 0.20 projection cliff on forearm pronation.
    """
    sh_name = "LeftShoulder" if side == "L" else "RightShoulder"
    arm_name = "LeftArm" if side == "L" else "RightArm"
    fa_name = "LeftForeArm" if side == "L" else "RightForeArm"
    hand_name = "LeftHand" if side == "L" else "RightHand"

    R_sh_base = world_R["Spine2"] @ rig.local_rest_R[sh_name]
    sh_head = spine2_pos + world_R["Spine2"] @ rig.local_head_offset[sh_name]
    sh_rest_dir = safe_norm(R_sh_base.col[1])

    to_hand = safe_norm(hand_target - sh_head, sh_rest_dir)
    dq_sh = sh_rest_dir.rotation_difference(to_hand)
    dq_sh = Quaternion().slerp(dq_sh, clamp(shrug_factor, 0.0, 0.45))
    world_R[sh_name] = dq_sh.to_matrix() @ R_sh_base

    arm_head = sh_head + world_R[sh_name] @ rig.local_head_offset[arm_name]
    l1 = rig.rest_len[arm_name]
    l2 = rig.rest_len[fa_name]

    elbow_pos, end_pos = solve_2bone_ik(arm_head, hand_target, l1, l2, elbow_pole)

    u_dir = safe_norm(elbow_pos - arm_head)
    f_dir = safe_norm(end_pos - elbow_pos)

    arm_line = safe_norm(end_pos - arm_head, u_dir)
    elbow_out = (elbow_pos - arm_head) - arm_line * (elbow_pos - arm_head).dot(arm_line)
    if elbow_out.length < 1e-4:
        elbow_out = elbow_pole
    elbow_out = safe_norm(elbow_out, elbow_pole)

    x_arm = elbow_out if side == "L" else -elbow_out
    R_arm = basis_from_y_and_x(u_dir, x_arm)
    R_fa_base = basis_from_y_and_x(f_dir, x_arm)

    hand_x = hand_world_R.col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    proj_len = hand_x_proj.length
    taper = _smootherstep(0.18, 0.42, proj_len)
    if taper > 1e-4 and proj_len > 1e-4:
        hand_x_proj = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hand_x_proj), -1.0, 1.0)
        cross_x = fa_x.cross(hand_x_proj)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = math.radians(48.0) * math.sin(raw_twist) * taper
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def _solve_general_leg_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    side: str,
    foot_ball_pos: Vector,
    R_foot_delta: Matrix,
    knee_pole: Vector,
    toe_flat_weight: float,
    foot_yaw_world_deg: float,
    foot_roll_world_deg: float,
    foot_pitch_world_deg: float,
) -> None:
    """Solve 2-bone analytic leg IK with seamless grounded-to-tucked foot/toe continuity."""
    up_n = "LeftUpLeg" if side == "L" else "RightUpLeg"
    lo_n = "LeftLeg" if side == "L" else "RightLeg"
    ft_n = "LeftFoot" if side == "L" else "RightFoot"
    toe_n = "LeftToeBase" if side == "L" else "RightToeBase"
    end_n = "LeftToe_End" if side == "L" else "RightToe_End"
    ball_to_ankle = rig.l_ball_to_ankle if side == "L" else rig.r_ball_to_ankle

    ankle_target = foot_ball_pos + R_foot_delta @ ball_to_ankle
    hip_head = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_n]
    knee_pos, ankle_pos = solve_2bone_ik(
        hip_head, ankle_target, rig.rest_len[up_n], rig.rest_len[lo_n], knee_pole
    )
    u_dir = safe_norm(knee_pos - hip_head)
    l_dir = safe_norm(ankle_pos - knee_pos)

    leg_line = safe_norm(ankle_pos - hip_head, u_dir)
    knee_out = (knee_pos - hip_head) - leg_line * (knee_pos - hip_head).dot(leg_line)
    if knee_out.length < 1e-4:
        knee_out = knee_pole
    knee_out = safe_norm(knee_out, knee_pole)

    world_R[up_n] = basis_from_y_and_z(u_dir, knee_out)
    world_R[lo_n] = basis_from_y_and_z(l_dir, knee_out)
    world_R[ft_n] = R_foot_delta @ rig.rest_R[ft_n]

    R_toe_air = R_foot_delta @ rig.rest_R[toe_n]
    if toe_flat_weight > 1e-4:
        lift_u = clamp((foot_ball_pos.z - (FOOT_SOLE_Z + 0.002)) / 0.085, 0.0, 1.0)
        air_w = lift_u * lift_u * (3.0 - 2.0 * lift_u)
        toe_pitch = foot_pitch_world_deg * air_w * 0.72 if foot_pitch_world_deg > 0.0 else foot_pitch_world_deg
        toe_roll = foot_roll_world_deg * lerp(0.45, 1.0, air_w)
        R_toe_flat = (
            Matrix.Rotation(math.radians(foot_yaw_world_deg), 3, "Z")
            @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
            @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
            @ rig.rest_R[toe_n]
        )
        world_R[toe_n] = _slerp_mat3(R_toe_air, R_toe_flat, toe_flat_weight)
    else:
        world_R[toe_n] = R_toe_air
    world_R[end_n] = world_R[toe_n] @ rig.local_rest_R[end_n]


def _directional_armor_floor_pass(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Enforce exact directional Clone P2 armor/helmet/boot floor clearance with C1 smoothness."""
    n = len(frames)
    raw_dz = [0.0] * n

    # Exact local surface probe points in character-rest frame relative to each bone head
    bone_probes: Dict[str, Tuple[Vector, ...]] = {
        "Hips": (
            v3(0.0, 0.185, -0.02),
            v3(0.0, 0.165, -0.10),
            v3(0.165, 0.130, -0.04),
            v3(-0.165, 0.130, -0.04),
        ),
        "Spine": (v3(0.0, 0.175, 0.04),),
        "Spine1": (v3(0.0, 0.175, 0.06), v3(0.145, 0.145, 0.06), v3(-0.145, 0.145, 0.06)),
        "Spine2": (
            v3(0.0, 0.170, 0.06),
            v3(0.180, 0.155, 0.06),
            v3(-0.180, 0.155, 0.06),
            v3(0.0, -0.180, 0.04),
        ),
        "LeftArm": (
            v3(0.180, 0.06, 0.04),
            v3(0.160, 0.135, 0.01),
            v3(0.150, -0.06, 0.01),
            v3(0.125, 0.06, -0.145),
        ),
        "RightArm": (
            v3(-0.180, 0.06, 0.04),
            v3(-0.160, 0.135, 0.01),
            v3(-0.150, -0.06, 0.01),
            v3(-0.125, 0.06, -0.145),
        ),
        "LeftLeg": (
            v3(0.0, -0.145, 0.02),
            v3(0.0, -0.135, -0.16),
            v3(0.095, -0.11, -0.08),
            v3(0.0, 0.105, -0.16),
        ),
        "RightLeg": (
            v3(0.0, -0.145, 0.02),
            v3(0.0, -0.135, -0.16),
            v3(-0.095, -0.11, -0.08),
            v3(0.0, 0.105, -0.16),
        ),
        "LeftFoot": (
            v3(0.0, 0.085, -0.106),   # Boot heel sole
            v3(0.0, -0.140, -0.094),  # Boot ball sole
        ),
        "RightFoot": (
            v3(0.0, 0.085, -0.106),   # Boot heel sole
            v3(0.0, -0.140, -0.094),  # Boot ball sole
        ),
        "Head": (
            v3(0.0, -0.02, 0.245),   # Helmet crown / fin
            v3(0.0, -0.195, -0.04),  # Helmet chin / snout
            v3(0.0, 0.095, 0.10),    # Helmet occiput
            v3(0.13, -0.02, 0.10),   # Left ear cap
            v3(-0.13, -0.02, 0.10),  # Right ear cap
            v3(0.0, -0.15, 0.16),    # Helmet brow
        ),
    }
    isotropic_radii = (
        ("LeftForeArm", 0.085),
        ("RightForeArm", 0.085),
        ("LeftHand", 0.068),
        ("RightHand", 0.068),
        ("LeftLeg", 0.130),
        ("RightLeg", 0.130),
    )

    for i, (hp, wr) in enumerate(frames):
        pos = rig.fk_positions(wr, hp)
        dz = 0.0
        for bn in ("LeftToeBase", "RightToeBase"):
            if pos[bn].z < FOOT_SOLE_Z:
                dz = max(dz, FOOT_SOLE_Z - pos[bn].z)
        for bn in ("LeftFoot", "RightFoot"):
            if pos[bn].z < 0.088:
                dz = max(dz, 0.088 - pos[bn].z)
        for bn, offsets in bone_probes.items():
            R_delta = wr[bn] @ rig.rest_R[bn].transposed()
            p0 = pos[bn]
            for off in offsets:
                pz = (p0 + R_delta @ off).z
                if pz < 0.002:
                    dz = max(dz, 0.002 - pz)
        for bn, rad in isotropic_radii:
            if pos[bn].z < rad:
                dz = max(dz, rad - pos[bn].z)
        raw_dz[i] = dz

    raw_dz[0] = 0.0
    raw_dz[-1] = 0.0
    smooth_dz = list(raw_dz)
    for _ in range(4):
        nxt = list(smooth_dz)
        for i in range(1, n - 1):
            avg = 0.25 * smooth_dz[i - 1] + 0.50 * smooth_dz[i] + 0.25 * smooth_dz[i + 1]
            nxt[i] = max(raw_dz[i], avg)
        smooth_dz = nxt
    smooth_dz[0] = 0.0
    smooth_dz[-1] = 0.0

    for i in range(n):
        if smooth_dz[i] > 1e-6:
            hp, wr = frames[i]
            frames[i] = (v3(hp.x, hp.y, hp.z + smooth_dz[i]), wr)


# ---------------------------------------------------------------------------
# Main Clip Builder
# ---------------------------------------------------------------------------
def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA diagonal backward combat shoulder roll (trooper_dodge_roll_b)."""
    t_idle = trooper_low_ready_pose()

    idle_hips_pos = t_idle["hips_pos"]
    idle_hips_rot = t_idle["hips_rot"]
    idle_spine_rot = t_idle["spine_rot"]
    idle_head_rot = t_idle["head_rot"]
    idle_l_foot = t_idle["l_foot"]
    idle_l_yaw = t_idle["l_foot_yaw"]
    idle_r_foot = t_idle["r_foot"]
    idle_r_yaw = t_idle["r_foot_yaw"]
    idle_rifle_pos = t_idle["rifle_pos"]
    idle_rifle_dir = safe_norm(t_idle["rifle_dir"])
    idle_rifle_up = safe_norm(t_idle["rifle_up"])
    idle_r_ep = safe_norm(t_idle["r_elbow_pole"])
    idle_l_ep = safe_norm(t_idle["l_elbow_pole"])
    idle_shrug = t_idle["shrug"]

    # Exact idle Spine2 frame so the entire DC-15S trajectory is authored as ONE
    # single C1-smooth chest-space spline matching trooper_low_ready_pose() at f00/f48.
    R_idle_hips = char_rot_matrix(*idle_hips_rot)
    R_idle_cum = R_idle_hips.copy()
    idle_wr = {"Hips": R_idle_hips @ rig.rest_R["Hips"]}
    for sname, w in (("Spine", 0.28), ("Spine1", 0.34), ("Spine2", 0.38)):
        R_idle_cum = R_idle_cum @ char_rot_matrix(
            idle_spine_rot[0] * w, idle_spine_rot[1] * w, idle_spine_rot[2] * w
        )
        idle_wr[sname] = R_idle_cum @ rig.rest_R[sname]
    p_idle_sp = idle_hips_pos + idle_wr["Hips"] @ rig.local_head_offset["Spine"]
    p_idle_sp1 = p_idle_sp + idle_wr["Spine"] @ rig.local_head_offset["Spine1"]
    p_idle_sp2 = p_idle_sp1 + idle_wr["Spine1"] @ rig.local_head_offset["Spine2"]
    R_idle_chest_inv = R_idle_cum.transposed()

    idle_rp_chest = R_idle_chest_inv @ (idle_rifle_pos - p_idle_sp2)
    idle_rd_chest = safe_norm(R_idle_chest_inv @ idle_rifle_dir)
    idle_ru_chest = safe_norm(R_idle_chest_inv @ idle_rifle_up)
    idle_rep_chest = safe_norm(R_idle_chest_inv @ idle_r_ep)
    idle_lep_chest = safe_norm(R_idle_chest_inv @ idle_l_ep)

    # Exact pelvis-local knee poles matching solve_leg_ik(knee_pole_hint=None) at f00/f48
    idle_l_kp_world = safe_norm(Matrix.Rotation(math.radians(idle_l_yaw), 3, "Z") @ v3(0.22, -1.0, 0.10))
    idle_r_kp_world = safe_norm(Matrix.Rotation(math.radians(idle_r_yaw), 3, "Z") @ v3(-0.22, -1.0, 0.10))
    l_knee_pelvis_idle = safe_norm(R_idle_hips.transposed() @ idle_l_kp_world)
    r_knee_pelvis_idle = safe_norm(R_idle_hips.transposed() @ idle_r_kp_world)
    l_knee_pelvis_tuck = safe_norm(v3(0.36, -0.91, 0.20))
    r_knee_pelvis_tuck = safe_norm(v3(-0.36, -0.91, 0.20))

    # Local offset from Hips to coiled torso Center of Mass (mid-Spine1 rolling hub)
    com_offset_local = v3(0.0, 0.015, 0.215)
    idle_com_pos = idle_hips_pos + com_offset_local

    # -------------------------------------------------------------------------
    # Stage 1: Global Roll Orientation (Smooth C1 0 -> -360 deg backward roll)
    # -------------------------------------------------------------------------
    roll_pitch_keys = [
        (0.0, 0.0),
        (4.5, -6.0),
        (8.5, -42.0),
        (12.5, -108.0),
        (16.5, -176.0),
        (21.0, -242.0),
        (25.5, -298.0),
        (30.0, -338.0),
        (34.5, -354.5),
        (40.0, -359.3),
        (48.0, -360.0),
    ]
    roll_side_keys = [
        (0.0, 0.0),
        (5.0, -6.0),
        (9.5, -24.0),
        (14.5, -40.0),
        (19.5, -46.0),
        (24.0, -36.0),
        (28.5, -17.0),
        (34.0, -3.5),
        (40.5, -0.5),
        (48.0, 0.0),
    ]
    spin_yaw_keys = [
        (0.0, 0.0),
        (6.5, 8.0),
        (14.0, 14.0),
        (21.5, 9.0),
        (29.0, -2.0),
        (37.5, -1.0),
        (48.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Grounded Rolling CoM Trajectory (Exact Flush Armor Grounding!)
    # -------------------------------------------------------------------------
    com_pos_keys = [
        (0.0, idle_com_pos),
        (4.5, v3(0.010, 0.045, 0.875)),
        (8.0, v3(0.025, 0.085, 0.505)),
        (12.0, v3(0.025, 0.055, 0.215)),
        (16.0, v3(0.015, 0.005, 0.195)),
        (20.5, v3(-0.005, -0.030, 0.305)),
        (25.0, v3(-0.020, -0.050, 0.450)),
        (29.5, v3(-0.025, -0.050, 0.640)),
        (34.0, v3(-0.015, -0.055, 0.810)),
        (40.5, v3(-0.005, -0.020, 1.040)),
        (48.0, idle_com_pos),
    ]

    def _eval_R_body_and_com(f_val: float) -> Tuple[Matrix, Vector]:
        rp = _eval_pchip_scalar(roll_pitch_keys, f_val)
        rs = _eval_pchip_scalar(roll_side_keys, f_val)
        sy = _eval_pchip_scalar(spin_yaw_keys, f_val)
        rb = (
            Matrix.Rotation(math.radians(sy), 3, "Z")
            @ Matrix.Rotation(math.radians(-rs), 3, "Y")
            @ Matrix.Rotation(math.radians(rp), 3, "X")
        )
        return rb, _eval_pchip_vec(com_pos_keys, f_val)

    # -------------------------------------------------------------------------
    # Stage 3: Pelvis & Progressive Vertebral C-Curve + Right-Side Clearance Bend
    # -------------------------------------------------------------------------
    hips_rot_keys = [
        (0.0, idle_hips_rot),
        (5.0, (14.0, -10.0, 2.0)),
        (10.0, (24.0, -2.0, 4.0)),
        (15.5, (23.0, 6.0, 5.0)),
        (20.5, (19.0, 8.0, 5.0)),
        (26.0, (16.0, 0.0, 3.0)),
        (33.0, (18.0, -14.0, 2.0)),
        (40.0, (9.0, -16.0, 1.0)),
        (48.0, idle_hips_rot),
    ]
    spine_rot_keys = [
        (0.0, idle_spine_rot),
        (5.0, (18.0, -2.0, 3.0)),
        (10.0, (36.0, 5.0, 10.0)),
        (15.5, (40.0, 10.0, 15.0)),
        (20.5, (32.0, 10.0, 16.0)),
        (26.0, (18.0, 2.0, 9.0)),
        (33.0, (16.0, -5.0, 2.0)),
        (40.5, (8.0, -5.0, 0.5)),
        (48.0, idle_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Head / Phase II Helmet Control (Horizon Lock <-> Right Chin Tuck)
    # -------------------------------------------------------------------------
    head_world_keys = [
        (0.0, idle_head_rot),
        (5.5, (5.0, -4.0, 2.0)),
        (10.5, (10.0, -8.0, 4.0)),
        (29.5, (8.0, -2.0, 0.0)),
        (36.0, (3.0, 0.0, 0.0)),
        (48.0, idle_head_rot),
    ]
    head_tuck_keys = [
        (0.0, (8.0, -6.0, 4.0)),
        (8.0, (22.0, -26.0, 22.0)),
        (14.5, (28.0, -40.0, 36.0)),
        (20.0, (24.0, -44.0, 38.0)),
        (25.5, (16.0, -28.0, 24.0)),
        (32.0, (6.0, -6.0, 4.0)),
        (48.0, (4.0, 0.0, 0.0)),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Boundary-Matched Grounded <-> Armored-Clearance Tucked Leg IK
    # -------------------------------------------------------------------------
    l_foot_world_keys = [
        (0.0, idle_l_foot),
        (4.5, v3(0.20, -0.20, FOOT_SOLE_Z)),
        (7.5, v3(0.20, -0.20, FOOT_SOLE_Z + 0.015)),
        (33.0, v3(0.21, -0.28, FOOT_SOLE_Z)),         # Lead-foot lunge catch (0.55s)
        (40.0, v3(0.19, -0.21, FOOT_SOLE_Z)),
        (48.0, idle_l_foot),
    ]
    l_yaw_world_keys = [(0.0, idle_l_yaw), (7.5, 14.0), (33.0, 14.0), (48.0, idle_l_yaw)]
    l_pitch_world_keys = [(0.0, 0.0), (4.5, 14.0), (7.5, 22.0), (33.0, 4.0), (39.0, 0.0), (48.0, 0.0)]
    l_roll_world_keys = [(0.0, 0.0), (6.0, 3.0), (33.0, 3.0), (48.0, 0.0)]

    r_foot_world_keys = [
        (0.0, idle_r_foot),
        (3.5, v3(-0.21, 0.11, FOOT_SOLE_Z)),
        (6.0, v3(-0.21, 0.06, FOOT_SOLE_Z + 0.012)),
        (30.0, v3(-0.23, 0.22, FOOT_SOLE_Z)),         # First staggered boot plant (0.50s)
        (35.5, v3(-0.23, 0.22, FOOT_SOLE_Z)),
        (41.0, v3(-0.21, 0.17, FOOT_SOLE_Z)),
        (48.0, idle_r_foot),
    ]
    r_yaw_world_keys = [(0.0, idle_r_yaw), (6.0, -22.0), (30.0, -24.0), (48.0, idle_r_yaw)]
    r_pitch_world_keys = [(0.0, 0.0), (3.5, 8.0), (6.0, 16.0), (30.0, 22.0), (36.0, 18.0), (42.0, 4.0), (48.0, 0.0)]
    r_roll_world_keys = [(0.0, 0.0), (5.0, -3.0), (30.0, -3.0), (48.0, 0.0)]

    R_b_l0, com_l0 = _eval_R_body_and_com(7.5)
    R_b_l1, com_l1 = _eval_R_body_and_com(33.0)
    l_loc_start = R_b_l0.transposed() @ (_eval_pchip_vec(l_foot_world_keys, 7.5) - com_l0)
    l_loc_end = R_b_l1.transposed() @ (_eval_pchip_vec(l_foot_world_keys, 33.0) - com_l1)

    R_b_r0, com_r0 = _eval_R_body_and_com(6.0)
    R_b_r1, com_r1 = _eval_R_body_and_com(30.0)
    r_loc_start = R_b_r0.transposed() @ (_eval_pchip_vec(r_foot_world_keys, 6.0) - com_r0)
    r_loc_end = R_b_r1.transposed() @ (_eval_pchip_vec(r_foot_world_keys, 30.0) - com_r1)

    l_foot_tuck_keys = [
        (7.5, l_loc_start),
        (13.0, v3(0.20, -0.26, -0.60)),
        (19.0, v3(0.19, -0.22, -0.58)),
        (24.5, v3(0.20, -0.26, -0.61)),
        (29.0, v3(0.21, -0.28, -0.68)),
        (33.0, l_loc_end),
    ]
    r_foot_tuck_keys = [
        (6.0, r_loc_start),
        (10.5, v3(-0.22, -0.05, -0.68)),
        (15.0, v3(-0.21, -0.14, -0.64)),
        (19.5, v3(-0.20, -0.10, -0.62)),
        (24.5, v3(-0.21, 0.00, -0.66)),
        (27.5, v3(-0.22, 0.12, -0.67)),
        (30.0, r_loc_end),
    ]

    def _world_foot_R(yaw_d: float, pitch_d: float, roll_d: float) -> Matrix:
        return (
            Matrix.Rotation(math.radians(yaw_d), 3, "Z")
            @ Matrix.Rotation(math.radians(-roll_d), 3, "Y")
            @ Matrix.Rotation(math.radians(pitch_d), 3, "X")
        )

    R_lf_loc_start = R_b_l0.transposed() @ _world_foot_R(
        _eval_pchip_scalar(l_yaw_world_keys, 7.5),
        _eval_pchip_scalar(l_pitch_world_keys, 7.5),
        _eval_pchip_scalar(l_roll_world_keys, 7.5),
    )
    R_lf_loc_mid = (
        Matrix.Rotation(math.radians(10.0), 3, "Z")
        @ Matrix.Rotation(math.radians(30.0), 3, "X")
    )
    R_lf_loc_end = R_b_l1.transposed() @ _world_foot_R(
        _eval_pchip_scalar(l_yaw_world_keys, 33.0),
        _eval_pchip_scalar(l_pitch_world_keys, 33.0),
        _eval_pchip_scalar(l_roll_world_keys, 33.0),
    )

    R_rf_loc_start = R_b_r0.transposed() @ _world_foot_R(
        _eval_pchip_scalar(r_yaw_world_keys, 6.0),
        _eval_pchip_scalar(r_pitch_world_keys, 6.0),
        _eval_pchip_scalar(r_roll_world_keys, 6.0),
    )
    R_rf_loc_mid = (
        Matrix.Rotation(math.radians(-10.0), 3, "Z")
        @ Matrix.Rotation(math.radians(26.0), 3, "X")
    )
    R_rf_loc_end = R_b_r1.transposed() @ _world_foot_R(
        _eval_pchip_scalar(r_yaw_world_keys, 30.0),
        _eval_pchip_scalar(r_pitch_world_keys, 30.0),
        _eval_pchip_scalar(r_roll_world_keys, 30.0),
    )

    # -------------------------------------------------------------------------
    # Stage 6: Single-Stream Chest-Space DC-15S Carbine Trajectory
    #   - Snug chest clearance keeping exact 0.27m two-handed grip across all frames
    #   - Negative -Z_chest at f13..f22 keeps muzzle high (+0.35..0.48m) through
    #     full inversion while +Z_chest gentle rise at f27..f34 keeps muzzle
    #     sweeping horizontally forward (+0.22..0.38m clear of floor!) into the
    #     athletic combat lunge catch!
    # -------------------------------------------------------------------------
    rifle_chest_pos_keys = [
        (0.0, idle_rp_chest),
        (6.0, v3(-0.165, -0.232, -0.135)),
        (13.0, v3(-0.158, -0.225, -0.135)),
        (19.0, v3(-0.155, -0.218, -0.110)),
        (24.0, v3(-0.158, -0.192, -0.055)),
        (28.5, v3(-0.162, -0.208, -0.075)),
        (34.0, v3(-0.168, -0.235, -0.118)),
        (41.0, v3(-0.174, -0.245, -0.130)),
        (48.0, idle_rp_chest),
    ]
    rifle_chest_dir_keys = [
        (0.0, idle_rd_chest),
        (5.5, safe_norm(v3(0.36, -0.88, -0.30))),     # Crisp forward-low crouch drop
        (12.5, safe_norm(v3(0.24, -0.82, -0.52))),    # High & clear across back roll
        (17.5, safe_norm(v3(0.32, -0.78, -0.53))),    # -Z_chest points UP at inversion!
        (21.5, safe_norm(v3(0.66, -0.68, -0.32))),    # Smooth 3D detour across chest (+X)
        (26.5, safe_norm(v3(0.76, -0.44, 0.48))),     # Sweeps horizontally clear of floor!
        (30.0, safe_norm(v3(0.54, -0.76, 0.36))),     # Leveling cleanly above planting boots
        (35.0, safe_norm(v3(0.36, -0.93, 0.04))),     # Aggressive forward sweep onto threat!
        (41.0, safe_norm(v3(0.24, -0.92, -0.30))),    # Smooth descent into tactical low-ready
        (48.0, idle_rd_chest),
    ]
    rifle_chest_up_keys = [
        (0.0, idle_ru_chest),
        (11.0, safe_norm(v3(-0.10, 0.28, 0.95))),
        (18.5, safe_norm(v3(-0.14, 0.32, 0.94))),
        (24.0, safe_norm(v3(-0.14, -0.06, 0.99))),
        (29.0, safe_norm(v3(-0.12, -0.28, 0.95))),
        (35.5, safe_norm(v3(-0.06, -0.06, 1.00))),
        (41.5, safe_norm(v3(-0.04, 0.04, 1.00))),
        (48.0, idle_ru_chest),
    ]

    r_elbow_chest_keys = [
        (0.0, idle_rep_chest),
        (11.0, safe_norm(v3(-0.74, 0.45, -0.50))),
        (20.0, safe_norm(v3(-0.74, 0.46, -0.49))),
        (28.0, safe_norm(v3(-0.75, 0.48, -0.45))),
        (35.0, safe_norm(v3(-0.73, 0.48, -0.49))),
        (48.0, idle_rep_chest),
    ]
    l_elbow_chest_keys = [
        (0.0, idle_lep_chest),
        (11.0, safe_norm(v3(0.56, 0.42, -0.71))),
        (20.0, safe_norm(v3(0.58, 0.44, -0.68))),
        (28.0, safe_norm(v3(0.56, 0.46, -0.69))),
        (35.0, safe_norm(v3(0.52, 0.42, -0.74))),
        (48.0, idle_lep_chest),
    ]

    shrug_keys = [
        (0.0, idle_shrug),
        (6.5, 0.26),
        (14.5, 0.30),
        (22.0, 0.30),
        (32.0, 0.25),
        (40.5, 0.22),
        (48.0, idle_shrug),
    ]

    # -------------------------------------------------------------------------
    # Evaluate 60 FPS Frame Timeline (0 .. TOTAL_FRAMES)
    # -------------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # --- 1. Global Body Roll Frame & CoM-Pivoted Hips ---
        R_body, com_pos = _eval_R_body_and_com(f)
        hips_pos = com_pos - R_body @ com_offset_local

        hp, hy, hr = _eval_pchip_tuple3(hips_rot_keys, f)
        R_hips_local = char_rot_matrix(hp, hy, hr)
        R_hips_world = R_body @ R_hips_local
        world_R["Hips"] = R_hips_world @ rig.rest_R["Hips"]

        # --- 2. Progressive Vertebral Chain (Lumbar -> Mid-Thoracic -> Upper Chest) ---
        sp0 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 0.45))
        sp1 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 1.05))
        sp2 = _eval_pchip_tuple3(spine_rot_keys, _lagged_frame(f, 1.65))

        R_cum = R_hips_world
        for sname, w, (sp, sy, sr) in (
            ("Spine", 0.28, sp0),
            ("Spine1", 0.34, sp1),
            ("Spine2", 0.38, sp2),
        ):
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        R_chest = R_cum

        # --- 3. Smooth Head / Helmet Tracking <-> Protective Right Chin Tuck ---
        hw_p, hw_y, hw_r = _eval_pchip_tuple3(head_world_keys, f)
        ht_p, ht_y, ht_r = _eval_pchip_tuple3(head_tuck_keys, f)
        R_head_world = char_rot_matrix(hw_p, hw_y, hw_r)
        R_head_tuck = R_chest @ char_rot_matrix(ht_p, ht_y, ht_r)

        head_tuck_w = _window_envelope(f, 3.0, 10.5, 24.0, 33.5)
        R_head_delta = _slerp_mat3(R_head_world, R_head_tuck, head_tuck_w)

        R_neck_delta = _slerp_mat3(R_chest, R_head_delta, 0.46)
        world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 head for exact clavicle/arm/rifle anchoring
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # --- 4. Boundary-Matched Leg IK with Pelvis-Local Anatomical Knee Poles ---
        kp_tuck_w = _window_envelope(f, 2.0, 10.0, 28.0, 42.0)
        l_knee_pole = safe_norm(R_hips_world @ safe_norm(l_knee_pelvis_idle.lerp(l_knee_pelvis_tuck, kp_tuck_w)))
        r_knee_pole = safe_norm(R_hips_world @ safe_norm(r_knee_pelvis_idle.lerp(r_knee_pelvis_tuck, kp_tuck_w)))

        ly_w = _eval_pchip_scalar(l_yaw_world_keys, f)
        lp_w = _eval_pchip_scalar(l_pitch_world_keys, f)
        lr_w = _eval_pchip_scalar(l_roll_world_keys, f)
        if f <= 7.5 or f >= 33.0:
            l_foot = _eval_pchip_vec(l_foot_world_keys, f)
            R_lf_delta = _world_foot_R(ly_w, lp_w, lr_w)
            l_toe_flat_w = 1.0
        else:
            l_foot = com_pos + R_body @ _eval_pchip_vec(l_foot_tuck_keys, f)
            if f <= 19.0:
                u = _smootherstep(7.5, 19.0, f)
                R_lf_loc = _slerp_mat3(R_lf_loc_start, R_lf_loc_mid, u)
            else:
                u = _smootherstep(19.0, 33.0, f)
                R_lf_loc = _slerp_mat3(R_lf_loc_mid, R_lf_loc_end, u)
            R_lf_delta = R_body @ R_lf_loc
            l_toe_flat_w = 1.0 - _window_envelope(f, 7.5, 11.0, 29.5, 33.0)

        ry_w = _eval_pchip_scalar(r_yaw_world_keys, f)
        rp_w = _eval_pchip_scalar(r_pitch_world_keys, f)
        rr_w = _eval_pchip_scalar(r_roll_world_keys, f)
        if f <= 6.0 or f >= 30.0:
            r_foot = _eval_pchip_vec(r_foot_world_keys, f)
            R_rf_delta = _world_foot_R(ry_w, rp_w, rr_w)
            r_toe_flat_w = 1.0
        else:
            r_foot = com_pos + R_body @ _eval_pchip_vec(r_foot_tuck_keys, f)
            if f <= 19.5:
                u = _smootherstep(6.0, 19.5, f)
                R_rf_loc = _slerp_mat3(R_rf_loc_start, R_rf_loc_mid, u)
            else:
                u = _smootherstep(19.5, 30.0, f)
                R_rf_loc = _slerp_mat3(R_rf_loc_mid, R_rf_loc_end, u)
            R_rf_delta = R_body @ R_rf_loc
            r_toe_flat_w = 1.0 - _window_envelope(f, 6.0, 10.0, 26.5, 30.0)

        if fr == 0 or fr == TOTAL_FRAMES:
            solve_leg_ik(
                rig, world_R, hips_pos, "L",
                idle_l_foot, idle_l_yaw, 0.0,
                knee_pole_hint=None, toe_flat_on_ground=True, foot_roll_deg=0.0,
            )
            solve_leg_ik(
                rig, world_R, hips_pos, "R",
                idle_r_foot, idle_r_yaw, 0.0,
                knee_pole_hint=None, toe_flat_on_ground=True, foot_roll_deg=0.0,
            )
        else:
            _solve_general_leg_ik(
                rig, world_R, hips_pos, "L",
                l_foot, R_lf_delta, l_knee_pole,
                toe_flat_weight=l_toe_flat_w,
                foot_yaw_world_deg=ly_w,
                foot_roll_world_deg=lr_w,
                foot_pitch_world_deg=lp_w,
            )
            _solve_general_leg_ik(
                rig, world_R, hips_pos, "R",
                r_foot, R_rf_delta, r_knee_pole,
                toe_flat_weight=r_toe_flat_w,
                foot_yaw_world_deg=ry_w,
                foot_roll_world_deg=rr_w,
                foot_pitch_world_deg=rp_w,
            )

        # --- 5. Single-Stream Chest-Space DC-15S Carbine & Clavicle Bracing ---
        rp_w = p_spine2 + R_chest @ _eval_pchip_vec(rifle_chest_pos_keys, f)
        rd_w = safe_norm(R_chest @ _eval_pchip_dir(rifle_chest_dir_keys, f))
        ru_w = safe_norm(R_chest @ _eval_pchip_dir(rifle_chest_up_keys, f))

        r_left = safe_norm(ru_w.cross(rd_w), LEFT)
        ru_w = safe_norm(rd_w.cross(r_left), UP)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R(
            "R", safe_norm(rd_w * 0.92 + ru_w * 0.38), r_left, prev_palm=prev_r_palm
        )
        lh_pos = rp_w + rd_w * RIFLE_FORE_DIST - ru_w * 0.025 + r_left * 0.015
        R_lh = build_hand_world_R(
            "L", safe_norm(rd_w * 0.88 - r_left * 0.32), ru_w, prev_palm=prev_l_palm
        )

        r_ep = safe_norm(R_chest @ _eval_pchip_dir(r_elbow_chest_keys, f))
        l_ep = safe_norm(R_chest @ _eval_pchip_dir(l_elbow_chest_keys, f))
        shrug = _eval_pchip_scalar(shrug_keys, f)

        _solve_arm_ik_smooth(rig, world_R, p_spine2, "R", rp_w, r_ep, R_rh, shrug)
        _solve_arm_ik_smooth(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, shrug)

        apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
        apply_finger_preset(rig, world_R, "L", "grip_rifle_l")

        # Trooper has no robe (enable_robe=False)
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Enforce directional Clone P2 armor/helmet/boot floor clearance
    _directional_armor_floor_pass(rig, frames)

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.37,
        "footsteps": [0.50, 0.55],
    }
    return frames, meta
