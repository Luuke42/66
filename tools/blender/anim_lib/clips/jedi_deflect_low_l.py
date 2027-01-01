"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_low_l (jedi) -- v2.2.0 Phase 1A
0.33 s low-LEFT blaster-bolt intercept (20 frames): knees drop, torso opens to the left,
hilt snaps to the left hip with the blade tip driven down-left-forward (Soresu low parry),
bolt-impact recoil through the wrists, then a controlled settle back into guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, build_jedi_snap_block, jedi_guard_pose, nv, palm_for
from anim_lib.core import FOOT_SOLE_Z, MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_deflect_low_l"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    bd = nv(0.52, -0.50, -0.69)
    p_int = P(
        G,
        hips_pos=v3(0.020, -0.030, 0.895),
        hips_rot=(7.5, -11.0, -3.0),
        spine_rot=(7.0, 22.0, -6.0),
        head_rot=(6.0, 14.0, -2.0),
        l_foot=v3(0.185, -0.215, FOOT_SOLE_Z), l_foot_yaw=14.0,
        hilt_pos=v3(0.095, -0.400, 0.950),
        blade_dir=bd,
        hilt_palm_hint=palm_for(bd, G["blade_dir"], G["hilt_palm_hint"], roll_deg=0.0),
        r_elbow_pole=nv(-0.60, 0.10, -0.79),
        l_elbow_pole=nv(0.80, 0.20, -0.56),
        shrug=0.20,
    )
    bd_r = nv(0.62, -0.38, -0.69)
    p_rec = P(
        p_int,
        hips_pos=v3(0.028, -0.015, 0.885),
        spine_rot=(5.5, 25.0, -7.0),
        hilt_pos=p_int["hilt_pos"] + v3(0.030, 0.028, 0.012),
        blade_dir=bd_r,
        hilt_palm_hint=palm_for(bd_r, G["blade_dir"], G["hilt_palm_hint"], roll_deg=0.0),
    )
    frames = build_jedi_snap_block(rig, G, p_int, p_rec, total_frames=20, k_intercept=5, k_recoil=9, k_settle=14)
    return frames, {"loop": False, "hit_window": None, "apex_sec": 0.083}
