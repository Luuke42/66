#!/usr/bin/env python3
"""Build museum-grade Episode III Plo Koon Kel Dor Jedi Master head for Order 66: Fall of the Temple.

100% original sculpted alien Kel Dor cranium, swept convoluted lateral sensory flanges,
sleek beveled teardrop antiox goggles with compound-curved obsidian lenses, contoured
V-shield mandible respirator with slatted intake grille, twin outward-angled chin filter
drums, and geometrically corrugated flexible breathing hoses.

Canonical Output Contract:
  - GLB:   assets/characters/jedi_heads/head_keldor.glb  (<= 4.0 MB, export_image_format="AUTO")
  - Nodes: KelDor_Head (KelDor_Skin + KelDor_NeckCap),
           KelDor_AntioxMask (KelDor_Gunmetal),
           KelDor_MaskTrim (KelDor_WeatheredSteel),
           KelDor_VentGrille (KelDor_VentMesh),
           KelDor_GoggleLenses (KelDor_OpticalLens)
  - ZERO forbidden substrings ("eye", "brow", "lash", "lekku", "montral") in any node or material name.
  - Blender Head-Pivot Local Space: (0, 0, 0) = Head pivot, +X = char left, -Y = front face, +Z = up.
  - Fits cleanly inside assets/characters/jedi_hood_up.glb with ZERO poke-through.

Run via Blender 5.3:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" --background --python build_keldor_head.py
"""

from __future__ import annotations

import heapq
import math
import time
from pathlib import Path

import bpy
import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# =============================================================================
# Paths & Constants
# =============================================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HEADS_DIR = PROJECT_ROOT / "assets" / "characters" / "jedi_heads"
OUT_GLB = HEADS_DIR / "head_keldor.glb"
HOOD_UP_GLB = PROJECT_ROOT / "assets" / "characters" / "jedi_hood_up.glb"

SCRATCH_ROOT = Path(
    r"C:\Users\roese\.t3\userdata\providers\antigravity"
    r"\ac0a3dfd6dddb20962cecff6ee5fe65e19d3923be20e52c5ab52ff877f7e4c32"
    r"\antigravity-acp\brain\69ef078c-25be-4a01-8372-aa5fc1d40f82\scratch"
)
EXT_TEX_DIR = SCRATCH_ROOT / "v1320_keldor_tex"
WORK_TEX_DIR = SCRATCH_ROOT / "keldor_pbr_tex"
OUT_BLEND = SCRATCH_ROOT / "keldor_sculpt_base.blend"
OUT_AUDIT = SCRATCH_ROOT / "keldor_sculpt_audit.png"

MAX_GLB_MB = 4.0
NECK_CAP_Z = -0.122
FORBIDDEN_TOKENS = ("eye", "brow", "lash", "lekku", "montral")


# =============================================================================
# Math & Curve Utilities
# =============================================================================


def smoothstep(edge0: float | np.ndarray, edge1: float | np.ndarray, x: float | np.ndarray):
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-12), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def catmull_rom_chain(pts: list[tuple[float, float, float]], segs_per_span: int = 12) -> np.ndarray:
    """Evaluate a smooth open Catmull-Rom spline through 3D control points."""
    p = np.asarray(pts, dtype=np.float64)
    n = len(p)
    if n < 2:
        return p
    ext = np.vstack([p[0] * 2.0 - p[1], p, p[-1] * 2.0 - p[-2]])
    out = []
    for i in range(n - 1):
        p0, p1, p2, p3 = ext[i], ext[i + 1], ext[i + 2], ext[i + 3]
        steps = segs_per_span if i < n - 2 else segs_per_span + 1
        ts = np.linspace(0.0, 1.0, steps, endpoint=(i == n - 2))
        for t in ts:
            t2 = t * t
            t3 = t2 * t
            pos = 0.5 * (
                (2.0 * p1)
                + (-p0 + p2) * t
                + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
                + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
            )
            out.append(pos)
    return np.asarray(out, dtype=np.float64)


def catmull_rom_with_radii(
    ctrl: list[tuple[float, float, float, float, float]], segs_per_span: int = 10
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Catmull-Rom spline returning positions (N,3), lateral radii rx (N,), tangential radii ryz (N,)."""
    pts = [(c[0], c[1], c[2]) for c in ctrl]
    rx_c = [c[3] for c in ctrl]
    ry_c = [c[4] for c in ctrl]
    pos = catmull_rom_chain(pts, segs_per_span)
    n_c = len(ctrl)
    t_c = np.linspace(0.0, 1.0, n_c)
    t_out = np.linspace(0.0, 1.0, len(pos))
    rx = np.interp(t_out, t_c, rx_c)
    ry = np.interp(t_out, t_c, ry_c)
    return pos, rx, ry


def value_noise_3d(x: np.ndarray, y: np.ndarray, z: np.ndarray, seed: int = 17) -> np.ndarray:
    """Fast vectorized 3D smooth value noise in [-1, 1] using deterministic integer hashing."""
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    iz = np.floor(z).astype(np.int64)
    fx = x - ix
    fy = y - iy
    fz = z - iz
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    uz = fz * fz * (3.0 - 2.0 * fz)

    def h(ax, ay, az):
        n = (ax * 374761393 + ay * 668265263 + az * 2147483647 + seed * 1597334677) & 0xFFFFFFFF
        n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
        n = n ^ (n >> 16)
        return (n.astype(np.float64) / 2147483647.5) - 1.0

    c000 = h(ix, iy, iz)
    c100 = h(ix + 1, iy, iz)
    c010 = h(ix, iy + 1, iz)
    c110 = h(ix + 1, iy + 1, iz)
    c001 = h(ix, iy, iz + 1)
    c101 = h(ix + 1, iy, iz + 1)
    c011 = h(ix, iy + 1, iz + 1)
    c111 = h(ix + 1, iy + 1, iz + 1)

    c00 = c000 * (1.0 - ux) + c100 * ux
    c10 = c010 * (1.0 - ux) + c110 * ux
    c01 = c001 * (1.0 - ux) + c101 * ux
    c11 = c011 * (1.0 - ux) + c111 * ux
    c0 = c00 * (1.0 - uy) + c10 * uy
    c1 = c01 * (1.0 - uy) + c11 * uy
    return c0 * (1.0 - uz) + c1 * uz


def fbm_3d(x: np.ndarray, y: np.ndarray, z: np.ndarray, octaves: int = 4, seed: int = 17) -> np.ndarray:
    total = np.zeros_like(x, dtype=np.float64)
    amp = 0.5
    freq = 1.0
    norm = 0.0
    for o in range(octaves):
        total += amp * value_noise_3d(x * freq, y * freq, z * freq, seed=seed + o * 31)
        norm += amp
        amp *= 0.5
        freq *= 2.07
    return total / norm


def dist_to_polyline_3d(pts: np.ndarray, poly: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Minimum distance from each point in pts (N,3) to 3D polyline poly (M,3) + param_t in [0, 1]."""
    n = len(pts)
    m = len(poly)
    if m < 2:
        d = np.linalg.norm(pts - poly[0], axis=1)
        return d, np.zeros(n)

    a = poly[:-1]
    b = poly[1:]
    ab = b - a
    ab_len2 = np.sum(ab * ab, axis=1) + 1e-12
    s_count = len(a)

    min_d2 = np.full(n, 1e12, dtype=np.float64)
    best_t = np.zeros(n, dtype=np.float64)
    chunk = 8192
    for start in range(0, n, chunk):
        end = min(n, start + chunk)
        p = pts[start:end]
        ap = p[:, None, :] - a[None, :, :]
        t_seg = np.clip(np.sum(ap * ab[None, :, :], axis=2) / ab_len2[None, :], 0.0, 1.0)
        proj = a[None, :, :] + t_seg[:, :, None] * ab[None, :, :]
        diff = p[:, None, :] - proj
        d2 = np.sum(diff * diff, axis=2)
        idx = np.argmin(d2, axis=1)
        rows = np.arange(end - start)
        min_d2[start:end] = d2[rows, idx]
        best_t[start:end] = (idx + t_seg[rows, idx]) / float(s_count)

    return np.sqrt(min_d2), best_t


# =============================================================================
# Scene & Hood Helpers
# =============================================================================


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_smooth_shading(obj: bpy.types.Object) -> None:
    if obj.type != "MESH" or not obj.data:
        return
    me = obj.data
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()


def load_hood_bvh() -> BVHTree | None:
    """Load jedi_hood_up.glb into a BVHTree for exact geometric clearance clamping & testing."""
    if not HOOD_UP_GLB.exists():
        print(f"[WARN] Hood GLB not found at {HOOD_UP_GLB}")
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(HOOD_UP_GLB))
    hood_objs = [o for o in bpy.data.objects if o not in before]
    bm = bmesh.new()
    deps = bpy.context.evaluated_depsgraph_get()
    for o in hood_objs:
        if o.type == "MESH":
            ev = o.evaluated_get(deps)
            me = ev.to_mesh()
            me.transform(ev.matrix_world)
            bm.from_mesh(me)
            ev.to_mesh_clear()
    bvh = BVHTree.FromBMesh(bm)
    bm.free()
    for o in hood_objs:
        bpy.data.objects.remove(o, do_unlink=True)
    return bvh


# =============================================================================
# Shared Orbital & Mask Surface Coordinate Systems
# =============================================================================


def orbital_frame_point(side: float, u: float, v: float, depth_off: float = 0.0) -> Vector:
    """Map local goggle-plane coords (u width, v height, depth_off outward toward -Y)
    onto the curved Kel Dor orbital brow contour.
    side = +1.0 for char-left (+X), -1.0 for char-right (-X).
    """
    cant = math.radians(12.5)
    cu, su = math.cos(cant), math.sin(cant)
    du = u * cu - v * su
    dv = u * su + v * cu

    x_center = 0.0345
    z_center = 0.1055
    x = side * (x_center + du)
    z = z_center + dv

    # Snug elliptical face wrap seated deeply into sculpted orbital sockets!
    r_wrap = 0.0905
    x_clamped = min(abs(x), 0.082)
    y_base = -0.0055 - math.sqrt(max(1e-5, r_wrap * r_wrap - x_clamped * x_clamped))
    y_base -= 0.0028 * (dv / 0.015)

    nx = side * (x_clamped / r_wrap) * 0.72
    ny = -math.sqrt(max(0.1, 1.0 - nx * nx))
    nz = 0.03
    nrm = Vector((nx, ny, nz)).normalized()
    return Vector((x, y_base, z)) + nrm * depth_off


def goggle_contour_uv(theta: float) -> tuple[float, float]:
    """Sleek Episode III Plo Koon angular almond/teardrop goggle contour in local (u, v) meters."""
    c = math.cos(theta)
    s = math.sin(theta)
    u_scale = 0.0222 if c >= 0.0 else 0.0202
    u = u_scale * (math.copysign(abs(c) ** 0.88, c))
    taper = 0.74 + 0.30 * (0.5 * (c + 1.0))
    v_top = 0.0124 * taper
    v_bot = 0.0110 * taper
    v_base = (v_top if s >= 0.0 else v_bot) * (math.copysign(abs(s) ** 0.86, s))
    v = v_base + 0.0014 * max(0.0, c) * max(0.0, s)
    return u, v


def mask_surface_point(u: float, v: float, thickness_off: float = 0.0) -> tuple[Vector, Vector]:
    """Parametric 3D surface of the Episode III Plo Koon V-Shield Antiox Respirator.
    Tuned 1:1 to ref_keldor_turnaround_v3_1798450315103.jpg Front, 3/4, AND Side Profile!
    u in [-1, +1] (char right -> char left), v in [0, 1] (bottom chin -> top arch under goggles).
    """
    au = abs(u)
    su = 1.0 if u >= 0.0 else -1.0

    # Top Arch Contour Z_top(au): central nasal bridge peak -> smooth concave dip under goggles -> cheek wing tips
    z_top = (
        0.1055 * math.exp(-((au / 0.24) ** 2))
        + 0.0828 * (1.0 - math.exp(-((au / 0.24) ** 2)))
        + 0.0135 * (smoothstep(0.45, 0.96, au) ** 1.25)
    )
    # Bottom Contour Z_bot(au): armored chin shroud at bottom -> sweeping up along mandible to cheek wing base
    z_bot = (
        -0.0125
        + 0.014 * smoothstep(0.0, 0.45, au)
        + 0.056 * (smoothstep(0.42, 1.0, au) ** 1.32)
    )
    z = z_bot + v * (z_top - z_bot)

    # Width Profile X_max(v): compact armored chin tapering smoothly up to full cheek wings hugging the face!
    x_half_width = (
        0.0245
        + 0.0185 * smoothstep(0.0, 0.45, v)
        + 0.0185 * (smoothstep(0.32, 0.92, v) ** 1.15)
        - 0.0020 * smoothstep(0.92, 1.0, v)
    )
    x = u * x_half_width

    # Front Spine Profile Y_center(z): sleek, flush, angular Plo Koon side-profile silhouette!
    # Nasal bridge (-0.104) -> sleek angular nasal crest (-0.119) -> long flat-raked breather front (-0.115..-0.113)
    # -> lower chin bridge (-0.105) tucked cleanly between outward-facing filter canisters!
    y_spine = -0.1135
    # Crisp angular nasal crest at Z=0.084
    y_spine -= 0.0055 * math.exp(-(((z - 0.084) / 0.020) ** 2))
    # Tuck top nasal bridge cleanly back between goggles above Z=0.090
    y_spine += 0.0140 * (smoothstep(0.086, 0.106, z) ** 1.35)
    # Subtle breather chamber projection around Z=0.054
    y_spine -= 0.0018 * math.exp(-(((z - 0.054) / 0.026) ** 2))
    # Smooth armored chin slope below Z=0.015
    y_spine += 0.0155 * (smoothstep(0.016, -0.014, z) ** 1.40)

    # Lateral Wrap-Back Y_wrap(au, v): hugs the full sculpted Kel Dor cheeks with ZERO air gap!
    wrap_depth = 0.052 + 0.008 * smoothstep(0.55, 1.0, v)
    y_wrap = wrap_depth * (au ** 1.65)

    # Multi-Layered Sculpted Armor Relief
    rib_u = 0.25 + 0.13 * math.sin(math.pi * np.clip((v - 0.18) / 0.68, 0.0, 1.0))
    rib_mask = math.exp(-(((au - rib_u) / 0.11) ** 2)) * smoothstep(0.06, 0.22, v) * smoothstep(1.02, 0.84, v)
    cheek_pocket = (
        smoothstep(0.42, 0.54, au)
        * smoothstep(0.92, 0.80, au)
        * smoothstep(0.16, 0.30, v)
        * smoothstep(0.92, 0.78, v)
    )
    top_lip = smoothstep(0.84, 0.96, v) * (0.45 + 0.55 * smoothstep(0.20, 0.75, au))
    nasal_ridge = math.exp(-((au / 0.14) ** 2)) * smoothstep(0.68, 0.94, v)

    y_relief = (
        -0.0038 * rib_mask
        + 0.0030 * cheek_pocket
        - 0.0020 * top_lip
        - 0.0026 * nasal_ridge
    )

    y = y_spine + y_wrap + y_relief

    nx = su * (0.84 * (au ** 0.85))
    ny = -math.sqrt(max(0.10, 1.0 - min(0.90, nx * nx)))
    nz = 0.08 * (v - 0.45) - 0.32 * smoothstep(0.010, -0.013, z)
    nrm = Vector((nx, ny, nz)).normalized()
    pt = Vector((x, y, z)) + nrm * thickness_off
    return pt, nrm


def breather_half_width(z: float) -> float:
    """Iconic Plo Koon hexagonal / tapered-diamond central intake grille half-width as a function of Z."""
    if z >= 0.056:
        t = np.clip((z - 0.056) / (0.075 - 0.056), 0.0, 1.0)
        return float(0.0168 * (1.0 - 0.54 * (t ** 1.15)))
    else:
        t = np.clip((0.056 - z) / (0.056 - 0.034), 0.0, 1.0)
        return float(0.0168 * (1.0 - 0.46 * (t ** 1.10)))


# =============================================================================
# Stage 1: Sculpted Kel Dor Cranium + Swept Sensory Flanges + Full Cheeks/Jaw
# =============================================================================


def _make_lofted_tube_obj(
    name: str,
    pts: np.ndarray,
    rx: np.ndarray,
    ryz: np.ndarray,
    radial_segs: int = 20,
    cap_ends: bool = True,
) -> bpy.types.Object:
    """Create a smooth organic lofted elliptical tube along a 3D centerline for volumetric fusion."""
    bm = bmesh.new()
    n = len(pts)
    rings = []
    for i in range(n):
        if i == 0:
            tan = pts[1] - pts[0]
        elif i == n - 1:
            tan = pts[-1] - pts[-2]
        else:
            tan = pts[i + 1] - pts[i - 1]
        tan = tan / (np.linalg.norm(tan) + 1e-12)

        side = 1.0 if pts[i, 0] >= 0.0 else -1.0
        ref_lat = np.array([side, 0.0, 0.0], dtype=np.float64)
        lat = ref_lat - np.dot(ref_lat, tan) * tan
        lat_n = np.linalg.norm(lat)
        lat = np.array([0.0, 1.0, 0.0]) if lat_n < 1e-4 else (lat / lat_n)
        binorm = np.cross(tan, lat)
        binorm /= np.linalg.norm(binorm) + 1e-12

        ring = []
        for j in range(radial_segs):
            ang = 2.0 * math.pi * j / radial_segs
            ca, sa = math.cos(ang), math.sin(ang)
            r_lat = rx[i] * (1.06 if ca > 0.0 else 0.94)
            p = pts[i] + lat * (ca * r_lat) + binorm * (sa * ryz[i])
            ring.append(bm.verts.new(Vector(p)))
        rings.append(ring)

    bm.verts.ensure_lookup_table()
    for i in range(n - 1):
        r0, r1 = rings[i], rings[i + 1]
        for j in range(radial_segs):
            jn = (j + 1) % radial_segs
            bm.faces.new((r0[j], r0[jn], r1[jn], r1[j]))

    if cap_ends:
        for end_idx, direction in ((0, -1.0), (n - 1, 1.0)):
            tan = (pts[1] - pts[0]) if end_idx == 0 else (pts[-1] - pts[-2])
            tan = tan / (np.linalg.norm(tan) + 1e-12)
            tip_r = 0.65 * min(rx[end_idx], ryz[end_idx])
            v_tip = bm.verts.new(Vector(pts[end_idx] + tan * (direction * tip_r)))
            ring = rings[end_idx]
            for j in range(radial_segs):
                jn = (j + 1) % radial_segs
                if direction < 0:
                    bm.faces.new((ring[jn], ring[j], v_tip))
                else:
                    bm.faces.new((ring[j], ring[jn], v_tip))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _build_core_cranium_mesh() -> bpy.types.Object:
    """Build the 100% original anatomically shaped alien Kel Dor cranium, full wrinkled cheeks & jaw core.
    Carefully proportioned to match ALL 3 views of ref_keldor_turnaround_v3_1798450315103.jpg:
      - Broad, noble domed cranium with subtle central sagittal apex (NO conehead!)
      - Smooth integrated forehead slope into wavy overhanging brow arches (NO protruding sausage shelf!)
      - Full, strong lower cheeks & jawline flush behind the antiox mask (ZERO daylight gap!)
      - Tight recessed alien sub-mandibular chin tucked cleanly behind the chin filter drums!
    """
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=5, radius=1.0)

    # Broad noble alien cranium & full face proportions
    for v in bm.verts:
        nx, ny, nz = v.co.x, v.co.y, v.co.z

        rx = 0.0825
        ry_front = 0.0955
        ry_back = 0.1065
        rz_top = 0.1110
        rz_bot = 0.1380

        # Upper skull: broad & dignified up to parietal dome (Z~0.19), gently crowning into apex!
        if nz > 0.25:
            t_up = smoothstep(0.25, 0.98, nz)
            rx *= 1.0 - 0.09 * t_up
            ry_back *= 1.0 - 0.05 * t_up
            ry_front *= 1.0 - 0.10 * t_up

        # Lower face: full, strong, sculpted cheeks & jaw framing the antiox mask flush!
        if nz < 0.0:
            t_dn = smoothstep(0.0, -0.92, nz)
            rx *= 1.0 - 0.21 * (t_dn ** 1.15)
            ry_front *= 1.0 - 0.14 * (t_dn ** 1.30)
            ry_back *= 1.0 - 0.48 * t_dn

        x = nx * rx
        y_center = 0.0080
        y = y_center + (ny * ry_back if ny >= 0.0 else ny * ry_front)
        z_center = 0.1160
        z = z_center + (nz * rz_top if nz >= 0.0 else nz * rz_bot)

        # 1) Sculpted Central Sagittal Crown Crest (Z_max = +0.230, heroic Episode III Plo Koon dome!)
        sag_crest = math.exp(-((x / 0.032) ** 2)) * smoothstep(0.170, 0.228, z) * smoothstep(-0.072, 0.005, y)
        z += 0.0052 * sag_crest
        par_full = (
            math.exp(-(((abs(x) - 0.044) / 0.032) ** 2))
            * math.exp(-(((z - 0.178) / 0.036) ** 2))
        )
        x += math.copysign(0.0040 * par_full, x)
        z += 0.0026 * par_full

        # 2) Heavy Integrated Overhanging Supraorbital Brow Arch (hugs closely right above goggles!)
        if y < -0.028:
            # Curves downward into fierce stern glabella (Z=0.119) and arches proudly over outer goggles (Z=0.132)
            brow_z = 0.1235 + 0.0095 * math.sin(min(1.0, abs(x) / 0.056) * math.pi * 0.85)
            brow_band = math.exp(-(((z - brow_z) / 0.0145) ** 2)) * smoothstep(0.078, 0.046, abs(x))
            y -= 0.0088 * brow_band
            z += 0.0018 * brow_band

            # Secondary forehead supraorbital cushion smoothly blending brow into forehead slope
            fore_roll = math.exp(-(((z - (brow_z + 0.017)) / 0.016) ** 2)) * smoothstep(0.074, 0.042, abs(x))
            y -= 0.0042 * fore_roll

            # Stern furrowed glabella pinch between inner goggles
            glab = math.exp(-((x / 0.013) ** 2)) * math.exp(-(((z - 0.118) / 0.014) ** 2))
            y -= 0.0052 * glab

            # Full, strong, fleshy Kel Dor cheeks & lower jaw wings hugging behind the antiox mask!
            cheek_full = (
                math.exp(-(((abs(x) - 0.053) / 0.028) ** 2))
                * math.exp(-(((z - 0.056) / 0.042) ** 2))
                * smoothstep(-0.015, -0.068, y)
            )
            x += math.copysign(0.0074 * cheek_full, x)
            y -= 0.0088 * cheek_full

            jaw_mass = (
                math.exp(-(((abs(x) - 0.043) / 0.026) ** 2))
                * math.exp(-(((z - 0.019) / 0.026) ** 2))
                * smoothstep(+0.010, -0.058, y)
            )
            x += math.copysign(0.0055 * jaw_mass, x)
            y -= 0.0072 * jaw_mass

        # 3) Deeply Recessed Curved Almond Orbital Sockets (cradling the teardrop goggles seamlessly!)
        if y < -0.038 and 0.080 < z < 0.134:
            for side in (-1.0, 1.0):
                cant = math.radians(12.5)
                dx = side * x - 0.0345
                dz = z - 0.1055
                u = dx * math.cos(cant) + dz * math.sin(cant)
                v_l = -dx * math.sin(cant) + dz * math.cos(cant)
                rx_o = 0.0222 if u >= 0.0 else 0.0198
                rz_o = 0.0132
                rad_o = math.sqrt((u / rx_o) ** 2 + (v_l / rz_o) ** 2)
                if rad_o < 1.55:
                    recess = smoothstep(1.06, 0.40, rad_o)
                    rim_roll = math.exp(-(((rad_o - 1.18) / 0.22) ** 2))
                    y += 0.0145 * recess - 0.0028 * rim_roll

        # 4) Recessed Center Snout Seat & Crisp Sub-Mandibular Jaw-to-Throat Step
        if z < 0.072 and y < -0.030:
            center_recess = math.exp(-((x / 0.028) ** 2)) * smoothstep(0.076, 0.046, z)
            y += 0.0075 * center_recess
            if z < 0.004:
                t_chin = smoothstep(0.004, -0.026, z)
                y = max(y, -0.076 + 0.028 * t_chin)

        # 5) Clean Occiput-to-Nape Curve (tucks cleanly above neck back at Y=+0.064)
        if y > 0.055 and z < 0.066:
            t_nape = smoothstep(0.066, 0.012, z)
            y -= 0.022 * t_nape * smoothstep(0.055, 0.095, y)

        v.co = Vector((x, y, z))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("_CoreCranium")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("_CoreCranium", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _build_neck_column_mesh() -> bpy.types.Object:
    """Anatomically matched muscular Kel Dor neck from Z=-0.130 into skull/jaw base Z=+0.055."""
    bm = bmesh.new()
    z_steps = 28
    rad_segs = 40
    rings = []
    for iz in range(z_steps + 1):
        t = iz / z_steps
        z = -0.130 + t * (0.058 - (-0.130))
        # Expand front & side lower neck (Z=-0.02..-0.122) by +3-4 mm (X ~ +-0.058..0.059, Y_front ~ -0.052..-0.054)
        # so the sculpted leathery Kel Dor neck cleanly covers jedi_body_male's upper neck opening with ZERO grey seam!
        t_low_neck = smoothstep(-0.015, -0.122, z)
        x_rad = (
            0.056
            + 0.0038 * t_low_neck
            - 0.0020 * smoothstep(-0.122, -0.020, z)
            + 0.008 * smoothstep(0.002, 0.055, z)
        )
        y_front = (
            -0.0510
            - 0.0040 * t_low_neck
            + 0.0010 * smoothstep(-0.122, -0.020, z)
            - 0.0210 * smoothstep(-0.018, 0.040, z)
        )
        y_back = 0.065 - 0.002 * smoothstep(-0.122, -0.020, z) + 0.009 * smoothstep(0.015, 0.055, z)
        y_mid = 0.5 * (y_front + y_back)
        y_rad = 0.5 * (y_back - y_front)

        ring = []
        for ir in range(rad_segs):
            ang = 2.0 * math.pi * ir / rad_segs
            ca, sa = math.cos(ang), math.sin(ang)
            x = ca * x_rad
            y = y_mid + sa * y_rad

            # Subtle organic sternocleidomastoid diagonal neck muscles (NO harsh horizontal rings!)
            t_neck = np.clip((z - (-0.122)) / (0.022 - (-0.122)), 0.0, 1.0)
            scm_ang = -math.pi * 0.34 + 0.54 * t_neck
            for sgn in (-1.0, 1.0):
                tx = sgn * math.cos(scm_ang) * x_rad
                ty = y_mid + math.sin(scm_ang) * y_rad
                d_scm = math.hypot(x - tx, y - ty)
                bulge = 0.0034 * math.exp(-((d_scm / 0.017) ** 2)) * math.sin(math.pi * t_neck)
                x += sgn * bulge * 0.72
                y -= bulge * 0.45

            # Subtle nape spine furrow at rear center
            if sa > 0.5:
                y -= 0.0018 * math.exp(-((x / 0.012) ** 2)) * smoothstep(-0.12, -0.01, z)

            ring.append(bm.verts.new(Vector((x, y, z))))
        rings.append(ring)

    for iz in range(z_steps):
        r0, r1 = rings[iz], rings[iz + 1]
        for ir in range(rad_segs):
            irn = (ir + 1) % rad_segs
            bm.faces.new((r0[ir], r0[irn], r1[irn], r1[ir]))

    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("_NeckColumn")
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("_NeckColumn", me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _build_sensory_flange_volumes() -> list[bpy.types.Object]:
    """Build the iconic Episode III Plo Koon massive swept convoluted lateral sensory ear-flanges!
    Seamlessly anchored into the upper temple, cheekbones & lateral skull with ZERO detached gaps
    or dark pinholes, matching Front, 3/4, AND Side Profile of ref_keldor_turnaround_v3_1798450315103.jpg!
    """
    objs: list[bpy.types.Object] = []

    # 1) Seamless Organic Base Pad anchoring the entire sensory ear-flange smoothly into the skull wall
    base_pad = [
        (0.068, -0.010, 0.156, 0.017, 0.022),
        (0.076, +0.016, 0.130, 0.022, 0.030),
        (0.076, +0.028, 0.096, 0.022, 0.031),
        (0.071, +0.024, 0.064, 0.018, 0.024),
        (0.062, +0.008, 0.046, 0.013, 0.016),
    ]

    # 2) Outer Swept C-Helix Arch (graceful sweeping rear-tilted C-scroll matching Reference Side & Front!)
    outer_c_rim = [
        (0.064, -0.016, 0.160, 0.0130, 0.0145),
        (0.078, +0.006, 0.165, 0.0145, 0.0170),
        (0.082, +0.034, 0.148, 0.0155, 0.0190),
        (0.080, +0.056, 0.114, 0.0145, 0.0195),
        (0.075, +0.060, 0.078, 0.0140, 0.0180),
        (0.074, +0.032, 0.050, 0.0145, 0.0160),
        (0.060, +0.006, 0.040, 0.0115, 0.0120),
    ]

    # 3) Main Convoluted Inner S-Lobe Pad (plump brainy/coral-like scroll filling the inner C-basin cleanly!)
    mid_s_lobe = [
        (0.076, -0.010, 0.146, 0.0145, 0.0175),
        (0.087, +0.006, 0.122, 0.0165, 0.0195),
        (0.086, +0.022, 0.092, 0.0165, 0.0195),
        (0.078, +0.012, 0.064, 0.0145, 0.0160),
        (0.066, -0.006, 0.050, 0.0115, 0.0125),
    ]

    # 4) Anterior Temporal-Cheek Fold (bridges smoothly from temple & cheekbone into sensory ear-flange!)
    front_fold = [
        (0.069, -0.028, 0.134, 0.0130, 0.0160),
        (0.081, -0.014, 0.104, 0.0150, 0.0175),
        (0.080, -0.008, 0.074, 0.0145, 0.0165),
        (0.068, -0.018, 0.050, 0.0125, 0.0145),
    ]

    # 5) Lower Outer Scalloped Wing Lobe (sleek curved bottom lobule framing the rear jawline!)
    lower_wing = [
        (0.072, +0.006, 0.074, 0.0135, 0.0145),
        (0.084, +0.018, 0.062, 0.0145, 0.0140),
        (0.076, +0.030, 0.046, 0.0135, 0.0130),
        (0.062, +0.020, 0.038, 0.0105, 0.0110),
    ]

    chains = [
        ("BasePad", base_pad),
        ("OuterC", outer_c_rim),
        ("MidS", mid_s_lobe),
        ("FrontFold", front_fold),
        ("LowerWing", lower_wing),
    ]

    for side_name, sgn in (("L", 1.0), ("R", -1.0)):
        for cname, ctrl in chains:
            mirrored = [(sgn * c[0], c[1], c[2], c[3], c[4]) for c in ctrl]
            pts, rx, ryz = catmull_rom_with_radii(mirrored, segs_per_span=10)
            objs.append(_make_lofted_tube_obj(f"_Flange_{cname}_{side_name}", pts, rx, ryz, radial_segs=20))

    return objs


def _anatomical_sculpt_pass(obj: bpy.types.Object, hood_bvh: BVHTree | None) -> None:
    """High-resolution NumPy anatomical sculpting pass on the ~115k-vert voxel-remeshed Kel Dor head."""
    me = obj.data
    n_verts = len(me.vertices)
    coords = np.empty(n_verts * 3, dtype=np.float64)
    normals = np.empty(n_verts * 3, dtype=np.float64)
    me.vertices.foreach_get("co", coords)
    me.vertices.foreach_get("normal", normals)
    P = coords.reshape((n_verts, 3))
    N = normals.reshape((n_verts, 3))
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12

    disp = np.zeros(n_verts, dtype=np.float64)

    # Build BVHTree of the exact remeshed skull so EVERY anatomical sulcus polyline is snapped
    # 100% flush onto the mesh surface before carving (guarantees smooth continuous ZBrush folds, ZERO dots/dashes!)
    bm_surf = bmesh.new()
    bm_surf.from_mesh(me)
    surf_bvh = BVHTree.FromBMesh(bm_surf)
    bm_surf.free()

    def carve_sulcus(
        ctrl_pts: list[tuple[float, float, float]],
        depth: float,
        width: float,
        lip_ratio: float = 0.55,
        symmetric: bool = True,
        taper_ends: bool = True,
        normal_align_dir: np.ndarray | None = None,
        snap_to_surface: bool = True,
        organic_wobble: float = 0.30,
    ) -> None:
        sides = (1.0, -1.0) if symmetric else (1.0,)
        for sgn in sides:
            c_pts = [(sgn * p[0], p[1], p[2]) for p in ctrl_pts]
            poly = catmull_rom_chain(c_pts, segs_per_span=8)
            if snap_to_surface:
                snapped = []
                for pt in poly:
                    loc, _, _, _ = surf_bvh.find_nearest(Vector((float(pt[0]), float(pt[1]), float(pt[2]))))
                    snapped.append((loc.x, loc.y, loc.z) if loc is not None else tuple(pt))
                poly = np.asarray(snapped, dtype=np.float64)
            dist, t_par = dist_to_polyline_3d(P, poly)
            # Subtle organic width & depth modulation so folds feel hand-sculpted & fleshy (never uniform CAD grooves!)
            r_raw = dist / width
            active = r_raw < 3.4
            if not np.any(active):
                continue
            pa = P[active]
            if organic_wobble > 0.0:
                w_noise = value_noise_3d(np.abs(pa[:, 0]) * 65.0, pa[:, 1] * 65.0, pa[:, 2] * 65.0, seed=97)
                d_mod = 1.0 + organic_wobble * w_noise
                ra = r_raw[active] / (1.0 + 0.16 * w_noise)
            else:
                d_mod = 1.0
                ra = r_raw[active]
            ta = t_par[active]
            trough = -np.exp(-(ra * ra))
            lip = lip_ratio * (ra * ra) * np.exp(-((ra / 1.65) ** 2))
            prof = (trough + lip) * d_mod
            if taper_ends:
                end_w = smoothstep(0.0, 0.16, ta) * smoothstep(1.0, 0.84, ta)
                prof *= end_w
            if normal_align_dir is not None:
                ndir = np.array([sgn * normal_align_dir[0], normal_align_dir[1], normal_align_dir[2]], dtype=np.float64)
                ndir /= np.linalg.norm(ndir) + 1e-12
                facing = np.clip(np.sum(N[active] * ndir[None, :], axis=1) + 0.40, 0.0, 1.0)
                prof *= facing
            disp[active] += depth * prof

    # --- 1) Central Vertical Forehead / Sagittal Median Cleft (soft fleshy alien median groove!) ---
    carve_sulcus(
        [
            (0.0, -0.095, 0.114),
            (0.0, -0.097, 0.136),
            (0.0, -0.090, 0.160),
            (0.0, -0.072, 0.186),
            (0.0, -0.042, 0.212),
        ],
        depth=0.0024,
        width=0.0068,
        lip_ratio=0.65,
        symmetric=False,
    )

    # --- 2) Symmetrical Lyre-Shaped / Sweeping Forehead-to-Crown Cranial Lobes (broad & fleshy!) ---
    carve_sulcus(
        [
            (0.012, -0.096, 0.138),
            (0.018, -0.088, 0.166),
            (0.030, -0.064, 0.194),
            (0.044, -0.022, 0.212),
            (0.050, +0.030, 0.205),
            (0.044, +0.080, 0.178),
        ],
        depth=0.0019,
        width=0.0076,
        lip_ratio=0.68,
        symmetric=True,
    )
    carve_sulcus(
        [
            (0.028, -0.090, 0.160),
            (0.046, -0.068, 0.184),
            (0.060, -0.030, 0.194),
            (0.064, +0.018, 0.186),
            (0.058, +0.068, 0.164),
        ],
        depth=0.0016,
        width=0.0074,
        lip_ratio=0.62,
        symmetric=True,
    )

    # --- 3) Heavy Wavy Fleshy Supraorbital Brow Folds (natural undulating brow arches, NOT hard stripes!) ---
    carve_sulcus(
        [
            (0.008, -0.098, 0.121),
            (0.028, -0.098, 0.128),
            (0.050, -0.085, 0.130),
            (0.070, -0.055, 0.124),
            (0.077, -0.024, 0.118),
        ],
        depth=0.0024,
        width=0.0056,
        lip_ratio=0.72,
        symmetric=True,
    )
    carve_sulcus(
        [
            (0.009, -0.095, 0.136),
            (0.032, -0.093, 0.144),
            (0.056, -0.076, 0.143),
            (0.072, -0.042, 0.136),
        ],
        depth=0.0020,
        width=0.0062,
        lip_ratio=0.68,
        symmetric=True,
    )
    carve_sulcus(
        [
            (0.014, -0.086, 0.154),
            (0.038, -0.080, 0.160),
            (0.060, -0.058, 0.156),
            (0.072, -0.022, 0.148),
        ],
        depth=0.0015,
        width=0.0064,
        lip_ratio=0.60,
        symmetric=True,
    )

    # --- 4) Rich Sweeping Convoluted Sensory Ear-Flange Scrolls (Front, 3/4, AND Side Profile!) ---
    # Deep continuous outer C-scroll channel framing the swept C-helix rim cleanly around the entire ear pad!
    carve_sulcus(
        [
            (0.082, -0.004, 0.156),
            (0.094, +0.022, 0.146),
            (0.096, +0.048, 0.118),
            (0.090, +0.050, 0.082),
            (0.084, +0.024, 0.056),
            (0.074, +0.000, 0.048),
        ],
        depth=0.0030,
        width=0.0060,
        lip_ratio=0.68,
        symmetric=True,
    )
    # Full-height sweeping anterior S-convolution bridging temple fold into lower sensory lobe!
    carve_sulcus(
        [
            (0.084, -0.018, 0.144),
            (0.096, -0.008, 0.124),
            (0.100, +0.006, 0.102),
            (0.095, -0.002, 0.078),
            (0.086, +0.008, 0.058),
            (0.074, -0.004, 0.048),
        ],
        depth=0.0026,
        width=0.0056,
        lip_ratio=0.66,
        symmetric=True,
    )
    # Full-height inner coral/brainy S-scroll winding down the center of the lateral sensory pad!
    carve_sulcus(
        [
            (0.090, +0.006, 0.146),
            (0.101, +0.022, 0.128),
            (0.102, +0.010, 0.108),
            (0.100, +0.028, 0.088),
            (0.092, +0.016, 0.068),
            (0.080, +0.024, 0.052),
        ],
        depth=0.0024,
        width=0.0054,
        lip_ratio=0.66,
        symmetric=True,
    )
    # Secondary curved transverse ear-pad fold linking anterior and inner scroll naturally
    carve_sulcus(
        [
            (0.088, -0.020, 0.112),
            (0.100, -0.004, 0.118),
            (0.102, +0.018, 0.112),
            (0.096, +0.038, 0.104),
        ],
        depth=0.0020,
        width=0.0052,
        lip_ratio=0.60,
        symmetric=True,
    )
    # Clean continuous posterior rim sulcus separating the swept C-helix from the occipital skull!
    carve_sulcus(
        [
            (0.070, +0.018, 0.170),
            (0.076, +0.052, 0.150),
            (0.074, +0.076, 0.112),
            (0.068, +0.076, 0.072),
            (0.060, +0.050, 0.044),
        ],
        depth=0.0032,
        width=0.0058,
        lip_ratio=0.55,
        symmetric=True,
    )

    # --- 5) Soft Organic Wrinkled Leathery Cheek & Jaw Folds (curving naturally down beside Antiox Mask!) ---
    for x0, y0, z0, x1, y1, z1, d_c in [
        (0.068, -0.062, 0.096, 0.058, -0.052, 0.018, 0.0019),
        (0.076, -0.048, 0.090, 0.066, -0.034, 0.020, 0.0018),
        (0.060, -0.074, 0.078, 0.050, -0.066, 0.012, 0.0017),
        (0.078, -0.030, 0.076, 0.068, -0.016, 0.024, 0.0016),
    ]:
        xm = 0.5 * (x0 + x1) + 0.004
        ym = 0.5 * (y0 + y1) - 0.004
        zm = 0.5 * (z0 + z1)
        carve_sulcus(
            [(x0, y0, z0), (xm, ym, zm), (x1, y1, z1)],
            depth=d_c,
            width=0.0050,
            lip_ratio=0.62,
            symmetric=True,
        )

    # --- 6) Subtle Occipital Curved Cranial Creases (back dome in Side Profile!) ---
    carve_sulcus(
        [(0.000, +0.114, 0.136), (0.028, +0.107, 0.131), (0.058, +0.088, 0.118)],
        depth=0.0015,
        width=0.0062,
        lip_ratio=0.52,
        symmetric=True,
    )
    carve_sulcus(
        [(0.000, +0.109, 0.104), (0.028, +0.101, 0.098), (0.056, +0.082, 0.088)],
        depth=0.0015,
        width=0.0060,
        lip_ratio=0.52,
        symmetric=True,
    )

    # --- 7) Subtle Diagonal Neck Sternocleidomastoid Creases ---
    carve_sulcus(
        [(0.048, +0.018, 0.024), (0.040, -0.018, -0.036), (0.022, -0.046, -0.105)],
        depth=0.0010,
        width=0.0068,
        lip_ratio=0.52,
        symmetric=True,
    )

    # --- 8) Crisp Recessed Orbital Socket Seat Matching Exact Goggle Frame Perimeter! ---
    goggle_ring_pts = []
    for k in range(33):
        th = 2.0 * math.pi * k / 32.0
        u_g, v_g = goggle_contour_uv(th)
        pt_g = orbital_frame_point(1.0, u_g, v_g, depth_off=-0.0025)
        goggle_ring_pts.append((pt_g.x, pt_g.y, pt_g.z))
    carve_sulcus(
        goggle_ring_pts,
        depth=0.0030,
        width=0.0044,
        lip_ratio=0.58,
        symmetric=True,
        taper_ends=False,
        snap_to_surface=False,
        organic_wobble=0.0,
    )

    # --- 9) Organic Leathery Hide + Sinuous Coral/Brain-Fold Relief on Lateral Sensory Ear-Flanges ---
    ax_p = np.abs(P[:, 0])
    n_macro = fbm_3d(ax_p * 34.0, P[:, 1] * 34.0, P[:, 2] * 34.0, octaves=3, seed=42)
    n_fine = fbm_3d(ax_p * 82.0, P[:, 1] * 82.0, P[:, 2] * 82.0, octaves=3, seed=109)
    # Ridged organic coral-scroll waves specifically enriching the massive lateral sensory flanges!
    coral_wave = 1.0 - np.abs(fbm_3d(ax_p * 48.0, P[:, 1] * 56.0, P[:, 2] * 46.0, octaves=3, seed=211))
    coral_wave = (coral_wave ** 1.6) - 0.48
    flange_mask = (
        smoothstep(0.072, 0.094, ax_p)
        * smoothstep(0.032, 0.068, P[:, 2])
        * smoothstep(0.172, 0.140, P[:, 2])
        * smoothstep(-0.042, -0.012, P[:, 1])
        * smoothstep(+0.075, +0.048, P[:, 1])
    )
    head_mask = smoothstep(-0.07, 0.02, P[:, 2])
    disp += (0.00090 * head_mask + 0.00095 * flange_mask) * n_macro
    disp += 0.00175 * flange_mask * coral_wave
    disp += (0.00038 * head_mask + 0.00040 * flange_mask) * n_fine

    neck_damp = smoothstep(-0.120, -0.088, P[:, 2])
    disp *= 0.25 + 0.75 * neck_damp

    P_new = P + N * disp[:, None]

    # Exact bounding envelope precision clamp (Z_max <= +0.2312m, |X| <= 0.1048m for symmetrical 0.102..0.105m flanges!)
    over_x = np.abs(P_new[:, 0]) > 0.1046
    if np.any(over_x):
        P_new[over_x, 0] = np.sign(P_new[over_x, 0]) * (0.1046 + 0.15 * (np.abs(P_new[over_x, 0]) - 0.1046))
    over_z = P_new[:, 2] > 0.2308
    if np.any(over_z):
        P_new[over_z, 2] = 0.2308 + 0.15 * (P_new[over_z, 2] - 0.2308)

    # --- 10) Exact Hood-Up Geometric Clearance Safety Guard (Margin = 5.5 mm!) ---
    if hood_bvh is not None:
        center = Vector((0.0, 0.01, 0.10))
        clamped = 0
        for i in range(n_verts):
            px, py, pz = P_new[i]
            if pz < 0.015 or py < -0.050:
                continue
            v_pos = Vector((px, py, pz))
            ray = v_pos - center
            dist = ray.length
            if dist < 1e-4:
                continue
            hit_loc, _, _, hit_dist = hood_bvh.ray_cast(center, ray.normalized(), 0.50)
            if hit_loc is not None:
                margin = 0.0055
                if dist > hit_dist - margin:
                    scale = (hit_dist - margin) / dist
                    v_safe = center + ray * scale
                    P_new[i] = (v_safe.x, v_safe.y, v_safe.z)
                    clamped += 1
        print(f"[SCULPT] Hood-up clearance safety guard gently tucked {clamped} verts (margin=5.5mm)")

    me.vertices.foreach_set("co", P_new.ravel())
    me.update()


def _compute_and_store_vertex_cavity(obj: bpy.types.Object) -> None:
    """Compute discrete signed mean curvature (concave sulcus = dark, convex ridge = bright)
    and normalized 3D position on high-res sculpt for Cycles baking.
    """
    me = obj.data
    n_verts = len(me.vertices)
    coords = np.empty(n_verts * 3, dtype=np.float64)
    normals = np.empty(n_verts * 3, dtype=np.float64)
    me.vertices.foreach_get("co", coords)
    me.vertices.foreach_get("normal", normals)
    P = coords.reshape((n_verts, 3))
    N = normals.reshape((n_verts, 3))
    N /= np.linalg.norm(N, axis=1, keepdims=True) + 1e-12

    edges = np.empty(len(me.edges) * 2, dtype=np.int32)
    me.edges.foreach_get("vertices", edges)
    e0 = edges[0::2]
    e1 = edges[1::2]

    deg = np.zeros(n_verts, dtype=np.float64)
    np.add.at(deg, e0, 1.0)
    np.add.at(deg, e1, 1.0)
    deg = np.maximum(deg, 1.0)

    def laplacian_smooth(arr: np.ndarray, iters: int) -> np.ndarray:
        cur = arr.copy()
        for _ in range(iters):
            acc = np.zeros_like(cur)
            np.add.at(acc, e0, cur[e1])
            np.add.at(acc, e1, cur[e0])
            cur = acc / deg[:, None]
        return cur

    p_s2 = laplacian_smooth(P, 2)
    p_s6 = laplacian_smooth(P, 6)
    curv_fine = np.sum((P - p_s2) * N, axis=1)
    curv_med = np.sum((P - p_s6) * N, axis=1)
    curv = curv_fine * 0.55 + curv_med * 0.45

    scale = np.percentile(np.abs(curv), 94) + 1e-6
    cav_val = np.clip(0.5 + 0.5 * np.tanh((curv / scale) * 1.40), 0.0, 1.0)

    if "Cavity" in me.color_attributes:
        me.color_attributes.remove(me.color_attributes["Cavity"])
    ca_cav = me.color_attributes.new(name="Cavity", type="FLOAT_COLOR", domain="POINT")
    cav_rgba = np.ones((n_verts, 4), dtype=np.float32)
    cav_rgba[:, 0] = cav_val
    cav_rgba[:, 1] = cav_val
    cav_rgba[:, 2] = cav_val
    ca_cav.data.foreach_set("color", cav_rgba.ravel())

    if "PosXYZ" in me.color_attributes:
        me.color_attributes.remove(me.color_attributes["PosXYZ"])
    ca_pos = me.color_attributes.new(name="PosXYZ", type="FLOAT_COLOR", domain="POINT")
    pos_rgba = np.ones((n_verts, 4), dtype=np.float32)
    pos_rgba[:, 0] = np.clip((P[:, 0] + 0.15) / 0.30, 0.0, 1.0)
    pos_rgba[:, 1] = np.clip((P[:, 1] + 0.15) / 0.30, 0.0, 1.0)
    pos_rgba[:, 2] = np.clip((P[:, 2] + 0.15) / 0.40, 0.0, 1.0)
    ca_pos.data.foreach_set("color", pos_rgba.ravel())
    me.update()
    print(f"[SCULPT] Stored Cavity & PosXYZ on {n_verts} high-res verts (curv_scale={scale:.5f}m)")


def build_keldor_head_pair(hood_bvh: BVHTree | None) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Build both KelDor_Head_HighRes (~120k tris) and clean game-ready KelDor_Head (~14.2k tris)."""
    t0 = time.time()
    parts: list[bpy.types.Object] = []
    parts.append(_build_core_cranium_mesh())
    parts.append(_build_neck_column_mesh())
    parts.extend(_build_sensory_flange_volumes())

    bpy.ops.object.select_all(action="DESELECT")
    for o in parts:
        o.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    hi_obj = bpy.context.active_object
    hi_obj.name = "KelDor_Head_HighRes"
    hi_obj.data.name = "KelDor_Head_HighRes"

    mod_remesh = hi_obj.modifiers.new("VoxelRemesh", "REMESH")
    mod_remesh.mode = "VOXEL"
    mod_remesh.voxel_size = 0.0022
    mod_remesh.adaptivity = 0.0
    mod_remesh.use_smooth_shade = True
    bpy.ops.object.modifier_apply(modifier=mod_remesh.name)

    mod_sm0 = hi_obj.modifiers.new("PreSmooth", "SMOOTH")
    mod_sm0.factor = 0.55
    mod_sm0.iterations = 5
    bpy.ops.object.modifier_apply(modifier=mod_sm0.name)

    _anatomical_sculpt_pass(hi_obj, hood_bvh)

    mod_sm1 = hi_obj.modifiers.new("PolishSmooth", "SMOOTH")
    mod_sm1.factor = 0.35
    mod_sm1.iterations = 2
    bpy.ops.object.modifier_apply(modifier=mod_sm1.name)

    set_smooth_shading(hi_obj)
    _compute_and_store_vertex_cavity(hi_obj)

    hi_tris = sum(len(p.vertices) - 2 for p in hi_obj.data.polygons)
    print(f"[HEAD] High-res sculpt ready: {len(hi_obj.data.vertices)} verts, {hi_tris} tris ({time.time() - t0:.1f}s)")

    # --- Clean Game-Ready Low-Res Mesh (~14,200 tris) ---
    lo_obj = hi_obj.copy()
    lo_obj.data = hi_obj.data.copy()
    lo_obj.name = "KelDor_Head"
    lo_obj.data.name = "KelDor_Head"
    bpy.context.scene.collection.objects.link(lo_obj)

    for attr_name in list(lo_obj.data.color_attributes.keys()):
        lo_obj.data.color_attributes.remove(lo_obj.data.color_attributes[attr_name])

    bpy.ops.object.select_all(action="DESELECT")
    lo_obj.select_set(True)
    bpy.context.view_layer.objects.active = lo_obj

    # Slice cleanly flat at Z = NECK_CAP_Z (-0.122) + triangulated planar cap
    bm = bmesh.new()
    bm.from_mesh(lo_obj.data)
    geom_all = list(bm.verts) + list(bm.edges) + list(bm.faces)
    res_bisect = bmesh.ops.bisect_plane(
        bm,
        geom=geom_all,
        dist=1e-5,
        plane_co=Vector((0.0, 0.0, NECK_CAP_Z)),
        plane_no=Vector((0.0, 0.0, 1.0)),
        clear_inner=True,
        clear_outer=False,
    )
    cut_edges = [g for g in res_bisect["geom_cut"] if isinstance(g, bmesh.types.BMEdge)]
    if cut_edges:
        res_fill = bmesh.ops.edgeloop_fill(bm, edges=cut_edges)
        cap_faces = res_fill.get("faces", [])
        for f in cap_faces:
            f.material_index = 1
        bmesh.ops.triangulate(bm, faces=cap_faces)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(lo_obj.data)
    bm.free()
    lo_obj.data.update()

    cur_tris = sum(len(p.vertices) - 2 for p in lo_obj.data.polygons)
    target_tris = 13600
    if cur_tris > target_tris:
        mod_dec = lo_obj.modifiers.new("Decimate", "DECIMATE")
        mod_dec.decimate_type = "COLLAPSE"
        mod_dec.ratio = float(target_tris) / float(cur_tris)
        mod_dec.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod_dec.name)

    # Ensure 2 material slots exist BEFORE writing material_index = 1 so Blender never clamps slot 1 -> 0!
    lo_obj.data.materials.clear()
    lo_obj.data.materials.append(None)
    lo_obj.data.materials.append(None)

    bm = bmesh.new()
    bm.from_mesh(lo_obj.data)
    for f in bm.faces:
        c = f.calc_center_median()
        if c.z <= NECK_CAP_Z + 0.0016 and f.normal.z < -0.68:
            f.material_index = 1
        else:
            f.material_index = 0
    for e in bm.edges:
        e.seam = len({f.material_index for f in e.link_faces}) > 1

    # Single continuous rear-midline seam (X ~ 0, Y > 0) from neck nape up to crown Z=+0.218
    skin_verts = [v for v in bm.verts if any(f.material_index == 0 for f in v.link_faces)]
    start_v = min(
        skin_verts,
        key=lambda v: (v.co.x ** 2) * 8.0 + (v.co.z - NECK_CAP_Z) ** 2 + (0.0 if v.co.y > 0.02 else 1.0),
    )
    end_v = min(
        skin_verts,
        key=lambda v: (v.co.x ** 2) * 8.0 + (v.co.z - 0.218) ** 2 + (v.co.y - 0.015) ** 2,
    )
    dist_map: dict[int, float] = {start_v.index: 0.0}
    prev_edge: dict[int, tuple[int, bmesh.types.BMEdge]] = {}
    pq: list[tuple[float, int]] = [(0.0, start_v.index)]
    bm.verts.ensure_lookup_table()
    while pq:
        d_cur, vi = heapq.heappop(pq)
        if vi == end_v.index:
            break
        if d_cur > dist_map.get(vi, 1e18):
            continue
        v_cur = bm.verts[vi]
        for e in v_cur.link_edges:
            vo = e.other_vert(v_cur)
            if vo.co.y < -0.020 and vo.co.z < 0.195:
                continue
            mid = 0.5 * (v_cur.co + vo.co)
            cost = e.calc_length() * (1.0 + 35.0 * abs(mid.x))
            nd = d_cur + cost
            if nd < dist_map.get(vo.index, 1e18):
                dist_map[vo.index] = nd
                prev_edge[vo.index] = (vi, e)
                heapq.heappush(pq, (nd, vo.index))

    cur_i = end_v.index
    seam_count = 0
    while cur_i in prev_edge:
        pi, pe = prev_edge[cur_i]
        pe.seam = True
        seam_count += 1
        cur_i = pi

    # Ensure zero n-gons for clean glTF tangent calculation
    ngons = [f for f in bm.faces if len(f.verts) > 4]
    if ngons:
        bmesh.ops.triangulate(bm, faces=ngons)

    bm.to_mesh(lo_obj.data)
    bm.free()
    lo_obj.data.update()
    set_smooth_shading(lo_obj)

    bpy.ops.object.select_all(action="DESELECT")
    lo_obj.select_set(True)
    bpy.context.view_layer.objects.active = lo_obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="ANGLE_BASED", margin=0.018)
    bpy.ops.object.mode_set(mode="OBJECT")

    lo_tris = sum(len(p.vertices) - 2 for p in lo_obj.data.polygons)
    print(f"[HEAD] Clean low-res KelDor_Head: {len(lo_obj.data.vertices)} verts, {lo_tris} tris, rear seam={seam_count} edges")
    return hi_obj, lo_obj


# =============================================================================
# Stage 2: Sleek Episode III Plo Koon Goggles + Compound-Curved Obsidian Lenses
# =============================================================================


def _add_hex_bolt(
    bm: bmesh.types.BMesh,
    center: Vector,
    normal: Vector,
    radius: float = 0.0018,
    height: float = 0.0014,
    sides: int = 8,
) -> None:
    n = normal.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    t1 = n.cross(ref).normalized()
    t2 = n.cross(t1).normalized()

    profile = [
        (radius * 1.15, -height * 0.6),
        (radius * 1.15, height * 0.25),
        (radius * 0.92, height * 0.95),
        (radius * 0.55, height * 1.0),
        (radius * 0.48, height * 0.52),
    ]
    rings = []
    for r, h in profile:
        ring = []
        for i in range(sides):
            ang = 2.0 * math.pi * i / sides
            p = center + n * h + (t1 * math.cos(ang) + t2 * math.sin(ang)) * r
            ring.append(bm.verts.new(p))
        rings.append(ring)

    for k in range(len(rings) - 1):
        r0, r1 = rings[k], rings[k + 1]
        for i in range(sides):
            inxt = (i + 1) % sides
            bm.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
    v_ctr = bm.verts.new(center + n * profile[-1][1])
    for i in range(sides):
        inxt = (i + 1) % sides
        bm.faces.new((rings[-1][i], rings[-1][inxt], v_ctr))


def build_goggles_and_lenses(
    bm_mask: bmesh.types.BMesh,
    bm_trim: bmesh.types.BMesh,
) -> bpy.types.Object:
    """Build sleek low-profile beveled angular almond/teardrop gunmetal goggles + outer temple lugs
    into bm_mask/bm_trim, and return KelDor_GoggleLenses (48 segs, compound-curved dark obsidian dome).
    """
    bm_lens = bmesh.new()
    n_seg = 40

    # Seated deeply (-0.0095m inside orbital socket) with crisp +0.0046m front bezel rim
    frame_profile = [
        (1.06, -0.0095),
        (1.17, -0.0022),
        (1.14, +0.0024),
        (1.04, +0.0048),
        (0.95, +0.0042),
        (0.91, +0.0004),
        (0.84, -0.0050),
    ]
    trim_profile = [
        (1.08, +0.0034),
        (1.04, +0.0052),
        (0.97, +0.0049),
        (0.95, +0.0036),
    ]

    for side in (1.0, -1.0):
        # 1) Main Beveled Gunmetal Ocular Frame
        rings_m = []
        for r_sc, d_off in frame_profile:
            ring = []
            for i in range(n_seg):
                th = 2.0 * math.pi * i / n_seg
                u, v = goggle_contour_uv(th)
                ring.append(bm_mask.verts.new(orbital_frame_point(side, u * r_sc, v * r_sc, depth_off=d_off)))
            rings_m.append(ring)

        for k in range(len(rings_m) - 1):
            r0, r1 = rings_m[k], rings_m[k + 1]
            for i in range(n_seg):
                inxt = (i + 1) % n_seg
                if side > 0:
                    bm_mask.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
                else:
                    bm_mask.faces.new((r0[inxt], r0[i], r1[i], r1[inxt]))

        # 2) Brushed Weathered-Steel Rim Accent Lip
        rings_t = []
        for r_sc, d_off in trim_profile:
            ring = []
            for i in range(n_seg):
                th = 2.0 * math.pi * i / n_seg
                u, v = goggle_contour_uv(th)
                ring.append(bm_trim.verts.new(orbital_frame_point(side, u * r_sc, v * r_sc, depth_off=d_off)))
            rings_t.append(ring)

        for k in range(len(rings_t) - 1):
            r0, r1 = rings_t[k], rings_t[k + 1]
            for i in range(n_seg):
                inxt = (i + 1) % n_seg
                if side > 0:
                    bm_trim.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
                else:
                    bm_trim.faces.new((r0[inxt], r0[i], r1[i], r1[inxt]))

        # 3) Outer Temple Mounting Lug + Dual Micro-Bolts
        tab_uv = [
            (0.0195, +0.0082),
            (0.0290, +0.0088),
            (0.0310, +0.0014),
            (0.0270, -0.0042),
            (0.0195, -0.0040),
        ]
        tab_layers = [
            (1.00, -0.0075),
            (1.04, +0.0002),
            (0.96, +0.0034),
        ]
        tab_rings = []
        cx_t, cz_t = 0.0245, 0.0022
        for sc, d_off in tab_layers:
            ring = []
            for u0, v0 in tab_uv:
                uu = cx_t + (u0 - cx_t) * sc
                vv = cz_t + (v0 - cz_t) * sc
                ring.append(bm_mask.verts.new(orbital_frame_point(side, uu, vv, depth_off=d_off)))
            tab_rings.append(ring)
        for k in range(len(tab_rings) - 1):
            r0, r1 = tab_rings[k], tab_rings[k + 1]
            m_t = len(r0)
            for i in range(m_t):
                inxt = (i + 1) % m_t
                if side > 0:
                    bm_mask.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
                else:
                    bm_mask.faces.new((r0[inxt], r0[i], r1[i], r1[inxt]))
        v_tc = bm_mask.verts.new(orbital_frame_point(side, cx_t, cz_t, depth_off=0.0034))
        last_r = tab_rings[-1]
        for i in range(len(last_r)):
            inxt = (i + 1) % len(last_r)
            if side > 0:
                bm_mask.faces.new((last_r[i], last_r[inxt], v_tc))
            else:
                bm_mask.faces.new((last_r[inxt], last_r[i], v_tc))

        for b_u, b_v in ((0.0265, 0.0048), (0.0258, -0.0008)):
            p_b = orbital_frame_point(side, b_u, b_v, depth_off=0.0034)
            p_out = orbital_frame_point(side, b_u, b_v, depth_off=0.010)
            _add_hex_bolt(bm_trim, p_b, (p_out - p_b).normalized(), radius=0.0016, height=0.0012, sides=8)

        # 4) Compound-Curved Domed Obsidian Optical Lens (recessed 2.6mm cleanly inside bezel!)
        n_rings = 7
        lens_rings = []
        for ir in range(1, n_rings + 1):
            frac = ir / float(n_rings)
            r_sc = 0.945 * frac
            dome = 0.0000 + 0.0029 * (1.0 - frac * frac)
            ring = []
            for i in range(n_seg):
                th = 2.0 * math.pi * i / n_seg
                u, v = goggle_contour_uv(th)
                ring.append(bm_lens.verts.new(orbital_frame_point(side, u * r_sc, v * r_sc, depth_off=dome)))
            lens_rings.append(ring)

        v_ctr = bm_lens.verts.new(orbital_frame_point(side, 0.0, 0.0, depth_off=0.0029))
        for i in range(n_seg):
            inxt = (i + 1) % n_seg
            if side > 0:
                bm_lens.faces.new((v_ctr, lens_rings[0][i], lens_rings[0][inxt]))
            else:
                bm_lens.faces.new((v_ctr, lens_rings[0][inxt], lens_rings[0][i]))

        for ir in range(n_rings - 1):
            r0, r1 = lens_rings[ir], lens_rings[ir + 1]
            for i in range(n_seg):
                inxt = (i + 1) % n_seg
                if side > 0:
                    bm_lens.faces.new((r0[i], r1[i], r1[inxt], r0[inxt]))
                else:
                    bm_lens.faces.new((r0[inxt], r1[inxt], r1[i], r0[i]))

    bmesh.ops.recalc_face_normals(bm_lens, faces=bm_lens.faces)
    me_lens = bpy.data.meshes.new("KelDor_GoggleLenses")
    bm_lens.to_mesh(me_lens)
    bm_lens.free()
    obj_lens = bpy.data.objects.new("KelDor_GoggleLenses", me_lens)
    bpy.context.scene.collection.objects.link(obj_lens)
    set_smooth_shading(obj_lens)
    return obj_lens


# =============================================================================
# Stage 3: Contoured Episode III Antiox Respirator Mask, Slatted Grille,
#          Outward-Angled Twin Chin Filter Drums & Corrugated Breathing Hoses
# =============================================================================


def _build_vshield_cowl(
    bm_mask: bmesh.types.BMesh,
    bm_trim: bmesh.types.BMesh,
    bm_vent: bmesh.types.BMesh,
) -> None:
    """Build the sculpted V-shield mandible respirator cowl, cheek-wing trim, rivets,
    recessed central hexagonal breather chamber, 7 angled metallic louver slats, and
    sleek compact central lower exhale port.
    """
    nu = 32
    nv = 24
    us = np.linspace(-1.0, 1.0, nu + 1)
    vs = np.linspace(0.0, 1.0, nv + 1)

    front_grid: list[list[bmesh.types.BMVert]] = []
    back_grid: list[list[bmesh.types.BMVert]] = []

    for iv, v in enumerate(vs):
        row_f = []
        row_b = []
        for iu, u in enumerate(us):
            pt_f, nrm = mask_surface_point(float(u), float(v), thickness_off=0.0)
            is_breather = False
            if 0.0345 <= pt_f.z <= 0.0745:
                bw = breather_half_width(pt_f.z)
                if abs(pt_f.x) < bw - 0.0012:
                    is_breather = True

            edge_u = smoothstep(0.84, 1.0, abs(u))
            edge_v_top = smoothstep(0.90, 1.0, v)
            edge_v_bot = smoothstep(0.10, 0.0, v)
            edge_taper = max(edge_u, edge_v_top, edge_v_bot)

            if is_breather:
                pt_f_use = pt_f - nrm * 0.0058
            else:
                pt_f_use = pt_f - nrm * (0.0015 * edge_taper)

            # Deep inward seating wall along cheeks so ZERO floating gap appears from any side angle!
            thick = 0.0085 + 0.0095 * edge_u + 0.0045 * edge_v_top
            pt_b = pt_f - nrm * thick

            row_f.append(bm_mask.verts.new(pt_f_use))
            row_b.append(bm_mask.verts.new(pt_b))
        front_grid.append(row_f)
        back_grid.append(row_b)

    for iv in range(nv):
        for iu in range(nu):
            bm_mask.faces.new((
                front_grid[iv][iu],
                front_grid[iv][iu + 1],
                front_grid[iv + 1][iu + 1],
                front_grid[iv + 1][iu],
            ))
            bm_mask.faces.new((
                back_grid[iv][iu],
                back_grid[iv + 1][iu],
                back_grid[iv + 1][iu + 1],
                back_grid[iv][iu + 1],
            ))

    for iu in range(nu):
        bm_mask.faces.new((back_grid[0][iu], back_grid[0][iu + 1], front_grid[0][iu + 1], front_grid[0][iu]))
        bm_mask.faces.new((front_grid[nv][iu], front_grid[nv][iu + 1], back_grid[nv][iu + 1], back_grid[nv][iu]))
    for iv in range(nv):
        bm_mask.faces.new((front_grid[iv][0], front_grid[iv + 1][0], back_grid[iv + 1][0], back_grid[iv][0]))
        bm_mask.faces.new((back_grid[iv][nu], back_grid[iv + 1][nu], front_grid[iv + 1][nu], front_grid[iv][nu]))

    def add_surface_trim_rail(
        uv_samples: list[tuple[float, float]],
        half_w: float,
        proud: float,
        base_off: float = -0.001,
    ) -> None:
        n_p = len(uv_samples)
        centers = []
        normals = []
        for u, v in uv_samples:
            p, n = mask_surface_point(u, v, thickness_off=0.0)
            centers.append(p)
            normals.append(n)
        rings = []
        for i in range(n_p):
            p = centers[i]
            n = normals[i]
            tan = (centers[min(n_p - 1, i + 1)] - centers[max(0, i - 1)]).normalized()
            side_v = n.cross(tan).normalized()
            prof = [
                (-half_w * 1.15, base_off),
                (-half_w * 0.65, proud),
                (+half_w * 0.65, proud),
                (+half_w * 1.15, base_off),
            ]
            rings.append([bm_trim.verts.new(p + side_v * sw + n * hh) for sw, hh in prof])
        for i in range(n_p - 1):
            r0, r1 = rings[i], rings[i + 1]
            for j in range(3):
                bm_trim.faces.new((r0[j], r0[j + 1], r1[j + 1], r1[j]))
        bm_trim.faces.new(rings[0][::-1])
        bm_trim.faces.new(rings[-1])

    # Iconic sweeping upper bat-wing arch trim under both goggles
    top_arch_uv = [(float(u), 0.955) for u in np.linspace(-0.98, 0.98, 41)]
    add_surface_trim_rail(top_arch_uv, half_w=0.0022, proud=0.0020)

    for sgn in (1.0, -1.0):
        wing_border = [(sgn * 0.94, float(v)) for v in np.linspace(0.24, 0.955, 16)]
        add_surface_trim_rail(wing_border, half_w=0.0020, proud=0.0018)
        buttress_uv = [
            (sgn * (0.14 + 0.16 * math.sin(math.pi * t) + 0.08 * (1.0 - t)), 0.14 + 0.78 * t)
            for t in np.linspace(0.0, 1.0, 18)
        ]
        add_surface_trim_rail(buttress_uv, half_w=0.0019, proud=0.0022)
        for bu, bv in ((sgn * 0.76, 0.80), (sgn * 0.72, 0.42)):
            pb, nb = mask_surface_point(bu, bv, thickness_off=0.0004)
            _add_hex_bolt(bm_trim, pb, nb, radius=0.0018, height=0.0014, sides=8)

    # --- Central Recessed Hexagonal/Diamond Breather Bezel Frame (KelDor_MaskTrim) ---
    hex_z_pts = [
        (0.0, 0.0760),
        (0.0112, 0.0710),
        (0.0180, 0.0558),
        (0.0124, 0.0372),
        (0.0, 0.0328),
        (-0.0124, 0.0372),
        (-0.0180, 0.0558),
        (-0.0112, 0.0710),
    ]

    def snout_pt(x: float, z: float, y_off: float = 0.0) -> Vector:
        y_sp = -0.1135 - 0.0055 * math.exp(-(((z - 0.084) / 0.020) ** 2))
        y_sp += 0.0140 * (smoothstep(0.086, 0.106, z) ** 1.35)
        y_sp -= 0.0018 * math.exp(-(((z - 0.054) / 0.026) ** 2))
        y_sp += 0.0155 * (smoothstep(0.016, -0.014, z) ** 1.40)
        y_lat = 0.052 * ((abs(x) / 0.048) ** 1.65)
        return Vector((x, y_sp + y_lat - y_off, z))

    frame_ring_specs = [
        (1.16, -0.0024),
        (1.12, +0.0020),
        (0.98, +0.0025),
        (0.92, -0.0050),
    ]
    hex_dense: list[tuple[float, float]] = []
    m_h = len(hex_z_pts)
    for i in range(m_h):
        p0 = hex_z_pts[i]
        p1 = hex_z_pts[(i + 1) % m_h]
        for s in range(3):
            t = s / 3.0
            hex_dense.append((p0[0] * (1.0 - t) + p1[0] * t, p0[1] * (1.0 - t) + p1[1] * t))

    cx_h, cz_h = 0.0, 0.0545
    h_rings = []
    for sc, y_off in frame_ring_specs:
        ring = []
        for hx, hz in hex_dense:
            px = cx_h + (hx - cx_h) * sc
            pz = cz_h + (hz - cz_h) * sc
            ring.append(bm_trim.verts.new(snout_pt(px, pz, y_off=y_off)))
        h_rings.append(ring)

    n_hd = len(hex_dense)
    for k in range(len(h_rings) - 1):
        r0, r1 = h_rings[k], h_rings[k + 1]
        for i in range(n_hd):
            inxt = (i + 1) % n_hd
            bm_trim.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))

    # --- Perforated Dark Carbon Backing Plate inside Breather Chamber (KelDor_VentGrille) ---
    vb_ctr = bm_vent.verts.new(snout_pt(cx_h, cz_h, y_off=-0.0044))
    vb_ring = [
        bm_vent.verts.new(snout_pt(cx_h + (hx - cx_h) * 0.96, cz_h + (hz - cz_h) * 0.96, y_off=-0.0046))
        for hx, hz in hex_dense
    ]
    for i in range(n_hd):
        inxt = (i + 1) % n_hd
        bm_vent.faces.new((vb_ctr, vb_ring[inxt], vb_ring[i]))

    # --- 7 Sharp Recessed Horizontal Angled Metallic Intake Louver Slats (KelDor_MaskTrim) ---
    slat_zs = np.linspace(0.0390, 0.0692, 7)
    for sz in slat_zs:
        hw = breather_half_width(float(sz)) * 0.97
        nx_s = 8
        xs = np.linspace(-hw, hw, nx_s)
        blade_prof = [
            (-0.0042, +0.0012),
            (+0.0008, +0.0004),
            (+0.0010, -0.0008),
            (-0.0042, -0.0004),
        ]
        s_rings = []
        for x_val in xs:
            base_p = snout_pt(float(x_val), float(sz), y_off=0.0)
            s_rings.append([
                bm_trim.verts.new(Vector((base_p.x, base_p.y - dy_f, base_p.z + dz_s)))
                for dy_f, dz_s in blade_prof
            ])
        for i in range(nx_s - 1):
            r0, r1 = s_rings[i], s_rings[i + 1]
            for j in range(4):
                jn = (j + 1) % 4
                bm_trim.faces.new((r0[j], r1[j], r1[jn], r0[jn]))
        bm_trim.faces.new(s_rings[0][::-1])
        bm_trim.faces.new(s_rings[-1])

    # --- Compact Sleek Armored Central Lower Chin Exhale Port (matching Reference Front & 3/4!) ---
    noz_origin = Vector((0.0, -0.100, -0.0030))
    noz_axis = Vector((0.0, -math.cos(math.radians(34.0)), -math.sin(math.radians(34.0)))).normalized()
    noz_t1 = Vector((1.0, 0.0, 0.0))
    noz_t2 = noz_axis.cross(noz_t1).normalized()
    n_noz = 24

    def add_lathe(bm_target: bmesh.types.BMesh, origin: Vector, axis: Vector, t1: Vector, t2: Vector,
                  profile_rz: list[tuple[float, float]], segs: int = 24, cap_front: bool = False):
        rings = []
        for r, d in profile_rz:
            ring = []
            for i in range(segs):
                ang = 2.0 * math.pi * i / segs
                p = origin + axis * d + (t1 * math.cos(ang) + t2 * math.sin(ang)) * r
                ring.append(bm_target.verts.new(p))
            rings.append(ring)
        for k in range(len(rings) - 1):
            r0, r1 = rings[k], rings[k + 1]
            for i in range(segs):
                inxt = (i + 1) % segs
                bm_target.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
        if cap_front:
            vc = bm_target.verts.new(origin + axis * profile_rz[-1][1])
            for i in range(segs):
                inxt = (i + 1) % segs
                bm_target.faces.new((rings[-1][i], rings[-1][inxt], vc))

    # Compact gunmetal chin nozzle housing (recessed & flush — NO long trumpet pipe!)
    add_lathe(
        bm_mask, noz_origin, noz_axis, noz_t1, noz_t2,
        [
            (0.0125, -0.0100),
            (0.0115, +0.0005),
            (0.0094, +0.0045),
            (0.0076, +0.0052),
            (0.0068, +0.0012),
        ],
        segs=n_noz,
    )
    add_lathe(
        bm_trim, noz_origin, noz_axis, noz_t1, noz_t2,
        [
            (0.0092, +0.0038),
            (0.0086, +0.0058),
            (0.0068, +0.0058),
            (0.0062, +0.0030),
        ],
        segs=n_noz,
    )
    add_lathe(
        bm_vent, noz_origin, noz_axis, noz_t1, noz_t2,
        [(0.0065, +0.0026), (0.0062, +0.0028)],
        segs=n_noz,
        cap_front=True,
    )


def _build_chin_drums_and_hoses(
    bm_mask: bmesh.types.BMesh,
    bm_trim: bmesh.types.BMesh,
    bm_vent: bmesh.types.BMesh,
) -> None:
    """Build twin OUTWARD-SIDEWAYS angled chin antiox filter canisters (matching Reference Front, 3/4,
    AND Side Profile circular drum silhouette!) + sleek dark-gunmetal geometrically corrugated
    breathing hoses sweeping seamlessly along the jawline into rear ear-flange coupling sockets!
    """

    def add_lathe_oriented(
        bm_target: bmesh.types.BMesh,
        origin: Vector,
        axis: Vector,
        profile: list[tuple[float, float]],
        segs: int = 32,
        cap_end: bool = False,
        cap_start: bool = False,
    ) -> None:
        a = axis.normalized()
        ref = Vector((0.0, 0.0, 1.0)) if abs(a.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        t1 = a.cross(ref).normalized()
        t2 = a.cross(t1).normalized()
        rings = []
        for r, d in profile:
            ring = []
            for i in range(segs):
                ang = 2.0 * math.pi * i / segs
                p = origin + a * d + (t1 * math.cos(ang) + t2 * math.sin(ang)) * r
                ring.append(bm_target.verts.new(p))
            rings.append(ring)
        for k in range(len(rings) - 1):
            r0, r1 = rings[k], rings[k + 1]
            for i in range(segs):
                inxt = (i + 1) % segs
                bm_target.faces.new((r0[i], r0[inxt], r1[inxt], r1[i]))
        if cap_start:
            v0 = bm_target.verts.new(origin + a * profile[0][1])
            for i in range(segs):
                inxt = (i + 1) % segs
                bm_target.faces.new((rings[0][inxt], rings[0][i], v0))
        if cap_end:
            v1 = bm_target.verts.new(origin + a * profile[-1][1])
            for i in range(segs):
                inxt = (i + 1) % segs
                bm_target.faces.new((rings[-1][i], rings[-1][inxt], v1))

    for side in (1.0, -1.0):
        # --- 1) Sculpted Twin Flanking Chin Antiox Filter Canisters ---
        # Oriented OUTWARD-FORWARD (yaw=58 deg!) so:
        #   - Front view shows the armored curved cylinder barrels flanking the chin!
        #   - 3/4 & Side views show the iconic circular stepped filter drum end-cap face-on!
        drum_origin = Vector((side * 0.0285, -0.0880, +0.0025))
        yaw = side * math.radians(58.0)
        pitch = math.radians(-8.0)
        drum_axis = Vector((
            math.sin(yaw) * math.cos(pitch),
            -math.cos(yaw) * math.cos(pitch),
            math.sin(pitch),
        )).normalized()

        # Main stepped gunmetal canister drum body (KelDor_AntioxMask, 32 segs)
        add_lathe_oriented(
            bm_mask,
            drum_origin,
            drum_axis,
            [
                (0.0150, -0.0160),  # Inner root embedded cleanly into V-shield jaw cradle!
                (0.0180, -0.0100),
                (0.0195, -0.0030),  # Heavy armored outer cylinder barrel
                (0.0185, -0.0010),  # Machined perimeter cooling groove
                (0.0185, +0.0020),
                (0.0198, +0.0040),
                (0.0198, +0.0120),
                (0.0176, +0.0155),  # Front bevel chamfer
                (0.0144, +0.0155),
                (0.0136, +0.0128),
            ],
            segs=32,
            cap_start=True,
        )

        # Brushed weathered-steel outer bevel collar & concentric domed filter cap (KelDor_MaskTrim)
        add_lathe_oriented(
            bm_trim,
            drum_origin,
            drum_axis,
            [
                (0.0178, +0.0138),
                (0.0168, +0.0164),
                (0.0142, +0.0164),
                (0.0132, +0.0132),
                (0.0098, +0.0128),
                (0.0090, +0.0152),
                (0.0048, +0.0160),
                (0.0015, +0.0162),
            ],
            segs=32,
            cap_end=True,
        )

        # Dark perforated recessed ring inside drum face (KelDor_VentGrille)
        add_lathe_oriented(
            bm_vent,
            drum_origin,
            drum_axis,
            [(0.0136, +0.0129), (0.0096, +0.0129)],
            segs=28,
        )

        # --- 2) Sleek Geometrically Corrugated Flexible Breathing Hoses (26 ribs, dark gunmetal!) ---
        # Emerges cleanly from the outer-rear side of each chin filter canister and sweeps
        # gracefully along the lower jawline into the metallic socket tucked under the ear-flange!
        hose_ctrl = [
            (side * 0.0415, -0.0790, +0.0005),
            (side * 0.0555, -0.0685, -0.0015),
            (side * 0.0655, -0.0450, +0.0040),
            (side * 0.0665, -0.0180, +0.0150),
            (side * 0.0630, +0.0040, +0.0275),
            (side * 0.0565, +0.0195, +0.0390),
        ]
        n_ribs = 24
        pts_per_rib = 4  # 4 stations per rib = crisp accordion corrugation geometry, compact tris!
        raw_curve = catmull_rom_chain(hose_ctrl, segs_per_span=28)
        seg_lens = np.linalg.norm(np.diff(raw_curve, axis=0), axis=1)
        cum_len = np.concatenate([[0.0], np.cumsum(seg_lens)])
        total_len = cum_len[-1]
        n_stations = n_ribs * pts_per_rib + 1
        s_targets = np.linspace(0.0, total_len, n_stations)
        hose_pts = np.column_stack([
            np.interp(s_targets, cum_len, raw_curve[:, 0]),
            np.interp(s_targets, cum_len, raw_curve[:, 1]),
            np.interp(s_targets, cum_len, raw_curve[:, 2]),
        ])

        rad_segs = 14
        tan0 = hose_pts[1] - hose_pts[0]
        tan0 /= np.linalg.norm(tan0) + 1e-12
        ref = np.array([0.0, 0.0, 1.0])
        u_vec = np.cross(tan0, ref)
        u_vec /= np.linalg.norm(u_vec) + 1e-12
        v_vec = np.cross(tan0, u_vec)
        v_vec /= np.linalg.norm(v_vec) + 1e-12

        hose_rings = []
        for i in range(n_stations):
            if i == 0:
                tan = hose_pts[1] - hose_pts[0]
            elif i == n_stations - 1:
                tan = hose_pts[-1] - hose_pts[-2]
            else:
                tan = hose_pts[i + 1] - hose_pts[i - 1]
            tan /= np.linalg.norm(tan) + 1e-12
            u_vec = u_vec - np.dot(u_vec, tan) * tan
            u_vec /= np.linalg.norm(u_vec) + 1e-12
            v_vec = np.cross(tan, u_vec)
            v_vec /= np.linalg.norm(v_vec) + 1e-12

            t_along = i / float(n_stations - 1)
            rib_env = smoothstep(0.03, 0.09, t_along) * smoothstep(0.97, 0.91, t_along)
            phase = 2.0 * math.pi * (i / float(pts_per_rib))
            c_rib = math.cos(phase)
            rib_wave = math.copysign(abs(c_rib) ** 0.72, c_rib)
            r_cur = 0.0067 + 0.00130 * rib_wave * rib_env

            ring = []
            for j in range(rad_segs):
                ang = 2.0 * math.pi * j / rad_segs
                p = hose_pts[i] + (u_vec * math.cos(ang) + v_vec * math.sin(ang)) * r_cur
                # Assign hose body to bm_mask (dark brushed gunmetal matching reference!)
                ring.append(bm_mask.verts.new(Vector(p)))
            hose_rings.append(ring)

        for i in range(n_stations - 1):
            r0, r1 = hose_rings[i], hose_rings[i + 1]
            for j in range(rad_segs):
                jn = (j + 1) % rad_segs
                bm_mask.faces.new((r0[j], r0[jn], r1[jn], r1[j]))

        # --- 3) Brushed Weathered-Steel Hose Coupling Collars (Front Canister Port + Rear Ear-Flange Socket!) ---
        t_start = Vector(hose_pts[2] - hose_pts[0]).normalized()
        add_lathe_oriented(
            bm_trim,
            Vector(hose_pts[0]),
            t_start,
            [
                (0.0098, -0.005),
                (0.0098, +0.003),
                (0.0088, +0.005),
                (0.0088, +0.008),
                (0.0076, +0.009),
            ],
            segs=20,
        )
        t_end = Vector(hose_pts[-1] - hose_pts[-3]).normalized()
        add_lathe_oriented(
            bm_mask,
            Vector(hose_pts[-1]),
            t_end,
            [
                (0.0082, -0.008),
                (0.0096, -0.006),
                (0.0098, -0.001),
                (0.0115, +0.002),
                (0.0115, +0.009),
                (0.0085, +0.012),
            ],
            segs=20,
            cap_end=True,
        )
        add_lathe_oriented(
            bm_trim,
            Vector(hose_pts[-1]),
            t_end,
            [
                (0.0084, -0.0095),
                (0.0098, -0.0085),
                (0.0098, -0.0055),
                (0.0084, -0.0045),
            ],
            segs=20,
        )


def build_antiox_hardware() -> tuple[bpy.types.Object, bpy.types.Object, bpy.types.Object, bpy.types.Object]:
    """Build all 4 hard-surface hardware objects with strict canonical node names & zero n-gons."""
    bm_mask = bmesh.new()
    bm_trim = bmesh.new()
    bm_vent = bmesh.new()

    obj_lenses = build_goggles_and_lenses(bm_mask, bm_trim)
    _build_vshield_cowl(bm_mask, bm_trim, bm_vent)
    _build_chin_drums_and_hoses(bm_mask, bm_trim, bm_vent)

    def finalize_hw(name: str, bm: bmesh.types.BMesh) -> bpy.types.Object:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        # Triangulate any n-gons (>4 verts) so glTF calculates smooth tangents with ZERO warnings!
        ngons = [f for f in bm.faces if len(f.verts) > 4]
        if ngons:
            bmesh.ops.triangulate(bm, faces=ngons)
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        obj = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(obj)
        set_smooth_shading(obj)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.015)
        bpy.ops.object.mode_set(mode="OBJECT")
        return obj

    obj_mask = finalize_hw("KelDor_AntioxMask", bm_mask)
    obj_trim = finalize_hw("KelDor_MaskTrim", bm_trim)
    obj_vent = finalize_hw("KelDor_VentGrille", bm_vent)

    bpy.ops.object.select_all(action="DESELECT")
    obj_lenses.select_set(True)
    bpy.context.view_layer.objects.active = obj_lenses
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")

    for o in (obj_mask, obj_trim, obj_vent, obj_lenses):
        tris = sum(len(p.vertices) - 2 for p in o.data.polygons)
        print(f"[HW] {o.name}: {len(o.data.vertices)} verts, {tris} tris")
    return obj_mask, obj_trim, obj_vent, obj_lenses


# =============================================================================
# Stage 4: Cycles High-to-Low Baking (Normal, Cavity, PosXYZ, Contact AO)
#          + 4x4 Tiled Film-Grade PBR Skin & Metal Wiring (<= 4.0 MB GLB!)
# =============================================================================


def _cycles_bake_images(
    hi_obj: bpy.types.Object,
    lo_obj: bpy.types.Object,
    occluders: list[bpy.types.Object],
    tex_dir: Path,
    res: int = 1024,
) -> dict[str, Path]:
    """Bake tangent-space Normal, Cavity, PosXYZ (High-Res -> Low-Res), and Contact AO (with mask occluders)."""
    t0 = time.time()
    tex_dir.mkdir(parents=True, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 24
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2

    mat_hi = bpy.data.materials.new("_BakeHi")
    nt_h = mat_hi.node_tree
    nt_h.nodes.clear()
    out_h = nt_h.nodes.new("ShaderNodeOutputMaterial")
    emit_h = nt_h.nodes.new("ShaderNodeEmission")
    attr_h = nt_h.nodes.new("ShaderNodeAttribute")
    attr_h.attribute_name = "Cavity"
    nt_h.links.new(attr_h.outputs["Color"], emit_h.inputs["Color"])
    nt_h.links.new(emit_h.outputs["Emission"], out_h.inputs["Surface"])
    hi_obj.data.materials.clear()
    hi_obj.data.materials.append(mat_hi)

    mat_lo = bpy.data.materials.new("_BakeLo")
    nt_l = mat_lo.node_tree
    nt_l.nodes.clear()
    out_l = nt_l.nodes.new("ShaderNodeOutputMaterial")
    bsdf_l = nt_l.nodes.new("ShaderNodeBsdfPrincipled")
    tex_node = nt_l.nodes.new("ShaderNodeTexImage")
    nt_l.links.new(bsdf_l.outputs["BSDF"], out_l.inputs["Surface"])
    nt_l.nodes.active = tex_node

    # Give slot 1 an active image node too so Cycles never logs missing-node info
    mat_cap_tmp = bpy.data.materials.new("_BakeCapTmp")
    nt_c = mat_cap_tmp.node_tree
    nt_c.nodes.clear()
    out_c = nt_c.nodes.new("ShaderNodeOutputMaterial")
    bsdf_c = nt_c.nodes.new("ShaderNodeBsdfPrincipled")
    tex_node_c = nt_c.nodes.new("ShaderNodeTexImage")
    nt_c.links.new(bsdf_c.outputs["BSDF"], out_c.inputs["Surface"])
    nt_c.nodes.active = tex_node_c

    lo_obj.data.materials.clear()
    lo_obj.data.materials.append(mat_lo)
    lo_obj.data.materials.append(mat_cap_tmp)

    mat_occ = bpy.data.materials.new("_BakeOcc")
    for o in occluders:
        o.data.materials.clear()
        o.data.materials.append(mat_occ)

    out_paths: dict[str, Path] = {}

    def run_bake(
        img_name: str,
        out_file: Path,
        bake_type: str,
        selected_to_active: bool,
        colorspace: str = "Non-Color",
        samples: int = 16,
        hide_occluders: bool = True,
        hide_hi: bool = False,
    ) -> Path:
        scene.cycles.samples = samples
        for o in occluders:
            o.hide_render = hide_occluders
        hi_obj.hide_render = hide_hi
        lo_obj.hide_render = False

        img = bpy.data.images.new(img_name, width=res, height=res, alpha=False, float_buffer=(bake_type != "NORMAL"))
        img.colorspace_settings.name = colorspace
        tex_node.image = img
        tex_node_c.image = img
        nt_l.nodes.active = tex_node
        nt_c.nodes.active = tex_node_c

        bpy.ops.object.select_all(action="DESELECT")
        if selected_to_active:
            hi_obj.select_set(True)
        lo_obj.select_set(True)
        bpy.context.view_layer.objects.active = lo_obj

        bpy.ops.object.bake(
            type=bake_type,
            use_selected_to_active=selected_to_active,
            cage_extrusion=0.012,
            max_ray_distance=0.028,
            margin=16,
            margin_type="EXTEND",
            use_clear=True,
        )
        img.filepath_raw = str(out_file)
        img.file_format = "PNG"
        img.save()
        bpy.data.images.remove(img)
        return out_file

    out_paths["normal_bake"] = run_bake(
        "_bake_nrm", tex_dir / "keldor_bake_normal.png", "NORMAL", True, "Non-Color", samples=4, hide_occluders=True
    )
    attr_h.attribute_name = "Cavity"
    out_paths["cavity_bake"] = run_bake(
        "_bake_cav", tex_dir / "keldor_bake_cavity.png", "EMIT", True, "Non-Color", samples=4, hide_occluders=True
    )
    attr_h.attribute_name = "PosXYZ"
    out_paths["pos_bake"] = run_bake(
        "_bake_pos", tex_dir / "keldor_bake_pos.png", "EMIT", True, "Non-Color", samples=2, hide_occluders=True
    )
    if scene.world is None:
        scene.world = bpy.data.worlds.new("_BakeWorld")
    scene.world.light_settings.distance = 0.058
    out_paths["ao_bake"] = run_bake(
        "_bake_ao", tex_dir / "keldor_bake_ao.png", "AO", False, "Non-Color", samples=32, hide_occluders=False, hide_hi=True
    )

    for o in occluders:
        o.hide_render = False
    hi_obj.hide_render = False
    for m in (mat_hi, mat_lo, mat_cap_tmp, mat_occ):
        bpy.data.materials.remove(m)

    print(f"[BAKE] Cycles Normal + Cavity + PosXYZ + Contact AO baked at {res}x{res} in {time.time() - t0:.1f}s")
    return out_paths


def _load_img_float(path: Path, size: tuple[int, int] | None = None) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if size is not None and im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0


def _load_tiled_float(path: Path, out_res: int, tile_repeat: int = 4) -> np.ndarray:
    """Load a seamless tileable texture and repeat it cleanly (tile_repeat x tile_repeat) into out_res x out_res!"""
    im = Image.open(path).convert("RGB")
    tile_sz = max(64, out_res // tile_repeat)
    im_small = im.resize((tile_sz, tile_sz), Image.Resampling.LANCZOS)
    arr = np.asarray(im_small, dtype=np.float64) / 255.0
    tiled = np.tile(arr, (tile_repeat + 1, tile_repeat + 1, 1))[:out_res, :out_res, :]
    return tiled


def _valid_ext_tex(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 4096:
        return False
    arr = np.asarray(Image.open(path).convert("RGB"), dtype=np.float64) / 255.0
    return bool(np.all(np.isfinite(arr)) and float(np.mean(arr)) > 0.025)


def _save_img_rgb(arr: np.ndarray, path: Path, size: tuple[int, int] | None = None) -> None:
    u8 = np.clip(np.round(arr * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    if size is not None and im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    im.save(path, "PNG", optimize=True)


def _save_img_gray(arr: np.ndarray, path: Path, size: tuple[int, int] | None = None) -> None:
    u8 = np.clip(np.round(arr * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="L")
    if size is not None and im.size != size:
        im = im.resize(size, Image.Resampling.LANCZOS)
    im.save(path, "PNG", optimize=True)


def _copy_resized_png(src: Path, dst: Path, max_dim: int = 512) -> Path:
    im = Image.open(src).convert("RGB")
    if max(im.size) > max_dim:
        im = im.resize((max_dim, max_dim), Image.Resampling.LANCZOS)
    im.save(dst, "PNG", optimize=True)
    return dst


def synthesize_keldor_pbr_textures(bakes: dict[str, Path], out_dir: Path) -> dict[str, Path]:
    """Composite museum-grade Kel Dor leathery skin PBR maps using 4x4-tiled lossless v1320_keldor_tex
    hide maps + true Cycles High-Res Normal, Cavity & Contact AO, plus wire all lossless metal & vent PBR maps!
    """
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    res = 1024

    cav = _load_img_float(bakes["cavity_bake"], (res, res))[:, :, 0]
    ao = _load_img_float(bakes["ao_bake"], (res, res))[:, :, 0]
    pos_rgb = _load_img_float(bakes["pos_bake"], (res, res))
    nrm_bake = _load_img_float(bakes["normal_bake"], (res, res))

    X = pos_rgb[:, :, 0] * 0.30 - 0.15
    Y = pos_rgb[:, :, 1] * 0.30 - 0.15
    Z = pos_rgb[:, :, 2] * 0.40 - 0.15
    ax = np.abs(X)

    # Organic macro skin mottling (3D seamless via baked PosXYZ)
    mottle_macro = fbm_3d(X * 24.0, Y * 24.0, Z * 24.0, octaves=4, seed=71)
    pebble_mid = fbm_3d(X * 85.0, Y * 85.0, Z * 85.0, octaves=3, seed=131)

    # --- 1) Kel Dor Skin Albedo (keldor_skin_baked_bc.png) ---
    # Use 4x4 tiled seamless v1320_keldor_tex/keldor_skin_bc.png so leather pore scale is 100% realistic!
    ext_skin_bc = EXT_TEX_DIR / "keldor_skin_bc.png"
    ext_skin_n = EXT_TEX_DIR / "keldor_skin_n.png"
    ext_skin_r = EXT_TEX_DIR / "keldor_skin_r.png"

    if _valid_ext_tex(ext_skin_bc):
        print(f"[TEX] Wiring 4x4-tiled {ext_skin_bc.name} + true Cycles Cavity (0.64) + Contact AO!")
        # Preserve exact calibrated deep weathered burnt-ochre / saddle-terracotta ~(0.45, 0.23, 0.105)
        base_col = _load_tiled_float(ext_skin_bc, res, tile_repeat=4)
    else:
        col_mid = np.array([0.450, 0.230, 0.105], dtype=np.float64)
        base_col = np.broadcast_to(col_mid, (res, res, 3)).copy()

    # Subtle natural regional tone shifts matching ref_keldor_turnaround_v3_1798450315103.jpg
    # Calibrated for Godot tonemap_exposure=1.38 + close saber lights (rich burnt-ochre, NEVER pale peach!)
    crown_w = smoothstep(0.13, 0.225, Z)
    neck_w = smoothstep(0.01, -0.095, Z)
    flange_w = smoothstep(0.072, 0.098, ax) * smoothstep(0.02, 0.08, Z)

    col_crown_warm = np.array([0.520, 0.275, 0.125], dtype=np.float64)
    col_flange_deep = np.array([0.380, 0.185, 0.082], dtype=np.float64)
    col_neck_deep = np.array([0.330, 0.155, 0.068], dtype=np.float64)

    base_col = base_col * (1.0 - 0.16 * crown_w[:, :, None]) + col_crown_warm * (0.16 * crown_w[:, :, None])
    base_col = base_col * (1.0 - 0.22 * flange_w[:, :, None]) + col_flange_deep * (0.22 * flange_w[:, :, None])
    base_col = base_col * (1.0 - 0.32 * neck_w[:, :, None]) + col_neck_deep * (0.32 * neck_w[:, :, None])

    mottle_shift = 0.038 * mottle_macro + 0.020 * pebble_mid
    base_col[:, :, 0] += mottle_shift * 1.00
    base_col[:, :, 1] += mottle_shift * 0.62
    base_col[:, :, 2] += mottle_shift * 0.30
    base_col = np.clip(base_col, 0.0, 1.0)

    # Composite TRUE Cycles High-Res Cavity (cavity_darken=0.64 into deep dark-umber sulci (0.15, 0.065, 0.030))
    # so EVERY cranial ridge, brow fold, sensory flange crease & mask contact shadow pops in live Vulkan!
    cavity_darken = 0.64
    sulcus_dark = smoothstep(0.47, 0.08, cav)
    ridge_bright = smoothstep(0.58, 0.90, cav)
    col_sulcus = np.array([0.150, 0.065, 0.030], dtype=np.float64)
    col_crest_hi = np.array([0.575, 0.325, 0.155], dtype=np.float64)

    skin_bc = base_col * (1.0 - cavity_darken * sulcus_dark[:, :, None]) + col_sulcus * (cavity_darken * sulcus_dark[:, :, None])
    skin_bc = skin_bc * (1.0 - 0.20 * ridge_bright[:, :, None]) + col_crest_hi * (0.20 * ridge_bright[:, :, None])

    # True Cycles Physical Contact AO (goggle socket rim, mask cheek wings, ear-flange undercuts, sub-jaw shadow!)
    ao_soft = np.clip(ao ** 1.65, 0.12, 1.0)
    ao_tint = np.stack([ao_soft ** 0.90, ao_soft ** 1.12, ao_soft ** 1.32], axis=2)
    skin_bc = np.clip(skin_bc * ao_tint, 0.0, 1.0)

    # Natural sub-mandibular under-jaw shadow gradient separating jaw from neck cleanly
    jaw_under = smoothstep(0.012, -0.022, Z) * smoothstep(-0.095, -0.042, Z) * smoothstep(0.025, -0.055, Y)
    skin_bc *= 1.0 - 0.18 * jaw_under[:, :, None]
    skin_bc = np.clip(skin_bc, 0.0, 1.0)

    p_skin_bc = out_dir / "keldor_skin_baked_bc.png"
    _save_img_rgb(skin_bc, p_skin_bc, size=(832, 832))

    # --- 2) Kel Dor Skin Roughness (384x384 compact lossless grayscale PNG, strictly matte leather 0.64-0.84!) ---
    if _valid_ext_tex(ext_skin_r):
        skin_r = _load_tiled_float(ext_skin_r, res, tile_repeat=4)[:, :, 0]
        skin_r = np.clip(skin_r + 0.085 * sulcus_dark - 0.060 * ridge_bright + 0.055 * (1.0 - ao_soft), 0.64, 0.84)
    else:
        skin_r = np.clip(0.735 - 0.070 * ridge_bright + 0.095 * sulcus_dark + 0.055 * (1.0 - ao_soft), 0.64, 0.84)
    p_skin_r = out_dir / "keldor_skin_r.png"
    _save_img_gray(skin_r, p_skin_r, size=(384, 384))
    print(
        f"[TEX] Baked Skin BC mean=({skin_bc[:,:,0].mean():.3f},{skin_bc[:,:,1].mean():.3f},{skin_bc[:,:,2].mean():.3f}) "
        f"p05=({np.percentile(skin_bc[:,:,0],5):.3f},{np.percentile(skin_bc[:,:,1],5):.3f},{np.percentile(skin_bc[:,:,2],5):.3f}) "
        f"p95=({np.percentile(skin_bc[:,:,0],95):.3f},{np.percentile(skin_bc[:,:,1],95):.3f},{np.percentile(skin_bc[:,:,2],95):.3f}) | "
        f"Skin R mean={skin_r.mean():.3f} ({skin_r.min():.2f}-{skin_r.max():.2f})"
    )

    # --- 3) Kel Dor Skin Normal (704x704 lossless PNG: Cycles High-Res Normal + 4x4 Leather Pore Detail!) ---
    n_base = nrm_bake * 2.0 - 1.0
    if _valid_ext_tex(ext_skin_n):
        n_det = _load_tiled_float(ext_skin_n, res, tile_repeat=4) * 2.0 - 1.0
        n_vec = np.stack([
            n_base[:, :, 0] + n_det[:, :, 0] * 0.34,
            n_base[:, :, 1] + n_det[:, :, 1] * 0.34,
            np.maximum(0.05, n_base[:, :, 2]),
        ], axis=2)
    else:
        n_vec = n_base
    n_vec /= np.linalg.norm(n_vec, axis=2, keepdims=True) + 1e-8
    p_skin_n = out_dir / "keldor_skin_n.png"
    _save_img_rgb(np.clip(n_vec * 0.5 + 0.5, 0.0, 1.0), p_skin_n, size=(704, 704))

    # --- 4) Wire External v1320_keldor_tex Gunmetal, Weathered Steel & Vent Grille Maps (Lossless PNG, <=4MB GLB!) ---
    tex_out: dict[str, Path] = {
        "skin_bc": p_skin_bc,
        "skin_n": p_skin_n,
        "skin_r": p_skin_r,
    }

    ext_gm_bc = EXT_TEX_DIR / "keldor_gunmetal_bc.png"
    ext_gm_orm = EXT_TEX_DIR / "keldor_gunmetal_orm.png"
    ext_gm_n = EXT_TEX_DIR / "keldor_gunmetal_n.png"
    if _valid_ext_tex(ext_gm_bc) and _valid_ext_tex(ext_gm_orm) and _valid_ext_tex(ext_gm_n):
        print("[TEX] Wiring external v1320_keldor_tex Gunmetal PBR maps (384x384 lossless PNG)!")
        tex_out["gm_bc"] = _copy_resized_png(ext_gm_bc, out_dir / "keldor_gunmetal_bc.png", 384)
        tex_out["gm_orm"] = _copy_resized_png(ext_gm_orm, out_dir / "keldor_gunmetal_orm.png", 384)
        tex_out["gm_n"] = _copy_resized_png(ext_gm_n, out_dir / "keldor_gunmetal_n.png", 384)

    ext_st_bc = EXT_TEX_DIR / "keldor_steel_bc.png"
    ext_st_orm = EXT_TEX_DIR / "keldor_steel_orm.png"
    ext_st_n = EXT_TEX_DIR / "keldor_steel_n.png"
    if _valid_ext_tex(ext_st_bc) and _valid_ext_tex(ext_st_orm) and _valid_ext_tex(ext_st_n):
        print("[TEX] Wiring external v1320_keldor_tex Weathered Steel PBR maps (256x256 lossless PNG)!")
        tex_out["st_bc"] = _copy_resized_png(ext_st_bc, out_dir / "keldor_steel_bc.png", 256)
        tex_out["st_orm"] = _copy_resized_png(ext_st_orm, out_dir / "keldor_steel_orm.png", 256)
        tex_out["st_n"] = _copy_resized_png(ext_st_n, out_dir / "keldor_steel_n.png", 256)

    ext_gr_bc = EXT_TEX_DIR / "keldor_grille_bc.png"
    ext_gr_orm = EXT_TEX_DIR / "keldor_grille_orm.png"
    ext_gr_n = EXT_TEX_DIR / "keldor_grille_n.png"
    if _valid_ext_tex(ext_gr_bc) and _valid_ext_tex(ext_gr_orm) and _valid_ext_tex(ext_gr_n):
        print("[TEX] Wiring external v1320_keldor_tex Vent Grille PBR maps (192x192 lossless PNG)!")
        tex_out["vent_bc"] = _copy_resized_png(ext_gr_bc, out_dir / "keldor_vent_bc.png", 192)
        tex_out["vent_orm"] = _copy_resized_png(ext_gr_orm, out_dir / "keldor_vent_orm.png", 192)
        tex_out["vent_n"] = _copy_resized_png(ext_gr_n, out_dir / "keldor_vent_n.png", 192)

    print(f"[TEX] All Kel Dor PBR maps ready in {time.time() - t0:.1f}s -> {out_dir}")
    return tex_out


def _load_packed_image(path: Path, colorspace: str = "sRGB") -> bpy.types.Image:
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = colorspace
    try:
        img.pack()
    except Exception:
        pass
    return img


def wire_canonical_materials(
    obj_head: bpy.types.Object,
    obj_mask: bpy.types.Object,
    obj_trim: bpy.types.Object,
    obj_vent: bpy.types.Object,
    obj_lenses: bpy.types.Object,
    tex: dict[str, Path],
) -> None:
    """Create & assign all 6 canonical PBR materials matching exact naming contract."""

    def make_pbr_mat(
        name: str,
        bc_path: Path | None = None,
        n_path: Path | None = None,
        r_path: Path | None = None,
        orm_path: Path | None = None,
        uv_scale: float = 1.0,
        base_color: tuple[float, float, float] = (0.5, 0.5, 0.5),
        metallic: float = 0.0,
        roughness: float = 0.5,
        normal_str: float = 1.0,
        spec_ior: float = 0.5,
        coat: float = 0.0,
        coat_roughness: float = 0.04,
    ) -> bpy.types.Material:
        mat = bpy.data.materials.new(name)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = spec_ior
        if coat > 0.0 and "Coat Weight" in bsdf.inputs:
            bsdf.inputs["Coat Weight"].default_value = coat
            bsdf.inputs["Coat Roughness"].default_value = coat_roughness
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        uv_out = None
        if abs(uv_scale - 1.0) > 1e-4:
            tc = nt.nodes.new("ShaderNodeTexCoord")
            mp = nt.nodes.new("ShaderNodeMapping")
            mp.inputs["Scale"].default_value = (uv_scale, uv_scale, 1.0)
            nt.links.new(tc.outputs["UV"], mp.inputs["Vector"])
            uv_out = mp.outputs["Vector"]

        if bc_path is not None and bc_path.exists():
            t_bc = nt.nodes.new("ShaderNodeTexImage")
            t_bc.image = _load_packed_image(bc_path, "sRGB")
            if uv_out is not None:
                nt.links.new(uv_out, t_bc.inputs["Vector"])
            nt.links.new(t_bc.outputs["Color"], bsdf.inputs["Base Color"])

        if orm_path is not None and orm_path.exists():
            t_orm = nt.nodes.new("ShaderNodeTexImage")
            t_orm.image = _load_packed_image(orm_path, "Non-Color")
            if uv_out is not None:
                nt.links.new(uv_out, t_orm.inputs["Vector"])
            sep = nt.nodes.new("ShaderNodeSeparateColor")
            nt.links.new(t_orm.outputs["Color"], sep.inputs["Color"])
            nt.links.new(sep.outputs["Green"], bsdf.inputs["Roughness"])
            nt.links.new(sep.outputs["Blue"], bsdf.inputs["Metallic"])
        elif r_path is not None and r_path.exists():
            t_r = nt.nodes.new("ShaderNodeTexImage")
            t_r.image = _load_packed_image(r_path, "Non-Color")
            if uv_out is not None:
                nt.links.new(uv_out, t_r.inputs["Vector"])
            nt.links.new(t_r.outputs["Color"], bsdf.inputs["Roughness"])

        if n_path is not None and n_path.exists():
            t_n = nt.nodes.new("ShaderNodeTexImage")
            t_n.image = _load_packed_image(n_path, "Non-Color")
            if uv_out is not None:
                nt.links.new(uv_out, t_n.inputs["Vector"])
            nmap = nt.nodes.new("ShaderNodeNormalMap")
            nmap.inputs["Strength"].default_value = normal_str
            nt.links.new(t_n.outputs["Color"], nmap.inputs["Color"])
            nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

        return mat

    mat_skin = make_pbr_mat(
        "KelDor_Skin",
        bc_path=tex["skin_bc"],
        n_path=tex["skin_n"],
        r_path=tex["skin_r"],
        metallic=0.0,
        roughness=0.74,
        normal_str=1.15,
        spec_ior=0.24,
    )
    mat_neckcap = make_pbr_mat(
        "KelDor_NeckCap",
        base_color=(0.035, 0.028, 0.024),
        metallic=0.0,
        roughness=0.95,
        spec_ior=0.10,
    )
    mat_gunmetal = make_pbr_mat(
        "KelDor_Gunmetal",
        bc_path=tex.get("gm_bc"),
        n_path=tex.get("gm_n"),
        orm_path=tex.get("gm_orm"),
        uv_scale=2.2,
        base_color=(0.24, 0.26, 0.29),
        metallic=0.86,
        roughness=0.39,
        normal_str=0.62,
        spec_ior=0.50,
    )
    mat_steel = make_pbr_mat(
        "KelDor_WeatheredSteel",
        bc_path=tex.get("st_bc"),
        n_path=tex.get("st_n"),
        orm_path=tex.get("st_orm"),
        uv_scale=2.5,
        base_color=(0.38, 0.39, 0.38),
        metallic=0.88,
        roughness=0.33,
        normal_str=0.52,
        spec_ior=0.55,
    )
    mat_vent = make_pbr_mat(
        "KelDor_VentMesh",
        bc_path=tex.get("vent_bc"),
        n_path=tex.get("vent_n"),
        orm_path=tex.get("vent_orm"),
        uv_scale=1.6,
        base_color=(0.08, 0.09, 0.10),
        metallic=0.55,
        roughness=0.55,
        normal_str=0.85,
        spec_ior=0.35,
    )
    # Ultra-deep polarized obsidian glass (crisp curved Fresnel glint, dark jet-black core!)
    mat_lens = make_pbr_mat(
        "KelDor_OpticalLens",
        base_color=(0.002, 0.0025, 0.0035),
        metallic=0.0,
        roughness=0.05,
        spec_ior=0.55,
        coat=0.90,
        coat_roughness=0.03,
    )

    obj_head.data.materials.clear()
    obj_head.data.materials.append(mat_skin)
    obj_head.data.materials.append(mat_neckcap)

    # Guarantee flat bottom neck-cap polygons carry material slot 1 (KelDor_NeckCap)
    neck_cap_faces = 0
    for poly in obj_head.data.polygons:
        if poly.center.z <= NECK_CAP_Z + 0.0018 and poly.normal.z < -0.65:
            poly.material_index = 1
            neck_cap_faces += 1
        else:
            poly.material_index = 0
    obj_head.data.update()
    print(f"[MAT] KelDor_Head assigned KelDor_Skin + KelDor_NeckCap ({neck_cap_faces} cap faces)")

    obj_mask.data.materials.clear()
    obj_mask.data.materials.append(mat_gunmetal)

    obj_trim.data.materials.clear()
    obj_trim.data.materials.append(mat_steel)

    obj_vent.data.materials.clear()
    obj_vent.data.materials.append(mat_vent)

    obj_lenses.data.materials.clear()
    obj_lenses.data.materials.append(mat_lens)


# =============================================================================
# Stage 5: Verification, Export (<= 4.0 MB) & 4-Panel Studio EEVEE Visual Audit
# =============================================================================


def verify_naming_and_bounds(export_objs: list[bpy.types.Object], hood_bvh: BVHTree | None) -> dict:
    total_tris = 0
    total_verts = 0
    bmin = Vector((1e9, 1e9, 1e9))
    bmax = Vector((-1e9, -1e9, -1e9))

    for o in export_objs:
        for nm in (o.name, o.data.name):
            low = nm.lower()
            for bad in FORBIDDEN_TOKENS:
                assert bad not in low, f"FORBIDDEN token '{bad}' in name '{nm}'!"
        for m in o.data.materials:
            if m is None:
                continue
            low_m = m.name.lower()
            for bad in FORBIDDEN_TOKENS:
                assert bad not in low_m, f"FORBIDDEN token '{bad}' in material name '{m.name}'!"
        total_verts += len(o.data.vertices)
        total_tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
        for v in o.data.vertices:
            wp = o.matrix_world @ v.co
            bmin.x, bmin.y, bmin.z = min(bmin.x, wp.x), min(bmin.y, wp.y), min(bmin.z, wp.z)
            bmax.x, bmax.y, bmax.z = max(bmax.x, wp.x), max(bmax.y, wp.y), max(bmax.z, wp.z)

    protrude_count = 0
    tested_count = 0
    max_excess = -1.0
    min_clearance = 1.0
    if hood_bvh is not None:
        center = Vector((0.0, 0.01, 0.10))
        for o in export_objs:
            for v in o.data.vertices:
                wp = o.matrix_world @ v.co
                if wp.z < 0.01 or wp.y < -0.055:
                    continue
                tested_count += 1
                ray = wp - center
                dist = ray.length
                if dist < 1e-4:
                    continue
                hit_loc, _, _, hit_dist = hood_bvh.ray_cast(center, ray.normalized(), 0.50)
                if hit_loc is not None:
                    excess = dist - hit_dist
                    clearance = hit_dist - dist
                    min_clearance = min(min_clearance, clearance)
                    max_excess = max(max_excess, excess)
                    if excess > 0.002:
                        protrude_count += 1

    stats = {
        "verts": total_verts,
        "tris": total_tris,
        "bbox_min": [round(bmin.x, 4), round(bmin.y, 4), round(bmin.z, 4)],
        "bbox_max": [round(bmax.x, 4), round(bmax.y, 4), round(bmax.z, 4)],
        "hood_protrude": protrude_count,
        "hood_tested": tested_count,
        "hood_min_clearance_mm": round(min_clearance * 1000.0, 2),
        "hood_max_excess_mm": round(max(0.0, max_excess) * 1000.0, 2),
        "hood_compatible": protrude_count == 0,
    }
    print(
        f"[AUDIT] Total: {total_verts} verts, {total_tris} tris | "
        f"BBox X=[{bmin.x:+.4f},{bmax.x:+.4f}] Y=[{bmin.y:+.4f},{bmax.y:+.4f}] Z=[{bmin.z:+.4f},{bmax.z:+.4f}] | "
        f"Hood-Up: protruding={protrude_count}/{tested_count}, min_clear={stats['hood_min_clearance_mm']}mm"
    )
    return stats


def export_head_glb(export_objs: list[bpy.types.Object], out_path: Path) -> float:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in export_objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = export_objs[0]

    bpy.ops.export_scene.gltf(
        filepath=str(out_path),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_yup=True,
    )
    mb = out_path.stat().st_size / (1024.0 * 1024.0)
    print(f"[EXPORT] Wrote {out_path} ({mb:.2f} MB)")
    if mb > MAX_GLB_MB:
        raise RuntimeError(f"Exported GLB exceeds {MAX_GLB_MB} MB limit: {mb:.2f} MB")
    return mb


def render_4panel_audit(glb_path: Path, audit_png: Path, stats: dict) -> None:
    """Render a crisp 4-panel Blender EEVEE visual audit matching ref_keldor_turnaround_v3_1798450315103.jpg."""
    reset_scene()
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 760
    scene.render.resolution_y = 760
    scene.render.image_settings.file_format = "PNG"
    scene.eevee.taa_render_samples = 32
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.15

    world = bpy.data.worlds.new("AuditStudio")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.042, 0.048, 0.058, 1.0)
        bg.inputs["Strength"].default_value = 0.62

    def add_area_light(name: str, loc: tuple[float, float, float], col: tuple[float, float, float], energy: float, size: float):
        ld = bpy.data.lights.new(name, "AREA")
        ld.color = col
        ld.energy = energy
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lo.location = Vector(loc)
        lo.rotation_euler = (Vector((0.0, 0.0, 0.085)) - lo.location).to_track_quat("-Z", "Y").to_euler()
        scene.collection.objects.link(lo)

    add_area_light("Key", (-0.52, -0.78, 0.48), (1.0, 0.92, 0.82), 34.0, 0.55)
    add_area_light("Fill", (0.72, -0.58, 0.22), (0.68, 0.80, 1.0), 13.0, 0.85)
    add_area_light("RimL", (-0.58, 0.75, 0.45), (1.0, 0.84, 0.66), 28.0, 0.55)
    add_area_light("RimR", (0.58, 0.75, 0.45), (0.80, 0.88, 1.0), 22.0, 0.55)

    bpy.ops.import_scene.gltf(filepath=str(glb_path))

    cam_d = bpy.data.cameras.new("AuditCam")
    cam_d.lens = 85.0
    cam_o = bpy.data.objects.new("AuditCam", cam_d)
    scene.collection.objects.link(cam_o)
    scene.camera = cam_o

    def render_view(pos: tuple[float, float, float], target: tuple[float, float, float], out_p: Path) -> Path:
        cam_o.location = Vector(pos)
        cam_o.rotation_euler = (Vector(target) - cam_o.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = str(out_p)
        bpy.ops.render.render(write_still=True)
        return out_p

    tmp_dir = WORK_TEX_DIR / "_audit_panels"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    p_front = render_view((0.00, -0.78, 0.085), (0.00, 0.00, 0.075), tmp_dir / "p1_front.png")
    p_34 = render_view((-0.44, -0.64, 0.105), (0.00, 0.00, 0.075), tmp_dir / "p2_34.png")
    p_side = render_view((-0.78, 0.01, 0.085), (0.00, 0.01, 0.075), tmp_dir / "p3_side.png")

    if HOOD_UP_GLB.exists():
        bpy.ops.import_scene.gltf(filepath=str(HOOD_UP_GLB))
    p_hood = render_view((-0.48, -0.74, 0.145), (0.00, 0.02, 0.080), tmp_dir / "p4_hood.png")

    pw, ph = 720, 720
    pad = 16
    hdr = 56
    canvas = Image.new("RGB", (2 * pw + 3 * pad, hdr + 2 * ph + 3 * pad), (14, 17, 23))
    draw = ImageDraw.Draw(canvas)
    try:
        font_t = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 24)
        font_l = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 18)
    except Exception:
        font_t = ImageFont.load_default()
        font_l = font_t

    title = (
        f"Kel Dor Jedi Master (Plo Koon) — {stats['tris']:,} tris | {stats['size_mb']:.2f} MB | "
        f"Hood-Up: {stats['hood_protrude']}/{stats['hood_tested']} clip (min clear {stats['hood_min_clearance_mm']:.1f} mm)"
    )
    draw.text((pad, 14), title, fill=(238, 198, 138), font=font_t)

    panels = [
        ("1. Front Profile", p_front),
        ("2. 3/4 Hero Portrait", p_34),
        ("3. Side Profile", p_side),
        (f"4. Hood-Up Fit Check (Protruding: {stats['hood_protrude']})", p_hood),
    ]
    for i, (label, path) in enumerate(panels):
        r, c = divmod(i, 2)
        x = pad + c * (pw + pad)
        y = hdr + pad + r * (ph + pad)
        im = Image.open(path).convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS)
        canvas.paste(im, (x, y))
        draw.rectangle([x, y + ph - 34, x + pw, y + ph], fill=(10, 13, 18))
        draw.text((x + 12, y + ph - 27), label, fill=(242, 230, 206), font=font_l)

    audit_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(audit_png, "PNG")
    print(f"[AUDIT] Saved 4-panel EEVEE audit -> {audit_png}")


# =============================================================================
# Main Build Entrypoint
# =============================================================================


def main() -> None:
    t_start = time.time()
    print("=" * 78)
    print("BUILDING MUSEUM-GRADE KEL DOR JEDI MASTER HEAD (EPISODE III PLO KOON) v4")
    print("=" * 78)

    reset_scene()
    hood_bvh = load_hood_bvh()

    hi_head, lo_head = build_keldor_head_pair(hood_bvh)
    obj_mask, obj_trim, obj_vent, obj_lenses = build_antiox_hardware()
    hw_objs = [obj_mask, obj_trim, obj_vent, obj_lenses]

    bakes = _cycles_bake_images(hi_head, lo_head, hw_objs, WORK_TEX_DIR, res=1024)
    tex_maps = synthesize_keldor_pbr_textures(bakes, WORK_TEX_DIR)
    wire_canonical_materials(lo_head, obj_mask, obj_trim, obj_vent, obj_lenses, tex_maps)

    OUT_BLEND.parent.mkdir(parents=True, exist_ok=True)
    hi_head.hide_viewport = True
    hi_head.hide_render = True
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT_BLEND))
    print(f"[BLEND] Saved master sculpt blend -> {OUT_BLEND}")

    bpy.data.objects.remove(hi_head, do_unlink=True)
    export_objs = [lo_head, obj_mask, obj_trim, obj_vent, obj_lenses]

    stats = verify_naming_and_bounds(export_objs, hood_bvh)
    stats["size_mb"] = round(export_head_glb(export_objs, OUT_GLB), 2)
    render_4panel_audit(OUT_GLB, OUT_AUDIT, stats)

    print("=" * 78)
    print(
        f"[DONE] head_keldor.glb ({stats['size_mb']:.2f} MB, {stats['tris']:,} tris, "
        f"hood_protrude={stats['hood_protrude']}/{stats['hood_tested']}) in {time.time() - t_start:.1f}s"
    )
    print("=" * 78)


if __name__ == "__main__":
    main()
