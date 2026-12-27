"""Order 66: Fall of the Temple (v1.27.0) — Triple-A Jedi Cloth Skinning & Multi-Channel Mask Upgrader.

Upgrades `jedi_body_male.glb`, `jedi_body_female.glb`, and `jedi_body_sentinel.glb` in place
without touching a single texture, material, UV, or normal:
  1. Frees lower cloak / coat / tunic-skirt / tabard vertices from thigh-gluing (`LeftUpLeg` /
     `RightUpLeg` / `Hips`) and smoothly blends them onto the 4 canonical cloth bones
     (`RobeFrontL`, `RobeFrontR`, `RobeBackL`, `RobeBackR`) with seamless cross-panel falloff.
  2. Bakes a 4-channel `COLOR_0` (VEC4 FLOAT) cloth physics mask onto every Jedi cloth mesh
     (including `jedi_body_sentinel.glb`, which previously had no `COLOR_0` attribute!):
       - R: Quadratic skirt/cloak hem drape weight (0.0 above waist -> 1.0 at hem)
       - G: 0.0 sentinel (enables spatial cloth shader; unbaked meshes default to 1.0)
       - B: Front/back panel factor (0.0 = back cape, 0.5 = side, 1.0 = front lapel/tabard)
       - A: Hanging bell-sleeve drape weight on wide outer-robe sleeves (0.0 elsewhere)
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
    # Continuous smooth front/back split around z = 0 (soft +-0.10m side seam transition)
    front_f = smoothstep(-0.10, 0.10, z)
    back_f = 1.0 - front_f
    # Continuous smooth left/right split around x = 0 (wider +-0.16m overlap on back cape so it moves as one sheet!)
    half_x = np.where(z <= 0.0, 0.16, 0.06)
    left_f = smoothstep(-1.0, 1.0, x / half_x)
    right_f = 1.0 - left_f
    w_fl = front_f * left_f
    w_fr = front_f * right_f
    w_bl = back_f * left_f
    w_br = back_f * right_f
    tot = np.maximum(w_fl + w_fr + w_bl + w_br, 1e-6)
    return w_fl / tot, w_fr / tot, w_bl / tot, w_br / tot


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


def upgrade_glb(glb_path: Path) -> None:
    with open(glb_path, "rb") as f:
        magic, ver, length = struct.unpack("<III", f.read(12))
        assert magic == 0x46546C67, f"Not a GLB: {glb_path}"
        json_len, json_type = struct.unpack("<II", f.read(8))
        gltf = json.loads(f.read(json_len).decode("utf-8"))
        bin_len, bin_type = struct.unpack("<II", f.read(8))
        bin_buf = bytearray(f.read(bin_len))

    jnames = [gltf["nodes"][j].get("name", "") for j in gltf["skins"][0]["joints"]]
    idx_fl = jnames.index("RobeFrontL")
    idx_fr = jnames.index("RobeFrontR")
    idx_bl = jnames.index("RobeBackL")
    idx_br = jnames.index("RobeBackR")
    idx_hips = jnames.index("Hips")
    arm_js = [jnames.index(rn) for rn in ["LeftArm", "LeftForeArm", "RightArm", "RightForeArm"] if rn in jnames]

    upgraded_prims = 0
    for mesh in gltf["meshes"]:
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

            x = pos[:, 0]
            y = pos[:, 1]
            z = pos[:, 2]
            n_verts = len(pos)

            # Identify arm/sleeve vertices so we NEVER steal sleeve skinning onto skirt bones!
            w_arm = (w_arr * np.isin(j_arr, arm_js)).sum(axis=1)
            is_sleeve = w_arm > 0.25
            existing_robe_w = (w_arr * np.isin(j_arr, [idx_fl, idx_fr, idx_bl, idx_br])).sum(axis=1)

            # Skip rigid non-cloth Sentinel gold primitives (belt/pouch/buckle hardware with zero cloth weight).
            if is_sentinel_trim and not np.any(existing_robe_w > 0.05):
                continue

            # Determine vertical bounds for cloth freeing & hem mask
            if "sentinel" in glb_path.name.lower():
                # Unified curve across Sentinel Coat_Wool, Tunic_Wool, and stitched Antique_Gold hem embroidery
                # so gold trim tracks coat & sash wool pixel-for-pixel with zero seam detachment!
                waist_y = 0.92
                hem_y = 0.30
                on_cloth_panel = (~is_sleeve) & (existing_robe_w > 0.05 if is_sentinel_trim else (y < waist_y))
                cloth_transfer = np.where(on_cloth_panel, smoothstep(waist_y, 0.56, y) * 0.96, 0.0)
                hem_r = np.where(on_cloth_panel, smoothstep(waist_y, hem_y, y), 0.0)
            elif is_outer_cloak:
                # Start freeing strictly below the waist/belt line (y < 0.91) so upper-back cloak
                # stays cleanly outside the inner tunic/belt with zero poke-through during sprint leans!
                waist_y = 0.91
                hem_y = float(np.percentile(y[~is_sleeve], 1)) if np.any(~is_sleeve) else 0.14
                hem_y = min(hem_y, 0.32)
                # Blend 96% onto free cloth bones by y=0.60 so cloak billows freely off the legs!
                cloth_transfer = smoothstep(waist_y, 0.60, y) * 0.96
                cloth_transfer = np.where(is_sleeve, 0.0, cloth_transfer)
                # Hem mask R: 0 above waist -> 1 at bottom hem
                hem_r = smoothstep(waist_y, hem_y, y)
                hem_r = np.where(is_sleeve, 0.0, hem_r)
            else:
                # Unified curve across Tunic skirt & hanging front/back Tabards (below belt y=0.94 down to y=0.72)
                # so tabards ride cleanly over the tunic skirt with zero interpenetration!
                waist_y = 0.94
                hem_y = 0.72
                # Keep ~20% leg/hips follow so shorter tunic skirt never clips knees while swinging fluidly!
                cloth_transfer = smoothstep(waist_y, hem_y, y) * 0.80
                cloth_transfer = np.where(is_sleeve, 0.0, cloth_transfer)
                hem_r = smoothstep(waist_y, hem_y, y)
                hem_r = np.where(is_sleeve, 0.0, hem_r)

            # Wide Jedi outer robe bell-sleeves: follow the exact A-pose sloped forearm centerline
            # so the upper sleeve stays anchored to the arm while the hanging lower drape swings freely!
            sleeve_a = np.zeros(n_verts, dtype=np.float32)
            if "outer_robe" in low_name:
                abs_x = np.abs(x)
                arm_axis_y = 1.40 - 0.52 * np.maximum(abs_x - 0.20, 0.0)
                drop_below_arm = arm_axis_y - y
                in_bell = is_sleeve & (abs_x > 0.24) & (drop_below_arm > 0.02)
                sleeve_a = np.where(
                    in_bell,
                    smoothstep(0.02, 0.28, drop_below_arm) * smoothstep(0.24, 0.38, abs_x) * 0.95,
                    0.0,
                ).astype(np.float32)

            # Front/back panel side channel B (0.0 = back cape, 1.0 = front lapel/tabard)
            panel_b = smoothstep(-0.14, 0.14, z).astype(np.float32)

            # Compute new 4-bone skin weights per vertex cleanly
            w_fl, w_fr, w_bl, w_br = compute_quadrant_weights(x, z)
            new_j = j_arr.copy()
            new_w = w_arr.copy()

            robe_set = {idx_fl, idx_fr, idx_bl, idx_br}
            affected_count = 0
            for vi in range(n_verts):
                ct = float(cloth_transfer[vi])
                if ct <= 0.005:
                    continue
                affected_count += 1
                # Gather existing non-robe bone weights scaled by (1 - ct)
                acc_w: dict[int, float] = {}
                keep_scale = 1.0 - ct
                non_robe_sum = 0.0
                for k in range(4):
                    ji = int(j_arr[vi, k])
                    wv = float(w_arr[vi, k])
                    if wv <= 1e-5:
                        continue
                    if ji not in robe_set:
                        acc_w[ji] = acc_w.get(ji, 0.0) + wv
                        non_robe_sum += wv
                if non_robe_sum > 1e-5:
                    for ji in list(acc_w.keys()):
                        acc_w[ji] = (acc_w[ji] / non_robe_sum) * keep_scale
                else:
                    acc_w[idx_hips] = keep_scale

                # Add smooth quadrant robe weights scaled by ct
                for rj, rw in (
                    (idx_fl, float(w_fl[vi]) * ct),
                    (idx_fr, float(w_fr[vi]) * ct),
                    (idx_bl, float(w_bl[vi]) * ct),
                    (idx_br, float(w_br[vi]) * ct),
                ):
                    if rw > 1e-4:
                        acc_w[rj] = acc_w.get(rj, 0.0) + rw

                # Keep top 4 weights and re-normalize to exact 1.0
                top4 = sorted(acc_w.items(), key=lambda kv: kv[1], reverse=True)[:4]
                wsum = sum(v for _, v in top4)
                if wsum <= 1e-6:
                    top4 = [(idx_hips, 1.0)]
                    wsum = 1.0
                for k in range(4):
                    if k < len(top4):
                        new_j[vi, k] = top4[k][0]
                        new_w[vi, k] = top4[k][1] / wsum
                    else:
                        new_j[vi, k] = 0
                        new_w[vi, k] = 0.0

            # Write updated JOINTS_0 (UNSIGNED_SHORT), WEIGHTS_0 (FLOAT), and 4-channel COLOR_0 (FLOAT)
            j_comp = 5123 if int(new_j.max()) > 255 else 5121
            prim["attributes"]["JOINTS_0"] = append_accessor(gltf, bin_buf, new_j, "VEC4", j_comp)
            prim["attributes"]["WEIGHTS_0"] = append_accessor(gltf, bin_buf, new_w, "VEC4", 5126)

            col4 = np.stack([
                hem_r.astype(np.float32),
                np.zeros(n_verts, dtype=np.float32),  # G = 0.0 baked-mask sentinel!
                panel_b,
                sleeve_a,
            ], axis=1)
            prim["attributes"]["COLOR_0"] = append_accessor(gltf, bin_buf, col4, "VEC4", 5126)
            upgraded_prims += 1

            lo_mask = (y < 0.80) & (~is_sleeve)
            new_robe_w = (new_w * np.isin(new_j, [idx_fl, idx_fr, idx_bl, idx_br])).sum(axis=1)
            mean_lo = float(new_robe_w[lo_mask].mean()) if np.any(lo_mask) else 0.0
            print(
                f"  [{glb_path.name}] {mat_name}: freed {affected_count}/{n_verts}v | "
                f"lower robe_w mean={mean_lo:.3f} | hem_R max={hem_r.max():.2f} | sleeve_A>0.1={(sleeve_a>0.1).sum()}v"
            )

    if upgraded_prims == 0:
        print(f"  [{glb_path.name}] No cloth primitives found.")
        return

    # Compact orphaned accessors/bufferViews and repack GLB cleanly with 4-byte alignment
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
    print("=== UPGRADING JEDI CLOTH SKINNING & MULTI-CHANNEL MASKS ===")
    for fn in TARGET_GLBS:
        p = CHAR_DIR / fn
        if p.exists():
            upgrade_glb(p)
    print("=== DONE ===")


if __name__ == "__main__":
    main()
