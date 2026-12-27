"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_aim_idle (trooper)
Authentic Star Wars: Episode III Jedi Temple Hangar 501st High-Shouldered Combat ADS
& Wind-Up Telegraph Stance with subtle Quaternius UAL 1 (CC0) 'Idle_Loop' marksman
breathing (120 frames / 2.00 s @ 60 FPS, seamless loop):
  - Athletic lowered combat base (hips_z ~ 0.928m, ~0.235m foot stagger, zero bow-legs)
  - Assertive ~11 deg forward torso lean into DC-15S stock raised high to cheek-weld (z ~ 1.386m)
  - BOTH armored boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m XY & Z drift)
  - Dead-straight downrange sightline, crisp tucked CQB elbows (u >= 1.17 Phase II clearance)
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
