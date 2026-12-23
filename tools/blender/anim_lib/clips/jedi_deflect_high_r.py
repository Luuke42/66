"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_high_r (jedi)
Mirrored Great Sword two-handed block raise and recovery stitched from
'Great Sword Blocking.fbx' (15f) and 'Great Sword Blocking (1).fbx' (23f).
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
    v3,
)

CLIP_NAME = "jedi_deflect_high_r"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    fa = mixamo.load_retargeted(
        "Great Sword Blocking.fbx",
        target_frames=15,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        mirror_x=True,
    )
    fb = mixamo.load_retargeted(
        "Great Sword Blocking (1).fbx",
        target_frames=23,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        mirror_x=True,
    )
    dx = fa[-1][0].x - fb[0][0].x
    dy = fa[-1][0].y - fb[0][0].y
    shifted_fb = [(v3(hp.x + dx, hp.y + dy, hp.z), wr) for hp, wr in fb]
    frames = fa[:-1] + shifted_fb
    mx = sum(hp.x for hp, _ in frames) / len(frames)
    my = sum(hp.y for hp, _ in frames) / len(frames)
    frames = [(v3(hp.x - mx, hp.y - my, hp.z), wr) for hp, wr in frames]

    align_mocap_saber_2h(rig, frames, hilt_sep=0.135, shrug=0.24, mirrored_source=True)
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.35,
        passes=1,
        bone_filter={"LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    min_z, footsteps = ground_clip_feet(rig, frames, mode="min_floor")
    return frames, {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.23,
        "footsteps": footsteps,
        "min_z": min_z,
    }
