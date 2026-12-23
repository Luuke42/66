"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_light_2 (jedi)
Artistic direction:
    Flowing two-handed reverse rising/horizontal left-to-right slash (gyaku-kesa).
    Seamless energy continuation from Light 1's low-left finish into a deep coiled
    pocket, hip-led kinetic chain with elastic spine counter-torque driving
    clavicles, arms, and wrists along a wide centrifugal arc, crisp martial
    deceleration (zanshin), and balanced recovery into Chudan ready guard.
"""

from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    MixamoCache,
    RigInfo,
    ground_clip_feet,
    jedi_ready_pose,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_attack_light_2"
VARIANT = "jedi"


# ---------------------------------------------------------------------------
# Monotone Cubic Hermite (Fritsch-Carlson PCHIP) Evaluator
# ---------------------------------------------------------------------------
# Produces C1-continuous velocity through every pass-through knot without
# artificial zero-velocity mid-slash stops or overshoot on planted feet.
def _pchip_slopes(ts: Sequence[float], ys: Sequence[float]) -> List[float]:
    n = len(ts)
    if n < 2:
        return [0.0] * n
    h = [ts[i + 1] - ts[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / h[i] for i in range(n - 1)]
    m = [0.0] * n

    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0

    # Gentle, bounded shape-preserving endpoint tangents:
    # - Start (t=0): natural non-zero entry flow (<= 1.15x secant) matching Light 1 continuation
    # - End (t=N): soft damped arrival (<= 0.55x secant) into balanced ready guard
    if n == 2:
        m[0] = d[0]
        m[1] = d[0]
    else:
        m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / (h[0] + h[1])
        if m0 * d[0] <= 0.0:
            m0 = 0.0
        elif abs(m0) > 1.15 * abs(d[0]):
            m0 = 1.15 * d[0]
        m[0] = m0

        mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / (h[-1] + h[-2])
        if mn * d[-1] <= 0.0:
            mn = 0.0
        elif abs(mn) > 0.55 * abs(d[-1]):
            mn = 0.55 * d[-1]
        m[-1] = mn

    return m


def _eval_pchip_scalar(
    ts: Sequence[float], ys: Sequence[float], slopes: Sequence[float], t: float
) -> float:
    if t <= ts[0]:
        return ys[0]
    if t >= ts[-1]:
        return ys[-1]
    idx = 0
    while idx < len(ts) - 2 and t > ts[idx + 1]:
        idx += 1
    h = ts[idx + 1] - ts[idx]
    u = (t - ts[idx]) / h
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    return (
        h00 * ys[idx]
        + h10 * h * slopes[idx]
        + h01 * ys[idx + 1]
        + h11 * h * slopes[idx + 1]
    )


class _TrackScalar:
    def __init__(self, knots: Sequence[Tuple[float, float]]):
        self.ts = [float(k[0]) for k in knots]
        self.ys = [float(k[1]) for k in knots]
        self.ms = _pchip_slopes(self.ts, self.ys)

    def at(self, t: float) -> float:
        return _eval_pchip_scalar(self.ts, self.ys, self.ms, t)


class _TrackVec3:
    def __init__(
        self,
        knots: Sequence[Tuple[float, Tuple[float, float, float]]],
        normalize: bool = False,
    ):
        self.normalize = normalize
        self.x = _TrackScalar([(k[0], k[1][0]) for k in knots])
        self.y = _TrackScalar([(k[0], k[1][1]) for k in knots])
        self.z = _TrackScalar([(k[0], k[1][2]) for k in knots])

    def at(self, t: float) -> Vector:
        v = v3(self.x.at(t), self.y.at(t), self.z.at(t))
        return safe_norm(v) if self.normalize else v

    def at_tuple(self, t: float) -> Tuple[float, float, float]:
        return (self.x.at(t), self.y.at(t), self.z.at(t))


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS Jedi Light Attack 2 (50f / 0.8333s) with hip-led kinetic chain."""
    ready = jedi_ready_pose()
    total_frames = 50  # 0.8333s @ 60 FPS (matches jedi_controller.gd & anim_metadata.json)

    # ------------------------------------------------------------------
    # 1. Grounded Martial Footwork Tracks (Zero Sliding, Clean Robe Clearance)
    # ------------------------------------------------------------------
    # Left foot anchors firmly as a martial pivot around y=-0.16..-0.13 so it
    # starts ahead of the hips during the left-lead coil (hips.y=+0.02) and
    # trails cleanly behind the hips during the right-lead follow-through
    # (hips.y=-0.20), giving crisp diagonal balance and clean outer-robe drape.
    # Right foot performs two genuine lifted steps: forward-right strike plant
    # at f16-17 (0.27-0.28s) and balanced recovery draw-back at f46-47 (0.77s).
    # foot_pitch stays <= 3 deg while crossing z = FOOT_SOLE_Z + 0.025m so
    # ToeBase transitions smoothly between flat-ground and airborne states.
    l_foot_pos = _TrackVec3([
        (0,  (0.195, -0.17, FOOT_SOLE_Z)),
        (7,  (0.195, -0.16, FOOT_SOLE_Z)),
        (15, (0.195, -0.15, FOOT_SOLE_Z)),
        (22, (0.195, -0.13, FOOT_SOLE_Z)),
        (31, (0.195, -0.13, FOOT_SOLE_Z)),
        (41, (0.188, -0.18, FOOT_SOLE_Z)),
        (50, (ready["l_foot"].x, ready["l_foot"].y, FOOT_SOLE_Z)),
    ])
    l_foot_yaw = _TrackScalar([
        (0,  16.0),
        (7,  22.0),
        (12, 16.0),
        (17,  2.0),
        (22, -8.0),
        (28, -7.5),
        (35, -1.0),
        (43,  8.0),
        (50, ready["l_foot_yaw"]),
    ])
    l_foot_pitch = _TrackScalar([
        (0,   0.0),
        (12,  0.0),
        (17, 12.0),
        (22, 22.0),
        (28, 18.0),
        (35,  9.0),
        (42,  2.0),
        (46,  0.4),
        (50,  0.0),
    ])

    r_foot_pos = _TrackVec3([
        (0,  (-0.21,  0.22, FOOT_SOLE_Z)),
        (5,  (-0.21,  0.22, FOOT_SOLE_Z)),
        (8,  (-0.22,  0.17, FOOT_SOLE_Z + 0.020)),
        (12, (-0.25, -0.09, FOOT_SOLE_Z + 0.068)),
        (15, (-0.26, -0.32, FOOT_SOLE_Z + 0.020)),
        (16, (-0.26, -0.37, FOOT_SOLE_Z)),
        (22, (-0.26, -0.38, FOOT_SOLE_Z)),
        (32, (-0.26, -0.38, FOOT_SOLE_Z)),
        (36, (-0.25, -0.25, FOOT_SOLE_Z + 0.020)),
        (41, (-0.23, -0.01, FOOT_SOLE_Z + 0.062)),
        (45, (-0.21,  0.16, FOOT_SOLE_Z + 0.018)),
        (46, (-0.20,  0.20, FOOT_SOLE_Z)),
        (50, (ready["r_foot"].x, ready["r_foot"].y, FOOT_SOLE_Z)),
    ])
    r_foot_yaw = _TrackScalar([
        (0,  -20.0),
        (7,  -24.0),
        (16, -26.0),
        (22, -26.0),
        (32, -26.0),
        (42, -27.0),
        (50, ready["r_foot_yaw"]),
    ])
    r_foot_pitch = _TrackScalar([
        (0,  10.0),
        (4,   4.0),
        (8,   3.0),   # Low pitch across liftoff threshold -> zero ToeBase snap
        (12, 14.0),   # Natural mid-step toe clear
        (15,  3.0),   # Leveling cleanly before strike plant
        (16,  0.0),
        (32,  0.0),
        (36,  3.0),   # Low pitch across recovery liftoff threshold
        (41, 13.0),   # Natural recovery step swing
        (45,  2.5),   # Clean landing heel-ball settle
        (46,  0.5),
        (50,  0.0),
    ])

    # ------------------------------------------------------------------
    # 2. Hip-Led Kinetic Chain & Elastic Spine Counter-Torque Tracks
    # ------------------------------------------------------------------
    # Hips compress slightly into the low-left pocket (f07), then fire right
    # FIRST (f07->f11) while the upper spine lags behind (+30 deg relative
    # elastic counter-torque at f10). Torso whips past through centerline
    # (f13->f18), driving clavicles, arms, and wrists into a sweeping rising cut.
    hips_pos = _TrackVec3([
        (0,  ( 0.030,  0.000, 0.890)),
        (7,  ( 0.055,  0.025, 0.870)),  # Athletic coil height -> clean robe drape over left thigh
        (11, ( 0.022, -0.050, 0.878)),  # Driving forward-right off rear leg
        (14, (-0.015, -0.130, 0.892)),
        (18, (-0.045, -0.185, 0.906)),  # Rising leg drive powering upward cut
        (22, (-0.058, -0.205, 0.916)),  # Full right-lead follow-through
        (28, (-0.052, -0.188, 0.910)),  # Crisp kinetic recoil settle (Zanshin)
        (35, (-0.036, -0.130, 0.922)),
        (42, (-0.014, -0.048, 0.932)),
        (50, (ready["hips_pos"].x, ready["hips_pos"].y, ready["hips_pos"].z)),
    ])
    hips_rot = _TrackVec3([
        (0,  (10.5,  28.0,  2.0)),
        (7,  (11.5,  42.0,  2.8)),
        (10, (10.5,  22.0,  1.2)),  # Hips fire right ahead of chest!
        (14, ( 8.5,  -8.0, -1.6)),
        (18, ( 6.5, -28.0, -2.8)),
        (22, ( 4.5, -37.0, -3.2)),  # Peak follow-through torque
        (28, ( 5.2, -32.5, -2.4)),  # Controlled Zanshin absorption
        (35, ( 5.6, -25.0, -1.5)),
        (42, ( 4.8, -18.0, -0.6)),
        (50, ready["hips_rot"]),
    ])
    spine_rot = _TrackVec3([
        (0,  (10.5,  18.0,  2.0)),
        (7,  (11.5,  25.0,  2.8)),
        (10, (11.0,  30.0,  3.5)),  # Peak elastic X-factor counter-torque lag!
        (14, ( 8.5,   8.0,  0.6)),  # Unwinding violently behind hips
        (18, ( 4.8, -16.0, -2.4)),  # Whipping past centerline at apex
        (22, ( 2.2, -25.0, -3.2)),  # Full open high-right follow-through
        (28, ( 3.4, -20.5, -2.4)),  # Distinct poised Zanshin settle
        (35, ( 5.2, -11.5, -1.4)),
        (42, ( 7.0,  -1.0, -0.5)),
        (50, ready["spine_rot"]),
    ])

    # Level world-locked gaze on opponent (-Y) with subtle exertion pitch & poise
    head_rot = _TrackVec3([
        (0,  (2.0,  1.0,  0.0)),
        (7,  (3.2,  2.5,  0.4)),
        (14, (2.0,  0.5,  0.0)),
        (18, (0.8, -0.8, -0.4)),
        (22, (0.4, -1.6, -0.4)),
        (28, (0.9, -1.2, -0.2)),
        (36, (1.3, -0.7,  0.0)),
        (42, (1.7, -0.3,  0.0)),
        (50, ready["head_rot"]),
    ])

    # ------------------------------------------------------------------
    # 3. Two-Handed Lightsaber Arc, Palm Frame & Clavicle/Elbow Tracks
    # ------------------------------------------------------------------
    # Wide centrifugal rising-diagonal arc projecting clearly outside torso &
    # robe sleeves while staying strictly within 2-hand arm reach (<92% max)
    # so LeftHand & RightHand remain locked at exact 0.135m grip separation.
    hilt_pos = _TrackVec3([
        (0,  ( 0.30, -0.33, 0.93)),
        (7,  ( 0.32, -0.26, 0.91)),  # Deep coiled backhand pocket outside left hip
        (11, ( 0.22, -0.45, 1.00)),  # Hip-driven launch with smooth wrist lag
        (14, ( 0.06, -0.56, 1.13)),  # Blazing rising sweep across center-front!
        (18, (-0.20, -0.59, 1.31)),  # Peak slash apex (0.30s) — full centrifugal reach
        (22, (-0.38, -0.48, 1.44)),  # Commanding two-handed high-right finish
        (28, (-0.33, -0.44, 1.39)),  # Distinct poised Zanshin settle
        (35, (-0.25, -0.43, 1.30)),  # Deliberate sweeping draw-back
        (42, (-0.15, -0.41, 1.20)),  # Centerline guard alignment
        (50, (ready["hilt_pos"].x, ready["hilt_pos"].y, ready["hilt_pos"].z)),
    ])

    # Bold, unmistakable silhouette trajectory:
    # Low-left finish -> wide left-low coil -> blazing center-front rising cut ->
    # heroic high-right extension -> crisp zanshin -> graceful arc into Chudan.
    blade_dir = _TrackVec3([
        (0,  ( 0.66, -0.58, -0.48)),
        (7,  ( 0.78, -0.02, -0.62)),  # Wide coiled left-low silhouette with clean wrist clearance
        (11, ( 0.48, -0.80, -0.36)),  # Smooth hip-driven whip acceleration (balanced angular rate)
        (14, ( 0.04, -0.98,  0.19)),  # Sweeping horizontally-rising across center-front!
        (18, (-0.48, -0.78,  0.40)),  # Peak apex (0.30s) cleaving center-right
        (22, (-0.72, -0.48,  0.50)),  # Heroic full-extension rising finish
        (24, (-0.73, -0.46,  0.50)),  # Crisp damped arrest at hit-window end
        (28, (-0.61, -0.60,  0.52)),  # Poised Zanshin draw-in (distinct from f21!)
        (35, (-0.34, -0.80,  0.49)),  # Active sweeping guard recovery
        (42, ( 0.08, -0.86,  0.50)),  # Aligning across centerline into Chudan
        (50, (ready["blade_dir"].x, ready["blade_dir"].y, ready["blade_dir"].z)),
    ], normalize=True)

    # Singularity-free continuous right-palm reference in the -Z hemisphere ->
    # zero wrist flipping, authentic kenjutsu gyaku-kesa tenouchi lever grip.
    palm_hint = _TrackVec3([
        (0,  (-0.18,  0.26, -0.95)),
        (7,  (-0.14,  0.14, -0.98)),
        (11, ( 0.02, -0.04, -1.00)),
        (14, ( 0.16, -0.14, -0.98)),
        (18, ( 0.34, -0.32, -0.88)),
        (22, ( 0.46, -0.42, -0.78)),
        (28, ( 0.50, -0.28, -0.82)),
        (35, ( 0.56, -0.06, -0.83)),
        (42, ( 0.62,  0.18, -0.76)),
        (50, (ready["hilt_palm_hint"].x, ready["hilt_palm_hint"].y, ready["hilt_palm_hint"].z)),
    ], normalize=True)

    r_elbow_pole = _TrackVec3([
        (0,  (-0.56, -0.22, -0.80)),
        (7,  (-0.62, -0.16, -0.77)),
        (12, (-0.78,  0.18, -0.60)),
        (18, (-0.84,  0.39, -0.38)),
        (22, (-0.84,  0.40, -0.37)),
        (28, (-0.82,  0.44, -0.37)),
        (35, (-0.80,  0.47, -0.37)),
        (42, (-0.77,  0.52, -0.37)),
        (50, (ready["r_elbow_pole"].x, ready["r_elbow_pole"].y, ready["r_elbow_pole"].z)),
    ], normalize=True)

    l_elbow_pole = _TrackVec3([
        (0,  ( 0.85,  0.38, -0.36)),
        (7,  ( 0.86,  0.42, -0.29)),
        (12, ( 0.82,  0.38, -0.42)),
        (16, ( 0.72,  0.14, -0.68)),
        (22, ( 0.50, -0.40, -0.77)),  # Clears chest & sleeves cleanly in high-right finish
        (28, ( 0.54, -0.28, -0.79)),
        (35, ( 0.62,  0.00, -0.78)),
        (42, ( 0.70,  0.32, -0.64)),
        (50, (ready["l_elbow_pole"].x, ready["l_elbow_pole"].y, ready["l_elbow_pole"].z)),
    ], normalize=True)

    shrug = _TrackScalar([
        (0,  0.25),
        (7,  0.27),
        (12, 0.31),
        (18, 0.36),
        (22, 0.37),
        (28, 0.32),
        (35, 0.28),
        (42, 0.26),
        (50, ready["shrug"]),
    ])

    # ------------------------------------------------------------------
    # 4. Evaluate 60 FPS Timeline (Zero Frozen Duplicate Frames)
    # ------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr = None
    for fr in range(total_frames + 1):
        t = float(fr)
        spec = make_pose(
            hips_pos=hips_pos.at(t),
            hips_rot=hips_rot.at_tuple(t),
            spine_rot=spine_rot.at_tuple(t),
            head_rot=head_rot.at_tuple(t),
            head_world_lock=True,
            l_foot=l_foot_pos.at(t),
            l_foot_yaw=l_foot_yaw.at(t),
            l_foot_pitch=l_foot_pitch.at(t),
            r_foot=r_foot_pos.at(t),
            r_foot_yaw=r_foot_yaw.at(t),
            r_foot_pitch=r_foot_pitch.at(t),
            arm_mode="saber_2h",
            hilt_pos=hilt_pos.at(t),
            blade_dir=blade_dir.at(t),
            hilt_palm_hint=palm_hint.at(t),
            hilt_grip_sep=ready["hilt_grip_sep"],
            r_elbow_pole=r_elbow_pole.at(t),
            l_elbow_pole=l_elbow_pole.at(t),
            shrug=shrug.at(t),
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    _, detected_footsteps = ground_clip_feet(rig, frames, mode="min_floor")

    _meta = {
        "loop": False,
        "hit_window": [0.22, 0.38],
        "apex_sec": 0.30,
        "footsteps": detected_footsteps if detected_footsteps else [0.25, 0.75],
    }
    return frames, _meta
