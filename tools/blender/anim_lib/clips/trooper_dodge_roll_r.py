"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_dodge_roll_r (trooper)

AAA Star Wars Battlefront II / Tom Clancy's The Division tactical 501st Clone Trooper
explosive lateral RIGHT (-X) shoulder combat roll:
  - Frame 00 (0.00s): Exact canonical trooper_low_ready_pose() for seamless blend-in.
  - Frame 01-09 (0.02-0.15s): Explosive athletic drop & left-leg lateral push-off
    (+X boot planted solidly on deck at Z=0.019m, heel driving upward) launching mass
    rightward (-X) as the right leg folds cleanly off the floor and the right
    shoulder dives into the roll.
  - Frame 10-16 (0.17-0.27s): Grounded tucked right-shoulder contact entry
    (R_y(-roll_deg)), right scapula/pauldron rolling directly onto the deck while
    the Phase II helmet tucks chin toward left collarbone and the DC-15S stays
    cradled cleanly forward of the chestplate.
  - Frame 17-24 (0.28-0.40s, apex 0.37s): Compact tucked inversion orbiting the
    abdominal center of mass; hips rise cleanly overhead while upper-back armor
    rolls directly across the deck with zero hover and zero helmet/rifle/floor
    clipping.
  - Frame 25-32 (0.42-0.53s): Uncoiling roll exit off the left flank — trailing
    left boot catches the deck first at f32 (0.53s) right on its low-ready anchor
    to drive the trooper upright.
  - Frame 33-39 (0.55-0.65s): Dynamic wide-right catch-step crouch — right boot
    slams wide-right at f35 (0.58s) braking rightward momentum in a coiled double-
    support combat crouch as the DC-15S snaps back downrange (-Y).
  - Frame 40-48 (0.67-0.80s): Explosive hip-led rise with a crisp zero-skate right
    gather-step back into exact canonical trooper_low_ready_pose().

Note on roll axis sign:
  In canonical armature space (Forward=-Y, Up=+Z, Left=+X, Right=-X), a physical
  rightward roll over the RIGHT shoulder (-X) rotates +Z toward -X via
  Matrix.Rotation(-roll_right_rad, 3, "Y") for roll_right_deg: 0 -> +360 deg.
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
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    slerp_dir,
    solve_2bone_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_dodge_roll_r"
VARIANT = "trooper"

# 48 frames @ 60 FPS = 0.8000s (+4.3% vs 46f / 0.7667s baseline, well within +/-15%)
TOTAL_FRAMES = 48
RIFLE_FORE_DIST = 0.270


# ---------------------------------------------------------------------------
# Monotone-Safe Fritsch-Carlson Cubic Hermite Spline (C1 Smooth, Zero Ringing)
# ---------------------------------------------------------------------------
def _compute_pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute monotone-preserving C1 Hermite slopes with gentle entry/exit."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    if n == 2:
        return [d[0], d[0]]

    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    # Smooth zero-pop departure from frame 0 and gentle damped settle into frame N
    m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / max(h[0] + h[1], 1e-6)
    if m0 * d[0] <= 0.0:
        m0 = 0.0
    elif abs(m0) > 2.0 * abs(d[0]):
        m0 = math.copysign(2.0 * abs(d[0]), d[0])
    m[0] = m0 * 0.30

    mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / max(h[-1] + h[-2], 1e-6)
    if mn * d[-1] <= 0.0:
        mn = 0.0
    elif abs(mn) > 2.0 * abs(d[-1]):
        mn = math.copysign(2.0 * abs(d[-1]), d[-1])
    m[-1] = mn * 0.30
    return m


class _ScalarCurve:
    """Precomputed 1D Fritsch-Carlson PCHIP curve."""

    def __init__(self, keys: Sequence[Tuple[float, float]]):
        self.xs = [float(k[0]) for k in keys]
        self.ys = [float(k[1]) for k in keys]
        self.ms = _compute_pchip_slopes(self.xs, self.ys)

    def eval(self, f: float) -> float:
        if f <= self.xs[0]:
            return self.ys[0]
        if f >= self.xs[-1]:
            return self.ys[-1]
        idx = 0
        for i in range(len(self.xs) - 1):
            if self.xs[i] <= f <= self.xs[i + 1]:
                idx = i
                break
        h = max(self.xs[idx + 1] - self.xs[idx], 1e-6)
        t = clamp((f - self.xs[idx]) / h, 0.0, 1.0)
        t2 = t * t
        t3 = t2 * t
        return (
            (2.0 * t3 - 3.0 * t2 + 1.0) * self.ys[idx]
            + (t3 - 2.0 * t2 + t) * h * self.ms[idx]
            + (-2.0 * t3 + 3.0 * t2) * self.ys[idx + 1]
            + (t3 - t2) * h * self.ms[idx + 1]
        )


class _Tuple3Curve:
    def __init__(self, keys: Sequence[Tuple[float, Tuple[float, float, float]]]):
        self.c0 = _ScalarCurve([(t, v[0]) for t, v in keys])
        self.c1 = _ScalarCurve([(t, v[1]) for t, v in keys])
        self.c2 = _ScalarCurve([(t, v[2]) for t, v in keys])

    def eval(self, f: float) -> Tuple[float, float, float]:
        return (self.c0.eval(f), self.c1.eval(f), self.c2.eval(f))


class _Vec3Curve:
    def __init__(self, keys: Sequence[Tuple[float, Vector]]):
        self.cx = _ScalarCurve([(t, v.x) for t, v in keys])
        self.cy = _ScalarCurve([(t, v.y) for t, v in keys])
        self.cz = _ScalarCurve([(t, v.z) for t, v in keys])

    def eval(self, f: float) -> Vector:
        return v3(self.cx.eval(f), self.cy.eval(f), self.cz.eval(f))


class _DirCurve:
    def __init__(self, keys: Sequence[Tuple[float, Vector]]):
        unit_keys = [(t, safe_norm(v)) for t, v in keys]
        self.vc = _Vec3Curve(unit_keys)

    def eval(self, f: float) -> Vector:
        return safe_norm(self.vc.eval(f))


def _smootherstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _slerp_mat3(ma: Matrix, mb: Matrix, alpha: float) -> Matrix:
    a = clamp(alpha, 0.0, 1.0)
    if a <= 1e-5:
        return ma.copy()
    if a >= 1.0 - 1e-5:
        return mb.copy()
    qa = ma.to_quaternion().normalized()
    qb = mb.to_quaternion().normalized()
    if qa.dot(qb) < 0.0:
        qb = -qb
    return qa.slerp(qb, a).to_matrix()


def _foot_rot_mat(yaw_deg: float, pitch_deg: float, roll_deg: float = 0.0) -> Matrix:
    return (
        Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-roll_deg), 3, "Y")
        @ Matrix.Rotation(math.radians(pitch_deg), 3, "X")
    )


def _solve_arm_ik_c2(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.25,
) -> None:
    """Clavicle + 2-bone arm IK with C2 smooth forearm twist fade (zero threshold pop).

    Matches core.py solve_arm_ik identically at trooper_low_ready_pose() (Right
    hand_x_proj = 0.132 -> fade 0.0, Left hand_x_proj = 0.477 -> fade 1.0) while
    eliminating the hard 0.20 projection cliff during high-speed roll recovery.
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
    u_fade = clamp((proj_len - 0.14) / 0.30, 0.0, 1.0)
    twist_fade = u_fade * u_fade * (3.0 - 2.0 * u_fade)
    if twist_fade > 1e-5 and proj_len > 1e-4:
        hx_n = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hx_n), -1.0, 1.0)
        cross_x = fa_x.cross(hx_n)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = math.radians(48.0) * math.sin(raw_twist) * twist_fade
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def _solve_unified_leg(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    side: str,
    foot_ball_world: Vector,
    R_foot_delta: Matrix,
    R_toe_flat_delta: Matrix,
    toe_air_alpha: float,
    knee_pole_world: Vector,
) -> None:
    """Singularity-free unified 2-bone leg IK for grounded & tumbling roll phases."""
    up_n = "LeftUpLeg" if side == "L" else "RightUpLeg"
    lo_n = "LeftLeg" if side == "L" else "RightLeg"
    ft_n = "LeftFoot" if side == "L" else "RightFoot"
    toe_n = "LeftToeBase" if side == "L" else "RightToeBase"
    end_n = "LeftToe_End" if side == "L" else "RightToe_End"
    b2a = rig.l_ball_to_ankle if side == "L" else rig.r_ball_to_ankle

    ankle_target = foot_ball_world + R_foot_delta @ b2a
    hip_head = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_n]
    l1 = rig.rest_len[up_n]
    l2 = rig.rest_len[lo_n]

    kp = safe_norm(knee_pole_world)
    knee_pos, ankle_pos = solve_2bone_ik(hip_head, ankle_target, l1, l2, kp)
    u_dir = safe_norm(knee_pos - hip_head)
    l_dir = safe_norm(ankle_pos - knee_pos)

    leg_line = safe_norm(ankle_pos - hip_head, u_dir)
    knee_out = (knee_pos - hip_head) - leg_line * (knee_pos - hip_head).dot(leg_line)
    if knee_out.length < 1e-4:
        knee_out = kp
    knee_out = safe_norm(knee_out, kp)

    world_R[up_n] = basis_from_y_and_z(u_dir, knee_out)
    world_R[lo_n] = basis_from_y_and_z(l_dir, knee_out)
    world_R[ft_n] = R_foot_delta @ rig.rest_R[ft_n]

    R_toe_delta = _slerp_mat3(R_toe_flat_delta, R_foot_delta, toe_air_alpha)
    world_R[toe_n] = R_toe_delta @ rig.rest_R[toe_n]
    world_R[end_n] = world_R[toe_n] @ rig.local_rest_R[end_n]


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    idle = trooper_low_ready_pose()
    i_hips_pos = idle["hips_pos"]          # (0.0, 0.0, 0.96)
    i_hips_rot = idle["hips_rot"]          # (2.0, -16.0, 0.0)
    i_spine_rot = idle["spine_rot"]        # (4.0, -4.0, 0.0)
    i_head_rot = idle["head_rot"]          # (0.0, 0.0, 0.0)
    i_l_foot = idle["l_foot"]              # (+0.18, -0.14, FOOT_SOLE_Z)
    i_r_foot = idle["r_foot"]              # (-0.20, +0.14, FOOT_SOLE_Z)
    i_l_yaw = idle["l_foot_yaw"]           # +12.0
    i_r_yaw = idle["r_foot_yaw"]           # -24.0
    i_rifle_pos = idle["rifle_pos"]        # (-0.18, -0.24, 1.18)
    i_rifle_dir = safe_norm(idle["rifle_dir"])
    i_r_ep = safe_norm(idle["r_elbow_pole"])
    i_l_ep = safe_norm(idle["l_elbow_pole"])
    i_shrug = idle["shrug"]

    # -----------------------------------------------------------------------
    # 1. FULL-BODY RIGHTWARD SHOULDER ROLL FRAME (0 -> +360 deg around -Y)
    # -----------------------------------------------------------------------
    roll_right_c = _ScalarCurve([
        (0.0, 0.0),
        (4.5, 6.0),       # Smooth initiation as left boot loads
        (9.5, 38.0),      # Explosive left-leg push-off accelerating into dive
        (13.5, 86.0),     # Tucked right-shoulder contact entry
        (18.0, 142.0),    # Diagonal sweep across right shoulder blade / upper back
        (22.0, 192.0),    # Compact tucked inversion apex (0.37s)
        (26.0, 246.0),    # High-momentum carry-through across left flank
        (30.0, 298.0),    # Uncoiling exit off left flank
        (34.0, 338.0),    # Catch deceleration into crouch
        (38.0, 356.0),    # Upright crouch settling
        (42.0, 360.0),    # Full 360 completion into rise
        (48.0, 360.0),
    ])

    roll_fwd_c = _ScalarCurve([
        (0.0, 0.0),
        (5.0, 3.0),
        (11.0, 15.0),
        (17.5, 21.0),
        (22.0, 19.0),
        (28.0, 11.0),
        (34.0, 2.5),
        (39.0, 0.0),
        (48.0, 0.0),
    ])

    roll_yaw_c = _ScalarCurve([
        (0.0, 0.0),
        (6.0, -9.0),
        (13.0, -14.0),
        (22.0, -5.0),
        (30.0, 5.0),
        (36.0, 2.5),
        (42.0, 0.0),
        (48.0, 0.0),
    ])

    def eval_R_body(f: float) -> Matrix:
        return (
            Matrix.Rotation(math.radians(roll_yaw_c.eval(f)), 3, "Z")
            @ Matrix.Rotation(math.radians(-roll_right_c.eval(f)), 3, "Y")
            @ Matrix.Rotation(math.radians(roll_fwd_c.eval(f)), 3, "X")
        )

    # -----------------------------------------------------------------------
    # 2. GROUNDED CENTER-OF-MASS TRAJECTORY & ORBITING HIPS OFFSET
    #    Calibrated so right pauldron (f13), upper-back armor (f20), and left
    #    flank (f27) roll solidly across the deck with zero hover & zero clipping.
    # -----------------------------------------------------------------------
    com_world_c = _Vec3Curve([
        (0.0, i_hips_pos),
        (2.5, v3(-0.012, -0.005, 0.922)),   # Gentle release out of straight-arm idle
        (6.0, v3(-0.064, -0.020, 0.700)),   # Explosive coil & rightward mass shift
        (9.5, v3(-0.108, -0.030, 0.525)),   # Launching off left boot into dive
        (13.5, v3(-0.098, -0.020, 0.415)),  # Grounded right-shoulder contact compression
        (18.0, v3(-0.045, -0.008, 0.355)),  # Upper-back armor rolling flush on deck!
        (22.0, v3(-0.005, -0.004, 0.365)),  # Compact grounded inversion apex (0.37s)
        (27.0, v3(-0.048, -0.016, 0.440)),  # Rolling smoothly off left flank
        (32.5, v3(-0.102, -0.040, 0.545)),  # Left boot catches deck at f33, driving upright
        (36.5, v3(-0.115, -0.052, 0.610)),  # Deep double-support wide-right braking crouch
        (41.5, v3(-0.055, -0.025, 0.805)),  # Powerful leg drive upward during gather-step
        (45.5, v3(-0.012, -0.005, 0.935)),  # Crisp settle
        (48.0, i_hips_pos),
    ])

    hips_off_local_c = _Vec3Curve([
        (0.0, v3(0.0, 0.0, 0.0)),
        (5.0, v3(0.0, 0.025, -0.035)),
        (11.0, v3(0.0, 0.068, -0.105)),
        (16.0, v3(0.0, 0.082, -0.130)),
        (22.0, v3(0.0, 0.082, -0.135)),
        (28.0, v3(0.0, 0.062, -0.100)),
        (34.0, v3(0.0, 0.022, -0.032)),
        (39.0, v3(0.0, 0.0, 0.0)),
        (48.0, v3(0.0, 0.0, 0.0)),
    ])

    def eval_hips_pos(f: float) -> Vector:
        return com_world_c.eval(f) + eval_R_body(f) @ hips_off_local_c.eval(f)

    def world_to_hips_local(f: float, pt_w: Vector) -> Vector:
        """Transform a world point into the body-aligned frame centered on Hips."""
        return eval_R_body(f).transposed() @ (pt_w - eval_hips_pos(f))

    # -----------------------------------------------------------------------
    # 3. HIP-LED PELVIS & PROGRESSIVE VERTEBRAL CHAIN (Spine -> Spine1 -> Spine2)
    # -----------------------------------------------------------------------
    hips_rot_c = _Tuple3Curve([
        (0.0, i_hips_rot),
        (5.0, (16.0, -24.0, 8.0)),
        (10.0, (25.0, -18.0, 11.0)),
        (15.0, (26.0, -10.0, 6.0)),
        (22.0, (25.0, -4.0, 2.0)),
        (29.0, (24.0, 2.0, -4.0)),
        (35.5, (23.0, -22.0, 7.0)),
        (41.5, (11.0, -19.0, 3.0)),
        (45.5, (4.0, -16.8, 0.6)),
        (48.0, i_hips_rot),
    ])

    spine_rot_c = _Tuple3Curve([
        (0.0, i_spine_rot),
        (5.5, (21.0, -10.0, 10.0)),
        (11.0, (36.0, -8.0, 11.0)),
        (17.0, (42.0, -4.0, 6.0)),
        (22.5, (43.0, 0.0, 3.0)),
        (29.5, (34.0, 4.0, -3.0)),
        (36.0, (24.0, -8.0, 4.0)),
        (42.0, (11.0, -5.5, 1.5)),
        (46.0, (5.2, -4.3, 0.2)),
        (48.0, i_spine_rot),
    ])

    # -----------------------------------------------------------------------
    # 4. HEAD & NECK: Horizon Tracking -> Protective Chin-to-Left-Shoulder Tuck
    # -----------------------------------------------------------------------
    head_world_c = _Tuple3Curve([
        (0.0, i_head_rot),
        (5.0, (8.0, -14.0, 6.0)),
        (10.0, (14.0, -8.0, 8.0)),
        (32.0, (10.0, -4.0, 4.0)),
        (36.5, (5.0, -2.0, 2.0)),
        (42.5, (1.8, -0.5, 0.5)),
        (48.0, i_head_rot),
    ])

    head_tuck_c = _Tuple3Curve([
        (0.0, (8.0, 6.0, -2.0)),
        (8.0, (26.0, 20.0, -10.0)),
        (14.0, (32.0, 22.0, -12.0)),
        (22.0, (35.0, 15.0, -6.0)),         # Tight chin tuck keeps helmet crown clear of deck!
        (29.0, (24.0, 4.0, 4.0)),
        (36.0, (10.0, 0.0, 0.0)),
        (48.0, (0.0, 0.0, 0.0)),
    ])

    # -----------------------------------------------------------------------
    # 5. AUTHENTIC RIGHT-ROLL FOOTWORK (Zero Floor Lift-Off, Zero Skating!)
    # -----------------------------------------------------------------------
    # LEFT FOOT: planted push-off f00..f09.0 -> airborne roll f09.0..f33.0 -> locked f33.0..f48.0
    L_OFF_F = 9.0
    L_ON_F = 33.0
    l_push_pt = v3(0.195, -0.135, FOOT_SOLE_Z)

    l_foot_pre_c = _Vec3Curve([
        (0.0, i_l_foot),
        (5.0, v3(0.186, -0.138, FOOT_SOLE_Z)),
        (L_OFF_F, l_push_pt),
    ])
    l_foot_air_hips_c = _Vec3Curve([
        (L_OFF_F, world_to_hips_local(L_OFF_F, l_push_pt)),
        (15.5, v3(0.19, 0.06, -0.45)),
        (22.0, v3(0.16, 0.07, -0.42)),
        (27.5, v3(0.14, 0.04, -0.37)),         # Compact left-flank clearance before smooth f33 plant
        (L_ON_F, world_to_hips_local(L_ON_F, i_l_foot)),
    ])

    l_yaw_pre_c = _ScalarCurve([(0.0, i_l_yaw), (5.0, 10.0), (L_OFF_F, 5.0)])
    l_pitch_pre_c = _ScalarCurve([(0.0, 0.0), (4.5, 11.0), (L_OFF_F, 36.0)])
    l_roll_pre_c = _ScalarCurve([(0.0, 0.0), (5.0, 11.0), (L_OFF_F, 15.0)])

    l_yaw_post_c = _ScalarCurve([(L_ON_F, 16.0), (37.5, i_l_yaw), (48.0, i_l_yaw)])
    l_pitch_post_c = _ScalarCurve([(L_ON_F, 12.0), (36.5, 2.0), (40.0, 0.0), (48.0, 0.0)])
    l_roll_post_c = _ScalarCurve([(L_ON_F, 8.0), (37.5, 2.0), (41.0, 0.0), (48.0, 0.0)])

    # RIGHT FOOT: grounded load f00..f03.5 -> airborne roll f03.5..f36.0 ->
    #             wide-right braking catch f36.0..f39.0 -> lifted gather f39.0..f45.5 -> locked f48
    R_OFF_F = 3.5
    R_ON_F = 36.0
    r_off_pt = v3(-0.214, 0.130, FOOT_SOLE_Z)
    r_catch_pt = v3(-0.300, 0.000, FOOT_SOLE_Z)

    r_foot_pre_c = _Vec3Curve([
        (0.0, i_r_foot),
        (1.8, v3(-0.206, 0.136, FOOT_SOLE_Z)),
        (R_OFF_F, r_off_pt),
    ])
    r_foot_air_hips_c = _Vec3Curve([
        (R_OFF_F, world_to_hips_local(R_OFF_F, r_off_pt)),
        (7.5, world_to_hips_local(7.5, v3(-0.226, 0.102, FOOT_SOLE_Z + 0.044))),
        (11.5, v3(-0.18, 0.10, -0.36)),
        (17.5, v3(-0.17, 0.09, -0.42)),
        (22.5, v3(-0.17, 0.08, -0.42)),
        (29.0, v3(-0.22, 0.04, -0.45)),
        (R_ON_F, world_to_hips_local(R_ON_F, r_catch_pt)),
    ])
    r_foot_post_c = _Vec3Curve([
        (R_ON_F, r_catch_pt),
        (39.0, r_catch_pt),
        (42.2, v3(-0.256, 0.074, FOOT_SOLE_Z + 0.052)),
        (45.5, i_r_foot),
        (48.0, i_r_foot),
    ])

    r_yaw_pre_c = _ScalarCurve([(0.0, i_r_yaw), (R_OFF_F, -27.0)])
    r_pitch_pre_c = _ScalarCurve([(0.0, 0.0), (R_OFF_F, 10.0)])
    r_roll_pre_c = _ScalarCurve([(0.0, 0.0), (R_OFF_F, 5.0)])

    r_yaw_post_c = _ScalarCurve([
        (R_ON_F, -32.0), (39.0, -32.0), (42.2, -28.0), (45.5, i_r_yaw), (48.0, i_r_yaw),
    ])
    r_pitch_post_c = _ScalarCurve([
        (R_ON_F, 8.0), (37.8, 0.0), (39.5, 3.0), (42.2, 16.0), (45.5, 0.0), (48.0, 0.0),
    ])
    r_roll_post_c = _ScalarCurve([
        (R_ON_F, -10.0), (39.0, -5.0), (42.2, -2.0), (45.5, 0.0), (48.0, 0.0),
    ])

    R_lf_off_local = eval_R_body(L_OFF_F).transposed() @ _foot_rot_mat(
        l_yaw_pre_c.eval(L_OFF_F), l_pitch_pre_c.eval(L_OFF_F), l_roll_pre_c.eval(L_OFF_F)
    )
    R_lf_on_local = eval_R_body(L_ON_F).transposed() @ _foot_rot_mat(
        l_yaw_post_c.eval(L_ON_F), l_pitch_post_c.eval(L_ON_F), l_roll_post_c.eval(L_ON_F)
    )
    R_lf_tuck_mid = _foot_rot_mat(8.0, 34.0, 0.0)

    R_rf_off_local = eval_R_body(R_OFF_F).transposed() @ _foot_rot_mat(
        r_yaw_pre_c.eval(R_OFF_F), r_pitch_pre_c.eval(R_OFF_F), r_roll_pre_c.eval(R_OFF_F)
    )
    R_rf_on_local = eval_R_body(R_ON_F).transposed() @ _foot_rot_mat(
        r_yaw_post_c.eval(R_ON_F), r_pitch_post_c.eval(R_ON_F), r_roll_post_c.eval(R_ON_F)
    )
    R_rf_tuck_mid = _foot_rot_mat(-12.0, 34.0, 0.0)

    # -----------------------------------------------------------------------
    # 6. TWO-HANDED DC-15S CARBINE CRADLE (rifle_fore_dist = 0.27m)
    # -----------------------------------------------------------------------
    rifle_pos_w_c = _Vec3Curve([
        (0.0, i_rifle_pos),
        (2.5, v3(-0.184, -0.276, 1.132)),
        (6.0, v3(-0.196, -0.305, 0.905)),
        (9.5, v3(-0.210, -0.325, 0.720)),
        (33.0, v3(-0.220, -0.315, 0.715)),
        (37.0, v3(-0.240, -0.305, 0.840)),
        (42.0, v3(-0.210, -0.270, 1.035)),
        (46.0, v3(-0.185, -0.245, 1.160)),
        (48.0, i_rifle_pos),
    ])
    rifle_dir_w_c = _DirCurve([
        (0.0, i_rifle_dir),
        (2.5, v3(0.35, -0.85, -0.39)),
        (6.0, v3(0.35, -0.89, -0.29)),
        (9.5, v3(0.30, -0.93, -0.21)),
        (33.0, v3(0.18, -0.94, -0.29)),
        (37.0, v3(0.24, -0.90, -0.36)),
        (43.0, v3(0.31, -0.86, -0.40)),
        (48.0, i_rifle_dir),
    ])
    rifle_up_w_c = _DirCurve([
        (0.0, UP),
        (6.0, v3(0.16, 0.04, 0.98)),
        (35.0, v3(0.12, 0.04, 0.99)),
        (42.0, v3(0.04, 0.01, 1.00)),
        (48.0, UP),
    ])

    # Streamlined forward-oriented carbine cradle so barrel stays compactly in front
    # of chestplate at f13 (zero silhouette spike behind back!) and clear everywhere
    rifle_pos_t_c = _Vec3Curve([
        (6.0, v3(-0.11, -0.32, 0.10)),
        (13.0, v3(-0.09, -0.36, 0.03)),
        (18.0, v3(-0.08, -0.39, -0.01)),
        (22.0, v3(-0.08, -0.39, -0.01)),
        (28.0, v3(-0.11, -0.35, 0.04)),
        (35.0, v3(-0.14, -0.30, 0.12)),
    ])
    rifle_dir_t_c = _DirCurve([
        (6.0, v3(0.30, -0.93, -0.20)),
        (14.0, v3(0.22, -0.96, -0.17)),     # Forward-aligned: clean front silhouette at f13!
        (22.0, v3(0.24, -0.95, -0.17)),
        (28.0, v3(0.06, -0.98, -0.18)),
        (35.0, v3(0.18, -0.94, -0.28)),
    ])
    rifle_up_t_c = _DirCurve([
        (6.0, v3(0.18, 0.04, 0.98)),
        (14.0, v3(0.20, 0.06, 0.98)),
        (22.0, v3(0.16, 0.04, 0.99)),
        (28.0, v3(0.08, 0.04, 0.99)),
        (35.0, v3(0.12, 0.04, 0.99)),
    ])

    r_ep_local_c = _DirCurve([
        (0.0, i_r_ep),
        (8.0, v3(-0.56, 0.36, -0.74)),
        (16.0, v3(-0.50, 0.32, -0.80)),
        (24.0, v3(-0.52, 0.34, -0.78)),
        (35.0, v3(-0.66, 0.46, -0.59)),
        (48.0, i_r_ep),
    ])
    l_ep_local_c = _DirCurve([
        (0.0, i_l_ep),
        (8.0, v3(0.56, 0.36, -0.74)),
        (16.0, v3(0.54, 0.32, -0.78)),
        (24.0, v3(0.54, 0.34, -0.77)),
        (35.0, v3(0.52, 0.40, -0.75)),
        (48.0, i_l_ep),
    ])

    shrug_c = _ScalarCurve([
        (0.0, i_shrug),
        (7.0, 0.30),
        (14.0, 0.36),
        (22.0, 0.35),
        (31.0, 0.30),
        (37.0, 0.27),
        (44.0, 0.21),
        (48.0, i_shrug),
    ])

    # -----------------------------------------------------------------------
    # 7. FRAME-BY-FRAME EVALUATION (60 FPS, C1 Continuous)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fi in range(TOTAL_FRAMES + 1):
        f = float(fi)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        R_body = eval_R_body(f)
        com_w = com_world_c.eval(f)
        hips_pos = eval_hips_pos(f)

        # Pelvis
        hp, hy, hr = hips_rot_c.eval(f)
        R_hips_local = char_rot_matrix(hp, hy, hr)
        world_R["Hips"] = R_body @ R_hips_local @ rig.rest_R["Hips"]

        # Progressive vertebral chain (lumbar -> mid -> thoracic phase lag)
        lag_env = _smootherstep(0.0, 4.0, f) * (1.0 - _smootherstep(44.0, 48.0, f))
        R_cum = R_body @ R_hips_local
        for sname, weight, lag_f in (
            ("Spine", 0.28, 0.0),
            ("Spine1", 0.34, 0.85),
            ("Spine2", 0.38, 1.70),
        ):
            f_seg = clamp(f - lag_f * lag_env, 0.0, float(TOTAL_FRAMES))
            sp, sy, sr = spine_rot_c.eval(f_seg)
            R_cum = R_cum @ char_rot_matrix(sp * weight, sy * weight, sr * weight)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # Head & Neck
        head_tuck_w = _smootherstep(1.5, 9.5, f) * (1.0 - _smootherstep(31.5, 42.5, f))
        hwp, hwy, hwr = head_world_c.eval(f)
        htp, hty, htr = head_tuck_c.eval(f)
        R_head_delta = _slerp_mat3(
            char_rot_matrix(hwp, hwy, hwr),
            R_cum @ char_rot_matrix(htp, hty, htr),
            head_tuck_w,
        )
        R_neck_delta = _slerp_mat3(R_cum, R_head_delta, 0.45)
        world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # --- LEFT LEG ---
        if f <= L_OFF_F:
            l_foot_pos = l_foot_pre_c.eval(f)
            ly = l_yaw_pre_c.eval(f)
            lp = l_pitch_pre_c.eval(f)
            lr = l_roll_pre_c.eval(f)
            R_l_foot_d = _foot_rot_mat(ly, lp, lr)
            R_ltoe_flat = _foot_rot_mat(ly, 0.0, lr * 0.5)
            l_kp = safe_norm(Matrix.Rotation(math.radians(ly), 3, "Z") @ v3(0.22, -1.0, 0.10))
            l_toe_air = 0.0
        elif f < L_ON_F:
            l_foot_pos = hips_pos + R_body @ l_foot_air_hips_c.eval(f)
            if f < 17.0:
                w_rot = _smootherstep(L_OFF_F, 17.0, f)
                R_l_local = _slerp_mat3(R_lf_off_local, R_lf_tuck_mid, w_rot)
            elif f <= 24.5:
                R_l_local = R_lf_tuck_mid
            else:
                w_rot = _smootherstep(24.5, L_ON_F, f)
                R_l_local = _slerp_mat3(R_lf_tuck_mid, R_lf_on_local, w_rot)
            R_l_foot_d = R_body @ R_l_local
            R_ltoe_flat = _foot_rot_mat(18.0, 0.0, 5.0)
            l_kp_air = safe_norm(R_body @ v3(0.24, -0.95, 0.22))
            l_kp_pre = safe_norm(Matrix.Rotation(math.radians(5.0), 3, "Z") @ v3(0.22, -1.0, 0.10))
            l_kp_post = safe_norm(Matrix.Rotation(math.radians(18.0), 3, "Z") @ v3(0.22, -1.0, 0.10))
            if f < 15.0:
                l_kp = slerp_dir(l_kp_pre, l_kp_air, _smootherstep(L_OFF_F, 15.0, f))
            elif f > 27.0:
                l_kp = slerp_dir(l_kp_air, l_kp_post, _smootherstep(27.0, L_ON_F, f))
            else:
                l_kp = l_kp_air
            l_toe_air = _smootherstep(L_OFF_F, L_OFF_F + 4.0, f) * (1.0 - _smootherstep(L_ON_F - 4.0, L_ON_F, f))
        else:
            l_foot_pos = i_l_foot.copy()
            ly = l_yaw_post_c.eval(f)
            lp = l_pitch_post_c.eval(f)
            lr = l_roll_post_c.eval(f)
            R_l_foot_d = _foot_rot_mat(ly, lp, lr)
            R_ltoe_flat = _foot_rot_mat(ly, 0.0, lr * 0.5)
            l_kp = safe_norm(Matrix.Rotation(math.radians(ly), 3, "Z") @ v3(0.22, -1.0, 0.10))
            l_toe_air = 0.0

        _solve_unified_leg(
            rig, world_R, hips_pos, "L",
            l_foot_pos, R_l_foot_d, R_ltoe_flat, l_toe_air, l_kp,
        )

        # --- RIGHT LEG ---
        if f <= R_OFF_F:
            r_foot_pos = r_foot_pre_c.eval(f)
            ry = r_yaw_pre_c.eval(f)
            rp = r_pitch_pre_c.eval(f)
            rr_ft = r_roll_pre_c.eval(f)
            R_r_foot_d = _foot_rot_mat(ry, rp, rr_ft)
            R_rtoe_flat = _foot_rot_mat(ry, 0.0, rr_ft * 0.5)
            r_kp = safe_norm(Matrix.Rotation(math.radians(ry), 3, "Z") @ v3(-0.22, -1.0, 0.10))
            r_toe_air = 0.0
        elif f < R_ON_F:
            r_foot_pos = hips_pos + R_body @ r_foot_air_hips_c.eval(f)
            if f < 14.5:
                w_rot = _smootherstep(R_OFF_F, 14.5, f)
                R_r_local = _slerp_mat3(R_rf_off_local, R_rf_tuck_mid, w_rot)
            elif f <= 26.5:
                R_r_local = R_rf_tuck_mid
            else:
                w_rot = _smootherstep(26.5, R_ON_F, f)
                R_r_local = _slerp_mat3(R_rf_tuck_mid, R_rf_on_local, w_rot)
            R_r_foot_d = R_body @ R_r_local
            R_rtoe_flat = _foot_rot_mat(-32.0, 0.0, -5.0)
            r_kp_air = safe_norm(R_body @ v3(-0.24, -0.95, 0.22))
            r_kp_pre = safe_norm(Matrix.Rotation(math.radians(-27.0), 3, "Z") @ v3(-0.22, -1.0, 0.10))
            r_kp_post = safe_norm(Matrix.Rotation(math.radians(-32.0), 3, "Z") @ v3(-0.22, -1.0, 0.10))
            if f < 11.5:
                r_kp = slerp_dir(r_kp_pre, r_kp_air, _smootherstep(R_OFF_F, 11.5, f))
            elif f > 29.0:
                r_kp = slerp_dir(r_kp_air, r_kp_post, _smootherstep(29.0, R_ON_F, f))
            else:
                r_kp = r_kp_air
            r_toe_air = _smootherstep(R_OFF_F, R_OFF_F + 4.0, f) * (1.0 - _smootherstep(R_ON_F - 4.0, R_ON_F, f))
        else:
            r_foot_pos = r_foot_post_c.eval(f)
            ry = r_yaw_post_c.eval(f)
            rp = r_pitch_post_c.eval(f)
            rr_ft = r_roll_post_c.eval(f)
            R_r_foot_d = _foot_rot_mat(ry, rp, rr_ft)
            R_rtoe_flat = _foot_rot_mat(ry, 0.0, rr_ft * 0.5)
            r_kp = safe_norm(Matrix.Rotation(math.radians(ry), 3, "Z") @ v3(-0.22, -1.0, 0.10))
            r_toe_air = _smootherstep(FOOT_SOLE_Z + 0.006, FOOT_SOLE_Z + 0.042, r_foot_pos.z)

        _solve_unified_leg(
            rig, world_R, hips_pos, "R",
            r_foot_pos, R_r_foot_d, R_rtoe_flat, r_toe_air, r_kp,
        )

        # --- TWO-HANDED DC-15S CARBINE & ARMS ---
        arm_tuck_w = _smootherstep(4.5, 13.5, f) * (1.0 - _smootherstep(30.5, 38.5, f))

        rp_w = rifle_pos_w_c.eval(f)
        rd_w = rifle_dir_w_c.eval(f)
        ru_w = rifle_up_w_c.eval(f)

        rp_t = com_w + R_body @ rifle_pos_t_c.eval(f)
        rd_t = safe_norm(R_body @ rifle_dir_t_c.eval(f))
        ru_t = safe_norm(R_body @ rifle_up_t_c.eval(f))

        rifle_pos = rp_w.lerp(rp_t, arm_tuck_w)
        rifle_dir = slerp_dir(rd_w, rd_t, arm_tuck_w)
        rifle_up_hint = slerp_dir(ru_w, ru_t, arm_tuck_w)

        r_left = safe_norm(rifle_up_hint.cross(rifle_dir), LEFT)
        rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R(
            "R",
            safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
            r_left,
            prev_palm=prev_r_palm,
        )
        lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST - rifle_up * 0.025 + r_left * 0.015
        R_lh = build_hand_world_R(
            "L",
            safe_norm(rifle_dir * 0.88 - r_left * 0.32),
            rifle_up,
            prev_palm=prev_l_palm,
        )

        r_pole = safe_norm(R_body @ r_ep_local_c.eval(f))
        l_pole = safe_norm(R_body @ l_ep_local_c.eval(f))
        shrug = shrug_c.eval(f)

        _solve_arm_ik_c2(rig, world_R, p_spine2, "R", rifle_pos, r_pole, R_rh, shrug)
        _solve_arm_ik_c2(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug)

        apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
        apply_finger_preset(rig, world_R, "L", "grip_rifle_l")

        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    ground_clip_feet(rig, frames, mode="body_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.37,
        "footsteps": [0.55, 0.60],
    }
    return frames, meta
