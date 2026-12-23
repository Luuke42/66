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
        # Default anatomical knee points forward along foot heading, slightly outward
        out_x = 0.22 if side == "L" else -0.22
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
        # Rifle controls (DC-15S)
        "rifle_pos": v3(-0.15, -0.24, 1.32),
        "rifle_dir": safe_norm(v3(0.0, -1.0, 0.0)),
        "rifle_up": UP.copy(),
        "rifle_fore_dist": 0.27,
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
        # Keep LeftHand locked cleanly onto blade_dir lower hilt while SLERP-ing wrist roll smoothly!
        bd_mid = slerp_dir(a["blade_dir"], b["blade_dir"], t_arms)
        hp_mid = vlerp(a["hilt_pos"], b["hilt_pos"], t_arms)
        sep_mid = lerp(a["hilt_grip_sep"], b["hilt_grip_sep"], t_arms)
        out["_override_r_pos"] = hp_mid
        out["_override_l_pos"] = hp_mid - bd_mid * sep_mid
        # Align SLERP'd hand Z (palm) cleanly perpendicular to bd_mid so blade follows exact arc with zero flip!
        R_rh_sl = slerp_mat3(ra_R, rb_R, t_arms)
        R_lh_sl = slerp_mat3(la_R, lb_R, t_arms)
        out["_override_r_R"] = build_hand_world_R("R", bd_mid, R_rh_sl.col[2])
        out["_override_l_R"] = build_hand_world_R("L", bd_mid, R_lh_sl.col[2])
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

    # Detect footsteps (local minima of foot height dropping into contact band)
    footsteps: List[float] = []
    if mode in ("min_floor", "cycle_shift"):
        for zs in (l_zs, r_zs):
            if max(zs) - min(zs) < 0.045:
                continue
            thresh = min(zs) + 0.032
            in_contact = zs[0] <= thresh
            for i in range(1, len(zs) - 1):
                if not in_contact and zs[i] <= thresh:
                    footsteps.append(round(i / FPS, 3))
                    in_contact = True
                elif in_contact and zs[i] > thresh + 0.025:
                    in_contact = False
        footsteps.sort()
        # Deduplicate near-simultaneous footsteps
        dedup: List[float] = []
        for ts in footsteps:
            if not dedup or ts - dedup[-1] > 0.08:
                dedup.append(ts)
        footsteps = dedup

    return min_all_z, footsteps


def measure_ground_speed_mps(
    rig: RigInfo,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> float:
    """Measure locomotion clip horizontal ground speed (m/s) directly from planted-foot displacement."""
    if len(frames) < 3:
        return 0.0
    l_pts: List[Vector] = []
    r_pts: List[Vector] = []
    for hp, wr in frames:
        pos = rig.fk_positions(wr, hp)
        l_pts.append(pos["LeftToeBase"].copy())
        r_pts.append(pos["RightToeBase"].copy())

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

        # Solve upper-body weapon / guard arms relative to live Spine2 height (preserves real stride bob!)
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
    """Crisp shouldered DC-15S cheek-weld ADS stance."""
    return make_pose(
        hips_pos=v3(0.0, 0.0, 0.94),
        hips_rot=(5.0, -22.0, 0.0),
        spine_rot=(8.0, -6.0, 0.0),
        head_rot=(4.0, 0.0, -6.0),  # Cheek weld tilt onto rifle stock!
        l_foot=v3(0.18, -0.22, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.22, FOOT_SOLE_Z), r_foot_yaw=-34.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.14, -0.26, 1.38),
        rifle_dir=safe_norm(v3(0.0, -1.0, 0.0)),
        rifle_up=UP.copy(),
        r_elbow_pole=v3(-0.62, 0.45, -0.64),
        l_elbow_pole=v3(0.32, 0.35, -0.88),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
        shrug=0.28,
    )


def trooper_low_ready_pose() -> dict:
    """501st Clone Trooper relaxed tactical low-ready DC-15S stance."""
    return make_pose(
        hips_pos=v3(0.0, 0.0, 0.96),
        hips_rot=(2.0, -16.0, 0.0),
        spine_rot=(4.0, -4.0, 0.0),
        head_rot=(0.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.14, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.20, 0.14, FOOT_SOLE_Z), r_foot_yaw=-24.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.18, -0.24, 1.18),
        rifle_dir=safe_norm(v3(0.34, -0.84, -0.42)),
        rifle_up=UP.copy(),
        r_elbow_pole=v3(-0.72, 0.50, -0.48),
        l_elbow_pole=v3(0.50, 0.40, -0.76),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
        shrug=0.20,
    )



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
