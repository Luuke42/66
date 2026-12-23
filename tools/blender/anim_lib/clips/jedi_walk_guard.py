"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_walk_guard (jedi)
Direction: Measured stalking samurai/Jedi combat advance in Chudan two-handed guard.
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
    lerp,
    make_pose,
    safe_norm,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_walk_guard"
VARIANT = "jedi"

# 66 frames at 60 FPS = 1.100s (+6.45% vs 62f baseline; well within +/-15% budget).
# Deliberate 109 steps/min martial stalking cadence with symmetric 33-frame half-cycles.
TOTAL_FRAMES = 66
TWO_PI = 2.0 * math.pi


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _eval_periodic_pchip(knots: Sequence[Tuple[float, float]], s: float) -> float:
    """Evaluate a C1 monotone periodic cubic Hermite spline on s in [0, 1).

    Guarantees exact flat plateaus (zero floor ringing) and smooth periodic wrap.
    """
    s = s % 1.0
    m = len(knots)
    hs: List[float] = []
    ds: List[float] = []
    for i in range(m):
        s0, v0 = knots[i]
        s1, v1 = knots[(i + 1) % m]
        if i == m - 1:
            s1 += 1.0
        h = max(1e-6, s1 - s0)
        hs.append(h)
        ds.append((v1 - v0) / h)

    ms: List[float] = [0.0] * m
    for i in range(m):
        p = (i - 1) % m
        dp, dn = ds[p], ds[i]
        if dp * dn <= 0.0:
            ms[i] = 0.0
        else:
            w1 = 2.0 * hs[i] + hs[p]
            w2 = hs[i] + 2.0 * hs[p]
            ms[i] = (w1 + w2) / (w1 / dp + w2 / dn)

    seg = m - 1
    for i in range(m - 1):
        if knots[i][0] <= s < knots[i + 1][0]:
            seg = i
            break
    if s < knots[0][0]:
        seg = m - 1
        s_eval = s + 1.0
    else:
        s_eval = s

    s0, v0 = knots[seg]
    _, v1 = knots[(seg + 1) % m]
    h = hs[seg]
    t = clamp((s_eval - s0) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * v0 + h10 * h * ms[seg] + h01 * v1 + h11 * h * ms[(seg + 1) % m]


# Single-leg gait kinematics parameterized by leg phase s in [0, 1) with s=0 at heel strike.
# Armature coordinates: Forward = -Y, Backward = +Y, Up = +Z.
# Samurai stalking-advance geometry: non-overstriding front heel plant (-0.246 m) paired with
# athletic soft-knee rear push-off (+0.318 m) and low suriashi-inspired clearance (~7.8 cm)
# keeps forward thigh flexion <= 28.5 deg for spotless cloak drape and < 4.3 deg/f smoothness.
_FOOT_Y_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -0.244),  # Heel strike cleanly beneath front hip (zero overstride)
    (0.09, -0.160),  # Full flat foot weight acceptance
    (0.34, +0.072),  # Single-support midstance
    (0.58, +0.292),  # Terminal stance ball-of-foot push-off (soft athletic knee)
    (0.64, +0.320),  # Peak rear toe-off extension (zero IK straight-leg snap)
    (0.79, +0.036),  # Controlled mid-swing passing
    (0.92, -0.220),  # Terminal swing deceleration
    (0.98, -0.250),  # Pre-strike reach apex (ground-speed-matched retraction)
)

# Ball height above FOOT_SOLE_Z (0.019 m). Dead-flat at 0.000 across stance [0.09, 0.58].
_FOOT_DZ_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.046),   # Heel strike: ball lifted 4.6 cm so boot heel kisses Z=0 at -15 deg
    (0.09, 0.000),   # Flat sole contact achieved
    (0.58, 0.000),   # Ball remains grounded through heel-off propulsion
    (0.66, 0.032),   # Smooth toe-off lift
    (0.80, 0.078),   # Low suriashi-inspired stalking clearance (~7.8 cm, zero high-knee march)
    (0.92, 0.068),   # Clean low pre-strike descent keeping heel above contact band until strike
)

# Foot pitch in degrees (+ lifts heel / plantarflexion, - lifts toe / dorsiflexion).
_FOOT_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, -15.0),   # Crisp heel-first strike
    (0.09, 0.0),     # Full grounded flat sole
    (0.38, 0.0),     # Solid flat midstance
    (0.50, +9.5),    # Heel peel begins
    (0.59, +22.0),   # Driven ball-of-foot push-off
    (0.66, +23.5),   # Peak plantarflexion follow-through
    (0.77, +2.5),    # Smooth neutral mid-swing transition
    (0.88, -12.0),   # Terminal swing dorsiflexion preparation
    (0.96, -15.5),   # Pre-strike dorsiflexion peak
)

# Subtle medial-lateral foot tracking offset (positive = outward away from centerline).
_FOOT_OUT_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +0.010),  # Slight outward brace on strike for martial stability
    (0.22, +0.004),  # Centered stance track
    (0.55, +0.000),  # Clean push-off line
    (0.79, -0.012),  # Tight inward passing line beneath hip
    (0.93, +0.005),  # Opening gently into next strike
)

# Subtle foot eversion/inversion roll in degrees (positive = outer edge down on strike).
_FOOT_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, +2.2),    # Supinated outer-heel strike
    (0.11, 0.0),     # Flat pronated full contact
    (0.45, -1.0),    # Slight medial ball load
    (0.62, -1.8),    # Medial big-toe push-off
    (0.82, +1.0),    # Natural swing neutral
)


def _sample_foot(side: str, s: float) -> Tuple[Vector, float, float, float, Vector]:
    """Return (ball_pos, yaw_deg, pitch_deg, roll_deg, knee_pole) for side 'L' or 'R'."""
    is_l = side == "L"
    sgn = 1.0 if is_l else -1.0

    # Martial stalking track: stable wide stance echoing jedi_ready_pose alignment.
    base_x = 0.172 if is_l else -0.184
    base_yaw = 10.0 if is_l else -15.0

    y = _eval_periodic_pchip(_FOOT_Y_KNOTS, s)
    dz = _eval_periodic_pchip(_FOOT_DZ_KNOTS, s)
    pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s)
    out_dx = _eval_periodic_pchip(_FOOT_OUT_KNOTS, s)
    roll_mag = _eval_periodic_pchip(_FOOT_ROLL_KNOTS, s)

    yaw = base_yaw + sgn * (1.6 * math.cos(TWO_PI * s) - 1.0 * math.sin(TWO_PI * s))
    # core.py convention: roll_deg > 0 banks toward +X (Left).
    roll = sgn * roll_mag

    ball_pos = v3(base_x + sgn * out_dx, y, FOOT_SOLE_Z + dz)

    # Explicit anatomical knee pole aligned slightly outward with foot heading.
    yaw_rad = math.radians(yaw)
    pole_x = sgn * 0.24 - math.sin(yaw_rad) * 0.35
    pole_y = -math.cos(yaw_rad)
    knee_pole = safe_norm(v3(pole_x, pole_y, 0.10))
    return ball_pos, yaw, pitch, roll, knee_pole


def _refine_smooth_toe_articulation(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    s: float,
    ball_pos: Vector,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
) -> None:
    """Apply C2-smooth toe-sole articulation across heel-off and toe-off lift.

    Eliminates single-frame ToeBase snapping from solve_leg_ik while keeping toes
    planted flat through terminal push-off and smoothly uncurling into swing.
    """
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Keep toe flat (0 deg) while grounded during heel-off, then release smoothly across
    # toe-off [0.56 -> 0.78] so ToeBase angular step stays below ~4.2 deg/frame.
    release_w = _smoothstep(0.56, 0.78, s) if s >= 0.48 else 0.0
    ground_w = (1.0 - release_w) * (1.0 - _smoothstep(FOOT_SOLE_Z + 0.004, FOOT_SOLE_Z + 0.070, ball_pos.z))
    push_w = _smoothstep(0.0, 5.5, foot_pitch)
    flat_w = clamp(ground_w * push_w, 0.0, 1.0)

    eff_pitch = lerp(foot_pitch, 0.0, flat_w)
    eff_roll = lerp(foot_roll, foot_roll * 0.45, flat_w)

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-eff_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(eff_pitch), 3, "X")
    )
    wr[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _build_pose_at_phase(
    u: float,
) -> Tuple[dict, Tuple[float, Vector, float, float, float], Tuple[float, Vector, float, float, float]]:
    """Build complete stalking Chudan guard pose specification at normalized cycle phase u in [0, 1).

    Phase layout:
      - u = 0.00: Right leg midstance, Left leg passing forward (balanced blend pose)
      - u = 0.25: Left heel strike -> u = 0.30 full left foot plant
      - u = 0.50: Left leg midstance, Right leg passing forward
      - u = 0.75: Right heel strike -> u = 0.80 full right foot plant
    """
    s_l = (u - 0.25) % 1.0
    s_r = (u - 0.75) % 1.0

    l_ball, l_yaw, l_pitch, l_roll, l_kp = _sample_foot("L", s_l)
    r_ball, r_yaw, r_pitch, r_roll, r_kp = _sample_foot("R", s_r)

    # Harmonic phase angles anchored to Left heel strike (u = 0.25).
    phi = TWO_PI * (u - 0.25)
    phi2 = 2.0 * phi

    # -----------------------------------------------------------------------
    # 1. Hip-Led Kinetic Chain (Low, Gliding Samurai Center of Gravity)
    # -----------------------------------------------------------------------
    # Zero bouncy hips: athletic lowered center of gravity (~0.956 m, ~8.8 cm below casual
    # Mixamo walk and seamlessly paired with jedi_ready_pose) with +/-0.80 cm vertical glide.
    hips_z = 0.956 - 0.0080 * math.cos(phi2 - 0.42) + 0.0014 * math.sin(phi2)

    # Hip-led lateral weight transfer over the stance leg (peaks cleanly over midstance).
    hips_x = 0.038 * math.sin(phi - 0.20) - 0.006

    # Subtle forward propulsion micro-surge synced to double-frequency push-off.
    hips_y = -0.006 - 0.010 * math.sin(phi2 - 0.55)

    # Braced neutral-athletic pelvic pitch keeps cloak waist cleanly aligned over the inner
    # tunic while the spine carries the predatory +11.9 deg forward martial lean.
    hips_pitch = 0.5 + 0.5 * math.cos(phi2 - 0.48)

    # Pelvic yaw: hip-led stride drive around a martial -8.0 deg bladed Chudan bias.
    # Left reach (phi ~ 0) drives left hip forward -> negative yaw (clockwise around +Z).
    # Leads heel strike (+0.26 rad phase lead) for authentic hip-led kinetic initiation.
    dyn_hip_yaw = -6.8 * math.cos(phi + 0.26)
    hips_yaw = -8.0 + dyn_hip_yaw

    # Pelvic obliquity: unsupported swing-side hip dips ~2.2 deg with weight transfer.
    hips_roll = -2.2 * math.sin(phi - 0.12)

    # -----------------------------------------------------------------------
    # 2. Spine Counter-Torque (Dynamic Opposition + Predatory Combat Poise)
    # -----------------------------------------------------------------------
    # Spine lags hips (~3.5 frames) and counter-rotates so ribs/waist absorb stride twist
    # while upper chest stays locked downrange with disciplined ~11.9 deg martial lean.
    dyn_hip_yaw_lag = -6.8 * math.cos(phi - 0.08)
    hips_roll_lag = -2.2 * math.sin(phi - 0.36)

    spine_pitch = 11.4 + 1.0 * math.cos(phi2 - 0.85)
    spine_yaw = 2.4 - 1.20 * dyn_hip_yaw_lag
    spine_roll = -1.12 * hips_roll_lag

    # -----------------------------------------------------------------------
    # 3. Horizon-Locked Level Gaze (Predatory Focus)
    # -----------------------------------------------------------------------
    head_pitch = 2.6 + 0.50 * math.cos(phi2 - 1.05)
    head_yaw = 0.60 * math.cos(phi - 0.35)
    head_roll = -0.30 * math.sin(phi - 0.30)

    # -----------------------------------------------------------------------
    # 4. Dampened Two-Handed Chudan Lightsaber Guard & Wrist Follow-Through
    # -----------------------------------------------------------------------
    # Phase-lagged secondary inertia (~6..8 frames behind hips) isolates the saber from
    # footstep shock and creates subtle figure-8 overlapping blade-tip follow-through.
    phi_arm = phi - 0.52
    phi2_arm = 2.0 * phi_arm
    phi_tip = phi - 0.86
    phi2_tip = 2.0 * phi_tip

    # Commanding Chudan-no-kamae guard held cleanly forward of the solar plexus,
    # matching jedi_ready_pose height (1.122 m) with dampened lateral/vertical counter-sway.
    hilt_x = -0.070 + 0.020 * math.sin(phi_arm - 0.15)
    hilt_y = -0.415 - 0.011 * math.sin(phi2_arm - 0.45) + 0.005 * math.cos(phi_arm)
    hilt_z = 1.122 - 0.0072 * math.cos(phi2_arm - 0.35) + 0.0024 * math.sin(phi_arm)

    # Blade directed steadily at the opponent's throat/eyes with soft lagged tip drag.
    bd_x = 0.285 - 0.034 * math.sin(phi_tip - 0.10)
    bd_y = -0.844 + 0.009 * math.cos(phi2_tip)
    bd_z = 0.454 + 0.020 * math.cos(phi2_tip - 0.25)
    blade_dir = safe_norm(v3(bd_x, bd_y, bd_z))

    # Singularity-free palm orientation with subtle lagged wrist-roll follow-through.
    palm_hint = safe_norm(v3(
        0.66 + 0.028 * math.cos(phi_tip),
        0.34 + 0.018 * math.sin(phi_tip),
        -0.44 - 0.018 * math.cos(phi2_tip),
    ))

    # Grounded samurai elbows tucked downward-outward with organic stride breath.
    r_elbow_pole = safe_norm(v3(
        -0.72 - 0.03 * math.cos(phi_arm),
        0.48 + 0.03 * math.sin(phi_arm),
        -0.50 - 0.02 * math.cos(phi2_arm),
    ))
    l_elbow_pole = safe_norm(v3(
        0.68 - 0.03 * math.cos(phi_arm),
        0.46 - 0.03 * math.sin(phi_arm),
        -0.56 - 0.02 * math.cos(phi2_arm),
    ))

    # Subtle clavicle follow-through absorbing step transfer without hunched shoulders.
    shrug = 0.21 + 0.024 * math.cos(phi2_arm - 0.30)

    spec = make_pose(
        hips_pos=v3(hips_x, hips_y, hips_z),
        hips_rot=(hips_pitch, hips_yaw, hips_roll),
        spine_rot=(spine_pitch, spine_yaw, spine_roll),
        head_rot=(head_pitch, head_yaw, head_roll),
        head_world_lock=True,
        l_foot=l_ball,
        l_foot_yaw=l_yaw,
        l_foot_pitch=l_pitch,
        l_foot_roll=l_roll,
        l_knee_pole=l_kp,
        r_foot=r_ball,
        r_foot_yaw=r_yaw,
        r_foot_pitch=r_pitch,
        r_foot_roll=r_roll,
        r_knee_pole=r_kp,
        toe_flat=True,
        arm_mode="saber_2h",
        hilt_pos=v3(hilt_x, hilt_y, hilt_z),
        blade_dir=blade_dir,
        hilt_palm_hint=palm_hint,
        hilt_grip_sep=0.135,
        r_elbow_pole=r_elbow_pole,
        l_elbow_pole=l_elbow_pole,
        shrug=shrug,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )
    return spec, (s_l, l_ball, l_yaw, l_pitch, l_roll), (s_r, r_ball, r_yaw, r_pitch, r_roll)


def _periodic_smooth_angles(vals: List[Tuple[float, float]], passes: int = 3) -> List[Tuple[float, float]]:
    """Zero-seam circular [0.25, 0.50, 0.25] smoothing for silky per-frame cloth velocity."""
    cur = list(vals)
    m = len(cur)
    for _ in range(passes):
        nxt: List[Tuple[float, float]] = []
        for i in range(m):
            p0, r0 = cur[(i - 1) % m]
            p1, r1 = cur[i]
            p2, r2 = cur[(i + 1) % m]
            nxt.append((0.25 * p0 + 0.50 * p1 + 0.25 * p2, 0.25 * r0 + 0.50 * r1 + 0.25 * r2))
        cur = nxt
    return cur


def _solve_clean_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Periodic cloth solver guaranteeing clean wool cloak drape over tunic & thighs.

    Maintains generous front-panel clearance over forward knees/trousers, coordinated
    lateral splay to eliminate side-panel tunic pinch, smooth <3.5 deg/frame cloth motion,
    and an exact 0.0 deg loop seam.
    """
    n = len(frames)
    if n < 2:
        return
    m = n - 1

    hips_yaws: List[float] = []
    for _, wr in frames[:m]:
        hf = wr["Hips"].col[2]
        hips_yaws.append(math.atan2(hf.x, -hf.y))
    for i in range(1, m):
        d = hips_yaws[i] - hips_yaws[i - 1]
        while d > math.pi:
            d -= TWO_PI
        while d < -math.pi:
            d += TWO_PI
        hips_yaws[i] = hips_yaws[i - 1] + d

    robe_bones = ("RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR")
    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in robe_bones}

    for i in range(m):
        _, wr = frames[i]
        prev_i = (i - 1) % m
        next_i = (i + 1) % m
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Smooth C-infinity positive hinge eliminates slope kinks as thighs cross neutral.
        def _soft_pos(val: float, eps: float = 0.015) -> float:
            return 0.5 * (val + math.sqrt(val * val + eps))

        l_fwd_deg = math.degrees(math.asin(clamp(_soft_pos(l_th.z), 0.0, 0.90)))
        r_fwd_deg = math.degrees(math.asin(clamp(_soft_pos(r_th.z), 0.0, 0.90)))
        l_bwd_deg = math.degrees(math.asin(clamp(_soft_pos(-l_th.z), 0.0, 0.90)))
        r_bwd_deg = math.degrees(math.asin(clamp(_soft_pos(-r_th.z), 0.0, 0.90)))
        l_out_deg = math.degrees(math.asin(clamp(_soft_pos(l_th.x, 0.010), 0.0, 0.80)))
        r_out_deg = math.degrees(math.asin(clamp(_soft_pos(-r_th.x, 0.010), 0.0, 0.80)))

        flare = clamp(-vz * 5.0 + abs(vyaw) * 1.2, -2.0, 7.0)
        twist_sway = clamp(-vyaw * 1.6, -5.5, 5.5)

        # Front cloak flaps sweep smoothly ahead of forward-flexed thighs/knees (-53 deg cap)
        # so neither the inner beige tunic nor trousers clip through the wool hem.
        fl_pitch = clamp(-(l_fwd_deg * 1.54 + 12.2) - flare * 0.16, -53.0, -10.5)
        fr_pitch = clamp(-(r_fwd_deg * 1.54 + 12.2) - flare * 0.16, -53.0, -10.5)

        # Coordinated outward lateral relief prevents front-to-back side-seam pinching.
        fl_roll = clamp(-(l_out_deg * 1.00 + 11.0 + l_fwd_deg * 0.18) + twist_sway * 0.30, -23.0, -8.5)
        fr_roll = clamp(+(r_out_deg * 1.00 + 11.0 + r_fwd_deg * 0.18) + twist_sway * 0.30, 8.5, 23.0)

        # Rear cloak panels trail naturally behind the pushing leg without wind-ballooning.
        bl_pitch = clamp(max(l_bwd_deg * 1.20 + 7.5, 4.5 + flare * 0.20) - l_fwd_deg * 0.08, 2.5, 30.0)
        br_pitch = clamp(max(r_bwd_deg * 1.20 + 7.5, 4.5 + flare * 0.20) - r_fwd_deg * 0.08, 2.5, 30.0)
        bl_roll = clamp(-(l_out_deg * 0.90 + 8.5 + l_fwd_deg * 0.15 + l_bwd_deg * 0.14) + twist_sway * 0.30, -21.0, -6.5)
        br_roll = clamp(+(r_out_deg * 0.90 + 8.5 + r_fwd_deg * 0.15 + r_bwd_deg * 0.14) + twist_sway * 0.30, 6.5, 21.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll))
        raw_targets["RobeBackR"].append((br_pitch, br_roll))

    for rb in robe_bones:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r = src[0]

        def step(cp: float, cr: float, tp: float, tr: float) -> Tuple[float, float]:
            pushing_p = (tp < cp) if is_front else (tp > cp)
            pushing_r = abs(tr) > abs(cr)
            ap = 0.32 if pushing_p else 0.18
            ar = 0.30 if pushing_r else 0.18
            return lerp(cp, tp, ap), lerp(cr, tr, ar)

        # Warmup to exact periodic steady-state.
        for _ in range(4):
            for p, r in src:
                cur_p, cur_r = step(cur_p, cur_r, p, r)

        trailed: List[Tuple[float, float]] = []
        for p, r in src:
            cur_p, cur_r = step(cur_p, cur_r, p, r)
            trailed.append((cur_p, cur_r))

        smoothed = _periodic_smooth_angles(trailed, passes=4)
        # Soft-preserve front clearance envelope via smooth-min before final polish passes
        # so cloth always clears forward knees while keeping per-frame velocity < 3.5 deg.
        if is_front:
            k_soft = 4.0
            blended: List[Tuple[float, float]] = []
            for (sp, sr), (tp, _) in zip(smoothed, src):
                a = sp
                b = tp
                diff = abs(a - b)
                smin = 0.5 * (a + b - math.sqrt(diff * diff + k_soft * k_soft))
                blended.append((clamp(smin, -54.0, -9.0), sr))
            smoothed = _periodic_smooth_angles(blended, passes=4)

        smoothed.append(smoothed[0])

        for i in range(n):
            _, wr = frames[i]
            ang_p, ang_r = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ang_p), 3, "X") @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    for fr in range(TOTAL_FRAMES):
        u = fr / float(TOTAL_FRAMES)
        spec, l_info, r_info = _build_pose_at_phase(u)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _refine_smooth_toe_articulation(rig, wr, "L", *l_info)
        _refine_smooth_toe_articulation(rig, wr, "R", *r_info)
        prev_wr = wr
        frames.append((hp, wr))

    # Append closing frame, run periodic robe solver, then lock closing frame bit-identically
    # to frame 0 so float32 quaternion dot products yield an exact 0.0 deg loop seam.
    frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))

    _solve_clean_robe_clearance(rig, frames)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})
    _, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
    return frames, meta
