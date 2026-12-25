"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_stab (jedi)
Quaternius UAL 2 (CC0) 'Sword_Dash' explosive lunging dash-thrust (48 frames /
0.80 s @ 60 FPS), C1 time-warped so the forward thrust peaks dead-center inside
hit_window [0.22, 0.35] (apex_sec = 0.32 s).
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

CLIP_NAME = "jedi_attack_stab"
VARIANT = "jedi"

TOTAL_FRAMES = 48  # 0.800 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_quaternius(
        "Sword_Dash",
        pack="ual2",
        frame_frac=(0.45, 1.00),
        in_place=True,
        loop=False,
    )
    # Peak forward thrust occurs at (0.81 - 0.45) / 0.55 = 0.655; warp cleanly to u=0.38 (0.304 s!)
    frames = retime_mocap_clip(
        rig,
        raw,
        target_frames=TOTAL_FRAMES,
        loop=False,
        time_warp_fn=make_peak_time_warp(0.38, 0.655),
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
        "hit_window": [0.22, 0.35],
        "apex_sec": 0.32,
        "footsteps": fs if fs else [0.27, 0.65],
        "min_z": min_z,
    }
