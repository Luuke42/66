"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_enter (trooper) -- v2.2.0 Phase 1A
Crisp 0.283 s tactical cover snap-in (17 frames):
  - drives cleanly from trooper_low_ready_pose() into a compact braced low-cover crouch
    matching trooper_cover_low_idle_l (zero wall clipping, DC-15S tucked tight high-port)
  - damped compression settle on arrival gives tangible Division 2 armored snap weight
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, keyframed, nv, trooper_ready
from anim_lib.core import FOOT_SOLE_Z, UP, MixamoCache, RigInfo, make_pose, v3

CLIP_NAME = "trooper_cover_enter"
VARIANT = "trooper"

TOTAL_FRAMES = 17  # 0.2833 s @ 60 FPS


def cover_brace_pose() -> dict:
    """Canonical low-cover brace matching trooper_cover_low_idle_l."""
    return make_pose(
        hips_pos=v3(0.015, 0.095, 0.585),
        hips_rot=(18.0, 52.0, -3.5),
        spine_rot=(18.0, 6.0, -2.0),
        head_rot=(6.0, 56.0, 0.0),
        head_world_lock=True,
        l_foot=v3(0.245, -0.065, FOOT_SOLE_Z), l_foot_yaw=44.0, l_foot_pitch=0.0,
        l_knee_pole=nv(0.75, -0.62, 0.22),
        r_foot=v3(-0.225, 0.165, FOOT_SOLE_Z), r_foot_yaw=58.0, r_foot_pitch=22.0,
        r_knee_pole=nv(0.55, -0.78, 0.28),
        toe_flat=True,
        arm_mode="rifle_2h",
        rifle_pos=v3(0.080, -0.285, 0.825),
        rifle_dir=nv(0.84, -0.32, 0.44),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        r_elbow_pole=nv(-0.32, -0.60, -0.73),
        l_elbow_pole=nv(0.64, 0.20, -0.74),
        shrug=0.16,
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = trooper_ready()
    cover = cover_brace_pose()

    p_drop = P(
        ready,
        hips_pos=v3(0.010, 0.045, 0.780),
        hips_rot=(13.0, 22.0, -2.5),
        spine_rot=(14.0, 6.0, -1.5),
        head_rot=(4.0, 28.0, 0.0),
        l_foot=v3(0.220, -0.110, FOOT_SOLE_Z + 0.055), l_foot_yaw=28.0, l_foot_pitch=8.0,
        r_foot=v3(-0.200, 0.085, FOOT_SOLE_Z), r_foot_yaw=22.0, r_foot_pitch=16.0,
        rifle_pos=v3(-0.010, -0.278, 0.990),
        rifle_dir=nv(0.86, -0.44, 0.16),
        r_elbow_pole=nv(-0.62, -0.22, -0.75),
        l_elbow_pole=nv(0.80, 0.04, -0.60),
        shrug=0.20,
    )
    p_tuck = P(
        cover,
        hips_pos=v3(0.018, 0.105, 0.558),
        hips_rot=(20.5, 55.0, -4.5),
        spine_rot=(20.0, 7.5, -2.5),
        head_rot=(7.0, 58.0, 0.0),
        rifle_pos=v3(0.084, -0.280, 0.802),
        shrug=0.20,
    )

    keys = [
        (0, ready, "linear", 0.0),
        (5, p_drop, "ease_out", 0.0),
        (12, p_tuck, "smooth", 0.0),
        (TOTAL_FRAMES, cover, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=False, ground="min_floor")
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(12 / 60.0, 3)}
