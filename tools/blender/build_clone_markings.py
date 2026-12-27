"""
Order 66: Fall of the Temple — Battlefront II (2017) Modular Clone Armor PBR & Marking Mask Pipeline.

Reads clone_501st.glb directly (exact 3D vertex positions, normals, bone weights, and UVs) together
with the base armor/helmet albedo maps, and generates:
  1. assets/characters/clone_modular/clone_shiny_armor_bc.png  (1024x1024 clean Battlefront II plastoid white)
  2. assets/characters/clone_modular/clone_shiny_helmet_bc.png (1024x1024 clean Battlefront II helmet white)
  3. assets/characters/clone_modular/clone_armor_part_wear.png (R=Torso, G=Legs, B=Battlefront II chipping/wear, A=Paintable)
  4. assets/characters/clone_modular/clone_helmet_wear.png     (R=Helmet, G=1, B=Battlefront II chipping/wear, A=Paintable)
  5. assets/characters/clone_modular/clone_helmet_masks_a.png  (R=501st, G=Shock Guard, B=212th, A=41st)
  6. assets/characters/clone_modular/clone_helmet_masks_b.png  (R=Commander/Bly, G=Wolfpack/Veteran, B=Captain Rex, A=ARC Trooper)
  7. assets/characters/clone_modular/clone_torso_masks_a.png   (R=501st, G=Shock Guard, B=212th, A=41st)
  8. assets/characters/clone_modular/clone_torso_masks_b.png   (R=Commander/Officer, G=Heavy Veteran, B=Captain Rex, A=ARC Trooper)
  9. assets/characters/clone_modular/clone_legs_masks_a.png    (R=501st, G=Shock Guard, B=212th, A=41st)
 10. assets/characters/clone_modular/clone_legs_masks_b.png    (R=Commander/Bly, G=Heavy Veteran, B=Captain Rex, A=ARC Trooper)
 11. assets/characters/clone_modular/clone_helmet_masks_c.png  (R=Commander Cody, G=ARC Fives, B=ARC Echo, A=501st Siege Veteran)
 12. assets/characters/clone_modular/clone_torso_masks_c.png   (R=Commander Cody, G=ARC Fives, B=ARC Echo Handprint, A=501st Siege Veteran)
 13. assets/characters/clone_modular/clone_legs_masks_c.png    (R=Commander Cody, G=ARC Fives, B=ARC Echo, A=501st Siege Veteran)

Also renders an 8-tile Battlefront II visual audit sheet (_renders/clone_legions_sheet.png) in Blender EEVEE
showing Shiny, 501st, Coruscant Guard, 212th, 41st, Commander, Captain Rex (CT-7567), and ARC Trooper side-by-side.
"""

import os
import sys
import math
import json
import struct
import numpy as np
from PIL import Image, ImageFilter

REPO = r"C:\Users\roese\Documents\Modding\order66"
CLONE_GLB = os.path.join(REPO, "assets", "characters", "clone_501st.glb")
ARMOR_BC_SRC = os.path.join(REPO, "assets", "characters", "clone_501st_clone_armor_bc.png")
HELMET_BC_SRC = os.path.join(REPO, "assets", "characters", "clone_501st_clone_helmet_bc.png")
OUT_DIR = os.path.join(REPO, "assets", "characters", "clone_modular")
RENDER_OUT = os.path.join(REPO, "_renders", "clone_legions_sheet.png")
RES = 1024

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(os.path.dirname(RENDER_OUT), exist_ok=True)


# ---------------------------------------------------------------------------
# Fast Deterministic 2D Value Noise & FBM (NumPy vectorized)
# ---------------------------------------------------------------------------

def _hash2(ix, iy, seed=0):
    s = np.uint32((int(seed) * 1442695041) & 0xFFFFFFFF)
    h = (ix.astype(np.uint32) * np.uint32(374761393)
         + iy.astype(np.uint32) * np.uint32(668265263)
         + s)
    h = (h ^ (h >> np.uint32(13))) * np.uint32(1274126177)
    h = h ^ (h >> np.uint32(16))
    return (h & np.uint32(0x00FFFFFF)).astype(np.float32) / float(0x01000000)


def _vnoise(x, y, seed=0):
    ix = np.floor(x).astype(np.int32)
    iy = np.floor(y).astype(np.int32)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    a = _hash2(ix, iy, seed)
    b = _hash2(ix + 1, iy, seed)
    c = _hash2(ix, iy + 1, seed)
    d = _hash2(ix + 1, iy + 1, seed)
    return (a * (1.0 - ux) + b * ux) * (1.0 - uy) + (c * (1.0 - ux) + d * ux) * uy


def make_fbm_2d(res, freq=12.0, octaves=5, seed=7):
    yy, xx = np.mgrid[0:res, 0:res].astype(np.float32) / float(res)
    acc = np.zeros((res, res), dtype=np.float32)
    amp = 0.5
    norm = 0.0
    f = freq
    for o in range(octaves):
        acc += amp * _vnoise(xx * f, yy * f, seed + o * 19)
        norm += amp
        amp *= 0.5
        f *= 2.03
    return acc / max(norm, 1e-6)


# ---------------------------------------------------------------------------
# GLB Binary Reader & Triangle UV->3D Rasterizer (NumPy vectorized per tri)
# ---------------------------------------------------------------------------

def load_glb_meshes(glb_path):
    with open(glb_path, "rb") as f:
        f.read(12)
        clen, _ = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(clen))
        blen, _ = struct.unpack("<II", f.read(8))
        b = f.read(blen)

    def read_acc(idx):
        acc = j["accessors"][idx]
        bv = j["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        ctype = acc["componentType"]
        ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
        dt = {5126: np.float32, 5123: np.uint16, 5121: np.uint8, 5125: np.uint32}[ctype]
        stride = bv.get("byteStride", np.dtype(dt).itemsize * ncomp)
        item_sz = np.dtype(dt).itemsize * ncomp
        count = acc["count"]
        if stride == item_sz:
            arr = np.frombuffer(b, dtype=dt, count=count * ncomp, offset=off).reshape(count, ncomp)
        else:
            raw = np.frombuffer(b, dtype=np.uint8, count=count * stride, offset=off).reshape(count, stride)
            arr = np.ascontiguousarray(raw[:, :item_sz]).view(dt).reshape(count, ncomp)
        return arr.copy()

    skin = j["skins"][0]
    jnames = [j["nodes"][ji]["name"] for ji in skin["joints"]]
    meshes = []
    for mi in range(len(j["meshes"])):
        pr = j["meshes"][mi]["primitives"][0]
        pos = read_acc(pr["attributes"]["POSITION"]).astype(np.float32)
        nrm = read_acc(pr["attributes"]["NORMAL"]).astype(np.float32)
        uv = read_acc(pr["attributes"]["TEXCOORD_0"]).astype(np.float32)
        jts = read_acc(pr["attributes"]["JOINTS_0"]).astype(np.int32)
        wts = read_acc(pr["attributes"]["WEIGHTS_0"]).astype(np.float32)
        idx = read_acc(pr["indices"]).reshape(-1).astype(np.int32)
        dom_bone_idx = jts[np.arange(len(jts)), np.argmax(wts, axis=1)]
        meshes.append({
            "name": j["meshes"][mi]["name"],
            "pos": pos,
            "nrm": nrm,
            "uv": uv,
            "dom_bone": dom_bone_idx,
            "jnames": jnames,
            "idx": idx,
        })
    return meshes


# Bone category IDs for fast per-texel anatomical rules:
# 0=other, 1=Chest/Spine, 2=Shoulder/UpperArm, 3=Forearm/Hand, 4=Belt/HipsUpper,
# 5=Pelvis/Thigh, 6=Knee/Shin, 7=Boot/Foot, 8=Head
BONE_CAT_MAP = {
    "Spine": 1, "Spine1": 1, "Spine2": 1,
    "LeftShoulder": 2, "RightShoulder": 2, "LeftArm": 2, "RightArm": 2,
    "LeftForeArm": 3, "RightForeArm": 3, "LeftHand": 3, "RightHand": 3,
    "Hips": 4,
    "LeftUpLeg": 5, "RightUpLeg": 5,
    "LeftLeg": 6, "RightLeg": 6,
    "LeftFoot": 7, "RightFoot": 7, "LeftToeBase": 7, "RightToeBase": 7,
    "Head": 8, "Neck": 8,
}


def rasterize_uv_maps(mesh_data, res=RES):
    """
    Rasterizes exact 3D position (X, Y, Z), normal (NX, NY, NZ), bone category, and UV coverage
    into (res, res) arrays, then dilates 6 pixels outward to eliminate any mipmap UV-seam bleed.
    """
    pos = mesh_data["pos"]
    nrm = mesh_data["nrm"]
    uv = mesh_data["uv"]
    idx = mesh_data["idx"]
    dom_bone = mesh_data["dom_bone"]
    jnames = mesh_data["jnames"]

    bone_cat_per_v = np.array([BONE_CAT_MAP.get(jnames[b], 0) for b in dom_bone], dtype=np.int32)

    pos_map = np.zeros((res, res, 3), dtype=np.float32)
    nrm_map = np.zeros((res, res, 3), dtype=np.float32)
    cat_map = np.zeros((res, res), dtype=np.int32)
    cov_map = np.zeros((res, res), dtype=np.uint8)

    # Note: glTF UV has V=0 at top, matching PIL/NumPy row 0 at top!
    u_px = uv[:, 0] * float(res - 1)
    v_px = uv[:, 1] * float(res - 1)

    ntri = len(idx) // 3
    for t in range(ntri):
        i0, i1, i2 = idx[t * 3], idx[t * 3 + 1], idx[t * 3 + 2]
        x0, y0 = u_px[i0], v_px[i0]
        x1, y1 = u_px[i1], v_px[i1]
        x2, y2 = u_px[i2], v_px[i2]

        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(res - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(res - 1, int(math.ceil(max(y0, y1, y2))))
        if max_x < min_x or max_y < min_y:
            continue

        denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(denom) < 1e-6:
            continue
        inv_d = 1.0 / denom

        gy, gx = np.mgrid[min_y:max_y + 1, min_x:max_x + 1]
        px = gx.astype(np.float32) + 0.5
        py = gy.astype(np.float32) + 0.5

        w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) * inv_d
        w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) * inv_d
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -0.002) & (w1 >= -0.002) & (w2 >= -0.002)
        if not np.any(inside):
            continue

        iy_s = gy[inside]
        ix_s = gx[inside]
        w0s = w0[inside, None]
        w1s = w1[inside, None]
        w2s = w2[inside, None]

        p_interp = w0s * pos[i0] + w1s * pos[i1] + w2s * pos[i2]
        n_interp = w0s * nrm[i0] + w1s * nrm[i1] + w2s * nrm[i2]
        n_len = np.linalg.norm(n_interp, axis=1, keepdims=True)
        n_interp = n_interp / np.maximum(n_len, 1e-6)

        # Determine anatomical category (split Hips into upper waist/belt vs lower pelvis/thighs)
        c0 = bone_cat_per_v[i0]
        pos_map[iy_s, ix_s] = p_interp
        nrm_map[iy_s, ix_s] = n_interp
        cat_map[iy_s, ix_s] = c0
        cov_map[iy_s, ix_s] = 1

    return pos_map, nrm_map, cat_map, cov_map


def dilate_mask(mask_f, cov_u8, iters=6):
    """Dilates a float [0..1] UV mask outward into uncovered UV gutter texels (prevents seam bleeding)."""
    m = mask_f.copy()
    c = cov_u8.copy()
    for _ in range(iters):
        unc = (c == 0)
        if not np.any(unc):
            break
        acc = np.zeros_like(m)
        cnt = np.zeros_like(m)
        for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)]:
            shifted_c = np.roll(np.roll(c, dy, axis=0), dx, axis=1)
            shifted_m = np.roll(np.roll(m, dy, axis=0), dx, axis=1)
            acc += shifted_m * shifted_c
            cnt += shifted_c
        fill = unc & (cnt > 0.5)
        m[fill] = acc[fill] / np.maximum(cnt[fill], 1.0)
        c[fill] = 1
    return m


def dilate_rgb(rgb_f, valid_u8, iters=10):
    """Smoothly inpaints/dilates RGB into masked-out paint regions from neighboring white plastoid pixels."""
    out = rgb_f.copy()
    v = valid_u8.astype(np.float32)
    for _ in range(iters):
        need = (v < 0.5)
        if not np.any(need):
            break
        acc = np.zeros_like(out)
        cnt = np.zeros_like(v)
        for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1), (-1, 1), (1, -1)]:
            sv = np.roll(np.roll(v, dy, axis=0), dx, axis=1)
            sc = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            acc += sc * sv[:, :, None]
            cnt += sv
        fill = need & (cnt > 0.5)
        out[fill] = acc[fill] / np.maximum(cnt[fill, None], 1.0)
        v[fill] = 1.0
    return out


# ---------------------------------------------------------------------------
# 1. Clean Battlefront II (2017) Shiny Base Albedos + Extracted 501st Masks
# ---------------------------------------------------------------------------

def extract_501st_and_make_shiny(src_path, res=RES, is_helmet=False):
    img = Image.open(src_path).convert("RGB").resize((res, res), Image.LANCZOS)
    arr = np.asarray(img, dtype=np.float32) / 255.0
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]

    # Blue paint detection: 501st cobalt blue has strong B dominance over R and G.
    max_rg = np.maximum(r, g)
    blue_excess = b - max_rg
    # Protect tiny dark charcoal helmet cheek vent slits (very dark low-value blue-tinted recess)
    if is_helmet:
        raw_blue = np.clip((blue_excess - 0.055) / 0.14, 0.0, 1.0) * np.clip((b - 0.18) / 0.12, 0.0, 1.0)
    else:
        raw_blue = np.clip((blue_excess - 0.055) / 0.13, 0.0, 1.0) * np.clip((b - 0.14) / 0.10, 0.0, 1.0)

    # Smooth mask gently for clean edges
    mask_501 = raw_blue.copy()

    # Reconstruct Battlefront II crisp weathered white plastoid under the removed 501st paint!
    # Preserves micro-scratches, panel lines & grime luminance from the original blue channel!
    luma_orig = 0.299 * r + 0.587 * g + 0.114 * b
    # On clean white plastoid areas, typical luminance is ~0.78..0.86; on 501st blue paint, blue channel carries the scuff variation.
    scuff_detail = np.clip(b * 1.15 + 0.18, 0.48, 0.89)
    # Also sample nearby neutral plastoid tone via gentle blur of non-blue pixels
    neutral_valid = (mask_501 < 0.12).astype(np.uint8)
    neutral_luma = luma_orig[:, :, None].repeat(3, axis=2)
    inpainted = dilate_rgb(arr, neutral_valid, iters=18)
    # Blend inpainted surrounding plastoid tone with high-frequency scuff/wear detail from the blue channel
    inpainted_luma = 0.299 * inpainted[:, :, 0] + 0.587 * inpainted[:, :, 1] + 0.114 * inpainted[:, :, 2]
    # Keep Battlefront II crisp ceramic white luminance (~0.83..0.90) with realistic micro-variation
    reconstructed_luma = np.clip(inpainted_luma * 0.68 + scuff_detail * 0.36, 0.18, 0.91)
    shiny = arr.copy()
    blend = np.clip(mask_501 * 1.15, 0.0, 1.0)
    for c_i, warm in enumerate([1.005, 1.000, 0.988]):  # subtle authentic ceramic off-white warmth
        shiny[:, :, c_i] = shiny[:, :, c_i] * (1.0 - blend) + reconstructed_luma * warm * blend

    # Subtle Battlefront II polish: lift clean white plastoid plates gently so Shiny looks crisp (Image 3!)
    # while keeping dark crevices, panel lines, black visor & undersuit seams rich dark!
    shiny_luma = 0.299 * shiny[:, :, 0] + 0.587 * shiny[:, :, 1] + 0.114 * shiny[:, :, 2]
    bright_plate = np.clip((shiny_luma - 0.52) / 0.30, 0.0, 1.0)
    # Gentle S-curve polish on bright white armor plates (makes Shiny look like EA DICE Battlefront II!)
    lift = bright_plate * 0.065
    for c_i, tint in enumerate([1.004, 1.000, 0.990]):
        shiny[:, :, c_i] = np.clip(shiny[:, :, c_i] + lift * tint, 0.0, 0.94)

    # Paintable mask: white/light-grey plastoid is paintable (1.0); dark black visor/grooves/undersuit/grills are NOT (0.0)
    paintable = np.clip((shiny_luma - 0.34) / 0.24, 0.0, 1.0)
    # Ensure originally-painted 501st pixels are always marked paintable
    paintable = np.maximum(paintable, np.clip(mask_501 * 1.4, 0.0, 1.0))

    return np.clip(shiny, 0.0, 1.0), np.clip(mask_501, 0.0, 1.0), np.clip(paintable, 0.0, 1.0)


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / np.maximum(edge1 - edge0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def soft_band(val, lo, hi, feather=0.0025):
    return smoothstep(lo - feather, lo + feather, val) * (1.0 - smoothstep(hi - feather, hi + feather, val))


def poly_mask_2d(px, py, pts, feather=0.0012):
    """Exact anti-aliased 2D polygon SDF mask in vectorized NumPy for razor-sharp emblems (e.g. Jaig Eyes)."""
    inside = np.zeros_like(px, dtype=bool)
    min_d2 = np.full_like(px, 1e9, dtype=np.float32)
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        # Ray-cast winding test for inside/outside
        cond = ((y0 > py) != (y1 > py)) & (px < (x1 - x0) * (py - y0) / ((y1 - y0) + 1e-12) + x0)
        inside ^= cond
        # Distance to segment
        dx = x1 - x0
        dy = y1 - y0
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((px - x0) * dx + (py - y0) * dy) / l2, 0.0, 1.0)
        qx = x0 + t * dx
        qy = y0 + t * dy
        d2 = (px - qx) ** 2 + (py - qy) ** 2
        min_d2 = np.minimum(min_d2, d2)
    dist = np.sqrt(min_d2)
    sdf = np.where(inside, dist, -dist)
    return smoothstep(-feather, feather, sdf)


def capsule_mask_2d(px, py, x0, y0, x1, y1, radius, feather=0.0012):
    """Anti-aliased 2D rounded capsule/stroke SDF mask in vectorized NumPy."""
    dx = x1 - x0
    dy = y1 - y0
    l2 = dx * dx + dy * dy + 1e-12
    t = np.clip(((px - x0) * dx + (py - y0) * dy) / l2, 0.0, 1.0)
    qx = x0 + t * dx
    qy = y0 + t * dy
    dist = np.sqrt((px - qx) ** 2 + (py - qy) ** 2)
    return 1.0 - smoothstep(radius - feather, radius + feather, dist)


def tally_cluster_2d(coord_along, coord_across, centers_along, half_w, across_lo, across_hi,
                     slash=True, feather=0.0009):
    """Draws crisp Captain Rex 5-kill tally marks (4 crisp bars + optional diagonal 5th strike-through)."""
    m = np.zeros_like(coord_along, dtype=np.float32)
    band_across = soft_band(coord_across, across_lo, across_hi, feather)
    for c in centers_along:
        m = np.maximum(m, soft_band(np.abs(coord_along - c), 0.0, half_w, feather) * band_across)
    if slash and len(centers_along) >= 4:
        a0 = centers_along[0] - half_w * 1.4
        a1 = centers_along[-1] + half_w * 1.4
        b0 = across_lo + (across_hi - across_lo) * 0.14
        b1 = across_hi - (across_hi - across_lo) * 0.14
        dx = a1 - a0
        dy = b1 - b0
        l2 = dx * dx + dy * dy + 1e-12
        t = np.clip(((coord_along - a0) * dx + (coord_across - b0) * dy) / l2, 0.0, 1.0)
        qx = a0 + t * dx
        qy = b0 + t * dy
        dist = np.sqrt((coord_along - qx) ** 2 + (coord_across - qy) ** 2)
        m = np.maximum(m, 1.0 - smoothstep(half_w * 0.72, half_w * 0.72 + feather, dist))
    return np.clip(m, 0.0, 1.0)


def build_all_masks():
    print("[Markings] Loading clone_501st.glb ...")
    meshes = load_glb_meshes(CLONE_GLB)
    body_mesh = meshes[0]
    helmet_mesh = meshes[1]

    print("[Markings] Rasterizing Body 3D->UV maps ...")
    b_pos, b_nrm, b_cat, b_cov = rasterize_uv_maps(body_mesh, RES)
    print("[Markings] Rasterizing Helmet 3D->UV maps ...")
    h_pos, h_nrm, h_cat, h_cov = rasterize_uv_maps(helmet_mesh, RES)

    print("[Markings] Generating Battlefront II Shiny bases & extracting canonical 501st masks ...")
    shiny_armor, mask501_armor, paintable_armor = extract_501st_and_make_shiny(ARMOR_BC_SRC, RES, is_helmet=False)
    shiny_helmet, mask501_helmet, paintable_helmet = extract_501st_and_make_shiny(HELMET_BC_SRC, RES, is_helmet=True)

    # Save Shiny Base Albedo PNGs
    Image.fromarray((shiny_armor * 255.0).astype(np.uint8), "RGB").save(
        os.path.join(OUT_DIR, "clone_shiny_armor_bc.png"), optimize=True
    )
    Image.fromarray((shiny_helmet * 255.0).astype(np.uint8), "RGB").save(
        os.path.join(OUT_DIR, "clone_shiny_helmet_bc.png"), optimize=True
    )

    # Battlefront II multi-scale paint-chipping & edge-wear noise (concentrated at fine scratches + panel edges)
    fbm_hi = make_fbm_2d(RES, freq=48.0, octaves=4, seed=101)
    fbm_mid = make_fbm_2d(RES, freq=18.0, octaves=4, seed=202)
    fbm_fine = make_fbm_2d(RES, freq=110.0, octaves=3, seed=303)
    # Sharp Battlefront II micro-chips & carbon scuffs (sparse crisp chips along painted armor)
    chip_body = np.clip((fbm_hi * 0.55 + fbm_fine * 0.45 - 0.58) * 3.8, 0.0, 1.0)
    chip_body = np.maximum(chip_body, np.clip((fbm_mid - 0.68) * 2.2, 0.0, 0.65))
    chip_helmet = np.clip((make_fbm_2d(RES, freq=54.0, octaves=4, seed=404) * 0.6 + fbm_fine * 0.4 - 0.59) * 3.9, 0.0, 1.0)

    # -----------------------------------------------------------------------
    # Anatomical Part Regions on Body: Torso (chest, back, shoulders, arms, upper belt) vs Legs (thighs, knees, shins, boots)
    # -----------------------------------------------------------------------
    bx, by, bz = b_pos[:, :, 0], b_pos[:, :, 1], b_pos[:, :, 2]
    bnx, bny, bnz = b_nrm[:, :, 0], b_nrm[:, :, 1], b_nrm[:, :, 2]
    abx = np.abs(bx)

    is_torso_raw = ((b_cat == 1) | (b_cat == 2) | (b_cat == 3) | ((b_cat == 4) & (by >= 0.94))).astype(np.float32) * b_cov
    is_legs_raw = ((b_cat == 5) | (b_cat == 6) | (b_cat == 7) | ((b_cat == 4) & (by < 0.94))).astype(np.float32) * b_cov
    is_torso = dilate_mask(is_torso_raw, b_cov, iters=6)
    is_legs = dilate_mask(is_legs_raw, b_cov, iters=6)
    # Ensure strict partition where both > 0
    tot = np.maximum(is_torso + is_legs, 1e-5)
    is_torso = np.where((is_torso + is_legs) > 0.01, is_torso / tot, 0.0)
    is_legs = np.where((is_torso + is_legs) > 0.01, is_legs / tot, 0.0)

    # Save Part + Wear + Paintable masks
    part_wear_body = np.stack([
        is_torso,
        is_legs,
        chip_body,
        paintable_armor,
    ], axis=2)
    Image.fromarray((np.clip(part_wear_body, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_armor_part_wear.png"), optimize=True
    )

    part_wear_helmet = np.stack([
        np.ones((RES, RES), dtype=np.float32),
        np.ones((RES, RES), dtype=np.float32),
        chip_helmet,
        paintable_helmet,
    ], axis=2)
    Image.fromarray((np.clip(part_wear_helmet, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_helmet_wear.png"), optimize=True
    )

    # -----------------------------------------------------------------------
    # HELMET MARKINGS (6 iconic Battlefront II 2017 patterns)
    # Helmet 3D bounds: X in [-0.127, +0.126], Y in [1.506, 1.820], Z in [-0.137, +0.147] (+Z = front face!)
    # -----------------------------------------------------------------------
    hx, hy, hz = h_pos[:, :, 0], h_pos[:, :, 1], h_pos[:, :, 2]
    hnx, hny, hnz = h_nrm[:, :, 0], h_nrm[:, :, 1], h_nrm[:, :, 2]
    ahx = np.abs(hx)
    h_valid = (h_cov > 0).astype(np.float32) * paintable_helmet

    # 1. 501st (canonical extracted from clone_501st)
    hm_501 = np.clip(mask501_helmet * 1.25, 0.0, 1.0)

    # 2. Coruscant Guard / Shock Trooper (exact Hot Toys / Episode III reference!):
    #    Red mohawk fin + iconic forehead vertical comb hash-marks + crisp cheek flares & chin crest + angled cheek-tube stripes,
    #    keeping the upper dome and central T-visor faceplates crisp white!
    hm_shock_fin = soft_band(ahx, 0.0, 0.017, 0.0018) * smoothstep(1.740, 1.748, hy)
    # Iconic Coruscant Guard vertical "comb" teeth right above the black brow band!
    comb_wave = smoothstep(0.05, 0.25, np.cos((hx / 0.0125) * math.pi * 2.0))
    hm_shock_comb = comb_wave * soft_band(ahx, 0.0, 0.092, 0.002) * soft_band(hy, 1.701, 1.724, 0.0018) * smoothstep(0.018, 0.032, hz)
    # Red central chin/mouth triangle beneath the frown grille
    chin_w = np.clip(0.038 - (hy - 1.545) * 0.45, 0.012, 0.042)
    hm_shock_chin = (1.0 - smoothstep(chin_w - 0.002, chin_w + 0.002, ahx)) * soft_band(hy, 1.536, 1.592, 0.002) * smoothstep(0.085, 0.102, hz)
    # Angled side cheek-wall red panels flanking the T-visor + striped lower cheek-tube accents
    hm_shock_cheeks = soft_band(ahx, 0.054, 0.114, 0.0025) * soft_band(hy, 1.584, 1.656, 0.0025) * smoothstep(0.012, 0.032, hz)
    cheek_stripes = smoothstep(0.0, 0.25, np.cos(((ahx - 0.032) / 0.011) * math.pi * 2.0))
    hm_shock_tube = cheek_stripes * soft_band(ahx, 0.032, 0.084, 0.002) * soft_band(hy, 1.530, 1.576, 0.002) * smoothstep(0.068, 0.085, hz)
    hm_shock_rear = soft_band(ahx, 0.0, 0.038, 0.0025) * soft_band(hy, 1.58, 1.72, 0.003) * smoothstep(-0.045, -0.062, hz)
    hm_shock = np.clip(np.maximum.reduce([hm_shock_fin, hm_shock_comb, hm_shock_chin, hm_shock_cheeks, hm_shock_tube, hm_shock_rear]), 0.0, 1.0) * h_valid

    # 3. 212th Attack Battalion:
    #    Crisp tapered forehead arrow chevron + bold center crown fin stripe + temple side strips
    arrow_w = np.clip(0.010 + (hy - 1.695) * 0.56, 0.008, 0.048)
    hm_212_arrow = (1.0 - smoothstep(arrow_w - 0.002, arrow_w + 0.002, ahx)) * soft_band(hy, 1.694, 1.776, 0.0025) * smoothstep(0.025, 0.040, hz)
    hm_212_crown = soft_band(ahx, 0.0, 0.024, 0.002) * smoothstep(1.746, 1.754, hy)
    hm_212_temple = soft_band(hy, 1.676, 1.701, 0.002) * soft_band(hz, -0.068, 0.040, 0.003) * smoothstep(0.062, 0.075, ahx)
    hm_212 = np.clip(np.maximum.reduce([hm_212_arrow, hm_212_crown, hm_212_temple]), 0.0, 1.0) * h_valid

    # 4. 41st Elite Corps:
    #    Sharp split V-chevrons sweeping up from brow across the dome + side jaw trim
    v_center = 0.016 + np.maximum(hy - 1.695, 0.0) * 0.52
    hm_41_v = soft_band(np.abs(ahx - v_center), 0.0, 0.016, 0.002) * soft_band(hy, 1.696, 1.805, 0.0025) * smoothstep(-0.015, 0.010, hz)
    hm_41_jaw = soft_band(hy, 1.562, 1.614, 0.0025) * soft_band(hz, -0.05, 0.055, 0.003) * smoothstep(0.072, 0.085, ahx)
    hm_41_rear = soft_band(ahx, 0.016, 0.040, 0.002) * soft_band(hy, 1.61, 1.77, 0.003) * smoothstep(-0.055, -0.075, hz)
    hm_41 = np.clip(np.maximum.reduce([hm_41_v, hm_41_jaw, hm_41_rear]), 0.0, 1.0) * h_valid

    # 5. 327th Star Corps / Commander Bly Helmet (clean balanced placement — zero messy nose dots!):
    #    Bold twin parallel dome stripes flanking a crisp white center stripe + sleek brow band + lower cheek-edge stripes
    hm_cmd_dome = soft_band(ahx, 0.019, 0.046, 0.002) * smoothstep(1.702, 1.710, hy)
    hm_cmd_brow = soft_band(hy, 1.698, 1.715, 0.0018) * soft_band(ahx, 0.0, 0.095, 0.002) * smoothstep(0.018, 0.032, hz)
    hm_cmd_cheek = soft_band(ahx, 0.060, 0.098, 0.0022) * soft_band(hy, 1.568, 1.620, 0.0022) * smoothstep(0.025, 0.045, hz)
    hm_cmd = np.clip(np.maximum.reduce([hm_cmd_dome, hm_cmd_brow, hm_cmd_cheek]), 0.0, 1.0) * h_valid

    # 6. 104th Wolfpack / Veteran Helmet (Battlefront II Plo's Bros iconic placement!):
    #    Sleek curved temple brow arches + clean recessed outer-cheek flank panels + thin mohawk crest
    wolf_arc = 0.032 + np.maximum(hy - 1.700, 0.0) * 0.34
    hm_wolf_arch = soft_band(np.abs(ahx - wolf_arc), 0.0, 0.015, 0.002) * soft_band(hy, 1.698, 1.785, 0.0022) * smoothstep(0.005, 0.025, hz)
    hm_wolf_cheek = soft_band(ahx, 0.056, 0.106, 0.0022) * soft_band(hy, 1.572, 1.646, 0.0022) * smoothstep(0.005, 0.028, hz)
    hm_wolf_fin = soft_band(ahx, 0.0, 0.016, 0.0018) * smoothstep(1.740, 1.748, hy)
    hm_wolf = np.clip(np.maximum.reduce([hm_wolf_arch, hm_wolf_cheek, hm_wolf_fin]), 0.0, 1.0) * h_valid

    # 7. Captain Rex (CT-7567 — Sketchfab / Clone Wars / Ahsoka Phase I/II Welded Hybrid Helmet!):
    #    Iconic twin Jaig Eyes shrieker-hawk forehead crests, Phase I/II welded brow & recessed cheek trim,
    #    center chin-bridge stripe, rear mohawk crest, and unobstructed side-dome kill-tally hash clusters!
    je_u = ahx
    je_v = (hy - 1.703) + np.maximum(0.0, 0.105 - hz) * 0.22
    je_front = smoothstep(0.032, 0.048, hz) * soft_band(hy, 1.705, 1.786, 0.0018)
    # Upper sweeping Mandalorian hawk-brow horn arch (razor-crisp inner dip, fierce outward temple sweep!)
    jaig_brow_poly = [
        (0.009, 0.008),
        (0.011, 0.036),
        (0.020, 0.054),
        (0.040, 0.064),
        (0.066, 0.056),
        (0.084, 0.034),
        (0.070, 0.041),
        (0.045, 0.049),
        (0.027, 0.041),
        (0.020, 0.023),
        (0.018, 0.007),
    ]
    # Inner fierce angled hawk-eye core teardrop nestled cleanly inside the brow arch with crisp white halo
    jaig_eye_poly = [
        (0.026, 0.011),
        (0.032, 0.030),
        (0.048, 0.038),
        (0.068, 0.027),
        (0.075, 0.017),
        (0.055, 0.016),
        (0.039, 0.009),
    ]
    # Crisp lower-outer feathered flick accentuating the hawk-eye sweep
    jaig_flick_poly = [
        (0.050, 0.004),
        (0.074, 0.010),
        (0.084, 0.022),
        (0.070, 0.015),
    ]
    hm_rex_jaig = np.maximum.reduce([
        poly_mask_2d(je_u, je_v, jaig_brow_poly, feather=0.0009),
        poly_mask_2d(je_u, je_v, jaig_eye_poly, feather=0.0009),
        poly_mask_2d(je_u, je_v, jaig_flick_poly, feather=0.0008),
    ]) * je_front
    # Welded Phase I/II blue brow-rim stripe hugging tightly above the black brow band
    hm_rex_brow = soft_band(hy, 1.696, 1.705, 0.0014) * soft_band(ahx, 0.0, 0.098, 0.002) * smoothstep(0.015, 0.030, hz)
    # Sleek recessed cheek flank wedges (hug upper recessed cheek wall cleanly — stay ABOVE the cheek-vent slots!)
    rex_cheek_bot = 1.594 + np.clip((0.090 - ahx) * 0.42, 0.0, 0.022)
    rex_cheek_top = 1.632 + np.clip((ahx - 0.056) * 0.65, 0.0, 0.032)
    hm_rex_cheeks = (
        soft_band(ahx, 0.056, 0.104, 0.0018)
        * smoothstep(rex_cheek_bot - 0.0018, rex_cheek_bot + 0.0018, hy)
        * (1.0 - smoothstep(rex_cheek_top - 0.0018, rex_cheek_top + 0.0018, hy))
        * smoothstep(0.028, 0.044, hz)
    )
    # Subtle welded cheek-tube upper seam accent + crisp center nose-bridge vertical stripe
    hm_rex_weld = soft_band(hy, 1.576, 1.584, 0.0012) * soft_band(ahx, 0.032, 0.078, 0.0018) * smoothstep(0.072, 0.088, hz)
    hm_rex_nose = soft_band(ahx, 0.0, 0.009, 0.0013) * soft_band(hy, 1.538, 1.598, 0.0018) * smoothstep(0.095, 0.108, hz)
    # Mohawk crest stripe (starts cleanly behind the Jaig Eyes so forehead stays sharp!)
    hm_rex_fin = soft_band(ahx, 0.0, 0.017, 0.0015) * smoothstep(1.744, 1.752, hy) * (1.0 - smoothstep(0.006, 0.024, hz))
    # Iconic unobstructed side-dome kill-count tally hash clusters right on the bright white temple above the brow!
    rex_dome_side = smoothstep(0.064, 0.078, ahx) * soft_band(hz, -0.036, 0.058, 0.004)
    hm_rex_tally1 = tally_cluster_2d(hz, hy, [-0.022, -0.014, -0.006, 0.002], half_w=0.0018, across_lo=1.722, across_hi=1.745, slash=True, feather=0.0007)
    hm_rex_tally2 = tally_cluster_2d(hz, hy, [0.014, 0.022, 0.030, 0.038], half_w=0.0018, across_lo=1.722, across_hi=1.745, slash=True, feather=0.0007)
    # Secondary 5-kill tally cluster on the lower jaw cheek behind the cheek vents
    rex_jaw_side = smoothstep(0.084, 0.096, ahx) * soft_band(hz, -0.048, 0.010, 0.004)
    hm_rex_tally3 = tally_cluster_2d(hz, hy, [-0.034, -0.026, -0.018, -0.010], half_w=0.0018, across_lo=1.592, across_hi=1.615, slash=True, feather=0.0007)
    hm_rex_tally = np.maximum.reduce([hm_rex_tally1 * rex_dome_side, hm_rex_tally2 * rex_dome_side, hm_rex_tally3 * rex_jaw_side])
    hm_rex = np.clip(np.maximum.reduce([
        hm_rex_jaig, hm_rex_brow, hm_rex_cheeks, hm_rex_weld, hm_rex_nose, hm_rex_fin, hm_rex_tally
    ]), 0.0, 1.0) * h_valid

    # 8. ARC Trooper (Fives / Echo — Elite Advanced Recon Commando Helmet!):
    #    Twin parallel forehead crest stripes flanking a crisp white center ridge,
    #    bold angular outer cheek wing plates, angular chin jaw accents & twin rear dome bands!
    hm_arc_crest = soft_band(ahx, 0.017, 0.036, 0.0018) * smoothstep(1.702, 1.710, hy) * smoothstep(-0.085, -0.065, hz)
    # Angular forward-swept cheek wing plates with crisp diagonal top bevel
    arc_cheek_top = 1.622 + np.clip((ahx - 0.052) * 0.72, 0.0, 0.046)
    hm_arc_cheeks = soft_band(ahx, 0.052, 0.114, 0.0020) * smoothstep(1.576, 1.584, hy) * (1.0 - smoothstep(arc_cheek_top - 0.002, arc_cheek_top + 0.002, hy)) * smoothstep(0.004, 0.024, hz)
    # Angular jaw / chin wedge accents flanking the vocoder
    arc_jaw_hi = 1.576 - np.clip((ahx - 0.028) * 0.35, 0.0, 0.022)
    hm_arc_chin = soft_band(ahx, 0.026, 0.074, 0.0018) * smoothstep(1.532, 1.540, hy) * (1.0 - smoothstep(arc_jaw_hi - 0.002, arc_jaw_hi + 0.002, hy)) * smoothstep(0.068, 0.086, hz)
    # Sleek center forehead diamond/chevron cleanly above brow between the twin stripes + rear vertical twin stripes
    arc_mid_w = np.clip(0.010 - np.abs(hy - 1.724) * 0.55, 0.0, 0.010)
    hm_arc_mid = (1.0 - smoothstep(arc_mid_w - 0.0014, arc_mid_w + 0.0014, ahx)) * soft_band(hy, 1.710, 1.740, 0.0016) * smoothstep(0.055, 0.072, hz)
    hm_arc_rear = soft_band(ahx, 0.018, 0.040, 0.0020) * soft_band(hy, 1.585, 1.750, 0.0025) * smoothstep(-0.050, -0.070, hz)
    hm_arc = np.clip(np.maximum.reduce([hm_arc_crest, hm_arc_cheeks, hm_arc_chin, hm_arc_mid, hm_arc_rear]), 0.0, 1.0) * h_valid

    # 9. Commander Cody (CC-2224 — 212th Attack Battalion / Recon Marshal Commander!):
    #    Iconic bold forehead brow band + twin vertical forehead bars + horseshoe cheek wraps + temple side stripes + rear fin!
    hm_cody_brow = soft_band(hy, 1.696, 1.720, 0.0018) * soft_band(ahx, 0.0, 0.104, 0.0020) * smoothstep(0.014, 0.030, hz)
    # Vertical forehead bars rising cleanly above the brow band (center gap + twin bars + crown crest)
    hm_cody_bars = soft_band(ahx, 0.011, 0.032, 0.0016) * soft_band(hy, 1.716, 1.786, 0.0020) * smoothstep(0.018, 0.036, hz)
    hm_cody_fin = soft_band(ahx, 0.0, 0.019, 0.0018) * smoothstep(1.744, 1.752, hy) * (1.0 - smoothstep(0.025, 0.045, hz))
    # Iconic horseshoe cheek wraps: outer U-band framing the white recessed cheek center!
    cody_cheek_outer = soft_band(ahx, 0.050, 0.112, 0.0020) * soft_band(hy, 1.564, 1.656, 0.0020) * smoothstep(0.010, 0.028, hz)
    cody_cheek_hole = soft_band(ahx, 0.068, 0.095, 0.0020) * soft_band(hy, 1.584, 1.632, 0.0020)
    hm_cody_cheek = np.clip(cody_cheek_outer * (1.0 - cody_cheek_hole * 0.96), 0.0, 1.0)
    hm_cody_temple = soft_band(hy, 1.662, 1.694, 0.0020) * soft_band(hz, -0.072, 0.024, 0.0025) * smoothstep(0.068, 0.082, ahx)
    hm_cody_rear = soft_band(ahx, 0.0, 0.034, 0.0020) * soft_band(hy, 1.580, 1.740, 0.0025) * smoothstep(-0.048, -0.068, hz)
    hm_cody = np.clip(np.maximum.reduce([
        hm_cody_brow, hm_cody_bars, hm_cody_fin, hm_cody_cheek, hm_cody_temple, hm_cody_rear
    ]), 0.0, 1.0) * h_valid

    # 10. ARC Fives (CT-5555 — Rishi-Eel Crest + Twin Angular Forehead & Cheek Streaks + Fin Trim!):
    #     Iconic sweeping angled forehead streaks evoking his Rishi Eel tattoo, bold fin trim,
    #     forward-slashed cheek daggers, and sharp chin fangs!
    fives_u = ahx
    fives_v = (hy - 1.698) + np.maximum(0.0, 0.105 - hz) * 0.20
    fives_front = smoothstep(0.018, 0.036, hz) * soft_band(hy, 1.696, 1.805, 0.0020)
    # Primary sweeping outer Rishi-eel forehead streak (crisp angled talon sweeping from brow up across dome)
    fives_streak_outer = poly_mask_2d(fives_u, fives_v, [
        (0.014, 0.004),
        (0.032, 0.004),
        (0.082, 0.056),
        (0.094, 0.078),
        (0.074, 0.084),
        (0.058, 0.058),
    ], feather=0.0012) * fives_front
    # Inner parallel Rishi-eel forehead streak flanking the center white ridge
    fives_streak_inner = poly_mask_2d(fives_u, fives_v, [
        (0.004, 0.012),
        (0.016, 0.016),
        (0.042, 0.066),
        (0.034, 0.088),
        (0.022, 0.086),
        (0.024, 0.056),
    ], feather=0.0011) * fives_front
    hm_fives_fin = soft_band(ahx, 0.0, 0.022, 0.0018) * smoothstep(1.738, 1.748, hy)
    # Angular forward-sweeping cheek dagger streaks flanking the T-visor
    fives_cheek_top = 1.612 + np.clip((ahx - 0.046) * 0.88, 0.0, 0.056)
    fives_cheek_bot = 1.564 + np.clip((ahx - 0.046) * 0.62, 0.0, 0.038)
    hm_fives_cheeks = (
        soft_band(ahx, 0.046, 0.114, 0.0020)
        * smoothstep(fives_cheek_bot - 0.0020, fives_cheek_bot + 0.0020, hy)
        * (1.0 - smoothstep(fives_cheek_top - 0.0020, fives_cheek_top + 0.0020, hy))
        * smoothstep(0.006, 0.024, hz)
    )
    hm_fives_chin = soft_band(ahx, 0.020, 0.052, 0.0018) * soft_band(hy, 1.534, 1.578, 0.0020) * smoothstep(0.076, 0.092, hz)
    hm_fives_rear = soft_band(ahx, 0.014, 0.044, 0.0020) * soft_band(hy, 1.585, 1.760, 0.0025) * smoothstep(-0.045, -0.065, hz)
    hm_fives = np.clip(np.maximum.reduce([
        fives_streak_outer, fives_streak_inner, hm_fives_fin, hm_fives_cheeks, hm_fives_chin, hm_fives_rear
    ]), 0.0, 1.0) * h_valid

    # 11. ARC Echo (CT-1409 — Sleek Fin + Visor-Brow Chevron + Jaw Stripes!):
    #     Crisp downward-dipping V-chevron right over the visor brow, sleek mohawk crest,
    #     sharp lower jaw stripes tracing the breathing tubes, and clean temple accents!
    hm_echo_fin = soft_band(ahx, 0.0, 0.018, 0.0016) * smoothstep(1.738, 1.746, hy)
    echo_chev_y = 1.702 + ahx * 0.42
    hm_echo_brow = (
        soft_band(hy - echo_chev_y, 0.0, 0.024, 0.0018)
        * soft_band(ahx, 0.0, 0.092, 0.0020)
        * smoothstep(0.018, 0.036, hz)
    )
    # Crisp secondary upper brow notch chevron echoing the lower V
    hm_echo_brow2 = (
        soft_band(hy - (echo_chev_y + 0.032), 0.0, 0.012, 0.0016)
        * soft_band(ahx, 0.020, 0.078, 0.0020)
        * smoothstep(0.022, 0.038, hz)
    )
    # Iconic bold jaw stripes along lower cheek tubes + upper recessed cheek trim
    hm_echo_jaw = soft_band(hy, 1.542, 1.588, 0.0020) * soft_band(ahx, 0.034, 0.098, 0.0020) * smoothstep(0.032, 0.050, hz)
    hm_echo_cheek_line = soft_band(hy, 1.622, 1.644, 0.0018) * soft_band(ahx, 0.062, 0.112, 0.0020) * smoothstep(-0.010, 0.015, hz)
    hm_echo_rear = soft_band(ahx, 0.0, 0.028, 0.0020) * soft_band(hy, 1.590, 1.740, 0.0025) * smoothstep(-0.052, -0.070, hz)
    hm_echo = np.clip(np.maximum.reduce([
        hm_echo_fin, hm_echo_brow, hm_echo_brow2, hm_echo_jaw, hm_echo_cheek_line, hm_echo_rear
    ]), 0.0, 1.0) * h_valid

    # 12. 501st Siege Veteran (Ahsoka / 332nd Company Mandalore War-Paint!):
    #     Bold tapered Togruta-style forehead/dome war-paint crest with sharp white center diamond,
    #     sweeping angular cheek flashes flanking the visor, and full painted upper dome & rear!
    siege_u = ahx
    siege_v = (hy - 1.696) + np.maximum(0.0, 0.110 - hz) * 0.18
    siege_front = smoothstep(-0.045, -0.015, hz) * smoothstep(1.694, 1.702, hy)
    # Wide sweeping 332nd forehead & crown war-paint tapering sharply to a crisp point at the brow center!
    siege_crown_poly = poly_mask_2d(siege_u, siege_v, [
        (0.000, 0.006),
        (0.024, 0.022),
        (0.068, 0.010),
        (0.112, 0.028),
        (0.122, 0.135),
        (0.000, 0.145),
    ], feather=0.0016) * siege_front
    # Crisp iconic white forehead diamond / Togruta chevron cutout right above the brow center!
    siege_diamond = poly_mask_2d(siege_u, siege_v, [
        (0.000, 0.016),
        (0.020, 0.040),
        (0.000, 0.064),
        (-0.020, 0.040),
    ], feather=0.0012) * smoothstep(0.040, 0.058, hz)
    hm_siege_crest = np.clip(siege_crown_poly * (1.0 - siege_diamond * 0.98), 0.0, 1.0)
    # Bold swept Togruta cheek flashes framing the T-visor & sweeping down the outer cheeks
    siege_cheek_top = 1.648 - np.clip((ahx - 0.052) * 0.25, 0.0, 0.020)
    siege_cheek_bot = 1.552 + np.clip((0.104 - ahx) * 0.65, 0.0, 0.036)
    hm_siege_cheeks = (
        soft_band(ahx, 0.048, 0.116, 0.0020)
        * smoothstep(siege_cheek_bot - 0.0020, siege_cheek_bot + 0.0020, hy)
        * (1.0 - smoothstep(siege_cheek_top - 0.0020, siege_cheek_top + 0.0020, hy))
        * smoothstep(0.008, 0.026, hz)
    )
    hm_siege_rear = soft_band(ahx, 0.0, 0.072, 0.0025) * smoothstep(1.620, 1.635, hy) * smoothstep(-0.030, -0.052, hz)
    hm_siege = np.clip(np.maximum.reduce([hm_siege_crest, hm_siege_cheeks, hm_siege_rear]), 0.0, 1.0) * h_valid

    hm_a = np.stack([
        dilate_mask(hm_501, h_cov, 5),
        dilate_mask(hm_shock, h_cov, 5),
        dilate_mask(hm_212, h_cov, 5),
        dilate_mask(hm_41, h_cov, 5),
    ], axis=2)
    # Clamp Alpha channel (ARC / Siege Vet) >= 1/255 so Godot's fix_alpha_border never modifies RGB!
    hm_b = np.stack([
        dilate_mask(hm_cmd, h_cov, 5),
        dilate_mask(hm_wolf, h_cov, 5),
        dilate_mask(hm_rex, h_cov, 5),
        np.clip(dilate_mask(hm_arc, h_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    hm_c = np.stack([
        dilate_mask(hm_cody, h_cov, 5),
        dilate_mask(hm_fives, h_cov, 5),
        dilate_mask(hm_echo, h_cov, 5),
        np.clip(dilate_mask(hm_siege, h_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    Image.fromarray((np.clip(hm_a, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_helmet_masks_a.png"), optimize=True
    )
    Image.fromarray((np.clip(hm_b, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_helmet_masks_b.png"), optimize=True
    )
    Image.fromarray((np.clip(hm_c, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_helmet_masks_c.png"), optimize=True
    )

    # -----------------------------------------------------------------------
    # TORSO MARKINGS (6 iconic Battlefront II 2017 patterns)
    # Body 3D bounds:
    #   Chest/Back (Spine2): X in [-0.20, +0.20], Y in [1.12, 1.52], Z in [-0.20, +0.14] (+Z front)
    #   Abdomen (Spine):     Y in [1.05, 1.20]
    #   Shoulders/UpperArm:  |X| in [0.12, 0.49], Y in [1.19, 1.49]
    #     Pauldron bell:     |X| in [0.15, 0.34], Y in [1.31, 1.50]
    #     Bicep plate:       |X| in [0.33, 0.49], Y in [1.18, 1.36]
    #   Forearm:             |X| in [0.40, 0.64], Y in [1.09, 1.29]
    #   Upper Belt:          Y in [0.94, 1.06]
    # -----------------------------------------------------------------------
    t_valid = (is_torso > 0.5).astype(np.float32) * (b_cov > 0).astype(np.float32) * paintable_armor
    pauldron_zone = ((b_cat == 2) & (abx >= 0.14) & (abx <= 0.35) & (by >= 1.30)).astype(np.float32)
    bicep_zone = ((b_cat == 2) & (abx >= 0.34) & (abx <= 0.49)).astype(np.float32)
    forearm_zone = (b_cat == 3).astype(np.float32)
    chest_front = ((b_cat == 1) & (bz >= 0.02)).astype(np.float32)
    chest_back = ((b_cat == 1) & (bz <= -0.04)).astype(np.float32)
    belt_zone = ((b_cat == 4) & (by >= 0.94) & (by <= 1.05)).astype(np.float32)

    # 1. 501st Torso (canonical extracted from clone_501st)
    tm_501 = np.clip(mask501_armor * 1.25, 0.0, 1.0) * (is_torso > 0.5).astype(np.float32)

    # 2. Coruscant Guard / Shock Trooper Torso (exact Hot Toys / Episode III reference!):
    #    Arched solid red pectoral chest plate (crisp white abdomen!), solid red pauldrons,
    #    twin crisp bicep stripes, twin crisp forearm stripes & FULL RED utility belt pouches!
    shock_chest_bot = 1.318 + np.maximum(0.0, 1.0 - abx / 0.115) * 0.026
    tm_shock_chest = chest_front * smoothstep(shock_chest_bot - 0.003, shock_chest_bot + 0.003, by) * soft_band(abx, 0.0, 0.175, 0.003)
    tm_shock_back = chest_back * smoothstep(1.325, 1.334, by) * soft_band(abx, 0.0, 0.17, 0.003)
    tm_shock_pauld = pauldron_zone
    tm_shock_bicep = bicep_zone * np.maximum(soft_band(abx, 0.365, 0.390, 0.002), soft_band(abx, 0.412, 0.438, 0.002))
    tm_shock_fore = forearm_zone * np.maximum(soft_band(abx, 0.468, 0.492, 0.002), soft_band(abx, 0.512, 0.536, 0.002))
    tm_shock_belt = belt_zone * smoothstep(0.045, 0.060, np.maximum(abx, np.abs(bz)))
    tm_shock = np.clip(np.maximum.reduce([tm_shock_chest, tm_shock_back, tm_shock_pauld, tm_shock_bicep, tm_shock_fore, tm_shock_belt]), 0.0, 1.0) * t_valid

    # 3. 212th Attack Battalion Torso:
    v_cut = 1.305 + abx * 0.42
    tm_212_chest = chest_front * smoothstep(v_cut - 0.003, v_cut + 0.003, by) * (1.0 - smoothstep(1.438, 1.445, by)) * soft_band(abx, 0.0, 0.168, 0.003)
    tm_212_back = chest_back * soft_band(abx, 0.0, 0.044, 0.0025) * soft_band(by, 1.24, 1.46, 0.003)
    tm_212_pauld = pauldron_zone * smoothstep(1.372, 1.380, by)
    tm_212_bicep = bicep_zone * soft_band(abx, 0.382, 0.438, 0.0025)
    tm_212_fore = forearm_zone * soft_band(abx, 0.442, 0.520, 0.0025)
    tm_212 = np.clip(np.maximum.reduce([tm_212_chest, tm_212_back, tm_212_pauld, tm_212_bicep, tm_212_fore]), 0.0, 1.0) * t_valid

    # 4. 41st Elite Corps Torso:
    tm_41_chest = chest_front * soft_band(abx, 0.078, 0.152, 0.003) * soft_band(by, 1.205, 1.438, 0.003)
    tm_41_back = chest_back * soft_band(abx, 0.068, 0.148, 0.003) * soft_band(by, 1.22, 1.45, 0.003)
    tm_41_pauld = pauldron_zone * (1.0 - soft_band(by, 1.38, 1.44, 0.003) * soft_band(abx, 0.21, 0.27, 0.003))
    tm_41_fore = forearm_zone * soft_band(abx, 0.462, 0.588, 0.003)
    tm_41 = np.clip(np.maximum.reduce([tm_41_chest, tm_41_back, tm_41_pauld, tm_41_fore]), 0.0, 1.0) * t_valid

    # 5. 327th Star Corps / Commander Bly Torso (Episode III iconic bold vertical center chest stripe!):
    tm_cmd_chest = chest_front * soft_band(abx, 0.0, 0.056, 0.0025) * soft_band(by, 1.210, 1.455, 0.003)
    tm_cmd_back = chest_back * soft_band(abx, 0.0, 0.054, 0.0025) * soft_band(by, 1.22, 1.46, 0.003)
    tm_cmd_pauld = pauldron_zone * (1.0 - soft_band(abx, 0.22, 0.255, 0.0025))
    tm_cmd_bicep = bicep_zone * soft_band(abx, 0.378, 0.432, 0.0025)
    tm_cmd_fore = forearm_zone * soft_band(abx, 0.470, 0.545, 0.0025)
    tm_cmd = np.clip(np.maximum.reduce([tm_cmd_chest, tm_cmd_back, tm_cmd_pauld, tm_cmd_bicep, tm_cmd_fore]), 0.0, 1.0) * t_valid

    # 6. 104th Wolfpack / Heavy Torso (symmetric crisp chest flank plates + clean white sternum + shoulder stripes!):
    tm_hvy_chest = chest_front * soft_band(abx, 0.052, 0.156, 0.0025) * soft_band(by, 1.295, 1.438, 0.003)
    tm_hvy_back = chest_back * soft_band(abx, 0.045, 0.145, 0.003) * soft_band(by, 1.24, 1.45, 0.003)
    tm_hvy_pauld = pauldron_zone * smoothstep(1.365, 1.374, by)
    tm_hvy_bicep = bicep_zone * soft_band(abx, 0.382, 0.428, 0.0025)
    tm_hvy_fore = forearm_zone * np.maximum(soft_band(abx, 0.445, 0.482, 0.0025), soft_band(abx, 0.535, 0.575, 0.0025))
    tm_hvy = np.clip(np.maximum.reduce([tm_hvy_chest, tm_hvy_back, tm_hvy_pauld, tm_hvy_bicep, tm_hvy_fore]), 0.0, 1.0) * t_valid

    # 7. Captain Rex (CT-7567) Torso:
    #    Classic 501st wide center chest-plate stripe with sleek inverted-Y lower notch, crisp shoulder bell stripes,
    #    forearm cuff trim + kill-tally hash marks on upper chest & outer forearms, clean white abdomen!
    rex_chest_outer = 0.036 + np.maximum(0.0, 1.278 - by) * 1.15
    rex_chest_inner_cut = np.maximum(0.0, 1.252 - by) * 0.85
    tm_rex_chest = (
        chest_front
        * (1.0 - smoothstep(rex_chest_outer - 0.0025, rex_chest_outer + 0.0025, abx))
        * smoothstep(rex_chest_inner_cut - 0.0025, rex_chest_inner_cut + 0.0025, abx)
        * soft_band(by, 1.206, 1.452, 0.0025)
    )
    # Keep upper center solid above the lower inverted-Y notch
    tm_rex_chest = np.maximum(
        tm_rex_chest,
        chest_front * soft_band(abx, 0.0, 0.036, 0.0025) * soft_band(by, 1.248, 1.452, 0.0025)
    )
    # Subtle kill-count tally hash marks on upper chest flanks (visible beside diagonal pauldron strap!)
    tm_rex_chest_tally = chest_front * tally_cluster_2d(
        abx, by, [0.082, 0.093, 0.104, 0.115], half_w=0.0022, across_lo=1.356, across_hi=1.384, slash=True, feather=0.0010
    )
    tm_rex_back = chest_back * soft_band(abx, 0.0, 0.042, 0.0025) * soft_band(by, 1.215, 1.455, 0.003)
    # Shoulder bell bold upper blue dome + crisp secondary lower stripe
    tm_rex_pauld = pauldron_zone * np.maximum(smoothstep(1.366, 1.374, by), soft_band(by, 1.326, 1.344, 0.0022))
    # Forearm wrist cuff trim + sleek top gauntlet stripe + outer forearm kill-tally marks
    tm_rex_cuff = forearm_zone * soft_band(abx, 0.518, 0.572, 0.0022)
    tm_rex_fore_tally = forearm_zone * tally_cluster_2d(
        abx, by, [0.454, 0.465, 0.476, 0.487], half_w=0.0022, across_lo=1.155, across_hi=1.196, slash=True, feather=0.0010
    ) * smoothstep(0.015, 0.035, bz)
    tm_rex = np.clip(np.maximum.reduce([
        tm_rex_chest, tm_rex_chest_tally, tm_rex_back, tm_rex_pauld, tm_rex_cuff, tm_rex_fore_tally
    ]), 0.0, 1.0) * t_valid

    # 8. ARC Trooper (Fives / Echo) Torso:
    #    Broad angular double-stacked ARC tactical chest chevrons + full colored bicep/shoulder bands + crisp gauntlet cuffs!
    arc_v1 = 1.330 + abx * 0.46
    arc_v2 = 1.258 + abx * 0.46
    tm_arc_chev1 = chest_front * soft_band(by - arc_v1, 0.0, 0.068, 0.0025) * soft_band(abx, 0.0, 0.168, 0.0028) * (1.0 - smoothstep(1.448, 1.456, by))
    tm_arc_chev2 = chest_front * soft_band(by - arc_v2, 0.0, 0.036, 0.0024) * soft_band(abx, 0.0, 0.150, 0.0028)
    tm_arc_back = chest_back * soft_band(abx, 0.030, 0.092, 0.0025) * soft_band(by, 1.220, 1.455, 0.003)
    tm_arc_pauld = pauldron_zone * (1.0 - soft_band(by, 1.356, 1.374, 0.0022))
    tm_arc_bicep = bicep_zone * soft_band(abx, 0.356, 0.456, 0.0025)
    tm_arc_fore = forearm_zone * np.maximum(soft_band(abx, 0.440, 0.478, 0.0022), soft_band(abx, 0.514, 0.580, 0.0022))
    tm_arc = np.clip(np.maximum.reduce([
        tm_arc_chev1, tm_arc_chev2, tm_arc_back, tm_arc_pauld, tm_arc_bicep, tm_arc_fore
    ]), 0.0, 1.0) * t_valid

    # 9. Commander Cody (CC-2224 — 212th Recon) Torso:
    #    Iconic thick upper chest collar stripe + twin pectoral recon blocks + painted shoulder domes + dual forearm cuffs!
    tm_cody_collar = chest_front * soft_band(by, 1.372, 1.448, 0.0025) * soft_band(abx, 0.0, 0.172, 0.0028)
    tm_cody_pec = chest_front * soft_band(by, 1.298, 1.350, 0.0024) * soft_band(abx, 0.058, 0.132, 0.0025)
    tm_cody_back = chest_back * np.maximum(
        soft_band(by, 1.365, 1.455, 0.0028) * soft_band(abx, 0.0, 0.165, 0.003),
        soft_band(abx, 0.0, 0.036, 0.0025) * soft_band(by, 1.215, 1.375, 0.0028),
    )
    tm_cody_pauld = pauldron_zone * smoothstep(1.344, 1.354, by)
    tm_cody_bicep = bicep_zone * soft_band(abx, 0.368, 0.418, 0.0024)
    tm_cody_cuffs = forearm_zone * np.maximum(
        soft_band(abx, 0.448, 0.486, 0.0022),
        soft_band(abx, 0.526, 0.578, 0.0022),
    )
    tm_cody = np.clip(np.maximum.reduce([
        tm_cody_collar, tm_cody_pec, tm_cody_back, tm_cody_pauld, tm_cody_bicep, tm_cody_cuffs
    ]), 0.0, 1.0) * t_valid

    # 10. ARC Fives (CT-5555) Torso:
    #     Broad steep-angled ARC chest chevrons with crisp white center divider + twin bicep stripes + shoulder trim!
    fives_v1 = 1.295 + abx * 0.72
    fives_v2 = 1.224 + abx * 0.72
    tm_fives_c1 = chest_front * soft_band(by - fives_v1, 0.0, 0.056, 0.0024) * soft_band(abx, 0.012, 0.172, 0.0024) * (1.0 - smoothstep(1.452, 1.460, by))
    tm_fives_c2 = chest_front * soft_band(by - fives_v2, 0.0, 0.034, 0.0022) * soft_band(abx, 0.012, 0.156, 0.0024) * (1.0 - smoothstep(1.430, 1.440, by))
    tm_fives_back = chest_back * soft_band(abx, 0.018, 0.072, 0.0024) * soft_band(by, 1.215, 1.455, 0.0028)
    tm_fives_pauld = pauldron_zone * np.maximum(soft_band(by, 1.385, 1.445, 0.0024), soft_band(by, 1.326, 1.352, 0.0022))
    tm_fives_bicep = bicep_zone * np.maximum(
        soft_band(abx, 0.354, 0.384, 0.0022),
        soft_band(abx, 0.408, 0.440, 0.0022),
    )
    tm_fives_fore = forearm_zone * soft_band(abx, 0.468, 0.562, 0.0024)
    tm_fives = np.clip(np.maximum.reduce([
        tm_fives_c1, tm_fives_c2, tm_fives_back, tm_fives_pauld, tm_fives_bicep, tm_fives_fore
    ]), 0.0, 1.0) * t_valid

    # 11. ARC Echo (CT-1409 — Iconic Handprint!) Torso:
    #     Unmistakable bold 5-finger handprint emblem slapped onto the RIGHT chestplate (bx < 0 in Clone model space!)
    #     plus crisp shoulder stripes, sleek wrist gauntlets, and back trim!
    # Right chest center around (bx=-0.084, by=1.345), slightly angled organically like Rex's handprint in "Rookies"!
    hx_c, hy_c = -0.084, 1.342
    ang_h = math.radians(-14.0)
    ch_a, sh_a = math.cos(ang_h), math.sin(ang_h)
    # Local handprint coords: u > 0 toward sternum (thumb side for right-hand print on Echo's right chest!), v > 0 upward
    hp_u = (bx - hx_c) * ch_a - (by - hy_c) * sh_a
    hp_v = (bx - hx_c) * sh_a + (by - hy_c) * ch_a
    # Organic rounded palm polygon
    hp_palm = poly_mask_2d(hp_u, hp_v, [
        (-0.025, -0.036),
        (0.018, -0.038),
        (0.028, -0.012),
        (0.024, 0.016),
        (-0.024, 0.014),
        (-0.028, -0.014),
    ], feather=0.0018)
    # 4 splayed anatomical fingers (pinky on outer -u side -> index on inner +u side) + angled thumb on +u sternum side!
    hp_pinky = capsule_mask_2d(hp_u, hp_v, -0.023, 0.008, -0.035, 0.044, 0.0062, feather=0.0014)
    hp_ring  = capsule_mask_2d(hp_u, hp_v, -0.009, 0.012, -0.015, 0.062, 0.0068, feather=0.0014)
    hp_mid   = capsule_mask_2d(hp_u, hp_v,  0.006, 0.013,  0.006, 0.068, 0.0070, feather=0.0014)
    hp_index = capsule_mask_2d(hp_u, hp_v,  0.020, 0.010,  0.028, 0.058, 0.0068, feather=0.0014)
    hp_thumb = capsule_mask_2d(hp_u, hp_v,  0.020, -0.018, 0.052, 0.004, 0.0074, feather=0.0014)
    # Subtle heel-of-palm pad for unmistakably crisp palm silhouette
    hp_heel = capsule_mask_2d(hp_u, hp_v, -0.010, -0.028, 0.010, -0.030, 0.014, feather=0.0018)
    tm_echo_hand = chest_front * np.clip(np.maximum.reduce([
        hp_palm, hp_heel, hp_pinky, hp_ring, hp_mid, hp_index, hp_thumb
    ]), 0.0, 1.0) * smoothstep(0.045, 0.068, bz)
    # Crisp shoulder stripes, bicep accent, forearm gauntlet cuffs & back plates (keeping left chest clean white so handprint pops!)
    tm_echo_pauld = pauldron_zone * np.maximum(soft_band(abx, 0.195, 0.232, 0.0022), soft_band(abx, 0.252, 0.288, 0.0022))
    tm_echo_bicep = bicep_zone * soft_band(abx, 0.376, 0.424, 0.0022)
    tm_echo_fore = forearm_zone * soft_band(abx, 0.454, 0.566, 0.0024)
    tm_echo_back = chest_back * soft_band(abx, 0.042, 0.098, 0.0025) * soft_band(by, 1.225, 1.448, 0.0028)
    tm_echo = np.clip(np.maximum.reduce([
        tm_echo_hand, tm_echo_pauld, tm_echo_bicep, tm_echo_fore, tm_echo_back
    ]), 0.0, 1.0) * t_valid

    # 12. 501st Siege Veteran (Ahsoka / 332nd Mandalore) Torso:
    #     Rugged twin-stripe heavy chest + full solid shoulder caps + rugged bicep wraps + FULL painted vambraces!
    tm_siege_chest = chest_front * np.maximum(
        soft_band(abx, 0.014, 0.056, 0.0024) * soft_band(by, 1.208, 1.452, 0.0026),
        soft_band(abx, 0.076, 0.126, 0.0024) * soft_band(by, 1.268, 1.442, 0.0026),
    )
    tm_siege_back = chest_back * soft_band(abx, 0.016, 0.068, 0.0025) * soft_band(by, 1.215, 1.455, 0.0028)
    tm_siege_pauld = pauldron_zone
    tm_siege_bicep = bicep_zone * soft_band(abx, 0.352, 0.448, 0.0025)
    # Full painted vambraces across the entire forearm gauntlet plates!
    tm_siege_fore = forearm_zone * soft_band(abx, 0.432, 0.610, 0.0026)
    tm_siege = np.clip(np.maximum.reduce([
        tm_siege_chest, tm_siege_back, tm_siege_pauld, tm_siege_bicep, tm_siege_fore
    ]), 0.0, 1.0) * t_valid

    tm_a = np.stack([
        dilate_mask(tm_501, b_cov, 5),
        dilate_mask(tm_shock, b_cov, 5),
        dilate_mask(tm_212, b_cov, 5),
        dilate_mask(tm_41, b_cov, 5),
    ], axis=2)
    tm_b = np.stack([
        dilate_mask(tm_cmd, b_cov, 5),
        dilate_mask(tm_hvy, b_cov, 5),
        dilate_mask(tm_rex, b_cov, 5),
        np.clip(dilate_mask(tm_arc, b_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    tm_c = np.stack([
        dilate_mask(tm_cody, b_cov, 5),
        dilate_mask(tm_fives, b_cov, 5),
        dilate_mask(tm_echo, b_cov, 5),
        np.clip(dilate_mask(tm_siege, b_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    Image.fromarray((np.clip(tm_a, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_torso_masks_a.png"), optimize=True
    )
    Image.fromarray((np.clip(tm_b, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_torso_masks_b.png"), optimize=True
    )
    Image.fromarray((np.clip(tm_c, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_torso_masks_c.png"), optimize=True
    )

    # -----------------------------------------------------------------------
    # LEGS MARKINGS (6 iconic Battlefront II 2017 patterns)
    # Body 3D bounds:
    #   Pelvis/Codpiece: Y in [0.79, 0.94]
    #   Thighs:          Y in [0.53, 0.92], |X| in [0.02, 0.22]
    #   Knees:           Y in [0.45, 0.58], Z > 0.0
    #   Shins:           Y in [0.14, 0.48], |X| in [0.08, 0.25]
    # -----------------------------------------------------------------------
    l_valid = (is_legs > 0.5).astype(np.float32) * (b_cov > 0).astype(np.float32) * paintable_armor
    thigh_zone = ((b_cat == 5) | ((b_cat == 4) & (by < 0.90) & (abx > 0.05))).astype(np.float32)
    pelvis_zone = ((b_cat == 4) & (by >= 0.80) & (by < 0.94) & (abx <= 0.09) & (bz > 0.04)).astype(np.float32)
    knee_zone = ((b_cat == 6) & (by >= 0.45) & (by <= 0.59) & (bz > -0.02)).astype(np.float32)
    shin_zone = ((b_cat == 6) & (by >= 0.13) & (by < 0.47)).astype(np.float32)
    boot_zone = ((b_cat == 7) | ((b_cat == 6) & (by < 0.15))).astype(np.float32)

    # 1. 501st Legs (canonical extracted from clone_501st — twin vertical shin stripes + knee rim)
    lm_501 = np.clip(mask501_armor * 1.25, 0.0, 1.0) * (is_legs > 0.5).astype(np.float32)

    # 2. Coruscant Guard / Shock Trooper Legs (exact Hot Toys reference!):
    #    Clean white knees + twin crisp horizontal front-thigh stripes + SOLID RED shins AND boots!
    lm_shock_shin_boot = np.maximum(shin_zone * (1.0 - smoothstep(0.448, 0.460, by)), boot_zone)
    lm_shock_thigh = thigh_zone * np.maximum(soft_band(by, 0.654, 0.675, 0.002), soft_band(by, 0.692, 0.714, 0.002)) * smoothstep(0.008, 0.024, bz)
    lm_shock = np.clip(np.maximum(lm_shock_shin_boot, lm_shock_thigh), 0.0, 1.0) * l_valid

    # 3. 212th Attack Battalion / 187th Legion Legs (clean Battlefront II placement — ZERO codpiece triangle!):
    #    Crisp horizontal upper-thigh band + painted knee pads + symmetric vertical front-shin spear stripe!
    lm_212_thigh = thigh_zone * soft_band(by, 0.735, 0.790, 0.0025)
    lm_212_knee = knee_zone * soft_band(by, 0.478, 0.562, 0.0025)
    shin_w = np.clip(0.015 + (0.39 - by) * 0.16, 0.014, 0.042)
    shin_cx = np.abs(abx - 0.155)
    lm_212_shin = shin_zone * (1.0 - smoothstep(shin_w - 0.0025, shin_w + 0.0025, shin_cx)) * soft_band(by, 0.15, 0.40, 0.003) * smoothstep(0.012, 0.030, bz)
    lm_212 = np.clip(np.maximum.reduce([lm_212_thigh, lm_212_knee, lm_212_shin]), 0.0, 1.0) * l_valid

    # 4. 41st Elite Corps Legs (clean ranger stripes — ZERO codpiece blotch!):
    lm_41_thigh = thigh_zone * soft_band(by - (0.76 - abx * 0.42), -0.028, 0.028, 0.0025)
    lm_41_knee = knee_zone * soft_band(by, 0.468, 0.568, 0.0025)
    lm_41_shin = shin_zone * soft_band(by - (0.38 - (abx - 0.14) * 0.78), -0.038, 0.038, 0.003) * smoothstep(-0.010, 0.018, bz)
    lm_41 = np.clip(np.maximum.reduce([lm_41_thigh, lm_41_knee, lm_41_shin]), 0.0, 1.0) * l_valid

    # 5. 327th Star Corps / Commander Bly Legs (iconic Episode III clean vertical center stripes down thighs & shins!):
    lm_cmd_thigh = thigh_zone * soft_band(np.abs(abx - 0.128), 0.0, 0.024, 0.0022) * soft_band(by, 0.585, 0.845, 0.0025) * smoothstep(0.015, 0.032, bz)
    lm_cmd_knee = knee_zone * soft_band(by, 0.482, 0.558, 0.0025)
    lm_cmd_shin = shin_zone * soft_band(np.abs(abx - 0.155), 0.0, 0.026, 0.0022) * soft_band(by, 0.150, 0.445, 0.0025) * smoothstep(0.015, 0.032, bz)
    lm_cmd = np.clip(np.maximum.reduce([lm_cmd_thigh, lm_cmd_knee, lm_cmd_shin]), 0.0, 1.0) * l_valid

    # 6. 104th Wolfpack / Heavy Legs (crisp outer-thigh band + solid knees + twin clean horizontal shin stripes!):
    lm_hvy_thigh = thigh_zone * soft_band(by, 0.675, 0.725, 0.0022) * smoothstep(0.080, 0.100, abx)
    lm_hvy_knee = knee_zone * soft_band(by, 0.472, 0.565, 0.0025)
    lm_hvy_shin = shin_zone * np.maximum(soft_band(by, 0.185, 0.232, 0.0022), soft_band(by, 0.305, 0.352, 0.0022))
    lm_hvy = np.clip(np.maximum.reduce([lm_hvy_thigh, lm_hvy_knee, lm_hvy_shin]), 0.0, 1.0) * l_valid

    # 7. Captain Rex (CT-7567) Legs:
    #    Iconic vertical front-outer thigh stripes + bold front shin stripes + knee rim
    #    + clustered horizontal kill-tally hash marks on the outer thighs and outer shins!
    lm_rex_thigh = thigh_zone * soft_band(abx, 0.116, 0.152, 0.0022) * soft_band(by, 0.580, 0.858, 0.0025) * smoothstep(0.012, 0.028, bz)
    lm_rex_thigh_tally = thigh_zone * tally_cluster_2d(
        by, bz, [0.688, 0.703, 0.718, 0.733], half_w=0.0028, across_lo=-0.015, across_hi=0.042, slash=True, feather=0.0012
    ) * smoothstep(0.160, 0.178, abx)
    lm_rex_knee = knee_zone * soft_band(by, 0.482, 0.556, 0.0024)
    lm_rex_shin = shin_zone * soft_band(np.abs(abx - 0.156), 0.0, 0.022, 0.0022) * soft_band(by, 0.155, 0.445, 0.0025) * smoothstep(0.015, 0.032, bz)
    # Two stacked 5-kill horizontal hash clusters along the outer shins!
    shin_outer = shin_zone * smoothstep(0.176, 0.192, abx) * soft_band(bz, -0.045, 0.048, 0.004)
    lm_rex_shin_t1 = tally_cluster_2d(by, bz, [0.228, 0.242, 0.256, 0.270], half_w=0.0026, across_lo=-0.032, across_hi=0.022, slash=True, feather=0.0011)
    lm_rex_shin_t2 = tally_cluster_2d(by, bz, [0.312, 0.326, 0.340, 0.354], half_w=0.0026, across_lo=-0.032, across_hi=0.022, slash=True, feather=0.0011)
    lm_rex_shin_tally = np.maximum(lm_rex_shin_t1, lm_rex_shin_t2) * shin_outer
    lm_rex = np.clip(np.maximum.reduce([
        lm_rex_thigh, lm_rex_thigh_tally, lm_rex_knee, lm_rex_shin, lm_rex_shin_tally
    ]), 0.0, 1.0) * l_valid

    # 8. ARC Trooper (Fives / Echo) Legs:
    #    Bold twin outer thigh racing bands + angular knee-pad trim + dual vertical shin panels!
    lm_arc_thigh = thigh_zone * np.maximum(
        soft_band(abx, 0.104, 0.128, 0.0022),
        soft_band(abx, 0.144, 0.172, 0.0022)
    ) * soft_band(by, 0.576, 0.865, 0.0025) * smoothstep(-0.010, 0.014, bz)
    arc_knee_hi = 0.556 - np.abs(abx - 0.135) * 0.32
    lm_arc_knee = knee_zone * smoothstep(0.474, 0.482, by) * (1.0 - smoothstep(arc_knee_hi - 0.002, arc_knee_hi + 0.002, by))
    lm_arc_shin = shin_zone * np.maximum(
        soft_band(np.abs(abx - 0.132), 0.0, 0.015, 0.0020),
        soft_band(np.abs(abx - 0.178), 0.0, 0.016, 0.0020)
    ) * soft_band(by, 0.150, 0.448, 0.0025) * smoothstep(0.004, 0.024, bz)
    lm_arc = np.clip(np.maximum.reduce([lm_arc_thigh, lm_arc_knee, lm_arc_shin]), 0.0, 1.0) * l_valid

    # 9. Commander Cody (212th Recon) Legs:
    #    Iconic outer thigh stripes + painted knee rim border + bold twin front-shin bars!
    lm_cody_thigh = thigh_zone * soft_band(abx, 0.136, 0.186, 0.0024) * soft_band(by, 0.585, 0.855, 0.0025) * smoothstep(-0.025, 0.005, bz)
    lm_cody_knee_out = knee_zone * soft_band(by, 0.474, 0.566, 0.0024)
    lm_cody_knee_in = knee_zone * soft_band(by, 0.498, 0.542, 0.0022) * soft_band(np.abs(abx - 0.140), 0.0, 0.022, 0.0020)
    lm_cody_knee = np.clip(lm_cody_knee_out * (1.0 - lm_cody_knee_in * 0.92), 0.0, 1.0)
    lm_cody_shin = shin_zone * np.maximum(
        soft_band(np.abs(abx - 0.130), 0.0, 0.015, 0.0020),
        soft_band(np.abs(abx - 0.178), 0.0, 0.017, 0.0020),
    ) * soft_band(by, 0.155, 0.445, 0.0025) * smoothstep(0.010, 0.028, bz)
    lm_cody = np.clip(np.maximum.reduce([lm_cody_thigh, lm_cody_knee, lm_cody_shin]), 0.0, 1.0) * l_valid

    # 10. ARC Fives (CT-5555) Legs:
    #     Dual angled leg stripes down front thighs + sculpted sharp V-chevron knee pads + twin tapered shin stripes!
    lm_fives_thigh = thigh_zone * np.maximum(
        soft_band(abx, 0.092, 0.118, 0.0022),
        soft_band(abx, 0.138, 0.168, 0.0022),
    ) * soft_band(by, 0.580, 0.862, 0.0025) * smoothstep(0.006, 0.024, bz)
    # Sculpted upward-pointing V-chevron across the kneecap!
    fives_knee_v = 0.515 - np.abs(abx - 0.142) * 0.65
    lm_fives_knee = knee_zone * soft_band(by - fives_knee_v, -0.022, 0.032, 0.0022)
    fives_shin_off = np.clip((by - 0.16) * 0.035, 0.0, 0.014)
    lm_fives_shin = shin_zone * np.maximum(
        soft_band(np.abs(abx - (0.128 - fives_shin_off)), 0.0, 0.014, 0.0020),
        soft_band(np.abs(abx - (0.180 + fives_shin_off)), 0.0, 0.016, 0.0020),
    ) * soft_band(by, 0.152, 0.450, 0.0025) * smoothstep(0.004, 0.022, bz)
    lm_fives = np.clip(np.maximum.reduce([lm_fives_thigh, lm_fives_knee, lm_fives_shin]), 0.0, 1.0) * l_valid

    # 11. ARC Echo (CT-1409) Legs:
    #     Bold wrap-around thigh bands + solid painted knees + bold full front shin guards!
    lm_echo_thigh = thigh_zone * np.maximum(
        soft_band(by, 0.630, 0.668, 0.0022),
        soft_band(by, 0.728, 0.766, 0.0022),
    )
    lm_echo_knee = knee_zone * soft_band(by, 0.474, 0.562, 0.0024)
    lm_echo_shin = shin_zone * soft_band(by, 0.150, 0.452, 0.0025) * smoothstep(-0.005, 0.018, bz)
    lm_echo = np.clip(np.maximum.reduce([lm_echo_thigh, lm_echo_knee, lm_echo_shin]), 0.0, 1.0) * l_valid

    # 12. 501st Siege Veteran (Ahsoka / 332nd) Legs:
    #     Bold thigh flank armor stripes + continuous knee-to-ankle greave armor paint!
    lm_siege_thigh = thigh_zone * soft_band(abx, 0.118, 0.172, 0.0024) * soft_band(by, 0.578, 0.865, 0.0025) * smoothstep(0.008, 0.026, bz)
    lm_siege_greave = np.maximum(
        knee_zone * soft_band(by, 0.450, 0.572, 0.0024),
        shin_zone * soft_band(by, 0.135, 0.468, 0.0025),
    ) * smoothstep(-0.028, 0.005, bz)
    lm_siege = np.clip(np.maximum(lm_siege_thigh, lm_siege_greave), 0.0, 1.0) * l_valid

    lm_a = np.stack([
        dilate_mask(lm_501, b_cov, 5),
        dilate_mask(lm_shock, b_cov, 5),
        dilate_mask(lm_212, b_cov, 5),
        dilate_mask(lm_41, b_cov, 5),
    ], axis=2)
    lm_b = np.stack([
        dilate_mask(lm_cmd, b_cov, 5),
        dilate_mask(lm_hvy, b_cov, 5),
        dilate_mask(lm_rex, b_cov, 5),
        np.clip(dilate_mask(lm_arc, b_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    lm_c = np.stack([
        dilate_mask(lm_cody, b_cov, 5),
        dilate_mask(lm_fives, b_cov, 5),
        dilate_mask(lm_echo, b_cov, 5),
        np.clip(dilate_mask(lm_siege, b_cov, 5), 1.0 / 255.0, 1.0),
    ], axis=2)
    Image.fromarray((np.clip(lm_a, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_legs_masks_a.png"), optimize=True
    )
    Image.fromarray((np.clip(lm_b, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_legs_masks_b.png"), optimize=True
    )
    Image.fromarray((np.clip(lm_c, 0.0, 1.0) * 255.0).astype(np.uint8), "RGBA").save(
        os.path.join(OUT_DIR, "clone_legs_masks_c.png"), optimize=True
    )

    print("[Markings] Saved all 13 Battlefront II modular textures to:", OUT_DIR)
    for fn in sorted(os.listdir(OUT_DIR)):
        fp = os.path.join(OUT_DIR, fn)
        print(f"  {fn:34s} {os.path.getsize(fp)/1024.0:7.1f} KB")


def render_legions_audit_sheet():
    """Renders a 2x3 Battlefront II studio sheet in Blender EEVEE proving all 6 markings & colors."""
    import bpy
    import mathutils

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 760
    scene.render.resolution_y = 960
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.25

    world = bpy.data.worlds.new("StudioWorld")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs[0].default_value = (0.025, 0.030, 0.042, 1.0)
        bg.inputs[1].default_value = 0.55

    # Studio 3-point Battlefront II lighting
    def add_area(name, loc, rot_deg, energy, color, size):
        ld = bpy.data.lights.new(name, "AREA")
        ld.energy = energy
        ld.color = color
        ld.size = size
        lo = bpy.data.objects.new(name, ld)
        lo.location = loc
        lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        scene.collection.objects.link(lo)

    add_area("KeyLight", (2.2, -2.6, 2.5), (58, 0, 38), 260, (1.0, 0.97, 0.94), 1.8)
    add_area("RimWarm", (-2.2, 2.0, 2.2), (65, 0, -135), 220, (1.0, 0.72, 0.45), 1.5)
    add_area("FillCool", (-2.4, -1.8, 1.4), (78, 0, -52), 95, (0.68, 0.82, 1.0), 2.2)

    # Dark studio floor
    bpy.ops.mesh.primitive_plane_add(size=8.0, location=(0, 0, 0))
    fl = bpy.context.active_object
    fl_m = bpy.data.materials.new("FloorMat")
    fl_m.use_nodes = True
    bsdf_f = fl_m.node_tree.nodes["Principled BSDF"]
    bsdf_f.inputs["Base Color"].default_value = (0.04, 0.045, 0.055, 1.0)
    bsdf_f.inputs["Roughness"].default_value = 0.35
    fl.data.materials.append(fl_m)

    # Import clone_501st.glb
    bpy.ops.import_scene.gltf(filepath=CLONE_GLB)
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 58.0
    cam_obj = bpy.data.objects.new("Cam", cam_data)
    cam_obj.location = (0.0, -3.15, 1.02)
    cam_obj.rotation_euler = (math.radians(87.0), 0.0, 0.0)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    # Load generated maps in numpy to compose exact shader preview for each of the 6 presets
    shiny_a = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_shiny_armor_bc.png")).convert("RGB"), np.float32) / 255.0
    shiny_h = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_shiny_helmet_bc.png")).convert("RGB"), np.float32) / 255.0
    pw_a = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_armor_part_wear.png")).convert("RGBA"), np.float32) / 255.0
    pw_h = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_helmet_wear.png")).convert("RGBA"), np.float32) / 255.0
    hm_a = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_helmet_masks_a.png")).convert("RGBA"), np.float32) / 255.0
    hm_b = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_helmet_masks_b.png")).convert("RGBA"), np.float32) / 255.0
    hm_c = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_helmet_masks_c.png")).convert("RGBA"), np.float32) / 255.0
    tm_a = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_torso_masks_a.png")).convert("RGBA"), np.float32) / 255.0
    tm_b = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_torso_masks_b.png")).convert("RGBA"), np.float32) / 255.0
    tm_c = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_torso_masks_c.png")).convert("RGBA"), np.float32) / 255.0
    lm_a = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_legs_masks_a.png")).convert("RGBA"), np.float32) / 255.0
    lm_b = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_legs_masks_b.png")).convert("RGBA"), np.float32) / 255.0
    lm_c = np.asarray(Image.open(os.path.join(OUT_DIR, "clone_legs_masks_c.png")).convert("RGBA"), np.float32) / 255.0

    def get_m(ma, mb, mc, idx):
        if idx == 0:
            return np.zeros((RES, RES), np.float32)
        if idx <= 4:
            return ma[:, :, idx - 1]
        if idx <= 8:
            if idx == 8:
                return np.clip((mb[:, :, 3] - 0.01) / 0.99, 0.0, 1.0)
            return mb[:, :, idx - 5]
        if idx == 12:
            return np.clip((mc[:, :, 3] - 0.01) / 0.99, 0.0, 1.0)
        return mc[:, :, idx - 9]

    def paint_layer(base, mask, col_rgb, wear, paintable):
        # Battlefront II realistic weathered paint: multiply-preserve AO crevices + crisp edge chips!
        luma = 0.299 * base[:, :, 0] + 0.587 * base[:, :, 1] + 0.114 * base[:, :, 2]
        ao_shade = np.clip(luma / 0.80, 0.25, 1.12)
        effective_m = np.clip(mask * paintable * (1.0 - wear * 0.42), 0.0, 1.0)[:, :, None]
        painted = np.array(col_rgb, np.float32)[None, None, :] * ao_shade[:, :, None]
        return base * (1.0 - effective_m) + painted * effective_m

    presets = [
        ("1. SHINY WHITE", 0, (0.92, 0.93, 0.91), 0, (0.92, 0.93, 0.91), 0, (0.92, 0.93, 0.91), False),
        ("2. 501ST LEGION", 1, (0.09, 0.26, 0.62), 1, (0.09, 0.26, 0.62), 1, (0.09, 0.26, 0.62), False),
        ("3. CORUSCANT GUARD", 2, (0.64, 0.06, 0.09), 2, (0.64, 0.06, 0.09), 2, (0.64, 0.06, 0.09), False),
        ("4. 212TH ATTACK", 3, (0.86, 0.46, 0.04), 3, (0.86, 0.46, 0.04), 3, (0.86, 0.46, 0.04), False),
        ("5. 41ST ELITE CORPS", 4, (0.24, 0.42, 0.13), 4, (0.24, 0.42, 0.13), 4, (0.24, 0.42, 0.13), False),
        ("6. CAPTAIN REX (CT-7567)", 7, (0.08, 0.30, 0.68), 7, (0.08, 0.30, 0.68), 7, (0.08, 0.30, 0.68), False),
        ("7. REX HELMET CLOSE-UP", 7, (0.08, 0.30, 0.68), 7, (0.08, 0.30, 0.68), 7, (0.08, 0.30, 0.68), True),
        ("8. ARC TROOPER (FIVES)", 8, (0.09, 0.25, 0.64), 8, (0.09, 0.25, 0.64), 8, (0.09, 0.25, 0.64), False),
    ]

    armor_mat = bpy.data.materials.get("Clone_501st_Armor")
    helmet_mat = bpy.data.materials.get("Clone_501st_Helmet")

    def swap_mat_albedo(mat, img_path):
        if not mat or not mat.use_nodes:
            return
        nt = mat.node_tree
        bsdf = None
        for n in nt.nodes:
            if n.type == "BSDF_PRINCIPLED":
                bsdf = n
                break
        if bsdf:
            # Battlefront II ceramic clearcoat plastoid look
            if "Coat Weight" in bsdf.inputs:
                bsdf.inputs["Coat Weight"].default_value = 0.45
                bsdf.inputs["Coat Roughness"].default_value = 0.22
        for n in nt.nodes:
            if n.type == "TEX_IMAGE" and n.image and ("_bc" in n.image.name.lower() or "albedo" in n.image.name.lower() or "tmp_preview" in n.image.name.lower()):
                new_im = bpy.data.images.load(img_path, check_existing=False)
                n.image = new_im
                break

    tmp_a = os.path.join(OUT_DIR, "_tmp_preview_armor.png")
    tmp_h = os.path.join(OUT_DIR, "_tmp_preview_helmet.png")
    tiles = []
    for idx_p, (title, hp, hc, tp, tc, lp, lc, is_closeup) in enumerate(presets):
        comp_h = paint_layer(shiny_h, get_m(hm_a, hm_b, hm_c, hp), hc, pw_h[:, :, 2], pw_h[:, :, 3])
        comp_a = paint_layer(shiny_a, get_m(tm_a, tm_b, tm_c, tp) * pw_a[:, :, 0], tc, pw_a[:, :, 2], pw_a[:, :, 3])
        comp_a = paint_layer(comp_a, get_m(lm_a, lm_b, lm_c, lp) * pw_a[:, :, 1], lc, pw_a[:, :, 2], pw_a[:, :, 3])
        Image.fromarray((np.clip(comp_h, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(tmp_h)
        Image.fromarray((np.clip(comp_a, 0.0, 1.0) * 255.0).astype(np.uint8), "RGB").save(tmp_a)
        swap_mat_albedo(armor_mat, tmp_a)
        swap_mat_albedo(helmet_mat, tmp_h)
        if is_closeup:
            # 3/4 tight helmet close-up proving Jaig Eyes + side-temple kill-tally hash marks!
            cam_obj.location = (-0.34, -0.62, 1.72)
            d_vec = mathutils.Vector((0.0, -0.01, 1.66)) - cam_obj.location
            cam_obj.rotation_euler = d_vec.to_track_quat("-Z", "Y").to_euler()
        else:
            cam_obj.location = (0.0, -3.15, 1.02)
            cam_obj.rotation_euler = (math.radians(87.0), 0.0, 0.0)
        tile_path = os.path.join(OUT_DIR, f"_tmp_tile_{idx_p}.png")
        scene.render.filepath = tile_path
        bpy.ops.render.render(write_still=True)
        tiles.append((title, Image.open(tile_path).convert("RGB")))

    # Assemble 4x2 sheet with clean labels
    from PIL import ImageDraw
    w, h = tiles[0][1].size
    sheet = Image.new("RGB", (w * 4, h * 2), (10, 12, 18))
    draw = ImageDraw.Draw(sheet)
    for idx_p, (title, im) in enumerate(tiles):
        cx = (idx_p % 4) * w
        cy = (idx_p // 4) * h
        sheet.paste(im, (cx, cy))
        draw.rectangle([cx + 18, cy + 18, cx + 380, cy + 56], fill=(12, 16, 26))
        draw.text((cx + 30, cy + 28), title, fill=(235, 220, 195))
    sheet.save(RENDER_OUT, optimize=True)
    for fp in [tmp_a, tmp_h] + [os.path.join(OUT_DIR, f"_tmp_tile_{i}.png") for i in range(len(presets))]:
        if os.path.exists(fp):
            os.remove(fp)
    print("[Markings] Saved 8-preset Battlefront II audit sheet:", RENDER_OUT)


if __name__ == "__main__":
    build_all_masks()
    if "--render" in sys.argv:
        render_legions_audit_sheet()
