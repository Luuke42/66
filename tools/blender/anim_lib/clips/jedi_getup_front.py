"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_getup_front (jedi) -- v2.2.0 Phase 1A
1.05 s athletic Force-assisted ground recovery from prone (63 frames):
prone push-up -> 3-point kneeling crouch with left palm posted on the floor -> buoyant
Force-assisted spring rise -> crisp snap into two-handed Soresu guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_getup, jedi_guard_pose
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_getup_front"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_getup(rig, "jedi", "front", total_frames=63, end_pose=jedi_guard_pose(), robe=True)
