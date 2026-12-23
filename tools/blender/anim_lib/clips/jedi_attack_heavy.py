"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_attack_heavy (jedi)
Artistic direction: Overhead Ghost of Tsushima / Jedi: Survivor power cleave.
  - Deep coiled Jodan-no-kamae gather with weight loaded onto rear leg, open
    skyward chest, and wide martial elbow frame keeping gaze and face clear
  - Hip-led kinetic chain: pelvis drives and rotates first while spine holds
    counter-torque, then torso whips and arms/wrists explode along a wide
    circular overhead cleave arc peaking dead-center at apex_sec (0.50 s)
  - Grounded front-foot lift-and-stomp stride into wide athletic impact stance
    with clean front-robe thigh clearance
  - Heavy impact compression, living zanshin tension (zero frozen frames), and
    flowing recovery step back into exact Chudan ready stance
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
    jedi_ready_pose,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_attack_heavy"
VARIANT = "jedi"

TOTAL_FRAMES = 72  # 1.20 s at 60 FPS (matches JediController heavy attack timing)


# ---------------------------------------------------------------------------
# Monotone C1 Cubic Hermite (PCHIP) Curve Utilities
# ---------------------------------------------------------------------------
def _pchip_tangents(ts: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute Fritsch-Carlson monotone C1 cubic Hermite tangents with zero endpoint slopes."""
    n = len(ts)
    if n < 2:
        return [0.0] * n
    hs = [ts[i + 1] - ts[i] for i in range(n - 1)]
    ds = [(ys[i + 1] - ys[i]) / hs[i] for i in range(n - 1)]
    ms = [0.0] * n
    for i in range(1, n - 1):
        d0, d1 = ds[i - 1], ds[i]
        if d0 * d1 <= 0.0:
            ms[i] = 0.0
        else:
            w1 = 2.0 * hs[i] + hs[i - 1]
            w2 = hs[i] + 2.0 * hs[i - 1]
            ms[i] = (w1 + w2) / (w1 / d0 + w2 / d1)
    ms[0] = 0.0
    ms[-1] = 0.0
    return ms


def _eval_pchip_scalar(keys: Sequence[Tuple[float, float]], fr: float) -> float:
    """Evaluate a 1D PCHIP curve defined by sorted (frame, value) pairs."""
    if fr <= keys[0][0]:
        return keys[0][1]
    if fr >= keys[-1][0]:
        return keys[-1][1]
    ts = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_tangents(ts, ys)
    idx = 0
    while idx < len(keys) - 2 and fr > ts[idx + 1]:
        idx += 1
    h = ts[idx + 1] - ts[idx]
    u = clamp((fr - ts[idx]) / h, 0.0, 1.0)
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_vec3(keys: Sequence[Tuple[float, Tuple[float, float, float]]], fr: float) -> Vector:
    """Evaluate a 3D PCHIP curve component-wise into a Vector."""
    kx = [(t, v[0]) for t, v in keys]
    ky = [(t, v[1]) for t, v in keys]
    kz = [(t, v[2]) for t, v in keys]
    return v3(_eval_pchip_scalar(kx, fr), _eval_pchip_scalar(ky, fr), _eval_pchip_scalar(kz, fr))


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], fr: float
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple PCHIP curve component-wise."""
    v = _eval_pchip_vec3(keys, fr)
    return (v.x, v.y, v.z)


def _blade_dir_from_angles(arc_deg: float, lat_deg: float) -> Vector:
    """Construct unit blade direction from overhead cleave pitch arc and lateral bias.

    Conventions (character faces -Y, up=+Z, left=+X):
      - arc_deg =   0 : straight up (+Z)
      - arc_deg <   0 : angled back behind crown (+Y, +Z) during Jodan gather
      - arc_deg = +90 : straight forward (-Y) at cleave apex
      - arc_deg > +90 : angled forward-down (-Y, -Z) at grounded impact arrest
      - lat_deg >   0 : angled toward character's left (+X)
    """
    a = math.radians(arc_deg)
    l = math.radians(lat_deg)
    cl = math.cos(l)
    return safe_norm(v3(math.sin(l), -math.sin(a) * cl, math.cos(a) * cl))


def _angles_from_blade_dir(bd: Vector) -> Tuple[float, float]:
    """Inverse of _blade_dir_from_angles for exact boundary matching with jedi_ready_pose()."""
    u = safe_norm(bd)
    lat_deg = math.degrees(math.asin(clamp(u.x, -1.0, 1.0)))
    arc_deg = math.degrees(math.atan2(-u.y, u.z))
    return arc_deg, lat_deg


def _default_knee_pole(side: str, foot_yaw_deg: float) -> Tuple[float, float, float]:
    """Match solve_leg_ik's exact default knee pole at jedi_ready_pose() for zero boundary seam."""
    out_x = 0.22 if side == "L" else -0.22
    v = safe_norm(Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z") @ v3(out_x, -1.0, 0.10))
    return (v.x, v.y, v.z)


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build the 60 FPS Ghost of Tsushima overhead heavy cleave (72 frames / 1.20 s)."""
    del mixamo  # Fully authored procedural kinetic chain
    ready = jedi_ready_pose()
    r_arc, r_lat = _angles_from_blade_dir(ready["blade_dir"])
    r_hp = (ready["hilt_pos"].x, ready["hilt_pos"].y, ready["hilt_pos"].z)
    r_palm = (ready["hilt_palm_hint"].x, ready["hilt_palm_hint"].y, ready["hilt_palm_hint"].z)
    r_rep = (ready["r_elbow_pole"].x, ready["r_elbow_pole"].y, ready["r_elbow_pole"].z)
    r_lep = (ready["l_elbow_pole"].x, ready["l_elbow_pole"].y, ready["l_elbow_pole"].z)
    r_hips_p = (ready["hips_pos"].x, ready["hips_pos"].y, ready["hips_pos"].z)
    r_lf = (ready["l_foot"].x, ready["l_foot"].y, ready["l_foot"].z)
    r_rf = (ready["r_foot"].x, ready["r_foot"].y, ready["r_foot"].z)
    r_lkp = _default_knee_pole("L", ready["l_foot_yaw"])
    r_rkp = _default_knee_pole("R", ready["r_foot_yaw"])

    # -----------------------------------------------------------------------
    # 1. HIPS TRACK (leads kinetic chain by ~3-4 frames!)
    #    - f0 -> f16: weight loads back-right onto braced rear leg with coil sink
    #    - f16 -> f28: hips surge forward over front stride BEFORE the blade whips
    #    - f28 -> f37: grounded impact compression into wide warrior stance
    #    - f37 -> f48: living zanshin decompression & recoil poise
    #    - f48 -> f72: smooth weight shift back into Chudan ready stance
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_p),
        (8.0, (-0.028, 0.055, 0.915)),
        (16.0, (-0.035, 0.085, 0.905)),   # Rooted rear-leg coil load
        (20.5, (-0.015, 0.030, 0.915)),   # Hips already driving forward while blade peaks!
        (26.0, (0.005, -0.085, 0.880)),   # Forward lunge momentum
        (30.0, (0.014, -0.148, 0.850)),   # Apex cleave stride anchor (0.50 s)
        (33.5, (0.020, -0.175, 0.835)),   # Impact arrival (pelvis driven over wide front base)
        (37.5, (0.022, -0.180, 0.822)),   # Heavy downward impact absorption sink
        (44.0, (0.014, -0.150, 0.844)),   # Living zanshin exhale/rebound
        (53.0, (0.005, -0.092, 0.880)),   # Weight transfer back for recovery step
        (63.0, (0.000, -0.022, 0.925)),   # Front foot plants cleanly
        (72.0, r_hips_p),
    ]

    # Disciplined forward pelvis pitch (<=8.0 deg) keeps front-thigh flexion cleanly inside
    # the RobeFrontL/R clearance envelope while spine drives the deep martial torso crunch!
    hips_rot_keys = [
        (0.0, ready["hips_rot"]),
        (9.0, (-3.5, -21.0, -2.5)),
        (17.0, (-6.5, -26.0, -3.5)),      # Pelvis deeply coiled back-right
        (21.5, (0.0, -14.0, -1.0)),       # Pelvis firing first into forward uncoil!
        (27.0, (5.5, 3.0, 1.5)),
        (30.0, (7.0, 9.5, 2.2)),          # Apex torque drive
        (34.0, (7.8, 13.0, 2.5)),         # Grounded impact torque lock
        (37.5, (8.2, 13.5, 2.4)),         # Impact absorption compression
        (45.0, (7.0, 10.0, 1.6)),         # Zanshin poise
        (56.0, (5.5, -2.0, 0.5)),         # Turning hips back to guard ahead of shoulders
        (66.0, (4.3, -11.5, 0.0)),
        (72.0, ready["hips_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE TRACK (counter-torques during gather, trails hips by ~2 frames)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, ready["spine_rot"]),
        (9.0, (-6.5, -6.0, -2.0)),
        (18.0, (-19.0, -16.0, -4.0)),     # Proud skyward Jodan arch & counter-coil
        (20.5, (-16.5, -15.0, -3.5)),     # Holds brief coiled tension as hips fire!
        (26.0, (5.0, -1.5, 0.6)),         # Explosive thoracic whip
        (29.5, (25.0, 7.0, 2.0)),         # Driving chest power straight through apex
        (33.5, (33.5, 10.5, 2.6)),        # Deep grounded martial torso compression
        (37.5, (35.5, 11.2, 2.4)),        # Secondary impact compression settle
        (45.0, (28.0, 8.5, 1.6)),         # Living zanshin tension rebound
        (55.0, (17.0, 6.5, 0.6)),
        (65.0, (10.0, 6.0, 0.1)),
        (72.0, ready["spine_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD TRACK (world-locked laser gaze on target straight ahead)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0, ready["head_rot"]),
        (11.0, (-1.5, 1.5, -1.0)),
        (19.0, (-4.0, 2.5, -1.5)),        # Chin steady, eyes fierce under raised hilt
        (26.0, (1.5, 0.5, 0.0)),
        (33.0, (6.0, -1.5, 0.5)),         # Locked forward into grounded cleave smash
        (38.0, (7.0, -1.5, 0.5)),
        (46.0, (4.8, -0.5, 0.2)),
        (60.0, (2.5, 0.0, 0.0)),
        (72.0, ready["head_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 4. FOOTWORK TRACK (grounded lift-and-stomp power stride + recovery step!)
    #    - Left foot: rooted during initial load (f0-f13), lifts cleanly during
    #      lunge surge (peak +0.068m at f21.5), stomps heavily at f27-f28.5
    #      (~0.45-0.47s) into wide grounded stance (0.275, -0.305), holds firm
    #      through impact & zanshin, then lifts cleanly back to Chudan (f52-f65).
    #    - Right foot: anchored pivot throughout with strong heel drive on smash.
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_lf),
        (13.5, (0.185, -0.220, FOOT_SOLE_Z)),         # Planted during rear load
        (17.5, (0.212, -0.236, FOOT_SOLE_Z + 0.048)), # Lifting into wide power stride
        (21.5, (0.244, -0.268, FOOT_SOLE_Z + 0.068)), # Peak stride foot clearance
        (25.5, (0.268, -0.295, FOOT_SOLE_Z + 0.036)), # Descending into stomp
        (28.5, (0.275, -0.305, FOOT_SOLE_Z)),         # Wide grounded stomp plant (~0.46s)
        (51.0, (0.275, -0.305, FOOT_SOLE_Z)),         # Rock-solid anchor through arrest
        (55.0, (0.252, -0.284, FOOT_SOLE_Z + 0.032)), # Recovery step lift
        (59.0, (0.220, -0.254, FOOT_SOLE_Z + 0.045)), # Mid-recovery clearance
        (63.0, (0.190, -0.228, FOOT_SOLE_Z + 0.012)), # Setting back into guard
        (66.0, r_lf),                                 # Planted back in Chudan stance
        (72.0, r_lf),
    ]
    l_foot_yaw_keys = [
        (0.0, ready["l_foot_yaw"]),
        (13.5, 12.0),
        (28.5, 20.0),   # Athletic outward toe turn opens hip & clears front robe cleanly!
        (51.0, 20.0),
        (66.0, ready["l_foot_yaw"]),
        (72.0, ready["l_foot_yaw"]),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (13.5, 0.0),
        (17.5, 10.0),   # Natural push-off toe flex
        (23.5, -5.0),   # Preparing flat stomp
        (28.5, 0.0),    # Heavy grounded flat plant
        (51.0, 0.0),
        (56.0, 8.0),
        (62.0, -3.0),
        (66.0, 0.0),
        (72.0, 0.0),
    ]
    l_knee_pole_keys = [
        (0.0, r_lkp),
        (13.5, r_lkp),
        (28.5, (0.52, -0.85, 0.08)),   # Wide outward-tracked athletic warrior knee
        (51.0, (0.52, -0.85, 0.08)),
        (66.0, r_lkp),
        (72.0, r_lkp),
    ]

    r_foot_keys = [
        (0.0, r_rf),
        (11.0, (-0.222, 0.235, FOOT_SOLE_Z)),
        (28.5, (-0.240, 0.245, FOOT_SOLE_Z)),
        (51.0, (-0.240, 0.245, FOOT_SOLE_Z)),
        (65.0, r_rf),
        (72.0, r_rf),
    ]
    r_foot_yaw_keys = [
        (0.0, ready["r_foot_yaw"]),
        (16.0, -32.0),
        (32.0, -22.0),
        (51.0, -24.0),
        (66.0, ready["r_foot_yaw"]),
        (72.0, ready["r_foot_yaw"]),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (16.0, 0.0),    # Rear heel flat & rooted during coil load
        (24.0, 11.0),   # Driving off rear ball of foot into lunge
        (33.5, 25.0),   # Athletic rear-heel drive into smash
        (38.0, 26.0),
        (46.5, 16.0),   # Settling weight smoothly back onto rear heel
        (59.0, 3.0),
        (66.0, 0.0),
        (72.0, 0.0),
    ]
    r_knee_pole_keys = [
        (0.0, r_rkp),
        (16.0, (-0.68, -0.73, 0.10)),
        (33.5, (-0.56, -0.82, 0.08)),
        (52.0, (-0.58, -0.81, 0.08)),
        (66.0, r_rkp),
        (72.0, r_rkp),
    ]

    # -----------------------------------------------------------------------
    # 5. WEAPON / HILT & BLADE TRACK (wide circular arc, dead-on apex at f30 = 0.50s!)
    #    - Keeps rA & lA cleanly inside [0.64, 0.90]: zero straight-arm lock at
    #      Jodan peak and wide powerful forward extension through strike apex!
    #    - High-right Jodan bias + downward-angled outward elbows keep the Jedi's
    #      face clearly framed and readable at the coil apex!
    # -----------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hp),
        (6.5, (-0.12, -0.34, 1.30)),      # Smooth martial gather up front-right
        (13.5, (-0.12, -0.22, 1.58)),     # Rising through high guard (elbows relaxed)
        (20.5, (-0.11, -0.05, 1.75)),     # High coiled Jodan-no-kamae peak
        (24.5, (-0.08, -0.29, 1.71)),     # Wide circular overhead launch
        (28.0, (-0.03, -0.62, 1.42)),     # Accelerating through upper-front sweep
        (30.0, (-0.01, -0.68, 1.15)),     # Full forward cleave extension at apex (0.50 s)!
        (33.5, (0.04, -0.59, 0.87)),      # Heavy grounded impact arrest (end of hit_window!)
        (37.5, (0.05, -0.57, 0.83)),      # Impact compression settle
        (44.0, (0.03, -0.53, 0.88)),      # Taut zanshin poise
        (53.0, (-0.02, -0.46, 0.97)),     # Controlled warrior draw-up
        (63.0, (-0.06, -0.39, 1.08)),     # Rising cleanly into Chudan guard
        (72.0, r_hp),
    ]

    # Overhead cleave angle curve (degrees from +Z, positive = forward/down):
    # - f20.5: poised high Jodan peak (-50 deg behind vertical)
    # - f24.5: ripping forward over the crown (-10 deg -> entering active hit_window 0.40 s)
    # - f28.0: blazing upper cleave (+56 deg)
    # - f30.0: dead-center horizontal strike apex (+96 deg, exact apex_sec = 0.50 s!)
    # - f33.5: heavy grounded impact arrest (+128 deg, exact hit_window end 0.55 s!)
    blade_arc_keys = [
        (0.0, r_arc),     # +59.65 deg (exact jedi_ready_pose)
        (8.5, 16.0),      # Drawing blade smoothly skyward
        (15.0, -34.0),    # Coiling deep behind crown
        (20.5, -50.0),    # Dramatic suspended Jodan peak (trails hips by 4 frames!)
        (24.5, -10.0),    # Accelerating sharply over crown into active hit window
        (28.0, 56.0),     # Blazing upper cleave
        (30.0, 96.0),     # Peak downward cleave velocity dead-on at f30 (0.50 s)!
        (33.5, 128.0),    # Heavy grounded impact arrest at hit_window end
        (37.5, 132.0),    # Heavy blade-tip weight settle
        (44.0, 123.0),    # Living muscular arrest rebound
        (53.0, 100.0),    # Deliberate martial draw-up
        (63.0, 68.0),     # Rising into Chudan threat line
        (72.0, r_arc),    # Exact jedi_ready_pose
    ]
    blade_lat_keys = [
        (0.0, r_lat),     # +18.61 deg (exact jedi_ready_pose)
        (9.5, 10.0),
        (20.5, 5.5),      # Subtle right-shoulder Jodan cant
        (29.0, 0.5),      # Razor-true vertical centerline cleave
        (33.5, 5.0),      # Slight natural left follow-through
        (37.5, 6.2),
        (48.0, 8.5),
        (60.0, 15.5),
        (72.0, r_lat),
    ]

    # Right palm stays cleanly toward character-LEFT (+X), perpendicular to the
    # entire YZ cleave plane -> zero wrist flips or gimbal singularities!
    palm_hint_keys = [
        (0.0, r_palm),
        (9.5, (0.88, 0.08, -0.32)),
        (20.5, (0.95, -0.14, -0.22)),
        (24.5, (0.96, -0.02, -0.22)),
        (29.5, (0.95, 0.08, -0.24)),
        (33.5, (0.92, 0.14, -0.30)),
        (45.0, (0.88, 0.18, -0.34)),
        (60.0, (0.74, 0.28, -0.42)),
        (72.0, r_palm),
    ]

    # Wide martial elbow framing: elbows angle outward & slightly down during Jodan
    # so the sleeves frame the shoulders cleanly without obscuring the face!
    r_elbow_pole_keys = [
        (0.0, r_rep),
        (10.0, (-0.88, 0.14, -0.24)),
        (20.5, (-0.92, -0.16, -0.14)),    # Wide samurai overhead frame
        (24.5, (-0.90, 0.06, -0.22)),
        (29.5, (-0.82, 0.34, -0.38)),
        (33.5, (-0.79, 0.44, -0.40)),
        (46.0, (-0.78, 0.46, -0.38)),
        (60.0, (-0.76, 0.52, -0.36)),
        (72.0, r_rep),
    ]
    l_elbow_pole_keys = [
        (0.0, r_lep),
        (10.0, (0.88, 0.12, -0.26)),
        (20.5, (0.90, -0.22, -0.30)),     # Left elbow stays low enough to keep face visible!
        (24.5, (0.90, 0.02, -0.26)),
        (29.5, (0.82, 0.34, -0.38)),
        (33.5, (0.79, 0.44, -0.40)),
        (46.0, (0.78, 0.46, -0.38)),
        (60.0, (0.76, 0.52, -0.36)),
        (72.0, r_lep),
    ]

    # Clavicle follow-through: elevates smoothly overhead, drives down on impact
    shrug_keys = [
        (0.0, ready["shrug"]),
        (13.0, 0.34),
        (20.5, 0.39),
        (28.0, 0.34),
        (33.5, 0.27),
        (37.5, 0.22),
        (48.0, 0.26),
        (64.0, 0.24),
        (72.0, ready["shrug"]),
    ]

    # -----------------------------------------------------------------------
    # 6. EVALUATE 60 FPS TIMELINE (frames 0..72)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            spec = dict(ready)
        else:
            f = float(fr)
            arc_deg = _eval_pchip_scalar(blade_arc_keys, f)
            lat_deg = _eval_pchip_scalar(blade_lat_keys, f)
            spec = make_pose(
                hips_pos=_eval_pchip_vec3(hips_pos_keys, f),
                hips_rot=_eval_pchip_tup3(hips_rot_keys, f),
                spine_rot=_eval_pchip_tup3(spine_rot_keys, f),
                head_rot=_eval_pchip_tup3(head_rot_keys, f),
                head_world_lock=True,
                l_foot=_eval_pchip_vec3(l_foot_keys, f),
                l_foot_yaw=_eval_pchip_scalar(l_foot_yaw_keys, f),
                l_foot_pitch=_eval_pchip_scalar(l_foot_pitch_keys, f),
                l_knee_pole=safe_norm(_eval_pchip_vec3(l_knee_pole_keys, f)),
                r_foot=_eval_pchip_vec3(r_foot_keys, f),
                r_foot_yaw=_eval_pchip_scalar(r_foot_yaw_keys, f),
                r_foot_pitch=_eval_pchip_scalar(r_foot_pitch_keys, f),
                r_knee_pole=safe_norm(_eval_pchip_vec3(r_knee_pole_keys, f)),
                toe_flat=True,
                arm_mode="saber_2h",
                hilt_pos=_eval_pchip_vec3(hilt_pos_keys, f),
                blade_dir=_blade_dir_from_angles(arc_deg, lat_deg),
                hilt_palm_hint=safe_norm(_eval_pchip_vec3(palm_hint_keys, f)),
                hilt_grip_sep=ready["hilt_grip_sep"],
                r_elbow_pole=safe_norm(_eval_pchip_vec3(r_elbow_pole_keys, f)),
                l_elbow_pole=safe_norm(_eval_pchip_vec3(l_elbow_pole_keys, f)),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers="grip_saber",
            )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Dynamic secondary cloth simulation & strict foot grounding validation
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    footsteps = detected_fs if detected_fs else [0.47]
    meta = {
        "loop": False,
        "hit_window": [0.40, 0.55],
        "apex_sec": 0.50,
        "footsteps": footsteps,
    }
    return frames, meta
