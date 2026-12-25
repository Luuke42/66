"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_dodge_f (jedi)
Quaternius UAL 1 (CC0) 'Roll' acrobatic Force-assisted forward combat somersault
(40 frames / 0.6667 s @ 60 FPS) with clean right-hand saber retention and floor grounding.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_saber_2h,
    ground_clip_feet,
    simulate_robe_bones,
    smooth_clip_quats,
)

CLIP_NAME = "jedi_dodge_f"
VARIANT = "jedi"

TOTAL_FRAMES = 40  # 0.6667 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_quaternius(
        "Roll",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=True,
        loop=False,
    )
    align_mocap_saber_2h(
        rig,
        frames,
        mode="right_orient_only",
        r_finger_preset="grip_saber",
        l_release_preset="relaxed",
    )
    smooth_clip_quats(rig, frames, loop=False, strength=0.40, passes=2)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=22.0)
    min_z, fs = ground_clip_feet(rig, frames, mode="body_floor")
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.25,
        "footsteps": fs if fs else [0.25, 0.45],
        "min_z": min_z,
    }
