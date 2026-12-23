"""Safely unpack the 20 Order 66 asset zip archives into _tmp_unpack/."""

import argparse
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(r"C:\Users\roese\Documents\Modding\order66")
UNPACK = ROOT / "_tmp_unpack"
UNRAR = r"C:\Program Files\WinRAR\UnRAR.exe"

ACTIVE_ZIPS = [
    "clone-trooper-phase2-501st.zip",
    "clone-trooper-appo-phase2.zip",
    "clone-trooper-dogma-phase2.zip",
    "clone-trooper-hardcase-phase2.zip",
    "clone-trooper-kix-phase2.zip",
    "clone-trooper-tup-phase2.zip",
    "dc-15s-blaster-rifle-with-markings.zip",
    "dc-17-side-arm.zip",
    "jedi-robes.zip",
    "hatch-obi-wan-kenobi.zip",
    "anakin-skywalker.zip",
    "mace-windu.zip",
    "jedi-knight-lightsaber.zip",
    "jedi-knight-lightsaber-hilt.zip",
    "luke-skywalkers-lightsaber-return-of-the-jedi.zip",
    "obi-wan-kenobis-lightsaber.zip",
    "jedi-council-baked.zip",
    "venator-class-star-destroyer.zip",
    "jedi-keychain.zip",
    "r2-d2-low-poly.zip",
]


def safe_extract_zip(zpath: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath, "r") as zf:
        seen = {}
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel = info.filename.replace("\\", "/").lstrip("/")
            if rel in seen:
                seen[rel] += 1
                p = Path(rel)
                rel = str(p.with_name(f"{p.stem}_dup{seen[rel]}{p.suffix}"))
            else:
                seen[rel] = 0
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, open(out, "wb") as dst:
                shutil.copyfileobj(src, dst)


def main() -> None:
    parser = argparse.ArgumentParser(description="Unpack Order 66 asset zip archives.")
    parser.add_argument(
        "--only",
        type=str,
        default="",
        help="Comma-separated list of zip filenames (or stems) to unpack exclusively.",
    )
    args = parser.parse_args()
    if args.only.strip():
        wanted = {item.strip() for item in args.only.split(",") if item.strip()}
        selected_zips = [z for z in ACTIVE_ZIPS if z in wanted or Path(z).stem in wanted]
    else:
        selected_zips = ACTIVE_ZIPS

    unpacked_dirs = []
    for zname in selected_zips:
        zpath = ROOT / zname
        if not zpath.exists():
            print(f"MISSING: {zname}")
            continue
        dest = UNPACK / zpath.stem
        if dest.exists():
            shutil.rmtree(dest)
        safe_extract_zip(zpath, dest)
        unpacked_dirs.append(dest)
        print(f"Unpacked: {zname}")
        for nz in sorted(dest.rglob("*.zip")):
            nd = nz.parent / nz.stem
            safe_extract_zip(nz, nd)
            print(f"  Nested zip: {nz.name}")
        for nr in sorted(dest.rglob("*.rar")):
            nd = nr.parent / nr.stem
            nd.mkdir(parents=True, exist_ok=True)
            res = subprocess.run([UNRAR, "x", "-o+", "-y", "-idq", str(nr), str(nd) + "\\"], check=False)
            print(f"  Nested rar: {nr.name} (exit={res.returncode})")

    print("=== 3D FILES ===")
    scan_roots = unpacked_dirs if args.only.strip() else [UNPACK]
    for sr in scan_roots:
        for ext in ("*.fbx", "*.glb", "*.gltf", "*.obj", "*.blend"):
            for f in sorted(sr.rglob(ext)):
                print(f"  {f.relative_to(UNPACK)} ({f.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
