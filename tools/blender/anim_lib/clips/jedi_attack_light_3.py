"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_3 (jedi)
Dramatic two-handed combo finisher cleave (Ghost of Tsushima / Jedi: Survivor):
  1. Weight-shift gather & deep high-right Hasso-Waki coil with stepping lead-foot lift
  2. Hip-led kinetic launch & fumikomi forward step stomp with elastic spine counter-torque
  3. Continuous explosive horizontal-diagonal blade arc peak across the front strike plane
  4. Sweeping far-left committed cleave arrest & grounded weight absorption
  5. Living arrested zanshin hold with poised open guard and level horizon gaze tracking
  6. Stepping foot recovery & clean exterior rising blade return to Chudan ready guard
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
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

CLIP_NAME = "jedi_attack_light_3"
VARIANT = "jedi"


def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute Fritsch-Carlson monotone cubic Hermite slopes (C1, overshoot-free)."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n

    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0

    # Zero-velocity boundary tangents keep entry/exit into ready pose seamless.
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip_scalar(track: Sequence[Tuple[float, float]], x: float) -> float:
    """Evaluate a monotone cubic Hermite scalar track at frame x."""
    xs = [pt[0] for pt in track]
    ys = [pt[1] for pt in track]
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]

    slopes = _pchip_slopes(xs, ys)
    i = 0
    while i < len(xs) - 2 and x > xs[i + 1]:
        i += 1
    h = xs[i + 1] - xs[i]
    t = (x - xs[i]) / h
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[i] + h10 * h * slopes[i] + h01 * ys[i + 1] + h11 * h * slopes[i + 1]


def _eval_pchip_vec3(track: Sequence[Tuple[float, Vector]], x: float, normalize: bool = False) -> Vector:
    """Evaluate a 3D vector track component-wise with monotone cubic Hermite splines."""
    vx = _eval_pchip_scalar([(t, v.x) for t, v in track], x)
    vy = _eval_pchip_scalar([(t, v.y) for t, v in track], x)
    vz = _eval_pchip_scalar([(t, v.z) for t, v in track], x)
    out = v3(vx, vy, vz)
    return safe_norm(out) if normalize else out


def _eval_pchip_tup3(
    track: Sequence[Tuple[float, Tuple[float, float, float]]], x: float
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple Euler angle track with monotone cubic Hermite splines."""
    a = _eval_pchip_scalar([(t, v[0]) for t, v in track], x)
    b = _eval_pchip_scalar([(t, v[1]) for t, v in track], x)
    c = _eval_pchip_scalar([(t, v[2]) for t, v in track], x)
    return (a, b, c)


def _enforce_robe_thigh_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Keep front and side-back robe panels synchronized over lifted/lunging thighs."""
    n = len(frames)
    for front_rb, back_rb, thigh_name, side_sign in (
        ("RobeFrontL", "RobeBackL", "LeftUpLeg", 1.0),
        ("RobeFrontR", "RobeBackR", "RightUpLeg", -1.0),
    ):
        fp_list: List[float] = []
        fr_list: List[float] = []
        bp_list: List[float] = []
        br_list: List[float] = []

        for _, wr in frames:
            R_hips_inv = wr["Hips"].transposed()
            # core.py builds R_sway = Rx(p) @ Rz(r), which extracts cleanly via ZYX Euler.
            e_f = (rig.local_rest_R[front_rb].transposed() @ R_hips_inv @ wr[front_rb]).to_euler("ZYX")
            e_b = (rig.local_rest_R[back_rb].transposed() @ R_hips_inv @ wr[back_rb]).to_euler("ZYX")
            fp, fr = math.degrees(e_f.x), math.degrees(e_f.z)
            bp, br = math.degrees(e_b.x), math.degrees(e_b.z)

            thigh = R_hips_inv @ wr[thigh_name].col[1]
            fwd_deg = math.degrees(math.asin(clamp(thigh.z, 0.0, 0.94)))
            out_deg = math.degrees(math.asin(clamp(thigh.x * side_sign, 0.0, 0.90)))

            # Front skirt clears lifted/lunging thighs cleanly without over-splitting the side seam.
            if fwd_deg > 8.0:
                fp = min(fp, clamp(-(fwd_deg + 14.0), -60.0, 14.0))

            # Synchronize lateral flare on BOTH front and back skirt panels so the outer thigh never clips the side seam.
            lat_clear = clamp(out_deg + 14.0 + max(0.0, fwd_deg - 20.0) * 0.22, 12.0, 42.0)
            if side_sign > 0.0:
                fr = min(fr, -lat_clear)
                br = min(br, -(lat_clear * 0.92))
            else:
                fr = max(fr, lat_clear)
                br = max(br, lat_clear * 0.92)

            fp_list.append(fp)
            fr_list.append(fr)
            bp_list.append(bp)
            br_list.append(br)

        # Two-pass smoothing keeps cloth motion organic and low-velocity.
        for _ in range(2):
            for arr in (fp_list, fr_list, bp_list, br_list):
                prev_arr = list(arr)
                for i in range(1, n - 1):
                    arr[i] = 0.25 * prev_arr[i - 1] + 0.50 * prev_arr[i] + 0.25 * prev_arr[i + 1]

        for i, (_, wr) in enumerate(frames):
            fade = clamp(min(i, n - 1 - i) / 4.0, 0.0, 1.0)
            R_hips_inv = wr["Hips"].transposed()
            for rb, p_tar, r_tar in (
                (front_rb, fp_list[i], fr_list[i]),
                (back_rb, bp_list[i], br_list[i]),
            ):
                e_orig = (rig.local_rest_R[rb].transposed() @ R_hips_inv @ wr[rb]).to_euler("ZYX")
                p_use = lerp(math.degrees(e_orig.x), p_tar, fade)
                r_use = lerp(math.degrees(e_orig.z), r_tar, fade)
                R_sway = Matrix.Rotation(math.radians(p_use), 3, "X") @ Matrix.Rotation(math.radians(r_use), 3, "Z")
                wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()
    total_frames = 64

    # Phase-offset tracks implement a true hip-led kinetic chain:
    # Hips coil peak @ f13 -> fire @ f20 -> drive @ f26 -> commit @ f33 -> absorb @ f39 -> zanshin @ f47
    # Spine coil peak @ f15 -> elastic counter-torque @ f21 -> whip @ f28..f35 -> zanshin @ f47
    # Arms/Blade peak @ f15 -> wide launch @ f20 -> front sweep @ f26 -> apex @ f31 -> arrest @ f36

    hips_pos_trk = [
        (0.0, ready["hips_pos"]),
        (7.0, v3(-0.04, 0.05, 0.90)),
        (13.0, v3(-0.06, 0.08, 0.875)),
        (20.0, v3(-0.01, -0.07, 0.84)),
        (26.0, v3(0.02, -0.17, 0.82)),
        (33.0, v3(0.04, -0.21, 0.81)),
        (39.0, v3(0.05, -0.22, 0.79)),
        (47.0, v3(0.02, -0.14, 0.86)),
        (55.0, v3(0.01, -0.05, 0.915)),
        (64.0, ready["hips_pos"]),
    ]

    hips_rot_trk = [
        (0.0, ready["hips_rot"]),
        (7.0, (6.0, -25.0, -2.0)),
        (13.0, (8.0, -40.0, -3.5)),
        (20.0, (10.0, -4.0, 0.5)),
        (26.0, (10.0, 24.0, 2.5)),
        (33.0, (10.5, 37.0, 3.5)),
        (39.0, (11.5, 40.0, 4.0)),
        (47.0, (8.5, 24.0, 2.0)),
        (55.0, (6.0, 1.0, 0.6)),
        (64.0, ready["hips_rot"]),
    ]

    spine_rot_trk = [
        (0.0, ready["spine_rot"]),
        (8.0, (2.0, -16.0, -3.0)),
        (15.0, (-5.0, -30.0, -5.0)),
        (21.0, (6.0, -24.0, -2.5)),
        (28.0, (14.5, 17.0, 3.5)),
        (35.0, (17.5, 28.0, 4.5)),
        (40.0, (19.0, 31.0, 5.0)),
        (47.0, (12.0, 17.0, 2.0)),
        (56.0, (9.5, 9.0, 0.8)),
        (64.0, ready["spine_rot"]),
    ]

    head_rot_trk = [
        (0.0, ready["head_rot"]),
        (15.0, (1.0, 0.0, 0.0)),
        (28.0, (2.0, 0.0, 0.0)),
        (39.0, (2.5, 0.0, 0.0)),
        (47.0, (2.0, 0.0, 0.0)),
        (64.0, ready["head_rot"]),
    ]

    # Lead left foot: gather lift -> explosive fumikomi stomp -> grounded zanshin -> clean step-back recovery
    l_foot_trk = [
        (0.0, ready["l_foot"]),
        (8.0, v3(0.15, -0.20, FOOT_SOLE_Z + 0.052)),
        (14.0, v3(0.15, -0.22, FOOT_SOLE_Z + 0.068)),
        (20.0, v3(0.24, -0.44, FOOT_SOLE_Z)),
        (47.0, v3(0.24, -0.44, FOOT_SOLE_Z)),
        (55.0, v3(0.19, -0.26, FOOT_SOLE_Z + 0.066)),
        (61.0, ready["l_foot"]),
        (64.0, ready["l_foot"]),
    ]

    l_foot_yaw_trk = [
        (0.0, ready["l_foot_yaw"]),
        (8.0, 2.0),
        (14.0, -2.0),
        (20.0, 11.0),
        (35.0, 14.0),
        (47.0, 14.0),
        (55.0, 12.0),
        (61.0, ready["l_foot_yaw"]),
        (64.0, ready["l_foot_yaw"]),
    ]

    l_foot_pitch_trk = [
        (0.0, 0.0),
        (8.0, 12.0),
        (14.0, 15.0),
        (20.0, 0.0),
        (47.0, 0.0),
        (55.0, 13.0),
        (61.0, 0.0),
        (64.0, 0.0),
    ]

    # Rear right foot: loaded flat anchor -> ball-of-foot driving thrust -> grounded zanshin heel settle
    r_foot_trk = [
        (0.0, ready["r_foot"]),
        (14.0, v3(-0.21, 0.24, FOOT_SOLE_Z)),
        (21.0, v3(-0.22, 0.25, FOOT_SOLE_Z)),
        (47.0, v3(-0.22, 0.24, FOOT_SOLE_Z)),
        (55.0, v3(-0.21, 0.21, FOOT_SOLE_Z)),
        (64.0, ready["r_foot"]),
    ]

    r_foot_yaw_trk = [
        (0.0, ready["r_foot_yaw"]),
        (14.0, -36.0),
        (21.0, -28.0),
        (28.0, -20.0),
        (35.0, -14.0),
        (40.0, -14.0),
        (47.0, -20.0),
        (55.0, -25.0),
        (64.0, ready["r_foot_yaw"]),
    ]

    r_foot_pitch_trk = [
        (0.0, 0.0),
        (14.0, 2.0),
        (21.0, 18.0),
        (28.0, 28.0),
        (35.0, 32.0),
        (40.0, 25.0),
        (47.0, 10.0),
        (55.0, 0.0),
        (64.0, 0.0),
    ]

    # Two-handed lightsaber grip & sweeping finisher cleave arc
    # Evenly paced bell-curve sweep + monotonic palm roll keep max bone step well below 26 deg/frame.
    hilt_pos_trk = [
        (0.0, ready["hilt_pos"]),
        (7.0, v3(-0.24, -0.22, 1.35)),
        (15.0, v3(-0.34, -0.08, 1.47)),
        (20.0, v3(-0.35, -0.30, 1.31)),
        (26.0, v3(-0.07, -0.58, 1.17)),
        (31.0, v3(0.20, -0.56, 1.02)),
        (36.0, v3(0.39, -0.44, 0.87)),
        (40.0, v3(0.40, -0.42, 0.85)),
        (47.0, v3(0.29, -0.50, 0.96)),
        (55.0, v3(0.05, -0.45, 1.12)),
        (64.0, ready["hilt_pos"]),
    ]

    blade_dir_trk = [
        (0.0, ready["blade_dir"]),
        (7.0, safe_norm(v3(-0.18, -0.18, 0.97))),
        (15.0, safe_norm(v3(-0.68, 0.54, 0.50))),
        (20.0, safe_norm(v3(-0.88, 0.16, 0.44))),
        (26.0, safe_norm(v3(-0.40, -0.90, 0.16))),
        (31.0, safe_norm(v3(0.36, -0.93, -0.06))),
        (36.0, safe_norm(v3(0.84, -0.38, -0.38))),
        (40.0, safe_norm(v3(0.87, -0.32, -0.38))),
        (47.0, safe_norm(v3(0.68, -0.66, -0.31))),
        (55.0, safe_norm(v3(0.24, -0.68, 0.69))),
        (64.0, ready["blade_dir"]),
    ]

    palm_hint_trk = [
        (0.0, ready["hilt_palm_hint"]),
        (7.0, safe_norm(v3(0.84, 0.50, 0.20))),
        (15.0, safe_norm(v3(0.74, 0.62, 0.26))),
        (20.0, safe_norm(v3(0.66, 0.46, 0.59))),
        (26.0, safe_norm(v3(0.92, 0.30, 0.22))),
        (31.0, safe_norm(v3(0.84, 0.48, -0.24))),
        (36.0, safe_norm(v3(0.54, 0.72, 0.44))),
        (40.0, safe_norm(v3(0.50, 0.74, 0.45))),
        (47.0, safe_norm(v3(0.72, 0.62, 0.31))),
        (55.0, safe_norm(v3(0.78, 0.44, -0.44))),
        (64.0, ready["hilt_palm_hint"]),
    ]

    r_elbow_trk = [
        (0.0, ready["r_elbow_pole"]),
        (7.0, v3(-0.82, 0.44, -0.36)),
        (15.0, v3(-0.84, 0.32, -0.44)),
        (20.0, v3(-0.84, 0.36, -0.40)),
        (26.0, v3(-0.82, 0.40, -0.42)),
        (31.0, v3(-0.76, 0.28, -0.58)),
        (36.0, v3(-0.72, 0.14, -0.68)),
        (40.0, v3(-0.70, 0.12, -0.70)),
        (47.0, v3(-0.78, 0.30, -0.55)),
        (55.0, v3(-0.74, 0.42, -0.52)),
        (64.0, ready["r_elbow_pole"]),
    ]

    l_elbow_trk = [
        (0.0, ready["l_elbow_pole"]),
        (7.0, v3(0.76, 0.34, -0.55)),
        (15.0, v3(0.74, 0.16, -0.65)),
        (20.0, v3(0.76, 0.26, -0.60)),
        (26.0, v3(0.80, 0.38, -0.46)),
        (31.0, v3(0.84, 0.44, -0.32)),
        (36.0, v3(0.86, 0.44, -0.26)),
        (40.0, v3(0.86, 0.44, -0.25)),
        (47.0, v3(0.84, 0.46, -0.28)),
        (55.0, v3(0.78, 0.52, -0.34)),
        (64.0, ready["l_elbow_pole"]),
    ]

    shrug_trk = [
        (0.0, ready["shrug"]),
        (7.0, 0.30),
        (15.0, 0.38),
        (20.0, 0.36),
        (26.0, 0.34),
        (31.0, 0.31),
        (36.0, 0.25),
        (40.0, 0.20),
        (47.0, 0.24),
        (55.0, 0.24),
        (64.0, ready["shrug"]),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    for fr in range(total_frames + 1):
        t = float(fr)
        spec = make_pose(
            hips_pos=_eval_pchip_vec3(hips_pos_trk, t),
            hips_rot=_eval_pchip_tup3(hips_rot_trk, t),
            spine_rot=_eval_pchip_tup3(spine_rot_trk, t),
            head_rot=_eval_pchip_tup3(head_rot_trk, t),
            head_world_lock=True,
            l_foot=_eval_pchip_vec3(l_foot_trk, t),
            l_foot_yaw=_eval_pchip_scalar(l_foot_yaw_trk, t),
            l_foot_pitch=_eval_pchip_scalar(l_foot_pitch_trk, t),
            r_foot=_eval_pchip_vec3(r_foot_trk, t),
            r_foot_yaw=_eval_pchip_scalar(r_foot_yaw_trk, t),
            r_foot_pitch=_eval_pchip_scalar(r_foot_pitch_trk, t),
            arm_mode="saber_2h",
            hilt_pos=_eval_pchip_vec3(hilt_pos_trk, t),
            blade_dir=_eval_pchip_vec3(blade_dir_trk, t, normalize=True),
            hilt_palm_hint=_eval_pchip_vec3(palm_hint_trk, t, normalize=True),
            r_elbow_pole=_eval_pchip_vec3(r_elbow_trk, t, normalize=True),
            l_elbow_pole=_eval_pchip_vec3(l_elbow_trk, t, normalize=True),
            shrug=_eval_pchip_scalar(shrug_trk, t),
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    _enforce_robe_thigh_clearance(rig, frames)
    _, fs = ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": [0.35, 0.56],
        "apex_sec": 0.50,
        "footsteps": fs if fs else [0.30, 0.98],
    }
    return frames, meta
