"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_pull_slash (jedi) -- v2.2.0 Phase 1A
0.50 s Force-pull follow-up slash (30 frames, hit_window [0.14, 0.32], apex 0.22 s):
left hand extended in a clawing pull while the saber chambers high behind the right shoulder,
hips fire first, the blade sweeps horizontally right -> left through the arriving target as the
left hand snaps back to the chest, wrapped follow-through, then return to two-handed guard.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, jedi_guard_pose, keyframed, nv, palm_for
from anim_lib.core import MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_pull_slash"
VARIANT = "jedi"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]

    bd_ch = nv(-0.42, 0.50, 0.76)
    p_pull = P(
        G,
        arm_mode="saber_1h",
        hips_pos=v3(0.000, 0.020, 0.920),
        hips_rot=(5.0, -36.0, -1.0),
        spine_rot=(5.0, 28.0, 1.0),
        head_rot=(2.0, 4.0, 0.0),
        hilt_pos=v3(-0.300, -0.080, 1.300),
        blade_dir=bd_ch,
        hilt_palm_hint=palm_for(bd_ch, gb, gp, roll_deg=-10.0),
        r_elbow_pole=nv(-0.78, 0.40, -0.48),
        l_hand_pos=v3(0.200, -0.560, 1.300),
        l_hand_grip=nv(-0.25, -0.20, 0.95),
        l_hand_palm=nv(-0.90, -0.30, 0.05),
        l_elbow_pole=nv(0.70, 0.20, -0.68),
        l_fingers="force_claw",
        shrug=0.26,
    )
    bd_apex = nv(0.86, -0.50, 0.08)
    p_apex = P(
        p_pull,
        hips_pos=v3(0.010, -0.035, 0.895),
        hips_rot=(8.0, 4.0, -1.5),
        spine_rot=(7.0, 22.0, -2.5),
        head_rot=(2.0, 6.0, 0.0),
        r_foot_pitch=16.0,
        hilt_pos=v3(0.040, -0.550, 1.150),
        blade_dir=bd_apex,
        hilt_palm_hint=palm_for(bd_apex, gb, gp, roll_deg=-55.0),
        r_elbow_pole=nv(-0.55, 0.35, -0.76),
        l_hand_pos=v3(0.170, -0.180, 1.200),
        l_hand_grip=nv(-0.10, -0.40, 0.91),
        l_hand_palm=nv(-0.30, -0.20, -0.93),
        l_elbow_pole=nv(0.80, 0.30, -0.52),
        l_fingers="force_claw",
    )
    bd_ft = nv(0.78, 0.58, 0.02)
    p_follow = P(
        p_apex,
        hips_rot=(7.0, 16.0, -2.0),
        spine_rot=(6.0, 30.0, -3.0),
        hilt_pos=v3(0.280, -0.300, 1.100),
        blade_dir=bd_ft,
        hilt_palm_hint=palm_for(bd_ft, gb, gp, roll_deg=-60.0),
        r_foot_pitch=20.0,
        l_fingers="relaxed",
    )
    keys = [
        (0, G, "linear", 0.0),
        (5, p_pull, "smooth", 0.0),
        (13, p_apex, "whip", 0.18),
        (19, p_follow, "ease_out", 0.0),
        (30, G, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, wind_back=12.0)
    return frames, {"loop": False, "hit_window": [0.14, 0.32], "apex_sec": 0.22}
