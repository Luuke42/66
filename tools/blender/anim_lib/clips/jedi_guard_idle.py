"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_guard_idle (jedi) -- v2.2.0 Phase 1A
Looping composed Soresu / Episode III Obi-Wan ready guard (150 frames / 2.50 s):
  - hilt centred on the navel-sternum line, blade rising across the centreline
  - asymmetric diaphragmatic breathing with vertebral phase lag, hip-led weight shift
  - blade micro-poise (sub-2 deg figure-eight) driven as a rigid wrist rotation
  - ZERO walking arm swing, boots bolted with exact 2-bone IK (0.000 m drift)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, add3, build_stationary_loop, jedi_guard_pose
from anim_lib.core import MixamoCache, RigInfo, safe_norm, v3

CLIP_NAME = "jedi_guard_idle"
VARIANT = "jedi"

TOTAL_FRAMES = 150  # 2.50 s meditative combat tempo


def _breath(ph: float) -> float:
    return -0.86 * math.cos(ph) + 0.20 * math.sin(2.0 * ph - 0.15) - 0.04 * math.cos(3.0 * ph)


def _weight(ph: float) -> float:
    return 0.88 * math.sin(ph - 0.35) + 0.12 * math.sin(2.0 * ph + 0.40)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()

    def spec(u: float, _fr: int) -> dict:
        ph = 2.0 * math.pi * u
        b = _breath(ph)
        w = _weight(ph)
        b_sp = _breath(ph - 0.45)
        b_hand = _breath(ph - 0.78)
        w_hand = _weight(ph - 0.70)
        f8x = math.sin(2.0 * ph - 1.15)
        f8z = math.cos(2.0 * ph - 0.65)
        # Rigid blade micro-poise: yaw + pitch wobble applied to BOTH blade and palm (wrist-consistent)
        R_poise = (
            Matrix.Rotation(math.radians(1.3 * w_hand + 0.5 * f8x), 3, "Z")
            @ Matrix.Rotation(math.radians(-1.1 * b_hand + 0.4 * f8z), 3, "X")
        )
        return P(
            G,
            hips_pos=G["hips_pos"] + v3(0.012 * w, -0.007 * w + 0.003 * b, 0.006 * b - 0.002 * w),
            hips_rot=add3(G["hips_rot"], (-0.5 * b + 0.3 * w, 1.7 * w, -0.9 * w)),
            spine_rot=add3(G["spine_rot"], (-0.9 * b_sp, -1.2 * w, 0.35 * w)),
            head_rot=add3(G["head_rot"], (-0.45 * b, 1.6 * math.sin(ph - 0.85) + 0.3 * math.sin(2.0 * ph - 0.3), 0.55 * math.cos(ph - 0.7))),
            hilt_pos=G["hilt_pos"] + v3(0.010 * w_hand + 0.003 * f8x, -0.006 * b_hand, 0.011 * b_hand + 0.003 * f8z),
            blade_dir=safe_norm(R_poise @ G["blade_dir"]),
            hilt_palm_hint=safe_norm(R_poise @ G["hilt_palm_hint"]),
            shrug=G["shrug"] + 0.022 * b_sp,
        )

    frames = build_stationary_loop(rig, spec, TOTAL_FRAMES, G, robe=True, wind_back=1.5)
    return frames, {"loop": True, "hit_window": None, "apex_sec": None, "footsteps": []}
