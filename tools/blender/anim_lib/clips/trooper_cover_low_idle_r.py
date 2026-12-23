"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_idle_r (trooper)
Deep crouched low-cover right-edge hold from mirrored 'Strafing.fbx' (0.68..1.00
ping-pong loop @ 60 FPS) with canonical DC-15S grip alignment.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    ground_clip_feet,
    ping_pong_loop,
    safe_norm,
    simulate_robe_bones,
    v3,
)

CLIP_NAME = "trooper_cover_low_idle_r"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    raw = mixamo.load_retargeted(
        "Strafing.fbx",
        target_frames=48,
        yaw_offset_deg=95.0,
        in_place=True,
        loop=False,
        frame_frac=(0.68, 1.00),
        mirror_x=True,
    )
    frames = ping_pong_loop(raw, 96)
    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(-0.76, -0.35, 0.54)),
        aim_blend=0.70,
        fore_dist=0.270,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift")
    return frames, {"loop": True, "footsteps": [], "min_z": min_z}
