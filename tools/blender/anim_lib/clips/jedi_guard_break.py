"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_guard_break (jedi) -- v2.2.0 Phase 1A
0.95 s guard break (57 frames): saber knocked violently wide, chest blown open and exposed,
two staggered backward catch steps, then a slow desperate gather back toward guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_jedi_guard_break
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_guard_break"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_jedi_guard_break(rig, total_frames=57)
