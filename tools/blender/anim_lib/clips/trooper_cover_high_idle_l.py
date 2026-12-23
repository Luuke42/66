"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_high_idle_l (trooper)

Tactical 501st Phase II Clone Trooper high-cover LEFT-corner hold inspired by
Tom Clancy's The Division and Star Wars Battlefront II:
  - Athletic stacked upright stance pressed tightly against a Temple pillar
    (hips_z ~0.928-0.950m, right shoulder braced against the -Y pillar face,
    facing +X toward the left corner edge, preserving the baseline s=+1 side).
  - Anatomically uncrossed staggered combat feet solidly grounded at FOOT_SOLE_Z
    with subtle rear-heel weight transfer and zero skating.
  - DC-15S held high-ready muzzle-up tightly across the chest/left shoulder so
    the barrel stays inside the pillar footprint (muzzle X <= 0.32m) and rides
    with the torso's kinetic chain with crisp armor clearance and zero pinching.
  - C1 periodic Fritsch-Carlson PCHIP kinetic chain: hip-led weight transfer,
    progressive vertebral counter-torque, ribcage breathing, clavicle bracing,
    inertial weapon follow-through, and a crisp corner-check visor glance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    UP,
    MixamoCache,
    RigInfo,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_high_idle_l"
VARIANT = "trooper"

# 96 frames @ 60 FPS = 1.60s (+6.7% vs 1.50s baseline, cleanly within +/-15%)
TOTAL_FRAMES = 96


class _PeriodicPCHIP:
    """Monotone C1-continuous periodic Fritsch-Carlson cubic Hermite spline on [0, 1)."""

    def __init__(self, knots: Sequence[Tuple[float, float]]) -> None:
        ordered = sorted((float(t) % 1.0, float(v)) for t, v in knots)
        self.ts: List[float] = [t for t, _ in ordered]
        self.ys: List[float] = [v for _, v in ordered]
        n = len(ordered)
        assert n >= 2, "Periodic PCHIP requires at least 2 knots"

        hs: List[float] = []
        ds: List[float] = []
        for i in range(n):
            j = (i + 1) % n
            dt = self.ts[j] - self.ts[i]
            if dt <= 0.0:
                dt += 1.0
            hs.append(dt)
            ds.append((self.ys[j] - self.ys[i]) / dt)

        self.hs = hs
        self.ms: List[float] = []
        for i in range(n):
            i_prev = (i - 1) % n
            d0 = ds[i_prev]
            d1 = ds[i]
            if d0 * d1 <= 0.0:
                self.ms.append(0.0)
            else:
                h0 = hs[i_prev]
                h1 = hs[i]
                w1 = 2.0 * h1 + h0
                w2 = h1 + 2.0 * h0
                self.ms.append((w1 + w2) / (w1 / d0 + w2 / d1))

    def eval(self, phase: float) -> float:
        u = phase % 1.0
        n = len(self.ts)
        idx = n - 1
        for i in range(n - 1):
            if self.ts[i] <= u < self.ts[i + 1]:
                idx = i
                break
        if u < self.ts[0]:
            idx = n - 1

        j = (idx + 1) % n
        h = self.hs[idx]
        du = u - self.ts[idx]
        if du < 0.0:
            du += 1.0
        s = du / h
        s2 = s * s
        s3 = s2 * s

        h00 = 2.0 * s3 - 3.0 * s2 + 1.0
        h10 = s3 - 2.0 * s2 + s
        h01 = -2.0 * s3 + 3.0 * s2
        h11 = s3 - s2
        return (
            h00 * self.ys[idx]
            + h10 * h * self.ms[idx]
            + h01 * self.ys[j]
            + h11 * h * self.ms[j]
        )


# Asymmetric periodic tactical choreography curves (phase in [0, 1)):
#   0.00 : Stacked cover neutral (weight settled on rear anchor leg)
#   0.22 : Controlled combat inhale & poised readiness coil
#   0.44 : Forward corner-check weight load & visor glance along pillar edge
#   0.62 : Brief corner read & poised tension hold
#   0.82 : Deliberate reset & subtle left-flank situational glance
_CURVE_WEIGHT_FWD = _PeriodicPCHIP([
    (0.00, 0.00),
    (0.22, 0.34),
    (0.44, 1.00),
    (0.62, 0.74),
    (0.82, 0.06),
])
_CURVE_BREATH = _PeriodicPCHIP([
    (0.00, 0.00),
    (0.24, 1.00),
    (0.46, 0.56),
    (0.68, 0.08),
    (0.85, 0.28),
])
_CURVE_HEAD_YAW = _PeriodicPCHIP([
    (0.00, 56.0),
    (0.18, 51.0),
    (0.42, 26.0),   # Crisp tactical visor check toward the pillar corner edge
    (0.58, 30.0),   # Poised corner-read hold
    (0.80, 64.0),   # Subtle left-flank corridor check before returning to neutral
])
_CURVE_HEAD_PITCH = _PeriodicPCHIP([
    (0.00, 3.8),
    (0.20, 2.8),
    (0.42, 0.8),    # Chin slightly level/lifted scanning past the pillar edge
    (0.58, 2.2),
    (0.80, 4.6),
])
_CURVE_HEAD_ROLL = _PeriodicPCHIP([
    (0.00, -2.2),
    (0.20, -3.2),
    (0.42, -6.6),   # Authentic tactical edge-lean helmet tilt
    (0.58, -5.0),
    (0.80, -1.4),
])


def _eval_pose(phase: float) -> dict:
    """Evaluate a single frame of the periodic tactical high-cover LEFT-corner hold."""
    # Hip-led kinetic chain phase lags: hips lead -> spine follows -> arms/DC-15S trail
    w_hip = _CURVE_WEIGHT_FWD.eval(phase)
    w_spine = _CURVE_WEIGHT_FWD.eval(phase - 0.038)
    w_arm = _CURVE_WEIGHT_FWD.eval(phase - 0.075)

    br_spine = _CURVE_BREATH.eval(phase)
    br_arm = _CURVE_BREATH.eval(phase - 0.055)

    # Subtle 2-harmonic tension micro-life (zero frozen/static frames anywhere in cycle)
    tau = 2.0 * math.pi * phase
    micro_a = math.sin(tau)
    micro_b = math.sin(2.0 * tau - 0.45)

    # Hips: stacked upright against Temple pillar (hips_z strictly within 0.928-0.949m)
    hips_x = -0.020 + 0.028 * w_hip + 0.002 * micro_b
    hips_y = 0.072 - 0.016 * w_hip + 0.003 * micro_a
    hips_z = 0.934 + 0.014 * br_spine - 0.009 * w_hip + 0.002 * micro_b

    hips_pitch = 5.4 + 2.0 * w_hip - 1.0 * br_spine
    hips_yaw = 73.5 - 3.6 * w_hip + 0.7 * micro_a
    hips_roll = -2.2 - 1.8 * w_hip - 0.4 * br_spine

    # Progressive vertebral counter-torque, ribcage breathing, and pillar shoulder brace
    spine_pitch = 9.0 - 3.4 * br_spine + 1.5 * w_spine
    spine_yaw = 7.2 - 2.4 * w_spine + 0.8 * micro_b
    spine_roll = -3.4 - 2.6 * w_spine + 0.6 * br_spine

    # Horizon-locked helmet corner check & flank scan
    head_pitch = _CURVE_HEAD_PITCH.eval(phase) + 0.4 * micro_b
    head_yaw = _CURVE_HEAD_YAW.eval(phase) + 0.7 * micro_a
    head_roll = _CURVE_HEAD_ROLL.eval(phase)

    # Solidly grounded, anatomically uncrossed staggered combat stance:
    #   Left leg (outer/+Y lead leg toward corner) planted forward-left
    #   Right leg (inner/-Y pillar-side anchor leg) braced rear-right
    # Rear anchor heel unloads gently (+3.8 deg) on forward weight transfer while toes stay flush
    l_foot = v3(0.205, 0.162, FOOT_SOLE_Z)
    r_foot = v3(-0.215, -0.055, FOOT_SOLE_Z)
    l_foot_yaw = 56.0
    r_foot_yaw = 82.0
    r_foot_pitch = 3.8 * w_hip
    l_foot_pitch = 0.0

    # Explicit anatomical knee poles tracking each foot's heading (zero knock-knees)
    l_knee_pole = safe_norm(v3(0.89, -0.38 + 0.04 * w_hip, 0.14))
    r_knee_pole = safe_norm(v3(0.86, -0.46 + 0.03 * w_hip, 0.14))

    # DC-15S High-Ready Muzzle-Up Hold:
    #   - Anchored cleanly to the phase-lagged torso frame so chestplate and bicep/forearm
    #     armor maintain generous clearance throughout the entire cycle (reach ~0.29-0.31m).
    #   - Barrel held steeply muzzle-up (effective fwd.z ~0.86-0.89, safely below 0.92)
    #     and cants slightly steeper inward during the corner check so muzzle stays tucked
    #     strictly inside the pillar footprint (muzzle X <= 0.315m).
    rifle_pos = v3(
        0.285 + 0.022 * w_arm - 0.005 * br_arm + 0.003 * micro_b,
        -0.088 - 0.016 * w_arm + 0.005 * micro_a,
        1.102 + 0.018 * br_arm + 0.012 * w_arm + 0.003 * micro_b,
    )
    rifle_dir = safe_norm(v3(
        0.072 - 0.042 * w_arm + 0.008 * micro_b,
        0.398 - 0.022 * w_arm + 0.012 * br_arm,
        0.914 + 0.012 * w_arm,
    ))
    rifle_up = UP.copy()

    # Tactical CQB elbow poles rotated cleanly into the +73 deg cover frame:
    #   Right elbow tucked down-back beside ribs (clear of -Y pillar wall)
    #   Left elbow dropped cleanly beneath the forend & outside left ribs (zero pinch/clip)
    r_elbow_pole = safe_norm(v3(-0.48 + 0.04 * w_arm, -0.18 - 0.04 * w_arm, -0.86))
    l_elbow_pole = safe_norm(v3(0.16 + 0.02 * w_arm, 0.22 - 0.02 * w_arm, -0.96))

    # Clavicle bracing follows ribcage breath & corner-read tension
    shrug = 0.22 + 0.055 * br_arm + 0.035 * w_arm

    return make_pose(
        hips_pos=v3(hips_x, hips_y, hips_z),
        hips_rot=(hips_pitch, hips_yaw, hips_roll),
        spine_rot=(spine_pitch, spine_yaw, spine_roll),
        head_rot=(head_pitch, head_yaw, head_roll),
        head_world_lock=True,
        l_foot=l_foot,
        l_foot_yaw=l_foot_yaw,
        l_foot_pitch=l_foot_pitch,
        l_knee_pole=l_knee_pole,
        r_foot=r_foot,
        r_foot_yaw=r_foot_yaw,
        r_foot_pitch=r_foot_pitch,
        r_knee_pole=r_knee_pole,
        toe_flat=True,
        arm_mode="rifle_2h",
        rifle_pos=rifle_pos,
        rifle_dir=rifle_dir,
        rifle_up=rifle_up,
        rifle_fore_dist=0.27,
        r_elbow_pole=r_elbow_pole,
        l_elbow_pole=l_elbow_pole,
        shrug=shrug,
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    for fr in range(TOTAL_FRAMES + 1):
        phase = fr / float(TOTAL_FRAMES)
        spec = _eval_pose(phase)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Guarantee bit-exact loop seam closure (0.0 deg)
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    _, footsteps = ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": footsteps,
    }
    return frames, meta
