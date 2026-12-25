"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_heavy (jedi)
Quaternius UAL 1 (CC0) 'Sword_Attack' full-body lunging heavy cleave (72 frames /
1.20 s @ 60 FPS), C1 time-warped so the devastating downward-forward cut peaks
dead-center in JediController's HEAVY_ATTACK hit_window [0.38, 0.55] (apex_sec = 0.48 s).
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

CLIP_NAME = "jedi_attack_heavy"
VARIANT = "jedi"

TOTAL_FRAMES = 72  # 1.200 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_quaternius(
        "Sword_Attack",
        pack="ual1",
        in_place=True,
        loop=False,
    )
    # Peak forward cut in UAL1 Sword_Attack occurs at u=0.54; warp smoothly to u=0.40 (0.48 s apex!)
    frames = retime_mocap_clip(
        rig,
        raw,
        target_frames=TOTAL_FRAMES,
        loop=False,
        time_warp_fn=make_peak_time_warp(0.40, 0.54),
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
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=18.0)
    return frames, {
        "loop": False,
        "hit_window": [0.38, 0.55],
        "apex_sec": 0.48,
        "footsteps": fs if fs else [0.433],
        "min_z": min_z,
    }
