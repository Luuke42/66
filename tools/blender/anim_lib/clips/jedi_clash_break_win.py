"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_clash_break_win (jedi) -- v2.2.0 Phase 1A
0.45 s saber-lock clash win (27 frames, hit_window [0.10, 0.25], apex 0.183 s):
explosive forward hip-and-shoulder drive breaking the bind, sweeping the opponent's blade
clear down-left, then settling into a commanding forward guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_jedi_clash_break
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_clash_break_win"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_jedi_clash_break(rig, win=True, total_frames=27)
