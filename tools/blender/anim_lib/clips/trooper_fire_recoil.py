"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_fire_recoil (trooper)
Punchy 501st Phase II Clone Trooper tactical DC-15S blaster recoil & sight
re-acquisition inspired by Star Wars Battlefront II and Tom Clancy's The Division:
  - Starts and ends cleanly in canonical trooper_aim_pose() (exact 0.00 deg match).
  - f00 -> f03 (0.00s -> 0.05s, APEX): Sharp 3-frame rearward shoulder-pocket
    impulse and crisp upward muzzle climb (~18 deg) with subtle off-axis cant.
  - f03 -> f06 (0.05s -> 0.10s): Viscoelastic clavicle/chest recoil absorption
    propagating progressively down Spine2 -> Spine1 -> Spine -> Hips into the
    grounded rear right anchor boot while keeping the buttstock locked inside
    the live shoulder pocket (bent athletic arms, zero helmet-chin clipping).
  - f06 -> f15 (0.10s -> 0.25s): Hip-led muscular sight drive-down with phase-
    staggered underdamped counter-dip (~f10.5-f11.8) and smooth C1 sight lock
    back into trooper_aim_pose(), with zero frozen duplicate frames.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    solve_arm_ik,
    solve_leg_ik,
    solve_pose_spec,
    trooper_aim_pose,
    v3,
)

CLIP_NAME = "trooper_fire_recoil"
VARIANT = "trooper"

# 15 frames @ 60 FPS = 0.2500 s (+7.1% vs 14f baseline, within 14-16f budget)
TOTAL_FRAMES = 15
# Canonical DC-15S two-handed carbine fore-grip spacing along the barrel axis
RIFLE_FORE_DIST = 0.270


class _PCHIP:
    """C1 Fritsch-Carlson monotone piecewise cubic Hermite spline."""

    def __init__(
        self,
        knots: Sequence[Tuple[float, float]],
        m_start: Optional[float] = None,
        m_end: Optional[float] = None,
    ) -> None:
        ordered = sorted((float(x), float(y)) for x, y in knots)
        self.xs: List[float] = [x for x, _ in ordered]
        self.ys: List[float] = [y for _, y in ordered]
        n = len(ordered)
        if n < 2:
            raise ValueError("PCHIP requires at least 2 knots")

        hs = [max(1e-6, self.xs[i + 1] - self.xs[i]) for i in range(n - 1)]
        ds = [(self.ys[i + 1] - self.ys[i]) / hs[i] for i in range(n - 1)]

        ms = [0.0] * n
        if n == 2:
            ms[0] = ds[0] if m_start is None else float(m_start)
            ms[1] = ds[0] if m_end is None else float(m_end)
        else:
            for i in range(1, n - 1):
                if ds[i - 1] * ds[i] <= 0.0:
                    ms[i] = 0.0
                else:
                    w1 = 2.0 * hs[i] + hs[i - 1]
                    w2 = hs[i] + 2.0 * hs[i - 1]
                    ms[i] = (w1 + w2) / (w1 / ds[i - 1] + w2 / ds[i])

            if m_start is not None:
                ms[0] = float(m_start)
            else:
                m0 = ((2.0 * hs[0] + hs[1]) * ds[0] - hs[0] * ds[1]) / (hs[0] + hs[1])
                if m0 * ds[0] <= 0.0:
                    m0 = 0.0
                elif ds[0] * ds[1] <= 0.0 and abs(m0) > abs(3.0 * ds[0]):
                    m0 = 3.0 * ds[0]
                ms[0] = m0

            if m_end is not None:
                ms[-1] = float(m_end)
            else:
                mn = ((2.0 * hs[-1] + hs[-2]) * ds[-1] - hs[-1] * ds[-2]) / (hs[-1] + hs[-2])
                if mn * ds[-1] <= 0.0:
                    mn = 0.0
                elif ds[-1] * ds[-2] <= 0.0 and abs(mn) > abs(3.0 * ds[-1]):
                    mn = 3.0 * ds[-1]
                ms[-1] = mn

        self.hs = hs
        self.ms = ms

    def eval(self, x: float) -> float:
        if x <= self.xs[0]:
            return self.ys[0]
        if x >= self.xs[-1]:
            return self.ys[-1]

        seg = 0
        for i in range(len(self.xs) - 1):
            if self.xs[i] <= x <= self.xs[i + 1]:
                seg = i
                break

        h = self.hs[seg]
        t = clamp((x - self.xs[seg]) / h, 0.0, 1.0)
        t2 = t * t
        t3 = t2 * t

        h00 = 2.0 * t3 - 3.0 * t2 + 1.0
        h10 = t3 - 2.0 * t2 + t
        h01 = -2.0 * t3 + 3.0 * t2
        h11 = t3 - t2
        return (
            h00 * self.ys[seg]
            + h10 * h * self.ms[seg]
            + h01 * self.ys[seg + 1]
            + h11 * h * self.ms[seg + 1]
        )


# ---------------------------------------------------------------------------
# C1 Fritsch-Carlson Kinetic-Chain Recoil Curves (frame domain 0.0 .. 15.0)
# Overlapping phase stagger prevents simultaneous zero-crossings and guarantees
# live, natural viscoelastic motion across every single 60 FPS frame.
# ---------------------------------------------------------------------------

# 1. Local rearward shoulder-pocket compression (relative to live shoulder pocket)
_POCKET_IMPULSE = _PCHIP(
    [
        (0.0, 0.00),
        (1.0, 0.46),
        (2.0, 0.88),
        (3.0, 1.00),    # APEX @ 0.050s: peak stock compression into shoulder pocket
        (4.2, 0.86),    # Viscoelastic dwell as clavicle absorbs linear impulse
        (6.2, 0.46),
        (8.6, 0.08),
        (11.0, -0.15),  # Subtle forward press during active sight drive
        (13.1, -0.05),
        (15.0, 0.00),
    ],
    m_end=0.0,
)

# 2. Rotational upward muzzle climb (crisp f00->f03 flip, underdamped sight dip ~f11.8)
_MUZZLE_CLIMB = _PCHIP(
    [
        (0.0, 0.00),
        (1.0, 0.40),
        (2.0, 0.86),
        (3.0, 1.00),    # APEX @ 0.050s: peak upward muzzle climb
        (4.0, 0.90),    # Brief arrest at climb top before support hand drives down
        (6.0, 0.52),
        (8.8, 0.10),
        (11.8, -0.16),  # Phase-lagged underdamped sight counter-dip below aim line
        (13.6, -0.06),
        (15.0, 0.00),
    ],
    m_end=0.0,
)

# 3. Elliptical lateral-cant loop (climbs slightly right, recovers cleanly on inside arc)
_LATERAL_LOOP = _PCHIP(
    [
        (0.0, 0.00),
        (1.2, 0.52),
        (2.8, 1.00),
        (4.8, 0.58),
        (7.4, -0.24),
        (10.4, -0.36),
        (13.0, -0.12),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

# 4. Viscoelastic clavicle bracing waves (right shoulder absorbs primary buttstock shock)
_CLAV_R = _PCHIP(
    [
        (0.0, 0.00),
        (1.0, 0.24),
        (2.2, 0.74),
        (3.6, 1.00),    # Peak viscoelastic compression in right shoulder pocket
        (5.2, 0.80),
        (7.8, 0.26),
        (10.8, -0.13),
        (13.2, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

_CLAV_L = _PCHIP(
    [
        (0.0, 0.00),
        (1.2, 0.20),
        (2.5, 0.70),
        (3.9, 1.00),
        (5.5, 0.78),
        (8.1, 0.24),
        (11.1, -0.11),
        (13.3, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

# 5. Progressive vertebral recoil wave (Spine2 -> Spine1 -> Spine -> Hips)
#    and hip-led muscular forward drive during sight re-acquisition
_SP2_WAVE = _PCHIP(
    [
        (0.0, 0.00),
        (1.1, 0.18),
        (2.4, 0.70),
        (3.9, 1.00),    # Upper thoracic chestplate peaks ~0.9f after weapon apex
        (5.5, 0.78),
        (8.1, 0.20),
        (10.9, -0.14),
        (13.2, -0.05),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

_SP1_WAVE = _PCHIP(
    [
        (0.0, 0.00),
        (1.4, 0.15),
        (2.8, 0.66),
        (4.4, 1.00),    # Mid-thoracic wave peak
        (6.0, 0.74),
        (8.4, 0.18),
        (10.7, -0.12),
        (13.1, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

_SP0_WAVE = _PCHIP(
    [
        (0.0, 0.00),
        (1.7, 0.13),
        (3.2, 0.63),
        (4.8, 1.00),    # Lumbar spine wave peak
        (6.5, 0.70),
        (8.7, 0.14),
        (10.5, -0.11),
        (13.0, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

_HIP_ABSORB = _PCHIP(
    [
        (0.0, 0.00),
        (1.8, 0.15),
        (3.4, 0.66),
        (5.0, 1.00),    # Peak pelvic/knee absorption into rear right anchor boot
        (6.7, 0.68),
        (8.6, 0.10),
        (10.2, -0.13),  # Hips lead the forward muscular recovery drive earliest!
        (12.8, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

# 6. Phase II helmet vestibulo-ocular stabilization & chin/stock clearance wave
_HEAD_REACT = _PCHIP(
    [
        (0.0, 0.00),
        (1.1, 0.18),
        (2.4, 0.72),
        (4.0, 1.00),
        (5.7, 0.76),
        (8.4, 0.18),
        (12.0, -0.12),  # Helmet cheek-weld re-locks smoothly right after barrel settles
        (13.7, -0.04),
        (15.0, 0.00),
    ],
    m_start=0.0,
    m_end=0.0,
)

# 7. Crisp trigger-finger follow-through pulse (zero at f00 and f15)
_TRIGGER_PULSE = _PCHIP(
    [
        (0.0, 0.00),
        (1.0, 0.62),
        (2.2, 1.00),
        (5.8, 0.44),
        (10.2, 0.10),
        (15.0, 0.00),
    ],
    m_end=0.0,
)


def _compute_shoulder_pocket(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    p_spine2: Vector,
) -> Vector:
    """Compute live right shoulder-socket position driven by Spine2 (pre-shrug)."""
    sh_head = p_spine2 + world_R["Spine2"] @ rig.local_head_offset["RightShoulder"]
    r_sh_base = world_R["Spine2"] @ rig.local_rest_R["RightShoulder"]
    return sh_head + r_sh_base @ rig.local_head_offset["RightArm"]


def _solve_recoil_frame(
    rig: RigInfo,
    base_spec: dict,
    base_pocket: Vector,
    fr: int,
    prev_wr: Optional[Dict[str, Matrix]] = None,
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Solve one 60 FPS frame of trooper_fire_recoil; exact trooper_aim_pose() at f00/f15."""
    f = float(fr)
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    pocket_rec = _POCKET_IMPULSE.eval(f)
    m_climb = _MUZZLE_CLIMB.eval(f)
    lat_loop = _LATERAL_LOOP.eval(f)
    clav_r = _CLAV_R.eval(f)
    clav_l = _CLAV_L.eval(f)
    sp2_w = _SP2_WAVE.eval(f)
    sp1_w = _SP1_WAVE.eval(f)
    sp0_w = _SP0_WAVE.eval(f)
    hip_w = _HIP_ABSORB.eval(f)
    head_w = _HEAD_REACT.eval(f)
    trig_w = _TRIGGER_PULSE.eval(f)

    # --- 1. Hips / Pelvis (planted athletic recoil brace & hip-led recovery) ---
    base_hp = base_spec["hips_pos"]
    base_hrot = base_spec["hips_rot"]
    hips_pos = v3(
        base_hp.x - 0.010 * hip_w,
        base_hp.y + 0.030 * hip_w,
        base_hp.z - 0.022 * hip_w,
    )
    hips_pitch = base_hrot[0] - 2.2 * hip_w
    hips_yaw = base_hrot[1] - 3.2 * hip_w
    hips_roll = base_hrot[2] - 1.4 * hip_w
    R_hips = char_rot_matrix(hips_pitch, hips_yaw, hips_roll)
    world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

    # --- 2. Progressive Vertebral Chain (disciplined forward-braced absorption) ---
    # Exact 0.28 / 0.34 / 0.38 match with solve_pose_spec() at f00 and f15.
    # Total chest recoil stays aggressively braced (~+5 deg forward lean at peak)
    # rather than leaning helplessly backward, matching Battlefront II / Division feel.
    bsp, bsy, bsr = base_spec["spine_rot"]
    spine_segments = (
        ("Spine", (bsp * 0.28 - 1.8 * sp0_w, bsy * 0.28 - 1.5 * sp0_w, bsr * 0.28 - 0.8 * sp0_w)),
        ("Spine1", (bsp * 0.34 - 2.7 * sp1_w, bsy * 0.34 - 2.4 * sp1_w, bsr * 0.34 - 1.3 * sp1_w)),
        ("Spine2", (bsp * 0.38 - 3.8 * sp2_w, bsy * 0.38 - 3.5 * sp2_w, bsr * 0.38 - 1.8 * sp2_w)),
    )
    R_cum = R_hips
    for sname, (sp, sy, sr) in spine_segments:
        R_cum = R_cum @ char_rot_matrix(sp, sy, sr)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # --- 3. Neck & Phase II Helmet Stabilization (chin clears rising stock/receiver) ---
    bhdp, bhdy, bhdr = base_spec["head_rot"]
    head_pitch = bhdp - 5.2 * head_w
    head_yaw = bhdy - 1.8 * head_w
    head_roll = bhdr + 2.8 * head_w
    R_head_target = char_rot_matrix(head_pitch, head_yaw, head_roll)

    q_sp2 = R_cum.to_quaternion().normalized()
    q_hd = R_head_target.to_quaternion().normalized()
    if q_sp2.dot(q_hd) < 0.0:
        q_hd = -q_hd
    # Match canonical 0.45 Neck slerp factor from solve_pose_spec() at f00/f15
    world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
    world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward kinematics to Spine2 head & live shoulder pocket
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]
    live_pocket = _compute_shoulder_pocket(rig, world_R, p_spine2)
    delta_pocket = live_pocket - base_pocket

    # --- 4. Grounded Combat Footing (zero skating, exact FOOT_SOLE_Z = 0.019 m) ---
    l_foot_pos = base_spec["l_foot"].copy()
    r_foot_pos = base_spec["r_foot"].copy()
    l_foot_pitch = 0.0
    r_foot_pitch = max(0.0, -hip_w * 11.0)  # Rear heel subtly lightens during forward drive
    l_foot_roll = -1.0 * hip_w
    r_foot_roll = -1.3 * hip_w

    solve_leg_ik(
        rig, world_R, hips_pos, "L",
        l_foot_pos, base_spec["l_foot_yaw"], l_foot_pitch,
        knee_pole_hint=None,
        toe_flat_on_ground=True,
        foot_roll_deg=l_foot_roll,
    )
    solve_leg_ik(
        rig, world_R, hips_pos, "R",
        r_foot_pos, base_spec["r_foot_yaw"], r_foot_pitch,
        knee_pole_hint=None,
        toe_flat_on_ground=True,
        foot_roll_deg=r_foot_roll,
    )

    # --- 5. Shoulder-Pocket Anchored DC-15S Impulse & Locked 0.270 m Two-Handed Grip ---
    # Coupling rifle_pos to live_pocket keeps the buttstock seated cleanly inside the
    # right shoulder pocket throughout viscoelastic chest absorption (zero arm stretch),
    # while pocket_rec drives the crisp 3-frame rearward pocket impulse at shoulder height
    # so the receiver pivots upward cleanly around the stock without obstructing the visor.
    base_rp = base_spec["rifle_pos"]
    rifle_pos = base_rp + delta_pocket * 0.82 + v3(
        -0.016 * pocket_rec - 0.006 * lat_loop,
        +0.044 * pocket_rec,
        +0.018 * pocket_rec + 0.006 * m_climb,
    )

    # Crisp upward muzzle climb (~18 deg) + subtle off-axis rightward recoil loop
    pitch_up_rad = math.radians(18.0 * m_climb)
    yaw_rad = math.radians(-3.2 * m_climb - 1.6 * lat_loop)
    rifle_dir = safe_norm(v3(
        math.cos(pitch_up_rad) * math.sin(yaw_rad),
        -math.cos(pitch_up_rad) * math.cos(yaw_rad),
        math.sin(pitch_up_rad),
    ))

    # Subtle off-axis receiver cant around barrel axis (exact UP at f00/f15)
    cant_rad = math.radians(-4.5 * m_climb - 1.6 * lat_loop)
    rifle_up_hint = safe_norm(v3(math.sin(cant_rad), 0.0, math.cos(cant_rad)))
    r_left = safe_norm(rifle_up_hint.cross(rifle_dir), LEFT)
    rifle_up = safe_norm(rifle_dir.cross(r_left), UP)

    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    # Exact canonical rifle_2h hand orientation & locked 0.270 m fore-grip spacing
    R_rh = build_hand_world_R(
        "R",
        safe_norm(rifle_dir * 0.92 + rifle_up * 0.38),
        r_left,
        prev_palm=prev_r_palm,
    )
    lh_pos = rifle_pos + rifle_dir * RIFLE_FORE_DIST - rifle_up * 0.025 + r_left * 0.015
    R_lh = build_hand_world_R(
        "L",
        safe_norm(rifle_dir * 0.88 - r_left * 0.32),
        rifle_up,
        prev_palm=prev_l_palm,
    )

    # Dynamic tactical elbow poles: right elbow flares cleanly back-out-up to cushion
    # buttstock shock clear of chest/ribs; left elbow stays bent cleanly under the handguard.
    base_rep = base_spec["r_elbow_pole"]
    base_lep = base_spec["l_elbow_pole"]
    r_elbow_pole = safe_norm(v3(
        base_rep.x - 0.14 * clav_r,
        base_rep.y + 0.07 * pocket_rec,
        base_rep.z + 0.18 * clav_r,
    ))
    l_elbow_pole = safe_norm(v3(
        base_lep.x + 0.08 * m_climb,
        base_lep.y - 0.04 * m_climb,
        base_lep.z - 0.02 * m_climb,
    ))

    # Asymmetric clavicle bracing: right shoulder takes primary stock impact
    base_shrug = base_spec["shrug"]
    shrug_r = clamp(base_shrug + 0.15 * clav_r, 0.0, 0.45)
    shrug_l = clamp(base_shrug + 0.07 * clav_l, 0.0, 0.45)

    solve_arm_ik(rig, world_R, p_spine2, "R", rifle_pos, r_elbow_pole, R_rh, shrug_r)
    solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_elbow_pole, R_lh, shrug_l)

    # --- 6. Crisp Trigger Finger Follow-Through & Support Grip ---
    apply_finger_preset(rig, world_R, "R", base_spec["r_fingers"])
    apply_finger_preset(rig, world_R, "L", base_spec["l_fingers"])

    if abs(trig_w) > 1e-4:
        # Re-chain RightHandIndex1..4 cleanly from RightHand with smooth trigger squeeze
        for bname, curl_x, spz in (
            ("RightHandIndex1", 22.0 + 10.0 * trig_w, -4.0),
            ("RightHandIndex2", 38.0 + 12.0 * trig_w, 0.0),
            ("RightHandIndex3", 24.0 + 9.0 * trig_w, 0.0),
        ):
            p = rig.parent[bname]
            r_curl = Matrix.Rotation(math.radians(curl_x), 3, "X")
            if abs(spz) > 1e-3:
                r_curl = Matrix.Rotation(math.radians(spz), 3, "Z") @ r_curl
            world_R[bname] = world_R[p] @ rig.local_rest_R[bname] @ r_curl
        if "RightHandIndex4" in rig.parent:
            p = rig.parent["RightHandIndex4"]
            world_R["RightHandIndex4"] = world_R[p] @ rig.local_rest_R["RightHandIndex4"]

    # Keep unused robe bones strictly locked to Hips rest (enable_robe=False for trooper)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build 60 FPS one-shot trooper_fire_recoil animation clip."""
    base_spec = trooper_aim_pose()
    base_hp, base_wr = solve_pose_spec(rig, base_spec)
    base_pos = rig.fk_positions(base_wr, base_hp)
    base_pocket = _compute_shoulder_pocket(rig, base_wr, base_pos["Spine2"])

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None
    for fr in range(TOTAL_FRAMES + 1):
        hp, wr = _solve_recoil_frame(rig, base_spec, base_pocket, fr, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Armored 501st Clone Trooper: keep Jedi robe cloth simulation disabled
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)

    # Enforce strict floor grounding (min_toe_z == 0.019 m)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.05,
        "footsteps": [],
    }
    return frames, meta
