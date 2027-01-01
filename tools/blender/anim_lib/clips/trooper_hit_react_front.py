"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_hit_react_front (trooper) -- v2.2.0 Phase 1A
0.30 s additive FRONTAL hit flinch (18 frames, is_additive=True, ref=trooper_aim_idle):
  - upper-body delta (q_ref^-1 * q_frame) ready for Godot AnimationNodeAdd2
  - chestplate impact snaps thorax backward, helmet pitches up with cervical lag,
    DC-15S jolts back & muzzle lifts before recovering cleanly to exact zero delta
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import add3, build_additive_from_offsets, impulse_env, trooper_aim
from anim_lib.core import UP, MixamoCache, RigInfo, clamp, safe_norm, v3

CLIP_NAME = "trooper_hit_react_front"
VARIANT = "trooper"

TOTAL_FRAMES = 18  # 0.300 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    base = trooper_aim()

    def _offsets(u: float, _fr: int) -> dict:
        k = impulse_env(u, peak=0.22, decay=2.1, ring=0.35)
        k_lag = impulse_env(clamp(u - 0.08, 0.0, 1.0), peak=0.24, decay=2.2, ring=0.25)
        return {
            "spine_rot": add3(base["spine_rot"], (-15.0 * k, -4.5 * k, 2.2 * k)),
            "head_rot": add3(base["head_rot"], (-12.5 * k_lag, 3.0 * k_lag, -4.0 * k_lag)),
            "rifle_pos": base["rifle_pos"] + v3(0.016 * k, 0.058 * k, 0.034 * k),
            "rifle_dir": safe_norm(v3(0.045 * k, -1.0, 0.185 * k)),
            "rifle_up": UP.copy(),
            "shrug": clamp(base["shrug"] + 0.11 * k, 0.0, 0.42),
        }

    add_frames, _ = build_additive_from_offsets(rig, base, TOTAL_FRAMES, _offsets)
    return add_frames, {
        "loop": False,
        "is_additive": True,
        "additive_ref": "trooper_aim_idle",
        "hit_window": None,
        "apex_sec": 0.067,
        "footsteps": [],
    }
