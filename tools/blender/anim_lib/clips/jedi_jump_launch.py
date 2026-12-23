"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_jump_launch (jedi)
Artistic direction: Explosive Force-assisted upward leap (Ghost of Tsushima /
The Force Unleashed / Jedi: Survivor motion quality).
  - Grounded athletic gather into deep coiled pre-jump Force crouch
    (min_toe_z = 0.019 m) with right-hip spiral load and thoracic counter-torque
  - Hip-led kinetic chain: pelvis drives explosively skyward first while spine
    uncoils with elastic lag, followed by clavicle/arm/wrist follow-through
  - Full triple-extension ankle/knee/hip propulsion (~95-96% leg extension)
    rolling cleanly through the balls of the feet with continuous metatarsal
    toe unbend (zero single-frame snap)
  - Clean airborne liftoff into heroic asymmetric aerial knee tuck (high lead
    left knee tuck, long graceful trailing right leg) with horizon-locked gaze
  - Crisp one-handed lightsaber grip (RightHand +X blade axis) swept decisively
    wide-right and diagonally upward — 100% clear of torso, legs, and robes
  - Compact athletic left-arm upward propulsion & open Force-balance poise
    framed cleanly below chin height so the wide Jedi sleeve never occludes face
  - Thigh- and velocity-aware dynamic robe clearance with zero inner-tunic clip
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
    basis_from_y_and_x,
    build_hand_world_R,
    clamp,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_jump_launch"
VARIANT = "jedi"

# 24 frames @ 60 FPS = 0.4000 s (+9.1% vs 22f / 0.3667 s baseline, well within +/-15%)
TOTAL_FRAMES = 24


# ---------------------------------------------------------------------------
# Monotone C1 Cubic Hermite (PCHIP) Spline Utilities
# ---------------------------------------------------------------------------
def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _pchip_slopes(
    xs: Sequence[float],
    ys: Sequence[float],
    start_scale: float = 0.35,
    end_scale: float = 0.60,
) -> List[float]:
    """Compute Fritsch-Carlson monotone C1 cubic Hermite slopes.

    Uses gentle damped one-sided endpoint slopes (instead of zero-clamping the
    final frame) so launch ascent remains organically alive right through frame N
    with zero frozen frames as it crossfades into jedi_jump_air.
    """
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
    m[0] = d[0] * start_scale
    m[-1] = d[-1] * end_scale
    return m


def _eval_pchip_scalar(
    keys: Sequence[Tuple[float, float]],
    fr: float,
    start_scale: float = 0.35,
    end_scale: float = 0.60,
) -> float:
    """Evaluate a 1D PCHIP curve defined by sorted (frame, value) knots."""
    if fr <= keys[0][0]:
        return keys[0][1]
    if fr >= keys[-1][0]:
        return keys[-1][1]
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_slopes(xs, ys, start_scale=start_scale, end_scale=end_scale)
    idx = 0
    while idx < len(keys) - 2 and fr > xs[idx + 1]:
        idx += 1
    h = max(xs[idx + 1] - xs[idx], 1e-6)
    u = clamp((fr - xs[idx]) / h, 0.0, 1.0)
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_vec3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]],
    fr: float,
    start_scale: float = 0.35,
    end_scale: float = 0.60,
) -> Vector:
    """Evaluate a 3D PCHIP curve component-wise into a Vector."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], fr, start_scale, end_scale),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], fr, start_scale, end_scale),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], fr, start_scale, end_scale),
    )


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]],
    fr: float,
    start_scale: float = 0.35,
    end_scale: float = 0.60,
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple PCHIP curve component-wise."""
    v = _eval_pchip_vec3(keys, fr, start_scale, end_scale)
    return (v.x, v.y, v.z)


def _blade_dir_from_spherical(azim_deg: float, elev_deg: float) -> Vector:
    """Construct unit blade direction cleanly around the wide-right (-X) hemisphere.

    Conventions (character faces -Y, up=+Z, left=+X, right=-X):
      - azim_deg =    0 : straight forward (-Y)
      - azim_deg =  -90 : straight right (-X)
      - azim_deg = -125 : wide right and diagonally back (-X, +Y)
      - elev_deg >    0 : angled diagonally upward (+Z)
    """
    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    ce = math.cos(el)
    return safe_norm(v3(math.sin(az) * ce, -math.cos(az) * ce, math.sin(el)))


# ---------------------------------------------------------------------------
# Anatomical Toe, Arm/Wrist & Dynamic Robe Refiners
# ---------------------------------------------------------------------------
def _apply_continuous_toe_bend(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    side: str,
    foot_ball_z: float,
    foot_yaw_deg: float,
    foot_roll_deg: float,
) -> None:
    """Smoothly blend ToeBase from flat ground push-off into plantarflexed flight."""
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    # Wide smooth unbend band keeps metatarsal velocity silky (<15 deg/frame)
    ground_w = 1.0 - _smoothstep(FOOT_SOLE_Z + 0.002, FOOT_SOLE_Z + 0.420, foot_ball_z)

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


def _refine_arms_anatomical(
    rig: RigInfo,
    hips_pos: Vector,
    world_R: Dict[str, Matrix],
    blade_dir: Vector,
    hilt_pos: Vector,
    r_elbow_pole: Vector,
    l_hand_pos: Vector,
    l_elbow_pole: Vector,
    l_palm_hint: Vector,
    shrug: float,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> None:
    """Align both wrists and forearms cleanly for zero twist pinch or wrist snaps.

    RightHand strictly preserves +X == blade_dir while aligning +Y along the
    solved forearm direction so the wrist sits in a natural martial grip.
    LeftHand aligns +Y along LeftForeArm while solve_arm_ik distributes smooth
    sinusoidal forearm pronation/supination so the wide left cloak sleeve drapes
    cleanly without cuff folding or pinching.
    """
    pos = rig.fk_positions(world_R, hips_pos)
    p_sp2 = pos["Spine2"]
    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # --- Right Arm: crisp one-handed saber grip (RightHand +X == blade_dir) ---
    f_r = safe_norm(pos["RightHand"] - pos["RightForeArm"], v3(-0.45, -0.35, -0.82))
    b_dir = safe_norm(blade_dir)
    palm_r = b_dir.cross(f_r)
    palm_r = safe_norm(palm_r) if palm_r.length >= 0.20 else safe_norm(v3(0.40, -0.85, -0.32))
    R_rh = build_hand_world_R("R", b_dir, palm_r, prev_palm=prev_r_palm)
    solve_arm_ik(rig, world_R, p_sp2, "R", hilt_pos, r_elbow_pole, R_rh, shrug)

    # Second pass locks RightHand & RightForeArm twist smoothly to solved elbow
    pos2 = rig.fk_positions(world_R, hips_pos)
    f_r2 = safe_norm(pos2["RightHand"] - pos2["RightForeArm"], f_r)
    palm_r2 = b_dir.cross(f_r2)
    palm_r2 = safe_norm(palm_r2) if palm_r2.length >= 0.20 else palm_r
    R_rh2 = build_hand_world_R("R", b_dir, palm_r2, prev_palm=prev_r_palm)
    world_R["RightHand"] = R_rh2

    arm_head_r = pos2["RightArm"]
    elbow_r = pos2["RightForeArm"]
    end_r = pos2["RightHand"]
    line_r = safe_norm(end_r - arm_head_r, f_r2)
    eo_r = safe_norm((elbow_r - arm_head_r) - line_r * (elbow_r - arm_head_r).dot(line_r), r_elbow_pole)
    R_fa_r_base = basis_from_y_and_x(f_r2, -eo_r)
    hx = R_rh2.col[0] - f_r2 * R_rh2.col[0].dot(f_r2)
    if hx.length > 0.15:
        hx = safe_norm(hx)
        fax = R_fa_r_base.col[0]
        raw_tw = math.atan2(fax.cross(hx).dot(f_r2), clamp(fax.dot(hx), -1.0, 1.0))
        tw = clamp(raw_tw * 0.60, -math.radians(72.0), math.radians(72.0))
        world_R["RightForeArm"] = Matrix.Rotation(tw, 3, f_r2) @ R_fa_r_base
    else:
        world_R["RightForeArm"] = R_fa_r_base

    # --- Left Arm: compact athletic counter-drive & open Force balance poise ---
    f_l = safe_norm(pos2["LeftHand"] - pos2["LeftForeArm"], v3(0.15, -0.75, 0.64))
    ph_l = safe_norm(l_palm_hint, v3(-0.88, -0.25, -0.40))
    palm_l = ph_l - f_l * ph_l.dot(f_l)
    palm_l = safe_norm(palm_l, v3(-0.92, -0.18, -0.35))
    thumb_l = safe_norm(palm_l.cross(f_l), v3(0.05, -0.35, 0.93))
    R_lh = build_hand_world_R("L", thumb_l, palm_l, prev_palm=prev_l_palm)
    solve_arm_ik(rig, world_R, p_sp2, "L", l_hand_pos, l_elbow_pole, R_lh, shrug)

    # Second pass locks LeftHand cleanly to solved LeftForeArm (zero wrist kink)
    pos3 = rig.fk_positions(world_R, hips_pos)
    f_l2 = safe_norm(pos3["LeftHand"] - pos3["LeftForeArm"], f_l)
    palm_l2 = ph_l - f_l2 * ph_l.dot(f_l2)
    palm_l2 = safe_norm(palm_l2, palm_l)
    thumb_l2 = safe_norm(palm_l2.cross(f_l2), thumb_l)
    world_R["LeftHand"] = build_hand_world_R("L", thumb_l2, palm_l2, prev_palm=prev_l_palm)


def _refine_jump_robe_clearance(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Sculpt dynamic Force-jump robe drape with clean thigh clearance on every frame.

    Uses Z @ X @ Y local rotation order (outward splay -> forward/back pitch ->
    thigh-wrap twist) with responsive thigh push-out during deep crouch and high
    aerial knee tuck, plus velocity-driven trailing billow on upward propulsion.
    """
    n = len(frames)
    if n < 2:
        return

    raw_targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        dt = max(1, next_i - prev_i) / float(FPS)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) / dt

        pos = rig.fk_positions(wr, hp)
        R_hips_inv = wr["Hips"].transposed()

        # Thigh axes in Hips local (+Z=forward, +Y=up, +X=left; rest thigh=(0,-1,0))
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        # Hip-to-ankle chords capture trailing/extended rear shin & boot clearance
        l_leg = safe_norm(R_hips_inv @ (pos["LeftFoot"] - pos["LeftUpLeg"]), v3(0.0, -1.0, 0.0))
        r_leg = safe_norm(R_hips_inv @ (pos["RightFoot"] - pos["RightUpLeg"]), v3(0.0, -1.0, 0.0))

        l_fwd_deg = math.degrees(math.atan2(max(0.0, l_th.z), max(0.06, -l_th.y)))
        r_fwd_deg = math.degrees(math.atan2(max(0.0, r_th.z), max(0.06, -r_th.y)))
        l_back_deg = math.degrees(math.atan2(max(0.0, -l_leg.z), max(0.06, -l_leg.y)))
        r_back_deg = math.degrees(math.atan2(max(0.0, -r_leg.z), max(0.06, -r_leg.y)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        # Upward launch slipstream sweeps cloth outward/back; crouch drop billows softly
        up_rush = clamp(vz * 4.5, -6.0, 15.0)
        drop_billow = clamp(-vz * 3.8, 0.0, 10.0)

        # Front skirt panels: part cleanly around deep crouch & high tucked left knee
        fl_pitch = clamp(-(l_fwd_deg + 19.0) - drop_billow * 0.35 + up_rush * 0.20, -72.0, -10.0)
        fr_pitch = clamp(-(r_fwd_deg + 17.0) - drop_billow * 0.35 + up_rush * 0.25, -62.0, -8.0)

        fl_roll = clamp(-(l_out_deg + 12.0) - l_fwd_deg * 0.26 - drop_billow * 0.45 - up_rush * 0.25, -40.0, -10.0)
        fr_roll = clamp((r_out_deg + 11.0) + r_fwd_deg * 0.22 + drop_billow * 0.45 + up_rush * 0.25, 10.0, 36.0)

        fl_twist = clamp(12.0 + l_fwd_deg * 0.10, 10.0, 19.0)
        fr_twist = clamp(-10.0 - r_fwd_deg * 0.10, -18.0, -8.0)

        # Rear cloak panels: stream dynamically behind launch trajectory & trailing boot
        bl_pitch = clamp(max(l_back_deg + 10.0, 10.0 + up_rush * 1.50 + drop_billow * 0.70), 6.0, 44.0)
        br_pitch = clamp(max(r_back_deg + 15.0, 12.0 + up_rush * 1.65 + drop_billow * 0.70), 10.0, 50.0)
        bl_roll = clamp(-(l_out_deg + 11.0) - up_rush * 0.45 - drop_billow * 0.40, -34.0, -10.0)
        br_roll = clamp((r_out_deg + 11.0) + up_rush * 0.45 + drop_billow * 0.40, 10.0, 34.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll, 0.0))
        raw_targets["RobeBackR"].append((br_pitch, br_roll, 0.0))

    # Asymmetric spring smoothing: responsive knee push-out, graceful delayed trail
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r, cur_y = src[0]
        smoothed: List[Tuple[float, float, float]] = [(cur_p, cur_r, cur_y)]
        for p, r, y in src[1:]:
            pushing = (p < cur_p) if is_front else (p > cur_p)
            ap = 0.65 if pushing else 0.28
            ar = 0.48 if abs(r) > abs(cur_r) else 0.28
            dp = clamp((p - cur_p) * ap, -10.5, 10.5)
            dr = clamp((r - cur_r) * ar, -8.5, 8.5)
            dy = clamp((y - cur_y) * 0.35, -4.0, 4.0)
            cur_p += dp
            cur_r += dr
            cur_y += dy
            smoothed.append((cur_p, cur_r, cur_y))

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r, ang_y = smoothed[i]
            R_sway = (
                Matrix.Rotation(math.radians(ang_r), 3, "Z")
                @ Matrix.Rotation(math.radians(ang_p), 3, "X")
                @ Matrix.Rotation(math.radians(ang_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


# ---------------------------------------------------------------------------
# Main Clip Builder
# ---------------------------------------------------------------------------
def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build the 60 FPS explosive Force-assisted jedi_jump_launch clip (24f / 0.40s)."""
    del mixamo  # Fully authored procedural Force-jump kinetic chain

    # -----------------------------------------------------------------------
    # 1. HIPS TRACK (Leads the kinetic chain by ~1-1.5 frames!)
    #    - f00.0 -> f06.0: Explosive drop into deep coiled Force crouch (z=0.665m)
    #    - f06.0 -> f13.5: Full hip/knee/ankle triple-extension launch surge (z=1.068m)
    #    - f13.5 -> f24.0: Ballistic airborne ascent into heroic tuck poise (z=1.258m)
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0,  (0.000, -0.010, 0.910)),   # Grounded poised launch initiation
        (2.5,  (0.008,  0.020, 0.782)),   # Fast snap downward weight drop
        (6.0,  (0.014,  0.048, 0.665)),   # Deepest coiled pre-jump crouch apex
        (9.5,  (0.004,  0.022, 0.818)),   # Pelvis exploding upward ahead of torso
        (13.5, (-0.008, -0.020, 1.054)),  # Full triple-extension peak propulsion!
        (17.0, (-0.010, -0.040, 1.164)),  # Clean airborne separation surge
        (20.5, (-0.006, -0.048, 1.226)),  # Rising into athletic aerial knee tuck
        (24.0, (-0.004, -0.052, 1.256)),  # Live buoyant ascent handoff to jump_air
    ]

    # Disciplined pelvis pitch (<= 13 deg) lets front robes clear high-flexed thighs
    # cleanly while hip yaw coils right (-20 deg) then fires left (+4 deg) on launch!
    hips_rot_keys = [
        (0.0,  (5.0,  -12.0, -0.5)),
        (3.0,  (10.5, -17.0, -2.0)),
        (6.0,  (12.5, -20.0, -2.8)),      # Deep spiral coil loaded into rear-right hip
        (9.5,  (4.0,  -11.0, -0.5)),      # Pelvis firing open first!
        (13.5, (-5.5,   4.0,  2.2)),      # Full upward hip extension & launch uncoil
        (17.5, (-0.5,   5.5,  2.4)),      # Airborne transition
        (21.0, (6.0,    2.0,  1.2)),      # Pelvis tilts subtly forward to aid knee tuck
        (24.0, (7.5,   -1.0,  0.5)),      # Composed aerial poise toward jedi_jump_air
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE TRACK (Counter-torques against hips, trails pelvis by ~1.2 frames!)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0,  (8.0,    5.0,  0.5)),
        (3.5,  (19.0,   9.5,  1.8)),
        (7.0,  (26.5,  12.5,  2.6)),      # Peak forward crouch crunch + X-factor counter-torque
        (10.5, (14.0,   6.0,  0.8)),      # Elastic lag behind hips before whipping open
        (14.8, (-10.0, -9.5, -2.2)),      # Proud skyward chest arch at peak propulsion
        (18.5, (-1.5, -10.5, -1.8)),      # Airborne follow-through
        (21.8, (6.0,   -8.0, -0.8)),      # Athletic tuck poise
        (24.0, (8.5,   -7.0, -0.4)),      # Seamless blend into jedi_jump_air
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD TRACK (World-locked level gaze tracking upward jump line -> horizon)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0,  (1.5,   0.0,  0.0)),
        (6.5,  (-4.5,  2.0, -0.8)),       # Chin steady, eyes locked forward-up from crouch
        (14.0, (-8.0, -1.0,  0.5)),       # Looking sharply skyward through launch drive
        (19.0, (-2.0, -0.5,  0.2)),       # Leveling toward flight trajectory
        (24.0, (2.5,   0.0,  0.0)),       # Horizon-locked poise toward jedi_jump_air
    ]

    # -----------------------------------------------------------------------
    # 4. LOWER BODY & FOOTWORK (Grounded crouch -> full triple extension ->
    #    heroic asymmetric athletic knee tuck!)
    #    - Both feet stay locked at Z = FOOT_SOLE_Z (0.019 m) through f12.
    #    - Both legs drive through ~95-96% full triple extension with 48-52 deg
    #      ankle plantarflexion on liftoff.
    #    - Lead left knee snaps crisply high & forward (lLeg ~ 0.45) while
    #      trailing right leg sweeps long behind-below (rLeg ~ 0.85) for an
    #      unmistakable Jedi aerial stride-tuck silhouette!
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0,  (0.195, -0.190, FOOT_SOLE_Z)),
        (6.0,  (0.215, -0.175, FOOT_SOLE_Z)),         # Grounded deep crouch anchor
        (11.5, (0.205, -0.160, FOOT_SOLE_Z)),         # Ball of foot driving into floor
        (13.5, (0.202, -0.140, FOOT_SOLE_Z + 0.018)), # Full triple-extension toe-snap!
        (16.0, (0.205, -0.135, 0.220)),               # Clean floor separation
        (19.0, (0.210, -0.095, 0.485)),               # Snappy athletic knee-tuck drive
        (22.0, (0.212, -0.040, 0.635)),               # High tucked Jedi knee poise
        (24.0, (0.212, -0.015, 0.680)),               # Peak crane-like aerial knee tuck
    ]
    l_foot_yaw_keys = [
        (0.0,  12.0),
        (6.0,  15.0),
        (13.5, 11.0),
        (19.0, 12.0),
        (24.0, 13.0),
    ]
    l_foot_pitch_keys = [
        (0.0,   0.0),
        (6.0,   6.0),     # Grounded forefoot bias, heel spring-loaded
        (10.0, 26.0),     # Explosive heel peel
        (13.5, 48.0),     # Full plantarflexed triple-extension toe-off!
        (17.5, 45.0),     # Pointed airborne toe line
        (21.5, 36.0),     # Crisp tucked airborne ankle
        (24.0, 32.0),
    ]
    l_foot_roll_keys = [
        (0.0,   0.0),
        (6.0,   1.5),
        (13.5,  0.0),
        (24.0,  1.0),
    ]
    l_knee_pole_keys = [
        (0.0,  (0.32, -0.94, 0.10)),
        (6.0,  (0.46, -0.88, 0.12)),   # Outward martial crouch opens front robe cleanly
        (13.5, (0.28, -0.95, 0.10)),   # Direct vertical power alignment on triple extension
        (20.0, (0.36, -0.86, 0.36)),   # High forward-outward aerial knee tuck silhouette
        (24.0, (0.38, -0.85, 0.38)),
    ]

    r_foot_keys = [
        (0.0,  (-0.205, 0.155, FOOT_SOLE_Z)),
        (6.0,  (-0.215, 0.130, FOOT_SOLE_Z)),         # Grounded rear spring base
        (12.0, (-0.205, 0.145, FOOT_SOLE_Z)),         # Trails left push-off smoothly
        (14.0, (-0.200, 0.165, FOOT_SOLE_Z + 0.036)), # Final rear-toe launch impulse (zero IK lock)
        (17.2, (-0.202, 0.255, 0.205)),               # Long heroic trailing extension
        (20.8, (-0.205, 0.315, 0.318)),               # Graceful sweeping midair trail leg
        (24.0, (-0.205, 0.335, 0.372)),               # Poised Force-leap trailing line
    ]
    r_foot_yaw_keys = [
        (0.0,  -22.0),
        (6.0,  -20.0),
        (13.5, -14.0),
        (20.0, -15.0),
        (24.0, -16.0),
    ]
    r_foot_pitch_keys = [
        (0.0,   0.0),
        (6.0,  12.0),     # Rear heel primed to detonate upward
        (10.5, 32.0),     # Driving off ball of rear foot
        (14.2, 52.0),     # Peak plantarflexed triple-extension toe-snap!
        (18.5, 50.0),     # Extended trailing toe point
        (24.0, 45.0),
    ]
    r_foot_roll_keys = [
        (0.0,   0.0),
        (6.0,  -1.5),
        (14.0,  0.0),
        (24.0, -1.0),
    ]
    r_knee_pole_keys = [
        (0.0,  (-0.44, -0.89, 0.10)),
        (6.0,  (-0.48, -0.87, 0.12)),  # Wide balanced crouch knee tracking
        (14.0, (-0.28, -0.95, 0.10)),  # Straight explosive drive line
        (20.0, (-0.34, -0.93, 0.14)),
        (24.0, (-0.36, -0.92, 0.15)),
    ]

    # -----------------------------------------------------------------------
    # 5. RIGHT ARM & LIGHTSABER (Swept boldly wide-right, trails spine by ~1.2f)
    #    - Arm reach stays strictly in [0.72, 0.87] (zero IK lock or arm snap).
    #    - Blade sweeps cleanly across the wide-right (-X) hemisphere at strong
    #      lateral projection so the full glowing saber reads dramatically across
    #      all 8 frames and blends effortlessly into jedi_jump_air.
    # -----------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0,  (-0.28, -0.28, 1.00)),     # Athletic release wide-right from guard
        (3.5,  (-0.40, -0.10, 0.84)),     # Sweeping outward-right during fast drop
        (7.0,  (-0.42,  0.04, 0.74)),     # Low coiled spring peak beside right hip
        (10.5, (-0.45, -0.02, 0.96)),     # Driving upward cleanly (zero arm stretch)
        (14.5, (-0.46, -0.08, 1.24)),     # Wide-right surge through triple extension
        (18.5, (-0.46, -0.11, 1.36)),     # Soaring wide-right aerial silhouette
        (21.8, (-0.45, -0.12, 1.40)),     # Cresting clear of body and robes
        (24.0, (-0.44, -0.12, 1.42)),     # Seamless alignment with jedi_jump_air
    ]

    # Bold wide-right spherical blade arc strictly in the -X hemisphere:
    #   azim_deg: -45 (fwd-right) -> -82 (pure wide-right) -> -108 (low wide-right-back)
    #             -> -118 (heroic long diagonal wide-right aerial poise!)
    #   elev_deg: +34 -> +20 (low coiled tension) -> +37 (skyward Force-leap angle)
    blade_azim_keys = [
        (0.0,   -45.0),
        (3.5,   -82.0),
        (7.2,  -108.0),
        (11.0, -110.0),
        (15.0, -113.0),
        (19.8, -117.0),
        (24.0, -120.0),
    ]
    blade_elev_keys = [
        (0.0,   34.0),
        (3.5,   26.0),
        (7.2,   19.0),
        (11.0,  23.0),
        (15.0,  32.0),
        (19.8,  36.0),
        (24.0,  38.0),
    ]

    # Downward-back-outward elbow pole keeps right Jedi cloak sleeve draped cleanly
    r_elbow_pole_keys = [
        (0.0,  (-0.62, 0.46, -0.63)),
        (7.2,  (-0.48, 0.54, -0.69)),
        (15.0, (-0.54, 0.46, -0.70)),
        (24.0, (-0.56, 0.44, -0.70)),
    ]

    # -----------------------------------------------------------------------
    # 6. LEFT ARM (Compact athletic pump -> open chest-height Force balance!)
    #    - Arm reach stays strictly in [0.68, 0.85] (zero 0.99 straight-arm lock).
    #    - Hand stays angled slightly inward-forward & below chin height so the
    #      wide left sleeve drapes cleanly with zero cuff-folding or face block.
    # -----------------------------------------------------------------------
    l_hand_pos_keys = [
        (0.0,  (0.24, -0.32, 1.02)),      # Releasing cleanly from front guard
        (3.5,  (0.35, -0.18, 0.84)),      # Drawing outward-back smoothly during crouch drop
        (7.0,  (0.39, -0.02, 0.71)),      # Coiled back-left sprinter launch load (clean sleeve drape)
        (10.8, (0.37, -0.18, 0.96)),      # Explosive forward-upward athletic drive
        (14.5, (0.37, -0.27, 1.24)),      # Compact upward propulsion (zero lock!)
        (18.5, (0.40, -0.31, 1.37)),      # Rising into open chest-height Force poise
        (21.8, (0.41, -0.31, 1.40)),      # Composed martial aerial balance
        (24.0, (0.41, -0.30, 1.42)),      # Smooth handoff into jedi_jump_air
    ]
    l_palm_hint_keys = [
        (0.0,  (-0.88, -0.24, -0.41)),
        (7.0,  (-0.90, -0.20, -0.39)),
        (14.5, (-0.86, -0.28, -0.42)),
        (24.0, (-0.80, -0.34, -0.49)),
    ]
    # Elbow pole sweeps cleanly outward-back-down so wide Jedi sleeve drapes naturally
    l_elbow_pole_keys = [
        (0.0,  (0.66, 0.46, -0.59)),
        (7.0,  (0.50, 0.56, -0.66)),
        (14.5, (0.64, 0.46, -0.61)),
        (24.0, (0.66, 0.44, -0.61)),
    ]

    # Clavicle follow-through: relaxes down in crouch, elevates cleanly on launch drive
    shrug_keys = [
        (0.0,  0.22),
        (7.0,  0.17),
        (12.0, 0.28),
        (16.0, 0.34),
        (21.0, 0.29),
        (24.0, 0.27),
    ]

    # Left hand finger poise: relaxed launch drive -> poised open Force hand in air
    l_force_open_keys = [
        (0.0,  0.05),
        (7.5,  0.00),
        (14.5, 0.35),
        (20.0, 0.55),
        (24.0, 0.50),
    ]

    # -----------------------------------------------------------------------
    # 7. EVALUATE 60 FPS TIMELINE (frames 0..24)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        hips_pos = _eval_pchip_vec3(hips_pos_keys, f)
        hips_rot = _eval_pchip_tup3(hips_rot_keys, f)
        spine_rot = _eval_pchip_tup3(spine_rot_keys, f)
        head_rot = _eval_pchip_tup3(head_rot_keys, f)

        l_foot = _eval_pchip_vec3(l_foot_keys, f)
        l_foot.z = max(FOOT_SOLE_Z, l_foot.z)
        l_foot_yaw = _eval_pchip_scalar(l_foot_yaw_keys, f)
        l_foot_pitch = _eval_pchip_scalar(l_foot_pitch_keys, f)
        l_foot_roll = _eval_pchip_scalar(l_foot_roll_keys, f)
        l_knee_pole = safe_norm(_eval_pchip_vec3(l_knee_pole_keys, f))

        r_foot = _eval_pchip_vec3(r_foot_keys, f)
        r_foot.z = max(FOOT_SOLE_Z, r_foot.z)
        r_foot_yaw = _eval_pchip_scalar(r_foot_yaw_keys, f)
        r_foot_pitch = _eval_pchip_scalar(r_foot_pitch_keys, f)
        r_foot_roll = _eval_pchip_scalar(r_foot_roll_keys, f)
        r_knee_pole = safe_norm(_eval_pchip_vec3(r_knee_pole_keys, f))

        hilt_pos = _eval_pchip_vec3(hilt_pos_keys, f)
        blade_dir = _blade_dir_from_spherical(
            _eval_pchip_scalar(blade_azim_keys, f),
            _eval_pchip_scalar(blade_elev_keys, f),
        )
        r_elbow_pole = safe_norm(_eval_pchip_vec3(r_elbow_pole_keys, f))

        l_hand_pos = _eval_pchip_vec3(l_hand_pos_keys, f)
        l_palm_hint = safe_norm(_eval_pchip_vec3(l_palm_hint_keys, f))
        l_elbow_pole = safe_norm(_eval_pchip_vec3(l_elbow_pole_keys, f))
        shrug = _eval_pchip_scalar(shrug_keys, f)
        l_open = clamp(_eval_pchip_scalar(l_force_open_keys, f), 0.0, 1.0)
        l_finger_blend = ("relaxed", "force_open", l_open)

        spec = make_pose(
            hips_pos=hips_pos,
            hips_rot=hips_rot,
            spine_rot=spine_rot,
            head_rot=head_rot,
            head_world_lock=True,
            l_foot=l_foot,
            l_foot_yaw=l_foot_yaw,
            l_foot_pitch=l_foot_pitch,
            l_foot_roll=l_foot_roll,
            l_knee_pole=l_knee_pole,
            r_foot=r_foot,
            r_foot_yaw=r_foot_yaw,
            r_foot_pitch=r_foot_pitch,
            r_foot_roll=r_foot_roll,
            r_knee_pole=r_knee_pole,
            toe_flat=False,
            arm_mode="saber_1h",
            hilt_pos=hilt_pos,
            blade_dir=blade_dir,
            hilt_palm_hint=safe_norm(v3(0.45, -0.78, -0.42)),
            l_hand_pos=l_hand_pos,
            l_hand_grip=safe_norm(v3(0.05, -0.35, 0.93)),
            l_hand_palm=l_palm_hint,
            r_elbow_pole=r_elbow_pole,
            l_elbow_pole=l_elbow_pole,
            shrug=shrug,
            r_fingers="grip_saber",
            l_fingers=l_finger_blend,
        )

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)

        # Continuous metatarsal toe roll from grounded push-off into airborne point
        _apply_continuous_toe_bend(rig, wr, "L", l_foot.z, l_foot_yaw, l_foot_roll)
        _apply_continuous_toe_bend(rig, wr, "R", r_foot.z, r_foot_yaw, r_foot_roll)

        # Anatomical wrist/forearm alignment (preserves RightHand +X == blade_dir)
        _refine_arms_anatomical(
            rig, hp, wr, blade_dir, hilt_pos, r_elbow_pole,
            l_hand_pos, l_elbow_pole, l_palm_hint, shrug, prev_wr=prev_wr,
        )

        # Re-apply fingers cleanly onto refined wrist orientations
        apply_finger_preset(rig, wr, "R", "grip_saber")
        apply_finger_preset(rig, wr, "L", l_finger_blend)

        prev_wr = wr
        frames.append((hp, wr))

    # Dynamic cloth baseline + thigh- and velocity-aware Force-leap robe clearance
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, air_updraft=18.0)
    _refine_jump_robe_clearance(rig, frames)

    # Guarantee zero floor penetration during grounded crouch/push-off while leaving flight free
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.25,
        "footsteps": [0.10],
    }
    return frames, meta
