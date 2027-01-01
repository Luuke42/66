"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_low_r (jedi) -- v2.2.0 Phase 1A
0.33 s low-RIGHT blaster-bolt intercept (20 frames): hips wind right, hilt snaps to the
right hip with the blade tip driven down-right-forward, rear boot loads, wrists absorb the
bolt impact, controlled settle back into guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, build_jedi_snap_block, jedi_guard_pose, nv, palm_for
from anim_lib.core import FOOT_SOLE_Z, MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_deflect_low_r"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    bd = nv(-0.46, -0.50, -0.73)
    p_int = P(
        G,
        hips_pos=v3(-0.010, -0.020, 0.895),
        hips_rot=(7.5, -34.0, 2.5),
        spine_rot=(7.0, 4.0, 5.0),
        head_rot=(6.0, -14.0, 1.5),
        r_foot=v3(-0.200, 0.190, FOOT_SOLE_Z), r_foot_yaw=-34.0,
        hilt_pos=v3(-0.285, -0.360, 0.950),
        blade_dir=bd,
        hilt_palm_hint=palm_for(bd, G["blade_dir"], G["hilt_palm_hint"], roll_deg=0.0),
        r_elbow_pole=nv(-0.85, 0.35, -0.39),
        l_elbow_pole=nv(0.35, -0.15, -0.92),
        shrug=0.20,
    )
    bd_r = nv(-0.58, -0.36, -0.73)
    p_rec = P(
        p_int,
        hips_pos=v3(-0.018, -0.008, 0.885),
        spine_rot=(5.5, 1.0, 6.0),
        hilt_pos=p_int["hilt_pos"] + v3(-0.030, 0.028, 0.012),
        blade_dir=bd_r,
        hilt_palm_hint=palm_for(bd_r, G["blade_dir"], G["hilt_palm_hint"], roll_deg=0.0),
    )
    frames = build_jedi_snap_block(rig, G, p_int, p_rec, total_frames=20, k_intercept=5, k_recoil=9, k_settle=14)
    return frames, {"loop": False, "hit_window": None, "apex_sec": 0.083}
