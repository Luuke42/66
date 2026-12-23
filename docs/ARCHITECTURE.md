# Order 66: Fall of the Temple -- Architecture Specification

Version: `1.4.0`

## 1. Engine & Physics Configuration

- **Engine:** Godot 4.8 (Forward+ Vulkan on PC/PCVR; Mobile Vulkan + ETC2/ASTC on Meta Quest 3 Standalone; OpenXR + `godot_openxr_vendors` v5.x)
- **Quest 3 Mobile Budget:** 18 active 501st Clone Troopers (28 on PC/PCVR), max 3 dynamic fire OmniLights (6 on PC), 40 ambient ash particles (110 on PC), SSAO/SSIL/SSR/volumetric fog disabled on mobile, dynamic foveation level 2, **72 Hz Quest 3 default** (90 Hz PCVR), `physics_interpolation=true`, mobile shadow/MSAA overrides.
- **Physics:** Jolt Physics (`60 Hz` tick rate on PC, synced to XR refresh rate in VR, `9.81 m/s^2` gravity)
- **Target Hardware Budget:** NVIDIA GeForce GTX 1650 (4 GB VRAM) @ 1600x900
- **Asset Format:** Binary glTF 2.0 (`.glb`) exported from Blender 5.3.1 with packed PBR textures

## 2. Canonical 69-Bone Skeleton (`Order66Rig`)

- Template: `tools/blender/canonical_rig.blend`
- Spec: `assets/characters/rig_spec.json`
- Composition: **65 Mixamo humanoid bones** (including full 5-finger hands, stripped of `mixamorig:` prefix so bone names match the 501st Clone Trooper armature 1-to-1) + **4 secondary robe cloth bones** (`RobeFrontL`, `RobeFrontR`, `RobeBackL`, `RobeBackR` parented to `Hips`).
- Coordinate convention:
  - Blender source space: `+Z` up, `-Y` forward, `+X` character left, feet at `Z = 0.0`, height `1.82 m`.
  - After glTF Y-up export: `+Y` up, `+Z` forward.
  - Inside Godot character scenes (`jedi.tscn`, `trooper.tscn`), `VisualRoot` is rotated `180 deg` around Y so the exported mesh faces Godot's `-Z` forward axis.

## 3. Collision Layer & Group Matrix

| Layer Bit | Integer Value | Purpose |
|---|---|---|
| Layer 1 | `1` | Static Temple architecture (`-col` GLB trimesh/ramp colliders) |
| Layer 2 | `2` | Characters (`JediController`, `TrooperController` `CharacterBody3D`) |
| Layer 3 | `4` | Interactive `PhysicsProp` (`RigidBody3D`, Force-throwable & cover/climb/vault targets) |
| Layer 4 | `8` | Projectiles (`BlasterBolt` `Area3D` with swept segment raycast) |
| Layer 10 | `512` | Acoustic reverb `Area3D` zones (`AudioManager.REVERB_AREA_LAYER`) |

Canonical groups: `"jedi"`, `"trooper"`, `"character"`, `"physics_prop"`, `"cover_surface"`, `"temple_level"`.

## 4. Module Ownership & Data Flow

```text
Autoloads:
  GameConfig     -> weighted Jedi randomization (45/45/5/4/1), customization profile, settings
  InputSetup     -> programmatic DualShock 4 + Xbox + KB/M InputMap
  AudioManager   -> pooled 3D & 2D procedural SFX playback (24 WAV assets + Beethoven Symphony No. 7 II. Allegretto MP3, Public Domain / CC0)
  NetworkManager -> ENetMultiplayerPeer (Solo, Host, Join)
  UpdateManager  -> public GitHub Releases self-updater (SHA-256, Zip-Slip guard, atomic PowerShell swap)
  MatchManager   -> 4v28 authoritative counts, respawn-as-Trooper, victory conditions
  VfxManager     -> sparks, Force distortion rings, fire/ember emitters

Gameplay & Combat:
  CharacterBase  -> shared rig/animation merger, health, hit-stop, Force grab/hold states
  CameraRig      -> 3rd-person SpringArm, Division L2 zoom, seamless FPV toggle, R3 recenter
  JediAppearance -> modular body(4: male, female, armored, sentinel)/head(4: Obi-Wan, Anakin, Mace Windu, Armored Jedi Helmet)/hood(2)/robe tint/hilt(4)/blade(5)
  Lightsaber     -> HDR white-core shader, dynamic PointLight3D, swept capsule hit check
  ForceSystem    -> L2 Grab (dual-stick 3D steering), R2 charged Push, R1 Pull -> Force Hold
  JediController -> GoT light(3-hit)/heavy(1-hit)/dodge, timed L1 Perfect Deflect vs held Block
  CoverSystem    -> Division-style multi-height raycast cover snap, shimmy, corner/top peek
  ClimbVaultSys  -> X vault (0.4..1.32m) and 2m mantle climb (1.32..2.35m)
  TrooperCtrl    -> DC-15S bolts, DC-17 holster, FPV, Circle tap Roll / hold Crouch, Flashlight

AI & Level:
  TrooperAI      -> NavigationAgent3D, cover seeking, dark-zone flashlight, Jedi stealth cone
  JediAI         -> dark flanking, timed deflect chance, Force Push clusters, Pull -> Stab
  TempleLevel    -> 5 connected Temple GLBs + Venator skybox + layout JSON + Holomap + 4v28 spawns
```

## 5. Networking Model

- `ENetMultiplayerPeer` UDP port `7777` (configurable).
- Solo mode runs offline local authority with 31 AI bots.
- Host mode acts as authoritative server for match rules, respawns, and win checks while backfilling empty slots with AI bots.
- Join mode connects as client to host IP/port.

## 6. Asset Optimization & VRAM Budget

- Per-file hard cap: **<= 25 MB** (tighter per-category caps enforced by `tools/verify/audit_assets.py`).
- Standard 501st base rig/mesh is shared across `standard_501st`, `appo`, `dogma`, `hardcase`, and `tup` via lightweight texture overrides; `kix` uses its dedicated rigged `clone_kix.glb` mesh for medic decals.
- Textures downscaled to 512–1024px (2048px max where needed) with VRAM compression (`compress/mode=2`).
- Dynamic shadow budget: single shadow-casting moonlight `DirectionalLight3D`; fire, saber, blaster, and flashlight lights run shadow-free to preserve smooth frame times on GTX 1650 (4 GB VRAM).
- Zero trick banners, combo lines, or trick-name overlays in any UI scene.
