"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_death (jedi)
Cinematic multi-beat mortal collapse:
  1. Mortal chest impact & backward stagger catch-step (0.00s - 0.23s)
  2. Strength breaks & right knee buckles onto Temple floor first (0.23s - 0.55s)
  3. Left knee collapses sequentially; off-hand braces floor then gives way (0.55s - 0.85s)
  4. Torso rolls off left hip onto 3/4 supine-back; head trails behind;
     saber hand relaxes outward onto Temple floor with clean horizontal blade (0.85s - 1.13s)
  5. Final heavy exhalation, finger loosening, and gravity-draped robes (1.13s - 1.30s)
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Quaternion, Vector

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
    safe_norm,
    simulate_robe_bones,
    slerp_dir,
    slerp_mat3,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_death"
VARIANT = "jedi"

TOTAL_FRAMES = 78  # 1.30s at 60 FPS (+8.3% vs baseline 1.20s, within +/-15%)


# ---------------------------------------------------------------------------
# C1 Monotone Cubic Hermite (PCHIP) & Geodesic Orientation Spline Helpers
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

    # Zero-velocity boundary tangents for clean clip start and settled rest end
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip(keys: Sequence[Tuple[float, float]], x: float) -> float:
    """Evaluate monotone C1 cubic Hermite spline for scalar keyframes."""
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
    """Evaluate component-wise PCHIP spline for 3D position/direction keys."""
    kx = [(f, v.x) for f, v in keys]
    ky = [(f, v.y) for f, v in keys]
    kz = [(f, v.z) for f, v in keys]
    return v3(_eval_pchip(kx, x), _eval_pchip(ky, x), _eval_pchip(kz, x))


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], x: float
) -> Tuple[float, float, float]:
    """Evaluate component-wise PCHIP spline for 3-tuple Euler angle keys."""
    k0 = [(f, v[0]) for f, v in keys]
    k1 = [(f, v[1]) for f, v in keys]
    k2 = [(f, v[2]) for f, v in keys]
    return (_eval_pchip(k0, x), _eval_pchip(k1, x), _eval_pchip(k2, x))


def _smooth_param(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_quat_track(keys: Sequence[Tuple[float, Matrix]], x: float) -> Matrix:
    """Evaluate C1-smooth geodesic quaternion spline on S^3 (zero gimbal lock)."""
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


def _eval_dir_track(keys: Sequence[Tuple[float, Vector]], x: float) -> Vector:
    """Evaluate C1 smooth unit direction vector using PCHIP followed by normalization."""
    return safe_norm(_eval_pchip_v3([(f, safe_norm(v)) for f, v in keys], x))


def _lag_time(fr: float, lag_frames: float, total: int) -> float:
    """Apply smooth kinetic lag that vanishes cleanly at frame 0 (exact ready pose)."""
    ramp = _smooth_param(fr / 6.0)
    return clamp(fr - lag_frames * ramp, 0.0, float(total))


def _drape_robe_for_collapse(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Blend simulated robe cloth into gravity-draped, floor-clamped thigh/floor drape.

    Retains dynamic leg-clearance cloth physics while upright and kneeling (with extra
    front-skirt clearance during chest recoil), then smoothly transitions into grounded
    gravity-draping across the thighs and floor with wool-inertia angular damping.
    """
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, air_updraft=0.0, wind_back=0.0)

    skirt_len = 0.78
    max_local_step_rad = math.radians(10.5)
    prev_local_q: Dict[str, Quaternion] = {}

    for i, (hp, wr) in enumerate(frames):
        drape_w = _smooth_param((0.68 - hp.z) / 0.52)
        recoil_clear = _smooth_param(i / 8.0) * (1.0 - _smooth_param((i - 22.0) / 12.0))
        R_hips = wr["Hips"]
        R_hips_inv = R_hips.transposed()
        l_thigh_dir = safe_norm(wr["LeftUpLeg"].col[1])
        r_thigh_dir = safe_norm(wr["RightUpLeg"].col[1])

        for rb in ROBE_BONES:
            R_sim = wr[rb]
            is_front = rb.startswith("RobeFront")
            is_left = rb.endswith("L")

            # Add slight extra forward skirt clearance during backward chest recoil so trousers stay clean
            if is_front and recoil_clear > 1e-4:
                R_extra = Matrix.Rotation(math.radians(-7.5 * recoil_clear), 3, "X")
                R_sim = R_sim @ R_extra

            d_sim = safe_norm(R_sim.col[1])
            p_head = hp + R_hips @ rig.local_head_offset[rb]
            thigh_d = l_thigh_dir if is_left else r_thigh_dir

            if drape_w > 1e-4:
                if is_front:
                    # Front panels drape cleanly over the thighs and spill softly toward the floor
                    side_off = v3(0.08, -0.22, 0.0) if is_left else v3(-0.14, 0.14, 0.0)
                    d_drape = safe_norm(thigh_d * 0.86 + side_off + v3(0.0, 0.0, -0.16))
                    target_hem_z = 0.075 if is_left else 0.048
                else:
                    # Back panels spread smoothly behind and under hips flat onto the floor
                    side_off = v3(0.16, -0.24, 0.0) if is_left else v3(-0.20, 0.24, 0.0)
                    d_drape = safe_norm(thigh_d * 0.62 + side_off + v3(0.0, 0.0, -0.20))
                    target_hem_z = 0.032

                dz_clamped = clamp((target_hem_z - p_head.z) / skirt_len, -0.45, 0.06)
                horiz = v3(d_drape.x, d_drape.y, 0.0)
                if horiz.length < 1e-4:
                    horiz = v3(-0.7, -0.5, 0.0)
                horiz = safe_norm(horiz) * math.sqrt(max(0.04, 1.0 - dz_clamped * dz_clamped))
                d_drape = safe_norm(v3(horiz.x, horiz.y, dz_clamped))
                d_goal = slerp_dir(d_sim, d_drape, drape_w)
            else:
                d_goal = d_sim

            # Prevent hem clipping beneath Z=0 during kneeling and floor contact
            hem_z = p_head.z + d_goal.z * skirt_len
            if hem_z < 0.028:
                dz_safe = clamp((0.028 - p_head.z) / skirt_len, -0.92, 0.18)
                horiz = v3(d_goal.x, d_goal.y, 0.0)
                if horiz.length < 1e-4:
                    horiz = v3(0.0, -1.0, 0.0) if is_front else v3(0.0, 1.0, 0.0)
                horiz = safe_norm(horiz) * math.sqrt(max(0.04, 1.0 - dz_safe * dz_safe))
                d_goal = safe_norm(v3(horiz.x, horiz.y, dz_safe))

            dq = d_sim.rotation_difference(d_goal)
            R_target = dq.to_matrix() @ R_sim

            # Heavy wool cloth inertia damper in Hips-local space (guarantees smooth <=10.5 deg/frame!)
            q_loc = (R_hips_inv @ R_target).to_quaternion().normalized()
            if rb in prev_local_q:
                q_prev = prev_local_q[rb]
                if q_prev.dot(q_loc) < 0.0:
                    q_loc = -q_loc
                ang = 2.0 * math.acos(clamp(q_prev.dot(q_loc), 0.0, 1.0))
                if ang > max_local_step_rad:
                    q_loc = q_prev.slerp(q_loc, max_local_step_rad / ang).normalized()
                else:
                    q_loc = q_prev.slerp(q_loc, 0.55).normalized()
            prev_local_q[rb] = q_loc
            wr[rb] = R_hips @ q_loc.to_matrix()


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    # Exact Frame-0 hand pose from jedi_ready_pose() for zero transition seam
    r0_hilt = ready["hilt_pos"].copy()
    r0_bdir = safe_norm(ready["blade_dir"])
    r0_palm = safe_norm(ready["hilt_palm_hint"])
    l0_pos = r0_hilt - r0_bdir * ready["hilt_grip_sep"]
    R_rh_0 = build_hand_world_R("R", r0_bdir, r0_palm)
    R_lh_0 = build_hand_world_R("L", r0_bdir, -r0_palm)

    # -----------------------------------------------------------------------
    # 1. Hips Position Track (Hip-led kinetic chain: impact recoil -> sequential
    #    knee drop -> tip onto left hip -> 3/4 supine-back floor settle)
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0,  ready["hips_pos"].copy()),           # (0.00,  0.00, 0.940) ready stance
        (6.0,  v3(-0.01,  0.055, 0.915)),           # Mortal impact onset
        (13.0, v3(-0.02,  0.115, 0.875)),           # Peak backward stagger recoil
        (22.0, v3( 0.00,  0.125, 0.725)),           # Stagger breaks; right knee yielding
        (33.0, v3( 0.02,  0.115, 0.505)),           # Iconic one-knee kneel (right knee grounded)
        (44.0, v3( 0.05,  0.125, 0.275)),           # Left knee buckles; tipping onto left hip
        (56.0, v3( 0.07,  0.138, 0.148)),           # Rolling onto left shoulder blade & back
        (67.0, v3( 0.08,  0.142, 0.136)),           # Main weight compression settle
        (78.0, v3( 0.085, 0.144, 0.128)),           # Final heavy exhalation micro-settle
    ]

    # -----------------------------------------------------------------------
    # 2. Hips Orientation Track (Geodesic S^3 spline -> zero gimbal lock)
    #    Settles into 3/4 supine-left (pitch=-78, yaw=-54, roll=-12) so:
    #      - Spine lies 97% broadside across the camera frame (zero foreshortening)
    #      - Wide outer wool cloak spreads FLAT on the floor (zero upward wing spike)
    #      - Chest & face open heroically toward camera & sky
    #      - Right saber arm sits low & unobstructed to relax outward along the floor
    # -----------------------------------------------------------------------
    hips_rot_keys = [
        (0.0,  char_rot_matrix(  4.0, -14.0,   0.0)),  # Exact ready stance
        (12.0, char_rot_matrix( -8.0,   4.0,  -5.0)),  # Chest impact rocks hips back & open
        (22.0, char_rot_matrix(  8.0,  10.0,  -8.0)),  # Pitching forward over wound as knee yields
        (33.0, char_rot_matrix( 14.0,  12.0, -12.0)),  # Half-kneel leaning subtly left
        (44.0, char_rot_matrix(-12.0, -14.0, -40.0)),  # Left knee fails; tipping onto left hip & opening
        (56.0, char_rot_matrix(-62.0, -46.0, -24.0)),  # Rolling smoothly onto left shoulder blade & back
        (67.0, char_rot_matrix(-74.0, -52.0, -16.0)),  # Grounded 3/4 supine-back silhouette
        (78.0, char_rot_matrix(-78.0, -54.0, -12.0)),  # Final relaxed roll open onto Temple floor
    ]

    # -----------------------------------------------------------------------
    # 3. Spine Counter-Torque Track (Progressive vertebral lag & unwind)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0,  ready["spine_rot"]),                 # (  8.0,   6.0,   0.0)
        (12.0, (-15.0,  16.0,  -5.0)),              # Impact chest arch & counter-twist
        (22.0, ( 11.0,  10.0,  -4.0)),              # Folding inward over wound
        (33.0, ( 20.0,   6.0,  -6.0)),              # Agonizing forward slump on right knee
        (44.0, ( 14.0,   8.0,   6.0)),              # Counter-curve resisting collapse
        (56.0, (  6.0,   4.0,   4.0)),              # Upper back landing on floor; unwinding
        (67.0, ( -2.0,   2.0,   1.0)),              # Relaxed spine settling flat along floor
        (78.0, ( -6.0,   0.0,   0.0)),              # Final exhalation ribcage subsidence
    ]

    # -----------------------------------------------------------------------
    # 4. Head Track (Body-chained with lag; restrained cervical angles, zero gap)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0,  (-10.0,   8.0,   0.0)),              # Matches ready gaze relative to Spine2
        (12.0, ( -9.0,  -6.0,  -4.0)),              # Impact whiplash (collar remains sealed)
        (23.0, (  6.0,  -2.0,  -3.0)),              # Head bows forward after torso
        (34.0, ( 13.0,   6.0,  -4.0)),              # Heavy bowed head during one-knee kneel
        (45.0, ( 10.0,  10.0,   6.0)),              # Head lags up slightly against sideways drop
        (56.0, ( 14.0,  14.0,   4.0)),              # Back hits floor; head still trailing up ~10cm
        (67.0, (  2.0,  22.0,  -6.0)),              # Head settles softly onto Temple floor, turned to cam
        (78.0, ( -4.0,  28.0,  -9.0)),              # Final subtle head turn & chin drop into stillness
    ]

    # -----------------------------------------------------------------------
    # 5. Leg & Foot Tracks (Sequential Knee Buckling & Natural Low Supine Legs!)
    #    - Right foot steps back (f04-f13), RIGHT KNEE hits floor FIRST (f18-f33).
    #    - Left leg holds half-kneel through f33, then LEFT KNEE buckles SECOND
    #      (f34-f52). On floor, right leg relaxes nearly extended low (~0.18m knee)
    #      and left leg relaxes slightly bent (~0.24m knee), never blocking saber!
    # -----------------------------------------------------------------------
    r_foot_keys = [
        (0.0,  ready["r_foot"].copy()),             # (-0.20,  0.20, 0.019)
        (6.0,  v3(-0.22,  0.27, 0.052)),            # Stagger catch-step lift
        (13.0, v3(-0.23,  0.35, FOOT_SOLE_Z)),      # Stagger catch-step plant! (0.22s)
        (23.0, v3(-0.22,  0.40, FOOT_SOLE_Z)),      # Heel lifts as right knee drops
        (33.0, v3(-0.20,  0.44, FOOT_SOLE_Z)),      # Right knee grounded; toes anchored at 0.019m
        (44.0, v3(-0.34,  0.26, 0.022)),            # Trailing leg as pelvis rolls back-left
        (56.0, v3(-0.58, -0.10, 0.024)),            # Right leg relaxing long along floor
        (67.0, v3(-0.66, -0.20, 0.024)),            # Settled relaxed lower leg (low knee!)
        (78.0, v3(-0.69, -0.23, 0.024)),            # Final subtle foot flop outward
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0), (13.0, -30.0), (23.0, -22.0), (33.0, -16.0),
        (44.0, -30.0), (56.0, -52.0), (67.0, -60.0), (78.0, -64.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0), (6.0, 12.0), (13.0, 0.0), (23.0, 38.0),
        (33.0, 68.0), (44.0, 42.0), (56.0, 18.0), (67.0, 10.0), (78.0, 8.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0), (33.0, -4.0), (44.0, -16.0), (56.0, -28.0), (67.0, -36.0), (78.0, -40.0),
    ]
    r_knee_pole_keys = [
        (0.0,  v3(-0.42, -0.90,  0.10)),
        (13.0, v3(-0.40, -0.90,  0.08)),
        (23.0, v3(-0.32, -0.92, -0.20)),            # Directs right knee straight down to floor first
        (33.0, v3(-0.26, -0.88, -0.40)),            # Right knee grounded solidly at f33
        (44.0, v3(-0.45, -0.85,  0.24)),            # Smoothly transitions as hips roll supine
        (56.0, v3(-0.34, -0.78,  0.52)),            # Relaxed low right knee (~0.24m -> 0.18m)
        (67.0, v3(-0.32, -0.82,  0.47)),
        (78.0, v3(-0.32, -0.85,  0.42)),            # Flops slightly lower as muscles go limp
    ]

    l_foot_keys = [
        (0.0,  ready["l_foot"].copy()),             # ( 0.18, -0.22, 0.019)
        (13.0, v3( 0.18, -0.22, FOOT_SOLE_Z)),      # Planted front anchor during stagger
        (23.0, v3( 0.20, -0.24, FOOT_SOLE_Z)),      # Holding weight while right knee fails
        (33.0, v3( 0.22, -0.25, FOOT_SOLE_Z)),      # Half-kneel front anchor (upright left shin)
        (44.0, v3( 0.02, -0.30, FOOT_SOLE_Z)),      # Left knee buckling; boot sliding smoothly
        (56.0, v3(-0.34, -0.42, FOOT_SOLE_Z)),      # Grounded left boot on floor (0.019m!)
        (67.0, v3(-0.46, -0.46, 0.020)),            # Natural asymmetric relaxed left leg
        (78.0, v3(-0.50, -0.48, 0.020)),            # Final subtle leg relaxation
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0), (13.0, 14.0), (33.0, 16.0), (44.0, -6.0),
        (56.0, -34.0), (67.0, -44.0), (78.0, -48.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0), (13.0, 0.0), (33.0, 4.0), (44.0, 14.0),
        (56.0, 10.0), (67.0, 6.0), (78.0, 4.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0), (33.0, -2.0), (44.0, -18.0), (56.0, -30.0), (67.0, -38.0), (78.0, -42.0),
    ]
    l_knee_pole_keys = [
        (0.0,  v3( 0.28, -0.95,  0.10)),
        (23.0, v3( 0.30, -0.93,  0.22)),
        (33.0, v3( 0.26, -0.93,  0.26)),            # Left knee upright in half-kneel
        (44.0, v3( 0.16, -0.92,  0.34)),            # Knee collapses smoothly above floor
        (56.0, v3( 0.32, -0.78,  0.54)),            # Relaxed slightly bent left knee (~0.28m)
        (67.0, v3( 0.38, -0.78,  0.49)),            # Flopping outward gently (~0.24m)
        (78.0, v3( 0.42, -0.80,  0.43)),            # Settles low (~0.21m), never occluding torso/saber
    ]

    # -----------------------------------------------------------------------
    # 6. Right Arm & Lightsaber Track (Unbroken Outward-Left Arc, Natural Reach
    #    ~0.44m, Crisp RightHand +X Blade Axis, Relaxes Outward onto Open Floor!)
    # -----------------------------------------------------------------------
    r_hand_pos_keys = [
        (0.0,  r0_hilt.copy()),                     # (-0.08, -0.36, 1.12) ready grip
        (12.0, v3(-0.38, -0.18, 1.08)),             # Flung wide outward on chest impact
        (22.0, v3(-0.42, -0.14, 0.80)),             # Arm drops heavy as strength leaves
        (33.0, v3(-0.36, -0.08, 0.48)),             # Low outward hang beside kneeling torso
        (44.0, v3(-0.22,  0.18, 0.36)),             # Sweeping smoothly outward-back as body opens
        (56.0, v3(-0.08,  0.60, 0.20)),             # Arm flinging open with delayed inertia
        (67.0, v3( 0.02,  0.84, 0.094)),            # Saber hand lands openly outward on floor
        (78.0, v3( 0.01,  0.90, 0.080)),            # Relaxes outward further — full hilt & blade showcase
    ]
    r_blade_dir_keys = [
        (0.0,  r0_bdir.copy()),                     # ( 0.32, -0.82,  0.48)
        (12.0, safe_norm(v3(-0.48, -0.64,  0.60))), # Dramatic outward recoil sweep
        (22.0, safe_norm(v3(-0.76, -0.52,  0.39))), # Dipping smoothly downward-outward
        (33.0, safe_norm(v3(-0.88, -0.45, -0.10))), # Low dragging saber clear of floor
        (44.0, safe_norm(v3(-0.96, -0.25, -0.02))), # Unbroken pendulum arc along screen-left
        (56.0, safe_norm(v3(-0.98,  0.16,  0.05))), # Leveling cleanly above floor plane
        (67.0, safe_norm(v3(-0.96,  0.26,  0.05))), # Glowing unobstructed across upper-left Temple floor
        (78.0, safe_norm(v3(-0.95,  0.30,  0.02))), # Final relaxed blade tip settle (tip z ~ 0.10m)
    ]
    r_palm_hint_keys = [
        (0.0,  r0_palm.copy()),
        (12.0, safe_norm(v3( 0.56,  0.48, -0.67))),
        (22.0, safe_norm(v3( 0.45,  0.40, -0.79))),
        (33.0, safe_norm(v3( 0.32,  0.44, -0.84))),
        (44.0, safe_norm(v3( 0.24,  0.52, -0.82))),
        (56.0, safe_norm(v3( 0.18,  0.36, -0.92))),
        (67.0, safe_norm(v3( 0.16,  0.22, -0.96))),
        (78.0, safe_norm(v3( 0.14,  0.14, -0.98))),
    ]
    r_elbow_pole_keys = [
        (0.0,  ready["r_elbow_pole"].copy()),
        (12.0, v3(-0.78,  0.55, -0.28)),
        (22.0, v3(-0.76,  0.58, -0.30)),
        (33.0, v3(-0.70,  0.62, -0.35)),
        (44.0, v3(-0.62,  0.42,  0.66)),            # Smoothly lifts pole clear of floor as body opens
        (56.0, v3(-0.62, -0.32,  0.72)),            # Natural supine bent-arm elbow orientation
        (67.0, v3(-0.70, -0.54,  0.47)),            # Elbow lowers naturally toward floor (~0.14m Z)
        (78.0, v3(-0.72, -0.58,  0.38)),
    ]

    # -----------------------------------------------------------------------
    # 7. Left Arm Track (Release hilt -> clutch chest wound -> brace floor ->
    #    give out & relax outward-right in foreground!)
    # -----------------------------------------------------------------------
    l_hand_pos_keys = [
        (0.0,  l0_pos.copy()),                      # (-0.123, -0.249, 1.055) lower hilt grip
        (12.0, v3( 0.05, -0.16, 1.24)),             # Clutches mortal chest wound
        (22.0, v3( 0.07, -0.18, 1.02)),             # Pressing sternum as torso folds
        (33.0, v3( 0.30, -0.20, 0.48)),             # Reaches down past left thigh toward floor
        (44.0, v3( 0.42, -0.18, 0.100)),            # Braces briefly on Temple floor
        (56.0, v3( 0.50, -0.14, 0.088)),            # Arm yields & slides outward-front
        (67.0, v3( 0.54, -0.18, 0.082)),            # Resting relaxed on floor beside chest (dist ~ 0.44m)
        (78.0, v3( 0.57, -0.21, 0.078)),            # Final limp forearm/hand settle
    ]
    l_hand_grip_keys = [
        (0.0,  r0_bdir.copy()),
        (12.0, safe_norm(v3(-0.42, -0.68,  0.60))),
        (22.0, safe_norm(v3(-0.46, -0.78,  0.42))),
        (33.0, safe_norm(v3(-0.45, -0.89,  0.06))),
        (44.0, safe_norm(v3(-0.38, -0.92, -0.06))),
        (56.0, safe_norm(v3(-0.26, -0.96,  0.04))),
        (67.0, safe_norm(v3(-0.18, -0.98,  0.08))),
        (78.0, safe_norm(v3(-0.14, -0.98,  0.10))),
    ]
    l_hand_palm_keys = [
        (0.0,  -r0_palm),
        (12.0, safe_norm(v3(-0.28,  0.86, -0.42))),
        (22.0, safe_norm(v3(-0.24,  0.76, -0.60))),
        (33.0, safe_norm(v3(-0.16,  0.34, -0.93))),
        (44.0, safe_norm(v3( 0.04,  0.14, -0.99))),
        (56.0, safe_norm(v3( 0.22, -0.04, -0.97))),
        (67.0, safe_norm(v3( 0.30, -0.10, -0.95))),
        (78.0, safe_norm(v3( 0.34, -0.12, -0.93))),
    ]
    l_elbow_pole_keys = [
        (0.0,  ready["l_elbow_pole"].copy()),
        (12.0, v3( 0.85,  0.42, -0.30)),
        (22.0, v3( 0.82,  0.48, -0.32)),
        (33.0, v3( 0.72,  0.60, -0.32)),
        (44.0, v3( 0.48,  0.72,  0.50)),            # Elbow clears floor during hand brace
        (56.0, v3( 0.62,  0.34,  0.71)),            # Smoothly settles on floor side-outward
        (67.0, v3( 0.72,  0.26,  0.64)),            # Elbow relaxes lower near Temple floor
        (78.0, v3( 0.76,  0.28,  0.58)),
    ]

    # Clavicle follow-through & gradual finger loosening
    shrug_keys = [
        (0.0, 0.24), (12.0, 0.36), (22.0, 0.28), (33.0, 0.22),
        (44.0, 0.26), (56.0, 0.16), (67.0, 0.10), (78.0, 0.05),
    ]
    r_finger_relax_keys = [
        (0.0, 0.0), (22.0, 0.0), (33.0, 0.12), (44.0, 0.22),
        (56.0, 0.36), (67.0, 0.52), (78.0, 0.68),
    ]
    l_finger_phase_keys = [
        (0.0, 0.0), (12.0, 1.0), (24.0, 1.0), (38.0, 2.0), (78.0, 2.0),
    ]

    # -----------------------------------------------------------------------
    # Frame Evaluation Loop (60 FPS, frames 0..TOTAL_FRAMES)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr_i in range(TOTAL_FRAMES + 1):
        fr = float(fr_i)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # 1. Hips (Leads kinetic chain)
        hips_pos = _eval_pchip_v3(hips_pos_keys, fr)
        R_hips_delta = _eval_quat_track(hips_rot_keys, fr)
        world_R["Hips"] = R_hips_delta @ rig.rest_R["Hips"]

        # 2. Spine chain with progressive vertebral lag & counter-torque
        spine_chain = (("Spine", 0.28, 0.9), ("Spine1", 0.34, 1.9), ("Spine2", 0.38, 3.0))
        R_cum = R_hips_delta.copy()
        for sname, w, lag_f in spine_chain:
            t_s = _lag_time(fr, lag_f, TOTAL_FRAMES)
            sp, sy, sr = _eval_pchip_tup3(spine_rot_keys, t_s)
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Neck & Head with delayed inertial follow-through
        if fr_i == 0:
            R_head_target = char_rot_matrix(*ready["head_rot"])
            q_sp2 = R_cum.to_quaternion()
            q_hd = R_head_target.to_quaternion()
            if q_sp2.dot(q_hd) < 0.0:
                q_hd = -q_hd
            world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
            world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        else:
            t_nk = _lag_time(fr, 4.0, TOTAL_FRAMES)
            t_hd = _lag_time(fr, 5.2, TOTAL_FRAMES)
            n_p, n_y, n_r = _eval_pchip_tup3(head_rot_keys, t_nk)
            h_p, h_y, h_r = _eval_pchip_tup3(head_rot_keys, t_hd)
            R_neck_delta = R_cum @ char_rot_matrix(n_p * 0.42, n_y * 0.42, n_r * 0.42)
            R_head_delta = R_cum @ char_rot_matrix(h_p, h_y, h_r)
            world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
            world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 for shoulder/arm IK anchors
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Legs (Sequential knee buckling, smooth toe-flat release)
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

        # Smoothly release toe-flat lock as boots relax onto the Temple floor
        toe_relax_w = _smooth_param((fr - 36.0) / 18.0)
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

        # 5. Arms & Hands (Crisp RightHand +X saber grip & outward floor relaxation)
        shrug = _eval_pchip(shrug_keys, fr)
        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        if fr_i == 0:
            rh_pos = r0_hilt.copy()
            R_rh = R_rh_0.copy()
            lh_pos = l0_pos.copy()
            R_lh = R_lh_0.copy()
            r_ep = ready["r_elbow_pole"].copy()
            l_ep = ready["l_elbow_pole"].copy()
        else:
            t_r = _lag_time(fr, 1.8, TOTAL_FRAMES)
            rh_pos = _eval_pchip_v3(r_hand_pos_keys, t_r)
            b_dir = _eval_dir_track(r_blade_dir_keys, t_r)
            r_ph = _eval_dir_track(r_palm_hint_keys, t_r)
            R_rh = build_hand_world_R("R", b_dir, r_ph, prev_palm=prev_r_palm)
            r_ep = _eval_dir_track(r_elbow_pole_keys, t_r)

            t_l = _lag_time(fr, 1.2, TOTAL_FRAMES)
            lh_pos = _eval_pchip_v3(l_hand_pos_keys, t_l)
            l_gd = _eval_dir_track(l_hand_grip_keys, t_l)
            l_ph = _eval_dir_track(l_hand_palm_keys, t_l)
            R_lh = build_hand_world_R("L", l_gd, l_ph, prev_palm=prev_l_palm)
            l_ep = _eval_dir_track(l_elbow_pole_keys, t_l)

        solve_arm_ik(rig, world_R, p_spine2, "R", rh_pos, r_ep, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, shrug)

        # 6. Fingers (Right loosens gradually around hilt; Left clutches then relaxes)
        r_rel = clamp(_eval_pchip(r_finger_relax_keys, fr), 0.0, 1.0)
        apply_finger_preset(
            rig, world_R, "R", ("grip_saber", "relaxed", r_rel) if r_rel > 1e-4 else "grip_saber"
        )

        l_ph_f = clamp(_eval_pchip(l_finger_phase_keys, fr), 0.0, 2.0)
        if l_ph_f <= 1.0:
            apply_finger_preset(
                rig, world_R, "L", ("grip_saber", "force_claw", l_ph_f) if l_ph_f > 1e-4 else "grip_saber"
            )
        else:
            apply_finger_preset(rig, world_R, "L", ("force_claw", "relaxed", l_ph_f - 1.0))

        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Floor-aware gravity-draped robe physics across upright, kneel, and floor settle
    _drape_robe_for_collapse(rig, frames)

    # Final grounding guarantee (zero floor penetration below Z=0)
    ground_clip_feet(rig, frames, mode="body_floor")

    _meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(56 / FPS, 2),       # 0.93s main torso impact onto Temple floor
        "footsteps": [round(13 / FPS, 2)],    # 0.22s backward stagger catch-step
    }
    return frames, _meta
