"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_high_r (jedi)

AAA Soresu / Form III high-right blaster bolt deflection:
  - Frame 00 (0.00s): Canonical two-handed ready stance (seamless entry blend).
  - Frame 05-06.5 (0.08-0.11s): Snappy hip-led launch directly into the mirrored
    high-right diagonal intercept plane shielding head and right shoulder
    (no sluggish wind-up; hips lead -> spine counter-torques -> blade locks).
  - Frame 11-12 (0.18-0.20s): Controlled kinetic torque absorption as the bolt
    impacts the mid-upper blade; weight drops onto a braced rear heel catch-plant,
    upper torso absorbs rotational punch, blade kicks steeper back-right.
  - Frame 17.5-23.5 (0.29-0.39s): Active Soresu counter-redirect whip driven from
    hips through core over a high-forward arc (anatomical wrist angle throughout,
    zero forearm-twist singularity) into a decisive downrange bolt-return line.
  - Frame 29-31 (0.48-0.52s): Disciplined zanshin follow-through arcing cleanly
    back toward Chudan guard.
  - Frame 38 (0.63s): Grounded, organic return to exact canonical ready stance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    ROBE_BONES,
    MixamoCache,
    RigInfo,
    clamp,
    ground_clip_feet,
    jedi_ready_pose,
    lerp,
    make_pose,
    safe_norm,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_deflect_high_r"
VARIANT = "jedi"

TOTAL_FRAMES = 38  # 0.6333s at 60 FPS (+11.8% vs 34f baseline, well within +/-15%)


# ---------------------------------------------------------------------------
# Monotone-Safe Cubic Hermite Curve Evaluators (C1 Continuous, Zero Ringing)
# ---------------------------------------------------------------------------
def _compute_pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute Fritsch-Carlson monotone-preserving Hermite slopes.

    Preserves fluid non-zero velocity through passing waypoints (eliminating
    smoothstep stop-start pauses) while smoothly crossing zero at local extrema
    without cubic overshoot ringing.
    """
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    if n == 2:
        return [d[0], d[0]]

    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    # Crisp non-popping entry tangent & gentle non-frozen exit settle
    m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / max(h[0] + h[1], 1e-6)
    if m0 * d[0] <= 0.0:
        m0 = 0.0
    elif abs(m0) > 2.2 * abs(d[0]):
        m0 = math.copysign(2.2 * abs(d[0]), d[0])
    m[0] = m0 * 0.55

    mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / max(h[-1] + h[-2], 1e-6)
    if mn * d[-1] <= 0.0:
        mn = 0.0
    elif abs(mn) > 2.2 * abs(d[-1]):
        mn = math.copysign(2.2 * abs(d[-1]), d[-1])
    m[-1] = mn * 0.42
    return m


def _eval_scalar_curve(keys: Sequence[Tuple[float, float]], f: float) -> float:
    """Evaluate a 1D Fritsch-Carlson cubic Hermite curve at fractional frame f."""
    if f <= keys[0][0]:
        return keys[0][1]
    if f >= keys[-1][0]:
        return keys[-1][1]

    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _compute_pchip_slopes(xs, ys)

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


def _eval_tuple3_curve(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], f: float
) -> Tuple[float, float, float]:
    kx = [(t, v[0]) for t, v in keys]
    ky = [(t, v[1]) for t, v in keys]
    kz = [(t, v[2]) for t, v in keys]
    return (
        _eval_scalar_curve(kx, f),
        _eval_scalar_curve(ky, f),
        _eval_scalar_curve(kz, f),
    )


def _eval_vec3_curve(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    kx = [(t, v.x) for t, v in keys]
    ky = [(t, v.y) for t, v in keys]
    kz = [(t, v.z) for t, v in keys]
    return v3(
        _eval_scalar_curve(kx, f),
        _eval_scalar_curve(ky, f),
        _eval_scalar_curve(kz, f),
    )


def _eval_dir_curve(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth unit direction curve via component Hermite + normalization."""
    unit_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_vec3_curve(unit_keys, f))


# ---------------------------------------------------------------------------
# Thigh-Safe Secondary Robe Cloth Dynamics (Zero Thigh/Tunic Poke-Through)
# ---------------------------------------------------------------------------
def _solve_clean_robe_cloth(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Apply organic delayed robe sway with clean clearance over thighs & inner tunic.

    Coordinates RobeFrontL/R and RobeBackL/R forward/lateral drape so fast right-hand
    torso turns never pull the left outer wool skirt inward across the left thigh or
    pinch the side seam backward over the beige inner tunic.
    """
    n = len(frames)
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

    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    hard_bounds: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}

    for i, (_, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        dt_scale = FPS * (1.0 if next_i == prev_i else 1.0 / (next_i - prev_i))
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * dt_scale
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * dt_scale

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.94)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.94)))
        l_back_deg = math.degrees(math.asin(clamp(-l_th.z, 0.0, 0.94)))
        r_back_deg = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.94)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.88)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.88)))

        flare_vel = clamp(-vz * 9.5 + abs(vyaw) * 2.0, -3.0, 16.0)
        twist_sway = clamp(-vyaw * 1.8, -10.0, 10.0)

        # Front panels: generous forward & outward drape clearing inner tunic and knees
        fl_min_pitch = clamp(-(l_fwd_deg + 17.5), -57.0, -6.0)
        fr_min_pitch = clamp(-(r_fwd_deg + 13.0), -54.0, -6.0)
        fl_pitch = clamp(fl_min_pitch - flare_vel * 0.28, -59.0, fl_min_pitch)
        fr_pitch = clamp(fr_min_pitch - flare_vel * 0.28, -56.0, fr_min_pitch)

        # Outward splay: negative Z flares Left panel (+X), positive Z flares Right (-X)
        fl_max_roll = clamp(-(l_out_deg + 17.0), -48.0, -10.0)
        fr_min_roll = clamp(r_out_deg + 10.0, 10.0, 40.0)
        fl_roll = clamp(fl_max_roll - flare_vel * 0.18 + min(0.0, twist_sway), -50.0, fl_max_roll)
        fr_roll = clamp(fr_min_roll + flare_vel * 0.18 + max(0.0, twist_sway), fr_min_roll, 42.0)

        # Rear panels: allow slight forward follow on flexed lead leg so side seam never pinches tunic
        bl_min_pitch = clamp(l_back_deg - l_fwd_deg * 0.34, -14.0, 44.0)
        br_min_pitch = clamp(r_back_deg + 4.0, 0.0, 44.0)
        bl_pitch = clamp(bl_min_pitch + flare_vel * 0.24, bl_min_pitch, 42.0)
        br_pitch = clamp(br_min_pitch + flare_vel * 0.36, br_min_pitch, 46.0)
        bl_max_roll = clamp(-(l_out_deg + 14.5), -44.0, -10.0)
        br_min_roll = clamp(r_out_deg + 6.0, 6.0, 36.0)
        bl_roll = clamp(bl_max_roll - flare_vel * 0.20 + min(0.0, twist_sway * 0.6), -46.0, bl_max_roll)
        br_roll = clamp(br_min_roll + flare_vel * 0.20 + max(0.0, twist_sway * 0.6), br_min_roll, 38.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll))
        raw_targets["RobeBackR"].append((br_pitch, br_roll))

        hard_bounds["RobeFrontL"].append((fl_min_pitch, fl_max_roll))
        hard_bounds["RobeFrontR"].append((fr_min_pitch, fr_min_roll))
        hard_bounds["RobeBackL"].append((bl_min_pitch, bl_max_roll))
        hard_bounds["RobeBackR"].append((br_min_pitch, br_min_roll))

    alpha_push = 0.78
    alpha_trail = 0.24
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        is_left = rb.endswith("L")
        src = raw_targets[rb]
        bnds = hard_bounds[rb]
        cur_p, cur_r = src[0]

        for i, ((tp, tr), (bp, br)) in enumerate(zip(src, bnds)):
            pushing_p = (tp < cur_p) if is_front else (tp > cur_p)
            pushing_r = (tr < cur_r) if is_left else (tr > cur_r)
            cur_p = lerp(cur_p, tp, alpha_push if pushing_p else alpha_trail)
            cur_r = lerp(cur_r, tr, 0.72 if pushing_r else alpha_trail)

            if is_front:
                cur_p = min(cur_p, bp)
                cur_r = min(cur_r, br) if is_left else max(cur_r, br)
            else:
                cur_p = max(cur_p, bp)
                cur_r = min(cur_r, br) if is_left else max(cur_r, br)

            R_sway = (
                Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_r), 3, "Z")
            )
            frames[i][1][rb] = frames[i][1]["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    # Canonical ready anchors for seamless blend-in & blend-out
    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_l_yaw = ready["l_foot_yaw"]
    r_r_yaw = ready["r_foot_yaw"]
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_r_ep = safe_norm(ready["r_elbow_pole"])
    r_l_ep = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # -----------------------------------------------------------------------
    # Staggered Kinetic Chain Curves (Hips -> Spine -> Arms/Blade -> Follow)
    # -----------------------------------------------------------------------
    # 1. HIPS (leads every transition by ~1.0-1.5 frames)
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (5.0, v3(-0.034, -0.040, 0.895)),   # Snappy athletic intercept drop & shift
        (11.0, v3(-0.042, 0.034, 0.862)),   # Controlled recoil compression into rear heel
        (21.0, v3(0.012, -0.048, 0.898)),   # Hip-led counter-redirect drive forward
        (28.5, v3(0.008, -0.020, 0.928)),   # Rising cleanly through zanshin
        (35.5, v3(0.002, -0.004, 0.941)),   # Subtle breath settle
        (38.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (5.0, (9.5, -23.0, -2.5)),          # Lead right pivot into high-right plane
        (11.0, (5.5, -26.5, -4.2)),         # Absorb bolt torque deeper right
        (21.0, (11.5, -6.0, 2.2)),          # Strong counter-torque driving left
        (28.5, (6.5, -10.8, 0.8)),          # Disciplined settle
        (35.5, (4.4, -13.5, 0.2)),
        (38.0, r_hips_rot),
    ]

    # 2. FEET (grounded stance + purposeful rear heel catch-plant at f11 / 0.183s)
    l_foot_keys = [
        (0.0, r_l_foot),
        (5.0, v3(0.172, -0.242, FOOT_SOLE_Z)),
        (11.0, v3(0.168, -0.246, FOOT_SOLE_Z)),
        (21.0, v3(0.176, -0.244, FOOT_SOLE_Z)),
        (30.0, v3(0.179, -0.232, FOOT_SOLE_Z)),
        (38.0, r_l_foot),
    ]
    l_yaw_keys = [
        (0.0, r_l_yaw),
        (5.0, 8.5),
        (11.0, 7.5),
        (21.0, 13.5),
        (30.0, 12.6),
        (38.0, r_l_yaw),
    ]
    l_pitch_keys = [
        (0.0, 0.0),
        (38.0, 0.0),
    ]
    r_foot_keys = [
        (0.0, r_r_foot),
        (5.0, v3(-0.212, 0.210, FOOT_SOLE_Z)),
        (11.0, v3(-0.224, 0.230, FOOT_SOLE_Z)),  # Rear foot braces 3cm back on impact
        (21.0, v3(-0.216, 0.222, FOOT_SOLE_Z)),
        (30.0, v3(-0.206, 0.208, FOOT_SOLE_Z)),
        (38.0, r_r_foot),
    ]
    r_yaw_keys = [
        (0.0, r_r_yaw),
        (5.0, -33.0),
        (11.0, -35.0),
        (21.0, -23.0),
        (30.0, -26.8),
        (38.0, r_r_yaw),
    ]
    # Rear heel lifts on launch (f5), plants firmly to absorb recoil (f11 = 0.183s),
    # drives push-off into counter-redirect (f20.5), then settles flat.
    r_pitch_keys = [
        (0.0, 0.0),
        (5.0, 12.5),
        (11.0, 0.0),
        (13.5, 0.0),
        (20.5, 9.0),
        (29.5, 1.8),
        (38.0, 0.0),
    ]

    # 3. SPINE COUNTER-TORQUE (trails hips by ~1.0 frame)
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (6.0, (10.5, -18.5, -3.5)),         # Torso coils behind high-right guard (-41.5 deg total)
        (12.0, (2.0, -24.5, -6.2)),         # Chest yields & soaks bolt impulse (-51 deg total)
        (22.0, (13.0, 10.0, 2.8)),          # Upper body whips forward-left on redirect
        (29.5, (10.0, 8.2, 1.0)),           # Zanshin follow-through
        (36.5, (8.3, 6.4, 0.2)),
        (38.0, r_spine_rot),
    ]

    # 4. HEAD (horizon-locked gaze fixed on threat/bolt with minimal counter-roll)
    head_rot_keys = [
        (0.0, r_head_rot),
        (5.5, (1.5, -4.0, 1.5)),
        (11.5, (-0.5, -5.0, 2.0)),
        (21.5, (3.2, 1.0, -0.6)),
        (29.5, (2.4, 0.3, 0.0)),
        (38.0, r_head_rot),
    ]

    # 5. LIGHTSABER HILT & BLADE AXIS
    # High-forward arc through f18.0 keeps RightForeArm well away from blade_dir
    # across all 38 frames while evenly pacing the bolt-return whip over 12 frames
    # for ultra-smooth ~12 deg/frame joint continuity!
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (6.5, v3(-0.215, -0.408, 1.285)),   # Apex high-right intercept shielding head/shoulder
        (12.0, v3(-0.230, -0.355, 1.328)),  # Impact recoil compression (healthy arm bend)
        (18.0, v3(-0.150, -0.448, 1.272)),  # High-forward arc clearing right shoulder cleanly
        (24.0, v3(-0.062, -0.455, 1.175)),  # Decisive downrange Soresu bolt-return redirect
        (31.0, v3(-0.070, -0.402, 1.118)),  # Smooth circular follow-through back to Chudan
        (38.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (6.5, v3(0.63, -0.28, 0.72)),       # Mirrored high-right diagonal intercept plane
        (12.0, v3(0.52, -0.06, 0.85)),      # Crisp ~18 deg plasma kick-back steeper & back
        (18.0, v3(0.28, -0.50, 0.82)),      # Over-the-top Soresu whip arc (zero wrist kink!)
        (24.0, v3(0.04, -0.88, 0.47)),      # Commanding straight-downrange bolt-return slash
        (31.0, v3(0.20, -0.86, 0.47)),      # Flowing wrist return arc into Chudan
        (38.0, r_blade_dir),
    ]
    # Gently evolving palm normals (~100-110 deg from blade_dir throughout -> zero wrist flip!)
    palm_keys = [
        (0.0, r_palm),
        (6.5, v3(0.55, 0.46, -0.69)),
        (12.0, v3(0.54, 0.53, -0.65)),
        (18.0, v3(0.65, 0.43, -0.63)),
        (24.0, v3(0.76, 0.33, -0.56)),
        (31.0, v3(0.76, 0.35, -0.54)),
        (38.0, r_palm),
    ]

    # 6. ELBOW POLES & CLAVICLE SHRUG (smooth anatomical arc, zero forearm pole snaps)
    r_ep_keys = [
        (0.0, r_r_ep),
        (6.5, v3(-0.78, 0.36, -0.51)),
        (12.0, v3(-0.80, 0.42, -0.42)),
        (18.0, v3(-0.82, 0.39, -0.42)),
        (24.0, v3(-0.78, 0.44, -0.45)),
        (31.0, v3(-0.76, 0.50, -0.41)),
        (38.0, r_r_ep),
    ]
    l_ep_keys = [
        (0.0, r_l_ep),
        (6.5, v3(0.58, 0.16, -0.80)),
        (12.0, v3(0.55, 0.24, -0.80)),
        (18.0, v3(0.65, 0.34, -0.68)),
        (24.0, v3(0.74, 0.46, -0.49)),
        (31.0, v3(0.76, 0.52, -0.39)),
        (38.0, r_l_ep),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (6.5, 0.32),
        (12.0, 0.37),
        (18.0, 0.32),
        (24.0, 0.27),
        (31.0, 0.23),
        (38.0, r_shrug),
    ]

    # -----------------------------------------------------------------------
    # Evaluate 60 FPS Timeline Through Canonical IK Solver
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        spec = make_pose(
            hips_pos=_eval_vec3_curve(hips_pos_keys, f),
            hips_rot=_eval_tuple3_curve(hips_rot_keys, f),
            spine_rot=_eval_tuple3_curve(spine_rot_keys, f),
            head_rot=_eval_tuple3_curve(head_rot_keys, f),
            head_world_lock=True,
            l_foot=_eval_vec3_curve(l_foot_keys, f),
            l_foot_yaw=_eval_scalar_curve(l_yaw_keys, f),
            l_foot_pitch=_eval_scalar_curve(l_pitch_keys, f),
            r_foot=_eval_vec3_curve(r_foot_keys, f),
            r_foot_yaw=_eval_scalar_curve(r_yaw_keys, f),
            r_foot_pitch=_eval_scalar_curve(r_pitch_keys, f),
            toe_flat=True,
            arm_mode="saber_2h",
            hilt_pos=_eval_vec3_curve(hilt_pos_keys, f),
            blade_dir=_eval_dir_curve(blade_dir_keys, f),
            hilt_palm_hint=_eval_dir_curve(palm_keys, f),
            hilt_grip_sep=ready["hilt_grip_sep"],
            r_elbow_pole=_eval_dir_curve(r_ep_keys, f),
            l_elbow_pole=_eval_dir_curve(l_ep_keys, f),
            shrug=_eval_scalar_curve(shrug_keys, f),
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Secondary cloth dynamics with strict thigh clearance + exact floor grounding
    _solve_clean_robe_cloth(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(6.5 / FPS, 4),      # 0.1083s: snappy high-right intercept lock
        "footsteps": [round(11.0 / FPS, 3)],  # 0.183s: rear heel brace catch-plant
    }
    return frames, meta
