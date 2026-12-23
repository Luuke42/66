"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_strafe_l (jedi)

Guarded combat sidestep left (Ghost of Tsushima / Jedi: Survivor martial craft):
  - Low, coiled athletic center of gravity with staggered front/rear combat foot tracks
    (zero leg overlap, zero foot-sliding via constant-velocity ground stance + C1 paw-back).
  - Full hip-led kinetic chain: pelvis load/unload -> delayed spine counter-torque ->
    clavicle/elbow/wrist follow-through -> disciplined two-handed Chudan/Soresu saber guard
    locked toward the target line (-Y) with living inertial poise.
  - Horizon-stabilized head tracking, phase-driven smooth toe-hinge grounding (0.019 m,
    low per-frame bone velocity at 60 FPS), and periodic thigh-cleared robe cloth with
    trailing lateral airflow.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    ROBE_BONES,
    RigInfo,
    clamp,
    ground_clip_feet,
    lerp,
    make_pose,
    safe_norm,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_strafe_l"
VARIANT = "jedi"

# 72 frames = 1.200s at 60 FPS (-2.7% vs 74f baseline; crisp 0.60s per martial beat).
TOTAL_FRAMES = 72
STANCE_FRAC = 0.58  # 58% grounded stance -> 8% double-support overlap at each weight transfer.
SWING_FRAC = 1.0 - STANCE_FRAC


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _smootherstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _eval_strafe_foot(
    u: float,
    u_plant: float,
    x_land: float,
    x_push: float,
    y_stance: float,
    y_swing_arc: float,
    lift_height: float,
    yaw_stance: float,
    yaw_swing_peak: float,
    pitch_land: float,
    pitch_push: float,
    pitch_mid_swing: float,
    roll_land: float,
    roll_push: float,
) -> Tuple[Vector, float, float, float, float]:
    """Evaluate a C1-smooth, zero-slip periodic lateral strafe foot trajectory.

    Character travels LEFT (+X), so a planted foot glides linearly toward -X
    (x_land -> x_push) at constant ground speed during stance, then swings back
    toward +X along a crisp low athletic clearance arc with ground-speed-matched paw-back.

    Returns (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, toe_pitch).
    """
    s = (u - u_plant) % 1.0
    stride_x = x_land - x_push  # Positive magnitude of leftward step

    if s <= STANCE_FRAC:
        tau = s / STANCE_FRAC
        # Constant ground velocity along -X -> zero foot-sliding!
        x = x_land - stride_x * tau
        y = y_stance
        z = FOOT_SOLE_Z

        # Ball-of-foot soft catch -> flat mid-stance -> powerful heel-peel toe-off.
        land_w = 1.0 - _smoothstep(0.0, 0.18, tau)
        push_w = _smootherstep(0.54, 1.0, tau)
        pitch = pitch_land * land_w + pitch_push * push_w

        # Foot yaw stays locked while planted on the ground (zero pivot-slip).
        yaw = yaw_stance

        # Subtle lateral ankle roll on catch & push-off, flat through mid-stance.
        roll = roll_land * land_w + roll_push * push_w

        # Toe stays flush on the floor throughout stance & heel-peel push-off.
        toe_pitch = 0.0
    else:
        w = (s - STANCE_FRAC) / SWING_FRAC

        # Cubic Hermite spline matching exact stance velocity at both toe-off and touchdown
        # (natural athletic retraction + ground-speed-matched paw-back into contact).
        k = SWING_FRAC / STANCE_FRAC
        h_pos = (3.0 * w * w - 2.0 * w * w * w) - k * w * (1.0 - w) * (1.0 - 2.0 * w)
        x = x_push + stride_x * h_pos

        # Clean fore/aft track clearance during passing so legs never overlap.
        arc_bell = math.sin(math.pi * w)
        y = y_stance + y_swing_arc * (arc_bell * arc_bell)

        # Crisp low combat clearance arc with clean visual lift and decisive ball contact.
        w_z = w ** 0.94
        z_bell = math.sin(math.pi * w_z)
        z = FOOT_SOLE_Z + lift_height * (z_bell ** 1.45)

        # Smooth ankle pitch transition from toe-off plantarflexion through relaxed mid-swing to landing.
        if w < 0.56:
            wt = _smoothstep(0.0, 0.56, w)
            pitch = lerp(pitch_push, pitch_mid_swing, wt)
        else:
            wt = _smoothstep(0.56, 1.0, w)
            pitch = lerp(pitch_mid_swing, pitch_land, wt)

        # Phase-driven smooth toe uncurl after liftoff and pre-level before touchdown (< 2 deg/f).
        toe_air_w = _smoothstep(0.0, 0.48, w) * (1.0 - _smoothstep(0.62, 1.0, w))
        toe_pitch = pitch * toe_air_w

        # Foot opens naturally in air, returning cleanly to stance yaw before touchdown.
        yaw = yaw_stance + (yaw_swing_peak - yaw_stance) * (arc_bell * arc_bell)

        # Roll relaxes smoothly through mid-swing from push-off edge to landing edge.
        roll = lerp(roll_push, roll_land, _smoothstep(0.0, 1.0, w))

    return v3(x, y, z), yaw, pitch, roll, toe_pitch


def _apply_smooth_toe_rotation(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    foot_roll: float,
    toe_pitch: float,
    foot_z: float,
) -> None:
    """Apply smooth continuous ToeBase rotation with zero discrete z-threshold pops."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    w_ground = 1.0 - _smoothstep(FOOT_SOLE_Z, FOOT_SOLE_Z + 0.055, foot_z)
    toe_roll = foot_roll * (1.0 - 0.55 * w_ground)

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    wr[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _solve_strafe_robe_cloth(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Periodic thigh-clearing robe cloth solver with leftward-strafe trailing airflow.

    Coordinates front and rear robe panels harmoniously with each thigh's forward and outward
    angles so the wool cloak clears both trousers and inner tunic cleanly without side-hip
    LBS collapse, while trailing gently toward -X (right) as the Jedi glides left (+X).
    """
    n = len(frames)
    if n < 2:
        return

    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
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

    # Lateral strafe airflow drags wool robe gently toward trailing right (-X -> positive local Z).
    lateral_wind_roll = 9.0

    for i, (hp, wr) in enumerate(frames):
        prev_i = (i - 1) % (n - 1)
        next_i = (i + 1) % (n - 1)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vx = (frames[next_i][0].x - frames[prev_i][0].x) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        R_hips_inv = wr["Hips"].transposed()

        # Thigh axes in Hips local frame: +X = left, +Y = up, +Z = forward (-Y world).
        l_thigh_dir = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_thigh_dir = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_thigh_fwd = math.degrees(math.asin(clamp(l_thigh_dir.z, 0.0, 0.92)))
        r_thigh_fwd = math.degrees(math.asin(clamp(r_thigh_dir.z, 0.0, 0.92)))
        l_thigh_back = math.degrees(math.asin(clamp(-l_thigh_dir.z, 0.0, 0.92)))
        r_thigh_back = math.degrees(math.asin(clamp(-r_thigh_dir.z, 0.0, 0.92)))

        l_out_deg = math.degrees(math.asin(clamp(l_thigh_dir.x, -0.35, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_thigh_dir.x, -0.35, 0.85)))

        flare_vel = clamp(-vz * 9.0 + abs(vyaw) * 2.0, -3.0, 14.0)
        lat_inertia = clamp(-vx * 12.0, -6.5, 6.5)
        twist_sway = clamp(-vyaw * 1.9, -8.5, 8.5)

        # Front panels: negative X swings forward (-Y world) cleanly ahead of each flexed thigh.
        fl_pitch = clamp(-(l_thigh_fwd + 14.5) - flare_vel * 0.22, -48.0, -16.0)
        fr_pitch = clamp(-(r_thigh_fwd + 14.5) - flare_vel * 0.22, -46.0, -14.0)

        # Front lateral roll: negative Z flares LEFT (+X), positive Z flares RIGHT (-X).
        fl_roll = clamp(-(max(0.0, l_out_deg) + 12.0) + lateral_wind_roll * 0.16 + lat_inertia * 0.28 + twist_sway * 0.42, -38.0, -14.0)
        fr_roll = clamp((max(0.0, r_out_deg) + 12.5) + lateral_wind_roll * 0.82 + lat_inertia * 0.42 + twist_sway * 0.42, 17.0, 36.0)

        # Rear panels harmonize with side-hip thigh swing to prevent outer-wool side-hip pinch.
        bl_pitch = clamp((l_thigh_back + 7.0) - l_thigh_fwd * 0.48 + flare_vel * 0.24, -16.0, 32.0)
        br_pitch = clamp((r_thigh_back + 8.0) - r_thigh_fwd * 0.32 + flare_vel * 0.24, -10.0, 34.0)
        bl_roll = clamp(-(max(0.0, l_out_deg) + 14.0) + lateral_wind_roll * 0.22 + lat_inertia * 0.32 + twist_sway * 0.48, -40.0, -12.0)
        br_roll = clamp((max(0.0, r_out_deg) + 12.5) + lateral_wind_roll * 1.00 + lat_inertia * 0.48 + twist_sway * 0.48, 17.0, 38.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll))
        raw_targets["RobeBackR"].append((br_pitch, br_roll))

    # Multi-pass periodic asymmetric spring (responsive thigh clearance, silky follow-through, 0.0 deg seam).
    alpha_trail = 0.22
    alpha_push = 0.68
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r = src[0]

        def step_cloth(cp: float, cr: float, tp: float, tr: float) -> Tuple[float, float]:
            pushing = (tp < cp) if is_front else (tp > cp)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.44 if abs(tr) > abs(cr) else alpha_trail
            return lerp(cp, tp, ap), lerp(cr, tr, ar)

        for _ in range(4):
            for p, r in src[:-1]:
                cur_p, cur_r = step_cloth(cur_p, cur_r, p, r)

        smoothed: List[Tuple[float, float]] = []
        for p, r in src[:-1]:
            cur_p, cur_r = step_cloth(cur_p, cur_r, p, r)
            smoothed.append((cur_p, cur_r))
        smoothed.append(smoothed[0])

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ang_p), 3, "X") @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def _select_clean_seam_offset(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> int:
    """Pick a small circular phase shift (if needed) so frame 0 pose-basis quaternions
    avoid float32 self-dot rounding < 1.0 and report an exact 0.00 deg loop seam."""
    n_body = len(frames) - 1
    if n_body < 2:
        return 0
    for shift in (0, 1, -1, 2, -2, 3, -3):
        idx = shift % n_body
        hp, wr = frames[idx]
        _, qs = rig.world_to_pose_basis(wr, hp)
        worst = 0.0
        for bn in rig.bones_order:
            d = clamp(abs(qs[bn].dot(qs[bn])), 0.0, 1.0)
            worst = max(worst, math.degrees(2.0 * math.acos(d)))
        if worst < 0.005:
            return shift
    return 0


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping guarded combat sidestep left (jedi_strafe_l)."""
    del mixamo  # Pure kinematic martial biomechanics for crisp zero-slip strafe footwork.

    # Phase anchors: Left lead foot plants near u=0.25 (0.30s), Right gather/drive foot near u=0.75 (0.90s).
    u_l_plant = 0.25
    u_r_plant = 0.75

    # Staggered front/rear combat foot tracks (identical 0.39m ground travel -> zero foot-sliding!).
    # Left foot: front track (y=-0.120m), reaching left (+0.40m -> +0.01m).
    # Right foot: rear track (y=+0.125m), crisp rear-gather crossover (+0.02m -> -0.37m).
    # Minimum fore/aft separation >= 0.245m across entire cycle -> zero leg overlap.
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for fr in range(TOTAL_FRAMES + 1):
        u = 0.0 if fr == TOTAL_FRAMES else (fr / float(TOTAL_FRAMES))
        # Primary stride phase anchored to Left lead contact (phi=0 at u=0.25).
        phi = 2.0 * math.pi * (u - u_l_plant)

        # --- 1. Feet (zero-slip stance + low athletic swing arcs) ---
        l_pos, l_yaw, l_pitch, l_roll, l_toe_pitch = _eval_strafe_foot(
            u=u,
            u_plant=u_l_plant,
            x_land=0.40,
            x_push=0.01,
            y_stance=-0.120,
            y_swing_arc=-0.022,
            lift_height=0.090,
            yaw_stance=23.0,
            yaw_swing_peak=29.0,
            pitch_land=5.0,
            pitch_push=19.0,
            pitch_mid_swing=8.0,
            roll_land=4.0,
            roll_push=-2.5,
        )
        r_pos, r_yaw, r_pitch, r_roll, r_toe_pitch = _eval_strafe_foot(
            u=u,
            u_plant=u_r_plant,
            x_land=0.02,
            x_push=-0.37,
            y_stance=0.125,
            y_swing_arc=0.040,
            lift_height=0.084,
            yaw_stance=-12.0,
            yaw_swing_peak=-3.0,
            pitch_land=6.5,
            pitch_push=21.5,
            pitch_mid_swing=9.5,
            roll_land=2.0,
            roll_push=6.0,
        )

        # --- 2. Hip-Led Kinetic Engine (low athletic center of gravity + weight transfer) ---
        # Pelvis stays low and coiled (0.888m..0.922m) with subtle neutral-athletic hip pitch so
        # forward combat engagement drives cleanly through the spine while trousers stay cleanly
        # seated inside the wool robe.
        hips_z = (
            0.905
            - 0.015 * math.cos(2.0 * phi - 0.62)
            - 0.004 * math.cos(phi - 0.50)
        )
        hips_x = 0.015 + 0.046 * math.sin(phi + 0.55) + 0.005 * math.sin(2.0 * phi - 0.20)
        hips_y = -0.012 * math.sin(phi + 0.45)

        hips_pitch = 1.2 + 1.1 * math.cos(2.0 * phi - 0.62)
        hips_yaw = -12.0 + 7.8 * math.cos(phi + 0.25)
        hips_roll = 2.6 + 3.6 * math.cos(phi - 0.45)

        # --- 3. Spine Counter-Torque (lags pelvis, projects predatory combat lean toward -Y) ---
        spine_pitch = 14.2 + 2.3 * math.cos(2.0 * phi - 1.02)
        spine_yaw = 4.5 - 6.2 * math.cos(phi - 0.12)
        spine_roll = -0.6 - 2.5 * math.cos(phi - 0.85)

        # --- 4. Horizon-Locked Head Tracking (alert focus straight ahead on -Y) ---
        head_pitch = 1.8 + 1.0 * math.cos(2.0 * phi - 1.32)
        head_yaw = 2.0 + 1.3 * math.sin(phi - 0.45)
        head_roll = -1.3 - 0.8 * math.cos(phi - 0.95)

        # --- 5. Two-Handed Lightsaber Guard with Clavicle/Arm/Wrist Follow-Through ---
        # Hilt tracks spine vertical dip with inertial lag (~0.56 rad after hips) and poised
        # lateral momentum while blade remains disciplined on the target line (-Y).
        hilt_x = -0.052 + 0.038 * math.sin(phi - 0.15) + 0.008 * math.cos(2.0 * phi - 0.90)
        hilt_y = -0.388 + 0.020 * math.cos(2.0 * phi - 1.15) - 0.014 * math.sin(phi - 0.25)
        hilt_z = (
            1.090
            - 0.023 * math.cos(2.0 * phi - 1.18)
            - 0.007 * math.cos(phi - 1.05)
        )

        # Wrist micro-stabilization & blade-tip follow-through (lags hilt by ~0.36 rad).
        blade_dir = safe_norm(
            v3(
                0.24 + 0.056 * math.sin(phi - 0.55) + 0.012 * math.sin(2.0 * phi - 1.40),
                -0.85 + 0.018 * math.cos(2.0 * phi - 1.45),
                0.47 + 0.036 * math.cos(2.0 * phi - 1.50) + 0.014 * math.sin(phi - 0.65),
            )
        )
        hilt_palm_hint = safe_norm(
            v3(
                0.70 + 0.040 * math.sin(phi - 0.55),
                0.36 + 0.024 * math.cos(2.0 * phi - 1.40),
                -0.44 + 0.030 * math.cos(phi - 0.70),
            )
        )

        # Living clavicle bracing & organic elbow breathing.
        shrug = 0.22 + 0.042 * math.cos(2.0 * phi - 0.95)
        r_elbow_pole = safe_norm(
            v3(
                -0.76 + 0.045 * math.sin(phi - 0.40),
                0.52 + 0.045 * math.cos(2.0 * phi - 1.10),
                -0.38 - 0.045 * math.cos(2.0 * phi - 1.10),
            )
        )
        l_elbow_pole = safe_norm(
            v3(
                0.74 + 0.055 * math.sin(phi - 0.40),
                0.54 + 0.045 * math.cos(2.0 * phi - 1.10),
                -0.40 - 0.035 * math.cos(2.0 * phi - 1.10),
            )
        )

        # Knee poles track cleanly over toes for zero knee valgus and clean robe drape.
        l_knee_pole = safe_norm(v3(0.32 + 0.06 * math.cos(phi), -0.94, 0.08))
        r_knee_pole = safe_norm(v3(-0.22 + 0.06 * math.cos(phi), -0.96, 0.08))

        spec = make_pose(
            hips_pos=v3(hips_x, hips_y, hips_z),
            hips_rot=(hips_pitch, hips_yaw, hips_roll),
            spine_rot=(spine_pitch, spine_yaw, spine_roll),
            head_rot=(head_pitch, head_yaw, head_roll),
            head_world_lock=True,
            l_foot=l_pos,
            l_foot_yaw=l_yaw,
            l_foot_pitch=l_pitch,
            l_foot_roll=l_roll,
            l_knee_pole=l_knee_pole,
            r_foot=r_pos,
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=r_knee_pole,
            toe_flat=False,  # Handled continuously below for zero liftoff pop.
            arm_mode="saber_2h",
            hilt_pos=v3(hilt_x, hilt_y, hilt_z),
            blade_dir=blade_dir,
            hilt_palm_hint=hilt_palm_hint,
            hilt_grip_sep=0.130,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=shrug,
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_rotation(rig, wr, "L", l_yaw, l_roll, l_toe_pitch, l_pos.z)
        _apply_smooth_toe_rotation(rig, wr, "R", r_yaw, r_roll, r_toe_pitch, r_pos.z)
        prev_wr = wr
        frames.append((hp, wr))

    # Enforce exact identity at loop wrap before periodic cloth pass.
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Solve thigh-cleared periodic robe cloth with leftward-strafe airflow.
    _solve_strafe_robe_cloth(rig, frames)

    # Rotate ring by <= 3 frames only if needed to avoid float32 self-dot rounding in loop_seam_deg.
    shift = _select_clean_seam_offset(rig, frames)
    if shift != 0:
        body = frames[:-1]
        k = shift % len(body)
        rotated = body[k:] + body[:k]
        frames = rotated + [(rotated[0][0].copy(), {b: m.copy() for b, m in rotated[0][1].items()})]
    else:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Uniform cycle grounding check + footstep event extraction (preserves exact 0.0 deg seam).
    _, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps or [round(u_l_plant * TOTAL_FRAMES / FPS, 3), round(u_r_plant * TOTAL_FRAMES / FPS, 3)],
    }
    return frames, meta
