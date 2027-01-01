"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_fire_recoil_add (trooper) -- v2.2.0 Phase 1A
0.167 s additive DC-15S fire recoil delta (10 frames, is_additive=True, ref=trooper_aim_idle):
  - upper-body delta (q_ref^-1 * q_frame) ready for Godot AnimationNodeAdd2 on top of
    aim idle, walk, strafe, crouch, or cover-peek without disturbing leg locomotion
  - sharp stock-into-shoulder kick (+3.8 cm back) + crisp muzzle climb (+4.2 deg)
  - damped shoulder-pocket arrest returning cleanly to exact zero delta at frame 10
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import add3, build_additive_from_offsets, impulse_env, trooper_aim
from anim_lib.core import UP, MixamoCache, RigInfo, clamp, safe_norm, v3

CLIP_NAME = "trooper_fire_recoil_add"
VARIANT = "trooper"

TOTAL_FRAMES = 10  # 0.1667 s @ 60 FPS, crisp peak at f02..f03 (0.033..0.05 s)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    base = trooper_aim()

    def _offsets(u: float, _fr: int) -> dict:
        k = impulse_env(u, peak=0.22, decay=2.0, ring=0.65)
        k_lag = impulse_env(clamp(u - 0.08, 0.0, 1.0), peak=0.22, decay=2.2, ring=0.45)
        return {
            "spine_rot": add3(base["spine_rot"], (-4.8 * k, -2.0 * k, 0.9 * k)),
            "head_rot": add3(base["head_rot"], (0.9 * k_lag, 0.0, 0.0)),
            "rifle_pos": base["rifle_pos"] + v3(0.005 * k, 0.038 * k, 0.015 * k),
            "rifle_dir": safe_norm(v3(0.014 * k, -1.0, 0.074 * k)),
            "rifle_up": UP.copy(),
            "shrug": base["shrug"] + 0.045 * k,
        }

    add_frames, _full_preview = build_additive_from_offsets(rig, base, TOTAL_FRAMES, _offsets)
    return add_frames, {
        "loop": False,
        "is_additive": True,
        "additive_ref": "trooper_aim_idle",
        "hit_window": None,
        "apex_sec": 0.033,
        "footsteps": [],
    }
