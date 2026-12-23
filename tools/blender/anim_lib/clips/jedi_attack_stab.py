"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_stab (jedi)
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    BACK, DOWN, FOOT_SOLE_Z, FPS, FWD, LEFT, RIGHT, UP,
    MixamoCache, RigInfo, build_jedi_deflect_clip, build_keyframed_clip,
    clamp, jedi_force_push_coil_pose, jedi_ready_pose,
    layer_upper_body_on_mocap, lerp, make_cover_low_pose, make_pose,
    make_roll_pushoff, make_roll_tuck, make_trooper_aim_micro,
    safe_norm, simulate_robe_bones, ground_clip_feet, solve_pose_spec,
    trooper_aim_pose, trooper_low_ready_pose, v3,
)

CLIP_NAME = "jedi_attack_stab"
VARIANT = "jedi"


def _apply_lunge_robe_clearance(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]]
) -> None:
    """Keep outer Jedi cloak panels cleanly flared outside deeply lunged thighs.

    During rapid hip counter-yaw in the thrust and extraction recoil, the generic
    yaw-drag cloth sway can pull RobeFrontL/R or RobeBackL/R inward into the
    inner beige tunic/thighs. Enforce smooth minimum outward/forward clearance
    while preserving frame 0 and frame N boundary continuity.
    """
    n = len(frames)
    if n < 6:
        return

    # Target local (pitch_x, roll_z) offsets in degrees relative to Hips rest robe frame
    robe_keys = ("RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR")
    targets: Dict[str, List[Tuple[float, float]]] = {k: [] for k in robe_keys}

    for i, (_, wr) in enumerate(frames):
        # Smooth envelope: 0.0 at f00 and fN so clip endpoints match jedi_ready_pose
        t_in = clamp(i / 5.0, 0.0, 1.0)
        t_out = clamp((n - 1 - i) / 5.0, 0.0, 1.0)
        env = min(t_in * t_in * (3.0 - 2.0 * t_in), t_out * t_out * (3.0 - 2.0 * t_out))

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.95)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.95)))
        r_back_deg = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.95)))

        for rb in robe_keys:
            base_R = wr["Hips"] @ rig.local_rest_R[rb]
            rel = base_R.transposed() @ wr[rb]
            # simulate_robe_bones composes R_sway = Rx(px) @ Rz(rz), which matches ZYX Euler order exactly
            e = rel.to_euler("ZYX")
            px = math.degrees(e.x)
            rz = math.degrees(e.z)

            if rb == "RobeFrontL":
                min_px = clamp(-(l_fwd_deg + 14.0), -54.0, -30.0)
                max_rz = -28.0
                px = lerp(px, min(px, min_px), env)
                rz = lerp(rz, min(rz, max_rz), env)
            elif rb == "RobeFrontR":
                min_px = clamp(-(r_fwd_deg + 12.0), -52.0, -14.0)
                min_rz = 26.0
                px = lerp(px, min(px, min_px), env)
                rz = lerp(rz, max(rz, min_rz), env)
            elif rb == "RobeBackL":
                max_rz = -28.0
                rz = lerp(rz, min(rz, max_rz), env)
            elif rb == "RobeBackR":
                min_px = clamp(r_back_deg + 12.0, 4.0, 44.0)
                min_rz = 26.0
                px = lerp(px, max(px, min_px), env)
                rz = lerp(rz, max(rz, min_rz), env)

            targets[rb].append((px, rz))

    # Gentle bidirectional smoothing pass so cloth motion stays silky with zero step spikes
    for rb in robe_keys:
        pts = targets[rb]
        for _ in range(2):
            sm = [pts[0]]
            for i in range(1, n - 1):
                px = 0.25 * pts[i - 1][0] + 0.50 * pts[i][0] + 0.25 * pts[i + 1][0]
                rz = 0.25 * pts[i - 1][1] + 0.50 * pts[i][1] + 0.25 * pts[i + 1][1]
                sm.append((px, rz))
            sm.append(pts[-1])
            pts = sm

        for i, (_, wr) in enumerate(frames):
            px, rz = pts[i]
            R_sway = Matrix.Rotation(math.radians(px), 3, "X") @ Matrix.Rotation(math.radians(rz), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()
    # 11. jedi_attack_stab (AAA two-handed lunging forward thrust, 48f / 0.80s)
    # Kinetic phases:
    #   f00 -> f05 : Weight shift & blade leveling onto horizontal thrust line
    #   f05 -> f10 : Deep coiled rear-foot chamber, front foot unweighting for lunge
    #   f10 -> f13 : Hip-led ignition, spine counter-torque, front knee shooting forward
    #   f13 -> f16 : Blazing horizontal drive along -Y, front foot stomping into deep lunge
    #   f16 -> f19 : Full piercing extension along -Y, blade dead straight down forearm line
    #   f19 -> f22 : Impact punch-through & shoulder/wrist follow-through (no frozen hold)
    #   f22 -> f29 : Crisp axial extraction recoil, weight snapping back onto rear foot
    #   f29 -> f39 : Front foot re-plant & disciplined zanshin guard gather
    #   f39 -> f48 : Damped recovery into canonical Chudan ready stance

    st_gather = make_pose(
        hips_pos=v3(-0.04, 0.06, 0.89),
        hips_rot=(7.5, -26.0, -2.0),
        spine_rot=(8.5, -3.0, -1.5),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.19, -0.22, FOOT_SOLE_Z + 0.010), l_foot_yaw=13.0, l_foot_pitch=7.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-34.0, r_foot_pitch=0.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.18, -0.23, 1.07),
        blade_dir=safe_norm(v3(0.16, -0.95, 0.26)),
        hilt_palm_hint=safe_norm(v3(0.83, 0.22, -0.51)),
        r_elbow_pole=v3(-0.72, 0.62, -0.32),
        l_elbow_pole=v3(0.62, 0.26, -0.74),
        shrug=0.26,
    )

    st_coil = make_pose(
        hips_pos=v3(-0.09, 0.17, 0.79),
        hips_rot=(14.0, -42.0, -4.5),
        spine_rot=(13.0, -20.0, -3.5),
        head_rot=(2.5, 0.0, 0.0),
        l_foot=v3(0.19, -0.21, FOOT_SOLE_Z + 0.056), l_foot_yaw=11.0, l_foot_pitch=20.0,
        r_foot=v3(-0.23, 0.32, FOOT_SOLE_Z), r_foot_yaw=-44.0, r_foot_pitch=0.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.28, -0.06, 1.00),
        blade_dir=safe_norm(v3(0.03, -0.998, 0.04)),
        hilt_palm_hint=safe_norm(v3(0.90, 0.12, -0.42)),
        r_elbow_pole=v3(-0.66, 0.72, -0.24),
        l_elbow_pole=v3(0.46, -0.08, -0.88),
        shrug=0.28,
    )

    # Hip-led launch ignition (~25% of arm travel, ~45% of hip yaw, spine holds elastic counter-torque)
    st_launch = make_pose(
        hips_pos=v3(-0.05, 0.01, 0.78),
        hips_rot=(16.5, -14.0, -1.0),
        spine_rot=(14.0, -20.0, -2.5),
        head_rot=(2.5, 0.0, 0.0),
        l_foot=v3(0.20, -0.37, FOOT_SOLE_Z + 0.036), l_foot_yaw=9.0, l_foot_pitch=13.0,
        r_foot=v3(-0.23, 0.32, FOOT_SOLE_Z), r_foot_yaw=-38.0, r_foot_pitch=14.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.21, -0.33, 1.02),
        blade_dir=safe_norm(v3(0.02, -0.999, 0.025)),
        hilt_palm_hint=safe_norm(v3(0.91, 0.08, -0.40)),
        r_elbow_pole=v3(-0.66, 0.58, -0.48),
        l_elbow_pole=v3(0.53, 0.09, -0.84),
        shrug=0.31,
    )

    # Blazing mid-thrust drive (~73% of arm travel, front foot stomping firmly down, spine whipping forward)
    st_drive = make_pose(
        hips_pos=v3(-0.01, -0.18, 0.755),
        hips_rot=(20.0, 8.0, 1.2),
        spine_rot=(16.5, 2.0, 0.0),
        head_rot=(3.0, 0.0, 0.0),
        l_foot=v3(0.21, -0.59, FOOT_SOLE_Z), l_foot_yaw=6.5, l_foot_pitch=2.0,
        r_foot=v3(-0.23, 0.32, FOOT_SOLE_Z), r_foot_yaw=-30.0, r_foot_pitch=32.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.09, -0.80, 1.05),
        blade_dir=safe_norm(v3(0.005, -1.0, 0.012)),
        hilt_palm_hint=safe_norm(v3(0.93, 0.02, -0.36)),
        r_elbow_pole=v3(-0.60, 0.42, -0.68),
        l_elbow_pole=v3(0.58, 0.22, -0.78),
        shrug=0.37,
    )

    # Full piercing horizontal extension along -Y
    st_thrust = make_pose(
        hips_pos=v3(0.01, -0.28, 0.74),
        hips_rot=(21.5, 14.0, 2.0),
        spine_rot=(18.0, 10.0, 1.0),
        head_rot=(3.0, 0.0, 0.0),
        l_foot=v3(0.21, -0.63, FOOT_SOLE_Z), l_foot_yaw=6.0, l_foot_pitch=0.0,
        r_foot=v3(-0.23, 0.32, FOOT_SOLE_Z), r_foot_yaw=-26.0, r_foot_pitch=40.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.03, -1.075, 1.055),
        blade_dir=safe_norm(v3(0.0, -1.0, 0.005)),
        hilt_palm_hint=safe_norm(v3(0.94, 0.0, -0.34)),
        r_elbow_pole=v3(-0.56, 0.34, -0.76),
        l_elbow_pole=v3(0.60, 0.28, -0.75),
        shrug=0.41,
    )

    st_penetrate = make_pose(**{
        **st_thrust,
        "hips_pos": v3(0.01, -0.295, 0.73),
        "hips_rot": (22.5, 15.5, 2.5),
        "spine_rot": (19.0, 11.5, 1.2),
        "r_foot_pitch": 42.0,
        "hilt_pos": v3(-0.025, -1.095, 1.048),
        "blade_dir": safe_norm(v3(0.0, -1.0, 0.0)),
        "shrug": 0.43,
    })

    # Crisp axial extraction recoil — snapping blade cleanly back & catching weight on rear leg
    st_recoil = make_pose(
        hips_pos=v3(-0.02, -0.04, 0.87),
        hips_rot=(10.5, -6.0, -1.5),
        spine_rot=(9.5, 4.0, -1.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.40, FOOT_SOLE_Z + 0.050), l_foot_yaw=10.0, l_foot_pitch=16.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-30.0, r_foot_pitch=5.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.15, -0.49, 1.09),
        blade_dir=safe_norm(v3(0.11, -0.97, 0.20)),
        hilt_palm_hint=safe_norm(v3(0.84, 0.18, -0.50)),
        r_elbow_pole=v3(-0.72, 0.56, -0.40),
        l_elbow_pole=v3(0.68, 0.42, -0.60),
        shrug=0.28,
    )

    st_settle = make_pose(
        hips_pos=v3(-0.01, 0.01, 0.92),
        hips_rot=(5.5, -16.0, -0.5),
        spine_rot=(9.0, 5.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.23, FOOT_SOLE_Z), l_foot_yaw=12.0, l_foot_pitch=0.0,
        r_foot=v3(-0.20, 0.21, FOOT_SOLE_Z), r_foot_yaw=-28.0, r_foot_pitch=0.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.10, -0.39, 1.11),
        blade_dir=safe_norm(v3(0.27, -0.86, 0.43)),
        hilt_palm_hint=safe_norm(v3(0.70, 0.30, -0.46)),
        r_elbow_pole=v3(-0.74, 0.56, -0.36),
        l_elbow_pole=v3(0.74, 0.52, -0.40),
        shrug=0.25,
    )

    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (5, st_gather, "ease_in", 0.0),
            (10, st_coil, "coil_in", 0.0),
            (13, st_launch, "ease_in", 0.06),
            (16, st_drive, "linear", 0.04),
            (19, st_thrust, "coil_in", 0.04),
            (22, st_penetrate, "smooth", 0.0),
            (29, st_recoil, "smooth", 0.0),
            (39, st_settle, "smooth", 0.0),
            (48, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    _apply_lunge_robe_clearance(rig, frames)
    _meta = (
        lambda loop=False, hit_window=None, apex_sec=None, footsteps=None: {
            "loop": loop,
            "hit_window": hit_window,
            "apex_sec": apex_sec,
            "footsteps": footsteps or [],
        }
    )(loop=False, hit_window=[0.22, 0.35], apex_sec=0.32, footsteps=fs if fs else [0.27, 0.65])
    return frames, _meta
