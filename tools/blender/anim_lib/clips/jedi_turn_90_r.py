"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_turn_90_r (jedi) -- v2.2.0 Phase 1A
Crisp 0.48 s two-step foot-pivot 90 deg RIGHT turn in Soresu guard (29 frames):
head leads, rear boot swings on a circular arc, lead boot re-squares, blade stays on line.
Pelvis stays on the turn axis (in-place engine) -- the controller applies -90 deg yaw at the end.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_turn_90, jedi_guard_pose
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_turn_90_r"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_turn_90(rig, jedi_guard_pose(), "R", total_frames=29, robe=True)
