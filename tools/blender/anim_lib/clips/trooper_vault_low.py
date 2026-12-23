"""Standalone 60 FPS Mixamo mocap clip module for Order 66: Fall of the Temple.

Clip: trooper_vault_low (trooper)
Real 60 FPS athletic vault over a 1.0 m low barrier from 'Vault Over Box.fbx'
(0.06..0.42), keeping right-hand DC-15S carry clear during the mid-vault
left-hand push-off and grounding takeoff/landing boots at Z=0.019 m.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    MixamoCache,
    RigInfo,
    align_mocap_rifle_hands,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    slerp_mat3,
    smooth_clip_quats,
    solve_pose_spec,
    trooper_low_ready_pose,
    v3,
    vlerp,
)

CLIP_NAME = "trooper_vault_low"
VARIANT = "trooper"


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames = mixamo.load_retargeted(
        "Vault Over Box.fbx",
        target_frames=56,
        yaw_offset_deg=0.0,
        in_place=True,
        loop=False,
        frame_frac=(0.06, 0.42),
    )

    def _smoothstep(t: float) -> float:
        t = max(0.0, min(1.0, t))
        return t * t * (3.0 - 2.0 * t)

    def _left_weight_fn(_i: int, u: float) -> float:
        # Smoothly release left hand for the barrier plant (0.14..0.28) and re-grip smoothly (0.68..0.86)
        if u < 0.14 or u > 0.86:
            return 1.0
        if u < 0.28:
            return 1.0 - _smoothstep((u - 0.14) / 0.14)
        if u > 0.68:
            return _smoothstep((u - 0.68) / 0.18)
        return 0.0

    align_mocap_rifle_hands(
        rig,
        frames,
        aim_target_dir=safe_norm(v3(0.18, -0.94, -0.22)),
        aim_blend=0.85,
        fore_dist=0.270,
        left_weight_fn=_left_weight_fn,
    )
    # Smoothly recover the final 28% back into upright trooper_low_ready_pose()
    # so landing never finishes bent forward 90 deg with arms flung behind the hips.
    hp_ready, wr_ready = solve_pose_spec(rig, trooper_low_ready_pose())
    n_m1 = max(1, len(frames) - 1)
    for i in range(len(frames)):
        u = i / float(n_m1)
        if u >= 0.72:
            w = _smoothstep((u - 0.72) / 0.28)
            hp_i, wr_i = frames[i]
            hp_new = vlerp(hp_i, hp_ready, w)
            wr_new = {bn: slerp_mat3(wr_i[bn], wr_ready[bn], w) for bn in wr_i}
            frames[i] = (hp_new, wr_new)
    smooth_clip_quats(
        rig,
        frames,
        loop=False,
        strength=0.50,
        passes=2,
        bone_filter={"LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"},
    )
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift")
    if not footsteps:
        footsteps = [0.15, 0.72]
    return frames, {"loop": False, "apex_sec": 0.38, "footsteps": footsteps, "min_z": min_z}
