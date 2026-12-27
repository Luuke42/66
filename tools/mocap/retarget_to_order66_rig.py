"""Retarget MediaPipe order66_pose.json onto Order66Rig in Blender 5.3 headless mode.

Supports:
  - Exporting a Godot-ready rigged animation clip .glb (--out-glb)
  - Rendering a crisp EEVEE lightsaber/blaster preview GIF via FFmpeg palettegen/paletteuse (--out-gif)
  - Rendering a 4-frame keyframe verification contact sheet PNG (--out-contact-sheet)

Run with Blender 5.3:
  blender --background --python tools/mocap/retarget_to_order66_rig.py --python-exit-code 1 -- ^
    --pose-json "%TEMP%\\order66_mocap_demo\\pose.json" ^
    --clip-name jedi_mocap_saber_combo ^
    --rig-type jedi ^
    --out-gif "demo.gif" ^
    --out-contact-sheet "contact_sheet.png"
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from PIL import Image, ImageDraw, ImageFont

# Allow read-only reuse of Order66Rig canonical helpers from tools/blender/anim_lib/core.py
SCRIPT_DIR = Path(__file__).resolve().parent
ORDER66_ROOT = SCRIPT_DIR.parent.parent
BLENDER_TOOLS_DIR = ORDER66_ROOT / "tools" / "blender"
if str(BLENDER_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(BLENDER_TOOLS_DIR))

from anim_lib.core import (  # noqa: E402
    CANONICAL_BLEND,
    DOWN,
    FOOT_SOLE_Z,
    FWD,
    LEFT,
    RIGHT,
    ROBE_BONES,
    UP,
    RigInfo,
    apply_finger_preset,
    basis_from_y_and_x,
    basis_from_y_and_z,
    build_hand_world_R,
    clamp,
    safe_norm,
    simulate_robe_bones,
    slerp_dir,
    slerp_mat3,
    smooth_clip_quats,
    solve_arm_ik,
)

CHAR_DIR = ORDER66_ROOT / "assets" / "characters"
HEADS_DIR = CHAR_DIR / "jedi_heads"
WPN_DIR = ORDER66_ROOT / "assets" / "weapons"
DEFAULT_FFMPEG = Path(r"C:\Users\roese\Tools\ffmpeg\bin\ffmpeg.exe")
HEAD_PIVOT_BLENDER = Vector((-0.00043, 0.05095, 1.57852))

# MediaPipe Pose 33 landmark indices
LM_NOSE = 0
LM_L_EYE = 2
LM_R_EYE = 5
LM_L_EAR = 7
LM_R_EAR = 8
LM_L_SH = 11
LM_R_SH = 12
LM_L_EL = 13
LM_R_EL = 14
LM_L_WR = 15
LM_R_WR = 16
LM_L_PK = 17
LM_R_PK = 18
LM_L_IX = 19
LM_R_IX = 20
LM_L_TH = 21
LM_R_TH = 22
LM_L_HP = 23
LM_R_HP = 24
LM_L_KN = 25
LM_R_KN = 26
LM_L_AN = 27
LM_R_AN = 28
LM_L_HL = 29
LM_R_HL = 30
LM_L_FT = 31
LM_R_FT = 32


# ---------------------------------------------------------------------------
# Coordinate & Anatomical Math Helpers
# ---------------------------------------------------------------------------
def smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def mp_to_blender(pt) -> Vector:
    """Proper SO(3) (det=+1) rotation from MediaPipe world (+X img-right, +Y down, +Z away)
    to Order66Rig canonical space (+X char-left, -Y char-forward, +Z up)."""
    return Vector((float(pt[0]), float(pt[2]), -float(pt[1])))


def build_torso_frame(left_hint: Vector, up_vec: Vector, fallback_fwd: Vector = FWD) -> Matrix:
    """Build right-handed Order66Rig torso matrix: col0=+X(left), col1=+Y(up), col2=+Z(forward)."""
    y = safe_norm(up_vec, UP)
    z = left_hint.cross(y)  # (+X left) x (+Z up) = (-Y forward)
    if z.length < 1e-4:
        z = fallback_fwd - y * fallback_fwd.dot(y)
    if z.length < 1e-4:
        fb = FWD if abs(y.dot(FWD)) < 0.85 else LEFT
        z = fb - y * fb.dot(y)
    z = safe_norm(z, fallback_fwd)
    x = safe_norm(y.cross(z), LEFT)
    z = safe_norm(x.cross(y), fallback_fwd)
    return Matrix((
        (x.x, y.x, z.x),
        (x.y, y.y, z.y),
        (x.z, y.z, z.z),
    ))


def clamp_relative_torso_euler(
    R_parent: Matrix,
    R_child: Matrix,
    pitch_lim_deg: Tuple[float, float],
    yaw_lim_deg: Tuple[float, float],
    roll_lim_deg: Tuple[float, float],
) -> Matrix:
    """Clamp R_child relative to R_parent in torso bone space (+X left/pitch, +Y up/yaw, +Z fwd/roll)."""
    R_rel = R_parent.transposed() @ R_child
    eul = R_rel.to_euler("YXZ")
    # In torso bone space:
    #   rotation around +X tilts +Y (up) toward +Z (fwd) -> forward pitch!
    #   rotation around +Y turns +Z (fwd) toward +X (left) -> left yaw!
    #   rotation around +Z banks +Y (up) toward -X (right) -> roll!
    eul.x = math.radians(clamp(math.degrees(eul.x), pitch_lim_deg[0], pitch_lim_deg[1]))
    eul.y = math.radians(clamp(math.degrees(eul.y), yaw_lim_deg[0], yaw_lim_deg[1]))
    eul.z = math.radians(clamp(math.degrees(eul.z), roll_lim_deg[0], roll_lim_deg[1]))
    return R_parent @ eul.to_matrix()


def compute_auto_yaw_rad(pts_seq: List[List[Vector]]) -> float:
    """Compute world-Z rotation aligning the actor's primary facing direction to canonical -Y."""
    fwds: List[Vector] = []
    for pts in pts_seq:
        sh_l = pts[LM_L_SH] - pts[LM_R_SH]
        mid_sh = (pts[LM_L_SH] + pts[LM_R_SH]) * 0.5
        mid_hp = (pts[LM_L_HP] + pts[LM_R_HP]) * 0.5
        up = mid_sh - mid_hp
        f = sh_l.cross(up)
        f_xy = Vector((f.x, f.y, 0.0))
        if f_xy.length > 1e-4:
            fwds.append(f_xy.normalized())
    if not fwds:
        return 0.0

    # If the clip has a large spin (>120 deg spread), align using the opening ~0.5s stance;
    # otherwise align the circular mean facing to canonical -Y.
    mean_v = Vector((0.0, 0.0, 0.0))
    for v in fwds:
        mean_v += v
    resultant = mean_v.length / float(len(fwds))
    if resultant < 0.55:
        n_open = min(15, len(fwds))
        open_v = Vector((0.0, 0.0, 0.0))
        for v in fwds[:n_open]:
            open_v += v
        ref = safe_norm(open_v, FWD)
    else:
        ref = safe_norm(mean_v, FWD)

    # yaw_cur = atan2(ref.x, -ref.y); rotating by -yaw_cur maps ref -> (0, -1, 0)
    return -math.atan2(ref.x, -ref.y)


# ---------------------------------------------------------------------------
# Full-Body MediaPipe -> Order66Rig Retargeter
# ---------------------------------------------------------------------------
def retarget_pose_json(
    pose_data: dict,
    rig: RigInfo,
    rig_type: str = "jedi",
    yaw_offset: str = "auto",
    root_xy_scale: float = 0.70,
    two_hand_snap: float = 0.88,
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], Dict[str, float]]:
    """Retarget MediaPipe 3D world landmarks into Order66Rig world rotations + ground-locked Hips."""
    raw_lms = pose_data["landmarks_3d"]
    vis_all = pose_data.get("visibility", [[1.0] * 33 for _ in raw_lms])
    root_2d = pose_data.get("root_2d", {})
    root_x_arr = root_2d.get("root_x_m", [0.0] * len(raw_lms))
    root_y_up_arr = root_2d.get("root_y_up_m", [0.0] * len(raw_lms))

    n_frames = len(raw_lms)
    if n_frames == 0:
        raise RuntimeError("Pose JSON contains zero frames")

    # 1. Convert all landmarks into Blender canonical space
    pts_seq: List[List[Vector]] = [[mp_to_blender(p) for p in frame] for frame in raw_lms]

    if yaw_offset.lower() == "auto":
        yaw_rad = compute_auto_yaw_rad(pts_seq)
    else:
        yaw_rad = math.radians(float(yaw_offset))
    R_clip = Matrix.Rotation(yaw_rad, 3, "Z")

    for fi in range(n_frames):
        pts_seq[fi] = [R_clip @ p for p in pts_seq[fi]]

    # Horizontal root locomotion from camera-plane 2D hip tracking (rotated with R_clip)
    raw_root_xy: List[Vector] = []
    for fi in range(n_frames):
        rx = float(root_x_arr[fi]) if fi < len(root_x_arr) else 0.0
        # Camera plane horizontal X is world +X before R_clip
        v_xy = R_clip @ Vector((rx * root_xy_scale, 0.0, 0.0))
        raw_root_xy.append(Vector((v_xy.x, v_xy.y, 0.0)))

    # Keep average XY centered cleanly near origin
    if raw_root_xy:
        mean_xy = sum(raw_root_xy, Vector((0.0, 0.0, 0.0))) / float(len(raw_root_xy))
        for v in raw_root_xy:
            v.x -= mean_xy.x
            v.y -= mean_xy.y

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    prev_hips_frame: Optional[Matrix] = None
    prev_chest_frame: Optional[Matrix] = None
    prev_elbow_pole: Dict[str, Optional[Vector]] = {"L": None, "R": None}
    prev_knee_pole: Dict[str, Optional[Vector]] = {"L": None, "R": None}
    prev_blade_dir: Optional[Vector] = None
    prev_r_palm: Optional[Vector] = None
    prev_l_palm: Optional[Vector] = None
    two_hand_frames = 0

    R_hips_rest_T = rig.rest_R["Hips"].transposed()
    L_ARM_BONES = ("LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand")

    for fi in range(n_frames):
        pts = pts_seq[fi]
        vis = vis_all[fi]
        wr: Dict[str, Matrix] = {bn: rig.rest_R[bn].copy() for bn in rig.bones_order}

        # --- PELVIS (Hips) & UPPER TORSO (Spine / Spine1 / Spine2) ---
        l_hp, r_hp = pts[LM_L_HP], pts[LM_R_HP]
        l_sh, r_sh = pts[LM_L_SH], pts[LM_R_SH]
        mid_hp = (l_hp + r_hp) * 0.5
        mid_sh = (l_sh + r_sh) * 0.5

        sh_left = safe_norm(l_sh - r_sh, LEFT)
        hip_left_raw = safe_norm(l_hp - r_hp, sh_left)
        # Anti-flip guard: in side-profile monocular shots, hips can occasionally invert left/right
        if hip_left_raw.dot(sh_left) < 0.0:
            hip_left_raw = sh_left.copy()
        hip_left = safe_norm(hip_left_raw * 0.72 + sh_left * 0.28, sh_left)

        torso_up = safe_norm(mid_sh - mid_hp, UP)
        # Keep pelvis slightly steadier vertically than thoracic pitch for athletic stance grounding
        pelvis_up = safe_norm(torso_up * 0.68 + UP * 0.32, UP)

        fb_fwd = prev_hips_frame.col[2] if prev_hips_frame is not None else FWD
        R_hips_frame = build_torso_frame(hip_left, pelvis_up, fallback_fwd=fb_fwd)

        # Reject single-frame 180-deg monocular flip on Hips
        if prev_hips_frame is not None and R_hips_frame.col[2].dot(prev_hips_frame.col[2]) < -0.35:
            R_hips_frame = slerp_mat3(prev_hips_frame, R_hips_frame, 0.20)
        prev_hips_frame = R_hips_frame.copy()

        fb_chest_fwd = prev_chest_frame.col[2] if prev_chest_frame is not None else R_hips_frame.col[2]
        R_chest_raw = build_torso_frame(sh_left, torso_up, fallback_fwd=fb_chest_fwd)
        if prev_chest_frame is not None and R_chest_raw.col[2].dot(prev_chest_frame.col[2]) < -0.35:
            R_chest_raw = slerp_mat3(prev_chest_frame, R_chest_raw, 0.20)
        R_chest_frame = clamp_relative_torso_euler(
            R_hips_frame, R_chest_raw,
            pitch_lim_deg=(-38.0, 52.0),
            yaw_lim_deg=(-58.0, 58.0),
            roll_lim_deg=(-32.0, 32.0),
        )
        prev_chest_frame = R_chest_frame.copy()

        D_hips = R_hips_frame @ R_hips_rest_T
        D_chest = R_chest_frame @ R_hips_rest_T

        wr["Hips"] = D_hips @ rig.rest_R["Hips"]
        wr["Spine"] = slerp_mat3(D_hips, D_chest, 0.28) @ rig.rest_R["Spine"]
        wr["Spine1"] = slerp_mat3(D_hips, D_chest, 0.62) @ rig.rest_R["Spine1"]
        wr["Spine2"] = D_chest @ rig.rest_R["Spine2"]

        # --- NECK & HEAD ---
        ear_vis = min(vis[LM_L_EAR], vis[LM_R_EAR])
        eye_vis = min(vis[LM_L_EYE], vis[LM_R_EYE])
        if ear_vis >= 0.35:
            head_left = safe_norm(pts[LM_L_EAR] - pts[LM_R_EAR], sh_left)
            head_anchor = (pts[LM_L_EAR] + pts[LM_R_EAR]) * 0.5
        elif eye_vis >= 0.35:
            head_left = safe_norm(pts[LM_L_EYE] - pts[LM_R_EYE], sh_left)
            head_anchor = (pts[LM_L_EYE] + pts[LM_R_EYE]) * 0.5
        else:
            head_left = sh_left.copy()
            head_anchor = mid_sh + torso_up * 0.16

        nose_fwd = safe_norm(pts[LM_NOSE] - head_anchor, R_chest_frame.col[2])
        if nose_fwd.dot(R_chest_frame.col[2]) < -0.25:
            nose_fwd = R_chest_frame.col[2].copy()
        head_up_raw = nose_fwd.cross(head_left)  # FWD x LEFT = UP
        head_up = safe_norm(safe_norm(head_up_raw, UP) * 0.50 + UP * 0.50, UP)
        R_head_raw = build_torso_frame(head_left, head_up, fallback_fwd=R_chest_frame.col[2])
        R_head_frame = clamp_relative_torso_euler(
            R_chest_frame, R_head_raw,
            pitch_lim_deg=(-36.0, 38.0),
            yaw_lim_deg=(-65.0, 65.0),
            roll_lim_deg=(-28.0, 28.0),
        )
        D_head = R_head_frame @ R_hips_rest_T
        wr["Neck"] = slerp_mat3(D_chest, D_head, 0.45) @ rig.rest_R["Neck"]
        wr["Head"] = D_head @ rig.rest_R["Head"]
        wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Preliminary hips pos for FK
        hips_pos = Vector((raw_root_xy[fi].x, raw_root_xy[fi].y, rig.hips_z_rest))

        # --- ARMS (Clavicles, UpperArm, ForeArm, Hand) ---
        p_sp = hips_pos + wr["Hips"] @ rig.local_head_offset["Spine"]
        p_sp1 = p_sp + wr["Spine"] @ rig.local_head_offset["Spine1"]
        p_sp2 = p_sp1 + wr["Spine1"] @ rig.local_head_offset["Spine2"]

        arm_fa_base: Dict[str, Matrix] = {}
        arm_f_dir: Dict[str, Vector] = {}
        arm_elbow_pole: Dict[str, Vector] = {}

        for side, sh_i, el_i, wr_i, ix_i, pk_i in (
            ("L", LM_L_SH, LM_L_EL, LM_L_WR, LM_L_IX, LM_L_PK),
            ("R", LM_R_SH, LM_R_EL, LM_R_WR, LM_R_IX, LM_R_PK),
        ):
            sh_n = "LeftShoulder" if side == "L" else "RightShoulder"
            arm_n = "LeftArm" if side == "L" else "RightArm"
            fa_n = "LeftForeArm" if side == "L" else "RightForeArm"
            hand_n = "LeftHand" if side == "L" else "RightHand"

            u_dir = safe_norm(pts[el_i] - pts[sh_i], DOWN)
            f_dir = safe_norm(pts[wr_i] - pts[el_i], u_dir)
            arm_f_dir[side] = f_dir

            # Subtle clavicle follow-through toward upper arm direction
            R_sh_base = wr["Spine2"] @ rig.local_rest_R[sh_n]
            sh_rest_dir = safe_norm(R_sh_base.col[1])
            dq_sh = sh_rest_dir.rotation_difference(u_dir)
            wr[sh_n] = Quaternion().slerp(dq_sh, 0.22).to_matrix() @ R_sh_base

            # Anatomical elbow hinge pole: u_dir - f_dir points straight out of the elbow bend!
            def_local = Vector((0.58 if side == "L" else -0.58, 0.65, -0.49))
            def_pole = safe_norm(D_chest @ def_local, def_local)
            sin_bend = u_dir.cross(f_dir).length
            bend_raw = u_dir - f_dir
            bend_perp = bend_raw - u_dir * bend_raw.dot(u_dir)

            fallback_p = prev_elbow_pole[side] if prev_elbow_pole[side] is not None else def_pole
            if sin_bend > 0.16 and bend_perp.length > 1e-4:
                geo_pole = safe_norm(bend_perp, fallback_p)
                w_geo = smoothstep(0.16, 0.42, sin_bend)
                # Guard against sudden axial snap when arm passes near full extension
                if prev_elbow_pole[side] is not None and geo_pole.dot(prev_elbow_pole[side]) < -0.55 and sin_bend < 0.35:
                    w_geo *= 0.25
                elbow_out = slerp_dir(fallback_p, geo_pole, w_geo)
            else:
                elbow_out = slerp_dir(fallback_p, def_pole, 0.25)

            # Ensure elbow_out is cleanly perpendicular to u_dir
            ep_clean = elbow_out - u_dir * elbow_out.dot(u_dir)
            if ep_clean.length < 1e-4:
                ep_clean = def_pole - u_dir * def_pole.dot(u_dir)
            elbow_out = safe_norm(ep_clean, def_pole)
            prev_elbow_pole[side] = elbow_out.copy()
            arm_elbow_pole[side] = elbow_out.copy()

            # Canonical Order66Rig arm axes: LeftArm +X = elbow_out, RightArm -X = elbow_out
            x_arm = elbow_out if side == "L" else -elbow_out
            R_arm = basis_from_y_and_x(u_dir, x_arm)
            R_fa_base = basis_from_y_and_x(f_dir, x_arm)
            arm_fa_base[side] = R_fa_base
            wr[arm_n] = R_arm
            wr[fa_n] = R_fa_base

            # Hand orientation from forearm + index/pinky radial vector
            mid_fg = (pts[ix_i] + pts[pk_i]) * 0.5
            fg_vec = safe_norm(mid_fg - pts[wr_i], f_dir)
            radial_vec = pts[ix_i] - pts[pk_i]
            # Default neutral wrist radial (+X on RightHand = thumb, -X on LeftHand = thumb)
            neutral_thumb = R_fa_base.col[0] if side == "R" else -R_fa_base.col[0]
            if radial_vec.length > 0.025 and min(vis[ix_i], vis[pk_i]) > 0.35:
                rad_u = radial_vec.normalized()
                if rad_u.dot(neutral_thumb) < -0.35:
                    rad_u = neutral_thumb
                grip_axis = slerp_dir(neutral_thumb, rad_u, 0.45)
            else:
                grip_axis = neutral_thumb
            palm_hint = R_fa_base.col[2]
            prev_p = prev_r_palm if side == "R" else prev_l_palm
            R_hand = build_hand_world_R(side, grip_axis, palm_hint, prev_palm=prev_p)
            wr[hand_n] = R_hand
            if side == "R":
                prev_r_palm = R_hand.col[2].copy()
            else:
                prev_l_palm = R_hand.col[2].copy()

        # --- LIGHTSABER 1H / 2H GRIP ALIGNMENT (Jedi) ---
        if rig_type == "jedi":
            pos_mid = rig.fk_positions(wr, hips_pos)
            d_wrists_mp = (pts[LM_L_WR] - pts[LM_R_WR]).length
            w_2h = 1.0 - smoothstep(0.24, 0.39, d_wrists_mp)
            if w_2h > 0.5:
                two_hand_frames += 1

            # 1-handed blade axis: ergonomic ~60 deg forward saber pitch from RightForeArm radial +X
            r_fa = arm_fa_base["R"]
            r_fdir = arm_f_dir["R"]
            bd_neutral = safe_norm(r_fa.col[0] * 0.86 + r_fdir * 0.51, FWD)
            # Blend slight hand radial pitch from MediaPipe right index/thumb
            rad_r = pts[LM_R_IX] - pts[LM_R_PK]
            if rad_r.length > 0.025 and min(vis[LM_R_IX], vis[LM_R_PK]) > 0.40:
                bd_hand = safe_norm(rad_r.normalized() * 0.82 + r_fdir * 0.45, bd_neutral)
                if bd_hand.dot(bd_neutral) > 0.15:
                    bd_1h = slerp_dir(bd_neutral, bd_hand, 0.45)
                else:
                    bd_1h = bd_neutral
            else:
                bd_1h = bd_neutral

            # 2-handed blade axis: exact vector from lower LeftHand toward upper RightHand!
            d_hands_fk = pos_mid["RightHand"] - pos_mid["LeftHand"]
            if d_hands_fk.length > 0.05:
                bd_2h = d_hands_fk.normalized()
                # If actor briefly holds left-hand-on-top, keep blade direction continuous rather than flipping 180!
                if prev_blade_dir is not None and bd_2h.dot(prev_blade_dir) < -0.45:
                    bd_2h = -bd_2h
            else:
                bd_2h = bd_1h

            bd = slerp_dir(bd_1h, bd_2h, w_2h)
            if prev_blade_dir is not None:
                bd = slerp_dir(prev_blade_dir, bd, 0.72)
            prev_blade_dir = bd.copy()

            # Orient RightHand cleanly to lightsaber blade axis + smooth forearm pronation/supination twist
            R_rh = build_hand_world_R("R", bd, r_fa.col[2], prev_palm=prev_r_palm)
            prev_r_palm = R_rh.col[2].copy()
            wr["RightHand"] = R_rh

            hand_x = R_rh.col[0]
            hx_proj = hand_x - r_fdir * hand_x.dot(r_fdir)
            if hx_proj.length > 0.20:
                hx_proj = safe_norm(hx_proj)
                fa_x = r_fa.col[0]
                raw_twist = math.atan2(fa_x.cross(hx_proj).dot(r_fdir), clamp(fa_x.dot(hx_proj), -1.0, 1.0))
                smooth_twist = math.radians(46.0) * math.sin(raw_twist)
                wr["RightForeArm"] = Matrix.Rotation(smooth_twist, 3, r_fdir) @ r_fa

            # Smooth 2-handed lower-hilt lock on LeftArm when actor grips saber with both hands
            eff_2h = w_2h * clamp(two_hand_snap, 0.0, 1.0)
            if eff_2h > 0.01:
                l_saved = {bn: wr[bn].copy() for bn in L_ARM_BONES}
                lp_hilt = pos_mid["RightHand"] - bd * 0.132 + R_rh.col[2] * 0.036 - R_rh.col[1] * 0.006
                R_lh_hilt = build_hand_world_R("L", bd, -R_rh.col[2], prev_palm=prev_l_palm)
                prev_l_palm = R_lh_hilt.col[2].copy()
                solve_arm_ik(rig, wr, p_sp2, "L", lp_hilt, arm_elbow_pole["L"], R_lh_hilt, shrug_factor=0.22)
                if eff_2h < 0.999:
                    for bn in L_ARM_BONES:
                        wr[bn] = slerp_mat3(l_saved[bn], wr[bn], eff_2h)

            apply_finger_preset(rig, wr, "R", "grip_saber")
            apply_finger_preset(rig, wr, "L", ("relaxed", "grip_saber", w_2h))
        else:
            # Align trooper hands cleanly when gripping DC-15S blaster with both hands
            pos_mid = rig.fk_positions(wr, hips_pos)
            d_hands_fk = pos_mid["LeftHand"] - pos_mid["RightHand"]
            if 0.14 < d_hands_fk.length < 0.50:
                rd = d_hands_fk.normalized()
                ru = UP.copy()
                r_left = safe_norm(ru.cross(rd), LEFT)
                ru = safe_norm(rd.cross(r_left), UP)
                wr["RightHand"] = build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left, prev_palm=prev_r_palm)
                wr["LeftHand"] = build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru, prev_palm=prev_l_palm)
                prev_r_palm = wr["RightHand"].col[2].copy()
                prev_l_palm = wr["LeftHand"].col[2].copy()
            apply_finger_preset(rig, wr, "R", "grip_rifle_r")
            apply_finger_preset(rig, wr, "L", "grip_rifle_l")

        # --- LEGS (UpLeg, Leg, Foot, ToeBase) WITH ANATOMICAL ANTI-INVERSION GUARD ---
        hips_fwd_xy = safe_norm(Vector((R_hips_frame.col[2].x, R_hips_frame.col[2].y, 0.0)), FWD)
        hips_left_xy = safe_norm(Vector((R_hips_frame.col[0].x, R_hips_frame.col[0].y, 0.0)), LEFT)

        for side, hp_i, kn_i, an_i, hl_i, ft_i in (
            ("L", LM_L_HP, LM_L_KN, LM_L_AN, LM_L_HL, LM_L_FT),
            ("R", LM_R_HP, LM_R_KN, LM_R_AN, LM_R_HL, LM_R_FT),
        ):
            up_n = "LeftUpLeg" if side == "L" else "RightUpLeg"
            lo_n = "LeftLeg" if side == "L" else "RightLeg"
            ft_n = "LeftFoot" if side == "L" else "RightFoot"
            toe_n = "LeftToeBase" if side == "L" else "RightToeBase"
            end_n = "LeftToe_End" if side == "L" else "RightToe_End"

            u_dir = safe_norm(pts[kn_i] - pts[hp_i], DOWN)
            l_dir = safe_norm(pts[an_i] - pts[kn_i], DOWN)

            # Foot forward horizontal direction (heel -> toe)
            ft_vec = pts[ft_i] - pts[hl_i]
            ft_xy = Vector((ft_vec.x, ft_vec.y, 0.0))
            out_sgn = 1.0 if side == "L" else -1.0
            def_knee_fwd = safe_norm(hips_fwd_xy + hips_left_xy * (0.14 * out_sgn), hips_fwd_xy)
            if ft_xy.length > 0.04 and min(vis[hl_i], vis[ft_i]) > 0.30:
                ft_dir_xy = ft_xy.normalized()
                # Clamp noisy monocular foot flips to within +/-65 deg of pelvis forward
                if ft_dir_xy.dot(def_knee_fwd) < 0.35:
                    ft_dir_xy = slerp_dir(def_knee_fwd, ft_dir_xy, 0.25)
            else:
                ft_dir_xy = def_knee_fwd

            anat_knee = safe_norm(def_knee_fwd * 0.60 + ft_dir_xy * 0.40, def_knee_fwd)

            # Geometric knee bend vector (points FORWARD out of knee when flexed)
            sin_bend = u_dir.cross(l_dir).length
            bend_raw = u_dir - l_dir
            bend_perp = bend_raw - u_dir * bend_raw.dot(u_dir)
            if sin_bend > 0.14 and bend_perp.length > 1e-4 and bend_perp.dot(anat_knee) > 0.0:
                geo_knee = safe_norm(bend_perp, anat_knee)
                w_k = smoothstep(0.14, 0.36, sin_bend)
                knee_out = slerp_dir(anat_knee, geo_knee, w_k)
            else:
                knee_out = anat_knee

            if prev_knee_pole[side] is not None:
                knee_out = slerp_dir(prev_knee_pole[side], knee_out, 0.65)
            # Keep knee_out cleanly in the forward anatomical hemisphere
            if knee_out.dot(anat_knee) < 0.25:
                knee_out = slerp_dir(knee_out, anat_knee, 0.70)
            knee_out = safe_norm(knee_out - u_dir * knee_out.dot(u_dir), anat_knee)
            prev_knee_pole[side] = knee_out.copy()

            # STRICT ANTI-HYPEREXTENSION GUARD: calf cannot bend forward past straight thigh!
            if l_dir.dot(knee_out) > 0.03:
                l_dir = safe_norm(l_dir - knee_out * (l_dir.dot(knee_out) - 0.03), u_dir)

            # Canonical Order66Rig legs: +Y = downward along leg, +Z = forward out of knee
            wr[up_n] = basis_from_y_and_z(u_dir, knee_out)
            wr[lo_n] = basis_from_y_and_z(l_dir, knee_out)

            # Foot yaw & pitch (clamped so boots stay natural and flat on stance)
            knee_yaw = math.degrees(math.atan2(knee_out.x, -knee_out.y))
            foot_yaw_raw = math.degrees(math.atan2(ft_dir_xy.x, -ft_dir_xy.y))
            dyaw = ((foot_yaw_raw - knee_yaw + 180.0) % 360.0) - 180.0
            foot_yaw = knee_yaw + clamp(dyaw, -32.0, 32.0)

            # Foot pitch from heel-to-toe vertical slope (dampened for clean floor contact)
            ft_len_xy = max(0.08, ft_xy.length)
            raw_pitch_deg = math.degrees(math.atan2(pts[hl_i].z - pts[ft_i].z, ft_len_xy))
            foot_pitch = clamp(raw_pitch_deg * 0.45, -16.0, 26.0)

            R_ft_d = Matrix.Rotation(math.radians(foot_yaw), 3, "Z") @ Matrix.Rotation(math.radians(foot_pitch), 3, "X")
            wr[ft_n] = R_ft_d @ rig.rest_R[ft_n]
            # Keep ToeBase horizontal on floor plane
            wr[toe_n] = Matrix.Rotation(math.radians(foot_yaw), 3, "Z") @ rig.rest_R[toe_n]
            wr[end_n] = wr[toe_n] @ rig.local_rest_R[end_n]

        # Robe baseline (dynamic spring cloth runs over full timeline below)
        for rb in ROBE_BONES:
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb]

        # --- EXACT GROUND-LOCKING (lowest foot sole planted strictly at Z = 0.000) ---
        pos_fk = rig.fk_positions(wr, hips_pos)
        sole_candidates = [
            pos_fk["LeftToeBase"].z - FOOT_SOLE_Z,
            pos_fk["RightToeBase"].z - FOOT_SOLE_Z,
            pos_fk["LeftFoot"].z - 0.115,
            pos_fk["RightFoot"].z - 0.115,
        ]
        min_sole_z = min(sole_candidates)
        # Preserve only explicit vertical jump lift if root_y_up rises > 0.22m above ground baseline
        jump_lift = max(0.0, (float(root_y_up_arr[fi]) if fi < len(root_y_up_arr) else 0.0) - 0.22)
        hips_pos.z += (jump_lift - min_sole_z)

        frames.append((hips_pos, wr))

    # --- TEMPORAL POLISH: Anti-Flip Clamp + Quaternion Smoothing + Strict Floor Re-Lock + Dynamic Robe Cloth ---
    # Clamp any noisy single-frame wrist/torso flip before geodesic smoothing
    torso_bones = {"Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"}
    for i in range(1, len(frames)):
        _, wr_prev = frames[i - 1]
        _, wr_cur = frames[i]
        for bn in rig.bones_order:
            lim = math.radians(28.0 if bn in torso_bones else 40.0)
            qp = wr_prev[bn].to_quaternion().normalized()
            qc = wr_cur[bn].to_quaternion().normalized()
            if qp.dot(qc) < 0.0:
                qc = -qc
            ang = 2.0 * math.acos(clamp(abs(qp.dot(qc)), 0.0, 1.0))
            if ang > lim and ang > 1e-4:
                wr_cur[bn] = qp.slerp(qc, lim / ang).normalized().to_matrix()

    smooth_clip_quats(rig, frames, loop=False, strength=0.40, passes=2)

    # Smooth hips XY & Z slightly, then re-enforce exact ground-lock so smoothing never floats or sinks feet!
    if len(frames) >= 5:
        zs = np.array([hp.z for hp, _ in frames], dtype=np.float64)
        xs = np.array([hp.x for hp, _ in frames], dtype=np.float64)
        ys = np.array([hp.y for hp, _ in frames], dtype=np.float64)
        k = np.array([0.15, 0.22, 0.26, 0.22, 0.15], dtype=np.float64)
        zs_s = np.convolve(np.pad(zs, 2, mode="edge"), k, mode="valid")
        xs_s = np.convolve(np.pad(xs, 2, mode="edge"), k, mode="valid")
        ys_s = np.convolve(np.pad(ys, 2, mode="edge"), k, mode="valid")
        for i in range(len(frames)):
            frames[i] = (Vector((float(xs_s[i]), float(ys_s[i]), float(zs_s[i]))), frames[i][1])

    # Final exact Z=0.000 ground lock every frame
    min_sole_all = 1e9
    max_sole_all = -1e9
    for i in range(len(frames)):
        hp, wr = frames[i]
        pos_fk = rig.fk_positions(wr, hp)
        min_sole = min(
            pos_fk["LeftToeBase"].z - FOOT_SOLE_Z,
            pos_fk["RightToeBase"].z - FOOT_SOLE_Z,
            pos_fk["LeftFoot"].z - 0.115,
            pos_fk["RightFoot"].z - 0.115,
        )
        hp = Vector((hp.x, hp.y, hp.z - min_sole))
        frames[i] = (hp, wr)
        pos_chk = rig.fk_positions(wr, hp)
        chk_sole = min(
            pos_chk["LeftToeBase"].z - FOOT_SOLE_Z,
            pos_chk["RightToeBase"].z - FOOT_SOLE_Z,
            pos_chk["LeftFoot"].z - 0.115,
            pos_chk["RightFoot"].z - 0.115,
        )
        min_sole_all = min(min_sole_all, chk_sole)
        max_sole_all = max(max_sole_all, chk_sole)

    # Dynamic cloth clearance for Jedi skirt panels
    simulate_robe_bones(rig, frames, loop=False, enable_robe=(rig_type == "jedi"), wind_back=6.0)

    metrics = {
        "frame_count": n_frames,
        "yaw_align_deg": round(math.degrees(yaw_rad), 2),
        "two_hand_frames": two_hand_frames,
        "two_hand_pct": round(100.0 * two_hand_frames / max(1, n_frames), 1),
        "min_foot_sole_z": round(min_sole_all, 5),
        "max_foot_sole_z": round(max_sole_all, 5),
    }
    return frames, metrics


# ---------------------------------------------------------------------------
# Blender 5.3 Slotted Action Writer & Godot-Ready GLB Exporter
# ---------------------------------------------------------------------------
def write_slotted_action(
    arm_obj: bpy.types.Object,
    rig: RigInfo,
    clip_name: str,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    skip_bones: Optional[set] = None,
    push_nla: bool = True,
) -> Tuple[bpy.types.Action, float]:
    """Write frames onto arm_obj as a Blender 5.3 Slotted Action with hemisphere-continuous quats."""
    if arm_obj.animation_data is None:
        arm_obj.animation_data_create()

    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0.0, 0.0, 0.0)
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    act = bpy.data.actions.new(name=clip_name)
    act.use_fake_user = True
    layer = act.layers.new("Layer")
    strip = layer.strips.new(type="KEYFRAME")
    slot = act.slots.new(id_type="OBJECT", name=arm_obj.name)
    cbag = strip.channelbag(slot, ensure=True)

    skip = skip_bones or set()
    n_frames = len(frames)
    hips_locs: List[Vector] = []
    bone_quats: Dict[str, List[Quaternion]] = {bn: [] for bn in rig.bones_order}
    prev_q: Dict[str, Optional[Quaternion]] = {bn: None for bn in rig.bones_order}
    max_jump_deg = 0.0
    worst_bone = ""

    for hp, wr in frames:
        # Pad any glTF helper bones (e.g. 'neutral_bone') that are absent from canonical_rig.blend
        if len(wr) < len(rig.bones_order):
            wr_full = dict(wr)
            for bn in rig.bones_order:
                if bn not in wr_full:
                    p = rig.parent[bn]
                    wr_full[bn] = (wr_full[p] @ rig.local_rest_R[bn]) if (p and p in wr_full) else rig.rest_R[bn].copy()
        else:
            wr_full = wr
        h_loc, qs = rig.world_to_pose_basis(wr_full, hp)
        hips_locs.append(h_loc)
        for bn in rig.bones_order:
            q = qs[bn]
            pq = prev_q[bn]
            if pq is not None:
                if q.dot(pq) < 0.0:
                    q = -q
                if bn not in skip:
                    ang = math.degrees(2.0 * math.acos(clamp(abs(q.dot(pq)), 0.0, 1.0)))
                    if ang > max_jump_deg:
                        max_jump_deg = ang
                        worst_bone = bn
            prev_q[bn] = q
            bone_quats[bn].append(q)
    if worst_bone:
        print(f"[ACTION] {clip_name}: max_single_frame_delta={max_jump_deg:.1f} deg (bone={worst_bone})")

    fr_coords = np.arange(n_frames, dtype=np.float32)
    for axis in range(3):
        fc = cbag.fcurves.new('pose.bones["Hips"].location', index=axis)
        fc.keyframe_points.add(n_frames)
        co = np.empty(n_frames * 2, dtype=np.float32)
        co[0::2] = fr_coords
        co[1::2] = [hips_locs[i][axis] for i in range(n_frames)]
        fc.keyframe_points.foreach_set("co", co)
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        fc.update()

    for bn in rig.bones_order:
        if bn in skip:
            continue
        qs = bone_quats[bn]
        if bn != "Hips":
            max_dev = max(abs(1.0 - abs(q.w)) + abs(q.x) + abs(q.y) + abs(q.z) for q in qs)
            if max_dev < 1e-4:
                continue
        dp = f'pose.bones["{bn}"].rotation_quaternion'
        for comp in range(4):
            fc = cbag.fcurves.new(dp, index=comp)
            fc.keyframe_points.add(n_frames)
            co = np.empty(n_frames * 2, dtype=np.float32)
            co[0::2] = fr_coords
            co[1::2] = [qs[i][comp] for i in range(n_frames)]
            fc.keyframe_points.foreach_set("co", co)
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"
            fc.update()

    if push_nla:
        trk = arm_obj.animation_data.nla_tracks.new()
        trk.name = clip_name
        nla_strip = trk.strips.new(name=clip_name, start=0, action=act)
        nla_strip.action_slot = slot
        trk.mute = False
        arm_obj.animation_data.action = None
    else:
        arm_obj.animation_data.action = act
        arm_obj.animation_data.action_slot = slot

    return act, max_jump_deg


def export_clip_glb(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    clip_name: str,
    fps: int,
    out_glb: Path,
) -> Tuple[int, float]:
    """Export Godot-ready animation GLB on canonical Order66Rig."""
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    bpy.context.scene.render.fps = fps
    bpy.context.scene.render.fps_base = 1.0

    arm_obj = bpy.data.objects["Order66Rig"]
    arm_obj.animation_data_clear()
    arm_obj.animation_data_create()
    _, max_jump = write_slotted_action(
        arm_obj, rig, clip_name, frames, skip_bones=set(ROBE_BONES), push_nla=True
    )

    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    out_glb.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_animations=True,
        export_animation_mode="NLA_TRACKS",
        export_nla_strips=True,
        export_anim_single_armature=True,
        export_force_sampling=True,
        export_optimize_animation_size=True,
        export_rest_position_armature=True,
    )
    return out_glb.stat().st_size, max_jump


# ---------------------------------------------------------------------------
# EEVEE Studio Character Preview Renderer (GIF + Contact Sheet)
# ---------------------------------------------------------------------------
def import_glb_objects(path: Path) -> List[bpy.types.Object]:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    bpy.context.view_layer.update()
    return [o for o in bpy.data.objects if o not in before]


def cleanup_helper_icospheres(objs: List[bpy.types.Object]) -> None:
    for o in list(objs):
        if o.type == "MESH" and o.parent is None and o.name.startswith("Icosphere") and len(o.data.materials) == 0:
            objs.remove(o)
            bpy.data.objects.remove(o, do_unlink=True)


def parent_to_bone_world(
    child_objs: List[bpy.types.Object],
    arm: bpy.types.Object,
    bone_name: str,
    world_pos: Vector,
) -> bpy.types.Object:
    pivot = bpy.data.objects.new(f"Attach_{bone_name}_{len(bpy.data.objects)}", None)
    bpy.context.scene.collection.objects.link(pivot)
    pivot.location = world_pos
    pivot.rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")
    bpy.context.view_layer.update()

    bone = arm.data.bones[bone_name]
    bone_tail_world = arm.matrix_world @ bone.matrix_local @ Matrix.Translation((0.0, bone.length, 0.0))
    pivot.parent = arm
    pivot.parent_type = "BONE"
    pivot.parent_bone = bone_name
    pivot.matrix_parent_inverse = bone_tail_world.inverted()
    bpy.context.view_layer.update()

    roots = [o for o in child_objs if o.parent is None and o.type == "MESH"]
    if not roots:
        roots = [o for o in child_objs if o.parent is None]
    for r in roots:
        r.parent = pivot
        r.matrix_parent_inverse = Matrix.Identity(4)
    return pivot


def attach_guardian_lightsaber(arm: bpy.types.Object, saber_color: str = "blue") -> bpy.types.Object:
    """Attach Guardian lightsaber hilt + glowing plasma core + vivid aura + bounce light to RightHand +X."""
    palettes = {
        "blue":   ((0.52, 0.86, 1.0), (0.04, 0.36, 1.0)),
        "green":  ((0.72, 1.00, 0.76), (0.08, 0.90, 0.22)),
        "purple": ((0.88, 0.68, 1.0), (0.56, 0.12, 1.0)),
        "red":    ((1.00, 0.68, 0.66), (1.00, 0.05, 0.04)),
    }
    core_rgb, glow_rgb = palettes.get(saber_color, palettes["blue"])

    hilt_objs = import_glb_objects(WPN_DIR / "hilt_guardian.glb")
    cleanup_helper_icospheres(hilt_objs)

    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.011, depth=1.04, location=(0.0, 0.0, 0.136 + 0.52))
    core = bpy.context.active_object
    core.name = "SaberCore"
    cmat = bpy.data.materials.new("SaberCoreMat")
    cmat.use_nodes = True
    bsdf = cmat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*core_rgb, 1.0)
    bsdf.inputs["Emission Color"].default_value = (*core_rgb, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 11.5
    core.data.materials.append(cmat)

    bpy.ops.mesh.primitive_cylinder_add(vertices=28, radius=0.038, depth=1.08, location=(0.0, 0.0, 0.136 + 0.52))
    glow = bpy.context.active_object
    glow.name = "SaberGlow"
    gmat = bpy.data.materials.new("SaberGlowMat")
    gmat.use_nodes = True
    if hasattr(gmat, "blend_method"):
        gmat.blend_method = "BLEND"
    gbsdf = gmat.node_tree.nodes.get("Principled BSDF")
    gbsdf.inputs["Base Color"].default_value = (*glow_rgb, 1.0)
    gbsdf.inputs["Alpha"].default_value = 0.46
    gbsdf.inputs["Emission Color"].default_value = (*glow_rgb, 1.0)
    gbsdf.inputs["Emission Strength"].default_value = 10.5
    glow.data.materials.append(gmat)

    ldata = bpy.data.lights.new("SaberBounce", type="POINT")
    ldata.color = glow_rgb
    ldata.energy = 38.0
    ldata.shadow_soft_size = 0.28
    lobj = bpy.data.objects.new("SaberBounce", ldata)
    bpy.context.scene.collection.objects.link(lobj)
    lobj.location = Vector((0.0, 0.0, 0.65))

    saber_group = bpy.data.objects.new("SaberPivot", None)
    bpy.context.scene.collection.objects.link(saber_group)
    for o in [o for o in hilt_objs if o.parent is None] + [core, glow, lobj]:
        o.parent = saber_group
        o.matrix_parent_inverse = Matrix.Identity(4)

    b_rh = arm.data.bones["RightHand"]
    saber_group.parent = arm
    saber_group.parent_type = "BONE"
    saber_group.parent_bone = "RightHand"
    saber_group.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))
    saber_group.matrix_basis = (
        Matrix.Translation((-0.05, 0.045, 0.025))
        @ Matrix.Rotation(math.pi / 2.0, 4, "Y")
    )
    bpy.context.view_layer.update()
    return saber_group


def attach_dc15s_blaster() -> bpy.types.Object:
    """Import Order 66 DC-15S Blaster Carbine under a movable root empty."""
    dc15_objs = import_glb_objects(WPN_DIR / "dc15s_blaster.glb")
    cleanup_helper_icospheres(dc15_objs)
    rifle_root = bpy.data.objects.new("DC15SRoot", None)
    bpy.context.scene.collection.objects.link(rifle_root)
    for o in [o for o in dc15_objs if o.parent is None]:
        o.parent = rifle_root
        o.matrix_parent_inverse = Matrix.Identity(4)
    return rifle_root


def align_rifle_to_hands(rifle_root: bpy.types.Object, arm: bpy.types.Object) -> None:
    """Align DC-15S carbine (+Y muzzle, +Z up) smoothly between RightHand and LeftHand."""
    rh = arm.pose.bones.get("RightHand")
    lh = arm.pose.bones.get("LeftHand")
    if rh is None or lh is None:
        return
    rh_pos = arm.matrix_world @ rh.head
    lh_pos = arm.matrix_world @ lh.head
    hand_sep = (lh_pos - rh_pos).length
    if 0.10 < hand_sep < 0.52:
        fwd = (lh_pos - rh_pos).normalized()
    else:
        fwd = (arm.matrix_world.to_3x3() @ rh.y_axis).normalized()
    up_hint = Vector((0.0, 0.0, 1.0))
    if abs(fwd.dot(up_hint)) > 0.92:
        up_hint = Vector((1.0, 0.0, 0.0))
    right_x = fwd.cross(up_hint).normalized()
    true_up = right_x.cross(fwd).normalized()
    rot_mat = Matrix((
        (right_x.x, fwd.x, true_up.x, 0.0),
        (right_x.y, fwd.y, true_up.y, 0.0),
        (right_x.z, fwd.z, true_up.z, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    pos = rh_pos + fwd * 0.17 + Vector((0.0, 0.0, -0.015))
    rifle_root.matrix_world = Matrix.Translation(pos) @ rot_mat


def setup_temple_studio_scene(res_x: int, res_y: int, fps: int, camera_yaw_deg: float) -> bpy.types.Scene:
    """Configure crisp 3-point EEVEE lighting + dark Jedi Temple slate floor with grid at Z=0."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        pass
    scene.view_settings.exposure = 0.18
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 10

    world = bpy.data.worlds.new("TempleWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.036, 0.044, 0.068, 1.0)
        bg.inputs["Strength"].default_value = 0.72

    # Dark Temple slate floor at exact Z = 0.0 with crisp subtle tile grid lines
    bpy.ops.mesh.primitive_plane_add(size=18.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "TempleSlateFloor"
    fmat = bpy.data.materials.new("TempleSlateMat")
    fmat.use_nodes = True
    nt = fmat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    brick = nt.nodes.new("ShaderNodeTexBrick")
    brick.offset = 0.0
    brick.inputs["Scale"].default_value = 9.0
    brick.inputs["Brick Width"].default_value = 1.0
    brick.inputs["Row Height"].default_value = 1.0
    brick.inputs["Mortar Size"].default_value = 0.025
    brick.inputs["Mortar Smooth"].default_value = 0.15
    brick.inputs["Color1"].default_value = (0.070, 0.078, 0.104, 1.0)
    brick.inputs["Color2"].default_value = (0.052, 0.060, 0.082, 1.0)
    brick.inputs["Mortar"].default_value = (0.145, 0.165, 0.215, 1.0)
    nt.links.new(brick.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.36
    bsdf.inputs["Metallic"].default_value = 0.14
    floor.data.materials.append(fmat)

    # Three-point studio lighting
    target = Vector((0.0, 0.0, 1.02))
    light_specs = [
        ("KeyLight",  (2.8, -3.2, 3.1), 220.0, (1.00, 0.96, 0.90), 2.2),
        ("FillLight", (-3.1, -2.2, 1.9), 88.0, (0.64, 0.78, 1.00), 2.8),
        ("RimLight",  (-1.0,  3.3, 2.7), 175.0, (0.58, 0.80, 1.00), 2.0),
    ]
    for name, loc, energy, col, size in light_specs:
        ld = bpy.data.lights.new(name=name, type="AREA")
        ld.energy = energy
        ld.color = col
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = (target - lo.location).to_track_quat("-Z", "Y").to_euler()

    # Hero 3/4 camera framed to show full boots-to-overhead-saber-tip arc
    dist = 4.35
    rad = math.radians(camera_yaw_deg)
    cam_loc = Vector((math.sin(rad) * dist, -math.cos(rad) * dist, 1.52))
    cam_tgt = Vector((0.0, 0.0, 1.12))
    cdata = bpy.data.cameras.new("MocapCam")
    cdata.lens = 38.0
    cdata.clip_start = 0.05
    cdata.clip_end = 100.0
    cobj = bpy.data.objects.new("MocapCam", cdata)
    scene.collection.objects.link(cobj)
    cobj.location = cam_loc
    cobj.rotation_euler = (cam_tgt - cam_loc).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cobj
    return scene


def encode_gif_ffmpeg(
    frames_dir: Path,
    src_fps: int,
    gif_fps: int,
    out_gif: Path,
    ffmpeg_exe: Path,
) -> float:
    """Encode high-quality animated GIF via FFmpeg 2-pass palettegen + paletteuse."""
    out_gif.parent.mkdir(parents=True, exist_ok=True)
    pal_png = frames_dir / "_palette.png"
    pattern = str(frames_dir / "frame_%04d.png")

    vf_base = f"fps={gif_fps}"
    cmd1 = [
        str(ffmpeg_exe), "-y", "-hide_banner", "-loglevel", "warning",
        "-framerate", str(src_fps),
        "-i", pattern,
        "-vf", f"{vf_base},palettegen=max_colors=192:stats_mode=diff",
        str(pal_png),
    ]
    r1 = subprocess.run(cmd1, capture_output=True, text=True)
    if r1.returncode != 0:
        raise RuntimeError(f"FFmpeg palettegen failed: {r1.stderr}")

    cmd2 = [
        str(ffmpeg_exe), "-y", "-hide_banner", "-loglevel", "warning",
        "-framerate", str(src_fps),
        "-i", pattern,
        "-i", str(pal_png),
        "-lavfi", f"{vf_base}[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle",
        "-loop", "0",
        str(out_gif),
    ]
    r2 = subprocess.run(cmd2, capture_output=True, text=True)
    if r2.returncode != 0 or not out_gif.exists():
        raise RuntimeError(f"FFmpeg paletteuse failed: {r2.stderr}")

    mb = out_gif.stat().st_size / (1024.0 * 1024.0)
    print(f"[GIF] Encoded {out_gif} ({mb:.2f} MB @ {gif_fps} FPS)")
    return mb


def build_contact_sheet(
    rendered_pairs: List[Tuple[int, Path]],
    total_frames: int,
    fps: int,
    out_png: Path,
    title: str,
) -> None:
    """Composite a 4-frame keyframe contact sheet for visual verification."""
    if not rendered_pairs:
        return
    if len(rendered_pairs) <= 4:
        selected = rendered_pairs
    else:
        n = len(rendered_pairs)
        fracs = (0.10, 0.36, 0.64, 0.88)
        selected = [rendered_pairs[max(0, min(n - 1, int(round(f * (n - 1)))))] for f in fracs]

    imgs = [Image.open(fp).convert("RGB") for _, fp in selected]
    cw, ch = imgs[0].size
    pad = 12
    hdr = 44
    cap_h = 26
    sheet = Image.new("RGB", (len(imgs) * cw + (len(imgs) + 1) * pad, hdr + ch + cap_h + 2 * pad), (16, 20, 28))
    draw = ImageDraw.Draw(sheet)
    try:
        f_title = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 18)
        f_cap = ImageFont.truetype(r"C:\Windows\Fonts\segoeui.ttf", 13)
    except Exception:
        f_title = ImageFont.load_default()
        f_cap = ImageFont.load_default()

    draw.rectangle([(0, 0), (sheet.width, hdr)], fill=(24, 30, 44))
    draw.text((pad, 10), title, fill=(235, 242, 255), font=f_title)

    for col, ((fi, _), im) in enumerate(zip(selected, imgs)):
        x = pad + col * (cw + pad)
        y = hdr + pad
        sheet.paste(im, (x, y))
        draw.rectangle([(x, y + ch), (x + cw, y + ch + cap_h)], fill=(22, 27, 38))
        draw.rectangle([(x, y), (x + cw - 1, y + ch + cap_h - 1)], outline=(72, 86, 114), width=1)
        t_sec = fi / float(max(1, fps))
        draw.text((x + 8, y + ch + 5), f"Frame {fi}/{total_frames - 1}  ({t_sec:.2f}s)", fill=(165, 215, 255), font=f_cap)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_png)
    print(f"[SHEET] Saved {len(imgs)}-frame contact sheet: {out_png} ({sheet.width}x{sheet.height})")


def render_preview_outputs(
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    clip_name: str,
    fps: int,
    rig_type: str,
    out_gif: Optional[Path],
    out_contact_sheet: Optional[Path],
    gif_w: int,
    gif_h: int,
    gif_fps: int,
    camera_yaw_deg: float,
    saber_color: str,
    jedi_head: str,
    ffmpeg_exe: Path,
) -> Optional[float]:
    """Load real Jedi or Trooper character mesh, apply retargeted clip, render GIF & contact sheet."""
    scene = setup_temple_studio_scene(gif_w, gif_h, fps, camera_yaw_deg)

    if rig_type == "jedi":
        body_objs = import_glb_objects(CHAR_DIR / "jedi_body_male.glb")
        cleanup_helper_icospheres(body_objs)
        arm = next((o for o in body_objs if o.type == "ARMATURE"), None)
        if arm is None:
            raise RuntimeError("No armature found in jedi_body_male.glb")

        head_map = {
            "obiwan": "head_human_male_a.glb",
            "anakin": "head_human_male_b.glb",
            "mace":   "head_human_male_c.glb",
        }
        head_path = HEADS_DIR / head_map.get(jedi_head, "head_human_male_a.glb")
        if head_path.exists():
            head_objs = import_glb_objects(head_path)
            cleanup_helper_icospheres(head_objs)
            parent_to_bone_world(head_objs, arm, "Head", HEAD_PIVOT_BLENDER)

        hood_path = CHAR_DIR / "jedi_hood_down.glb"
        if hood_path.exists():
            hood_objs = import_glb_objects(hood_path)
            cleanup_helper_icospheres(hood_objs)
            parent_to_bone_world(hood_objs, arm, "Head", HEAD_PIVOT_BLENDER)

        attach_guardian_lightsaber(arm, saber_color=saber_color)
        rifle_root = None
    else:
        clone_objs = import_glb_objects(CHAR_DIR / "clone_501st.glb")
        cleanup_helper_icospheres(clone_objs)
        arm = next((o for o in clone_objs if o.type == "ARMATURE"), None)
        if arm is None:
            raise RuntimeError("No armature found in clone_501st.glb")
        rifle_root = attach_dc15s_blaster() if (WPN_DIR / "dc15s_blaster.glb").exists() else None

    # Build RigInfo directly from the loaded character armature so bone rest transforms match 100%
    char_rig = RigInfo(arm)
    write_slotted_action(arm, char_rig, clip_name, frames, skip_bones=None, push_nla=False)

    n_frames = len(frames)
    tmp_dir = Path(tempfile.mkdtemp(prefix="order66_mocap_render_"))
    try:
        rendered_pairs: List[Tuple[int, Path]] = []
        render_indices = (
            list(range(n_frames))
            if out_gif is not None
            else [max(0, min(n_frames - 1, int(round(f * (n_frames - 1))))) for f in (0.10, 0.36, 0.64, 0.88)]
        )

        print(f"[RENDER] Rendering {len(render_indices)} EEVEE frames ({gif_w}x{gif_h}) for '{clip_name}' ...")
        for out_idx, fr in enumerate(render_indices):
            scene.frame_set(fr)
            bpy.context.view_layer.update()
            if rifle_root is not None:
                align_rifle_to_hands(rifle_root, arm)
                bpy.context.view_layer.update()
            fp = tmp_dir / f"frame_{out_idx:04d}.png"
            scene.render.filepath = str(fp)
            bpy.ops.render.render(write_still=True)
            rendered_pairs.append((fr, fp))

        if out_contact_sheet is not None:
            build_contact_sheet(
                rendered_pairs,
                total_frames=n_frames,
                fps=fps,
                out_png=out_contact_sheet,
                title=f"ORDER 66 MOCAP AUDIT  |  {clip_name}  ({rig_type.upper()}, {n_frames} frames @ {fps} FPS)",
            )

        gif_mb = None
        if out_gif is not None:
            gif_mb = encode_gif_ffmpeg(tmp_dir, fps, gif_fps, out_gif, ffmpeg_exe)
        return gif_mb
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------
def parse_args() -> argparse.Namespace:
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="Retarget MediaPipe pose JSON onto Order66Rig in Blender 5.3.")
    ap.add_argument("--pose-json", type=str, required=True, help="Input order66_pose.json path")
    ap.add_argument("--clip-name", type=str, default="jedi_mocap_saber_combo", help="Action / clip name")
    ap.add_argument("--rig-type", choices=("jedi", "trooper"), default="jedi", help="Character rig & prop type")
    ap.add_argument("--out-glb", type=str, default="", help="Optional output Godot-ready GLB path")
    ap.add_argument("--out-gif", type=str, default="", help="Optional output preview GIF path")
    ap.add_argument("--out-contact-sheet", type=str, default="", help="Optional 4-frame contact sheet PNG path")
    ap.add_argument("--yaw-offset", type=str, default="auto", help="World Z yaw offset in deg or 'auto'")
    ap.add_argument("--root-xy-scale", type=float, default=0.70, help="Horizontal locomotion scale (0 = in-place)")
    ap.add_argument("--two-hand-snap", type=float, default=0.88, help="2-handed lightsaber hilt lock blend (0..1)")
    ap.add_argument("--gif-width", type=int, default=520, help="Preview render width (default: 520)")
    ap.add_argument("--gif-height", type=int, default=440, help="Preview render height (default: 440)")
    ap.add_argument("--gif-fps", type=int, default=24, help="Output GIF FPS (default: 24)")
    ap.add_argument("--camera-yaw", type=float, default=36.0, help="Preview camera yaw angle in deg (default: 36)")
    ap.add_argument("--saber-color", choices=("blue", "green", "purple", "red"), default="blue")
    ap.add_argument("--jedi-head", choices=("obiwan", "anakin", "mace"), default="anakin")
    ap.add_argument("--ffmpeg", type=str, default=str(DEFAULT_FFMPEG), help="Path to ffmpeg.exe")
    return ap.parse_args(argv)


def main() -> None:
    args = parse_args()
    pose_path = Path(args.pose_json).resolve()
    if not pose_path.exists():
        raise FileNotFoundError(f"Pose JSON not found: {pose_path}")

    with open(pose_path, "r", encoding="utf-8") as f:
        pose_data = json.load(f)
    src_fps = int(pose_data.get("fps", 30))

    # Load canonical Order66Rig for exact rest geometry & retargeting
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    arm_obj = bpy.data.objects["Order66Rig"]
    rig = RigInfo(arm_obj)

    frames, metrics = retarget_pose_json(
        pose_data=pose_data,
        rig=rig,
        rig_type=args.rig_type,
        yaw_offset=args.yaw_offset,
        root_xy_scale=args.root_xy_scale,
        two_hand_snap=args.two_hand_snap,
    )
    print(
        f"[RETARGET] {args.clip_name}: {metrics['frame_count']} frames @ {src_fps} FPS, "
        f"yaw_align={metrics['yaw_align_deg']} deg, 2H_grip={metrics['two_hand_pct']}%, "
        f"foot_sole_z=[{metrics['min_foot_sole_z']:.4f}, {metrics['max_foot_sole_z']:.4f}]m"
    )

    if args.out_glb:
        out_glb = Path(args.out_glb).resolve()
        size_b, max_jump = export_clip_glb(rig, frames, args.clip_name, src_fps, out_glb)
        print(f"[GLB] Exported {out_glb} ({size_b / 1024.0:.1f} KB, max_frame_jump={max_jump:.1f} deg)")

    out_gif = Path(args.out_gif).resolve() if args.out_gif else None
    out_sheet = Path(args.out_contact_sheet).resolve() if args.out_contact_sheet else None
    if out_gif is not None or out_sheet is not None:
        render_preview_outputs(
            frames=frames,
            clip_name=args.clip_name,
            fps=src_fps,
            rig_type=args.rig_type,
            out_gif=out_gif,
            out_contact_sheet=out_sheet,
            gif_w=args.gif_width,
            gif_h=args.gif_height,
            gif_fps=args.gif_fps,
            camera_yaw_deg=args.camera_yaw,
            saber_color=args.saber_color,
            jedi_head=args.jedi_head,
            ffmpeg_exe=Path(args.ffmpeg),
        )


if __name__ == "__main__":
    main()
