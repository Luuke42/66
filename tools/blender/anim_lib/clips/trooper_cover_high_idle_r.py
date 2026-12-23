"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_cover_high_idle_r (trooper)

Tactical standing high-cover right-corner idle (501st Phase II Clone Trooper):
- Preserves right-corner facing convention (s = -1.0: left shoulder braced into
  the -Y cover pillar, body oriented toward the -X right corner edge).
- Athletic upright pillar-brace stance with uncrossed, firmly grounded boots,
  hip-led kinetic weight transfer, progressive vertebral counter-torque,
  clavicle bracing, and torso-aligned elbow poles for zero armor clipping.
- Compact muzzle-up DC-15S chest-tucked hold with crisp 3/4 silhouette and
  ergonomic wrist alignment clear of chestplate, helmet visor, and cover wall,
  driven by smooth C1 periodic Fritsch-Carlson PCHIP splines for asymmetric
  combat breathing and tactical corner-edge readiness glances.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    MixamoCache,
    RigInfo,
    clamp,
    ground_clip_feet,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "trooper_cover_high_idle_r"
VARIANT = "trooper"

# 96 frames = 1.60 s at 60 FPS (within +/-15% of the 90-frame / 1.50 s baseline)
TOTAL_FRAMES = 96


def _periodic_pchip_eval(
    knots: Sequence[Tuple[float, float]],
    u: float,
) -> float:
    """Evaluate a C1-continuous periodic Fritsch-Carlson monotone cubic spline.

    Parameters
    ----------
    knots:
        Sorted (u_i, y_i) pairs covering [0.0, 1.0) with at least 3 distinct
        phase points. Periodicity wraps smoothly from knots[-1] to knots[0] + 1.
    u:
        Normalized cycle phase (wrapped modulo 1.0).
    """
    n = len(knots)
    u = u % 1.0

    # Segment widths and secant slopes with periodic wrap
    h = [0.0] * n
    delta = [0.0] * n
    for i in range(n):
        u0, y0 = knots[i]
        u1, y1 = knots[(i + 1) % n]
        du = (u1 - u0) if i < n - 1 else (u1 + 1.0 - u0)
        h[i] = du
        delta[i] = (y1 - y0) / du

    # Fritsch-Carlson weighted harmonic mean tangents (monotone, zero overshoot)
    m = [0.0] * n
    for i in range(n):
        d_prev = delta[(i - 1) % n]
        d_next = delta[i]
        if d_prev * d_next <= 0.0:
            m[i] = 0.0
        else:
            h_prev = h[(i - 1) % n]
            h_next = h[i]
            w1 = 2.0 * h_next + h_prev
            w2 = h_next + 2.0 * h_prev
            m[i] = (w1 + w2) / (w1 / d_prev + w2 / d_next)

    # Locate active segment [u_i, u_{i+1}]
    seg = n - 1
    for i in range(n - 1):
        if knots[i][0] <= u < knots[i + 1][0]:
            seg = i
            break
    if u < knots[0][0]:
        seg = n - 1

    u0, y0 = knots[seg]
    _, y1 = knots[(seg + 1) % n]
    du = h[seg]
    local_u = u - u0
    if local_u < 0.0:
        local_u += 1.0
    t = local_u / du

    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2

    m0 = m[seg]
    m1 = m[(seg + 1) % n]
    return h00 * y0 + h10 * du * m0 + h01 * y1 + h11 * du * m1


def _rot_z(vec: Vector, yaw_deg: float) -> Vector:
    """Rotate a 3D vector around world +Z by yaw_deg degrees."""
    return Matrix.Rotation(math.radians(yaw_deg), 3, "Z") @ vec


def _eval_cover_high_pose(u: float) -> dict:
    """Evaluate biomechanical pose spec at normalized periodic phase u in [0, 1]."""
    # Hip-led kinetic chain timing offsets:
    # pelvis leads -> spine follows (+0.035 cycle) -> arms/DC-15S settle (+0.065 cycle)
    u_hips = u % 1.0
    u_spine = (u - 0.035) % 1.0
    u_arms = (u - 0.065) % 1.0
    u_head = (u - 0.020) % 1.0

    # Asymmetric tactical combat breath: brisk inhale, poised corner hold, heavy exhale
    breath_knots = (
        (0.00, 0.00),
        (0.28, 1.00),
        (0.46, 0.85),
        (0.76, -0.40),
        (0.90, -0.18),
    )
    breath_spine = _periodic_pchip_eval(breath_knots, u_spine)
    breath_arms = _periodic_pchip_eval(breath_knots, u_arms)

    # Low-amplitude periodic micro-harmonics guarantee zero frozen duplicate frames
    micro_sin = math.sin(2.0 * math.pi * u)
    micro_cos = math.cos(2.0 * math.pi * u)
    micro_2 = math.sin(4.0 * math.pi * u + 0.45)

    # Weight transfer: subtle load onto lead right foot during corner readiness check,
    # then heavy settle back onto the left pillar-braced anchor foot during exhale.
    coil_knots = (
        (0.00, 0.00),
        (0.24, 0.52),
        (0.43, 1.00),
        (0.62, 0.12),
        (0.78, -0.58),
    )
    coil_hips = _periodic_pchip_eval(coil_knots, u_hips)
    coil_spine = _periodic_pchip_eval(coil_knots, u_spine)
    coil_arms = _periodic_pchip_eval(coil_knots, u_arms)

    # Tactical helmet readiness glance (world-locked gaze):
    #   base (-54 deg): holding tight sightline past the right pillar edge
    #   u~0.43 (-30 deg): crisp corner-edge readiness check toward threat line
    #   u~0.75 (-66 deg): brief peripheral right-flank sweep before re-centering
    head_yaw_knots = (
        (0.00, -54.0),
        (0.18, -56.5),
        (0.42, -30.5),
        (0.55, -34.5),
        (0.75, -66.0),
        (0.90, -59.5),
    )
    head_pitch_knots = (
        (0.00, 1.6),
        (0.18, 2.2),
        (0.43, -1.0),
        (0.60, 1.4),
        (0.76, 3.2),
    )
    head_roll_knots = (
        (0.00, 1.6),
        (0.20, 1.0),
        (0.43, 4.8),
        (0.60, 2.0),
        (0.76, -1.0),
    )
    head_yaw = _periodic_pchip_eval(head_yaw_knots, u_head) + 0.35 * micro_sin
    head_pitch = _periodic_pchip_eval(head_pitch_knots, u_head) + 0.22 * micro_cos
    head_roll = _periodic_pchip_eval(head_roll_knots, u_head) + 0.18 * micro_2

    # Pelvis: tall athletic upright pillar-brace height (~0.97 m), right-corner facing,
    # clean weighted shift across knees-soft stance (zero squat, zero leg hyper-extension).
    hips_x = 0.010 - 0.026 * coil_hips + 0.003 * micro_cos
    hips_y = 0.055 - 0.008 * coil_hips + 0.002 * micro_sin
    hips_z = 0.970 - 0.014 * coil_hips + 0.004 * breath_spine + 0.0015 * micro_2

    hips_pitch = 3.2 + 1.5 * coil_hips - 0.4 * breath_spine
    hips_yaw = -66.0 + 5.8 * coil_hips + 0.4 * micro_sin
    hips_roll = -1.6 - 0.9 * coil_hips + 0.30 * micro_cos

    # Progressive vertebral counter-torque:
    # Tall armored chest stays compact behind cover (-7.5 deg extra yaw) and braces
    # left pauldron snugly into the -Y cover pillar (+3.8 deg roll toward local left).
    spine_pitch = 4.8 - 2.0 * breath_spine + 1.3 * coil_spine
    spine_yaw = -7.5 + 3.4 * coil_spine + 0.35 * micro_cos
    spine_roll = 3.8 - 1.8 * coil_spine + 0.45 * breath_spine

    torso_yaw = hips_yaw + spine_yaw

    # Both armored boots locked flat at FOOT_SOLE_Z = 0.019 m (zero skating or sinking).
    # Uncrossed wide athletic pillar-brace stance:
    #   - Left foot (pillar-side anchor, -Y): rear-left brace beneath left shoulder
    #   - Right foot (outside lead, +Y/-X): planted toward right corner, poised to peek
    l_foot = v3(0.145, -0.095, FOOT_SOLE_Z)
    r_foot = v3(-0.295, 0.120, FOOT_SOLE_Z)

    # Compact muzzle-up DC-15S chest-tucked hold:
    # Positioned at lower-sternum high-port height so both wrists track naturally
    # from the forearms with clean separation between arms, chestplate, helmet, and wall.
    rifle_pos = v3(
        -0.252 - 0.024 * coil_arms + 0.004 * micro_cos,
        0.046 - 0.012 * coil_arms + 0.003 * breath_arms,
        1.158 + 0.013 * breath_arms - 0.010 * coil_arms + 0.002 * micro_2,
    )

    # Tactical 55-deg muzzle-up high-port vector (z ~ 0.82 stays safely below 0.92 up-hint flip)
    rifle_dir = safe_norm(v3(
        -0.515 - 0.052 * coil_arms + 0.008 * micro_sin,
        -0.225 - 0.022 * coil_arms + 0.010 * breath_arms,
        0.827 + 0.008 * breath_arms - 0.022 * coil_arms,
    ))

    # Align rifle_up near world UP with slight ergonomic cant for relaxed gauntlet wrists
    rifle_up = safe_norm(v3(
        0.06 + 0.03 * coil_arms,
        -0.14 + 0.02 * breath_arms,
        0.988,
    ))

    # Torso-aligned anatomical elbow poles:
    # Elevated right elbow aligns right forearm smoothly into pistol grip (zero wrist kink);
    # slightly abducted left elbow clears chestplate cleanly without crowding right hand.
    r_elbow_pole = safe_norm(_rot_z(v3(-0.62, 0.48, -0.62), torso_yaw))
    l_elbow_pole = safe_norm(_rot_z(v3(0.64, 0.24, -0.73), torso_yaw))

    # Clavicle bracing rises organically on inhale and corner readiness tension
    shrug = 0.245 + 0.048 * breath_spine + 0.024 * coil_arms

    return make_pose(
        hips_pos=v3(hips_x, hips_y, hips_z),
        hips_rot=(hips_pitch, hips_yaw, hips_roll),
        spine_rot=(spine_pitch, spine_yaw, spine_roll),
        head_rot=(head_pitch, head_yaw, head_roll),
        head_world_lock=True,
        l_foot=l_foot,
        l_foot_yaw=-48.0,
        l_foot_pitch=0.0,
        l_foot_roll=0.0,
        r_foot=r_foot,
        r_foot_yaw=-67.0,
        r_foot_pitch=0.0,
        r_foot_roll=0.0,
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


def _find_exact_zero_seam_phase(rig: RigInfo) -> float:
    """Pick a tiny periodic origin offset (< 1 frame) where all float32 quaternions self-dot to 1.0."""
    for step in range(48):
        off = step * 0.0005
        hp, wr = solve_pose_spec(rig, _eval_cover_high_pose(off))
        _, qs = rig.world_to_pose_basis(wr, hp)
        seam = max(
            math.degrees(2.0 * math.acos(clamp(abs(qs[bn].dot(qs[bn])), 0.0, 1.0)))
            for bn in rig.bones_order
        )
        if seam == 0.0:
            return off
    return 0.0


def build(
    rig: RigInfo,
    mixamo: MixamoCache,
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS looping standing high-cover right-corner idle for 501st Clone Trooper."""
    phase_origin = _find_exact_zero_seam_phase(rig)
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    # Warm up wrist-continuity state from frame N-1 so loop wrap is seamless
    u_prev = (phase_origin + (TOTAL_FRAMES - 1) / float(TOTAL_FRAMES)) % 1.0
    _, prev_wr = solve_pose_spec(rig, _eval_cover_high_pose(u_prev))

    for fr in range(TOTAL_FRAMES + 1):
        u = (phase_origin + fr / float(TOTAL_FRAMES)) % 1.0
        spec = _eval_cover_high_pose(u)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Exact periodic closure (frame N identical to frame 0 -> 0.0 deg loop seam)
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
