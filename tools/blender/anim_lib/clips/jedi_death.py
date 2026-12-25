"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_death (jedi)
Quaternius UAL 1 (CC0) 'Death01' dramatic Jedi collapse animation (84 frames / 1.40 s
@ 60 FPS) feeding cleanly into Jolt Physics ragdoll.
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

CLIP_NAME = "jedi_death"
VARIANT = "jedi"

TOTAL_FRAMES = 84  # 1.40 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_quaternius(
        "Death01",
        pack="ual1",
        target_frames=TOTAL_FRAMES,
        in_place=False,
        loop=False,
    )
    x0, y0 = frames[0][0].x, frames[0][0].y
    for i in range(len(frames)):
        hp, wr = frames[i]
        frames[i] = (Vector((hp.x - x0, hp.y - y0, hp.z)), wr)

    align_mocap_saber_2h(
        rig,
        frames,
        mode="right_orient_only",
        r_finger_preset="grip_saber",
        l_release_preset="relaxed",
    )
    smooth_clip_quats(rig, frames, loop=False, strength=0.45, passes=2)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=6.0)
    min_z, _ = ground_clip_feet(rig, frames, mode="body_floor")
    return frames, {"loop": False, "apex_sec": 0.95, "footsteps": [], "min_z": min_z}
