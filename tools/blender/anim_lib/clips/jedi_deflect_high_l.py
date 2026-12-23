"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_high_l (jedi)

Soresu / Shien high-left blaster bolt deflection:
  - Fast, snappy hip-led diagonal snap into an open, structured vertical-diagonal
    intercept plane shielding the head and left shoulder (apex ~0.12s, zero wind-up).
  - Crisp reactive wrist snap kicking the upper blade back ~20 deg on bolt impact,
    paired with delayed small upper-torso recoil and a lifted, zero-skate rear-foot
    brace plant absorbing kinetic shock.
  - Authoritative Shien/Soresu forward redirect follow-through (counter-poise)
    flowing into a smooth, hip-led curved return to the canonical Chudan ready pose.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    RigInfo,
    ROBE_BONES,
    build_hand_world_R,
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

CLIP_NAME = "jedi_deflect_high_l"
VARIANT = "jedi"

TOTAL_FRAMES = 36  # 0.600s at 60 FPS (within +5.9% of 34f baseline)


# ---------------------------------------------------------------------------
# C1 Monotone Cubic Hermite (PCHIP) Interpolation Helpers
# ---------------------------------------------------------------------------
def _pchip_slopes(
    xs: Sequence[float],
    ys: Sequence[float],
    start_scale: float = 0.45,
    end_scale: float = 0.35,
) -> List[float]:
    """Compute shape-preserving C1 Fritsch-Carlson tangents with damped entry/exit.

    Damping the boundary slopes eliminates f0->f1 instantaneous velocity pops
    while preserving a snappy mid-arc acceleration and smooth martial settle.
    """
    n = len(xs)
    if n <= 1:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(1e-8, h[i]) for i in range(n - 1)]
    if n == 2:
        return [d[0] * start_scale, d[0] * end_scale]

    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0

    m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / max(1e-8, h[0] + h[1])
    if m0 * d[0] <= 0.0:
        m0 = 0.0
    elif abs(m0) > 2.2 * abs(d[0]):
        m0 = math.copysign(2.2 * abs(d[0]), m0)
    m[0] = m0 * start_scale

    mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / max(1e-8, h[-1] + h[-2])
    if mn * d[-1] <= 0.0:
        mn = 0.0
    elif abs(mn) > 2.2 * abs(d[-1]):
        mn = math.copysign(2.2 * abs(d[-1]), mn)
    m[-1] = mn * end_scale
    return m


def _eval_pchip_scalar(
    keys: Sequence[Tuple[float, float]],
    x: float,
    start_scale: float = 0.45,
    end_scale: float = 0.35,
) -> float:
    if x <= keys[0][0]:
        return keys[0][1]
    if x >= keys[-1][0]:
        return keys[-1][1]
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_slopes(xs, ys, start_scale=start_scale, end_scale=end_scale)
    idx = 0
    while idx < len(xs) - 2 and x > xs[idx + 1]:
        idx += 1
    h = max(1e-8, xs[idx + 1] - xs[idx])
    t = clamp((x - xs[idx]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_vec(
    keys: Sequence[Tuple[float, Vector]],
    x: float,
    start_scale: float = 0.45,
    end_scale: float = 0.35,
) -> Vector:
    kx = [(t, v.x) for t, v in keys]
    ky = [(t, v.y) for t, v in keys]
    kz = [(t, v.z) for t, v in keys]
    return v3(
        _eval_pchip_scalar(kx, x, start_scale, end_scale),
        _eval_pchip_scalar(ky, x, start_scale, end_scale),
        _eval_pchip_scalar(kz, x, start_scale, end_scale),
    )


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]],
    x: float,
    start_scale: float = 0.45,
    end_scale: float = 0.35,
) -> Tuple[float, float, float]:
    k0 = [(t, v[0]) for t, v in keys]
    k1 = [(t, v[1]) for t, v in keys]
    k2 = [(t, v[2]) for t, v in keys]
    return (
        _eval_pchip_scalar(k0, x, start_scale, end_scale),
        _eval_pchip_scalar(k1, x, start_scale, end_scale),
        _eval_pchip_scalar(k2, x, start_scale, end_scale),
    )


def _eval_pchip_dir(
    keys: Sequence[Tuple[float, Vector]],
    x: float,
    start_scale: float = 0.45,
    end_scale: float = 0.35,
) -> Vector:
    unit_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(unit_keys, x, start_scale, end_scale))


# ---------------------------------------------------------------------------
# Robe Thigh-Clearance & Cloth Follow-Through Refinement
# ---------------------------------------------------------------------------
def _refine_robe_clearance(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]]
) -> None:
    """Keep the outer wool cloak cleanly draped outside the beige inner tunic and thighs.

    Maintains generous forward pitch clearance on RobeFrontL/R and outward lateral
    flare across all four skirt panels so linear-blend skinning between front and
    rear robe panels never pinches inward against the flexed left thigh.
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

    raw: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        R_h_inv = wr["Hips"].transposed()
        lt = R_h_inv @ wr["LeftUpLeg"].col[1]
        rt = R_h_inv @ wr["RightUpLeg"].col[1]

        l_fwd_deg = math.degrees(math.asin(clamp(lt.z, 0.0, 0.94)))
        r_fwd_deg = math.degrees(math.asin(clamp(rt.z, 0.0, 0.94)))
        l_back_deg = math.degrees(math.asin(clamp(-lt.z, 0.0, 0.94)))
        r_back_deg = math.degrees(math.asin(clamp(-rt.z, 0.0, 0.94)))
        l_out_deg = math.degrees(math.asin(clamp(lt.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-rt.x, 0.0, 0.85)))

        flare_vel = clamp(-vz * 8.0 + abs(vyaw) * 1.8, -2.5, 14.0)
        twist_sway = clamp(-vyaw * 1.8, -9.0, 9.0)

        # Front panels clear thighs cleanly with generous outward wool flare
        fl_pitch = clamp(-(l_fwd_deg + 14.5) - flare_vel * 0.22, -60.0, 8.0)
        fr_pitch = clamp(-(r_fwd_deg + 11.0) - flare_vel * 0.18, -50.0, 8.0)
        fl_roll = clamp(
            min(-31.0, -(l_out_deg + 16.0)) - flare_vel * 0.22 + twist_sway * 0.35,
            -40.0,
            -29.0,
        )
        fr_roll = clamp(
            max(27.0, (r_out_deg + 14.0)) + flare_vel * 0.22 + twist_sway * 0.35,
            25.0,
            40.0,
        )

        # Rear panels stay gently coordinated with side drape and flared outward
        bl_follow = -l_fwd_deg * 0.24 if l_fwd_deg > 18.0 else l_back_deg * 0.55
        br_follow = -r_fwd_deg * 0.18 if r_fwd_deg > 12.0 else r_back_deg * 0.65
        bl_pitch = clamp(bl_follow + flare_vel * 0.12, -16.0, 12.0)
        br_pitch = clamp(br_follow + flare_vel * 0.12, -12.0, 14.0)
        bl_roll = clamp(
            min(-31.0, -(l_out_deg + 15.0)) - flare_vel * 0.22 + twist_sway * 0.45,
            -40.0,
            -29.0,
        )
        br_roll = clamp(
            max(27.0, (r_out_deg + 13.0)) + flare_vel * 0.22 + twist_sway * 0.45,
            25.0,
            40.0,
        )

        raw["RobeFrontL"].append((fl_pitch, fl_roll))
        raw["RobeFrontR"].append((fr_pitch, fr_roll))
        raw["RobeBackL"].append((bl_pitch, bl_roll))
        raw["RobeBackR"].append((br_pitch, br_roll))

    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw[rb]
        cur_p, cur_r = src[0]
        smoothed: List[Tuple[float, float]] = [(cur_p, cur_r)]
        for i in range(1, n):
            tp, tr = src[i]
            pushing = (tp < cur_p) if is_front else (tp > cur_p)
            ap = 0.65 if pushing else 0.26
            ar = 0.48 if abs(tr) > abs(cur_r) else 0.26
            cur_p = lerp(cur_p, tp, ap)
            cur_r = lerp(cur_r, tr, ar)
            smoothed.append((cur_p, cur_r))

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r = smoothed[i]
            R_sway = (
                Matrix.Rotation(math.radians(ang_p), 3, "X")
                @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


# ---------------------------------------------------------------------------
# Clip Builder
# ---------------------------------------------------------------------------
def build(
    rig: RigInfo, mixamo: MixamoCache
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_lfoot = ready["l_foot"]
    r_rfoot = ready["r_foot"]
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_rep = safe_norm(ready["r_elbow_pole"])
    r_lep = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # 1. Pelvis / Hips (leads the kinetic chain 1.5 frames ahead of thorax & arms)
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (6.0, v3(0.028, -0.028, 0.910)),   # Athletic hip-led forward-left load
        (12.0, v3(0.016, 0.020, 0.896)),   # Grounded recoil shock absorption
        (19.0, v3(0.010, -0.022, 0.922)),  # Active hip-led rebound into counter-poise
        (28.0, v3(0.003, -0.006, 0.936)),
        (36.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (6.0, (7.5, 10.0, -1.5)),          # Crisp +24 deg left pelvic snap (leads spine!)
        (12.0, (4.5, 13.0, -2.5)),         # Recoil twist catch without over-rotating left shoulder
        (19.0, (6.5, -2.5, 0.5)),          # Hips unwind ahead of chest
        (28.0, (4.8, -11.0, 0.2)),
        (36.0, r_hips_rot),
    ]

    # 2. Spine / Thorax (counter-torqued behind hips, crisp delayed recoil on bolt impact)
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (7.0, (11.0, 10.5, -3.8)),         # Protective bank tucked cleanly behind high-left plane
        (13.0, (4.2, 14.5, -6.2)),         # Delayed small torso recoil (sternum lifts, left shoulder yields)
        (20.0, (9.5, 9.5, -1.5)),          # Counter-torqued active drive back into center line
        (29.0, (8.5, 7.0, -0.3)),
        (36.0, r_spine_rot),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (7.0, 0.34),                       # Clavicle protraction/elevation into open high guard
        (11.0, 0.38),                      # Brief shoulder brace absorbing bolt impulse
        (20.0, 0.30),
        (29.0, 0.25),
        (36.0, r_shrug),
    ]

    # 3. Head (world-locked level gaze tracking incoming high-left bolt & redirect)
    head_rot_keys = [
        (0.0, r_head_rot),
        (7.0, (1.5, 3.0, 0.4)),            # Calm eyes fixed past vertical-diagonal guard
        (11.0, (3.6, 2.0, -1.0)),          # Subtle reactive brace micro-nod on bolt flash
        (20.0, (2.2, 1.0, 0.0)),           # Follows deflected bolt downrange
        (36.0, r_head_rot),
    ]

    # 4. Feet (front left anchored zero-skate; rear right executes smooth lifted brace & return)
    #    r_foot_pitch crosses 0 deg cleanly right as r_foot.z crosses FOOT_SOLE_Z + 0.025
    #    so solve_leg_ik's flat-toe grounding produces zero RightToeBase discontinuity.
    l_foot_yaw_keys = [
        (0.0, ready["l_foot_yaw"]),
        (7.0, 15.0),
        (12.0, 16.0),
        (20.0, 13.5),
        (36.0, ready["l_foot_yaw"]),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (7.0, 0.0),
        (12.0, 2.8),                       # Subtle forefoot brace on backward shock absorb
        (19.0, 0.0),
        (36.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (7.0, 2.0),
        (12.0, 2.5),
        (20.0, 0.8),
        (36.0, 0.0),
    ]

    r_foot_pos_keys = [
        (0.0, r_rfoot),
        (4.0, r_rfoot),                                  # Ball stays planted while heel loads
        (6.0, v3(-0.208, 0.212, FOOT_SOLE_Z + 0.024)),   # Neutral ankle liftoff threshold
        (8.5, v3(-0.222, 0.230, FOOT_SOLE_Z + 0.054)),   # Crisp low athletic brace step apex
        (11.0, v3(-0.234, 0.244, FOOT_SOLE_Z)),          # Solid rear-foot brace plant at 0.183s
        (22.0, v3(-0.234, 0.244, FOOT_SOLE_Z)),          # 100% locked flat on ground (zero skate)
        (24.0, v3(-0.234, 0.244, FOOT_SOLE_Z)),          # Ball planted as heel starts pushoff
        (26.0, v3(-0.224, 0.230, FOOT_SOLE_Z + 0.024)),  # Neutral ankle liftoff threshold
        (28.5, v3(-0.212, 0.214, FOOT_SOLE_Z + 0.050)),  # Clean recovery lift
        (32.0, r_rfoot),                                 # Soft grounded landing at 0.533s
        (36.0, r_rfoot),
    ]
    r_foot_yaw_keys = [
        (0.0, ready["r_foot_yaw"]),
        (6.0, -21.0),
        (11.0, -24.0),
        (22.0, -24.0),
        (32.0, ready["r_foot_yaw"]),
        (36.0, ready["r_foot_yaw"]),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (4.0, 7.5),                        # Heel lift on planted ball driving forward
        (6.0, 0.0),                        # Neutral at liftoff -> zero toe-hinge pop
        (8.5, -3.5),                       # Subtle natural dorsiflexion clearing floor
        (11.0, 0.0),                       # Flat solid brace plant
        (22.0, 0.0),
        (24.0, 5.5),                       # Soft heel pushoff on planted ball
        (26.0, 0.0),                       # Neutral at liftoff -> zero toe-hinge pop
        (28.5, -3.0),                      # Subtle dorsiflexion during recovery stride
        (32.0, 0.0),                       # Flat landing at ready stance
        (36.0, 0.0),
    ]

    # 5. Two-Handed Lightsaber & Open Athletic Elbow Poles
    #    - f03.5: curved forward-up arc sweeping cleanly around chest
    #    - f07.0: open, structured high-left vertical-diagonal intercept shielding head & left shoulder
    #    - f10.0: crisp reactive wrist snap kicking upper blade back ~20 deg on bolt impact
    #    - f14.5: damped wrist catch driving Shien/Soresu forward redirect follow-through
    #    - f21.0: authoritative forward counter-poise / Zanshin blade check
    #    - f29.0: smooth curved lowering glide with organic arm/wrist settle to ready
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (3.5, v3(0.09, -0.45, 1.20)),
        (7.0, v3(0.25, -0.48, 1.24)),
        (10.0, v3(0.27, -0.41, 1.28)),
        (14.5, v3(0.20, -0.47, 1.24)),
        (21.0, v3(0.08, -0.48, 1.19)),
        (29.0, v3(-0.04, -0.40, 1.14)),
        (36.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (3.5, v3(0.01, -0.60, 0.80)),
        (7.0, v3(-0.34, -0.26, 0.903)),
        (10.0, v3(-0.48, 0.05, 0.876)),
        (14.5, v3(-0.22, -0.44, 0.870)),
        (21.0, v3(0.08, -0.70, 0.710)),
        (29.0, v3(0.26, -0.79, 0.550)),
        (36.0, r_blade_dir),
    ]
    palm_hint_keys = [
        (0.0, r_palm),
        (3.5, v3(0.76, 0.50, -0.16)),
        (7.0, v3(0.76, 0.62, 0.16)),
        (10.0, v3(0.66, 0.70, 0.28)),
        (14.5, v3(0.74, 0.57, 0.08)),
        (21.0, v3(0.72, 0.46, -0.26)),
        (29.0, v3(0.67, 0.38, -0.41)),
        (36.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_rep),
        (3.5, v3(-0.68, 0.34, -0.65)),
        (7.0, v3(-0.58, 0.14, -0.80)),
        (10.0, v3(-0.55, 0.12, -0.82)),
        (14.5, v3(-0.60, 0.24, -0.76)),
        (21.0, v3(-0.67, 0.40, -0.62)),
        (29.0, v3(-0.73, 0.52, -0.42)),
        (36.0, r_rep),
    ]
    l_elbow_keys = [
        (0.0, r_lep),
        (3.5, v3(0.80, 0.42, -0.42)),
        (7.0, v3(0.85, 0.26, -0.45)),
        (10.0, v3(0.87, 0.22, -0.44)),
        (14.5, v3(0.83, 0.34, -0.44)),
        (21.0, v3(0.79, 0.46, -0.40)),
        (29.0, v3(0.76, 0.53, -0.37)),
        (36.0, r_lep),
    ]

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    prev_r_palm = None
    prev_l_palm = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)

        if fr == 0 or fr == TOTAL_FRAMES:
            spec = dict(ready)
        else:
            hilt_p = _eval_pchip_vec(hilt_pos_keys, f)
            blade_d = _eval_pchip_dir(blade_dir_keys, f)
            palm_h = _eval_pchip_dir(palm_hint_keys, f)
            grip_sep = ready["hilt_grip_sep"]

            # Exact singularity-free two-handed grip locked onto RightHand +X = blade_d
            R_rh = build_hand_world_R("R", blade_d, palm_h, prev_palm=prev_r_palm)
            R_lh = build_hand_world_R("L", blade_d, -palm_h, prev_palm=prev_l_palm)

            spec = make_pose(
                hips_pos=_eval_pchip_vec(hips_pos_keys, f),
                hips_rot=_eval_pchip_tup3(hips_rot_keys, f),
                spine_rot=_eval_pchip_tup3(spine_rot_keys, f),
                head_rot=_eval_pchip_tup3(head_rot_keys, f),
                head_world_lock=True,
                l_foot=r_lfoot.copy(),
                l_foot_yaw=_eval_pchip_scalar(l_foot_yaw_keys, f),
                l_foot_pitch=_eval_pchip_scalar(l_foot_pitch_keys, f),
                l_foot_roll=_eval_pchip_scalar(l_foot_roll_keys, f),
                r_foot=_eval_pchip_vec(r_foot_pos_keys, f),
                r_foot_yaw=_eval_pchip_scalar(r_foot_yaw_keys, f),
                r_foot_pitch=_eval_pchip_scalar(r_foot_pitch_keys, f),
                r_foot_roll=0.0,
                arm_mode="saber_2h",
                hilt_pos=hilt_p,
                blade_dir=blade_d,
                hilt_palm_hint=palm_h,
                hilt_grip_sep=grip_sep,
                r_elbow_pole=_eval_pchip_dir(r_elbow_keys, f),
                l_elbow_pole=_eval_pchip_dir(l_elbow_keys, f),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers="grip_saber",
            )
            spec["_override_r_pos"] = hilt_p
            spec["_override_l_pos"] = hilt_p - blade_d * grip_sep
            spec["_override_r_R"] = R_rh
            spec["_override_l_R"] = R_lh

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        prev_r_palm = wr["RightHand"].col[2].copy()
        prev_l_palm = wr["LeftHand"].col[2].copy()
        frames.append((hp, wr))

    # Secondary cloth physics + coordinated thigh-clearance pass + exact floor grounding
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    _refine_robe_clearance(rig, frames)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    footsteps = detected_fs if detected_fs else [0.18, 0.53]
    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(7 / FPS, 2),
        "footsteps": footsteps,
    }
    return frames, meta
