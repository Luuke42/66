# Order 66 — Free Local MediaPipe YouTube-to-Order66Rig Motion Capture Pipeline

100% free, local, offline markerless motion capture pipeline for **Order 66: Fall of the Temple (v1.22.0)**.
Extracts 3D human body pose trajectories from any YouTube or local video using Google's Apache-2.0 **MediaPipe PoseLandmarker Heavy** model and retargets them cleanly onto `Order66Rig` (69 bones) in **Blender 5.3** for Godot `.glb` export and EEVEE preview GIFs.

---

## Local Environment (Outside Git Repo)

- **Python 3.13 Venv:** `C:\Users\roese\AppData\Local\Order66_MocapVenv\Scripts\python.exe`
  - Packages (100% free open-source PyPI): `mediapipe`, `opencv-python-headless`, `yt-dlp`, `numpy`, `scipy`, `Pillow`
- **Model (Apache-2.0):** `C:\Users\roese\AppData\Local\Order66_MocapVenv\models\pose_landmarker_heavy.task`
- **Blender 5.3:** `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`
- **FFmpeg:** `C:\Users\roese\Tools\ffmpeg\bin\ffmpeg.exe`

---

## Quick Usage (2-Step One-Liners, PowerShell)

### 1. Extract 3D Pose JSON from YouTube (or Local Video)

```powershell
# Jedi / Lightsaber duel clip (tracks right-hand actor cleanly with ROI anti-swap lock)
& "C:\Users\roese\AppData\Local\Order66_MocapVenv\Scripts\python.exe" `
  tools\mocap\extract_youtube_pose.py `
  --url "https://www.youtube.com/watch?v=lRJxzPXgYdU" `
  --start 23.0 --duration 4.4 --fps 30 --subject right `
  --out "$env:TEMP\order66_pose_jedi.json"

# Clone Trooper greenscreen clip
& "C:\Users\roese\AppData\Local\Order66_MocapVenv\Scripts\python.exe" `
  tools\mocap\extract_youtube_pose.py `
  --url "https://www.youtube.com/watch?v=p0cqXZVgs-o" `
  --start 62.3 --duration 4.0 --fps 30 --subject center `
  --out "$env:TEMP\order66_pose_clone.json"

# Or from a local MP4/MOV file:
& "C:\Users\roese\AppData\Local\Order66_MocapVenv\Scripts\python.exe" `
  tools\mocap\extract_youtube_pose.py `
  --video "C:\path\to\clip.mp4" --start 0.0 --duration 4.0 --fps 30 `
  --out "$env:TEMP\order66_pose.json"
```

Key flags for `extract_youtube_pose.py`:
- `--subject auto|left|right|center|largest` — locks onto one duelist in 2-person videos using velocity gating + ROI crop recovery.
- `--savgol-window <odd>` — Savitzky-Golay smoothing window (default `7`, polyorder `2`).
- `--debug-strip <png>` — optional 4-frame annotated source skeleton verification strip.
- `--keep-video` — saves the normalized CFR `.mp4` next to the output JSON (default auto-cleans temp video).

---

### 2. Retarget onto `Order66Rig` -> Export Godot GLB & EEVEE Preview GIF

```powershell
# Jedi lightsaber clip -> Godot GLB + EEVEE GIF + 4-frame audit contact sheet
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background `
  --python tools\mocap\retarget_to_order66_rig.py --python-exit-code 1 -- `
  --pose-json "$env:TEMP\order66_pose_jedi.json" `
  --clip-name jedi_mocap_saber_combo `
  --rig-type jedi --jedi-head anakin --saber-color blue `
  --out-glb "$env:TEMP\jedi_mocap_saber_combo.glb" `
  --out-gif "$env:TEMP\jedi_mocap_saber_combo.gif" `
  --out-contact-sheet "$env:TEMP\jedi_audit_sheet.png"

# 501st Clone Trooper clip -> Godot GLB + EEVEE GIF (with real DC-15S carbine)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background `
  --python tools\mocap\retarget_to_order66_rig.py --python-exit-code 1 -- `
  --pose-json "$env:TEMP\order66_pose_clone.json" `
  --clip-name trooper_mocap_tactical_march `
  --rig-type trooper --camera-yaw 72 `
  --out-glb "$env:TEMP\trooper_mocap_tactical_march.glb" `
  --out-gif "$env:TEMP\trooper_mocap_tactical_march.gif" `
  --out-contact-sheet "$env:TEMP\clone_audit_sheet.png"
```

Key flags for `retarget_to_order66_rig.py`:
- `--rig-type jedi|trooper` — loads `jedi_body_male.glb` + Guardian lightsaber OR `clone_501st.glb` + `dc15s_blaster.glb`.
- `--jedi-head anakin|obiwan|mace` — selects curated Jedi head mesh for preview renders.
- `--saber-color blue|green|purple|red` — selects plasma blade palette.
- `--yaw-offset auto|<deg>` — aligns median actor facing to Order66Rig canonical `-Y` forward.
- `--root-xy-scale <float>` — horizontal root locomotion scale (`0.0` for strictly in-place game clips; default `0.70`).
- `--two-hand-snap <0..1>` — smoothly locks `LeftHand` onto lower saber hilt when both hands grip the lightsaber (default `0.88`).
- `--camera-yaw <deg>`, `--gif-width`, `--gif-height`, `--gif-fps` — preview framing and GIF encoding controls.

---

## Retargeting Guarantees

- **Exact Coordinate Frame:** Proper SO(3) mapping (`det = +1`, zero mirroring) from MediaPipe world (`+X` right, `+Y` down, `+Z` away) to `Order66Rig` (`+X` left, `-Y` forward, `+Z` up).
- **Anatomical Limb Solvers:** Smooth pelvis-to-chest twist distribution across `Spine`/`Spine1`/`Spine2`, elbow & knee hinge pole solvers with strict anti-hyperextension guards, and automatic 1H/2H lightsaber hilt grip blending.
- **Exact Ground-Locking:** Lowest foot/toe sole locked to `Z = 0.000m` every frame (zero floor sinking or floating).
- **Godot-Ready Export:** Writes Blender 5.3 Slotted Actions + NLA tracks with hemisphere-continuous quaternions and strips runtime-driven `RobeFront*`/`RobeBack*` channels on GLB export.
