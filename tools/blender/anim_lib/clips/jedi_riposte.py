"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_riposte (jedi) -- v2.2.0 Phase 1A
0.45 s fast counter-slash out of a parry (27 frames, hit_window [0.10, 0.28], apex 0.18 s):
tight 4-frame chamber to the right shoulder, hips uncoil first (kinetic whip), diagonal
upper-right -> lower-left cut through the centreline with a lunging weight shift (no root
travel), follow-through past the left hip, then a crisp return to guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, jedi_guard_pose, keyframed, nv, palm_for
from anim_lib.core import FOOT_SOLE_Z, MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_riposte"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]

    bd_ch = nv(-0.22, 0.38, 0.90)
    p_chamber = P(
        G,
        hips_pos=v3(0.000, 0.015, 0.925),
        hips_rot=(3.0, -36.0, -1.0),
        spine_rot=(1.0, 20.0, 1.5),
        head_rot=(0.0, 4.0, 0.0),
        hilt_pos=v3(-0.235, -0.200, 1.330),
        blade_dir=bd_ch,
        hilt_palm_hint=palm_for(bd_ch, gb, gp, roll_deg=-10.0),
        r_elbow_pole=nv(-0.80, 0.30, -0.52),
        l_elbow_pole=nv(0.55, -0.10, -0.83),
        shrug=0.26,
    )
    bd_apex = nv(0.58, -0.80, -0.14)
    p_apex = P(
        G,
        hips_pos=v3(0.010, -0.055, 0.890),
        hips_rot=(9.0, -8.0, -2.0),
        spine_rot=(9.0, 18.0, -3.0),
        head_rot=(3.0, 6.0, 0.0),
        r_foot=G["r_foot"].copy(), r_foot_pitch=18.0,
        hilt_pos=v3(0.020, -0.560, 1.100),
        blade_dir=bd_apex,
        hilt_palm_hint=palm_for(bd_apex, gb, gp, roll_deg=-25.0),
        r_elbow_pole=nv(-0.55, 0.30, -0.78),
        l_elbow_pole=nv(0.70, 0.10, -0.70),
        shrug=0.22,
    )
    bd_ft = nv(0.62, -0.18, -0.76)
    p_follow = P(
        p_apex,
        hips_pos=v3(0.015, -0.050, 0.895),
        hips_rot=(8.0, 0.0, -2.5),
        spine_rot=(8.0, 20.0, -4.0),
        hilt_pos=v3(0.190, -0.420, 0.900),
        blade_dir=bd_ft,
        hilt_palm_hint=palm_for(bd_ft, gb, gp, roll_deg=-25.0),
        r_foot_pitch=12.0,
    )
    keys = [
        (0, G, "linear", 0.0),
        (4, p_chamber, "smooth", 0.0),
        (11, p_apex, "snap_attack", 0.18),
        (16, p_follow, "ease_out", 0.0),
        (27, G, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, wind_back=10.0)
    return frames, {"loop": False, "hit_window": [0.10, 0.28], "apex_sec": 0.18}
