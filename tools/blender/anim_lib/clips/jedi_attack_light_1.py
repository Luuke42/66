"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_1 (jedi)
Ghost of Tsushima / Jedi: Survivor Kesa-giri high-right to low-left diagonal slash.
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    clamp,
    ground_clip_feet,
    jedi_ready_pose,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_attack_light_1"
VARIANT = "jedi"

TOTAL_FRAMES = 48  # 0.80s at 60 FPS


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
    # Zero-velocity boundary tangents so start/end join jedi_ready_pose seamlessly.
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


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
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
    r_re_pole = safe_norm(ready["r_elbow_pole"])
    r_le_pole = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # -------------------------------------------------------------------------
    # Stage 1: Root & Hips (leads the kinetic chain — peaks coil at f08.0,
    # fires forward-left ahead of torso through f12-f20, transfers weight
    # cleanly over the planted lead leg with balanced pelvis height so the
    # outer robe clears both thighs cleanly, absorbs f24, rises into poised
    # zanshin f31, and gathers smoothly back to ready at f48)
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (4.0, v3(-0.024, 0.028, 0.916)),
        (8.0, v3(-0.048, 0.050, 0.896)),
        (12.5, v3(-0.004, -0.042, 0.890)),
        (16.5, v3(0.032, -0.112, 0.886)),
        (20.5, v3(0.048, -0.134, 0.884)),
        (24.5, v3(0.050, -0.138, 0.882)),
        (31.5, v3(0.034, -0.098, 0.902)),
        (40.0, v3(0.012, -0.034, 0.926)),
        (48.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (4.0, (4.8, -26.0, -2.2)),
        (8.0, (5.2, -36.0, -3.8)),
        (12.5, (5.4, -6.0, 0.8)),
        (16.5, (5.6, 18.0, 2.6)),
        (20.5, (5.8, 30.0, 3.6)),
        (24.5, (6.0, 32.0, 3.8)),
        (31.5, (5.4, 21.0, 2.0)),
        (40.0, (4.5, 1.0, 0.5)),
        (48.0, r_hips_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Spine Counter-Torque (trails hips by ~1.5 frames for elastic
    # X-factor stretch at f09.5, carries athletic forward cutting lean in the
    # upper torso so hips stay balanced and outer robe clears thighs cleanly)
    # -------------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (4.5, (5.2, -9.0, -2.5)),
        (9.5, (2.6, -24.0, -5.2)),
        (13.5, (8.4, -2.0, 0.8)),
        (17.5, (13.2, 14.5, 3.6)),
        (22.0, (15.0, 21.0, 4.6)),
        (26.0, (15.2, 22.0, 4.4)),
        (33.0, (11.5, 12.0, 2.0)),
        (41.0, (8.8, 7.0, 0.5)),
        (48.0, r_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Horizon-Locked Head Tracking (eyes stay fixed on target while
    # subtly counter-tilting during coil and leaning into the strike apex)
    # -------------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (9.0, (1.0, 4.0, -2.2)),
        (16.5, (4.5, -1.5, 1.6)),
        (24.0, (4.0, -3.5, 2.0)),
        (32.0, (2.6, -1.8, 0.8)),
        (41.0, (2.2, -0.4, 0.2)),
        (48.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Grounded Footwork (front left foot performs crisp fumi-komi step
    # planting solidly at f15 / 0.25s, locked planted through strike & zanshin,
    # then executes a clean low suri-ashi recovery glide; rear right foot stays
    # anchored on ball of foot pivoting & driving heel upward into the strike)
    # -------------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (3.5, r_l_foot),
        (8.5, v3(0.198, -0.250, FOOT_SOLE_Z + 0.044)),
        (13.0, v3(0.214, -0.278, FOOT_SOLE_Z + 0.016)),
        (15.0, v3(0.218, -0.285, FOOT_SOLE_Z)),
        (32.5, v3(0.218, -0.285, FOOT_SOLE_Z)),
        (36.0, v3(0.210, -0.270, FOOT_SOLE_Z + 0.014)),
        (41.0, v3(0.193, -0.242, FOOT_SOLE_Z + 0.018)),
        (45.0, r_l_foot),
        (48.0, r_l_foot),
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0),
        (3.5, 12.0),
        (8.5, 14.5),
        (15.0, 12.0),
        (32.5, 12.0),
        (41.0, 13.0),
        (45.0, 12.0),
        (48.0, 12.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (3.5, 3.0),
        (8.5, 7.5),
        (13.0, 2.5),
        (15.0, 0.0),
        (32.5, 0.0),
        (36.5, 2.5),
        (41.0, 2.0),
        (45.0, 0.0),
        (48.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (8.5, 2.0),
        (15.0, 0.0),
        (32.5, 0.0),
        (48.0, 0.0),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (8.0, v3(-0.205, 0.205, FOOT_SOLE_Z)),
        (24.0, v3(-0.195, 0.190, FOOT_SOLE_Z)),
        (32.5, v3(-0.198, 0.194, FOOT_SOLE_Z)),
        (48.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0),
        (8.0, -35.0),
        (14.5, -24.0),
        (21.0, -14.0),
        (25.0, -12.0),
        (32.0, -17.0),
        (40.5, -24.5),
        (48.0, -28.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (8.0, 5.5),
        (14.5, 15.5),
        (21.0, 24.5),
        (25.0, 25.5),
        (32.0, 14.5),
        (40.5, 4.5),
        (48.0, 0.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0),
        (8.0, -2.5),
        (21.0, 3.5),
        (32.0, 1.5),
        (48.0, 0.0),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Clavicle, Arms & Two-Handed Lightsaber Whip Arc (trails spine
    # by ~1.5 frames — crisp high-right Hassō chamber at f09.5 -> explosive
    # diagonal sweep already visibly descending at f13 -> smooth bell peak
    # across f15-f18 apex -> wide low-left follow-through f20-f24 -> breathing
    # zanshin f27 -> rising high-guard flourish f34 -> Chudan ready f48)
    # -------------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (5.0, v3(-0.20, -0.32, 1.31)),
        (9.5, v3(-0.30, -0.24, 1.46)),
        (13.0, v3(-0.18, -0.49, 1.39)),
        (16.5, v3(0.05, -0.64, 1.19)),
        (20.0, v3(0.26, -0.59, 1.02)),
        (24.5, v3(0.32, -0.54, 0.97)),
        (29.0, v3(0.27, -0.51, 1.03)),
        (34.5, v3(0.14, -0.46, 1.13)),
        (41.0, v3(0.00, -0.41, 1.14)),
        (48.0, r_hilt_pos),
    ]
    # Diagonal Kesa-giri cutting plane peaking smoothly through f15-f18,
    # sweeping out-left-up along a clean Kenjutsu rising-guard recovery arc
    # (keeps blade well clear of both camera foreshortening and RightForeArm).
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (5.0, safe_norm(v3(-0.12, -0.28, 0.95))),
        (9.5, safe_norm(v3(-0.42, 0.34, 0.84))),
        (13.0, safe_norm(v3(-0.12, -0.56, 0.82))),
        (16.5, safe_norm(v3(0.32, -0.92, 0.22))),
        (20.0, safe_norm(v3(0.76, -0.52, -0.39))),
        (24.5, safe_norm(v3(0.84, -0.28, -0.47))),
        (29.0, safe_norm(v3(0.80, -0.22, -0.14))),
        (34.5, safe_norm(v3(0.66, -0.34, 0.46))),
        (41.0, safe_norm(v3(0.44, -0.66, 0.61))),
        (48.0, r_blade_dir),
    ]
    # Keep palm hint strictly in the same anatomical hemisphere & near-orthogonal
    # to blade_dir at every phase (eliminates forearm-twist spikes & wrist flips).
    palm_hint_keys = [
        (0.0, r_palm),
        (5.0, safe_norm(v3(0.82, 0.38, -0.18))),
        (9.5, safe_norm(v3(0.88, 0.34, 0.16))),
        (13.0, safe_norm(v3(0.90, 0.32, -0.02))),
        (16.5, safe_norm(v3(0.84, 0.36, -0.24))),
        (20.0, safe_norm(v3(0.62, 0.64, -0.16))),
        (24.5, safe_norm(v3(0.46, 0.76, -0.08))),
        (29.0, safe_norm(v3(0.42, 0.80, -0.14))),
        (34.5, safe_norm(v3(0.66, 0.56, -0.28))),
        (41.0, safe_norm(v3(0.68, 0.42, -0.38))),
        (48.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (5.0, safe_norm(v3(-0.82, 0.42, -0.38))),
        (9.5, safe_norm(v3(-0.86, 0.28, -0.42))),
        (13.0, safe_norm(v3(-0.84, 0.36, -0.40))),
        (16.5, safe_norm(v3(-0.78, 0.40, -0.48))),
        (20.0, safe_norm(v3(-0.66, 0.24, -0.71))),
        (24.5, safe_norm(v3(-0.58, 0.14, -0.80))),
        (29.0, safe_norm(v3(-0.62, 0.24, -0.75))),
        (34.5, safe_norm(v3(-0.70, 0.40, -0.60))),
        (41.0, safe_norm(v3(-0.74, 0.50, -0.45))),
        (48.0, r_re_pole),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (5.0, safe_norm(v3(0.76, 0.10, -0.64))),
        (9.5, safe_norm(v3(0.74, -0.42, -0.52))),
        (13.0, safe_norm(v3(0.78, 0.10, -0.62))),
        (16.5, safe_norm(v3(0.80, 0.34, -0.49))),
        (20.0, safe_norm(v3(0.83, 0.42, -0.36))),
        (24.5, safe_norm(v3(0.84, 0.46, -0.28))),
        (29.0, safe_norm(v3(0.84, 0.48, -0.26))),
        (34.5, safe_norm(v3(0.82, 0.52, -0.26))),
        (41.0, safe_norm(v3(0.78, 0.54, -0.32))),
        (48.0, r_le_pole),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (5.0, 0.29),
        (9.5, 0.36),
        (13.0, 0.34),
        (16.5, 0.32),
        (20.0, 0.29),
        (24.5, 0.26),
        (32.0, 0.25),
        (41.0, 0.24),
        (48.0, r_shrug),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            spec = ready
        else:
            f = float(fr)
            spec = make_pose(
                hips_pos=_eval_pchip_vec(hips_pos_keys, f),
                hips_rot=_eval_pchip_tuple3(hips_rot_keys, f),
                spine_rot=_eval_pchip_tuple3(spine_rot_keys, f),
                head_rot=_eval_pchip_tuple3(head_rot_keys, f),
                head_world_lock=True,
                l_foot=_eval_pchip_vec(l_foot_keys, f),
                l_foot_yaw=_eval_pchip_scalar(l_foot_yaw_keys, f),
                l_foot_pitch=_eval_pchip_scalar(l_foot_pitch_keys, f),
                l_foot_roll=_eval_pchip_scalar(l_foot_roll_keys, f),
                r_foot=_eval_pchip_vec(r_foot_keys, f),
                r_foot_yaw=_eval_pchip_scalar(r_foot_yaw_keys, f),
                r_foot_pitch=_eval_pchip_scalar(r_foot_pitch_keys, f),
                r_foot_roll=_eval_pchip_scalar(r_foot_roll_keys, f),
                arm_mode="saber_2h",
                hilt_pos=_eval_pchip_vec(hilt_pos_keys, f),
                blade_dir=_eval_pchip_dir(blade_dir_keys, f),
                hilt_palm_hint=_eval_pchip_dir(palm_hint_keys, f),
                r_elbow_pole=_eval_pchip_dir(r_elbow_keys, f),
                l_elbow_pole=_eval_pchip_dir(l_elbow_keys, f),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers="grip_saber",
            )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": [0.20, 0.36],
        "apex_sec": 0.28,
        "footsteps": [0.25],
    }
    return frames, meta
