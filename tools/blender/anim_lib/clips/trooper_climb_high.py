"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_climb_high (trooper)
AAA Tom Clancy's The Division / Star Wars Battlefront II 501st Phase II Clone Trooper
heavy armored 2.0m wall mantle (84 frames / 1.40 s @ 60 FPS, non-looping):
  - f00 -> f05 (0.00s -> 0.08s): Athletic pre-jump crouch-coil from exact
                                 trooper_low_ready_pose(); hips load low while visor
                                 snaps up to lock onto the 2.0m ledge lip and hands
                                 dip tangentially off the carbine with zero IK lock snap.
  - f05 -> f14 (0.08s -> 0.23s): Explosive triple-extension leap and high bilateral
                                 ledge grab (z ~ 2.00m, grab_ledge fingers hooking
                                 forward over the lip, palms down-back, thumbs inward).
  - f14 -> f23 (0.23s -> 0.38s): Tangible heavy armored dead-hang gravity drop (-15 cm
                                 pelvis drop while hands stay locked at the 2.0m lip),
                                 clavicle traction elevation, and left-boot wall-brace
                                 contact against the vertical face.
  - f23 -> f37 (0.38s -> 0.62s): Gritty armored pull-up surge to climb apex (0.62s)
                                 with elbows driving tightly down-and-back past the
                                 ribcage, left boot pushing hard off the wall face, and
                                 right knee driving explosively upward.
  - f37 -> f48 (0.62s -> 0.80s): High right-leg hook onto the ledge lip and heavy
                                 chest-over-ledge mantle with progressive vertebral
                                 counter-torque; wrists roll smoothly over into a
                                 flat-palm dip press with elbows tucked back-and-up.
  - f48 -> f60 (0.80s -> 1.00s): Right boot plants flat on the upper deck (f57 / 0.95s)
                                 into a deep load-bearing lunge while both hands deliver
                                 a strong triceps push-off press off the deck edge.
  - f60 -> f71 (1.00s -> 1.18s): Left boot plants solidly on the upper deck (f68 / 1.13s)
                                 as hips drive upward and arms gather smoothly into
                                 two-handed DC-15S rifle_2h handling (fore_dist = 0.27m).
  - f71 -> f84 (1.18s -> 1.40s): Tactically controlled rise through a subtle buoyant
                                 arrival crest (f78) and crisp settle into exact
                                 trooper_low_ready_pose() with zero floor sinking.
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
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    compute_spec_hand_Rs,
    lerp,
    safe_norm,
    simulate_robe_bones,
    slerp_mat3,
    solve_2bone_ik,
    solve_leg_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_climb_high"
VARIANT = "trooper"

# v2.2.0: 45 frames @ 60 FPS = 0.7500 s (matches ClimbVaultSystem.CLIMB_DURATION ~0.68..0.78 s without 2x squash!)
# Underlying PCHIP splines are authored on the canonical 0..84 domain and sampled continuously.
SRC_FRAMES = 84
TOTAL_FRAMES = 45
RIFLE_FORE_DIST = 0.270


# ---------------------------------------------------------------------------
# C1 Fritsch-Carlson Monotone PCHIP Spline & Kinetic-Chain Helpers
# ---------------------------------------------------------------------------
class _PchipTrack:
    """Shape-preserving C1 Fritsch-Carlson cubic Hermite spline (zero ringing/freezes)."""

    def __init__(
        self,
        knots: Sequence[Tuple[float, float]],
        zero_end_slopes: bool = True,
    ) -> None:
        n = len(knots)
        self.t = [float(k[0]) for k in knots]
        self.y = [float(k[1]) for k in knots]
        self.m = [0.0] * n
        if n < 2:
            return
        h = [self.t[i + 1] - self.t[i] for i in range(n - 1)]
        d = [(self.y[i + 1] - self.y[i]) / max(1e-6, h[i]) for i in range(n - 1)]

        for i in range(1, n - 1):
            if d[i - 1] * d[i] > 0.0:
                w1 = 2.0 * h[i] + h[i - 1]
                w2 = h[i] + 2.0 * h[i - 1]
                self.m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
            else:
                self.m[i] = 0.0

        if zero_end_slopes or n == 2:
            self.m[0] = 0.0
            self.m[-1] = 0.0
        else:
            m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / max(1e-6, h[0] + h[1])
            if m0 * d[0] <= 0.0:
                m0 = 0.0
            elif abs(m0) > 3.0 * abs(d[0]):
                m0 = 3.0 * d[0]
            self.m[0] = m0

            mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / max(1e-6, h[-1] + h[-2])
            if mn * d[-1] <= 0.0:
                mn = 0.0
            elif abs(mn) > 3.0 * abs(d[-1]):
                mn = 3.0 * d[-1]
            self.m[-1] = mn

    def eval(self, fr: float) -> float:
        if fr <= self.t[0]:
            return self.y[0]
        if fr >= self.t[-1]:
            return self.y[-1]
        lo = 0
        hi = len(self.t) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if self.t[mid] <= fr:
                lo = mid
            else:
                hi = mid
        dt = max(1e-6, self.t[hi] - self.t[lo])
        u = (fr - self.t[lo]) / dt
        u2 = u * u
        u3 = u2 * u
        h00 = 2.0 * u3 - 3.0 * u2 + 1.0
        h10 = u3 - 2.0 * u2 + u
        h01 = -2.0 * u3 + 3.0 * u2
        h11 = u3 - u2
        return (
            h00 * self.y[lo]
            + h10 * (self.m[lo] * dt)
            + h01 * self.y[hi]
            + h11 * (self.m[hi] * dt)
        )


class _PchipVec3:
    """3-channel C1 Fritsch-Carlson PCHIP vector spline."""

    def __init__(
        self,
        knots: Sequence[Tuple[float, float, float, float]],
        zero_end_slopes: bool = True,
    ) -> None:
        self.x = _PchipTrack([(k[0], k[1]) for k in knots], zero_end_slopes)
        self.y = _PchipTrack([(k[0], k[2]) for k in knots], zero_end_slopes)
        self.z = _PchipTrack([(k[0], k[3]) for k in knots], zero_end_slopes)

    def eval(self, fr: float) -> Vector:
        return v3(self.x.eval(fr), self.y.eval(fr), self.z.eval(fr))


def _smootherstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _smooth_ramp(edge0: float, edge1: float, x: float, ramp_frac: float = 0.20) -> float:
    """C2-smooth cosine-cornered constant-velocity ramp (low peak slope = 1/(1-r))."""
    u = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    r = clamp(ramp_frac, 0.05, 0.45)
    v = 1.0 / (1.0 - r)
    if u < r:
        return 0.5 * v * (u - (r / math.pi) * math.sin(math.pi * u / r))
    if u <= 1.0 - r:
        return 0.5 * v * r + v * (u - r)
    w = 1.0 - u
    return 1.0 - 0.5 * v * (w - (r / math.pi) * math.sin(math.pi * w / r))


def _lag_time(fr: float, lag_frames: float) -> float:
    """Strictly monotonic C-infinity kinetic-chain phase lag vanishing at f00 & fN."""
    u = clamp(fr / float(SRC_FRAMES), 0.0, 1.0)
    envelope = math.sin(math.pi * u) ** 2
    return clamp(fr - lag_frames * envelope, 0.0, float(SRC_FRAMES))


def _soft_reach_target(
    root_pos: Vector,
    target: Vector,
    max_len: float,
    soft_frac: float = 0.87,
    hard_frac: float = 0.955,
) -> Vector:
    """C-infinity radial cushion preventing hard IK full-extension lock snaps."""
    vec = target - root_pos
    dist = vec.length
    soft_d = max_len * soft_frac
    if dist <= soft_d or dist < 1e-6:
        return target
    headroom = max_len * (hard_frac - soft_frac)
    clamped_d = soft_d + headroom * math.tanh((dist - soft_d) / max(1e-5, headroom))
    return root_pos + (vec / dist) * clamped_d


def _slerp_bezier_mat3(m0: Matrix, m_mid: Matrix, m1: Matrix, u: float) -> Matrix:
    """C-infinity quadratic Bezier geodesic SLERP on SO(3) through an anatomical waypoint."""
    u = clamp(u, 0.0, 1.0)
    a = slerp_mat3(m0, m_mid, u)
    b = slerp_mat3(m_mid, m1, u)
    return slerp_mat3(a, b, u)


def _solve_arm_ik_smooth(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.25,
    canonical_blend: float = 0.0,
) -> None:
    """2-bone arm IK with singularity-free bilinear determinant forearm pronation twist.

    Uses det(fa_x, hand_x, f_dir) = proj_len * sin(raw_twist), which is C-infinity everywhere
    with Lipschitz bound 1.0 and zero division or threshold pop when hand_x aligns with f_dir.
    Blends smoothly to exact canonical core.py twist at clip boundaries (f00 and fN).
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

    # Singularity-free polynomial twist: det(fa_x, hand_x, f_dir) == proj_len * sin(raw_twist)
    hand_x = hand_world_R.col[0]
    fa_x = R_fa_base.col[0]
    det_twist = clamp(fa_x.cross(hand_x).dot(f_dir), -1.0, 1.0)
    twist_poly = math.radians(38.0) * det_twist

    if canonical_blend > 1e-5:
        hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
        if hand_x_proj.length > 0.20:
            hx_u = safe_norm(hand_x_proj)
            raw_twist = math.atan2(fa_x.cross(hx_u).dot(f_dir), clamp(fa_x.dot(hx_u), -1.0, 1.0))
            twist_canon = math.radians(48.0) * math.sin(raw_twist)
        else:
            twist_canon = 0.0
        twist_angle = lerp(twist_poly, twist_canon, canonical_blend)
    else:
        twist_angle = twist_poly

    R_fa = Matrix.Rotation(twist_angle, 3, f_dir) @ R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def _solve_leg_ik_smooth(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    side: str,
    foot_ball_pos: Vector,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    knee_pole_hint: Optional[Vector] = None,
    foot_roll_deg: float = 0.0,
) -> None:
    """2-bone leg IK with wide C1 toe-peel transition off the deck (zero takeoff snap)."""
    solve_leg_ik(
        rig,
        world_R,
        hips_pos,
        side,
        foot_ball_pos,
        foot_yaw_deg,
        foot_pitch_deg,
        knee_pole_hint=knee_pole_hint,
        toe_flat_on_ground=False,
        foot_roll_deg=foot_roll_deg,
    )
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"
    lift_w = _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.185, foot_ball_pos.z)
    eff_pitch = (foot_pitch_deg * lift_w) if foot_pitch_deg > 0.0 else foot_pitch_deg
    eff_roll = foot_roll_deg * lerp(0.5, 1.0, lift_w)
    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-eff_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(eff_pitch), 3, "X")
    )
    world_R[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


# ---------------------------------------------------------------------------
# Canonical Low-Ready Start/End Anchor & Rifle Geometry
# ---------------------------------------------------------------------------
_IDLE_SPEC = trooper_low_ready_pose()
_IDLE_RP, _IDLE_RH_R, _IDLE_LP, _IDLE_LH_R = compute_spec_hand_Rs(_IDLE_SPEC)
_IDLE_RDIR = safe_norm(_IDLE_SPEC["rifle_dir"])
_IDLE_RUP = safe_norm(_IDLE_SPEC["rifle_up"])


def _compute_rifle_hands(
    r_pos: Vector,
    r_dir: Vector,
    r_up_hint: Vector,
    prev_r_palm: Optional[Vector] = None,
    prev_l_palm: Optional[Vector] = None,
) -> Tuple[Vector, Matrix, Vector, Matrix]:
    """Exact two-handed DC-15S carbine hand targets & orientations (fore_dist = 0.27m)."""
    rd = safe_norm(r_dir)
    ru = safe_norm(r_up_hint)
    r_left = safe_norm(ru.cross(rd), LEFT)
    ru = safe_norm(rd.cross(r_left), UP)
    R_rh = build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left, prev_palm=prev_r_palm)
    lp = r_pos + rd * RIFLE_FORE_DIST - ru * 0.025 + r_left * 0.015
    R_lh = build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru, prev_palm=prev_l_palm)
    return r_pos, R_rh, lp, R_lh


# ---------------------------------------------------------------------------
# Biomechanical C1 PCHIP Tracks (84 Frames @ 60 FPS = 1.40 s)
# ---------------------------------------------------------------------------

# 1. Hips / Pelvis world translation (x, y, z)
_HIPS_POS = _PchipVec3([
    (0.0,   0.000,  0.000, 0.960),
    (5.0,   0.008,  0.044, 0.825),
    (10.0,  0.000,  0.024, 1.060),
    (14.0, -0.010,  0.022, 1.135),
    (23.0,  0.004,  0.010, 0.985),
    (30.0,  0.014,  0.002, 1.135),
    (37.0,  0.018, -0.014, 1.280),
    (47.0,  0.024, -0.056, 1.245),
    (54.0,  0.008, -0.072, 0.945),
    (59.0, -0.006, -0.068, 0.742),
    (66.0,  0.004, -0.036, 0.822),
    (71.0,  0.006, -0.018, 0.896),
    (78.0,  0.002, -0.004, 0.972),
    (84.0,  0.000,  0.000, 0.960),
])

# 2. Pelvis orientation (pitch_fwd, yaw_left, roll_left) in degrees
_HIPS_PITCH = _PchipTrack([
    (0.0,   2.0),
    (5.0,  18.0),
    (10.0, -5.5),
    (14.0, -10.0),
    (23.0, -3.0),
    (31.0, 10.0),
    (37.0, 18.5),
    (47.0, 31.0),
    (59.0, 25.5),
    (68.0, 14.5),
    (77.0,  3.2),
    (84.0,  2.0),
])
_HIPS_YAW = _PchipTrack([
    (0.0,  -16.0),
    (5.0,   -8.0),
    (13.0,   3.5),
    (23.0,   1.5),
    (36.0,   8.5),
    (47.0,  13.5),
    (59.0,  -5.0),
    (69.0, -13.0),
    (78.0, -16.8),
    (84.0, -16.0),
])
_HIPS_ROLL = _PchipTrack([
    (0.0,   0.0),
    (5.0,   1.0),
    (13.0,  2.8),
    (23.0, -1.2),
    (36.0, -4.8),
    (47.0, -8.0),
    (59.0, -2.5),
    (70.0,  1.2),
    (78.0,  0.4),
    (84.0,  0.0),
])

# 3. Total spine rotation relative to Hips (distributed progressively with phase lag!)
_SPINE_PITCH = _PchipTrack([
    (0.0,   4.0),
    (5.0,  15.0),
    (10.0, -7.5),
    (14.0, -11.5),
    (23.0, -5.0),
    (31.0, 10.5),
    (37.0, 18.5),
    (47.0, 24.0),
    (59.0, 20.5),
    (69.0, 10.5),
    (78.0,  4.8),
    (84.0,  4.0),
])
_SPINE_YAW = _PchipTrack([
    (0.0,  -4.0),
    (5.0,  -2.0),
    (13.0, -3.2),
    (23.0, -1.2),
    (36.0, -4.8),
    (47.0, -8.2),
    (59.0, -2.0),
    (70.0, -4.5),
    (84.0, -4.0),
])
_SPINE_ROLL = _PchipTrack([
    (0.0,   0.0),
    (13.0, -2.0),
    (23.0,  1.2),
    (36.0,  3.5),
    (47.0,  6.0),
    (59.0,  2.2),
    (71.0, -0.8),
    (84.0,  0.0),
])

# 4. World-space Head tracking (visor leads climb: locks onto 2.0m lip -> scans upper deck!)
_HEAD_PITCH = _PchipTrack([
    (0.0,    0.0),
    (4.0,  -14.5),
    (12.0, -29.5),
    (23.0, -25.5),
    (35.0, -14.0),
    (46.0,  -3.0),
    (58.0,   3.5),
    (70.0,   1.5),
    (78.0,  -0.6),
    (84.0,   0.0),
])
_HEAD_YAW = _PchipTrack([
    (0.0,   0.0),
    (13.0,  2.0),
    (23.0, -1.5),
    (37.0,  2.0),
    (47.0, -3.5),
    (59.0,  2.0),
    (71.0, -1.0),
    (84.0,  0.0),
])
_HEAD_ROLL = _PchipTrack([
    (0.0,   0.0),
    (13.0, -2.2),
    (23.0,  1.6),
    (37.0, -2.6),
    (47.0,  3.2),
    (59.0, -1.5),
    (72.0,  0.5),
    (84.0,  0.0),
])

# 5. Feet (ball of foot positions, yaws, pitches, rolls)
_L_FOOT_POS = _PchipVec3([
    (0.0,  0.180, -0.140, FOOT_SOLE_Z),
    (6.0,  0.180, -0.140, FOOT_SOLE_Z),
    (10.0, 0.180, -0.045, 0.135),
    (14.0, 0.178,  0.025, 0.195),
    (23.0, 0.170, -0.285, 0.275),
    (36.0, 0.185, -0.280, 0.435),
    (47.0, 0.210,  0.135, 0.445),
    (57.0, 0.220,  0.145, 0.155),
    (62.0, 0.210,  0.025, 0.095),
    (68.0, 0.180, -0.140, FOOT_SOLE_Z),
    (84.0, 0.180, -0.140, FOOT_SOLE_Z),
])
_L_FOOT_YAW = _PchipTrack([
    (0.0,  12.0),
    (6.0,  10.0),
    (14.0,  6.0),
    (23.0,  5.0),
    (36.0,  8.0),
    (47.0, 11.0),
    (59.0, 12.0),
    (68.0, 12.0),
    (84.0, 12.0),
])
_L_FOOT_PITCH = _PchipTrack([
    (0.0,   0.0),
    (5.0,   6.0),
    (9.0,  36.0),
    (14.0, 50.0),
    (23.0, 42.0),
    (36.0, 36.0),
    (47.0, 44.0),
    (58.0, 28.0),
    (64.0, 14.0),
    (68.0,  0.0),
    (84.0,  0.0),
])
_L_FOOT_ROLL = _PchipTrack([
    (0.0,   0.0),
    (23.0, -2.5),
    (36.0, -3.5),
    (47.0, -2.0),
    (68.0,  0.0),
    (84.0,  0.0),
])

_R_FOOT_POS = _PchipVec3([
    (0.0,  -0.200,  0.140, FOOT_SOLE_Z),
    (6.0,  -0.200,  0.140, FOOT_SOLE_Z),
    (10.0, -0.190,  0.025, 0.220),
    (14.0, -0.185, -0.125, 0.365),
    (23.0, -0.190, -0.080, 0.140),
    (36.0, -0.220, -0.290, 0.755),
    (47.0, -0.248, -0.360, 0.940),
    (53.0, -0.230, -0.305, 0.450),
    (57.0, -0.212, -0.220, FOOT_SOLE_Z),
    (63.0, -0.208, -0.120, FOOT_SOLE_Z),
    (70.0, -0.202,  0.040, FOOT_SOLE_Z),
    (76.0, -0.200,  0.140, FOOT_SOLE_Z),
    (84.0, -0.200,  0.140, FOOT_SOLE_Z),
])
_R_FOOT_YAW = _PchipTrack([
    (0.0,  -24.0),
    (6.0,  -18.0),
    (14.0,  -8.0),
    (23.0,  -6.0),
    (36.0, -13.0),
    (47.0, -17.0),
    (57.0, -15.0),
    (68.0, -20.0),
    (76.0, -24.0),
    (84.0, -24.0),
])
_R_FOOT_PITCH = _PchipTrack([
    (0.0,   0.0),
    (5.0,  14.0),
    (9.0,  40.0),
    (14.0, 44.0),
    (23.0, 52.0),
    (36.0, 20.0),
    (47.0,  7.0),
    (53.0, 14.0),
    (57.0,  0.0),
    (62.0,  0.0),
    (67.0, 12.0),
    (72.0,  6.0),
    (76.0,  0.0),
    (84.0,  0.0),
])
_R_FOOT_ROLL = _PchipTrack([
    (0.0,  0.0),
    (36.0, 3.5),
    (47.0, 4.5),
    (57.0, 0.0),
    (84.0, 0.0),
])

_L_KNEE_POLE = _PchipVec3([
    (0.0,   0.26, -0.96, 0.10),
    (14.0,  0.24, -0.95, 0.18),
    (23.0,  0.28, -0.93, 0.24),
    (36.0,  0.32, -0.91, 0.26),
    (47.0,  0.36, -0.89, 0.24),
    (59.0,  0.34, -0.92, 0.18),
    (68.0,  0.28, -0.95, 0.12),
    (84.0,  0.26, -0.96, 0.10),
])
_R_KNEE_POLE = _PchipVec3([
    (0.0,  -0.38, -0.92, 0.10),
    (14.0, -0.28, -0.93, 0.24),
    (23.0, -0.26, -0.94, 0.20),
    (36.0, -0.40, -0.86, 0.34),
    (47.0, -0.47, -0.79, 0.38),
    (57.0, -0.36, -0.91, 0.20),
    (68.0, -0.36, -0.92, 0.14),
    (84.0, -0.38, -0.92, 0.10),
])

# 6. Climb-phase bilateral hand trajectories (arm_mode="free" from leap through deck press)
#    LeftHand dips downward-outward in sync with the f00..f05 crouch so LeftArm exits full
#    extension gradually (zero f02 square-root elbow-bend spike!).
_R_HAND_CLIMB = _PchipVec3([
    (0.0,  _IDLE_RP.x, _IDLE_RP.y, _IDLE_RP.z),
    (5.0,  -0.232, -0.285, 1.105),
    (10.0, -0.228, -0.315, 1.665),
    (14.0, -0.220, -0.255, 2.020),
    (23.0, -0.220, -0.225, 1.980),
    (29.0, -0.236, -0.275, 1.815),
    (37.0, -0.252, -0.335, 1.445),
    (47.0, -0.258, -0.360, 1.245),
    (54.0, -0.250, -0.380, 0.955),
    (59.0, -0.245, -0.385, 0.755),
    (65.0, -0.215, -0.330, 0.925),
    (71.0, -0.176, -0.268, 1.132),
    (78.0, -0.178, -0.244, 1.192),
    (84.0, _IDLE_RP.x, _IDLE_RP.y, _IDLE_RP.z),
])
_L_HAND_CLIMB = _PchipVec3([
    (0.0,  _IDLE_LP.x, _IDLE_LP.y, _IDLE_LP.z),
    (1.0,  -0.058, -0.436, 1.038),
    (3.0,  -0.008, -0.472, 0.975),
    (5.0,   0.080, -0.494, 0.924),
    (8.0,   0.185, -0.425, 1.280),
    (11.0,  0.218, -0.315, 1.770),
    (14.0,  0.220, -0.258, 2.005),
    (23.0,  0.220, -0.225, 1.980),
    (29.0,  0.236, -0.275, 1.812),
    (37.0,  0.252, -0.335, 1.435),
    (47.0,  0.258, -0.360, 1.235),
    (54.0,  0.250, -0.380, 0.950),
    (59.0,  0.245, -0.385, 0.755),
    (65.0,  0.145, -0.425, 0.890),
    (71.0, -0.088, -0.486, 1.018),
    (78.0, -0.077, -0.456, 1.055),
    (84.0, _IDLE_LP.x, _IDLE_LP.y, _IDLE_LP.z),
])

# 7. Two-handed DC-15S carbine tracks (locked at f00 and seamlessly from f71 -> f84)
_RIFLE_POS = _PchipVec3([
    (0.0,  _IDLE_RP.x, _IDLE_RP.y, _IDLE_RP.z),
    (68.0, -0.184, -0.285, 1.065),
    (71.0, -0.176, -0.268, 1.132),
    (78.0, -0.178, -0.244, 1.192),
    (84.0, _IDLE_RP.x, _IDLE_RP.y, _IDLE_RP.z),
])
_RIFLE_DIR = _PchipVec3([
    (0.0,  _IDLE_RDIR.x, _IDLE_RDIR.y, _IDLE_RDIR.z),
    (68.0,  0.25, -0.86, -0.44),
    (71.0,  0.29, -0.87, -0.39),
    (78.0,  0.33, -0.85, -0.40),
    (84.0, _IDLE_RDIR.x, _IDLE_RDIR.y, _IDLE_RDIR.z),
])

# 8. Elbow poles: tucked cleanly along torso (ZERO chicken wings, gentle f21..f38 arc)
_R_ELBOW_POLE = _PchipVec3([
    (0.0,  -0.72,  0.50, -0.48),
    (5.0,  -0.60,  0.48, -0.64),
    (10.0, -0.46, -0.36, -0.81),
    (14.0, -0.42, -0.78, -0.46),
    (21.0, -0.40, -0.72, -0.56),
    (27.0, -0.38, -0.36, -0.85),
    (33.0, -0.36,  0.18, -0.92),
    (38.0, -0.34,  0.62, -0.71),
    (43.0, -0.31,  0.94, -0.10),
    (48.0, -0.29,  0.86,  0.42),
    (58.0, -0.31,  0.88,  0.36),
    (65.0, -0.56,  0.74, -0.36),
    (71.0, -0.70,  0.54, -0.47),
    (84.0, -0.72,  0.50, -0.48),
])
_L_ELBOW_POLE = _PchipVec3([
    (0.0,   0.50,  0.40, -0.76),
    (5.0,   0.50,  0.40, -0.77),
    (10.0,  0.44, -0.36, -0.82),
    (14.0,  0.42, -0.78, -0.46),
    (21.0,  0.40, -0.72, -0.56),
    (27.0,  0.38, -0.36, -0.85),
    (33.0,  0.36,  0.18, -0.92),
    (38.0,  0.34,  0.62, -0.71),
    (43.0,  0.31,  0.94, -0.10),
    (48.0,  0.29,  0.86,  0.42),
    (58.0,  0.31,  0.88,  0.36),
    (65.0,  0.46,  0.62, -0.63),
    (71.0,  0.49,  0.44, -0.75),
    (84.0,  0.50,  0.40, -0.76),
])

# 9. Clavicle traction / bracing factor
_SHRUG = _PchipTrack([
    (0.0,  0.20),
    (5.0,  0.18),
    (14.0, 0.39),
    (23.0, 0.44),
    (37.0, 0.34),
    (47.0, 0.32),
    (59.0, 0.30),
    (71.0, 0.22),
    (84.0, 0.20),
])

# ---------------------------------------------------------------------------
# Anatomical Hand Orientations (Fingers Hook Forward -Y, Palms Down, Thumbs In)
# ---------------------------------------------------------------------------
_RH_HANG_R = build_hand_world_R("R", safe_norm(v3(0.96, 0.20, -0.14)), safe_norm(v3(0.08, 0.30, -0.95)))
_LH_HANG_R = build_hand_world_R("L", safe_norm(v3(-0.96, 0.20, -0.14)), safe_norm(v3(-0.08, 0.30, -0.95)))

_RH_PRESS_R = build_hand_world_R("R", safe_norm(v3(0.98, 0.18, 0.0)), safe_norm(v3(0.04, -0.06, -0.99)))
_LH_PRESS_R = build_hand_world_R("L", safe_norm(v3(-0.98, 0.18, 0.0)), safe_norm(v3(-0.04, -0.06, -0.99)))

# Mid-transition anatomical pronation/supination waypoints (zero 180-deg wrist flips)
_RH_OUT_MID_R = build_hand_world_R("R", safe_norm(v3(0.76, -0.58, 0.28)), safe_norm(v3(0.62, 0.36, -0.70)))
_LH_OUT_MID_R = build_hand_world_R("L", safe_norm(v3(-0.66, -0.62, 0.42)), safe_norm(v3(-0.88, -0.22, 0.42)))

_RH_IN_MID_R = build_hand_world_R("R", safe_norm(v3(0.72, -0.64, 0.24)), safe_norm(v3(0.68, 0.28, -0.68)))
_LH_IN_MID_R = build_hand_world_R("L", safe_norm(v3(-0.62, -0.70, 0.36)), safe_norm(v3(-0.88, -0.28, 0.38)))


def _solve_climb_high_frame(
    rig: RigInfo,
    f: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Solve one 60 FPS frame of the heavy armored 501st 2.0m wall mantle at spline time `f` in [0..84]."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- 1. Hips / Pelvis (kinetic chain leader) ---
    hips_pos = _HIPS_POS.eval(f)
    hips_rot = (_HIPS_PITCH.eval(f), _HIPS_YAW.eval(f), _HIPS_ROLL.eval(f))
    R_hips = char_rot_matrix(*hips_rot)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (phase-lagged lumbar -> thoracic follow-through) ---
    R_cum = R_hips
    for sname, weight, lag in (
        ("Spine", 0.28, 0.65),
        ("Spine1", 0.34, 1.35),
        ("Spine2", 0.38, 2.05),
    ):
        tf = _lag_time(f, lag)
        sp = _SPINE_PITCH.eval(tf) * weight
        sy = _SPINE_YAW.eval(tf) * weight
        sr = _SPINE_ROLL.eval(tf) * weight
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon/Ledge-Tracking Head ---
    R_head_target = char_rot_matrix(_HEAD_PITCH.eval(f), _HEAD_YAW.eval(f), _HEAD_ROLL.eval(f))
    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 for shoulder reach cushion
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Legs (Analytic 2-bone IK with C1 toe-peel & exact deck grounding) ---
    l_foot = _L_FOOT_POS.eval(f)
    r_foot = _R_FOOT_POS.eval(f)
    l_foot.z = max(FOOT_SOLE_Z, l_foot.z)
    r_foot.z = max(FOOT_SOLE_Z, r_foot.z)

    pole_w = math.sin(math.pi * clamp(f / float(SRC_FRAMES), 0.0, 1.0)) ** 0.5
    l_knee = safe_norm(_L_KNEE_POLE.eval(f)) if pole_w > 1e-4 else None
    r_knee = safe_norm(_R_KNEE_POLE.eval(f)) if pole_w > 1e-4 else None

    _solve_leg_ik_smooth(
        rig, world_R, hips_pos, "L",
        l_foot, _L_FOOT_YAW.eval(f), _L_FOOT_PITCH.eval(f),
        knee_pole_hint=l_knee,
        foot_roll_deg=_L_FOOT_ROLL.eval(f),
    )
    _solve_leg_ik_smooth(
        rig, world_R, hips_pos, "R",
        r_foot, _R_FOOT_YAW.eval(f), _R_FOOT_PITCH.eval(f),
        knee_pole_hint=r_knee,
        foot_roll_deg=_R_FOOT_ROLL.eval(f),
    )

    # --- 5. Arms & Hands (Smooth Rifle <-> Ledge Grab <-> Mantle Press <-> Rifle) ---
    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    rifle_pos_cur = _RIFLE_POS.eval(f)
    rifle_dir_cur = safe_norm(_RIFLE_DIR.eval(f))
    rp_rif, R_rh_rif, lp_rif, R_lh_rif = _compute_rifle_hands(
        rifle_pos_cur, rifle_dir_cur, _IDLE_RUP, prev_r_palm=prev_r_palm, prev_l_palm=prev_l_palm
    )

    rp_clm = _R_HAND_CLIMB.eval(f)
    lp_clm = _L_HAND_CLIMB.eval(f)

    # Soft radial reach cushion during high grab & dead-hang so elbows never hard-lock snap
    arm_max = rig.rest_len["LeftArm"] + rig.rest_len["LeftForeArm"]
    if 8.0 <= f <= 62.0:
        r_sh_est = p_spine2 + world_R["Spine2"] @ rig.local_head_offset["RightShoulder"] + v3(-0.08, 0.0, 0.06)
        l_sh_est = p_spine2 + world_R["Spine2"] @ rig.local_head_offset["LeftShoulder"] + v3(0.08, 0.0, 0.06)
        rp_clm = _soft_reach_target(r_sh_est, rp_clm, arm_max, soft_frac=0.87, hard_frac=0.955)
        lp_clm = _soft_reach_target(l_sh_est, lp_clm, arm_max, soft_frac=0.87, hard_frac=0.955)

    if f <= 1e-4:
        rh_pos, R_rh, lh_pos, R_lh = rp_rif, R_rh_rif, lp_rif, R_lh_rif
    elif f < 15.0:
        u_out = _smooth_ramp(0.0, 15.0, f, ramp_frac=0.20)
        rh_pos = rp_clm
        lh_pos = lp_clm
        R_rh = _slerp_bezier_mat3(_IDLE_RH_R, _RH_OUT_MID_R, _RH_HANG_R, u_out)
        R_lh = _slerp_bezier_mat3(_IDLE_LH_R, _LH_OUT_MID_R, _LH_HANG_R, u_out)
    elif f <= 57.0:
        u_press = _smooth_ramp(33.0, 49.0, f, ramp_frac=0.25)
        rh_pos = rp_clm
        lh_pos = lp_clm
        R_rh = slerp_mat3(_RH_HANG_R, _RH_PRESS_R, u_press)
        R_lh = slerp_mat3(_LH_HANG_R, _LH_PRESS_R, u_press)
    elif f < 71.0:
        u_in = _smooth_ramp(57.0, 71.0, f, ramp_frac=0.20)
        u_pos = _smootherstep(64.0, 71.0, f)
        rh_pos = rp_clm.lerp(rp_rif, u_pos)
        lh_pos = lp_clm.lerp(lp_rif, u_pos)
        R_rh = _slerp_bezier_mat3(_RH_PRESS_R, _RH_IN_MID_R, R_rh_rif, u_in)
        R_lh = _slerp_bezier_mat3(_LH_PRESS_R, _LH_IN_MID_R, R_lh_rif, u_in)
    else:
        rh_pos, R_rh, lh_pos, R_lh = rp_rif, R_rh_rif, lp_rif, R_lh_rif

    r_pole = safe_norm(_R_ELBOW_POLE.eval(f))
    l_pole = safe_norm(_L_ELBOW_POLE.eval(f))
    shrug = _SHRUG.eval(f)

    # Blend smoothly to exact canonical core.py forearm twist only right at f00 and fN
    canon_w = max(1.0 - _smoothstep(0.0, 4.0, f), _smoothstep(79.0, float(SRC_FRAMES), f))

    _solve_arm_ik_smooth(rig, world_R, p_spine2, "R", rh_pos, r_pole, R_rh, shrug, canonical_blend=canon_w)
    _solve_arm_ik_smooth(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug, canonical_blend=canon_w)

    # --- 6. Continuous Finger Blending (Zero Single-Frame Snaps) ---
    if f <= 1e-4 or f >= 71.0:
        r_fing = "grip_rifle_r"
        l_fing = "grip_rifle_l"
    elif f < 13.0:
        a = _smooth_ramp(0.0, 13.0, f, ramp_frac=0.22)
        r_fing = ("grip_rifle_r", "grab_ledge", a)
        l_fing = ("grip_rifle_l", "grab_ledge", a)
    elif f <= 57.0:
        r_fing = "grab_ledge"
        l_fing = "grab_ledge"
    else:
        a = _smooth_ramp(57.0, 71.0, f, ramp_frac=0.22)
        r_fing = ("grab_ledge", "grip_rifle_r", a)
        l_fing = ("grab_ledge", "grip_rifle_l", a)

    apply_finger_preset(rig, world_R, "R", r_fing)
    apply_finger_preset(rig, world_R, "L", l_fing)

    # Neutral robe bones (501st Clone Trooper armor has no Jedi cloth skirt)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def _enforce_floor_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Guarantee zero foot/ankle sinking below FOOT_SOLE_Z on any frame."""
    for i, (hp, wr) in enumerate(frames):
        pos = rig.fk_positions(wr, hp)
        lo = min(
            pos["LeftToeBase"].z,
            pos["RightToeBase"].z,
            pos["LeftFoot"].z,
            pos["RightFoot"].z,
        )
        if lo < FOOT_SOLE_Z:
            dz = FOOT_SOLE_Z - lo
            frames[i] = (v3(hp.x, hp.y, hp.z + dz), wr)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS non-looping trooper_climb_high 2.0m wall mantle animation clip (0.75 s)."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f_src = fr * (SRC_FRAMES / float(TOTAL_FRAMES))
        hp, wr = _solve_climb_high_frame(rig, f_src, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Clone trooper armor has no Jedi cloth robe simulation
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    # Enforce strict floor clearance (min_toe_z >= 0.019 m, never clamping airborne heights)
    _enforce_floor_clearance(rig, frames)

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.333,
        "footsteps": [0.517],
    }
    return frames, meta
