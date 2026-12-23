"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_move_l (trooper)
Tactical Division / Battlefront II crouched low-cover lateral move LEFT (+X)
for the 501st Phase II Clone Trooper carrying the DC-15S blaster carbine.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FWD,
    LEFT,
    UP,
    MixamoCache,
    RigInfo,
    char_rot_matrix,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_low_move_l"
VARIANT = "trooper"

# Cycle length: 52 frames (0.8667s at 60 FPS), matching baseline cadence.
CYCLE_FRAMES = 52


def _eval_periodic_pchip(
    knots: Sequence[Tuple[float, float]],
    u: float,
) -> float:
    """Evaluate a C1-smooth periodic Fritsch-Carlson monotone cubic Hermite spline.

    Parameters
    ----------
    knots:
        Ordered sequence of (phase_in_0_to_1, value) pairs with knots[0][0] == 0.0,
        knots[-1][0] == 1.0, and knots[-1][1] == knots[0][1].
    u:
        Normalized periodic phase (wrapped into [0, 1)).
    """
    u = u % 1.0
    n = len(knots) - 1
    xs = [k[0] for k in knots]
    ys = [k[1] for k in knots]

    hs = [xs[i + 1] - xs[i] for i in range(n)]
    ds = [(ys[i + 1] - ys[i]) / hs[i] for i in range(n)]

    # Periodic Fritsch-Carlson monotone tangents (guarantees zero floor overshoot!)
    ms = [0.0] * (n + 1)
    for i in range(n):
        d_prev = ds[(i - 1) % n]
        d_next = ds[i]
        if d_prev * d_next <= 0.0:
            ms[i] = 0.0
        else:
            h_prev = hs[(i - 1) % n]
            h_next = hs[i]
            w1 = 2.0 * h_next + h_prev
            w2 = h_next + 2.0 * h_prev
            ms[i] = (w1 + w2) / (w1 / d_prev + w2 / d_next)
    ms[n] = ms[0]

    seg = n - 1
    for i in range(n):
        if xs[i] <= u < xs[i + 1]:
            seg = i
            break

    h = hs[seg]
    t = (u - xs[seg]) / h
    t2 = t * t
    t3 = t2 * t

    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2

    return h00 * ys[seg] + h10 * h * ms[seg] + h01 * ys[seg + 1] + h11 * h * ms[seg + 1]


# ---------------------------------------------------------------------------
# Periodic Gait Spline Knots (s = 0.0 is grounded touchdown / plant)
# Stance: [0.00, 0.56] (56% duty factor -> 6% double-support weight transfer)
# Swing:  [0.56, 1.00] (44% compact low-cover forward recovery toward +X)
# ---------------------------------------------------------------------------
_FOOT_X_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.270),   # Grounded touchdown ahead of CoM
    (0.14, 0.165),   # Constant-speed early stance pull-back
    (0.28, 0.060),   # Mid-stance directly beneath CoM
    (0.42, -0.045),  # Late stance driving hips toward +X
    (0.56, -0.150),  # Toe-off release
    (0.61, -0.165),  # Smooth rear follow-through (zero velocity kink)
    (0.78, 0.060),   # Passing apex at peak forward swing velocity
    (0.95, 0.282),   # Slight reach apex before pre-contact pawback
    (1.00, 0.270),   # Seamless periodic wrap to touchdown
)

_FOOT_Z_OFF_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.000),   # Planted flush on floor
    (0.28, 0.000),   # Flat mid-stance
    (0.56, 0.000),   # Toe-off lift initiation
    (0.60, 0.014),   # Strictly below 0.025m toe_flat threshold as pitch hits 0 deg
    (0.69, 0.062),   # Smooth swing rise
    (0.79, 0.084),   # Compact low-cover clearance apex
    (0.89, 0.064),   # Carrying briskly into late swing
    (0.94, 0.042),   # Poised above contact band before decisive strike
    (0.975, 0.014),  # Weighty boot drop into grounded plant
    (1.00, 0.000),   # Grounded plant
)

_FOOT_PITCH_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.0),     # Stable flat midfoot tactical plant
    (0.34, 0.0),     # Full weight-bearing flat stance
    (0.44, 9.5),     # Heel begins rolling up on ball of foot
    (0.51, 19.5),    # Peak push-off heel lift (toe stays flat on floor!)
    (0.56, 10.0),    # Ankle relaxes cleanly into lift-off
    (0.60, 0.0),     # Reaches 0 deg BEFORE foot_z crosses FOOT_SOLE_Z + 0.025
    (0.72, -5.0),    # Subtle swing dorsiflexion for crisp boot clearance
    (0.86, -3.5),    # Poised ankle angle approaching strike
    (0.94, 0.0),     # Level sole prior to contact (zero toe_flat discontinuity)
    (1.00, 0.0),
)

_FOOT_Y_ARC_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.000),
    (0.56, 0.000),
    (0.78, 0.020),   # Clean outward swing clearance prevents inner-boot clipping
    (1.00, 0.000),
)

_FOOT_YAW_MOD_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 2.0),
    (0.28, 0.0),
    (0.54, -4.5),
    (0.78, 3.0),
    (1.00, 2.0),
)

_FOOT_ROLL_KNOTS: Tuple[Tuple[float, float], ...] = (
    (0.00, 0.0),
    (0.52, 0.0),
    (0.76, 2.0),
    (0.96, 0.0),
    (1.00, 0.0),
)


def _compute_spine2_frame(
    rig: RigInfo,
    hips_pos: Vector,
    hips_rot: Tuple[float, float, float],
    spine_rot: Tuple[float, float, float],
) -> Tuple[Vector, Matrix]:
    """Compute exact Spine2 world position and cumulative delta rotation via FK.

    Matches solve_pose_spec's spine chain distribution (0.28 / 0.34 / 0.38) so
    the DC-15S carbine and elbow poles track the live chestplate with zero clip.
    """
    R_cum = char_rot_matrix(*hips_rot)
    R_hips_w = R_cum @ rig.rest_R["Hips"]
    p_spine = hips_pos + R_hips_w @ rig.local_head_offset["Spine"]

    sp, sy, sr = spine_rot
    R_cum = R_cum @ char_rot_matrix(sp * 0.28, sy * 0.28, sr * 0.28)
    R_sp_w = R_cum @ rig.rest_R["Spine"]
    p_spine1 = p_spine + R_sp_w @ rig.local_head_offset["Spine1"]

    R_cum = R_cum @ char_rot_matrix(sp * 0.34, sy * 0.34, sr * 0.34)
    R_sp1_w = R_cum @ rig.rest_R["Spine1"]
    p_spine2 = p_spine1 + R_sp1_w @ rig.local_head_offset["Spine2"]

    R_cum = R_cum @ char_rot_matrix(sp * 0.38, sy * 0.38, sr * 0.38)
    return p_spine2, R_cum


def _make_cover_low_move_l_spec(rig: RigInfo, u: float) -> dict:
    """Build one frame pose spec at normalized cycle phase u in [0, 1).

    Phase layout:
      - u = 0.00: Right mid-stance, Left mid-swing passing
      - u = 0.22: Left foot plants ahead (+X), brief double support [0.22..0.28]
      - u = 0.50: Left mid-stance, Right mid-swing passing
      - u = 0.72: Right foot plants ahead (+X), brief double support [0.72..0.78]
    """
    tau = 2.0 * math.pi

    # Foot phases: Left lands at u = 0.22, Right lands at u = 0.72
    s_l = (u + 0.78) % 1.0
    s_r = (u + 0.28) % 1.0

    # 1. Pelvis / Hips kinematics (tight, constant-height low-cover glide)
    # Double-frequency vertical wave peaks softly at mid-stance (u=0.02, 0.52)
    # and absorbs weight ~3 frames after each plant (u=0.27, 0.77).
    vert_wave = math.cos(2.0 * tau * (u - 0.02))
    hips_z = 0.514 + 0.013 * vert_wave

    # Subtle propulsion surge (+X) and lateral weight shift over stance foot (+Y=L, -Y=R)
    hips_x = 0.018 * math.sin(2.0 * tau * (u - 0.04))
    lat_shift = math.cos(tau * (u - 0.50))
    hips_y = 0.058 + 0.024 * lat_shift
    hips_pos = v3(hips_x, hips_y, hips_z)

    # Hip yaw advances the reaching leg toward +X; hip roll hugs right side toward cover (-Y)
    # Slight forward pelvic tilt on mid-stance peak actively cancels helmet bob!
    hips_pitch = 22.5 + 1.0 * vert_wave
    hips_yaw = 69.0 - 5.8 * math.cos(tau * (u - 0.20))
    hips_roll = -5.5 + 2.8 * math.cos(tau * u)
    hips_rot = (hips_pitch, hips_yaw, hips_roll)

    # 2. Progressive vertebral counter-torque (lagging pelvis by ~25 deg phase)
    # Spine pitch counter-compensates hip bob so helmet crest stays flat (<1 cm) under cover.
    # Right shoulder stays braced tightly back/in toward the cover plane (-Y).
    spine_pitch = 23.0 + 3.2 * math.cos(2.0 * tau * (u - 0.03))
    spine_yaw = 10.0 + 5.2 * math.cos(tau * (u - 0.27))
    spine_roll = -4.2 - 2.4 * math.cos(tau * (u - 0.06))
    spine_rot = (spine_pitch, spine_yaw, spine_roll)

    # 3. Level horizon-locked helmet tracking down the left cover corridor
    head_pitch = 10.5 - 0.8 * math.cos(2.0 * tau * (u - 0.08))
    head_yaw = 73.5 + 2.4 * math.sin(tau * (u - 0.12))
    head_roll = -2.2 + 0.8 * math.sin(tau * u)
    head_rot = (head_pitch, head_yaw, head_roll)

    # 4. Grounded alternating boots in sleek parallel lanes (zero leg crossing / frog splay)
    # LeftUpLeg tracks outer lane (+Y); RightUpLeg tracks cover-side lane (-Y).
    lx = _eval_periodic_pchip(_FOOT_X_KNOTS, s_l)
    lz = FOOT_SOLE_Z + _eval_periodic_pchip(_FOOT_Z_OFF_KNOTS, s_l)
    ly = 0.152 + _eval_periodic_pchip(_FOOT_Y_ARC_KNOTS, s_l)
    l_pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s_l)
    l_yaw = 77.0 + _eval_periodic_pchip(_FOOT_YAW_MOD_KNOTS, s_l)
    l_roll = _eval_periodic_pchip(_FOOT_ROLL_KNOTS, s_l)

    rx = _eval_periodic_pchip(_FOOT_X_KNOTS, s_r)
    rz = FOOT_SOLE_Z + _eval_periodic_pchip(_FOOT_Z_OFF_KNOTS, s_r)
    ry = -0.052 - _eval_periodic_pchip(_FOOT_Y_ARC_KNOTS, s_r)
    r_pitch = _eval_periodic_pchip(_FOOT_PITCH_KNOTS, s_r)
    r_yaw = 69.0 + _eval_periodic_pchip(_FOOT_YAW_MOD_KNOTS, s_r)
    r_roll = -_eval_periodic_pchip(_FOOT_ROLL_KNOTS, s_r)

    # Sleek athletic knee tracking aligned directly over each boot
    l_knee_pole = safe_norm(v3(0.98, 0.11, 0.16))
    r_knee_pole = safe_norm(v3(0.95, -0.25, 0.16))

    # 5. Live chest-coupled DC-15S tucked tight across chestplate (below cover line & clear of knees)
    p_spine2, R_sp2_delta = _compute_spine2_frame(rig, hips_pos, hips_rot, spine_rot)
    t_fwd_3d = R_sp2_delta @ FWD
    h_fwd = safe_norm(v3(t_fwd_3d.x, t_fwd_3d.y, 0.0), LEFT)
    h_left = safe_norm(UP.cross(h_fwd), v3(0.0, 1.0, 0.0))
    h_right = -h_left

    # Subtle weighted carbine inertia lagging foot-plant absorption by ~25 deg
    wpn_bob_z = 0.007 * math.cos(2.0 * tau * (u - 0.09))
    wpn_sway_lat = 0.009 * math.cos(tau * (u - 0.57))
    wpn_pitch_mod = 0.018 * math.cos(2.0 * tau * (u - 0.10))

    # Compact low-cover port-arms carry: right hand clears right pectoral & front knee cleanly;
    # barrel sweeps across chestplate below helmet crest with crisp 3/4 silhouette.
    rifle_pos = (
        p_spine2
        + h_fwd * 0.245
        + h_right * 0.095
        + h_left * wpn_sway_lat
        + UP * (0.008 + wpn_bob_z)
    )
    rifle_dir = safe_norm(
        h_fwd * 0.65 + h_left * 0.69 + UP * (0.32 + wpn_pitch_mod)
    )

    # Torso-aligned crisp elbow poles: right elbow braced back-right along flank so RightForeArm
    # enters the pistol grip at a natural anatomical angle (keeps twist projection >> 0.20, zero flip!).
    r_elbow_pole = safe_norm(-h_fwd * 0.62 + h_right * 0.58 - UP * 0.53)
    l_elbow_pole = safe_norm(-h_fwd * 0.24 + h_left * 0.42 - UP * 0.87)

    # Subtle clavicle bracing on foot-plant weight absorption
    shrug = 0.24 - 0.025 * vert_wave

    return make_pose(
        hips_pos=hips_pos,
        hips_rot=hips_rot,
        spine_rot=spine_rot,
        head_rot=head_rot,
        head_world_lock=True,
        l_foot=v3(lx, ly, lz),
        l_foot_yaw=l_yaw,
        l_foot_pitch=l_pitch,
        l_foot_roll=l_roll,
        l_knee_pole=l_knee_pole,
        r_foot=v3(rx, ry, rz),
        r_foot_yaw=r_yaw,
        r_foot_pitch=r_pitch,
        r_foot_roll=r_roll,
        r_knee_pole=r_knee_pole,
        toe_flat=True,
        arm_mode="rifle_2h",
        rifle_pos=rifle_pos,
        rifle_dir=rifle_dir,
        rifle_up=UP.copy(),
        rifle_fore_dist=0.27,
        r_elbow_pole=r_elbow_pole,
        l_elbow_pole=l_elbow_pole,
        shrug=shrug,
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )


def build(
    rig: RigInfo, mixamo: MixamoCache
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping low-cover left-move animation for 501st Clone Trooper."""
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    for fr in range(CYCLE_FRAMES):
        u = fr / float(CYCLE_FRAMES)
        spec = _make_cover_low_move_l_spec(rig, u)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Exact periodic loop closure (frame N identical to frame 0)
    frames.append(
        (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})
    )

    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    _, footsteps = ground_clip_feet(rig, frames, mode="min_floor")

    # Enforce bit-identical end-frame after grounding
    frames[-1] = (
        frames[0][0].copy(),
        {k: v.copy() for k, v in frames[0][1].items()},
    )

    return frames, {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
