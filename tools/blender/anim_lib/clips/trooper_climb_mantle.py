"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_climb_mantle (trooper) -- v2.2.0 Phase 1A
0.75 s armored 2.0m wall mantle (45 frames @ 60 FPS): shares the repaced PCHIP armored
wall-mantle builder with trooper_climb_high so runtime code referencing either name plays
the exact gameplay-paced mantle cleanly.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.clips import trooper_climb_high
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "trooper_climb_mantle"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return trooper_climb_high.build(rig, mixamo)
