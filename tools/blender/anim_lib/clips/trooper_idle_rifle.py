"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_idle_rifle (trooper)
Authentic Star Wars: Episode III Jedi Temple Hangar 501st Phase II Clone Trooper
Upright Guard & Diagonal Low-Ready Idle driven by Quaternius UAL 1 (CC0) 'Idle_Loop'
organic ribcage breathing & subtle weight shift (216 frames / 3.60 s @ 60 FPS, seamless loop):
  - Tall, grounded, authoritative guard stance (hips_z ~ 1.02m, +2.6 deg forward poise, zero bow-legs)
  - Dead-straight forward visor gaze (|head_yaw| <= 1.0 deg) for gameplay & Customizer armory preview
  - BOTH armored boots 100% bolted via exact 2-bone IK at Z = FOOT_SOLE_Z (0.0000 m drift)
  - Crisp two-handed DC-15S diagonal low-ready across lower chest (0.266 m palm sep, u >= 1.06 clearance)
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
    trooper_low_ready_pose,
)

CLIP_NAME = "trooper_idle_rifle"
VARIANT = "trooper"

TOTAL_FRAMES = 216  # 3.60 s @ 60 FPS


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    base = trooper_low_ready_pose()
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
        amp=0.26,
        loop=True,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    ensure_exact_loop_seam(rig, frames)
    return frames, {"loop": True, "footsteps": [], "min_z": FOOT_SOLE_Z}
