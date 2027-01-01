"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_deflect_overhead (jedi) -- v2.2.0 Phase 1A
0.33 s OVERHEAD intercept (20 frames): Episode III hanging high guard -- hilt snaps above the
right brow, blade laid horizontally across the crown (tip left, slightly raised), knees absorb
the downward bolt / strike impact, controlled settle back into guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, build_jedi_snap_block, jedi_guard_pose, nv, palm_for
from anim_lib.core import MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_deflect_overhead"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    bd = nv(0.90, -0.26, 0.34)
    p_int = P(
        G,
        hips_pos=v3(0.004, 0.000, 0.905),
        hips_rot=(2.0, -18.0, 0.0),
        spine_rot=(-3.0, 10.0, 0.5),
        head_rot=(-12.0, 2.0, 0.0),
        hilt_pos=v3(-0.150, -0.250, 1.640),
        blade_dir=bd,
        hilt_palm_hint=palm_for(bd, G["blade_dir"], G["hilt_palm_hint"], roll_deg=0.0),
        r_elbow_pole=nv(-0.86, 0.15, -0.49),
        l_elbow_pole=nv(0.45, -0.35, -0.82),
        shrug=0.38,
    )
    p_rec = P(
        p_int,
        hips_pos=v3(0.004, 0.010, 0.878),
        hips_rot=(4.0, -18.0, 0.0),
        spine_rot=(0.0, 10.0, 0.5),
        hilt_pos=p_int["hilt_pos"] + v3(0.0, 0.015, -0.045),
        head_rot=(-9.0, 2.0, 0.0),
    )
    frames = build_jedi_snap_block(rig, G, p_int, p_rec, total_frames=20, k_intercept=5, k_recoil=9, k_settle=14)
    return frames, {"loop": False, "hit_window": None, "apex_sec": 0.083}
