"""Standalone 60 FPS animation clip module for Order 66: Fall of the Temple.

Clip: jedi_dodge_r (jedi)

AAA Ghost of Tsushima / Jedi: Survivor razor-sharp sidestep evade right (-X):
  - Frame 00 (0.00s): Canonical two-handed Chudan ready stance (seamless blend-in).
  - Frame 01-11 (0.02-0.18s): Explosive hip-led lateral launch right (-X); left
    trail foot drives powerfully off the ball of the foot while the right lead
    foot whips wide right, hips bank into the evade, spine counter-torques to
    keep chest squared down the -Y threat corridor, and the two-handed saber
    slices low-forward across the threat lane.
  - Frame 12-17 (0.20-0.28s): Crisp wide-right catch-plant on the lead right boot
    braking peak lateral velocity; trailing left boot peels cleanly off the deck
    and gathers inward while hips drop into coiled martial absorption and the
    blade rises into a taut elevated Soresu counter-guard over the -Y corridor.
  - Frame 21 (0.35s): Grounded stabilize plant of the trailing left foot, restoring
    an iron-solid double-support combat base.
  - Frame 23-33 (0.38-0.55s): Disciplined samurai gather-step lifting the right
    boot cleanly back into Chudan stance with zero foot skating.
  - Frame 38 (0.63s): Smooth zanshin recovery into exact canonical ready stance.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from mathutils import Matrix, Vector

from anim_lib.core import (
    FOOT_SOLE_Z,
    FPS,
    ROBE_BONES,
    MixamoCache,
    RigInfo,
    clamp,
    ground_clip_feet,
    jedi_ready_pose,
    lerp,
    make_pose,
    safe_norm,
    solve_pose_spec,
    v3,
)

CLIP_NAME = "jedi_dodge_r"
VARIANT = "jedi"

TOTAL_FRAMES = 38  # 0.6333s at 60 FPS (+5.6% vs 36f baseline, well within +/-15%)


# ---------------------------------------------------------------------------
# Monotone-Safe Fritsch-Carlson Cubic Hermite Curve Evaluators (C1 Smooth)
# ---------------------------------------------------------------------------
def _compute_pchip_slopes(xs: Sequence[float], ys: Sequence[float]) -> List[float]:
    """Compute monotone-preserving Hermite slopes (C1 fluid, zero cubic ringing)."""
    n = len(xs)
    if n < 2:
        return [0.0] * n
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    d = [(ys[i + 1] - ys[i]) / max(h[i], 1e-6) for i in range(n - 1)]
    if n == 2:
        return [d[0], d[0]]

    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0.0:
            m[i] = 0.0
        else:
            w1 = 2.0 * h[i] + h[i - 1]
            w2 = h[i] + 2.0 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])

    # Crisp non-popping entry launch & gentle organic recovery settle
    m0 = ((2.0 * h[0] + h[1]) * d[0] - h[0] * d[1]) / max(h[0] + h[1], 1e-6)
    if m0 * d[0] <= 0.0:
        m0 = 0.0
    elif abs(m0) > 2.0 * abs(d[0]):
        m0 = math.copysign(2.0 * abs(d[0]), d[0])
    m[0] = m0 * 0.48

    mn = ((2.0 * h[-1] + h[-2]) * d[-1] - h[-1] * d[-2]) / max(h[-1] + h[-2], 1e-6)
    if mn * d[-1] <= 0.0:
        mn = 0.0
    elif abs(mn) > 2.0 * abs(d[-1]):
        mn = math.copysign(2.0 * abs(d[-1]), d[-1])
    m[-1] = mn * 0.35
    return m


def _eval_scalar_curve(keys: Sequence[Tuple[float, float]], f: float) -> float:
    """Evaluate a 1D Fritsch-Carlson cubic Hermite curve at fractional frame f."""
    if f <= keys[0][0]:
        return keys[0][1]
    if f >= keys[-1][0]:
        return keys[-1][1]

    xs = [k[0] for k in keys]
    ys = [k[1] for k in keys]
    ms = _compute_pchip_slopes(xs, ys)

    idx = 0
    for i in range(len(xs) - 1):
        if xs[i] <= f <= xs[i + 1]:
            idx = i
            break

    h = max(xs[idx + 1] - xs[idx], 1e-6)
    t = clamp((f - xs[idx]) / h, 0.0, 1.0)
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    return h00 * ys[idx] + h10 * h * ms[idx] + h01 * ys[idx + 1] + h11 * h * ms[idx + 1]


def _eval_tuple3_curve(
    keys: Sequence[Tuple[float, Tuple[float, float, float]]], f: float
) -> Tuple[float, float, float]:
    return (
        _eval_scalar_curve([(t, v[0]) for t, v in keys], f),
        _eval_scalar_curve([(t, v[1]) for t, v in keys], f),
        _eval_scalar_curve([(t, v[2]) for t, v in keys], f),
    )


def _eval_vec3_curve(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    return v3(
        _eval_scalar_curve([(t, v.x) for t, v in keys], f),
        _eval_scalar_curve([(t, v.y) for t, v in keys], f),
        _eval_scalar_curve([(t, v.z) for t, v in keys], f),
    )


def _eval_dir_curve(keys: Sequence[Tuple[float, Vector]], f: float) -> Vector:
    """Evaluate a smooth unit-direction curve via component Hermite + normalization."""
    unit_keys = [(t, safe_norm(v)) for t, v in keys]
    return safe_norm(_eval_vec3_curve(unit_keys, f))


# ---------------------------------------------------------------------------
# Smooth Toe Peel-Off & Touchdown Blender (Eliminates ToeBase Threshold Snaps)
# ---------------------------------------------------------------------------
def _apply_smooth_toe_blend(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
    toe_air_alpha: float,
) -> None:
    """SLERP ToeBase smoothly between flat ground contact and airborne foot pitch."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"

    R_flat = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll * 0.5), 3, "Y")
        @ rig.rest_R[toe_name]
    )
    R_air = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(foot_pitch), 3, "X")
        @ rig.rest_R[toe_name]
    )

    if foot_pitch <= 0.0 or toe_air_alpha >= 0.999:
        wr[toe_name] = R_air
    elif toe_air_alpha <= 0.001:
        wr[toe_name] = R_flat
    else:
        q_flat = R_flat.to_quaternion().normalized()
        q_air = R_air.to_quaternion().normalized()
        if q_flat.dot(q_air) < 0.0:
            q_air = -q_air
        wr[toe_name] = q_flat.slerp(q_air, clamp(toe_air_alpha, 0.0, 1.0)).to_matrix()

    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


# ---------------------------------------------------------------------------
# Thigh-Safe Secondary Wool Robe Solver with Aerodynamic Trailing Billow
# ---------------------------------------------------------------------------
def _solve_evade_robe_cloth(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> None:
    """Solve aerodynamic wool robe drape with strict clearance over both thighs.

    - Left panels (RobeFrontL + RobeBackL): co-pitch forward together and billow
      outward (+X, trailing behind the rightward -X evade) with generous lateral
      headroom above the left thigh's abduction angle so linear-blend skinning
      along the outer left seam never collapses inward onto the flexed left knee.
    - Right panels (RobeFrontR + RobeBackR): stay tailored and streamlined over the
      lead right leg, clearing the forward-reaching right thigh cleanly while
      eliminating any protruding corner wing into the direction of travel.
    """
    n = len(frames)
    if n < 2:
        return

    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    hard_bounds: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}

    for i, (_, wr) in enumerate(frames):
        prev_i = max(0, i - 1)
        next_i = min(n - 1, i + 1)
        dt_scale = FPS * (1.0 if next_i == prev_i else 1.0 / (next_i - prev_i))
        vx = (frames[next_i][0].x - frames[prev_i][0].x) * dt_scale
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * dt_scale

        R_hips_inv = wr["Hips"].transposed()
        l_th = R_hips_inv @ wr["LeftUpLeg"].col[1]   # Hips local: +X=Left, +Y=Up, +Z=Fwd(-Y)
        r_th = R_hips_inv @ wr["RightUpLeg"].col[1]

        l_fwd_deg = math.degrees(math.asin(clamp(l_th.z, 0.0, 0.96)))
        r_fwd_deg = math.degrees(math.asin(clamp(r_th.z, 0.0, 0.96)))
        l_out_deg = math.degrees(math.asin(clamp(l_th.x, 0.0, 0.96)))
        r_out_deg = math.degrees(math.asin(clamp(-r_th.x, 0.0, 0.96)))

        # Aerodynamic slipstream billowing the trailing cloak left (+X) during the -X burst
        u = i / float(max(1, n - 1))
        dodge_rush = math.exp(-(((u - 0.30) / 0.19) ** 2))
        trail_drag = clamp(-vx * 4.5 + dodge_rush * 12.0, -3.0, 18.0)
        drop_flare = clamp(-vz * 5.5 + dodge_rush * 4.0, -2.0, 11.0)

        # Left panels (trailing cloak): generous clearance above both forward flexion
        # and lateral abduction (up to -78 deg roll so abducted push-off thigh NEVER pokes through!)
        fl_min_p = clamp(-(l_fwd_deg + 24.0), -68.0, -22.0)
        fl_p = clamp(fl_min_p - drop_flare * 0.25, -70.0, fl_min_p)
        fl_max_r = clamp(-(l_out_deg + 20.0), -76.0, -22.0)
        fl_r = clamp(fl_max_r - trail_drag * 0.45, -80.0, fl_max_r)

        bl_min_p = clamp(-(l_fwd_deg * 0.95 + 16.0), -58.0, -12.0)
        bl_p = clamp(bl_min_p - drop_flare * 0.15, -60.0, bl_min_p)
        bl_max_r = clamp(-(l_out_deg + 22.0), -78.0, -22.0)
        bl_r = clamp(bl_max_r - trail_drag * 0.55, -82.0, bl_max_r)

        # Right panels (lead catch leg): tailored sleek drape clearing forward right thigh
        fr_min_p = clamp(-(r_fwd_deg * 0.92 + 10.5), -48.0, -7.0)
        fr_p = clamp(fr_min_p - drop_flare * 0.16, -50.0, fr_min_p)
        fr_min_r = clamp(r_out_deg * 0.58 + 4.0, 3.0, 22.0)
        fr_r = clamp(fr_min_r + drop_flare * 0.10 - dodge_rush * 2.5, 2.0, 24.0)

        br_p = clamp(-r_fwd_deg * 0.22 + 2.5 + drop_flare * 0.20, -10.0, 14.0)
        br_r = clamp(r_out_deg * 0.38 + 2.0 - dodge_rush * 2.5, -4.0, 16.0)

        raw_targets["RobeFrontL"].append((fl_p, fl_r))
        raw_targets["RobeFrontR"].append((fr_p, fr_r))
        raw_targets["RobeBackL"].append((bl_p, bl_r))
        raw_targets["RobeBackR"].append((br_p, br_r))

        hard_bounds["RobeFrontL"].append((fl_min_p, fl_max_r))
        hard_bounds["RobeFrontR"].append((fr_min_p, fr_min_r))
        hard_bounds["RobeBackL"].append((bl_min_p, bl_max_r))
        hard_bounds["RobeBackR"].append((br_p, br_r))

    alpha_push = 0.72
    alpha_trail = 0.28
    for rb in ROBE_BONES:
        is_left = rb.endswith("L")
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        bnds = hard_bounds[rb]
        cur_p, cur_r = src[0]

        for i, ((tp, tr), (bp, br)) in enumerate(zip(src, bnds)):
            pushing_p = (tp < cur_p) if (is_front or is_left) else (tp > cur_p)
            pushing_r = (tr < cur_r) if is_left else (tr > cur_r)
            cur_p = lerp(cur_p, tp, alpha_push if pushing_p else alpha_trail)
            cur_r = lerp(cur_r, tr, 0.68 if pushing_r else alpha_trail)

            if is_left:
                cur_p = min(cur_p, bp)
                cur_r = min(cur_r, br)
            elif is_front:
                cur_p = min(cur_p, bp)
                cur_r = max(cur_r, br)

            R_sway = (
                Matrix.Rotation(math.radians(cur_p), 3, "X")
                @ Matrix.Rotation(math.radians(cur_r), 3, "Z")
            )
            frames[i][1][rb] = frames[i][1]["Hips"] @ rig.local_rest_R[rb] @ R_sway


def build(rig: RigInfo, mixamo: MixamoCache) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    ready = jedi_ready_pose()

    r_hips_pos = ready["hips_pos"]
    r_hips_rot = ready["hips_rot"]
    r_spine_rot = ready["spine_rot"]
    r_head_rot = ready["head_rot"]
    r_l_foot = ready["l_foot"]
    r_r_foot = ready["r_foot"]
    r_l_yaw = ready["l_foot_yaw"]
    r_r_yaw = ready["r_foot_yaw"]
    r_hilt_pos = ready["hilt_pos"]
    r_blade_dir = safe_norm(ready["blade_dir"])
    r_palm = safe_norm(ready["hilt_palm_hint"])
    r_r_ep = safe_norm(ready["r_elbow_pole"])
    r_l_ep = safe_norm(ready["l_elbow_pole"])
    r_shrug = ready["shrug"]

    # -----------------------------------------------------------------------
    # 1. HIPS — Leads the entire lateral kinetic chain by ~1.5 frames
    #    Explosive drop & launch right (-X), sharp lateral cut into lead boot
    #    touchdown at f11.5, deep coiled catch-plant brake at f15.5, crisp
    #    rebound onto stabilized left boot at f21, smooth zanshin recovery.
    # -----------------------------------------------------------------------
    hips_pos_keys = [
        (0.0, r_hips_pos),
        (4.5, v3(-0.094, -0.024, 0.850)),   # Instant coil & explosive right-ward launch
        (10.5, v3(-0.214, -0.032, 0.810)),  # High-velocity lateral slip entering catch
        (15.5, v3(-0.252, -0.035, 0.794)),  # Peak braking absorption over wide right boot
        (21.5, v3(-0.144, -0.022, 0.848)),  # Rebound onto anchored left stabilize foot
        (28.0, v3(-0.048, -0.008, 0.905)),  # Centering cleanly through gather-step
        (34.5, v3(-0.006, -0.002, 0.935)),  # Final grounded breath into ready
        (38.0, r_hips_pos),
    ]
    hips_rot_keys = [
        (0.0, r_hips_rot),
        (4.5, (10.5, -25.0, -8.2)),         # Pelvis opens & banks cleanly right (-X)
        (10.5, (13.5, -32.0, -11.5)),       # Peak lateral evade drive angle
        (15.5, (12.2, -28.5, -9.2)),        # Catch-plant braking brace & recoil coil
        (21.5, (9.2, -20.5, -4.6)),         # Unwinding right turn into balanced stance
        (28.0, (6.0, -16.2, -1.5)),         # Centering through gather-step
        (34.5, (4.4, -14.4, -0.3)),
        (38.0, r_hips_rot),
    ]

    # -----------------------------------------------------------------------
    # 2. SPINE COUNTER-TORQUE — Trails hips by ~1.5 frames
    #    Strong +yaw / +roll counter-rotation keeps the upper torso squared
    #    commandingly down the -Y threat corridor against the right-cutting hips.
    # -----------------------------------------------------------------------
    spine_rot_keys = [
        (0.0, r_spine_rot),
        (6.0, (11.5, 16.0, 6.2)),           # Elastic X-factor counter-twist at launch
        (12.0, (13.2, 23.0, 8.8)),          # Peak diagonal core separation during slip
        (17.0, (10.2, 19.5, 6.8)),          # Torso springs crisply upright on catch-plant
        (23.0, (9.6, 12.5, 3.4)),           # Controlled unwind into counter-ready guard
        (29.5, (8.6, 8.0, 1.0)),
        (35.5, (8.1, 6.4, 0.2)),
        (38.0, r_spine_rot),
    ]

    # -----------------------------------------------------------------------
    # 3. HEAD — Horizon-level tracking locked fiercely onto -Y threat corridor
    # -----------------------------------------------------------------------
    head_rot_keys = [
        (0.0, r_head_rot),
        (5.5, (2.5, 2.0, 1.2)),
        (12.5, (3.0, 3.0, 1.6)),
        (17.5, (2.2, 2.0, 0.8)),
        (24.0, (2.1, 0.9, 0.3)),
        (32.0, (2.0, 0.2, 0.0)),
        (38.0, r_head_rot),
    ]

    # -----------------------------------------------------------------------
    # 4. GROUNDED FOOTWORK — Zero foot skating, zero floating!
    #    - Left foot: drives explosively off the floor (f00-f10.5), peels cleanly
    #      off the toe and gathers inward (f11-f20), plants solidly at f21.0
    #      (0.350s) to stabilize recovery.
    #    - Right foot: lifts cleanly & shoots wide right (f01.5-f11.0), slams
    #      down into catch-plant at f11.5 (0.192s), locks rock-solid absorbing
    #      braking G-force (f11.5-f22.5), then lifts cleanly for a samurai
    #      gather-step planting at f33.5 (0.558s).
    # -----------------------------------------------------------------------
    l_foot_keys = [
        (0.0, r_l_foot),
        (5.0, v3(0.186, -0.214, FOOT_SOLE_Z)),          # Braced push-off drive
        (10.5, v3(0.190, -0.205, FOOT_SOLE_Z)),         # Explosive ball-of-foot toe-off
        (13.5, v3(0.132, -0.152, FOOT_SOLE_Z + 0.052)), # Trailing peel-off skim closing stance
        (16.5, v3(0.112, -0.154, FOOT_SOLE_Z + 0.056)), # Compact tuck under evading hips
        (19.0, v3(0.146, -0.196, FOOT_SOLE_Z + 0.020)), # Sweeping forward into stabilize plant
        (21.0, v3(0.172, -0.220, FOOT_SOLE_Z)),         # Footstep 2 (0.350s): solid anchor plant
        (28.0, v3(0.177, -0.220, FOOT_SOLE_Z)),         # Locked grounded during right gather-step
        (34.0, r_l_foot),
        (38.0, r_l_foot),
    ]
    l_yaw_keys = [
        (0.0, r_l_yaw),
        (5.0, 14.5),
        (10.5, 17.5),
        (16.0, 14.0),
        (21.0, 12.5),
        (30.0, 12.2),
        (38.0, r_l_yaw),
    ]
    l_pitch_keys = [
        (0.0, 0.0),
        (5.0, 15.0),       # Heel peeling up into lateral drive
        (10.5, 26.5),      # Peak push-off plantarflexion
        (16.0, 18.5),      # Clean airborne trailing clearance
        (19.0, 8.0),
        (21.0, 4.0),       # Crisp ball-of-foot catch
        (24.0, 0.0),       # Rolls flat onto full sole
        (38.0, 0.0),
    ]
    l_roll_keys = [
        (0.0, 0.0),
        (5.0, -5.0),       # Inside-edge lateral push toward -X
        (10.5, -8.0),
        (16.0, -4.5),
        (21.0, -1.5),
        (25.0, 0.0),
        (38.0, 0.0),
    ]
    l_toe_air_keys = [
        (0.0, 0.0),
        (9.5, 0.0),
        (13.5, 1.0),
        (17.0, 1.0),
        (21.0, 0.0),
        (38.0, 0.0),
    ]

    r_foot_keys = [
        (0.0, r_r_foot),
        (2.0, v3(-0.224, 0.172, FOOT_SOLE_Z + 0.014)),  # Crisp unweight launch
        (6.0, v3(-0.372, 0.064, FOOT_SOLE_Z + 0.058)),  # Explosive wide-right reach
        (9.5, v3(-0.470, -0.008, FOOT_SOLE_Z + 0.022)), # Driving down into catch-plant
        (11.5, v3(-0.496, -0.024, FOOT_SOLE_Z)),        # Footstep 1 (0.192s): wide catch-plant!
        (16.5, v3(-0.496, -0.024, FOOT_SOLE_Z)),        # Locked solid absorbing braking impulse
        (22.5, v3(-0.494, -0.020, FOOT_SOLE_Z)),        # Holds solid until left foot anchors
        (25.5, v3(-0.424, 0.044, FOOT_SOLE_Z + 0.036)), # Clean samurai gather lift-off
        (29.0, v3(-0.316, 0.126, FOOT_SOLE_Z + 0.046)), # Smooth mid-gather clearance arc
        (31.8, v3(-0.230, 0.184, FOOT_SOLE_Z + 0.014)), # Controlled descent into ready anchor
        (33.5, r_r_foot),                               # Footstep 3 (0.558s): grounded Chudan base
        (38.0, r_r_foot),
    ]
    r_yaw_keys = [
        (0.0, r_r_yaw),
        (6.0, -39.5),      # Toes point cleanly into right-hand evade lane
        (11.5, -36.5),     # Braced braking angle resisting lateral slip
        (22.5, -36.0),
        (29.0, -31.5),
        (33.5, r_r_yaw),
        (38.0, r_r_yaw),
    ]
    r_pitch_keys = [
        (0.0, 0.0),
        (6.0, 14.0),
        (11.5, 10.5),      # Crisp ball-first catch-plant strike
        (15.0, 0.0),       # Slams flat onto full boot absorbing G-load
        (22.5, 0.0),
        (25.5, 12.0),      # Smooth heel peel into gather-step
        (29.0, 9.5),
        (33.5, 3.0),
        (36.0, 0.0),
        (38.0, 0.0),
    ]
    r_roll_keys = [
        (0.0, 0.0),
        (6.0, -6.5),       # Banking smoothly into rightward reach
        (11.5, -4.5),      # Outside-edge braking bite
        (15.5, 0.0),
        (22.5, 0.0),
        (29.0, 3.5),
        (33.5, 0.0),
        (38.0, 0.0),
    ]
    r_toe_air_keys = [
        (0.0, 0.0),
        (4.5, 1.0),
        (8.0, 1.0),
        (12.0, 0.0),
        (22.5, 0.0),
        (26.5, 1.0),
        (30.0, 1.0),
        (33.5, 0.0),
        (38.0, 0.0),
    ]

    # Knee poles aligned cleanly over foot headings (zero valgus knee collapse)
    l_knee_pole_keys = [
        (0.0, v3(0.22, -0.96, 0.12)),
        (10.5, v3(0.12, -0.98, 0.14)),
        (16.5, v3(0.14, -0.98, 0.14)),
        (24.0, v3(0.20, -0.97, 0.12)),
        (38.0, v3(0.22, -0.96, 0.12)),
    ]
    r_knee_pole_keys = [
        (0.0, v3(-0.50, -0.85, 0.12)),
        (11.5, v3(-0.69, -0.71, 0.14)),
        (16.5, v3(-0.67, -0.73, 0.14)),
        (24.0, v3(-0.60, -0.79, 0.13)),
        (33.5, v3(-0.50, -0.85, 0.12)),
        (38.0, v3(-0.50, -0.85, 0.12)),
    ]

    # -----------------------------------------------------------------------
    # 5. TWO-HANDED LIGHTSABER GUARD, CLAVICLE & WRIST FOLLOW-THROUGH
    #    Trails spine by ~1.5 frames with unmistakable Ghost of Tsushima beat
    #    contrast:
    #      - Launch (f05.5): cuts swiftly across -Y centerline
    #      - Peak Slip (f11.5): low aggressive horizontal-diagonal -Y ward
    #      - Catch-Plant (f16.5): rises crisply into elevated Soresu counter-guard
    #      - Recovery (f23->f38): tracks cleanly down -Y back into Chudan
    # -----------------------------------------------------------------------
    hilt_pos_keys = [
        (0.0, r_hilt_pos),
        (5.5, v3(-0.158, -0.422, 1.036)),   # Coiled low-center sweep during launch
        (11.5, v3(-0.248, -0.460, 0.950)),  # Low razor-tight slip guard at peak speed
        (16.5, v3(-0.280, -0.446, 1.028)),  # Crisp upward counter-guard snap on catch-plant!
        (23.5, v3(-0.194, -0.434, 1.046)),  # Poised downrange guard as weight rebounds
        (30.5, v3(-0.114, -0.394, 1.094)),  # Disciplined zanshin return
        (36.0, v3(-0.084, -0.365, 1.116)),
        (38.0, r_hilt_pos),
    ]
    blade_dir_keys = [
        (0.0, r_blade_dir),
        (5.5, v3(0.04, -0.88, 0.47)),       # Sweeping squarely across -Y threat corridor
        (11.5, v3(-0.34, -0.82, 0.46)),     # Aggressive low-diagonal evade ward (framed cleanly!)
        (16.5, v3(-0.18, -0.75, 0.64)),     # Elevated Soresu counter-guard on catch-plant!
        (23.5, v3(-0.02, -0.86, 0.51)),     # Commanding downrange recovery line
        (30.5, v3(0.20, -0.84, 0.50)),      # Smooth return arc into Chudan
        (36.0, v3(0.30, -0.82, 0.49)),
        (38.0, r_blade_dir),
    ]
    # Co-rotated palm normals holding ~110-116 deg from blade_dir -> ZERO wrist flips!
    palm_keys = [
        (0.0, r_palm),
        (5.5, v3(0.86, 0.16, -0.48)),
        (11.5, v3(0.88, -0.15, -0.45)),
        (16.5, v3(0.89, -0.02, -0.45)),
        (23.5, v3(0.85, 0.15, -0.51)),
        (30.5, v3(0.79, 0.30, -0.53)),
        (36.0, v3(0.76, 0.39, -0.52)),
        (38.0, r_palm),
    ]

    r_ep_keys = [
        (0.0, r_r_ep),
        (5.5, v3(-0.78, 0.48, -0.40)),
        (11.5, v3(-0.82, 0.40, -0.41)),
        (16.5, v3(-0.81, 0.41, -0.42)),
        (23.5, v3(-0.80, 0.46, -0.39)),
        (31.0, v3(-0.76, 0.52, -0.37)),
        (38.0, r_r_ep),
    ]
    l_ep_keys = [
        (0.0, r_l_ep),
        (5.5, v3(0.70, 0.45, -0.55)),
        (11.5, v3(0.64, 0.38, -0.67)),
        (16.5, v3(0.66, 0.40, -0.64)),
        (23.5, v3(0.69, 0.46, -0.56)),
        (31.0, v3(0.74, 0.52, -0.42)),
        (38.0, r_l_ep),
    ]
    shrug_keys = [
        (0.0, r_shrug),
        (5.5, 0.30),
        (11.5, 0.34),
        (16.5, 0.33),
        (23.5, 0.28),
        (31.0, 0.25),
        (38.0, r_shrug),
    ]

    # -----------------------------------------------------------------------
    # Evaluate 60 FPS Timeline Through Canonical IK Solver
    # -----------------------------------------------------------------------
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    prev_wr: Optional[Dict[str, Matrix]] = None

    for fr in range(TOTAL_FRAMES + 1):
        f = float(fr)
        l_yaw = _eval_scalar_curve(l_yaw_keys, f)
        l_pitch = _eval_scalar_curve(l_pitch_keys, f)
        l_roll = _eval_scalar_curve(l_roll_keys, f)
        l_toe_air = _eval_scalar_curve(l_toe_air_keys, f)

        r_yaw = _eval_scalar_curve(r_yaw_keys, f)
        r_pitch = _eval_scalar_curve(r_pitch_keys, f)
        r_roll = _eval_scalar_curve(r_roll_keys, f)
        r_toe_air = _eval_scalar_curve(r_toe_air_keys, f)

        spec = make_pose(
            hips_pos=_eval_vec3_curve(hips_pos_keys, f),
            hips_rot=_eval_tuple3_curve(hips_rot_keys, f),
            spine_rot=_eval_tuple3_curve(spine_rot_keys, f),
            head_rot=_eval_tuple3_curve(head_rot_keys, f),
            head_world_lock=True,
            l_foot=_eval_vec3_curve(l_foot_keys, f),
            l_foot_yaw=l_yaw,
            l_foot_pitch=l_pitch,
            l_foot_roll=l_roll,
            l_knee_pole=_eval_dir_curve(l_knee_pole_keys, f),
            r_foot=_eval_vec3_curve(r_foot_keys, f),
            r_foot_yaw=r_yaw,
            r_foot_pitch=r_pitch,
            r_foot_roll=r_roll,
            r_knee_pole=_eval_dir_curve(r_knee_pole_keys, f),
            toe_flat=True,
            arm_mode="saber_2h",
            hilt_pos=_eval_vec3_curve(hilt_pos_keys, f),
            blade_dir=_eval_dir_curve(blade_dir_keys, f),
            hilt_palm_hint=_eval_dir_curve(palm_keys, f),
            hilt_grip_sep=ready["hilt_grip_sep"],
            r_elbow_pole=_eval_dir_curve(r_ep_keys, f),
            l_elbow_pole=_eval_dir_curve(l_ep_keys, f),
            shrug=_eval_scalar_curve(shrug_keys, f),
            r_fingers="grip_saber",
            l_fingers="grip_saber",
        )
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _apply_smooth_toe_blend(rig, wr, "L", l_yaw, l_pitch, l_roll, l_toe_air)
        _apply_smooth_toe_blend(rig, wr, "R", r_yaw, r_pitch, r_roll, r_toe_air)
        prev_wr = wr
        frames.append((hp, wr))

    # Secondary wool robe dynamics with strict thigh clearance + aerodynamic trailing billow
    _solve_evade_robe_cloth(rig, frames)
    ground_clip_feet(rig, frames, mode="min_floor")

    meta = {
        "loop": False,
        "hit_window": None,
        "apex_sec": round(15.5 / FPS, 4),  # 0.2583s: peak lateral evade & catch-plant brake
        "footsteps": [
            round(11.5 / FPS, 3),  # 0.192s: wide-right lead catch-plant
            round(21.0 / FPS, 3),  # 0.350s: trailing left stabilize plant
            round(33.5 / FPS, 3),  # 0.558s: right boot Chudan gather recovery
        ],
    }
    return frames, meta
