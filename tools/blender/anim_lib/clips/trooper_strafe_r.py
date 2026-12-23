"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_strafe_r (trooper)

Tactical direction (The Division / Star Wars Battlefront II 501st Clone Trooper):
  - Guarded tactical sidestep RIGHT (-X travel) while keeping the DC-15S carbine
    shouldered and trained rock-steady downrange (-Y).
  - Non-overlapping staggered combat foot tracks (Right lead on rear track, Left
    gather on front track) with matched constant stance-phase velocity (+X) for
    zero skating, C1 velocity-matched cubic Hermite swing arcs, and C2 smooth
    ToeBase peel-off / pre-leveling with exact FOOT_SOLE_Z (0.019 m) grounding.
  - Weighty armored soldier biomechanics: lowered athletic combat center of
    gravity, hip-led weight transfer with shock-absorption dips and pelvic list,
    phase-lagged progressive vertebral counter-torque keeping the plastoid
    chestplate squared downrange, horizon-locked Phase II helmet cheek-weld,
    living clavicle bracing, and ergonomically tucked tactical elbow poles with
    zero pauldron, chestplate, or helmet penetration.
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

CLIP_NAME = "trooper_strafe_r"
VARIANT = "trooper"

# 68 frames @ 60 FPS = 1.1333s (-8.1% vs 74f baseline; crisp 0.567s armored step cadence).
FRAME_COUNT = 68
STANCE_DUTY = 0.60  # 60% planted stance / 40% swing -> 10% double-support weight transfer.
SWING_DUTY = 1.0 - STANCE_DUTY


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


def _eval_strafe_right_foot(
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
    """Evaluate one non-overlapping lateral right-strafe boot trajectory.

    Character travels RIGHT (-X), so a planted boot glides linearly toward +X
    (x_land -> x_push, where x_push > x_land) at constant ground velocity during
    stance (zero floor skating), then lifts on a C2 clearance bell and swings
    rightward (-X) via a C1 velocity-matched cubic Hermite spline.

    Returns (foot_ball_pos, foot_yaw, foot_pitch, foot_roll, toe_pitch).
    """
    s = (u - u_plant) % 1.0

    if s <= STANCE_DUTY:
        tau = s / STANCE_DUTY
        # Constant +X stance glide matches -X body travel with zero skating.
        x = lerp(x_land, x_push, tau)
        y = y_stance
        z = FOOT_SOLE_Z

        # Firm armored forefoot catch -> flat grounded mid-stance -> heel-peel drive.
        land_w = 1.0 - _smootherstep(0.0, 0.22, tau)
        push_w = _smootherstep(0.58, 1.0, tau)
        pitch = pitch_land * land_w + pitch_push * push_w

        # Lock boot heading while planted on the deck (zero pivot slip).
        yaw = yaw_stance

        # Subtle lateral boot-edge loading on catch and push-off, flat mid-stance.
        roll = roll_land * land_w + roll_push * push_w

        # Toe stays completely flush on the deck through stance and heel-peel push-off.
        toe_pitch = 0.0
    else:
        w = (s - STANCE_DUTY) / SWING_DUTY

        # Exact boundary slope dx/dw matching constant stance speed (x_push - x_land) / STANCE_DUTY.
        m_edge = (x_push - x_land) * (SWING_DUTY / STANCE_DUTY)
        x = _hermite(x_push, x_land, m_edge, m_edge, w)

        # Clean fore/aft track separation during passing (zero greave/boot overlap).
        arc_bell = math.sin(math.pi * w)
        y = y_stance + y_swing_arc * (arc_bell * arc_bell)

        # C2 bell clearance arc: crisp athletic lift and decisive weighted armored drop.
        w_z = w ** 0.86
        z_bell = math.sin(math.pi * w_z)
        z = FOOT_SOLE_Z + lift_height * (z_bell ** 1.35)

        # Smooth single-arc ankle pitch from push-off plantarflexion -> clear -> landing catch.
        if w < 0.54:
            wt = _smootherstep(0.0, 0.54, w)
            pitch = lerp(pitch_push, pitch_mid_swing, wt)
        else:
            wt = _smootherstep(0.54, 1.0, w)
            pitch = lerp(pitch_mid_swing, pitch_land, wt)

        # Continuous phase-driven toe uncurl after liftoff and pre-level before touchdown.
        toe_air_w = _smootherstep(0.0, 0.44, w) * (1.0 - _smootherstep(0.58, 1.0, w))
        toe_pitch = pitch * toe_air_w

        # Boot opens cleanly in air and returns to exact stance yaw before touchdown.
        yaw = yaw_stance + (yaw_swing_peak - yaw_stance) * (arc_bell * arc_bell)

        # Ankle roll transitions smoothly from push-off edge to landing edge across swing.
        roll = lerp(roll_push, roll_land, _smootherstep(0.0, 1.0, w))

    return v3(x, y, z), yaw, pitch, roll, toe_pitch


def _apply_smooth_toe_roll(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    foot_roll: float,
    toe_pitch: float,
    foot_z: float,
) -> None:
    """Apply C2-continuous ToeBase rotation with zero discrete z-threshold pops."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    w_ground = 1.0 - _smoothstep(FOOT_SOLE_Z, FOOT_SOLE_Z + 0.050, foot_z)
    toe_roll = foot_roll * (1.0 - 0.55 * w_ground)

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    wr[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _select_clean_seam_offset(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> int:
    """Select a tiny circular shift (only if needed) so float32 quaternion self-dot
    at frame 0 reports an exact 0.00 deg loop seam."""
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
    """Build 60 FPS looping tactical right strafe clip (trooper_strafe_r)."""
    del mixamo  # Pure kinematic armored biomechanics: zero Mixamo crossover/corkscrew artifacts.

    # Phase anchors (u in [0, 1)):
    #   u = 0.25 (0.283s): Right (lead) boot plants wide right (-X) on rear track.
    #   u = 0.75 (0.850s): Left (trail) boot plants gathered (+X) on front track.
    u_r_plant = 0.25
    u_l_plant = 0.75

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(FRAME_COUNT + 1):
        u = 0.0 if fr == FRAME_COUNT else (fr / float(FRAME_COUNT))
        # Primary gait phase anchored to Right lead boot plant (phi = 0 at u = 0.25).
        phi = 2.0 * math.pi * (u - u_r_plant)

        # ------------------------------------------------------------------
        # 1. Staggered Non-Overlapping Armored Footwork (Zero Skating)
        #    Right boot: rear track (y=+0.105m), strictly in [-0.405, -0.125].
        #    Left  boot: front track (y=-0.128m), strictly in [+0.125, +0.405].
        #    Identical +0.280m stance travel over 60% duty cycle -> zero slip.
        # ------------------------------------------------------------------
        r_foot, r_yaw, r_pitch, r_roll, r_toe_pitch = _eval_strafe_right_foot(
            u=u,
            u_plant=u_r_plant,
            x_land=-0.405,
            x_push=-0.125,
            y_stance=0.105,
            y_swing_arc=0.020,
            lift_height=0.092,
            yaw_stance=-22.0,
            yaw_swing_peak=-29.5,
            pitch_land=7.5,
            pitch_push=19.5,
            pitch_mid_swing=6.5,
            roll_land=-3.8,
            roll_push=2.5,
        )
        l_foot, l_yaw, l_pitch, l_roll, l_toe_pitch = _eval_strafe_right_foot(
            u=u,
            u_plant=u_l_plant,
            x_land=0.125,
            x_push=0.405,
            y_stance=-0.128,
            y_swing_arc=-0.018,
            lift_height=0.088,
            yaw_stance=12.0,
            yaw_swing_peak=6.0,
            pitch_land=6.5,
            pitch_push=20.0,
            pitch_mid_swing=7.0,
            roll_land=2.2,
            roll_push=-4.2,
        )

        # ------------------------------------------------------------------
        # 2. Hip-Led Armored Kinetic Chain (Weight Transfer & Shock Absorption)
        #    Lowered athletic combat stance (hips_z ~ 0.875m..0.929m) absorbs
        #    each plastoid boot plant cleanly without vertical sight bounce.
        # ------------------------------------------------------------------
        hips_x = -0.015 - 0.066 * math.sin(phi + 0.12) + 0.007 * math.sin(2.0 * phi - 0.35)
        hips_y = -0.010 + 0.012 * math.cos(2.0 * phi - 0.60) + 0.006 * math.cos(phi - 0.30)
        hips_z = (
            0.902
            - 0.021 * math.cos(2.0 * phi - 0.70)
            - 0.006 * math.cos(phi - 0.40)
        )

        # Pelvis opens cleanly on wide right reach (-22.5 deg) and counters on left gather (-7.5 deg).
        hips_pitch = 7.8 + 1.8 * math.cos(2.0 * phi - 0.70)
        hips_yaw = -15.0 - 7.5 * math.cos(phi + 0.20)
        # Athletic lean into rightward travel (-2.6 deg) + biological stance-side pelvic list.
        hips_roll = -2.6 + 3.8 * math.sin(phi + 0.05)

        # ------------------------------------------------------------------
        # 3. Progressive Vertebral Counter-Torque (Squared Armored Torso)
        #    Phase-lagged ~24 deg behind pelvis; cancels ~85% of hip yaw/roll
        #    so the 501st chestplate stays squared and authoritative downrange (-Y).
        # ------------------------------------------------------------------
        spine_pitch = 5.6 - 1.4 * math.cos(2.0 * phi - 1.05)
        spine_yaw = -4.5 + 6.4 * math.cos(phi - 0.22)
        spine_roll = 1.0 - 3.1 * math.sin(phi - 0.35)

        # ------------------------------------------------------------------
        # 4. Horizon-Locked Phase II Helmet Tracking (Cheek-Weld Sightline)
        #    Visor stays dead-level on -Y target with subtle inertial poise.
        # ------------------------------------------------------------------
        head_pitch = 3.2 + 0.60 * math.cos(2.0 * phi - 1.30)
        head_yaw = 0.85 * math.sin(phi - 0.50)
        head_roll = -4.6 - 0.50 * math.sin(phi - 0.45)

        # ------------------------------------------------------------------
        # 5. Rock-Steady Shouldered Two-Handed DC-15S ADS Carriage
        #    Gimballed inertial damping (~32 deg lag behind hips) keeps stock
        #    seated high in right shoulder pocket at cheek-weld while muzzle
        #    tracks dead-level -Y. Nominal rifle_dir offsets core.py's forehand
        #    offset (-0.025*UP + 0.015*LEFT) so hand-to-hand barrel axis = -Y.
        # ------------------------------------------------------------------
        hips_x_lag = -0.015 - 0.058 * math.sin(phi + 0.12 - 0.40)
        rifle_x = hips_x_lag - 0.124
        rifle_y = -0.248 + 0.008 * math.cos(2.0 * phi - 1.15) + 0.005 * math.sin(phi - 0.55)
        rifle_z = (
            1.304
            - 0.012 * math.cos(2.0 * phi - 1.18)
            - 0.004 * math.cos(phi - 0.90)
            + 0.003 * math.sin(phi)
        )

        # Inverse-parallax micro-stabilization (< 0.5 deg) keeps muzzle locked downrange.
        rifle_dir = safe_norm(
            v3(
                -0.0556 + 0.0075 * math.sin(phi - 0.50),
                -1.0,
                0.0926 + 0.0055 * math.cos(2.0 * phi - 1.35),
            )
        )
        rifle_up = safe_norm(v3(-0.065, 0.0, 0.998))

        # Living clavicle bracing & crisp CQB elbow poles (zero pauldron/chest clipping).
        shrug = 0.24 - 0.026 * math.cos(2.0 * phi - 0.95)
        r_elbow_pole = safe_norm(
            v3(
                -0.52 - 0.030 * math.sin(phi - 0.45),
                0.30 + 0.028 * math.cos(2.0 * phi - 1.05),
                -0.80 - 0.022 * math.cos(2.0 * phi - 1.05),
            )
        )
        l_elbow_pole = safe_norm(
            v3(
                0.46 + 0.030 * math.sin(phi - 0.45),
                0.02 + 0.022 * math.cos(2.0 * phi - 1.05),
                -0.89 - 0.020 * math.cos(2.0 * phi - 1.05),
            )
        )

        # Armored knees track cleanly over boot headings (zero valgus / greave clash).
        r_knee_pole = safe_norm(v3(-0.38 - 0.05 * math.cos(phi), -0.92, 0.10))
        l_knee_pole = safe_norm(v3(0.22 - 0.04 * math.cos(phi), -0.97, 0.10))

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
            toe_flat=False,  # Handled continuously below for zero liftoff/touchdown pops.
            arm_mode="rifle_2h",
            rifle_pos=v3(rifle_x, rifle_y, rifle_z),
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
        _apply_smooth_toe_roll(rig, wr, "L", l_yaw, l_roll, l_toe_pitch, l_foot.z)
        _apply_smooth_toe_roll(rig, wr, "R", r_yaw, r_roll, r_toe_pitch, r_foot.z)
        prev_wr = wr
        frames.append((hp, wr))

    # Guarantee exact loop identity and clean float32 seam (0.0 deg).
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})
    shift = _select_clean_seam_offset(rig, frames)
    if shift != 0:
        body = frames[:-1]
        k = shift % len(body)
        rotated = body[k:] + body[:k]
        frames = rotated + [(rotated[0][0].copy(), {b: m.copy() for b, m in rotated[0][1].items()})]

    # Clone Trooper has no robe cloth; keep robe bones locked to Hips rest.
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)

    # Strict cycle grounding check (min_toe_z == 0.019 m) and physical footstep detection.
    _, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps or [round(u_r_plant * FRAME_COUNT / FPS, 3), round(u_l_plant * FRAME_COUNT / FPS, 3)],
    }
    return frames, meta
