"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_force_push_release (jedi)
Artistic direction: Explosive telekinetic Force Push blast (Ghost of Tsushima /
Force Unleashed / Jedi: Survivor martial weight).
  - Seamless entry from jedi_force_push_coil_pose() into a crisp gathering tuck
    that loads weight onto the rear leg while unweighting the front foot
  - Hip-led kinetic chain: pelvis snaps and drives forward first while spine
    holds elastic counter-torque, then thoracic whip & clavicle protraction
    rocket the left arm and wide open palm (force_open) straight downrange (-Y)
    peaking dead-on at apex_sec (0.20 s)
  - Grounded front-foot lift-and-stomp stride planting just before blast apex
    (~0.18 s) to channel ground reaction force into the telekinetic wave
  - Dramatic right-hand lightsaber counterbalance flared cleanly back-right for
    heroic silhouette clarity and zero cloak clipping
  - Tactile shockwave punch-through and crisp recoil arrest (zero frozen frames)
    with dynamic Force-wave robe clearance, followed by a grounded recovery step
    and seamless two-handed hilt rejoin into exact jedi_ready_pose()
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    FWD,
    RIGHT,
    MixamoCache,
    RigInfo,
    build_hand_world_R,
    clamp,
    ground_clip_feet,
    jedi_force_push_coil_pose,
    jedi_ready_pose,
    lerp,
    make_pose,
    safe_norm,
    simulate_robe_bones,
    slerp_mat3,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_force_push_release"
VARIANT = "jedi"

TOTAL_FRAMES = 46  # 0.7667 s at 60 FPS (+4.5% vs 44 f baseline, apex at f12 = 0.20 s)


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


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    t = clamp((x - edge0) / max(1e-5, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _dir_from_az_el(az_deg: float, el_deg: float) -> Vector:
    """Construct unit world direction from azimuth around +Z (0=-Y fwd, +90=+X left) and elevation."""
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    ce = math.cos(el)
    return safe_norm(v3(math.sin(az) * ce, -math.cos(az) * ce, math.sin(el)))


def _az_el_from_dir(d: Vector) -> Tuple[float, float]:
    """Inverse of _dir_from_az_el for exact boundary pose matching."""
    u = safe_norm(d)
    el_deg = math.degrees(math.asin(clamp(u.z, -1.0, 1.0)))
    az_deg = math.degrees(math.atan2(u.x, -u.y))
    return az_deg, el_deg


def _default_knee_pole(side: str, foot_yaw_deg: float) -> Tuple[float, float, float]:
    """Match solve_leg_ik's default knee pole for zero boundary seam."""
    out_x = 0.22 if side == "L" else -0.22
    v = safe_norm(Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z") @ v3(out_x, -1.0, 0.10))
    return (v.x, v.y, v.z)


def _apply_force_push_robe_clearance(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]]
) -> None:
    """Enforce clean outer cloak clearance over lunged thighs plus Force-blast cloth billow.

    Preserves exact frame 0 (coil) and frame N (ready) robe continuity while ensuring
    zero beige thigh/trouser poke-through during the explosive forward lunge, recoil,
    and recovery step.
    """
    n = len(frames)
    if n < 6:
        return

    robe_keys = ("RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR")
    targets: Dict[str, List[Tuple[float, float]]] = {k: [] for k in robe_keys}

    for i, (_, wr) in enumerate(frames):
        # Smooth envelope vanishes cleanly at f00 and fN while staying fully active through recovery step (f36)
        env_in = _smoothstep(0.0, 4.0, float(i))
        env_out = _smoothstep(0.0, 7.0, float(n - 1 - i))
        env = min(env_in, env_out)

        # Telekinetic blast billow peaks sharply just after apex (f13..f20) then decays smoothly
        blast_wave = _smoothstep(8.0, 13.0, float(i)) * (1.0 - _smoothstep(18.0, 34.0, float(i)))

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]
        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.95)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.95)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.90)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.90)))
        r_back_deg = math.degrees(math.asin(clamp(-r_th.z, 0.0, 0.95)))

        for rb in robe_keys:
            base_R = wr["Hips"] @ rig.local_rest_R[rb]
            rel = base_R.transposed() @ wr[rb]
            e = rel.to_euler("ZYX")
            px = math.degrees(e.x)
            rz = math.degrees(e.z)

            if rb == "RobeFrontL":
                min_px = clamp(-(l_fwd_deg + 25.0), -64.0, -38.0)
                max_rz = clamp(-(l_out_deg + 28.0) - 6.0 * blast_wave, -50.0, -38.0)
                px = lerp(px, min(px, min_px), env)
                rz = lerp(rz, min(rz, max_rz), env)
            elif rb == "RobeFrontR":
                min_px = clamp(-(r_fwd_deg + 20.0), -58.0, -28.0)
                min_rz = clamp((r_out_deg + 26.0) + 6.0 * blast_wave, 32.0, 46.0)
                px = lerp(px, min(px, min_px), env)
                rz = lerp(rz, max(rz, min_rz), env)
            elif rb == "RobeBackL":
                min_px = clamp(10.0 + 22.0 * blast_wave, 4.0, 46.0)
                max_rz = -26.0 - 8.0 * blast_wave
                px = lerp(px, max(px, min_px), env)
                rz = lerp(rz, min(rz, max_rz), env)
            elif rb == "RobeBackR":
                min_px = clamp(max(r_back_deg + 14.0, 12.0 + 24.0 * blast_wave), 6.0, 48.0)
                min_rz = 26.0 + 8.0 * blast_wave
                px = lerp(px, max(px, min_px), env)
                rz = lerp(rz, max(rz, min_rz), env)

            targets[rb].append((px, rz))

    # Bidirectional smoothing pass keeps secondary cloth silk-smooth with zero step spikes
    for rb in robe_keys:
        pts = targets[rb]
        for _ in range(2):
            sm = [pts[0]]
            for i in range(1, n - 1):
                px = 0.25 * pts[i - 1][0] + 0.50 * pts[i][0] + 0.25 * pts[i + 1][0]
                rz = 0.25 * pts[i - 1][1] + 0.50 * pts[i][1] + 0.25 * pts[i + 1][1]
                sm.append((px, rz))
            sm.append(pts[-1])
            pts = sm

        for i, (_, wr) in enumerate(frames):
            px, rz = pts[i]
            R_sway = Matrix.Rotation(math.radians(px), 3, "X") @ Matrix.Rotation(math.radians(rz), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build the 60 FPS explosive telekinetic Force Push release (46 frames / 0.7667 s)."""
    del mixamo  # Fully authored procedural kinetic chain

    fp_coil = jedi_force_push_coil_pose()
    ready = jedi_ready_pose()

    # Exact boundary pose extractions for seamless entry from charge & exit to ready
    c_hips_p = (fp_coil["hips_pos"].x, fp_coil["hips_pos"].y, fp_coil["hips_pos"].z)
    r_hips_p = (ready["hips_pos"].x, ready["hips_pos"].y, ready["hips_pos"].z)
    c_lf = (fp_coil["l_foot"].x, fp_coil["l_foot"].y, fp_coil["l_foot"].z)
    r_lf = (ready["l_foot"].x, ready["l_foot"].y, ready["l_foot"].z)
    c_rf = (fp_coil["r_foot"].x, fp_coil["r_foot"].y, fp_coil["r_foot"].z)
    r_rf = (ready["r_foot"].x, ready["r_foot"].y, ready["r_foot"].z)
    c_lkp = _default_knee_pole("L", fp_coil["l_foot_yaw"])
    r_lkp = _default_knee_pole("L", ready["l_foot_yaw"])
    c_rkp = _default_knee_pole("R", fp_coil["r_foot_yaw"])
    r_rkp = _default_knee_pole("R", ready["r_foot_yaw"])

    c_hp = (fp_coil["hilt_pos"].x, fp_coil["hilt_pos"].y, fp_coil["hilt_pos"].z)
    r_hp = (ready["hilt_pos"].x, ready["hilt_pos"].y, ready["hilt_pos"].z)
    c_az, c_el = _az_el_from_dir(fp_coil["blade_dir"])
    r_az, r_el = _az_el_from_dir(ready["blade_dir"])
    c_palm = (fp_coil["hilt_palm_hint"].x, fp_coil["hilt_palm_hint"].y, fp_coil["hilt_palm_hint"].z)
    r_palm = (ready["hilt_palm_hint"].x, ready["hilt_palm_hint"].y, ready["hilt_palm_hint"].z)
    c_rep = (fp_coil["r_elbow_pole"].x, fp_coil["r_elbow_pole"].y, fp_coil["r_elbow_pole"].z)
    r_rep = (ready["r_elbow_pole"].x, ready["r_elbow_pole"].y, ready["r_elbow_pole"].z)
    c_lep = (fp_coil["l_elbow_pole"].x, fp_coil["l_elbow_pole"].y, fp_coil["l_elbow_pole"].z)
    r_lep = (ready["l_elbow_pole"].x, ready["l_elbow_pole"].y, ready["l_elbow_pole"].z)
    c_lh = (fp_coil["l_hand_pos"].x, fp_coil["l_hand_pos"].y, fp_coil["l_hand_pos"].z)

    # -----------------------------------------------------------------------
    # 1. HIPS TRACK (leads kinetic chain by ~2-3 frames!)
    #    - f00 -> f04.5 : Explosive gather drop back onto braced rear leg
    #    - f04.5 -> f11 : Pelvis snaps & lunges forward BEFORE arm reaches apex
    #    - f11 -> f14.5 : Grounded shockwave absorption sink at blast impact
    #    - f14.5 -> f22 : Crisp recoil kickback & decompression (zero freeze)
    #    - f22 -> f35   : Grounded weight shift back onto rear leg for step
    #    - f35 -> f46   : Flowing zanshin settle into exact ready stance
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, c_hips_p),
        (4.5, (0.032, 0.088, 0.836)),    # Deep rear-loaded compression tuck
        (8.0, (0.004, -0.028, 0.820)),   # Pelvis already firing forward!
        (11.0, (-0.012, -0.136, 0.810)), # Front-foot stomp anchors lunge
        (12.0, (-0.015, -0.155, 0.806)), # Blast apex (0.20 s)
        (14.5, (-0.018, -0.162, 0.794)), # Shockwave recoil compression sink
        (20.5, (-0.008, -0.076, 0.858)), # Tactile recoil kickback & decompression
        (29.0, (-0.004, -0.032, 0.892)), # Weight transfer back for recovery step
        (36.0, (-0.002, -0.012, 0.922)), # Front foot plants in guard
        (46.0, r_hips_p),
    ]

    # Disciplined forward pelvis pitch (<=8.0 deg) & balanced yaw (-15 deg) keep
    # front-thigh flexion cleanly inside RobeFrontL/R while spine drives full torque!
    hips_rot_keys = [
        (0.0, fp_coil["hips_rot"]),      # (10.0, 22.0, 2.0)
        (4.5, (8.0, 28.0, 2.6)),         # Coiled open to the left
        (8.0, (7.0, -1.0, -0.3)),        # Pelvis snaps clockwise FIRST!
        (11.0, (7.5, -13.5, -1.8)),      # Hip torque drives into lunge stomp
        (12.0, (7.8, -15.0, -2.0)),      # Apex torque lock
        (14.5, (8.0, -16.0, -2.2)),      # Blast arrest
        (20.5, (5.8, -11.5, -0.8)),      # Crisp recoil kickback ease
        (30.0, (5.0, -12.0, -0.4)),      # Rebalancing pelvis for guard step
        (38.0, (4.4, -13.5, -0.1)),
        (46.0, ready["hips_rot"]),       # (4.0, -14.0, 0.0)
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE TRACK (elastic counter-torque lag ~2 frames behind hips!)
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, fp_coil["spine_rot"]),     # (8.0, 20.0, 0.0)
        (5.5, (7.0, 27.0, 1.5)),         # Holds peak coil while hips launch!
        (8.0, (9.5, 14.0, 0.5)),         # High oblique counter-torque stretch!
        (10.5, (14.0, -10.0, -1.6)),     # Explosive thoracic whip
        (12.0, (16.5, -21.0, -2.4)),     # Left shoulder driven straight downrange!
        (14.5, (17.5, -23.0, -2.6)),     # Shockwave punch-through
        (20.5, (8.2, -11.0, -0.6)),      # Crisp recoil backlash opens chest
        (30.0, (9.0, -1.5, -0.2)),       # Squaring chest as saber sweeps forward
        (38.0, (8.4, 4.5, 0.0)),
        (46.0, ready["spine_rot"]),      # (8.0, 6.0, 0.0)
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD TRACK (world-locked level gaze straight downrange -Y)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0, fp_coil["head_rot"]),
        (5.5, (1.5, 1.5, 0.8)),
        (12.0, (2.5, -1.0, -0.6)),       # Fierce horizon-locked gaze over blast
        (15.0, (3.2, -1.2, -0.5)),       # Subtle shockwave chin tuck
        (22.0, (1.0, -0.5, 0.0)),        # Recoil lift
        (34.0, (2.2, 0.0, 0.0)),
        (46.0, ready["head_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 4. FOOTWORK TRACK (grounded lift-and-stomp lunge + clean recovery step!)
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0, c_lf),                                  # (0.24, -0.28, FOOT_SOLE_Z)
        (3.5, (0.242, -0.278, FOOT_SOLE_Z + 0.012)),  # Unweighting onto rear leg
        (6.5, (0.248, -0.305, FOOT_SOLE_Z + 0.064)),  # Crisp forward lunge step clearance
        (9.0, (0.254, -0.352, FOOT_SOLE_Z + 0.036)),  # Driving down into stomp
        (11.0, (0.258, -0.372, FOOT_SOLE_Z)),         # Grounded lunge stomp (~0.18 s)
        (24.5, (0.258, -0.372, FOOT_SOLE_Z)),         # Rock-solid anchor through recoil
        (27.5, (0.244, -0.342, FOOT_SOLE_Z + 0.044)), # Lifting for recovery step
        (30.0, (0.218, -0.292, FOOT_SOLE_Z + 0.060)), # Mid-recovery stride clearance
        (33.0, (0.192, -0.244, FOOT_SOLE_Z + 0.022)), # Descending into guard stance
        (35.5, r_lf),                                 # Planted back in Chudan (~0.59 s)
        (46.0, r_lf),
    ]
    l_foot_yaw_keys = [
        (0.0, fp_coil["l_foot_yaw"]),    # 12.0
        (5.5, 15.0),
        (11.0, 21.0),                    # Outward toe turn opens hip & clears front robe
        (24.5, 21.0),
        (35.5, ready["l_foot_yaw"]),     # 12.0
        (46.0, ready["l_foot_yaw"]),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (4.0, 6.0),
        (6.5, 14.0),                     # Natural toe-trail during stride lift
        (9.5, 4.0),
        (11.0, 0.0),                     # Heavy flat stomp plant
        (24.5, 0.0),
        (28.5, 11.0),                    # Clean recovery push-off
        (33.5, 3.0),
        (35.5, 0.0),
        (46.0, 0.0),
    ]
    l_knee_pole_keys = [
        (0.0, c_lkp),
        (5.5, (0.44, -0.89, 0.10)),
        (11.0, (0.54, -0.84, 0.08)),     # Outward warrior knee tracking cleanly outside robe
        (24.5, (0.54, -0.84, 0.08)),
        (30.5, (0.48, -0.87, 0.10)),     # Keeping lifted recovery knee cleanly outside robe
        (36.0, r_lkp),
        (46.0, r_lkp),
    ]

    r_foot_keys = [
        (0.0, c_rf),                     # (-0.22, 0.24, FOOT_SOLE_Z)
        (5.5, (-0.228, 0.252, FOOT_SOLE_Z)),
        (12.0, (-0.232, 0.258, FOOT_SOLE_Z)),
        (24.5, (-0.232, 0.258, FOOT_SOLE_Z)),
        (36.0, r_rf),                    # (-0.20, 0.20, FOOT_SOLE_Z)
        (46.0, r_rf),
    ]
    r_foot_yaw_keys = [
        (0.0, fp_coil["r_foot_yaw"]),    # -30.0
        (5.5, -34.0),
        (12.0, -24.0),                   # Rear foot pivots forward with hip drive
        (24.5, -25.0),
        (36.0, ready["r_foot_yaw"]),     # -28.0
        (46.0, ready["r_foot_yaw"]),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (5.5, 0.0),                      # Rear heel flat & rooted during gather
        (9.0, 12.0),                     # Driving off rear ball into lunge
        (12.0, 26.0),                    # Explosive rear heel drive at blast apex
        (14.5, 29.0),                    # Peak shockwave tension
        (21.5, 16.0),                    # Weight settling back onto rear foot
        (28.5, 2.0),                     # Grounded rear anchor before front step
        (35.5, 0.0),
        (46.0, 0.0),
    ]
    r_knee_pole_keys = [
        (0.0, c_rkp),
        (6.0, (-0.64, -0.76, 0.10)),
        (12.0, (-0.54, -0.83, 0.08)),
        (24.5, (-0.56, -0.82, 0.08)),
        (36.0, r_rkp),
        (46.0, r_rkp),
    ]

    # -----------------------------------------------------------------------
    # 5. LEFT FORCE ARM & PALM TRACK (full downrange -Y extension ~93% reach!)
    #    - Sternum-level palm thrust (z = 1.19) with downward-tracked martial
    #      elbow pole & natural canted open palm (force_open) so the draped
    #      Jedi sleeve falls cleanly UNDER the extended forearm and the splayed
    #      gloved palm reads heroically clear in open air!
    # -----------------------------------------------------------------------
    l_hand_pos_keys = [
        (0.0, c_lh),                     # (0.28, -0.18, 1.32)
        (5.5, (0.26, -0.10, 1.22)),      # Coiled compression beside left ribs
        (8.0, (0.22, -0.35, 1.21)),      # Firing straight out behind hip/torso whip
        (10.5, (0.15, -0.73, 1.22)),     # High-velocity downrange palm strike
        (12.0, (0.11, -0.88, 1.23)),     # Full telekinetic blast extension (0.20 s)!
        (14.5, (0.10, -0.905, 1.235)),   # Shockwave punch-through arrest
        (20.5, (0.18, -0.68, 1.29)),     # Crisp recoil kickback up-and-back!
        (28.5, (0.09, -0.54, 1.24)),     # Wide forward martial arc keeps forearm clear
        (35.0, (-0.04, -0.38, 1.14)),    # Sweeping smoothly down onto lower saber hilt
        (46.0, (-0.12, -0.25, 1.06)),
    ]

    # Natural ~26 deg diagonal palm cant (thumb right-up, pinky left-down, palm dead
    # straight downrange -Y) keeps wrist anatomically relaxed, exposes the splayed
    # gloved palm cleanly past the cuff, and drapes the wide sleeve straight underneath!
    l_hand_grip_keys = [
        (0.0, (RIGHT.x, RIGHT.y, RIGHT.z)),
        (5.5, (-0.96, 0.14, 0.22)),      # Smooth coil cant
        (12.0, (-0.89, 0.00, 0.45)),     # Heroic splayed open-palm blast alignment
        (14.5, (-0.88, -0.04, 0.47)),    # Crisp shockwave extension
        (20.5, (-0.86, -0.08, 0.50)),    # Recoil arrest palm hold (SLERP anchor to 2h catch)
        (46.0, (-0.86, -0.08, 0.50)),
    ]
    l_hand_palm_keys = [
        (0.0, (FWD.x, FWD.y, FWD.z)),    # (0, -1, 0)
        (5.5, (0.10, -0.99, -0.06)),     # Cupped slightly inward during gather
        (10.0, (0.03, -0.99, 0.10)),     # Snapping square downrange
        (12.0, (0.00, -0.97, 0.24)),     # Wide open palm square to blast (-Y)
        (14.5, (-0.02, -0.94, 0.34)),    # Crisp wrist-extension flare on shockwave!
        (20.5, (-0.08, -0.91, 0.41)),    # Recoil arrest palm lift (SLERP anchor to 2h catch)
        (46.0, (-0.08, -0.91, 0.41)),
    ]

    # Downward-aligned martial elbow pole drives structural force straight behind palm
    # and keeps LeftForeArm sleeve drape tucked cleanly underneath the arm!
    l_elbow_pole_keys = [
        (0.0, c_lep),                    # (0.65, 0.70, -0.25)
        (5.5, (0.58, 0.54, -0.61)),      # Dropping elbow under palm line
        (10.0, (0.42, 0.18, -0.89)),     # True martial wing-chun / Jedi strike line!
        (12.0, (0.36, 0.14, -0.92)),     # Clean downward sleeve drape at apex!
        (15.0, (0.36, 0.16, -0.92)),
        (22.0, (0.46, 0.28, -0.84)),
        (30.0, (0.62, 0.42, -0.66)),     # Smooth elbow transition into hilt catch
        (38.0, (0.72, 0.52, -0.46)),
        (46.0, r_lep),                   # (0.75, 0.55, -0.35)
    ]

    # -----------------------------------------------------------------------
    # 6. RIGHT HAND / LIGHTSABER COUNTERBALANCE & SILKY RECOVERY ARC
    #    - Flares heroically out back-right (-X, +Y, -Z) at relaxed ~86% reach
    #      so the glowing blue blade cleanly counterbalances the blast
    #    - Wide, unhurried 22-frame outside-right recovery sweep (f20..f42)
    #      prevents any forearm twist or wrist spike during two-hand rejoin!
    # -----------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, c_hp),                     # (-0.42, 0.06, 0.96)
        (5.5, (-0.43, 0.09, 0.96)),      # Pre-loading right counterweight
        (12.0, (-0.44, 0.08, 0.98)),     # Wide back-right counterbalance (athletic bend!)
        (15.0, (-0.45, 0.09, 0.97)),     # Shockwave counterbalance flare
        (21.0, (-0.42, 0.04, 0.99)),     # Controlled recoil settle
        (28.0, (-0.31, -0.14, 1.03)),    # Sweeping forward outside right hip
        (35.0, (-0.17, -0.30, 1.08)),    # Meeting left hand cleanly on lower hilt
        (41.0, (-0.10, -0.35, 1.11)),    # Rising into zanshin Chudan poise
        (46.0, r_hp),                    # (-0.08, -0.36, 1.12)
    ]

    blade_az_keys = [
        (0.0, c_az),                     # -144.2 deg (exact fp_coil)
        (5.5, -122.0),                   # Opening cleanly outward from behind cloak
        (12.0, -92.0),                   # Dramatic back-right counterbalance silhouette!
        (15.0, -89.0),                   # Shockwave follow-through flare
        (20.5, -82.0),                   # Beginning wide outside-right recovery sweep
        (27.0, -48.0),                   # Sweeping smoothly around outside right
        (33.5, -12.0),                   # Approaching front threat line smoothly
        (40.0, 14.0),                    # Rising cleanly into Chudan angle
        (46.0, r_az),                    # +21.3 deg (exact jedi_ready_pose)
    ]
    blade_el_keys = [
        (0.0, c_el),                     # -27.4 deg (exact fp_coil)
        (5.5, -26.0),
        (12.0, -22.0),                   # Crisp low-right counterbalance angle
        (15.0, -24.0),
        (20.5, -24.0),
        (27.0, -10.0),                   # Rising cleanly outside right knee
        (33.5, 10.0),                    # Lifting steadily into guard
        (40.0, 24.0),
        (46.0, r_el),                    # +28.6 deg (exact jedi_ready_pose)
    ]

    # Smooth orthogonal palm hint keeps RightHand wrist relaxed & singularity-free
    palm_hint_keys = [
        (0.0, c_palm),                   # (0.70, 0.30, -0.65)
        (5.5, (0.58, 0.38, -0.72)),
        (12.0, (0.44, 0.48, -0.76)),
        (20.5, (0.44, 0.50, -0.75)),
        (28.0, (0.50, 0.46, -0.73)),
        (35.0, (0.60, 0.40, -0.60)),
        (46.0, r_palm),                  # (0.65, 0.35, -0.45)
    ]

    r_elbow_pole_keys = [
        (0.0, c_rep),                    # (-0.75, 0.60, 0.15)
        (6.0, (-0.76, 0.58, -0.10)),     # Dropping elbow out of awkward high twist
        (12.0, (-0.76, 0.56, -0.26)),    # Athletic low-right counterbalance elbow
        (22.0, (-0.76, 0.56, -0.28)),
        (34.0, (-0.75, 0.56, -0.34)),
        (46.0, r_rep),                   # (-0.75, 0.55, -0.35)
    ]

    # Clavicle protraction & elevation: surges strongly forward into the blast, relaxes smoothly
    shrug_keys = [
        (0.0, fp_coil["shrug"]),         # 0.30
        (5.5, 0.33),
        (12.0, 0.39),                    # Strong left-clavicle blast protraction
        (15.0, 0.40),
        (22.0, 0.31),
        (34.0, 0.26),
        (46.0, ready["shrug"]),          # 0.24
    ]

    # -----------------------------------------------------------------------
    # 7. EVALUATE 60 FPS TIMELINE (frames 0..46)
    # -----------------------------------------------------------------------
    # Precompute fixed left-hand orientation anchors for hemisphere-safe SLERP
    # from recoil arrest (f20.5) straight onto the exact 2-hand lower-hilt grip (f39)!
    R_lh_recoil_anchor = build_hand_world_R(
        "L",
        safe_norm(_eval_pchip_vec3(l_hand_grip_keys, 20.5)),
        safe_norm(_eval_pchip_vec3(l_hand_palm_keys, 20.5)),
    )
    bd_catch = _dir_from_az_el(
        _eval_pchip_scalar(blade_az_keys, 39.0),
        _eval_pchip_scalar(blade_el_keys, 39.0),
    )
    palm_catch = safe_norm(_eval_pchip_vec3(palm_hint_keys, 39.0))
    R_lh_catch_anchor = build_hand_world_R("L", bd_catch, -palm_catch)

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Dict[str, Matrix] | None = None
    grip_sep = ready["hilt_grip_sep"]

    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0:
            spec = dict(fp_coil)
        elif fr == TOTAL_FRAMES:
            spec = dict(ready)
        else:
            f = float(fr)
            hp_pos = _eval_pchip_vec3(hilt_pos_keys, f)
            bd = _dir_from_az_el(
                _eval_pchip_scalar(blade_az_keys, f),
                _eval_pchip_scalar(blade_el_keys, f),
            )
            p_hint = safe_norm(_eval_pchip_vec3(palm_hint_keys, f))

            # Right hand rigidly owns lightsaber hilt (+X = blade_dir) every frame
            R_rh = build_hand_world_R("R", bd, p_hint)

            # Left hand: independent Force Push palm (f00..f20.5) -> fixed-anchor
            # hemisphere-safe geodesic SLERP (f20.5..f39) -> locked 2-hand hilt (f39..f46)!
            rejoin_pos = _smoothstep(25.0, 38.0, f)
            lh_free_pos = _eval_pchip_vec3(l_hand_pos_keys, f)
            lh_2h_pos = hp_pos - bd * grip_sep
            lh_pos = lh_free_pos.lerp(lh_2h_pos, rejoin_pos)

            if f <= 20.5:
                R_lh = build_hand_world_R(
                    "L",
                    safe_norm(_eval_pchip_vec3(l_hand_grip_keys, f)),
                    safe_norm(_eval_pchip_vec3(l_hand_palm_keys, f)),
                )
            elif f < 39.0:
                R_lh = slerp_mat3(R_lh_recoil_anchor, R_lh_catch_anchor, _smoothstep(20.5, 39.0, f))
            else:
                R_lh = build_hand_world_R("L", bd, -p_hint)

            # Continuous finger transitions: force_claw -> force_open -> grip_saber
            if f < 6.0:
                l_fing = "force_claw"
            elif f < 11.0:
                l_fing = ("force_claw", "force_open", _smoothstep(6.0, 11.0, f))
            elif f < 22.0:
                l_fing = "force_open"
            elif f < 37.0:
                l_fing = ("force_open", "grip_saber", _smoothstep(22.0, 37.0, f))
            else:
                l_fing = "grip_saber"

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
                arm_mode="saber_2h" if rejoin_pos >= 0.999 else "saber_1h",
                hilt_pos=hp_pos,
                blade_dir=bd,
                hilt_palm_hint=p_hint,
                hilt_grip_sep=grip_sep,
                r_elbow_pole=safe_norm(_eval_pchip_vec3(r_elbow_pole_keys, f)),
                l_elbow_pole=safe_norm(_eval_pchip_vec3(l_elbow_pole_keys, f)),
                shrug=_eval_pchip_scalar(shrug_keys, f),
                r_fingers="grip_saber",
                l_fingers=l_fing,
            )
            spec["_override_r_pos"] = hp_pos
            spec["_override_l_pos"] = lh_pos
            spec["_override_r_R"] = R_rh
            spec["_override_l_R"] = R_lh

        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    # Dynamic secondary cloth simulation + lunging thigh clearance + strict foot grounding
    simulate_robe_bones(rig, frames, loop=False, enable_robe=True, wind_back=18.0)
    _apply_force_push_robe_clearance(rig, frames)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    footsteps = detected_fs if detected_fs else [0.18, 0.59]
    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": 0.20,
        "footsteps": footsteps,
    }
    return frames, meta
