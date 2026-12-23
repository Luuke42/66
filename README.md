# Order 66: Fall of the Temple

Asymmetric singleplayer/multiplayer action game built in **Godot 4.8** (Jolt Physics, Forward+) with **Blender 5.3** assets.

**Current Version:** `1.4.0`

## Highlights in `v1.4.0`

- **Weighted *Jedi: Fallen Order* & *The Division 2* Combat Feel:** Rebalanced Jedi locomotion, pivot reversal braking, acceleration/deceleration ramps, steeper fall gravity, knee-absorb landing recovery with camera dip & footsteps, heavier dodge envelope, soft-lock lunge clamp (`1.05 m`), animation-clock hit windows, `combo_open >= active_end`, and melee rifle-butt parry/block. Rebalanced 501st Clone Trooper armored weight, slower turn/sprint acceleration, weighted combat roll (`0.56 s`, midpoint dip/shake, `0.26 s` recovery), decaying recoil, heavy landing recovery, and procedural left-arm `Foregrip` IK.
- **Full AAA Audit Remediation (Code, Audio, VFX, VR, UI, AI & Performance):**
  - Enabled `physics_interpolation=true`, mobile shadow/MSAA overrides, cached quality presets (`Ultra` / `Balanced` / `Performance`), throttled character shadow culling, removed the 2 × 240 m Venator omni leak, and wired acoustic `Area3D` reverb layer `512` + `AudioManager` limiter/pure-wet reverb/noise events/music crossfading.
  - Upgraded `Lightsaber` (flat hit-stop, VR haptics, Catmull-Rom smooth trail, wall-scrape sparks, saber-vs-saber clash), `BlasterBolt` (swept VR blade check + smart deflect retargeting), `ForceSystem` (grab regen pause, looping audio cleanup), `VfxManager` (pooled 16 spark emitters), and `XRManager` (72 Hz Quest 3 default).
  - Fixed AI bugs (swapped `ai_move` args, double Force-Jump scaling, `SEEK_COVER` cancellation), added per-target shooter tokens, fanned approach slots, callout-only patrol, cover reservation & occlusion checks, navmesh-clamped strafing, and noise reactions.
  - Added full **Settings Modal** in Main & Pause Menus (Difficulty, Quality Preset, Volumes, Sensitivities, Invert Y, FOV, Window Mode, VSync, UI Scale), Customizer Undo/Reset/3 Saved Loadouts/Cancel/Orbit Zoom/L1-R1 tabs, atomic JSON saves, and `kill_target` victory rule (`50` Trooper eliminations).
  - Replaced primitive pedestal/holomap/debris fallbacks with sculpted GLB assets and fixed Jedi robe chest/armpit clipping via `Outer tunic covered` split.

## Highlights in `v1.3.0`

- **OpenXR VR Mode (PCVR + Meta Quest 3 Standalone APK):** Full OpenXR integration via `XRManager`, `openxr_action_map.tres`, sculpted articulated 501st Clone & Jedi leather VR gauntlets (`VRHandVisual`) with a diegetic left inner-wrist micro-HUD (vital meters only — zero trick/combo overlays), and spatial floating VR menus (`VRSpatialUI`) with laser pointers. Launch directly with `LAUNCH VR` in the Main Menu or via the `Order 66 - VR Mode (v1.3.0)` desktop shortcut (`--xr-mode on`), or sideload `Order66_Quest3_v1.3.0.apk` onto a Meta Quest 3 128 GB (`tools/release/install_quest3.ps1`).
- ***Vader Immortal VR* Lightsaber Combat:** Right `A` button toggles ignition, optional two-handed pommel grip, controller-velocity slashing (light `34` / heavy `120` dmg, `0` Force cost), and real 3D physical swept-blade deflection (wrist-flick Perfect Deflect `0` Force vs steady block `10` Force drain & Guard Break).
- ***Synapse* VR Telekinesis & Clone Wall-Grab Crouch:** Jedi off-hand gaze+hand lock with 3D cyan halo, `3.2×` amplified 3D drag/slam/hoist, `120 ms` wrist-flick throw, Force Surge launch, palm Force Push, and Force Pull. 501st Clone Troopers grab walls/crates/pillars with Left Grip to anchor & auto-crouch (`1.15 m`, `-0.48 m` eye drop) with lean/peek and pull-down mantle/vault, plus two-hand DC-15S forend stabilization.
- **Obi-Wan Robe Fit, Coaxial Hilt Grip & Clone Locomotion Fixes:** Removed transparent alpha queue sorting on `jedi_robe_cloth.gdshader`, matched `Outer rove` shoulder/arm weighting to `Outer tunic` with 6-pass topological Laplacian smoothing, locked Jedi hands coaxially around lightsaber hilts (`0.00 mm` error), eliminated `trooper_force_thrown` loop lock on stair drops, and stopped Clone AI from climbing stairs/pillars.

## Highlights in `v1.2.3`

- **Obi-Wan / Jedi No-Robe Geometry, Skinning & Idle Posture Overhaul:** Trimmed hidden `Inner tunic` sleeves/waist and added layered outside-in BVH clearance passes across `Outer tunic`, `Tabard`, `Trousers`, and `Outer rove`, lowered/warm-tinted `Jedi_Neck_Liner` so real sculpted necks sit naturally above the V-neck collar, strengthened lower tunic/tabard `UpLeg` weighting, and rebuilt `jedi_idle_ready` + `jedi_ready_pose()` as a dignified upright Jedi Master stance with relaxed downward elbows and saber clear of the face.
- **In-App Windows Self-Updater (GitHub Releases):** Added `UpdateManager` (`res://scripts/autoload/update_manager.gd`) and an *Episode III*-styled **UPDATES** menu item & modal in the Main Menu that checks public GitHub Releases (`Luuke42/66`) on launch, streams the Windows `.zip` with progress & speed readout, verifies SHA-256 checksums + Zip-Slip safety on a background thread, and applies updates atomically with backup/rollback, shortcut & icon refresh, and automatic relaunch.
- **Release Publisher Script:** Added `tools/release/publish_release.ps1` to export, stamp, package outside the repository, publish `Order66_Win64_vX.Y.Z.zip` + `release_manifest.json` to GitHub Releases, and optionally install locally.

## Highlights in `v1.2.2`

- **Jedi "No Outer Robe (Tunic Only)" Customization & AI Toggle:** Players can now remove the outer Jedi cloak and hood in the Customizer (`OUTER ROBE` -> `No Robe (Tunic Only)`) across Male, Female, Armored, and Sentinel bodies while keeping full tunic/tabard/belt/glove fidelity and tunic-hem Verlet cloth physics. Added a persisted **AI Jedi Wear No Outer Robes** toggle (`npc_jedi_no_robes`) so all AI Jedi fight in tunics without outer cloaks when enabled.

## Highlights in `v1.2.1`

- **33 Real 60 FPS Mixamo Mocap Animations (14 Jedi + 19 501st Trooper):** Upgraded combat, deflection, cover, locomotion, vaulting, jumping, and fall/death animations from real 60 FPS Mixamo FBX mocap retargeted onto `Order66Rig` (including T-pose/A-pose rest alignment, smooth rifle/lightsaber two-hand grip blending, mirrored block support, and collinear IK pole stabilization).
- **New 501st Phase II Helmet & Flames App Icon:** Custom multi-resolution Windows `.ico` and `512×512` RGBA icon embedded into `Order66_Win64.exe` and desktop/Start Menu shortcuts.

## Highlights in `v1.2.0`

- **56 Upgraded 60 FPS Animations:** Full kinematic overhaul across all 27 Jedi & 29 501st Clone Trooper clips (with 1.0x real-time showcase GIFs and cleaned 69-bone `Order66Rig` clone armor/undersuit skins).
- ***Force Unleashed* Force Grip & Jedi Force Energy Economy:** 3D spinning telekinesis with orbiting debris shards, panic-firing grabbed troopers with recoil torque, 100% lethal wall slams & fall damage, zero-cost saber swings, held-block Force drain with Guard Break, timed zero-cost Perfect Deflects, and immediate kill refills with HUD bar pulse.
- **Jedi Robe Cloth & Jolt Ragdolls:** Verlet cloth physics + hem-flutter shader on Jedi robes and 11-limb Jolt Physics ragdolls with wall slams and living recovery.
- **Photorealism, Multi-Room Cathedral Echo & Live Speeder Traffic:** AgX Forward+ overhaul, SSAO/SSIL/SSR, volumetric fog, 6-bus `AudioServer` reverb/delay cathedral acoustics with speed-of-sound echoes, and Coruscant traffic lanes.
- **Minimalist *Episode III* Main Menu & Soundtrack:** `Cinzel` display typography (SIL OFL 1.1), right-edge scrolling Asset Credits & Licenses, and Beethoven's *Symphony No. 7: II. Allegretto*.

## Concept

- **4 Jedi** (4 robe/armor bodies: Male Robes, Female Robes, Armored Jedi Knight, Jedi Sentinel Coat; 4 heads/helmets: Obi-Wan Kenobi, Anakin Skywalker, Mace Windu, Armored Jedi Helmet) vs **28 501st Phase II Clone Troopers** (6 selectable armor skins: Standard 501st, Commander Appo, Dogma, Hardcase, Medic Kix, and Tup) in the Coruscant Jedi Temple at night during Order 66.
- Jedi play like a blend of *Ghost of Tsushima* lightsaber precision combat and *Star Wars: The Force Unleashed* telekinesis.
- Clone Troopers play like *Tom Clancy's The Division* tactical cover shooting with *Battlefront*-style dodge rolls, vaulting, climbing, and first/third-person toggling.
- **Respawn & Win Rules:**
  - A fallen Jedi respawns as a 501st Clone Trooper.
  - A fallen Clone Trooper respawns as a 501st Clone Trooper.
  - Match ends when **all Jedi are eliminated** (Trooper Victory) or **50 Clone Troopers are eliminated** (Jedi Victory).

## Tech Stack

- Engine: Godot 4.8 (Forward+, Jolt Physics)
- 3D Pipeline: Blender 5.3.1 -> glTF 2.0 (`.glb`) with embedded PBR textures
- Networking: Godot `ENetMultiplayerPeer` (Solo w/ 31 bots, Host, Join)
- Language: GDScript (100% English UI, code, and documentation)

## Controls (DualShock 4 / Keyboard & Mouse)

See [docs/DESIGN.md](docs/DESIGN.md) for the complete control scheme, gameplay mechanics, and architecture, and [docs/REFERENCES.md](docs/REFERENCES.md) for the visual reference catalog.

## Building & Running

Open `project.godot` in Godot 4.8 and run the main scene (`res://scenes/ui/main_menu.tscn`).

## Asset Credits & Licenses

| Category | Asset | Author / Source | License |
|---|---|---|---|
| **501st Clone Troopers** | Clone Trooper Phase II (501st, Appo, Dogma, Hardcase, Kix, Tup) | Marr Velz (`@marr_velz`) — Sketchfab | CC BY 4.0 |
| **Jedi Characters** | Jedi Robes (Male / Female Base) | A9908244 (`@A9908244`) — Sketchfab | CC BY 4.0 |
| **Jedi Characters** | Armored Jedi Knight & Helmet | photon (`@Professor_E12`) — Sketchfab | CC BY 4.0 |
| **Jedi Characters** | Jedi Sentinel Coat | dj256 (`@dj256`) — Sketchfab | CC BY 4.0 |
| **Jedi Heads** | Obi-Wan Kenobi | nitwit.friends (`@nitwit.friends`) — Sketchfab | CC BY 4.0 |
| **Jedi Heads** | Anakin Skywalker | rendysix (`@rendysix`) — Sketchfab | CC BY 4.0 |
| **Jedi Heads** | Mace Windu | Mind Mulch for The Masses — Sketchfab | CC BY 4.0 |
| **Weapons** | DC-15S Blaster Rifle & DC-17 Side Arm | Bucks (`@Its_Bucks`) — Sketchfab | CC BY 4.0 |
| **Lightsabers** | Obi-Wan Kenobi's Lightsaber | KimMurzin (`@KimMurzin`) — Sketchfab | CC BY 4.0 |
| **Lightsabers** | Luke Skywalker's Lightsaber (ROTJ) | LukeMarsh201 (`@LukeMarsh201`) — Sketchfab | CC BY 4.0 |
| **Lightsabers** | Jedi Knight Lightsaber Hilt | JeanStroh (`@JeanStroh`) — Sketchfab | CC BY 4.0 |
| **Lightsabers** | Jedi Knight Lightsaber | DMC_RELAX (`@WhamGallion`) — Sketchfab | CC BY 4.0 |
| **Temple & Skybox** | Jedi Council (baked) | Elin (`@ElinHohler`) — Sketchfab | CC BY 4.0 |
| **Temple & Skybox** | Venator-Class Star Destroyer | A308 Digital (`@A308`) — Sketchfab | CC BY 4.0 |
| **Temple Props** | R2-D2 low-poly | IgorLethe (`@IgorLethe`) — Sketchfab | CC BY 4.0 |
| **Temple Props** | Jedi Crest Keychain | Davetheconqueror — Sketchfab | CC BY 4.0 |
| **Temple Architecture** | Halls, Archives, Map Room & Terrace | Order 66 Project (Blender 5.3) | Original |
| **Animations** | Combat & Locomotion Mocap (33 clips) | Adobe Mixamo | Mixamo License |
| **Animations** | 56 Combat & Tactical Animations (60 FPS) | Order 66 Project | Original |
| **Audio** | *Symphony No. 7 in A major, Op. 92: II. Allegretto* | Ludwig van Beethoven (via `order42`) | Public Domain / CC0 |
| **Audio** | Procedural Combat & Temple SFX | Order 66 Project | Original |
| **Typography** | Cinzel Display Font | Natanael Gama | SIL OFL 1.1 |
| **VR Extensions** | Godot OpenXR Vendors Plugin | GodotVR Contributors | MIT License |
| **Engine & Physics** | Godot Engine 4.8 & Jolt Physics | Godot Contributors / J. Rouwe | MIT License |
