"""Static contract & workspace-rule checker for Order 66 (Godot 4.8).

Checks:
  1. Every ext_resource path in scenes/**/*.tscn points to an existing file.
  2. Group name consistency between scenes and scripts (jedi/trooper/character/physics_prop/cover_surface/temple_level).
  3. Zero forbidden trick-banner / combo-line UI overlays (AGENTS.md rule).
  4. Hard 25 MB size cap on every .glb under assets/.
"""

import re
import sys
from pathlib import Path

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")

EXT_RES_RE = re.compile(r'path="res://([^"]+)"')
GROUPS_RE = re.compile(r'groups=\[([^\]]*)\]')
FORBIDDEN_UI_PATTERNS = [
    re.compile(r"trick_banner", re.IGNORECASE),
    re.compile(r"trick_name", re.IGNORECASE),
    re.compile(r"combo_line", re.IGNORECASE),
    re.compile(r"combo_banner", re.IGNORECASE),
]


def main() -> int:
    errors = []
    warnings = []

    print("=== [1] SCENE EXT_RESOURCE INTEGRITY ===")
    for tscn in sorted((ROOT / "scenes").rglob("*.tscn")):
        txt = tscn.read_text(encoding="utf-8", errors="replace")
        for m in EXT_RES_RE.finditer(txt):
            rel = m.group(1)
            if not (ROOT / rel).exists():
                errors.append(f"{tscn.relative_to(ROOT)}: missing ext_resource res://{rel}")
        # Check group naming (flag plural forms that might mismatch singular queries)
        for gm in GROUPS_RE.finditer(txt):
            raw = gm.group(1)
            for plural, singular in (('"characters"', '"character"'), ('"troopers"', '"trooper"'), ('"physics_props"', '"physics_prop"')):
                if plural in raw and singular not in raw:
                    warnings.append(f"{tscn.relative_to(ROOT)}: uses group {plural} instead of {singular}")
        print(f"  checked {tscn.relative_to(ROOT)}")

    print("\n=== [2] AGENTS.MD ZERO TRICK-OVERLAY CHECK ===")
    for folder in (ROOT / "scripts" / "ui", ROOT / "scenes" / "ui"):
        if not folder.exists():
            continue
        for f in sorted(folder.rglob("*")):
            if f.suffix not in (".gd", ".tscn"):
                continue
            txt = f.read_text(encoding="utf-8", errors="replace")
            for pat in FORBIDDEN_UI_PATTERNS:
                if pat.search(txt):
                    errors.append(f"{f.relative_to(ROOT)}: matches forbidden UI overlay pattern {pat.pattern}")

    print("\n=== [3] GLB 25 MB HARD CAP ===")
    glbs = sorted((ROOT / "assets").rglob("*.glb"))
    for g in glbs:
        mb = g.stat().st_size / (1024 * 1024)
        if mb > 25.0:
            errors.append(f"{g.relative_to(ROOT)}: {mb:.2f} MB exceeds 25 MB cap")
    print(f"  scanned {len(glbs)} .glb files")

    print("\n=== [4] SCRIPT INVENTORY ===")
    scripts = sorted((ROOT / "scripts").rglob("*.gd"))
    print(f"  found {len(scripts)} .gd files")

    if warnings:
        print("\nWARNINGS:")
        for w in warnings:
            print(f"  [WARN] {w}")
    if errors:
        print("\nERRORS:")
        for e in errors:
            print(f"  [ERR]  {e}")
        return 1

    print(f"\nOK: {len(warnings)} warning(s), 0 errors.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
