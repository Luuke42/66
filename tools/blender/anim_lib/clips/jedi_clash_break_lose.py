"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_clash_break_lose (jedi) -- v2.2.0 Phase 1A
0.45 s saber-lock clash loss (27 frames): blown back out of the bind, saber forced high,
two crisp staggered backward catch steps into a braced defensive guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_jedi_clash_break
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_clash_break_lose"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_jedi_clash_break(rig, win=False, total_frames=27)
