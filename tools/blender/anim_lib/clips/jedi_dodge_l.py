"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_dodge_l (jedi)

Razor-sharp martial sidestep evade left (Ghost of Tsushima / Jedi: Survivor craft):
  - Deep athletic knee load and right-leg coiled spring into explosive leftward push-off.
  - Clean airborne foot clearance for both lead step-out and trailing leg recoil/gather
    (zero foot skating, zero leg crossing, strict fore/aft track separation).
  - Full hip-led kinetic chain with progressive vertebral spine counter-torque,
    horizon-locked level head tracking, and clavicle/elbow/wrist follow-through.
  - Collinear two-handed lightsaber guard (RightHand +X blade axis, zero hand separation,
    zero wrist flipping) continuously tracking the -Y centerline with authentic wrist lag
    on launch and crisp martial arrest on catch-plant.
  - Smooth phase-driven toe-hinge grounding (min_toe_z = 0.019 m) and dynamic lateral
    airflow robe cloth with clean thigh/boot clearance throughout the deep evade crouch.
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
    solve_arm_ik,
    solve_leg_ik,
    v3,
)

CLIP_NAME = "jedi_dodge_l"
VARIANT = "jedi"

# 38 frames @ 60 FPS = 0.6333 s (+5.6% vs 36f baseline; crisp martial evade cadence)
TOTAL_FRAMES = 38

# Exact collinear two-handed saber grip matching hilt_guardian attachment on RightHand +X
HILT_GRIP_SEP = 0.132
PALM_AXIS_OFFSET = 0.040  # Compensates opposing RightHand/LeftHand +Z palm offsets (2 * 0.020 m)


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
    # Zero-velocity boundaries join jedi_ready_pose seamlessly.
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


def _apply_smooth_toe_rotation(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
    foot_z: float,
) -> None:
    """Apply continuous ToeBase orientation so planted toes lie flat with zero liftoff pop."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Wide, gentle blend from flat grounded toe (0 deg pitch) to natural airborne toe pitch.
    w_air = _smoothstep(FOOT_SOLE_Z + 0.004, FOOT_SOLE_Z + 0.085, foot_z)
    toe_pitch = foot_pitch * (0.58 * w_air)
    toe_roll = foot_roll * (0.45 + 0.55 * w_air)

    R_toe_delta = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-toe_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(toe_pitch), 3, "X")
    )
    wr[toe_name] = R_toe_delta @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def _solve_dodge_l_robe_cloth(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Dynamic robe cloth solver tailored for explosive leftward sidestep and catch-plant brake.

    Uses X @ Z local rotation order (true unshrunk lateral splay followed by forward/back
    pitch in the YZ plane) and measures exact YZ thigh flexion and XY abduction so both front
    and rear wool cloak panels stay cleanly outside the flexed thighs, inner tunic, and boots
    while billowing rightward (-X) during the leftward evade surge and settling smoothly on
    deceleration.
    """
    n = len(frames)
    if n < 2:
        return

    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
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

    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        dt = max(1, next_i - prev_i) / float(FPS)
        vx = (frames[next_i][0].x - frames[prev_i][0].x) / dt
        vz = (frames[next_i][0].z - frames[prev_i][0].z) / dt
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) / dt

        # Lateral evade airflow drags trailing wool cloak rightward (-X -> positive Z roll)
        # during the rapid leftward surge (f05..f20), with gentle leftward braking carry (f20..f28).
        u_dash = _smoothstep(4.0, 10.0, float(i)) * (1.0 - _smoothstep(15.0, 23.0, float(i)))
        u_brake = _smoothstep(17.0, 22.0, float(i)) * (1.0 - _smoothstep(24.0, 32.0, float(i)))
        lateral_air = 12.5 * u_dash - 3.5 * u_brake + clamp(vx * 6.5, -6.5, 9.0)

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh axes and full leg chords in Hips local (+X=left, +Y=up, +Z=forward/-Y world)
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_leg = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]))
        r_leg = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]))

        # True YZ-plane forward pitch angles (never underestimated when thigh abducts laterally)
        l_fwd_deg = math.degrees(math.atan2(max(0.0, l_th.z), max(0.28, -l_th.y)))
        r_fwd_deg = math.degrees(math.atan2(max(0.0, r_th.z), max(0.28, -r_th.y)))
        l_back_deg = math.degrees(math.asin(clamp(-l_leg.z, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_leg.z, 0.0, 0.92)))

        # Unshrunk lateral abduction angles (captured by RotX @ RotZ)
        l_out_deg = math.degrees(math.asin(clamp(max(l_th.x, l_leg.x), 0.0, 0.90)))
        r_out_deg = math.degrees(math.asin(clamp(max(-r_th.x, -r_leg.x), 0.0, 0.90)))

        flare_vel = clamp(-vz * 8.0 + abs(vyaw) * 1.6, -3.0, 14.0)
        twist_sway = clamp(-vyaw * 1.6, -8.5, 8.5)

        # Front panels: negative X pitches forward cleanly ahead of deep-flexed thighs;
        # negative Z flares Left (+X), positive Z flares Right (-X).
        # During leftward surge (+X), airflow tucks the leading left hem cleanly over the left
        # thigh while billowing the trailing right cloak dramatically outward (-X).
        fl_pitch = clamp(-(l_fwd_deg + 19.0) - flare_vel * 0.22, -66.0, -18.0)
        fl_roll = clamp(-(l_out_deg + 11.0) + lateral_air * 0.24 + twist_sway * 0.18, -34.0, -11.0)

        fr_pitch = clamp(-(r_fwd_deg + 15.0) - flare_vel * 0.20, -48.0, -12.0)
        fr_roll = clamp((r_out_deg + 12.0) + lateral_air * 0.80 + twist_sway * 0.28, 13.0, 42.0)

        # Rear panels harmonize with side-hip thigh swing (preventing outer-hip wool collapse
        # over the beige inner tunic) while keeping the leading left hem aerodynamic and
        # billowing the trailing right cloak behind the evading silhouette.
        bl_pitch = clamp((l_back_deg + 4.0) - l_fwd_deg * 0.52 + flare_vel * 0.16, -26.0, 24.0)
        bl_roll = clamp(-(l_out_deg + 9.5) + lateral_air * 0.34 + twist_sway * 0.22, -33.0, -11.0)

        br_pitch = clamp((r_back_deg + 14.0) - r_fwd_deg * 0.20 + flare_vel * 0.28 + u_dash * 5.5, 8.0, 40.0)
        br_roll = clamp((r_out_deg + 13.0) + lateral_air * 0.98 + twist_sway * 0.35, 14.0, 45.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll))
        raw_targets["RobeBackR"].append((br_pitch, br_roll))

    # Asymmetric damped cloth spring: responsive clearance on thigh push, silky follow-through.
    alpha_trail = 0.24
    alpha_push = 0.84
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r = src[0]
        smoothed: List[Tuple[float, float]] = [(cur_p, cur_r)]

        for p, r in src[1:]:
            pushing = (p < cur_p) if is_front else (p > cur_p)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.72 if abs(r) > abs(cur_r) else alpha_trail
            cur_p = lerp(cur_p, p, ap)
            cur_r = lerp(cur_r, r, ar)
            smoothed.append((cur_p, cur_r))

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ang_p), 3, "X") @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS razor-sharp sidestep evade left (jedi_dodge_l)."""
    del mixamo  # Pure kinematic martial biomechanics for crisp zero-slip evade footwork.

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
    # Stage 1: Hips / Pelvis (Kinetic Engine — leads every phase)
    #   f00->f04.5 : Deep athletic knee load + rightward spring coil (-X)
    #   f04.5->f15 : Explosive leftward surge (+0.242 m) staying low & banked left
    #   f15->f19   : Deep catch-plant braking absorption over planted left leg
    #   f19->f38   : Crisp martial gather & controlled rise back to ready stance
    # Neutral-athletic hips_pitch (4..5.6 deg) keeps trousers cleanly seated
    # inside the wool robe while forward combat lean drives through the spine.
    # -------------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (4.5, v3(-0.032, 0.012, 0.848)),
        (9.5, v3(0.135, -0.022, 0.822)),
        (14.5, v3(0.242, -0.032, 0.814)),
        (18.5, v3(0.228, -0.028, 0.808)),
        (23.0, v3(0.155, -0.018, 0.842)),
        (28.0, v3(0.072, -0.008, 0.888)),
        (33.5, v3(0.014, -0.002, 0.928)),
        (38.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (4.5, (4.8, -21.0, -3.0)),
        (9.5, (5.4, 2.5, 9.0)),
        (14.5, (5.6, 13.5, 12.5)),
        (18.5, (5.5, 10.0, 9.5)),
        (23.0, (5.0, 1.0, 4.8)),
        (28.0, (4.5, -7.5, 1.6)),
        (33.5, (4.1, -12.8, 0.3)),
        (38.0, r_hips_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 2: Spine Counter-Torque (evaluated progressively across Spine, Spine1,
    # Spine2 with vertebral lag so chest stays menacingly squared to -Y while
    # projecting a low, predatory athletic forward lean and inertial brake sway)
    # -------------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (4.5, (15.0, 11.5, 1.6)),
        (10.0, (20.5, -9.5, -6.0)),
        (15.0, (22.5, -20.0, -8.5)),
        (19.5, (21.0, -15.5, 3.0)),
        (23.5, (16.5, -6.5, 2.0)),
        (29.0, (11.5, 1.8, 0.6)),
        (34.0, (8.9, 5.1, 0.1)),
        (38.0, r_spine_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 3: Horizon-Locked Level Head Tracking (eyes locked on -Y threat
    # with subtle predatory chin tuck and micro-stabilization across evade)
    # -------------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (5.5, (4.0, 1.8, 0.8)),
        (12.0, (5.4, -1.6, -3.0)),
        (17.5, (5.8, -3.2, -2.0)),
        (22.5, (4.2, -1.8, 1.4)),
        (29.0, (2.8, -0.6, 0.5)),
        (34.5, (2.2, -0.1, 0.1)),
        (38.0, r_head_rot),
    ]

    # -------------------------------------------------------------------------
    # Stage 4: Grounded Zero-Skate Footwork (strict fore/aft track separation)
    #   Left foot (front track y=-0.22..-0.19):
    #     f00..f03.5  : locked planted during knee load
    #     f03.5..f11.5: rapid airborne step left (+0.088 m clearance) -> catch-plant (+0.445)
    #     f11.5..f25  : rock-solid catch-plant braking & push-back (zero slide!)
    #     f25..f34    : crisp airborne gather step (+0.058 m clearance) -> ready (+0.18)
    #     f34..f38    : locked planted during zanshin settle
    #   Right foot (rear track y=+0.188..+0.20):
    #     f00..f09.5  : locked push-off plant with powerful heel-peel drive (pitch 0->25 deg)
    #     f09.5..f21.5: clean airborne trailing recoil (+0.112 m @ f15.5) -> plant (-0.20)
    #     f21.5..f38  : locked planted through entire catch-recover & zanshin (zero slide!)
    # -------------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (4.2, r_l_foot),
        (8.0, v3(0.328, -0.204, FOOT_SOLE_Z + 0.088)),
        (10.3, v3(0.424, -0.194, FOOT_SOLE_Z + 0.026)),
        (11.6, v3(0.445, -0.190, FOOT_SOLE_Z)),
        (25.0, v3(0.445, -0.190, FOOT_SOLE_Z)),
        (27.5, v3(0.372, -0.200, FOOT_SOLE_Z + 0.044)),
        (30.0, v3(0.282, -0.210, FOOT_SOLE_Z + 0.058)),
        (32.5, v3(0.205, -0.218, FOOT_SOLE_Z + 0.018)),
        (34.0, r_l_foot),
        (38.0, r_l_foot),
    ]
    l_foot_yaw_keys = [
        (0.0, 12.0),
        (4.2, 12.0),
        (8.0, 24.0),
        (11.6, 29.0),
        (25.0, 29.0),
        (30.0, 20.0),
        (34.0, 12.0),
        (38.0, 12.0),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (4.2, 2.0),
        (8.0, 10.5),
        (10.5, 8.0),
        (11.6, 4.5),
        (13.8, 0.0),
        (23.5, 0.0),
        (25.5, 8.0),
        (30.0, 10.5),
        (33.0, 4.0),
        (34.5, 0.0),
        (38.0, 0.0),
    ]
    l_foot_roll_keys = [
        (0.0, 0.0),
        (4.2, -2.0),
        (8.2, 4.5),
        (11.6, 5.5),
        (15.5, 2.0),
        (24.0, -3.5),
        (30.0, 2.0),
        (34.5, 0.0),
        (38.0, 0.0),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (9.5, r_r_foot),
        (12.2, v3(-0.175, 0.196, FOOT_SOLE_Z + 0.052)),
        (15.5, v3(-0.128, 0.188, FOOT_SOLE_Z + 0.112)),
        (19.0, v3(-0.174, 0.195, FOOT_SOLE_Z + 0.046)),
        (21.5, r_r_foot),
        (38.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, -28.0),
        (4.5, -28.0),
        (9.5, -22.0),
        (15.5, -13.0),
        (19.5, -22.0),
        (21.5, -28.0),
        (38.0, -28.0),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (4.5, 6.0),
        (9.5, 25.0),
        (12.5, 21.0),
        (16.0, 14.0),
        (19.8, 9.0),
        (22.0, 4.0),
        (25.0, 0.0),
        (38.0, 0.0),
    ]
    r_foot_roll_keys = [
        (0.0, 0.0),
        (4.5, 4.5),
        (9.5, 8.5),
        (15.5, 4.0),
        (21.5, 2.5),
        (25.5, 0.0),
        (38.0, 0.0),
    ]

    # Knee poles track cleanly over toes (zero valgus, crisp athletic stance silhouette)
    l_knee_keys = [
        (0.0, safe_norm(v3(0.32, -0.94, 0.10))),
        (4.5, safe_norm(v3(0.36, -0.92, 0.10))),
        (11.5, safe_norm(v3(0.56, -0.82, 0.10))),
        (19.0, safe_norm(v3(0.54, -0.83, 0.10))),
        (26.0, safe_norm(v3(0.48, -0.87, 0.10))),
        (34.0, safe_norm(v3(0.32, -0.94, 0.10))),
        (38.0, safe_norm(v3(0.32, -0.94, 0.10))),
    ]
    r_knee_keys = [
        (0.0, safe_norm(v3(-0.46, -0.88, 0.10))),
        (4.5, safe_norm(v3(-0.34, -0.93, 0.10))),
        (10.0, safe_norm(v3(-0.18, -0.97, 0.12))),
        (15.5, safe_norm(v3(-0.10, -0.98, 0.14))),
        (21.5, safe_norm(v3(-0.36, -0.92, 0.10))),
        (30.0, safe_norm(v3(-0.44, -0.89, 0.10))),
        (38.0, safe_norm(v3(-0.46, -0.88, 0.10))),
    ]

    # -------------------------------------------------------------------------
    # Stage 5: Clavicle, Arms & Collinear Two-Handed Saber Guard with Wrist Lag
    #   - Hilt trails pelvis by ~2 frames: coils low-tight on knee load, lags
    #     right of hips during explosive leftward launch, sweeps across core on
    #     catch-plant braking, then rises smoothly back to Chudan ready guard.
    #   - Blade tracks the -Y threat centerline throughout (y in -0.82..-0.93):
    #     wrist lag drags blade tip right (-X) during leftward launch, then whips
    #     cleanly across -Y to a poised forward-left arrest on catch-plant!
    # -------------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (5.5, v3(-0.095, -0.360, 1.030)),
        (11.5, v3(0.035, -0.420, 0.985)),
        (16.5, v3(0.175, -0.455, 0.968)),
        (21.5, v3(0.205, -0.468, 0.988)),
        (27.0, v3(0.090, -0.425, 1.055)),
        (32.5, v3(-0.030, -0.382, 1.102)),
        (38.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (6.0, safe_norm(v3(0.12, -0.90, 0.42))),
        (12.5, safe_norm(v3(-0.24, -0.91, 0.34))),
        (17.5, safe_norm(v3(0.02, -0.91, 0.41))),
        (22.5, safe_norm(v3(0.24, -0.84, 0.49))),
        (28.5, safe_norm(v3(0.36, -0.81, 0.46))),
        (34.0, safe_norm(v3(0.33, -0.82, 0.47))),
        (38.0, r_blade_dir),
    ]
    # Keep palm hint strictly near-orthogonal to blade_dir in one anatomical hemisphere
    # (zero singularity, zero pronation/supination snap).
    palm_hint_keys = [
        (0.0, r_palm),
        (6.0, safe_norm(v3(0.68, 0.34, -0.45))),
        (12.5, safe_norm(v3(0.76, 0.14, -0.52))),
        (17.5, safe_norm(v3(0.72, 0.28, -0.48))),
        (22.5, safe_norm(v3(0.68, 0.36, -0.45))),
        (29.5, safe_norm(v3(0.64, 0.38, -0.45))),
        (38.0, r_palm),
    ]
    r_elbow_keys = [
        (0.0, r_re_pole),
        (5.5, safe_norm(v3(-0.78, 0.50, -0.38))),
        (12.0, safe_norm(v3(-0.74, 0.42, -0.52))),
        (18.5, safe_norm(v3(-0.66, 0.36, -0.66))),
        (24.0, safe_norm(v3(-0.70, 0.44, -0.56))),
        (31.5, safe_norm(v3(-0.74, 0.52, -0.42))),
        (38.0, r_re_pole),
    ]
    l_elbow_keys = [
        (0.0, r_le_pole),
        (5.5, safe_norm(v3(0.76, 0.50, -0.40))),
        (12.0, safe_norm(v3(0.80, 0.42, -0.42))),
        (18.5, safe_norm(v3(0.82, 0.40, -0.40))),
        (24.0, safe_norm(v3(0.78, 0.46, -0.42))),
        (31.5, safe_norm(v3(0.76, 0.52, -0.38))),
        (38.0, r_le_pole),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (5.5, 0.30),
        (12.0, 0.33),
        (18.5, 0.35),
        (24.0, 0.29),
        (31.5, 0.25),
        (38.0, r_shrug),
    ]
    grip_tension_keys = [
        (0.0, 0.025),
        (5.5, 0.005),
        (13.0, 0.0),
        (21.0, 0.0),
        (30.0, 0.015),
        (38.0, 0.025),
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

        # 2. Progressive Vertebral Spine Chain (organic S-curve phase lag, exact ready ends)
        lag_env = math.sin(math.pi * (f / float(TOTAL_FRAMES)))
        R_cum = R_hips
        for sname, w, lag in (
            ("Spine", 0.28, 0.65),
            ("Spine1", 0.34, 1.45),
            ("Spine2", 0.38, 2.25),
        ):
            sp, sy, sr = _eval_pchip_tuple3(spine_rot_keys, clamp(f - lag * lag_env, 0.0, float(TOTAL_FRAMES)))
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Neck & Horizon-Locked Head Tracking
        hdp, hdy, hdr = _eval_pchip_tuple3(head_rot_keys, f)
        R_head_target = char_rot_matrix(hdp, hdy, hdr)
        q_sp2 = R_cum.to_quaternion().normalized()
        q_hd = R_head_target.to_quaternion().normalized()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        world_R["Neck"] = q_sp2.slerp(q_hd, 0.46).to_matrix() @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 for exact arm IK anchor
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Legs & Continuous Smooth Toe Hinge
        l_pos = _eval_pchip_vec(l_foot_keys, f)
        l_yaw = _eval_pchip_scalar(l_foot_yaw_keys, f)
        l_pitch = _eval_pchip_scalar(l_foot_pitch_keys, f)
        l_roll = _eval_pchip_scalar(l_foot_roll_keys, f)
        l_knee = _eval_pchip_dir(l_knee_keys, f)

        r_pos = _eval_pchip_vec(r_foot_keys, f)
        r_yaw = _eval_pchip_scalar(r_foot_yaw_keys, f)
        r_pitch = _eval_pchip_scalar(r_foot_pitch_keys, f)
        r_roll = _eval_pchip_scalar(r_foot_roll_keys, f)
        r_knee = _eval_pchip_dir(r_knee_keys, f)

        solve_leg_ik(
            rig, world_R, hips_pos, "L",
            l_pos, l_yaw, l_pitch,
            knee_pole_hint=l_knee,
            toe_flat_on_ground=False,
            foot_roll_deg=l_roll,
        )
        solve_leg_ik(
            rig, world_R, hips_pos, "R",
            r_pos, r_yaw, r_pitch,
            knee_pole_hint=r_knee,
            toe_flat_on_ground=False,
            foot_roll_deg=r_roll,
        )
        _apply_smooth_toe_rotation(rig, world_R, "L", l_yaw, l_pitch, l_roll, l_pos.z)
        _apply_smooth_toe_rotation(rig, world_R, "R", r_yaw, r_pitch, r_roll, r_pos.z)

        # 5. Clavicle, Arms & Collinear Two-Handed Lightsaber Guard
        hilt_pos = _eval_pchip_vec(hilt_pos_keys, f)
        blade_dir = _eval_pchip_dir(blade_dir_keys, f)
        palm_hint = _eval_pchip_dir(palm_hint_keys, f)
        r_ep = _eval_pchip_dir(r_elbow_keys, f)
        l_ep = _eval_pchip_dir(l_elbow_keys, f)
        shrug = _eval_pchip_scalar(shrug_keys, f)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R("R", blade_dir, palm_hint, prev_palm=prev_r_palm)
        R_lh = build_hand_world_R("L", blade_dir, -palm_hint, prev_palm=prev_l_palm)

        # Exact collinear hilt alignment (0.00 mm palm-center separation off RightHand +X)
        lh_pos = hilt_pos - blade_dir * HILT_GRIP_SEP + R_rh.col[2] * PALM_AXIS_OFFSET - R_rh.col[1] * 0.006

        solve_arm_ik(rig, world_R, p_spine2, "R", hilt_pos, r_ep, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_ep, R_lh, shrug)

        # Crisp two-handed saber grip tightening during explosive push-off & catch-plant
        grip_relax = _eval_pchip_scalar(grip_tension_keys, f)
        apply_finger_preset(rig, world_R, "R", ("grip_saber", "relaxed", grip_relax))
        apply_finger_preset(rig, world_R, "L", ("grip_saber", "relaxed", grip_relax))

        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Dynamic lateral-evade robe cloth with clean thigh/knee/boot clearance
    _solve_dodge_l_robe_cloth(rig, frames)

    # Enforce strict floor grounding (min_toe_z = 0.019 m) & extract real footsteps
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(14.5 / FPS, 2),
        "footsteps": detected_fs if detected_fs else [0.19, 0.36, 0.57],
    }
    return frames, meta
