"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_3 (jedi)
Quaternius UAL 2 (CC0) 'Sword_Regular_C' sweeping 3-hit combo finisher (64 frames /
1.0667 s @ 60 FPS), trimmed cleanly and C1 time-warped so the wide forward cut peaks
dead-center inside JediController's hit_window [0.33, 0.56] (apex_sec = 0.46 s).
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_saber_2h,
    ground_mocap_stance_feet_ik,
    make_peak_time_warp,
    retime_mocap_clip,
    simulate_robe_bones,
    smooth_clip_quats,
)

CLIP_NAME = "jedi_attack_light_3"
VARIANT = "jedi"

TOTAL_FRAMES = 64  # 1.0667 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_quaternius(
        "Sword_Regular_C",
        pack="ual2",
        frame_frac=(0.0, 0.82),
        in_place=True,
        loop=False,
    )
    # Peak forward cut in Sword_Regular_C occurs at 0.16 of full clip -> 0.16 / 0.82 = 0.195 of slice
    frames = retime_mocap_clip(
        rig,
        raw,
        target_frames=TOTAL_FRAMES,
        loop=False,
        time_warp_fn=make_peak_time_warp(0.43, 0.195),
    )
    align_mocap_saber_2h(
        rig,
        frames,
        mode="right_orient_only",
        r_finger_preset="grip_saber",
        l_release_preset="force_open",
    )
    smooth_clip_quats(rig, frames, loop=False, strength=0.30, passes=1, bone_filter={"RightHand"})
    min_z, fs = ground_mocap_stance_feet_ik(rig, frames, loop=False, contact_band=0.065)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=16.0)
    return frames, {
        "loop": False,
        "hit_window": [0.33, 0.56],
        "apex_sec": 0.46,
        "footsteps": fs if fs else [0.317],
        "min_z": min_z,
    }
