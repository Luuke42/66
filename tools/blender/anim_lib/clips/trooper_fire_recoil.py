"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_fire_recoil (trooper)
Real 60 FPS firing base from 'Firing Rifle (1).fbx' (first 25%) accented with
a crisp shoulder-pocket DC-15S recoil kick peaking at 0.05s.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FWD,
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    simulate_robe_bones,
)

CLIP_NAME = "trooper_fire_recoil"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Firing Rifle (1).fbx",
        target_frames=16,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.0, 0.25),
    )
    n_m1 = max(1, len(frames) - 1)
    for i, (hp, wr) in enumerate(frames):
        t = i / n_m1
        # Crisp recoil pulse peaking at ~0.05s (t ~ 0.19) and settling smoothly back to ready
        if t < 0.19:
            u = t / 0.19
            kick = math.sin(u * math.pi * 0.5)
        else:
            u = clamp((t - 0.19) / 0.81, 0.0, 1.0)
            kick = (1.0 - u) ** 1.8 * math.cos(u * math.pi * 0.65)
        hp.y += 0.022 * kick
        wr["Spine1"] = char_rot_matrix(-3.8 * kick, 0.0, 0.0) @ wr["Spine1"]
        wr["Spine2"] = char_rot_matrix(-6.2 * kick, -1.8 * kick, 0.0) @ wr["Spine2"]
        wr["Head"] = char_rot_matrix(2.5 * kick, 0.0, 0.0) @ wr["Head"]

    align_mocap_rifle_hands(rig, frames, aim_target_dir=FWD, aim_blend=0.80, fore_dist=0.270)
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": False, "apex_sec": 0.05, "footsteps": [], "min_z": min_z}
