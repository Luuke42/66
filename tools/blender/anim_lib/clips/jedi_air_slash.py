"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_air_slash (jedi) -- v2.2.0 Phase 1A
0.45 s downward aerial cleave (27 frames, hit_window [0.10, 0.30], apex 0.20 s):
legs tucked mid-leap, saber raised high behind the head with an arched back, then a full-body
crunch drives a vertical two-handed cleave down the centreline while the legs extend to brace
for landing. Airborne ground mode (the controller owns the jump arc).
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.authoring import P, jedi_guard_pose, keyframed, nv, palm_for
from anim_lib.core import MixamoCache, RigInfo, v3

CLIP_NAME = "jedi_air_slash"
VARIANT = "jedi"


def _air_legs(tuck: float) -> dict:
    """Tucked (1.0) -> landing-extended (0.0) leg targets relative to a 0.96 m pelvis."""
    return dict(
        l_foot=v3(0.150, -0.200 - 0.02 * tuck, 0.120 + 0.240 * tuck), l_foot_yaw=10.0, l_foot_pitch=18.0 + 14.0 * tuck,
        r_foot=v3(-0.160, 0.060 + 0.08 * tuck, 0.100 + 0.200 * tuck), r_foot_yaw=-22.0, r_foot_pitch=30.0 + 16.0 * tuck,
        l_knee_pole=nv(0.10, -1.0, 0.15), r_knee_pole=nv(-0.20, -1.0, 0.10), toe_flat=False,
    )


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]
    base = P(G, hips_pos=v3(0.0, 0.0, 0.960), hips_rot=(6.0, -18.0, 0.0), **_air_legs(1.0))

    bd_up = nv(0.02, 0.55, 0.83)
    p_raise = P(
        base,
        hips_rot=(0.0, -14.0, 0.0),
        spine_rot=(-9.0, 10.0, 0.0),
        head_rot=(-6.0, 2.0, 0.0),
        hilt_pos=v3(-0.070, -0.080, 1.620),
        blade_dir=bd_up,
        hilt_palm_hint=palm_for(bd_up, gb, gp, roll_deg=0.0),
        r_elbow_pole=nv(-0.80, -0.10, -0.59),
        l_elbow_pole=nv(0.80, -0.10, -0.59),
        shrug=0.40,
        **_air_legs(1.05),
    )
    bd_cut = nv(0.05, -0.62, -0.78)
    p_apex = P(
        base,
        hips_rot=(16.0, -10.0, 0.0),
        spine_rot=(24.0, 6.0, 0.0),
        head_rot=(10.0, 0.0, 0.0),
        hilt_pos=v3(-0.030, -0.520, 0.980),
        blade_dir=bd_cut,
        hilt_palm_hint=palm_for(bd_cut, gb, gp, roll_deg=0.0),
        r_elbow_pole=nv(-0.70, 0.30, -0.65),
        l_elbow_pole=nv(0.70, 0.30, -0.65),
        shrug=0.24,
        **_air_legs(0.45),
    )
    bd_ft = nv(0.06, -0.26, -0.96)
    p_follow = P(
        p_apex,
        spine_rot=(28.0, 6.0, 0.0),
        hilt_pos=v3(-0.020, -0.430, 0.800),
        blade_dir=bd_ft,
        hilt_palm_hint=palm_for(bd_ft, gb, gp, roll_deg=0.0),
        **_air_legs(0.15),
    )
    p_end = P(base, **_air_legs(0.35))
    keys = [
        (0, base, "linear", 0.0),
        (5, p_raise, "smooth", 0.0),
        (12, p_apex, "snap_attack", 0.16),
        (18, p_follow, "ease_out", 0.0),
        (27, p_end, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, ground="airborne", air_updraft=10.0, wind_back=6.0)
    return frames, {"loop": False, "hit_window": [0.10, 0.30], "apex_sec": 0.20}
