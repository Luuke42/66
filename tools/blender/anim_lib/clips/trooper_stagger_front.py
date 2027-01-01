"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_stagger_front (trooper) -- v2.2.0 Phase 1A
0.65 s full-body frontal heavy stagger (39 frames):
  - heavy impact to the chestplate snaps the armored torso backward, jars the DC-15S
    up-right across the chest, triggers an urgent right-boot backward catch step followed
    by a stabilizing left-boot step, then re-squares into shouldered ADS readiness
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, keyframed, nv, trooper_aim
from anim_lib.core import FOOT_SOLE_Z, UP, MixamoCache, RigInfo, v3

CLIP_NAME = "trooper_stagger_front"
VARIANT = "trooper"

TOTAL_FRAMES = 39  # 0.650 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    A = trooper_aim()
    lf, rf = A["l_foot"], A["r_foot"]

    p_imp = P(
        A,
        hips_pos=v3(0.008, 0.035, 0.910),
        hips_rot=(-5.0, -24.0, 2.0),
        spine_rot=(-14.0, -8.0, 3.0),
        head_rot=(-14.0, 4.0, -4.0),
        l_foot_pitch=-8.0,
        rifle_pos=v3(-0.125, -0.205, 1.415),
        rifle_dir=nv(0.24, -0.84, 0.48),
        rifle_up=UP.copy(),
        r_elbow_pole=nv(-0.76, 0.25, -0.60),
        l_elbow_pole=nv(0.68, -0.05, -0.73),
        shrug=0.34,
    )
    p_r_lift = P(
        p_imp,
        hips_pos=v3(0.010, 0.068, 0.892),
        hips_rot=(-3.0, -25.0, 1.5),
        spine_rot=(-10.0, -6.0, 2.0),
        r_foot=rf + v3(-0.015, 0.120, 0.088), r_foot_pitch=16.0,
        l_foot_pitch=0.0,
    )
    p_r_plant = P(
        A,
        hips_pos=v3(0.006, 0.095, 0.838),
        hips_rot=(4.0, -22.0, 0.0),
        spine_rot=(2.0, -5.0, 1.0),
        head_rot=(-3.0, 2.0, -2.0),
        l_foot=lf.copy(),
        r_foot=rf + v3(-0.025, 0.205, 0.0), r_foot_yaw=-18.0, r_foot_pitch=0.0,
        rifle_pos=v3(-0.135, -0.245, 1.295),
        rifle_dir=nv(0.14, -0.95, 0.26),
        shrug=0.26,
    )
    p_l_lift = P(
        p_r_plant,
        hips_pos=v3(0.004, 0.105, 0.855),
        l_foot=lf + v3(0.005, 0.085, 0.076), l_foot_pitch=12.0,
    )
    p_l_plant = P(
        A,
        hips_pos=v3(0.002, 0.098, 0.878),
        hips_rot=(8.5, -20.0, 0.0),
        spine_rot=(12.0, -4.0, 0.0),
        head_rot=(2.5, 0.0, -3.0),
        l_foot=lf + v3(0.008, 0.145, 0.0),
        r_foot=rf + v3(-0.025, 0.205, 0.0), r_foot_yaw=-16.0,
        rifle_pos=v3(-0.140, -0.260, 1.345),
        rifle_dir=nv(0.05, -0.99, 0.08),
        shrug=0.22,
    )
    p_end = P(
        A,
        hips_pos=v3(0.0, 0.085, 0.922),
        l_foot=lf + v3(0.008, 0.145, 0.0),
        r_foot=rf + v3(-0.025, 0.205, 0.0), r_foot_yaw=-14.0,
    )

    keys = [
        (0, A, "linear", 0.0),
        (5, p_imp, "snap_attack", 0.0),
        (11, p_r_lift, "ease_out", 0.0),
        (17, p_r_plant, "smooth", 0.0),
        (24, p_l_lift, "smooth", 0.0),
        (29, p_l_plant, "smooth", 0.0),
        (TOTAL_FRAMES, p_end, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=False, ground="min_floor")
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(5 / 60.0, 3),
        "root_offset_m": [0.0, 0.085],
    }
