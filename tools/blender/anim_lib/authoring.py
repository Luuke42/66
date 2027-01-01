"""Shared v2.2.0 Phase 1A authoring helpers for Order 66: Fall of the Temple.

Film-reference pose library + reusable clip builders used by the new A2/A3/A4 clips:
  - Soresu / Obi-Wan Jedi guard, saber-lock and DC-15S stances
  - pose overrides, whole-pose yaw rotation and arc-interpolated foot steps
  - 90 deg foot-pivot turn builder (in-place, two-step, pelvis-centred)
  - stationary breathing-loop builder with 0.000 m bolted boots
  - prone / supine Force-assisted (Jedi) and armored (trooper) get-up builder
  - additive (q_ref^-1 * q_frame) upper-body flinch builder for AnimationNodeAdd2
"""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    BACK,
    DOWN,
    FINGER_CHAINS_L,
    FINGER_CHAINS_R,
    FOOT_SOLE_Z,
    FWD,
    LEFT,
    RIGHT,
    UP,
    RigInfo,
    build_keyframed_clip,
    clamp,
    ensure_exact_loop_seam,
    lerp,
    make_additive_delta_frames,
    make_pose,
    pin_feet_zero_slide,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    trooper_aim_pose,
    trooper_low_ready_pose,
    v3,
)

Frames = List[Tuple[Vector, Dict[str, Matrix]]]

_INTERNAL_KEYS = ("_override_r_pos", "_override_l_pos", "_override_r_R", "_override_l_R")

# Upper-body bone mask for additive flinch / recoil layers (legs & pelvis stay untouched)
ADDITIVE_UPPER_MASK = {
    "Spine", "Spine1", "Spine2", "Neck", "Head", "HeadTop_End",
    "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
    "RightShoulder", "RightArm", "RightForeArm", "RightHand",
}
for _chain in FINGER_CHAINS_R + FINGER_CHAINS_L:
    for _b in _chain:
        ADDITIVE_UPPER_MASK.add(_b)
        ADDITIVE_UPPER_MASK.add(_b[:-1] + "4")


# ---------------------------------------------------------------------------
# Pose utilities
# ---------------------------------------------------------------------------
def P(base: dict, **ov) -> dict:
    """Copy a pose spec and apply overrides (drops interpolation-only override caches)."""
    d = {k: (v.copy() if isinstance(v, Vector) else v) for k, v in base.items() if k not in _INTERNAL_KEYS}
    d.update(ov)
    return make_pose(**d)


def add3(t: Tuple[float, float, float], d: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (t[0] + d[0], t[1] + d[1], t[2] + d[2])


def nv(x: float, y: float, z: float) -> Vector:
    return safe_norm(v3(x, y, z))


def yaw_pose(spec: dict, deg: float, rotate_feet: bool = True) -> dict:
    """Rigidly rotate an entire pose spec about the world Z axis through the origin (pelvis centre)."""
    R = Matrix.Rotation(math.radians(deg), 3, "Z")
    out = P(spec)
    out["hips_pos"] = R @ spec["hips_pos"]
    out["hips_rot"] = (spec["hips_rot"][0], spec["hips_rot"][1] + deg, spec["hips_rot"][2])
    out["head_rot"] = (spec["head_rot"][0], spec["head_rot"][1] + deg, spec["head_rot"][2])
    for k in ("hilt_pos", "rifle_pos", "r_hand_pos", "l_hand_pos"):
        out[k] = R @ spec[k]
    for k in ("blade_dir", "hilt_palm_hint", "rifle_dir", "rifle_up", "r_hand_grip", "r_hand_palm",
              "l_hand_grip", "l_hand_palm", "r_elbow_pole", "l_elbow_pole"):
        out[k] = safe_norm(R @ spec[k])
    for k in ("l_knee_pole", "r_knee_pole"):
        if spec.get(k) is not None:
            out[k] = safe_norm(R @ spec[k])
    if rotate_feet:
        for fk, yk in (("l_foot", "l_foot_yaw"), ("r_foot", "r_foot_yaw")):
            p = R @ v3(spec[fk].x, spec[fk].y, 0.0)
            out[fk] = v3(p.x, p.y, spec[fk].z)
            out[yk] = spec[yk] + deg
    return out


def arc_point(a: Vector, b: Vector, t: float, lift: float = 0.0) -> Vector:
    """Point on the circular arc (about world Z through the origin) from a to b, plus a swing lift."""
    ra = math.hypot(a.x, a.y)
    rb = math.hypot(b.x, b.y)
    aa = math.atan2(a.y, a.x)
    ab = math.atan2(b.y, b.x)
    d = ab - aa
    while d > math.pi:
        d -= 2.0 * math.pi
    while d < -math.pi:
        d += 2.0 * math.pi
    ang = aa + d * t
    r = lerp(ra, rb, t)
    return v3(r * math.cos(ang), r * math.sin(ang), lerp(a.z, b.z, t) + lift * math.sin(math.pi * t))


def palm_for(new_blade: Vector, ref_blade: Vector, ref_palm: Vector, roll_deg: float = 0.0) -> Vector:
    """Palm hint for a new blade direction via the minimal wrist rotation from a reference grip,
    plus an optional roll about the blade axis (keeps wrists anatomically continuous)."""
    nb = safe_norm(new_blade)
    q = safe_norm(ref_blade).rotation_difference(nb)
    palm = q @ safe_norm(ref_palm)
    if abs(roll_deg) > 1e-4:
        palm = Matrix.Rotation(math.radians(roll_deg), 3, nb) @ palm
    return safe_norm(palm - nb * palm.dot(nb))


def blend_specs(a: dict, b: dict, t: float) -> dict:
    """Static blend of two pose specs (for settle / mid keys)."""
    from anim_lib.core import interp_pose_spec
    return P(interp_pose_spec(a, b, t))


def build_jedi_snap_block(
    rig: RigInfo,
    guard: dict,
    p_intercept: dict,
    p_recoil: dict,
    total_frames: int = 20,
    k_intercept: int = 5,
    k_recoil: int = 9,
    k_settle: int = 14,
) -> Frames:
    """Crisp ~0.33 s lightsaber intercept: snap -> bolt-impact recoil -> controlled settle -> guard."""
    p_settle = blend_specs(p_recoil, guard, 0.55)
    keys = [
        (0, guard, "linear", 0.0),
        (k_intercept, p_intercept, "snap_attack", 0.06),
        (k_recoil, p_recoil, "overshoot", 0.0),
        (k_settle, p_settle, "smooth", 0.0),
        (total_frames, guard, "smoother", 0.0),
    ]
    return keyframed(rig, keys, robe=True, wind_back=4.0)


def keyframed(
    rig: RigInfo,
    keys: Sequence[Tuple[int, dict, str, float]],
    loop: bool = False,
    robe: bool = True,
    ground: str = "min_floor",
    wind_back: float = 0.0,
    air_updraft: float = 0.0,
    micro_fn=None,
) -> Frames:
    frames, _, _ = build_keyframed_clip(
        rig, list(keys), loop=loop, enable_robe=robe, ground_mode=ground,
        air_updraft=air_updraft, wind_back=wind_back, micro_fn=micro_fn,
    )
    return frames


def solve_spec_sequence(rig: RigInfo, spec_fn: Callable[[float, int], dict], total_frames: int, loop: bool) -> Frames:
    frames: Frames = []
    prev_wr = None
    if loop:
        _, prev_wr = solve_pose_spec(rig, spec_fn((total_frames - 1) / float(total_frames), total_frames - 1))
    rng = range(total_frames) if loop else range(total_frames + 1)
    for fr in rng:
        u = fr / float(total_frames)
        hp, wr = solve_pose_spec(rig, spec_fn(u, fr), prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))
    if loop:
        frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))
    return frames


# ---------------------------------------------------------------------------
# Canonical stances
# ---------------------------------------------------------------------------
JEDI_L_FOOT = v3(0.150, -0.190, FOOT_SOLE_Z)
JEDI_R_FOOT = v3(-0.170, 0.170, FOOT_SOLE_Z)
JEDI_L_YAW = 10.0
JEDI_R_YAW = -32.0


def jedi_guard_pose(**ov) -> dict:
    """Composed Soresu / Episode III Obi-Wan ready guard: hilt centred at the navel-sternum line,
    blade rising forward across the centreline, elbows soft and close, knees sprung."""
    base = make_pose(
        hips_pos=v3(0.006, -0.012, 0.948),
        hips_rot=(3.2, -24.0, -0.6),
        spine_rot=(3.0, 13.5, 0.5),
        head_rot=(-0.8, 2.0, -0.15),
        l_foot=JEDI_L_FOOT.copy(), l_foot_yaw=JEDI_L_YAW,
        r_foot=JEDI_R_FOOT.copy(), r_foot_yaw=JEDI_R_YAW,
        l_knee_pole=nv(0.16, -0.98, 0.05),
        r_knee_pole=nv(-0.36, -0.93, 0.05),
        arm_mode="saber_2h",
        hilt_pos=v3(-0.085, -0.345, 1.118),
        blade_dir=nv(0.17, -0.58, 0.80),
        hilt_palm_hint=nv(0.76, 0.30, -0.28),
        hilt_grip_sep=0.124,
        r_elbow_pole=nv(-0.62, 0.40, -0.67),
        l_elbow_pole=nv(0.62, 0.34, -0.71),
        shrug=0.08,
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )
    return P(base, **ov) if ov else base


def jedi_lock_pose(**ov) -> dict:
    """Saber-lock (bind) pose: blades crossed at head height, hilts driven forward, lead leg braced."""
    base = jedi_guard_pose(
        hips_pos=v3(0.010, -0.040, 0.905),
        hips_rot=(8.0, -20.0, -1.0),
        spine_rot=(9.0, 12.0, 0.0),
        head_rot=(2.0, 4.0, 0.0),
        l_foot=v3(0.165, -0.300, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.185, 0.250, FOOT_SOLE_Z), r_foot_yaw=-30.0, r_foot_pitch=14.0,
        hilt_pos=v3(-0.020, -0.470, 1.330),
        blade_dir=nv(0.52, -0.52, 0.68),
        hilt_palm_hint=nv(0.62, 0.52, -0.30),
        r_elbow_pole=nv(-0.70, 0.30, -0.65),
        l_elbow_pole=nv(0.70, 0.22, -0.68),
        shrug=0.30,
    )
    return P(base, **ov) if ov else base


def trooper_aim(**ov) -> dict:
    base = trooper_aim_pose()
    return P(base, **ov) if ov else base


def trooper_ready(**ov) -> dict:
    base = trooper_low_ready_pose()
    return P(base, **ov) if ov else base


# ---------------------------------------------------------------------------
# 90 degree foot-pivot turn (pelvis-centred, zero root translation)
# ---------------------------------------------------------------------------
def build_turn_90(
    rig: RigInfo,
    base: dict,
    direction: str,
    total_frames: int = 29,
    robe: bool = True,
    wind_back: float = 4.0,
) -> Tuple[Frames, dict]:
    """Crisp two-step 90 deg pivot turn. Left turn opens with the Left foot, right turn with the Right.

    The pelvis stays on the vertical turn axis (in-place engines strip Hips XZ), the head leads the
    hips by ~25 deg, the swing boot travels an exact circular arc and the trailing boot re-squares.
    """
    s = 1.0 if direction == "L" else -1.0
    deg = 90.0 * s
    end = yaw_pose(base, deg)
    first = "l" if direction == "L" else "r"
    second = "r" if first == "l" else "l"
    f1a, f1b = base[f"{first}_foot"], end[f"{first}_foot"]
    f2a, f2b = base[f"{second}_foot"], end[f"{second}_foot"]
    y1a, y1b = base[f"{first}_foot_yaw"], end[f"{first}_foot_yaw"]
    y2a, y2b = base[f"{second}_foot_yaw"], end[f"{second}_foot_yaw"]

    def at(yaw_deg: float, **ov) -> dict:
        p = yaw_pose(base, yaw_deg, rotate_feet=False)
        p[f"{first}_foot"] = f1a.copy()
        p[f"{first}_foot_yaw"] = y1a
        p[f"{second}_foot"] = f2a.copy()
        p[f"{second}_foot_yaw"] = y2a
        for k, v in ov.items():
            p[k] = v
        return p

    fr = total_frames / 29.0
    k_ant, k_sw1, k_pl1, k_sw2, k_pl2 = (int(round(x * fr)) for x in (5, 11, 16, 21, 25))
    hz = base["hips_pos"].z

    p_ant = at(
        9.0 * s,
        hips_pos=v3(base["hips_pos"].x, base["hips_pos"].y, hz - 0.028),
        head_rot=add3(base["head_rot"], (0.0, 30.0 * s, 0.0)),
        spine_rot=add3(base["spine_rot"], (1.5, 6.0 * s, 0.0)),
        **{f"{first}_foot_pitch": 12.0},
    )
    p_sw1 = at(
        46.0 * s,
        hips_pos=v3(0.0, 0.0, hz - 0.012),
        head_rot=add3(base["head_rot"], (0.0, 80.0 * s, 0.0)),
        **{
            f"{first}_foot": arc_point(f1a, f1b, 0.55, 0.0) + v3(0.0, 0.0, 0.075),
            f"{first}_foot_yaw": lerp(y1a, y1b, 0.55),
            f"{first}_foot_pitch": 6.0,
            f"{second}_foot_pitch": 10.0,
        },
    )
    p_pl1 = at(
        66.0 * s,
        hips_pos=v3(0.0, 0.0, hz - 0.030),
        head_rot=add3(base["head_rot"], (0.0, 92.0 * s, 0.0)),
        **{
            f"{first}_foot": f1b.copy(),
            f"{first}_foot_yaw": y1b,
            f"{second}_foot_pitch": 14.0,
        },
    )
    p_sw2 = at(
        84.0 * s,
        hips_pos=v3(0.0, 0.0, hz - 0.010),
        head_rot=add3(base["head_rot"], (0.0, 92.0 * s, 0.0)),
        **{
            f"{first}_foot": f1b.copy(),
            f"{first}_foot_yaw": y1b,
            f"{second}_foot": arc_point(f2a, f2b, 0.55, 0.0) + v3(0.0, 0.0, 0.060),
            f"{second}_foot_yaw": lerp(y2a, y2b, 0.55),
            f"{second}_foot_pitch": 8.0,
        },
    )
    p_pl2 = P(end, hips_pos=end["hips_pos"] + v3(0.0, 0.0, -0.024))
    p_pl2["hips_rot"] = add3(end["hips_rot"], (0.8, 3.0 * s, 0.0))
    p_pl2["spine_rot"] = add3(end["spine_rot"], (1.0, 2.0 * s, 0.0))

    keys = [
        (0, base, "linear", 0.0),
        (k_ant, p_ant, "smooth", 0.0),
        (k_sw1, p_sw1, "ease_out", 0.04),
        (k_pl1, p_pl1, "smooth", 0.0),
        (k_sw2, p_sw2, "ease_out", 0.0),
        (k_pl2, p_pl2, "smooth", 0.0),
        (total_frames, end, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=robe, wind_back=wind_back)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(k_pl1 / 60.0, 3), "turn_deg": deg}


# ---------------------------------------------------------------------------
# Stationary breathing loop with bolted boots
# ---------------------------------------------------------------------------
def build_stationary_loop(
    rig: RigInfo,
    spec_fn: Callable[[float, int], dict],
    total_frames: int,
    anchor_spec: dict,
    robe: bool = True,
    wind_back: float = 1.5,
) -> Frames:
    frames = solve_spec_sequence(rig, spec_fn, total_frames, loop=True)
    pin_feet_zero_slide(
        rig, frames, mode="stationary",
        l_target=anchor_spec["l_foot"], r_target=anchor_spec["r_foot"],
        l_yaw=anchor_spec["l_foot_yaw"], r_yaw=anchor_spec["r_foot_yaw"],
        l_pitch=anchor_spec.get("l_foot_pitch", 0.0), r_pitch=anchor_spec.get("r_foot_pitch", 0.0),
        l_knee_pole=anchor_spec.get("l_knee_pole"), r_knee_pole=anchor_spec.get("r_knee_pole"),
        toe_flat=True, loop=True,
    )
    simulate_robe_bones(rig, frames, loop=True, enable_robe=robe, wind_back=wind_back)
    ensure_exact_loop_seam(rig, frames)
    return frames


# ---------------------------------------------------------------------------
# Additive flinch / recoil builder
# ---------------------------------------------------------------------------
def build_additive_from_offsets(
    rig: RigInfo,
    base: dict,
    total_frames: int,
    offset_fn: Callable[[float, int], dict],
) -> Tuple[Frames, Frames]:
    """Solve base+offset full-body frames, then convert to upper-body additive deltas vs `base`.

    Returns (additive_frames, full_body_preview_frames).
    """
    def spec_fn(u: float, fr: int) -> dict:
        return P(base, **offset_fn(u, fr))

    full = solve_spec_sequence(rig, spec_fn, total_frames, loop=False)
    pin_feet_zero_slide(
        rig, full, mode="stationary",
        l_target=base["l_foot"], r_target=base["r_foot"],
        l_yaw=base["l_foot_yaw"], r_yaw=base["r_foot_yaw"],
        l_knee_pole=base.get("l_knee_pole"), r_knee_pole=base.get("r_knee_pole"),
        toe_flat=True, loop=False,
    )
    simulate_robe_bones(rig, full, loop=False, enable_robe=False)
    ref_hp, ref_wr = solve_pose_spec(rig, base)
    simulate_robe_bones(rig, [(ref_hp, ref_wr)], loop=False, enable_robe=False)
    add = make_additive_delta_frames(rig, full, ref_hp, ref_wr, bone_mask=ADDITIVE_UPPER_MASK)
    return add, full


def impulse_env(t: float, peak: float = 0.22, decay: float = 2.2, ring: float = 0.0) -> float:
    """Fast-attack / damped-release impulse envelope on t in [0, 1] (0 at both ends)."""
    if t <= 0.0 or t >= 1.0:
        return 0.0
    if t < peak:
        u = t / peak
        return math.sin(u * math.pi * 0.5) ** 1.2
    u = (t - peak) / (1.0 - peak)
    env = (1.0 - u) ** decay
    return env * (math.cos(u * math.pi * ring) if ring > 0.0 else 1.0) * (1.0 - u ** 6)


# ---------------------------------------------------------------------------
# Ground poses (prone / supine / kneel) & get-up builder
# ---------------------------------------------------------------------------
def _weapon_arms(variant: str, stage: str) -> dict:
    """Arm/weapon spec fragments per get-up stage for Jedi (saber_1h) or trooper (free rifle hand)."""
    if variant == "jedi":
        table = {
            "prone": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.300, -0.500, 0.075),
                blade_dir=nv(0.30, -0.95, 0.02),
                hilt_palm_hint=nv(0.15, 0.0, -0.99),
                l_hand_pos=v3(0.270, -0.430, 0.050),
                l_hand_grip=RIGHT.copy(), l_hand_palm=DOWN.copy(),
                r_elbow_pole=nv(-0.70, 0.20, 0.68), l_elbow_pole=nv(0.70, 0.20, 0.68),
                r_fingers="grip_saber", l_fingers="force_open", shrug=0.30,
            ),
            "pushup": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.310, -0.470, 0.090),
                blade_dir=nv(0.34, -0.94, 0.05),
                hilt_palm_hint=nv(0.15, 0.0, -0.99),
                l_hand_pos=v3(0.275, -0.400, 0.050),
                l_hand_grip=RIGHT.copy(), l_hand_palm=DOWN.copy(),
                r_elbow_pole=nv(-0.80, 0.40, 0.30), l_elbow_pole=nv(0.80, 0.40, 0.30),
                r_fingers="grip_saber", l_fingers="force_open", shrug=0.34,
            ),
            "supine": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.340, 0.080, 0.085),
                blade_dir=nv(0.10, -0.99, 0.04),
                hilt_palm_hint=nv(-0.10, 0.0, 0.99),
                l_hand_pos=v3(0.320, 0.100, 0.065),
                l_hand_grip=nv(0.0, -1.0, 0.0), l_hand_palm=UP.copy(),
                r_elbow_pole=nv(-0.65, 0.15, -0.74), l_elbow_pole=nv(0.65, 0.15, -0.74),
                r_fingers="grip_saber", l_fingers="relaxed", shrug=0.18,
            ),
            "sit": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.280, -0.220, 0.440),
                blade_dir=nv(0.35, -0.80, 0.48),
                hilt_palm_hint=nv(0.70, 0.30, -0.64),
                l_hand_pos=v3(0.280, 0.320, 0.065),
                l_hand_grip=nv(0.0, 1.0, 0.0), l_hand_palm=DOWN.copy(),
                r_elbow_pole=nv(-0.80, 0.40, -0.40), l_elbow_pole=nv(0.55, 0.55, 0.62),
                r_fingers="grip_saber", l_fingers="force_open", shrug=0.26,
            ),
            "kneel": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.350, -0.460, 0.540),
                blade_dir=nv(0.38, -0.64, 0.67),
                hilt_palm_hint=nv(0.74, 0.30, -0.60),
                l_hand_pos=v3(0.250, -0.360, 0.065),
                l_hand_grip=RIGHT.copy(), l_hand_palm=DOWN.copy(),
                r_elbow_pole=nv(-0.82, 0.38, -0.42), l_elbow_pole=nv(0.70, 0.45, 0.55),
                r_fingers="grip_saber", l_fingers="force_open", shrug=0.22,
            ),
            "rise": dict(
                arm_mode="saber_1h",
                hilt_pos=v3(-0.200, -0.330, 1.000),
                blade_dir=nv(0.30, -0.60, 0.74),
                hilt_palm_hint=nv(0.76, 0.30, -0.40),
                l_hand_pos=v3(0.320, -0.300, 0.980),
                l_hand_grip=nv(-0.20, -0.30, 0.93), l_hand_palm=nv(0.0, -1.0, 0.0),
                r_elbow_pole=nv(-0.70, 0.40, -0.58), l_elbow_pole=nv(0.70, 0.30, -0.64),
                r_fingers="grip_saber", l_fingers="force_open", shrug=0.16,
            ),
        }
        return dict(table[stage])

    grip_fwd = nv(0.10, -0.92, 0.37)
    table = {
        "prone": dict(
            arm_mode="free",
            r_hand_pos=v3(-0.290, -0.470, 0.080), r_hand_grip=nv(0.15, -0.95, 0.27), r_hand_palm=nv(0.60, 0.0, -0.80),
            l_hand_pos=v3(0.270, -0.430, 0.050), l_hand_grip=RIGHT.copy(), l_hand_palm=DOWN.copy(),
            r_elbow_pole=nv(-0.70, 0.20, 0.68), l_elbow_pole=nv(0.70, 0.20, 0.68),
            r_fingers="grip_rifle_r", l_fingers="force_open", shrug=0.30,
        ),
        "pushup": dict(
            arm_mode="free",
            r_hand_pos=v3(-0.300, -0.440, 0.085), r_hand_grip=nv(0.15, -0.95, 0.27), r_hand_palm=nv(0.60, 0.0, -0.80),
            l_hand_pos=v3(0.275, -0.400, 0.050), l_hand_grip=RIGHT.copy(), l_hand_palm=DOWN.copy(),
            r_elbow_pole=nv(-0.80, 0.40, 0.30), l_elbow_pole=nv(0.80, 0.40, 0.30),
            r_fingers="grip_rifle_r", l_fingers="force_open", shrug=0.34,
        ),
        "supine": dict(
            arm_mode="free",
            r_hand_pos=v3(-0.320, 0.080, 0.095), r_hand_grip=nv(0.08, -0.95, 0.30), r_hand_palm=nv(0.90, 0.0, 0.44),
            l_hand_pos=v3(0.320, 0.100, 0.065), l_hand_grip=nv(0.0, -1.0, 0.0), l_hand_palm=UP.copy(),
            r_elbow_pole=nv(-0.65, 0.15, -0.74), l_elbow_pole=nv(0.65, 0.15, -0.74),
            r_fingers="grip_rifle_r", l_fingers="relaxed", shrug=0.18,
        ),
        "sit": dict(
            arm_mode="free",
            r_hand_pos=v3(-0.250, -0.220, 0.440), r_hand_grip=grip_fwd, r_hand_palm=LEFT.copy(),
            l_hand_pos=v3(0.280, 0.320, 0.065), l_hand_grip=nv(0.0, 1.0, 0.0), l_hand_palm=DOWN.copy(),
            r_elbow_pole=nv(-0.80, 0.40, -0.40), l_elbow_pole=nv(0.55, 0.55, 0.62),
            r_fingers="grip_rifle_r", l_fingers="force_open", shrug=0.26,
        ),
        "kneel": dict(
            arm_mode="free",
            r_hand_pos=v3(-0.230, -0.290, 0.660), r_hand_grip=grip_fwd, r_hand_palm=LEFT.copy(),
            l_hand_pos=v3(0.200, -0.270, 0.445), l_hand_grip=nv(-0.45, -0.89, 0.0), l_hand_palm=DOWN.copy(),
            r_elbow_pole=nv(-0.80, 0.40, -0.44), l_elbow_pole=nv(0.80, 0.35, -0.48),
            r_fingers="grip_rifle_r", l_fingers="force_open", shrug=0.22,
        ),
        "rise": dict(
            arm_mode="rifle_2h",
            rifle_pos=v3(-0.140, -0.270, 1.080), rifle_dir=nv(0.80, -0.52, -0.28), rifle_up=UP.copy(),
            rifle_fore_dist=0.304,
            r_elbow_pole=nv(-0.82, 0.20, -0.54), l_elbow_pole=nv(0.92, -0.14, -0.36),
            r_fingers="grip_rifle_r", l_fingers="grip_rifle_l", shrug=0.18,
        ),
    }
    return dict(table[stage])


def ground_pose(variant: str, stage: str, **ov) -> dict:
    """Film-reference ground / recovery poses (world-space limb targets, pelvis at the origin)."""
    arms = _weapon_arms(variant, stage if stage in ("prone", "pushup", "supine", "sit", "kneel", "rise") else "kneel")
    if stage == "prone":
        spec = make_pose(
            hips_pos=v3(0.0, 0.0, 0.165), hips_rot=(84.0, 0.0, 0.0),
            spine_rot=(-8.0, 0.0, 0.0), head_rot=(-42.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.150, 0.860, 0.032), l_foot_yaw=8.0, l_foot_pitch=80.0,
            r_foot=v3(-0.150, 0.880, 0.032), r_foot_yaw=-8.0, r_foot_pitch=80.0,
            l_knee_pole=nv(0.10, 0.0, -1.0), r_knee_pole=nv(-0.10, 0.0, -1.0), toe_flat=False,
            **arms,
        )
    elif stage == "pushup":
        spec = make_pose(
            hips_pos=v3(0.0, 0.040, 0.300), hips_rot=(70.0, 0.0, 0.0),
            spine_rot=(-30.0, 0.0, 0.0), head_rot=(-30.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.150, 0.800, 0.032), l_foot_yaw=8.0, l_foot_pitch=78.0,
            r_foot=v3(-0.150, 0.820, 0.032), r_foot_yaw=-8.0, r_foot_pitch=78.0,
            l_knee_pole=nv(0.10, -0.20, -1.0), r_knee_pole=nv(-0.10, -0.20, -1.0), toe_flat=False,
            **arms,
        )
    elif stage == "tuck_front":
        # Left knee drawn under the chest, right knee down: athletic kneeling lunge (3-pt crouch for Jedi, knee-brace for armored trooper)
        is_jedi = (variant == "jedi")
        spec = make_pose(
            hips_pos=v3(0.0, 0.080, 0.390 if is_jedi else 0.470),
            hips_rot=(50.0 if is_jedi else 38.0, -6.0, 0.0),
            spine_rot=(8.0 if is_jedi else -4.0, 4.0, 0.0), head_rot=(-12.0 if is_jedi else -8.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.170, -0.210, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=0.0,
            r_foot=v3(-0.150, 0.560, 0.030), r_foot_yaw=-10.0, r_foot_pitch=72.0,
            l_knee_pole=nv(0.10, -1.0, 0.10), r_knee_pole=nv(-0.10, -0.40, -0.90), toe_flat=False,
            **arms,
        )
    elif stage == "supine":
        spec = make_pose(
            hips_pos=v3(0.0, 0.0, 0.150), hips_rot=(-84.0, 0.0, 0.0),
            spine_rot=(6.0, 0.0, 0.0), head_rot=(24.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.150, -0.860, 0.150), l_foot_yaw=10.0, l_foot_pitch=-76.0,
            r_foot=v3(-0.150, -0.840, 0.150), r_foot_yaw=-10.0, r_foot_pitch=-76.0,
            l_knee_pole=nv(0.10, 0.0, 1.0), r_knee_pole=nv(-0.10, 0.0, 1.0), toe_flat=False,
            **arms,
        )
    elif stage == "sit":
        # Crunch-up sit with left foot pulled in and left palm posted behind
        spec = make_pose(
            hips_pos=v3(0.0, 0.0, 0.160), hips_rot=(-42.0, 8.0, 0.0),
            spine_rot=(28.0, 6.0, 0.0), head_rot=(12.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.170, -0.380, FOOT_SOLE_Z), l_foot_yaw=12.0, l_foot_pitch=0.0,
            r_foot=v3(-0.160, -0.760, 0.120), r_foot_yaw=-12.0, r_foot_pitch=-60.0,
            l_knee_pole=nv(0.15, -0.40, 0.90), r_knee_pole=nv(-0.10, -0.10, 1.0), toe_flat=False,
            **arms,
        )
    elif stage == "tuck_back":
        # Rolled forward over the planted left foot onto the right knee
        is_jedi = (variant == "jedi")
        spec = make_pose(
            hips_pos=v3(0.0, 0.060, 0.390 if is_jedi else 0.460),
            hips_rot=(48.0 if is_jedi else 34.0, -4.0, 0.0),
            spine_rot=(10.0 if is_jedi else 4.0, 4.0, 0.0), head_rot=(-10.0 if is_jedi else -6.0, 0.0, 0.0), head_world_lock=False,
            l_foot=v3(0.170, -0.220, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=0.0,
            r_foot=v3(-0.150, 0.520, 0.030), r_foot_yaw=-10.0, r_foot_pitch=70.0,
            l_knee_pole=nv(0.10, -1.0, 0.10), r_knee_pole=nv(-0.10, -0.40, -0.90), toe_flat=False,
            **arms,
        )
    else:  # "rise": half-risen drive off the lead leg, rear foot stepping up
        spec = make_pose(
            hips_pos=v3(0.0, 0.020, 0.790), hips_rot=(14.0, -14.0, 0.0),
            spine_rot=(6.0, 8.0, 0.0), head_rot=(0.0, 0.0, 0.0), head_world_lock=True,
            l_foot=v3(0.165, -0.200, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=0.0,
            r_foot=v3(-0.170, 0.260, 0.050), r_foot_yaw=-24.0, r_foot_pitch=30.0,
            l_knee_pole=nv(0.12, -1.0, 0.10), r_knee_pole=nv(-0.30, -0.95, 0.10), toe_flat=False,
            **arms,
        )
    return P(spec, **ov) if ov else spec


def build_getup(
    rig: RigInfo,
    variant: str,
    facing: str,
    total_frames: int,
    end_pose: dict,
    robe: bool,
) -> Tuple[Frames, dict]:
    """Get-up from face-down ('front') or face-up ('back') with film-reference staging.

    Jedi: quick Force-assisted spring (floaty rise, hips lead, saber snaps to guard).
    Trooper: heavier armored push (longer kneel hold, rifle re-indexed into two hands).
    """
    T = float(total_frames)
    heavy = variant != "jedi"
    if facing == "front":
        p0 = ground_pose(variant, "prone")
        p1 = ground_pose(variant, "pushup")
        p2 = ground_pose(variant, "tuck_front")
        stage_fr = (0.05, 0.24, 0.46, 0.66, 0.82) if heavy else (0.04, 0.22, 0.42, 0.60, 0.78)
    else:
        p0 = ground_pose(variant, "supine")
        p1 = ground_pose(variant, "sit")
        p2 = ground_pose(variant, "tuck_back")
        stage_fr = (0.05, 0.24, 0.46, 0.66, 0.82) if heavy else (0.04, 0.20, 0.42, 0.60, 0.78)
    p3 = ground_pose(variant, "rise")
    p4 = P(end_pose, hips_pos=end_pose["hips_pos"] + v3(0.0, 0.0, -0.030 if heavy else 0.012))
    p4["hips_rot"] = add3(end_pose["hips_rot"], (2.0, 0.0, 0.0))

    f_hold, f1, f2, f3, f4 = (int(round(x * T)) for x in stage_fr)
    keys = [
        (0, p0, "linear", 0.0),
        (max(1, f_hold), p0, "linear", 0.0),
        (f1, p1, "smooth", 0.0),
        (f2, p2, "smooth", 0.0),
        (f3, p3, "ease_out" if not heavy else "smooth", 0.0),
        (f4, p4, "smooth", 0.0),
        (total_frames, end_pose, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=robe, ground="body_floor", wind_back=6.0 if robe else 0.0)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(f3 / 60.0, 3)}


# ---------------------------------------------------------------------------
# Jedi reaction builders (parry recoil, heavy stagger, guard break, clash break)
# ---------------------------------------------------------------------------
def build_parry_recoil(rig: RigInfo, side: str, total_frames: int = 30) -> Tuple[Frames, dict]:
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]
    if side == "L":
        bd_i, bd_m = nv(0.80, -0.22, 0.56), nv(0.86, 0.06, 0.50)
        hilt_i, hilt_m = v3(0.130, -0.290, 1.220), v3(0.190, -0.230, 1.190)
        sp_i, sp_m = (-3.0, 29.0, 7.0), (-6.0, 34.0, 9.0)
        hr_i, hr_m = (-1.0, -14.0, 3.0), (-2.0, -11.0, 4.0)
        hd_i, hd_m = (-5.0, 16.0, 5.0), (-7.0, 20.0, 7.0)
        extra = dict(r_foot_pitch=14.0)
        roll = 20.0
        poles = dict(r_elbow_pole=nv(-0.55, 0.15, -0.82), l_elbow_pole=nv(0.85, 0.30, -0.43))
    else:
        bd_i, bd_m = nv(-0.70, -0.30, 0.65), nv(-0.80, -0.02, 0.60)
        hilt_i, hilt_m = v3(-0.320, -0.240, 1.240), v3(-0.370, -0.190, 1.210)
        sp_i, sp_m = (-3.0, -4.0, -7.0), (-6.0, -8.0, -9.0)
        hr_i, hr_m = (-1.0, -34.0, -3.0), (-2.0, -38.0, -4.0)
        hd_i, hd_m = (-5.0, -14.0, -5.0), (-7.0, -18.0, -7.0)
        extra = dict(l_foot_pitch=12.0)
        roll = -20.0
        poles = dict(r_elbow_pole=nv(-0.88, 0.35, -0.32), l_elbow_pole=nv(0.45, -0.20, -0.87))
    p_imp = P(
        G, hips_pos=v3(0.010, 0.030, 0.930), hips_rot=hr_i, spine_rot=sp_i, head_rot=hd_i,
        hilt_pos=hilt_i, blade_dir=bd_i, hilt_palm_hint=palm_for(bd_i, gb, gp, roll_deg=roll),
        shrug=0.26, **poles, **extra,
    )
    p_max = P(
        p_imp, hips_pos=v3(0.012, 0.045, 0.920), hips_rot=hr_m, spine_rot=sp_m, head_rot=hd_m,
        hilt_pos=hilt_m, blade_dir=bd_m, hilt_palm_hint=palm_for(bd_m, gb, gp, roll_deg=roll),
    )
    p_reg = blend_specs(p_max, G, 0.60)
    keys = [
        (0, G, "linear", 0.0),
        (4, p_imp, "snap_attack", 0.0),
        (11, p_max, "ease_out", 0.0),
        (20, p_reg, "smooth", 0.0),
        (total_frames, G, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, wind_back=6.0)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(4 / 60.0, 3)}


def _flung_1h(hilt: Vector, blade: Vector, l_hand: Vector, l_palm: Vector, gb: Vector, gp: Vector, roll: float = 0.0) -> dict:
    return dict(
        arm_mode="saber_1h",
        hilt_pos=hilt, blade_dir=safe_norm(blade), hilt_palm_hint=palm_for(blade, gb, gp, roll_deg=roll),
        l_hand_pos=l_hand, l_hand_grip=nv(0.0, 0.0, 1.0), l_hand_palm=safe_norm(l_palm),
        r_elbow_pole=nv(-0.80, 0.20, -0.56), l_elbow_pole=nv(0.80, 0.20, -0.56),
        r_fingers="grip_saber", l_fingers="force_open",
    )


def build_jedi_stagger_heavy(rig: RigInfo, total_frames: int = 69) -> Tuple[Frames, dict]:
    """1.15 s heavy stagger: whiplash impact, two catch steps back, hunched recovery with a living
    breathing / sway tail so a 1.25 s parry stun never freezes on a static pose."""
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]
    lf, rf = G["l_foot"], G["r_foot"]
    p_imp = P(
        G, hips_pos=v3(0.010, 0.050, 0.935), hips_rot=(-7.0, -26.0, 1.0), spine_rot=(-15.0, 8.0, 2.0),
        head_rot=(-17.0, 4.0, 2.0),
        **_flung_1h(v3(-0.360, 0.000, 1.400), v3(-0.38, 0.42, 0.82), v3(0.440, 0.040, 1.120), v3(0.0, -0.9, 0.3), gb, gp),
        shrug=0.36,
    )
    p_r_lift = P(p_imp, hips_pos=v3(0.010, 0.080, 0.915), r_foot=rf + v3(-0.010, 0.120, 0.085), r_foot_pitch=18.0)
    p_r_plant = P(
        p_imp, hips_pos=v3(0.008, 0.100, 0.885), hips_rot=(-2.0, -26.0, 0.0), spine_rot=(-6.0, 10.0, 0.0),
        head_rot=(-6.0, 2.0, 0.0), r_foot=rf + v3(-0.020, 0.180, 0.0), r_foot_pitch=0.0,
        **_flung_1h(v3(-0.330, -0.120, 1.240), v3(-0.10, 0.10, 0.99), v3(0.380, -0.080, 1.020), v3(0.0, -0.9, -0.3), gb, gp),
        shrug=0.24,
    )
    p_l_lift = P(p_r_plant, l_foot=lf + v3(0.0, 0.080, 0.070), l_foot_pitch=10.0, hips_pos=v3(0.006, 0.110, 0.880))
    p_l_plant = P(
        G, hips_pos=v3(0.004, 0.105, 0.860), hips_rot=(10.0, -24.0, -1.0), spine_rot=(14.0, 10.0, 0.0),
        head_rot=(4.0, 2.0, 0.0), l_foot=lf + v3(0.0, 0.130, 0.0), r_foot=rf + v3(-0.020, 0.180, 0.0),
        hilt_pos=v3(-0.090, -0.280, 0.980), blade_dir=nv(0.22, -0.78, 0.58),
        hilt_palm_hint=palm_for(nv(0.22, -0.78, 0.58), gb, gp), shrug=0.10,
    )
    # Living tail: heaving breaths + lateral sway while the guard slowly re-rises (never static)
    p_t1 = P(p_l_plant, hips_pos=v3(0.020, 0.100, 0.872), hips_rot=(8.0, -22.0, -2.0), spine_rot=(11.0, 12.0, 1.5),
             hilt_pos=v3(-0.080, -0.300, 1.010), head_rot=(2.0, 5.0, 1.0))
    p_t2 = P(p_l_plant, hips_pos=v3(-0.010, 0.095, 0.880), hips_rot=(7.0, -25.0, 1.0), spine_rot=(9.0, 9.0, -1.0),
             hilt_pos=v3(-0.090, -0.310, 1.050), blade_dir=nv(0.20, -0.70, 0.68),
             hilt_palm_hint=palm_for(nv(0.20, -0.70, 0.68), gb, gp), head_rot=(0.0, -1.0, -1.0))
    p_end = P(G, hips_pos=v3(0.006, 0.095, 0.915), l_foot=lf + v3(0.0, 0.130, 0.0), r_foot=rf + v3(-0.020, 0.180, 0.0),
              hips_rot=(5.0, -24.0, -0.6), spine_rot=(6.0, 12.0, 0.5))
    T = total_frames
    keys = [
        (0, G, "linear", 0.0),
        (5, p_imp, "snap_attack", 0.0),
        (9, p_r_lift, "ease_out", 0.0),
        (15, p_r_plant, "smooth", 0.0),
        (22, p_l_lift, "smooth", 0.0),
        (29, p_l_plant, "smooth", 0.0),
        (int(T * 0.62), p_t1, "smooth", 0.0),
        (int(T * 0.80), p_t2, "smooth", 0.0),
        (T, p_end, "smooth", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, wind_back=8.0)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(5 / 60.0, 3), "root_offset_m": [0.0, 0.095]}


def build_jedi_guard_break(rig: RigInfo, total_frames: int = 57) -> Tuple[Frames, dict]:
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]
    lf, rf = G["l_foot"], G["r_foot"]
    p_imp = P(
        G, hips_pos=v3(0.008, 0.050, 0.925), hips_rot=(-6.0, -22.0, 0.0), spine_rot=(-17.0, 2.0, 0.0),
        head_rot=(-13.0, 0.0, 0.0),
        **_flung_1h(v3(-0.500, 0.060, 1.450), v3(-0.55, 0.32, 0.77), v3(0.530, 0.020, 1.180), v3(0.2, -0.9, 0.3), gb, gp),
        shrug=0.40,
    )
    p_r_lift = P(p_imp, r_foot=rf + v3(-0.010, 0.100, 0.080), r_foot_pitch=16.0, hips_pos=v3(0.008, 0.075, 0.910))
    p_r_plant = P(p_imp, r_foot=rf + v3(-0.020, 0.170, 0.0), hips_pos=v3(0.006, 0.100, 0.900),
                  spine_rot=(-12.0, 4.0, 0.0), head_rot=(-9.0, 0.0, 0.0))
    p_l_lift = P(p_r_plant, l_foot=lf + v3(0.0, 0.070, 0.065), l_foot_pitch=10.0)
    p_l_plant = P(
        p_r_plant, l_foot=lf + v3(0.0, 0.120, 0.0), hips_pos=v3(0.004, 0.110, 0.895), spine_rot=(-6.0, 6.0, 0.0),
        **_flung_1h(v3(-0.420, -0.040, 1.200), v3(-0.35, 0.05, 0.94), v3(0.430, -0.100, 1.000), v3(0.0, -0.9, -0.2), gb, gp),
        shrug=0.22,
    )
    p_end = P(
        G, hips_pos=v3(0.004, 0.100, 0.905), l_foot=lf + v3(0.0, 0.120, 0.0), r_foot=rf + v3(-0.020, 0.170, 0.0),
        hilt_pos=v3(-0.110, -0.300, 1.010), blade_dir=nv(0.20, -0.80, 0.57),
        hilt_palm_hint=palm_for(nv(0.20, -0.80, 0.57), gb, gp), spine_rot=(6.0, 11.0, 0.5),
    )
    keys = [
        (0, G, "linear", 0.0),
        (5, p_imp, "snap_attack", 0.0),
        (12, p_r_lift, "ease_out", 0.0),
        (18, p_r_plant, "smooth", 0.0),
        (26, p_l_lift, "smooth", 0.0),
        (33, p_l_plant, "smooth", 0.0),
        (total_frames, p_end, "smoother", 0.0),
    ]
    frames = keyframed(rig, keys, robe=True, wind_back=8.0)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(5 / 60.0, 3), "root_offset_m": [0.0, 0.10]}


def build_jedi_clash_break(rig: RigInfo, win: bool, total_frames: int = 27) -> Tuple[Frames, dict]:
    L = jedi_lock_pose()
    G = jedi_guard_pose()
    gb, gp = G["blade_dir"], G["hilt_palm_hint"]
    if win:
        bd_d = nv(0.45, -0.62, 0.64)
        p_drive = P(L, hips_pos=v3(0.010, -0.075, 0.880), hips_rot=(12.0, -14.0, -1.0), spine_rot=(14.0, 14.0, 0.0),
                    hilt_pos=v3(0.000, -0.590, 1.280), blade_dir=bd_d, hilt_palm_hint=palm_for(bd_d, gb, gp, -10.0),
                    r_foot_pitch=24.0, shrug=0.34)
        bd_s = nv(0.84, -0.40, -0.37)
        p_shove = P(L, hips_pos=v3(0.012, -0.070, 0.885), hips_rot=(10.0, -4.0, -2.0), spine_rot=(12.0, 26.0, -3.0),
                    hilt_pos=v3(0.150, -0.580, 1.050), blade_dir=bd_s, hilt_palm_hint=palm_for(bd_s, gb, gp, -25.0),
                    r_foot_pitch=18.0, head_rot=(4.0, 8.0, 0.0), shrug=0.26)
        p_follow = blend_specs(p_shove, G, 0.45)
        keys = [(0, L, "linear", 0.0), (5, p_drive, "smooth", 0.0), (11, p_shove, "snap_attack", 0.14),
                (18, p_follow, "ease_out", 0.0), (total_frames, P(G, l_foot=L["l_foot"].copy(), r_foot=L["r_foot"].copy(), r_foot_yaw=L["r_foot_yaw"], hips_pos=v3(0.008, -0.045, 0.930)), "smoother", 0.0)]
        frames = keyframed(rig, keys, robe=True, wind_back=10.0)
        return frames, {"loop": False, "hit_window": [0.10, 0.25], "apex_sec": round(11 / 60.0, 3)}

    bd_p = nv(0.35, -0.30, 0.89)
    p_push = P(L, hips_pos=v3(0.008, 0.045, 0.925), hips_rot=(-2.0, -22.0, 1.0), spine_rot=(-10.0, 10.0, -4.0),
               head_rot=(-10.0, 0.0, 0.0), hilt_pos=v3(-0.100, -0.300, 1.400), blade_dir=bd_p,
               hilt_palm_hint=palm_for(bd_p, gb, gp, 0.0), shrug=0.36)
    rf = L["r_foot"]
    p_r_lift = P(p_push, r_foot=rf + v3(-0.005, 0.080, 0.075), r_foot_pitch=16.0, hips_pos=v3(0.008, 0.070, 0.910))
    p_r_plant = P(p_push, r_foot=rf + v3(-0.010, 0.120, 0.0), r_foot_pitch=0.0, hips_pos=v3(0.006, 0.090, 0.895),
                  spine_rot=(-4.0, 11.0, -1.0), head_rot=(-4.0, 0.0, 0.0))
    lf_end = v3(0.160, -0.170, L["l_foot"].z)
    p_l_lift = P(p_r_plant, l_foot=(L["l_foot"] + lf_end) * 0.5 + v3(0.0, 0.0, 0.060), l_foot_pitch=8.0)
    p_end = P(G, hips_pos=v3(0.006, 0.085, 0.935), l_foot=lf_end, r_foot=rf + v3(-0.010, 0.120, 0.0))
    keys = [(0, L, "linear", 0.0), (5, p_push, "snap_attack", 0.0), (9, p_r_lift, "ease_out", 0.0),
            (15, p_r_plant, "smooth", 0.0), (20, p_l_lift, "smooth", 0.0), (total_frames, p_end, "smooth", 0.0)]
    frames = keyframed(rig, keys, robe=True, wind_back=8.0)
    return frames, {"loop": False, "hit_window": None, "apex_sec": round(5 / 60.0, 3), "root_offset_m": [0.0, 0.085]}
