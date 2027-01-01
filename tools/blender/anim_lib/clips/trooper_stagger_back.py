"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_stagger_back (trooper) -- v2.2.0 Phase 1A
0.65 s full-body rear-impact stumble stagger (39 frames):
  - heavy impact from behind drives the armored chest forward, jars the DC-15S downward,
    forces an urgent forward left-boot catch lunge followed by a right-boot recovery step,
    then snaps the carbine back up to shouldered ADS readiness
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, keyframed, nv, trooper_aim
from anim_lib.core import FOOT_SOLE_Z, UP, MixamoCache, RigInfo, v3

CLIP_NAME = "trooper_stagger_back"
VARIANT = "trooper"

TOTAL_FRAMES = 39  # 0.650 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    A = trooper_aim()
    lf, rf = A["l_foot"], A["r_foot"]

    p_imp = P(
        A,
        hips_pos=v3(-0.006, -0.055, 0.895),
        hips_rot=(18.0, -16.0, -2.0),
        spine_rot=(24.0, 2.0, -2.5),
        head_rot=(15.0, -3.0, -2.0),
        r_foot_pitch=16.0,
        rifle_pos=v3(-0.155, -0.340, 1.245),
        rifle_dir=nv(0.08, -0.92, -0.38),
        rifle_up=UP.copy(),
        r_elbow_pole=nv(-0.76, 0.22, -0.61),
        l_elbow_pole=nv(0.68, -0.10, -0.73),
        shrug=0.30,
    )
    p_l_lift = P(
        p_imp,
        hips_pos=v3(-0.004, -0.090, 0.862),
        l_foot=lf + v3(0.015, -0.125, 0.085), l_foot_pitch=14.0,
        r_foot_pitch=22.0,
    )
    p_l_plant = P(
        A,
        hips_pos=v3(0.002, -0.118, 0.802),
        hips_rot=(17.0, -18.0, -1.0),
        spine_rot=(20.0, -2.0, -1.0),
        head_rot=(8.0, 0.0, -2.5),
        l_foot=lf + v3(0.025, -0.220, 0.0), l_foot_yaw=12.0, l_foot_pitch=0.0,
        r_foot=rf.copy(), r_foot_pitch=26.0,
        rifle_pos=v3(-0.148, -0.320, 1.215),
        rifle_dir=nv(0.04, -0.95, -0.30),
        shrug=0.25,
    )
    p_r_lift = P(
        p_l_plant,
        hips_pos=v3(0.002, -0.110, 0.848),
        r_foot=rf + v3(-0.005, -0.095, 0.082), r_foot_pitch=16.0,
    )
    p_r_plant = P(
        A,
        hips_pos=v3(0.0, -0.102, 0.892),
        hips_rot=(9.5, -20.0, 0.0),
        spine_rot=(13.5, -4.0, 0.0),
        head_rot=(3.5, 0.0, -3.2),
        l_foot=lf + v3(0.025, -0.220, 0.0), l_foot_yaw=10.0,
        r_foot=rf + v3(-0.010, -0.160, 0.0), r_foot_yaw=-12.0, r_foot_pitch=0.0,
        rifle_pos=v3(-0.146, -0.295, 1.345),
        rifle_dir=nv(0.01, -0.99, -0.08),
        shrug=0.22,
    )
    p_end = P(
        A,
        hips_pos=v3(0.0, -0.095, 0.924),
        l_foot=lf + v3(0.025, -0.220, 0.0), l_foot_yaw=10.0,
        r_foot=rf + v3(-0.010, -0.160, 0.0), r_foot_yaw=-12.0,
    )

    keys = [
        (0, A, "linear", 0.0),
        (5, p_imp, "snap_attack", 0.0),
        (11, p_l_lift, "ease_out", 0.0),
        (17, p_l_plant, "smooth", 0.0),
        (24, p_r_lift, "smooth", 0.0),
        (30, p_r_plant, "smooth", 0.0),
        (TOTAL_FRAMES, p_end, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=False, ground="min_floor")
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(5 / 60.0, 3),
        "root_offset_m": [0.0, -0.095],
    }
