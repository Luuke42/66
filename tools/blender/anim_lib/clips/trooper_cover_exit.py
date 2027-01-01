"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_exit (trooper) -- v2.2.0 Phase 1A
Crisp 0.283 s tactical cover push-off exit (17 frames):
  - explodes cleanly out of the braced cover stance (matching trooper_cover_low_idle_l),
    drives hips upward while squaring shoulders downrange (-Y), and sweeps the DC-15S
    smoothly into exact trooper_low_ready_pose()
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, keyframed, nv, trooper_ready
from anim_lib.clips.trooper_cover_enter import cover_brace_pose
from anim_lib.core import FOOT_SOLE_Z, MixamoCache, RigInfo, v3

CLIP_NAME = "trooper_cover_exit"
VARIANT = "trooper"

TOTAL_FRAMES = 17  # 0.2833 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    cover = cover_brace_pose()
    ready = trooper_ready()

    p_coil = P(
        cover,
        hips_pos=v3(0.012, 0.080, 0.575),
        hips_rot=(20.0, 38.0, -2.0),
        spine_rot=(16.0, 4.0, -1.0),
        head_rot=(4.0, 26.0, 0.0),
        r_foot_pitch=26.0,
        rifle_pos=v3(0.045, -0.282, 0.835),
        rifle_dir=nv(0.86, -0.38, 0.32),
        shrug=0.20,
    )
    p_drive = P(
        ready,
        hips_pos=v3(0.004, 0.020, 0.905),
        hips_rot=(8.5, 8.0, -0.8),
        spine_rot=(10.0, 4.5, -0.4),
        head_rot=(1.8, 6.0, 0.0),
        l_foot=v3(0.185, -0.155, FOOT_SOLE_Z), l_foot_yaw=16.0, l_foot_pitch=0.0,
        r_foot=v3(-0.190, 0.045, FOOT_SOLE_Z + 0.062), r_foot_yaw=-4.0, r_foot_pitch=16.0,
        rifle_pos=v3(-0.085, -0.268, 1.095),
        rifle_dir=nv(0.85, -0.48, -0.06),
        shrug=0.19,
    )

    keys = [
        (0, cover, "linear", 0.0),
        (5, p_coil, "smooth", 0.0),
        (11, p_drive, "ease_out", 0.0),
        (TOTAL_FRAMES, ready, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=False, ground="min_floor")
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(11 / 60.0, 3)}
