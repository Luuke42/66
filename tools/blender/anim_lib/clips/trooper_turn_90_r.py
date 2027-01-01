"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_turn_90_r (trooper) -- v2.2.0 Phase 1A
Crisp 0.48 s two-step tactical 90 deg RIGHT pivot in shouldered ADS stance (29 frames):
visor leads the sector sweep, right boot opens on a circular arc, DC-15S stays shouldered
on target line, left boot re-squares. Pelvis stays centred on the turn axis.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import build_turn_90, trooper_aim
from anim_lib.core import MixamoCache, RigInfo

CLIP_NAME = "trooper_turn_90_r"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    return build_turn_90(rig, trooper_aim(), "R", total_frames=29, robe=False, wind_back=0.0)
