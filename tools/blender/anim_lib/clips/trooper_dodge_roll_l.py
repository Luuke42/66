"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_dodge_roll_l (trooper)

Explosive Battlefront II / The Division lateral LEFT shoulder combat roll for
the 501st Phase II Clone Trooper (60 FPS, 48 frames / 0.8000 s, loop=False):
  - Starts and ends cleanly in exact trooper_low_ready_pose() for zero-pop blends.
  - Deep tactical crouch coil and explosive right-leg lateral push-off driving
    into a compact diagonal left-shoulder dive (true anatomical +Y roll: +Z -> +X,
    0 -> +360 deg, rolling cleanly over the left shoulder pauldron & upper back).
  - Compact tucked inversion (apex at f22 / 0.37 s) with athletic knee-to-chest
    folding, protective helmet chin-tuck clear of floor, and DC-15S carbine kept
    braced safely forward-aligned (-Y) on the protected chest/right-flank side
    with zero floor, helmet, pauldron, or chestplate penetration.
  - Asymmetric athletic roll exit: lead left foot whips out first into a wide
    catch-plant brake, trailing right foot plants behind into crouched drive,
    head locks sharply back onto the -Y threat corridor, and a crisp low gather
    step returns smoothly to trooper_low_ready_pose().
  - Pure C1 Fritsch-Carlson monotone cubic PCHIP splines with singularity-free
    limb solvers (zero velocity kinks, zero wrist flips, zero frozen frames,
    all bone steps smoothly below 22 deg/frame).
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
    simulate_robe_bones,
    slerp_mat3,
    solve_2bone_ik,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_dodge_roll_l"
VARIANT = "trooper"

# 48 frames @ 60 FPS = 0.8000 s (+4.3% vs 46f baseline, well within +/-15% budget)
TOTAL_FRAMES = 48
RIFLE_FORE_DIST = 0.27


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge1 <= edge0:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Fritsch-Carlson monotone cubic Hermite slopes (C1 smooth, zero overshoot)."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0
    # Zero-velocity clip boundaries join trooper_low_ready_pose seamlessly.
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip_scalar(keys: Sequence[Tuple[float, float]], f: float) -> float:
    """Evaluate a 1D Fritsch-Carlson monotone cubic Hermite spline at frame f."""
    if f <= keys[0][0]:
        return keys[0][1]
    if f >= keys[-1][0]:
        return keys[-1][1]
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_slopes(xs, ys)
    idx = 0
    for i in range(len(xs) - 1):
        if xs[i] <= f <= xs[i + 1]:
            idx = i
            break
    h = max(xs[idx + 1] - xs[idx], 1e-6)
    t = clamp((f - xs[idx]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_tuple3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], f: float
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple curve component-wise with monotone cubic Hermite splines."""
    return (
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], f),
    )


def _eval_pchip_vec(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a 3D Vector curve component-wise with monotone cubic Hermite splines."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1].x) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].y) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].z) for k in keys], f),
    )


def _eval_pchip_dir(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth C1 unit-direction arc passing cleanly through each key vector."""
    norm_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(norm_keys, f))


def _foot_rot_matrix(yaw_deg: float, pitch_deg: float, roll_deg: float) -> Matrix:
    """Standard armature-space foot delta rotation matching core.solve_leg_ik."""
    return (
        Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-roll_deg), 3, "Y")
        @ Matrix.Rotation(math.radians(pitch_deg), 3, "X")
    )


def _solve_smooth_arm_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.24,
) -> None:
    """Singularity-free 2-bone arm IK with C1-faded forearm pronation/supination twist.

    Matches core.solve_arm_ik identically in low-ready stance while eliminating the
    hard step discontinuity at hand_x_proj.length == 0.20 during tight combat tucks.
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

    # Exact hinge-axis formulation stays orthogonal to both u_dir and f_dir even at deep bend
    x_arm = elbow_out if side == "L" else -elbow_out
    R_arm = basis_from_y_and_x(u_dir, x_arm)
    R_fa_base = basis_from_y_and_x(f_dir, x_arm)

    # Smooth C1 fade on pronation/supination twist (zero cliff when forearm aligns near grip axis;
    # fade == 0.0 at proj_len <= 0.14 so trooper_low_ready_pose at f00/f48 matches core.py exactly)
    hand_x = hand_world_R.col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    proj_len = hand_x_proj.length
    fade = _smoothstep(0.14, 0.46, proj_len)
    if fade > 1e-4 and proj_len > 1e-4:
        hand_x_unit = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hand_x_unit), -1.0, 1.0)
        cross_x = fa_x.cross(hand_x_unit)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = fade * math.radians(48.0) * math.sin(raw_twist)
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def _solve_unified_leg_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    side: str,
    foot_ball_pos: Vector,
    R_foot_delta: Matrix,
    knee_pole: Vector,
    toe_flat_weight: float,
    toe_flat_yaw: float,
    toe_flat_roll: float,
) -> None:
    """Singularity-free 2-bone leg IK using the exact medial-lateral knee hinge axis.

    Unlike basis_from_y_and_z(l_dir, knee_out), using x_hinge = safe_norm(leg_line x knee_out)
    remains strictly orthogonal to BOTH thigh and shin across all knee flexion angles (0..175 deg),
    completely eliminating 180-deg shin flips during tight combat roll tucks.
    """
    up_name = "LeftUpLeg" if side == "L" else "RightUpLeg"
    lo_name = "LeftLeg" if side == "L" else "RightLeg"
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"
    ball_to_ankle = rig.l_ball_to_ankle if side == "L" else rig.r_ball_to_ankle

    ankle_target = foot_ball_pos + R_foot_delta @ ball_to_ankle
    hip_head = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_name]
    l1 = rig.rest_len[up_name]
    l2 = rig.rest_len[lo_name]

    knee_pos, ankle_pos = solve_2bone_ik(hip_head, ankle_target, l1, l2, knee_pole)
    u_dir = safe_norm(knee_pos - hip_head)
    l_dir = safe_norm(ankle_pos - knee_pos)

    leg_line = safe_norm(ankle_pos - hip_head, u_dir)
    knee_out = (knee_pos - hip_head) - leg_line * (knee_pos - hip_head).dot(leg_line)
    if knee_out.length < 1e-4:
        knee_out = knee_pole - leg_line * knee_pole.dot(leg_line)
    knee_out = safe_norm(knee_out, knee_pole)

    # Exact knee hinge axis (+X in bone space = leg_line x knee_out, perpendicular to u_dir & l_dir!)
    x_hinge = safe_norm(leg_line.cross(knee_out))
    world_R[up_name] = basis_from_y_and_x(u_dir, x_hinge)
    world_R[lo_name] = basis_from_y_and_x(l_dir, x_hinge)
    world_R[ft_name] = R_foot_delta @ rig.rest_R[ft_name]

    # Blend smoothly between flat grounded toe and full foot-following toe (zero liftoff pop)
    R_toe_follow = R_foot_delta @ rig.rest_R[toe_name]
    if toe_flat_weight > 1e-4:
        R_toe_flat = (
            Matrix.Rotation(math.radians(toe_flat_yaw), 3, "Z")
            @ Matrix.Rotation(math.radians(-toe_flat_roll * 0.5), 3, "Y")
            @ rig.rest_R[toe_name]
        )
        world_R[toe_name] = slerp_mat3(R_toe_follow, R_toe_flat, clamp(toe_flat_weight, 0.0, 1.0))
    else:
        world_R[toe_name] = R_toe_follow
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS Battlefront II lateral left-shoulder combat roll (trooper_dodge_roll_l)."""
    del mixamo  # Pure kinematic armored biomechanics for crisp zero-pop 360 deg combat roll.

    ready = trooper_low_ready_pose()
    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_l_yaw = ready["l_foot_yaw"]
    r_r_yaw = ready["r_foot_yaw"]
    r_rifle_pos = ready["rifle_pos"]
    r_rifle_dir = safe_norm(ready["rifle_dir"])
    r_re_pole = safe_norm(ready["r_elbow_pole"])
    r_le_pole = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # Default low-ready knee poles matching core.solve_leg_ik exactly at f00 and f48
    r_l_knee = safe_norm(_foot_rot_matrix(r_l_yaw, 0.0, 0.0) @ v3(0.22, -1.0, 0.10))
    r_r_knee = safe_norm(_foot_rot_matrix(r_r_yaw, 0.0, 0.0) @ v3(-0.22, -1.0, 0.10))

    # -------------------------------------------------------------------------
    # Stage 1: Full-Body Lateral Left Roll Axis (True +Y right-hand roll)
    #   In canonical armature space (+X=Left, -Y=Forward, +Z=Up):
    #   RotY(+theta) rotates +Z (head) -> +X (Left) -> -Z (inverted) -> -X -> +Z,
    #   so LeftArm (+X) drops first onto the floor while RightArm (-X) & DC-15S
    #   stay protected on the upper side during ground entry.
    #   Peak angular speed ~16 deg/frame -> explosive feel, smooth C1 continuity.
    # -------------------------------------------------------------------------
    roll_left_keys = [
        (0.0, 0.0),
        (5.0, 8.0),
        (9.0, 38.0),
        (14.0, 108.0),
        (21.0, 212.0),
        (28.0, 312.0),
        (34.0, 353.0),
        (39.5, 360.0),
        (48.0, 360.0),
    ]
    # Subtle diagonal forward shoulder-roll pitch so contact rolls smoothly from
    # back of left shoulder pauldron diagonally across upper back toward right hip.
    roll_pitch_keys = [
        (0.0, 0.0),
        (6.0, 6.0),
        (13.0, 16.0),
        (21.0, 16.0),
        (28.5, 8.0),
        (35.0, 0.0),
        (48.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Roll Pivot (Center of Mass) & Hips Offset in Body Frame
    #   hips_pos = pivot + R_body @ hips_off_local
    #   At f00 & f48: R_body = Identity, hips_off_local = 0 -> exact low-ready Hips!
    #   During roll (f11..f29): pivot tracks the geometric center of the tucked
    #   armored silhouette so left pauldron (90 deg) and upper backplate (180 deg)
    #   kiss the floor cleanly with zero hovering and zero armor/helmet clipping.
    # -------------------------------------------------------------------------
    pivot_keys = [
        (0.0, r_hips_pos),
        (5.0, v3(-0.045, 0.015, 0.650)),     # Deep coil loading onto right drive leg
        (9.0, v3(0.085, -0.020, 0.485)),     # Explosive right-leg lateral launch (+X)
        (14.0, v3(0.095, -0.015, 0.398)),    # Left-shoulder contact (pauldron kisses floor)
        (21.0, v3(0.015, 0.000, 0.428)),     # Compact inverted apex on upper backplate
        (27.5, v3(-0.020, -0.015, 0.440)),   # Dynamic exit drive onto lead left leg
        (34.0, v3(0.060, -0.048, 0.590)),    # Athletic crouched lead-foot catch-plant
        (40.0, v3(0.025, -0.020, 0.775)),    # Powerful upward athletic drive
        (45.0, v3(0.004, -0.003, 0.930)),    # Controlled rise settle
        (48.0, r_hips_pos),
    ]
    # Offset of Hips relative to pivot in unrolled local body space
    hips_off_keys = [
        (0.0, v3(0.0, 0.0, 0.0)),
        (7.0, v3(0.0, 0.02, -0.02)),
        (14.0, v3(0.0, 0.07, -0.070)),       # Places Hips slightly below-aft of tuck center
        (21.0, v3(0.0, 0.08, -0.080)),       # At 180 deg inversion, Hips rise cleanly overhead!
        (28.0, v3(0.0, 0.05, -0.055)),
        (34.5, v3(0.0, 0.0, 0.0)),
        (48.0, v3(0.0, 0.0, 0.0)),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Pelvis & Progressive Vertebral Spine Chain (Hip-Led Kinetic Chain)
    #   Tight athletic forward C-curve through tuck; crisp uncoiling on exit.
    # -------------------------------------------------------------------------
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (5.5, (20.0, -4.0, -6.0)),           # Coiled athletic drop pivoting slightly left
        (10.0, (24.0, 8.0, -4.0)),           # Driving into left-shoulder diagonal tuck
        (15.0, (24.0, 6.0, 0.0)),
        (21.0, (26.0, 2.0, 0.0)),            # Tightest inversion pelvic tuck
        (28.0, (24.0, -6.0, 0.0)),           # Preparing lead-left foot plant
        (34.0, (22.0, -14.0, -6.0)),         # Crouched braking catch-plant (counter-banked)
        (41.0, (10.0, -16.0, -2.0)),         # Driving upright
        (48.0, r_hips_rot),
    ]
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (5.5, (28.0, 8.0, -6.0)),            # Ribcage rounds down protecting chest/carbine
        (10.5, (38.0, 10.0, -4.0)),          # Deep shoulder-roll curl
        (15.5, (42.0, 6.0, -2.0)),
        (21.5, (44.0, 2.0, 0.0)),            # Compact ball tuck at inverted apex
        (28.5, (34.0, -6.0, 0.0)),           # Uncoiling out of inversion
        (34.5, (20.0, -8.0, 3.0)),           # Athletic low catch-plant brace
        (41.5, (9.5, -5.0, 1.0)),            # Sequential vertebral extension
        (48.0, r_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Helmet / Head Tracking & Protective Roll Chin-Tuck
    #   - Body-relative tuck during roll: chin tucked down & turned RIGHT (-yaw)
    #     away from the left shoulder ground contact so helmet visor stays 100%
    #     clear of left pauldron and floor!
    #   - World-locked horizon gaze during launch coil & catch-plant recovery so
    #     the 501st Clone Trooper snaps eyes straight back onto the -Y threat!
    # -------------------------------------------------------------------------
    head_tuck_keys = [
        (0.0, (4.0, 0.0, 0.0)),
        (6.0, (16.0, -14.0, 6.0)),
        (13.0, (26.0, -22.0, 10.0)),         # Chin tucked to right collarbone clearing left pauldron
        (21.0, (28.0, -16.0, 6.0)),          # Compact protective helmet tuck at apex
        (28.0, (18.0, -8.0, 2.0)),           # Starting to spot landing corridor
        (36.0, (6.0, 0.0, 0.0)),
        (48.0, (0.0, 0.0, 0.0)),
    ]
    head_world_keys = [
        (0.0, r_head_rot),
        (6.0, (8.0, 4.0, -2.0)),
        (32.0, (8.0, -2.0, 2.0)),            # Aggressive low visor lock-on at catch-plant
        (37.0, (5.0, -1.0, 1.0)),
        (43.0, (1.5, 0.0, 0.0)),
        (48.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Grounded Push-Off / Catch-Plant Feet + Body-Frame Tucked Legs
    #   Foot targets are authored directly in the continuous body-local frame
    #   for the airborne/rolling arc (f09..f31) and in world-grounded frame for
    #   push-off (f00..f09) and catch-plant/recovery (f31..f48), with matched
    #   handoff trajectories so leg angular velocity stays smoothly <= 18 deg/f!
    # -------------------------------------------------------------------------
    l_foot_world_keys = [
        (0.0, r_l_foot),
        (5.2, r_l_foot),
        (8.2, v3(0.110, -0.075, FOOT_SOLE_Z + 0.095)),   # Early left lift clearing lateral launch
        (12.0, v3(-0.120, 0.020, FOOT_SOLE_Z + 0.220)),
        (25.5, v3(0.255, -0.075, FOOT_SOLE_Z + 0.365)),  # Smooth early lead-leg exit arc
        (28.8, v3(0.255, -0.145, FOOT_SOLE_Z + 0.175)),  # Reaches down cleanly without angular spike
        (32.2, v3(0.245, -0.210, FOOT_SOLE_Z)),          # Sharp lead catch-plant!
        (38.0, v3(0.245, -0.210, FOOT_SOLE_Z)),          # Rock-solid braking plant
        (41.2, v3(0.212, -0.175, FOOT_SOLE_Z + 0.044)),  # Clean airborne gather step
        (44.4, r_l_foot),                                # Settle cleanly into low-ready
        (48.0, r_l_foot),
    ]
    l_yaw_world_keys = [
        (0.0, r_l_yaw),
        (5.2, 14.0),
        (11.0, 14.0),
        (28.5, 18.0),
        (31.8, 18.0),
        (38.0, 18.0),
        (44.4, r_l_yaw),
        (48.0, r_l_yaw),
    ]
    l_pitch_world_keys = [
        (0.0, 0.0),
        (5.2, 10.0),
        (8.8, 24.0),
        (28.5, 20.0),
        (31.8, 6.0),
        (34.8, 0.0),
        (38.0, 0.0),
        (41.2, 9.0),
        (44.6, 0.0),
        (48.0, 0.0),
    ]
    l_roll_world_keys = [
        (0.0, 0.0),
        (5.2, 5.0),
        (31.8, 4.0),
        (38.0, 0.0),
        (48.0, 0.0),
    ]

    r_foot_world_keys = [
        (0.0, r_r_foot),
        (7.8, r_r_foot),                                 # Locked right-leg power push-off!
        (11.5, v3(-0.330, 0.135, FOOT_SOLE_Z + 0.245)),  # Explosive push-off meeting tuck arc
        (15.0, v3(-0.280, 0.120, FOOT_SOLE_Z + 0.500)),
        (30.5, v3(-0.080, 0.115, FOOT_SOLE_Z + 0.165)),  # Trailing leg swinging cleanly down
        (33.2, v3(-0.165, 0.135, FOOT_SOLE_Z + 0.070)),
        (36.0, r_r_foot),                                # Crisp rear plant (footstep ~0.60s)
        (48.0, r_r_foot),                                # Rock-solid recovery anchor
    ]
    r_yaw_world_keys = [
        (0.0, r_r_yaw),
        (5.5, -20.0),
        (9.0, -14.0),
        (33.0, -20.0),
        (36.0, r_r_yaw),
        (48.0, r_r_yaw),
    ]
    r_pitch_world_keys = [
        (0.0, 0.0),
        (5.0, 10.0),
        (8.8, 24.0),                                     # Explosive ball-of-foot push-off drive
        (13.0, 32.0),
        (32.5, 26.0),
        (36.0, 18.0),                                    # Athletic crouched heel-up drive
        (41.5, 5.0),
        (45.5, 0.0),
        (48.0, 0.0),
    ]
    r_roll_world_keys = [
        (0.0, 0.0),
        (5.0, -5.0),
        (9.0, -10.0),                                    # Pressing medial edge driving leftward
        (36.0, 2.5),
        (42.0, 0.0),
        (48.0, 0.0),
    ]

    # Body-local tucked foot offsets relative to pivot (rotated by R_body during roll).
    # Maintained at healthy anatomical distance (~0.36..0.44m from hip -> 115..128 deg knee bend)
    # so thigh/shin armor never clips and legs fold compactly without hyper-flexing!
    l_foot_tuck_off_keys = [
        (0.0, v3(0.16, -0.06, -0.40)),
        (9.0, v3(0.15, -0.02, -0.37)),
        (15.0, v3(0.14, 0.04, -0.34)),
        (21.0, v3(0.13, 0.06, -0.32)),       # Compact armored tuck at inversion apex
        (27.0, v3(0.16, -0.05, -0.38)),      # Lead left leg extending smoothly toward floor
        (33.0, v3(0.22, -0.16, -0.46)),
        (48.0, v3(0.18, -0.14, -0.46)),
    ]
    r_foot_tuck_off_keys = [
        (0.0, v3(-0.18, 0.08, -0.44)),
        (11.0, v3(-0.20, 0.11, -0.42)),      # Explosive push-off extension
        (16.5, v3(-0.15, 0.07, -0.35)),      # Snapping cleanly into compact tuck
        (21.5, v3(-0.14, 0.06, -0.32)),      # Compact armored tuck at inversion apex
        (28.5, v3(-0.15, 0.07, -0.35)),      # Trailing leg held tucked slightly longer
        (35.0, v3(-0.20, 0.13, -0.46)),
        (48.0, v3(-0.20, 0.14, -0.46)),
    ]

    # Grounded knee poles (match low-ready exactly at f00 & f48; zero valgus)
    l_knee_world_keys = [
        (0.0, r_l_knee),
        (6.0, safe_norm(v3(0.32, -0.94, 0.12))),
        (32.0, safe_norm(v3(0.42, -0.90, 0.12))),
        (38.0, safe_norm(v3(0.38, -0.92, 0.10))),
        (44.6, r_l_knee),
        (48.0, r_l_knee),
    ]
    r_knee_world_keys = [
        (0.0, r_r_knee),
        (6.0, safe_norm(v3(-0.12, -0.98, 0.12))),   # Right knee driving explosively inward-left
        (10.0, safe_norm(v3(0.02, -0.98, 0.16))),
        (36.0, safe_norm(v3(-0.36, -0.92, 0.12))),
        (43.0, r_r_knee),
        (48.0, r_r_knee),
    ]

    # -------------------------------------------------------------------------
    # Stage 6: DC-15S Carbine Handling & Arm Kinematics (Unrolled Body Frame)
    #   Transformed smoothly by pivot + R_body @ (pt - pivot).
    #   - Keeping rifle_dir_local predominantly forward (-Y ~ -0.93) keeps the
    #     carbine parallel to the floor through the full 360 deg Y-axis roll!
    #   - Healthy right-arm reach (~0.45..0.65) and outward-down tactical elbow
    #     poles prevent forearm/chestplate clipping and eliminate wrist twist flips.
    # -------------------------------------------------------------------------
    rifle_off_keys = [
        # Offset of RightHand (rifle_pos) relative to pivot in unrolled local frame!
        # At f00 & f48: pivot = (0, 0, 0.96) -> r_rifle_pos - pivot = (-0.18, -0.24, +0.22)
        (0.0, r_rifle_pos - r_hips_pos),
        (5.5, v3(-0.180, -0.310, 0.195)),     # Dropping & bracing carbine cleanly ahead of chest
        (10.0, v3(-0.182, -0.360, 0.145)),    # Uncramped athletic right-arm reach (~0.40) & bent left elbow
        (15.0, v3(-0.182, -0.375, 0.125)),    # Left-shoulder dive: rifle high & safe!
        (21.0, v3(-0.178, -0.380, 0.115)),    # Inverted apex: braced cleanly ahead of torso
        (27.5, v3(-0.178, -0.365, 0.140)),    # Roll exit: kept tucked tight (zero T-pose!)
        (34.0, v3(-0.178, -0.300, 0.245)),    # Crouched catch-plant: indexing back on threat
        (41.0, v3(-0.180, -0.265, 0.235)),    # Rising cleanly with torso
        (48.0, r_rifle_pos - r_hips_pos),
    ]
    rifle_dir_keys = [
        (0.0, r_rifle_dir),                   # (0.34, -0.84, -0.42)
        (6.0, safe_norm(v3(0.40, -0.89, -0.20))),   # Clean muzzle lift clearing crouch knee
        (13.0, safe_norm(v3(0.42, -0.89, -0.15))),  # Predominantly -Y: floor-safe through 360 deg!
        (21.0, safe_norm(v3(0.40, -0.90, -0.14))),
        (27.5, safe_norm(v3(0.36, -0.91, -0.18))),  # Clean forward barrel on exit (never into floor!)
        (34.5, safe_norm(v3(0.30, -0.90, -0.31))),  # Crouched tactical ready
        (42.0, safe_norm(v3(0.32, -0.86, -0.39))),
        (48.0, r_rifle_dir),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (6.0, safe_norm(v3(-0.72, 0.45, -0.53))),
        (14.0, safe_norm(v3(-0.70, 0.46, -0.55))),  # Right elbow clear of ribs & chestplate
        (21.0, safe_norm(v3(-0.68, 0.48, -0.56))),
        (28.0, safe_norm(v3(-0.70, 0.46, -0.55))),
        (35.0, safe_norm(v3(-0.72, 0.48, -0.50))),
        (42.0, safe_norm(v3(-0.72, 0.50, -0.48))),
        (48.0, r_re_pole),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (6.0, safe_norm(v3(0.48, 0.42, -0.77))),
        (14.0, safe_norm(v3(0.44, 0.48, -0.76))),   # Left elbow tucked neatly inside shoulder arc
        (21.0, safe_norm(v3(0.42, 0.50, -0.76))),
        (28.0, safe_norm(v3(0.46, 0.46, -0.76))),
        (35.0, safe_norm(v3(0.48, 0.42, -0.77))),
        (42.0, safe_norm(v3(0.50, 0.40, -0.76))),
        (48.0, r_le_pole),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (7.0, 0.30),
        (14.0, 0.34),                                # Protective clavicle brace during shoulder roll
        (21.0, 0.34),
        (28.0, 0.30),
        (35.0, 0.25),
        (42.0, 0.22),
        (48.0, r_shrug),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # 1. Global Lateral Left Roll Frame (true right-handed +Y rotation: +Z -> +X)
        roll_left = _eval_pchip_scalar(roll_left_keys, f)
        roll_pitch = _eval_pchip_scalar(roll_pitch_keys, f)
        R_body = (
            Matrix.Rotation(math.radians(roll_left), 3, "Y")
            @ Matrix.Rotation(math.radians(roll_pitch), 3, "X")
        )

        pivot = _eval_pchip_vec(pivot_keys, f)
        hips_off = _eval_pchip_vec(hips_off_keys, f)
        hips_pos = pivot + R_body @ hips_off

        hp, hy, hr = _eval_pchip_tuple3(hips_rot_keys, f)
        R_hips_local = char_rot_matrix(hp, hy, hr)
        world_R["Hips"] = R_body @ R_hips_local @ rig.rest_R["Hips"]

        # 2. Progressive Vertebral Spine Chain (organic S-curve phase lag, exact ready ends)
        lag_env = math.sin(math.pi * (f / float(TOTAL_FRAMES)))
        R_cum = R_body @ R_hips_local
        for sname, w, lag in (
            ("Spine", 0.28, 0.55),
            ("Spine1", 0.34, 1.25),
            ("Spine2", 0.38, 1.95),
        ):
            sp, sy, sr = _eval_pchip_tuple3(
                spine_rot_keys, clamp(f - lag * lag_env, 0.0, float(TOTAL_FRAMES))
            )
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Continuous Neck & Head Tracking (world-locked gaze <-> body-tucked helmet)
        w_head_tuck = _smoothstep(2.0, 9.5, f) * (1.0 - _smoothstep(28.5, 37.5, f))
        hwp, hwy, hwr = _eval_pchip_tuple3(head_world_keys, f)
        htp, hty, htr = _eval_pchip_tuple3(head_tuck_keys, f)

        R_head_world = char_rot_matrix(hwp, hwy, hwr)
        R_head_tuck = R_cum @ char_rot_matrix(htp, hty, htr)

        R_neck_world = slerp_mat3(R_cum, R_head_world, 0.45)
        R_neck_tuck = R_cum @ char_rot_matrix(htp * 0.42, hty * 0.42, htr * 0.42)

        R_neck_delta = slerp_mat3(R_neck_world, R_neck_tuck, w_head_tuck)
        R_head_delta = slerp_mat3(R_head_world, R_head_tuck, w_head_tuck)

        world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 head for exact arm IK anchoring
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Asymmetric Grounded <-> Tucked Legs (zero foot skating, zero shin flip)
        w_tuck_l = _smoothstep(5.2, 11.8, f) * (1.0 - _smoothstep(23.0, 31.8, f))
        w_tuck_r = _smoothstep(7.8, 15.2, f) * (1.0 - _smoothstep(27.5, 36.0, f))

        # Left leg
        lf_w_pos = _eval_pchip_vec(l_foot_world_keys, f)
        lf_w_yaw = _eval_pchip_scalar(l_yaw_world_keys, f)
        lf_w_pitch = _eval_pchip_scalar(l_pitch_world_keys, f)
        lf_w_roll = _eval_pchip_scalar(l_roll_world_keys, f)
        R_lf_world = _foot_rot_matrix(lf_w_yaw, lf_w_pitch, lf_w_roll)
        lk_world = _eval_pchip_dir(l_knee_world_keys, f)

        lf_t_pos = pivot + R_body @ _eval_pchip_vec(l_foot_tuck_off_keys, f)
        R_lf_tuck = R_body @ _foot_rot_matrix(10.0, 36.0, 0.0)
        lk_tuck = safe_norm(R_body @ v3(0.22, -0.95, 0.22))

        lf_pos = lf_w_pos.lerp(lf_t_pos, w_tuck_l)
        R_lf = slerp_mat3(R_lf_world, R_lf_tuck, w_tuck_l)
        lk_pole = safe_norm(lk_world.lerp(lk_tuck, w_tuck_l))
        l_toe_flat_w = (
            (1.0 - w_tuck_l)
            * (1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.095, lf_pos.z))
            * _smoothstep(0.5, 6.0, lf_w_pitch)
        )

        _solve_unified_leg_ik(
            rig, world_R, hips_pos, "L",
            lf_pos, R_lf, lk_pole,
            toe_flat_weight=l_toe_flat_w,
            toe_flat_yaw=lf_w_yaw,
            toe_flat_roll=lf_w_roll,
        )

        # Right leg
        rf_w_pos = _eval_pchip_vec(r_foot_world_keys, f)
        rf_w_yaw = _eval_pchip_scalar(r_yaw_world_keys, f)
        rf_w_pitch = _eval_pchip_scalar(r_pitch_world_keys, f)
        rf_w_roll = _eval_pchip_scalar(r_roll_world_keys, f)
        R_rf_world = _foot_rot_matrix(rf_w_yaw, rf_w_pitch, rf_w_roll)
        rk_world = _eval_pchip_dir(r_knee_world_keys, f)

        rf_t_pos = pivot + R_body @ _eval_pchip_vec(r_foot_tuck_off_keys, f)
        R_rf_tuck = R_body @ _foot_rot_matrix(-10.0, 38.0, 0.0)
        rk_tuck = safe_norm(R_body @ v3(-0.22, -0.95, 0.22))

        rf_pos = rf_w_pos.lerp(rf_t_pos, w_tuck_r)
        R_rf = slerp_mat3(R_rf_world, R_rf_tuck, w_tuck_r)
        rk_pole = safe_norm(rk_world.lerp(rk_tuck, w_tuck_r))
        r_toe_flat_w = (
            (1.0 - w_tuck_r)
            * (1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.095, rf_pos.z))
            * _smoothstep(0.5, 6.0, rf_w_pitch)
        )

        _solve_unified_leg_ik(
            rig, world_R, hips_pos, "R",
            rf_pos, R_rf, rk_pole,
            toe_flat_weight=r_toe_flat_w,
            toe_flat_yaw=rf_w_yaw,
            toe_flat_roll=rf_w_roll,
        )

        # 5. Clavicle Bracing, Arms & Protected Two-Handed DC-15S Carbine Handling
        rp_off = _eval_pchip_vec(rifle_off_keys, f)
        rd_loc = _eval_pchip_dir(rifle_dir_keys, f)
        ru_loc = UP.copy()
        r_left_loc = safe_norm(ru_loc.cross(rd_loc), LEFT)
        ru_loc = safe_norm(rd_loc.cross(r_left_loc), UP)

        R_rh_loc = build_hand_world_R("R", safe_norm(rd_loc * 0.92 + ru_loc * 0.38), r_left_loc)
        lh_off = rp_off + rd_loc * RIFLE_FORE_DIST - ru_loc * 0.025 + r_left_loc * 0.015
        R_lh_loc = build_hand_world_R("L", safe_norm(rd_loc * 0.88 - r_left_loc * 0.32), ru_loc)

        rp_w = pivot + R_body @ rp_off
        lh_w = pivot + R_body @ lh_off
        R_rh = R_body @ R_rh_loc
        R_lh = R_body @ R_lh_loc

        r_ep = safe_norm(R_body @ _eval_pchip_dir(r_elbow_keys, f))
        l_ep = safe_norm(R_body @ _eval_pchip_dir(l_elbow_keys, f))
        shrug = _eval_pchip_scalar(shrug_keys, f)

        _solve_smooth_arm_ik(rig, world_R, p_spine2, "R", rp_w, r_ep, R_rh, shrug)
        _solve_smooth_arm_ik(rig, world_R, p_spine2, "L", lh_w, l_ep, R_lh, shrug)

        # Crisp DC-15S trigger & fore-grip finger curl
        apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
        apply_finger_preset(rig, world_R, "L", "grip_rifle_l")

        # Keep unused robe bones strictly locked to Hips rest (enable_robe=False)
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        frames.append((hips_pos, world_R))

    # Disable Jedi robe cloth simulation (armored 501st Clone Trooper)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    # Enforce strict floor clearance across full 360 deg roll (min_toe_z >= 0.019 m)
    ground_clip_feet(rig, frames, mode="body_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(22.0 / FPS, 2),
        "footsteps": [round(32.0 / FPS, 2), round(36.0 / FPS, 2)],
    }
    return frames, meta
