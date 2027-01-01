"""Import and align Omega Squadrons (Luuke42/omegasquadrons) ARC-170 & VR Cockpits for Order 66.

Sources (verified non-commercial / CC BY 4.0 / FOTG community assets from sibling repo):
  - C:/Users/roese/Documents/godot-squadrons/assets/fotg/arc170.glb
      -> assets/environment/props/arc170_starfighter.glb
      Normalized in Blender 5.3: strips seated clone crew bodies so parked hangar ARC-170s
      are empty & boardable (retaining AstromechDome, cockpit tub, glowing holo dashboards,
      canopy glass, hull & wings), aligns nose along +Z (matching Order 66 Venator/Level 4/5
      hangar placement), scales wingspan cleanly to 13.6 m, and grounds min_y = 0.0 m.
  - C:/Users/roese/Documents/godot-squadrons/assets/fotg/cockpits/eta2_anakin.glb
      -> assets/environment/props/eta2_cockpit_vr.glb (preserves Rowen Halpern / Omega Squadrons
      PBR textures, R2 dome, and animated S-foil wing pivots WingTop/Bottom Left/Right)
  - C:/Users/roese/Documents/godot-squadrons/assets/fotg/cockpits/arc170.glb
      -> assets/environment/props/arc170_cockpit_vr.glb (Omega Squadrons AAA ARC-170 VR cockpit)

Run with Blender 5.3:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\blender.exe" --background --python tools/blender/import_omegasquadrons_ships.py
"""

import math
import shutil
from pathlib import Path
import bpy
from mathutils import Vector

OMEGA_ROOT = Path(r"C:\Users\roese\Documents\godot-squadrons")
ORDER66_PROPS = Path(r"C:\Users\roese\Documents\Modding\order66\assets\environment\props")

SRC_ARC170 = OMEGA_ROOT / "assets" / "fotg" / "arc170.glb"
SRC_ETA2_CK = OMEGA_ROOT / "assets" / "fotg" / "cockpits" / "eta2_anakin.glb"
SRC_ARC170_CK = OMEGA_ROOT / "assets" / "fotg" / "cockpits" / "arc170.glb"

DST_ARC170 = ORDER66_PROPS / "arc170_starfighter.glb"
DST_ETA2_CK = ORDER66_PROPS / "eta2_cockpit_vr.glb"
DST_ARC170_CK = ORDER66_PROPS / "arc170_cockpit_vr.glb"

CREW_PREFIXES = (
    "pilot_helm", "pilot_torso", "pilot_visor", "pilot_crest",
    "copilot_helm", "copilot_torso", "copilot_visor", "copilot_crest",
    "tail_gunner_helm", "tail_gunner_torso", "tail_gunner_visor", "tail_gunner_crest",
)


def world_bounds_of_meshes():
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or not obj.visible_get():
            continue
        mw = obj.matrix_world
        for corner in obj.bound_box:
            p = mw @ Vector(corner)
            mn.x = min(mn.x, p.x)
            mn.y = min(mn.y, p.y)
            mn.z = min(mn.z, p.z)
            mx.x = max(mx.x, p.x)
            mx.y = max(mx.y, p.y)
            mx.z = max(mx.z, p.z)
    return mn, mx


def analyze_nose_direction():
    """Returns whether narrow nose is toward +Y or -Y in Blender space (maps to -Z/+Z in glTF)."""
    mn, mx = world_bounds_of_meshes()
    span_y = mx.y - mn.y
    low_xs, high_xs = [], []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        mw = obj.matrix_world
        for v in obj.data.vertices:
            p = mw @ v.co
            if p.y < mn.y + span_y * 0.22:
                low_xs.append(p.x)
            elif p.y > mx.y - span_y * 0.22:
                high_xs.append(p.x)
    w_low_y = (max(low_xs) - min(low_xs)) if low_xs else 0.0
    w_high_y = (max(high_xs) - min(high_xs)) if high_xs else 0.0
    print(f"Blender Y-axis span=[{mn.y:.2f}, {mx.y:.2f}] width@-Y={w_low_y:.2f} width@+Y={w_high_y:.2f}")
    # In glTF export (+Y up): Blender -Y -> glTF +Z, Blender +Y -> glTF -Z.
    # Order 66 ARC-170 expects narrow NOSE at glTF +Z (which is Blender -Y!).
    return w_low_y, w_high_y


def normalize_arc170():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(SRC_ARC170))
    bpy.context.view_layer.update()

    # Remove seated clone crew bodies so parked hangar ARC-170 is ready for Padawan & Huyang to board!
    removed = []
    for obj in list(bpy.context.scene.objects):
        low = obj.name.lower()
        if any(low.startswith(pref) for pref in CREW_PREFIXES):
            removed.append(obj.name)
            bpy.data.objects.remove(obj, do_unlink=True)
    print(f"Removed {len(removed)} seated clone crew meshes: {removed}")
    bpy.context.view_layer.update()

    # Parent all top-level imported objects under a single normalization root
    top_objs = [o for o in bpy.context.scene.objects if o.parent is None]
    root = bpy.data.objects.new("ARC170_OmegaSquadrons_Root", None)
    bpy.context.scene.collection.objects.link(root)
    for o in top_objs:
        o.parent = root
    bpy.context.view_layer.update()

    w_low_y, w_high_y = analyze_nose_direction()
    # We want narrow nose at Blender -Y (= glTF +Z, matching Order 66 Venator & Level 4/5!)
    if w_high_y < w_low_y:
        print("Rotating ARC-170 180 deg around Z (Blender up) so nose faces glTF +Z...")
        root.rotation_euler = (0.0, 0.0, math.pi)
        bpy.context.view_layer.update()
        analyze_nose_direction()

    mn, mx = world_bounds_of_meshes()
    wingspan_x = mx.x - mn.x
    target_wingspan = 13.8  # Exact Order 66 hangar bay clearance (old model = 13.6 m)
    s = target_wingspan / max(wingspan_x, 0.01)
    root.scale = (s, s, s)
    bpy.context.view_layer.update()

    mn2, mx2 = world_bounds_of_meshes()
    # Center X & Y, and ground lowest point cleanly on Z = 0.0 (glTF Y = 0.0)
    cx = (mn2.x + mx2.x) * 0.5
    cy = (mn2.y + mx2.y) * 0.5
    root.location = (-cx, -cy, -mn2.z)
    bpy.context.view_layer.update()

    mn3, mx3 = world_bounds_of_meshes()
    print(f"Final Blender bounds: min=({mn3.x:.2f},{mn3.y:.2f},{mn3.z:.2f}) max=({mx3.x:.2f},{mx3.y:.2f},{mx3.z:.2f})")
    print(f"Final glTF dimensions: X={mx3.x-mn3.x:.2f}m (wingspan), Y={mx3.z-mn3.z:.2f}m (height, grounded at 0), Z={mx3.y-mn3.y:.2f}m (length)")

    bpy.ops.export_scene.gltf(
        filepath=str(DST_ARC170),
        export_format="GLB",
        export_apply=False,
        export_yup=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_texcoords=True,
        export_normals=True,
    )
    print(f"EXPORTED: {DST_ARC170} ({DST_ARC170.stat().st_size / 1e6:.2f} MB)")


def copy_cockpits():
    shutil.copy2(SRC_ETA2_CK, DST_ETA2_CK)
    print(f"COPIED: {SRC_ETA2_CK.name} -> {DST_ETA2_CK} ({DST_ETA2_CK.stat().st_size / 1e6:.2f} MB)")
    shutil.copy2(SRC_ARC170_CK, DST_ARC170_CK)
    print(f"COPIED: {SRC_ARC170_CK.name} -> {DST_ARC170_CK} ({DST_ARC170_CK.stat().st_size / 1e6:.2f} MB)")


if __name__ == "__main__":
    normalize_arc170()
    copy_cockpits()
    print("OMEGA_SQUADRONS_IMPORT_DONE")
