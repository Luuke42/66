"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_low_idle_l (trooper)
AAA Tom Clancy's The Division / Star Wars Battlefront II tactical 501st Clone
Trooper low-cover idle facing the LEFT cover edge (+X, cover plane at -Y).
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_low_idle_l"
VARIANT = "trooper"

# 96 frames @ 60 FPS = 1.60s (+6.7% vs 90f baseline, well within +/-15% budget).
TOTAL_FRAMES = 96


def _periodic_pchip_tangents(knots: Sequence[float], values: Sequence[float]) -> List[float]:
    """Compute C1 periodic Fritsch-Carlson monotone-preserving cubic slopes.

    Expects knots[0] == 0.0, knots[-1] == 1.0, strictly increasing knots,
    and values[-1] == values[0] for seamless periodic closure across u=0/1.
    """
    n = len(knots) - 1
    h = [knots[i + 1] - knots[i] for i in range(n)]
    d = [(values[i + 1] - values[i]) / h[i] for i in range(n)]

    slopes = [0.0] * (n + 1)
    for i in range(n):
        im1 = (i - 1) % n
        d0, d1 = d[im1], d[i]
        if d0 * d1 <= 0.0:
            slopes[i] = 0.0
        else:
            h0, h1 = h[im1], h[i]
            w1 = 2.0 * h1 + h0
            w2 = h1 + 2.0 * h0
            slopes[i] = (w1 + w2) / (w1 / d0 + w2 / d1)
    slopes[n] = slopes[0]
    return slopes


def _eval_periodic_pchip(
    knots: Sequence[float],
    values: Sequence[float],
    slopes: Sequence[float],
    u: float,
) -> float:
    """Evaluate a C1 periodic Fritsch-Carlson Hermite spline at normalized phase u in [0, 1]."""
    u = u % 1.0
    n = len(knots) - 1
    seg = n - 1
    for i in range(n):
        if u < knots[i + 1]:
            seg = i
            break
    u0, u1 = knots[seg], knots[seg + 1]
    h = u1 - u0
    t = (u - u0) / h
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return (
        h00 * values[seg]
        + h10 * h * slopes[seg]
        + h01 * values[seg + 1]
        + h11 * h * slopes[seg + 1]
    )


class _PeriodicCurve:
    """Reusable C1 periodic Fritsch-Carlson scalar channel."""

    def __init__(self, knots: Sequence[float], values: Sequence[float]) -> None:
        self.knots = list(knots)
        self.values = list(values)
        self.slopes = _periodic_pchip_tangents(self.knots, self.values)

    def __call__(self, u: float) -> float:
        return _eval_periodic_pchip(self.knots, self.values, self.slopes, u)


def _build_pose_at_phase(
    u: float,
    curves: Dict[str, _PeriodicCurve],
) -> dict:
    """Construct the declarative cover-low-left pose at normalized loop phase u in [0, 1].

    Coordinate convention (Order66Rig canonical armature space):
      - Forward (-Y): low cover wall plane (surface offset ~0.42m ahead)
      - Left (+X):    left cover edge (trooper faces +X along cover line)
      - Right (-X):   rear along cover line
      - Up (+Z):      vertical

    Biomechanics:
      - Deeply compressed Division-style low-cover crouch (hips_z ~0.56-0.59m,
        helmet top ~1.22-1.26m cleanly protected below low cover rim).
      - Left lead foot (+X, +Y side) planted flat; right rear drive foot (-X, -Y side)
        coiled on the ball of the foot with explicit upward-cleared knee poles.
      - Right shoulder & flank braced tightly toward the -Y cover plane with hip-led
        kinetic chain, progressive vertebral counter-torque, and clavicle bracing.
      - DC-15S carbine tucked high-safe across the chest, clear of plastoid chestplate,
        pauldrons, helmet visor, thighs, and cover wall, with crisp 2-handed grip.
      - Combat-alert breath cycle, subtle weight transfer, and a crisp tactical visor
        glance toward the forward-left cover edge followed by a left-flank clear.
    """
    tau = 2.0 * math.pi * u

    # Primary C1 periodic narrative channels
    breath = curves["breath"](u)          # [-1, +1] deep controlled combat breath
    glance = curves["glance"](u)          # [0, +1] alert visor check toward cover edge
    flank_scan = curves["flank_scan"](u)  # follow-through check down left cover lane
    weight = curves["weight"](u)          # [-1, +1] hip-led armored weight shift

    # Phase-lagged secondary harmonics (C-infinity periodic -> zero frozen frames)
    breath_lag = math.sin(tau - 0.45)
    micro_settle = 0.60 * math.sin(tau + 0.30) + 0.40 * math.cos(2.0 * tau - 0.55)
    rifle_lag = math.sin(tau - 0.70)

    # 1. Hips: deeply compressed crouch (~0.562-0.588m) with hip-led load & cover brace
    hips_x = -0.014 + 0.018 * weight + 0.006 * glance + 0.002 * math.sin(tau + 0.25)
    hips_y = 0.056 - 0.014 * glance + 0.005 * breath_lag
    hips_z = 0.574 + 0.012 * breath - 0.015 * glance + 0.002 * micro_settle

    hips_pitch = 19.8 - 1.5 * breath + 2.4 * glance + 0.4 * breath_lag
    hips_yaw = 63.0 - 4.0 * glance + 1.8 * weight + 0.45 * math.sin(tau)
    hips_roll = -6.8 - 1.8 * glance - 0.6 * breath

    # 2. Spine: progressive vertebral counter-torque, chest expansion & cover-shoulder tuck
    spine_pitch = 20.6 - 3.6 * breath - 2.6 * glance + 0.55 * breath_lag
    spine_yaw = 11.2 - 8.2 * glance + 3.0 * flank_scan + 0.55 * micro_settle
    spine_roll = -5.4 - 2.2 * glance + 0.8 * breath

    # 3. Head: level horizon-locked helmet tracking with crisp tactical edge glance
    # Watches left cover lane (~+70 deg), snaps briskly to ~+35 deg to scan over/past
    # the forward-left cover rim, checks left flank (~+76 deg), and settles smoothly.
    head_pitch = 9.2 - 8.6 * glance - 1.0 * breath + 0.6 * flank_scan + 0.25 * math.sin(tau - 0.3)
    head_yaw = 70.0 - 34.5 * glance + 6.5 * flank_scan + 0.65 * math.sin(tau + 0.4)
    head_roll = -1.6 - 4.4 * glance + 1.4 * flank_scan + 0.35 * breath

    # 4. Planted Feet (strictly locked to floor at Z=FOOT_SOLE_Z, zero skating)
    # Left lead foot forward (+X, +Y); right rear drive foot coiled back (-X, -Y near cover).
    l_foot = v3(0.325, 0.095, FOOT_SOLE_Z)
    r_foot = v3(-0.225, -0.095, FOOT_SOLE_Z)
    l_foot_yaw = 58.0
    r_foot_yaw = 68.0
    l_foot_pitch = 0.0
    r_foot_pitch = 30.5 + 3.8 * glance - 1.8 * weight + 0.5 * breath

    # Explicit tactical knee poles in trooper's +65 deg cover-facing frame
    l_knee_pole = safe_norm(v3(0.84, 0.35, 0.26 + 0.025 * breath))
    r_knee_pole = safe_norm(v3(0.82, -0.47, 0.14 + 0.035 * glance))

    # 5. DC-15S Two-Handed High-Safe Chest Tuck
    # Tight chest-pocket tuck keeps the carbine safely inside the trooper's cover
    # silhouette while preserving clean daylight between chestplate, vambraces,
    # left elbow armor, helmet chin vocoder, thighs, and cover wall.
    rifle_pos = v3(
        0.338 + 0.014 * weight + 0.014 * glance + 0.003 * rifle_lag,
        -0.136 - 0.016 * glance + 0.005 * breath_lag,
        0.784 + 0.021 * breath + 0.020 * glance + 0.004 * rifle_lag,
    )
    rifle_dir = safe_norm(v3(
        0.445 + 0.072 * glance - 0.020 * flank_scan + 0.007 * rifle_lag,
        0.675 - 0.088 * glance + 0.014 * breath_lag,
        0.575 + 0.050 * glance + 0.022 * breath + 0.007 * micro_settle,
    ))
    rifle_up = safe_norm(v3(0.14, -0.07, 0.987))

    # Elbow poles rotated into trooper's +72 deg facing frame:
    # Right elbow aligned cleanly behind the pistol grip/flank (eliminating wrist kink
    # and chestplate vambrace graze); left elbow tucked down-outward with open flexion.
    r_elbow_pole = safe_norm(v3(-0.48, -0.56 - 0.04 * glance, -0.67 + 0.03 * breath))
    l_elbow_pole = safe_norm(v3(-0.08 + 0.06 * glance, 0.64, -0.76 + 0.03 * breath))

    # Clavicle bracing rises on inhale and tenses during threat-edge check
    shrug = 0.22 + 0.045 * breath + 0.045 * glance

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
    """Build 60 FPS AAA looping low-cover left idle for 501st Clone Trooper."""
    curves = {
        # Combat-adrenaline breath: deliberate inhale -> poised brace -> controlled exhale
        "breath": _PeriodicCurve(
            knots=(0.00, 0.24, 0.48, 0.74, 1.00),
            values=(0.00, 0.94, 0.30, -0.88, 0.00),
        ),
        # Crisp tactical visor check toward cover edge peaking around 42%-55%
        "glance": _PeriodicCurve(
            knots=(0.00, 0.22, 0.42, 0.55, 0.75, 1.00),
            values=(0.00, 0.05, 0.98, 0.86, 0.04, 0.00),
        ),
        # Follow-through flank sweep past left cover lane after clearing cover edge
        "flank_scan": _PeriodicCurve(
            knots=(0.00, 0.20, 0.45, 0.76, 0.89, 1.00),
            values=(0.00, 0.35, -0.15, 0.90, 0.32, 0.00),
        ),
        # Hip-led armored weight shift between lead left foot and coiled right drive foot
        "weight": _PeriodicCurve(
            knots=(0.00, 0.27, 0.50, 0.78, 1.00),
            values=(0.00, 0.82, -0.70, 0.38, 0.00),
        ),
    }

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None
    for fr in range(TOTAL_FRAMES + 1):
        u = fr / float(TOTAL_FRAMES)
        spec = _build_pose_at_phase(u, curves)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Enforce exact periodic closure on final frame
    frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    simulate_robe_bones(rig, frames, loop=True, enable_robe=False)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": True,
        "hit_window": None,
        "apex_sec": None,
        "footsteps": [],
    }
    return frames, meta
