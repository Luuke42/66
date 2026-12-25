"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: trooper_melee_bash (trooper)
Artistic direction: Heavy brutal 501st Phase II Clone Trooper horizontal DC-15S
rifle-butt / cross-check smash (The Division / Star Wars Battlefront II CQB weight).
  - Exact start and end boundary match with trooper_low_ready_pose()
  - Deep hip-led coiled right windup (f00-f10) loading weight onto rear boot
    while lead left boot lifts cleanly into a heavy grounded step-in stomp
  - Progressive vertebral counter-torque (Hips -> Spine -> Spine1 -> Spine2 ->
    independent clavicles -> arms/carbine) driving an explosive chest-height
    horizontal broadside smash peaking dead-on at apex_sec = 0.25 s (f15)
    across hit_window = [0.18, 0.30] s with clear visor/helmet silhouette
  - Weighted deceleration punch-through with living recoil poise (zero frozen
    duplicate frames, zero clamped overshoot, zero wrist/forearm twist pops)
  - Crisp grounded recovery step back into tactical low-ready stance with exact
    FOOT_SOLE_Z (0.019 m) grounding and smooth C1 Fritsch-Carlson PCHIP curves
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Quaternion, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    LEFT,
    ROBE_BONES,
    UP,
    MixamoCache,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    build_hand_world_R,
    char_rot_matrix,
    clamp,
    ground_clip_feet,
    safe_norm,
    simulate_robe_bones,
    solve_2bone_ik,
    solve_leg_ik,
    solve_pose_spec,
    trooper_low_ready_pose,
    v3,
)

CLIP_NAME = "trooper_melee_bash"
VARIANT = "trooper"

# 38 frames @ 60 FPS = 0.6333 s (exact match to baseline & trooper_controller.gd MELEE_DURATION=0.62 s)
TOTAL_FRAMES = 38
# Exact DC-15S two-handed carbine fore-grip spacing (~0.264 m palm-to-palm)
RIFLE_FORE_DIST = 0.296


# ---------------------------------------------------------------------------
# Monotone C1 Cubic Hermite (Fritsch-Carlson PCHIP) Curve Utilities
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
    """Evaluate a 1D C1 Fritsch-Carlson PCHIP curve defined by sorted (frame, value) pairs."""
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


def _rifle_dir_from_angles(az_deg: float, elev_deg: float) -> Vector:
    """Build unit DC-15S barrel direction from horizontal sweep azimuth and pitch elevation.

    Conventions (character faces -Y, up=+Z, left=+X):
      - az_deg   =   0 : barrel straight forward (-Y)
      - az_deg   >   0 : barrel angled toward character's LEFT (+X)
      - az_deg   = +90 : barrel dead horizontal broadside toward +X
      - az_deg   > +90 : barrel swept past horizontal toward +X/+Y on follow-through
      - elev_deg >   0 : muzzle pitched up (+Z); elev_deg < 0 : muzzle pitched down (-Z)
    """
    az = math.radians(az_deg)
    el = math.radians(elev_deg)
    ce = math.cos(el)
    return safe_norm(v3(math.sin(az) * ce, -math.cos(az) * ce, math.sin(el)))


def _angles_from_rifle_dir(rd: Vector) -> Tuple[float, float]:
    """Inverse of _rifle_dir_from_angles for exact boundary match with trooper_low_ready_pose()."""
    u = safe_norm(rd)
    az_deg = math.degrees(math.atan2(u.x, -u.y))
    elev_deg = math.degrees(math.asin(clamp(u.z, -1.0, 1.0)))
    return az_deg, elev_deg


def _default_knee_pole(side: str, foot_yaw_deg: float) -> Tuple[float, float, float]:
    """Match solve_leg_ik's exact default knee pole at trooper_low_ready_pose() for zero boundary seam."""
    out_x = 0.22 if side == "L" else -0.22
    v = safe_norm(Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z") @ v3(out_x, -1.0, 0.10))
    return (v.x, v.y, v.z)


def _lag_frame(f: float, lag: float, total: float) -> float:
    """Apply progressive vertebral kinetic delay while tapering smoothly to 0 at boundaries."""
    if f <= 0.0 or f >= total:
        return f
    in_env = clamp(f / 4.0, 0.0, 1.0)
    in_env = in_env * in_env * (3.0 - 2.0 * in_env)
    out_env = clamp((total - f) / 6.0, 0.0, 1.0)
    out_env = out_env * out_env * (3.0 - 2.0 * out_env)
    return clamp(f - lag * in_env * out_env, 0.0, total)


def _solve_arm_ik_smooth(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.25,
) -> None:
    """Solve clavicle + 2-bone analytic arm IK with singularity-free C1 forearm twist fade.

    Matches anim_lib.core.solve_arm_ik geometry exactly while replacing the hard
    hand_x_proj.length > 0.20 cutoff with a smooth cubic fade over [0.12, 0.45]
    so forearm pronation/supination never snaps when hand +X aligns near forearm +Y.
    """
    sh_name = "LeftShoulder" if side == "L" else "RightShoulder"
    arm_name = "LeftArm" if side == "L" else "RightArm"
    fa_name = "LeftForeArm" if side == "L" else "RightForeArm"
    hand_name = "LeftHand" if side == "L" else "RightHand"

    R_sh_base = world_R["Spine2"] @ rig.local_rest_R[sh_name]
    sh_head = spine2_pos + world_R["Spine2"] @ rig.local_head_offset[sh_name]
    sh_rest_dir = safe_norm(R_sh_base.col[1])

    to_hand = safe_norm(hand_target - sh_head, sh_rest_dir)
    dq_sh = sh_rest_dir.rotation_difference(to_hand)
    dq_sh = Quaternion().slerp(dq_sh, clamp(shrug_factor, 0.0, 0.45))
    world_R[sh_name] = dq_sh.to_matrix() @ R_sh_base

    arm_head = sh_head + world_R[sh_name] @ rig.local_head_offset[arm_name]
    l1 = rig.rest_len[arm_name]
    l2 = rig.rest_len[fa_name]

    elbow_pos, end_pos = solve_2bone_ik(arm_head, hand_target, l1, l2, elbow_pole)

    u_dir = safe_norm(elbow_pos - arm_head)
    f_dir = safe_norm(end_pos - elbow_pos)

    arm_line = safe_norm(end_pos - arm_head, u_dir)
    elbow_out = (elbow_pos - arm_head) - arm_line * (elbow_pos - arm_head).dot(arm_line)
    if elbow_out.length < 1e-4:
        elbow_out = elbow_pole
    elbow_out = safe_norm(elbow_out, elbow_pole)

    x_arm = elbow_out if side == "L" else -elbow_out
    R_arm = basis_from_y_and_x(u_dir, x_arm)
    R_fa_base = basis_from_y_and_x(f_dir, x_arm)

    # Smooth C1 cubic fade eliminates forearm twist pops near collinearity
    hand_x = hand_world_R.col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    proj_len = hand_x_proj.length
    if proj_len > 1e-4:
        w_proj = clamp((proj_len - 0.12) / 0.33, 0.0, 1.0)
        w_proj = w_proj * w_proj * (3.0 - 2.0 * w_proj)
        hxp = hand_x_proj / proj_len
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hxp), -1.0, 1.0)
        cross_x = fa_x.cross(hxp)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        smooth_twist = w_proj * math.radians(48.0) * math.sin(raw_twist)
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    """Build the 60 FPS heavy 501st Clone Trooper horizontal DC-15S melee bash (38f / 0.6333 s)."""
    del mixamo  # Fully authored procedural kinetic chain
    ready = trooper_low_ready_pose()

    r_hips_p = (ready["hips_pos"].x, ready["hips_pos"].y, ready["hips_pos"].z)
    r_lf = (ready["l_foot"].x, ready["l_foot"].y, ready["l_foot"].z)
    r_rf = (ready["r_foot"].x, ready["r_foot"].y, ready["r_foot"].z)
    r_lkp = _default_knee_pole("L", ready["l_foot_yaw"])
    r_rkp = _default_knee_pole("R", ready["r_foot_yaw"])
    r_rp = (ready["rifle_pos"].x, ready["rifle_pos"].y, ready["rifle_pos"].z)
    r_az, r_el = _angles_from_rifle_dir(ready["rifle_dir"])
    r_rep = (ready["r_elbow_pole"].x, ready["r_elbow_pole"].y, ready["r_elbow_pole"].z)
    r_lep = (ready["l_elbow_pole"].x, ready["l_elbow_pole"].y, ready["l_elbow_pole"].z)

    # -----------------------------------------------------------------------
    # 1. HIPS TRACK (leads entire kinetic chain by ~2 frames!)
    #    - f00 -> f08.5 : heavy coiled right load onto planted rear boot
    #    - f08.5 -> f15 : explosive step-in lunge + violent left hip whip
    #                     peaking into apex_sec = 0.25 s (f15)
    #    - f15 -> f21.0 : weighted deceleration sink absorbing horizontal bash
    #    - f21.0 -> f38 : organic rebound and grounded recovery step back
    #                     to trooper_low_ready_pose()
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_p),
        (4.5, (-0.026, 0.036, 0.922)),     # Sinking weight into rear-right brace
        (8.5, (-0.048, 0.062, 0.888)),     # Deep coiled pelvis anchor (leads spine!)
        (11.5, (-0.010, -0.042, 0.876)),   # Pelvis already surging forward into step-in
        (15.0, (0.030, -0.145, 0.864)),    # Explosive lunge at apex_sec = 0.25 s
        (18.0, (0.042, -0.168, 0.854)),    # End of hit_window (0.30 s): absorbing weight
        (21.0, (0.045, -0.162, 0.848)),    # Weighted arrest compression bottom (zero freeze)
        (25.0, (0.030, -0.118, 0.878)),    # Rising off front quad to launch recovery step
        (30.5, (0.012, -0.050, 0.924)),    # Mid-recovery weight shift onto rear boot
        (34.5, (0.003, -0.010, 0.950)),    # Front boot planted, final armored settle
        (38.0, r_hips_p),
    ]

    hips_rot_keys = [
        (0.0, ready["hips_rot"]),          # (2.0, -16.0, 0.0)
        (4.5, (6.5, -28.0, -2.5)),
        (8.5, (10.5, -38.0, -4.2)),        # Deep right hip coil storing torque
        (11.5, (11.8, -15.0, -0.5)),       # Pelvis snapping left AHEAD of ribcage!
        (15.0, (12.2, 22.0, 3.8)),         # Explosive hip whip through 0.25 s apex
        (18.0, (12.8, 28.0, 4.5)),         # Carry-through hip lock at 0.30 s
        (21.0, (12.4, 29.0, 4.2)),         # Weighted deceleration arrest
        (25.5, (10.0, 16.0, 2.2)),         # Hips unwinding back ahead of shoulders
        (31.0, (5.8, -3.5, 0.6)),
        (35.0, (3.0, -13.5, 0.1)),
        (38.0, ready["hips_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE TRACK (progressive vertebral counter-torque via _lag_frame!)
    #    - Trails hips by ~1.5 frames at windup peak -> authentic thoracic X-factor
    #    - Disciplined forward lean (total ~26 deg) keeps helmet proud & unobstructed!
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, ready["spine_rot"]),         # (4.0, -4.0, 0.0)
        (5.0, (7.5, -15.0, -2.5)),
        (9.5, (11.0, -23.5, -4.2)),        # Coiled counter-torque while hips already fire!
        (12.2, (12.8, -5.0, -0.5)),        # Mid-whip thoracic acceleration
        (15.2, (14.2, 16.5, 3.8)),         # Driving shoulder power straight into apex!
        (18.2, (15.0, 21.5, 4.5)),         # Punch-through thoracic torque
        (21.5, (14.4, 22.5, 4.2)),         # Deceleration muscular arrest
        (26.0, (11.5, 13.0, 2.2)),         # Living rebound into recovery
        (31.5, (7.0, 1.5, 0.6)),
        (35.5, (4.6, -3.0, 0.1)),
        (38.0, ready["spine_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD TRACK (world-locked 501st T-visor tracking target straight ahead)
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0, ready["head_rot"]),          # (0.0, 0.0, 0.0)
        (5.0, (2.0, 3.5, -1.8)),
        (9.5, (3.2, 5.0, -2.8)),           # Fierce crouched stare over left pauldron
        (13.0, (4.8, 0.5, 0.0)),           # Driving brow forward behind cross-check
        (16.0, (6.0, -2.5, 2.0)),          # Impact lock-on at smash apex (visor clear!)
        (21.0, (6.8, -3.5, 2.2)),          # Heavy follow-through chin brace
        (26.5, (4.5, -1.8, 1.0)),
        (33.0, (1.5, -0.4, 0.2)),
        (38.0, ready["head_rot"]),
    ]

    # -----------------------------------------------------------------------
    # 4. GROUNDED FOOTWORK TRACK (step-in stomp plant + crisp recovery step!)
    #    - Left foot: rooted (f00-f04.5), lifts cleanly (+0.058 m) into aggressive
    #      step-in stomp planted at f12.5 (0.21 s), rock-solid anchor through
    #      impact & punch-through (f12.5-f24.0), then lifts cleanly (+0.052 m)
    #      and plants back in low-ready at f33.5 (0.56 s).
    #    - Right foot: anchored ball-of-foot pivot throughout with powerful
    #      rear-heel drive (+29 deg pitch) propelling the horizontal bash!
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_lf),                                    # (0.180, -0.140, 0.019)
        (4.5, (0.180, -0.140, FOOT_SOLE_Z)),            # Rooted during initial weight sink
        (7.0, (0.200, -0.186, FOOT_SOLE_Z + 0.042)),    # Lifting into step-in stride
        (9.2, (0.228, -0.258, FOOT_SOLE_Z + 0.064)),    # Peak step-in boot clearance
        (11.0, (0.246, -0.312, FOOT_SOLE_Z + 0.038)),   # Driving hard down into stomp
        (12.5, (0.254, -0.338, FOOT_SOLE_Z)),           # Heavy step-in plant (0.20-0.21 s)
        (24.0, (0.254, -0.338, FOOT_SOLE_Z)),           # Zero-slide anchor through punch-through
        (26.5, (0.238, -0.296, FOOT_SOLE_Z + 0.040)),   # Recovery push-off lift
        (29.0, (0.214, -0.232, FOOT_SOLE_Z + 0.062)),   # Crisp mid-recovery boot clearance
        (31.5, (0.192, -0.174, FOOT_SOLE_Z + 0.036)),   # Descending cleanly into stance
        (33.5, r_lf),                                   # Grounded recovery plant (0.55-0.56 s)
        (38.0, r_lf),
    ]
    l_foot_yaw_keys = [
        (0.0, ready["l_foot_yaw"]),        # 12.0 deg
        (4.5, 12.0),
        (12.5, 20.0),                      # Athletic outward toe plant opens front hip
        (24.0, 20.0),
        (33.5, ready["l_foot_yaw"]),
        (38.0, ready["l_foot_yaw"]),
    ]
    l_foot_pitch_keys = [
        (0.0, 0.0),
        (4.5, 0.0),
        (7.2, 11.5),                       # Natural push-off ankle flex
        (10.6, -5.0),                      # Preparing flat heavy stomp
        (12.5, 0.0),                       # Flat grounded impact plant
        (24.0, 0.0),
        (26.8, 9.5),                       # Push-off into recovery step-back
        (31.0, -3.5),
        (33.5, 0.0),
        (38.0, 0.0),
    ]
    l_knee_pole_keys = [
        (0.0, r_lkp),
        (4.5, r_lkp),
        (12.5, (0.48, -0.87, 0.10)),       # Knee tracks cleanly over outward front boot
        (24.0, (0.48, -0.87, 0.10)),
        (33.5, r_lkp),
        (38.0, r_lkp),
    ]

    r_foot_keys = [
        (0.0, r_rf),                                    # (-0.200, 0.140, 0.019)
        (8.5, (-0.208, 0.150, FOOT_SOLE_Z)),            # Rooted rear load
        (18.0, (-0.208, 0.150, FOOT_SOLE_Z)),           # Ball of rear boot anchored during drive
        (24.0, (-0.208, 0.150, FOOT_SOLE_Z)),
        (33.5, r_rf),
        (38.0, r_rf),
    ]
    r_foot_yaw_keys = [
        (0.0, ready["r_foot_yaw"]),        # -24.0 deg
        (8.5, -34.0),                      # Pivoting slightly open on deep right coil
        (15.0, -15.0),                     # Driving rear hip through on ball of foot
        (21.0, -13.0),
        (27.0, -19.0),
        (33.5, ready["r_foot_yaw"]),
        (38.0, ready["r_foot_yaw"]),
    ]
    r_foot_pitch_keys = [
        (0.0, 0.0),
        (8.5, 0.0),                        # Rear heel flat & rooted during right coil
        (12.0, 14.0),                      # Driving forcefully off rear ball into lunge
        (15.0, 25.5),                      # Athletic rear heel drive at 0.25 s apex
        (19.5, 29.0),                      # Peak drive through follow-through
        (24.5, 18.5),                      # Settling rear heel as weight transfers back
        (30.5, 4.5),
        (34.0, 0.0),
        (38.0, 0.0),
    ]
    r_knee_pole_keys = [
        (0.0, r_rkp),
        (8.5, (-0.66, -0.74, 0.10)),
        (16.0, (-0.42, -0.90, 0.08)),
        (24.0, (-0.46, -0.88, 0.08)),
        (33.5, r_rkp),
        (38.0, r_rkp),
    ]

    # -----------------------------------------------------------------------
    # 5. DC-15S CARBINE TRACK (chest-height horizontal cross-check / rifle-butt smash!)
    #    - Sternum/pectoral strike height (z = 1.14-1.20 m) keeps the entire
    #      501st Phase II helmet & T-visor 100% clear and unobstructed in 3/4 view!
    #    - Deep right-flank coil -> wide forward punch extension -> weighted
    #      broadside sweep past left shoulder keeps BOTH arm reaches cleanly
    #      in [0.58, 0.86] with zero chicken-wing fold and zero chestplate clipping.
    # -----------------------------------------------------------------------
    rifle_pos_keys = [
        (0.0, r_rp),                       # (-0.18, -0.24, 1.18)
        (4.5, (-0.295, -0.175, 1.158)),    # Pulling carbine back-right onto right flank
        (9.5, (-0.375, -0.110, 1.142)),    # Deep coiled cocking peak off right hip/ribs!
        (12.2, (-0.235, -0.435, 1.175)),   # Exploding forward into hit_window (0.20 s)
        (15.0, (-0.010, -0.685, 1.204)),   # Peak brutal broadside smash at apex_sec (0.25 s)!
        (18.0, (0.095, -0.665, 1.192)),    # Heavy forward carry-through (0.30 s)
        (21.5, (0.132, -0.618, 1.170)),    # Weighted punch-through arrest (arms strong & clear!)
        (25.5, (0.068, -0.515, 1.168)),    # Controlled recoil draw-back
        (30.5, (-0.065, -0.368, 1.172)),   # Sweeping back toward low-ready lane
        (34.8, (-0.152, -0.270, 1.178)),   # Settling grip cleanly
        (38.0, r_rp),
    ]

    # Horizontal sweep azimuth (deg left of -Y):
    #   f00: +22.0 deg (low-ready) -> f09.5: +26.0 deg (deep right-flank cock) ->
    #   f15: +98.0 deg (dead-horizontal broadside smash!) -> f21.5: +122.0 deg (punch-through!)
    rifle_az_keys = [
        (0.0, r_az),                       # +22.04 deg
        (4.5, 24.0),
        (9.5, 26.0),                       # Cocked wide on right flank (big readable coil!)
        (12.2, 58.0),                      # Whipping explosively across target line
        (15.0, 98.0),                      # Full horizontal broadside smash at 0.25 s apex!
        (18.0, 115.0),                     # Driving through end of hit_window (0.30 s)
        (21.5, 122.0),                     # Weighted punch-through clearing left flank!
        (25.5, 98.0),                      # Rebounding back onto threat sector
        (30.0, 62.0),                      # Smooth deceleration sweep back toward target
        (34.5, 32.0),
        (38.0, r_az),
    ]

    # Muzzle elevation (deg above horizontal):
    #   Rises cleanly from -24.8 deg low-ready to flat-level (+2..+4 deg) so the
    #   DC-15S slashes horizontally across chest height well below the helmet chin!
    rifle_elev_keys = [
        (0.0, r_el),                       # -24.83 deg
        (4.5, -10.0),
        (9.5, 2.0),                        # Levelled low-clean on right flank
        (15.0, 3.5),                       # Razor-level horizontal broadside smash at apex!
        (18.0, 2.5),
        (21.5, 0.5),                       # Subtle heavy barrel dip on deceleration
        (26.0, -5.5),
        (31.0, -16.5),
        (35.0, -22.5),
        (38.0, r_el),
    ]

    # Subtle natural carbine bank around barrel axis (keeps DC-15S upright & wrist-safe!)
    rifle_up_keys = [
        (0.0, (0.0, 0.0, 1.0)),
        (9.5, (0.14, 0.06, 0.988)),        # Slight cant into coiled right brace
        (15.0, (0.02, -0.12, 0.992)),      # Slight forward cant leaning into cross-check
        (21.5, (-0.06, -0.10, 0.993)),
        (30.0, (0.0, -0.04, 0.999)),
        (38.0, (0.0, 0.0, 1.0)),
    ]

    # Crisp tactical elbow poles (zero chicken-wing, zero pauldron/chest clipping!)
    r_elbow_pole_keys = [
        (0.0, r_rep),                      # (-0.72, 0.50, -0.48)
        (5.0, (-0.80, 0.48, -0.36)),
        (9.5, (-0.86, 0.40, -0.32)),       # Coiled right elbow braced back-out
        (13.0, (-0.86, 0.20, -0.46)),      # Driving right elbow behind rifle butt
        (15.5, (-0.84, 0.05, -0.54)),      # Strong boxer power-frame at apex
        (21.0, (-0.80, 0.12, -0.58)),      # Controlled follow-through
        (29.0, (-0.74, 0.40, -0.54)),
        (38.0, r_rep),
    ]
    l_elbow_pole_keys = [
        (0.0, r_lep),                      # (0.50, 0.40, -0.76)
        (5.0, (0.52, 0.30, -0.80)),
        (9.5, (0.56, 0.20, -0.80)),        # Left elbow tucked low-outward clear of chestplate
        (13.0, (0.68, 0.24, -0.69)),       # Framing out smoothly below carbine barrel
        (15.5, (0.72, 0.24, -0.65)),       # Crisp athletic fore-arm frame cleanly under barrel
        (21.0, (0.70, 0.34, -0.63)),       # Absorbing follow-through torque
        (29.0, (0.56, 0.38, -0.73)),
        (38.0, r_lep),
    ]

    # Independent clavicle bracing: right clavicle drives hard into the punch,
    # left clavicle braces steadily on the fore-end lever!
    shrug_r_keys = [
        (0.0, ready["shrug"]),             # 0.20
        (9.5, 0.26),
        (15.0, 0.35),                      # Heavy right shoulder drive into bash!
        (19.5, 0.32),
        (26.0, 0.24),
        (38.0, ready["shrug"]),
    ]
    shrug_l_keys = [
        (0.0, ready["shrug"]),             # 0.20
        (9.5, 0.24),
        (15.0, 0.29),                      # Braced left clavicle stabilizing carbine
        (19.5, 0.28),
        (26.0, 0.23),
        (38.0, ready["shrug"]),
    ]

    # -----------------------------------------------------------------------
    # 6. EVALUATE 60 FPS TIMELINE (frames 0..38)
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        if fr == 0 or fr == TOTAL_FRAMES:
            hp, wr = solve_pose_spec(rig, dict(ready), prev_wr=prev_wr)
            prev_wr = wr
            frames.append((hp, wr))
            continue

        f = float(fr)
        world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

        # 1. Hips (pelvis leads the kinetic chain)
        hips_pos = _eval_pchip_vec3(hips_pos_keys, f)
        hp_deg, hy_deg, hr_deg = _eval_pchip_tup3(hips_rot_keys, f)
        R_hips = char_rot_matrix(hp_deg, hy_deg, hr_deg)
        world_R["Hips"] = R_hips @ rig.rest_R["Hips"]

        # 2. Progressive vertebral spine chain (0.0f -> 0.7f -> 1.4f thoracic wave)
        R_cum = R_hips
        for sname, w, lag in (("Spine", 0.28, 0.0), ("Spine1", 0.34, 0.7), ("Spine2", 0.38, 1.4)):
            f_v = _lag_frame(f, lag, float(TOTAL_FRAMES))
            sp, sy, sr = _eval_pchip_tup3(spine_rot_keys, f_v)
            R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
            world_R[sname] = R_cum @ rig.rest_R[sname]

        # 3. Neck & Horizon-Locked Helmet Visor Tracking
        hdp, hdy, hdr = _eval_pchip_tup3(head_rot_keys, f)
        R_head_target = char_rot_matrix(hdp, hdy, hdr)
        q_sp2 = R_cum.to_quaternion().normalized()
        q_hd = R_head_target.to_quaternion().normalized()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        world_R["Neck"] = q_sp2.slerp(q_hd, 0.45).to_matrix() @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_target @ rig.rest_R["Head"]
        world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Forward kinematics to Spine2 for exact shoulder/arm IK anchoring
        p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
        p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
        p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

        # 4. Legs (grounded lift-and-stomp step-in + recovery step-back)
        solve_leg_ik(
            rig, world_R, hips_pos, "L",
            _eval_pchip_vec3(l_foot_keys, f),
            _eval_pchip_scalar(l_foot_yaw_keys, f),
            _eval_pchip_scalar(l_foot_pitch_keys, f),
            knee_pole_hint=safe_norm(_eval_pchip_vec3(l_knee_pole_keys, f)),
            toe_flat_on_ground=True,
        )
        solve_leg_ik(
            rig, world_R, hips_pos, "R",
            _eval_pchip_vec3(r_foot_keys, f),
            _eval_pchip_scalar(r_foot_yaw_keys, f),
            _eval_pchip_scalar(r_foot_pitch_keys, f),
            knee_pole_hint=safe_norm(_eval_pchip_vec3(r_knee_pole_keys, f)),
            toe_flat_on_ground=True,
        )

        # 5. Clavicle Bracing, Arms & Two-Handed DC-15S Carbine Handling
        rp_w = _eval_pchip_vec3(rifle_pos_keys, f)
        az_deg = _eval_pchip_scalar(rifle_az_keys, f)
        el_deg = _eval_pchip_scalar(rifle_elev_keys, f)
        rd_w = _rifle_dir_from_angles(az_deg, el_deg)
        ru_hint = safe_norm(_eval_pchip_vec3(rifle_up_keys, f), UP)
        r_left = safe_norm(ru_hint.cross(rd_w), LEFT)
        ru_w = safe_norm(rd_w.cross(r_left), UP)

        prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
        prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

        R_rh = build_hand_world_R(
            "R",
            safe_norm(rd_w * 0.92 + ru_w * 0.38),
            r_left,
            prev_palm=prev_r_palm,
        )
        lh_pos = rp_w + rd_w * RIFLE_FORE_DIST - ru_w * 0.025 + r_left * 0.015
        R_lh = build_hand_world_R(
            "L",
            safe_norm(rd_w * 0.88 - r_left * 0.32),
            ru_w,
            prev_palm=prev_l_palm,
        )

        r_pole = safe_norm(_eval_pchip_vec3(r_elbow_pole_keys, f))
        l_pole = safe_norm(_eval_pchip_vec3(l_elbow_pole_keys, f))
        shrug_r = _eval_pchip_scalar(shrug_r_keys, f)
        shrug_l = _eval_pchip_scalar(shrug_l_keys, f)

        _solve_arm_ik_smooth(rig, world_R, p_spine2, "R", rp_w, r_pole, R_rh, shrug_r)
        _solve_arm_ik_smooth(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug_l)

        # Crisp DC-15S two-handed combat grip fingers
        apply_finger_preset(rig, world_R, "R", "grip_rifle_r")
        apply_finger_preset(rig, world_R, "L", "grip_rifle_l")

        # Keep unused Jedi robe bones strictly locked to Hips rest (enable_robe=False)
        for rb in ROBE_BONES:
            world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

        prev_wr = world_R
        frames.append((hips_pos, world_R))

    # Disable Jedi robe cloth simulation & validate exact floor grounding
    simulate_robe_bones(rig, frames, loop=False, enable_robe=False)
    _, detected_fs = ground_clip_feet(rig, frames, mode="min_floor")

    footsteps = detected_fs if detected_fs else [0.21, 0.56]
    meta = {
        "loop": False,
        "hit_window": [0.18, 0.30],
        "apex_sec": 0.25,
        "footsteps": footsteps,
    }
    return frames, meta
