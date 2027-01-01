"""Build Ghost of Tsushima Jedi & Division/Battlefront Clone Trooper animations for Order 66.

Outputs:
  - assets/animations/jedi_anim_lib.glb    (27 named 60 FPS animations on Order66Rig)
  - assets/animations/trooper_anim_lib.glb (29 named 60 FPS animations on Order66Rig)
  - assets/animations/anim_metadata.json   (clip durations, loops, hit windows, apexes, footsteps)
  - _renders/anim_jedi_poses.png           (10-panel Jedi combat pose contact sheet)
  - _renders/anim_trooper_poses.png        (9-panel Clone Trooper tactical pose contact sheet)

Run with Blender 5.3.1:
  blender --background --python tools/blender/build_animations.py
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector
from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Paths & Global Constants
# ---------------------------------------------------------------------------
ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
CANONICAL_BLEND = ROOT / "tools" / "blender" / "canonical_rig.blend"
FBX_DIR = ROOT / "_tmp_unpack" / "hatch-obi-wan-kenobi" / "source" / "kenobi" / "animations"
MIXAMO_EXT_DIR = Path(r"C:\Users\roese\Tools\Order66Assets\mixamo_fbx")
QUATERNIUS_DIR = Path(r"C:\Users\roese\Tools\Order66Assets\quaternius_ual")
UAL1_GLTF = QUATERNIUS_DIR / "AnimationLibrary_Godot_Standard.gltf"
UAL2_FBX = QUATERNIUS_DIR / "UAL2_Standard.fbx"
ANIM_OUT_DIR = ROOT / "assets" / "animations"
JEDI_GLB = ANIM_OUT_DIR / "jedi_anim_lib.glb"
TROOPER_GLB = ANIM_OUT_DIR / "trooper_anim_lib.glb"
META_JSON = ANIM_OUT_DIR / "anim_metadata.json"
RENDER_DIR = ROOT / "_renders"
JEDI_SHEET = RENDER_DIR / "anim_jedi_poses.png"
TROOPER_SHEET = RENDER_DIR / "anim_trooper_poses.png"

FPS = 60
FOOT_SOLE_Z = 0.019  # Canonical ToeBase height above shoe sole Z=0

# Canonical armature space directions: Forward=-Y, Up=+Z, Left=+X, Right=-X
FWD = Vector((0.0, -1.0, 0.0))
BACK = Vector((0.0, 1.0, 0.0))
UP = Vector((0.0, 0.0, 1.0))
DOWN = Vector((0.0, 0.0, -1.0))
LEFT = Vector((1.0, 0.0, 0.0))
RIGHT = Vector((-1.0, 0.0, 0.0))

REQUIRED_JEDI_CLIPS = [
    "jedi_idle_ready", "jedi_walk", "jedi_walk_guard", "jedi_run", "jedi_sprint",
    "jedi_strafe_l", "jedi_strafe_r",
    "jedi_attack_light_1", "jedi_attack_light_2", "jedi_attack_light_3",
    "jedi_attack_heavy", "jedi_attack_stab",
    "jedi_deflect_high_l", "jedi_deflect_high_r", "jedi_deflect_mid",
    "jedi_dodge_f", "jedi_dodge_b", "jedi_dodge_l", "jedi_dodge_r",
    "jedi_force_push_charge", "jedi_force_push_release",
    "jedi_force_pull", "jedi_force_grab_hold",
    "jedi_jump_launch", "jedi_jump_air", "jedi_jump_land",
    "jedi_hit_react", "jedi_death",
    # v2.2.0 Phase 1A (A2/A3/A4) additions -- exact names consumed by Phase 2 runtime code
    "jedi_guard_idle", "jedi_walk_back", "jedi_turn_90_l", "jedi_turn_90_r",
    "jedi_deflect_low_l", "jedi_deflect_low_r", "jedi_deflect_overhead",
    "jedi_riposte", "jedi_pull_slash", "jedi_air_slash",
    "jedi_parry_recoil_l", "jedi_parry_recoil_r",
    "jedi_stagger_heavy", "jedi_guard_break",
    "jedi_clash_break_win", "jedi_clash_break_lose",
    "jedi_getup_front", "jedi_getup_back",
]

LOCOMOTION_CLIPS = {
    "jedi_walk",
    "jedi_walk_guard",
    "jedi_run",
    "jedi_sprint",
    "jedi_strafe_l",
    "jedi_strafe_r",
    "trooper_walk",
    "trooper_run",
    "trooper_sprint",
    "trooper_strafe_l",
    "trooper_strafe_r",
    "trooper_crouch_walk",
    "trooper_cover_low_move_l",
    "trooper_cover_low_move_r",
    "jedi_walk_back",
    "trooper_walk_back",
    "trooper_cover_high_move_l",
    "trooper_cover_high_move_r",
}

# Forward/back locomotion cycles phase-synced so Left-foot heel contact sits at normalized phase 0.0
PHASE_SYNC_CLIPS = (
    "jedi_walk", "jedi_walk_guard", "jedi_run", "jedi_sprint", "jedi_walk_back",
    "jedi_strafe_l", "jedi_strafe_r",
    "trooper_walk", "trooper_run", "trooper_sprint", "trooper_walk_back",
    "trooper_strafe_l", "trooper_strafe_r", "trooper_crouch_walk",
    "trooper_cover_low_move_l", "trooper_cover_low_move_r",
    "trooper_cover_high_move_l", "trooper_cover_high_move_r",
)

# Additive delta clips: clip -> reference pose clip (q_ref^-1 * q_frame, AnimationNodeAdd2-ready)
ADDITIVE_CLIPS = {
    "trooper_fire_recoil_add": "trooper_aim_idle",
    "trooper_hit_react_front": "trooper_aim_idle",
    "trooper_hit_react_back": "trooper_aim_idle",
    "trooper_hit_react_left": "trooper_aim_idle",
    "trooper_hit_react_right": "trooper_aim_idle",
}

REQUIRED_TROOPER_CLIPS = [
    "trooper_idle_rifle", "trooper_aim_idle", "trooper_walk", "trooper_run",
    "trooper_sprint", "trooper_strafe_l", "trooper_strafe_r",
    "trooper_crouch_idle", "trooper_crouch_walk",
    "trooper_cover_low_idle_l", "trooper_cover_low_idle_r",
    "trooper_cover_low_move_l", "trooper_cover_low_move_r",
    "trooper_cover_high_idle_l", "trooper_cover_high_idle_r",
    "trooper_cover_peek_aim_l", "trooper_cover_peek_aim_r",
    "trooper_cover_peek_top",
    "trooper_vault_low", "trooper_climb_high",
    "trooper_dodge_roll_f", "trooper_dodge_roll_b",
    "trooper_dodge_roll_l", "trooper_dodge_roll_r",
    "trooper_fire_recoil", "trooper_melee_bash",
    "trooper_force_grabbed", "trooper_force_thrown", "trooper_death",
    # v2.2.0 Phase 1A (A2/A3/A4) additions -- exact names consumed by Phase 2 runtime code
    "trooper_climb_mantle",
    "trooper_walk_back", "trooper_turn_90_l", "trooper_turn_90_r",
    "trooper_fire_recoil_add",
    "trooper_cover_high_move_l", "trooper_cover_high_move_r",
    "trooper_cover_enter", "trooper_cover_exit",
    "trooper_hit_react_front", "trooper_hit_react_back",
    "trooper_hit_react_left", "trooper_hit_react_right",
    "trooper_stagger_front", "trooper_stagger_back",
    "trooper_getup_front", "trooper_getup_back",
    "trooper_grab_enter",
]

FINGER_CHAINS_R = [
    ("RightHandThumb1", "RightHandThumb2", "RightHandThumb3"),
    ("RightHandIndex1", "RightHandIndex2", "RightHandIndex3"),
    ("RightHandMiddle1", "RightHandMiddle2", "RightHandMiddle3"),
    ("RightHandRing1", "RightHandRing2", "RightHandRing3"),
    ("RightHandPinky1", "RightHandPinky2", "RightHandPinky3"),
]
FINGER_CHAINS_L = [
    ("LeftHandThumb1", "LeftHandThumb2", "LeftHandThumb3"),
    ("LeftHandIndex1", "LeftHandIndex2", "LeftHandIndex3"),
    ("LeftHandMiddle1", "LeftHandMiddle2", "LeftHandMiddle3"),
    ("LeftHandRing1", "LeftHandRing2", "LeftHandRing3"),
    ("LeftHandPinky1", "LeftHandPinky2", "LeftHandPinky3"),
]
ROBE_BONES = ("RobeFrontL", "RobeFrontR", "RobeBackL", "RobeBackR")

# v2.2.0 footstep detector spacing rules (seconds)
LOCO_MIN_STEP_SPACING = 0.16   # locomotion cycles (walk / run / sprint / strafe / back-pedal)
AGILE_MIN_STEP_SPACING = 0.12  # dodges, rolls, attacks, reactions, get-ups

UPPER_BODY_BONES = {
    "Spine1", "Spine2", "Neck", "Head", "HeadTop_End",
    "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
    "RightShoulder", "RightArm", "RightForeArm", "RightHand",
}
for _chain in FINGER_CHAINS_R + FINGER_CHAINS_L:
    for _b in _chain:
        UPPER_BODY_BONES.add(_b)
        UPPER_BODY_BONES.add(_b[:-1] + "4")


# ---------------------------------------------------------------------------
# Math & Easing Utilities
# ---------------------------------------------------------------------------
def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else (hi if v > hi else v)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def vlerp(a: Vector, b: Vector, t: float) -> Vector:
    return a.lerp(b, t)


def v3(x: float, y: float, z: float) -> Vector:
    return Vector((x, y, z))


def safe_norm(v: Vector, fallback: Vector = FWD) -> Vector:
    ln = v.length
    if ln < 1e-6:
        return fallback.copy()
    return v / ln


def slerp_dir(a: Vector, b: Vector, t: float) -> Vector:
    """Spherical linear interpolation of two unit direction vectors."""
    ua = safe_norm(a)
    ub = safe_norm(b)
    dot = clamp(ua.dot(ub), -1.0, 1.0)
    if dot > 0.9995:
        return safe_norm(ua.lerp(ub, t))
    if dot < -0.9995:
        # Pick orthogonal pivot through UP or FWD
        ortho = UP if abs(ua.dot(UP)) < 0.9 else LEFT
        axis = safe_norm(ua.cross(ortho))
        return safe_norm(Quaternion(axis, math.pi * t) @ ua)
    theta = math.acos(dot)
    sin_t = math.sin(theta)
    w0 = math.sin((1.0 - t) * theta) / sin_t
    w1 = math.sin(t * theta) / sin_t
    return safe_norm(ua * w0 + ub * w1)


def ease(t: float, mode: str = "smooth") -> float:
    """Ghost of Tsushima animation timing curves."""
    t = clamp(t, 0.0, 1.0)
    if mode == "linear":
        return t
    if mode == "smooth":
        return t * t * (3.0 - 2.0 * t)
    if mode == "smoother":
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)
    if mode == "coil_in":
        # Slow heavy windup anticipation into poised peak
        return 1.0 - (1.0 - t) ** 2.6
    if mode == "snap_attack":
        # Explosive Ghost of Tsushima snap: smooth 0-velocity launch (zero f0->f1 pop) -> blazing mid-strike burst -> tight arrest!
        ts = t * t * (3.0 - 2.0 * t)
        return 1.0 - (1.0 - ts) ** 2.2
    if mode == "whip":
        # Accelerates sharply through mid-swing, decelerates cleanly at arrest
        if t < 0.5:
            return 8.0 * t * t * t * t
        u = 1.0 - t
        return 1.0 - 8.0 * u * u * u * u
    if mode == "overshoot":
        # Crisp martial arrest with slight damped overshoot
        c1 = 1.25
        c3 = c1 + 1.0
        u = t - 1.0
        return 1.0 + c3 * u * u * u + c1 * u * u
    if mode == "ease_in":
        return t * t * t
    if mode == "ease_out":
        return 1.0 - (1.0 - t) ** 3.0
    return t * t * (3.0 - 2.0 * t)


def char_rot_matrix(pitch_deg: float = 0.0, yaw_deg: float = 0.0, roll_deg: float = 0.0) -> Matrix:
    """Intuitive character-space 3x3 rotation matrix.

    Conventions (character faces -Y, up=+Z, left=+X):
      - pitch_deg > 0 : lean / pitch FORWARD (bowing toward -Y)
      - yaw_deg   > 0 : turn LEFT (counter-clockwise around +Z, toward +X)
      - roll_deg  > 0 : tilt / bank LEFT (left shoulder dips down toward +X)
    Rotation order: Yaw(Z) @ Roll(-Y) @ Pitch(-X) so yaw is always world-upright.
    """
    # Forward pitch tilts +Z toward -Y -> rotation around +X by +angle! Wait:
    # Check right-hand rule around +X: (0,0,1) rotated by +theta around +X -> (0, -sin, cos) -> tilts toward -Y!
    # Check right-hand rule around +Z: (0,-1,0) rotated by +theta around +Z -> (+sin, -cos, 0) -> turns toward +X (LEFT)!
    # Check right-hand rule around -Y (forward): (0,0,1) rotated by +theta around -Y -> (+sin, 0, cos) -> tilts toward +X (LEFT)!
    rz = Matrix.Rotation(math.radians(yaw_deg), 3, "Z")
    ry = Matrix.Rotation(math.radians(-roll_deg), 3, "Y")
    rx = Matrix.Rotation(math.radians(pitch_deg), 3, "X")
    return rz @ ry @ rx


def basis_from_y_and_z(y_dir: Vector, z_hint: Vector) -> Matrix:
    """Orthonormal 3x3 matrix with column 1 = +Y and column 2 aligned near z_hint."""
    y = safe_norm(y_dir, UP)
    z = z_hint - y * z_hint.dot(y)
    if z.length < 1e-5:
        fb = FWD if abs(y.dot(FWD)) < 0.9 else LEFT
        z = fb - y * fb.dot(y)
    z = safe_norm(z)
    x = safe_norm(y.cross(z))
    z = safe_norm(x.cross(y))
    return Matrix((
        (x.x, y.x, z.x),
        (x.y, y.y, z.y),
        (x.z, y.z, z.z),
    ))


def basis_from_y_and_x(y_dir: Vector, x_hint: Vector) -> Matrix:
    """Orthonormal 3x3 matrix with column 1 = +Y and column 0 aligned near x_hint."""
    y = safe_norm(y_dir, UP)
    x = x_hint - y * x_hint.dot(y)
    if x.length < 1e-5:
        fb = LEFT if abs(y.dot(LEFT)) < 0.9 else UP
        x = fb - y * fb.dot(y)
    x = safe_norm(x)
    z = safe_norm(x.cross(y))
    x = safe_norm(y.cross(z))
    return Matrix((
        (x.x, y.x, z.x),
        (x.y, y.y, z.y),
        (x.z, y.z, z.z),
    ))


def normalize_bone_name(name: str) -> str:
    if name.startswith("mixamorig:"):
        return name[10:]
    if name.startswith("mixamorig_"):
        return name[10:]
    return name


# ---------------------------------------------------------------------------
# Canonical Rig Introspection & Pose-Basis Math
# ---------------------------------------------------------------------------
class RigInfo:
    """Caches exact rest geometry of Order66Rig from canonical_rig.blend."""

    def __init__(self, arm_obj: bpy.types.Object):
        self.arm_name = arm_obj.name
        self.bones_order: List[str] = []
        self.parent: Dict[str, Optional[str]] = {}
        self.rest_R: Dict[str, Matrix] = {}
        self.rest_P: Dict[str, Vector] = {}
        self.rest_tail: Dict[str, Vector] = {}
        self.rest_len: Dict[str, float] = {}
        self.local_head_offset: Dict[str, Vector] = {}
        self.local_rest_R: Dict[str, Matrix] = {}

        # Topological order (parent always before child)
        visited = set()

        def visit(b):
            if b.name in visited:
                return
            if b.parent is not None:
                visit(b.parent)
            visited.add(b.name)
            self.bones_order.append(b.name)

        for b in arm_obj.data.bones:
            visit(b)

        for name in self.bones_order:
            b = arm_obj.data.bones[name]
            p = b.parent.name if b.parent else None
            self.parent[name] = p
            self.rest_R[name] = b.matrix_local.to_3x3().copy()
            self.rest_P[name] = b.head_local.copy()
            self.rest_tail[name] = b.tail_local.copy()
            self.rest_len[name] = b.length
            if p is None:
                self.local_head_offset[name] = b.head_local.copy()
                self.local_rest_R[name] = self.rest_R[name].copy()
            else:
                R_p = self.rest_R[p]
                self.local_head_offset[name] = R_p.transposed() @ (b.head_local - self.rest_P[p])
                self.local_rest_R[name] = R_p.transposed() @ self.rest_R[name]

        # Foot geometry helpers
        self.l_ball_to_ankle = self.rest_P["LeftFoot"] - self.rest_P["LeftToeBase"]
        self.r_ball_to_ankle = self.rest_P["RightFoot"] - self.rest_P["RightToeBase"]
        self.hips_z_rest = self.rest_P["Hips"].z
        self.canon_span = self.rest_tail["Head"].z - self.rest_P["LeftToeBase"].z

    def fk_positions(self, world_R: Dict[str, Matrix], hips_pos: Vector) -> Dict[str, Vector]:
        """Forward-kinematics head positions in armature space from world bone rotations."""
        pos: Dict[str, Vector] = {}
        for name in self.bones_order:
            p = self.parent[name]
            if p is None:
                pos[name] = hips_pos.copy()
            else:
                pos[name] = pos[p] + world_R[p] @ self.local_head_offset[name]
        return pos

    def world_to_pose_basis(
        self, world_R: Dict[str, Matrix], hips_pos: Vector
    ) -> Tuple[Vector, Dict[str, Quaternion]]:
        """Convert armature-space bone rotations + Hips pos to exact Blender pose-basis values."""
        hips_loc = self.rest_R["Hips"].transposed() @ (hips_pos - self.rest_P["Hips"])
        quats: Dict[str, Quaternion] = {}
        for name in self.bones_order:
            p = self.parent[name]
            if p is None:
                R_basis = self.rest_R[name].transposed() @ world_R[name]
            else:
                R_basis = (
                    self.rest_R[name].transposed()
                    @ self.rest_R[p]
                    @ world_R[p].transposed()
                    @ world_R[name]
                )
            quats[name] = R_basis.to_quaternion().normalized()
        return hips_loc, quats

    def pose_basis_to_world(
        self, hips_loc: Vector, quats: Dict[str, Quaternion]
    ) -> Tuple[Vector, Dict[str, Matrix]]:
        """Inverse of world_to_pose_basis: reconstruct world rotations & Hips pos."""
        hips_pos = self.rest_P["Hips"] + self.rest_R["Hips"] @ hips_loc
        world_R: Dict[str, Matrix] = {}
        for name in self.bones_order:
            p = self.parent[name]
            R_b = quats[name].to_matrix()
            if p is None:
                world_R[name] = self.rest_R[name] @ R_b
            else:
                world_R[name] = world_R[p] @ self.local_rest_R[name] @ R_b
        return hips_pos, world_R


# ---------------------------------------------------------------------------
# Analytic 2-Bone IK & Anatomical Limb Solvers
# ---------------------------------------------------------------------------
def solve_2bone_ik(
    root: Vector, target: Vector, l1: float, l2: float, pole_dir: Vector
) -> Tuple[Vector, Vector]:
    """Analytic 2-bone IK returning (mid_joint_pos, clamped_end_pos)."""
    vec = target - root
    dist = vec.length
    min_d = abs(l1 - l2) + 0.018
    max_d = (l1 + l2) * 0.992
    if dist < 1e-6:
        u = safe_norm(pole_dir, DOWN)
        dist = min_d
    else:
        u = vec / dist
        dist = clamp(dist, min_d, max_d)

    end_pos = root + u * dist
    cos_a = clamp((l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist), -1.0, 1.0)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    p_perp = pole_dir - u * pole_dir.dot(u)
    if p_perp.length < 1e-5:
        fb = FWD if abs(u.dot(FWD)) < 0.85 else LEFT
        p_perp = fb - u * fb.dot(u)
    p_perp = safe_norm(p_perp)

    mid = root + u * (l1 * cos_a) + p_perp * (l1 * sin_a)
    return mid, end_pos


def build_hand_world_R(
    side: str,
    grip_axis: Vector,
    palm_hint: Vector,
    finger_hint: Optional[Vector] = None,
    prev_palm: Optional[Vector] = None,
) -> Matrix:
    """Build exact world rotation for RightHand or LeftHand with singularity-free palm continuity.

    Canonical bone axes:
      - RightHand: +X = thumb/radial side, +Y = knuckles/fingers, +Z = out of palm
      - LeftHand:  -X = thumb/radial side (+X = pinky side), +Y = fingers, +Z = out of palm
    """
    thumb_dir = safe_norm(grip_axis, UP)
    x_dir = thumb_dir if side == "R" else -thumb_dir

    if finger_hint is not None:
        y = finger_hint - x_dir * finger_hint.dot(x_dir)
        if y.length < 1e-4:
            y = palm_hint.cross(x_dir)
        y = safe_norm(y)
        z = safe_norm(x_dir.cross(y))
        y = safe_norm(z.cross(x_dir))
    else:
        ph = safe_norm(palm_hint, UP)
        # Smooth singularity guard: if palm_hint approaches parallel to x_dir, blend smoothly toward previous palm!
        z_raw = ph - x_dir * ph.dot(x_dir)
        if prev_palm is not None:
            zp = prev_palm - x_dir * prev_palm.dot(x_dir)
            if zp.length > 1e-4:
                zp = safe_norm(zp)
                if z_raw.length < 0.45:
                    w = clamp((0.45 - z_raw.length) / 0.35, 0.0, 1.0)
                    z_raw = safe_norm(z_raw, zp).lerp(zp, w)
        if z_raw.length < 1e-4:
            fb = UP if abs(x_dir.dot(UP)) < 0.85 else FWD
            z_raw = fb - x_dir * fb.dot(x_dir)
        z = safe_norm(z_raw)
        y = safe_norm(z.cross(x_dir))
        z = safe_norm(x_dir.cross(y))

    return Matrix((
        (x_dir.x, y.x, z.x),
        (x_dir.y, y.y, z.y),
        (x_dir.z, y.z, z.z),
    ))


def get_finger_preset_params(side: str, preset: str) -> List[Tuple[float, float, float, float]]:
    """Return 5x4 finger joint angles (j1, j2, j3, spread_z) in degrees for continuous blending."""
    s = 1.0 if side == "R" else -1.0
    if preset == "grip_saber":
        # Ergonomic ~3.8cm lightsaber hilt wrap: opposed thumb across index/middle knuckles
        # and graduated phalange curls around hilt circumference (no clenched-fist core clipping).
        return [
            (26.0, 30.0, 22.0, 36.0 * s),
            (64.0, 78.0, 50.0, -3.0 * s),
            (68.0, 82.0, 54.0, 0.0),
            (71.0, 84.0, 56.0, 2.5 * s),
            (74.0, 82.0, 54.0, 5.0 * s),
        ]
    if preset == "grip_rifle_r":
        return [
            (14.0, 14.0, 10.0, 26.0),
            (22.0, 38.0, 24.0, -4.0),
            (78.0, 86.0, 58.0, 0.0),
            (82.0, 88.0, 60.0, 0.0),
            (84.0, 86.0, 58.0, 0.0),
        ]
    if preset == "grip_rifle_l":
        return [
            (12.0, 12.0, 10.0, -26.0),
            (52.0, 64.0, 42.0, 2.0),
            (58.0, 68.0, 44.0, 0.0),
            (62.0, 70.0, 46.0, -2.0),
            (64.0, 68.0, 44.0, -4.0),
        ]
    if preset == "force_open":
        s = 1.0 if side == "L" else -1.0
        return [
            (-12.0, -4.0, 0.0, -18.0 * s),
            (-10.0, -4.0, 0.0, -10.0 * s),
            (-12.0, -4.0, 0.0, 0.0),
            (-10.0, -4.0, 0.0, 9.0 * s),
            (-8.0, -2.0, 0.0, 18.0 * s),
        ]
    if preset == "force_claw":
        s = 1.0 if side == "L" else -1.0
        return [
            (24.0, 26.0, 16.0, -12.0 * s),
            (28.0, 46.0, 34.0, -8.0 * s),
            (32.0, 52.0, 38.0, 0.0),
            (36.0, 54.0, 40.0, 7.0 * s),
            (40.0, 56.0, 40.0, 14.0 * s),
        ]
    if preset == "grab_ledge":
        return [
            (18.0, 18.0, 12.0, 0.0),
            (52.0, 68.0, 48.0, 0.0),
            (54.0, 70.0, 50.0, 0.0),
            (56.0, 70.0, 50.0, 0.0),
            (58.0, 68.0, 48.0, 0.0),
        ]
    return [
        (16.0, 12.0, 8.0, 0.0),
        (22.0, 26.0, 16.0, 0.0),
        (28.0, 32.0, 20.0, 0.0),
        (34.0, 38.0, 24.0, 0.0),
        (40.0, 42.0, 28.0, 0.0),
    ]


def apply_finger_preset(
    rig: RigInfo, world_R: Dict[str, Matrix], side: str, preset_or_blend
) -> None:
    """Apply realistic finger curl/splay presets (or smooth interpolated blends) onto Hand* bones."""
    chains = FINGER_CHAINS_R if side == "R" else FINGER_CHAINS_L
    if isinstance(preset_or_blend, tuple) and len(preset_or_blend) == 3:
        p_a, p_b, alpha = preset_or_blend
        pa = get_finger_preset_params(side, p_a)
        pb = get_finger_preset_params(side, p_b)
        params = [
            (
                lerp(a[0], b[0], alpha),
                lerp(a[1], b[1], alpha),
                lerp(a[2], b[2], alpha),
                lerp(a[3], b[3], alpha),
            )
            for a, b in zip(pa, pb)
        ]
    else:
        params = get_finger_preset_params(side, str(preset_or_blend))

    for chain_idx, (chain, (j1, j2, j3, spz)) in enumerate(zip(chains, params)):
        degs = (j1, j2, j3)
        # Thumb wraps inward across the palm via local +Z adduction (R: +, L: -) on all 3 phalanges.
        thumb_z = (spz, spz * 0.727, spz * 0.773) if chain_idx == 0 else (spz, 0.0, 0.0)
        for idx, bname in enumerate(chain):
            p = rig.parent[bname]
            R_curl = Matrix.Rotation(math.radians(degs[idx]), 3, "X")
            tz = thumb_z[idx]
            if abs(tz) > 1e-3:
                R_curl = Matrix.Rotation(math.radians(tz), 3, "Z") @ R_curl
            world_R[bname] = world_R[p] @ rig.local_rest_R[bname] @ R_curl
        end_bone = chain[-1][:-1] + "4"
        if end_bone in rig.parent:
            p = rig.parent[end_bone]
            world_R[end_bone] = world_R[p] @ rig.local_rest_R[end_bone]


def solve_arm_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    spine2_pos: Vector,
    side: str,
    hand_target: Vector,
    elbow_pole: Vector,
    hand_world_R: Matrix,
    shrug_factor: float = 0.25,
) -> None:
    """Solve clavicle follow-through + 2-bone analytic arm IK + forearm twist blend."""
    sh_name = "LeftShoulder" if side == "L" else "RightShoulder"
    arm_name = "LeftArm" if side == "L" else "RightArm"
    fa_name = "LeftForeArm" if side == "L" else "RightForeArm"
    hand_name = "LeftHand" if side == "L" else "RightHand"

    # Base shoulder orientation from Spine2
    R_sh_base = world_R["Spine2"] @ rig.local_rest_R[sh_name]
    sh_head = spine2_pos + world_R["Spine2"] @ rig.local_head_offset[sh_name]
    sh_rest_dir = safe_norm(R_sh_base.col[1])

    # Subtle clavicle elevation/protraction toward hand target (natural martial mechanics!)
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

    # Compute bend plane vector pointing toward elbow from arm_head -> end_pos line
    arm_line = safe_norm(end_pos - arm_head, u_dir)
    elbow_out = (elbow_pos - arm_head) - arm_line * (elbow_pos - arm_head).dot(arm_line)
    if elbow_out.length < 1e-4:
        elbow_out = elbow_pole
    elbow_out = safe_norm(elbow_out, elbow_pole)

    # Canonical arm axes: LeftArm +X = elbow_out, RightArm -X = elbow_out
    x_arm = elbow_out if side == "L" else -elbow_out
    R_arm = basis_from_y_and_x(u_dir, x_arm)
    R_fa_base = basis_from_y_and_x(f_dir, x_arm)

    # Smooth C-infinity periodic pronation/supination twist blend onto ForeArm (zero branch-cut jumps at +/-180 deg!)
    hand_x = hand_world_R.col[0]
    hand_x_proj = hand_x - f_dir * hand_x.dot(f_dir)
    if hand_x_proj.length > 0.20:
        hand_x_proj = safe_norm(hand_x_proj)
        fa_x = R_fa_base.col[0]
        dot_x = clamp(fa_x.dot(hand_x_proj), -1.0, 1.0)
        cross_x = fa_x.cross(hand_x_proj)
        raw_twist = math.atan2(cross_x.dot(f_dir), dot_x)
        # Smooth sinusoidal falloff vanishes smoothly at +/-180 deg, zero branch-cut flip!
        smooth_twist = math.radians(48.0) * math.sin(raw_twist)
        R_fa = Matrix.Rotation(smooth_twist, 3, f_dir) @ R_fa_base
    else:
        R_fa = R_fa_base

    world_R[arm_name] = R_arm
    world_R[fa_name] = R_fa
    world_R[hand_name] = hand_world_R


def solve_leg_ik(
    rig: RigInfo,
    world_R: Dict[str, Matrix],
    hips_pos: Vector,
    side: str,
    foot_ball_pos: Vector,
    foot_yaw_deg: float,
    foot_pitch_deg: float,
    knee_pole_hint: Optional[Vector] = None,
    toe_flat_on_ground: bool = True,
    foot_roll_deg: float = 0.0,
) -> None:
    """Solve 2-bone analytic leg IK with exact ball-of-foot pivot & flat toe grounding."""
    up_name = "LeftUpLeg" if side == "L" else "RightUpLeg"
    lo_name = "LeftLeg" if side == "L" else "RightLeg"
    ft_name = "LeftFoot" if side == "L" else "RightFoot"
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"
    ball_to_ankle = rig.l_ball_to_ankle if side == "L" else rig.r_ball_to_ankle

    # Foot orientation in armature space:
    # foot_pitch_deg > 0 lifts the HEEL up while pivoting around the ball of the foot!
    # Wait: ankle is behind (+Y) and above (+Z) the ball. Tilting ankle forward-up around +X by +angle:
    # Check: (0, +0.14, +0.096) rotated by +theta around +X -> (0, y*c - z*s, y*s + z*c) -> Z INCREASES (heel lifts)!
    R_foot_delta = (
        Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
        @ Matrix.Rotation(math.radians(-foot_roll_deg), 3, "Y")
        @ Matrix.Rotation(math.radians(foot_pitch_deg), 3, "X")
    )
    ankle_target = foot_ball_pos + R_foot_delta @ ball_to_ankle

    hip_head = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_name]
    l1 = rig.rest_len[up_name]
    l2 = rig.rest_len[lo_name]

    if knee_pole_hint is None:
        # Default anatomical knee tracks cleanly over the foot (never bow-legged!)
        out_x = 0.06 if side == "L" else -0.06
        knee_pole = R_foot_delta @ Vector((out_x, -1.0, 0.10))
    else:
        knee_pole = knee_pole_hint

    knee_pos, ankle_pos = solve_2bone_ik(hip_head, ankle_target, l1, l2, knee_pole)
    u_dir = safe_norm(knee_pos - hip_head)
    l_dir = safe_norm(ankle_pos - knee_pos)

    # Leg line -> knee forward plane vector (canonical leg +Z = forward out of knee!)
    leg_line = safe_norm(ankle_pos - hip_head, u_dir)
    knee_out = (knee_pos - hip_head) - leg_line * (knee_pos - hip_head).dot(leg_line)
    if knee_out.length < 1e-4:
        knee_out = knee_pole
    knee_out = safe_norm(knee_out, knee_pole)

    world_R[up_name] = basis_from_y_and_z(u_dir, knee_out)
    world_R[lo_name] = basis_from_y_and_z(l_dir, knee_out)
    world_R[ft_name] = R_foot_delta @ rig.rest_R[ft_name]

    # Toe stays flat on floor if planted and heel lifted (foot_pitch_deg > 0)
    if toe_flat_on_ground and foot_ball_pos.z <= FOOT_SOLE_Z + 0.025 and foot_pitch_deg > 0.0:
        R_toe_world = (
            Matrix.Rotation(math.radians(foot_yaw_deg), 3, "Z")
            @ Matrix.Rotation(math.radians(-foot_roll_deg * 0.5), 3, "Y")
            @ rig.rest_R[toe_name]
        )
    else:
        R_toe_world = R_foot_delta @ rig.rest_R[toe_name]
    world_R[toe_name] = R_toe_world
    world_R[end_name] = world_R[toe_name] @ rig.local_rest_R[end_name]


# ---------------------------------------------------------------------------
# Declarative High-Level Pose Specification & Solver
# ---------------------------------------------------------------------------
def make_pose(**overrides) -> dict:
    """Create a complete declarative pose spec in clean armature space."""
    base = {
        # Hips position (x, y, z) and rotation (pitch_fwd, yaw_left, roll_left) in degrees
        "hips_pos": v3(0.0, 0.0, 0.96),
        "hips_rot": (0.0, 0.0, 0.0),
        # Cumulative extra body spin/roll in degrees (supports smooth >180 deg spins & rolls!)
        "body_spin_yaw": 0.0,
        "body_roll_pitch": 0.0,
        "body_roll_side": 0.0,
        "body_roll_pivot": None,  # Optional world pivot for tumbling/rolling
        # Spine rotation relative to Hips (distributed smoothly across Spine/Spine1/Spine2)
        "spine_rot": (4.0, 0.0, 0.0),
        # Head rotation in WORLD/character space (pitch, yaw, roll) -> auto-tracks target!
        "head_rot": (0.0, 0.0, 0.0),
        "head_world_lock": True,  # Keep gaze steady on horizon/target unless tumbling/dying
        # Feet (ball of foot at Z=FOOT_SOLE_Z sits flush on Z=0 floor!)
        "l_foot": v3(0.18, -0.06, FOOT_SOLE_Z),
        "l_foot_yaw": 10.0,
        "l_foot_pitch": 0.0,
        "l_foot_roll": 0.0,
        "l_knee_pole": None,
        "r_foot": v3(-0.18, 0.08, FOOT_SOLE_Z),
        "r_foot_yaw": -14.0,
        "r_foot_pitch": 0.0,
        "r_foot_roll": 0.0,
        "r_knee_pole": None,
        "toe_flat": True,
        # Upper-body weapon/arm mode:
        #   "saber_2h" : Both hands locked onto lightsaber hilt (hilt_pos, blade_dir)
        #   "saber_1h" : Right hand on saber (hilt_pos, blade_dir), Left hand independent (l_hand_pos, l_hand_dir, l_palm_dir)
        #   "rifle_2h" : Both hands locked onto DC-15S rifle (rifle_pos, rifle_dir, rifle_up)
        #   "free"     : Independent Right & Left hand IK targets
        "arm_mode": "saber_2h",
        # Lightsaber controls
        "hilt_pos": v3(-0.06, -0.34, 1.09),
        "blade_dir": safe_norm(v3(0.36, -0.80, 0.48)),
        "hilt_palm_hint": v3(0.65, 0.35, -0.40),
        "hilt_grip_sep": 0.135,
        # Rifle controls (DC-15S: 0.304m wrist spacing yields ~0.266m palm-to-palm matching DC15S_FOREND_LOCAL)
        "rifle_pos": v3(-0.175, -0.255, 1.32),
        "rifle_dir": safe_norm(v3(0.0, -1.0, 0.0)),
        "rifle_up": UP.copy(),
        "rifle_fore_dist": 0.304,
        # Independent hand targets (used in saber_1h for L, or free for both)
        "r_hand_pos": v3(-0.28, -0.22, 1.08),
        "r_hand_grip": safe_norm(v3(0.0, -0.6, 0.8)),
        "r_hand_palm": LEFT.copy(),
        "l_hand_pos": v3(0.28, -0.22, 1.08),
        "l_hand_grip": safe_norm(v3(0.0, -0.6, 0.8)),
        "l_hand_palm": RIGHT.copy(),
        # Elbow pole hints
        "r_elbow_pole": v3(-0.75, 0.55, -0.35),
        "l_elbow_pole": v3(0.75, 0.55, -0.35),
        # Clavicle follow-through
        "shrug": 0.24,
        # Finger presets
        "r_fingers": "grip_saber",
        "l_fingers": "grip_saber",
    }
    base.update(overrides)
    return base


def compute_spec_hand_Rs(s: dict) -> Tuple[Vector, Matrix, Vector, Matrix]:
    """Compute canonical local (r_pos, R_rh, l_pos, R_lh) for any pose spec cleanly before body tumble."""
    m = s["arm_mode"]
    if m == "saber_2h":
        bd = safe_norm(s["blade_dir"])
        ph = safe_norm(s["hilt_palm_hint"])
        R_rh = build_hand_world_R("R", bd, ph)
        R_lh = build_hand_world_R("L", bd, -ph)
        rp = s["hilt_pos"].copy()
        # Exact coaxial centering of opposing RightHand (+0.080Y, +0.020Z) and LeftHand (+0.086Y, -0.020Z) fists
        lp = rp - bd * s["hilt_grip_sep"] + R_rh.col[2] * 0.040 - R_rh.col[1] * 0.006
        return rp, R_rh, lp, R_lh
    if m == "saber_1h":
        bd = safe_norm(s["blade_dir"])
        ph = safe_norm(s["hilt_palm_hint"])
        return (
            s["hilt_pos"].copy(),
            build_hand_world_R("R", bd, ph),
            s["l_hand_pos"].copy(),
            build_hand_world_R("L", safe_norm(s["l_hand_grip"]), safe_norm(s["l_hand_palm"])),
        )
    if m == "rifle_2h":
        rd = safe_norm(s["rifle_dir"])
        ru = safe_norm(s["rifle_up"])
        r_left = safe_norm(ru.cross(rd), LEFT)
        ru = safe_norm(rd.cross(r_left), UP)
        rp = s["rifle_pos"].copy()
        lp = rp + rd * s["rifle_fore_dist"] - ru * 0.025 + r_left * 0.015
        return (
            rp,
            build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left),
            lp,
            build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru),
        )
    return (
        s["r_hand_pos"].copy(),
        build_hand_world_R("R", safe_norm(s["r_hand_grip"]), safe_norm(s["r_hand_palm"])),
        s["l_hand_pos"].copy(),
        build_hand_world_R("L", safe_norm(s["l_hand_grip"]), safe_norm(s["l_hand_palm"])),
    )


def slerp_mat3(ma: Matrix, mb: Matrix, t: float) -> Matrix:
    """Shortest-arc geodesic SLERP between two 3x3 rotation matrices (zero singularities!)."""
    qa = ma.to_quaternion().normalized()
    qb = mb.to_quaternion().normalized()
    if qa.dot(qb) < 0.0:
        qb = -qb
    return qa.slerp(qb, clamp(t, 0.0, 1.0)).to_matrix()
def interp_pose_spec(a: dict, b: dict, t: float, whip_lag: float = 0.0) -> dict:
    """Smoothly interpolate two declarative pose specs with optional Ghost of Tsushima kinetic whip lag!

    When whip_lag > 0 (e.g. 0.18 on fast slashes):
      - Hips lead slightly ahead of t
      - Spine follows near t
      - Arms & blade trail slightly behind then whip explosively to catch up at t=1!
    """
    t_hips = clamp(t * (1.0 + whip_lag) if t < 0.85 else lerp(t * (1.0 + whip_lag), 1.0, (t - 0.85) / 0.15), 0.0, 1.0)
    t_spine = t
    t_arms = clamp(t ** (1.0 + whip_lag * 1.4), 0.0, 1.0)

    def lerp_tup3(k, tt):
        va, vb = a[k], b[k]
        return (lerp(va[0], vb[0], tt), lerp(va[1], vb[1], tt), lerp(va[2], vb[2], tt))

    def lerp_opt_vec(k, tt):
        va, vb = a[k], b[k]
        if va is None and vb is None:
            return None
        if va is None:
            return vb.copy()
        if vb is None:
            return va.copy()
        return safe_norm(vlerp(va, vb, tt))

    out = dict(b if t >= 0.5 else a)
    out["hips_pos"] = vlerp(a["hips_pos"], b["hips_pos"], t_hips)
    out["hips_rot"] = lerp_tup3("hips_rot", t_hips)
    out["body_spin_yaw"] = lerp(a["body_spin_yaw"], b["body_spin_yaw"], t_hips)
    out["body_roll_pitch"] = lerp(a["body_roll_pitch"], b["body_roll_pitch"], t_hips)
    out["body_roll_side"] = lerp(a["body_roll_side"], b["body_roll_side"], t_hips)
    out["spine_rot"] = lerp_tup3("spine_rot", t_spine)
    out["head_rot"] = lerp_tup3("head_rot", t_spine)
    out["l_foot"] = vlerp(a["l_foot"], b["l_foot"], t_hips)
    out["l_foot_yaw"] = lerp(a["l_foot_yaw"], b["l_foot_yaw"], t_hips)
    out["l_foot_pitch"] = lerp(a["l_foot_pitch"], b["l_foot_pitch"], t_hips)
    out["l_foot_roll"] = lerp(a["l_foot_roll"], b["l_foot_roll"], t_hips)
    out["l_knee_pole"] = lerp_opt_vec("l_knee_pole", t_hips)
    out["r_foot"] = vlerp(a["r_foot"], b["r_foot"], t_hips)
    out["r_foot_yaw"] = lerp(a["r_foot_yaw"], b["r_foot_yaw"], t_hips)
    out["r_foot_pitch"] = lerp(a["r_foot_pitch"], b["r_foot_pitch"], t_hips)
    out["r_foot_roll"] = lerp(a["r_foot_roll"], b["r_foot_roll"], t_hips)
    out["r_knee_pole"] = lerp_opt_vec("r_knee_pole", t_hips)

    out["hilt_pos"] = vlerp(a["hilt_pos"], b["hilt_pos"], t_arms)
    out["blade_dir"] = slerp_dir(a["blade_dir"], b["blade_dir"], t_arms)
    out["hilt_palm_hint"] = slerp_dir(a["hilt_palm_hint"], b["hilt_palm_hint"], t_arms)
    out["hilt_grip_sep"] = lerp(a["hilt_grip_sep"], b["hilt_grip_sep"], t_arms)

    out["rifle_pos"] = vlerp(a["rifle_pos"], b["rifle_pos"], t_arms)
    out["rifle_dir"] = slerp_dir(a["rifle_dir"], b["rifle_dir"], t_arms)
    out["rifle_up"] = slerp_dir(a["rifle_up"], b["rifle_up"], t_arms)
    out["rifle_fore_dist"] = lerp(a["rifle_fore_dist"], b["rifle_fore_dist"], t_arms)

    out["r_hand_pos"] = vlerp(a["r_hand_pos"], b["r_hand_pos"], t_arms)
    out["r_hand_grip"] = slerp_dir(a["r_hand_grip"], b["r_hand_grip"], t_arms)
    out["r_hand_palm"] = slerp_dir(a["r_hand_palm"], b["r_hand_palm"], t_arms)
    out["l_hand_pos"] = vlerp(a["l_hand_pos"], b["l_hand_pos"], t_arms)
    out["l_hand_grip"] = slerp_dir(a["l_hand_grip"], b["l_hand_grip"], t_arms)
    out["l_hand_palm"] = slerp_dir(a["l_hand_palm"], b["l_hand_palm"], t_arms)

    out["r_elbow_pole"] = slerp_dir(a["r_elbow_pole"], b["r_elbow_pole"], t_arms)
    out["l_elbow_pole"] = slerp_dir(a["l_elbow_pole"], b["l_elbow_pole"], t_arms)
    out["shrug"] = lerp(a["shrug"], b["shrug"], t_arms)

    # Smooth continuous finger interpolation (eliminates all single-frame finger snaps!)
    out["r_fingers"] = (a["r_fingers"], b["r_fingers"], t_arms) if a["r_fingers"] != b["r_fingers"] else a["r_fingers"]
    out["l_fingers"] = (a["l_fingers"], b["l_fingers"], t_arms) if a["l_fingers"] != b["l_fingers"] else a["l_fingers"]

    # Geodesic SO(3) SLERP for RightHand & LeftHand orientations (100% singularity-free, ZERO 180-deg wrist flips!)
    ra_p, ra_R, la_p, la_R = compute_spec_hand_Rs(a)
    rb_p, rb_R, lb_p, lb_R = compute_spec_hand_Rs(b)
    if a["arm_mode"] == "saber_2h" and b["arm_mode"] == "saber_2h":
        # Keep LeftHand locked cleanly & coaxially onto blade_dir lower hilt while SLERP-ing wrist roll smoothly!
        bd_mid = slerp_dir(a["blade_dir"], b["blade_dir"], t_arms)
        hp_mid = vlerp(a["hilt_pos"], b["hilt_pos"], t_arms)
        sep_mid = lerp(a["hilt_grip_sep"], b["hilt_grip_sep"], t_arms)
        R_rh_sl = slerp_mat3(ra_R, rb_R, t_arms)
        R_lh_sl = slerp_mat3(la_R, lb_R, t_arms)
        R_r_out = build_hand_world_R("R", bd_mid, R_rh_sl.col[2])
        R_l_out = build_hand_world_R("L", bd_mid, R_lh_sl.col[2])
        out["_override_r_pos"] = hp_mid
        out["_override_l_pos"] = hp_mid - bd_mid * sep_mid + R_r_out.col[2] * 0.040 - R_r_out.col[1] * 0.006
        out["_override_r_R"] = R_r_out
        out["_override_l_R"] = R_l_out
    elif a["arm_mode"] == "rifle_2h" and b["arm_mode"] == "rifle_2h":
        rd_mid = slerp_dir(a["rifle_dir"], b["rifle_dir"], t_arms)
        ru_mid = slerp_dir(a["rifle_up"], b["rifle_up"], t_arms)
        r_left = safe_norm(ru_mid.cross(rd_mid), LEFT)
        ru_mid = safe_norm(rd_mid.cross(r_left), UP)
        rp_mid = vlerp(a["rifle_pos"], b["rifle_pos"], t_arms)
        fd_mid = lerp(a["rifle_fore_dist"], b["rifle_fore_dist"], t_arms)
        out["_override_r_pos"] = rp_mid
        out["_override_l_pos"] = rp_mid + rd_mid * fd_mid - ru_mid * 0.025 + r_left * 0.015
        out["_override_r_R"] = build_hand_world_R("R", safe_norm(rd_mid * 0.92 + ru_mid * 0.38), r_left)
        out["_override_l_R"] = build_hand_world_R("L", safe_norm(rd_mid * 0.88 - r_left * 0.32), ru_mid)
    else:
        out["_override_r_pos"] = vlerp(ra_p, rb_p, t_arms)
        out["_override_l_pos"] = vlerp(la_p, lb_p, t_arms)
        out["_override_r_R"] = slerp_mat3(ra_R, rb_R, t_arms)
        out["_override_l_R"] = slerp_mat3(la_R, lb_R, t_arms)
    return out


def solve_pose_spec(
    rig: RigInfo, spec: dict, prev_wr: Optional[Dict[str, Matrix]] = None
) -> Tuple[Vector, Dict[str, Matrix]]:
    """Solve a declarative pose spec into exact armature-space rotations for all 69 bones."""
    world_R: Dict[str, Matrix] = {b: rig.rest_R[b].copy() for b in rig.bones_order}

    # Global spin/roll body frame (for 360° spinning slash & combat rolls)
    spin_yaw = spec.get("body_spin_yaw", 0.0)
    roll_pitch = spec.get("body_roll_pitch", 0.0)
    roll_side = spec.get("body_roll_side", 0.0)
    has_body_tumble = (abs(spin_yaw) > 1e-4 or abs(roll_pitch) > 1e-4 or abs(roll_side) > 1e-4)

    R_body = (
        Matrix.Rotation(math.radians(spin_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-roll_side), 3, "Y")
        @ Matrix.Rotation(math.radians(roll_pitch), 3, "X")
    )

    hips_pos = spec["hips_pos"].copy()
    hp, hy, hr = spec["hips_rot"]
    R_hips_local = char_rot_matrix(hp, hy, hr)
    world_R["Hips"] = R_body @ R_hips_local @ rig.rest_R["Hips"]

    # Spine chain (smooth organic S-curve distribution across Spine, Spine1, Spine2)
    sp, sy, sr = spec["spine_rot"]
    spine_weights = (("Spine", 0.28), ("Spine1", 0.34), ("Spine2", 0.38))
    R_cum = R_body @ R_hips_local
    for sname, w in spine_weights:
        R_cum = R_cum @ char_rot_matrix(sp * w, sy * w, sr * w)
        world_R[sname] = R_cum @ rig.rest_R[sname]

    # Neck & Head (horizon-locked focus or body-following when rolling/dying)
    hdp, hdy, hdr = spec["head_rot"]
    if spec.get("head_world_lock", True) and abs(roll_pitch) < 1e-3 and abs(roll_side) < 1e-3:
        R_head_target = char_rot_matrix(hdp, hdy, hdr)
        # Neck blends 45% between Spine2 and Head world orientation
        q_sp2 = R_cum.to_quaternion()
        q_hd = R_head_target.to_quaternion()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        R_neck_delta = q_sp2.slerp(q_hd, 0.45).to_matrix()
        world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_target @ rig.rest_R["Head"]
    else:
        R_neck_delta = R_cum @ char_rot_matrix(hdp * 0.4, hdy * 0.4, hdr * 0.4)
        R_head_delta = R_cum @ char_rot_matrix(hdp, hdy, hdr)
        world_R["Neck"] = R_neck_delta @ rig.rest_R["Neck"]
        world_R["Head"] = R_head_delta @ rig.rest_R["Head"]
    world_R["HeadTop_End"] = world_R["Head"] @ rig.local_rest_R["HeadTop_End"]

    # Forward-kinematics to Spine2 position
    p_spine = hips_pos + world_R["Hips"] @ rig.local_head_offset["Spine"]
    p_spine1 = p_spine + world_R["Spine"] @ rig.local_head_offset["Spine1"]
    p_spine2 = p_spine1 + world_R["Spine1"] @ rig.local_head_offset["Spine2"]

    # Helper to transform local targets when doing a full-body spin/tumble
    pivot = spec.get("body_roll_pivot") or hips_pos

    def xform_pt(pt: Vector) -> Vector:
        if not has_body_tumble:
            return pt
        # When only doing an upright spin_yaw, keep feet on floor unless tumbling
        if abs(roll_pitch) < 1e-3 and abs(roll_side) < 1e-3:
            v = pt - v3(0.0, 0.0, pt.z)
            rv = R_body @ v
            return v3(rv.x, rv.y, pt.z)
        return pivot + R_body @ (pt - pivot)

    def xform_dir(d: Vector) -> Vector:
        return safe_norm(R_body @ d) if has_body_tumble else safe_norm(d)

    # Legs (Analytic 2-bone IK)
    l_foot = xform_pt(spec["l_foot"])
    r_foot = xform_pt(spec["r_foot"])
    # During tumbling combat rolls, keep foot pitch/yaw relative to body roll cleanly
    if abs(roll_pitch) > 1e-3 or abs(roll_side) > 1e-3:
        # Compute feet in local body space then rotate by R_body
        for side_tag, ft_key, yaw_k, pitch_k, kp_key in (
            ("L", "l_foot", "l_foot_yaw", "l_foot_pitch", "l_knee_pole"),
            ("R", "r_foot", "r_foot_yaw", "r_foot_pitch", "r_knee_pole"),
        ):
            ft_local = spec[ft_key]
            kp_local = spec[kp_key] if spec[kp_key] is not None else v3(0.15 if side_tag == "L" else -0.15, -1.0, 0.2)
            # Rotate foot target & knee pole into tumbled world space
            ft_w = pivot + R_body @ (ft_local - pivot)
            kp_w = safe_norm(R_body @ kp_local)
            up_n = "LeftUpLeg" if side_tag == "L" else "RightUpLeg"
            lo_n = "LeftLeg" if side_tag == "L" else "RightLeg"
            ft_n = "LeftFoot" if side_tag == "L" else "RightFoot"
            toe_n = "LeftToeBase" if side_tag == "L" else "RightToeBase"
            end_n = "LeftToe_End" if side_tag == "L" else "RightToe_End"
            b2a = rig.l_ball_to_ankle if side_tag == "L" else rig.r_ball_to_ankle
            R_ft_d = R_body @ Matrix.Rotation(math.radians(spec[yaw_k]), 3, "Z") @ Matrix.Rotation(math.radians(spec[pitch_k]), 3, "X")
            ank_t = ft_w + R_ft_d @ b2a
            hip_h = hips_pos + world_R["Hips"] @ rig.local_head_offset[up_n]
            knee_p, ank_p = solve_2bone_ik(hip_h, ank_t, rig.rest_len[up_n], rig.rest_len[lo_n], kp_w)
            u_d = safe_norm(knee_p - hip_h)
            l_d = safe_norm(ank_p - knee_p)
            leg_ln = safe_norm(ank_p - hip_h, u_d)
            ko = (knee_p - hip_h) - leg_ln * (knee_p - hip_h).dot(leg_ln)
            ko = safe_norm(ko, kp_w)
            world_R[up_n] = basis_from_y_and_z(u_d, ko)
            world_R[lo_n] = basis_from_y_and_z(l_d, ko)
            world_R[ft_n] = R_ft_d @ rig.rest_R[ft_n]
            world_R[toe_n] = R_ft_d @ rig.rest_R[toe_n]
            world_R[end_n] = world_R[toe_n] @ rig.local_rest_R[end_n]
    else:
        solve_leg_ik(
            rig, world_R, hips_pos, "L",
            l_foot,
            spec["l_foot_yaw"] + spin_yaw,
            spec["l_foot_pitch"],
            xform_dir(spec["l_knee_pole"]) if spec["l_knee_pole"] is not None else None,
            toe_flat_on_ground=spec.get("toe_flat", True),
            foot_roll_deg=spec["l_foot_roll"],
        )
        solve_leg_ik(
            rig, world_R, hips_pos, "R",
            r_foot,
            spec["r_foot_yaw"] + spin_yaw,
            spec["r_foot_pitch"],
            xform_dir(spec["r_knee_pole"]) if spec["r_knee_pole"] is not None else None,
            toe_flat_on_ground=spec.get("toe_flat", True),
            foot_roll_deg=spec["r_foot_roll"],
        )

    # Arms & Hands
    arm_mode = spec["arm_mode"]
    r_pole = xform_dir(spec["r_elbow_pole"])
    l_pole = xform_dir(spec["l_elbow_pole"])
    shrug = spec.get("shrug", 0.24)
    prev_r_palm = prev_wr["RightHand"].col[2] if prev_wr else None
    prev_l_palm = prev_wr["LeftHand"].col[2] if prev_wr else None

    if "_override_r_R" in spec and "_override_l_R" in spec:
        rh_p = xform_pt(spec["_override_r_pos"])
        lh_p = xform_pt(spec["_override_l_pos"])
        R_rh = (R_body @ spec["_override_r_R"]) if has_body_tumble else spec["_override_r_R"]
        R_lh = (R_body @ spec["_override_l_R"]) if has_body_tumble else spec["_override_l_R"]
        solve_arm_ik(rig, world_R, p_spine2, "R", rh_p, r_pole, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_p, l_pole, R_lh, shrug)
    elif arm_mode == "saber_2h":
        hp_w = xform_pt(spec["hilt_pos"])
        bd_w = xform_dir(spec["blade_dir"])
        palm_w = xform_dir(spec["hilt_palm_hint"])
        R_rh = build_hand_world_R("R", bd_w, palm_w, prev_palm=prev_r_palm)
        lh_pos = hp_w - bd_w * spec["hilt_grip_sep"]
        R_lh = build_hand_world_R("L", bd_w, -palm_w, prev_palm=prev_l_palm)
        solve_arm_ik(rig, world_R, p_spine2, "R", hp_w, r_pole, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug)

    elif arm_mode == "saber_1h":
        hp_w = xform_pt(spec["hilt_pos"])
        bd_w = xform_dir(spec["blade_dir"])
        palm_w = xform_dir(spec["hilt_palm_hint"])
        R_rh = build_hand_world_R("R", bd_w, palm_w, prev_palm=prev_r_palm)
        solve_arm_ik(rig, world_R, p_spine2, "R", hp_w, r_pole, R_rh, shrug)

        lh_pos = xform_pt(spec["l_hand_pos"])
        lh_grip = xform_dir(spec["l_hand_grip"])
        lh_palm = xform_dir(spec["l_hand_palm"])
        R_lh = build_hand_world_R("L", lh_grip, lh_palm, prev_palm=prev_l_palm)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug)

    elif arm_mode == "rifle_2h":
        rp_w = xform_pt(spec["rifle_pos"])
        rd_w = xform_dir(spec["rifle_dir"])
        ru_w = xform_dir(spec["rifle_up"])
        r_left = safe_norm(ru_w.cross(rd_w), LEFT)
        ru_w = safe_norm(rd_w.cross(r_left), UP)
        R_rh = build_hand_world_R("R", safe_norm(rd_w * 0.92 + ru_w * 0.38), r_left, prev_palm=prev_r_palm)
        lh_pos = rp_w + rd_w * spec["rifle_fore_dist"] - ru_w * 0.025 + r_left * 0.015
        R_lh = build_hand_world_R("L", safe_norm(rd_w * 0.88 - r_left * 0.32), ru_w, prev_palm=prev_l_palm)
        solve_arm_ik(rig, world_R, p_spine2, "R", rp_w, r_pole, R_rh, shrug)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug)

    else:  # "free"
        rh_pos = xform_pt(spec["r_hand_pos"])
        R_rh = build_hand_world_R("R", xform_dir(spec["r_hand_grip"]), xform_dir(spec["r_hand_palm"]), prev_palm=prev_r_palm)
        solve_arm_ik(rig, world_R, p_spine2, "R", rh_pos, r_pole, R_rh, shrug)

        lh_pos = xform_pt(spec["l_hand_pos"])
        R_lh = build_hand_world_R("L", xform_dir(spec["l_hand_grip"]), xform_dir(spec["l_hand_palm"]), prev_palm=prev_l_palm)
        solve_arm_ik(rig, world_R, p_spine2, "L", lh_pos, l_pole, R_lh, shrug)

    # Fingers
    apply_finger_preset(rig, world_R, "R", spec["r_fingers"])
    apply_finger_preset(rig, world_R, "L", spec["l_fingers"])

    # Robe rest baseline (dynamic secondary cloth solver runs across full frame timeline afterwards!)
    for rb in ROBE_BONES:
        world_R[rb] = world_R["Hips"] @ rig.local_rest_R[rb]

    return hips_pos, world_R


# ---------------------------------------------------------------------------
# Dynamic Robe Secondary Cloth Solver & Grounding Validator
# ---------------------------------------------------------------------------
def simulate_robe_bones(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    loop: bool = False,
    enable_robe: bool = True,
    air_updraft: float = 0.0,
    wind_back: float = 0.0,
) -> None:
    """Add organic delayed cloth sway to RobeFrontL/R and RobeBackL/R from leg/hip kinematics."""
    n = len(frames)
    if not enable_robe:
        for _, wr in frames:
            for rb in ROBE_BONES:
                wr[rb] = wr["Hips"] @ rig.local_rest_R[rb]
        return

    # Extract per-frame thigh kicks, hip yaw velocity, and vertical velocity
    raw_targets: Dict[str, List[Tuple[float, float]]] = {rb: [] for rb in ROBE_BONES}
    hips_yaws: List[float] = []
    for hp, wr in frames:
        hf = wr["Hips"].col[2]  # Hips forward in armature space
        hips_yaws.append(math.atan2(hf.x, -hf.y))

    # Unwrap yaw for smooth angular velocity
    for i in range(1, n):
        d = hips_yaws[i] - hips_yaws[i - 1]
        while d > math.pi:
            d -= 2.0 * math.pi
        while d < -math.pi:
            d += 2.0 * math.pi
        hips_yaws[i] = hips_yaws[i - 1] + d

    for i, (hp, wr) in enumerate(frames):
        prev_i = (i - 1) % (n - 1) if loop and n > 1 else max(0, i - 1)
        next_i = (i + 1) % (n - 1) if loop and n > 1 else min(n - 1, i + 1)
        vz = (frames[next_i][0].z - frames[prev_i][0].z) * (FPS * 0.5)
        vyaw = (hips_yaws[next_i] - hips_yaws[prev_i]) * (FPS * 0.5)

        # Measure thigh forward/backward swing in Hips frame
        R_hips_inv = wr["Hips"].transposed()
        l_thigh_local = R_hips_inv @ wr["LeftUpLeg"].col[1]   # Downward axis of LeftUpLeg in Hips local (+Z=fwd, +Y=up)
        r_thigh_local = R_hips_inv @ wr["RightUpLeg"].col[1]
        # In Hips local: +Z is forward (-Y world), +Y is up (+Z world), +X is left (+X world)
        l_fwd = clamp(l_thigh_local.z, -0.92, 0.92)
        r_fwd = clamp(r_thigh_local.z, -0.92, 0.92)
        l_out = clamp(l_thigh_local.x, -0.60, 0.85)
        r_out = clamp(-r_thigh_local.x, -0.60, 0.85)

        l_thigh_deg = math.degrees(math.asin(clamp(l_fwd, 0.0, 0.92)))
        r_thigh_deg = math.degrees(math.asin(clamp(r_fwd, 0.0, 0.92)))
        l_back_deg = math.degrees(math.asin(clamp(-l_fwd, 0.0, 0.92)))
        r_back_deg = math.degrees(math.asin(clamp(-r_fwd, 0.0, 0.92)))
        l_out_deg = math.degrees(math.asin(clamp(l_out, 0.0, 0.85)))
        r_out_deg = math.degrees(math.asin(clamp(r_out, 0.0, 0.85)))

        flare_vel = clamp(-vz * 11.0 + abs(vyaw) * 2.4 + air_updraft * 0.55, -4.0, 24.0)
        twist_sway = clamp(-vyaw * 2.6, -16.0, 16.0)

        # Negative local-X rotation swings RobeFrontL/R forward (-Y world) away from the thigh.
        # Guarantee front skirt clears forward-pitched thighs by at least thigh_deg + 10 deg (up to -54 deg)
        # so the outer wool robe cleanly clears the beige inner tunic and trousers in deep squats/lunges/jumps.
        fl_clear = -(l_thigh_deg + 10.0) if l_thigh_deg > 1.5 else (-l_thigh_deg * 1.4 - 4.0)
        fr_clear = -(r_thigh_deg + 10.0) if r_thigh_deg > 1.5 else (-r_thigh_deg * 1.4 - 4.0)
        fl_wind = wind_back * 0.18 if l_thigh_deg < 4.0 else 0.0
        fr_wind = wind_back * 0.18 if r_thigh_deg < 4.0 else 0.0
        fl_pitch = clamp(min(fl_clear, fl_clear - flare_vel * 0.35 + fl_wind), -54.0, 14.0)
        fr_pitch = clamp(min(fr_clear, fr_clear - flare_vel * 0.35 + fr_wind), -54.0, 14.0)

        # Lateral splay clearance: negative Z flares Left skirt outward (+X), positive Z flares Right outward (-X)
        fl_roll_max = 12.0 if l_out_deg < 5.0 else -l_out_deg * 0.6
        fr_roll_min = -12.0 if r_out_deg < 5.0 else r_out_deg * 0.6
        fl_roll = clamp(-(l_out_deg + 6.0) - flare_vel * 0.22 + twist_sway, -34.0, fl_roll_max)
        fr_roll = clamp((r_out_deg + 6.0) + flare_vel * 0.22 + twist_sway, fr_roll_min, 34.0)

        # Rear skirt clearance for backward-extended trailing legs
        bl_base = (l_back_deg + 8.0) if l_back_deg > 2.0 else l_back_deg
        br_base = (r_back_deg + 8.0) if r_back_deg > 2.0 else r_back_deg
        bl_pitch = clamp(max(bl_base, l_back_deg + flare_vel * 0.48 + wind_back * 0.55), -8.0, 48.0)
        br_pitch = clamp(max(br_base, r_back_deg + flare_vel * 0.48 + wind_back * 0.55), -8.0, 48.0)
        bl_roll = clamp(-(l_out_deg + 4.0) - flare_vel * 0.24 + twist_sway * 0.85, -30.0, 20.0)
        br_roll = clamp((r_out_deg + 4.0) + flare_vel * 0.24 + twist_sway * 0.85, -20.0, 30.0)

        raw_targets["RobeFrontL"].append((fl_pitch, fl_roll))
        raw_targets["RobeFrontR"].append((fr_pitch, fr_roll))
        raw_targets["RobeBackL"].append((bl_pitch, bl_roll))
        raw_targets["RobeBackR"].append((br_pitch, br_roll))

    # Asymmetric cloth spring: responsive push-out when legs kick into the skirt, graceful delayed lag on settle
    alpha_trail = 0.24
    alpha_push = 0.82
    for rb in ROBE_BONES:
        is_front = rb.startswith("RobeFront")
        src = raw_targets[rb]
        cur_p, cur_r = src[0]

        def step_cloth(cp: float, cr: float, tp: float, tr: float) -> Tuple[float, float]:
            pushing = (tp < cp) if is_front else (tp > cp)
            ap = alpha_push if pushing else alpha_trail
            ar = 0.42 if abs(tr) > abs(cr) else alpha_trail
            return lerp(cp, tp, ap), lerp(cr, tr, ar)

        # Warmup pass for loops so frame 0 == frame N seamlessly
        if loop and n > 2:
            for _ in range(2):
                for p, r in src[:-1]:
                    cur_p, cur_r = step_cloth(cur_p, cur_r, p, r)
        smoothed = []
        for idx, (p, r) in enumerate(src):
            cur_p, cur_r = step_cloth(cur_p, cur_r, p, r)
            smoothed.append((cur_p, cur_r))
        if loop and n > 1:
            smoothed[-1] = smoothed[0]

        for i, (_, wr) in enumerate(frames):
            ang_p, ang_r = smoothed[i]
            R_sway = Matrix.Rotation(math.radians(ang_p), 3, "X") @ Matrix.Rotation(math.radians(ang_r), 3, "Z")
            wr[rb] = wr["Hips"] @ rig.local_rest_R[rb] @ R_sway


def ground_clip_feet(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    mode: str = "min_floor",
) -> Tuple[float, List[float]]:
    """Enforce zero foot penetration below Z=0 and extract footstep timestamps.

    Modes:
      - "min_floor"   : Shift per-frame Hips Z up ONLY if any foot/toe dips below FOOT_SOLE_Z.
      - "cycle_shift" : Shift whole clip uniformly so cycle minimum toe/foot sits at FOOT_SOLE_Z.
      - "airborne"    : No floor clamping (jumps/falls/Force grabbed/thrown).
      - "body_floor"  : Keep ALL body joints above Z=0.055 (death/combat rolls!).
    """
    l_zs, r_zs = [], []
    min_all_z = 1e9

    if mode == "cycle_shift":
        cycle_min = 1e9
        for hp, wr in frames:
            pos = rig.fk_positions(wr, hp)
            for bn in ("LeftToeBase", "RightToeBase", "LeftFoot", "RightFoot"):
                cycle_min = min(cycle_min, pos[bn].z)
        dz = FOOT_SOLE_Z - cycle_min
        for i in range(len(frames)):
            hp, wr = frames[i]
            frames[i] = (v3(hp.x, hp.y, hp.z + dz), wr)

    for i in range(len(frames)):
        hp, wr = frames[i]
        pos = rig.fk_positions(wr, hp)
        lf_z = min(pos["LeftToeBase"].z, pos["LeftFoot"].z - 0.085)
        rf_z = min(pos["RightToeBase"].z, pos["RightFoot"].z - 0.085)

        if mode == "min_floor":
            lo = min(pos["LeftToeBase"].z, pos["RightToeBase"].z, pos["LeftFoot"].z - 0.095, pos["RightFoot"].z - 0.095)
            if lo < FOOT_SOLE_Z - 0.002:
                dz = FOOT_SOLE_Z - lo
                hp = v3(hp.x, hp.y, hp.z + dz)
                frames[i] = (hp, wr)
                lf_z += dz
                rf_z += dz
        elif mode == "body_floor":
            # Prevent back/head/hips/limbs from sinking below Z=0.04 during rolls & death
            lo_body = min(
                pos[bn].z for bn in (
                    "Hips", "Spine", "Spine1", "Spine2", "Head",
                    "LeftArm", "RightArm", "LeftForeArm", "RightForeArm",
                    "LeftHand", "RightHand", "LeftLeg", "RightLeg",
                )
            )
            lo_feet = min(pos["LeftToeBase"].z, pos["RightToeBase"].z)
            dz = 0.0
            if lo_feet < FOOT_SOLE_Z:
                dz = max(dz, FOOT_SOLE_Z - lo_feet)
            if lo_body < 0.065:
                dz = max(dz, 0.065 - lo_body)
            if dz > 0.0:
                hp = v3(hp.x, hp.y, hp.z + dz)
                frames[i] = (hp, wr)
                lf_z += dz
                rf_z += dz

        l_zs.append(lf_z)
        r_zs.append(rf_z)
        min_all_z = min(min_all_z, lf_z, rf_z)

    # Detect footsteps with the v2.2.0 spacing- and alternation-aware contact detector
    footsteps: List[float] = []
    if mode in ("min_floor", "cycle_shift"):
        footsteps, _sides = detect_footsteps_from_tracks(
            l_zs, r_zs,
            loop=(mode == "cycle_shift"),
            min_spacing=AGILE_MIN_STEP_SPACING,
        )

    return min_all_z, footsteps


def measure_ground_speed_mps(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> float:
    """Measure locomotion clip horizontal ground speed (m/s) directly from planted-foot displacement.

    v2.2.0: uses whole contact windows (first -> last planted frame of each stance) so touchdown
    and toe-off transients can no longer inflate run/sprint speeds; falls back to per-frame medians.
    """
    if len(frames) < 3:
        return 0.0
    l_pts: List[Vector] = []
    r_pts: List[Vector] = []
    l_sole: List[float] = []
    r_sole: List[float] = []
    for hp, wr in frames:
        pos = rig.fk_positions(wr, hp)
        l_pts.append(pos["LeftToeBase"].copy())
        r_pts.append(pos["RightToeBase"].copy())
        l_sole.append(min(pos["LeftToeBase"].z, pos["LeftFoot"].z - 0.085))
        r_sole.append(min(pos["RightToeBase"].z, pos["RightFoot"].z - 0.085))

    win_speeds: List[float] = []
    for pts, zs in ((l_pts, l_sole), (r_pts, r_sole)):
        if max(zs) - min(zs) < 0.03:
            continue
        band = min(zs) + 0.030
        n_p = len(pts)
        i = 0
        while i < n_p:
            if zs[i] <= band:
                j = i
                while j + 1 < n_p and zs[j + 1] <= band:
                    j += 1
                if j - i >= 3:
                    p0, p1 = pts[i], pts[j]
                    win_speeds.append(math.hypot(p1.x - p0.x, p1.y - p0.y) * FPS / float(j - i))
                i = j + 1
            else:
                i += 1
    if win_speeds:
        return round(float(np.median(win_speeds)), 3)

    speeds: List[float] = []
    for pts in (l_pts, r_pts):
        z_min = min(p.z for p in pts)
        thresh = z_min + 0.025
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            if p0.z <= thresh and p1.z <= thresh:
                v_horiz = math.hypot(p1.x - p0.x, p1.y - p0.y) * FPS
                if v_horiz > 0.12:
                    speeds.append(v_horiz)

    if not speeds:
        # Fallback: relax contact band slightly for crouched/shuffling clips
        for pts in (l_pts, r_pts):
            z_min = min(p.z for p in pts)
            thresh = z_min + 0.055
            for i in range(len(pts) - 1):
                p0, p1 = pts[i], pts[i + 1]
                if p0.z <= thresh and p1.z <= thresh:
                    v_horiz = math.hypot(p1.x - p0.x, p1.y - p0.y) * FPS
                    if v_horiz > 0.05:
                        speeds.append(v_horiz)

    if not speeds:
        return 0.0
    return round(float(np.median(speeds)), 3)


# ---------------------------------------------------------------------------
# Keyframe Timeline Evaluator (Authoring Engine)
# ---------------------------------------------------------------------------
def build_keyframed_clip(
    rig: RigInfo,
    keyframes: List[Tuple[int, dict, str, float]],
    loop: bool = False,
    enable_robe: bool = True,
    ground_mode: str = "min_floor",
    air_updraft: float = 0.0,
    wind_back: float = 0.0,
    micro_fn=None,
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], float, List[float]]:
    """Evaluate a list of (frame_idx, pose_spec, ease_mode, whip_lag) into 60 FPS frames."""
    total_frames = keyframes[-1][0]
    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []

    seg_idx = 0
    prev_wr = None
    for fr in range(total_frames + 1):
        while seg_idx < len(keyframes) - 2 and fr > keyframes[seg_idx + 1][0]:
            seg_idx += 1
        f0, p0, _, _ = keyframes[seg_idx]
        f1, p1, emode, wlag = keyframes[seg_idx + 1]
        if f1 <= f0:
            raw_t = 1.0
        else:
            raw_t = clamp((fr - f0) / (f1 - f0), 0.0, 1.0)
        et = ease(raw_t, emode)
        spec = interp_pose_spec(p0, p1, et, whip_lag=wlag)
        if micro_fn is not None:
            spec = micro_fn(spec, fr, total_frames)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        prev_wr = wr
        frames.append((hp, wr))

    if loop and len(frames) > 1:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})

    simulate_robe_bones(rig, frames, loop=loop, enable_robe=enable_robe, air_updraft=air_updraft, wind_back=wind_back)
    min_z, footsteps = ground_clip_feet(rig, frames, mode=ground_mode)
    return frames, min_z, footsteps


# ---------------------------------------------------------------------------
# Mixamo FBX Retargeter (60 FPS Subframe Resampling + Upper-Body Layering)
# ---------------------------------------------------------------------------
class MixamoCache:
    """Retargets Mixamo FBX clips once to Order66Rig world poses at 60 FPS."""

    def __init__(self, rig: RigInfo):
        self.rig = rig
        self.cache: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]] = {}

    def load_retargeted(
        self,
        fbx_name: str,
        target_frames: Optional[int] = None,
        yaw_offset_deg: float = 0.0,
        in_place: bool = True,
        loop: bool = True,
        frame_frac: Tuple[float, float] = (0.0, 1.0),
        mirror_x: bool = False,
    ) -> List[Tuple[Vector, Dict[str, Matrix]]]:
        s0 = clamp(float(frame_frac[0]), 0.0, 0.99)
        s1 = clamp(float(frame_frac[1]), s0 + 0.01, 1.0)
        key = f"{fbx_name}|{target_frames}|{yaw_offset_deg:.1f}|{in_place}|{loop}|{s0:.4f}:{s1:.4f}|{mirror_x}"
        if key in self.cache:
            return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in self.cache[key]]

        ext_path = MIXAMO_EXT_DIR / fbx_name
        fpath = ext_path if ext_path.exists() else (FBX_DIR / fbx_name)
        if not fpath.exists():
            raise FileNotFoundError(f"Mixamo FBX not found: {ext_path} or {FBX_DIR / fbx_name}")

        # Import into temporary clean scene so canonical scene stays pristine
        tmp_scene = bpy.data.scenes.new("MixamoTmp")
        prev_scene = bpy.context.window.scene if bpy.context.window else bpy.context.scene
        if bpy.context.window:
            bpy.context.window.scene = tmp_scene
        else:
            bpy.context.scene.frame_set(1)

        # Track existing objects so we remove only newly imported FBX objects
        before_objs = set(bpy.data.objects)
        before_acts = set(bpy.data.actions)
        before_arms = set(bpy.data.armatures)
        before_meshes = set(bpy.data.meshes)

        bpy.ops.import_scene.fbx(filepath=str(fpath))
        new_objs = [o for o in bpy.data.objects if o not in before_objs]
        src_arm = next((o for o in new_objs if o.type == "ARMATURE"), None)
        if src_arm is None or not src_arm.animation_data or not src_arm.animation_data.action:
            raise RuntimeError(f"No animated armature in {fbx_name}")

        src_act = src_arm.animation_data.action
        f0, f1 = float(src_act.frame_range[0]), float(src_act.frame_range[1])
        sub_f0 = f0 + (f1 - f0) * s0
        sub_f1 = f0 + (f1 - f0) * s1
        src_fps = float(bpy.context.scene.render.fps) / float(bpy.context.scene.render.fps_base or 1.0)
        src_dur = max(0.05, (sub_f1 - sub_f0) / max(src_fps, 1.0))
        if target_frames is None:
            target_frames = max(12, int(round(src_dur * FPS)))

        # Compute exact rest alignment (source rest pose -> canonical -Y facing)
        mw_rot = src_arm.matrix_world.to_3x3().normalized()
        la_b = next(b for b in src_arm.data.bones if b.name.endswith("LeftArm"))
        ra_b = next(b for b in src_arm.data.bones if b.name.endswith("RightArm"))
        la_w = src_arm.matrix_world @ la_b.head_local
        ra_w = src_arm.matrix_world @ ra_b.head_local
        char_left = Vector((la_w.x - ra_w.x, la_w.y - ra_w.y, 0.0))
        rot_z_rest = -math.atan2(char_left.y, char_left.x)
        R_rest_align = Matrix.Rotation(rot_z_rest, 3, "Z")

        # Measure height scale factor cleanly
        src_head_z = (src_arm.matrix_world @ next(b for b in src_arm.data.bones if b.name.endswith("Head")).tail_local).z
        src_toe_z = (src_arm.matrix_world @ next(b for b in src_arm.data.bones if b.name.endswith("LeftToeBase")).head_local).z
        scale_ratio = self.rig.canon_span / max(0.5, src_head_z - src_toe_z)

        # Precompute per-bone rest conversion with T-pose <-> A-pose swing alignment so limbs match Mixamo EXACTLY
        bone_map: Dict[str, str] = {}
        R_offset: Dict[str, Matrix] = {}
        src_by_norm: Dict[str, bpy.types.Bone] = {normalize_bone_name(sb.name): sb for sb in src_arm.data.bones}
        ALIGN_CHILD_MAP = {
            "LeftShoulder": "LeftArm", "RightShoulder": "RightArm",
            "LeftArm": "LeftForeArm", "RightArm": "RightForeArm",
            "LeftForeArm": "LeftHand", "RightForeArm": "RightHand",
            "LeftUpLeg": "LeftLeg", "RightUpLeg": "RightLeg",
            "LeftLeg": "LeftFoot", "RightLeg": "RightFoot",
            "LeftFoot": "LeftToeBase", "RightFoot": "RightToeBase",
        }
        for sb in src_arm.data.bones:
            bn = normalize_bone_name(sb.name)
            if bn in self.rig.rest_R:
                bone_map[bn] = sb.name
                R_src_rest = R_rest_align @ mw_rot @ sb.matrix_local.to_3x3()
                R_tpose_fix = Matrix.Identity(3)
                child_bn = ALIGN_CHILD_MAP.get(bn)
                if child_bn and child_bn in src_by_norm and child_bn in self.rig.rest_P:
                    p_src_h = R_rest_align @ (src_arm.matrix_world @ sb.head_local)
                    p_src_c = R_rest_align @ (src_arm.matrix_world @ src_by_norm[child_bn].head_local)
                    d_src = safe_norm(p_src_c - p_src_h, Vector((0, 0, 0)))
                    d_can = safe_norm(self.rig.rest_P[child_bn] - self.rig.rest_P[bn], Vector((0, 0, 0)))
                    if d_src.length > 0.5 and d_can.length > 0.5 and d_can.dot(d_src) > -0.99:
                        R_tpose_fix = d_can.rotation_difference(d_src).to_matrix()
                R_offset[bn] = R_src_rest.transposed() @ R_tpose_fix @ self.rig.rest_R[bn]

        R_yaw = Matrix.Rotation(math.radians(yaw_offset_deg), 3, "Z")

        raw_hips: List[Vector] = []
        raw_frames: List[Dict[str, Matrix]] = []

        for idx in range(target_frames + 1):
            frac = idx / float(target_frames)
            src_f = sub_f0 + frac * (sub_f1 - sub_f0)
            i_f = int(math.floor(src_f))
            sub_f = src_f - i_f
            bpy.context.scene.frame_set(i_f, subframe=sub_f)
            bpy.context.view_layer.update()

            hips_pb = src_arm.pose.bones[bone_map["Hips"]]
            hp_src = R_yaw @ (R_rest_align @ (src_arm.matrix_world @ hips_pb.head)) * scale_ratio
            raw_hips.append(hp_src)

            wr: Dict[str, Matrix] = {}
            for bn in self.rig.bones_order:
                if bn in bone_map:
                    pb = src_arm.pose.bones[bone_map[bn]]
                    R_src_pose = R_rest_align @ mw_rot @ pb.matrix.to_3x3().normalized()
                    wr[bn] = R_yaw @ R_src_pose @ R_offset[bn]
                else:
                    p = self.rig.parent[bn]
                    wr[bn] = (wr[p] @ self.rig.local_rest_R[bn]) if p else self.rig.rest_R[bn].copy()
            raw_frames.append(wr)

        # Strip linear root motion cleanly before loop seam blending so loops stay strictly in-place
        if in_place and len(raw_hips) > 1:
            x0, y0 = raw_hips[0].x, raw_hips[0].y
            dx_tot = raw_hips[-1].x - x0
            dy_tot = raw_hips[-1].y - y0
            n_m1 = max(1, len(raw_hips) - 1)
            for i, hp in enumerate(raw_hips):
                hp.x -= x0 + dx_tot * (i / n_m1)
                hp.y -= y0 + dy_tot * (i / n_m1)
            mean_x = sum(v.x for v in raw_hips) / len(raw_hips)
            mean_y = sum(v.y for v in raw_hips) / len(raw_hips)
            for hp in raw_hips:
                hp.x -= mean_x
                hp.y -= mean_y

        # Optional bilateral YZ-plane reflection (proper SO(3) delta reflection + Left/Right swap)
        if mirror_x:
            swap_map: Dict[str, str] = {}
            for bn in self.rig.bones_order:
                if bn.startswith("Left") and ("Right" + bn[4:]) in self.rig.rest_R:
                    swap_map[bn] = "Right" + bn[4:]
                elif bn.startswith("Right") and ("Left" + bn[5:]) in self.rig.rest_R:
                    swap_map[bn] = "Left" + bn[5:]
                else:
                    swap_map[bn] = bn
            S = Matrix.Diagonal((-1.0, 1.0, 1.0))
            mir_hips: List[Vector] = []
            mir_frames: List[Dict[str, Matrix]] = []
            for hp, wr in zip(raw_hips, raw_frames):
                mir_hips.append(Vector((-hp.x, hp.y, hp.z)))
                wr_m: Dict[str, Matrix] = {}
                for bn in self.rig.bones_order:
                    src_bn = swap_map[bn]
                    D_src = wr[src_bn] @ self.rig.rest_R[src_bn].transposed()
                    wr_m[bn] = (S @ D_src @ S) @ self.rig.rest_R[bn]
                mir_frames.append(wr_m)
            raw_hips, raw_frames = mir_hips, mir_frames

        result = [(raw_hips[i], raw_frames[i]) for i in range(len(raw_frames))]
        if loop and len(result) > 4:
            hp0, wr0 = result[0]
            hpN, wrN = result[-1]
            dp = hp0 - hpN
            dq: Dict[str, Quaternion] = {}
            for bn in self.rig.bones_order:
                q0 = wr0[bn].to_quaternion().normalized()
                qN = wrN[bn].to_quaternion().normalized()
                d_q = q0 @ qN.conjugated()
                if d_q.w < 0.0:
                    d_q = -d_q
                dq[bn] = d_q
            blend_n = max(4, min(len(result) // 3, int(round(0.14 * target_frames))))
            id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
            for k in range(blend_n):
                idx = len(result) - 1 - blend_n + k
                u = (k + 1) / float(blend_n + 1)
                w = u * u * (3.0 - 2.0 * u)
                hp_i, wr_i = result[idx]
                hp_i = hp_i + dp * w
                wr_new: Dict[str, Matrix] = {}
                for bn in self.rig.bones_order:
                    q_fix = id_q.slerp(dq[bn], w).normalized()
                    wr_new[bn] = (q_fix @ wr_i[bn].to_quaternion().normalized()).to_matrix()
                result[idx] = (hp_i, wr_new)
            result[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})

        # Clean up imported temporary FBX objects & scene
        for obj in new_objs:
            bpy.data.objects.remove(obj, do_unlink=True)
        for act in list(bpy.data.actions):
            if act not in before_acts:
                bpy.data.actions.remove(act)
        for arm in list(bpy.data.armatures):
            if arm not in before_arms:
                bpy.data.armatures.remove(arm)
        for me in list(bpy.data.meshes):
            if me not in before_meshes:
                bpy.data.meshes.remove(me)
        if bpy.context.window and prev_scene:
            bpy.context.window.scene = prev_scene
        bpy.data.scenes.remove(tmp_scene)

        self.cache[key] = result
        return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in result]

    # -----------------------------------------------------------------------
    # Quaternius Universal Animation Library (UAL 1 glTF + UAL 2 FBX, CC0)
    # -----------------------------------------------------------------------
    _UAL1_BONE_MAP: Dict[str, str] = {
        "DEF-hips": "Hips",
        "DEF-spine.001": "Spine",
        "DEF-spine.002": "Spine1",
        "DEF-spine.003": "Spine2",
        "DEF-neck": "Neck",
        "DEF-head": "Head",
        "DEF-shoulder.L": "LeftShoulder",
        "DEF-upper_arm.L": "LeftArm",
        "DEF-forearm.L": "LeftForeArm",
        "DEF-hand.L": "LeftHand",
        "DEF-shoulder.R": "RightShoulder",
        "DEF-upper_arm.R": "RightArm",
        "DEF-forearm.R": "RightForeArm",
        "DEF-hand.R": "RightHand",
        "DEF-thigh.L": "LeftUpLeg",
        "DEF-shin.L": "LeftLeg",
        "DEF-foot.L": "LeftFoot",
        "DEF-toe.L": "LeftToeBase",
        "DEF-thigh.R": "RightUpLeg",
        "DEF-shin.R": "RightLeg",
        "DEF-foot.R": "RightFoot",
        "DEF-toe.R": "RightToeBase",
        "DEF-thumb.01.L": "LeftHandThumb1", "DEF-thumb.02.L": "LeftHandThumb2", "DEF-thumb.03.L": "LeftHandThumb3",
        "DEF-f_index.01.L": "LeftHandIndex1", "DEF-f_index.02.L": "LeftHandIndex2", "DEF-f_index.03.L": "LeftHandIndex3",
        "DEF-f_middle.01.L": "LeftHandMiddle1", "DEF-f_middle.02.L": "LeftHandMiddle2", "DEF-f_middle.03.L": "LeftHandMiddle3",
        "DEF-f_ring.01.L": "LeftHandRing1", "DEF-f_ring.02.L": "LeftHandRing2", "DEF-f_ring.03.L": "LeftHandRing3",
        "DEF-f_pinky.01.L": "LeftHandPinky1", "DEF-f_pinky.02.L": "LeftHandPinky2", "DEF-f_pinky.03.L": "LeftHandPinky3",
        "DEF-thumb.01.R": "RightHandThumb1", "DEF-thumb.02.R": "RightHandThumb2", "DEF-thumb.03.R": "RightHandThumb3",
        "DEF-f_index.01.R": "RightHandIndex1", "DEF-f_index.02.R": "RightHandIndex2", "DEF-f_index.03.R": "RightHandIndex3",
        "DEF-f_middle.01.R": "RightHandMiddle1", "DEF-f_middle.02.R": "RightHandMiddle2", "DEF-f_middle.03.R": "RightHandMiddle3",
        "DEF-f_ring.01.R": "RightHandRing1", "DEF-f_ring.02.R": "RightHandRing2", "DEF-f_ring.03.R": "RightHandRing3",
        "DEF-f_pinky.01.R": "RightHandPinky1", "DEF-f_pinky.02.R": "RightHandPinky2", "DEF-f_pinky.03.R": "RightHandPinky3",
    }

    _UAL2_BONE_MAP: Dict[str, str] = {
        "pelvis": "Hips",
        "spine_01": "Spine",
        "spine_02": "Spine1",
        "spine_03": "Spine2",
        "neck_01": "Neck",
        "Head": "Head",
        "clavicle_l": "LeftShoulder",
        "upperarm_l": "LeftArm",
        "lowerarm_l": "LeftForeArm",
        "hand_l": "LeftHand",
        "clavicle_r": "RightShoulder",
        "upperarm_r": "RightArm",
        "lowerarm_r": "RightForeArm",
        "hand_r": "RightHand",
        "thigh_l": "LeftUpLeg",
        "calf_l": "LeftLeg",
        "foot_l": "LeftFoot",
        "ball_l": "LeftToeBase",
        "thigh_r": "RightUpLeg",
        "calf_r": "RightLeg",
        "foot_r": "RightFoot",
        "ball_r": "RightToeBase",
        "thumb_01_l": "LeftHandThumb1", "thumb_02_l": "LeftHandThumb2", "thumb_03_l": "LeftHandThumb3",
        "index_01_l": "LeftHandIndex1", "index_02_l": "LeftHandIndex2", "index_03_l": "LeftHandIndex3",
        "middle_01_l": "LeftHandMiddle1", "middle_02_l": "LeftHandMiddle2", "middle_03_l": "LeftHandMiddle3",
        "ring_01_l": "LeftHandRing1", "ring_02_l": "LeftHandRing2", "ring_03_l": "LeftHandRing3",
        "pinky_01_l": "LeftHandPinky1", "pinky_02_l": "LeftHandPinky2", "pinky_03_l": "LeftHandPinky3",
        "thumb_01_r": "RightHandThumb1", "thumb_02_r": "RightHandThumb2", "thumb_03_r": "RightHandThumb3",
        "index_01_r": "RightHandIndex1", "index_02_r": "RightHandIndex2", "index_03_r": "RightHandIndex3",
        "middle_01_r": "RightHandMiddle1", "middle_02_r": "RightHandMiddle2", "middle_03_r": "RightHandMiddle3",
        "ring_01_r": "RightHandRing1", "ring_02_r": "RightHandRing2", "ring_03_r": "RightHandRing3",
        "pinky_01_r": "RightHandPinky1", "pinky_02_r": "RightHandPinky2", "pinky_03_r": "RightHandPinky3",
    }

    def _ensure_ual_pack(self, pack: str) -> dict:
        if not hasattr(self, "_ual_packs"):
            self._ual_packs: Dict[str, dict] = {}
        if pack in self._ual_packs:
            return self._ual_packs[pack]

        is_gltf = (pack == "ual1")
        fpath = UAL1_GLTF if is_gltf else UAL2_FBX
        src_to_can = self._UAL1_BONE_MAP if is_gltf else self._UAL2_BONE_MAP
        if not fpath.exists():
            raise FileNotFoundError(f"Quaternius {pack} asset not found: {fpath}")

        tmp_scene = bpy.data.scenes.new(f"Quaternius_{pack}")
        prev_scene = bpy.context.window.scene if bpy.context.window else bpy.context.scene
        if bpy.context.window:
            bpy.context.window.scene = tmp_scene
        before_objs = set(bpy.data.objects)
        before_acts = set(bpy.data.actions)

        if is_gltf:
            bpy.ops.import_scene.gltf(filepath=str(fpath))
        else:
            bpy.ops.import_scene.fbx(filepath=str(fpath))

        new_objs = [o for o in bpy.data.objects if o not in before_objs]
        new_acts = [a for a in bpy.data.actions if a not in before_acts]
        arm = next((o for o in new_objs if o.type == "ARMATURE"), None)
        if arm is None:
            raise RuntimeError(f"No armature found in Quaternius {pack}: {fpath}")
        arm.animation_data_create()
        for trk in arm.animation_data.nla_tracks:
            trk.mute = True

        can_to_src = {v: k for k, v in src_to_can.items() if k in arm.data.bones}
        mw = arm.matrix_world.copy()
        mw_rot = mw.to_3x3().normalized()

        la_w = mw @ arm.data.bones[can_to_src["LeftArm"]].head_local
        ra_w = mw @ arm.data.bones[can_to_src["RightArm"]].head_local
        char_left = Vector((la_w.x - ra_w.x, la_w.y - ra_w.y, 0.0))
        rot_z_rest = -math.atan2(char_left.y, char_left.x)
        R_rest_align = Matrix.Rotation(rot_z_rest, 3, "Z")

        src_head_z = (mw @ arm.data.bones[can_to_src["Head"]].tail_local).z
        src_toe_z = (mw @ arm.data.bones[can_to_src["LeftToeBase"]].head_local).z
        scale_ratio = self.rig.canon_span / max(0.5, src_head_z - src_toe_z)

        ALIGN_CHILD_MAP = {
            "LeftShoulder": "LeftArm", "RightShoulder": "RightArm",
            "LeftArm": "LeftForeArm", "RightArm": "RightForeArm",
            "LeftForeArm": "LeftHand", "RightForeArm": "RightHand",
            "LeftUpLeg": "LeftLeg", "RightUpLeg": "RightLeg",
            "LeftLeg": "LeftFoot", "RightLeg": "RightFoot",
            "LeftFoot": "LeftToeBase", "RightFoot": "RightToeBase",
        }
        R_offset: Dict[str, Matrix] = {}
        for bn, sbn in can_to_src.items():
            sb = arm.data.bones[sbn]
            R_src_rest = R_rest_align @ mw_rot @ sb.matrix_local.to_3x3()
            R_tpose_fix = Matrix.Identity(3)
            child_bn = ALIGN_CHILD_MAP.get(bn)
            if child_bn and child_bn in can_to_src and child_bn in self.rig.rest_P:
                p_src_h = R_rest_align @ (mw @ sb.head_local)
                p_src_c = R_rest_align @ (mw @ arm.data.bones[can_to_src[child_bn]].head_local)
                d_src = safe_norm(p_src_c - p_src_h, Vector((0, 0, 0)))
                d_can = safe_norm(self.rig.rest_P[child_bn] - self.rig.rest_P[bn], Vector((0, 0, 0)))
                if d_src.length > 0.5 and d_can.length > 0.5 and d_can.dot(d_src) > -0.99:
                    R_tpose_fix = d_can.rotation_difference(d_src).to_matrix()
            R_offset[bn] = R_src_rest.transposed() @ R_tpose_fix @ self.rig.rest_R[bn]

        src_fps = float(tmp_scene.render.fps) / float(tmp_scene.render.fps_base or 1.0)
        actions_map: Dict[str, bpy.types.Action] = {}
        for a in new_acts:
            actions_map[a.name] = a
            if "|" in a.name:
                actions_map[a.name.split("|")[-1]] = a

        if bpy.context.window and prev_scene:
            bpy.context.window.scene = prev_scene

        pack_info = {
            "scene": tmp_scene,
            "arm": arm,
            "can_to_src": can_to_src,
            "mw": mw,
            "mw_rot": mw_rot,
            "R_rest_align": R_rest_align,
            "scale_ratio": scale_ratio,
            "R_offset": R_offset,
            "src_fps": src_fps,
            "actions": actions_map,
        }
        self._ual_packs[pack] = pack_info
        return pack_info

    def load_quaternius(
        self,
        action_name: str,
        pack: str = "ual1",
        target_frames: Optional[int] = None,
        yaw_offset_deg: float = 0.0,
        in_place: bool = True,
        loop: bool = True,
        frame_frac: Tuple[float, float] = (0.0, 1.0),
        mirror_x: bool = False,
        strip_xy_drift: bool = True,
    ) -> List[Tuple[Vector, Dict[str, Matrix]]]:
        """Retarget any clip from Quaternius Universal Animation Library 1 (glTF) or 2 (FBX) onto Order66Rig."""
        s0 = clamp(float(frame_frac[0]), 0.0, 0.99)
        s1 = clamp(float(frame_frac[1]), s0 + 0.01, 1.0)
        key = f"UAL|{pack}|{action_name}|{target_frames}|{yaw_offset_deg:.1f}|{in_place}|{loop}|{s0:.4f}:{s1:.4f}|{mirror_x}|{strip_xy_drift}"
        if key in self.cache:
            return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in self.cache[key]]

        pinfo = self._ensure_ual_pack(pack)
        act = pinfo["actions"].get(action_name)
        if act is None:
            raise KeyError(f"Action '{action_name}' not found in Quaternius {pack}")

        tmp_scene = pinfo["scene"]
        arm = pinfo["arm"]
        can_to_src = pinfo["can_to_src"]
        mw = pinfo["mw"]
        mw_rot = pinfo["mw_rot"]
        R_rest_align = pinfo["R_rest_align"]
        scale_ratio = pinfo["scale_ratio"]
        R_offset = pinfo["R_offset"]
        src_fps = pinfo["src_fps"]

        prev_scene = bpy.context.window.scene if bpy.context.window else bpy.context.scene
        if bpy.context.window:
            bpy.context.window.scene = tmp_scene

        arm.animation_data.action = act
        if hasattr(act, "slots") and len(act.slots) > 0:
            arm.animation_data.action_slot = act.slots[0]

        f0, f1 = float(act.frame_range[0]), float(act.frame_range[1])
        sub_f0 = f0 + (f1 - f0) * s0
        sub_f1 = f0 + (f1 - f0) * s1
        src_dur = max(0.05, (sub_f1 - sub_f0) / max(src_fps, 1.0))
        if target_frames is None:
            target_frames = max(12, int(round(src_dur * FPS)))

        R_yaw = Matrix.Rotation(math.radians(yaw_offset_deg), 3, "Z")
        raw_hips: List[Vector] = []
        raw_frames: List[Dict[str, Matrix]] = []

        for idx in range(target_frames + 1):
            frac = idx / float(target_frames)
            src_f = sub_f0 + frac * (sub_f1 - sub_f0)
            i_f = int(math.floor(src_f))
            sub_f = src_f - i_f
            tmp_scene.frame_set(i_f, subframe=sub_f)
            bpy.context.view_layer.update()

            hips_pb = arm.pose.bones[can_to_src["Hips"]]
            hp_src = R_yaw @ (R_rest_align @ (mw @ hips_pb.head)) * scale_ratio
            raw_hips.append(hp_src)

            wr: Dict[str, Matrix] = {}
            for bn in self.rig.bones_order:
                if bn in can_to_src:
                    pb = arm.pose.bones[can_to_src[bn]]
                    R_src_pose = R_rest_align @ mw_rot @ pb.matrix.to_3x3().normalized()
                    wr[bn] = R_yaw @ R_src_pose @ R_offset[bn]
                else:
                    p = self.rig.parent[bn]
                    wr[bn] = (wr[p] @ self.rig.local_rest_R[bn]) if p else self.rig.rest_R[bn].copy()
            raw_frames.append(wr)

        if bpy.context.window and prev_scene:
            bpy.context.window.scene = prev_scene

        if in_place and len(raw_hips) > 1:
            if strip_xy_drift:
                x0, y0 = raw_hips[0].x, raw_hips[0].y
                dx_tot = raw_hips[-1].x - x0
                dy_tot = raw_hips[-1].y - y0
                n_m1 = max(1, len(raw_hips) - 1)
                for i, hp in enumerate(raw_hips):
                    hp.x -= x0 + dx_tot * (i / n_m1)
                    hp.y -= y0 + dy_tot * (i / n_m1)
            mean_x = sum(v.x for v in raw_hips) / len(raw_hips)
            mean_y = sum(v.y for v in raw_hips) / len(raw_hips)
            for hp in raw_hips:
                hp.x -= mean_x
                hp.y -= mean_y

        if mirror_x:
            swap_map: Dict[str, str] = {}
            for bn in self.rig.bones_order:
                if bn.startswith("Left") and ("Right" + bn[4:]) in self.rig.rest_R:
                    swap_map[bn] = "Right" + bn[4:]
                elif bn.startswith("Right") and ("Left" + bn[5:]) in self.rig.rest_R:
                    swap_map[bn] = "Left" + bn[5:]
                else:
                    swap_map[bn] = bn
            S = Matrix.Diagonal((-1.0, 1.0, 1.0))
            mir_hips: List[Vector] = []
            mir_frames: List[Dict[str, Matrix]] = []
            for hp, wr in zip(raw_hips, raw_frames):
                mir_hips.append(Vector((-hp.x, hp.y, hp.z)))
                wr_m: Dict[str, Matrix] = {}
                for bn in self.rig.bones_order:
                    src_bn = swap_map[bn]
                    D_src = wr[src_bn] @ self.rig.rest_R[src_bn].transposed()
                    wr_m[bn] = (S @ D_src @ S) @ self.rig.rest_R[bn]
                mir_frames.append(wr_m)
            raw_hips, raw_frames = mir_hips, mir_frames

        result = [(raw_hips[i], raw_frames[i]) for i in range(len(raw_frames))]
        if loop and len(result) > 4:
            hp0, wr0 = result[0]
            hpN, wrN = result[-1]
            dp = hp0 - hpN
            dq: Dict[str, Quaternion] = {}
            for bn in self.rig.bones_order:
                q0 = wr0[bn].to_quaternion().normalized()
                qN = wrN[bn].to_quaternion().normalized()
                d_q = q0 @ qN.conjugated()
                if d_q.w < 0.0:
                    d_q = -d_q
                dq[bn] = d_q
            blend_n = max(4, min(len(result) // 3, int(round(0.12 * target_frames))))
            id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
            for k in range(blend_n):
                idx = len(result) - 1 - blend_n + k
                u = (k + 1) / float(blend_n + 1)
                w = u * u * (3.0 - 2.0 * u)
                hp_i, wr_i = result[idx]
                hp_i = hp_i + dp * w
                wr_new: Dict[str, Matrix] = {}
                for bn in self.rig.bones_order:
                    q_fix = id_q.slerp(dq[bn], w).normalized()
                    wr_new[bn] = (q_fix @ wr_i[bn].to_quaternion().normalized()).to_matrix()
                result[idx] = (hp_i, wr_new)
            result[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})

        self.cache[key] = result
        return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in result]


def retime_mocap_clip(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    target_frames: int,
    loop: bool = False,
    time_warp_fn=None,
) -> List[Tuple[Vector, Dict[str, Matrix]]]:
    """Geodesically SLERP-resample any mocap clip to exact target_frames with optional C1 time warp."""
    if len(frames) < 2 or target_frames < 2:
        return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in frames]
    src_n = len(frames) - 1
    out: List[Tuple[Vector, Dict[str, Matrix]]] = []
    for i in range(target_frames + 1):
        u = i / float(target_frames)
        su = clamp(float(time_warp_fn(u)), 0.0, 1.0) if time_warp_fn is not None else u
        sf = su * src_n
        i0 = min(src_n, int(math.floor(sf)))
        i1 = min(src_n, i0 + 1)
        alpha = sf - i0
        hp0, wr0 = frames[i0]
        hp1, wr1 = frames[i1]
        hp = vlerp(hp0, hp1, alpha)
        wr = {bn: slerp_mat3(wr0[bn], wr1[bn], alpha) for bn in rig.bones_order}
        out.append((hp, wr))
    if loop:
        ensure_exact_loop_seam(rig, out)
    return out


def make_peak_time_warp(target_u: float, src_u: float):
    """Build a C1 monotone cubic warp mapping u=0->0, u=target_u->src_u, u=1->1."""
    t_u = clamp(target_u, 0.08, 0.92)
    s_u = clamp(src_u, 0.08, 0.92)

    def _warp(u: float) -> float:
        u = clamp(u, 0.0, 1.0)
        if u <= t_u:
            x = u / t_u
            return s_u * (x + 0.12 * math.sin(math.pi * x) * (s_u - t_u))
        x = (u - t_u) / (1.0 - t_u)
        return s_u + (1.0 - s_u) * (x - 0.12 * math.sin(math.pi * x) * (s_u - t_u))

    return _warp


def stitch_mocap_clips(
    rig: RigInfo,
    clip_a: List[Tuple[Vector, Dict[str, Matrix]]],
    clip_b: List[Tuple[Vector, Dict[str, Matrix]]],
    overlap_frames: int = 6,
    target_frames: Optional[int] = None,
) -> List[Tuple[Vector, Dict[str, Matrix]]]:
    """Seamlessly join two sequential mocap clips (e.g. Sword_Regular_A + A_Rec) with hips-aligned SLERP crossfade."""
    if not clip_a:
        return clip_b
    if not clip_b:
        return clip_a
    ov = max(1, min(overlap_frames, len(clip_a) - 1, len(clip_b) - 1))
    # Align clip_b starting hips XY to clip_a ending hips XY (keep vertical continuity via blend)
    hp_a_end = clip_a[-ov][0]
    hp_b_start = clip_b[0][0]
    dxy = Vector((hp_a_end.x - hp_b_start.x, hp_a_end.y - hp_b_start.y, 0.0))

    merged: List[Tuple[Vector, Dict[str, Matrix]]] = []
    for i in range(len(clip_a) - ov):
        hp, wr = clip_a[i]
        merged.append((hp.copy(), {k: v.copy() for k, v in wr.items()}))
    for k in range(ov):
        u = (k + 1) / float(ov + 1)
        w = u * u * (3.0 - 2.0 * u)
        hp_a, wr_a = clip_a[len(clip_a) - ov + k]
        hp_b, wr_b = clip_b[k]
        hp_b_al = hp_b + dxy * (1.0 - w * 0.5)
        hp_m = vlerp(hp_a, hp_b_al, w)
        wr_m = {bn: slerp_mat3(wr_a[bn], wr_b[bn], w) for bn in rig.bones_order}
        merged.append((hp_m, wr_m))
    for j in range(ov, len(clip_b)):
        hp_b, wr_b = clip_b[j]
        fade_out = clamp(1.0 - (j - ov) / max(1.0, float(len(clip_b) - ov)), 0.0, 1.0)
        merged.append((hp_b + dxy * (0.5 * fade_out), {k: v.copy() for k, v in wr_b.items()}))

    if target_frames is not None:
        return retime_mocap_clip(rig, merged, target_frames, loop=False)
    return merged


def ground_mocap_stance_feet_ik(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    loop: bool = True,
    contact_band: float = 0.065,
    max_side_lift_fix: float = 0.095,
) -> Tuple[float, List[float]]:
    """Eliminate L/R mocap foot hover so BOTH stance boots kiss Z=FOOT_SOLE_Z cleanly via 2-bone IK."""
    if not frames:
        return FOOT_SOLE_Z, []
    min_z, _ = ground_clip_feet(rig, frames, mode="cycle_shift" if loop else "min_floor")

    l_z: List[float] = []
    r_z: List[float] = []
    for hp, wr in frames:
        pos = rig.fk_positions(wr, hp)
        l_z.append(pos["LeftToeBase"].z)
        r_z.append(pos["RightToeBase"].z)

    zmin_l = min(l_z)
    zmin_r = min(r_z)
    l1, l2 = rig.rest_len["LeftUpLeg"], rig.rest_len["LeftLeg"]
    max_reach = (l1 + l2) * 0.986

    for i in range(len(frames)):
        hp, wr = frames[i]
        pos = rig.fk_positions(wr, hp)
        # First check if a tiny pelvis drop is needed so neither grounded leg hyperextends
        pelvis_drop = 0.0
        side_targets: Dict[str, Tuple[Vector, float, float, float, Vector]] = {}
        for side, toe_n, ank_n, knee_n, up_n, zmin_s, b2a in (
            ("L", "LeftToeBase", "LeftFoot", "LeftLeg", "LeftUpLeg", zmin_l, rig.l_ball_to_ankle),
            ("R", "RightToeBase", "RightFoot", "RightLeg", "RightUpLeg", zmin_r, rig.r_ball_to_ankle),
        ):
            dz_bias = zmin_s - FOOT_SOLE_Z
            if dz_bias <= 0.001 or dz_bias > max_side_lift_fix:
                continue
            tz = pos[toe_n].z
            if tz >= zmin_s + contact_band:
                continue
            # C1 smooth weight = 1.0 during stance, tapering smoothly to 0 as foot lifts into swing
            u_c = clamp((tz - (zmin_s + 0.008)) / max(1e-4, contact_band - 0.008), 0.0, 1.0)
            w_c = 1.0 - (u_c * u_c * (3.0 - 2.0 * u_c))
            new_z = max(FOOT_SOLE_Z, tz - dz_bias * w_c)
            tgt = v3(pos[toe_n].x, pos[toe_n].y, new_z)
            # Derive exact current foot yaw/pitch/roll from mocap ankle orientation (zero pop!)
            R_rel = wr[ank_n] @ rig.rest_R[ank_n].transposed()
            eul = R_rel.to_euler("ZXY")
            fyaw = math.degrees(eul.z)
            fpitch = math.degrees(eul.x)
            froll = -math.degrees(eul.y)
            # Derive exact knee pole from mocap thigh/calf bend plane
            leg_mid = (pos[up_n] + pos[ank_n]) * 0.5
            kp = safe_norm(pos[knee_n] - leg_mid, v3(0.20 if side == "L" else -0.20, -1.0, 0.10))
            side_targets[side] = (tgt, fyaw, fpitch, froll, kp)

            R_fd = (
                Matrix.Rotation(math.radians(fyaw), 3, "Z")
                @ Matrix.Rotation(math.radians(-froll), 3, "Y")
                @ Matrix.Rotation(math.radians(fpitch), 3, "X")
            )
            ank_tgt = tgt + R_fd @ b2a
            hip_h = hp + wr["Hips"] @ rig.local_head_offset[up_n]
            d_req = (ank_tgt - hip_h).length
            if d_req > max_reach:
                pelvis_drop = max(pelvis_drop, (d_req - max_reach) * 1.15)

        if pelvis_drop > 1e-4:
            hp = v3(hp.x, hp.y, hp.z - pelvis_drop)
            frames[i] = (hp, wr)

        for side, (tgt, fyaw, fpitch, froll, kp) in side_targets.items():
            solve_leg_ik(
                rig, wr, hp, side, tgt, fyaw, fpitch,
                knee_pole_hint=kp,
                toe_flat_on_ground=(tgt.z <= FOOT_SOLE_Z + 0.015),
                foot_roll_deg=froll,
            )

    min_z, footsteps = ground_clip_feet(rig, frames, mode="cycle_shift" if loop else "min_floor")
    if loop:
        ensure_exact_loop_seam(rig, frames)
    return min_z, footsteps


def damp_locomotion_bounce(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    hip_bob_scale: float = 0.55,
    max_double_air_z: float = 0.045,
    loop: bool = True,
) -> None:
    """Damp excessive vertical hip hop & double-foot flight phase for grounded heavy-armor combat running.

    Compresses vertical pelvis bounce around its cycle mean and smoothly lowers airborne peaks
    where both boots float above `FOOT_SOLE_Z + max_double_air_z`, then resolves any resulting
    stance-foot floor clip via 2-bone leg IK so knees naturally absorb the armored weight.
    """
    n = len(frames)
    if n < 3:
        return
    # Work on unique cycle samples (exclude duplicate closing frame when loop=True)
    m = (n - 1) if (loop and n > 2) else n
    mean_hz = sum(frames[i][0].z for i in range(m)) / float(m)

    raw_dz: List[float] = []
    for i in range(m):
        hp, wr = frames[i]
        dz_bob = (hp.z - mean_hz) * (hip_bob_scale - 1.0)
        hp_test = v3(hp.x, hp.y, hp.z + dz_bob)
        pos = rig.fk_positions(wr, hp_test)
        min_foot_z = min(pos["LeftToeBase"].z, pos["RightToeBase"].z)
        air_excess = max(0.0, min_foot_z - (FOOT_SOLE_Z + max_double_air_z))
        raw_dz.append(dz_bob - air_excess)

    # C-infinity circular Gaussian smoothing so pelvis elevation never kinks
    kernel = (0.12, 0.24, 0.28, 0.24, 0.12)
    smooth_dz = list(raw_dz)
    for _pass in range(2):
        nxt: List[float] = []
        for i in range(m):
            acc = 0.0
            for k_off, kw in enumerate(kernel, start=-2):
                idx = (i + k_off) % m if loop else max(0, min(m - 1, i + k_off))
                acc += smooth_dz[idx] * kw
            nxt.append(acc)
        smooth_dz = nxt

    for i in range(m):
        hp, wr = frames[i]
        hp_new = v3(hp.x, hp.y, hp.z + smooth_dz[i])
        pos = rig.fk_positions(wr, hp_new)
        # Keep any foot pushed below floor level cleanly planted via 2-bone IK (natural knee flex!)
        for side, toe_n, ank_n, knee_n, up_n in (
            ("L", "LeftToeBase", "LeftFoot", "LeftLeg", "LeftUpLeg"),
            ("R", "RightToeBase", "RightFoot", "RightLeg", "RightUpLeg"),
        ):
            tz = pos[toe_n].z
            if tz < FOOT_SOLE_Z:
                tgt = v3(pos[toe_n].x, pos[toe_n].y, FOOT_SOLE_Z)
                R_rel = wr[ank_n] @ rig.rest_R[ank_n].transposed()
                eul = R_rel.to_euler("ZXY")
                fyaw = math.degrees(eul.z)
                fpitch = math.degrees(eul.x)
                froll = -math.degrees(eul.y)
                leg_mid = (pos[up_n] + pos[ank_n]) * 0.5
                kp = safe_norm(pos[knee_n] - leg_mid, v3(0.08 if side == "L" else -0.08, -1.0, 0.08))
                solve_leg_ik(
                    rig, wr, hp_new, side, tgt, fyaw, fpitch,
                    knee_pole_hint=kp,
                    toe_flat_on_ground=True,
                    foot_roll_deg=froll,
                )
        frames[i] = (hp_new, wr)

    if loop and n > 2:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})


def blend_mocap_breathing_onto_pose(
    rig: RigInfo,
    base_spec: dict,
    mocap_frames: List[Tuple[Vector, Dict[str, Matrix]]],
    amp: float = 0.25,
    loop: bool = True,
) -> List[Tuple[Vector, Dict[str, Matrix]]]:
    """Layer subtle organic Quaternius mocap breathing/weight shift onto a canonical pose with 0.000m locked feet."""
    base_hp, base_wr = solve_pose_spec(rig, base_spec)
    mc_hp0, mc_wr0 = mocap_frames[0]
    # Compute mean mocap pose across cycle so perturbation is strictly zero-mean around base_spec!
    mean_mc_hp = Vector((0.0, 0.0, 0.0))
    for hp_m, _ in mocap_frames:
        mean_mc_hp += hp_m
    mean_mc_hp /= max(1, len(mocap_frames))

    torso_bones = ("Hips", "Spine", "Spine1", "Spine2")
    mean_q: Dict[str, Quaternion] = {}
    for bn in torso_bones:
        q0 = mc_wr0[bn].to_quaternion().normalized()
        acc = Quaternion((0.0, 0.0, 0.0, 0.0))
        for _, wr_m in mocap_frames:
            qm = wr_m[bn].to_quaternion().normalized()
            if qm.dot(q0) < 0.0:
                qm = -qm
            acc.w += qm.w; acc.x += qm.x; acc.y += qm.y; acc.z += qm.z
        mean_q[bn] = acc.normalized()

    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    out: List[Tuple[Vector, Dict[str, Matrix]]] = []
    for hp_m, wr_m in mocap_frames:
        dhp = (hp_m - mean_mc_hp) * amp
        # Keep horizontal shift subtle so stance stays rock-solid
        hp = base_hp + Vector((dhp.x * 0.45, dhp.y * 0.35, dhp.z * 0.70))
        wr = {k: v.copy() for k, v in base_wr.items()}
        for bn in torso_bones:
            qm = wr_m[bn].to_quaternion().normalized()
            dq = qm @ mean_q[bn].conjugated()
            if dq.w < 0.0:
                dq = -dq
            dq_scaled = id_q.slerp(dq, amp).normalized()
            wr[bn] = dq_scaled.to_matrix() @ base_wr[bn]

        # Re-lock head dead-straight forward (horizon locked!)
        R_hd = char_rot_matrix(*base_spec["head_rot"])
        q_sp2 = (wr["Spine2"] @ rig.rest_R["Spine2"].transposed()).to_quaternion()
        q_hd = R_hd.to_quaternion()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        wr["Neck"] = q_sp2.slerp(q_hd, 0.5).to_matrix() @ rig.rest_R["Neck"]
        wr["Head"] = R_hd @ rig.rest_R["Head"]
        wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Re-solve arms relative to live breathing Spine2 so weapon/hands follow chest organically!
        pos = rig.fk_positions(wr, hp)
        p_sp2 = pos["Spine2"]
        bob = p_sp2 - rig.fk_positions(base_wr, base_hp)["Spine2"]
        if base_spec["arm_mode"] == "rifle_2h":
            rpos = base_spec["rifle_pos"] + bob * 0.80
            rdir = safe_norm(base_spec["rifle_dir"])
            rup = safe_norm(base_spec.get("rifle_up", UP))
            r_left = safe_norm(rup.cross(rdir), LEFT)
            rup = safe_norm(rdir.cross(r_left), UP)
            R_rh = build_hand_world_R("R", safe_norm(rdir * 0.92 + rup * 0.38), r_left)
            lpos = rpos + rdir * base_spec.get("rifle_fore_dist", 0.304) - rup * 0.025 + r_left * 0.015
            R_lh = build_hand_world_R("L", safe_norm(rdir * 0.88 - r_left * 0.32), rup)
            solve_arm_ik(rig, wr, p_sp2, "R", rpos, base_spec["r_elbow_pole"], R_rh, base_spec.get("shrug", 0.16))
            solve_arm_ik(rig, wr, p_sp2, "L", lpos, base_spec["l_elbow_pole"], R_lh, base_spec.get("shrug", 0.16))
            apply_finger_preset(rig, wr, "R", base_spec.get("r_fingers", "grip_rifle_r"))
            apply_finger_preset(rig, wr, "L", base_spec.get("l_fingers", "grip_rifle_l"))
        out.append((hp, wr))

    # Bolt BOTH boots to exact base_spec coordinates via 2-bone leg IK (0.000m drift!)
    enforce_foot_lock_ik(
        rig, out,
        l_target=base_spec["l_foot"], r_target=base_spec["r_foot"],
        l_yaw=base_spec["l_foot_yaw"], r_yaw=base_spec["r_foot_yaw"],
        l_pitch=base_spec.get("l_foot_pitch", 0.0), r_pitch=base_spec.get("r_foot_pitch", 0.0),
        l_knee_pole=base_spec.get("l_knee_pole"), r_knee_pole=base_spec.get("r_knee_pole"),
        toe_flat=True, lock_l=True, lock_r=True,
    )
    if loop:
        ensure_exact_loop_seam(rig, out)
    return out


def ping_pong_loop(
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    target_frames: int,
) -> List[Tuple[Vector, Dict[str, Matrix]]]:
    """Build a seamless C0-continuous looping breathing clip by smoothly ping-ponging a mocap slice."""
    if len(frames) < 2:
        return frames
    half_n = max(4, target_frames // 2)
    src_len = len(frames) - 1
    out: List[Tuple[Vector, Dict[str, Matrix]]] = []
    for i in range(target_frames + 1):
        phase = i / float(target_frames)
        # Cosine ping-pong gives smooth zero-velocity turnaround at both ends
        u = 0.5 * (1.0 - math.cos(2.0 * math.pi * phase))
        sf = u * src_len
        i0 = min(src_len, int(math.floor(sf)))
        i1 = min(src_len, i0 + 1)
        alpha = sf - i0
        hp0, wr0 = frames[i0]
        hp1, wr1 = frames[i1]
        hp = vlerp(hp0, hp1, alpha)
        wr = {bn: slerp_mat3(wr0[bn], wr1[bn], alpha) for bn in wr0}
        out.append((hp, wr))
    out[-1] = (out[0][0].copy(), {k: v.copy() for k, v in out[0][1].items()})
    return out


def smooth_clip_quats(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    loop: bool = False,
    strength: float = 0.40,
    passes: int = 1,
    bone_filter=None,
) -> None:
    """Apply geodesic 3-tap quaternion smoothing across frames (zero gimbal artifacts)."""
    n = len(frames)
    if n < 3:
        return
    target_bones = [bn for bn in rig.bones_order if (bone_filter is None or bn in bone_filter)]
    for _ in range(max(1, passes)):
        src_qs: List[Dict[str, Quaternion]] = [
            {bn: wr[bn].to_quaternion().normalized() for bn in target_bones}
            for _, wr in frames
        ]
        for i in range(n):
            if not loop and (i == 0 or i == n - 1):
                continue
            i_prev = (i - 1) % (n - 1) if loop else (i - 1)
            i_next = (i + 1) % (n - 1) if loop else (i + 1)
            wr = frames[i][1]
            for bn in target_bones:
                qp = src_qs[i_prev][bn]
                qc = src_qs[i][bn]
                qn = src_qs[i_next][bn]
                if qp.dot(qc) < 0.0:
                    qp = -qp
                if qn.dot(qc) < 0.0:
                    qn = -qn
                q_neighbors = qp.slerp(qn, 0.5).normalized()
                if q_neighbors.dot(qc) < 0.0:
                    q_neighbors = -q_neighbors
                q_avg = qc.slerp(q_neighbors, 0.5).normalized()
                wr[bn] = qc.slerp(q_avg, strength).normalized().to_matrix()
        if loop:
            frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})


def align_mocap_rifle_hands(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    aim_target_dir: Optional[Vector] = None,
    aim_blend: float = 0.55,
    fore_dist: float = 0.270,
    mode: str = "rifle_2h",
    shrug: float = 0.20,
    left_weight_fn=None,
    rifle_up: Optional[Vector] = None,
) -> None:
    """Align mocap arms/hands to exact DC-15S rifle_2h grip convention while preserving mocap pocket motion."""
    if aim_target_dir is None:
        aim_target_dir = FWD
    aim_t = safe_norm(aim_target_dir, FWD)
    n_m1 = max(1, len(frames) - 1)
    L_BONES = ("LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand")
    prev_r_left: Optional[Vector] = None
    prev_rd: Optional[Vector] = None

    for i, (hp, wr) in enumerate(frames):
        u = i / n_m1
        pos = rig.fk_positions(wr, hp)
        p_sp2 = pos["Spine2"]
        p_ra = pos["RightArm"]
        p_rfa = pos["RightForeArm"]
        p_rh = pos["RightHand"]
        p_la = pos["LeftArm"]
        p_lfa = pos["LeftForeArm"]
        p_lh = pos["LeftHand"]

        if mode == "right_orient_only":
            fa_dir = safe_norm(p_rh - p_rfa, FWD)
            if prev_r_left is not None:
                r_left = prev_r_left - fa_dir * prev_r_left.dot(fa_dir)
                if r_left.length < 1e-4:
                    r_left = UP.cross(fa_dir)
            else:
                up_ref = UP if abs(fa_dir.dot(UP)) < 0.88 else FWD
                r_left = up_ref.cross(fa_dir)
            r_left = safe_norm(r_left, LEFT)
            prev_r_left = r_left.copy()
            ru = safe_norm(fa_dir.cross(r_left), UP)
            wr["RightHand"] = build_hand_world_R("R", safe_norm(fa_dir * 0.88 + ru * 0.45), r_left)
            apply_finger_preset(rig, wr, "R", "grip_rifle_r")
            continue

        # Save original mocap left-arm rotations so left_weight_fn can smoothly blend 0..1
        l_mc_saved = {bn: wr[bn].copy() for bn in L_BONES}

        rd_mc = safe_norm(p_lh - p_rh, aim_t)
        dot_w = clamp((rd_mc.dot(aim_t) - 0.05) / 0.30, 0.0, 1.0)
        eff_blend = 1.0 - (1.0 - aim_blend) * dot_w
        rd = slerp_dir(rd_mc, aim_t, eff_blend)
        if prev_rd is not None:
            rd = slerp_dir(prev_rd, rd, 0.80)
        prev_rd = rd.copy()

        ru = safe_norm(rifle_up, UP) if rifle_up is not None else UP.copy()
        r_left = safe_norm(ru.cross(rd), LEFT)
        ru = safe_norm(rd.cross(r_left), UP)

        R_rh = build_hand_world_R("R", safe_norm(rd * 0.92 + ru * 0.38), r_left)
        R_lh = build_hand_world_R("L", safe_norm(rd * 0.88 - r_left * 0.32), ru)

        r_pole_mc = safe_norm(p_rfa - (p_ra + p_rh) * 0.5, v3(-0.75, 0.50, -0.40))
        l_pole_mc = safe_norm(p_lfa - (p_la + p_lh) * 0.5, v3(0.55, 0.38, -0.72))
        r_pole = slerp_dir(r_pole_mc, v3(-0.75, 0.50, -0.40), 0.55)
        l_pole = slerp_dir(l_pole_mc, v3(0.55, 0.38, -0.72), 0.55)

        rp = p_rh
        solve_arm_ik(rig, wr, p_sp2, "R", rp, r_pole, R_rh, shrug)
        apply_finger_preset(rig, wr, "R", "grip_rifle_r")

        lw = float(left_weight_fn(i, u)) if left_weight_fn is not None else (0.0 if mode == "right_only" else 1.0)
        if lw > 0.001:
            lp = rp + rd * fore_dist - ru * 0.025 + r_left * 0.015
            solve_arm_ik(rig, wr, p_sp2, "L", lp, l_pole, R_lh, shrug)
            if lw < 0.999:
                for bn in L_BONES:
                    wr[bn] = slerp_mat3(l_mc_saved[bn], wr[bn], lw)
        else:
            for bn in L_BONES:
                wr[bn] = l_mc_saved[bn]
        apply_finger_preset(rig, wr, "L", ("force_open", "grip_rifle_l", clamp(lw, 0.0, 1.0)))


def align_mocap_saber_2h(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    hilt_sep: float = 0.135,
    mode: str = "saber_2h",
    shrug: float = 0.22,
    two_hand_weight_fn=None,
    r_finger_preset: str = "grip_saber",
    l_release_preset: str = "relaxed",
    mirrored_source: bool = False,
) -> None:
    """Align mocap arms/hands to canonical lightsaber grip convention while preserving mocap arcs."""
    L_BONES = ("LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand")
    n_m1 = max(1, len(frames) - 1)
    prev_bd: Optional[Vector] = None
    prev_palm: Optional[Vector] = None
    prev_l_pole: Optional[Vector] = None

    for i, (hp, wr) in enumerate(frames):
        u = i / n_m1
        pos = rig.fk_positions(wr, hp)
        lw = (
            clamp(float(two_hand_weight_fn(i, u)), 0.0, 1.0)
            if two_hand_weight_fn is not None
            else (0.0 if mode == "right_orient_only" else 1.0)
        )

        bd_fallback = prev_bd if prev_bd is not None else safe_norm(v3(0.32, -0.82, 0.48))
        bd_1h = safe_norm(wr["RightHand"].col[0], bd_fallback)
        d_hands = (pos["LeftHand"] - pos["RightHand"]) if mirrored_source else (pos["RightHand"] - pos["LeftHand"])
        bd_2h = d_hands.normalized() if d_hands.length > 0.04 else bd_1h

        bd = slerp_dir(bd_1h, bd_2h, lw)
        if prev_bd is not None:
            bd = slerp_dir(prev_bd, bd, 0.85)
        prev_bd = bd.copy()

        palm_fallback = prev_palm if prev_palm is not None else v3(0.65, 0.35, -0.45)
        palm_mc = safe_norm(wr["RightHand"].col[2], palm_fallback)
        R_rh = build_hand_world_R("R", bd, palm_mc, prev_palm=prev_palm)
        prev_palm = R_rh.col[2].copy()

        if mode == "right_orient_only":
            wr["RightHand"] = R_rh
            apply_finger_preset(rig, wr, "R", r_finger_preset)
            apply_finger_preset(rig, wr, "L", l_release_preset)
            continue

        l_mc_saved = {bn: wr[bn].copy() for bn in L_BONES}
        l_off = pos["LeftForeArm"] - (pos["LeftArm"] + pos["LeftHand"]) * 0.5
        l_fallback = prev_l_pole if prev_l_pole is not None else v3(0.75, 0.55, -0.35)
        if l_off.length > 0.05:
            l_pole = l_off.normalized()
            if prev_l_pole is not None:
                l_pole = slerp_dir(prev_l_pole, l_pole, 0.55)
        else:
            l_pole = l_fallback.copy()
        prev_l_pole = l_pole.copy()

        wr["RightHand"] = R_rh
        apply_finger_preset(rig, wr, "R", r_finger_preset)

        if lw > 0.001:
            lp = pos["RightHand"] - bd * hilt_sep
            R_lh = build_hand_world_R("L", bd, -R_rh.col[2])
            solve_arm_ik(rig, wr, pos["Spine2"], "L", lp, l_pole, R_lh, shrug)
            if lw < 0.999:
                for bn in L_BONES:
                    wr[bn] = slerp_mat3(l_mc_saved[bn], wr[bn], lw)
        else:
            for bn in L_BONES:
                wr[bn] = l_mc_saved[bn]
        apply_finger_preset(rig, wr, "L", (l_release_preset, "grip_saber", lw))


def layer_upper_body_on_mocap(
    rig: RigInfo,
    mocap_frames: List[Tuple[Vector, Dict[str, Matrix]]],
    upper_fn,
    spine_lean_pitch: float = 0.0,
    spine_yaw_bias: float = 0.0,
    enable_robe: bool = True,
    ground_mode: str = "cycle_shift",
    wind_back: float = 0.0,
    air_updraft: float = 0.0,
    loop: bool = True,
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], float, List[float]]:
    """Keep organic Mixamo lower-body locomotion + hip bounce while layering crisp weapon/guard upper body!"""
    n = len(mocap_frames)
    out: List[Tuple[Vector, Dict[str, Matrix]]] = []

    for i, (hp, wr_mc) in enumerate(mocap_frames):
        phase = (i / max(1, n - 1)) * 2.0 * math.pi
        wr = {k: v.copy() for k, v in wr_mc.items()}

        # Optional athletic forward lean / twist added smoothly onto Mixamo Spine chain
        if abs(spine_lean_pitch) > 1e-3 or abs(spine_yaw_bias) > 1e-3:
            R_add1 = char_rot_matrix(spine_lean_pitch * 0.35, spine_yaw_bias * 0.35, 0.0)
            R_add2 = char_rot_matrix(spine_lean_pitch * 0.70, spine_yaw_bias * 0.70, 0.0)
            R_add3 = char_rot_matrix(spine_lean_pitch, spine_yaw_bias, 0.0)
            wr["Spine"] = R_add1 @ wr["Spine"]
            wr["Spine1"] = R_add2 @ wr["Spine1"]
            wr["Spine2"] = R_add3 @ wr["Spine2"]

        # Stabilize Head forward toward target (-Y) with subtle organic motion
        sp2_delta = wr["Spine2"] @ rig.rest_R["Spine2"].transposed()
        head_override = upper_fn(phase, hp, wr)
        if head_override is None:
            out.append((hp.copy(), wr))
            continue

        # Smoothly blend Spine1/Spine2 yaw/pitch if requested by upper_fn (e.g. strafe lock-on!)
        if "target_spine2_rot" in head_override:
            tp, ty, tr = head_override["target_spine2_rot"]
            bw = head_override.get("spine_blend", 0.65)
            R_t = char_rot_matrix(tp, ty, tr)
            for sname, sw in (("Spine", 0.30), ("Spine1", 0.65), ("Spine2", 1.0)):
                cur_d = (wr[sname] @ rig.rest_R[sname].transposed()).to_quaternion()
                tar_d = R_t.to_quaternion()
                if cur_d.dot(tar_d) < 0.0:
                    tar_d = -tar_d
                blended = cur_d.slerp(tar_d, bw * sw).to_matrix()
                wr[sname] = blended @ rig.rest_R[sname]

        # Recompute Spine2 world position after spine adjustments
        p_sp = hp + wr["Hips"] @ rig.local_head_offset["Spine"]
        p_sp1 = p_sp + wr["Spine"] @ rig.local_head_offset["Spine1"]
        p_sp2 = p_sp1 + wr["Spine1"] @ rig.local_head_offset["Spine2"]

        # Head horizon stabilization
        hdp, hdy, hdr = head_override.get("head_rot", (0.0, 0.0, 0.0))
        R_hd_t = char_rot_matrix(hdp, hdy, hdr)
        q_sp2 = (wr["Spine2"] @ rig.rest_R["Spine2"].transposed()).to_quaternion()
        q_hd = R_hd_t.to_quaternion()
        if q_sp2.dot(q_hd) < 0.0:
            q_hd = -q_hd
        wr["Neck"] = q_sp2.slerp(q_hd, 0.5).to_matrix() @ rig.rest_R["Neck"]
        wr["Head"] = R_hd_t @ rig.rest_R["Head"]
        wr["HeadTop_End"] = wr["Head"] @ rig.local_rest_R["HeadTop_End"]

        # Solve upper-body weapon / guard arms relative to live Spine2 height (preserves real stride bob without over-reaching!)
        bob_z = p_sp2.z - rig.rest_P["Spine2"].z
        bob_x = (p_sp2.x - rig.rest_P["Spine2"].x) * 0.45
        bob_y = (p_sp2.y - rig.rest_P["Spine2"].y) * 0.45
        bob = v3(bob_x, bob_y, bob_z)

        mode = head_override["arm_mode"]
        shrug = head_override.get("shrug", 0.22)
        rp = head_override.get("r_elbow_pole", v3(-0.75, 0.55, -0.35))
        lp = head_override.get("l_elbow_pole", v3(0.75, 0.55, -0.35))

        if mode == "saber_2h":
            hpos = head_override["hilt_pos"] + bob
            bdir = safe_norm(head_override["blade_dir"])
            phint = safe_norm(head_override.get("hilt_palm_hint", v3(0.65, 0.35, -0.40)))
            sep = head_override.get("hilt_grip_sep", 0.135)
            R_rh = build_hand_world_R("R", bdir, phint)
            R_lh = build_hand_world_R("L", bdir, -phint)
            solve_arm_ik(rig, wr, p_sp2, "R", hpos, rp, R_rh, shrug)
            solve_arm_ik(rig, wr, p_sp2, "L", hpos - bdir * sep, lp, R_lh, shrug)
        elif mode == "saber_1h_mocap_l":
            # Right arm holds saber cleanly while Left arm keeps organic Mixamo running swing!
            hpos = head_override["hilt_pos"] + bob
            bdir = safe_norm(head_override["blade_dir"])
            phint = safe_norm(head_override.get("hilt_palm_hint", v3(0.5, 0.3, -0.8)))
            R_rh = build_hand_world_R("R", bdir, phint)
            solve_arm_ik(rig, wr, p_sp2, "R", hpos, rp, R_rh, shrug)
            # Re-chain LeftArm slightly to follow modified Spine2 if Spine2 changed
        elif mode == "saber_1h":
            hpos = head_override["hilt_pos"] + bob
            bdir = safe_norm(head_override["blade_dir"])
            phint = safe_norm(head_override.get("hilt_palm_hint", v3(0.5, 0.3, -0.8)))
            R_rh = build_hand_world_R("R", bdir, phint)
            solve_arm_ik(rig, wr, p_sp2, "R", hpos, rp, R_rh, shrug)
            lpos = head_override["l_hand_pos"] + bob
            R_lh = build_hand_world_R("L", safe_norm(head_override["l_hand_grip"]), safe_norm(head_override["l_hand_palm"]))
            solve_arm_ik(rig, wr, p_sp2, "L", lpos, lp, R_lh, shrug)
        elif mode == "rifle_2h":
            rpos = head_override["rifle_pos"] + bob
            rdir = safe_norm(head_override["rifle_dir"])
            rup = safe_norm(head_override.get("rifle_up", UP))
            r_left = safe_norm(rup.cross(rdir), LEFT)
            rup = safe_norm(rdir.cross(r_left), UP)
            R_rh = build_hand_world_R("R", safe_norm(rdir * 0.92 + rup * 0.38), r_left)
            lpos = rpos + rdir * head_override.get("rifle_fore_dist", 0.27) - rup * 0.025 + r_left * 0.015
            R_lh = build_hand_world_R("L", safe_norm(rdir * 0.88 - r_left * 0.32), rup)
            solve_arm_ik(rig, wr, p_sp2, "R", rpos, rp, R_rh, shrug)
            solve_arm_ik(rig, wr, p_sp2, "L", lpos, lp, R_lh, shrug)

        apply_finger_preset(rig, wr, "R", head_override.get("r_fingers", "grip_saber"))
        apply_finger_preset(rig, wr, "L", head_override.get("l_fingers", "grip_saber"))

        out.append((hp.copy(), wr))

    if loop and len(out) > 1:
        out[-1] = (out[0][0].copy(), {k: v.copy() for k, v in out[0][1].items()})

    simulate_robe_bones(rig, out, loop=loop, enable_robe=enable_robe, air_updraft=air_updraft, wind_back=wind_back)
    min_z, footsteps = ground_clip_feet(rig, out, mode=ground_mode)
    return out, min_z, footsteps


# ---------------------------------------------------------------------------
# JEDI CANONICAL STANCE & 27 CLIPS (Ghost of Tsushima Single-Blade Mastery!)
# ---------------------------------------------------------------------------
def jedi_ready_pose() -> dict:
    """Composed upright Episode III Obi-Wan / Jedi: Survivor single-blade ready stance."""
    return make_pose(
        hips_pos=v3(0.0, 0.0, 0.992),
        hips_rot=(1.2, -16.0, -0.5),
        spine_rot=(0.7, 8.0, 0.45),
        head_rot=(-0.6, 1.5, -0.15),
        l_foot=v3(0.130, -0.115, FOOT_SOLE_Z),
        l_foot_yaw=10.0,
        r_foot=v3(-0.145, 0.110, FOOT_SOLE_Z),
        r_foot_yaw=-22.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.055, -0.275, 1.065),
        blade_dir=safe_norm(v3(-0.34, -0.68, 0.65)),
        hilt_palm_hint=safe_norm(v3(0.68, 0.24, 0.20)),
        r_elbow_pole=safe_norm(v3(-0.32, 0.45, -0.83)),
        l_elbow_pole=safe_norm(v3(0.55, 0.30, -0.78)),
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )



# ---------------------------------------------------------------------------
# Shared Trooper & Jedi Stance / Cover / Roll / Deflect Helpers
# ---------------------------------------------------------------------------
def trooper_aim_pose() -> dict:
    """Episode III 501st Jedi Temple Hangar high-shouldered combat ADS & wind-up telegraph stance."""
    return make_pose(
        hips_pos=v3(0.0, -0.018, 0.928),
        hips_rot=(7.5, -20.0, 0.0),
        spine_rot=(11.5, -4.0, 0.0),
        head_rot=(3.0, 0.0, -3.5),  # Disciplined straight downrange sightline + cheek weld
        l_foot=v3(0.180, -0.245, FOOT_SOLE_Z), l_foot_yaw=9.5,
        r_foot=v3(-0.188, -0.010, FOOT_SOLE_Z), r_foot_yaw=-12.5,
        l_knee_pole=safe_norm(v3(0.01, -1.0, 0.08)),
        r_knee_pole=safe_norm(v3(-0.01, -1.0, 0.08)),
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.144, -0.285, 1.386),
        rifle_dir=safe_norm(v3(0.0, -1.0, 0.0)),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        # Crisp tucked CQB shooting elbows with clean Phase II chestplate clearance (u >= 1.0)
        r_elbow_pole=safe_norm(v3(-0.68, 0.22, -0.70)),
        l_elbow_pole=safe_norm(v3(0.58, -0.08, -0.81)),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
        shrug=0.22,
    )


def trooper_low_ready_pose() -> dict:
    """Episode III 501st Jedi Temple Hangar upright guard stance with diagonal low-ready DC-15S."""
    return make_pose(
        hips_pos=v3(0.0, 0.0, 1.020),
        hips_rot=(3.5, -6.0, 0.0),
        spine_rot=(6.5, 4.0, 0.0),
        head_rot=(0.5, 0.0, 0.0),
        l_foot=v3(0.168, -0.185, FOOT_SOLE_Z), l_foot_yaw=9.0,
        r_foot=v3(-0.175, -0.065, FOOT_SOLE_Z), r_foot_yaw=-11.0,
        l_knee_pole=safe_norm(v3(-0.02, -1.0, 0.08)),
        r_knee_pole=safe_norm(v3(0.02, -1.0, 0.08)),
        arm_mode="rifle_2h",
        # Authoritative Episode III low-ready across lower chest/upper abdomen, exact 0.266m palm sep, zero chest clip!
        rifle_pos=v3(-0.118, -0.258, 1.178),
        rifle_dir=safe_norm(v3(0.84, -0.50, -0.20)),
        rifle_up=UP.copy(),
        rifle_fore_dist=0.304,
        r_elbow_pole=safe_norm(v3(-0.82, 0.20, -0.54)),
        l_elbow_pole=safe_norm(v3(0.92, -0.14, -0.36)),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
        shrug=0.16,
    )


# ---------------------------------------------------------------------------
# AAA Foot-Locking IK, Arm-Torso Clearance & Zero-Slide Tactical Gait Engine
# ---------------------------------------------------------------------------
def compute_hand_palm_pos(pos: Dict[str, Vector], is_right: bool) -> Vector:
    """Exact mirror of TrooperController.compute_hand_palm_world in Blender armature space."""
    pfx = "RightHand" if is_right else "LeftHand"
    return (pos[pfx] + pos[pfx + "Middle1"] + pos[pfx + "Middle2"] + pos[pfx + "Thumb2"]) * 0.25


def _torso_ellipsoid_u(p_loc: Vector, rx: float, rz: float) -> float:
    """Exact mirror of PistolStanceModifier._torso_ellipsoid_u in Spine2 local space."""
    if p_loc.y < -0.36 or p_loc.y > 0.14:
        return 2.0
    y_t = clamp((p_loc.y + 0.22) / 0.30, 0.0, 1.0)
    rx_y = rx * lerp(0.93, 1.02, y_t)
    rz_y = rz * lerp(0.95, 1.02, y_t)
    dz = p_loc.z - 0.015
    ex = p_loc.x / rx_y
    ez = dz / rz_y
    return ex * ex + ez * ez


def compute_arm_torso_clearance(
    rig: RigInfo, hips_pos: Vector, world_R: Dict[str, Matrix]
) -> Tuple[float, float]:
    """Return (u_left, u_right) Phase II chestplate clearance (>= 1.0 means zero self-clipping)."""
    pos = rig.fk_positions(world_R, hips_pos)
    p_s2 = pos["Spine2"]
    R_s2_inv = world_R["Spine2"].transposed()

    def _side_u(pfx: str) -> float:
        s_loc = R_s2_inv @ (pos[pfx + "Arm"] - p_s2)
        e_loc = R_s2_inv @ (pos[pfx + "ForeArm"] - p_s2)
        h_loc = R_s2_inv @ (pos[pfx + "Hand"] - p_s2)
        u = _torso_ellipsoid_u(e_loc, 0.258, 0.244)
        u = min(u, _torso_ellipsoid_u(s_loc.lerp(e_loc, 0.62), 0.258 * 0.94, 0.244 * 0.94))
        u = min(u, _torso_ellipsoid_u(e_loc.lerp(h_loc, 0.40), 0.226, 0.232))
        u = min(u, _torso_ellipsoid_u(e_loc.lerp(h_loc, 0.72), 0.226, 0.232))
        u = min(u, _torso_ellipsoid_u(h_loc, 0.226, 0.232))
        return u

    return _side_u("Left"), _side_u("Right")


def ensure_exact_loop_seam(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]]
) -> None:
    """Guarantee exact 0.00 deg float32 quaternion loop seam (frame 0 == frame N)."""
    if len(frames) < 2:
        return
    hp0, wr0 = frames[0]
    _, q0 = rig.world_to_pose_basis(wr0, hp0)
    for bn in rig.bones_order:
        if abs(q0[bn].dot(q0[bn])) < 1.0:
            base_mat = wr0[bn].copy()
            for step in range(1, 16):
                wr0[bn] = base_mat @ Matrix.Rotation(step * 1.0e-5, 3, "Y")
                _, q_test = rig.world_to_pose_basis(wr0, hp0)
                if abs(q_test[bn].dot(q_test[bn])) >= 1.0:
                    q0 = q_test
                    break
    frames[-1] = (hp0.copy(), {k: v.copy() for k, v in wr0.items()})


def enforce_foot_lock_ik(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    l_target: Optional[Vector] = None,
    r_target: Optional[Vector] = None,
    l_yaw: Optional[float] = None,
    r_yaw: Optional[float] = None,
    l_pitch: float = 0.0,
    r_pitch: float = 0.0,
    l_knee_pole: Optional[Vector] = None,
    r_knee_pole: Optional[Vector] = None,
    toe_flat: bool = True,
    lock_l: bool = True,
    lock_r: bool = True,
) -> None:
    """Pin one or both feet via exact 2-bone leg IK to constant exact floor coords (0.000m drift)."""
    if not frames:
        return

    # Auto-derive anchor XY & yaw from frame 0 if not explicitly supplied
    pos0 = rig.fk_positions(frames[0][1], frames[0][0])
    if l_target is None:
        l_target = v3(pos0["LeftToeBase"].x, pos0["LeftToeBase"].y, FOOT_SOLE_Z)
    if r_target is None:
        r_target = v3(pos0["RightToeBase"].x, pos0["RightToeBase"].y, FOOT_SOLE_Z)
    if l_yaw is None:
        lf0 = frames[0][1]["LeftFoot"].col[2]
        l_yaw = math.degrees(math.atan2(lf0.x, -lf0.y))
    if r_yaw is None:
        rf0 = frames[0][1]["RightFoot"].col[2]
        r_yaw = math.degrees(math.atan2(rf0.x, -rf0.y))
    if l_knee_pole is None:
        l_bend = pos0["LeftLeg"] - (pos0["LeftUpLeg"] + pos0["LeftFoot"]) * 0.5
        l_knee_pole = safe_norm(l_bend) if l_bend.length > 0.02 else safe_norm(frames[0][1]["LeftUpLeg"].col[2])
    if r_knee_pole is None:
        r_bend = pos0["RightLeg"] - (pos0["RightUpLeg"] + pos0["RightFoot"]) * 0.5
        r_knee_pole = safe_norm(r_bend) if r_bend.length > 0.02 else safe_norm(frames[0][1]["RightUpLeg"].col[2])

    l1_l, l2_l = rig.rest_len["LeftUpLeg"], rig.rest_len["LeftLeg"]
    l1_r, l2_r = rig.rest_len["RightUpLeg"], rig.rest_len["RightLeg"]
    max_reach_l = (l1_l + l2_l) * 0.985
    max_reach_r = (l1_r + l2_r) * 0.985

    R_l_delta = Matrix.Rotation(math.radians(l_yaw), 3, "Z") @ Matrix.Rotation(math.radians(l_pitch), 3, "X")
    R_r_delta = Matrix.Rotation(math.radians(r_yaw), 3, "Z") @ Matrix.Rotation(math.radians(r_pitch), 3, "X")
    l_ank_tgt = l_target + R_l_delta @ rig.l_ball_to_ankle
    r_ank_tgt = r_target + R_r_delta @ rig.r_ball_to_ankle

    for i in range(len(frames)):
        hp, wr = frames[i]
        # Ensure hips are low enough that neither pinned leg hyperextends past max_reach
        for _ in range(3):
            drop = 0.0
            if lock_l:
                h_l = hp + wr["Hips"] @ rig.local_head_offset["LeftUpLeg"]
                d_l = (l_ank_tgt - h_l).length
                if d_l > max_reach_l:
                    drop = max(drop, (d_l - max_reach_l) * 1.15)
            if lock_r:
                h_r = hp + wr["Hips"] @ rig.local_head_offset["RightUpLeg"]
                d_r = (r_ank_tgt - h_r).length
                if d_r > max_reach_r:
                    drop = max(drop, (d_r - max_reach_r) * 1.15)
            if drop <= 1e-5:
                break
            hp = v3(hp.x, hp.y, hp.z - drop)
            frames[i] = (hp, wr)

        if lock_l:
            solve_leg_ik(
                rig, wr, hp, "L",
                l_target, l_yaw, l_pitch,
                knee_pole_hint=l_knee_pole,
                toe_flat_on_ground=toe_flat,
            )
        if lock_r:
            solve_leg_ik(
                rig, wr, hp, "R",
                r_target, r_yaw, r_pitch,
                knee_pole_hint=r_knee_pole,
                toe_flat_on_ground=toe_flat,
            )


def pin_feet_zero_slide(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    mode: str = "stationary",
    ground_speed_mps: float = 0.0,
    l_target: Optional[Vector] = None,
    r_target: Optional[Vector] = None,
    l_yaw: Optional[float] = None,
    r_yaw: Optional[float] = None,
    l_pitch: float = 0.0,
    r_pitch: float = 0.0,
    l_knee_pole: Optional[Vector] = None,
    r_knee_pole: Optional[Vector] = None,
    toe_flat: bool = True,
    loop: bool = True,
) -> None:
    """High-level zero-slide foot lock utility for stationary and locomotion clips."""
    if mode == "stationary":
        enforce_foot_lock_ik(
            rig, frames,
            l_target=l_target, r_target=r_target,
            l_yaw=l_yaw, r_yaw=r_yaw,
            l_pitch=l_pitch, r_pitch=r_pitch,
            l_knee_pole=l_knee_pole, r_knee_pole=r_knee_pole,
            toe_flat=toe_flat,
            lock_l=True, lock_r=True,
        )
        if loop:
            ensure_exact_loop_seam(rig, frames)
        return

    # For locomotion clips, verify every planted stance frame sits strictly on FOOT_SOLE_Z
    # (no unintended 1-5cm hover) via exact ankle reach check & smooth toe grounding.
    l1, l2 = rig.rest_len["LeftUpLeg"], rig.rest_len["LeftLeg"]
    max_reach = (l1 + l2) * 0.985
    for i in range(len(frames)):
        hp, wr = frames[i]
        pos = rig.fk_positions(wr, hp)
        for side, toe_n, ank_n, up_n in (
            ("L", "LeftToeBase", "LeftFoot", "LeftUpLeg"),
            ("R", "RightToeBase", "RightFoot", "RightUpLeg"),
        ):
            tz = pos[toe_n].z
            if FOOT_SOLE_Z + 0.001 < tz < FOOT_SOLE_Z + 0.014:
                # Gently snap near-contact stance foot cleanly onto exact floor plane
                h_pos = hp + wr["Hips"] @ rig.local_head_offset[up_n]
                if (pos[ank_n] - h_pos).length < max_reach:
                    tgt = v3(pos[toe_n].x, pos[toe_n].y, FOOT_SOLE_Z)
                    ft_f = wr[ank_n].col[2]
                    fyaw = math.degrees(math.atan2(ft_f.x, -ft_f.y))
                    solve_leg_ik(rig, wr, hp, side, tgt, fyaw, 0.0, toe_flat_on_ground=True)
    if loop:
        ensure_exact_loop_seam(rig, frames)


def _gait_smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-6:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def eval_zero_slide_foot(
    s: float,
    duration_sec: float,
    ground_speed_mps: float,
    travel_dir: Vector,
    base_pos_xy: Tuple[float, float],
    base_yaw: float,
    side: str,
    s_plant: float = 0.06,
    s_push: float = 0.56,
    swing_lift_z: float = 0.105,
    heel_strike_pitch: float = 14.0,
    pushoff_pitch: float = 24.0,
    swing_lat_arc: float = 0.0,
    lateral_mode: bool = False,
) -> Tuple[Vector, float, float, float, Vector]:
    """Evaluate exact constant-velocity planted stance + C1 Hermite swing arc for ONE foot.

    Guarantees:
      - During [s_plant, s_push]: z == FOOT_SOLE_Z EXACTLY, and d(pos)/dt == -travel_dir * ground_speed_mps
        with 0.00% velocity variance (ZERO foot skating, ZERO hovering!).
      - During swing: C1 velocity-matched cubic Hermite return so touchdown velocity matches ground speed!
      - Realistic heel-strike dorsiflexion -> flat midstance -> progressive ball push-off!
    """
    s = s % 1.0
    is_l = side == "L"
    sgn = 1.0 if is_l else -1.0
    td = safe_norm(travel_dir, FWD)
    back_dir = -td  # Planted foot translates backward relative to character moving along +travel_dir
    perp_dir = safe_norm(UP.cross(td), LEFT)  # Left of travel direction

    s_mid = 0.5 * (s_plant + s_push)
    d_start = ground_speed_mps * duration_sec * (s_plant - s_mid)   # Negative (ahead of base along +td)
    d_end = ground_speed_mps * duration_sec * (s_push - s_mid)      # Positive (behind base along -td)
    ds_swing = (1.0 - s_push) + s_plant

    in_stance = (s_plant <= s <= s_push)
    if in_stance:
        d = ground_speed_mps * duration_sec * (s - s_mid)
        dz = 0.0
        # Heel-off begins at ~72% of stance, rolling smoothly onto ball of foot for push-off
        u_st = (s - s_plant) / max(1e-5, s_push - s_plant)
        # Rapid smooth flat-sole settlement over first 10% of stance, then progressive push-off
        if u_st < 0.08:
            pitch = lerp(-heel_strike_pitch * 0.25, 0.0, _gait_smoothstep(0.0, 0.08, u_st))
        elif u_st > 0.66:
            pitch = lerp(0.0, pushoff_pitch, _gait_smoothstep(0.66, 1.0, u_st))
        else:
            pitch = 0.0
        perp_off = 0.0
        roll = sgn * lerp(0.6, -1.2, u_st)
    else:
        # Swing phase tau in [0, 1]
        s_rel = (s - s_push) % 1.0
        tau = clamp(s_rel / max(1e-5, ds_swing), 0.0, 1.0)
        # Exact C1 cubic Hermite along back_dir matching constant stance velocity at tau=0 and tau=1!
        v_end = ground_speed_mps * duration_sec * ds_swing
        t2 = tau * tau
        t3 = t2 * tau
        h00 = 2.0 * t3 - 3.0 * t2 + 1.0
        h10 = t3 - 2.0 * t2 + tau
        h01 = -2.0 * t3 + 3.0 * t2
        h11 = t3 - t2
        d = h00 * d_end + h10 * v_end + h01 * d_start + h11 * v_end

        # Crisp parabolic toe-clearance arc: rapid clean lift-off & clean authoritative plant!
        tau_z = pow(tau, 0.88)
        dz = math.sin(math.pi * tau_z) ** 1.12 * swing_lift_z

        # Natural swing foot pitch: toe-off -> neutral midswing -> heel-strike dorsiflexion -> rapid sole accept
        if tau < 0.20:
            pitch = lerp(pushoff_pitch, pushoff_pitch * 0.85, _gait_smoothstep(0.0, 0.20, tau))
        elif tau < 0.68:
            pitch = lerp(pushoff_pitch * 0.85, -heel_strike_pitch, _gait_smoothstep(0.20, 0.68, tau))
        elif tau < 0.88:
            pitch = -heel_strike_pitch
        else:
            pitch = lerp(-heel_strike_pitch, -heel_strike_pitch * 0.25, _gait_smoothstep(0.88, 1.0, tau))

        # Slight heel clearance lift when dorsiflexed right before touchdown so heel kisses Z=0 without penetrating!
        if pitch < -1.0 and not lateral_mode:
            heel_comp = math.sin(math.radians(-pitch)) * 0.115
            dz = max(dz, heel_comp * (1.0 - _gait_smoothstep(0.92, 1.0, tau)))

        # Subtle outward/forward swing track clearance
        perp_off = math.sin(math.pi * tau) * swing_lat_arc
        roll = sgn * (1.2 * math.sin(math.pi * tau))

    pos_2d = v3(base_pos_xy[0], base_pos_xy[1], 0.0) + back_dir * d + perp_dir * perp_off
    ball_pos = v3(pos_2d.x, pos_2d.y, FOOT_SOLE_Z + dz)

    yaw = base_yaw + sgn * 1.4 * math.sin(2.0 * math.pi * s)
    yaw_r = math.radians(yaw)
    pole_x = sgn * 0.20 - math.sin(yaw_r) * 0.30
    pole_y = -math.cos(yaw_r)
    knee_pole = safe_norm(v3(pole_x, pole_y, 0.12))
    return ball_pos, yaw, pitch, roll, knee_pole


def _refine_gait_toe_flat(
    rig: RigInfo,
    wr: Dict[str, Matrix],
    side: str,
    s: float,
    s_plant: float,
    s_push: float,
    ball_pos: Vector,
    foot_yaw: float,
    foot_pitch: float,
    foot_roll: float,
) -> None:
    """Keep ToeBase strictly flat on floor during stance push-off and blend smoothly into swing."""
    toe_name = "LeftToeBase" if side == "L" else "RightToeBase"
    end_name = "LeftToe_End" if side == "L" else "RightToe_End"
    in_stance = (s_plant <= s <= s_push)
    if in_stance:
        flat_w = 1.0 if foot_pitch >= 0.0 else 0.0
    else:
        s_rel = (s - s_push) % 1.0
        flat_w = (1.0 - _gait_smoothstep(0.0, 0.08, s_rel)) if foot_pitch > 0.0 else 0.0
    eff_pitch = lerp(foot_pitch, 0.0, flat_w)
    eff_roll = lerp(foot_roll, foot_roll * 0.4, flat_w)
    R_toe = (
        Matrix.Rotation(math.radians(foot_yaw), 3, "Z")
        @ Matrix.Rotation(math.radians(-eff_roll), 3, "Y")
        @ Matrix.Rotation(math.radians(eff_pitch), 3, "X")
    )
    wr[toe_name] = R_toe @ rig.rest_R[toe_name]
    wr[end_name] = wr[toe_name] @ rig.local_rest_R[end_name]


def build_tactical_gait_clip(
    rig: RigInfo,
    total_frames: int,
    ground_speed_mps: float,
    travel_dir: Vector,
    s_plant: float,
    s_push: float,
    swing_lift_z: float,
    heel_strike_pitch: float,
    pushoff_pitch: float,
    l_base_xy: Tuple[float, float],
    r_base_xy: Tuple[float, float],
    l_base_yaw: float,
    r_base_yaw: float,
    hips_z_base: float,
    hips_bob_amp: float,
    hips_sway_amp: float,
    hips_y_bias: float,
    hips_pitch_base: float,
    hips_yaw_base: float,
    hips_yaw_amp: float,
    hips_roll_amp: float,
    spine_pitch_base: float,
    spine_yaw_base: float,
    spine_counter_yaw: float,
    spine_counter_roll: float,
    head_rot_base: Tuple[float, float, float],
    rifle_fn,
    swing_lat_arc_l: float = -0.012,
    swing_lat_arc_r: float = 0.012,
    lateral_mode: bool = False,
    l_phase_offset: float = 0.0,
    r_phase_offset: float = 0.5,
    hips_bob_phase: float = -0.35,
    enable_robe: bool = False,
) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], float, List[float]]:
    """Build a studio-grade, zero-slide, zero-hover 60 FPS tactical locomotion cycle."""
    dur = total_frames / float(FPS)
    two_pi = 2.0 * math.pi
    l1_leg, l2_leg = rig.rest_len["LeftUpLeg"], rig.rest_len["LeftLeg"]
    max_leg_reach = (l1_leg + l2_leg) * 0.978

    def _eval_spec(u: float):
        s_l = (u - l_phase_offset) % 1.0
        s_r = (u - r_phase_offset) % 1.0
        l_ball, l_yaw, l_pitch, l_roll, l_kp = eval_zero_slide_foot(
            s_l, dur, ground_speed_mps, travel_dir, l_base_xy, l_base_yaw, "L",
            s_plant=s_plant, s_push=s_push, swing_lift_z=swing_lift_z,
            heel_strike_pitch=heel_strike_pitch, pushoff_pitch=pushoff_pitch,
            swing_lat_arc=swing_lat_arc_l, lateral_mode=lateral_mode,
        )
        r_ball, r_yaw, r_pitch, r_roll, r_kp = eval_zero_slide_foot(
            s_r, dur, ground_speed_mps, travel_dir, r_base_xy, r_base_yaw, "R",
            s_plant=s_plant, s_push=s_push, swing_lift_z=swing_lift_z,
            heel_strike_pitch=heel_strike_pitch, pushoff_pitch=pushoff_pitch,
            swing_lat_arc=swing_lat_arc_r, lateral_mode=lateral_mode,
        )

        # Phase aligned with Left foot contact (s_l = 0 -> phi = 0; L midstance -> phi ~ pi/2)
        phi = two_pi * s_l
        phi2 = 2.0 * phi

        # Natural inverted-pendulum pelvis vault:
        # Lowest shortly after heel-strike (loading response), highest at midstance!
        hips_z = hips_z_base - hips_bob_amp * math.cos(phi2 + hips_bob_phase)
        hips_x = hips_sway_amp * math.sin(phi - 0.15)
        hips_y = hips_y_bias - 0.010 * math.sin(phi2 - 0.40)

        hips_pitch = hips_pitch_base + 1.2 * math.cos(phi2 + hips_bob_phase)
        dyn_yaw = -hips_yaw_amp * math.cos(phi + 0.15)
        hips_yaw = hips_yaw_base + dyn_yaw
        hips_roll = -hips_roll_amp * math.sin(phi - 0.12)

        # Spine counter-rotates with realistic ~15% phase lag to keep chest & rifle stable!
        dyn_yaw_lag = -hips_yaw_amp * math.cos(phi - 0.18)
        hips_roll_lag = -hips_roll_amp * math.sin(phi - 0.35)
        spine_pitch = spine_pitch_base + 1.1 * math.cos(phi2 + hips_bob_phase - 0.35)
        spine_yaw = spine_yaw_base - spine_counter_yaw * dyn_yaw_lag
        spine_roll = -spine_counter_roll * hips_roll_lag

        # Head VOR horizon stabilization (dead-straight forward with subtle organic absorption)
        hp0, hy0, hr0 = head_rot_base
        head_rot = (
            hp0 + 0.55 * math.cos(phi2 + hips_bob_phase - 0.65),
            hy0 + 0.65 * math.cos(phi - 0.25),
            hr0 - 0.35 * math.sin(phi - 0.25),
        )

        # Reach-safety pelvis drop: NEVER let planted leg hyperextend off the floor!
        hips_pos = v3(hips_x, hips_y, hips_z)
        R_h = char_rot_matrix(hips_pitch, hips_yaw, hips_roll) @ rig.rest_R["Hips"]
        for side_tag, ball, fyaw, fpitch, b2a, up_n in (
            ("L", l_ball, l_yaw, l_pitch, rig.l_ball_to_ankle, "LeftUpLeg"),
            ("R", r_ball, r_yaw, r_pitch, rig.r_ball_to_ankle, "RightUpLeg"),
        ):
            if ball.z <= FOOT_SOLE_Z + 0.006:
                R_fd = Matrix.Rotation(math.radians(fyaw), 3, "Z") @ Matrix.Rotation(math.radians(fpitch), 3, "X")
                ank_t = ball + R_fd @ b2a
                hip_h = hips_pos + R_h @ rig.local_head_offset[up_n]
                dist_a = (ank_t - hip_h).length
                if dist_a > max_leg_reach:
                    # Drop pelvis cleanly so stance ankle sits dead-on target
                    hips_pos = v3(hips_pos.x, hips_pos.y, hips_pos.z - (dist_a - max_leg_reach) * 1.18)

        # Upper-body DC-15S carriage evaluated at current stride phase
        r_cfg = rifle_fn(u, phi, hips_pos)
        spec = make_pose(
            hips_pos=hips_pos,
            hips_rot=(hips_pitch, hips_yaw, hips_roll),
            spine_rot=(spine_pitch, spine_yaw, spine_roll),
            head_rot=head_rot,
            head_world_lock=True,
            l_foot=l_ball, l_foot_yaw=l_yaw, l_foot_pitch=l_pitch, l_foot_roll=l_roll, l_knee_pole=l_kp,
            r_foot=r_ball, r_foot_yaw=r_yaw, r_foot_pitch=r_pitch, r_foot_roll=r_roll, r_knee_pole=r_kp,
            toe_flat=True,
            arm_mode="rifle_2h",
            rifle_pos=r_cfg.get("rifle_pos", v3(-0.175, -0.255, 1.32)),
            rifle_dir=safe_norm(r_cfg.get("rifle_dir", FWD)),
            rifle_up=safe_norm(r_cfg.get("rifle_up", UP)),
            rifle_fore_dist=r_cfg.get("rifle_fore_dist", 0.296),
            r_elbow_pole=safe_norm(r_cfg.get("r_elbow_pole", v3(-0.84, 0.26, -0.47))),
            l_elbow_pole=safe_norm(r_cfg.get("l_elbow_pole", v3(0.76, 0.20, -0.62))),
            shrug=r_cfg.get("shrug", 0.18),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        # v2.2.0: upper-body passthrough (e.g. saber_2h guard for the Jedi back-pedal)
        if r_cfg.get("arm_mode", "rifle_2h") != "rifle_2h":
            for k_cfg, v_cfg in r_cfg.items():
                spec[k_cfg] = v_cfg
        return spec, (s_l, l_ball, l_yaw, l_pitch, l_roll), (s_r, r_ball, r_yaw, r_pitch, r_roll)

    frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    spec_warm, _, _ = _eval_spec((total_frames - 1) / float(total_frames))
    _, prev_wr = solve_pose_spec(rig, spec_warm)

    for fr in range(total_frames):
        u = fr / float(total_frames)
        spec, l_info, r_info = _eval_spec(u)
        hp, wr = solve_pose_spec(rig, spec, prev_wr=prev_wr)
        _refine_gait_toe_flat(rig, wr, "L", l_info[0], s_plant, s_push, *l_info[1:])
        _refine_gait_toe_flat(rig, wr, "R", r_info[0], s_plant, s_push, *r_info[1:])
        prev_wr = wr
        frames.append((hp, wr))

    frames.append((frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()}))
    simulate_robe_bones(rig, frames, loop=True, enable_robe=enable_robe)
    # Exact footstep timestamps right at s_plant for L and R
    fs_l = round(((l_phase_offset + s_plant) % 1.0) * dur, 3)
    fs_r = round(((r_phase_offset + s_plant) % 1.0) * dur, 3)
    footsteps = sorted([fs_l, fs_r])
    ensure_exact_loop_seam(rig, frames)
    return frames, FOOT_SOLE_Z, footsteps



def make_trooper_aim_micro(sp: dict, fr: int, tot: int) -> dict:
    ph = 2.0 * math.pi * (fr / max(1, tot))
    s = dict(sp)
    s.pop("_override_r_R", None)
    s.pop("_override_l_R", None)
    s["hips_pos"] = sp["hips_pos"] + v3(0.0, 0.0, 0.006 * math.sin(ph))
    s["rifle_pos"] = sp["rifle_pos"] + v3(0.0, 0.0, 0.007 * math.sin(ph))
    return s

def build_jedi_deflect_clip(rig: RigInfo, ready: dict, h_pos: Vector, b_dir: Vector, palm: Vector, hip_yaw: float, sp_yaw: float, recoil_dy: float = 0.06) -> Tuple[List[Tuple[Vector, Dict[str, Matrix]]], dict]:
    b_unit = safe_norm(b_dir)
    roll_kick = -3.5 if hip_yaw < 0 else 3.5
    r_ep = v3(-0.35, -0.35, -0.86) if h_pos.x > 0.05 else v3(-0.75, 0.55, -0.35)
    l_ep = v3(0.35, -0.35, -0.86) if h_pos.x < -0.15 else v3(0.75, 0.55, -0.35)
    p_intercept = make_pose(
        hips_pos=v3(0.0, -0.02, 0.89),
        hips_rot=(9.0, hip_yaw, 0.0),
        spine_rot=(11.0, sp_yaw, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.27, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.22, FOOT_SOLE_Z), r_foot_yaw=-26.0, r_foot_pitch=10.0,
        arm_mode="saber_2h",
        hilt_pos=h_pos,
        blade_dir=b_unit,
        hilt_palm_hint=safe_norm(palm),
        r_elbow_pole=r_ep,
        l_elbow_pole=l_ep,
        shrug=0.32,
    )
    p_recoil = make_pose(**{
        **p_intercept,
        "hips_pos": v3(0.0, 0.04, 0.85),
        "hips_rot": (6.0, hip_yaw * 1.15, roll_kick * 0.6),
        "spine_rot": (4.0, sp_yaw * 1.28, roll_kick),
        "r_foot_pitch": 4.0,
        "l_foot_pitch": 6.0,
        "hilt_pos": h_pos + v3(0.0, recoil_dy, 0.035),
        "blade_dir": safe_norm(b_unit + v3(0.0, 0.14, 0.06)),
    })
    p_counter = make_pose(**{
        **p_intercept,
        "hips_pos": v3(0.0, 0.01, 0.90),
        "hips_rot": (7.0, hip_yaw * 0.72, 0.0),
        "spine_rot": (9.0, sp_yaw * 0.68, 0.0),
        "r_foot_pitch": 0.0,
        "hilt_pos": h_pos * 0.72 + ready["hilt_pos"] * 0.28,
        "blade_dir": safe_norm(b_unit.lerp(ready["blade_dir"], 0.28)),
    })
    fr, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, p_intercept, "smooth", 0.06),
            (11, p_recoil, "smooth", 0.0),
            (20, p_counter, "smooth", 0.0),
            (34, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    return fr, {"loop": False, "hit_window": None, "apex_sec": 0.10, "footsteps": [0.17]}

def jedi_force_push_coil_pose() -> dict:
    return make_pose(
        hips_pos=v3(0.02, 0.04, 0.88),
        hips_rot=(10.0, 22.0, 2.0),
        spine_rot=(8.0, 20.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.24, -0.28, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-30.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.42, 0.06, 0.96),
        blade_dir=safe_norm(v3(-0.52, 0.72, -0.46)),
        hilt_palm_hint=v3(0.70, 0.30, -0.65),
        r_elbow_pole=v3(-0.75, 0.60, 0.15),
        # Left palm drawn back beside left ribs/chest facing forward (-Y), fingers pointing UP (+Z)!
        # For LeftHand: -X = thumb -> RIGHT (-X), +X -> LEFT (+X), +Z = palm -> FWD (-Y)!
        l_hand_pos=v3(0.28, -0.18, 1.32),
        l_hand_grip=RIGHT.copy(),  # -X of LeftHand = thumb = RIGHT!
        l_hand_palm=FWD.copy(),    # +Z of LeftHand = palm = FORWARD (-Y)!
        l_elbow_pole=v3(0.65, 0.70, -0.25),
        l_fingers="force_claw",
        shrug=0.30,
    )


def make_cover_low_pose(facing: str, step_phase: Optional[float] = None) -> dict:
    # facing="L": turned +72 deg left along cover wall, back braced low (<1.15m), DC-15S tight to chest!
    # facing="R": mirrored -72 deg right!
    s = 1.0 if facing == "L" else -1.0
    shuf_x = 0.0
    l_off = v3(0.0, 0.0, 0.0)
    r_off = v3(0.0, 0.0, 0.0)
    hz = 0.54
    if step_phase is not None:
        shuf_x = 0.04 * math.sin(step_phase)
        hz = 0.56 + 0.025 * abs(math.sin(step_phase))
        # Side shuffle along X axis (cover line)
        l_off = v3(0.16 * math.cos(step_phase), 0.0, max(0.0, math.sin(step_phase)) * 0.09)
        r_off = v3(-0.16 * math.cos(step_phase), 0.0, max(0.0, -math.sin(step_phase)) * 0.09)

    if facing == "L":
        l_ft = v3(0.28, -0.14, FOOT_SOLE_Z) + l_off
        r_ft = v3(-0.22, 0.14, FOOT_SOLE_Z) + r_off
        rifle_p = v3(-0.04 + shuf_x, -0.22, hz + 0.36)
        rifle_d = safe_norm(v3(0.76, -0.45, 0.46))
    else:
        l_ft = v3(0.22, 0.14, FOOT_SOLE_Z) + l_off
        r_ft = v3(-0.28, -0.14, FOOT_SOLE_Z) + r_off
        rifle_p = v3(-0.18 + shuf_x, -0.18, hz + 0.38)
        rifle_d = safe_norm(v3(-0.74, -0.48, 0.46))

    return make_pose(
        hips_pos=v3(shuf_x, 0.10, hz),
        hips_rot=(24.0, 68.0 * s, -6.0 * s),
        spine_rot=(26.0, 8.0 * s, -4.0 * s),
        head_rot=(12.0, 74.0 * s, 0.0),
        l_foot=l_ft, l_foot_yaw=58.0 * s, l_foot_pitch=16.0 if facing == "R" else 0.0,
        r_foot=r_ft, r_foot_yaw=72.0 * s, r_foot_pitch=16.0 if facing == "L" else 0.0,
        arm_mode="rifle_2h",
        rifle_pos=rifle_p,
        rifle_dir=rifle_d,
        rifle_up=UP.copy(),
        r_elbow_pole=v3(-0.55, 0.72, -0.42),
        l_elbow_pole=v3(0.55, 0.72, -0.42),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )

def make_roll_tuck(
    hips_z: float,
    pitch_deg: float,
    side_deg: float,
    pivot_z: float = 0.48,
    hips_rot: Tuple[float, float, float] = (24.0, 0.0, 0.0),
    spine_rot: Tuple[float, float, float] = (38.0, 0.0, 0.0),
    head_rot: Tuple[float, float, float] = (32.0, 0.0, 0.0),
    l_foot_pos: Optional[Vector] = None,
    r_foot_pos: Optional[Vector] = None,
) -> dict:
    return make_pose(
        hips_pos=v3(0.0, 0.0, hips_z),
        hips_rot=hips_rot,
        body_roll_pitch=pitch_deg,
        body_roll_side=side_deg,
        body_roll_pivot=v3(0.0, 0.0, pivot_z),
        spine_rot=spine_rot,
        head_rot=head_rot,
        head_world_lock=False,
        # Tightly tucked compact legs clearing floor cleanly throughout roll
        l_foot=l_foot_pos if l_foot_pos is not None else v3(0.16, 0.02, FOOT_SOLE_Z + 0.14),
        l_foot_yaw=8.0, l_foot_pitch=38.0, toe_flat=False,
        r_foot=r_foot_pos if r_foot_pos is not None else v3(-0.16, 0.06, FOOT_SOLE_Z + 0.14),
        r_foot_yaw=-8.0, r_foot_pitch=38.0,
        l_knee_pole=v3(0.25, -0.95, 0.25), r_knee_pole=v3(-0.25, -0.95, 0.25),
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.10, -0.22, hips_z + 0.14),
        rifle_dir=safe_norm(v3(0.75, -0.58, 0.30)),
        r_elbow_pole=v3(-0.65, 0.45, -0.60),
        l_elbow_pole=v3(0.55, 0.45, -0.70),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )

def make_roll_pushoff(body_roll_pitch: float = 0.0, body_roll_side: float = 0.0, side_bias: float = 0.0) -> dict:
    return make_pose(
        hips_pos=v3(side_bias * 0.06, -0.06, 0.66),
        hips_rot=(22.0, -16.0, side_bias * 8.0),
        body_roll_pitch=body_roll_pitch,
        body_roll_side=body_roll_side,
        spine_rot=(20.0, -6.0, side_bias * 4.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.28, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.22, FOOT_SOLE_Z), r_foot_yaw=-22.0, r_foot_pitch=26.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.18, -0.28, 0.94),
        rifle_dir=safe_norm(v3(0.26, -0.88, -0.38)),
        r_elbow_pole=v3(-0.72, 0.50, -0.48),
        l_elbow_pole=v3(0.50, 0.40, -0.76),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )



# ---------------------------------------------------------------------------
# v2.2.0 Phase 1A: Footstep Detector, Phase Sync, Additive Deltas & Combo Continuity
# ---------------------------------------------------------------------------
def foot_sole_tracks(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]]
) -> Tuple[List[float], List[float]]:
    """Per-frame lowest sole height (toe ball or heel) for Left & Right boots."""
    l_z: List[float] = []
    r_z: List[float] = []
    for hp, wr in frames:
        pos = rig.fk_positions(wr, hp)
        l_z.append(min(pos["LeftToeBase"].z, pos["LeftFoot"].z - 0.085))
        r_z.append(min(pos["RightToeBase"].z, pos["RightFoot"].z - 0.085))
    return l_z, r_z


def _foot_onsets(zs: List[float], loop: bool) -> List[int]:
    """Contact onsets of ONE foot with hysteresis + swing-peak gating (kills 20 ms double hits)."""
    m = len(zs)
    if m < 3:
        return []
    zmin, zmax = min(zs), max(zs)
    rng = zmax - zmin
    if rng < 0.045:
        return []  # Planted / shuffling foot: never emits a step
    thresh = zmin + clamp(0.20 * rng, 0.018, 0.034)
    release = thresh + clamp(0.20 * rng, 0.016, 0.032)
    peak_gate = zmin + 0.55 * rng  # A genuine step needs a real swing lift before it lands

    onsets: List[int] = []
    if loop:
        start = max(range(m), key=lambda k: zs[k])  # begin mid-swing so first onset is a true heel strike
        in_contact = False
        peak = zs[start]
        for k in range(1, m + 1):
            i = (start + k) % m
            z = zs[i]
            if in_contact:
                if z > release:
                    in_contact = False
                    peak = z
            else:
                peak = max(peak, z)
                if z <= thresh:
                    in_contact = True
                    if peak >= peak_gate and i not in onsets:
                        onsets.append(i)
        return sorted(onsets)

    in_contact = zs[0] <= release
    peak = zs[0]
    for i in range(1, m):
        z = zs[i]
        if in_contact:
            if z > release:
                in_contact = False
                peak = z
        else:
            peak = max(peak, z)
            if z <= thresh:
                in_contact = True
                if peak >= peak_gate:
                    onsets.append(i)
    return onsets


def detect_footsteps_from_tracks(
    l_zs: List[float],
    r_zs: List[float],
    loop: bool = False,
    min_spacing: float = AGILE_MIN_STEP_SPACING,
) -> Tuple[List[float], List[str]]:
    """Return (sorted footstep times, matching 'L'/'R' sides) with strict L/R alternation.

    Rules:
      - A foot must swing above 55% of its lift range before a new contact counts.
      - Consecutive events MUST alternate feet (duplicate same-foot triggers are dropped).
      - Events closer than `min_spacing` seconds to the previous kept event are dropped
        (wrap-around is checked for loops as well).
    """
    n = len(l_zs)
    if n < 3:
        return [], []
    m = n - 1 if loop else n
    events: List[Tuple[int, str]] = []
    for side, zs in (("L", l_zs[:m]), ("R", r_zs[:m])):
        for i in _foot_onsets(zs, loop):
            events.append((i, side))
    events.sort(key=lambda e: (e[0], 0 if e[1] == "L" else 1))

    kept: List[Tuple[float, str]] = []
    for i, side in events:
        t = i / float(FPS)
        if kept:
            if side == kept[-1][1]:
                continue
            if t - kept[-1][0] < min_spacing - 1e-6:
                continue
        kept.append((t, side))

    if loop and len(kept) >= 2:
        dur = m / float(FPS)
        while len(kept) >= 2 and (
            kept[0][1] == kept[-1][1] or (kept[0][0] + dur - kept[-1][0]) < min_spacing - 1e-6
        ):
            kept.pop()

    return [round(t, 3) for t, _ in kept], [s for _, s in kept]


def detect_footsteps(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    loop: bool = False,
    min_spacing: float = AGILE_MIN_STEP_SPACING,
) -> Tuple[List[float], List[str]]:
    l_z, r_z = foot_sole_tracks(rig, frames)
    return detect_footsteps_from_tracks(l_z, r_z, loop=loop, min_spacing=min_spacing)


def rotate_loop_frames(
    rig: RigInfo, frames: List[Tuple[Vector, Dict[str, Matrix]]], shift: int
) -> None:
    """Cyclically rotate a seamless loop (frame N == frame 0) so old frame `shift` becomes frame 0."""
    m = len(frames) - 1
    if m < 2:
        return
    k = shift % m
    if k == 0:
        return
    uniq = frames[:m]
    rot = uniq[k:] + uniq[:k]
    frames[:] = [(hp.copy(), {b: R.copy() for b, R in wr.items()}) for hp, wr in rot]
    frames.append((frames[0][0].copy(), {b: R.copy() for b, R in frames[0][1].items()}))
    ensure_exact_loop_seam(rig, frames)


def phase_align_loop_to_left_contact(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    min_spacing: float = LOCO_MIN_STEP_SPACING,
) -> int:
    """Shift a locomotion loop so the Left-foot heel contact sits exactly at normalized phase 0.0.

    Keeps walk <-> run <-> sprint (and strafe / back-pedal) blends phase-coherent so
    BlendSpace cross-fades never cancel opposing strides. Returns the applied frame shift.
    """
    times, sides = detect_footsteps(rig, frames, loop=True, min_spacing=min_spacing)
    if "L" not in sides:
        return 0
    t_l = times[sides.index("L")]
    k = int(round(t_l * FPS))
    rotate_loop_frames(rig, frames, k)
    return k


def reverse_loop_frames(frames: List[Tuple[Vector, Dict[str, Matrix]]]) -> None:
    """Time-reverse a seamless loop in place (forward walk -> toe-first backward retreat)."""
    if len(frames) < 3:
        return
    frames.reverse()


def make_additive_delta_frames(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    ref_hips: Vector,
    ref_world_R: Dict[str, Matrix],
    bone_mask: Optional[set] = None,
    keep_hips_translation: bool = False,
) -> List[Tuple[Vector, Dict[str, Matrix]]]:
    """Convert full-body frames into additive delta frames: q_delta = q_ref^-1 * q_frame (pose-basis).

    The returned frames are expressed so that `RigInfo.world_to_pose_basis` reproduces the exact
    delta quaternions (identity at the reference pose) and a zero Hips location delta. Exported
    into the GLB this is precisely what Godot's AnimationNodeAdd2 expects (rest^-1 * track = delta).
    Bones outside `bone_mask` are forced to identity (no contribution) so legs/feet never drift.
    """
    ref_loc, ref_q = rig.world_to_pose_basis(ref_world_R, ref_hips)
    id_q = Quaternion((1.0, 0.0, 0.0, 0.0))
    out: List[Tuple[Vector, Dict[str, Matrix]]] = []
    for hp, wr in frames:
        loc, qs = rig.world_to_pose_basis(wr, hp)
        dq: Dict[str, Quaternion] = {}
        for bn in rig.bones_order:
            if bone_mask is not None and bn not in bone_mask:
                dq[bn] = id_q.copy()
                continue
            qr = ref_q[bn]
            qc = qs[bn]
            if qr.dot(qc) < 0.0:
                qc = -qc
            d = (qr.inverted() @ qc).normalized()
            if d.w < 0.0:
                d = -d
            # Snap numerically-identity deltas to exact identity so static bones are skipped at export
            if abs(1.0 - d.w) < 2.0e-6:
                d = id_q.copy()
            dq[bn] = d
        dloc = (loc - ref_loc) if keep_hips_translation else Vector((0.0, 0.0, 0.0))
        hp_d, wr_d = rig.pose_basis_to_world(dloc, dq)
        out.append((hp_d, wr_d))
    return out


def blend_clip_tail_to_frame(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    target: Tuple[Vector, Dict[str, Matrix]],
    start_idx: int,
) -> None:
    """Geodesically ease the clip tail [start_idx..end] into `target` (exact match on the last frame).

    Used for combo continuity: Light1 follow-through -> Light2 wind-up -> Light3 wind-up.
    """
    n = len(frames)
    start_idx = max(1, min(n - 2, start_idx))
    t_hp, t_wr = target
    span = max(1, (n - 1) - start_idx)
    for i in range(start_idx, n):
        u = (i - start_idx) / float(span)
        w = u * u * u * (u * (u * 6.0 - 15.0) + 10.0)  # smootherstep: C2 into the target pose
        hp, wr = frames[i]
        hp_n = vlerp(hp, t_hp, w)
        wr_n = {bn: slerp_mat3(wr[bn], t_wr[bn], w) for bn in rig.bones_order}
        frames[i] = (hp_n, wr_n)
    frames[-1] = (t_hp.copy(), {b: R.copy() for b, R in t_wr.items()})


def blend_clip_head_from_frame(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    source: Tuple[Vector, Dict[str, Matrix]],
    end_idx: int,
) -> None:
    """Ease the clip head [0..end_idx] out of `source` (exact match on frame 0)."""
    n = len(frames)
    end_idx = max(1, min(n - 2, end_idx))
    s_hp, s_wr = source
    for i in range(0, end_idx + 1):
        u = i / float(end_idx)
        w = 1.0 - (u * u * u * (u * (u * 6.0 - 15.0) + 10.0))
        hp, wr = frames[i]
        frames[i] = (vlerp(hp, s_hp, w), {bn: slerp_mat3(wr[bn], s_wr[bn], w) for bn in rig.bones_order})
    frames[0] = (s_hp.copy(), {b: R.copy() for b, R in s_wr.items()})


def scale_locomotion_stride(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    scale: float,
    loop: bool = True,
    axis: str = "Y",
) -> None:
    """Lengthen/shorten the stride of an in-place locomotion cycle via singularity-free 2-bone leg IK.

    Each boot's horizontal offset from the pelvis along `axis` ('Y' fore-aft or 'X' lateral) is
    scaled while its EXACT world foot/toe orientation matrix, height profile, and knee bend plane
    are preserved (ZERO Euler decomposition -> zero 180-deg gimbal flips during sprint kick-back!).
    """
    n = len(frames)
    m = (n - 1) if (loop and n > 2) else n
    l1, l2 = rig.rest_len["LeftUpLeg"], rig.rest_len["LeftLeg"]
    max_reach = (l1 + l2) * 0.982
    for i in range(m):
        hp, wr = frames[i]
        pos = rig.fk_positions(wr, hp)
        targets = []
        drop = 0.0
        for side, toe_n, ank_n, knee_n, up_n, b2a in (
            ("L", "LeftToeBase", "LeftFoot", "LeftLeg", "LeftUpLeg", rig.l_ball_to_ankle),
            ("R", "RightToeBase", "RightFoot", "RightLeg", "RightUpLeg", rig.r_ball_to_ankle),
        ):
            toe = pos[toe_n]
            if axis == "XY":
                tgt = v3(hp.x + (toe.x - hp.x) * scale, hp.y + (toe.y - hp.y) * scale, toe.z)
            elif axis == "X":
                tgt = v3(hp.x + (toe.x - hp.x) * scale, toe.y, toe.z)
            else:
                tgt = v3(toe.x, hp.y + (toe.y - hp.y) * scale, toe.z)
            # Preserve exact world ankle rotation matrix (no Euler gimbal lock!)
            R_rel = wr[ank_n] @ rig.rest_R[ank_n].transposed()
            leg_mid = (pos[up_n] + pos[ank_n]) * 0.5
            kp = safe_norm(pos[knee_n] - leg_mid, v3(0.12 if side == "L" else -0.12, -1.0, 0.10))
            ank_t = tgt + R_rel @ b2a
            hip_h = hp + wr["Hips"] @ rig.local_head_offset[up_n]
            d_req = (ank_t - hip_h).length
            if d_req > max_reach:
                drop = max(drop, (d_req - max_reach) * 1.12)
            targets.append((side, up_n, knee_n, ank_n, ank_t, kp))
        if drop > 1e-5:
            hp = v3(hp.x, hp.y, hp.z - drop)
        for side, up_n, knee_n, ank_n, ank_t, kp in targets:
            hip_h = hp + wr["Hips"] @ rig.local_head_offset[up_n]
            knee_pos, ankle_pos = solve_2bone_ik(hip_h, ank_t, l1, l2, kp)
            u_dir = safe_norm(knee_pos - hip_h)
            l_dir = safe_norm(ankle_pos - knee_pos)
            leg_line = safe_norm(ankle_pos - hip_h, u_dir)
            knee_out = (knee_pos - hip_h) - leg_line * (knee_pos - hip_h).dot(leg_line)
            if knee_out.length < 1e-4:
                knee_out = kp
            knee_out = safe_norm(knee_out, kp)
            wr[up_n] = basis_from_y_and_z(u_dir, knee_out)
            wr[knee_n] = basis_from_y_and_z(l_dir, knee_out)
            # Keep wr[ank_n], wr[toe_n], wr[end_n] verbatim (zero orientation pop!)
        frames[i] = (hp, wr)
    if loop and n > 2:
        frames[-1] = (frames[0][0].copy(), {k: v.copy() for k, v in frames[0][1].items()})


def calibrate_stride_to_speed(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
    target_mps: float,
    loop: bool = True,
    iterations: int = 3,
    min_scale: float = 0.35,
    max_scale: float = 1.60,
    axis: str = "Y",
) -> float:
    """Iteratively scale the stride of an in-place cycle until planted-foot speed ~= target_mps."""
    total = 1.0
    for _ in range(max(1, iterations)):
        cur = measure_ground_speed_mps(rig, frames)
        if cur <= 0.05:
            break
        s = clamp(target_mps / cur, min_scale / total, max_scale / total)
        if abs(s - 1.0) < 0.01:
            break
        scale_locomotion_stride(rig, frames, s, loop=loop, axis=axis)
        total *= s
    return total
