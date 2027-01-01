"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_parry_recoil_r (jedi) -- v2.2.0 Phase 1A
0.50 s blade-deflected upper-body recoil to the RIGHT (30 frames): the blade is beaten out past
the right shoulder, the torso rocks back and opens right, the head rides the impact, the lead
heel lifts, then the Jedi re-centres into guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_parry_recoil
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_parry_recoil_r"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_parry_recoil(rig, "R")
