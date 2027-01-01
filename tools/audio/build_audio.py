"""Order 66: Fall of the Temple (v2.2.0) — Authoritative Audio Pipeline Builder.

Reads `tools/audio/audio_manifest.json` so every WAV in `assets/audio/` is produced by its single
authoritative generator (staging outputs via `ORDER66_AUDIO_OUT` so overlapping legacy scripts never
clobber v2.2.0 assets), then masters and verifies with `normalize_audio_loudness.py`.

Usage:
  "C:\\Program Files\\Blender Foundation\\Blender 5.3\\5.3\\python\\bin\\python.exe" tools/audio/build_audio.py
  ... --v220-only              # rebuild only the 104 WAVs owned by generate_v220_audio_overhaul.py + master + check
  ... --check-only             # skip synthesis, run normalize_audio_loudness.py --check
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
AUDIO_DIR = Path(os.environ.get("ORDER66_AUDIO_OUT") or REPO_ROOT / "assets" / "audio")
MANIFEST_PATH = HERE / "audio_manifest.json"
V220_GEN = "tools/audio/generate_v220_audio_overhaul.py"


def run_generator(gen_rel: str, wanted_wavs: list[str]) -> None:
    gen_path = REPO_ROOT / gen_rel
    if gen_rel == V220_GEN:
        stems = [Path(w).stem for w in wanted_wavs]
        env = dict(os.environ, ORDER66_AUDIO_OUT=str(AUDIO_DIR))
        subprocess.run([sys.executable, str(gen_path), "--only", *stems], env=env, check=True)
        return
    with tempfile.TemporaryDirectory(prefix="o66_stage_") as tmp:
        env = dict(os.environ, ORDER66_AUDIO_OUT=tmp)
        subprocess.run([sys.executable, str(gen_path)], env=env, check=True)
        copied = 0
        for wav_name in wanted_wavs:
            src = Path(tmp) / wav_name
            if not src.is_file():
                raise FileNotFoundError(f"{gen_rel} did not emit expected WAV: {wav_name}")
            shutil.copy2(src, AUDIO_DIR / wav_name)
            copied += 1
        print(f"  staged {copied} manifest-owned WAV(s) from {gen_rel}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Manifest-driven audio build & mastering pipeline for Order 66 (v2.2.0).")
    ap.add_argument("--v220-only", action="store_true", help="Only regenerate assets owned by generate_v220_audio_overhaul.py.")
    ap.add_argument("--check-only", action="store_true", help="Skip synthesis and only run normalize_audio_loudness.py --check.")
    args = ap.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assets: dict[str, dict] = manifest["assets"]
    generators_meta: dict[str, dict] = manifest.get("generators", {})

    if not args.check_only:
        by_gen: dict[str, list[str]] = {}
        for wav_name, meta in sorted(assets.items()):
            gen = meta["generator"]
            if args.v220_only and gen != V220_GEN:
                continue
            by_gen.setdefault(gen, []).append(wav_name)

        for gen, wavs in sorted(by_gen.items()):
            if generators_meta.get(gen, {}).get("requires_blender_aud", False) and not args.v220_only:
                print(f"  skip {gen} ({len(wavs)} external-source WAVs; run with blender --background --python {gen} to re-import)")
                continue
            print(f"=== Running {gen} ({len(wavs)} WAVs) ===")
            run_generator(gen, wavs)

        print("=== Mastering with normalize_audio_loudness.py ===")
        subprocess.run([sys.executable, str(HERE / "normalize_audio_loudness.py")], check=True)

    print("=== Verifying with normalize_audio_loudness.py --check ===")
    subprocess.run([sys.executable, str(HERE / "normalize_audio_loudness.py"), "--check"], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
