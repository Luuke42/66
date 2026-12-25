# Order 66: Fall of the Temple

Asymmetric singleplayer/multiplayer action game built in **Godot 4.8** (Jolt Physics, Forward+) with **Blender 5.3** assets.

**Current Version:** `1.12.5`

## Highlights in `v1.12.5`

- **Battlefront II (2017) Blaster Overheat & Active/Super Cooling (`trooper_controller.gd`, `hud.gd`, `AudioManager`):** Sustained blaster fire builds weapon heat independently per weapon (`DC-15S` and `DC-17`). Reaching 100% triggers a pressurized steam-vent overheat lockout and displays a sleek, zero-text curved Battlefront II cooling arc directly beneath the center crosshair. Press **`R`** (or **`Square` while overheated / `D-Pad Up`** on DualShock 4, **`Dominant B`** while overheated in VR) inside the **Blue Zone** for an instant cooling flush, or hold your nerve for the **Gold Zone** to trigger **4.5 s of zero-heat Super-Cooling Overcharge** (radiant gold reticle arc). Mistiming locks out the attempt with a red jam flash and stall penalty; manual heat venting is available anytime via `R` / `D-Pad Up`.
- **Clone Trooper DC-17 Blaster Pistol Weapon Switch (`trooper_controller.gd`, `input_setup.gd`, `vr_player_rig.gd`):** Press **`Q`** (or direct **`1` / `2`** keys on KB/Mouse, **`L1` / `D-Pad Right`** on DualShock 4, **`Off-Hand X`** in VR) to swap between the **DC-15S Carbine** and **DC-17 Sidearm Pistol** — complete with a post-animation `PistolStanceModifier` (`SkeletonModifier3D`) one-handed pistol stance, physical back-slung `DC-15S` / hip-holstered `DC-17` continuity, faster pistol cadence & aiming speed, dedicated `blaster_dc17.wav` & `weapon_swap.wav` SFX, and ENet multiplayer replication (`NET_FLAG_SIDEARM`).
- **Ultra-Minimal Text-Free & Box-Free In-Game HUD (`hud.gd`):** Stripped all in-game HUD text, numeric labels, card boxes, and the entire bottom-right Trooper status panel. Replaced bottom-left vitals with sleek floating borderless rounded bars (**Green** Health bar for both Jedi and Troopers + **Blue** Force bar and active-only Push Charge sliver for Jedi), and replaced the top-center match pill with text-free/box-free visual indicators (4 gold Jedi-alive pips + sleek 501st blue goal bar, hidden in Explore Mode).
- **Live Two-Handed DC-15S Grip Alignment (Customizer Preview & In-Game Troopers):** Added shared `TrooperController.compute_hand_palm_world()` and `TrooperController.compute_two_hand_rifle_transform()` locking the DC-15S pistol grip (`DC15S_GRIP_LOCAL`) directly inside the live right palm and aligning the under-barrel forend (`DC15S_FOREND_LOCAL`) cleanly into the live left palm cradle across every frame. Removed the broken `+0.14 m` static wrist offset in `JediCustomizer` and upgraded in-game non-aiming / low-ready `TrooperController._update_weapon_pose()` so both hands stay locked onto the carbine without floating or wrist clipping (automatically rejecting one-handed/ragdoll/vault clips outside `[0.16, 0.34] m` hand spacing).

## Highlights in `v1.12.4`

- **Film-Accurate Episode III 501st Phase II App Icon (`assets/icon.png`, `assets/icon.ico`):** Updated the Windows multi-resolution icon (`16..256 px`), Godot project icon, and Meta Quest 3 launcher icon (`512×512`) to a tight macro close-up of the weathered **Episode III 501st Legion Phase II Clone Trooper** helmet (raised white central mohawk fin with wide tapering cobalt-blue dome markings, vertical blue stripes flanking the glossy black T-visor stem, curved frown mesh grille, vertical blue chin stripe, horizontal blue cheek vents) vividly reflecting the **burning five-spired Jedi Temple** with warm amber rim lighting.

## Highlights in `v1.12.3`

- **Diagonal Fast-Takeoff & Non-Shooting LAAT/i Departure (`LaatDropship`):** Disabled departure cover fire by default (`fire_cover_bursts = false`, skipping `OVERWATCH_COVER_FIRE`) and removed frozen green showcase laser bolts/turret glow so only pure white nose searchlights illuminate the Terrace. Rebuilt `EXTRACT_ASCENT` into an immediate, spin-free (`0.000°` yaw delta) diagonal forward-upward blast-off (`-9.5°` nose-down thrust dig transitioning to `+13.0°` climb-out, reaching `72.94 m/s` peak speed with `2.85×` thruster surge and `1.36×` turbine pitch ramp) along obstacle-cleared headings on all 3 drop zones (`CentralTerrace`, `EastLaatPad`, `EastTerrace`).
- **5-Second Batched LAAT/i Reinforcement Waves & Player Drop-In (`TempleLevel`, `MatchManager`, `HUD`):** Fallen AI Clone Troopers and respawning human players (`1.5 s` ragdoll beat) now queue together into a continuous **5.0-second wave rhythm** and deploy all at once out of a single LAAT/i bay door (expanded 6-lane stagger with multi-row fan-out dispersion for large squads up to 28). Desktop non-VR players track their incoming dropship on a smooth flank ride camera until leaping out alongside their squad with instant forward-facing control.

## Highlights in `v1.12.2`

- **Pure 501st Legion White & Blue LAAT/i Livery (`laat_gunship.glb`):** Remapped all crimson/burgundy markings across every source gunship texture (`material_1..4`) and interior blast-door accents to weathered 501st Cobalt Blue (`#24529B`) while preserving crisp off-white hull panels, gunmetal grates, panel-line AO, and the Republic Cog emblem — zero red remaining.
- **Spin-Free Liftoff & Straight-Ahead Ascent (`LaatDropship`):** Removed yaw rotation during both `OVERWATCH_COVER_FIRE` and `EXTRACT_ASCENT` so the broadside LAAT lifts vertically clear of sprinting troopers and climbs straight forward along its heading with zero spin.
- **Real Working Nose Searchlights:** Upgraded the twin nose `SpotLight3D` lamps (`24.0` energy PC / `13.0` mobile, `54 m` range, `21°` beam) with glowing `HeadlampLens` emitters, altitude-aware pitch (`-9.5°` at touchdown sweeping across the wet stone instead of stabbing into the floor), and a soft-depth `hint_depth_texture` atmospheric beam shader.

## Highlights in `v1.12.1`

- **Broadside Fast-Touchdown LAAT/i Landings & Charging 501st Egress:** Reoriented Terrace LAAT/i insertions to sweeping broadside touchdowns (`76°–78°` yaw on Terrace, `12°` West-facing on East LAAT Pad, hovering just `0.24 m` above the stone with damped micro-sway so belly skids kiss the deck while wingtips keep `1.96 m` clearance). Added single-side staggered troop-bay egress (`deploy_side = "right"` / `"left"`) and `TrooperAI.start_laat_drop_charge()` so freshly deployed 501st Clone Troopers sprint aggressively (`5.2 m/s` exit impulse + `2.0 s` breach charge) straight out of the Temple-facing bay toward the burning breach. Added liftoff-pivot `OVERWATCH_COVER_FIRE` (`+3.6 m` climb while rotating nose straight toward the breach/Jedi before firing 3 twin green chin-turret laser bursts).

## Highlights in `v1.12.0`

- **Episode III Exterior Terrace Facade Overhaul (`temple_terrace_skyline.glb`):** Clad the exposed South Grand Hall exterior and flanking SE/SW wings with battered monolithic stonework, twin entrance pylon towers with bronze obelisk crowns, 3-tier receding archivolts, a monumental sculpted 3D antique-bronze Jedi Order emblem medallion, recessed upper clerestory lancet galleries with dark-steel mullions, sculpted bronze-caged wall lantern sconces, stepped ziggurat shoulder buttresses, and deeply framed walkable arched porticos around both side breach portals and both wing entrances (`X=+41.5` and `X=-50.0`).
- **Republic LAAT/i 501st Clone Trooper Dropship System (`laat_gunship.glb` & `LaatDropship`):** Converted the film-reference LAAT/i gunship from `Omega Squadrons / Fall of the Galaxy` (`3.65 MB`, `54,214` tris, `Z_min = 0.000`, 501st cobalt-blue tactical trim, dark reflective bubble canopies, twin `#4CE0FF` cyan plasma exhaust cores, and split animated sliding doors `DoorLeft`/`DoorRight` revealing a fully lit ribbed troop bay interior with overhead grab rails & amber LEDs). Built a multi-phase 60 FPS dropship controller (`APPROACH -> FLARE_HOVER -> DOORS_OPEN_AND_DROP -> OVERWATCH_COVER_FIRE -> EXTRACT_ASCENT`) featuring cubic Hermite banking flight, twin volumetric nose searchlights, repulsor downdraft dust/ash rings, staggered port/starboard trooper deployments (`<= 1.85 m` safe jump height), deflectable green chin-turret laser cover fire, authentic Republic engine/door/laser SFX (`44.1 kHz` mono WAVs), online ENet visual replication, opening Battle Mode Vanguard insertion + batched AI respawn drops, and a parked open-door Explore Mode LAAT/i showcase on the East Circular LAAT Pad.

## Highlights in `v1.11.0`

- **Jedi Temple Starfighter Hangar Bay (`+2,650 m²`, `19,270 m²` total):** Added monumental vaulted Zone 9 (`temple_hangar.glb`) featuring 6 arched bronze-and-stone roof ribs, 7 illuminated octagonal starfighter landing bays with a central raised launch turntable, contoured West Flight-Control Mezzanine & cantilevered observation bridge with twin walkable stairs, overhead maintenance crane, East Coruscant skyline launch aperture with translucent cyan containment mag-field (`FX_Hangar_MagField` + invisible boundary collider), and 2 seamless `0.000 m` portals linked to the East Training Dojo and SE Guardhouse Access Corridor (`AcousticZone_Hangar`, `Probe_Hangar`, Hangar cover anchors, hiding spots, patrol waypoints, and 2 peaceful Explore NPCs).
- **7 Parked Eta-2 Actis-Class Light Interceptors (`Omega Squadrons`):** Imported and re-built 7 color-variant starfighters from `Luuke42/omegasquadrons` (`eta2_anakin` Yellow/R2, `eta2_obiwan` Crimson/R4, `eta2_utapau` Royal Blue/R4-G9, `eta2_mustafar` Emerald/R2, `eta2_mace` Amethyst/R2, `eta2_ahsoka` Burgundy & Cream/R7-A7, and Grand Master `eta2_yoda` compact `4.20 m` Lime Green) with folded flush S-foils, raycast-seated 24-segment tripod landing gear (`Z_min = 0.0000`), glossy blue-smoke canopy glass, compound fuselage/wing cover collisions, and perimeter cover anchors.
- **6 Colored Astromech Droids Across Hangar & Temple:** Added 5 new weathered HSV-remapped astromech variants alongside classic blue `astromech_r2`: `astromech_r2_red` (R4-P17 Crimson), `astromech_r2_gold` (R2-A6 Sunburst Gold), `astromech_r2_green` (R2-C4 Consular Emerald), `astromech_r2_black` (R2-Q5 Obsidian & Copper-Bronze), and `astromech_r2_purple` (R2-M5 Royal Amethyst), deployed across the Hangar bays, Flight-Control Mezzanine, Grand Hall, Dojo, Fountains, SE Access Corridor, and East LAAT Pad (`14` droids total).

## Highlights in `v1.10.0`

- **4K Seamless 360° Coruscant Night Skybox, Dense 3D Ecumenopolis & GPU Traffic Rivers:** Added a seamless `4096×2048` equirectangular ILM-grade nocturnal Coruscant panorama (`coruscant_skybox_360.jpg`) composited by `build_coruscant_skybox.py` with live twinkling city micro-lights, sparse blinking horizon beacons, drifting FBM storm cloud wisps, and Order 66 cloud underglow in `coruscant_night_sky.gdshader`. Replaced primitive rocket-cone towers and sky-blocking domes/backplates (`Distant_Coruscant_CloudSkyDome`, `Council_SkylineBackplate`) with 272 interlocking Art-Deco lower-city canyon blocks and 192 beveled megatowers using world-space `coruscant_skyline_tower.gdshader`, `MultiMesh` spire beacons (`coruscant_beacon.gdshader`), 260 GPU-instanced speeders across 10 curved sky-lanes, rising Ziggurat roof smoke, and a `1400 m` camera far clip plane.
- **XHigh AI & NPC Tactical Overhaul (`BattleDirector`, Division 2 Cover, Jedi Force Lift & Stealth Hiding):** Added server-authoritative `BattleDirector` pacing (`QUIET_HUNT`, `SKIRMISH`, `HECTIC_ASSAULT`) modulating squad pace, shooter caps, callouts, and distant siege echoes without HUD banners. Expanded multi-zone stand-off cover anchors (`137+` architectural points plus perimeter prop stand-offs) with wall-facing lock, taking-fire cover reflexes, peek/burst rhythms, and 2-man flashlight sweep teams. Added Jedi personalities (`GUARDIAN`, `ARCHIVIST_STALKER`, `SENTINEL`, `SHADOW_LURKER`), active AI `FORCE_LIFT` lifting/throwing clones, and stealth `HIDE_AMBUSH` sanctuaries in the Jedi Archives and pitch-black Black Vault.
- **Film-Reference Order 66 Destruction Assets, Breach Rubble & 5-Layer Real-Time Fire VFX:** Rebuilt `burning_debris.glb`, `broken_pillar_drum.glb` (matching Grand Hall crimson porphyry + helical bronze collar), and `temple_debris_chunks.glb`, plus 3 new sculpted hero wreckage props (`burning_arch_keystone.glb`, `burning_holo_wreck.glb`, `scorched_gunship_panel.glb`) with `1024px` PBR textures and grounded `Z=0` geometry. Upgraded South breach rubble (`bm_add_breach_rubble`) from icosphere bumps to layered Voronoi-cleaved masonry, porphyry drums, and flanged I-beams, and overhauled `VfxManager.create_fire_node` with a 5-layer real-time fire cluster (domed molten ember bed, multi-tongue `blend_mix` / soft-depth flames with wind lean & per-fire phase seeds, helical embers, dark oil-soot smoke plumes, and PC heat shimmer).

## Highlights in `v1.9.0`

- **Sequential Minimalist Menu & Options Credits:** Reworked the Main Menu into a clean sequential Episode III flow (`PLAY` → `SINGLEPLAYER` / `MULTIPLAYER` / `EXPLORE` → `JEDI KNIGHT` / `501ST CLONE TROOPER`), with `CUSTOMIZE` placed directly beneath `PLAY`. Removed the permanent right-side scrolling credits panel and moved `CONTROLS`, `CREDITS & LICENSES` (centered Episode III modal including MakeHuman Community CC0 1.0 attribution), `SETTINGS`, and `UPDATES` cleanly inside `OPTIONS`.
- **Enlarged Grand Processional Hall (`40 × 76 × 27.4 m`), Entrance Rubble, Flames & Fallen Casualties:** Expanded the Grand Hall (`+94%` floor area, `16` soaring porphyry hero columns, `8` bronze Jedi Master statues, `4` grand stairs, `14 × 9.8 m` South breach portal) and shifted all adjoining Temple zones seamlessly (`0.000 m` doorway alignment; `16,620 m²` total footprint). Added sculpted beveled entrance rubble (`GrandHall_EntranceRubble` & `Terrace_EntranceRubble`), `5` prioritized South breach entrance fires, and Battle Mode **fallen 501st Clone Troopers & Jedi Knights** posed at the breach with dropped DC-15S blasters and unignited lightsaber hilts (skipped in Explore Mode).
- **6 New CC0 Human Heads, 7 Modular Hairstyles & 6 Hair Colors:** Added 6 diverse adult Jedi heads built from **MakeHuman Community `hm08` + System Assets (CC0 1.0)** (`mh_female_caucasian`, `mh_female_asian`, `mh_female_african`, `mh_male_young`, `mh_male_asian`, `mh_male_elder` — `10` heads total) plus `7` tintable modular CC0 hairstyles (`short_knight`, `messy_padawan`, `bob_consular`, `braid_guardian`, `ponytail_sentinel`, `long_master`, `afro_knight`) and `6` hair color swatches in the live 3D Customizer.

## Highlights in `v1.8.0`

- **AAA VR Lifecycle, UI & Stereo Comfort Overhaul:** Fixed OpenXR boot/reparent lifecycle across `MainMenu`, `JediCustomizer`, `PauseMenu`, and `HUD` (preserving world `WorldEnvironment`/`Camera3D`, adding `_reparenting_to_vr` guards, full-rect backdrop restoration on VR exit, `PROCESS_MODE_ALWAYS` spatial UI with disabled `SubViewport` when hidden, dual-hand laser pointer, rounded beveled frames, and full VR Settings + Controls Reference in Menu & Pause). Fixed Comfort Vignette shader sign (`vdir.z`), added real-crouch suppression, head-in-wall / Trooper ragdoll fade, wall-slide + `0.28 m` stair step-up room-scale follow, and internal character position interpolation (keeping `project.godot` `physics_interpolation = false`).
- **Synapse-Grade Off-Hand VR Telekinesis:** Eye-level LOS targeting with sticky lock-on hysteresis, pre-grab micro-haptic tick, distance-scaled `2.5×..6.5×` displacement amplification anchored in origin-local space, 95 ms peak-velocity wrist-flick throw filter with `14°` enemy aim-assist, seamless Force Pull → `1.35 m` VR Hold → Trigger throw / Grip takeover, cyan Force tether ribbon, rising charge/drag haptics, and articulated Force hand poses on `VRHandVisual`.
- **Vader Immortal Lightsaber & 501st Trooper VR Combat:** Switched to unclipped finite-difference blade tip velocity (when two-handing or pose velocity is unavailable), `4.0 m/s` two-handed heavy threshold, `1.35 m/s` axial stab (`120` dmg), anti-waggle arc gate, continuous motion trails & swing haptics, cross-body flick perfect deflect (`-0.15` dot, `28°` aim assist), non-lethal off-angle steady blocks, physical VR melee parry, `openxr_action_map.tres` cleanup (removed right `system/click` conflict, added Vive/WMR squeeze grip bindings), and Trooper `top_level = false` VR mount fix with dominant-hand support, 2H grip hysteresis, recoil muzzle-rise, `FPV_ADS_SPREAD_DEG` stabilization, and physical rifle-butt bash.
- **Meta Quest 3 Mobile Performance Hygiene:** Capped Quest standalone squad size at `14` (`<= 14`), distance-culled architectural lights (max `6` within `34 m`), cached PBR material duplicates, restricted mobile `ReflectionProbe` to `Probe_BlackVault` with upper-zone culling inside the vault, added `fbm_octaves` shader uniforms across sky/fire/smoke shaders, lowered mobile flash pool to `3` and blaster active lights to `4`, and disabled single-view `SSR`/`SSIL`/`DoF` whenever VR is active.

## Highlights in `v1.7.1`

- **Funnel-Shaped Force Push with Distance Falloff:** Replaced the fixed-angle cone with a true widening frustum/funnel (`1.05 m` narrow palm nozzle flaring at `28–38°` half-angle across `10.5–17.0 m` range depending on charge) so distant squads get swept up across a wide front while close lateral targets outside the neck stay clear. Push velocity (`14 + 24 × charge m/s`) and vertical lift now decay smoothly with distance (`100%` point-blank down to `24%` at max range) plus quadratic rim falloff and outward radial scatter, and enemy blaster bolts caught inside the funnel are deflected back downrange.
- **Multi-Layer 3D Volumetric Force Push VFX & Palm Charge Aura:** Added `force_funnel_wave.gdshader`, upgraded `force_distortion.gdshader`, and built `VfxManager.spawn_force_push_funnel()` combining an expanding 40×18 Fresnel funnel shell (plus inner hot kinetic core on PC), staggered Mach shock rings, cone air-streak/dust particles, and dual cyan dynamic flashes (palm + delayed downrange wave lighting pillars and the Pitch-Black Training Chamber). Added `ForcePushChargeAura` on the Jedi's left hand/VR controller while charging, plus multiplayer VFX replication (`_rpc_play_force_push_vfx`).

## Highlights in `v1.7.0`

- **Expanded Exterior Jedi Temple Grounds (`14,430 m²` / `2.70×` vs `v1.5`, zero scaling):** Kept the original `52 × 22 m` Upper Forecourt Terrace intact at 1:1 scale and added 3 interconnected exterior zones: the Episode III **Monumental Processional Causeway** (`18 m` wide 12-step staircase, `6` sculpted Jedi Guardian statues, deep chasm viaduct piers & tactical cover walls), the **East Promenade, Stepped Sky-Bridge & Cantilevered Circular LAAT Landing Pad** (`R=13 m`, recessed amber deck beacons & blast scorch), and the **West Promenade, Stepped Sky-Bridge & Jedi Memorial Courtyard** (sunken turquoise reflection basin, heroic Jedi Master statue & skyline-framing colonnade arches). Added `2` new exterior-to-interior side portals (SE Guardhouse & SW Shadow Gallery -> `27` total thresholds) and `3` additional peaceful Explore NPCs (`15` total).
- **Upright Venator Star Destroyer Orientation Fix:** Converted the Blender XYZ skybox rotation `[9.0, -14.0, 134.0]` into its exact Godot YXZ Euler equivalent `[8.73, 136.19, 14.17]` (`+Y` bridge up = `+0.958`), so the hovering Venator now flies cleanly right-side up in live Vulkan and Quest 3.
- **Exterior Traffic, Lighting & Acoustics Calibration:** Added `3` shadowless warm exterior fill lights, expanded `Probe_Terrace` & `AcousticZone_Terrace`, and shifted South chasm speeder streams clear of the Processional Causeway (`Z = 112/144 m`).

## Highlights in `v1.6.0`

- **213% Expanded Interconnected Jedi Temple (`11,398 m²`):** Added 3 interconnected multi-room wings aligned seamlessly with existing portals — **East Wing** (Saber Training Dojo with upper catwalk & sparring alcoves, Room of a Thousand Fountains with dual tiered bronze reflection pools & 3 monastic study cells, SE Guardhouse & Armory Corridor), **West Wing** (Jedi Healing Halls, Initiates' Cloister, NW Reflection Cloister & Meditation Rotunda, SW Shadow Gallery), and the subterranean **Black Vault** — expanding total playable area from `5,350 m²` to `11,398 m²` across `22` doorway thresholds and `8` acoustic reverb zones.
- **Darkened Subterranean Training Chamber (Power Outage & Sparking Cable):** Completely light-trapped underground Jedi training room (`Z = -6.8 m`, dual L-bend baffled stairwells, zero emissive fixtures, dedicated interior dark `ReflectionProbe`, and full upper-temple light + volumetric-fog attenuation). Features an inlaid Jedi dueling circle, overhead suspended bronze rings, 5 beveled saber training dummies, 4 wall-mounted training lightsaber/bo-staff racks, 3 tethered Marksman-H remotes, and **2 severed, frayed power conduits** that spark irregularly (flickering arc light, falling spark shower & electrical snap audio) to briefly illuminate part of the room — while igniting a lightsaber (`T` / D-Pad Up, boosted `9.5 m` plasma light) or flashlight clearly reveals the entire training chamber.
- **Peaceful "Explore" Mode:** Added `EXPLORE TEMPLE` to the Main Menu (playable as Jedi or 501st Clone Trooper) with zero hostile enemies, suppressed fires & siege audio, `12` peaceful invincible standing Temple NPCs, and a clean live zone readout pill in the HUD.

## Highlights in `v1.5.1`

- **End-to-End ENet Multiplayer Repair:** Fixed all 10 root causes breaking Host/Client play — deterministic actor node naming (`Jedi_0..3`, `Trooper_0..N-1`, `Trooper_R_<uid>`), autoload reliable arena-ready handshake, full join-in-progress authoritative snapshot (`remove_child()` before `queue_free()` to prevent `@` name mangling), server-side `JediAI`/`TrooperAI` authority gating, and seamless client respawn & live trooper-count replication.
- **Full Combat, Force & Visual Replication:** Added reliable/ordered sync for lightsaber ignite/retract, trooper aim/flashlight/aim-dir, repeated one-shot animation restarts (`anim_seq`), DC-15S remote bolts & deflected bolts, timed defend-tap perfect deflects, client->server Force push/grab/hold/target/release RPCs, remote hit-reacts & dead-body ragdolls, remote Jedi kill refills, and autoload reliable rematch (`NetworkManager.broadcast_rematch()`).
- **LAN Auto-Discovery & Online Session UX:** Added zero-config UDP port `7778` LAN beacon broadcasting and discovery (`O66_LAN_V1`) with a scrollable 1-click **LAN GAMES** list and local IPv4 readout in the Multiplayer modal, clean disconnect/connection-failed handling (`last_disconnect_reason`), and a Pause Menu online status bar showing Host LAN IP/port/player count or Client connection state.

## Highlights in `v1.5.0`

- **P0 Stability, Zero-Jitter & Crash Fixes (`0xc0000005`):** Disabled conflicting global `physics_interpolation` (eliminating `_process` vs `_physics_process` camera/mesh fighting), removed the per-trooper `TwoBoneIK3D` feedback loop (`LeftArmForegripIK`), kept `Hips` anchored instead of stripping vertical Y via `root_motion_track` during Jedi attacks/dodges, fixed `play_footstep(..., true)` type bugs on both Jedi and Trooper landings, added hysteresis to near-camera fade, and added safe Jolt `PhysicalBoneSimulator3D` teardown via `RagdollSystem.cleanup()`.
- **Authentic *Order 42* / FotG Lightsaber Audio & Balanced Temple Acoustics:** Converted real Star Wars lightsaber hum (seamless 150 ms equal-power loop), ignite, retract, light/heavy swings, 4 clash variants, hit, and blaster deflect SFX to 44.1 kHz mono WAVs. Tamed excessive cathedral echo/reverb (`reverb_bus_amount` `0.10–0.20`, disabled feedback echo loop, dry local footsteps/hum/swings, tighter distant siege echo intervals).
- **Borderless Fullscreen Default, Brighter Temple Lighting & Closer Camera:** Switched default window mode to borderless fullscreen (schema v2 migration, `ORDER66_WINDOWED=1` override for captures), lifted Temple ambient/exposure/moonlight/zone fill lighting with soft Map Room cloister fills and gentler vignette, and tightened third-person camera framing (`distance = 2.65 m`, `FOV = 68°`, closer aim & Force Grab framing).
- **Separated Tactical Spawns & Slower, Disciplined 501st AI:** Default squad size reduced to **4 Clone Troopers** (scalable live from **`4–28`** right in the Main Menu or Settings; capped at `18` on Quest 3 standalone). Staged on the Exterior Terrace (`>= 42 m` from all 4 interior Jedi sanctuary spawns) with staggered opening advance waves, slower rifle-up tactical marching (`WALK_SPEED = 2.25 m/s`), rare cover-only sprinting, stationary burst stances, and longer cover peek/hide rhythms.
- **Crowd Performance Overhaul (Smooth at Max 28 Troopers):** Shared prepared `AnimationLibrary` cache, lazy Jolt `PhysicalBone3D` ragdoll construction with active-ragdoll cap (`6` PC / `3` mobile), cached weapon manifest & per-frame actor lists, throttled AI obstacle raycasts & navmesh queries, centralized 3-tier trooper animation/mesh LOD director with hard shadow cap (`6` PC / `3` mobile) & AI flashlight budget (`4`), `Balanced` GTX 1650 default graphics preset, and tightened `2048` shadow maps / `64³` volumetric fog froxels.
- **Full Gamepad Menu Navigation (`X` Confirm / `O` Back):** Added explicit `JOY_BUTTON_A`, `JOY_BUTTON_B`, D-Pad, and Left Stick bindings for `ui_accept`/`ui_cancel`/`ui_select`/navigation across Main Menu, Pause Menu, Settings, Controls, Multiplayer, Updates, Customizer, and Match End overlay.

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

- **4 Jedi** (4 robe/armor bodies: Male Robes, Female Robes, Armored Jedi Knight, Jedi Sentinel Coat; 4 heads/helmets: Obi-Wan Kenobi, Anakin Skywalker, Mace Windu, Armored Jedi Helmet) vs **4–28 501st Phase II Clone Troopers** (default `4`, configurable in Main Menu & Settings; 6 selectable armor skins: Standard 501st, Commander Appo, Dogma, Hardcase, Medic Kix, and Tup) in the Coruscant Jedi Temple at night during Order 66.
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
| **Audio** | Lightsaber & Blaster Deflect SFX | Order 42 / FotG Audio | AGPL-3.0 |
| **Typography** | Cinzel Display Font | Natanael Gama | SIL OFL 1.1 |
| **VR Extensions** | Godot OpenXR Vendors Plugin | GodotVR Contributors | MIT License |
| **Engine & Physics** | Godot Engine 4.8 & Jolt Physics | Godot Contributors / J. Rouwe | MIT License |
