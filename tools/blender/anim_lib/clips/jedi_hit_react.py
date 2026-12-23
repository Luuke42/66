"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_hit_react (jedi)
Visceral staggered combat flinch (Ghost of Tsushima / Jedi: Survivor / Force Unleashed):
  - f00 -> f06 (0.00s -> 0.10s): Sharp chest-impact upper-torso recoil (apex_sec = 0.10),
                                 vertebral shock wave Spine2 -> Spine1 -> Spine -> Hips,
                                 inertial head-whip lag, saber jarred off-line right-high,
                                 left hand jarred off pommel into clear counter-balance flare.
  - f06 -> f14 (0.10s -> 0.23s): Delayed head-whip peak (f08.5), wide stumbling rear-foot
                                 catch step lifting cleanly off the floor and slamming down
                                 at f14 (0.23s).
  - f14 -> f17 (0.23s -> 0.28s): Heavy knee-brace compression absorbing backward momentum,
                                 fierce eyes-first recovery locking back onto the threat.
  - f17 -> f28 (0.28s -> 0.47s): Hip-led forward counter-torque driving spine & arms,
                                 left hand re-clamping onto lower hilt at f24.5, aggressive
                                 martial snap-back into forward-committed Chudan over-arrest.
  - f28 -> f33 (0.47s -> 0.55s): Crisp rear-foot gather plant at f30 (0.50s) and damped
                                 zanshin settle into canonical Chudan ready stance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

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
    lerp,
    safe_norm,
    slerp_mat3,
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_hit_react"
VARIANT = "jedi"

TOTAL_FRAMES = 33  # 0.55s at 60 FPS (+10% vs 30f / 0.50s baseline)
HILT_GRIP_SEP = 0.132
PALM_AXIS_OFFSET = 0.040  # Collinear opposing palm centering on RightHand +X hilt shaft


def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Fritsch-Carlson monotone cubic Hermite slopes (C1 smooth, zero spline ringing)."""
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


def _refine_hit_react_robe(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Physically grounded secondary cloth pass with zero thigh/boot clipping and shock billow.

    Uses Z @ X @ Y local rotation order (outward splay -> forward/back pitch -> thigh-wrap
    twist) with responsive knee-clearance on RobeFrontL so the outer dark wool cloak stays
    completely outside the forward-bent lead thigh/knee across all recovery crouch depths,
    while RobeBackR sweeps smoothly behind the wide stumbling rear catch-step boot.
    """
    n = len(frames)
    if n < 2:
        return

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

    targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        vy = (frames[next_i][0].y - frames[prev_i][0].y) * (FPS * 0.5)  # +Y = backward knockback
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh directions in Hips local (+Z=fwd, +Y=up, +X=left)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Hip-to-ankle chord vectors capture full rear-leg extension during wide catch step
        l_leg_vec = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg_vec = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.94)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.94)))
        l_back_leg_deg = math.degrees(math.asin(clamp(-l_leg_vec.z, 0.0, 0.94)))
        r_back_leg_deg = math.degrees(math.asin(clamp(-r_leg_vec.z, 0.0, 0.94)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        # Backward knockback billows hem slightly forward; crouch drop flares hem outward
        back_billow = clamp(vy * 7.5, -5.0, 9.0)
        drop_flare = clamp(-vz * 7.0 + abs(vyaw) * 1.6, -3.0, 12.0)
        twist_sway = clamp(-vyaw * 2.0, -8.5, 8.5)

        # Front-left panel: clean forward & lateral knee clearance at every stance depth
        fl_pitch = clamp(-(l_fwd_deg + 34.0) - back_billow * 0.35 - drop_flare * 0.22, -82.0, -50.0)
        fl_roll = clamp(-(l_out_deg + 6.0) - drop_flare * 0.20 + twist_sway * 0.22, -39.0, -14.0)
        fl_twist = 19.0

        # Front-right panel: clean front clearance with organic recoil sway
        fr_pitch = clamp(-(r_fwd_deg + 11.0) - back_billow * 0.45 - drop_flare * 0.20, -38.0, -7.0)
        fr_roll = clamp((r_out_deg + 8.5) + drop_flare * 0.24 + twist_sway * 0.35, 7.0, 26.0)
        fr_twist = -6.0

        # Rear-left panel: tracks lead hip cleanly with delayed counter-torque sway
        bl_pitch = clamp(l_back_leg_deg + 4.0 - l_fwd_deg * 0.45 - back_billow * 0.35 + drop_flare * 0.30, -16.0, 26.0)
        bl_roll = clamp(-(l_out_deg + 8.5) - drop_flare * 0.25 + twist_sway * 0.50, -28.0, -10.0)
        bl_twist = 0.0

        # Rear-right panel: clears wide stumbling catch-step boot with delayed inertia
        br_pitch = clamp(r_back_leg_deg + 16.5 - back_billow * 0.30 + drop_flare * 0.42, 15.0, 50.0)
        br_roll = clamp((r_out_deg + 11.0) + drop_flare * 0.30 + twist_sway * 0.50, 10.0, 32.0)
        br_twist = 0.0

        targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    # Asymmetric cloth spring: fast outward push-clearance against knees, organic delayed settle
    alpha_push = 0.86
    alpha_trail = 0.28
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = targets[rb]
        cur_p, cur_r, cur_y = src[0]
        for i, (_, wr) in enumerate(frames):
            tp, tr, ty = src[i]
            pushing = (tp < cur_p) if is_front else (tp > cur_p)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.46 if abs(tr) > abs(cur_r) else alpha_trail
            cur_p = lerp(cur_p, tp, ap)
            cur_r = lerp(cur_r, tr, ar)
            cur_y = lerp(cur_y, ty, 0.35)
            R_sway = (
                Matrix.Rotation(math.radians(cur_r), 3, "Z")
                @ Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS jedi_hit_react animation clip."""
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]          # (0.0, 0.0, 0.94)
    r_hips_rot = ready["hips_rot"]          # (4.0, -14.0, 0.0)
    r_spine_rot = ready["spine_rot"]        # (8.0, 6.0, 0.0)
    r_head_rot = ready["head_rot"]          # (2.0, 0.0, 0.0)
    r_l_foot = ready["l_foot"]              # (0.18, -0.22, FOOT_SOLE_Z)
    r_r_foot = ready["r_foot"]              # (-0.20, 0.20, FOOT_SOLE_Z)
    r_hilt_pos = ready["hilt_pos"]          # (-0.08, -0.36, 1.12)
    r_blade_dir = safe_norm(ready["blade_dir"])      # (0.32, -0.82, 0.48)
    r_palm = safe_norm(ready["hilt_palm_hint"])      # (0.65, 0.35, -0.45)
    r_re_pole = safe_norm(ready["r_elbow_pole"])     # (-0.75, 0.55, -0.35)
    r_le_pole = safe_norm(ready["l_elbow_pole"])     # (0.75, 0.55, -0.35)
    r_shrug = ready["shrug"]                         # 0.24

    # Distribute canonical ready spine rotation cleanly across Spine / Spine1 / Spine2
    sp0_ready = (r_spine_rot[0] * 0.28, r_spine_rot[1] * 0.28, r_spine_rot[2] * 0.28)
    sp1_ready = (r_spine_rot[0] * 0.34, r_spine_rot[1] * 0.34, r_spine_rot[2] * 0.34)
    sp2_ready = (r_spine_rot[0] * 0.38, r_spine_rot[1] * 0.38, r_spine_rot[2] * 0.38)

    # -------------------------------------------------------------------------
    # Stage 1: Hips / Pelvis (knocked backward into deep wide catch-step brace
    # at f16, then LEADS the forward counter-torque snap-back ahead of torso,
    # peaking in aggressive Chudan over-arrest around f27.5 before settling)
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (3.5, v3(-0.020, 0.052, 0.910)),
        (6.5, v3(-0.044, 0.114, 0.876)),
        (10.5, v3(-0.064, 0.172, 0.840)),
        (14.0, v3(-0.072, 0.194, 0.814)),
        (16.5, v3(-0.068, 0.194, 0.806)),
        (20.5, v3(-0.030, 0.100, 0.858)),
        (24.0, v3(0.008, 0.004, 0.902)),
        (27.5, v3(0.018, -0.030, 0.914)),
        (30.5, v3(0.006, -0.010, 0.932)),
        (33.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (3.5, (0.2, -19.0, -2.0)),
        (7.0, (-6.5, -26.5, -4.4)),
        (11.5, (-8.0, -30.0, -5.0)),
        (16.0, (-3.0, -26.5, -3.2)),
        (20.5, (2.2, -16.0, 0.4)),
        (24.5, (6.0, -7.5, 2.0)),
        (27.5, (6.8, -5.8, 2.2)),
        (30.5, (5.0, -11.2, 0.8)),
        (33.0, r_hips_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Progressive Vertebral Spine Chain
    # Impact shock hits upper chest (Spine2) FIRST at f05.5 -> Spine1 f06.5 ->
    # lumbar Spine f07.5; during recovery, hips & lumbar fire first -> Spine1 ->
    # Spine2 for authentic whip & fierce martial counter-torque.
    # -------------------------------------------------------------------------
    sp0_keys = [
        (0.0, sp0_ready),
        (4.0, (-1.4, -2.2, -1.2)),
        (7.5, (-4.4, -6.0, -2.3)),
        (12.5, (-3.0, -5.4, -1.9)),
        (16.5, (1.2, -2.6, -0.6)),
        (21.5, (3.2, 2.2, 0.7)),
        (25.5, (4.0, 3.8, 1.0)),
        (28.5, (3.8, 3.5, 0.8)),
        (33.0, sp0_ready),
    ]
    sp1_keys = [
        (0.0, sp1_ready),
        (3.5, (-3.0, -3.8, -1.8)),
        (6.5, (-6.4, -8.2, -3.1)),
        (11.5, (-4.8, -7.4, -2.6)),
        (16.5, (1.4, -3.2, -0.8)),
        (22.0, (4.0, 3.0, 0.9)),
        (26.0, (4.9, 4.8, 1.2)),
        (29.0, (4.3, 4.0, 0.8)),
        (33.0, sp1_ready),
    ]
    sp2_keys = [
        (0.0, sp2_ready),
        (3.0, (-4.8, -6.0, -2.6)),
        (5.5, (-8.4, -11.0, -3.9)),
        (10.5, (-6.2, -9.6, -3.3)),
        (16.0, (1.8, -3.6, -1.0)),
        (22.5, (4.6, 3.6, 1.0)),
        (26.5, (5.6, 5.6, 1.3)),
        (29.5, (4.7, 4.4, 0.8)),
        (33.0, sp2_ready),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Natural Inertial Head Whip & Eyes-First Recovery
    # Head stays poised for ~2.5 frames as chest recoils out from under it,
    # whips sharply up-back-right peaking at f08.5 (3f after chest shock),
    # then snaps level back onto target at f16.0 ahead of the saber re-guard.
    # -------------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (2.5, (4.4, 2.0, 1.4)),
        (5.5, (-10.8, -7.8, -5.6)),
        (8.5, (-18.8, -13.2, -9.2)),
        (12.5, (-7.8, -5.8, -4.0)),
        (16.5, (5.6, 2.2, 1.5)),
        (22.5, (4.8, -0.8, 0.8)),
        (27.5, (4.2, -1.2, 0.6)),
        (33.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Grounded Footwork (Anchored Lead Left Foot + Wide Airborne
    # Stumbling Rear-Foot Catch Step planting heavily at f14 / 0.23s + Brisk
    # Martial Gather Step planting cleanly at f30 / 0.50s)
    # -------------------------------------------------------------------------
    l_foot_pos = r_l_foot.copy()  # Strictly anchored on Z=FOOT_SOLE_Z (zero foot slide!)
    l_foot_yaw_keys = [
        (0.0, 12.0),
        (8.0, 15.0),
        (16.0, 16.0),
        (26.0, 11.0),
        (33.0, 12.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (16.0, 0.0),
        (33.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (9.0, -2.5),
        (16.0, -3.0),
        (26.0, 1.5),
        (33.0, 0.0),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (3.5, r_r_foot),
        (6.0, v3(-0.232, 0.250, FOOT_SOLE_Z + 0.036)),
        (9.5, v3(-0.300, 0.345, FOOT_SOLE_Z + 0.110)),
        (12.0, v3(-0.332, 0.415, FOOT_SOLE_Z + 0.036)),
        (14.0, v3(-0.340, 0.440, FOOT_SOLE_Z)),
        (22.0, v3(-0.340, 0.440, FOOT_SOLE_Z)),
        (26.0, v3(-0.268, 0.325, FOOT_SOLE_Z + 0.056)),
        (28.5, v3(-0.215, 0.230, FOOT_SOLE_Z + 0.015)),
        (30.0, r_r_foot),
        (33.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0),
        (3.5, -28.0),
        (9.5, -35.0),
        (14.0, -40.0),
        (22.0, -40.0),
        (26.5, -33.0),
        (30.0, -28.0),
        (33.0, -28.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (3.5, 5.0),
        (5.5, 8.0),
        (9.5, 24.0),
        (12.5, 7.0),
        (14.0, 0.0),
        (18.5, 0.0),
        (22.0, 7.0),
        (24.0, 8.0),
        (26.0, 15.0),
        (28.5, 5.0),
        (30.0, 0.0),
        (33.0, 0.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0),
        (9.5, -4.5),
        (14.0, -2.0),
        (22.0, 2.0),
        (30.0, 0.0),
        (33.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Right Arm & Lightsaber (athletically bent throughout recoil —
    # strictly < 88% IK arm reach so elbows never lock or snap off the clamp —
    # jarred dramatically wide-right off-line, then aggressively whipped back
    # across centerline into forward-committed Chudan over-arrest at f27.5)
    # -------------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (3.5, v3(-0.185, -0.255, 1.140)),
        (7.0, v3(-0.330, -0.095, 1.142)),
        (10.5, v3(-0.415, 0.015, 1.095)),
        (15.5, v3(-0.365, -0.055, 0.992)),
        (19.5, v3(-0.245, -0.240, 1.036)),
        (23.5, v3(-0.112, -0.388, 1.106)),
        (27.5, v3(-0.036, -0.432, 1.144)),
        (30.5, v3(-0.064, -0.386, 1.128)),
        (33.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (3.5, safe_norm(v3(0.02, -0.78, 0.62))),
        (7.0, safe_norm(v3(-0.30, -0.60, 0.74))),
        (10.5, safe_norm(v3(-0.55, -0.40, 0.73))),
        (15.5, safe_norm(v3(-0.46, -0.58, 0.67))),
        (19.5, safe_norm(v3(-0.18, -0.78, 0.60))),
        (23.5, safe_norm(v3(0.18, -0.83, 0.53))),
        (27.5, safe_norm(v3(0.41, -0.76, 0.50))),
        (30.5, safe_norm(v3(0.35, -0.80, 0.49))),
        (33.0, r_blade_dir),
    ]
    # Keep palm hint strictly in +X anatomical hemisphere & near-orthogonal to blade_dir
    palm_hint_keys = [
        (0.0, r_palm),
        (3.5, safe_norm(v3(0.71, 0.34, -0.37))),
        (7.0, safe_norm(v3(0.75, 0.31, -0.14))),
        (10.5, safe_norm(v3(0.72, 0.32, 0.14))),
        (15.5, safe_norm(v3(0.74, 0.29, 0.00))),
        (19.5, safe_norm(v3(0.73, 0.31, -0.24))),
        (23.5, safe_norm(v3(0.68, 0.35, -0.40))),
        (27.5, safe_norm(v3(0.62, 0.38, -0.48))),
        (33.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (7.0, safe_norm(v3(-0.78, 0.50, -0.38))),
        (10.5, safe_norm(v3(-0.74, 0.56, -0.37))),
        (15.5, safe_norm(v3(-0.74, 0.52, -0.43))),
        (20.0, safe_norm(v3(-0.76, 0.48, -0.44))),
        (24.0, safe_norm(v3(-0.78, 0.46, -0.42))),
        (27.5, safe_norm(v3(-0.76, 0.48, -0.42))),
        (33.0, r_re_pole),
    ]
    r_shrug_keys = [
        (0.0, r_shrug),
        (4.5, 0.34),
        (9.5, 0.36),
        (15.5, 0.27),
        (24.5, 0.31),
        (28.0, 0.27),
        (33.0, r_shrug),
    ]

    # -------------------------------------------------------------------------
    # Stage 6: Left Arm Heroic Counter-Balance Flinch -> Clean Re-Grip on Hilt
    # Sweeps outward-left & slightly back-down (perpendicular to 3/4 view ray)
    # so the open gloved hand reads crisply in open silhouette outside the dark
    # robe, while elbow stays tucked downward and arm reach stays < 86%.
    # -------------------------------------------------------------------------
    lh_free_w_keys = [
        (0.0, 0.0),
        (2.0, 0.18),
        (5.5, 0.70),
        (9.5, 1.0),
        (15.5, 1.0),
        (19.5, 0.66),
        (23.0, 0.16),
        (25.0, 0.0),
        (33.0, 0.0),
    ]
    lh_free_pos_keys = [
        (0.0, v3(0.08, -0.28, 1.06)),
        (3.0, v3(0.18, -0.23, 1.08)),
        (6.0, v3(0.32, -0.13, 1.09)),
        (10.0, v3(0.45, 0.01, 1.04)),
        (14.5, v3(0.40, -0.06, 0.96)),
        (19.5, v3(0.19, -0.26, 1.01)),
        (24.5, v3(0.04, -0.35, 1.05)),
        (33.0, v3(0.04, -0.35, 1.05)),
    ]
    lh_free_grip_keys = [
        (0.0, safe_norm(v3(0.28, -0.78, 0.56))),
        (5.0, safe_norm(v3(0.18, -0.62, 0.76))),
        (10.0, safe_norm(v3(0.10, -0.54, 0.84))),
        (15.5, safe_norm(v3(0.16, -0.64, 0.75))),
        (22.5, safe_norm(v3(0.26, -0.80, 0.54))),
        (33.0, r_blade_dir),
    ]
    lh_free_palm_keys = [
        (0.0, safe_norm(v3(-0.62, -0.44, 0.36))),
        (3.5, safe_norm(v3(-0.54, -0.66, 0.04))),
        (7.5, safe_norm(v3(-0.42, -0.80, -0.30))),
        (11.0, safe_norm(v3(-0.36, -0.82, -0.44))),
        (15.5, safe_norm(v3(-0.46, -0.74, -0.36))),
        (22.5, safe_norm(v3(-0.64, -0.42, 0.36))),
        (33.0, -r_palm),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (5.5, safe_norm(v3(0.56, 0.50, -0.66))),
        (10.0, safe_norm(v3(0.45, 0.56, -0.69))),
        (15.5, safe_norm(v3(0.52, 0.52, -0.68))),
        (23.5, safe_norm(v3(0.76, 0.48, -0.44))),
        (33.0, r_le_pole),
    ]
    l_shrug_keys = [
        (0.0, r_shrug),
        (5.0, 0.32),
        (10.0, 0.24),
        (16.0, 0.22),
        (24.5, 0.30),
        (33.0, r_shrug),
    ]
    l_finger_open_keys = [
        (0.0, 0.0),
        (2.0, 0.0),
        (6.5, 0.72),
        (11.0, 0.88),
        (16.5, 0.64),
        (22.0, 0.16),
        (24.5, 0.0),
        (33.0, 0.0),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # 1. Hips
        hips_pos = _eval_pchip_vec(hips_pos_keys, f)
        hp, hy, hr = _eval_pchip_tuple3(hips_rot_keys, f)
        R_hips = char_rot_matrix(hp, hy, hr)
        world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

        # 2. Progressive 3-vertebra Spine chain
        sp0 = _eval_pchip_tuple3(sp0_keys, f)
        sp1 = _eval_pchip_tuple3(sp1_keys, f)
        sp2 = _eval_pchip_tuple3(sp2_keys, f)
        R_cum = R_hips
        for sname, (sp, sy, sr) in (("Spine", sp0), ("Spine1", sp1), ("Spine2", sp2)):
            R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Neck & Inertial Head Whip / Recovery
        hdp, hdy, hdr = _eval_pchip_tuple3(head_rot_keys, f)
        R_head_target = char_rot_matrix(hdp, hdy, hdr)
        q_sp2 = R_cum.to_quaternion().normalized()
        q_hd = R_head_target.to_quaternion().normalized()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        world_R["Neck"] = q_sp2.slerp(q_hd, 0.46).to_matrix() @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 head for exact arm IK anchoring
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Legs & Grounded Footwork
        l_yaw = _eval_pchip_scalar(l_foot_yaw_keys, f)
        l_pitch = _eval_pchip_scalar(l_foot_pitch_keys, f)
        l_roll = _eval_pchip_scalar(l_foot_roll_keys, f)

        r_foot = _eval_pchip_vec(r_foot_keys, f)
        r_yaw = _eval_pchip_scalar(r_foot_yaw_keys, f)
        r_pitch = _eval_pchip_scalar(r_foot_pitch_keys, f)
        r_roll = _eval_pchip_scalar(r_foot_roll_keys, f)

        l_knee_pole = safe_norm(v3(0.32, -0.94, 0.10))
        r_knee_pole = safe_norm(v3(-0.56, -0.82, 0.10))

        solve_leg_ik(
            rig, world_R, hips_pos, "L",
            l_foot_pos, l_yaw, l_pitch,
            knee_pole_hint=l_knee_pole,
            toe_flat_on_ground=True,
            foot_roll_deg=l_roll,
        )
        solve_leg_ik(
            rig, world_R, hips_pos, "R",
            r_foot, r_yaw, r_pitch,
            knee_pole_hint=r_knee_pole,
            toe_flat_on_ground=True,
            foot_roll_deg=r_roll,
        )

        # 5. Arms, Clavicles & Lightsaber Grip
        hilt_pos = _eval_pchip_vec(hilt_pos_keys, f)
        blade_dir = _eval_pchip_dir(blade_dir_keys, f)
        palm_hint = _eval_pchip_dir(palm_hint_keys, f)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R("R", blade_dir, palm_hint, prev_palm=prev_r_palm)
        R_lh_2h = build_hand_world_R("L", blade_dir, -palm_hint, prev_palm=prev_l_palm)
        lh_2h_pos = hilt_pos - blade_dir * HILT_GRIP_SEP + R_rh.col[2] * PALM_AXIS_OFFSET - R_rh.col[1] * 0.006

        free_w = clamp(_eval_pchip_scalar(lh_free_w_keys, f), 0.0, 1.0)
        if free_w > 1e-4:
            lh_free_pos = _eval_pchip_vec(lh_free_pos_keys, f)
            lh_free_grip = _eval_pchip_dir(lh_free_grip_keys, f)
            lh_free_palm = _eval_pchip_dir(lh_free_palm_keys, f)
            R_lh_free = build_hand_world_R("L", lh_free_grip, lh_free_palm, prev_palm=prev_l_palm)
            lh_pos = lh_2h_pos.lerp(lh_free_pos, free_w)
            R_lh = slerp_mat3(R_lh_2h, R_lh_free, free_w)
        else:
            lh_pos = lh_2h_pos
            R_lh = R_lh_2h

        r_ep = _eval_pchip_dir(r_elbow_keys, f)
        l_ep = _eval_pchip_dir(l_elbow_keys, f)
        r_shrug_val = _eval_pchip_scalar(r_shrug_keys, f)
        l_shrug_val = _eval_pchip_scalar(l_shrug_keys, f)

        solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_ep, R_rh, r_shrug_val)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, l_shrug_val)

        # Crisp locked saber grip on right hand; dynamic reactive open -> re-clamp on left hand
        apply_finger_preset(rig, world_R, "R", "grip_saber")
        l_open = clamp(_eval_pchip_scalar(l_finger_open_keys, f), 0.0, 1.0)
        if l_open > 1e-3:
            apply_finger_preset(rig, world_R, "L", ("grip_saber", "force_open", l_open * 0.72))
        else:
            apply_finger_preset(rig, world_R, "L", "grip_saber")

        # Robe baseline (refined secondary cloth pass runs across full timeline below)
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    _refine_hit_react_robe(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.10,
        "footsteps": [0.23, 0.50],
    }
    return frames, meta
