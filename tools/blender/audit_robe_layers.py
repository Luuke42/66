"""Order 66: Fall of the Temple — CI Robe Layer Clipping Audit (Delegate A).

Validates that BOTH assets/characters/jedi_body_male.glb and assets/characters/jedi_body_female.glb
achieve 0.0 mm visible poke-through (> 1.0 mm fails CI) across EVERY Jedi animation clip in
assets/animations/jedi_anim_lib.glb (10 evenly spaced frames per clip).

Also reports informational raw weight-parity clipping on `Outer tunic covered` (the safety-net
mesh hidden when `wear_robe = true`) so regressions in underlying skin-weight parity are visible.

Usage:
  blender --background --python-exit-code 1 --python tools/blender/audit_robe_layers.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
ANIM_LIB_GLB = ROOT / "assets" / "animations" / "jedi_anim_lib.glb"
BODIES = [
    ROOT / "assets" / "characters" / "jedi_body_male.glb",
    ROOT / "assets" / "characters" / "jedi_body_female.glb",
]

POKE_THRESHOLD_M = 0.001  # 1.0 mm strict CI threshold
REST_COVER_MAX_DIST = 0.10
FRAMES_PER_CLIP = 10


def reset_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def bind_action_slot(arm: bpy.types.Object, action: bpy.types.Action) -> None:
    """Bind an Action AND its Blender 4.4+/5.3 OBJECT ActionSlot cleanly onto arm."""
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = action
    if hasattr(action, "slots") and len(action.slots) > 0:
        slot = next((s for s in action.slots if s.target_id_type == "OBJECT"), action.slots[0])
        arm.animation_data.action_slot = slot


def reset_pose(arm: bpy.types.Object) -> None:
    arm.animation_data_clear()
    for pb in arm.pose.bones:
        pb.matrix_basis.identity()
    bpy.context.view_layer.update()


def find_rest_covered_vertices(
    tunic_obj: bpy.types.Object,
    bvh_rove_rest: BVHTree,
    arm: bpy.types.Object,
) -> list[int]:
    """Return vertex indices of tunic_obj covered at rest by Outer rove (excluding front opening)."""
    covered: list[int] = []
    mat_t = tunic_obj.matrix_world
    rot_t = mat_t.to_3x3()

    arm_segs = {}
    for side in ("Left", "Right"):
        b_arm = arm.data.bones.get(f"{side}Arm")
        b_fa = arm.data.bones.get(f"{side}ForeArm")
        b_h = arm.data.bones.get(f"{side}Hand")
        if b_arm and b_fa and b_h:
            arm_segs[side] = (
                arm.matrix_world @ b_arm.head_local,
                arm.matrix_world @ b_fa.head_local,
                arm.matrix_world @ b_h.head_local,
            )

    for v in tunic_obj.data.vertices:
        p = mat_t @ v.co
        # Front lapel opening stays visibly exposed between the parted cloak lapels
        if abs(p.x) < 0.10 and p.y < -0.02:
            continue
        n = (rot_t @ v.normal).normalized() if v.normal.length > 1e-4 else Vector((p.x, p.y - 0.02, 0.0)).normalized()
        hit_loc, _, _, _ = bvh_rove_rest.ray_cast(p + n * 0.002, n, REST_COVER_MAX_DIST)
        if hit_loc is not None:
            covered.append(v.index)
    return covered


def eval_pokes_against_rove(
    tunic_obj: bpy.types.Object,
    check_indices: list[int],
    bvh_rove: BVHTree,
    rove_face_norms: list[Vector],
    depsgraph: bpy.types.Depsgraph,
) -> tuple[int, float]:
    """Count vertices in check_indices that poke > 1.0 mm outside the evaluated Outer rove."""
    if not check_indices:
        return 0, 0.0

    ev_tunic = tunic_obj.evaluated_get(depsgraph)
    tm = ev_tunic.to_mesh()
    mat_t = ev_tunic.matrix_world
    rot_t = mat_t.to_3x3()

    pokes = 0
    max_poke_m = 0.0

    for vi in check_indices:
        v = tm.vertices[vi]
        tp = mat_t @ v.co
        tn = (rot_t @ v.normal).normalized() if v.normal.length > 1e-4 else Vector((0.0, -1.0, 0.0))

        # 1. If an outward ray from the tunic vertex hits Outer rove, the tunic is STILL inside the cloak.
        out_hit, _, _, _ = bvh_rove.ray_cast(tp + tn * 0.0005, tn, 0.12)
        if out_hit is not None:
            continue

        # 2. Outward ray missed Outer rove: check if an inward ray hits Outer rove right behind tp
        #    (proving tp poked straight out through the cloak shell by `in_dist`!).
        in_hit, in_norm, in_idx, in_dist = bvh_rove.ray_cast(tp + tn * 0.0005, -tn, 0.12)
        poke_m = 0.0
        if in_hit is not None and in_dist > POKE_THRESHOLD_M:
            # Confirm we hit the outer side of the cloak surface rather than an opposite distant wall
            rn = rove_face_norms[in_idx]
            if rn.dot(tn) > 0.15:
                poke_m = in_dist
        else:
            # 3. Grazing-angle fallback: check nearest Outer rove face within 0.08m
            loc, _, f_idx, dist = bvh_rove.find_nearest(tp, 0.08)
            if loc is not None and dist > POKE_THRESHOLD_M:
                rn = rove_face_norms[f_idx]
                if rn.dot(tn) > 0.35:
                    signed = (tp - loc).dot(rn)
                    if signed > POKE_THRESHOLD_M:
                        poke_m = signed

        if poke_m > POKE_THRESHOLD_M:
            pokes += 1
            if poke_m > max_poke_m:
                max_poke_m = poke_m

    ev_tunic.to_mesh_clear()
    return pokes, max_poke_m


def audit_body(body_glb: Path) -> dict:
    """Audit one Jedi body GLB across all clips in jedi_anim_lib.glb."""
    print("\n" + "=" * 76)
    print(f"[AUDIT] Loading {body_glb.name} + {ANIM_LIB_GLB.name} ...")
    print("=" * 76)
    reset_scene()

    if not body_glb.exists():
        raise FileNotFoundError(f"Missing body GLB: {body_glb}")
    if not ANIM_LIB_GLB.exists():
        raise FileNotFoundError(f"Missing animation library GLB: {ANIM_LIB_GLB}")

    bpy.ops.import_scene.gltf(filepath=str(body_glb))
    bpy.context.view_layer.update()

    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise RuntimeError(f"No armature found in {body_glb.name}")
    arm = arms[0]

    rove = bpy.data.objects.get("Outer rove")
    tunic_vis = bpy.data.objects.get("Outer tunic")
    tunic_cov = bpy.data.objects.get("Outer tunic covered")

    if rove is None:
        raise RuntimeError(f"'Outer rove' mesh missing in {body_glb.name}")
    if tunic_vis is None:
        raise RuntimeError(f"'Outer tunic' mesh missing in {body_glb.name}")
    if tunic_cov is None:
        raise RuntimeError(f"'Outer tunic covered' safety-net mesh missing in {body_glb.name}")

    # Verify hem-weight vertex color attribute is baked on Outer rove & Outer tunic
    for chk_obj in (rove, tunic_vis, tunic_cov):
        if len(chk_obj.data.color_attributes) == 0:
            raise RuntimeError(f"Missing baked hem-weight COLOR attribute on '{chk_obj.name}' in {body_glb.name}")

    # Import all Jedi actions from jedi_anim_lib.glb without keeping the extra dummy armature
    before_objs = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(ANIM_LIB_GLB))
    actions = sorted(list(bpy.data.actions), key=lambda a: a.name)
    for o in list(bpy.data.objects):
        if o not in before_objs:
            bpy.data.objects.remove(o, do_unlink=True)
    reset_pose(arm)

    if not actions:
        raise RuntimeError(f"No animation actions found in {ANIM_LIB_GLB.name}")

    # Rest-pose covered vertex discovery
    depsgraph = bpy.context.evaluated_depsgraph_get()
    bvh_rove_rest = BVHTree.FromObject(rove, depsgraph)

    vis_covered_indices = find_rest_covered_vertices(tunic_vis, bvh_rove_rest, arm)
    cov_all_indices = find_rest_covered_vertices(tunic_cov, bvh_rove_rest, arm)
    print(
        f"[REST] {body_glb.name}: Outer rove={len(rove.data.vertices)}v | "
        f"Outer tunic(vis)={len(tunic_vis.data.vertices)}v (rest-covered={len(vis_covered_indices)}) | "
        f"Outer tunic covered={len(tunic_cov.data.vertices)}v (rest-covered={len(cov_all_indices)}) | "
        f"clips={len(actions)}"
    )

    vis_total_pokes = 0
    vis_worst_mm = 0.0
    vis_worst_clip = ""
    vis_clips_with_pokes = 0

    raw_total_pokes = 0
    raw_peak_frame_pokes = 0
    raw_worst_mm = 0.0
    raw_worst_clip = ""
    per_clip_raw: dict[str, tuple[int, float]] = {}

    animated_bone_moved = False

    for act in actions:
        bind_action_slot(arm, act)
        f0, f1 = act.frame_range
        clip_vis_pokes = 0
        clip_vis_max_mm = 0.0
        clip_raw_peak = 0
        clip_raw_max_mm = 0.0

        for k in range(FRAMES_PER_CLIP):
            fr = f0 + (f1 - f0) * (k / float(FRAMES_PER_CLIP - 1)) if f1 > f0 else f0
            bpy.context.scene.frame_set(int(round(fr)))
            bpy.context.view_layer.update()

            if not animated_bone_moved:
                la = arm.pose.bones.get("LeftArm")
                if la is not None and la.matrix_basis != la.matrix_basis.Identity(4):
                    animated_bone_moved = True

            dg = bpy.context.evaluated_depsgraph_get()
            ev_rove = rove.evaluated_get(dg)
            rm = ev_rove.to_mesh()
            mat_r = ev_rove.matrix_world
            rot_r = mat_r.to_3x3()
            r_verts = [mat_r @ v.co for v in rm.vertices]
            r_polys = [p.vertices[:] for p in rm.polygons]
            r_norms = [(rot_r @ p.normal).normalized() for p in rm.polygons]
            bvh_r = BVHTree.FromPolygons(r_verts, r_polys)

            vp, vm = eval_pokes_against_rove(tunic_vis, vis_covered_indices, bvh_r, r_norms, dg)
            rp, rm_max = eval_pokes_against_rove(tunic_cov, cov_all_indices, bvh_r, r_norms, dg)

            ev_rove.to_mesh_clear()

            clip_vis_pokes += vp
            if vm * 1000.0 > clip_vis_max_mm:
                clip_vis_max_mm = vm * 1000.0

            raw_total_pokes += rp
            if rp > clip_raw_peak:
                clip_raw_peak = rp
            if rm_max * 1000.0 > clip_raw_max_mm:
                clip_raw_max_mm = rm_max * 1000.0

        per_clip_raw[act.name] = (clip_raw_peak, clip_raw_max_mm)
        if clip_vis_pokes > 0:
            vis_clips_with_pokes += 1
            print(
                f"  [FAIL] {act.name:28s}: VISIBLE pokes={clip_vis_pokes:4d} (max={clip_vis_max_mm:5.1f} mm) | "
                f"raw_covered peak={clip_raw_peak:3d}v (max={clip_raw_max_mm:5.1f} mm)"
            )
        else:
            print(
                f"  [PASS] {act.name:28s}: VISIBLE pokes=   0 (max=  0.0 mm) | "
                f"raw_covered peak={clip_raw_peak:3d}v (max={clip_raw_max_mm:5.1f} mm)"
            )

        vis_total_pokes += clip_vis_pokes
        if clip_vis_max_mm > vis_worst_mm:
            vis_worst_mm = clip_vis_max_mm
            vis_worst_clip = act.name

        if clip_raw_peak > raw_peak_frame_pokes:
            raw_peak_frame_pokes = clip_raw_peak
        if clip_raw_max_mm > raw_worst_mm:
            raw_worst_mm = clip_raw_max_mm
            raw_worst_clip = act.name

    if not animated_bone_moved:
        raise RuntimeError(
            f"Armature never animated across {len(actions)} clips — Blender 5.3 ActionSlot binding failed!"
        )

    summary = {
        "body": body_glb.name,
        "clips": len(actions),
        "vis_rest_covered": len(vis_covered_indices),
        "vis_total_pokes": vis_total_pokes,
        "vis_worst_mm": round(vis_worst_mm, 2),
        "vis_worst_clip": vis_worst_clip,
        "vis_clips_with_pokes": vis_clips_with_pokes,
        "raw_peak_verts": raw_peak_frame_pokes,
        "raw_worst_mm": round(raw_worst_mm, 2),
        "raw_worst_clip": raw_worst_clip,
        "raw_idle_ready": per_clip_raw.get("jedi_idle_ready", (0, 0.0)),
        "raw_deflect_mid": per_clip_raw.get("jedi_deflect_mid", (0, 0.0)),
    }
    print(
        f"[SUMMARY {body_glb.name}] VISIBLE pokes={vis_total_pokes} (worst={vis_worst_mm:.2f} mm) | "
        f"INFO raw weight-parity on covered mesh: peak={raw_peak_frame_pokes}v, worst={raw_worst_mm:.1f} mm ({raw_worst_clip}), "
        f"jedi_idle_ready={summary['raw_idle_ready'][0]}v/{summary['raw_idle_ready'][1]:.1f}mm, "
        f"jedi_deflect_mid={summary['raw_deflect_mid'][0]}v/{summary['raw_deflect_mid'][1]:.1f}mm"
    )
    return summary


def main() -> int:
    all_summaries = []
    any_fail = False
    for body_glb in BODIES:
        s = audit_body(body_glb)
        all_summaries.append(s)
        if s["vis_total_pokes"] > 0:
            any_fail = True

    print("\n" + "=" * 76)
    print("ROBE LAYER CI AUDIT SUMMARY")
    print("=" * 76)
    for s in all_summaries:
        status = "PASS" if s["vis_total_pokes"] == 0 else "FAIL"
        print(
            f"  [{status}] {s['body']:22s} | clips={s['clips']:2d} | "
            f"visible_pokes={s['vis_total_pokes']:4d} (max={s['vis_worst_mm']:.2f}mm) | "
            f"info_raw_covered: peak={s['raw_peak_verts']}v max={s['raw_worst_mm']:.1f}mm"
        )
    print("=" * 76)

    if any_fail:
        print("[CI FAIL] One or more visible covered tunic vertices poked > 1.0 mm outside Outer rove!")
        return 1
    print("[CI PASS] 0 visible covered tunic pokes (> 1.0 mm) across ALL clips on male & female Jedi bodies!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
