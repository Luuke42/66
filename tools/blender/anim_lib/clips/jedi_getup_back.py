"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_getup_back (jedi) -- v2.2.0 Phase 1A
1.05 s athletic Force-assisted ground recovery from supine (63 frames):
supine crunch-sit with left palm posted behind -> roll forward over planted left boot into
3-point crouch -> buoyant Force-assisted spring rise -> two-handed Soresu guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_getup, jedi_guard_pose
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_getup_back"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_getup(rig, "jedi", "back", total_frames=63, end_pose=jedi_guard_pose(), robe=True)
