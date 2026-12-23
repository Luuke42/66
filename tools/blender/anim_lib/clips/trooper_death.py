"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_death (trooper)
Cinematic 5-beat heavy armored 501st Phase II Clone Trooper collapse onto the
Temple floor inspired by Star Wars Battlefront II and Tom Clancy's The Division:
  1. Mortal chest impact jolt & backward stagger catch-step (0.00s - 0.20s)
  2. Heavy plastoid knee buckle as legs give out under armor weight (0.20s - 0.45s)
  3. Pelvis & right hip drop heavily onto the Temple stone floor (0.45s - 0.68s)
  4. Broadside supine-angled torso slam (apex 0.82s) with delayed Phase II
     helmet impact (0.88s) and rigid plastoid rebound (0.95s) (0.68s - 1.02s)
  5. Outward limb relaxation & finger loosening with the DC-15S resting cleanly
     horizontal on the open foreground stone floor clear of penetration (1.02s - 1.25s)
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
    ground_clip_feet,
    safe_norm,
    slerp_mat3,
    solve_2bone_ik,
    solve_leg_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_death"
VARIANT = "trooper"

# 75 frames @ 60 FPS = 1.2500s (+10.3% vs baseline 68f / 1.1333s, within +/-15%)
TOTAL_FRAMES = 75
RIFLE_FORE_DIST = 0.270


# ---------------------------------------------------------------------------
# C1 Fritsch-Carlson Monotone Cubic Hermite (PCHIP) & Geodesic S^3 Splines
# ---------------------------------------------------------------------------
def _pchip_tangents(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute Fritsch-Carlson monotone cubic Hermite slopes (zero overshoot)."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    if n == 2:
        s = (ys[1] - ys[0]) / max(1e-6, xs[1] - xs[0])
        return [0.0, 0.0] if abs(s) < 1e-9 else [s, s]

    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(1e-6, h[i]) for i in range(n - 1)]

    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0

    # Zero-velocity boundary tangents for clean blend-in and settled stillness
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip(keys: Sequence[Tuple[float, float]], x: float) -> float:
    """Evaluate C1 monotone cubic Hermite spline for scalar keyframes."""
    if x <= keys[0][0]:
        return keys[0][1]
    if x >= keys[-1][0]:
        return keys[-1][1]

    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_tangents(xs, ys)

    idx = 0
    for i in range(len(xs) - 1):
        if xs[i] <= x <= xs[i + 1]:
            idx = i
            break

    h = max(1e-6, xs[idx + 1] - xs[idx])
    t = clamp((x - xs[idx]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_v3(keys: Sequence[Tuple[float, Vector]], x: float) -> Vector:
    """Evaluate component-wise PCHIP spline for 3D position/vector tracks."""
    kx = [(f, v.x) for f, v in keys]
    ky = [(f, v.y) for f, v in keys]
    kz = [(f, v.z) for f, v in keys]
    return v3(_eval_pchip(kx, x), _eval_pchip(ky, x), _eval_pchip(kz, x))


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], x: float
) -> Tuple[float, float, float]:
    """Evaluate component-wise PCHIP spline for 3-tuple Euler angle tracks."""
    k0 = [(f, v[0]) for f, v in keys]
    k1 = [(f, v[1]) for f, v in keys]
    k2 = [(f, v[2]) for f, v in keys]
    return (_eval_pchip(k0, x), _eval_pchip(k1, x), _eval_pchip(k2, x))


def _smooth_param(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_dir_track(keys: Sequence[Tuple[float, Vector]], x: float) -> Vector:
    """Evaluate C1 smooth unit direction vector via PCHIP followed by normalization."""
    return safe_norm(_eval_pchip_v3([(f, safe_norm(v)) for f, v in keys], x))


def _eval_quat_track(keys: Sequence[Tuple[float, Matrix]], x: float) -> Matrix:
    """Evaluate C1-smooth geodesic SQUAD quaternion spline on S^3 (zero gimbal lock)."""
    if x <= keys[0][0]:
        return keys[0][1].copy()
    if x >= keys[-1][0]:
        return keys[-1][1].copy()

    fs = [k[0] for k in keys]
    qs: List[Quaternion] = []
    for _, mat in keys:
        q = mat.to_quaternion().normalized()
        if qs and q.dot(qs[-1]) < 0.0:
            q = -q
        qs.append(q)

    idx = 0
    for i in range(len(fs) - 1):
        if fs[i] <= x <= fs[i + 1]:
            idx = i
            break

    h = max(1e-6, fs[idx + 1] - fs[idx])
    u = clamp((x - fs[idx]) / h, 0.0, 1.0)

    q_m1 = qs[max(0, idx - 1)]
    q0 = qs[idx]
    q1 = qs[idx + 1]
    q_p2 = qs[min(len(qs) - 1, idx + 2)]

    if idx == 0 or idx == len(fs) - 2:
        return q0.slerp(q1, _smooth_param(u)).to_matrix()

    def _q_tangent(qa: Quaternion, qb: Quaternion, qc: Quaternion) -> Quaternion:
        qb_inv = qb.conjugated()
        d_prev = (qb_inv @ qa).normalized()
        d_next = (qb_inv @ qc).normalized()
        if d_prev.w < 0.0:
            d_prev = -d_prev
        if d_next.w < 0.0:
            d_next = -d_next
        ax_p, ang_p = d_prev.to_axis_angle()
        ax_n, ang_n = d_next.to_axis_angle()
        v_avg = -0.125 * (ax_p * ang_p + ax_n * ang_n)
        mag = v_avg.length
        if mag < 1e-6:
            return qb.copy()
        exp_q = Quaternion(v_avg / mag, mag * 2.0)
        return (qb @ exp_q).normalized()

    s0 = _q_tangent(q_m1, q0, q1)
    s1 = _q_tangent(q0, q1, q_p2)
    q_ab = q0.slerp(q1, u)
    q_cd = s0.slerp(s1, u)
    return q_ab.slerp(q_cd, 2.0 * u * (1.0 - u)).normalized().to_matrix()


def _lag_time(fr: float, lag_frames: float, total: int) -> float:
    """Apply smooth kinetic lag that vanishes cleanly at frame 0 (exact low-ready start)."""
    ramp = _smooth_param(fr / 6.0)
    return clamp(fr - lag_frames * ramp, 0.0, float(total))


def _solve_arm_ik_smooth(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.22,
) -> None:
    """Clavicle follow-through + 2-bone analytic arm IK with C1-faded forearm twist.

    Matches core.solve_arm_ik exactly when hand_x_proj >= 0.42, while smoothly fading
    pronation/supination twist down to zero when forearm approaches collinearity with
    the hand thumb axis so no discontinuous forearm step snap can ever occur.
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
    if proj_len > 0.12:
        fade = _smooth_param((proj_len - 0.12) / 0.24)
        hand_x_unit = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hand_x_unit), -1.0, 1.0)
        cross_x = fa_x.cross(hand_x_unit)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = math.radians(48.0) * math.sin(raw_twist) * fade
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = trooper_low_ready_pose()

    # Exact Frame-0 rifle geometry from trooper_low_ready_pose()
    r0_pos = ready["rifle_pos"].copy()
    r0_dir = safe_norm(ready["rifle_dir"])
    r0_up = safe_norm(ready["rifle_up"])

    # -----------------------------------------------------------------------
    # 1. Hips Position Track (Hip-led heavy armored collapse)
    #    Beat 1 (f00-f12): Chest impact jolt & backward stagger catch-step
    #    Beat 2 (f12-f27): Heavy plastoid left-knee buckle onto stone floor
    #    Beat 3 (f27-f41): Pelvis & right-hip drop heavily onto stone floor
    #    Beat 4 (f41-f57): Broadside supine torso slam (f49) + impact bounce
    #    Beat 5 (f57-f75): Armored exhalation & outward floor settlement
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0,  ready["hips_pos"].copy()),           # (0.00, 0.00, 0.960) low-ready start
        (6.0,  v3( 0.015, 0.055, 0.935)),           # Mortal sternum blast jolt onset
        (12.0, v3( 0.035, 0.115, 0.895)),           # Stagger recoil catch-step peak
        (20.0, v3( 0.045, 0.130, 0.705)),           # Legs buckling under plastoid bulk
        (27.0, v3( 0.055, 0.125, 0.495)),           # Left knee hits Temple stone floor
        (35.0, v3( 0.080, 0.120, 0.285)),           # Right leg fails; dropping onto right hip
        (41.0, v3( 0.100, 0.118, 0.195)),           # Heavy right-hip stone impact
        (49.0, v3( 0.112, 0.116, 0.166)),           # Broadside supine torso slam (apex 0.82s)
        (54.0, v3( 0.114, 0.116, 0.173)),           # Subtle heavy armored impact rebound
        (63.0, v3( 0.118, 0.117, 0.163)),           # Pelvis settles heavily into stone
        (75.0, v3( 0.122, 0.119, 0.156)),           # Final exhalation micro-settle
    ]

    # -----------------------------------------------------------------------
    # 2. Hips Orientation Track (Geodesic S^3 SQUAD spline -> zero gimbal lock)
    #    Sweeps smoothly from low-ready (2, -16, 0) into broadside 3/4 supine
    #    (-80, +89, +24): Head on screen-left, boots on screen-right, 501st blue
    #    chestplate & Phase II helmet angled wide open toward camera & sky!
    # -----------------------------------------------------------------------
    hips_rot_keys = [
        (0.0,  char_rot_matrix(  2.0, -16.0,   0.0)),  # Exact trooper_low_ready_pose()
        (12.0, char_rot_matrix(-12.0,   8.0,   6.0)),  # Left-chest hit knocks torso back & CCW
        (20.0, char_rot_matrix(  6.0,  26.0,  10.0)),  # Pitching forward over wound as knee yields
        (27.0, char_rot_matrix( 14.0,  42.0,  14.0)),  # Armored half-kneel leaning onto right side
        (35.0, char_rot_matrix( -6.0,  60.0,  28.0)),  # Tipping over right hip toward stone floor
        (41.0, char_rot_matrix(-28.0,  73.0,  34.0)),  # Right hip grounded; torso poised mid-topple
        (49.0, char_rot_matrix(-76.0,  86.0,  28.0)),  # Broadside supine-angled torso slam!
        (56.0, char_rot_matrix(-78.0,  88.0,  26.0)),  # Backplate compression settle
        (65.0, char_rot_matrix(-80.0,  89.0,  24.0)),  # Pelvis opens slightly as limbs relax
        (75.0, char_rot_matrix(-81.0,  90.0,  23.0)),  # Final relaxed armored stillness
    ]

    # -----------------------------------------------------------------------
    # 3. Spine Counter-Torque Track (Progressive vertebral lag across Spine/1/2)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0,  ready["spine_rot"]),                 # (  4.0,  -4.0,  0.0)
        (11.0, (-18.0,  14.0,   5.0)),              # Sharp sternum arch & counter-twist
        (20.0, ( 10.0,  10.0,   4.0)),              # Folding inward over mortal chest hit
        (27.0, ( 22.0,   6.0,   6.0)),              # Heavy forward armored slump on knee
        (35.0, ( 14.0,   4.0,  -2.0)),              # Spine counter-curling during hip drop
        (42.0, ( 10.0,   4.0,   0.0)),              # Upper back trailing off stone before slam
        (49.0, ( -4.0,   2.0,   5.0)),              # Backplate slams flat onto stone floor
        (56.0, ( -2.5,   1.0,   4.0)),              # Subtle armored ribcage rebound
        (65.0, ( -6.0,   0.0,   3.0)),              # Spine relaxes flat onto stone
        (75.0, ( -8.5,  -1.0,   2.0)),              # Final heavy exhalation subsidence
    ]

    # -----------------------------------------------------------------------
    # 4. Head Track (Spine2-relative with 4.2f lag -> crisp delayed Phase II
    #    helmet impact at f53 and rigid plastoid rebound peak at f58!)
    #    Frame 0 relative angle (-6.0, 20.0, 0.0) matches world-locked (0,0,0)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0,  ( -6.0,  20.0,   0.0)),              # Exact match to ready world-locked gaze
        (10.0, (-14.0,   6.0,   4.0)),              # Impact whiplash (helmet clears gorget)
        (20.0, (  8.0,   4.0,   3.0)),              # Heavy Phase II helmet pitches forward
        (28.0, ( 16.0,   0.0,   4.0)),              # Bowed helmet during knee buckle
        (38.0, ( 16.0,  -6.0,  -4.0)),              # Chin tucked trailing against hip drop
        (45.0, ( 22.0,  -8.0,  -2.0)),              # Torso slamming: helmet trails ~11cm off stone
        (49.5, (-12.0, -14.0,   6.0)),              # Phase II helmet slaps stone (~f53-f54 w/ lag!)
        (54.0, (  4.0, -19.0,   3.0)),              # Rigid plastoid rebound (~f58 w/ lag, ~4.5cm lift!)
        (61.0, (-10.5, -26.0,  10.0)),              # Re-lands heavily on stone (~f65 w/ lag)
        (75.0, (-11.5, -33.0,  14.0)),              # Final slow head roll toward camera
    ]

    # -----------------------------------------------------------------------
    # 5. Leg & Foot Tracks (Un-crossed Sequential Knee Buckling -> Long Low
    #    Outward-Relaxed Supine Legs Grounded at min_toe_z = 0.019m!)
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0,  ready["l_foot"].copy()),             # (+0.18, -0.14, 0.019)
        (6.0,  v3( 0.25,  0.06, 0.068)),            # Backward stagger step lift
        (12.0, v3( 0.32,  0.25, FOOT_SOLE_Z)),      # Stagger catch-step plant! (0.20s)
        (20.0, v3( 0.36,  0.31, FOOT_SOLE_Z)),      # Heel lifting as left knee drops
        (27.0, v3( 0.40,  0.35, FOOT_SOLE_Z)),      # Left knee grounded; toes anchored at 0.019m
        (36.0, v3( 0.52,  0.35, 0.020)),            # Sliding smoothly as pelvis drops right
        (45.0, v3( 0.69,  0.35, 0.020)),            # Uncoiling along floor toward screen-right
        (54.0, v3( 0.80,  0.36, 0.020)),            # Supine impact leg landing (knee bent)
        (64.0, v3( 0.89,  0.40, 0.020)),            # Knee relaxing lower & wider outward
        (75.0, v3( 0.94,  0.43, 0.020)),            # Final limp outward left boot rest
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0), (12.0, 36.0), (20.0, 46.0), (27.0, 56.0),
        (36.0, 74.0), (49.0, 86.0), (63.0, 94.0), (75.0, 102.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0), (6.0, 14.0), (12.0, 0.0), (20.0, 38.0),
        (27.0, 64.0), (36.0, 42.0), (49.0, 18.0), (63.0, 9.0), (75.0, 6.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0), (27.0, 4.0), (36.0, 18.0), (49.0, 30.0), (63.0, 42.0), (75.0, 50.0),
    ]
    # Exact Frame-0 knee poles matching trooper_low_ready_pose() default leg IK
    l_kpole_0 = safe_norm(Matrix.Rotation(math.radians(ready["l_foot_yaw"]), 3, "Z") @ v3(0.22, -1.0, 0.10))
    r_kpole_0 = safe_norm(Matrix.Rotation(math.radians(ready["r_foot_yaw"]), 3, "Z") @ v3(-0.22, -1.0, 0.10))

    l_knee_pole_keys = [
        (0.0,  l_kpole_0),
        (12.0, v3( 0.52, -0.84,  0.06)),
        (20.0, v3( 0.62, -0.74, -0.24)),            # Guides left knee straight down to stone first
        (27.0, v3( 0.64, -0.66, -0.40)),            # Left kneepad grounded solidly at f27
        (36.0, v3( 0.45, -0.78,  0.42)),            # Transitions cleanly as torso opens supine
        (49.0, v3( 0.16, -0.58,  0.80)),            # Bent knee right after torso slam
        (63.0, v3( 0.08, -0.78,  0.62)),            # Flopping outward & lower as tension leaves
        (75.0, v3( 0.06, -0.88,  0.47)),            # Low relaxed supine left knee (~0.23m)
    ]

    r_foot_keys = [
        (0.0,  ready["r_foot"].copy()),             # (-0.20, +0.14, 0.019)
        (12.0, v3(-0.18,  0.10, FOOT_SOLE_Z)),      # Pivoting anchor while left foot staggers
        (19.0, v3( 0.02, -0.08, 0.056)),            # Desperate stumble step forward-right
        (25.0, v3( 0.18, -0.22, FOOT_SOLE_Z)),      # Stumble catch-foot plant! (0.42s)
        (35.0, v3( 0.36, -0.16, FOOT_SOLE_Z)),      # Boot sliding out as right hip drops
        (45.0, v3( 0.66, -0.04, FOOT_SOLE_Z)),      # Right leg uncoiling across stone floor
        (54.0, v3( 0.82,  0.04, FOOT_SOLE_Z)),      # Supine landing boot (0.019m!)
        (64.0, v3( 0.92,  0.09, FOOT_SOLE_Z)),      # Extending long & low clear of DC-15S muzzle
        (75.0, v3( 0.98,  0.12, FOOT_SOLE_Z)),      # Final long relaxed foreground leg settle
    ]
    r_foot_yaw_keys = [
        (0.0, -24.0), (12.0, -10.0), (25.0, 32.0), (35.0, 56.0),
        (49.0, 76.0), (63.0, 84.0), (75.0, 90.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0), (12.0, 4.0), (19.0, 14.0), (25.0, 4.0),
        (35.0, 14.0), (49.0, 12.0), (63.0, 7.0), (75.0, 5.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0), (25.0, 2.0), (35.0, 16.0), (49.0, 26.0), (63.0, 36.0), (75.0, 44.0),
    ]
    r_knee_pole_keys = [
        (0.0,  r_kpole_0),
        (12.0, v3(-0.18, -0.98,  0.10)),
        (25.0, v3( 0.45, -0.86,  0.24)),            # Upright right knee in half-kneel
        (35.0, v3( 0.44, -0.82,  0.36)),            # Collapsing smoothly outward above stone
        (49.0, v3( 0.14, -0.76,  0.63)),            # Knee slightly bent on torso slam
        (63.0, v3( 0.06, -0.88,  0.46)),            # Relaxing flatter toward stone
        (75.0, v3( 0.04, -0.94,  0.32)),            # Long low relaxed foreground leg (~0.16m knee)
    ]

    # -----------------------------------------------------------------------
    # 6. DC-15S Carbine & Arms Track (Unbroken Monotonic Arc -> Clean Horizontal
    #    Foreground Stone Floor Rest, Unclamped Reach <0.53m, ZERO Clipping!)
    #    - Beat 1 (f11): Recoil stays across mid-chest WELL BELOW Phase II visor
    #      with unclamped two-handed grip (LReach ~0.46m, RReach ~0.36m).
    #    - Beats 2-3 (f20-f41): Crisp 0.270m two-handed carry clear of thighs &
    #      chestplate, zero arm hyperextension or elbow crowding.
    #    - Beats 4-5 (f49-f75): Right arm relaxes outward onto open foreground
    #      floor (RReach ~0.33m, elbow cleanly forward of helmet); Left arm drapes
    #      with soft unclamped bend (LReach ~0.51m) cleanly ABOVE chestplate to
    #      loosen along the foregrip while DC-15S rests dead-level horizontal on
    #      the foreground stone floor >20cm clear of thighs & >4cm clear of Z=0!
    # -----------------------------------------------------------------------
    rifle_pos_keys = [
        (0.0,  r0_pos.copy()),                      # (-0.18, -0.24, 1.180) exact low-ready
        (11.0, v3(-0.20, -0.14, 1.045)),            # Mid-chest recoil jolt CLEAR below Phase II visor
        (20.0, v3(-0.18, -0.20, 0.855)),            # Heavy drop clear of chestplate (unclamped L!)
        (27.0, v3(-0.18, -0.25, 0.595)),            # Low carry clear ahead of kneeling thighs
        (35.0, v3(-0.24, -0.30, 0.355)),            # Lowering cleanly toward foreground stone
        (42.0, v3(-0.30, -0.32, 0.205)),            # Approaching foreground stone during topple
        (50.0, v3(-0.33, -0.32, 0.116)),            # DC-15S lands horizontally on foreground floor!
        (55.0, v3(-0.335, -0.33, 0.121)),           # Tiny damped rifle impact settle bounce
        (64.0, v3(-0.34, -0.345, 0.109)),           # Right arm relaxing outward clear of floor
        (75.0, v3(-0.345, -0.36, 0.106)),           # Final outward-relaxed horizontal carbine rest
    ]
    rifle_dir_keys = [
        (0.0,  r0_dir.copy()),                      # (+0.34, -0.84, -0.42) low-ready
        (11.0, safe_norm(v3( 0.78, -0.60,  0.16))), # Clean cross-chest recoil (visor 100% open!)
        (20.0, safe_norm(v3( 0.80, -0.56, -0.22))), # Dipping forward-right as knees yield
        (27.0, safe_norm(v3( 0.86, -0.44, -0.26))), # Pointed clear past kneeling thighs
        (35.0, safe_norm(v3( 0.92, -0.32, -0.19))), # Sweeping smoothly along foreground line
        (42.0, safe_norm(v3( 0.96, -0.14, -0.12))), # Leveling cleanly toward Temple stone
        (50.0, safe_norm(v3( 0.935,  0.35,  0.012))),# Horizontal foreground impact (unclamped L!)
        (64.0, safe_norm(v3( 0.922,  0.39,  0.004))),# Horizontal rest clear ahead of right thigh
        (75.0, safe_norm(v3( 0.910,  0.41,  0.002))),# Dead-level horizontal clear of floor & legs
    ]
    rifle_up_keys = [
        (0.0,  r0_up.copy()),                       # (0, 0, 1)
        (12.0, safe_norm(v3( 0.12,  0.08,  0.989))),
        (27.0, safe_norm(v3( 0.16, -0.06,  0.985))),
        (41.0, safe_norm(v3( 0.08, -0.14,  0.987))),
        (52.0, safe_norm(v3( 0.04, -0.12,  0.992))),
        (75.0, safe_norm(v3( 0.02, -0.10,  0.995))),
    ]
    fore_dist_keys = [
        (0.0,  RIFLE_FORE_DIST),
        (42.0, RIFLE_FORE_DIST),
        (54.0, 0.278),
        (65.0, 0.290),
        (75.0, 0.298),                              # Left hand relaxes smoothly forward along shroud
    ]

    # Smooth low-gravity outer-arc elbow poles:
    #   - Right elbow drops naturally with gravity onto foreground stone (zero floating elbow!)
    #   - Left elbow lifts cleanly OVER chestplate/abdomen with unclamped soft bend (zero chest clip!)
    r_elbow_pole_keys = [
        (0.0,  ready["r_elbow_pole"].copy()),       # (-0.72, 0.50, -0.48)
        (12.0, v3(-0.78,  0.48, -0.40)),            # Braced clear of right ribs
        (27.0, v3(-0.84,  0.36, -0.40)),            # Clear outer kneel pole
        (36.0, v3(-0.88, -0.28, -0.38)),            # Drops naturally low with gravity during hip drop
        (45.0, v3(-0.82, -0.56, -0.10)),            # Settles smoothly onto stone floor (no sky pop!)
        (54.0, v3(-0.72, -0.69,  0.04)),            # Grounded outward foreground right elbow
        (64.0, v3(-0.68, -0.73,  0.05)),            # Relaxed floor-rest right elbow forward of helmet
        (75.0, v3(-0.66, -0.75,  0.04)),            # Final limp foreground right elbow
    ]
    l_elbow_pole_keys = [
        (0.0,  ready["l_elbow_pole"].copy()),       # (+0.50, 0.40, -0.76)
        (12.0, v3( 0.72,  0.34, -0.60)),            # Clear of chestplate
        (22.0, v3( 0.86,  0.36, -0.36)),            # Sweeping wide around outside (+X)
        (30.0, v3( 0.92,  0.38,  0.08)),            # Crosses Z=0 far outside (+X), zero flip!
        (39.0, v3( 0.68,  0.18,  0.71)),            # Smoothly rises clear over chestplate
        (49.0, v3( 0.26, -0.10,  0.96)),            # Left elbow arcs HIGH & CLEAR above chestplate!
        (63.0, v3( 0.20, -0.18,  0.96)),            # Relaxed draped elbow clear of armor
        (75.0, v3( 0.16, -0.22,  0.96)),            # Final relaxed forearm drape clear of belt
    ]

    # Clavicle follow-through & gradual finger relaxation
    shrug_keys = [
        (0.0, ready["shrug"]),                      # 0.20
        (11.0, 0.36),                               # Tense shoulder hunch on mortal chest hit
        (27.0, 0.24),
        (41.0, 0.20),
        (52.0, 0.14),
        (65.0, 0.08),
        (75.0, 0.05),                               # Limp clavicle release
    ]
    finger_relax_keys = [
        (0.0, 0.0),
        (34.0, 0.0),
        (48.0, 0.22),
        (60.0, 0.58),
        (75.0, 0.90),                               # Fingers loosen into relaxed stillness
    ]

    # -----------------------------------------------------------------------
    # Frame Evaluation Loop (60 FPS, frames 0..TOTAL_FRAMES)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr_i in range(TOTAL_FRAMES + 1):
        fr = float(fr_i)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # 1. Hips (Leads heavy armored kinetic chain)
        hips_pos = _eval_pchip_v3(hips_pos_keys, fr)
        R_hips_delta = _eval_quat_track(hips_rot_keys, fr)
        world_R["Hips"] = R_hips_delta @ rig.rest_R["Hips"]

        # 2. Spine chain with progressive vertebral lag & counter-torque
        spine_chain = (("Spine", 0.28, 0.8), ("Spine1", 0.34, 1.8), ("Spine2", 0.38, 2.9))
        R_cum = R_hips_delta.copy()
        for sname, w, lag_f in spine_chain:
            t_s = _lag_time(fr, lag_f, TOTAL_FRAMES)
            sp, sy, sr = _eval_pchip_tup3(spine_rot_keys, t_s)
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Neck & Phase II Helmet with delayed inertial lag (impact f53 -> rebound f58)
        if fr_i == 0:
            R_head_target = char_rot_matrix(*ready["head_rot"])
            q_sp2 = R_cum.to_quaternion()
            q_hd = R_head_target.to_quaternion()
            if q_sp2.dot(q_hd) < 0.0:
                q_hd = -q_hd
            world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
            world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        else:
            t_nk = _lag_time(fr, 3.2, TOTAL_FRAMES)
            t_hd = _lag_time(fr, 4.2, TOTAL_FRAMES)
            n_p, n_y, n_r = _eval_pchip_tup3(head_rot_keys, t_nk)
            h_p, h_y, h_r = _eval_pchip_tup3(head_rot_keys, t_hd)
            R_neck_delta = R_cum @ char_rot_matrix(n_p * 0.42, n_y * 0.42, n_r * 0.42)
            R_head_delta = R_cum @ char_rot_matrix(h_p, h_y, h_r)
            world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
            world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 for shoulder & arm IK anchors
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Legs (Sequential un-crossed knee buckle & grounded low supine relaxation)
        l_ft = _eval_pchip_v3(l_foot_keys, fr)
        r_ft = _eval_pchip_v3(r_foot_keys, fr)
        l_fyaw = _eval_pchip(l_foot_yaw_keys, fr)
        r_fyaw = _eval_pchip(r_foot_yaw_keys, fr)
        l_fpit = _eval_pchip(l_foot_pitch_keys, fr)
        r_fpit = _eval_pchip(r_foot_pitch_keys, fr)
        l_frol = _eval_pchip(l_foot_roll_keys, fr)
        r_frol = _eval_pchip(r_foot_roll_keys, fr)
        l_kpole = _eval_dir_track(l_knee_pole_keys, fr)
        r_kpole = _eval_dir_track(r_knee_pole_keys, fr)

        solve_leg_ik(
            rig, world_R, hips_pos, "L", l_ft, l_fyaw, l_fpit,
            knee_pole_hint=l_kpole, toe_flat_on_ground=True, foot_roll_deg=l_frol,
        )
        solve_leg_ik(
            rig, world_R, hips_pos, "R", r_ft, r_fyaw, r_fpit,
            knee_pole_hint=r_kpole, toe_flat_on_ground=True, foot_roll_deg=r_frol,
        )

        # Smoothly release toe-flat lock as plastoid boots roll outward onto stone floor
        toe_relax_w = _smooth_param((fr - 32.0) / 18.0)
        if toe_relax_w > 1e-4:
            for toe_n, end_n, fyaw, fpit, frol in (
                ("LeftToeBase", "LeftToe_End", l_fyaw, l_fpit, l_frol),
                ("RightToeBase", "RightToe_End", r_fyaw, r_fpit, r_frol),
            ):
                R_ft_d = (
                    Matrix.Rotation(math.radians(fyaw), 3, "Z")
                    @ Matrix.Rotation(math.radians(-frol), 3, "Y")
                    @ Matrix.Rotation(math.radians(fpit), 3, "X")
                )
                R_toe_free = R_ft_d @ rig.rest_R[toe_n]
                world_R[toe_n] = slerp_mat3(world_R[toe_n], R_toe_free, toe_relax_w)
                world_R[end_n] = world_R[toe_n] @ rig.local_rest_R[end_n]

        # 5. Arms & DC-15S Carbine (Zero wrist flips, clean foreground horizontal rest)
        shrug = _eval_pchip(shrug_keys, fr)
        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        t_arm = _lag_time(fr, 1.4, TOTAL_FRAMES) if fr_i > 0 else 0.0
        rp = _eval_pchip_v3(rifle_pos_keys, t_arm)
        rd = _eval_dir_track(rifle_dir_keys, t_arm)
        ru_raw = _eval_dir_track(rifle_up_keys, t_arm)
        r_left = safe_norm(ru_raw.cross(rd), LEFT)
        ru = safe_norm(rd.cross(r_left), UP)
        fore_dist = _eval_pchip(fore_dist_keys, t_arm)

        # Smoothly zero vertical/lateral foregrip offset as carbine levels onto floor
        # so RightHand -> LeftHand vector is dead-horizontal clear of floor penetration
        level_w = _smooth_param((fr - 40.0) / 14.0)
        off_scale = 1.0 - level_w
        lh_pos = rp + rd * fore_dist - ru * (0.025 * off_scale) + r_left * (0.015 * off_scale)

        R_rh = build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left, prev_palm=prev_r_palm)
        R_lh = build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru, prev_palm=prev_l_palm)

        r_ep = ready["r_elbow_pole"].copy() if fr_i == 0 else _eval_dir_track(r_elbow_pole_keys, t_arm)
        l_ep = ready["l_elbow_pole"].copy() if fr_i == 0 else _eval_dir_track(l_elbow_pole_keys, t_arm)

        _solve_arm_ik_smooth(rig, world_R, p_spine2, "R", rp, r_ep, R_rh, shrug)
        _solve_arm_ik_smooth(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, shrug)

        # 6. Fingers (Gradual loosening from tactical rifle grip into relaxed stillness)
        f_rel = clamp(_eval_pchip(finger_relax_keys, fr), 0.0, 1.0)
        apply_finger_preset(
            rig, world_R, "R", ("grip_rifle_r", "relaxed", f_rel) if f_rel > 1e-4 else "grip_rifle_r"
        )
        apply_finger_preset(
            rig, world_R, "L", ("grip_rifle_l", "relaxed", f_rel) if f_rel > 1e-4 else "grip_rifle_l"
        )

        # enable_robe=False: lock robe bones cleanly to Hips rest
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Final grounding guarantee (exact floor contact, zero buried joints)
    ground_clip_feet(rig, frames, mode="body_floor")

    _meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(49 / FPS, 2),                      # 0.82s broadside supine torso slam
        "footsteps": [round(12 / FPS, 2), round(25 / FPS, 2)],  # 0.20s stagger + 0.42s stumble plant
    }
    return frames, _meta
