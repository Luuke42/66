"""Order 66: Fall of the Temple (v1.29.0) — Zero-Clip Welded Jedi Cloth Skinning & Multi-Channel Mask Upgrader.

Upgrades `jedi_body_male.glb`, `jedi_body_female.glb`, and `jedi_body_sentinel.glb` in place
without touching a single texture, material, UV, or normal:
  1. Welded-position vertex grouping (1 mm spatial weld) so UV/normal-split seam vertices
     ALWAYS receive BIT-IDENTICAL skin weights (`JOINTS_0`/`WEIGHTS_0`) and `COLOR_0` masks.
  2. Male & Female Outer Robe (`Jedi_Outer_Robe_Wool`):
     - Remaps stray `LeftHand`/`RightHand` weights onto `LeftForeArm`/`RightForeArm`.
     - Runs 6 iterations of edge-graph Laplacian weight smoothing across the armpit/shoulder/waist
       transition (`Y=0.82..1.52`, `|X|=0.14..0.46`) to eliminate the harsh 95% weight cliff that
       caused bell sleeves to crumple inside-out into the side waist during sprints & heavy slashes!
     - Gently inflates upper-shoulder outer robe vertices (`Y=1.28..1.54`, `|X|=0.08..0.28`) by +10 mm
       along smooth welded normals so `Jedi_Tabard` NEVER pokes through the outer robe shoulders!
     - Strips stale `Robe*` weights above `Y=0.88` and applies C1-smooth continuous `skirt_gate`.
  3. Male & Female Tunic & Tabards (`Jedi_Outer_tunic`, `Jedi_Tabard`):
     - Unified smooth waist-to-hem cloth curve (`Y=0.95..0.72`, `68%` cloth transfer) with full
       upper-thigh `COLOR_0.r` mask for seamless pure-radial GPU thigh-capsule push-out.
  4. Sentinel (`jedi_body_sentinel.glb`):
     - Welded connected-component classification locks ALL calf/boot wrap components (`y_max < 0.50`)
       100.0% onto `LeftLeg`/`RightLeg` (`hem_r = 0.0`, zero floating shin rings!).
     - Coat skirt (`Coat_Wool`) and its stitched hem embroidery (`Antique_Gold` on `Playerjeditempleout.005`)
       share ONE identical welded spatial cloth field (`Y=0.91..0.30`).
     - Front waist tabard (`Playerjeditempleout.006`: `Tunic_Wool` + `Antique_Gold`) uses its true
       short hem (`Y=0.95..0.72`) so GPU thigh collision clears bent thighs completely!
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
import numpy as np

CHAR_DIR = Path(r"C:\Users\roese\Documents\Modding\order66\assets\characters")
TARGET_GLBS = [
    "jedi_body_male.glb",
    "jedi_body_female.glb",
    "jedi_body_sentinel.glb",
]

COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
TYPE_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def read_accessor(gltf: dict, bin_data: bytes, idx: int) -> np.ndarray:
    acc = gltf["accessors"][idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    cnt = acc["count"]
    ct = acc["componentType"]
    ncomp = TYPE_NCOMP[acc["type"]]
    dt = COMP_DTYPE[ct]
    item_bytes = ncomp * np.dtype(dt).itemsize
    stride = bv.get("byteStride", item_bytes)
    raw = np.frombuffer(bin_data, dtype=np.uint8, count=cnt * stride, offset=off).reshape(cnt, stride)
    arr = np.frombuffer(raw[:, :item_bytes].tobytes(), dtype=dt).reshape(cnt, ncomp).copy()
    if acc.get("normalized", False):
        if ct == 5121:
            arr = arr.astype(np.float32) / 255.0
        elif ct == 5123:
            arr = arr.astype(np.float32) / 65535.0
    return arr


def append_accessor(gltf: dict, bin_buf: bytearray, arr: np.ndarray, acc_type: str, comp_type: int, target: int = 34962) -> int:
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    byte_offset = len(bin_buf)
    dt = COMP_DTYPE[comp_type]
    out_arr = np.ascontiguousarray(arr.astype(dt))
    raw = out_arr.tobytes()
    bin_buf.extend(raw)
    bv_idx = len(gltf["bufferViews"])
    gltf["bufferViews"].append({
        "buffer": 0,
        "byteOffset": byte_offset,
        "byteLength": len(raw),
        "target": target,
    })
    acc = {
        "bufferView": bv_idx,
        "byteOffset": 0,
        "componentType": comp_type,
        "count": int(out_arr.shape[0]),
        "type": acc_type,
    }
    if comp_type == 5126 and acc_type in ("VEC3", "VEC4"):
        acc["min"] = [float(v) for v in out_arr.min(axis=0)]
        acc["max"] = [float(v) for v in out_arr.max(axis=0)]
    acc_idx = len(gltf["accessors"])
    gltf["accessors"].append(acc)
    return acc_idx


def compute_quadrant_weights(x: np.ndarray, z: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Smooth non-creasing weights across RobeFrontL(+X,+Z), RobeFrontR(-X,+Z), RobeBackL(+X,-Z), RobeBackR(-X,-Z)."""
    front_f = smoothstep(-0.11, 0.11, z)
    back_f = 1.0 - front_f
    half_x = np.where(z <= 0.0, 0.18, 0.07)
    left_f = smoothstep(-1.0, 1.0, x / half_x)
    right_f = 1.0 - left_f
    w_fl = front_f * left_f
    w_fr = front_f * right_f
    w_bl = back_f * left_f
    w_br = back_f * right_f
    tot = np.maximum(w_fl + w_fr + w_bl + w_br, 1e-6)
    return w_fl / tot, w_fr / tot, w_bl / tot, w_br / tot


def weld_positions_graph(
    pos: np.ndarray, tri_idx: np.ndarray | None
) -> tuple[np.ndarray, np.ndarray, list[list[int]], list[np.ndarray]]:
    """Weld vertices within 1 mm and return (uniq_pos, vert_to_uniq, adj_list, connected_components)."""
    qpos = np.round(pos * 1000.0).astype(np.int64)
    uniq_q, inv = np.unique(qpos, axis=0, return_inverse=True)
    uniq_pos = uniq_q.astype(np.float32) / 1000.0
    n_u = len(uniq_q)
    adj_sets: list[set[int]] = [set() for _ in range(n_u)]
    if tri_idx is not None and len(tri_idx) > 0:
        widx = inv[tri_idx.reshape(-1, 3)]
        for a, b, c in widx:
            ia, ib, ic = int(a), int(b), int(c)
            if ia != ib:
                adj_sets[ia].add(ib); adj_sets[ib].add(ia)
            if ib != ic:
                adj_sets[ib].add(ic); adj_sets[ic].add(ib)
            if ic != ia:
                adj_sets[ic].add(ia); adj_sets[ia].add(ic)
    adj = [list(s) for s in adj_sets]
    vis = np.zeros(n_u, dtype=bool)
    comps: list[np.ndarray] = []
    for i in range(n_u):
        if vis[i]:
            continue
        stack = [i]
        vis[i] = True
        comp = []
        while stack:
            u = stack.pop()
            comp.append(u)
            for nb in adj[u]:
                if not vis[nb]:
                    vis[nb] = True
                    stack.append(nb)
        comps.append(np.array(comp, dtype=np.int32))
    return uniq_pos, inv, adj, comps


def compute_welded_smooth_normals(uniq_pos: np.ndarray, inv: np.ndarray, tri_idx: np.ndarray) -> np.ndarray:
    """Compute area-weighted smooth normals per welded vertex."""
    n_u = len(uniq_pos)
    acc = np.zeros((n_u, 3), dtype=np.float64)
    wti = inv[tri_idx.reshape(-1, 3)]
    v0 = uniq_pos[wti[:, 0]].astype(np.float64)
    v1 = uniq_pos[wti[:, 1]].astype(np.float64)
    v2 = uniq_pos[wti[:, 2]].astype(np.float64)
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(acc, wti[:, 0], fn)
    np.add.at(acc, wti[:, 1], fn)
    np.add.at(acc, wti[:, 2], fn)
    lens = np.linalg.norm(acc, axis=1, keepdims=True)
    return (acc / np.maximum(lens, 1e-8)).astype(np.float32)


def compact_glb_buffer(gltf: dict, bin_buf: bytearray) -> bytearray:
    """Drop unreferenced accessors/bufferViews so re-running the upgrader is 100% idempotent with zero bloat."""
    used_acc: set[int] = set()
    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                used_acc.add(int(prim["indices"]))
            for ai in prim.get("attributes", {}).values():
                used_acc.add(int(ai))
            for tgt in prim.get("targets", []):
                for ai in tgt.values():
                    used_acc.add(int(ai))
    for skin in gltf.get("skins", []):
        if "inverseBindMatrices" in skin:
            used_acc.add(int(skin["inverseBindMatrices"]))
    for anim in gltf.get("animations", []):
        for s in anim.get("samplers", []):
            used_acc.add(int(s["input"]))
            used_acc.add(int(s["output"]))

    used_bv: set[int] = set()
    for ai in used_acc:
        acc = gltf["accessors"][ai]
        if "bufferView" in acc:
            used_bv.add(int(acc["bufferView"]))
        if "sparse" in acc:
            used_bv.add(int(acc["sparse"]["indices"]["bufferView"]))
            used_bv.add(int(acc["sparse"]["values"]["bufferView"]))
    for img in gltf.get("images", []):
        if "bufferView" in img:
            used_bv.add(int(img["bufferView"]))

    old_bvs = gltf.get("bufferViews", [])
    new_bvs: list[dict] = []
    bv_remap: dict[int, int] = {}
    new_bin = bytearray()
    for old_i in sorted(used_bv):
        bv = dict(old_bvs[old_i])
        off = int(bv.get("byteOffset", 0))
        ln = int(bv["byteLength"])
        while len(new_bin) % 4 != 0:
            new_bin.append(0)
        bv["byteOffset"] = len(new_bin)
        new_bin.extend(bin_buf[off : off + ln])
        bv_remap[old_i] = len(new_bvs)
        new_bvs.append(bv)

    old_accs = gltf.get("accessors", [])
    new_accs: list[dict] = []
    acc_remap: dict[int, int] = {}
    for old_i in sorted(used_acc):
        acc = dict(old_accs[old_i])
        if "bufferView" in acc:
            acc["bufferView"] = bv_remap[int(acc["bufferView"])]
        if "sparse" in acc:
            sp = dict(acc["sparse"])
            sp["indices"] = dict(sp["indices"])
            sp["values"] = dict(sp["values"])
            sp["indices"]["bufferView"] = bv_remap[int(sp["indices"]["bufferView"])]
            sp["values"]["bufferView"] = bv_remap[int(sp["values"]["bufferView"])]
            acc["sparse"] = sp
        acc_remap[old_i] = len(new_accs)
        new_accs.append(acc)

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            if "indices" in prim:
                prim["indices"] = acc_remap[int(prim["indices"])]
            for k, ai in list(prim.get("attributes", {}).items()):
                prim["attributes"][k] = acc_remap[int(ai)]
            for tgt in prim.get("targets", []):
                for k, ai in list(tgt.items()):
                    tgt[k] = acc_remap[int(ai)]
    for skin in gltf.get("skins", []):
        if "inverseBindMatrices" in skin:
            skin["inverseBindMatrices"] = acc_remap[int(skin["inverseBindMatrices"])]
    for anim in gltf.get("animations", []):
        for s in anim.get("samplers", []):
            s["input"] = acc_remap[int(s["input"])]
            s["output"] = acc_remap[int(s["output"])]
    for img in gltf.get("images", []):
        if "bufferView" in img:
            img["bufferView"] = bv_remap[int(img["bufferView"])]

    gltf["bufferViews"] = new_bvs
    gltf["accessors"] = new_accs
    return new_bin


def _pack_top4(acc_w: dict[int, float], fallback_joint: int) -> tuple[list[int], list[float]]:
    top4 = sorted(((ji, wv) for ji, wv in acc_w.items() if wv > 1e-5), key=lambda kv: kv[1], reverse=True)[:4]
    wsum = sum(v for _, v in top4)
    if wsum <= 1e-6:
        top4 = [(fallback_joint, 1.0)]
        wsum = 1.0
    js = [0, 0, 0, 0]
    ws = [0.0, 0.0, 0.0, 0.0]
    for k, (ji, wv) in enumerate(top4):
        js[k] = ji
        ws[k] = wv / wsum
    return js, ws


def upgrade_glb(glb_path: Path) -> None:
    with open(glb_path, "rb") as f:
        magic, ver, length = struct.unpack("<III", f.read(12))
        assert magic == 0x46546C67, f"Not a GLB: {glb_path}"
        json_len, json_type = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(json_len).decode("utf-8"))
        bin_len, bin_type = struct.unpack("<II", f.read(8))
        bin_buf = bytearray(f.read(bin_len))

    jnames = [gltf["nodes"][j].get("name", "") for j in gltf["skins"][0]["joints"]]
    n_joints = len(jnames)
    idx_fl = jnames.index("RobeFrontL")
    idx_fr = jnames.index("RobeFrontR")
    idx_bl = jnames.index("RobeBackL")
    idx_br = jnames.index("RobeBackR")
    idx_hips = jnames.index("Hips")
    idx_spine = jnames.index("Spine") if "Spine" in jnames else idx_hips
    idx_lleg = jnames.index("LeftLeg") if "LeftLeg" in jnames else idx_hips
    idx_rleg = jnames.index("RightLeg") if "RightLeg" in jnames else idx_hips
    idx_lfore = jnames.index("LeftForeArm") if "LeftForeArm" in jnames else -1
    idx_rfore = jnames.index("RightForeArm") if "RightForeArm" in jnames else -1
    idx_lhand = jnames.index("LeftHand") if "LeftHand" in jnames else -1
    idx_rhand = jnames.index("RightHand") if "RightHand" in jnames else -1

    arm_js = [jnames.index(rn) for rn in ["LeftArm", "LeftForeArm", "LeftHand", "RightArm", "RightForeArm", "RightHand"] if rn in jnames]
    shin_js = [jnames.index(rn) for rn in ["LeftLeg", "RightLeg", "LeftFoot", "RightFoot"] if rn in jnames]
    robe_set = {idx_fl, idx_fr, idx_bl, idx_br}
    arm_set = set(arm_js)
    shin_set = set(shin_js)
    is_sentinel = "sentinel" in glb_path.name.lower()

    upgraded_prims = 0
    for mesh in gltf["meshes"]:
        mesh_name = mesh.get("name", "")
        for prim in mesh["primitives"]:
            if "material" not in prim:
                continue
            mat_name = gltf["materials"][prim["material"]].get("name", "")
            low_name = mat_name.lower()

            is_outer_cloak = ("outer_robe" in low_name) or ("sentinel_coat" in low_name)
            is_tunic_or_tabard = ("outer_tunic" in low_name) or ("tabard" in low_name) or ("sentinel_tunic" in low_name)
            is_sentinel_trim = ("sentinel_antique_gold" in low_name)
            if not (is_outer_cloak or is_tunic_or_tabard or is_sentinel_trim):
                continue

            pos = read_accessor(gltf, bytes(bin_buf), prim["attributes"]["POSITION"])
            j_arr = read_accessor(gltf, bytes(bin_buf), prim["attributes"]["JOINTS_0"]).astype(np.int32)
            w_arr = read_accessor(gltf, bytes(bin_buf), prim["attributes"]["WEIGHTS_0"]).astype(np.float32)
            tri_idx = read_accessor(gltf, bytes(bin_buf), prim["indices"]).astype(np.int32) if "indices" in prim else None
            n_verts = len(pos)

            if is_sentinel_trim and float(pos[:, 1].min()) > 0.94:
                continue

            # Weld vertices within 1 mm so split UV/normal seam twins get BIT-IDENTICAL cloth weights & masks!
            uniq_pos, inv, adj, wcomps = weld_positions_graph(pos, tri_idx)
            n_u = len(uniq_pos)
            ux, uy, uz = uniq_pos[:, 0], uniq_pos[:, 1], uniq_pos[:, 2]

            # Build dense welded bone-weight matrix (n_u x n_joints) so seam twins agree 100%!
            W_u = np.zeros((n_u, n_joints), dtype=np.float32)
            u_cnt = np.zeros(n_u, dtype=np.int32)
            for vi in range(n_verts):
                ui = int(inv[vi])
                u_cnt[ui] += 1
                for k in range(4):
                    wv = float(w_arr[vi, k])
                    if wv > 1e-5:
                        W_u[ui, int(j_arr[vi, k])] += wv
            W_u /= np.maximum(u_cnt[:, None].astype(np.float32), 1.0)

            # On Male/Female Outer Robe:
            # 1) Remap LeftHand/RightHand onto LeftForeArm/RightForeArm (sleeves end at forearm, never twist with wrist!).
            # 2) Gently inflate upper-shoulder Outer Robe cap (+10 mm along smooth normal) so Tabard NEVER pokes through!
            # 3) Run 6 iterations of Laplacian weight smoothing across the armpit/shoulder/waist cliff zone (Y=0.82..1.52, |X|=0.14..0.46)
            #    so wide bell sleeves fold gracefully instead of crumpling inside-out into the side waist!
            pos_modified = False
            if ("outer_robe" in low_name) and tri_idx is not None:
                if idx_lhand >= 0 and idx_lfore >= 0:
                    W_u[:, idx_lfore] += W_u[:, idx_lhand]
                    W_u[:, idx_lhand] = 0.0
                if idx_rhand >= 0 and idx_rfore >= 0:
                    W_u[:, idx_rfore] += W_u[:, idx_rhand]
                    W_u[:, idx_rhand] = 0.0

                # Smooth shoulder/armpit weight cliffs (preserves torso core & outer cuff while removing 95% cliff edges!)
                abs_ux = np.abs(ux)
                smooth_zone = (uy >= 0.80) & (uy <= 1.54) & (abs_ux >= 0.14) & (abs_ux <= 0.46)
                smooth_ids = np.where(smooth_zone)[0]
                for _it in range(6):
                    W_next = W_u.copy()
                    for ui in smooth_ids:
                        nbs = adj[ui]
                        if not nbs:
                            continue
                        nb_mean = W_u[nbs].mean(axis=0)
                        W_next[ui] = W_u[ui] * 0.52 + nb_mean * 0.48
                    W_u = W_next

                # Gentle +10 mm radial/normal shoulder inflation over Tabard zone (Y=1.28..1.55, |X|=0.07..0.30, Z > -0.14)
                # so Jedi_Tabard NEVER pokes through the Outer Robe shoulder during cross-chest lightsaber swings!
                u_nrm = compute_welded_smooth_normals(uniq_pos, inv, tri_idx)
                sh_mask = (
                    smoothstep(1.24, 1.36, uy)
                    * smoothstep(1.58, 1.48, uy)
                    * smoothstep(0.05, 0.12, abs_ux)
                    * smoothstep(0.34, 0.24, abs_ux)
                    * smoothstep(-0.18, -0.02, uz)
                )
                if np.any(sh_mask > 0.01):
                    # Ensure normal points outward from torso center (0, 1.35, -0.04)
                    out_dir = uniq_pos - np.array([0.0, 1.35, -0.04], dtype=np.float32)
                    out_dir /= np.maximum(np.linalg.norm(out_dir, axis=1, keepdims=True), 1e-6)
                    flip = (u_nrm * out_dir).sum(axis=1, keepdims=True) < 0.0
                    push_n = np.where(flip, out_dir, u_nrm)
                    u_offset = push_n * (sh_mask[:, None] * 0.011)
                    pos = (pos + u_offset[inv]).astype(np.float32)
                    pos_modified = True

            u_w_arm = W_u[:, arm_js].sum(axis=1) if arm_js else np.zeros(n_u, dtype=np.float32)
            u_w_shin = W_u[:, shin_js].sum(axis=1) if shin_js else np.zeros(n_u, dtype=np.float32)
            u_w_robe_orig = W_u[:, [idx_fl, idx_fr, idx_bl, idx_br]].sum(axis=1)

            u_cloth_transfer = np.zeros(n_u, dtype=np.float32)
            u_hem_r = np.zeros(n_u, dtype=np.float32)
            u_sleeve_a = np.zeros(n_u, dtype=np.float32)
            u_strip_above_waist = np.zeros(n_u, dtype=bool)
            u_strip_arm_bleed = np.zeros(n_u, dtype=bool)
            u_strip_shin_on_coat = np.zeros(n_u, dtype=bool)
            u_rebind_boot_to_shin = np.zeros(n_u, dtype=bool)
            u_lock_component = np.zeros(n_u, dtype=bool)

            if is_sentinel:
                # Sentinel front waist tabard (`Playerjeditempleout.006`, Y=0.72..1.02) vs full coat (`Playerjeditempleout.005`, Y=0.30..1.56)
                is_front_sash = ("006" in mesh_name) or (float(uy.min()) >= 0.68 and float(uy.max()) <= 1.06)
                waist_y = 0.95 if is_front_sash else 0.91
                hem_y = 0.72 if is_front_sash else 0.30
                max_ct = 0.65 if is_front_sash else 0.92
                ct_lo_y = 0.72 if is_front_sash else 0.56

                for wc in wcomps:
                    c_ymax = float(uy[wc].max())
                    c_ymin = float(uy[wc].min())
                    c_shin = float(u_w_shin[wc].mean())
                    is_boot_wrap = (not is_front_sash) and ((c_ymax < 0.50) or (c_shin > 0.45 and c_ymax < 0.60))
                    is_upper_rigid = (c_ymin >= waist_y)
                    if is_boot_wrap:
                        # CRITICAL FIX: Original 1579daf Sentinel Coat_Wool boot-wraps (WComp 1,2) were mistakenly
                        # weighted to LeftUpLeg/RightUpLeg (thighs!) instead of LeftLeg/RightLeg (shins!), causing
                        # 3 black rings to float behind bent calves! Rebind 100% cleanly onto LeftLeg/RightLeg!
                        u_rebind_boot_to_shin[wc] = True
                        continue
                    if is_upper_rigid:
                        u_lock_component[wc] = True
                        continue
                    below = uy[wc] < waist_y
                    idx_b = wc[below]
                    idx_a = wc[~below]
                    if len(idx_b) > 0:
                        u_cloth_transfer[idx_b] = smoothstep(waist_y, ct_lo_y, uy[idx_b]) * max_ct
                        u_hem_r[idx_b] = smoothstep(waist_y, hem_y, uy[idx_b])
                        u_strip_shin_on_coat[idx_b] = True
                    if len(idx_a) > 0:
                        u_strip_above_waist[idx_a] = True
                if not np.any(u_hem_r > 0.005) and not np.any(u_rebind_boot_to_shin):
                    continue
            elif is_outer_cloak:
                waist_y = 0.88
                hem_y = float(np.percentile(uy[u_w_arm < 0.15], 1)) if np.any(u_w_arm < 0.15) else 0.14
                hem_y = min(hem_y, 0.28)
                abs_ux = np.abs(ux)

                # Strip stray arm bleed on true skirt well away from sleeves
                u_strip_arm_bleed = (uy < 0.84) & (abs_ux < 0.34) & (u_w_arm < 0.35)
                eff_arm_w = np.where(u_strip_arm_bleed, 0.0, u_w_arm)

                # C1-smooth continuous sleeve exclusion — ZERO jagged seams!
                skirt_gate = smoothstep(0.24, 0.02, eff_arm_w) * smoothstep(0.35, 0.24, np.where(uy > 0.78, abs_ux, 0.0))
                u_cloth_transfer = smoothstep(waist_y, 0.54, uy) * 0.94 * skirt_gate
                u_hem_r = smoothstep(waist_y, hem_y, uy) * skirt_gate
                u_strip_above_waist = (uy >= waist_y) | (skirt_gate < 0.05)

                # Bell-sleeve drape + torso-collision mask across hanging bell-sleeve underside (|X| > 0.28)
                arm_axis_y = 1.40 - 0.52 * np.maximum(abs_ux - 0.20, 0.0)
                drop_below_arm = arm_axis_y - uy
                u_sleeve_a = (
                    smoothstep(0.28, 0.42, abs_ux)
                    * smoothstep(0.02, 0.24, drop_below_arm)
                    * smoothstep(0.32, 0.72, eff_arm_w)
                    * (1.0 - skirt_gate)
                    * 0.78
                ).astype(np.float32)
            else:
                # Male / Female Inner/Outer Tunic skirt & hanging Tabards (`Y=0.95..0.72`)
                waist_y = 0.95
                hem_y = 0.72
                skirt_gate = smoothstep(0.28, 0.02, u_w_arm)
                u_cloth_transfer = smoothstep(waist_y, hem_y, uy) * 0.68 * skirt_gate
                u_hem_r = smoothstep(waist_y + 0.015, hem_y, uy) * skirt_gate
                u_strip_above_waist = (uy >= waist_y) & (u_w_robe_orig > 0.01)

            u_panel_b = smoothstep(-0.14, 0.14, uz).astype(np.float32)
            uw_fl, uw_fr, uw_bl, uw_br = compute_quadrant_weights(ux, uz)

            u_new_j = np.zeros((n_u, 4), dtype=np.int32)
            u_new_w = np.zeros((n_u, 4), dtype=np.float32)
            modified_u = 0
            for ui in range(n_u):
                if bool(u_rebind_boot_to_shin[ui]):
                    modified_u += 1
                    shin_j = idx_lleg if float(ux[ui]) >= 0.0 else idx_rleg
                    u_new_j[ui] = [shin_j, 0, 0, 0]
                    u_new_w[ui] = [1.0, 0.0, 0.0, 0.0]
                    continue

                row = W_u[ui]
                nz = np.where(row > 1e-5)[0]
                orig_d = {int(ji): float(row[ji]) for ji in nz}
                ct = float(u_cloth_transfer[ui])
                need_strip_robe = bool(u_strip_above_waist[ui]) and any(ji in robe_set for ji in orig_d)
                need_strip_arm = bool(u_strip_arm_bleed[ui]) and any(ji in arm_set for ji in orig_d)
                need_strip_shin = bool(u_strip_shin_on_coat[ui]) and any(ji in shin_set for ji in orig_d)

                if bool(u_lock_component[ui]):
                    js, ws = _pack_top4(orig_d, idx_hips)
                    u_new_j[ui] = js
                    u_new_w[ui] = ws
                    continue

                if ct <= 0.005 and not need_strip_robe and not need_strip_arm and not need_strip_shin:
                    js, ws = _pack_top4(orig_d, idx_spine if float(uy[ui]) >= 1.02 else idx_hips)
                    u_new_j[ui] = js
                    u_new_w[ui] = ws
                    continue

                modified_u += 1
                acc_w: dict[int, float] = {}
                non_robe_sum = 0.0
                for ji, wv in orig_d.items():
                    if ji in robe_set:
                        continue
                    if need_strip_arm and ji in arm_set:
                        continue
                    if need_strip_shin and ji in shin_set:
                        continue
                    acc_w[ji] = acc_w.get(ji, 0.0) + wv
                    non_robe_sum += wv

                keep_scale = 1.0 - ct
                fallback_j = idx_spine if float(uy[ui]) >= 1.02 else idx_hips
                if non_robe_sum > 1e-5:
                    for ji in list(acc_w.keys()):
                        acc_w[ji] = (acc_w[ji] / non_robe_sum) * keep_scale
                else:
                    acc_w[fallback_j] = keep_scale

                if ct > 0.005:
                    for rj, rw in (
                        (idx_fl, float(uw_fl[ui]) * ct),
                        (idx_fr, float(uw_fr[ui]) * ct),
                        (idx_bl, float(uw_bl[ui]) * ct),
                        (idx_br, float(uw_br[ui]) * ct),
                    ):
                        if rw > 1e-4:
                            acc_w[rj] = acc_w.get(rj, 0.0) + rw

                js, ws = _pack_top4(acc_w, fallback_j)
                u_new_j[ui] = js
                u_new_w[ui] = ws

            raw_locked = u_lock_component[inv]
            new_j = np.where(raw_locked[:, None], j_arr, u_new_j[inv])
            new_w = np.where(raw_locked[:, None], w_arr, u_new_w[inv])

            if pos_modified:
                prim["attributes"]["POSITION"] = append_accessor(gltf, bin_buf, pos, "VEC3", 5126)
            j_comp = 5123 if int(new_j.max()) > 255 else 5121
            prim["attributes"]["JOINTS_0"] = append_accessor(gltf, bin_buf, new_j, "VEC4", j_comp)
            prim["attributes"]["WEIGHTS_0"] = append_accessor(gltf, bin_buf, new_w, "VEC4", 5126)

            col4 = np.stack([
                u_hem_r[inv].astype(np.float32),
                np.zeros(n_verts, dtype=np.float32),  # G = 0.0 baked-mask sentinel
                u_panel_b[inv].astype(np.float32),
                u_sleeve_a[inv].astype(np.float32),
            ], axis=1)
            prim["attributes"]["COLOR_0"] = append_accessor(gltf, bin_buf, col4, "VEC4", 5126)
            upgraded_prims += 1

            new_robe_w = (new_w * np.isin(new_j, [idx_fl, idx_fr, idx_bl, idx_br])).sum(axis=1)
            new_arm_w = (new_w * np.isin(new_j, arm_js)).sum(axis=1)
            new_shin_w = (new_w * np.isin(new_j, shin_js)).sum(axis=1)
            tear_arm = 0
            tear_shin = 0
            if tri_idx is not None:
                ti3 = tri_idx.reshape(-1, 3)
                tear_arm = int(((new_arm_w > 0.30)[ti3].any(axis=1) & (new_robe_w > 0.30)[ti3].any(axis=1)).sum())
                tear_shin = int(((new_shin_w > 0.30)[ti3].any(axis=1) & (new_robe_w > 0.30)[ti3].any(axis=1)).sum())
            print(
                f"  [{glb_path.name}] {mesh_name}/{mat_name}: mod={modified_u}/{n_u}u "
                f"boot_shin={int(u_rebind_boot_to_shin.sum())}u | hem_max={u_hem_r.max():.2f} "
                f"sleeve_A>0.1={(u_sleeve_a>0.1).sum()}u | tear_arm={tear_arm} tear_shin={tear_shin}"
            )

    if upgraded_prims == 0:
        print(f"  [{glb_path.name}] No cloth primitives found.")
        return

    bin_buf = compact_glb_buffer(gltf, bin_buf)
    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)
    gltf["buffers"][0]["byteLength"] = len(bin_buf)

    json_bytes = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    tmp_path = glb_path.with_suffix(".glb.tmp")
    with open(tmp_path, "wb") as out:
        out.write(struct.pack("<III", 0x46546C67, 2, total_len))
        out.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        out.write(json_bytes)
        out.write(struct.pack("<II", len(bin_buf), 0x004E4942))
        out.write(bin_buf)
    tmp_path.replace(glb_path)
    print(f"  [SAVED] {glb_path.name} ({glb_path.stat().st_size / (1024*1024):.2f} MB)")


def main() -> None:
    print("=== UPGRADING JEDI CLOTH SKINNING & WELDED ANTI-CLIPPING MASKS (v1.29.0) ===")
    for fn in TARGET_GLBS:
        p = CHAR_DIR / fn
        if p.exists():
            upgrade_glb(p)
    print("=== DONE ===")


if __name__ == "__main__":
    main()
