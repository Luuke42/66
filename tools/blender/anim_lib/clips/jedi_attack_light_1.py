"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_1 (jedi)
Quaternius UAL 2 (CC0) 'Sword_Regular_A' + 'Sword_Regular_A_Rec' stitched combo opener
(48 frames / 0.80 s @ 60 FPS), C1 time-warped so the sweeping diagonal forward slash
peaks dead-center in JediController's hit_window [0.18, 0.36] (apex_sec = 0.27 s).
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
    stitch_mocap_clips,
)

CLIP_NAME = "jedi_attack_light_1"
VARIANT = "jedi"

TOTAL_FRAMES = 48  # 0.800 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    part_a = mixamo.load_quaternius("Sword_Regular_A", pack="ual2", in_place=True, loop=False)
    part_rec = mixamo.load_quaternius("Sword_Regular_A_Rec", pack="ual2", in_place=True, loop=False)
    merged = stitch_mocap_clips(rig, part_a, part_rec, overlap_frames=4)

    # Raw strike peak sits at f16 / len(merged) (~0.20); warp smoothly to u=0.34 (0.27 s apex!)
    src_peak_u = 16.0 / max(1.0, float(len(merged) - 1))
    frames = retime_mocap_clip(
        rig,
        merged,
        target_frames=TOTAL_FRAMES,
        loop=False,
        time_warp_fn=make_peak_time_warp(0.34, src_peak_u),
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
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=10.0)
    return frames, {
        "loop": False,
        "hit_window": [0.18, 0.36],
        "apex_sec": 0.27,
        "footsteps": fs if fs else [0.18, 0.62],
        "min_z": min_z,
    }
