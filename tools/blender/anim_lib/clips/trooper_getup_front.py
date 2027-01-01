"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_getup_front (trooper) -- v2.2.0 Phase 1A
1.15 s braced armored ground recovery from prone (69 frames):
prone push-up -> left-knee lunge braced with left palm on lead thigh -> heavy armored
drive up re-indexing the DC-15S into two hands -> exact trooper_low_ready_pose().
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_getup, trooper_ready
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "trooper_getup_front"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_getup(rig, "trooper", "front", total_frames=69, end_pose=trooper_ready(), robe=False)
