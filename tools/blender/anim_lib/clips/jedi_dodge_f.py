"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_dodge_f (jedi)
AAA biomechanical forward combat dash / step-in (Ghost of Tsushima / Force Unleashed / Jedi: Survivor):
  - Hip-led explosive kinetic chain: low coiled rear-ball compression -> triple-extension
    rear-foot drive -> aerodynamic forward tuck & lunge -> crisp grounded braking plant ->
    elastic recoil gather back into canonical Chudan two-handed ready stance
  - Spine counter-torque with organic kinetic phase lag: leading left shoulder cuts forward
    into the dash while the right shoulder opens cleanly to stream the lightsaber rearward
  - Horizon-locked predator head tracking over the leading left shoulder
  - Swept one-handed trailing lightsaber arc (RightHand +X blade axis) angled cleanly
    outward-right, rearward, and diagonally up — 100% clear of legs, torso, and robes with
    neutral anatomical wrist alignment and zero single-frame flips
  - Smooth two-hand release into athletic contralateral left-arm balance with open silhouette
    negative space and seamless C1 re-acquisition of the lower hilt on recovery
  - Continuous metatarsal toe unbend during rear-ball peel-off and contoured slipstream
    robe parting with clean thigh/knee clearance and visible stride boots
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    ROBE_BONES,
    RigInfo,
    clamp,
    ground_clip_feet,
    jedi_ready_pose,
    lerp,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_dodge_f"
VARIANT = "jedi"

TOTAL_FRAMES = 36  # 0.6000s at 60 FPS (matches baseline timing & gameplay dodge window)


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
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
    # Zero-velocity boundary tangents ensure seamless entry/exit with jedi_ready_pose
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


def _apply_continuous_toe_bend(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_ball_z: float,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    foot_roll_deg: float,
) -> None:
    """Smoothly blend ToeBase between flat-on-floor push-off and airborne plantarflexion."""
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Wide smooth unbend eliminates single-frame metatarsal spikes during explosive push-off
    pitch_w = _smoothstep(0.0, 6.0, foot_pitch_deg)
    height_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.240, foot_ball_z)
    ground_w = pitch_w * height_w

    R_foot_delta = world_R[ft_name] @ rig.rest_R[ft_name].transposed()
    R_toe_air = R_foot_delta @ rig.rest_R[toe_name]
    R_toe_flat = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll_deg * 0.5), 3, "Y")
        @ rig.rest_R[toe_name]
    )

    q_air = R_toe_air.to_quaternion().normalized()
    q_flat = R_toe_flat.to_quaternion().normalized()
    if q_air.dot(q_flat) < 0.0:
        q_flat = -q_flat

    world_R[toe_name] = q_air.slerp(q_flat, ground_w).to_matrix()
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


def _enforce_dodge_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Sculpt contoured slipstream robe cloth that parts cleanly around lunging thighs & boots."""
    n = len(frames)
    if n < 3:
        return

    base_angles: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    target_angles: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}

    for i, (_, wr) in enumerate(frames):
        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_fwd = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.94)))
        r_fwd = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.94)))
        l_back = math.degrees(math.asin(clamp(-l_th.z, 0.0, 0.94)))
        r_back = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.94)))
        l_out = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        f = float(i)
        dash_env = _smoothstep(1.0, 6.0, f) * (1.0 - _smoothstep(28.0, 34.5, f))
        billow_env = _smoothstep(4.0, 12.5, f) * (1.0 - _smoothstep(19.0, 33.0, f))
        brake_flare = _smoothstep(15.0, 21.5, f) * (1.0 - _smoothstep(25.0, 33.5, f))

        # Keep front skirt contoured so the driving left boot pops cleanly out in front,
        # while flaring laterally outward across f04..f30 to prevent thigh/tunic clipping.
        fl_pitch = clamp(-(l_fwd + 11.5) if l_fwd > 2.0 else -5.0, -37.0, -5.0)
        fr_pitch = clamp(-(r_fwd + 11.5) if r_fwd > 2.0 else -5.0, -37.0, -5.0)
        fl_roll = clamp(-(l_out + 18.5) - l_fwd * 0.38 - 7.5 * dash_env - 5.5 * brake_flare, -44.0, -14.0)
        fr_roll = clamp((r_out + 18.5) + r_fwd * 0.38 + 7.5 * dash_env + 5.5 * brake_flare, 14.0, 44.0)

        # Rear cloak panels stream dramatically rearward in the 14.5 m/s dash slipstream
        flutter = 2.0 * math.sin(0.52 * f - 0.7) * billow_env
        bl_pitch = clamp(max(l_back + 12.0, 10.0 + 34.0 * billow_env + 10.0 * brake_flare + flutter), 4.0, 48.0)
        br_pitch = clamp(max(r_back + 12.0, 10.0 + 34.0 * billow_env + 10.0 * brake_flare - flutter), 4.0, 48.0)
        bl_roll = clamp(-(l_out + 8.5) - 9.0 * billow_env - 5.0 * brake_flare, -28.0, -4.0)
        br_roll = clamp((r_out + 8.5) + 9.0 * billow_env + 5.0 * brake_flare, 4.0, 28.0)

        target_angles["RobeFrontL"].append((fl_pitch, fl_roll))
        target_angles["RobeFrontR"].append((fr_pitch, fr_roll))
        target_angles["RobeBackL"].append((bl_pitch, bl_roll))
        target_angles["RobeBackR"].append((br_pitch, br_roll))

        for rb in ROBE_BONES:
            R_rel = (wr["Hips"] @ rig.local_rest_R[rb]).transposed() @ wr[rb]
            eul = R_rel.to_euler("XZY")
            base_angles[rb].append((math.degrees(eul.x), math.degrees(eul.z)))

    weights = ((-2, 0.10), (-1, 0.22), (0, 0.36), (1, 0.22), (2, 0.10))
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        blended: List[Tuple[float, float]] = []
        for i in range(n):
            f = float(i)
            env = _smoothstep(0.0, 4.5, f) * (1.0 - _smoothstep(31.0, float(n - 1), f))
            bp, br = base_angles[rb][i]
            tp, tr = target_angles[rb][i]
            blended.append((lerp(bp, tp, env), lerp(br, tr, env)))

        smoothed: List[Tuple[float, float]] = []
        for i in range(n):
            if i == 0 or i == n - 1:
                smoothed.append(base_angles[rb][i])
                continue
            p_acc = 0.0
            r_acc = 0.0
            for dk, w in weights:
                idx = clamp(i + dk, 0, n - 1)
                pk, rk = blended[idx]
                p_acc += pk * w
                r_acc += rk * w
            p_inst, _ = blended[i]
            if is_front:
                p_acc = min(p_acc, p_inst + 1.5)
            else:
                p_acc = max(p_acc, p_inst - 1.5)
            smoothed.append((p_acc, r_acc))

        for i, (_, wr) in enumerate(frames):
            ap, ar = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ap), 3, "X") @ Matrix.Rotation(math.radians(ar), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS AAA forward combat dash / step-in clip for Jedi."""
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_grip_sep = ready["hilt_grip_sep"]
    r_l_hand_pos = r_hilt_pos - r_blade_dir * r_grip_sep
    r_l_hand_grip = r_blade_dir.copy()
    r_l_hand_palm = -r_palm
    r_re_pole = safe_norm(ready["r_elbow_pole"])
    r_le_pole = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # -------------------------------------------------------------------------
    # Stage 1: Root & Hips (Kinetic Chain Leader)
    #   f00 -> f04.5 : Low coiled compression loading rear right ball
    #   f04.5 -> f13.5: Explosive rear-ball propulsion into low aerodynamic surge
    #   f13.5 -> f21.5: Lead-foot catch & grounded braking absorption
    #   f21.5 -> f36.0: Elastic upward recoil back into Chudan ready stance
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (4.5, v3(-0.024, 0.032, 0.832)),
        (9.5, v3(0.014, -0.095, 0.822)),
        (13.5, v3(0.034, -0.155, 0.798)),
        (17.5, v3(0.036, -0.136, 0.808)),
        (21.5, v3(0.022, -0.084, 0.822)),
        (27.0, v3(0.008, -0.028, 0.890)),
        (32.0, v3(0.002, -0.006, 0.928)),
        (36.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (4.5, (15.0, -22.5, -3.6)),
        (9.5, (22.5, -16.0, -1.2)),
        (13.5, (24.0, -10.5, 2.5)),
        (17.5, (20.0, -7.0, 3.2)),
        (21.5, (14.5, -14.0, 1.5)),
        (27.0, (8.8, -16.0, 0.4)),
        (32.0, (5.4, -14.6, 0.0)),
        (36.0, r_hips_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Spine Counter-Torque (Trails Hips by ~1.5f)
    #   Negative spine_yaw drives the left shoulder forward like a blade while
    #   opening the right shoulder back to stream the lightsaber cleanly clear.
    # -------------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (5.5, (15.5, -4.0, 2.4)),
        (11.0, (21.5, -14.5, 4.0)),
        (15.0, (22.5, -16.5, 3.0)),
        (19.0, (17.0, -7.0, 0.6)),
        (23.0, (12.0, 2.5, -1.4)),
        (28.5, (9.4, 6.4, -0.4)),
        (33.0, (8.3, 6.1, 0.0)),
        (36.0, r_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Level Horizon-Locked Head Tracking
    #   Eyes stay fiercely fixed on the forward target over the leading shoulder.
    # -------------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (5.0, (5.2, 2.6, -1.2)),
        (11.5, (6.0, 3.4, -1.8)),
        (16.0, (4.8, 1.8, -0.9)),
        (22.0, (3.4, -0.8, 0.7)),
        (28.5, (2.4, -0.2, 0.2)),
        (36.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Grounded Explosive Footwork (Anatomical Continuous Knee Poles)
    #   - Rear right ball anchors & drives explosively (f00..f10) into triple
    #     extension, peels smoothly into airborne trail (f11..f20), plants
    #     solidly at f21 (0.35s) to stabilize braking.
    #   - Lead left foot lifts cleanly into explosive knee drive (f04..f14)
    #     with clear boot visibility ahead of parted cloak, strikes & plants
    #     rock-solid at f15.5 (0.26s) to brake dash momentum, holds anchored
    #     through f22.5, then glides back smoothly (f23..f33).
    # -------------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (2.5, v3(0.181, -0.212, FOOT_SOLE_Z)),
        (6.0, v3(0.190, -0.262, FOOT_SOLE_Z + 0.082)),
        (10.0, v3(0.205, -0.395, FOOT_SOLE_Z + 0.145)),
        (13.5, v3(0.212, -0.462, FOOT_SOLE_Z + 0.062)),
        (15.5, v3(0.214, -0.478, FOOT_SOLE_Z)),
        (22.5, v3(0.214, -0.478, FOOT_SOLE_Z)),
        (26.5, v3(0.202, -0.365, FOOT_SOLE_Z + 0.028)),
        (30.5, v3(0.186, -0.248, FOOT_SOLE_Z + 0.012)),
        (33.0, r_l_foot),
        (36.0, r_l_foot),
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0),
        (3.0, 11.0),
        (10.0, 6.0),
        (15.5, 10.0),
        (22.5, 10.5),
        (27.5, 11.5),
        (33.0, 12.0),
        (36.0, 12.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (3.0, 7.0),
        (6.0, 14.0),
        (10.0, -5.0),
        (13.5, -7.5),
        (15.5, 0.0),
        (22.5, 0.0),
        (26.5, 8.5),
        (30.5, 4.0),
        (33.0, 0.0),
        (36.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (6.0, 2.0),
        (10.0, 1.5),
        (15.5, 0.0),
        (22.5, 0.0),
        (26.5, 1.2),
        (33.0, 0.0),
        (36.0, 0.0),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (4.5, v3(-0.200, 0.235, FOOT_SOLE_Z)),
        (8.5, v3(-0.198, 0.372, FOOT_SOLE_Z)),
        (10.5, v3(-0.198, 0.432, FOOT_SOLE_Z + 0.024)),
        (14.5, v3(-0.208, 0.468, FOOT_SOLE_Z + 0.172)),
        (18.0, v3(-0.205, 0.365, FOOT_SOLE_Z + 0.088)),
        (21.0, v3(-0.205, 0.265, FOOT_SOLE_Z)),
        (26.5, v3(-0.204, 0.222, FOOT_SOLE_Z)),
        (31.5, v3(-0.201, 0.203, FOOT_SOLE_Z)),
        (36.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0),
        (4.5, -19.0),
        (8.5, -11.0),
        (14.5, -10.0),
        (18.0, -16.0),
        (21.0, -22.0),
        (26.5, -26.0),
        (32.0, -27.8),
        (36.0, -28.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (4.5, 24.0),
        (8.5, 42.0),
        (11.0, 48.0),
        (14.5, 46.0),
        (18.0, 26.0),
        (21.0, 14.0),
        (26.5, 4.0),
        (31.5, 0.0),
        (36.0, 0.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0),
        (4.5, -2.0),
        (10.5, -1.2),
        (18.0, -1.5),
        (21.0, -1.0),
        (28.0, 0.0),
        (36.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Right Arm & Lightsaber Sweep (RightHand +X = blade_dir)
    #   Sweeps cleanly out to the right flank -> streams long & unmistakable
    #   outward-right, rearward, and diagonally up well clear of legs/robes ->
    #   whips smoothly around into forward threat guard on grounded plant.
    # -------------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (5.0, v3(-0.33, -0.23, 0.97)),
        (10.0, v3(-0.45, -0.10, 0.90)),
        (14.5, v3(-0.46, -0.05, 0.88)),
        (20.5, v3(-0.36, -0.21, 0.92)),
        (25.5, v3(-0.23, -0.32, 1.01)),
        (30.5, v3(-0.12, -0.36, 1.095)),
        (33.5, v3(-0.088, -0.36, 1.114)),
        (36.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (5.0, safe_norm(v3(-0.48, -0.58, 0.66))),
        (10.0, safe_norm(v3(-0.80, 0.14, 0.58))),
        (14.5, safe_norm(v3(-0.82, 0.24, 0.52))),
        (20.5, safe_norm(v3(-0.52, -0.62, 0.59))),
        (25.5, safe_norm(v3(-0.04, -0.87, 0.49))),
        (30.5, safe_norm(v3(0.24, -0.84, 0.49))),
        (33.5, safe_norm(v3(0.30, -0.825, 0.482))),
        (36.0, r_blade_dir),
    ]
    # Continuous anatomical palm hemisphere stays near-orthogonal to blade_dir
    palm_hint_keys = [
        (0.0, r_palm),
        (5.0, safe_norm(v3(0.42, -0.56, -0.71))),
        (10.0, safe_norm(v3(-0.14, -0.88, -0.45))),
        (14.5, safe_norm(v3(-0.28, -0.86, -0.42))),
        (20.5, safe_norm(v3(0.28, -0.72, -0.64))),
        (25.5, safe_norm(v3(0.58, -0.16, -0.80))),
        (30.5, safe_norm(v3(0.66, 0.24, -0.54))),
        (33.5, safe_norm(v3(0.655, 0.33, -0.47))),
        (36.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (5.0, safe_norm(v3(-0.66, 0.52, -0.54))),
        (10.0, safe_norm(v3(-0.46, 0.54, -0.70))),
        (14.5, safe_norm(v3(-0.42, 0.56, -0.71))),
        (20.5, safe_norm(v3(-0.56, 0.50, -0.66))),
        (25.5, safe_norm(v3(-0.68, 0.52, -0.51))),
        (30.5, safe_norm(v3(-0.74, 0.54, -0.39))),
        (36.0, r_re_pole),
    ]

    # -------------------------------------------------------------------------
    # Stage 6: Left Arm Contralateral Balance & Seamless Two-Hand Hilt Regather
    #   Opens cleanly outward-left into negative space for crisp martial dash
    #   silhouette, then sweeps smoothly back to exact 2H lower-hilt grip.
    # -------------------------------------------------------------------------
    l_hand_pos_keys = [
        (0.0, r_l_hand_pos),
        (4.5, v3(0.18, -0.38, 0.99)),
        (10.0, v3(0.42, -0.48, 0.99)),
        (14.5, v3(0.45, -0.36, 0.97)),
        (20.5, v3(0.30, -0.40, 0.97)),
        (25.5, v3(0.06, -0.34, 1.02)),
        (30.5, v3(-0.095, -0.268, 1.050)),
        (33.5, v3(-0.118, -0.253, 1.054)),
        (36.0, r_l_hand_pos),
    ]
    l_hand_grip_keys = [
        (0.0, r_l_hand_grip),
        (5.0, safe_norm(v3(0.10, -0.62, 0.78))),
        (10.0, safe_norm(v3(-0.08, -0.40, 0.91))),
        (14.5, safe_norm(v3(-0.10, -0.34, 0.93))),
        (20.5, safe_norm(v3(0.02, -0.54, 0.84))),
        (25.5, safe_norm(v3(0.18, -0.74, 0.65))),
        (30.5, safe_norm(v3(0.29, -0.81, 0.51))),
        (36.0, r_l_hand_grip),
    ]
    l_hand_palm_keys = [
        (0.0, r_l_hand_palm),
        (5.0, safe_norm(v3(-0.84, -0.40, 0.14))),
        (10.0, safe_norm(v3(-0.87, -0.40, -0.28))),
        (14.5, safe_norm(v3(-0.86, -0.44, -0.26))),
        (20.5, safe_norm(v3(-0.85, -0.36, -0.10))),
        (25.5, safe_norm(v3(-0.82, -0.36, 0.24))),
        (30.5, safe_norm(v3(-0.77, -0.40, 0.48))),
        (36.0, r_l_hand_palm),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (5.0, safe_norm(v3(0.76, 0.54, -0.36))),
        (10.0, safe_norm(v3(0.80, 0.50, -0.33))),
        (14.5, safe_norm(v3(0.82, 0.48, -0.31))),
        (20.5, safe_norm(v3(0.78, 0.52, -0.34))),
        (26.0, safe_norm(v3(0.76, 0.54, -0.35))),
        (36.0, r_le_pole),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (5.0, 0.30),
        (11.0, 0.34),
        (15.5, 0.33),
        (21.5, 0.29),
        (28.0, 0.25),
        (36.0, r_shrug),
    ]
    l_release_keys = [
        (0.0, 0.0),
        (3.0, 0.45),
        (7.0, 1.0),
        (22.0, 1.0),
        (28.0, 0.25),
        (31.5, 0.0),
        (36.0, 0.0),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            spec = ready
            hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        else:
            f = float(fr)
            lf = _eval_pchip_vec(l_foot_keys, f)
            rf = _eval_pchip_vec(r_foot_keys, f)
            l_yaw = _eval_pchip_scalar(l_foot_yaw_keys, f)
            l_pitch = _eval_pchip_scalar(l_foot_pitch_keys, f)
            l_roll = _eval_pchip_scalar(l_foot_roll_keys, f)
            r_yaw = _eval_pchip_scalar(r_foot_yaw_keys, f)
            r_pitch = _eval_pchip_scalar(r_foot_pitch_keys, f)
            r_roll = _eval_pchip_scalar(r_foot_roll_keys, f)
            rel_w = clamp(_eval_pchip_scalar(l_release_keys, f), 0.0, 1.0)

            spec = make_pose(
                hips_pos=_eval_pchip_vec(hips_pos_keys, f),
                hips_rot=_eval_pchip_tuple3(hips_rot_keys, f),
                spine_rot=_eval_pchip_tuple3(spine_rot_keys, f),
                head_rot=_eval_pchip_tuple3(head_rot_keys, f),
                head_world_lock=True,
                l_foot=lf,
                l_foot_yaw=l_yaw,
                l_foot_pitch=l_pitch,
                l_foot_roll=l_roll,
                r_foot=rf,
                r_foot_yaw=r_yaw,
                r_foot_pitch=r_pitch,
                r_foot_roll=r_roll,
                toe_flat=False,
                arm_mode="saber_1h",
                hilt_pos=_eval_pchip_vec(hilt_pos_keys, f),
                blade_dir=_eval_pchip_dir(blade_dir_keys, f),
                hilt_palm_hint=_eval_pchip_dir(palm_hint_keys, f),
                l_hand_pos=_eval_pchip_vec(l_hand_pos_keys, f),
                l_hand_grip=_eval_pchip_dir(l_hand_grip_keys, f),
                l_hand_palm=_eval_pchip_dir(l_hand_palm_keys, f),
                r_elbow_pole=_eval_pchip_dir(r_elbow_keys, f),
                l_elbow_pole=_eval_pchip_dir(l_elbow_keys, f),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers=("grip_saber", "force_claw", rel_w * 0.80) if rel_w > 1e-3 else "grip_saber",
            )
            hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
            _apply_continuous_toe_bend(rig, wr, "L", lf.z, l_yaw, l_pitch, l_roll)
            _apply_continuous_toe_bend(rig, wr, "R", rf.z, r_yaw, r_pitch, r_roll)

        prev_wr = wr
        frames.append((hp, wr))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=24.0)
    _enforce_dodge_robe_clearance(rig, frames)
    _, fs = ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(13.5 / FPS, 2),
        "footsteps": fs if fs else [0.26, 0.35],
    }
    return frames, meta
