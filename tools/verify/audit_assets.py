"""Audit all exported Order 66 GLB files against GTX 1650 & GitHub size budgets.

Verifies presence, binary glTF 2.0 header magic, file sizes (<= 25 MB hard cap,
tighter per-category caps), and manifest JSON integrity.
"""

import json
import struct
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")

EXPECTED_GLBS = {
    # Characters (Delegate A)
    "assets/characters/clone_501st.glb": 15.0,
    "assets/characters/jedi_body_male.glb": 15.0,
    "assets/characters/jedi_body_female.glb": 15.0,
    "assets/characters/jedi_hood_up.glb": 2.5,
    "assets/characters/jedi_hood_down.glb": 2.5,
    "assets/characters/jedi_heads/head_human_male_a.glb": 4.0,
    "assets/characters/jedi_heads/head_human_male_b.glb": 4.0,
    "assets/characters/jedi_heads/head_human_male_c.glb": 4.0,
    "assets/characters/jedi_heads/head_human_female_a.glb": 4.0,
    "assets/characters/jedi_heads/head_human_female_b.glb": 4.0,
    "assets/characters/jedi_heads/head_alien_twilek.glb": 4.0,
    "assets/characters/jedi_heads/head_alien_zabrak.glb": 4.0,
    "assets/characters/jedi_heads/head_alien_togruta.glb": 4.0,
    "assets/characters/jedi_heads/head_alien_keldor.glb": 4.0,
    # Weapons & Hilts (Delegate B)
    "assets/weapons/dc15s_blaster.glb": 8.0,
    "assets/weapons/dc17_sidearm.glb": 8.0,
    "assets/weapons/hilt_guardian.glb": 8.0,
    "assets/weapons/hilt_sentinel.glb": 8.0,
    "assets/weapons/hilt_consular.glb": 8.0,
    "assets/weapons/hilt_master.glb": 8.0,
    # Props (Delegate B)
    "assets/environment/props/jedi_crest.glb": 4.0,
    "assets/environment/props/astromech_r2.glb": 6.0,
    "assets/environment/props/council_chair.glb": 6.0,
    "assets/environment/props/broken_pillar_drum.glb": 6.0,
    "assets/environment/props/archive_bust.glb": 6.0,
    "assets/environment/props/temple_bench.glb": 6.0,
    "assets/environment/props/republic_crate_low.glb": 6.0,
    "assets/environment/props/republic_crate_tall.glb": 6.0,
    "assets/environment/props/holo_table.glb": 6.0,
    "assets/environment/props/jedi_statue.glb": 8.0,
    "assets/environment/props/burning_debris.glb": 6.0,
    # Environment (Delegate C)
    "assets/environment/temple_grand_hall.glb": 18.0,
    "assets/environment/temple_archives.glb": 18.0,
    "assets/environment/temple_council_chamber.glb": 18.0,
    "assets/environment/temple_map_room.glb": 18.0,
    "assets/environment/temple_terrace_skyline.glb": 18.0,
    "assets/environment/venator_skybox.glb": 12.0,
    # Animations (Delegate D)
    "assets/animations/jedi_anim_lib.glb": 10.0,
    "assets/animations/trooper_anim_lib.glb": 10.0,
}

EXPECTED_JSONS = [
    "assets/characters/rig_spec.json",
    "assets/characters/heads_manifest.json",
    "assets/weapons/weapons_manifest.json",
    "assets/environment/temple_layout.json",
    "assets/animations/anim_metadata.json",
]

EXPECTED_RENDERS = [
    "_renders/char_clone_501st.png",
    "_renders/char_jedi_bodies.png",
    "_renders/char_jedi_heads_sheet.png",
    "_renders/wpn_weapons_hilts.png",
    "_renders/wpn_props_sheet.png",
    "_renders/env_grand_hall.png",
    "_renders/env_archives.png",
    "_renders/env_council.png",
    "_renders/env_terrace_skyline.png",
    "_renders/env_map_room.png",
    "_renders/anim_jedi_poses.png",
    "_renders/anim_trooper_poses.png",
]


def is_valid_glb(path: Path) -> tuple[bool, str]:
    size = path.stat().st_size
    if size < 12:
        return False, "too small"
    with open(path, "rb") as f:
        magic, version, length = struct.unpack("<4sII", f.read(12))
    if magic != b"glTF":
        return False, f"bad magic {magic!r}"
    if version != 2:
        return False, f"unsupported version {version}"
    if length != size:
        return False, f"length mismatch header={length} actual={size}"
    return True, "ok"


def main() -> int:
    missing = []
    oversized = []
    invalid = []
    total_mb = 0.0

    print("=== GLB AUDIT ===")
    for rel, max_mb in EXPECTED_GLBS.items():
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
            continue
        mb = p.stat().st_size / (1024 * 1024)
        total_mb += mb
        ok, msg = is_valid_glb(p)
        if not ok:
            invalid.append((rel, msg))
            print(f"  [BAD]  {rel} ({mb:.2f} MB): {msg}")
        elif mb > max_mb or mb > 25.0:
            oversized.append((rel, mb, max_mb))
            print(f"  [BIG]  {rel} ({mb:.2f} MB > {max_mb:.1f} MB)")
        else:
            print(f"  [OK]   {rel} ({mb:.2f} MB)")

    print(f"\nTotal GLB size: {total_mb:.2f} MB")

    print("\n=== JSON MANIFESTS ===")
    for rel in EXPECTED_JSONS:
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            print(f"  [OK]   {rel} ({len(data)} top-level keys)")
        except Exception as exc:
            invalid.append((rel, str(exc)))
            print(f"  [BAD]  {rel}: {exc}")

    print("\n=== BLENDER VERIFICATION RENDERS ===")
    for rel in EXPECTED_RENDERS:
        p = ROOT / rel
        if not p.exists():
            missing.append(rel)
            print(f"  [MISS] {rel}")
        else:
            kb = p.stat().st_size / 1024
            print(f"  [OK]   {rel} ({kb:.0f} KB)")

    print(f"\nSUMMARY: missing={len(missing)}, oversized={len(oversized)}, invalid={len(invalid)}")
    return 0 if not (missing or oversized or invalid) else 1


if __name__ == "__main__":
    sys.exit(main())
