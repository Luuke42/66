"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_fire_recoil (trooper)
Crisp anchored DC-15S shoulder-pocket recoil kick (16 frames / 0.267 s @ 60 FPS,
non-looping, peak at apex_sec = 0.05 s):
  - Starts & ends in exact canonical trooper_aim_pose()
  - BOTH armored boots 100% locked at Z = FOOT_SOLE_Z (0.0000 m XY & Z drift —
    recoil is absorbed cleanly through shoulders, chest, and subtle knee flex,
    NEVER sliding the boots back on the floor!)
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    UP,
    MixamoCache,
    RigInfo,
    clamp,
    make_pose,
    pin_feet_zero_slide,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    trooper_aim_pose,
    v3,
)

CLIP_NAME = "trooper_fire_recoil"
VARIANT = "trooper"

TOTAL_FRAMES = 16  # 0.2667 s @ 60 FPS, peak at f03 (0.05 s)


def _recoil_pulse(t: float) -> float:
    """Fast punch peaking at t=0.19 (0.05s) with crisp damped shoulder recovery."""
    if t <= 0.0 or t >= 1.0:
        return 0.0
    if t < 0.19:
        u = t / 0.19
        return math.sin(u * math.pi * 0.5)
    u = clamp((t - 0.19) / 0.81, 0.0, 1.0)
    # Critically damped settle with tiny authoritative arrest
    env = (1.0 - u) ** 2.1
    return env * math.cos(u * math.pi * 0.55)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    base = trooper_aim_pose()
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None

    for fr in range(TOTAL_FRAMES + 1):
        t = fr / float(TOTAL_FRAMES)
        kick = _recoil_pulse(t)
        # Lagged torso absorption (~1 frame behind rifle impulse)
        kick_lag = _recoil_pulse(clamp(t - 0.06, 0.0, 1.0))

        hips_pos = base["hips_pos"] + v3(0.0, 0.012 * kick_lag, -0.008 * abs(kick_lag))
        hips_rot = (
            base["hips_rot"][0] - 1.2 * kick_lag,
            base["hips_rot"][1] - 0.8 * kick_lag,
            base["hips_rot"][2],
        )
        spine_rot = (
            base["spine_rot"][0] - 5.2 * kick,
            base["spine_rot"][1] - 2.2 * kick,
            base["spine_rot"][2] + 0.8 * kick,
        )
        head_rot = (
            base["head_rot"][0] + 0.8 * kick_lag,
            base["head_rot"][1],
            base["head_rot"][2],
        )
        rifle_pos = base["rifle_pos"] + v3(0.006 * kick, 0.036 * kick, 0.014 * kick)
        rifle_dir = safe_norm(v3(0.012 * kick, -1.0, 0.065 * kick))

        spec = make_pose(
            **{
                **base,
                "hips_pos": hips_pos,
                "hips_rot": hips_rot,
                "spine_rot": spine_rot,
                "head_rot": head_rot,
                "head_world_lock": True,
                "rifle_pos": rifle_pos,
                "rifle_dir": rifle_dir,
                "rifle_up": UP.copy(),
                "rifle_fore_dist": 0.304,
                "shrug": base["shrug"] + 0.04 * kick,
            }
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    pin_feet_zero_slide(
        rig,
        frames,
        mode="stationary",
        l_target=base["l_foot"],
        r_target=base["r_foot"],
        l_yaw=base["l_foot_yaw"],
        r_yaw=base["r_foot_yaw"],
        toe_flat=True,
        loop=False,
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    return frames, {"loop": False, "apex_sec": 0.05, "footsteps": [], "min_z": FOOT_SOLE_Z}
