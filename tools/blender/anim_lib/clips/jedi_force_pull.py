"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_force_pull (jedi)
Artistic direction: Commanding telekinetic Force Pull yank (Ghost of Tsushima /
Force Unleashed / Jedi: Survivor martial quality).
  - Seamless transition from Chudan two-handed ready stance: left hand releases
    lower hilt and reaches decisively forward along -Y with splayed palm
    (force_open), while right-hand lightsaber sweeps cleanly out-right as a low
    martial counterbalance.
  - Telekinetic snare & elastic X-factor load: fingers hook into force_claw as
    the pelvis ALREADY begins driving back-right ahead of the torso and arm.
  - Hip-led explosive yank (apex_sec = 0.38s): rear right foot plants solidly
    to brace backward momentum, hips drive back-right and whip open, spine
    snaps with counter-torque, and left forearm rips powerfully inward toward
    the front-left chest while right-hand saber rises cleanly into a single-hand
    counter-guard ready to cleave the pulled target.
  - Grounded catch compression, living zanshin tension (zero frozen frames),
    and flowing recovery step & re-grip back into exact jedi_ready_pose().
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple, Union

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

CLIP_NAME = "jedi_force_pull"
VARIANT = "jedi"

TOTAL_FRAMES = 48  # 0.80 s at 60 FPS (+4.3% vs baseline 46f, well within +/-15%)


# ---------------------------------------------------------------------------
# Monotone C1 Cubic Hermite (PCHIP) Curve Utilities
# ---------------------------------------------------------------------------
def _pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute Fritsch-Carlson monotone C1 cubic Hermite slopes with zero boundary velocity."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] > 0.0:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
        else:
            m[i] = 0.0
    m[0] = 0.0
    m[-1] = 0.0
    return m


def _eval_pchip_scalar(keys: Sequence[Tuple[float, float]], f: float) -> float:
    """Evaluate a 1D Fritsch-Carlson monotone cubic Hermite spline at frame f."""
    if f <= keys[0][0]:
        return keys[0][1]
    if f >= keys[-1][0]:
        return keys[-1][1]
    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _pchip_slopes(xs, ys)
    idx = 0
    while idx < len(xs) - 2 and f > xs[idx + 1]:
        idx += 1
    h = max(xs[idx + 1] - xs[idx], 1e-6)
    u = clamp((f - xs[idx]) / h, 0.0, 1.0)
    u2 = u * u
    u3 = u2 * u
    h00 = 2.0 * u3 - 3.0 * u2 + 1.0
    h10 = u3 - 2.0 * u2 + u
    h01 = -2.0 * u3 + 3.0 * u2
    h11 = u3 - u2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_pchip_tup3(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], f: float
) -> Tuple[float, float, float]:
    """Evaluate a 3-tuple curve component-wise using monotone C1 Hermite splines."""
    return (
        _eval_pchip_scalar([(k[0], k[1][0]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][1]) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1][2]) for k in keys], f),
    )


def _eval_pchip_vec(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a 3D Vector curve component-wise using monotone C1 Hermite splines."""
    return v3(
        _eval_pchip_scalar([(k[0], k[1].x) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].y) for k in keys], f),
        _eval_pchip_scalar([(k[0], k[1].z) for k in keys], f),
    )


def _eval_pchip_dir(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth C1 unit-direction arc through normalized direction keys."""
    norm_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_pchip_vec(norm_keys, f))


def _smoothstep(u: float) -> float:
    t = clamp(u, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _default_knee_pole(side: str, foot_yaw_deg: float) -> Vector:
    """Match solve_leg_ik's exact default knee pole at jedi_ready_pose() for zero seam."""
    out_x = 0.22 if side == "L" else -0.22
    return safe_norm(Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z") @ v3(out_x, -1.0, 0.10))


def _left_finger_state(f: float) -> Union[str, Tuple[str, str, float]]:
    """Continuous finger curl timeline: grip_saber -> force_open -> force_claw -> grip_saber."""
    if f <= 0.0 or f >= float(TOTAL_FRAMES):
        return "grip_saber"
    if f < 10.0:
        return ("grip_saber", "force_open", _smoothstep(f / 10.0))
    if f <= 11.5:
        return "force_open"
    if f < 17.5:
        return ("force_open", "force_claw", _smoothstep((f - 11.5) / 6.0))
    if f <= 34.0:
        return "force_claw"
    return ("force_claw", "grip_saber", _smoothstep((f - 34.0) / 14.0))


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build the 60 FPS commanding Jedi Force Pull clip (48 frames / 0.80 s)."""
    del mixamo  # Fully authored procedural kinetic chain
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_l_kp = _default_knee_pole("L", ready["l_foot_yaw"])
    r_r_kp = _default_knee_pole("R", ready["r_foot_yaw"])
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_re_pole = safe_norm(ready["r_elbow_pole"])
    r_le_pole = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # Exact LeftHand world target in jedi_ready_pose() (saber_2h lower-hilt lock)
    r_lh_pos = r_hilt_pos - r_blade_dir * ready["hilt_grip_sep"]
    r_lh_grip = r_blade_dir.copy()
    r_lh_palm = -r_palm.copy()

    # -----------------------------------------------------------------------
    # 1. HIPS TRACK (leads the kinetic chain by ~2-3 frames!)
    #    - f00 -> f10.5: shifts forward-left onto lead leg, coiling pelvis right
    #      (-26 deg yaw) to propel the left shoulder forward into reach
    #    - f10.5 -> f14.5: ALREADY initiates back-right drive while hand snares!
    #    - f14.5 -> f22: explosive drive back-right (-X, +Y) & rooted sink
    #      as pelvis whips open (+28 deg yaw) ahead of torso & left forearm
    #    - f22 -> f27.5: heavy grounded catch compression (zero frozen frames)
    #    - f27.5 -> f33.5: living zanshin rebound & poise
    #    - f33.5 -> f48: smooth weight return to exact Chudan ready stance
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (5.5, v3(0.016, -0.052, 0.916)),
        (10.5, v3(0.024, -0.088, 0.904)),     # Forward reach load (peaks before snare!)
        (14.5, v3(0.002, -0.036, 0.892)),     # Hips already driving back-right as fingers snare
        (18.5, v3(-0.030, 0.044, 0.868)),     # Accelerating rearward weight shift
        (22.0, v3(-0.052, 0.095, 0.852)),     # Rooted back-right yank drive (leads apex f23)
        (27.5, v3(-0.056, 0.106, 0.838)),     # Grounded catch compression settle
        (33.5, v3(-0.036, 0.066, 0.874)),     # Living zanshin decompression
        (41.0, v3(-0.014, 0.022, 0.918)),
        (48.0, r_hips_pos),
    ]
    # Keep pelvis forward pitch disciplined (<= 6.2 deg) so front thighs stay cleanly
    # within the outer wool robe clearance envelope while spine drives torso reach!
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (5.5, (5.2, -20.5, 0.8)),
        (10.5, (6.2, -26.0, 1.5)),            # Coiled right: left hip drives forward
        (14.5, (5.4, -12.0, 0.6)),            # Pelvis firing left-back ahead of spine!
        (18.5, (4.3, 11.5, 1.8)),             # High-velocity pelvic torque sweep
        (22.0, (3.5, 28.0, 2.8)),             # Deep open yank anchor
        (27.5, (3.0, 30.5, 3.2)),             # Catch torque absorption
        (33.5, (3.5, 20.0, 1.8)),             # Controlled zanshin poise
        (41.0, (3.8, -1.0, 0.4)),             # Hips turning back to guard ahead of shoulders
        (48.0, r_hips_rot),
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE TRACK (elastic counter-torque trailing hips by ~1.5-2 frames)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (6.0, (11.5, -5.5, -0.8)),
        (12.0, (15.0, -17.0, -2.0)),          # Expressive reach pitch + left shoulder thrust
        (15.0, (11.5, -12.5, -1.2)),          # Holds elastic X-factor tension as hips fire!
        (19.0, (3.0, 5.5, 1.2)),              # Thoracic whip accelerating into pull
        (23.5, (-5.5, 22.0, 3.4)),            # Powerful chest retraction at yank apex (0.38 s)
        (28.0, (-6.5, 24.5, 3.8)),            # Grounded catch recoil settle
        (34.5, (-1.5, 16.0, 2.0)),            # Living zanshin exhale
        (42.0, (5.0, 8.8, 0.5)),
        (48.0, r_spine_rot),
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD TRACK (world-locked level gaze fixed straight down the pull line)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (12.0, (3.6, 2.2, -0.8)),             # Focused forward stare through reach & snare
        (16.0, (2.6, 1.2, -0.4)),
        (23.0, (-0.8, -2.4, 0.8)),            # Steady chin, commanding eyes tracking pulled target
        (28.0, (-1.5, -2.8, 1.0)),
        (34.5, (0.2, -1.5, 0.4)),
        (42.0, (1.4, -0.3, 0.1)),
        (48.0, r_head_rot),
    ]

    # -----------------------------------------------------------------------
    # 4. GROUNDED FOOTWORK TRACK (min_toe_z = 0.019 m, realistic weight transfer)
    #    - Left foot (lead): crisp low step forward-outward into reach anchor
    #      (0.225, -0.295), stays rock-solid flat through snare, yank & catch,
    #      then glides cleanly back to ready stance.
    #    - Right foot (rear): heel lifts smoothly during forward reach, then
    #      takes a decisive half-step back-outward (peak clearance +0.052 m at
    #      f17.5) and plants heavily at f21.0 (0.35 s) into (-0.260, +0.280) to
    #      brace the full rearward yank force, then recovers smoothly to ready.
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (2.5, r_l_foot),
        (6.0, v3(0.204, -0.258, FOOT_SOLE_Z + 0.022)),  # Crisp low suri-ashi reach glide
        (10.0, v3(0.225, -0.295, FOOT_SOLE_Z)),         # Grounded front brace plant
        (35.0, v3(0.225, -0.295, FOOT_SOLE_Z)),         # Anchored solid through yank & catch
        (39.5, v3(0.205, -0.262, FOOT_SOLE_Z + 0.020)), # Low martial recovery glide
        (44.5, r_l_foot),
        (48.0, r_l_foot),
    ]
    l_foot_yaw_keys = [
        (0.0, ready["l_foot_yaw"]),
        (10.0, 18.0),                         # Athletic outward turn opens hip & clears front robe
        (35.0, 18.0),
        (44.5, ready["l_foot_yaw"]),
        (48.0, ready["l_foot_yaw"]),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (5.5, 4.0),
        (10.0, 0.0),                          # Flat rooted front anchor
        (35.0, 0.0),
        (39.5, 3.5),
        (44.5, 0.0),
        (48.0, 0.0),
    ]
    l_knee_pole_keys = [
        (0.0, r_l_kp),
        (10.0, safe_norm(v3(0.46, -0.88, 0.08))),
        (23.0, safe_norm(v3(0.54, -0.84, 0.08))),       # Wide outward knee tracking keeps skirt clean
        (35.0, safe_norm(v3(0.52, -0.85, 0.08))),
        (44.5, r_l_kp),
        (48.0, r_l_kp),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (12.5, v3(-0.205, 0.205, FOOT_SOLE_Z)),         # Rooted during forward reach
        (15.5, v3(-0.228, 0.236, FOOT_SOLE_Z + 0.042)), # Lifting into braced back-step
        (17.5, v3(-0.246, 0.260, FOOT_SOLE_Z + 0.052)), # Peak rear step clearance
        (19.5, v3(-0.256, 0.274, FOOT_SOLE_Z + 0.018)), # Driving down into brace
        (21.0, v3(-0.260, 0.280, FOOT_SOLE_Z)),         # Heavy rear brace plant (0.35 s!)
        (34.5, v3(-0.260, 0.280, FOOT_SOLE_Z)),         # Solid anchor through catch & zanshin
        (38.5, v3(-0.235, 0.245, FOOT_SOLE_Z + 0.032)), # Clean recovery lift
        (43.5, r_r_foot),                               # Planted back in Chudan stance
        (48.0, r_r_foot),
    ]
    r_foot_yaw_keys = [
        (0.0, ready["r_foot_yaw"]),
        (11.5, -24.0),
        (21.0, -34.0),                        # Opened rear brace foot catches rearward torque
        (34.5, -34.0),
        (43.5, ready["r_foot_yaw"]),
        (48.0, ready["r_foot_yaw"]),
    ]
    # Ease rear foot pitch smoothly through toe-off height threshold (FOOT_SOLE_Z + 0.025 m)
    # so toe transition stays velvety smooth with zero ankle/toe pop!
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (10.5, 11.0),                         # Rear heel lifts naturally as weight leans forward
        (14.5, 7.0),                          # Smooth toe-off ease across lift threshold
        (17.5, 5.0),                          # Level athletic mid-step clearance
        (21.0, 0.0),                          # Flat rooted rear heel catches yank momentum
        (34.5, 0.0),
        (38.5, 7.5),
        (43.5, 0.0),
        (48.0, 0.0),
    ]
    r_knee_pole_keys = [
        (0.0, r_r_kp),
        (11.5, safe_norm(v3(-0.56, -0.82, 0.10))),
        (21.0, safe_norm(v3(-0.68, -0.73, 0.08))),
        (34.5, safe_norm(v3(-0.66, -0.75, 0.08))),
        (43.5, r_r_kp),
        (48.0, r_r_kp),
    ]

    # -----------------------------------------------------------------------
    # 5. RIGHT ARM / LIGHTSABER COUNTERBALANCE TRACK (RightHand +X = blade_dir)
    #    - Sweeps cleanly out-right & low-back during Force Reach/Snare so the
    #      blade frames the right silhouette clearly (tip safely above Z=0)
    #    - Rises smoothly forward-right into a proud one-handed diagonal guard
    #      as the right shoulder counter-rotates forward during the Force Yank
    #    - Palm hint stays continuously in the (+X, -Z) hemisphere -> ZERO flips
    # -----------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (5.5, v3(-0.26, -0.22, 1.05)),
        (11.0, v3(-0.39, -0.02, 1.00)),       # Drawn out-right for reach counterbalance
        (15.0, v3(-0.42, 0.04, 0.99)),        # Coiled low-right flank during snare
        (19.5, v3(-0.38, -0.10, 1.04)),       # Sweeping forward-up with counter-torque
        (23.5, v3(-0.34, -0.20, 1.09)),       # Crisp single-hand guard at yank apex
        (28.0, v3(-0.32, -0.23, 1.11)),       # Poised catch counterbalance
        (34.0, v3(-0.26, -0.27, 1.11)),       # Ready to rejoin left hand
        (41.5, v3(-0.14, -0.33, 1.12)),
        (48.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (5.5, safe_norm(v3(-0.28, -0.84, -0.10))),
        (11.0, safe_norm(v3(-0.60, -0.46, -0.65))),     # Clean low-right back-guard line
        (15.0, safe_norm(v3(-0.66, -0.30, -0.69))),     # Coiled right-flank counterbalance
        (19.5, safe_norm(v3(-0.56, -0.82, 0.06))),      # Wide rising sweep into counter-guard
        (23.5, safe_norm(v3(-0.40, -0.78, 0.48))),      # Lethal forward-up counter-guard!
        (28.0, safe_norm(v3(-0.34, -0.78, 0.53))),      # Settled catch threat line
        (34.0, safe_norm(v3(-0.20, -0.84, 0.50))),
        (41.5, safe_norm(v3(0.09, -0.85, 0.50))),
        (48.0, r_blade_dir),
    ]
    palm_hint_keys = [
        (0.0, r_palm),
        (5.5, safe_norm(v3(0.76, 0.34, -0.55))),
        (11.0, safe_norm(v3(0.74, 0.30, -0.60))),
        (15.0, safe_norm(v3(0.72, 0.28, -0.64))),
        (19.5, safe_norm(v3(0.80, -0.06, -0.58))),
        (23.5, safe_norm(v3(0.86, -0.22, -0.46))),
        (28.0, safe_norm(v3(0.84, -0.18, -0.50))),
        (34.0, safe_norm(v3(0.79, 0.00, -0.54))),
        (41.5, safe_norm(v3(0.71, 0.20, -0.49))),
        (48.0, r_palm),
    ]
    r_elbow_pole_keys = [
        (0.0, r_re_pole),
        (6.0, safe_norm(v3(-0.80, 0.52, -0.30))),
        (12.0, safe_norm(v3(-0.78, 0.56, -0.26))),
        (15.5, safe_norm(v3(-0.76, 0.60, -0.22))),
        (23.5, safe_norm(v3(-0.78, 0.48, -0.40))),
        (28.5, safe_norm(v3(-0.78, 0.48, -0.40))),
        (36.0, safe_norm(v3(-0.76, 0.52, -0.38))),
        (48.0, r_re_pole),
    ]

    # -----------------------------------------------------------------------
    # 6. LEFT ARM / TELEKINETIC FORCE HAND TRACK (trails spine by ~1-2 frames)
    #    - Detaches cleanly from lower hilt -> thrusts forward along -Y to
    #      sternum height (z=1.29m keeps head/face 100% framed & unobstructed!)
    #    - Keeps arm extension strictly <= 0.90 across reach & snare (zero IK
    #      straight-arm clamp pop when the hip-led yank fires!)
    #    - Snaps powerfully inward toward front-left pectoral (0.24, -0.23, 1.23)
    #      at apex f23 with downward-driven elbow along ribs (zero bat-wing!)
    #    - Smooth anatomical forearm pronation/supination (< 15 deg/frame)
    # -----------------------------------------------------------------------
    l_hand_pos_keys = [
        (0.0, r_lh_pos),
        (5.5, v3(0.08, -0.50, 1.19)),         # Clean forward-left launch off hilt
        (11.0, v3(0.14, -0.77, 1.30)),        # Commanding full Force reach along -Y (~0.90 ext)
        (14.5, v3(0.16, -0.68, 1.31)),        # Taut telekinetic snare hook (never clamps!)
        (19.0, v3(0.20, -0.40, 1.27)),        # Explosive forearm whip tearing inward
        (23.0, v3(0.21, -0.12, 1.23)),        # Snapped powerfully inward toward chest (~0.75 ext)!
        (27.5, v3(0.23, -0.07, 1.20)),        # Tight muscular catch & arrest (~0.72 ext)
        (33.5, v3(0.20, -0.17, 1.16)),        # Poised zanshin hold
        (40.5, v3(0.04, -0.25, 1.09)),        # Flowing sweep back toward lower hilt
        (48.0, r_lh_pos),
    ]
    l_hand_grip_keys = [
        (0.0, r_lh_grip),
        (5.5, safe_norm(v3(-0.22, -0.46, 0.86))),
        (11.0, safe_norm(v3(-0.56, -0.06, 0.82))),      # Thumb up-inward, fingers straight -Y
        (15.0, safe_norm(v3(-0.24, 0.08, 0.97))),       # Thumb rotating upright on snare hook
        (19.0, safe_norm(v3(-0.02, 0.18, 0.98))),       # Smooth supination through pull
        (23.0, safe_norm(v3(0.18, 0.24, 0.95))),        # Clawed fist snapped to chest
        (27.5, safe_norm(v3(0.24, 0.26, 0.93))),        # Subtle wrist follow-through curl
        (33.5, safe_norm(v3(0.22, 0.12, 0.97))),
        (40.5, safe_norm(v3(0.28, -0.44, 0.85))),       # Re-aligning cleanly with hilt axis
        (48.0, r_lh_grip),
    ]
    l_hand_palm_keys = [
        (0.0, r_lh_palm),
        (5.5, safe_norm(v3(-0.84, -0.30, -0.18))),
        (11.0, safe_norm(v3(-0.78, -0.18, -0.60))),     # Open palm cupped inward-down toward target
        (15.0, safe_norm(v3(-0.86, 0.34, -0.38))),      # Snare hook rotating palm inward-back
        (19.0, safe_norm(v3(-0.72, 0.64, -0.02))),      # Smooth mid-pull forearm supination
        (23.0, safe_norm(v3(-0.54, 0.78, 0.32))),       # Palm snapped back-inward-up toward chest
        (27.5, safe_norm(v3(-0.48, 0.80, 0.36))),       # Muscular catch follow-through
        (33.5, safe_norm(v3(-0.58, 0.68, 0.45))),
        (40.5, safe_norm(v3(-0.72, 0.08, 0.68))),
        (48.0, r_lh_palm),
    ]
    # Keep left elbow comfortably downward-outward throughout reach and dropped cleanly
    # along the left ribs during the yank so sleeves hang naturally (zero bat-wing!).
    l_elbow_pole_keys = [
        (0.0, r_le_pole),
        (5.5, safe_norm(v3(0.74, 0.42, -0.52))),
        (11.0, safe_norm(v3(0.72, 0.34, -0.60))),       # Clean forward-reach elbow hang
        (15.0, safe_norm(v3(0.70, 0.38, -0.60))),
        (23.0, safe_norm(v3(0.58, 0.46, -0.67))),       # Elbow drives down-back alongside ribs!
        (27.5, safe_norm(v3(0.55, 0.48, -0.68))),
        (34.0, safe_norm(v3(0.62, 0.48, -0.62))),
        (41.0, safe_norm(v3(0.70, 0.52, -0.48))),
        (48.0, r_le_pole),
    ]

    # Clavicle follow-through: protracts cleanly on reach, drives back-down on yank
    shrug_keys = [
        (0.0, r_shrug),
        (6.0, 0.28),
        (11.5, 0.34),                         # Clavicle reaches into Force extension
        (15.5, 0.36),                         # Snare tension peak
        (23.0, 0.28),                         # Shoulders drive down-back into grounded pull
        (28.0, 0.25),                         # Rooted catch
        (36.0, 0.25),
        (48.0, r_shrug),
    ]

    # -----------------------------------------------------------------------
    # 7. EVALUATE 60 FPS TIMELINE (frames 0..48)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None

    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            spec = dict(ready)
        else:
            f = float(fr)
            spec = make_pose(
                hips_pos=_eval_pchip_vec(hips_pos_keys, f),
                hips_rot=_eval_pchip_tup3(hips_rot_keys, f),
                spine_rot=_eval_pchip_tup3(spine_rot_keys, f),
                head_rot=_eval_pchip_tup3(head_rot_keys, f),
                head_world_lock=True,
                l_foot=_eval_pchip_vec(l_foot_keys, f),
                l_foot_yaw=_eval_pchip_scalar(l_foot_yaw_keys, f),
                l_foot_pitch=_eval_pchip_scalar(l_foot_pitch_keys, f),
                l_knee_pole=_eval_pchip_dir(l_knee_pole_keys, f),
                r_foot=_eval_pchip_vec(r_foot_keys, f),
                r_foot_yaw=_eval_pchip_scalar(r_foot_yaw_keys, f),
                r_foot_pitch=_eval_pchip_scalar(r_foot_pitch_keys, f),
                r_knee_pole=_eval_pchip_dir(r_knee_pole_keys, f),
                toe_flat=True,
                arm_mode="saber_1h",
                hilt_pos=_eval_pchip_vec(hilt_pos_keys, f),
                blade_dir=_eval_pchip_dir(blade_dir_keys, f),
                hilt_palm_hint=_eval_pchip_dir(palm_hint_keys, f),
                l_hand_pos=_eval_pchip_vec(l_hand_pos_keys, f),
                l_hand_grip=_eval_pchip_dir(l_hand_grip_keys, f),
                l_hand_palm=_eval_pchip_dir(l_hand_palm_keys, f),
                r_elbow_pole=_eval_pchip_dir(r_elbow_pole_keys, f),
                l_elbow_pole=_eval_pchip_dir(l_elbow_pole_keys, f),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers=_left_finger_state(f),
            )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Dynamic secondary cloth simulation with Force-pull updraft flare for crisp
    # robe skirt clearance over thighs, followed by strict floor grounding check.
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, air_updraft=13.5)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    footsteps = detected_fs if detected_fs else [0.35]
    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.38,
        "footsteps": footsteps,
    }
    return frames, meta
