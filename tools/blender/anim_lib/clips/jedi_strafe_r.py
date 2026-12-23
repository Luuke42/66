"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_strafe_r (jedi)
Artistic direction:
    Guarded combat sidestep right (-X travel) inspired by Ghost of Tsushima and
    Jedi: Survivor duelist footwork. Low-stance non-crossing lateral footwork
    (Right lead reach + Left gather) with constant stance-phase velocity for
    zero foot-sliding, hip-led kinetic weight transfer, phase-lagged spine
    counter-torque keeping the two-handed Chudan/Soresu saber guard locked on
    the front threat corridor (-Y), horizon-level head tracking, C1-smooth toe
    peel-off, and clean wool robe clearance over both thighs.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    BACK, DOWN, FOOT_SOLE_Z, FPS, FWD, LEFT, RIGHT, UP,
    MixamoCache, RigInfo, ROBE_BONES, clamp, ground_clip_feet, lerp, make_pose,
    safe_norm, solve_pose_spec, v3,
)

CLIP_NAME = "jedi_strafe_r"
VARIANT = "jedi"

# 66 frames @ 60 FPS = 1.1000s (-10.8% vs 74f baseline, crisp combat cadence)
FRAME_COUNT = 66
STANCE_DUTY = 0.60  # 60% planted / 40% swing -> 10% double-support per transfer


def _smootherstep(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _hermite(p0: float, p1: float, m0: float, m1: float, t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * p0
        + (t3 - 2.0 * t2 + t) * m0
        + (-2.0 * t3 + 3.0 * t2) * p1
        + (t3 - t2) * m1
    )


def _eval_lateral_foot(
    u: float,
    phase_plant: float,
    x_plant: float,
    x_toeoff: float,
    y_base: float,
    y_swing_shift: float,
    yaw_base: float,
    yaw_swing_delta: float,
    lift_height: float,
    pitch_catch: float,
    pitch_pushoff: float,
    roll_swing_peak: float,
) -> Tuple[Vector, float, float, float, float]:
    """Evaluate one non-crossing lateral strafe foot with C1 velocity-matched swing.

    Returns (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, toe_air_alpha).
    - During stance s in [0, STANCE_DUTY): foot ball sits flush on FOOT_SOLE_Z
      and glides at constant +X velocity (matching -X character travel for zero
      world-space sliding).
    - During swing s in [STANCE_DUTY, 1.0): cubic Hermite X matches exact
      boundary velocities at liftoff and touchdown; C2 bell curve lifts cleanly.
    - toe_air_alpha blends smoothly across wide ~9-frame phase bands at liftoff
      and touchdown so LeftToeBase/RightToeBase never experience single-frame snaps.
    """
    s = (u - phase_plant) % 1.0
    d = STANCE_DUTY
    swing_dur = 1.0 - d
    two_pi = 2.0 * math.pi

    if s < d:
        st = s / d
        x = lerp(x_plant, x_toeoff, st)
        z = FOOT_SOLE_Z

        # Ball-of-foot catch -> flat grounded mid-stance -> crisp heel-peel push-off
        if st < 0.24:
            pitch = lerp(pitch_catch, 0.0, _smootherstep(st / 0.24))
        elif st < 0.66:
            pitch = 0.0
        else:
            pitch = lerp(0.0, pitch_pushoff, _smootherstep((st - 0.66) / 0.34))

        roll = 1.0 * math.sin(math.pi * st) * (-1.0 if roll_swing_peak < 0.0 else 1.0)
        toe_air_alpha = 0.0
    else:
        w = (s - d) / swing_dur
        # Exact boundary derivative dx/dw matching constant stance speed (x_toeoff - x_plant)/d
        m = (x_toeoff - x_plant) * (swing_dur / d)
        x = _hermite(x_toeoff, x_plant, m, m, w)

        # C2 bell curve: crisp athletic clearance and controlled touchdown descent
        ws = w ** 0.92
        bell = 16.0 * (ws * ws) * ((1.0 - ws) * (1.0 - ws))
        z = FOOT_SOLE_Z + lift_height * bell

        # Smooth single-arc swing pitch (plantarflexed liftoff -> dorsiflexed clear -> ball catch)
        p_mid_dip = 5.0
        t_ease = _smootherstep(w)
        base_pitch = lerp(pitch_pushoff, pitch_catch, t_ease)
        clearance_dip = (p_mid_dip - 0.5 * (pitch_pushoff + pitch_catch)) * (math.sin(math.pi * w) ** 1.4)
        pitch = base_pitch + clearance_dip

        roll = roll_swing_peak * math.sin(math.pi * w)

        # Wide phase-based smooth blend for toe peel-off (first 34% of swing) & catch (last 28%)
        if w < 0.34:
            toe_air_alpha = _smootherstep(w / 0.34)
        elif w > 0.72:
            toe_air_alpha = _smootherstep((1.0 - w) / 0.28)
        else:
            toe_air_alpha = 1.0

    # Organic fore-aft arc and subtle foot yaw pivot over full cycle
    y = y_base + y_swing_shift * math.sin(two_pi * (s - 0.20))
    yaw = yaw_base + yaw_swing_delta * math.cos(two_pi * s)

    return v3(x, y, z), yaw, pitch, roll, toe_air_alpha


def _apply_smooth_toe_blend(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
    toe_air_alpha: float,
) -> None:
    """Blend ToeBase smoothly between flat floor contact and airborne foot pitch."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    R_flat = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll * 0.5), 3, "Y")
        @ rig.rest_R[toe_name]
    )
    R_air = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(foot_pitch), 3, "X")
        @ rig.rest_R[toe_name]
    )

    if foot_pitch <= 0.0 or toe_air_alpha >= 0.999:
        wr[toe_name] = R_air
    elif toe_air_alpha <= 0.001:
        wr[toe_name] = R_flat
    else:
        q_flat = R_flat.to_quaternion().normalized()
        q_air = R_air.to_quaternion().normalized()
        if q_flat.dot(q_air) < 0.0:
            q_air = -q_air
        wr[toe_name] = q_flat.slerp(q_air, toe_air_alpha).to_matrix()

    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _solve_harmonized_strafe_robe(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Solve wool robe cloth clearance around both thighs with trailing lateral drape.

    Because the forward-staggered left thigh bends forward and outward (+X, -Y)
    while trailing behind the rightward (-X) sidestep, RobeFrontL and RobeBackL
    co-pitch forward and billow outward (+X) together so the outer wool cloak
    stays completely outside the trousers/tunic with zero side-seam LBS collapse.
    RobeFrontR and RobeBackR drape sleekly over the rear-staggered right leg
    with zero outward wing flare.
    """
    n = len(frames)
    if n < 2:
        return
    denom = n - 1
    raw: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}

    for i, (hp, wr) in enumerate(frames):
        u = (i / denom) % 1.0
        ph = 2.0 * math.pi * u
        R_hi = wr["Hips"].transposed()
        lt = R_hi @ wr["LeftUpLeg"].col[1]   # Hips local: +X=Left, +Y=Up, +Z=Fwd(-Y)
        rt = R_hi @ wr["RightUpLeg"].col[1]

        l_fwd = math.degrees(math.asin(clamp(lt.z, 0.0, 0.88)))
        r_fwd = math.degrees(math.asin(clamp(rt.z, 0.0, 0.88)))
        l_out = math.degrees(math.asin(clamp(lt.x, 0.0, 0.85)))
        r_out = math.degrees(math.asin(clamp(-rt.x, 0.0, 0.85)))

        # Subtle inertial double-step hem ripple + aerodynamic drag toward +X (trailing left)
        sway = 2.0 * math.sin(2.0 * ph - 0.85) + 1.2 * math.cos(ph - 0.55)

        # Left panels (forward-staggered leg + trailing +X breeze):
        # Generous co-coupled forward pitch and outward -Z flare guarantee zero outer-thigh poke-through.
        fl_p = clamp(-(l_fwd + 17.5) - 0.35 * sway, -55.0, -23.0)
        bl_p = clamp(-(l_fwd * 0.92 + 11.5) + 0.25 * sway, -45.0, -13.0)
        fl_r = clamp(-(l_out + 19.2) - sway * 0.70, -51.0, -23.0)
        bl_r = clamp(-(l_out + 21.2) - sway * 0.80, -53.0, -25.0)

        # Right panels (rear-staggered lead leg):
        # Tailored drape clears right thigh cleanly with zero floating corner wing.
        fr_p = clamp(-(r_fwd * 0.80 + 5.0) - 0.28 * sway, -27.0, -6.0)
        br_p = clamp(-0.18 * r_fwd + 2.5 + 0.28 * sway, -8.0, 9.0)
        fr_r = clamp(0.28 * r_out + 3.0 - sway * 0.40, 0.0, 14.0)
        br_r = clamp(0.22 * r_out + 1.5 - sway * 0.50, -3.0, 12.0)

        raw["RobeFrontL"].append((fl_p, fl_r))
        raw["RobeFrontR"].append((fr_p, fr_r))
        raw["RobeBackL"].append((bl_p, bl_r))
        raw["RobeBackR"].append((br_p, br_r))

    # Periodic exponential cloth damping with 2-pass warmup for seamless loop closure
    alpha = 0.28
    for rb in ROBE_BONES:
        src = raw[rb]
        cp, cr = src[0]
        for _ in range(2):
            for tp, tr in src[:-1]:
                cp = lerp(cp, tp, alpha)
                cr = lerp(cr, tr, alpha)
        sm: List[Tuple[float, float]] = []
        for tp, tr in src:
            cp = lerp(cp, tp, alpha)
            cr = lerp(cr, tr, alpha)
            sm.append((cp, cr))
        sm[-1] = sm[0]

        for i, (_, wr) in enumerate(frames):
            ap, ar = sm[i]
            R_sway = (
                Matrix.Rotation(math.radians(ap), 3, "X")
                @ Matrix.Rotation(math.radians(ar), 3, "Z")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping jedi_strafe_r clip (guarded combat sidestep right)."""
    # Phase anchors (u in [0, 1)):
    #   u = 0.25 : Right (lead) foot plants wide right (-X) -> Footstep 1
    #   u = 0.75 : Left (trail) foot plants gathered (+X)   -> Footstep 2
    u_r_plant = 0.25
    u_l_plant = 0.75
    two_pi = 2.0 * math.pi

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(FRAME_COUNT + 1):
        u = 0.0 if fr == FRAME_COUNT else (fr / float(FRAME_COUNT))

        # ------------------------------------------------------------------
        # 1. Non-crossing lateral combat footwork (zero sliding, zero overlap)
        #    Right foot stays strictly in [-0.41, -0.14] (rear-staggered lead)
        #    Left  foot stays strictly in [+0.11, +0.38] (front-staggered trail)
        #    Both feet share identical +0.27m stance travel over 60% duty cycle.
        # ------------------------------------------------------------------
        r_foot, r_yaw, r_pitch, r_roll, r_toe_air = _eval_lateral_foot(
            u=u,
            phase_plant=u_r_plant,
            x_plant=-0.41,
            x_toeoff=-0.14,
            y_base=0.10,
            y_swing_shift=-0.024,
            yaw_base=-26.0,
            yaw_swing_delta=-5.0,
            lift_height=0.092,
            pitch_catch=6.5,
            pitch_pushoff=18.0,
            roll_swing_peak=-5.0,
        )
        l_foot, l_yaw, l_pitch, l_roll, l_toe_air = _eval_lateral_foot(
            u=u,
            phase_plant=u_l_plant,
            x_plant=0.11,
            x_toeoff=0.38,
            y_base=-0.16,
            y_swing_shift=-0.020,
            yaw_base=11.0,
            yaw_swing_delta=4.5,
            lift_height=0.090,
            pitch_catch=6.0,
            pitch_pushoff=18.5,
            roll_swing_peak=4.5,
        )

        # ------------------------------------------------------------------
        # 2. Hip-led kinetic chain (weight transfer, athletic spring, pelvic list)
        #    Peak Left support around u=0.05; peak Right support around u=0.55.
        #    Lowest shock-absorption dips follow plants at u=0.31 (wide) & u=0.81 (gather).
        # ------------------------------------------------------------------
        ph_support = two_pi * (u - 0.05)  # +1 over Left leg, -1 over Right leg
        ph_bounce = two_pi * (u - 0.06)   # +1 at single-leg crests, -1 at catch dips

        hips_x = -0.015 + 0.074 * math.cos(ph_support) + 0.009 * math.sin(2.0 * ph_support)
        hips_y = -0.022 - 0.015 * math.cos(2.0 * ph_bounce) + 0.008 * math.sin(ph_support)
        # Coiled low combat stance (0.850m wide-catch dip -> 0.909m passing crest; 5.9cm spring)
        hips_z = (
            0.880
            + 0.026 * math.cos(2.0 * ph_bounce)
            + 0.007 * math.cos(ph_support)
            - 0.005 * math.sin(2.0 * ph_bounce)
        )

        # Pelvis leads right-ward reach (-25.5 deg) and counters cleanly on gather (-6.5 deg)
        hips_pitch = 8.4 - 2.5 * math.cos(2.0 * ph_bounce) + 0.9 * math.sin(ph_support)
        hips_yaw = -16.0 - 9.0 * math.sin(ph_support - 0.25) - 1.4 * math.cos(2.0 * ph_bounce)
        # Athletic lean into right-ward travel (-2.8 deg) + support-leg pelvic list
        hips_roll = -2.8 - 4.2 * math.cos(ph_support - 0.15)

        # ------------------------------------------------------------------
        # 3. Spine counter-torque (phase-lagged ~24 deg behind hips)
        #    Cancels ~82% of hip yaw swing so the chest & guard stay poised
        #    down the -Y threat corridor with living diagonal core torque.
        # ------------------------------------------------------------------
        lag_spine = 0.42  # ~24 deg phase lag
        ph_sp = ph_support - lag_spine
        ph_sp_b = ph_bounce - 0.30

        spine_pitch = 7.4 + 2.0 * math.cos(2.0 * ph_sp_b)
        spine_yaw = 8.8 + 7.6 * math.sin(ph_sp - 0.25) + 0.9 * math.cos(2.0 * ph_sp_b)
        spine_roll = 2.0 + 3.4 * math.cos(ph_sp - 0.15)

        # ------------------------------------------------------------------
        # 4. Horizon-level head tracking (eyes locked steadily on -Y target)
        # ------------------------------------------------------------------
        ph_hd = ph_bounce - 0.55
        head_pitch = 2.2 + 0.65 * math.cos(2.0 * ph_hd)
        head_yaw = 0.75 * math.sin(ph_support - 0.65)
        head_roll = -0.65 * math.cos(ph_support - 0.55)

        # ------------------------------------------------------------------
        # 5. Two-handed Chudan/Soresu saber guard with gimballed follow-through
        #    Lagged ~38 deg behind hips; blade tip uses inverse-parallax tracking
        #    to stay laser-locked on the front threat corridor (-Y).
        # ------------------------------------------------------------------
        lag_arm = 0.66  # ~38 deg inertial follow-through lag
        ph_arm = ph_support - lag_arm
        ph_arm_b = ph_bounce - 0.58

        hilt_dx = 0.048 * math.cos(ph_arm)
        hilt_dy = -0.022 * math.cos(2.0 * ph_arm_b) + 0.010 * math.sin(ph_arm)
        hilt_dz = 0.026 * math.cos(2.0 * ph_arm_b) + 0.007 * math.cos(ph_arm)

        hilt_pos = v3(
            -0.062 + hilt_dx,
            -0.374 + hilt_dy,
            1.096 + hilt_dz,
        )

        # Inverse-parallax tip stabilization keeps blade covering front corridor (-Y)
        blade_dir = safe_norm(v3(
            0.30 - 0.056 * math.cos(ph_arm) + 0.014 * math.sin(2.0 * ph_arm_b),
            -0.80 - 0.014 * math.cos(2.0 * ph_arm_b),
            0.52 + 0.034 * math.cos(2.0 * ph_arm_b - 0.25) - 0.016 * math.sin(ph_arm),
        ))

        # Well-orthogonal palm hint (|blade_dir . palm_hint| ~ 0.24 -> zero wrist flip!)
        hilt_palm_hint = safe_norm(v3(
            0.69 + 0.032 * math.sin(ph_arm),
            0.34 - 0.022 * math.cos(2.0 * ph_arm_b),
            -0.43 + 0.030 * math.cos(ph_arm),
        ))

        # Clavicle engagement & natural anatomical elbow poles
        shrug = 0.25 - 0.042 * math.cos(2.0 * ph_arm_b)
        r_elbow_pole = safe_norm(v3(
            -0.78 - 0.045 * math.cos(ph_arm),
            0.52 + 0.045 * math.sin(ph_arm),
            -0.38 - 0.032 * math.cos(2.0 * ph_arm_b),
        ))
        l_elbow_pole = safe_norm(v3(
            0.76 + 0.045 * math.cos(ph_arm),
            0.54 - 0.045 * math.sin(ph_arm),
            -0.36 - 0.032 * math.cos(2.0 * ph_arm_b),
        ))

        # Knee poles track cleanly forward-outward over each foot's yaw heading
        r_knee_pole = safe_norm(v3(-0.46, -0.87, 0.14))
        l_knee_pole = safe_norm(v3(0.16, -0.97, 0.14))

        spec = make_pose(
            hips_pos=v3(hips_x, hips_y, hips_z),
            hips_rot=(hips_pitch, hips_yaw, hips_roll),
            spine_rot=(spine_pitch, spine_yaw, spine_roll),
            head_rot=(head_pitch, head_yaw, head_roll),
            head_world_lock=True,
            l_foot=l_foot,
            l_foot_yaw=l_yaw,
            l_foot_pitch=l_pitch,
            l_foot_roll=l_roll,
            l_knee_pole=l_knee_pole,
            r_foot=r_foot,
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=r_knee_pole,
            toe_flat=True,
            arm_mode="saber_2h",
            hilt_pos=hilt_pos,
            blade_dir=blade_dir,
            hilt_palm_hint=hilt_palm_hint,
            hilt_grip_sep=0.135,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=shrug,
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_blend(rig, wr, "L", l_yaw, l_pitch, l_roll, l_toe_air)
        _apply_smooth_toe_blend(rig, wr, "R", r_yaw, r_pitch, r_roll, r_toe_air)
        prev_wr = wr
        frames.append((hp, wr))

    # Guarantee bit-exact seamless loop closure (0.0 deg loop seam)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Harmonized wool robe drape & trailing lateral airflow clearance
    _solve_harmonized_strafe_robe(rig, frames)

    # Verify strict ground contact and extract footstep timestamps
    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
