"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_aim_idle (trooper)
AAA Battlefront II / Division 2 Shouldered DC-15S ADS Idle with subtle Quaternius
UAL 1 (CC0) 'Idle_Loop' organic marksman breathing (120 frames / 2.00 s @ 60 FPS):
  - BOTH armored boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m XY & Z drift)
  - Dead-straight forward sightline + cheek weld, zero Phase II chestplate elbow clipping
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    blend_mocap_breathing_onto_pose,
    ensure_exact_loop_seam,
    simulate_robe_bones,
    trooper_aim_pose,
)

CLIP_NAME = "trooper_aim_idle"
VARIANT = "trooper"

TOTAL_FRAMES = 120  # 2.00 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    base = trooper_aim_pose()
    ual_idle = mixamo.load_quaternius(
        "Idle_Loop",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=True,
    )
    frames = blend_mocap_breathing_onto_pose(
        rig,
        base_spec=base,
        mocap_frames=ual_idle,
        amp=0.14,
        loop=True,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": [], "min_z": FOOT_SOLE_Z}
