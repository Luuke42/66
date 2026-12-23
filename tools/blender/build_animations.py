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
    "jedi_idle_ready", "jedi_walk_guard", "jedi_run", "jedi_sprint",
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
    if preset == "grip_saber":
        return [
            (38.0, 26.0, 18.0, -18.0 if side == "R" else 18.0),
            (72.0, 78.0, 52.0, 0.0),
            (78.0, 82.0, 56.0, 0.0),
            (80.0, 84.0, 58.0, 0.0),
            (82.0, 82.0, 56.0, 0.0),
        ]
    if preset == "grip_rifle_r":
        return [
            (34.0, 22.0, 14.0, -16.0),
            (22.0, 38.0, 24.0, -4.0),
            (74.0, 80.0, 54.0, 0.0),
            (78.0, 82.0, 56.0, 0.0),
            (80.0, 80.0, 54.0, 0.0),
        ]
    if preset == "grip_rifle_l":
        return [
            (24.0, 16.0, 10.0, 14.0),
            (46.0, 56.0, 36.0, 2.0),
            (52.0, 62.0, 40.0, 0.0),
            (56.0, 64.0, 42.0, -2.0),
            (58.0, 62.0, 40.0, -4.0),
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

    for chain, (j1, j2, j3, spz) in zip(chains, params):
        degs = (j1, j2, j3)
        for idx, bname in enumerate(chain):
            p = rig.parent[bname]
            R_curl = Matrix.Rotation(math.radians(degs[idx]), 3, "X")
            if idx == 0 and abs(spz) > 1e-3:
                R_curl = Matrix.Rotation(math.radians(spz), 3, "Z") @ R_curl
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
        rp = s["hilt_pos"].copy()
        lp = rp - bd * s["hilt_grip_sep"]
        return rp, build_hand_world_R("R", bd, ph), lp, build_hand_world_R("L", bd, -ph)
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
    ) -> List[Tuple[Vector, Dict[str, Matrix]]]:
        key = f"{fbx_name}|{target_frames}|{yaw_offset_deg:.1f}|{in_place}|{loop}"
        if key in self.cache:
            return [(hp.copy(), {k: v.copy() for k, v in wr.items()}) for hp, wr in self.cache[key]]

        fpath = FBX_DIR / fbx_name
        if not fpath.exists():
            raise FileNotFoundError(f"Mixamo FBX not found: {fpath}")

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
        src_fps = float(bpy.context.scene.render.fps) / float(bpy.context.scene.render.fps_base or 1.0)
        src_dur = max(0.1, (f1 - f0) / max(src_fps, 1.0))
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

        # Precompute per-bone rest conversion R_offset[bn] = R_src_rest_aligned^T @ R_canon_rest
        bone_map: Dict[str, str] = {}
        R_offset: Dict[str, Matrix] = {}
        for sb in src_arm.data.bones:
            bn = normalize_bone_name(sb.name)
            if bn in self.rig.rest_R:
                bone_map[bn] = sb.name
                R_src_rest = R_rest_align @ mw_rot @ sb.matrix_local.to_3x3()
                R_offset[bn] = R_src_rest.transposed() @ self.rig.rest_R[bn]

        R_yaw = Matrix.Rotation(math.radians(yaw_offset_deg), 3, "Z")

        raw_hips: List[Vector] = []
        raw_frames: List[Dict[str, Matrix]] = []

        for idx in range(target_frames + 1):
            frac = idx / float(target_frames)
            if loop and idx == target_frames:
                frac = 0.0
            src_f = f0 + frac * (f1 - f0)
            i_f = int(math.floor(src_f))
            sub_f = src_f - i_f
            bpy.context.scene.frame_set(i_f, subframe=sub_f)
            bpy.context.view_layer.update()

            hips_pb = src_arm.pose.bones[bone_map["Hips"]]
            hp_src = R_yaw @ (src_arm.matrix_world @ hips_pb.head) * scale_ratio
            raw_hips.append(hp_src)

            wr: Dict[str, Matrix] = {}
            for bn in self.rig.bones_order:
                if bn in bone_map:
                    pb = src_arm.pose.bones[bone_map[bn]]
                    R_src_pose = mw_rot @ pb.matrix.to_3x3().normalized()
                    wr[bn] = R_yaw @ R_src_pose @ R_offset[bn]
                else:
                    p = self.rig.parent[bn]
                    wr[bn] = (wr[p] @ self.rig.local_rest_R[bn]) if p else self.rig.rest_R[bn].copy()
            raw_frames.append(wr)

        # Strip horizontal drift cleanly so locomotion is strictly in-place
        if in_place and raw_hips:
            mean_x = sum(v.x for v in raw_hips) / len(raw_hips)
            mean_y = sum(v.y for v in raw_hips) / len(raw_hips)
            # Also remove linear drift from frame 0 to frame N if any
            if not loop and len(raw_hips) > 1:
                dx_tot = raw_hips[-1].x - raw_hips[0].x
                dy_tot = raw_hips[-1].y - raw_hips[0].y
            else:
                dx_tot, dy_tot = 0.0, 0.0
            n_m1 = max(1, len(raw_hips) - 1)
            for i, hp in enumerate(raw_hips):
                hp.x = (hp.x - raw_hips[0].x - dx_tot * (i / n_m1)) * 0.7 + (raw_hips[0].x - mean_x) * 0.0
                hp.y = (hp.y - raw_hips[0].y - dy_tot * (i / n_m1)) * 0.7 + (raw_hips[0].y - mean_y) * 0.0

        result = [(raw_hips[i], raw_frames[i]) for i in range(len(raw_frames))]
        if loop and len(result) > 1:
            result[-1] = (result[0][0].copy(), {k: v.copy() for k, v in result[0][1].items()})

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

    if len(out) > 1:
        out[-1] = (out[0][0].copy(), {k: v.copy() for k, v in out[0][1].items()})

    simulate_robe_bones(rig, out, loop=True, enable_robe=enable_robe, air_updraft=air_updraft, wind_back=wind_back)
    min_z, footsteps = ground_clip_feet(rig, out, mode=ground_mode)
    return out, min_z, footsteps


# ---------------------------------------------------------------------------
# JEDI CANONICAL STANCE & 27 CLIPS (Ghost of Tsushima Single-Blade Mastery!)
# ---------------------------------------------------------------------------
def jedi_ready_pose() -> dict:
    """Iconic Ghost of Tsushima Chudan / Obi-Wan Jedi single-blade ready stance."""
    return make_pose(
        hips_pos=v3(0.0, 0.0, 0.94),
        hips_rot=(4.0, -14.0, 0.0),
        spine_rot=(8.0, 6.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.22, FOOT_SOLE_Z),
        l_foot_yaw=12.0,
        r_foot=v3(-0.20, 0.20, FOOT_SOLE_Z),
        r_foot_yaw=-28.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.08, -0.36, 1.12),
        blade_dir=safe_norm(v3(0.32, -0.82, 0.48)),
        hilt_palm_hint=safe_norm(v3(0.65, 0.35, -0.45)),
        r_elbow_pole=v3(-0.75, 0.55, -0.35),
        l_elbow_pole=v3(0.75, 0.55, -0.35),
        r_fingers="grip_saber",
        l_fingers="grip_saber",
    )


def build_all_jedi_clips(rig: RigInfo, mixamo: MixamoCache) -> Tuple[Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]], Dict[str, dict]]:
    clips: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]] = {}
    meta: Dict[str, dict] = {}
    ready = jedi_ready_pose()

    def register(name, frames, loop, hit_window=None, apex_sec=None, footsteps=None):
        fc = len(frames) - 1
        clips[name] = frames
        meta[name] = {
            "duration_sec": round(fc / FPS, 4),
            "frame_count": fc,
            "fps": FPS,
            "loop": loop,
            "hit_window": hit_window,
            "apex_sec": apex_sec,
            "footsteps_sec": footsteps or [],
        }

    # --- 1-6: LOCOMOTION (Retargeted Mixamo + Jedi Upper-Body Poise) ---
    # 1. jedi_idle_ready (Mixamo Great Sword Idle lower body + crisp Chudan breathing upper body)
    mc_gsi = mixamo.load_retargeted("Great Sword Idle.fbx", target_frames=120, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_gsi,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (7.0 + 1.5 * math.sin(ph), -6.0 + 1.2 * math.cos(ph), 0.0),
            "spine_blend": 0.45,
            "head_rot": (1.5 + 1.0 * math.sin(ph), 0.0, 0.0),
            "arm_mode": "saber_2h",
            "hilt_pos": v3(-0.08 + 0.012 * math.sin(ph), -0.36 + 0.01 * math.cos(ph), 1.13 + 0.016 * math.sin(ph)),
            "blade_dir": safe_norm(v3(0.32 + 0.02 * math.sin(ph), -0.82, 0.48 + 0.03 * math.cos(ph))),
            "hilt_palm_hint": v3(0.65, 0.35, -0.45),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        },
        enable_robe=True, ground_mode="cycle_shift",
    )
    register("jedi_idle_ready", frames, loop=True, footsteps=[])

    # 2. jedi_walk_guard (Mixamo Walking + defensive two-handed deflect-ready guard)
    mc_walk = mixamo.load_retargeted("Walking.fbx", target_frames=62, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_walk,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (10.0, -8.0 + 3.0 * math.sin(ph), 0.0),
            "spine_blend": 0.55,
            "head_rot": (1.0, 0.0, 0.0),
            "arm_mode": "saber_2h",
            "hilt_pos": v3(-0.06 + 0.022 * math.sin(ph), -0.40 + 0.015 * math.cos(2 * ph), 1.18 + 0.018 * math.cos(2 * ph)),
            "blade_dir": safe_norm(v3(0.28 + 0.04 * math.sin(ph), -0.78, 0.56)),
            "hilt_palm_hint": v3(0.68, 0.30, -0.40),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        },
        enable_robe=True, ground_mode="cycle_shift", wind_back=6.0,
    )
    register("jedi_walk_guard", frames, loop=True, footsteps=fs)

    # 3. jedi_run (Mixamo Running + Tsushima/Jedi trailing right-hand saber + left arm counter-pump)
    mc_run = mixamo.load_retargeted("Running.fbx", target_frames=42, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_run,
        upper_fn=lambda ph, hp, wr: {
            "head_rot": (2.0, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(-0.34 + 0.03 * math.sin(ph), 0.04 + 0.06 * math.cos(ph), 1.00 + 0.03 * math.sin(ph)),
            "blade_dir": safe_norm(v3(-0.32, 0.86, -0.38 + 0.06 * math.sin(ph))),
            "hilt_palm_hint": v3(0.75, 0.25, -0.55),
            "r_elbow_pole": v3(-0.70, 0.70, 0.15),
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        },
        spine_lean_pitch=8.0, enable_robe=True, ground_mode="cycle_shift", wind_back=22.0,
    )
    register("jedi_run", frames, loop=True, footsteps=fs)

    # 4. jedi_sprint (High-cadence athletic samurai sprint, aggressive forward lean & swept blade)
    mc_sprint = mixamo.load_retargeted("Running.fbx", target_frames=34, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sprint,
        upper_fn=lambda ph, hp, wr: {
            "head_rot": (0.0, 0.0, 0.0),
            "arm_mode": "saber_1h_mocap_l",
            "hilt_pos": v3(-0.36 + 0.035 * math.sin(ph), 0.14 + 0.07 * math.cos(ph), 0.96 + 0.035 * math.sin(ph)),
            "blade_dir": safe_norm(v3(-0.34, 0.90, -0.26 + 0.06 * math.sin(ph))),
            "hilt_palm_hint": v3(0.75, 0.25, -0.55),
            "r_elbow_pole": v3(-0.65, 0.72, 0.22),
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        },
        spine_lean_pitch=16.0, enable_robe=True, ground_mode="cycle_shift", wind_back=38.0,
    )
    register("jedi_sprint", frames, loop=True, footsteps=fs)

    # 5. jedi_strafe_l (Mixamo Left Strafe + locked-on forward duelist saber guard)
    mc_sl = mixamo.load_retargeted("Left Strafe Walking.fbx", target_frames=74, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sl,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (10.0, -8.0, 5.0),
            "spine_blend": 0.72,
            "head_rot": (1.0, 0.0, 0.0),
            "arm_mode": "saber_2h",
            "hilt_pos": v3(-0.06 + 0.02 * math.sin(ph), -0.38, 1.15 + 0.015 * math.cos(2 * ph)),
            "blade_dir": safe_norm(v3(0.32, -0.82, 0.48)),
            "hilt_palm_hint": v3(0.65, 0.35, -0.45),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        },
        enable_robe=True, ground_mode="cycle_shift", wind_back=10.0,
    )
    register("jedi_strafe_l", frames, loop=True, footsteps=fs)

    # 6. jedi_strafe_r (Mixamo Right Strafe + locked-on forward duelist saber guard)
    mc_sr = mixamo.load_retargeted("Right Strafe Walking.fbx", target_frames=74, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sr,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (10.0, -10.0, -5.0),
            "spine_blend": 0.72,
            "head_rot": (1.0, 0.0, 0.0),
            "arm_mode": "saber_2h",
            "hilt_pos": v3(-0.08 + 0.02 * math.sin(ph), -0.38, 1.15 + 0.015 * math.cos(2 * ph)),
            "blade_dir": safe_norm(v3(0.32, -0.82, 0.48)),
            "hilt_palm_hint": v3(0.65, 0.35, -0.45),
            "r_fingers": "grip_saber",
            "l_fingers": "grip_saber",
        },
        enable_robe=True, ground_mode="cycle_shift", wind_back=10.0,
    )
    register("jedi_strafe_r", frames, loop=True, footsteps=fs)

    # --- 7-11: GHOST OF TSUSHIMA SINGLE-BLADE COMBAT ---
    # 7. jedi_attack_light_1 (Kesa-giri diagonal high-right to low-left weighted slash, 48f / 0.80s)
    l1_coil = make_pose(
        hips_pos=v3(-0.04, 0.04, 0.87),
        hips_rot=(10.0, -36.0, -4.0),
        spine_rot=(4.0, -24.0, -6.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.26, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-36.0, r_foot_pitch=8.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.34, -0.08, 1.54),
        blade_dir=safe_norm(v3(-0.48, 0.56, 0.68)),
        hilt_palm_hint=safe_norm(v3(0.78, 0.58, 0.22)),
        r_elbow_pole=v3(-0.85, 0.25, -0.45),
        l_elbow_pole=v3(0.35, -0.65, -0.65),
        shrug=0.35,
    )
    l1_arc = make_pose(
        hips_pos=v3(0.02, -0.08, 0.84),
        hips_rot=(14.0, 12.0, 3.0),
        spine_rot=(14.0, 14.0, 4.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.34, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.20, 0.22, FOOT_SOLE_Z), r_foot_yaw=-24.0, r_foot_pitch=24.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.02, -0.58, 1.24),
        blade_dir=safe_norm(v3(0.22, -0.95, 0.20)),
        hilt_palm_hint=safe_norm(v3(0.85, 0.20, -0.45)),
        r_elbow_pole=v3(-0.80, 0.45, -0.38),
        l_elbow_pole=v3(0.75, 0.45, -0.45),
        shrug=0.32,
    )
    l1_follow = make_pose(
        hips_pos=v3(0.04, -0.10, 0.83),
        hips_rot=(16.0, 38.0, 5.0),
        spine_rot=(16.0, 26.0, 6.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.35, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.20, 0.22, FOOT_SOLE_Z), r_foot_yaw=-14.0, r_foot_pitch=30.0,
        arm_mode="saber_2h",
        hilt_pos=v3(0.34, -0.46, 0.90),
        blade_dir=safe_norm(v3(0.58, -0.76, -0.30)),
        hilt_palm_hint=safe_norm(v3(0.72, 0.42, 0.55)),
        r_elbow_pole=v3(-0.40, -0.45, -0.75),
        l_elbow_pole=v3(0.85, 0.40, -0.25),
        shrug=0.28,
    )
    l1_zanshin = make_pose(**{
        **l1_follow,
        "hips_pos": v3(0.03, -0.08, 0.86),
        "hips_rot": (14.0, 30.0, 3.0),
        "spine_rot": (13.0, 20.0, 4.0),
        "r_foot_pitch": 18.0,
        "hilt_pos": v3(0.27, -0.43, 0.95),
        "blade_dir": safe_norm(v3(0.52, -0.80, -0.22)),
    })
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (11, l1_coil, "smooth", 0.0),
            (16, l1_arc, "smooth", 0.14),
            (21, l1_follow, "ease_out", 0.10),
            (31, l1_zanshin, "overshoot", 0.0),
            (48, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_attack_light_1", frames, loop=False, hit_window=[0.20, 0.36], apex_sec=0.28, footsteps=[0.25])

    # 8. jedi_attack_light_2 (Rising gyaku-kesa backhand left-to-right slash, 50f / 0.83s)
    l2_coil = make_pose(
        hips_pos=v3(0.05, -0.04, 0.84),
        hips_rot=(14.0, 44.0, 5.0),
        spine_rot=(12.0, 26.0, 6.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.28, FOOT_SOLE_Z), l_foot_yaw=22.0,
        r_foot=v3(-0.22, 0.20, FOOT_SOLE_Z), r_foot_yaw=-18.0, r_foot_pitch=14.0,
        arm_mode="saber_2h",
        hilt_pos=v3(0.36, -0.20, 0.88),
        blade_dir=safe_norm(v3(0.68, 0.45, -0.58)),
        hilt_palm_hint=safe_norm(v3(0.45, -0.82, -0.36)),
        r_elbow_pole=v3(-0.35, -0.60, -0.70),
        l_elbow_pole=v3(0.85, 0.45, -0.20),
        shrug=0.30,
    )
    l2_arc = make_pose(
        hips_pos=v3(-0.02, -0.10, 0.88),
        hips_rot=(10.0, -8.0, -4.0),
        spine_rot=(8.0, -14.0, -4.0),
        head_rot=(1.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.24, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=16.0,
        r_foot=v3(-0.24, -0.22, FOOT_SOLE_Z), r_foot_yaw=-20.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.06, -0.58, 1.24),
        blade_dir=safe_norm(v3(-0.22, -0.94, 0.25)),
        hilt_palm_hint=safe_norm(v3(0.65, -0.32, -0.68)),
        r_elbow_pole=v3(-0.80, 0.40, -0.45),
        l_elbow_pole=v3(0.70, 0.45, -0.55),
        shrug=0.34,
    )
    l2_follow = make_pose(
        hips_pos=v3(-0.06, -0.10, 0.90),
        hips_rot=(6.0, -40.0, -6.0),
        spine_rot=(2.0, -28.0, -6.0),
        head_rot=(0.0, 0.0, 0.0),
        l_foot=v3(0.20, 0.16, FOOT_SOLE_Z), l_foot_yaw=18.0, l_foot_pitch=24.0,
        r_foot=v3(-0.24, -0.32, FOOT_SOLE_Z), r_foot_yaw=-20.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.46, -0.38, 1.52),
        blade_dir=safe_norm(v3(-0.64, -0.54, 0.55)),
        hilt_palm_hint=safe_norm(v3(0.52, -0.62, -0.58)),
        l_hand_pos=v3(0.32, -0.22, 1.08),
        l_hand_grip=safe_norm(v3(-0.15, -0.82, 0.55)),
        l_hand_palm=safe_norm(v3(-0.62, 0.35, 0.70)),
        r_elbow_pole=v3(-0.85, 0.45, -0.25),
        l_elbow_pole=v3(0.80, 0.50, -0.30),
        l_fingers="relaxed",
        shrug=0.35,
    )
    l2_zanshin = make_pose(**{
        **l2_follow,
        "hips_pos": v3(-0.04, -0.08, 0.91),
        "hips_rot": (8.0, -32.0, -4.0),
        "spine_rot": (4.0, -20.0, -4.0),
        "l_foot_pitch": 14.0,
        "hilt_pos": v3(-0.40, -0.35, 1.44),
        "blade_dir": safe_norm(v3(-0.54, -0.64, 0.54)),
        "l_hand_pos": v3(0.20, -0.28, 1.12),
    })
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (12, l2_coil, "smooth", 0.0),
            (17, l2_arc, "smooth", 0.14),
            (22, l2_follow, "smooth", 0.10),
            (32, l2_zanshin, "overshoot", 0.0),
            (50, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_attack_light_2", frames, loop=False, hit_window=[0.22, 0.38], apex_sec=0.30, footsteps=[0.27])

    # 9. jedi_attack_light_3 (Planted 360-deg step-pivot Ghost of Tsushima finisher, 64f / 1.07s)
    l3_coil = make_pose(
        hips_pos=v3(-0.04, 0.02, 0.84),
        hips_rot=(12.0, -54.0, -5.0),
        spine_rot=(10.0, -28.0, -4.0),
        l_foot=v3(0.18, -0.24, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=14.0,
        r_foot=v3(-0.20, 0.18, FOOT_SOLE_Z), r_foot_yaw=-42.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.42, 0.04, 1.06),
        blade_dir=safe_norm(v3(-0.62, 0.72, -0.32)),
        hilt_palm_hint=safe_norm(v3(0.55, 0.35, -0.75)),
        l_hand_pos=v3(0.24, -0.30, 1.18),
        l_hand_grip=safe_norm(v3(0.3, -0.8, 0.4)),
        l_hand_palm=v3(-0.7, -0.3, -0.6),
        l_fingers="relaxed",
    )
    l3_spin_q1 = make_pose(
        hips_pos=v3(0.02, -0.04, 0.87),
        hips_rot=(14.0, -14.0, 2.0),
        body_spin_yaw=110.0,
        spine_rot=(14.0, 16.0, 2.0),
        head_world_lock=False,
        head_rot=(4.0, 24.0, 0.0),
        l_foot=v3(0.16, -0.14, FOOT_SOLE_Z), l_foot_yaw=6.0, l_foot_pitch=24.0,
        r_foot=v3(-0.20, 0.14, FOOT_SOLE_Z + 0.05), r_foot_yaw=-14.0, r_foot_pitch=30.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.48, -0.18, 1.12),
        blade_dir=safe_norm(v3(-0.78, -0.60, 0.12)),
        hilt_palm_hint=safe_norm(v3(0.45, -0.52, -0.72)),
        l_hand_pos=v3(0.38, 0.08, 1.16),
        l_hand_grip=safe_norm(v3(0.6, 0.5, 0.2)),
        l_hand_palm=v3(-0.4, -0.4, -0.8),
        r_elbow_pole=v3(-0.85, 0.50, 0.0),
        l_elbow_pole=v3(0.85, 0.50, 0.0),
        l_fingers="relaxed",
        shrug=0.32,
    )
    l3_spin_q2 = make_pose(
        hips_pos=v3(0.0, -0.08, 0.85),
        hips_rot=(15.0, 8.0, 3.0),
        body_spin_yaw=245.0,
        spine_rot=(15.0, 24.0, 3.0),
        head_world_lock=False,
        head_rot=(3.0, 26.0, 0.0),
        l_foot=v3(0.18, -0.16, FOOT_SOLE_Z + 0.05), l_foot_yaw=8.0, l_foot_pitch=26.0,
        r_foot=v3(-0.18, 0.12, FOOT_SOLE_Z), r_foot_yaw=-10.0, r_foot_pitch=28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.10, -0.48, 1.14),
        blade_dir=safe_norm(v3(-0.16, -0.98, 0.02)),
        hilt_palm_hint=safe_norm(v3(0.45, -0.35, -0.82)),
        l_hand_pos=v3(0.42, 0.24, 1.14),
        l_hand_grip=safe_norm(v3(0.7, 0.6, 0.2)),
        l_hand_palm=v3(-0.4, -0.4, -0.8),
        r_elbow_pole=v3(-0.85, 0.48, -0.15),
        l_elbow_pole=v3(0.85, 0.50, -0.10),
        l_fingers="relaxed",
        shrug=0.33,
    )
    l3_slash_apex = make_pose(
        hips_pos=v3(0.02, -0.12, 0.82),
        hips_rot=(16.0, 26.0, 4.0),
        body_spin_yaw=360.0,
        spine_rot=(16.0, 28.0, 4.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.26, -0.36, FOOT_SOLE_Z), l_foot_yaw=18.0,
        r_foot=v3(-0.24, 0.24, FOOT_SOLE_Z), r_foot_yaw=-26.0, r_foot_pitch=26.0,
        arm_mode="saber_1h",
        hilt_pos=v3(0.42, -0.44, 1.12),
        blade_dir=safe_norm(v3(0.76, -0.62, -0.18)),
        hilt_palm_hint=safe_norm(v3(0.45, 0.72, -0.52)),
        l_hand_pos=v3(0.36, 0.38, 1.12),
        l_hand_grip=safe_norm(v3(0.6, 0.7, 0.2)),
        l_hand_palm=v3(-0.3, -0.4, -0.8),
        r_elbow_pole=v3(-0.75, 0.45, -0.45),
        l_elbow_pole=v3(0.80, 0.55, -0.20),
        l_fingers="relaxed",
        shrug=0.30,
    )
    l3_zanshin = make_pose(**{
        **l3_slash_apex,
        "hips_pos": v3(0.02, -0.10, 0.86),
        "hips_rot": (14.0, 18.0, 2.0),
        "spine_rot": (13.0, 20.0, 2.0),
        "r_foot_pitch": 16.0,
        "hilt_pos": v3(0.36, -0.42, 1.10),
        "blade_dir": safe_norm(v3(0.68, -0.70, -0.16)),
        "l_hand_pos": v3(0.30, 0.16, 1.08),
    })
    ready_360 = make_pose(**{**ready, "body_spin_yaw": 360.0})
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (12, l3_coil, "smooth", 0.0),
            (19, l3_spin_q1, "smooth", 0.06),
            (26, l3_spin_q2, "linear", 0.04),
            (32, l3_slash_apex, "smooth", 0.10),
            (44, l3_zanshin, "overshoot", 0.0),
            (64, ready_360, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_attack_light_3", frames, loop=False, hit_window=[0.35, 0.56], apex_sec=0.50, footsteps=[0.32, 0.53])

    # 10. jedi_attack_heavy (Heaven's Strike / Jodan overhead 1-hit kill execution cleave, 72f / 1.20s)
    hv_charge = make_pose(
        hips_pos=v3(0.0, 0.06, 0.93),
        hips_rot=(-6.0, -16.0, 0.0),
        spine_rot=(-16.0, -10.0, 0.0),
        head_rot=(-2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.26, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.22, 0.28, FOOT_SOLE_Z), r_foot_yaw=-26.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.02, -0.06, 1.88),
        blade_dir=safe_norm(v3(0.04, 0.72, 0.69)),
        hilt_palm_hint=safe_norm(v3(0.95, 0.0, -0.25)),
        r_elbow_pole=v3(-0.75, -0.60, 0.25),
        l_elbow_pole=v3(0.75, -0.60, 0.25),
        shrug=0.42,
    )
    hv_peak = make_pose(**{
        **hv_charge,
        "hips_pos": v3(0.0, 0.08, 0.90),
        "spine_rot": (-18.0, -12.0, 0.0),
        "hilt_pos": v3(-0.02, 0.00, 1.91),
        "blade_dir": safe_norm(v3(0.02, 0.84, 0.54)),
    })
    hv_arc = make_pose(
        hips_pos=v3(0.0, -0.08, 0.84),
        hips_rot=(18.0, 0.0, 0.0),
        spine_rot=(22.0, 0.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.40, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-22.0, r_foot_pitch=24.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.02, -0.60, 1.34),
        blade_dir=safe_norm(v3(0.0, -0.98, 0.20)),
        hilt_palm_hint=safe_norm(v3(0.95, 0.0, -0.20)),
        r_elbow_pole=v3(-0.80, 0.40, -0.45),
        l_elbow_pole=v3(0.80, 0.40, -0.45),
        shrug=0.35,
    )
    hv_cleave = make_pose(
        hips_pos=v3(0.0, -0.15, 0.74),
        hips_rot=(26.0, 8.0, 0.0),
        spine_rot=(30.0, 6.0, 0.0),
        head_rot=(6.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.44, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=36.0,
        arm_mode="saber_2h",
        hilt_pos=v3(0.02, -0.52, 0.72),
        blade_dir=safe_norm(v3(0.06, -0.80, -0.59)),
        hilt_palm_hint=safe_norm(v3(0.92, 0.10, -0.35)),
        r_elbow_pole=v3(-0.80, 0.45, -0.35),
        l_elbow_pole=v3(0.80, 0.45, -0.35),
        shrug=0.30,
    )
    hv_zanshin = make_pose(**{
        **hv_cleave,
        "hips_pos": v3(0.0, -0.13, 0.78),
        "hips_rot": (23.0, 6.0, 0.0),
        "spine_rot": (26.0, 4.0, 0.0),
        "r_foot_pitch": 24.0,
        "hilt_pos": v3(0.02, -0.49, 0.77),
        "blade_dir": safe_norm(v3(0.04, -0.84, -0.54)),
    })
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (15, hv_charge, "smooth", 0.0),
            (22, hv_peak, "smooth", 0.0),
            (27, hv_arc, "smooth", 0.12),
            (32, hv_cleave, "ease_out", 0.08),
            (46, hv_zanshin, "overshoot", 0.0),
            (72, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_attack_heavy", frames, loop=False, hit_window=[0.40, 0.55], apex_sec=0.50, footsteps=[0.47])

    # 11. jedi_attack_stab (Lethal forward lunge thrust with organic extraction recoil, 48f / 0.80s)
    st_coil = make_pose(
        hips_pos=v3(-0.04, 0.08, 0.88),
        hips_rot=(10.0, -46.0, -3.0),
        spine_rot=(8.0, -24.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.26, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-42.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.26, 0.08, 1.08),
        blade_dir=safe_norm(v3(0.06, -0.99, 0.05)),
        hilt_palm_hint=safe_norm(v3(0.95, 0.0, -0.25)),
        l_hand_pos=v3(0.18, -0.44, 1.24),
        l_hand_grip=safe_norm(v3(0.1, -0.7, 0.7)),
        l_hand_palm=safe_norm(v3(-0.2, -0.9, -0.2)),
        r_elbow_pole=v3(-0.65, 0.75, -0.15),
        l_elbow_pole=v3(0.75, 0.55, -0.35),
        l_fingers="force_open",
        shrug=0.30,
    )
    st_mid = make_pose(
        hips_pos=v3(-0.02, -0.04, 0.85),
        hips_rot=(14.0, -10.0, 0.0),
        spine_rot=(12.0, 0.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.38, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.22, 0.27, FOOT_SOLE_Z), r_foot_yaw=-34.0, r_foot_pitch=18.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.15, -0.38, 1.14),
        blade_dir=safe_norm(v3(0.03, -0.99, 0.04)),
        hilt_palm_hint=safe_norm(v3(0.92, 0.0, -0.38)),
        l_hand_pos=v3(0.46, 0.06, 1.16),
        l_hand_grip=safe_norm(v3(0.5, -0.5, 0.5)),
        l_hand_palm=safe_norm(v3(-0.5, -0.5, -0.7)),
        r_elbow_pole=v3(-0.70, 0.62, -0.30),
        l_elbow_pole=v3(0.85, 0.45, -0.25),
        l_fingers="relaxed",
        shrug=0.34,
    )
    st_thrust = make_pose(
        hips_pos=v3(0.0, -0.16, 0.82),
        hips_rot=(18.0, 26.0, 2.0),
        spine_rot=(16.0, 22.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.48, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.22, 0.28, FOOT_SOLE_Z), r_foot_yaw=-28.0, r_foot_pitch=34.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.04, -0.78, 1.18),
        blade_dir=safe_norm(v3(0.0, -1.0, 0.04)),
        hilt_palm_hint=safe_norm(v3(0.88, 0.0, -0.48)),
        l_hand_pos=v3(0.38, 0.48, 1.08),
        l_hand_grip=safe_norm(v3(0.6, 0.7, -0.3)),
        l_hand_palm=safe_norm(v3(-0.5, -0.3, -0.8)),
        r_elbow_pole=v3(-0.75, 0.50, -0.40),
        l_elbow_pole=v3(0.80, 0.50, -0.25),
        l_fingers="relaxed",
        shrug=0.38,
    )
    st_withdraw = make_pose(**{
        **st_thrust,
        "hips_pos": v3(0.0, -0.11, 0.86),
        "hips_rot": (15.0, 18.0, 1.0),
        "spine_rot": (12.0, 14.0, 0.0),
        "r_foot_pitch": 20.0,
        "hilt_pos": v3(-0.08, -0.64, 1.16),
        "blade_dir": safe_norm(v3(0.04, -0.99, 0.08)),
        "l_hand_pos": v3(0.30, 0.26, 1.06),
    })
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (11, st_coil, "smooth", 0.0),
            (15, st_mid, "smooth", 0.08),
            (19, st_thrust, "ease_out", 0.08),
            (29, st_withdraw, "overshoot", 0.0),
            (48, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_attack_stab", frames, loop=False, hit_window=[0.22, 0.34], apex_sec=0.31, footsteps=[0.25])

    # --- 12-14: BLASTER DEFLECTS (Crisp organic intercept, recoil absorption & counter-guard, 34f / 0.57s) ---
    def make_deflect(name, h_pos, b_dir, palm, hip_yaw, sp_yaw, recoil_dy=0.06):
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
        register(name, fr, loop=False, apex_sec=0.10, footsteps=[0.17])

    make_deflect("jedi_deflect_high_l", v3(0.24, -0.44, 1.46), v3(-0.52, -0.42, 0.74), v3(0.62, 0.52, -0.58), 16.0, 18.0)
    make_deflect("jedi_deflect_high_r", v3(-0.26, -0.44, 1.46), v3(0.48, -0.42, 0.76), v3(0.55, 0.58, -0.60), -22.0, -20.0)
    make_deflect("jedi_deflect_mid", v3(-0.08, -0.48, 1.22), v3(0.38, -0.32, 0.87), v3(0.60, 0.55, -0.55), -10.0, -6.0)

    # --- 15-18: DIRECTIONAL DODGES (Flowing push-off -> glide -> brake plant -> guard recovery, 36f / 0.60s) ---
    # 15. jedi_dodge_f
    df_push = make_pose(
        hips_pos=v3(0.0, -0.02, 0.80), hips_rot=(20.0, -16.0, 0.0), spine_rot=(20.0, -10.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.32, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.20, 0.28, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.34, 0.04, 0.94), blade_dir=safe_norm(v3(-0.36, 0.82, -0.44)),
        hilt_palm_hint=v3(0.7, 0.3, -0.6),
        l_hand_pos=v3(0.22, -0.38, 1.02), l_hand_grip=safe_norm(v3(0.2, -0.8, 0.5)), l_hand_palm=v3(-0.6, -0.4, -0.6),
        l_fingers="relaxed",
    )
    df_glide = make_pose(
        hips_pos=v3(0.0, -0.12, 0.75), hips_rot=(26.0, -18.0, 0.0), spine_rot=(26.0, -12.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.44, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.20, 0.36, FOOT_SOLE_Z + 0.05), r_foot_yaw=-18.0, r_foot_pitch=38.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.40, 0.16, 0.88), blade_dir=safe_norm(v3(-0.38, 0.88, -0.28)),
        hilt_palm_hint=v3(0.7, 0.3, -0.6),
        l_hand_pos=v3(0.24, -0.46, 0.96), l_hand_grip=safe_norm(v3(0.2, -0.8, 0.5)), l_hand_palm=v3(-0.6, -0.4, -0.6),
        l_fingers="relaxed",
    )
    df_plant = make_pose(
        hips_pos=v3(0.0, -0.07, 0.82), hips_rot=(16.0, -12.0, 0.0), spine_rot=(15.0, -4.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.36, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.20, 0.24, FOOT_SOLE_Z), r_foot_yaw=-24.0, r_foot_pitch=14.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.26, -0.14, 1.00), blade_dir=safe_norm(v3(-0.12, -0.92, 0.36)),
        hilt_palm_hint=v3(0.68, 0.32, -0.55),
        l_hand_pos=v3(0.16, -0.34, 1.06), l_hand_grip=safe_norm(v3(0.2, -0.8, 0.5)), l_hand_palm=v3(-0.6, -0.3, -0.6),
        l_fingers="relaxed",
    )
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, df_push, "smooth", 0.0),
            (13, df_glide, "smooth", 0.08),
            (21, df_plant, "smooth", 0.0),
            (36, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor", wind_back=28.0,
    )
    register("jedi_dodge_f", frames, loop=False, apex_sec=0.22, footsteps=[0.10, 0.35])

    # 16. jedi_dodge_b
    db_push = make_pose(
        hips_pos=v3(0.0, 0.04, 0.84), hips_rot=(10.0, -18.0, 0.0), spine_rot=(10.0, -6.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.28, FOOT_SOLE_Z), l_foot_yaw=14.0, l_foot_pitch=18.0,
        r_foot=v3(-0.22, 0.28, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.08, -0.38, 1.08), blade_dir=safe_norm(v3(0.42, -0.78, 0.45)),
        hilt_palm_hint=v3(0.65, 0.35, -0.50),
    )
    db_glide = make_pose(
        hips_pos=v3(0.0, 0.12, 0.79), hips_rot=(14.0, -24.0, 0.0), spine_rot=(12.0, -12.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.34, FOOT_SOLE_Z + 0.06), l_foot_yaw=14.0, l_foot_pitch=-16.0,
        r_foot=v3(-0.22, 0.38, FOOT_SOLE_Z), r_foot_yaw=-30.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.08, -0.36, 1.05), blade_dir=safe_norm(v3(0.46, -0.78, 0.42)),
        hilt_palm_hint=v3(0.65, 0.35, -0.50),
    )
    db_plant = make_pose(
        hips_pos=v3(0.0, 0.06, 0.85), hips_rot=(9.0, -18.0, 0.0), spine_rot=(9.0, -2.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.26, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.30, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_2h",
        hilt_pos=v3(-0.08, -0.40, 1.10), blade_dir=safe_norm(v3(0.36, -0.82, 0.44)),
        hilt_palm_hint=v3(0.65, 0.35, -0.48),
    )
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, db_push, "smooth", 0.0),
            (13, db_glide, "smooth", 0.08),
            (22, db_plant, "smooth", 0.0),
            (36, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_dodge_b", frames, loop=False, apex_sec=0.22, footsteps=[0.10, 0.37])

    # 17. jedi_dodge_l
    dl_push = make_pose(
        hips_pos=v3(0.08, -0.01, 0.82), hips_rot=(12.0, 4.0, 10.0), spine_rot=(10.0, -8.0, 8.0),
        head_rot=(2.0, 0.0, -4.0),
        l_foot=v3(0.34, -0.20, FOOT_SOLE_Z), l_foot_yaw=22.0,
        r_foot=v3(-0.20, 0.18, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=18.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.22, -0.24, 1.00), blade_dir=safe_norm(v3(-0.42, 0.56, -0.71)),
        hilt_palm_hint=v3(0.6, 0.4, -0.65),
        l_hand_pos=v3(0.32, -0.34, 1.08), l_hand_grip=safe_norm(v3(0.4, -0.7, 0.5)), l_hand_palm=v3(-0.4, -0.7, -0.5),
        l_fingers="relaxed",
    )
    dl_glide = make_pose(
        hips_pos=v3(0.18, -0.02, 0.77), hips_rot=(15.0, 14.0, 20.0), spine_rot=(12.0, -16.0, 15.0),
        head_rot=(2.0, 0.0, -6.0),
        l_foot=v3(0.46, -0.18, FOOT_SOLE_Z), l_foot_yaw=30.0,
        r_foot=v3(-0.18, 0.16, FOOT_SOLE_Z + 0.05), r_foot_yaw=-16.0, r_foot_pitch=28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.30, -0.16, 0.90), blade_dir=safe_norm(v3(-0.58, 0.66, -0.48)),
        hilt_palm_hint=v3(0.6, 0.4, -0.65),
        l_hand_pos=v3(0.40, -0.32, 1.02), l_hand_grip=safe_norm(v3(0.4, -0.7, 0.5)), l_hand_palm=v3(-0.4, -0.7, -0.5),
        l_fingers="relaxed",
    )
    dl_plant = make_pose(
        hips_pos=v3(0.10, -0.02, 0.84), hips_rot=(10.0, 2.0, 8.0), spine_rot=(10.0, -4.0, 6.0),
        head_rot=(2.0, 0.0, -2.0),
        l_foot=v3(0.32, -0.22, FOOT_SOLE_Z), l_foot_yaw=18.0,
        r_foot=v3(-0.18, 0.18, FOOT_SOLE_Z), r_foot_yaw=-24.0, r_foot_pitch=10.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.16, -0.30, 1.04), blade_dir=safe_norm(v3(0.12, -0.88, 0.46)),
        hilt_palm_hint=v3(0.62, 0.36, -0.55),
        l_hand_pos=v3(0.24, -0.34, 1.08), l_hand_grip=safe_norm(v3(0.2, -0.8, 0.5)), l_hand_palm=v3(-0.5, -0.5, -0.6),
        l_fingers="relaxed",
    )
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, dl_push, "smooth", 0.0),
            (13, dl_glide, "smooth", 0.08),
            (21, dl_plant, "smooth", 0.0),
            (36, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_dodge_l", frames, loop=False, apex_sec=0.22, footsteps=[0.10, 0.35])

    # 18. jedi_dodge_r
    dr_push = make_pose(
        hips_pos=v3(-0.08, -0.01, 0.82), hips_rot=(12.0, -20.0, -10.0), spine_rot=(10.0, 6.0, -8.0),
        head_rot=(2.0, 0.0, 4.0),
        l_foot=v3(0.18, -0.18, FOOT_SOLE_Z), l_foot_yaw=14.0, l_foot_pitch=18.0,
        r_foot=v3(-0.34, -0.06, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.40, -0.22, 1.02), blade_dir=safe_norm(v3(-0.56, 0.58, -0.58)),
        hilt_palm_hint=v3(0.65, 0.35, -0.65),
        l_hand_pos=v3(0.16, -0.38, 1.10), l_hand_grip=safe_norm(v3(0.1, -0.8, 0.6)), l_hand_palm=v3(-0.5, -0.7, -0.5),
        l_fingers="relaxed",
    )
    dr_glide = make_pose(
        hips_pos=v3(-0.18, -0.02, 0.77), hips_rot=(15.0, -26.0, -20.0), spine_rot=(12.0, 12.0, -15.0),
        head_rot=(2.0, 0.0, 6.0),
        l_foot=v3(0.18, -0.16, FOOT_SOLE_Z + 0.05), l_foot_yaw=16.0, l_foot_pitch=28.0,
        r_foot=v3(-0.46, -0.14, FOOT_SOLE_Z), r_foot_yaw=-34.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.54, -0.12, 0.94), blade_dir=safe_norm(v3(-0.68, 0.62, -0.38)),
        hilt_palm_hint=v3(0.65, 0.35, -0.65),
        l_hand_pos=v3(0.12, -0.42, 1.06), l_hand_grip=safe_norm(v3(0.1, -0.8, 0.6)), l_hand_palm=v3(-0.5, -0.7, -0.5),
        l_fingers="relaxed",
    )
    dr_plant = make_pose(
        hips_pos=v3(-0.10, -0.02, 0.84), hips_rot=(10.0, -18.0, -8.0), spine_rot=(10.0, 6.0, -6.0),
        head_rot=(2.0, 0.0, 2.0),
        l_foot=v3(0.18, -0.20, FOOT_SOLE_Z), l_foot_yaw=12.0, l_foot_pitch=8.0,
        r_foot=v3(-0.32, 0.06, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.30, -0.30, 1.06), blade_dir=safe_norm(v3(0.14, -0.86, 0.48)),
        hilt_palm_hint=v3(0.65, 0.35, -0.55),
        l_hand_pos=v3(0.16, -0.36, 1.10), l_hand_grip=safe_norm(v3(0.1, -0.8, 0.6)), l_hand_palm=v3(-0.5, -0.6, -0.5),
        l_fingers="relaxed",
    )
    frames, _, fs = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, dr_push, "smooth", 0.0),
            (13, dr_glide, "smooth", 0.08),
            (21, dr_plant, "smooth", 0.0),
            (36, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_dodge_r", frames, loop=False, apex_sec=0.22, footsteps=[0.10, 0.35])

    # --- 19-22: FORCE POWERS (Expressive Star Wars Cinema Silhouettes!) ---
    # 19. jedi_force_push_charge (Coiled loop while charging R2)
    fp_coil = make_pose(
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
    def fp_charge_micro(sp, fr, tot):
        ph = 2.0 * math.pi * (fr / max(1, tot))
        s = dict(sp)
        s.pop("_override_r_R", None)
        s.pop("_override_l_R", None)
        s["hips_pos"] = sp["hips_pos"] + v3(0.0, 0.008 * math.sin(ph), 0.012 * math.sin(ph))
        s["l_hand_pos"] = sp["l_hand_pos"] + v3(0.01 * math.cos(2 * ph), 0.018 * math.sin(ph), 0.014 * math.sin(2 * ph))
        return s

    frames, _, _ = build_keyframed_clip(
        rig, [(0, fp_coil, "linear", 0.0), (48, fp_coil, "linear", 0.0)],
        loop=True, enable_robe=True, ground_mode="min_floor", micro_fn=fp_charge_micro,
    )
    register("jedi_force_push_charge", frames, loop=True)

    # 20. jedi_force_push_release (5-frame gathering tuck -> explosive open-palm thrust -> recoil settle, 44f / 0.73s)
    fp_gather = make_pose(**{
        **fp_coil,
        "hips_pos": v3(0.03, 0.07, 0.85),
        "hips_rot": (12.0, 28.0, 3.0),
        "spine_rot": (10.0, 26.0, 2.0),
        "l_hand_pos": v3(0.24, -0.10, 1.30),
        "hilt_pos": v3(-0.44, 0.12, 0.94),
        "shrug": 0.34,
    })
    fp_blast = make_pose(
        hips_pos=v3(-0.02, -0.10, 0.85),
        hips_rot=(16.0, -18.0, -3.0),
        spine_rot=(14.0, -22.0, -2.0),
        head_rot=(0.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.40, FOOT_SOLE_Z), l_foot_yaw=8.0,
        r_foot=v3(-0.22, 0.26, FOOT_SOLE_Z), r_foot_yaw=-30.0, r_foot_pitch=24.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.46, 0.16, 0.94),
        blade_dir=safe_norm(v3(-0.56, 0.74, -0.38)),
        hilt_palm_hint=v3(0.70, 0.30, -0.65),
        r_elbow_pole=v3(-0.70, 0.65, 0.15),
        # Left arm punches straight forward with WIDE OPEN SPLAYED PALM perpendicular to -Y!
        l_hand_pos=v3(0.06, -0.72, 1.34),
        l_hand_grip=RIGHT.copy(),
        l_hand_palm=safe_norm(v3(0.0, -0.99, 0.14)),
        l_elbow_pole=v3(0.75, 0.45, -0.45),
        l_fingers="force_open",
        shrug=0.34,
    )
    fp_recoil = make_pose(**{
        **fp_blast,
        "hips_pos": v3(-0.02, -0.05, 0.88),
        "hips_rot": (12.0, -14.0, -2.0),
        "spine_rot": (10.0, -16.0, -1.0),
        "r_foot_pitch": 12.0,
        "l_hand_pos": v3(0.09, -0.68, 1.42),
    })
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, fp_coil, "linear", 0.0),
            (5, fp_gather, "smooth", 0.0),
            (12, fp_blast, "smooth", 0.12),
            (24, fp_recoil, "overshoot", 0.0),
            (44, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor", wind_back=24.0,
    )
    register("jedi_force_push_release", frames, loop=False, apex_sec=0.20, footsteps=[0.18])

    # 21. jedi_force_pull (Expressive reach -> telekinetic snare -> braced two-phase yank, 46f / 0.77s)
    fpl_reach = make_pose(
        hips_pos=v3(0.0, -0.09, 0.90),
        hips_rot=(12.0, -14.0, 0.0),
        spine_rot=(14.0, -18.0, 0.0),
        head_rot=(0.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.32, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.22, 0.22, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.36, -0.08, 1.02),
        blade_dir=safe_norm(v3(-0.30, -0.50, -0.80)),
        hilt_palm_hint=v3(0.75, 0.35, -0.55),
        l_hand_pos=v3(0.10, -0.74, 1.42),
        l_hand_grip=safe_norm(v3(-0.7, 0.0, 0.7)),
        l_hand_palm=safe_norm(v3(-0.2, -0.95, -0.25)),
        l_elbow_pole=v3(0.70, 0.45, -0.55),
        l_fingers="force_open",
        shrug=0.32,
    )
    fpl_lock = make_pose(**{
        **fpl_reach,
        "hips_pos": v3(0.01, -0.03, 0.88),
        "hips_rot": (10.0, -4.0, 1.0),
        "spine_rot": (10.0, -6.0, 1.0),
        "l_hand_pos": v3(0.14, -0.64, 1.38),
        "l_fingers": "force_claw",
    })
    fpl_yank = make_pose(
        hips_pos=v3(0.02, 0.09, 0.84),
        hips_rot=(4.0, 34.0, 4.0),
        spine_rot=(-5.0, 28.0, 3.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.30, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-30.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.32, 0.04, 1.08),
        blade_dir=safe_norm(v3(0.06, -0.98, 0.12)),
        hilt_palm_hint=v3(0.90, 0.10, -0.40),
        l_hand_pos=v3(0.34, 0.10, 1.24),
        l_hand_grip=safe_norm(v3(-0.5, 0.4, 0.7)),
        l_hand_palm=safe_norm(v3(-0.3, 0.85, 0.40)),
        l_elbow_pole=v3(0.65, 0.75, -0.15),
        l_fingers="force_claw",
        shrug=0.30,
    )
    fpl_brace = make_pose(**{
        **fpl_yank,
        "hips_pos": v3(0.02, 0.06, 0.87),
        "hips_rot": (5.0, 26.0, 2.0),
        "spine_rot": (-1.0, 20.0, 2.0),
        "l_hand_pos": v3(0.30, 0.04, 1.26),
    })
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (10, fpl_reach, "smooth", 0.0),
            (15, fpl_lock, "smooth", 0.0),
            (23, fpl_yank, "smooth", 0.12),
            (31, fpl_brace, "overshoot", 0.0),
            (46, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_force_pull", frames, loop=False, apex_sec=0.38, footsteps=[0.35])

    # 22. jedi_force_grab_hold (Telekinetic grip loop while player steers suspended trooper!)
    fg_base = make_pose(
        hips_pos=v3(0.0, 0.0, 0.92),
        hips_rot=(6.0, -14.0, 0.0),
        spine_rot=(6.0, -12.0, 0.0),
        head_rot=(-2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.24, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.24, 0.22, FOOT_SOLE_Z), r_foot_yaw=-28.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.38, -0.12, 0.96),
        blade_dir=safe_norm(v3(-0.46, 0.62, -0.64)),
        hilt_palm_hint=v3(0.72, 0.30, -0.60),
        l_hand_pos=v3(0.14, -0.64, 1.48),
        l_hand_grip=safe_norm(v3(-0.82, 0.12, 0.55)),
        l_hand_palm=safe_norm(v3(-0.18, -0.82, -0.54)),
        l_elbow_pole=v3(0.68, 0.45, -0.58),
        l_fingers="force_claw",
        shrug=0.30,
    )
    def fg_micro(sp, fr, tot):
        ph = 2.0 * math.pi * (fr / max(1, tot))
        s = dict(sp)
        s.pop("_override_r_R", None)
        s.pop("_override_l_R", None)
        s["l_hand_pos"] = sp["l_hand_pos"] + v3(0.045 * math.sin(ph), 0.025 * math.cos(2 * ph), 0.032 * math.sin(2 * ph))
        s["spine_rot"] = (sp["spine_rot"][0] + 1.5 * math.sin(ph), sp["spine_rot"][1] + 3.5 * math.sin(ph), 0.0)
        return s

    frames, _, _ = build_keyframed_clip(
        rig, [(0, fg_base, "linear", 0.0), (60, fg_base, "linear", 0.0)],
        loop=True, enable_robe=True, ground_mode="min_floor", micro_fn=fg_micro,
    )
    register("jedi_force_grab_hold", frames, loop=True)

    # --- 23-27: JUMP & REACTIONS ---
    # 23. jedi_jump_launch (Deep Force-jump compression -> toe drive -> explosive upward launch, 22f / 0.37s)
    jl_crouch = make_pose(
        hips_pos=v3(0.0, 0.04, 0.68), hips_rot=(24.0, -8.0, 0.0), spine_rot=(22.0, -4.0, 0.0),
        head_rot=(-8.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.18, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=16.0,
        r_foot=v3(-0.20, 0.14, FOOT_SOLE_Z), r_foot_yaw=-16.0, r_foot_pitch=18.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.34, 0.12, 0.82), blade_dir=safe_norm(v3(-0.40, 0.84, -0.36)),
        hilt_palm_hint=v3(0.7, 0.3, -0.6),
        l_hand_pos=v3(0.28, 0.14, 0.86), l_hand_grip=safe_norm(v3(0.3, 0.6, -0.7)), l_hand_palm=v3(-0.6, 0.2, -0.7),
        l_fingers="relaxed",
    )
    jl_drive = make_pose(
        hips_pos=v3(0.0, -0.01, 0.98), hips_rot=(6.0, -9.0, 0.0), spine_rot=(4.0, -5.0, 0.0),
        head_rot=(-7.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.22, FOOT_SOLE_Z + 0.08), l_foot_yaw=10.0, l_foot_pitch=46.0, toe_flat=False,
        r_foot=v3(-0.20, 0.18, FOOT_SOLE_Z + 0.04), r_foot_yaw=-15.0, r_foot_pitch=48.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.36, -0.06, 1.24), blade_dir=safe_norm(v3(-0.44, 0.72, 0.24)),
        hilt_palm_hint=v3(0.68, 0.32, -0.62),
        l_hand_pos=v3(0.28, -0.18, 1.32), l_hand_grip=safe_norm(v3(0.2, -0.4, 0.9)), l_hand_palm=v3(-0.6, -0.2, -0.7),
        l_fingers="relaxed", shrug=0.32,
    )
    jl_spring = make_pose(
        hips_pos=v3(0.0, -0.04, 1.14), hips_rot=(-8.0, -10.0, 0.0), spine_rot=(-10.0, -6.0, 0.0),
        head_rot=(-6.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.30, 0.44), l_foot_yaw=10.0, l_foot_pitch=44.0, toe_flat=False,
        r_foot=v3(-0.20, 0.24, 0.26), r_foot_yaw=-14.0, r_foot_pitch=52.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.38, -0.22, 1.56), blade_dir=safe_norm(v3(-0.46, 0.56, 0.68)),
        hilt_palm_hint=v3(0.65, 0.35, -0.65),
        l_hand_pos=v3(0.28, -0.38, 1.66), l_hand_grip=safe_norm(v3(0.2, -0.4, 0.9)), l_hand_palm=v3(-0.6, -0.3, -0.7),
        l_fingers="relaxed", shrug=0.38,
    )
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (7, jl_crouch, "smooth", 0.0),
            (13, jl_drive, "smooth", 0.0),
            (22, jl_spring, "ease_out", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="airborne", air_updraft=14.0,
    )
    register("jedi_jump_launch", frames, loop=False, apex_sec=0.28, footsteps=[0.12])

    # 24. jedi_jump_air (Retargeted Falling Idle.fbx + athletic Force midair saber poise!)
    mc_fall = mixamo.load_retargeted("Falling Idle.fbx", target_frames=42, yaw_offset_deg=26.0, loop=True)
    frames, _, _ = layer_upper_body_on_mocap(
        rig, mc_fall,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (12.0, -8.0, 0.0),
            "spine_blend": 0.55,
            "head_rot": (6.0, 0.0, 0.0),
            "arm_mode": "saber_1h",
            "hilt_pos": v3(-0.42, -0.14, 1.24 + 0.04 * math.sin(ph)),
            "blade_dir": safe_norm(v3(-0.45, 0.68, 0.56)),
            "hilt_palm_hint": v3(0.65, 0.35, -0.65),
            "l_hand_pos": v3(0.38, -0.32, 1.38 - 0.04 * math.sin(ph)),
            "l_hand_grip": safe_norm(v3(0.3, -0.6, 0.7)),
            "l_hand_palm": v3(-0.5, -0.5, -0.7),
            "r_fingers": "grip_saber",
            "l_fingers": "relaxed",
        },
        enable_robe=True, ground_mode="airborne", air_updraft=30.0,
    )
    register("jedi_jump_air", frames, loop=True)

    # 25. jedi_jump_land (Deep Jedi crouch absorption -> elastic rebound -> poised rise, 32f / 0.53s)
    jld_touch = make_pose(
        hips_pos=v3(0.0, -0.02, 0.88), hips_rot=(12.0, -10.0, 0.0), spine_rot=(12.0, -6.0, 0.0),
        l_foot=v3(0.22, -0.24, FOOT_SOLE_Z), l_foot_yaw=12.0, l_foot_pitch=16.0,
        r_foot=v3(-0.22, 0.18, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=20.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.40, -0.10, 1.12), blade_dir=safe_norm(v3(-0.48, 0.72, -0.48)),
        hilt_palm_hint=v3(0.7, 0.3, -0.6),
        l_hand_pos=v3(0.32, -0.32, 1.06), l_hand_grip=safe_norm(v3(0.2, -0.7, -0.6)), l_hand_palm=DOWN.copy(),
        l_fingers="relaxed",
    )
    jld_absorb = make_pose(
        hips_pos=v3(0.0, -0.04, 0.61), hips_rot=(28.0, -12.0, 0.0), spine_rot=(26.0, -8.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.24, -0.28, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.24, 0.22, FOOT_SOLE_Z), r_foot_yaw=-24.0, r_foot_pitch=24.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.44, 0.10, 0.74), blade_dir=safe_norm(v3(-0.50, 0.82, -0.28)),
        hilt_palm_hint=v3(0.7, 0.3, -0.6),
        l_hand_pos=v3(0.20, -0.46, 0.36), l_hand_grip=safe_norm(v3(0.2, -0.8, -0.5)), l_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.75, 0.55, 0.35),
        l_fingers="force_open",
    )
    jld_rebound = make_pose(
        hips_pos=v3(0.0, -0.03, 0.74), hips_rot=(18.0, -12.0, 0.0), spine_rot=(16.0, -4.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.22, -0.26, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.20, FOOT_SOLE_Z), r_foot_yaw=-26.0, r_foot_pitch=12.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.28, -0.18, 0.94), blade_dir=safe_norm(v3(-0.08, -0.88, 0.46)),
        hilt_palm_hint=v3(0.68, 0.32, -0.55),
        l_hand_pos=v3(0.22, -0.36, 0.78), l_hand_grip=safe_norm(v3(0.2, -0.8, 0.4)), l_hand_palm=v3(-0.5, -0.5, -0.7),
        l_elbow_pole=v3(0.75, 0.55, -0.15),
        l_fingers="relaxed",
    )
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, jld_touch, "linear", 0.0),
            (7, jld_absorb, "smooth", 0.0),
            (15, jld_rebound, "smooth", 0.0),
            (32, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_jump_land", frames, loop=False, apex_sec=0.12, footsteps=[0.05])

    # 26. jedi_hit_react (Sharp impact jolt -> delayed stagger catch-step -> gritty recovery, 30f / 0.50s)
    hr_jolt = make_pose(
        hips_pos=v3(-0.04, 0.09, 0.88), hips_rot=(-10.0, -26.0, -6.0), spine_rot=(-18.0, -20.0, -8.0),
        head_rot=(-18.0, -14.0, -10.0),
        l_foot=v3(0.20, -0.22, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.24, 0.26, FOOT_SOLE_Z), r_foot_yaw=-30.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.34, -0.22, 1.18), blade_dir=safe_norm(v3(-0.38, -0.56, 0.74)),
        hilt_palm_hint=v3(0.6, 0.5, -0.6),
        l_hand_pos=v3(0.32, -0.28, 1.28), l_hand_grip=safe_norm(v3(0.2, -0.6, 0.7)), l_hand_palm=v3(-0.5, -0.6, -0.5),
        l_fingers="relaxed",
    )
    hr_stagger = make_pose(
        hips_pos=v3(-0.03, 0.11, 0.84), hips_rot=(-4.0, -20.0, -4.0), spine_rot=(-6.0, -12.0, -4.0),
        head_rot=(-8.0, -6.0, -4.0),
        l_foot=v3(0.20, -0.22, FOOT_SOLE_Z), l_foot_yaw=14.0, l_foot_pitch=8.0,
        r_foot=v3(-0.26, 0.30, FOOT_SOLE_Z), r_foot_yaw=-32.0,
        arm_mode="saber_1h",
        hilt_pos=v3(-0.28, -0.28, 1.08), blade_dir=safe_norm(v3(-0.10, -0.78, 0.62)),
        hilt_palm_hint=v3(0.62, 0.45, -0.55),
        l_hand_pos=v3(0.22, -0.34, 1.14), l_hand_grip=safe_norm(v3(0.2, -0.7, 0.6)), l_hand_palm=v3(-0.5, -0.5, -0.6),
        l_fingers="relaxed",
    )
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (6, hr_jolt, "snap_attack", 0.0),
            (14, hr_stagger, "smooth", 0.0),
            (30, ready, "smoother", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="min_floor",
    )
    register("jedi_hit_react", frames, loop=False, apex_sec=0.10, footsteps=[0.22])

    # 27. jedi_death (Cinematic Order 66 collapse to knees then floor!)
    jd_hit = make_pose(
        hips_pos=v3(0.0, 0.06, 0.88), hips_rot=(-14.0, -18.0, -4.0), spine_rot=(-22.0, -14.0, -6.0),
        head_rot=(-24.0, -10.0, -8.0), head_world_lock=False,
        l_foot=v3(0.20, -0.18, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.20, FOOT_SOLE_Z), r_foot_yaw=-24.0,
        arm_mode="free",
        r_hand_pos=v3(-0.38, -0.14, 1.14), r_hand_grip=safe_norm(v3(-0.4, -0.5, 0.7)), r_hand_palm=LEFT.copy(),
        l_hand_pos=v3(0.32, -0.20, 1.24), l_hand_grip=safe_norm(v3(0.3, -0.5, 0.8)), l_hand_palm=RIGHT.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    jd_knees = make_pose(
        hips_pos=v3(0.02, 0.14, 0.50), hips_rot=(20.0, 12.0, 10.0), spine_rot=(26.0, 14.0, 12.0),
        head_rot=(28.0, 16.0, 14.0), head_world_lock=False,
        l_foot=v3(0.20, 0.34, FOOT_SOLE_Z + 0.04), l_foot_yaw=14.0, l_foot_pitch=60.0, toe_flat=False,
        r_foot=v3(-0.20, 0.38, FOOT_SOLE_Z + 0.04), r_foot_yaw=-14.0, r_foot_pitch=62.0,
        arm_mode="free",
        r_hand_pos=v3(-0.36, -0.16, 0.42), r_hand_grip=safe_norm(v3(-0.2, -0.8, -0.5)), r_hand_palm=DOWN.copy(),
        l_hand_pos=v3(0.28, -0.26, 0.32), l_hand_grip=safe_norm(v3(0.2, -0.8, -0.5)), l_hand_palm=DOWN.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    jd_floor = make_pose(
        hips_pos=v3(0.06, 0.18, 0.14),
        hips_rot=(0.0, 22.0, 0.0),
        body_roll_pitch=82.0,
        body_roll_side=24.0,
        body_roll_pivot=v3(0.06, 0.18, 0.14),
        spine_rot=(8.0, 10.0, 8.0),
        head_rot=(12.0, 28.0, 18.0), head_world_lock=False,
        l_foot=v3(0.20, 0.16, -0.68), l_foot_yaw=18.0, l_foot_pitch=25.0, toe_flat=False,
        r_foot=v3(-0.18, 0.08, -0.74), r_foot_yaw=-20.0, r_foot_pitch=20.0,
        arm_mode="free",
        r_hand_pos=v3(-0.48, -0.24, 0.34), r_hand_grip=safe_norm(v3(-0.4, -0.7, 0.5)), r_hand_palm=UP.copy(),
        l_hand_pos=v3(0.46, -0.14, 0.44), l_hand_grip=safe_norm(v3(0.5, -0.6, 0.6)), l_hand_palm=DOWN.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    jd_settle = make_pose(**{**jd_floor, "hips_pos": v3(0.06, 0.18, 0.12), "body_roll_pitch": 86.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, ready, "linear", 0.0),
            (12, jd_hit, "snap_attack", 0.0),
            (32, jd_knees, "ease_in", 0.0),
            (58, jd_floor, "ease_out", 0.0),
            (72, jd_settle, "smooth", 0.0),
        ],
        loop=False, enable_robe=True, ground_mode="body_floor",
    )
    register("jedi_death", frames, loop=False, apex_sec=0.80)

    return clips, meta


# ---------------------------------------------------------------------------
# CLONE TROOPER 29 CLIPS (The Division Tactical Cover + Battlefront Combat!)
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


def build_all_trooper_clips(rig: RigInfo, mixamo: MixamoCache) -> Tuple[Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]], Dict[str, dict]]:
    clips: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]] = {}
    meta: Dict[str, dict] = {}
    t_aim = trooper_aim_pose()
    t_idle = trooper_low_ready_pose()

    def register(name, frames, loop, hit_window=None, apex_sec=None, footsteps=None):
        fc = len(frames) - 1
        clips[name] = frames
        meta[name] = {
            "duration_sec": round(fc / FPS, 4),
            "frame_count": fc,
            "fps": FPS,
            "loop": loop,
            "hit_window": hit_window,
            "apex_sec": apex_sec,
            "footsteps_sec": footsteps or [],
        }

    # --- 1-9: LOCOMOTION & COMBAT RIFLE STANCE ---
    # 1. trooper_idle_rifle (Retargeted Idle.fbx + tactical DC-15S low-ready + vigilant head scan)
    mc_idle = mixamo.load_retargeted("Idle.fbx", target_frames=118, loop=True)
    frames, _, _ = layer_upper_body_on_mocap(
        rig, mc_idle,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (5.0 + 1.2 * math.sin(ph), -16.0 + 2.0 * math.sin(ph), 0.0),
            "spine_blend": 0.65,
            "head_rot": (1.0, 10.0 * math.sin(ph), 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.18, -0.24, 1.18 + 0.012 * math.sin(ph)),
            "rifle_dir": safe_norm(v3(0.32 + 0.04 * math.sin(ph), -0.85, -0.41)),
            "r_elbow_pole": v3(-0.72, 0.50, -0.48),
            "l_elbow_pole": v3(0.50, 0.40, -0.76),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_idle_rifle", frames, loop=True)

    # 2. trooper_aim_idle (Rock-steady bladed cheek-weld ADS breathing loop!)
    def aim_micro(sp, fr, tot):
        ph = 2.0 * math.pi * (fr / max(1, tot))
        s = dict(sp)
        s.pop("_override_r_R", None)
        s.pop("_override_l_R", None)
        s["hips_pos"] = sp["hips_pos"] + v3(0.0, 0.0, 0.006 * math.sin(ph))
        s["rifle_pos"] = sp["rifle_pos"] + v3(0.0, 0.0, 0.007 * math.sin(ph))
        return s

    frames, _, _ = build_keyframed_clip(
        rig, [(0, t_aim, "linear", 0.0), (90, t_aim, "linear", 0.0)],
        loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
    )
    register("trooper_aim_idle", frames, loop=True)

    # 3. trooper_walk (Mixamo Walking + ready DC-15S combat patrol)
    mc_walk = mixamo.load_retargeted("Walking.fbx", target_frames=62, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_walk,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (8.0, -14.0 + 3.0 * math.sin(ph), 0.0),
            "spine_blend": 0.65,
            "head_rot": (2.0, 0.0, -3.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.15 + 0.015 * math.sin(ph), -0.26, 1.28 + 0.014 * math.cos(2 * ph)),
            "rifle_dir": safe_norm(v3(0.08 + 0.03 * math.sin(ph), -0.97, -0.22)),
            "r_elbow_pole": v3(-0.68, 0.45, -0.58),
            "l_elbow_pole": v3(0.38, 0.35, -0.85),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_walk", frames, loop=True, footsteps=fs)

    # 4. trooper_run (Mixamo Running + Battlefront cross-chest combat jog)
    mc_run = mixamo.load_retargeted("Running.fbx", target_frames=42, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_run,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (16.0, -10.0 + 6.0 * math.sin(ph), 0.0),
            "spine_blend": 0.55,
            "head_rot": (2.0, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.18 + 0.03 * math.sin(ph), -0.26 + 0.02 * math.cos(ph), 1.18 + 0.025 * math.cos(2 * ph)),
            "rifle_dir": safe_norm(v3(0.46 + 0.06 * math.sin(ph), -0.84, -0.26)),
            "r_elbow_pole": v3(-0.75, 0.50, -0.45),
            "l_elbow_pole": v3(0.55, 0.45, -0.70),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        spine_lean_pitch=8.0, enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_run", frames, loop=True, footsteps=fs)

    # 5. trooper_sprint (High-cadence Mixamo Running + tight high-port tactical sprint)
    mc_sprint = mixamo.load_retargeted("Running.fbx", target_frames=34, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sprint,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (22.0, -6.0 + 8.0 * math.sin(ph), 0.0),
            "spine_blend": 0.55,
            "head_rot": (0.0, 0.0, 0.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.16 + 0.04 * math.sin(ph), -0.26 + 0.03 * math.cos(ph), 1.16 + 0.03 * math.cos(2 * ph)),
            "rifle_dir": safe_norm(v3(0.68 + 0.07 * math.sin(ph), -0.68, 0.24)),
            "r_elbow_pole": v3(-0.78, 0.48, -0.40),
            "l_elbow_pole": v3(0.68, 0.45, -0.58),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        spine_lean_pitch=14.0, enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_sprint", frames, loop=True, footsteps=fs)

    # 6. trooper_strafe_l (Mixamo Left Strafe + steady ADS DC-15S aimed forward!)
    mc_sl = mixamo.load_retargeted("Left Strafe Walking.fbx", target_frames=74, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sl,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (10.0, -20.0, 4.0),
            "spine_blend": 0.80,
            "head_rot": (3.0, 0.0, -5.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.14, -0.27, 1.36 + 0.012 * math.cos(2 * ph)),
            "rifle_dir": FWD.copy(),
            "r_elbow_pole": v3(-0.62, 0.45, -0.64),
            "l_elbow_pole": v3(0.32, 0.35, -0.88),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_strafe_l", frames, loop=True, footsteps=fs)

    # 7. trooper_strafe_r (Mixamo Right Strafe + steady ADS DC-15S aimed forward!)
    mc_sr = mixamo.load_retargeted("Right Strafe Walking.fbx", target_frames=74, loop=True)
    frames, _, fs = layer_upper_body_on_mocap(
        rig, mc_sr,
        upper_fn=lambda ph, hp, wr: {
            "target_spine2_rot": (10.0, -22.0, -4.0),
            "spine_blend": 0.80,
            "head_rot": (3.0, 0.0, -5.0),
            "arm_mode": "rifle_2h",
            "rifle_pos": v3(-0.14, -0.27, 1.36 + 0.012 * math.cos(2 * ph)),
            "rifle_dir": FWD.copy(),
            "r_elbow_pole": v3(-0.62, 0.45, -0.64),
            "l_elbow_pole": v3(0.32, 0.35, -0.88),
            "r_fingers": "grip_rifle_r",
            "l_fingers": "grip_rifle_l",
        },
        enable_robe=False, ground_mode="cycle_shift",
    )
    register("trooper_strafe_r", frames, loop=True, footsteps=fs)

    # 8. trooper_crouch_idle (Deep tactical combat crouch, DC-15S shouldered forward!)
    tc_idle = make_pose(
        hips_pos=v3(0.0, 0.04, 0.60),
        hips_rot=(16.0, -22.0, 0.0),
        spine_rot=(14.0, -6.0, 0.0),
        head_rot=(4.0, 0.0, -6.0),
        l_foot=v3(0.22, -0.32, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.24, 0.26, FOOT_SOLE_Z), r_foot_yaw=-26.0, r_foot_pitch=34.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.14, -0.28, 1.00),
        rifle_dir=FWD.copy(),
        r_elbow_pole=v3(-0.62, 0.45, -0.64),
        l_elbow_pole=v3(0.32, 0.35, -0.88),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )
    frames, _, _ = build_keyframed_clip(
        rig, [(0, tc_idle, "linear", 0.0), (90, tc_idle, "linear", 0.0)],
        loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
    )
    register("trooper_crouch_idle", frames, loop=True)

    # 9. trooper_crouch_walk (Compact tactical duck-walk with alternating grounded steps!)
    cw_frames: List[Tuple[Vector, Dict[str, Matrix]]] = []
    cw_n = 56
    for fr in range(cw_n + 1):
        ph = 2.0 * math.pi * (fr / cw_n)
        # Left foot strides forward on sin(ph)>0, right foot opposite phase
        l_y = -0.08 - 0.24 * math.cos(ph)
        l_z = FOOT_SOLE_Z + max(0.0, math.sin(ph)) * 0.11
        l_pitch = max(0.0, -math.cos(ph)) * 24.0
        r_y = -0.08 + 0.24 * math.cos(ph)
        r_z = FOOT_SOLE_Z + max(0.0, -math.sin(ph)) * 0.11
        r_pitch = max(0.0, math.cos(ph)) * 24.0
        h_z = 0.62 + 0.032 * abs(math.sin(ph))
        h_x = 0.045 * math.sin(ph)
        spec = make_pose(
            hips_pos=v3(h_x, 0.02, h_z),
            hips_rot=(18.0, -18.0 + 5.0 * math.cos(ph), 2.5 * math.sin(ph)),
            spine_rot=(16.0, -6.0 - 4.0 * math.cos(ph), -2.0 * math.sin(ph)),
            head_rot=(4.0, 0.0, -5.0),
            l_foot=v3(0.20, l_y, l_z), l_foot_yaw=10.0, l_foot_pitch=l_pitch,
            r_foot=v3(-0.20, r_y, r_z), r_foot_yaw=-16.0, r_foot_pitch=r_pitch,
            arm_mode="rifle_2h",
            rifle_pos=v3(-0.14 + h_x * 0.4, -0.30, h_z + 0.40),
            rifle_dir=FWD.copy(),
            r_elbow_pole=v3(-0.62, 0.45, -0.64),
            l_elbow_pole=v3(0.32, 0.35, -0.88),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        cw_frames.append(solve_pose_spec(rig, spec))
    cw_frames[-1] = (cw_frames[0][0].copy(), {k: v.copy() for k, v in cw_frames[0][1].items()})
    simulate_robe_bones(rig, cw_frames, loop=True, enable_robe=False)
    _, fs = ground_clip_feet(rig, cw_frames, mode="min_floor")
    register("trooper_crouch_walk", cw_frames, loop=True, footsteps=fs)

    # --- 10-18: DIVISION-STYLE TACTICAL COVER (9 CLIPS) ---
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

    # 10 & 11: trooper_cover_low_idle_l / r
    for side_c, cname in (("L", "trooper_cover_low_idle_l"), ("R", "trooper_cover_low_idle_r")):
        base_c = make_cover_low_pose(side_c)
        frames, _, _ = build_keyframed_clip(
            rig, [(0, base_c, "linear", 0.0), (90, base_c, "linear", 0.0)],
            loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
        )
        register(cname, frames, loop=True)

    # 12 & 13: trooper_cover_low_move_l / r
    for side_c, cname in (("L", "trooper_cover_low_move_l"), ("R", "trooper_cover_low_move_r")):
        mv_frames = []
        mv_n = 52
        for fr in range(mv_n + 1):
            ph = 2.0 * math.pi * (fr / mv_n)
            mv_frames.append(solve_pose_spec(rig, make_cover_low_pose(side_c, step_phase=ph)))
        mv_frames[-1] = (mv_frames[0][0].copy(), {k: v.copy() for k, v in mv_frames[0][1].items()})
        simulate_robe_bones(rig, mv_frames, loop=True, enable_robe=False)
        _, fs = ground_clip_feet(rig, mv_frames, mode="min_floor")
        register(cname, mv_frames, loop=True, footsteps=fs)

    # 14 & 15: trooper_cover_high_idle_l / r (Standing flush to tall pillar, vertical-ready DC-15S!)
    for side_c, cname in (("L", "trooper_cover_high_idle_l"), ("R", "trooper_cover_high_idle_r")):
        s = 1.0 if side_c == "L" else -1.0
        ch_pose = make_pose(
            hips_pos=v3(0.0, 0.08, 0.94),
            hips_rot=(4.0, 74.0 * s, 0.0),
            spine_rot=(6.0, 10.0 * s, 0.0),
            head_rot=(2.0, 56.0 * s, 0.0),
            l_foot=v3(0.20, -0.14 if s > 0 else 0.14, FOOT_SOLE_Z), l_foot_yaw=66.0 * s,
            r_foot=v3(-0.20, 0.14 if s > 0 else -0.14, FOOT_SOLE_Z), r_foot_yaw=76.0 * s,
            arm_mode="rifle_2h",
            rifle_pos=v3(0.08 * s - 0.06, -0.20, 1.16),
            rifle_dir=safe_norm(v3(0.32 * s, -0.35, 0.88)),  # Muzzle up-safe tight against chest/pillar!
            rifle_up=safe_norm(v3(-0.3 * s, -0.95, 0.0)),
            r_elbow_pole=v3(-0.65, 0.65, -0.40),
            l_elbow_pole=v3(0.65, 0.65, -0.40),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        frames, _, _ = build_keyframed_clip(
            rig, [(0, ch_pose, "linear", 0.0), (90, ch_pose, "linear", 0.0)],
            loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
        )
        register(cname, frames, loop=True)

    # 16 & 17: trooper_cover_peek_aim_l / r (Dramatic tactical lean-out ADS around pillar edge!)
    for side_c, cname in (("L", "trooper_cover_peek_aim_l"), ("R", "trooper_cover_peek_aim_r")):
        s = 1.0 if side_c == "L" else -1.0
        pk_pose = make_pose(
            hips_pos=v3(0.20 * s, -0.06, 0.88),
            hips_rot=(8.0, -18.0, 10.0 * s),
            spine_rot=(10.0, -8.0, 22.0 * s),
            head_rot=(4.0, 0.0, 14.0 * s),
            l_foot=v3(0.36 if s > 0 else 0.14, -0.22, FOOT_SOLE_Z), l_foot_yaw=18.0,
            r_foot=v3(-0.14 if s > 0 else -0.36, 0.18, FOOT_SOLE_Z), r_foot_yaw=-24.0,
            arm_mode="rifle_2h",
            rifle_pos=v3(0.28 * s - 0.08, -0.30, 1.32),
            rifle_dir=FWD.copy(),
            rifle_up=safe_norm(v3(0.30 * s, 0.0, 0.95)),  # Cant rifle slightly matching lean!
            r_elbow_pole=v3(-0.62, 0.45, -0.64),
            l_elbow_pole=v3(0.35, 0.35, -0.86),
            r_fingers="grip_rifle_r",
            l_fingers="grip_rifle_l",
        )
        frames, _, _ = build_keyframed_clip(
            rig, [(0, pk_pose, "linear", 0.0), (60, pk_pose, "linear", 0.0)],
            loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
        )
        register(cname, frames, loop=True)

    # 18. trooper_cover_peek_top (Pop-up ADS firing over waist-high cover barrier!)
    pk_top = make_pose(
        hips_pos=v3(0.0, -0.06, 0.84),
        hips_rot=(14.0, -20.0, 0.0),
        spine_rot=(14.0, -6.0, 0.0),
        head_rot=(4.0, 0.0, -6.0),
        l_foot=v3(0.20, -0.28, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-28.0, r_foot_pitch=16.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.14, -0.32, 1.28),
        rifle_dir=safe_norm(v3(0.0, -0.99, -0.08)),
        r_elbow_pole=v3(-0.62, 0.45, -0.64),
        l_elbow_pole=v3(0.32, 0.35, -0.88),
        r_fingers="grip_rifle_r",
        l_fingers="grip_rifle_l",
    )
    frames, _, _ = build_keyframed_clip(
        rig, [(0, pk_top, "linear", 0.0), (60, pk_top, "linear", 0.0)],
        loop=True, enable_robe=False, ground_mode="min_floor", micro_fn=aim_micro,
    )
    register("trooper_cover_peek_top", frames, loop=True)

    # --- 19-24: VAULT, 2M CLIMB, BATTLEFRONT COMBAT ROLLS (6 CLIPS) ---
    # 19. trooper_vault_low (6 flowing keyframes over 1.0m low cover, 50f / 0.83s)
    vl_plant = make_pose(
        hips_pos=v3(0.0, -0.06, 0.84), hips_rot=(22.0, -14.0, 0.0), spine_rot=(24.0, -8.0, 0.0),
        head_rot=(6.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.22, FOOT_SOLE_Z), l_foot_yaw=10.0, l_foot_pitch=24.0,
        r_foot=v3(-0.20, 0.22, FOOT_SOLE_Z), r_foot_yaw=-14.0, r_foot_pitch=30.0,
        arm_mode="free",
        l_hand_pos=v3(0.24, -0.40, 1.02), l_hand_grip=FWD.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.34, -0.14, 0.98), r_hand_grip=safe_norm(v3(0.0, -0.85, -0.52)), r_hand_palm=LEFT.copy(),
        l_elbow_pole=v3(0.75, 0.55, 0.25), r_elbow_pole=v3(-0.75, 0.55, -0.35),
        r_fingers="grip_rifle_r", l_fingers="grab_ledge",
    )
    vl_compress = make_pose(
        hips_pos=v3(-0.06, -0.06, 1.12), hips_rot=(28.0, 12.0, -20.0), spine_rot=(22.0, 6.0, -10.0),
        head_rot=(8.0, 0.0, 0.0),
        l_foot=v3(0.06, 0.12, 0.42), l_foot_yaw=-4.0, l_foot_pitch=46.0, toe_flat=False,
        r_foot=v3(-0.32, 0.06, 0.54), r_foot_yaw=-18.0, r_foot_pitch=48.0,
        l_knee_pole=v3(0.0, -0.95, 0.25), r_knee_pole=v3(-0.45, -0.88, 0.25),
        arm_mode="free",
        l_hand_pos=v3(0.24, -0.30, 1.00), l_hand_grip=FWD.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.42, -0.18, 1.16), r_hand_grip=safe_norm(v3(-0.1, -0.88, -0.42)), r_hand_palm=LEFT.copy(),
        l_elbow_pole=v3(0.70, 0.60, 0.30), r_elbow_pole=v3(-0.75, 0.50, 0.15),
        r_fingers="grip_rifle_r", l_fingers="grab_ledge", shrug=0.34,
    )
    vl_apex = make_pose(
        hips_pos=v3(-0.16, -0.04, 1.40), hips_rot=(30.0, 28.0, -44.0), spine_rot=(18.0, 12.0, -18.0),
        head_rot=(8.0, 0.0, 0.0),
        l_foot=v3(-0.26, 0.10, 1.02), l_foot_yaw=-10.0, l_foot_pitch=52.0, toe_flat=False,
        r_foot=v3(-0.56, -0.04, 1.08), r_foot_yaw=-24.0, r_foot_pitch=48.0,
        l_knee_pole=v3(-0.35, -0.92, 0.30), r_knee_pole=v3(-0.62, -0.78, 0.30),
        arm_mode="free",
        l_hand_pos=v3(0.22, -0.20, 0.98), l_hand_grip=FWD.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.46, -0.22, 1.36), r_hand_grip=safe_norm(v3(-0.2, -0.9, -0.3)), r_hand_palm=LEFT.copy(),
        l_elbow_pole=v3(0.65, 0.65, 0.35), r_elbow_pole=v3(-0.75, 0.50, 0.35),
        r_fingers="grip_rifle_r", l_fingers="grab_ledge", shrug=0.38,
    )
    vl_drop = make_pose(
        hips_pos=v3(-0.04, -0.06, 1.00), hips_rot=(20.0, -6.0, -12.0), spine_rot=(18.0, -4.0, -6.0),
        head_rot=(6.0, 0.0, 0.0),
        l_foot=v3(0.18, 0.12, 0.34), l_foot_yaw=6.0, l_foot_pitch=34.0, toe_flat=False,
        r_foot=v3(-0.22, -0.14, 0.14), r_foot_yaw=-16.0, r_foot_pitch=28.0,
        arm_mode="free",
        l_hand_pos=v3(0.26, 0.02, 1.06), l_hand_grip=safe_norm(v3(0.2, -0.7, -0.6)), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.26, -0.24, 1.10), r_hand_grip=safe_norm(v3(0.1, -0.9, -0.4)), r_hand_palm=LEFT.copy(),
        l_elbow_pole=v3(0.75, 0.55, 0.10), r_elbow_pole=v3(-0.72, 0.50, -0.40),
        r_fingers="grip_rifle_r", l_fingers="relaxed", shrug=0.26,
    )
    vl_land = make_pose(
        hips_pos=v3(0.0, -0.06, 0.66), hips_rot=(22.0, -14.0, 0.0), spine_rot=(20.0, -6.0, 0.0),
        l_foot=v3(0.20, -0.24, FOOT_SOLE_Z), l_foot_yaw=10.0,
        r_foot=v3(-0.22, 0.16, FOOT_SOLE_Z), r_foot_yaw=-20.0, r_foot_pitch=18.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.18, -0.28, 0.94), rifle_dir=safe_norm(v3(0.22, -0.90, -0.36)),
        r_fingers="grip_rifle_r", l_fingers="grip_rifle_l",
    )
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (8, vl_plant, "smooth", 0.0),
            (14, vl_compress, "smooth", 0.0),
            (23, vl_apex, "ease_out", 0.0),
            (31, vl_drop, "ease_in", 0.0),
            (38, vl_land, "smooth", 0.0),
            (50, t_idle, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="airborne",
    )
    register("trooper_vault_low", frames, loop=False, apex_sec=0.38, footsteps=[0.13, 0.63])

    # 20. trooper_climb_high (7 weight-bearing keyframes: jump -> dead-hang -> pull-up -> mantle -> press -> re-shoulder, 78f / 1.30s)
    cl_reach = make_pose(
        hips_pos=v3(0.0, 0.05, 1.10), hips_rot=(-10.0, 0.0, 0.0), spine_rot=(-14.0, 0.0, 0.0),
        head_rot=(-26.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.04, 0.26), l_foot_yaw=4.0, l_foot_pitch=52.0, toe_flat=False,
        r_foot=v3(-0.18, 0.08, 0.16), r_foot_yaw=-4.0, r_foot_pitch=56.0,
        arm_mode="free",
        l_hand_pos=v3(0.24, -0.32, 2.02), l_hand_grip=LEFT.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.24, -0.32, 2.02), r_hand_grip=RIGHT.copy(), r_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.65, -0.65, 0.25), r_elbow_pole=v3(-0.65, -0.65, 0.25),
        r_fingers="grab_ledge", l_fingers="grab_ledge", shrug=0.42,
    )
    cl_hang = make_pose(
        hips_pos=v3(0.0, 0.08, 0.98), hips_rot=(-4.0, 0.0, 0.0), spine_rot=(-6.0, 0.0, 0.0),
        head_rot=(-22.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.14, 0.22), l_foot_yaw=6.0, l_foot_pitch=44.0, toe_flat=False,
        r_foot=v3(-0.18, -0.06, 0.16), r_foot_yaw=-6.0, r_foot_pitch=48.0,
        l_knee_pole=v3(0.25, -0.95, 0.20), r_knee_pole=v3(-0.25, -0.95, 0.20),
        arm_mode="free",
        l_hand_pos=v3(0.24, -0.32, 1.98), l_hand_grip=LEFT.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.24, -0.32, 1.98), r_hand_grip=RIGHT.copy(), r_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.65, -0.60, 0.25), r_elbow_pole=v3(-0.65, -0.60, 0.25),
        r_fingers="grab_ledge", l_fingers="grab_ledge", shrug=0.45,
    )
    cl_pull = make_pose(
        hips_pos=v3(0.0, 0.0, 1.24), hips_rot=(14.0, 4.0, 0.0), spine_rot=(16.0, 2.0, 0.0),
        head_rot=(-14.0, 0.0, 0.0),
        l_foot=v3(0.20, -0.18, 0.42), l_foot_yaw=8.0, l_foot_pitch=44.0, toe_flat=False,
        r_foot=v3(-0.22, -0.26, 0.72), r_foot_yaw=-12.0, r_foot_pitch=24.0,
        l_knee_pole=v3(0.32, -0.92, 0.25), r_knee_pole=v3(-0.42, -0.88, 0.30),
        arm_mode="free",
        l_hand_pos=v3(0.26, -0.34, 1.62), l_hand_grip=LEFT.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.26, -0.34, 1.62), r_hand_grip=RIGHT.copy(), r_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.85, 0.25, 0.20), r_elbow_pole=v3(-0.85, 0.25, 0.20),
        r_fingers="grab_ledge", l_fingers="grab_ledge", shrug=0.40,
    )
    cl_mantle = make_pose(
        hips_pos=v3(0.0, -0.06, 1.28), hips_rot=(28.0, 6.0, 0.0), spine_rot=(26.0, 4.0, 0.0),
        head_rot=(-6.0, 0.0, 0.0),
        l_foot=v3(0.22, 0.06, 0.56), l_foot_yaw=8.0, l_foot_pitch=42.0, toe_flat=False,
        r_foot=v3(-0.22, -0.36, 0.96), r_foot_yaw=-14.0, r_foot_pitch=10.0,
        l_knee_pole=v3(0.35, -0.90, 0.25), r_knee_pole=v3(-0.45, -0.85, 0.35),
        arm_mode="free",
        l_hand_pos=v3(0.28, -0.38, 1.38), l_hand_grip=LEFT.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.28, -0.38, 1.38), r_hand_grip=RIGHT.copy(), r_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.85, 0.45, 0.28), r_elbow_pole=v3(-0.85, 0.45, 0.28),
        r_fingers="grab_ledge", l_fingers="grab_ledge", shrug=0.34,
    )
    cl_press = make_pose(
        hips_pos=v3(0.0, -0.08, 0.78), hips_rot=(26.0, -4.0, 0.0), spine_rot=(24.0, -4.0, 0.0),
        head_rot=(4.0, 0.0, 0.0),
        l_foot=v3(0.22, 0.14, FOOT_SOLE_Z + 0.06), l_foot_yaw=8.0, l_foot_pitch=26.0, toe_flat=False,
        r_foot=v3(-0.20, -0.32, FOOT_SOLE_Z), r_foot_yaw=-12.0, r_foot_pitch=4.0,
        arm_mode="free",
        l_hand_pos=v3(0.26, -0.40, 0.70), l_hand_grip=LEFT.copy(), l_hand_palm=DOWN.copy(),
        r_hand_pos=v3(-0.26, -0.40, 0.70), r_hand_grip=RIGHT.copy(), r_hand_palm=DOWN.copy(),
        l_elbow_pole=v3(0.80, 0.55, 0.20), r_elbow_pole=v3(-0.80, 0.55, 0.20),
        r_fingers="grab_ledge", l_fingers="grab_ledge",
    )
    cl_reshoulder = make_pose(
        hips_pos=v3(0.0, -0.04, 0.88), hips_rot=(12.0, -14.0, 0.0), spine_rot=(10.0, -4.0, 0.0),
        head_rot=(2.0, 0.0, 0.0),
        l_foot=v3(0.18, -0.18, FOOT_SOLE_Z), l_foot_yaw=12.0,
        r_foot=v3(-0.20, 0.12, FOOT_SOLE_Z), r_foot_yaw=-22.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.18, -0.26, 1.10),
        rifle_dir=safe_norm(v3(0.30, -0.86, -0.40)),
        rifle_up=UP.copy(),
        r_elbow_pole=v3(-0.72, 0.50, -0.48),
        l_elbow_pole=v3(0.50, 0.40, -0.76),
        r_fingers="grip_rifle_r", l_fingers="grip_rifle_l",
    )
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (11, cl_reach, "smooth", 0.0),
            (19, cl_hang, "ease_out", 0.0),
            (34, cl_pull, "smooth", 0.0),
            (48, cl_mantle, "smooth", 0.0),
            (60, cl_press, "smooth", 0.0),
            (69, cl_reshoulder, "smooth", 0.0),
            (78, t_idle, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="airborne",
    )
    register("trooper_climb_high", frames, loop=False, apex_sec=0.62, footsteps=[0.95, 1.15])

    # 21-24: BATTLEFRONT II DIRECTIONAL COMBAT ROLLS (Asymmetric shoulder-tuck dive -> diagonal roll -> push-off, 46f / 0.77s)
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

    # 21. trooper_dodge_roll_f (Asymmetric right-shoulder-tuck diagonal forward roll, 46f / 0.77s)
    rf_crouch = make_roll_tuck(
        0.56, 0.0, 0.0, 0.48,
        hips_rot=(30.0, -18.0, 10.0), spine_rot=(34.0, -16.0, 12.0), head_rot=(28.0, 18.0, 14.0),
        l_foot_pos=v3(0.20, -0.22, FOOT_SOLE_Z), r_foot_pos=v3(-0.20, 0.16, FOOT_SOLE_Z),
    )
    rf_dive = make_roll_tuck(
        0.52, 74.0, -22.0, 0.48,
        hips_rot=(26.0, -12.0, 6.0), spine_rot=(40.0, -12.0, 10.0), head_rot=(34.0, 22.0, 12.0),
    )
    rf_inv = make_roll_tuck(
        0.52, 192.0, -26.0, 0.50,
        hips_rot=(24.0, -6.0, 4.0), spine_rot=(42.0, -8.0, 6.0), head_rot=(36.0, 16.0, 8.0),
        l_foot_pos=v3(0.14, 0.08, FOOT_SOLE_Z + 0.18), r_foot_pos=v3(-0.18, 0.02, FOOT_SOLE_Z + 0.16),
    )
    rf_exit = make_roll_tuck(
        0.52, 312.0, -12.0, 0.48,
        hips_rot=(24.0, -10.0, 0.0), spine_rot=(32.0, -6.0, 0.0), head_rot=(22.0, 6.0, 0.0),
        l_foot_pos=v3(0.20, -0.14, FOOT_SOLE_Z + 0.06), r_foot_pos=v3(-0.20, 0.14, FOOT_SOLE_Z + 0.12),
    )
    rf_pushoff = make_roll_pushoff(body_roll_pitch=360.0)
    rf_end = make_pose(**{**t_idle, "body_roll_pitch": 360.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (7, rf_crouch, "smooth", 0.0),
            (14, rf_dive, "ease_in", 0.0),
            (22, rf_inv, "smooth", 0.0),
            (30, rf_exit, "ease_out", 0.0),
            (36, rf_pushoff, "smooth", 0.0),
            (46, rf_end, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="body_floor",
    )
    register("trooper_dodge_roll_f", frames, loop=False, apex_sec=0.37, footsteps=[0.60])

    # 22. trooper_dodge_roll_b (Asymmetric diagonal backward shoulder roll, 46f / 0.77s)
    rb_crouch = make_roll_tuck(
        0.56, 0.0, 0.0, 0.48,
        hips_rot=(18.0, 14.0, -10.0), spine_rot=(32.0, 14.0, -10.0), head_rot=(28.0, -18.0, -12.0),
        l_foot_pos=v3(0.20, -0.18, FOOT_SOLE_Z), r_foot_pos=v3(-0.20, 0.22, FOOT_SOLE_Z),
    )
    rb_dive = make_roll_tuck(
        0.52, -74.0, 22.0, 0.48,
        hips_rot=(24.0, 10.0, -6.0), spine_rot=(40.0, 12.0, -8.0), head_rot=(34.0, -20.0, -10.0),
    )
    rb_inv = make_roll_tuck(
        0.52, -192.0, 26.0, 0.50,
        hips_rot=(24.0, 6.0, -4.0), spine_rot=(42.0, 8.0, -6.0), head_rot=(36.0, -14.0, -8.0),
        l_foot_pos=v3(0.18, 0.02, FOOT_SOLE_Z + 0.16), r_foot_pos=v3(-0.14, 0.08, FOOT_SOLE_Z + 0.18),
    )
    rb_exit = make_roll_tuck(
        0.52, -312.0, 12.0, 0.48,
        hips_rot=(22.0, 6.0, 0.0), spine_rot=(30.0, 4.0, 0.0), head_rot=(20.0, -6.0, 0.0),
        l_foot_pos=v3(0.20, -0.14, FOOT_SOLE_Z + 0.10), r_foot_pos=v3(-0.20, 0.16, FOOT_SOLE_Z + 0.06),
    )
    rb_pushoff = make_roll_pushoff(body_roll_pitch=-360.0)
    rb_end = make_pose(**{**t_idle, "body_roll_pitch": -360.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (7, rb_crouch, "smooth", 0.0),
            (14, rb_dive, "ease_in", 0.0),
            (22, rb_inv, "smooth", 0.0),
            (30, rb_exit, "ease_out", 0.0),
            (36, rb_pushoff, "smooth", 0.0),
            (46, rb_end, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="body_floor",
    )
    register("trooper_dodge_roll_b", frames, loop=False, apex_sec=0.37, footsteps=[0.60])

    # 23. trooper_dodge_roll_l (Battlefront lateral left shoulder-tuck roll, 46f / 0.77s)
    rl_crouch = make_roll_tuck(
        0.56, 0.0, 0.0, 0.48,
        hips_rot=(24.0, 12.0, 14.0), spine_rot=(32.0, 10.0, 14.0), head_rot=(24.0, -14.0, 12.0),
        l_foot_pos=v3(0.24, -0.16, FOOT_SOLE_Z), r_foot_pos=v3(-0.18, 0.16, FOOT_SOLE_Z),
    )
    rl_dive = make_roll_tuck(
        0.52, 16.0, 72.0, 0.48,
        hips_rot=(24.0, 10.0, 8.0), spine_rot=(38.0, 8.0, 10.0), head_rot=(30.0, -16.0, 10.0),
    )
    rl_inv = make_roll_tuck(
        0.52, 18.0, 190.0, 0.50,
        hips_rot=(24.0, 4.0, 4.0), spine_rot=(40.0, 6.0, 6.0), head_rot=(32.0, -10.0, 6.0),
        l_foot_pos=v3(0.14, 0.04, FOOT_SOLE_Z + 0.18), r_foot_pos=v3(-0.16, 0.06, FOOT_SOLE_Z + 0.16),
    )
    rl_exit = make_roll_tuck(
        0.52, 10.0, 312.0, 0.48,
        hips_rot=(22.0, -4.0, 0.0), spine_rot=(30.0, -4.0, 0.0), head_rot=(20.0, -4.0, 0.0),
        l_foot_pos=v3(0.22, -0.14, FOOT_SOLE_Z + 0.06), r_foot_pos=v3(-0.18, 0.12, FOOT_SOLE_Z + 0.12),
    )
    rl_pushoff = make_roll_pushoff(body_roll_side=360.0, side_bias=1.0)
    rl_end = make_pose(**{**t_idle, "body_roll_side": 360.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (7, rl_crouch, "smooth", 0.0),
            (14, rl_dive, "ease_in", 0.0),
            (22, rl_inv, "smooth", 0.0),
            (30, rl_exit, "ease_out", 0.0),
            (36, rl_pushoff, "smooth", 0.0),
            (46, rl_end, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="body_floor",
    )
    register("trooper_dodge_roll_l", frames, loop=False, apex_sec=0.37, footsteps=[0.60])

    # 24. trooper_dodge_roll_r (Battlefront lateral right shoulder-tuck roll, 46f / 0.77s)
    rr_crouch = make_roll_tuck(
        0.56, 0.0, 0.0, 0.48,
        hips_rot=(24.0, -16.0, -14.0), spine_rot=(32.0, -12.0, -14.0), head_rot=(24.0, 14.0, -12.0),
        l_foot_pos=v3(0.18, -0.16, FOOT_SOLE_Z), r_foot_pos=v3(-0.24, 0.16, FOOT_SOLE_Z),
    )
    rr_dive = make_roll_tuck(
        0.52, 16.0, -72.0, 0.48,
        hips_rot=(24.0, -10.0, -8.0), spine_rot=(38.0, -8.0, -10.0), head_rot=(30.0, 16.0, -10.0),
    )
    rr_inv = make_roll_tuck(
        0.52, 18.0, -190.0, 0.50,
        hips_rot=(24.0, -4.0, -4.0), spine_rot=(40.0, -6.0, -6.0), head_rot=(32.0, 10.0, -6.0),
        l_foot_pos=v3(0.16, 0.06, FOOT_SOLE_Z + 0.16), r_foot_pos=v3(-0.14, 0.04, FOOT_SOLE_Z + 0.18),
    )
    rr_exit = make_roll_tuck(
        0.52, 10.0, -312.0, 0.48,
        hips_rot=(22.0, 4.0, 0.0), spine_rot=(30.0, 4.0, 0.0), head_rot=(20.0, 4.0, 0.0),
        l_foot_pos=v3(0.18, -0.12, FOOT_SOLE_Z + 0.12), r_foot_pos=v3(-0.22, 0.14, FOOT_SOLE_Z + 0.06),
    )
    rr_pushoff = make_roll_pushoff(body_roll_side=-360.0, side_bias=-1.0)
    rr_end = make_pose(**{**t_idle, "body_roll_side": -360.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (7, rr_crouch, "smooth", 0.0),
            (14, rr_dive, "ease_in", 0.0),
            (22, rr_inv, "smooth", 0.0),
            (30, rr_exit, "ease_out", 0.0),
            (36, rr_pushoff, "smooth", 0.0),
            (46, rr_end, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="body_floor",
    )
    register("trooper_dodge_roll_r", frames, loop=False, apex_sec=0.37, footsteps=[0.60])

    # --- 25-29: ACTIONS & FORCE / DEATH REACTIONS ---
    # 25. trooper_fire_recoil (Crisp blaster muzzle kick & rapid re-acquisition!)
    fr_kick = make_pose(**{
        **t_aim,
        "hips_pos": v3(0.0, 0.025, 0.935),
        "spine_rot": (3.0, -9.0, 0.0),
        "rifle_pos": v3(-0.14, -0.20, 1.40),
        "rifle_dir": safe_norm(v3(0.0, -0.99, 0.13)),
    })
    frames, _, _ = build_keyframed_clip(
        rig,
        [(0, t_aim, "linear", 0.0), (3, fr_kick, "snap_attack", 0.0), (14, t_aim, "overshoot", 0.0)],
        loop=False, enable_robe=False, ground_mode="min_floor",
    )
    register("trooper_fire_recoil", frames, loop=False, apex_sec=0.05)

    # 26. trooper_melee_bash (Heavy DC-15S horizontal rifle-smash!)
    mb_coil = make_pose(
        hips_pos=v3(-0.04, 0.04, 0.86), hips_rot=(10.0, -38.0, -4.0), spine_rot=(10.0, -24.0, -4.0),
        l_foot=v3(0.20, -0.22, FOOT_SOLE_Z), l_foot_yaw=14.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-36.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(-0.36, -0.10, 1.24),
        rifle_dir=safe_norm(v3(0.72, -0.66, 0.20)),
        r_elbow_pole=v3(-0.85, 0.45, -0.25),
        l_elbow_pole=v3(0.45, -0.55, -0.70),
        r_fingers="grip_rifle_r", l_fingers="grip_rifle_l",
    )
    mb_smash = make_pose(
        hips_pos=v3(0.04, -0.12, 0.84), hips_rot=(16.0, 42.0, 4.0), spine_rot=(18.0, 28.0, 4.0),
        l_foot=v3(0.22, -0.36, FOOT_SOLE_Z), l_foot_yaw=16.0,
        r_foot=v3(-0.22, 0.24, FOOT_SOLE_Z), r_foot_yaw=-18.0, r_foot_pitch=28.0,
        arm_mode="rifle_2h",
        rifle_pos=v3(0.06, -0.56, 1.32),
        rifle_dir=safe_norm(v3(0.84, -0.54, 0.06)),
        r_elbow_pole=v3(-0.70, 0.45, -0.55),
        l_elbow_pole=v3(0.85, 0.45, -0.25),
        r_fingers="grip_rifle_r", l_fingers="grip_rifle_l", shrug=0.35,
    )
    mb_hold = make_pose(**{**mb_smash, "rifle_pos": v3(0.08, -0.52, 1.30)})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (11, mb_coil, "coil_in", 0.0),
            (16, mb_smash, "snap_attack", 0.16),
            (24, mb_hold, "overshoot", 0.0),
            (38, t_idle, "smoother", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="min_floor",
    )
    register("trooper_melee_bash", frames, loop=False, hit_window=[0.18, 0.30], apex_sec=0.25, footsteps=[0.24])

    # 27. trooper_force_grabbed (Organic desperate suspended telekinetic struggle, 84f / 1.40s)
    fg_t_frames = []
    fg_n = 84
    for fr in range(fg_n + 1):
        ph = 2.0 * math.pi * (fr / fg_n)
        # Asymmetric multi-harmonic waves (integer harmonics of ph -> exact seamless loop!)
        heave = 0.65 * math.sin(ph - 0.35) + 0.35 * math.sin(2.0 * ph + 0.55)
        l_kick = 0.68 * math.sin(ph + 0.25) + 0.32 * math.sin(2.0 * ph - 0.65)
        r_kick = 0.64 * math.sin(ph + 2.55) + 0.36 * math.sin(2.0 * ph + 1.15)
        arm_fight = 0.72 * math.sin(ph - 0.90) + 0.28 * math.cos(2.0 * ph + 0.40)
        spec = make_pose(
            hips_pos=v3(
                0.045 * math.sin(ph + 0.20),
                0.035 * math.cos(ph - 0.40),
                1.16 + 0.055 * math.sin(ph) + 0.018 * math.sin(2.0 * ph + 0.60),
            ),
            hips_rot=(-14.0 + 7.5 * heave, 12.0 * math.sin(ph - 0.30), 9.0 * math.cos(ph + 0.25)),
            spine_rot=(-18.0 + 8.0 * heave, -15.0 * math.sin(ph + 0.15), 11.0 * math.sin(ph - 0.50)),
            head_rot=(-22.0 + 10.0 * math.sin(ph + 0.45) + 4.0 * math.sin(2.0 * ph), 22.0 * math.cos(ph - 0.30), 13.0 * math.sin(ph)),
            head_world_lock=False,
            # Asymmetric desperate midair leg kicks fighting suspension
            l_foot=v3(
                0.22 + 0.09 * math.sin(ph + 0.50),
                -0.22 * l_kick - 0.04,
                0.46 + 0.19 * l_kick,
            ),
            l_foot_yaw=14.0 + 8.0 * math.sin(ph),
            l_foot_pitch=46.0 + 18.0 * l_kick,
            toe_flat=False,
            r_foot=v3(
                -0.22 + 0.08 * math.cos(ph - 0.35),
                -0.20 * r_kick + 0.02,
                0.44 + 0.17 * r_kick,
            ),
            r_foot_yaw=-14.0 + 8.0 * math.cos(ph),
            r_foot_pitch=48.0 + 16.0 * r_kick,
            l_knee_pole=v3(0.32, -0.94, 0.16), r_knee_pole=v3(-0.32, -0.94, 0.16),
            arm_mode="free",
            # Left hand clawing desperately at throat/collar, right blaster arm straining against gravity
            l_hand_pos=v3(
                0.11 + 0.032 * math.sin(ph + 0.40) + 0.016 * math.sin(2.0 * ph),
                -0.22 + 0.025 * math.cos(ph),
                1.56 + 0.030 * heave,
            ),
            l_hand_grip=safe_norm(v3(-0.6, 0.4, 0.7)), l_hand_palm=BACK.copy(),
            r_hand_pos=v3(
                -0.54 - 0.09 * arm_fight,
                -0.18 + 0.16 * math.cos(ph - 0.55),
                1.30 + 0.15 * arm_fight,
            ),
            r_hand_grip=safe_norm(v3(-0.35, -0.76, 0.55 + 0.20 * arm_fight)), r_hand_palm=LEFT.copy(),
            l_elbow_pole=v3(0.85, -0.35, -0.35), r_elbow_pole=v3(-0.80, 0.45, -0.35),
            r_fingers="grip_rifle_r", l_fingers="force_claw", shrug=0.40,
        )
        fg_t_frames.append(solve_pose_spec(rig, spec))
    fg_t_frames[-1] = (fg_t_frames[0][0].copy(), {k: v.copy() for k, v in fg_t_frames[0][1].items()})
    simulate_robe_bones(rig, fg_t_frames, loop=True, enable_robe=False)
    register("trooper_force_grabbed", fg_t_frames, loop=True)

    # 28. trooper_force_thrown (Ragdoll-like airborne Force-pushed tumble loop!)
    ft_frames = []
    ft_n = 42
    for fr in range(ft_n + 1):
        ph = 2.0 * math.pi * (fr / ft_n)
        spec = make_pose(
            hips_pos=v3(0.0, 0.0, 1.02 + 0.05 * math.sin(ph)),
            hips_rot=(-52.0 + 10.0 * math.sin(ph), 18.0 * math.cos(ph), 14.0 * math.sin(ph)),
            spine_rot=(-24.0 + 8.0 * math.cos(ph), -12.0 * math.sin(ph), 10.0 * math.cos(ph)),
            head_rot=(-34.0 + 10.0 * math.sin(ph), 16.0 * math.sin(ph), -12.0 * math.cos(ph)),
            head_world_lock=False,
            l_foot=v3(0.28 + 0.08 * math.sin(ph), -0.46, 0.56 + 0.12 * math.cos(ph)),
            l_foot_yaw=20.0, l_foot_pitch=45.0, toe_flat=False,
            r_foot=v3(-0.26 - 0.08 * math.sin(ph), -0.28, 0.42 - 0.12 * math.cos(ph)),
            r_foot_yaw=-24.0, r_foot_pitch=55.0,
            l_knee_pole=v3(0.35, -0.75, 0.55), r_knee_pole=v3(-0.35, -0.75, 0.55),
            arm_mode="free",
            l_hand_pos=v3(0.56 + 0.08 * math.cos(ph), 0.34, 1.48 + 0.10 * math.sin(ph)),
            l_hand_grip=safe_norm(v3(0.5, 0.6, 0.6)), l_hand_palm=FWD.copy(),
            r_hand_pos=v3(-0.56 - 0.08 * math.sin(ph), 0.28, 1.44 - 0.10 * math.cos(ph)),
            r_hand_grip=safe_norm(v3(-0.5, 0.6, 0.6)), r_hand_palm=FWD.copy(),
            l_elbow_pole=v3(0.85, 0.35, -0.35), r_elbow_pole=v3(-0.85, 0.35, -0.35),
            r_fingers="relaxed", l_fingers="force_open", shrug=0.40,
        )
        ft_frames.append(solve_pose_spec(rig, spec))
    ft_frames[-1] = (ft_frames[0][0].copy(), {k: v.copy() for k, v in ft_frames[0][1].items()})
    simulate_robe_bones(rig, ft_frames, loop=True, enable_robe=False)
    register("trooper_force_thrown", ft_frames, loop=True)

    # 29. trooper_death (Heavy armored Clone Trooper collapse onto Temple floor!)
    td_hit = make_pose(
        hips_pos=v3(0.0, 0.08, 0.90), hips_rot=(-18.0, 14.0, 6.0), spine_rot=(-24.0, 12.0, 8.0),
        head_rot=(-28.0, 16.0, 10.0), head_world_lock=False,
        l_foot=v3(0.20, -0.18, FOOT_SOLE_Z), l_foot_yaw=16.0,
        r_foot=v3(-0.22, 0.22, FOOT_SOLE_Z), r_foot_yaw=-24.0,
        arm_mode="free",
        r_hand_pos=v3(-0.46, -0.14, 1.24), r_hand_grip=safe_norm(v3(-0.4, -0.7, 0.5)), r_hand_palm=LEFT.copy(),
        l_hand_pos=v3(0.46, -0.18, 1.32), l_hand_grip=safe_norm(v3(0.4, -0.7, 0.5)), l_hand_palm=RIGHT.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    td_drop = make_pose(
        hips_pos=v3(-0.04, 0.20, 0.42),
        hips_rot=(0.0, 10.0, 0.0),
        body_roll_pitch=-48.0,
        body_roll_side=-14.0,
        body_roll_pivot=v3(-0.04, 0.20, 0.42),
        spine_rot=(-14.0, 8.0, -6.0),
        head_rot=(-18.0, 12.0, -8.0), head_world_lock=False,
        l_foot=v3(0.22, -0.34, 0.08), l_foot_yaw=18.0, l_foot_pitch=34.0, toe_flat=False,
        r_foot=v3(-0.22, -0.16, 0.04), r_foot_yaw=-20.0, r_foot_pitch=28.0,
        l_knee_pole=v3(0.25, -0.90, 0.35), r_knee_pole=v3(-0.25, -0.90, 0.35),
        arm_mode="free",
        r_hand_pos=v3(-0.54, 0.04, 0.58), r_hand_grip=safe_norm(v3(-0.5, -0.6, 0.5)), r_hand_palm=UP.copy(),
        l_hand_pos=v3(0.52, 0.08, 0.64), l_hand_grip=safe_norm(v3(0.5, -0.6, 0.5)), l_hand_palm=UP.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    td_flat = make_pose(
        hips_pos=v3(-0.06, 0.28, 0.14),
        hips_rot=(0.0, 8.0, 0.0),
        body_roll_pitch=-86.0,
        body_roll_side=-12.0,
        body_roll_pivot=v3(-0.06, 0.28, 0.14),
        spine_rot=(-6.0, 4.0, -4.0),
        head_rot=(-8.0, 22.0, -14.0), head_world_lock=False,
        l_foot=v3(0.26, -0.58, 0.08), l_foot_yaw=24.0, l_foot_pitch=22.0, toe_flat=False,
        r_foot=v3(-0.24, -0.50, 0.06), r_foot_yaw=-26.0, r_foot_pitch=18.0,
        l_knee_pole=v3(0.25, -0.90, 0.35), r_knee_pole=v3(-0.25, -0.90, 0.35),
        arm_mode="free",
        r_hand_pos=v3(-0.58, 0.22, 0.24), r_hand_grip=safe_norm(v3(-0.6, -0.5, 0.5)), r_hand_palm=UP.copy(),
        l_hand_pos=v3(0.54, 0.30, 0.28), l_hand_grip=safe_norm(v3(0.6, -0.5, 0.5)), l_hand_palm=UP.copy(),
        r_fingers="relaxed", l_fingers="relaxed",
    )
    td_settle = make_pose(**{**td_flat, "hips_pos": v3(-0.06, 0.28, 0.12), "body_roll_pitch": -88.0})
    frames, _, _ = build_keyframed_clip(
        rig,
        [
            (0, t_idle, "linear", 0.0),
            (12, td_hit, "snap_attack", 0.0),
            (32, td_drop, "ease_in", 0.0),
            (54, td_flat, "ease_out", 0.0),
            (68, td_settle, "smooth", 0.0),
        ],
        loop=False, enable_robe=False, ground_mode="body_floor",
    )
    register("trooper_death", frames, loop=False, apex_sec=0.78)

    return clips, meta


# ---------------------------------------------------------------------------
# Blender 5.3.1 Slotted Action Writer, NLA Packer, GLB Exporter & Verifier
# ---------------------------------------------------------------------------
def write_action_to_armature(
    arm_obj: bpy.types.Object,
    rig: RigInfo,
    clip_name: str,
    frames: List[Tuple[Vector, Dict[str, Matrix]]],
) -> Tuple[bpy.types.Action, float]:
    """Write a 60 FPS clip as a Blender 5.3 Slotted Action + NLA Track with hemisphere-continuous quats."""
    act = bpy.data.actions.new(name=clip_name)
    act.use_fake_user = True
    layer = act.layers.new("Layer")
    strip = layer.strips.new(type="KEYFRAME")
    slot = act.slots.new(id_type="OBJECT", name=arm_obj.name)
    cbag = strip.channelbag(slot, ensure=True)

    n_frames = len(frames)
    # Pre-convert all frames & enforce hemisphere continuity on EVERY bone!
    hips_locs: List[Vector] = []
    bone_quats: Dict[str, List[Quaternion]] = {bn: [] for bn in rig.bones_order}
    max_single_frame_deg = 0.0

    prev_q: Dict[str, Optional[Quaternion]] = {bn: None for bn in rig.bones_order}
    for fr_idx, (hp, wr) in enumerate(frames):
        h_loc, qs = rig.world_to_pose_basis(wr, hp)
        hips_locs.append(h_loc)
        for bn in rig.bones_order:
            q = qs[bn]
            pq = prev_q[bn]
            if pq is not None:
                if q.dot(pq) < 0.0:
                    q = -q
                # Track max frame-to-frame delta for gimbal-flip audit
                ang = math.degrees(2.0 * math.acos(clamp(abs(q.dot(pq)), 0.0, 1.0)))
                if ang > max_single_frame_deg:
                    max_single_frame_deg = ang
            prev_q[bn] = q
            bone_quats[bn].append(q)

    # Write Hips location curves (using foreach_set for blazing fast creation!)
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

    # Write quaternion curves for all bones that move (or Hips always!)
    for bn in rig.bones_order:
        qs = bone_quats[bn]
        # Skip completely identity static end-bones to keep GLB compact while preserving every animated bone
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

    # Push onto NLA track so glTF exports ALL named animations on Order66Rig!
    trk = arm_obj.animation_data.nla_tracks.new()
    trk.name = clip_name
    nla_strip = trk.strips.new(name=clip_name, start=0, action=act)
    nla_strip.action_slot = slot
    trk.mute = False

    return act, max_single_frame_deg


def export_library_glb(
    clips: Dict[str, List[Tuple[Vector, Dict[str, Matrix]]]],
    out_path: Path,
    rig: RigInfo,
) -> Tuple[int, float]:
    """Open pristine canonical_rig.blend, write all clips as NLA tracks, export .glb."""
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    bpy.context.scene.render.fps = FPS
    bpy.context.scene.render.fps_base = 1.0

    arm_obj = bpy.data.objects["Order66Rig"]
    arm_obj.animation_data_clear()
    arm_obj.animation_data_create()
    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"

    worst_jump = 0.0
    for cname, frames in clips.items():
        _, jump_deg = write_action_to_armature(arm_obj, rig, cname, frames)
        if jump_deg > worst_jump:
            worst_jump = jump_deg

    # Clear active action so ONLY the NLA tracks drive glTF animation export cleanly
    arm_obj.animation_data.action = None
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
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
    size_bytes = out_path.stat().st_size
    return size_bytes, worst_jump


def verify_reimport_glb(glb_path: Path, expected_clips: List[str]) -> Dict[str, object]:
    """Re-import exported .glb into a fresh 60 FPS Blender scene and assert EVERY action survived!"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    bpy.context.scene.render.fps_base = 1.0
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"Re-import failed: no armature in {glb_path}")
    bone_count = len(arm.data.bones)
    found_actions = {a.name: (round(a.frame_range[0], 1), round(a.frame_range[1], 1)) for a in bpy.data.actions}
    nla_names = [t.name for t in arm.animation_data.nla_tracks] if arm.animation_data else []

    missing = [c for c in expected_clips if c not in found_actions]
    extra = [c for c in found_actions if c not in expected_clips]
    size_mb = glb_path.stat().st_size / (1024.0 * 1024.0)

    if bone_count != 69:
        raise RuntimeError(f"{glb_path.name}: expected 69 bones, got {bone_count}")
    if missing:
        raise RuntimeError(f"{glb_path.name}: MISSING animations after glTF re-import: {missing}")
    if size_mb > 10.0:
        raise RuntimeError(f"{glb_path.name}: exceeds 10 MB limit ({size_mb:.2f} MB)")

    return {
        "file": glb_path.name,
        "size_mb": round(size_mb, 3),
        "bone_count": bone_count,
        "action_count": len(found_actions),
        "nla_count": len(nla_names),
        "missing": missing,
        "extra": extra,
    }


# ---------------------------------------------------------------------------
# Studio Articulated Mannequin + Weapon Prop Contact-Sheet Renderer
# ---------------------------------------------------------------------------
def make_pbr_mat(name: str, color: Tuple[float, float, float], rough: float = 0.45, metal: float = 0.0, emit: Tuple[float, float, float] = (0.0, 0.0, 0.0), emit_str: float = 0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    if emit_str > 0.0:
        bsdf.inputs["Emission Color"].default_value = (*emit, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emit_str
    return mat


def attach_capsule_to_bone(
    arm_obj: bpy.types.Object,
    bone_name: str,
    r_head: float,
    r_tail: float,
    mat: bpy.types.Material,
    scale_xyz: Tuple[float, float, float] = (1.0, 1.0, 1.0),
    offset_local: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    length_override: Optional[float] = None,
) -> bpy.types.Object:
    """Attach a sleek beveled/smooth sculpted anatomical segment directly to a bone."""
    b = arm_obj.data.bones[bone_name]
    length = length_override if length_override is not None else max(0.03, b.length)
    bpy.ops.mesh.primitive_cone_add(
        vertices=24, radius1=r_head, radius2=r_tail, depth=length, location=(0, 0, 0)
    )
    obj = bpy.context.active_object
    obj.name = f"Proxy_{bone_name}"
    # Transform mesh vertices directly in bone local space: cone +Z -> bone +Y, then apply bone-space scale & shift!
    xform = (
        Matrix.Translation((offset_local[0], length * 0.5 + offset_local[1], offset_local[2]))
        @ Matrix.Diagonal((scale_xyz[0], scale_xyz[1], scale_xyz[2], 1.0))
        @ Matrix.Rotation(-math.pi / 2.0, 4, "X")
    )
    obj.data.transform(xform)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(mat)

    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def attach_box_to_bone(
    arm_obj: bpy.types.Object,
    bone_name: str,
    name: str,
    size_xyz: Tuple[float, float, float],
    loc_xyz: Tuple[float, float, float],
    mat: bpy.types.Material,
    rot_xyz_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    pre_rot_mat: Optional[Matrix] = None,
) -> bpy.types.Object:
    """Attach a mesh-transformed box directly in bone local space (immune to matrix_world sync bugs!)."""
    b = arm_obj.data.bones[bone_name]
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = name
    m = (
        Matrix.Translation(loc_xyz)
        @ Euler(tuple(math.radians(a) for a in rot_xyz_deg), "XYZ").to_matrix().to_4x4()
        @ Matrix.Diagonal((size_xyz[0], size_xyz[1], size_xyz[2], 1.0))
    )
    if pre_rot_mat is not None:
        m = pre_rot_mat @ m
    obj.data.transform(m)
    obj.data.materials.append(mat)
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def attach_sphere_joint(arm_obj, bone_name, radius, mat, offset_y=0.0, scale_xyz=(1.0, 1.0, 1.0)):
    b = arm_obj.data.bones[bone_name]
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=radius, location=(0, 0, 0))
    obj = bpy.context.active_object
    obj.name = f"Joint_{bone_name}"
    obj.scale = Vector(scale_xyz)
    obj.location = Vector((0.0, offset_y, 0.0))
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj.data.materials.append(mat)
    obj.parent = arm_obj
    obj.parent_type = "BONE"
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Translation((0.0, -b.length, 0.0))
    return obj


def build_studio_mannequin(arm_obj: bpy.types.Object, variant: str = "jedi") -> None:
    """Attach an articulated AAA reference mannequin + weapon prop to Order66Rig for contact-sheet renders."""
    if variant == "jedi":
        m_main = make_pbr_mat("JediTunic", (0.28, 0.21, 0.15), rough=0.68)
        m_trim = make_pbr_mat("JediRobe", (0.16, 0.11, 0.08), rough=0.78)
        m_joint = make_pbr_mat("JediBelt", (0.10, 0.07, 0.05), rough=0.45, metal=0.25)
        m_skin = make_pbr_mat("JediSkin", (0.74, 0.56, 0.44), rough=0.52)
        m_boot = make_pbr_mat("JediBoot", (0.12, 0.08, 0.06), rough=0.40)
        m_visor = make_pbr_mat("JediHair", (0.18, 0.12, 0.08), rough=0.55)
    else:
        m_main = make_pbr_mat("CloneWhite", (0.86, 0.87, 0.89), rough=0.26, metal=0.05)
        m_trim = make_pbr_mat("Clone501Blue", (0.09, 0.24, 0.62), rough=0.28, metal=0.10)
        m_joint = make_pbr_mat("CloneUnder", (0.07, 0.07, 0.08), rough=0.60)
        m_skin = m_main
        m_boot = m_main
        m_visor = make_pbr_mat("CloneVisor", (0.02, 0.02, 0.03), rough=0.08, metal=0.4)

    # Torso & Pelvis
    attach_capsule_to_bone(arm_obj, "Hips", 0.145, 0.135, m_joint, scale_xyz=(1.15, 1.0, 0.85), length_override=0.14)
    attach_capsule_to_bone(arm_obj, "Spine", 0.132, 0.145, m_main, scale_xyz=(1.12, 1.0, 0.82), length_override=0.14)
    attach_capsule_to_bone(arm_obj, "Spine1", 0.145, 0.162, m_main, scale_xyz=(1.16, 1.0, 0.85), length_override=0.16)
    attach_capsule_to_bone(arm_obj, "Spine2", 0.165, 0.155, m_trim if variant == "trooper" else m_main, scale_xyz=(1.22, 1.0, 0.86), length_override=0.17)
    attach_capsule_to_bone(arm_obj, "Neck", 0.056, 0.054, m_joint if variant == "trooper" else m_skin, length_override=0.08)

    # Head + forward-facing visor/face contour so facing direction is 100% unmistakable!
    attach_sphere_joint(arm_obj, "Head", 0.108, m_skin, offset_y=0.115, scale_xyz=(0.92, 1.12, 1.0))
    # Visor / Brow band on front (+Z in Head local points forward -Y!)
    b_head = arm_obj.data.bones["Head"]
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    vis = bpy.context.active_object
    vis.scale = Vector((0.145, 0.036, 0.055))
    vis.location = Vector((0.0, 0.125, 0.088))
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    vis.data.materials.append(m_visor)
    vis.parent = arm_obj
    vis.parent_type = "BONE"
    vis.parent_bone = "Head"
    vis.matrix_parent_inverse = Matrix.Translation((0.0, -b_head.length, 0.0))

    # Shoulders, Arms, Forearms, Hands
    for side in ("Left", "Right"):
        attach_sphere_joint(arm_obj, f"{side}Arm", 0.072, m_trim, offset_y=0.01)
        attach_capsule_to_bone(arm_obj, f"{side}Arm", 0.058, 0.048, m_main)
        attach_sphere_joint(arm_obj, f"{side}ForeArm", 0.048, m_joint, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}ForeArm", 0.049, 0.036, m_trim if variant == "trooper" else m_main)
        attach_capsule_to_bone(arm_obj, f"{side}Hand", 0.036, 0.030, m_joint if variant == "trooper" else m_skin, scale_xyz=(1.1, 1.0, 0.65), length_override=0.095)

    # Legs & Boots
    for side in ("Left", "Right"):
        attach_sphere_joint(arm_obj, f"{side}UpLeg", 0.082, m_joint, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}UpLeg", 0.082, 0.062, m_main)
        attach_sphere_joint(arm_obj, f"{side}Leg", 0.060, m_trim, offset_y=0.0)
        attach_capsule_to_bone(arm_obj, f"{side}Leg", 0.062, 0.046, m_boot)
        attach_capsule_to_bone(arm_obj, f"{side}Foot", 0.048, 0.044, m_boot, scale_xyz=(1.05, 1.0, 0.72), length_override=0.16)
        attach_capsule_to_bone(arm_obj, f"{side}ToeBase", 0.044, 0.032, m_boot, scale_xyz=(1.05, 1.0, 0.52), length_override=0.08)

    # Sleek tapered Jedi robe skirt panels (hugging thighs cleanly along bone +Y, thin in bone Z!)
    if variant == "jedi":
        for rb in ROBE_BONES:
            attach_capsule_to_bone(
                arm_obj, rb, 0.068, 0.095, m_trim,
                scale_xyz=(1.45, 1.0, 0.22), offset_local=(0.0, 0.02, 0.0), length_override=0.58,
            )

    # Visible sculpted finger blades on LeftHand & RightHand so open Force palm vs fist grip reads clearly!
    for side_tag, fname in (("R", "RightHandIndex1"), ("R", "RightHandMiddle1"), ("L", "LeftHandIndex1"), ("L", "LeftHandMiddle1")):
        attach_capsule_to_bone(arm_obj, fname, 0.011, 0.008, m_skin if variant == "jedi" else m_joint, length_override=0.065)

    # Weapon Props attached directly to RightHand bone!
    b_rh = arm_obj.data.bones["RightHand"]
    if variant == "jedi":
        # Lightsaber Hilt + Glowing Guardian Blue Blade along RightHand +X (thumb = emitter)!
        m_hilt = make_pbr_mat("SaberHilt", (0.28, 0.30, 0.34), rough=0.25, metal=0.88)
        m_blade = make_pbr_mat("SaberBlade", (0.75, 0.94, 1.0), rough=0.05, emit=(0.18, 0.62, 1.0), emit_str=12.0)

        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.017, depth=0.28)
        hilt = bpy.context.active_object
        hilt.name = "Proxy_SaberHilt"
        hilt.data.transform(Matrix.Translation((-0.05, 0.045, 0.025)) @ Matrix.Rotation(math.pi / 2.0, 4, "Y"))
        hilt.data.materials.append(m_hilt)
        hilt.parent = arm_obj
        hilt.parent_type = "BONE"
        hilt.parent_bone = "RightHand"
        hilt.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))

        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.013, depth=1.02)
        blade = bpy.context.active_object
        blade.name = "Proxy_SaberBlade"
        blade.data.transform(Matrix.Translation((0.60, 0.045, 0.025)) @ Matrix.Rotation(math.pi / 2.0, 4, "Y"))
        blade.data.materials.append(m_blade)
        blade.parent = arm_obj
        blade.parent_type = "BONE"
        blade.parent_bone = "RightHand"
        blade.matrix_parent_inverse = Matrix.Translation((0.0, -b_rh.length, 0.0))
    else:
        # Detailed DC-15S Blaster Carbine attached cleanly to RightHand (mesh-transformed in local space!)
        m_gun = make_pbr_mat("DC15S_Steel", (0.09, 0.10, 0.12), rough=0.30, metal=0.85)
        m_rail = make_pbr_mat("DC15S_Trim", (0.20, 0.22, 0.26), rough=0.38, metal=0.72)
        m_muzzle = make_pbr_mat("DC15S_Glow", (0.18, 0.60, 1.0), rough=0.18, emit=(0.18, 0.60, 1.0), emit_str=5.0)

        # In rifle_2h, RightHand +X aims along (0.92*rifle_dir + 0.38*rifle_up), +Y along (-0.92*rifle_up + 0.38*rifle_dir), +Z along r_left.
        # Rotating +22 deg around local +Z aligns barrel (+X) dead-straight along rifle_dir into LeftHand, with -Y pointing UP!
        gun_tilt = Matrix.Rotation(math.radians(22.0), 4, "Z")
        parts = [
            ("Receiver", (0.30, 0.056, 0.052), (0.12, -0.012, 0.022), m_gun),
            ("Shroud",   (0.26, 0.042, 0.040), (0.35, -0.014, 0.022), m_rail),
            ("Barrel",   (0.14, 0.024, 0.024), (0.50, -0.015, 0.022), m_gun),
            ("Stock",    (0.22, 0.048, 0.036), (-0.12, -0.002, 0.022), m_gun),
            ("Grip",     (0.036, 0.100, 0.032), (0.00, 0.042, 0.022), m_gun),
            ("Sight",    (0.12, 0.022, 0.022), (0.14, -0.048, 0.022), m_rail),
            ("Muzzle",   (0.030, 0.028, 0.028), (0.57, -0.015, 0.022), m_muzzle),
        ]
        for pname, sc, loc, mat in parts:
            attach_box_to_bone(
                arm_obj, "RightHand", f"Proxy_DC15S_{pname}",
                size_xyz=sc, loc_xyz=loc, mat=mat, pre_rot_mat=gun_tilt,
            )


def render_contact_sheet(
    glb_path: Path,
    rig: RigInfo,
    panels: List[Tuple[str, str, float, Tuple[float, float, float], Tuple[float, float, float]]],
    variant: str,
    out_png: Path,
    grid_cols: int,
    sheet_title: str,
) -> None:
    """Re-import the actual exported .glb, attach studio mannequin, render every key pose & composite sheet!"""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    arm_obj = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    build_studio_mannequin(arm_obj, variant=variant)

    # Studio ground plane at EXACT Z=0.0 with crisp checkerboard grid so foot contact is unmistakable!
    bpy.ops.mesh.primitive_plane_add(size=12.0, location=(0.0, 0.0, 0.0))
    floor = bpy.context.active_object
    floor.name = "StudioFloor"
    fmat = bpy.data.materials.new("FloorGrid")
    fmat.use_nodes = True
    nt = fmat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    chk = nt.nodes.new("ShaderNodeTexChecker")
    chk.inputs["Scale"].default_value = 24.0
    chk.inputs["Color1"].default_value = (0.14, 0.15, 0.18, 1.0)
    chk.inputs["Color2"].default_value = (0.20, 0.22, 0.26, 1.0)
    nt.links.new(chk.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.55
    floor.data.materials.append(fmat)

    # Three-point studio lighting + clean dark-slate background
    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs["Color"].default_value = (0.055, 0.065, 0.085, 1.0)
    bg.inputs["Strength"].default_value = 0.65

    def add_light(name, ltype, loc, rot_deg, energy, color=(1.0, 1.0, 1.0), size=2.0):
        ld = bpy.data.lights.new(name=name, type=ltype)
        ld.energy = energy
        ld.color = color
        if ltype == "AREA":
            ld.size = size
        lo = bpy.data.objects.new(name=name, object_data=ld)
        scene.collection.objects.link(lo)
        lo.location = Vector(loc)
        lo.rotation_euler = Euler(tuple(math.radians(a) for a in rot_deg), "XYZ")
        return lo

    add_light("KeyLight", "AREA", (2.4, -3.2, 3.4), (50.0, 0.0, 38.0), 420.0, (1.0, 0.96, 0.90), 2.2)
    add_light("FillLight", "AREA", (-2.8, -2.0, 2.0), (62.0, 0.0, -52.0), 180.0, (0.72, 0.84, 1.0), 2.8)
    add_light("RimLight", "AREA", (0.2, 3.2, 2.6), (118.0, 0.0, 180.0), 340.0, (0.85, 0.92, 1.0), 1.8)

    # Camera
    cam_data = bpy.data.cameras.new("StudioCam")
    cam_data.lens = 52.0
    cam_obj = bpy.data.objects.new("StudioCam", cam_data)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Fast, crisp EEVEE render engine (Blender 5.3 uses BLENDER_EEVEE)
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    cell_w, cell_h = 460, 460
    scene.render.resolution_x = cell_w
    scene.render.resolution_y = cell_h
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = 16

    # Disable NLA strips temporarily so active action drives pose cleanly per panel!
    if arm_obj.animation_data:
        for trk in arm_obj.animation_data.nla_tracks:
            trk.mute = True

    rendered_imgs: List[Tuple[str, Image.Image]] = []
    tmp_cell = RENDER_DIR / f"_tmp_cell_{variant}.png"
    RENDER_DIR.mkdir(parents=True, exist_ok=True)

    for label, clip_name, frac, cam_loc, cam_target in panels:
        act = bpy.data.actions.get(clip_name)
        if act is None:
            raise RuntimeError(f"Contact sheet missing action '{clip_name}' in {glb_path.name}")
        arm_obj.animation_data.action = act
        if hasattr(act, "slots") and len(act.slots) > 0:
            arm_obj.animation_data.action_slot = act.slots[0]
        f0, f1 = act.frame_range
        eval_f = f0 + clamp(frac, 0.0, 1.0) * (f1 - f0)
        scene.frame_set(int(round(eval_f)))
        bpy.context.view_layer.update()

        # Aim camera cleanly at cam_target
        cam_obj.location = Vector(cam_loc)
        direction = Vector(cam_target) - cam_obj.location
        cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

        scene.render.filepath = str(tmp_cell)
        bpy.ops.render.render(write_still=True)
        img = Image.open(tmp_cell).convert("RGB")
        rendered_imgs.append((f"{label}  ({clip_name} @{frac*100:.0f}%)", img))

    if tmp_cell.exists():
        tmp_cell.unlink()

    # Composite crisp contact sheet with header & cell captions
    n_panels = len(rendered_imgs)
    grid_rows = int(math.ceil(n_panels / float(grid_cols)))
    pad = 12
    header_h = 54
    caption_h = 30
    total_w = grid_cols * cell_w + (grid_cols + 1) * pad
    total_h = header_h + grid_rows * (cell_h + caption_h) + (grid_rows + 1) * pad

    sheet = Image.new("RGB", (total_w, total_h), (18, 21, 28))
    draw = ImageDraw.Draw(sheet)
    try:
        font_title = ImageFont.truetype("arialbd.ttf", 24)
        font_cap = ImageFont.truetype("arial.ttf", 14)
    except Exception:
        font_title = ImageFont.load_default()
        font_cap = ImageFont.load_default()

    draw.rectangle([0, 0, total_w, header_h], fill=(28, 34, 46))
    draw.text((pad + 6, 14), sheet_title, fill=(235, 242, 255), font=font_title)

    for idx, (cap, im) in enumerate(rendered_imgs):
        r = idx // grid_cols
        c = idx % grid_cols
        x = pad + c * (cell_w + pad)
        y = header_h + pad + r * (cell_h + caption_h + pad)
        sheet.paste(im, (x, y))
        draw.rectangle([x, y + cell_h, x + cell_w, y + cell_h + caption_h], fill=(26, 31, 42))
        draw.rectangle([x, y, x + cell_w - 1, y + cell_h + caption_h - 1], outline=(70, 82, 106), width=1)
        draw.text((x + 8, y + cell_h + 7), cap, fill=(220, 232, 248), font=font_cap)

    sheet.save(out_png)
    print(f"[RENDER] Saved contact sheet: {out_png} ({total_w}x{total_h})")


# ---------------------------------------------------------------------------
# Main Pipeline
# ---------------------------------------------------------------------------
def main() -> None:
    t_start = time.time()
    print("=" * 72)
    print("Order 66: Fall of the Temple — Ghost of Tsushima & Division Animation Build")
    print("=" * 72)

    # 1. Load canonical 69-bone rig metadata
    bpy.ops.wm.open_mainfile(filepath=str(CANONICAL_BLEND))
    arm_obj = bpy.data.objects["Order66Rig"]
    rig = RigInfo(arm_obj)
    print(f"[RIG] Loaded {rig.arm_name} ({len(rig.bones_order)} bones, height={rig.canon_span + FOOT_SOLE_Z:.3f}m)")

    mixamo = MixamoCache(rig)

    # 2. Build all 27 Jedi clips
    print("\n[BUILD] Generating 27 Jedi animations (60 FPS)...")
    jedi_clips, jedi_meta = build_all_jedi_clips(rig, mixamo)
    assert list(jedi_clips.keys()) == REQUIRED_JEDI_CLIPS or set(jedi_clips.keys()) == set(REQUIRED_JEDI_CLIPS), (
        f"Jedi clip mismatch! Missing={set(REQUIRED_JEDI_CLIPS) - set(jedi_clips.keys())}"
    )

    # 3. Build all 29 Clone Trooper clips
    print("[BUILD] Generating 29 Clone Trooper animations (60 FPS)...")
    trooper_clips, trooper_meta = build_all_trooper_clips(rig, mixamo)
    assert set(trooper_clips.keys()) == set(REQUIRED_TROOPER_CLIPS), (
        f"Trooper clip mismatch! Missing={set(REQUIRED_TROOPER_CLIPS) - set(trooper_clips.keys())}"
    )

    # 4. Export Jedi GLB & Re-import verify
    print(f"\n[EXPORT] Writing {JEDI_GLB} ...")
    j_size, j_jump = export_library_glb(jedi_clips, JEDI_GLB, rig)
    j_ver = verify_reimport_glb(JEDI_GLB, REQUIRED_JEDI_CLIPS)
    print(f"[VERIFY] {j_ver['file']}: {j_ver['action_count']} actions, {j_ver['bone_count']} bones, "
          f"{j_ver['size_mb']:.3f} MB, max_single_frame_delta={j_jump:.1f} deg")

    # 5. Export Trooper GLB & Re-import verify
    print(f"[EXPORT] Writing {TROOPER_GLB} ...")
    t_size, t_jump = export_library_glb(trooper_clips, TROOPER_GLB, rig)
    t_ver = verify_reimport_glb(TROOPER_GLB, REQUIRED_TROOPER_CLIPS)
    print(f"[VERIFY] {t_ver['file']}: {t_ver['action_count']} actions, {t_ver['bone_count']} bones, "
          f"{t_ver['size_mb']:.3f} MB, max_single_frame_delta={t_jump:.1f} deg")

    # 6. Write anim_metadata.json
    all_meta = {
        "schema_version": 1,
        "fps": FPS,
        "armature_name": "Order66Rig",
        "libraries": {
            "jedi": {
                "path": "res://assets/animations/jedi_anim_lib.glb",
                "clip_count": len(jedi_meta),
                "size_bytes": j_size,
            },
            "trooper": {
                "path": "res://assets/animations/trooper_anim_lib.glb",
                "clip_count": len(trooper_meta),
                "size_bytes": t_size,
            },
        },
        "clips": {**jedi_meta, **trooper_meta},
    }
    META_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(META_JSON, "w", encoding="utf-8") as f:
        json.dump(all_meta, f, indent=2)
    print(f"[META] Saved {META_JSON} ({len(all_meta['clips'])} total clips)")

    # 7. Render Verification Contact Sheets from actual re-imported GLBs!
    print("\n[RENDER] Rendering Jedi 10-pose contact sheet...")
    jedi_panels = [
        ("Ready Stance",  "jedi_idle_ready",        0.15, (1.95, -2.75, 1.38), (0.0, -0.08, 0.96)),
        ("Light 1 Apex",  "jedi_attack_light_1",    0.36, (2.10, -2.85, 1.36), (0.08, -0.15, 0.94)),
        ("Light 2 Apex",  "jedi_attack_light_2",    0.38, (-2.05, -2.85, 1.44), (-0.06, -0.12, 1.00)),
        ("Heavy Cleave",  "jedi_attack_heavy",      0.44, (2.45, -2.55, 1.30), (0.0, -0.22, 0.86)),
        ("Lethal Stab",   "jedi_attack_stab",       0.40, (2.40, -2.25, 1.34), (0.0, -0.25, 0.96)),
        ("Deflect Mid",   "jedi_deflect_mid",       0.22, (1.80, -2.85, 1.44), (0.0, -0.10, 1.04)),
        ("Force Push",    "jedi_force_push_release",0.28, (2.25, -2.45, 1.38), (0.0, -0.18, 1.00)),
        ("Force Grab",    "jedi_force_grab_hold",   0.25, (2.05, -2.65, 1.42), (0.0, -0.12, 1.02)),
        ("Jump Launch",   "jedi_jump_launch",       0.95, (2.30, -2.55, 1.62), (0.0, -0.08, 1.15)),
        ("Dodge Right",   "jedi_dodge_r",           0.36, (1.80, -2.95, 1.32), (-0.12, -0.05, 0.88)),
    ]
    render_contact_sheet(
        JEDI_GLB, rig, jedi_panels, "jedi", JEDI_SHEET, grid_cols=5,
        sheet_title="ORDER 66 — JEDI COMBAT POSE VERIFICATION (27 Clips @ 60 FPS, Order66Rig)",
    )

    print("[RENDER] Rendering Clone Trooper 9-pose contact sheet...")
    trooper_panels = [
        ("Aim Idle (ADS)",  "trooper_aim_idle",        0.25, (1.80, -2.55, 1.40), (0.0, -0.10, 0.98)),
        ("Crouch Idle",     "trooper_crouch_idle",     0.25, (1.85, -2.40, 1.18), (0.0, -0.08, 0.72)),
        ("Cover Low Idle",  "trooper_cover_low_idle_l",0.25, (1.85, -2.45, 1.15), (0.0, 0.0, 0.68)),
        ("Cover Peek Top",  "trooper_cover_peek_top",  0.25, (1.85, -2.50, 1.34), (0.0, -0.10, 0.92)),
        ("Vault Low",       "trooper_vault_low",       0.46, (2.30, -2.25, 1.52), (-0.10, -0.05, 1.08)),
        ("Climb High 2m",   "trooper_climb_high",      0.58, (2.35, -2.25, 1.56), (0.0, -0.10, 1.14)),
        ("Dodge Roll F",    "trooper_dodge_roll_f",    0.48, (2.15, -1.95, 1.12), (0.0, 0.0, 0.56)),
        ("Melee Bash",      "trooper_melee_bash",      0.42, (1.95, -2.55, 1.36), (0.02, -0.18, 0.96)),
        ("Force Grabbed",   "trooper_force_grabbed",   0.25, (1.95, -2.65, 1.45), (0.0, 0.0, 1.04)),
    ]
    render_contact_sheet(
        TROOPER_GLB, rig, trooper_panels, "trooper", TROOPER_SHEET, grid_cols=3,
        sheet_title="ORDER 66 — 501ST CLONE TROOPER TACTICAL POSES (29 Clips @ 60 FPS, Order66Rig)",
    )

    elapsed = time.time() - t_start
    print("=" * 72)
    print(f"[DONE] All 56 clips built, verified, and rendered in {elapsed:.1f}s!")
    print(f"       Jedi GLB:    {JEDI_GLB} ({j_ver['size_mb']:.3f} MB, {j_ver['action_count']} clips)")
    print(f"       Trooper GLB: {TROOPER_GLB} ({t_ver['size_mb']:.3f} MB, {t_ver['action_count']} clips)")
    print(f"       Metadata:    {META_JSON}")
    print(f"       Renders:     {JEDI_SHEET} & {TROOPER_SHEET}")
    print("=" * 72)


if __name__ == "__main__":
    main()
