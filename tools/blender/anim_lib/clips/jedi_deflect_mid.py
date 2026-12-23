"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_mid (jedi)
Centerline chest-level blaster bolt deflection / bat-away (Form III Soresu /
Ghost of Tsushima martial kinetics):
  - f00 -> f06 (0.00s -> 0.10s): Hip-led athletic knee sink & snappy vertical-angled
                                 centerline intercept wall across torso center (apex)
  - f06 -> f10 (0.10s -> 0.17s): Elastic bolt-impact absorb, deep knee brace & rear-heel plant
  - f10 -> f19 (0.17s -> 0.32s): Hip-led spine torque & decisive wrist bat-away redirect
  - f19 -> f25 (0.32s -> 0.42s): Controlled zanshin arrest & elastic weight settle
  - f25 -> f36 (0.42s -> 0.60s): Fluid curved chamber recovery to canonical ready stance
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z, FPS, MixamoCache, RigInfo, ROBE_BONES,
    build_keyframed_clip, clamp, ground_clip_feet, jedi_ready_pose,
    lerp, make_pose, safe_norm, v3,
)

CLIP_NAME = "jedi_deflect_mid"
VARIANT = "jedi"


def _refine_deflect_robe(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Physically grounded secondary cloth pass with clean thigh/tunic clearance.

    Co-rotates RobeFrontL axial twist (local -Y) and inward-clearing roll (+Z) with
    the externally rotated lead left thigh so the dark wool outer robe stays cleanly
    outside the beige inner tunic across the entire clip, while keeping the trailing
    right cloak hem naturally draped with delayed kinetic follow-through from hip torque.
    """
    n = len(frames)
    if n == 0:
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

    # (pitch_x, roll_z, twist_y) in degrees per robe bone
    raw_targets: Dict[str, List[Tuple[float, float, float]]] = {rb: [] for rb in ROBE_BONES}
    for i, (hp, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.92)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.92)))
        l_back_deg = math.degrees(math.asin(clamp(-l_th.z, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.85)))

        # Knee-sink depth (0 at ready z=0.94, 1 at deep absorb z=0.84)
        crouch_t = clamp((0.94 - hp.z) / 0.10, 0.0, 1.0)
        flare_vel = clamp(-vz * 7.5 + abs(vyaw) * 1.6, -3.0, 12.0)
        twist_sway = clamp(-vyaw * 2.1, -8.5, 8.5)

        # Front-left panel: forward clearance + thigh-aligned axial twist prevents tunic poke-through
        hips_yaw_deg = math.degrees(hips_yaws[i])
        left_turn_boost = max(0.0, hips_yaw_deg + 4.0)
        fl_pitch = clamp(-(l_fwd_deg + 20.0) - flare_vel * 0.18 - left_turn_boost * 0.25, -56.0, -45.0)
        fl_roll = clamp(lerp(7.0, 17.0, crouch_t) + left_turn_boost * 0.55 + twist_sway * 0.22, 5.0, 24.0)
        fl_twist = clamp(lerp(-23.0, -29.0, crouch_t) - left_turn_boost * 0.15, -31.0, -22.0)

        # Back-left panel: clean drape behind lead thigh with delayed hip-torque sway
        bl_pitch = clamp(l_back_deg - min(10.0, l_fwd_deg * 0.20) + flare_vel * 0.24, -12.0, 24.0)
        bl_roll = clamp(-(l_out_deg * 0.42 + 5.5) - flare_vel * 0.12 + twist_sway * 0.58, -22.0, -2.0)
        bl_twist = 0.0

        # Right-side panels: naturally draped around trailing leg (no stiff outward finning)
        fr_pitch = clamp(-(r_fwd_deg + 8.0) - flare_vel * 0.16, -34.0, -4.0)
        fr_roll = clamp((r_out_deg * 0.36 + 4.5) + flare_vel * 0.10 + twist_sway * 0.42, 2.0, 15.5)
        fr_twist = 0.0

        br_pitch = clamp((r_back_deg + 5.5) + flare_vel * 0.28, -4.0, 30.0)
        br_roll = clamp((r_out_deg * 0.35 + 4.8) + flare_vel * 0.12 + twist_sway * 0.60, 2.0, 16.5)
        br_twist = 0.0

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll, fl_twist))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll, fr_twist))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll, bl_twist))
        raw_targets["RobeBackR"].append((br_pitch, br_roll, br_twist))

    alpha_trail = 0.20
    alpha_push = 0.52
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r, cur_y = src[0]
        for i, (_, wr) in enumerate(frames):
            tp, tr, ty = src[i]
            pushing = (tp < cur_p) if is_front else (tp > cur_p)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.30 if abs(tr) > abs(cur_r) else alpha_trail
            cur_p = lerp(cur_p, tp, ap)
            cur_r = lerp(cur_r, tr, ar)
            cur_y = lerp(cur_y, ty, 0.32)
            R_sway = (
                Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_r), 3, "Z")
                @ Matrix.Rotation(math.radians(cur_y), 3, "Y")
            )
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    # Strictly anchored ball-of-foot contacts (zero foot sliding; dynamic ankle/heel articulation)
    l_anchor = ready["l_foot"].copy()  # (0.18, -0.22, FOOT_SOLE_Z)
    r_anchor = ready["r_foot"].copy()  # (-0.20, 0.20, FOOT_SOLE_Z)
    l_knee = safe_norm(v3(0.30, -0.95, 0.08))
    r_knee = safe_norm(v3(-0.34, -0.92, 0.10))

    # Beat 1 (f06, 0.10s — APEX): Snappy centerline chest-level intercept wall
    # Knees sink athletically, hips square slightly, blade forms a crisp angled wall across torso center
    p_intercept = make_pose(
        hips_pos=v3(0.004, -0.028, 0.870),
        hips_rot=(11.0, -10.5, -2.2),
        spine_rot=(10.8, -3.5, -1.6),
        head_rot=(1.5, 0.0, -0.4),
        l_foot=l_anchor, l_foot_yaw=12.0, l_foot_pitch=0.0, l_foot_roll=1.8, l_knee_pole=l_knee,
        r_foot=r_anchor, r_foot_yaw=-28.0, r_foot_pitch=12.0, r_foot_roll=-1.2, r_knee_pole=r_knee,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.024, -0.512, 1.158),
        blade_dir=safe_norm(v3(-0.22, -0.45, 0.865)),
        hilt_palm_hint=safe_norm(v3(0.86, 0.22, 0.20)),
        r_elbow_pole=v3(-0.82, 0.34, -0.46),
        l_elbow_pole=v3(0.74, 0.30, -0.60),
        shrug=0.33,
    )

    # Beat 2 (f10, 0.17s — BOLT IMPACT ABSORB & REAR-HEEL BRACE):
    # Elastic recoil into lowest athletic root, rear heel plants cleanly (footstep cue 0.17s)
    p_absorb = make_pose(
        hips_pos=v3(-0.015, 0.022, 0.848),
        hips_rot=(9.0, -16.5, -3.6),
        spine_rot=(7.0, -9.0, -3.0),
        head_rot=(1.2, 1.0, -0.8),
        l_foot=l_anchor, l_foot_yaw=12.0, l_foot_pitch=2.8, l_foot_roll=2.2, l_knee_pole=l_knee,
        r_foot=r_anchor, r_foot_yaw=-28.0, r_foot_pitch=2.0, r_foot_roll=-1.8, r_knee_pole=r_knee,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.068, -0.468, 1.186),
        blade_dir=safe_norm(v3(-0.30, -0.32, 0.898)),
        hilt_palm_hint=safe_norm(v3(0.84, 0.24, 0.28)),
        r_elbow_pole=v3(-0.84, 0.38, -0.39),
        l_elbow_pole=v3(0.72, 0.26, -0.64),
        shrug=0.36,
    )

    # Beat 3 (f19, 0.32s — DECISIVE HIP-LED BAT-AWAY REDIRECT):
    # Hips fire forward-left, spine counter-torques, wrists snap the blade cleanly across torso
    # center to a crisp high-left diagonal bat-away with generous elbow/torso clearance
    p_redirect = make_pose(
        hips_pos=v3(0.026, -0.048, 0.882),
        hips_rot=(12.5, 11.5, 2.4),
        spine_rot=(12.5, 14.5, 2.0),
        head_rot=(1.8, -1.0, 0.4),
        l_foot=l_anchor, l_foot_yaw=12.0, l_foot_pitch=0.0, l_foot_roll=0.5, l_knee_pole=l_knee,
        r_foot=r_anchor, r_foot_yaw=-28.0, r_foot_pitch=17.5, r_foot_roll=0.5, r_knee_pole=r_knee,
        arm_mode="saber_2h",
        hilt_pos=v3(0.108, -0.518, 1.150),
        blade_dir=safe_norm(v3(0.64, -0.36, 0.68)),
        hilt_palm_hint=safe_norm(v3(0.64, 0.48, -0.34)),
        r_elbow_pole=v3(-0.66, 0.30, -0.69),
        l_elbow_pole=v3(0.85, 0.38, -0.36),
        shrug=0.29,
    )

    # Beat 4 (f25, 0.42s — ZANSHIN ARREST & POISE):
    # Controlled martial deceleration after the bat-away, hips rising cleanly, rear heel settling
    p_zanshin = make_pose(
        hips_pos=v3(0.016, -0.022, 0.910),
        hips_rot=(8.8, 2.0, 0.8),
        spine_rot=(10.5, 10.5, 0.6),
        head_rot=(2.0, -0.4, 0.2),
        l_foot=l_anchor, l_foot_yaw=12.0, l_foot_pitch=0.0, l_foot_roll=0.0, l_knee_pole=l_knee,
        r_foot=r_anchor, r_foot_yaw=-28.0, r_foot_pitch=7.5, r_foot_roll=0.0, r_knee_pole=r_knee,
        arm_mode="saber_2h",
        hilt_pos=v3(0.044, -0.462, 1.146),
        blade_dir=safe_norm(v3(0.54, -0.56, 0.628)),
        hilt_palm_hint=safe_norm(v3(0.65, 0.42, -0.42)),
        r_elbow_pole=v3(-0.72, 0.44, -0.54),
        l_elbow_pole=v3(0.80, 0.48, -0.36),
        shrug=0.26,
    )

    def _arc_micro(spec: dict, fr: int, tot: int) -> dict:
        """Carve C1-smooth 3D sweep arcs and hip pre-coil with zero boundary kinks."""
        s = dict(spec)
        # 1. C1-smooth hip-led right pre-coil & athletic knee dip entering intercept (f01..f05)
        if 0 < fr < 6:
            u = fr / 6.0
            coil_env = math.sin(math.pi * u) ** 2
            hp, hy, hr = spec["hips_rot"]
            sp, sy, sr = spec["spine_rot"]
            s["hips_rot"] = (hp + 1.4 * coil_env, hy - 5.0 * coil_env, hr - 0.7 * coil_env)
            s["spine_rot"] = (sp + 0.6 * coil_env, sy + 5.5 * coil_env, sr + 0.8 * coil_env)
            s["hips_pos"] = spec["hips_pos"] + v3(-0.011 * coil_env, 0.011 * coil_env, -0.011 * coil_env)

        # 2. C1-smooth outward elliptical arc bow on hilt during intercept, bat-away, and recovery
        bow_y = 0.0
        loft_z = 0.0
        if 0 < fr < 6:
            env = math.sin(math.pi * (fr / 6.0)) ** 2
            bow_y = -0.026 * env
            loft_z = -0.016 * env
        elif 10 < fr < 19:
            env = math.sin(math.pi * ((fr - 10.0) / 9.0)) ** 2
            bow_y = -0.046 * env
            loft_z = 0.015 * env
        elif 25 < fr < tot:
            env = math.sin(math.pi * ((fr - 25.0) / float(tot - 25))) ** 2
            bow_y = -0.018 * env
            loft_z = 0.012 * env

        delta = v3(0.0, bow_y, loft_z)
        if delta.length > 1e-6:
            s["hilt_pos"] = spec["hilt_pos"] + delta
            if "_override_r_pos" in spec:
                s["_override_r_pos"] = spec["_override_r_pos"] + delta
            if "_override_l_pos" in spec:
                s["_override_l_pos"] = spec["_override_l_pos"] + delta
        return s

    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, p_intercept, "smooth", 0.11),
            (10, p_absorb, "smooth", 0.04),
            (19, p_redirect, "smooth", 0.10),
            (25, p_zanshin, "smooth", 0.04),
            (36, ready, "smoother", 0.04),
        ],
        loop=False,
        enable_robe=False,
        ground_mode="min_floor",
        micro_fn=_arc_micro,
    )

    _refine_deflect_robe(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.10,
        "footsteps": [0.17],
    }
    return frames, meta
