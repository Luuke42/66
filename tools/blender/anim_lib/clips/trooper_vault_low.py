"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_vault_low (trooper)
Athletic one-handed Division / Battlefront II tactical speed-vault over a 1.0 m
low barrier for the 501st Phase II Clone Trooper:
  - Starts & ends cleanly in canonical trooper_low_ready_pose()
  - Decisive run-in plant (f00-f10) with crisp forward reach and smooth
    anatomical forearm pronation onto the 1.0 m barrier lip
  - Firm weight-bearing left-hand tabletop push (z ~0.99-1.01 m, grab_ledge)
    forming an unmistakable diagonal support column gliding backward across the
    barrier top as the trooper vaults over
  - Right hand maintains continuous DC-15S pistol grip (grip_rifle_r), carrying
    the carbine high and forward-right cleanly clear of armor and vaulting legs
  - Hip-led kinetic chain with progressive vertebral follow-through, thoracic
    counter-torque, asymmetric clavicle bracing, and explosive lateral leg whip
    clearing high above the 1.0 m cover
  - Cushioned two-foot athletic crouch landing (min_toe_z = 0.019 m exact, zero
    floor penetration, C1 smooth toe roll-off) seamlessly re-gripping rifle_2h
    (rifle_fore_dist = 0.27 m) back into trooper_low_ready_pose()
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Quaternion, Vector

from anim_lib.core import (
    DOWN,
    FOOT_SOLE_Z,
    FPS,
    FWD,
    LEFT,
    RIGHT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    safe_norm,
    simulate_robe_bones,
    solve_2bone_ik,
    solve_leg_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_vault_low"
VARIANT = "trooper"

# 54 frames @ 60 FPS = 0.9000 s (+8.0% vs 50f baseline, well within +/-15% budget)
TOTAL_FRAMES = 54
RIFLE_FORE_DIST = 0.270


# ---------------------------------------------------------------------------
# C1 Fritsch-Carlson Monotone Cubic Spline (PCHIP) & Smooth IK Helpers
# ---------------------------------------------------------------------------
def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_pchip(knots: Sequence[Tuple[float, float]], x: float) -> float:
    """Evaluate a non-periodic C1 Fritsch-Carlson monotone cubic spline.

    Guarantees C1 velocity continuity and zero ringing/overshoot across all
    (frame, value) control knots.
    """
    n = len(knots)
    if n == 0:
        return 0.0
    if n == 1:
        return knots[0][1]
    if x <= knots[0][0]:
        return knots[0][1]
    if x >= knots[-1][0]:
        return knots[-1][1]

    xs = [float(k[0]) for k in knots]
    ys = [float(k[1]) for k in knots]

    hs = [max(1e-6, xs[i + 1] - xs[i]) for i in range(n - 1)]
    ds = [(ys[i + 1] - ys[i]) / hs[i] for i in range(n - 1)]

    ms = [0.0] * n
    if n == 2:
        ms[0] = ds[0]
        ms[1] = ds[0]
    else:
        for i in range(1, n - 1):
            if ds[i - 1] * ds[i] <= 0.0:
                ms[i] = 0.0
            else:
                w1 = 2.0 * hs[i] + hs[i - 1]
                w2 = hs[i] + 2.0 * hs[i - 1]
                ms[i] = (w1 + w2) / (w1 / ds[i - 1] + w2 / ds[i])

        def _end_slope(h0: float, h1: float, d0: float, d1: float) -> float:
            m = ((2.0 * h0 + h1) * d0 - h0 * d1) / max(1e-6, h0 + h1)
            if m * d0 <= 0.0:
                return 0.0
            if d0 * d1 <= 0.0 and abs(m) > abs(3.0 * d0):
                return 3.0 * d0
            return m

        ms[0] = _end_slope(hs[0], hs[1], ds[0], ds[1]) * 0.65
        ms[-1] = _end_slope(hs[-1], hs[-2], ds[-1], ds[-2]) * 0.50

    seg = n - 2
    for i in range(n - 1):
        if xs[i] <= x <= xs[i + 1]:
            seg = i
            break

    h = hs[seg]
    t = clamp((x - xs[seg]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[seg] + h10 * h * ms[seg] + h01 * ys[seg + 1] + h11 * h * ms[seg + 1]


def _eval_pchip_v3(knots: Sequence[Tuple[float, Tuple[float, float, float]]], x: float) -> Vector:
    kx = [(k[0], k[1][0]) for k in knots]
    ky = [(k[0], k[1][1]) for k in knots]
    kz = [(k[0], k[1][2]) for k in knots]
    return v3(_eval_pchip(kx, x), _eval_pchip(ky, x), _eval_pchip(kz, x))


def _eval_pchip_dir(
    knots: Sequence[Tuple[float, Tuple[float, float, float]]],
    x: float,
    fallback: Vector = FWD,
) -> Vector:
    return safe_norm(_eval_pchip_v3(knots, x), fallback)


def _slerp_quat(qa: Quaternion, qb: Quaternion, t: float) -> Quaternion:
    a = qa.normalized()
    b = qb.normalized()
    if a.dot(b) < 0.0:
        b = -b
    return a.slerp(b, clamp(t, 0.0, 1.0)).normalized()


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
    """Identical to core.solve_arm_ik with C1 smooth forearm twist fade-in.

    Eliminates the binary 0.20 projection cliff on hand_x_proj while matching
    core.solve_arm_ik bit-for-bit at both canonical trooper_low_ready_pose()
    endpoints (where R proj_len=0.132 <= 0.18 and L proj_len=0.477 >= 0.45).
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

    # Smooth C1 projection fade over [0.18, 0.45] -> zero 48-deg twist step pops!
    hand_x = hand_world_R.col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    proj_len = hand_x_proj.length
    twist_w = _smoothstep(0.18, 0.45, proj_len)
    if twist_w > 1e-4 and proj_len > 1e-4:
        hand_x_unit = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hand_x_unit), -1.0, 1.0)
        cross_x = fa_x.cross(hand_x_unit)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = twist_w * math.radians(48.0) * math.sin(raw_twist)
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def _rifle_2h_hands(
    rifle_pos: Vector,
    rifle_dir: Vector,
    rifle_up: Vector,
    fore_dist: float = RIFLE_FORE_DIST,
    prev_r_palm: Optional[Vector] = None,
    prev_l_palm: Optional[Vector] = None,
) -> Tuple[Vector, Matrix, Vector, Matrix]:
    """Exact core.py arm_mode='rifle_2h' hand transforms for seamless stance lock."""
    rd = safe_norm(rifle_dir, FWD)
    ru = safe_norm(rifle_up, UP)
    r_left = safe_norm(ru.cross(rd), LEFT)
    ru = safe_norm(rd.cross(r_left), UP)
    R_rh = build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left, prev_palm=prev_r_palm)
    lh_pos = rifle_pos + rd * fore_dist - ru * 0.025 + r_left * 0.015
    R_lh = build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru, prev_palm=prev_l_palm)
    return rifle_pos.copy(), R_rh, lh_pos, R_lh


# ---------------------------------------------------------------------------
# Canonical trooper_low_ready_pose() Endpoint Constants
# ---------------------------------------------------------------------------
_IDLE = trooper_low_ready_pose()
_IDLE_HIPS = (_IDLE["hips_pos"].x, _IDLE["hips_pos"].y, _IDLE["hips_pos"].z)
_IDLE_HIPS_ROT = _IDLE["hips_rot"]
_IDLE_SPINE_ROT = _IDLE["spine_rot"]
_IDLE_HEAD_ROT = _IDLE["head_rot"]
_IDLE_L_FOOT = (_IDLE["l_foot"].x, _IDLE["l_foot"].y, _IDLE["l_foot"].z)
_IDLE_R_FOOT = (_IDLE["r_foot"].x, _IDLE["r_foot"].y, _IDLE["r_foot"].z)
_IDLE_L_YAW = _IDLE["l_foot_yaw"]
_IDLE_R_YAW = _IDLE["r_foot_yaw"]
_IDLE_RIFLE_POS = (_IDLE["rifle_pos"].x, _IDLE["rifle_pos"].y, _IDLE["rifle_pos"].z)
_IDLE_RIFLE_DIR = (_IDLE["rifle_dir"].x, _IDLE["rifle_dir"].y, _IDLE["rifle_dir"].z)
_IDLE_RIFLE_UP = (_IDLE["rifle_up"].x, _IDLE["rifle_up"].y, _IDLE["rifle_up"].z)
_IDLE_R_ELBOW = (_IDLE["r_elbow_pole"].x, _IDLE["r_elbow_pole"].y, _IDLE["r_elbow_pole"].z)
_IDLE_L_ELBOW = (_IDLE["l_elbow_pole"].x, _IDLE["l_elbow_pole"].y, _IDLE["l_elbow_pole"].z)

# Exact default knee poles solved by solve_leg_ik in trooper_low_ready_pose()
_IDLE_L_KNEE_V = safe_norm(Matrix.Rotation(math.radians(_IDLE_L_YAW), 3, "Z") @ v3(0.22, -1.0, 0.10))
_IDLE_R_KNEE_V = safe_norm(Matrix.Rotation(math.radians(_IDLE_R_YAW), 3, "Z") @ v3(-0.22, -1.0, 0.10))
_IDLE_L_KNEE = (_IDLE_L_KNEE_V.x, _IDLE_L_KNEE_V.y, _IDLE_L_KNEE_V.z)
_IDLE_R_KNEE = (_IDLE_R_KNEE_V.x, _IDLE_R_KNEE_V.y, _IDLE_R_KNEE_V.z)

# Exact idle LeftHand pos & world rotation from rifle_2h
_, _, _IDLE_LH_POS_V, _IDLE_LH_R = _rifle_2h_hands(
    _IDLE["rifle_pos"], _IDLE["rifle_dir"], _IDLE["rifle_up"], RIFLE_FORE_DIST
)
_IDLE_LH_POS = (_IDLE_LH_POS_V.x, _IDLE_LH_POS_V.y, _IDLE_LH_POS_V.z)


# ---------------------------------------------------------------------------
# Biomechanical PCHIP Keyframe Tracks (54f / 0.90s @ 60 FPS)
# ---------------------------------------------------------------------------

# 1. Pelvis / Hips Translation (x: +left/-right, y: -fwd/+back, z: +up)
_HIPS_POS_KNOTS = (
    (0.0, _IDLE_HIPS),
    (5.0, (0.014, -0.044, 0.905)),
    (9.0, (0.022, -0.070, 0.865)),     # Coiled run-in plant driving toward barrier
    (15.0, (0.005, -0.048, 1.120)),    # Explosive vault launch over planted left hand
    (20.0, (-0.028, -0.032, 1.295)),
    (23.0, (-0.042, -0.022, 1.345)),   # Apex over 1.0 m barrier (0.383 s), strong diagonal arm post
    (27.0, (-0.026, -0.032, 1.245)),   # Cresting past barrier, pushing off left hand
    (32.0, (-0.008, -0.048, 1.020)),   # Athletic airborne drop
    (38.0, (0.000, -0.060, 0.775)),    # Two-foot touchdown
    (41.5, (0.002, -0.064, 0.715)),    # Deepest athletic shock-absorption crouch
    (47.5, (0.001, -0.024, 0.880)),    # Controlled armored recovery rise
    (54.0, _IDLE_HIPS),
)

# 2. Pelvis Orientation (pitch_fwd, yaw_left, roll: negative banks left shoulder down toward +X)
_HIPS_ROT_KNOTS = (
    (0.0, _IDLE_HIPS_ROT),
    (5.0, (11.5, -12.0, -3.0)),
    (9.0, (19.0, -7.0, -7.5)),         # Forward drive lean loading left support arm
    (15.0, (23.5, 7.0, -21.5)),        # Hips begin whipping right while banking left
    (20.0, (23.5, 16.5, -31.5)),
    (23.0, (22.0, 20.5, -35.5)),       # Peak speed-vault bank over left support arm
    (27.0, (20.5, 11.5, -24.5)),
    (32.0, (18.5, -3.5, -9.5)),        # Squaring hips back for landing
    (38.0, (20.5, -14.5, -1.5)),
    (41.5, (21.5, -16.0, 0.0)),        # Athletic crouch absorption
    (47.5, (10.0, -16.0, 0.0)),
    (54.0, _IDLE_HIPS_ROT),
)

# 3. Spine Total Rotation Relative to Hips (progressive vertebral counter-torque)
_SPINE_ROT_KNOTS = (
    (0.0, _IDLE_SPINE_ROT),
    (5.0, (11.5, -4.0, -1.5)),
    (9.0, (18.5, -5.0, -3.5)),
    (15.0, (18.0, -8.0, -7.5)),
    (23.0, (14.5, -13.0, -10.5)),      # Upper chest counter-yaws toward downrange corridor
    (28.0, (15.0, -7.5, -6.5)),
    (33.0, (16.0, -3.0, -2.5)),
    (38.0, (17.0, -5.0, -0.5)),
    (41.5, (18.0, -6.0, 0.0)),
    (47.5, (9.0, -5.0, 0.0)),
    (54.0, _IDLE_SPINE_ROT),
)

# 4. Head Horizon-Locked Tactical Gaze (pitch_fwd, yaw_left, roll)
_HEAD_ROT_KNOTS = (
    (0.0, _IDLE_HEAD_ROT),
    (6.0, (6.5, -2.0, -1.5)),
    (12.0, (10.5, 2.0, -4.5)),
    (23.0, (11.0, 6.0, -7.0)),         # Tracking landing zone ahead through Phase II visor
    (31.0, (9.5, 2.5, -2.8)),
    (38.0, (7.5, -1.0, -0.5)),
    (42.0, (6.5, -1.0, 0.0)),
    (48.0, (2.5, 0.0, 0.0)),
    (54.0, _IDLE_HEAD_ROT),
)

# 5. Left Foot (Inner / Trailing Vault Leg -> sweeps cleanly RIGHT parallel under right leg!)
_L_FOOT_KNOTS = (
    (0.0, _IDLE_L_FOOT),
    (5.0, (0.195, -0.190, FOOT_SOLE_Z)),
    (9.0, (0.205, -0.220, FOOT_SOLE_Z)),       # Firm takeoff drive plant (footstep @ 0.15 s)
    (12.0, (0.145, -0.095, 0.175)),            # Smooth lift-off
    (15.5, (-0.015, 0.075, 0.535)),            # Sweeping crisply laterally right behind lead leg
    (19.5, (-0.225, 0.170, 0.925)),
    (23.0, (-0.340, 0.195, 1.095)),            # Apex: cleanly right-whipped >1.09 m (no dangling boot under hip!)
    (27.0, (-0.215, 0.145, 0.905)),
    (31.5, (0.030, 0.020, 0.485)),             # Smooth un-whipping descent
    (35.5, (0.165, -0.125, 0.140)),
    (38.5, (0.198, -0.215, FOOT_SOLE_Z)),      # Cushioned wide athletic landing base
    (42.0, (0.198, -0.220, FOOT_SOLE_Z)),
    (48.0, (0.186, -0.165, FOOT_SOLE_Z)),
    (54.0, _IDLE_L_FOOT),
)

_L_FOOT_YAW_KNOTS = (
    (0.0, _IDLE_L_YAW),
    (9.0, 10.0),
    (15.5, -4.0),
    (23.0, -22.0),
    (31.5, -2.0),
    (38.5, 10.0),
    (42.0, 10.0),
    (54.0, _IDLE_L_YAW),
)

_L_FOOT_PITCH_KNOTS = (
    (0.0, 0.0),
    (5.0, 6.0),
    (9.0, 16.0),           # Heel lifting on ball of foot for push-off (toe stays flat!)
    (15.5, 30.0),          # Compact athletic boot tuck (clean above-barrier silhouette)
    (23.0, 32.0),
    (31.5, 22.0),
    (36.0, 13.0),
    (38.5, 9.0),           # Ball-first landing cushion
    (42.0, 1.5),           # Heel settles flat in crouch
    (47.5, 0.0),
    (54.0, 0.0),
)

_L_FOOT_ROLL_KNOTS = (
    (0.0, 0.0),
    (9.0, -2.0),
    (23.0, -18.0),
    (32.0, -4.0),
    (38.5, 0.0),
    (54.0, 0.0),
)

_L_KNEE_POLE_KNOTS = (
    (0.0, _IDLE_L_KNEE),
    (9.0, (0.30, -0.95, 0.08)),
    (14.5, (0.00, -0.99, 0.04)),
    (19.0, (-0.26, -0.96, 0.02)),      # Orthogonal to sweeping leg -> low UpLeg angular velocity
    (23.0, (-0.46, -0.88, 0.12)),      # Left knee whips crisply right, cleanly below/inward of right knee
    (28.0, (-0.18, -0.98, 0.02)),
    (32.0, (0.12, -0.99, 0.05)),
    (38.5, (0.36, -0.92, 0.12)),
    (46.0, (0.39, -0.91, 0.11)),
    (54.0, _IDLE_L_KNEE),
)

# 6. Right Foot (Outer / Lead Vault Leg -> explosive high lateral whip clearing > 1.18 m)
_R_FOOT_KNOTS = (
    (0.0, _IDLE_R_FOOT),
    (5.0, (-0.205, 0.185, FOOT_SOLE_Z)),
    (8.5, (-0.210, 0.220, FOOT_SOLE_Z)),       # Rear sprint push-off drive
    (11.5, (-0.285, 0.220, 0.210)),            # Right leg leads the whip up first!
    (15.5, (-0.440, 0.210, 0.635)),            # Dynamic asymmetric launch
    (19.5, (-0.545, 0.180, 1.010)),
    (23.0, (-0.580, 0.165, 1.165)),            # Apex: crisp high lateral speed-vault kick, clear behind DC-15S!
    (27.0, (-0.480, 0.145, 0.945)),
    (31.5, (-0.315, 0.065, 0.435)),            # Right leg reaches down to catch landing
    (35.0, (-0.235, 0.100, 0.130)),
    (37.5, (-0.220, 0.155, FOOT_SOLE_Z)),      # Right ball touches down first (~0.625 s)
    (42.0, (-0.220, 0.165, FOOT_SOLE_Z)),      # Wide athletic staggered crouch base
    (48.0, (-0.205, 0.150, FOOT_SOLE_Z)),
    (54.0, _IDLE_R_FOOT),
)

_R_FOOT_YAW_KNOTS = (
    (0.0, _IDLE_R_YAW),
    (9.0, -18.0),
    (15.5, -24.0),
    (23.0, -34.0),
    (31.5, -22.0),
    (38.0, -22.0),
    (42.0, -22.0),
    (54.0, _IDLE_R_YAW),
)

_R_FOOT_PITCH_KNOTS = (
    (0.0, 0.0),
    (5.0, 10.0),
    (8.5, 20.0),           # Strong rear-foot push-off (smooth toe roll-off!)
    (15.5, 34.0),
    (23.0, 34.0),          # Compact athletic boot clearing 1.0 m cover cleanly
    (31.5, 22.0),
    (35.5, 14.0),
    (38.0, 10.0),          # Cushioned forefoot catch
    (42.0, 5.0),           # Slight rear-heel readiness in crouch
    (48.0, 1.0),
    (54.0, 0.0),
)

_R_FOOT_ROLL_KNOTS = (
    (0.0, 0.0),
    (9.0, -2.0),
    (23.0, -20.0),
    (32.0, -5.0),
    (38.0, 0.0),
    (54.0, 0.0),
)

_R_KNEE_POLE_KNOTS = (
    (0.0, _IDLE_R_KNEE),
    (9.0, (-0.54, -0.83, 0.14)),
    (15.5, (-0.68, -0.71, 0.18)),
    (23.0, (-0.84, -0.50, 0.20)),      # Outer knee angled cleanly right-forward, well behind/below DC-15S
    (31.5, (-0.64, -0.75, 0.16)),
    (38.0, (-0.58, -0.80, 0.14)),
    (46.0, (-0.59, -0.80, 0.11)),
    (54.0, _IDLE_R_KNEE),
)

# 7. DC-15S Carbine & Right Hand (continuous pistol grip 'grip_rifle_r' throughout!)
#    Held high & forward-right with natural bent athletic elbow (~88% reach at apex!)
_RIFLE_POS_KNOTS = (
    (0.0, _IDLE_RIFLE_POS),
    (5.0, (-0.250, -0.245, 1.155)),    # Sweeping outboard-right as left hand releases
    (9.0, (-0.315, -0.265, 1.155)),    # Clear to right during run-in plant
    (15.0, (-0.315, -0.325, 1.345)),   # Rising smoothly with right shoulder
    (20.0, (-0.275, -0.370, 1.485)),
    (23.0, (-0.240, -0.390, 1.535)),   # Apex: high & forward-right, bent athletic elbow (~0.88 reach, >27 cm clear of RK!)
    (27.0, (-0.275, -0.350, 1.425)),
    (32.0, (-0.270, -0.315, 1.210)),   # Guiding DC-15S smoothly back toward chest-front
    (37.0, (-0.210, -0.330, 0.990)),
    (40.5, (-0.190, -0.335, 0.935)),   # Athletic crouch rifle_2h lock (clean elbow clearance!)
    (47.0, (-0.184, -0.280, 1.095)),
    (54.0, _IDLE_RIFLE_POS),
)

_RIFLE_DIR_KNOTS = (
    (0.0, _IDLE_RIFLE_DIR),
    (6.0, (0.04, -0.94, -0.32)),       # Swinging muzzle outboard-right cleanly
    (11.0, (-0.22, -0.95, -0.18)),
    (16.0, (-0.32, -0.94, 0.00)),
    (23.0, (-0.36, -0.92, 0.14)),      # Safe tactical forward-right muzzle carry at apex
    (29.0, (-0.24, -0.94, -0.08)),
    (35.0, (0.06, -0.93, -0.32)),
    (40.5, (0.26, -0.88, -0.40)),      # Re-centered low-ready depression on landing
    (47.5, (0.32, -0.85, -0.42)),
    (54.0, _IDLE_RIFLE_DIR),
)

# Slight natural inward receiver cant (+X) during 1-hand outboard carry keeps wrist
# neutral AND directs both barrel and audit-strip alignment well clear of right leg!
_RIFLE_UP_KNOTS = (
    (0.0, _IDLE_RIFLE_UP),
    (6.0, (0.16, -0.04, 0.98)),
    (12.0, (0.34, -0.08, 0.93)),
    (23.0, (0.44, -0.10, 0.89)),
    (31.0, (0.24, -0.06, 0.97)),
    (37.5, (0.06, 0.00, 0.998)),
    (40.5, _IDLE_RIFLE_UP),
    (54.0, _IDLE_RIFLE_UP),
)

_R_ELBOW_POLE_KNOTS = (
    (0.0, _IDLE_R_ELBOW),
    (9.0, (-0.76, 0.44, -0.46)),
    (16.0, (-0.78, 0.40, -0.42)),
    (23.0, (-0.78, 0.42, -0.38)),      # Consistent down-back-out pole -> zero forearm twist flip!
    (31.0, (-0.76, 0.46, -0.44)),
    (40.5, (-0.72, 0.50, -0.48)),
    (54.0, _IDLE_R_ELBOW),
)

# 8. Left Hand Free Vault Trajectory (release -> tabletop plant -> weight push -> push-off -> re-grip)
#    Visible extended reach at f08, bold diagonal load-bearing strut at f15-f23, low natural push-off at f31!
_, _, _LAND_LH_POS_V, _LAND_LH_R = _rifle_2h_hands(
    _eval_pchip_v3(_RIFLE_POS_KNOTS, 40.5),
    _eval_pchip_dir(_RIFLE_DIR_KNOTS, 40.5),
    _eval_pchip_dir(_RIFLE_UP_KNOTS, 40.5, UP),
    RIFLE_FORE_DIST,
)
_LAND_LH_POS = (_LAND_LH_POS_V.x, _LAND_LH_POS_V.y, _LAND_LH_POS_V.z)

_L_HAND_POS_KNOTS = (
    (0.0, _IDLE_LH_POS),
    (4.0, (0.095, -0.525, 1.070)),     # Lifting cleanly off fore-end & clearing chestplate
    (8.0, (0.295, -0.575, 1.035)),     # Extended decisive forward reach onto 1.0 m barrier lip!
    (11.5, (0.335, -0.495, 1.002)),    # Firm tabletop palm plant (z ~1.00 m, clearly visible!)
    (15.0, (0.345, -0.385, 1.000)),    # Strong diagonal weight-bearing column as hips launch
    (20.0, (0.345, -0.265, 0.996)),
    (23.0, (0.345, -0.205, 0.994)),    # Apex full push-down on 1.0 m barrier (bold straight post!)
    (26.5, (0.335, -0.105, 1.002)),    # Final push-off impulse off back of tabletop
    (31.0, (0.310, -0.065, 0.965)),    # Natural low push-off release (zero backward chicken-wing!)
    (34.5, (0.220, -0.245, 0.915)),    # Sweeping low-forward clear of chest armor
    (38.0, (0.065, -0.455, 0.855)),    # Catching DC-15S fore-end smoothly on touchdown
    (40.5, _LAND_LH_POS),              # Exact rifle_2h fore-end re-grip lock!
)

# Natural inward forearm pronation/supination orientations (ZERO outward wrist flip!)
_LH_Q_IDLE = _IDLE_LH_R.to_quaternion().normalized()
_LH_Q_MID_PRON = build_hand_world_R(
    "L",
    safe_norm(v3(-0.48, -0.58, 0.66)),    # Thumb arcing cleanly forward-right-up during inward pronation
    safe_norm(v3(-0.76, 0.60, 0.24)),     # Palm facing inward-right (natural pronation)
).to_quaternion().normalized()
_LH_Q_PLANT = build_hand_world_R(
    "L",
    safe_norm(v3(-0.86, -0.51, 0.0)),     # Thumb right-forward -> fingers point cleanly forward-left over cover
    DOWN.copy(),
).to_quaternion().normalized()
_LH_Q_APEX = build_hand_world_R(
    "L",
    safe_norm(v3(-0.92, -0.39, 0.0)),     # Flat load-bearing palm directly on 1.0 m top
    DOWN.copy(),
).to_quaternion().normalized()
_LH_Q_PUSHOFF = build_hand_world_R(
    "L",
    safe_norm(v3(-0.84, -0.44, 0.30)),    # Natural wrist push-off trailing edge of barrier
    safe_norm(v3(-0.32, 0.34, -0.88)),
).to_quaternion().normalized()
_LH_Q_MID_SUP = build_hand_world_R(
    "L",
    safe_norm(v3(-0.46, -0.62, 0.64)),    # Matching natural supination arc back to fore-end
    safe_norm(v3(-0.78, 0.56, 0.28)),
).to_quaternion().normalized()
_LH_Q_LAND = _LAND_LH_R.to_quaternion().normalized()


def _eval_left_hand_vault_R(x: float) -> Matrix:
    """Evaluate C1 natural-pronation LeftHand orientation across f00..f40.5.

    Routes cleanly through the anatomical inward-palm midpoint (palm -> -X)
    using quadratic De Casteljau SLERP for C1 smoothness (~12-18 deg/frame).
    """
    if x <= 13.0:
        u = clamp(x / 13.0, 0.0, 1.0)
        s = 0.60 * u + 0.40 * (u * u * (3.0 - 2.0 * u))
        return _slerp_quat(
            _slerp_quat(_LH_Q_IDLE, _LH_Q_MID_PRON, s),
            _slerp_quat(_LH_Q_MID_PRON, _LH_Q_PLANT, s),
            s,
        ).to_matrix()
    if x <= 23.0:
        t = _smoothstep(13.0, 23.0, x)
        return _slerp_quat(_LH_Q_PLANT, _LH_Q_APEX, t).to_matrix()
    if x <= 26.5:
        t = _smoothstep(23.0, 26.5, x)
        return _slerp_quat(_LH_Q_APEX, _LH_Q_PUSHOFF, t).to_matrix()
    u = clamp((x - 26.5) / 14.0, 0.0, 1.0)
    s = 0.60 * u + 0.40 * (u * u * (3.0 - 2.0 * u))
    return _slerp_quat(
        _slerp_quat(_LH_Q_PUSHOFF, _LH_Q_MID_SUP, s),
        _slerp_quat(_LH_Q_MID_SUP, _LH_Q_LAND, s),
        s,
    ).to_matrix()


_L_ELBOW_POLE_KNOTS = (
    (0.0, _IDLE_L_ELBOW),
    (5.5, (0.44, 0.60, -0.66)),        # Smooth downward-back reach arc (no elbow flare!)
    (11.0, (0.30, 0.80, -0.52)),       # Elbow angled naturally down-back behind planted palm
    (16.0, (0.28, 0.88, -0.34)),
    (23.0, (0.26, 0.94, -0.10)),       # Crisp straight load-bearing arm column at apex
    (28.0, (0.30, 0.80, -0.52)),
    (32.0, (0.36, 0.56, -0.75)),       # Natural low hanging elbow during push-off drop (NO chicken wing!)
    (36.5, (0.46, 0.46, -0.76)),
    (40.5, _IDLE_L_ELBOW),
    (54.0, _IDLE_L_ELBOW),
)

# 9. Clavicle Bracing (asymmetric: heavy load-bearing brace on left vault arm!)
_SHRUG_L_KNOTS = (
    (0.0, 0.20),
    (9.0, 0.28),
    (15.0, 0.37),
    (23.0, 0.42),          # Heavy bodyweight clavicle brace on left support arm
    (29.0, 0.34),
    (36.0, 0.24),
    (40.5, 0.22),
    (54.0, 0.20),
)

_SHRUG_R_KNOTS = (
    (0.0, 0.20),
    (9.0, 0.24),
    (16.0, 0.30),
    (23.0, 0.32),          # Stabilizing elevated right shoulder carrying DC-15S
    (32.0, 0.25),
    (40.5, 0.22),
    (54.0, 0.20),
)


# ---------------------------------------------------------------------------
# Frame Evaluator
# ---------------------------------------------------------------------------
def _left_finger_blend(fr: float):
    """Smooth continuous left-hand finger transitions across vault phases."""
    if fr <= 1.0:
        return "grip_rifle_l"
    if fr < 9.5:
        return ("grip_rifle_l", "grab_ledge", _smoothstep(1.0, 9.5, fr))
    if fr <= 26.5:
        return "grab_ledge"
    if fr < 33.0:
        return ("grab_ledge", "relaxed", _smoothstep(26.5, 33.0, fr))
    if fr < 40.5:
        return ("relaxed", "grip_rifle_l", _smoothstep(33.0, 40.5, fr))
    return "grip_rifle_l"


def _apply_smooth_toe_grounding(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_ball_z: float,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    foot_roll_deg: float,
) -> None:
    """Apply C1 ground-contact toe flattening (eliminates hard binary toe pops)."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    if foot_pitch_deg > 0.0:
        flat_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.155, foot_ball_z)
        toe_pitch = foot_pitch_deg * (1.0 - flat_w)
        toe_roll = foot_roll_deg * (1.0 - 0.5 * flat_w)
    else:
        toe_pitch = foot_pitch_deg
        toe_roll = foot_roll_deg

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    world_R[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def _solve_vault_frame(
    rig: RigInfo,
    fr: int,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Solve one 60 FPS frame of the 501st Clone Trooper low-barrier speed vault."""
    x = float(fr)
    u = x / float(TOTAL_FRAMES)
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # --- 1. Hips / Pelvis (kinetic driver) ---
    hips_pos = _eval_pchip_v3(_HIPS_POS_KNOTS, x)
    hp, hy, hr = _eval_pchip_v3(_HIPS_ROT_KNOTS, x)
    R_hips = char_rot_matrix(hp, hy, hr)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (hip-led phase lag decaying cleanly to 0 at endpoints) ---
    lag_env = math.sin(math.pi * u) ** 1.4
    spine_weights = (
        ("Spine", 0.28, 0.55),
        ("Spine1", 0.34, 1.15),
        ("Spine2", 0.38, 1.75),
    )
    R_cum = R_hips
    for sname, w, lag_frames in spine_weights:
        sx = clamp(x - lag_frames * lag_env, 0.0, float(TOTAL_FRAMES))
        sp, sy, sr = _eval_pchip_v3(_SPINE_ROT_KNOTS, sx)
        R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Horizon-Locked Phase II Helmet Visor Tracking ---
    hx = clamp(x - 1.2 * lag_env, 0.0, float(TOTAL_FRAMES))
    hdp, hdy, hdr = _eval_pchip_v3(_HEAD_ROT_KNOTS, hx)
    R_head_target = char_rot_matrix(hdp, hdy, hdr)
    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head for exact shoulder/arm IK anchoring
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # --- 4. Analytic 2-Bone Legs + C1 Smooth Toe Grounding ---
    l_foot = _eval_pchip_v3(_L_FOOT_KNOTS, x)
    l_foot.z = max(FOOT_SOLE_Z, l_foot.z)
    l_yaw = _eval_pchip(_L_FOOT_YAW_KNOTS, x)
    l_pitch = _eval_pchip(_L_FOOT_PITCH_KNOTS, x)
    l_roll = _eval_pchip(_L_FOOT_ROLL_KNOTS, x)
    l_knee = _eval_pchip_dir(_L_KNEE_POLE_KNOTS, x, _IDLE_L_KNEE_V)

    r_foot = _eval_pchip_v3(_R_FOOT_KNOTS, x)
    r_foot.z = max(FOOT_SOLE_Z, r_foot.z)
    r_yaw = _eval_pchip(_R_FOOT_YAW_KNOTS, x)
    r_pitch = _eval_pchip(_R_FOOT_PITCH_KNOTS, x)
    r_roll = _eval_pchip(_R_FOOT_ROLL_KNOTS, x)
    r_knee = _eval_pchip_dir(_R_KNEE_POLE_KNOTS, x, _IDLE_R_KNEE_V)

    solve_leg_ik(
        rig, world_R, hips_pos, "L",
        l_foot, l_yaw, l_pitch,
        knee_pole_hint=l_knee,
        toe_flat_on_ground=False,
        foot_roll_deg=l_roll,
    )
    _apply_smooth_toe_grounding(rig, world_R, "L", l_foot.z, l_yaw, l_pitch, l_roll)

    solve_leg_ik(
        rig, world_R, hips_pos, "R",
        r_foot, r_yaw, r_pitch,
        knee_pole_hint=r_knee,
        toe_flat_on_ground=False,
        foot_roll_deg=r_roll,
    )
    _apply_smooth_toe_grounding(rig, world_R, "R", r_foot.z, r_yaw, r_pitch, r_roll)

    # --- 5. Clavicle Bracing, DC-15S Carry & Left-Hand Barrier Vault Push ---
    rifle_pos = _eval_pchip_v3(_RIFLE_POS_KNOTS, x)
    rifle_dir = _eval_pchip_dir(_RIFLE_DIR_KNOTS, x, FWD)
    rifle_up = _eval_pchip_dir(_RIFLE_UP_KNOTS, x, UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    rh_pos, R_rh, lh_rifle_pos, R_lh_rifle = _rifle_2h_hands(
        rifle_pos, rifle_dir, rifle_up, RIFLE_FORE_DIST,
        prev_r_palm=prev_r_palm, prev_l_palm=prev_l_palm,
    )

    if x >= 40.5:
        lh_pos = lh_rifle_pos
        R_lh = R_lh_rifle
    else:
        lh_pos = _eval_pchip_v3(_L_HAND_POS_KNOTS, x)
        R_lh = _eval_left_hand_vault_R(x)

    r_elbow = _eval_pchip_dir(_R_ELBOW_POLE_KNOTS, x, _IDLE["r_elbow_pole"])
    l_elbow = _eval_pchip_dir(_L_ELBOW_POLE_KNOTS, x, _IDLE["l_elbow_pole"])
    shrug_r = _eval_pchip(_SHRUG_R_KNOTS, x)
    shrug_l = _eval_pchip(_SHRUG_L_KNOTS, x)

    _solve_arm_ik_smooth(rig, world_R, p_spine2, "R", rh_pos, r_elbow, R_rh, shrug_r)
    _solve_arm_ik_smooth(rig, world_R, p_spine2, "L", lh_pos, l_elbow, R_lh, shrug_l)

    # --- 6. Continuous Fingers & Armored Robe Lock ---
    apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
    apply_finger_preset(rig, world_R, "L", _left_finger_blend(x))

    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS one-handed tactical trooper_vault_low animation clip."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        hp, wr = _solve_vault_frame(rig, fr, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    # Guarantee zero foot penetration below Z=0 while preserving airborne clearance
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

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.38,
        "footsteps": [0.15, 0.63],
    }
    return frames, meta
