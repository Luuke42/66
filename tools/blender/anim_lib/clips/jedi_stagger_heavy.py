"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_stagger_heavy (jedi) -- v2.2.0 Phase 1A
1.15 s heavy stagger recoil (69 frames): violent impact whiplash, two alternating catch steps
back, hunched recovery with a living breathing / lateral-sway tail so a 1.25 s parry stun
never freezes on a static end frame.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_jedi_stagger_heavy
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "jedi_stagger_heavy"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_jedi_stagger_heavy(rig, total_frames=69)
