"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_move_r (trooper)
Artistic direction:
    Tom Clancy's The Division / Star Wars Battlefront II crouched low-cover
    lateral movement rightward (-X travel along the low cover wall at -Y).
    Features uncrossed dual-lane crouched footwork with constant stance-phase
    velocity for zero foot-sliding, hip-socket-balanced stride envelopes so
    both knees stay high and athletic throughout push-off, C2 smooth toe
    peel-off (zero ToeBase pops), hip-led armored weight transfer across
    support lanes, phase-lagged spinal counter-torque, horizon-level Phase II
    helmet tracking, and a compact two-handed DC-15S low-ready carry held
    cleanly clear of chestplate, helmet, thighs, knees, and cover wall.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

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
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_low_move_r"
VARIANT = "trooper"

# 52 frames @ 60 FPS = 0.8667s (matches baseline duration; brisk cover-shuffle cadence)
FRAME_COUNT = 52
STANCE_DUTY = 0.58  # 58% grounded stance / 42% brisk swing -> 8% double-support transfer


def _smootherstep(t: float) -> float:
    """C2-continuous quintic easing on [0, 1]."""
    t = clamp(t, 0.0, 1.0)
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def _hermite(p0: float, p1: float, m0: float, m1: float, t: float) -> float:
    """Cubic Hermite spline on [0, 1] with exact endpoint slopes."""
    t = clamp(t, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    return (
        (2.0 * t3 - 3.0 * t2 + 1.0) * p0
        + (t3 - 2.0 * t2 + t) * m0
        + (-2.0 * t3 + 3.0 * t2) * p1
        + (t3 - t2) * m1
    )


def _eval_cover_step_foot(
    u: float,
    phase_plant: float,
    x_plant: float,
    x_toeoff: float,
    y_lane: float,
    y_swing_arc: float,
    yaw_base: float,
    yaw_swing_delta: float,
    lift_height: float,
    pitch_catch: float,
    pitch_pushoff: float,
    pitch_swing_mid: float,
    roll_swing_peak: float,
) -> Tuple[Vector, float, float, float, float]:
    """Evaluate one crouched cover-move foot with C1 velocity-matched swing.

    Returns (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, toe_air_alpha).
    - During stance s in [0, STANCE_DUTY): foot ball sits strictly flush at
      FOOT_SOLE_Z and glides at constant +X velocity (matching rightward -X
      travel for zero world-space foot skating).
    - During swing s in [STANCE_DUTY, 1.0): cubic Hermite X matches exact
      boundary velocities at toe-off and catch; C2 bell curve lifts boot cleanly.
    - toe_air_alpha smoothly blends ToeBase over wide liftoff/touchdown bands so
      LeftToeBase/RightToeBase never experience single-frame threshold pops.
    """
    s = (u - phase_plant) % 1.0
    d = STANCE_DUTY
    swing_dur = 1.0 - d
    two_pi = 2.0 * math.pi

    if s < d:
        st = s / d
        x = lerp(x_plant, x_toeoff, st)
        z = FOOT_SOLE_Z

        # Soft tactical ball/midfoot catch -> planted flat sole -> forceful heel-peel push-off
        if st < 0.22:
            pitch = lerp(pitch_catch, 0.0, _smootherstep(st / 0.22))
        elif st < 0.60:
            pitch = 0.0
        else:
            pitch = lerp(0.0, pitch_pushoff, _smootherstep((st - 0.60) / 0.40))

        roll = 1.2 * math.sin(math.pi * st) * (-1.0 if roll_swing_peak < 0.0 else 1.0)
        toe_air_alpha = 0.0
    else:
        w = (s - d) / swing_dur
        # Match exact stance velocity dx/dw = (x_toeoff - x_plant) * (swing_dur / d)
        m = (x_toeoff - x_plant) * (swing_dur / d)
        x = _hermite(x_toeoff, x_plant, m, m, w)

        # C2 bell curve: crisp athletic ground clearance and weighted catch descent
        ws = w ** 0.90
        bell = 16.0 * (ws * ws) * ((1.0 - ws) * (1.0 - ws))
        z = FOOT_SOLE_Z + lift_height * bell

        # Smooth plantarflexed push-off -> tucked mid-swing clearance -> cushioned ball catch
        t_ease = _smootherstep(w)
        base_pitch = lerp(pitch_pushoff, pitch_catch, t_ease)
        clearance_dip = (pitch_swing_mid - 0.5 * (pitch_pushoff + pitch_catch)) * (
            math.sin(math.pi * w) ** 1.35
        )
        pitch = base_pitch + clearance_dip

        roll = roll_swing_peak * math.sin(math.pi * w)

        # Wide C2 phase blend for toe peel-off (first 36% of swing) & catch (last 30%)
        if w < 0.36:
            toe_air_alpha = _smootherstep(w / 0.36)
        elif w > 0.70:
            toe_air_alpha = _smootherstep((1.0 - w) / 0.30)
        else:
            toe_air_alpha = 1.0

    # Natural lane clearance arc and subtle foot heading pivot over full cycle
    y = y_lane + y_swing_arc * math.sin(two_pi * (s - 0.22))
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
    """Blend ToeBase smoothly between flat ground contact and airborne boot pitch."""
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


def build(
    rig: RigInfo, mixamo: MixamoCache
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping trooper_cover_low_move_r clip (low-cover move right)."""
    # Phase anchors (u in [0, 1)):
    #   u = 0.25 : Right (outer) foot plants forward-right (-X) -> Footstep 1
    #   u = 0.75 : Left (cover-side) foot plants forward-right (-X) -> Footstep 2
    u_r_plant = 0.25
    u_l_plant = 0.75
    two_pi = 2.0 * math.pi

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(FRAME_COUNT + 1):
        u = 0.0 if fr == FRAME_COUNT else (fr / float(FRAME_COUNT))

        # ------------------------------------------------------------------
        # 1. Uncrossed dual-lane crouched footwork along -X (right along cover)
        #    Body faces ~-66 deg (right along cover, slightly angled toward -Y wall).
        #    Left Hip sits on the -Y (cover/camera-near) side; Right Hip sits on
        #    the +Y (away-from-cover) side and ~0.06m further -X due to pelvic yaw.
        #    Shifting Right foot's stride window -0.06m relative to Left foot keeps
        #    both thighs symmetrically balanced around their hip sockets so neither
        #    knee dips low on push-off, while both boots share an identical +0.48m
        #    constant-velocity stance glide over 58% duty cycle (zero foot skating).
        # ------------------------------------------------------------------
        r_foot, r_yaw, r_pitch, r_roll, r_toe_air = _eval_cover_step_foot(
            u=u,
            phase_plant=u_r_plant,
            x_plant=-0.39,
            x_toeoff=0.09,
            y_lane=0.180,
            y_swing_arc=0.020,
            yaw_base=-75.5,
            yaw_swing_delta=-4.5,
            lift_height=0.115,
            pitch_catch=5.0,
            pitch_pushoff=21.5,
            pitch_swing_mid=3.0,
            roll_swing_peak=-4.5,
        )
        l_foot, l_yaw, l_pitch, l_roll, l_toe_air = _eval_cover_step_foot(
            u=u,
            phase_plant=u_l_plant,
            x_plant=-0.33,
            x_toeoff=0.15,
            y_lane=-0.100,
            y_swing_arc=-0.020,
            yaw_base=-68.0,
            yaw_swing_delta=4.5,
            lift_height=0.112,
            pitch_catch=5.0,
            pitch_pushoff=21.0,
            pitch_swing_mid=3.0,
            roll_swing_peak=4.5,
        )

        # ------------------------------------------------------------------
        # 2. Hip-led kinetic chain (weight shift across lanes, low-cover crouch)
        #    Peak Left support around u=0.04; peak Right support around u=0.54.
        #    Shock-absorption dips follow plants at u=0.31 (Right) & u=0.81 (Left).
        # ------------------------------------------------------------------
        ph_support = two_pi * (u - 0.04)  # +1 over Left (-Y), -1 over Right (+Y)
        ph_bounce = two_pi * (u - 0.06)   # +1 at single-leg passing crests, -1 at catch dips

        hips_x = -0.032 + 0.025 * math.sin(2.0 * ph_bounce) + 0.010 * math.cos(ph_support)
        # Weight shifts cleanly over Left lane (-Y) on Left support and Right lane (+Y) on Right support
        hips_y = 0.050 - 0.048 * math.cos(ph_support) + 0.010 * math.sin(2.0 * ph_bounce)
        # Low-profile Division cover crouch keeping HeadTop_End cleanly below low cover (~1.30m)
        hips_z = (
            0.632
            + 0.024 * math.cos(2.0 * ph_bounce)
            + 0.005 * math.cos(ph_support)
            - 0.004 * math.sin(2.0 * ph_bounce)
        )

        # Pelvis leads stride reach: when Right foot plants (-X, u=0.25 -> sin(ph_support)>0),
        # Right hip (+Y side) swings forward (-X) => positive (+Z/CCW) pelvic yaw delta.
        hips_pitch = 21.5 - 2.5 * math.cos(2.0 * ph_bounce) + 1.0 * math.sin(ph_support)
        hips_yaw = -66.0 + 8.0 * math.sin(ph_support - 0.12) - 1.2 * math.cos(2.0 * ph_bounce)
        # Trendelenburg pelvic drop toward swinging leg: Right swing (cos>0) dips right (-roll)
        hips_roll = -2.0 - 4.0 * math.cos(ph_support - 0.15)

        # ------------------------------------------------------------------
        # 3. Progressive vertebral counter-torque (phase-lagged ~22 deg behind hips)
        #    Cancels ~80% of hip yaw swing and pelvic list so the 501st cuirass
        #    and DC-15S stay rock-steady along the rightward cover corridor.
        # ------------------------------------------------------------------
        ph_sp = ph_support - 0.38
        ph_sp_b = ph_bounce - 0.28

        spine_pitch = 25.0 + 2.0 * math.cos(2.0 * ph_sp_b) + 0.6 * math.cos(ph_sp)
        spine_yaw = -4.0 - 6.4 * math.sin(ph_sp - 0.12) + 1.0 * math.cos(2.0 * ph_sp_b)
        spine_roll = 1.6 + 3.1 * math.cos(ph_sp - 0.15)

        # ------------------------------------------------------------------
        # 4. Horizon-level Phase II helmet tracking (eyes locked down cover corridor)
        # ------------------------------------------------------------------
        ph_hd = ph_bounce - 0.52
        head_pitch = 7.5 + 1.2 * math.cos(2.0 * ph_hd)
        head_yaw = -67.0 + 2.8 * math.sin(ph_support - 0.58)
        head_roll = -1.2 + 1.1 * math.cos(ph_support - 0.50)

        # ------------------------------------------------------------------
        # 5. Compact two-handed DC-15S tactical low-ready carry along cover
        #    Lagged ~34 deg behind hips for authentic carbine mass inertia.
        #    Positioned cleanly across upper-mid chest clearance so left forearm
        #    and blaster stay generously above forward-lifting thighs/knees while
        #    keeping exact 0.27m two-handed grip lock and zero cover-wall clipping.
        # ------------------------------------------------------------------
        ph_arm = ph_support - 0.60
        ph_arm_b = ph_bounce - 0.50

        rifle_dx = 0.022 * math.sin(2.0 * ph_arm_b) + 0.010 * math.cos(ph_arm)
        rifle_dy = -0.026 * math.cos(ph_arm) + 0.008 * math.sin(2.0 * ph_arm_b)
        rifle_dz = 0.019 * math.cos(2.0 * ph_arm_b) + 0.005 * math.cos(ph_arm)

        rifle_pos = v3(
            -0.360 + rifle_dx,
            0.022 + rifle_dy,
            0.790 + rifle_dz,
        )

        # Crisp tactical low-ready carry angled forward-right (-X, -Y) and slightly downward (-7 deg)
        rifle_dir = safe_norm(v3(
            -0.78 + 0.032 * math.sin(ph_arm),
            -0.61 - 0.028 * math.cos(ph_arm),
            -0.12 + 0.030 * math.cos(2.0 * ph_arm_b - 0.20),
        ))

        # Slight canted tactical up vector keeps wrists natural and zero-singularity
        rifle_up = safe_norm(v3(
            -0.11,
            -0.10 + 0.03 * math.cos(ph_arm),
            0.989,
        ))

        # Body-aligned anatomical elbow poles (body faces -X: back=+X, right=+Y, left=-Y)
        shrug = 0.22 - 0.032 * math.cos(2.0 * ph_arm_b)
        r_elbow_pole = safe_norm(v3(
            0.52 + 0.04 * math.cos(ph_arm),
            0.66 - 0.04 * math.sin(ph_arm),
            -0.54 - 0.03 * math.cos(2.0 * ph_arm_b),
        ))
        l_elbow_pole = safe_norm(v3(
            0.38 - 0.04 * math.cos(ph_arm),
            -0.46 + 0.04 * math.sin(ph_arm),
            -0.80 - 0.03 * math.cos(2.0 * ph_arm_b),
        ))

        # Knee poles track cleanly forward-right (-X) and slightly outward along each lane
        r_knee_pole = safe_norm(v3(-0.92, -0.14 + 0.04 * math.cos(ph_support), 0.16))
        l_knee_pole = safe_norm(v3(-0.88, -0.45 - 0.04 * math.cos(ph_support), 0.16))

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
            arm_mode="rifle_2h",
            rifle_pos=rifle_pos,
            rifle_dir=rifle_dir,
            rifle_up=rifle_up,
            rifle_fore_dist=0.27,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=shrug,
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_blend(rig, wr, "L", l_yaw, l_pitch, l_roll, l_toe_air)
        _apply_smooth_toe_blend(rig, wr, "R", r_yaw, r_pitch, r_roll, r_toe_air)
        prev_wr = wr
        frames.append((hp, wr))

    # Guarantee bit-exact seamless loop closure (0.0 deg loop seam)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    # Clone Trooper armor has no Jedi cloth skirt
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Enforce strict ground contact and extract physical footstep timestamps
    _, fs = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": fs,
    }
    return frames, meta
